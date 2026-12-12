"""Turn the product sheet into catalog rows.

Each shade is its own material because the warehouse, internal code, cost,
and selling price can differ. The same internal code on both the indoor and
outdoor sheets is stored once and marked for both uses. Buyers never receive
the warehouse, the internal code, or the cost.
"""

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .groups import ensure_groups
from .models import Category, Material
from .product_images import attach_local_images
from .product_sheet import (
    combine_accessories,
    diagram_for,
    features_for,
    read_diagrams,
    read_features,
    read_row_accessories,
    read_shared_accessories,
    shared_for,
    split_dimensions,
)

ROWS_PATH = Path(__file__).with_name("catalog_rows.json")
SHEET_NAMES = (
    "All_Products(v2).xlsx",
    "V1_All_Products.xlsx",
    "All_Products.xlsx",
)

CATEGORIES = [
    ("wall", "Wall", "Wall finishes for indoor and outdoor spaces.", "/media/products/wpc-fluted-half-round.jpg", ["#c4a574", "#5c3a21", "#f4f1ea"]),
    ("ceiling", "Ceiling", "Ceiling panels and baffles.", "/media/products/pvc-ceiling-v-groove-ercm.jpg", ["#f4f1ea", "#d9cbb6", "#8a6e00"]),
    ("flooring", "Flooring", "Floors and the trims that finish them.", "/media/products/spc-flooring-ercm.jpg", ["#c4a574", "#8d7358", "#5c3a21"]),
    ("decking", "Decking", "Outdoor deck boards.", "/media/products/outdoor-decking.jpg", ["#8a4b2f", "#c4a574", "#3e2a22"]),
    ("divider", "Divider", "Dividers and column bars.", "/media/products/outdoor-column-bar.jpg", ["#d7b56d", "#6f4e37", "#f4f1ea"]),
]

FEATURED_NAMES = {"Shallow Groove", "UV Boards", "SPC Flooring", "Seamless", "Solid", "Flexistone"}

SHADE_COLORS = [
    ("white", "#f4f1ea"),
    ("ivory", "#f3ead3"),
    ("beige", "#e6d3b1"),
    ("charcoal", "#3a3a3a"),
    ("black", "#2b2b2b"),
    ("gray", "#9a9a9a"),
    ("grey", "#9a9a9a"),
    ("walnut", "#5c3a21"),
    ("chestnut", "#7a4b2a"),
    ("mahogany", "#6b2e1f"),
    ("teak", "#b07d45"),
    ("oak", "#c4a574"),
    ("pine", "#d7b56d"),
    ("maple", "#e2c48a"),
    ("cypress", "#c8b48a"),
    ("narra", "#8a4b2f"),
    ("wenge", "#3e2a22"),
    ("honey", "#e0b15a"),
    ("cinnamon", "#a86b3c"),
    ("cinamon", "#a86b3c"),
    ("fudge", "#6a4632"),
    ("coffee", "#6f4e37"),
    ("nordic", "#b7b1a8"),
    ("rustic", "#8d7358"),
    ("ash", "#d9cbb6"),
]


KEEP_CODES = {"WPC", "PVC", "SPC", "MDF", "UV", "PU", "MM"}


def display_words(value: str) -> str:
    """Keep product codes as written and capitalize ordinary words."""
    words = []
    for word in value.split():
        if any(character.isdigit() for character in word) or word in KEEP_CODES:
            words.append(word)
        else:
            words.append(word.capitalize())
    return " ".join(words)


def parse_money(value) -> Decimal | None:
    if value is None:
        return None
    text = str(value).replace("₱", "").replace("PHP", "").replace(",", "").strip()
    if not text:
        return None
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def shade_hex(name: str) -> str:
    text = name.casefold()
    for word, color in SHADE_COLORS:
        if word in text:
            return color
    return "#c2b280"


