"""SQLAlchemy modely aplikácie rozdelené podľa domén."""

from app.db_models.absences import Absence, LeaveRequest
from app.db_models.accounts import User
from app.db_models.employment import (
    EmploymentPayRate,
    EmploymentRelationship,
    EmploymentWorkSchedule,
)
from app.db_models.operations import (
    AuditLog,
    AvailabilityRule,
    EmailOutbox,
    ShiftSwap,
)
from app.db_models.organization import (
    Branch,
    Department,
    Employee,
    EmployeeDepartment,
    user_branches,
)
from app.db_models.scheduling import Shift, ShiftTemplate, ShiftTemplateEntry

__all__ = [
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
    "user_branches",
]
