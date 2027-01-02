"""Pravidlá a validácia smien: kolízie, odpočinok, fondy a absencie."""

import os
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app.extensions import db
from app.orm_models import Department, EmploymentWorkSchedule, Shift
from app.services.shift_service.timing import (
    default_break_minutes,
    default_break_start_time,
    has_night_work,
    max_work_minutes_in_any_24h,
    shift_datetime_range,
    shift_duration_hours,
    shift_gross_hours,
    shift_work_intervals,
    week_bounds,
)

# Minimálny odpočinok medzi dvomi po sebe idúcimi smenami (hodiny).
# Zákonník práce (§ 92) stanovuje spravidla 12 hodín nepretržitého
# denného odpočinku; zákonné výnimky majú vlastné podmienky a náhradný
# odpočinok. Konfigurácia je technická kontrola, nie povolenie obísť zákon.
MIN_REST_HOURS = float(os.environ.get("MIN_REST_HOURS", "12"))

# Historická technická poistka, nie úplný právny model priemerovania
# pracovného času. Hodnota je konfigurovateľná; nejde o pevný zákonný
# limit každého kalendárneho týždňa.
MAX_WEEKLY_HOURS_WITH_OVERTIME = float(
    os.environ.get("MAX_WEEKLY_HOURS_WITH_OVERTIME", "48")
)

# Konfigurovateľná technická poistka. Nie je univerzálnym právnym
# limitom všetkých pracovných režimov.
MAX_SHIFT_HOURS = float(os.environ.get("MAX_SHIFT_HOURS", "12"))

def has_shift_collision(
    employee_id,
    shift_date,
    start_time,
    end_time,
    exclude_shift_id=None,
):
    """Overí, či sa smena prekrýva s existujúcou smenou.

    Kontroluje aj prekrytie cez polnoc - preto sa najprv načítajú
    zamestnancove smeny v okolí daného dátumu (deň predtým a deň
    potom) a prekrytie sa vyhodnotí na skutočných ``datetime``
    intervaloch, nie len porovnaním textových časov v rámci
    jedného dňa.
    """

    new_start, new_end = shift_datetime_range(
        shift_date, start_time, end_time
    )

    base_day = date.fromisoformat(str(shift_date))
    window_start = (base_day - timedelta(days=1)).isoformat()
    window_end = (base_day + timedelta(days=2)).isoformat()

    query = select(
        Shift.id, Shift.shift_date, Shift.start_time, Shift.end_time
    ).where(
        Shift.employee_id == employee_id,
        Shift.shift_date.between(window_start, window_end),
    )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()

    for row in rows:
        existing_start, existing_end = shift_datetime_range(
            row[1], row[2], row[3]
        )

        if new_start < existing_end and new_end > existing_start:
            return True

    return False


def get_adjacent_shift_gaps(
    employee_id,
    shift_date,
    start_time,
    end_time,
    exclude_shift_id=None,
):
    """Vráti (odpočinok_pred, odpočinok_po) v hodinách - medzeru medzi
    touto smenou a najbližšou predchádzajúcou/nasledujúcou smenou
    toho istého zamestnanca.

    Pre stranu, kde žiadna susedná smena nie je (napr. úplne prvá
    naplánovaná smena), vráti na danej pozícii ``None``.
    """

    new_start, new_end = shift_datetime_range(
        shift_date, start_time, end_time
    )

    base_day = date.fromisoformat(str(shift_date))
    window_start = (base_day - timedelta(days=3)).isoformat()
    window_end = (base_day + timedelta(days=4)).isoformat()

    query = select(
        Shift.id, Shift.shift_date, Shift.start_time, Shift.end_time
    ).where(
        Shift.employee_id == employee_id,
        Shift.shift_date.between(window_start, window_end),
    )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()

    rest_before = None
    rest_after = None

    for row in rows:
        existing_start, existing_end = shift_datetime_range(
            row[1], row[2], row[3]
        )

        if existing_end <= new_start:
            gap = (new_start - existing_end).total_seconds() / 3600

            if rest_before is None or gap < rest_before:
                rest_before = gap

        elif existing_start >= new_end:
            gap = (existing_start - new_end).total_seconds() / 3600

            if rest_after is None or gap < rest_after:
                rest_after = gap

    return rest_before, rest_after


