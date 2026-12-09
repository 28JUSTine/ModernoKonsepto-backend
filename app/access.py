"""Which tasks each role may open.

The super admin can open everything. Other roles only open the tasks stored
for them. Signup does not use this list; a new account is always a buyer.
"""

import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AccessGrant, AccessRole

PERMISSIONS = [
    ("overview.view", "View overview"),
    ("accounts.view", "View accounts"),
    ("accounts.create", "Create accounts"),
    ("accounts.update", "Update accounts"),
    ("accounts.delete", "Delete accounts"),
    ("materials.view", "View materials"),
    ("materials.create", "Create materials"),
    ("materials.update", "Update materials"),
    ("materials.delete", "Delete materials"),
    ("categories.view", "View categories"),
    ("categories.create", "Create categories"),
    ("categories.update", "Update categories"),
    ("categories.delete", "Delete categories"),
    ("fees.view", "View fees"),
    ("fees.update", "Update fees"),
    ("payments.view", "View payment modes"),
    ("payments.update", "Update payment modes"),
    ("pages.view", "View pages and delivery"),
    ("pages.update", "Update pages and delivery"),
    ("orders.view", "View orders"),
    ("orders.create", "Create orders"),
    ("orders.update", "Update orders"),
    ("orders.balance", "Record a payment update"),
    ("orders.purchase", "Generate purchase orders"),
    ("quotations.view", "View quotations"),
    ("quotations.create", "Create quotations"),
    ("quotations.update", "Update quotations"),
    ("partnerships.view", "View partnership applications"),
    ("portfolio.update", "Edit portfolio projects"),
    ("reports.view", "View reports"),
]

PERMISSION_KEYS = {key for key, _label in PERMISSIONS}

SALES_TASKS = [
    "orders.view",
    "orders.create",
    "orders.update",
    "orders.balance",
    "quotations.view",
    "quotations.create",
    "quotations.update",
    "partnerships.view",
    "materials.view",
]
PURCHASE_TASKS = ["orders.view", "orders.purchase", "materials.view"]
ACCOUNTING_TASKS = ["reports.view", "materials.view"]
QUOTATION_TASKS = ["quotations.view", "quotations.create", "quotations.update"]

# slug, name, locked, built_in, tasks
DEFAULT_ROLES = [
    ("super_admin", "Super admin", True, True, [key for key, _label in PERMISSIONS]),
    ("sales_order", "Sales order", False, True, SALES_TASKS),
    ("purchase_order", "Purchase order", False, True, PURCHASE_TASKS),
    ("accounting", "Accounting", False, True, ACCOUNTING_TASKS),
    ("buyer", "Buyer", True, True, []),
]


def grants_for(db: Session, slug: str) -> set[str]:
    role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
    if not role:
        return set()
    rows = db.scalars(select(AccessGrant.permission).where(AccessGrant.role_id == role.id)).all()
    return set(rows)


def role_label(db: Session, slug: str) -> str:
    role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
    return role.name if role else slug


def seller_slugs(db: Session) -> set[str]:
    """Roles that type a sales order, plus the super admin."""
    slugs = {"super_admin"}
    rows = db.scalars(
        select(AccessRole.slug)
        .join(AccessGrant, AccessGrant.role_id == AccessRole.id)
        .where(AccessGrant.permission == "orders.create")
    ).all()
    slugs.update(rows)
    return slugs


def ensure_roles(db: Session) -> None:
    """Add the starting roles once. Later edits on the Roles page are left alone."""
    for index, (slug, name, locked, built_in, tasks) in enumerate(DEFAULT_ROLES):
        role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
        if role:
            continue
        role = AccessRole(slug=slug, name=name, locked=locked, built_in=built_in, sort_order=index)
        db.add(role)
        db.flush()
        for key in tasks:
            db.add(AccessGrant(role_id=role.id, permission=key))
    db.commit()


def ensure_balance_task(db: Session) -> None:
    """Let sales order and super admin edit the balance when that task is missing."""
    for slug in ("super_admin", "sales_order"):
        role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
        if not role:
            continue
        current = grants_for(db, slug)
        if "orders.balance" not in current:
            db.add(AccessGrant(role_id=role.id, permission="orders.balance"))
    db.commit()


def ensure_material_view(db: Session) -> None:
    """Let sales, purchasing, and accounting see warehouse and internal code."""
    for slug in ("super_admin", "sales_order", "purchase_order", "accounting"):
        role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
        if not role:
            continue
        if "materials.view" not in grants_for(db, slug):
            db.add(AccessGrant(role_id=role.id, permission="materials.view"))
    db.commit()


def ensure_portfolio_update(db: Session) -> None:
    """Let the super admin edit portfolio projects when that task is missing."""
    role = db.scalar(select(AccessRole).where(AccessRole.slug == "super_admin"))
    if role and "portfolio.update" not in grants_for(db, "super_admin"):
        db.add(AccessGrant(role_id=role.id, permission="portfolio.update"))
        db.commit()


def ensure_partnership_view(db: Session) -> None:
    """Let sales order and super admin open dealer applications when that task is missing."""
    for slug in ("super_admin", "sales_order"):
        role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
        if not role:
            continue
        if "partnerships.view" not in grants_for(db, slug):
            db.add(AccessGrant(role_id=role.id, permission="partnerships.view"))
    db.commit()


