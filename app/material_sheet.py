"""Read and write the Excel sheet used to add or update materials."""

import re
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Category, Material

HEADERS = [
    "name",
    "category",
    "subcategory",
    "shade",
    "warehouse",
    "internal_code",
    "dimensions",
    "application",
    "selling_price",
    "price",
    "cost",
    "stock",
    "summary",
]


def _unique_slug(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "material"
    slug = base
    number = 2
    while db.scalar(select(Material).where(Material.slug == slug)):
        slug = f"{base}-{number}"
        number += 1
    return slug


def template_bytes() -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Materials"
    sheet.append(HEADERS)
    sheet.append([
        "Shallow Groove",
        "Wall",
        "WPC Fluted Panels",
        "Ash Tree",
        "MBZW",
        "ZW107AT (ASHTREE) M",
        "2800 x 159 x 9mm",
        "indoor",
        424.35,
        "PHP 424.35",
        260,
        "",
        "Indoor fluted panel",
    ])
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _header_map(sheet) -> dict[str, int]:
    header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), None)
    if not header:
        return {}
    found = {}
    for index, cell in enumerate(header):
        if cell is None:
            continue
        found[str(cell).strip().casefold()] = index
    return found


def _cell(row: tuple, columns: dict[str, int], name: str):
    index = columns.get(name)
    if index is None or index >= len(row):
        return None
    return row[index]


def _text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _decimal(value) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return Decimal(str(value).replace(",", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _category(db: Session, label: str) -> Category | None:
    needle = label.casefold()
    rows = db.scalars(select(Category)).all()
    for row in rows:
        if row.name.casefold() == needle or row.slug.casefold() == needle:
            return row
    return None


def _existing(db: Session, name: str, internal_code: str) -> Material | None:
    rows = db.scalars(select(Material)).all()
    if internal_code:
        match = next((row for row in rows if row.internal_code.casefold() == internal_code.casefold()), None)
        if match:
            return match
    needle = name.casefold()
    return next((row for row in rows if row.name.casefold() == needle and not row.shade), None)


def apply_sheet(db: Session, content: bytes) -> dict:
    book = load_workbook(BytesIO(content), data_only=True)
    sheet = book.active
    columns = _header_map(sheet)
    if "name" not in columns or "category" not in columns:
        return {"created": 0, "updated": 0, "errors": [{"row": 1, "message": "The first row needs name and category columns."}]}

    created = 0
    updated = 0
    errors = []
    next_order = db.scalar(select(func.max(Material.sort_order))) or 0

    for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        name = _text(_cell(row, columns, "name"))
        category_label = _text(_cell(row, columns, "category"))
        if len(name) < 2:
            errors.append({"row": row_number, "message": "Enter a material name."})
            continue
        category = _category(db, category_label)
        if not category:
            errors.append({"row": row_number, "message": f"No category named {category_label or 'blank'}."})
            continue

        selling = _decimal(_cell(row, columns, "selling_price"))
        cost = _decimal(_cell(row, columns, "cost"))
        price = _text(_cell(row, columns, "price"))
        summary = _text(_cell(row, columns, "summary"))
        subcategory = _text(_cell(row, columns, "subcategory"))
        shade = _text(_cell(row, columns, "shade"))
        warehouse = _text(_cell(row, columns, "warehouse"))
        internal_code = _text(_cell(row, columns, "internal_code"))
        dimensions = _text(_cell(row, columns, "dimensions"))
        application = _text(_cell(row, columns, "application")).casefold()
        if application not in {"indoor", "outdoor", "both"}:
            application = ""
        stock_text = _text(_cell(row, columns, "stock"))
        stock = None
        if stock_text:
            if not stock_text.isdigit():
                errors.append({"row": row_number, "message": "Stock must be a whole number."})
                continue
            stock = int(stock_text)

        material = _existing(db, name, internal_code)
        if material is None:
            if selling is None or selling < 0:
                errors.append({"row": row_number, "message": "A new material needs a selling price of 0 or more."})
                continue
            next_order += 1
            material = Material(
                slug=_unique_slug(db, name),
                name=name,
                category_id=category.id,
                summary=summary,
                description="",
                features=[],
                specs={},
                price_label=price or f"PHP {selling}",
                selling_price=selling,
                cost=cost,
                stock_quantity=stock,
                colors=[],
                tags=[],
                featured=False,
                image=None,
                sort_order=next_order,
                subcategory=subcategory,
                shade=shade,
                warehouse=warehouse,
                internal_code=internal_code,
                dimensions=dimensions,
                application=application or "indoor",
                listed=True,
            )
            db.add(material)
            db.flush()
            created += 1
            continue

        material.category_id = category.id
        if selling is not None and selling >= 0:
            material.selling_price = selling
        if price:
            material.price_label = price
        if summary:
            material.summary = summary
        if cost is not None and cost >= 0:
            material.cost = cost
        if stock is not None:
            material.stock_quantity = stock
        if subcategory:
            material.subcategory = subcategory
        if shade:
            material.shade = shade
        if warehouse:
            material.warehouse = warehouse
        if internal_code:
            material.internal_code = internal_code
        if dimensions:
            material.dimensions = dimensions
        if application:
            material.application = application
        updated += 1

    db.commit()
    return {"created": created, "updated": updated, "errors": errors}
