"""Hackathon analysis (9.12., HK-ANALIZA; owner: "Imaš povijesne podatke, poveži. Nema više čekanja."): measured,
concrete conclusions for the judges' pages, from data MemeSonar already has, linked together.

What it does, in one pass over the databases (all opened read-only; this module writes only its cache file and,
10.12., the first-buyer file the token check reads, FB_NAME):

  population   every graduation of the tracker (longtail/lt2.fates: one row per token, the tracker's own death rule)
  entries      points in time at which someone could have entered: by age after bonding (AGE_ENTRIES hours), by the
               first time the market cap reaches a level (MCAP_ENTRIES $), and at a recommendation the tool actually
               recorded at the time (proposals.db proposals, paper.db demo trades; with their own timestamps)
  outcomes     x2_before_half (the price reached 2x the entry before it fell to half, within the hourly path of the
               first week), alive_24h (the tracker's death rule, 24 h after the entry) and alive_7d (alive 7 days after
               bonding, the tracker's checkpoint), counted only for graduations whose first week is over, and for
               every rule the move from the entry to the top and the price 24 h and 7 days after the entry
  factors      only information with a timestamp before the entry (FACTORS): influencer calls (kol.db), wallets we
               already tracked at the time buying (wallets.db, tracked = a score row before the entry), first buyers
               with a good record on tokens that had finished before the entry, the creator's earlier graduations and
               deaths known before the entry, steady hourly volume, free mentions (hype.db), a paid DexScreener order
               paid before the entry (hkdex.db, longtail/dexsnap.py), holder growth, sniper concentration, early
               dumping, CoinGecko trending, liquidity at graduation. A factor that cannot be observed for a token at
               its entry (no data for that period, or the data is from after the entry) is "unknown", and the token
               is left out of that factor's comparison (base and rule are counted on the same tokens)
  rules        one or two factors on top of an entry, per launchpad and outcome; Wilson 95 % intervals; a rule is
               found on the older months (n >= MIN_N, interval clear of the base rate) and checked separately on the
               newest NEWEST_DAYS days (held only when that interval is clear of the newest base rate on the same
               side). `tried` counts every combination that was measured
  boxes        3-6 short conclusions built only from held rules (and the bonding model's out-of-sample numbers)
  winners      5-8 tokens chosen by code: the largest move from a recorded recommendation or a held rule's entry to
               the top, enough data, different launch dates; each with its timeline, facts before the entry, first
               buyers with their record at that time, calls, mentions, paid orders, creator record and 1-2 lookalikes
               that started alike and died

The dict it returns is the contract with the pages (hk-ugovor, v = 1); read_cache() / write_cache() keep it next to
the tracker's database. job() runs the free DexScreener step, then compute + write_cache (run_sched.py, light).
Standard library and SQLite only; never imports the pages.
"""
import array
import bisect
import gc
import json
import math
import os
import sqlite3
import statistics
import sys
import time

if __name__ == "__main__":   # run as a file by run_sched.py: the repository root must be importable
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kol import tgout     # noqa: E402
from longtail import lt2   # noqa: E402

V = 1
CACHE_NAME = "hkanaliza.json"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = 3600
DAY = 86400
WEEK = 7 * DAY

AGE_ENTRIES = (1, 2, 6, 24)                              # hours after bonding (the first hourly close at or after)
AGE_SLACK_H = 3                                           # no trade within this many hours after the age: no entry
MCAP_ENTRIES = (100_000, 250_000, 500_000, 1_000_000)    # first hourly close at or above, within the first week
MCAP_START_S = 2 * H                                      # ... when the first close is at most this long after bonding
ALIVE7_SLACK_H = 2                                        # the hourly week ends at 167-169 h: 166 h counts
PX7_SLACK_S = 3 * H                                       # see _price_at
TOOL_SLACK_S = 2 * H                                      # a recommendation is entered at the next close within this
OUTCOMES = ("x2_before_half", "alive_24h", "alive_7d")
# 9.12. (judge audit): "alive" read as "the price held" next to a median price 7 days after the entry of 0.05x; both
# outcomes follow the tracker's death rule (still trading), so they are named that way, with their reference point
# (7 days after bonding, not after the entry: a 24 h entry has 6 days to go)
OUTCOME_LABEL = {"x2_before_half": "went 2x before halving", "alive_24h": "were still trading 24 h after the entry",
                 "alive_7d": "were still trading 7 days after bonding"}
BOX_TITLE = {"x2_before_half": "In the past: more often 2x",
             "alive_24h": "In the past: more often still trading 24 h after the entry",
             "alive_7d": "In the past: more often still trading 7 days after bonding"}
WEAK_LEAD = "The effect has weakened lately: "
MIN_N = 30            # a rule is shown only with at least this many tokens on the older months
MIN_NEW = 20          # and judged on the newest period only with at least this many there
LIFT = 1.2            # found: the rate is at least 1.2x the base (or at most 1/1.2 of it) and the interval clear of it
Z = 1.96
NEWEST_DAYS = 30
FIRST_N = 10          # first buyers per token
GOOD_PRIOR_N, GOOD_PRIOR_X2 = 3, 0.5      # a good first buyer: 3+ finished earlier tokens, half of them went 2x
DEAD_PRIOR_N, DEAD_PRIOR_SHARE = 3, 0.8   # a "dead record" first buyer: 3+ finished earlier tokens, 80 % died
TRACK_SCORE, TRACK_COPY = 40, 35          # wallets/pnl.tier: tier S / A / B
TRACK_FRESH_S = 3 * DAY   # 9.12. (second review): tier A is re-scored every 6 h, B and S every 24 h (wallets/pnl.tier),
                          # so a wallet still followed has a score row at most a day or two old
STEADY_H, STEADY_USD = 3, 5000.0
HOLDER_GROWTH = 1.5
HOLDERS_KNOWN_S = 25 * H   # 9.12. (review): holders.at_1h is the first holders-chart point at or after the first
                           # hour; a chart read with days=30 / max (older pools, deep history) has coarse points, so
                           # that point can be up to a day later: the count is known only from 25 h after bonding
SNIPER_CONC = 0.5
EARLY_DUMP = 0.5
LIQ_DEEP = 20_000.0
MENTIONS_MIN = 1
CALLER_MIN_N, CALLER_HIT = 5, 0.4           # a caller's record: 5+ measured earlier calls, 40 % doubled within 24 h
# 9.12. (review): kol.db calls.source of the reads that follow ACCOUNTS (their timelines, the stars' query, the live
# X hook and webhook), whatever the token did. The other sources search X for CHOSEN tokens: follow-ups of tokens that
# already pumped (kol_search), winners (kol_win, the retrospective backfill), trending (kol_trend), the scanner's buzz
# search (x_buzz), wallet-linked accounts (kol_nx). Their calls have earlier timestamps, but whether they are in the
# data depends on how the token did, so they never feed a call condition or a caller's record (the winners' facts
# keep them).
# 9.12. (second review): backfill_timeline is out too. The one-off KOL backfill (kol/backfill.py) searched X for winners
# (and a smaller sample of others) and then read the history of the accounts it found: those accounts were chosen for
# calling tokens that pumped. The sources left are read live from accounts chosen before the call (each round reads
# only the last hours to a day), so the coverage also starts with the live reads.
ACCOUNT_SOURCES = ("kol_timeline", "kol_stars", "x_hook", "webhook")
WINNERS_MIN, WINNERS_MAX = 5, 8
WINNER_GAP_DAYS = 5
CHUNK = 5_000
MAX_RULES_OUT = 40
MAX_MENTIONS_KEPT = 3000
MAX_TRACKED_KEPT = 500
LP_WORD = {"all": "", "pump.fun": "pump.fun ", "letsbonk": "letsbonk ", "bags": "bags "}
# 9.12. (review): DexScreener's order types in words for the timeline (an unknown type is shown as it comes)
PAID_WORD = {"tokenProfile": "token profile", "communityTakeover": "community takeover", "tokenAd": "ad",
             "trendingBarAd": "trending-bar ad", "boost": "boost"}

FACTORS = (
    ("calls1", "at least one influencer call before the entry"),
    ("calls2", "calls from 2 or more influencers before the entry"),
    ("good_caller", "a call before the entry by an influencer whose earlier calls (5+) doubled within 24 h at least "
                    "40 % of the time"),
    ("tracked_buy", "a buy by a wallet we already tracked, before the entry"),
    ("fb_good", "a first buyer whose earlier tokens went 2x at least half the time (3+ finished tokens)"),
    ("fb_dead", "3 or more first buyers whose earlier tokens mostly died"),
    ("creator_prior", "a creator who had launched an earlier graduation"),
    ("creator_dead", "a creator whose earlier graduation had already died"),
    ("steady_vol", f"at least {STEADY_USD / 1000:.0f}k $ traded in each of the last {STEADY_H} hours"),
    ("mentions", "a mention in the free X feed before the entry"),
    ("dex_paid", "a paid DexScreener order (profile, ad or boost) before the entry"),
    ("holder_growth", "holders up by half or more in the first hour"),
    # 10.12. (Helius plan, Faza 0): the label said 5 minutes; deep.sniper_summary measures the buy volume of the first
    # 30 minutes (top5_buy_share), as the tracker page says
    ("sniper_conc", "the 5 biggest buyers taking half or more of the buy volume of the first 30 minutes"),
    # 10.12. (Helius plan): the early buyers of early_dump are the first 5 minutes' buyers
    ("early_dump", "half or more of the first 5 minutes' buyers selling within 30 minutes"),
    ("trending", "a place on CoinGecko's trending list before the entry"),
    ("liq_deep", f"liquidity of {LIQ_DEEP / 1000:.0f}k $ or more at graduation"),
)
FKEYS = tuple(k for k, _l in FACTORS)
FLABEL = dict(FACTORS)
FBIT = {k: 1 << i for i, k in enumerate(FKEYS)}

# entry record: a tuple, small on purpose (tens of thousands of them)
(R_EID, R_POOL, R_TE, R_PE, R_MCAP, R_AGE, R_X2, R_A24, R_A7, R_TOP, R_TTOP, R_PX24, R_PX7, R_STEADY, R_SRC,
 R_REC_TS, R_REC_MCAP) = range(17)


# ---------- small helpers ---------------------------------------------------------------------------------------------

def wilson(k, n, z=Z):
    """(rate, lo, hi) of k successes in n, Wilson score interval; (None, None, None) for n = 0."""
    if not n:
        return None, None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    # 9.12. (review): exact at the ends; the float rounding left a lower bound of 5e-20 for 0 of n (n = 11, 44, ...),
    # and "lo > base" then found a rule at 0 % against 0 %
    return p, (0.0 if k <= 0 else max(0.0, c - h)), (1.0 if k >= n else min(1.0, c + h))


def _r(x, nd=4):
    return None if x is None else round(float(x), nd)


def _pct(x):
    # 9.12. (integration, judge read): under 1 % one decimal ("0.2 %"), so an interval never reads "0 %-0 %"
    if x is None:
        return "?"
    return f"{x * 100:.1f} %" if 0 < x < 0.01 else f"{x * 100:.0f} %"


def _money(x):
    if x is None:
        return "?"
    if x >= 1e6:
        return f"{x / 1e6:.1f}M $".replace(".0M", "M")
    return f"{x / 1e3:.0f}k $"


