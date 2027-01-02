"""SQLAlchemy modely – scheduling."""

from app.extensions import db


class Shift(db.Model):
    __tablename__ = "shifts"
    __table_args__ = (db.Index("ix_shifts_shift_date", "shift_date"),)

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    shift_date = db.Column(db.String, nullable=False)
    start_time = db.Column(db.String, nullable=False)
    end_time = db.Column(db.String, nullable=False)
    # Nepočíta sa do odpracovaného času; začiatok umožňuje presné
    # rozdelenie nočných/sobotných/nedeľných/sviatočných hodín.
    break_minutes = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    break_start_time = db.Column(db.String, nullable=True)
    shift_type = db.Column(db.String, nullable=False)
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    # TEXT (nie DateTime) zámerne - staršie riadky (spred zavedenia
    # sledovania) majú namiesto dátumu text
    # "neznámy (pred zavedením sledovania)".
    created_at = db.Column(db.String, nullable=True)
    # 0 = koncept (vidí ho len manažér/admin), 1 = zverejnená (vidí ju
    # aj zamestnanec). Nové smeny sú koncept, kým ich manažér
    # nezverejní (pozri ``publish_service``).
    published = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )

    employment_relationship_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "employment_relationships.id",
            ondelete="SET NULL",
            name="fk_shifts_employment_relationship_id",
        ),
        nullable=True,
        index=True,
    )

    employee = db.relationship("Employee", back_populates="shifts")
    department = db.relationship("Department")
    employment_relationship = db.relationship(
        "EmploymentRelationship", back_populates="shifts"
    )

    def __repr__(self):
        return (
            f"<Shift {self.id} employee={self.employee_id} "
            f"{self.shift_date} {self.start_time}-{self.end_time}>"
        )


class ShiftTemplate(db.Model):
    """Šablóna týždňa smien - pomenovaný zoznam smien (deň v týždni,
    zamestnanec, čas, typ, oddelenie) patriaci do jednej pobočky.
    Dá sa použiť na ľubovoľný týždeň (``week_plan_service``)."""

    __tablename__ = "shift_templates"
    __table_args__ = (
        db.UniqueConstraint(
            "branch_id", "name", name="uq_shift_template_branch_name"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String, nullable=False)
    branch_id = db.Column(
        db.Integer,
        db.ForeignKey("branches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at = db.Column(db.String, nullable=True)

    branch = db.relationship("Branch")
    entries = db.relationship(
        "ShiftTemplateEntry",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="ShiftTemplateEntry.weekday, ShiftTemplateEntry.start_time",
    )

    def __repr__(self):
        return f"<ShiftTemplate {self.id} {self.name}>"


class ShiftTemplateEntry(db.Model):
    """Jedna smena v šablóne. ``weekday``: 0 = pondelok ... 6 = nedeľa."""

    __tablename__ = "shift_template_entries"

    id = db.Column(db.Integer, primary_key=True)
    template_id = db.Column(
        db.Integer,
        db.ForeignKey("shift_templates.id", ondelete="CASCADE"),
        nullable=False,
    )
    weekday = db.Column(db.Integer, nullable=False)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    start_time = db.Column(db.String, nullable=False)
    end_time = db.Column(db.String, nullable=False)
    # Nepočíta sa do odpracovaného času; začiatok umožňuje presné
    # rozdelenie nočných/sobotných/nedeľných/sviatočných hodín.
    break_minutes = db.Column(db.Integer, nullable=True)
    break_start_time = db.Column(db.String, nullable=True)
    shift_type = db.Column(db.String, nullable=False)
    department_id = db.Column(
        db.Integer,
        db.ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    employment_relationship_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "employment_relationships.id",
            ondelete="SET NULL",
            name="fk_shift_template_entries_employment_relationship_id",
        ),
        nullable=True,
        index=True,
    )

    template = db.relationship("ShiftTemplate", back_populates="entries")
    employee = db.relationship("Employee")
    department = db.relationship("Department")
    employment_relationship = db.relationship("EmploymentRelationship")
