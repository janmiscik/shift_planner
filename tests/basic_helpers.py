"""Pomocné funkcie pre rozdelené integračné testy test_basic."""

import re


def _extract_csrf_token(html):
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match is not None, "CSRF token sa v stránke nenašiel"
    return match.group(1)


def get(client, url):
    return client.get(url)


def post(client, url, data=None):
    """POST s automaticky doplneným CSRF tokenom (GET tej istej URL
    najprv vytiahne token zo skrytého poľa formulára)."""

    response = client.get(url)
    token = _extract_csrf_token(response.get_data(as_text=True))

    payload = {"csrf_token": token}
    payload.update(data or {})

    return client.post(url, data=payload, follow_redirects=True)


def _publish_week(client, week_date="2026-09-21"):
    """Zverejní týždeň v predvolenej pobočke (nové smeny sú koncept,
    zamestnanec ich uvidí až po zverejnení)."""

    from app.services.branch_service import get_default_branch_id

    return post(
        client,
        "/shifts/publish",
        data={
            "branch_id": str(get_default_branch_id()),
            "week_date": week_date,
            "action": "publish",
        },
    )


def _csrf_token_for(client, page_url):
    response = client.get(page_url)
    return _extract_csrf_token(response.get_data(as_text=True))


def _create_employee_with_department(client, weekly_hours="20", dept_hours="10"):
    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(
        client,
        "/employees/add",
        data={
            "first_name": "Jana",
            "last_name": "Nová",
            "username": "testuser2",
            "password": "testpass123",
            "position": "Operátor",
            "weekly_hours": weekly_hours,
        },
    )
    post(client, "/departments/add", data={"name": "Výroba"})

    employee_id = get_employees()[0][0]
    department_id = get_departments()[0][0]

    post(
        client,
        f"/employees/{employee_id}/departments/add",
        data={"department_id": str(department_id), "weekly_hours": dept_hours},
    )

    return employee_id, department_id


def _setup_department_filter_scenario(client):
    """Ján je priradený len k Výrobe, Eva k Výrobe aj Skladu, Peter
    nikam. Všetky ich smeny sú pridané BEZ explicitného oddelenia
    (simulácia starších dát pred zavedením poľa oddelenia)."""

    from app.services.department_service import get_departments
    from app.services.employee_service import get_employees

    post(client, "/departments/add", data={"name": "Výroba"})
    post(client, "/departments/add", data={"name": "Sklad"})

    departments = get_departments()
    vyroba_id = next(d[0] for d in departments if d[1] == "Výroba")
    sklad_id = next(d[0] for d in departments if d[1] == "Sklad")

    for first_name in ("Ján", "Eva", "Peter"):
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

    employees = get_employees()
    jan_id = next(e[0] for e in employees if e[1] == "Ján")
    eva_id = next(e[0] for e in employees if e[1] == "Eva")
    peter_id = next(e[0] for e in employees if e[1] == "Peter")

    post(
        client,
        f"/employees/{jan_id}/departments/add",
        data={"department_id": str(vyroba_id), "weekly_hours": "40"},
    )
    post(
        client,
        f"/employees/{eva_id}/departments/add",
        data={"department_id": str(vyroba_id), "weekly_hours": "20"},
    )
    post(
        client,
        f"/employees/{eva_id}/departments/add",
        data={"department_id": str(sklad_id), "weekly_hours": "20"},
    )

    for employee_id in (jan_id, eva_id, peter_id):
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

    return {
        "vyroba_id": vyroba_id,
        "sklad_id": sklad_id,
        "jan_id": jan_id,
        "eva_id": eva_id,
        "peter_id": peter_id,
    }


def _make_sqlite_db(path, names):
    """Skutočná (malá) SQLite databáza s tabuľkou employees - zálohy sa
    teraz overujú, takže "falošný" obsah súboru už neprejde."""

    import sqlite3

    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE IF NOT EXISTS employees (name TEXT)")
    connection.execute("DELETE FROM employees")
    connection.executemany(
        "INSERT INTO employees (name) VALUES (?)", [(name,) for name in names]
    )
    connection.commit()
    connection.close()


def _employee_names(path):
    import sqlite3

    connection = sqlite3.connect(path)

    try:
        return sorted(
            row[0] for row in connection.execute("SELECT name FROM employees")
        )
    finally:
        connection.close()


def _logout(client):
    token = _csrf_token_for(client, "/")
    client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
