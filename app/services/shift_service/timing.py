"""Výpočty skutočného času smien v časovom pásme Slovenska."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LOCAL_TIMEZONE = ZoneInfo("Europe/Bratislava")
UTC = timezone.utc


def _clock(value):
    if isinstance(value, time):
        return value.replace(tzinfo=None)
    parts = str(value).split(":")
    return time(int(parts[0]), int(parts[1]))


def _local_datetime(day, clock_value):
    """Vytvorí lokálny čas a odmietne neexistujúci čas pri jarnom posune.

    Pri dvojznačnom čase počas jesenného návratu sa používa prvý výskyt
    (fold=0), pretože databázový model zatiaľ neuchováva rozlíšenie fold.
    """

    naive = datetime.combine(day, _clock(clock_value))
    aware = naive.replace(tzinfo=LOCAL_TIMEZONE, fold=0)
    roundtrip = aware.astimezone(UTC).astimezone(LOCAL_TIMEZONE).replace(tzinfo=None)
    if roundtrip != naive:
        raise ValueError(
            "Čas "
            f"{naive.strftime('%Y-%m-%d %H:%M')} "
            "v pásme Europe/Bratislava neexistuje pre zmenu času."
        )
    return aware


def shift_datetime_range(shift_date, start_time, end_time):
    """Vráti začiatok a koniec smeny ako UTC-aware datetime.

    Vstupné časy sú lokálne slovenské časy. Výpočet v UTC zabezpečí,
    že nočná smena počas zmeny času má správnu reálnu dĺžku.
    """

    day = date.fromisoformat(str(shift_date))
    start_clock = _clock(start_time)
    end_clock = _clock(end_time)
    end_day = day + timedelta(days=1) if end_clock <= start_clock else day
    start = _local_datetime(day, start_clock).astimezone(UTC)
    end = _local_datetime(end_day, end_clock).astimezone(UTC)
    if end <= start:
        raise ValueError("Koniec smeny musí nasledovať po začiatku.")
    return start, end


def _break_start_utc(
    shift_date, start_time, end_time, break_minutes, break_start_time=None
):
    """Vráti začiatok prestávky v UTC; prázdny čas znamená stred smeny."""

    minutes = int(break_minutes or 0)
    if minutes <= 0:
        return None

    shift_start, shift_end = shift_datetime_range(
        shift_date, start_time, end_time
    )
    duration = int((shift_end - shift_start).total_seconds() // 60)
    if minutes >= duration:
        raise ValueError("Prestávka musí byť kratšia ako celá smena.")

    if break_start_time in (None, ""):
        offset = (duration - minutes) // 2
        return shift_start + timedelta(minutes=offset)

    day = date.fromisoformat(str(shift_date))
    start_clock = _clock(start_time)
    break_clock = _clock(break_start_time)
    # Ak je prestávka pred lokálnym začiatkom, patrí do nasledujúceho dňa.
    break_day = day + timedelta(days=1) if break_clock < start_clock else day
    break_start = _local_datetime(break_day, break_clock).astimezone(UTC)
    break_end = break_start + timedelta(minutes=minutes)
    if break_start <= shift_start or break_end >= shift_end:
        raise ValueError(
            "Prestávka musí byť celá vnútri smeny, nie na jej začiatku ani konci."
        )
    return break_start


def shift_work_intervals(
    shift_date, start_time, end_time, break_minutes=0, break_start_time=None
):
    """Vráti pracovné intervaly smeny v UTC po odpočítaní prestávky."""

    start, end = shift_datetime_range(shift_date, start_time, end_time)
    break_start = _break_start_utc(
        shift_date, start_time, end_time, break_minutes, break_start_time
    )
    if break_start is None:
        return [(start, end)]
    break_end = break_start + timedelta(minutes=int(break_minutes))
    intervals = []
    if break_start > start:
        intervals.append((start, break_start))
    if break_end < end:
        intervals.append((break_end, end))
    return intervals


def shift_gross_hours(shift_date, start_time, end_time):
    start, end = shift_datetime_range(shift_date, start_time, end_time)
    return (end - start).total_seconds() / 3600


def shift_duration_hours(
    start_time,
    end_time,
    shift_date=None,
    break_minutes=0,
    break_start_time=None,
):
    """Vráti odpracované hodiny po odpočítaní neplatenej prestávky.

    Bez ``shift_date`` zachováva historickú wall-clock kompatibilitu pre
    staršie interné/testovacie volania. Produkčné výpočty odovzdávajú dátum.
    """

    if shift_date is None:
        start_parts = str(start_time).split(":")
        end_parts = str(end_time).split(":")
        start_minutes = int(start_parts[0]) * 60 + int(start_parts[1])
        end_minutes = int(end_parts[0]) * 60 + int(end_parts[1])
        gross_minutes = (end_minutes - start_minutes) % (24 * 60)
        if gross_minutes == 0:
            gross_minutes = 24 * 60
        return max(0, gross_minutes - int(break_minutes or 0)) / 60

    intervals = shift_work_intervals(
        shift_date, start_time, end_time, break_minutes, break_start_time
    )
    return sum((end - start).total_seconds() for start, end in intervals) / 3600


def default_break_minutes(shift_date, start_time, end_time, birth_date=None):
    """Predvolená neplatená prestávka podľa § 91 Zákonníka práce."""

    gross_hours = shift_gross_hours(shift_date, start_time, end_time)
    threshold = 6.0
    if birth_date:
        try:
            born = date.fromisoformat(str(birth_date))
            day = date.fromisoformat(str(shift_date))
            age = day.year - born.year - ((day.month, day.day) < (born.month, born.day))
            if age < 18:
                threshold = 4.5
        except (TypeError, ValueError):
            pass
    return 30 if gross_hours > threshold else 0


def default_break_start_time(shift_date, start_time, end_time, break_minutes):
    """Predvolene umiestni prestávku do stredu reálneho trvania smeny."""

    if not break_minutes:
        return None
    start, end = shift_datetime_range(shift_date, start_time, end_time)
    gross_minutes = int((end - start).total_seconds() // 60)
    offset = (gross_minutes - int(break_minutes)) // 2
    local_break_start = (start + timedelta(minutes=offset)).astimezone(LOCAL_TIMEZONE)
    return local_break_start.strftime("%H:%M")


def max_work_minutes_in_any_24h(intervals):
    """Maximum práce v ľubovoľnom kĺzavom 24-hodinovom okne."""

    if not intervals:
        return 0
    window = timedelta(hours=24)
    candidates = set()
    for start, end in intervals:
        candidates.add(start)
        candidates.add(end - window)
    maximum = 0.0
    for window_start in candidates:
        window_end = window_start + window
        worked = 0.0
        for start, end in intervals:
            overlap_start = max(start, window_start)
            overlap_end = min(end, window_end)
            if overlap_end > overlap_start:
                worked += (overlap_end - overlap_start).total_seconds() / 60
        maximum = max(maximum, worked)
    return maximum


def has_night_work(
    shift_date, start_time, end_time, break_minutes=0, break_start_time=None
):
    """Určí, či pracovný interval zasahuje do nočnej práce (22:00–06:00)."""

    intervals = shift_work_intervals(
        shift_date, start_time, end_time, break_minutes, break_start_time
    )
    start_utc, end_utc = shift_datetime_range(shift_date, start_time, end_time)
    first_day = start_utc.astimezone(LOCAL_TIMEZONE).date()
    last_day = (end_utc - timedelta(microseconds=1)).astimezone(LOCAL_TIMEZONE).date()
    day = first_day
    while day <= last_day:
        next_day = day + timedelta(days=1)
        night_windows = (
            (
                _local_datetime(day, "00:00").astimezone(UTC),
                _local_datetime(day, "06:00").astimezone(UTC),
            ),
            (
                _local_datetime(day, "22:00").astimezone(UTC),
                _local_datetime(next_day, "00:00").astimezone(UTC),
            ),
        )
        for work_start, work_end in intervals:
            for night_start, night_end in night_windows:
                if max(work_start, night_start) < min(work_end, night_end):
                    return True
        day = next_day
    return False


def week_bounds(shift_date):
    """Vráti (pondelok, nedeľa) kalendárneho týždňa pre daný dátum."""

    parsed = date.fromisoformat(str(shift_date))
    monday = parsed - timedelta(days=parsed.weekday())
    sunday = monday + timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()
