"""Midcap data collector (15.11. navečer, vlasnik: "Sve resurse prebaci na midcapove ... 2M do 200M ... sve skupi,
posebno TRENDING tokene na DexScreeneru. Kreni s njima, osvježavaj i troši što više resursa da skupimo što više podataka").
Runs only while the owner switch fokus_midcap is on (ops/fokus.py); off: the pass ends at once (no database, no network).

One short process a pass (start.sh: run_veliki.py midcap every MIDCAP every_s, 150 s), low priority, outside the heavy lock.
28.12. (vlasnik: memecoini na 20 % resursa): the paces below are the slower ones of that day (veliki/config.json "_note_2812").

  discover   every discover_every_s (3 h): DexScreener top / latest boosts, latest token profiles, community takeovers
             (free, 60/min), GeckoTerminal trending pools 1h + 24h (gt_trend_pages each, the shared GT budget), Jupiter's
             toptraded / toptrending / toporganicscore lists (free), the veliki list, dugo.db; new mints are candidates
  snapshot   EVERY pass: DexScreener /tokens (free, 30 mints a request, ~20 requests for 600 tokens) for the members and
             the new candidates; grouped by mint (the deepest pool, fake-liquidity copies refused: veliki/universe.group
             and data_judge, MC data_min_mcap-data_max_mcap 2M-200M, bonded only); one compact row per member per pass
             (snap: price, MC, liquidity, volume m5/h1/h6/h24, buys/sells m5/h1/h24, price change m5/h1/h6/h24)
  candles    GeckoTerminal 15m / 1h / 1d (veliki/store.fill, the same tables as veliki.db) within gt_pass a pass and
             gt_day a day: 15m every c15_every_h (4 days), 1h every c1h_every_h (36 h), daily every c1d_every_h (a day),
             each token at moments of its own (veliki/store.na_redu), so every day asks about the same; a token that has
             just joined or jumped sooner (_brzi); first fill ~31 d 15m, 41 d 1h, 180 d 1d
  safety     RugCheck (free) top-10 share, holders, LP locked, insiders, dev %, authorities, danger flags:
             safety_pass tokens a pass, each every safety_every_h (24 h), by volume
  X          scan/xmom (twitterapi.io): the trending members first, x_pass a pass, each every x_every_min, inside the
             scanner's own day cap (scan/config.json x_usd_day, $0.30; the scanner itself is off under the switch)
  priority   veliki/prioritet.py on every pass (kv prio: the live loop's order), the top 10 in the log every hour
  macro      every hour veliki/makro.refresh: the platforms' volumes (market.db / DefiLlama), the Solana meme sector
             (CoinGecko, free), the members' volume, BTC -> the regime risk_on / neutral / risk_off (table makro_h)

Membership: a mint joins when data_judge passes; it leaves after leave_after_h (24 h) out of range or unseen; at most
data_max_tokens (600) members, the largest 24 h volume first. Retention: snap rows older than snap_keep_days (14 d).

Quality gate (8.12., vlasnik: "likvidnost 30.000, market cap 118 milijuna i 0 voljoma. Ne želimo takve tokene";
kvaliteta/vrata.py, the one rule: it trades, its liquidity fits its value, it is a meme): asked for every mint that
passes data_judge.
  passes                         member, no code in the table vrata: shown and collected as before
  fails, in the demo's reach     (veliki/live.demo_tokens' own floors: liquidity, 24 h volume, not a non-meme by
                                 symbol) member and collected exactly as before, so the demo, the researcher and the
                                 shadow book see the same tokens; vrata.kod = the code, and the lists, the token
                                 pages, the sitemap and the AI opinions leave it out
  fails, outside that reach      vrata.kod = the code at once (hidden); still polled for vrata_leave_h (6 h, so one
                                 bad reading never drops a token), then "izvan praćenja": member 0, why "izvan
                                 praćenja: <code>", no longer polled every pass. Nothing is deleted (prune() keeps its
                                 candles). It is re-checked every vrata_every_s (30 min, vrata_pass a round; the first
                                 time 5 to 35 min after it left) and on every discovery that names it, and comes back
                                 by itself when it passes the gate again or reaches the demo's floors. A new candidate
                                 that fails the same way is stored out of tracking from the start, for the same re-check. The gate's own band (a token in tracking leaves only under
                                 75 % of a floor) keeps a token on the edge from flapping.
Health (23.12., kvaliteta/zdravlje.py, filled by veliki/provjera.py in this pass): whether a young token looks staged.
Its own table: membership and collecting do not change; since 25.12. the demo and the shadow book do not enter such a token.
Requests a day (then 960 passes, 576 since 28.12.; 30 mints a request): before ceil(N / 30) x 960 for N members; after ceil((N - X) / 30) x
960 + ceil(X / 30) x 48 for X tokens out. N 600, X 150: 19,200 -> 14,400 + 240 = 14,640 DexScreener requests a day;
RugCheck X fewer a day (each member once in 24 h); the candle budget (gt_day) is a cap, so its calls stay and go to
the tokens that trade.
midcap.db (MIDCAP_DB, else DATA_DIR/midcap.db): ~80 B a snap row: 600 tokens x 576 passes a day ~ 27 MB a day at most,
~0.4 GB at the 14-day cap; the hourly line logs the measured MB a day.
"""
import json
import os
import sqlite3
import time

from kvaliteta import vrata
from veliki import store, universe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "midcap: "
SOURCES_TEXT = ("DexScreener boost top/latest, profili, CTO; GeckoTerminal trending 1h/24h; Jupiter toptraded/"
                "toptrending/toporganicscore; veliki lista; dugo.db")
