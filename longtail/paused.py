"""What the hackathon collection no longer fills, and the bookkeeping that keeps the freed calls from being spent
elsewhere.

Owner, 8.12.2026 (the disk was filling: longtail_data/ grew 807 MB in under ten hours on 7.12.): "Skupljaj samo ono što
stranice čitaju". No page, report or job reads the tables below, so their writers are off unless longtail/config.json
turns one back on ("collect": {"<switch>": true}). Nothing is deleted: the rows collected so far stay readable.

  switch        stops                                              what it was
  seconds       survival.db seconds                                1 call per graduation (1-second candles, 15 min)
  holders       survival.db holders                                1 call per graduation (holder counts)
  trending      survival.db trending                               2 calls every 10 minutes (trending pools)
  early_trades  survival.db early_trades                           no call of its own: every trade of the first 30
                                                                   minutes, kept next to the sniper summary. The
                                                                   summary (survival.db snipers, read by the public
                                                                   page and the token card) is computed as before.
                                                                   10.12. (Helius plan, Faza 0): a read that reached
                                                                   back to the graduation still keeps the first buy of
                                                                   its first 10 buyers (deep._gecko_first_buyers).
  top_traders   insajderi.db i2_cg_pnl, i2_cg_tok, i2_cg_wallet    1 call per candidate token (top-trader PnL) and the
                                                                   6-hourly aggregate built from it
  liq           survival.db liq                                    never collected (deep.liq has no caller); the
                                                                   switch keeps it that way

Still collected exactly as before, because a live page reads them: pools, obs, candles, calls, kv, early (the page
counts it) and snipers. The trades around a midcap pump (insajderi.db i2_trades) come from Helius since 23.12.2026
(insajderi/chain.py); the CoinGecko read of them has its own flag, "cg_pump_trades", off.

The calls that are not made must not be spent on something else (owner: no new cost, do not raise other collection).
The pacing in longtail/jobs.py hands every unused call to another job by itself (an idle job's share, and a day under
target raises the next days' targets), so a read that is off is still walked: the pool or token is noted in
paused_seen (it is not due again) and one call is added to paused_calls for the job that would have paid for it.
jobs.Budget counts those as spent. Every other job therefore gets the allowance it would have had, no more.
"""
import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "longtail", "config.json")
SINCE = "2026-12-08"

# switch -> (database file, tables its writer filled, was it collected before the pause, label for the owner's report)
SWITCHES = {
    "seconds": ("survival.db", ("seconds",), True, "sekundne svijeće prvih 15 minuta"),
    "holders": ("survival.db", ("holders",), True, "broj holdera po bondanju"),
    "trending": ("survival.db", ("trending",), True, "trending poolovi"),
    "early_trades": ("survival.db", ("early_trades",), True, "pojedinačni tradeovi prvih 30 minuta"),
    "top_traders": ("insajderi.db", ("i2_cg_pnl", "i2_cg_tok", "i2_cg_wallet"), True, "profit top tradera po tokenu"),
    "liq": ("survival.db", ("liq",), False, "događaji likvidnosti"),
}
# 8.12. (Graduation Survival 2): the jobs of the "lt2" slot in longtail/jobs.py have a switch of their own in the same
# "collect" block. They are not paused reads: a job that is off is simply idle (nothing is noted or counted as not
# made, and its share of the calls goes back to the other jobs), so they are not in SWITCHES, tables() or the morning
# line. Like every switch here, only a JSON true turns one on, and a missing file means off.
LT2 = {
    "life": "day candles after day 7 (tables daily, life)",
    "crash": "the rug flag from the minute candles of the first 6 h, re-read for older graduations (table crash)",
    "creator": "the token's creator (pump.fun curve by Solana RPC, then CoinGecko's token info) and the wallet check "
               "(tables creators, wallet_kind)",
    "capture": "what CoinGecko's list still returns for the hours we watched (table capture)",
    "cohort": "the on-chain sample of older days (longtail/kohorta.py, when that module is there)",
    "dumpers": "trades around a rug for pools without stored early trades (not built yet)",
    "sellers": "who sold right before a rug, from the stored early trades, 01-06 CET only (tables crash_sellers, "
               "seller_stats; no CoinGecko call, so it is not part of the slot)",
}
DEFAULT = {"paused_since": SINCE, "collect": {name: False for name in (*SWITCHES, *LT2)}}
_CFG = {"t": None, "cfg": None, "fixed": None}
_WARNED = set()


def use(cfg=None):
    """Answer from this dict instead of longtail/config.json (tests; None: back to the file)."""
    _CFG.update(t=None, cfg=None, fixed=cfg)


