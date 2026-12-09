"""PDF files for one sales order.

Helvetica cannot draw the peso sign, so amounts are written as PHP 1,234.00.
The details above and below the material list sit in two columns.
The material list itself stays one full-width table.
The same files are used for a buyer download and an admin download.
The delivery receipt is the customer copy and includes the page name.
The purchase order is the supplier copy: materials and quantities only.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fpdf import FPDF

from .letterhead import LetterheadPDF, clean_notes, finish, pdf_text
from .order_history import line_price_quote
from .models import SalesOrder
from .ordering import goods_total, items_after_same_exchange, lines_before_latest_return, material_label, order_total, payment_status_for, payments_after, payments_before, return_document_lines, return_settlement, revised_bill, saved_item_rows, starting_balance
from .reports import payment_label


def pesos(amount) -> str:
    number = Decimal(amount).quantize(Decimal("0.01"))
    return f"PHP {number:,.2f}"


def printed_notes(order: SalesOrder, include_admin: bool) -> str:
    """Admin notes print only on the admin copy. Buyer notes are not printed."""
    if not include_admin:
        return ""
    admin_note = clean_notes(order.admin_notes)
    if not admin_note:
        return ""
    return f"Notes by Admin: {admin_note}"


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


def fitted_text(pdf: FPDF, text: str, width: float, pad: float = 3.0) -> str:
    """Break on spaces first. A word is split only when it is wider than the cell."""
    room = max(width - pad, 4)
    lines = []
    for paragraph in (text or "-").split("\n"):
        current = ""
        for word in paragraph.split(" "):
            if not word:
                continue
            parts = []
            if pdf.get_string_width(word) <= room:
                parts.append(word)
            else:
                chunk = ""
                for character in word:
                    trial = chunk + character
                    if chunk and pdf.get_string_width(trial) > room:
                        parts.append(chunk)
                        chunk = character
                    else:
                        chunk = trial
                if chunk:
                    parts.append(chunk)
            for part in parts:
                trial = part if not current else f"{current} {part}"
                if current and pdf.get_string_width(trial) > room:
                    lines.append(current)
                    current = part
                else:
                    current = trial
        if current:
            lines.append(current)
    if not lines:
        return "-"
    return "\n".join(lines)


def value_height(pdf: FPDF, width: float, value: str, line_height: float) -> float:
    pdf.set_font("Helvetica", size=9)
    lines = pdf.multi_cell(width, line_height, pdf_text(value or "-"), align="L", wrapmode="CHAR", dry_run=True, output="LINES")
    return max(line_height, len(lines) * line_height)


def draw_pair(pdf: FPDF, x: float, y: float, label_width: float, value_width: float, label: str, value: str, line_height: float) -> None:
    pdf.set_xy(x, y)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(label_width, line_height, pdf_text(label))
    pdf.set_xy(x + label_width, y)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(value_width, line_height, pdf_text(value or "-"), align="L", wrapmode="CHAR", new_x="LMARGIN", new_y="NEXT")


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


PAIR_LABEL = 38
PAIR_AMOUNT = 34
COLUMN_GAP = 8


def write_amount_pair(pdf: FPDF, x: float, y: float, label: str, amount: str, line: float) -> None:
    """A label and its amount, both left aligned, sitting next to each other."""
    pdf.set_xy(x, y)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(PAIR_LABEL, line, pdf_text(label))
    pdf.set_font("Helvetica", size=9)
    pdf.cell(PAIR_AMOUNT, line, pdf_text(amount))


def block_start(pdf: FPDF, columns: int) -> float:
    """The totals sit on the right. One column or two, the block ends at the right margin."""
    width = PAIR_LABEL + PAIR_AMOUNT
    if columns == 2:
        width = width + COLUMN_GAP + PAIR_LABEL + PAIR_AMOUNT
    usable = content_width(pdf)
    return pdf.l_margin + max(usable - width, 0)


def shown_balance(balance: Decimal | None) -> Decimal:
    if balance is None:
        return Decimal("0.00")
    return Decimal(balance)


def payment_lines(order: SalesOrder, balance: Decimal | None, status: str, always_status: bool = False, show_status: bool = True) -> list[tuple[str, str]]:
    """Net total, the original paid amount, the balance, and the payment status."""
    owed = shown_balance(balance)
    still_owed = owed > 0
    paid = "-" if order.paid_amount is None else pesos(order.paid_amount)
    lines = [
        ("Net total", pesos(order_total(order))),
        ("Paid amount", paid),
        ("Balance To Pay:" if still_owed else "Balance", pesos(owed)),
    ]
    if show_status and (still_owed or always_status):
        lines.append(("Payment status", payment_label(status)))
    return lines


def original_payment_lines(order: SalesOrder, show_status: bool = True) -> list[tuple[str, str]]:
    """The first receipt keeps the balance from the original paid amount."""
    balance = starting_balance(order)
    status = payment_status_for(balance, order_total(order))
    return payment_lines(order, balance, status, show_status=show_status)


def current_payment_lines(order: SalesOrder) -> list[tuple[str, str]]:
    """The updated receipt uses the balance left after later payments."""
    return payment_lines(order, order.balance, order.payment_status or "unpaid", always_status=True)


def write_price_columns(pdf: FPDF, order: SalesOrder, lines: list[tuple[str, str]] | None = None) -> None:
    """Two columns of fees and totals, placed on the right."""
    line = 6
    left = [
        ("Assistance fee", pesos(order.assistance_fee)),
        ("Items", pesos(goods_total(order))),
        ("Delivery fee", pesos(order.delivery_fee)),
    ]
    right = [("Discount", pesos(order.discount_amount)), *(lines or original_payment_lines(order))]
    pdf.ln(2)
    y = pdf.get_y()
    origin = block_start(pdf, 2)
    right_x = origin + PAIR_LABEL + PAIR_AMOUNT + COLUMN_GAP
    for index in range(max(len(left), len(right))):
        if index < len(left):
            write_amount_pair(pdf, origin, y, left[index][0], left[index][1], line)
        if index < len(right):
            write_amount_pair(pdf, right_x, y, right[index][0], right[index][1], line)
        y += line
    pdf.set_xy(pdf.l_margin, y)


def write_net_total(pdf: FPDF, order: SalesOrder, show_status: bool = True, lines: list[tuple[str, str]] | None = None) -> None:
    """The sales order shows the net total, the paid amount, and the balance on the right."""
    line = 6
    pdf.ln(2)
    y = pdf.get_y()
    origin = block_start(pdf, 1)
    chosen = lines if lines is not None else original_payment_lines(order, show_status=show_status)
    for label, amount in chosen:
        write_amount_pair(pdf, origin, y, label, amount, line)
        y += line
    pdf.set_xy(pdf.l_margin, y)


def paid_on(moment) -> str:
    if moment is None:
        return "-"
    return moment.strftime("%Y-%m-%d")


def write_payment_updates(pdf: FPDF, order: SalesOrder, payments=None) -> None:
    """Each later payment, on the right under the totals."""
    chosen = order.payments if payments is None else payments
    updates = sorted(chosen, key=lambda row: row.created_at or row.id)
    if not updates:
        return
    line = 6
    pdf.ln(2)
    y = pdf.get_y()
    origin = block_start(pdf, 1)
    pdf.set_xy(origin, y)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(PAIR_LABEL + PAIR_AMOUNT, line, "Payment updates")
    y += line
    for update in updates:
        write_amount_pair(pdf, origin, y, paid_on(update.created_at), pesos(update.amount), line)
        y += line
    pdf.set_xy(pdf.l_margin, y)


def sales_order_pdf(order: SalesOrder, include_admin_notes: bool = False, title: str = "Sales Order", show_status: bool = True, terms: list[str] | None = None) -> bytes:
    """Item prices stay in the table. Under it: the net total, the paid amount, and the balance."""
    pdf = LetterheadPDF(
        title,
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(3)
    write_material_table(pdf, order, include_prices=True, include_staff=include_admin_notes)
    write_net_total(pdf, order, show_status=show_status)
    return finish(pdf)


def quotation_pdf(order: SalesOrder, include_admin_notes: bool = False, terms: list[str] | None = None) -> bytes:
    """A quotation uses the sales order layout and leaves out the payment status."""
    return sales_order_pdf(order, include_admin_notes=include_admin_notes, title="Quotation", show_status=False, terms=terms)


def delivery_receipt_pdf(order: SalesOrder, include_admin_notes: bool = False, terms: list[str] | None = None) -> bytes:
    pdf = LetterheadPDF(
        "Delivery Receipt",
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(2)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, pdf_text(order.payment_mode.details), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    write_material_table(pdf, order, include_prices=True, include_staff=include_admin_notes)
    write_price_columns(pdf, order)
    return finish(pdf)


def write_revision_materials(pdf: FPDF, order: SalesOrder, items: list[dict] | None, heading: str, compared_with: list[dict] | None = None, baseline: list[dict] | None = None, keep_removed_amount: bool = False) -> None:
    """One staff table: the first quantity, the latest quantity, and a higher or lower price."""
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, heading, new_x="LMARGIN", new_y="NEXT")
    items = items or []
    if not items:
        pdf.set_font("Helvetica", size=9)
        pdf.multi_cell(0, 5, "None saved.", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        return
    if baseline is None:
        original = {
            item.material_id: {
                "material_id": item.material_id,
                "name": material_label(item.material),
                "quantity": item.quantity,
                "unit_price": float(item.unit_price),
            }
            for item in order.items
        }
    else:
        original = {item.get("material_id"): item for item in baseline}
    source = compared_with if compared_with is not None else items
    usable = content_width(pdf)
    rows = []
    for item in items:
        earlier = original.get(item.get("material_id"))
        quantity = item.get("quantity") or 0
        # A returned line stays at its original amount. Giving money back does not rewrite it.
        if keep_removed_amount and int(quantity) == 0 and earlier:
            quantity = earlier.get("quantity") or 0
        amount = Decimal(str(quantity)) * Decimal(str(item.get("unit_price") or 0))
        quote = line_price_quote(list(original.values()), source, item)
        name = item.get("name") or "-"
        if quote:
            name = f"{name} ({quote})"
        rows.append([
            name,
            item.get("warehouse") or "-",
            item.get("internal_code") or "-",
            str(earlier["quantity"]) if earlier else "-",
            str(item.get("quantity")),
            pesos(item.get("unit_price")),
            pesos(amount),
        ])
    write_wrapped_table(
        pdf,
        ["Material", "Warehouse", "Internal code", "Qty", "Updated qty", "Unit price", "Amount"],
        rows,
        [usable * 0.24, usable * 0.10, usable * 0.22, usable * 0.08, usable * 0.10, usable * 0.13, usable * 0.13],
    )
    pdf.ln(3)


def write_revised_bill(pdf: FPDF, order: SalesOrder, items: list[dict] | None, include_payments: bool = True, include_status: bool = True, payments=None) -> None:
    """Fees and payments for one changed set of materials."""
    bill = revised_bill(order, items, payments)
    owed = Decimal("0.00") if bill["balance"] is None else Decimal(str(bill["balance"]))
    paid = "-" if bill["paid_amount"] is None else pesos(bill["paid_amount"])
    lines = [
        ("Net total", pesos(bill["total"])),
        ("Paid amount", paid),
        ("Balance To Pay:" if owed > 0 else "Balance", pesos(owed)),
    ]
    if include_status:
        lines.append(("Payment status", payment_label(bill["payment_status"])))
    line = 6
    left = [
        ("Assistance fee", pesos(bill["assistance_fee"])),
        ("Items", pesos(bill["goods_total"])),
        ("Delivery fee", pesos(bill["delivery_fee"])),
    ]
    right = [("Discount", pesos(bill["discount_amount"])), *lines]
    pdf.ln(2)
    y = pdf.get_y()
    origin = block_start(pdf, 2)
    right_x = origin + PAIR_LABEL + PAIR_AMOUNT + COLUMN_GAP
    for index in range(max(len(left), len(right))):
        if index < len(left):
            write_amount_pair(pdf, origin, y, left[index][0], left[index][1], line)
        if index < len(right):
            write_amount_pair(pdf, right_x, y, right[index][0], right[index][1], line)
        y += line
    pdf.set_xy(pdf.l_margin, y)
    if include_payments:
        write_payment_updates(pdf, order, payments)


def write_return_bill(pdf: FPDF, order: SalesOrder, items: list[dict] | None, payments=None) -> None:
    """Net total, total paid, the amount to give back, and the return status."""
    counted = items_after_same_exchange(lines_before_latest_return(order), items)
    bill = return_settlement(order, items)
    if not bill["buyer_paid"]:
        write_revised_bill(pdf, order, counted, payments=payments)
        return
    give_back = Decimal(str(bill["amount_to_return"])) > 0
    lines = [
        ("Net total", pesos(bill["total"])),
        ("Payment updates", pesos(bill["payment_updates_total"])),
        ("Total Paid amount", pesos(bill["total_paid"])),
        ("Amount to return", pesos(bill["amount_to_return"])),
    ]
    for refund in bill["refunds"]:
        lines.append(("Amount returned", pesos(refund["amount"])))
    if give_back:
        left = Decimal("0.00") if bill["return_balance"] is None else Decimal(str(bill["return_balance"]))
        lines.append(("Balance left to return", pesos(left)))
        lines.append(("Total amount returned", pesos(bill["amount_returned"])))
    owed = Decimal("0.00") if not bill["balance_to_pay"] else Decimal(str(bill["balance_to_pay"]))
    lines.append(("Balance To Pay:", pesos(owed)))
    if give_back:
        lines.append(("Return status", payment_label(bill["return_status"])))
    else:
        lines.append(("Payment status", payment_label(bill["payment_status"])))
    line = 6
    pdf.ln(2)
    y = pdf.get_y()
    origin = block_start(pdf, 1)
    for label, amount in lines:
        write_amount_pair(pdf, origin, y, label, amount, line)
        y += line
    pdf.set_xy(pdf.l_margin, y)
    write_payment_updates(pdf, order, payments)


def updated_sales_order_pdf(order: SalesOrder, update_items: list[dict] | None, include_admin_notes: bool = False, terms: list[str] | None = None, include_payments: bool = True, include_status: bool = True, payments=None) -> bytes:
    """The updated materials, then the latest bill and payments."""
    pdf = LetterheadPDF(
        "Updated Sales Order",
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(3)
    write_revision_materials(pdf, order, update_items, "Updated materials")
    write_revised_bill(pdf, order, update_items, include_payments=include_payments, include_status=include_status, payments=payments)
    return finish(pdf)


def updated_receipt_pdf(order: SalesOrder, update_items: list[dict] | None = None, include_admin_notes: bool = False, terms: list[str] | None = None, include_payments: bool = True, include_status: bool = True, payments=None) -> bytes:
    """Updated delivery receipt: the updated materials, the latest bill, and later payments."""
    pdf = LetterheadPDF(
        "Updated Delivery Receipt",
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(2)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, pdf_text(order.payment_mode.details), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    write_revision_materials(pdf, order, update_items, "Updated materials")
    write_revised_bill(pdf, order, update_items, include_payments=include_payments, include_status=include_status, payments=payments)
    return finish(pdf)


def return_exchange_pdf(order: SalesOrder, update_items: list[dict] | None, return_items: list[dict] | None, include_admin_notes: bool = False, terms: list[str] | None = None, earlier_payments=None, later_payments=None) -> bytes:
    """The first materials, the updated materials, and the return or exchange."""
    pdf = LetterheadPDF(
        "Return and Exchange Receipt",
        printed_notes(order, include_admin_notes),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, receipt_details(order))
    pdf.ln(3)
    if update_items:
        write_revision_materials(pdf, order, update_items, "Updated materials")
        write_revised_bill(pdf, order, update_items, include_payments=True, include_status=False, payments=earlier_payments)
        pdf.ln(3)
        write_revision_materials(
            pdf,
            order,
            return_document_lines(order, update_items, return_items),
            "Return / exchange",
            compared_with=return_items or [],
            baseline=update_items,
            keep_removed_amount=True,
        )
    else:
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, "Materials", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        write_material_table(pdf, order, include_prices=True, include_staff=include_admin_notes)
        pdf.ln(2)
        write_price_columns(pdf, order, payment_lines(order, order.balance, order.payment_status or "unpaid", show_status=False))
        pdf.ln(3)
        write_revision_materials(
            pdf,
            order,
            return_document_lines(order, None, return_items),
            "Return / exchange",
            compared_with=return_items or [],
            baseline=saved_item_rows(order),
            keep_removed_amount=True,
        )
    write_return_bill(pdf, order, return_items, payments=later_payments if update_items else None)
    return finish(pdf)


def combined_purchase_pdf(collection: dict, notes: str = "", terms: list[str] | None = None) -> bytes:
    """One supplier list. Quantities for the same code are already combined."""
    pdf = LetterheadPDF(
        "Purchase Order",
        notes,
        page_name=collection.get("page_name"),
        term_lines=terms,
    )
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(0, 5, pdf_text(collection["summary"]), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.multi_cell(
        0,
        5,
        "Materials and quantities to send to the supplier. This is not a customer receipt.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)
    usable = content_width(pdf)
    if not collection["warehouses"] and not collection["extras"]:
        pdf.multi_cell(0, 5, "No materials match these filters.", new_x="LMARGIN", new_y="NEXT")
    for group in collection["warehouses"]:
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, pdf_text(f"Warehouse {group['warehouse']}"), new_x="LMARGIN", new_y="NEXT")
        rows = [
            [
                line["material"],
                line["internal_code"],
                ", ".join(line.get("orders") or []) or "-",
                str(line["quantity"]),
                pesos(line["cost"]) if line.get("cost") is not None else "-",
                pesos(line["line_total"]) if line.get("line_total") is not None else "-",
            ]
            for line in group["lines"]
        ]
        write_wrapped_table(
            pdf,
            ["Material", "Internal code", "DR No.", "Qty", "Cost", "Total"],
            rows,
            [usable * 0.28, usable * 0.22, usable * 0.18, usable * 0.08, usable * 0.12, usable * 0.12],
        )
        pdf.ln(4)
    if collection["extras"]:
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, "Additional items", new_x="LMARGIN", new_y="NEXT")
        extra_rows = [[line["name"], str(line["quantity"])] for line in collection["extras"]]
        write_wrapped_table(pdf, ["Item", "Qty"], extra_rows, [usable * 0.84, usable * 0.16])
    if collection.get("grand_total") is not None:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 8, pdf_text(f"Total: {pesos(collection['grand_total'])}"), new_x="LMARGIN", new_y="NEXT")
    return finish(pdf)


def updated_order_pdf(order: SalesOrder, working: dict, terms: list[str] | None = None) -> bytes:
    """The latest update or return. The first saved order is not reprinted here."""
    pdf = LetterheadPDF(
        "Updated Order",
        working.get("note") or "",
        page_name=page_on_order(order),
        term_lines=terms,
    )
    write_info_rows(pdf, [("DR No.", order.order_number, "Page", page_label(order))])
    pdf.ln(2)
    pdf.set_font("Helvetica", size=10)
    place = ", ".join(part for part in [working.get("address"), working.get("city"), working.get("municipality")] if part)
    pdf.multi_cell(0, 5, pdf_text(f"Delivery: {working.get('delivery_mode_name') or '-'}"), new_x="LMARGIN", new_y="NEXT")
    pdf.multi_cell(0, 5, pdf_text(f"Location: {place or '-'}"), new_x="LMARGIN", new_y="NEXT")
    pdf.multi_cell(0, 5, pdf_text(f"Payment method: {working.get('payment_mode_name') or '-'}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    usable = content_width(pdf)
    original = {
        item.material_id: {"material_id": item.material_id, "name": material_label(item.material), "quantity": item.quantity, "unit_price": float(item.unit_price)}
        for item in order.items
    }
    latest = working.get("items") or []
    rows = []
    for item in latest:
        amount = Decimal(str(item["quantity"])) * Decimal(str(item["unit_price"]))
        earlier = original.get(item.get("material_id"))
        quote = line_price_quote(list(original.values()), latest, item)
        name = item.get("name") or "-"
        if quote:
            name = f"{name} ({quote})"
        rows.append([
            name,
            item.get("warehouse") or "-",
            item.get("internal_code") or "-",
            str(earlier["quantity"]) if earlier else "-",
            str(item.get("quantity")),
            pesos(item.get("unit_price")),
            pesos(amount),
        ])
    write_wrapped_table(
        pdf,
        ["Material", "Warehouse", "Internal code", "Qty", "Updated qty", "Unit price", "Amount"],
        rows,
        [usable * 0.24, usable * 0.10, usable * 0.22, usable * 0.08, usable * 0.10, usable * 0.13, usable * 0.13],
    )
    return finish(pdf)


def history_order_pdf(order: SalesOrder, events: list[dict], terms: list[str] | None = None) -> bytes:
    """The saved order, then every change with the time and the person."""
    pdf = LetterheadPDF(
        "History Order",
        printed_notes(order, include_admin=True),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, [("DR No.", order.order_number, "Page", page_label(order))])
    pdf.ln(2)
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(0, 5, pdf_text(f"Customer: {order.customer_name or '-'}"), new_x="LMARGIN", new_y="NEXT")
    pdf.multi_cell(0, 5, "Original materials", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    write_material_table(pdf, order, include_prices=True, include_staff=True)
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, "Changes", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=9)
    if not events:
        pdf.multi_cell(0, 5, "No changes have been saved yet.", new_x="LMARGIN", new_y="NEXT")
    for event in events:
        when = event.get("created_at") or ""
        who = event.get("actor_name") or "Staff"
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(0, 5, pdf_text(f"{when} · {who}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=9)
        pdf.multi_cell(0, 5, pdf_text(event.get("summary") or "-"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
    return finish(pdf)


def report_clock(value) -> str:
    """A saved time, shown in Philippine time."""
    if not value:
        return "-"
    moment = value
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return value
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(timezone(timedelta(hours=8)))
    return local.strftime("%Y-%m-%d %I:%M %p")


def write_heading(pdf: FPDF, title: str) -> None:
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")


def latest_return_moment(order: SalesOrder):
    moment = None
    for event in order.events:
        if event.kind == "return" and event.snapshot and event.created_at:
            if moment is None or event.created_at >= moment:
                moment = event.created_at
    return moment


def order_report_pdf(order: SalesOrder, history: list[dict], update_items: list[dict] | None, return_items: list[dict] | None, summary: dict | None = None, accounting: bool = False, cost_total=None, margin=None, terms: list[str] | None = None) -> bytes:
    """One order: the latest materials, the bills, and the full history."""
    pdf = LetterheadPDF(
        "Accounting Report" if accounting else "Sales Report",
        printed_notes(order, include_admin=True),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
    )
    write_info_rows(pdf, [
        ("DR No.", order.order_number, "Date", report_clock(order.created_at)),
        ("Customer", order.customer_name or "-", "Page", page_label(order)),
    ])
    pdf.ln(2)
    pdf.set_font("Helvetica", size=10)
    seller = order.seller.name if order.seller else "Not assigned"
    place = ", ".join(part for part in [order.address, order.city, order.municipality] if part) or "-"
    status = {"ongoing": "Ongoing", "complete": "Complete", "cancelled": "Cancelled"}.get(order.fulfillment_status or "ongoing", "Ongoing")
    paid_text = "-" if summary is None or summary.get("paid_amount") is None else pesos(summary["paid_amount"])
    facts = [
        f"Sales executive: {seller}",
        f"Contact: {order.contact_number or '-'}",
        f"Address: {place}",
        f"Payment method: {order.payment_mode.name if order.payment_mode else '-'}",
        f"Delivery: {order.delivery_mode.name if order.delivery_mode else '-'}",
        f"Status: {summary.get('order_status') if summary else status}",
        f"Total: {pesos(summary['total']) if summary else pesos(order_total(order))}",
        f"Paid amount: {paid_text}",
        f"Balance: {pesos(summary['balance']) if summary else pesos(order.balance or 0)}",
        f"Payment status: {summary.get('payment_status') if summary else payment_label(order.payment_status)}",
    ]
    for fact in facts:
        pdf.multi_cell(0, 5, pdf_text(fact), new_x="LMARGIN", new_y="NEXT")

    later = bool(update_items or return_items)
    write_heading(pdf, "Materials")
    write_material_table(pdf, order, include_prices=True, include_staff=True)
    write_price_columns(pdf, order, original_payment_lines(order, show_status=not later))

    return_moment = latest_return_moment(order) if return_items else None
    if update_items:
        write_revision_materials(pdf, order, update_items, "Updated materials")
        if return_items:
            write_revised_bill(pdf, order, update_items, include_payments=True, include_status=False, payments=payments_before(order, return_moment))
        else:
            write_revised_bill(pdf, order, update_items, include_payments=True, include_status=True)
    if return_items:
        baseline = update_items if update_items else saved_item_rows(order)
        write_revision_materials(
            pdf,
            order,
            return_document_lines(order, update_items, return_items),
            "Return / exchange",
            compared_with=return_items,
            baseline=baseline,
            keep_removed_amount=True,
        )
        later_payments = payments_after(order, return_moment) if update_items else None
        write_return_bill(pdf, order, return_items, payments=later_payments)

    if accounting:
        pdf.ln(2)
        pdf.set_font("Helvetica", size=10)
        if cost_total is None:
            pdf.multi_cell(0, 5, "Cost of goods: Not complete. Margin stays blank until every material has a cost.", new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.multi_cell(0, 5, pdf_text(f"Cost of goods: {pesos(cost_total)}"), new_x="LMARGIN", new_y="NEXT")
            pdf.multi_cell(0, 5, pdf_text(f"Margin: {pesos(margin)}"), new_x="LMARGIN", new_y="NEXT")

    write_heading(pdf, "History")
    pdf.set_font("Helvetica", size=9)
    if not history:
        pdf.multi_cell(0, 5, "No changes have been saved yet.", new_x="LMARGIN", new_y="NEXT")
    for event in history:
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(0, 5, pdf_text(f"{report_clock(event.get('created_at'))} · {event.get('actor_name') or 'Staff'}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=9)
        pdf.multi_cell(0, 5, pdf_text(event.get("summary") or "-"), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
    return finish(pdf)


def purchase_order_pdf(order: SalesOrder, terms: list[str] | None = None, lines: list[dict] | None = None, costs: dict | None = None) -> bytes:
    pdf = LetterheadPDF(
        "Purchase Order",
        printed_notes(order, include_admin=True),
        page_name=page_on_order(order),
        labeled_notes=True,
        term_lines=terms,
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
    write_purchase_table(pdf, order, lines, costs)
    return finish(pdf)


def write_wrapped_table(pdf: FPDF, headers: list[str], rows: list[list[str]], widths: list[float]) -> None:
    """A table whose cells wrap, so a long internal code is not cut off."""
    line = 4
    pdf.set_font("Helvetica", "B", 8)
    header_height = 6
    for width, header in zip(widths, headers):
        lines = pdf.multi_cell(max(width - 2, 4), line, fitted_text(pdf, header, width, pad=4.5), align="L", wrapmode="WORD", dry_run=True, output="LINES")
        header_height = max(header_height, len(lines) * line)
    y = pdf.get_y()
    x = pdf.l_margin
    for width, header in zip(widths, headers):
        pdf.rect(x, y, width, header_height)
        pdf.set_xy(x + 1, y + 0.4)
        pdf.multi_cell(max(width - 2, 4), line, fitted_text(pdf, header, width, pad=4.5), align="L", wrapmode="WORD", new_x="LMARGIN", new_y="NEXT")
        x += width
    pdf.set_xy(pdf.l_margin, y + header_height)
    for values in rows:
        pdf.set_font("Helvetica", size=8)
        heights = []
        for width, value in zip(widths, values):
            lines = pdf.multi_cell(width - 2, line, fitted_text(pdf, pdf_text(value or "-"), width, pad=4.5), align="L", wrapmode="WORD", dry_run=True, output="LINES")
            heights.append(max(line, len(lines) * line))
        row_height = max(heights)
        if pdf.get_y() + row_height > pdf.page_break_trigger:
            pdf.add_page()
        y = pdf.get_y()
        x = pdf.l_margin
        for width, value in zip(widths, values):
            pdf.rect(x, y, width, row_height)
            pdf.set_xy(x + 1, y)
            pdf.multi_cell(width - 2, line, fitted_text(pdf, pdf_text(value or "-"), width, pad=4.5), align="L", wrapmode="WORD", new_x="LMARGIN", new_y="NEXT")
            x += width
        pdf.set_xy(pdf.l_margin, y + row_height)


def write_material_table(pdf: FPDF, order: SalesOrder, include_prices: bool, include_staff: bool = False) -> None:
    usable = content_width(pdf)
    if include_staff:
        headers = ["Material", "Warehouse", "Internal code", "Qty"]
        widths = [usable * 0.34, usable * 0.14, usable * 0.36, usable * 0.16]
        if include_prices:
            headers = ["Material", "Warehouse", "Internal code", "Qty", "Unit price", "Amount"]
            widths = [usable * 0.24, usable * 0.12, usable * 0.28, usable * 0.08, usable * 0.14, usable * 0.14]
        rows = []
        for item in order.items:
            line_amount = Decimal(item.quantity) * Decimal(item.unit_price)
            values = [
                material_label(item.material),
                item.material.warehouse or "-",
                item.material.internal_code or "-",
                str(item.quantity),
            ]
            if include_prices:
                values.extend([pesos(item.unit_price), pesos(line_amount)])
            rows.append(values)
        write_wrapped_table(pdf, headers, rows, widths)
        return

    if include_prices:
        widths = [usable * 0.46, usable * 0.14, usable * 0.20, usable * 0.20]
        headers = ["Material", "Qty", "Unit price", "Amount"]
    else:
        widths = [usable * 0.75, usable * 0.25]
        headers = ["Material", "Quantity"]
    rows = []
    for item in order.items:
        values = [material_label(item.material), str(item.quantity)]
        if include_prices:
            line_amount = Decimal(item.quantity) * Decimal(item.unit_price)
            values.extend([pesos(item.unit_price), pesos(line_amount)])
        rows.append(values)
    write_wrapped_table(pdf, headers, rows, widths)


def write_purchase_table(pdf: FPDF, order: SalesOrder, lines: list[dict] | None = None, costs: dict | None = None) -> None:
    """Supplier copy: warehouse, internal code, DR number, cost, and line total."""
    usable = content_width(pdf)
    rows = []
    grand = Decimal("0.00")
    chosen = lines if lines is not None else saved_item_rows(order)
    for item in chosen:
        if lines is None:
            unit = next((row.material.cost for row in order.items if row.material_id == item.get("material_id")), None)
        else:
            unit = None if costs is None else costs.get(item.get("material_id"))
        quantity = Decimal(str(item.get("quantity") or 0))
        line_total = None if unit is None else (Decimal(unit) * quantity).quantize(Decimal("0.01"))
        if line_total is not None:
            grand += line_total
        rows.append([
            item.get("name") or "-",
            item.get("internal_code") or "-",
            order.order_number,
            str(item.get("quantity")),
            pesos(unit) if unit is not None else "-",
            pesos(line_total) if line_total is not None else "-",
        ])
    write_wrapped_table(
        pdf,
        ["Material", "Internal code", "DR No.", "Qty", "Cost", "Total"],
        rows,
        [usable * 0.28, usable * 0.22, usable * 0.18, usable * 0.08, usable * 0.12, usable * 0.12],
    )
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 8, pdf_text(f"Total: {pesos(grand)}"), new_x="LMARGIN", new_y="NEXT")
