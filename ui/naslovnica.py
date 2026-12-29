"""Public homepage of MemeSonar as a data product (28.11.2026, vlasnik: poslovni plan prihvaćen, "ne želimo tvrditi da
smo napravili profitabilan bot").

One promise: measured data about Solana memecoins, i.e. what influencer calls and wallets really returned after cost,
and next to every score its measured out-of-sample accuracy. The page:

  first screen     9.12. (POCETNA): the h1 and a search box (token or influencer), then three blocks, each with one
                   sentence and a link: in a range now, latest influencer calls, market today (prvi_ekran(), counted in
                   the background; a block without fresh data is left out)
  promise          the promise, two buttons (the free influencer check, the prices)
  proof strip      three measured numbers from our own data, each with its sample size and date (proof()); a number
                   without enough data says "still measuring" instead, never a made-up value
  products         the four data sets under the app's own four names (ui/html.CETIRI): Influenceri, Novčanici,
                   Provjera ruga, Launchpadi; a signed-in visitor gets a link to each one's app page (app_links)
  how we measure   four plain sentences and a link to the methodology page
  prices           the three packages in short, link to the prices page
  weekly report    e-mail + consent (ui/cijene.submit, plan "tjedni"); section id=pristup, every "#pristup" link of
                   the public site lands here
  site log, FAQ, footer with "Podaci, ne financijski savjet"
No Autopilot, no trading bot, no locked block that promises a feature a visitor cannot get. proof() runs in the
background count of ui/landing (compute), never on a page view.
"""
import os
import sqlite3
import time

from ui.html import esc, logo

COST = 0.03                 # the cost every public "after cost" number uses: never below 3 % a round trip (CLAUDE.md)
KOL_DAYS = 30               # the influencer number: clean calls of the last 30 days (older than the public 24 h)
KOL_MIN_N = 100             # fewer calls: "still measuring"
TOC_MIN_N = 30              # fewer checked scores: "still measuring"
KOP_MIN_SOURCES = 10        # fewer wallets with a verdict: "still measuring"
KOP_DELAY = 30
TOC_ORDER = ("rug", "topcheck", "kol", "dokazani", "pouzdanost")
TOC_NAME = {"rug": ("provjere ruga", "the rug check"), "topcheck": ("provjere ruga", "the rug check"),
            "kol": ("presude za influencera", "the influencer verdict"),
            "dokazani": ("ocjene novčanika", "the wallet verdict"),
            "pouzdanost": ("ocjene pouzdanosti", "the reliability score")}

# every path of the new public pages: (English, Croatian); the old addresses the owner named redirect here
PATHS = {"home": ("/", "/hr"), "pricing": ("/pricing", "/hr/cijene"), "check": ("/check-influencer", "/hr/provjeri-influencera"),
         "method": ("/methodology", "/hr/metodologija")}
ALIASES = {"/cijene": "/hr/cijene", "/en/pricing": "/pricing", "/en/cijene": "/pricing",
           "/provjeri-influencera": "/hr/provjeri-influencera", "/en/check-influencer": "/check-influencer",
           "/metodologija": "/hr/metodologija", "/en/methodology": "/methodology"}


def href(key, lang):
    return PATHS[key][0 if lang == "en" else 1]


# ---------- the proof strip ---------------------------------------------------------------------------------------

def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def kol_number(now=None, path=None):
    """{"share", "n", "day"}: of the clean measured influencer calls of the last KOL_DAYS days (older than 24 h, the
    public delay), the share whose token was higher a day later after a COST round trip; None below KOL_MIN_N.
    8.12. (audit presjek-2): built on _clean, the same row set as every other 30-day number on the site (it had its
    own WHERE with max24 IS NOT NULL, so the home page showed n = 6,211 next to n = 6,265 for the same 30 days)."""
    from ui import kolstats as KS
    from ui import public
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    cols = "COUNT(*), SUM(CASE WHEN (1.0 + r24h) * %r > 1.0 THEN 1 ELSE 0 END), MAX(ts)" % (1.0 - COST)
    try:
        r = _clean(con, now, end - KOL_DAYS * 86400, end, "", cols)[0]
    except (sqlite3.Error, IndexError):
        return None
    finally:
        con.close()
    n = int(r[0] or 0) if r else 0
    if n < KOL_MIN_N:
        return None
    return {"share": (r[1] or 0) / n, "n": n, "day": time.strftime("%Y-%m-%d", time.gmtime(r[2]))}


def _clean(con, now, start, end, extra="", cols="COUNT(*)"):
    """One row (or rows with GROUP BY in extra) over the clean measured influencer calls with ts in [start, end): the
    clean calls of ui/kolstats.CLEAN (first call of an account per token, outcome measured, 30k $ floor, no late call,
    no winner search) with a known 24 h result, no wallet/Telegram source, no bot. Every 'last N days' number of the
    home page, pricing and check-influencer comes from here (8.12., audit presjek-2 and influenceri-1)."""
    from ui import kolstats as KS
    src = KS.source(("c.symbol", "c.r1h", "c.r24h"))
    base = (f"FROM {src} WHERE {KS.CLEAN} AND r24h IS NOT NULL AND ts >= ? "
            f"AND handle NOT LIKE 'w:%' AND handle NOT LIKE 'tg:%'")
    args = (int(end), int(start))
    nobot = " AND handle NOT IN (SELECT handle FROM kols WHERE COALESCE(bot, 0) = 1)"
    try:
        return con.execute(f"SELECT {cols} {base}{nobot} {extra}", args).fetchall()
    except sqlite3.OperationalError:
        return con.execute(f"SELECT {cols} {base} {extra}", args).fetchall()


SPREAD_DAYS = 30            # pick the best influencers on 30 days, measure them on the next 30 (never the same days)
SPREAD_MIN_CALLS = 5        # an influencer needs this many calls in the picking window to be ranked
SPREAD_MIN_N = 50           # fewer calls of the picked ones in the measuring window: no card
SPREAD_MIN_GAP = 0.05       # the picked ones must beat everyone by 5 points, otherwise the card says nothing useful
LOSS_X = -0.9               # "fell 90 % or more a day after the call"


