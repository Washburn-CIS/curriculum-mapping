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
                   "description": join_lines(body), "page": pno + 1}
            courses.append(cur)
            continue
        if seen_course and PROGRAM.match(first):
            break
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
