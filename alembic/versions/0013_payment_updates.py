"""Later payments that do not change the original paid amount.

Revision ID: 0013_payment_updates
Revises: 0012_paid_amount
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0013_payment_updates"
down_revision = "0012_paid_amount"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sales_order_id", sa.Integer(), sa.ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_order_payments_sales_order_id", "order_payments", ["sales_order_id"])


def downgrade() -> None:
    op.drop_index("ix_order_payments_sales_order_id", table_name="order_payments")
    op.drop_table("order_payments")
