"""Sales and accounting reports.

There were no older report files to update. Both reports read sales orders.
Dates use Philippine time. Cost is the material's current cost, so it can
still be blank, and a later cost edit does not change the saved selling price.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import seller_slugs
from .models import Material, OrderEvent, PageName, PaymentMode, User
from .ordering import current_order_lines, goods_total, latest_order_figures, list_orders, order_total, refunds_total, revised_bill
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


def order_cost(lines: list[dict], costs: dict) -> Decimal | None:
    """Current cost of the latest goods. None when any material still has a blank cost."""
    total = Decimal("0.00")
    for item in lines:
        cost = costs.get(item.get("material_id"))
        if cost is None:
            return None
        total += Decimal(str(item.get("quantity") or 0)) * Decimal(cost)
    return total.quantize(Decimal("0.01"))


def materials_text(lines: list[dict]) -> str:
    """Shade, warehouse, and internal code for each latest line. Reports are staff copies."""
    written = []
    for item in lines:
        warehouse = item.get("warehouse") or "-"
        code = item.get("internal_code") or "-"
        written.append(f"{item.get('quantity')} x {item.get('name') or '-'} ({warehouse} / {code})")
    if not written:
        return "-"
    return "; ".join(written)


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


def shown_amount(value) -> float:
    if value is None:
        return 0.0
    return float(value)


def fulfillment_label(order) -> str:
    labels = {"ongoing": "Ongoing", "complete": "Complete", "cancelled": "Cancelled"}
    return labels.get(order.fulfillment_status or "ongoing", "Ongoing")


def base_row(order, lines: list[dict], figure: dict | None) -> dict:
    """The same total, paid amount, balance, and payment status as the orders list."""
    if figure is None:
        goods = money(goods_total(order))
        total = money(order_total(order))
        balance = shown_amount(order.balance)
        status = order.payment_status
        paid = None if order.paid_amount is None else money(order.paid_amount)
    else:
        bill = revised_bill(order, lines)
        goods = bill["goods_total"]
        total = figure["total"]
        balance = shown_amount(figure["balance"])
        status = figure["payment_status"]
        paid = figure["paid_amount"]
    return {
        "id": order.id,
        "date": sold_on(order.created_at).isoformat(),
        "order_number": order.order_number,
        "buyer_name": order.customer_name or (order.buyer.name if order.buyer else "Customer"),
        "seller_name": order.seller.name if order.seller else "Not assigned",
        "page_name": order.page_name.name if order.page_name else "Not assigned",
        "payment_mode": order.payment_mode.name,
        "payment_status": payment_label(status),
        "order_status": fulfillment_label(order),
        "materials": materials_text(lines),
        "goods_total": goods,
        "delivery_fee": money(order.delivery_fee),
        "total": total,
        "paid_amount": paid,
        "payment_updates": updates_text(order),
        "payment_update_total": money(sum((Decimal(row.amount) for row in order.payments), Decimal("0.00"))),
        "amount_returned": money(refunds_total(order)),
        "balance": balance,
    }


def accounting_row(order, lines: list[dict], figure: dict | None, costs: dict) -> dict:
    row = base_row(order, lines, figure)
    cost = order_cost(lines, costs)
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
    returned = sum((Decimal(str(row.get("amount_returned") or 0)) for row in rows), Decimal("0.00"))
    totals = {
        "order_count": len(rows),
        "goods_total": money(goods),
        "delivery_fee": money(fees),
        "total": money(grand),
        "paid_amount": money(paid),
        "payment_updates": money(updates),
        "amount_returned": money(returned),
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


def revision_events(db: Session, order_ids: list[int]) -> dict[int, list]:
    """Update and return events for these orders, oldest first."""
    if not order_ids:
        return {}
    found = db.scalars(
        select(OrderEvent)
        .where(OrderEvent.sales_order_id.in_(order_ids), OrderEvent.kind.in_(("update", "return")))
        .order_by(OrderEvent.created_at, OrderEvent.id)
    ).all()
    grouped: dict[int, list] = {}
    for event in found:
        grouped.setdefault(event.sales_order_id, []).append(event)
    return grouped


def material_costs(db: Session, lines_by_order: dict[int, list[dict]], orders) -> dict:
    """Cost by material. A line added in an exchange is included even when it was not on the first order."""
    costs = {}
    for order in orders:
        for item in order.items:
            costs[item.material_id] = item.material.cost
    missing = set()
    for lines in lines_by_order.values():
        for line in lines:
            material_id = line.get("material_id")
            if material_id not in costs:
                missing.add(material_id)
    if missing:
        for material in db.scalars(select(Material).where(Material.id.in_(missing))):
            costs[material.id] = material.cost
    return costs


def build_report(db: Session, kind: str, filters: ReportFilters) -> dict:
    accounting = kind == "accounting"
    orders = [order for order in list_orders(db) if matches(order, filters)]
    events = revision_events(db, [order.id for order in orders])
    figures = latest_order_figures(db, orders)
    lines_by_order = {order.id: current_order_lines(order, events.get(order.id, [])) for order in orders}
    costs = material_costs(db, lines_by_order, orders) if accounting else {}
    rows = []
    for order in orders:
        lines = lines_by_order[order.id]
        figure = figures.get(order.id)
        if accounting:
            rows.append(accounting_row(order, lines, figure, costs))
        else:
            rows.append(base_row(order, lines, figure))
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
