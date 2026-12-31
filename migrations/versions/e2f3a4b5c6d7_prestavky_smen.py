"""Evidencia neplatenej prestávky pri smene.

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-30
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from alembic import op
import sqlalchemy as sa


revision = "e2f3a4b5c6d7"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None


def _elapsed_hours(shift_date, start_time, end_time):
    day = date.fromisoformat(shift_date)
    start_clock = time.fromisoformat(start_time)
    end_clock = time.fromisoformat(end_time)
    end_day = day + timedelta(days=1) if end_clock <= start_clock else day
    zone = ZoneInfo("Europe/Bratislava")
    start = (
        datetime.combine(day, start_clock)
        .replace(tzinfo=zone)
        .astimezone(timezone.utc)
    )
    end = (
        datetime.combine(end_day, end_clock)
        .replace(tzinfo=zone)
        .astimezone(timezone.utc)
    )
    return (end - start).total_seconds() / 3600


def _age_on(birth_date, shift_date):
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(birth_date)
        day = date.fromisoformat(shift_date)
    except (TypeError, ValueError):
        return None
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def upgrade():
    op.add_column(
        "shifts",
        sa.Column("break_minutes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "shifts",
        sa.Column("break_start_time", sa.String(), nullable=True),
    )
    op.add_column(
        "shift_template_entries",
        sa.Column("break_minutes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "shift_template_entries",
        sa.Column("break_start_time", sa.String(), nullable=True),
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT s.id, s.shift_date, s.start_time, s.end_time, e.birth_date "
            "FROM shifts s JOIN employees e ON e.id = s.employee_id"
        )
    ).mappings().all()

    for row in rows:
        try:
            hours = _elapsed_hours(
                row["shift_date"], row["start_time"], row["end_time"]
            )
        except (TypeError, ValueError):
            continue
        age = _age_on(row["birth_date"], row["shift_date"])
        threshold = 4.5 if age is not None and age < 18 else 6.0
        minutes = 30 if hours > threshold else 0
        if minutes:
            bind.execute(
                sa.text("UPDATE shifts SET break_minutes = :minutes WHERE id = :id"),
                {"minutes": minutes, "id": row["id"]},
            )


def downgrade():
    op.drop_column("shift_template_entries", "break_start_time")
    op.drop_column("shift_template_entries", "break_minutes")
    op.drop_column("shifts", "break_start_time")
    op.drop_column("shifts", "break_minutes")
