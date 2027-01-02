"""Smeny: zoznam, exporty, pridanie, úprava a zmazanie."""

from datetime import date, time, timedelta
from urllib.parse import urlencode

from flask import (
    flash,
    redirect,
    render_template,
    request,
    send_file,
)
from flask_login import (
    current_user,
)

from app.services.access_service import (
    accessible_branch_ids,
    shift_branch_id,
)
from app.services.availability_service import (
    conflicts_for_shifts,
    shift_conflicts,
    warning_text,
)
from app.services.concurrency import lock_employee_for_write
from app.services.employee_service import (
    get_employee,
    get_employees,
)
from app.services.employment_service import (
    RELATIONSHIP_TYPE_LABELS,
    get_default_employment_relationship,
    get_employee_employment_relationships,
)
from app.services.export_service import (
    build_shifts_ics,
    build_shifts_pdf,
    build_shifts_workbook,
)
from app.services.publish_service import (
    get_draft_shift_ids,
)
from app.services.shift_service import (
    add_shift,
    delete_shift,
    get_shift,
    get_shifts,
    get_shifts_page,
    update_shift,
    validate_shift,
)
from app.services.shift_service.timing import (
    default_break_minutes,
    default_break_start_time,
)
from app.services.weekly_rest import weekly_rest_warning
from app.web.core import bp
from app.web.forms import (
    ShiftForm,
)
from app.web.helpers import (
    _accessible_branches,
    _active_department_choices,
    _active_employee_choices,
    _branch_in_access,
    _employee_in_access,
    _scope,
    _selected_branch_id,
)

# ---------------------------------------------------------------------
# Smeny
# ---------------------------------------------------------------------

def _warn_about_availability(employee_id, shift_date, start_time, end_time):
    """Nezablokuje uloženie - len upozorní manažéra, že zamestnanec v tom
    čase uviedol, že nemôže pracovať."""

    conflicts = shift_conflicts(employee_id, shift_date, start_time, end_time)

    if conflicts:
        flash(warning_text(conflicts), "warning")


def _warn_about_weekly_rest(employee_id, shift_date):
    """Priebežne upozorní na týždeň bez základného víkendového odpočinku."""
    warning = weekly_rest_warning(employee_id, shift_date)
    if warning:
        flash(warning, "warning")


def _month_period(raw_month):
    """Vráti bezpečný prvý a posledný deň mesiaca; predvolene aktuálny."""
    today = date.today()
    try:
        year_text, month_text = (raw_month or "").split("-", 1)
        year, month = int(year_text), int(month_text)
        if not 2000 <= year <= 2100 or not 1 <= month <= 12:
            raise ValueError
        first = date(year, month, 1)
    except (TypeError, ValueError):
        first = today.replace(day=1)

    if first.month == 12:
        next_month = date(first.year + 1, 1, 1)
    else:
        next_month = date(first.year, first.month + 1, 1)
    return first, next_month


def _month_label(value):
    return value.strftime("%Y-%m")


