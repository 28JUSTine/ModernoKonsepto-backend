from fastapi import APIRouter, HTTPException, Query

from ..storage import load_data

router = APIRouter(prefix="/api", tags=["catalog"])


def _category_map() -> dict:
    return {c["slug"]: c for c in load_data("categories")}


@router.get("/site")
def get_site():
    return load_data("site")


@router.get("/categories")
def list_categories():
    products = load_data("products")
    return [
        {**c, "product_count": sum(1 for p in products if p["category"] == c["slug"])}
        for c in load_data("categories")
    ]


@router.get("/categories/{slug}")
def get_category(slug: str):
    category = _category_map().get(slug)
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    return category


@router.get("/products")
def list_products(
    category: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    featured: bool | None = None,
):
    products = load_data("products")
    if category:
        products = [p for p in products if p["category"] == category]
    if featured is not None:
        products = [p for p in products if p.get("featured", False) == featured]
    if q:
        needle = q.lower()
        products = [
            p
            for p in products
            if needle in p["name"].lower()
            or needle in p["summary"].lower()
            or any(needle in tag.lower() for tag in p.get("tags", []))
        ]
    return products


@router.get("/products/{slug}")
def get_product(slug: str):
    products = load_data("products")
    product = next((p for p in products if p["slug"] == slug), None)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    related = [p for p in products if p["category"] == product["category"] and p["slug"] != slug][:4]
    return {
        **product,
        "category_info": _category_map().get(product["category"]),
        "related": related,
    }


@router.get("/projects")
def list_projects(sector: str | None = None):
    projects = load_data("projects")
    if sector:
        projects = [p for p in projects if p["sector"].lower() == sector.lower()]
    return projects


@router.get("/stores")
def list_stores():
    return load_data("stores")
