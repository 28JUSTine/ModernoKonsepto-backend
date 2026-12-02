"""Fixed discount amounts and a table of role tasks.

Revision ID: 0008_discount_amount_and_roles
Revises: 0007_roles_pages_and_dr
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_discount_amount_and_roles"
down_revision = "0007_roles_pages_and_dr"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("discount_types", sa.Column("kind", sa.String(length=20), nullable=False, server_default="percent"))
    op.add_column("discount_types", sa.Column("amount", sa.Numeric(12, 2), nullable=False, server_default="0"))
    with op.batch_alter_table("users") as batch:
        batch.alter_column(
            "role",
            existing_type=sa.String(length=20),
            type_=sa.String(length=40),
            existing_nullable=False,
        )
    op.create_table(
        "access_roles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("built_in", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("slug", name="uq_access_roles_slug"),
    )
    op.create_table(
        "access_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role_id", sa.Integer(), sa.ForeignKey("access_roles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("permission", sa.String(length=40), nullable=False),
        sa.UniqueConstraint("role_id", "permission", name="uq_role_permission"),
    )
    op.create_index("ix_access_grants_role_id", "access_grants", ["role_id"])


def downgrade() -> None:
    op.drop_index("ix_access_grants_role_id", table_name="access_grants")
    op.drop_table("access_grants")
    op.drop_table("access_roles")
    with op.batch_alter_table("users") as batch:
        batch.alter_column(
            "role",
            existing_type=sa.String(length=40),
            type_=sa.String(length=20),
            existing_nullable=False,
        )
    op.drop_column("discount_types", "amount")
    op.drop_column("discount_types", "kind")
