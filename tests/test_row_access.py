"""Riadky zamestnanca sa v kóde a šablónach čítajú podľa názvu poľa
(``employee.active``), nie podľa indexu (``employee[5]``) - pri pridaní
stĺpca do dotazu by sa indexy ticho posunuli."""

import pathlib
import re

import pytest

from app.services.department_service import (
    add_department,
    get_department,
    get_departments,
)
from app.services.employee_service import get_employee, get_employees
from app.web.app import create_app

EMPLOYEE_FIELDS = (
    "id",
    "first_name",
    "last_name",
    "position",
    "weekly_hours",
    "active",
    "branch_id",
    "branch_name",
    "birth_date",
)


@pytest.fixture
def app(tmp_path):
    from flask_migrate import upgrade

    application = create_app(database_path=str(tmp_path / "row.db"))

    with application.app_context():
        upgrade()

        yield application


def test_employee_rows_have_named_fields_in_the_documented_order(app):
    from app.services.employee_service import add_employee

    employee_id = add_employee("Anna", "Nováková", "Predavač", 40)

    row = get_employee(employee_id)

    assert row._fields == EMPLOYEE_FIELDS
    assert row.first_name == "Anna" and row.last_name == "Nováková"
    assert row.position == "Predavač" and row.weekly_hours == 40
    assert row.active == 1 and row.branch_name
    assert row.birth_date is None

    # indexy fungujú ďalej (staré testy a kód)
    assert row[1] == row.first_name and row[7] == row.branch_name
    assert [r.id for r in get_employees()] == [employee_id]


DEPARTMENT_FIELDS = (
    "id",
    "name",
    "active",
    "min_staff",
    "branch_id",
    "branch_name",
)


def test_department_rows_have_named_fields_in_the_documented_order(app):
    department_id = add_department("Pokladňa")

    row = get_department(department_id)

    assert row._fields == DEPARTMENT_FIELDS
    assert row.name == "Pokladňa" and row.active == 1
    assert row.branch_name and row.branch_id

    # indexy fungujú ďalej (staré testy a kód)
    assert row[1] == row.name and row[5] == row.branch_name
    assert [r.id for r in get_departments()] == [department_id]


def test_absence_rows_have_named_fields_for_every_query_shape(app):
    from app.services.absence_service import (
        add_absence,
        get_absence,
        get_absences,
        get_absences_by_employee,
        get_absences_in_range,
        get_employee_absence_on_date,
    )
    from app.services.employee_service import add_employee

    employee_id = add_employee("Anna", "Nováková", "Predavač", 40)
    add_absence(employee_id, "Dovolenka", "2026-12-10", "2026-12-12", "poznámka")

    list_fields = (
        "id",
        "first_name",
        "last_name",
        "employee_id",
        "absence_type",
        "start_date",
        "end_date",
        "note",
    )

    for rows in (
        get_absences(),
        get_absences_by_employee(employee_id),
        get_absences_in_range("2026-12-01", "2026-12-31"),
    ):
        assert len(rows) == 1 and rows[0]._fields == list_fields
        assert rows[0].first_name == "Anna" and rows[0].note == "poznámka"
        assert rows[0].employee_id == employee_id

    one = get_absence(get_absences()[0].id)
    assert one._fields == (
        "id",
        "employee_id",
        "absence_type",
        "start_date",
        "end_date",
        "note",
    )
    assert one.employee_id == employee_id and one.absence_type == "Dovolenka"

    on_date = get_employee_absence_on_date(employee_id, "2026-12-11")
    assert on_date._fields == ("id", "absence_type", "start_date", "end_date")
    assert on_date.absence_type == "Dovolenka"
    assert get_employee_absence_on_date(employee_id, "2026-12-20") is None


def test_shift_rows_have_named_fields_for_both_query_shapes(app):
    from app.services.employee_service import add_employee
    from app.services.shift_service import (
        add_shift,
        get_shift,
        get_shifts,
        get_shifts_by_employee,
        get_shifts_in_range,
    )

    employee_id = add_employee("Anna", "Nováková", "Predavač", 40)
    department_id = add_department("Pokladňa")
    shift_id = add_shift(
        employee_id,
        "2026-12-08",
        "08:00",
        "16:00",
        "Ranná",
        department_id=department_id,
    )

    list_fields = (
        "id",
        "first_name",
        "last_name",
        "shift_date",
        "start_time",
        "end_time",
        "shift_type",
        "employee_id",
        "department_id",
        "department_name",
        "created_at",
        "employment_relationship_id",
        "break_minutes",
        "break_start_time",
    )

    for rows in (
        get_shifts(),
        get_shifts_by_employee(employee_id),
        get_shifts_in_range("2026-12-01", "2026-12-31"),
    ):
        assert len(rows) == 1 and rows[0]._fields == list_fields
        row = rows[0]
        assert row.id == shift_id and row.employee_id == employee_id
        assert row.first_name == "Anna" and row.shift_type == "Ranná"
        assert row.department_id == department_id
        assert row.department_name == "Pokladňa"
        assert row.shift_date == "2026-12-08"
        assert (row.start_time, row.end_time) == ("08:00", "16:00")
        assert row.break_minutes == 30
        assert row.break_start_time == "11:45"

    one = get_shift(shift_id)
    assert one._fields == (
        "id",
        "employee_id",
        "shift_date",
        "start_time",
        "end_time",
        "shift_type",
        "department_id",
        "employment_relationship_id",
        "break_minutes",
        "break_start_time",
    )
    assert one.employee_id == employee_id and one.department_id == department_id
    assert one.break_minutes == 30 and one.break_start_time == "11:45"


@pytest.mark.parametrize(
    "variable", ["employee", "department", "absence", "shift"]
)
def test_no_index_access_on_rows_in_code_and_templates(variable):
    pattern = re.compile(rf"\b{variable}\[\d+\]")
    root = pathlib.Path("app")

    offenders = [
        str(path)
        for path in list(root.rglob("*.py")) + list(root.rglob("*.html"))
        if pattern.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []
