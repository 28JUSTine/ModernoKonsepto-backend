"""Fill an empty database from the catalog JSON and the fixed lookup lists.

Running this again does not duplicate rows. Delivery fees stay empty on purpose.
"""

import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import ADMIN_EMAIL, ADMIN_NAME, ADMIN_PASSWORD
from .models import Category, DeliveryMode, Material, PageName, PaymentMode, User
from .security import hash_password
from .storage import load_data

PAYMENT_MODES = [
    (
        "gcash",
        "GCash",
        "Mock only. GCash number 0917 000 0000, account name Moderno Konsepto. Replace this when the real account is ready.",
    ),
    (
        "bank-transfer",
        "Bank Transfer",
        "Mock only. Sample Bank, account name Moderno Konsepto, account number 0000-0000-0000. Replace this when the real account is ready.",
    ),
    (
        "credit-card",
        "Credit Card",
        "Mock only. Card payments are recorded on the order. No card is charged yet.",
    ),
    (
        "cod",
        "Cash on Delivery",
        "Pay when the order is delivered or picked up.",
    ),
]

PAGE_NAMES = ["Inno Woods", "Ayos Bahay", "Moderno", "Luxe Ceiling"]
DELIVERY_MODES = ["In-house", "3rd Party", "Pick Up"]


def first_amount(label: str) -> Decimal:
    """Pull the first number out of a label like '₱1,033.85 / panel'."""
    match = re.search(r"(\d[\d,]*(?:\.\d+)?)", label or "")
    if not match:
        return Decimal("0.00")
    return Decimal(match.group(1).replace(",", "")).quantize(Decimal("0.01"))


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "item"


def seed(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(Category)) == 0:
        for index, row in enumerate(load_data("categories")):
            db.add(
                Category(
                    slug=row["slug"],
                    name=row["name"],
                    short_name=row["short_name"],
                    description=row.get("description") or "",
                    swatch=row.get("swatch") or [],
                    image=row.get("image"),
                    sort_order=index,
                )
            )
        db.commit()

    categories = {row.slug: row for row in db.scalars(select(Category))}
    if db.scalar(select(func.count()).select_from(Material)) == 0:
        for index, row in enumerate(load_data("products")):
            category = categories.get(row["category"])
            if not category:
                raise RuntimeError(f"Product {row['slug']} uses unknown category {row['category']}")
            db.add(
                Material(
                    slug=row["slug"],
                    name=row["name"],
                    category_id=category.id,
                    summary=row.get("summary") or "",
                    description=row.get("description") or "",
                    features=row.get("features") or [],
                    specs=row.get("specs") or {},
                    price_label=row.get("price") or "",
                    selling_price=first_amount(row.get("price") or ""),
                    cost=None,
                    stock_quantity=None,
                    colors=row.get("colors") or [],
                    tags=row.get("tags") or [],
                    featured=bool(row.get("featured")),
                    image=row.get("image"),
                    sort_order=index,
                )
            )
        db.commit()

    if db.scalar(select(func.count()).select_from(PaymentMode)) == 0:
        for index, (code, name, details) in enumerate(PAYMENT_MODES):
            db.add(PaymentMode(code=code, name=name, details=details, active=True, sort_order=index))
        db.commit()

    if db.scalar(select(func.count()).select_from(PageName)) == 0:
        for index, name in enumerate(PAGE_NAMES):
            db.add(PageName(slug=slugify(name), name=name, sort_order=index))
        db.commit()

    if db.scalar(select(func.count()).select_from(DeliveryMode)) == 0:
        for index, name in enumerate(DELIVERY_MODES):
            db.add(DeliveryMode(name=name, sort_order=index))
        db.commit()

    admin = db.scalar(select(User).where(User.role == "admin"))
    if not admin:
        db.add(
            User(
                role="admin",
                name=ADMIN_NAME,
                email=ADMIN_EMAIL.lower(),
                phone="09000000000",
                birth_date=date(1990, 1, 1),
                password_hash=hash_password(ADMIN_PASSWORD),
            )
        )
        db.commit()