def _load():
    """longtail/config.json as a dict, re-read at most once a minute. A missing or broken file is {}: everything
    off."""
    if _CFG["fixed"] is not None:
        return _CFG["fixed"]
    now = time.monotonic()
    if _CFG["cfg"] is not None and _CFG["t"] is not None and now - _CFG["t"] < 60:
        return _CFG["cfg"]
    try:
        with open(PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            cfg = {}
    except (OSError, ValueError):
        cfg = {}
    _CFG.update(t=now, cfg=cfg)
    return cfg


def config(cfg=None):
    """DEFAULT with longtail/config.json on top (or the given dict). Only a JSON true turns a switch on."""
    cfg = _load() if cfg is None else cfg
    raw = cfg.get("collect") if isinstance(cfg.get("collect"), dict) else {}
    since = cfg.get("paused_since")
    return {"paused_since": since if isinstance(since, str) and since else DEFAULT["paused_since"],
            "collect": {name: raw.get(name) is True for name in DEFAULT["collect"]}}


def on(name, cfg=None):
    """True when the table(s) behind this switch are collected. Off by default and for an unknown name; never
    raises."""
    try:
        return config(cfg)["collect"].get(name) is True
    except Exception:  # noqa: BLE001  the collector must not stop on a config problem; off is the owner's decision
        return False


def flag(name, cfg=None):
    """A top-level true / false of longtail/config.json outside "collect" (e.g. "lt2_in_collector"). Only a JSON true
    is True; a missing key, another value or a broken file is False. Never raises."""
    try:
        return (_load() if cfg is None else cfg).get(name) is True
    except Exception:  # noqa: BLE001
        return False


def tables(cfg=None):
    """{(database file, table)} that are not filled right now (for the morning report's freshness list)."""
    c = config(cfg)["collect"]
    return {(db, t) for name, (db, tabs, _was, _label) in SWITCHES.items() if not c[name] for t in tabs}


# ---------- the ledger of calls not made, and the note of what was passed over ----------------------------------------

def _day(now=None):
    return time.strftime("%Y-%m-%d", time.gmtime(now if now is not None else time.time()))


def _warn(what, e):
    if what not in _WARNED:   # once per process: the loop calls this every few seconds
        _WARNED.add(what)
        print(f"longtail paused: {what}: {type(e).__name__}: {e}"[:200], flush=True)


def note(con, job, kind, n=1, now=None):
    """n calls the job did not make because `kind` is off. Never raises: bookkeeping must not stop the collection."""
    if n <= 0:
        return
    try:
        con.execute("INSERT INTO paused_calls VALUES (?,?,?,?) ON CONFLICT(day, job, kind) DO UPDATE SET "
                    "n = n + excluded.n", (_day(now), job, kind, int(n)))
    except sqlite3.Error as e:
        _warn("note", e)


def skip(con, job, kind, ident, now=None):
    """One read passed over: `ident` (a pool or a token) is noted, so it is not due again, and one call is counted
    as not made for `job`. True when both were written. On a database error nothing is counted and it returns False
    (never raises): a call is counted only for a pool that can no longer come up again."""
    try:
        con.execute("INSERT OR REPLACE INTO paused_seen VALUES (?,?,?)",
                    (kind, ident, int(now if now is not None else time.time())))
        con.execute("INSERT INTO paused_calls VALUES (?,?,?,1) ON CONFLICT(day, job, kind) DO UPDATE SET n = n + 1",
                    (_day(now), job, kind))
        return True
    except sqlite3.Error as e:
        _warn("skip", e)
        return False


def seen(con, kind):
    """{id: ts of the last time it was passed over}."""
    try:
        return {r[0]: r[1] for r in con.execute("SELECT id, ts FROM paused_seen WHERE kind=?", (kind,))}
    except sqlite3.Error as e:
        _warn("seen", e)
        return {}


def not_made(con, day=None, job=None, month=None, before=None):
    """Calls not made: on `day` (YYYY-MM-DD), or in `month` (YYYY-MM) before the day `before`; one job or all."""
    sql, args = "SELECT SUM(n) FROM paused_calls WHERE 1=1", []
    if day is not None:
        sql, args = sql + " AND day=?", args + [day]
    if month is not None:
        sql, args = sql + " AND day LIKE ?", args + [month + "%"]
    if before is not None:
        sql, args = sql + " AND day<?", args + [before]
    if job is not None:
        sql, args = sql + " AND job=?", args + [job]
    try:
        r = con.execute(sql, args).fetchone()
        return int((r[0] if r else 0) or 0)
    except sqlite3.Error as e:
        _warn("not_made", e)
        return 0


# ---------- one line for the morning report and the health log --------------------------------------------------------

def _db():
    """The tracker's database without creating anything (the same rule as store.path)."""
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    return os.path.join(base, "survival.db")


def _date_hr(iso):
    try:
        y, m, d = (int(x) for x in iso.split("-"))
        return f"{d}.{m}.{y}."
    except (ValueError, AttributeError):
        return str(iso)


def status(now=None, cfg=None, db=None):
    """{"since": "8.12.2026.", "labels": [...], "names": [...], "not_made": calls not made yesterday (UTC) or None}
    for what was being collected and is off now; None when nothing is paused."""
    c = config(cfg)
    names = [n for n, (_db_, _t, was, _l) in SWITCHES.items() if was and not c["collect"][n]]
    if not names:
        return None
    out = {"since": _date_hr(c["paused_since"]), "names": names, "labels": [SWITCHES[n][3] for n in names],
           "not_made": None}
    path = db or _db()
    try:
        if os.path.exists(path) and os.path.getsize(path):
            con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
            try:
                y = _day((now if now is not None else time.time()) - 86400)
                r = con.execute("SELECT SUM(n) FROM paused_calls WHERE day=?", (y,)).fetchone()
                out["not_made"] = int((r[0] if r else 0) or 0)
            finally:
                con.close()
    except (sqlite3.Error, OSError):
        pass   # an older database without the ledger, or none: the line without the number
    return out


def line(now=None, cfg=None, db=None):
    """One Croatian sentence for the owner: what is paused on purpose and since when ("" when nothing is)."""
    s = status(now, cfg, db)
    if not s:
        return ""
    txt = (f"Long Tail: namjerno pauzirano od {s['since']} (odluka vlasnika, skuplja se samo ono što stranice čitaju): "
           + ", ".join(s["labels"]) + ". Dosad skupljeno ostaje u bazi.")
    if s["not_made"] is not None:
        n = f"{s['not_made']:,}".replace(",", ".")
        txt += f" Jučer zbog toga nije napravljeno {n} poziva i nisu potrošeni drugdje."
    return txt
