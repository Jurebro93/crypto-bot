"""Earlier graduations like this one (Long Tail plus, 8.12.2026): under the result of longtail/check, the five
earlier graduations of the same launchpad whose starting value (FDV at graduation) was closest to this token's, each
at least 7 days old so its outcome is known, with that outcome by the tracker's own rule.

Database only, 0 outside calls, bounded per request (the judges dropped the first design, an index of every pool
rebuilt every 30 minutes in the web process with a second pass over all candles):
  * one pools statement: the same launchpad's pools created more than 7 days before `now` whose starting value lies
    within a factor of FACTOR of the token's, closest first, at most MAX_ROWS rows back to Python, the earliest pool
    of each token only (one pools_token probe per returned row inside the same statement);
  * one statement per pool whose outcome is read (candles, else the live observations), at most k + 2 of them,
so at most k + 3 statements in all. Closest first means a pool within a factor of 2 always comes before one that
needs the wider window: the wider window is used only when the closer pools do not give k examples.

Which pools count is ui/longtailpub.pool_fates' rule: the launchpad by `_launchpad(row)`, `analyze.is_grad(fdv0)`,
one graduation per token (its earliest pool), the fate by `analyze.fate` on the same hourly path with the same
trailing 24 h volume. LT2 (9.12.): when longtail/lt2.py is there, each outcome is its `fate_one` row (the one rule
every page reads); the statement count is then lt2's per pool, still for at most k + 2 pools. A pool is shown only when its outcome at 7 days is known: dead by the rule within 7 days, or
alive with a path that reaches 7 days (a path that stops earlier without a death is left out, not guessed).

The visitor sees name, graduation date, "dead after 3.1 h" or "alive at 7 days", the peak multiple and a GeckoTerminal
link; never the window, the factor or any other threshold, and no wallet address.
"""
import math
import re
import time

WINDOW_H = 168        # the tracker's 7-day window: an example is older than this, so its outcome is known
FACTOR = 3.0          # internal: how far a starting value may be from the token's (never shown)
MAX_ROWS = 200        # rows of the pools statement that reach Python
K = 5                 # examples on the page
MIN_SHOWN = 3         # fewer examples: no block
SPARE_READS = 2       # outcome reads beyond k for pools whose path stops before 7 days (k + 3 statements in all)
NAME_MAX = 40
ADDR = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")

# the same launchpad's pools only (the dex is necessary for ui.longtailpub._launchpad, which decides), older than the
# window, starting value in the window, closest first; then the earliest pool of each token (a pool of the same token
# created at the same time or earlier, even one without a valid path, keeps this one out: never a pool that
# pool_fates would not keep). "+created_ts" keeps SQLite off the pools_created index: nearly every pool is older than
# the window, and one pass over the table was 4x faster than a row lookup per index entry (60k pools: 22 ms vs 88 ms).
_CANDIDATES = (
    "SELECT c.* FROM (SELECT * FROM pools WHERE dex=? AND +created_ts>0 AND +created_ts<? AND fdv0>=? AND fdv0<=? "
    "AND (token IS NULL OR token<>?) ORDER BY MAX(fdv0/?, ?/fdv0), created_ts DESC, pool LIMIT ?) c "
    "WHERE c.token IS NULL OR NOT EXISTS (SELECT 1 FROM pools q WHERE q.token=c.token AND q.pool<>c.pool "
    "AND COALESCE(q.created_ts, 0)<=c.created_ts)")
# one pool's hourly path as pool_fates reads it: its candles (ts > 0; -1 is the "fetched" marker), else its live
# observations (with the FDV of each reading: analyze.obs_price, as pool_fates reads a pool whose liquidity was pulled)
_PATH = ("SELECT 0, ts, o, c, v, NULL FROM candles WHERE pool=? AND ts>0 "
         "UNION ALL SELECT 1, ts, age_h, price, vol_h24, fdv FROM obs WHERE pool=? "
         "AND NOT EXISTS (SELECT 1 FROM candles WHERE pool=? AND ts>0) ORDER BY 1, 2")


def _dex(launchpad):
    try:
        from longtail.collect import LAUNCHPADS as L
    except Exception:  # noqa: BLE001 - the same fallback as ui.longtailpub._launchpad
        L = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}
    return (L.get(launchpad) or (None,))[0]


