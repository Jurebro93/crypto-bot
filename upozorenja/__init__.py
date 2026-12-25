"""Upozorenja (alerts in the app; 21.12.2026., vlasnik: "Može sve"): a token the user asked an alert for gets a new
range or comes back into it or its liquidity falls suddenly (22.12.), and a wallet from our list buys a token for the
first time. App only, nothing public.

    nacin()        the ONE switch, environment value UPOZORENJA: unset or anything else = "off", "admin" = only the
                   owner sees it, "1" = every logged-in user
    smije(user)    may this login see the page, the button and send the two forms
    tick(con)      called at the end of each pass of league/auto.loop (league.db's writer): the range evaluator
                   (upozorenja/raspon.py, at most once in 5 minutes), the liquidity evaluator
                   (upozorenja/likvidnost.py, the same) and the record line of the wallet list
                   (upozorenja/novcanici.py, once an hour), under a wall-clock budget; never raises

                   25.12.: and the notification centre (upozorenja/centar.py, every 10 minutes)
    centar_nacin(), smije_centar(user)
                   the switch of the notification centre (bell, /obavijesti), environment value OBAVIJESTI_CENTAR:
                   unset or "1" = every logged-in user, "admin" = the owner, anything else = "off"

Both off: tick returns at once and creates no table; the pages answer as if the feature did not exist (run_ui.py).
It trades nothing, reads no trading flag, calls nothing outside this machine and sends nothing anywhere.
"""
import os
import sqlite3
import sys
import time

BUDZET_S = 2.0          # wall clock a pass may spend here; what does not fit waits for the next pass
RASPON_S = 300          # the range evaluator: at most once in 5 minutes
LIKVIDNOST_S = 300      # the liquidity of the followed tokens: the same
UCINAK_S = 3600         # the record line: once an hour
CENTAR_S = 600          # the notification centre: at most once in 10 minutes
PONOVI_S = 60           # a step that failed or found the database busy is tried again after a minute; a step the
                        # budget cut waits its whole period (trying a too slow read every minute helps nobody), except
                        # the liquidity step: it goes on where it stopped, and the range step before it, which may have
                        # used the time, is not due again in a minute
_KORAK = 2000           # SQLite instructions between two looks at the clock
KORACI = (("raspon", RASPON_S), ("likvidnost", LIKVIDNOST_S), ("ucinak", UCINAK_S), ("centar", CENTAR_S))
_ZADNJE = {"raspon": 0.0, "likvidnost": 0.0, "ucinak": 0.0, "centar": 0.0}


def nacin():
    v = (os.environ.get("UPOZORENJA") or "").strip()
    return v if v in ("admin", "1") else "off"


def centar_nacin():
    v = (os.environ.get("OBAVIJESTI_CENTAR") or "1").strip()
    return v if v in ("admin", "1") else "off"


def smije_centar(user):
    return _smije(centar_nacin(), user)


def smije(user):
    return _smije(nacin(), user)


def _smije(m, user):
    """Mode "1": every logged-in player. Mode "admin": the owner only (the same check as /prijave)."""
    if m == "1":
        return bool(user)
    if m == "admin":
        try:
            from trade import settings as tsettings
            return tsettings.is_owner(user)
        except Exception:  # noqa: BLE001 - no answer is "no"
            return False
    return False


def _bez_brave(ime, con, now, rok):
    """What a step reads before it asks for the write lock -> (rows, did it look at everything). rows None = the step
    does everything under the lock; [] = nothing to write, so league.db is never locked for it (the usual pass of the
    liquidity step)."""
    if ime == "centar":
        from upozorenja import centar
        return centar.pripremi(con, now, rok)
    if ime != "likvidnost":
        return None, True
    from upozorenja import likvidnost
    return likvidnost.pripremi(con, now, rok=rok)


def _prekinut(ime, mono, svakih):
    """When a step that ran out of time counts as last done (PONOVI_S says why)."""
    if ime not in ("likvidnost", "centar"):
        return mono
    print(f"upozorenja: {ime}: nije bilo vremena za sve, nastavak za minutu", flush=True)
    return mono - svakih + PONOVI_S


def _korak(ime, con, now, rok, priprema=None):
    if ime == "centar":
        from upozorenja import centar
        return centar.upisi(con, priprema)
    if ime == "likvidnost":
        from upozorenja import likvidnost
        return likvidnost.upisi(con, priprema)
    if ime == "raspon":
        from upozorenja import raspon
        return raspon.tick_raspon(con, now, rok=rok)
    from upozorenja import novcanici
    return novcanici.ucinak(con, now)


def tick(con, now=None):
    """One pass. Returns what ran ({"raspon": n events, "likvidnost": n events, "ucinak": the record}) or None when
    off / skipped. The budget is kept two ways: each step starts only while there is time left, and a query that runs past the deadline is
    interrupted (SQLite progress handler); an interrupted step is rolled back and tried again in a later pass.
    Each step takes the write lock FIRST (BEGIN IMMEDIATE): league.db is in rollback-journal mode, where a read
    that later wants to write fails at once when someone else holds the lock, while a write lock asked for at
    the start waits (busy_timeout, inside the budget). A busy database is a quiet retry, not an error line.
    A transaction another block left open is never committed from here: the pass is skipped."""
    uz, centar = nacin() != "off", centar_nacin() != "off"
    if not uz and not centar:
        return None
    try:
        if con.in_transaction:
            return None
        mono = time.monotonic()
        sada = [(ime, svakih) for ime, svakih in KORACI
                if (centar if ime == "centar" else uz) and (not _ZADNJE[ime] or mono - _ZADNJE[ime] >= svakih)]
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
                try:
                    priprema, cijelo = _bez_brave(ime, con, now, rok)
                    if priprema == []:
                        out[ime], _ZADNJE[ime] = 0, mono if cijelo else _prekinut(ime, mono, svakih)
                        continue
                    con.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as e:
                    if "locked" not in str(e) and "busy" not in str(e):
                        _ZADNJE[ime] = _prekinut(ime, mono, svakih) if time.monotonic() > rok else mono - svakih + PONOVI_S
                        raise
                    _ZADNJE[ime] = mono - svakih + PONOVI_S     # someone else is writing: again in a minute, no line
                    continue
                except Exception:
                    _ZADNJE[ime] = mono - svakih + PONOVI_S
                    raise
                try:
                    out[ime] = _korak(ime, con, now, rok, priprema)
                    con.commit()
                    _ZADNJE[ime] = mono if cijelo else _prekinut(ime, mono, svakih)
                except Exception:   # an error or the budget: nothing half-written stays
                    con.rollback()
                    cut = time.monotonic() > rok
                    _ZADNJE[ime] = _prekinut(ime, mono, svakih) if cut else mono - svakih + PONOVI_S
                    raise
        finally:
            con.set_progress_handler(None, 0)
            con.execute(f"PRAGMA busy_timeout={int(cekaj)}")
        return out
    except Exception as e:  # noqa: BLE001 - never into the loop
        print(f"upozorenja: {type(e).__name__}: {e}"[:200], file=sys.stderr)
        return None
