"""Bezpečný súkromný iCalendar odber zamestnanca."""

import re

from app.extensions import db
from app.services.auth_service import create_admin
from app.services.branch_service import get_default_branch_id
from app.services.employee_service import add_employee
from app.services.shift_service import add_shift
from app.web.app import create_app

PASSWORD = "CalendarFeedPass123!"


def _world(tmp_path):
    app = create_app(database_path=tmp_path / "calendar-feed.db")
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.create_all()
        create_admin("admin", PASSWORD)
        employee_id = add_employee(
            "Anna", "Kalendárová", "Predavačka", 40,
            branch_id=get_default_branch_id(),
        )
        add_shift(
            employee_id, "2027-01-05", "06:00", "14:00", "Zverejnená",
            published=True,
        )
        add_shift(
            employee_id, "2027-01-06", "14:00", "22:00", "Koncept",
            published=False,
        )
        other_employee_id = add_employee(
            "Peter", "Cudzí", "Skladník", 40,
            branch_id=get_default_branch_id(),
        )
        add_shift(
            other_employee_id, "2027-01-07", "06:00", "14:00", "Cudzia smena",
            published=True,
        )
    return app, employee_id


def _admin_client(app):
    client = app.test_client()
    response = client.post(
        "/login", data={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 302
    return client


def _extract_token(response):
    body = response.get_data(as_text=True)
    match = re.search(r"/calendar-feed/([A-Za-z0-9_-]+)\.ics", body)
    assert match, body
    return match.group(1)


def test_calendar_feed_is_public_but_only_returns_published_employee_shifts(tmp_path):
    app, employee_id = _world(tmp_path)
    admin = _admin_client(app)

    generated = admin.post(
        f"/employees/{employee_id}/calendar-feed/generate",
        follow_redirects=True,
    )
    assert generated.status_code == 200
    token = _extract_token(generated)
    with app.app_context():
        from app.orm_models import Employee

        employee = db.session.get(Employee, employee_id)
        assert employee.calendar_feed_token_hash
        assert employee.calendar_feed_token_hash != token
        assert len(employee.calendar_feed_token_hash) == 64

    # The feed is intentionally public: calendar applications do not log in.
    anonymous = app.test_client()
    response = anonymous.get(f"/calendar-feed/{token}.ics")

    assert response.status_code == 200
    assert response.mimetype == "text/calendar"
    content = response.get_data(as_text=True)
    assert "Zverejnená" in content
    assert "Koncept" not in content
    assert "Cudzia smena" not in content
    assert response.headers["Cache-Control"] == "no-store, private, max-age=0"
    assert response.headers["X-Robots-Tag"] == "noindex, nofollow, noarchive"


def test_regenerating_calendar_feed_invalidates_previous_token(tmp_path):
    app, employee_id = _world(tmp_path)
    admin = _admin_client(app)

    first = admin.post(
        f"/employees/{employee_id}/calendar-feed/generate",
        follow_redirects=True,
    )
    old_token = _extract_token(first)

    second = admin.post(
        f"/employees/{employee_id}/calendar-feed/generate",
        follow_redirects=True,
    )
    new_token = _extract_token(second)
    assert new_token != old_token

    anonymous = app.test_client()
    assert anonymous.get(f"/calendar-feed/{old_token}.ics").status_code == 404
    assert anonymous.get(f"/calendar-feed/{new_token}.ics").status_code == 200


def test_revoking_calendar_feed_invalidates_token(tmp_path):
    app, employee_id = _world(tmp_path)
    admin = _admin_client(app)

    generated = admin.post(
        f"/employees/{employee_id}/calendar-feed/generate",
        follow_redirects=True,
    )
    token = _extract_token(generated)

    revoked = admin.post(
        f"/employees/{employee_id}/calendar-feed/revoke",
        follow_redirects=True,
    )
    assert revoked.status_code == 200
    assert app.test_client().get(f"/calendar-feed/{token}.ics").status_code == 404


def test_calendar_feed_generation_requires_admin_login(tmp_path):
    app, employee_id = _world(tmp_path)
    response = app.test_client().post(
        f"/employees/{employee_id}/calendar-feed/generate"
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_invalid_calendar_feed_token_returns_not_found(tmp_path):
    app, _ = _world(tmp_path)
    response = app.test_client().get("/calendar-feed/not-a-valid-token.ics")
    assert response.status_code == 404
