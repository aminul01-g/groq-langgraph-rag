#!/usr/bin/env python3
"""Render eval/corpus/architecture.md to eval/corpus/architecture.pdf.

The PDF is the document the real evaluation uploads through
POST /upload-document/ (the endpoint accepts PDF only). It is a plain-text
rendering of the Markdown source, set in DejaVu Sans Mono so the ASCII-art
diagrams survive. Two glyphs the font cannot render are dropped in the PDF
only: the building emoji in the title and its variation selector. The
Markdown source in this directory is the canonical corpus text; the PDF
differs from it only by those two dropped characters.

Usage:
    python eval/corpus/make_pdf.py
Requires: fpdf2 (pip install fpdf2)
"""
import re
from pathlib import Path

from fpdf import FPDF

HERE = Path(__file__).resolve().parent
SRC = HERE / "architecture.md"
OUT = HERE / "architecture.pdf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

# Glyphs DejaVu Sans Mono cannot render (dropped in the PDF only).
DROP = re.compile(r"[\U0001F300-\U0001FAFF\uFE0F]")


class CorpusPDF(FPDF):
    def footer(self):
        self.set_y(-15)
        self.set_font("mono", size=7)
        self.cell(0, 10, f"Page {self.page_no()}/{{nb}}", align="C")


def main() -> None:
    text = SRC.read_text(encoding="utf-8")
    text = DROP.sub("", text)
    lines = text.splitlines()

    pdf = CorpusPDF(format="A4", unit="mm")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_font("mono", "", FONT)
    pdf.add_font("mono", "B", FONT_BOLD)
    pdf.add_page()
    pdf.set_font("mono", size=8)
    # DejaVu Sans Mono at 8pt: ~95 monospace columns fit in the printable width.
    width = pdf.w - pdf.l_margin - pdf.r_margin
    for line in lines:
        if not line.strip():
            pdf.ln(4)
            continue
        bold = line.startswith("#")
        pdf.set_font("mono", "B" if bold else "", size=9 if bold else 8)
        # Hard-wrap long lines so no text is clipped at the margin.
        while len(line) > 105:
            pdf.cell(0, 4, line[:105], new_x="LMARGIN", new_y="NEXT")
            line = line[105:]
        pdf.cell(0, 5 if bold else 4, line, new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(OUT))
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
