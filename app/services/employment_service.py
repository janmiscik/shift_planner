"""Evidencia pracovných pomerov a dohôd jednej osoby.

Pracovný vzťah je samostatný od multiskill priradenia k oddeleniu.
Služba spravuje aj historické mzdové údaje platné od konkrétneho dátumu.
"""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.extensions import db
from app.orm_models import (
    EmploymentPayRate,
    EmploymentRelationship,
    EmploymentWorkSchedule,
)

RELATIONSHIP_TYPES = {
    "employment",
    "dpc",
    "seasonal_dpc",
    "student_agreement",
    "work_agreement",
}

RELATIONSHIP_TYPE_LABELS = {
    "employment": "Pracovný pomer",
    "dpc": "Dohoda o pracovnej činnosti (DPČ)",
    "seasonal_dpc": "Sezónna DPČ",
    "student_agreement": "Dohoda o brigádnickej práci študentov",
    "work_agreement": "Dohoda o vykonaní práce",
}


def _normalise_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value.isoformat()
    return date.fromisoformat(str(value)).isoformat()


def _normalise_money(value, label):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.0001"))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{label} musí byť platné číslo.") from error
    if not amount.is_finite() or amount <= 0 or amount > Decimal(1000):
        raise ValueError(f"{label} musí byť väčšia ako 0 a najviac 1 000 €.")
    return amount


def _upsert_employment_pay_rate(
    relationship_id, pay_valid_from, hourly_wage,
    average_hourly_earnings, night_work_risk,
):
    hourly_wage = _normalise_money(hourly_wage, "Hodinová mzda")
    average_hourly_earnings = _normalise_money(
        average_hourly_earnings, "Priemerný hodinový zárobok"
    )
    if (
        hourly_wage is None
        and average_hourly_earnings is None
        and pay_valid_from in (None, "")
        and not night_work_risk
    ):
        return None
    if pay_valid_from in (None, ""):
        raise ValueError("Pri mzdových údajoch zadaj dátum platnosti od.")

    valid_from = _normalise_date(pay_valid_from)
    rate = db.session.execute(
        select(EmploymentPayRate).where(
            EmploymentPayRate.employment_relationship_id
            == int(relationship_id),
            EmploymentPayRate.valid_from == valid_from,
        )
    ).scalars().first()
    if rate is None:
        rate = EmploymentPayRate(
            employment_relationship_id=int(relationship_id),
            valid_from=valid_from,
        )
        db.session.add(rate)

    rate.hourly_wage = hourly_wage
    rate.average_hourly_earnings = average_hourly_earnings
    rate.night_work_risk = 1 if night_work_risk else 0
    rate.created_at = datetime.now(UTC).isoformat()
    return rate


def _normalise_working_weekdays(value):
    """Normalizuje dni týždňa na 7 znakov (Po..Ne), aspoň jeden deň."""
    if value in (None, ""):
        return "1111100"
    if isinstance(value, str):
        if len(value) == 7 and set(value) <= {"0", "1"}:
            result = value
        else:
            selected = {int(part) for part in value.split(",") if part != ""}
            result = "".join("1" if day in selected else "0" for day in range(7))
    else:
        selected = {int(day) for day in value}
        result = "".join("1" if day in selected else "0" for day in range(7))
    if len(result) != 7 or set(result) - {"0", "1"} or "1" not in result:
        raise ValueError("Vyber aspoň jeden pravidelný pracovný deň v týždni.")
    return result


def get_employment_work_schedules(relationship_id):
    return db.session.execute(
        select(EmploymentWorkSchedule)
        .where(
            EmploymentWorkSchedule.employment_relationship_id
            == int(relationship_id)
        )
        .order_by(EmploymentWorkSchedule.valid_from, EmploymentWorkSchedule.id)
    ).scalars().all()


