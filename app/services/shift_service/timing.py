"""Výpočty s časom smien: trvanie, nočné smeny, hranice týždňa."""

from datetime import datetime, timedelta


def _to_minutes(time_str):
    hours, minutes = time_str.split(":")[:2]
    return int(hours) * 60 + int(minutes)


def shift_duration_hours(start_time, end_time):
    """Vráti dĺžku smeny v hodinách (desatinné číslo).

    Ak je koniec skorší alebo rovnaký ako začiatok, smena sa počíta
    ako prechádzajúca cez polnoc (napr. 22:00 - 06:00 = 8 hodín).
    """

    duration_minutes = (
        _to_minutes(end_time) - _to_minutes(start_time)
    ) % (24 * 60)

    return duration_minutes / 60


def shift_datetime_range(shift_date, start_time, end_time):
    """Vráti (začiatok, koniec) smeny ako skutočné ``datetime`` objekty.

    Ak je koniec skorší/rovnaký ako začiatok, koniec sa posunie na
    nasledujúci deň (nočná smena).
    """

    base_date = datetime.strptime(shift_date, "%Y-%m-%d")

    start_hour, start_minute = (
        int(part) for part in start_time.split(":")[:2]
    )
    end_hour, end_minute = (int(part) for part in end_time.split(":")[:2])

    start_dt = base_date.replace(hour=start_hour, minute=start_minute)
    end_dt = base_date.replace(hour=end_hour, minute=end_minute)

    if end_dt <= start_dt:
        end_dt += timedelta(days=1)

    return start_dt, end_dt


def week_bounds(shift_date):
    """Vráti (pondelok, nedeľa) kalendárneho týždňa pre daný dátum."""

    parsed = datetime.strptime(shift_date, "%Y-%m-%d").date()
    monday = parsed - timedelta(days=parsed.weekday())
    sunday = monday + timedelta(days=6)

    return monday.isoformat(), sunday.isoformat()
