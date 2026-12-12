"""Public store locator rows and portfolio projects, plus the first-time copy from the old files."""

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from .letterhead import TERMS
from .models import DocumentSetting, Material, PortfolioMaterial, PortfolioProject, StoreLocation
from .ordering import material_label
from .storage import load_data
from .terms import save_terms


def _accessory_labels(rows) -> list[str]:
    """Portfolio shows the accessory name and size. Prices stay on the product page."""
    labels = []
    for row in rows or []:
        if isinstance(row, str):
            text = row.strip()
        elif isinstance(row, dict):
            name = str(row.get("name") or "").strip()
            size = str(row.get("size") or "").strip()
            text = f"{name} ({size})" if name and size else name
        else:
            text = ""
        if text and text not in labels:
            labels.append(text)
    return labels


def store_payload(row: StoreLocation) -> dict:
    return {
        "id": row.id,
        "slug": row.slug,
        "name": row.name,
        "type": row.branch_label or "",
        "address": row.address or "",
        "city": row.city or "",
        "phone": row.phone or "",
        "hours": row.hours or "",
        "map_url": row.map_url or "",
        "map_query": row.map_query or "",
    }


def project_payload(project: PortfolioProject) -> dict:
    materials = []
    for link in project.materials:
        material = link.material
        if material is None:
            continue
        materials.append({
            "id": material.id,
            "name": material_label(material),
            "accessories": _accessory_labels(material.accessories),
        })
    body = project.body or ""
    return {
        "id": project.id,
        "title": project.title,
        "location": project.location or "",
        "sector": project.sector or "",
        "year": project.year or "",
        "summary": body,
        "body": body,
        "image": project.image_url or None,
        "materials": materials,
    }


def public_stores(db: Session) -> list[dict]:
    rows = db.scalars(select(StoreLocation).order_by(StoreLocation.sort_order, StoreLocation.name)).all()
    if rows:
        return [store_payload(row) for row in rows]
    return load_data("stores")


def public_projects(db: Session, sector: str | None = None) -> list[dict]:
    query = (
        select(PortfolioProject)
        .options(joinedload(PortfolioProject.materials).joinedload(PortfolioMaterial.material))
        .order_by(PortfolioProject.sort_order, PortfolioProject.id)
    )
    rows = db.scalars(query).unique().all()
    if not rows:
        projects = load_data("projects")
        if sector:
            projects = [project for project in projects if str(project.get("sector", "")).lower() == sector.lower()]
        return projects
    if sector:
        rows = [row for row in rows if (row.sector or "").lower() == sector.lower()]
    return [project_payload(row) for row in rows]


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (slug or "item")[:70]


def unique_store_slug(db: Session, name: str, keep_id: int | None = None) -> str:
    base = _slug(name)
    slug = base
    number = 2
    while True:
        existing = db.scalar(select(StoreLocation).where(StoreLocation.slug == slug))
        if existing is None or existing.id == keep_id:
            return slug
        slug = f"{base}-{number}"
        number += 1


def seed_document_content(db: Session) -> None:
    """Copy the printed terms, the locator shops, and the sample projects the first time."""
    if db.scalar(select(func.count()).select_from(DocumentSetting)) == 0:
        save_terms(db, "\n".join(TERMS))

    if db.scalar(select(func.count()).select_from(StoreLocation)) == 0:
        for index, shop in enumerate(load_data("stores")):
            db.add(
                StoreLocation(
                    slug=shop.get("slug") or _slug(shop.get("name", "store")),
                    name=shop.get("name") or "Store",
                    branch_label=shop.get("type") or "",
                    address=shop.get("address") or "",
                    city=shop.get("city") or "",
                    phone=shop.get("phone") or "",
                    hours=shop.get("hours") or "",
                    map_url=shop.get("map_url") or "",
                    map_query=shop.get("map_query") or "",
                    sort_order=index,
                )
            )
        db.commit()

    if db.scalar(select(func.count()).select_from(PortfolioProject)) == 0:
        for index, project in enumerate(load_data("projects")):
            row = PortfolioProject(
                title=project.get("title") or "Project",
                body=project.get("summary") or "",
                location=project.get("location") or "",
                sector=project.get("sector") or "",
                year=str(project.get("year") or ""),
                image_url=project.get("image") or "",
                sort_order=index,
            )
            db.add(row)
            db.flush()
            for slug in project.get("products") or []:
                material = db.scalar(select(Material).where(Material.slug == slug))
                if material is not None:
                    db.add(PortfolioMaterial(project_id=row.id, material_id=material.id))
        db.commit()
