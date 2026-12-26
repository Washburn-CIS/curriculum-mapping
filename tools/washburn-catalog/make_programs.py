"""Create program files for the CIS department's programs from every Washburn
University undergraduate catalog in references/.

Usage (from the repo root):
  python3 -P tools/washburn-catalog/make_programs.py references/ programs/CAS/ [--dump DIR]

Catalogs are found by file name (references/YYYY-YYYY-undergraduate*.pdf). The
programs that follow the department's course list (degrees, concentrations,
minors, certificates) are read from their requirement tables with PyMuPDF:
rows are rebuilt from text on the same baseline, and indentation tells which
rows belong to a "Select one of the following" row.

Only CIS courses (AI and CM) are kept. Sections, "or" alternatives and choices
made up of courses from other departments are left out, with an XML comment
saying what was left out. Electives such as "CM 3XX Upper Division CM
electives" become choose/courseFilter rules; courses a footnote or paragraph
says do not count are excluded from those filters. The paragraphs around the
tables are kept as section descriptions. Requirements they state that other
programs share become programRef rules to the components that
make_components.py writes: general education hours -> GENED; "all requirements
for a Bachelor of Arts/Science, Associate of Arts degree" and (2020-2023) "the
Bachelor of Arts/Science University Requirements" -> CAS-BA, CAS-BS, CAS-AA;
"minimum 120 (60) credit hours required for graduation" and "the Associate of
Arts University Requirements" -> UNIV-BACHELOR (UNIV-ASSOCIATE). Requirements
of the program itself (the BS science/math concentration, transfer residency,
minor totals and upper-division hours) become requirement rules.

Versions work as for courses (make_courses.py): a program gets a new file
whenever its content changes from the previous catalog year, named for the fall
year of the version's first catalog (programs/CAS/CIS-BS-2020.xml,
programs/CAS/CIS-BS-2023.xml, ...), with startYear, endYear (unless current)
and supersedes. Existing files are overwritten.

--dump DIR writes each catalog's rebuilt rows to DIR for checking.

Requires PyMuPDF (pip install pymupdf) and extract_catalog.py next to this file.
"""
import argparse
import glob
import os
import re
import sys
from xml.sax.saxutils import escape, quoteattr

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_catalog import join_lines, norm  # noqa: E402

CIS = {"AI", "CM"}
TABLE_X = {"L": 37.0, "R": 6.4}  # x of table rows within each page column
PARA_X = {"L": 36.0, "R": 5.4}   # x of paragraphs
REQ_HEADS = {"Degree Requirements", "Minor Requirements", "Certificate Requirements"}
NUMBERS = {"three": 3, "six": 6, "nine": 9, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30}

COURSE = re.compile(r"^(or )?([A-Z]{2,4}) (\d{3}[A-Z]?)(/?)$")
WILDCARD = re.compile(r"^([A-Z]{2,4}) (XXX|\dXX)$")
CODE_ONLY = re.compile(r"^([A-Z]{2,4}) (\d{3}[A-Z]?)$")
HOURS = re.compile(r"^(\d+)(?:-(\d+))?$")
PROGRAM_NAME = re.compile(r"(,\s*(BA|BS|AA|Minor|Certificate)$|^(BA|BS|AA|Minor), )")


# ---------------------------------------------------------------- reading rows

class Row:
    def __init__(self, page, col, x, text, bold):
        self.page, self.col, self.x, self.text, self.bold = page, col, x, text, bold
        self.cells = [c.strip() for c in text.split(" | ")]

    def indent(self):
        return self.x - TABLE_X[self.col]

    def __repr__(self):
        return f"p{self.page} {self.col} x{self.x:5.1f} {'B' if self.bold else ' '} {self.text}"


