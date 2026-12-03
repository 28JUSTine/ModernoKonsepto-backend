"""Paid amount on each order. The balance is what remains after it.

Revision ID: 0012_paid_amount
Revises: 0011_product_shade_and_warehouse
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0012_paid_amount"
down_revision = "0011_product_shade_and_warehouse"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sales_orders", sa.Column("paid_amount", sa.Numeric(12, 2), nullable=True))
    # Keep the balance already stored. The paid amount is the net total minus that balance.
    op.execute(
        """
        UPDATE sales_orders
        SET paid_amount = MAX(0, ROUND((
            SELECT COALESCE(SUM(quantity * unit_price), 0)
            FROM sales_order_items
            WHERE sales_order_id = sales_orders.id
        ) + delivery_fee + assistance_fee - discount_amount - COALESCE(balance, 0), 2))
        """
    )


def downgrade() -> None:
    op.drop_column("sales_orders", "paid_amount")
