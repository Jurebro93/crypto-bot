"""The shared stop for an X source that was switched off (25.12.2026.).

Since 19.12. the service answers every request with HTTP 410 (Gone) and the jobs kept asking, account by account: up
to ~60,000 empty requests a day. Now one 410 opens the breaker for ALL processes: for PAUZA_S (24 h) nobody sends a
request, then exactly one request is let through as a try (the others keep waiting); still 410 = another 24 h,
answered = the breaker closes by itself.

Modelled on ops/anthropic_api: one small JSON file in the data directory (DATA_DIR/x_prekid.json), written atomically:
{"<source>": {"since": first 410, "last": newest 410, "until": no request before this, "n": 410 answers, "kod": 410}}.
Only 410 opens it: a 402, 429, 5xx or a timeout is handled by the callers as before. A budget that is spent is not a
fault of the source and never opens it.

While it is open a call raises Stoji (never an empty list): a loop leaves on it and nothing is marked as done.

Callers:  xprekid.zovi(get, *args)   one request through the breaker (kol/twapi, makroinf/xapi, kol/xhook, kol/crew,
                                     insajderi/kolwallets: every request to the old service goes through it)
          xprekid.stoji()            True while no request may go out (no network): a job asks before it starts
"""
import contextlib
import json
import os
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = None   # tests set a path; else <data directory>/x_prekid.json
STARI = "stari"   # the only source so far: the service that was switched off on 19.12.
PAUZA_S = 24 * 3600
_MEM = {}   # what this process knows when the file cannot be written (a full disk): it still stops after one 410


class Stoji(Exception):
    """The X source does not work: the request was not made, or was answered with "switched off". Never an empty
    result. The text has no name of the service: it can reach a page."""


def _path():
    return STATE or os.path.join(os.environ.get("DATA_DIR") or HERE, "x_prekid.json")


def _read():
    try:
        with open(_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d):
    p = _path()
    tmp = f"{p}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, p)
        return True
    except OSError:
        return False


@contextlib.contextmanager
def _brava():
    """One process at a time changes the file (two of them must not both take the one try)."""
    f = None
    try:
        import fcntl
        f = open(_path() + ".lock", "w")
        fcntl.flock(f, fcntl.LOCK_EX)
    except (OSError, ImportError):   # no lock possible: at worst two tries instead of one
        pass
    try:
        yield
    finally:
        if f is not None:
            f.close()


def stanje(izvor=STARI):
    """{"since", "last", "until", "n", "kod"} while the source counts as switched off, else {}."""
    s = _read().get(izvor) or _MEM.get(izvor) or {}
    return s if isinstance(s, dict) and s.get("since") else {}


def stoji(izvor=STARI, now=None):
    """True while no request may go out. False = it works, or the pause is over and the next request is the try."""
    s = stanje(izvor)
    return bool(s) and float(s.get("until") or 0) > (now or time.time())


def _dt(ts):
    tm = time.gmtime(float(ts or 0))
    return f"{tm.tm_mday}.{tm.tm_mon}.{tm.tm_year}. {tm.tm_hour:02d}:{tm.tm_min:02d} UTC"


def tekst(izvor=STARI):
    s = stanje(izvor)
    return (f"čitanje X-a stoji od {_dt(s.get('since'))} (izvor ugašen), idući pokušaj {_dt(s.get('until'))}" if s
            else "čitanje X-a radi")


def provjeri(izvor=STARI, now=None):
    """Raises Stoji while the source is off; takes nothing."""
    if stoji(izvor, now):
        raise Stoji(tekst(izvor))


def _uzmi(izvor):
    """Before a request: raises Stoji while the pause lasts. After it the one try is taken: until moves on by
    PAUZA_S before the request goes out, so every other process keeps waiting for its answer."""
    if not stanje(izvor):
        return
    now = time.time()
    with _brava():
        provjeri(izvor, now)
        d = _read()
        s = dict(d.get(izvor) or _MEM.get(izvor) or {})
        if not s:
            return
        s["until"] = int(now + PAUZA_S)
        d[izvor] = s
        _MEM.pop(izvor, None)
        if not _write(d):
            _MEM[izvor] = s


def ugasen(izvor=STARI, now=None, log=print):
    """The source answered 410: nobody asks for PAUZA_S. The date of the first 410 stays."""
    now = int(now or time.time())
    with _brava():
        d = _read()
        old = d.get(izvor) or _MEM.get(izvor) or {}
        s = {"since": int(old.get("since") or now), "last": now, "until": now + PAUZA_S, "n": int(old.get("n") or 0) + 1,
             "kod": 410}
        d[izvor] = s
        _MEM.pop(izvor, None)
        if not _write(d):
            _MEM[izvor] = s
    if log:
        log("X: " + tekst(izvor), flush=True)


def radi(izvor=STARI, log=print):
    """The source answered: the breaker closes. True when it was open."""
    if not stanje(izvor):
        return False
    with _brava():
        d = _read()
        old = d.pop(izvor, None) or _MEM.get(izvor) or {}
        _MEM.pop(izvor, None)
        if not _write(d):
            return False
    if log:
        log(f"X: izvor opet radi (stajao od {_dt(old.get('since'))}); čitanje nastavljeno", flush=True)
    return True


def zovi(get, *args, izvor=STARI, **kw):
    """get(*args, **kw) through the breaker. Raises Stoji without a request while the source is off, and when the
    answer is 410; any other error goes up unchanged and leaves the breaker as it was."""
    _uzmi(izvor)
    try:
        r = get(*args, **kw)
    except Exception as e:  # noqa: BLE001 - only the 410 is ours
        if getattr(e, "code", None) == 410:
            ugasen(izvor)
            raise Stoji(tekst(izvor)) from None
        raise
    radi(izvor)
    return r
