"""Rozdelené integračné testy – test basic calendar exports."""

from tests.basic_helpers import (
    _create_employee_with_department,
    _csrf_token_for,
    _setup_department_filter_scenario,
    post,
)


def test_api_shifts_event_end_date_for_overnight_shift(client):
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

    response = client.get("/api/shifts?start=2026-09-01&end=2026-09-30")
    events = response.get_json()

    assert len(events) == 1
    assert events[0]["start"] == "2026-09-21T22:00"
    assert events[0]["end"] == "2026-09-22T06:00"


def test_calendar_event_flags_near_weekly_limit(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Blízko",
            "username": "testuser4",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "20",
        },
    )
    employee_id = get_employees()[0][0]

    # 7,5h + 9,5h = 17h z 20h fondu = 85 % -> "near"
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
    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": "",
            "shift_date": "2026-09-22",
            "start_time": "06:00",
            "end_time": "16:00",
            "shift_type": "Ranná",
        },
    )

    response = client.get("/api/shifts?start=2026-09-01&end=2026-09-30")
    events = response.get_json()

    assert len(events) == 2
    for event in events:
        assert "hours-near" in event["className"]
        assert event["extendedProps"]["weeklyHours"]["status"] == "near"
        assert event["extendedProps"]["weeklyHours"]["used"] == 17.0


def test_calendar_event_flags_over_weekly_limit_after_fund_reduction(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Prekroceny",
            "username": "testuser5",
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
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "16:00",
            "shift_type": "Ranná",
        },
    )

    # Vedúci dodatočne zníži fond pod už naplánovaný počet hodín.
    post(
        client,
        f"/employees/edit/{employee_id}",
        data={
            "first_name": "Ján",
            "last_name": "Prekroceny",
            "username": "testuser6",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "8",
        },
    )

    response = client.get("/api/shifts?start=2026-09-01&end=2026-09-30")
    events = response.get_json()

    assert len(events) == 1
    assert "hours-over" in events[0]["className"]
    assert events[0]["extendedProps"]["weeklyHours"]["status"] == "over"


def test_api_shifts_filtered_by_department(client):
    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(client, "/departments/add", data={"name": "Výroba"})
    post(client, "/departments/add", data={"name": "Sklad"})
    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Novák",
            "username": "testuser7",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    post(
        client,
        "/employees/add",
        data={
            "first_name": "Eva",
            "last_name": "Krátka",
            "username": "testuser8",
            "password": "testpass123",
            "position": "Skladníčka",
            "weekly_hours": "40",
        },
    )

    departments = get_departments()
    vyroba_id = next(d[0] for d in departments if d[1] == "Výroba")
    sklad_id = next(d[0] for d in departments if d[1] == "Sklad")

    employees = get_employees()
    jan_id = next(e[0] for e in employees if e[1] == "Ján")
    eva_id = next(e[0] for e in employees if e[1] == "Eva")

    post(
        client,
        f"/employees/{jan_id}/departments/add",
        data={"department_id": str(vyroba_id), "weekly_hours": "40"},
    )
    post(
        client,
        f"/employees/{eva_id}/departments/add",
        data={"department_id": str(sklad_id), "weekly_hours": "40"},
    )

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(jan_id),
            "department_id": str(vyroba_id),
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
            "employee_id": str(eva_id),
            "department_id": str(sklad_id),
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = client.get(
        f"/api/shifts?start=2026-09-01&end=2026-09-30&department_id={vyroba_id}"
    )
    events = response.get_json()

    assert len(events) == 1
    assert events[0]["extendedProps"]["departmentName"] == "Výroba"


def test_shifts_export_ics(client):
    employee_id, department_id = _create_employee_with_department(client)

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = client.get("/shifts/export.ics")
    content = response.get_data(as_text=True)

    assert response.status_code == 200
    assert response.mimetype == "text/calendar"
    assert content.startswith("BEGIN:VCALENDAR\r\n")
    assert content.strip().endswith("END:VCALENDAR")
    assert "BEGIN:VEVENT" in content
    assert "DTSTART:20260921T040000Z" in content
    assert "DTEND:20260921T120000Z" in content


