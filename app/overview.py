"""Numbers for the admin overview. The charts read the same records as the other admin tabs."""

from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    AssistanceFee,
    Category,
    DeliveryFee,
    DiscountType,
    Material,
    PageName,
    PaymentMode,
    SalesOrder,
    User,
)
from .ordering import list_orders, order_total
from .reports import sold_on
from .serialize import money
from .storage import load_submissions

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def recent_months(today: date, count: int = 6) -> list[tuple[int, int]]:
    months = []
    year = today.year
    month = today.month
    for _ in range(count):
        months.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()
    return months


def build_overview(db: Session, today: date | None = None) -> dict:
    facts = order_facts(db, today)
    return {
        "accounts": role_counts(db),
        "material_count": count_rows(db, Material),
        "order_count": facts["order_count"],
        "sales_today": facts["sales_today"],
        "sales_total": facts["sales_total"],
        "sales_by_month": facts["sales_by_month"],
        "orders_by_page": facts["orders_by_page"],
        "orders_by_payment": facts["orders_by_payment"],
        "partnership_count": partnership_count(),
    }


def build_role_overview(db: Session, permissions: set[str]) -> dict:
    """Counts for one role. Each card matches a task that role is allowed to open."""
    allowed = set(permissions)
    cards = []
    charts = []
    used = set()
    facts = None

    def numbers():
        nonlocal facts
        if facts is None:
            facts = order_facts(db)
        return facts

    def add_card(key: str, label: str, value, destination: str, money_value: bool = False) -> None:
        if key in used:
            return
        used.add(key)
        cards.append({
            "label": label,
            "value": value,
            "to": destination,
            "money": money_value,
        })

    sees_orders = bool(allowed & {
        "orders.view",
        "orders.create",
        "orders.edit",
        "orders.update",
        "orders.return",
        "orders.cancel",
        "orders.purchase",
    })
    sees_payment_status = bool(allowed & {"orders.create", "orders.update"})
    sees_purchase = "orders.purchase" in allowed
    sees_reports = "reports.view" in allowed

    if sees_orders or sees_reports:
        destination = "/admin/orders" if sees_orders else "/admin/reports"
        add_card("orders", "Sales orders", numbers()["order_count"], destination)
    if sees_payment_status:
        add_card("paid", "Paid", numbers()["paid_count"], "/admin/orders")
        add_card("unpaid", "Not paid", numbers()["unpaid_count"], "/admin/orders")
        charts.append({
            "title": "Paid and not paid",
            "value_key": "orders",
            "money": False,
            "rows": [
                {"label": "Paid", "orders": numbers()["paid_count"]},
                {"label": "Not paid", "orders": numbers()["unpaid_count"]},
            ],
        })
    if sees_purchase:
        charts.append({
            "title": "Orders by page",
            "value_key": "orders",
            "money": False,
            "rows": numbers()["orders_by_page"],
        })
    if sees_reports:
        add_card("sales_total", "Sales total", numbers()["sales_total"], "/admin/reports", money_value=True)
        add_card("paid_sales", "Paid sales", numbers()["paid_total"], "/admin/reports", money_value=True)
        add_card("unpaid_sales", "Not paid sales", numbers()["unpaid_total"], "/admin/reports", money_value=True)
        charts.append({
            "title": "Sales by month",
            "value_key": "total",
            "money": True,
            "rows": numbers()["sales_by_month"],
        })
    if "quotations.view" in allowed:
        add_card("quotations", "Quotations", count_kind(db, "quotation"), "/admin/orders/quotations")
    if "partnerships.view" in allowed:
        add_card("partnerships", "Partnerships", partnership_count(), "/admin/partnerships")
    if "accounts.view" in allowed:
        add_card("accounts", "Accounts", count_rows(db, User), "/admin/accounts")
    if "materials.view" in allowed:
        add_card("materials", "Materials", count_rows(db, Material), "/admin/materials")
    if "categories.view" in allowed:
        add_card("categories", "Categories", count_rows(db, Category), "/admin/categories")
    if "fees.view" in allowed:
        add_card("delivery_fees", "Delivery fees", count_rows(db, DeliveryFee), "/admin/delivery-fees")
        add_card("assistance_fees", "Assistance fees", count_rows(db, AssistanceFee), "/admin/delivery-fees")
        add_card("discounts", "Discounts", count_rows(db, DiscountType), "/admin/delivery-fees")
    if "payments.view" in allowed:
        add_card("payments", "Payment modes", count_rows(db, PaymentMode), "/admin/payment-modes")
    if "pages.view" in allowed:
        add_card("pages", "Pages", count_rows(db, PageName), "/admin/sales-setup")

    return {"cards": cards, "charts": charts}


