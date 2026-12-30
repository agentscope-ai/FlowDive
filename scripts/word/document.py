# /// script
# requires-python = ">=3.12"
# dependencies = ["python-docx==1.2.0"]
# ///
"""Create a synthetic source document or audit the OOXML saved by Word."""

import argparse
import json
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

BIDS = [("Aster", 68, 0), ("Birch", 42, 36), ("Cedar", 79, 0)]
QUANTITY = 12


def make(path):
    if path.exists():
        raise FileExistsError(path)
    doc = Document()
    doc.core_properties.author = "FlowDive"
    doc.core_properties.comments = ""
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(0.65)
    section.top_margin = section.bottom_margin = Inches(0.55)
    font = doc.styles["Normal"].font
    font.name, font.size = "Arial", Pt(14)

    def line(text, size, color, bold=False):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(9)
        r = p.add_run(text)
        r.bold, r.font.size, r.font.color.rgb = (
            bold,
            Pt(size),
            RGBColor.from_string(color),
        )

    line(
        "FLOWDIVE     /     PURCHASING                                      DRAFT    0412",
        12,
        "1267BC",
        True,
    )
    line("Office chair quotes", 28, "132F50", True)
    line("12 chairs   •   USD   •   Shipping is charged once per order.", 14, "446482")
    table = doc.add_table(rows=0, cols=3)
    rows = [("Supplier", "Unit price", "Shipping")] + [
        (n, f"${p}", f"${s}") for n, p, s in BIDS
    ]
    for i, row in enumerate(rows):
        for cell, text in zip(table.add_row().cells, row, strict=True):
            fill = OxmlElement("w:shd")
            fill.set(
                qn("w:fill"), "1959A4" if i == 0 else ("EAF2FC" if i % 2 else "F5F9FE")
            )
            cell._tc.get_or_add_tcPr().append(fill)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(7)
            run = p.add_run(text)
            run.font.color.rgb = RGBColor.from_string("FFFFFF" if i == 0 else "153458")
            run.bold = i == 0
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    line("Recommendation", 18, "105BA8", True)
    doc.add_paragraph()
    doc.save(path)
    baseline = {"text": [p.text for p in doc.paragraphs], "table": rows}
    path.with_suffix(".source.json").write_text(json.dumps(baseline))


def verify(path):
    source = json.loads(path.with_suffix(".source.json").read_text())
    doc = Document(path)
    original = source["text"][:-1]
    before = [p.text for p in doc.paragraphs]
    offers = sorted((QUANTITY * p + s, n) for n, p, s in BIDS)
    expected = f"{offers[0][1]} | Total ${offers[0][0]} | Savings ${offers[1][0] - offers[0][0]}"
    table = [[c.text for c in row.cells] for row in doc.tables[0].rows]
    preserved = (
        before[: len(original)] == original
        and len(doc.tables) == 1
        and source["table"] == table
    )
    added = [t.strip() for t in before[len(original) :] if t.strip()]
    result = {
        "source_intact": preserved,
        "recommendation": added,
        "expected": expected,
        "passed": preserved and added == [expected],
    }
    path.with_suffix(".audit.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["new", "verify"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    (make if args.mode == "new" else verify)(args.path)