def _candidates(con, launchpad, fdv0, exclude_token, now):
    """The pools statement: [row], closest starting value first, at most MAX_ROWS long."""
    from longtail import analyze as A
    from ui import longtailpub as LT
    dex = _dex(launchpad)
    lo, hi = max(fdv0 / FACTOR, A.MIN_GRAD_FDV), min(fdv0 * FACTOR, A.MAX_GRAD_FDV)
    if dex is None or lo > hi:
        return []
    rows = LT._q(con, _CANDIDATES, dex, int(now - WINDOW_H * 3600), lo, hi, exclude_token or "", fdv0, fdv0,
                 MAX_ROWS)[:MAX_ROWS]
    lx = math.log(fdv0)
    out, seen = [], set()
    for r in sorted(rows, key=lambda r: (abs(math.log(r["fdv0"]) - lx), -(r["created_ts"] or 0), r["pool"] or "")):
        tok = r["token"]
        if LT._launchpad(r) != launchpad or not A.is_grad(r["fdv0"]) or (exclude_token and tok == exclude_token):
            continue
        if tok:
            if tok in seen:
                continue
            seen.add(tok)
        out.append(r)
    return out


def _fate_one():
    """longtail.lt2.fate_one (LT2: the one fate rule, shared with the tracker's pages) or None when that module is
    missing or broken: then the outcome is read as before it existed."""
    try:
        import importlib
        f = getattr(importlib.import_module("longtail.lt2"), "fate_one", None)
        return f if callable(f) else None
    except Exception:  # noqa: BLE001
        return None


def _at_7_days(row, ev, last, peak):
    """The example's outcome at 7 days from a fate (event age or None, last known age, peak multiple), or None when it
    is not known at 7 days (the path stops earlier without a death: left out, not guessed)."""
    if ev is not None and ev <= WINDOW_H:
        dead, alive = round(ev, 2), False
    elif last is not None and last >= WINDOW_H:   # never dead, or dead only after 7 days: alive at 7 days by the rule
        dead, alive = None, True
    else:
        return None
    return {"name": row["name"], "created_ts": row["created_ts"], "dead_after_h": dead, "alive_7d": alive,
            "peak_x": round(peak or 1.0, 2), "pool": row["pool"]}


def _outcome(con, row, prior=True):
    """{name, created_ts, dead_after_h, alive_7d, peak_x, pool} of one pool with the tracker's rule, or None
    (pool_fates would leave the pool out, or its outcome at 7 days is not known).

    LT2: with longtail.lt2.fate_one the row comes from it (one rule in one place: the same fate as the tracker's pages
    and the check's headline); without it, or when it raises, from one statement with today's rule."""
    from longtail import analyze as A
    from ui import longtailpub as LT
    pool = row["pool"]
    one = _fate_one()
    if one is not None:
        try:
            r = one(con, pool) if prior else one(con, pool, prior=False)
        except Exception:  # noqa: BLE001 - a failing lt2 read falls back to today's rule
            r = False
        if r is None:
            return None
        if isinstance(r, dict):
            return _at_7_days(row, r.get("event"), r.get("last"), r.get("peak_x"))
    rows = LT._q(con, _PATH, pool, pool, pool)
    c = [x for x in rows if x[0] == 0]
    if c:
        pts, win, s = [], [], 0.0
        for x in c:   # trailing 24 h volume as a running sum, exactly as ui.longtailpub.pool_fates
            win.append((x[1], x[4] or 0))
            s += x[4] or 0
            while win and win[0][0] <= x[1] - 86400:
                s -= win.pop(0)[1]
            pts.append(((x[1] + 3600 - row["created_ts"]) / 3600, x[3], s))
        p0 = row["price0"] or c[0][2]
    else:
        p0 = row["price0"]
        f0 = row["fdv0"] or (p0 or 0) * 1e9
        pts = [(x[2], A.obs_price(x[3], x[5], p0, f0), x[4]) for x in rows if x[2] is not None]
    fdv0 = row["fdv0"] or (p0 or 0) * 1e9
    if not (p0 and pts and A.is_grad(fdv0)):
        return None
    ev, last, peak = A.fate(p0, pts)
    return _at_7_days(row, ev, last, peak)


def similar_examples(con, launchpad, fdv0, exclude_token, now, k=K, prior=True):
    """[{name, created_ts, dead_after_h|None, alive_7d, peak_x, pool}]: at most k earlier graduations of `launchpad`
    with the closest starting value to `fdv0`, created more than 7 days before `now`, never of `exclude_token`, each
    with a known outcome, closest first. At most k + 3 SQL statements; [] without a database or on any error.
    prior=False: the same examples without counting their creators' other tokens (never printed)."""
    try:
        fdv0 = float(fdv0)
        k = int(k)
    except (TypeError, ValueError):
        return []
    if con is None or k <= 0 or not launchpad or not (fdv0 > 0) or math.isinf(fdv0) or now is None:
        return []
    try:
        cands = _candidates(con, launchpad, fdv0, exclude_token, float(now))
        out = []
        for r in cands[:k + SPARE_READS]:
            o = _outcome(con, r, prior)
            if o:
                out.append(o)
                if len(out) >= k:
                    break
        return out
    except Exception:  # noqa: BLE001 - examples are extra: the check result stands without them
        return []


# ---------- the block on the check page --------------------------------------------------------------------------------