def order_facts(db: Session, today: date | None = None) -> dict:
    today = today or sold_on_now()
    orders = list_orders(db)
    by_month = {(year, month): {"total": 0, "orders": 0} for year, month in recent_months(today)}
    page_counts = Counter()
    payment_counts = Counter()
    sales_total = 0
    sales_today = 0
    paid_count = 0
    unpaid_count = 0
    paid_total = 0
    unpaid_total = 0

    for order in orders:
        sold = sold_on(order.created_at)
        amount = money(order_total(order)) or 0
        sales_total += amount
        if sold == today:
            sales_today += amount
        if order.payment_status == "paid":
            paid_count += 1
            paid_total += amount
        else:
            unpaid_count += 1
            unpaid_total += amount
        bucket = by_month.get((sold.year, sold.month))
        if bucket is not None:
            bucket["total"] = round(bucket["total"] + amount, 2)
            bucket["orders"] += 1
        page_counts[order.page_name_id] += 1
        payment_counts[order.payment_mode_id] += 1

    return {
        "order_count": len(orders),
        "sales_today": round(sales_today, 2),
        "sales_total": round(sales_total, 2),
        "paid_count": paid_count,
        "unpaid_count": unpaid_count,
        "paid_total": round(paid_total, 2),
        "unpaid_total": round(unpaid_total, 2),
        "sales_by_month": [
            {"label": f"{MONTH_LABELS[month - 1]} {year}", "total": bucket["total"], "orders": bucket["orders"]}
            for (year, month), bucket in by_month.items()
        ],
        "orders_by_page": labeled_counts(db, PageName, page_counts, empty_label="Not assigned"),
        "orders_by_payment": labeled_counts(db, PaymentMode, payment_counts, empty_label=None),
    }


def sold_on_now() -> date:
    return sold_on(datetime.now(timezone.utc))


def count_rows(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def partnership_count() -> int:
    return len(load_submissions("partnerships"))


def count_kind(db: Session, kind: str) -> int:
    return db.scalar(select(func.count()).select_from(SalesOrder).where(SalesOrder.kind == kind)) or 0


def role_counts(db: Session) -> dict:
    rows = db.execute(select(User.role, func.count()).group_by(User.role)).all()
    counts = {role: count for role, count in rows}
    return {
        "admin": counts.get("super_admin", 0),
        "super_admin": counts.get("super_admin", 0),
        "sales_order": counts.get("sales_order", 0),
        "purchase_order": counts.get("purchase_order", 0),
        "accounting": counts.get("accounting", 0),
        "buyer": counts.get("buyer", 0),
    }


def labeled_counts(db: Session, model, counts: Counter, empty_label: str | None) -> list[dict]:
    rows = []
    for item in db.scalars(select(model).order_by(model.sort_order, model.id)).all():
        row = {"label": item.name, "orders": counts.get(item.id, 0)}
        logo = getattr(item, "logo_url", "") or ""
        if logo:
            row["logo"] = logo
        rows.append(row)
    missing = counts.get(None, 0)
    if empty_label and missing:
        rows.append({"label": empty_label, "orders": missing})
    return rows

