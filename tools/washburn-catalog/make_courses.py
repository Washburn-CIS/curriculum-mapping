"""Create course files for the CIS department's AI and CM courses from every
Washburn University undergraduate catalog in references/.

Usage (from the repo root):
  python3 -P tools/washburn-catalog/make_courses.py references/ courses/ [--force]

Catalogs are found by file name (references/YYYY-YYYY-undergraduate*.pdf) and
read with extract_catalog.py. A course gets a new version whenever its title,
credit hours, catalog description (which carries the prerequisites, grading
and lab component) or general education designations differ from the previous catalog year. Every file is named
for the fall year of the first catalog its version appears in: a course that
never changed has one file (courses/AI108-2025.xml), one that changed has one
per version (courses/CM105-2020.xml, courses/CM105-2023.xml, ...). Every file
records startYear and, unless it is the version in the newest catalog, endYear.

Taken from the catalog: subject, number, title, credit hours, description,
prerequisites, Credit/No Credit grading, repeatability, the lab component of
CM 111, and general education designations as courseAttribute codes (from the
courses' attribute lists from 2024-2025 on, from the general education course
lists before that). Everything the catalog does not give is a placeholder marked TODO
(offered terms, objectives, outline).

Prerequisites are encoded by hand in PREREQS below, keyed by the catalog's
prerequisite sentence; the script stops if a catalog has a sentence that is not
there yet. Existing course files are not overwritten unless --force is given
(they may hold filled-in data).

Requires PyMuPDF (pip install pymupdf) and extract_catalog.py next to this file.
"""
import argparse
import glob
import os
import re
import sys
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_catalog import ATTRIBUTE_NAMES, attribute_codes, extract, gened_list_codes  # noqa: E402

# Prerequisite structures, keyed by the catalog's prerequisite sentence (trailing
# period and gen-ed note removed). A string "XX 123" is a course, "XX 123 (C)" a
# course with a minimum grade, "XX 123 (concurrent)" a corequisite; any other
# string is a general requirement; ("and"|"or", [...]) nests. Top level is "and".
MATH_PLACEMENT = ("or", ["MA 112 or higher", "ACT Mathematics score at or above 22",
                         "Math Diagnosis score at or above 75"])
