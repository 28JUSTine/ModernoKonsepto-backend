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


def public_category(category: Category, product_count: int) -> dict:
    return {
        "slug": category.slug,
        "name": category.name,
        "short_name": category.short_name,
        "description": category.description,
        "swatch": category.swatch or [],
        "image": category.image,
        "product_count": product_count,
    }


def material_for_viewer(material: Material, include_prices: bool) -> dict:
    data = public_material(material)
    if include_prices:
        return data
    data["price"] = None
    data["selling_price"] = None
    return data


def public_material(material: Material) -> dict:
    return {
        "slug": material.slug,
        "name": material.name,
        "category": material.category.slug,
        "summary": material.summary,
        "description": material.description,
        "features": material.features or [],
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
        **public_material(material),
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
    for row in rows:
        colors.append(
            {
                "name": _shade_label(row, rows),
                "hex": shade_hex(row.shade or row.name),
                "dimensions": row.dimensions or "",
                "selling_price": money(row.selling_price) if include_prices else None,
            }
        )
    sizes = {row.dimensions for row in rows if row.dimensions}
    specs = {"Dimensions": next(iter(sizes))} if len(sizes) == 1 else {}
    return {
        "slug": _group_slug(first),
        "name": first.name,
        "category": first.category.slug,
        "category_name": first.category.name,
        "subcategory": first.subcategory or "",
        "application": _application(rows),
        "summary": first.summary,
        "description": first.description,
        "features": first.features or [],
        "specs": specs,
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
