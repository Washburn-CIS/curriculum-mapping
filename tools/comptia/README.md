# CompTIA exam objectives → standard definitions

`comptia_objectives.py` turns a CompTIA exam objectives PDF into a standard
definition: domains become knowledge areas, objectives become topics, and the
bulleted content examples become nested sub-topics. It handles both the
multi-column layout (SY0-701, CS0-003) and the single-column one with separate
bullet glyphs (SY0-801). Use `--dump` to print the tree for checking.

Requires `pdftotext` (poppler) and PyMuPDF (`pip install pymupdf`). The PDFs
themselves are not kept in the repository.

Commands used for the current files (from the repo root):

```sh
python3 -P tools/comptia/comptia_objectives.py references/CompTIA-Security-Plus-SY0-701-Exam-Objectives-3.pdf \
    standards/security+701.xml --name "CompTIA Security+ SY0-701 Exam Objectives" --version 701 \
    --url https://www.comptia.org/certifications/security
python3 -P tools/comptia/comptia_objectives.py "references/CompTIA Security+ SY0-801 Exam Objectives (2.0).pdf" \
    standards/security+801.xml --name "CompTIA Security+ SY0-801 Exam Objectives" --version 801 \
    --url https://www.comptia.org/certifications/security
python3 -P tools/comptia/comptia_objectives.py references/comptia-cysa-cs0-003-exam-objectives-2-0-1.pdf \
    standards/cysa+003.xml --name "CompTIA CySA+ CS0-003 Exam Objectives" --version 003 \
    --url https://www.comptia.org/certifications/cybersecurity-analyst
```

Checks worth doing on a new PDF: the number of objectives matches the PDF,
`--dump` output reads correctly at a few objectives that cross page or column
breaks, and `xmllint --schema schema/standard.xsd --noout <file>` passes.