def ensure_quotation_tasks(db: Session) -> None:
    """Give quotation work to the sales order and super admin roles when it is missing."""
    for slug in ("super_admin", "sales_order"):
        role = db.scalar(select(AccessRole).where(AccessRole.slug == slug))
        if not role:
            continue
        current = grants_for(db, slug)
        for key in QUOTATION_TASKS:
            if key not in current:
                db.add(AccessGrant(role_id=role.id, permission=key))
    db.commit()


def permission_for(path: str, method: str) -> str | None:
    """The task required to open one admin address."""
    if not path.startswith("/api/admin"):
        return None
    rest = path[len("/api/admin"):] or "/"
    if rest == "/overview":
        return "overview.view" if method == "GET" else None
    if rest == "/order-form" or rest == "/buyers":
        return "orders.view" if method == "GET" else None
    if rest == "/quotations" or rest.startswith("/quotations/"):
        if method == "GET":
            return "quotations.view"
        if method == "POST":
            return "quotations.create"
        if method == "PUT":
            return "quotations.update"
        return None
    if rest == "/partnerships" or rest.startswith("/partnerships/"):
        return "partnerships.view" if method == "GET" else None
    if rest in {"/sellers", "/report-filters"} or rest.startswith("/reports"):
        return "reports.view" if method == "GET" else None
    if rest in {"/purchase-filters", "/purchase-list", "/purchase-order.pdf"}:
        return "orders.purchase" if method == "GET" else None
    if rest.startswith("/orders"):
        if rest.endswith("/revision") and method == "POST":
            return "orders.update"
        if rest.endswith("/fulfillment") and method == "PATCH":
            return "orders.update"
        if rest.endswith(("/updated-order.pdf", "/history-order.pdf", "/updated-sales-order.pdf", "/return-exchange.pdf")):
            return "orders.update" if method == "GET" else None
        if rest.endswith("/balance") and method == "PATCH":
            return "orders.balance"
        if rest.endswith("/payment-update") and method == "POST":
            return "orders.balance"
        if rest.endswith("/updated-payment") and method == "POST":
            return "orders.balance"
        if rest.endswith("/return-payment") and method == "POST":
            return "orders.balance"
        if rest.endswith("/amount-returned") and method == "POST":
            return "orders.balance"
        if rest.endswith("/updated-receipt.pdf") and method == "GET":
            return "orders.update"
        if rest.endswith("/purchase-order.pdf"):
            return "orders.purchase" if method == "GET" else None
        if rest.endswith("/sales-order.pdf") or rest.endswith("/delivery-receipt.pdf"):
            return "orders.update" if method == "GET" else None
        if method == "GET":
            return "orders.view"
        if method == "POST":
            return "orders.create"
        if method in {"PUT", "PATCH"}:
            return "orders.update"
        return None
    if rest.startswith("/materials"):
        if "template" in rest or rest.startswith("/materials/upload"):
            return "materials.create" if method in {"GET", "POST"} else None
        if method == "GET":
            return "materials.view"
        if rest == "/materials/images" and method == "POST":
            return "materials.update"
        if method == "POST":
            return "materials.create"
        if method == "PUT":
            return "materials.update"
        if method == "DELETE":
            return "materials.delete"
        return None
    if rest.startswith("/categories"):
        return _by_method(method, "categories")
    if rest.startswith("/accounts"):
        return _by_method(method, "accounts")
    if rest.startswith(("/discount-types", "/delivery-fees", "/assistance-fees")):
        if method == "GET":
            return "fees.view"
        if method in {"POST", "PUT", "DELETE"}:
            return "fees.update"
        return None
    if rest.startswith("/payment-modes"):
        if method == "GET":
            return "payments.view"
        if method in {"POST", "PUT", "DELETE"}:
            return "payments.update"
        return None
    if rest.startswith(("/page-names", "/delivery-modes", "/stores", "/document-terms")):
        if method == "GET":
            return "pages.view"
        if method in {"POST", "PUT", "DELETE"}:
            return "pages.update"
        return None
    if rest.startswith("/portfolio"):
        return "portfolio.update" if method in {"GET", "POST", "PUT", "DELETE"} else None
    return None


def _by_method(method: str, area: str) -> str | None:
    if method == "GET":
        return f"{area}.view"
    if method == "POST":
        return f"{area}.create"
    if method == "PUT":
        return f"{area}.update"
    if method == "DELETE":
        return f"{area}.delete"
    return None


def slug_for(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return (slug or "role")[:40]


def unique_slug(db: Session, name: str) -> str:
    base = slug_for(name)
    slug = base
    number = 2
    while db.scalar(select(AccessRole).where(AccessRole.slug == slug)):
        suffix = f"_{number}"
        slug = f"{base[:40 - len(suffix)]}{suffix}"
        number += 1
    return slug


def checked_permissions(keys: list[str]) -> list[str]:
    cleaned = []
    for key in keys:
        if key not in PERMISSION_KEYS:
            raise HTTPException(status_code=422, detail="Choose tasks from the list.")
        if key not in cleaned:
            cleaned.append(key)
    return cleaned
