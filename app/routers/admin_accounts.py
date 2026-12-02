"""Admin control of every account. The password itself is never returned."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import SalesOrder, SessionToken, User
from ..security import hash_password, require_admin

router = APIRouter(prefix="/api/admin", tags=["admin-accounts"], dependencies=[Depends(require_admin)])


class AccountWrite(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    birth_date: date
    location: str = Field(min_length=2, max_length=160)
    role: str
    password: str | None = Field(default=None, max_length=128)

    @field_validator("birth_date")
    @classmethod
    def birth_date_not_in_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("Birth date can't be in the future.")
        return value

    @field_validator("name", "phone", "location", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @field_validator("role")
    @classmethod
    def role_is_known(cls, value: str) -> str:
        if value not in {"super_admin", "sales_order", "purchase_order", "accounting", "buyer"}:
            raise ValueError("Choose a role from the list.")
        return value


def account_payload(user: User) -> dict:
    return {
        "id": user.id,
        "role": user.role,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "location": user.location,
        "birth_date": user.birth_date.isoformat(),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def email_taken(db: Session, email: str, ignore_id: int | None) -> bool:
    existing = db.scalar(select(User).where(User.email == email))
    return existing is not None and existing.id != ignore_id


def admin_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.role == "super_admin")) or 0


def apply_fields(user: User, form: AccountWrite, db: Session) -> None:
    email = form.email.lower()
    if email_taken(db, email, user.id):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    if user.id and user.role == "super_admin" and form.role != "super_admin" and admin_count(db) <= 1:
        raise HTTPException(status_code=409, detail="Keep at least one super admin account.")
    user.name = form.name.strip()
    user.email = email
    user.phone = form.phone.strip()
    user.location = form.location.strip()
    user.birth_date = form.birth_date
    user.role = form.role


def store_password(user: User, password: str | None, required: bool) -> bool:
    if not password:
        if required:
            raise HTTPException(status_code=422, detail="Use a password of at least 8 characters.")
        return False
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="Use a password of at least 8 characters.")
    user.password_hash = hash_password(password)
    return True


def sign_out(db: Session, user_id: int) -> None:
    sessions = db.scalars(select(SessionToken).where(SessionToken.user_id == user_id)).all()
    for session in sessions:
        db.delete(session)


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db)):
    rows = db.scalars(select(User).order_by(User.name)).all()
    return [account_payload(row) for row in rows]


@router.post("/accounts", status_code=201)
def create_account(form: AccountWrite, db: Session = Depends(get_db)):
    user = User(role="buyer", password_hash="")
    apply_fields(user, form, db)
    store_password(user, form.password, required=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return account_payload(user)


@router.get("/accounts/{account_id}")
def get_account(account_id: int, db: Session = Depends(get_db)):
    user = db.get(User, account_id)
    if not user:
        raise HTTPException(status_code=404, detail="Account not found.")
    return account_payload(user)


@router.put("/accounts/{account_id}")
def update_account(
    account_id: int,
    form: AccountWrite,
    db: Session = Depends(get_db),
    current: User = Depends(require_admin),
):
    user = db.get(User, account_id)
    if not user:
        raise HTTPException(status_code=404, detail="Account not found.")
    apply_fields(user, form, db)
    password_changed = store_password(user, form.password, required=False)
    if password_changed:
        sign_out(db, user.id)
    db.commit()
    db.refresh(user)
    return {**account_payload(user), "signed_out": password_changed and user.id == current.id}


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(
    account_id: int,
    db: Session = Depends(get_db),
    current: User = Depends(require_admin),
):
    user = db.get(User, account_id)
    if not user:
        raise HTTPException(status_code=404, detail="Account not found.")
    if user.id == current.id:
        raise HTTPException(status_code=409, detail="You can't delete the account you are using.")
    if user.role == "super_admin" and admin_count(db) <= 1:
        raise HTTPException(status_code=409, detail="Keep at least one super admin account.")
    used = db.scalar(
        select(func.count())
        .select_from(SalesOrder)
        .where((SalesOrder.buyer_id == user.id) | (SalesOrder.seller_id == user.id))
    )
    if used:
        raise HTTPException(status_code=409, detail="This account is on a sales order, so it can't be deleted.")
    sign_out(db, user.id)
    db.delete(user)
    db.commit()
