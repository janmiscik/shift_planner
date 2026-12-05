"""Príkazy k zálohám: ``backup``, ``list-backups``, ``verify-backup``, ``restore``."""

import sys

from app.cli.database import database_uri


def run_backup():
    from app.data.database import DEFAULT_DATABASE_PATH, is_sqlite_uri
    from app.services.backup_service import (
        BackupError,
        create_backup,
        create_postgres_backup,
    )

    uri = database_uri()

    if not is_sqlite_uri(uri):
        try:
            backup_path = create_postgres_backup(uri, label="manualna")
        except BackupError as error:
            print(f"Záloha zlyhala: {error}")
            sys.exit(1)

        print(f"Záloha vytvorená: {backup_path}")
        return

    try:
        backup_path = create_backup(DEFAULT_DATABASE_PATH, label="manualna")
    except BackupError as error:
        print(f"Záloha zlyhala: {error}")
        sys.exit(1)

    if backup_path is None:
        print(
            "Databáza ešte neexistuje (žiadny súbor na zálohovanie) - "
            "spusti najprv 'python manage.py migrate'."
        )
    else:
        print(f"Záloha vytvorená: {backup_path}")


def run_list_backups():
    from app.data.database import DEFAULT_DATABASE_PATH
    from app.services.backup_service import list_backups

    backups = list_backups(DEFAULT_DATABASE_PATH)

    if not backups:
        print("Žiadne zálohy zatiaľ neexistujú.")
        return

    print(f"Dostupné zálohy ({len(backups)}):\n")

    for backup_path, size_bytes, created_at in backups:
        size_kb = size_bytes / 1024
        timestamp = created_at.strftime("%Y-%m-%d %H:%M:%S")
        print(f"  {backup_path.name}  ({size_kb:.0f} KB, {timestamp})")


def run_verify_backup(backup_filename=None):
    """Overí zálohu: integrita a SKÚŠOBNÁ OBNOVA do dočasného priečinka
    (skutočná databáza sa nemení). Bez názvu sa overí najnovšia záloha.
    Odporúča sa pravidelne (napr. raz týždenne) - záloha, z ktorej sa
    nedá obnoviť, je na nič."""

    from app.data.database import DEFAULT_DATABASE_PATH, is_sqlite_uri
    from app.services.backup_service import (
        BackupError,
        check_restorable,
        default_backups_dir,
        list_backups,
        resolve_managed_backup,
        verify_postgres_dump,
    )

    sqlite = is_sqlite_uri(database_uri())
    suffix = ".db" if sqlite else ".dump"

    try:
        if backup_filename is None:
            known = (
                list_backups(DEFAULT_DATABASE_PATH)
                if sqlite
                else list_backups(default_backups_dir() / "x.db")
            )
            candidates = [item[0] for item in known if item[0].suffix == suffix]

            if not candidates:
                print("Žiadne zálohy na overenie (python manage.py backup).")
                sys.exit(1)

            backup_path = candidates[0]
        elif sqlite:
            backup_path = resolve_managed_backup(
                backup_filename, DEFAULT_DATABASE_PATH, suffix=".db"
            )
        else:
            backup_path = resolve_managed_backup(
                backup_filename,
                backups_dir=default_backups_dir(),
                suffix=".dump",
            )

        info = (
            check_restorable(backup_path)
            if sqlite
            else verify_postgres_dump(backup_path)
        )
    except FileNotFoundError as error:
        print(str(error))
        print("Zoznam dostupných záloh: python manage.py list-backups")
        sys.exit(1)
    except BackupError as error:
        print(f"ZÁLOHA JE NEPOUŽITEĽNÁ: {error}")
        sys.exit(1)

    print(f"Záloha '{backup_path.name}' je v poriadku.")

    if sqlite:
        print("  integrita: ok, skúšobná obnova do dočasného priečinka: ok")
        print(f"  verzia migrácie: {info['alembic_version'] or '(neznáma)'}")

        for table, count in info["counts"].items():
            print(f"  {table}: {count}")
    elif info["checked_with_pg_restore"]:
        print("  pg_restore --list: ok")
    else:
        print("  (pg_restore nie je k dispozícii, skontrolovaná len hlavička)")


def run_restore(backup_filename, assume_yes=False):
    """Obnova databázy zo zálohy. Prijíma len NÁZOV zálohy zo zoznamu
    (``list-backups``), nie cestu."""

    from sqlalchemy.engine import make_url

    from app.data.database import DEFAULT_DATABASE_PATH, is_sqlite_uri
    from app.services.backup_service import (
        BackupError,
        default_backups_dir,
        resolve_managed_backup,
        restore_backup,
    )

    uri = database_uri()

    if not is_sqlite_uri(uri):
        # Obnova PostgreSQL prepíše celú databázu - radšej sa nerobí
        # automaticky, ale ručne a vedome. Názov zálohy sa aj tak overí,
        # aby sa do vypísaného príkazu nedostala cudzia cesta.
        try:
            backup_path = resolve_managed_backup(
                backup_filename,
                backups_dir=default_backups_dir(),
                suffix=".dump",
            )
        except FileNotFoundError as error:
            print(str(error))
            print("Zoznam dostupných záloh: python manage.py list-backups")
            sys.exit(1)
        except BackupError as error:
            print(f"Obnova odmietnutá: {error}")
            sys.exit(1)

        url = make_url(uri)

        print("Obnova PostgreSQL databázy sa robí ručne (prepíše všetky dáta).")
        print("1. Zastav appku a urob čerstvú zálohu: python manage.py backup")
        print("2. Spusti (zadá sa heslo databázy):")
        print(
            f'   pg_restore --clean --if-exists --no-owner '
            f'--host {url.host or "localhost"} --port {url.port or 5432} '
            f'--username {url.username} --dbname {url.database} '
            f'"{backup_path}"'
        )
        return

    if not assume_yes:
        confirmation = input(
            f"Naozaj chceš prepísať aktuálnu databázu zálohou "
            f"'{backup_filename}'? Aktuálny stav sa pred tým tiež "
            f"zazálohuje. Appka musí byť zastavená. "
            f"Napíš 'ano' pre potvrdenie: "
        )

        if confirmation.strip().lower() != "ano":
            print("Zrušené - nič sa nezmenilo.")
            return

    try:
        restore_backup(backup_filename, DEFAULT_DATABASE_PATH)
    except FileNotFoundError as error:
        print(str(error))
        print("Zoznam dostupných záloh: python manage.py list-backups")
        sys.exit(1)
    except BackupError as error:
        print(f"Obnova odmietnutá alebo zlyhala: {error}")
        print("Pôvodná databáza ostala nezmenená.")
        sys.exit(1)

    print(f"Databáza obnovená zo zálohy '{backup_filename}'.")
    print("Pred obnovou sa aktuálny stav zazálohoval ('pred-obnovou').")