def _upsert_employment_work_schedule(
    relationship_id, valid_from, weekly_hours, working_weekdays=None
):
    if weekly_hours is None:
        return None
    valid_from = _normalise_date(valid_from) or date.today().isoformat()
    weekdays = _normalise_working_weekdays(working_weekdays)
    schedule = db.session.execute(
        select(EmploymentWorkSchedule).where(
            EmploymentWorkSchedule.employment_relationship_id == int(relationship_id),
            EmploymentWorkSchedule.valid_from == valid_from,
        )
    ).scalars().first()
    if schedule is None:
        schedule = EmploymentWorkSchedule(
            employment_relationship_id=int(relationship_id), valid_from=valid_from,
        )
        db.session.add(schedule)
    schedule.weekly_hours = float(weekly_hours)
    schedule.working_weekdays = weekdays
    return schedule


def record_employment_work_schedule(
    relationship_id, weekly_hours, working_weekdays=None, valid_from=None
):
    """Zaznamená novú časovo platnú verziu fondu a pracovných dní."""
    if weekly_hours is None:
        return None
    if valid_from in (None, ""):
        existing = get_employment_work_schedules(relationship_id)
        weekdays = _normalise_working_weekdays(
            working_weekdays if working_weekdays is not None
            else (existing[-1].working_weekdays if existing else None)
        )
        if existing and existing[-1].weekly_hours == float(weekly_hours) and (
            existing[-1].working_weekdays == weekdays
        ):
            return existing[-1]
    schedule = _upsert_employment_work_schedule(
        relationship_id, valid_from, weekly_hours, working_weekdays
    )
    db.session.commit()
    return schedule


def get_employment_pay_rates(relationship_id):
    """Vráti mzdovú históriu pracovného vzťahu od najnovšej."""
    return db.session.execute(
        select(EmploymentPayRate)
        .where(
            EmploymentPayRate.employment_relationship_id == int(relationship_id)
        )
        .order_by(EmploymentPayRate.valid_from.desc(), EmploymentPayRate.id.desc())
    ).scalars().all()


def _validate_relationship(
    relationship_type,
    title,
    weekly_hours,
    valid_from,
    valid_to,
    student_status_confirmed,
):
    if relationship_type not in RELATIONSHIP_TYPES:
        raise ValueError("Neznámy typ pracovného vzťahu.")

    if not isinstance(title, str) or not title.strip():
        raise ValueError("Zadaj označenie alebo druh práce.")

    if relationship_type != "work_agreement" and weekly_hours is None:
        raise ValueError("Pre tento pracovný vzťah zadaj týždenný rozsah.")

    if weekly_hours is not None:
        try:
            weekly_hours = float(weekly_hours)
        except (TypeError, ValueError) as error:
            raise ValueError("Týždenný rozsah musí byť číslo.") from error
        if weekly_hours <= 0 or weekly_hours > 168:
            raise ValueError("Týždenný rozsah musí byť od 0 do 168 hodín.")

    if relationship_type == "dpc" and weekly_hours is not None and weekly_hours > 10:
        raise ValueError("DPČ môže mať najviac 10 hodín týždenne.")

    if relationship_type == "seasonal_dpc" and weekly_hours is not None and weekly_hours > 40:
        raise ValueError(
            "Pri sezónnej DPČ nesmie priemer prekročiť 40 hodín týždenne."
        )

    if relationship_type == "student_agreement" and weekly_hours is not None:
        if weekly_hours > 20:
            raise ValueError(
                "Študentská brigáda môže mať najviac 20 hodín týždenne v priemere."
            )
        if not student_status_confirmed:
            raise ValueError(
                "Pri študentskej brigáde potvrď platný štatút študenta."
            )

    parsed_from = date.fromisoformat(valid_from) if valid_from else None
    parsed_to = date.fromisoformat(valid_to) if valid_to else None
    if parsed_from and parsed_to and parsed_to < parsed_from:
        raise ValueError("Dátum ukončenia je pred dátumom začiatku.")

    return weekly_hours


