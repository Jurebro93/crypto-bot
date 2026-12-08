"""Honest public statistics of one X account or Telegram channel, from kol.db (9.11.2026, SEO plan 7.11.).

The private score (kol/score.py) counts a call as a hit when the 24 h candle wick reached +50 %; on meme coins a wick
is not a sale anyone made, and accounts with 100 % such "hits" had median 24 h returns of -84 to -99 %. The public
pages therefore show tradable outcomes only, on CLEAN calls:
  - kind 'call' (not bot posts, brags, warnings, wallet swaps), outcome measured (max24 not NULL), not marked bad;
  - not from an account flagged as a bot;
  - not found through outcome-selected sources (kol_win, kol_search, backfill, kol_trend, x_buzz: those searches
    start from tokens that already rose, so every call they return looks good by construction);
  - not a late call (pre2h >= 1.0: the price had already doubled in the 2 h before the post);
  - older than the public delay (fresh calls are for members);
  - 8.12. (audit influenceri-1): only the account's FIRST call on a token (its earliest kind 'call' post on that
    token not marked bad, as ui/kolsummary._day24 and kol/score count): a token posted 8 times is one call, not 8.
    The clean filters above apply to that first call; when it is not clean (late, from a winner search, unmeasured),
    the token does not count at all, so a later repeat on an already running token cannot stand in for it;
  - market cap at the call at least FLOOR (kol/minute.MIN_MCAP, 30k $) or unknown, the site-wide floor.
Metrics: n, share with the price higher 1 h after the post (up1h), share that reached +15 % within 24 h (hit15), median
24 h return (med24), share that fell 90 %+ (rug), best and worst 24 h return, per-month history, time-of-day split.
Fewer than MIN_CLEAN clean calls = "premalo podataka": the page says so, carries noindex and makes no claim.
"""
import json
import sqlite3
import statistics
import threading
import time

MIN_CLEAN = 10
BIASED_SOURCES = ("kol_win", "kol_search", "backfill", "kol_trend", "x_buzz")
PUBLIC_DELAY_S = 86400
HIT = 0.15
RUG = -0.9
FLOOR = 30000            # = kol/minute.MIN_MCAP (test_influenceri_offline checks they agree)

# 8.12. (audit influenceri-1, presjek-2): the ONE definition of a clean call, shared by every public number built on
# influencer calls (profiles, leaderboard, baseline, sitemap counts, API, check-influencer, home page and pricing
# strips in ui/naslovnica). Read FROM source(...) WHERE CLEAN: source() numbers every account's non-bad posts on a
# token in time order (rn 1 = its first call on that token) and keeps the alias `calls`, so outer column names and
# subqueries work as before. One sort per query (a correlated NOT EXISTS per row took 10-40x longer on 400k calls).
# Its first placeholder is the end of the read (ts < ?: the first call of a token before the end is its first call
# at all, so nothing earlier is needed), then the handle when handle=True.
_SRC_COLS = ("handle", "token", "ts", "max24", "pre2h", "mcap0", "source")
CLEAN = ("calls.rn = 1 AND calls.max24 IS NOT NULL AND COALESCE(calls.pre2h, 0) < 1.0 "
         f"AND (calls.mcap0 IS NULL OR calls.mcap0 >= {FLOOR}) "
         f"AND COALESCE(calls.source, '') NOT IN ({','.join(repr(x) for x in BIASED_SOURCES)})")


def source(extra=(), handle=False):
    """'(SELECT ...) calls' for FROM: the calls columns _SRC_COLS plus `extra` (SQL on the table alias c, e.g.
    'c.r24h' or 'NULL AS r6h') and rn; placeholders: end ts, then the handle when handle=True."""
    cols = ", ".join([f"c.{x}" for x in _SRC_COLS] + list(extra))
    return (f"(SELECT {cols}, ROW_NUMBER() OVER (PARTITION BY c.handle, c.token ORDER BY c.ts, c.rowid) AS rn "
            f"FROM calls c WHERE c.kind = 'call' AND c.bad IS NULL AND c.ts < ?{' AND c.handle = ?' if handle else ''}) calls")


