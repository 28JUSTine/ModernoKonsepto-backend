"""Admin sales orders. Buyers are rejected by require_admin.

The seller picks the page name here. That name is stored on the order and printed on the delivery receipt.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..documents import delivery_receipt_pdf, purchase_order_pdf, sales_order_pdf
from ..models import User
from ..ordering import (
    create_order,
    list_orders,
    load_order,
    order_payload,
    require_buyer,
    require_delivery_mode,
    require_page_name,
    require_payment_mode,
    update_order,
)
from ..security import require_role

router = APIRouter(prefix="/api/admin", tags=["admin-orders"], dependencies=[Depends(require_role)])


class OrderItemWrite(BaseModel):
    material_id: int
    quantity: int = Field(ge=1)


class AdminOrderWrite(BaseModel):
    buyer_id: int | None = None
    customer_name: str = Field(min_length=2, max_length=120)
    contact_number: str = Field(default="", max_length=30)
    address: str = Field(default="", max_length=300)
    city: str = Field(default="", max_length=80)
    page_name_id: int
    payment_mode_id: int
    delivery_mode_id: int
    municipality: str = Field(default="", max_length=120)
    assistance_fee_id: int | None = None
    discount_type_id: int | None = None
    admin_notes: str = Field(default="", max_length=2000)
    items: list[OrderItemWrite] = Field(min_length=1)


def pdf_download(filename: str, content: bytes) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def saved_order(db: Session, order_id: int):
    order = load_order(db, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


@router.get("/buyers")
def list_buyers(db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.role == "buyer").order_by(User.name)).all()
    return [{"id": row.id, "name": row.name, "email": row.email, "phone": row.phone} for row in rows]


@router.get("/orders")
def all_orders(db: Session = Depends(get_db)):
    return [order_payload(order, include_admin_notes=True) for order in list_orders(db)]


@router.post("/orders", status_code=201)
def create_sales_order(
    form: AdminOrderWrite,
    db: Session = Depends(get_db),
    seller: User = Depends(require_role),
):
    order = create_order(
        db,
        buyer=require_buyer(db, form.buyer_id) if form.buyer_id else None,
        seller=seller,
        customer_name=form.customer_name,
        contact_number=form.contact_number,
        address=form.address,
        city=form.city,
        page=require_page_name(db, form.page_name_id),
        payment=require_payment_mode(db, form.payment_mode_id),
        delivery=require_delivery_mode(db, form.delivery_mode_id),
        municipality=form.municipality,
        notes="",
        admin_notes=form.admin_notes,
        assistance_fee_id=form.assistance_fee_id,
        discount_type_id=form.discount_type_id,
        item_lines=[(item.material_id, item.quantity) for item in form.items],
    )
    return order_payload(order, include_admin_notes=True)


@router.get("/orders/{order_id}")
def get_sales_order(order_id: int, db: Session = Depends(get_db)):
    return order_payload(saved_order(db, order_id), include_admin_notes=True)


@router.put("/orders/{order_id}")
def edit_sales_order(
    order_id: int,
    form: AdminOrderWrite,
    db: Session = Depends(get_db),
    seller: User = Depends(require_role),
):
    order = saved_order(db, order_id)
    saved = update_order(
        db,
        order,
        buyer=require_buyer(db, form.buyer_id) if form.buyer_id else None,
        seller=seller,
        customer_name=form.customer_name,
        contact_number=form.contact_number,
        address=form.address,
        city=form.city,
        page=require_page_name(db, form.page_name_id),
        payment=require_payment_mode(db, form.payment_mode_id),
        delivery=require_delivery_mode(db, form.delivery_mode_id),
        municipality=form.municipality,
        admin_notes=form.admin_notes,
        assistance_fee_id=form.assistance_fee_id,
        discount_type_id=form.discount_type_id,
        item_lines=[(item.material_id, item.quantity) for item in form.items],
    )
    return order_payload(saved, include_admin_notes=True)


@router.get("/orders/{order_id}/delivery-receipt.pdf")
def admin_delivery_receipt(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    filename = f"{order.order_number}-delivery-receipt.pdf"
    return pdf_download(filename, delivery_receipt_pdf(order, include_admin_notes=True))


@router.get("/orders/{order_id}/purchase-order.pdf")
def admin_purchase_order(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    filename = f"{order.order_number}-purchase-order.pdf"
    return pdf_download(filename, purchase_order_pdf(order))


@router.get("/orders/{order_id}/sales-order.pdf")
def admin_sales_order_pdf(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    filename = f"{order.order_number}-sales-order.pdf"
    return pdf_download(filename, sales_order_pdf(order, include_admin_notes=True))
