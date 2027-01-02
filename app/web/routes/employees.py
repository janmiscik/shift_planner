"""Zamestnanci, ich účty, funkcia manažéra a priradenie k oddeleniam."""

from datetime import date

from flask import (
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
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
from app.services.branch_service import (
    get_branches,
)
from app.services.calendar_feed_service import (
    create_calendar_feed_token,
    get_employee_by_calendar_feed_token,
    has_calendar_feed_token,
    revoke_calendar_feed_token,
)
from app.services.department_service import (
    get_department,
    get_departments,
)
from app.services.email_service import normalize_email
from app.services.employee_department_service import (
    add_employee_department,
    can_add_employee_department,
    can_update_employee_department,
    delete_employee_department,
    get_employee_department,
    get_employee_department_hours,
    get_employee_departments,
    update_employee_department,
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
    add_employment_relationship,
    get_employee_employment_relationships,
    get_employment_pay_rates,
    get_employment_relationship,
    get_employment_work_schedules,
    update_employment_relationship,
)
from app.services.export_service import (
    build_shifts_ics,
)
from app.services.shift_service import (
    get_shifts_by_employee,
)
from app.web.core import bp
from app.web.forms import (
    CredentialsForm,
    EmployeeDepartmentForm,
    EmployeeForm,
    EmploymentRelationshipForm,
)
from app.web.helpers import (
    _accessible_branches,
    _active_department_choices,
    _branch_form_choices,
    _branch_in_access,
    _resolve_branch_id,
    _scope,
    _selected_branch_id,
)

# ---------------------------------------------------------------------
# Zamestnanci
# ---------------------------------------------------------------------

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


@bp.route(
    "/employees/<int:employee_id>/employment/add",
    methods=["GET", "POST"],
)
def add_employment_relationship_page(employee_id):
    employee = get_employee(employee_id)
    if employee is None:
        return "Zamestnanec neexistuje.", 404

    form = EmploymentRelationshipForm()
    if request.method == "GET":
        form.schedule_valid_from.data = date.today()
        form.working_weekdays.data = ["0", "1", "2", "3", "4"]
    if form.validate_on_submit():
        try:
            add_employment_relationship(
                employee_id, form.relationship_type.data, form.title.data,
                form.weekly_hours.data, form.valid_from.data,
                form.valid_to.data, form.student_status_confirmed.data,
                form.pay_valid_from.data, form.hourly_wage.data,
                form.average_hourly_earnings.data, form.night_work_risk.data,
                form.schedule_valid_from.data, form.working_weekdays.data,
            )
        except (ValueError, TypeError) as error:
            flash(str(error), "error")
        else:
            flash("Pracovný vzťah bol pridaný.", "success")
            return redirect(f"/employees/edit/{employee_id}")

    return render_template(
        "employment_relationship_form.html", employee=employee, form=form,
        pay_rates=[], page_title="Pridať pracovný vzťah",
    )


@bp.route(
    "/employees/<int:employee_id>/employment/<int:relationship_id>/edit",
    methods=["GET", "POST"],
)
def edit_employment_relationship_page(employee_id, relationship_id):
    employee = get_employee(employee_id)
    if employee is None:
        return "Zamestnanec neexistuje.", 404
    relationship = get_employment_relationship(relationship_id)
    if relationship is None or relationship.employee_id != employee_id:
        return "Pracovný vzťah neexistuje.", 404

    form = EmploymentRelationshipForm()
    if request.method == "GET":
        form.relationship_type.data = relationship.relationship_type
        form.title.data = relationship.title
        form.weekly_hours.data = relationship.weekly_hours
        form.valid_from.data = relationship.valid_from or None
        form.valid_to.data = relationship.valid_to or None
        form.student_status_confirmed.data = bool(
            relationship.student_status_confirmed
        )
        work_schedules = get_employment_work_schedules(relationship_id)
        if work_schedules:
            latest_schedule = work_schedules[-1]
            # Úprava fondu sa štandardne začne dnes; nikdy neprepíšeme
            # dátum pôvodného záznamu a tým ani historické reporty.
            form.schedule_valid_from.data = date.today()
            form.working_weekdays.data = [
                str(index) for index, selected in enumerate(
                    latest_schedule.working_weekdays
                ) if selected == "1"
            ]
        else:
            form.schedule_valid_from.data = date.today()
            form.working_weekdays.data = ["0", "1", "2", "3", "4"]
        pay_rates = get_employment_pay_rates(relationship_id)
        if pay_rates:
            latest_rate = pay_rates[0]
            form.pay_valid_from.data = date.fromisoformat(latest_rate.valid_from)
            form.hourly_wage.data = (
                float(latest_rate.hourly_wage)
                if latest_rate.hourly_wage is not None else None
            )
            form.average_hourly_earnings.data = (
                float(latest_rate.average_hourly_earnings)
                if latest_rate.average_hourly_earnings is not None else None
            )
            form.night_work_risk.data = bool(latest_rate.night_work_risk)
    else:
        pay_rates = get_employment_pay_rates(relationship_id)

    if form.validate_on_submit():
        try:
            update_employment_relationship(
                relationship_id, form.relationship_type.data,
                form.title.data, form.weekly_hours.data,
                form.valid_from.data, form.valid_to.data,
                form.student_status_confirmed.data,
                form.pay_valid_from.data, form.hourly_wage.data,
                form.average_hourly_earnings.data, form.night_work_risk.data,
                form.schedule_valid_from.data, form.working_weekdays.data,
            )
        except (ValueError, TypeError) as error:
            flash(str(error), "error")
        else:
            flash("Pracovný vzťah bol upravený.", "success")
            return redirect(f"/employees/edit/{employee_id}")

    return render_template(
        "employment_relationship_form.html", employee=employee,
        relationship=relationship, form=form, pay_rates=pay_rates,
        page_title="Upraviť pracovný vzťah",
    )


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


@bp.route(
    "/employees/<int:employee_id>/departments/add",
    methods=["GET", "POST"],
)
def add_employee_department_page(employee_id):
    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    departments = get_departments([employee.branch_id])

    form = EmployeeDepartmentForm()
    form.department_id.choices = _active_department_choices([employee.branch_id])

    if form.validate_on_submit():
        department = get_department(form.department_id.data)

        if (
            department is None
            or not department.active
            or department.branch_id != employee.branch_id
        ):
            flash(
                "Neaktívne oddelenie nie je možné priradiť zamestnancovi.",
                "error",
            )

            return render_template(
                "add_employee_department.html",
                employee=employee,
                departments=departments,
                form=form,
            )

        if not can_add_employee_department(
            employee_id,
            form.weekly_hours.data,
        ):
            flash(
                "Priradenie prekračuje týždenný pracovný fond zamestnanca.",
                "error",
            )

            return render_template(
                "add_employee_department.html",
                employee=employee,
                departments=departments,
                form=form,
            )

        assignment_id = add_employee_department(
            employee_id=employee_id,
            department_id=form.department_id.data,
            weekly_hours=form.weekly_hours.data,
        )

        if assignment_id is None:
            return render_template(
                "employee_department_duplicate.html",
                employee=employee,
            )

        return redirect(f"/employees/edit/{employee_id}")

    return render_template(
        "add_employee_department.html",
        employee=employee,
        departments=departments,
        form=form,
    )


@bp.route(
    "/employees/<int:employee_id>/departments/edit/<int:assignment_id>",
    methods=["GET", "POST"],
)
def edit_employee_department_page(employee_id, assignment_id):
    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    assignment = get_employee_department(assignment_id)

    if assignment is None:
        return "Priradenie neexistuje.", 404

    if assignment[1] != employee_id:
        return "Priradenie nepatrí tomuto zamestnancovi.", 404

    departments = get_departments([employee.branch_id])

    form = EmployeeDepartmentForm()
    form.department_id.choices = _active_department_choices([employee.branch_id])

    if request.method == "GET":
        form.department_id.data = assignment[2]
        form.weekly_hours.data = assignment[3]

    if form.validate_on_submit():
        department = get_department(form.department_id.data)

        if (
            department is None
            or not department.active
            or department.branch_id != employee.branch_id
        ):
            flash(
                "Neaktívne oddelenie nie je možné priradiť zamestnancovi.",
                "error",
            )

            return render_template(
                "edit_employee_department.html",
                employee=employee,
                assignment=assignment,
                departments=departments,
                form=form,
            )

        if not can_update_employee_department(
            employee_id,
            assignment_id,
            form.weekly_hours.data,
        ):
            flash(
                "Úprava prekračuje týždenný pracovný fond zamestnanca.",
                "error",
            )

            return render_template(
                "edit_employee_department.html",
                employee=employee,
                assignment=assignment,
                departments=departments,
                form=form,
            )

        update_employee_department(
            assignment_id=assignment_id,
            department_id=form.department_id.data,
            weekly_hours=form.weekly_hours.data,
        )

        return redirect(f"/employees/edit/{employee_id}")

    return render_template(
        "edit_employee_department.html",
        employee=employee,
        assignment=assignment,
        departments=departments,
        form=form,
    )


@bp.route(
    "/employees/<int:employee_id>/departments/delete/<int:assignment_id>",
    methods=["POST"],
)
def delete_employee_department_page(employee_id, assignment_id):
    assignment = get_employee_department(assignment_id)

    if assignment is None:
        return "Priradenie neexistuje.", 404

    if assignment[1] != employee_id:
        return "Priradenie nepatrí tomuto zamestnancovi.", 404

    delete_employee_department(assignment_id)

    return redirect(f"/employees/edit/{employee_id}")


@bp.route("/employees/<int:employee_id>/calendar-feed/generate", methods=["POST"])
def generate_employee_calendar_feed(employee_id):
    employee = get_employee(employee_id)

    if employee is None or not _branch_in_access(employee.branch_id):
        return "Zamestnanec neexistuje.", 404

    token = create_calendar_feed_token(employee_id)
    if token is None:
        return "Zamestnanec neexistuje.", 404

    feed_url = url_for(
        "main.employee_calendar_feed_ics", token=token, _external=True
    )
    flash(feed_url, "calendar_feed")
    flash(
        "Toto je nový súkromný odkaz. Skopíruj si ho do kalendára; "
        "pri opätovnom vytvorení sa predchádzajúci odkaz zruší.",
        "success",
    )
    return redirect(f"/employees/edit/{employee_id}")


@bp.route("/employees/<int:employee_id>/calendar-feed/revoke", methods=["POST"])
def revoke_employee_calendar_feed(employee_id):
    employee = get_employee(employee_id)

    if employee is None or not _branch_in_access(employee.branch_id):
        return "Zamestnanec neexistuje.", 404

    revoke_calendar_feed_token(employee_id)
    flash("Súkromný odkaz kalendára bol zrušený.", "success")
    return redirect(f"/employees/edit/{employee_id}")


@bp.route("/calendar-feed/<token>.ics")
def employee_calendar_feed_ics(token):
    employee = get_employee_by_calendar_feed_token(token)
    if employee is None:
        return "Kalendárový odkaz neexistuje alebo bol zrušený.", 404

    # Verejný odber smie zobraziť iba zverejnené smeny daného zamestnanca.
    shifts = get_shifts_by_employee(employee.id, published_only=True)
    calendar_name = f"Moje smeny - {employee.first_name} {employee.last_name}"
    ics = build_shifts_ics(shifts, calendar_name=calendar_name)
    response = send_file(ics, mimetype="text/calendar; charset=utf-8")
    response.headers["Cache-Control"] = "no-store, private, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@bp.route("/employees/<int:employee_id>/export.ics")
def export_employee_shifts_ics(employee_id):
    employee = get_employee(employee_id)

    if employee is None or not _branch_in_access(employee.branch_id):
        return "Zamestnanec neexistuje.", 404

    shifts = get_shifts_by_employee(employee_id)
    calendar_name = f"Moje smeny - {employee.first_name} {employee.last_name}"

    ics = build_shifts_ics(shifts, calendar_name=calendar_name)

    return send_file(
        ics,
        as_attachment=True,
        download_name=f"moje_smeny_{employee.first_name}_{employee.last_name}.ics",
        mimetype="text/calendar",
    )


@bp.route("/employees/toggle/<int:employee_id>", methods=["POST"])
def toggle_employee_page(employee_id):
    employee = get_employee(employee_id)

    if employee is None:
        return "Zamestnanec neexistuje.", 404

    new_status = 0 if employee.active else 1
    set_employee_active(employee_id, new_status)

    return redirect("/employees")
