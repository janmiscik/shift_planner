"""Testy bezpečnostných opráv: deaktivované účty, neplatnosť session po
zmene hesla, CSP hlavička, escapovanie vzorcov v exportoch a limit
skúšobných e-mailov."""

import os

import pytest
from flask_migrate import upgrade

from app.services.auth_service import (
    create_admin,
    create_employee_user,
    get_user_by_username,
    set_user_email,
)
from app.services.employee_service import add_employee, set_employee_active
from app.services.text_utils import safe_cell
from app.web.app import create_app

PASSWORD = "Heslo12345!x"


@pytest.fixture
def app(tmp_path):
    os.environ["RATE_LIMIT_DISABLED"] = "1"
    application = create_app(database_path=str(tmp_path / "t.db"))
    application.config["WTF_CSRF_ENABLED"] = False
    application.config["TESTING"] = True

    with application.app_context():
        upgrade()
        create_admin("admin", PASSWORD)
        employee_id = add_employee("Jozef", "Mrkvička", "Predavač", 40)
        create_employee_user(employee_id, "jozko", PASSWORD)
        application.config["TEST_EMPLOYEE_ID"] = employee_id

    yield application


def login(app, username):
    client = app.test_client()
    client.post("/login", data={"username": username, "password": PASSWORD})

    return client


def test_active_employee_can_log_in(app):
    client = login(app, "jozko")

    assert client.get("/my-schedule").status_code == 200


def test_deactivated_employee_cannot_log_in(app):
    with app.app_context():
        set_employee_active(app.config["TEST_EMPLOYEE_ID"], 0)

    client = login(app, "jozko")

    assert client.get("/my-schedule").status_code == 302


def test_existing_session_stops_working_after_deactivation(app):
    client = login(app, "jozko")
    assert client.get("/my-schedule").status_code == 200

    with app.app_context():
        set_employee_active(app.config["TEST_EMPLOYEE_ID"], 0)

    assert client.get("/my-schedule").status_code == 302


def test_password_change_invalidates_other_sessions(app):
    stolen = login(app, "jozko")
    current = login(app, "jozko")

    response = current.post(
        "/account/password",
        data={
            "current_password": PASSWORD,
            "new_password": "NoveHeslo98765!y",
            "confirm_password": "NoveHeslo98765!y",
        },
    )

    # po úspešnej zmene je prihlásený používateľ presmerovaný a ostáva
    # prihlásený, stará (napr. odcudzená) session už neplatí
    assert response.status_code == 302
    assert current.get("/my-schedule").status_code == 200
    assert stolen.get("/my-schedule").status_code == 302


def test_old_format_session_is_rejected(app):
    client = app.test_client()

    with client.session_transaction() as session:
        session["_user_id"] = "1"
        session["_fresh"] = True

    assert client.get("/").status_code == 302


def test_csp_header_present(app):
    response = app.test_client().get("/login")
    csp = response.headers["Content-Security-Policy"]

    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp
    assert "https://cdnjs.cloudflare.com" in csp


def test_csp_blocks_inline_scripts_without_nonce(app):
    client = login(app, "admin")
    csp = client.get("/shifts/add").headers["Content-Security-Policy"]
    script_src = next(
        part for part in csp.split("; ") if part.startswith("script-src")
    )

    assert "'unsafe-inline'" not in script_src
    assert "'nonce-" in script_src


def test_csp_nonce_matches_inline_scripts_and_changes_per_request(app):
    import re

    client = login(app, "admin")
    nonces = []

    for _ in range(2):
        response = client.get("/shifts/add")
        html = response.get_data(as_text=True)
        header_nonce = re.search(
            r"'nonce-([^']+)'", response.headers["Content-Security-Policy"]
        ).group(1)

        inline = re.findall(r"<script nonce=\"([^\"]+)\">", html)

        assert inline and set(inline) == {header_nonce}
        nonces.append(header_nonce)

    assert nonces[0] != nonces[1]


def test_templates_have_no_inline_event_handlers():
    import pathlib
    import re

    templates = pathlib.Path("app/web/templates")
    pattern = re.compile(r"\son(?:change|submit|click|input|load|focus|blur)\s*=", re.IGNORECASE)

    offenders = [
        path.name
        for path in templates.glob("*.html")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []


def test_script_tags_without_src_always_have_nonce():
    import pathlib
    import re

    pattern = re.compile(r"<script(?![^>]*\b(?:src|nonce)=)[^>]*>")

    offenders = [
        path.name
        for path in pathlib.Path("app/web/templates").glob("*.html")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []


@pytest.mark.parametrize(
    "value, expected",
    [
        ("=1+1", "'=1+1"),
        ("+cmd", "'+cmd"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("-abc", "'-abc"),
        ("-1,50", "-1,50"),
        ("-5", "-5"),
        ("Anna", "Anna"),
        ("", ""),
        (None, None),
        (7, 7),
    ],
)
def test_safe_cell(value, expected):
    assert safe_cell(value) == expected


def test_test_email_is_rate_limited(app, monkeypatch):
    sent = []

    monkeypatch.setattr(
        "app.web.routes.auth.smtp_configured", lambda: True
    )
    monkeypatch.setattr(
        "app.web.routes.auth.send_message",
        lambda *args, **kwargs: sent.append(args),
    )

    with app.app_context():
        set_user_email(get_user_by_username("jozko").id, "jozko@firma.sk")

    client = login(app, "jozko")

    for _ in range(5):
        client.post("/account/settings/test-email")

    assert len(sent) == 3


def test_test_email_error_hides_details(app, monkeypatch):
    monkeypatch.setattr(
        "app.web.routes.auth.smtp_configured", lambda: True
    )

    def boom(*args, **kwargs):
        raise RuntimeError("smtp.tajny-server.sk: heslo zamietnuté")

    monkeypatch.setattr("app.web.routes.auth.send_message", boom)

    with app.app_context():
        set_user_email(get_user_by_username("jozko").id, "jozko@firma.sk")

    client = login(app, "jozko")
    response = client.post(
        "/account/settings/test-email", follow_redirects=True
    )

    assert b"tajny-server" not in response.data
    assert b"Odoslanie zlyhalo" in response.data
