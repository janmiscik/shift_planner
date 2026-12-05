"""Spúšťanie servera: ``serve`` (produkcia) a ``runserver`` (vývoj)."""

import sys


def run_serve():
    """Produkčný server (waitress) - bez debuggera, viac vlákien."""

    import os

    from app.web.app import create_app
    from app.web.config_check import explain, production_problems

    # Produkčný server: s nebezpečnou konfiguráciou (slabý SECRET_KEY,
    # cookie bez Secure za HTTPS proxy, počúvanie na sieti bez HTTPS...) sa
    # nespustí - nestačí len varovanie.
    problems = production_problems(check_listening=True)

    if problems:
        print("CHYBA: " + explain(problems))
        sys.exit(1)

    try:
        from waitress import serve
    except ImportError:
        print(
            "CHYBA: chýba balík 'waitress'. Nainštaluj závislosti: "
            "pip install -r requirements.txt"
        )
        sys.exit(1)

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    threads = int(os.environ.get("THREADS", "8"))

    behind_proxy = os.environ.get("BEHIND_PROXY", "0") == "1"

    if (
        behind_proxy
        and host not in ("127.0.0.1", "localhost")
        and not os.environ.get("TRUSTED_PROXY")
    ):
        print(
            "UPOZORNENIE: BEHIND_PROXY=1 a server počúva na sieťovej adrese, "
            "ale TRUSTED_PROXY nie je nastavený (predvolene sa dôveruje len "
            "127.0.0.1). Ak proxy beží na inom serveri, nastav jeho adresu v "
            "TRUSTED_PROXY, inak uvidí appka všetkých klientov ako adresu "
            "proxy."
        )

    app = create_app(production=True)

    from app.services.email_service import (
        smtp_configured,
        start_email_worker,
    )

    if smtp_configured():
        start_email_worker(app)
        print("E-mailové upozornenia: zapnuté (odosielač beží na pozadí).")
    else:
        print("E-mailové upozornenia: vypnuté (SMTP_HOST nie je nastavený).")

    serve_options = {"host": host, "port": port, "threads": threads}

    if behind_proxy:
        # Waitress predvolene maže hlavičky X-Forwarded-* (aby ich nikto
        # nepodvrhol), takže by appka za proxy videla všetkých klientov
        # ako jednu adresu (a limit pokusov o prihlásenie by blokoval
        # všetkých naraz). Dôveryhodnému proxy (predvolene localhost,
        # inak TRUSTED_PROXY) ich výslovne povolíme; hlavičky od
        # čohokoľvek iného waitress naďalej zahodí.
        serve_options.update(
            trusted_proxy=os.environ.get("TRUSTED_PROXY", "127.0.0.1"),
            trusted_proxy_count=1,
            trusted_proxy_headers={
                "x-forwarded-for",
                "x-forwarded-proto",
                "x-forwarded-host",
            },
        )

    print(f"Server beží na http://{host}:{port} (vlákna: {threads}).")
    print("Zastavíš ho cez Ctrl+C.")

    serve(app, **serve_options)


def run_dev_server():
    """Vývojový server (``runserver``)."""

    import os

    from app.web.app import create_app

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))

    # Werkzeug debugger dovoľuje spúšťať kód - nikdy ho nezapíname,
    # ak je server dostupný zo siete (iný host než localhost).
    debug = os.environ.get("FLASK_DEBUG", "1") == "1" and host in (
        "127.0.0.1",
        "localhost",
    )

    create_app().run(host=host, port=port, debug=debug)
