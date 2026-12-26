"""Extract the CIS department's course entries (AI and CM courses) from a
Washburn University undergraduate catalog PDF.

Usage:
  python3 -P tools/washburn-catalog/extract_catalog.py CATALOG.pdf [--json]

Prints one entry per course: code, title, credit hours, description (the
catalog paragraph, course attributes left out). Used by make_courses.py.

The catalog lays pages out in two columns and prints each course as one text
block (heading line + description), so the department's "Course Offerings"
list is read with PyMuPDF block by block, column by column. A block that does
not start with a course heading is taken as the continuation of the previous
course only when that course's text stops mid-sentence (it was split by a
column or page break). Reading stops at the first program heading after the
course list. Graduate courses (500 and up) are skipped.

Requires PyMuPDF (pip install pymupdf).
"""
import json
import re
import sys

import pymupdf

HEAD = re.compile(r"^(AI|CM) (\d{3}) +(.+?) +\((\d+)(?:-(\d+))?\)\s*$")
LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}
PROGRAM = re.compile(r"^((BA|BS|AA|Minor|Certificate)\b.*Computer Information|Computer Information Science(,| with) )")


def norm(s):
    s = s.replace("\xa0", " ")
    for a, b in LIGATURES.items():
        s = s.replace(a, b)
    return s


def join_lines(lines):
    """Join wrapped lines; a line ending in "-" is a hyphenated word, kept without a space."""
    out = ""
    for l in lines:
        l = l.strip()
        if not l:
            continue
        if out.endswith("-") and not out.endswith(" -"):
            out += l
        else:
            out += (" " if out else "") + l
    return re.sub(r"\s+", " ", out).strip()


def blocks_in_order(doc, start):
    for pno in range(start, len(doc)):
        page = doc[pno]
        mid = page.rect.width / 2
        blocks = [b for b in page.get_text("blocks") if b[6] == 0]
        # drop running headers/footers (catalog title, page number)
        blocks = [b for b in blocks if not (b[1] < 50 or b[3] > page.rect.height - 30)]
        blocks.sort(key=lambda b: (b[0] >= mid - 20, b[1]))
        for b in blocks:
            yield pno, norm(b[4])


def bullets(lines):
    """Join "• ..." lines and their wrapped continuations into one string per bullet."""
    out = []
    for l in lines:
        l = l.strip()
        if l.startswith("•"):
            out.append(l[1:].strip())
        elif out and l:
            out[-1] = join_lines([out[-1], l])
    return out


# General education designations: catalog wording -> code. 2024-2025 on: KBOR areas (course
# attribute bullets); before: distribution groups and student learning outcomes (gen ed lists).
GENED_AREAS = [
    ("KSEN", "English"), ("KSCN", "Communication"), ("KSHU", "Arts and Humanities"),
    ("KSMA", "Math and Statistics"), ("KSNS", "Natural and Physical Sciences"),
    ("KSSS", "Social and Behavioral Sciences"), ("KSIB", "Inclusion and Belonging"),
    ("KSSR", "Scientific Reasoning and Literacy"),
]
GENED_GROUPS = [("GEHU", "Arts and Humanities"), ("GENS", "Natural Science"), ("GESS", "Social Science")]
GENED_OUTCOMES = [
    ("COM", "Communication"), ("QSR", "Quantitative and Scientific Reasoning and Literacy"),
    ("ILT", "Information Literacy and Technology"), ("CCT", "Critical and Creative Thinking"),
    ("GED", "Global Citizenship, Ethics, and Diversity"),
]
ATTRIBUTE_NAMES = {c: f"KBOR general education: {n}" for c, n in GENED_AREAS}
ATTRIBUTE_NAMES.update({c: f"General education distribution (before 2024-2025): {n}" for c, n in GENED_GROUPS})
ATTRIBUTE_NAMES.update({c: f"University student learning outcome: {n}" for c, n in GENED_OUTCOMES})


