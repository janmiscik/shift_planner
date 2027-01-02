"""Súkromné tokeny na odber kalendára zamestnanca.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2027-01-02 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "employees",
        sa.Column("calendar_feed_token_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_employees_calendar_feed_token_hash",
        "employees",
        ["calendar_feed_token_hash"],
        unique=True,
    )


def downgrade():
    op.drop_index(
        "uq_employees_calendar_feed_token_hash", table_name="employees"
    )
    op.drop_column("employees", "calendar_feed_token_hash")
