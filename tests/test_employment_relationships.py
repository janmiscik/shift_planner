"""Dátový model pracovných pomerov a dohôd oddelený od multiskillu."""

import pytest


def _world(tmp_path):
    from app.extensions import db
    from app.web.app import create_app

    app = create_app(database_path=tmp_path / "employment.db")
    app.config.update(TESTING=True)
    with app.app_context():
        db.create_all()
    return app


def test_employee_gets_default_employment_relationship(tmp_path):
    from app.extensions import db
    from app.orm_models import EmploymentRelationship
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import (
        get_default_employment_relationship,
        get_employee_employment_relationships,
    )

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Anna", "Prvá", "Predavačka", 40,
            branch_id=get_default_branch_id(),
        )

        default = get_default_employment_relationship(employee_id)
        rows = get_employee_employment_relationships(employee_id)

        assert default is not None
        assert default.relationship_type == "employment"
        assert default.title == "Predavačka"
        assert default.weekly_hours == 40
        assert default.is_default == 1
        assert len(rows) == 1
        assert db.session.query(EmploymentRelationship).count() == 1


def test_one_employee_can_have_multiple_distinct_relationships(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import (
        add_employment_relationship,
        get_employee_employment_relationships,
    )

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Ján", "Druhý", "Operátor", 20,
            branch_id=get_default_branch_id(),
        )
        second_id = add_employment_relationship(
            employee_id,
            "employment",
            "Skladník",
            weekly_hours=15,
            valid_from="2027-01-01",
        )

        relationships = get_employee_employment_relationships(employee_id)
        assert len(relationships) == 2
        assert relationships[0].is_default == 1
        assert relationships[1].id == second_id
        assert sum(row.weekly_hours for row in relationships) == 35



def test_multiple_employment_contracts_require_different_work_kind(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Jozef", "Pracovný", "Predavač", 20,
            branch_id=get_default_branch_id(),
        )
        with pytest.raises(ValueError, match="práce iného druhu"):
            add_employment_relationship(
                employee_id, "employment", "Predavač", weekly_hours=15
            )


def test_agreement_limits_are_validated_when_relationship_is_created(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Peter", "Brigádnik", "Pomocník", 40,
            branch_id=get_default_branch_id(),
        )

        with pytest.raises(ValueError, match="10 hodín"):
            add_employment_relationship(
                employee_id, "dpc", "Výpomoc", weekly_hours=11
            )

        with pytest.raises(ValueError, match="20 hodín"):
            add_employment_relationship(
                employee_id,
                "student_agreement",
                "Brigáda",
                weekly_hours=21,
                student_status_confirmed=True,
            )

        with pytest.raises(ValueError, match="štatút študenta"):
            add_employment_relationship(
                employee_id,
                "student_agreement",
                "Brigáda",
                weekly_hours=10,
            )

        dpc_id = add_employment_relationship(
            employee_id, "dpc", "Príležitostná výpomoc", weekly_hours=10
        )
        student_id = add_employment_relationship(
            employee_id,
            "student_agreement",
            "Študentská brigáda",
            weekly_hours=20,
            student_status_confirmed=True,
        )
        assert dpc_id and student_id and dpc_id != student_id


def test_new_shifts_default_to_employee_primary_relationship(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import (
        add_employment_relationship,
        get_default_employment_relationship,
    )
    from app.services.shift_service import add_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Mária", "Tretia", "Predavačka", 20,
            branch_id=get_default_branch_id(),
        )
        default = get_default_employment_relationship(employee_id)
        second_id = add_employment_relationship(
            employee_id, "employment", "Skladníčka", weekly_hours=15
        )

        first_shift_id = add_shift(
            employee_id, "2027-01-04", "06:00", "10:00", "Ranná"
        )
        second_shift_id = add_shift(
            employee_id,
            "2027-01-04",
            "10:00",
            "14:00",
            "Medzismena",
            employment_relationship_id=second_id,
        )

        from app.extensions import db
        from app.orm_models import Shift

        first = db.session.get(Shift, first_shift_id)
        second = db.session.get(Shift, second_shift_id)
        assert first.employment_relationship_id == default.id
        assert second.employment_relationship_id == second_id

        from app.services.shift_service import update_shift

        update_shift(
            second_shift_id,
            employee_id,
            "2027-01-04",
            "10:00",
            "14:30",
            "Medzismena",
        )
        db.session.refresh(second)
        assert second.employment_relationship_id == second_id



