"""Historické mzdové údaje pracovných vzťahov.

Revision ID: a1b2c3d4e5f6
Revises: f3a4b5c6d7e8
Create Date: 2027-01-02 00:00:00.000000
"""
import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "f3a4b5c6d7e8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "employment_pay_rates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employment_relationship_id", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.String(), nullable=False),
        sa.Column("hourly_wage", sa.Numeric(10, 4), nullable=True),
        sa.Column("average_hourly_earnings", sa.Numeric(10, 4), nullable=True),
        sa.Column(
            "night_work_risk", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("created_at", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["employment_relationship_id"],
            ["employment_relationships.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "employment_relationship_id",
            "valid_from",
            name="uq_employment_pay_rate_valid_from",
        ),
    )

def downgrade():
    op.drop_table("employment_pay_rates")
