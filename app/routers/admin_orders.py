"""Admin sales orders. Buyers are rejected by require_admin.

The seller picks the page name here. That name is stored on the order and printed on the delivery receipt.
"""

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..documents import (
    delivery_receipt_pdf,
    history_order_pdf,
    purchase_order_pdf,
    quotation_pdf,
    return_exchange_pdf,
    sales_order_pdf,
    updated_order_pdf,
    updated_receipt_pdf,
    updated_sales_order_pdf,
)
from ..access import grants_for
from ..order_history import (
    change_summary,
    history_payload,
    latest_revision,
    order_was_edited,
    latest_revision_event,
    latest_working,
    revision_view,
    record_event,
    require_open,
    save_revision,
    set_fulfillment,
    snapshot_from_order,
)
from ..reports import material_costs, revision_events
from ..terms import term_lines
from ..models import AssistanceFee, DeliveryFee, DeliveryMode, DiscountType, Material, PageName, PaymentMode, User
from ..ordering import (
    create_order,
    list_order_page,
    load_order,
    buyer_for_account,
    current_order_lines,
    latest_order_figures,
    order_payload,
    add_payment_update,
    add_return_payment,
    add_updated_payment,
    apply_paid_amount,
    require_delivery_mode,
    require_page_name,
    require_payment_mode,
    payments_after,
    payments_before,
    return_settlement,
    revised_bill,
    add_return_refund,
    update_order,
)
from ..paging import page_result
from ..security import require_role
from ..serialize import money

router = APIRouter(prefix="/api/admin", tags=["admin-orders"], dependencies=[Depends(require_role)])


class PaidWrite(BaseModel):
    paid_amount: Decimal | None = Field(default=None, ge=0)


class PaymentUpdateWrite(BaseModel):
    amount: Decimal = Field(gt=0)


class OrderItemWrite(BaseModel):
    material_id: int
    quantity: int = Field(ge=1)


