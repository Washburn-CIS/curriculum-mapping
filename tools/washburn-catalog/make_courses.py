"""Create courses/<SUBJ><NUM>.xml for each course the Department of Computer
Information Sciences offers, from the Washburn University undergraduate catalog.

Usage (from the repo root):
  python3 -I tools/washburn-catalog/make_courses.py \
      references/2025-2026-Washburn-University-Undergraduate-Catalog-FINAL.pdf courses/

Taken from the catalog: subject, number, title, credit hours, description,
prerequisites, Credit/No Credit grading, repeatability, the lab component of
CM 111. Everything the catalog does not give is a placeholder marked TODO
(offered terms, objectives, outline), to be filled in from syllabi later.

Prerequisites are encoded by hand in PREREQS below, from the catalog text, so
they need updating when a new catalog changes them. Existing course files are
not overwritten unless --force is given (they may hold filled-in data).
"""
import argparse
import os
import re
import subprocess
import sys
from xml.sax.saxutils import escape

# catalog line-wrap hyphens that pdftotext drops
DEHYPHEN = {"nonprogramming": "non-programming", "objectoriented": "object-oriented",
            "eventdriven": "event-driven", "interprocess": "inter-process", "handson": "hands-on"}
LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}
NOISE = re.compile(r"^(\d{1,3}|Computer Information Science|2025-2026 Washburn University Undergraduate Catalog)$")

MATH_PLACEMENT = ("or", ["MA 112 or higher", "ACT Mathematics score at or above 22",
                         "Math Diagnosis score at or above 75"])

# Prerequisite structures. A string "XX 123" is a course; any other string is a
# general requirement; ("and"|"or", [...]) nests. The top level is "and".
PREREQS = {
    "AI108": ["EN 101"],
    "AI208": ["AI 108"],
    "CM101": [],
    "CM105": [MATH_PLACEMENT],
    "CM111": [MATH_PLACEMENT],
    "CM130": [],
    "CM203": [MATH_PLACEMENT],
    "CM231": ["CM 111"],
    "CM244": ["CM 111"],
    "CM245": ["CM 111"],
    "CM261": [("or", ["CM 105", "CM 111", "CM 203", "CM 290"])],
    "CM290": [MATH_PLACEMENT],
    "CM298": ["Determined by instructor"],
    "CM299": ["Determined by instructor"],
    "CM303": ["CM 203"],
    "CM307": ["MA 206", "CM 245"],
    "CM322": ["CM 231"],
    "CM330": [("or", ["CM 111", "CM 290"])],
    "CM331": ["CM 307"],
    "CM332": ["CM 307", "MA 140"],
    "CM333": [("or", ["CM 307", "CM 335"])],
    "CM334": ["CM 245", "MA 140"],
    "CM335": ["CM 245"],
    "CM336": [("or", ["CM 307", "CM 335"])],
    "CM339": [("or", ["CIS major with junior standing", "Consent of the instructor"])],
    "CM341": ["CM 361"],
    "CM342": ["Junior standing", "CM 105 or higher"],
    "CM361": ["CM 261"],
    "CM370": ["Junior standing", "CM 105 or higher"],
    "CM390": ["Determined by instructor"],
    "CM400": ["A declared major in CIS", "An employment contract", "Consent of the instructor"],
    "CM465": [("or", [("and", ["CM 333", "CM 336"]), ("and", ["CM 307", "90 credit hours"])])],
}

SCHEDULE = {"CM400": "internship", "CM465": "other", "CM298": "other", "CM299": "other", "CM390": "other"}

COURSE_RE = re.compile(r"^((?:[A-Z]{2,3}) \d{3}E?)$")


def is_course(s):
    return bool(COURSE_RE.match(s))


def fix(text):
    for a, b in LIGATURES.items():
        text = text.replace(a, b)
    for a, b in DEHYPHEN.items():
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def parse(pdf):
    raw = subprocess.run(["pdftotext", pdf, "-"], capture_output=True, text=True, check=True).stdout
    lines = raw.replace("\f", "\n").split("\n")
    start = next(i for i, l in enumerate(lines) if l.startswith("AI 108 AI Fundamentals"))
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("Computer Information Science, BA"))
    head = re.compile(r"^(AI|CM) (\d{3}) (.+) \((\d+)(?:-(\d+))?\)$")
    courses, cur = [], None
    for line in lines[start:end]:
        s = line.strip()
        m = head.match(s)
        if m:
            cur = {"subject": m.group(1), "number": m.group(2), "title": fix(m.group(3)),
                   "hours": int(m.group(5) or m.group(4)), "minhours": int(m.group(4)) if m.group(5) else None,
                   "text": [], "attrs": False}
            courses.append(cur)
        elif cur is not None and s and not NOISE.match(s):
            if s.startswith("Course Attributes:"):
                cur["attrs"] = True
            elif not cur["attrs"]:
                cur["text"].append(s)
    for c in courses:
        c["description"] = fix(" ".join(c["text"]))
    return courses


