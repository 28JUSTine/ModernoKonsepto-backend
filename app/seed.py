"""Fill an empty database with the lookup lists and the starter admin.

Categories and materials already live in the database, so this does not
read the old catalog files. Running this again does not duplicate rows.
Delivery fees stay empty on purpose.
"""

import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .access import (
    ensure_balance_task,
    ensure_material_view,
    ensure_order_actions,
    ensure_partnership_view,
    ensure_portfolio_update,
    ensure_quotation_tasks,
    ensure_roles,
    ensure_super_tasks,
    ensure_tasks,
)
from .groups import ensure_groups
from .content import seed_document_content
from .catalog_import import apply_catalog
from .config import ADMIN_EMAIL, ADMIN_NAME, ADMIN_PASSWORD
from .models import DeliveryMode, DiscountType, PageName, PaymentMode, User
from .security import hash_password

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
# Real store points. A page keeps a city an admin already typed.
PAGE_PLACES = {
    "ayos bahay": ("Bacoor, Cavite", Decimal("14.380891"), Decimal("120.994530")),
    "luxe ceiling": ("San Juan, Manila", Decimal("14.597119"), Decimal("121.041252")),
    "inno woods": ("San Mateo, Rizal", Decimal("14.691224"), Decimal("121.117095")),
    "moderno": ("San Mateo, Rizal", Decimal("14.691224"), Decimal("121.117095")),
    "moderno konsepto": ("San Mateo, Rizal", Decimal("14.691224"), Decimal("121.117095")),
}
DELIVERY_MODES = ["In-house", "3rd Party", "Pick Up"]
# Starting rates. An admin can change the percent on the Fees page.
DISCOUNT_TYPES = [("PWD", Decimal("20.00")), ("Senior", Decimal("20.00"))]


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "item"


def seed(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(PaymentMode)) == 0:
        for index, (code, name, details) in enumerate(PAYMENT_MODES):
            db.add(PaymentMode(code=code, name=name, details=details, active=True, sort_order=index))
        db.commit()

    if db.scalar(select(func.count()).select_from(PageName)) == 0:
        for index, name in enumerate(PAGE_NAMES):
            db.add(PageName(slug=slugify(name), name=name, sort_order=index))
        db.commit()

    for page in db.scalars(select(PageName)).all():
        place = PAGE_PLACES.get(page.name.casefold())
        if not place or page.city:
            continue
        page.city, page.latitude, page.longitude = place
    db.commit()

    if db.scalar(select(func.count()).select_from(DiscountType)) == 0:
        for name, percent in DISCOUNT_TYPES:
            db.add(DiscountType(name=name, kind="percent", percent=percent, amount=Decimal("0.00")))
        db.commit()

    ensure_roles(db)
    ensure_tasks(db)
    ensure_super_tasks(db)
    ensure_order_actions(db)
    ensure_quotation_tasks(db)
    ensure_balance_task(db)
    ensure_material_view(db)
    ensure_partnership_view(db)
    ensure_portfolio_update(db)
    seed_document_content(db)
    apply_catalog(db)
    ensure_groups(db)

    if db.scalar(select(func.count()).select_from(DeliveryMode)) == 0:
        for index, name in enumerate(DELIVERY_MODES):
            db.add(DeliveryMode(name=name, sort_order=index))
        db.commit()

    admin = db.scalar(select(User).where(User.role == "super_admin"))
    if not admin:
        db.add(
            User(
                role="super_admin",
                name=ADMIN_NAME,
                email=ADMIN_EMAIL.lower(),
                phone="09000000000",
                birth_date=date(1990, 1, 1),
                password_hash=hash_password(ADMIN_PASSWORD),
            )
        )
        db.commit()