def page_rows(page, pno):
    mid = page.rect.width / 2
    frags = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            txt = norm("".join(s["text"] for s in l["spans"])).strip()
            if not txt:
                continue
            x0, y0 = l["bbox"][0], l["bbox"][1]
            if y0 < 50 or y0 > page.rect.height - 30:  # running header/footer
                continue
            big = max(s["size"] for s in l["spans"])
            base = max(s["origin"][1] for s in l["spans"] if s["size"] >= big - 0.5)
            bold = any(s["flags"] & 16 for s in l["spans"])
            frags.append(("R" if x0 >= mid else "L", base, x0, txt, bold))
    frags.sort(key=lambda f: (f[0] == "R", f[1], f[2]))
    rows = []
    for col, base, x0, txt, bold in frags:  # same column and baseline: one row, cells ordered by x
        if rows and rows[-1][0] == col and abs(rows[-1][1] - base) < 1.5:
            rows[-1][3].append((x0, txt))
            rows[-1][4] = rows[-1][4] or bold
        else:
            rows.append([col, base, x0, [(x0, txt)], bold])
    out = []
    for col, base, x0, cells, bold in rows:
        cells.sort()
        left = 0 if col == "L" else mid
        out.append(Row(pno + 1, col, round(cells[0][0] - left, 1), " | ".join(t for _, t in cells), bold))
    return out


def department_rows(pdf):
    """Rows from the CIS "Course Offerings" heading to the next department."""
    doc = pymupdf.open(pdf)
    start = None
    for pno, page in enumerate(doc):
        t = norm(page.get_text())
        if "Course Offerings" in t and re.search(r"^(AI|CM) \d{3} +.+\(\d", t, re.M):
            start = pno
            break
    if start is None:
        raise SystemExit(f"{pdf}: no CIS Course Offerings page found")
    rows = []
    for pno in range(start, min(start + 14, len(doc))):
        rows += page_rows(doc[pno], pno)
    i = next(i for i, r in enumerate(rows) if r.text == "Course Offerings")
    rows = rows[i + 1:]
    end = next(i for i, r in enumerate(rows) if r.text.startswith("Website:") or (r.bold and r.text == "Faculty"))
    while heading_part(rows[end - 1]):  # the next department's heading
        end -= 1
    return rows[:end]


def heading_part(r):
    return r.bold and r.text not in REQ_HEADS and " | " not in r.text and not r.text.startswith(("Code", "Total Hours"))


def split_programs(rows):
    """[(name, rows)] for each program heading (consecutive bold rows ending in ', BS' etc.)."""
    progs, i = [], 0
    while i < len(rows):
        r = rows[i]
        if heading_part(r):
            j, parts = i, []
            while j < len(rows) and heading_part(rows[j]):
                parts.append(rows[j].text)
                j += 1
            name = re.sub(r"\s+", " ", " ".join(parts)).strip()
            if PROGRAM_NAME.search(name) and ("Computer Information" in name or "Certificate" in name):
                progs.append([name, []])
                i = j
                continue
        if progs:
            progs[-1][1].append(r)
        i += 1
    return progs


# ---------------------------------------------------------------- parsing a program

def hours_of(cells):
    for c in cells:
        m = HOURS.match(c)
        if m:
            return int(m.group(1)), int(m.group(2) or m.group(1))
    return None


def split_note(text):
    m = re.match(r"^(.*?)\s+([1-9])$", text)
    return (m.group(1), m.group(2)) if m else (text, None)


def strip_pages(s):
    return re.sub(r"\s*\(p\. ?\d+\)", "", s)


class Section:
    def __init__(self, header=None, notes=None):
        self.header, self.notes = header, notes
        self.header_hours = None
        self.stated = None
        self.text = []      # paragraph lines
        self.rules = []
        self.omitted = []   # comments for rules left out

    def description(self):
        return strip_pages(join_lines(self.text)) if self.text else None


def elective(title, code, hours, notes):
    upper = bool(re.search(r"upper division", title, re.I)) or (code and code[1] != "XXX")
    f = {"subject": (code[0] if code else "CM")}
    if upper:
        f.update(minNumber=300, maxNumber=499)
    return {"kind": "choose", "label": strip_pages(title), "minCredits": hours[0] if hours else None,
            "stated": hours, "notes": notes, "items": [], "filters": [f]}


