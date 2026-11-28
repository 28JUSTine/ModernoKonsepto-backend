"""Orders a logged-in buyer confirms from the cart.

The cart already has the materials and quantities. This step records the
customer name, address, and payment method.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..documents import delivery_receipt_pdf
from ..models import User
from ..ordering import (
    create_order,
    list_orders,
    load_order,
    material_by_slug,
    order_payload,
    require_payment_mode,
)
from ..security import require_user

router = APIRouter(prefix="/api/orders", tags=["orders"])


class BuyerOrderLine(BaseModel):
    material_slug: str = Field(min_length=1, max_length=180)
    quantity: int = Field(ge=1)


class BuyerOrderWrite(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    address: str = Field(min_length=1, max_length=300)
    payment_mode_id: int
    notes: str = Field(default="", max_length=2000)
    items: list[BuyerOrderLine] = Field(min_length=1, max_length=50)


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
    payment = require_payment_mode(db, form.payment_mode_id)
    item_lines = []
    for row in form.items:
        material = material_by_slug(db, row.material_slug.strip())
        item_lines.append((material.id, row.quantity))
    order = create_order(
        db,
        buyer=user,
        seller=None,
        page=None,
        payment=payment,
        delivery=None,
        municipality="",
        notes=form.notes,
        item_lines=item_lines,
        customer_name=form.customer_name,
        address=form.address,
    )
    return order_payload(order)


@router.get("/{order_id}")
def get_my_order(order_id: int, db: Session = Depends(get_db), user: User = Depends(require_user)):
    return order_payload(own_order(db, user, order_id))


@router.get("/{order_id}/delivery-receipt.pdf")
def my_delivery_receipt(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
    notes: str | None = Query(default=None, max_length=400),
):
    order = own_order(db, user, order_id)
    filename = f"{order.order_number}-delivery-receipt.pdf"
    return pdf_download(filename, delivery_receipt_pdf(order, notes))
