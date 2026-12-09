"""Order progress, editable terms, stores, and portfolio projects.

Revision ID: 0015_order_progress
Revises: 0014_product_details
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0015_order_progress"
down_revision = "0014_product_details"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sales_orders",
        sa.Column("fulfillment_status", sa.String(length=20), nullable=False, server_default="ongoing"),
    )
    op.add_column(
        "sales_orders",
        sa.Column("closed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "order_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sales_order_id", sa.Integer(), sa.ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("snapshot", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_name", sa.String(length=120), nullable=False, server_default=""),
    )
    op.create_index("ix_order_events_sales_order_id", "order_events", ["sales_order_id"])
    op.create_table(
        "document_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("terms", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "store_locations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=80), nullable=False, unique=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("branch_label", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("address", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("city", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("phone", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("hours", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("map_url", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("map_query", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "portfolio_projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("location", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("sector", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("year", sa.String(length=10), nullable=False, server_default=""),
        sa.Column("image_url", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "portfolio_materials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("portfolio_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("material_id", sa.Integer(), sa.ForeignKey("materials.id"), nullable=False),
    )
    op.create_index("ix_portfolio_materials_project_id", "portfolio_materials", ["project_id"])
    op.create_index("ix_portfolio_materials_material_id", "portfolio_materials", ["material_id"])


def downgrade() -> None:
    op.drop_table("portfolio_materials")
    op.drop_table("portfolio_projects")
    op.drop_table("store_locations")
    op.drop_table("document_settings")
    op.drop_index("ix_order_events_sales_order_id", table_name="order_events")
    op.drop_table("order_events")
    op.drop_column("sales_orders", "closed")
    op.drop_column("sales_orders", "fulfillment_status")