SCHEMA = """
CREATE TABLE IF NOT EXISTS tokens (mint TEXT PRIMARY KEY, id INTEGER UNIQUE, symbol TEXT, pool TEXT, dex TEXT,
    mcap REAL, liq REAL, vol24 REAL, created_ts INTEGER, first_ts INTEGER, last_ts INTEGER, out_since INTEGER,
    src TEXT, trend INTEGER, member INTEGER DEFAULT 0, why TEXT);
CREATE TABLE IF NOT EXISTS snap (id INTEGER, ts INTEGER, px REAL, mc INTEGER, liq INTEGER, v5 INTEGER, v1h INTEGER,
    v6 INTEGER, v24 INTEGER, b5 INTEGER, s5 INTEGER, b1h INTEGER, s1h INTEGER, b24 INTEGER, s24 INTEGER, c5 REAL,
    c1h REAL, c6 REAL, c24 REAL, PRIMARY KEY (id, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS snap_pool (id INTEGER, ts INTEGER, pool TEXT, vrsta TEXT, PRIMARY KEY (id, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS safety (mint TEXT, ts INTEGER, top10 REAL, holders INTEGER, lp_locked REAL, insiders REAL,
    dev_pct REAL, mint_auth INTEGER, freeze_auth INTEGER, danger TEXT, PRIMARY KEY (mint, ts));
CREATE TABLE IF NOT EXISTS fill_ts (mint TEXT, tbl TEXT, ts INTEGER, PRIMARY KEY (mint, tbl));
CREATE TABLE IF NOT EXISTS xmom_ts (mint TEXT PRIMARY KEY, ts INTEGER);
CREATE TABLE IF NOT EXISTS c15 (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (token, ts));
CREATE TABLE IF NOT EXISTS c1h (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (token, ts));
CREATE TABLE IF NOT EXISTS c1d (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (token, ts));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS vrata (mint TEXT PRIMARY KEY, kod TEXT, ts INTEGER, chk INTEGER, fdv_only INTEGER);
"""
# 8.12. (quality gate): its own table, so the tokens table and everything that writes or reads it stay as they were.
# vrata: kod = the gate's failing code (NULL = passes), ts = since when, chk = the last slow re-check of a token out of
# tracking, fdv_only = 1 when the pool gave no market cap and tokens.mcap holds the fully diluted value (app-a-4)
DEFAULTS = {"every_s": 150, "discover_every_s": 10800, "leave_after_h": 24, "gt_day": 400, "gt_pass": 10, "gt_pass_s": 30,
            "gt_trend_pages": 2, "top_n": 100, "c15_every_h_top": 96, "c15_every_h": 96, "c1h_every_h": 36,
            "c1d_every_h": 24, "safety_every_h": 24, "safety_pass": 4, "x_pass": 2, "x_every_min": 120,
            "snap_keep_days": 14, "prio_top": 10, "vrata_leave_h": 6, "vrata_every_s": 1800, "vrata_pass": 300}
BRZO_S, SKOK_PCT = 5 * 3600, 40      # _brzi: hours are asked for again after this; a rise of this many percent is a jump
OVER = "izvan prvih data_max_tokens"
# 22.12. (upozorenja/likvidnost.py): snap_pool says WHICH pool the snap rows were read from, one row per CHANGE of pool
# (a snap row belongs to the newest snap_pool row at or before it). The batch call returns one pool per token, not always
# the same one, and tokens.pool is not refreshed while a token waits out its grace, so the liquidity of two snap rows
# can be compared only through this table. vrsta = the pool's DEX and DexScreener's label ("raydium:CLMM", "pumpswap"):
# what a price move alone does to a pool's dollars depends on it.
FETCH = {}   # tests: "dex_tokens" (mints) -> pairs, "discover" () -> {mint: {src: rank}}, "rugcheck" (mint) -> report,
             # "signali_db" the hype.db of the signals
_MEM = {"ts": 0.0, "rows": []}


def config(path=None):
    c = dict(DEFAULTS)
    c.update(universe.config(path))
    c["min_mcap"], c["max_mcap"] = universe.DATA_MIN_MCAP, universe.DATA_MAX_MCAP
    c["min_liq"], c["max_tokens"] = universe.DATA_MIN_LIQ, int(c.get("data_max_tokens") or 600)
    return c


def db_path():
    if os.environ.get("MIDCAP_DB"):
        return os.environ["MIDCAP_DB"]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, "midcap.db")
    return os.path.join(ROOT, "midcap.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def ro(path=None, timeout=5):
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)
        con.execute("SELECT 1 FROM tokens LIMIT 1")
        return con
    except sqlite3.Error:
        return None


def kv_get(con, k, default=None):
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    try:
        return json.loads(r[0]) if r else default
    except (TypeError, ValueError):
        return default


def kv_put(con, k, v):
    con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (k, json.dumps(v, ensure_ascii=False)))


def members(path=None, max_age_s=60):
    """[{"mint", "symbol", "mcap", "liq", "vol24", "trend", "pool", "src"}] of the current members, by 24 h volume
    (read-only, cached max_age_s)."""
    if path is None and _MEM["ts"] and time.monotonic() - _MEM["ts"] < max_age_s:
        return list(_MEM["rows"])
    con = ro(path)
    rows = []
    if con is not None:
        try:
            cur = con.execute("SELECT mint, symbol, mcap, liq, vol24, trend, pool, src FROM tokens WHERE member=1 "
                              "ORDER BY vol24 DESC")
            rows = [dict(zip(("mint", "symbol", "mcap", "liq", "vol24", "trend", "pool", "src"), r)) for r in cur]
        except sqlite3.Error:
            rows = []
        finally:
            con.close()
    try:   # 25.11.: our own pump.fun launches never leave as candidates (pumptokeni/own.py)
        from pumptokeni import own
        mine = own.mints()
        if mine:
            rows = [r for r in rows if r["mint"] not in mine]
    except Exception:  # noqa: BLE001
        pass
    if path is None:
        _MEM.update(ts=time.monotonic(), rows=rows)
    return list(rows)


# ---------- sources ------------------------------------------------------------------------------------------------------

