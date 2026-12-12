"""Database tables for accounts, the catalog, and sales.

The public catalog still shows the same product fields as before.
`cost` and stock quantity stay on the material and are only returned
from admin routes.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # A slug from access_roles. Signup always uses buyer.
    role: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(30))
    birth_date: Mapped[date] = mapped_column(Date)
    location: Mapped[str] = mapped_column(String(160), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sessions: Mapped[list["SessionToken"]] = relationship(back_populates="user")


class SessionToken(Base):
    """Random login token. The raw token lives in an httpOnly cookie; only its hash is stored."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="sessions")


class PasswordReset(Base):
    """A 4-digit code emailed when someone asks to reset a password. Only the hash is stored."""

    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(80))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    short_name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    swatch: Mapped[list] = mapped_column(JSON, default=list)
    image: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sort_order: Mapped[int] = mapped_column(default=0)

    materials: Mapped[list["Material"]] = relationship(back_populates="category")
    subcategories: Mapped[list["Subcategory"]] = relationship(back_populates="category")


class Subcategory(Base):
    """A group under one main category, such as Boards under Wall."""

    __tablename__ = "subcategories"
    __table_args__ = (UniqueConstraint("category_id", "name", name="uq_category_subcategory"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(default=0)

    category: Mapped[Category] = relationship(back_populates="subcategories")
    subgroups: Mapped[list["Subgroup"]] = relationship(back_populates="subcategory")


class Subgroup(Base):
    """A further group under a subcategory, such as Shallow Groove under WPC Fluted Panels.

    Some subcategories, such as SPC Flooring, have materials directly and no further group.
    """

    __tablename__ = "subgroups"
    __table_args__ = (UniqueConstraint("subcategory_id", "name", name="uq_subcategory_subgroup"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subcategory_id: Mapped[int] = mapped_column(ForeignKey("subcategories.id"), index=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(default=0)

    subcategory: Mapped[Subcategory] = relationship(back_populates="subgroups")


class Material(Base):
    """A catalog item. `price_label` is the text buyers already see, such as '₱631.35 / panel'."""

    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    features: Mapped[list] = mapped_column(JSON, default=list)
    accessories: Mapped[list] = mapped_column(JSON, default=list)
    profile_url: Mapped[str] = mapped_column(String(300), default="")
    specs: Mapped[dict] = mapped_column(JSON, default=dict)
    price_label: Mapped[str] = mapped_column(String(160))
    selling_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    # What the item costs the business. Never included in public product responses.
    cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    stock_quantity: Mapped[int | None] = mapped_column(nullable=True)
    # indoor, outdoor, or both. A shade sold for either use is stored once.
    application: Mapped[str] = mapped_column(String(20), default="indoor")
    subcategory: Mapped[str] = mapped_column(String(120), default="")
    shade: Mapped[str] = mapped_column(String(120), default="")
    warehouse: Mapped[str] = mapped_column(String(40), default="")
    internal_code: Mapped[str] = mapped_column(String(160), default="", index=True)
    dimensions: Mapped[str] = mapped_column(String(160), default="")
    # Older rows that are still on a sales order stay in the database, but they leave the catalog.
    listed: Mapped[bool] = mapped_column(Boolean, default=True)
    colors: Mapped[list] = mapped_column(JSON, default=list)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    image: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sort_order: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    category: Mapped[Category] = relationship(back_populates="materials")


class DeliveryFee(Base):
    """Fee for one municipality. Starts empty; admins add rates when they have them."""

    __tablename__ = "delivery_fees"

    id: Mapped[int] = mapped_column(primary_key=True)
    municipality: Mapped[str] = mapped_column(String(120), unique=True)
    fee: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AssistanceFee(Base):
    """A named assistance charge an admin can add. The amount is copied onto the order."""

    __tablename__ = "assistance_fees"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    fee: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class DiscountType(Base):
    """A named discount. Percent comes off the whole order. Amount is a fixed peso value, such as a gift card."""

    __tablename__ = "discount_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="percent")
    percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PaymentMode(Base):
    __tablename__ = "payment_modes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # Placeholder instructions until the real GCash, bank, or card details are pasted in.
    details: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(default=0)


class PageName(Base):
    """Which shop page a sale is credited to: Inno Woods, Ayos Bahay, Moderno, or Luxe Ceiling."""

    __tablename__ = "page_names"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    city: Mapped[str] = mapped_column(String(120), default="")
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(9, 6), nullable=True)
    messenger_url: Mapped[str] = mapped_column(String(300), default="")
    logo_url: Mapped[str] = mapped_column(String(300), default="")
    sort_order: Mapped[int] = mapped_column(default=0)


class DeliveryMode(Base):
    __tablename__ = "delivery_modes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    sort_order: Mapped[int] = mapped_column(default=0)


class SalesOrder(Base):
    """A sale. The sales order role types the customer and the materials."""

    __tablename__ = "sales_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(40), unique=True)
    buyer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    seller_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    page_name_id: Mapped[int | None] = mapped_column(ForeignKey("page_names.id"), nullable=True)
    payment_mode_id: Mapped[int] = mapped_column(ForeignKey("payment_modes.id"))
    delivery_mode_id: Mapped[int | None] = mapped_column(ForeignKey("delivery_modes.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(120), default="")
    # The email typed on the order. It may belong to a buyer account, or it may not.
    buyer_account: Mapped[str] = mapped_column(String(255), default="")
    # order or quotation. A quotation is not a sale and has no receipt.
    kind: Mapped[str] = mapped_column(String(20), default="order")
    # paid, partial, or unpaid. This follows the balance, it is not chosen on its own.
    payment_status: Mapped[str] = mapped_column(String(20), default="unpaid")
    # Money already received. Blank uses the payment method: cash on delivery starts unpaid.
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # What is still owed. Blank or zero means paid. The same amount as the net total means not paid.
    balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    # materials, delivery, or order. The discount is taken from this part only.
    discount_scope: Mapped[str] = mapped_column(String(20), default="order")
    manual_discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    first_name: Mapped[str] = mapped_column(String(80), default="")
    last_name: Mapped[str] = mapped_column(String(80), default="")
    middle_initial: Mapped[str] = mapped_column(String(10), default="")
    contact_number: Mapped[str] = mapped_column(String(30), default="")
    contact_number_2: Mapped[str] = mapped_column(String(30), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    province: Mapped[str] = mapped_column(String(80), default="")
    municipality: Mapped[str] = mapped_column(String(120), default="")
    delivery_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    needs_assistance: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    assistance_fee_id: Mapped[int | None] = mapped_column(nullable=True)
    assistance_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    discount_type_id: Mapped[int | None] = mapped_column(nullable=True)
    discount_name: Mapped[str] = mapped_column(String(80), default="")
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    # Older orders may still have a buyer note. New screens and printouts leave it off.
    notes: Mapped[str] = mapped_column(Text, default="")
    # Written by an admin. Buyers do not receive this, and it is left off their receipt.
    admin_notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="new")
    # Ongoing, complete, or cancelled. Separate from paid, partial, and not paid.
    fulfillment_status: Mapped[str] = mapped_column(String(20), default="ongoing")
    # A cancelled DR is closed and cannot be edited.
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    buyer: Mapped[User | None] = relationship(foreign_keys=[buyer_id])
    seller: Mapped[User | None] = relationship(foreign_keys=[seller_id])
    page_name: Mapped[PageName | None] = relationship()
    payment_mode: Mapped[PaymentMode] = relationship()
    delivery_mode: Mapped[DeliveryMode | None] = relationship()
    items: Mapped[list["SalesOrderItem"]] = relationship(back_populates="order")
    payments: Mapped[list["OrderPayment"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    refunds: Mapped[list["OrderRefund"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    events: Mapped[list["OrderEvent"]] = relationship(back_populates="order", cascade="all, delete-orphan")


class OrderPayment(Base):
    """Money received after the original paid amount. The original amount stays as it was."""

    __tablename__ = "order_payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    order: Mapped[SalesOrder] = relationship(back_populates="payments")


class OrderRefund(Base):
    """Money given back to the buyer after a return, once they had already paid."""

    __tablename__ = "order_refunds"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    order: Mapped[SalesOrder] = relationship(back_populates="refunds")


class SalesOrderItem(Base):
    __tablename__ = "sales_order_items"
    __table_args__ = (UniqueConstraint("sales_order_id", "material_id", name="uq_order_material"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    alternate_material_id: Mapped[int | None] = mapped_column(ForeignKey("materials.id"), nullable=True)
    quantity: Mapped[int] = mapped_column()
    # Selling price copied onto the line so later price edits do not rewrite old orders.
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    order: Mapped[SalesOrder] = relationship(back_populates="items")
    material: Mapped[Material] = relationship(foreign_keys=[material_id])
    alternate_material: Mapped[Material | None] = relationship(foreign_keys=[alternate_material_id])


class OrderEvent(Base):
    """One saved change on a DR: an edit, an update, a return, a payment, or a status change."""

    __tablename__ = "order_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    sales_order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(120), default="")

    order: Mapped[SalesOrder] = relationship(back_populates="events")


class DocumentSetting(Base):
    """The terms printed on sales documents. Reports leave them off."""

    __tablename__ = "document_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    terms: Mapped[str] = mapped_column(Text, default="")


class StoreLocation(Base):
    """A shop on the public store locator. Staff can add, change, and remove these."""

    __tablename__ = "store_locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    branch_label: Mapped[str] = mapped_column(String(80), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    city: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    hours: Mapped[str] = mapped_column(String(160), default="")
    map_url: Mapped[str] = mapped_column(String(300), default="")
    map_query: Mapped[str] = mapped_column(String(160), default="")
    sort_order: Mapped[int] = mapped_column(default=0)


class PortfolioProject(Base):
    """A finished job shown on the portfolio page."""

    __tablename__ = "portfolio_projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(120), default="")
    sector: Mapped[str] = mapped_column(String(80), default="")
    year: Mapped[str] = mapped_column(String(10), default="")
    image_url: Mapped[str] = mapped_column(String(300), default="")
    sort_order: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    materials: Mapped[list["PortfolioMaterial"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class PortfolioMaterial(Base):
    """A catalog material used on a portfolio project. Accessories come from that material."""

    __tablename__ = "portfolio_materials"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("portfolio_projects.id", ondelete="CASCADE"), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)

    project: Mapped[PortfolioProject] = relationship(back_populates="materials")
    material: Mapped[Material] = relationship()


class AccessRole(Base):
    """A job such as sales order, and whether its tasks can be changed."""

    __tablename__ = "access_roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # Locked roles keep their tasks. Built-in roles can be edited, but not deleted.
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    built_in: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(default=0)

    grants: Mapped[list["AccessGrant"]] = relationship(back_populates="role", cascade="all, delete-orphan")


class AccessGrant(Base):
    """One task a role is allowed to do, such as orders.view."""

    __tablename__ = "access_grants"
    __table_args__ = (UniqueConstraint("role_id", "permission", name="uq_role_permission"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey("access_roles.id", ondelete="CASCADE"), index=True)
    permission: Mapped[str] = mapped_column(String(40))

    role: Mapped[AccessRole] = relationship(back_populates="grants")


class AccessTask(Base):
    """One action a role can be given. Built-in actions stay because the site checks their keys."""

    __tablename__ = "access_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(40), unique=True)
    label: Mapped[str] = mapped_column(String(80))
    built_in: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(default=0)