def _date(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else "?"


def _xs(x):
    return "?" if x is None else f"{x:.2f}x"


def _med(vals):
    v = [x for x in vals if x is not None]
    return round(statistics.median(v), 3) if v else None


def _p75(vals):
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    return round(v[min(len(v) - 1, int(math.ceil(0.75 * len(v))) - 1)], 3)


def _ro(path):
    """A read-only connection, None when the file is missing or not a database (nothing is ever created)."""
    if not path or not os.path.isfile(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    """Rows of a query, [] when the table or column is not there (or the connection is None)."""
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error as e:
        if lt2._missing(e):
            return []
        raise


def _stream(con, table, cols, where=""):
    """Yield the rows of a table in rowid chunks (never the whole table in memory); nothing when it is missing."""
    if con is None:
        return
    last = 0
    while True:
        try:
            rows = con.execute(f"SELECT rowid, {cols} FROM {table} WHERE rowid > ? {where} ORDER BY rowid LIMIT ?",
                               (last, CHUNK)).fetchall()
        except sqlite3.Error as e:
            if lt2._missing(e):
                return
            raise
        if not rows:
            return
        last = rows[-1][0]
        for r in rows:
            yield r[1:]


def _candle_groups(con, chunk=20_000):
    """(pool, [(ts, o, c, v)] with ts > 0) for every pool with candles, in pool order, read in keyset chunks of the
    primary key (pool, ts): each statement is short, so the collector can commit between them (survival.db had a
    rollback journal, where one long read held its writer back for its whole length; 10.12. (lock): it is WAL now, and
    short statements still let the collector's checkpoints keep the -wal file small). The last pool of a full chunk
    may be cut: it is not yielded there, the next chunk starts with it."""
    sql = "SELECT pool, ts, o, c, v FROM candles WHERE pool >= ? AND ts > 0 ORDER BY pool, ts LIMIT ?"
    last = ""
    while True:
        try:
            rows = con.execute(sql, (last, chunk)).fetchall()
        except sqlite3.Error as e:
            if lt2._missing(e):
                return
            raise
        if not rows:
            return
        full = len(rows) == chunk
        cut = rows[-1][0] if full else None
        if full and rows[0][0] == cut:   # one pool fills a whole chunk: read it alone, then go on after it
            yield cut, [(r[1], r[2], r[3], r[4]) for r in
                        con.execute("SELECT pool, ts, o, c, v FROM candles WHERE pool = ? AND ts > 0 ORDER BY ts",
                                    (cut,))]
            last = cut + "\x00"
            continue
        pool, grp = None, []
        for r in rows:
            if r[0] == cut:
                break
            if r[0] != pool:
                if grp:
                    yield pool, grp
                pool, grp = r[0], []
            grp.append((r[1], r[2], r[3], r[4]))
        if grp:
            yield pool, grp
        if not full:
            return
        last = cut


def _symbol(name, token=None):
    s = (name or "").split(" / ")[0].strip()
    return s[:24] if s else (token or "?")[:6]


def _slug(symbol, pool):
    # 9.12. (integration): ASCII letters and digits only (the pages' rule); "狗狗" or "Ünï" stayed in the slug
    s = "".join(ch for ch in (symbol or "").lower() if ch.isascii() and ch.isalnum())[:20] or "token"
    return f"{s}-{(pool or '')[:6].lower()}"


def _listable(wallet, hidden):
    """A wallet address may be listed: an ordinary key (on the ed25519 curve, so not a pool or program account) that is
    not one of the service / router / exchange addresses in longtail/not_shown.txt."""
    return bool(wallet) and wallet not in hidden and lt2._on_curve(wallet)


# ---------- paths and cache -------------------------------------------------------------------------------------------

def default_paths():
    p = {"survival": lt2.db_path(),
         "kol": os.environ.get("KOL_DB") or os.path.join(ROOT, "kol.db"),
         "wallets": os.environ.get("WALLET_DB") or os.path.join(ROOT, "wallets.db"),
         "hype": os.environ.get("HYPE_DB") or os.path.join(ROOT, "hype.db"),
         "paper": os.environ.get("PAPER_DB") or os.path.join(ROOT, "paper.db"),
         "proposals": None, "bond": None, "dex": None}
    try:
        from proposals import store as pstore
        p["proposals"] = pstore.db_path()
    except Exception:  # noqa: BLE001
        p["proposals"] = os.path.join(os.environ.get("DATA_DIR") or ROOT, "proposals.db")
    try:
        from bondmodel import model as bm
        p["bond"] = bm.db_path()
    except Exception:  # noqa: BLE001
        p["bond"] = None
    return p


def cache_path():
    from longtail import store
    return os.path.join(os.path.dirname(store.path()), CACHE_NAME)


def write_cache(d, path=None):
    """Write the dict atomically (a temp file, then os.replace): a reader sees the old file or the new one."""
    path = path or cache_path()
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, separators=(",", ":"), ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def read_cache(path=None):
    """The cached dict, or None when the file is missing, unreadable or of another version."""
    try:
        with open(path or cache_path(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("v") == V else None


# ---------- loading the sources (each one alone; a missing one is empty) ---------------------------------------------

def _tool_recs(paths, tokens):
    """{token: [(ts, mcap, source)]}: recommendations the tool recorded at the time (proposals, demo entries)."""
    out = {}
    pc = _ro(paths.get("proposals"))
    try:
        for tok, ts, mc in _q(pc, "SELECT token, created_ts, mcap0 FROM proposals WHERE created_ts IS NOT NULL"):
            if tok in tokens:
                out.setdefault(tok, []).append((int(ts), mc, "proposal"))
    finally:
        if pc is not None:
            pc.close()
    dc = _ro(paths.get("paper"))
    try:
        rows = _q(dc, "SELECT token, opened_ts, entry_mcap FROM trades WHERE opened_ts IS NOT NULL")
        if not rows:
            rows = [(t, ts, None) for t, ts in
                    _q(dc, "SELECT token, opened_ts FROM trades WHERE opened_ts IS NOT NULL")]
        for tok, ts, mc in rows:
            if tok in tokens:
                out.setdefault(tok, []).append((int(ts), mc, "demo"))
    finally:
        if dc is not None:
            dc.close()
    for v in out.values():
        v.sort()
    return out


class _FB(tuple):
    """The first buyers of one pool, compact: (wallets as a tuple, their first buy times as an array). Iterating it
    gives (wallet, ts) pairs."""

    def __new__(cls, wallets, times):
        return tuple.__new__(cls, (wallets, times))

    def __iter__(self):
        return zip(tuple.__getitem__(self, 0), tuple.__getitem__(self, 1))

    def __len__(self):
        return len(tuple.__getitem__(self, 0))

    def __bool__(self):
        return len(self) > 0


def _row_kind_ok(src, usd):
    """10.12. (review): whether an early_trades row belongs to the read a pool's first buyers come from. A Helius row
    (usd NULL, as longtail/firstbuyers.py writes it) names the owner of the token account; a CoinGecko row (usd set,
    deep.trade_row) the signer of the transaction. One pool can hold both (an older incomplete CoinGecko read next to
    a Helius read, or a Helius read stopped at its page cap and then a complete CoinGecko read), and mixing the two
    could hold one buyer twice under two addresses and push out the real 10th. src 'helius': Helius rows only;
    'gecko': CoinGecko rows only; 'trades' (or unknown): every row (no Helius read was ever stored for such a pool)."""
    if src in ("helius", "chain"):   # 22.12.: 'chain' = the same reading through the public node (longtail/prvi.py)
        return usd is None
    if src == "gecko":
        return usd is not None
    return True


def _first_buyers(lcon, pools, src=None):
    """{pool: [(wallet, ts)]}: the first FIRST_N distinct buyers of each pool (early_trades, read in rowid chunks).
    A pool's rows are written together by one sniper read, so a pool is finished once it has not appeared for two
    chunks; at most a few thousand pools are open at once. src ({pool: source} of _fb_src): only the rows of the read
    the first buyers come from (_row_kind_ok)."""
    out, open_, seen_at, k = {}, {}, {}, 0
    names = {}     # one string per first buyer, however many tokens it was first in
    src = src or {}

    def close(p):
        d = open_.pop(p)
        seen_at.pop(p, None)
        first = sorted(d.items(), key=lambda x: (x[1], x[0]))[:FIRST_N]
        out[p] = _FB(tuple(names.setdefault(w, w) for w, _t in first), array.array("q", (int(t) for _w, t in first)))

    n = 0
    for pool, wallet, ts, side, usd in _stream(lcon, "early_trades", "pool, wallet, ts, side, usd"):
        n += 1
        if n % CHUNK == 0:
            k += 1
            for p in [p for p, c in seen_at.items() if c < k - 1]:
                close(p)
        if side != "buy" or pool not in pools or not wallet or ts is None or not _row_kind_ok(src.get(pool), usd):
            continue
        d = open_.get(pool)
        if d is None:
            d = open_[pool] = dict(out.pop(pool, ()))   # a pool seen again later: merge
        if wallet not in d or ts < d[wallet]:
            d[wallet] = ts
        seen_at[pool] = k
    for p in list(open_):
        close(p)
    return out


def _fb_pools(lcon, pools):
    """9.12. (second review): the pools whose early-trades read reached back to the graduation (snipers.complete = 1).
    The trades API pages from the newest trade back; a read that stopped earlier saw only the later part of the first
    30 minutes (or none of it), so its "first buyers" are not the first buyers. Those reads are left out everywhere:
    the first-buyer conditions, the records, and the public wallets list.
    10.12. (Helius plan): also every pool whose first buyers were read on their own (table fb_read, status 'ok': the
    first 10 buyers from the CoinGecko read that reached the graduation, or from Solana's history read oldest first
    from the bonding moment). 'partial', 'empty' and 'error' reads are left out like an incomplete trades read."""
    return set(_fb_src(lcon, pools))


def _fb_src(lcon, pools):
    """{pool: where its first buyers come from} for the pools of _fb_pools: fb_read.src ('gecko', 'helius') of an
    'ok' row, or 'trades' (every trade of the first 30 minutes was stored, snipers.complete = 1) for a pool without an
    fb_read row. 10.12. (review): a pool's fb_read row decides whenever it has one: a complete CoinGecko read of
    8.12.-10.12. stored no rows (the raw trades were paused), so firstbuyers.py reads it from Helius, and a 'partial'
    read there (its page cap came before the 10th buyer) holds only the first few buyers; its complete snipers row
    must not make them count as the first 10."""
    out = {r[0]: "trades" for r in _q(lcon, "SELECT pool FROM snipers WHERE complete = 1") if r[0] in pools}
    for pool, src, status in _q(lcon, "SELECT pool, src, status FROM fb_read"):
        if pool not in pools:
            continue
        if status == "ok":
            out[pool] = src or "?"
        else:
            out.pop(pool, None)
    return out


def _fb_read_counts(lcon, pools):
    """{status: pools} of the first-buyer reads (fb_read) among the graduations: the inventory says how many reads
    found nothing ('empty') next to how many found buyers."""
    out = {}
    for pool, status in _q(lcon, "SELECT pool, status FROM fb_read"):
        if pool in pools:
            out[status or "?"] = out.get(status or "?", 0) + 1
    return out


def _sniper_rows(lcon):
    """{pool: (top5_share, sold_share, complete, src)} for sniper_conc and early_dump. 10.12. (Helius plan): a trades
    read that reached the graduation (snipers.complete = 1, src 'trades') first; for a pool without one, the summary of
    its first 30 minutes read from Solana's history (early30, status 'ok': the whole window read; src 'early30'), which
    longtail/firstbuyers.py writes with the formula of deep.snipers (the early30 note in longtail/store.py; top5_share:
    the 5 largest buyers' share of the buy volume of the first 30 minutes; sold30_share: the share of the first 5
    minutes' buyers who sold within the first 30 minutes). An incomplete trades read stays as it was (complete = 0:
    never a condition). Both tables are small (one row per pool, read by primary key order), so this adds no scan of
    the trades."""
    out = {r[0]: (r[1], r[2], r[3], "trades") for r in
           _q(lcon, "SELECT pool, top5_buy_share, sold_30m_share, complete FROM snipers")}
    for pool, top5, sold in _q(lcon, "SELECT pool, top5_share, sold30_share FROM early30 WHERE status = 'ok'"):
        old = out.get(pool)
        if old is None or not old[2]:
            out[pool] = (top5, sold, 1, "early30")
    return out


# ---------- the first buyers for the token check (10.12., Helius plan) ------------------------------------------------
# The check (longtail/check.py) shows a graduation's first 10 buyers and each one's earlier record. early_trades has no
# index on pool (millions of rows), so the web process never looks a pool up there: the hourly job writes what it
# already computed (the first buyers of every graduation and each wallet's finished tokens) into a small file of its
# own next to its cache, read by primary key. Only rows newer than the file (pools read since the last compute) are
# looked up in early_trades by the check, in a bounded rowid range (check.FRESH_ROWS).
FB_NAME = "hkfirstbuyers.db"
FB_V = 1
FB_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE fb (pool TEXT, rank INTEGER, wallet TEXT, ts INTEGER, PRIMARY KEY (pool, rank)) WITHOUT ROWID;
CREATE TABLE rec (wallet TEXT, fin_ts INTEGER, pool TEXT, x2 INTEGER, dead INTEGER, PRIMARY KEY (wallet, fin_ts, pool))
  WITHOUT ROWID;
"""


def fb_path(db=None):
    """Next to the tracker's database (db: its file; None = as the pages resolve it, lt2.db_path), the real folder on
    both sides like lt2.cache_path."""
    return os.path.join(os.path.dirname(os.path.realpath(db or lt2.db_path())) or ".", FB_NAME)


STALE_TMP_S = 3600   # a write takes about a second; an older temp file is one a killed process left behind


def _drop_stale_tmp(path, now=None):
    """10.12. (review): remove the temp files of first-buyer writes that never finished (the container killed during a
    write; one is about 30 MB, and disk is short since 8.12.). Only files older than STALE_TMP_S, so a write running
    in another process at the same moment keeps its own. Never raises."""
    import glob
    now = now or time.time()
    for f in glob.glob(glob.escape(path) + ".*.tmp"):
        try:
            if now - os.path.getmtime(f) > STALE_TMP_S:
                os.remove(f)
        except OSError:
            pass


def write_fb(payload, path=None):
    """Write the first-buyer file atomically (a temp file, then os.replace). payload: {"computed", "mark" (the largest
    early_trades rowid when the stream began), "first_buyers" {pool: _FB}, "src" {pool: source}, "fates" {pool:
    (created_ts, x2, dead)}}. A token's outcome is stored only once its first week is over (fin_ts <= computed), so a
    wallet's record never counts a token still in its first week. Returns the path."""
    path = path or fb_path()
    tmp = f"{path}.{os.getpid()}.tmp"
    done = int(payload.get("computed") or time.time())
    _drop_stale_tmp(path)
    try:
        if os.path.exists(tmp):
            os.remove(tmp)
        con = sqlite3.connect(tmp)
        try:
            con.executescript(FB_SCHEMA)
            fbs, fates = payload.get("first_buyers") or {}, payload.get("fates") or {}
            con.executemany("INSERT INTO fb VALUES (?,?,?,?)",
                            ((p, i, w, int(t)) for p, fb in fbs.items() for i, (w, t) in enumerate(fb)))
            rec = []
            for p, fb in fbs.items():
                f = fates.get(p)
                if not f or f[0] is None or f[0] + WEEK > done:
                    continue
                rec.extend((w, int(f[0] + WEEK), p, int(bool(f[1])), int(bool(f[2]))) for w, _t in fb)
            con.executemany("INSERT OR IGNORE INTO rec VALUES (?,?,?,?,?)", rec)
            srcs = payload.get("src") or {}
            con.executemany("INSERT INTO meta VALUES (?,?)",
                            [("v", str(FB_V)), ("computed", str(done)), ("mark", str(int(payload.get("mark") or 0))),
                             ("pools", str(len(fbs))), ("src", json.dumps({k: sum(1 for p in fbs if srcs.get(p) == k)
                                                                         for k in sorted(set(srcs.values()))}))])
            con.commit()
        finally:
            con.close()
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def _source_col(con):
    """True when kol.db calls has its source column (every kol.db the collector made since it began)."""
    return bool(con is not None and any(r[1] == "source" for r in _q(con, "PRAGMA table_info(calls)")))


def _calls(paths, tokens):
    """({token: [(ts, handle, mcap)]} of calls read from accounts (ACCOUNT_SOURCES: the call conditions),
    {token: [(ts, handle, mcap)]} of every call (the winners' facts), coverage_from_ts of the account reads) of
    influencer calls (kol.db, kind 'call')."""
    con = _ro(paths.get("kol"))
    acct, every, first, names = {}, {}, None, {}
    try:
        has_src = _source_col(con)
        for tok, ts, handle, mc, src in _stream(con, "calls", "token, ts, handle, mcap0, " +
                                                ("source" if has_src else "NULL"), "AND kind = 'call'"):
            if ts is None or tgout.is_tg(handle):   # Telegram channels are out of every calculation (19.11.)
                continue
            by_acct = not has_src or src in ACCOUNT_SOURCES
            if by_acct:
                first = ts if first is None else min(first, ts)
            if tok in tokens:
                c = (int(ts), names.setdefault(handle or "", handle or ""), mc)
                every.setdefault(tok, []).append(c)
                if by_acct:
                    acct.setdefault(tok, []).append(c)
    finally:
        if con is not None:
            con.close()
    for d in (acct, every):
        for v in d.values():
            v.sort()
    return acct, every, first


class _Callers:
    """Each influencer's record as known at a moment: its calls measured 24 h after the call (kol.db max24, the
    return to the highest price within 24 h), counted only once those 24 h were over. Sorted arrays per handle."""

    def __init__(self):
        self.by = {}

    def add(self, handle, known_ts, hit):
        """Calls of one handle must come in time order."""
        v = self.by.get(handle)
        if v is None:
            v = self.by[handle] = (array.array("q"), array.array("i", [0]))
        v[0].append(int(known_ts))
        v[1].append(v[1][-1] + (1 if hit else 0))

    def at(self, handle, ts):
        """(n, hits) of the handle's calls whose 24 h were over before ts."""
        v = self.by.get(handle)
        if not v:
            return 0, 0
        j = bisect.bisect_left(v[0], ts)
        return j, v[1][j]


def _callers(paths):
    """_Callers from every measured call of kol.db (any token) read from accounts (ACCOUNT_SOURCES: a search for a
    token that already pumped would make its callers look good), in one ordered pass over its (handle, ts) index;
    calls whose measured path is not trusted (bad) are left out."""
    out = _Callers()
    con = _ro(paths.get("kol"))
    if con is None:
        return out
    try:
        src = (" AND source IN (" + ",".join("?" * len(ACCOUNT_SOURCES)) + ")") if _source_col(con) else ""
        args = ACCOUNT_SOURCES if src else ()
        for sql in ("SELECT handle, ts, max24 FROM calls WHERE kind = 'call' AND max24 IS NOT NULL "
                    "AND (bad IS NULL OR bad = '')" + src + " ORDER BY handle, ts",
                    "SELECT handle, ts, max24 FROM calls WHERE kind = 'call' AND max24 IS NOT NULL" + src +
                    " ORDER BY handle, ts"):
            try:
                cur = con.execute(sql, args)
            except sqlite3.Error as e:
                if lt2._missing(e):
                    continue
                raise
            for h, ts, m in cur:
                if h and ts is not None and not tgout.is_tg(h):
                    out.add(h, ts + DAY, m >= 1.0)
            break
    finally:
        con.close()
    return out


class _Tracking:
    """9.12. (second review): when each wallet was followed, from its score rows (wallets.db wallet_pnl, one row per
    scoring run), fed in (wallet, ts) order. A trade counts as made by a tracked wallet only while the wallet's latest
    score row before it was good (tier S / A / B) and at most TRACK_FRESH_S old. "A good score at any earlier time" was
    not enough: a wallet that dropped out is re-scored only when it is seen again, often as an early buyer of a token
    that pumped, and that re-score fetches the trades of the whole gap, so a buy from the gap is in the data because of
    how the token did. Per wallet one array of (start, end] pairs, ascending and disjoint."""

    def __init__(self):
        self.by = {}
        self.first = {}       # wallet -> its first good score row (the wallets list's "tracked")
        self._w = None
        self._prev = None     # (ts, good) of the wallet's previous row

    def add(self, wallet, ts, score, copy_score):
        good = (score or 0) >= TRACK_SCORE or (copy_score or 0) >= TRACK_COPY
        ts = int(ts)
        if wallet != self._w:
            self._flush()
            self._w = wallet
        if self._prev is not None and self._prev[1]:
            self._period(self._prev[0], min(ts, self._prev[0] + TRACK_FRESH_S))
        if good and wallet not in self.first:
            self.first[wallet] = ts
        self._prev = (ts, good)

    def _flush(self):
        if self._w is not None and self._prev is not None and self._prev[1]:
            self._period(self._prev[0], self._prev[0] + TRACK_FRESH_S)
        self._prev = None

    def _period(self, start, end):
        v = self.by.get(self._w)
        if v is None:
            v = self.by[self._w] = array.array("q")
        if v and v[-1] >= start:
            v[-1] = max(v[-1], end)
        else:
            v.extend((start, end))

    def done(self):
        self._flush()
        self._w = None
        return self

    def at(self, wallet, ts):
        """True when the wallet was followed at ts: after a good score row, while it was the latest and fresh."""
        v = self.by.get(wallet)
        return bool(v) and bisect.bisect_left(v, ts) % 2 == 1

    def __bool__(self):
        return bool(self.by)


def _tracked_scan(rows, tokens, tracking, keep=None):
    """One pass over wallet_trades rows (wallet, ts, mint, sol, kind). Only trades of the population's tokens made
    while the wallet was tracked (_Tracking.at) count. Returns (coverage_from_ts, {token: [first_buy_ts, n_trades]},
    {token: [(ts, wallet, side, sol)]} for the tokens in `keep` only, at most MAX_TRACKED_KEPT each)."""
    first, firsts, trades = None, {}, {}
    for w, ts, mint, sol, kind in rows:
        if ts is None:
            continue
        first = ts if first is None else min(first, ts)
        if mint not in tokens:
            continue
        if not tracking.at(w, ts):
            continue
        ts = int(ts)
        v = firsts.get(mint)
        if v is None:
            v = firsts[mint] = [None, 0]
        v[1] += 1
        if kind == "buy" and (v[0] is None or ts < v[0]):
            v[0] = ts
        if keep is not None and mint in keep:
            lst = trades.setdefault(mint, [])
            if len(lst) < MAX_TRACKED_KEPT:
                lst.append((ts, w, "buy" if kind == "buy" else "sell", round(sol, 4) if sol is not None else None))
    for lst in trades.values():
        lst.sort()
    return first, firsts, trades


def _tracking(con):
    """_Tracking from wallet_pnl in one ordered pass over its primary key (wallet, ts); rows are not kept."""
    trk = _Tracking()
    if con is None:
        return trk
    try:
        cur = con.execute("SELECT wallet, ts, score, copy_score FROM wallet_pnl WHERE ts IS NOT NULL "
                          "ORDER BY wallet, ts")
    except sqlite3.Error as e:
        if lt2._missing(e):
            return trk
        raise
    for w, ts, sc, cs in cur:
        trk.add(w, ts, sc, cs)
    return trk.done()


def _tracked(paths, tokens):
    """(_Tracking, {token: [first_buy_ts, n_trades]}, coverage_from_ts): when each wallet was followed (its score rows,
    wallets/pnl.tier S / A / B) and, per token of the population, the first buy made while a wallet was followed (the
    factor needs no more; the winners' trades are read again by _tracked_trades)."""
    con = _ro(paths.get("wallets"))
    trk, firsts, first = _Tracking(), {}, None
    try:
        trk = _tracking(con)
        if trk:
            first, firsts, _t = _tracked_scan(_stream(con, "wallet_trades", "wallet, ts, mint, sol, kind"),
                                              tokens, trk)
            # 9.12. (second review): a wallet's history read at its first scoring reaches back before any wallet
            # was followed; graduations from before the first good score row are unknown, not "no tracked buy"
            if first is not None and trk.first:
                first = max(first, min(trk.first.values()))
    finally:
        if con is not None:
            con.close()
    return trk, firsts, first


def _tracked_trades(paths, keep, tracking):
    """{token: [(ts, wallet, side, sol)]}: the tracked wallets' trades of a few tokens (the winners), one more pass."""
    con = _ro(paths.get("wallets"))
    if con is None:
        return {}
    try:
        if not keep or not tracking:
            return {}
        return _tracked_scan(_stream(con, "wallet_trades", "wallet, ts, mint, sol, kind"), set(keep), tracking,
                             set(keep))[2]
    finally:
        con.close()


def _mentions(paths, tokens):
    """({token: [ts]}, coverage_from_ts): posts that named the token's address in the free X feed we already read
    (hype.db kol_mentions, the monitored accounts' webhook). 9.12. (second review): Telegram channel posts
    (tg_mentions) are left out, like every Telegram call: out of every calculation since 19.11. (owner, kol/tgout.py)."""
    con = _ro(paths.get("hype"))
    out, first = {}, None
    try:
        for ts, ca, handle in _stream(con, "kol_mentions", "ts, ca, handle"):
            if ts is None or tgout.is_tg(handle):
                continue
            first = ts if first is None else min(first, ts)
            if ca in tokens:
                v = out.setdefault(ca, [])
                if len(v) < MAX_MENTIONS_KEPT:
                    v.append(int(ts))
    finally:
        if con is not None:
            con.close()
    for v in out.values():
        v.sort()
    return out, first


def _dex(paths):
    """({token: [(paid_ts, kind)]} for tokens whose orders were read, {token: read_ts}, {token: snapshot dict},
    collecting info). 9.12. (review): the read time too, since an answer lists only the orders paid until then."""
    from longtail import dexsnap
    con = _ro(paths.get("dex"))
    paid, read, snaps, info = {}, {}, {}, {"since": None, "read": 0, "snaps": 0}
    try:
        # 9.12. (second review): the time of the stored answer (ok_ts), not of a later failed attempt (read_ts)
        sql = ("SELECT token, orders, boosts, COALESCE(ok_ts, read_ts) FROM dex_orders WHERE status = 'ok'"
               if any(r[1] == "ok_ts" for r in _q(con, "PRAGMA table_info(dex_orders)")) else
               "SELECT token, orders, boosts, read_ts FROM dex_orders WHERE status = 'ok'")
        for tok, o, b, rts in _q(con, sql):
            paid[tok] = dexsnap.paid_times(o, b)
            read[tok] = rts
        for r in _q(con, "SELECT token, kind, ts, website, x, telegram, boosts, profile FROM dex_snap ORDER BY ts"):
            snaps.setdefault(r[0], {})[r[1]] = {"ts": r[2], "website": r[3], "x": r[4], "telegram": r[5],
                                               "boosts": r[6], "profile": r[7]}
        s = _q(con, "SELECT value FROM kv WHERE key='since'")
        info = {"since": int(s[0][0]) if s else None, "read": len(paid), "snaps": len(snaps)}
    finally:
        if con is not None:
            con.close()
    return paid, read, snaps, info


def _bond(paths):
    p = paths.get("bond")
    if not p or not os.path.isfile(p):
        return {}
    try:
        from bondmodel import model as bm
        return bm.latest(p)
    except Exception:  # noqa: BLE001
        return {}


# ---------- one pool's entries ----------------------------------------------------------------------------------------

def _price_at(pts, target, dead_ts, slack=0):
    """The last close at or before `target` when the path reaches it (or the token was dead by then), else None.
    slack: the path may end this many seconds before the target (the hourly week ends at 167-169 h after bonding, so
    "7 days after an entry 1 h after bonding" is its last close; a later entry reads the day candles instead)."""
    if not pts:
        return None
    if pts[-1][0] < target - slack and not (dead_ts is not None and dead_ts <= target):
        return None
    i = bisect.bisect_right([p[0] for p in pts], target) - 1
    return pts[i][1] if i >= 0 else None


def _outcomes(pts, i, created, f, a):
    """The outcome part of an entry record at point i of the path."""
    te, pe = pts[i][0], pts[i][1]
    ev, known = f["event"], f["known_h"]
    dead_ts = created + ev * H if ev is not None else None
    top, t_top, x2 = pe, te, None
    for t, cl, _v in pts[i + 1:]:
        if t > te + WEEK:
            break
        if cl > top:
            top, t_top = cl, t
        if x2 is None:
            if cl >= 2 * pe:
                x2 = True
            elif cl <= 0.5 * pe:
                x2 = False
    if x2 is None and (f.get("fin") or dead_ts is not None or pts[-1][0] >= te + WEEK):
        x2 = False

    if ev is not None:
        a24, a7 = ev > a + 24, ev > 168
    else:
        a24 = True if (known or 0) >= a + 24 else None
        a7 = True if (known or 0) >= 168 - ALIVE7_SLACK_H else None
    return (x2, a24, a7, round(top / pe, 4), t_top,
            _price_at(pts, te + DAY, dead_ts), _price_at(pts, te + WEEK, dead_ts, PX7_SLACK_S))


def _steady(pts, i, created):
    """Each of the STEADY_H hours before the entry traded at least STEADY_USD (an hour without a candle traded 0);
    None when the token was younger than that at the entry."""
    te = pts[i][0]
    if te - created < STEADY_H * H:
        return None
    vol = {}
    for t, _c, v in pts[max(0, i - STEADY_H - 1):i + 1]:
        vol[t] = v or 0
    return all(vol.get(te - k * H, 0) >= STEADY_USD for k in range(STEADY_H))


def _pool_entries(f, meta, c, recs):
    """Entry records of one pool from its hourly candles c = [(ts, o, c, v)] (ts > 0, ascending)."""
    created = f["created_ts"]
    p0 = (meta.get("price0") if meta else None) or c[0][1]
    if not p0 or not created:
        return []
    f0 = (meta.get("fdv0") if meta else None) or p0 * 1e9
    supply = f0 / p0
    pts = [(ts + H, cl, v) for ts, _o, cl, v in c if cl is not None and cl > 0]
    if not pts:
        return []
    ev = f["event"]
    dead_ts = created + ev * H if ev is not None else None
    out = []

    def add(eid, i, src=None, rec_ts=None, rec_mc=None):
        te = pts[i][0]
        if dead_ts is not None and dead_ts <= te:
            return
        a = (te - created) / H
        o = _outcomes(pts, i, created, f, a)
        out.append((eid, f["pool"], te, pts[i][1], pts[i][1] * supply, round(a, 3), *o, _steady(pts, i, created),
                    src, rec_ts, rec_mc))

    times = [p[0] for p in pts]
    for a in AGE_ENTRIES:
        i = bisect.bisect_left(times, created + a * H)
        if i < len(pts) and pts[i][0] - created <= (a + AGE_SLACK_H) * H:
            add(f"age_{a}h", i)
    # 9.12. (second review): "the first time it reached a level" is known only when the hourly path starts at the
    # bonding; a path that starts later may have crossed the level (and fallen back, or died) before it begins
    starts = pts[0][0] - created <= MCAP_START_S
    for lvl in MCAP_ENTRIES:
        if f0 >= lvl or not starts:
            continue
        for i, (t, cl, _v) in enumerate(pts):
            if t - created > WEEK:
                break
            if cl * supply >= lvl:
                add(f"mcap_{lvl // 1000}k", i)
                break
    for ts, mc, src in recs or []:
        at = max(ts, created)
        i = bisect.bisect_left(times, at)
        if i < len(pts) and pts[i][0] - at <= TOOL_SLACK_S:
            add("tool", i, src, ts, mc)
            break                     # the first recorded recommendation of the token
    return out


def _entry_label(eid):
    if eid == "tool":
        return {"kind": "tool", "value": None, "label": "at a recommendation the tool recorded at the time"}
    if eid.startswith("age_"):
        h = int(eid[4:-1])
        return {"kind": "age", "value": h, "label": f"still trading {h} h after bonding"}
    k = int(eid[5:-1])
    return {"kind": "mcap", "value": k * 1000, "label": f"that first reached {_money(k * 1000)} market cap"}


# ---------- factors at the entry (point in time) ----------------------------------------------------------------------

class _Prior:
    """A wallet's record as first buyer, by the time each token's first week was over (when its outcome was known).

    Compact on purpose (tens of thousands of wallets): tokens are numbered in the order their week ended (fin holds
    the times), and each wallet has ONE array of packed integers, k << 40 | x2 so far << 20 | dead so far, ascending
    in k, so a bisect gives the count and the two running sums at any moment."""

    def __init__(self):
        self.raw = []
        self.fin = array.array("q")
        self.by = {}

    def add(self, wallet, finish_ts, x2, dead):
        """One token of one wallet, in any order (freeze() before at())."""
        self.raw.append((int(finish_ts), bool(x2), bool(dead), wallet))

    def add_token(self, finish_ts, x2, dead, wallets):
        """One token and its first buyers, fed in the order the tokens' weeks ended (no freeze() needed)."""
        k = len(self.fin)
        self.fin.append(int(finish_ts))
        for w in wallets:
            v = self.by.get(w)
            if v is None:
                v = self.by[w] = array.array("q")
            px = (v[-1] >> 20) & 0xFFFFF if v else 0
            pd = v[-1] & 0xFFFFF if v else 0
            v.append((k << 40) | ((px + (1 if x2 else 0)) << 20) | (pd + (1 if dead else 0)))

    def freeze(self):
        for t, x2, dead, w in sorted(self.raw, key=lambda r: r[0]):
            self.add_token(t, x2, dead, (w,))
        self.raw = []

    def at(self, wallet, ts):
        """(n, x2, dead) of tokens it first-bought whose first week ended before ts."""
        v = self.by.get(wallet)
        if not v:
            return 0, 0, 0
        j = bisect.bisect_left(v, bisect.bisect_left(self.fin, ts) << 40)
        if not j:
            return 0, 0, 0
        p = v[j - 1]
        return j, (p >> 20) & 0xFFFFF, p & 0xFFFFF


def _creator_index(fates):
    """{creator: sorted [(created_ts, death_ts or None, rug_known_ts or None)]}."""
    by = {}
    for f in fates.values():
        if f.get("creator"):
            d = f["created_ts"] + f["event"] * H if f["event"] is not None else None
            rug = f["created_ts"] + 6 * H if f.get("rug") else None
            by.setdefault(f["creator"], []).append((f["created_ts"], d, rug))
    for v in by.values():
        v.sort()
    return by


def _creator_at(cidx, f, te):
    """(launched, died, rugs) of the creator's other graduations as known at te (created, died, rug read before te)."""
    v = cidx.get(f.get("creator") or "")
    if not v:
        return None
    n = died = rugs = 0
    for created, d, rug in v:
        if created >= f["created_ts"] or created >= te:
            continue
        n += 1
        died += 1 if d is not None and d < te else 0
        rugs += 1 if rug is not None and rug < te else 0
    return n, died, rugs


def _factors(rec, f, ctx):
    """{factor key: True / False / None (unknown at the entry)} for one entry record."""
    te, created, pool, tok = rec[R_TE], f["created_ts"], f["pool"], f["token"]
    out = {}
    # influencer calls (kol.db): known from the first stored call on
    cfrom = ctx["calls_from"]
    if cfrom is not None and created >= cfrom:
        cl = [c for c in ctx["calls"].get(tok, ()) if c[0] < te]
        out["calls1"] = len(cl) >= 1
        out["calls2"] = len({c[1] for c in cl}) >= 2
        good = False
        for _t, h, _m in cl:
            n, hits = ctx["callers"].at(h, te)
            if n >= CALLER_MIN_N and hits / n >= CALLER_HIT:
                good = True
                break
        out["good_caller"] = good
    tfrom = ctx["tracked_from"]
    if tfrom is not None and created >= tfrom:
        fbuy = (ctx["tracked_first"].get(tok) or (None, 0))[0]   # made while the wallet was already tracked
        out["tracked_buy"] = fbuy is not None and fbuy < te
    fb = ctx["first_buyers"].get(pool)
    if fb and te >= created + 1800:          # the first 30 minutes are over: the first buyers are known
        good = dead = 0
        for w, _ts in fb:
            n, x2, d = ctx["prior"].at(w, te)
            if n >= GOOD_PRIOR_N and x2 / n >= GOOD_PRIOR_X2:
                good += 1
            if n >= DEAD_PRIOR_N and d / n >= DEAD_PRIOR_SHARE:
                dead += 1
        out["fb_good"] = good >= 1
        out["fb_dead"] = dead >= 3
    if f.get("creator"):
        c = _creator_at(ctx["creators"], f, te)
        if c is not None:
            out["creator_prior"] = c[0] >= 1
            out["creator_dead"] = c[1] >= 1
    if rec[R_STEADY] is not None:
        out["steady_vol"] = bool(rec[R_STEADY])
    mfrom = ctx["mentions_from"]
    if mfrom is not None and created >= mfrom:
        m = ctx["mentions"].get(tok, ())
        out["mentions"] = bisect.bisect_left(m, te) >= MENTIONS_MIN
    paid = ctx["dex_paid"].get(tok)
    if paid is not None:
        # 9.12. (review): an answer lists the orders paid until it was read; read before the entry with nothing paid
        # by then, an order paid between the read and the entry is unseen: unknown, not "no"
        rts = (ctx.get("dex_read") or {}).get(tok)
        if any(t < te for t, _k in paid):
            out["dex_paid"] = True
        elif rts is None or rts >= te:
            out["dex_paid"] = False
    hd = ctx["holders_full"].get(pool)
    if hd and hd[0] and hd[1] is not None and te >= created + HOLDERS_KNOWN_S:
        out["holder_growth"] = hd[1] / hd[0] >= HOLDER_GROWTH
    sn = ctx["snipers"].get(pool)
    if sn and sn[2] and te >= created + 1800:
        if sn[0] is not None:
            out["sniper_conc"] = sn[0] >= SNIPER_CONC
        if sn[1] is not None:
            out["early_dump"] = sn[1] >= EARLY_DUMP
    tr = ctx["trending_cov"]
    if tr and tr[0] <= created <= tr[1]:
        t1 = ctx["trending"].get(pool)
        out["trending"] = t1 is not None and t1 < te
    liq = ctx["liq0"].get(pool)
    if liq is not None and liq[1] < te:
        out["liq_deep"] = liq[0] >= LIQ_DEEP
    return out


def _masks(fv):
    fm = om = 0
    for k, v in fv.items():
        if v is None:
            continue
        om |= FBIT[k]
        if v:
            fm |= FBIT[k]
    return fm, om


# ---------- rules -----------------------------------------------------------------------------------------------------

def _combos():
    out = [(k,) for k in FKEYS]
    for i, a in enumerate(FKEYS):
        for b in FKEYS[i + 1:]:
            out.append((a, b))
    return out


def _count(groups, need, period, oi):
    """(n_with, k_with, n_base, k_base) over the aggregated keys for one factor set and outcome index."""
    nw = kw = nb = kb = 0
    for (per, om, fm, outs), cnt in groups.items():
        if per != period or (om & need) != need:
            continue
        o = outs[oi]
        if o is None:
            continue
        nb += cnt
        kb += cnt if o else 0
        if (fm & need) == need:
            nw += cnt
            kw += cnt if o else 0
    return nw, kw, nb, kb


def _rule_text(lp, eid, fac, outcome, n, rate, lo, hi, base_n, base_rate):
    lab = _entry_label(eid)["label"]
    who = f"{LP_WORD.get(lp, lp + ' ')}tokens {lab}"
    if fac:
        who += " with " + " and ".join(FLABEL[k] for k in fac)
    return (f"In the past, {who} {OUTCOME_LABEL[outcome]} in {_pct(rate)} of cases (n = {n:,}; 95 % interval "
            f"{_pct(lo)}-{_pct(hi)}), against {_pct(base_rate)} for all such tokens (n = {base_n:,}).")


def _newest_text(r, nd=NEWEST_DAYS):
    """9.12. (judge audit): a rule's sentence on the newest period alone (what someone acting now should expect), from
    the rule dict's own fields, worded like its text; None when the newest period has too few tokens."""
    w = r.get("newest") or {}
    if (w.get("n") or 0) < MIN_NEW or w.get("rate") is None or w.get("base_rate") is None:
        return None
    lp = r.get("launchpad") or "all"
    who = f"{LP_WORD.get(lp, lp + ' ')}tokens {(r.get('entry') or {}).get('label') or ''}".rstrip()
    fl = [f.get("label") for f in r.get("factors") or [] if f.get("label")]
    if fl:
        who += " with " + " and ".join(fl)
    o = r.get("outcome") or {}
    lab = o.get("label") or OUTCOME_LABEL.get(o.get("key"), "")
    band = f"; 95 % interval {_pct(w['lo'])}-{_pct(w['hi'])}" if w.get("lo") is not None else ""
    base_n = f" (n = {w['base_n']:,})" if w.get("base_n") else ""
    return (f"On the newest {nd} days, {who} {lab} in {_pct(w['rate'])} of cases (n = {w['n']:,}{band}), against "
            f"{_pct(w['base_rate'])} for all such tokens{base_n}.")


def _find_rules(recs_by, lp_of, split_ts, tested=None):
    """[(rule dict, matching record indices)] of rules found on the older months, with the newest check; tried.
    tested (a dict, optional; 9.12., judges: "what made no clear difference"): filled with every single factor's
    measurement on all launchpads, {(factor, entry, outcome): (n, k, n_base, k_base)} on the older months under
    "meas", and each entry's aggregated groups under "groups" (for the newest period of the one shown). It changes
    nothing that is found, held or counted."""
    tried, found = 0, []
    combos = _combos()
    for eid, recs in recs_by.items():
        lps = ["all"]
        counts = {}
        for r in recs:
            lp = lp_of.get(r[0][R_POOL]) or "?"
            counts[lp] = counts.get(lp, 0) + 1
        for lp, n in counts.items():
            if lp != "?" and n >= 10 * MIN_N and n < 0.9 * len(recs):
                lps.append(lp)
        for lp in lps:
            groups = {}
            for r, fm, om in recs:
                if lp != "all" and lp_of.get(r[R_POOL]) != lp:
                    continue
                key = (1 if r[R_TE] - r[R_AGE] * H >= split_ts else 0, om, fm, (r[R_X2], r[R_A24], r[R_A7]))
                groups[key] = groups.get(key, 0) + 1
            keep = tested is not None and lp == "all"
            if keep:
                tested.setdefault("groups", {})[eid] = groups
                meas = tested.setdefault("meas", {})
            single = {}
            for fac in combos:
                need = 0
                for k in fac:
                    need |= FBIT[k]
                for oi, outcome in enumerate(OUTCOMES):
                    n, k, bn, bk = _count(groups, need, 0, oi)
                    if keep and len(fac) == 1:
                        meas[(fac[0], eid, outcome)] = (n, k, bn, bk)
                    if n < MIN_N or bn - n < MIN_N:
                        continue
                    tried += 1
                    rate, lo, hi = wilson(k, n)
                    base = bk / bn
                    up = lo > base and rate >= LIFT * base
                    down = hi < base and rate <= base / LIFT
                    if len(fac) == 1:
                        single[(fac[0], outcome)] = rate
                    if not (up or down):
                        continue
                    if len(fac) == 2:     # a pair must beat both of its single factors in its own direction
                        s = [single.get((x, outcome)) for x in fac]
                        if any(v is None for v in s) or (up and rate <= max(s)) or (down and rate >= min(s)):
                            continue
                    nn, kn, bnn, bkn = _count(groups, need, 1, oi)
                    rn, lon, hin = wilson(kn, nn)
                    based = (bkn / bnn) if bnn else None
                    held = bool(nn >= MIN_NEW and based is not None and
                                ((up and lon > based) or (down and hin < based)))
                    found.append({"eid": eid, "lp": lp, "fac": fac, "outcome": outcome, "dir": "up" if up else "down",
                                  "older": (n, k, rate, lo, hi, bn, bk), "newest": (nn, kn, rn, lon, hin, bnn, bkn),
                                  "held": held, "need": need})
    return found, tried


def _rule_dict(fr, recs_by, lp_of, nd=NEWEST_DAYS):
    eid, lp, fac, outcome, need = fr["eid"], fr["lp"], fr["fac"], fr["outcome"], fr["need"]
    oi = OUTCOMES.index(outcome)
    oi_r = (R_X2, R_A24, R_A7)[oi]
    match, base_n, base_k = [], 0, 0
    for r, fm, om in recs_by[eid]:
        if lp != "all" and lp_of.get(r[R_POOL]) != lp:
            continue
        if (om & need) != need or r[oi_r] is None:
            continue
        base_n += 1
        base_k += 1 if r[oi_r] else 0
        if (fm & need) == need:
            match.append(r)
    n = len(match)
    k = sum(1 for r in match if r[oi_r])
    rate, lo, hi = wilson(k, n)
    base_rate = base_k / base_n if base_n else None
    o, w = fr["older"], fr["newest"]
    fac_id = "+".join(fac) if fac else "base"
    rid = f"{eid}.{lp}.{fac_id}.{outcome}"
    px24 = [r[R_PX24] / r[R_PE] for r in match if r[R_PX24]]
    px7 = [r[R_PX7] / r[R_PE] for r in match if r[R_PX7]]
    rd = {
        "id": rid, "launchpad": lp, "entry": _entry_label(eid),
        "factors": [{"key": k_, "label": FLABEL[k_], "value": True} for k_ in fac],
        "outcome": {"key": outcome, "label": OUTCOME_LABEL[outcome]},
        "direction": fr["dir"],
        "n": n, "rate": _r(rate), "lo": _r(lo), "hi": _r(hi),
        "base": {"n": base_n, "rate": _r(base_rate)},
        "older": {"n": o[0], "rate": _r(o[2]), "lo": _r(o[3]), "hi": _r(o[4]),
                  "base_rate": _r(o[6] / o[5] if o[5] else None)},
        "newest": {"n": w[0], "rate": _r(w[2]), "lo": _r(w[3]), "hi": _r(w[4]),
                   "base_rate": _r(w[6] / w[5] if w[5] else None), "base_n": w[5]},
        "held": fr["held"],
        "entry_to_top": {"median": _med(r[R_TOP] for r in match), "p75": _p75([r[R_TOP] for r in match])},
        # 9.12. (judge audit): each median price with its own n (the 7-day price is missing where the path ends)
        "after": {"h24_median": _med(px24), "d7_median": _med(px7), "h24_n": len(px24), "d7_n": len(px7)},
        "text": _rule_text(lp, eid, fac, outcome, n, rate, lo, hi, base_n, base_rate),
    }
    rd["newest_text"] = _newest_text(rd, nd)
    return rd, match


# ---------- what made no clear difference -----------------------------------------------------------------------------
# 9.12. (judges): the rules show what held; the judges also see the measured negatives, one row per single factor on
# all launchpads, so "influencer calls made no difference" is a finding with its n and interval, not a silence.

TESTED_FIRST = ("calls1", "calls2", "good_caller", "tracked_buy", "mentions", "dex_paid", "fb_good", "fb_dead",
                "creator_prior", "creator_dead", "steady_vol")   # what the owner and the judges ask about first
# the sources that cover only part of the window: (factors, name, the context key, longtail/paused.py switch)
TESTED_SOURCES = ((("fb_good", "fb_dead"), "first buyers", "first_buyers", "early_trades"),
                  (("holder_growth",), "holder counts", "holders_full", "holders"),
                  (("sniper_conc", "early_dump"), "sniper summaries", "snipers", None))


def _eid_order(eid):
    """Entries in their natural order: by age, then by market-cap level, then the tool's recommendation."""
    try:
        if eid.startswith("age_"):
            return 0, int(eid[4:-1])
        if eid.startswith("mcap_"):
            return 1, int(eid[5:-1])
    except ValueError:
        pass
    return 2, 0


def _tested_sources(ctx, fates, dex_info):
    """{factor: source} for the factors whose data covers only part of the window: the graduations it covers and,
    when its collection is off in longtail/paused.py, since when; the paid orders: how many tokens were read."""
    try:
        from longtail import paused
        since = paused.config().get("paused_since")
        off = {s for s in ("early_trades", "holders", "trending") if not paused.on(s)}
    except Exception:  # noqa: BLE001 - without the switches nothing is said about a pause
        since, off = None, set()
    out = {}
    for keys, what, ck, switch in TESTED_SOURCES:
        if switch == "early_trades" and ctx.get("fb_collecting"):
            switch = None   # 10.12. (Helius plan): first buyers are read again on their own (fb_read), whatever the
            # switch of the raw trades says
        for i, k in enumerate(keys):
            pools = ctx.get(ck) or {}
            if ck == "snipers":   # 10.12.: only the summaries a condition can use (a complete read with this factor's
                # share: a read without trades has none, see _sniper_rows and _factors), per factor
                pools = {p for p, v in pools.items() if v and v[2] and v[i] is not None}
            ts = [fates[p]["created_ts"] for p in pools if p in fates]
            # 10.12. (Helius plan): with n, since the older months are a sample (Solana reads), not every graduation of
            # the period
            out[k] = {"what": what, "from_ts": min(ts) if ts else None, "to_ts": max(ts) if ts else None,
                      "n": len(ts), "paused_since": since if switch in off else None}
    tr = ctx.get("trending_cov")
    out["trending"] = {"what": "CoinGecko trending", "from_ts": tr[0] if tr else None, "to_ts": tr[1] if tr else None,
                       "paused_since": since if "trending" in off else None}
    out["dex_paid"] = {"what": "paid DexScreener orders", "read": int((dex_info or {}).get("read") or 0)}
    return out


def _source_note(src):
    """"; first buyers are known only for graduations from A to B, and their collection has been paused since C"."""
    if not src:
        return ""
    if src.get("what") == "paid DexScreener orders":
        return f"; paid orders of past tokens are still being read ({src.get('read') or 0:,} tokens so far)"
    a, b = src.get("from_ts"), src.get("to_ts")
    if not a or not b:
        note = f"; {src['what']} are not in our data yet"
    elif src["what"] == "CoinGecko trending":
        note = f"; CoinGecko's trending list was read only from {_date(a)} to {_date(b)}"
    elif src.get("n"):   # 10.12.: how many graduations of the period (a sample of the older months, see _tested_sources)
        note = f"; {src['what']} are known only for {src['n']:,} graduations from {_date(a)} to {_date(b)}"
    else:
        note = f"; {src['what']} are known only for graduations from {_date(a)} to {_date(b)}"
    if src.get("paused_since"):
        note += f", and {'its' if src['what'] == 'CoinGecko trending' else 'their'} collection has been paused since " \
                f"{src['paused_since']}"
    return note


def _tested_text(row, nd):
    lab = row["label"]
    if row["status"] == "too_few":
        note = _source_note(row.get("source"))
        if row.get("n_without") is not None:
            return (f"{lab[0].upper() + lab[1:]}: too few tokens without this condition to compare (n without = "
                    f"{row['n_without']:,}){note}.")
        return (f"{lab[0].upper() + lab[1:]}: too few tokens with this condition to measure (largest n = "
                f"{row['n']:,}){note}.")
    if row["status"] == "no_difference":
        # 9.12. (review): an interval clear of the base with less than LIFT is a small difference, not none
        verdict = (f"slightly {row['small']}, but the difference is under the {LIFT:g}x needed for a finding"
                   if row.get("small") else "no clear difference")
    else:
        verdict = row["status"] + (f", and it held on the newest {nd} days" if row.get("held") else
                                   f", but not confirmed on the newest {nd} days")
    b = row["base"]
    return (f"On the older months, tokens {row['entry']['label']} with {lab} {row['outcome']['label']} in "
            f"{_pct(row['rate'])} of cases (95 % interval {_pct(row['lo'])}-{_pct(row['hi'])}, n = {row['n']:,}), "
            f"against {_pct(b['rate'])} for all such tokens (n = {b['n']:,}): {verdict}.")


def _tested(raw, found, nd=NEWEST_DAYS, sources=None):
    """One row per single factor on all launchpads, the owner's factors first: the representative measurement (a rule
    found for that factor alone, the held one first; else the x2_before_half measurement with the largest n where the
    factor could be measured, ties to the earliest entry; else "too few") on the older months, with the newest period
    of the same measurement. status: higher / lower only for a found rule (held says whether the newest period agreed),
    no_difference when it was measured and no rule was found (the interval overlaps the base or the lift is small;
    small: "higher" / "lower" when the interval is clear of the base but the lift is under LIFT, else None)."""
    meas, groups, sources = raw.get("meas") or {}, raw.get("groups") or {}, sources or {}
    by_f = {}
    for (k, eid, oc), v in meas.items():
        by_f.setdefault(k, []).append((eid, oc, v))
    fr_of = {}
    for fr in found:
        if fr["lp"] == "all" and len(fr["fac"]) == 1:
            fr_of.setdefault(fr["fac"][0], []).append(fr)
    rows = []
    for key in TESTED_FIRST + tuple(k for k in FKEYS if k not in TESTED_FIRST):
        ms, frs = by_f.get(key) or [], fr_of.get(key)
        held, n_without = None, None
        if frs:
            fr = min(frs, key=lambda f: (not f["held"], f["outcome"] != "x2_before_half", -f["older"][0],
                                         _eid_order(f["eid"]), OUTCOMES.index(f["outcome"])))
            eid, oc = fr["eid"], fr["outcome"]
            n, k, bn, bk = fr["older"][0], fr["older"][1], fr["older"][5], fr["older"][6]
            status, held = ("higher" if fr["dir"] == "up" else "lower"), fr["held"]
        else:
            ok = [m for m in ms if m[2][0] >= MIN_N and m[2][2] - m[2][0] >= MIN_N]
            if ok:
                eid, oc, (n, k, bn, bk) = min(ok, key=lambda m: (m[1] != "x2_before_half", -m[2][0], _eid_order(m[0]),
                                                                 OUTCOMES.index(m[1])))
                status = "no_difference"
            else:
                status = "too_few"
                if ms:
                    eid, oc, (n, k, bn, bk) = min(ms, key=lambda m: (-m[2][0], m[1] != "x2_before_half",
                                                                     _eid_order(m[0]), OUTCOMES.index(m[1])))
                    if n >= MIN_N:
                        n_without = bn - n
                else:
                    eid, oc, (n, k, bn, bk) = None, None, (0, 0, 0, 0)
        row = {"key": key, "label": FLABEL[key], "status": status,
               "entry": {"id": eid, "label": _entry_label(eid)["label"]} if eid else None,
               "outcome": {"key": oc, "label": OUTCOME_LABEL[oc]} if oc else None,
               "n": n, "rate": None, "lo": None, "hi": None, "base": {"n": bn, "rate": _r(bk / bn) if bn else None},
               "newest": None, "held": held, "n_without": n_without, "source": sources.get(key), "small": None}
        if status != "too_few":
            rate, lo, hi = wilson(k, n)
            row.update(rate=_r(rate), lo=_r(lo), hi=_r(hi))
            if status == "no_difference" and bn:   # 9.12. (review): clear of the base, but under LIFT
                row["small"] = "higher" if lo > bk / bn else "lower" if hi < bk / bn else None
        g = groups.get(eid) if eid else None
        if g and oc:
            nn, kn, bnn, bkn = _count(g, FBIT[key], 1, OUTCOMES.index(oc))
            if nn >= MIN_NEW:
                rn, lon, hin = wilson(kn, nn)
                row["newest"] = {"n": nn, "rate": _r(rn), "lo": _r(lon), "hi": _r(hin), "base_n": bnn,
                                 "base_rate": _r(bkn / bnn) if bnn else None}
        row["text"] = _tested_text(row, nd)
        rows.append(row)
    return rows


# ---------- compute ---------------------------------------------------------------------------------------------------

def _empty(now, why):
    return {"v": V, "computed": int(now), "window": {"from": None, "to": None, "n_graduations": 0, "launchpads": []},
            "method": [why], "inventory": [], "tried": 0, "found": 0, "held_n": 0, "rules": [], "tested": [],
            "boxes": [{"kind": "wait", "title": "Being measured", "lines": [why], "rule_ids": []}],
            "social": {"n_tokens_with_mentions": 0, "text": "", "rows": []},
            "before_bonding": {}, "wallets": [], "wallets_basis": None, "winners": [], "collecting": []}


def compute(now=None, log=None, fb_out=None, **paths):
    """The analysis dict (contract v = 1). Reads the databases read-only, writes nothing. Missing databases or tables
    leave their parts empty; the dict is always valid. fb_out (10.12.): a list that receives the first-buyer payload
    for write_fb (job() writes it next to the cache; the dict itself never carries it)."""
    now = int(time.time() if now is None else now)
    log = log or (lambda s: None)
    P = default_paths()
    P.update({k: v for k, v in paths.items() if v})
    if not paths.get("dex"):
        from longtail import dexsnap
        P["dex"] = dexsnap.db_path(P["survival"]) if P.get("survival") else None
    lcon = _ro(P.get("survival"))
    if lcon is None:
        return _empty(now, "The tracker's database is not there yet, so nothing was measured.")
    try:
        return _compute(lcon, P, now, log, fb_out)
    finally:
        lcon.close()


def _compute(lcon, P, now, log, fb_out=None):
    t0 = time.time()
    _HIDDEN[0] = lt2.not_shown()
    fl = lt2.fates(lcon)
    keep = ("pool", "token", "name", "launchpad", "created_ts", "event", "known_h", "peak_x", "fdv0", "fdv_now",
            "creator", "rug", "fin", "px")
    fates = {f["pool"]: {k: f.get(k) for k in keep} for f in fl if f.get("created_ts") and f.get("pool")}
    for f in fates.values():     # the price 24 h and 7 days after the graduation, as a small tuple (memory)
        px = f.get("px")
        f["px"] = (px.get("24"), px.get("168")) if px else None
    del fl
    gc.collect()
    if not fates:
        return _empty(now, "The tracker has no graduations with a price path yet.")
    tokens = {f["token"]: f["pool"] for f in fates.values() if f.get("token")}
    meta = {r[0]: {"price0": r[1], "fdv0": r[2], "liq0": r[3], "seen": r[4]} for r in
            _q(lcon, "SELECT pool, price0, fdv0, liq0, first_seen_ts FROM pools") if r[0] in fates}
    lp_of = {p: (f.get("launchpad") or "?") for p, f in fates.items()}
    inv = []

    def part(name, fn, default):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - one source never costs the analysis
            log(f"hkanaliza: {name}: {type(e).__name__}: {e}")
            return default

    recs_tool = part("tool", lambda: _tool_recs(P, set(tokens)), {})
    # one ordered pass over the hourly candles: every entry of every pool with its outcomes
    entries, data_end = [], 0
    for pool, c in _candle_groups(lcon):
        f = fates.get(pool)
        if f is None or not c:
            continue
        data_end = max(data_end, c[-1][0] + H)
        entries.extend(_pool_entries(f, meta.get(pool), c, recs_tool.get(f.get("token"))))
    # an outcome counts only for a graduation whose first week was over by the end of the data, whatever happened to
    # it: otherwise the newest days would hold their early deaths and early 2x and not yet the rest (a bias)
    for i, r in enumerate(entries):
        if fates[r[R_POOL]]["created_ts"] + WEEK > data_end:
            entries[i] = r[:R_X2] + (None, None, None) + r[R_A7 + 1:]
        elif r[R_X2] is None:
            entries[i] = r[:R_X2] + (False,) + r[R_X2 + 1:]
    # price 7 days after the entry from the day candles where the hourly path ends earlier
    life_ok = {r[0] for r in _q(lcon, "SELECT pool FROM life WHERE status = 'ok'")}
    for i, r in enumerate(entries):
        if r[R_PX7] is None and r[R_POOL] in life_ok:
            d = _q(lcon, "SELECT c FROM daily WHERE pool = ? AND ts <= ? AND ts > ? ORDER BY ts DESC LIMIT 1",
                   (r[R_POOL], r[R_TE] + WEEK - DAY, r[R_TE] + WEEK - 3 * DAY))
            if d and d[0][0]:
                entries[i] = r[:R_PX7] + (d[0][0],) + r[R_PX7 + 1:]
    log(f"hkanaliza: {len(entries)} entries of {len(fates)} graduations in {time.time() - t0:.1f} s")

    # the factor sources
    # 10.12. (Helius plan): the first buyers of every graduation whose first buyers were read (fb_src: the stored
    # first-30-minute trades or an fb_read 'ok' row); mark = the newest early_trades row before the stream (the check
    # looks up only rows after it, see write_fb). 10.12. (review): read before fb_src, so a pool written in between is
    # either in the file or after the mark, never neither
    mark = (_q(lcon, "SELECT MAX(rowid) FROM early_trades") or [[0]])[0][0] or 0
    fb_src = part("first buyers", lambda: _fb_src(lcon, set(fates)), {})
    first_buyers = part("first buyers", lambda: _first_buyers(lcon, set(fb_src), fb_src), {})
    prior = _Prior()
    for pool in sorted(first_buyers, key=lambda p: fates[p]["created_ts"]):
        f = fates[pool]
        x2 = (f.get("peak_x") or 0) >= 2
        dead = f["event"] is not None and f["event"] <= 168
        prior.add_token(f["created_ts"] + WEEK, x2, dead, [w for w, _ts in first_buyers[pool]])
    calls, calls_all, calls_from = part("calls", lambda: _calls(P, set(tokens)), ({}, {}, None))
    callers = part("callers", lambda: _callers(P), _Callers())
    tracking, tracked_first, tracked_from = part("wallets", lambda: _tracked(P, set(tokens)), (_Tracking(), {}, None))
    tracked_since = tracking.first
    mentions, mentions_from = part("mentions", lambda: _mentions(P, set(tokens)), ({}, None))
    dex_paid, dex_read, dex_snaps, dex_info = part("dex", lambda: _dex(P),
                                                   ({}, {}, {}, {"since": None, "read": 0, "snaps": 0}))
    trending = {r[0]: r[1] for r in _q(lcon, "SELECT pool, MIN(ts) FROM trending GROUP BY pool")}
    tcov = _q(lcon, "SELECT MIN(ts), MAX(ts) FROM trending")
    ctx = {"calls": calls, "calls_all": calls_all, "calls_from": calls_from, "callers": callers,
           "tracked_since": tracked_since, "tracking": tracking, "tracked_first": tracked_first,
           "tracked_loader": lambda keep: part("wallets", lambda: _tracked_trades(P, keep, tracking), {}),
           "tracked_from": tracked_from, "first_buyers": first_buyers, "prior": prior,
           # 10.12.: the first buyers are collected on their own while fb_read got a row in the last two days
           "fb_collecting": now - ((_q(lcon, "SELECT MAX(read_ts) FROM fb_read") or [[None]])[0][0] or 0) <= 2 * DAY,
           "creators": _creator_index(fates), "mentions": mentions, "mentions_from": mentions_from,
           "dex_paid": dex_paid, "dex_read": dex_read,
           "holders_full": {r[0]: tuple(r[1:]) for r in
                            _q(lcon, "SELECT pool, at_grad, at_1h, at_24h, max_7d FROM holders")},
           "snipers": part("snipers", lambda: _sniper_rows(lcon), {}),
           "trending": trending, "trending_cov": tcov[0] if tcov and tcov[0][0] is not None else None,
           # liquidity "at graduation" only where it was read within the first hour (the live collector's discovery;
           # a pool found later has the liquidity of that later moment), and it counts only once it was read
           "liq0": {p: (m["liq0"], m["seen"]) for p, m in meta.items() if m.get("liq0") is not None and m.get("seen")
                    and fates[p]["created_ts"] and m["seen"] - fates[p]["created_ts"] <= H}}
    recs_by = {}
    for r in entries:
        fm, om = _masks(_factors(r, fates[r[R_POOL]], ctx))
        recs_by.setdefault(r[R_EID], []).append((r, fm, om))
    log(f"hkanaliza: factors in {time.time() - t0:.1f} s")

    # older months vs the newest NEWEST_DAYS (by graduation date) among graduations with a known outcome
    known_created = [fates[r[R_POOL]]["created_ts"] for r in entries if r[R_X2] is not None or r[R_A24] is not None]
    if known_created:
        lo_c, hi_c = min(known_created), max(known_created)
        span = hi_c - lo_c
        split_ts = hi_c - NEWEST_DAYS * DAY if span >= 2 * NEWEST_DAYS * DAY else hi_c - int(span * 0.3)
        newest_days = max(1, int(round((hi_c - split_ts) / DAY)))   # 9.12. (review): the texts say the real length
    else:
        split_ts, newest_days = now, NEWEST_DAYS
    tested_raw = {}
    found, tried = _find_rules(recs_by, lp_of, split_ts, tested_raw)
    found.sort(key=lambda fr: (not fr["held"], -abs(math.log(max(1e-6, fr["older"][2] or 1e-6) /
                                                         max(1e-6, fr["older"][6] / fr["older"][5])))
                               * math.sqrt(fr["older"][0])))
    rules, rule_match = [], {}
    for fr in found[:MAX_RULES_OUT]:
        rd, match = _rule_dict(fr, recs_by, lp_of, newest_days)
        rules.append(rd)
        rule_match[rd["id"]] = (fr, match)
    log(f"hkanaliza: {tried} combinations, {len(found)} found, {sum(1 for f in found if f['held'])} held, "
        f"{time.time() - t0:.1f} s")

    tested = part("tested", lambda: _tested(tested_raw, found, newest_days, _tested_sources(ctx, fates, dex_info)), [])
    del tested_raw
    bond = part("bond", lambda: _bond(P), {})
    before = part("before_bonding", lambda: _before_bonding(bond), {})
    held = [r for r in rules if r["held"]]
    boxes = part("boxes", lambda: _boxes(held, rules, found, tried, recs_by, split_ts, before, newest_days), [])
    winners = part("winners", lambda: _winners(held, rule_match, recs_by, fates, meta, ctx, dex_snaps, now), [])
    wallets = part("wallets", lambda: _wallets(first_buyers, fates, winners, tracked_since, ctx), [])
    wallets_basis = part("wallets", lambda: _wallets_basis(first_buyers, fates), None)
    social = part("social", lambda: _social(recs_by, fates, ctx, winners, split_ts, newest_days),
                  {"n_tokens_with_mentions": 0, "text": "", "rows": []})
    created = [f["created_ts"] for f in fates.values()]
    inv = part("inventory", lambda: _inventory(lcon, P, fates, entries, calls, tracked_first, mentions, dex_info,
                                                first_buyers, recs_tool, bond, fb_src), [])
    d = {
        "v": V, "computed": now,
        "window": {"from": min(created), "to": max(created), "n_graduations": len(fates),
                   "launchpads": sorted({lp for lp in lp_of.values() if lp and lp != "?"}),
                   "split_ts": int(split_ts), "newest_days": newest_days},
        "method": _method(len(fates), len(entries), tried, len(found), len(held), split_ts,
                          part("coverage", lambda: _coverage_line(fates, ctx, max(created)), None)),
        "inventory": inv, "tried": tried, "found": len(found), "held_n": sum(1 for f in found if f["held"]),
        "rules": rules, "tested": tested, "boxes": boxes, "social": social, "before_bonding": before,
        "wallets": wallets, "wallets_basis": wallets_basis,
        "winners": winners,
        "collecting": _collecting(dex_info),
        "compute_s": round(time.time() - t0, 1),
    }
    if fb_out is not None:
        fb_out.append({"computed": now, "mark": mark, "first_buyers": first_buyers, "src": fb_src,
                       "fates": {p: (fates[p]["created_ts"], (fates[p].get("peak_x") or 0) >= 2,
                                     fates[p]["event"] is not None and fates[p]["event"] <= 168)
                                 for p in first_buyers}})
    return d


def _coverage_line(fates, ctx, last_ts):
    """One sentence when a source stopped well before the newest graduation: its conditions are unknown after that."""
    ends = []
    for label, pools in (("first buyers", ctx.get("first_buyers") or {}),
                         ("holder counts", ctx.get("holders_full") or {})):
        ts = [fates[p]["created_ts"] for p in pools if p in fates]
        if ts:
            ends.append((label, max(ts)))
    cov = ctx.get("trending_cov")
    if cov and cov[1]:
        ends.append(("CoinGecko trending", cov[1]))
    late = [(lb, t) for lb, t in ends if last_ts - t > 2 * DAY]
    if not late:
        return None
    return ("Some sources stopped earlier (" + ", ".join(f"{lb} up to {_date(t)}" for lb, t in late) +
            "); for later tokens those conditions are unknown and the tokens are left out of them, never counted as "
            "\"no\".")


def _method(n_grad, n_entries, tried, n_found, n_held, split_ts, coverage=None):
    return [l_ for l_ in [
        f"We followed {n_grad:,} graduated tokens from their bonding, with hourly prices and the tracker's death rule "
        f"(dead at 10 % of the graduation price or under 500 $ traded in 24 h).",
        f"Entries are moments anyone could have used: a fixed age after bonding, the first time the market cap reached "
        f"a level, or a recommendation the tool recorded at the time ({n_entries:,} entries in all).",
        "Every condition uses only what was known before the entry: calls, wallet buys, paid orders and mentions with "
        "an earlier timestamp, and a wallet's or creator's record only from tokens that had finished by then; calls "
        "count only when read live from accounts we already followed, never from a search for a token that had "
        "already moved or from an account found that way.",
        f"Rules were found on graduations before {_date(split_ts)} and checked separately on the newer ones; only "
        "rules whose 95 % interval held on the newer data feed the conclusions.",
        coverage,
        f"{tried:,} combinations were measured, {n_found:,} looked different on the older months and {n_held:,} held "
        "on the newer ones, so some of what looks strong is chance. Not financial advice.",
    ] if l_]


def _collecting(dex_info):
    since = dex_info.get("since")
    return [{"what": "DexScreener profile, boosts, links and paid orders 30 minutes and 2 hours after bonding",
             "since_ts": since,
             "text": ("Collected for every new graduation from " + (_date(since) if since else "the next deploy") +
                      f" ({dex_info.get('snaps', 0):,} tokens so far); used as a factor once a few months exist.")},
            {"what": "Paid DexScreener orders of past graduations, with their payment time",
             "since_ts": since,
             "text": f"Read for {dex_info.get('read', 0):,} tokens so far, newest first, up to about 10,000 a day."}]


# ---------- boxes -----------------------------------------------------------------------------------------------------

def _band(rate, lo, hi, n):
    """"72 % (95 % interval 71 %-73 %, n = 5,706)", or without the interval when it is not known."""
    band = f"95 % interval {_pct(lo)}-{_pct(hi)}, " if lo is not None and hi is not None else ""
    return f"{_pct(rate)} ({band}n = {n or 0:,})"


def _weakened(r):
    """The newest period's interval clear of the older months' interval on the weak side (an "up" rule lower, an
    "avoid" rule higher): the effect has weakened lately."""
    o, w = r.get("older") or {}, r.get("newest") or {}
    if None in (o.get("lo"), o.get("hi"), w.get("lo"), w.get("hi")):
        return False
    return w["lo"] > o["hi"] if r.get("direction") == "down" else w["hi"] < o["lo"]


def _lead(r, nd=NEWEST_DAYS):
    """The newest period's sentence a box leads with ("The effect has weakened lately: " in front when it has), or
    None when the newest period has too few tokens. 9.12. (verifier): also a winner's "how to spot" line."""
    lead = r.get("newest_text") or _newest_text(r, nd)
    if not lead:
        return None
    return WEAK_LEAD + lead[0].lower() + lead[1:] if _weakened(r) else lead


def _box_lines(r, nd=NEWEST_DAYS):
    """9.12. (judge audit): a box leads with what someone acting now should expect: the newest period's rate with its
    n and interval (saying so when it has weakened against the older months), then the whole period and the older
    months, then the price after the entry with its n. Boxes used to lead with the whole period (72 %) while the newest
    30 days were 54 %. A "still trading" outcome says that it does not mean the price held."""
    a = r.get("after") or {}
    w, o, b = r.get("newest") or {}, r.get("older") or {}, r.get("base") or {}
    lead = _lead(r, nd)
    if lead:
        lines = [lead,
                 f"Over the whole period: {_band(r.get('rate'), r.get('lo'), r.get('hi'), r.get('n'))} against "
                 f"{_pct(b.get('rate'))} for all such tokens (n = {b.get('n') or 0:,}); on the older months, where the "
                 f"rule was found: {_band(o.get('rate'), o.get('lo'), o.get('hi'), o.get('n'))}."]
    else:
        lines = [r["text"], f"Too few such tokens on the newest {nd} days to check (n = {w.get('n') or 0:,})."]

    def nn(k):
        return f" (n = {a[k]:,})" if a.get(k) is not None else ""
    top = _xs((r.get("entry_to_top") or {}).get("median"))
    if (r.get("outcome") or {}).get("key") in ("alive_24h", "alive_7d"):
        lines.append(f"Still trading does not mean the price held: 7 days after the entry the median price was "
                     f"{_xs(a.get('d7_median'))} the entry price{nn('d7_n')}, 24 h after it "
                     f"{_xs(a.get('h24_median'))}{nn('h24_n')}; from the entry to the top: median {top}. "
                     "Not financial advice.")
    else:
        lines.append(f"Price after the entry (median): {_xs(a.get('h24_median'))} after 24 h{nn('h24_n')} and "
                     f"{_xs(a.get('d7_median'))} after 7 days{nn('d7_n')}; from the entry to the top: median {top}. "
                     "Not financial advice.")
    return lines


def _boxes(held, rules, found, tried, recs_by, split_ts, before, nd=NEWEST_DAYS):
    boxes = []
    ups = [r for r in held if r["direction"] == "up"]
    downs = [r for r in held if r["direction"] == "down"]
    used = set()
    # 9.12. (integration): all held rules are looked at, not the first four (with many held rules those were all
    # x2_before_half and the second outcome's box never came)
    for r in sorted(ups, key=lambda r: (r["outcome"]["key"] != "x2_before_half", -(r["lo"] or 0))):
        if r["outcome"]["key"] in used or len(used) >= 2:     # at most two "enter" boxes, different outcomes
            continue
        used.add(r["outcome"]["key"])
        boxes.append({"kind": "enter", "title": BOX_TITLE.get(r["outcome"]["key"], "In the past: more often 2x"),
                      "lines": _box_lines(r, nd), "rule_ids": [r["id"]]})
    for r in sorted(downs, key=lambda r: (r["hi"] if r["hi"] is not None else 1))[:1]:
        boxes.append({"kind": "avoid", "title": "In the past: worse than average", "lines": _box_lines(r, nd),
                      "rule_ids": [r["id"]]})
    wait = _wait_box(recs_by, split_ts, nd)
    if wait:
        boxes.append(wait)
    if before and before.get("n"):
        lines = [before["text"], "The model sees only what is known at the launch; it is checked on launches it never "
                                 "saw. Not financial advice."]
        title = "Before bonding"
        if before.get("reliable") is False and before.get("verdict"):   # 9.12. (judges): say it first, plainly
            title = "Before bonding: no reliable signal yet"
            lines.insert(0, before["verdict"])
        boxes.append({"kind": "before_bonding", "title": title, "lines": lines, "rule_ids": []})
    if len(held) < 2:
        n_found = len(found)
        boxes.insert(0, {"kind": "wait", "title": "Few rules held",
                         "lines": [f"We measured {tried:,} combinations of an entry and one or two conditions; "
                                   f"{n_found:,} looked better or worse on the older months and only {len(held)} "
                                   "held on the newest data.",
                                   "We show only what held, so this page says less rather than guessing. "
                                   "Not financial advice."], "rule_ids": []})
    return boxes[:6]


def _wait_box(recs_by, split_ts, nd=NEWEST_DAYS):
    """Still trading 7 days after bonding by the age at entry: a measured comparison, both periods, no factor chosen."""
    rows = []
    for a in AGE_ENTRIES:
        recs = recs_by.get(f"age_{a}h") or []
        res = []
        for per in (0, 1):
            vals = [r[R_A7] for r, _fm, _om in recs if r[R_A7] is not None and
                    (1 if r[R_TE] - r[R_AGE] * H >= split_ts else 0) == per]
            res.append((len(vals), sum(1 for v in vals if v)))
        rows.append((a, res))
    good = [(a, res) for a, res in rows if res[0][0] >= MIN_N]
    if len(good) < 2:
        return None
    first, last = good[0], good[-1]

    def band(nk):   # 9.12. (integration, judge read): every rate of the box with its Wilson interval and n
        p_, lo_, hi_ = wilson(nk[1], nk[0])
        return p_, f"95 % interval {_pct(lo_)}-{_pct(hi_)}, n = {nk[0]:,}"
    (r1, b1), (r2, b2) = band(first[1][0]), band(last[1][0])
    # 9.12. (judge audit): the newest period first (what someone waiting now should expect), then the whole period
    # (the rules table's n) and the older months; the older months alone when the newest period has too few tokens
    if first[1][1][0] >= MIN_NEW and last[1][1][0] >= MIN_NEW:
        (q1, c1), (q2, c2) = band(first[1][1]), band(last[1][1])
        (a1, d1), (a2, d2) = (band((x[1][0][0] + x[1][1][0], x[1][0][1] + x[1][1][1])) for x in (first, last))
        lines = [f"On the newest {nd} days, of tokens still trading {first[0]} h after bonding, {_pct(q1)} were still "
                 f"trading 7 days after bonding ({c1}); of those still trading {last[0]} h after bonding, {_pct(q2)} "
                 f"({c2}).",
                 f"Over the whole period: {_pct(a1)} ({d1}) and {_pct(a2)} ({d2}); on the older months: {_pct(r1)} "
                 f"({b1}) and {_pct(r2)} ({b2})."]
    else:
        lines = [f"In the past (older months), of tokens still trading {first[0]} h after bonding, {_pct(r1)} were "
                 f"still trading 7 days after bonding ({b1}); of those still trading {last[0]} h after bonding, "
                 f"{_pct(r2)} ({b2}).",
                 f"Too few on the newest {nd} days to check."]
    # 9.12. (second review): what waiting did to the price, measured on the tokens trading at both ages (the box used
    # to say "Waiting costs the early move" without a number)
    pe1 = {r[R_POOL]: r[R_PE] for r, _fm, _om in recs_by.get(f"age_{first[0]}h") or [] if r[R_PE]}
    ratios = [r[R_PE] / pe1[r[R_POOL]] for r, _fm, _om in recs_by.get(f"age_{last[0]}h") or []
              if r[R_PE] and r[R_POOL] in pe1]
    if len(ratios) >= MIN_N:
        up = sum(1 for x in ratios if x >= 1) / len(ratios)
        lines.append(f"Of the tokens trading at both ages, the price {last[0]} h after bonding was a median "
                     f"{_xs(statistics.median(ratios))} of the price {first[0]} h after bonding, and at least as high "
                     f"in {_pct(up)} of cases (n = {len(ratios):,}).")
    lines[-1] += " Not financial advice."
    # 14.12. (judge check): "waiting" read as advice; the box says how later entries fared
    return {"kind": "wait", "title": "In the past: how later entries fared", "lines": lines, "rule_ids": []}


# ---------- before bonding (the walk-forward bonding model) ----------------------------------------------------------

BOND_WORDS = {"kupnja_log": "the size of the creator's own first buy", "bez_kupnje": "the creator bought nothing",
              "kupnja_velika": "the creator bought more than 2 SOL",
              "dev_24h_log": "how many tokens the creator launched in 24 h",
              "dev_ranijih_s_ishodom_log": "how many earlier tokens of the creator had a known outcome",
              "dev_ranije_bondao": "an earlier token of the creator had bonded",
              "dev_ranije_10k": "an earlier token of the creator had reached 10k $",
              "mayhem": "Mayhem Mode", "sezonsko_ime": "a seasonal name",
              "pool_drugi": "launched outside the usual pool",
              "guzva_log": "how many launches there were in the last 10 minutes"}


BOND_AUC_MIN = 0.55


def _before_bonding(bond):
    r = (bond or {}).get("bond")
    if not r or not r.get("n_test"):
        return {}
    sig = []
    model = ((r.get("detail") or {}).get("model") or {})
    feats, w = model.get("features") or [], model.get("w") or []
    pairs = []
    for i, f in enumerate(feats):
        if f.startswith("sat_") or i + 1 >= len(w):
            continue
        pairs.append((abs(w[i + 1]), f, w[i + 1]))
    for _a, f, wt in sorted(pairs, reverse=True)[:3]:
        sig.append(f"{BOND_WORDS.get(f, f)} ({'more' if wt > 0 else 'less'} likely to bond)")
    base, p1, p5, auc = r.get("base"), r.get("p1"), r.get("p5"), r.get("auc")
    n = r["n_test"]
    # 9.12. (integration, judge read): the size of each top group (bondmodel.model.precision_at: ceil(n * q)) and its
    # Wilson interval, and how many of the top picks did not bond, so "8 %" never reads as more than it is
    grp = {}
    for q, p in ((0.01, p1), (0.05, p5)):
        k = max(1, math.ceil(n * q))
        _p, lo, hi = wilson(round(p * k), k) if p is not None else (None, None, None)
        grp[q] = (k, lo, hi)
    (k1, lo1, hi1), (k5, lo5, hi5) = grp[0.01], grp[0.05]
    text = ""
    if auc is not None and p1 is not None and p5 is not None:
        text = (f"In the past, on {n:,} pump.fun launches the model never saw, the top 1 % it scored at launch "
                f"({k1:,} launches) bonded within 12 h in {_pct(p1)} of cases (95 % interval {_pct(lo1)}-{_pct(hi1)}) "
                f"and the top 5 % ({k5:,} launches) in {_pct(p5)} ({_pct(lo5)}-{_pct(hi5)}), against {_pct(base)} of "
                f"all launches (AUC {auc:.2f}). So about {round((1 - p1) * 100)} of 100 launches in its top 1 % did not bond.")
    elif auc is not None:
        text = f"In the past, on {n:,} pump.fun launches the model never saw, its AUC was {auc:.2f}."
    # 9.12. (judges; the live model's latest test: AUC 0.50, the top 1 % bonded 3 % against 2 %): under BOND_AUC_MIN,
    # or with the top 1 %'s interval reaching down to the base rate, the model is no better than picking at random
    reliable = verdict = None
    if auc is not None:
        reliable = auc >= BOND_AUC_MIN and not (lo1 is not None and base is not None and lo1 <= base)
    if reliable is False:
        a, b = r.get("od_ts"), r.get("do_ts")
        span = f", on pump.fun launches from {_date(a)} to {_date(b)}," if a and b else ","
        # 9.12. (review): with an AUC of BOND_AUC_MIN or more the model ranks better than chance; what failed is that
        # its top 1 % did not bond clearly more often than all launches
        verdict = (f"On its latest test{span} the model was no better than picking at random." if auc < BOND_AUC_MIN
                   else f"On its latest test{span} the launches it scored highest (its top 1 %) did not bond clearly "
                        f"more often than all launches.")
    return {"n": n, "auc": _r(auc, 3), "top1_precision": _r(p1), "top5_precision": _r(p5),
            "top1_n": k1, "top1_lo": _r(lo1), "top1_hi": _r(hi1), "top5_n": k5, "top5_lo": _r(lo5),
            "top5_hi": _r(hi5), "base_rate": _r(base, 5), "text": text, "signals": sig, "from_ts": r.get("od_ts"),
            "to_ts": r.get("do_ts"), "reliable": reliable, "verdict": verdict}


# ---------- winners ---------------------------------------------------------------------------------------------------

def _winners(held, rule_match, recs_by, fates, meta, ctx, dex_snaps, now):
    # per pool only its best candidate entry (a recorded tool recommendation first, then the largest entry_to_top),
    # one with the price 7 days after the entry kept apart from one without it
    seen, best_full, best_part = set(), {}, {}

    def offer(r, kind, rid):
        pool = r[R_POOL]
        seen.add(pool)
        f = fates[pool]
        if r[R_PX24] is None or not (f.get("fin") or f["event"] is not None):
            return
        key = (kind == "tool", r[R_TOP])
        d = best_full if r[R_PX7] is not None else best_part
        cur = d.get(pool)
        if cur is None or key > cur[0]:
            d[pool] = (key, (r, kind, rid))

    for r, _fm, _om in recs_by.get("tool", []):
        offer(r, "tool", None)
    for rd in held:
        if rd["direction"] != "up":
            continue
        for r in rule_match[rd["id"]][1]:
            offer(r, "rule", rd["id"])
    fallback = False
    # too few usable candidates (9.12. review: counted after the checks, not as pools offered, so six recommendations
    # without a 24 h price no longer leave the page with no winner): the plain entry by market cap, as a rule entry
    if len(set(best_full) | set(best_part)) < WINNERS_MIN:
        fallback = True
        for eid in ("mcap_250k", "mcap_100k", "age_6h"):
            for r, _fm, _om in recs_by.get(eid, []):
                offer(r, "rule", f"{eid}.all.base")
            if len(set(best_full) | set(best_part)) >= 50:
                break
    # the price 7 days after the entry is always shown when enough candidates have it
    strict = len(best_full) >= WINNERS_MIN
    best = []
    for pool in set(best_full) | set(best_part):
        c = best_full.get(pool) or (None if strict else best_part.get(pool))
        if c is not None:
            r, kind, rid = c[1]
            best.append((r[R_TOP], pool, r, kind, rid))
    best.sort(key=lambda b_: (b_[0], b_[1]), reverse=True)
    chosen = []
    for gap in (WINNER_GAP_DAYS, 2, 0):
        for x, pool, r, kind, rid in best:
            if len(chosen) >= WINNERS_MAX:
                break
            if any(c[1] == pool for c in chosen):
                continue
            ct = fates[pool]["created_ts"]
            if gap and any(abs(fates[c[1]]["created_ts"] - ct) < gap * DAY for c in chosen):
                continue
            chosen.append((x, pool, r, kind, rid))
        if len(chosen) >= WINNERS_MIN:
            break
    loader = ctx.get("tracked_loader")
    if loader is not None and chosen:      # the full trades of the tracked wallets only for the chosen few
        ctx["tracked_trades"] = loader({fates[c[1]].get("token") for c in chosen} - {None})
    return [_winner(c, fates, meta, ctx, dex_snaps, recs_by, held, fallback) for c in chosen]


def _wallet_ok(w):
    return _listable(w, _HIDDEN[0]) and lt2.show_wallets()


_HIDDEN = [set()]


def _winner(c, fates, meta, ctx, dex_snaps, recs_by, held, fallback):
    _x, pool, r, kind, rid = c
    f = fates[pool]
    tok, created, te = f.get("token"), f["created_ts"], r[R_TE]
    sym = _symbol(f.get("name"), tok)
    fv = _factors(r, f, ctx)
    entry = {"kind": "tool" if kind == "tool" else "rule", "ts": te, "mcap": _r(r[R_MCAP], 0), "price": r[R_PE],
             "source": r[R_SRC] if kind == "tool" else _entry_label(r[R_EID])["label"], "rule_id": rid,
             "recorded_ts": r[R_REC_TS], "recorded_mcap": r[R_REC_MCAP]}
    top_mcap = r[R_MCAP] * r[R_TOP]
    after = {"h24_x": _r(r[R_PX24] / r[R_PE]) if r[R_PX24] else None,
             "d7_x": _r(r[R_PX7] / r[R_PE]) if r[R_PX7] else None,
             "now_x": _r((f.get("fdv_now") or 0) / r[R_MCAP]) if f.get("fdv_now") and r[R_MCAP] else None}
    calls = list((ctx.get("calls_all") or ctx["calls"]).get(tok, ()))   # every call: facts with their time
    tracked = (ctx.get("tracked_trades") or {}).get(tok, ())
    paid = ctx["dex_paid"].get(tok)
    fb = ctx["first_buyers"].get(pool) or []
    cr = _creator_at(ctx["creators"], f, te) if f.get("creator") else None
    # timeline
    tl = [{"ts": created, "kind": "bonding", "text": f"Bonded ({f.get('launchpad') or '?'}), market cap "
                                                     f"{_money(f.get('fdv0'))} at graduation."}]
    if r[R_REC_TS]:
        tl.append({"ts": r[R_REC_TS], "kind": "recommendation",
                   "text": f"The tool recorded a {'proposal' if r[R_SRC] == 'proposal' else 'demo entry'}"
                           + (f" at {_money(r[R_REC_MCAP])}" if r[R_REC_MCAP] else "") + "."})
    for t, h, mc in calls[:5]:
        tl.append({"ts": t, "kind": "call", "text": f"Influencer call by @{h}" + (f" at {_money(mc)}" if mc else "")
                   + "."})
    for t, w, side, sol in tracked[:5]:
        tl.append({"ts": t, "kind": "wallet", "text": f"A tracked wallet {'bought' if side == 'buy' else 'sold'}"
                   + (f" {abs(sol):.2f} SOL" if sol else "") + "."})
    for t, k in (paid or [])[:4]:
        tl.append({"ts": t, "kind": "paid", "text": f"Paid DexScreener {PAID_WORD.get(k, k)}."})
    # 9.12. (second review): a fallback winner (no held rule, no usable recommendation) was picked afterwards for its
    # move from a plain entry; its timeline says so, so it never reads like a rule that worked
    tl.append({"ts": te, "kind": "entry", "text": ("Entry at the tool's recommendation" if kind == "tool" else
                                                   f"Plain entry ({_entry_label(r[R_EID])['label']}; no rule held, "
                                                   "so this token was picked afterwards for its move)" if fallback
                                                   else "Rule entry") + f", market cap {_money(r[R_MCAP])}."})
    # 9.12. (review): the move to the top always with the price 24 h and 7 days after the entry (owner, 9.12.)
    tl.append({"ts": r[R_TTOP], "kind": "top", "text": f"Top: {_xs(r[R_TOP])} from the entry, about "
                                                        f"{_money(top_mcap)}; the price 24 h after the entry "
                                                        f"{_xs(after['h24_x'])}, 7 days after {_xs(after['d7_x'])}."})
    tl.sort(key=lambda x: x["ts"] or 0)
    # why: only facts known at the entry
    why, skip = [], {"calls1", "calls2"}
    cb = [c_ for c_ in calls if c_[0] < te]
    if cb:      # a fact at the entry, whichever read found it (the call conditions count account reads only)
        why.append(f"{len(cb)} influencer call{'s' if len(cb) != 1 else ''} before the entry, the first by "
                   f"@{cb[0][1]}" + (f" at {_money(cb[0][2])}" if cb[0][2] else "") + ".")
    before_p = sorted(t for t, _k in paid if t < te) if paid is not None else []
    if before_p:                    # the dated line says the same as the dex_paid condition, with its date
        why.append(f"A paid DexScreener order on {_date(before_p[0])}, before the entry.")
        skip.add("dex_paid")
    if cr:                          # and the creator's counts say more than the two creator conditions
        skip.update(("creator_prior", "creator_dead"))
    why.extend(FLABEL[k][:1].upper() + FLABEL[k][1:] + "." for k in FKEYS if fv.get(k) and k not in skip)
    if cr and cr[0]:
        why.append(f"The creator had {cr[0]} earlier graduation{'s' if cr[0] != 1 else ''} known at the entry, "
                   f"{cr[1]} of them dead by then.")
    elif cr:
        why.append("The creator's first graduation: none earlier was known at the entry.")
    if not why:
        why.append("None of the measured conditions was present at the entry: it matched only the entry rule.")
    # first buyers with their record at the entry
    fbs = []
    for w, ts in fb:
        if not _wallet_ok(w):
            continue
        n, x2, dead = ctx["prior"].at(w, te)
        fbs.append({"wallet": w, "ts": ts, "prior": {"n": n, "x2": x2, "dead": dead},
                    "tracked": bool(ctx.get("tracking") and ctx["tracking"].at(w, te))})
    look = _lookalikes(r, f, fv, fates, ctx, recs_by)
    spot, spot_f = [], set()
    matched = [h for h in held if h["direction"] == "up" and
               all(fv.get(fk["key"]) for fk in h["factors"]) and h["entry"] == _entry_label(r[R_EID])]
    for h in matched[:2]:
        # 9.12. (verifier): what the rule's box says (the newest period first), not the whole period (72 % while the
        # newest 30 days were 54 %); the whole period only when the newest period has too few tokens
        spot.append("Same entry and conditions: " + (_lead(h) or h["text"]))
        spot_f.update(fk["key"] for fk in h["factors"])
    for lk in look:
        # 9.12. (review): the lookalike's conditions taken once; popped inside the loop they were gone after the
        # first condition, and every later one was listed as missing whatever the lookalike had
        lk_fv = lk.pop("_fv", None) or {}
        diff = [k for k in FKEYS if fv.get(k) and not lk_fv.get(k)][:2]
        if diff:
            spot.append(f"Unlike {lk['symbol']} (similar start, died), it had: " + "; ".join(FLABEL[k] for k in diff)
                        + ".")
            spot_f.update(diff)
    if not spot:
        spot.append("Watch the same entry and compare with the lookalikes below: a similar start often ended in a "
                    "death within days. Not financial advice.")
    for lk in look:
        lk.pop("_fv", None)
    snap = dex_snaps.get(tok) or {}
    s_last = snap.get("2h") or snap.get("30m") or {}
    hd = _q_one(ctx, "holders_full", pool)
    ment, ment_win = _mention_hours(ctx["mentions"].get(tok, ()), created, te)
    return {
        "slug": _slug(sym, pool), "token": tok, "pool": pool, "name": f.get("name"), "symbol": sym,
        "launchpad": f.get("launchpad"), "graduated_ts": created, "fdv_grad": f.get("fdv0"),
        "entry": entry, "fallback": fallback,
        "top": {"ts": r[R_TTOP], "x_from_entry": r[R_TOP], "mcap": _r(top_mcap, 0)},
        "after": after, "why": why[:6], "spot_next": spot[:3], "timeline": tl,
        # 9.12. (judge audit): the conditions the "how to spot" lines name (the pages say how a reader can use them)
        "spot_factors": [k for k in FKEYS if k in spot_f],
        "first_buyers": fbs,
        "tracked_wallets": [{"wallet": w, "ts": t, "side": s, "sol": _r(sol, 3)} for t, w, s, sol in tracked[:20]
                            if _wallet_ok(w)],
        "calls": [{"handle": h, "ts": t, "mcap": _r(mc, 0), "before_entry": t < te} for t, h, mc in calls[:20]],
        "mentions": ment, "mentions_window": ment_win,
        "dex": {"paid_profile_ts": next((t for t, k in (paid or []) if k == "tokenProfile"), None),
                "paid": [{"ts": t, "kind": k, "before_entry": t < te} for t, k in (paid or [])][:10],
                "website": s_last.get("website") or None, "x": s_last.get("x") or None,
                "telegram": s_last.get("telegram") or None, "boosts": s_last.get("boosts"),
                "as_of": s_last.get("ts"), "orders_read": paid is not None},
        "creator": ({"wallet": f["creator"] if _wallet_ok(f["creator"]) else None, "launched": cr[0], "died": cr[1],
                     "crashed": cr[2], "period": _creator_period(ctx["creators"], f)} if cr else None),
        "holders": hd,
        "lookalikes": look,
    }


def _mention_hours(mts, created, te, max_rows=200):
    """Mentions per hour for a winner's table, and its window. 9.12. (judge audit): the table covered one day before
    bonding to 7 days after, while the reason "a mention before the entry" counts every earlier mention, so a reason
    could sit next to an empty or later-only table. The window now starts at the earliest mention counted before the
    entry (or a day before bonding, whichever is earlier) and ends 7 days after bonding, or at the last hour shown when
    the table is cut at max_rows hours."""
    mts = sorted(mts)
    before = bisect.bisect_left(mts, te)
    start = min(created - DAY, mts[0]) if before else created - DAY
    start -= start % H
    end = created + WEEK
    ment = {}
    for t in mts:
        if start <= t <= end:
            h0 = t - t % H
            ment[h0] = ment.get(h0, 0) + 1
    rows = [{"ts": k, "n": v} for k, v in sorted(ment.items())]
    if len(rows) > max_rows:
        rows = rows[:max_rows]
        end = rows[-1]["ts"] + H - 1
    return rows, {"from": int(start), "to": int(end), "before_entry": before, "entry_ts": te}


def _q_one(ctx, key, pool):
    h = ctx.get("holders_full", {}).get(pool)
    if not h:
        return None
    return {"at_grad": h[0], "at_1h": h[1], "at_24h": h[2], "max_7d": h[3]}


def _creator_period(cidx, f):
    v = cidx.get(f.get("creator") or "")
    if not v:
        return None
    return {"from": v[0][0], "to": v[-1][0], "n": len(v)}


def _lookalikes(r, f, fv, fates, ctx, recs_by):
    """1-2 tokens with the same entry, a market cap within 30 % at the entry, graduated within 21 days of this one,
    that died within 7 days of their entry (or never went 2x and died)."""
    out = []
    best = []
    for x, _fm, _om in recs_by.get(r[R_EID], []):
        if x[R_POOL] == r[R_POOL]:
            continue
        g = fates[x[R_POOL]]
        if abs(g["created_ts"] - f["created_ts"]) > 21 * DAY or not x[R_MCAP] or not r[R_MCAP]:
            continue
        ratio = x[R_MCAP] / r[R_MCAP]
        if not (0.7 <= ratio <= 1.3):
            continue
        dead = x[R_A7] is False or (g["event"] is not None and g["created_ts"] + g["event"] * H <= x[R_TE] + WEEK)
        if not dead:
            continue
        gv = _factors(x, g, ctx)
        same = sum(1 for k in FKEYS if fv.get(k) is not None and gv.get(k) == fv.get(k))
        # 9.12. (second review): a comparable start is also a similar age at the entry (a market-cap level reached
        # days later is another start, however close the market cap)
        far = abs(x[R_AGE] - r[R_AGE]) > max(6.0, 0.5 * r[R_AGE])
        best.append((far, -same, abs(math.log(ratio)), abs(g["created_ts"] - f["created_ts"]), x, g, gv))
    best.sort(key=lambda t: t[:4])
    for _far, _s, _lr, _dt, x, g, gv in best[:2]:
        died_h = (g["created_ts"] + g["event"] * H - x[R_TE]) / H if g["event"] is not None else None
        sym = _symbol(g.get("name"), g.get("token"))
        shared = [FLABEL[k] for k in FKEYS if fv.get(k) and gv.get(k)]
        why = (f"same entry ({_entry_label(x[R_EID])['label']}) at {_money(x[R_MCAP])}, {x[R_AGE]:.0f} h after "
               f"bonding, graduated {_date(g['created_ts'])}" + ("; also " + "; ".join(shared[:2]) if shared else ""))
        outcome = ((f"died {died_h:.0f} h after the entry" if died_h is not None else "died within 7 days") +
                   f"; from the entry to the top {_xs(x[R_TOP])}; price 24 h after the entry "
                   f"{_xs(x[R_PX24] / x[R_PE]) if x[R_PX24] else '?'}, 7 days after the entry "
                   f"{_xs(x[R_PX7] / x[R_PE]) if x[R_PX7] else '?'}")
        out.append({"symbol": sym, "pool": x[R_POOL], "token": g.get("token"), "why_similar": why,
                    "outcome": outcome, "_fv": gv})
    return out


# ---------- wallets, social, inventory --------------------------------------------------------------------------------

def _wallets(first_buyers, fates, winners, tracked_since, ctx):
    """Wallets that were first buyers in several winners, then wallets that were first buyers in many graduations
    with an unusual share of 2x (a descriptive record over the whole window, with counts)."""
    win_pools = {w["pool"] for w in winners}
    stats = {}
    for pool, fb in first_buyers.items():
        f = fates[pool]
        x2 = (f.get("peak_x") or 0) >= 2
        dead = f["event"] is not None and f["event"] <= 168
        inw = pool in win_pools
        for w, _ts in fb:
            s = stats.get(w)
            if s is None:
                stats[w] = (1, int(x2), int(dead), int(inw))
            else:
                stats[w] = (s[0] + 1, s[1] + x2, s[2] + dead, s[3] + inw)
    tot = sum(s[0] for s in stats.values()) or 1
    base = sum(s[1] for s in stats.values()) / tot
    picks = []
    for w, s in stats.items():
        if s[3] >= 2:
            picks.append((0, -s[3], -s[1], w))
        elif s[0] >= 5:
            _rate, lo, _hi = wilson(s[1], s[0])
            if lo > base:
                picks.append((1, -lo, -s[0], w))
    picks.sort()
    listed = []
    for p in picks:                      # the address check (a curve test) only for the few that would be listed
        if len(listed) >= 15:
            break
        if _wallet_ok(p[3]):
            listed.append(p)
    seen = {p[3]: [] for p in listed}      # second pass: the tokens of the listed wallets only
    for pool, fb in first_buyers.items():
        for w, ts in fb:
            if w in seen:
                seen[w].append((ts, pool))
    out = []
    for _g, _a, _b, w in listed:
        s = stats[w] + (seen[w],)
        rec = sorted(s[4])[-5:]
        recent = []
        for ts, pool in reversed(rec):
            f = fates[pool]
            px = f.get("px") or (None, None)
            # 9.12. (second review): x is the move from the graduation price to the top of the first week, so the
            # price 24 h and 7 days after the graduation go with it (owner, 9.12.); None where the path does not reach
            recent.append({"symbol": _symbol(f.get("name"), f.get("token")), "pool": pool, "ts": ts,
                           "x": f.get("peak_x"), "h24_x": px[0], "d7_x": px[1]})
        first_ts, last_ts = min(t for t, _p in s[4]), max(t for t, _p in s[4])
        out.append({"wallet": w, "first_buyer_in": s[0], "x2": s[1], "dead": s[2], "in_winners": s[3],
                    "tracked": w in tracked_since, "recent": recent,
                    "text": (f"Among the first {FIRST_N} buyers of {s[0]} graduations (seen {_date(first_ts)} to "
                             f"{_date(last_ts)}): {s[1]} reached 2x their graduation price in their first week, "
                             f"{s[2]} died within it"
                             # 9.12. (integration): the page lists the wallet's most recent tokens, not the winners
                             + (f"; among the first buyers of {s[3]} of the winners on the Winners page" if s[3]
                                else "") + ".")})
    return out


def _wallets_basis(first_buyers, fates):
    """10.12. (Helius plan): what the wallets list is built from, for the page: the graduations with first buyers, the
    period of their graduations and how many different wallets were among their first buyers."""
    ts = [fates[p]["created_ts"] for p in first_buyers if p in fates]
    ws = set()
    for fb in first_buyers.values():
        ws.update(w for w, _t in fb)
    return {"n_graduations": len(ts), "from_ts": min(ts) if ts else None, "to_ts": max(ts) if ts else None,
            "n_wallets": len(ws), "first_n": FIRST_N}


def _social(recs_by, fates, ctx, winners, split_ts=None, nd=NEWEST_DAYS):
    """The mentions comparison at the first time a token reached 250k $ (100k $ when there is no such entry), with
    Wilson intervals and the newest period's numbers. 9.12. (second review): it named no level and had no interval and
    no newest check, so a chance difference read like a finding."""
    eid = "mcap_250k" if recs_by.get("mcap_250k") else "mcap_100k"
    recs = recs_by.get(eid) or []
    level = _entry_label(eid)["value"]
    with_m = [r for r, _fm, om in recs if om & FBIT["mentions"]]
    yes = [r for r, fm, _om in recs if fm & FBIT["mentions"] and r[R_X2] is not None]
    no = [r for r, fm, om in recs if om & FBIT["mentions"] and not fm & FBIT["mentions"] and r[R_X2] is not None]
    n_tok = sum(1 for t in ctx["mentions"] if ctx["mentions"][t])
    text = ""

    def rate(rs):
        return wilson(sum(1 for r in rs if r[R_X2]), len(rs))

    if len(yes) >= MIN_N and len(no) >= MIN_N:
        ry, ly, hy = rate(yes)
        rn, ln, hn = rate(no)
        text = (f"In the past, tokens mentioned in the free X feed before they first reached {_money(level)} market "
                f"cap went 2x before halving in {_pct(ry)} of cases (95 % interval {_pct(ly)}-{_pct(hy)}, "
                f"n = {len(yes):,}), against {_pct(rn)} without a mention ({_pct(ln)}-{_pct(hn)}, n = {len(no):,}).")
        if ly <= hn and ln <= hy:
            text += " The intervals overlap: no clear difference."
        if split_ts is not None:
            def newer(rs):
                return [r for r in rs if r[R_TE] - r[R_AGE] * H >= split_ts]
            yn, nn = newer(yes), newer(no)
            if len(yn) >= MIN_NEW and len(nn) >= MIN_NEW:
                text += (f" On the newest {nd} days: {_pct(rate(yn)[0])} (n = {len(yn):,}) against "
                         f"{_pct(rate(nn)[0])} (n = {len(nn):,}).")
            else:
                text += f" Too few on the newest {nd} days to check."
        text += " Free data only; not financial advice."
    elif with_m:
        text = f"Mentions are known for {len(with_m):,} entries so far; too few to compare."
    rows = []
    for w in winners:
        tok = w.get("token")
        te = (w.get("entry") or {}).get("ts") or 0
        m = ctx["mentions"].get(tok, ())
        rows.append({"token": tok, "symbol": w.get("symbol"), "slug": w.get("slug"),
                     "mentions_before_entry": bisect.bisect_left(m, te),
                     "calls_before_entry": sum(1 for c in (ctx.get("calls_all") or ctx["calls"]).get(tok, ())
                                               if c[0] < te),
                     "first_mention_ts": m[0] if m else None})
    return {"n_tokens_with_mentions": n_tok, "text": text, "rows": rows}


# 10.12. (Helius plan): where the first buyers of a graduation come from, in the inventory's words
FB_SOURCE_INV = (("trades", "coingecko", "first buyers from every stored trade of the first 30 minutes"),
                 ("gecko", "coingecko", "first buyers from CoinGecko's trades read back to the graduation"),
                 ("helius", "solana", "first buyers from Solana's transaction history, read from the bonding moment"))


def _inventory(lcon, P, fates, entries, calls, tracked_first, mentions, dex_info, first_buyers, recs_tool, bond,
               fb_src=None):
    created = [f["created_ts"] for f in fates.values()]

    def mx(con, table):
        r = _q(con, f"SELECT MAX(rowid) FROM {table}")
        return r[0][0] or 0 if r else 0

    inv = [{"source": "tracker", "what": "graduations with a price path (one per token)", "rows": len(fates),
            "from_ts": min(created), "to_ts": max(created)},
           {"source": "tracker", "what": "entries measured (age, market cap, tool)", "rows": len(entries),
            "from_ts": min(created), "to_ts": max(created)}]
    # counts by the largest rowid (instant; "about"): a COUNT or MIN / MAX over these tables would hold the read lock
    inv.append({"source": "tracker", "what": "hourly candles (about)", "rows": mx(lcon, "candles"),
                "from_ts": min(created), "to_ts": None})
    # 10.12. (Helius plan): early_trades holds every trade of the first 30 minutes for the older reads and, since
    # then, only the first buy of each of a pool's first 10 buyers, so its row count is no longer "trades of the first
    # 30 minutes"
    inv.append({"source": "tracker", "what": "stored early trades and first buys (about)",
                "rows": mx(lcon, "early_trades"), "from_ts": None, "to_ts": None})
    fts = [fates[p]["created_ts"] for p in first_buyers if p in fates]
    inv.append({"source": "tracker", "what": f"graduations with their first buyers (the first {FIRST_N} per token)",
                "rows": len(first_buyers), "from_ts": min(fts) if fts else None, "to_ts": max(fts) if fts else None})
    fb_src = fb_src or {}
    for key, src, what in FB_SOURCE_INV:
        # 22.12.: 'chain' is the same history through the public node: one row with 'helius'
        ps = [p for p in first_buyers if fb_src.get(p) in ((key, "chain") if key == "helius" else (key,)) and p in fates]
        if ps:
            ts = [fates[p]["created_ts"] for p in ps]
            inv.append({"source": src, "what": what, "rows": len(ps), "from_ts": min(ts), "to_ts": max(ts)})
    empty = _fb_read_counts(lcon, set(fates)).get("empty", 0)
    if empty:
        inv.append({"source": "tracker", "what": "graduations whose first-buyer read found no buys", "rows": empty,
                    "from_ts": None, "to_ts": None})
    for name, n, d in (("kol", sum(len(v) for v in calls.values()),
                        "influencer calls of these tokens read live from followed accounts"),
                       ("wallets", sum(v[1] for v in tracked_first.values()),
                        "tracked wallets' trades of these tokens"),
                       ("hype", sum(len(v) for v in mentions.values()), "free X mentions of these tokens"),
                       ("tool", sum(len(v) for v in recs_tool.values()), "recommendations the tool recorded")):
        inv.append({"source": name, "what": d, "rows": n, "from_ts": None, "to_ts": None})
    inv.append({"source": "dexscreener", "what": "tokens whose paid orders were read", "rows": dex_info.get("read", 0),
                "from_ts": dex_info.get("since"), "to_ts": None})
    r = (bond or {}).get("bond")
    if r:
        inv.append({"source": "bondmodel", "what": "pump.fun launches in the bonding model's test",
                    "rows": r.get("n_test") or 0, "from_ts": r.get("od_ts"), "to_ts": r.get("do_ts")})
    return inv


# ---------- the job ---------------------------------------------------------------------------------------------------

COMPUTE_EVERY_S = float(os.environ.get("HKANALIZA_EVERY_H", "3")) * H


def _rss_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    except Exception:  # noqa: BLE001
        return None


def _night():
    try:
        from ops import heavy
        return heavy.night_hours() is not None and heavy.night_now()
    except Exception:  # noqa: BLE001 - unreadable: compute as by day
        return False


def job(now=None, force=False, client=None, log=print):
    """(1) the free DexScreener step (longtail/dexsnap.collect), (2) compute + write_cache when the cache is missing,
    of another version or older than COMPUTE_EVERY_S (not in the night window, unless there is no cache at all). One
    step never stops the other; returns 0."""
    now = int(time.time() if now is None else now)
    try:
        from longtail import dexsnap
        c = dexsnap.collect(now=now, client=client, log=log)
        log(f"hkdex: {c['snap']} snapshots, {c['orders']} order reads, {c['errors']} errors, {c['due']} due")
    except Exception as e:  # noqa: BLE001
        log(f"hkdex: {type(e).__name__}: {e}")
    try:
        old = read_cache()
        if not force and old and now - (old.get("computed") or 0) < COMPUTE_EVERY_S:
            return 0
        if not force and old and _night():
            return 0       # the night window (01-06 Zagreb) belongs to the heavy jobs: the old cache stays until 06
        t0 = time.time()
        fb = []
        d = compute(now=int(time.time()), log=log, fb_out=fb)
        d["compute_s"] = round(time.time() - t0, 1)
        write_cache(d)
        if fb:   # 10.12. (Helius plan): the token check's first buyers; a failure here never costs the cache
            try:
                write_fb(fb[0], fb_path(default_paths()["survival"]))
            except Exception as e:  # noqa: BLE001
                log(f"hkanaliza: first-buyer file: {type(e).__name__}: {e}")
        log(f"hkanaliza: {d['window']['n_graduations']:,} graduations, {d['tried']:,} tried, "
            f"{d.get('held_n', 0)} held, {len(d['winners'])} winners in {d['compute_s']} s, max RSS {_rss_mb():.0f} MB")
    except Exception as e:  # noqa: BLE001
        log(f"hkanaliza: {type(e).__name__}: {e}")
    return 0


# example of the full shape for tests only (never shown on a production page): made-up base58 strings
SAMPLE = {
    "v": 1, "computed": 1796900000,
    "window": {"from": 1790000000, "to": 1796800000, "n_graduations": 1200, "launchpads": ["pump.fun"],
               "split_ts": 1794200000, "newest_days": 30},
    "method": ["SAMPLE: an obviously fake example of the analysis for tests."],
    "inventory": [{"source": "tracker", "what": "graduations with a price path (one per token)", "rows": 1200,
                   "from_ts": 1790000000, "to_ts": 1796800000}],
    "tried": 540, "found": 12, "held_n": 2,
    "rules": [{
        "id": "mcap_250k.all.calls1.x2_before_half", "launchpad": "all",
        "entry": {"kind": "mcap", "value": 250000, "label": "that first reached 250k $ market cap"},
        "factors": [{"key": "calls1", "label": "at least one influencer call before the entry", "value": True}],
        "outcome": {"key": "x2_before_half", "label": "went 2x before halving"}, "direction": "up",
        "n": 120, "rate": 0.41, "lo": 0.33, "hi": 0.5, "base": {"n": 900, "rate": 0.27},
        "older": {"n": 90, "rate": 0.42, "lo": 0.32, "hi": 0.52, "base_rate": 0.27},
        "newest": {"n": 30, "rate": 0.4, "lo": 0.25, "hi": 0.58, "base_rate": 0.26, "base_n": 200}, "held": True,
        "entry_to_top": {"median": 1.8, "p75": 3.1},
        "after": {"h24_median": 0.9, "d7_median": 0.4, "h24_n": 118, "d7_n": 110},
        "text": "SAMPLE: in the past, tokens that first reached 250k $ ... (n = 120).",
        "newest_text": "SAMPLE: on the newest 30 days, ... (n = 30)."}],
    "boxes": [{"kind": "enter", "title": "SAMPLE box", "lines": ["SAMPLE line one (n = 120).", "SAMPLE line two."],
               "rule_ids": ["mcap_250k.all.calls1.x2_before_half"]},
              {"kind": "wait", "title": "SAMPLE wait", "lines": ["SAMPLE (n = 300)."], "rule_ids": []},
              {"kind": "before_bonding", "title": "SAMPLE before", "lines": ["SAMPLE (n = 5000)."], "rule_ids": []}],
    "social": {"n_tokens_with_mentions": 40, "text": "SAMPLE social text (n = 40).",
               "rows": [{"token": "SMPLtok1Gx7PqRw3Ez5Ty8Uk2Hj4Nb6Vc9pump", "symbol": "SAMPLE1",
                         "slug": "sample1-smpl1a",
                         "mentions_before_entry": 3, "calls_before_entry": 1, "first_mention_ts": 1795000000}]},
    "tested": [{"key": "calls1", "label": "at least one influencer call before the entry", "status": "no_difference",
                "entry": {"id": "age_2h", "label": "still trading 2 h after bonding"},
                "outcome": {"key": "x2_before_half", "label": "went 2x before halving"},
                "n": 400, "rate": 0.31, "lo": 0.27, "hi": 0.36, "base": {"n": 4000, "rate": 0.29},
                "newest": {"n": 90, "rate": 0.3, "lo": 0.21, "hi": 0.4, "base_n": 700, "base_rate": 0.27},
                "held": None, "n_without": None, "source": None, "small": None,
                "text": "SAMPLE: on the older months, ... (n = 400): no clear difference."}],
    "before_bonding": {"n": 5000, "auc": 0.71, "top1_precision": 0.12, "top5_precision": 0.06, "base_rate": 0.01,
                       "text": "SAMPLE before-bonding text (n = 5000).", "signals": ["SAMPLE signal"],
                       "reliable": True, "verdict": None},
    "wallets": [{"wallet": "SMPLwa11et7Kq3Zr9Vx2Ny5Mb8Lc4Hd6Fg1Jt", "first_buyer_in": 9, "x2": 5, "dead": 2,
                 "in_winners": 2, "tracked": False,
                 "recent": [{"symbol": "SAMPLE1", "pool": "SMPLpoo1Aq9Wz3Xe7Rt5Yu2Ho8Pa4Sd6Fg", "ts": 1795000000,
                             "x": 3.2, "h24_x": 1.4, "d7_x": 0.5}],
                 "text": "SAMPLE wallet text (n = 9)."}],
    "wallets_basis": {"n_graduations": 1100, "from_ts": 1790000000, "to_ts": 1796800000, "n_wallets": 6000,
                      "first_n": 10},
    "winners": [{
        "slug": "sample1-smpl1a", "token": "SMPLtok1Gx7PqRw3Ez5Ty8Uk2Hj4Nb6Vc9pump",
        "pool": "SMPLpoo1Aq9Wz3Xe7Rt5Yu2Ho8Pa4Sd6Fg",
        "name": "SAMPLE1 / SOL", "symbol": "SAMPLE1", "launchpad": "pump.fun", "graduated_ts": 1795000000,
        "fdv_grad": 60000.0,
        "entry": {"kind": "rule", "ts": 1795010000, "mcap": 250000, "price": 0.00025, "source": "rule entry",
                  "rule_id": "mcap_250k.all.calls1.x2_before_half", "recorded_ts": None, "recorded_mcap": None},
        "fallback": False,
        "top": {"ts": 1795100000, "x_from_entry": 4.0, "mcap": 1000000},
        "after": {"h24_x": 1.5, "d7_x": 0.6, "now_x": 0.2},
        "why": ["SAMPLE: at least one influencer call before the entry."], "spot_next": ["SAMPLE spot."],
        "spot_factors": ["calls1"],
        "timeline": [{"ts": 1795000000, "kind": "bonding", "text": "SAMPLE bonded."},
                     {"ts": 1795010000, "kind": "entry", "text": "SAMPLE entry."},
                     {"ts": 1795100000, "kind": "top", "text": "SAMPLE top."}],
        "first_buyers": [{"wallet": "SMPLwa11et7Kq3Zr9Vx2Ny5Mb8Lc4Hd6Fg1Jt", "ts": 1795000030,
                          "prior": {"n": 4, "x2": 3, "dead": 1}, "tracked": False}],
        "tracked_wallets": [], "calls": [{"handle": "sample_caller", "ts": 1795005000, "mcap": 180000,
                                          "before_entry": True}],
        "mentions": [{"ts": 1795003600, "n": 2}],
        "mentions_window": {"from": 1794913600, "to": 1795604800, "before_entry": 2, "entry_ts": 1795010000},
        "dex": {"paid_profile_ts": 1795002000, "paid": [{"ts": 1795002000, "kind": "tokenProfile",
                                                         "before_entry": True}],
                "website": None, "x": None, "telegram": None, "boosts": None, "as_of": None, "orders_read": True},
        "creator": {"wallet": None, "launched": 2, "died": 2, "crashed": 0,
                    "period": {"from": 1794000000, "to": 1795000000, "n": 3}},
        "holders": {"at_grad": 300, "at_1h": 520, "at_24h": 900, "max_7d": 1100},
        "lookalikes": [{"symbol": "SAMPLE2", "pool": "SMPLpoo2Bw8Xc4Vn6Mk2Lj9Hg3Fd5Sa7Qe",
                        "token": "SMPLtok2Hy8RrQw4Ex6Ry9Tu3Gh5Jk7Mn2pump",
                        "why_similar": "SAMPLE similar.", "outcome": "SAMPLE died 30 h after the entry."}],
    }],
    "collecting": [{"what": "SAMPLE DexScreener snapshots", "since_ts": 1796900000, "text": "SAMPLE collecting."}],
}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    cmd = a[0] if a else "job"
    try:   # the scheduler's children already run at nice 10 (start.sh); never above it
        if os.nice(0) < 10:
            os.nice(10 - os.nice(0))
    except OSError:
        pass
    if cmd == "job":
        return job(force="--force" in a)
    if cmd == "compute":
        t0 = time.time()
        d = compute(log=print)
        print(json.dumps({k: d.get(k) for k in ("window", "tried", "found", "held_n", "boxes")}, indent=1)[:4000])
        print(f"{time.time() - t0:.1f} s, max RSS {_rss_mb():.0f} MB")
        return 0
    print("usage: python3 longtail/hkanaliza.py [job [--force] | compute]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
