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
from ..models import Category, DeliveryMode, Material, PageName, SalesOrder
from ..paging import PAGE_SIZE, clean_page, page_result
from ..security import require_role

LOGO_EXTENSIONS = {".jpg", ".jpeg", ".png"}

router = APIRouter(prefix="/api/admin", tags=["admin-setup"], dependencies=[Depends(require_role)])


class CategoryWrite(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    short_name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=2000)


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


def category_payload(db: Session, row: Category) -> dict:
    product_count = db.scalar(select(func.count()).select_from(Material).where(Material.category_id == row.id)) or 0
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "short_name": row.short_name,
        "description": row.description,
        "product_count": product_count,
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db), page: int = Query(default=1, ge=1)):
    page = clean_page(page)
    total = db.scalar(select(func.count()).select_from(Category)) or 0
    rows = db.scalars(
        select(Category).order_by(Category.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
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
