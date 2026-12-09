"""Staff editing for printed terms, store locations, and portfolio projects."""

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..config import MAX_UPLOAD_BYTES, MEDIA_DIR
from ..content import project_payload, store_payload, unique_store_slug
from ..database import get_db
from ..models import Material, PortfolioMaterial, PortfolioProject, StoreLocation, User
from ..security import require_role
from ..terms import save_terms, terms_text

router = APIRouter(prefix="/api/admin", tags=["admin-content"], dependencies=[Depends(require_role)])

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


class TermsWrite(BaseModel):
    terms: str = ""


class StoreWrite(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    branch_label: str = ""
    address: str = ""
    city: str = ""
    phone: str = ""
    hours: str = ""
    map_url: str = ""
    map_query: str = ""


class ProjectWrite(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = ""
    location: str = ""
    sector: str = ""
    year: str = ""
    image_url: str = ""
    material_ids: list[int] = []


def _store(db: Session, store_id: int) -> StoreLocation:
    row = db.get(StoreLocation, store_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Store not found.")
    return row


def _project(db: Session, project_id: int) -> PortfolioProject:
    row = db.scalar(
        select(PortfolioProject)
        .options(joinedload(PortfolioProject.materials).joinedload(PortfolioMaterial.material))
        .where(PortfolioProject.id == project_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return row


def _apply_store(row: StoreLocation, form: StoreWrite) -> None:
    row.name = form.name.strip()
    row.branch_label = form.branch_label.strip()
    row.address = form.address.strip()
    row.city = form.city.strip()
    row.phone = form.phone.strip()
    row.hours = form.hours.strip()
    row.map_url = form.map_url.strip()
    row.map_query = form.map_query.strip()


def _link_materials(db: Session, project: PortfolioProject, material_ids: list[int]) -> None:
    seen = []
    for material_id in material_ids:
        if material_id in seen:
            continue
        if db.get(Material, material_id) is None:
            raise HTTPException(status_code=422, detail="Choose a material from the list.")
        seen.append(material_id)
    project.materials.clear()
    db.flush()
    for material_id in seen:
        project.materials.append(PortfolioMaterial(material_id=material_id))


@router.get("/document-terms")
def get_terms(db: Session = Depends(get_db)):
    return {"terms": terms_text(db)}


@router.put("/document-terms")
def put_terms(form: TermsWrite, db: Session = Depends(get_db)):
    return {"terms": save_terms(db, form.terms)}


@router.get("/stores")
def list_admin_stores(db: Session = Depends(get_db)):
    rows = db.scalars(select(StoreLocation).order_by(StoreLocation.sort_order, StoreLocation.name)).all()
    return [store_payload(row) for row in rows]


@router.post("/stores", status_code=201)
def create_store(form: StoreWrite, db: Session = Depends(get_db)):
    row = StoreLocation(slug=unique_store_slug(db, form.name), sort_order=0)
    _apply_store(row, form)
    db.add(row)
    db.commit()
    db.refresh(row)
    return store_payload(row)


@router.put("/stores/{store_id}")
def update_store(store_id: int, form: StoreWrite, db: Session = Depends(get_db)):
    row = _store(db, store_id)
    row.slug = unique_store_slug(db, form.name, keep_id=row.id)
    _apply_store(row, form)
    db.commit()
    return store_payload(row)


@router.delete("/stores/{store_id}", status_code=204)
def delete_store(store_id: int, db: Session = Depends(get_db)):
    row = _store(db, store_id)
    db.delete(row)
    db.commit()


@router.get("/portfolio")
def list_admin_projects(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(PortfolioProject)
        .options(joinedload(PortfolioProject.materials).joinedload(PortfolioMaterial.material))
        .order_by(PortfolioProject.sort_order, PortfolioProject.id)
    ).unique().all()
    return [project_payload(row) for row in rows]


@router.post("/portfolio", status_code=201)
def create_project(form: ProjectWrite, db: Session = Depends(get_db), _user: User = Depends(require_role)):
    row = PortfolioProject(title=form.title.strip(), sort_order=0)
    row.body = form.body.strip()
    row.location = form.location.strip()
    row.sector = form.sector.strip()
    row.year = form.year.strip()
    row.image_url = form.image_url.strip()
    db.add(row)
    db.flush()
    _link_materials(db, row, form.material_ids)
    db.commit()
    return project_payload(_project(db, row.id))


@router.put("/portfolio/{project_id}")
def update_project(project_id: int, form: ProjectWrite, db: Session = Depends(get_db)):
    row = _project(db, project_id)
    row.title = form.title.strip()
    row.body = form.body.strip()
    row.location = form.location.strip()
    row.sector = form.sector.strip()
    row.year = form.year.strip()
    row.image_url = form.image_url.strip()
    _link_materials(db, row, form.material_ids)
    db.commit()
    return project_payload(_project(db, row.id))


@router.delete("/portfolio/{project_id}", status_code=204)
def delete_project(project_id: int, db: Session = Depends(get_db)):
    row = _project(db, project_id)
    db.delete(row)
    db.commit()


@router.post("/portfolio/images")
async def upload_project_image(file: UploadFile = File(...)):
    original = Path(file.filename or "image").name
    extension = Path(original).suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Upload a JPG, PNG, or WebP image.")
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Keep the image under 10 MB.")
    destination = MEDIA_DIR / "projects" / f"{uuid.uuid4().hex}{extension}"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(content)
    return {"url": f"/media/projects/{destination.name}"}
