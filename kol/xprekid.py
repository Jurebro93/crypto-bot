"""The shared stop for an X source that was switched off (25.12.2026.).

Since 19.12. the service answers every request with HTTP 410 (Gone) and the jobs kept asking, account by account: up
to ~60,000 empty requests a day. Now one 410 opens the breaker for ALL processes: for PAUZA_S (24 h) nobody sends a
request, then exactly one request is let through as a try (the others keep waiting); still 410 = another 24 h,
answered = the breaker closes by itself.

Modelled on ops/anthropic_api: one small JSON file in the data directory (DATA_DIR/x_prekid.json), written atomically:
{"<source>": {"since": first 410, "last": newest 410, "until": no request before this, "n": 410 answers, "kod": 410}}.
For the old source only 410 opens it: a 402, 429, 5xx or a timeout is handled by the callers as before. A budget that is
spent is not a fault of the source and never opens it.
The tools of kol/xizvor (shipped off) keep their own entries here through kvar(): every kind of failure has its pause
(PAUZE), longer each time it repeats, some only after three in a row. While that switch is on the old source counts as
switched off for good: nobody asks it any more.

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
# failure of a kol/xizvor source: (first pause, longest pause) in seconds; it doubles while the tries keep failing
PAUZE = {"ugasen": (86400, 86400), "kljuc": (21600, 21600), "novac": (21600, 21600), "cesto": (300, 3600),
         "kvar": (900, 21600), "oblik": (21600, 21600), "prazno": (21600, 21600), "vrijeme": (86400, 86400),
         "visi": (1800, 21600)}   # a run that hung: the reserve reads meanwhile
TRI_PUTA = ("kvar", "prazno")   # one such failure is not yet a stop, three in a row are
RAZLOG = {"kljuc": "pristup odbijen", "novac": "račun nema novca ili je na limitu", "cesto": "previše upita",
          "kvar": "ne odgovara", "oblik": "promijenjen oblik odgovora", "prazno": "tiho prazno", "visi": "upit visi",
          "vrijeme": "ne poštuje vrijeme u upitu"}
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


def zapis(izvor):
    """The raw entry, also of one or two failures that did not open it ({"n", "razlog"}), or {}."""
    s = _read().get(izvor) or _MEM.get(izvor) or {}
    return s if isinstance(s, dict) else {}


def _zamijenjen(izvor):
    """The old source while kol/xizvor is switched on."""
    if izvor != STARI:
        return False
    from kol import xizvor
    return xizvor.ukljuceno()


def stoji(izvor=STARI, now=None):
    """True while no request may go out. False = it works, or the pause is over and the next request is the try."""
    if _zamijenjen(izvor):
        return True
    s = stanje(izvor)
    return bool(s) and float(s.get("until") or 0) > (now or time.time())


def _dt(ts):
    tm = time.gmtime(float(ts or 0))
    return f"{tm.tm_mday}.{tm.tm_mon}.{tm.tm_year}. {tm.tm_hour:02d}:{tm.tm_min:02d} UTC"


def tekst(izvor=STARI):
    if _zamijenjen(izvor):
        return "ovo čitanje X-a je ugašeno (stari izvor je zamijenjen)"
    s = stanje(izvor)
    zasto = RAZLOG.get(s.get("razlog"), "izvor ugašen")
    return (f"čitanje X-a stoji od {_dt(s.get('since'))} ({zasto}), idući pokušaj {_dt(s.get('until'))}" if s
            else "čitanje X-a radi")


def provjeri(izvor=STARI, now=None):
    """Raises Stoji while the source is off; takes nothing."""
    if stoji(izvor, now):
        raise Stoji(tekst(izvor))


def uzmi(izvor):
    """Before a request: raises Stoji while the pause lasts. After it the one try is taken: until moves on by
    PAUZA_S before the request goes out, so every other process keeps waiting for its answer."""
    if not stanje(izvor) and not _zamijenjen(izvor):
        return
    now = time.time()
    with _brava():
        provjeri(izvor, now)
        d = _read()
        s = dict(d.get(izvor) or _MEM.get(izvor) or {})
        if not s:
            return
        s["until"] = int(now + float(s.get("pauza") or PAUZA_S))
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
        if izvor != STARI and _read().get(izvor):   # one or two failures that did not open it: counted from zero again
            with _brava():
                d = _read()
                if not (d.get(izvor) or {}).get("since"):
                    d.pop(izvor, None)
                    _write(d)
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


def vrati(izvor, s):
    """The try was taken but no request went out (no money left for it): the state before uzmi() comes back."""
    if not s:
        return
    with _brava():
        d = _read()
        d[izvor] = s
        if not _write(d):
            _MEM[izvor] = s


def kvar(izvor, vrsta, kod=None, log=print):
    """A failure of a kol/xizvor source (a key of PAUZE). True when the source is paused now, False while it is only
    counted (TRI_PUTA)."""
    now = int(time.time())
    prva, najdulja = PAUZE[vrsta]
    with _brava():
        d = _read()
        old = d.get(izvor) or _MEM.get(izvor) or {}
        n = int(old.get("n") or 0) + 1
        if vrsta in TRI_PUTA and not old.get("since") and n < 3:
            s, otvoren = {"n": n, "razlog": vrsta}, False
        else:
            k = int(old.get("otvoren") or 0) + 1   # how many times in a row it was paused
            pauza = min(najdulja, prva * 2 ** min(k - 1, 10))
            s = {"since": int(old.get("since") or now), "last": now, "until": now + pauza, "n": n, "otvoren": k,
                 "pauza": pauza, "razlog": vrsta, "kod": kod}
            otvoren = True
        d[izvor] = s
        _MEM.pop(izvor, None)
        if not _write(d):
            _MEM[izvor] = s
    if otvoren and log:
        log("X: " + tekst(izvor), flush=True)
    return otvoren


def nakon_pokretanja():
    """Start of the service: a source that refused our key gets its one try at once (the key may just have changed)."""
    with _brava():
        d = _read()
        moji = [k for k, s in d.items() if k != STARI and isinstance(s, dict) and s.get("razlog") == "kljuc"]
        for k in moji:
            d[k]["until"] = 0
        if moji:
            _write(d)


def zovi(get, *args, izvor=STARI, **kw):
    """get(*args, **kw) through the breaker. Raises Stoji without a request while the source is off, and when the
    answer is 410; any other error goes up unchanged and leaves the breaker as it was."""
    uzmi(izvor)
    try:
        r = get(*args, **kw)
    except Exception as e:  # noqa: BLE001 - only the 410 is ours
        if getattr(e, "code", None) == 410:
            ugasen(izvor)
            raise Stoji(tekst(izvor)) from None
        raise
    radi(izvor)
    return r
