"""Create component programs (type="component") from every Washburn University
undergraduate catalog in references/: requirement sets that degree programs
include with programRef.

Usage (from the repo root):
  python3 -P tools/washburn-catalog/make_components.py references/ programs/

Components (code: catalog section; folder):
  UNIV-BACHELOR  University Requirements Common to All Bachelor Degrees   programs/UNIV/
  UNIV-ASSOCIATE University Requirements Common to All Associate Degrees  programs/UNIV/
                 (with the additional AS/AA/ALS and AAS requirements)
  GENED          General Education: before 2024-2025 the distribution     programs/UNIV/
                 requirements and the rules for specific degrees, from
                 2024-2025 on the KBOR-aligned requirements
  CAS-BA         College of Arts and Sciences: Bachelor of Arts           programs/CAS/
  CAS-BS         College of Arts and Sciences: Bachelor of Science        programs/CAS/
  CAS-AA         College of Arts and Sciences: Associate Degrees          programs/CAS/

Each catalog section becomes one or more program sections. Rules that apply only
to some degrees get appliesTo (BA, BS, AA, ..., or "bachelor"/"associate").
Every numbered or bulleted requirement becomes a rule:
  - named courses become course/anyOf/allOf/choose rules ("WU 101 ... or HN 101",
    "EN 300, EN 308, or EN 312"); "or higher" and "a course with ... as a
    prerequisite" alternatives become requirement rules inside the anyOf;
  - general education hours become choose rules over courseFilter/@courseAttribute
    (KBOR areas KSHU, KSNS, ...; before 2024-2025 groups GEHU, GENS, GESS);
  - "All general education requirements" becomes programRef GENED;
  - anything else becomes a typed requirement with its full text.
Text that states no requirement (introductions, notes, lists of degrees) is kept
as the section description. Page references "(p. 49)" are removed.

Versions work as for courses and programs: a new file whenever a component's
content changes from the previous catalog year, named for the fall year of the
version's first catalog (programs/UNIV/GENED-2024.xml), with startYear, endYear
(unless current) and supersedes. Existing files are overwritten.

Requires PyMuPDF (pip install pymupdf) and the other scripts in this folder.
"""
import argparse
import glob
import os
import re
import sys
from xml.sax.saxutils import escape, quoteattr

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_catalog import GENED_AREAS, join_lines, norm  # noqa: E402
from make_programs import page_rows  # noqa: E402

COMPONENTS = {
    # code: (folder, name, college, [(start heading, end heading, first page)])
    "UNIV-BACHELOR": ("UNIV", "University Requirements Common to All Bachelor Degrees", None,
                      [(r"^University Requirements Common to All Bachelor", r"University Requirements Common to All Associate", 0)]),
    "UNIV-ASSOCIATE": ("UNIV", "University Requirements Common to All Associate Degrees", None,
                       [(r"^University Requirements Common to All Associate", r"^General Education Statement", 0)]),
    "GENED": ("UNIV", "General Education", None,
              [(r"^General Education (Distribution )?Requirements$",
                r"General Education Distribution Approved|KBOR General Education Courses|^Gen Ed AY|\(KSEN\)", 0),
               (r"^General Education Requirements for Specific", r"^Academic Programs", 0)]),
    "CAS-BA": ("CAS", "Bachelor of Arts (College of Arts and Sciences)", "CAS",
               [(r"^Bachelor of Arts( \(BA\)| Degree)$", r".", 60)]),
    "CAS-BS": ("CAS", "Bachelor of Science (College of Arts and Sciences)", "CAS",
               [(r"^Bachelor of Science( \(BS\)| Degree)$", r".", 60)]),
    "CAS-AA": ("CAS", "Associate Degrees (College of Arts and Sciences)", "CAS",
               [(r"^Associate Degrees$", r".", 60)]),
}

MARK = re.compile(r"^(\d+\.|[a-h]\.|•)\s+")
NUMBERS = {"three": 3, "six": 6, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20,
           "thirty": 30, "forty-two": 42, "forty-five": 45, "sixty": 60, "seventy-two": 72, "eighty": 80,
           "eighty-four": 84, "ninety": 90}