CONSENT = "Consent of instructor"
PREREQS = {
    "None": [],
    "EN 101": ["EN 101"],
    "AI 108": ["AI 108"],
    "MA 116": ["MA 116"],
    "CM 111": ["CM 111"],
    "CM 121": ["CM 121"],
    "CM 203": ["CM 203"],
    "CM 231": ["CM 231"],
    "CM 245": ["CM 245"],
    "CM 261": ["CM 261"],
    "CM 307": ["CM 307"],
    "CM 336": ["CM 336"],
    "CM 361": ["CM 361"],
    "CM 401": ["CM 401"],
    "CM 402": ["CM 402"],
    "CM 105 or CM 111": [("or", ["CM 105", "CM 111"])],
    "CM 111 or CM 290": [("or", ["CM 111", "CM 290"])],
    "CM 307 or CM 335": [("or", ["CM 307", "CM 335"])],
    "CM 101 or declared CIS major": [("or", ["CM 101", "Declared CIS major"])],
    "CM105 or CM111 or CM203 or CM290": [("or", ["CM 105", "CM 111", "CM 203", "CM 290"])],
    "CM 111 and CM 130": ["CM 111", "CM 130"],
    "CM 111 and MA 116": ["CM 111", "MA 116"],
    "CM 111 and MA 140": ["CM 111", "MA 140"],
    "CM 245 and MA 140": ["CM 245", "MA 140"],
    "CM 261 and CM 322": ["CM 261", "CM 322"],
    "CM 307 and MA 140": ["CM 307", "MA 140"],
    "MA 206 and CM 245": ["MA 206", "CM 245"],
    "CM 307 and MA 140 or consent": [("or", [("and", ["CM 307", "MA 140"]), CONSENT])],
    "CM 111 and either MA 142 or MA 151 and either MA 145 or MA 301 or consent of instructor":
        [("or", [("and", ["CM 111", ("or", ["MA 142", "MA 151"]), ("or", ["MA 145", "MA 301"])]), CONSENT])],
    "CM 333 and CM 336 or (CM 307 and 90 hours)":
        [("or", [("and", ["CM 333", "CM 336"]), ("and", ["CM 307", "90 credit hours"])])],
    "CM333 and CM336 or CM307 and 90 hour":
        [("or", [("and", ["CM 333", "CM 336"]), ("and", ["CM 307", "90 credit hours"])])],
    "Consent of instructor": [CONSENT],
    "Determined by instructor": ["Determined by instructor"],
    "Junior standing and consent of instructor": ["Junior standing", CONSENT],
    "Junior standing or consent of instructor": [("or", ["Junior standing", CONSENT])],
    "Junior standing and (CM 105 or higher)": ["Junior standing", "CM 105 or higher"],
    "CIS major with Junior Standing or consent of the instructor":
        [("or", ["CIS major with junior standing", CONSENT])],
    "CIS major with Junior Standing, or consent of the instructor":
        [("or", ["CIS major with junior standing", CONSENT])],
    "MA 112 or MA 116, or concurrent enrollment":
        [("or", ["MA 112", "MA 116", "MA 112 (concurrent)", "MA 116 (concurrent)"])],
    "MA 112 or higher, or an ACT Mathematics score at or above 22, or Math Diagnosis score at or above 75":
        [MATH_PLACEMENT],
    "A grade of C or better in MA 116 (or higher Math Class) or concurrent with MA 116 or an ACT Mathematics "
    "score at or above 25 or equivalent knowledge as determined by the CIS Department":
        [("or", ["MA 116 (C)", "A higher math class with a grade of C or better", "MA 116 (concurrent)",
                 "ACT Mathematics score at or above 25", "Equivalent knowledge as determined by the CIS Department"])],
    "A grade of C or better in MA 112 (or higher Math Class) or concurrent with MA 112 or an ACT Mathematics "
    "score at or above 22 or equivalent knowledge as determined by the CIS Department":
        [("or", ["MA 112 (C)", "A higher math class with a grade of C or better", "MA 112 (concurrent)",
                 "ACT Mathematics score at or above 22", "Equivalent knowledge as determined by the CIS Department"])],
    "A declared Major in CIS, an employment contract, and consent of the instructor":
        ["Declared major in CIS", "An employment contract", CONSENT],
    "12 hours in Computer Information Sciences earned at Washburn, declared Major in Computer Information "
    "Sciences, and consent of instructor":
        ["12 hours in Computer Information Sciences earned at Washburn",
         "Declared major in Computer Information Sciences", CONSENT],
    "21 hours in Computer Information Sciences with a minimum of 12 hours earned at Washburn, declared Major "
    "in Computer Information Sciences, and consent of instructor":
        ["21 hours in Computer Information Sciences with a minimum of 12 hours earned at Washburn",
         "Declared major in Computer Information Sciences", CONSENT],
}

SCHEDULE = {"CM298": "other", "CM299": "other", "CM390": "other", "CM465": "other", "CM363": "lab",
            "CM400": "internship", "CM401": "internship", "CM402": "internship", "CM403": "internship"}

COURSE = re.compile(r"^([A-Z]{2,3}) (\d{3}E?)(?: \((C|concurrent)\))?$")


def prereq_key(desc):
    m = re.search(r"Prerequisites?:\s*(.*)$", desc)
    if not m:
        return None
    s = re.sub(r"\s*\(General Ed[^)]*\)\s*$", "", m.group(1).strip())
    return s.rstrip(".").strip()


def prereq_xml(items, indent):
    pad = " " * indent
    out = []
    courses = [i for i in items if isinstance(i, str) and COURSE.match(i)]
    generals = [i for i in items if isinstance(i, str) and not COURSE.match(i)]
    conj = [i for i in items if isinstance(i, tuple) and i[0] == "and"]
    disj = [i for i in items if isinstance(i, tuple) and i[0] == "or"]
    for c in courses:  # schema order: courses, generals, conjunctions, disjunctions
        subj, num, qual = COURSE.match(c).groups()
        attr = ' minimumGrade="C"' if qual == "C" else ' corequisite="true"' if qual == "concurrent" else ""
        out.append(f"{pad}<prerequisiteCourse{attr}><subject>{subj}</subject><number>{num}</number></prerequisiteCourse>")
    for g in generals:
        out.append(f"{pad}<prerequisiteGeneral>{escape(g)}</prerequisiteGeneral>")
    for kind, tag in ((conj, "prerequisiteConjunction"), (disj, "prerequisiteDisjunction")):
        for _, sub in kind:
            out.append(f"{pad}<{tag}>")
            out += prereq_xml(sub, indent + 2)
            out.append(f"{pad}</{tag}>")
    return out


