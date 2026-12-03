"""Excel and PDF downloads for a report that was already filtered."""

from io import BytesIO

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.drawing.image import Image as SheetImage

from .documents import pesos
from .letterhead import COMPANY_LINES, TERMS, LetterheadPDF, brand_logo, clean_notes, pdf_text

SALES_COLUMNS = [
    ("date", "Date"),
    ("order_number", "DR No."),
    ("buyer_name", "Buyer"),
    ("seller_name", "Sales executive"),
    ("page_name", "Page"),
    ("payment_mode", "Payment"),
    ("payment_status", "Payment status"),
    ("materials", "Materials"),
    ("goods_total", "Items"),
    ("delivery_fee", "Delivery fee"),
    ("total", "Total"),
    ("paid_amount", "Paid amount"),
    ("payment_updates", "Payment updates"),
    ("balance", "Balance"),
]

ACCOUNTING_COLUMNS = SALES_COLUMNS + [
    ("cost_total", "Cost of goods"),
    ("margin", "Margin"),
]

MONEY_KEYS = {"goods_total", "delivery_fee", "total", "paid_amount", "balance", "cost_total", "margin"}


def columns_for(kind: str) -> list[tuple[str, str]]:
    if kind == "accounting":
        return ACCOUNTING_COLUMNS
    return SALES_COLUMNS


def report_page(report: dict) -> str | None:
    """The brand to print. A chosen page filter wins. Mixed pages have no single logo."""
    label = report.get("page_label") or ""
    if label and label != "Not assigned":
        return label
    names = set()
    for row in report["rows"]:
        name = row.get("page_name") or ""
        if name and name != "Not assigned":
            names.add(name)
    if len(names) == 1:
        return names.pop()
    return None


def add_brand_image(sheet, page_name: str | None) -> None:
    logo = brand_logo(page_name)
    if logo is None:
        return
    picture = SheetImage(str(logo))
    scale = 72 / picture.height
    picture.width = int(picture.width * scale)
    picture.height = 72
    sheet.add_image(picture, "A1")


def excel_file(report: dict, notes: str = "") -> bytes:
    columns = columns_for(report["kind"])
    book = Workbook()
    sheet = book.active
    sheet.title = "Accounting" if report["kind"] == "accounting" else "Sales"
    title = "Accounting Report" if report["kind"] == "accounting" else "Sales Report"
    page_name = report_page(report)
    if brand_logo(page_name) is not None:
        for _ in range(4):
            sheet.append([])
        add_brand_image(sheet, page_name)
    for line in COMPANY_LINES:
        sheet.append([line])
    sheet.append([title])
    sheet.append([report["summary"]])
    if report.get("cost_note"):
        sheet.append([report["cost_note"]])
    sheet.append([])
    sheet.append([label for _, label in columns])
    for row in report["rows"]:
        sheet.append([cell_value(row, key) for key, _ in columns])
    totals = report["totals"]
    sheet.append([])
    sheet.append(["Orders", totals["order_count"]])
    sheet.append(["Items", totals["goods_total"]])
    sheet.append(["Delivery fee", totals["delivery_fee"]])
    sheet.append(["Total", totals["total"]])
    sheet.append(["Paid amount", totals["paid_amount"]])
    sheet.append(["Payment updates", totals["payment_updates"]])
    sheet.append(["Balance", totals["balance"]])
    if report["kind"] == "accounting":
        sheet.append(["Cost of goods", totals["cost_total"]])
        sheet.append(["Margin", totals["margin"]])
    sheet.append([])
    sheet.append(["Prepared By", "Checked By", "Received By"])
    sheet.append(["Terms & Conditions"])
    for term in TERMS:
        sheet.append([f"- {term}"])
    printed = clean_notes(notes)
    if printed:
        sheet.append([f"Notes: {printed}"])
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def cell_value(row: dict, key: str):
    value = row.get(key)
    if value is None:
        return None
    if key in MONEY_KEYS:
        return float(value)
    return value


def pdf_file(report: dict, notes: str = "") -> bytes:
    columns = columns_for(report["kind"])
    title = "Accounting Report" if report["kind"] == "accounting" else "Sales Report"
    pdf = LetterheadPDF(title, notes, orientation="L", page_name=report_page(report))
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, pdf_text(report["summary"]), new_x="LMARGIN", new_y="NEXT")
    if report.get("cost_note"):
        pdf.multi_cell(0, 5, pdf_text(report["cost_note"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    draw_header(pdf, columns)
    pdf.set_font("Helvetica", size=8)
    for row in report["rows"]:
        draw_row(pdf, columns, [display(row.get(key), key) for key, _ in columns])
    pdf.ln(3)
    pdf.set_font("Helvetica", size=10)
    totals = report["totals"]
    pdf.cell(0, 6, f"Orders: {totals['order_count']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Items: {pesos(totals['goods_total'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Delivery fee: {pesos(totals['delivery_fee'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Total: {pesos(totals['total'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Paid amount: {pesos(totals['paid_amount'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Payment updates: {pesos(totals['payment_updates'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Balance: {pesos(totals['balance'])}", new_x="LMARGIN", new_y="NEXT")
    if report["kind"] == "accounting":
        cost = "Not complete" if totals["cost_total"] is None else pesos(totals["cost_total"])
        margin = "Not complete" if totals["margin"] is None else pesos(totals["margin"])
        pdf.cell(0, 6, f"Cost of goods: {cost}", new_x="LMARGIN", new_y="NEXT")
        pdf.cell(0, 6, f"Margin: {margin}", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def display(value, key: str) -> str:
    if value is None:
        return "-"
    if key in MONEY_KEYS:
        return pesos(value)
    return pdf_text(value)


PREFERRED_WIDTH = {
    "date": 18,
    "order_number": 24,
    "buyer_name": 26,
    "seller_name": 22,
    "page_name": 20,
    "payment_mode": 18,
    "payment_status": 22,
    "materials": 62,
    "goods_total": 16,
    "delivery_fee": 18,
    "total": 16,
    "paid_amount": 18,
    "payment_updates": 36,
    "balance": 16,
    "cost_total": 18,
    "margin": 16,
}


def column_width(key: str, columns: list[tuple[str, str]]) -> float:
    usable = 273
    chosen = [PREFERRED_WIDTH.get(name, 18) for name, _label in columns]
    scale = usable / sum(chosen)
    return PREFERRED_WIDTH.get(key, 18) * scale


def draw_header(pdf: FPDF, columns: list[tuple[str, str]]) -> None:
    pdf.set_font("Helvetica", "B", 7)
    for key, label in columns:
        pdf.cell(column_width(key, columns), 7, label, border=1)
    pdf.ln()


def draw_row(pdf: FPDF, columns: list[tuple[str, str]], values: list[str]) -> None:
    """Wrap each cell so a material code is printed in full."""
    line = 3.5
    pdf.set_font("Helvetica", size=7)
    heights = []
    for (key, _label), value in zip(columns, values):
        width = column_width(key, columns) - 1
        lines = pdf.multi_cell(width, line, value or "-", dry_run=True, output="LINES")
        heights.append(max(line, len(lines) * line))
    row_height = max(heights)
    if pdf.get_y() + row_height > pdf.page_break_trigger:
        pdf.add_page()
        draw_header(pdf, columns)
        pdf.set_font("Helvetica", size=7)
    y = pdf.get_y()
    x = pdf.l_margin
    for (key, _label), value in zip(columns, values):
        width = column_width(key, columns)
        pdf.rect(x, y, width, row_height)
        pdf.set_xy(x + 0.5, y)
        pdf.multi_cell(width - 1, line, value or "-", new_x="LMARGIN", new_y="NEXT")
        x += width
    pdf.set_xy(pdf.l_margin, y + row_height)
