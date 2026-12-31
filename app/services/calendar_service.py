"""Služby pre zostavenie kalendárneho pohľadu.

Vyčlenené z ``app/web/app.py``, aby webová vrstva ostala len tenkou
vrstvou spracovania HTTP požiadaviek.
"""

from calendar import monthrange
from datetime import date, timedelta


SHIFT_TYPE_CSS_CLASS = {
    "Ranná": "shift-morning",
    "Medzismena": "shift-mid",
    "Poobedná": "shift-afternoon",
    "Nočná": "shift-night",
}


def month_bounds(year, month):
    """Vráti (prvý_deň, posledný_deň) mesiaca ako ISO reťazce."""

    _, days_in_month = monthrange(year, month)

    first_day = date(year, month, 1).isoformat()
    last_day = date(year, month, days_in_month).isoformat()

    return first_day, last_day


def build_calendar_days(year, month):
    """Vráti zoznam dní na vykreslenie mriežky (None pre prázdne bunky)."""

    first_weekday, days_in_month = monthrange(year, month)

    calendar_days = [None] * first_weekday
    calendar_days.extend(range(1, days_in_month + 1))

    return calendar_days


def group_shifts_by_date(shifts):
    """Zoskupí smeny podľa dátumu (shift.shift_date) pre rýchle vykreslenie."""

    shifts_by_date = {}

    for shift in shifts:
        shifts_by_date.setdefault(shift.shift_date, []).append(shift)

    return shifts_by_date


def shift_css_class(shift_type):
    return SHIFT_TYPE_CSS_CLASS.get(shift_type, "shift-default")


def shifts_to_fullcalendar_events(shifts, draft_ids=None, unavailable_ids=None):
    """Prevedie riadky smien na udalosti pre FullCalendar (JS knižnicu).

    Ku každej udalosti pridá aj stav týždenného fondu hodín
    zamestnanca (``weeklyHours`` v ``extendedProps``) a CSS triedu
    navyše (``hours-near`` / ``hours-over``), aby sa v kalendári dalo
    vizuálne rozoznať, kto sa blíži alebo už prekročil svoj limit.

    ``draft_ids`` (množina ID smien v koncepte) označí rozpracované
    smeny triedou ``shift-draft``; ``None`` = nerozlišuje sa (pohľad
    zamestnanca, ktorý vidí len zverejnené). ``unavailable_ids`` (ID smien,
    ktoré sa prekrývajú s nedostupnosťou zamestnanca) označí smeny
    triedou ``shift-unavailable``.
    """

    from app.services.shift_service import (
        get_employee_weekly_hours_status,
        week_bounds,
    )

    events = []

    # Cache podľa (employee_id, pondelok_tyzdna), aby sa pri viacerých
    # smenách toho istého zamestnanca v tom istom týždni fond hodín
    # nepočítal opakovane.
    hours_status_cache = {}

    for shift in shifts:
        (
            shift_id,
            first_name,
            last_name,
            shift_date,
            start_time,
            end_time,
            shift_type,
            employee_id,
            department_id,
            department_name,
            created_at,
            employment_relationship_id,
            break_minutes,
            break_start_time,
        ) = shift

        # Nočná smena (koniec <= začiatok) v skutočnosti končí až
        # nasledujúci deň - inak by ju FullCalendar vykreslil so
        # záporným/nulovým trvaním.
        end_date = shift_date

        if end_time <= start_time:
            end_date = (
                date.fromisoformat(shift_date) + timedelta(days=1)
            ).isoformat()

        monday, _ = week_bounds(shift_date)
        cache_key = (employee_id, employment_relationship_id, monday)

        if cache_key not in hours_status_cache:
            hours_status_cache[cache_key] = get_employee_weekly_hours_status(
                employee_id, shift_date, employment_relationship_id
            )

        hours_status = hours_status_cache[cache_key]

        css_classes = [shift_css_class(shift_type)]

        is_draft = draft_ids is not None and shift_id in draft_ids

        if is_draft:
            css_classes.append("shift-draft")

        is_unavailable = (
            unavailable_ids is not None and shift_id in unavailable_ids
        )

        if is_unavailable:
            css_classes.append("shift-unavailable")

        if hours_status is not None and hours_status["status"] != "ok":
            css_classes.append(f"hours-{hours_status['status']}")

        events.append(
            {
                "id": shift_id,
                "title": f"{first_name} {last_name} ({shift_type})",
                "start": f"{shift_date}T{start_time}",
                "end": f"{end_date}T{end_time}",
                "extendedProps": {
                    "employeeId": employee_id,
                    "employeeName": f"{first_name} {last_name}",
                    "shiftType": shift_type,
                    "departmentId": department_id,
                    "departmentName": department_name,
                    "breakMinutes": break_minutes,
                    "breakStartTime": break_start_time,
                    "overnight": end_time <= start_time,
                    "weeklyHours": hours_status,
                    "draft": is_draft,
                    "unavailable": is_unavailable,
                },
                "className": " ".join(css_classes),
            }
        )

    return events
