"""Following an influencer's calls: the measured result behind the leaderboard order and the two-screen profile
(8.12.2026, revizija, prijedlog 9: „Ljestvica se reda po izmjerenom rezultatu s brojem poziva, a profil dobiva dva
ekrana").

One computation for the home page, the app and the public pages: the rows are ui/naslovnica._clean (the clean calls of
ui/kolstats.CLEAN with a known result a day later, the last KOL_DAYS days older than the public delay, X accounts only,
no bots), a call is "in plus" by the home page's own expression (higher a day later after the COST round trip), so the
per-account numbers here add up to the home page's ui/naslovnica.kol_number (tests/test_kolprati_offline.py).

  rows / cut / board     {handle: calls} of the window, the same rows for a shorter window, {handle: summary}
  summary                n, plus, share with its range, result (the average per call after cost), the result without
                         the best token, the verdict key; no verdict below ui/kolstats.MIN_CLEAN measured calls
  detail                 one account: called / measured / in plus and the six statistics of the contract: fair hit
                         rate, result without the best token, early or late, how fast the move fades (minute.db),
                         deleted calls, call power on larger tokens (the stored result of veliki/moc.py; nothing is
                         computed or fetched here). A statistic without data is None and is not shown, never a zero.
  reasons / sentence     the sentences (Croatian and English): counts and percentages of the account's own calls, no
                         threshold, weight or formula; the three strongest go on the first screen, the rest one line
                         each under "Brojke"
  together               accounts whose first call of the same token came close to this account's
The verdict is about following the account's calls a day later. It is not ui/kolsummary.verdict (the first hour from
minute candles, read by Pregled, Autopilot and tocnost), which this module does not touch.
"""
import math
import sqlite3
import statistics
import time

from ui import xsvjeze
from ui.html import esc

EARLY_MIN = 5            # tokens with a known price before the post, before "early or late" is said
FADE_MIN = 5             # minute-measured first calls, before the fade is said
LATE_X = 1.0             # ui/kolstats.CLEAN's late call: the price had already doubled in the 2 h before the post
MOC_STALE_S = 2 * 86400  # veliki/moc.py stores a result every 3 h; older than this it says nothing about today
CO_GAP_S = 1800          # "called together": first calls of one token this close to each other
CO_MIN, CO_MAX = 2, 5    # shared tokens before an account is listed; accounts listed
KEYS = ("isplatilo_se", "jedan_token", "ne_isplati_se", "premalo")
DOT = {"isplatilo_se": "good", "jedan_token": "warn", "ne_isplati_se": "bad", "premalo": ""}
STATS = ("hit", "nobest", "late", "fade", "deleted", "power")   # the six statistics of the contract


def _mods():
    from ui import kolstats, naslovnica
    return kolstats, naslovnica


# ---------- the measured calls ----------------------------------------------------------------------------------------

def window(now=None, days=None):
    """(start, end) of the measured window: ui/naslovnica.kol_number's (the last KOL_DAYS days older than the public
    delay), or the last `days` of it."""
    KS, N = _mods()
    end = (now or time.time()) - KS.PUBLIC_DELAY_S
    return end - (days or N.KOL_DAYS) * 86400, end


def rows(con, now=None, days=None):
    """{handle: [(ts, token, symbol, r24h)]} oldest first: the home page's own rows (ui/naslovnica._clean), one read.
    {} when kol.db cannot say."""
    _KS, N = _mods()
    now = now or time.time()
    start, end = window(now, days)
    out = {}
    try:
        got = N._clean(con, now, start, end, "ORDER BY handle, ts", "handle, token, ts, r24h, symbol")
    except sqlite3.Error:
        return {}
    for h, tok, ts, r, sym in got:
        out.setdefault(h, []).append((ts, tok, sym, r))
    return out


def cut(by, now=None, days=None):
    """The rows of rows() for a shorter window (the app's 7 and 14 days): the same calls, the newest `days` only."""
    start, _end = window(now, days)
    out = {}
    for h, v in by.items():
        v = [c for c in v if c[0] >= start]
        if v:
            out[h] = v
    return out


def wilson(k, n, z=1.96):
    """The range a share of k out of n can honestly have (shown as "otprilike X–Y %"); (None, None) without calls."""
    if not n:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - m) / d), min(1.0, (c + m) / d)