def get_scheduled_hours_in_week(
    employee_id,
    shift_date,
    exclude_shift_id=None,
):
    """Súčet hodín naplánovaných zamestnancovi v týždni daného dátumu."""

    monday, sunday = week_bounds(shift_date)

    query = select(
        Shift.shift_date, Shift.start_time, Shift.end_time,
        Shift.break_minutes, Shift.break_start_time,
    ).where(
        Shift.employee_id == employee_id,
        Shift.shift_date.between(monday, sunday),
    )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()

    return sum(
        shift_duration_hours(row[1], row[2], row[0], row[3], row[4])
        for row in rows
    )


def get_scheduled_hours_in_week_for_department(
    employee_id,
    department_id,
    shift_date,
    exclude_shift_id=None,
):
    """Súčet hodín naplánovaných zamestnancovi v týždni daného dátumu,
    ale len tých smien, ktoré majú nastavené KONKRÉTNE toto
    oddelenie (na kontrolu fondu hodín pridelených danému
    oddeleniu, nie celkového fondu zamestnanca)."""

    monday, sunday = week_bounds(shift_date)

    query = select(
        Shift.shift_date, Shift.start_time, Shift.end_time,
        Shift.break_minutes, Shift.break_start_time,
    ).where(
        Shift.employee_id == employee_id,
        Shift.department_id == department_id,
        Shift.shift_date.between(monday, sunday),
    )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()

    return sum(
        shift_duration_hours(row[1], row[2], row[0], row[3], row[4])
        for row in rows
    )


def get_scheduled_hours_in_week_for_relationship(
    employee_id,
    employment_relationship_id,
    shift_date,
    exclude_shift_id=None,
):
    """Súčet hodín v týždni pre jeden konkrétny pracovný vzťah."""

    monday, sunday = week_bounds(shift_date)

    query = select(
        Shift.shift_date, Shift.start_time, Shift.end_time,
        Shift.break_minutes, Shift.break_start_time,
    ).where(
        Shift.employee_id == employee_id,
        Shift.shift_date.between(monday, sunday),
    )

    if employment_relationship_id is None:
        query = query.where(Shift.employment_relationship_id.is_(None))
    else:
        query = query.where(
            Shift.employment_relationship_id == int(employment_relationship_id)
        )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()
    return sum(
        shift_duration_hours(row[1], row[2], row[0], row[3], row[4])
        for row in rows
    )


def _effective_relationship_weekly_limit(employee_id, employee, relationship):
    """Vráti správny fond pri zachovaní kompatibility starších záznamov.

    Pri jedinom pracovnom vzťahu zostáva Employee.weekly_hours
    autoritatívnym poľom pre staršie administračné operácie. Pri viacerých
    vzťahoch sa používa výhradne fond konkrétneho vybraného vzťahu; fond
    zamestnanca zostáva samostatný pre rozdelenie multiskillu.
    """

    from app.services.employment_service import (
        get_employee_employment_relationships,
    )

    relationships = get_employee_employment_relationships(employee_id)
    if len(relationships) <= 1:
        # Pri jedinom vzťahu predstavujú obe hodnoty ten istý fond:
        # Employee.weekly_hours zachováva kompatibilitu so staršími
        # administračnými/importnými operáciami a fond vzťahu je novým
        # explicitným nastavením. Použijeme konzervatívnejšiu hodnotu,
        # aby zmena jednej z nich nemohla neúmyselne zvýšiť limit.
        employee_limit = employee.weekly_hours
        relationship_limit = (
            relationship.weekly_hours if relationship is not None else None
        )
        available_limits = [
            float(value)
            for value in (employee_limit, relationship_limit)
            if value is not None
        ]
        return min(available_limits) if available_limits else None

    if relationship is not None:
        return relationship.weekly_hours
    return employee.weekly_hours


