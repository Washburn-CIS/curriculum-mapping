"""Build a standard definition from a CompTIA exam objectives PDF.

Exam domains become knowledge areas (id 1, 2, ...), objectives become topics
(objective 4.4 is knowledgeArea 4, topic 4), and the bulleted content examples
under each objective become nested sub-topics.

Usage (from the repo root):
  python3 -P tools/comptia/comptia_objectives.py OBJECTIVES.pdf OUT.xml \
      --name "CompTIA Security+ SY0-701 Exam Objectives" --version 701 \
      --url https://www.comptia.org/certifications/security
  python3 -P tools/comptia/comptia_objectives.py OBJECTIVES.pdf --dump   # print the tree

Requires pdftotext (poppler) and PyMuPDF (pip install pymupdf).

How it works: domain and objective titles come from `pdftotext -layout`. The
bullets are read with PyMuPDF from text positions, because the PDFs lay them
out in up to three columns. A line is a new item if it starts with a bullet
glyph (inline, as in SY0-701/CS0-003) or has a separate glyph just to its left
on the same baseline (as in SY0-801); otherwise it continues the item above.
The nesting level comes from the indent, not the glyph: the item indents found
in the document are grouped into columns (large gaps) and the distinct indents
within a column are the levels.
"""
import argparse
import re
import subprocess
import sys
from xml.sax.saxutils import escape, quoteattr

import pymupdf

# Bullet glyphs seen so far. "−" is U+2212; "գ" and "ը" are substituted-font glyphs (PT0-003);
# any private-use character (U+E000-U+F8FF, e.g. Wingdings) is treated as a bullet too.
# Keep "-" last: BULLET_CLASS is used inside regex character classes.
BULLETS = "•o♦▪◦°‣−գը-"
BULLET_CLASS = BULLETS[:-1] + "\ue000-\uf8ff-"


def is_bullet(c):
    return c in BULLETS or 0xE000 <= ord(c) <= 0xF8FF


OBJ_RE = re.compile(r"^\s*(\d)\.(\d+)\s*(.*)$")


# ---------- titles (pdftotext) ----------

def titles(pdf):
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    lines = text.replace("\f", "\n").split("\n")
    domains = {}
    for line in lines[:150]:
        m = re.match(r"^\s*(\d)\.0\s+(.+?)\s+\d+%\s*$", line)
        if m:
            domains[m.group(1)] = m.group(2).strip()
    objectives = {}
    i = 0
    while i < len(lines):
        m = OBJ_RE.match(lines[i])
        if m and m.group(2) != "0" and m.group(1) in domains and "%" not in lines[i]:
            text = m.group(3).strip()
            j = i + 1
            while (not text or not text.endswith(".")) and j < len(lines):
                nxt = lines[j].strip()
                if re.match(r"^[" + BULLET_CLASS + r"](\s|$)", nxt):
                    break
                if nxt:
                    text = (text + ("" if text.endswith("-") else " ") + nxt).strip()
                j += 1
            objectives.setdefault((m.group(1), m.group(2)), re.sub(r"\s+", " ", text))
            i = j
        else:
            i += 1
    return domains, objectives


# ---------- bullets (PyMuPDF) ----------

def page_lines(page):
    out = []
    for b in page.get_text("rawdict")["blocks"]:
        for l in b.get("lines", []):
            chars = [c for s in l["spans"] for c in s["chars"]]
            text = "".join(c["c"] for c in chars)
            if not text.strip():
                continue
            # indent = where the text itself starts, after any bullet glyph and whitespace
            tx = next((c["bbox"][0] for c in chars if not c["c"].isspace() and not is_bullet(c["c"])),
                      l["bbox"][0])
            f = l["spans"][0]
            out.append({"x": tx, "y": l["bbox"][1], "y1": l["bbox"][3], "size": f["size"],
                        "bold": "Bold" in f["font"], "text": text})
    return out


def split_marker(text):
    """Return (has_inline_marker, text without marker, is_marker_only)."""
    t = text.strip()
    if t and all(is_bullet(c) or c.isspace() for c in t) and len(t) <= 2:
        return False, "", True
    m = re.match(r"^[" + BULLET_CLASS + r"]\s+(.*)$", t) or re.match(r"^−(\S.*)$", t)
    if m:
        return True, m.group(1).strip(), False
    return False, t, False