def discover(c, log=print):
    """{mint: {source: rank}} of every free list (see the module text). Never raises."""
    if "discover" in FETCH:
        return FETCH["discover"]()
    out = {}

    def add(d, name=None):
        for m, v in (d or {}).items():
            e = out.setdefault(m, {})
            if isinstance(v, dict):
                for k, r in v.items():
                    e.setdefault(k, r)
            else:
                e.setdefault(name, 1)
    for name, fn in (("dex", universe._dex_trending_candidates),
                     ("gt_trend", lambda: universe._gt_trending_candidates(int(c["gt_trend_pages"]))),
                     ("jup", universe._jup_candidates), ("dugo", universe._dugo_candidates)):
        try:
            d = fn()
            add({m: (v if name in ("dex", "gt_trend") else {name: 1}) for m, v in (d or {}).items()})
        except Exception as e:  # noqa: BLE001 - one source missing: the others
            log(PREFIX + f"izvor {name} nije stigao ({type(e).__name__})")
    try:
        for x in (store.the_list() or {}).get("tokens") or []:
            if x.get("mint"):
                out.setdefault(x["mint"], {}).setdefault("veliki", x.get("rank") or 1)
    except Exception:  # noqa: BLE001
        pass
    return out


def _dex(mints):
    if "dex_tokens" in FETCH:
        return FETCH["dex_tokens"](mints)
    from dexscreener import client
    return client.tokens("solana", list(mints))


def _i(x):
    try:
        return int(round(float(x)))
    except (TypeError, ValueError):
        return None


def _r(x, n=2):
    try:
        return round(float(x), n)
    except (TypeError, ValueError):
        return None


def snap_row(tid, now, deep, g):
    """One compact row of the deepest pool's numbers (volume summed over the token's pools)."""
    v = deep.get("volume") or {}
    t = deep.get("txns") or {}
    pc = deep.get("priceChange") or {}

    def bs(k):
        x = t.get(k) or {}
        return _i(x.get("buys")), _i(x.get("sells"))
    b5, s5 = bs("m5")
    b1, s1 = bs("h1")
    b24, s24 = bs("h24")
    return (tid, int(now), _r(deep.get("priceUsd"), 12), _i(g.get("mcap")), _i((deep.get("liquidity") or {}).get("usd")),
            _i(v.get("m5")), _i(v.get("h1")), _i(v.get("h6")), _i(g.get("vol24") or v.get("h24")), b5, s5, b1, s1, b24,
            s24, _r(pc.get("m5")), _r(pc.get("h1")), _r(pc.get("h6")), _r(pc.get("h24")))


def pool_vrsta(pair):
    """"dex" or "dex:label,label" of a DexScreener pair; "" when the DEX is not named."""
    dex, lab = (pair.get("dexId") or "").lower(), pair.get("labels")
    lab = ",".join(str(x) for x in lab) if isinstance(lab, (list, tuple)) else ""
    return dex + ":" + lab if dex and lab else dex


def pool_rows(con, now, pools, log=print):
    """Write snap_pool for the pools of this pass ({token id: (pool address, vrsta)}), only where one of them changed.
    An error here never costs the pass its snapshots."""
    try:
        last = {i: (p, v) for i, p, v, _t in con.execute("SELECT id, pool, vrsta, MAX(ts) FROM snap_pool GROUP BY id")}
        con.executemany("INSERT OR REPLACE INTO snap_pool (id, ts, pool, vrsta) VALUES (?,?,?,?)",
                        [(i, int(now), *pv) for i, pv in pools.items() if last.get(i) != pv])
    except sqlite3.Error as e:
        log(PREFIX + f"pool snimke nije zapisan ({type(e).__name__})")


def _archived():
    try:
        from rugfilter import archive
        return archive.blocked()
    except Exception:  # noqa: BLE001
        return frozenset()


def _curve():
    try:
        from rangedca import market as rmarket
        return tuple(rmarket.CURVE_DEX)
    except Exception:  # noqa: BLE001
        return ("pumpfun", "pump-fun", "moonshot", "launchlab", "meteora-dbc")


def _trend_rank(src):
    """The best trending rank among the trending / promoted sources (lower = hotter), None when none."""
    rs = [r for k, r in (src or {}).items() if k in ("dex_boost_top", "dex_boost", "dex_profile", "dex_cto", "gt_trend")
          and isinstance(r, (int, float))]
    return int(min(rs)) if rs else None


def _gate_ctx(mints, now=None):
    """What the gate needs for one pass, read once: the class rows of these mints, whether "no meme evidence" may fail
    (the class store is fresh), and the demo's own floors. Never raises: without the class store the gate asks only
    for trading and liquidity, without the demo's floors every token stays in its reach (as before the gate)."""
    ctx = {"klase": {}, "strogo": False, "demo": None, "now": now}
    try:
        ctx["klase"] = vrata.klase_za(mints)
        ctx["strogo"] = vrata.klasa_svjeza(now=now)
    except Exception:  # noqa: BLE001
        pass
    try:
        from veliki import live
        ctx["demo"] = (float(live.DEMO_MIN_LIQ), float(live.DEMO_MIN_VOL))
    except Exception:  # noqa: BLE001
        ctx["demo"] = None
    return ctx


def gate_of(g, in_tracking, ctx):
    """The gate's failing code for one group, None when it passes (or the gate cannot be asked: fail safe, the token
    stays as it was before the gate existed)."""
    try:
        p = vrata.ocijeni(universe.gate_facts(g), u_pracenju=in_tracking, klasa=ctx["klase"].get(g["mint"]),
                          strogo=ctx["strogo"], now=ctx.get("now"))
    except Exception:  # noqa: BLE001
        return None
    return None if p.ok else p.kod


