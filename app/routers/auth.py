import hashlib
import hmac
import secrets
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import SMTP_FROM, SMTP_HOST
from ..database import get_db
from ..mail import send_reset_code
from ..models import PasswordReset, SessionToken, User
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
    location: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)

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
        location=form.location,
        password_hash=hash_password(form.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    _set_cookie(response, start_session(db, user))
    return user_payload(user, db)


@router.post("/login")
def login(form: LoginForm, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == form.email.lower()))
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    _set_cookie(response, start_session(db, user))
    return user_payload(user, db)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    end_session(db, request.cookies.get(COOKIE_NAME))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"message": "You have been logged out."}


class ForgotPasswordForm(BaseModel):
    email: EmailStr


class ResetPasswordForm(BaseModel):
    email: EmailStr
    code: str = Field(min_length=4, max_length=4)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("code")
    @classmethod
    def code_is_four_digits(cls, value: str) -> str:
        if not value.isdigit():
            raise ValueError("Enter the 4-digit code from the email.")
        return value


def code_hash(code: str, salt: str) -> str:
    digest = hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()
    return f"{salt}${digest}"


def code_matches(code: str, stored: str) -> bool:
    salt, separator, digest = stored.partition("$")
    if not separator:
        return False
    check = hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()
    return hmac.compare_digest(check, digest)


def aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@router.post("/forgot-password")
def forgot_password(form: ForgotPasswordForm, db: Session = Depends(get_db)):
    if not SMTP_HOST or not SMTP_FROM:
        raise HTTPException(status_code=503, detail="Password reset email is not set up yet.")
    user = db.scalar(select(User).where(User.email == form.email.lower()))
    if not user:
        return {"message": "If that email has an account, a code was sent."}

    now = datetime.now(timezone.utc)
    latest = db.scalar(
        select(PasswordReset)
        .where(PasswordReset.user_id == user.id)
        .order_by(PasswordReset.created_at.desc())
    )
    if latest and aware(latest.created_at) > now - timedelta(seconds=60):
        raise HTTPException(status_code=429, detail="Wait a minute before requesting another code.")

    code = f"{secrets.randbelow(10000):04d}"
    salt = secrets.token_hex(8)
    for old in db.scalars(select(PasswordReset).where(PasswordReset.user_id == user.id)).all():
        db.delete(old)
    db.add(
        PasswordReset(
            user_id=user.id,
            code_hash=code_hash(code, salt),
            expires_at=now + timedelta(minutes=15),
            created_at=now,
        )
    )
    try:
        send_reset_code(user.email, code)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=502, detail="The code could not be emailed. Try again in a minute.")
    db.commit()
    return {"message": "If that email has an account, a code was sent."}


@router.post("/reset-password")
def reset_password(form: ResetPasswordForm, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == form.email.lower()))
    now = datetime.now(timezone.utc)
    rows = []
    if user:
        rows = db.scalars(select(PasswordReset).where(PasswordReset.user_id == user.id)).all()
    match = next(
        (row for row in rows if aware(row.expires_at) >= now and code_matches(form.code, row.code_hash)),
        None,
    )
    if not user or not match:
        raise HTTPException(status_code=400, detail="That code is incorrect or has expired.")

    user.password_hash = hash_password(form.password)
    for row in rows:
        db.delete(row)
    sessions = db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)).all()
    for session in sessions:
        db.delete(session)
    db.commit()
    return {"message": "Your password has been reset. You can log in."}


@router.get("/me")
def me(db: Session = Depends(get_db), user: User | None = Depends(get_current_user)):
    if not user:
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    return user_payload(user, db)
