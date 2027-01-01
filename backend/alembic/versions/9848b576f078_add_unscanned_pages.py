"""Remember which pages a crawl found but could not scan, and why.

Old scans keep an empty value, because their reasons were never saved.

Revision ID: 9848b576f078
Revises: 9848b576f077
"""
from alembic import op
import sqlalchemy as sa

revision = "9848b576f078"
down_revision = "9848b576f077"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scan_runs", sa.Column("unscanned_pages", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("scan_runs", "unscanned_pages")
