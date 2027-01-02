"""SQLAlchemy modely – accounts."""

from flask_login import UserMixin

from app.db_models.organization import user_branches
from app.extensions import db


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