def _calendar_adjusted_weekly_limit(
    employee_id, relationship_id, shift_date, fallback_limit,
    candidate_work_date=None,
):
    """Upraví týždenný fond o sviatky a dovolenku podľa pracovného týždňa."""
    if relationship_id is None:
        return float(fallback_limit) if fallback_limit is not None else None

    from app.orm_models import Absence, EmploymentRelationship
    from app.services.employment_service import (
        get_employee_employment_relationships,
    )
    from app.services.holiday_service import is_public_holiday

    # Pri jedinom pracovnom vzťahu zostáva Employee.weekly_hours
    # kompatibilným autoritatívnym fondom pre staršie administračné/importné
    # operácie. Pri viacerých vzťahoch sa vždy použije fond konkrétneho
    # vzťahu a jeho časovo platného rozvrhu.
    use_legacy_employee_limit = (
        len(get_employee_employment_relationships(employee_id)) <= 1
    )

    relationship = db.session.get(EmploymentRelationship, relationship_id)
    if relationship is None:
        return float(fallback_limit) if fallback_limit is not None else None

    schedules = db.session.execute(
        select(EmploymentWorkSchedule)
        .where(
            EmploymentWorkSchedule.employment_relationship_id == relationship_id
        )
        .order_by(EmploymentWorkSchedule.valid_from, EmploymentWorkSchedule.id)
    ).scalars().all()
    if not schedules:
        return float(fallback_limit) if fallback_limit is not None else None

    monday_value, _ = week_bounds(shift_date)
    monday = date.fromisoformat(monday_value)
    valid_from = (
        date.fromisoformat(relationship.valid_from)
        if relationship.valid_from else date.min
    )
    valid_to = (
        date.fromisoformat(relationship.valid_to)
        if relationship.valid_to else date.max
    )
    week_end = monday + timedelta(days=6)
    vacation_rows = db.session.execute(
        select(Absence.start_date, Absence.end_date).where(
            Absence.employee_id == int(employee_id),
            Absence.absence_type == "Dovolenka",
            Absence.start_date <= week_end.isoformat(),
            Absence.end_date >= monday.isoformat(),
        )
    ).all()
    vacation_dates = set()
    for start_value, end_value in vacation_rows:
        start_day = max(date.fromisoformat(start_value), monday)
        end_day = min(date.fromisoformat(end_value), week_end)
        current_day = start_day
        while current_day <= end_day:
            vacation_dates.add(current_day.isoformat())
            current_day += timedelta(days=1)

    holiday_shift_query = select(Shift.shift_date).where(
        Shift.employee_id == int(employee_id),
        Shift.shift_date.between(monday.isoformat(), week_end.isoformat()),
    )
    if relationship.is_default == 1:
        holiday_shift_query = holiday_shift_query.where(
            (Shift.employment_relationship_id == relationship_id)
            | (Shift.employment_relationship_id.is_(None))
        )
    else:
        holiday_shift_query = holiday_shift_query.where(
            Shift.employment_relationship_id == relationship_id
        )
    worked_holiday_dates = set(
        db.session.execute(holiday_shift_query).scalars().all()
    )
    if candidate_work_date is not None:
        worked_holiday_dates.add(str(candidate_work_date))

    total = 0.0

    for offset in range(7):
        day = monday + timedelta(days=offset)
        if day < valid_from or day > valid_to:
            continue
        active_schedule = None
        for schedule in schedules:
            if schedule.valid_from <= day.isoformat():
                active_schedule = schedule
            else:
                break
        if active_schedule is None:
            # Bez historického nastavenia sa radšej zachová pôvodný limit,
            # než by sa neznámy rozvrh odhadoval.
            return float(fallback_limit) if fallback_limit is not None else None

        weekdays = active_schedule.working_weekdays
        weekday_count = weekdays.count("1")
        if not weekday_count or weekdays[day.weekday()] != "1":
            continue
        weekly_hours = (
            fallback_limit
            if use_legacy_employee_limit
            else active_schedule.weekly_hours
        )
        daily_hours = float(weekly_hours) / weekday_count
        is_vacation = day.isoformat() in vacation_dates
        worked_on_holiday = day.isoformat() in worked_holiday_dates
        if (not is_public_holiday(day) or worked_on_holiday) and not is_vacation:
            total += daily_hours

    return round(max(0.0, total), 4)