def summary(calls, cost=None, min_n=None):
    """The measured result of one account's calls [(ts, token, symbol, r24h)]: n, plus, minus, share with its range
    (lo, hi), result = the average per call a day later after cost, nobest = the same without the best token (None
    with fewer than two calls), best, enough, key. A call is in plus by the home page's expression."""
    KS, N = _mods()
    cost = N.COST if cost is None else cost
    min_n = KS.MIN_CLEAN if min_n is None else min_n
    n = len(calls)
    out = {"n": n, "plus": 0, "minus": 0, "share": None, "lo": None, "hi": None, "result": None, "nobest": None,
           "best": None, "enough": n >= min_n, "key": "premalo"}
    if not n:
        return out
    nets = [max(-1.0, (1.0 + r) * (1.0 - cost) - 1.0) for _ts, _tok, _sym, r in calls]
    plus = sum(1 for _ts, _tok, _sym, r in calls if (1.0 + r) * (1.0 - cost) > 1.0)
    out.update(plus=plus, minus=n - plus, share=plus / n, result=sum(nets) / n)
    out["lo"], out["hi"] = wilson(plus, n)
    i = max(range(n), key=lambda j: nets[j])
    if n >= 2:
        out["nobest"] = (sum(nets) - nets[i]) / (n - 1)
        out["best"] = {"token": calls[i][1], "symbol": calls[i][2], "net": nets[i]}
    if out["enough"]:
        out["key"] = ("ne_isplati_se" if out["result"] <= 0 else
                      "jedan_token" if out["nobest"] is not None and out["nobest"] <= 0 else "isplatilo_se")
    return out


def board(con=None, now=None, days=None, by=None):
    """{handle: summary} of every X account with a measured call in the window (by: rows() already read)."""
    by = rows(con, now, days) if by is None else by
    return {h: summary(v) for h, v in by.items()}


def order(handles, b):
    """The leaderboard order: accounts with enough measured calls by their result (then more calls first), the rest
    after them. b: board() keyed like `handles`."""
    def key(h):
        s = b.get(h) or {}
        if s.get("enough"):
            return (0, -s["result"], -s["n"], h.lower())
        return (1, -(s.get("n") or 0), 0, h.lower())
    return sorted(handles, key=key)


BOARD_TTL_S = 900


def shared(path, now=None):
    """{"by": rows(), "board": board(), "low": {lowercase handle: handle}, "total": {"n", "plus", "ts"} (what
    ui/naslovnica.kol_number counts; None without calls)} of one kol.db, one read per BOARD_TTL_S for the whole process
    (ui/javniteret.shared): a burst of profile pages never numbers every account's calls once each. Empty without the
    file."""
    from ui import javniteret, naslovnica

    def build():
        con = naslovnica._ro(path)
        if con is None:
            return {"by": {}, "board": {}, "low": {}, "total": None}
        try:
            by = rows(con, now)
        finally:
            con.close()
        b = board(by=by)
        total = ({"n": sum(s["n"] for s in b.values()), "plus": sum(s["plus"] for s in b.values()),
                  "ts": max(c[0] for v in by.values() for c in v)} if by else None)
        return {"by": by, "board": b, "low": {h.lower(): h for h in by}, "total": total}
    return javniteret.shared(("kolprati", path), BOARD_TTL_S, build)


# ---------- one account -----------------------------------------------------------------------------------------------

def first_calls(con, handle, now=None, days=None):
    """The account's first call of every token in the window (the site-wide floor applies; a token whose size at the
    call is unknown counts, as in ui/kolstats.CLEAN): [dict(ts, token, symbol, r24h, pre2h, deleted, checked, biased,
    clean)]. clean = the call the leaderboard measures (CLEAN with a known result a day later). [] when kol.db cannot
    say; a kol.db without the deleted-post columns reads as "not checked"."""
    KS, _N = _mods()
    start, end = window(now, days)
    for cols in (("c.symbol", "c.r24h", "c.deleted_ts", "c.checked_ts"),
                 ("c.symbol", "c.r24h", "NULL AS deleted_ts", "NULL AS checked_ts")):
        try:
            got = con.execute(
                f"""SELECT ts, token, symbol, r24h, pre2h, deleted_ts, checked_ts, source,
                           CASE WHEN {KS.CLEAN} AND r24h IS NOT NULL THEN 1 ELSE 0 END
                    FROM {KS.source(cols, handle=True)}
                    WHERE calls.rn = 1 AND ts >= ? AND (calls.mcap0 IS NULL OR calls.mcap0 >= {KS.FLOOR})
                    ORDER BY ts""", (int(end), handle, int(start))).fetchall()
        except sqlite3.OperationalError:
            continue
        except sqlite3.Error:
            return []
        return [{"ts": ts, "token": tok, "symbol": sym, "r24h": r, "pre2h": pre, "deleted": bool(dts),
                 "checked": bool(cts or dts), "biased": (src or "") in KS.BIASED_SOURCES, "clean": bool(m),
                 "checked_ts": cts}
                for ts, tok, sym, r, pre, dts, cts, src, m in got]
    return []


