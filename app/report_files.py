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
    ("goods_total", "Items"),
    ("delivery_fee", "Delivery fee"),
    ("total", "Total"),
]

ACCOUNTING_COLUMNS = SALES_COLUMNS + [
    ("cost_total", "Cost of goods"),
    ("margin", "Margin"),
]

MONEY_KEYS = {"goods_total", "delivery_fee", "total", "cost_total", "margin"}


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


def column_width(index: int, count: int) -> float:
    usable = 273
    if count <= 9:
        widths = [24, 32, 42, 36, 30, 28, 27, 26, 28]
    else:
        widths = [22, 28, 34, 30, 26, 24, 22, 22, 22, 22, 21]
    return widths[index] if index < len(widths) else usable / count


def draw_header(pdf: FPDF, columns: list[tuple[str, str]]) -> None:
    pdf.set_font("Helvetica", "B", 8)
    for index, (_, label) in enumerate(columns):
        pdf.cell(column_width(index, len(columns)), 7, label, border=1)
    pdf.ln()


def draw_row(pdf: FPDF, columns: list[tuple[str, str]], values: list[str]) -> None:
    for index, value in enumerate(values):
        pdf.cell(column_width(index, len(columns)), 6, value[:28], border=1)
    pdf.ln()
