"""Webová aplikácia Shift Planner - zostavenie aplikácie (``create_app``).

Táto vrstva sa stará výlučne o spracovanie HTTP požiadaviek
(parsovanie vstupov, presmerovania, JSON odpovede). Biznis logika
a výpočty (kolízie smien, týždenné fondy, kalendárna mriežka,
exporty) žijú v ``app/services``.

Rozdelenie webovej vrstvy:
  - ``app/web/core.py``         - blueprint ``main`` a CSRF,
  - ``app/web/permissions.py``  - oprávnenia podľa rolí (zoznamy
                                  ``_*_ENDPOINTS``), kontrola prihlásenia,
  - ``app/web/helpers.py``      - rozsah pobočiek a spoločné pomocné funkcie,
  - ``app/web/routes/*.py``     - routy podľa oblastí (všetky v blueprinte
                                  ``main``, takže názvy endpointov sa
                                  rozdelením nezmenili).

Role: admin (všetko), manager (smeny a absencie na pridelených
pobočkách), employee (vlastný rozpis a export). Rozsah dát podľa
pobočiek rieši ``app/services/access_service.py``.
"""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    g,
)

from app.data.database import (
    is_sqlite_uri,
    resolve_database_uri,
)
from app.extensions import db, login_manager, migrate
from app.services.audit_service import (
    init_audit,
    to_local,
)
from app.services.login_throttle import LoginThrottle

# Import zaregistruje oprávnenia (before_request, context processor) a
# všetky routy do blueprintu ``main``.
from app.web import permissions, routes  # noqa: F401
from app.web.config_check import (
    is_production,
    validate_production_config,
    weak_secret_reason,
)
from app.web.core import (
    _DEFAULT_SECRET_KEY,
    bp,
    csrf,
)

# Názvy, ktoré odtiaľto očakávajú testy a ``manage.py``.
from app.web.permissions import (  # noqa: F401
    _COMMON_ENDPOINTS,
    _EMPLOYEE_ALLOWED_ENDPOINTS,
    _EMPLOYEE_BRANCH_VIEW_ENDPOINTS,
    _MANAGER_ALLOWED_ENDPOINTS,
    _OWN_SCHEDULE_ENDPOINTS,
    _PUBLIC_ENDPOINTS,
)

load_dotenv()