def parse_program(name, rows):
    desc, sections, footnotes = [], [], {}
    total = None
    phase = "desc"
    cur = None
    open_choose = None    # current Select/Choose rule collecting indented rows
    last_course_list = None  # list holding the last rule, for "or" rows
    pending_xlist = None
    fn_cur = None
    prev_bold = False

    def new_section(header=None, notes=None):
        nonlocal cur, open_choose
        cur = Section(header, notes)
        sections.append(cur)
        open_choose = None
        return cur

    for r in rows:
        t = r.text
        if phase == "desc":
            if r.bold and t in REQ_HEADS:
                new_section(t)
                phase = "pre"
            elif t.startswith("Code |"):
                new_section(None)
                phase = "table"
            elif not r.bold:
                desc.append(t)
            continue
        if phase in ("pre", "post"):
            if t.startswith("Code |"):
                # a later table (e.g. a separate "Correlated Courses" list) needs a section of its own
                if phase == "post" and not (cur and not cur.rules):
                    new_section(None)
                phase = "table"
                continue
            if r.bold:
                if cur is not None and cur.header and not cur.text and not cur.rules and prev_bold:
                    cur.header += " " + t  # heading on two lines
                else:
                    new_section(t)
                fn_cur = None
                prev_bold = True
                continue
            prev_bold = False
            m = re.match(r"^([1-9])(?: (.+))?$", t)
            if phase == "post" and m and (m.group(2) is None or r.x <= PARA_X[r.col] + 1.5):
                fn_cur = m.group(1)
                footnotes[fn_cur] = [m.group(2)] if m.group(2) else []
                continue
            if fn_cur and r.x > PARA_X[r.col] + 3:
                footnotes[fn_cur].append(t)
                continue
            fn_cur = None
            if cur is None or cur.rules:
                new_section(None)
            cur.text.append(t)
            continue

        # ---- table rows
        cells = r.cells
        if t.startswith("Total Hours"):
            total = hours_of(cells[1:])
            phase = "post"
            cur = None
            continue
        if r.indent() < -0.5 and not r.bold:  # paragraph text: the table ended without a total
            phase = "post"
            new_section(None)
            cur.text.append(t)
            continue
        if cells[0] == "Subtotal":
            cur.stated = hours_of(cells[1:])
            continue
        if r.indent() > 30 or HOURS.match(t):  # wrapped title, stray hours
            continue
        if pending_xlist is not None:
            m = CODE_ONLY.match(cells[0])
            if m:
                pending_xlist["xlist"].append((m.group(1), m.group(2)))
                pending_xlist = None
                continue
            pending_xlist = None
        if open_choose is not None and t[:1].islower() and r.indent() < 5:  # wrapped choose label
            open_choose["label"] += " " + t
            continue
        if re.match(r"^(Select|Choose|Take)\b", cells[0]) and (cells[0].endswith(":") or hours_of(cells[1:])):
            label, notes = split_note(cells[0])
            hrs = hours_of(cells[1:])
            m = re.match(r"^(?:Select|Choose|Take) (one|two|three|four|both|at least one|\d+)\b(.*)", label)
            rule = {"kind": "choose", "label": strip_pages(label), "stated": hrs, "notes": notes,
                    "items": [], "filters": []}
            word = m.group(1) if m else None
            if word == "both":
                rule["kind"] = "allOf"
            elif word and re.search(r"credits?|hours", m.group(2).split("from")[0]):
                rule["minCredits"] = NUMBERS.get(word, int(word) if word.isdigit() else None)
            elif word:
                rule["minCourses"] = {"one": 1, "at least one": 1, "two": 2, "three": 3, "four": 4}.get(word)
            cur.rules.append(rule)
            open_choose, last_course_list = rule, cur.rules
            continue
        if r.bold:
            header, notes = split_note(cells[0])
            new_section(header, notes)
            cur.header_hours = hours_of(cells[1:])
            last_course_list = None
            continue
        target = cur.rules
        if open_choose is not None:
            if r.indent() >= 8:
                target = open_choose["items"]
            else:
                open_choose = None
        m = COURSE.match(cells[0])
        if m:
            rule = {"kind": "course", "subject": m.group(2), "number": m.group(3), "xlist": []}
            if m.group(4):
                pending_xlist = rule
            if m.group(1):  # "or" row: alternative to the previous rule
                prev = target[-1] if target else None
                if prev is None:
                    print(f"warning: {name}: 'or' row with nothing before it: {t}", file=sys.stderr)
                    target.append(rule)
                elif prev["kind"] == "anyOf":
                    prev["items"].append(rule)
                else:
                    target[-1] = {"kind": "anyOf", "items": [prev, rule]}
            else:
                target.append(rule)
            continue
        m = WILDCARD.match(cells[0])
        if m:
            title, notes = split_note(cells[1] if len(cells) > 1 and not HOURS.match(cells[1]) else cells[0])
            target.append(elective(title, (m.group(1), m.group(2)), hours_of(cells[1:]), notes))
            continue
        if re.search(r"elective|coursework|CM Course", cells[0], re.I):
            title, notes = split_note(cells[0])
            target.append(elective(title, None, hours_of(cells[1:]), notes))
            continue
        print(f"warning: {name}: unrecognized row: {r!r}", file=sys.stderr)

    # a bold "Approved CM Electives 1 | 12" heading with no rows is itself the elective
    for s in sections:
        if not s.rules and s.header_hours and s.header and re.search(r"elective", s.header, re.I):
            s.rules.append(elective(s.header, None, s.header_hours, s.notes))
            s.notes = None
    fns = {k: strip_pages(join_lines(v)) for k, v in footnotes.items()}
    return {"name": name, "description": strip_pages(join_lines(desc)) if desc else None,
            "sections": sections, "total": total, "footnotes": fns}


