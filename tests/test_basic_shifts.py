"""Rozdelené integračné testy – test basic shifts."""

from tests.basic_helpers import (
    _create_employee_with_department,
    _csrf_token_for,
    post,
)


def test_add_department(client):
    response = post(client, "/departments/add", data={"name": "Výroba"})

    assert response.status_code == 200
    assert "Výroba" in response.get_data(as_text=True)


def test_duplicate_department_name_is_rejected(client):
    post(client, "/departments/add", data={"name": "Výroba"})
    response = post(client, "/departments/add", data={"name": "Výroba"})

    assert "už existuje" in response.get_data(as_text=True)


def test_add_shift(client):
    employee_id, department_id = _create_employee_with_department(client)

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "08:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    shifts = get_shifts()
    assert len(shifts) == 1
    assert "field-error" not in response.get_data(as_text=True)


def test_shift_collision_is_rejected(client):
    employee_id, department_id = _create_employee_with_department(client)

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "08:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "12:00",
            "end_time": "16:00",
            "shift_type": "Poobedná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 1
    assert "už má v tomto čase inú smenu" in response.get_data(as_text=True)


def test_shift_exceeding_weekly_hours_is_rejected(client):
    employee_id, department_id = _create_employee_with_department(
        client, weekly_hours="15", dept_hours="10"
    )

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "08:00",
            "end_time": "14:00",  # 6h
            "shift_type": "Ranná",
        },
    )

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-22",
            "start_time": "08:00",
            "end_time": "20:00",  # 12h -> 17,5h spolu po prestávke, nad fondom 15h
            "shift_type": "Nočná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 1
    assert "prekračuje týždenný pracovný fond" in response.get_data(as_text=True)


def test_shift_rejected_for_unassigned_department(client):
    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Jana",
            "last_name": "Nová",
            "username": "testuser3",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    post(client, "/departments/add", data={"name": "Výroba"})

    employee_id = get_employees()[0][0]
    department_id = get_departments()[0][0]

    # Zámerne NEpriradíme zamestnanca k oddeleniu.
    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "08:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 0
    assert "nie je priradený k vybranému oddeleniu" in response.get_data(as_text=True)


def test_overnight_shift_is_accepted_and_duration_correct(client):
    from app.services.shift_service import shift_duration_hours

    assert shift_duration_hours("22:00", "06:00") == 8.0
    assert shift_duration_hours("23:30", "00:30") == 1.0

    employee_id, department_id = _create_employee_with_department(
        client, weekly_hours="40", dept_hours="40"
    )

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "22:00",
            "end_time": "06:00",
            "shift_type": "Nočná",
        },
    )

    from app.services.shift_service import get_shifts

    shifts = get_shifts()
    assert len(shifts) == 1, response.get_data(as_text=True)


def test_overnight_shift_collision_detected_next_morning(client):
    employee_id, department_id = _create_employee_with_department(
        client, weekly_hours="40", dept_hours="40"
    )

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "22:00",
            "end_time": "06:00",
            "shift_type": "Nočná",
        },
    )

    # Táto smena na 22.9. o 05:00-09:00 sa prekrýva s koncom nočnej
    # smeny, ktorá začala 21.9. a končí až 22.9. o 06:00.
    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-22",
            "start_time": "05:00",
            "end_time": "09:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 1
    assert "už má v tomto čase inú smenu" in response.get_data(as_text=True)


def test_shift_with_equal_start_and_end_is_rejected(client):
    employee_id, department_id = _create_employee_with_department(client)

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "08:00",
            "end_time": "08:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 0
    assert "sa nemôžu zhodovať" in response.get_data(as_text=True)


def test_insufficient_rest_between_shifts_is_rejected(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Odpocinok",
            "username": "testuser18",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "60",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-21",
            "start_time": "14:00",
            "end_time": "22:00",
            "shift_type": "Poobedná",
        },
    )

    # Ďalšia smena o 8 h neskôr (06:00 nasledujúci deň) - menej ako
    # zákonom vyžadovaných 12 h odpočinku.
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

    assert len(get_shifts()) == 1
    assert "odpočinku" in response.get_data(as_text=True)


def test_exactly_minimum_rest_is_allowed(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Odpocinok",
            "username": "testuser19",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "60",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-21",
            "start_time": "14:00",
            "end_time": "22:00",
            "shift_type": "Poobedná",
        },
    )

    # Presne 12 h odpočinku (22:00 -> 10:00 nasledujúci deň).
    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-22",
            "start_time": "10:00",
            "end_time": "18:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 2


