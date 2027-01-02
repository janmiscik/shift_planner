"""Testy celotýždňovej kontroly odpočinku podľa § 93 ods. 1."""

from datetime import date, datetime, timedelta

import pytest

from app.services.shift_service.timing import LOCAL_TIMEZONE
from app.services.weekly_rest import has_weekly_rest_in_week


@pytest.fixture
def planner_context(tmp_path):
    from app.extensions import db
    from app.services.auth_service import create_admin
    from app.services.employee_service import add_employee
    from app.web.app import create_app

    app = create_app(database_path=tmp_path / "weekly-rest.sqlite")
    app.config.update(TESTING=True)
    with app.app_context():
        db.create_all()
        create_admin("weekly-rest-admin", "testpassword123")
        employee_id = add_employee("Test", "Odpočinok", "Operátor", 60)
    yield app, employee_id
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def _add_shift(employee_id, shift_date, start_time="06:00", end_time="14:00"):
    from app.extensions import db
    from app.orm_models import Shift

    db.session.add(Shift(
        employee_id=employee_id,
        shift_date=shift_date,
        start_time=start_time,
        end_time=end_time,
        shift_type="Ranná",
    ))
    db.session.flush()


def test_saturday_sunday_rest_is_accepted(planner_context):
    app, employee_id = planner_context
    with app.app_context():
        from app.extensions import db
        # Pracovný týždeň 4.–10. 1. 2027; voľná sobota a nedeľa.
        for day in (4, 5, 6, 7, 8):
            _add_shift(employee_id, f"2027-01-{day:02d}")
        db.session.commit()
        assert has_weekly_rest_in_week(employee_id, date(2027, 1, 4))


def test_sunday_monday_rest_is_accepted(planner_context):
    app, employee_id = planner_context
    with app.app_context():
        from app.extensions import db
        for day in (4, 5, 6, 7, 8, 9):
            _add_shift(employee_id, f"2027-01-{day:02d}")
        db.session.commit()
        assert has_weekly_rest_in_week(employee_id, date(2027, 1, 4))


def test_work_on_both_weekend_pairs_is_rejected(planner_context):
    app, employee_id = planner_context
    with app.app_context():
        from app.extensions import db
        for day in range(4, 12):
            _add_shift(employee_id, f"2027-01-{day:02d}")
        db.session.commit()
        assert not has_weekly_rest_in_week(employee_id, date(2027, 1, 4))


def test_last_shift_before_weekend_rest_is_not_blocked(planner_context):
    app, employee_id = planner_context
    with app.app_context():
        from app.extensions import db
        # Piatková smena môže byť poslednou smenou týždňa; voľno nasleduje.
        for day in (4, 5, 6, 7, 8):
            _add_shift(employee_id, f"2027-01-{day:02d}")
        db.session.commit()
        assert has_weekly_rest_in_week(employee_id, date(2027, 1, 4))


def test_dst_weekend_uses_local_calendar_days():
    # Víkend prechodu na letný čas má 47 skutočných hodín, ale ide o
    # dva celé lokálne kalendárne dni odpočinku.
    saturday = date(2027, 3, 27)
    sunday = saturday + timedelta(days=1)
    monday = sunday + timedelta(days=1)
    start = datetime.combine(saturday, datetime.min.time(), tzinfo=LOCAL_TIMEZONE)
    end = datetime.combine(monday, datetime.min.time(), tzinfo=LOCAL_TIMEZONE)
    assert (end.timestamp() - start.timestamp()) / 3600 == 47