def attribute_codes(texts):
    """Codes for course attribute bullets ("KBOR Gen Ed: Scientific Reasoning and Literacy", ...)."""
    codes = []
    for t in texts:
        t = re.sub(r"\s+", " ", t)
        m = re.match(r"^(?:KBOR Gen Ed|Gen Ed AY \d{4}-\d{4}): (.+)$", t)
        table = GENED_AREAS if m else None
        if not m:
            m = re.match(r"^(?:Pre-AY \d{4}-\d{4} Gen Ed|Gen Ed Pre-AY \d{4}-\d{4}): (.+)$", t)
            table = GENED_GROUPS if m else None
        if not m:
            m = re.match(r"^USLO: (.+)$", t)
            table = GENED_OUTCOMES if m else None
        if not m:
            continue
        name = m.group(1).strip()
        for code, n in table:
            if name.lower().startswith(n.lower()) and code not in codes:
                codes.append(code)
    return codes


def gened_list_codes(pdf):
    """{"CM101": [codes]} from the general education course lists of catalogs before 2024-2025,
    which mark courses by distribution group (GEHU/GENS/GESS) and learning outcome (ILT, ...)."""
    from make_programs import page_rows  # local import: make_programs imports this module
    doc = pymupdf.open(pdf)
    found, group, outcome, on = {}, None, None, False
    for pno in range(len(doc) // 3):
        t = norm(doc[pno].get_text())
        if not on and "General Education Distribution Approved" not in t:
            continue
        for r in page_rows(doc[pno], pno):
            if r.bold and r.text.startswith("General Education Distribution Approved"):
                on = True
                continue
            if not on:
                continue
            if r.bold and r.text.startswith("General Education Requirements"):
                return found
            m = re.search(r"\((GEHU|GENS|GESS)\)", r.text)
            if r.bold and m:
                group, outcome = m.group(1), None
                continue
            if r.text.strip() in dict(GENED_OUTCOMES):
                outcome = r.text.strip()
                continue
            m = re.match(r"^(AI|CM) (\d{3})$", r.cells[0])
            if m and group:
                codes = found.setdefault(m.group(1) + m.group(2), [])
                codes += [c for c in (group, outcome) if c and c not in codes]
    return found


def extract(pdf):
    doc = pymupdf.open(pdf)
    start = None
    for pno, page in enumerate(doc):
        t = norm(page.get_text())
        if "Course Offerings" in t and re.search(r"^(AI|CM) \d{3} +.+\(\d", t, re.M):
            start = pno
            break
    if start is None:
        raise SystemExit(f"{pdf}: no CIS Course Offerings page found")
    courses, cur, seen_course = [], None, False
    for pno, text in blocks_in_order(doc, start):
        lines = text.split("\n")
        first = lines[0].strip()
        m = HEAD.match(first)
        if not m and len(lines) > 1:  # heading wrapped onto a second line
            m = HEAD.match(first + " " + lines[1].strip())
            if m:
                lines = [first + " " + lines[1].strip()] + lines[2:]
        if m:
            seen_course = True
            if int(m.group(2)) >= 500:
                cur = None
                continue
            body, attrs = [], []
            target = body
            for l in lines[1:]:
                if l.strip().startswith("Course Attributes"):
                    target = attrs
                    continue
                target.append(l)
            cur = {"subject": m.group(1), "number": m.group(2), "title": re.sub(r"\s+", " ", m.group(3)).strip(),
                   "minHours": int(m.group(4)), "maxHours": int(m.group(5) or m.group(4)),
                   "description": join_lines(body), "attributes": bullets(attrs), "page": pno + 1}
            courses.append(cur)
            continue
        if seen_course and PROGRAM.match(first):
            break
        if cur is not None and first.startswith(("•", "Course Attributes")):  # attribute list in a block of its own
            cur["attributes"] += bullets([l for l in lines if not l.strip().startswith("Course Attributes")])
            continue
        if cur is not None and cur["description"] and not re.search(r"[.)]$", cur["description"]) \
                and not first.startswith(("•", "Course Attributes")):
            cur["description"] = join_lines([cur["description"]] + [l for l in lines
                                                                     if not l.strip().startswith("Course Attributes")])
    return courses


def main():
    pdf = sys.argv[1]
    courses = extract(pdf)
    if "--json" in sys.argv:
        print(json.dumps(courses, indent=1, ensure_ascii=False))
        return
    for c in courses:
        hours = c["minHours"] if c["minHours"] == c["maxHours"] else f"{c['minHours']}-{c['maxHours']}"
        print(f"{c['subject']} {c['number']} {c['title']} ({hours}) [p.{c['page']}]\n    {c['description']}\n")


if __name__ == "__main__":
    main()
