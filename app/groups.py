"""Main categories and the subcategories taken from the product sheet.

Wall, Ceiling, Flooring, Divider, and Decking are the main categories.
A subcategory is a group under one of those, such as Boards under Wall.
"""

import re

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Category, Material, Subcategory, Subgroup

MAIN_NAMES = ["Wall", "Ceiling", "Flooring", "Divider", "Decking"]

# Older category names. A row is removed only when nothing is filed under it.
LEGACY_NAMES = {
    "fluted panels",
    "bamboo fiber board",
    "bamboo flooring",
    "column bar",
    "outdoor decking",
    "mdf boards",
    "outdoor wall panels",
    "pu and flexistone",
    "pvc ceiling panels",
    "spc flooring",
    "uv board",
}


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "group"


def _unique_slug(db: Session, category: Category, name: str, ignore_id: int | None = None) -> str:
    base = f"{category.slug}-{_slug(name)}"[:140]
    slug = base
    number = 2
    while True:
        existing = db.scalar(select(Subcategory).where(Subcategory.slug == slug))
        if not existing or existing.id == ignore_id:
            return slug
        suffix = f"-{number}"
        slug = f"{base[:140 - len(suffix)]}{suffix}"
        number += 1


def ensure_groups(db: Session) -> None:
    """Keep the five main categories first, and store each product group under its main category."""
    for index, name in enumerate(MAIN_NAMES):
        category = next(
            (row for row in db.scalars(select(Category)).all() if row.name.casefold() == name.casefold()),
            None,
        )
        if category:
            category.sort_order = index

    extra = 0
    for category in db.scalars(select(Category).order_by(Category.id)).all():
        if category.name.casefold() in {name.casefold() for name in MAIN_NAMES}:
            continue
        category.sort_order = len(MAIN_NAMES) + extra
        extra += 1

    for category in db.scalars(select(Category)).all():
        if category.name.casefold() not in LEGACY_NAMES:
            continue
        used = db.scalar(select(func.count()).select_from(Material).where(Material.category_id == category.id)) or 0
        if used == 0:
            db.delete(category)
    db.flush()

    for category in db.scalars(select(Category)).all():
        names = db.scalars(
            select(Material.subcategory).where(Material.category_id == category.id, Material.subcategory != "")
        ).all()
        seen = []
        for name in names:
            cleaned = name.strip()
            if cleaned and cleaned.casefold() not in {item.casefold() for item in seen}:
                seen.append(cleaned)
        for index, name in enumerate(seen):
            subcategory = remember_subcategory(db, category, name, index)
            if subcategory is None:
                continue
            remember_subgroups(db, category, subcategory)
    db.commit()


def remember_subgroups(db: Session, category: Category, subcategory: Subcategory) -> None:
    """Store a further group when the material name is not the subcategory itself."""
    names = db.scalars(
        select(Material.name).where(
            Material.category_id == category.id,
            func.lower(Material.subcategory) == subcategory.name.casefold(),
            Material.name != "",
        )
    ).all()
    seen = []
    for name in names:
        cleaned = name.strip()
        if not cleaned or cleaned.casefold() == subcategory.name.casefold():
            continue
        if cleaned.casefold() not in {item.casefold() for item in seen}:
            seen.append(cleaned)
    for index, name in enumerate(seen):
        remember_subgroup(db, subcategory, name, index)


def remember_subcategory(db: Session, category: Category, name: str, sort_order: int | None = None) -> Subcategory | None:
    """Save a subcategory under this main category. The same name under another main stays separate."""
    cleaned = name.strip()
    if not cleaned:
        return None
    existing = db.scalar(
        select(Subcategory).where(
            Subcategory.category_id == category.id,
            func.lower(Subcategory.name) == cleaned.casefold(),
        )
    )
    if existing:
        return existing
    if sort_order is None:
        sort_order = (db.scalar(select(func.max(Subcategory.sort_order)).where(Subcategory.category_id == category.id)) or 0) + 1
    row = Subcategory(
        category_id=category.id,
        slug=_unique_slug(db, category, cleaned),
        name=cleaned,
        sort_order=sort_order,
    )
    db.add(row)
    db.flush()
    return row


def move_subcategory(db: Session, row: Subcategory, name: str, category: Category) -> None:
    """Rename or move a subcategory, and keep the materials that use it on the same name."""
    old_name = row.name
    old_category_id = row.category_id
    taken = db.scalar(
        select(Subcategory).where(
            Subcategory.category_id == category.id,
            func.lower(Subcategory.name) == name.casefold(),
            Subcategory.id != row.id,
        )
    )
    if taken:
        raise HTTPException(status_code=409, detail="That subcategory already exists under this category.")
    row.name = name
    row.category_id = category.id
    row.slug = _unique_slug(db, category, name, ignore_id=row.id)
    materials = db.scalars(select(Material).where(Material.category_id == old_category_id)).all()
    for material in materials:
        if (material.subcategory or "").casefold() != old_name.casefold():
            continue
        material.category_id = category.id
        material.subcategory = name


def _group_slug(db: Session, subcategory: Subcategory, name: str, ignore_id: int | None = None) -> str:
    base = f"{subcategory.id}-{_slug(name)}"[:140]
    slug = base
    number = 2
    while True:
        existing = db.scalar(select(Subgroup).where(Subgroup.slug == slug))
        if not existing or existing.id == ignore_id:
            return slug
        suffix = f"-{number}"
        slug = f"{base[:140 - len(suffix)]}{suffix}"
        number += 1


def remember_subgroup(db: Session, subcategory: Subcategory, name: str, sort_order: int | None = None) -> Subgroup | None:
    """Save a further group under this subcategory. The same name under another subcategory stays separate."""
    cleaned = name.strip()
    if not cleaned or cleaned.casefold() == subcategory.name.casefold():
        return None
    existing = db.scalar(
        select(Subgroup).where(
            Subgroup.subcategory_id == subcategory.id,
            func.lower(Subgroup.name) == cleaned.casefold(),
        )
    )
    if existing:
        return existing
    if sort_order is None:
        sort_order = (db.scalar(select(func.max(Subgroup.sort_order)).where(Subgroup.subcategory_id == subcategory.id)) or 0) + 1
    row = Subgroup(
        subcategory_id=subcategory.id,
        slug=_group_slug(db, subcategory, cleaned),
        name=cleaned,
        sort_order=sort_order,
    )
    db.add(row)
    db.flush()
    return row


def move_subgroup(db: Session, row: Subgroup, name: str, subcategory: Subcategory) -> None:
    """Rename or move a further group, and keep the materials that use that name."""
    parent = db.get(Subcategory, row.subcategory_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Subcategory not found.")
    taken = db.scalar(
        select(Subgroup).where(
            Subgroup.subcategory_id == subcategory.id,
            func.lower(Subgroup.name) == name.casefold(),
            Subgroup.id != row.id,
        )
    )
    if taken:
        raise HTTPException(status_code=409, detail="That group already exists under this subcategory.")
    if name.casefold() == subcategory.name.casefold():
        raise HTTPException(status_code=422, detail="That name matches the subcategory, so the materials stay directly under it.")
    old_name = row.name
    old_subcategory = parent.name
    old_category_id = parent.category_id
    row.name = name
    row.subcategory_id = subcategory.id
    row.slug = _group_slug(db, subcategory, name, ignore_id=row.id)
    materials = db.scalars(select(Material).where(Material.category_id == old_category_id)).all()
    for material in materials:
        if (material.subcategory or "").casefold() != old_subcategory.casefold():
            continue
        if (material.name or "").casefold() != old_name.casefold():
            continue
        material.category_id = subcategory.category_id
        material.subcategory = subcategory.name
        material.name = name