def test_week_templates_preserve_the_selected_employment_relationship(tmp_path):
    from datetime import date

    from sqlalchemy import select

    from app.extensions import db
    from app.orm_models import Shift
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship
    from app.services.shift_service import add_shift
    from app.services.week_plan_service import (
        entries_from_template,
        run_plan,
        save_template_from_week,
    )

    app = _world(tmp_path)
    with app.app_context():
        branch_id = get_default_branch_id()
        employee_id = add_employee(
            "Eva", "Multizmluva", "Predavačka", 20,
            branch_id=branch_id,
        )
        second_id = add_employment_relationship(
            employee_id, "employment", "Skladníčka", weekly_hours=15
        )
        add_shift(
            employee_id,
            "2027-01-04",
            "06:00",
            "10:00",
            "Ranná",
            employment_relationship_id=second_id,
        )

        template_id, error = save_template_from_week(
            "Druhá zmluva", branch_id, date(2027, 1, 4)
        )
        assert error is None

        entries = entries_from_template(template_id)
        assert len(entries) == 1
        assert entries[0].employment_relationship_id == second_id

        results = run_plan(entries, date(2027, 1, 11), commit=True)
        assert len(results) == 1 and results[0].status == "create"
        copied = db.session.execute(
            select(Shift).where(
                Shift.employee_id == employee_id,
                Shift.shift_date == "2027-01-11",
            )
        ).scalar_one()
        assert copied.employment_relationship_id == second_id


