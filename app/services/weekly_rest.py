"""Kontrola týždenného odpočinku podľa základného režimu § 93 ods. 1.

Kontrola sa vykonáva nad celým rozvrhom týždňa, nie pri vkladaní každej
jednotlivej smeny. Tým sa neblokuje posledná smena pred plánovaným voľnom.
Zákonné prevádzkové režimy podľa § 93 ods. 2 až 5 sa zatiaľ automaticky
nepredpokladajú.
"""

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select

from app.extensions import db
from app.orm_models import Shift
from app.services.shift_service.timing import LOCAL_TIMEZONE, shift_datetime_range


def _monday(value):
    if isinstance(value, str):
        value = date.fromisoformat(value)
    if not isinstance(value, date):
        raise TypeError("week_start musí byť dátum alebo ISO dátum")
    return value - timedelta(days=value.weekday())


def _local_midnight_utc(day):
    return datetime.combine(day, time.min, tzinfo=LOCAL_TIMEZONE).astimezone(
        UTC
    )


def has_weekly_rest_in_week(employee_id, week_start):
    """Vráti True, ak má zamestnanec v týždni voľnú sobotu+nedeľu
    alebo nedeľu+pondelok ako dva celé po sebe nasledujúce lokálne dni.

    Dátumy a hranice dní sa vyhodnocujú v Europe/Bratislava. Preto sa
    správne zohľadní aj 23/25-hodinový deň pri zmene letného času.
    Prestávka počas smeny nie je odpočinkom.
    """

    monday = _monday(week_start)
    saturday = monday + timedelta(days=5)
    sunday = monday + timedelta(days=6)
    monday_after = monday + timedelta(days=7)
    tuesday_after = monday + timedelta(days=8)

    query_start = (monday + timedelta(days=4)).isoformat()  # piatok
    query_end = tuesday_after.isoformat()
    rows = db.session.execute(
        select(Shift.shift_date, Shift.start_time, Shift.end_time).where(
            Shift.employee_id == employee_id,
            Shift.shift_date.between(query_start, query_end),
        )
    ).all()
    work_intervals = [
        shift_datetime_range(row[0], row[1], row[2]) for row in rows
    ]

    rest_windows = (
        (_local_midnight_utc(saturday), _local_midnight_utc(monday_after)),
        (_local_midnight_utc(sunday), _local_midnight_utc(tuesday_after)),
    )

    return any(
        not any(
            shift_start < rest_end and shift_end > rest_start
            for shift_start, shift_end in work_intervals
        )
        for rest_start, rest_end in rest_windows
    )


def weekly_rest_warning(employee_id, shift_date):
    """Vráti upozornenie pre aktuálny týždeň alebo None.

    Ide o priebežnú kontrolu: pri ručnom plánovaní sa týždeň môže ešte
    dopĺňať. Konečné vyhodnotenie je vhodné robiť po zostavení rozvrhu.
    """

    day = date.fromisoformat(str(shift_date))
    if has_weekly_rest_in_week(employee_id, day):
        return None
    return (
        "Upozornenie podľa § 93 ods. 1 Zákonníka práce: aktuálny rozvrh "
        "zatiaľ neobsahuje dva celé po sebe nasledujúce dni odpočinku "
        "v sobotu a nedeľu alebo v nedeľu a pondelok. "
        "Skontrolujte celý týždenný rozvrh zamestnanca."
    )
