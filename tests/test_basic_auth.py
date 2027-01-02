"""Rozdelené integračné testy – test basic auth."""

from tests.basic_helpers import (
    _csrf_token_for,
    _logout,
)


def test_login_page_loads_when_logged_out(client):
    _logout(client)

    response = client.get("/login")

    assert response.status_code == 200
    assert "Prihlásiť sa" in response.get_data(as_text=True)


def test_unauthenticated_request_redirects_to_login(client):
    _logout(client)

    response = client.get("/employees", follow_redirects=True)

    assert response.status_code == 200
    assert "Prihlásiť sa" in response.get_data(as_text=True)


def test_login_with_wrong_password_is_rejected(client):
    _logout(client)

    token = _csrf_token_for(client, "/login")
    response = client.post(
        "/login",
        data={
            "csrf_token": token,
            "username": "testmanager",
            "password": "zle-heslo",
        },
        follow_redirects=True,
    )

    assert "Nesprávne používateľské meno alebo heslo" in response.get_data(
        as_text=True
    )


def test_login_with_correct_credentials_succeeds(client):
    _logout(client)

    token = _csrf_token_for(client, "/login")
    response = client.post(
        "/login",
        data={
            "csrf_token": token,
            "username": "testmanager",
            "password": "testpassword123",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    # Po prihlásení manažéra sa dostane na dashboard s plnou navigáciou.
    assert "Zamestnanci" in response.get_data(as_text=True)


def test_login_next_redirect_rejects_external_url(client):
    _logout(client)

    token = _csrf_token_for(client, "/login?next=https://evil.example.com/x")
    response = client.post(
        "/login?next=https://evil.example.com/x",
        data={"csrf_token": token, "username": "testmanager",
              "password": "testpassword123"},
        follow_redirects=False,
    )

    assert "evil.example.com" not in response.headers.get("Location", "")


def test_login_next_redirect_allows_internal_path(client):
    _logout(client)

    token = _csrf_token_for(client, "/login?next=/employees")
    response = client.post(
        "/login?next=/employees",
        data={"csrf_token": token, "username": "testmanager",
              "password": "testpassword123"},
        follow_redirects=False,
    )

    assert response.headers.get("Location") == "/employees"