def test_relationship_cannot_be_assigned_to_another_employee(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import (
        add_employment_relationship,
        resolve_employment_relationship_id,
    )

    app = _world(tmp_path)
    with app.app_context():
        branch_id = get_default_branch_id()
        first_employee = add_employee("A", "A", "Operátor", 20, branch_id)
        second_employee = add_employee("B", "B", "Operátor", 20, branch_id)
        relationship_id = add_employment_relationship(
            first_employee, "employment", "Iný druh práce", 10
        )

        with pytest.raises(ValueError, match="nepatrí vybranému"):
            resolve_employment_relationship_id(
                second_employee, relationship_id, on_date="2027-01-05"
            )


def test_migration_backfills_existing_shifts_and_templates(tmp_path):
    import sqlalchemy as sa
    from flask_migrate import upgrade

    from app.extensions import db
    from app.web.app import create_app

    app = create_app(database_path=tmp_path / "employment_migration.db")
    with app.app_context():
        upgrade(revision="c0d1e2f3a465")
        connection = db.session.connection()
        branch_id = connection.execute(
            sa.text("SELECT id FROM branches ORDER BY id LIMIT 1")
        ).scalar_one()
        connection.execute(
            sa.text(
                "INSERT INTO employees (first_name, last_name, position, "
                "employment_type, weekly_hours, active, branch_id) "
                "VALUES ('Meno', 'Priezvisko', 'Operátor', 'custom', 35, 1, :branch)"
            ),
            {"branch": branch_id},
        )
        connection.execute(
            sa.text(
                "INSERT INTO employees (first_name, last_name, position, "
                "employment_type, weekly_hours, active, branch_id) "
                "VALUES ('Druhé', 'Meno', 'Operátor', 'custom', 20, 1, :branch)"
            ),
            {"branch": branch_id},
        )
        connection.execute(
            sa.text(
                "INSERT INTO shifts (employee_id, shift_date, start_time, "
                "end_time, shift_type) "
                "VALUES (1, '2026-12-29', '06:00', '14:00', 'Ranná')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO shift_swaps "
                "(proposer_employee_id, colleague_employee_id, offered_shift_id, "
                "wants_swap, offered_text, status) "
                "VALUES (1, 2, 1, 0, '29.12.2026 06:00–14:00', 'pending_colleague')"
            )
        )
        connection.execute(
            sa.text(
                "INSERT INTO shift_templates (name, branch_id) "
                "VALUES ('Pôvodná šablóna', :branch)"
            ),
            {"branch": branch_id},
        )
        connection.execute(
            sa.text(
                "INSERT INTO shift_template_entries "
                "(template_id, weekday, employee_id, start_time, end_time, shift_type) "
                "VALUES (1, 0, 1, '06:00', '14:00', 'Ranná')"
            )
        )
        db.session.commit()

        upgrade()
        connection = db.session.connection()

        row = connection.execute(
            sa.text(
                "SELECT er.relationship_type, er.title, er.weekly_hours, "
                "er.is_default, s.employment_relationship_id "
                "FROM employment_relationships er "
                "JOIN shifts s ON s.employment_relationship_id = er.id "
                "WHERE s.employee_id = 1"
            )
        ).mappings().one()
        assert row["relationship_type"] == "employment"
        assert row["title"] == "Operátor"
        assert row["weekly_hours"] == 35
        assert row["is_default"] == 1
        assert row["employment_relationship_id"] is not None

        work_schedule = connection.execute(
            sa.text(
                "SELECT valid_from, weekly_hours, working_weekdays "
                "FROM employment_work_schedules "
                "WHERE employment_relationship_id = :relationship_id"
            ),
            {"relationship_id": row["employment_relationship_id"]},
        ).mappings().one()
        assert work_schedule["valid_from"] == "2027-01-01"
        assert work_schedule["weekly_hours"] == 35
        assert work_schedule["working_weekdays"] == "1111100"

        template_relationship_id = connection.execute(
            sa.text(
                "SELECT employment_relationship_id "
                "FROM shift_template_entries WHERE employee_id = 1"
            )
        ).scalar_one()
        assert template_relationship_id == row["employment_relationship_id"]

        # Prestavba schémy shifts nesmie odpojiť historické žiadosti o výmenu.
        offered_shift_id = connection.execute(
            sa.text("SELECT offered_shift_id FROM shift_swaps WHERE id = 1")
        ).scalar_one()
        assert offered_shift_id == 1


def test_weekly_shift_limit_is_checked_per_employment_relationship(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship
    from app.services.shift_service import add_shift, validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Mária", "Dva úväzky", "Predavačka", 20,
            branch_id=get_default_branch_id(),
        )
        second_id = add_employment_relationship(
            employee_id, "employment", "Skladníčka", weekly_hours=15
        )

        # Prvý pracovný vzťah má vyčerpaných 20 hodín.
        add_shift(employee_id, "2027-01-04", "06:00", "14:00", "Ranná")
        add_shift(employee_id, "2027-01-05", "06:00", "14:00", "Ranná")
        add_shift(employee_id, "2027-01-06", "06:00", "10:00", "Ranná")

        # Druhý pracovný vzťah má vlastný fond 15 hodín; prvý vzťah
        # nesmie jeho čerpanie považovať za prekročenie fondu 20 hodín.
        errors = validate_shift(
            employee_id,
            "2027-01-07",
            "06:00",
            "14:00",
            employment_relationship_id=second_id,
        )
        assert errors == []


def test_weekly_shift_limit_rejects_overrun_of_selected_relationship(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship
    from app.services.shift_service import add_shift, validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Peter", "Dva úväzky", "Predavač", 20,
            branch_id=get_default_branch_id(),
        )
        second_id = add_employment_relationship(
            employee_id, "employment", "Skladník", weekly_hours=15
        )

        add_shift(employee_id, "2027-01-11", "06:00", "14:00", "Ranná")
        add_shift(employee_id, "2027-01-12", "06:00", "14:00", "Ranná")
        add_shift(employee_id, "2027-01-13", "06:00", "10:00", "Ranná")
        add_shift(
            employee_id, "2027-01-14", "06:00", "14:00", "Ranná",
            employment_relationship_id=second_id,
        )
        add_shift(
            employee_id, "2027-01-15", "06:00", "13:00", "Ranná",
            employment_relationship_id=second_id,
        )

        errors = validate_shift(
            employee_id,
            "2027-01-16",
            "06:00",
            "08:00",
            employment_relationship_id=second_id,
        )
        assert any("vybraného pracovného vzťahu" in error for error in errors)


def test_weekly_hours_status_is_scoped_to_relationship(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship
    from app.services.shift_service import add_shift, get_employee_weekly_hours_status

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Eva", "Fond", "Predavačka", 20,
            branch_id=get_default_branch_id(),
        )
        second_id = add_employment_relationship(
            employee_id, "employment", "Skladníčka", weekly_hours=15
        )
        add_shift(employee_id, "2027-01-04", "06:00", "14:00", "Ranná")
        add_shift(
            employee_id, "2027-01-05", "06:00", "14:00", "Ranná",
            employment_relationship_id=second_id,
        )

        primary_status = get_employee_weekly_hours_status(
            employee_id, "2027-01-05"
        )
        second_status = get_employee_weekly_hours_status(
            employee_id, "2027-01-05", second_id
        )

        assert primary_status["used"] == 7.5
        assert primary_status["limit"] == 16.0
        assert second_status["used"] == 7.5
        assert second_status["limit"] == 12.0


def test_employee_multiskill_fund_is_independent_after_second_relationship(tmp_path):
    from sqlalchemy import select

    from app.extensions import db
    from app.orm_models import Employee, EmploymentRelationship
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee, update_employee
    from app.services.employment_service import add_employment_relationship

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Jana", "Multiskill", "Predavačka", 20,
            branch_id=get_default_branch_id(),
        )
        second_id = add_employment_relationship(
            employee_id, "employment", "Skladníčka", weekly_hours=15
        )
        default = db.session.execute(
            select(EmploymentRelationship).where(
                EmploymentRelationship.employee_id == employee_id,
                EmploymentRelationship.is_default == 1,
            )
        ).scalars().one()

        update_employee(
            employee_id, "Jana", "Multiskill", "Vedúca", 35
        )

        db.session.refresh(default)
        employee = db.session.get(Employee, employee_id)
        second = db.session.get(EmploymentRelationship, second_id)
        assert employee.weekly_hours == 35
        assert default.weekly_hours == 20
        assert default.title == "Predavačka"
        assert second.weekly_hours == 15

        from app.services.employee_department_service import (
            can_add_employee_department,
        )

        assert can_add_employee_department(employee_id, 30) is True
        assert can_add_employee_department(employee_id, 36) is False