def test_shifts_export_ics_overnight_shift_spans_next_day(client):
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

    response = client.get("/shifts/export.ics")
    content = response.get_data(as_text=True)

    assert "DTSTART:20260921T200000Z" in content
    assert "DTEND:20260922T040000Z" in content


def test_employee_export_ics_contains_only_their_shifts(client):
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Novák",
            "username": "testuser9",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    post(
        client,
        "/employees/add",
        data={
            "first_name": "Eva",
            "last_name": "Krátka",
            "username": "testuser10",
            "password": "testpass123",
            "position": "Skladníčka",
            "weekly_hours": "40",
        },
    )

    employees = get_employees()
    jan_id = next(e[0] for e in employees if e[1] == "Ján")
    eva_id = next(e[0] for e in employees if e[1] == "Eva")

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(jan_id),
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
            "employee_id": str(eva_id),
            "department_id": "",
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = client.get(f"/employees/{jan_id}/export.ics")
    content = response.get_data(as_text=True)

    assert response.status_code == 200
    assert content.count("BEGIN:VEVENT") == 1
    assert "Ján Novák" in content
    assert "Eva Krátka" not in content


def test_employee_export_ics_404_for_missing_employee(client):
    response = client.get("/employees/9999/export.ics")

    assert response.status_code == 404


def test_calendar_export_ics(client):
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

    response = client.get("/calendar/export.ics?year=2026&month=9")

    assert response.status_code == 200
    assert response.mimetype == "text/calendar"
    assert "BEGIN:VEVENT" in response.get_data(as_text=True)


def test_department_filter_falls_back_to_employee_assignment(client):
    ids = _setup_department_filter_scenario(client)

    response = client.get(
        "/api/shifts?start=2026-09-01&end=2026-09-30"
        f"&department_id={ids['vyroba_id']}"
    )
    names = sorted(
        e["extendedProps"]["employeeName"] for e in response.get_json()
    )

    # Ján aj Eva majú priradenie do Výroby (aj keď ich smeny samotné
    # oddelenie explicitne nemajú nastavené) - Peter nikam priradený
    # nie je, takže sa neukáže.
    assert names == ["Eva Test", "Ján Test"]

    response = client.get(
        "/api/shifts?start=2026-09-01&end=2026-09-30"
        f"&department_id={ids['sklad_id']}"
    )
    names = sorted(
        e["extendedProps"]["employeeName"] for e in response.get_json()
    )

    assert names == ["Eva Test"]


def test_backfill_shift_departments_only_unambiguous_cases(client):
    from app.services.shift_service import (
        backfill_shift_departments,
        get_shifts,
    )

    _setup_department_filter_scenario(client)

    updated, skipped = backfill_shift_departments()

    assert updated == 1
    assert skipped == 2

    shifts = get_shifts()
    jan_shift = next(s for s in shifts if s[1] == "Ján")
    eva_shift = next(s for s in shifts if s[1] == "Eva")
    peter_shift = next(s for s in shifts if s[1] == "Peter")

    assert jan_shift[9] == "Výroba"
    assert eva_shift[8] is None
    assert peter_shift[8] is None