# ---------------------------------------------------------------- CIS-only filtering

def is_cis(rule):
    if rule["kind"] == "course":
        return rule["subject"] in CIS
    return True


def describe(rule):
    if rule["kind"] == "course":
        return f"{rule['subject']} {rule['number']}" + "".join(f"/{s} {n}" for s, n in rule["xlist"])
    if rule["kind"] == "anyOf":
        return " or ".join(describe(i) for i in rule["items"])
    return rule.get("label") or rule["kind"]


def cis_only(rules, omitted):
    out = []
    for rule in rules:
        k = rule["kind"]
        if k == "course":
            if is_cis(rule):
                out.append(rule)
            else:
                omitted.append(describe(rule))
        elif k == "anyOf":
            if all(i["kind"] != "course" or is_cis(i) for i in rule["items"]):
                out.append(rule)
            else:
                omitted.append(describe(rule))
        elif k in ("choose", "allOf"):
            dropped = []
            items = cis_only(rule["items"], dropped)
            if not items and not rule["filters"]:
                omitted.append(f"{rule['label']} ({describe_hours(rule['stated'])}): "
                               + ", ".join(describe(i) for i in rule["items"]) if rule["items"]
                               else f"{rule['label']} ({describe_hours(rule['stated'])})")
                continue
            rule = dict(rule, items=items, dropped=dropped)
            out.append(rule)
        else:
            out.append(rule)
    return out


def describe_hours(h):
    if not h:
        return "hours not stated"
    return f"{h[0]} hours" if h[0] == h[1] else f"{h[0]}-{h[1]} hours"


# ---------------------------------------------------------------- requirements stated in paragraphs

def word_num(w):
    return int(w) if w.isdigit() else NUMBERS.get(w.lower())


DEGREE_COMPONENTS = {"Bachelor of Arts": "CAS-BA", "Bachelor of Science": "CAS-BS", "Associate of Arts": "CAS-AA"}


def narrative_requirements(text):
    reqs = []
    # requirements shared with other programs -> programRef to a component (make_components.py)
    m = re.search(r"(\d+)-(\d+) hours of General Education", text)
    if m:
        reqs.append(("ref", "GENED", m.group(0)))
    m = re.search(r"all requirements for an? (.+?) degree", text)
    if m and m.group(1) in DEGREE_COMPONENTS:
        reqs.append(("ref", DEGREE_COMPONENTS[m.group(1)],
                     f"All requirements for a{'n' if m.group(1)[0] in 'AEIOU' else ''} {m.group(1)} degree"))
    m = re.search(r"minimum (\d+) credit hours required for graduation", text)
    if m:
        reqs.append(("ref", "UNIV-BACHELOR" if int(m.group(1)) >= 120 else "UNIV-ASSOCIATE",
                     f"Minimum {m.group(1)} credit hours required for graduation"))
    m = re.search(r"Students must also meet the (.+?) University Requirements\.", text)
    if m and m.group(1) in DEGREE_COMPONENTS:
        reqs.append(("ref", "UNIV-ASSOCIATE" if m.group(1).startswith("Associate") else DEGREE_COMPONENTS[m.group(1)],
                     m.group(0)))
    m = re.search(r"A (\d+)-hour concentration in .+?(?= Transfer students|$)", text)
    if m:
        reqs.append(("concentration", {"minCredits": m.group(1)}, m.group(0).strip()))
    m = re.search(r"Transfer students must complete at least (\w+) upper division hours in .+? from Washburn University\.", text)
    if m:
        reqs.append(("residency", {"minCredits": word_num(m.group(1))}, m.group(0)))
    m = re.search(r"consists of (at least )?(\d+) hours of (.+?) coursework, including at least (\w+) upper division hours", text)
    if m:
        reqs.append(("totalCredits", {"minCredits": m.group(2)},
                     f"{(m.group(1) or '').capitalize()}{m.group(2)} hours of {m.group(3)} coursework".strip()))
        reqs.append(("upperDivision", {"minCredits": word_num(m.group(4))}, f"At least {m.group(4)} upper division hours"))
    return reqs


