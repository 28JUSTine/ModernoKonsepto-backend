"""PDF files for one sales order.

Helvetica cannot draw the peso sign, so amounts are written as PHP 1,234.00.
The details above and below the material list sit in two columns.
The material list itself stays one full-width table.
The same files are used for a buyer download and an admin download.
The delivery receipt is the customer copy and includes the page name.
The purchase order is the supplier copy: materials and quantities only.
"""

from decimal import Decimal

from fpdf import FPDF

from .letterhead import LetterheadPDF, clean_notes, pdf_text
from .models import SalesOrder
from .ordering import goods_total, order_total


def pesos(amount) -> str:
    number = Decimal(amount).quantize(Decimal("0.01"))
    return f"PHP {number:,.2f}"


def printed_notes(order: SalesOrder, include_admin: bool) -> str:
    """User notes print for everyone. Admin notes print only on the admin copy."""
    lines = []
    user_note = clean_notes(order.notes)
    if user_note:
        lines.append(f"Notes by Buyer: {user_note}")
    if include_admin:
        admin_note = clean_notes(order.admin_notes)
        if admin_note:
            lines.append(f"Notes by Admin: {admin_note}")
    return "\n".join(lines)


def page_on_order(order: SalesOrder) -> str | None:
    if order.page_name is None:
        return None
    return order.page_name.name


def page_label(order: SalesOrder) -> str:
    if order.page_name is None:
        return "Not assigned yet"
    return order.page_name.name


def customer_label(order: SalesOrder) -> str:
    parts = [order.first_name.strip(), order.middle_initial.strip(), order.last_name.strip()]
    joined = " ".join(part for part in parts if part)
    if joined:
        return joined
    if order.customer_name.strip():
        return order.customer_name
    if order.buyer is not None:
        return order.buyer.name
    return "Customer"


def contact_label(order: SalesOrder) -> str:
    if order.contact_number.strip():
        return order.contact_number
    if order.buyer is not None:
        return order.buyer.phone
    return "-"


def filled(value: str) -> str:
    text = (value or "").strip()
    if text:
        return text
    return "-"


def delivery_date_label(order: SalesOrder) -> str:
    if order.delivery_date is None:
        return "-"
    return order.delivery_date.strftime("%b %d, %Y")


def content_width(pdf: FPDF) -> float:
    return pdf.w - pdf.l_margin - pdf.r_margin


def clip(pdf: FPDF, text: str, width: float) -> str:
    value = pdf_text(text or "-")
    if pdf.get_string_width(value) <= width - 2:
        return value
    trimmed = value
    while trimmed and pdf.get_string_width(trimmed + "...") > width - 2:
        trimmed = trimmed[:-1]
    return trimmed + "..."


def value_height(pdf: FPDF, width: float, value: str, line_height: float) -> float:
    pdf.set_font("Helvetica", size=9)
    lines = pdf.multi_cell(width, line_height, pdf_text(value or "-"), dry_run=True, output="LINES")
    return max(line_height, len(lines) * line_height)


def draw_pair(pdf: FPDF, x: float, y: float, label_width: float, value_width: float, label: str, value: str, line_height: float) -> None:
    pdf.set_xy(x, y)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(label_width, line_height, pdf_text(label))
    pdf.set_xy(x + label_width, y)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(value_width, line_height, pdf_text(value or "-"), new_x="LMARGIN", new_y="NEXT")


def write_info_rows(pdf: FPDF, rows: list[tuple[str, str, str, str]]) -> None:
    """Each row is left label, left value, right label, right value. A blank right label leaves that side empty."""
    usable = content_width(pdf)
    half = usable / 2
    label_width = 34
    value_width = half - label_width
    line_height = 5
    for left_label, left_value, right_label, right_value in rows:
        left_height = value_height(pdf, value_width, left_value, line_height)
        right_height = value_height(pdf, value_width, right_value, line_height) if right_label else line_height
        row_height = max(left_height, right_height)
        if pdf.get_y() + row_height > pdf.page_break_trigger:
            pdf.add_page()
        y = pdf.get_y()
        draw_pair(pdf, pdf.l_margin, y, label_width, value_width, left_label, left_value, line_height)
        if right_label:
            draw_pair(pdf, pdf.l_margin + half, y, label_width, value_width, right_label, right_value, line_height)
        pdf.set_xy(pdf.l_margin, y + row_height)


