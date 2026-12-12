"""Subcategories under the main categories, and editable role actions.

Revision ID: 0018_subcategories_and_tasks
Revises: 0017_page_logo
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0018_subcategories_and_tasks"
down_revision = "0017_page_logo"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subcategories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id"), nullable=False),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("category_id", "name", name="uq_category_subcategory"),
        sa.UniqueConstraint("slug", name="uq_subcategories_slug"),
    )
    op.create_index("ix_subcategories_category_id", "subcategories", ["category_id"])
    op.create_table(
        "access_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("built_in", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("key", name="uq_access_tasks_key"),
    )


def downgrade() -> None:
    op.drop_table("access_tasks")
    op.drop_index("ix_subcategories_category_id", table_name="subcategories")
    op.drop_table("subcategories")