def fade(handle, now=None, days=None, path=None, firsts=None):
    """How fast the move fades, from the minute candles of the account's first calls in the window (kol/minute.py,
    kept 30 days): {"n", "hits", "med", "back"}: calls measured by the minute, how many rose in the first hour (the
    site's one hit definition, kol/minute.clean_hit), the typical minutes it took, how many were under the price of
    the post's minute an hour later. None without minute.db or with fewer than FADE_MIN such calls.
    firsts: {token: ts} of the account's first calls (first_calls); a minute path counts only when it is that call,
    so a repeat is never read as a first call (review 9.12.: a token first called before the window, or whose first
    call has no minute path, was counted through a later repeat)."""
    try:
        from kol import minute
        mcon = minute.ro(path)
        if mcon is None:
            return None
        start, end = window(now, days)
        try:
            got = minute._rows(mcon, "handle = ? AND ts >= ? AND ts < ?", (handle, int(start), int(end)))
        finally:
            mcon.close()
    except Exception as e:  # noqa: BLE001 - the page stands without this line
        print(f"kolprati: minutni podaci: {type(e).__name__}: {e}"[:200], flush=True)
        return None
    first = {}
    for r in got:
        if r["r60"] is None:
            continue
        if firsts is not None and firsts.get(r["token"]) != r["ts"]:
            continue
        if r["token"] not in first or r["ts"] < first[r["token"]]["ts"]:
            first[r["token"]] = r
    v = list(first.values())
    if len(v) < FADE_MIN:
        return None
    hits = [r for r in v if minute.clean_hit(r, 10)]
    return {"n": len(v), "hits": len(hits), "med": statistics.median([r["t10"] for r in hits]) if hits else None,
            "back": sum(1 for r in v if r["r60"] < 0)}


def nemoguce(r):
    """25.12.: "+501 903,6 %" stood under "Najslabiji". True when a row of call power has an average or a range no day can
    give (report/razumno's bound for a row): a broken price of one token. The app does not show it; the stored result
    (veliki/moc.py, read by the council too) is not touched."""
    from report import razumno
    return not all(razumno.pct_ok(None if r.get(k) is None else 100 * float(r[k])) for k in ("x24h", "lo", "hi"))


def power_rows(now=None, path=None, wide=True):
    """14.12. (val 2, spoji-influenceri): the stored result of veliki/moc.py as the pages read it (computed every 3 h;
    read only, nothing is computed or fetched here): {"ts", "n", "top", "bottom", "rows"}. ts = when it was stored,
    n = how many accounts it ranked, top / bottom = the stored strongest (best first) and weakest (weakest first)
    accounts, rows = the accounts power() looks an account up in: every ranked account when the result carries them
    under "svi" and wide is set (no job stores that key today, so the two are the same), else top + bottom, each
    account once. Empty ({"ts": None, "n": 0, ...}) when the result is missing, unreadable or older than MOC_STALE_S.
    Never raises."""
    out = {"ts": None, "n": 0, "top": [], "bottom": [], "rows": []}
    try:
        from veliki import moc
        res = moc.latest(path) or {}
    except Exception as e:  # noqa: BLE001
        print(f"kolprati: moć poziva: {type(e).__name__}: {e}"[:200], flush=True)
        return out
    try:
        if not res.get("ts") or (now or time.time()) - float(res["ts"]) > MOC_STALE_S:
            return out
        part = lambda key: [r for r in (res.get(key) or []) if isinstance(r, dict)]   # noqa: E731
        top, bottom = part("top"), part("bottom")
        rows, seen = [], set()
        for r in ((part("svi") if wide else []) or top + bottom):
            h = str(r.get("handle") or "").lstrip("@").lower()
            if h and h not in seen and r.get("x24h") is not None:
                seen.add(h)
                rows.append(r)
        return {"ts": float(res["ts"]), "n": int(res.get("ranked_n") or 0), "top": top, "bottom": bottom, "rows": rows}
    except (TypeError, ValueError, AttributeError):
        return out


def power(handle, now=None, path=None, wide=False):
    """Call power on larger tokens: the account's row of the stored result of veliki/moc.py (power_rows): {"x24h",
    "posts", "tokens", "lo", "hi"}. None when the result is missing, empty, older than MOC_STALE_S or does not carry
    the account (it keeps the strongest and the weakest accounts only; wide: see power_rows)."""
    try:
        for r in power_rows(now, path, wide)["rows"]:
            if str(r.get("handle") or "").lstrip("@").lower() == handle.lower():
                do = xsvjeze.objave_moci(now, path)
                return {"x24h": float(r["x24h"]), "posts": int(r.get("posts") or 0), "tokens": int(r.get("tokens") or 0),
                        "lo": r.get("lo"), "hi": r.get("hi"), **({"do": do} if do else {})}
    except (TypeError, ValueError, AttributeError):
        return None
    return None


def detail(con, handle, now=None, days=None, minute_path=None, moc_path=None, wide=False):
    """Everything the first screen and "Brojke" say about one X account: {"days", "called", "s" (summary of its
    measured calls), "late", "fade", "deleted", "power"}; each of the last four is None without its data."""
    _KS, N = _mods()
    now = now or time.time()
    fc = first_calls(con, handle, now, days)
    s = summary([(c["ts"], c["token"], c["symbol"], c["r24h"]) for c in fc if c["clean"]])
    known = [c for c in fc if c["pre2h"] is not None and not c["biased"]]
    late = ({"known": len(known), "late": sum(1 for c in known if c["pre2h"] >= LATE_X)}
            if len(known) >= EARLY_MIN else None)
    chk = [c for c in fc if c["checked"]]
    gone = [c for c in chk if c["deleted"]]
    gone_known = [c for c in gone if c["r24h"] is not None]
    deleted = ({"checked": len(chk), "deleted": len(gone), "known": len(gone_known),
                "losers": sum(1 for c in gone_known if c["r24h"] < 0)} if chk else None)
    return {"days": days or N.KOL_DAYS, "called": len(fc), "s": s, "late": late,
            "fade": fade(handle, now, days, minute_path, firsts={c["token"]: c["ts"] for c in fc}),
            "deleted": deleted, "checked_last": max((c["checked_ts"] or 0 for c in chk), default=0) or None,
            "power": power(handle, now, moc_path, wide)}


API_VERDICT = {"isplatilo_se": "paid_to_follow", "jedan_token": "one_token_carries_the_plus",
               "ne_isplati_se": "not_worth_following", "premalo": "too_few_measured_calls"}


def api(d):
    """detail() as the public API shows it (ui/javniapi.influencer_result): the page's own numbers under plain
    names, shares 0-1, None where the page shows nothing (below the minimum sample, or no data for that statistic).
    No score, weight or cut-off."""
    s = d["s"]
    r3 = (lambda x: round(x, 3) if x is not None else None)
    ok = s["enough"]
    late, fd, dl, pw = d["late"], d["fade"], d["deleted"], d["power"]
    return {
        "window_days": d["days"], "first_calls": d["called"], "measured_calls": s["n"],
        "verdict": API_VERDICT[s["key"]],
        "result_after_cost": r3(s["result"]) if ok else None,
        "result_after_cost_without_best_token": r3(s["nobest"]) if ok else None,
        "up_a_day_later": s["plus"] if s["n"] else None,
        "up_a_day_later_share": r3(s["share"]) if ok else None,
        "up_a_day_later_share_range": [r3(s["lo"]), r3(s["hi"])] if ok and s["lo"] is not None else None,
        "early_share": r3(1 - late["late"] / late["known"]) if late else None,
        "calls_with_known_price_before": late["known"] if late else None,
        "fade": ({"minute_measured_calls": fd["n"], "rose_in_first_hour": fd["hits"],
                  "typical_minutes_to_rise": fd["med"], "below_post_price_after_1h": fd["back"]} if fd else None),
        "checked_posts": dl["checked"] if dl else None, "deleted_posts": dl["deleted"] if dl else None,
        "call_power": ({"move_24h_vs_usual": r3(pw["x24h"]), "posts": pw["posts"], "tokens": pw["tokens"]}
                       if pw else None),
    }


def together(by, handle):
    """[(account, shared tokens)]: accounts whose first measured call of a token came within CO_GAP_S of this
    account's, on at least CO_MIN tokens, most shared first. by: rows(). It shows who posts the same tokens at the same
    time, not an agreement between them."""
    mine = {tok: ts for ts, tok, _sym, _r in by.get(handle, ())}
    out = []
    for h, v in by.items():
        if h == handle:
            continue
        k = sum(1 for ts, tok, _sym, _r in v if tok in mine and abs(ts - mine[tok]) <= CO_GAP_S)
        if k >= CO_MIN:
            out.append((h, k))
    out.sort(key=lambda x: (-x[1], x[0].lower()))
    return out[:CO_MAX]


# ---------- words (Croatian and English in step; the app shows the Croatian ones and ui/i18n translates them) ---------