def excluded_courses(texts):
    out = []
    for t in texts:
        for sent in re.split(r"(?<=\.)\s+", t):
            if re.search(r"not count", sent):
                for s, n in re.findall(r"\b(AI|CM) (\d{3})\b", sent):
                    if (s, n) not in out:
                        out.append((s, n))
    return out


# ---------------------------------------------------------------- program identity

def classify(name):
    deg = re.search(r"\b(BA|BS|AA)\b", name)
    if "Certificate" in name:
        return ("AI-CERT" if "Artificial" in name else "CYBER-CERT"), "certificate", None, None
    if "Minor" in name:
        return ("CIS-DF-MINOR" if "Forensics" in name else "CIS-MINOR"), "minor", None, None
    d = deg.group(1)
    if "Forensics" in name:
        return f"CIS-DF-{d}", "degree", d, f"CIS-{d}"
    if "Data Science" in name:
        return f"CIS-DS-{d}", "degree", d, f"CIS-{d}"
    return f"CIS-{d}", "degree", d, None


# ---------------------------------------------------------------- XML

def attrs(**kw):
    return "".join(f" {k}={quoteattr(str(v))}" for k, v in kw.items() if v not in (None, "", []))


def hours_attrs(h, prefix="stated"):
    if not h:
        return {}
    return {f"{prefix}MinHours": h[0], f"{prefix}MaxHours": h[1] if h[1] != h[0] else None}


def rule_xml(rule, pad, excludes):
    k = rule["kind"]
    out = []
    if k == "course":
        inner = f"<subject>{rule['subject']}</subject><number>{rule['number']}</number>"
        inner += "".join(f"<crossListed><subject>{s}</subject><number>{n}</number></crossListed>" for s, n in rule["xlist"])
        out.append(f"{pad}<course>{inner}</course>")
    elif k == "anyOf":
        out.append(f"{pad}<anyOf>")
        for i in rule["items"]:
            out += rule_xml(i, pad + "  ", excludes)
        out.append(f"{pad}</anyOf>")
    elif k in ("choose", "allOf"):
        a = {"label": rule.get("label")}
        if k == "choose":
            a.update(minCourses=rule.get("minCourses"), minCredits=rule.get("minCredits"))
        a.update(hours_attrs(rule.get("stated")))
        a["notes"] = rule.get("notes")
        out.append(f"{pad}<{k}{attrs(**a)}>")
        if rule.get("dropped"):
            out.append(f"{pad}  <!-- Options outside the department left out: {escape(', '.join(rule['dropped']))}. -->")
        for i in rule["items"]:
            out += rule_xml(i, pad + "  ", excludes)
        for f in rule["filters"]:
            ex = [(s, n) for s, n in excludes if s == f["subject"]
                  and f.get("minNumber", 0) <= int(n) <= f.get("maxNumber", 999)]
            fa = attrs(subject=f["subject"], minNumber=f.get("minNumber"), maxNumber=f.get("maxNumber"))
            if ex:
                out.append(f"{pad}  <courseFilter{fa}>")
                out += [f"{pad}    <exclude><subject>{s}</subject><number>{n}</number></exclude>" for s, n in ex]
                out.append(f"{pad}  </courseFilter>")
            else:
                out.append(f"{pad}  <courseFilter{fa}/>")
        out.append(f"{pad}</{k}>")
    return out