def in_demo_reach(sym, liq, vol24, demo):
    """True while the demo's own universe rule (veliki/live.demo_tokens: liquidity and 24 h volume at its floors, not
    a non-meme by symbol) takes the token with the numbers this pass stores. Such a token is never dropped by the
    gate, so the demo, the researcher and the shadow book lose nothing. demo None (floors unreadable): always True."""
    if demo is None:
        return True
    return (liq or 0) >= demo[0] and (vol24 or 0) >= demo[1] and not universe.non_meme(sym)


def _numbers(m, g):
    """The token row's numbers exactly as a kept member stores them (the demo reads these)."""
    deep = g.get("deep") or {}
    return ((g.get("symbol") or "").strip() or m[:6], deep.get("pairAddress"), deep.get("dexId"),
            round(g.get("mcap") or 0), round(universe.liq_of(g)[1]), round(universe.vol_of(g)), g.get("created_ts"))


GATE_PUT = ("INSERT INTO vrata (mint, kod, ts, chk, fdv_only) VALUES (?,?,?,?,?) ON CONFLICT(mint) DO UPDATE SET "
            "kod=excluded.kod, ts=excluded.ts, chk=excluded.chk, fdv_only=excluded.fdv_only")


def snapshot(con, c, now, cand=None, log=print):
    """Members (+ new candidates, + the tokens out of tracking when their slow re-check is due) through DexScreener;
    membership, token rows and one snap row per member.
    Returns {"requests", "members", "joined", "left", "snaps", "vrata_out", "vrata_checked"}."""
    # per mint: (id, member, out_since, src, the gate's code, since when, fdv mark, last slow re-check)
    have = {r[0]: r[1:] for r in con.execute(
        "SELECT t.mint, t.id, t.member, t.out_since, t.src, v.kod, v.ts, v.fdv_only, v.chk FROM tokens t "
        "LEFT JOIN vrata v ON v.mint = t.mint")}
    mem = [m for m, x in have.items() if x[1]]
    new = [m for m in (cand or {}) if m not in have or not have[m][1]]
    # the slow re-check of the tokens out of tracking: all at once every vrata_every_s (one batch, so the requests are
    # ceil(X / 30) a round and not one more every pass); a token checked a moment ago (it has just left, or a
    # discovery has just read it) waits for the next round
    every = float(c.get("vrata_every_s", 1800))
    recheck, round_due = [], now - int(kv_get(con, "vrata_chk_ts", 0) or 0) >= every
    if round_due:
        recheck = [m for (m,) in con.execute(
            "SELECT t.mint FROM tokens t JOIN vrata v ON v.mint = t.mint WHERE t.member=0 AND v.kod IS NOT NULL AND "
            "COALESCE(v.chk, 0) <= ? ORDER BY COALESCE(v.chk, 0), t.mint LIMIT ?",
            (int(now - every / 6), int(c.get("vrata_pass", 300))))]
    want = list(dict.fromkeys(mem + new + recheck))
    if not want:
        return {"requests": 0, "members": 0, "joined": 0, "left": 0, "snaps": 0, "vrata_out": 0, "vrata_checked": 0}
    try:
        pairs = _dex(want)
    except Exception as e:  # noqa: BLE001 - DexScreener down: next pass (the slow re-check stays due)
        log(PREFIX + f"DexScreener nije odgovorio ({type(e).__name__})")
        return {"requests": (len(want) + 29) // 30, "members": len(mem), "joined": 0, "left": 0, "snaps": 0,
                "vrata_out": 0, "vrata_checked": 0}
    if round_due:
        kv_put(con, "vrata_chk_ts", int(now))
    groups = universe.group(pairs)
    arch, curve = _archived(), _curve()
    ctx = _gate_ctx(want, now)
    nid = (con.execute("SELECT MAX(id) FROM tokens").fetchone()[0] or 0) + 1
    ok_rows, out_rows, gate_rows = [], [], []
    for m in want:
        g = groups.get(m)
        why = universe.data_judge(g, arch, curve, c["min_mcap"], c["max_mcap"], c["min_liq"]) if g else "nema poola"
        if why is not None:
            out_rows.append((m, g, why))
            continue
        old = have.get(m)
        kod = gate_of(g, bool(old and old[1] and not old[4]), ctx)
        num = _numbers(m, g)
        if kod is None or in_demo_reach(num[0], num[4], num[5], ctx["demo"]):
            ok_rows.append((m, g, kod))        # kod set: kept for learning, hidden from the lists and pages
        else:
            gate_rows.append((m, g, kod))
    ok_rows.sort(key=lambda x: -(universe.vol_of(x[1]) or 0))
    cap = int(c["max_tokens"])
    keep, over = ok_rows[:cap], ok_rows[cap:]
    joined = left = snaps = 0
    rows, pools = [], {}

    def snap_put(tid, deep, g):
        rows.append(snap_row(tid, now, deep, g))
        pools[tid] = (deep.get("pairAddress") or "", pool_vrsta(deep))

    def gate_put(m, g, kod, chk=None):
        """The gate's row of a token: written only when there is something to record or to clear."""
        old = have.get(m)
        fdv = 1 if g is not None and g.get("fdv_only") else 0
        since = (old[5] if old and old[4] and old[5] else int(now)) if kod else None   # kept while it keeps failing
        was = (old[4], old[5], old[6] or 0, old[7]) if old else (None, None, 0, None)
        if (kod, since, fdv, chk) != was:
            con.execute(GATE_PUT, (m, kod, since, chk, fdv))

    for m, g, kod in keep:
        deep = g.get("deep") or {}
        old = have.get(m)
        src = json.loads(old[3]) if old and old[3] else {}
        src.update((cand or {}).get(m) or {})
        if old is None:
            tid = nid
            nid += 1
            con.execute("INSERT INTO tokens (mint, id, first_ts) VALUES (?,?,?)", (m, tid, int(now)))
        else:
            tid = old[0]
        if not (old and old[1]):
            joined += 1
        con.execute("UPDATE tokens SET symbol=?, pool=?, dex=?, mcap=?, liq=?, vol24=?, created_ts=?, last_ts=?, "
                    "out_since=NULL, src=?, trend=?, member=1, why=NULL WHERE mint=?",
                    _numbers(m, g) + (int(now), json.dumps(src), _trend_rank(src), m))
        gate_put(m, g, kod)
        snap_put(tid, deep, g)
    leave_s = float(c["leave_after_h"]) * 3600
    for m, g, why in out_rows + [(m, g, OVER) for m, g, _w in over]:
        old = have.get(m)
        if not old:
            continue   # a candidate that did not pass: not stored
        if not old[1]:
            if old[4]:   # out of tracking by the gate, re-checked now
                if g is None or why == OVER:   # no answer this time, or no room: it waits for the next re-check
                    con.execute("UPDATE vrata SET chk=? WHERE mint=?", (int(now), m))
                else:           # a hard rule now (range, rug archive, curve): an ordinary token that left
                    con.execute("UPDATE vrata SET kod=NULL, ts=NULL, chk=NULL WHERE mint=?", (m,))
                    con.execute("UPDATE tokens SET why=? WHERE mint=?", (why, m))
            continue
        since = old[2] or int(now)
        if now - since >= leave_s:   # it leaves for a hard reason: no longer the gate's token (no slow re-check)
            con.execute("UPDATE tokens SET member=0, out_since=?, why=? WHERE mint=?", (since, why, m))
            if old[4]:
                con.execute("UPDATE vrata SET kod=NULL, ts=NULL, chk=NULL WHERE mint=?", (m,))
            left += 1
        else:
            con.execute("UPDATE tokens SET out_since=?, why=? WHERE mint=?", (since, why, m))
            if g and (g.get("deep") or {}).get("priceUsd"):   # still a member inside its grace: measured on
                snap_put(old[0], g["deep"], g)
    gate_leave_s = float(c.get("vrata_leave_h", 6)) * 3600
    gate_out = 0
    for m, g, kod in gate_rows:
        old = have.get(m)
        num = _numbers(m, g)
        why = vrata.why_text(kod)
        if not old:
            # a new candidate the gate refuses and the demo would not take: known but out of tracking from the start
            # (no snap row, not polled every pass), so the slow re-check brings it in by itself when it passes
            con.execute("INSERT INTO tokens (mint, id, first_ts, member) VALUES (?,?,?,0)", (m, nid, int(now)))
            nid += 1
            con.execute("UPDATE tokens SET symbol=?, pool=?, dex=?, mcap=?, liq=?, vol24=?, created_ts=?, out_since=?, "
                        "why=?, src=? WHERE mint=?",
                        num + (int(now), why, json.dumps((cand or {}).get(m) or {}), m))
            gate_put(m, g, kod, chk=int(now))
        elif old[1]:
            since = old[2] or int(now)
            gone = now - since >= gate_leave_s
            # the numbers are stored as for any member, so everything that reads this row sees the token as it is
            con.execute("UPDATE tokens SET symbol=?, pool=?, dex=?, mcap=?, liq=?, vol24=?, created_ts=?, last_ts=?, "
                        "out_since=?, member=?, why=? WHERE mint=?",
                        num + (int(now), since, 0 if gone else 1, why, m))
            gate_put(m, g, kod, chk=int(now) if gone else None)
            if gone:
                left += 1
                gate_out += 1
            else:
                snap_put(old[0], g.get("deep") or {}, g)
        else:   # known and out (re-checked, or rediscovered): it stays out, the reason and the numbers are fresh
            con.execute("UPDATE tokens SET mcap=?, liq=?, vol24=?, out_since=COALESCE(out_since, ?), why=? WHERE mint=?",
                        (num[3], num[4], num[5], int(now), why, m))
            gate_put(m, g, kod, chk=int(now))
    con.executemany("INSERT OR REPLACE INTO snap VALUES (" + ",".join("?" * 19) + ")", rows)
    pool_rows(con, now, pools, log)
    snaps = len(rows)
    con.commit()
    _MEM["ts"] = 0.0
    n = con.execute("SELECT COUNT(*) FROM tokens WHERE member=1").fetchone()[0]
    return {"requests": (len(want) + 29) // 30, "members": n, "joined": joined, "left": left, "snaps": snaps,
            "vrata_out": gate_out, "vrata_checked": len(recheck)}