TXT = {
    "hr": dict(
        label="Zadnjih {d} dana · prvi poziv po tokenu",
        title={"isplatilo_se": "Dosad se isplatilo pratiti", "jedan_token": "Plus nosi jedan token",
               "ne_isplati_se": "Ne isplati se pratiti", "premalo": "Premalo izmjerenih poziva"},
        word={"isplatilo_se": "isplatilo se pratiti", "jedan_token": "plus nosi jedan token",
              "ne_isplati_se": "ne isplati se pratiti", "premalo": "premalo izmjerenih poziva"},
        sent="Prvih poziva u zadnjih {d} dana, jedan po tokenu: {called}. Čisto izmjereno dan kasnije: {n}, od toga "
             "{plus} u plusu nakon troška i {minus} u minusu.",
        sent0="Prvih poziva u zadnjih {d} dana, jedan po tokenu: {called}. Nijedan još nema čisto mjerenje dan kasnije.",
        sent_none="U zadnjih {d} dana nema nijednog prvog poziva koji brojimo.",
        tiles=("Pozvano", "Izmjereno", "U plusu"), why="Zašto", numbers="Brojke", approx="otprilike {r}",
        hit="U plusu dan kasnije, nakon troška: {plus} od {n} izmjerenih (jedan poziv po tokenu), otprilike {rng}.",
        nobest_flip="Prosjek po pozivu nakon troška je {r}, a bez najboljeg tokena ({sym}) {x}: cijeli plus dolazi "
                    "od jednog pogotka.",
        nobest_plus="Prosjek po pozivu nakon troška je {r}, a i bez najboljeg tokena ({sym}) ostaje u plusu: {x}.",
        nobest_minus="Prosjek po pozivu nakon troška je {r}; bez najboljeg tokena ({sym}) {x}.",
        late_kasno="Zove kasno. Tokeni s poznatom cijenom prije objave: {known}; kod {late} je cijena već bila snažno "
                   "narasla.",
        late_rano="Zove rano. Tokeni s poznatom cijenom prije objave: {known}; samo kod {late} je cijena već bila "
                  "snažno narasla.",
        late_rano0="Zove rano. Tokeni s poznatom cijenom prije objave: {known}; ni kod jednog cijena još nije bila "
                   "snažno narasla.",
        late_mid="Tokeni s poznatom cijenom prije objave: {known}; kod {late} je cijena već bila snažno narasla.",
        fade="Minutno izmjerenih prvih poziva: {n}. Kod {hits} je cijena u prvom satu osjetno porasla, tipično za {m} "
             "min. Sat nakon objave kod {back} je bila ispod cijene iz minute objave.",
        fade0="Minutno izmjerenih prvih poziva: {n}. Ni kod jednog cijena u prvom satu nije osjetno porasla. Sat nakon "
              "objave kod {back} je bila ispod cijene iz minute objave.",
        del_los="Provjerenih objava: {checked}. Na X-u više nije dostupno: {deleted}. Dan kasnije u minusu: {losers} "
                "od {known} s poznatom cijenom.",
        del_some="Provjerenih objava: {checked}. Na X-u više nije dostupno: {deleted}.",
        del_none="Provjerenih objava: {checked}. Nijedna nije nestala s X-a.",
        del_kad="Zadnja provjera: {d}", power_kad="Izračunato iz objava do {d}",
        power="Na većim tokenima koje pratimo (tokena: {tokens}, objava: {posts}) cijena je dan nakon njegovih objava "
              "u prosjeku bila {x} prema uobičajenom kretanju tog tokena. Dio objava nalazimo pretragom koja vraća samo "
              "popularnije objave, pa je slika vjerojatno ljepša od stvarne.",
        more="Više", more_links=("svi pozivi", "s kim zove zajedno", "kako mjerimo"),
        tog_h="S kim zove zajedno",
        tog="Isti token u kratkom razmaku zvali su i ovi računi (u zagradi broj zajedničkih tokena u zadnjih {d} "
            "dana). To pokazuje tko objavljuje iste tokene u isto vrijeme, a ne dogovor među njima.",
        method_h="Kako mjerimo",
        method=("Brojimo samo prvi poziv računa o svakom tokenu; ponavljanja se ne broje.",
                "Rezultat je cijena dan nakon objave prema cijeni u trenutku objave, kao da si kupio na poziv i prodao "
                "dan kasnije, uz trošak kupnje i prodaje.",
                "Čisto mjerenje znači: ishod je izmjeren, poziv nije došao nakon što je cijena već snažno narasla i "
                "nismo ga našli tek pretragom tokena koji su već narasli. Pozivi mlađi od 24 sata još se ne prikazuju.",
                "Raspon uz udio u plusu pokazuje koliko taj postotak može biti slučajan: što je manje poziva, raspon "
                "je širi.",
                "Prošli pozivi nisu predviđanje ni financijski savjet."),
        chart_h="Prvi pozivi: rezultat dan kasnije",
        chart_note="Svaka točka je prvi poziv jednog tokena: visina je rezultat dan kasnije, prije troška. Dodirni "
                   "točku za token i rezultat.",
        chart_all="Graf pokazuje sve izmjerene prve pozive, i one starije od zadnjih {d} dana.",
        chart_del="prazna točka: objava je kasnije nestala s X-a ({n})", chart_gone="objava nestala s X-a",
    ),
    "en": dict(
        label="Last {d} days · first call per token",
        title={"isplatilo_se": "Following has paid so far", "jedan_token": "One token carries the plus",
               "ne_isplati_se": "Not worth following", "premalo": "Too few measured calls"},
        word={"isplatilo_se": "paid to follow", "jedan_token": "one token carries the plus",
              "ne_isplati_se": "not worth following", "premalo": "too few measured calls"},
        sent="First calls in the last {d} days, one per token: {called}. Cleanly measured a day later: {n}, of which "
             "{plus} up after cost and {minus} down.",
        sent0="First calls in the last {d} days, one per token: {called}. None has a clean measurement a day later yet.",
        sent_none="No first call that we count in the last {d} days.",
        tiles=("Called", "Measured", "Up"), why="Why", numbers="Numbers", approx="roughly {r}",
        hit="Up a day later, after cost: {plus} of {n} measured (one call per token), roughly {rng}.",
        nobest_flip="The average per call after cost is {r}, and without the best token ({sym}) {x}: the whole plus "
                    "comes from one hit.",
        nobest_plus="The average per call after cost is {r}, and even without the best token ({sym}) it stays up: {x}.",
        nobest_minus="The average per call after cost is {r}; without the best token ({sym}) {x}.",
        late_kasno="Calls late. Tokens with a known price before the post: {known}; on {late} the price had already "
                   "run up strongly.",
        late_rano="Calls early. Tokens with a known price before the post: {known}; on only {late} the price had "
                  "already run up strongly.",
        late_rano0="Calls early. Tokens with a known price before the post: {known}; on none of them had the price "
                   "already run up strongly.",
        late_mid="Tokens with a known price before the post: {known}; on {late} the price had already run up strongly.",
        fade="First calls measured by the minute: {n}. On {hits} the price rose noticeably in the first hour, "
             "typically within {m} min. An hour after the post, {back} were below the price of the post's minute.",
        fade0="First calls measured by the minute: {n}. On none of them did the price rise noticeably in the first "
              "hour. An hour after the post, {back} were below the price of the post's minute.",
        del_los="Posts re-checked: {checked}. No longer available on X: {deleted}. Down a day later: {losers} of "
                "{known} with a known price.",
        del_some="Posts re-checked: {checked}. No longer available on X: {deleted}.",
        del_none="Posts re-checked: {checked}. None has disappeared from X.",
        del_kad="Last check: {d}.", power_kad="Computed from posts up to {d}.",
        power="On the larger tokens we track (tokens: {tokens}, posts: {posts}) the price a day after their posts was "
              "on average {x} against that token's usual move. Some posts come from a search that returns only the more "
              "popular ones, so the picture is probably rosier than the truth.",
        more="More", more_links=("all calls", "who they call with", "how we measure"),
        tog_h="Who they call with",
        tog="These accounts called the same token within a short time (in brackets: shared tokens in the last {d} "
            "days). It shows who posts the same tokens at the same time, not an agreement between them.",
        method_h="How we measure",
        method=("We count only the account's first call of each token; repeats do not count.",
                "The result is the price a day after the post against the price at the post, as if you had bought on "
                "the call and sold a day later, paying the cost of buying and selling.",
                "A clean measurement means: the outcome is measured, the call did not come after the price had already "
                "run up strongly, and we did not find it only by searching for tokens that had already risen. Calls "
                "younger than 24 hours are not shown yet.",
                "The range next to the share of calls that were up shows how much of that percentage can be luck: the "
                "fewer the calls, the wider the range.",
                "Past calls are not a prediction or financial advice."),
        chart_h="First calls: the result a day later",
        chart_note="Each dot is the first call of one token: its height is the result a day later, before cost. Tap a "
                   "dot for the token and the result.",
        chart_all="The chart shows every measured first call, including those older than the last {d} days.",
        chart_del="hollow dot: the post later disappeared from X ({n})", chart_gone="post gone from X",
    ),
}


