"""Public catalog.

Product responses keep the old JSON shape, plus the selling price used for a
quantity estimate. They never include cost or stock. Delivery fees require login.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import AssistanceFee, Category, DeliveryFee, DeliveryMode, DiscountType, Material, PageName, PaymentMode, Subcategory, Subgroup
from ..places import suggest_branches
from ..security import get_current_user, require_user
from ..serialize import money, public_catalog, public_category
from ..content import public_projects, public_stores
from ..storage import load_data

router = APIRouter(prefix="/api", tags=["catalog"])


def _feature_name(feature) -> str:
    if isinstance(feature, dict):
        return feature.get("name", "")
    return str(feature or "")


def _materials(db: Session) -> list[Material]:
    return db.scalars(
        select(Material)
        .options(joinedload(Material.category))
        .where(Material.listed.is_(True))
        .order_by(Material.sort_order, Material.id)
    ).unique().all()


def _categories(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).order_by(Category.sort_order, Category.id)))


@router.get("/site")
def get_site():
    return load_data("site")


def _group_count(materials: list[Material], category_id: int) -> int:
    names = {
        (item.subcategory or "", item.name)
        for item in materials
        if item.category_id == category_id
    }
    return len(names)


def _subcategory_names(db: Session, category_id: int) -> list[dict]:
    rows = db.scalars(
        select(Subcategory).where(Subcategory.category_id == category_id).order_by(Subcategory.sort_order, Subcategory.name)
    ).all()
    listed = []
    for row in rows:
        groups = db.scalars(
            select(Subgroup).where(Subgroup.subcategory_id == row.id).order_by(Subgroup.sort_order, Subgroup.name)
        ).all()
        listed.append({"name": row.name, "subgroups": [{"name": group.name} for group in groups]})
    return listed


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    materials = _materials(db)
    listed = []
    for category in _categories(db):
        count = _group_count(materials, category.id)
        children = _subcategory_names(db, category.id)
        if count or children:
            listed.append(public_category(category, count, children))
    return listed


@router.get("/categories/{slug}")
def get_category(slug: str, db: Session = Depends(get_db)):
    category = db.scalar(select(Category).where(Category.slug == slug))
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    count = _group_count(_materials(db), category.id)
    return public_category(category, count, _subcategory_names(db, category.id))


class LocationQuery(BaseModel):
    location: str = Field(min_length=2, max_length=160)


def _products(db: Session, include_prices: bool) -> list[dict]:
    return public_catalog(_materials(db), include_prices)


@router.get("/branches")
def list_branches(db: Session = Depends(get_db)):
    """Branch name, city, and Messenger link for the public contact lists."""
    rows = db.scalars(select(PageName).order_by(PageName.sort_order, PageName.id)).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "city": row.city or "",
            "messenger_url": row.messenger_url or "",
        }
        for row in rows
    ]


@router.post("/quotation-pages")
def quotation_pages(form: LocationQuery, db: Session = Depends(get_db)):
    result = suggest_branches(db, form.location.strip())
    if not result["pages"]:
        raise HTTPException(status_code=404, detail="No branch has been added yet.")
    return result


@router.get("/products")
def list_products(
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
    category: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    featured: bool | None = None,
):
    products = _products(db, include_prices=user is not None)
    if category:
        products = [item for item in products if item["category"] == category]
    if featured is not None:
        products = [item for item in products if item["featured"] == featured]
    if q:
        needle = q.lower()
        products = [
            item
            for item in products
            if needle in item["name"].lower()
            or needle in item.get("subcategory", "").lower()
            or any(needle in _feature_name(feature).lower() for feature in item.get("features", []))
            or any(needle in color["name"].lower() for color in item.get("colors", []))
            or any(needle in tag.lower() for tag in item.get("tags", []))
        ]
    return products


@router.get("/products/{slug}")
def get_product(slug: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    products = _products(db, include_prices=user is not None)
    product = next((item for item in products if item["slug"] == slug), None)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    category = db.scalar(select(Category).where(Category.slug == product["category"]))
    related = [item for item in products if item["category"] == product["category"] and item["slug"] != slug][:4]
    in_category = sum(1 for item in products if item["category"] == product["category"])
    return {
        **product,
        "category_info": public_category(category, in_category) if category else None,
        "related": related,
    }


@router.get("/projects")
def list_projects(sector: str | None = None, db: Session = Depends(get_db)):
    return public_projects(db, sector)


@router.get("/stores")
def list_stores(db: Session = Depends(get_db)):
    return public_stores(db)


@router.get("/delivery-fees")
def list_delivery_fees(db: Session = Depends(get_db), _user=Depends(require_user)):
    """Municipality rates for a logged-in shopper. Guests are asked to log in."""
    rows = db.scalars(select(DeliveryFee).order_by(DeliveryFee.municipality)).all()
    return [{"id": row.id, "municipality": row.municipality, "fee": money(row.fee)} for row in rows]


@router.get("/assistance-fees")
def list_shop_assistance_fees(db: Session = Depends(get_db), _user=Depends(require_user)):
    rows = db.scalars(select(AssistanceFee).order_by(AssistanceFee.name)).all()
    return [{"id": row.id, "name": row.name, "fee": money(row.fee)} for row in rows]


@router.get("/discount-types")
def list_shop_discount_types(db: Session = Depends(get_db), _user=Depends(require_user)):
    rows = db.scalars(select(DiscountType).order_by(DiscountType.name)).all()
    return [
        {"id": row.id, "name": row.name, "kind": row.kind or "percent", "percent": money(row.percent), "amount": money(row.amount)}
        for row in rows
    ]


@router.get("/page-names")
def list_shop_page_names(db: Session = Depends(get_db), _user=Depends(require_user)):
    """Pages a logged-in shopper can assign an order to. Guests are asked to log in."""
    rows = db.scalars(select(PageName).order_by(PageName.sort_order)).all()
    return [{"id": row.id, "name": row.name} for row in rows]


@router.get("/payment-modes")
def list_shop_payment_modes(db: Session = Depends(get_db), _user=Depends(require_user)):
    """Active payment methods a logged-in shopper can choose. Guests are asked to log in."""
    rows = db.scalars(select(PaymentMode).where(PaymentMode.active.is_(True)).order_by(PaymentMode.sort_order)).all()
    return [{"id": row.id, "name": row.name, "details": row.details} for row in rows]


@router.get("/delivery-modes")
def list_shop_delivery_modes(db: Session = Depends(get_db), _user=Depends(require_user)):
    """Delivery choices for a logged-in shopper. Guests are asked to log in."""
    rows = db.scalars(select(DeliveryMode).order_by(DeliveryMode.sort_order)).all()
    return [{"id": row.id, "name": row.name} for row in rows]
