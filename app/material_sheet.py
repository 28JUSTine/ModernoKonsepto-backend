"""Read and write the Excel sheet used to add or update materials.

One row is one shade. The columns follow the product sheet: where it is used,
the category, the shade, the warehouse, the price, the features, and the
accessories. The product photo and the close-up drawing are uploaded on the
material form.
"""

import re
from decimal import Decimal, InvalidOperation
from io import BytesIO

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .groups import remember_subcategory, remember_subgroup
from .models import Category, Material
from .product_images import pack_features
from .product_sheet import split_dimensions

HEADERS = [
    "Application",
    "Category",
    "Sub-category",
    "Name",
    "Warehouse",
    "Shade",
    "Internal code",
    "Dimensions",
    "Cost",
    "Selling price",
    "Quantity",
    "Features",
    "Accessory 1 name",
    "Accessory 1 size",
    "Accessory 1 cost",
    "Accessory 1 selling price",
    "Accessory 2 name",
    "Accessory 2 size",
    "Accessory 2 cost",
    "Accessory 2 selling price",
    "Accessory 3 name",
    "Accessory 3 size",
    "Accessory 3 cost",
    "Accessory 3 selling price",
    "Accessory 4 name",
    "Accessory 4 size",
    "Accessory 4 cost",
    "Accessory 4 selling price",
]

HEADER_NAMES = {
    "application": "application",
    "category": "category",
    "sub category": "subcategory",
    "subcategory": "subcategory",
    "name": "name",
    "warehouse": "warehouse",
    "shade": "shade",
    "internal code": "internal_code",
    "dimensions": "dimensions",
    "cost": "cost",
    "selling price": "selling_price",
    "quantity": "stock",
    "stock": "stock",
    "features": "features",
    "price": "price",
}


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
        "indoor",
        "Wall",
        "WPC Fluted Panels",
        "Sample Panel",
        "MBZW",
        "White",
        "SAMPLE-000",
        "2900 x 160 x 24mm",
        300,
        573.85,
        "",
        "Top-Tier Craftmanship; Water & Moisture Resistant",
        "L-Corner",
        "3000 x 25 x 25 mm",
        150,
        345,
        "Buckle",
        "44 x 33mm",
        2,
        11.5,
        "",
        "",
        "",
        "",
        "",
        "",
        "",
        "",
    ])
    notes = book.create_sheet("Notes")
    notes.append(["How to fill in Materials"])
    notes.append(["One row is one shade. Replace the sample row before you upload."])
    notes.append(["Application is indoor, outdoor, or both."])
    notes.append(["Dimensions look like 2900 x 160 x 24mm."])
    notes.append(["Separate features with a semicolon. The page uses an icon when that feature already has one."])
    notes.append(["Each accessory is name, size, cost, then selling price. Add Accessory 5 the same way if a shade needs another."])
    notes.append(["Buyers can see an accessory selling price when they are logged in. They do not see the accessory cost."])
    notes.append(["Buyers do not see the warehouse, the internal code, or the cost."])
    notes.append(["Upload the product photo and the close-up drawing on the material form."])
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _canonical(label: str) -> str:
    text = re.sub(r"[\s_-]+", " ", str(label).strip().casefold())
    accessory = re.fullmatch(r"accessory (\d+) (name|size|cost|selling price)", text)
    if accessory:
        kind = "selling_price" if accessory.group(2) == "selling price" else accessory.group(2)
        return f"accessory_{accessory.group(1)}_{kind}"
    return HEADER_NAMES.get(text, "")


def _header_map(sheet) -> dict[str, int]:
    header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), None)
    if not header:
        return {}
    found = {}
    for index, cell in enumerate(header):
        if cell is None:
            continue
        name = _canonical(str(cell))
        if name:
            found[name] = index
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


def _features(value) -> list[str]:
    names = []
    for part in re.split(r"[;\n]", _text(value)):
        name = part.strip()
        if name and name not in names:
            names.append(name)
    return names


def _accessories(row: tuple, columns: dict[str, int]) -> tuple[list[dict], str]:
    found = []
    for number in range(1, 9):
        name = _text(_cell(row, columns, f"accessory_{number}_name"))
        size = _text(_cell(row, columns, f"accessory_{number}_size"))
        if not name and not size:
            continue
        if not name:
            return [], f"Accessory {number} needs a name."
        item = {"name": name, "size": size}
        cost = _decimal(_cell(row, columns, f"accessory_{number}_cost"))
        selling = _decimal(_cell(row, columns, f"accessory_{number}_selling_price"))
        if cost is not None and cost < 0:
            return [], f"Accessory {number} cost must be 0 or more."
        if selling is not None and selling < 0:
            return [], f"Accessory {number} selling price must be 0 or more."
        if cost is not None:
            item["cost"] = f"{cost:.2f}"
        if selling is not None:
            item["selling_price"] = f"{selling:.2f}"
        found.append(item)
    return found, ""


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


def _shown_price(selling: Decimal) -> str:
    return f"PHP {selling:,.2f}"


def apply_sheet(db: Session, content: bytes) -> dict:
    book = load_workbook(BytesIO(content), data_only=True)
    sheet = book["Materials"] if "Materials" in book.sheetnames else book.active
    columns = _header_map(sheet)
    if "name" not in columns or "category" not in columns:
        return {"created": 0, "updated": 0, "errors": [{"row": 1, "message": "The first row needs name and category columns."}]}

    created = 0
    updated = 0
    errors = []
    next_order = db.scalar(select(func.max(Material.sort_order))) or 0
    has_features = "features" in columns
    has_accessories = any(name.startswith("accessory_") for name in columns)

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
                errors.append({"row": row_number, "message": "Quantity must be a whole number."})
                continue
            stock = int(stock_text)
        feature_names = _features(_cell(row, columns, "features")) if has_features else None
        accessories, accessory_error = _accessories(row, columns) if has_accessories else ([], "")
        if accessory_error:
            errors.append({"row": row_number, "message": accessory_error})
            continue

        material = _existing(db, name, internal_code)
        if material is None:
            if selling is None or selling < 0:
                errors.append({"row": row_number, "message": "A new material needs a selling price of 0 or more."})
                continue
            next_order += 1
            material = Material(
                slug=_unique_slug(db, internal_code or name),
                name=name,
                category_id=category.id,
                summary="",
                description="",
                features=[],
                accessories=[],
                specs=split_dimensions(dimensions),
                price_label=_shown_price(selling),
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
            material.features = _packed(feature_names or [], material, category)
            material.accessories = accessories
            db.add(material)
            db.flush()
            saved_group = remember_subcategory(db, category, subcategory)
            if saved_group:
                remember_subgroup(db, saved_group, name)
            created += 1
            continue

        material.category_id = category.id
        if selling is not None and selling >= 0:
            material.selling_price = selling
            material.price_label = _shown_price(selling)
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
            material.specs = split_dimensions(dimensions)
        if application:
            material.application = application
        if feature_names is not None and _text(_cell(row, columns, "features")):
            material.features = _packed(feature_names, material, category)
        if accessories:
            material.accessories = accessories
        saved_group = remember_subcategory(db, category, subcategory)
        if saved_group:
            remember_subgroup(db, saved_group, name or material.name)
        updated += 1

    db.commit()
    return {"created": created, "updated": updated, "errors": errors}


def _packed(names: list[str], material: Material, category: Category) -> list[dict]:
    return pack_features(
        names,
        {
            "application": material.application or "indoor",
            "category": category.name,
            "subcategory": material.subcategory or "",
            "name": material.name,
        },
        material.features,
    )
