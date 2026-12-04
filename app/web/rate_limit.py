"""Rate limiting na úrovni celej appky (nielen prihlásenie).

Chráni pred skriptovaným zahltením appky požiadavkami - napr. robot
rýchlo opakujúci POST na formulár, alebo skript bijúci do JSON API
(``/api/shifts/<id>/move``). Limit je VŽDY na dvojicu (IP adresa,
prihlásený používateľ, alebo "anon") - jeden preťažený účet tak
nezablokuje ostatných, čo je dôležité najmä za firemnou sieťou (NAT),
kde viac ľudí zdieľa jednu verejnú IP.

Prihlásenie (hádanie hesiel) má svoj vlastný, prísnejší mechanizmus -
pozri ``app/services/login_throttle.py``; tento limiter sa naň
nevzťahuje (``/login`` je mimo blueprintu ``main``... v skutočnosti JE
v ňom, ale endpoint je v zozname výnimiek nižšie, aby sa oba
mechanizmy neprekrývali zbytočne prísne).

Tri skupiny, každá nastaviteľná cez premenné prostredia (vzor
``<SKUPINA>_LIMIT`` / ``<SKUPINA>_WINDOW_SECONDS``):
  - ``api``   - JSON API (napr. presun smeny v kalendári ťahaním),
  - ``write`` - bežné formuláre (POST/PUT/DELETE mimo API),
  - ``read``  - GET požiadavky (voľný limit, len poistka proti
                automatizovanému prehľadávaniu).
"""

import os

from flask import current_app, g, jsonify, redirect, render_template, request
from flask_login import current_user

from app.services.rate_limiter import RateLimitExceeded, limiter_from_env

# Endpointy, na ktoré sa tento (všeobecný) limiter nevzťahuje - majú
# vlastný, špecializovanejší mechanizmus, alebo limitovanie pre ne
# nedáva zmysel.
_EXEMPT_ENDPOINTS = {
    "main.login_page",            # vlastný LoginThrottle
    "main.send_test_email_page",  # admin-only, zámerne zriedkavé
}


def _client_ip():
    return request.remote_addr or "unknown"


def _actor_key():
    if current_user.is_authenticated:
        return f"user:{current_user.id}"

    return "anon"


def _group_for_request():
    if request.method == "GET" or request.method == "HEAD":
        return "read"

    if request.path.startswith("/api/"):
        return "api"

    return "write"


def _limiter_enabled():
    return os.environ.get("RATE_LIMIT_DISABLED", "0") != "1"


def init_rate_limiters(app):
    """Zaregistruje limitery appky (volá ``create_app``)."""

    app.extensions["rate_limiters"] = {
        "read": limiter_from_env("RATE_LIMIT_READ", default_limit=300, default_window_seconds=60),
        "write": limiter_from_env("RATE_LIMIT_WRITE", default_limit=30, default_window_seconds=60),
        "api": limiter_from_env("RATE_LIMIT_API", default_limit=90, default_window_seconds=60),
    }

    @app.before_request
    def _enforce_rate_limit():
        if not _limiter_enabled():
            return None

        if request.endpoint in _EXEMPT_ENDPOINTS or request.endpoint is None:
            return None

        group = _group_for_request()
        limiter = current_app.extensions["rate_limiters"][group]
        key = (_client_ip(), _actor_key())

        try:
            limiter.check(key)
        except RateLimitExceeded as error:
            current_app.logger.warning(
                "Rate limit (%s) prekročený: %s endpoint=%s",
                group, key, request.endpoint,
            )

            return _too_many_requests_response(error, group)

        return None


def _too_many_requests_response(error, group):
    message = (
        "Príliš veľa požiadaviek. Skús to znova o "
        f"{error.retry_after_seconds} s."
    )

    if request.path.startswith("/api/"):
        response = jsonify({"error": message})
    else:
        response = render_template("rate_limited.html", message=message)
        response = current_app.make_response(response)

    response.status_code = 429
    response.headers["Retry-After"] = str(error.retry_after_seconds)

    return response
