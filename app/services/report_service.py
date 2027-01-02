"""Mesačný prehľad hodín (podklad pre mzdy).

Pre každého zamestnanca spočíta za mesiac: počet smien, odpracované
hodiny, z toho nočné (22:00-06:00), sobotné, nedeľné a hodiny počas
štátneho sviatku, a pracovné dni absencií (dovolenka, PN, OČR, náhradné
voľno) a orientačné sumy základnej mzdy a príplatkov.

Pravidlá výpočtu (uvádzajú sa aj v exporte):
  - smena patrí do mesiaca podľa DÁTUMU ZAČIATKU (nočná smena z 30. na
    1. sa počíta celá do mesiaca, v ktorom začala),
  - odpracované hodiny odpočítavajú evidovanú neplatenú prestávku,
  - nočné/sobotné/nedeľné/sviatočné hodiny sa určujú podľa skutočných
    kalendárnych dní, cez ktoré smena prechádza (nočná z piatka na
    sobotu má sobotné hodiny po polnoci); sobota/nedeľa a sviatok sa
    môžu prekrývať,
  - pracovný deň = pondelok až piatok mimo štátnych sviatkov (SR).
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.extensions import db
from app.orm_models import (
    EmploymentPayRate,
    EmploymentRelationship,
    EmploymentWorkSchedule,
)
from app.services.absence_service import get_absences_in_range
from app.services.calendar_service import month_bounds
from app.services.employee_service import get_employees
from app.services.holiday_service import (
    is_public_holiday,
    working_days_between,
)
from app.services.publish_service import get_draft_shift_ids
from app.services.shift_service import get_shifts_in_range
from app.services.shift_service.timing import (
    LOCAL_TIMEZONE,
    UTC,
    _local_datetime,
    shift_datetime_range,
    shift_work_intervals,
)
from app.services.text_utils import safe_cell

ABSENCE_COLUMNS = ["Dovolenka", "PN", "OČR", "Náhradné voľno"]
AGREEMENT_RELATIONSHIP_TYPES = {
    "dpc", "seasonal_dpc", "student_agreement", "work_agreement"
}

WEEKDAY_SHORT = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"]

# Zákonné hodinové minimá podľa oznámení MPSVR SR. Ak sa reportuje rok,
# pre ktorý suma ešte nie je známa, príplatky naviazané na minimum sa
# úmyselne neodhadujú.
MINIMUM_HOURLY_WAGES = {
    2024: Decimal("4.310"),
    2025: Decimal("4.690"),
    2026: Decimal("5.259"),
    2027: Decimal("5.586"),
}


def calculate_shift_pay(
    split, year, hourly_wage=None, average_hourly_earnings=None,
    night_work_risk=False, relationship_type="employment",
):
    """Vypočíta orientačnú základnú mzdu a zákonné minimálne príplatky.

    Sobota/nedeľa/noc vychádzajú z hodinovej minimálnej mzdy konkrétneho
    kalendárneho roka; sviatok z priemerného hodinového zárobku. Výpočet
    predpokladá výplatu sviatočného zvýhodnenia, nie náhradné voľno.
    """
    def amount(hours, rate):
        if rate is None:
            return None
        return float(Decimal(str(hours)) * rate)

    wage = Decimal(str(hourly_wage)) if hourly_wage is not None else None
    average = (
        Decimal(str(average_hourly_earnings))
        if average_hourly_earnings is not None else None
    )
    yearly = split.get("yearly") or {
        int(year): {
            key: split[key]
            for key in ("night", "saturday", "sunday", "holiday")
        }
    }

    def yearly_minimum_premium(key, percentage):
        total = Decimal(0)
        for work_year, hours_by_type in yearly.items():
            hours = hours_by_type[key]
            if not hours:
                continue
            minimum = MINIMUM_HOURLY_WAGES.get(int(work_year))
            if minimum is None:
                return None
            total += Decimal(str(hours)) * minimum * percentage
        return float(total)

    night_percentage = (
        None if night_work_risk is None
        else Decimal("0.50") if night_work_risk
        else Decimal("0.40")
    )
    night_premium = (
        None if night_percentage is None and split["night"]
        else yearly_minimum_premium("night", night_percentage or Decimal("0.40"))
    )
    saturday_premium = yearly_minimum_premium("saturday", Decimal("0.50"))
    sunday_premium = yearly_minimum_premium("sunday", Decimal("1.00"))
    if relationship_type not in AGREEMENT_RELATIONSHIP_TYPES:
        holiday_premium = amount(split["holiday"], average)
        holiday_complete = average is not None or split["holiday"] == 0
    else:
        holiday_premium = yearly_minimum_premium("holiday", Decimal("1.00"))
        holiday_complete = holiday_premium is not None
    night_complete = night_premium is not None or split["night"] == 0
    saturday_complete = (
        saturday_premium is not None or split["saturday"] == 0
    )
    sunday_complete = sunday_premium is not None or split["sunday"] == 0

    return {
        "base_wage": amount(split["total"], wage),
        "night_premium": night_premium,
        "saturday_premium": saturday_premium,
        "sunday_premium": sunday_premium,
        "holiday_premium": holiday_premium,
        "base_wage_complete": wage is not None or split["total"] == 0,
        "holiday_premium_complete": holiday_complete,
        "night_premium_complete": night_complete,
        "saturday_premium_complete": saturday_complete,
        "sunday_premium_complete": sunday_complete,
    }


def _overlap_hours(start, end, window_start, window_end):
    latest_start = max(start, window_start)
    earliest_end = min(end, window_end)
    if earliest_end <= latest_start:
        return 0.0
    return (earliest_end - latest_start).total_seconds() / 3600


def split_shift_hours(
    shift_date, start_time, end_time, break_minutes=0, break_start_time=None,
    include_yearly=False,
):
    """Rozdelí čistý odpracovaný čas na celok, noc, sobotu, nedeľu a sviatok.

    Časy sa vyhodnocujú v Europe/Bratislava, ale trvania sa počítajú v UTC.
    Prestávka sa odpočíta z konkrétneho časového intervalu; ak jej začiatok
    nie je zadaný, použije sa stred smeny.
    """

    shift_start, shift_end = shift_datetime_range(
        shift_date, start_time, end_time
    )
    work_intervals = shift_work_intervals(
        shift_date, start_time, end_time, break_minutes, break_start_time
    )
    result = {
        "total": sum(
            (end - start).total_seconds() for start, end in work_intervals
        ) / 3600,
        "night": 0.0,
        "saturday": 0.0,
        "sunday": 0.0,
        "holiday": 0.0,
    }
    if include_yearly:
        result["yearly"] = {}

    first_day = shift_start.astimezone(LOCAL_TIMEZONE).date()
    last_day = (shift_end - timedelta(microseconds=1)).astimezone(LOCAL_TIMEZONE).date()
    current_day = first_day

    while current_day <= last_day:
        next_day = current_day + timedelta(days=1)
        day_start = _local_datetime(current_day, "00:00").astimezone(UTC)
        day_end = _local_datetime(next_day, "00:00").astimezone(UTC)
        night_morning_end = _local_datetime(current_day, "06:00").astimezone(UTC)
        night_evening_start = _local_datetime(current_day, "22:00").astimezone(UTC)

        day_hours = 0.0
        night_hours = 0.0
        for work_start, work_end in work_intervals:
            day_hours += _overlap_hours(
                work_start, work_end, day_start, day_end
            )
            night_hours += _overlap_hours(
                work_start, work_end, day_start, night_morning_end
            )
            night_hours += _overlap_hours(
                work_start, work_end, night_evening_start, day_end
            )

        result["night"] += night_hours
        if current_day.weekday() == 5:
            result["saturday"] += day_hours
        elif current_day.weekday() == 6:
            result["sunday"] += day_hours
        holiday_hours = day_hours if is_public_holiday(current_day) else 0.0
        if holiday_hours:
            result["holiday"] += holiday_hours

        if include_yearly:
            yearly_day = result["yearly"].setdefault(
                current_day.year,
                {"night": 0.0, "saturday": 0.0, "sunday": 0.0, "holiday": 0.0},
            )
            yearly_day["night"] += night_hours
            if current_day.weekday() == 5:
                yearly_day["saturday"] += day_hours
            elif current_day.weekday() == 6:
                yearly_day["sunday"] += day_hours
            yearly_day["holiday"] += holiday_hours

        current_day = next_day

    return result


@dataclass
class EmployeeHours:
    employee_id: int
    name: str
    branch_name: str
    shifts: int = 0
    hours: float = 0.0
    night: float = 0.0
    saturday: float = 0.0
    sunday: float = 0.0
    holiday: float = 0.0
    base_wage: float = 0.0
    night_premium: float = 0.0
    saturday_premium: float = 0.0
    sunday_premium: float = 0.0
    holiday_premium: float = 0.0
    base_wage_complete: bool = True
    holiday_premium_complete: bool = True
    night_premium_complete: bool = True
    saturday_premium_complete: bool = True
    sunday_premium_complete: bool = True
    absence_days: dict = field(
        default_factory=lambda: {name: 0 for name in ABSENCE_COLUMNS}
    )
    fund_hours: float = 0.0
    holiday_reduction_hours: float = 0.0
    vacation_reduction_hours: float = 0.0
    adjusted_fund_hours: float = 0.0
    fund_complete: bool = True

    @property
    def total_premiums(self):
        return (
            self.night_premium + self.saturday_premium
            + self.sunday_premium + self.holiday_premium
        )

    @property
    def total_premiums_complete(self):
        return (
            self.holiday_premium_complete
            and self.night_premium_complete
            and self.saturday_premium_complete
            and self.sunday_premium_complete
        )


@dataclass
class HoursReport:
    year: int
    month: int
    working_days: int
    rows: list
    totals: EmployeeHours
    shift_details: list
    only_published: bool


def build_hours_report(year, month, branch_ids=None, only_published=False):
    """Zostaví mesačný prehľad hodín pre zamestnancov daných pobočiek
    (``None`` = všetky). Zamestnanci bez smeny a absencie v mesiaci sa
    neuvádzajú."""

    first_iso, last_iso = month_bounds(year, month)
    first_day = date.fromisoformat(first_iso)
    last_day = date.fromisoformat(last_iso)

    employees = {
        row.id: row for row in get_employees(branch_ids)
    }

    rows = {}

    def row_for(employee_id):
        if employee_id not in rows:
            employee = employees[employee_id]
            rows[employee_id] = EmployeeHours(
                employee_id=employee_id,
                name=f"{employee.first_name} {employee.last_name}",
                branch_name=employee.branch_name,
            )

        return rows[employee_id]

    shifts = get_shifts_in_range(
        first_iso, last_iso, branch_ids, published_only=only_published
    )
    draft_ids = get_draft_shift_ids(first_iso, last_iso, branch_ids)

    employee_ids = list(employees)
    relationships = db.session.execute(
        select(EmploymentRelationship).where(
            EmploymentRelationship.employee_id.in_(employee_ids)
        )
    ).scalars().all() if employee_ids else []
    relationships_by_id = {item.id: item for item in relationships}
    relationship_ids_for_fund = list(relationships_by_id)
    work_schedules = db.session.execute(
        select(EmploymentWorkSchedule)
        .where(
            EmploymentWorkSchedule.employment_relationship_id.in_(
                relationship_ids_for_fund
            )
        )
        .order_by(
            EmploymentWorkSchedule.employment_relationship_id,
            EmploymentWorkSchedule.valid_from,
        )
    ).scalars().all() if relationship_ids_for_fund else []
    schedules_by_relationship = {}
    for schedule in work_schedules:
        schedules_by_relationship.setdefault(
            schedule.employment_relationship_id, []
        ).append(schedule)
    default_relationship_ids = {
        item.employee_id: item.id for item in relationships if item.is_default == 1
    }
    relationship_ids = list(relationships_by_id)
    pay_rates = db.session.execute(
        select(EmploymentPayRate)
        .where(EmploymentPayRate.employment_relationship_id.in_(relationship_ids))
        .order_by(
            EmploymentPayRate.employment_relationship_id,
            EmploymentPayRate.valid_from,
        )
    ).scalars().all() if relationship_ids else []
    rates_by_relationship = {}
    for rate in pay_rates:
        rates_by_relationship.setdefault(
            rate.employment_relationship_id, []
        ).append(rate)

    def rate_for(relationship_id, shift_date):
        rates = rates_by_relationship.get(relationship_id, ())
        selected = None
        for rate in rates:
            if rate.valid_from <= shift_date:
                selected = rate
            else:
                break
        return selected

    details = []
    worked_dates_by_relationship = {}

    for shift in shifts:
        employee_id = shift.employee_id

        if employee_id not in employees:
            continue

        split = split_shift_hours(
            shift.shift_date, shift.start_time, shift.end_time,
            shift.break_minutes, shift.break_start_time, include_yearly=True,
        )
        row = row_for(employee_id)

        row.shifts += 1
        row.hours += split["total"]
        row.night += split["night"]
        row.saturday += split["saturday"]
        row.sunday += split["sunday"]
        row.holiday += split["holiday"]

        relationship_id = shift.employment_relationship_id
        if relationship_id is None:
            relationship_id = default_relationship_ids.get(employee_id)
        relationship = relationships_by_id.get(relationship_id)
        if relationship is not None and relationship.employee_id != employee_id:
            relationship = None
        if relationship is not None:
            worked_dates_by_relationship.setdefault(relationship.id, set()).add(
                shift.shift_date
            )
        pay_rate = rate_for(relationship.id, shift.shift_date) if relationship else None
        hourly_wage = pay_rate.hourly_wage if pay_rate else None
        average_earnings = (
            pay_rate.average_hourly_earnings if pay_rate else None
        )
        night_work_risk = bool(pay_rate.night_work_risk) if pay_rate else None
        relationship_type = (
            relationship.relationship_type if relationship else "employment"
        )
        pay = calculate_shift_pay(
            split, year, hourly_wage, average_earnings, night_work_risk,
            relationship_type,
        )
        for key in (
            "base_wage", "night_premium", "saturday_premium",
            "sunday_premium", "holiday_premium",
        ):
            value = pay[key]
            if value is not None:
                setattr(row, key, getattr(row, key) + value)
        row.base_wage_complete = (
            row.base_wage_complete and pay["base_wage_complete"]
        )
        row.holiday_premium_complete = (
            row.holiday_premium_complete and pay["holiday_premium_complete"]
        )
        row.night_premium_complete = (
            row.night_premium_complete and pay["night_premium_complete"]
        )
        row.saturday_premium_complete = (
            row.saturday_premium_complete and pay["saturday_premium_complete"]
        )
        row.sunday_premium_complete = (
            row.sunday_premium_complete and pay["sunday_premium_complete"]
        )

        shift_day = date.fromisoformat(shift.shift_date)

        details.append(
            {
                "name": row.name,
                "branch_name": row.branch_name,
                "date": shift.shift_date,
                "weekday": WEEKDAY_SHORT[shift_day.weekday()],
                "start": shift.start_time,
                "end": shift.end_time,
                "break_minutes": shift.break_minutes,
                "break_start": (
                    shift.break_start_time
                    or ("stred smeny" if shift.break_minutes else "-")
                ),
                "hours": split["total"],
                "night": split["night"],
                "saturday": split["saturday"],
                "sunday": split["sunday"],
                "holiday": split["holiday"],
                "employment_relationship": (
                    relationship.title if relationship else "—"
                ),
                "relationship_type": relationship_type,
                "pay_valid_from": pay_rate.valid_from if pay_rate else None,
                "hourly_wage": float(hourly_wage) if hourly_wage is not None else None,
                "average_hourly_earnings": (
                    float(average_earnings) if average_earnings is not None else None
                ),
                "base_wage": pay["base_wage"],
                "night_premium": pay["night_premium"],
                "saturday_premium": pay["saturday_premium"],
                "sunday_premium": pay["sunday_premium"],
                "holiday_premium": pay["holiday_premium"],
                "night_work_risk": night_work_risk,
                "shift_type": shift.shift_type,
                "department": shift.department_name or "",
                "status": "koncept" if shift.id in draft_ids else "zverejnená",
            }
        )

    vacation_dates_by_employee = {}
    for absence in get_absences_in_range(first_iso, last_iso, branch_ids):
        employee_id = absence.employee_id

        if employee_id not in employees:
            continue

        start = max(date.fromisoformat(absence.start_date), first_day)
        end = min(date.fromisoformat(absence.end_date), last_day)
        days = working_days_between(start, end)

        row = row_for(employee_id)
        key = absence.absence_type if absence.absence_type in ABSENCE_COLUMNS else None

        if key:
            row.absence_days[key] += days
        if absence.absence_type == "Dovolenka":
            vacation_dates = vacation_dates_by_employee.setdefault(
                employee_id, set()
            )
            current = start
            while current <= end:
                vacation_dates.add(current)
                current += timedelta(days=1)

    # Mesačný fond sa počíta samostatne pre každý pracovný vzťah a jeho
    # časovo platnú verziu. Sviatok a dovolenka sa odpočítajú iba v
    # pravidelný pracovný deň daného vzťahu; sviatok má prednosť pred dovolenkou.
    for employee_id, row in rows.items():
        for relationship in (
            item for item in relationships if item.employee_id == employee_id
        ):
            if relationship.weekly_hours is None:
                continue
            parsed_valid_from = (
                date.fromisoformat(relationship.valid_from)
                if relationship.valid_from else date.min
            )
            parsed_valid_to = (
                date.fromisoformat(relationship.valid_to)
                if relationship.valid_to else date.max
            )
            if parsed_valid_to < first_day or parsed_valid_from > last_day:
                continue
            schedules = schedules_by_relationship.get(relationship.id, ())
            if not schedules:
                if relationship.weekly_hours is not None:
                    row.fund_complete = False
                continue
            day = first_day
            while day <= last_day:
                if day < parsed_valid_from or day > parsed_valid_to:
                    day += timedelta(days=1)
                    continue
                active_schedule = None
                for schedule in schedules:
                    if schedule.valid_from <= day.isoformat():
                        active_schedule = schedule
                    else:
                        break
                if active_schedule is None:
                    row.fund_complete = False
                    day += timedelta(days=1)
                    continue
                weekdays = active_schedule.working_weekdays
                working_weekday_count = weekdays.count("1")
                if working_weekday_count and weekdays[day.weekday()] == "1":
                    daily_hours = active_schedule.weekly_hours / working_weekday_count
                    row.fund_hours += daily_hours
                    if is_public_holiday(day):
                        if day.isoformat() not in worked_dates_by_relationship.get(
                            relationship.id, set()
                        ):
                            row.holiday_reduction_hours += daily_hours
                    elif day in vacation_dates_by_employee.get(employee_id, set()):
                        row.vacation_reduction_hours += daily_hours
                day += timedelta(days=1)
        row.adjusted_fund_hours = max(
            0.0, row.fund_hours - row.holiday_reduction_hours
            - row.vacation_reduction_hours
        )

    ordered = sorted(
        rows.values(), key=lambda r: (r.name.split(" ", 1)[-1].casefold(), r.name.casefold())
    )

    totals = EmployeeHours(employee_id=0, name="Spolu", branch_name="")

    for row in ordered:
        totals.shifts += row.shifts
        totals.hours += row.hours
        totals.night += row.night
        totals.saturday += row.saturday
        totals.sunday += row.sunday
        totals.holiday += row.holiday
        totals.base_wage += row.base_wage
        totals.night_premium += row.night_premium
        totals.saturday_premium += row.saturday_premium
        totals.sunday_premium += row.sunday_premium
        totals.holiday_premium += row.holiday_premium
        totals.base_wage_complete = (
            totals.base_wage_complete and row.base_wage_complete
        )
        totals.holiday_premium_complete = (
            totals.holiday_premium_complete and row.holiday_premium_complete
        )
        totals.night_premium_complete = (
            totals.night_premium_complete and row.night_premium_complete
        )
        totals.saturday_premium_complete = (
            totals.saturday_premium_complete and row.saturday_premium_complete
        )
        totals.sunday_premium_complete = (
            totals.sunday_premium_complete and row.sunday_premium_complete
        )

        for name in ABSENCE_COLUMNS:
            totals.absence_days[name] += row.absence_days[name]
        totals.fund_hours += row.fund_hours
        totals.holiday_reduction_hours += row.holiday_reduction_hours
        totals.vacation_reduction_hours += row.vacation_reduction_hours
        totals.adjusted_fund_hours += row.adjusted_fund_hours
        totals.fund_complete = totals.fund_complete and row.fund_complete

    details.sort(
        key=lambda d: (
            d["name"].split(" ", 1)[-1].casefold(), d["date"], d["start"]
        )
    )

    return HoursReport(
        year=year,
        month=month,
        working_days=working_days_between(first_day, last_day),
        rows=ordered,
        totals=totals,
        shift_details=details,
        only_published=only_published,
    )


# ---------------------------------------------------------------------
# Exporty
# ---------------------------------------------------------------------

OVERVIEW_HEADERS = [
    "Zamestnanec",
    "Pobočka",
    "Smien",
    "Hodiny spolu",
    "Nočné (22-06)",
    "Sobota",
    "Nedeľa",
    "Sviatok (hod.)",
    "Základná mzda/odmena (€)",
    "Príplatok noc (€)",
    "Príplatok sobota (€)",
    "Príplatok nedeľa (€)",
    "Príplatok sviatok (€)",
    "Príplatky spolu (€)",
    "Dovolenka (prac. dní)",
    "PN (prac. dní)",
    "OČR (prac. dní)",
    "Náhradné voľno (prac. dní)",
    "Fond pred odpočtom (h)",
    "Sviatky - odpočet (h)",
    "Dovolenka - odpočet (h)",
    "Fond po odpočte (h)",
]

DETAIL_HEADERS = [
    "Zamestnanec",
    "Pobočka",
    "Dátum",
    "Deň",
    "Začiatok",
    "Koniec",
    "Prestávka (min)",
    "Začiatok prestávky",
    "Odpracované hodiny",
    "Nočné (22-06)",
    "Sobota",
    "Nedeľa",
    "Sviatok (hod.)",
    "Pracovný vzťah",
    "Typ pracovného vzťahu",
    "Mzdové údaje platné od",
    "Hodinová mzda/odmena (€)",
    "Priemerný zárobok (€)",
    "Základná mzda/odmena (€)",
    "Príplatok noc (€)",
    "Príplatok sobota (€)",
    "Príplatok nedeľa (€)",
    "Príplatok sviatok (€)",
    "Typ smeny",
    "Oddelenie",
    "Stav",
]

NOTES = [
    "Ako sa hodiny počítajú:",
    (
        "Smena patrí do mesiaca podľa dátumu jej začiatku (nočná smena z "
        "posledného dňa mesiaca sa počíta celá do tohto mesiaca)."
    ),
    (
        "Odpracované hodiny sú dĺžka smeny po odpočítaní evidovanej "
        "neplatenej prestávky."
    ),
    (
        "Ak začiatok prestávky nie je zadaný, systém ju pre rozdelenie "
        "príplatkov umiestni do stredu smeny."
    ),
    (
        "Časové výpočty používajú Europe/Bratislava a skutočný uplynutý čas "
        "vrátane zmien letného/zimného času."
    ),
    "Nočné hodiny: 22:00 - 06:00.",
    (
        "Orientačné minimálne príplatky: noc 40 % hodinovej minimálnej mzdy "
        "(50 % pri rizikovej nočnej práci), sobota 50 %, nedeľa 100 %. "
        "Pri pracovnom pomere sa sviatok počíta ako 100 % priemerného "
        "hodinového zárobku; pri dohodách najmenej ako hodinová minimálna "
        "mzda. Znížené sadzby "
        "dohodnuté podľa zákona, mzda vedúceho zamestnanca zohľadňujúca "
        "príplatky ani náhradné voľno za sviatok sa automaticky neposudzujú."
    ),
    (
        "Základná mzda/odmena je orientačný výpočet hodinová mzda/odmena × odpracované "
        "hodiny. Nie je náhradou mzdového výpočtu pri mesačnej mzde, "
        "náhradách mzdy alebo osobitných dohodách."
    ),
    (
        "Sobotné, nedeľné a sviatočné hodiny sa určujú podľa skutočných "
        "kalendárnych dní, cez ktoré smena prechádza (nočná z piatka na "
        "sobotu má sobotné hodiny po polnoci). Sobota/nedeľa a sviatok sa "
        "môžu prekrývať."
    ),
    (
        "Na pracoviskách s nočnými zmenami zákon určuje začiatok soboty "
        "a nedele osobitne podľa prvej rannej zmeny; tento prehľad zatiaľ "
        "používa kalendárne dni."
    ),
    (
        "Pracovný deň = pondelok až piatok mimo štátnych sviatkov SR; v "
        "absenciách sa počítajú pracovné dni, ktoré spadajú do mesiaca."
    ),
    (
        "Fond pracovného vzťahu sa počíta z časovo platného týždenného fondu "
        "a vybraných pravidelných pracovných dní. Sviatok a dovolenka znižujú "
        "fond iba vtedy, ak pripadnú na takýto deň a sviatok sa neodpočíta, "
        "ak sa v danom pracovnom vzťahu na sviatok odpracovala smena. Sviatok "
        "a dovolenka v "
        "rovnaký deň sa neodpočítajú dvakrát. Staršie obdobia pred prvým "
        "záznamom fondu sa označia ako nedostupné."
    ),
    "Prehľad je podklad - výsledné mzdové nároky určuje mzdová účtovníčka.",
]


def _overview_row(row):
    return [
        row.name,
        row.branch_name,
        row.shifts,
        round(row.hours, 2),
        round(row.night, 2),
        round(row.saturday, 2),
        round(row.sunday, 2),
        round(row.holiday, 2),
        round(row.base_wage, 2) if row.base_wage_complete else "—",
        round(row.night_premium, 2) if row.night_premium_complete else "—",
        round(row.saturday_premium, 2) if row.saturday_premium_complete else "—",
        round(row.sunday_premium, 2) if row.sunday_premium_complete else "—",
        round(row.holiday_premium, 2) if row.holiday_premium_complete else "—",
        round(row.total_premiums, 2) if row.total_premiums_complete else "—",
        *(row.absence_days[name] for name in ABSENCE_COLUMNS),
        round(row.fund_hours, 2) if row.fund_complete else "—",
        round(row.holiday_reduction_hours, 2) if row.fund_complete else "—",
        round(row.vacation_reduction_hours, 2) if row.fund_complete else "—",
        round(row.adjusted_fund_hours, 2) if row.fund_complete else "—",
    ]


def build_hours_workbook(report):
    """XLSX: listy Prehľad, Smeny (podklad k hodinám) a Poznámky."""

    import io

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    header_fill = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    workbook = Workbook()

    def fill_sheet(sheet, headers, data_rows, bold_last=False):
        for index, header in enumerate(headers, start=1):
            cell = sheet.cell(row=1, column=index, value=header)
            cell.font = header_font
            cell.fill = header_fill

        for row_number, values in enumerate(data_rows, start=2):
            for column, value in enumerate(values, start=1):
                sheet.cell(row=row_number, column=column, value=safe_cell(value))

        if bold_last and data_rows:
            for cell in sheet[len(data_rows) + 1]:
                cell.font = Font(bold=True)

        for index, header in enumerate(headers, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = max(
                len(header) + 2, 14
            )

        sheet.freeze_panes = "A2"

    overview = workbook.active
    overview.title = "Prehľad"
    fill_sheet(
        overview,
        OVERVIEW_HEADERS,
        [_overview_row(r) for r in report.rows] + [_overview_row(report.totals)],
        bold_last=True,
    )

    details = workbook.create_sheet("Smeny")
    fill_sheet(
        details,
        DETAIL_HEADERS,
        [
            [
                d["name"], d["branch_name"], d["date"], d["weekday"],
                d["start"], d["end"], d["break_minutes"], d["break_start"],
                round(d["hours"], 2),
                round(d["night"], 2), round(d["saturday"], 2),
                round(d["sunday"], 2), round(d["holiday"], 2),
                d["employment_relationship"], d["relationship_type"],
                d["pay_valid_from"] or "—",
                (
                    round(d["hourly_wage"], 4)
                    if d["hourly_wage"] is not None else "—"
                ),
                (
                    round(d["average_hourly_earnings"], 4)
                    if d["average_hourly_earnings"] is not None else "—"
                ),
                (
                    round(d["base_wage"], 2)
                    if d["base_wage"] is not None else "—"
                ),
                (
                    round(d["night_premium"], 2)
                    if d["night_premium"] is not None else "—"
                ),
                (
                    round(d["saturday_premium"], 2)
                    if d["saturday_premium"] is not None else "—"
                ),
                (
                    round(d["sunday_premium"], 2)
                    if d["sunday_premium"] is not None else "—"
                ),
                (
                    round(d["holiday_premium"], 2)
                    if d["holiday_premium"] is not None else "—"
                ),
                d["shift_type"], d["department"], d["status"],
            ]
            for d in report.shift_details
        ],
    )

    notes = workbook.create_sheet("Poznámky")
    notes.column_dimensions["A"].width = 120
    notes.cell(row=1, column=1, value=f"Prehľad hodín {report.month:02d}/{report.year}").font = Font(bold=True)

    scope_text = (
        "Zahrnuté sú len zverejnené smeny."
        if report.only_published
        else "Zahrnuté sú všetky smeny (aj koncepty)."
    )
    notes.cell(row=2, column=1, value=scope_text)
    notes.cell(row=3, column=1, value=f"Pracovných dní v mesiaci: {report.working_days}")

    for index, line in enumerate(NOTES, start=5):
        notes.cell(row=index, column=1, value=line)

    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    return buffer


def build_hours_csv(report):
    """CSV prehľadu (UTF-8 s BOM, oddeľovač ``;`` - Excel ho otvorí
    správne)."""

    import csv
    import io

    buffer = io.StringIO()
    buffer.write("\ufeff")

    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(OVERVIEW_HEADERS)

    for row in report.rows + [report.totals]:
        writer.writerow(
            [
                f"{value:.2f}".replace(".", ",") if isinstance(value, float) else safe_cell(value)
                for value in _overview_row(row)
            ]
        )

    return buffer.getvalue()