def fmt_int(x, lang):
    from ui import redak as R
    return R.num(x) if lang == "hr" else f"{int(x):,}"


def fmt_pct(x, lang, signed=False):
    """"+12 %" (Croatian: decimal comma rules of ui/redak, a real minus) / "+12%" (English); "–" for None."""
    from ui import redak as R
    if x is None:
        return R.DASH
    if lang == "hr":
        return R.pct(x, sign=signed, frac=True)
    if not round(x * 100):   # never "-0%"
        return "0%"
    return f"{x * 100:+.0f}%" if signed else f"{x * 100:.0f}%"


def fmt_range(lo, hi, lang):
    """"26–58 %" / "26–58%": the range of the share in plus, said after "otprilike" / "roughly"."""
    from ui import redak as R
    a, b = round(lo * 100), round(hi * 100)
    return f"{a}–{b}{R.NBSP}%" if lang == "hr" else f"{a}–{b}%"


def say(lang, key, wrap=None, **vals):
    """One sentence of TXT with every value escaped (wrap=None) or wrapped by `wrap` (the app marks numbers and names
    translate=no so ui/i18n looks the sentence up as one entry whatever the numbers are)."""
    wrap = wrap or esc
    return esc(TXT[lang][key]).format(**{k: wrap(v) for k, v in vals.items()})