@bp.route("/shifts")
def shifts_page():
    scope = _scope()
    selected_branch_id = _selected_branch_id()
    month_start, month_end = _month_period(request.args.get("month"))
    month = _month_label(month_start)
    page = max(1, request.args.get("page", 1, type=int) or 1)
    page_size = 20

    shifts, total_shifts = get_shifts_page(
        month_start.isoformat(), month_end.isoformat(),
        page=page, per_page=page_size, branch_ids=scope,
    )
    page_count = max(1, (total_shifts + page_size - 1) // page_size)
    page = min(page, page_count)
    if page > 1 and not shifts:
        shifts, total_shifts = get_shifts_page(
            month_start.isoformat(), month_end.isoformat(),
            page=page, per_page=page_size, branch_ids=scope,
        )

    previous_month = (
        date(month_start.year - 1, 12, 1)
        if month_start.month == 1
        else date(month_start.year, month_start.month - 1, 1)
    )
    next_month = (
        date(month_start.year + 1, 1, 1)
        if month_start.month == 12
        else date(month_start.year, month_start.month + 1, 1)
    )
    query_values = {"month": month}
    if selected_branch_id is not None:
        query_values["branch_id"] = selected_branch_id
    pagination_query = urlencode(query_values)

    first_item = (page - 1) * page_size + 1 if total_shifts else 0
    last_item = min(page * page_size, total_shifts)

    return render_template(
        "shifts.html",
        shifts=shifts,
        draft_ids=get_draft_shift_ids(
            start_date=month_start.isoformat(),
            end_date=(month_end - timedelta(days=1)).isoformat(),
            branch_ids=scope,
        ),
        availability_conflicts=conflicts_for_shifts(
            shifts, from_date=date.today().isoformat()
        ),
        branches=_accessible_branches(),
        selected_branch_id=selected_branch_id,
        branch_filter_hidden={"month": month},
        month=month,
        previous_month=_month_label(previous_month),
        next_month=_month_label(next_month),
        page=page,
        page_count=page_count,
        total_shifts=total_shifts,
        first_item=first_item,
        last_item=last_item,
        pagination_query=pagination_query,
    )


@bp.route("/shifts/export.xlsx")
def export_shifts_xlsx():
    shifts = get_shifts(_scope())
    workbook = build_shifts_workbook(shifts, title="Všetky smeny")

    return send_file(
        workbook,
        as_attachment=True,
        download_name="smeny.xlsx",
        mimetype=(
            "application/vnd.openxmlformats-officedocument"
            ".spreadsheetml.sheet"
        ),
    )


@bp.route("/shifts/export.pdf")
def export_shifts_pdf():
    shifts = get_shifts(_scope())
    pdf = build_shifts_pdf(shifts, title="Harmonogram smien - všetky")

    return send_file(
        pdf,
        as_attachment=True,
        download_name="smeny.pdf",
        mimetype="application/pdf",
    )


@bp.route("/shifts/export.ics")
def export_shifts_ics():
    shifts = get_shifts(_scope())
    ics = build_shifts_ics(shifts, calendar_name="Shift Planner - všetky smeny")

    return send_file(
        ics,
        as_attachment=True,
        download_name="smeny.ics",
        mimetype="text/calendar",
    )


def _employment_relationship_options(employees):
    """Bezpečne pripraví vzťahy iba pre zamestnancov v dostupnom rozsahu."""

    options = {}
    for employee in employees:
        relationships = get_employee_employment_relationships(employee.id)
        options[str(employee.id)] = [
            {
                "id": relationship.id,
                "type": RELATIONSHIP_TYPE_LABELS.get(
                    relationship.relationship_type, relationship.relationship_type
                ),
                "title": relationship.title,
                "weekly_hours": relationship.weekly_hours,
                "valid_from": relationship.valid_from,
                "valid_to": relationship.valid_to,
                "is_default": bool(relationship.is_default),
            }
            for relationship in relationships
        ]
    return options


def _set_relationship_choices(form, employee_id, shift_date):
    choices = [("", "-- Predvolený pracovný vzťah --")]
    if employee_id:
        try:
            relationships = get_employee_employment_relationships(
                int(employee_id), on_date=shift_date or None
            )
        except (TypeError, ValueError):
            relationships = []
        choices.extend(
            (
                str(relationship.id),
                f"{relationship.title} — "
                f"{relationship.weekly_hours:g} h/týž."
                if relationship.weekly_hours is not None
                else relationship.title,
            )
            for relationship in relationships
        )
    form.employment_relationship_id.choices = choices


@bp.route("/shifts/add", methods=["GET", "POST"])
def add_shift_page():
    access = accessible_branch_ids(current_user)

    employees = get_employees(access)

    form = ShiftForm()
    form.employee_id.choices = _active_employee_choices(access)
    selected_employee_id = (
        request.form.get("employee_id") if request.method == "POST" else None
    )
    selected_shift_date = (
        request.form.get("shift_date")
        if request.method == "POST" else request.args.get("date", "")
    )
    _set_relationship_choices(form, selected_employee_id, selected_shift_date)
    relationship_options = _employment_relationship_options(employees)
    form.department_id.choices = [("", "-- Bez oddelenia --")] + [
        (str(dep_id), name)
        for dep_id, name in _active_department_choices(access)
    ]

    if request.method == "GET":
        selected_date = request.args.get("date", "")

        if selected_date:
            try:
                form.shift_date.data = date.fromisoformat(selected_date)
            except ValueError:
                pass

        return render_template(
            "add_shift.html",
            employees=employees,
            selected_date=selected_date,
            form=form,
            employment_relationship_options=relationship_options,
        )

    if not form.validate_on_submit():
        return render_template(
            "add_shift.html",
            employees=employees,
            selected_date=request.form.get("shift_date", ""),
            form=form,
            employment_relationship_options=relationship_options,
        )

    employee_id = form.employee_id.data
    shift_date = form.shift_date.data.isoformat()
    start_time = form.start_time.data.strftime("%H:%M")
    end_time = form.end_time.data.strftime("%H:%M")
    shift_type = form.shift_type.data
    department_id = form.department_id.data or None
    employee = get_employee(employee_id)
    break_minutes = form.break_minutes.data
    break_start_time = (
        form.break_start_time.data.strftime("%H:%M")
        if form.break_start_time.data else None
    )
    if not break_minutes:
        break_start_time = None

    if employee is None or not employee.active:
        flash("Neaktívnemu zamestnancovi nie je možné pridať smenu.", "error")

        return render_template(
            "add_shift.html",
            employees=employees,
            selected_date=shift_date,
            form=form,
            employment_relationship_options=relationship_options,
        )

    try:
        if break_minutes is None:
            break_minutes = default_break_minutes(
                shift_date, start_time, end_time, employee.birth_date
            )
        if break_minutes and not break_start_time:
            break_start_time = default_break_start_time(
                shift_date, start_time, end_time, break_minutes
            )
    except ValueError as error:
        flash(str(error), "error")
        return render_template(
            "add_shift.html", employees=employees, selected_date=shift_date,
            form=form, employment_relationship_options=relationship_options,
        )

    # Súbežná zmena (dvaja manažéri naraz): pravidlá sa overujú a smena
    # sa zapisuje v jednom uzamknutom bloku na zamestnanca, inak by mohli
    # dve súbežné požiadavky obe prejsť kontrolou a obe zapísať
    # kolidujúce smeny - pozri app/services/concurrency.py.
    selected_relationship_id = (
        int(form.employment_relationship_id.data)
        if form.employment_relationship_id.data else None
    )

    with lock_employee_for_write(employee_id):
        errors = validate_shift(
            employee_id,
            shift_date,
            start_time,
            end_time,
            department_id=department_id,
            employment_relationship_id=selected_relationship_id,
            break_minutes=break_minutes,
            break_start_time=break_start_time,
        )

        if errors:
            for error in errors:
                flash(error, "error")

            return render_template(
                "add_shift.html",
                employees=employees,
                selected_date=shift_date,
                form=form,
                employment_relationship_options=relationship_options,
            )

        add_shift(
            employee_id,
            shift_date,
            start_time,
            end_time,
            shift_type,
            department_id=department_id,
            employment_relationship_id=selected_relationship_id,
            break_minutes=break_minutes,
            break_start_time=break_start_time,
        )

    _warn_about_availability(employee_id, shift_date, start_time, end_time)
    _warn_about_weekly_rest(employee_id, shift_date)

    return redirect("/shifts")


@bp.route("/shifts/edit/<int:shift_id>", methods=["GET", "POST"])
def edit_shift_page(shift_id):
    shift = get_shift(shift_id)

    if shift is None or not _employee_in_access(shift.employee_id):
        return "Smena neexistuje.", 404

    access = accessible_branch_ids(current_user)

    employees = get_employees(access)

    form = ShiftForm()
    form.employee_id.choices = _active_employee_choices(access)
    selected_employee_id = (
        request.form.get("employee_id")
        if request.method == "POST" else shift.employee_id
    )
    selected_shift_date = (
        request.form.get("shift_date")
        if request.method == "POST" else shift.shift_date
    )
    _set_relationship_choices(form, selected_employee_id, selected_shift_date)
    relationship_options = _employment_relationship_options(employees)
    form.department_id.choices = [("", "-- Bez oddelenia --")] + [
        (str(dep_id), name)
        for dep_id, name in _active_department_choices(access)
    ]

    if request.method == "GET":
        form.break_minutes.data = shift.break_minutes or 0
        form.break_start_time.data = (
            time.fromisoformat(shift.break_start_time)
            if shift.break_start_time else None
        )
        return render_template(
            "edit_shift.html",
            shift=shift,
            employees=employees,
            form=form,
            employment_relationship_options=relationship_options,
        )

    if not form.validate_on_submit():
        return render_template(
            "edit_shift.html",
            shift=shift,
            employees=employees,
            form=form,
            employment_relationship_options=relationship_options,
        )

    employee_id = form.employee_id.data
    shift_date = form.shift_date.data.isoformat()
    start_time = form.start_time.data.strftime("%H:%M")
    end_time = form.end_time.data.strftime("%H:%M")
    shift_type = form.shift_type.data
    department_id = form.department_id.data or None
    employee = get_employee(employee_id)
    break_minutes = form.break_minutes.data
    break_start_time = (
        form.break_start_time.data.strftime("%H:%M")
        if form.break_start_time.data else None
    )
    try:
        if break_minutes is None:
            break_minutes = default_break_minutes(
                shift_date, start_time, end_time,
                employee.birth_date if employee is not None else None,
            )
        if break_minutes and not break_start_time:
            break_start_time = default_break_start_time(
                shift_date, start_time, end_time, break_minutes
            )
    except ValueError as error:
        flash(str(error), "error")
        return render_template(
            "edit_shift.html", shift=shift, employees=employees, form=form,
            employment_relationship_options=relationship_options,
        )

    # Prázdna voľba znamená predvolený vzťah, aj keď sa mení už
    # existujúca smena (inak by služba zachovala pôvodný vzťah).
    selected_relationship_id = (
        int(form.employment_relationship_id.data)
        if form.employment_relationship_id.data else None
    )
    if selected_relationship_id is None:
        default_relationship = get_default_employment_relationship(employee_id)
        selected_relationship_id = (
            default_relationship.id if default_relationship is not None else None
        )

    # Pozri poznámku o súbežnosti v add_shift_page vyššie.
    with lock_employee_for_write(employee_id):
        errors = validate_shift(
            employee_id,
            shift_date,
            start_time,
            end_time,
            department_id=department_id,
            exclude_shift_id=shift_id,
            employment_relationship_id=selected_relationship_id,
            break_minutes=break_minutes,
            break_start_time=break_start_time,
        )

        if errors:
            for error in errors:
                flash(error, "error")

            return render_template(
                "edit_shift.html",
                shift=shift,
                employees=employees,
                form=form,
                employment_relationship_options=relationship_options,
            )

        update_shift(
            shift_id,
            employee_id,
            shift_date,
            start_time,
            end_time,
            shift_type,
            department_id=department_id,
            employment_relationship_id=selected_relationship_id,
            break_minutes=break_minutes,
            break_start_time=break_start_time,
        )

    _warn_about_availability(employee_id, shift_date, start_time, end_time)
    _warn_about_weekly_rest(employee_id, shift_date)

    return redirect("/shifts")


@bp.route("/shifts/delete/<int:shift_id>", methods=["POST"])
def delete_shift_page(shift_id):
    if not _branch_in_access(shift_branch_id(shift_id)):
        return "Smena neexistuje.", 404

    delete_shift(shift_id)

    return redirect("/shifts")