def test_weekly_hours_safety_guard_overrides_higher_personal_fund(client):
    from app.services.employee_service import get_employees

    # Technická kontrolná hranica je samostatná od zmluvného fondu;
    # nejde o všeobecné právne posúdenie priemerovania pracovného času.
    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Nadcasar",
            "username": "testuser20",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "60",
        },
    )
    employee_id = get_employees()[0][0]

    for shift_date in (
        "2026-09-21",
        "2026-09-22",
        "2026-09-23",
        "2026-09-24",
        "2026-09-25",
    ):
        post(
            client,
            "/shifts/add",
            data={
                "employee_id": str(employee_id),
                "department_id": "",
                "shift_date": shift_date,
                "start_time": "06:00",
                "end_time": "16:00",
                "shift_type": "Ranná",
            },
        )

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 5  # 5 x 9,5 h = 47,5 h po prestávkach

    response = post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-26",
            "start_time": "06:00",
            "end_time": "16:00",
            "shift_type": "Ranná",
        },
    )

    assert len(get_shifts()) == 5
    assert "týždenný kontrolný limit" in response.get_data(as_text=True)


def test_absence_blocks_night_shift_extending_into_absent_day(client):
    from app.services.employee_service import get_employees

    post(client, "/employees/add", data={
        "first_name": "Ján", "last_name": "Test", "position": "Operátor",
        "weekly_hours": "40", "username": "jan_noc", "password": "heslo123",
    })
    employee_id = get_employees()[0][0]

    post(client, "/absences/add", data={
        "employee_id": str(employee_id), "absence_type": "PN",
        "start_date": "2026-09-22", "end_date": "2026-09-22",
    })

    response = post(client, "/shifts/add", data={
        "employee_id": str(employee_id), "department_id": "",
        "shift_date": "2026-09-21", "start_time": "22:00",
        "end_time": "06:00", "shift_type": "Nočná",
    })

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 0
    assert "schválenú neprítomnosť" in response.get_data(as_text=True)


def test_department_specific_weekly_hours_limit(client):
    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(client, "/departments/add", data={"name": "Výroba"})
    post(client, "/departments/add", data={"name": "Sklad"})
    departments = get_departments()
    vyroba_id = next(d[0] for d in departments if d[1] == "Výroba")
    sklad_id = next(d[0] for d in departments if d[1] == "Sklad")

    post(client, "/employees/add", data={
        "first_name": "Ján", "last_name": "Test", "position": "Operátor",
        "weekly_hours": "40", "username": "jan_dept", "password": "heslo123",
    })
    employee_id = get_employees()[0][0]

    post(client, f"/employees/{employee_id}/departments/add",
         data={"department_id": str(vyroba_id), "weekly_hours": "10"})
    post(client, f"/employees/{employee_id}/departments/add",
         data={"department_id": str(sklad_id), "weekly_hours": "30"})

    post(client, "/shifts/add", data={
        "employee_id": str(employee_id), "department_id": str(vyroba_id),
        "shift_date": "2026-09-21", "start_time": "06:00",
        "end_time": "14:00", "shift_type": "Ranná",
    })

    from app.services.shift_service import get_shifts

    assert len(get_shifts()) == 1

    response = post(client, "/shifts/add", data={
        "employee_id": str(employee_id), "department_id": str(vyroba_id),
        "shift_date": "2026-09-23", "start_time": "06:00",
        "end_time": "10:00", "shift_type": "Ranná",
    })

    assert len(get_shifts()) == 1
    assert "pre toto oddelenie" in response.get_data(as_text=True)

    post(client, "/shifts/add", data={
        "employee_id": str(employee_id), "department_id": str(sklad_id),
        "shift_date": "2026-09-23", "start_time": "06:00",
        "end_time": "10:00", "shift_type": "Ranná",
    })

    assert len(get_shifts()) == 2


def test_capacity_counts_shifts_without_department_id_via_employee_fallback(
    client,
):
    from app.services.capacity_service import get_understaffed_shifts
    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(client, "/departments/add", data={"name": "Výroba", "min_staff": "2"})
    dep_id = get_departments()[0][0]

    post(client, "/employees/add", data={
        "first_name": "Eva", "last_name": "Test", "position": "Operátor",
        "weekly_hours": "40", "username": "eva_cap", "password": "heslo123",
    })
    employee_id = get_employees()[0][0]

    post(client, f"/employees/{employee_id}/departments/add",
         data={"department_id": str(dep_id), "weekly_hours": "40"})

    post(client, "/shifts/add", data={
        "employee_id": str(employee_id), "department_id": "",
        "shift_date": "2026-09-25", "start_time": "06:00",
        "end_time": "14:00", "shift_type": "Ranná",
    })

    result = get_understaffed_shifts("2026-09-01", "2026-09-30")
    matching = [r for r in result if r["shift_date"] == "2026-09-25"]

    assert len(matching) == 1
    assert matching[0]["scheduled"] == 1
    assert matching[0]["min_staff"] == 2


def test_shift_delete(client):
    employee_id, department_id = _create_employee_with_department(client)

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "08:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    from app.services.shift_service import get_shifts

    shift_id = get_shifts()[0][0]

    token = _csrf_token_for(client, "/shifts")
    client.post(
        f"/shifts/delete/{shift_id}",
        data={"csrf_token": token},
        follow_redirects=True,
    )

    assert len(get_shifts()) == 0