def collect(pdf):
    doc = pymupdf.open(pdf)
    pages = []
    started = False
    for page in doc:
        lines = page_lines(page)
        heads = [l for l in lines if l["bold"] and OBJ_RE.match(l["text"]) and re.match(r"^\s*\d\.[1-9]", l["text"])]
        if heads:
            started = True
        if not started:
            continue
        if any("Acronym" in l["text"] and l["size"] >= 14 for l in lines) and not heads:
            break
        if any("sample list of hardware" in l["text"] for l in lines) and not heads:
            break
        body = [l for l in lines if 8.5 <= l["size"] <= 9.5 or l["size"] < 5]  # 9pt text; tiny Wingdings lines
        markers = []
        items = []
        for l in body:
            if l in heads:
                continue
            inline, text, only = split_marker(l["text"])
            if only:
                markers.append(l)
            else:
                items.append(dict(l, text=text, inline=inline, raw=l["text"]))
        for it in items:
            near = [m for m in markers if abs(m["y"] - it["y"]) <= 3 and 0 < it["x"] - m["x"] <= 30]
            it["new"] = it["inline"] or bool(near)
            raw = (it["raw"] if it["inline"] else near[0]["text"] if near else "").strip()
            it["glyph"] = raw[:1]
        pages.append({"heads": [(OBJ_RE.match(h["text"]).group(1), OBJ_RE.match(h["text"]).group(2), h["y"]) for h in heads],
                      "items": items})
    return pages


