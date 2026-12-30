"""Pravidlá a validácia smien (kolízie, odpočinok, týždenný fond, oddelenia, absencie)."""

import os
from datetime import datetime, timedelta

from sqlalchemy import select

from app.extensions import db
from app.orm_models import Department, Shift
from app.services.shift_service.timing import (
    shift_datetime_range,
    shift_duration_hours,
    week_bounds,
)

# Minimálny odpočinok medzi dvomi po sebe idúcimi smenami (hodiny).
# Zákonník práce (§ 92) vyžaduje spravidla 12 hodín nepretržitého
# odpočinku počas 24 hodín (v niektorých prevádzkach/dohodou možno
# skrátiť až na 8 h s náhradným odpočinkom) - preto je to
# nastaviteľné cez premennú prostredia, predvolene 12.
MIN_REST_HOURS = float(os.environ.get("MIN_REST_HOURS", 12))

# Historická technická poistka, nie úplný právny model priemerovania
# pracovného času. Hodnota je konfigurovateľná; nejde o pevný zákonný
# limit každého kalendárneho týždňa.
MAX_WEEKLY_HOURS_WITH_OVERTIME = float(
    os.environ.get("MAX_WEEKLY_HOURS_WITH_OVERTIME", 48)
)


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

    window_start = (new_start - timedelta(days=1)).date().isoformat()
    window_end = (new_end + timedelta(days=1)).date().isoformat()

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

    window_start = (new_start - timedelta(days=3)).date().isoformat()
    window_end = (new_end + timedelta(days=3)).date().isoformat()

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

    query = select(Shift.start_time, Shift.end_time).where(
        Shift.employee_id == employee_id,
        Shift.shift_date.between(monday, sunday),
    )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()

    return sum(shift_duration_hours(row[0], row[1]) for row in rows)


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

    query = select(Shift.start_time, Shift.end_time).where(
        Shift.employee_id == employee_id,
        Shift.department_id == department_id,
        Shift.shift_date.between(monday, sunday),
    )

    if exclude_shift_id is not None:
        query = query.where(Shift.id != exclude_shift_id)

    rows = db.session.execute(query).all()

    return sum(shift_duration_hours(row[0], row[1]) for row in rows)


def get_scheduled_hours_in_week_for_relationship(
    employee_id,
    employment_relationship_id,
    shift_date,
    exclude_shift_id=None,
):
    """Súčet hodín v týždni pre jeden konkrétny pracovný vzťah."""

    monday, sunday = week_bounds(shift_date)

    query = select(Shift.start_time, Shift.end_time).where(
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
    return sum(shift_duration_hours(row[0], row[1]) for row in rows)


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
        if employee.weekly_hours is not None:
            return employee.weekly_hours
        return relationship.weekly_hours if relationship is not None else None

    if relationship is not None:
        return relationship.weekly_hours
    return employee.weekly_hours


def get_employee_weekly_hours_status(
    employee_id, shift_date, employment_relationship_id=None
):
    """Vráti stav fondu pre konkrétny pracovný vzťah v danom týždni.

    Ak osoba ešte nemá pracovný vzťah (starý/importovaný záznam),
    zachová sa pôvodná kontrola fondu zamestnanca.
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

    limit = float(limit_value)
    used = get_scheduled_hours_in_week_for_relationship(
        employee_id, relationship_id, shift_date
    )
    percent = (used / limit * 100) if limit else 0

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


def validate_shift(
    employee_id,
    shift_date,
    start_time,
    end_time,
    department_id=None,
    exclude_shift_id=None,
    employment_relationship_id=None,
):
    """Overí biznis pravidlá pre smenu a vráti zoznam chybových hlášok.

    Prázdny zoznam znamená, že smenu je možné uložiť.
    """

    from app.services.employee_service import get_employee
    from app.services.employee_department_service import (
        get_employee_department_ids,
        get_employee_department_weekly_hours,
    )
    from app.services.absence_service import get_employee_absence_on_date

    errors = []

    if not start_time or not end_time or start_time == end_time:
        errors.append(
            "Začiatok a koniec smeny sa nemôžu zhodovať."
        )
        # Ostatné kontroly pri neplatnom čase nemajú zmysel.
        return errors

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

    if rest_before is not None and rest_before < MIN_REST_HOURS:
        errors.append(
            f"Medzi touto a predchádzajúcou smenou zamestnanca je len "
            f"{rest_before:.1f} h odpočinku (Zákonník práce vyžaduje "
            f"aspoň {MIN_REST_HOURS:.0f} h)."
        )

    if rest_after is not None and rest_after < MIN_REST_HOURS:
        errors.append(
            f"Medzi touto a nasledujúcou smenou zamestnanca je len "
            f"{rest_after:.1f} h odpočinku (Zákonník práce vyžaduje "
            f"aspoň {MIN_REST_HOURS:.0f} h)."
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

    employee = get_employee(employee_id)

    new_duration = shift_duration_hours(start_time, end_time)
    already_scheduled_total = get_scheduled_hours_in_week(
        employee_id,
        shift_date,
        exclude_shift_id=exclude_shift_id,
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