class AdminOrderWrite(BaseModel):
    buyer_account: str = Field(min_length=3, max_length=255)
    customer_name: str = Field(min_length=2, max_length=120)
    contact_number: str = Field(min_length=7, max_length=30)
    address: str = Field(min_length=2, max_length=300)
    city: str = Field(min_length=2, max_length=80)
    page_name_id: int
    payment_mode_id: int
    delivery_mode_id: int
    municipality: str = Field(min_length=2, max_length=120)
    assistance_fee_id: int | None = None
    discount_type_id: int | None = None
    discount_scope: str = "order"
    manual_discount: Decimal = Field(default=Decimal("0.00"), ge=0)
    paid_amount: Decimal | None = Field(default=None, ge=0)
    admin_notes: str = Field(default="", max_length=2000)
    items: list[OrderItemWrite] = Field(min_length=1)

    @field_validator("discount_scope")
    @classmethod
    def scope_choice(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in {"materials", "delivery", "order"}:
            raise ValueError("Choose materials, delivery, or the whole order.")
        return cleaned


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


@router.get("/order-form")
def order_form_lookups(db: Session = Depends(get_db)):
    """Choices for the sales order form. Loaded only when that form is open."""
    buyers = db.scalars(select(User).where(User.role == "buyer").order_by(User.name)).all()
    materials = db.scalars(
        select(Material)
        .options(joinedload(Material.category))
        .where(Material.listed.is_(True))
        .order_by(Material.name, Material.shade)
    ).unique().all()
    pages = db.scalars(select(PageName).order_by(PageName.sort_order)).all()
    payments = db.scalars(select(PaymentMode).order_by(PaymentMode.sort_order)).all()
    deliveries = db.scalars(select(DeliveryMode).order_by(DeliveryMode.sort_order)).all()
    fees = db.scalars(select(DeliveryFee).order_by(DeliveryFee.municipality)).all()
    assistance = db.scalars(select(AssistanceFee).order_by(AssistanceFee.name)).all()
    discounts = db.scalars(select(DiscountType).order_by(DiscountType.name)).all()
    return {
        "buyers": [{"id": row.id, "name": row.name, "email": row.email, "phone": row.phone} for row in buyers],
        "materials": [
            {
                "id": row.id,
                "name": row.name,
                "slug": row.slug,
                "category": row.category.slug,
                "category_name": row.category.name,
                "subcategory": row.subcategory or "",
                "shade": row.shade or "",
                "warehouse": row.warehouse or "",
                "internal_code": row.internal_code or "",
                "selling_price": money(row.selling_price),
            }
            for row in materials
        ],
        "pages": [{"id": row.id, "name": row.name, "logo_url": row.logo_url or ""} for row in pages],
        "payments": [{"id": row.id, "name": row.name, "active": row.active} for row in payments],
        "deliveries": [{"id": row.id, "name": row.name} for row in deliveries],
        "fees": [{"id": row.id, "municipality": row.municipality, "fee": money(row.fee)} for row in fees],
        "assistance_fees": [{"id": row.id, "name": row.name, "fee": money(row.fee)} for row in assistance],
        "discounts": [
            {"id": row.id, "name": row.name, "kind": row.kind or "percent", "percent": money(row.percent), "amount": money(row.amount)}
            for row in discounts
        ],
    }


def save_fields(form: AdminOrderWrite) -> dict:
    return {
        "buyer_account": form.buyer_account,
        "customer_name": form.customer_name,
        "contact_number": form.contact_number,
        "address": form.address,
        "city": form.city,
        "municipality": form.municipality,
        "admin_notes": form.admin_notes,
        "assistance_fee_id": form.assistance_fee_id,
        "discount_type_id": form.discount_type_id,
        "discount_scope": form.discount_scope,
        "manual_discount": form.manual_discount,
        "paid_amount": form.paid_amount,
        "item_lines": [(item.material_id, item.quantity) for item in form.items],
    }


@router.get("/orders")
def all_orders(db: Session = Depends(get_db), page: int = Query(default=1, ge=1)):
    rows, total = list_order_page(db, page, kind="order")
    payloads = [order_payload(order, include_admin_notes=True) for order in rows]
    figures = latest_order_figures(db, rows)
    for payload in payloads:
        payload.update(figures.get(payload["id"], {}))
    return page_result(payloads, total, page)


@router.get("/quotations")
def all_quotations(db: Session = Depends(get_db), page: int = Query(default=1, ge=1)):
    rows, total = list_order_page(db, page, kind="quotation")
    return page_result([order_payload(order, include_admin_notes=True) for order in rows], total, page)


@router.post("/orders", status_code=201)
def create_sales_order(
    form: AdminOrderWrite,
    db: Session = Depends(get_db),
    seller: User = Depends(require_role),
):
    order = create_order(
        db,
        buyer=buyer_for_account(db, form.buyer_account),
        seller=seller,
        page=require_page_name(db, form.page_name_id),
        payment=require_payment_mode(db, form.payment_mode_id),
        delivery=require_delivery_mode(db, form.delivery_mode_id),
        notes="",
        kind="order",
        **save_fields(form),
    )
    record_event(db, order, "created", "Order created.", seller, snapshot_from_order(order))
    return order_payload(load_order(db, order.id), include_admin_notes=True)


@router.post("/quotations", status_code=201)
def create_quotation(
    form: AdminOrderWrite,
    db: Session = Depends(get_db),
    seller: User = Depends(require_role),
):
    order = create_order(
        db,
        buyer=buyer_for_account(db, form.buyer_account),
        seller=seller,
        page=require_page_name(db, form.page_name_id),
        payment=require_payment_mode(db, form.payment_mode_id),
        delivery=require_delivery_mode(db, form.delivery_mode_id),
        notes="",
        kind="quotation",
        **save_fields(form),
    )
    return order_payload(order, include_admin_notes=True)


def order_detail(db: Session, order) -> dict:
    payload = order_payload(order, include_admin_notes=True)
    payload["history"] = history_payload(db, order.id)
    payload["edited"] = order_was_edited(db, order.id)
    payload["working"] = latest_working(db, order)
    update_event = latest_revision_event(db, order, "update")
    return_event = latest_revision_event(db, order, "return")
    update_revision = revision_view(update_event)
    return_revision = revision_view(return_event)
    payload["update_revision"] = update_revision
    payload["return_revision"] = return_revision
    if update_revision:
        prior = payments_before(order, return_event.created_at) if return_event else None
        payload["update_bill"] = revised_bill(order, update_revision.get("items"), prior)
    else:
        payload["update_bill"] = None
    payload["return_bill"] = return_settlement(order, (return_revision or {}).get("items")) if return_revision else None
    return payload


@router.get("/orders/{order_id}")
def get_sales_order(order_id: int, db: Session = Depends(get_db)):
    return order_detail(db, saved_order(db, order_id))


@router.patch("/orders/{order_id}/balance")
def set_paid_amount(order_id: int, form: PaidWrite, db: Session = Depends(get_db)):
    """Record what was paid. The balance is the net total minus that amount."""
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    apply_paid_amount(order, form.paid_amount, order.payment_mode)
    order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return order_payload(load_order(db, order.id), include_admin_notes=True)


@router.post("/orders/{order_id}/payment-update")
def record_payment_update(
    order_id: int,
    form: PaymentUpdateWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_role),
):
    """Add a later payment. The original paid amount stays as it was saved."""
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    require_open(order)
    add_payment_update(db, order, form.amount)
    order.updated_at = datetime.now(timezone.utc)
    record_event(db, order, "payment", f"Payment update: PHP {form.amount}", user)
    return order_payload(load_order(db, order.id), include_admin_notes=True)


