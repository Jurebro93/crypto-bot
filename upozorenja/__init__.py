"""Upozorenja (alerts in the app; 21.12.2026., vlasnik: "Može sve"): a token the user asked an alert for gets a new
range or comes back into it, and a wallet from our list buys a token for the first time. App only, nothing public.

    nacin()        the ONE switch, environment value UPOZORENJA: unset or anything else = "off", "admin" = only the
                   owner sees it, "1" = every logged-in user
    smije(user)    may this login see the page, the button and send the two forms
    tick(con)      called at the end of each pass of league/auto.loop (league.db's writer): the range evaluator
                   (upozorenja/raspon.py, at most once in 5 minutes) and the record line of the wallet list
                   (upozorenja/novcanici.py, once an hour), under a wall-clock budget; never raises

Off: tick returns at once and creates no table; the pages answer as if the feature did not exist (run_ui.py).
It trades nothing, reads no trading flag, calls nothing outside this machine and sends nothing anywhere.
"""
import os
import sys
import time

BUDZET_S = 2.0          # wall clock a pass may spend here; what does not fit waits for the next pass
RASPON_S = 300          # the range evaluator: at most once in 5 minutes
UCINAK_S = 3600         # the record line: once an hour
PONOVI_S = 60           # a step that failed or was cut is tried again after a minute
_KORAK = 2000           # SQLite instructions between two looks at the clock
_ZADNJE = {"raspon": 0.0, "ucinak": 0.0}


def nacin():
    v = (os.environ.get("UPOZORENJA") or "").strip()
    return v if v in ("admin", "1") else "off"


def smije(user):
    """Mode "1": every logged-in player. Mode "admin": the owner only (the same check as /prijave)."""
    m = nacin()
    if m == "1":
        return bool(user)
    if m == "admin":
        try:
            from trade import settings as tsettings
            return tsettings.is_owner(user)
        except Exception:  # noqa: BLE001 - no answer is "no"
            return False
    return False


def tick(con, now=None):
    """One pass: nothing while the switch is off; else the tables exist. Never raises."""
    if nacin() == "off":
        return None
    try:
        if con.in_transaction:
            return None
        from upozorenja import store
        store.ensure(con)
        con.commit()
        return {}
    except Exception as e:  # noqa: BLE001 - never into the loop
        print(f"upozorenja: {type(e).__name__}: {e}"[:200], file=sys.stderr)
        return None
