"""Sales and accounting reports.

There were no older report files to update. Both reports read sales orders.
Dates use Philippine time. Cost is the material's current cost, so it can
still be blank, and a later cost edit does not change the saved selling price.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .access import seller_slugs
from .models import PageName, PaymentMode, User
from .ordering import goods_total, list_orders, material_label, order_total
from .serialize import money

PH_TIME = timezone(timedelta(hours=8))


@dataclass
class ReportFilters:
    date_from: date | None = None
    date_to: date | None = None
    year: int | None = None
    month: int | None = None
    seller: int | str | None = None
    page: int | str | None = None
    payment_mode_id: int | None = None
    seller_label: str = ""
    page_label: str = ""
    payment_label: str = ""


def sold_on(created_at: datetime) -> date:
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return created_at.astimezone(PH_TIME).date()


def choice(value: str | None) -> int | str | None:
    """Empty means all. 'none' means the field was never set. A number is an id."""
    if value is None or value.strip() == "":
        return None
    cleaned = value.strip()
    if cleaned == "none":
        return "none"
    if cleaned.isdigit():
        return int(cleaned)
    raise HTTPException(status_code=422, detail="Choose a filter from the list.")


def checked_filters(
    db: Session,
    *,
    date_from: date | None,
    date_to: date | None,
    year: int | None,
    month: int | None,
    seller: str | None,
    page_name: str | None,
    payment_mode: str | None,
) -> ReportFilters:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="The start date must be on or before the end date.")
    if year is not None and not 2000 <= year <= 2100:
        raise HTTPException(status_code=422, detail="Enter a year between 2000 and 2100.")
    if month is not None and not 1 <= month <= 12:
        raise HTTPException(status_code=422, detail="Choose a month from 1 to 12.")

    filters = ReportFilters(
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
        seller=choice(seller),
        page=choice(page_name),
        payment_mode_id=None,
    )
    payment = choice(payment_mode)
    if payment == "none":
        raise HTTPException(status_code=422, detail="Choose a payment mode from the list.")
    filters.payment_mode_id = payment if isinstance(payment, int) else None

    if isinstance(filters.seller, int):
        user = db.get(User, filters.seller)
        if not user or user.role not in seller_slugs(db):
            raise HTTPException(status_code=422, detail="Choose a sales executive from the list.")
        filters.seller_label = user.name
    elif filters.seller == "none":
        filters.seller_label = "Not assigned"

    if isinstance(filters.page, int):
        page = db.get(PageName, filters.page)
        if not page:
            raise HTTPException(status_code=422, detail="Choose a page from the list.")
        filters.page_label = page.name
    elif filters.page == "none":
        filters.page_label = "Not assigned"

    if filters.payment_mode_id is not None:
        mode = db.get(PaymentMode, filters.payment_mode_id)
        if not mode:
            raise HTTPException(status_code=422, detail="Choose a payment mode from the list.")
        filters.payment_label = mode.name
    return filters


def describe(filters: ReportFilters) -> str:
    parts = []
    if filters.date_from or filters.date_to:
        start = filters.date_from.isoformat() if filters.date_from else "the start"
        end = filters.date_to.isoformat() if filters.date_to else "today"
        parts.append(f"Dates {start} to {end}")
    if filters.year:
        parts.append(f"Year {filters.year}")
    if filters.month:
        parts.append(f"Month {filters.month}")
    if filters.seller_label:
        parts.append(f"Sales executive {filters.seller_label}")
    if filters.page_label:
        parts.append(f"Page {filters.page_label}")
    if filters.payment_label:
        parts.append(f"Payment {filters.payment_label}")
    return ". ".join(parts) if parts else "All orders"


def matches(order, filters: ReportFilters) -> bool:
    sold = sold_on(order.created_at)
    if filters.date_from and sold < filters.date_from:
        return False
    if filters.date_to and sold > filters.date_to:
        return False
    if filters.year and sold.year != filters.year:
        return False
    if filters.month and sold.month != filters.month:
        return False
    if filters.seller == "none" and order.seller_id is not None:
        return False
    if isinstance(filters.seller, int) and order.seller_id != filters.seller:
        return False
    if filters.page == "none" and order.page_name_id is not None:
        return False
    if isinstance(filters.page, int) and order.page_name_id != filters.page:
        return False
    if filters.payment_mode_id is not None and order.payment_mode_id != filters.payment_mode_id:
        return False
    return True


def order_cost(order) -> Decimal | None:
    """Current cost of the goods. None when any material still has a blank cost."""
    total = Decimal("0.00")
    for item in order.items:
        if item.material.cost is None:
            return None
        total += Decimal(item.quantity) * Decimal(item.material.cost)
    return total.quantize(Decimal("0.01"))


def materials_text(order) -> str:
    """Shade, warehouse, and internal code for each line. Reports are staff copies."""
    lines = []
    for item in order.items:
        warehouse = item.material.warehouse or "-"
        code = item.material.internal_code or "-"
        lines.append(f"{item.quantity} x {material_label(item.material)} ({warehouse} / {code})")
    if not lines:
        return "-"
    return "; ".join(lines)


def updates_text(order) -> str:
    """Later payments, so a report can trace what was added after the original paid amount."""
    rows = sorted(order.payments, key=lambda row: row.created_at or row.id)
    if not rows:
        return "-"
    parts = []
    for row in rows:
        when = sold_on(row.created_at).isoformat() if row.created_at else "-"
        amount = Decimal(row.amount).quantize(Decimal("0.01"))
        parts.append(f"{when} PHP {amount:,.2f}")
    return "; ".join(parts)


def payment_label(status: str) -> str:
    if status == "paid":
        return "Paid"
    if status == "partial":
        return "Partially-Paid"
    return "Not Paid"


def base_row(order) -> dict:
    goods = goods_total(order)
    return {
        "date": sold_on(order.created_at).isoformat(),
        "order_number": order.order_number,
        "buyer_name": order.customer_name or (order.buyer.name if order.buyer else "Customer"),
        "seller_name": order.seller.name if order.seller else "Not assigned",
        "page_name": order.page_name.name if order.page_name else "Not assigned",
        "payment_mode": order.payment_mode.name,
        "payment_status": payment_label(order.payment_status),
        "materials": materials_text(order),
        "goods_total": money(goods),
        "delivery_fee": money(order.delivery_fee),
        "total": money(order_total(order)),
        "paid_amount": None if order.paid_amount is None else money(order.paid_amount),
        "payment_updates": updates_text(order),
        "payment_update_total": money(sum((Decimal(row.amount) for row in order.payments), Decimal("0.00"))),
        "balance": money(Decimal("0.00") if order.balance is None else order.balance),
    }


def accounting_row(order) -> dict:
    row = base_row(order)
    cost = order_cost(order)
    row["cost_total"] = money(cost)
    if cost is None:
        row["margin"] = None
    else:
        row["margin"] = money(Decimal(str(row["goods_total"])) - cost)
    return row


def report_totals(rows: list[dict], accounting: bool) -> dict:
    goods = sum((Decimal(str(row["goods_total"])) for row in rows), Decimal("0.00"))
    fees = sum((Decimal(str(row["delivery_fee"])) for row in rows), Decimal("0.00"))
    grand = sum((Decimal(str(row["total"])) for row in rows), Decimal("0.00"))
    paid = sum((Decimal(str(row["paid_amount"] or 0)) for row in rows), Decimal("0.00"))
    owed = sum((Decimal(str(row["balance"] or 0)) for row in rows), Decimal("0.00"))
    updates = sum((Decimal(str(row["payment_update_total"] or 0)) for row in rows), Decimal("0.00"))
    totals = {
        "order_count": len(rows),
        "goods_total": money(goods),
        "delivery_fee": money(fees),
        "total": money(grand),
        "paid_amount": money(paid),
        "payment_updates": money(updates),
        "balance": money(owed),
    }
    if not accounting:
        return totals
    if rows and all(row["cost_total"] is not None for row in rows):
        cost = sum((Decimal(str(row["cost_total"])) for row in rows), Decimal("0.00"))
        totals["cost_total"] = money(cost)
        totals["margin"] = money(goods - cost)
    else:
        totals["cost_total"] = None
        totals["margin"] = None
    return totals


def build_report(db: Session, kind: str, filters: ReportFilters) -> dict:
    accounting = kind == "accounting"
    rows = []
    for order in list_orders(db):
        if not matches(order, filters):
            continue
        rows.append(accounting_row(order) if accounting else base_row(order))
    rows.sort(key=lambda row: (row["date"], row["order_number"]), reverse=True)
    report = {
        "kind": kind,
        "summary": describe(filters),
        "page_label": filters.page_label,
        "rows": rows,
        "totals": report_totals(rows, accounting),
    }
    if accounting:
        report["cost_note"] = (
            "Cost is the material's current cost. It stays blank until an admin sets it. "
            "Margin uses the goods total minus that cost, and it is hidden when any cost is still blank."
        )
    return report
