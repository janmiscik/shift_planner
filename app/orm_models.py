"""Kompatibilná vstupná vrstva SQLAlchemy modelov.

Definície sú rozdelené v ``app.db_models`` podľa domén. Tento modul
zachováva pôvodné importy ``from app.orm_models import ...`` bez zmeny
názvov tabuliek, stĺpcov alebo vzťahov.
"""

from app.db_models import (
    Absence,
    AuditLog,
    AvailabilityRule,
    Branch,
    Department,
    EmailOutbox,
    Employee,
    EmployeeDepartment,
    EmploymentPayRate,
    EmploymentRelationship,
    EmploymentWorkSchedule,
    LeaveRequest,
    Shift,
    ShiftSwap,
    ShiftTemplate,
    ShiftTemplateEntry,
    User,
    user_branches,
)
from app.extensions import db

ROLE_ADMIN = "admin"
ROLE_MANAGER = "manager"
ROLE_EMPLOYEE = "employee"

__all__ = [
    "ROLE_ADMIN",
    "ROLE_EMPLOYEE",
    "ROLE_MANAGER",
    "Absence",
    "AuditLog",
    "AvailabilityRule",
    "Branch",
    "Department",
    "EmailOutbox",
    "Employee",
    "EmployeeDepartment",
    "EmploymentPayRate",
    "EmploymentRelationship",
    "EmploymentWorkSchedule",
    "LeaveRequest",
    "Shift",
    "ShiftSwap",
    "ShiftTemplate",
    "ShiftTemplateEntry",
    "User",
    "db",
    "user_branches",
]
