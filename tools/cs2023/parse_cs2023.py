"""Parse the CS2023 Body of Knowledge (pdftotext -layout output) into a JSON tree.

Usage: python3 -I parse_cs2023.py cs23.txt out.json
"""
import json
import re
import sys

ROMAN = {"i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv"}
SECTION_RE = re.compile(r"^\s*(CS Core|KA[ -]Core|Non-Core)\b\s*(.*)$", re.I)
OUTCOMES_RE = re.compile(r"^\s*Illustrative Learning Outcomes\s*[:;]?\s*$", re.I)
ITEM_RE = re.compile(r"^(\s*)(\d+|[a-z]|[ivxl]+)\.\s+(.*)$")
PAGE_RE = re.compile(r"^\s*\d{1,3}\s*$")
END_RE = re.compile(r"^(Professional Dispositions|Mathematics Requirements|Course Packaging Suggestions|Committee)\s*$")

SECTION_KEY = {"cs core": "cs-core", "ka core": "ka-core", "ka-core": "ka-core", "non-core": "non-core"}
NOTE_RE = re.compile(r"^Note:")


def load(path):
    with open(path, encoding="utf-8") as f:
        text = f.read().replace("\f", "\n")
    return text.split("\n")


def toc(lines):
    """KAs and KUs in order, from the table of contents."""
    kas, kus = [], []
    ka_re = re.compile(r"^(.+?) \(([A-Z]{2,4})\) \.{3,}")
    ku_re = re.compile(r"^\s+([A-Z]{2,4})-([A-Za-z0-9-]+): (.+?) \.{3,}")
    started = False
    for line in lines[:700]:
        if line.startswith("Body of Knowledge"):
            started = True
            continue
        if not started:
            continue
        m = ka_re.match(line)
        if m:
            kas.append({"id": m.group(2), "name": m.group(1).strip()})
            continue
        m = ku_re.match(line)
        if m:
            kus.append((m.group(1), m.group(2), m.group(3).strip()))
        if line.startswith("Core Topics Table"):
            break
    return kas, kus


def clean(s):
    s = re.sub(r"\s+", " ", s).strip()
    return s


class Item:
    def __init__(self, label, text, level):
        self.label, self.text, self.level, self.children = label, text, level, []

    def to_json(self):
        d = {"label": self.label, "text": clean(self.text)}
        if self.children:
            d["children"] = [c.to_json() for c in self.children]
        return d


def parse_items(block, warnings, where):
    """block: list of (section, line). Returns list of (section, Item) top-level items."""
    tops = []
    stack = []  # [decimal, alpha, roman]
    last_alpha = None
    for section, line in block:
        m = ITEM_RE.match(line)
        kind = None
        if m:
            label = m.group(2)
            if label.isdigit():
                kind = 0
            elif label in ROMAN and len(stack) >= 2:
                # roman unless it continues an alphabetic sequence
                if len(label) == 1 and last_alpha and ord(label) == ord(last_alpha) + 1 and len(stack) == 2:
                    kind = 1
                else:
                    kind = 2
            elif len(label) == 1:
                kind = 1
            elif label in ROMAN:
                kind = 2
        if kind is not None and (kind == 0 or stack):
            if kind > len(stack):
                warnings.append(f"{where}: skipped level for {line.strip()!r}")
                kind = len(stack)
            item = Item(label, m.group(3), kind)
            del stack[kind:]
            if kind == 0:
                tops.append((section, item))
            else:
                stack[kind - 1].children.append(item)
            stack.append(item)
            if kind == 1:
                last_alpha = label
            elif kind == 0:
                last_alpha = None
        elif stack:
            t = stack[-1].text.rstrip()
            stack[-1].text = t + ("" if t.endswith("-") else " ") + line.strip()
        elif line.strip():
            warnings.append(f"{where}: unattached text {line.strip()!r}")
    return tops


