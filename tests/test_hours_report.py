"""Testy mesačného prehľadu hodín, sviatkov a rozdelenia hodín smeny."""

import csv
import io
import re
from datetime import date
from io import BytesIO

import pytest

from app.services.holiday_service import (
    easter_sunday,
    is_public_holiday,
    is_working_day,
    slovak_public_holidays,
    working_days_between,
)
from app.services.report_service import calculate_shift_pay, split_shift_hours

# ---------------------------------------------------------------------
# Sviatky a pracovné dni
# ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "year, expected",
    [
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
        (2030, date(2030, 4, 21)),
    ],
)
def test_easter_sunday(year, expected):
    assert easter_sunday(year) == expected


def test_slovak_public_holidays_2026():
    holidays = slovak_public_holidays(2026)

    assert len(holidays) == 11
    assert holidays[date(2026, 4, 3)] == "Veľký piatok"
    assert holidays[date(2026, 4, 6)] == "Veľkonočný pondelok"

    for month, day in [
        (1, 1), (1, 6), (5, 1), (7, 5), (8, 29), (11, 1),
        (12, 24), (12, 25), (12, 26),
    ]:
        assert date(2026, month, day) in holidays

    # V roku 2026 sú 8. máj a 15. september pracovnými dňami.
    # 1. september a 17. november nie sú dňami pracovného pokoja.
    for month, day in [(5, 8), (9, 1), (9, 15), (11, 17)]:
        assert date(2026, month, day) not in holidays

    assert not is_public_holiday(date(2026, 4, 5))  # Veľkonočná nedeľa nie je v zozname


def test_slovak_public_holidays_historical_and_2027_rules():
    holidays_2024 = slovak_public_holidays(2024)
    holidays_2025 = slovak_public_holidays(2025)
    holidays_2027 = slovak_public_holidays(2027)

    # 17. november prestal byť dňom pracovného pokoja od roku 2025.
    assert date(2024, 11, 17) in holidays_2024
    assert date(2025, 11, 17) not in holidays_2025
    assert date(2027, 11, 17) not in holidays_2027

    # 8. máj a 15. september sa po výnimke v roku 2026 vracajú.
    assert date(2025, 5, 8) in holidays_2025
    assert date(2025, 9, 15) in holidays_2025
    assert date(2027, 5, 8) in holidays_2027
    assert date(2027, 9, 15) in holidays_2027

    # 1. september nie je dňom pracovného pokoja.
    assert date(2024, 9, 1) not in holidays_2024
    assert date(2027, 9, 1) not in holidays_2027


def test_slovak_public_holidays_2027_complete_calendar():
    holidays = slovak_public_holidays(2027)

    # V roku 2027 sa uplatňuje bežný režim: 8. máj a 15. september
    # sú opäť dňami pracovného pokoja. Spolu je ich v kalendári 13.
    assert len(holidays) == 13
    assert holidays[date(2027, 5, 8)] == "Deň víťazstva nad fašizmom"
    assert holidays[date(2027, 9, 15)] == "Sedembolestná Panna Mária"

    # Štátne sviatky 1. september a 17. november nie sú dňami pracovného pokoja.
    assert date(2027, 9, 1) not in holidays
    assert date(2027, 11, 17) not in holidays

    # 18. september je pamätný deň, nie deň pracovného pokoja.
    assert date(2027, 9, 18) not in holidays

    # 15. september 2027 je streda a znižuje počet pracovných dní v septembri.
    assert not is_working_day(date(2027, 9, 15))
    assert working_days_between(date(2027, 9, 1), date(2027, 9, 30)) == 21


def test_working_days():
    assert is_working_day(date(2026, 9, 1))          # utorok - pracovný deň
    assert is_working_day(date(2026, 9, 15))         # výnimka pre rok 2026
    assert not is_working_day(date(2026, 9, 5))      # sobota

    assert working_days_between(date(2026, 9, 1), date(2026, 9, 4)) == 4
    assert working_days_between(date(2026, 9, 5), date(2026, 9, 6)) == 0
    assert working_days_between(date(2026, 9, 7), date(2026, 9, 7)) == 1
    assert working_days_between(date(2026, 9, 10), date(2026, 9, 9)) == 0
    assert working_days_between(date(2026, 9, 1), date(2026, 9, 30)) == 22


