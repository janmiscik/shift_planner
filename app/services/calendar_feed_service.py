"""Správa súkromných iCalendar odkazov zamestnancov."""

import hashlib
import secrets

from sqlalchemy import select

from app.extensions import db
from app.orm_models import Employee


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_calendar_feed_token(employee_id):
    """Vytvorí nový token; predchádzajúci token sa tým okamžite zruší."""

    employee = db.session.get(Employee, employee_id)
    if employee is None:
        return None

    token = secrets.token_urlsafe(32)
    employee.calendar_feed_token_hash = _token_hash(token)
    db.session.commit()
    return token


def revoke_calendar_feed_token(employee_id):
    """Zruší aktívny odberový odkaz zamestnanca."""

    employee = db.session.get(Employee, employee_id)
    if employee is None:
        return False

    employee.calendar_feed_token_hash = None
    db.session.commit()
    return True


def has_calendar_feed_token(employee_id):
    return db.session.execute(
        select(Employee.id).where(
            Employee.id == employee_id,
            Employee.calendar_feed_token_hash.is_not(None),
        )
    ).first() is not None


def get_employee_by_calendar_feed_token(token):
    """Vráti aktívneho zamestnanca podľa tajného tokenu, inak ``None``."""

    if not isinstance(token, str) or not 40 <= len(token) <= 128:
        return None

    token_hash = _token_hash(token)
    return db.session.execute(
        select(Employee).where(
            Employee.calendar_feed_token_hash == token_hash,
            Employee.active == 1,
        )
    ).scalar_one_or_none()
