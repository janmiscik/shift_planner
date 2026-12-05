"""Príkazy k databáze: ``migrate``, ``status``, ``import-sqlite``."""

import sys


def database_uri():
    """URI databázy, na ktorú appka mieri (explicitne cez DATABASE_URL
    v prostredí/.env, inak predvolený SQLite súbor)."""

    import app.extensions  # noqa: F401  (načíta .env)
    from app.data.database import resolve_database_uri

    return resolve_database_uri()


def run_status():
    from pathlib import Path

    import sqlalchemy as sa

    from app.data.database import (
        DEFAULT_DATABASE_PATH,
        is_sqlite_uri,
        redact_database_uri,
    )
    from app.extensions import db
    from app.web.app import create_app

    uri = database_uri()

    if is_sqlite_uri(uri):
        db_path = Path(DEFAULT_DATABASE_PATH)

        print(f"Databázový súbor: {db_path}")
        print(f"Existuje: {'áno' if db_path.exists() else 'NIE'}")

        if not db_path.exists():
            print("Spusti najprv: python manage.py migrate")
            return

        print(f"Veľkosť: {db_path.stat().st_size / 1024:.1f} KB")
    else:
        print(f"Databáza: {redact_database_uri(uri)}")

    print()

    app = create_app()

    with app.app_context():
        inspector = sa.inspect(db.engine)
        tables = set(inspector.get_table_names())

        if "alembic_version" in tables:
            version = db.session.execute(
                sa.text("SELECT version_num FROM alembic_version")
            ).scalar()
            print(f"Alembic verzia: {version}")
        else:
            print("Alembic verzia: ŽIADNA (schéma nie je spravovaná)")

        print()
        print("Počty záznamov:")

        for table in (
            "branches",
            "employees",
            "departments",
            "employee_departments",
            "shifts",
            "absences",
            "users",
        ):
            if table in tables:
                count = db.session.execute(
                    sa.text(f"SELECT COUNT(*) FROM {table}")
                ).scalar()
                print(f"  {table}: {count}")
            else:
                print(f"  {table}: (tabuľka neexistuje)")


def run_import_sqlite(sqlite_path=None):
    """Jednorazový presun dát zo SQLite súboru do PostgreSQL."""

    from pathlib import Path

    from app.data.database import (
        DEFAULT_DATABASE_PATH,
        is_sqlite_uri,
        redact_database_uri,
    )
    from app.extensions import db
    from app.services.transfer_service import (
        TransferError,
        copy_sqlite_to_database,
    )
    from app.web.app import create_app

    uri = database_uri()

    if is_sqlite_uri(uri):
        print(
            "CHYBA: DATABASE_URL musí mieť PostgreSQL (nastav ho v "
            ".env), cieľ nesmie byť SQLite."
        )
        sys.exit(1)

    source = Path(sqlite_path) if sqlite_path else Path(DEFAULT_DATABASE_PATH)

    if not source.exists():
        print(f"CHYBA: SQLite súbor '{source}' neexistuje.")
        sys.exit(1)

    print(f"Zdroj : {source}")
    print(f"Cieľ  : {redact_database_uri(uri)}")

    app = create_app()

    with app.app_context():
        try:
            copied = copy_sqlite_to_database(source, db.engine)
        except TransferError as error:
            print(f"CHYBA: {error}")
            sys.exit(1)

    print()
    print("Skopírované riadky:")

    for table, count in copied.items():
        print(f"  {table}: {count}")

    print()
    print("Hotovo. Pôvodný SQLite súbor ostal nezmenený (ponechaj si ho ako zálohu).")


def get_base_revision(app):
    """Vráti ID prvej (základnej) Alembic migrácie."""

    from alembic.script import ScriptDirectory

    migrate_extension = app.extensions["migrate"]
    config = migrate_extension.migrate.get_config()
    script = ScriptDirectory.from_config(config)
    bases = script.get_bases()

    return bases[0]


def run_migrate_postgres(uri):
    """Migrácia PostgreSQL: pred zmenou existujúcej databázy sa urobí
    záloha cez pg_dump (bez nej sa migrácia nespustí, ak to výslovne
    nepovolíš parametrom --no-backup)."""

    import sqlalchemy as sa
    from flask_migrate import stamp, upgrade

    from app.data.database import redact_database_uri
    from app.extensions import db
    from app.services.backup_service import (
        BackupError,
        create_postgres_backup,
    )
    from app.web.app import create_app

    print(f"Databáza: {redact_database_uri(uri)}")

    app = create_app()

    with app.app_context():
        existing_tables = set(sa.inspect(db.engine).get_table_names())

        if existing_tables and "--no-backup" not in sys.argv:
            try:
                backup_path = create_postgres_backup(
                    uri, label="pred-migraciou"
                )
            except BackupError as error:
                print(f"Záloha pred migráciou zlyhala: {error}")
                print("Migrácia sa NESPUSTILA (bezpečnosť dát).")
                print(
                    "Nainštaluj klientske nástroje PostgreSQL (pg_dump), "
                    "alebo na vlastné riziko spusti: "
                    "python manage.py migrate --no-backup"
                )
                sys.exit(1)

            print(f"Automatická záloha pred migráciou: {backup_path}")

        if "alembic_version" in existing_tables:
            upgrade()
            print("Databáza aktualizovaná (Alembic upgrade).")

        elif "employees" in existing_tables:
            stamp(revision=get_base_revision(app))
            upgrade()
            print(
                "Existujúca databáza označená na pôvodnú schému a "
                "doplnená o novšie migrácie (Alembic stamp + upgrade)."
            )

        else:
            upgrade()
            print("Databáza vytvorená od začiatku (Alembic upgrade).")