# ---------- candles, safety, X ---------------------------------------------------------------------------------------------

def _day(now):
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def gt_kljuc(c, now):
    """The name of the day's counter. The budget is a part of it (28.12.): on the day it is lowered the old pace has already used more than
    the new one, and no candle would be asked for before midnight UTC."""
    return f"gt:{int(c['gt_day'])}:{_day(now)}"


def gt_left(con, c, now):
    """GeckoTerminal requests this collector may still make today (gt_day, sliced by the UTC hour like the other jobs)."""
    used = int(kv_get(con, gt_kljuc(c, now), 0) or 0)
    hour = time.gmtime(now).tm_hour
    return max(0, min(int(c["gt_day"]), int(c["gt_day"] * (hour + 1) / 24)) - used)


def _brzi(con, now):
    """{(mint, table)} asked for again after BRZO_S, whatever the slow paces say (28.12.). The hours of a token we have had for less than a
    day: its range starts with 41 days of history only once three of its hours also have our own price, and after a day without them it
    starts without that history for good (raspon/posao.py). And the hours and quarter hours of one that has risen SKOK_PCT in 6 or 24 h: the
    jumps are found in the hours (insajderi/events.market_events), and who traded in a short one is worked out from both the next morning."""
    out = set()
    for m, nov, skok in con.execute(
            "SELECT t.mint, (SELECT MIN(ts) FROM snap WHERE id = t.id) > ?, MAX(COALESCE(s.c6, 0), COALESCE(s.c24, 0)) >= ? FROM tokens t "
            "JOIN snap s ON s.id = t.id AND s.ts = (SELECT MAX(ts) FROM snap WHERE id = t.id) WHERE t.member = 1 AND s.ts > ?",
            (now - 86400, SKOK_PCT, now - 3600)):
        out |= {(m, "c1h")} if nov or skok else set()
        out |= {(m, "c15")} if skok else set()
    return out


