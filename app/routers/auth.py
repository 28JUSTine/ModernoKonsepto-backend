from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..security import (
    COOKIE_NAME,
    SESSION_DAYS,
    end_session,
    get_current_user,
    hash_password,
    start_session,
    user_payload,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SignupForm(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=30)
    birth_date: date
    password: str = Field(min_length=8, max_length=128)

    @field_validator("birth_date")
    @classmethod
    def birth_date_not_in_future(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("Birth date can't be in the future.")
        return value

    @field_validator("name", "phone", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class LoginForm(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


def _set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_DAYS * 24 * 60 * 60,
        path="/",
    )


@router.post("/signup", status_code=201)
def signup(form: SignupForm, response: Response, db: Session = Depends(get_db)):
    email = form.email.lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    # Signup always creates a buyer. Admin accounts are not created from this form.
    user = User(
        role="buyer",
        name=form.name,
        email=email,
        phone=form.phone,
        birth_date=form.birth_date,
        password_hash=hash_password(form.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    _set_cookie(response, start_session(db, user))
    return user_payload(user)


@router.post("/login")
def login(form: LoginForm, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == form.email.lower()))
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    _set_cookie(response, start_session(db, user))
    return user_payload(user)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    end_session(db, request.cookies.get(COOKIE_NAME))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"message": "You have been logged out."}


@router.get("/me")
def me(user: User | None = Depends(get_current_user)):
    if not user:
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    return user_payload(user)
