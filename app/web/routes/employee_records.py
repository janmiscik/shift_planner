"""Routy zamestnancov – employee records."""

from datetime import date

from flask import flash, redirect, render_template, request
from wtforms.validators import DataRequired, Length

from app.services.auth_service import (
    create_employee_user,
    get_user_by_employee_id,
    username_exists,
)
from app.services.branch_service import get_branches
from app.services.calendar_feed_service import has_calendar_feed_token
from app.services.email_service import normalize_email
from app.services.employee_department_service import (
    get_employee_department_hours,
    get_employee_departments,
)
from app.services.employee_service import (
    add_employee,
    get_employee,
    get_employees,
    set_employee_active,
    update_employee,
)
from app.services.employment_service import (
    RELATIONSHIP_TYPE_LABELS,
    get_employee_employment_relationships,
)
from app.web.core import bp
from app.web.forms import CredentialsForm, EmployeeForm
from app.web.helpers import (
    _accessible_branches,
    _branch_form_choices,
    _resolve_branch_id,
    _scope,
    _selected_branch_id,
)


@bp.route("/employees")
def employees_page():
    employees = get_employees(_scope())

    return render_template(
        "employees.html",
        employees=employees,
        branches=_accessible_branches(),
        selected_branch_id=_selected_branch_id(),
    )


@bp.route("/employees/add", methods=["GET", "POST"])
def add_employee_page():
    form = EmployeeForm()
    branches, form.branch_id.choices = _branch_form_choices()
    credentials_form = CredentialsForm(meta={"csrf": False})
    credentials_form.password.validators = [
        DataRequired(message="Zadaj heslo."),
        Length(min=6, message="Heslo musí mať aspoň 6 znakov."),
    ]

    if form.validate_on_submit():
        credentials_valid = credentials_form.validate()
        email, email_error = normalize_email(credentials_form.email.data)

        if credentials_valid and username_exists(credentials_form.username.data):
            flash("Toto používateľské meno už niekto používa.", "error")
        elif credentials_valid and email_error:
            flash(email_error, "error")
        elif credentials_valid:
            branch_id = _resolve_branch_id(form.branch_id.data)

            if branch_id is None:
                flash("Nie je dostupná žiadna aktívna pobočka.", "error")

                return render_template(
                    "add_employee.html",
                    form=form,
                    credentials_form=credentials_form,
                    branches=branches,
                )

            employee_id = add_employee(
                form.first_name.data,
                form.last_name.data,
                form.position.data,
                form.weekly_hours.data,
                branch_id=branch_id,
                birth_date=form.birth_date.data,
            )

            create_employee_user(
                employee_id,
                credentials_form.username.data,
                credentials_form.password.data,
                email=email,
            )

            return redirect("/employees")

    return render_template(
        "add_employee.html",
        form=form,
        credentials_form=credentials_form,
        branches=branches,
    )


@bp.route("/employees/edit/<int:employee_id>", methods=["GET", "POST"])
def edit_employee_page(employee_id):
    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    form = EmployeeForm()

    if request.method == "GET":
        form.first_name.data = employee.first_name
        form.last_name.data = employee.last_name
        form.position.data = employee.position
        form.weekly_hours.data = employee.weekly_hours
        form.birth_date.data = (
            date.fromisoformat(employee.birth_date) if employee.birth_date else None
        )

    assignments = get_employee_departments(employee_id)
    total_weekly_hours = get_employee_department_hours(employee_id)
    employment_relationships = get_employee_employment_relationships(employee_id)
    employee_user = get_user_by_employee_id(employee_id)
    credentials_form = CredentialsForm()

    if form.validate_on_submit():
        if form.weekly_hours.data < total_weekly_hours:
            flash(
                "Nový pracovný fond nemôže byť nižší ako počet hodín "
                "pridelených oddeleniam.",
                "error",
            )

            return render_template(
                "edit_employee.html",
                employee=employee,
                calendar_feed_enabled=has_calendar_feed_token(employee_id),
                assignments=assignments,
                employment_relationships=employment_relationships,
                relationship_type_labels=RELATIONSHIP_TYPE_LABELS,
                total_weekly_hours=total_weekly_hours,
                employee_user=employee_user,
                credentials_form=credentials_form,
                form=form,
                branches=get_branches(),
            )

        update_employee(
            employee_id,
            form.first_name.data,
            form.last_name.data,
            form.position.data,
            form.weekly_hours.data,
            birth_date=form.birth_date.data,
        )

        return redirect("/employees")

    return render_template(
        "edit_employee.html",
        employee=employee,
        calendar_feed_enabled=has_calendar_feed_token(employee_id),
        assignments=assignments,
        employment_relationships=employment_relationships,
        relationship_type_labels=RELATIONSHIP_TYPE_LABELS,
        total_weekly_hours=total_weekly_hours,
        employee_user=employee_user,
        credentials_form=credentials_form,
        form=form,
        branches=get_branches(),
    )


@bp.route("/employees/toggle/<int:employee_id>", methods=["POST"])
def toggle_employee_page(employee_id):
    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    new_status = 0 if employee.active else 1
    set_employee_active(employee_id, new_status)

    return redirect("/employees")