# ---------------------------------------------------------------------
# Rozdelenie hodín smeny
# ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "shift_date, start, end, total, night, saturday, sunday, holiday",
    [
        ("2026-09-07", "06:00", "14:00", 8, 0, 0, 0, 0),      # pondelok cez deň
        ("2026-09-04", "22:00", "06:00", 8, 8, 6, 0, 0),      # piatok -> sobota
        ("2026-09-05", "22:00", "06:00", 8, 8, 2, 6, 0),      # sobota -> nedeľa
        ("2026-09-06", "22:00", "06:00", 8, 8, 0, 2, 0),      # nedeľa -> pondelok
        ("2026-09-01", "06:00", "14:00", 8, 0, 0, 0, 0),      # 1. september nie je deň pracovného pokoja
        ("2026-08-31", "22:00", "06:00", 8, 8, 0, 0, 0),      # noc pred pracovným dňom
        ("2026-09-01", "22:00", "06:00", 8, 8, 0, 0, 0),      # noc z pracovného dňa
        ("2026-09-07", "18:00", "23:00", 5, 1, 0, 0, 0),      # večer, 1 h nočná
        ("2026-09-07", "04:00", "12:00", 8, 2, 0, 0, 0),      # skoro ráno, 2 h nočné
        ("2026-09-07", "00:00", "08:00", 8, 6, 0, 0, 0),      # od polnoci
        ("2026-09-07", "06:00", "06:00", 24, 8, 0, 0, 0),     # rovnaký čas = 24 h
        ("2026-09-05", "10:00", "10:30", 0.5, 0, 0.5, 0, 0),  # krátka smena v sobotu
    ],
)
def test_split_shift_hours(shift_date, start, end, total, night, saturday, sunday, holiday):
    result = split_shift_hours(shift_date, start, end)

    assert result == pytest.approx(
        {"total": total, "night": night, "saturday": saturday,
         "sunday": sunday, "holiday": holiday}
    )


@pytest.mark.parametrize(
    "year, night_risk, expected_night",
    [
        (2027, False, 17.88),
        (2027, True, 22.34),
    ],
)
def test_shift_premium_amounts_use_year_minimum_wage_and_night_risk(
    year, night_risk, expected_night
):
    split = {
        "total": 8.0, "night": 8.0, "saturday": 6.0,
        "sunday": 0.0, "holiday": 0.0,
    }
    result = calculate_shift_pay(
        split, year, hourly_wage=10, average_hourly_earnings=12.5,
        night_work_risk=night_risk,
    )

    assert result["base_wage"] == pytest.approx(80.0)
    assert result["night_premium"] == pytest.approx(
        8 * 5.586 * (0.5 if night_risk else 0.4)
    )
    assert round(result["night_premium"], 2) == expected_night
    assert result["saturday_premium"] == pytest.approx(6 * 5.586 * 0.5)
    assert result["holiday_premium"] == 0.0


def test_night_premium_uses_minimum_wage_for_each_calendar_year():
    split = split_shift_hours(
        "2026-12-31", "22:00", "06:00", include_yearly=True
    )
    result = calculate_shift_pay(
        split, 2026, hourly_wage=10, average_hourly_earnings=12.5,
        night_work_risk=False,
    )
    expected_night = 2 * 5.259 * 0.4 + 6 * 5.586 * 0.4
    assert result["night_premium"] == pytest.approx(expected_night)
    assert result["holiday_premium"] == pytest.approx(6 * 12.5)


def test_holiday_premium_uses_average_hourly_earnings():
    split = {
        "total": 8.0, "night": 0.0, "saturday": 0.0,
        "sunday": 0.0, "holiday": 8.0,
    }
    result = calculate_shift_pay(
        split, 2027, hourly_wage=10, average_hourly_earnings=12.5
    )
    assert result["base_wage"] == pytest.approx(80.0)
    assert result["holiday_premium"] == pytest.approx(100.0)
    assert result["holiday_premium_complete"] is True


def test_missing_pay_rate_does_not_assume_non_risky_night_work():
    split = {
        "total": 8.0, "night": 8.0, "saturday": 0.0,
        "sunday": 0.0, "holiday": 0.0,
    }
    result = calculate_shift_pay(split, 2027, night_work_risk=None)
    assert result["night_premium"] is None
    assert result["night_premium_complete"] is False
    assert result["saturday_premium_complete"] is True
    assert result["sunday_premium_complete"] is True


