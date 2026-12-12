"""A log of what changed on a DR, and the revision that does not rewrite the original."""

from datetime import datetime, timezone
from decimal import Decimal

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


def latest_revision_event(db: Session, order: SalesOrder, kind: str):
    """The newest saved update or return, including when it was saved."""
    for event in reversed(_events(db, order.id)):
        if event.kind == kind and event.snapshot:
            return event
    return None


def latest_revision(db: Session, order: SalesOrder, kind: str) -> dict | None:
    """The newest update, or the newest return. The other kind is left out."""
    event = latest_revision_event(db, order, kind)
    if event is None:
        return None
    return event.snapshot


def revision_view(event) -> dict | None:
    """A copy of the saved revision, with the time it was saved. The stored snapshot is left as it is."""
    if event is None or not event.snapshot:
        return None
    body = dict(event.snapshot)
    body["saved_at"] = event.created_at.isoformat() if event.created_at else ""
    return body


def order_was_edited(db: Session, order_id: int) -> bool:
    """Edit rewrites the original order, so it can be used only once."""
    return any(event.kind == "edit" for event in _events(db, order_id))


def history_payload(db: Session, order_id: int) -> list[dict]:
    """Newest change first, so the log and the history print read the same way."""
    rows = []
    for event in reversed(_events(db, order_id)):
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


def php(value) -> str:
    number = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    return f"PHP {number:,.2f}"


def price_gap(compared_with: str, earlier, later) -> str:
    """How much a later price sits above or below an earlier one."""
    difference = (Decimal(str(later or 0)) - Decimal(str(earlier or 0))).quantize(Decimal("0.01"))
    if difference == 0:
        return ""
    direction = "higher" if difference > 0 else "lower"
    return f"{php(abs(difference))} {direction} than {compared_with}"


def _indexed(items) -> dict:
    rows = {}
    for item in items or []:
        rows[item.get("material_id")] = item
    return rows


def material_change_lines(before_items, after_items) -> list[str]:
    """One line per quantity or price change, including a higher or lower quote."""
    before = _indexed(before_items)
    after = _indexed(after_items)
    lines = []
    reduced = []
    for material_id, item in before.items():
        current = after.get(material_id)
        if current is None:
            lines.append(f"Returned {item.get('name')} x {item.get('quantity')} at {php(item.get('unit_price'))}")
            reduced.append(item)
            continue
        quantity_changed = current.get("quantity") != item.get("quantity")
        price_changed = str(current.get("unit_price")) != str(item.get("unit_price"))
        if not quantity_changed and not price_changed:
            continue
        lines.append(
            f"{item.get('name')}: quantity {item.get('quantity')} to {current.get('quantity')}, "
            f"unit price {php(current.get('unit_price'))}"
        )
        if current.get("quantity", 0) < item.get("quantity", 0):
            reduced.append(item)
        gap = price_gap(item.get("name") or "the original", item.get("unit_price"), current.get("unit_price"))
        if gap:
            lines.append(gap)
    for material_id, item in after.items():
        if material_id in before:
            continue
        quote = f"Exchange: {item.get('name')} x {item.get('quantity')} at {php(item.get('unit_price'))}"
        gaps = [
            price_gap(source.get("name") or "the returned material", source.get("unit_price"), item.get("unit_price"))
            for source in reduced
        ]
        gaps = [gap for gap in gaps if gap]
        if gaps:
            quote = f"{quote}. {'. '.join(gaps)}"
        lines.append(quote)
    return lines


def line_price_quote(before_items, after_items, item) -> str:
    """The higher or lower amount for one latest line, when its price differs."""
    before = _indexed(before_items)
    after = _indexed(after_items)
    earlier = before.get(item.get("material_id"))
    if earlier:
        return price_gap(earlier.get("name") or "the original", earlier.get("unit_price"), item.get("unit_price"))
    reduced = []
    for material_id, source in before.items():
        current = after.get(material_id)
        if current is None or current.get("quantity", 0) < source.get("quantity", 0):
            reduced.append(source)
    gaps = [
        price_gap(source.get("name") or "the returned material", source.get("unit_price"), item.get("unit_price"))
        for source in reduced
    ]
    return ". ".join(gap for gap in gaps if gap)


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
    lines.extend(material_change_lines(before.get("items"), after.get("items")))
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
    if kind == "update" and (order.fulfillment_status or "ongoing") == "complete":
        raise HTTPException(status_code=409, detail="This order is complete, so it cannot be updated. A return can still be saved.")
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