def prereq_xml(items, indent):
    pad = " " * indent
    out = []
    courses = [i for i in items if isinstance(i, str) and is_course(i)]
    generals = [i for i in items if isinstance(i, str) and not is_course(i)]
    conj = [i for i in items if isinstance(i, tuple) and i[0] == "and"]
    disj = [i for i in items if isinstance(i, tuple) and i[0] == "or"]
    for c in courses:  # schema order: courses, generals, conjunctions, disjunctions
        subj, num = c.split()
        out.append(f"{pad}<prerequisiteCourse><subject>{subj}</subject><number>{num}</number></prerequisiteCourse>")
    for g in generals:
        out.append(f"{pad}<prerequisiteGeneral>{escape(g)}</prerequisiteGeneral>")
    for kind, tag in ((conj, "prerequisiteConjunction"), (disj, "prerequisiteDisjunction")):
        for _, sub in kind:
            out.append(f"{pad}<{tag}>")
            out += prereq_xml(sub, indent + 2)
            out.append(f"{pad}</{tag}>")
    return out


def course_xml(c, catalog):
    key = c["subject"] + c["number"]
    attrs = []
    desc = c["description"]
    if "Credit/No Credit" in desc:
        attrs.append('gradingType="CR/F"')
    if re.search(r"\bRepeatable\b", desc):
        attrs.append('repeatable="true"')
    hours = c["hours"]
    if key == "CM111":  # "Three credit hours of lecture and a weekly two-hour laboratory session"
        attrs += ['creditHoursLecture="3"', 'creditHoursLab="1"', 'contactHoursLab="2"']
    elif hours != 3:
        attrs += [f'creditHoursLecture="{hours}"']
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<course xmlns="https://csmp.missouriwestern.edu"' + "".join(" " + a for a in attrs) + ">",
           f"  <!-- Source: {catalog}. Placeholders to fill in are marked TODO. -->"]
    if c["minhours"]:
        out.append(f"  <!-- Variable credit: {c['minhours']}-{hours} hours (recorded at the maximum). -->")
    out += ["  <college>AS</college>",
            f"  <subject>{c['subject']}</subject>",
            f"  <number>{c['number']}</number>",
            f"  <title>{escape(c['title'])}</title>",
            "  <!-- TODO: placeholder; the catalog does not give the terms this course is offered. -->",
            "  <offered>discretion</offered>",
            f"  <scheduleType>{SCHEDULE.get(key, 'lecture')}</scheduleType>",
            f"  <catalogDescription>{escape(desc)}</catalogDescription>"]
    pre = PREREQS[key]
    if pre:
        out.append("  <prerequisites>")
        out += prereq_xml(pre, 4)
        out.append("  </prerequisites>")
    else:
        out.append("  <prerequisites/>")
    out += ["  <objectives>",
            "    <objective>TODO: course objectives</objective>",
            "  </objectives>",
            "  <outline>",
            "    <topic>TODO: course outline</topic>",
            "  </outline>",
            "</course>"]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("catalog_pdf")
    ap.add_argument("outdir")
    ap.add_argument("--force", action="store_true", help="overwrite existing course files")
    a = ap.parse_args()
    courses = parse(a.catalog_pdf)
    missing = set(PREREQS) - {c["subject"] + c["number"] for c in courses}
    extra = {c["subject"] + c["number"] for c in courses} - set(PREREQS)
    if missing or extra:
        sys.exit(f"catalog and PREREQS disagree: not in catalog {sorted(missing)}, no prerequisites encoded {sorted(extra)}")
    name = "Washburn University 2025-2026 Undergraduate Catalog"
    written = skipped = 0
    for c in courses:
        path = os.path.join(a.outdir, f"{c['subject']}{c['number']}.xml")
        if os.path.exists(path) and not a.force:
            skipped += 1
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(course_xml(c, name))
        written += 1
    print(f"{len(courses)} courses: {written} written, {skipped} skipped (already exist)", file=sys.stderr)


if __name__ == "__main__":
    main()