def sentence(d, lang, wrap=None):
    """The verdict sentence: called, measured, in plus and in minus (counts only, whatever the sample)."""
    s = d["s"]
    if not d["called"]:
        return say(lang, "sent_none", wrap, d=d["days"])
    if not s["n"]:
        return say(lang, "sent0", wrap, d=d["days"], called=fmt_int(d["called"], lang))
    return say(lang, "sent", wrap, d=d["days"], called=fmt_int(d["called"], lang), n=fmt_int(s["n"], lang),
               plus=fmt_int(s["plus"], lang), minus=fmt_int(s["minus"], lang))


def _sym(sym, token):
    from ui import public
    return public._sym(sym, token)


def reasons(d, lang, wrap=None):
    """[(statistic, sentence)] of every statistic of STATS that has data, the strongest first (the first three are the
    first screen's reasons, the rest the lines of "Brojke"). The hit rate and the result without the best token need
    enough measured calls (no percentage from a handful of calls)."""
    s, out = d["s"], []
    n_ = lambda x: fmt_int(x, lang)   # noqa: E731
    if s["enough"]:
        out.append((1.0, "hit", say(lang, "hit", wrap, plus=n_(s["plus"]), n=n_(s["n"]),
                                    rng=fmt_range(s["lo"], s["hi"], lang))))
        if s["nobest"] is not None:
            flip = s["result"] > 0 and s["nobest"] <= 0
            key = "nobest_flip" if flip else "nobest_plus" if s["result"] > 0 else "nobest_minus"
            out.append((3.0 if flip else 2.0 if s["result"] > 0 else 1.6, "nobest", say(
                lang, key, wrap, r=fmt_pct(s["result"], lang, True), x=fmt_pct(s["nobest"], lang, True),
                sym=_sym(s["best"]["symbol"], s["best"]["token"]))))
    la = d.get("late")
    if la:
        sh = la["late"] / la["known"]
        key = "late_kasno" if sh >= 0.5 else ("late_rano0" if not la["late"] else "late_rano") if sh <= 0.2 else "late_mid"
        out.append((2.6 if sh >= 0.5 else 1.4 if sh <= 0.2 else 1.1, "late",
                    say(lang, key, wrap, known=n_(la["known"]), late=n_(la["late"]))))
    fa = d.get("fade")
    if fa:
        if fa["hits"]:
            txt = say(lang, "fade", wrap, n=n_(fa["n"]), hits=n_(fa["hits"]), m=n_(max(1, round(fa["med"] or 0))),
                      back=n_(fa["back"]))
        else:
            txt = say(lang, "fade0", wrap, n=n_(fa["n"]), back=n_(fa["back"]))
        out.append((2.2 if fa["back"] * 2 >= fa["n"] else 1.2, "fade", txt))
    de = d.get("deleted")
    if de:
        if de["deleted"] and de["known"]:
            txt = say(lang, "del_los", wrap, checked=n_(de["checked"]), deleted=n_(de["deleted"]),
                      losers=n_(de["losers"]), known=n_(de["known"]))
        elif de["deleted"]:
            txt = say(lang, "del_some", wrap, checked=n_(de["checked"]), deleted=n_(de["deleted"]))
        else:
            txt = say(lang, "del_none", wrap, checked=n_(de["checked"]))
        if d.get("checked_last"):   # 25.12.: "none has disappeared" is worth as much as its last check
            txt += " " + say(lang, "del_kad", wrap, d=xsvjeze.dan(d["checked_last"], lang))
        out.append((2.8 if de["deleted"] and de["losers"] * 2 > de["known"] else 1.8 if de["deleted"] else 0.5,
                    "deleted", txt))
    po = d.get("power")
    if po:
        clear = po.get("lo") is not None and po.get("hi") is not None and (po["lo"] > 0 or po["hi"] < 0)
        from ui import redak as R
        x = (R.pct(po["x24h"], 1, sign=True, frac=True) if lang == "hr" else f"{po['x24h'] * 100:+.1f}%")
        txt = say(lang, "power", wrap, tokens=n_(po["tokens"]), posts=n_(po["posts"]), x=x)
        if po.get("do"):   # 25.12.: no new posts: up to which day the ones behind the number go
            txt += " " + say(lang, "power_kad", wrap, d=xsvjeze.dan(po["do"], lang))
        out.append((1.9 if clear else 0.8, "power", txt))
    out.sort(key=lambda x: -x[0])
    return [(k, t) for _w, k, t in out]


# ---------- the public first screen and "Brojke" (ui/public.profile; the app builds its own from ui/redak) ------------

