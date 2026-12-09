"""Orders a logged-in buyer confirms from the cart.

The cart already has the materials. This step records the client, the
page, the municipality used for the delivery estimate, and the payment.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..documents import delivery_receipt_pdf, sales_order_pdf
from ..terms import term_lines
from ..models import User
from ..ordering import list_order_page, load_order, order_payload
from ..paging import page_result
from ..security import require_user

router = APIRouter(prefix="/api/orders", tags=["orders"])


class BuyerOrderLine(BaseModel):
    material_slug: str = Field(min_length=1, max_length=180)
    quantity: int = Field(ge=1)
    alternate_slug: str = Field(default="", max_length=180)


class BuyerOrderWrite(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    middle_initial: str = Field(default="", max_length=10)
    contact_number: str = Field(min_length=1, max_length=30)
    contact_number_2: str = Field(default="", max_length=30)
    address: str = Field(min_length=1, max_length=300)
    city: str = Field(min_length=1, max_length=80)
    province: str = Field(default="", max_length=80)
    page_name_id: int | None = None
    delivery_mode_id: int
    municipality: str = Field(default="", max_length=120)
    payment_mode_id: int
    delivery_date: date
    needs_assistance: bool = False
    assistance_fee_id: int | None = None
    discount_type_id: int | None = None
    notes: str = Field(default="", max_length=2000)
    items: list[BuyerOrderLine] = Field(min_length=1, max_length=20)


def own_order(db: Session, user: User, order_id: int):
    order = load_order(db, order_id)
    if not order or order.buyer_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


def pdf_download(filename: str, content: bytes) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("")
def my_orders(
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    page: int = Query(default=1, ge=1),
):
    rows, total = list_order_page(db, page, buyer_id=user.id)
    return page_result([order_payload(order) for order in rows], total, page)


@router.post("", status_code=201)
def place_order(form: BuyerOrderWrite, db: Session = Depends(get_db), user: User = Depends(require_user)):
    raise HTTPException(status_code=403, detail="Sales orders are entered by the sales order account.")


@router.get("/{order_id}")
def get_my_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    return order_payload(own_order(db, user, order_id))


@router.get("/{order_id}/delivery-receipt.pdf")
def my_delivery_receipt(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    order = own_order(db, user, order_id)
    filename = f"{order.order_number}-delivery-receipt.pdf"
    return pdf_download(filename, delivery_receipt_pdf(order, include_admin_notes=False, terms=term_lines(db)))


@router.get("/{order_id}/sales-order.pdf")
def my_sales_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    order = own_order(db, user, order_id)
    filename = f"{order.order_number}-sales-order.pdf"
    return pdf_download(filename, sales_order_pdf(order, include_admin_notes=False, terms=term_lines(db)))
