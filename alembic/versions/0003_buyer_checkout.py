"""Store the customer name and address from checkout.

A buyer no longer chooses a delivery mode, so that column can be empty
until an admin fills it in.

Revision ID: 0003_buyer_checkout
Revises: 0002_optional_page
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_buyer_checkout"
down_revision = "0002_optional_page"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.alter_column("delivery_mode_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("customer_name", sa.String(length=120), nullable=False, server_default=""))
        batch.add_column(sa.Column("address", sa.String(length=300), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.drop_column("address")
        batch.drop_column("customer_name")
        batch.alter_column("delivery_mode_id", existing_type=sa.Integer(), nullable=False)