def choose_image(subcategory: str, name: str, shade: str, warehouse: str) -> tuple[str, bool]:
    """Pick a real finish photo when one matches. Otherwise use a sample photo."""
    text = f"{subcategory} {name} {shade}".casefold()
    warehouse_name = warehouse.casefold()
    if "flexistone" in text or name.casefold() == "flexistone":
        for code in ("fs08", "fs07", "fs05", "fs03", "fs02"):
            if code in shade.casefold():
                return f"/media/products/flexistone-{code}.jpg", False
        return "/media/products/flexistone-fs02.jpg", False
    if "uv board" in text:
        number = _uv_number(shade)
        if number <= 3:
            return "/media/products/uv-board-01.jpg", False
        if number <= 6:
            return "/media/products/uv-board-02.jpg", False
        if number <= 9:
            return "/media/products/uv-board-03.jpg", False
        if number <= 13:
            return "/media/products/uv-board-04.jpg", False
        if number <= 16:
            return "/media/products/uv-board-05.jpg", False
        if number <= 19:
            return "/media/products/uv-board-06.jpg", False
        if number <= 22:
            return "/media/products/uv-board-07.jpg", False
        return "/media/products/uv-board-08.jpg", False
    if "spc" in text:
        if warehouse_name == "ercm":
            return "/media/products/spc-flooring-ercm.jpg", False
        return "/media/products/spc-flooring-mbz.jpg", False
    if "herringbone" in text:
        return "/media/products/bamboo-flooring-herringbone.jpg", False
    if "horizontal" in text:
        return "/media/products/bamboo-flooring-horizontal.jpg", False
    if "bamboo flooring" in text or "strand" in text:
        return "/media/products/bamboo-flooring-strandwoven.jpg", False
    if "wallpaper" in text:
        return "/media/products/bamboo-fiber-board-wallpaper.jpg", False
    if "bamboo fiber" in text or "fiber board" in text:
        return "/media/products/bamboo-fiber-board.jpg", False
    if "bamboo" in text and "ceiling" not in text and "deck" not in text:
        return "/media/products/bamboo-wall-cladding.jpg", False
    if "pu " in f" {text}" or text.startswith("pu"):
        return "/media/products/pu-divider.jpg", False
    if "column" in text:
        return "/media/products/outdoor-column-bar.jpg", False
    if "deck" in text:
        return "/media/products/outdoor-decking.jpg", False
    if "flexiboard" in text:
        return "/media/products/mdf-flexiboard.jpg", False
    if "mdf" in text or "duraboard" in text:
        return "/media/products/mdf-duraboard.jpg", False
    if "3 in 1" in text or "3in1" in text:
        return "/media/products/pvc-ceiling-3in1-mb.jpg", False
    if "v groove" in text or "v-groove" in text:
        if warehouse_name == "ercm":
            return "/media/products/pvc-ceiling-v-groove-ercm.jpg", False
        return "/media/products/pvc-ceiling-v-groove-mb.jpg", False
    if "seamless" in text:
        if warehouse_name == "ercm":
            return "/media/products/pvc-ceiling-seamless-ercm.jpg", False
        return "/media/products/pvc-ceiling-seamless-mb.jpg", False
    if "shallow" in text or "wafer" in text:
        return "/media/products/wpc-wafer-fluted.jpg", False
    if "deep groove" in text:
        return "/media/products/pvc-deep-groove.jpg", False
    if "half round" in text or "half-round" in text:
        return "/media/products/wpc-fluted-half-round.jpg", False
    if "curtain" in text:
        return "/media/products/wpc-curtain-panel.jpg", False
    if "outdoor" in text and ("flut" in text or "clad" in text):
        return "/media/products/outdoor-fluted-panel.jpg", False
    if "corrugat" in text or "wide groove" in text:
        return "/media/products/wpc-fluted-corrugated.jpg", False
    return "/media/products/wpc-wafer-fluted.jpg", True


def _uv_number(shade: str) -> int:
    match = re.search(r"(\d+)", shade)
    if not match:
        return 1
    return int(match.group(1))


def _filled(current: dict, row: tuple) -> None:
    application, category, subcategory = row[0], row[1], row[2]
    if application:
        current["application"] = str(application).strip()
    if category:
        current["category"] = str(category).strip()
    if subcategory:
        current["subcategory"] = str(subcategory).strip()


