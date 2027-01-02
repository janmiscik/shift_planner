"""Routy zamestnancov – employment relationships."""

from datetime import date

from flask import flash, redirect, render_template, request

from app.services.employee_service import get_employee
from app.services.employment_service import (
    add_employment_relationship,
    get_employment_pay_rates,
    get_employment_relationship,
    get_employment_work_schedules,
    update_employment_relationship,
)
from app.web.core import bp
from app.web.forms import EmploymentRelationshipForm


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
