"""Údržba dát: ``audit-prune``, ``cleanup-duplicates``, ``find-overlaps``, ``backfill-departments``."""

import sys


def run_audit_prune(days_text):
    """Zmaže záznamy zmien (audit log) staršie ako zadaný počet dní."""

    from app.extensions import db  # noqa: F401
    from app.services.audit_service import prune_older_than
    from app.web.app import create_app

    try:
        days = int(days_text)
    except (TypeError, ValueError):
        print("Použitie: python manage.py audit-prune <počet dní> (min. 30)")
        sys.exit(1)

    if days < 30:
        print("Z bezpečnostných dôvodov sa dajú zmazať len záznamy staršie "
              "ako 30 dní.")
        sys.exit(1)

    app = create_app()

    with app.app_context():
        removed = prune_older_than(days)

    print(f"Zmazaných záznamov starších ako {days} dní: {removed}")


def cleanup_duplicates():
    """Zmaže presne identické duplicitné smeny (``cleanup-duplicates``)."""

    from app.web.app import create_app
    from app.services.shift_service import remove_duplicate_shifts

    app = create_app()

    with app.app_context():
        removed = remove_duplicate_shifts()

    if removed:
        print(f"Odstránených duplicitných smien: {len(removed)}")
        print(f"ID zmazaných smien: {removed}")
    else:
        print("Žiadne duplicitné smeny sa nenašli.")


def find_overlaps():
    """Vypíše prekrývajúce sa smeny, nič nemaže (``find-overlaps``)."""

    from app.web.app import create_app
    from app.services.shift_service import find_overlapping_shifts

    app = create_app()

    with app.app_context():
        conflicts = find_overlapping_shifts()

    if not conflicts:
        print("Žiadne prekrývajúce sa smeny sa nenašli.")
    else:
        print(f"Nájdených konfliktných dvojíc: {len(conflicts)}\n")

        for row, other in conflicts:
            name = f"{row[1]} {row[2]}"
            print(f"Zamestnanec: {name}")
            print(
                f"  smena #{row[0]}: {row[4]} {row[5]}-{row[6]}"
            )
            print(
                f"  smena #{other[0]}: {other[4]} {other[5]}-{other[6]}"
            )
            print(
                "  -> obe naraz nemôžu byť správne, jednu z nich "
                "zmaž na stránke /shifts v appke.\n"
            )


def backfill_departments():
    """Doplní oddelenie do starších smien (``backfill-departments``)."""

    from app.web.app import create_app
    from app.services.shift_service import backfill_shift_departments

    app = create_app()

    with app.app_context():
        updated, skipped = backfill_shift_departments()

    print(f"Doplnené oddelenie do {updated} starších smien.")

    if skipped:
        print(
            f"Preskočených {skipped} smien - zamestnanec má "
            "priradené 0 alebo viac ako 1 oddelenie, takže sa "
            "nedalo jednoznačne uhádnuť ktoré. Doplň to ručne "
            "cez úpravu smeny v appke."
        )