def _clean_group(category: str, subcategory: str, name: str, shade: str) -> tuple[str, str, str, str, str]:
    """Fill blanks and turn the sheet note about missing colors into a real group."""
    note = ""
    if subcategory.casefold() == "kulang yung colors":
        subcategory = "WOOD PANELS"
        note = "More shades will be added when the finish list is complete."
    if not name:
        if "spc" in subcategory.casefold():
            name = "SPC FLOORING"
        elif "pu" in subcategory.casefold():
            name = "PU DIVIDER"
        else:
            name = subcategory
    if not shade:
        shade = "BAMBOO" if "baffle" in name.casefold() else "STANDARD"
    return category, subcategory, name, shade, note


def read_workbook(path: Path) -> list[dict]:
    from openpyxl import load_workbook

    book = load_workbook(path, data_only=True)
    current = {"application": "", "category": "", "subcategory": ""}
    raw = []
    for sheet_name in ("INDOOR", "OUTDOOR"):
        sheet = book[sheet_name]
        for row in sheet.iter_rows(min_row=2, max_col=33, values_only=True):
            if all(cell is None or str(cell).strip() == "" for cell in row[:10]):
                continue
            _filled(current, row)
            name = "" if row[3] is None else str(row[3]).strip()
            shade = "" if row[5] is None else str(row[5]).strip()
            code = "" if row[6] is None else str(row[6]).strip()
            if not code:
                continue
            category, subcategory, name, shade, note = _clean_group(current["category"], current["subcategory"], name, shade)
            raw.append(
                {
                    "application": "outdoor" if current["application"].casefold() == "outdoor" else "indoor",
                    "category": display_words(category),
                    "subcategory": display_words(subcategory),
                    "name": display_words(name),
                    "warehouse": "" if row[4] is None else str(row[4]).strip(),
                    "shade": display_words(shade),
                    "internal_code": code,
                    "dimensions": "" if row[7] is None else str(row[7]).strip(),
                    "cost": parse_money(row[8]),
                    "selling_price": parse_money(row[9]),
                    "accessories": read_row_accessories(row),
                    "note": note,
                }
            )

    by_code = {}
    for item in raw:
        earlier = by_code.get(item["internal_code"])
        if earlier is None:
            by_code[item["internal_code"]] = item
            continue
        if earlier["application"] != item["application"]:
            earlier["application"] = "both"
        earlier["accessories"] = combine_accessories(earlier["accessories"], item["accessories"])
    items = list(by_code.values())
    _attach_page_details(book, items)
    return items


def _attach_page_details(book, items: list[dict]) -> None:
    """Features, shared accessories, and the profile drawing come from the other sheets."""
    features = read_features(book["PRODUCT FEATURES"]) if "PRODUCT FEATURES" in book.sheetnames else {}
    diagrams = read_diagrams(book["CLOSE UP DIMENSIONS"]) if "CLOSE UP DIMENSIONS" in book.sheetnames else {"name": {}, "warehouse": {}}
    shared = read_shared_accessories(book["OTHER ACCESSORIES"]) if "OTHER ACCESSORIES" in book.sheetnames else {}
    for item in items:
        item["features"] = features_for(features, item["application"], item["category"], item["subcategory"], item["name"])
        item["profile_url"] = diagram_for(diagrams, item["subcategory"], item["name"], item["warehouse"])
        item["accessories"] = combine_accessories(
            item.get("accessories", []),
            shared_for(shared, item["application"], item["category"], item["subcategory"], item["name"]),
        )
        item["dimension_parts"] = split_dimensions(item["dimensions"])
    attach_local_images(items)


def rows_for_database(source: list[dict]) -> list[dict]:
    """Add the photo and the price text. The product page no longer uses a written summary."""
    prepared = []
    for item in source:
        if item["selling_price"] is None:
            continue
        image, _sample = choose_image(item["subcategory"], item["name"], item["shade"], item["warehouse"])
        prepared.append(
            {
                "application": item["application"],
                "category": item["category"],
                "subcategory": item["subcategory"],
                "name": item["name"],
                "warehouse": item["warehouse"],
                "shade": item["shade"],
                "internal_code": item["internal_code"],
                "dimensions": item["dimensions"],
                "dimension_parts": item.get("dimension_parts", {}),
                "cost": f"{item['cost']:.2f}" if item["cost"] is not None else None,
                "selling_price": f"{item['selling_price']:.2f}",
                "image": image,
                "summary": "",
                "description": "",
                "features": item.get("features", []),
                "accessories": item.get("accessories", []),
                "profile_url": item.get("profile_url", ""),
                "featured": item["name"] in FEATURED_NAMES,
            }
        )
    return prepared