def run_migrate():
    import sqlalchemy as sa
    from pathlib import Path

    from flask_migrate import stamp, upgrade

    from app.data.database import DEFAULT_DATABASE_PATH, is_sqlite_uri

    uri = database_uri()

    if not is_sqlite_uri(uri):
        run_migrate_postgres(uri)
        return

    from app.extensions import db
    from app.services.backup_service import BackupError, create_backup
    from app.web.app import create_app

    db_path = Path(DEFAULT_DATABASE_PATH)

    # Dôležité: zisťujeme toto PRED čímkoľvek iným, čo by mohlo súbor
    # vytvoriť (napr. samotné pripojenie cez SQLAlchemy nižšie súbor
    # automaticky založí, keby ešte neexistoval).
    file_existed_before = db_path.exists()

    print(f"Databázový súbor: {db_path}")

    try:
        backup_path = create_backup(DEFAULT_DATABASE_PATH, label="pred-migraciou")
    except BackupError as error:
        print(f"Záloha pred migráciou zlyhala: {error}")
        print("Migrácia sa NESPUSTILA (bezpečnosť dát).")
        sys.exit(1)

    if backup_path is not None:
        print(f"Automatická záloha pred migráciou: {backup_path}")

    app = create_app()

    with app.app_context():
        inspector = sa.inspect(db.engine)
        existing_tables = set(inspector.get_table_names())

        if "alembic_version" in existing_tables:
            # Databáza je už spravovaná Alembicom - normálna
            # aktualizácia na najnovšiu migráciu.
            upgrade()
            print("Databáza aktualizovaná (Alembic upgrade).")

        elif "employees" in existing_tables:
            # Existujúca databáza zo staršej verzie appky (ručný
            # migračný runner pred prechodom na Alembic). Jej schéma
            # zodpovedá PRVEJ Alembic migrácii (tá bola vygenerovaná
            # presne podľa toho, čo ručný runner vytváral) - preto ju
            # označíme na TÚTO konkrétnu revíziu (nie na najnovšiu!)
            # a hneď potom normálne upgradneme, aby sa aplikovali aj
            # prípadné novšie migrácie (napr. pridanie absencií).
            # Stamp na najnovšiu revíziu by bol chybný - databáza by
            # sa tvárila ako aktuálna, no chýbali by jej stĺpce/
            # tabuľky z novších migrácií.
            base_revision = get_base_revision(app)
            stamp(revision=base_revision)
            upgrade()
            print(
                "Existujúca databáza označená na pôvodnú schému a "
                "doplnená o novšie migrácie (Alembic stamp + upgrade) "
                "- žiadne pôvodné dáta sa nezmenili."
            )

        else:
            # Žiadne tabuľky - buď úplne nová inštalácia (súbor predtým
            # vôbec neexistoval - bežné, netreba sa pýtať), alebo
            # podozrivo PRÁZDNY súbor, ktorý už existoval. Druhý
            # prípad môže znamenať, že appka mieri na nesprávny/
            # poškodený súbor, zatiaľ čo tvoje reálne dáta sú inde -
            # preto to vyžaduje explicitné potvrdenie.
            if file_existed_before:
                print()
                print("=" * 70)
                print("UPOZORNENIE: Súbor databázy už existoval, ale je")
                print("úplne PRÁZDNY (žiadne tabuľky). Toto nie je bežný")
                print("stav pre existujúcu inštaláciu appky.")
                print()
                print("Ak si očakával, že tu budú tvoje dáta (zamestnanci,")
                print("zmeny...), ZASTAV a over si:")
                print("  - či appka mieri na správny súbor (cesta vyššie),")
                print("  - či nemáš zálohu inde na disku (napr. priečinok")
                print("    Downloads, alebo app/data/backups/) - over cez")
                print("    'python manage.py list-backups'.")
                print("=" * 70)

                confirmation = input(
                    "Naozaj chceš pokračovať a vytvoriť v tomto súbore "
                    "úplne novú, prázdnu databázu? Napíš 'ano' pre "
                    "potvrdenie: "
                )

                if confirmation.strip().lower() != "ano":
                    print("Zrušené - nič sa nevytvorilo/nezmenilo.")
                    return

            upgrade()
            print("Databáza vytvorená od začiatku (Alembic upgrade).")
