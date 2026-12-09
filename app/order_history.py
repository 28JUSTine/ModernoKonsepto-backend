"""A log of what changed on a DR, and the revision that does not rewrite the original."""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import DeliveryMode, Material, OrderEvent, PaymentMode, SalesOrder, User
from .ordering import material_label
from .serialize import money

REVISION_KINDS = {"update", "return"}
FULFILLMENT = {"ongoing", "complete", "cancelled"}


def actor_fields(user: User | None) -> tuple[int | None, str]:
    if user is None:
        return None, ""
    return user.id, user.name


def snapshot_from_order(order: SalesOrder) -> dict:
    """The saved order, used when no update or return has been added yet."""
    return {
        "items": [
            {
                "material_id": item.material_id,
                "name": material_label(item.material),
                "quantity": item.quantity,
                "unit_price": money(item.unit_price),
                "warehouse": item.material.warehouse or "",
                "internal_code": item.material.internal_code or "",
            }
            for item in order.items
        ],
        "address": order.address or "",
        "city": order.city or "",
        "province": order.province or "",
        "municipality": order.municipality or "",
        "delivery_mode_id": order.delivery_mode_id,
        "delivery_mode_name": order.delivery_mode.name if order.delivery_mode else "",
        "payment_mode_id": order.payment_mode_id,
        "payment_mode_name": order.payment_mode.name if order.payment_mode else "",
        "note": "",
    }


def _events(db: Session, order_id: int) -> list[OrderEvent]:
    return list(
        db.scalars(
            select(OrderEvent)
            .where(OrderEvent.sales_order_id == order_id)
            .order_by(OrderEvent.created_at, OrderEvent.id)
        ).all()
    )


def latest_working(db: Session, order: SalesOrder) -> dict:
    """The latest update or return. The original order row is left as it was saved."""
    events = _events(db, order.id)
    for event in reversed(events):
        if event.kind in REVISION_KINDS and event.snapshot:
            return event.snapshot
    return snapshot_from_order(order)


def history_payload(db: Session, order_id: int) -> list[dict]:
    rows = []
    for event in _events(db, order_id):
        rows.append({
            "id": event.id,
            "kind": event.kind,
            "summary": event.summary or "",
            "created_at": event.created_at.isoformat() if event.created_at else "",
            "actor_name": event.actor_name or "",
        })
    return rows


def record_event(
    db: Session,
    order: SalesOrder,
    kind: str,
    summary: str,
    user: User | None,
    snapshot: dict | None = None,
) -> None:
    actor_id, actor_name = actor_fields(user)
    db.add(
        OrderEvent(
            sales_order_id=order.id,
            kind=kind,
            summary=summary.strip(),
            snapshot=snapshot,
            created_at=datetime.now(timezone.utc),
            actor_id=actor_id,
            actor_name=actor_name,
        )
    )
    db.commit()


def require_open(order: SalesOrder) -> None:
    if order.closed:
        raise HTTPException(status_code=409, detail="This DR is closed.")


def item_lines(snapshot: dict) -> str:
    parts = []
    for item in snapshot.get("items") or []:
        parts.append(f"{item.get('name')} x {item.get('quantity')}")
    return ", ".join(parts) or "No materials"


def change_summary(before: dict, after: dict) -> str:
    """Plain lines for the history list. Unchanged fields are left out."""
    lines = []
    labels = [
        ("address", "Address"),
        ("city", "City"),
        ("municipality", "Municipality"),
        ("delivery_mode_name", "Delivery"),
        ("payment_mode_name", "Payment method"),
    ]
    for key, label in labels:
        old = before.get(key) or ""
        new = after.get(key) or ""
        if old != new:
            lines.append(f"{label}: {old or 'blank'} to {new or 'blank'}")
    old_items = item_lines(before)
    new_items = item_lines(after)
    if old_items != new_items:
        lines.append(f"Materials: {old_items} to {new_items}")
    return "\n".join(lines) or "Saved with no visible change."


def _price_for(order: SalesOrder, working: dict, material: Material) -> str:
    for item in order.items:
        if item.material_id == material.id:
            return money(item.unit_price)
    for item in working.get("items") or []:
        if item.get("material_id") == material.id and item.get("unit_price") is not None:
            return item["unit_price"]
    return money(material.selling_price)


def build_snapshot(db: Session, order: SalesOrder, form) -> dict:
    """The revision the staff typed. Prices already on the DR are kept."""
    working = latest_working(db, order)
    items = []
    seen = set()
    for line in form.items:
        if line.material_id in seen:
            raise HTTPException(status_code=422, detail="Each material can be on the update only once.")
        seen.add(line.material_id)
        material = db.get(Material, line.material_id)
        if material is None:
            raise HTTPException(status_code=422, detail="Choose a material from the list.")
        if line.quantity < 1:
            raise HTTPException(status_code=422, detail="Enter a quantity of 1 or more.")
        items.append({
            "material_id": material.id,
            "name": material_label(material),
            "quantity": line.quantity,
            "unit_price": _price_for(order, working, material),
            "warehouse": material.warehouse or "",
            "internal_code": material.internal_code or "",
        })
    if not items:
        raise HTTPException(status_code=422, detail="Add at least one material.")

    delivery_name = working.get("delivery_mode_name") or ""
    delivery_id = working.get("delivery_mode_id")
    if form.delivery_mode_id is not None:
        delivery = db.get(DeliveryMode, form.delivery_mode_id)
        if delivery is None:
            raise HTTPException(status_code=422, detail="Choose a delivery mode from the list.")
        delivery_name = delivery.name
        delivery_id = delivery.id

    payment_name = working.get("payment_mode_name") or ""
    payment_id = working.get("payment_mode_id")
    if form.payment_mode_id is not None:
        payment = db.get(PaymentMode, form.payment_mode_id)
        if payment is None:
            raise HTTPException(status_code=422, detail="Choose a payment method from the list.")
        payment_name = payment.name
        payment_id = payment.id

    return {
        "items": items,
        "address": form.address.strip() if form.address is not None else (working.get("address") or ""),
        "city": form.city.strip() if form.city is not None else (working.get("city") or ""),
        "province": working.get("province") or "",
        "municipality": form.municipality.strip() if form.municipality is not None else (working.get("municipality") or ""),
        "delivery_mode_id": delivery_id,
        "delivery_mode_name": delivery_name,
        "payment_mode_id": payment_id,
        "payment_mode_name": payment_name,
        "note": (form.note or "").strip(),
    }


def save_revision(db: Session, order: SalesOrder, kind: str, form, user: User) -> None:
    require_open(order)
    if kind not in REVISION_KINDS:
        raise HTTPException(status_code=422, detail="Choose an update or a return.")
    before = latest_working(db, order)
    snapshot = build_snapshot(db, order, form)
    summary = change_summary(before, snapshot)
    if snapshot["note"]:
        summary = f"{snapshot['note']}\n{summary}"
    record_event(db, order, kind, summary, user, snapshot)


def set_fulfillment(db: Session, order: SalesOrder, status: str, user: User) -> None:
    if status not in FULFILLMENT:
        raise HTTPException(status_code=422, detail="Choose Ongoing, Complete, or Cancelled.")
    previous = order.fulfillment_status or "ongoing"
    order.fulfillment_status = status
    order.closed = status == "cancelled"
    order.updated_at = datetime.now(timezone.utc)
    label = {"ongoing": "Ongoing", "complete": "Complete", "cancelled": "Cancelled"}
    record_event(
        db,
        order,
        "cancel" if status == "cancelled" else "status",
        f"Status: {label.get(previous, previous)} to {label[status]}",
        user,
    )