def test_agreement_holiday_premium_uses_hourly_minimum_wage():
    split = {
        "total": 8.0, "night": 0.0, "saturday": 0.0,
        "sunday": 0.0, "holiday": 8.0,
    }
    result = calculate_shift_pay(
        split, 2027, hourly_wage=8.0, relationship_type="dpc"
    )
    assert result["holiday_premium"] == pytest.approx(8 * 5.586)
    assert result["holiday_premium_complete"] is True


def test_missing_average_earnings_marks_holiday_premium_incomplete():
    split = {
        "total": 8.0, "night": 0.0, "saturday": 0.0,
        "sunday": 0.0, "holiday": 8.0,
    }
    result = calculate_shift_pay(split, 2027, hourly_wage=10)
    assert result["holiday_premium"] is None
    assert result["holiday_premium_complete"] is False


def test_split_shift_hours_subtracts_break_from_the_correct_pay_categories():
    result = split_shift_hours(
        "2026-09-04", "22:00", "06:00", 30, "01:45"
    )
    assert result["total"] == pytest.approx(7.5)
    assert result["night"] == pytest.approx(7.5)
    assert result["saturday"] == pytest.approx(5.5)


def test_spring_dst_night_shift_is_seven_real_hours():
    result = split_shift_hours("2027-03-27", "22:00", "06:00")
    assert result["total"] == pytest.approx(7)
    assert result["night"] == pytest.approx(7)
    assert result["saturday"] == pytest.approx(2)
    assert result["sunday"] == pytest.approx(5)


def test_autumn_dst_night_shift_is_nine_real_hours():
    result = split_shift_hours("2027-10-30", "22:00", "06:00")
    assert result["total"] == pytest.approx(9)
    assert result["night"] == pytest.approx(9)
    assert result["saturday"] == pytest.approx(2)
    assert result["sunday"] == pytest.approx(7)


def test_nonexistent_local_clock_time_is_rejected():
    from app.services.shift_service.timing import shift_datetime_range

    with pytest.raises(ValueError, match="neexistuje"):
        shift_datetime_range("2027-03-28", "02:30", "04:00")


# ---------------------------------------------------------------------
# Prehľad
# ---------------------------------------------------------------------

def _csrf(html):
    for tag in re.findall(r"<input[^>]*>", html):
        if 'name="csrf_token"' in tag:
            return re.search(r'value="([^"]+)"', tag).group(1)

    raise AssertionError("CSRF token sa nenašiel")


@pytest.fixture
def hw(tmp_path):
    from app.extensions import db
    from app.web.app import create_app

    app = create_app(database_path=tmp_path / "hours.db")
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=True)

    ids = {}

    with app.app_context():
        db.create_all()

        from app.services.absence_service import add_absence
        from app.services.auth_service import (
            create_admin,
            create_employee_user,
            create_manager,
        )
        from app.services.branch_service import add_branch
        from app.services.employee_service import add_employee
        from app.services.shift_service import add_shift

        ids["a"] = add_branch("Košice")
        ids["b"] = add_branch("Prešov")
        ids["anna"] = add_employee("Anna", "Prvá", "Op", 40, ids["a"])
        ids["cyril"] = add_employee("Cyril", "Tretí", "Op", 40, ids["a"])
        ids["boris"] = add_employee("Boris", "Druhý", "Op", 40, ids["b"])
        ids["dana"] = add_employee("Dana", "Štvrtá", "Op", 40, ids["a"])   # bez aktivity

        def shift(emp, day, start, end, published=True, month="09"):
            add_shift(emp, f"2026-{month}-{day}", start, end, "Ranná", published=published)

        shift(ids["anna"], "01", "06:00", "14:00")      # 1. september je štátny sviatok, ale pracovný deň
        shift(ids["anna"], "01", "06:00", "14:00", month="05")  # 1. máj - deň pracovného pokoja
        shift(ids["anna"], "04", "22:00", "06:00")      # piatok -> sobota
        shift(ids["anna"], "05", "22:00", "06:00")      # sobota -> nedeľa
        shift(ids["anna"], "07", "06:00", "14:00")
        shift(ids["anna"], "08", "08:00", "12:00", published=False)   # koncept
        shift(ids["anna"], "30", "22:00", "06:00")      # cez koniec mesiaca
        shift(ids["cyril"], "10", "14:00", "22:00")
        shift(ids["cyril"], "11", "18:00", "23:00")
        shift(ids["boris"], "07", "06:00", "14:00")

        add_absence(ids["anna"], "Dovolenka", "2026-08-28", "2026-09-03")
        add_absence(ids["cyril"], "PN", "2026-09-14", "2026-09-16")
        add_absence(ids["boris"], "Dovolenka", "2026-09-21", "2026-09-25")

        create_admin("admin", "adminpass1")
        create_manager("mgr_a", "managerpass1", [ids["a"]])
        create_employee_user(ids["anna"], "emp_a", "emppass12")

    app.test_ids = ids

    return app


