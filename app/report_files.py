"""Excel and PDF downloads for a report that was already filtered."""

from io import BytesIO

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.drawing.image import Image as SheetImage

from .documents import fitted_text, pesos
from .letterhead import COMPANY_LINES, LetterheadPDF, brand_logo, clean_notes, finish, pdf_text

SALES_COLUMNS = [
    ("date", "Date"),
    ("order_number", "DR No."),
    ("buyer_name", "Buyer"),
    ("seller_name", "Sales executive"),
    ("page_name", "Page"),
    ("payment_mode", "Payment"),
    ("payment_status", "Payment status"),
    ("order_status", "Status"),
    ("materials", "Materials"),
    ("goods_total", "Items"),
    ("delivery_fee", "Delivery fee"),
    ("total", "Total"),
    ("paid_amount", "Paid amount"),
    ("payment_updates", "Payment updates"),
    ("amount_returned", "Amount returned"),
    ("balance", "Balance"),
]

ACCOUNTING_COLUMNS = SALES_COLUMNS + [
    ("cost_total", "Cost of goods"),
    ("margin", "Margin"),
]

MONEY_KEYS = {"goods_total", "delivery_fee", "total", "paid_amount", "balance", "cost_total", "margin", "amount_returned"}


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
    sheet.append(["Amount returned", totals.get("amount_returned")])
    sheet.append(["Balance", totals["balance"]])
    if report["kind"] == "accounting":
        sheet.append(["Cost of goods", totals["cost_total"]])
        sheet.append(["Margin", totals["margin"]])
    sheet.append([])
    sheet.append(["Prepared By", "Checked By", "Received By"])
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
    pdf = LetterheadPDF(title, notes, orientation="L", page_name=report_page(report), show_terms=False)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, pdf_text(report["summary"]), new_x="LMARGIN", new_y="NEXT")
    if report.get("cost_note"):
        pdf.multi_cell(0, 5, pdf_text(report["cost_note"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    widths = table_widths(pdf, columns)
    draw_header(pdf, columns, widths)
    for row in report["rows"]:
        draw_row(pdf, columns, [cell_text(row.get(key), key) for key, _ in columns], widths)
    pdf.ln(3)
    pdf.set_font("Helvetica", size=10)
    totals = report["totals"]
    pdf.cell(0, 6, f"Orders: {totals['order_count']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Items: {pesos(totals['goods_total'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Delivery fee: {pesos(totals['delivery_fee'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Total: {pesos(totals['total'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Paid amount: {pesos(totals['paid_amount'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Payment updates: {pesos(totals['payment_updates'])}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Amount returned: {pesos(totals.get('amount_returned') or 0)}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Balance: {pesos(totals['balance'])}", new_x="LMARGIN", new_y="NEXT")
    if report["kind"] == "accounting":
        cost = "Not complete" if totals["cost_total"] is None else pesos(totals["cost_total"])
        margin = "Not complete" if totals["margin"] is None else pesos(totals["margin"])
        pdf.cell(0, 6, f"Cost of goods: {cost}", new_x="LMARGIN", new_y="NEXT")
        pdf.cell(0, 6, f"Margin: {margin}", new_x="LMARGIN", new_y="NEXT")
    return finish(pdf)


def display(value, key: str) -> str:
    if value is None:
        return "-"
    if key in MONEY_KEYS:
        return pesos(value)
    return pdf_text(value)


def cell_text(value, key: str) -> str:
    """Keep an amount whole. The peso word sits above the number, and each later payment sits on its own lines."""
    text = display(value, key)
    if key in MONEY_KEYS and text.startswith("PHP "):
        return "PHP\n" + text[4:]
    if key != "payment_updates" or text == "-":
        return text
    lines = []
    for piece in text.split("; "):
        if " PHP " in piece:
            when, amount = piece.split(" PHP ", 1)
            lines.append(when)
            lines.append("PHP " + amount)
        else:
            lines.append(piece)
    return "\n".join(lines)


# Wide enough for a full amount or a short heading, and still inside a landscape page.
COLUMN_FLOOR = {
    "date": 14,
    "order_number": 18,
    "buyer_name": 19,
    "seller_name": 18,
    "page_name": 18,
    "payment_mode": 20,
    "payment_status": 18,
    "materials": 28,
    "payment_updates": 20,
}
MONEY_FLOOR = 16


def table_widths(pdf: FPDF, columns: list[tuple[str, str]]) -> list[float]:
    """Give the materials column the spare room. Amount columns stay wide enough for the number."""
    usable = pdf.epw
    widths = []
    material_index = None
    for index, (key, _label) in enumerate(columns):
        if key == "materials":
            material_index = index
        if key in MONEY_KEYS:
            widths.append(MONEY_FLOOR)
        else:
            widths.append(COLUMN_FLOOR.get(key, 16))
    extra = usable - sum(widths)
    if material_index is None:
        return widths
    if extra >= 0:
        widths[material_index] += extra
        return widths
    widths[material_index] = max(22, widths[material_index] + extra)
    if sum(widths) > usable:
        scale = usable / sum(widths)
        return [width * scale for width in widths]
    return widths


def wrapped_height(pdf: FPDF, text: str, width: float, line: float) -> float:
    fitted = fitted_text(pdf, text or "-", width)
    lines = pdf.multi_cell(
        max(width - 1.2, 4),
        line,
        fitted,
        align="L",
        wrapmode="WORD",
        dry_run=True,
        output="LINES",
    )
    return max(line, len(lines) * line) + 1.2


def draw_cells(pdf: FPDF, widths: list[float], values: list[str], bold: bool) -> None:
    """Draw one table row. Text wraps inside its cell, so a long value does not cross the next column."""
    line = 3.2
    previous_margin = pdf.c_margin
    pdf.c_margin = 0.4
    pdf.set_font("Helvetica", "B" if bold else "", 6.5)
    row_height = max(wrapped_height(pdf, value, width, line) for value, width in zip(values, widths))
    y = pdf.get_y()
    x = pdf.l_margin
    pdf.set_font("Helvetica", "B" if bold else "", 6.5)
    for value, width in zip(values, widths):
        pdf.rect(x, y, width, row_height)
        pdf.set_xy(x + 0.5, y + 0.4)
        pdf.multi_cell(
            max(width - 1.2, 4),
            line,
            fitted_text(pdf, value or "-", width),
            align="L",
            wrapmode="WORD",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        x += width
    pdf.set_xy(pdf.l_margin, y + row_height)
    pdf.c_margin = previous_margin


def draw_header(pdf: FPDF, columns: list[tuple[str, str]], widths: list[float]) -> None:
    draw_cells(pdf, widths, [label for _key, label in columns], bold=True)


def draw_row(pdf: FPDF, columns: list[tuple[str, str]], values: list[str], widths: list[float]) -> None:
    line = 3.2
    previous_margin = pdf.c_margin
    pdf.c_margin = 0.4
    pdf.set_font("Helvetica", size=6.5)
    row_height = max(wrapped_height(pdf, value, width, line) for value, width in zip(values, widths))
    pdf.c_margin = previous_margin
    if pdf.get_y() + row_height > pdf.page_break_trigger:
        pdf.add_page()
        draw_header(pdf, columns, widths)
    draw_cells(pdf, widths, values, bold=False)
