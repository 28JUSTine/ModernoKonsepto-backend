"""Super admin edits what each role is allowed to open."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..access import checked_permissions, slug_for, task_catalog, unique_slug
from ..database import get_db
from ..models import AccessGrant, AccessRole, AccessTask, User
from ..security import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin-roles"], dependencies=[Depends(require_admin)])


class RoleWrite(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    permissions: list[str] = Field(default_factory=list)


class TaskWrite(BaseModel):
    label: str = Field(min_length=2, max_length=80)
    key: str = Field(default="", max_length=40)


def role_payload(role: AccessRole) -> dict:
    return {
        "id": role.id,
        "slug": role.slug,
        "name": role.name,
        "locked": role.locked,
        "built_in": role.built_in,
        "permissions": sorted(grant.permission for grant in role.grants),
    }


def replace_grants(db: Session, role: AccessRole, keys: list[str]) -> None:
    for grant in list(role.grants):
        db.delete(grant)
    db.flush()
    for key in keys:
        db.add(AccessGrant(role_id=role.id, permission=key))


@router.get("/roles")
def list_roles(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AccessRole).options(selectinload(AccessRole.grants)).order_by(AccessRole.sort_order, AccessRole.id)
    ).all()
    return {
        "roles": [role_payload(row) for row in rows],
        "permissions": task_catalog(db),
    }


def _task_key(label: str, requested: str) -> str:
    text = requested.strip() or slug_for(label).replace("_", ".")
    cleaned = "".join(character for character in text.lower() if character.isalnum() or character in "._")
    return cleaned[:40] or "task"


@router.post("/roles/tasks", status_code=201)
def create_task(form: TaskWrite, db: Session = Depends(get_db)):
    key = _task_key(form.label, form.key)
    taken = db.scalar(select(AccessTask).where(AccessTask.key == key))
    if taken:
        raise HTTPException(status_code=409, detail="That action already exists.")
    sort_order = (db.scalar(select(func.max(AccessTask.sort_order))) or 0) + 1
    row = AccessTask(key=key, label=form.label.strip(), built_in=False, sort_order=sort_order)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"key": row.key, "label": row.label, "built_in": row.built_in}


@router.put("/roles/tasks/{task_key}")
def update_task(task_key: str, form: TaskWrite, db: Session = Depends(get_db)):
    row = db.scalar(select(AccessTask).where(AccessTask.key == task_key))
    if not row:
        raise HTTPException(status_code=404, detail="Action not found.")
    row.label = form.label.strip()
    db.commit()
    return {"key": row.key, "label": row.label, "built_in": row.built_in}


@router.delete("/roles/tasks/{task_key}", status_code=204)
def delete_task(task_key: str, db: Session = Depends(get_db)):
    row = db.scalar(select(AccessTask).where(AccessTask.key == task_key))
    if not row:
        raise HTTPException(status_code=404, detail="Action not found.")
    if row.built_in:
        raise HTTPException(status_code=409, detail="This action is used by the site, so it stays on the list.")
    for grant in db.scalars(select(AccessGrant).where(AccessGrant.permission == row.key)).all():
        db.delete(grant)
    db.delete(row)
    db.commit()


@router.post("/roles", status_code=201)
def create_role(form: RoleWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    taken = db.scalar(select(AccessRole).where(func.lower(AccessRole.name) == name.lower()))
    if taken:
        raise HTTPException(status_code=409, detail="That role already exists.")
    role = AccessRole(slug=unique_slug(db, name), name=name, locked=False, built_in=False, sort_order=100)
    db.add(role)
    db.flush()
    replace_grants(db, role, checked_permissions(db, form.permissions))
    db.commit()
    saved = db.scalar(select(AccessRole).options(selectinload(AccessRole.grants)).where(AccessRole.id == role.id))
    return role_payload(saved)


@router.put("/roles/{role_id}")
def update_role(role_id: int, form: RoleWrite, db: Session = Depends(get_db)):
    role = db.scalar(select(AccessRole).options(selectinload(AccessRole.grants)).where(AccessRole.id == role_id))
    if not role:
        raise HTTPException(status_code=404, detail="Role not found.")
    if role.locked:
        raise HTTPException(status_code=409, detail="This role stays as it is.")
    name = form.name.strip()
    taken = db.scalar(select(AccessRole).where(func.lower(AccessRole.name) == name.lower(), AccessRole.id != role.id))
    if taken:
        raise HTTPException(status_code=409, detail="That role already exists.")
    role.name = name
    replace_grants(db, role, checked_permissions(db, form.permissions))
    db.commit()
    saved = db.scalar(select(AccessRole).options(selectinload(AccessRole.grants)).where(AccessRole.id == role.id))
    return role_payload(saved)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: int, db: Session = Depends(get_db)):
    role = db.get(AccessRole, role_id)
    if not role:
        raise HTTPException(status_code=404, detail="Role not found.")
    if role.built_in or role.locked:
        raise HTTPException(status_code=409, detail="This role stays on the list.")
    used = db.scalar(select(func.count()).select_from(User).where(User.role == role.slug)) or 0
    if used:
        raise HTTPException(status_code=409, detail="Change the accounts using this role before deleting it.")
    db.delete(role)
    db.commit()
