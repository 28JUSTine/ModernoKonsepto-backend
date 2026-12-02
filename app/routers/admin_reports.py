"""Admin-only sales and accounting reports. A buyer token is rejected."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..report_files import excel_file, pdf_file
from ..reports import build_report, checked_filters
from ..security import require_role

router = APIRouter(prefix="/api/admin", tags=["admin-reports"], dependencies=[Depends(require_role)])


def load_report(
    db: Session,
    kind: str,
    date_from: date | None,
    date_to: date | None,
    year: int | None,
    month: int | None,
    seller: str | None,
    page_name: str | None,
    payment_mode: str | None,
):
    if kind not in {"sales", "accounting"}:
        raise HTTPException(status_code=404, detail="Report not found.")
    filters = checked_filters(
        db,
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
        seller=seller,
        page_name=page_name,
        payment_mode=payment_mode,
    )
    return build_report(db, kind, filters)


def file_response(filename: str, content: bytes, media_type: str) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/sellers")
def list_sellers(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(User).where(User.role.in_(["super_admin", "sales_order"])).order_by(User.name)
    ).all()
    return [{"id": row.id, "name": row.name} for row in rows]


@router.get("/reports/{kind}")
def show_report(
    kind: str,
    db: Session = Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    year: int | None = None,
    month: int | None = Query(default=None, ge=1, le=12),
    seller: str | None = None,
    page_name: str | None = None,
    payment_mode: str | None = None,
):
    return load_report(db, kind, date_from, date_to, year, month, seller, page_name, payment_mode)


@router.get("/reports/{kind}/excel")
def download_excel(
    kind: str,
    db: Session = Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    year: int | None = None,
    month: int | None = Query(default=None, ge=1, le=12),
    seller: str | None = None,
    page_name: str | None = None,
    payment_mode: str | None = None,
    notes: str = Query(default="", max_length=400),
):
    report = load_report(db, kind, date_from, date_to, year, month, seller, page_name, payment_mode)
    filename = f"{kind}-report.xlsx"
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return file_response(filename, excel_file(report, notes), media_type)


@router.get("/reports/{kind}/pdf")
def download_pdf(
    kind: str,
    db: Session = Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    year: int | None = None,
    month: int | None = Query(default=None, ge=1, le=12),
    seller: str | None = None,
    page_name: str | None = None,
    payment_mode: str | None = None,
    notes: str = Query(default="", max_length=400),
):
    report = load_report(db, kind, date_from, date_to, year, month, seller, page_name, payment_mode)
    return file_response(f"{kind}-report.pdf", pdf_file(report, notes), "application/pdf")
