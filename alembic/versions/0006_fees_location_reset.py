"""Add fees, account location, and password reset codes.

Revision ID: 0006_fees_location_reset
Revises: 0005_admin_notes
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_fees_location_reset"
down_revision = "0005_admin_notes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistance_fees",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("fee", sa.Numeric(12, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "discount_types",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("percent", sa.Numeric(5, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "password_resets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(length=80), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])

    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("location", sa.String(length=160), nullable=False, server_default=""))

    with op.batch_alter_table("sales_orders") as batch:
        batch.add_column(sa.Column("assistance_fee_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("discount_type_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("discount_name", sa.String(length=80), nullable=False, server_default=""))
        batch.add_column(sa.Column("discount_percent", sa.Numeric(5, 2), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("sales_orders") as batch:
        batch.drop_column("discount_percent")
        batch.drop_column("discount_name")
        batch.drop_column("discount_type_id")
        batch.drop_column("assistance_fee_id")

    with op.batch_alter_table("users") as batch:
        batch.drop_column("location")

    op.drop_index("ix_password_resets_user_id", table_name="password_resets")
    op.drop_table("password_resets")
    op.drop_table("discount_types")
    op.drop_table("assistance_fees")
