"""PDF files for one sales order.

Helvetica cannot draw the peso sign, so amounts are written as PHP 1,234.00.
The delivery receipt is the customer copy and includes the page name.
The purchase order is the supplier copy: materials and quantities only.
"""

from decimal import Decimal

from fpdf import FPDF

from .letterhead import LetterheadPDF, pdf_text
from .models import SalesOrder
from .ordering import goods_total, order_total


def pesos(amount) -> str:
    number = Decimal(amount).quantize(Decimal("0.01"))
    return f"PHP {number:,.2f}"


def write_pair(pdf: FPDF, label: str, value: str) -> None:
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(42, 7, pdf_text(label))
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 7, pdf_text(value), new_x="LMARGIN", new_y="NEXT")


def notes_for_print(saved_notes: str, typed_notes: str | None) -> str:
    if typed_notes is None:
        return saved_notes
    return typed_notes


def page_on_order(order: SalesOrder) -> str | None:
    if order.page_name is None:
        return None
    return order.page_name.name


def delivery_receipt_pdf(order: SalesOrder, notes: str | None = None) -> bytes:
    pdf = LetterheadPDF(
        "Delivery Receipt",
        notes_for_print(order.notes, notes),
        page_name=page_on_order(order),
    )
    write_pair(pdf, "Order", order.order_number)
    write_pair(pdf, "Page", order.page_name.name if order.page_name else "Not assigned yet")
    write_pair(pdf, "Buyer", order.customer_name or order.buyer.name)
    write_pair(pdf, "Mobile", order.buyer.phone)
    write_pair(pdf, "Email", order.buyer.email)
    write_pair(pdf, "Payment", order.payment_mode.name)
    write_pair(pdf, "Delivery", order.delivery_mode.name if order.delivery_mode else "-")
    write_pair(pdf, "Location", order.address or order.municipality or "-")
    pdf.ln(2)
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 6, pdf_text(order.payment_mode.details), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(90, 8, "Material", border=1)
    pdf.cell(25, 8, "Qty", border=1, align="R")
    pdf.cell(35, 8, "Unit price", border=1, align="R")
    pdf.cell(35, 8, "Amount", border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    for item in order.items:
        line_amount = Decimal(item.quantity) * Decimal(item.unit_price)
        pdf.cell(90, 8, pdf_text(item.material.name), border=1)
        pdf.cell(25, 8, str(item.quantity), border=1, align="R")
        pdf.cell(35, 8, pesos(item.unit_price), border=1, align="R")
        pdf.cell(35, 8, pesos(line_amount), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    write_pair(pdf, "Goods", pesos(goods_total(order)))
    write_pair(pdf, "Delivery fee", pesos(order.delivery_fee))
    write_pair(pdf, "Total", pesos(order_total(order)))
    return bytes(pdf.output())


def purchase_order_pdf(order: SalesOrder, notes: str | None = None) -> bytes:
    pdf = LetterheadPDF(
        "Purchase Order",
        notes_for_print(order.notes, notes),
        page_name=page_on_order(order),
    )
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(
        0,
        6,
        "Materials and quantities to send to the supplier. This is not a customer receipt.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)
    write_pair(pdf, "Order", order.order_number)
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(140, 8, "Material", border=1)
    pdf.cell(40, 8, "Quantity", border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=11)
    for item in order.items:
        pdf.cell(140, 8, pdf_text(item.material.name), border=1)
        pdf.cell(40, 8, str(item.quantity), border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
