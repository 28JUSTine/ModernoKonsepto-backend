"""Password hashing and the login cookie.

Passwords are hashed with PBKDF2. The database never stores the password itself.
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import SessionToken, User

COOKIE_NAME = "mk_session"
SESSION_DAYS = 14
PBKDF2_ROUNDS = 600_000


def hash_password(password: str) -> str:
    # Stored as: algorithm $ rounds $ salt $ hash. The password itself is not stored.
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS).hex()
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(rounds)).hex()
        return hmac.compare_digest(check, digest)
    except (ValueError, TypeError):
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        SessionToken(
            user_id=user.id,
            token_hash=_hash_token(token),
            expires_at=datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS),
        )
    )
    db.commit()
    return token


def end_session(db: Session, token: str | None) -> None:
    if not token:
        return
    row = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
    if row:
        db.delete(row)
        db.commit()


def user_from_request(db: Session, request: Request) -> User | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    row = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
    if not row:
        return None
    expires = row.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        db.delete(row)
        db.commit()
        return None
    return db.get(User, row.user_id)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    return user_from_request(db, request)


def require_user(user: User | None = Depends(get_current_user)) -> User:
    if not user:
        raise HTTPException(status_code=401, detail="Please log in to continue.")
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    # Hiding the admin link is not enough. Other roles are rejected here too.
    if user.role != "super_admin":
        raise HTTPException(status_code=403, detail="This is only available to the super admin.")
    return user


def require_role(request: Request, user: User = Depends(require_user)) -> User:
    """Let each staff role open only its own work. The super admin can open all of it."""
    if user.role == "super_admin":
        return user
    path = request.url.path
    method = request.method
    if user.role == "sales_order" and _sales_allowed(path, method):
        return user
    if user.role == "purchase_order" and _purchase_allowed(path, method):
        return user
    if user.role == "accounting" and _accounting_allowed(path, method):
        return user
    raise HTTPException(status_code=403, detail="This is only available to that role.")


def _sales_allowed(path: str, method: str) -> bool:
    if "purchase-order.pdf" in path:
        return False
    if method == "GET" and path.removeprefix("/api/admin") in {
        "/materials",
        "/page-names",
        "/payment-modes",
        "/delivery-modes",
        "/delivery-fees",
        "/assistance-fees",
        "/discount-types",
    }:
        return True
    return path.startswith("/api/admin/orders") or path.startswith("/api/admin/buyers")


def _purchase_allowed(path: str, method: str) -> bool:
    if method != "GET":
        return False
    if path.endswith("/purchase-order.pdf"):
        return True
    if path.rstrip("/") == "/api/admin/orders":
        return True
    remainder = path.removeprefix("/api/admin/orders/")
    if remainder.isdigit():
        return True
    return path.removeprefix("/api/admin") in {
        "/materials",
        "/page-names",
        "/payment-modes",
        "/delivery-modes",
        "/delivery-fees",
        "/assistance-fees",
        "/discount-types",
        "/buyers",
    }


def _accounting_allowed(path: str, method: str) -> bool:
    if method != "GET":
        return False
    if path.startswith("/api/admin/reports"):
        return True
    return path in {"/api/admin/sellers", "/api/admin/page-names", "/api/admin/payment-modes"}


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "location": user.location,
        "role": user.role,
        "birth_date": user.birth_date.isoformat(),
    }
