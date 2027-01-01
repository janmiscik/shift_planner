"""Mesačný prehľad hodín (podklad pre mzdy).

Pre každého zamestnanca spočíta za mesiac: počet smien, odpracované
hodiny, z toho nočné (22:00-06:00), sobotné, nedeľné a hodiny počas
štátneho sviatku, a pracovné dni absencií (dovolenka, PN, OČR, náhradné
voľno).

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

WEEKDAY_SHORT = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"]


def _overlap_hours(start, end, window_start, window_end):
    latest_start = max(start, window_start)
    earliest_end = min(end, window_end)
    if earliest_end <= latest_start:
        return 0.0
    return (earliest_end - latest_start).total_seconds() / 3600


def split_shift_hours(
    shift_date, start_time, end_time, break_minutes=0, break_start_time=None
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
        if is_public_holiday(current_day):
            result["holiday"] += day_hours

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
    absence_days: dict = field(
        default_factory=lambda: {name: 0 for name in ABSENCE_COLUMNS}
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

    details = []

    for shift in shifts:
        employee_id = shift.employee_id

        if employee_id not in employees:
            continue

        split = split_shift_hours(
            shift.shift_date, shift.start_time, shift.end_time,
            shift.break_minutes, shift.break_start_time,
        )
        row = row_for(employee_id)

        row.shifts += 1
        row.hours += split["total"]
        row.night += split["night"]
        row.saturday += split["saturday"]
        row.sunday += split["sunday"]
        row.holiday += split["holiday"]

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
                "shift_type": shift.shift_type,
                "department": shift.department_name or "",
                "status": "koncept" if shift.id in draft_ids else "zverejnená",
            }
        )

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

        for name in ABSENCE_COLUMNS:
            totals.absence_days[name] += row.absence_days[name]

    details.sort(key=lambda d: (d["name"].split(" ", 1)[-1].casefold(), d["date"], d["start"]))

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
    "Sviatok",
    "Dovolenka (prac. dní)",
    "PN (prac. dní)",
    "OČR (prac. dní)",
    "Náhradné voľno (prac. dní)",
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
    "Sviatok",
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
        "Sobotné, nedeľné a sviatočné hodiny sa určujú podľa skutočných "
        "kalendárnych dní, cez ktoré smena prechádza (nočná z piatka na "
        "sobotu má sobotné hodiny po polnoci). Sobota/nedeľa a sviatok sa "
        "môžu prekrývať."
    ),
    (
        "Pracovný deň = pondelok až piatok mimo štátnych sviatkov SR; v "
        "absenciách sa počítajú pracovné dni, ktoré spadajú do mesiaca."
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
        *(row.absence_days[name] for name in ABSENCE_COLUMNS),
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
