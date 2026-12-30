"""Služby pre prácu so smenami.

Okrem CRUD operácií obsahuje aj validáciu biznis pravidiel pred
uložením smeny (``validate_shift``):
  - začiatok a koniec smeny sa nesmú zhodovať,
  - smena sa nesmie prekrývať s inou smenou toho istého zamestnanca
    (vrátane nočných smien, ktoré prechádzajú cez polnoc),
  - kontroluje týždenný fond samostatne pre vybraný pracovný vzťah;
    odpočinok a kolízie zostávajú kontrolované na úrovni osoby.
    Pravidlá pre mladistvých a úplný právny model priemerovania času
    zostávajú samostatnou úlohou,
  - historická konfigurovateľná 48-hodinová poistka nie je úplným
    právnym modelom priemerovania pracovného času,
  - zamestnanca je možné priradiť len na oddelenie, ku ktorému má
    aktívnu väzbu (``employee_departments``),
  - zohľadňujú sa schválené absencie.

Nočné smeny (napr. 22:00 - 06:00): ak je čas konca menší alebo rovný
času začiatku, smena sa považuje za prechádzajúcu do nasledujúceho
dňa. Smena je v databáze evidovaná pod dátumom svojho ZAČIATKU.


Balík je rozdelený podľa zodpovednosti, verejné API ostáva rovnaké
(``from app.services.shift_service import add_shift``):
  - ``timing``      - výpočty s časom (trvanie, nočné smeny, týždeň),
  - ``rules``       - pravidlá a ``validate_shift``,
  - ``queries``     - čítanie smien,
  - ``crud``        - vytvorenie, úprava, presun, mazanie,
  - ``maintenance`` - duplicity, prekrytia, doplnenie oddelení.
"""

from app.services.shift_service.crud import (
    add_shift,
    auto_publish_enabled,
    delete_shift,
    move_shift,
    update_shift,
)
from app.services.shift_service.maintenance import (
    backfill_shift_departments,
    find_overlapping_shifts,
    remove_duplicate_shifts,
)
from app.services.shift_service.queries import (
    filter_shifts_by_department,
    get_shift,
    get_shifts,
    get_shifts_by_employee,
    get_shifts_in_range,
)
from app.services.shift_service.rules import (
    MAX_WEEKLY_HOURS_WITH_OVERTIME,
    MIN_REST_HOURS,
    get_adjacent_shift_gaps,
    get_employee_weekly_hours_status,
    get_scheduled_hours_in_week,
    get_scheduled_hours_in_week_for_department,
    get_scheduled_hours_in_week_for_relationship,
    has_shift_collision,
    validate_shift,
)
from app.services.shift_service.timing import (
    shift_duration_hours,
    week_bounds,
)

__all__ = [
    "MAX_WEEKLY_HOURS_WITH_OVERTIME",
    "MIN_REST_HOURS",
    "add_shift",
    "auto_publish_enabled",
    "backfill_shift_departments",
    "delete_shift",
    "filter_shifts_by_department",
    "find_overlapping_shifts",
    "get_adjacent_shift_gaps",
    "get_employee_weekly_hours_status",
    "get_scheduled_hours_in_week",
    "get_scheduled_hours_in_week_for_department",
    "get_scheduled_hours_in_week_for_relationship",
    "get_shift",
    "get_shifts",
    "get_shifts_by_employee",
    "get_shifts_in_range",
    "has_shift_collision",
    "move_shift",
    "remove_duplicate_shifts",
    "shift_duration_hours",
    "update_shift",
    "validate_shift",
    "week_bounds",
]
