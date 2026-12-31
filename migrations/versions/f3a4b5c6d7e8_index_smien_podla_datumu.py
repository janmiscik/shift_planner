"""Index pre rýchle filtrovanie smien podľa dátumu.

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-12-31
"""
from alembic import op


revision = "f3a4b5c6d7e8"
down_revision = "e2f3a4b5c6d7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_shifts_shift_date", "shifts", ["shift_date"])


def downgrade():
    op.drop_index("ix_shifts_shift_date", table_name="shifts")