# Content-Security-Policy. Skripty len z vlastnej domény, z cdnjs
# (FullCalendar) a inline skripty s nonce-om (náhodná hodnota pre každú
# odpoveď, šablóny ju dávajú do ``<script nonce="{{ csp_nonce() }}">``).
# Inline handlery (``onchange``...) šablóny nepoužívajú - sú v
# ``static/app.js``. ``style-src 'unsafe-inline'`` ostáva kvôli
# ``style=`` atribútom v šablónach (riziko je oveľa nižšie než pri
# skriptoch). Blokuje aj ``<object>``, vloženie appky do cudzieho rámca a
# odosielanie formulárov na cudzie adresy.
def _content_security_policy(nonce):
    script_sources = ["'self'", "https://cdnjs.cloudflare.com"]

    if nonce:
        script_sources.append(f"'nonce-{nonce}'")

    return "; ".join(
        [
            "default-src 'self'",
            "script-src " + " ".join(script_sources),
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data:",
            "font-src 'self' data:",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


def _csp_nonce():
    """Nonce pre aktuálnu odpoveď (vytvorí sa pri prvom použití)."""

    if "csp_nonce" not in g:
        g.csp_nonce = secrets.token_urlsafe(16)

    return g.csp_nonce


def create_app(database_path=None, production=None):
    """Vytvorí a nakonfiguruje inštanciu Flask appky.

    ``database_path`` - explicitná cesta k SQLite súboru. Ak sa
    nezadá, použije sa ``DATABASE_URL`` z prostredia (napr.
    PostgreSQL), inak predvolený SQLite súbor z
    ``app/data/database.py``.
    Testy si sem posielajú vlastnú dočasnú cestu, aby mal každý test
    úplne izolovanú databázu (nutné pre správne fungovanie
    SQLAlchemy - engine sa viaže na appku pri jej vytvorení, nie pri
    každom volaní ako predtým s ručnými sqlite3 pripojeniami).
    """

    app = Flask(__name__)

    app.secret_key = os.environ.get("SECRET_KEY", _DEFAULT_SECRET_KEY)

    if production is None:
        production = is_production()

    if production:
        # Produkcia: nebezpečná konfigurácia (slabý kľúč, necookie-secure za
        # HTTPS proxy, ...) sa neodmieta len varovaním, ale spustenie sa zastaví.
        validate_production_config()
    elif app.secret_key == _DEFAULT_SECRET_KEY:
        print(
            "UPOZORNENIE: beží sa s predvoleným (nebezpečným) SECRET_KEY. "
            "Pred nasadením do produkcie nastav premennú prostredia "
            "SECRET_KEY na náhodný, tajný reťazec - napr.:\n"
            "  python -c \"import secrets; print(secrets.token_hex(32))\"\n"
            "V produkcii nastav aj APP_ENV=production - appka sa potom "
            "s nebezpečným nastavením odmietne spustiť."
        )
    elif weak_secret_reason(app.secret_key):
        print(
            f"UPOZORNENIE: SECRET_KEY {weak_secret_reason(app.secret_key)}. "
            "V produkcii (APP_ENV=production) by sa appka nespustila."
        )

    database_uri = resolve_database_uri(database_path)

    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    if not is_sqlite_uri(database_uri):
        # Server databázy môže zatvoriť nečinné spojenia - pred
        # použitím sa pripojenie overí, aby appka po výpadku/reštarte
        # databázy nepadala na "stale connection".
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
    else:
        # SQLite dovoľuje zapisovať len jednému pripojeniu naraz - pri
        # súbežných zápisoch (pozri app/services/concurrency.py) druhé
        # pripojenie POČKÁ namiesto okamžitého zlyhania na "database is
        # locked". Doba čakania (v sekundách) zodpovedá
        # LOCK_TIMEOUT_SECONDS, nastaviteľná cez SQLITE_BUSY_TIMEOUT.
        try:
            busy_timeout = float(os.environ.get("SQLITE_BUSY_TIMEOUT", "20"))
        except ValueError:
            busy_timeout = 20.0

        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "connect_args": {"timeout": busy_timeout}
        }

    # Bezpečnejšie session cookie. Za HTTPS (pri nasadení pre
    # pobočky) nastav SESSION_COOKIE_SECURE=1.
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    )
    app.config["REMEMBER_COOKIE_HTTPONLY"] = True
    app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
    app.config["REMEMBER_COOKIE_SECURE"] = app.config["SESSION_COOKIE_SECURE"]

    if os.environ.get("BEHIND_PROXY", "0") == "1":
        # Appka beží za reverzným proxy (Caddy/nginx), ktoré rieši
        # HTTPS. Bez tohto by Flask nevidel, že spojenie je HTTPS
        # (adresy, cookies) ani skutočnú IP klienta.
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=1, x_proto=1, x_host=1
        )

    migrations_dir = Path(__file__).resolve().parent.parent.parent / "migrations"

    db.init_app(app)
    migrate.init_app(app, db, directory=str(migrations_dir))
    csrf.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "main.login_page"
    login_manager.login_message = "Prosím, prihlás sa."
    login_manager.login_message_category = "error"

    app.extensions["login_throttle"] = LoginThrottle.from_env()

    from app.web.rate_limit import init_rate_limiters

    init_rate_limiters(app)

    init_audit()
    app.jinja_env.filters["local_time"] = to_local

    app.register_blueprint(bp)

    @app.context_processor
    def _inject_csp_nonce():
        return {"csp_nonce": _csp_nonce}

    @app.after_request
    def _add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            _content_security_policy(g.get("csp_nonce")),
        )

        if app.config["SESSION_COOKIE_SECURE"]:
            # Prehliadač si zapamätá, že appka je dostupná len cez HTTPS.
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )

        return response

    return app


if __name__ == "__main__":
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")
