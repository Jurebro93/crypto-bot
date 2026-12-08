"""The one door to Claude (Anthropic) for every job, with a circuit breaker (8.12.2026., revizija 7.12., render-2).

From 1.12. every Claude call answered 401 (the key was rejected) and the jobs kept asking: about 440 failed calls a
day (the council ~192, the influencers' profile check ~250, each of those after paid X reads). Now:

  * a call that ends with an authentication failure (HTTP 401) opens the breaker: for PAUSE_H hours (6; env
    ANTHROPIC_PAUSE_H) no job calls Claude. A guarded client raises Pauzirano at once, without the network;
  * after the pause one call is let through as a try: rejected again -> another pause; answered -> the breaker closes
    by itself and every job goes on;
  * a start of the service lets the first call through at once (start.sh: python3 -m ops.anthropic_api start), because
    a new key arrives only with a restart; the date of the first rejection is kept until a call succeeds;
  * ops/health prints one line while it is open: "zdravlje: Anthropic ključ odbijen od <datum>; vijeće pauzirano".

About 440 failed calls a day become at most 24 / PAUSE_H = 4 tries a day (plus one per start of the service).

The key itself is not touched here: the SDK reads it from the environment exactly as before, and nothing of it is
read, stored or logged by this module. The state is one small JSON file in the data directory, shared by all processes:
{"since": first rejection, "last": newest rejection, "until": no call before this, "n": rejected calls}. A file that
cannot be read or written means "not paused" (the calls go on as they did before this module). Other errors (429, 5xx,
a timeout, a 400) neither open nor close the breaker.

Callers:  client = anthropic_api.guard(<the SDK's Anthropic client>)   everything under it (messages.create,
          beta.messages.create, messages.batches.*) goes through the breaker
          anthropic_api.paused()   seconds the pause still lasts (0 = calls go): a job asks before it starts work
          that only Claude can finish (the paid X reads of a profile check)

  python3 -m ops.anthropic_api status    the health line, or that the key is not rejected
  python3 -m ops.anthropic_api start     start.sh: the first call after a start is a try
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = None   # tests set a path; else <data directory>/anthropic_prekid.json
_PLAIN = (str, bytes, int, float, bool, type(None), dict, list, tuple)


class Pauzirano(RuntimeError):
    """The call was not made: the key was rejected and the pause still lasts."""


def pause_s():
    try:
        return max(0.0, float(os.environ.get("ANTHROPIC_PAUSE_H") or 6)) * 3600
    except ValueError:
        return 6 * 3600.0


def _path():
    return STATE or os.path.join(os.environ.get("DATA_DIR") or HERE, "anthropic_prekid.json")


def state():
    """{"since", "last", "until", "n"} while the key counts as rejected, else {}."""
    try:
        with open(_path(), encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) and s.get("since") else {}
    except (OSError, ValueError):
        return {}


def _write(s):
    p = _path()
    tmp = f"{p}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f)
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def _dt(ts):
    tm = time.gmtime(ts)
    return f"{tm.tm_mday}.{tm.tm_mon}.{tm.tm_year}. {tm.tm_hour:02d}:{tm.tm_min:02d} UTC"


def paused(now=None):
    """Seconds the pause still lasts; 0 = calls go (never rejected, or the pause is over and the next call is a try)."""
    s = state()
    if not s:
        return 0
    return max(0, int(float(s.get("until") or 0) - (now or time.time())))


def is_auth(e):
    """An authentication failure: the SDK's AuthenticationError / HTTP 401."""
    return getattr(e, "status_code", None) == 401 or type(e).__name__ == "AuthenticationError"


def failed(e, now=None, log=print):
    """A call ended with exception e. An authentication failure opens (or extends) the pause; True when it did."""
    if not is_auth(e):
        return False
    now = int(now or time.time())
    old = state()
    s = {"since": int(old.get("since") or now), "last": now, "until": now + int(pause_s()),
         "n": int(old.get("n") or 0) + 1}
    if _write(s) and log:
        log(f"Claude: ključ odbijen (401) od {_dt(s['since'])}; pozivi stoje {pause_s() / 3600:g} h, zatim jedan "
            "pokušaj", flush=True)
    return True


def ok(now=None, log=print):
    """A call was answered: the breaker closes. True when it was open."""
    p = _path()
    if not os.path.exists(p):
        return False
    old = state()
    try:
        os.remove(p)
    except OSError:
        return False
    if old and log:
        log(f"Claude: ključ opet radi (bio odbijen od {_dt(old['since'])}); pozivi nastavljeni", flush=True)
    return bool(old)


def check(now=None):
    """Raises Pauzirano while the pause lasts."""
    left = paused(now)
    if left > 0:
        s = state()
        raise Pauzirano(f"Anthropic ključ odbijen od {_dt(s.get('since') or 0)}; pozivi stoje još "
                        f"{max(1, round(left / 60))} min")


def try_now(now=None, log=print):
    """A start of the service: the next call is a try at once (a new key arrives only with a restart). The date of
    the first rejection stays. True when there was a pause to end."""
    s = state()
    if not s or paused(now) <= 0:
        return False
    s["until"] = 0
    done = _write(s)
    if done and log:
        log(f"Claude: ključ je bio odbijen od {_dt(s['since'])}; nakon pokretanja prvi poziv je pokušaj", flush=True)
    return done


def health_line(now=None):
    """The one line of the health report while the key is rejected, else None."""
    s = state()
    if not s:
        return None
    left = paused(now)
    nxt = f"idući pokušaj oko {_dt(s['until'])[-9:]}" if left > 0 else "idući poziv je pokušaj"
    return (f"zdravlje: Anthropic ključ odbijen od {_dt(s['since'])}; vijeće pauzirano "
            f"(odbijenih poziva {int(s.get('n') or 0)}, {nxt})")


class _Guard:
    """An SDK object behind the breaker: every call anywhere under it first asks the breaker, then says how it ended.
    What a call returns is handed back as it is."""
    __slots__ = ("_o",)

    def __init__(self, o):
        object.__setattr__(self, "_o", o)

    def __getattr__(self, name):
        a = getattr(self._o, name)
        return a if isinstance(a, _PLAIN) else _Guard(a)

    def __call__(self, *args, **kw):
        check()
        try:
            r = self._o(*args, **kw)
        except Exception as e:  # noqa: BLE001 - looked at, then raised on as it was
            try:
                failed(e)
            except Exception:  # noqa: BLE001 - the caller gets the SDK's own error
                pass
            raise
        try:
            ok()
        except Exception:  # noqa: BLE001 - the answer matters more
            pass
        return r


def guard(client):
    """The SDK client behind the breaker (see the module text)."""
    return client if isinstance(client, _Guard) else _Guard(client)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    cmd = args[0] if args else "status"
    if cmd == "start":
        try_now()
        return 0
    print(health_line() or "Claude: ključ nije odbijen", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
