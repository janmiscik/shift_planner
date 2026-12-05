"""Údržba dát smien: duplicity, prekrytia, doplnenie oddelení."""


from sqlalchemy import delete as sa_delete
from sqlalchemy import select

from app.extensions import db
from app.orm_models import Employee, Shift
from app.services.shift_service.timing import shift_datetime_range


def remove_duplicate_shifts():
    """Odstráni duplicitné smeny (rovnaký zamestnanec, dátum, čas aj
    typ), ponechá vždy len najstarší záznam.

    Slúži na jednorazové vyčistenie dát, ktoré mohli vzniknúť starou
    chybou v ``main.py`` (vkladal ukážkovú smenu bez kontroly pri
    každom spustení).
    """

    query = select(
        Shift.id,
        Shift.employee_id,
        Shift.shift_date,
        Shift.start_time,
        Shift.end_time,
        Shift.shift_type,
    ).order_by(Shift.id)

    rows = db.session.execute(query).all()

    seen = {}
    duplicate_ids = []

    for row in rows:
        shift_id = row[0]
        key = tuple(row[1:])

        if key in seen:
            duplicate_ids.append(shift_id)
        else:
            seen[key] = shift_id

    if duplicate_ids:
        db.session.execute(sa_delete(Shift).where(Shift.id.in_(duplicate_ids)))
        db.session.commit()

        from app.services.audit_service import record_event

        record_event(
            "shift.cleanup",
            f"Odstránené duplicitné smeny: {len(duplicate_ids)}",
            "shift",
        )

    return duplicate_ids


def find_overlapping_shifts():
    """Nájde smeny, ktoré sa prekrývajú (rovnaký zamestnanec, prekryv
    časov), aj keď nie sú úplne identické - napr. staré/testovacie
    dáta vložené mimo webového formulára (ktorý prekrytie nedovolí).

    Nič nemaže - len vráti konfliktné dvojice, aby si sa vedel
    rozhodnúť, ktorú smenu ponechať (zmazať vieš cez /shifts v appke).
    """

    query = (
        select(
            Shift.id,
            Employee.first_name,
            Employee.last_name,
            Shift.employee_id,
            Shift.shift_date,
            Shift.start_time,
            Shift.end_time,
        )
        .join(Employee, Shift.employee_id == Employee.id)
        .order_by(Shift.employee_id, Shift.shift_date, Shift.start_time)
    )

    rows = db.session.execute(query).all()

    conflicts = []

    for i, row in enumerate(rows):
        row_start, row_end = shift_datetime_range(
            row[4], row[5], row[6]
        )

        for other in rows[i + 1:]:
            if row[3] != other[3]:
                # Iný zamestnanec - prekrytie nás nezaujíma.
                continue

            other_start, other_end = shift_datetime_range(
                other[4], other[5], other[6]
            )

            if row_start < other_end and row_end > other_start:
                conflicts.append((row, other))

    return conflicts


def backfill_shift_departments():
    """Jednorazovo doplní ``department_id`` do starších smien, kde
    chýba, ale je to jednoznačné - zamestnanec má priradené presne
    jedno oddelenie.

    Vráti (počet_doplnených, počet_preskočených). Preskočené sú tie,
    kde zamestnanec nemá priradené žiadne alebo má priradené viac
    oddelení naraz (tam sa nedá bezpečne uhádnuť, ktoré je správne).
    """

    from app.services.employee_department_service import (
        get_employee_department_ids,
    )

    query = select(Shift.id, Shift.employee_id).where(
        Shift.department_id.is_(None)
    )
    rows = db.session.execute(query).all()

    department_ids_cache = {}
    updated = 0
    skipped = 0

    for shift_id, employee_id in rows:
        if employee_id not in department_ids_cache:
            department_ids_cache[employee_id] = get_employee_department_ids(
                employee_id
            )

        department_ids = department_ids_cache[employee_id]

        if len(department_ids) == 1:
            department_id = next(iter(department_ids))

            shift = db.session.get(Shift, shift_id)
            shift.department_id = department_id

            updated += 1
        else:
            skipped += 1

    db.session.commit()

    return updated, skipped
