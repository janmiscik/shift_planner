"""Routy zamestnancov – employee accounts."""

from flask import flash, redirect, render_template, request
from wtforms.validators import DataRequired, Length

from app.services.auth_service import (
    create_employee_user,
    delete_user,
    get_user_by_employee_id,
    set_manager_function,
    set_password,
    set_user_email,
    set_username,
    username_exists,
)
from app.services.branch_service import get_branches
from app.services.email_service import normalize_email
from app.services.employee_department_service import (
    get_employee_department_hours,
    get_employee_departments,
)
from app.services.employee_service import get_employee
from app.services.employment_service import (
    RELATIONSHIP_TYPE_LABELS,
    get_employee_employment_relationships,
)
from app.web.core import bp
from app.web.forms import CredentialsForm, EmployeeForm


@bp.route(
    "/employees/<int:employee_id>/manager",
    methods=["POST"],
)
def update_employee_manager_page(employee_id):
    """Pridelí/odoberie zamestnancovi funkciu manažéra (jeden účet) a
    určí pobočky, v ktorých smie plánovať smeny. Len admin."""

    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    if get_user_by_employee_id(employee_id) is None:
        flash(
            "Najprv vytvor zamestnancovi prihlasovací účet.", "error"
        )

        return redirect(f"/employees/edit/{employee_id}")

    enabled = request.form.get("manager_enabled") == "1"

    valid_branch_ids = {branch[0] for branch in get_branches()}
    branch_ids = []

    for raw in request.form.getlist("branch_ids"):
        if raw.isdigit() and int(raw) in valid_branch_ids:
            branch_ids.append(int(raw))

    if enabled and not branch_ids:
        flash(
            "Manažér musí mať priradenú aspoň jednu pobočku.", "error"
        )

        return redirect(f"/employees/edit/{employee_id}")

    set_manager_function(employee_id, enabled, branch_ids)

    flash(
        "Zamestnanec je teraz manažér." if enabled
        else "Funkcia manažéra bola zamestnancovi odobratá.",
        "success",
    )

    return redirect(f"/employees/edit/{employee_id}")


@bp.route(
    "/employees/<int:employee_id>/credentials/create",
    methods=["POST"],
)
def create_employee_credentials_page(employee_id):
    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    form = CredentialsForm()
    form.password.validators = [
        DataRequired(message="Zadaj heslo."),
        Length(min=6, message="Heslo musí mať aspoň 6 znakov."),
    ]

    if form.validate_on_submit():
        email, email_error = normalize_email(form.email.data)

        if username_exists(form.username.data):
            flash("Toto používateľské meno už niekto používa.", "error")
        elif email_error:
            flash(email_error, "error")
        else:
            create_employee_user(
                employee_id,
                form.username.data,
                form.password.data,
                email=email,
            )

            return redirect(f"/employees/edit/{employee_id}")

    assignments = get_employee_departments(employee_id)
    total_weekly_hours = get_employee_department_hours(employee_id)
    employment_relationships = get_employee_employment_relationships(employee_id)
    employee_form = EmployeeForm()
    employee_form.first_name.data = employee.first_name
    employee_form.last_name.data = employee.last_name
    employee_form.position.data = employee.position
    employee_form.weekly_hours.data = employee.weekly_hours

    return render_template(
        "edit_employee.html",
        employee=employee,
        assignments=assignments,
        employment_relationships=employment_relationships,
        relationship_type_labels=RELATIONSHIP_TYPE_LABELS,
        total_weekly_hours=total_weekly_hours,
        employee_user=None,
        credentials_form=form,
        form=employee_form,
    )


@bp.route(
    "/employees/<int:employee_id>/credentials/update",
    methods=["POST"],
)
def update_employee_credentials_page(employee_id):
    employee_user = get_user_by_employee_id(employee_id)

    if employee_user is None:
        return "Zamestnanec nemá prihlasovací účet.", 404

    form = CredentialsForm()

    if form.validate_on_submit():
        email, email_error = normalize_email(form.email.data)

        if email_error:
            flash(email_error, "error")
            return redirect(f"/employees/edit/{employee_id}")

        if "email" in request.form:
            set_user_email(employee_user.id, email)

        if not username_exists(
            form.username.data, exclude_user_id=employee_user.id
        ):
            set_username(employee_user.id, form.username.data)
        else:
            flash("Toto používateľské meno už niekto používa.", "error")
            return redirect(f"/employees/edit/{employee_id}")

        if form.password.data:
            set_password(employee_user.id, form.password.data)

        flash("Prihlasovacie údaje boli aktualizované.", "success")

    return redirect(f"/employees/edit/{employee_id}")


@bp.route(
    "/employees/<int:employee_id>/credentials/delete",
    methods=["POST"],
)
def delete_employee_credentials_page(employee_id):
    employee_user = get_user_by_employee_id(employee_id)

    if employee_user is not None:
        delete_user(employee_user.id)

    return redirect(f"/employees/edit/{employee_id}")