def login(app, username, password):
    client = app.test_client()
    token = _csrf(client.get("/login").get_data(as_text=True))
    client.post(
        "/login",
        data={"csrf_token": token, "username": username, "password": password},
    )
    return client


def report(app, year=2026, month=9, branch_ids=None, only_published=False):
    from app.services.report_service import build_hours_report

    with app.app_context():
        return build_hours_report(year, month, branch_ids, only_published)


def by_name(rep):
    return {row.name: row for row in rep.rows}


def test_report_totals_per_employee(hw):
    rep = report(hw)
    rows = by_name(rep)

    anna = rows["Anna Prvá"]
    assert anna.shifts == 6
    assert anna.hours == pytest.approx(41.5)
    assert anna.night == pytest.approx(22.5)
    assert anna.saturday == pytest.approx(7.5)   # 5,5 h piatok->sobota + 2 h sobota
    assert anna.sunday == pytest.approx(5.5)
    assert anna.holiday == pytest.approx(0)
    assert anna.absence_days == {"Dovolenka": 3, "PN": 0, "OČR": 0, "Náhradné voľno": 0}

    cyril = rows["Cyril Tretí"]
    assert (cyril.shifts, cyril.hours, cyril.night) == (2, pytest.approx(12.5), pytest.approx(1))
    assert cyril.absence_days["PN"] == 3        # 14., 15. a 16. september sú pracovné dni

    boris = rows["Boris Druhý"]
    assert boris.hours == pytest.approx(7.5) and boris.absence_days["Dovolenka"] == 5

    assert rep.working_days == 22
    assert rep.totals.shifts == 9
    assert rep.totals.hours == pytest.approx(61.5)
    assert rep.totals.absence_days["Dovolenka"] == 8


def test_0830_shift_is_reported_as_eight_work_hours(hw):
    from app.services.shift_service import add_shift

    with hw.app_context():
        add_shift(
            hw.test_ids["anna"],
            "2026-09-20",
            "07:00",
            "15:30",
            "Denná",
        )

    anna = by_name(report(hw))["Anna Prvá"]
    assert anna.hours == pytest.approx(49.5)


def test_report_counts_work_on_a_real_day_of_rest(hw):
    may = by_name(report(hw, month=5))

    anna = may["Anna Prvá"]
    assert anna.shifts == 1
    assert anna.hours == pytest.approx(7.5)
    assert anna.holiday == pytest.approx(7.5)


def test_employees_without_activity_are_left_out_and_sorted_by_surname(hw):
    names = [row.name for row in report(hw).rows]

    assert "Dana Štvrtá" not in names
    assert names == ["Boris Druhý", "Anna Prvá", "Cyril Tretí"]


def test_only_published_excludes_drafts(hw):
    rows = by_name(report(hw, only_published=True))

    assert rows["Anna Prvá"].shifts == 5
    assert rows["Anna Prvá"].hours == pytest.approx(37.5)


def test_shift_across_month_end_belongs_to_the_month_it_starts_in(hw):
    october = report(hw, month=10)

    assert "Anna Prvá" not in by_name(october)
    assert october.rows == []


def test_absence_is_clipped_to_the_month(hw):
    # Dovolenka 28.8.-3.9.: v auguste 28. (pi), 31. (po) = 2 prac. dni.
    august = by_name(report(hw, month=8))

    assert august["Anna Prvá"].absence_days["Dovolenka"] == 2
    assert august["Anna Prvá"].shifts == 0


