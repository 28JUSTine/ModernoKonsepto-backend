"""Let a buyer place an order before the seller chooses a page name.

Revision ID: 0002_optional_page
Revises: 0001_initial
Create Date: 2026-11-25
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_optional_page"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.alter_column("page_name_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.alter_column("page_name_id", existing_type=sa.Integer(), nullable=False)