def course_xml(c, start, end, years_seen):
    key = c["subject"] + c["number"]
    desc = c["description"]
    attrs = []
    if "Credit/No Credit" in desc:
        attrs.append('gradingType="CR/F"')
    if re.search(r"\bRepeatable\b", desc):
        attrs.append('repeatable="true"')
    hours = c["maxHours"]
    if re.search(r"Three credit hours of lecture and a weekly two[- ]hour laboratory session", desc):
        attrs += ['creditHoursLecture="3"', 'creditHoursLab="1"', 'contactHoursLab="2"']
    elif hours != 3:
        attrs += [f'creditHoursLecture="{hours}"']
    attrs.append(f'startYear="{start}"')
    if end:
        attrs.append(f'endYear="{end}"')
    span = years_seen[0] if len(years_seen) == 1 else f"{years_seen[0]} through {years_seen[-1]}"
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<course xmlns="https://csmp.missouriwestern.edu"' + "".join(" " + a for a in attrs) + ">",
           f"  <!-- Source: Washburn University undergraduate catalog, {span}. Placeholders to fill in are marked TODO. -->"]
    if c["minHours"] != c["maxHours"]:
        out.append(f"  <!-- Variable credit: {c['minHours']}-{hours} hours (recorded at the maximum). -->")
    out += ["  <college>CAS</college>",
            f"  <subject>{c['subject']}</subject>",
            f"  <number>{c['number']}</number>",
            f"  <title>{escape(c['title'])}</title>",
            "  <!-- TODO: placeholder; the catalog does not give the terms this course is offered. -->",
            "  <offered>discretion</offered>",
            f"  <scheduleType>{SCHEDULE.get(key, 'lecture')}</scheduleType>",
            f"  <catalogDescription>{escape(desc)}</catalogDescription>"]
    out += [f'  <courseAttribute code="{code}">{escape(ATTRIBUTE_NAMES[code])}</courseAttribute>' for code in c["codes"]]
    pre = PREREQS[prereq_key(desc)] if prereq_key(desc) is not None else []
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


TRACKED = ("title", "minHours", "maxHours", "description", "codes")


def versions(catalogs):
    """catalogs: {year: [course dict]} -> {key: [(course, [years])]} in year order."""
    years = sorted(catalogs)
    out = {}
    for y in years:
        for c in catalogs[y]:
            key = c["subject"] + c["number"]
            vs = out.setdefault(key, [])
            prev_year = years[years.index(y) - 1] if years.index(y) else None
            if vs and vs[-1][1][-1] == prev_year and all(vs[-1][0][f] == c[f] for f in TRACKED):
                vs[-1][1].append(y)
            else:
                vs.append((c, [y]))
    return years, out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("references")
    ap.add_argument("outdir")
    ap.add_argument("--force", action="store_true", help="overwrite existing course files")
    a = ap.parse_args()
    catalogs = {}
    for pdf in sorted(glob.glob(os.path.join(a.references, "*.pdf"))):
        m = re.match(r"^(\d{4}-\d{4})-.*undergraduate.*\.pdf$", os.path.basename(pdf), re.I)
        if m:
            courses = extract(pdf)
            # general education designations: the courses' attribute lists (2024-2025 on),
            # otherwise the catalog's general education course lists
            lists = {} if any(c["attributes"] for c in courses) else gened_list_codes(pdf)
            for c in courses:
                c["codes"] = attribute_codes(c["attributes"]) or lists.get(c["subject"] + c["number"], [])
            catalogs[m.group(1)] = courses
    if not catalogs:
        sys.exit("no catalogs found")
    unknown = {(c["subject"] + c["number"], prereq_key(c["description"]))
               for cs in catalogs.values() for c in cs
               if prereq_key(c["description"]) is not None and prereq_key(c["description"]) not in PREREQS}
    if unknown:
        sys.exit("prerequisite sentences missing from PREREQS:\n" + "\n".join(f"  {k}: {p!r}" for k, p in sorted(unknown)))
    years, vers = versions(catalogs)
    written = skipped = 0
    for key, vs in sorted(vers.items()):
        for i, (c, ys) in enumerate(vs):
            end = None if ys[-1] == years[-1] else ys[-1]
            name = f"{key}-{ys[0][:4]}"  # fall year of the version's first catalog
            path = os.path.join(a.outdir, name + ".xml")
            if os.path.exists(path) and not a.force:
                skipped += 1
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(course_xml(c, ys[0], end, ys))
            written += 1
    print(f"catalogs {years[0]} to {years[-1]}: {len(vers)} courses, "
          f"{sum(len(v) for v in vers.values())} versions; {written} files written, {skipped} skipped",
          file=sys.stderr)


if __name__ == "__main__":
    main()
