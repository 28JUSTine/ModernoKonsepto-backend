"""Turn database rows into the JSON the website already expects.

Public product objects include the selling price, which is the number in the
price label. They leave out cost and stock quantity.
"""

from decimal import Decimal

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
    }