def spread_number(now=None, path=None):
    """{"top", "all", "n_top", "n", "k", "day"}: the best 10 % of influencers chosen ONLY on the SPREAD_DAYS before the
    measuring window (share of calls up a day later after COST), then measured on the last SPREAD_DAYS (older than
    the public delay): their share vs everyone's. None when the sample is small or the picked ones are not clearly
    better (out of sample, so the number can honestly be shown next to "this is what the ranking is for")."""
    from ui import kolstats as KS
    from ui import public
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    mid, start = end - SPREAD_DAYS * 86400, end - 2 * SPREAD_DAYS * 86400
    win = "SUM(CASE WHEN (1.0 + r24h) * %r > 1.0 THEN 1 ELSE 0 END)" % (1.0 - COST)
    try:
        past = _clean(con, now, start, mid, "GROUP BY handle", f"handle, COUNT(*), {win}")
        ranked = sorted(((w or 0) / n, h) for h, n, w in past if n >= SPREAD_MIN_CALLS)
        k = max(3, len(ranked) // 10)
        if len(ranked) < 3 * k:
            return None
        top = {h for _r, h in ranked[-k:]}
        rows = _clean(con, now, mid, end, "GROUP BY handle", f"handle, COUNT(*), {win}, MAX(ts)")
    except sqlite3.Error:
        return None
    finally:
        con.close()
    n = sum(r[1] for r in rows)
    n_top = sum(r[1] for r in rows if r[0] in top)
    if n_top < SPREAD_MIN_N or n < KOL_MIN_N:
        return None
    s_all = sum(r[2] or 0 for r in rows) / n
    s_top = sum(r[2] or 0 for r in rows if r[0] in top) / n_top
    if s_top < s_all + SPREAD_MIN_GAP:
        return None
    return {"top": s_top, "all": s_all, "n_top": n_top, "n": n, "k": len(top),
            "day": time.strftime("%Y-%m-%d", time.gmtime(max(r[3] for r in rows)))}


def loss_number(now=None, path=None):
    """{"share", "n", "day"}: of the clean calls of the last KOL_DAYS days (older than the public delay), the share
    whose token was 90 % or more down a day after the call. None below KOL_MIN_N."""
    from ui import kolstats as KS
    from ui import public
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    try:
        r = _clean(con, now, end - KOL_DAYS * 86400, end, "",
                   f"COUNT(*), SUM(CASE WHEN r24h <= {LOSS_X!r} THEN 1 ELSE 0 END), MAX(ts)")[0]
    except (sqlite3.Error, IndexError):
        return None
    finally:
        con.close()
    n = int(r[0] or 0)
    if n < KOL_MIN_N:
        return None
    return {"share": (r[1] or 0) / n, "n": n, "day": time.strftime("%Y-%m-%d", time.gmtime(r[2]))}


def best_call(now=None, path=None):
    """{"handle", "symbol", "r", "day"}: yesterday's best clean call (posted 24-48 h ago, so already public), by the
    result a day later after COST. None when no call ended up."""
    from ui import kolstats as KS
    from ui import public
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    try:
        try:   # 3.12.: a call without its own symbol takes the token's (the first live card said "$?")
            rows = _clean(con, now, end - 86400, end, "ORDER BY r24h DESC LIMIT 1",
                          "handle, COALESCE(NULLIF(symbol, ''), (SELECT t.symbol FROM tokens t WHERE t.token = calls.token)),"
                          " r24h, ts")
        except sqlite3.OperationalError:
            rows = _clean(con, now, end - 86400, end, "ORDER BY r24h DESC LIMIT 1", "handle, symbol, r24h, ts")
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not rows:
        return None
    h, sym, r24, ts = rows[0]
    r = (1.0 + r24) * (1.0 - COST) - 1.0
    if r <= 0 or not h:
        return None
    return {"handle": h, "symbol": (sym or "").lstrip("$")[:16], "r": r, "day": time.strftime("%Y-%m-%d", time.gmtime(ts))}


# 3.12. (SEO, /pricing and /check-influencer): the measured numbers behind their charts, calculator, slider and quiz.
# Same clean-call filter and the same COST as the proof strip; each returns None when the sample is too small, and the
# page then simply leaves that block out.
DIST_EDGES = (-0.9, -0.5, 0.0, 0.5, 1.0)    # after-cost 24 h result: <=-90 %, -90..-50, -50..0, 0..+50, +50..+100, >=+100
ACC_DAYS = 90                # the influencer histogram: clean calls of the last 90 days
ACC_MIN_ACCOUNTS = 20        # fewer ranked influencers: no histogram
WINDOWS = (7, 30, 90, 180)   # the slider of /check-influencer: the last N days of clean calls


def _net(r24):
    return (1.0 + r24) * (1.0 - COST) - 1.0


def outcome_dist(now=None, path=None):
    """{"buckets": [count per DIST_EDGES bucket], "n", "median", "up", "loss", "loss_mean", "day"}: the after-COST
    24 h result of every clean call of the last KOL_DAYS days. None below KOL_MIN_N."""
    from ui import kolstats as KS
    from ui import public
    import statistics
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    try:
        rows = _clean(con, now, end - KOL_DAYS * 86400, end, "", "r24h, ts")
    except sqlite3.Error:
        return None
    finally:
        con.close()
    nets = [_net(r) for r, _ts in rows if r is not None]
    if len(nets) < KOL_MIN_N:
        return None
    buckets = [0] * (len(DIST_EDGES) + 1)
    for x in nets:
        buckets[sum(1 for e in DIST_EDGES if (x > e if e == DIST_EDGES[0] else x >= e))] += 1
    lost = [x for x in nets if x <= DIST_EDGES[0]]
    return {"buckets": buckets, "n": len(nets), "median": statistics.median(nets),
            "up": sum(1 for x in nets if x > 0) / len(nets), "loss": len(lost) / len(nets),
            "loss_mean": (sum(lost) / len(lost)) if lost else None,
            "day": time.strftime("%Y-%m-%d", time.gmtime(max(ts for _r, ts in rows)))}


def account_spread(now=None, path=None):
    """{"bins": [accounts per 10-point bin of their share of calls up a day later after COST], "accounts", "beat",
    "avg", "median", "n", "day"}: influencers with at least kolstats.MIN_CLEAN clean calls in the last ACC_DAYS days,
    compared with the share of all their calls together (avg). None below ACC_MIN_ACCOUNTS."""
    from ui import kolstats as KS
    from ui import public
    import statistics
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    win = "SUM(CASE WHEN (1.0 + r24h) * %r > 1.0 THEN 1 ELSE 0 END)" % (1.0 - COST)
    try:
        rows = _clean(con, now, end - ACC_DAYS * 86400, end, "GROUP BY handle", f"handle, COUNT(*), {win}, MAX(ts)")
    except sqlite3.Error:
        return None
    finally:
        con.close()
    ranked = [(h, n, w or 0, ts) for h, n, w, ts in rows if h and n >= KS.MIN_CLEAN]
    if len(ranked) < ACC_MIN_ACCOUNTS:
        return None
    n = sum(r[1] for r in ranked)
    avg = sum(r[2] for r in ranked) / n
    shares = [r[2] / r[1] for r in ranked]
    bins = [0] * 10
    for s in shares:
        bins[min(9, int(s * 10))] += 1
    return {"bins": bins, "accounts": len(ranked), "beat": sum(1 for s in shares if s > avg), "avg": avg,
            "median": statistics.median(shares), "n": n,
            "day": time.strftime("%Y-%m-%d", time.gmtime(max(r[3] for r in ranked)))}


def window_numbers(now=None, path=None):
    """[{"days", "n", "up", "loss", "up1h"}] for each of WINDOWS with at least KOL_MIN_N clean calls (share up a day
    later after COST, share down 90 %+, share with the price higher an hour after the post). None below two windows."""
    from ui import kolstats as KS
    from ui import public
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    cols = ("COUNT(*), SUM(CASE WHEN (1.0 + r24h) * %r > 1.0 THEN 1 ELSE 0 END), "
            "SUM(CASE WHEN r24h <= %r THEN 1 ELSE 0 END), SUM(CASE WHEN r1h > 0 THEN 1 ELSE 0 END), COUNT(r1h)"
            % (1.0 - COST, LOSS_X))
    out = []
    try:
        for days in WINDOWS:
            r = _clean(con, now, end - days * 86400, end, "", cols)[0]
            n = int(r[0] or 0)
            if n >= KOL_MIN_N:
                out.append({"days": days, "n": n, "up": (r[1] or 0) / n, "loss": (r[2] or 0) / n,
                            "up1h": ((r[3] or 0) / r[4]) if r[4] else None})
    except (sqlite3.Error, IndexError):
        return None
    finally:
        con.close()
    return out if len(out) >= 2 else None


def toc_number(path=None):
    """{"score", "acc", "n", "day"}: the measured out-of-sample accuracy of the first score in TOC_ORDER that has
    enough checked cases in the newest night (tocnost/), None when none has."""
    try:
        from tocnost import store
        from ui import tocnost as UT
        rows = store.latest(path or UT.db_path())
    except Exception:  # noqa: BLE001
        return None
    for score in TOC_ORDER:
        got = [r for (s, _b), r in rows.items() if s == score and r.get("enough") and r.get("correct") is not None]
        n = sum(int(r.get("n") or 0) for r in got)
        if n >= TOC_MIN_N:
            k = sum(int(r.get("correct") or 0) for r in got)
            as_of = max(int(r.get("as_of") or 0) for r in got)
            return {"score": score, "acc": k / n, "n": n, "day": time.strftime("%Y-%m-%d", time.gmtime(as_of))}
    return None


def kop_number(path=None):
    """{"good", "rated", "n", "day"}: of the wallets with a copyability verdict at a KOP_DELAY s delay (wallets/
    kopirljivost), how many are copyable after the real cost; n = their priced copies. None below KOP_MIN_SOURCES."""
    try:
        from wallets import kopirljivost as K
        p = path or K.db_path()
    except Exception:  # noqa: BLE001
        return None
    con = _ro(p)
    if con is None:
        return None
    try:
        rows = con.execute("SELECT verdict, COUNT(*), SUM(n), MAX(updated) FROM kopirljivost WHERE kind='novcanik' "
                           "AND delay=? AND verdict IN ('kopirljivo', 'nije') GROUP BY verdict", (KOP_DELAY,)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    by = {v: (c or 0, s or 0, u or 0) for v, c, s, u in rows}
    rated = sum(x[0] for x in by.values())
    if rated < KOP_MIN_SOURCES:
        return None
    return {"good": by.get("kopirljivo", (0, 0, 0))[0], "rated": rated, "n": sum(x[1] for x in by.values()),
            "day": time.strftime("%Y-%m-%d", time.gmtime(max(x[2] for x in by.values())))}


def rug_summary():
    """ui/rugtocnost.sazetak() (None without data): the rug check's verdicts against all checked tokens, the one source
    of every rug-accuracy sentence on the home page (8.12., USKLADI-NASLOVNICA)."""
    from ui import rugtocnost
    return rugtocnost.sazetak()


def proof(now=None):
    """The numbers of the proof strip (each may be None); for ui/landing.compute, never on a page view."""
    out = {}
    for key, fn in (("kol", lambda: kol_number(now)), ("toc", toc_number), ("spread", lambda: spread_number(now)),
                    ("loss", lambda: loss_number(now)), ("best", lambda: best_call(now)),
                    ("dist", lambda: outcome_dist(now)), ("accounts", lambda: account_spread(now)),
                    ("windows", lambda: window_numbers(now)), ("rug", rug_summary)):
        try:
            out[key] = fn()
        except Exception as e:  # noqa: BLE001 - one source never costs the others
            print(f"naslovnica: dokaz {key}: {type(e).__name__}: {e}"[:200], flush=True)
            out[key] = None
    return out


# ---------- the first screen (9.12., POCETNA): search, then three blocks, each with one sentence and a link ----------
# Counted in the background with the proof strip (ui/landing.compute), never on a page view. Every block shows only
# what the base already shows publicly: a token's symbol and where its price sits in its range (the coin page shows the
# same range block), a public influencer's handle and a call as the profile shows it (24 h late, a day later, after
# COST), and the market state of the macro page. A block without fresh data is None and the page leaves it out; the
# whole first screen goes when its count is older than PRVI_MAX_S (the background count stopped).

PRVI_MAX_S = 3 * 3600        # a first screen counted longer ago than this is not shown (the count runs every 30 min)
PRVI_RASPON_N = 5            # rows of "In a range now"
PRVI_POZIVI_N = 3            # rows of "Latest influencer calls"
PRVI_POZIVI_DAYS = 2         # those calls: posted in the 2 days before the public 24 h delay; none in them = no block
PRVI_TRAZI_COINS = 100       # the search box knows the top coins and the public influencer profiles
PRVI_TRAZI_HANDLES = 300


def prvi_raspon(now=None):
    """{"n", "rows": [{"sym", "slug", "pol"}]}: how many tracked tokens are in a declared range now (the ONE count of
    the site, tokenstranice/podaci.u_rasponu), and up to PRVI_RASPON_N of them, closest to the low first, that have a
    public coin page (the page shows the same range). None when the range data are not fresh (a job that did not run
    never says "0 tokens")."""
    from tokenstranice import podaci
    from ui import public
    if not podaci.raspon_svjez(now):
        return None
    rows = podaci.u_rasponu(now)
    slugs = public.coin_slugs([r.get("mint") for r in rows]) if rows else {}
    shown = []
    for r in rows:
        m, sym = r.get("mint"), (r.get("simbol") or "").strip().lstrip("$")
        if m in slugs and sym and r.get("polozaj") is not None:
            shown.append({"sym": public._sym(sym, m), "slug": slugs[m], "pol": float(r["polozaj"])})
        if len(shown) >= PRVI_RASPON_N:
            break
    return {"n": len(rows), "rows": shown}


def prvi_pozivi(now=None, path=None):
    """[{"handle", "sym", "r", "ts"}]: the newest clean calls (_clean: the rows of every public influencer number) of
    PRVI_POZIVI_N different accounts with a public profile, posted in the PRVI_POZIVI_DAYS before the public delay,
    with r = the result a day after the call, after COST (as best_call and the profiles show it). None when there are
    none (the calls stopped coming in)."""
    from ui import kolstats as KS
    from ui import public
    now = now or time.time()
    con = _ro(path or public._kol_db())
    if con is None:
        return None
    end = now - KS.PUBLIC_DELAY_S
    try:
        try:
            rows = _clean(con, now, end - PRVI_POZIVI_DAYS * 86400, end, "ORDER BY ts DESC LIMIT 60",
                          "handle, token, COALESCE(NULLIF(symbol, ''), (SELECT t.symbol FROM tokens t "
                          "WHERE t.token = calls.token)), r24h, ts")
        except sqlite3.OperationalError:
            rows = _clean(con, now, end - PRVI_POZIVI_DAYS * 86400, end, "ORDER BY ts DESC LIMIT 60",
                          "handle, token, symbol, r24h, ts")
    except sqlite3.Error:
        return None
    finally:
        con.close()
    known = public.known_handles()
    from kvaliteta import zdravlje
    out, seen = [], set()
    for h, tok, sym, r24, ts in zdravlje.bez(rows, lambda r: r[1]):   # 25.12.: no token that looks staged
        key = (h or "").lower()
        sym = (sym or "").strip().lstrip("$")
        if not key or key in seen or key not in known or not sym or r24 is None:
            continue
        seen.add(key)
        out.append({"handle": known[key], "sym": public._sym(sym, tok), "r": _net(r24), "ts": int(ts)})
        if len(out) >= PRVI_POZIVI_N:
            break
    return out or None


def prvi_trziste(now=None, mjesto="javno"):
    """{lang: {"state", "label", "text", "reasons", "color"}}: the market state of the macro page (makrosit/tumac.load,
    the same summary its first card shows) with the first sentence of its text and up to two of its reasons. None with
    fewer than 3 fresh cards (tumac leaves stale sources out)."""
    from makrosit import tumac
    d = tumac.load(now, mjesto)
    out = {}
    for lang in ("en", "hr"):
        sm = (d.get(lang) or ({}, None))[1]
        if not sm or not sm.get("label") or not sm.get("text"):
            return None
        text = sm["text"]
        cut = text.find(". ")
        out[lang] = {"state": sm.get("state") or "", "label": sm["label"], "text": text[:cut + 1] if cut > 0 else text,
                     # the reasons the macro page lists under its state (plain phrases); the calm state's are card
                     # readings with numbers, the home page leaves them to the macro page
                     "reasons": [] if sm.get("state") == "calm" else [str(x) for x in (sm.get("reasons") or [])][:2]}
    try:
        from ui import makrosit
        color = makrosit.STATE_COLOR.get(out["en"]["state"])
    except Exception:  # noqa: BLE001 - the colour is an extra
        color = None
    for x in out.values():
        x["color"] = color
    return out


def prvi_trazi():
    """{"c": [[symbol, name, slug, mint]], "k": [handle]}: what the search box resolves in the browser, the coins of
    the public top list (ui/coins.shown) and the ranked public influencer profiles. None when both are empty."""
    from ui import coins
    from ui import public
    c = []
    for r in coins.shown()[:PRVI_TRAZI_COINS]:
        if r.get("slug") and r.get("symbol") and not public.BAD.search(f"{r.get('symbol')} {r.get('name') or ''}"):
            c.append([str(r["symbol"])[:18], str(r.get("name") or "")[:40], r["slug"], r.get("mint") or ""])
    k = []
    for x in public.influencers():
        if not x.get("bot") and public.HANDLE.fullmatch(x.get("handle") or "") and not public.BAD.search(x["handle"]):
            k.append(x["handle"])
        if len(k) >= PRVI_TRAZI_HANDLES:
            break
    return {"c": c, "k": k} if (c or k) else None


def prvi_ekran(now=None):
    """The data of the first screen, for ui/landing.compute (never on a page view): each part may be None."""
    now = now or time.time()
    out = {"ts": int(now)}
    for key, fn in (("raspon", lambda: prvi_raspon(now)), ("pozivi", lambda: prvi_pozivi(now)),
                    ("trziste", lambda: prvi_trziste(now)), ("trazi", prvi_trazi)):
        try:
            out[key] = fn()
        except Exception as e:  # noqa: BLE001 - one block never costs the others
            print(f"naslovnica: prvi ekran {key}: {type(e).__name__}: {e}"[:200], flush=True)
            out[key] = None
    return out


# ---------- formatting -------------------------------------------------------------------------------------------

_MON_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def day_text(day, lang):
    try:
        y, m, d = (int(x) for x in day.split("-"))
    except (AttributeError, ValueError):
        return ""
    return f"{d} {_MON_EN[m - 1]} {y}" if lang == "en" else f"{d}. {m}. {y}."


def num(x, lang):
    s = f"{int(x):,}"
    return s if lang == "en" else s.replace(",", ".")


def pct(x, lang):
    return f"{x * 100:.0f}%" if lang == "en" else f"{x * 100:.0f} %"


# ---------- texts ----------------------------------------------------------------------------------------------

T = {
    "hr": dict(
        title="MemeSonar · izmjereni podaci o Solana memecoinima",
        desc="Što su pozivi influencera i novčanici stvarno donijeli nakon troška. Uz svaku ocjenu i njezina izmjerena "
             "točnost. Podaci, ne financijski savjet.",
        pill="Podaci, ne financijski savjet",
        h1="Izmjereni podaci o Solana memecoinima",
        # 8.12. (USKLADI-NASLOVNICA, owner decision 4): not "on days it had not seen" (the rug check is a rule counted
        # from its last change) and not "every score" (Free has no accuracy); desc keeps its text until POCETNA
        sub="Što su pozivi influencera i novčanici stvarno donijeli, nakon troška. Uz ocjene koje mjerimo piše i "
            "koliko su često bile točne, i od kada se broji.",
        cta1="Provjeri influencera besplatno", cta2="Pogledaj cijene", login="Prijava", app="Otvori aplikaciju",
        prices="Cijene",
        proof_eye="Izmjereno", proof_h="Što pokazuju naši podaci.",
        proof_p="Brojevi iz naših mjerenja, svaki s veličinom uzorka i datumom. Osvježavaju se svaki dan.",
        proof_x="Brojevi iz naših mjerenja, svaki s veličinom uzorka i datumom. Osvježavaju se svaki dan, osim dijela o "
                "influencerima: nove objave trenutačno ne stižu, zadnje su od {d}",
        p_sp="poziva najboljih 10 % influencera bilo je u plusu dan kasnije, nakon troška. Prosjek svih: {all}.",
        p_sp_m="najbolji izabrani samo na prethodnih 30 dana, zatim izmjereni na sljedećih 30 · n = {n} poziva · do {d}",
        p_kol2="poziva influencera bilo je u plusu dan nakon objave, nakon troška od 3 %. Ljestvica pokazuje tko je u toj manjini.",
        p_loss="poziva influencera bilo je na tokenu koji je dan kasnije pao 90 % ili više",
        p_loss_m="n = {n} poziva · zadnjih 30 dana, do {d}",
        p_rug_r="tokena koje {name} označi rizičnima bilo je idući dan rugano ili srušeno. Od svih provjerenih: {all}.",
        p_rug_p="tokena koje {name} propusti bilo je idući dan rugano ili srušeno. Od svih provjerenih: {all}.",
        p_rug_mr="n = {pn} označenih rizičnima od ukupno {n} provjera · od {od} do {do}",
        p_rug_mp="n = {pn} propuštenih od ukupno {n} provjera · od {od} do {do}",
        p_best="najbolji poziv jučer: ${sym} od @{h}, dan nakon poziva, nakon troška",
        p_best0="najbolji poziv jučer: @{h}, dan nakon poziva, nakon troška",
        p_best_m="{d} · pozive objavljujemo s odmakom od 24 h",
        l_rank="Ljestvica influencera →", l_rug="Provjere ruga →", l_prof="Profil influencera →",
        p_kol="poziva influencera bilo je u plusu dan nakon objave, nakon troška od 3 %",
        p_kol_m="n = {n} poziva · zadnjih 30 dana, do {d}",
        p_toc="točnost {name} na danima koje ocjena nije vidjela",
        p_toc_m="n = {n} provjerenih slučajeva · noćna provjera {d}",
        p_kop="izmjerenih novčanika kopirljivo je uz kašnjenje od 30 s, nakon troška",
        p_kop_v="{k} od {m}", p_kop_m="n = {n} kopiranja s cijenom · {d}",
        p_wait="Mjerenje je u tijeku: broj objavljujemo kad uzorak bude dovoljno velik.",
        p_kol_w="poziva influencera u plusu dan kasnije, nakon troška",
        p_toc_w="točnost ocjene na danima koje nije vidjela",
        p_kop_w="novčanika kopirljivo uz kašnjenje, nakon troška",
        prod_eye="Što dobivaš", prod_h="Četiri skupa podataka.", in_app="U aplikaciji",
        prods=[
            ("Influenceri", "Ishod svakog poziva, nakon troška",
             "Za svaki poziv Solana tokena na X-u mjerimo što je cijena stvarno napravila: sat kasnije, dan kasnije i "
             "koliko je tokena završilo kao rug. Kasni pozivi i pozivi nađeni tek nakon rasta se ne broje.",
             [("/hr/influenceri", "Ljestvica influencera"), ("/hr/provjeri-influencera", "Provjeri influencera")]),
            ("Novčanici", "Tko kupuje prije pumpe",
             "Novčanici i skupine povezanih novčanika koji opetovano kupe prije naglog rasta i prodaju u rast, bundle "
             "novčanici koji pomiču cijenu, i kopirljivost: bi li kopiranje s kašnjenjem od 5 s, 30 s ili 2 min "
             "nakon stvarnog troška bilo u plusu.",
             [("/hr/cijene", "U paketu Pro"), ("/hr/metodologija#novcanici", "Kako mjerimo")]),
            ("Provjera ruga", "Provjera ruga s izmjerenom točnošću",
             "Provjera ruga za svaki praćeni token. Uz presudu piše koliko je takva presuda bila točna u zadnjih 30 "
             "dana, provjereno na kasnijim danima.",
             [("/hr/provjera", "Provjere ruga"), ("/hr/solana-meme-coini", "Top 100 meme coina")]),
            ("Launchpadi", "Launchpadi u brojkama",
             "Dnevni volumen pump.funa i drugih Solana launchpada, njihova usporedba i stanje tržišta, osvježeno "
             "svaki dan.",
             [("/hr/solana-launchpadi", "Solana launchpadi"), ("/hr/solana-trziste", "Solana tržište")]),
        ],
        how_eye="Kako mjerimo", how_h="Pošteno, i kad je rezultat loš.",
        how=[("Izvan uzorka", "Točnost ocjene brojimo samo na danima koje ocjena nije vidjela."),
             ("Stvarni trošak", "Kupnja i prodaja s naknadama i utjecajem na cijenu, nikad manje od 3 %."),
             ("Kašnjenje", "Kopiranje mjerimo kao da kasnimo 5 s, 30 s i 2 minute."),
             ("Promašeni ulazi", "Ulaz bez cijene ostaje u statistici kao promašen, ne nestaje.")],
        how_more="Cijela metodologija",
        pr_eye="Cijene", pr_h="Počni besplatno.",
        pr_p="Naplata se uskoro otvara. Prvih 50 pretplatnika dobiva −40 % zauvijek.",
        plans=[("Besplatno", "0 €", "podaci s 24 h zakašnjenja, 3 provjere influencera dnevno, osnovni rizik tokena"),
               ("Pro", "29 €/mj", "svježi podaci, profili osoba, kopirljivost, točnost uz svaku ocjenu, alarmi"),
               ("Pro+", "79 €/mj", "sve iz Pro, API, izvoz CSV, moć poziva skupina influencera")],
        pr_more="Sve cijene i usporedba",
        rq_eye="Tjedni izvještaj", rq_h="Jednom tjedno, samo brojke.",
        rq_p="Što su izmjerili pozivi influencera, novčanici i provjere ruga taj tjedan, s veličinom uzorka. "
             "Izvještaj šaljemo ručno, a e-mail ne dijelimo ni s kim.",
        f_email="E-mail", f_ph="ime@mail.com",
        f_consent="Pristajem da MemeSonar čuva moj e-mail i šalje mi tjedni izvještaj. Odjava jednim odgovorom.",
        f_btn="Prijavi me", f_ok="<b>Prijava je spremljena.</b> Javit ćemo ti se kad pošaljemo prvi izvještaj.",
        f_priv="Bez kartice. Nikad ne tražimo seed frazu ni privatni ključ.",
        faq_h="Pitanja", faq=[
            ("Je li MemeSonar trading bot?", "Nije. MemeSonar ne trguje umjesto tebe i ne obećava zaradu. Nudimo "
             "izmjerene podatke: što su pozivi i novčanici stvarno donijeli u prošlosti, nakon troška."),
            ("Je li ovo financijski savjet?", "Nije. Prikazujemo mjerenja prošlih događaja. Memecoini su vrlo rizični "
             "i odluka je uvijek tvoja."),
            ("Odakle su podaci?", "Iz javnog lanca i licenciranih tržišnih podataka. Sve brojke računamo sami i uz "
             "svaku pišemo veličinu uzorka."),
            ("Koliko košta?", "Osnovno je besplatno. Pro stoji 29 € mjesečno ili 290 € godišnje, Pro+ 79 € mjesečno. "
             "Naplata se uskoro otvara, a do tada se možeš upisati za rani pristup.")],
        foot="Podaci, ne financijski savjet. Kripto nosi visok rizik.",
        flinks=(("Cijene", "/hr/cijene"), ("Metodologija", "/hr/metodologija"),
                ("Provjeri influencera", "/hr/provjeri-influencera")),
        mcta="Provjeri influencera",
        # 9.12. (POCETNA): the first screen
        q_lab="Traži token ili influencera", q_ph="Token ili @influencer", q_btn="Traži",
        now_lab="Sada",
        r_h="U rasponu sada", r_hn="U rasponu sada · {n}", r_one="token", r_few="tokena", r_many="tokena",
        r_p="Tokeni čija se cijena kreće između dna i vrha raspona. Prvi su oni najbliže dnu.",
        r_p1="Tokeni čija se cijena kreće između dna i vrha raspona.",
        r_0="Trenutno nijedan praćeni token nije u rasponu.",
        r_at="na {p} raspona", r_lo="ispod dna", r_hi="iznad vrha", r_l="Top 100 meme coina",
        c_h="Zadnji pozivi influencera",
        c_p="Pozive objavljujemo s odmakom od 24 h; postotak je rezultat dan nakon poziva, nakon troška.",
        c_l="Ljestvica influencera",
        m_h="Tržište danas", m_l="Makro situacija",
    ),
    "en": dict(
        title="MemeSonar · measured data on Solana memecoins",
        desc="What influencer calls and wallets really returned after cost, with the measured accuracy next to every "
             "score. Data, not financial advice.",
        pill="Data, not financial advice",
        h1="Measured data on Solana memecoins",
        sub="What influencer calls and wallets really returned, after cost. The scores we measure also show how often "
            "they were right, and since when.",
        cta1="Check an influencer for free", cta2="See pricing", login="Log in", app="Open the app", prices="Pricing",
        proof_eye="Measured", proof_h="What our data shows.",
        proof_p="Numbers from our measurements, each with its sample size and date. Refreshed every day.",
        proof_x="Numbers from our measurements, each with its sample size and date. Refreshed every day, except the "
                "influencer part: new posts are not arriving right now, the latest are from {d}.",
        p_sp="of calls by the best 10% of influencers were up a day later, after cost. Everyone's average: {all}.",
        p_sp_m="the best picked only on the previous 30 days, then measured on the next 30 · n = {n} calls · up to {d}",
        p_kol2="of influencer calls were up a day after the post, after a 3% cost. The ranking shows who is in that minority.",
        p_loss="of influencer calls were on a token that was down 90% or more a day later",
        p_loss_m="n = {n} calls · last 30 days, up to {d}",
        p_rug_r="of the tokens {name} flags as risky were rugged or collapsed the next day. Of all checked tokens: {all}.",
        p_rug_p="of the tokens {name} lets through were rugged or collapsed the next day. Of all checked tokens: {all}.",
        p_rug_mr="n = {pn} flagged as risky out of {n} checks · from {od} to {do}",
        p_rug_mp="n = {pn} let through out of {n} checks · from {od} to {do}",
        p_best="yesterday's best call: ${sym} by @{h}, a day after the call, after cost",
        p_best0="yesterday's best call came from @{h}, a day after the call, after cost",
        p_best_m="{d} · calls are published with a 24 h delay",
        l_rank="Influencer ranking →", l_rug="Rug checks →", l_prof="Influencer profile →",
        p_kol="of influencer calls were up a day after the post, after a 3% cost",
        p_kol_m="n = {n} calls · last 30 days, up to {d}",
        p_toc="accuracy of {name} on days the score had not seen",
        p_toc_m="n = {n} checked cases · nightly check {d}",
        p_kop="of measured wallets are copyable with a 30 s delay, after cost",
        p_kop_v="{k} of {m}", p_kop_m="n = {n} priced copies · {d}",
        p_wait="Still measuring: we publish the number once the sample is large enough.",
        p_kol_w="of influencer calls up a day later, after cost",
        p_toc_w="accuracy of a score on days it had not seen",
        p_kop_w="of wallets copyable with a delay, after cost",
        prod_eye="What you get", prod_h="Four data sets.", in_app="In the app",
        prods=[
            ("Influencers", "The outcome of every call, after cost",
             "For every Solana token call on X we measure what the price really did: an hour later, a day later and "
             "how many tokens ended as a rug. Late calls and calls found only after a rise are not counted.",
             [("/influencers", "Influencer ranking"), ("/check-influencer", "Check an influencer")]),
            ("Wallets", "Who buys before the pump",
             "Wallets and groups of linked wallets that buy before a sharp rise and sell into it again and again, "
             "bundle wallets that move the price, and copyability: would copying them 5 s, 30 s or 2 min late have "
             "been in profit after the real cost.",
             [("/pricing", "In the Pro plan"), ("/methodology#wallets", "How we measure")]),
            ("Rug check", "A rug check with measured accuracy",
             "A rug check for every tracked token. Next to the verdict it says how often such a verdict was right in "
             "the last 30 days, checked on later days.",
             [("/rug-check", "Rug checks"), ("/solana-meme-coins", "Top 100 meme coins")]),
            ("Launchpads", "Launchpads in numbers",
             "Daily volume of pump.fun and the other Solana launchpads, how they compare and the state of the market, "
             "refreshed every day.",
             [("/solana-launchpads", "Solana launchpads"), ("/solana-market", "Solana market")]),
        ],
        how_eye="How we measure", how_h="Honest, also when the result is bad.",
        how=[("Out of sample", "A score's accuracy is counted only on days the score had not seen."),
             ("Real cost", "Buy and sell with fees and price impact, never less than 3%."),
             ("Delay", "Copying is measured as if we were 5 s, 30 s and 2 minutes late."),
             ("Missed entries", "An entry without a price stays in the numbers as missed; it does not disappear.")],
        how_more="The full methodology",
        pr_eye="Pricing", pr_h="Start for free.",
        pr_p="Billing opens soon. The first 50 subscribers get 40% off for life.",
        plans=[("Free", "€0", "data with a 24 h delay, 3 influencer checks a day, basic token risk"),
               ("Pro", "€29/mo", "fresh data, people profiles, copyability, accuracy next to every score, alerts"),
               ("Pro+", "€79/mo", "everything in Pro, API, CSV export, call power of influencer groups")],
        pr_more="All plans compared",
        rq_eye="Weekly report", rq_h="Once a week, numbers only.",
        rq_p="What influencer calls, wallets and rug checks measured that week, with the sample size. We send the "
             "report by hand and never share your e-mail.",
        f_email="E-mail", f_ph="name@mail.com",
        f_consent="Yes, MemeSonar may keep my e-mail and send me the weekly report. Unsubscribe with one reply.",
        f_btn="Sign me up", f_ok="<b>You are signed up.</b> We will be in touch when the first report goes out.",
        f_priv="No card. We never ask for a seed phrase or private key.",
        faq_h="Questions", faq=[
            ("Is MemeSonar a trading bot?", "No. MemeSonar does not trade for you and promises no profit. We offer "
             "measured data: what calls and wallets really returned in the past, after cost."),
            ("Is this financial advice?", "No. We show measurements of past events. Memecoins are very risky and the "
             "decision is always yours."),
            ("Where does the data come from?", "From the public chain and licensed market data. We compute every "
             "number ourselves and show its sample size."),
            ("How much does it cost?", "The basics are free. Pro is €29 a month or €290 a year, Pro+ €79 a month. "
             "Billing opens soon; until then you can sign up for early access.")],
        foot="Data, not financial advice. Crypto carries a high risk.",
        flinks=(("Pricing", "/pricing"), ("Methodology", "/methodology"), ("Check an influencer", "/check-influencer")),
        mcta="Check an influencer",
        q_lab="Search a token or an influencer", q_ph="Token or @influencer", q_btn="Search",
        now_lab="Now",
        r_h="In a range now", r_hn="In a range now · {n}", r_one="token", r_few="tokens", r_many="tokens",
        r_p="Tokens whose price moves between the low and the top of a range. The ones closest to the low come first.",
        r_p1="Tokens whose price moves between the low and the top of a range.",
        r_0="No tracked token is in a range right now.",
        r_at="at {p} of the range", r_lo="below the low", r_hi="above the top", r_l="Top 100 meme coins",
        c_h="Latest influencer calls",
        c_p="Calls are published with a 24 h delay; the percentage is the result a day after the call, after cost.",
        c_l="Influencer ranking",
        m_h="Market today", m_l="Macro situation",
    ),
}

CSS = """
.hero.ns{padding:72px 0 8px}.hero.ns h1{max-width:900px}.hero.ns .sub{max-width:680px}
.ns-proof{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.ns-proof a.ns-pl{display:inline-block;margin-top:12px;font-size:14px;font-weight:600;color:var(--acc);text-decoration:none}
.ns-proof>div{background:#fff;border:1px solid var(--line);border-radius:20px;padding:22px 20px;text-align:left}
.ns-proof b{display:block;font-size:clamp(30px,4.4vw,42px);letter-spacing:-.03em;font-weight:800;line-height:1.05;
font-variant-numeric:tabular-nums}.ns-proof b.w{color:var(--mut)}
.ns-proof span{display:block;font-size:15px;margin:8px 0 10px;line-height:1.4}
.ns-proof small{display:block;color:var(--mut);font-size:12.5px;line-height:1.4}
.ns-prod{display:grid;grid-template-columns:repeat(2,1fr);gap:16px}
.ns-prod article{background:#fff;border:1px solid var(--line);border-radius:22px;padding:24px}
.ns-prod .k{color:var(--acc);font-weight:700;font-size:13px;text-transform:uppercase;letter-spacing:.06em}
.ns-prod h3{font-size:21px;letter-spacing:-.02em;margin:6px 0 8px;line-height:1.25}
.ns-prod p{margin:0 0 14px;color:var(--mut);font-size:15.5px}
.ns-prod .ln{display:flex;flex-wrap:wrap;gap:6px 18px}.ns-prod .ln a{color:var(--acc);font-weight:620;font-size:15px}
.ns-how{list-style:none;padding:0;margin:0 0 22px;display:grid;grid-template-columns:repeat(4,1fr);gap:14px}
.ns-how li{border-top:3px solid var(--acc);padding:14px 2px 0}.ns-how b{display:block;font-size:16px;margin-bottom:4px}
.ns-how span{color:var(--mut);font-size:15px}
.ns-plans{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:18px}
.ns-plans div{background:#fff;border:1px solid var(--line);border-radius:20px;padding:20px}
.ns-plans b{display:block;font-size:17px}.ns-plans em{display:block;font-style:normal;font-size:28px;font-weight:800;
letter-spacing:-.02em;margin:4px 0 6px}.ns-plans span{color:var(--mut);font-size:14.5px}
.ns-plans div.hi{border-color:var(--acc);box-shadow:0 20px 50px -30px rgba(79,70,229,.6)}
form.rq .ck{display:flex;gap:10px;align-items:flex-start;font-weight:500;font-size:14px;color:var(--mut)}
form.rq .ck input{width:20px;height:20px;margin:2px 0 0;flex:none;-webkit-appearance:checkbox;appearance:auto}
.ns-foot{display:flex;flex-wrap:wrap;justify-content:center;gap:6px 18px;margin:0 0 12px}.ns-foot a{color:var(--fg)}
.ns-disc{font-weight:650;color:var(--fg)}
@media(max-width:860px){.ns-proof,.ns-plans{grid-template-columns:1fr}.ns-prod{grid-template-columns:1fr}
.ns-how{grid-template-columns:1fr 1fr}}
@media(max-width:480px){.ns-how{grid-template-columns:1fr}.hero.ns{padding:44px 0 0}.ns-proof>div{padding:18px}}
.vh{position:absolute!important;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.ns-q{display:flex;gap:8px;max-width:560px;margin:22px auto 0}
.ns-q input{flex:1;min-width:0;width:auto;margin:0;background:#fff;color:var(--fg);border:1px solid #cfd5e1;
border-radius:999px;padding:13px 20px;font:inherit;font-size:16px;-webkit-appearance:none;appearance:none}
.ns-q input:focus{outline:none;border-color:var(--acc);box-shadow:0 0 0 4px rgba(79,70,229,.12)}
.ns-q .btn{padding:13px 22px;flex:none}
.hero.ns.top1{padding-bottom:0}.hero.ns.top1 h1{margin-bottom:6px}
section.ns-now{padding:26px 0 8px}
.ns-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;align-items:stretch}
.ns-b{background:#fff;border:1px solid var(--line);border-radius:20px;padding:18px 18px 16px;text-align:left;
display:flex;flex-direction:column;min-width:0}
.ns-b h2{font-size:19px;letter-spacing:-.015em;line-height:1.3;margin:0 0 6px;font-weight:750}
.ns-b>p{margin:0 0 10px;color:var(--mut);font-size:14.5px;line-height:1.45}
.ns-b ul{list-style:none;margin:0 0 12px;padding:0}.ns-b li{border-top:1px solid var(--line)}
.ns-b a.ns-pl{margin-top:auto;font-size:14.5px;font-weight:620;color:var(--acc);text-decoration:none}
.ns-rr a{display:grid;grid-template-columns:minmax(0,1fr) auto;grid-template-areas:"n w" "b b";gap:6px 10px;
align-items:center;padding:9px 0 11px;color:var(--fg);text-decoration:none;font-size:15px}
.ns-rr a:hover b{color:var(--acc)}
.ns-rr b{grid-area:n;font-weight:650;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ns-bar{grid-area:b;position:relative;display:block;height:8px;border-radius:6px;background:var(--soft);
border:1px solid var(--line);margin:0 2px}
.ns-bar i{position:absolute;top:-5px;width:4px;height:16px;margin-left:-2px;border-radius:3px;background:var(--fg)}
.ns-rr small{grid-area:w;color:var(--mut);font-size:13px;white-space:nowrap}
.ns-why{list-style:disc!important;padding-left:20px!important;color:var(--mut);font-size:14.5px;line-height:1.45}
.ns-b .ns-why li{border:0;padding:2px 0}
.ns-cl li{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:9px 0;font-size:15px}
.ns-cl li>span:first-child{min-width:0;display:flex;flex-direction:column}
.ns-cl li>span:first-child>*{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ns-cl a{color:var(--fg);font-weight:650;text-decoration:none}.ns-cl .s{color:var(--mut);font-size:13.5px}
.ns-cl .r{display:flex;flex-direction:column;align-items:flex-end;flex:none}
.ns-cl .r b{font-weight:750;font-variant-numeric:tabular-nums}.ns-cl .r small{color:var(--mut);font-size:12.5px}
.ns-cl b.pos{color:#15803d}.ns-cl b.neg{color:#b91c1c}
.ns-b>p.ns-m{margin:0 0 6px;color:var(--fg);font-size:16.5px;display:flex;align-items:center;gap:8px}
.ns-dot{display:inline-block;width:10px;height:10px;border-radius:50%;flex:none}
.ns-intro{padding:30px 0 0;text-align:center}.ns-intro .sub{margin-bottom:22px}
.ns-trio.c2{grid-template-columns:repeat(2,minmax(0,1fr))}.ns-trio.c1{grid-template-columns:minmax(0,1fr);max-width:560px;
margin:0 auto}
@media(max-width:860px){.ns-trio,.ns-trio.c2{grid-template-columns:1fr}}
@media(max-width:480px){.ns-q .btn{padding:13px 16px}section.ns-now{padding-top:18px}.hero.ns.top1{padding-top:36px}}
"""

JS = """
const nav=document.querySelector('nav.top'),cta=document.querySelector('.mcta'),form=document.getElementById('pristup');
const tick=()=>{nav.classList.toggle('s',scrollY>8);if(!cta||!form)return;const r=form.getBoundingClientRect();
 cta.classList.toggle('h',scrollY<300||(r.top<innerHeight&&r.bottom>0))};addEventListener('scroll',tick,{passive:true});tick();
"""


def _ymd(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(int(ts)))


def _rug_short(r, lang):
    """ui/rugtocnost.kratko of the background summary r (proof()["rug"]); None without it."""
    if not r:
        return None
    try:
        from ui import rugtocnost
        return rugtocnost.kratko(r, lang)
    except Exception:  # noqa: BLE001 - a malformed summary costs only this sentence
        return None


def _rug_card(r, lang):
    """(big, label, meta) of the rug card when the strip has no loss card: of the tokens the check flagged as risky
    (else of those it let through) the share rugged or collapsed the next day, next to the share of all checked tokens,
    with the sample of the big number (how many were flagged, or let through), out of how many checks, and the period
    counted (ui/rugtocnost.sazetak, the same parts and rounding as its kratko). None without the summary or when
    neither part has enough cases. The meta names the big number's own sample like every other card of the strip
    ("n = 6.227 poziva" is the base of its 18 %): "n = 1.240" alone under a share of 140 flagged tokens would read as
    if 1.240 were its base."""
    if not _rug_short(r, lang):
        return None
    try:
        from ui import rugtocnost as R
        en = lang == "en"
        part, key, mkey = ((r["risky"], "p_rug_r", "p_rug_mr") if r.get("risky")
                           else (r["passed"], "p_rug_p", "p_rug_mp"))
        ak, an = r["all"]
        t = T[lang]
        return (R._pct(part[0], part[1], lang, False),     # the helper's own rounding: never "0 %" when some did
                t[key].format(name=r["name"][1 if en else 0], all=R._pct(ak, an, lang, False)),
                t[mkey].format(pn=num(part[1], lang), n=num(an, lang), od=day_text(_ymd(r["od"]), lang),
                               do=day_text(_ymd(r["do"]), lang)))
    except Exception:  # noqa: BLE001
        return None


def proof_html(lang, d):
    """The cards of the proof strip from the numbers counted in the background (d: proof() or {}). 3.12. (vlasnik:
    "nema smisla statistika s praznim brojem ... nešto konkretnije da korisnik scrolla dalje"): a card without data is
    left out, never a dash; what a visitor gets: the ranking works (best vs everyone, out of sample), how often a called
    token collapses (and how often the tokens our rug check flags collapse, next to all checked ones), and yesterday's
    best call with a link to its influencer."""
    t = T[lang]
    d = d or {}
    en = lang == "en"
    cards = []
    sp, k = d.get("spread"), d.get("kol")
    rank = href_lb(lang)
    if sp:
        cards.append((pct(sp["top"], lang), t["p_sp"].format(all=pct(sp["all"], lang)),
                      t["p_sp_m"].format(n=num(sp["n_top"], lang), d=day_text(sp["day"], lang)), rank, t["l_rank"]))
    elif k:
        cards.append((pct(k["share"], lang), t["p_kol2"], t["p_kol_m"].format(n=num(k["n"], lang), d=day_text(k["day"], lang)),
                      rank, t["l_rank"]))
    lo, a = d.get("loss"), d.get("toc")
    rug = "/rug-check" if en else "/hr/provjera"
    # 8.12. (USKLADI-NASLOVNICA): the rug check's accuracy is never a bare "right 70 %" (a newcomer cannot judge it):
    # it is the share of the tokens it flagged that collapsed next to the share of all checked tokens, worded by
    # ui/rugtocnost from proof()["rug"]; without that summary no rug sentence and no rug card.
    is_rug = bool(a and a.get("score") in ("rug", "topcheck"))
    if lo:
        meta = t["p_loss_m"].format(n=num(lo["n"], lang), d=day_text(lo["day"], lang))
        short = _rug_short(d.get("rug"), lang) if is_rug else None
        if short:
            meta += " · " + short
        cards.append((pct(lo["share"], lang), t["p_loss"], meta, rug, t["l_rug"]))
    elif is_rug:
        card = _rug_card(d.get("rug"), lang)
        if card:
            cards.append(card + (rug, t["l_rug"]))
    elif a:
        name = TOC_NAME.get(a["score"], ("ocjene", "the score"))[en]
        cards.append((pct(a["acc"], lang), t["p_toc"].format(name=name),
                      t["p_toc_m"].format(n=num(a["n"], lang), d=day_text(a["day"], lang)), rug, t["l_rug"]))
    b = d.get("best")
    if b:
        big = ("+" + pct(b["r"], lang)) if b["r"] < 100 else f"{b['r'] + 1:.0f}×"
        prof = ("/influencer/" if en else "/hr/influencer/") + b["handle"]
        best = t["p_best"] if b["symbol"] else t["p_best0"]
        cards.append((big, best.format(sym=b["symbol"], h=b["handle"]),
                      t["p_best_m"].format(d=day_text(b["day"], lang)), prof, t["l_prof"]))
    if not cards:
        return ""
    body = "".join(f"<div><b>{esc(v)}</b><span>{esc(lab)}</span><small>{esc(m)}</small>"
                   f"<a class=ns-pl href=\"{esc(h)}\">{esc(lt)}</a></div>" for v, lab, m, h, lt in cards)
    from ui import xsvjeze
    old = xsvjeze.od_kad("influenceri", lang)   # 25.12.: the influencer part is dated while new posts do not arrive
    lead = t["proof_x"].format(d=old) if old else t["proof_p"]
    return (f"<section id=dokaz style='padding-top:48px'><div class=w><div class=eyebrow>{t['proof_eye']}</div>"
            f"<h2>{t['proof_h']}</h2><p class=lead>{lead}</p><div class=ns-proof>{body}</div></div></section>")


def _pl(n, lang, t):
    if lang == "en":
        return t["r_one"] if n == 1 else t["r_many"]
    if n % 10 == 1 and n % 100 != 11:
        return t["r_one"]
    return t["r_few"] if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else t["r_many"]


def _signed(x, lang):
    """+4 % / −31 % (Croatian), +4% / −31% (English); a true minus sign, never a bare "0" with a sign."""
    v = round(x * 100)
    s = f"{abs(v):,}" if lang == "en" else f"{abs(v):,}".replace(",", ".")
    sign = "+" if v > 0 else "−" if v < 0 else ""
    return f"{sign}{s}%" if lang == "en" else f"{sign}{s} %"


def coin_href(slug, lang):
    return ("/coin/" if lang == "en" else "/hr/coin/") + slug


def prof_href(handle, lang):
    return ("/influencer/" if lang == "en" else "/hr/influencer/") + handle


def _blk(bid, head, sentence, body, href, link, pre=""):
    return (f"<article class=ns-b id={bid}><h2>{esc(head)}</h2>{pre}<p>{esc(sentence)}</p>{body}"
            f"<a class=ns-pl href=\"{esc(href)}\">{esc(link)} →</a></article>")


def raspon_blok(lang, r):
    """"In a range now · N tokens": the sentence, up to PRVI_RASPON_N rows (symbol, a bar with the price's place
    between the low and the top, the place in words), a link to the coin list. "" without fresh data."""
    if not r:
        return ""
    t = T[lang]
    n = int(r.get("n") or 0)
    if n <= 0:
        return _blk("u-rasponu", t["r_h"], t["r_0"], "", P_LIST[lang], t["r_l"])
    from raspon import recenice
    rows = []
    for x in r.get("rows") or ():
        pol = float(x["pol"])
        where = (t["r_lo"] if pol < 0 else t["r_hi"] if pol > 1 else
                 t["r_at"].format(p=recenice.posto(pol, "en" if lang == "en" else "hr")))
        left = min(1.0, max(0.0, pol)) * 100
        rows.append(f"<li><a href=\"{esc(coin_href(x['slug'], lang))}\"><b translate=no>{esc(x['sym'])}</b>"
                    f"<span class=ns-bar role=img aria-label=\"{esc(where)}\"><i style=\"left:{left:.0f}%\"></i></span>"
                    f"<small>{esc(where)}</small></a></li>")
    body = f"<ul class=ns-rr>{''.join(rows)}</ul>" if rows else ""
    head = t["r_hn"].format(n=f"{num(n, lang)} {_pl(n, lang, t)}")
    # no row with a public page: the count and what a range is, without "the closest to the low come first"
    return _blk("u-rasponu", head, t["r_p"] if rows else t["r_p1"], body, P_LIST[lang], t["r_l"])


def pozivi_blok(lang, calls):
    """"Latest influencer calls": up to PRVI_POZIVI_N rows (@handle to the profile, $SYMBOL, the result a day after
    the call after cost, the day). "" without calls."""
    if not calls:
        return ""
    t = T[lang]
    rows = []
    for c in calls:
        tone = "pos" if c["r"] > 0.005 else "neg" if c["r"] < -0.005 else ""
        rows.append(f"<li><span><a href=\"{esc(prof_href(c['handle'], lang))}\" translate=no>@{esc(c['handle'])}</a>"
                    f" <span class=s translate=no>${esc(c['sym'])}</span></span>"
                    f"<span class=r><b class=\"{tone}\">{esc(_signed(c['r'], lang))}</b>"
                    f"<small>{esc(day_text(_ymd(c['ts']), lang))}</small></span></li>")
    return _blk("zadnji-pozivi", t["c_h"], t["c_p"], f"<ul class=ns-cl>{''.join(rows)}</ul>", href_lb(lang), t["c_l"])


def trziste_blok(lang, m):
    """"Market today": the state of the macro page (its name, its first sentence, up to two reasons), a link to the
    macro page. "" without it."""
    x = (m or {}).get(lang)
    if not x:
        return ""
    t = T[lang]
    dot = (f"<i class=ns-dot style=\"background:{esc(x['color'])}\"></i>" if x.get("color") else "")
    pre = f"<p class=ns-m>{dot}<b>{esc(x['label'])}</b></p>"
    why = "".join(f"<li>{esc(r[:1].upper() + r[1:])}</li>" for r in (x.get("reasons") or [])[:2] if r)
    return _blk("trziste", t["m_h"], x["text"], f"<ul class=ns-why>{why}</ul>" if why else "", P_MACRO[lang], t["m_l"],
                pre=pre)


P_LIST = {"en": "/solana-meme-coins", "hr": "/hr/solana-meme-coini"}
P_MACRO = {"en": "/macro-situation", "hr": "/hr/makro-situacija"}


def prvi_html(lang, p, now=None):
    """The three blocks of the first screen from the background count p (prvi_ekran() or None): each one is left out
    without its data, and all of them when the count is older than PRVI_MAX_S. "" when none is left."""
    now = now or time.time()
    if not p or now - float(p.get("ts") or 0) > PRVI_MAX_S:
        return ""
    blocks = [b for b in (raspon_blok(lang, p.get("raspon")), pozivi_blok(lang, p.get("pozivi")),
                          trziste_blok(lang, p.get("trziste"))) if b]
    if not blocks:
        return ""
    return (f"<section class=ns-now aria-label=\"{esc(T[lang]['now_lab'])}\"><div class=w><div class='ns-trio c{len(blocks)}'>"
            + "".join(blocks) + "</div></div></section>")


def trazi_html(lang, data=None):
    """The search box: a plain form to the coin list (it works without JavaScript); the script below sends a typed
    symbol, coin name, token address or @handle straight to its coin page or influencer profile (data: prvi_trazi(),
    embedded as JSON, nothing is fetched)."""
    t = T[lang]
    js = ""
    if data:
        # "<" escaped: no coin or account name can end the script element or open a comment inside it
        blob = _j(data).replace("<", "\\u003c")
        js = f"<script type=application/json id=ns-qd>{blob}</script><script>{SEARCH_JS}</script>"
    return (f"<form class=ns-q id=ns-q role=search action={P_LIST[lang]} method=get>"
            f"<label class=vh for=ns-qi>{esc(t['q_lab'])}</label>"
            f"<input id=ns-qi type=search autocomplete=off list=ns-ql placeholder=\"{esc(t['q_ph'])}\" maxlength=80>"
            f"<datalist id=ns-ql></datalist><button class='btn p' type=submit>{esc(t['q_btn'])}</button></form>{js}")


SEARCH_JS = """(()=>{const f=document.getElementById('ns-q'),el=document.getElementById('ns-qd');if(!f||!el)return;
let d={};try{d=JSON.parse(el.textContent)||{}}catch(e){return}
const en=document.documentElement.lang==='en',i=f.querySelector('input'),dl=document.getElementById('ns-ql');
const cs=d.c||[],ks=d.k||[],cp=en?'/coin/':'/hr/coin/',kp=en?'/influencer/':'/hr/influencer/',lo=s=>(s||'').toLowerCase();
let filled=false;i.addEventListener('focus',()=>{if(filled)return;filled=true;const fr=document.createDocumentFragment();
cs.forEach(c=>{const o=document.createElement('option');o.value=c[0];o.label=c[1];fr.appendChild(o)});
ks.forEach(k=>{const o=document.createElement('option');o.value='@'+k;fr.appendChild(o)});dl.appendChild(fr)});
f.addEventListener('submit',e=>{const raw=i.value.trim();if(!raw)return;e.preventDefault();const at=raw[0]==='@',
q=lo(raw.replace(/^[@$]+/,'')),lb=en?'/influencers':'/hr/influenceri';if(!q){location.href=at?lb:f.getAttribute('action');return}
let c=null,k=null;if(!at)c=cs.find(x=>lo(x[0])===q||lo(x[1])===q||x[2]===q||x[3]===raw.trim());
if(!c)k=ks.find(x=>lo(x)===q);if(!c&&!k&&!at)c=cs.find(x=>lo(x[0]).startsWith(q)||lo(x[1]).startsWith(q));
if(!c&&!k)k=ks.find(x=>lo(x).startsWith(q));if(c){location.href=cp+c[2];return}if(k){location.href=kp+k;return}
location.href=at?lb:f.getAttribute('action')})})()"""


def href_lb(lang):
    return "/influencers" if lang == "en" else "/hr/influenceri"


def app_links(lang, logged_in):
    """The app page of each card of T[lang]["prods"], in order (None = no link). 8.12. (USKLADI-NASLOVNICA): one tap
    from a card to the same data set in the app, only for a signed-in visitor (anyone else would land on the login
    wall) and only for a page every signed-in role may open (league/roles.PAGES, so Launchpadi follows the owner's
    answer on basic access). The path is the app menu's own (ui/html.CETIRI, matched by the Croatian name, so the
    home page and the menu never point at different pages); English goes through /jezik so the visitor lands on the
    English app."""
    n = len(T[lang]["prods"])
    if not logged_in:
        return [None] * n
    from urllib.parse import quote
    from league import roles
    from ui import html as H
    from ui import urls
    by_name = {p["name"]: p["href"] for p in H.CETIRI}
    out = []
    for kicker, *_rest in T["hr"]["prods"][:n]:
        path = by_name.get(kicker) or ""
        page, _, frag = path.partition("#")
        if not page or roles.deny_get(page, "osnovni"):
            out.append(None)
            continue
        if lang == "en":
            path = "/jezik?l=en&next=" + quote(page, safe="/") + ("#" + frag if frag else "")
        out.append(urls.app_link(path))
    return out


def signup_form(lang, ok=False, err="", form=None, plan="tjedni", action="/cekanje", fid="forma", extra="",
                button=None, src=""):
    """The e-mail + consent form (weekly report on the homepage; the pricing page passes its own plan and fields)."""
    t = T[lang]
    form = form or {}
    msg = f"<div class=ok role=status>{t['f_ok']}</div>" if ok else (f"<div class=err role=alert>{esc(err)}</div>" if err else "")
    em = esc(form.get("email", form.get("contact", "")))
    return (f"<form class=rq method=post action={action} id={fid}>{msg}"
            f"<input type=hidden name=lang value={lang}>"
            + (f"<input type=hidden name=plan value={esc(plan)}>" if plan else "") +
            f"<input type=hidden name=src value=\"{esc((src or '')[:40])}\">{extra}"
            f"<label>{t['f_email']}<input name=email type=email required maxlength=120 autocomplete=email "
            f"value=\"{em}\" placeholder='{t['f_ph']}'></label>"
            f"<label class=ck><input type=checkbox name=consent value=1 required>"
            f"<span>{t['f_consent']}</span></label>"
            "<div class=hp aria-hidden=true><label>Web<input name=web tabindex=-1 autocomplete=off></label></div>"
            f"<button class='btn p' type=submit>{button or t['f_btn']}</button><p class=fine>{t['f_priv']}</p></form>")


def footer_html(lang, name):
    from ui import public as P
    from analytics import ga4
    t = T[lang]
    links = "".join(f"<a href={h}>{esc(lab)}</a>" for lab, h in t["flinks"]) + ga4.settings_link(lang)
    switch = "<a href=/hr hreflang=hr lang=hr>Hrvatski</a>" if lang == "en" else "<a href=/ hreflang=en lang=en>English</a>"
    return (f"<footer><div class=w>{P._foot_links(lang)}<p class=ns-foot>{links}{switch}</p>"
            f"<p style='margin:0'>© {time.gmtime().tm_year} {esc(name)} · <span class=ns-disc>{t['foot']}</span></p>"
            f"</div></footer>")


HK_BANNER = {"en": ("/hackathon", "Long Tail hackathon: for judges →"),
             "hr": ("/hr/hackathon", "Long Tail hackathon: za suce →")}


def hk_banner(lang):
    """9.12. (HK-STRANICE): one slim line under the top bar to the judges' page, only while ui/hackathon.MENU is on.
    Title, description, canonical and FAQ of the home page are not touched."""
    from ui import hackathon
    if not hackathon.menu_on():
        return ""
    href, text = HK_BANNER["en" if lang == "en" else "hr"]
    return (f"<div class=ns-hk style='background:#fff3bf;border-bottom:1px solid #d9b300;text-align:center;"
            f"padding:8px 16px;font-size:14.5px;line-height:1.35'><a href={href} style='color:#2b2100;font-weight:650;"
            f"text-decoration:underline'>{esc(text)}</a></div>")


TRZISTE_TXT = {   # 25.12. (vlasnik): the app also follows the whole crypto market. Only what is live, no promise
    "hr": ("Cijelo tržište", "U aplikaciji MemeSonar prati i cijelo kripto tržište: Bitcoin, druge velike valute i službene odluke "
           "koje ih mogu pomaknuti. Izmjerili smo i što je bilo nakon sličnih događaja, ali ne pogađamo kamo ide cijena.",
           "Otvori aplikaciju"),
    "en": ("The whole market", "In the app MemeSonar also follows the whole crypto market: Bitcoin, the other large coins and "
           "the official decisions that can move them. We measured what happened after similar events, but we do not guess where "
           "the price goes.", "Open the app")}


def trziste_uz(lang, logged_in=False):
    """The narrow block after the products; "" while TRZISTE_NASLOVNICA is not "1" (the owner turns it on once /trziste is
    open to every signed-in user). The link goes to the app: the public macro page has neither the news nor the measurement."""
    if os.environ.get("TRZISTE_NASLOVNICA") != "1":
        return ""
    from ui import urls
    eye, text, link = TRZISTE_TXT[lang]
    return (f"\n<section id=cijelo-trziste style='padding-top:0'><div class=w><div class=eyebrow>{esc(eye)}</div>"
            f"<p class=lead style='max-width:760px;margin-bottom:16px'>{esc(text)}</p>"
            f"<a class=lk href=\"{esc(urls.app_link('/trziste' if logged_in else '/prijava'))}\">{esc(link)} →</a></div></section>")


def page_html(qs=None, logged_in=False, ok=False, err="", form=None, lang="hr", v=None, site_log=""):
    """The whole homepage. v: the numbers of ui/landing.stats() (proof under "dokaz", the first screen under "prvi").
    9.12. (POCETNA, vlasnik: "Moze oboje napravi odmah"): the first screen is the search box under the h1, then three
    blocks (in a range now, latest influencer calls, market today), each with one sentence and a link; the promise
    and its two buttons follow, then the rest of the page as before. Head, h1 and JSON-LD are unchanged."""
    from ui import public as P
    from ui import urls
    from ui.landing import CSS as BASE_CSS
    from ui import favicon as _fav
    qs = qs or {}
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    en = lang == "en"
    home = "/" if en else "/hr"
    svg, name = logo(30)
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    app_href, app_label = (urls.app_link("/"), t["app"]) if logged_in else (urls.app_link("/prijava"), t["login"])
    ok = ok or qs.get("prijava") == "ok"
    v = v or {}
    prvi = v.get("prvi") or {}

    def part(nm, fn, *a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001 - one block never costs the front page
            print(f"naslovnica: {nm}: {type(e).__name__}: {e}", flush=True)
            return ""

    apps = part("aplikacija", app_links, lang, logged_in) or [None] * len(t["prods"])
    prods = "".join(
        f"<article><div class=k>{esc(k)}</div><h3>{esc(h)}</h3><p>{esc(p)}</p><div class=ln>"
        + "".join(f"<a href={u}>{esc(lab)} →</a>" for u, lab in links)
        + (f"<a class=app href=\"{esc(app)}\">{esc(t['in_app'])} →</a>" if app else "") + "</div></article>"
        for (k, h, p, links), app in zip(t["prods"], apps))
    how = "".join(f"<li><b>{esc(h)}</b><span>{esc(d)}</span></li>" for h, d in t["how"])
    plans = "".join(f"<div{' class=hi' if i == 1 else ''}><b>{esc(n)}</b><em>{esc(p)}</em><span>{esc(d)}</span></div>"
                    for i, (n, p, d) in enumerate(t["plans"]))
    faq = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in t["faq"])
    faq_ld = ",".join('{"@type":"Question","name":%s,"acceptedAnswer":{"@type":"Answer","text":%s}}'
                      % (_j(q), _j(a)) for q, a in t["faq"])
    og_img, og_alt = P.og_card("/", lang)
    og_img = base + og_img
    canon = f"{base}{home}"
    switch = (f"<a class=lnk href=/hr hreflang=hr lang=hr>HR</a>" if en else
              f"<a class=lnk href=/ hreflang=en lang=en>EN</a>")
    pricing, check, method = href("pricing", lang), href("check", lang), href("method", lang)
    src = (qs.get("src") or qs.get("utm_source") or "")[:40]
    return f"""<!doctype html><html lang={lang}><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover"><title>{esc(t['title'])}</title>
<meta name=description content="{esc(t['desc'])}"><link rel=canonical href="{canon}">
<link rel=alternate hreflang=en href="{base}/"><link rel=alternate hreflang=hr href="{base}/hr">
<link rel=alternate hreflang=x-default href="{base}/">
<meta property="og:type" content="website"><meta property="og:title" content="{esc(t['title'])}">
<meta property="og:description" content="{esc(t['desc'])}">{P.og_tags(lang, esc(og_img), og_alt)}
<meta property="og:url" content="{canon}"><meta name="twitter:title" content="{esc(t['title'])}">
<meta name="twitter:description" content="{esc(t['desc'])}">
<meta name=theme-color content="#ffffff">{_fav.HEAD}
<script type="application/ld+json">{{"@context":"https://schema.org","@graph":[{{"@type":"Organization","name":"{esc(name)}",
"url":"{base}/"}},{{"@type":"WebSite","name":"{esc(name)}","url":"{canon}","inLanguage":"{lang}","description":{_j(t['desc'])}}},
{{"@type":"FAQPage","inLanguage":"{lang}","mainEntity":[{faq_ld}]}}]}}</script>
<style>{BASE_CSS}{P._nav_css()}{CSS}</style></head><body>
<nav class=top><div class=w><a class=brand href={home}>{svg}<span>{esc(name)}</span></a><span class=sp></span>
{P.nav_links(lang)}{switch}
<a class=lnk href={app_href}>{app_label}</a><a class='btn p sm' href={pricing}>{t['prices']}</a>{P.mobile_menu(lang)}</div></nav>
{part("hackathon", hk_banner, lang)}<header class='hero ns top1'><div class=w>
<span class=pill><span class=dot></span>{t['pill']}</span>
<h1>{t['h1']}</h1>
{part("trazi", trazi_html, lang, prvi.get("trazi"))}
</div></header>
{part("prvi", prvi_html, lang, prvi)}
<section class=ns-intro><div class=w>
<p class=sub>{t['sub']}</p>
<div class=ctas><a class='btn p' href={check}>{t['cta1']}</a><a class='btn g' href={pricing}>{t['cta2']}</a></div>
</div></section>
{part("dokaz", proof_html, lang, v.get("dokaz"))}

<section id=proizvodi style='padding-top:40px'><div class=w><div class=eyebrow>{t['prod_eye']}</div><h2>{t['prod_h']}</h2>
<div class=ns-prod>{prods}</div></div></section>{part("tržište", trziste_uz, lang, logged_in)}

<section id=kako class=soft><div class=w><div class=eyebrow>{t['how_eye']}</div><h2>{t['how_h']}</h2>
<ul class=ns-how>{how}</ul><a class=lk href={method}>{t['how_more']} →</a></div></section>

<section id=cijena><div class=w><div class=eyebrow>{t['pr_eye']}</div><h2>{t['pr_h']}</h2><p class=lead>{t['pr_p']}</p>
<div class=ns-plans>{plans}</div><a class=lk href={pricing}>{t['pr_more']} →</a></div></section>

<section id=pristup class=soft><div class='w center'><div class=eyebrow>{t['rq_eye']}</div><h2>{t['rq_h']}</h2>
<p class=lead>{t['rq_p']}</p><div class=req>{signup_form(lang, ok, err, form, src=src)}</div></div></section>
{site_log}
<section><div class=w><div class=faq><h2 class=center style='margin-bottom:24px'>{t['faq_h']}</h2>
{faq}</div></div></section>
{footer_html(lang, name)}
<div class='mcta h'><a class='btn p' href={check}>{t['mcta']}</a></div>
<script>{JS}</script>{P._ga_tag(lang)}</body></html>"""


def _j(s):
    import json
    return json.dumps(s, ensure_ascii=False).replace("</", "<\\/")
