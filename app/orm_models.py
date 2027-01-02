"""SQLAlchemy modely.

Schéma je zámerne 1:1 kompatibilná s pôvodnými ručnými SQL
migráciami (rovnaké tabuľky, stĺpce aj typy), aby prechod na ORM
nevyžadoval žiadnu deštruktívnu zmenu existujúcich databáz.

Vzťah zamestnanec <-> oddelenie je M:N s "cez seba" tabuľkou
(``EmployeeDepartment``), pretože každé priradenie so sebou nesie aj
``weekly_hours`` (koľko hodín z fondu zamestnanca patrí danému
oddeleniu) - nie je to teda čisté M:N, ale asociačný objekt.
Vďaka ``association_proxy`` sa dá napriek tomu pristupovať jednoducho:
``employee.departments`` vráti rovno zoznam ``Department`` objektov.

Pobočky: každé oddelenie a každý zamestnanec patrí práve do JEDNEJ
pobočky (``Branch``). Smena patrí do pobočky svojho zamestnanca.
Manažér má cez tabuľku ``user_branches`` pridelené pobočky, ktoré
môže spravovať; admin vidí všetky pobočky.
"""

from flask_login import UserMixin
from sqlalchemy import Index
from sqlalchemy.ext.associationproxy import association_proxy

from app.extensions import db

ROLE_ADMIN = "admin"
ROLE_MANAGER = "manager"
ROLE_EMPLOYEE = "employee"

# Manažér <-> pobočky, ktoré môže spravovať (M:N).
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


class Absence(db.Model):
    """Neprítomnosť zamestnanca (dovolenka, PN, OČR, náhradné voľno).

    ``start_date``/``end_date`` sú vrátane (celodenná neprítomnosť po
    jednotlivých dňoch - shodné s tým, ako appka pracuje s dátumami
    smien).
    """

    __tablename__ = "absences"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    absence_type = db.Column(db.String, nullable=False)
    start_date = db.Column(db.String, nullable=False)
    end_date = db.Column(db.String, nullable=False)
    note = db.Column(db.String, nullable=True)
    created_at = db.Column(db.String, nullable=True)

    employee = db.relationship("Employee", back_populates="absences")

    def __repr__(self):
        return (
            f"<Absence {self.id} employee={self.employee_id} "
            f"{self.absence_type} {self.start_date}-{self.end_date}>"
        )


class LeaveRequest(db.Model):
    """Žiadosť zamestnanca o voľno (dovolenka, náhradné voľno).

    Stav: ``pending`` (čaká na schválenie), ``approved`` (schválená -
    vznikla z nej neprítomnosť ``absence_id``), ``rejected``
    (zamietnutá), ``cancelled`` (zrušená zamestnancom).
    ``start_date``/``end_date`` sú vrátane (ISO reťazce ako pri
    neprítomnostiach).
    """

    __tablename__ = "leave_requests"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    absence_type = db.Column(db.String, nullable=False)
    start_date = db.Column(db.String, nullable=False)
    end_date = db.Column(db.String, nullable=False)
    note = db.Column(db.String, nullable=True)
    status = db.Column(
        db.String, nullable=False, default="pending", server_default="pending"
    )
    created_at = db.Column(db.String, nullable=True)
    decided_at = db.Column(db.String, nullable=True)
    decided_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_note = db.Column(db.String, nullable=True)
    absence_id = db.Column(
        db.Integer,
        db.ForeignKey("absences.id", ondelete="SET NULL"),
        nullable=True,
    )

    employee = db.relationship("Employee")