@router.post("/orders/{order_id}/updated-payment")
def record_updated_payment(
    order_id: int,
    form: PaymentUpdateWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_role),
):
    """Pay the balance left on the updated materials. The first paid amount stays as it was saved."""
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    require_open(order)
    revision = latest_revision(db, order, "update")
    if not revision:
        raise HTTPException(status_code=422, detail="Save an update before paying the updated materials.")
    add_updated_payment(db, order, revision.get("items"), form.amount)
    order.updated_at = datetime.now(timezone.utc)
    record_event(db, order, "payment", f"Payment update: PHP {form.amount}", user)
    return order_detail(db, saved_order(db, order.id))


@router.post("/orders/{order_id}/return-payment")
def record_return_payment(
    order_id: int,
    form: PaymentUpdateWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_role),
):
    """Pay the balance left on the return. The first paid amount stays as it was saved."""
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    require_open(order)
    revision = latest_revision(db, order, "return")
    if not revision:
        raise HTTPException(status_code=422, detail="Save a return before paying the return.")
    add_return_payment(db, order, revision.get("items"), form.amount)
    order.updated_at = datetime.now(timezone.utc)
    record_event(db, order, "payment", f"Payment update: PHP {form.amount}", user)
    return order_detail(db, saved_order(db, order.id))


@router.post("/orders/{order_id}/amount-returned")
def record_amount_returned(
    order_id: int,
    form: PaymentUpdateWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_role),
):
    """Record money given back on a return. The button stays until the amount to return is paid."""
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    require_open(order)
    revision = latest_revision(db, order, "return")
    if not revision:
        raise HTTPException(status_code=422, detail="Save a return before recording an amount returned.")
    add_return_refund(db, order, revision.get("items"), form.amount)
    order.updated_at = datetime.now(timezone.utc)
    record_event(db, order, "refund", f"Amount returned: PHP {form.amount}", user)
    return order_detail(db, saved_order(db, order.id))


class RevisionLine(BaseModel):
    material_id: int
    quantity: int = Field(ge=1)


class RevisionWrite(BaseModel):
    kind: str
    note: str = ""
    items: list[RevisionLine]
    address: str | None = None
    city: str | None = None
    municipality: str | None = None
    delivery_mode_id: int | None = None
    payment_mode_id: int | None = None


class FulfillmentWrite(BaseModel):
    fulfillment_status: str


@router.post("/orders/{order_id}/revision")
def save_order_revision(
    order_id: int,
    form: RevisionWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_role),
):
    """Save an update or a return. The first saved order stays as it is."""
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    if user.role != "super_admin":
        allowed = grants_for(db, user.role)
        needed = "orders.return" if form.kind == "return" else "orders.update"
        if needed not in allowed:
            raise HTTPException(status_code=403, detail="This is only available to that role.")
    save_revision(db, order, form.kind, form, user)
    return order_detail(db, load_order(db, order.id))


@router.patch("/orders/{order_id}/fulfillment")
def save_fulfillment(
    order_id: int,
    form: FulfillmentWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_role),
):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    require_open(order)
    if user.role != "super_admin":
        allowed = grants_for(db, user.role)
        needed = "orders.cancel" if form.fulfillment_status == "cancelled" else "orders.update"
        if needed not in allowed:
            raise HTTPException(status_code=403, detail="This is only available to that role.")
    set_fulfillment(db, order, form.fulfillment_status, user)
    return order_detail(db, load_order(db, order.id))


def edit_saved(order, form: AdminOrderWrite, db: Session, seller: User):
    return update_order(
        db,
        order,
        buyer=buyer_for_account(db, form.buyer_account),
        seller=seller,
        page=require_page_name(db, form.page_name_id),
        payment=require_payment_mode(db, form.payment_mode_id),
        delivery=require_delivery_mode(db, form.delivery_mode_id),
        **save_fields(form),
    )


@router.put("/orders/{order_id}")
def edit_sales_order(
    order_id: int,
    form: AdminOrderWrite,
    db: Session = Depends(get_db),
    seller: User = Depends(require_role),
):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    require_open(order)
    if order_was_edited(db, order.id):
        raise HTTPException(status_code=409, detail="This order has already been edited once.")
    if latest_revision(db, order, "update"):
        raise HTTPException(status_code=409, detail="This order has an update, so the original order can no longer be changed.")
    before = snapshot_from_order(order)
    updated = edit_saved(order, form, db, seller)
    after = snapshot_from_order(updated)
    record_event(db, updated, "edit", change_summary(before, after), seller)
    return order_detail(db, load_order(db, updated.id))