def program_body(p):
    """Program XML without the version attributes; returns (attribute dict, body lines)."""
    code, ptype, degree, base = classify(p["name"])
    a = {"code": code, "name": p["name"], "type": ptype, "degree": degree, "base": base,
         "college": "CAS", "department": "Computer Information Sciences"}
    a.update(hours_attrs(p["total"]))
    texts = [s.description() or "" for s in p["sections"]] + list(p["footnotes"].values())
    excludes = excluded_courses(texts)
    body = []
    if p["description"]:
        body.append(f"  <description>{escape(p['description'])}</description>")
    for s in p["sections"]:
        omitted = []
        rules = cis_only(s.rules, omitted)
        d = s.description()
        reqs = narrative_requirements(d) if d else []
        label = f'"{s.header}"' if s.header else "untitled section"
        if not rules and not d:
            if s.rules or s.stated:  # a heading alone (e.g. "Degree Requirements" right above the table) is dropped quietly
                body.append(f"  <!-- Section {escape(label)} ({describe_hours(s.stated)}) left out: no CIS courses. -->")
            continue
        body.append(f"  <section{attrs(header=s.header, **hours_attrs(s.stated), notes=s.notes)}>")
        if d:
            body.append(f"    <description>{escape(d)}</description>")
        for typ, ra, text in reqs:
            if typ == "ref":
                body.append(f"    <programRef ref=\"{ra}\">{escape(text)}</programRef>")
            else:
                body.append(f"    <requirement{attrs(type=typ, **ra)}>{escape(text)}</requirement>")
        if omitted:
            body.append(f"    <!-- Outside the department, left out: {escape('; '.join(omitted))}. -->")
        for rule in rules:
            body += rule_xml(rule, "    ", excludes)
        body.append("  </section>")
    for k in sorted(p["footnotes"]):
        body.append(f"  <footnote id=\"{k}\">{escape(p['footnotes'][k])}</footnote>")
    return a, body


def write_program(path, a, body, years, end, supersedes):
    span = years[0] if len(years) == 1 else f"{years[0]} through {years[-1]}"
    a = dict(a, startYear=years[0], endYear=end, supersedes=supersedes)
    order = ["code", "name", "type", "degree", "base", "college", "department", "startYear", "endYear",
             "supersedes", "statedMinHours", "statedMaxHours"]
    head = "<program xmlns=\"https://csmp.missouriwestern.edu\"" + attrs(**{k: a.get(k) for k in order}) + ">"
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', head,
             f"  <!-- Source: Washburn University undergraduate catalog, {span}. CIS (AI and CM) courses only:"
             " requirements met with other departments' courses are left out. -->"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines + body + ["</program>"]) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("references")
    ap.add_argument("outdir")
    ap.add_argument("--dump", help="write each catalog's rebuilt rows to this directory")
    a = ap.parse_args()
    catalogs = {}
    for pdf in sorted(glob.glob(os.path.join(a.references, "*.pdf"))):
        m = re.match(r"^(\d{4}-\d{4})-.*undergraduate.*\.pdf$", os.path.basename(pdf), re.I)
        if not m:
            continue
        rows = department_rows(pdf)
        if a.dump:
            with open(os.path.join(a.dump, m.group(1) + ".rows.txt"), "w") as f:
                f.write("\n".join(map(repr, rows)) + "\n")
        catalogs[m.group(1)] = [parse_program(n, rs) for n, rs in split_programs(rows)]
    years = sorted(catalogs)
    versions = {}  # code -> [(attrs, body, [years])]
    for y in years:
        for p in catalogs[y]:
            at, body = program_body(p)
            vs = versions.setdefault(at["code"], [])
            prev = years[years.index(y) - 1] if years.index(y) else None
            if vs and vs[-1][2][-1] == prev and (vs[-1][0], vs[-1][1]) == (at, body):
                vs[-1][2].append(y)
            else:
                vs.append((at, body, [y]))
    os.makedirs(a.outdir, exist_ok=True)
    n = 0
    for code, vs in sorted(versions.items()):
        prev_name = None
        for at, body, ys in vs:
            name = f"{code}-{ys[0][:4]}"
            write_program(os.path.join(a.outdir, name + ".xml"), at, body, ys,
                          None if ys[-1] == years[-1] else ys[-1], prev_name)
            prev_name = name
            n += 1
    print(f"catalogs {years[0]} to {years[-1]}: {len(versions)} programs, {n} versions written", file=sys.stderr)


if __name__ == "__main__":
    main()