def test_single_relationship_keeps_legacy_employee_weekly_hours_limit(tmp_path):
    from app.extensions import db
    from app.orm_models import Employee
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import add_shift, validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Cyril", "Kompatibilita", "Operátor", 40,
            branch_id=get_default_branch_id(),
        )
        # Staršie administračné/importné operácie môžu zmeniť fond osoby
        # priamo; pri jedinom vzťahu sa táto hodnota musí rešpektovať.
        db.session.get(Employee, employee_id).weekly_hours = 16
        db.session.commit()

        add_shift(employee_id, "2027-02-01", "06:00", "14:00", "Ranná")
        add_shift(employee_id, "2027-02-02", "06:00", "14:00", "Ranná")

        errors = validate_shift(
            employee_id, "2027-02-03", "06:00", "08:00",
        )
        assert any("týždenný pracovný fond" in error for error in errors)


def test_five_eight_hour_net_shifts_fit_forty_hour_week(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import (
        add_shift,
        get_employee_weekly_hours_status,
        validate_shift,
    )

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Anna", "Prestávka", "Operátorka", 40,
            branch_id=get_default_branch_id(),
        )
        for day in range(4, 9):
            add_shift(
                employee_id, f"2027-01-{day:02d}", "07:00", "15:30", "Ranná"
            )

        status = get_employee_weekly_hours_status(employee_id, "2027-01-08")
        assert status["used"] == 40.0
        assert status["limit"] == 40.0

        errors = validate_shift(
            employee_id, "2027-01-09", "07:00", "15:30"
        )
        assert any("týždenný pracovný fond" in error for error in errors)