def _ensure_distinct_employment_work_kind(
    employee_id,
    title,
    valid_from,
    valid_to,
    exclude_relationship_id=None,
):
    """Kontrola § 50 pri súbežných pracovných pomeroch toho istého človeka."""

    new_start = date.fromisoformat(valid_from) if valid_from else date.min
    new_end = date.fromisoformat(valid_to) if valid_to else date.max
    query = select(EmploymentRelationship).where(
        EmploymentRelationship.employee_id == int(employee_id),
        EmploymentRelationship.relationship_type == "employment",
    )
    if exclude_relationship_id is not None:
        query = query.where(
            EmploymentRelationship.id != int(exclude_relationship_id)
        )

    for existing in db.session.execute(query).scalars():
        if existing.title.strip().casefold() != title.strip().casefold():
            continue
        old_start = (
            date.fromisoformat(existing.valid_from)
            if existing.valid_from
            else date.min
        )
        old_end = (
            date.fromisoformat(existing.valid_to)
            if existing.valid_to
            else date.max
        )
        if new_start <= old_end and old_start <= new_end:
            raise ValueError(
                "Viac pracovných pomerov u toho istého zamestnávateľa "
                "musí byť na práce iného druhu (§ 50)."
            )


def get_employee_employment_relationships(employee_id, on_date=None):
    """Vráti pracovné vzťahy osoby; pri ``on_date`` iba platné v daný deň."""

    query = (
        select(EmploymentRelationship)
        .where(EmploymentRelationship.employee_id == int(employee_id))
        .order_by(
            EmploymentRelationship.is_default.desc(),
            EmploymentRelationship.id,
        )
    )

    if on_date is not None:
        value = _normalise_date(on_date)
        query = query.where(
            (EmploymentRelationship.valid_from.is_(None))
            | (EmploymentRelationship.valid_from <= value),
            (EmploymentRelationship.valid_to.is_(None))
            | (EmploymentRelationship.valid_to >= value),
        )

    return db.session.execute(query).scalars().all()


def get_employment_relationship(relationship_id):
    return db.session.get(EmploymentRelationship, int(relationship_id))


def get_default_employment_relationship(employee_id):
    query = (
        select(EmploymentRelationship)
        .where(
            EmploymentRelationship.employee_id == int(employee_id),
            EmploymentRelationship.is_default == 1,
        )
        .order_by(EmploymentRelationship.id)
    )
    return db.session.execute(query).scalars().first()


def add_employment_relationship(
    employee_id,
    relationship_type,
    title,
    weekly_hours=None,
    valid_from=None,
    valid_to=None,
    student_status_confirmed=False,
    pay_valid_from=None,
    hourly_wage=None,
    average_hourly_earnings=None,
    night_work_risk=False,
    schedule_valid_from=None,
    working_weekdays=None,
):
    """Pridá pracovný vzťah a prípadné prvé mzdové údaje."""

    from app.orm_models import Employee

    employee = db.session.get(Employee, int(employee_id))
    if employee is None:
        raise ValueError("Zamestnanec neexistuje.")

    valid_from = _normalise_date(valid_from)
    valid_to = _normalise_date(valid_to)
    weekly_hours = _validate_relationship(
        relationship_type,
        title,
        weekly_hours,
        valid_from,
        valid_to,
        student_status_confirmed,
    )

    if relationship_type == "employment":
        _ensure_distinct_employment_work_kind(
            employee.id, title, valid_from, valid_to
        )

    relationship = EmploymentRelationship(
        employee_id=employee.id,
        relationship_type=relationship_type,
        title=title.strip(),
        weekly_hours=weekly_hours,
        valid_from=valid_from,
        valid_to=valid_to,
        is_default=0,
        student_status_confirmed=1 if student_status_confirmed else 0,
    )
    db.session.add(relationship)
    db.session.flush()
    _upsert_employment_pay_rate(
        relationship.id, pay_valid_from, hourly_wage,
        average_hourly_earnings, night_work_risk,
    )
    _upsert_employment_work_schedule(
        relationship.id, schedule_valid_from or valid_from,
        weekly_hours, working_weekdays,
    )
    db.session.commit()
    return relationship.id