def sheet_path() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    for name in SHEET_NAMES:
        path = root / name
        if path.exists():
            return path
    return None


def load_rows() -> list[dict]:
    path = sheet_path()
    if path is not None:
        return rows_for_database(read_workbook(path))
    if ROWS_PATH.exists():
        return json.loads(ROWS_PATH.read_text(encoding="utf-8"))
    return []


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "material"


def _unique_slug(db: Session, value: str) -> str:
    base = _slug(value)[:140]
    slug = base
    number = 2
    while db.scalar(select(Material).where(Material.slug == slug)):
        slug = f"{base}-{number}"
        number += 1
    return slug


def _category(db: Session, name: str) -> Category:
    slug = _slug(name)
    category = db.scalar(select(Category).where(Category.slug == slug))
    if category:
        return category
    category = Category(slug=slug, name=name, short_name=name, description="", swatch=[], sort_order=50)
    db.add(category)
    db.flush()
    return category


def ensure_categories(db: Session) -> None:
    for index, (slug, name, description, image, swatch) in enumerate(CATEGORIES):
        category = db.scalar(select(Category).where(Category.slug == slug))
        if category:
            continue
        db.add(
            Category(
                slug=slug,
                name=name,
                short_name=name,
                description=description,
                swatch=swatch,
                image=image,
                sort_order=index,
            )
        )
    db.commit()


def apply_catalog(db: Session) -> None:
    """Add or update every shade from the saved sheet. Run this again without duplicating rows."""
    ensure_categories(db)
    rows = load_rows()
    first_import = db.scalar(select(Material.id).where(Material.internal_code != "")) is None
    sort_order = 0
    for item in rows:
        sort_order += 1
        category = _category(db, item["category"])
        material = db.scalar(select(Material).where(Material.internal_code == item["internal_code"]))
        selling = Decimal(item["selling_price"])
        cost = None if item["cost"] is None else Decimal(item["cost"])
        price_label = f"PHP {selling:,.2f}"
        if material is None:
            material = Material(
                slug=_unique_slug(db, item["internal_code"]),
                name=item["name"],
                category_id=category.id,
                summary="",
                description="",
                features=item.get("features", []),
                accessories=item.get("accessories", []),
                profile_url=item.get("profile_url", ""),
                specs=item.get("dimension_parts") or {},
                price_label=price_label,
                selling_price=selling,
                cost=cost,
                colors=[{"name": item["shade"], "hex": shade_hex(item["shade"])}],
                tags=[item["subcategory"], item["application"]],
                featured=item["featured"],
                image=item["image"],
                sort_order=sort_order,
                application=item["application"],
                subcategory=item["subcategory"],
                shade=item["shade"],
                warehouse=item["warehouse"],
                internal_code=item["internal_code"],
                dimensions=item["dimensions"],
                listed=True,
            )
            db.add(material)
            continue
        material.name = item["name"]
        material.category_id = category.id
        material.summary = ""
        material.description = ""
        material.features = item.get("features", [])
        material.accessories = item.get("accessories", [])
        material.profile_url = item.get("profile_url", "")
        material.price_label = price_label
        material.selling_price = selling
        material.cost = cost
        material.colors = [{"name": item["shade"], "hex": shade_hex(item["shade"])}]
        material.tags = [item["subcategory"], item["application"]]
        material.featured = item["featured"]
        material.image = item["image"]
        material.specs = item.get("dimension_parts") or {}
        material.application = item["application"]
        material.subcategory = item["subcategory"]
        material.shade = item["shade"]
        material.warehouse = item["warehouse"]
        material.dimensions = item["dimensions"]
        material.listed = True
        material.sort_order = sort_order

    seen = {item["internal_code"] for item in rows}
    for material in db.scalars(select(Material)).all():
        if material.internal_code and material.internal_code not in seen:
            material.listed = False
        elif first_import and not material.internal_code:
            material.listed = False
    db.commit()
    ensure_groups(db)
