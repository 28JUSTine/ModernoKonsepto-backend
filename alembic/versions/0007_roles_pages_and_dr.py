"""Add staff roles, page messenger locations, and optional order buyers.

Revision ID: 0007_roles_pages_and_dr
Revises: 0006_fees_location_reset
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_roles_pages_and_dr"
down_revision = "0006_fees_location_reset"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'super_admin' WHERE role = 'admin'")
    op.add_column("page_names", sa.Column("city", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("page_names", sa.Column("latitude", sa.Numeric(9, 6), nullable=True))
    op.add_column("page_names", sa.Column("longitude", sa.Numeric(9, 6), nullable=True))
    op.add_column("page_names", sa.Column("messenger_url", sa.String(length=300), nullable=False, server_default=""))
    with op.batch_alter_table("sales_orders") as batch:
        batch.alter_column("buyer_id", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE users SET role = 'admin' WHERE role = 'super_admin'")
    with op.batch_alter_table("sales_orders") as batch:
        batch.alter_column("buyer_id", existing_type=sa.Integer(), nullable=False)
    op.drop_column("page_names", "messenger_url")
    op.drop_column("page_names", "longitude")
    op.drop_column("page_names", "latitude")
    op.drop_column("page_names", "city")
