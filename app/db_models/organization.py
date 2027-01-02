from sqlalchemy import Index
from sqlalchemy.ext.associationproxy import association_proxy

from app.extensions import db

user_branches = db.Table(
    "user_branches",
    db.Column(
        "user_id",
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column(
        "branch_id",
        db.Integer,
        db.ForeignKey("branches.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Branch(db.Model):
    """Pobočka - najvyššia úroveň členenia (pobočka -> oddelenia ->
    zamestnanci -> smeny)."""

    __tablename__ = "branches"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String, nullable=False, unique=True)
    active = db.Column(db.Integer, nullable=False, default=1)

    departments = db.relationship("Department", back_populates="branch")
    employees = db.relationship("Employee", back_populates="branch")

    def __repr__(self):
        return f"<Branch {self.id} {self.name}>"


class Employee(db.Model):
    __tablename__ = "employees"
    __table_args__ = (
        Index(
            "uq_employees_calendar_feed_token_hash",
            "calendar_feed_token_hash",
            unique=True,
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    first_name = db.Column(db.String, nullable=False)
    last_name = db.Column(db.String, nullable=False)
    position = db.Column(db.String, nullable=False)
    employment_type = db.Column(db.String, nullable=False)
    # Celkový fond pre multiskill rozdelenie medzi oddelenia. Pri jednom
    # pracovnom vzťahu sa historicky zhoduje s fondom predvoleného vzťahu;
    # pri viacerých vzťahoch je samostatný a upravuje sa nezávisle.
    weekly_hours = db.Column(db.Float, nullable=True)
    # Dátum narodenia sa používa výhradne na správne určenie pravidiel
    # pre mladistvých podľa Zákonníka práce. Staršie záznamy môžu byť NULL.
    birth_date = db.Column(db.String, nullable=True)
    active = db.Column(db.Integer, nullable=False, default=1)
    # Ukladá sa iba SHA-256 odtlačok tajného tokenu kalendárového odberu.
    calendar_feed_token_hash = db.Column(
        db.String(64), nullable=True
    )
    branch_id = db.Column(
        db.Integer,
        db.ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )

    branch = db.relationship("Branch", back_populates="employees")

    employment_relationships = db.relationship(
        "EmploymentRelationship",
        back_populates="employee",
        cascade="all, delete-orphan",
        order_by="EmploymentRelationship.id",
    )

    shifts = db.relationship(
        "Shift",
        back_populates="employee",
        cascade="all, delete-orphan",
        order_by="Shift.shift_date, Shift.start_time",
    )

    absences = db.relationship(
        "Absence",
        back_populates="employee",
        cascade="all, delete-orphan",
        order_by="Absence.start_date",
    )

    department_links = db.relationship(
        "EmployeeDepartment",
        back_populates="employee",
        cascade="all, delete-orphan",
    )

    # employee.departments -> zoznam Department objektov (bez nutnosti
    # ručne prechádzať department_links).
    departments = association_proxy("department_links", "department")

    user = db.relationship(
        "User",
        back_populates="employee",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"<Employee {self.id} {self.first_name} {self.last_name}>"


class Department(db.Model):
    __tablename__ = "departments"
    __table_args__ = (
        # Názov oddelenia musí byť jedinečný len v rámci pobočky
        # (každá pobočka môže mať napr. vlastnú "Pokladňu").
        db.UniqueConstraint(
            "branch_id", "name", name="uq_department_branch_name"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String, nullable=False)
    active = db.Column(db.Integer, nullable=False, default=1)
    min_staff = db.Column(db.Integer, nullable=True)
    branch_id = db.Column(
        db.Integer,
        db.ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )

    branch = db.relationship("Branch", back_populates="departments")

    employee_links = db.relationship(
        "EmployeeDepartment",
        back_populates="department",
    )

    def __repr__(self):
        return f"<Department {self.id} {self.name}>"


class EmployeeDepartment(db.Model):
    """Priradenie zamestnanca k oddeleniu vrátane počtu hodín za
    týždeň, ktoré mu z jeho celkového fondu patria v danom oddelení.
    """

    __tablename__ = "employee_departments"
    __table_args__ = (
        db.UniqueConstraint(
            "employee_id", "department_id", name="uq_employee_department"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    weekly_hours = db.Column(db.Float, nullable=False)

    employee = db.relationship("Employee", back_populates="department_links")
    department = db.relationship(
        "Department", back_populates="employee_links"
    )

    def __repr__(self):
        return (
            f"<EmployeeDepartment employee={self.employee_id} "
            f"department={self.department_id} {self.weekly_hours}h>"
        )
