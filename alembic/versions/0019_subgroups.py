"""A further group under a subcategory, when the product sheet has one.

Revision ID: 0019_subgroups
Revises: 0018_subcategories_and_tasks
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0019_subgroups"
down_revision = "0018_subcategories_and_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subgroups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subcategory_id", sa.Integer(), sa.ForeignKey("subcategories.id"), nullable=False),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("subcategory_id", "name", name="uq_subcategory_subgroup"),
        sa.UniqueConstraint("slug", name="uq_subgroups_slug"),
    )
    op.create_index("ix_subgroups_subcategory_id", "subgroups", ["subcategory_id"])


def downgrade() -> None:
    op.drop_index("ix_subgroups_subcategory_id", table_name="subgroups")
    op.drop_table("subgroups")
