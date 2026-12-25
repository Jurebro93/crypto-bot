"""Apify actors behind one budget guard.

Every run goes through `run()`: it refuses when today's spend for that source is over its daily budget
(hype/apify.json) or the account is near its monthly cap, records the real cost Apify reports, and caches
results per source so a fast `watch` loop does not pay twice.
"""
import json
import os
import socket
import sqlite3
import time
import urllib.parse
import urllib.request

API = "https://api.apify.com/v2"
CONFIG = os.path.join(os.path.dirname(__file__), "apify.json")
DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hype.db")


class BudgetExceeded(Exception):
    pass


class Visi(RuntimeError):
    """25.12.: the run did not end in its time (it was stopped, by the platform or by us) and brought no row."""


U_TIJEKU = ("READY", "RUNNING", "ABORTING", "TIMING-OUT")   # the platform may still add rows and cost
PREKINUT = U_TIJEKU + ("ABORTED", "TIMED-OUT")


def enabled():
    return bool(os.environ.get("APIFY_TOKEN"))


def config():
    with open(CONFIG) as f:
        cfg = json.load(f)
    from kol import xizvor   # 25.12.: the budgets of the new X reader, only while its switch is on
    return xizvor.u_apify(cfg)


def _api(path, body=None, params=None, timeout=60):
    url = f"{API}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    data = json.dumps(body).encode() if body is not None else None
    # 25.12.: the key goes in the header, so it can never end up in a log with the address
    req = urllib.request.Request(url, data, {"Authorization": "Bearer " + os.environ["APIFY_TOKEN"],
                                             **({"Content-Type": "application/json"} if data else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _db():
    con = sqlite3.connect(DB, timeout=60)
    con.execute("""CREATE TABLE IF NOT EXISTS apify_runs (
        ts INTEGER, source TEXT, actor TEXT, run_id TEXT, items INTEGER, cost_usd REAL, status TEXT)""")
    con.execute("CREATE TABLE IF NOT EXISTS apify_cache (key TEXT PRIMARY KEY, ts INTEGER, items TEXT)")
    return con


def spent(source=None, since=None):
    since = since or time.time() - 86400
    con = _db()
    sql, args = "SELECT COALESCE(SUM(cost_usd), 0) FROM apify_runs WHERE ts >= ?", [since]
    if source:
        sql, args = sql + " AND source = ?", args + [source]
    v = con.execute(sql, args).fetchone()[0]
    con.close()
    return v


_month = {"ts": 0, "usage": 0.0, "cap": 0.0, "end": 0}


def _cycle_end(d):
    try:
        import datetime as dt
        s = ((d.get("monthlyUsageCycle") or {}).get("endAt") or "").replace("Z", "+00:00")
        return int(dt.datetime.fromisoformat(s).timestamp()) if s else 0
    except ValueError:
        return 0


def monthly():
    """(used_usd, cap_usd) for the account this billing cycle, cached 10 min."""
    if time.time() - _month["ts"] > 600:
        d = _api("/users/me/limits")["data"]
        _month.update(ts=time.time(), usage=d["current"].get("monthlyUsageUsd") or 0,
                      cap=d["limits"].get("maxMonthlyUsageUsd") or 0, end=_cycle_end(d))
    return _month["usage"], _month["cap"]


def pace_factor(cfg=None, used=None, cap=None, end=None, now=None):
    """Share (0-1) of the normal daily budget the throttled sources may use today, so the money left lasts until
    the cycle resets: (cap - reserve - used) / days left, against the sum of all daily budgets. 1 = no throttle."""
    cfg = cfg or config()
    if used is None:
        used, cap = monthly()
        end = _month["end"]
    now = now or time.time()
    if not cap or not end or end <= now:
        return 1.0
    allowed = max(0.0, cap - cfg.get("monthly_reserve_usd", 3) - used) / max(0.5, (end - now) / 86400)
    planned = sum(cfg["daily_usd"].values()) or 1
    return max(0.0, min(1.0, allowed / planned))


def off(source, cfg=None):
    """11.11.: why a source is switched off in hype/apify.json "ugaseno" (None = it runs). Reversible: delete the line."""
    try:
        return ((cfg or config()).get("ugaseno") or {}).get(source)
    except (OSError, ValueError):
        return None


def status_line(cfg=None):
    """One line for the start of the server log: which Apify sources are off and why, and which stay on and why."""
    cfg = cfg or config()
    off_ = cfg.get("ugaseno") or {}
    kept = cfg.get("zadrzano") or {}
    parts = [f"ugašeno {k}: {v}" for k, v in off_.items()] + [f"ostaje {k}: {v}" for k, v in kept.items()]
    return "apify: " + (" | ".join(parts) if parts else "svi izvori po dnevnim budžetima (hype/apify.json)")


def check(source, x_usd=0.005):
    """x_usd: the most this run can cost, for the room under the X budget."""
    cfg = config()
    why = off(source, cfg)
    if why:
        raise BudgetExceeded(f"{source}: ugašeno u hype/apify.json ({why[:80]})")
    budget = cfg["daily_usd"].get(source, 0)
    if spent(source) >= budget:
        raise BudgetExceeded(f"{source}: dnevni budžet ${budget} potrošen")
    try:   # 27.11. (vlasnik): the X actors are under the X budget too (usage/xbudzet: 5 $ a day, 100 $ a month)
        from usage import xbudzet
        xcat = xbudzet.APIFY_X.get(source)
        # kol_monitor is billed by the hours it ran and its STOP goes through here too: booked, never blocked
        if xcat and source != "kol_monitor" and not xbudzet.room(xcat, x_usd):
            raise BudgetExceeded(f"{source}: X budžet ({xcat}) za danas potrošen")
    except ImportError:
        pass
    used, cap = monthly()
    if cap and used >= cap - cfg.get("monthly_reserve_usd", 3):
        raise BudgetExceeded(f"Apify račun: ${used:.2f} od ${cap:.0f} ovaj mjesec, čuvam rezervu")
    # automatic brake: when the month's money would not last at the normal daily budgets, the costly scanner checks
    # (X buzz, trends, pump.fun boards, GMGN) get a smaller daily budget; KOL tracking (and with it the KOL test) keeps its own
    if source not in cfg.get("bez_kocnice", []):
        k = pace_factor(cfg, used, cap, _month["end"])
        if k < 1 and spent(source) >= budget * k:
            raise BudgetExceeded(f"{source}: kočnica tempa, danas smije {k:.0%} dnevnog budžeta da novac potraje do kraja ciklusa")


def _knjizi(source, actor, run_id, n, cost, status, cached=None):
    """One run without a reservation in the books: apify_runs, the usage meter and the X budget. cached: (key, items)."""
    con = _db()
    con.execute("INSERT INTO apify_runs VALUES (?,?,?,?,?,?,?)",
                (int(time.time()), source, actor, run_id, n, cost, status))
    con.commit()
    con.close()
    if cached:
        _spremi(*cached)
    _broji(source, cost)


def _spremi(key, items):
    from ops import disk
    if not disk.low("sirovi Apify odgovor"):   # raw answer only; spend (apify_runs) is always recorded
        con = _db()
        con.execute("INSERT OR REPLACE INTO apify_cache VALUES (?,?,?)", (key, int(time.time()), json.dumps(items)))
        con.commit()
        con.close()


def _broji(source, cost, now=None, calls=1):
    try:
        from usage import meter
        meter.record("apify", source, cost, calls=calls)
    except ImportError:
        pass
    try:   # 27.11.: X actors booked to the X budget
        from usage import xbudzet
        if source in xbudzet.APIFY_X:
            xbudzet.book(xbudzet.APIFY_X[source], cost, now, f"apify_{source}", calls)
    except Exception:  # noqa: BLE001
        pass


def _rezerviraj(source, actor, usd, now):
    """25.12.: the row of a run with its highest price, written BEFORE the run goes out: a process that dies in the middle
    (deploy, memory, timeout) leaves it standing in full. The check and the record are one transaction on this file, and
    one on the X ledger, so two processes cannot both use the same remaining money. Returns the row's id."""
    cap = float(config()["daily_usd"].get(source, 0))
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        s = con.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM apify_runs WHERE ts >= ? AND source = ?",
                        (now - 86400, source)).fetchone()[0]
        if s + usd > cap + 1e-9:
            raise BudgetExceeded(f"{source}: u dnevnom budžetu ${cap} nema mjesta za još jedan pokret")
        from usage import xbudzet
        if source in xbudzet.APIFY_X:
            try:
                xbudzet.rezerviraj(xbudzet.APIFY_X[source], usd, now, f"apify_{source}")
            except xbudzet.Cap as e:
                raise BudgetExceeded(str(e)) from None
        rid = con.execute("INSERT INTO apify_runs VALUES (?,?,?,?,?,?,?)",
                          (int(now), source, actor, "", 0, usd, "POKRENUTO")).lastrowid
        con.commit()
    except sqlite3.Error as e:   # no record = no run; the books are busy, the source is not at fault
        raise BudgetExceeded(f"{source}: knjiga troška nije dostupna ({type(e).__name__})") from None
    finally:
        con.close()
    try:
        from usage import meter
        meter.record("apify", source, usd)
    except ImportError:
        pass
    return rid


def _zapisi(rid, run_id):
    """The run's id as soon as it is known: doknjizi can then correct the amount even if this process dies."""
    try:
        con = _db()
        try:
            con.execute("UPDATE apify_runs SET run_id = ? WHERE rowid = ?", (run_id, rid))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"apify: broj pokreta nije upisan ({type(e).__name__})", flush=True)


def _poravnaj(rid, source, run_id, n, cost, status, bilo, ts):
    """The reservation `bilo` becomes the real cost; the difference goes back on the day it was reserved. When the file
    cannot be written the reservation stays: booked too much, never too little."""
    try:
        con = _db()
        try:
            con.execute("UPDATE apify_runs SET run_id = ?, items = ?, cost_usd = ?, status = ? WHERE rowid = ?",
                        (run_id, n, cost, status, rid))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"apify: stvarni trošak nije upisan, ostaje najveći ({type(e).__name__})", flush=True)
        return
    _broji(source, cost - bilo, ts, 0)


