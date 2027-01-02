"""SQLAlchemy modely – operations."""

from app.extensions import db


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