def _bots(con):
    try:
        return {h for (h,) in con.execute("SELECT handle FROM kols WHERE COALESCE(bot, 0) = 1")}
    except sqlite3.OperationalError:
        return set()


def clean_calls(con, handle, now=None):
    """[dict(ts, token, symbol, url, mcap0, r1h, r24h, max24, r6h, vol_lift, views, deleted_ts)] of the clean,
    measured calls of one handle, newest first: one row per token (module doc). 3.12.: r6h too (the profile's
    follow-every-call simulator); a kol.db without the column gives r6h None. 8.12.: vol_lift and views for the
    profile's "Does the market listen?" block, so it reads the same calls as the rest of the page (audit
    influenceri-6); deleted_ts (kol/deleted.py: the post later disappeared from X; the call keeps counting) for the
    hollow dots of the profile's chart, None in a kol.db without the column."""
    now = now or time.time()
    keys = ("ts", "token", "symbol", "url", "mcap0", "r1h", "r24h", "max24", "r6h", "vol_lift", "views", "deleted_ts")
    for r6 in (("c.r6h", "c.vol_lift", "c.views", "c.deleted_ts"),
               ("c.r6h", "c.vol_lift", "c.views", "NULL AS deleted_ts"),
               ("c.r6h", "NULL AS vol_lift", "NULL AS views", "NULL AS deleted_ts"),
               ("NULL AS r6h", "NULL AS vol_lift", "NULL AS views", "NULL AS deleted_ts")):
        try:
            rows = con.execute(f"""SELECT ts, token, symbol, url, mcap0, r1h, r24h, max24, r6h, vol_lift, views, deleted_ts
                FROM {source(("c.symbol", "c.url", "c.r1h", "c.r24h") + r6, handle=True)} WHERE {CLEAN}
                ORDER BY ts DESC""", (int(now - PUBLIC_DELAY_S), handle)).fetchall()
        except sqlite3.OperationalError:
            continue
        return [dict(zip(keys, r)) for r in rows]
    return []


def _share(xs, pred):
    xs = [x for x in xs if x is not None]
    return (sum(1 for x in xs if pred(x)) / len(xs)) if xs else None


def stats(calls, now=None):
    """The honest numbers of a list of clean calls (see module doc). Always returns a dict; n may be 0."""
    now = now or time.time()
    r1 = [c["r1h"] for c in calls]
    r24 = [c["r24h"] for c in calls]
    mx = [c["max24"] for c in calls]
    with24 = [c for c in calls if c["r24h"] is not None]
    months = {}
    for c in calls:
        m = time.strftime("%Y-%m", time.gmtime(c["ts"]))
        d = months.setdefault(m, {"month": m, "n": 0, "hit15": 0, "rug": 0, "r24": []})
        d["n"] += 1
        d["hit15"] += (c["max24"] or 0) >= HIT
        d["rug"] += c["r24h"] is not None and c["r24h"] <= RUG
        if c["r24h"] is not None:
            d["r24"].append(c["r24h"])
    hist = []
    for m in sorted(months):
        d = months[m]
        hist.append({"month": m, "n": d["n"], "hit15": d["hit15"] / d["n"], "rug": d["rug"] / d["n"],
                     "med24": statistics.median(d["r24"]) if d["r24"] else None})
    from kol import sessions
    sess = {}
    for c in calls:
        s = sessions.session_of(c["ts"])
        sess[s] = sess.get(s, 0) + 1
    first = min((c["ts"] for c in calls), default=None)
    return {
        "n": len(calls), "enough": len(calls) >= MIN_CLEAN,
        "up1h": _share(r1, lambda x: x > 0), "hit15": _share(mx, lambda x: x >= HIT),
        "med24": statistics.median([x for x in r24 if x is not None]) if any(x is not None for x in r24) else None,
        "med1h": statistics.median([x for x in r1 if x is not None]) if any(x is not None for x in r1) else None,
        "rug": _share(r24, lambda x: x <= RUG),
        "best": max(with24, key=lambda c: c["r24h"]) if with24 else None,
        "worst": min(with24, key=lambda c: c["r24h"]) if with24 else None,
        "months": hist, "sessions": sess, "since": first,
    }


