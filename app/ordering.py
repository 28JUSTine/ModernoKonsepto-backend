"""Create and read sales orders.

The selling price and the delivery fee are copied onto the order when it is saved.
A later price change does not rewrite an old order.
A buyer can choose the page. An admin still chooses it on the admin form.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from .paging import PAGE_SIZE, clean_page
from .models import (
    AssistanceFee,
    DeliveryFee,
    DeliveryMode,
    DiscountType,
    Material,
    OrderEvent,
    OrderPayment,
    OrderRefund,
    PageName,
    PaymentMode,
    SalesOrder,
    SalesOrderItem,
    User,
)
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
            joinedload(SalesOrder.items).joinedload(SalesOrderItem.alternate_material),
            joinedload(SalesOrder.payments),
            joinedload(SalesOrder.refunds),
        )
        .where(SalesOrder.id == order_id)
    )
    return db.scalar(query)


def _order_options():
    return (
        joinedload(SalesOrder.buyer),
        joinedload(SalesOrder.seller),
        joinedload(SalesOrder.page_name),
        joinedload(SalesOrder.payment_mode),
        joinedload(SalesOrder.delivery_mode),
        joinedload(SalesOrder.items).joinedload(SalesOrderItem.material),
        joinedload(SalesOrder.items).joinedload(SalesOrderItem.alternate_material),
        joinedload(SalesOrder.payments),
        joinedload(SalesOrder.refunds),
    )


def list_orders(db: Session, buyer_id: int | None = None, kind: str = "order") -> list[SalesOrder]:
    query = select(SalesOrder).options(*_order_options()).order_by(SalesOrder.id.desc())
    query = query.where(SalesOrder.kind == kind)
    if buyer_id is not None:
        query = query.where(SalesOrder.buyer_id == buyer_id)
    return db.scalars(query).unique().all()


def list_order_page(db: Session, page: int, buyer_id: int | None = None, kind: str = "order") -> tuple[list[SalesOrder], int]:
    """Load one page of orders. Older pages stay unread until they are opened."""
    page = clean_page(page)
    count_query = select(func.count()).select_from(SalesOrder).where(SalesOrder.kind == kind)
    id_query = select(SalesOrder.id).where(SalesOrder.kind == kind).order_by(SalesOrder.id.desc())
    if buyer_id is not None:
        count_query = count_query.where(SalesOrder.buyer_id == buyer_id)
        id_query = id_query.where(SalesOrder.buyer_id == buyer_id)
    total = db.scalar(count_query) or 0
    ids = db.scalars(id_query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
    if not ids:
        return [], total
    rows = db.scalars(select(SalesOrder).options(*_order_options()).where(SalesOrder.id.in_(ids))).unique().all()
    rows.sort(key=lambda order: order.id, reverse=True)
    return rows, total


def next_order_number(db: Session, prefix: str = "XIST") -> str:
    existing = db.scalars(select(SalesOrder.order_number).where(SalesOrder.order_number.startswith(prefix))).all()
    highest = 0
    for number in existing:
        tail = number[len(prefix):]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{prefix}{highest + 1:08d}"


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


def lookup_assistance(db: Session, fee_id: int | None) -> tuple[int | None, Decimal]:
    """Copy the chosen assistance charge. No choice means there is no assistance fee."""
    if not fee_id:
        return None, Decimal("0.00")
    row = db.get(AssistanceFee, fee_id)
    if not row:
        raise HTTPException(status_code=422, detail="Choose an assistance fee from the list.")
    return row.id, Decimal(row.fee)


def discount_base(order: SalesOrder, scope: str) -> Decimal:
    goods = goods_total(order)
    delivery = Decimal(order.delivery_fee)
    assistance = Decimal(order.assistance_fee)
    if scope == "materials":
        return goods
    if scope == "delivery":
        return delivery
    return goods + delivery + assistance


def apply_discount(
    db: Session,
    order: SalesOrder,
    discount_type_id: int | None,
    scope: str = "order",
    manual_amount: Decimal = Decimal("0.00"),
) -> None:
    """Take the chosen discount off materials, the delivery fee, or the whole order."""
    if scope not in {"materials", "delivery", "order"}:
        raise HTTPException(status_code=422, detail="Choose where the discount applies.")
    base = discount_base(order, scope)
    if not discount_type_id:
        order.discount_type_id = None
        order.discount_name = ""
        order.discount_percent = Decimal("0.00")
        amount = Decimal("0.00")
    else:
        row = db.get(DiscountType, discount_type_id)
        if not row:
            raise HTTPException(status_code=422, detail="Choose a discount from the list.")
        if row.kind == "amount":
            percent = Decimal("0.00")
            amount = min(Decimal(row.amount), base).quantize(Decimal("0.01"))
        else:
            percent = Decimal(row.percent)
            amount = (base * percent / Decimal("100")).quantize(Decimal("0.01"))
        order.discount_type_id = row.id
        order.discount_name = row.name
        order.discount_percent = percent
    typed = Decimal(manual_amount or 0).quantize(Decimal("0.01"))
    if typed < 0:
        raise HTTPException(status_code=422, detail="The discount amount cannot be negative.")
    remaining = base - amount
    if remaining < 0:
        remaining = Decimal("0.00")
    typed = min(typed, remaining).quantize(Decimal("0.01"))
    if typed > 0 and not order.discount_name:
        order.discount_name = "Discount"
    order.discount_scope = scope
    order.manual_discount = typed
    order.discount_amount = (amount + typed).quantize(Decimal("0.01"))


def payment_status_for(balance: Decimal | None, net: Decimal) -> str:
    """Blank or zero is paid. The same amount as the net total is not paid. Any other amount is partial."""
    if balance is None or Decimal(balance) == 0:
        return "paid"
    owed = Decimal(balance).quantize(Decimal("0.01"))
    if owed == net.quantize(Decimal("0.01")):
        return "unpaid"
    return "partial"


def cash_on_delivery(payment: PaymentMode | None) -> bool:
    return bool(payment and payment.name.strip().casefold() == "cash on delivery")


def payment_updates_total(order: SalesOrder) -> Decimal:
    total = sum((Decimal(row.amount) for row in order.payments), Decimal("0.00"))
    return total.quantize(Decimal("0.01"))


def payments_before(order: SalesOrder, moment) -> list:
    """Payments saved before a later return. A payment with no time stays with the earlier bill."""
    chosen = []
    for row in order.payments:
        if moment is None or row.created_at is None or row.created_at < moment:
            chosen.append(row)
    return chosen


def payments_after(order: SalesOrder, moment) -> list:
    """Payments saved once the return was already the latest order."""
    if moment is None:
        return []
    return [row for row in order.payments if row.created_at is not None and row.created_at >= moment]


def starting_balance(order: SalesOrder, payment: PaymentMode | None = None) -> Decimal | None:
    """What was left after the original paid amount, before any later payment."""
    net = order_total(order)
    mode = payment or order.payment_mode
    if order.paid_amount is None:
        return net if cash_on_delivery(mode) else None
    remaining = (net - Decimal(order.paid_amount)).quantize(Decimal("0.01"))
    if remaining == 0:
        return None
    return remaining


def settle_balance(order: SalesOrder, payment: PaymentMode | None = None) -> None:
    """The balance left is the original remainder minus later payments."""
    net = order_total(order)
    base = starting_balance(order, payment)
    added = payment_updates_total(order)
    if base is None:
        if added > 0:
            raise HTTPException(status_code=422, detail="This order is already paid, so a payment update does not apply.")
        order.balance = None
    else:
        if added > base:
            raise HTTPException(status_code=422, detail="The payment updates are more than the balance left.")
        remaining = (base - added).quantize(Decimal("0.01"))
        order.balance = None if remaining == 0 else remaining
    order.payment_status = payment_status_for(order.balance, net)


def apply_paid_amount(order: SalesOrder, paid_amount: Decimal | None, payment: PaymentMode) -> None:
    """The original paid amount. A blank amount follows the payment method. Later payments stay separate."""
    net = order_total(order)
    if paid_amount is None:
        order.paid_amount = None
    else:
        paid = Decimal(paid_amount).quantize(Decimal("0.01"))
        if paid == 0:
            paid = Decimal("0.00")
        if paid < 0:
            raise HTTPException(status_code=422, detail="Enter the paid amount as a number, or leave it blank.")
        if paid > net:
            raise HTTPException(status_code=422, detail="The paid amount cannot be more than the net total.")
        order.paid_amount = paid
    settle_balance(order, payment)


def add_payment_update(db: Session, order: SalesOrder, amount: Decimal) -> None:
    """Add a later payment. The original paid amount is left as it was first saved."""
    if order.payment_status != "partial":
        raise HTTPException(status_code=422, detail="Record a payment update only when the order is partially paid.")
    paid = Decimal(amount).quantize(Decimal("0.01"))
    if paid <= 0:
        raise HTTPException(status_code=422, detail="Enter the amount received.")
    owed = Decimal("0.00") if order.balance is None else Decimal(order.balance)
    if paid > owed:
        raise HTTPException(status_code=422, detail="The update cannot be more than the balance left.")
    update = OrderPayment(amount=paid, created_at=datetime.now(timezone.utc))
    order.payments.append(update)
    db.add(update)
    settle_balance(order)


def add_updated_payment(db: Session, order: SalesOrder, items: list[dict] | None, amount: Decimal) -> None:
    """A later payment toward the updated materials. The first paid amount stays as it was saved."""
    bill = revised_bill(order, items)
    owed = Decimal("0.00") if bill["balance"] is None else Decimal(str(bill["balance"]))
    if owed <= 0:
        raise HTTPException(status_code=422, detail="The updated materials have no balance left.")
    paid = Decimal(amount).quantize(Decimal("0.01"))
    if paid <= 0:
        raise HTTPException(status_code=422, detail="Enter the amount received.")
    if paid > owed:
        raise HTTPException(status_code=422, detail="The payment cannot be more than the balance left on the updated materials.")
    update = OrderPayment(amount=paid, created_at=datetime.now(timezone.utc))
    order.payments.append(update)
    db.add(update)


def add_return_payment(db: Session, order: SalesOrder, items: list[dict] | None, amount: Decimal) -> None:
    """A later payment toward the return. The first paid amount stays as it was saved."""
    settlement = return_settlement(order, items)
    if settlement["buyer_paid"]:
        owed = Decimal("0.00") if settlement["balance_to_pay"] is None else Decimal(str(settlement["balance_to_pay"]))
    else:
        owed = Decimal("0.00") if settlement["balance"] is None else Decimal(str(settlement["balance"]))
    if owed <= 0:
        raise HTTPException(status_code=422, detail="The return has no balance left.")
    paid = Decimal(amount).quantize(Decimal("0.01"))
    if paid <= 0:
        raise HTTPException(status_code=422, detail="Enter the amount received.")
    if paid > owed:
        raise HTTPException(status_code=422, detail="The payment cannot be more than the balance left on the return.")
    update = OrderPayment(amount=paid, created_at=datetime.now(timezone.utc))
    order.payments.append(update)
    db.add(update)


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


def buyer_for_account(db: Session, account: str) -> User | None:
    """Link a typed email to a buyer when that account exists. A new email stays unlinked."""
    email = account.strip().lower()
    if "@" not in email:
        return None
    return db.scalar(select(User).where(func.lower(User.email) == email, User.role == "buyer"))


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


def line_items(db: Session, lines: list[tuple]) -> list[SalesOrderItem]:
    """One row per material. If the same material is listed twice, the quantities are added."""
    combined: dict[int, tuple[int, int | None]] = {}
    for row in lines:
        material_id = row[0]
        quantity = row[1]
        alternate_id = row[2] if len(row) > 2 else None
        if quantity < 1:
            raise HTTPException(status_code=422, detail="Quantity must be at least 1.")
        if alternate_id == material_id:
            raise HTTPException(status_code=422, detail="The second material has to be different from the first.")
        previous = combined.get(material_id)
        if previous is None:
            combined[material_id] = (quantity, alternate_id)
        else:
            combined[material_id] = (previous[0] + quantity, previous[1] or alternate_id)
    if not combined:
        raise HTTPException(status_code=422, detail="Add at least one material.")

    items = []
    for material_id, (quantity, alternate_id) in combined.items():
        material = db.get(Material, material_id)
        if not material:
            raise HTTPException(status_code=422, detail="One of the materials no longer exists.")
        if alternate_id is not None and db.get(Material, alternate_id) is None:
            raise HTTPException(status_code=422, detail="The second material was not found.")
        items.append(
            SalesOrderItem(
                material_id=material.id,
                alternate_material_id=alternate_id,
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
    total = goods_total(order)
    total += Decimal(order.delivery_fee)
    total += Decimal(order.assistance_fee)
    total -= Decimal(order.discount_amount)
    if total < 0:
        total = Decimal("0.00")
    return total.quantize(Decimal("0.01"))


def revised_bill(order: SalesOrder, items: list[dict] | None, payments=None) -> dict:
    """The same fees and payments, with the items total taken from these lines."""
    goods = Decimal("0.00")
    for item in items or []:
        goods += Decimal(str(item.get("quantity") or 0)) * Decimal(str(item.get("unit_price") or 0))
    goods = goods.quantize(Decimal("0.01"))
    assistance = Decimal(order.assistance_fee)
    delivery = Decimal(order.delivery_fee)
    room = goods + assistance + delivery
    discount = min(Decimal(order.discount_amount), room).quantize(Decimal("0.01"))
    net = (room - discount).quantize(Decimal("0.01"))
    if net < 0:
        net = Decimal("0.00")
    paid = None if order.paid_amount is None else Decimal(order.paid_amount)
    if paid is None:
        base = net if cash_on_delivery(order.payment_mode) else None
    else:
        remaining = (net - paid).quantize(Decimal("0.01"))
        base = None if remaining <= 0 else remaining
    if payments is None:
        added = payment_updates_total(order)
    else:
        added = sum((Decimal(row.amount) for row in payments), Decimal("0.00")).quantize(Decimal("0.01"))
    if base is None or added >= base:
        balance = None
    else:
        balance = (base - added).quantize(Decimal("0.01"))
    return {
        "assistance_fee": money(assistance),
        "goods_total": money(goods),
        "delivery_fee": money(delivery),
        "discount_amount": money(discount),
        "total": money(net),
        "paid_amount": None if paid is None else money(paid),
        "balance": None if balance is None else money(balance),
        "payment_status": payment_status_for(balance, net),
    }


def refunds_total(order: SalesOrder) -> Decimal:
    total = sum((Decimal(row.amount) for row in order.refunds), Decimal("0.00"))
    return total.quantize(Decimal("0.01"))


def _event_moment(event) -> datetime:
    moment = event.created_at or datetime.min
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def _original_item_rows(order: SalesOrder) -> list[dict]:
    return [
        {
            "material_id": item.material_id,
            "quantity": item.quantity,
            "unit_price": money(item.unit_price),
        }
        for item in order.items
    ]


def saved_item_rows(order: SalesOrder) -> list[dict]:
    """The original lines, with the names and staff fields a report or document prints."""
    return [
        {
            "material_id": item.material_id,
            "name": material_label(item.material),
            "quantity": item.quantity,
            "unit_price": money(item.unit_price),
            "warehouse": item.material.warehouse or "",
            "internal_code": item.material.internal_code or "",
        }
        for item in order.items
    ]


def lines_before_latest_return(order: SalesOrder) -> list[dict]:
    """The materials already on the DR before the latest return or exchange."""
    events = [
        event
        for event in order.events
        if event.kind in ("update", "return") and event.snapshot
    ]
    events.sort(key=lambda event: (_event_moment(event), event.id))
    before = None
    baseline = None
    for event in events:
        if event.kind == "return":
            baseline = before if before is not None else _original_item_rows(order)
        before = event.snapshot.get("items") or []
    if baseline is None:
        return _original_item_rows(order)
    return baseline


def _same_money(left, right) -> bool:
    return Decimal(str(left or 0)).quantize(Decimal("0.01")) == Decimal(str(right or 0)).quantize(Decimal("0.01"))


def items_after_same_exchange(previous: list[dict], items: list[dict] | None) -> list[dict]:
    """A new line with the same price and quantity replaces the one already paid.

    The net total stays the same, so that line is not charged a second time.
    A cheaper or more expensive line stays, and the bill follows the new total.
    """
    rows = list(items or [])
    known = {row.get("material_id") for row in previous or []}
    added = [row for row in rows if row.get("material_id") not in known]
    if not added:
        return rows
    used = set()
    drop = set()
    for new_line in added:
        for kept in rows:
            material_id = kept.get("material_id")
            if material_id not in known or material_id in used:
                continue
            if int(kept.get("quantity") or 0) != int(new_line.get("quantity") or 0):
                continue
            if not _same_money(kept.get("unit_price"), new_line.get("unit_price")):
                continue
            drop.add(material_id)
            used.add(material_id)
            break
    if not drop:
        return rows
    return [row for row in rows if row.get("material_id") not in drop]


def current_order_lines(order: SalesOrder, events: list) -> list[dict]:
    """The materials on the latest bill. A return wins, then an update, then the original lines."""
    ordered = sorted(
        (event for event in events if event.kind in ("update", "return") and event.snapshot),
        key=lambda event: (_event_moment(event), event.id),
    )
    update_items = None
    return_items = None
    before = None
    baseline = None
    for event in ordered:
        items = event.snapshot.get("items") or []
        if event.kind == "return":
            baseline = before if before is not None else _original_item_rows(order)
            return_items = items
        else:
            update_items = items
        before = items
    if return_items is not None:
        previous = baseline if baseline is not None else _original_item_rows(order)
        return items_after_same_exchange(previous, return_items)
    if update_items is not None:
        return list(update_items)
    return saved_item_rows(order)


def return_document_lines(order: SalesOrder, update_items: list[dict] | None, return_items: list[dict] | None) -> list[dict]:
    """The latest return list, with a removed line still shown at quantity 0."""
    counted = items_after_same_exchange(lines_before_latest_return(order), return_items)
    baseline = update_items if update_items else saved_item_rows(order)
    seen = {row.get("material_id") for row in counted}
    shown = list(counted)
    for earlier in baseline:
        if earlier.get("material_id") not in seen:
            shown.append({**earlier, "quantity": 0})
    return shown


def return_settlement(order: SalesOrder, items: list[dict] | None) -> dict:
    """What is left to pay, or to give back, from the latest materials."""
    counted = items_after_same_exchange(lines_before_latest_return(order), items)
    bill = revised_bill(order, counted)
    net = Decimal(str(bill["total"]))
    original = Decimal("0.00") if order.paid_amount is None else Decimal(order.paid_amount)
    updates = payment_updates_total(order)
    total_paid = (original + updates).quantize(Decimal("0.01"))
    returned = refunds_total(order)
    # Money already given back is not still available to cover a higher total.
    credit = (total_paid - returned).quantize(Decimal("0.01"))
    if credit < 0:
        credit = Decimal("0.00")
    if total_paid > 0 and net > credit:
        still_owed = (net - credit).quantize(Decimal("0.01"))
        amount_to_return = Decimal("0.00")
    else:
        still_owed = Decimal("0.00")
        difference = (total_paid - net).quantize(Decimal("0.01"))
        amount_to_return = difference if difference > 0 else Decimal("0.00")
    left = (amount_to_return - returned).quantize(Decimal("0.01"))
    if amount_to_return == 0 or left <= 0:
        status = "paid"
        left_value = None
    elif returned == 0:
        status = "unpaid"
        left_value = left
    else:
        status = "partial"
        left_value = left
    refunds = sorted(order.refunds, key=lambda row: (row.created_at or row.id, row.id))
    return {
        **bill,
        "buyer_paid": total_paid > 0,
        "payment_updates_total": money(updates),
        "total_paid": money(total_paid),
        "amount_to_return": money(amount_to_return),
        "amount_returned": money(returned),
        "return_balance": None if left_value is None else money(left_value),
        "return_status": status,
        "payment_status": (
            payment_status_for(still_owed if still_owed > 0 else None, net)
            if total_paid > 0
            else bill["payment_status"]
        ),
        "balance_to_pay": money(still_owed) if still_owed > 0 else None,
        "refunds": [
            {"id": row.id, "amount": money(row.amount), "paid_on": row.created_at.isoformat() if row.created_at else ""}
            for row in refunds
        ],
    }


def add_return_refund(db: Session, order: SalesOrder, items: list[dict] | None, amount: Decimal) -> None:
    """Record money given back. It cannot be more than the amount still to return."""
    settlement = return_settlement(order, items)
    if not settlement["buyer_paid"]:
        raise HTTPException(status_code=422, detail="The buyer has not paid, so there is nothing to return.")
    owed = Decimal("0.00") if settlement["return_balance"] is None else Decimal(str(settlement["return_balance"]))
    if settlement["return_status"] == "paid" or owed <= 0:
        raise HTTPException(status_code=422, detail="There is no amount left to return.")
    paid = Decimal(amount).quantize(Decimal("0.01"))
    if paid <= 0:
        raise HTTPException(status_code=422, detail="Enter the amount returned.")
    if paid > owed:
        raise HTTPException(status_code=422, detail="The amount returned cannot be more than the amount left to return.")
    refund = OrderRefund(amount=paid, created_at=datetime.now(timezone.utc))
    order.refunds.append(refund)
    db.add(refund)


def material_label(material) -> str:
    shade = (material.shade or "").strip()
    if shade:
        return f"{material.name} — {shade}"
    return material.name


def _item_payload(item, include_staff: bool) -> dict:
    payload = {
        "material_id": item.material_id,
        "name": material_label(item.material),
        "alternate_name": material_label(item.alternate_material) if item.alternate_material else None,
        "quantity": item.quantity,
        "unit_price": money(item.unit_price),
        "line_total": money(Decimal(item.quantity) * Decimal(item.unit_price)),
    }
    if include_staff:
        payload["warehouse"] = item.material.warehouse or ""
        payload["internal_code"] = item.material.internal_code or ""
    return payload


def _money_received(order: SalesOrder):
    """The original paid amount plus later payments. Blank stays blank until money is received."""
    updates = payment_updates_total(order)
    if order.paid_amount is None and updates == 0:
        return None
    base = Decimal("0.00") if order.paid_amount is None else Decimal(order.paid_amount)
    return money((base + updates).quantize(Decimal("0.01")))


def latest_order_figures(db: Session, orders: list[SalesOrder]) -> dict[int, dict]:
    """List columns follow the return when one exists, otherwise the updated materials."""
    if not orders:
        return {}
    ids = [order.id for order in orders]
    events = db.scalars(
        select(OrderEvent)
        .where(OrderEvent.sales_order_id.in_(ids), OrderEvent.kind.in_(("update", "return")))
        .order_by(OrderEvent.created_at, OrderEvent.id)
    ).all()
    grouped: dict[int, list] = {}
    for event in events:
        grouped.setdefault(event.sales_order_id, []).append(event)
    figures = {}
    for order in orders:
        latest = _figures_from_revisions(order, grouped.get(order.id, []))
        if latest is not None:
            figures[order.id] = latest
    return figures


def _figures_from_revisions(order: SalesOrder, events: list) -> dict | None:
    update = None
    returned = None
    for event in events:
        if not event.snapshot:
            continue
        if event.kind == "update":
            update = event
        elif event.kind == "return":
            returned = event
    if returned is not None:
        bill = return_settlement(order, returned.snapshot.get("items"))
        give_back = Decimal(str(bill["amount_to_return"])) > 0
        if give_back:
            balance = bill["return_balance"]
            status = bill["return_status"]
        elif bill["balance_to_pay"] is not None:
            balance = bill["balance_to_pay"]
            status = bill["payment_status"]
        else:
            balance = bill["balance"]
            status = bill["payment_status"]
        paid = bill["total_paid"] if bill["buyer_paid"] else bill["paid_amount"]
        return {
            "total": bill["total"],
            "paid_amount": paid,
            "balance": balance,
            "payment_status": status,
        }
    if update is None:
        return None
    bill = revised_bill(order, update.snapshot.get("items"))
    return {
        "total": bill["total"],
        "paid_amount": _money_received(order),
        "balance": bill["balance"],
        "payment_status": bill["payment_status"],
    }


def order_payload(order: SalesOrder, include_admin_notes: bool = False) -> dict:
    goods = goods_total(order)
    payload = {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "fulfillment_status": order.fulfillment_status or "ongoing",
        "closed": bool(order.closed),
        "created_at": order.created_at.isoformat(),
        "buyer": None
        if order.buyer is None
        else {
            "id": order.buyer.id,
            "name": order.buyer.name,
            "email": order.buyer.email,
            "phone": order.buyer.phone,
        },
        "seller_name": order.seller.name if order.seller else None,
        "page_name": order.page_name.name if order.page_name else None,
        "page_logo": order.page_name.logo_url if order.page_name and order.page_name.logo_url else None,
        "page_name_id": order.page_name_id,
        "customer_name": order.customer_name or (order.buyer.name if order.buyer else ""),
        "kind": order.kind or "order",
        "buyer_account": order.buyer_account or (order.buyer.email if order.buyer else ""),
        "payment_status": order.payment_status or "unpaid",
        "paid_amount": None if order.paid_amount is None else money(order.paid_amount),
        "balance": None if order.balance is None else money(order.balance),
        "payment_updates": [
            {"id": row.id, "amount": money(row.amount), "paid_on": row.created_at.isoformat() if row.created_at else ""}
            for row in sorted(order.payments, key=lambda row: row.created_at or datetime.min.replace(tzinfo=timezone.utc))
        ],
        "discount_scope": order.discount_scope or "order",
        "manual_discount": money(order.manual_discount),
        "first_name": order.first_name,
        "last_name": order.last_name,
        "middle_initial": order.middle_initial,
        "contact_number": order.contact_number,
        "contact_number_2": order.contact_number_2,
        "address": order.address,
        "city": order.city,
        "province": order.province,
        "delivery_date": order.delivery_date.isoformat() if order.delivery_date else None,
        "needs_assistance": order.needs_assistance,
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
        "assistance_fee_id": order.assistance_fee_id,
        "assistance_fee": money(order.assistance_fee),
        "discount_type_id": order.discount_type_id,
        "discount_name": order.discount_name,
        "discount_percent": money(order.discount_percent),
        "discount_amount": money(order.discount_amount),
        "notes": order.notes,
        "items": [
            _item_payload(item, include_staff=include_admin_notes)
            for item in order.items
        ],
        "goods_total": money(goods),
        "total": money(order_total(order)),
    }
    if include_admin_notes:
        payload["admin_notes"] = order.admin_notes
    return payload


def joined_name(first_name: str, middle_initial: str, last_name: str) -> str:
    parts = [first_name.strip(), middle_initial.strip(), last_name.strip()]
    return " ".join(part for part in parts if part)


def create_order(
    db: Session,
    *,
    buyer: User | None,
    seller: User | None,
    page: PageName | None,
    payment: PaymentMode,
    delivery: DeliveryMode | None,
    municipality: str,
    notes: str,
    item_lines: list[tuple],
    customer_name: str = "",
    address: str = "",
    first_name: str = "",
    last_name: str = "",
    middle_initial: str = "",
    contact_number: str = "",
    contact_number_2: str = "",
    city: str = "",
    province: str = "",
    delivery_date: date | None = None,
    needs_assistance: bool = False,
    admin_notes: str = "",
    assistance_fee_id: int | None = None,
    discount_type_id: int | None = None,
    buyer_account: str = "",
    paid_amount: Decimal | None = None,
    discount_scope: str = "order",
    manual_discount: Decimal = Decimal("0.00"),
    kind: str = "order",
) -> SalesOrder:
    place, fee = lookup_fee(db, municipality)
    chosen_assistance, assistance_amount = lookup_assistance(db, assistance_fee_id)
    written_name = customer_name.strip() or joined_name(first_name, middle_initial, last_name)
    prefix = "QTN" if kind == "quotation" else "XIST"
    order = SalesOrder(
        order_number=next_order_number(db, prefix),
        kind="quotation" if kind == "quotation" else "order",
        buyer_id=buyer.id if buyer else None,
        seller_id=seller.id if seller else None,
        page_name_id=page.id if page else None,
        payment_mode_id=payment.id,
        payment_mode=payment,
        delivery_mode_id=delivery.id if delivery else None,
        customer_name=written_name[:120],
        buyer_account=buyer_account.strip()[:255],
        payment_status="unpaid",
        first_name=first_name.strip(),
        last_name=last_name.strip(),
        middle_initial=middle_initial.strip(),
        contact_number=contact_number.strip(),
        contact_number_2=contact_number_2.strip(),
        address=address.strip(),
        city=city.strip(),
        province=province.strip(),
        municipality=place,
        delivery_date=delivery_date,
        needs_assistance=needs_assistance or assistance_amount > 0,
        delivery_fee=fee,
        assistance_fee_id=chosen_assistance,
        assistance_fee=assistance_amount,
        discount_amount=Decimal("0.00"),
        notes=notes.strip(),
        admin_notes=admin_notes.strip(),
        status="new",
        fulfillment_status="ongoing",
        closed=False,
    )
    db.add(order)
    db.flush()
    for item in line_items(db, item_lines):
        item.order = order
        db.add(item)
    db.flush()
    apply_discount(db, order, discount_type_id, discount_scope, manual_discount)
    apply_paid_amount(order, paid_amount, payment)
    db.commit()
    return load_order(db, order.id)


def update_order(
    db: Session,
    order: SalesOrder,
    *,
    buyer: User | None,
    seller: User,
    page: PageName,
    payment: PaymentMode,
    delivery: DeliveryMode,
    municipality: str,
    admin_notes: str,
    item_lines: list[tuple],
    assistance_fee_id: int | None = None,
    discount_type_id: int | None = None,
    customer_name: str = "",
    contact_number: str = "",
    address: str = "",
    city: str = "",
    buyer_account: str = "",
    paid_amount: Decimal | None = None,
    discount_scope: str = "order",
    manual_discount: Decimal = Decimal("0.00"),
) -> SalesOrder:
    place, fee = lookup_fee(db, municipality)
    chosen_assistance, assistance_amount = lookup_assistance(db, assistance_fee_id)
    order.buyer_id = buyer.id if buyer else None
    order.seller_id = seller.id
    order.customer_name = customer_name.strip() or order.customer_name
    order.contact_number = contact_number.strip()
    order.address = address.strip()
    order.city = city.strip()
    order.buyer_account = buyer_account.strip()[:255]
    order.page_name_id = page.id
    order.payment_mode_id = payment.id
    order.payment_mode = payment
    order.delivery_mode_id = delivery.id
    order.municipality = place
    order.delivery_fee = fee
    order.assistance_fee_id = chosen_assistance
    order.assistance_fee = assistance_amount
    order.needs_assistance = assistance_amount > 0
    # The buyer's notes stay as they were written.
    order.admin_notes = admin_notes.strip()
    order.updated_at = datetime.now(timezone.utc)
    replace_items(db, order, line_items(db, item_lines))
    db.flush()
    db.expire(order, ["items"])
    apply_discount(db, order, discount_type_id, discount_scope, manual_discount)
    apply_paid_amount(order, paid_amount, payment)
    db.commit()
    return load_order(db, order.id)