DEGREES = [  # longest names first; matched case-insensitively in section headings
    (r"Bachelor of Science in Nursing", "BSN"), (r"Bachelor of Science", "BS"), (r"Bachelor of Arts", "BA"),
    (r"Bachelor of Applied Science", "BAS"), (r"Bachelor of Business Administration", "BBA"),
    (r"Bachelor of Criminal Justice", "BCJ"), (r"Bachelor of Fine Arts", "BFA"), (r"Bachelor of Health Science", "BHS"),
    (r"Bachelor of Legal Studies", "BLS"), (r"Bachelor of Music with a major in Education or Performance", "BM"),
    (r"Bachelor of Musical Arts", "BMA"), (r"Bachelor of Integrated Studies", "BIS"),
    (r"Bachelor of Public Administration", "BPA"), (r"Bachelor of Education", "BEd"), (r"Bachelor of Social Work", "BSW"),
    (r"all baccalaureate", "bachelor"), (r"Associate of Applied Science", "AAS"), (r"Associate of Science", "AS"),
    (r"Associate of Arts?", "AA"), (r"Associate of Liberal Studies", "ALS"),
]
# general education areas named in requirement text -> course attribute code
AREA_CODES = [
    (r"Arts and Humanities", "KSHU", "GEHU"), (r"Natural Sciences? and Mathematics", None, "GENS"),
    (r"Natural Sciences?", "KSNS", "GENS"), (r"Social Sciences?", "KSSS", "GESS"),
    (r"Communications?", "KSCN", None), (r"Inclusion and Belonging", "KSIB", None),
    (r"Scientific (?:Reasoning and )?Literacy", "KSSR", None), (r"English", "KSEN", None),
    (r"Math(?:ematics)? (?:and|or) Statistics", "KSMA", None),
]


def word_num(w):
    w = w.lower()
    return int(w) if w.isdigit() else NUMBERS.get(w)


def strip_pages(s):
    return re.sub(r"\s*\(p\. ?\d+\)", "", s)


# ---------------------------------------------------------------- reading sections

def catalog_items(doc):
    """[[kind, text, page, indent]] for pages 15-140; consecutive bold rows on a page form one heading.
    indent is x within the page column, paragraphs at 0."""
    items = []
    for pno in range(15, min(140, len(doc))):
        for r in page_rows(doc[pno], pno):
            kind = "H" if r.bold and not MARK.match(r.text) and not r.text.startswith("Note") else "T"
            if kind == "H" and items and items[-1][0] == "H" and items[-1][2] == r.page \
                    and not (items[-1][1].endswith("Degrees") and re.match(r"(Bachelor|Associate) of", r.text)):
                items[-1][1] += " " + r.text
            else:
                items.append([kind, r.text, r.page, r.x - (36.0 - 5.4 if r.col == "L" else 0) - 5.4])
    return items


def section_rows(items, start, end, after):
    s = None
    for i, it in enumerate(items):
        if s is None and it[0] == "H" and re.search(start, it[1]) and it[2] > after:
            s = i
        elif s is not None and it[0] == "H" and re.search(end, it[1]):
            return items[s:i]
    return []