def receipt_details(order: SalesOrder) -> list[tuple[str, str, str, str]]:
    assistance = "Yes" if order.needs_assistance else "No"
    delivery = order.delivery_mode.name if order.delivery_mode else "-"
    return [
        ("DR No.", order.order_number, "Page", page_label(order)),
        ("Customer", customer_label(order), "Email", order.buyer.email if order.buyer else "-"),
        ("Contact", contact_label(order), "Contact 2", filled(order.contact_number_2)),
        ("Address", filled(order.address), "City", filled(order.city)),
        ("Provincial", filled(order.province), "Municipality", filled(order.municipality)),
        ("Delivery", delivery, "Delivery date", delivery_date_label(order)),
        ("Payment", order.payment_mode.name, "Assistance", assistance),
    ]


def discount_text(order: SalesOrder) -> str:
    amount = pesos(order.discount_amount)
    if order.discount_name.strip():
        percent = Decimal(order.discount_percent).quantize(Decimal("0.01"))
        return f"{order.discount_name} {percent}% - {amount}"
    return amount


def fee_details(order: SalesOrder) -> list[tuple[str, str, str, str]]:
    return [
        ("Goods", pesos(goods_total(order)), "Delivery fee", pesos(order.delivery_fee)),
        ("Assistance fee", pesos(order.assistance_fee), "Discount", discount_text(order)),
        ("Net total", pesos(order_total(order)), "", ""),
    ]


def sales_order_pdf(order: SalesOrder, include_admin_notes: bool = False) -> bytes:
    """The same layout as the delivery receipt, with only the item quotations."""
    pdf = LetterheadPDF(
        "Sales Order",
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(3)
    write_material_table(pdf, order, include_prices=True)
    pdf.ln(3)
    write_info_rows(pdf, [("Goods total", pesos(goods_total(order)), "", "")])
    return bytes(pdf.output())


def delivery_receipt_pdf(order: SalesOrder, include_admin_notes: bool = False) -> bytes:
    pdf = LetterheadPDF(
        "Delivery Receipt",
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(2)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, pdf_text(order.payment_mode.details), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    write_material_table(pdf, order, include_prices=True)
    pdf.ln(3)
    write_info_rows(pdf, fee_details(order))
    return bytes(pdf.output())


def purchase_order_pdf(order: SalesOrder) -> bytes:
    pdf = LetterheadPDF(
        "Purchase Order",
        printed_notes(order, include_admin=True),
        page_name=page_on_order(order),
        labeled_notes=True,
    )
    write_info_rows(pdf, [("DR No.", order.order_number, "Page", page_label(order))])
    pdf.ln(2)
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(
        0,
        5,
        "Materials and quantities to send to the supplier. This is not a customer receipt.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)
    write_material_table(pdf, order, include_prices=False)
    return bytes(pdf.output())


def write_material_table(pdf: FPDF, order: SalesOrder, include_prices: bool) -> None:
    usable = content_width(pdf)
    if include_prices:
        widths = [usable * 0.34, usable * 0.26, usable * 0.10, usable * 0.15, usable * 0.15]
        headers = ["Material", "2nd choice", "Qty", "Unit price", "Amount"]
    else:
        widths = [usable * 0.46, usable * 0.34, usable * 0.20]
        headers = ["Material", "2nd choice", "Quantity"]

    pdf.set_font("Helvetica", "B", 9)
    for width, header in zip(widths, headers):
        pdf.cell(width, 7, header, border=1)
    pdf.ln()

    pdf.set_font("Helvetica", size=9)
    for item in order.items:
        alternate = item.alternate_material.name if item.alternate_material else "-"
        values = [item.material.name, alternate, str(item.quantity)]
        if include_prices:
            line_amount = Decimal(item.quantity) * Decimal(item.unit_price)
            values.extend([pesos(item.unit_price), pesos(line_amount)])
        for width, value in zip(widths, values):
            pdf.cell(width, 7, clip(pdf, value, width), border=1)
        pdf.ln()