def update_employment_relationship(
    relationship_id,
    relationship_type,
    title,
    weekly_hours=None,
    valid_from=None,
    valid_to=None,
    student_status_confirmed=False,
    pay_valid_from=None,
    hourly_wage=None,
    average_hourly_earnings=None,
    night_work_risk=False,
    schedule_valid_from=None,
    working_weekdays=None,
):
    relationship = get_employment_relationship(relationship_id)
    if relationship is None:
        return False

    valid_from = _normalise_date(valid_from)
    valid_to = _normalise_date(valid_to)
    weekly_hours = _validate_relationship(
        relationship_type,
        title,
        weekly_hours,
        valid_from,
        valid_to,
        student_status_confirmed,
    )

    if relationship_type == "employment":
        _ensure_distinct_employment_work_kind(
            relationship.employee_id,
            title,
            valid_from,
            valid_to,
            exclude_relationship_id=relationship.id,
        )

    relationship.relationship_type = relationship_type
    relationship.title = title.strip()
    relationship.weekly_hours = weekly_hours
    relationship.valid_from = valid_from
    relationship.valid_to = valid_to
    relationship.student_status_confirmed = (
        1 if student_status_confirmed else 0
    )
    existing_schedules = get_employment_work_schedules(relationship.id)
    current_schedule = existing_schedules[-1] if existing_schedules else None
    current_weekdays = (
        current_schedule.working_weekdays if current_schedule else "1111100"
    )
    requested_weekdays = _normalise_working_weekdays(
        working_weekdays if working_weekdays is not None else current_weekdays
    ) if weekly_hours is not None else None
    schedule_changed = weekly_hours is not None and (
        current_schedule is None
        or float(current_schedule.weekly_hours) != float(weekly_hours)
        or current_schedule.working_weekdays != requested_weekdays
    )
    if schedule_changed:
        _upsert_employment_work_schedule(
            relationship.id, schedule_valid_from, weekly_hours, requested_weekdays
        )
    _upsert_employment_pay_rate(
        relationship.id, pay_valid_from, hourly_wage,
        average_hourly_earnings, night_work_risk,
    )
    db.session.commit()
    return True


def set_employment_relationship_end_date(relationship_id, end_date):
    relationship = get_employment_relationship(relationship_id)
    if relationship is None:
        return False

    end_date = _normalise_date(end_date)
    parsed_end = date.fromisoformat(end_date) if end_date else None
    parsed_start = (
        date.fromisoformat(relationship.valid_from)
        if relationship.valid_from
        else None
    )
    if parsed_end and parsed_start and parsed_end < parsed_start:
        raise ValueError("Dátum ukončenia je pred dátumom začiatku.")

    relationship.valid_to = end_date
    db.session.commit()
    return True


def resolve_employment_relationship_id(
    employee_id, relationship_id=None, on_date=None
):
    """Overí priradenie vzťahu osobe a jeho platnosť; vráti jeho ID.

    Ak ID nie je zadané, použije sa migrovaný/predvolený vzťah. Pri
    starších testovacích alebo importovaných osobách bez vzťahu vráti None.
    """

    if relationship_id is None:
        relationship = get_default_employment_relationship(employee_id)
        if relationship is None:
            return None
    else:
        relationship = get_employment_relationship(relationship_id)
        if (
            relationship is None
            or relationship.employee_id != int(employee_id)
        ):
            raise ValueError("Pracovný vzťah nepatrí vybranému zamestnancovi.")

    if on_date is not None:
        value = _normalise_date(on_date)
        if relationship.valid_from and relationship.valid_from > value:
            raise ValueError("Pracovný vzťah ešte nie je platný.")
        if relationship.valid_to and relationship.valid_to < value:
            raise ValueError("Pracovný vzťah už nie je platný.")

    return relationship.id