def test_branch_scope(hw):
    ids = hw.test_ids

    only_a = report(hw, branch_ids=[ids["a"]])

    assert [r.name for r in only_a.rows] == ["Anna Prvá", "Cyril Tretí"]
    assert only_a.totals.hours == pytest.approx(54)

    assert [r.name for r in report(hw, branch_ids=[ids["b"]]).rows] == ["Boris Druhý"]
    assert report(hw, branch_ids=[]).rows == []


# ---------------------------------------------------------------------
# Stránka a exporty
# ---------------------------------------------------------------------

def test_page_for_admin_and_manager(hw):
    admin_html = login(hw, "admin", "adminpass1").get("/reports/hours?year=2026&month=9").get_data(as_text=True)

    assert "Prehľad hodín" in admin_html
    assert "Anna Prvá" in admin_html and "Boris Druhý" in admin_html
    assert "61,50" in admin_html                     # súčet po odpočítaní prestávok
    assert "pracovných dní: <strong>22</strong>" in admin_html

    manager_html = login(hw, "mgr_a", "managerpass1").get("/reports/hours?year=2026&month=9").get_data(as_text=True)

    assert "Anna Prvá" in manager_html and "Cyril Tretí" in manager_html
    assert "Boris Druhý" not in manager_html
    assert "54,00" in manager_html


def test_branch_filter_and_foreign_branch_is_ignored(hw):
    ids = hw.test_ids

    admin = login(hw, "admin", "adminpass1")
    html = admin.get(f"/reports/hours?year=2026&month=9&branch_id={ids['b']}").get_data(as_text=True)
    assert "Boris Druhý" in html and "Anna Prvá" not in html

    manager = login(hw, "mgr_a", "managerpass1")
    html = manager.get(f"/reports/hours?year=2026&month=9&branch_id={ids['b']}").get_data(as_text=True)
    assert "Boris Druhý" not in html and "Anna Prvá" in html


def test_only_published_option_and_invalid_parameters(hw):
    admin = login(hw, "admin", "adminpass1")

    html = admin.get("/reports/hours?year=2026&month=9&only_published=1").get_data(as_text=True)
    assert "len zverejnené smeny" in html
    assert "57,50" in html                           # 61,5 - 4 h konceptu

    # Neplatné parametre nespadnú (použije sa aktuálny mesiac).
    assert admin.get("/reports/hours?year=abc&month=99").status_code == 200
    assert admin.get("/reports/hours?year=1800&month=0").status_code == 200

    assert "nie sú žiadne smeny" in admin.get("/reports/hours?year=2030&month=1").get_data(as_text=True)


def test_employees_cannot_open_reports(hw):
    employee = login(hw, "emp_a", "emppass12")

    for url in ("/reports/hours", "/reports/hours/export.xlsx", "/reports/hours/export.csv"):
        assert employee.get(url).status_code == 403, url


def test_navigation_link_only_for_managers_and_admins(hw):
    for user, password in (("mgr_a", "managerpass1"), ("admin", "adminpass1")):
        assert 'href="/reports/hours"' in login(hw, user, password).get("/").get_data(as_text=True)

    assert 'href="/reports/hours"' not in login(hw, "emp_a", "emppass12").get("/my-schedule").get_data(as_text=True)


def test_xlsx_export(hw):
    from openpyxl import load_workbook

    admin = login(hw, "admin", "adminpass1")
    response = admin.get("/reports/hours/export.xlsx?year=2026&month=9")

    assert response.status_code == 200
    assert "spreadsheetml" in response.mimetype
    assert "prehlad_hodin_2026_09.xlsx" in response.headers["Content-Disposition"]

    workbook = load_workbook(BytesIO(response.data))
    assert workbook.sheetnames == ["Prehľad", "Smeny", "Poznámky"]

    overview = list(workbook["Prehľad"].iter_rows(values_only=True))
    assert overview[0][:4] == ("Zamestnanec", "Pobočka", "Smien", "Hodiny spolu")

    anna = next(row for row in overview if row[0] == "Anna Prvá")
    assert anna[1] == "Košice" and anna[2] == 6 and anna[3] == 41.5
    assert anna[4] == 22.5 and anna[5] == 7.5 and anna[6] == 5.5 and anna[7] == 0
    assert anna[8] == "—"                    # hodinová mzda zatiaľ nie je zadaná
    assert anna[14] == 3                     # dovolenka, prac. dni

    assert overview[-1][0] == "Spolu" and overview[-1][3] == 61.5

    details = list(workbook["Smeny"].iter_rows(values_only=True))
    assert len(details) - 1 == 9
    assert any(row[0] == "Anna Prvá" and row[25] == "koncept" for row in details[1:])

    notes = " ".join(str(c) for row in workbook["Poznámky"].iter_rows(values_only=True) for c in row if c)
    assert "dátumu jej začiatku" in notes and "Pracovných dní v mesiaci: 22" in notes