def get_employee_weekly_hours_status(
    employee_id, shift_date, employment_relationship_id=None
):
    """Vráti upravený stav fondu konkrétneho vzťahu v danom týždni.

    Sviatok bez odpracovanej smeny a schválená dovolenka v pravidelný
    pracovný deň znižujú limit. Pri sviatočnej smene sa limit neznižuje.
    Ak osoba ešte nemá historické nastavenie rozvrhu, zachová sa pôvodný
    limit bez odhadovania pracovných dní.
    """

    from app.services.employee_service import get_employee
    from app.services.employment_service import (
        get_employment_relationship,
        resolve_employment_relationship_id,
    )

    employee = get_employee(employee_id)
    if employee is None:
        return None

    try:
        relationship_id = resolve_employment_relationship_id(
            employee_id, employment_relationship_id, on_date=shift_date
        )
    except ValueError:
        return None

    relationship = (
        get_employment_relationship(relationship_id)
        if relationship_id is not None else None
    )
    limit_value = _effective_relationship_weekly_limit(
        employee_id, employee, relationship
    )
    if limit_value is None:
        return None
    limit = _calendar_adjusted_weekly_limit(
        employee_id, relationship_id, shift_date, limit_value
    )
    if limit is None:
        return None
    used = get_scheduled_hours_in_week_for_relationship(
        employee_id, relationship_id, shift_date
    )
    percent = (used / limit * 100) if limit else (100 if used else 0)

    if percent > 100:
        status = "over"
    elif percent >= 80:
        status = "near"
    else:
        status = "ok"

    return {
        "used": round(used, 1),
        "limit": round(limit, 1),
        "percent": round(percent, 1),
        "status": status,
    }


def _age_on(birth_date, shift_date):
    if not birth_date:
        return None
    try:
        born = date.fromisoformat(str(birth_date))
        day = date.fromisoformat(str(shift_date))
    except (TypeError, ValueError):
        return None
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def _minor_work_intervals(employee_id, shift_date, candidate, exclude_shift_id=None):
    day = date.fromisoformat(str(shift_date))
    query = select(
        Shift.id, Shift.shift_date, Shift.start_time, Shift.end_time,
        Shift.break_minutes, Shift.break_start_time,
    ).where(
        Shift.employee_id == employee_id,
        Shift.shift_date.between(
            (day - timedelta(days=2)).isoformat(),
            (day + timedelta(days=2)).isoformat(),
        ),
    )
    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)
    intervals = list(candidate)
    for row in db.session.execute(query).all():
        intervals.extend(
            shift_work_intervals(row[1], row[2], row[3], row[4], row[5])
        )
    return intervals


