"""Routy zamestnancov – employee calendar."""

from flask import flash, redirect, send_file, url_for

from app.services.calendar_feed_service import (
    create_calendar_feed_token,
    get_employee_by_calendar_feed_token,
    revoke_calendar_feed_token,
)
from app.services.employee_service import get_employee
from app.services.export_service import build_shifts_ics
from app.services.shift_service import get_shifts_by_employee
from app.web.core import bp
from app.web.helpers import _branch_in_access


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