def structure(rows):
    """Group rows into sections: [{"header", "blocks": [("P", text) | ("I", text, [subitems]) | ("N", text)]}]."""
    sections, cur, last = [], None, None
    notes = False
    for kind, text, page, x in rows:
        if kind == "H":
            cur = {"header": text, "blocks": []}
            sections.append(cur)
            last, notes = None, False
            continue
        m = MARK.match(text)
        is_para_x = abs(x) < 0.8  # x is the indent within the page column
        if m:
            body = text[m.end():]
            sub = x >= 15  # paragraphs at 0, items at 3-8, wrapped item lines at ~14, sub-items at 17+
            if notes:
                cur["blocks"].append(["N", body])
                last = cur["blocks"][-1]
            elif sub and last and last[0] == "I":
                last[2].append(body)
            else:
                cur["blocks"].append(["I", body, []])
                last = cur["blocks"][-1]
            continue
        if last and not is_para_x:  # wrapped line of the previous item or paragraph
            if last[0] == "I" and last[2]:
                last[2][-1] = join_lines([last[2][-1], text])
            else:
                last[1] = join_lines([last[1], text])
            continue
        if last and last[0] == "P" and not re.search(r"[.:]$", last[1]):
            last[1] = join_lines([last[1], text])
            continue
        cur["blocks"].append(["P", text])
        last = cur["blocks"][-1]
        notes = bool(re.search(r"Notes?( on requirements? above)?:$", text))
    for s in sections:
        for b in s["blocks"]:
            b[1] = strip_pages(b[1])
            if b[0] == "I":
                b[2] = [strip_pages(t) for t in b[2]]
    return sections


# ---------------------------------------------------------------- rules

COURSE = re.compile(r"\b([A-Z]{2,4}) (\d{3}[A-Z]?)\b")


def course_groups(text):
    """Course codes in text, grouped: codes joined by "or" (or by commas in an "or" list) form one
    group of alternatives; "and" starts a new group. Returns [[(subj, num), ...], ...] and
    per-group extra alternatives ("or higher", "a course with X as a prerequisite")."""
    ms = list(COURSE.finditer(text))
    groups, extras = [], []
    for i, m in enumerate(ms):
        code = (m.group(1), m.group(2))
        sep = text[ms[i - 1].end():m.start()] if i else None
        if i and not re.search(r"\band\b", sep) and (re.search(r"\bor\b|,", sep)):
            if code not in groups[-1]:
                groups[-1].append(code)
        else:
            groups.append([code])
            extras.append([])
        tail = text[m.end():ms[i + 1].start() if i + 1 < len(ms) else len(text)]
        if re.match(r"^[^,;.()]*?\bor higher\b", tail):
            extras[-1].append(f"A course above {m.group(1)} {m.group(2)}")
        m2 = re.search(r"or a course with$", tail.strip())
        if m2 and i + 1 < len(ms):
            after = text[ms[i + 1].end():]
            if re.match(r"^[^.;]*? as a prerequisite", after):
                extras[-1].append(f"A course with {ms[i + 1].group(1)} {ms[i + 1].group(2)} as a prerequisite")
    return list(zip(groups, extras))


def area_choose(n, area, pre2024, label=None, max_n=None):
    for pat, ks, ge in AREA_CODES:
        if re.fullmatch(pat, area, re.I):
            code = ge if pre2024 else ks
            if code:
                return {"kind": "choose", "minCredits": n, "maxCredits": max_n, "label": label or f"{area}",
                        "filters": [code]}
    return None


def gened_chooses(text, pre2024):
    """General education hours stated in a requirement -> choose rules over attribute filters."""
    out = []
    m = re.search(r"\b(\w+) hours in each of the (?:three )?distribution group", text, re.I)
    if m and word_num(m.group(1)):
        n = word_num(m.group(1))
        return [area_choose(n, a, True) for a in ("Arts and Humanities", "Natural Sciences and Mathematics", "Social Sciences")]
    pats = [r"\b(\d+|[A-Za-z]+)(?:-(\d+))? (?:credit )?hours,? (?:in|of|from) (?:the )?(Arts and Humanities|Social Sciences|Natural Sciences and Mathematics|Natural Science)",
            r"in the (Social Sciences), students must complete (\d+) hours"]
    for i, pat in enumerate(pats):
        for m in re.finditer(pat, text):
            if i == 0:
                n, mx, area = word_num(m.group(1)), m.group(2), m.group(3)
            else:
                area, n, mx = m.group(1), int(m.group(2)), None
            if n:
                c = area_choose(n, area, pre2024, max_n=int(mx) if mx else None)
                if c and not any(o["filters"] == c["filters"] for o in out):
                    out.append(c)
    return out


