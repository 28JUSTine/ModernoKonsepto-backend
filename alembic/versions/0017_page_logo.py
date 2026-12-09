"""A page can store its own logo.

Revision ID: 0017_page_logo
Revises: 0016_return_refunds
Create Date: 2026-12-09
"""

import sqlalchemy as sa
from alembic import op

revision = "0017_page_logo"
down_revision = "0016_return_refunds"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("page_names", sa.Column("logo_url", sa.String(length=300), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("page_names", "logo_url")
