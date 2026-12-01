"""Helius monthly brake (1.12., vlasnik „helius da"): the account reading (usage/account.py, table account in usage.db)
says how much of the month's credits are used. The elastic jobs ask here before spending:

    state(now) -> "ok"    normal caps
                  "sporo" the month's pace would pass SLOW_AT of the limit before the cycle ends: halve elastic spend
                  "stop"  STOP_AT of the limit is used: elastic jobs stop, the webhook goes back to BASE_WALLETS

Elastic = wallet discovery (wallets/povijest), the transfer batch (kol/rotacija), webhook seats above BASE_WALLETS
(kol/chainwatch). Never raises: without a reading (no key, no table) the answer is "ok" and the per-job caps hold.
"""
import os
import sqlite3
import time

STOP_AT = float(os.environ.get("HELIUS_STOP_AT", "0.95"))
SLOW_AT = float(os.environ.get("HELIUS_SLOW_AT", "0.95"))
BASE_WALLETS = int(os.environ.get("HELIUS_BASE_WALLETS", "300"))
MAX_AGE_S = 2 * 86400


def _reading(path=None):
    try:
        from usage import meter
        con = sqlite3.connect(path or meter.DB, timeout=10)
        try:
            return con.execute("SELECT ts, used, lim, cycle_start, cycle_end FROM account WHERE service = 'helius' "
                               "ORDER BY ts DESC LIMIT 1").fetchone()
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return None


def state(now=None, path=None, reading=None):
    now = int(now or time.time())
    r = reading if reading is not None else _reading(path)
    if not r:
        return "ok"
    ts, used, lim, start, end = r
    if not lim or now - int(ts or 0) > MAX_AGE_S:
        return "ok"
    used, lim = float(used or 0), float(lim)
    if used >= STOP_AT * lim:
        return "stop"
    if start and end and end > start and now > start:
        frac = min(1.0, (now - start) / (end - start))
        if frac > 0.05 and used / frac > SLOW_AT * lim:
            return "sporo"
    return "ok"


def factor(now=None, path=None, reading=None):
    """1.0 / 0.5 / 0.0 for the elastic budgets."""
    return {"ok": 1.0, "sporo": 0.5, "stop": 0.0}[state(now, path, reading)]
