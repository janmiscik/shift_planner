"""Testy časovo obmedzeného zoznamu smien a dashboardu."""

import re
from datetime import date, timedelta

import pytest


def _csrf(html):
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match is not None
    return match.group(1)


@pytest.fixture
def paging_world(tmp_path):
    from app.extensions import db
    from app.web.app import create_app

    app = create_app(database_path=tmp_path / "paging.db")
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=True)
    today = date.today()

    with app.app_context():
        db.create_all()
        from app.services.auth_service import create_admin
        from app.services.branch_service import add_branch
        from app.services.employee_service import add_employee
        from app.services.shift_service import add_shift

        branch_id = add_branch("Test")
        employee_id = add_employee("Test", "Worker", "Operátor", 40, branch_id)
        create_admin("admin", "adminpass1")

        for day in range(1, 22):
            shift_day = date(today.year, today.month, day)
            add_shift(
                employee_id, shift_day.isoformat(), "06:00", "07:00", "Ranná"
            )

        previous_month_last = today.replace(day=1) - timedelta(days=1)
        add_shift(
            employee_id, previous_month_last.isoformat(),
            "06:00", "07:00", "Ranná",
        )

        next_month_first = (
            date(today.year + 1, 1, 1)
            if today.month == 12
            else date(today.year, today.month + 1, 1)
        )
        add_shift(
            employee_id, next_month_first.isoformat(),
            "06:00", "07:00", "Ranná",
        )

    app.test_today = today
    return app


def _login(app):
    client = app.test_client()
    login_html = client.get("/login").get_data(as_text=True)
    client.post(
        "/login",
        data={
            "csrf_token": _csrf(login_html),
            "username": "admin",
            "password": "adminpass1",
        },
    )
    return client


def test_shift_list_defaults_to_current_month_and_excludes_history(paging_world):
    client = _login(paging_world)
    today = paging_world.test_today
    html = client.get("/shifts").get_data(as_text=True)

    assert f'value="{today:%Y-%m}"' in html
    previous_month_last = today.replace(day=1) - timedelta(days=1)
    assert previous_month_last.isoformat() not in html
    assert f"{today.year:04d}-{today.month:02d}-01" in html
    assert "z 21 smien v tomto mesiaci" in html


def test_shift_list_paginates_database_results(paging_world):
    client = _login(paging_world)
    today = paging_world.test_today
    first_page = client.get("/shifts").get_data(as_text=True)
    last_day = date(today.year, today.month, 21).isoformat()

    assert "Strana 1 z 2" in first_page
    assert last_day not in first_page

    second_page = client.get("/shifts?page=2").get_data(as_text=True)
    assert "Strana 2 z 2" in second_page
    assert last_day in second_page
    assert "Predchádzajúca" in second_page


def test_dashboard_shows_upcoming_shifts_not_old_history(paging_world):
    client = _login(paging_world)
    today = paging_world.test_today
    html = client.get("/").get_data(as_text=True)

    previous_month_last = today.replace(day=1) - timedelta(days=1)
    assert previous_month_last.isoformat() not in html
    visible_dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", html)
    assert visible_dates
    assert all(date.fromisoformat(value) >= today for value in visible_dates)
    assert "Najbližšie smeny" in html
