"""Admin edits for categories, page names, and delivery modes."""

import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import MAX_UPLOAD_BYTES, MEDIA_DIR
from ..database import get_db
from ..groups import move_subgroup, move_subcategory, remember_subcategory, remember_subgroup
from ..models import Category, DeliveryMode, Material, PageName, SalesOrder, Subcategory, Subgroup
from ..paging import PAGE_SIZE, clean_page, page_result
from ..security import require_role

LOGO_EXTENSIONS = {".jpg", ".jpeg", ".png"}

router = APIRouter(prefix="/api/admin", tags=["admin-setup"], dependencies=[Depends(require_role)])


class CategoryWrite(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    short_name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=2000)


class SubcategoryWrite(BaseModel):
    category_id: int
    name: str = Field(min_length=2, max_length=120)


class SubgroupWrite(BaseModel):
    subcategory_id: int
    name: str = Field(min_length=2, max_length=120)


class NameWrite(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class PageWrite(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    city: str = Field(default="", max_length=120)
    latitude: float | None = None
    longitude: float | None = None
    messenger_url: str = Field(default="", max_length=300)
    logo_url: str = Field(default="", max_length=300)


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "item"


def unique_slug(db: Session, model, name: str, ignore_id: int | None = None) -> str:
    base = slugify(name)
    slug = base
    number = 2
    while True:
        existing = db.scalar(select(model).where(model.slug == slug))
        if not existing or existing.id == ignore_id:
            return slug
        slug = f"{base}-{number}"
        number += 1


def name_taken(db: Session, model, name: str, ignore_id: int | None = None) -> bool:
    rows = db.scalars(select(model)).all()
    needle = name.casefold()
    return any(row.name.casefold() == needle and row.id != ignore_id for row in rows)


def page_payload(row: PageName) -> dict:
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "city": row.city or "",
        "latitude": float(row.latitude) if row.latitude is not None else None,
        "longitude": float(row.longitude) if row.longitude is not None else None,
        "messenger_url": row.messenger_url or "",
        "logo_url": row.logo_url or "",
    }


def apply_page(row: PageName, form: PageWrite) -> None:
    row.city = form.city.strip()
    row.latitude = form.latitude
    row.longitude = form.longitude
    row.messenger_url = form.messenger_url.strip()
    row.logo_url = form.logo_url.strip()


def next_sort(db: Session, model) -> int:
    return (db.scalar(select(func.max(model.sort_order))) or 0) + 1


def keep_one(db: Session, model, label: str) -> None:
    count = db.scalar(select(func.count()).select_from(model)) or 0
    if count <= 1:
        raise HTTPException(status_code=409, detail=f"Keep at least one {label}.")


def orders_using(db: Session, column, value: int) -> int:
    return db.scalar(select(func.count()).select_from(SalesOrder).where(column == value)) or 0


def _named_materials(category_id: int, subcategory_name: str):
    return (
        Material.category_id == category_id,
        func.lower(Material.subcategory) == subcategory_name.casefold(),
    )


def subgroup_payload(db: Session, row: Subgroup, category_id: int, subcategory_name: str) -> dict:
    product_count = db.scalar(
        select(func.count()).select_from(Material).where(
            *_named_materials(category_id, subcategory_name),
            func.lower(Material.name) == row.name.casefold(),
        )
    ) or 0
    return {
        "id": row.id,
        "subcategory_id": row.subcategory_id,
        "slug": row.slug,
        "name": row.name,
        "product_count": product_count,
    }


def subcategory_payload(db: Session, row: Subcategory) -> dict:
    product_count = db.scalar(
        select(func.count()).select_from(Material).where(*_named_materials(row.category_id, row.name))
    ) or 0
    direct_count = db.scalar(
        select(func.count()).select_from(Material).where(
            *_named_materials(row.category_id, row.name),
            func.lower(Material.name) == row.name.casefold(),
        )
    ) or 0
    children = db.scalars(
        select(Subgroup).where(Subgroup.subcategory_id == row.id).order_by(Subgroup.sort_order, Subgroup.name)
    ).all()
    return {
        "id": row.id,
        "category_id": row.category_id,
        "slug": row.slug,
        "name": row.name,
        "product_count": product_count,
        "direct_count": direct_count,
        "subgroups": [subgroup_payload(db, child, row.category_id, row.name) for child in children],
    }


def category_payload(db: Session, row: Category) -> dict:
    product_count = db.scalar(select(func.count()).select_from(Material).where(Material.category_id == row.id)) or 0
    children = db.scalars(
        select(Subcategory).where(Subcategory.category_id == row.id).order_by(Subcategory.sort_order, Subcategory.name)
    ).all()
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "short_name": row.short_name,
        "description": row.description,
        "product_count": product_count,
        "subcategories": [subcategory_payload(db, child) for child in children],
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db), page: int = Query(default=1, ge=1)):
    page = clean_page(page)
    total = db.scalar(select(func.count()).select_from(Category)) or 0
    rows = db.scalars(
        select(Category).order_by(Category.sort_order, Category.name).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    ).all()
    return page_result([category_payload(db, row) for row in rows], total, page)


@router.post("/categories", status_code=201)
def create_category(form: CategoryWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    if name_taken(db, Category, name):
        raise HTTPException(status_code=409, detail="That category already exists.")
    row = Category(
        slug=unique_slug(db, Category, name),
        name=name,
        short_name=form.short_name.strip(),
        description=form.description.strip(),
        swatch=[],
        image=None,
        sort_order=next_sort(db, Category),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return category_payload(db, row)


@router.put("/categories/{category_id}")
def update_category(category_id: int, form: CategoryWrite, db: Session = Depends(get_db)):
    row = db.get(Category, category_id)
    if not row:
        raise HTTPException(status_code=404, detail="Category not found.")
    name = form.name.strip()
    if name_taken(db, Category, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That category already exists.")
    # The public product URL uses the slug, so a rename leaves the address unchanged.
    row.name = name
    row.short_name = form.short_name.strip()
    row.description = form.description.strip()
    db.commit()
    return category_payload(db, row)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int, db: Session = Depends(get_db)):
    row = db.get(Category, category_id)
    if not row:
        raise HTTPException(status_code=404, detail="Category not found.")
    keep_one(db, Category, "category")
    used = db.scalar(select(func.count()).select_from(Material).where(Material.category_id == row.id)) or 0
    if used:
        raise HTTPException(status_code=409, detail="Move the materials out of this category before deleting it.")
    children = db.scalar(select(func.count()).select_from(Subcategory).where(Subcategory.category_id == row.id)) or 0
    if children:
        raise HTTPException(status_code=409, detail="Delete the subcategories under this category first.")
    db.delete(row)
    db.commit()


@router.post("/categories/{category_id}/subcategories", status_code=201)
def create_subcategory(category_id: int, form: SubcategoryWrite, db: Session = Depends(get_db)):
    category = db.get(Category, category_id)
    if not category or category.id != form.category_id:
        raise HTTPException(status_code=404, detail="Category not found.")
    taken = db.scalar(
        select(Subcategory).where(
            Subcategory.category_id == category.id,
            func.lower(Subcategory.name) == form.name.strip().casefold(),
        )
    )
    if taken:
        raise HTTPException(status_code=409, detail="That subcategory already exists under this category.")
    row = remember_subcategory(db, category, form.name)
    if row is None:
        raise HTTPException(status_code=422, detail="Enter a subcategory name.")
    db.commit()
    db.refresh(row)
    return subcategory_payload(db, row)


@router.put("/subcategories/{subcategory_id}")
def update_subcategory(subcategory_id: int, form: SubcategoryWrite, db: Session = Depends(get_db)):
    row = db.get(Subcategory, subcategory_id)
    category = db.get(Category, form.category_id)
    if not row or not category:
        raise HTTPException(status_code=404, detail="Subcategory not found.")
    move_subcategory(db, row, form.name.strip(), category)
    db.commit()
    return subcategory_payload(db, row)


@router.delete("/subcategories/{subcategory_id}", status_code=204)
def delete_subcategory(subcategory_id: int, db: Session = Depends(get_db)):
    row = db.get(Subcategory, subcategory_id)
    if not row:
        raise HTTPException(status_code=404, detail="Subcategory not found.")
    used = db.scalar(
        select(func.count()).select_from(Material).where(
            Material.category_id == row.category_id,
            func.lower(Material.subcategory) == row.name.casefold(),
        )
    ) or 0
    if used:
        raise HTTPException(status_code=409, detail="Move the materials out of this subcategory before deleting it.")
    children = db.scalar(select(func.count()).select_from(Subgroup).where(Subgroup.subcategory_id == row.id)) or 0
    if children:
        raise HTTPException(status_code=409, detail="Delete the groups under this subcategory first.")
    db.delete(row)
    db.commit()


@router.post("/subcategories/{subcategory_id}/subgroups", status_code=201)
def create_subgroup(subcategory_id: int, form: SubgroupWrite, db: Session = Depends(get_db)):
    subcategory = db.get(Subcategory, subcategory_id)
    if not subcategory or subcategory.id != form.subcategory_id:
        raise HTTPException(status_code=404, detail="Subcategory not found.")
    taken = db.scalar(
        select(Subgroup).where(
            Subgroup.subcategory_id == subcategory.id,
            func.lower(Subgroup.name) == form.name.strip().casefold(),
        )
    )
    if taken:
        raise HTTPException(status_code=409, detail="That group already exists under this subcategory.")
    row = remember_subgroup(db, subcategory, form.name)
    if row is None:
        raise HTTPException(status_code=422, detail="Enter a name that is different from the subcategory.")
    db.commit()
    db.refresh(row)
    return subgroup_payload(db, row, subcategory.category_id, subcategory.name)


@router.put("/subgroups/{subgroup_id}")
def update_subgroup(subgroup_id: int, form: SubgroupWrite, db: Session = Depends(get_db)):
    row = db.get(Subgroup, subgroup_id)
    subcategory = db.get(Subcategory, form.subcategory_id)
    if not row or not subcategory:
        raise HTTPException(status_code=404, detail="Group not found.")
    move_subgroup(db, row, form.name.strip(), subcategory)
    db.commit()
    return subgroup_payload(db, row, subcategory.category_id, subcategory.name)


@router.delete("/subgroups/{subgroup_id}", status_code=204)
def delete_subgroup(subgroup_id: int, db: Session = Depends(get_db)):
    row = db.get(Subgroup, subgroup_id)
    if not row:
        raise HTTPException(status_code=404, detail="Group not found.")
    parent = db.get(Subcategory, row.subcategory_id)
    used = 0
    if parent:
        used = db.scalar(
            select(func.count()).select_from(Material).where(
                *_named_materials(parent.category_id, parent.name),
                func.lower(Material.name) == row.name.casefold(),
            )
        ) or 0
    if used:
        raise HTTPException(status_code=409, detail="Move the materials out of this group before deleting it.")
    db.delete(row)
    db.commit()


@router.post("/page-names/logos")
async def upload_page_logo(file: UploadFile = File(...)):
    original = Path(file.filename or "logo").name
    extension = Path(original).suffix.lower()
    if extension not in LOGO_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Upload a JPG or PNG logo.")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Keep the logo under 10 MB.")
    destination = MEDIA_DIR / "pages" / f"{uuid.uuid4().hex}{extension}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    return {"url": f"/media/pages/{destination.name}"}


@router.post("/page-names", status_code=201)
def create_page_name(form: PageWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    if name_taken(db, PageName, name):
        raise HTTPException(status_code=409, detail="That page already exists.")
    row = PageName(slug=unique_slug(db, PageName, name), name=name, sort_order=next_sort(db, PageName))
    apply_page(row, form)
    db.add(row)
    db.commit()
    db.refresh(row)
    return page_payload(row)


@router.put("/page-names/{page_id}")
def update_page_name(page_id: int, form: PageWrite, db: Session = Depends(get_db)):
    row = db.get(PageName, page_id)
    if not row:
        raise HTTPException(status_code=404, detail="Page not found.")
    name = form.name.strip()
    if name_taken(db, PageName, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That page already exists.")
    row.name = name
    row.slug = unique_slug(db, PageName, name, ignore_id=row.id)
    apply_page(row, form)
    db.commit()
    return page_payload(row)


@router.delete("/page-names/{page_id}", status_code=204)
def delete_page_name(page_id: int, db: Session = Depends(get_db)):
    row = db.get(PageName, page_id)
    if not row:
        raise HTTPException(status_code=404, detail="Page not found.")
    keep_one(db, PageName, "page")
    if orders_using(db, SalesOrder.page_name_id, row.id):
        raise HTTPException(status_code=409, detail="This page is on a sales order, so it can't be deleted.")
    db.delete(row)
    db.commit()


@router.post("/delivery-modes", status_code=201)
def create_delivery_mode(form: NameWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    if name_taken(db, DeliveryMode, name):
        raise HTTPException(status_code=409, detail="That delivery mode already exists.")
    row = DeliveryMode(name=name, sort_order=next_sort(db, DeliveryMode))
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name}


@router.put("/delivery-modes/{mode_id}")
def update_delivery_mode(mode_id: int, form: NameWrite, db: Session = Depends(get_db)):
    row = db.get(DeliveryMode, mode_id)
    if not row:
        raise HTTPException(status_code=404, detail="Delivery mode not found.")
    name = form.name.strip()
    if name_taken(db, DeliveryMode, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That delivery mode already exists.")
    row.name = name
    db.commit()
    return {"id": row.id, "name": row.name}


@router.delete("/delivery-modes/{mode_id}", status_code=204)
def delete_delivery_mode(mode_id: int, db: Session = Depends(get_db)):
    row = db.get(DeliveryMode, mode_id)
    if not row:
        raise HTTPException(status_code=404, detail="Delivery mode not found.")
    keep_one(db, DeliveryMode, "delivery mode")
    if orders_using(db, SalesOrder.delivery_mode_id, row.id):
        raise HTTPException(status_code=409, detail="This delivery mode is on a sales order, so it can't be deleted.")
    db.delete(row)
    db.commit()