def _odbijen(e):
    """Surely no run was started: a clear refusal (4xx), or the request never reached the platform. After anything else
    (5xx, a broken connection, a timeout) it may run."""
    c = getattr(e, "code", None)
    if c is not None:
        return 400 <= c < 500 and c != 408
    r = getattr(e, "reason", None)
    return isinstance(r if isinstance(r, Exception) else e, (ConnectionRefusedError, socket.gaierror))


def _ponovi(path, body=None, params=None):
    """A free request about a run that is already paid for (its state, its rows): three tries, so that one network error
    does not throw the run away. A clear refusal is not repeated."""
    for k in range(3):
        try:
            return _api(path, body, params=params)
        except Exception as e:  # noqa: BLE001 - the last one goes up
            c = getattr(e, "code", None)
            if k == 2 or (c is not None and 400 <= c < 500 and c not in (408, 429)):
                raise
            time.sleep(2 + 3 * k)


def doknjizi(sources, now=None, limit=20):
    """25.12. (kol/xizvor): the platform's own amount of a run is complete only some time after it. Every run of these
    sources is looked at once more, an hour later (one free request): what it cost above our booking is added on the day
    of the run; a run we lost sight of (booked with its highest price) gets the real amount, also when that is lower.
    Never raises. Returns the USD added (negative: given back)."""
    now = now or time.time()
    dodano = 0.0
    try:
        con = _db()
        try:
            con.execute("CREATE TABLE IF NOT EXISTS apify_doknjizeno (run_id TEXT PRIMARY KEY, ts INTEGER)")
            rows = con.execute(
                f"SELECT run_id, source, ts, cost_usd, status FROM apify_runs WHERE source IN "
                f"({','.join('?' * len(sources))}) AND ts BETWEEN ? AND ? AND run_id != '' AND run_id NOT IN "
                "(SELECT run_id FROM apify_doknjizeno) LIMIT ?",
                (*sources, int(now - 2 * 86400), int(now - 3600), int(limit))).fetchall()
            con.commit()
            for run_id, source, ts, cost, status in rows:
                r = _api(f"/actor-runs/{run_id}")["data"]
                if r.get("status") in U_TIJEKU:
                    continue
                pravi, izgubljen = float(r.get("usageTotalUsd") or 0), status in ("POKRENUTO", "NEPOZNATO")
                raz = pravi - float(cost or 0)
                if raz < 0 and not (izgubljen and pravi > 0):   # an amount of 0 says nothing: ours stays
                    raz = 0.0
                # the mark goes in first, in the same transaction: of two processes that look at one run only one corrects it
                if not con.execute("INSERT OR IGNORE INTO apify_doknjizeno VALUES (?,?)", (run_id, int(now))).rowcount:
                    con.commit()
                    continue
                if abs(raz) > 1e-6:
                    con.execute("UPDATE apify_runs SET cost_usd = cost_usd + ? WHERE run_id = ?", (raz, run_id))
                con.commit()
                if abs(raz) > 1e-6:
                    dodano += raz
                    _broji(source, raz, ts, 0)
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001 - the next reading tries again
        print(f"apify: naknadna provjera troška nije uspjela ({type(e).__name__})", flush=True)
    return dodano


OK_ROK = 10


def _novi_citac():
    from kol import xizvor
    return xizvor.ukljuceno()


def _prekini(r):
    """Aborts OUR run and waits a little for its end, so that no row is paid for after we have read them. Never raises:
    the rows it already has are worth reading even when the abort did not get through (the platform's own timeout ends it)."""
    try:
        r = _ponovi(f"/actor-runs/{r['id']}/abort", {})["data"]
        for _k in range(4):
            if r["status"] not in U_TIJEKU:
                break
            time.sleep(3)
            r = _ponovi(f"/actor-runs/{r['id']}")["data"]
    except Exception as e:  # noqa: BLE001
        print(f"apify: prekid pokreta nije potvrđen ({type(e).__name__})", flush=True)
    return r


def run(source, actor, actor_input, cache_secs=0, max_usd=None, wait=60, max_wait=180, units=None, unit=None,
        cache=True, info=None, rok=None):
    """Dataset items of one actor run, or the cached items of an identical call within cache_secs.
    units: how many priced events the run charges when that is not one per result (monitor hours).
    25.12. (kol/xizvor): max_usd = the most the run may cost: it must fit the budgets before the run, the platform gets
    it as the run's own limit, and it is booked before the run and replaced by the real cost after it. unit = the price of one result; cache=False
    keeps no raw answer; info (a dict) gets the run's status, id and booked cost.
    rok: the hard limit of the run in seconds (a tool that hangs as "busy"): the platform stops the run itself at that
    time, and OK_ROK s later, measured from our start, we abort it (this run only, by its id). The rows it had by then
    come back (info["status"] is not SUCCEEDED) and are paid once; without a row it raises Visi."""
    key = f"{source}:{actor}:{json.dumps(actor_input, sort_keys=True)}"
    con = _db()
    hit = con.execute("SELECT ts, items FROM apify_cache WHERE key = ?", (key,)).fetchone()
    con.close()
    if hit and time.time() - hit[0] < cache_secs:
        return json.loads(hit[1])
    cfg = config()
    unit = cfg.get("unit_usd", {}).get(source, 0) if unit is None else unit
    larger = bool(max_usd) or source in (cfg.get("trosak_veci") or ())
    if larger and not max_usd and actor_input.get("maxItems") and _novi_citac():
        # with the new reader on they share its 1 $ a day: this price is reserved too, else both could take the last cents
        max_usd = round(unit * (int(actor_input["maxItems"]) + 1), 6)
    # 25.12.: kol_stars is asked for room with the most it can cost (the posts it may return x the price of one)
    check(source, max(0.005, max_usd or 0, unit * int(actor_input.get("maxItems") or 0)) if larger else 0.005)
    params = {"waitForFinish": wait, **cfg.get("run_options", {}).get(source, {})}  # memory/timeout cap compute
    ts, rid = time.time(), None
    if rok:
        params.update(timeout=int(rok), waitForFinish=min(wait, int(rok)))
    if max_usd:
        params["maxTotalChargeUsd"] = max_usd
        rid = _rezerviraj(source, actor, max_usd, ts)
    run_id = ""
    try:
        r = _api(f"/acts/{actor.replace('/', '~')}/runs", actor_input, params, timeout=wait + 30)["data"]
        run_id = r["id"]
        if rid is not None:
            _zapisi(rid, run_id)
        deadline = ts + rok + OK_ROK if rok else time.time() + max_wait
        while r["status"] in ("READY", "RUNNING") + (("TIMING-OUT",) if rok else ()):  # waitForFinish caps at 60 s
            if time.time() > deadline:  # a slow actor must not stall the scan; keep what it saved so far
                r = _prekini(r) if rok else _ponovi(f"/actor-runs/{r['id']}/abort", {})["data"]
                break
            time.sleep(5)
            try:
                r = _ponovi(f"/actor-runs/{r['id']}")["data"]
            except Exception:  # noqa: BLE001 - a run with a hard limit is not left alone with its paid rows: asked again
                if not rok:    # until the limit, then stopped and read
                    raise
        items = _ponovi(f"/datasets/{r['defaultDatasetId']}/items", params={"clean": "true", "format": "json"})
    except Exception as e:
        if rid is not None:   # it runs (or may run) and we do not know its price: the reservation stays in full
            if not run_id and _odbijen(e):
                _poravnaj(rid, source, "", 0, 0.0, "ODBIJENO", max_usd, ts)
            else:
                _poravnaj(rid, source, run_id, 0, max_usd, "NEPOZNATO", max_usd, ts)
        raise
    # PPE charges are not in the run object; estimate from the per-result price, plus platform usage
    n = units if units is not None else 1 if source == "gmgn" else len(items)
    if larger:   # 25.12.: the reported amount already holds the price of the posts, or is still 0: booked once
        cost = max(r.get("usageTotalUsd") or 0, unit * n)
    else:
        cost = (r.get("usageTotalUsd") or 0) + unit * n
    if rok and rid is not None and r["status"] in U_TIJEKU:   # it could not be stopped for sure: its price is not known
        cost, r = max(cost, max_usd), dict(r, status="NEPOZNATO")   # yet, the most it can cost stays (doknjizi corrects it)
    if rid is None:
        _knjizi(source, actor, r["id"], len(items), cost, r["status"], (key, items) if cache else None)
    else:
        _poravnaj(rid, source, r["id"], len(items), cost, r["status"], max_usd, ts)
        if cache:
            _spremi(key, items)
    if info is not None:
        info.update(status=r["status"], id=r["id"], usd=cost)
    if rok and not items and r["status"] in PREKINUT + ("NEPOZNATO",):
        raise Visi(f"{actor}: {r['status']}")
    if r["status"] != "SUCCEEDED" and not items:
        raise RuntimeError(f"{actor}: {r['status']}")
    return items


if __name__ == "__main__":   # start.sh: python3 -m hype.apify (one line: what is off and why)
    print(status_line(), flush=True)
    from kol import xprekid
    xprekid.nakon_pokretanja()