CSS = """
.fp{border:1px solid var(--line);border-radius:18px;background:var(--card,#fff);padding:18px 18px 14px;margin:14px 0 18px;min-width:0}
.fp-l{font-size:13px;color:var(--mut)}.fp-v{font-size:clamp(24px,5vw,32px);font-weight:760;letter-spacing:-.02em;line-height:1.15;margin:4px 0 8px;overflow-wrap:anywhere}
.fp-v .vd{width:11px;height:11px;margin:0 10px 3px 0}.fp-s{margin:0 0 12px;font-size:16px;line-height:1.5}
.fp-3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:0 0 12px}
.fp-3 div{border:1px solid var(--line);border-radius:14px;padding:10px 12px;min-width:0}
.fp-3 b{display:block;font-size:24px;letter-spacing:-.02em;font-weight:760;overflow-wrap:anywhere}.fp-3 span{color:var(--mut);font-size:13px}
.fp-w{font-size:13px;color:var(--mut);margin:0 0 4px}.fp-r{margin:0 0 10px;padding-left:20px;font-size:15.5px;line-height:1.5}.fp-r li{margin:4px 0}
.fp-m{font-size:14px;color:var(--mut);margin:0}.fp-m a{color:var(--acc);font-weight:600}
details.fp-more{margin:0 0 18px}details.fp-more>summary{cursor:pointer;font-weight:650;font-size:17px;padding:14px 16px;border:1px solid var(--line);
border-radius:14px;background:var(--card,#fff);list-style:none}details.fp-more>summary::-webkit-details-marker{display:none}
details.fp-more>summary::after{content:"+";float:right;color:var(--mut)}details.fp-more[open]>summary::after{content:"−"}
details.fp-more[open] details:not([open])>summary::after{content:"+"}
.fp-n{margin:8px 0 0;padding-left:20px;font-size:15.5px;line-height:1.5}.fp-n li{margin:5px 0}
.lbr{line-height:1.3}.lbr small{display:block;font-size:12.5px;color:var(--mut);font-weight:400}td.n.lbr small{white-space:nowrap}
.lbr small.m{display:none}.lbr small .vd{width:7px;height:7px;margin-right:5px}
@media(max-width:600px){.lbr small.m{display:block}}
@media(max-width:600px){.fp{padding:12px 12px 10px;margin:10px 0 14px}.fp-3 b{font-size:20px}.fp-3 div{padding:7px 10px}
.fp-3{gap:8px;margin-bottom:8px}.fp-s{font-size:15px;line-height:1.45;margin-bottom:10px}
.fp-r{font-size:14.5px;line-height:1.42;margin-bottom:8px}.fp-r li{margin:3px 0}}
"""
# anchors under "Više" open it: a link from the first screen (or from another page) lands on a visible section
JS = ("<script>(()=>{const d=document.getElementById('more');if(!d)return;const o=()=>{const h=decodeURIComponent("
      "location.hash.slice(1));if(!h)return;const t=document.getElementById(h);if(t&&(t===d||d.contains(t))){d.open=true;"
      "t.scrollIntoView()}};addEventListener('hashchange',o);o()})()</script>")


def first_screen(d, lang, links=()):
    """The public profile's first screen: label, verdict, sentence, three numbers, up to three reasons and the "Više"
    links (links: [(anchor id, text)] of the sections that exist). Returns (html, the remaining reasons)."""
    t, s = TXT[lang], d["s"]
    rs = reasons(d, lang)
    top, rest = rs[:3], rs[3:]
    tiles = [(fmt_int(d["called"], lang), t["tiles"][0]), (fmt_int(s["n"], lang), t["tiles"][1])]
    if s["n"]:
        tiles.append((fmt_int(s["plus"], lang), t["tiles"][2]))
    html = (f"<div class=fp id=follow><div class=fp-l>{esc(t['label'].format(d=d['days']))}</div>"
            f"<p class=fp-v><span class='vd {DOT[s['key']]}'></span>{esc(t['title'][s['key']])}</p>"
            f"<p class=fp-s>{sentence(d, lang)}</p>"
            "<div class=fp-3>" + "".join(f"<div><b>{esc(v)}</b><span>{esc(lab)}</span></div>" for v, lab in tiles) + "</div>"
            + (f"<p class=fp-w>{esc(t['why'])}</p><ul class=fp-r>" + "".join(f"<li data-st={k}>{x}</li>" for k, x in top)
               + "</ul>" if top else "")
            + (f"<p class=fp-m>{esc(t['more'])}: " + " · ".join(f"<a href=\"#{esc(a)}\">{esc(x)}</a>" for a, x in links)
               + "</p>" if links else "") + "</div>")
    return html, rest


def numbers_block(rest, lang):
    """"Brojke": the statistics that did not fit the first screen, one line each; "" when there are none."""
    if not rest:
        return ""
    return (f"<h2 class=s id=numbers>{esc(TXT[lang]['numbers'])}</h2><ul class=fp-n>"
            + "".join(f"<li data-st={k}>{x}</li>" for k, x in rest) + "</ul>")


def method_block(lang):
    t = TXT[lang]
    return (f"<h2 class=s id=method>{esc(t['method_h'])}</h2><ul class=how>"
            + "".join(f"<li>{esc(x)}</li>" for x in t["method"]) + "</ul>")
