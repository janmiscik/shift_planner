"""Rozdelené integračné testy – test basic absences."""

from tests.basic_helpers import (
    _csrf_token_for,
    post,
)


def test_add_absence(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Dovolenkár",
            "username": "testuser12",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    response = post(
        client,
        "/absences/add",
        data={
            "employee_id": str(employee_id),
            "absence_type": "Dovolenka",
            "start_date": "2026-09-20",
            "end_date": "2026-09-25",
            "note": "Letná dovolenka",
        },
    )

    from app.services.absence_service import get_absences

    absences = get_absences()
    assert response.status_code == 200
    assert len(absences) == 1
    assert absences[0][4] == "Dovolenka"


def test_shift_blocked_during_absence(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Dovolenkár",
            "username": "testuser13",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        "/absences/add",
        data={
            "employee_id": str(employee_id),
            "absence_type": "Dovolenka",
            "start_date": "2026-09-20",
            "end_date": "2026-09-25",
        },
    )

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-22",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 0
    assert "schválenú neprítomnosť" in response.get_data(as_text=True)


def test_shift_allowed_outside_absence_range(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Dovolenkár",
            "username": "testuser14",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        "/absences/add",
        data={
            "employee_id": str(employee_id),
            "absence_type": "Dovolenka",
            "start_date": "2026-09-20",
            "end_date": "2026-09-25",
        },
    )

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-26",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 1


def test_adding_absence_warns_about_existing_shifts(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Dovolenkár",
            "username": "testuser15",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-27",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = post(
        client,
        "/absences/add",
        data={
            "employee_id": str(employee_id),
            "absence_type": "PN",
            "start_date": "2026-09-27",
            "end_date": "2026-09-28",
        },
    )

    assert "už naplánovaných" in response.get_data(as_text=True)


def test_absence_end_before_start_is_rejected(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Dovolenkár",
            "username": "testuser16",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    response = post(
        client,
        "/absences/add",
        data={
            "employee_id": str(employee_id),
            "absence_type": "Dovolenka",
            "start_date": "2026-09-25",
            "end_date": "2026-09-20",
        },
    )

    from app.services.absence_service import get_absences

    assert len(get_absences()) == 0
    assert "skorší ako dátum začiatku" in response.get_data(as_text=True)


def test_delete_absence(client):
    from app.services.absence_service import get_absences
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Dovolenkár",
            "username": "testuser17",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        "/absences/add",
        data={
            "employee_id": str(employee_id),
            "absence_type": "Dovolenka",
            "start_date": "2026-09-20",
            "end_date": "2026-09-25",
        },
    )

    absence_id = get_absences()[0][0]
    token = _csrf_token_for(client, "/absences")

    client.post(
        f"/absences/delete/{absence_id}",
        data={"csrf_token": token},
        follow_redirects=True,
    )

    assert len(get_absences()) == 0
