"""Generate standards/acm-cs2023.xml from parse_cs2023.py JSON output.

Usage (from the repo root):
  pdftotext -layout references/acm-cs-2023.pdf /tmp/cs23.txt
  python3 -I tools/cs2023/parse_cs2023.py /tmp/cs23.txt /tmp/cs23.json
  python3 -I tools/cs2023/gen_xml.py /tmp/cs23.json standards/acm-cs2023.xml
"""
import json
import re
import sys
from xml.sax.saxutils import escape, quoteattr

# --- hand corrections for PDF extraction artifacts and typos in the source document ---

TEXT_FIXES = [
    # superscripts lost in extraction
    ("O(n2)", "O(n^2)"),
    ("O(n3)", "O(n^3)"),
    ("c O(n ) Polynomial", "O(n^c) Polynomial"),
    ("n O(2 ) Exponential", "O(2^n) Exponential"),
    ("O(log2 n)", "O(log_2 n)"),
    ("O(n log2 n)", "O(n log_2 n)"),
    ("O(logb n)", "O(log_b n)"),
    (" in Rn", " in R^n"),
]

PDC_TABLE = (
    "Survey of common application domains across multicore, reactive, data parallel, cluster, cloud, "
    "open distributed systems, and frameworks (with reference to the following table). "
    "[Table — category: execution agents; communication mechanisms; algorithmic domains; engineering goals. "
    "Multicore: threads; shared memory, atomics, locks; resource management, data processing; throughput, latency, energy. "
    "Reactive: handlers, threads; I/O channels; services, real-time; latency. "
    "Data parallel: GPU, SIMD, accelerators, hybrid; heterogeneous memory; linear algebra, graphics, data analysis; throughput, energy. "
    "Cluster: managed hosts; sockets, channels; simulation, data analysis; throughput. "
    "Cloud: provisioned hosts; service APIs; web applications; scalability. "
    "Open distributed: autonomous hosts; sockets, data stores; fault tolerant data stores and services; reliability.]"
)

# (unit code, kind, label path) -> replacement text
ITEM_FIXES = {
    # a vertical text box overlays these topics in the PDF
    ("SEC-Foundations", "topics", "1"): "Developing a security mindset incorporating crosscutting concepts: confidentiality, "
        "integrity, availability, risk assessment, systems thinking, adversarial thinking, human-centered thinking",
    ("SEC-Foundations", "topics", "2"): "Basic concepts of authentication and authorization/access control",
    ("SEC-Foundations", "topics", "3"): "Vulnerabilities, threats, attack surfaces, and attack vectors (See also: OS-Protection)",
    ("SEC-Foundations", "topics", "4"): "Denial of Service (DoS) and Distributed Denial of Service (DDoS) (See also: OS-Protection)",
    ("SEC-Foundations", "topics", "5"): "Principles and practices of protection, e.g., least privilege, open design, fail-safe "
        "defaults, defense in depth, and zero trust; and how they can be implemented (See also: OS-Principles, "
        "OS-Protection, SE-Construction, SEP-Security)",
    ("PDC-Algorithms", "topics", "2"): PDC_TABLE,
}

# numbering errors in the source document: renumber consecutively and leave a comment
RENUMBER = {
    ("HCI-SEP", "outcomes"): "CS2023 numbers these outcomes 1, 2, 2, 3, 4; renumbered consecutively here.",
    ("OS-Advanced-Files", "topics"): "CS2023 restarts the Non-core topics at 1 (printed as 1-3); renumbered 7-9 here, "
                                     "consistent with the consecutive numbering used everywhere else.",
    ("SF-Evaluation", "topics"): "CS2023 numbers these topics 1-7, 7, 8, 9 (topic 7 printed twice); renumbered "
                                 "consecutively here.",
}
# kept as printed even though they do not start at 1
KEEP_NUMBERS = {
    ("FPL-Analysis", "topics"): "CS2023 numbers these topics starting at 4; the printed numbers are kept as ids.",
}



def comment(text):
    text = re.sub(r"\s+", " ", text).strip().replace("--", "–")
    return f"<!-- {text} -->"


