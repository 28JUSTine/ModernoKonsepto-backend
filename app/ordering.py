"""Create and read sales orders.

The selling price and the delivery fee are copied onto the order when it is saved.
A later price change does not rewrite an old order.
The seller chooses the page name. A buyer cannot set it.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .models import DeliveryFee, DeliveryMode, Material, PageName, PaymentMode, SalesOrder, SalesOrderItem, User
from .serialize import money


def load_order(db: Session, order_id: int) -> SalesOrder | None:
    query = (
        select(SalesOrder)
        .options(
            joinedload(SalesOrder.buyer),
            joinedload(SalesOrder.seller),
            joinedload(SalesOrder.page_name),
            joinedload(SalesOrder.payment_mode),
            joinedload(SalesOrder.delivery_mode),
            joinedload(SalesOrder.items).joinedload(SalesOrderItem.material),
        )
        .where(SalesOrder.id == order_id)
    )
    return db.scalar(query)


def list_orders(db: Session, buyer_id: int | None = None) -> list[SalesOrder]:
    query = (
        select(SalesOrder)
        .options(
            joinedload(SalesOrder.buyer),
            joinedload(SalesOrder.seller),
            joinedload(SalesOrder.page_name),
            joinedload(SalesOrder.payment_mode),
            joinedload(SalesOrder.delivery_mode),
            joinedload(SalesOrder.items).joinedload(SalesOrderItem.material),
        )
        .order_by(SalesOrder.id.desc())
    )
    if buyer_id is not None:
        query = query.where(SalesOrder.buyer_id == buyer_id)
    return db.scalars(query).unique().all()


def next_order_number(db: Session) -> str:
    year = date.today().year
    prefix = f"MK-{year}-"
    existing = db.scalars(select(SalesOrder.order_number).where(SalesOrder.order_number.startswith(prefix))).all()
    highest = 0
    for number in existing:
        tail = number[len(prefix):]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{prefix}{highest + 1:04d}"


def lookup_fee(db: Session, municipality: str) -> tuple[str, Decimal]:
    """Copy the municipality name and its current fee. A blank location has no fee."""
    name = municipality.strip()
    if not name:
        return "", Decimal("0.00")
    rows = db.scalars(select(DeliveryFee)).all()
    match = next((row for row in rows if row.municipality.casefold() == name.casefold()), None)
    if not match:
        raise HTTPException(status_code=422, detail="Choose a municipality from the delivery fee list.")
    return match.municipality, match.fee


def require_payment_mode(db: Session, mode_id: int) -> PaymentMode:
    mode = db.get(PaymentMode, mode_id)
    if not mode or not mode.active:
        raise HTTPException(status_code=422, detail="Choose a payment mode.")
    return mode


def require_delivery_mode(db: Session, mode_id: int) -> DeliveryMode:
    mode = db.get(DeliveryMode, mode_id)
    if not mode:
        raise HTTPException(status_code=422, detail="Choose a delivery mode.")
    return mode


def require_page_name(db: Session, page_id: int) -> PageName:
    page = db.get(PageName, page_id)
    if not page:
        raise HTTPException(status_code=422, detail="Choose the page this sale belongs to.")
    return page


def require_buyer(db: Session, buyer_id: int) -> User:
    buyer = db.get(User, buyer_id)
    if not buyer or buyer.role != "buyer":
        raise HTTPException(status_code=422, detail="Choose a buyer account.")
    return buyer


def material_by_slug(db: Session, slug: str) -> Material:
    material = db.scalar(select(Material).where(Material.slug == slug))
    if not material:
        raise HTTPException(status_code=422, detail="That material was not found.")
    return material


def line_items(db: Session, lines: list[tuple[int, int]]) -> list[SalesOrderItem]:
    """One row per material. If the same material is listed twice, the quantities are added."""
    combined: dict[int, int] = {}
    for material_id, quantity in lines:
        if quantity < 1:
            raise HTTPException(status_code=422, detail="Quantity must be at least 1.")
        combined[material_id] = combined.get(material_id, 0) + quantity
    if not combined:
        raise HTTPException(status_code=422, detail="Add at least one material.")

    items = []
    for material_id, quantity in combined.items():
        material = db.get(Material, material_id)
        if not material:
            raise HTTPException(status_code=422, detail="One of the materials no longer exists.")
        items.append(
            SalesOrderItem(
                material_id=material.id,
                quantity=quantity,
                unit_price=material.selling_price,
            )
        )
    return items


def replace_items(db: Session, order: SalesOrder, items: list[SalesOrderItem]) -> None:
    for existing in list(order.items):
        db.delete(existing)
    db.flush()
    for item in items:
        item.order = order
        db.add(item)


def goods_total(order: SalesOrder) -> Decimal:
    total = Decimal("0.00")
    for item in order.items:
        total += Decimal(item.quantity) * Decimal(item.unit_price)
    return total.quantize(Decimal("0.01"))


def order_total(order: SalesOrder) -> Decimal:
    return (goods_total(order) + Decimal(order.delivery_fee)).quantize(Decimal("0.01"))


def order_payload(order: SalesOrder) -> dict:
    goods = goods_total(order)
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "created_at": order.created_at.isoformat(),
        "buyer": {
            "id": order.buyer.id,
            "name": order.buyer.name,
            "email": order.buyer.email,
            "phone": order.buyer.phone,
        },
        "seller_name": order.seller.name if order.seller else None,
        "page_name": order.page_name.name if order.page_name else None,
        "page_name_id": order.page_name_id,
        "customer_name": order.customer_name or order.buyer.name,
        "address": order.address,
        "payment_mode": {
            "id": order.payment_mode.id,
            "name": order.payment_mode.name,
            "details": order.payment_mode.details,
        },
        "delivery_mode": None
        if order.delivery_mode is None
        else {
            "id": order.delivery_mode.id,
            "name": order.delivery_mode.name,
        },
        "municipality": order.municipality,
        "delivery_fee": money(order.delivery_fee),
        "notes": order.notes,
        "items": [
            {
                "material_id": item.material_id,
                "name": item.material.name,
                "quantity": item.quantity,
                "unit_price": money(item.unit_price),
                "line_total": money(Decimal(item.quantity) * Decimal(item.unit_price)),
            }
            for item in order.items
        ],
        "goods_total": money(goods),
        "total": money(order_total(order)),
    }


def create_order(
    db: Session,
    *,
    buyer: User,
    seller: User | None,
    page: PageName | None,
    payment: PaymentMode,
    delivery: DeliveryMode | None,
    municipality: str,
    notes: str,
    item_lines: list[tuple[int, int]],
    customer_name: str = "",
    address: str = "",
) -> SalesOrder:
    if delivery is None:
        place, fee = "", Decimal("0.00")
    else:
        place, fee = lookup_fee(db, municipality)
    order = SalesOrder(
        order_number=next_order_number(db),
        buyer_id=buyer.id,
        seller_id=seller.id if seller else None,
        page_name_id=page.id if page else None,
        payment_mode_id=payment.id,
        delivery_mode_id=delivery.id if delivery else None,
        customer_name=customer_name.strip(),
        address=address.strip(),
        municipality=place,
        delivery_fee=fee,
        notes=notes.strip(),
        status="new",
    )
    db.add(order)
    db.flush()
    for item in line_items(db, item_lines):
        item.order = order
        db.add(item)
    db.commit()
    return load_order(db, order.id)


def update_order(
    db: Session,
    order: SalesOrder,
    *,
    buyer: User,
    seller: User,
    page: PageName,
    payment: PaymentMode,
    delivery: DeliveryMode,
    municipality: str,
    notes: str,
    item_lines: list[tuple[int, int]],
) -> SalesOrder:
    place, fee = lookup_fee(db, municipality)
    order.buyer_id = buyer.id
    order.seller_id = seller.id
    order.page_name_id = page.id
    order.payment_mode_id = payment.id
    order.delivery_mode_id = delivery.id
    order.municipality = place
    order.delivery_fee = fee
    order.notes = notes.strip()
    order.updated_at = datetime.now(timezone.utc)
    replace_items(db, order, line_items(db, item_lines))
    db.commit()
    return load_order(db, order.id)
