"""Kompatibilná vstupná vrstva pre routy zamestnancov.

Jednotlivé oblasti sú rozdelené do menších modulov. Importy tu zachovávajú
automatickú registráciu všetkých endpointov pri načítaní balíčka routes.
"""

from app.web.routes import (  # noqa: F401
    employee_accounts,
    employee_calendar,
    employee_departments,
    employee_records,
    employment_relationships,
)