T = {
    "en": {
        "h3": "Three earlier graduations like this one",
        "h4": "Four earlier graduations like this one",
        "h5": "Five earlier graduations like this one",
        "sub": "Same launchpad, closest starting value, outcome known (older than 7 days).",
        "grad": "graduated {d}",
        "dead": "dead after {h}",
        "alive": "alive at 7 days",
        "peak": "peak {x}x",
        "peak_odd": "unusually high peak",   # 9.12. (HK5): above longtail.check.PEAK_ODD_X, as on the headline
        "unnamed": "Unnamed token",
    },
    "hr": {
        "h3": "Tri ranija slična bondanja",
        "h4": "Četiri ranija slična bondanja",
        "h5": "Pet ranijih sličnih bondanja",
        "sub": "Isti launchpad, najbliža početna vrijednost, ishod poznat (starije od 7 dana).",
        "grad": "bondao {d}",
        "dead": "mrtav nakon {h}",
        "alive": "živ nakon 7 dana",
        "peak": "vrh {x}x",
        "peak_odd": "neobično visok vrh",
        "unnamed": "Token bez imena",
    },
}

CSS = ("<style>.ltc-sim{margin:12px 0 6px}.ltc-sim h2{font-size:16px;line-height:1.35;margin:0 0 2px}"
       ".ltc-sim ol{margin:6px 0 0 20px;padding:0}.ltc-sim li{margin:5px 0;line-height:1.45;overflow-wrap:anywhere}"
       ".ltc-sim li a{color:var(--acc);font-weight:600}.ltc-sim li span{color:var(--mut);font-size:14px}</style>")


def html(examples, lang="en"):
    """The block: a heading, one line and a numbered list (no table, fits a phone), or "" below MIN_SHOWN."""
    from ui import longtailpub as LT
    from ui.html import esc
    lang = "hr" if lang == "hr" else "en"
    t = T[lang]
    ex = [e for e in (examples or []) if isinstance(e, dict)][:K]
    if len(ex) < MIN_SHOWN:
        return ""
    from longtail.check import PEAK_ODD_X as odd   # the one plausibility bound of the check
    items = []
    for e in ex:
        name = esc((e.get("name") or t["unnamed"])[:NAME_MAX])
        pool = e.get("pool") if isinstance(e.get("pool"), str) and ADDR.fullmatch(e.get("pool")) else None
        cell = (f'<a href="https://www.geckoterminal.com/solana/pools/{pool}" rel="nofollow noopener" target=_blank>'
                f'{name}</a>' if pool else f"<b>{name}</b>")
        bits = []
        if e.get("created_ts"):
            bits.append(t["grad"].format(d=LT._date(e["created_ts"], lang)))
        if e.get("alive_7d"):
            bits.append(t["alive"])
        elif e.get("dead_after_h") is not None:
            bits.append(t["dead"].format(h=LT._hours(e["dead_after_h"], lang)))
        if e.get("peak_x") is not None:
            if float(e["peak_x"]) > odd:   # a bad candle, not a move: no number (the GeckoTerminal link shows it)
                bits.append(t["peak_odd"])
            else:
                x = f"{float(e['peak_x']):.1f}"
                bits.append(t["peak"].format(x=x if lang == "en" else x.replace(".", ",")))
        items.append(f"<li>{cell} <span>· {esc(' · '.join(bits))}</span></li>")
    head = t.get(f"h{len(ex)}") or t["h5"]
    return (f"{CSS}<div class=ltc-sim><h2>{esc(head)}</h2><p class=ltc-t>{esc(t['sub'])}</p>"
            f"<ol>{''.join(items)}</ol></div>")


def block(res, lang="en", con=None):
    """The block for one longtail/check result, or "": only for a graduation (never for on_curve, not_launchpad,
    invalid, not_token or any state without a starting value). Uses the result's own launchpad and FDV at graduation
    (from the database, or from the live check for a token outside it) and its check time, moved back to 7 days after
    the token's own graduation when that is earlier, so every example graduated before this token (the heading says
    "earlier"). Opens the tracker's database read only when `con` is None. Never raises."""
    try:
        if not isinstance(res, dict) or res.get("state") != "graduated":
            return ""
        lp, fdv0 = res.get("launchpad"), res.get("fdv0")
        if not lp or not fdv0:
            return ""
        now = res.get("checked_ts") or time.time()
        try:
            created = float(res.get("created_ts") or 0)
        except (TypeError, ValueError):
            created = 0.0
        if created > 0:   # "earlier": a token older than the window never gets graduations that came after its own
            now = min(float(now), created + WINDOW_H * 3600)
        own = con is None
        if own:
            from ui import longtailpub as LT
            con = LT._ro()
            if con is None:
                return ""
        try:
            ex = similar_examples(con, lp, fdv0, res.get("mint"), now)
        finally:
            if own:
                con.close()
        return html(ex, lang)
    except Exception:  # noqa: BLE001
        return ""