def baseline(con, now=None, min_n=MIN_CLEAN, cache=None):
    """Median up1h / hit15 / med24 across every account with at least min_n clean calls: the bar a profile is
    compared with ("isto kao prosjek" is the honest default). Cached for the process for an hour."""
    now = now or time.time()
    cache = _BASE if cache is None else cache
    if cache.get("ts", 0) > now - 3600 and cache.get("v"):
        return cache["v"]
    with _BASE_LOCK:   # 23.11. (hitno): a burst of profile pages read every call of every account once each
        if cache.get("ts", 0) > now - 3600 and cache.get("v"):
            return cache["v"]
        return _baseline(con, now, min_n, cache)


def _baseline(con, now, min_n, cache):
    bots = _bots(con)
    ups, hits, meds, accounts = [], [], [], 0

    def one(v):
        nonlocal accounts
        if len(v) < min_n:
            return
        accounts += 1
        u = _share([x[0] for x in v], lambda x: x > 0)
        hh = _share([x[2] for x in v], lambda x: x >= HIT)
        r = [x[1] for x in v if x[1] is not None]
        if u is not None:
            ups.append(u)
        if hh is not None:
            hits.append(hh)
        if r:
            meds.append(statistics.median(r))
    # 23.11. (hitno): one account at a time (ORDER BY handle, the calls_handle index) instead of every call of every
    # account in memory twice (fetchall + per-handle lists: ~120 MB on a 300k-call fixture); the medians are the same
    cur, v = None, []
    try:
        for h, r1, r24, mx in con.execute(f"""SELECT handle, r1h, r24h, max24 FROM {source(("c.r1h", "c.r24h"))}
            WHERE {CLEAN} AND handle NOT LIKE 'w:%' AND handle NOT LIKE 'tg:%' ORDER BY handle""",
                                           (int(now - PUBLIC_DELAY_S),)):
            if h in bots:
                continue
            if h != cur:
                one(v)
                cur, v = h, []
            v.append((r1, r24, mx))
        one(v)
    except sqlite3.OperationalError:   # 19.11. (vlasnik, kol/tgout.py): the median account is an X account
        ups, hits, meds, accounts = [], [], [], 0
    v = {"accounts": accounts,
         "up1h": statistics.median(ups) if ups else None, "hit15": statistics.median(hits) if hits else None,
         "med24": statistics.median(meds) if meds else None}
    cache["ts"], cache["v"] = now, v
    return v


_BASE = {}
_BASE_LOCK = threading.Lock()


def board(con, now=None):
    """{handle: {"n", "up1h", "hit15", "med24", "rug"}} for every non-bot X account and Telegram channel (no wallet
    handles), from the same clean calls as its profile (8.12., audit influenceri-2/5 and presjek-3: the leaderboard
    showed the wick hit rate and the 'rug' flag of another sample). One pass in handle order; {} without kol.db."""
    now = now or time.time()
    bots = _bots(con)
    out, cur, v = {}, None, []

    def one(h, v):
        if not h or not v or h in bots:
            return
        r24 = [x[1] for x in v if x[1] is not None]
        out[h] = {"n": len(v), "up1h": _share([x[0] for x in v], lambda x: x > 0),
                  "hit15": _share([x[2] for x in v], lambda x: x >= HIT),
                  "med24": statistics.median(r24) if r24 else None, "rug": _share(r24, lambda x: x <= RUG)}
    try:
        for h, r1, r24, mx in con.execute(f"""SELECT handle, r1h, r24h, max24 FROM {source(("c.r1h", "c.r24h"))}
            WHERE {CLEAN} AND handle NOT LIKE 'w:%' ORDER BY handle""", (int(now - PUBLIC_DELAY_S),)):
            if h != cur:
                one(cur, v)
                cur, v = h, []
            v.append((r1, r24, mx))
        one(cur, v)
    except sqlite3.OperationalError:
        return {}
    return out