def test_understaffed_shift_is_detected(client):
    from app.services.capacity_service import get_understaffed_shifts
    from app.services.employee_service import get_employees

    post(client, "/departments/add", data={"name": "Výroba", "min_staff": "3"})

    from app.services.department_service import get_departments

    dep_id = get_departments()[0][0]

    for first_name in ("Ján", "Eva"):
        post(
            client,
            "/employees/add",
            data={
                "first_name": first_name,
                "last_name": "Test",
                "username": f"testuser_{first_name.lower()}",
                "password": "testpass123",
                "position": "Operátor",
                "weekly_hours": "40",
            },
        )

    for employee in get_employees():
        post(
            client,
            f"/employees/{employee[0]}/departments/add",
            data={"department_id": str(dep_id), "weekly_hours": "40"},
        )
        post(
            client,
            "/shifts/add",
            data={
                "employee_id": str(employee[0]),
                "department_id": str(dep_id),
                "shift_date": "2026-09-21",
                "start_time": "06:00",
                "end_time": "14:00",
                "shift_type": "Ranná",
            },
        )

    result = get_understaffed_shifts("2026-09-01", "2026-09-30")

    assert len(result) == 1
    assert result[0]["scheduled"] == 2
    assert result[0]["min_staff"] == 3
    assert result[0]["department_name"] == "Výroba"


def test_calendar_page_shows_capacity_warning(client):
    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(client, "/departments/add", data={"name": "Výroba", "min_staff": "3"})
    dep_id = get_departments()[0][0]

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Ján",
            "last_name": "Test",
            "username": "testuser11",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": "40",
        },
    )
    employee_id = get_employees()[0][0]

    post(
        client,
        f"/employees/{employee_id}/departments/add",
        data={"department_id": str(dep_id), "weekly_hours": "40"},
    )
    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(dep_id),
            "shift_date": "2026-09-21",
            "start_time": "06:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = client.get("/calendar?year=2026&month=9")
    body = response.get_data(as_text=True)

    assert "Nedostatočné obsadenie" in body
    assert "naplánovaných 1" in body


def test_api_employee_departments(client):
    employee_id, department_id = _create_employee_with_department(client)

    response = client.get(f"/api/employees/{employee_id}/departments")

    assert response.status_code == 200
    assert response.get_json() == [{"id": department_id, "name": "Výroba"}]


def test_api_shifts_events_for_fullcalendar(client):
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

    response = client.get("/api/shifts?year=2026&month=9")
    events = response.get_json()

    assert len(events) == 1
    assert events[0]["start"] == "2026-09-21T08:00"


def test_api_shifts_events_with_date_range_spanning_month_boundary(client):
    """Regresný test: FullCalendar posiela pre mesačnú mriežku začiatok
    a koniec zarovnané na celé týždne, čo môže siahať do susedných
    mesiacov. API musí správne vrátiť smeny podľa reálneho rozsahu
    (start/end), nielen podľa year/month prvého dňa mriežky."""

    employee_id, department_id = _create_employee_with_department(client)

    post(
        client,
        "/shifts/add",
        data={
            "employee_id": str(employee_id),
            "department_id": str(department_id),
            "shift_date": "2026-09-01",  # utorok - mriežka začína pondelkom 31.8.
            "start_time": "08:00",
            "end_time": "14:00",
            "shift_type": "Ranná",
        },
    )

    response = client.get("/api/shifts?start=2026-08-31&end=2026-10-12")
    events = response.get_json()

    assert len(events) == 1
    assert events[0]["start"] == "2026-09-01T08:00"


def test_api_move_shift_respects_validation(client):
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
    token = _csrf_token_for(client, "/departments")

    response = client.post(
        f"/api/shifts/{shift_id}/move",
        json={
            "shift_date": "2026-09-21",
            "start_time": "09:00",
            "end_time": "15:00",
        },
        headers={"X-CSRFToken": token},
    )

    assert response.status_code == 200
    assert response.get_json() == {"ok": True}


def test_shifts_export_xlsx(client):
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

    response = client.get("/shifts/export.xlsx")

    assert response.status_code == 200
    assert response.mimetype == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(response.data) > 0


def test_shifts_export_pdf(client):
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

    response = client.get("/shifts/export.pdf")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data[:4] == b"%PDF"


def test_calendar_export_pdf(client):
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

    response = client.get("/calendar/export.pdf?year=2026&month=9")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data[:4] == b"%PDF"