@router.get("/quotations/{order_id}")
def get_quotation(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind != "quotation":
        raise HTTPException(status_code=404, detail="Quotation not found.")
    return order_payload(order, include_admin_notes=True)


@router.put("/quotations/{order_id}")
def edit_quotation(
    order_id: int,
    form: AdminOrderWrite,
    db: Session = Depends(get_db),
    seller: User = Depends(require_role),
):
    order = saved_order(db, order_id)
    if order.kind != "quotation":
        raise HTTPException(status_code=404, detail="Quotation not found.")
    return order_payload(edit_saved(order, form, db, seller), include_admin_notes=True)


@router.get("/orders/{order_id}/delivery-receipt.pdf")
def admin_delivery_receipt(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="A quotation has no delivery receipt.")
    filename = f"{order.order_number}-delivery-receipt.pdf"
    return pdf_download(filename, delivery_receipt_pdf(order, include_admin_notes=True, terms=term_lines(db)))


@router.get("/orders/{order_id}/updated-receipt.pdf")
def admin_updated_receipt(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="A quotation has no receipt.")
    filename = f"{order.order_number}-updated-receipt.pdf"
    update_items = (latest_revision(db, order, "update") or {}).get("items") or []
    return_event = latest_revision_event(db, order, "return")
    earlier = payments_before(order, return_event.created_at) if return_event else None
    return pdf_download(filename, updated_receipt_pdf(order, update_items, include_admin_notes=True, terms=term_lines(db), include_payments=True, include_status=return_event is None, payments=earlier))


@router.get("/orders/{order_id}/updated-sales-order.pdf")
def admin_updated_sales_order(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="A quotation has no sales order.")
    filename = f"{order.order_number}-updated-sales-order.pdf"
    update_items = (latest_revision(db, order, "update") or {}).get("items") or []
    return_event = latest_revision_event(db, order, "return")
    earlier = payments_before(order, return_event.created_at) if return_event else None
    return pdf_download(filename, updated_sales_order_pdf(order, update_items, include_admin_notes=True, terms=term_lines(db), include_payments=True, include_status=return_event is None, payments=earlier))


@router.get("/orders/{order_id}/return-exchange.pdf")
def admin_return_exchange(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="A quotation has no receipt.")
    filename = f"{order.order_number}-return-exchange.pdf"
    update_items = (latest_revision(db, order, "update") or {}).get("items") or []
    return_event = latest_revision_event(db, order, "return")
    return_items = (return_event.snapshot.get("items") if return_event else None) or []
    earlier = payments_before(order, return_event.created_at) if return_event else None
    later = payments_after(order, return_event.created_at) if return_event else None
    return pdf_download(filename, return_exchange_pdf(order, update_items, return_items, include_admin_notes=True, terms=term_lines(db), earlier_payments=earlier, later_payments=later))


@router.get("/orders/{order_id}/purchase-order.pdf")
def admin_purchase_order(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="A quotation has no purchase order.")
    filename = f"{order.order_number}-purchase-order.pdf"
    events = revision_events(db, [order.id])
    lines = current_order_lines(order, events.get(order.id, []))
    costs = material_costs(db, {order.id: lines}, [order])
    return pdf_download(filename, purchase_order_pdf(order, terms=term_lines(db), lines=lines, costs=costs))


@router.get("/quotations/{order_id}/quotation.pdf")
def admin_quotation_pdf(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind != "quotation":
        raise HTTPException(status_code=404, detail="This document is only for a quotation.")
    filename = f"{order.order_number}-quotation.pdf"
    return pdf_download(filename, quotation_pdf(order, include_admin_notes=True, terms=term_lines(db)))


@router.get("/orders/{order_id}/sales-order.pdf")
def admin_sales_order_pdf(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="A quotation has no sales order.")
    filename = f"{order.order_number}-sales-order.pdf"
    return pdf_download(filename, sales_order_pdf(order, include_admin_notes=True, terms=term_lines(db)))


@router.get("/orders/{order_id}/updated-order.pdf")
def admin_updated_order(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    filename = f"{order.order_number}-updated-order.pdf"
    return pdf_download(filename, updated_order_pdf(order, latest_working(db, order), term_lines(db)))


@router.get("/orders/{order_id}/history-order.pdf")
def admin_history_order(order_id: int, db: Session = Depends(get_db)):
    order = saved_order(db, order_id)
    if order.kind == "quotation":
        raise HTTPException(status_code=404, detail="Order not found.")
    filename = f"{order.order_number}-history-order.pdf"
    return pdf_download(filename, history_order_pdf(order, history_payload(db, order.id), term_lines(db)))