def fix_text(text):
    for a, b in TEXT_FIXES:
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def emit_items(out, items, tag, code, kind, indent, path="", top=True):
    for item in items:
        label_path = path + item["label"]
        text = ITEM_FIXES.get((code, kind, label_path), item["text"])
        attrs = ""
        if top:
            attrs += f" id={quoteattr(item['id'])}"
            if item.get("importance"):
                attrs += f" importance={quoteattr(item['importance'])}"
        pad = " " * indent
        body = escape(fix_text(text))
        children = item.get("children", [])
        if children:
            out.append(f"{pad}<{tag}{attrs}>{body}")
            emit_items(out, children, tag, code, kind, indent + 2, label_path + ".", top=False)
            out.append(f"{pad}</{tag}>")
        else:
            out.append(f"{pad}<{tag}{attrs}>{body}</{tag}>")


def emit_unit(out, unit, indent):
    pad = " " * indent
    code = unit["code"]
    ku_id = code.split("-", 1)[1].split("/")[-1]
    name = unit["name"]
    out.append(f"{pad}<knowledgeArea id={quoteattr(ku_id)} name={quoteattr(name)}>")
    notes = []
    for n in unit["notes"]:
        if n["text"].isdigit():  # stray overlay characters
            continue
        if notes and not n["text"].startswith(("Note:", "(")):
            notes[-1] += " " + n["text"]
        else:
            notes.append(n["text"])
    for n in notes:
        out.append(pad + "  " + comment(n))
    for kind, tag in (("topics", "topic"), ("outcomes", "outcome")):
        items = unit[kind]
        if (code, kind) in RENUMBER:
            out.append(pad + "  " + comment(RENUMBER[(code, kind)]))
            for k, it in enumerate(items, 1):
                it["id"] = str(k)
        else:
            if (code, kind) in KEEP_NUMBERS:
                out.append(pad + "  " + comment(KEEP_NUMBERS[(code, kind)]))
            for it in items:
                it["id"] = it["label"]
        if kind == "outcomes" and code == "SDF-Fundamentals":
            out.append(pad + "  " + comment('In these learning outcomes, the term "develop" means '
                                            '"design, write, test, and debug."'))
        if kind == "outcomes" and code.startswith("AI-") and any(not o.get("importance") for o in items):
            out.append(pad + "  " + comment("CS2023 does not label this unit's outcomes CS Core or KA Core; "
                                            "importance is left unset unless an outcome is tagged [KA Core]."))
        emit_items(out, items, tag, code, kind, indent + 2)
    out.append(f"{pad}</knowledgeArea>")


def main(src, dst):
    data = json.load(open(src, encoding="utf-8"))
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           "<curriculumStandard",
           '  xmlns="https://csmp.missouriwestern.edu"',
           '  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"',
           '  xsi:schemaLocation="https://csmp.missouriwestern.edu/xml/curriculum/standard.xsd">',
           "",
           comment("Generated from references/acm-cs-2023.pdf (Body of Knowledge, Section 3). "
                   "Structure: knowledge area (e.g., AL) > knowledge unit (e.g., Foundational) > topics and "
                   "illustrative learning outcomes. Topic and outcome ids are the numbers printed in CS2023, so "
                   "AL-Foundational: 13.a is knowledgeArea AL/Foundational, topic 13, first subtopic. "
                   "importance is cs-core, ka-core, or non-core. Skill levels and core hours (Core Topics Table) "
                   "are not encoded."),
           "",
           " <name>Computer Science Curricula</name>",
           " <body>acm/ieee-cs/aaai</body>",
           " <version>2023</version>",
           " <documentUrl>https://doi.org/10.1145/3664191</documentUrl>",
           ""]
    for ka in data["kas"]:
        out.append(f"  <knowledgeArea id={quoteattr(ka['id'])} name={quoteattr(ka['name'])}>")
        sep_group = None
        for unit in ka["units"]:
            code = unit["code"]
            if "/" in code:  # SPD-SEP/Mobile etc. nest under an SPD-SEP unit
                if sep_group is None:
                    sep_group = True
                    out.append('    <knowledgeArea id="SEP" name="Society, Ethics, and the Profession">')
                emit_unit(out, unit, 6)
            else:
                emit_unit(out, unit, 4)
        if sep_group:
            out.append("    </knowledgeArea>")
        out.append("  </knowledgeArea>")
        out.append("")
    out.append("</curriculumStandard>")
    with open(dst, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
