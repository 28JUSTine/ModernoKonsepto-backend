"""Keep admin notes separate from the notes the buyer wrote.

Revision ID: 0005_admin_notes
Revises: 0004_sales_order_form
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_admin_notes"
down_revision = "0004_sales_order_form"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.add_column(sa.Column("admin_notes", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.drop_column("admin_notes")
