"""Dealer applications sent from the Partner With Us page."""

from fastapi import APIRouter, Depends

from ..security import require_role
from ..storage import load_submissions

router = APIRouter(prefix="/api/admin", tags=["admin-partnerships"], dependencies=[Depends(require_role)])


@router.get("/partnerships")
def list_partnerships():
    rows = []
    for record in load_submissions("partnerships"):
        rows.append({
            "id": record.get("id", ""),
            "created_at": record.get("created_at", ""),
            "name": record.get("name", ""),
            "business_name": record.get("business_name", ""),
            "email": record.get("email", ""),
            "phone": record.get("phone", ""),
            "city": record.get("city", ""),
            "business_type": record.get("business_type", ""),
            "message": record.get("message", ""),
        })
    return rows
