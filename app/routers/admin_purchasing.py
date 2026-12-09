"""Combined purchase orders. A buyer token is rejected."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..documents import combined_purchase_pdf
from ..terms import term_lines
from ..purchasing import PurchaseChoice, collect_purchase, extra_lines, purchase_choices
from ..reports import checked_filters
from ..security import require_role

router = APIRouter(prefix="/api/admin", tags=["admin-purchasing"], dependencies=[Depends(require_role)])


def load_collection(
    db: Session,
    date_from: date | None,
    date_to: date | None,
    year: int | None,
    month: int | None,
    page_name: str | None,
    warehouse: str | None,
    material_id: int | None,
    internal_code: str | None,
    extra_item: list[str],
    extra_qty: list[str],
) -> dict:
    report_filters = checked_filters(
        db,
        date_from=date_from,
        date_to=date_to,
        year=year,
        month=month,
        seller=None,
        page_name=page_name,
        payment_mode=None,
    )
    choice = PurchaseChoice(
        warehouse=(warehouse or "").strip(),
        material_id=material_id,
        internal_code=(internal_code or "").strip(),
        extras=extra_lines(extra_item, extra_qty),
    )
    return collect_purchase(db, report_filters, choice)


@router.get("/purchase-filters")
def purchase_filters(db: Session = Depends(get_db)):
    return purchase_choices(db)


@router.get("/purchase-list")
def purchase_list(
    db: Session = Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    year: int | None = None,
    month: int | None = None,
    page_name: str | None = None,
    warehouse: str | None = None,
    material_id: int | None = None,
    internal_code: str | None = None,
    extra_item: list[str] = Query(default=[]),
    extra_qty: list[str] = Query(default=[]),
):
    return load_collection(
        db,
        date_from,
        date_to,
        year,
        month,
        page_name,
        warehouse,
        material_id,
        internal_code,
        extra_item,
        extra_qty,
    )


@router.get("/purchase-order.pdf")
def purchase_order_download(
    db: Session = Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    year: int | None = None,
    month: int | None = None,
    page_name: str | None = None,
    warehouse: str | None = None,
    material_id: int | None = None,
    internal_code: str | None = None,
    extra_item: list[str] = Query(default=[]),
    extra_qty: list[str] = Query(default=[]),
    notes: str = "",
):
    collection = load_collection(
        db,
        date_from,
        date_to,
        year,
        month,
        page_name,
        warehouse,
        material_id,
        internal_code,
        extra_item,
        extra_qty,
    )
    return Response(
        content=combined_purchase_pdf(collection, notes, term_lines(db)),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="purchase-order.pdf"'},
    )
