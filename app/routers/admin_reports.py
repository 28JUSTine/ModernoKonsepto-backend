"""Admin-only sales and accounting reports. A buyer token is rejected."""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..documents import order_report_pdf
from ..models import PageName, PaymentMode, User
from ..order_history import history_payload, latest_revision
from ..ordering import current_order_lines, latest_order_figures, load_order
from ..report_files import excel_file, pdf_file
from ..reports import base_row, build_report, checked_filters, material_costs, order_cost, revision_events
from ..access import seller_slugs
from ..paging import PAGE_SIZE, clean_page
from ..security import require_role
from ..terms import term_lines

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


@router.get("/report-filters")
def report_filters(db: Session = Depends(get_db)):
    """Pages, payments, and sellers for the report form. Loaded when Reports is opened."""
    pages = db.scalars(select(PageName).order_by(PageName.sort_order)).all()
    payments = db.scalars(select(PaymentMode).order_by(PaymentMode.sort_order)).all()
    sellers = db.scalars(select(User).where(User.role.in_(seller_slugs(db))).order_by(User.name)).all()
    return {
        "pages": [{"id": row.id, "name": row.name} for row in pages],
        "payments": [{"id": row.id, "name": row.name} for row in payments],
        "sellers": [{"id": row.id, "name": row.name} for row in sellers],
    }


@router.get("/sellers")
def list_sellers(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(User).where(User.role.in_(seller_slugs(db))).order_by(User.name)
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
    page: int = Query(default=1, ge=1),
):
    report = load_report(db, kind, date_from, date_to, year, month, seller, page_name, payment_mode)
    page = clean_page(page)
    rows = report["rows"]
    start = (page - 1) * PAGE_SIZE
    report["total"] = len(rows)
    report["page"] = page
    report["page_size"] = PAGE_SIZE
    report["rows"] = rows[start:start + PAGE_SIZE]
    return report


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


@router.get("/reports/{kind}/orders/{order_id}/report.pdf")
def download_order_report(kind: str, order_id: int, db: Session = Depends(get_db)):
    """One order, with the latest materials, the bills, and the full history."""
    if kind not in {"sales", "accounting"}:
        raise HTTPException(status_code=404, detail="Report not found.")
    order = load_order(db, order_id)
    if order is None or (order.kind or "order") == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    events = revision_events(db, [order.id]).get(order.id, [])
    lines = current_order_lines(order, events)
    summary = base_row(order, lines, latest_order_figures(db, [order]).get(order.id))
    update_items = (latest_revision(db, order, "update") or {}).get("items") or []
    return_items = (latest_revision(db, order, "return") or {}).get("items") or []
    cost_total = None
    margin = None
    if kind == "accounting":
        costs = material_costs(db, {order.id: lines}, [order])
        cost_total = order_cost(lines, costs)
        if cost_total is not None:
            goods = sum(
                (Decimal(str(line.get("quantity") or 0)) * Decimal(str(line.get("unit_price") or 0)) for line in lines),
                Decimal("0.00"),
            )
            margin = (goods - cost_total).quantize(Decimal("0.01"))
    content = order_report_pdf(
        order,
        history_payload(db, order.id),
        update_items or None,
        return_items or None,
        summary=summary,
        accounting=kind == "accounting",
        cost_total=cost_total,
        margin=margin,
        terms=term_lines(db),
    )
    return file_response(f"{order.order_number}-report.pdf", content, "application/pdf")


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
