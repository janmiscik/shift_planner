"""Správcovské príkazy pre Shift Planner.

Spúšťanie: ``python manage.py <príkaz>``. Zoznam príkazov a ich popis sa
vypíše, keď príkaz vynecháš (``python manage.py``). Samotné príkazy sú v
balíku ``app/cli/`` (databáza, zálohy, e-maily, účty, server, údržba).
"""

from app.cli import main

if __name__ == "__main__":
    main()
