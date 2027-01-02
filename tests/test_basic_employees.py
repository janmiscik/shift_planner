"""Rozdelené integračné testy – test basic employees."""

from tests.basic_helpers import (
    _csrf_token_for,
    _logout,
    _publish_week,
    post,
)


def test_add_employee(client):
    response = post(
        client,
        "/employees/add",
        data={
            "first_name": "Jana",
            "last_name": "Nová",
            "username": "testuser1",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )

    assert response.status_code == 200
    assert "Jana" in response.get_data(as_text=True)


def test_add_employee_requires_fields(client):
    response = post(
        client,
        "/employees/add",
        data={"first_name": "", "last_name": "", "position": "", "weekly_hours": ""},
    )

    body = response.get_data(as_text=True)
    assert "Zadaj meno." in body


def test_adding_employee_creates_login_account(client):
    from app.services.auth_service import get_user_by_employee_id
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Nový",
            "last_name": "Zamestnanec",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "novy.zamestnanec",
            "password": "heslo123",
        },
    )

    employee_id = next(
        e[0] for e in get_employees() if e[1] == "Nový"
    )

    user = get_user_by_employee_id(employee_id)

    assert user is not None
    assert user.username == "novy.zamestnanec"
    assert user.role == "employee"


def test_duplicate_username_is_rejected_on_add_employee(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Prvý",
            "last_name": "Test",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "rovnakemeno",
            "password": "heslo123",
        },
    )

    response = post(
        client,
        "/employees/add",
        data={
            "first_name": "Druhý",
            "last_name": "Test",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "rovnakemeno",
            "password": "heslo456",
        },
    )

    employees = get_employees()

    assert len(employees) == 1
    assert "už niekto používa" in response.get_data(as_text=True)


def test_employee_role_can_login_and_see_own_schedule(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Zamestnanec",
            "last_name": "Testovaci",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "zamestnanec1",
            "password": "heslo123",
        },
    )
    employee_id = next(
        e[0] for e in get_employees() if e[1] == "Zamestnanec"
    )

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    _publish_week(client)

    _logout(client)

    token = _csrf_token_for(client, "/login")
    login_response = client.post(
        "/login",
        data={
            "csrf_token": token,
            "username": "zamestnanec1",
            "password": "heslo123",
        },
        follow_redirects=True,
    )

    body = login_response.get_data(as_text=True)
    assert "Môj rozpis" in body
    assert "2026-09-21" in body


def test_employee_role_cannot_access_manager_routes(client):
    post(
        client,
        "/employees/add",
        data={
            "first_name": "Zamestnanec",
            "last_name": "Obmedzeny",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "obmedzeny1",
            "password": "heslo123",
        },
    )

    _logout(client)

    token = _csrf_token_for(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": token,
            "username": "obmedzeny1",
            "password": "heslo123",
        },
        follow_redirects=True,
    )

    response = client.get("/employees")

    assert response.status_code == 403


def test_employee_role_sees_only_their_own_shifts(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "PrvyZam",
            "last_name": "Test",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "prvyzam",
            "password": "heslo123",
        },
    )
    post(
        client,
        "/employees/add",
        data={
            "first_name": "DruhyZam",
            "last_name": "Test",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "druhyzam",
            "password": "heslo123",
        },
    )

    employees = get_employees()
    prvy_id = next(e[0] for e in employees if e[1] == "PrvyZam")
    druhy_id = next(e[0] for e in employees if e[1] == "DruhyZam")

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(prvy_id),
            "department_id": "",
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )
    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(druhy_id),
            "department_id": "",
            "shift_date": "2026-09-22",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    _publish_week(client)

    _logout(client)
    token = _csrf_token_for(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": token,
            "username": "prvyzam",
            "password": "heslo123",
        },
        follow_redirects=True,
    )

    response = client.get("/my-schedule")
    body = response.get_data(as_text=True)

    assert "2026-09-21" in body
    assert "2026-09-22" not in body


def test_manager_can_create_credentials_for_existing_employee(client):
    from app.services.auth_service import get_user_by_employee_id
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Bez",
            "last_name": "Uctu",
            "position": "Operátor",
            "weekly_hours": "40",
            "username": "bezuctu_docasny",
            "password": "heslo123",
        },
    )
    employee_id = next(e[0] for e in get_employees() if e[1] == "Bez")

    # Zrušíme mu účet (simulácia "zamestnanca bez prihlásenia")
    get_user_by_employee_id(employee_id)
    token = _csrf_token_for(client, f"/employees/edit/{employee_id}")
    client.post(
        f"/employees/{employee_id}/credentials/delete",
        data={"csrf_token": token},
        follow_redirects=True,
    )

    assert get_user_by_employee_id(employee_id) is None

    token = _csrf_token_for(client, f"/employees/edit/{employee_id}")
    client.post(
        f"/employees/{employee_id}/credentials/create",
        data={
            "csrf_token": token,
            "username": "novy_ucet",
            "password": "novehes123",
        },
        follow_redirects=True,
    )

    new_user = get_user_by_employee_id(employee_id)
    assert new_user is not None
    assert new_user.username == "novy_ucet"
