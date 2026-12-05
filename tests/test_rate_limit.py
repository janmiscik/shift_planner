"""Testy rate limitera (API a zápisové formuláre, nielen /login)."""

import time

import pytest

from app.services.rate_limiter import RateLimitExceeded, RateLimiter


def test_limiter_allows_up_to_the_limit_and_then_blocks():
    clock = {"now": 0.0}
    limiter = RateLimiter(limit=3, window_seconds=60, clock=lambda: clock["now"])

    for _ in range(3):
        limiter.check("k")

    with pytest.raises(RateLimitExceeded):
        limiter.check("k")


def test_limiter_window_slides_and_frees_up():
    clock = {"now": 0.0}
    limiter = RateLimiter(limit=2, window_seconds=10, clock=lambda: clock["now"])

    limiter.check("k")       # t=0
    clock["now"] = 5
    limiter.check("k")       # t=5 (2 hity v okne, limit dosiahnutý)

    with pytest.raises(RateLimitExceeded):
        limiter.check("k")   # ešte stále v okne (0..10)

    clock["now"] = 20        # dávno mimo pôvodného okna
    limiter.check("k")       # limit sa uvoľnil


def test_limiter_keys_are_independent():
    limiter = RateLimiter(limit=1, window_seconds=60)

    limiter.check("a")
    limiter.check("b")   # iný kľúč, vlastný limit

    with pytest.raises(RateLimitExceeded):
        limiter.check("a")


def test_retry_after_is_positive_and_sane():
    clock = {"now": 0.0}
    limiter = RateLimiter(limit=1, window_seconds=30, clock=lambda: clock["now"])

    limiter.check("k")

    with pytest.raises(RateLimitExceeded) as exc:
        limiter.check("k")

    assert 0 < exc.value.retry_after_seconds <= 30


@pytest.fixture
def app(tmp_path, monkeypatch):
    # Globálne (pre všetky ostatné testy) je rate limiter vypnutý - pozri
    # tests/conftest.py. Tu ho explicitne zapneme, aby sme ho mohli overiť.
    monkeypatch.setenv("RATE_LIMIT_DISABLED", "0")
    monkeypatch.setenv("RATE_LIMIT_WRITE_LIMIT", "2")
    monkeypatch.setenv("RATE_LIMIT_WRITE_WINDOW_SECONDS", "60")
    monkeypatch.setenv("RATE_LIMIT_API_LIMIT", "2")
    monkeypatch.setenv("RATE_LIMIT_API_WINDOW_SECONDS", "60")
    monkeypatch.setenv("RATE_LIMIT_READ_LIMIT", "2")
    monkeypatch.setenv("RATE_LIMIT_READ_WINDOW_SECONDS", "60")

    from app.extensions import db
    from app.web.app import create_app

    application = create_app(database_path=tmp_path / "rl.db")
    application.config.update(TESTING=True, WTF_CSRF_ENABLED=False)

    with application.app_context():
        db.create_all()

        from app.services.auth_service import create_admin

        create_admin("admin", "adminpass1")

    return application


def login(client):
    client.post("/login", data={"username": "admin", "password": "adminpass1"})


def test_write_requests_are_limited_per_user_and_recover(app):
    client = app.test_client()
    login(client)

    r1 = client.post("/departments/add", data={"name": "A"})
    r2 = client.post("/departments/add", data={"name": "B"})
    r3 = client.post("/departments/add", data={"name": "C"})

    assert r1.status_code != 429
    assert r2.status_code != 429
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers


def test_different_users_from_the_same_ip_have_independent_limits(app):
    from app.extensions import db
    from app.services.auth_service import create_admin

    with app.app_context():
        create_admin("admin2", "adminpass1")

    first = app.test_client()
    login_response = first.post(
        "/login", data={"username": "admin", "password": "adminpass1"}
    )
    assert login_response.status_code == 302

    first.post("/departments/add", data={"name": "A"})
    first.post("/departments/add", data={"name": "B"})
    blocked = first.post("/departments/add", data={"name": "C"})
    assert blocked.status_code == 429

    second = app.test_client()
    login_response = second.post(
        "/login", data={"username": "admin2", "password": "adminpass1"}
    )
    assert login_response.status_code == 302

    not_blocked = second.post("/departments/add", data={"name": "D"})
    assert not_blocked.status_code != 429


def test_api_group_is_limited_separately_from_write_group(app):
    client = app.test_client()
    login(client)

    client.post("/departments/add", data={"name": "A"})
    client.post("/departments/add", data={"name": "B"})
    assert client.post("/departments/add", data={"name": "C"}).status_code == 429

    api_response = client.post(
        "/api/shifts/999999/move", json={"shift_date": "2026-01-01"}
    )
    assert api_response.status_code != 429
    assert api_response.get_json() is not None


def test_login_page_is_exempt_from_the_general_limiter(app):
    client = app.test_client()

    for _ in range(5):
        response = client.get("/login")

    assert response.status_code == 200


def test_can_be_disabled_via_env(app, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_DISABLED", "1")

    client = app.test_client()
    login(client)

    for _ in range(5):
        response = client.post("/departments/add", data={"name": "X"})

    assert response.status_code != 429
