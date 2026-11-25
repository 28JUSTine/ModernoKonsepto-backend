"""Numbers for the admin overview. The charts read the same records as the other admin tabs."""

from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Category, DeliveryFee, DeliveryMode, Material, PageName, PaymentMode, User
from .ordering import list_orders, order_total
from .reports import sold_on
from .serialize import money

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
    today = today or sold_on_now()
    orders = list_orders(db)
    by_month = {(year, month): {"total": 0, "orders": 0} for year, month in recent_months(today)}
    page_counts = Counter()
    payment_counts = Counter()
    sales_total = 0

    for order in orders:
        sold = sold_on(order.created_at)
        amount = money(order_total(order)) or 0
        sales_total += amount
        bucket = by_month.get((sold.year, sold.month))
        if bucket is not None:
            bucket["total"] = round(bucket["total"] + amount, 2)
            bucket["orders"] += 1
        page_counts[order.page_name_id] += 1
        payment_counts[order.payment_mode_id] += 1

    return {
        "accounts": role_counts(db),
        "material_count": count_rows(db, Material),
        "category_count": count_rows(db, Category),
        "delivery_fee_count": count_rows(db, DeliveryFee),
        "order_count": len(orders),
        "sales_total": round(sales_total, 2),
        "sales_by_month": [
            {"label": f"{MONTH_LABELS[month - 1]} {year}", "total": bucket["total"], "orders": bucket["orders"]}
            for (year, month), bucket in by_month.items()
        ],
        "orders_by_page": labeled_counts(db, PageName, page_counts, empty_label="Not assigned"),
        "orders_by_payment": labeled_counts(db, PaymentMode, payment_counts, empty_label=None),
        "materials_by_category": materials_by_category(db),
    }


def sold_on_now() -> date:
    return sold_on(datetime.now(timezone.utc))


def count_rows(db: Session, model) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def role_counts(db: Session) -> dict:
    rows = db.execute(select(User.role, func.count()).group_by(User.role)).all()
    counts = {role: count for role, count in rows}
    return {"admin": counts.get("admin", 0), "buyer": counts.get("buyer", 0)}


def labeled_counts(db: Session, model, counts: Counter, empty_label: str | None) -> list[dict]:
    rows = []
    for item in db.scalars(select(model).order_by(model.sort_order, model.id)).all():
        rows.append({"label": item.name, "orders": counts.get(item.id, 0)})
    missing = counts.get(None, 0)
    if empty_label and missing:
        rows.append({"label": empty_label, "orders": missing})
    return rows


def materials_by_category(db: Session) -> list[dict]:
    categories = db.scalars(select(Category).order_by(Category.sort_order, Category.id)).all()
    counts = dict(
        db.execute(select(Material.category_id, func.count()).group_by(Material.category_id)).all()
    )
    return [{"label": category.name, "count": counts.get(category.id, 0)} for category in categories]