def validate_shift(
    employee_id,
    shift_date,
    start_time,
    end_time,
    department_id=None,
    exclude_shift_id=None,
    employment_relationship_id=None,
    break_minutes=None,
    break_start_time=None,
):
    """Overí biznis pravidlá pre smenu a vráti zoznam chybových hlášok.

    Prázdny zoznam znamená, že smenu je možné uložiť.
    """

    from app.services.absence_service import get_employee_absence_on_date
    from app.services.employee_department_service import (
        get_employee_department_ids,
        get_employee_department_weekly_hours,
    )
    from app.services.employee_service import get_employee

    errors = []
    employee = get_employee(employee_id)
    age = _age_on(employee.birth_date, shift_date) if employee is not None else None
    is_minor = age is not None and age < 18
    required_rest_hours = max(MIN_REST_HOURS, 14 if is_minor else 0)

    if not start_time or not end_time or start_time == end_time:
        errors.append(
            "Začiatok a koniec smeny sa nemôžu zhodovať."
        )
        # Ostatné kontroly pri neplatnom čase nemajú zmysel.
        return errors

    try:
        gross_duration = shift_gross_hours(shift_date, start_time, end_time)
        if break_minutes is None:
            break_minutes = default_break_minutes(
                shift_date, start_time, end_time,
                employee.birth_date if employee is not None else None,
            )
        if break_minutes and not break_start_time:
            break_start_time = default_break_start_time(
                shift_date, start_time, end_time, break_minutes
            )
        new_duration = shift_duration_hours(
            start_time, end_time, shift_date, break_minutes, break_start_time
        )
    except ValueError as error:
        return [str(error)]

    if has_shift_collision(
        employee_id,
        shift_date,
        start_time,
        end_time,
        exclude_shift_id=exclude_shift_id,
    ):
        errors.append(
            "Zamestnanec už má v tomto čase inú smenu."
        )

    rest_before, rest_after = get_adjacent_shift_gaps(
        employee_id,
        shift_date,
        start_time,
        end_time,
        exclude_shift_id=exclude_shift_id,
    )

    if rest_before is not None and rest_before < required_rest_hours:
        errors.append(
            f"Medzi touto a predchádzajúcou smenou zamestnanca je len "
            f"{rest_before:.1f} h odpočinku (Zákonník práce vyžaduje "
            f"aspoň {required_rest_hours:.0f} h)."
        )

    if rest_after is not None and rest_after < required_rest_hours:
        errors.append(
            f"Medzi touto a nasledujúcou smenou zamestnanca je len "
            f"{rest_after:.1f} h odpočinku (Zákonník práce vyžaduje "
            f"aspoň {required_rest_hours:.0f} h)."
        )


    absence = get_employee_absence_on_date(employee_id, shift_date)

    if absence is None and end_time <= start_time:
        # Nočná smena - kontrolujeme aj deň, do ktorého presahuje
        # (napr. absencia platná len na "nasledujúci" deň by sa inak
        # neodhalila, keďže smena je evidovaná pod dňom ZAČIATKU).
        next_date = (
            datetime.strptime(shift_date, "%Y-%m-%d") + timedelta(days=1)
        ).strftime("%Y-%m-%d")

        absence = get_employee_absence_on_date(employee_id, next_date)

    if absence is not None:
        errors.append(
            f"Zamestnanec má na tento deň schválenú neprítomnosť "
            f"({absence.absence_type})."
        )

    if gross_duration > MAX_SHIFT_HOURS:
        errors.append(
            f"Smena je dlhšia ako nastavený technický limit "
            f"{MAX_SHIFT_HOURS:g} h (zadaná dĺžka {gross_duration:.1f} h)."
        )

    if is_minor:
        if has_night_work(
            shift_date, start_time, end_time, break_minutes, break_start_time
        ):
            errors.append(
                "Mladistvému zamestnancovi nemožno naplánovať nočnú prácu. "
                "Zákonná výnimka pre odbornú prípravu nie je v aplikácii "
                "modelovaná."
            )
        candidate_intervals = shift_work_intervals(
            shift_date, start_time, end_time, break_minutes, break_start_time
        )
        rolling_intervals = _minor_work_intervals(
            employee_id, shift_date, candidate_intervals, exclude_shift_id
        )
        if max_work_minutes_in_any_24h(rolling_intervals) > 8 * 60:
            errors.append(
                "Mladistvý by prekročil 8 hodín práce v niektorom "
                "24-hodinovom období."
            )
    already_scheduled_total = get_scheduled_hours_in_week(
        employee_id,
        shift_date,
        exclude_shift_id=exclude_shift_id,
    )
    if is_minor:
        minor_weekly_limit = 30 if age <= 16 else 37.5
        if already_scheduled_total + new_duration > minor_weekly_limit:
            errors.append(
                "Mladistvý by prekročil osobitný týždenný limit "
                f"{minor_weekly_limit:g} h (vrátane smien evidovaných v aplikácii)."
            )

    # Fond sa kontroluje samostatne pre vybraný pracovný vzťah.
    # Kolízie a odpočinok vyššie zostávajú na úrovni osoby, pretože
    # človek nemôže pracovať súčasne v dvoch pracovných vzťahoch.
    from app.services.employment_service import (
        get_employment_relationship,
        resolve_employment_relationship_id,
    )

    try:
        resolved_relationship_id = resolve_employment_relationship_id(
            employee_id, employment_relationship_id, on_date=shift_date
        )
    except ValueError as error:
        errors.append(str(error))
        resolved_relationship_id = None
        relationship_valid = False
    else:
        relationship_valid = True

    relationship = (
        get_employment_relationship(resolved_relationship_id)
        if resolved_relationship_id is not None else None
    )
    relationship_limit = (
        _effective_relationship_weekly_limit(
            employee_id, employee, relationship
        )
        if employee is not None else None
    )
    relationship_limit = (
        _calendar_adjusted_weekly_limit(
            employee_id, resolved_relationship_id, shift_date,
            relationship_limit, candidate_work_date=str(shift_date),
        )
        if relationship_limit is not None else None
    )
    already_scheduled_for_relationship = (
        get_scheduled_hours_in_week_for_relationship(
            employee_id,
            resolved_relationship_id,
            shift_date,
            exclude_shift_id=exclude_shift_id,
        )
    )

    if relationship_valid and relationship_limit is not None:
        weekly_limit = float(relationship_limit)
        if already_scheduled_for_relationship + new_duration > weekly_limit:
            errors.append(
                "Smena prekračuje týždenný pracovný fond vybraného "
                "pracovného vzťahu "
                f"({already_scheduled_for_relationship + new_duration:.1f} h "
                f"z {weekly_limit:.1f} h)."
            )

    if already_scheduled_total + new_duration > MAX_WEEKLY_HOURS_WITH_OVERTIME:
        errors.append(
            "Smena prekračuje nastavený týždenný kontrolný limit "
            "pracovného času vrátane nadčasov (technická poistka, nie "
            "samostatné právne posúdenie priemerovania) "
            f"({already_scheduled_total + new_duration:.1f} h "
            f"z max. {MAX_WEEKLY_HOURS_WITH_OVERTIME:.0f} h)."
        )

    if department_id:
        department = db.session.get(Department, int(department_id))

        if (
            department is not None
            and employee is not None
            and department.branch_id != employee.branch_id
        ):
            errors.append(
                "Oddelenie patrí do inej pobočky než zamestnanec."
            )

        allowed_department_ids = get_employee_department_ids(
            employee_id
        )

        if int(department_id) not in allowed_department_ids:
            errors.append(
                "Zamestnanec nie je priradený k vybranému oddeleniu."
            )
        else:
            # Kontrola fondu hodín pridelených PRÁVE TOMUTO oddeleniu
            # (nie len celkového fondu zamestnanca) - zamestnanec
            # môže mať napr. 40 h celkovo, z toho 20 h vo Výrobe a
            # 20 h v Sklade, a 30 h smien vo Výrobe by síce vošlo do
            # celku, ale prekročilo by jeho podiel vo Výrobe.
            department_limit = get_employee_department_weekly_hours(
                employee_id, int(department_id)
            )

            if department_limit is not None:
                department_already_scheduled = (
                    get_scheduled_hours_in_week_for_department(
                        employee_id,
                        int(department_id),
                        shift_date,
                        exclude_shift_id=exclude_shift_id,
                    )
                )

                if (
                    department_already_scheduled + new_duration
                    > float(department_limit)
                ):
                    errors.append(
                        "Smena prekračuje týždenný fond hodín "
                        "zamestnanca pre toto oddelenie "
                        f"({department_already_scheduled + new_duration:.1f}"
                        f" h z {float(department_limit):.1f} h)."
                    )

    return errors
