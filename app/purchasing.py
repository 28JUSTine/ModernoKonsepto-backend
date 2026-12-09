"""Collect materials to buy from many orders.

A purchase order is not one sales order. Lines that share a warehouse and an
internal code are added together, so the supplier receives one quantity and
the material code.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .models import Material, PageName
from .ordering import current_order_lines, list_orders, material_label
from .serialize import money
from .reports import checked_filters, matches, material_costs, revision_events


@dataclass
class PurchaseChoice:
    warehouse: str = ""
    material_id: int | None = None
    internal_code: str = ""
    extras: list[dict] = field(default_factory=list)


def extra_lines(names: list[str], quantities: list[str]) -> list[dict]:
    """Typed items that are not in the material list. Blank rows are skipped."""
    lines = []
    for index, name in enumerate(names):
        text = name.strip()
        if not text:
            continue
        raw = quantities[index].strip() if index < len(quantities) else "1"
        if not raw.isdigit() or int(raw) < 1:
            raise HTTPException(status_code=422, detail="Enter a quantity of 1 or more for each additional item.")
        lines.append({"name": text[:160], "quantity": int(raw)})
    return lines


def _line_matches(warehouse: str, code: str, material_id: int, choice: PurchaseChoice) -> bool:
    if choice.warehouse and warehouse != choice.warehouse:
        return False
    if choice.material_id is not None and material_id != choice.material_id:
        return False
    if choice.internal_code and code != choice.internal_code:
        return False
    return True


def collect_purchase(db: Session, report_filters, choice: PurchaseChoice) -> dict:
    """Sum the quantities that should be bought together."""
    grouped: dict[tuple, dict] = {}
    order_numbers = []
    orders = [order for order in list_orders(db) if matches(order, report_filters)]
    events = revision_events(db, [order.id for order in orders])
    lines_by_order = {order.id: current_order_lines(order, events.get(order.id, [])) for order in orders}
    costs = material_costs(db, lines_by_order, orders)
    for order in orders:
        used = False
        for item in lines_by_order[order.id]:
            warehouse = item.get("warehouse") or ""
            code = item.get("internal_code") or ""
            material_id = item.get("material_id")
            if not _line_matches(warehouse, code, material_id, choice):
                continue
            used = True
            warehouse_name = warehouse or "Not set"
            key = (warehouse_name, code or f"material-{material_id}")
            found = grouped.get(key)
            if found is None:
                found = {
                    "warehouse": warehouse_name,
                    "material": item.get("name") or "-",
                    "internal_code": code or "-",
                    "quantity": 0,
                    "orders": [],
                    "cost": None,
                    "line_total": None,
                }
                grouped[key] = found
            found["quantity"] += int(item.get("quantity") or 0)
            unit_cost = costs.get(material_id)
            if unit_cost is not None:
                unit = Decimal(unit_cost)
                line_total = (unit * found["quantity"]).quantize(Decimal("0.01"))
                found["cost"] = money(unit)
                found["line_total"] = money(line_total)
            if order.order_number not in found["orders"]:
                found["orders"].append(order.order_number)
        if used and order.order_number not in order_numbers:
            order_numbers.append(order.order_number)

    grand = Decimal("0.00")
    by_warehouse: dict[str, list] = {}
    for line in grouped.values():
        if line["line_total"] is not None:
            grand += Decimal(str(line["line_total"]))
        by_warehouse.setdefault(line["warehouse"], []).append(line)
    warehouses = []
    for name in sorted(by_warehouse):
        lines = sorted(by_warehouse[name], key=lambda line: (line["material"], line["internal_code"]))
        warehouses.append({"warehouse": name, "lines": lines})

    return {
        "summary": _summary(report_filters, choice, _material_name(db, choice)),
        "page_name": report_filters.page_label or None,
        "warehouses": warehouses,
        "extras": choice.extras,
        "order_numbers": order_numbers,
        "grand_total": money(grand),
    }


def _material_name(db: Session, choice: PurchaseChoice) -> str:
    if choice.material_id is None:
        return ""
    material = db.get(Material, choice.material_id)
    if material is None:
        return ""
    return material_label(material)


def _summary(report_filters, choice: PurchaseChoice, material_name: str = "") -> str:
    parts = []
    if report_filters.date_from or report_filters.date_to:
        start = report_filters.date_from.isoformat() if report_filters.date_from else "the start"
        end = report_filters.date_to.isoformat() if report_filters.date_to else "today"
        parts.append(f"Dates {start} to {end}")
    if report_filters.year:
        parts.append(f"Year {report_filters.year}")
    if report_filters.month:
        parts.append(f"Month {report_filters.month}")
    if report_filters.page_label:
        parts.append(f"Page {report_filters.page_label}")
    if choice.warehouse:
        parts.append(f"Warehouse {choice.warehouse}")
    if material_name:
        parts.append(material_name)
    if choice.internal_code:
        parts.append(f"Internal code {choice.internal_code}")
    return ". ".join(parts) if parts else "All orders"


def purchase_choices(db: Session) -> dict:
    """Pages, warehouses, and materials for the purchase form."""
    pages = db.scalars(select(PageName).order_by(PageName.sort_order)).all()
    materials = db.scalars(
        select(Material)
        .options(joinedload(Material.category))
        .where(Material.listed.is_(True))
        .order_by(Material.name, Material.shade)
    ).unique().all()
    warehouses = sorted({row.warehouse for row in materials if row.warehouse})
    return {
        "pages": [{"id": row.id, "name": row.name} for row in pages],
        "warehouses": warehouses,
        "materials": [
            {
                "id": row.id,
                "name": row.name,
                "category_name": row.category.name if row.category else "",
                "subcategory": row.subcategory or "",
                "shade": row.shade or "",
                "warehouse": row.warehouse or "",
                "internal_code": row.internal_code or "",
            }
            for row in materials
        ],
    }