def classify(text):
    """(requirement type, numeric attributes) for a requirement stated in words."""
    t = text.lower()
    m = re.search(r"\b(\d+|" + "|".join(NUMBERS) + r")(?:-\d+)? (?:semester |credit )?hours?\b", t)
    n = word_num(m.group(1)) if m else None
    if re.search(r"grade point average|grade average", t):
        g = re.search(r"(\d\.\d)", t)
        return "minimumGPA", {"minimumGPA": g.group(1) if g else None}
    if re.search(r"a major consisting of", t):
        mx = re.search(r"no more than (\d+)", t)
        return "other", {"minCredits": n, "maxCredits": int(mx.group(1)) if mx else None}
    if re.search(r"no more than|maximum|limited to", t) and n:
        return "distribution", {"maxCredits": n}
    if re.search(r"outside the major|college of arts and sciences", t) and n:
        return "distribution", {"minCredits": n}
    if re.search(r"(grade of )?['‘“]?c['’”]? (grade )?or better|minimum grade of c", t) and not re.search(r"\bconcentration chosen", t):
        return "minimumGrade", {"minimumGrade": "C"}
    if re.search(r"must be graded|graded basis", t) and not re.match(r"^a minimum of \d+ hours, ", t):
        return "other", {"minCredits": n}
    if re.search(r"concentration", t):
        c = re.search(r"\b(\d+|[a-z-]+?)[- ]hour concentration", t)
        return "concentration", {"minCredits": word_num(c.group(1)) if c else None}
    if re.search(r"languages? offered|foreign language", t):
        return "proficiency", {}
    if re.search(r"earned from washburn|from washburn university|at washburn", t) and re.search(r"last|earned", t):
        r = re.search(r"at least (\d+|[a-z-]+) (?:must|hours|of)", t)
        return "residency", {"minCredits": word_num(r.group(1)) if r else None}
    if re.match(r"^a minimum of \d+ (semester |credit )?hours", t) and n:
        return "totalCredits", {"minCredits": n}
    if re.search(r"upper division|300-400|300 or 400", t) and n:
        return "upperDivision", {"minCredits": n}
    if re.search(r"general education", t) and n:
        r = re.search(r"\b(\d+)-(\d+) hours", t)
        return "generalEducation", {"minCredits": n, "maxCredits": int(r.group(2)) if r else None}
    if re.search(r"(grade of )?['‘“]?c['’”]? (grade )?or better|minimum grade of c", t):
        return "minimumGrade", {"minimumGrade": "C"}
    return "other", {}


def first_sentence(text):
    m = re.match(r"^(.+?[.:])(\s|$)", text)
    return m.group(1) if m else text