def clean_counts(con, now=None, prefix=None):
    """{handle: clean measured calls} for every non-bot handle (prefix 'tg:' = Telegram channels only, '' = X only)."""
    return {h: n for h, (n, _ts) in clean_last(con, now, prefix).items()}


def clean_last(con, now=None, prefix=None):
    """{handle: (clean measured calls, ts of the newest one)}: clean_counts plus the newest call (23.11., SEO: the
    sitemap's lastmod of a profile is the day its newest clean call went public, not today)."""
    now = now or time.time()
    bots = _bots(con)
    try:
        rows = con.execute(f"""SELECT handle, COUNT(*), MAX(ts) FROM {source()} WHERE {CLEAN}
            AND handle NOT LIKE 'w:%' GROUP BY handle""", (int(now - PUBLIC_DELAY_S),)).fetchall()
    except sqlite3.OperationalError:
        return {}
    out = {}
    for h, n, ts in rows:
        if h in bots:
            continue
        if prefix == "tg:" and not h.startswith("tg:"):
            continue
        if prefix == "" and h.startswith("tg:"):
            continue
        out[h] = (n, ts)
    return out


def pct(x, signed=False):
    if x is None:
        return "–"
    return f"{x * 100:+.0f}%" if signed else f"{x * 100:.0f}%"


def compare(s, base):
    """"better" | "worse" | "same" than the median account on up1h (a 5-point band), None when either is unknown.
    27.11.: shared by verdict() and the public API (ui/javniapi.py)."""
    b_up = (base or {}).get("up1h")
    if s.get("up1h") is None or b_up is None:
        return None
    return "better" if s["up1h"] > b_up + 0.05 else "worse" if s["up1h"] < b_up - 0.05 else "same"


def verdict(s, base, lang):
    """One honest sentence: what the clean calls say, compared with the median account, or 'premalo podataka'."""
    if not s["enough"]:
        # 8.12. (audit, rule of 27.11.): the minimum number of calls is a threshold and is not shown
        return ({"en": "Too little data: {n} measured calls so far, too few to say anything about this account. The "
                       "page is updated as calls are measured.",
                 "hr": "Premalo podataka: dosad {n} izmjerenih poziva, premalo da išta kažemo o računu. Stranica se "
                       "osvježava kako se pozivi mjere."}[lang]).format(n=s["n"])
    b_up = base.get("up1h")
    c = compare(s, base)
    better, worse = c == "better", c == "worse"
    if lang == "en":
        cmp_ = ("better than the median account" if better else "worse than the median account" if worse else
                "about the same as the median account")
        return (f"On {s['n']} clean measured calls, the price was higher one hour after the post {pct(s['up1h'])} of "
                f"the time ({cmp_}: {pct(b_up)} across {base.get('accounts', 0)} accounts), {pct(s['hit15'])} reached "
                f"+15 % within 24 hours, the median 24 h result was {pct(s['med24'], True)} and {pct(s['rug'])} of the "
                f"tokens fell 90 % or more. Past calls, not a prediction.")
    cmp_ = ("bolje od medijana računa" if better else "lošije od medijana računa" if worse else "otprilike kao medijan računa")
    return (f"Na {s['n']} čistih izmjerenih poziva cijena je sat nakon objave bila viša u {pct(s['up1h'])} slučajeva "
            f"({cmp_}: {pct(b_up)} na {base.get('accounts', 0)} računa), {pct(s['hit15'])} ih je doseglo +15 % unutar "
            f"24 sata, medijan rezultata nakon 24 h je {pct(s['med24'], True)}, a {pct(s['rug'])} tokena palo je 90 % ili "
            f"više. Prošli pozivi, ne predviđanje.")
