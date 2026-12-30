"""Vytváranie, úprava, presun a mazanie smien."""

import os
from datetime import datetime, timezone


from app.extensions import db
from app.orm_models import Shift


def auto_publish_enabled():
    """Ak je ``AUTO_PUBLISH_SHIFTS=1``, nové smeny sa zverejnia hneď
    (zamestnanec ich uvidí bez kroku "Zverejniť týždeň"). Predvolene
    sú nové smeny koncept."""

    return os.environ.get("AUTO_PUBLISH_SHIFTS", "0") == "1"


def add_shift(
    employee_id,
    shift_date,
    start_time,
    end_time,
    shift_type,
    department_id=None,
    published=None,
    employment_relationship_id=None,
):
    """Pridá smenu konkrétnemu zamestnancovi.

    ``published=None`` = podľa ``AUTO_PUBLISH_SHIFTS`` (predvolene
    koncept).
    """

    if published is None:
        published = auto_publish_enabled()

    from app.services.employment_service import (
        resolve_employment_relationship_id,
    )

    employment_relationship_id = resolve_employment_relationship_id(
        employee_id,
        employment_relationship_id,
        on_date=shift_date,
    )

    shift = Shift(
        employee_id=employee_id,
        employment_relationship_id=employment_relationship_id,
        shift_date=shift_date,
        start_time=start_time,
        end_time=end_time,
        shift_type=shift_type,
        department_id=department_id or None,
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        published=1 if published else 0,
    )

    db.session.add(shift)
    db.session.commit()

    return shift.id


def update_shift(
    shift_id,
    employee_id,
    shift_date,
    start_time,
    end_time,
    shift_type,
    department_id=None,
    employment_relationship_id=None,
):
    """Upraví existujúcu smenu."""

    shift = db.session.get(Shift, shift_id)

    if shift is None:
        return

    from app.services.employment_service import (
        resolve_employment_relationship_id,
    )

    if (
        employment_relationship_id is None
        and shift.employee_id == int(employee_id)
    ):
        employment_relationship_id = shift.employment_relationship_id

    employment_relationship_id = resolve_employment_relationship_id(
        employee_id,
        employment_relationship_id,
        on_date=shift_date,
    )

    shift.employee_id = employee_id
    shift.employment_relationship_id = employment_relationship_id
    shift.shift_date = shift_date
    shift.start_time = start_time
    shift.end_time = end_time
    shift.shift_type = shift_type
    shift.department_id = department_id or None

    db.session.commit()


def move_shift(shift_id, shift_date, start_time, end_time):
    """Presunie smenu na iný dátum/čas (napr. drag-and-drop v kalendári)."""

    shift = db.session.get(Shift, shift_id)

    if shift is None:
        return

    shift.shift_date = shift_date
    shift.start_time = start_time
    shift.end_time = end_time

    db.session.commit()


def delete_shift(shift_id):
    """Vymaže existujúcu smenu."""

    shift = db.session.get(Shift, shift_id)

    if shift is None:
        return

    db.session.delete(shift)
    db.session.commit()