def main(src, dst):
    lines = load(src)
    kas, kus = toc(lines)
    ku_names = {f"{a}-{u}": n for a, u, n in kus}
    order = [f"{a}-{u}" for a, u, _ in kus]
    extras = {"MSF-Linear": [("MSF-Calculus", "Calculus")],
              "SPD-Interactive": [(f"SPD-SEP/{x}", f"Society, Ethics, and the Profession: {y}") for x, y in
                                  [("Mobile", "Mobile Platforms"), ("Web", "Web Platforms"), ("Game", "Game Platforms"),
                                   ("Robotics", "Robotics Platforms"), ("Interactive", "Interactive Computing Platforms")]]}
    for after, add in extras.items():
        i = order.index(after) + 1
        for code, name in add:
            order.insert(i, code)
            ku_names[code] = name
            i += 1
    # Body of knowledge spans from the first KU header to the Core Topics Table
    ct = [i for i, l in enumerate(lines) if l.strip() == "Core Topics Table"]
    body_end = ct[-1]
    warnings = []

    # locate KU headers at column 0, in TOC order
    starts = []
    pos = 1000
    for code in order:
        pat = re.compile(r"^" + re.escape(code) + r"(:\s|\s*$)")
        for i in range(pos, body_end):
            if pat.match(lines[i]):
                starts.append((code, i))
                pos = i + 1
                break
        else:
            warnings.append(f"KU header not found: {code}")

    result = {ka["id"]: dict(ka, units=[]) for ka in kas}
    for n, (code, start) in enumerate(starts):
        end = starts[n + 1][1] if n + 1 < len(starts) else body_end
        # stop at end-of-KA headings
        for j in range(start + 1, end):
            if END_RE.match(lines[j]):
                end = j
                break
        header = lines[start]
        ka_id, ku_id = code.split("-", 1)
        topics_block, outcomes_block = [], []
        mode, section = "topics", None
        unit_notes = []
        note_mode = False
        started = {"topics": False, "outcomes": False}
        for line in lines[start + 1:end]:
            if PAGE_RE.match(line) or not line.strip():
                continue
            if OUTCOMES_RE.match(line):
                mode, section, note_mode = "outcomes", None, False
                continue
            sm = SECTION_RE.match(line)
            if sm and (sm.group(2).startswith(":") or sm.group(2).startswith("(") or sm.group(2) == ""):
                section = SECTION_KEY[sm.group(1).lower()]
                note_mode = False
                rest = sm.group(2).lstrip(":").strip()
                if rest:
                    unit_notes.append({"section": section, "mode": mode, "text": rest})
                continue
            if NOTE_RE.match(line):
                note_mode = True
            if note_mode and line[:1] != " " and not NOTE_RE.match(line) and ITEM_RE.match(line):
                note_mode = False
            if note_mode:
                unit_notes.append({"section": section, "mode": mode, "text": line.strip()})
                continue
            if section is None and not (ITEM_RE.match(line) or started[mode]):
                if NOTE_RE.match(line) or not line.startswith(" ") and line.strip().startswith("(See also"):
                    unit_notes.append({"section": None, "mode": mode, "text": line.strip()})
                continue
            started[mode] = True
            (topics_block if mode == "topics" else outcomes_block).append((section, line))
        topics = parse_items(topics_block, warnings, code + " topics")
        outcomes = parse_items(outcomes_block, warnings, code + " outcomes")
        # default tiers for unlabeled sections
        for mine, other in ((topics, outcomes), (outcomes, topics)):
            tiers = {s for s, _ in other if s}
            if any(s is None for s, _ in mine):
                default = tiers.pop() if len(tiers) == 1 else None
                warnings.append(f"{code}: unlabeled items -> {default}")
                mine[:] = [(s or default, i) for s, i in mine]
        for n2, (s, i) in enumerate(outcomes):
            if "[KA Core]" in i.text:
                i.text = i.text.replace("[KA Core]", "")
                outcomes[n2] = ("ka-core", i)
        unit = {
            "id": ku_id,
            "code": code,
            "name": ku_names[code],
            "header": clean(header),
            "topics": [dict(i.to_json(), importance=s) for s, i in topics],
            "outcomes": [dict(i.to_json(), importance=s) for s, i in outcomes],
            "notes": unit_notes,
        }
        for kind in ("topics", "outcomes"):
            nums = [int(t["label"]) for t in unit[kind]]
            if nums != list(range(1, len(nums) + 1)):
                warnings.append(f"{code} {kind} numbering: {nums}")
        result[ka_id]["units"].append(unit)

    with open(dst, "w", encoding="utf-8") as f:
        json.dump({"kas": list(result.values()), "warnings": warnings}, f, indent=1, ensure_ascii=False)
    for w in warnings:
        print(w)
    print(len(starts), "units;", sum(len(u["topics"]) for k in result.values() for u in k["units"]), "topics;",
          sum(len(u["outcomes"]) for k in result.values() for u in k["units"]), "outcomes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
