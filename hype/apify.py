"""Apify actors behind one budget guard.

Every run goes through `run()`: it refuses when today's spend for that source is over its daily budget
(hype/apify.json) or the account is near its monthly cap, records the real cost Apify reports, and caches
results per source so a fast `watch` loop does not pay twice.
"""
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.request

API = "https://api.apify.com/v2"
CONFIG = os.path.join(os.path.dirname(__file__), "apify.json")
DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hype.db")


class BudgetExceeded(Exception):
    pass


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
    """One run in the books: apify_runs, the usage meter and the X budget. cached: (key, items) of the raw answer."""
    con = _db()
    con.execute("INSERT INTO apify_runs VALUES (?,?,?,?,?,?,?)",
                (int(time.time()), source, actor, run_id, n, cost, status))
    from ops import disk
    if cached and not disk.low("sirovi Apify odgovor"):   # raw answer only; spend (apify_runs) is always recorded
        con.execute("INSERT OR REPLACE INTO apify_cache VALUES (?,?,?)", (cached[0], int(time.time()), json.dumps(cached[1])))
    con.commit()
    con.close()
    _broji(source, cost)


def _broji(source, cost, now=None, calls=1):
    try:
        from usage import meter
        meter.record("apify", source, cost)
    except ImportError:
        pass
    try:   # 27.11.: X actors booked to the X budget
        from usage import xbudzet
        if source in xbudzet.APIFY_X:
            xbudzet.book(xbudzet.APIFY_X[source], cost, now, f"apify_{source}", calls)
    except Exception:  # noqa: BLE001
        pass


def doknjizi(sources, now=None, limit=20):
    """25.12. (kol/xizvor): the platform's own amount of a run is complete only some time after it. Every run of these
    sources is looked at once more, an hour later (one free request), and what it cost above our booking is added on
    the day of the run. Never raises. Returns the USD added."""
    now = now or time.time()
    dodano = 0.0
    try:
        con = _db()
        try:
            con.execute("CREATE TABLE IF NOT EXISTS apify_doknjizeno (run_id TEXT PRIMARY KEY, ts INTEGER)")
            rows = con.execute(
                f"SELECT run_id, source, ts, cost_usd FROM apify_runs WHERE source IN ({','.join('?' * len(sources))}) "
                "AND ts BETWEEN ? AND ? AND run_id != '' AND run_id NOT IN (SELECT run_id FROM apify_doknjizeno) LIMIT ?",
                (*sources, int(now - 2 * 86400), int(now - 3600), int(limit))).fetchall()
            con.commit()
            for run_id, source, ts, cost in rows:
                r = _api(f"/actor-runs/{run_id}")["data"]
                if r.get("status") in ("READY", "RUNNING"):
                    continue
                vise = float(r.get("usageTotalUsd") or 0) - float(cost or 0)
                if vise > 1e-6:
                    con.execute("UPDATE apify_runs SET cost_usd = cost_usd + ? WHERE run_id = ?", (vise, run_id))
                con.execute("INSERT OR IGNORE INTO apify_doknjizeno VALUES (?,?)", (run_id, int(now)))
                con.commit()
                if vise > 1e-6:
                    dodano += vise
                    _broji(source, vise, ts, 0)
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001 - the next reading tries again
        print(f"apify: naknadna provjera troška nije uspjela ({type(e).__name__})", flush=True)
    return dodano


def _istek(e):
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


def run(source, actor, actor_input, cache_secs=0, max_usd=None, wait=60, max_wait=180, units=None, unit=None,
        cache=True, info=None):
    """Dataset items of one actor run, or the cached items of an identical call within cache_secs.
    units: how many priced events the run charges when that is not one per result (monitor hours).
    25.12. (kol/xizvor): max_usd = the most the run may cost: it must fit the budgets before the run, the platform gets
    it as the run's own limit, and a run we lost sight of is booked with it. unit = the price of one result; cache=False
    keeps no raw answer; info (a dict) gets the run's status, id and booked cost."""
    key = f"{source}:{actor}:{json.dumps(actor_input, sort_keys=True)}"
    con = _db()
    hit = con.execute("SELECT ts, items FROM apify_cache WHERE key = ?", (key,)).fetchone()
    con.close()
    if hit and time.time() - hit[0] < cache_secs:
        return json.loads(hit[1])
    cfg = config()
    unit = cfg.get("unit_usd", {}).get(source, 0) if unit is None else unit
    larger = bool(max_usd) or source in (cfg.get("trosak_veci") or ())
    # 25.12.: kol_stars is asked for room with the most it can cost (the posts it may return x the price of one)
    check(source, max(0.005, max_usd or 0, unit * int(actor_input.get("maxItems") or 0)) if larger else 0.005)
    params = {"waitForFinish": wait, **cfg.get("run_options", {}).get(source, {})}  # memory/timeout cap compute
    if max_usd:
        params["maxTotalChargeUsd"] = max_usd
    run_id = ""
    try:
        r = _api(f"/acts/{actor.replace('/', '~')}/runs", actor_input, params, timeout=wait + 30)["data"]
        run_id = r["id"]
        deadline = time.time() + max_wait
        while r["status"] in ("READY", "RUNNING"):  # waitForFinish caps at 60 s on some plans
            if time.time() > deadline:  # a slow actor must not stall the scan; keep what it saved so far
                r = _api(f"/actor-runs/{r['id']}/abort", {})["data"]
                break
            time.sleep(5)
            r = _api(f"/actor-runs/{r['id']}")["data"]
        items = _api(f"/datasets/{r['defaultDatasetId']}/items", params={"clean": "true", "format": "json"})
    except Exception as e:
        if max_usd and (run_id or _istek(e)):   # it runs (or may run) and we do not know its price: booked in full
            _knjizi(source, actor, run_id, 0, max_usd, "NEPOZNATO")
        raise
    # PPE charges are not in the run object; estimate from the per-result price, plus platform usage
    n = units if units is not None else 1 if source == "gmgn" else len(items)
    if larger:   # 25.12.: the reported amount already holds the price of the posts, or is still 0: booked once
        cost = max(r.get("usageTotalUsd") or 0, unit * n)
    else:
        cost = (r.get("usageTotalUsd") or 0) + unit * n
    _knjizi(source, actor, r["id"], len(items), cost, r["status"], (key, items) if cache else None)
    if info is not None:
        info.update(status=r["status"], id=r["id"], usd=cost)
    if r["status"] != "SUCCEEDED" and not items:
        raise RuntimeError(f"{actor}: {r['status']}")
    return items


if __name__ == "__main__":   # start.sh: python3 -m hype.apify (one line: what is off and why)
    print(status_line(), flush=True)
    from kol import xprekid
    xprekid.nakon_pokretanja()
