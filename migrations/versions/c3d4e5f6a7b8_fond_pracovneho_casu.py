"""Historické fondy a pravidelné pracovné dni pracovných vzťahov.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2027-01-02 18:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "employment_work_schedules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("employment_relationship_id", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.String(), nullable=False),
        sa.Column("weekly_hours", sa.Float(), nullable=False),
        sa.Column(
            "working_weekdays", sa.String(length=7),
            nullable=False, server_default="1111100",
        ),
        sa.ForeignKeyConstraint(
            ["employment_relationship_id"],
            ["employment_relationships.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "employment_relationship_id", "valid_from",
            name="uq_employment_work_schedule_valid_from",
        ),
    )
    op.create_index(
        "ix_employment_work_schedules_employment_relationship_id",
        "employment_work_schedules", ["employment_relationship_id"],
    )

    # Existujúce hodnoty sa považujú za platné od 1. januára 2027.
    # Staršie zmeny fondu sa spätne nedajú spoľahlivo zrekonštruovať.
    op.execute(
        sa.text(
            "INSERT INTO employment_work_schedules "
            "(employment_relationship_id, valid_from, weekly_hours, working_weekdays) "
            "SELECT id, '2027-01-01', weekly_hours, '1111100' "
            "FROM employment_relationships WHERE weekly_hours IS NOT NULL"
        )
    )


def downgrade():
    op.drop_index(
        "ix_employment_work_schedules_employment_relationship_id",
        table_name="employment_work_schedules",
    )
    op.drop_table("employment_work_schedules")
