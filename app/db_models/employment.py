"""SQLAlchemy modely – employment."""

from app.extensions import db


class EmploymentRelationship(db.Model):
    """Samostatný pracovnoprávny vzťah jednej osoby u zamestnávateľa.

    Nie je to priradenie k oddeleniu: zamestnanec si zachováva svoje
    multiskill väzby v ``EmployeeDepartment`` nezávisle od zmlúv/dohôd.
    """

    __tablename__ = "employment_relationships"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # employment, dpc, seasonal_dpc, student_agreement, work_agreement
    relationship_type = db.Column(db.String, nullable=False)
    # Označenie / druh práce; pri viacerých pracovných pomeroch pomáha
    # rozlíšiť samostatne dohodnuté práce podľa § 50 Zákonníka práce.
    title = db.Column(db.String, nullable=False)
    weekly_hours = db.Column(db.Float, nullable=True)
    valid_from = db.Column(db.String, nullable=True)
    valid_to = db.Column(db.String, nullable=True)
    is_default = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    student_status_confirmed = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    created_at = db.Column(db.String, nullable=True)

    employee = db.relationship(
        "Employee", back_populates="employment_relationships"
    )
    shifts = db.relationship("Shift", back_populates="employment_relationship")
    work_schedules = db.relationship(
        "EmploymentWorkSchedule",
        back_populates="employment_relationship",
        cascade="all, delete-orphan",
        order_by="EmploymentWorkSchedule.valid_from",
    )
    pay_rates = db.relationship(
        "EmploymentPayRate",
        back_populates="employment_relationship",
        cascade="all, delete-orphan",
        order_by="EmploymentPayRate.valid_from",
    )

    def __repr__(self):
        return (
            f"<EmploymentRelationship {self.id} employee={self.employee_id} "
            f"{self.relationship_type} {self.title!r}>"
        )


class EmploymentWorkSchedule(db.Model):
    """Historické nastavenie týždenného fondu a pravidelných pracovných dní."""

    __tablename__ = "employment_work_schedules"
    __table_args__ = (
        db.UniqueConstraint(
            "employment_relationship_id", "valid_from",
            name="uq_employment_work_schedule_valid_from",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    employment_relationship_id = db.Column(
        db.Integer,
        db.ForeignKey("employment_relationships.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    valid_from = db.Column(db.String, nullable=False)
    weekly_hours = db.Column(db.Float, nullable=False)
    # Pondelok až nedeľa; napr. 1111100 = pondelok až piatok.
    working_weekdays = db.Column(db.String(7), nullable=False, default="1111100")

    employment_relationship = db.relationship(
        "EmploymentRelationship", back_populates="work_schedules"
    )


class EmploymentPayRate(db.Model):
    """Historické mzdové údaje platné od konkrétneho dátumu.

    Každý záznam nahrádza predchádzajúce hodnoty od ``valid_from``;
    staršie záznamy zostávajú zachované pre historické reporty.
    """

    __tablename__ = "employment_pay_rates"
    __table_args__ = (
        db.UniqueConstraint(
            "employment_relationship_id", "valid_from",
            name="uq_employment_pay_rate_valid_from",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    employment_relationship_id = db.Column(
        db.Integer,
        db.ForeignKey("employment_relationships.id", ondelete="CASCADE"),
        nullable=False,
    )
    valid_from = db.Column(db.String, nullable=False)
    hourly_wage = db.Column(db.Numeric(10, 4), nullable=True)
    average_hourly_earnings = db.Column(db.Numeric(10, 4), nullable=True)
    night_work_risk = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    created_at = db.Column(db.String, nullable=True)

    employment_relationship = db.relationship(
        "EmploymentRelationship", back_populates="pay_rates"
    )
