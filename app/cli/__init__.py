"""Správcovské príkazy pre Shift Planner.

Použitie:
    python manage.py migrate               # aplikuje databázové migrácie
                                            # (najprv automaticky zálohuje
                                            # existujúcu databázu)
    python manage.py import-sqlite [cesta] # jednorazovo skopíruje dáta zo
                                            # SQLite do PostgreSQL
                                            # (DATABASE_URL), pozri
                                            # DEPLOYMENT.md
    python manage.py email-status          # stav e-mailových upozornení
                                            # (SMTP, fronta)
    python manage.py send-test-email <adresa>  # skúšobný e-mail cez SMTP
    python manage.py send-emails           # odošle e-maily z fronty
                                            # (inak ich posiela server sám)
    python manage.py email-prune <dni>     # zmaže odoslané e-maily
                                            # staršie ako <dni> (min. 7)
    python manage.py audit-prune <dni>     # zmaže záznamy zmien (audit log)
                                            # staršie ako <dni> (min. 30)
    python manage.py verify-backup [nazov] # overí zálohu (integrita + skúšobná
                                            # obnova do dočasného priečinka);
                                            # bez názvu najnovšiu
    python manage.py serve                 # spustí produkčný server
                                            # (waitress); vyžaduje vlastný
                                            # SECRET_KEY, pozri DEPLOYMENT.md
    python manage.py runserver             # spustí vývojový webový server
                                            # (HOST, PORT, FLASK_DEBUG sa dajú
                                            # nastaviť premennými prostredia;
                                            # pri inom hoste než localhost je
                                            # debug vždy vypnutý)
    python manage.py create-admin <meno>   # vytvorí administrátorský účet
                                            # (meno je nepovinné, opýta sa)
    python manage.py create-manager <meno> # vytvorí manažérsky účet
                                            # (opýta sa na pobočky, ktoré
                                            # bude spravovať)
    python manage.py backup                # ručne zálohuje databázu
    python manage.py list-backups          # vypíše dostupné zálohy
    python manage.py restore <nazov_suboru> # obnoví databázu zo zálohy
    python manage.py cleanup-duplicates    # zmaže PRESNE identické duplicity
    python manage.py find-overlaps         # nájde prekrývajúce sa smeny
                                            # (aj keď nie sú identické) -
                                            # nič nemaže, len vypíše
    python manage.py backfill-departments  # doplní oddelenie do starších
                                            # smien, kde chýba a je to
                                            # jednoznačné

Databáza je od tejto verzie spravovaná cez SQLAlchemy + Alembic
(``python manage.py migrate``). Vstavaná detekcia rozozná tri stavy:
  - úplne nová databáza -> vytvorí všetky tabuľky od začiatku,
  - existujúca databáza zo staršej verzie appky (pred prechodom na
    Alembic) -> jej schéma je už aktuálna, len sa označí ako taká
    (Alembic "stamp"), nič sa neprepisuje ani nemaže,
  - databáza už spravovaná Alembicom -> normálna aktualizácia.

Pred KAŽDOU migráciou existujúcej databázy sa automaticky vytvorí
záloha (do ``app/data/backups/``), pre prípad, že by sa niečo
pokazilo.

Databáza: predvolene SQLite súbor. Pre nasadenie na viac pobočiek
nastav v ``.env`` premennú ``DATABASE_URL`` (PostgreSQL), napr.
``postgresql://uzivatel:heslo@localhost:5432/shift_planner``. Zálohy sa
potom robia cez ``pg_dump`` (musí byť nainštalovaný).
"""

import sys

from app.cli.accounts import run_create_user
from app.cli.backups import (
    run_backup,
    run_list_backups,
    run_restore,
    run_verify_backup,
)
from app.cli.database import run_import_sqlite, run_migrate, run_status
from app.cli.mail import (
    run_email_prune,
    run_email_status,
    run_send_emails,
    run_send_test_email,
)
from app.cli.maintenance import (
    backfill_departments,
    cleanup_duplicates,
    find_overlaps,
    run_audit_prune,
)
from app.cli.server import run_dev_server, run_serve


def _argument(index):
    """Argument príkazu (``sys.argv[index]``) alebo ``None``. ``sys.argv``
    sa číta až pri volaní, aby ho vedeli testy podvrhnúť."""

    return sys.argv[index] if len(sys.argv) > index else None


def _restore_command():
    arguments = [a for a in sys.argv[2:] if a != "--yes"]

    if len(arguments) != 1:
        print(
            "Použitie: python manage.py restore <nazov_zalohy> [--yes]\n"
            "Zoznam dostupných záloh: python manage.py list-backups"
        )
        sys.exit(1)

    run_restore(arguments[0], assume_yes="--yes" in sys.argv[2:])


# Názov príkazu -> funkcia bez parametrov (argumenty si berie z sys.argv).
COMMANDS = {
    "migrate": run_migrate,
    "runserver": run_dev_server,
    "serve": run_serve,
    "email-status": run_email_status,
    "send-test-email": lambda: run_send_test_email(_argument(2)),
    "send-emails": run_send_emails,
    "email-prune": lambda: run_email_prune(_argument(2)),
    "audit-prune": lambda: run_audit_prune(_argument(2)),
    "import-sqlite": lambda: run_import_sqlite(_argument(2)),
    "create-admin": lambda: run_create_user(_argument(2), "admin"),
    "create-manager": lambda: run_create_user(_argument(2), "manager"),
    "status": run_status,
    "backup": run_backup,
    "list-backups": run_list_backups,
    "verify-backup": lambda: run_verify_backup(_argument(2)),
    "restore": _restore_command,
    "cleanup-duplicates": cleanup_duplicates,
    "find-overlaps": find_overlaps,
    "backfill-departments": backfill_departments,
}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return

    command = sys.argv[1]
    handler = COMMANDS.get(command)

    if handler is None:
        print(f"Neznámy príkaz: {command}")
        print(__doc__)
        return

    handler()
