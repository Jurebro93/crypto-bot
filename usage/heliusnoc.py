"""Helius credits of ALL jobs in tonight's night window (14.12., val 2, helius-poslovi).

The usage meter (usage/meter.py) books every Helius call per hour into usage.db. A job that may run only in the night
window (ops/heavy.NIGHT, Europe/Zagreb) asks here how much the whole tool has used since the window opened, so that
its own spend never pushes the night above STROP_NOC:

    noc_od(now)             epoch second at which tonight's window opened, None outside it (or window switched off)
    potroseno(now, path)    Helius credits of every job since then, None outside the window / unreadable usage.db
    ostalo(now, path)       what is left under STROP_NOC, None when potroseno is None (the caller then spends nothing)

Read-only, never raises, never creates a file. `now` is an epoch number everywhere.
"""
import datetime as dt
import os
import sqlite3
import time

STROP_NOC = 250_000


def _aware(now=None):
    return dt.datetime.fromtimestamp(int(now if now is not None else time.time()), dt.timezone.utc)


def je_noc(now=None):
    """ops.heavy.night_now for an epoch clock (it needs an aware datetime). False on any error."""
    try:
        from ops import heavy
        return bool(heavy.night_now(_aware(now)))
    except Exception:  # noqa: BLE001
        return False


def noc_od(now=None):
    try:
        from zoneinfo import ZoneInfo
        from ops import heavy
        win = heavy.night_hours()
        if win is None:
            return None
        d = _aware(now)
        if not heavy.night_now(d):
            return None
        a, b = win
        loc = d.astimezone(ZoneInfo(heavy.NIGHT_TZ))
        day = loc.date()
        if a > b and loc.hour < b:   # "22-6": after midnight the window opened on the previous Zagreb date
            day -= dt.timedelta(days=1)
        start = dt.datetime(day.year, day.month, day.day, a, tzinfo=ZoneInfo(heavy.NIGHT_TZ))
        return int(start.timestamp())
    except Exception:  # noqa: BLE001
        return None


def noc_do(now=None):
    """Epoch second at which tonight's window closes; None outside the window."""
    try:
        from zoneinfo import ZoneInfo
        from ops import heavy
        od = noc_od(now)
        if od is None:
            return None
        a, b = heavy.night_hours()
        loc = dt.datetime.fromtimestamp(od, dt.timezone.utc).astimezone(ZoneInfo(heavy.NIGHT_TZ))
        day = loc.date() + dt.timedelta(days=1 if a > b else 0)
        return int(dt.datetime(day.year, day.month, day.day, b, tzinfo=ZoneInfo(heavy.NIGHT_TZ)).timestamp())
    except Exception:  # noqa: BLE001
        return None


def potroseno(now=None, path=None):
    od = noc_od(now)
    if od is None:
        return None
    try:
        if path is None:
            from usage import meter
            path = meter.DB
        if not os.path.isfile(path):   # never let sqlite create an empty file
            return None
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            r = con.execute("SELECT SUM(amount) FROM usage WHERE service = 'helius' AND hour >= ?",
                            (od // 3600 * 3600,)).fetchone()
        finally:
            con.close()
        return int(r[0] or 0)
    except Exception:  # noqa: BLE001
        return None


def ostalo(now=None, path=None, strop=STROP_NOC):
    p = potroseno(now, path)
    return None if p is None else max(0, int(strop) - p)
