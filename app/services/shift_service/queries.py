"""Čítanie smien z databázy (zoznamy, filtre, jednotlivé smeny).

Riadky sú SQLAlchemy ``Row`` s pomenovanými poľami (používaj názvy, nie
indexy). Zoznamy obsahujú údaje smeny, zamestnanca, oddelenia, pracovného
vzťahu a evidovanej prestávky. ``get_shift`` vracia rovnaké údaje pre
jednu smenu v menšom tvare.
"""
from datetime import date, datetime

from sqlalchemy import func, select

from app.extensions import db
from app.orm_models import Department, Employee, Shift
from app.services.shift_service.timing import LOCAL_TIMEZONE


def _shift_columns():
    return (
        Shift.id,
        Employee.first_name,
        Employee.last_name,
        Shift.shift_date,
        Shift.start_time,
        Shift.end_time,
        Shift.shift_type,
        Shift.employee_id,
        Shift.department_id,
        Department.name.label("department_name"),
        Shift.created_at,
        Shift.employment_relationship_id,
        Shift.break_minutes,
        Shift.break_start_time,
    )


def _shift_base_query():
    return (
        select(*_shift_columns())
        .join(Employee, Shift.employee_id == Employee.id)
        .outerjoin(Department, Shift.department_id == Department.id)
    )


def get_shifts(branch_ids=None, published_only=False):
    """Načíta smeny spolu so zamestnancom a oddelením.

    ``branch_ids=None`` = všetky pobočky, zoznam obmedzí výber na
    smeny zamestnancov z daných pobočiek. ``published_only=True`` vráti
    len zverejnené smeny (to, čo smie vidieť zamestnanec).
    """

    query = _shift_base_query().order_by(
        Shift.shift_date, Shift.start_time
    )

    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))

    if published_only:
        query = query.where(Shift.published == 1)

    return db.session.execute(query).all()


def _shift_count_query(branch_ids=None, published_only=False):
    query = (
        select(func.count(Shift.id))
        .select_from(Shift)
        .join(Employee, Shift.employee_id == Employee.id)
    )
    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))
    if published_only:
        query = query.where(Shift.published == 1)
    return query


def get_shifts_page(
    start_date, end_date, page=1, per_page=20, branch_ids=None,
    published_only=False,
):
    """Vráti jednu stránku smien z intervalu ``[start_date, end_date)``.

    Počet záznamov sa zisťuje samostatným COUNT dotazom; do Pythonu sa
    načíta iba požadovaná stránka. ``page`` a ``per_page`` sú bezpečne
    ohraničené, aby URL nemohla vyžiadať neobmedzený počet riadkov.
    Návratová hodnota je dvojica ``(rows, total)``.
    """
    page = max(1, int(page or 1))
    per_page = min(100, max(1, int(per_page or 20)))

    count_query = _shift_count_query(branch_ids, published_only).where(
        Shift.shift_date >= start_date, Shift.shift_date < end_date
    )
    total = db.session.execute(count_query).scalar_one() or 0

    query = (
        _shift_base_query()
        .where(Shift.shift_date >= start_date, Shift.shift_date < end_date)
        .order_by(Shift.shift_date, Shift.start_time, Shift.id)
        .limit(per_page)
        .offset((page - 1) * per_page)
    )
    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))
    if published_only:
        query = query.where(Shift.published == 1)

    return db.session.execute(query).all(), total


def get_shifts_in_range(
    start_date, end_date, branch_ids=None, published_only=False
):
    """Načíta smeny v danom dátumovom rozsahu (vrátane); voliteľne len
    z vybraných pobočiek a len zverejnené."""

    query = (
        _shift_base_query()
        .where(Shift.shift_date.between(start_date, end_date))
        .order_by(Shift.shift_date, Shift.start_time)
    )

    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))

    if published_only:
        query = query.where(Shift.published == 1)

    return db.session.execute(query).all()


def get_shift(shift_id):
    """Načíta jednu konkrétnu smenu."""

    query = select(
        Shift.id,
        Shift.employee_id,
        Shift.shift_date,
        Shift.start_time,
        Shift.end_time,
        Shift.shift_type,
        Shift.department_id,
        Shift.employment_relationship_id,
        Shift.break_minutes,
        Shift.break_start_time,
    ).where(Shift.id == shift_id)

    return db.session.execute(query).first()


def get_shifts_by_employee(employee_id, published_only=False):
    """Načíta smeny konkrétneho zamestnanca (voliteľne len zverejnené -
    to, čo vidí on sám)."""

    query = (
        _shift_base_query()
        .where(Shift.employee_id == employee_id)
        .order_by(Shift.shift_date, Shift.start_time)
    )

    if published_only:
        query = query.where(Shift.published == 1)

    return db.session.execute(query).all()


def filter_shifts_by_department(shifts, department_id):
    """Vyfiltruje smeny patriace k danému oddeleniu.

    Zohľadní dva prípady:
      1. smena má oddelenie nastavené priamo (``shifts.department_id``),
      2. smena oddelenie nastavené nemá (staršie dáta, alebo sa pri
         pridávaní nevyplnilo - je to nepovinné pole), ale zamestnanec
         je k danému oddeleniu priradený cez ``employee_departments``.
    """

    from app.services.employee_department_service import (
        get_employee_department_ids,
    )

    department_ids_cache = {}
    filtered = []

    for shift in shifts:
        shift_department_id = shift.department_id
        employee_id = shift.employee_id

        if shift_department_id == department_id:
            filtered.append(shift)
            continue

        if shift_department_id is not None:
            # Smena má explicitne INÉ oddelenie - nepatrí sem.
            continue

        if employee_id not in department_ids_cache:
            department_ids_cache[employee_id] = get_employee_department_ids(
                employee_id
            )

        if department_id in department_ids_cache[employee_id]:
            filtered.append(shift)

    return filtered


def get_upcoming_shifts(branch_ids=None, from_date=None, limit=5):
    """Načíta len najbližšie smeny od zadaného dátumu (predvolene dnes)."""

    if from_date is None:
        start_date = datetime.now(LOCAL_TIMEZONE).date().isoformat()
    elif isinstance(from_date, date):
        start_date = from_date.isoformat()
    else:
        start_date = str(from_date)
    query = (
        _shift_base_query()
        .where(Shift.shift_date >= start_date)
        .order_by(Shift.shift_date, Shift.start_time, Shift.id)
        .limit(min(100, max(1, int(limit or 5))))
    )
    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))
    return db.session.execute(query).all()


def count_shifts(branch_ids=None):
    """Vráti počet všetkých smien bez načítania ich riadkov."""

    query = select(func.count(Shift.id)).join(
        Employee, Shift.employee_id == Employee.id
    )
    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))
    return db.session.execute(query).scalar_one()