class AuditLog(db.Model):
    """Záznam o zmene (kto, kedy, čo) - viď ``audit_service``.

    ``username`` sa ukladá aj samostatne, aby záznam ostal čitateľný aj
    po zmazaní účtu. ``branch_id`` určuje, komu je záznam viditeľný
    (manažér vidí záznamy svojich pobočiek, admin všetky).
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        db.Index("ix_audit_log_created_at", "created_at"),
        db.Index("ix_audit_log_branch_id", "branch_id"),
        db.Index("ix_audit_log_entity_type", "entity_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.String, nullable=False)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    username = db.Column(db.String, nullable=True)
    action = db.Column(db.String, nullable=False)
    entity_type = db.Column(db.String, nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    branch_id = db.Column(
        db.Integer,
        db.ForeignKey("branches.id", ondelete="SET NULL"),
        nullable=True,
    )
    summary = db.Column(db.Text, nullable=False)


class ShiftSwap(db.Model):
    """Žiadosť o výmenu (alebo odovzdanie) smeny medzi dvoma kolegami.

    Priebeh: ``pending_colleague`` (čaká na kolegu) -> ``pending_manager``
    (kolega súhlasil, čaká na manažéra) -> ``approved`` (smeny sa
    vymenili). Inak ``declined`` (kolega odmietol), ``rejected``
    (manažér zamietol) alebo ``cancelled`` (zrušená).

    ``offered_shift_id`` je smena navrhovateľa; ``counter_shift_id`` je
    smena kolegu, ktorú dá na oplátku (len ak ``wants_swap``). Text smien
    sa uchováva aj samostatne, aby história ostala čitateľná aj po
    zmazaní smeny.
    """

    __tablename__ = "shift_swaps"

    id = db.Column(db.Integer, primary_key=True)
    proposer_employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    colleague_employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    offered_shift_id = db.Column(
        db.Integer,
        db.ForeignKey("shifts.id", ondelete="SET NULL"),
        nullable=True,
    )
    counter_shift_id = db.Column(
        db.Integer,
        db.ForeignKey("shifts.id", ondelete="SET NULL"),
        nullable=True,
    )
    wants_swap = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    offered_text = db.Column(db.String, nullable=False)
    counter_text = db.Column(db.String, nullable=True)
    note = db.Column(db.String, nullable=True)
    status = db.Column(
        db.String,
        nullable=False,
        default="pending_colleague",
        server_default="pending_colleague",
    )
    created_at = db.Column(db.String, nullable=True)
    colleague_responded_at = db.Column(db.String, nullable=True)
    decided_at = db.Column(db.String, nullable=True)
    decided_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_note = db.Column(db.String, nullable=True)


class EmailOutbox(db.Model):
    """Fronta e-mailov na odoslanie. Udalosť (zverejnený rozpis,
    schválená žiadosť...) e-mail len uloží; posiela ho samostatné
    vlákno/príkaz (``email_service``), takže pomalý alebo nedostupný SMTP
    server nespomalí ani nerozbije prácu v appke.

    Stav: ``pending`` (čaká), ``sending`` (práve sa posiela), ``sent``,
    ``failed`` (po ``MAX_ATTEMPTS`` neúspešných pokusoch).
    """

    __tablename__ = "email_outbox"
    __table_args__ = (db.Index("ix_email_outbox_status", "status"),)

    id = db.Column(db.Integer, primary_key=True)
    recipient = db.Column(db.String, nullable=False)
    subject = db.Column(db.String, nullable=False)
    body = db.Column(db.Text, nullable=False)
    status = db.Column(
        db.String, nullable=False, default="pending", server_default="pending"
    )
    attempts = db.Column(
        db.Integer, nullable=False, default=0, server_default="0"
    )
    last_error = db.Column(db.String, nullable=True)
    created_at = db.Column(db.String, nullable=False)
    updated_at = db.Column(db.String, nullable=True)
    next_attempt_at = db.Column(db.String, nullable=True)
    sent_at = db.Column(db.String, nullable=True)


class AvailabilityRule(db.Model):
    """Kedy zamestnanec NEMÔŽE pracovať (jeho vlastné oznámenie - nie je
    to absencia a neschvaľuje sa; manažér dostane upozornenie pri
    plánovaní smeny, ale smenu môže zapísať).

    Dva druhy:
      - opakované: ``weekday`` (0 = pondelok ... 6 = nedeľa), voliteľne
        s platnosťou ``date_from``/``date_to``,
      - jednorazové: ``weekday`` je ``None``, ``date_from``..``date_to``
        (vrátane).
    ``time_from``/``time_to`` (HH:MM) určujú časť dňa; obe ``None`` =
    celý deň.
    """

    __tablename__ = "availability_rules"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
    )
    weekday = db.Column(db.Integer, nullable=True)
    date_from = db.Column(db.String, nullable=True)
    date_to = db.Column(db.String, nullable=True)
    time_from = db.Column(db.String, nullable=True)
    time_to = db.Column(db.String, nullable=True)
    note = db.Column(db.String, nullable=True)
    created_at = db.Column(db.String, nullable=True)

    employee = db.relationship("Employee")


class User(UserMixin, db.Model):
    """Prihlasovací účet.

    ``role``:
      - "admin"    - plný prístup (pobočky, účty, oddelenia,
                     zamestnanci, zálohy, všetky pobočky),
      - "manager"  - vytvára/upravuje smeny a absencie, ale len na
                     pridelených pobočkách (``branches``),
      - "employee" - prístup len na čítanie (vlastný rozpis,
                     prípadne kalendár svojej pobočky) a export;
                     viazaný na zamestnanca cez ``employee_id``.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String, nullable=False, unique=True)
    password_hash = db.Column(db.String, nullable=False)
    role = db.Column(db.String, nullable=False)
    employee_id = db.Column(
        db.Integer,
        db.ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=True,
    )

    # E-mailová adresa pre upozornenia (nepovinná) a súhlas s ich
    # posielaním - pozri ``notification_service``.
    email = db.Column(db.String, nullable=True)
    notify_email = db.Column(
        db.Integer, nullable=False, default=1, server_default="1"
    )

    employee = db.relationship("Employee", back_populates="user")

    branches = db.relationship(
        "Branch",
        secondary=user_branches,
        order_by="Branch.name",
    )

    def get_id(self):
        """Identifikátor v session cookie: ``<id>:<odtlačok hesla>``.

        Odtlačok je HMAC hashu hesla (kľúčom je ``SECRET_KEY``), takže po
        zmene alebo resete hesla prestanú platiť všetky staré session
        (aj odcudzené). Samotný hash hesla sa do cookie nedostane.
        """

        return f"{self.id}:{self.session_fingerprint()}"

    def session_fingerprint(self):
        import hashlib
        import hmac

        from flask import current_app

        key = str(current_app.secret_key or "").encode("utf-8")

        return hmac.new(
            key, (self.password_hash or "").encode("utf-8"), hashlib.sha256
        ).hexdigest()[:24]

    @property
    def is_active(self):
        """Flask-Login: neaktívny je účet zamestnanca, ktorý bol
        deaktivovaný (napr. odišiel z firmy). Účty bez zamestnanca
        (admin, manažér bez väzby) sú aktívne vždy. Flask-Login podľa
        toho odmietne aj už existujúcu session."""

        if self.employee_id is None or self.employee is None:
            return True

        return bool(self.employee.active)

    def __repr__(self):
        return f"<User {self.id} {self.username} ({self.role})>"