def test_xlsx_export_respects_scope_and_published_filter(hw):
    from openpyxl import load_workbook

    manager = login(hw, "mgr_a", "managerpass1")
    workbook = load_workbook(BytesIO(manager.get("/reports/hours/export.xlsx?year=2026&month=9&only_published=1").data))

    names = [row[0] for row in workbook["Prehľad"].iter_rows(min_row=2, values_only=True)]
    assert "Boris Druhý" not in names and "Anna Prvá" in names

    notes = " ".join(str(c) for row in workbook["Poznámky"].iter_rows(values_only=True) for c in row if c)
    assert "len zverejnené smeny" in notes


def test_csv_export(hw):
    admin = login(hw, "admin", "adminpass1")
    response = admin.get("/reports/hours/export.csv?year=2026&month=9")

    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert "prehlad_hodin_2026_09.csv" in response.headers["Content-Disposition"]

    text = response.data.decode("utf-8")
    assert text.startswith("\ufeff")

    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";"))
    assert rows[0][0] == "Zamestnanec" and rows[0][3] == "Hodiny spolu"

    anna = next(row for row in rows if row[0] == "Anna Prvá")
    assert anna[2] == "6" and anna[3] == "41,50" and anna[4] == "22,50"
    assert rows[-1][0] == "Spolu" and rows[-1][3] == "61,50"

    manager_text = login(hw, "mgr_a", "managerpass1").get("/reports/hours/export.csv?year=2026&month=9").data.decode("utf-8")
    assert "Boris Druhý" not in manager_text


def test_monthly_report_calculates_relationship_specific_wage_and_holiday_bonus(hw):
    from sqlalchemy import select

    from app.extensions import db
    from app.orm_models import EmploymentRelationship
    from app.services.employment_service import update_employment_relationship
    from app.services.report_service import build_hours_report

    with hw.app_context():
        relationship = db.session.execute(
            select(EmploymentRelationship).where(
                EmploymentRelationship.employee_id == hw.test_ids["anna"],
                EmploymentRelationship.is_default == 1,
            )
        ).scalars().one()
        update_employment_relationship(
            relationship.id, relationship.relationship_type, relationship.title,
            relationship.weekly_hours, relationship.valid_from,
            relationship.valid_to, bool(relationship.student_status_confirmed),
            "2026-01-01", 10.0, 12.5, False,
        )
        update_employment_relationship(
            relationship.id, relationship.relationship_type, relationship.title,
            relationship.weekly_hours, relationship.valid_from,
            relationship.valid_to, bool(relationship.student_status_confirmed),
            "2026-05-01", 12.0, 14.5, False,
        )

        result = build_hours_report(2026, 5)
        anna = next(
            row for row in result.rows
            if row.employee_id == hw.test_ids["anna"]
        )

        # 1. máj 2026 má 7,5 čistej hodiny po odpočítaní prestávky.
        # Použije novú sadzbu platnú od 1. mája, nie januárovú sadzbu.
        assert anna.base_wage == pytest.approx(90.0)
        assert anna.holiday_premium == pytest.approx(108.75)
        assert anna.total_premiums == pytest.approx(108.75)
        assert anna.base_wage_complete is True
        assert anna.holiday_premium_complete is True