def level_grid(pages):
    """Map (indent, glyph) -> (column start, level).

    Indents closer than 4pt are one group. Within a group, glyphs whose text
    consistently starts at different positions (median more than 0.7pt apart)
    are different levels: PT0-003 puts "•" text at 67.0pt and "−" text at 68.5pt.
    """
    news = [it for p in pages for it in p["items"] if it["new"]]
    xs = sorted({round(it["x"]) for it in news})
    columns, cur = [], []
    for x in xs:
        if cur and x - cur[-1] > 60:
            columns.append(cur)
            cur = []
        cur.append(x)
    if cur:
        columns.append(cur)
    grid = {}
    for col in columns:
        levels = []
        for x in col:
            if levels and x - levels[-1][-1] <= 4:
                levels[-1].append(x)
            else:
                levels.append([x])
        lv = 0
        for group in levels:
            members = [it for it in news if round(it["x"]) in group]
            medians = {}
            for g in {it["glyph"] for it in members}:
                vals = sorted(it["x"] for it in members if it["glyph"] == g)
                medians[g] = vals[len(vals) // 2]
            prev = None
            for g in sorted(medians, key=medians.get):
                if prev is not None and medians[g] - prev > 0.7:
                    lv += 1
                prev = medians[g]
                for x in group:
                    grid[(x, g)] = (col[0], lv)
            lv += 1
    return grid


def build(pdf):
    domains, objectives = titles(pdf)
    pages = collect(pdf)
    grid = level_grid(pages)
    tree = {k: [] for k in objectives}  # objective -> list of nodes {text, children}
    current = None
    for p in pages:
        bands = sorted(p["heads"], key=lambda h: h[2])
        # items above the first heading continue the previous page's objective
        segments = [(current, -1)] + [((d, n), y) for d, n, y in bands]
        for k, (obj, ytop) in enumerate(segments):
            ybot = segments[k + 1][1] if k + 1 < len(segments) else 1e9
            seg = [it for it in p["items"] if ytop < it["y"] < ybot]
            seg = extract_tables(seg)
            seg.sort(key=lambda it: (grid.get((round(it["x"]), it["glyph"]), (round(it["x"]), 0))[0] if it["new"]
                                     else nearest_col(grid, it["x"]), it["y"]))
            stack = []  # (level, node)
            for it in seg:
                if obj is None:
                    continue
                if it["new"]:
                    lv = 0 if it.get("table") else grid.get((round(it["x"]), it["glyph"]), (0, 0))[1]
                    node = {"text": it["text"], "children": list(it.get("table") or [])}
                    while stack and stack[-1][0] >= lv:
                        stack.pop()
                    if stack:
                        stack[-1][1]["children"].append(node)
                    else:
                        if lv > 0 and tree[obj]:  # column starts mid-list: attach under last top item
                            parent = last_at_level(tree[obj], lv - 1)
                            parent["children"].append(node)
                            stack = rebuild_stack(tree[obj], lv)
                            stack.append((lv, node))
                            continue
                        tree[obj].append(node)
                    stack.append((lv, node))
                else:
                    target = stack[-1][1] if stack else (deepest_last(tree[obj]) if tree[obj] else None)
                    if target is not None:
                        sep = "" if target["text"].endswith(("-", "/")) else " "
                        target["text"] = target["text"].rstrip() + sep + it["text"]
                    else:
                        print(f"warning: objective {obj[0]}.{obj[1]}: dropped text {it['text']!r}", file=sys.stderr)
            if obj is not None:
                current = obj
        if bands:
            current = (bands[-1][0], bands[-1][1])
    return domains, objectives, tree


def extract_tables(seg):
    """Turn runs of 3+ consecutive rows of unmarked cells into one table node.

    The first row is the header (its cells joined with " / "); each further row
    becomes a child "cell1: cell2 ...". Used for the protocol/port table in
    N10-009 objective 1.4.
    """
    rows = {}
    for it in seg:
        rows.setdefault(round(it["y"] / 3), []).append(it)
    ys = sorted(k for k, cells in rows.items() if len(cells) >= 2 and not any(c["new"] for c in cells))
    runs, cur = [], []
    for k in ys:
        if cur and k - cur[-1] > 5:  # rows more than ~15pt apart end a run
            runs.append(cur)
            cur = []
        cur.append(k)
    if cur:
        runs.append(cur)
    used = set()
    tables = []
    for run in runs:
        if len(run) < 3:
            continue
        cells = [sorted(rows[k], key=lambda c: c["x"]) for k in run]
        head = cells[0]
        children = [{"text": clean(r[0]["text"]) + ": " + " ".join(clean(c["text"]) for c in r[1:]), "children": []}
                    for r in cells[1:]]
        tables.append(dict(head[0], text=" / ".join(clean(c["text"]) for c in head), new=True, glyph="",
                           table=children))
        used.update(id(c) for r in cells for c in r)
    return [it for it in seg if id(it) not in used] + tables


def nearest_col(grid, x):
    starts = sorted({c for c, _ in grid.values()})
    best = starts[0] if starts else 0
    for s in starts:
        if s <= x + 1:
            best = s
    return best


def last_at_level(nodes, lv):
    node = nodes[-1]
    for _ in range(lv):
        if not node["children"]:
            break
        node = node["children"][-1]
    return node


def rebuild_stack(nodes, lv):
    stack, node, level = [], nodes[-1], 0
    while level < lv:
        stack.append((level, node))
        if not node["children"] or level + 1 >= lv:
            break
        node = node["children"][-1]
        level += 1
    return stack


def deepest_last(nodes):
    node = nodes[-1]
    while node["children"]:
        node = node["children"][-1]
    return node


# ---------- output ----------

def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def emit(out, nodes, indent):
    for n in nodes:
        pad = " " * indent
        if n["children"]:
            out.append(f"{pad}<topic>{escape(clean(n['text']))}")
            emit(out, n["children"], indent + 2)
            out.append(f"{pad}</topic>")
        else:
            out.append(f"{pad}<topic>{escape(clean(n['text']))}</topic>")


def to_xml(domains, objectives, tree, name, version, url):
    out = ["<curriculumStandard",
           '        xmlns="https://csmp.missouriwestern.edu"',
           '        xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"',
           '        xsi:schemaLocation="https://csmp.missouriwestern.edu/xml/curriculum/standard.xsd">',
           f"  <name>{escape(name)}</name>", "  <body>CompTIA</body>",
           f"  <version>{escape(version)}</version>", f"  <documentUrl>{escape(url)}</documentUrl>"]
    for d, dname in domains.items():
        out.append(f"  <knowledgeArea name={quoteattr(dname)}  id=\"{d}\">")
        for (od, on), otext in sorted(objectives.items(), key=lambda kv: (int(kv[0][0]), int(kv[0][1]))):
            if od != d:
                continue
            if tree[(od, on)]:
                out.append(f"      <topic>{escape(otext)}")
                emit(out, tree[(od, on)], 8)
                out.append("      </topic>")
            else:
                out.append(f"      <topic>{escape(otext)}</topic>")
        out.append("  </knowledgeArea>")
    out.append("</curriculumStandard>")
    return "\n".join(out) + "\n"


def dump(nodes, depth=1):
    for n in nodes:
        print("  " * depth + "- " + clean(n["text"]))
        dump(n["children"], depth + 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--name")
    ap.add_argument("--version")
    ap.add_argument("--url", default="")
    ap.add_argument("--dump", action="store_true")
    a = ap.parse_args()
    domains, objectives, tree = build(a.pdf)
    if a.dump or not a.out:
        for (d, n), t in sorted(objectives.items(), key=lambda kv: (int(kv[0][0]), int(kv[0][1]))):
            print(f"{d}.{n} {t}")
            dump(tree[(d, n)])
        return
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(to_xml(domains, objectives, tree, a.name, a.version, a.url))
    print(f"{a.out}: {len(domains)} domains, {len(objectives)} objectives, "
          f"{sum(count(tree[k]) for k in tree)} sub-topics", file=sys.stderr)


def count(nodes):
    return sum(1 + count(n["children"]) for n in nodes)


if __name__ == "__main__":
    main()
