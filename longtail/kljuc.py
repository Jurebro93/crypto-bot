"""Which CoinGecko key the graduation tracker reads with (22.12.2026).

The hackathon key (LONGTAIL_CG_KEY) ends on 31 December 2026. From then on the tracker reads with MemeSonar's own paid
key (COINGECKO_API_KEY), which every live job shares, so it reads much less (longtail/vlastiti.py) and every request is
taken from the shared day budget first (event_calendar/http.cg_take_strict).

The change needs nobody. It happens at the first of these, for every process on its next request:
  date      OWN_FROM (longtail/config.json "own_key": {"from"}; LONGTAIL_OWN_FROM in the environment wins, "never"
            switches the date off: a clone of this repository with its own key in LONGTAIL_CG_KEY)
  missing   LONGTAIL_CG_KEY is not set (deleted by the owner) while the own key is
  refused   CoinGecko refused the hackathon key itself (401 / 403 on a request and on /key too): noted in a small file
            next to the tracker's database, with a fingerprint of the refused key and never the key, so a new key works
Leave LONGTAIL_CG_KEY in place until the date and delete it after: in December the own key's month is nearly used, the
tracker's part is a third of a small day (22.12.: about 460 calls, not 1,000) and many graduations would be read late.
There is no way back by itself, and after the date the old key is never sent anywhere.

LONGTAIL_USE_MAIN_KEY=1 chooses the own key at once (as before 22.12., now inside its budget). Without any key the
client reads the public API as before (the keyless sample, a judge's clone); the collector itself never does that after
the date (longtail/jobs.run waits instead).
"""
import hashlib
import json
import os
import time
from datetime import datetime, timezone

HACK, OWN, NONE = "hackathon", "own", "none"
OWN_FROM = "2026-12-31T23:00:00Z"      # midnight in Zagreb: the old key is not used on 1 January there either
CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
_CFG = [None, None]
_REF = [None, None]


def _load(memo, path):
    """A small JSON file, parsed again only when it changed; {} when it is not there or broken."""
    try:
        stamp = (path, os.stat(path).st_mtime_ns)
        if memo[0] != stamp:
            with open(path) as f:
                d = json.load(f)
            memo[1] = d if isinstance(d, dict) else {}
            memo[0] = stamp
        return memo[1]
    except (OSError, ValueError):
        return {}


def settings():
    d = _load(_CFG, CONFIG).get("own_key")
    return d if isinstance(d, dict) else {}


def uzorak():
    """The part of the new graduations whose price is followed (config "own_key" uzorak, 0.10 = about one in ten); 1.0,
    every one, when it is not set or makes no sense. All of them are counted either way (longtail/vlastiti.py)."""
    v = settings().get("uzorak")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1 else 1.0


def own_from():
    """The unix time of the change, or None when it is switched off ("never"). An unreadable value counts as the
    built-in date: a typing error must not keep the old key in use."""
    v = (os.environ.get("LONGTAIL_OWN_FROM") or "").strip() or str(settings().get("from") or OWN_FROM)
    if v.lower() == "never":
        return None
    for x in (v, OWN_FROM):
        try:
            d = datetime.fromisoformat(x.replace("Z", "+00:00"))
            return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
        except ValueError:
            continue
    return None


def _hack():
    return (os.environ.get("LONGTAIL_CG_KEY") or "").strip()


def _own():
    return (os.environ.get("COINGECKO_API_KEY") or "").strip()


def _file():
    from longtail import store
    return os.path.join(os.path.dirname(store.path()), "kljuc.json")


def _print(key):
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def refused():
    """The time CoinGecko refused the hackathon key that is set now, or None."""
    if not _hack():
        return None
    try:
        d = _load(_REF, _file())
    except OSError:
        return None
    return d.get("refused_ts") if d.get("key") == _print(_hack()) else None


def note_refused(now=None):
    """Remember that the hackathon key set now was refused. True when it is noted (in memory at least)."""
    d = {"refused_ts": int(now or time.time()), "key": _print(_hack())}
    try:
        p = _file()
        with open(p + ".tmp", "w") as f:
            json.dump(d, f)
        os.replace(p + ".tmp", p)
        return True
    except OSError as e:
        print(f"longtail key: the refusal could not be written down ({e})", flush=True)
        return False


def past(now=None):
    """True once the hackathon key may no longer be used, by the date."""
    t = own_from()
    return t is not None and (now if now is not None else time.time()) >= t


def pick(now=None):
    """(kind, key, why): kind HACK, OWN or NONE; why = date | missing | refused | chosen ("" for HACK)."""
    own, hack = _own(), _hack()
    if os.environ.get("LONGTAIL_USE_MAIN_KEY") == "1" and own and not hack:
        return OWN, own, "chosen"
    why = "date" if past(now) else "missing" if not hack else "refused" if refused() else ""
    if not why:
        return HACK, hack, ""
    if why == "missing" and own_from() is None:     # the date is switched off: a clone without this tracker's keys
        return NONE, "", why
    return (OWN, own, why) if own else (NONE, "", why)


def hackathon_key(now=None):
    """The hackathon key when it may still be used, else ""."""
    kind, key, _why = pick(now)
    return key if kind == HACK else ""


def is_own(now=None):
    return pick(now)[0] == OWN
