"""Free DexScreener collector for the Hackathon analysis (9.12., HK-ANALIZA; owner: "Imaš povijesne podatke, poveži").

Two reads, both on DexScreener's public API (no key, no cost), both into this module's own small database
(hkdex.db next to the tracker's survival.db; one writer per SQLite file, the tracker's database is only read):

  * snapshots of new graduations, about 30 min and 2 h after bonding (dex_snap): does the token have a DexScreener
    profile, its website / X / Telegram links, active boosts, and whether a paid order exists at that moment. These
    are collected from the day this module was deployed; before that nobody looked at those moments, so they are
    listed in the analysis under "collecting" and never used as a historical factor yet.
  * paid orders for the measured window (dex_orders): /orders/v1/solana/<token> answers with every PAST paid order
    (token profile, ads) and boost of a token, each with its payment time. That makes "a paid DexScreener order before
    the entry" a real point-in-time factor for graduations of past months. Each token is asked once (and once more
    after its first week when it was first read younger than that, so orders paid later are seen too); answers are
    kept, a failed read is tried again at most MAX_TRIES times.

Website, X and Telegram links seen today are "as seen today": they may have been added after the rise, so the
analysis never uses them as a before-entry factor.

Politeness: DexScreener allows 60 requests a minute for /orders and 300 for /tokens, per IP and shared with the bot's
other readers; this module asks at most one order every ORDER_GAP_S seconds (20 a minute) and stops a pass after
budget_s seconds. Everything is injectable (client, sleep, now) so the tests run without the network.
"""
import json
import os
import sqlite3
import time

CHAIN = "solana"
DB_NAME = "hkdex.db"
# (kind, from age s, to age s): a snapshot is taken by the first pass inside its window (the job runs every 10 min)
SNAPS = (("30m", 1800, 5400), ("2h", 7200, 10800))
ORDER_GAP_S = 3.0           # one /orders request every 3 s at most (20 a minute, a third of the public limit)
BUDGET_S = 240.0            # one pass spends at most this long on requests
NEW_MAX = 40                # new graduations snapshotted per pass (at most)
MAX_TRIES = 3
MAX_ERRORS_ROW = 5          # this many failures in a row end the backfill pass (an outage or a rate limit
                            # must not use up the tokens' tries)
WEEK = 7 * 86400
MIN_GRAD_FDV, MAX_GRAD_FDV = 20_000.0, 500_000.0   # the same graduation sizes as longtail/analyze.is_grad

SCHEMA = """
CREATE TABLE IF NOT EXISTS dex_orders (token TEXT PRIMARY KEY, read_ts INTEGER, created_ts INTEGER, status TEXT,
  tries INTEGER, orders TEXT, boosts TEXT, ok_ts INTEGER);
CREATE TABLE IF NOT EXISTS dex_snap (token TEXT, kind TEXT, ts INTEGER, pool TEXT, age_s INTEGER, profile INTEGER,
  website TEXT, x TEXT, telegram TEXT, boosts INTEGER, paid INTEGER, PRIMARY KEY (token, kind));
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""
# dex_orders.status: ok (answered; orders / boosts are the JSON lists, maybe empty) or error (tries counts the failures)
# dex_orders.read_ts: the last attempt; ok_ts: the time of the stored answer (9.12. second review: a failed re-read
# after the first week used to move read_ts, and an answer from 2 h after bonding then counted as read after the entry)
# dex_snap.paid: 1 when an order or boost was paid at or before the snapshot, 0 when none, NULL when orders failed


def db_path(lt_db=None):
    """hkdex.db in the tracker's folder ($LONGTAIL_DIR or $DATA_DIR/longtail_data, like the analysis cache)."""
    if lt_db:
        return os.path.join(os.path.dirname(os.path.realpath(lt_db)) or ".", DB_NAME)
    from longtail import store
    return os.path.join(os.path.dirname(store.path()), DB_NAME)


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    if not any(r[1] == "ok_ts" for r in con.execute("PRAGMA table_info(dex_orders)")):   # a file from before ok_ts
        con.execute("ALTER TABLE dex_orders ADD COLUMN ok_ts INTEGER")
        con.execute("UPDATE dex_orders SET ok_ts = read_ts WHERE status = 'ok' AND tries = 0")
        con.commit()
    return con


def ro(path=None):
    """A read-only connection, or None when the file is not there yet (nothing is created)."""
    path = path or db_path()
    if not os.path.isfile(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        return None


def _ms(ts):
    """A payment time as unix seconds (DexScreener sends milliseconds)."""
    try:
        ts = float(ts)
    except (TypeError, ValueError):
        return None
    return int(ts / 1000) if ts > 1e11 else int(ts)


def paid_times(orders_json, boosts_json):
    """[(ts, kind)] of every paid order and boost in a dex_orders row, oldest first. kind = the order's type
    (tokenProfile, communityTakeover, tokenAd, trendingBarAd ...) or "boost"; an order that was not approved (rejected,
    cancelled) is left out."""
    out = []
    for raw, is_boost in ((orders_json, False), (boosts_json, True)):
        try:
            items = json.loads(raw or "[]")
        except ValueError:
            items = []
        for o in items if isinstance(items, list) else []:
            if not isinstance(o, dict):
                continue
            if not is_boost and str(o.get("status") or "").lower() not in ("approved", "processing", ""):
                continue
            t = _ms(o.get("paymentTimestamp"))
            if t:
                out.append((t, "boost" if is_boost else str(o.get("type") or "order")))
    out.sort()
    return out


def _orders(client, token):
    """{"orders": [...], "boosts": [...]} from the client (orders_and_boosts when it has it, else orders only)."""
    if hasattr(client, "orders_and_boosts"):
        d = client.orders_and_boosts(CHAIN, token) or {}
        return {"orders": d.get("orders") or [], "boosts": d.get("boosts") or []}
    return {"orders": client.orders(CHAIN, token) or [], "boosts": []}


def links(pair):
    """(website, x, telegram) of one DexScreener pair's info block ('' for none)."""
    info = (pair or {}).get("info") or {}
    web = ""
    for w in info.get("websites") or []:
        if isinstance(w, dict) and w.get("url"):
            web = str(w["url"])[:300]
            break
    x = tg = ""
    for s in info.get("socials") or []:
        if not isinstance(s, dict):
            continue
        typ, url = str(s.get("type") or "").lower(), str(s.get("url") or "")[:300]
        if typ in ("twitter", "x") and not x:
            x = url
        elif typ == "telegram" and not tg:
            tg = url
    return web, x, tg


MAX_JSON = 20000


def _compact(items, is_boost):
    """9.12. (second review): the JSON kept for one list of an /orders answer: only what paid_times() reads (type,
    status, payment time), oldest first, and when it is still longer than MAX_JSON the latest are left out (the
    earliest payments are the ones an entry can come after). Cutting the JSON text itself, as before, left invalid JSON
    for a token with hundreds of boosts, read back as "no paid order"."""
    keep = []
    for o in items if isinstance(items, list) else []:
        if not isinstance(o, dict) or _ms(o.get("paymentTimestamp")) is None:
            continue
        c = {"paymentTimestamp": o.get("paymentTimestamp")}
        if not is_boost:
            c["type"] = o.get("type")
            c["status"] = o.get("status")
        keep.append(c)
    keep.sort(key=lambda c: _ms(c["paymentTimestamp"]))
    text = json.dumps(keep)
    while len(text) > MAX_JSON and keep:
        keep = keep[:max(0, int(len(keep) * MAX_JSON / len(text)) - 1)]
        text = json.dumps(keep)
    return text


def _save_orders(con, token, created, now, d=None, error=False):
    if error:
        con.execute("INSERT INTO dex_orders (token, read_ts, created_ts, status, tries) VALUES (?,?,?,?,1) "
                    "ON CONFLICT(token) DO UPDATE SET read_ts=excluded.read_ts, tries=tries+1, "
                    "status=CASE WHEN status='ok' THEN 'ok' ELSE 'error' END", (token, int(now), created, "error"))
        return
    con.execute("INSERT OR REPLACE INTO dex_orders (token, read_ts, created_ts, status, tries, orders, boosts, ok_ts) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (token, int(now), created, "ok", 0, _compact(d["orders"], False), _compact(d["boosts"], True),
                 int(now)))


def _lt_ro(lt_db):
    if not lt_db or not os.path.isfile(lt_db):
        return None
    try:
        return sqlite3.connect(f"file:{lt_db}?mode=ro", uri=True, timeout=30)
    except sqlite3.Error:
        return None


def _grads(lcon, since_ts, until_ts=None):
    """[(token, pool, created_ts)] of graduation-sized pools created in [since_ts, until_ts], newest first."""
    q = ("SELECT token, pool, created_ts FROM pools WHERE token IS NOT NULL AND token != '' AND created_ts >= ? "
         "AND (fdv0 IS NULL OR (fdv0 >= ? AND fdv0 <= ?))")
    args = [since_ts, MIN_GRAD_FDV, MAX_GRAD_FDV]
    if until_ts is not None:
        q += " AND created_ts <= ?"
        args.append(until_ts)
    try:
        return [tuple(r) for r in lcon.execute(q + " ORDER BY created_ts DESC", args)]
    except sqlite3.Error:
        return []


def collect(now=None, client=None, lt_db=None, db=None, budget_s=BUDGET_S, sleep=time.sleep, clock=time.monotonic,
            window_from=None, log=print):
    """One pass: the 30 min / 2 h snapshots of new graduations, then the order backfill of the measured window
    (newest first) until budget_s is spent. Returns counts. Never raises for one token's failure."""
    if client is None:
        from dexscreener import client as client   # noqa: PLW0127 - the module is the client
    now = int(time.time() if now is None else now)
    from longtail import lt2
    lt_db = lt_db or lt2.db_path()
    lcon = _lt_ro(lt_db)
    out = {"snap": 0, "orders": 0, "errors": 0, "due": 0}
    if lcon is None:
        return out
    con = connect(db or db_path(lt_db))
    t0 = clock()
    last = [0.0]

    def gap():
        wait = last[0] + ORDER_GAP_S - clock()
        if wait > 0:
            sleep(wait)
        last[0] = clock()

    in_row = 0     # failures in a row, over both steps (an outage ends the whole pass)
    try:
        # 1. snapshots of new graduations
        have = {(r[0], r[1]) for r in con.execute("SELECT token, kind FROM dex_snap WHERE ts >= ?", (now - 2 * 86400,))}
        due = []
        for token, pool, created in _grads(lcon, now - max(b for _k, _a, b in SNAPS)):
            age = now - (created or now)
            for kind, a, b in SNAPS:
                if a <= age < b and (token, kind) not in have:
                    due.append((token, pool, created, kind, age))
        due = due[:NEW_MAX]
        if due:
            pairs = {}
            try:
                for p in client.tokens(CHAIN, sorted({d[0] for d in due})) or []:
                    base = ((p or {}).get("baseToken") or {}).get("address")
                    if base and (base not in pairs or p.get("pairAddress") in {d[1] for d in due}):
                        pairs[base] = p
            except Exception as e:  # noqa: BLE001 - the links stay empty, the orders are still read
                log(f"hkdex: tokens: {type(e).__name__}: {e}")
            for token, pool, created, kind, age in due:
                # 9.12. (review): the budget and the outage guard count here too, not only in the backfill
                if clock() - t0 >= budget_s or in_row >= MAX_ERRORS_ROW:
                    log(f"hkdex: snapshots stop ({in_row} failures in a row or the pass's time is spent)")
                    break
                p = pairs.get(token)
                web, x, tg = links(p)
                boosts = ((p or {}).get("boosts") or {}).get("active")
                paid = None
                try:
                    gap()
                    d = _orders(client, token)
                    _save_orders(con, token, created, now, d)
                    out["orders"] += 1
                    in_row = 0
                    paid = int(any(t <= now for t, _k in paid_times(json.dumps(d["orders"]), json.dumps(d["boosts"]))))
                except Exception as e:  # noqa: BLE001
                    out["errors"] += 1
                    in_row += 1
                    _save_orders(con, token, created, now, error=True)
                    log(f"hkdex: orders {token[:6]}: {type(e).__name__}")
                con.execute("INSERT OR REPLACE INTO dex_snap VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (token, kind, now, pool, int(age), int(bool((p or {}).get("info"))), web, x, tg,
                             int(boosts or 0), paid))
                con.commit()
                out["snap"] += 1
        # 2. order backfill of the measured window, newest first
        read = {r[0]: (r[1], r[2], r[3], r[4], r[5]) for r in
                con.execute("SELECT token, status, read_ts, created_ts, tries, COALESCE(ok_ts, read_ts) "
                            "FROM dex_orders")}
        start = window_from if window_from is not None else 0
        todo = []
        for token, _pool, created in _grads(lcon, start, now - 3 * 3600):
            r = read.get(token)
            if r is None:
                todo.append((token, created))
            elif r[0] == "error" and (r[3] or 0) < MAX_TRIES and now - (r[1] or 0) >= 3600:
                todo.append((token, created))
            elif (r[0] == "ok" and created and (r[4] or 0) - created < WEEK <= now - created and
                  (r[3] or 0) < MAX_TRIES and now - (r[1] or 0) >= 3600):
                todo.append((token, created))     # answered in its first week: once more after it
        seen = set()
        todo = [t for t in todo if not (t[0] in seen or seen.add(t[0]))]
        out["due"] = len(todo)
        for token, created in todo:
            if clock() - t0 >= budget_s:
                break
            if in_row >= MAX_ERRORS_ROW:
                log(f"hkdex: {in_row} failures in a row, the backfill waits for the next pass")
                break
            try:
                gap()
                d = _orders(client, token)
                _save_orders(con, token, created, now, d)
                out["orders"] += 1
                in_row = 0
            except Exception as e:  # noqa: BLE001
                out["errors"] += 1
                in_row += 1
                _save_orders(con, token, created, now, error=True)
                if out["errors"] <= 3:
                    log(f"hkdex: orders {token[:6]}: {type(e).__name__}")
            con.commit()
        if not con.execute("SELECT 1 FROM kv WHERE key='since'").fetchone():
            con.execute("INSERT INTO kv VALUES ('since', ?)", (str(now),))
        con.execute("INSERT OR REPLACE INTO kv VALUES ('last', ?)", (json.dumps({"ts": now, **out}),))
        con.commit()
    finally:
        con.close()
        lcon.close()
    return out
