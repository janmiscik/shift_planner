"""Regresné testy prestávok, DST a vekových pravidiel smien."""

import pytest

from app.services.shift_service.timing import (
    default_break_minutes,
    shift_datetime_range,
    shift_duration_hours,
    shift_gross_hours,
    shift_work_intervals,
)


def test_adult_default_break_threshold_is_six_hours():
    assert default_break_minutes("2027-01-04", "07:00", "13:00") == 0
    assert default_break_minutes("2027-01-04", "07:00", "13:01") == 30


def test_minor_default_break_threshold_is_four_and_a_half_hours():
    assert default_break_minutes(
        "2027-01-04", "07:00", "11:30", birth_date="2010-01-01"
    ) == 0
    assert default_break_minutes(
        "2027-01-04", "07:00", "11:31", birth_date="2010-01-01"
    ) == 30


def test_eight_and_half_hour_shift_with_default_break_is_eight_work_hours():
    assert shift_duration_hours(
        "07:00", "15:30", "2027-01-04", 30
    ) == pytest.approx(8)


def test_legacy_wall_clock_helper_keeps_equal_times_as_full_day():
    assert shift_duration_hours("06:00", "06:00") == pytest.approx(24)


def test_break_cannot_be_at_the_start_or_end_of_a_shift():
    with pytest.raises(ValueError, match="nie na jej začiatku ani konci"):
        shift_work_intervals(
            "2027-01-04", "07:00", "15:00", 30, "07:00"
        )
    with pytest.raises(ValueError, match="nie na jej začiatku ani konci"):
        shift_work_intervals(
            "2027-01-04", "07:00", "15:00", 30, "14:30"
        )


def test_spring_dst_shift_has_seven_elapsed_hours():
    assert shift_gross_hours("2027-03-27", "22:00", "06:00") == pytest.approx(7)
    start, end = shift_datetime_range("2027-03-27", "22:00", "06:00")
    assert (end - start).total_seconds() == 7 * 3600


def test_autumn_dst_shift_has_nine_elapsed_hours():
    assert shift_gross_hours("2027-10-30", "22:00", "06:00") == pytest.approx(9)


def test_spring_dst_nonexistent_local_time_is_rejected():
    with pytest.raises(ValueError, match="neexistuje"):
        shift_datetime_range("2027-03-28", "02:30", "04:00")


def test_fall_dst_ambiguous_time_uses_first_occurrence():
    start, end = shift_datetime_range("2027-10-31", "02:30", "04:00")
    assert (end - start).total_seconds() == pytest.approx(2.5 * 3600)


def test_dashboard_upcoming_shifts_are_filtered_and_limited(tmp_path):
    from app.extensions import db
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import (
        add_shift,
        count_shifts,
        get_upcoming_shifts,
    )
    from app.web.app import create_app

    app = create_app(database_path=tmp_path / "upcoming.db")
    with app.app_context():
        db.create_all()
        employee_id = add_employee(
            "Anna", "Testovacia", "Operátorka", 40,
            branch_id=get_default_branch_id(),
        )
        for day in range(1, 9):
            add_shift(
                employee_id, f"2027-01-{day:02d}", "07:00", "11:00", "Ranná"
            )
        rows = get_upcoming_shifts(from_date="2027-01-04", limit=3)
        assert [row.shift_date for row in rows] == [
            "2027-01-04", "2027-01-05", "2027-01-06"
        ]
        assert count_shifts() == 8