def item_rules(text, subs, pre2024):
    """Rules for one requirement (item text, sub-items)."""
    full = text + ("" if not subs else " " + " ".join(f"• {s}" for s in subs))
    if re.search(r"All general education requirements", text):
        return [{"kind": "programRef", "ref": "GENED", "text": text}]
    # general education area hours (KBOR: "6 credit hours of Social Sciences courses"; sub-items a/b)
    chooses = gened_chooses(full, pre2024)
    area_subs = [s for s in subs if re.match(r"^\d+ credit hours? from (.+?) distribution area", s)]
    if area_subs:
        chooses = []
        for s in area_subs:
            m = re.match(r"^(\d+) credit hours? from (.+?) distribution area", s)
            c = area_choose(int(m.group(1)), m.group(2), pre2024, label=re.sub(r"(,? and|\.)$", "", s))
            if c:
                chooses.append(c)
    if not chooses and subs and all(len(s) < 40 for s in subs) and re.search(r"from (three|\w+) of the following areas", text):
        m = re.search(r"At least (\d+) hours", text)
        filters = [c["filters"][0] for s in subs for c in [area_choose(0, re.sub(r"[.,;]$", "", s).strip(), pre2024)] if c]
        return [{"kind": "choose", "minCredits": int(m.group(1)) if m else None, "label": full, "filters": filters}]
    if chooses and not COURSE.search(text):
        typ = "distribution"
        rules = [dict(c) for c in chooses]
        if len(rules) == 1 and not subs:
            rules[0]["label"] = text
            return rules
        return [{"kind": "allOf", "label": full, "items": rules}]
    groups = course_groups(text)
    # a course mentioned only as the prerequisite of an alternative is not a requirement itself
    if groups and not re.search(r"exempt|enroll in", first_sentence(text)) or (groups and re.match(r"^(Complete )?WU 101", text)):
        grade = "C" if re.search(r"grade of C or better|minimum grade of C|with a grade of C", text) else None
        rules = []
        for g, extra in groups:
            courses = [{"kind": "course", "subject": s, "number": n, "grade": grade} for s, n in g]
            if len(courses) == 1 and not extra:
                rules.append(courses[0])
            elif re.search(r"\b(and)\b", text) and len(g) > 1 and not re.search(r"\bor\b", text):
                rules += courses
            else:
                rules.append({"kind": "anyOf", "items": courses + [{"kind": "requirement", "type": "other", "attrs": {},
                                                                     "text": e} for e in extra]})
        label = first_sentence(text)
        rest = full[len(label):].strip()
        if rest:
            rules.append({"kind": "requirement", "type": "other", "attrs": {}, "text": rest})
        if len(rules) == 1 and rules[0]["kind"] == "anyOf":
            rules[0]["label"] = label
            return rules
        if len(rules) == 1 and rules[0]["kind"] == "course":
            return rules
        if re.search(r"\(EN 300, EN 308, or EN 312\)|\(([A-Z]{2} \d{3}, )+(or )?[A-Z]{2} \d{3}\)", text) and len(rules) == 1:
            r = rules[0]
            return [{"kind": "choose", "minCourses": 1, "label": label, "items": r["items"] if r["kind"] == "anyOf" else [r]}]
        return [{"kind": "allOf", "label": label, "items": rules}]
    typ, attrs = classify(text)
    return [{"kind": "requirement", "type": typ, "attrs": attrs, "text": full}]


def descriptive(text):
    """An item or paragraph that states no requirement: a definition list entry, a degree list entry,
    an introduction, advice."""
    t = text.strip()
    if re.search(r"(:|;|; and|;)$", t) and not re.search(r"\d", t) and len(t) < 70:
        return True
    if len(t) < 40 and not re.search(r"\d", t):
        return True
    if re.fullmatch(r"[A-Z][\w ,&()-]+\((AA|AS|ALS|AAS)\)", t):
        return True
    if re.match(r"^(Each candidate|The following|Students should check|The individual student|In addition to offering|"
                r"Washburn['’]s General Education|Beginning in academic year|See also|Notes)", t):
        return True
    return False


def section_rules(sec, pre2024):
    """(description paragraphs, rules) for one structured section."""
    desc, rules = [], []
    for b in sec["blocks"]:
        if b[0] == "N":
            desc.append(b[1])
            continue
        text, subs = b[1], (b[2] if b[0] == "I" else [])
        if b[0] == "P":
            states = re.search(r"\b(must|required|requirement|minimum of|at least|no more than|may not|cannot|"
                               r"will not|is limited|are limited)\b", text, re.I)
            if descriptive(text) or not states:
                desc.append(text)
                continue
            # a paragraph stating several requirements: one rule per sentence
            for sent in re.split(r"(?<=[.])\s+(?=[A-Z])", text):
                if re.search(r"\b(must|required|requirement|minimum of|at least|no more than|may not|cannot|"
                             r"will not|limited)\b", sent, re.I) or COURSE.search(sent):
                    rules += item_rules(sent, [], pre2024)
                else:
                    desc.append(sent)
            continue
        if descriptive(text) and not subs and not re.search(r"general education requirements", text, re.I):
            desc.append(text)
            continue
        rules += item_rules(text, subs, pre2024)
    return desc, rules


def applies_to(header):
    if not header:
        return None
    h, out = header, []
    for pat, abbr in DEGREES:
        if re.search(pat, h, re.I):
            out.append(abbr)
            h = re.sub(pat, "", h, flags=re.I)
    return out or None


