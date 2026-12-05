"""Accessories and the profile drawing on a material.

Revision ID: 0014_product_details
Revises: 0013_payment_updates
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0014_product_details"
down_revision = "0013_payment_updates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("materials", sa.Column("accessories", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("materials", sa.Column("profile_url", sa.String(length=300), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("materials", "profile_url")
    op.drop_column("materials", "accessories")
