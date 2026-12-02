"""Super admin edits what each role is allowed to open."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..access import PERMISSIONS, checked_permissions, unique_slug
from ..database import get_db
from ..models import AccessGrant, AccessRole, User
from ..security import require_admin

router = APIRouter(prefix="/api/admin", tags=["admin-roles"], dependencies=[Depends(require_admin)])


class RoleWrite(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    permissions: list[str] = Field(default_factory=list)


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
        "permissions": [{"key": key, "label": label} for key, label in PERMISSIONS],
    }


@router.post("/roles", status_code=201)
def create_role(form: RoleWrite, db: Session = Depends(get_db)):
    name = form.name.strip()
    taken = db.scalar(select(AccessRole).where(func.lower(AccessRole.name) == name.lower()))
    if taken:
        raise HTTPException(status_code=409, detail="That role already exists.")
    role = AccessRole(slug=unique_slug(db, name), name=name, locked=False, built_in=False, sort_order=100)
    db.add(role)
    db.flush()
    replace_grants(db, role, checked_permissions(form.permissions))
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
    replace_grants(db, role, checked_permissions(form.permissions))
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