def candles(con, c, now, log=print):
    """Top the members' candles up by 24 h volume within gt_pass / gt_left. Returns requests used."""
    budget = min(int(c["gt_pass"]), gt_left(con, c, now))
    if budget <= 0:
        return 0
    try:
        from event_calendar import http
        http.set_cg_job("midcap")
    except Exception:  # noqa: BLE001
        pass
    last = {(m, t): ts for m, t, ts in con.execute("SELECT mint, tbl, ts FROM fill_ts")}
    mem = con.execute("SELECT mint, pool FROM tokens WHERE member=1 AND pool IS NOT NULL ORDER BY vol24 DESC").fetchall()
    plan, brzi = [], _brzi(con, now)
    for k, (m, pool) in enumerate(mem):
        every = {"c15": c["c15_every_h_top"] if k < int(c["top_n"]) else c["c15_every_h"], "c1h": c["c1h_every_h"],
                 "c1d": c["c1d_every_h"]}
        for t in ("c1h", "c15", "c1d"):
            zadnji = last.get((m, t)) or 0
            if store.na_redu(m, now, zadnji, float(every[t]) * 3600):   # 28.12.: spread over the days by themselves
                plan.append((0 if (m, t) not in last else 1, k, m, pool, t))   # never filled first, then by volume
            elif (m, t) in brzi and zadnji and now - zadnji >= BRZO_S:   # last, so that a day of many jumps never delays the others
                plan.append((2, k, m, pool, t))
    plan.sort()
    used = 0
    # 16.11. (production 09:01-12:10 UTC: 3 passes an hour instead of 40, no hourly macro / priority line for 3 h):
    # GeckoTerminal answered 429 and every refused request waited patiently (store.gt_ohlcv: up to 4 tries x 90 s, no
    # deadline here), up to 40 requests a pass, so one pass took hours and the 90-s snapshots, the priority and the
    # macro regime stood still. The candles are a top-up, the snapshots are the job: the top-up now has gt_pass_s (30 s)
    # a pass, stops at the first refusal (the next pass, 150 s later, tries again) and a refused token is NOT marked
    # filled (it used to wait 1-6 h for its next try).
    t_end = time.monotonic() + float(c.get("gt_pass_s", 30))
    keep = store.DEADLINE[0]
    store.DEADLINE[0] = t_end
    try:
        for _new, _k, m, pool, t in plan:
            if used >= budget or time.monotonic() >= t_end:
                break
            ref0 = store.GT_STATS["refused"]
            n = store.fill(con, m, pool, now, budget - used, tables=(t,))
            used += n
            if store.GT_STATS["refused"] > ref0:
                con.commit()
                log(PREFIX + f"svijeće: GeckoTerminal zauzet (429) nakon {used} zahtjeva, nastavak u sljedećem prolazu")
                break
            con.execute("INSERT OR REPLACE INTO fill_ts VALUES (?,?,?)", (m, t, int(now)))
            con.commit()
    finally:
        store.DEADLINE[0] = keep
    if used:
        kv_put(con, gt_kljuc(c, now), int(kv_get(con, gt_kljuc(c, now), 0) or 0) + used)
        con.commit()
    return used


def _rugcheck(mint):
    if "rugcheck" in FETCH:
        return FETCH["rugcheck"](mint)
    from rugfilter import rugcheck
    return rugcheck.report(mint, ttl=3600)


