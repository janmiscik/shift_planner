"""Riadky zamestnanca sa v kóde a šablónach čítajú podľa názvu poľa
(``employee.active``), nie podľa indexu (``employee[5]``) - pri pridaní
stĺpca do dotazu by sa indexy ticho posunuli."""

import pathlib
import re

import pytest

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

    # indexy fungujú ďalej (staré testy a kód)
    assert row[1] == row.first_name and row[7] == row.branch_name
    assert [r.id for r in get_employees()] == [employee_id]


def test_no_index_access_on_employee_rows_in_code_and_templates():
    pattern = re.compile(r"\bemployee\[\d+\]")
    root = pathlib.Path("app")

    offenders = [
        str(path)
        for path in list(root.rglob("*.py")) + list(root.rglob("*.html"))
        if pattern.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []
