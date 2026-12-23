"""CoinGecko hackathon data into MemeSonar's wallet tables (insajderi.db), always labelled.

Owner, 1.12.2026: "Svi podaci smiju ići u MemeSonar novčanike, ali moraju biti označeni da im je izvor hackathon
dataset." So:
  * i2_trades rows written here are the same shape as the Helius rows (one table for the analysis), and every row
    this module adds gets a label row in i2_src (sig, wallet, mint, src='cg_hackathon'). A trade Helius already had
    is not duplicated and not relabelled (same primary key, INSERT OR IGNORE).
  * i2_cg_pnl holds CoinGecko's per-wallet realized/unrealized PnL for a token (top_traders), src column included.
  * i2_fetch key 'cg:<eid>' / 'cgpnl:<token>' records what was read, so nothing is paid for twice (list tokens and
    24 h movers are read again after REFRESH_S / MOVER_S).

7.12. (owner: spend the key by 25.12.; MemeSonar's focus is wallets that buy before a pump and sell into it):
  * candidates: graduations that reached 1.5x (not only 2x), every token on MemeSonar's midcap and veliki lists
    (read-only from midcap.db / veliki.db, every few days), tokens whose 24 h move was over +50 % (midcap snapshots),
    and the midcap pump events as before. Every token read gets a row in i2_cg_tok (why, graduation price, peak).
  * i2_cg_wallet: one row per wallet ACROSS tokens (rebuilt every 6 h, no API call): tokens it was a top trader of,
    winners it was early in, realized PnL sum, median hold (from its own trades in i2_trades where we have them),
    and how often it bought before the pump and sold into it. Read it with top_wallets(). Never shown on a public
    page with addresses.
"""
import json
import os
import sqlite3
import statistics
import time

from longtail import gecko as G
from longtail.deep import trade_row

SRC = "cg_hackathon"

SCHEMA = """
CREATE TABLE IF NOT EXISTS i2_src (sig TEXT, wallet TEXT, mint TEXT, src TEXT, PRIMARY KEY (sig, wallet, mint));
CREATE TABLE IF NOT EXISTS i2_cg_pnl (token TEXT, wallet TEXT, realized_usd REAL, unrealized_usd REAL, buy_usd REAL,
    sell_usd REAL, n_buy INTEGER, n_sell INTEGER, avg_buy REAL, avg_sell REAL, balance REAL, ts INTEGER, src TEXT,
    PRIMARY KEY (token, wallet));
CREATE INDEX IF NOT EXISTS i2_cg_pnl_wallet ON i2_cg_pnl (wallet);
CREATE TABLE IF NOT EXISTS i2_cg_tok (token TEXT PRIMARY KEY, why TEXT, ref_price REAL, peak_price REAL,
    winner INTEGER, ts INTEGER, src TEXT);
CREATE TABLE IF NOT EXISTS i2_cg_wallet (wallet TEXT PRIMARY KEY, n_tokens INTEGER, n_winners INTEGER,
    n_early_winners INTEGER, n_sold_into INTEGER, realized_usd REAL, median_hold_h REAL, ts INTEGER, src TEXT);
CREATE TABLE IF NOT EXISTS i2_cg_kv (key TEXT PRIMARY KEY, value TEXT);
"""
REFRESH_S = int(os.environ.get("LONGTAIL_WALLET_LIST_REFRESH_D", "3")) * 86400   # midcap / veliki list tokens
MOVER_S = 86400            # a 24 h mover is read again at most once a day
EARLY_PART = 0.25          # "early": average buy in the lowest quarter of the token's move (graduation -> peak)
SOLD_INTO_PART = 0.5       # "sold into the pump": average sell in the upper half of the move, and realized profit


def ensure(icon):
    icon.executescript(SCHEMA)


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def kv(icon, key, default=None):
    r = icon.execute("SELECT value FROM i2_cg_kv WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _kv_set(icon, key, value):
    icon.execute("INSERT OR REPLACE INTO i2_cg_kv VALUES (?,?)", (key, str(value)))


def pnl(icon, gk, token, now=None):
    """Top traders of one token with PnL -> i2_cg_pnl. Returns the number of wallets."""
    now = int(now or time.time())
    rows = G.top_traders(gk, token)
    icon.executemany("INSERT OR REPLACE INTO i2_cg_pnl VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        (token, t.get("address"), _f(t.get("realized_pnl_usd")), _f(t.get("unrealized_pnl_usd")),
         _f(t.get("total_buy_usd")), _f(t.get("total_sell_usd")), t.get("total_buy_count"), t.get("total_sell_count"),
         _f(t.get("average_buy_price_usd")), _f(t.get("average_sell_price_usd")), _f(t.get("token_balance")), now, SRC)
        for t in rows if t.get("address")])
    icon.execute("INSERT OR REPLACE INTO i2_fetch VALUES (?,?,?,?,?)", (f"cgpnl:{token}", now, 0, len(rows), 1))
    icon.commit()
    return len(rows)


PART = "part:"             # i2_cg_kv: how far the read of one event has come
PART_FAILS = 5             # an event whose next page failed this often is closed with what was read


def event_trades(icon, gk, eid, token, t0, pre_s=6 * 3600, max_pages=30, min_usd=20, max_calls=None):
    """The trades of the token's main pool from now back to t0 - pre_s (>= min_usd) -> i2_trades + i2_src labels.
    Pages run newest first, so a recent jump is cheap and an old one may stop at max_pages (complete=0).
    (The token-wide trades endpoint with a USD filter times out on busy tokens (HTTP 408, 1.12.); the pool one answers
    in ~1.5 s.)
    22.12.: every page is stored as it arrives together with the place of the next one, so a refusal of the shared
    day budget (NoCredit), an error or max_calls in the middle costs no page twice: the next call goes on from there.
    Returns (new trades of this call, complete; None = goes on later)."""
    key, until, calls0 = PART + eid, t0 - pre_s, gk.calls
    part = json.loads(kv(icon, key) or "null")
    if not part:
        pool = G.main_pool(gk, token)
        if not pool:
            icon.execute("INSERT OR REPLACE INTO i2_fetch VALUES (?,?,?,?,?)", (f"cg:{eid}", int(time.time()), 0, 0, 0))
            icon.commit()
            return 0, False
        # the shortest lookback that covers the window (30d times out more), with room to go on some hours later
        age_d = (time.time() - until) / 86400
        part = {"pool": pool, "period": "1d" if age_d < 0.75 else ("7d" if age_d < 6 else "30d"), "cursor": None,
                "pages": 0, "n": 0, "fails": 0}
        _kv_set(icon, key, json.dumps(part))
        icon.commit()
    added, resumed, complete = 0, bool(part["cursor"]), None
    while complete is None:
        if part["pages"] >= max_pages:
            complete = False
            break
        if max_calls is not None and gk.calls - calls0 >= max_calls:
            return added, None
        try:
            rows, cursor = G.trades_page(gk, f"/networks/solana/pools/{part['pool']}/trades", part["cursor"],
                                         part["period"], min_usd)
        except G.NoCredit:
            raise
        except G.NotOnPlan:
            if not part["cursor"]:
                raise
            complete = False            # the plan gives the first page only
            break
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) in (401, 403):      # the key, not this event
                raise
            part["fails"] += 1
            if part["fails"] < PART_FAILS:
                _kv_set(icon, key, json.dumps(part))
                icon.commit()
                raise
            complete = False
            break
        added += _store_trades(icon, token, rows)
        oldest = rows[-1].get("block_timestamp") if rows else None
        reached = bool(oldest and G._iso(oldest) < until)
        if reached or not rows or not cursor:
            complete = reached or not resumed     # a list that ends after a pause may have ended by its lookback
        part.update(cursor=cursor, pages=part["pages"] + 1, n=part["n"] + len(rows), fails=0)
        _kv_set(icon, key, json.dumps(part))
        icon.commit()
    icon.execute("INSERT OR REPLACE INTO i2_fetch VALUES (?,?,?,?,?)",
                 (f"cg:{eid}", int(time.time()), 0, part["n"], int(complete)))
    icon.execute("DELETE FROM i2_cg_kv WHERE key=?", (key,))
    icon.commit()
    return added, complete


def _store_trades(icon, token, rows):
    added = 0
    for a in rows:
        if not a.get("block_timestamp"):
            continue
        tx, wallet, ts, side, usd, sol, tokens = trade_row(a, token)
        if not tx or not wallet or sol is None:
            continue
        cur = icon.execute("INSERT OR IGNORE INTO i2_trades VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (token, wallet, tx, ts, a.get("block_number"), side, sol, tokens, None, None))
        if cur.rowcount:
            added += 1
            icon.execute("INSERT OR IGNORE INTO i2_src VALUES (?,?,?,?)", (tx, wallet, token, SRC))
    return added


def due_events(icon, days=29, limit=20):
    """Market jumps (kind jump: midcap pumps, tier pumpa15 / pumpa2 first) of the last `days` without a finished CoinGecko read, the ones already begun first,
    then the big tiers, newest first."""
    since = int(time.time() - days * 86400)
    return icon.execute(
        "SELECT eid, token, t0, tier FROM i2_events WHERE t0 >= ? AND token IS NOT NULL AND kind = 'jump' AND "
        "('cg:' || eid) NOT IN (SELECT key FROM i2_fetch WHERE key LIKE 'cg:%') "
        "ORDER BY ('part:' || eid) IN (SELECT key FROM i2_cg_kv) DESC, CASE tier WHEN 'pumpa15' THEN 0 WHEN 'pumpa2' THEN 1 ELSE 2 END, t0 DESC LIMIT ?",
        (since, limit)).fetchall()


def due_pnl_tokens(icon, extra=(), limit=30, done_extra=()):
    """Tokens of the pump events (and extra, e.g. graduations that reached 2x) without a PnL read yet.
    done_extra: tokens to treat as read (passed over while the read is off, longtail/paused.py)."""
    done = {k[len("cgpnl:"):] for (k,) in icon.execute("SELECT key FROM i2_fetch WHERE key LIKE 'cgpnl:%'")}
    done.update(done_extra)
    toks = [t for (t,) in icon.execute("SELECT DISTINCT token FROM i2_events WHERE kind = 'jump' AND token IS NOT NULL "
                                       "AND t0 >= ? ORDER BY t0 DESC", (int(time.time() - 30 * 86400),))]
    out = []
    for t in list(extra) + toks:
        if t and t not in done and t not in out:
            out.append(t)
        if len(out) >= limit:
            break
    return out


# ---------- candidates (7.12.) ---------------------------------------------------------------------------------------

def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _list_paths():
    out = {}
    try:
        from veliki import midcap
        out["midcap"] = midcap.db_path()
    except Exception:  # noqa: BLE001
        pass
    try:
        from veliki import store as vstore
        out["veliki"] = vstore.db_path()
    except Exception:  # noqa: BLE001
        pass
    return out


_LISTS = {"t": 0.0, "rows": []}


def list_tokens(now=None, paths=None, max_age_s=3600):
    """[{token, why}] from MemeSonar's midcap list (members), the veliki list and the midcap 24 h movers over +50 %
    (read-only, cached an hour)."""
    now = now if now is not None else time.time()
    if paths is None and _LISTS["rows"] and now - _LISTS["t"] < max_age_s:
        return list(_LISTS["rows"])
    cache = paths is None
    paths = paths if paths is not None else _list_paths()
    out, seen = [], set()

    def add(tok, why):
        if tok and tok not in seen:
            seen.add(tok)
            out.append({"token": tok, "why": why})
    con = _ro(paths.get("midcap"))
    if con is not None:
        try:
            for (m,) in con.execute("SELECT DISTINCT t.mint FROM snap s JOIN tokens t ON t.id = s.id WHERE s.ts >= ? "
                                    "AND s.c24 > 50 ORDER BY s.c24 DESC LIMIT 200", (int(now - 86400),)):
                add(m, "mover24")
            for (m,) in con.execute("SELECT mint FROM tokens WHERE member = 1 ORDER BY vol24 DESC"):
                add(m, "midcap")
        except sqlite3.Error:
            pass
        finally:
            con.close()
    con = _ro(paths.get("veliki"))
    if con is not None:
        try:
            for (m,) in con.execute("SELECT mint FROM tokens ORDER BY rank"):
                add(m, "veliki")
        except sqlite3.Error:
            pass
        finally:
            con.close()
    if cache:
        _LISTS.update(t=now, rows=out)
    return list(out)


def candidates(con, now=None, paths=None):
    """Every token worth a top-trader read, the most useful first: 24 h movers, graduations that reached 1.5x (newest
    first, with graduation price and peak), the midcap / veliki list tokens. (Midcap pump events: due_pnl_tokens.)"""
    now = now if now is not None else time.time()
    lists = list_tokens(now, paths)
    out = [dict(c) for c in lists if c["why"] == "mover24"]
    for r in con.execute(
            "SELECT p.token, p.price0, MAX(COALESCE(p.peak, 0), COALESCE(e.peak_x_6h, 0) * p.price0) AS pk "
            "FROM pools p LEFT JOIN early e ON e.pool = p.pool WHERE p.price0 > 0 AND p.created_ts < ? AND "
            "(p.peak / p.price0 >= 1.5 OR e.peak_x_6h >= 1.5) ORDER BY p.created_ts DESC LIMIT 2000",
            (int(now - 86400),)):
        out.append({"token": r[0], "why": "grad15", "ref": r[1], "peak": r[2]})
    out += [dict(c) for c in lists if c["why"] != "mover24"]
    return out


PRIO = {"mover24": 0, "grad15": 1, "pump": 2, "midcap": 3, "veliki": 3}


def due_candidates(icon, cands, now=None, limit=20, also_read=None):
    """At most `limit` candidates without a read yet, or whose read is older than their refresh (list tokens,
    movers), in this order: 24 h movers, graduations >= 1.5x, midcap pump tokens, list tokens.
    also_read ({token: ts}): tokens passed over while the read is off (longtail/paused.py); each counts as read at
    that moment, so it comes due again only at its usual refresh."""
    now = now if now is not None else time.time()
    last = {k[len("cgpnl:"):]: ts for k, ts in icon.execute("SELECT key, ts FROM i2_fetch WHERE key LIKE 'cgpnl:%'")}
    for t, ts in (also_read or {}).items():
        if ts is not None and ts > (last.get(t) or 0):
            last[t] = ts
    try:
        pumps = [{"token": t, "why": "pump"}
                 for t in due_pnl_tokens(icon, limit=max(1, limit), done_extra=tuple(also_read or ()))]
    except sqlite3.Error:   # no i2_events table (a fresh wallet DB)
        pumps = []
    out, seen = [], set()
    for c in sorted(list(cands) + pumps, key=lambda c: PRIO.get(c["why"], 9)):
        t = c["token"]
        if not t or t in seen:
            continue
        seen.add(t)
        age = now - last[t] if t in last else None
        again = REFRESH_S if c["why"] in ("midcap", "veliki") else (MOVER_S if c["why"] == "mover24" else None)
        if age is None or (again is not None and age >= again):
            out.append(c)
        if len(out) >= limit:
            break
    return out


def note_token(icon, c, now=None):
    """Why a token was read (and its graduation price and peak when known): the aggregate's reference for "early"."""
    winner = 1 if c["why"] in ("grad15", "mover24", "pump") else 0
    icon.execute("INSERT INTO i2_cg_tok VALUES (?,?,?,?,?,?,?) ON CONFLICT(token) DO UPDATE SET "
                 "why = CASE WHEN i2_cg_tok.winner = 1 AND excluded.winner = 0 THEN i2_cg_tok.why ELSE excluded.why END, "
                 "ref_price = COALESCE(excluded.ref_price, i2_cg_tok.ref_price), "
                 "peak_price = MAX(COALESCE(excluded.peak_price, 0), COALESCE(i2_cg_tok.peak_price, 0)), "
                 "winner = MAX(i2_cg_tok.winner, excluded.winner), ts = excluded.ts",
                 (c["token"], c["why"], c.get("ref"), c.get("peak"), winner, int(now or time.time()), SRC))


# ---------- the per-wallet aggregate across tokens -------------------------------------------------------------------

def aggregate(icon, now=None, hold_wallets=3000):
    """Rebuild i2_cg_wallet from i2_cg_pnl + i2_cg_tok (no API call; SQL on disk, so millions of rows stay out of
    memory). Per token the move runs from its reference price (graduation price, else the lowest average buy among
    its top traders) to its peak (the highest of the known peak and the top traders' average sells). A wallet was early
    in a token when its average buy is in the lowest EARLY_PART of the move; it sold into the pump when it was early,
    its average sell is in the upper SOLD_INTO_PART and its realized PnL is positive."""
    now = int(now if now is not None else time.time())
    ensure(icon)
    icon.execute("DROP TABLE IF EXISTS temp._cg_tr")
    icon.execute("CREATE TEMP TABLE _cg_tr AS SELECT p.token AS token, "
                 "COALESCE(MAX(t.ref_price), MIN(CASE WHEN p.avg_buy > 0 THEN p.avg_buy END)) AS ref, "
                 "MAX(COALESCE(MAX(t.peak_price), 0), MAX(COALESCE(p.avg_sell, 0))) AS peak, "
                 "COALESCE(MAX(t.winner), 0) AS winner FROM i2_cg_pnl p LEFT JOIN i2_cg_tok t ON t.token = p.token "
                 "WHERE p.src = ? GROUP BY p.token", (SRC,))
    early = "(r.peak > r.ref AND p.avg_buy > 0 AND p.avg_buy <= r.ref + ? * (r.peak - r.ref))"
    into = (f"({early} AND p.avg_sell >= r.ref + ? * (r.peak - r.ref) AND COALESCE(p.n_sell, 0) > 0 AND "
            "COALESCE(p.realized_usd, 0) > 0)")
    icon.execute("DELETE FROM i2_cg_wallet")
    icon.execute(f"INSERT INTO i2_cg_wallet SELECT p.wallet, COUNT(*), SUM(r.winner), "
                 f"SUM(CASE WHEN r.winner = 1 AND {early} THEN 1 ELSE 0 END), SUM(CASE WHEN {into} THEN 1 ELSE 0 END), "
                 f"ROUND(SUM(COALESCE(p.realized_usd, 0)), 2), NULL, ?, ? FROM i2_cg_pnl p JOIN _cg_tr r "
                 f"ON r.token = p.token WHERE p.src = ? AND p.wallet IS NOT NULL GROUP BY p.wallet",
                 (EARLY_PART, EARLY_PART, SOLD_INTO_PART, now, SRC, SRC))
    icon.execute("DROP TABLE IF EXISTS temp._cg_tr")
    icon.commit()   # 8.12. (revizija: "database is locked" in insajderi2): the write lock is not held through the loop
    # median hold from the wallet's own trades of these tokens (Helius + cg rows), only for the most promising wallets
    if icon.execute("SELECT 1 FROM sqlite_master WHERE name='i2_trades'").fetchone() is not None:
        best = [w for (w,) in icon.execute("SELECT wallet FROM i2_cg_wallet WHERE n_early_winners > 0 OR n_sold_into > 0 "
                                           "ORDER BY n_sold_into DESC, n_early_winners DESC, realized_usd DESC LIMIT ?",
                                           (hold_wallets,))]
        for w in best:
            toks_w = {t for (t,) in icon.execute("SELECT token FROM i2_cg_pnl WHERE wallet=?", (w,))}
            first, last = {}, {}
            for mint, ts, side in icon.execute("SELECT mint, ts, side FROM i2_trades WHERE wallet=? ORDER BY ts", (w,)):
                if mint not in toks_w:
                    continue
                if side == "buy" and mint not in first:
                    first[mint] = ts
                elif side == "sell" and mint in first:
                    last[mint] = ts
            hs = [(last[m] - first[m]) / 3600 for m in last]
            if hs:
                icon.execute("UPDATE i2_cg_wallet SET median_hold_h=? WHERE wallet=?",
                             (round(statistics.median(hs), 2), w))
                icon.commit()   # one short write per wallet: the reads of the next wallet run without the lock
    n = icon.execute("SELECT COUNT(*) FROM i2_cg_wallet").fetchone()[0]
    _kv_set(icon, "agg_ts", now)
    _kv_set(icon, "agg_n", json.dumps({"wallets": n}))
    icon.commit()
    return n


def top_wallets(icon=None, min_early=2, limit=100):
    """Read-only accessor for MemeSonar's wallet pipeline (Novčanici / insajderi): wallets that were early in at least
    `min_early` winners, those that bought before the pump and sold into it most often first. [] when the table or
    the database is not there. Never for a public page with addresses."""
    own = icon is None
    if own:
        try:
            from insajderi import store as istore
            icon = _ro(istore.db_path())
        except Exception:  # noqa: BLE001
            icon = None
        if icon is None:
            return []
    try:
        cur = icon.execute("SELECT wallet, n_tokens, n_winners, n_early_winners, n_sold_into, realized_usd, "
                           "median_hold_h, ts FROM i2_cg_wallet WHERE n_early_winners >= ? ORDER BY n_sold_into DESC, "
                           "n_early_winners DESC, realized_usd DESC LIMIT ?", (min_early, limit))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except sqlite3.Error:
        return []
    finally:
        if own:
            icon.close()
