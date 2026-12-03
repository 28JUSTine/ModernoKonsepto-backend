"""Shade, warehouse, and internal code on each material.

Revision ID: 0011_product_shade_and_warehouse
Revises: 0010_quotations_balance_and_discount
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_product_shade_and_warehouse"
down_revision = "0010_quotations_balance_and_discount"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("materials", sa.Column("application", sa.String(length=20), nullable=False, server_default="indoor"))
    op.add_column("materials", sa.Column("subcategory", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("shade", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("warehouse", sa.String(length=40), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("internal_code", sa.String(length=160), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("dimensions", sa.String(length=160), nullable=False, server_default=""))
    op.add_column("materials", sa.Column("listed", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_index("ix_materials_internal_code", "materials", ["internal_code"])


def downgrade() -> None:
    op.drop_index("ix_materials_internal_code", table_name="materials")
    op.drop_column("materials", "listed")
    op.drop_column("materials", "dimensions")
    op.drop_column("materials", "internal_code")
    op.drop_column("materials", "warehouse")
    op.drop_column("materials", "shade")
    op.drop_column("materials", "subcategory")
    op.drop_column("materials", "application")
