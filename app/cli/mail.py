"""E-mailové príkazy: ``email-status``, ``send-test-email``, ``send-emails``, ``email-prune``."""

import sys


def run_email_status():
    """Zobrazí nastavenie e-mailových upozornení a stav fronty."""

    import os

    from app.services.email_service import (
        _smtp_settings,
        outbox_counts,
        sender_address,
        smtp_configured,
    )
    from app.web.app import create_app

    if not smtp_configured():
        print("E-mailové upozornenia: VYPNUTÉ (SMTP_HOST nie je nastavený).")
        print("Nastav SMTP_* v .env, pozri DEPLOYMENT.md.")
        return

    settings = _smtp_settings()

    print("E-mailové upozornenia: ZAPNUTÉ")
    print(f"  server     : {settings['host']}:{settings['port']} ({settings['security']})")
    print(f"  prihlásenie: {settings['user'] or '(bez prihlásenia)'}")
    print(f"  odosielateľ: {sender_address()}")
    print(f"  adresa appky: {os.environ.get('APP_BASE_URL') or '(nenastavená - e-maily bez odkazov)'}")

    app = create_app()

    with app.app_context():
        counts = outbox_counts()

    print("Fronta e-mailov:")

    for status in ("pending", "sending", "sent", "failed"):
        print(f"  {status}: {counts.get(status, 0)}")


def run_send_test_email(address):
    from app.services.email_service import (
        normalize_email,
        send_message,
        smtp_configured,
    )

    if not smtp_configured():
        print("SMTP_HOST nie je nastavený - e-maily sú vypnuté.")
        sys.exit(1)

    email, error = normalize_email(address)

    if error or email is None:
        print("Použitie: python manage.py send-test-email <e-mailová adresa>")
        sys.exit(1)

    try:
        send_message(
            email,
            "Skúšobný e-mail - Shift Planner",
            "Ak čítaš túto správu, e-mailové upozornenia fungujú.\n\n-- Shift Planner",
        )
    except Exception as exc:  # noqa: BLE001 - CLI musí zobraziť aj neočakávanú chybu SMTP.
        print(f"Odoslanie zlyhalo: {exc}")
        sys.exit(1)

    print(f"Skúšobný e-mail bol odoslaný na {email}.")


def run_send_emails():
    from app.services.email_service import process_outbox, smtp_configured
    from app.web.app import create_app

    if not smtp_configured():
        print("SMTP_HOST nie je nastavený - e-maily sú vypnuté.")
        sys.exit(1)

    app = create_app()

    with app.app_context():
        result = process_outbox(limit=500)

    print(
        f"Odoslaných: {result['sent']}, na opakovanie: {result['retry']}, "
        f"definitívne zlyhaných: {result['failed']}"
    )


def run_email_prune(days_text):
    from app.services.email_service import prune_sent
    from app.web.app import create_app

    try:
        days = int(days_text)
    except (TypeError, ValueError):
        print("Použitie: python manage.py email-prune <počet dní> (min. 7)")
        sys.exit(1)

    if days < 7:
        print("Dajú sa zmazať len odoslané e-maily staršie ako 7 dní.")
        sys.exit(1)

    app = create_app()

    with app.app_context():
        removed = prune_sent(days)

    print(f"Zmazaných odoslaných e-mailov starších ako {days} dní: {removed}")
