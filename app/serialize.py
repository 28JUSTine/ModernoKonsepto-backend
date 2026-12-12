"""Turn database rows into the JSON the website already expects.

Public product objects include the selling price, which is the number in the
price label. They leave out cost, stock, warehouse, and internal code.
Shades that share a name, category, and subcategory are one product.
"""

import re
from decimal import Decimal

from .catalog_import import shade_hex
from .models import Category, Material


def money(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(Decimal(value).quantize(Decimal("0.01")))


def public_category(category: Category, product_count: int, subcategories: list | None = None) -> dict:
    return {
        "slug": category.slug,
        "name": category.name,
        "short_name": category.short_name,
        "description": category.description,
        "swatch": category.swatch or [],
        "image": category.image,
        "product_count": product_count,
        "subcategories": subcategories or [],
    }


def shown_accessories(rows, include_prices: bool, include_cost: bool = False) -> list[dict]:
    """Buyers can see an accessory price when prices are on. Cost stays on the staff form."""
    shown = []
    for row in rows or []:
        if isinstance(row, str):
            name, size = row, ""
            selling = ""
            cost = ""
        elif isinstance(row, dict):
            name = row.get("name") or ""
            size = row.get("size") or ""
            selling = row.get("selling_price") or ""
            cost = row.get("cost") or ""
        else:
            continue
        if not str(name).strip():
            continue
        item = {"name": name, "size": size}
        if include_prices and selling not in ("", None):
            item["selling_price"] = selling
        if include_cost and cost not in ("", None):
            item["cost"] = cost
        shown.append(item)
    return shown


def material_for_viewer(material: Material, include_prices: bool) -> dict:
    data = public_material(material, include_prices)
    if include_prices:
        return data
    data["price"] = None
    data["selling_price"] = None
    return data


def public_material(material: Material, include_prices: bool = True) -> dict:
    return {
        "slug": material.slug,
        "name": material.name,
        "category": material.category.slug,
        "summary": "",
        "description": "",
        "features": material.features or [],
        "accessories": shown_accessories(material.accessories, include_prices),
        "profile_url": material.profile_url or "",
        "specs": material.specs or {},
        "price": material.price_label,
        "selling_price": money(material.selling_price),
        "colors": material.colors or [],
        "tags": material.tags or [],
        "featured": material.featured,
        "image": material.image,
    }


def admin_material(material: Material) -> dict:
    return {
        **public_material(material, True),
        "accessories": shown_accessories(material.accessories, True, True),
        "id": material.id,
        "selling_price": money(material.selling_price),
        "cost": money(material.cost),
        "stock_quantity": material.stock_quantity,
        "application": material.application or "indoor",
        "subcategory": material.subcategory or "",
        "shade": material.shade or "",
        "warehouse": material.warehouse or "",
        "internal_code": material.internal_code or "",
        "dimensions": material.dimensions or "",
    }


def _group_slug(material: Material) -> str:
    text = f"{material.category.slug}-{material.subcategory}-{material.name}"
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "product"


def _shade_label(material: Material, rows: list[Material]) -> str:
    shade = material.shade or material.name
    same_name = [row for row in rows if (row.shade or row.name) == shade]
    if len(same_name) > 1 and material.dimensions:
        return f"{shade} ({material.dimensions})"
    return shade


def _application(rows: list[Material]) -> str:
    values = {row.application or "indoor" for row in rows}
    if values == {"indoor"}:
        return "indoor"
    if values == {"outdoor"}:
        return "outdoor"
    return "both"


def _feature_parts(feature) -> tuple[str, str]:
    if isinstance(feature, dict):
        return feature.get("name", ""), feature.get("icon", "")
    return str(feature or ""), ""


def public_group(rows: list[Material], include_prices: bool) -> dict:
    """One product page for every shade of the same material."""
    first = rows[0]
    prices = [Decimal(row.selling_price) for row in rows]
    low = min(prices)
    high = max(prices)
    if include_prices:
        price_label = f"PHP {low:,.2f}" if low == high else f"From PHP {low:,.2f}"
        selling = money(low)
    else:
        price_label = None
        selling = None
    colors = []
    features = []
    for row in rows:
        parts = row.specs or {}
        colors.append(
            {
                "name": _shade_label(row, rows),
                "hex": shade_hex(row.shade or row.name),
                "dimensions": row.dimensions or "",
                "height": parts.get("Height", ""),
                "width": parts.get("Width", ""),
                "thickness": parts.get("Thickness", ""),
                "selling_price": money(row.selling_price) if include_prices else None,
                "accessories": shown_accessories(row.accessories, include_prices),
                "profile_url": row.profile_url or "",
            }
        )
        for feature in row.features or []:
            name, icon = _feature_parts(feature)
            if name and not any(item["name"] == name for item in features):
                features.append({"name": name, "icon": icon})
    return {
        "slug": _group_slug(first),
        "name": first.name,
        "category": first.category.slug,
        "category_name": first.category.name,
        "subcategory": first.subcategory or "",
        "application": _application(rows),
        "summary": "",
        "description": "",
        "features": features,
        "specs": {},
        "price": price_label,
        "selling_price": selling,
        "colors": colors,
        "tags": first.tags or [],
        "featured": any(row.featured for row in rows),
        "image": first.image,
    }


def public_catalog(materials: list[Material], include_prices: bool) -> list[dict]:
    groups: dict[tuple, list[Material]] = {}
    order: list[tuple] = []
    for material in materials:
        if material.listed is False:
            continue
        key = (material.category.slug, material.subcategory or "", material.name)
        if key not in groups:
            order.append(key)
            groups[key] = []
        groups[key].append(material)
    return [public_group(groups[key], include_prices) for key in order]
