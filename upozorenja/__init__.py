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
KORACI = (("raspon", RASPON_S), ("ucinak", UCINAK_S))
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


def _korak(ime, con, now, rok):
    if ime == "raspon":
        from upozorenja import raspon
        return raspon.tick_raspon(con, now, rok=rok)
    from upozorenja import novcanici
    return novcanici.ucinak(con, now)


def tick(con, now=None):
    """One pass. Returns what ran ({"raspon": n events, "ucinak": True}) or None when off / skipped. The budget is
    kept two ways: each step starts only while there is time left, and a query that runs past the deadline is
    interrupted (SQLite progress handler); an interrupted step is rolled back to its savepoint and tried again
    in a later pass. A transaction another block left open is never committed from here: the pass is skipped."""
    if nacin() == "off":
        return None
    try:
        if con.in_transaction:
            return None
        mono = time.monotonic()
        sada = [(ime, svakih) for ime, svakih in KORACI if not _ZADNJE[ime] or mono - _ZADNJE[ime] >= svakih]
        if not sada:
            return {}                                  # nothing is due: the database is not touched
        rok = mono + BUDZET_S
        now = int(time.time() if now is None else now)
        out = {}
        from upozorenja import store
        cekaj = con.execute("PRAGMA busy_timeout").fetchone()[0]
        con.execute(f"PRAGMA busy_timeout={int(BUDZET_S * 1000)}")   # a lock held by a form: wait inside the budget
        con.set_progress_handler(lambda: 1 if time.monotonic() > rok else 0, _KORAK)
        try:
            store.ensure(con)
            con.commit()
            for ime, svakih in sada:
                if time.monotonic() >= rok:
                    break
                con.execute("SAVEPOINT upoz")
                try:
                    out[ime] = _korak(ime, con, now, rok)
                    con.execute("RELEASE upoz")
                    con.commit()
                    _ZADNJE[ime] = mono
                except Exception:   # an error or the budget: nothing half-written stays; again in a minute
                    try:
                        con.execute("ROLLBACK TO upoz")
                        con.execute("RELEASE upoz")
                        con.commit()
                    except Exception:  # noqa: BLE001 - the savepoint is gone: only this step's own writes are open
                        con.rollback()
                    _ZADNJE[ime] = mono - svakih + PONOVI_S
                    raise
        finally:
            con.set_progress_handler(None, 0)
            con.execute(f"PRAGMA busy_timeout={int(cekaj)}")
        return out
    except Exception as e:  # noqa: BLE001 - never into the loop
        print(f"upozorenja: {type(e).__name__}: {e}"[:200], file=sys.stderr)
        return None
