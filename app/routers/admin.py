"""Admin-only routes. Every handler depends on require_admin, so a buyer token is rejected."""

import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..access import grants_for
from ..config import MAX_UPLOAD_BYTES, MEDIA_DIR
from ..database import get_db
from ..models import (
    AssistanceFee,
    Category,
    DeliveryFee,
    DeliveryMode,
    DiscountType,
    Material,
    PageName,
    PaymentMode,
    SalesOrder,
    SalesOrderItem,
    User,
)
from ..groups import remember_subcategory, remember_subgroup
from ..overview import build_overview, build_role_overview
from ..paging import PAGE_SIZE, clean_page, page_result
from ..security import require_role
from ..product_images import pack_features
from ..product_sheet import split_dimensions
from ..serialize import admin_material, money

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_role)])


class AccessoryWrite(BaseModel):
    name: str = Field(default="", max_length=80)
    size: str = Field(default="", max_length=80)
    selling_price: Decimal | None = Field(default=None, ge=0)
    cost: Decimal | None = Field(default=None, ge=0)


class MaterialWrite(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    category_slug: str = Field(min_length=1, max_length=80)
    summary: str = Field(default="", max_length=400)
    description: str = Field(default="", max_length=4000)
    price: str = Field(default="", max_length=160)
    selling_price: Decimal = Field(ge=0)
    cost: Decimal | None = Field(default=None, ge=0)
    stock_quantity: int | None = Field(default=None, ge=0)
    featured: bool = False
    image: str | None = Field(default=None, max_length=300)
    profile_url: str | None = Field(default=None, max_length=300)
    application: str = "indoor"
    subcategory: str = Field(default="", max_length=120)
    shade: str = Field(default="", max_length=120)
    warehouse: str = Field(default="", max_length=40)
    internal_code: str = Field(default="", max_length=160)
    dimensions: str = Field(default="", max_length=160)
    features: list[str] = Field(default_factory=list, max_length=24)
    accessories: list[AccessoryWrite] = Field(default_factory=list, max_length=8)

    @field_validator("application")
    @classmethod
    def application_is_known(cls, value: str) -> str:
        if value not in {"indoor", "outdoor", "both"}:
            raise ValueError("Choose indoor, outdoor, or both.")
        return value

    @field_validator("features")
    @classmethod
    def feature_names(cls, values: list[str]) -> list[str]:
        names = []
        for value in values:
            name = value.strip()
            if not name or name in names:
                continue
            if len(name) > 120:
                raise ValueError("Keep each feature under 120 characters.")
            names.append(name)
        return names

    @field_validator("accessories")
    @classmethod
    def accessory_names(cls, rows: list[AccessoryWrite]) -> list[AccessoryWrite]:
        for row in rows:
            if row.size.strip() and not row.name.strip():
                raise ValueError("Enter a name for each accessory.")
        return rows


class DeliveryFeeWrite(BaseModel):
    municipality: str = Field(min_length=2, max_length=120)
    fee: Decimal = Field(ge=0)


class AssistanceFeeWrite(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    fee: Decimal = Field(ge=0)


class DiscountTypeWrite(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str = "percent"
    percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    amount: Decimal = Field(default=Decimal("0"), ge=0)

    @field_validator("kind")
    @classmethod
    def kind_is_known(cls, value: str) -> str:
        if value not in {"percent", "amount"}:
            raise ValueError("Choose a percent or a fixed amount.")
        return value


class PaymentModeWrite(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    details: str = Field(min_length=1, max_length=1000)
    active: bool = True


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "material"


def _unique_slug(db: Session, name: str, ignore_id: int | None = None) -> str:
    """Turn a name into a URL slug. If that slug is taken, append -2, -3, and so on."""
    base = _slugify(name)
    slug = base
    number = 2
    while True:
        existing = db.scalar(select(Material).where(Material.slug == slug))
        if not existing or existing.id == ignore_id:
            return slug
        slug = f"{base}-{number}"
        number += 1


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _category(db: Session, slug: str) -> Category:
    category = db.scalar(select(Category).where(Category.slug == slug))
    if not category:
        raise HTTPException(status_code=422, detail="Choose one of the existing categories.")
    return category


def _stored_media(value: str | None, previous: str | None, blank: str | None) -> str | None:
    """Keep an uploaded picture. A typed path from outside the media folder is refused."""
    text = (value or "").strip()
    if not text:
        return blank
    if text == (previous or ""):
        return previous if previous else blank
    if text.startswith("/media/") and ".." not in text:
        return text
    raise HTTPException(status_code=422, detail="Upload an image file.")


def _accessory_row(row: AccessoryWrite) -> dict:
    item = {"name": row.name.strip(), "size": row.size.strip()}
    if row.selling_price is not None:
        item["selling_price"] = f"{row.selling_price:.2f}"
    if row.cost is not None:
        item["cost"] = f"{row.cost:.2f}"
    return item


def _apply_page_details(material: Material, form: MaterialWrite, category: Category) -> None:
    material.features = pack_features(
        form.features,
        {
            "application": form.application,
            "category": category.name,
            "subcategory": form.subcategory.strip(),
            "name": form.name.strip(),
        },
        material.features,
    )
    material.accessories = [_accessory_row(row) for row in form.accessories if row.name.strip()]
    material.dimensions = form.dimensions.strip()
    material.specs = split_dimensions(material.dimensions)
    material.profile_url = _stored_media(form.profile_url, material.profile_url, "") or ""
    material.image = _stored_media(form.image, material.image, None)
    material.price_label = f"PHP {form.selling_price:,.2f}"


def _materials(db: Session):
    query = (
        select(Material)
        .options(joinedload(Material.category))
        .where(Material.listed.is_(True))
        .order_by(Material.sort_order, Material.id)
    )
    return db.scalars(query).unique().all()


def _material_search(needle: str):
    text = f"%{needle}%"
    return (
        Material.name.ilike(text)
        | Material.shade.ilike(text)
        | Material.warehouse.ilike(text)
        | Material.internal_code.ilike(text)
        | Material.subcategory.ilike(text)
    )


@router.get("/materials")
def list_materials(
    db: Session = Depends(get_db),
    page: int | None = Query(default=None, ge=1),
    q: str | None = Query(default=None, max_length=100),
):
    # The sales order form still asks for the whole choice list. The materials page asks for one page.
    if page is None:
        return [admin_material(row) for row in _materials(db)]
    page = clean_page(page)
    needle = (q or "").strip()
    count_query = select(func.count()).select_from(Material).where(Material.listed.is_(True))
    row_query = select(Material).options(joinedload(Material.category)).where(Material.listed.is_(True))
    if needle:
        count_query = count_query.where(_material_search(needle))
        row_query = row_query.where(_material_search(needle))
    total = db.scalar(count_query) or 0
    rows = db.scalars(
        row_query.order_by(Material.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    ).unique().all()
    return page_result([admin_material(row) for row in rows], total, page)


@router.get("/materials/template.xlsx")
def material_template():
    from fastapi.responses import Response

    from ..material_sheet import template_bytes

    return Response(
        content=template_bytes(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="materials-template.xlsx"'},
    )


@router.post("/materials/upload")
async def upload_materials(file: UploadFile = File(...), db: Session = Depends(get_db)):
    from ..material_sheet import apply_sheet

    name = (file.filename or "").lower()
    if not name.endswith(".xlsx"):
        raise HTTPException(status_code=422, detail="Upload an Excel file ending in .xlsx.")
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Keep the Excel file under 5 MB.")
    try:
        return apply_sheet(db, content)
    except Exception:
        raise HTTPException(status_code=422, detail="That Excel file could not be read.")


@router.get("/materials/{material_id}")
def get_material(material_id: int, db: Session = Depends(get_db)):
    material = db.scalar(select(Material).options(joinedload(Material.category)).where(Material.id == material_id))
    if not material:
        raise HTTPException(status_code=404, detail="Material not found.")
    return admin_material(material)


@router.post("/materials/images")
async def upload_material_image(file: UploadFile = File(...), kind: str = Form("photo")):
    """Store a product photo or a close-up drawing and return the path the form saves."""
    if kind not in {"photo", "profile"}:
        raise HTTPException(status_code=422, detail="Choose a product photo or a close-up drawing.")
    original = Path(file.filename or "image").name
    extension = Path(original).suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Upload a JPG, PNG, or WebP image.")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Keep the image under 10 MB.")
    folder = "products" if kind == "photo" else "profiles"
    destination = MEDIA_DIR / folder / f"{uuid.uuid4().hex}{extension}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    return {"url": f"/media/{folder}/{destination.name}"}


@router.post("/materials", status_code=201)
def create_material(form: MaterialWrite, db: Session = Depends(get_db)):
    next_order = db.scalar(select(func.max(Material.sort_order))) or 0
    category = _category(db, form.category_slug)
    material = Material(
        slug=_unique_slug(db, form.internal_code.strip() or form.name),
        name=form.name.strip(),
        category_id=category.id,
        summary="",
        description="",
        features=[],
        accessories=[],
        specs={},
        price_label=f"PHP {form.selling_price:,.2f}",
        selling_price=form.selling_price,
        cost=form.cost,
        stock_quantity=form.stock_quantity,
        colors=[],
        tags=[],
        featured=form.featured,
        image=None,
        profile_url="",
        sort_order=next_order + 1,
        application=form.application,
        subcategory=form.subcategory.strip(),
        shade=form.shade.strip(),
        warehouse=form.warehouse.strip(),
        internal_code=form.internal_code.strip(),
        dimensions=form.dimensions.strip(),
        listed=True,
    )
    _apply_page_details(material, form, category)
    subcategory = remember_subcategory(db, category, form.subcategory)
    if subcategory:
        remember_subgroup(db, subcategory, form.name)
    db.add(material)
    db.commit()
    saved = db.scalar(select(Material).options(joinedload(Material.category)).where(Material.id == material.id))
    return admin_material(saved)


@router.put("/materials/{material_id}")
def update_material(material_id: int, form: MaterialWrite, db: Session = Depends(get_db)):
    material = db.scalar(select(Material).options(joinedload(Material.category)).where(Material.id == material_id))
    if not material:
        raise HTTPException(status_code=404, detail="Material not found.")
    category = _category(db, form.category_slug)
    material.name = form.name.strip()
    material.slug = _unique_slug(db, form.name, ignore_id=material.id)
    material.category_id = category.id
    material.selling_price = form.selling_price
    material.cost = form.cost
    material.stock_quantity = form.stock_quantity
    material.featured = form.featured
    material.application = form.application
    material.subcategory = form.subcategory.strip()
    material.shade = form.shade.strip()
    material.warehouse = form.warehouse.strip()
    material.internal_code = form.internal_code.strip()
    _apply_page_details(material, form, category)
    subcategory = remember_subcategory(db, category, form.subcategory)
    if subcategory:
        remember_subgroup(db, subcategory, form.name)
    material.updated_at = datetime.now(timezone.utc)
    db.commit()
    saved = db.scalar(select(Material).options(joinedload(Material.category)).where(Material.id == material.id))
    return admin_material(saved)


@router.delete("/materials/{material_id}", status_code=204)
def delete_material(material_id: int, db: Session = Depends(get_db)):
    material = db.get(Material, material_id)
    if not material:
        raise HTTPException(status_code=404, detail="Material not found.")
    used = db.scalar(select(func.count()).select_from(SalesOrderItem).where(SalesOrderItem.material_id == material.id))
    if used:
        raise HTTPException(status_code=409, detail="This material is already on a sales order, so it can't be deleted.")
    db.delete(material)
    db.commit()


@router.get("/delivery-fees")
def list_fees(db: Session = Depends(get_db)):
    rows = db.scalars(select(DeliveryFee).order_by(DeliveryFee.municipality)).all()
    return [{"id": row.id, "municipality": row.municipality, "fee": money(row.fee)} for row in rows]


def _fee_name_taken(db: Session, municipality: str, ignore_id: int | None = None) -> bool:
    rows = db.scalars(select(DeliveryFee)).all()
    needle = municipality.casefold()
    return any(row.municipality.casefold() == needle and row.id != ignore_id for row in rows)


@router.post("/delivery-fees", status_code=201)
def create_fee(form: DeliveryFeeWrite, db: Session = Depends(get_db)):
    name = form.municipality.strip()
    if _fee_name_taken(db, name):
        raise HTTPException(status_code=409, detail="That municipality already has a fee.")
    row = DeliveryFee(municipality=name, fee=form.fee)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "municipality": row.municipality, "fee": money(row.fee)}


@router.put("/delivery-fees/{fee_id}")
def update_fee(fee_id: int, form: DeliveryFeeWrite, db: Session = Depends(get_db)):
    row = db.get(DeliveryFee, fee_id)
    if not row:
        raise HTTPException(status_code=404, detail="Delivery fee not found.")
    name = form.municipality.strip()
    if _fee_name_taken(db, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That municipality already has a fee.")
    row.municipality = name
    row.fee = form.fee
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": row.id, "municipality": row.municipality, "fee": money(row.fee)}


@router.delete("/delivery-fees/{fee_id}", status_code=204)
def delete_fee(fee_id: int, db: Session = Depends(get_db)):
    row = db.get(DeliveryFee, fee_id)
    if not row:
        raise HTTPException(status_code=404, detail="Delivery fee not found.")
    db.delete(row)
    db.commit()


def _named_taken(rows, name: str, ignore_id: int | None = None) -> bool:
    needle = name.casefold()
    return any(row.name.casefold() == needle and row.id != ignore_id for row in rows)


@router.get("/assistance-fees")
def list_assistance_fees(db: Session = Depends(get_db)):
    rows = db.scalars(select(AssistanceFee).order_by(AssistanceFee.name)).all()
    return [{"id": row.id, "name": row.name, "fee": money(row.fee)} for row in rows]


@router.post("/assistance-fees", status_code=201)
def create_assistance_fee(form: AssistanceFeeWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    rows = db.scalars(select(AssistanceFee)).all()
    if _named_taken(rows, name):
        raise HTTPException(status_code=409, detail="That assistance fee already exists.")
    row = AssistanceFee(name=name, fee=form.fee)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "fee": money(row.fee)}


@router.put("/assistance-fees/{fee_id}")
def update_assistance_fee(fee_id: int, form: AssistanceFeeWrite, db: Session = Depends(get_db)):
    row = db.get(AssistanceFee, fee_id)
    if not row:
        raise HTTPException(status_code=404, detail="Assistance fee not found.")
    name = form.name.strip()
    rows = db.scalars(select(AssistanceFee)).all()
    if _named_taken(rows, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That assistance fee already exists.")
    row.name = name
    row.fee = form.fee
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": row.id, "name": row.name, "fee": money(row.fee)}


@router.delete("/assistance-fees/{fee_id}", status_code=204)
def delete_assistance_fee(fee_id: int, db: Session = Depends(get_db)):
    row = db.get(AssistanceFee, fee_id)
    if not row:
        raise HTTPException(status_code=404, detail="Assistance fee not found.")
    db.delete(row)
    db.commit()


def discount_payload(row: DiscountType) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "kind": row.kind or "percent",
        "percent": money(row.percent),
        "amount": money(row.amount),
    }


def store_discount(row: DiscountType, form: DiscountTypeWrite) -> None:
    row.name = form.name.strip()
    if form.kind == "amount":
        row.kind = "amount"
        row.amount = form.amount
        row.percent = Decimal("0.00")
        return
    row.kind = "percent"
    row.percent = form.percent
    row.amount = Decimal("0.00")


@router.get("/discount-types")
def list_discount_types(db: Session = Depends(get_db)):
    rows = db.scalars(select(DiscountType).order_by(DiscountType.name)).all()
    return [discount_payload(row) for row in rows]


@router.post("/discount-types", status_code=201)
def create_discount_type(form: DiscountTypeWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    rows = db.scalars(select(DiscountType)).all()
    if _named_taken(rows, name):
        raise HTTPException(status_code=409, detail="That discount already exists.")
    row = DiscountType(name=name, kind="percent", percent=Decimal("0.00"), amount=Decimal("0.00"))
    store_discount(row, form)
    db.add(row)
    db.commit()
    db.refresh(row)
    return discount_payload(row)


@router.put("/discount-types/{discount_id}")
def update_discount_type(discount_id: int, form: DiscountTypeWrite, db: Session = Depends(get_db)):
    row = db.get(DiscountType, discount_id)
    if not row:
        raise HTTPException(status_code=404, detail="Discount not found.")
    name = form.name.strip()
    rows = db.scalars(select(DiscountType)).all()
    if _named_taken(rows, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That discount already exists.")
    store_discount(row, form)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return discount_payload(row)


@router.delete("/discount-types/{discount_id}", status_code=204)
def delete_discount_type(discount_id: int, db: Session = Depends(get_db)):
    row = db.get(DiscountType, discount_id)
    if not row:
        raise HTTPException(status_code=404, detail="Discount not found.")
    db.delete(row)
    db.commit()


def payment_payload(row: PaymentMode) -> dict:
    return {"id": row.id, "code": row.code, "name": row.name, "details": row.details, "active": row.active}


def payment_name_taken(db: Session, name: str, ignore_id: int | None = None) -> bool:
    rows = db.scalars(select(PaymentMode)).all()
    needle = name.casefold()
    return any(row.name.casefold() == needle and row.id != ignore_id for row in rows)


def payment_code(db: Session, name: str) -> str:
    base = _slugify(name).replace("-", "_") or "payment"
    code = base
    number = 2
    while db.scalar(select(PaymentMode).where(PaymentMode.code == code)):
        code = f"{base}_{number}"
        number += 1
    return code


@router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(require_role)):
    if user.role == "super_admin":
        return build_overview(db)
    return build_role_overview(db, grants_for(db, user.role))


@router.get("/payment-modes")
def list_payment_modes(db: Session = Depends(get_db)):
    rows = db.scalars(select(PaymentMode).order_by(PaymentMode.sort_order)).all()
    return [payment_payload(row) for row in rows]


@router.post("/payment-modes", status_code=201)
def create_payment_mode(form: PaymentModeWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    if payment_name_taken(db, name):
        raise HTTPException(status_code=409, detail="That payment mode already exists.")
    row = PaymentMode(
        code=payment_code(db, name),
        name=name,
        details=form.details.strip(),
        active=form.active,
        sort_order=(db.scalar(select(func.max(PaymentMode.sort_order))) or 0) + 1,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return payment_payload(row)


@router.put("/payment-modes/{mode_id}")
def update_payment_mode(mode_id: int, form: PaymentModeWrite, db: Session = Depends(get_db)):
    row = db.get(PaymentMode, mode_id)
    if not row:
        raise HTTPException(status_code=404, detail="Payment mode not found.")
    name = form.name.strip()
    if payment_name_taken(db, name, ignore_id=row.id):
        raise HTTPException(status_code=409, detail="That payment mode already exists.")
    row.name = name
    row.details = form.details.strip()
    row.active = form.active
    db.commit()
    return payment_payload(row)


@router.delete("/payment-modes/{mode_id}", status_code=204)
def delete_payment_mode(mode_id: int, db: Session = Depends(get_db)):
    row = db.get(PaymentMode, mode_id)
    if not row:
        raise HTTPException(status_code=404, detail="Payment mode not found.")
    count = db.scalar(select(func.count()).select_from(PaymentMode)) or 0
    if count <= 1:
        raise HTTPException(status_code=409, detail="Keep at least one payment mode.")
    used = db.scalar(select(func.count()).select_from(SalesOrder).where(SalesOrder.payment_mode_id == row.id)) or 0
    if used:
        raise HTTPException(status_code=409, detail="This payment mode is on a sales order, so it can't be deleted.")
    db.delete(row)
    db.commit()


@router.get("/page-names")
def list_page_names(db: Session = Depends(get_db)):
    rows = db.scalars(select(PageName).order_by(PageName.sort_order)).all()
    return [
        {
            "id": row.id,
            "slug": row.slug,
            "name": row.name,
            "city": row.city or "",
            "latitude": float(row.latitude) if row.latitude is not None else None,
            "longitude": float(row.longitude) if row.longitude is not None else None,
            "messenger_url": row.messenger_url or "",
            "logo_url": row.logo_url or "",
        }
        for row in rows
    ]


@router.get("/delivery-modes")
def list_delivery_modes(db: Session = Depends(get_db)):
    rows = db.scalars(select(DeliveryMode).order_by(DeliveryMode.sort_order)).all()
    return [{"id": row.id, "name": row.name} for row in rows]
