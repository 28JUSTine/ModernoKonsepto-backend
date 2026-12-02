"""Quotations, a typed discount, and a balance that sets the payment status.

Revision ID: 0010_quotations_balance_and_discount
Revises: 0009_payment_status_and_buyer_account
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_quotations_balance_and_discount"
down_revision = "0009_payment_status_and_buyer_account"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sales_orders", sa.Column("kind", sa.String(length=20), nullable=False, server_default="order"))
    op.add_column("sales_orders", sa.Column("balance", sa.Numeric(precision=12, scale=2), nullable=True))
    op.add_column("sales_orders", sa.Column("discount_scope", sa.String(length=20), nullable=False, server_default="order"))
    op.add_column("sales_orders", sa.Column("manual_discount", sa.Numeric(precision=12, scale=2), nullable=False, server_default="0"))
    # Keep the status the orders already have. A blank balance would look paid.
    op.execute(
        """
        UPDATE sales_orders
        SET balance = CASE
            WHEN payment_status = 'paid' THEN 0
            ELSE (
                COALESCE((
                    SELECT SUM(quantity * unit_price)
                    FROM sales_order_items
                    WHERE sales_order_id = sales_orders.id
                ), 0)
                + delivery_fee
                + assistance_fee
                - discount_amount
            )
        END
        """
    )


def downgrade() -> None:
    op.drop_column("sales_orders", "manual_discount")
    op.drop_column("sales_orders", "discount_scope")
    op.drop_column("sales_orders", "balance")
    op.drop_column("sales_orders", "kind")
