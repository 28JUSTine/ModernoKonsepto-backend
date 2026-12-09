"""Money given back after a return.

Revision ID: 0016_return_refunds
Revises: 0015_order_progress
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0016_return_refunds"
down_revision = "0015_order_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sales_order_id", sa.Integer(), sa.ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_order_refunds_sales_order_id", "order_refunds", ["sales_order_id"])


def downgrade() -> None:
    op.drop_index("ix_order_refunds_sales_order_id", table_name="order_refunds")
    op.drop_table("order_refunds")
