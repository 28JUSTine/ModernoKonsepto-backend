"""Orders a logged-in buyer confirms from the cart.

The cart already has the materials. This step records the client, the
page, the municipality used for the delivery estimate, and the payment.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..documents import delivery_receipt_pdf, sales_order_pdf
from ..models import User
from ..ordering import (
    create_order,
    list_orders,
    load_order,
    material_by_slug,
    order_payload,
    require_delivery_mode,
    require_page_name,
    require_payment_mode,
)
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
def my_orders(db: Session = Depends(get_db), user: User = Depends(require_user)):
    return [order_payload(order) for order in list_orders(db, buyer_id=user.id)]


@router.post("", status_code=201)
def place_order(form: BuyerOrderWrite, db: Session = Depends(get_db), user: User = Depends(require_user)):
    if user.role != "buyer":
        raise HTTPException(status_code=422, detail="Use a buyer account to place an order. Admins record sales from the admin form.")
    if len(form.items) > 20:
        raise HTTPException(status_code=422, detail="A sales order can list up to 20 materials.")
    payment = require_payment_mode(db, form.payment_mode_id)
    delivery = require_delivery_mode(db, form.delivery_mode_id)
    page = require_page_name(db, form.page_name_id) if form.page_name_id else None
    item_lines = []
    for row in form.items:
        material = material_by_slug(db, row.material_slug.strip())
        alternate_id = None
        if row.alternate_slug.strip():
            alternate = material_by_slug(db, row.alternate_slug.strip())
            alternate_id = alternate.id
        item_lines.append((material.id, row.quantity, alternate_id))
    order = create_order(
        db,
        buyer=user,
        seller=None,
        page=page,
        payment=payment,
        delivery=delivery,
        municipality=form.municipality,
        notes=form.notes,
        item_lines=item_lines,
        address=form.address,
        first_name=form.first_name,
        last_name=form.last_name,
        middle_initial=form.middle_initial,
        contact_number=form.contact_number,
        contact_number_2=form.contact_number_2,
        city=form.city,
        province=form.province,
        delivery_date=form.delivery_date,
        needs_assistance=form.needs_assistance,
        assistance_fee_id=form.assistance_fee_id,
        discount_type_id=form.discount_type_id,
    )
    return order_payload(order)


@router.get("/{order_id}")
def get_my_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    return order_payload(own_order(db, user, order_id))


@router.get("/{order_id}/delivery-receipt.pdf")
def my_delivery_receipt(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    order = own_order(db, user, order_id)
    filename = f"{order.order_number}-delivery-receipt.pdf"
    return pdf_download(filename, delivery_receipt_pdf(order, include_admin_notes=False))


@router.get("/{order_id}/sales-order.pdf")
def my_sales_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    order = own_order(db, user, order_id)
    filename = f"{order.order_number}-sales-order.pdf"
    return pdf_download(filename, sales_order_pdf(order, include_admin_notes=False))
