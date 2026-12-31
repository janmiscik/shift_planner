"""Služby pre prácu so zamestnancami.

Riadky zamestnanca (``get_employee`` / ``get_employees``) sú SQLAlchemy
``Row`` s pomenovanými poľami: ``id``, ``first_name``, ``last_name``,
``position``, ``weekly_hours``, ``active``, ``branch_id``,
``branch_name``, ``birth_date``. Používaj názvy (``employee.active``), nie indexy.
"""

from sqlalchemy import select

from app.extensions import db
from app.orm_models import Branch, Employee, EmploymentRelationship


def add_employee(
    first_name,
    last_name,
    position,
    weekly_hours,
    branch_id=None,
    birth_date=None,
):
    """Pridá zamestnanca do databázy (do danej pobočky, inak do
    predvolenej)."""

    from app.services.branch_service import get_default_branch_id

    if branch_id is None:
        branch_id = get_default_branch_id()

    employee = Employee(
        first_name=first_name,
        last_name=last_name,
        position=position,
        employment_type="custom",
        weekly_hours=weekly_hours,
        birth_date=(
            birth_date.isoformat()
            if hasattr(birth_date, "isoformat")
            else birth_date
        ) or None,
        branch_id=branch_id,
    )

    db.session.add(employee)
    db.session.flush()
    db.session.add(
        EmploymentRelationship(
            employee_id=employee.id,
            relationship_type="employment",
            title=position,
            weekly_hours=weekly_hours,
            is_default=1,
            student_status_confirmed=0,
        )
    )
    db.session.commit()

    return employee.id


def _employee_columns():
    return (
        Employee.id,
        Employee.first_name,
        Employee.last_name,
        Employee.position,
        Employee.weekly_hours,
        Employee.active,
        Employee.branch_id,
        Branch.name.label("branch_name"),
        Employee.birth_date,
    )


def get_employees(branch_ids=None):
    """Načíta zamestnancov. ``branch_ids=None`` = všetky pobočky,
    zoznam obmedzí výber na dané pobočky."""

    query = (
        select(*_employee_columns())
        .join(Branch, Employee.branch_id == Branch.id)
        .order_by(Employee.last_name, Employee.first_name)
    )

    if branch_ids is not None:
        query = query.where(Employee.branch_id.in_(list(branch_ids)))

    return db.session.execute(query).all()


def get_employee(employee_id):
    """Načíta jedného zamestnanca."""

    query = (
        select(*_employee_columns())
        .join(Branch, Employee.branch_id == Branch.id)
        .where(Employee.id == employee_id)
    )

    return db.session.execute(query).first()


def update_employee(
    employee_id,
    first_name,
    last_name,
    position,
    weekly_hours,
    birth_date=None,
):
    """Upraví údaje zamestnanca (pobočka sa nemení)."""

    employee = db.session.get(Employee, employee_id)

    if employee is None:
        return

    employee.first_name = first_name
    employee.last_name = last_name
    employee.position = position
    employee.weekly_hours = weekly_hours
    employee.birth_date = (
        birth_date.isoformat() if hasattr(birth_date, "isoformat") else birth_date
    ) or None

    # Pri jednom pracovnom vzťahu zachováme pôvodné správanie formulára
    # zamestnanca. Keď má osoba viac vzťahov, Employee.weekly_hours je
    # samostatný celkový fond pre multiskill rozdelenie medzi oddelenia;
    # jednotlivé zmluvné fondy sa upravujú výhradne v správe vzťahov.
    relationships = db.session.execute(
        select(EmploymentRelationship).where(
            EmploymentRelationship.employee_id == employee_id
        )
    ).scalars().all()
    if len(relationships) <= 1:
        default_relationship = next(
            (relationship for relationship in relationships
             if relationship.is_default == 1),
            None,
        )
        if default_relationship is not None:
            default_relationship.title = position
            default_relationship.weekly_hours = weekly_hours

    db.session.commit()


def set_employee_active(employee_id, active):
    """Aktivuje alebo deaktivuje zamestnanca."""

    employee = db.session.get(Employee, employee_id)

    if employee is None:
        return

    employee.active = active

    db.session.commit()
