"""Účty: ``create-admin`` a ``create-manager``."""


def run_create_user(username, role):
    """Vytvorí účet admina alebo manažéra (manažérovi sa pridelia
    pobočky, ktoré bude spravovať)."""

    import getpass

    from app.services.auth_service import create_admin, create_manager
    from app.services.branch_service import get_branches
    from app.web.app import create_app

    label = "administrátora" if role == "admin" else "manažéra"

    if not username:
        username = input(f"Používateľské meno pre {label}: ").strip()

    if not username:
        print("Používateľské meno nemôže byť prázdne.")
        return

    app = create_app()

    branch_ids = []

    if role == "manager":
        with app.app_context():
            branches = get_branches()

        if not branches:
            print(
                "Zatiaľ neexistuje žiadna pobočka. Spusti najprv "
                "'python manage.py migrate' (vytvorí predvolenú pobočku) "
                "alebo vytvor pobočku ako admin v appke."
            )
            return

        print("Dostupné pobočky:")

        for branch_id, name, active in branches:
            print(f"  {branch_id}: {name}{'' if active else ' (neaktívna)'}")

        raw = input(
            "ID pobočiek, ktoré bude manažér spravovať "
            "(oddelené čiarkou, napr. 1,2): "
        )

        try:
            branch_ids = [
                int(part) for part in raw.split(",") if part.strip()
            ]
        except ValueError:
            print("Neplatný zoznam - zadaj len čísla oddelené čiarkou.")
            return

        valid_ids = {branch[0] for branch in branches}

        if not branch_ids or not set(branch_ids) <= valid_ids:
            print("Zadaj aspoň jedno platné ID pobočky zo zoznamu vyššie.")
            return

    password = getpass.getpass("Heslo: ")

    if len(password) < 6:
        print("Heslo musí mať aspoň 6 znakov.")
        return

    password_confirm = getpass.getpass("Heslo znova: ")

    if password != password_confirm:
        print("Heslá sa nezhodujú.")
        return

    with app.app_context():
        if role == "admin":
            user_id = create_admin(username, password)
        else:
            user_id = create_manager(username, password, branch_ids)

    if user_id is None:
        print(f"Používateľské meno '{username}' už existuje.")
    else:
        print(f"Účet '{username}' ({role}) vytvorený.")