def test_monthly_fund_is_reduced_per_relationship_for_holidays_and_vacation(hw):
    from sqlalchemy import select

    from app.extensions import db
    from app.orm_models import EmploymentRelationship
    from app.services.absence_service import add_absence
    from app.services.employment_service import add_employment_relationship
    from app.services.report_service import build_hours_report

    employee_id = hw.test_ids["anna"]
    with hw.app_context():
        first = db.session.execute(
            select(EmploymentRelationship).where(
                EmploymentRelationship.employee_id == employee_id,
                EmploymentRelationship.is_default == 1,
            )
        ).scalars().one()
        first.weekly_hours = 20
        first_schedule = first.work_schedules[-1]
        first_schedule.valid_from = "2027-01-01"
        first_schedule.weekly_hours = 20
        first_schedule.working_weekdays = "1111100"
        add_employment_relationship(
            employee_id, "employment", "Druh práce 2", 15,
            schedule_valid_from="2027-01-01",
            working_weekdays=["0", "1", "2", "3", "4"],
        )
        # 6. január je sviatok a 4. január dovolenka. Ak by dovolenka
        # prekrývala sviatok, deň by sa odpočítal iba ako sviatok.
        add_absence(employee_id, "Dovolenka", "2027-01-04", "2027-01-06")

        report = build_hours_report(2027, 1)
        anna = next(row for row in report.rows if row.employee_id == employee_id)

        # 21 pracovných dní × (4 h + 3 h) = 147 h pred odpočtom.
        # 1. a 6. január: 2 sviatky × 7 h = 14 h.
        # 4. a 5. január: 2 dni dovolenky × 7 h = 14 h.
        # 6. január je zároveň v rozsahu dovolenky, ale odpočíta sa iba raz.
        assert anna.fund_hours == pytest.approx(147)
        assert anna.holiday_reduction_hours == pytest.approx(14)
        assert anna.vacation_reduction_hours == pytest.approx(14)
        assert anna.adjusted_fund_hours == pytest.approx(119)
        assert anna.fund_complete is True


def test_monthly_fund_respects_nonstandard_working_weekdays(hw):
    from sqlalchemy import select

    from app.extensions import db
    from app.orm_models import EmploymentRelationship
    from app.services.absence_service import add_absence
    from app.services.report_service import build_hours_report

    employee_id = hw.test_ids["anna"]
    with hw.app_context():
        relationship = db.session.execute(
            select(EmploymentRelationship).where(
                EmploymentRelationship.employee_id == employee_id,
                EmploymentRelationship.is_default == 1,
            )
        ).scalars().one()
        relationship.weekly_hours = 20
        schedule = relationship.work_schedules[-1]
        schedule.valid_from = "2027-01-01"
        schedule.weekly_hours = 20
        schedule.working_weekdays = "1111000"
        add_absence(employee_id, "Dovolenka", "2027-01-04", "2027-01-04")
        report = build_hours_report(2027, 1)
        anna = next(row for row in report.rows if row.employee_id == employee_id)

        # Štvordňový týždeň Po-Št: 20 h / 4 = 5 h denne.
        # 1. január (piatok) fond neznižuje; 6. január (streda) áno.
        assert anna.holiday_reduction_hours == pytest.approx(5)
        assert anna.vacation_reduction_hours == pytest.approx(5)
        assert anna.fund_complete is True


def test_weekly_fund_status_reduces_for_vacation_and_public_holiday(hw):
    from sqlalchemy import select

    from app.extensions import db
    from app.orm_models import EmploymentRelationship
    from app.services.absence_service import add_absence
    from app.services.shift_service import get_employee_weekly_hours_status

    employee_id = hw.test_ids["anna"]
    with hw.app_context():
        relationship = db.session.execute(
            select(EmploymentRelationship).where(
                EmploymentRelationship.employee_id == employee_id,
                EmploymentRelationship.is_default == 1,
            )
        ).scalars().one()
        relationship.weekly_hours = 20
        schedule = relationship.work_schedules[-1]
        schedule.valid_from = "2027-01-01"
        schedule.weekly_hours = 20
        schedule.working_weekdays = "1111100"
        add_absence(employee_id, "Dovolenka", "2027-01-04", "2027-01-06")

        status = get_employee_weekly_hours_status(
            employee_id, "2027-01-04", relationship.id
        )

        # 20 h mínus 8 h za dovolenku v pondelok a utorok a 4 h
        # za sviatok v stredu.
        assert status["limit"] == pytest.approx(8)