def safety(con, c, now, log=print):
    """RugCheck top-10 / holders / LP for safety_pass members whose last check is older than safety_every_h."""
    from topcheck import safety as tsafety
    from veliki import provjera
    # 23.12. (health rule): the same report also carries the holders' balances the rule needs; the young tokens it
    # waits for go first, at most half of the pass, so the daily reading of the others never stops
    red = provjera.rc_red(con, now, max(1, int(c["safety_pass"]) // 2)) if int(c["safety_pass"]) > 0 else []
    last = dict(con.execute("SELECT mint, MAX(ts) FROM safety GROUP BY mint"))
    due = [(m, p) for m, p in con.execute("SELECT mint, pool FROM tokens WHERE member=1 ORDER BY vol24 DESC")
           if now - (last.get(m) or 0) >= float(c["safety_every_h"]) * 3600]
    prvi = {m for m, _p, _c in red}
    due = ([(m, p, cl) for m, p, cl in red] + [(m, p, True) for m, p in due if m not in prvi])[:int(c["safety_pass"])]
    n = 0
    for m, pool, clan in due:
        try:
            rc = _rugcheck(m)
            sm = tsafety.summarize_rc(rc, extra_pools=[pool] if pool else ())
        except Exception:  # noqa: BLE001 - RugCheck busy: the next pass
            rc = sm = None
        provjera.zapisi_rc(con, m, rc, now)
        con.commit()   # no write lock while the next report is waited for (minutes, when RugCheck is down)
        if not sm:
            continue
        if not clan:   # a token only named by a list: the rule's facts are stored, the members' table stays theirs
            n += 1
            continue
        con.execute("INSERT OR REPLACE INTO safety VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (m, int(now), sm.get("top10"), sm.get("holders"), sm.get("lp_locked"), sm.get("insiders"),
                     sm.get("dev_pct"), 1 if sm.get("mint_auth") else 0, 1 if sm.get("freeze_auth") else 0,
                     json.dumps((sm.get("danger") or [])[:5], ensure_ascii=False)))
        n += 1
    con.commit()
    return n


def safety_latest(con, mints):
    out = {}
    for m, ts, top10, holders, lp, ins, dev, ma, fa, danger in con.execute(
            "SELECT mint, MAX(ts), top10, holders, lp_locked, insiders, dev_pct, mint_auth, freeze_auth, danger "
            "FROM safety GROUP BY mint"):
        if m in mints:
            out[m] = {"ts": ts, "top10": top10, "holders": holders, "lp_locked": lp, "insiders": ins, "dev_pct": dev,
                      "mint_auth": ma, "freeze_auth": fa, "danger": json.loads(danger or "[]")}
    return out


def xmom_pass(con, c, now, log=print):
    """X momentum (scan/xmom, twitterapi.io) for the hottest members, inside the scanner's own day cap. USD spent."""
    if int(c["x_pass"]) <= 0:
        return 0.0
    try:   # 19.11. (vlasnik: influenceri i Telegram jednom u 5 dana; ops/drustveni.py): X searches only in the window
        from ops import drustveni
        if not drustveni.gate("xmom", now, log=None if log is print else log):
            return 0.0
    except ImportError:
        pass
    try:
        from kol import twapi
        from scan import store as sstore, xmom
        if not twapi.key():
            return 0.0
        scfg = sstore.config()
    except Exception:  # noqa: BLE001 - no X: nothing spent
        return 0.0
    last = dict(con.execute("SELECT mint, ts FROM xmom_ts"))
    due = [(m, s) for m, s in con.execute(
        "SELECT mint, symbol FROM tokens WHERE member=1 ORDER BY (trend IS NULL), trend, vol24 DESC")
        if now - (last.get(m) or 0) >= float(c["x_every_min"]) * 60][:int(c["x_pass"])]
    if not due:
        return 0.0
    usd = 0.0
    scon = kcon = None
    try:
        scon = sstore.connect()
        kcon = sqlite3.connect(os.path.join(ROOT, "kol.db"), timeout=30)
        kcon.executescript("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);")
        known, bots = xmom.known_handles(kcon)
        for m, sym in due:
            r = xmom.measure(m, sym, now, scon, kcon, scfg, known=known, bots=bots, log=log)
            if r is None and twapi.stoji():   # 25.12.: the source is off: the token was not measured
                break
            con.execute("INSERT OR REPLACE INTO xmom_ts VALUES (?,?)", (m, int(now)))
            if r is None:
                break
            usd += float(r.get("usd") or 0)
    except Exception as e:  # noqa: BLE001
        log(PREFIX + f"X momentum: {type(e).__name__}")
    finally:
        for x in (scon, kcon):
            if x is not None:
                x.close()
    con.commit()
    return usd


def prune(con, c, now):
    """Snap rows older than snap_keep_days, the candles as veliki/store keeps them; once an hour."""
    if now - int(kv_get(con, "prune_ts", 0) or 0) < 3600:
        return 0
    cut = int(now - float(c["snap_keep_days"]) * 86400)
    n = con.execute("DELETE FROM snap WHERE ts < ?", (cut,)).rowcount
    # a pool row goes only when a newer one already covers every snap row that is left
    con.execute("DELETE FROM snap_pool WHERE EXISTS (SELECT 1 FROM snap_pool x WHERE x.id=snap_pool.id AND "
                "x.ts > snap_pool.ts AND x.ts <= ?)", (cut,))
    store.prune(con, now)
    # 8.12.: a token the quality gate moved out of tracking keeps its candles (it returns by itself; nothing collected
    # is deleted because of the gate): only tokens that left for the older hard reasons are cleared
    gone = [m for (m,) in con.execute("SELECT mint FROM tokens WHERE member=0 AND COALESCE(out_since, 0) < ? AND mint "
                                      "NOT IN (SELECT mint FROM vrata WHERE kod IS NOT NULL)", (int(now - 30 * 86400),))]
    # 25.12.: the daily candles are copied to cuvanje.db first (ops/cuvanje.py); a token whose copy is not there keeps
    # all of its candles until the next pass
    from ops import cuvanje
    saved = cuvanje.midcap(con, gone, now)
    for m in saved:   # 30 days out of the universe: its candles go (its snap rows went with the 14 days)
        for t in ("c15", "c1h", "c1d"):
            con.execute(f"DELETE FROM {t} WHERE token=?", (m,))
    kv_put(con, "prune_ts", int(now))
    con.commit()
    return n


# ---------- one pass -------------------------------------------------------------------------------------------------------

def _count(con, now, **add):
    k = f"cnt:{_day(now)}"
    d = kv_get(con, k, {}) or {}
    for a, v in add.items():
        d[a] = round((d.get(a) or 0) + (v or 0), 5)
    kv_put(con, k, d)
    h = kv_get(con, "cnt_hour", {}) or {}
    for a, v in add.items():
        h[a] = round((h.get(a) or 0) + (v or 0), 5)
    kv_put(con, "cnt_hour", h)


def mb_day(con, path, now):
    """(size MB, growth MB a day measured over the kept hourly samples, or None)."""
    try:
        size = os.path.getsize(path) + (os.path.getsize(path + "-wal") if os.path.exists(path + "-wal") else 0)
    except OSError:
        return None, None
    hist = [x for x in (kv_get(con, "size_hist", []) or []) if now - x[0] <= 3 * 86400]
    if not hist or now - hist[-1][0] >= 3500:
        hist.append([int(now), size])
    kv_put(con, "size_hist", hist[-80:])
    if len(hist) < 2 or hist[-1][0] - hist[0][0] < 3000:
        return size / 1e6, None
    return size / 1e6, (hist[-1][1] - hist[0][1]) / 1e6 / ((hist[-1][0] - hist[0][0]) / 86400)


def hour_line(con, c, now, path, prio=None):
    h = kv_get(con, "cnt_hour", {}) or {}
    d = kv_get(con, f"cnt:{_day(now)}", {}) or {}
    n = con.execute("SELECT COUNT(*) FROM tokens WHERE member=1").fetchone()[0]
    nt = con.execute("SELECT COUNT(*) FROM tokens WHERE member=1 AND trend IS NOT NULL").fetchone()[0]
    nh, nv = (con.execute("SELECT COUNT(*) FROM tokens t JOIN vrata v ON v.mint = t.mint WHERE v.kod IS NOT NULL AND "
                          "t.member=?", (k,)).fetchone()[0] for k in (1, 0))
    size, grow = mb_day(con, path, now)
    from veliki import provjera
    kv_put(con, "cnt_hour", {})
    s = (PREFIX + f"sat: {n} midcap tokena ({c['min_mcap'] / 1e6:,.0f}M–{c['max_mcap'] / 1e6:,.0f}M, {nt} s trending "
         f"rangom), prolaza {int(h.get('passes') or 0)}, snimki {int(h.get('snaps') or 0)}, DexScreener "
         f"{int(h.get('dex') or 0)} zahtjeva (besplatno), GeckoTerminal {int(h.get('gt') or 0)} (danas "
         f"{int(d.get('gt') or 0)}/{int(c['gt_day'])}), RugCheck {int(h.get('rc') or 0)}, Jupiter {int(h.get('jup') or 0)}, X {h.get('x_usd') or 0:.3f} $ "
         f"(danas {d.get('x_usd') or 0:.3f} $); vrata kvalitete: {nh} skriveno (prati se radi učenja), {nv} izvan "
         f"praćenja; {provjera.redak(con) or 'zdravlje: još bez provjere'}; midcap.db {size or 0:,.0f} MB" +
         (f", rast ~{grow:,.1f} MB/dan" if grow is not None else ", rast: još se mjeri"))
    return s


def run_pass(now=None, log=print, path=None, force=False):
    """One collector pass (see the module text); {} when the switch is off (unless force)."""
    now = int(now or time.time())
    if not force:
        try:
            from ops import fokus
            if not fokus.on():
                return {}
        except Exception:  # noqa: BLE001
            return {}
    c = config()
    path = path or db_path()
    con = connect(path)
    out = {}
    try:
        cand = None
        if now - int(kv_get(con, "disc_ts", 0) or 0) >= float(c["discover_every_s"]):
            cand = discover(c, log)
            kv_put(con, "disc_ts", now)
            kv_put(con, "disc_n", {k: sum(1 for v in cand.values() if k in v) for k in
                                   ("dex_boost_top", "dex_boost", "dex_profile", "dex_cto", "gt_trend", "jup", "dugo",
                                    "veliki")})
            out["discovered"] = len(cand)
        out.update(snapshot(con, c, now, cand, log))
        out["gt"] = candles(con, c, now, log)
        try:   # 28.12.: the few tokens of the app's list of 20 this collector does not take, into a database of their own
            if not FETCH or "dodatni" in FETCH:
                from veliki import dodatni
                out["gt"] += dodatni.prolaz(con, c, now, log)
        except Exception as e:  # noqa: BLE001 - never the collector's problem
            log(PREFIX + f"dodatni: {type(e).__name__}: {e}")
        try:   # 23.12.: who trades and who holds the young tokens (kvaliteta/zdravlje.py), before they reach a list
            from veliki import provjera
            if not FETCH or "jup_tokens" in FETCH:   # tests replace the collector's sources: no call of their own
                out.update(provjera.prolaz(con, now, log, FETCH.get("jup_tokens"), FETCH.get("popisi")))
        except Exception as e:  # noqa: BLE001 - the verdicts stay as they were, the data is the job
            log(PREFIX + f"zdravlje: {type(e).__name__}: {e}")
        try:   # 25.12.: hourly SMA / RSI signals of the members from these candles (indicators/, hype.db ta_signals)
            if not FETCH or "signali_db" in FETCH:
                from indicators import store as signali
                out["signals"] = signali.collect(con, now, FETCH.get("signali_db"), log)
        except Exception as e:  # noqa: BLE001 - the signals are a help, the data is the job
            log(PREFIX + f"signali: {type(e).__name__}: {e}")
        out["rc"] = safety(con, c, now, log)
        out["x_usd"] = xmom_pass(con, c, now, log)
        prune(con, c, now)
        prio = None
        try:
            from veliki import prioritet
            prio = prioritet.refresh(con, now)
        except Exception as e:  # noqa: BLE001 - the order is a help, the data is the job
            log(PREFIX + f"prioritet: {type(e).__name__}: {e}")
        _count(con, now, passes=1, snaps=out.get("snaps"), dex=out.get("requests"), gt=out.get("gt"), rc=out.get("rc"),
               jup=out.get("jup"), x_usd=out.get("x_usd"))
        con.commit()
        first = not kv_get(con, "start_said", 0) or now - int(kv_get(con, "start_said", 0)) > 6 * 3600
        if now - int(kv_get(con, "hour_ts", 0) or 0) >= 3600:
            kv_put(con, "hour_ts", now)
            log(hour_line(con, c, now, path, prio))
            if prio:
                log(prioritet.line(prio, int(c["prio_top"])))
            try:   # 15.11. (vlasnik: "prati kretanje volumena najpoznatijih platformi"): the macro regime, free
                from veliki import makro
                if not FETCH or makro.FETCH:    # tests replace the collector's sources: no macro call of their own
                    makro.refresh(con, now, log)
            except Exception as e:  # noqa: BLE001 - the regime is a help, the data is the job
                log(PREFIX + f"makro: {type(e).__name__}: {e}")
            if first:
                kv_put(con, "start_said", now)
                dn = kv_get(con, "disc_n", {}) or {}
                log(PREFIX + "izvori (zadnje otkrivanje): " + ", ".join(f"{k} {v}" for k, v in dn.items()))
            con.commit()
        return out
    finally:
        con.close()
