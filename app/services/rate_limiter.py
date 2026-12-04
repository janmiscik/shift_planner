"""Všeobecný rate limiter pre API a zápisové akcie (nielen prihlásenie).

Rieši iný problém než ``login_throttle.py``: tam ide o uhádnutie hesla,
tu o skriptované zahltenie appky požiadavkami (napr. opakované volanie
``/api/shifts/<id>/move`` alebo rýchle odosielanie formulárov robotom).

Počíta počet požiadaviek v POSUVNOM OKNE (sliding window) v pamäti
appky (jeden proces), kľúčované podľa dvojice (IP adresa, používateľ -
alebo "anon", ak nie je prihlásený) a podľa SKUPINY akcie (napr. "api"
pre JSON API, "write" pre bežné formuláre). Limit je teda na
POUŽÍVATEĽA, nie na appku ako celok - jeden preťažený alebo útočiaci
účet nezablokuje ostatných, čo je obzvlášť dôležité za NAT/firemnou
sieťou, kde viacero ľudí zdieľa jednu verejnú IP adresu.

Stav sa po reštarte appky stratí (limit sa tým len uvoľní) a naprieč
viacerými procesmi appky SA NESČÍTAVA - to je v poriadku, lebo appka sa
podľa ``DEPLOYMENT.md`` nasadzuje ako jeden proces (waitress s
viacerými vláknami).
"""

import os
import threading
import time
from collections import deque


class RateLimitExceeded(RuntimeError):
    """Príliš veľa požiadaviek - appka odpovie 429 (pozri
    ``app/web/rate_limit.py``)."""

    def __init__(self, retry_after_seconds):
        self.retry_after_seconds = retry_after_seconds

        super().__init__(
            f"Príliš veľa požiadaviek, skús to znova o "
            f"{retry_after_seconds} s."
        )


# Pri takomto počte sledovaných kľúčov sa vyčistia už neaktívne
# (obrana proti pomalému zapĺňaniu pamäte veľkým počtom rôznych IP).
_CLEANUP_THRESHOLD = 10_000


def _int_from_env(name, default):
    try:
        value = int(os.environ.get(name, "").strip())
    except ValueError:
        return default

    return value if value > 0 else default


class RateLimiter:
    """Jedna skupina limitov (napr. "zápisové formuláre" alebo "API").

    ``limit`` požiadaviek za ``window_seconds`` na kľúč (IP, používateľ).
    """

    def __init__(self, limit, window_seconds, clock=time.monotonic):
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._hits = {}

    def _prune(self, timestamps, now):
        while timestamps and timestamps[0] <= now - self.window_seconds:
            timestamps.popleft()

    def check(self, key):
        """Zaznamená požiadavku pre ``key``. Vyhodí
        ``RateLimitExceeded``, ak je limit prekročený - samotná
        požiadavka sa PRESTO započíta (opakované bitie o zatvorené
        dvere predlžuje vlastné čakanie, nie resetuje ho)."""

        now = self._clock()

        with self._lock:
            if len(self._hits) >= _CLEANUP_THRESHOLD:
                self._cleanup(now)

            timestamps = self._hits.setdefault(key, deque())
            self._prune(timestamps, now)
            timestamps.append(now)

            if len(timestamps) > self.limit:
                retry_after = max(
                    1, round(self.window_seconds - (now - timestamps[0]))
                )

                raise RateLimitExceeded(retry_after)

    def _cleanup(self, now):
        for key in [
            key
            for key, timestamps in self._hits.items()
            if not timestamps or timestamps[-1] <= now - self.window_seconds
        ]:
            del self._hits[key]

    def reset(self, key):
        """Len pre testy - vymaže počítadlo daného kľúča."""

        with self._lock:
            self._hits.pop(key, None)


def limiter_from_env(prefix, default_limit, default_window_seconds):
    """Vytvorí ``RateLimiter`` s limitmi nastaviteľnými cez premenné
    prostredia ``<PREFIX>_LIMIT`` a ``<PREFIX>_WINDOW_SECONDS``."""

    return RateLimiter(
        limit=_int_from_env(f"{prefix}_LIMIT", default_limit),
        window_seconds=_int_from_env(
            f"{prefix}_WINDOW_SECONDS", default_window_seconds
        ),
    )
