"""Payment status and a typed buyer account on each sales order.

Revision ID: 0009_payment_status_and_buyer_account
Revises: 0008_discount_amount_and_roles
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_payment_status_and_buyer_account"
down_revision = "0008_discount_amount_and_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sales_orders", sa.Column("buyer_account", sa.String(length=255), nullable=False, server_default=""))
    op.add_column("sales_orders", sa.Column("payment_status", sa.String(length=20), nullable=False, server_default="unpaid"))


def downgrade() -> None:
    op.drop_column("sales_orders", "payment_status")
    op.drop_column("sales_orders", "buyer_account")
