"""Spoločné nastavenie testov.

Predvolene každý test beží na vlastnej dočasnej SQLite databáze.

Celú sadu testov možno spustiť aj proti PostgreSQL - nastav
``TEST_DATABASE_URL`` na PRÁZDNU testovaciu databázu (POZOR: pred
každým testom sa v nej zmaže všetko!), napr. v PowerShelli:

    $env:TEST_DATABASE_URL = "postgresql://planner:heslo@localhost:5432/shift_planner_test"
    python -m pytest -q

Testy špecifické pre SQLite (súborové zálohy a pod.) sa v tomto režime
preskočia.
"""

import os

import pytest

from tests.basic_helpers import _extract_csrf_token

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

if TEST_DATABASE_URL:
    import app.web.app as app_module

    _original_create_app = app_module.create_app
    _previous_apps = []

    def _create_app_on_postgres(database_path=None, **options):
        if database_path is not None:
            # Test si EXPLICITNE žiada vlastnú, izolovanú databázu (napr.
            # matica izolácie pobočiek, testy súbežnosti, viacero appiek v
            # jednom teste) - to treba rešpektovať a NEPRESMEROVAŤ na
            # zdieľanú PostgreSQL databázu. Inak by každé ďalšie
            # create_app() volanie (čo i len z iného testu v tom istom
            # module) vymazalo (DROP SCHEMA) dáta, ktoré si vytvoril
            # predošlý test - presne to spôsobovalo, že v postgres CI
            # jobe "zmizli" používatelia vytvorení v module-scoped
            # fixture uprostred behu.
            return _original_create_app(database_path=database_path, **options)

        from app.extensions import db

        # Uvoľni spojenia z predchádzajúcich testov (PostgreSQL má
        # limit súbežných pripojení).
        while _previous_apps:
            previous = _previous_apps.pop()

            with previous.app_context():
                db.session.remove()
                db.engine.dispose()

        os.environ["DATABASE_URL"] = TEST_DATABASE_URL

        app = _original_create_app(database_path=None, **options)

        with app.app_context(), db.engine.begin() as connection:
            connection.exec_driver_sql("DROP SCHEMA public CASCADE")
            connection.exec_driver_sql("CREATE SCHEMA public")

        _previous_apps.append(app)

        return app

    # Verzia bez mazania databázy - pre testy, ktoré potrebujú, aby sa
    # dáta medzi dvomi vytvoreniami appky zachovali (napr. migrácia).
    app_module._create_app_keep_data = lambda: _original_create_app(
        database_path=None
    )
    app_module.create_app = _create_app_on_postgres


@pytest.fixture(scope="session", autouse=True)
def fast_sqlite_for_tests():
    """Testovacie databázy sú dočasné súbory, takže im nevadí, že sa
    zápis nesynchronizuje s diskom po každom commite (na Windowse s
    antivírusom je to hlavný dôvod pomalých testov). Platí LEN pre
    testy a LEN pre SQLite; produkčná appka ostáva pri bezpečnom
    predvolenom nastavení."""

    import sqlite3

    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    def relax_durability(dbapi_connection, connection_record):
        if isinstance(dbapi_connection, sqlite3.Connection):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA synchronous=OFF")
            cursor.execute("PRAGMA journal_mode=MEMORY")
            cursor.close()

    event.listen(Engine, "connect", relax_durability)

    yield

    event.remove(Engine, "connect", relax_durability)


@pytest.fixture(scope="session", autouse=True)
def fast_password_hashing():
    """Testy vytvárajú tisíce účtov a prihlásení. Bežná (bezpečná) metóda
    ``scrypt`` trvá ~190 ms na vytvorenie a ~75 ms na overenie hesla, čo
    predlžovalo beh testov o minúty (najmä na Windowse). V testoch ju
    nahradíme rýchlou metódou; ``check_password_hash`` si poradí s
    ľubovoľnou, takže overovanie funguje rovnako. Produkčný kód sa
    NEMENÍ (pozri ``tests/test_password_hashing.py``)."""

    import functools

    from werkzeug.security import generate_password_hash

    from app.services import auth_service

    patcher = pytest.MonkeyPatch()
    patcher.setattr(
        auth_service,
        "generate_password_hash",
        functools.partial(generate_password_hash, method="pbkdf2:sha256:1000"),
    )

    yield

    patcher.undo()


@pytest.fixture(autouse=True)
def disable_rate_limiting_by_default(monkeypatch):
    """Rate limiter (app/web/rate_limit.py) je v produkcii zámerne
    prísny - veľa existujúcich testov (napr. matica izolácie pobočiek)
    však zámerne robí desiatky rýchlych požiadaviek v rámci JEDNÉHO
    testu, čo nesúvisí s testovaním rate limitu samotného. Preto je v
    testoch predvolene VYPNUTÝ; testy v tests/test_rate_limit.py si ho
    explicitne zapnú, keď ho chcú overiť."""

    monkeypatch.setenv("RATE_LIMIT_DISABLED", "1")


def pytest_collection_modifyitems(config, items):
    if not TEST_DATABASE_URL:
        return

    skip_sqlite_only = pytest.mark.skip(
        reason="test je špecifický pre SQLite (súbor databázy)"
    )

    for item in items:
        if "sqlite_only" in item.keywords:
            item.add_marker(skip_sqlite_only)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "sqlite_only: test funguje len na SQLite (preskočí sa pri "
        "TEST_DATABASE_URL)",
    )



# Fixture pôvodne definovaná v test_basic.py; spoločná pre rozdelené moduly.
@pytest.fixture
def client(tmp_path):
    """Flask test client s dočasnou, prázdnou databázou pre každý test.

    Appka sa vytvára nanovo pre KAŽDÝ test cez ``create_app()``
    (application factory) s vlastnou dočasnou cestou k SQLite súboru
    - vďaka tomu má každý test naozaj izolovanú databázu aj so
    SQLAlchemy (ktoré si engine viaže na konkrétnu appku pri jej
    vytvorení).

    Automaticky sa prihlási ako administrátor (``testmanager`` - názov
    ostal z čias, keď bol jediným typom účtu manažér), keďže všetky
    routy okrem /login vyžadujú prihlásenie - testy zamerané priamo na
    prihlasovanie/role si robia vlastné prihlásenie/odhlásenie.
    """

    db_path = tmp_path / "test_shift_planner.db"

    from app.extensions import db
    from app.web.app import create_app

    flask_app = create_app(database_path=db_path)
    flask_app.config.update(TESTING=True, WTF_CSRF_ENABLED=True)

    with flask_app.app_context():
        db.create_all()

        from app.services.auth_service import create_admin

        create_admin("testmanager", "testpassword123")

    with flask_app.test_client() as test_client:
        login_page = test_client.get("/login")
        token = _extract_csrf_token(login_page.get_data(as_text=True))

        test_client.post(
            "/login",
            data={
                "csrf_token": token,
                "username": "testmanager",
                "password": "testpassword123",
            },
            follow_redirects=True,
        )

        yield test_client