# ---------------------------------------------------------------- XML

def attrs(**kw):
    return "".join(f" {k}={quoteattr(str(v))}" for k, v in kw.items() if v not in (None, "", []))


def rule_xml(rule, pad):
    k = rule["kind"]
    if k == "course":
        return [f"{pad}<course{attrs(minimumGrade=rule.get('grade'))}><subject>{rule['subject']}</subject>"
                f"<number>{rule['number']}</number></course>"]
    if k == "requirement":
        return [f"{pad}<requirement{attrs(type=rule['type'], **rule['attrs'])}>{escape(rule['text'])}</requirement>"]
    if k == "programRef":
        return [f"{pad}<programRef ref=\"{rule['ref']}\">{escape(rule['text'])}</programRef>"]
    a = {"label": rule.get("label")}
    if k == "choose":
        a.update(minCourses=rule.get("minCourses"), minCredits=rule.get("minCredits"), maxCredits=rule.get("maxCredits"))
    out = [f"{pad}<{k}{attrs(**a)}>"]
    for i in rule.get("items", []):
        out += rule_xml(i, pad + "  ")
    for code in rule.get("filters", []):
        out.append(f"{pad}  <courseFilter courseAttribute=\"{code}\"/>")
    out.append(f"{pad}</{k}>")
    return out


def component_body(code, sections, pre2024):
    body = []
    for sec in sections:
        desc, rules = section_rules(sec, pre2024)
        if not desc and not rules:
            continue
        header = sec["header"]
        body.append(f"  <section{attrs(header=header, appliesTo=' '.join(applies_to(header) or []) if code == 'GENED' or code == 'UNIV-ASSOCIATE' else None)}>")
        if desc:
            body.append(f"    <description>{escape(' '.join(desc))}</description>")
        for r in rules:
            body += rule_xml(r, "    ")
        body.append("  </section>")
    return body


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("references")
    ap.add_argument("outdir")
    a = ap.parse_args()
    catalogs = {}
    for pdf in sorted(glob.glob(os.path.join(a.references, "*.pdf"))):
        m = re.match(r"^(\d{4}-\d{4})-.*undergraduate.*\.pdf$", os.path.basename(pdf), re.I)
        if m:
            catalogs[m.group(1)] = catalog_items(pymupdf.open(pdf))
    years = sorted(catalogs)
    for code, (folder, name, college, ranges) in COMPONENTS.items():
        versions = []
        for y in years:
            rows = []
            for start, end, after in ranges:
                rows += section_rows(catalogs[y], start, end, after)
            if not rows:
                print(f"warning: {code}: not found in {y}", file=sys.stderr)
                continue
            body = component_body(code, structure(rows), int(y[:4]) < 2024)
            prev = years[years.index(y) - 1] if years.index(y) else None
            if versions and versions[-1][1][-1] == prev and versions[-1][0] == body:
                versions[-1][1].append(y)
            else:
                versions.append((body, [y]))
        os.makedirs(os.path.join(a.outdir, folder), exist_ok=True)
        prev_name = None
        for body, ys in versions:
            fname = f"{code}-{ys[0][:4]}"
            span = ys[0] if len(ys) == 1 else f"{ys[0]} through {ys[-1]}"
            head = ("<program xmlns=\"https://csmp.missouriwestern.edu\""
                    + attrs(code=code, name=name, type="component", college=college, startYear=ys[0],
                            endYear=None if ys[-1] == years[-1] else ys[-1], supersedes=prev_name) + ">")
            with open(os.path.join(a.outdir, folder, fname + ".xml"), "w", encoding="utf-8") as f:
                f.write("\n".join(['<?xml version="1.0" encoding="UTF-8"?>', head,
                                   f"  <!-- Source: Washburn University undergraduate catalog, {span}. -->"]
                                  + body + ["</program>"]) + "\n")
            prev_name = fname
        print(f"{code}: {len(versions)} versions ({', '.join(v[1][0][:4] for v in versions)})", file=sys.stderr)


if __name__ == "__main__":
    main()