def test_shift_longer_than_configured_maximum_is_rejected(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Peter", "Dlhá smena", "Operátor", 60,
            branch_id=get_default_branch_id(),
        )
        errors = validate_shift(
            employee_id, "2027-01-04", "00:00", "23:00"
        )
        assert any("technický limit 12 h" in error for error in errors)


def test_minor_cannot_be_scheduled_for_night_work(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Marek", "Mladistvý", "Pomocník", 30,
            branch_id=get_default_branch_id(),
            birth_date="2010-01-01",
        )
        errors = validate_shift(
            employee_id, "2027-01-04", "22:00", "23:00"
        )
        assert any("mladistvému" in error.lower() for error in errors)


def test_daily_rest_uses_real_elapsed_time_across_autumn_dst(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import add_shift, validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Jana", "Zmena času", "Operátorka", 40,
            branch_id=get_default_branch_id(),
        )
        # Koniec 02:30 počas prvého výskytu pri jesennom návrate času.
        add_shift(
            employee_id, "2027-10-30", "18:00", "02:30", "Nočná"
        )
        # Od 02:30 CEST do 14:00 CET uplynie 12,5 reálnej hodiny.
        errors = validate_shift(
            employee_id, "2027-10-31", "14:00", "18:00"
        )
        assert not any("odpočinku" in error.lower() for error in errors)


def test_minor_cannot_exceed_eight_work_hours_in_any_24_hours(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.shift_service import add_shift, validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Marek", "Denný limit", "Pomocník", 37.5,
            branch_id=get_default_branch_id(),
            birth_date="2010-01-01",
        )
        add_shift(
            employee_id, "2027-01-04", "07:00", "16:00", "Denná"
        )
        # Prestávka zníži prvú smenu na 8,5 h; nová hodina spadá do
        # rovnakého kĺzavého 24-hodinového okna.
        errors = validate_shift(
            employee_id, "2027-01-05", "06:30", "07:30"
        )
        assert any("8 hodín práce" in error for error in errors)


def test_minor_weekly_limit_is_checked_across_employment_relationships(tmp_path):
    from app.services.branch_service import get_default_branch_id
    from app.services.employee_service import add_employee
    from app.services.employment_service import add_employment_relationship
    from app.services.shift_service import add_shift, validate_shift

    app = _world(tmp_path)
    with app.app_context():
        employee_id = add_employee(
            "Marek", "Týždenný limit", "Pomocník", 40,
            branch_id=get_default_branch_id(),
            birth_date="2011-01-01",
        )
        second_relationship_id = add_employment_relationship(
            employee_id, "employment", "Druhý druh práce", 15,
            "2027-01-04", None,
        )
        for day in (4, 5):
            add_shift(
                employee_id, f"2027-01-{day:02d}", "07:00", "15:30", "Denná"
            )
        add_shift(
            employee_id, "2027-01-06", "07:00", "15:30", "Denná",
            employment_relationship_id=second_relationship_id,
        )
        errors = validate_shift(
            employee_id, "2027-01-07", "07:00", "15:30"
        )
        assert any("30 h" in error for error in errors)
