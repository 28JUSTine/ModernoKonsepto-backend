"""Shared header and footer for every printed PDF.

The title changes with the document. The logo is the brand image for the
page chosen on that order. The company block, signature lines, and terms
stay the same. Notes are whatever was typed for that download.
"""

from pathlib import Path

from fpdf import FPDF
from sqlalchemy import func, select

from .config import MEDIA_DIR
from .database import SessionLocal
from .models import PageName

BRAND_DIR = Path(__file__).resolve().parent / "assets"

COMPANY_LINES = [
    "Xonsepto Interior Supplies Trading",
    "Phone: 09301325149",
    "Bldg 2, Unit B, VS Building, 84",
    "general luna street, guitnang Bayan 1,",
    "San Mateo Rizal",
]

TERMS = [
    "The Customer hereby acknowledges the receipt of the items in good order and condition.",
    "Customers are expected to check all items upon delivery to verify quantity and quality of the items delivered.",
    "Returns must STRICTLY only be accepted within 7 days from delivery date.",
    "No return items shall be accepted without the approval from the management.",
]


def pdf_text(value) -> str:
    """Helvetica can only draw a plain dash, so the long dash in a material name is replaced first."""
    text = str(value)
    text = text.replace("\u2014", "-").replace("\u2013", "-")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    return text.encode("latin-1", "replace").decode("latin-1")


def logo_file(logo_url: str | None) -> Path | None:
    """The uploaded logo on disk. Only files under the media folder are accepted."""
    prefix = "/media/"
    if not logo_url or not logo_url.startswith(prefix):
        return None
    relative = logo_url[len(prefix):]
    if not relative or ".." in relative or relative.startswith(("/","\\")):
        return None
    path = (MEDIA_DIR / relative).resolve()
    root = MEDIA_DIR.resolve()
    if path != root and root not in path.parents:
        return None
    if path.is_file():
        return path
    return None


def uploaded_logo(page_name: str | None) -> Path | None:
    """The logo saved on that page, when one has been uploaded."""
    name = (page_name or "").strip()
    if not name:
        return None
    db = SessionLocal()
    try:
        row = db.scalar(select(PageName).where(func.lower(PageName.name) == name.casefold()))
    finally:
        db.close()
    if row is None:
        return None
    return logo_file(row.logo_url)


def brand_logo(page_name: str | None) -> Path | None:
    """The logo for the chosen page. An uploaded logo wins. Otherwise the built-in brand file is used."""
    stored = uploaded_logo(page_name)
    if stored is not None:
        return stored
    value = (page_name or "").lower()
    if "inno" in value:
        filename = "inno-wood.png"
    elif "ayos" in value:
        filename = "ayos-bahay.png"
    elif "luxe" in value:
        filename = "luxe.png"
    elif "xonsepto" in value:
        filename = "xonsepto.png"
    elif "moderno" in value:
        filename = "moderno-konsepto.png"
    else:
        return None
    path = BRAND_DIR / filename
    if path.exists():
        return path
    return None


def clean_notes(notes: str | None) -> str:
    if not notes:
        return ""
    text = " ".join(str(notes).split())
    if len(text) > 400:
        return text[:397] + "..."
    return text


class LetterheadPDF(FPDF):
    def __init__(
        self,
        title: str,
        notes: str = "",
        orientation: str = "P",
        page_name: str | None = None,
        labeled_notes: bool = False,
        show_terms: bool = True,
        term_lines: list[str] | None = None,
    ):
        super().__init__(orientation=orientation)
        self.document_title = title
        # Labeled notes already say who wrote them, so they are not prefixed again.
        self.labeled_notes = labeled_notes
        self.print_notes = notes if labeled_notes else clean_notes(notes)
        self.logo_path = brand_logo(page_name)
        self.show_terms = show_terms
        self.term_lines = term_lines if term_lines is not None else list(TERMS)
        self.set_compression(False)
        margin = 46 if show_terms and self.term_lines else 24
        self._bottom_margin = margin
        self.set_auto_page_break(auto=True, margin=margin)
        self.add_page()

    def header(self):
        if self.logo_path is not None:
            self.image(str(self.logo_path), x=self.l_margin, y=8, h=18)

        self.set_font("Helvetica", "B", 16)
        title = pdf_text(self.document_title)
        title_width = self.get_string_width(title) + 2
        self.set_xy((self.w - title_width) / 2, 12)
        self.cell(title_width, 8, title)

        block_width = 72
        x = self.w - self.r_margin - block_width
        y = 8
        for index, line in enumerate(COMPANY_LINES):
            self.set_xy(x, y)
            if index == 0:
                self.set_font("Helvetica", "B", 8)
            else:
                self.set_font("Helvetica", size=8)
            self.cell(block_width, 3.5, pdf_text(line), align="R")
            y += 3.5

        self.set_draw_color(180)
        self.line(self.l_margin, 32, self.w - self.r_margin, 32)
        self.set_y(36)

    def footer(self):
        if not self.show_terms and not self.print_notes:
            return
        self.set_auto_page_break(False)
        self.set_y(-42)
        width = self.w - self.l_margin - self.r_margin
        if self.show_terms and self.term_lines:
            self.set_font("Helvetica", "B", 8)
            self.cell(width, 4, "Terms & Conditions", new_x="LMARGIN", new_y="NEXT")
            self.set_font("Helvetica", size=7)
            for term in self.term_lines:
                self.set_x(self.l_margin)
                self.multi_cell(width, 3.2, pdf_text(f"- {term}"), new_x="LMARGIN", new_y="NEXT")
        if self.print_notes:
            self.ln(1)
            self.set_font("Helvetica", "B", 8)
            printed = self.print_notes if self.labeled_notes else f"Notes: {self.print_notes}"
            self.multi_cell(width, 3.6, pdf_text(printed), new_x="LMARGIN", new_y="NEXT")
        self.set_auto_page_break(True, margin=self._bottom_margin)

    def sign_off(self):
        """Prepared by, checked by, and received by. Drawn once, on the last page."""
        self.set_auto_page_break(False)
        if self.get_y() + 18 > self.h - 12:
            self.add_page()
        width = self.w - self.l_margin - self.r_margin
        column = width / 3
        line_y = self.get_y() + 8
        self.set_draw_color(40)
        self.set_font("Helvetica", size=7)
        self.set_xy(self.l_margin + (2 * column), line_y - 4)
        self.cell(column - 8, 3.5, "Print name and signature")
        labels = ["Prepared By", "Checked By", "Received By"]
        self.set_font("Helvetica", size=8)
        for index, label in enumerate(labels):
            x = self.l_margin + (index * column)
            self.line(x, line_y, x + column - 8, line_y)
            self.set_xy(x, line_y + 1)
            self.cell(column - 8, 4, label)
        self.set_auto_page_break(True, margin=self._bottom_margin)


def finish(pdf: LetterheadPDF) -> bytes:
    pdf.sign_off()
    return bytes(pdf.output())
