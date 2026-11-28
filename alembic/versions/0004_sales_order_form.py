"""Store the sales order client, delivery date, and second material choice.

Revision ID: 0004_sales_order_form
Revises: 0003_buyer_checkout
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_sales_order_form"
down_revision = "0003_buyer_checkout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.add_column(sa.Column("first_name", sa.String(length=80), nullable=False, server_default=""))
        batch.add_column(sa.Column("last_name", sa.String(length=80), nullable=False, server_default=""))
        batch.add_column(sa.Column("middle_initial", sa.String(length=10), nullable=False, server_default=""))
        batch.add_column(sa.Column("contact_number", sa.String(length=30), nullable=False, server_default=""))
        batch.add_column(sa.Column("contact_number_2", sa.String(length=30), nullable=False, server_default=""))
        batch.add_column(sa.Column("city", sa.String(length=80), nullable=False, server_default=""))
        batch.add_column(sa.Column("province", sa.String(length=80), nullable=False, server_default=""))
        batch.add_column(sa.Column("delivery_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("needs_assistance", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("assistance_fee", sa.Numeric(12, 2), nullable=False, server_default="0"))
        batch.add_column(sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False, server_default="0"))
    with op.batch_alter_table("sales_order_items") as batch:
        batch.add_column(sa.Column("alternate_material_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_order_item_alternate_material",
            "materials",
            ["alternate_material_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("sales_order_items") as batch:
        batch.drop_constraint("fk_order_item_alternate_material", type_="foreignkey")
        batch.drop_column("alternate_material_id")
    with op.batch_alter_table("sales_orders") as batch:
        batch.drop_column("discount_amount")
        batch.drop_column("assistance_fee")
        batch.drop_column("needs_assistance")
        batch.drop_column("delivery_date")
        batch.drop_column("province")
        batch.drop_column("city")
        batch.drop_column("contact_number_2")
        batch.drop_column("contact_number")
        batch.drop_column("middle_initial")
        batch.drop_column("last_name")
        batch.drop_column("first_name")
