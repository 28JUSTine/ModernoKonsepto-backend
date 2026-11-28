"""Orders a logged-in buyer places from a product page.

The buyer chooses the material, quantity, page, payment mode, delivery mode, and municipality.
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
    require_delivery_mode,
    require_page_name,
    require_payment_mode,
)
from ..security import require_user

router = APIRouter(prefix="/api/orders", tags=["orders"])


class BuyerOrderWrite(BaseModel):
    material_slug: str = Field(min_length=1, max_length=180)
    quantity: int = Field(ge=1)
    municipality: str = Field(default="", max_length=120)
    page_name_id: int
    payment_mode_id: int
    delivery_mode_id: int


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
    material = material_by_slug(db, form.material_slug.strip())
    page = require_page_name(db, form.page_name_id)
    payment = require_payment_mode(db, form.payment_mode_id)
    delivery = require_delivery_mode(db, form.delivery_mode_id)
    order = create_order(
        db,
        buyer=user,
        seller=None,
        page=page,
        payment=payment,
        delivery=delivery,
        municipality=form.municipality,
        notes="",
        item_lines=[(material.id, form.quantity)],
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
