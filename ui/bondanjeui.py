"""ui/bondanjeui.py: what happened after bonding, inside the app (22.12.2026; vlasnik: "ukomponiraj korisne podatke u
samu aplikaciju").

    plocica(mint)     the tile "Bondanje" on /token/<mint> for every graduation the tracker measured, also for a token
                      the app does not follow; "" for any other token
    napomena()        one line for the "Ne pratimo" panel of a token whose tile printed
    trziste_html()    the section "Što se dogodi nakon bondanja" on /market (Launchpadi); "" without the tracker's data

One rule, never a second formula: the token's outcome and its group come from the token check's own functions
(longtail/check._db_token, _fill_fate, _cohort_fill, _rug; never check.check(), which goes to the network), the similar
tokens from longtail/checkslicni, the totals from ui/longtailpub.summary(). Database only, read-only, nothing is
written. The collection can stop, so both blocks print the day their data reach, an old reading is never called "now",
and the section disappears when the newest graduation is over SVJEZE_D days old.

Every text comes in both languages (translate=no pairs, as ui/provjeraui.app_html): no translation call. Results and
reasons with n, no threshold, no "buy", no wallet address. Nothing here raises.
"""
import os
import time

BONDANJE_APP = True        # False: neither the tile nor the /market section (the token page is then as before)

BUDZET_S = 0.5             # a page view stops reading the token after this long (the tile is then absent)
TTL_S = 600                # a token's answer is kept in the process this long, the miss too
SVJEZE_H = 24              # an older last reading is told with its date, never as "now"
SVJEZE_D = 30              # the /market section needs a graduation this fresh
TJEDAN_H = 168

CSS = (".bnd-en{display:none}html[lang=en] .bnd-en{display:block}html[lang=en] .bnd-hr{display:none}"
       ".bnd-m{color:var(--mut);font-size:13.5px}.bnd details{margin-top:10px}"
       ".bnd summary{cursor:pointer;font-weight:600;padding:6px 0}")
CHECK = {"en": "/graduation-survival/check", "hr": "/hr/provjera-bondanja"}          # ui/ltcheck.PATHS
PUB = {"en": "/graduation-survival", "hr": "/hr/prezivljavanje-nakon-bondanja"}      # ui/longtailpub.PUB

T = {
    "hr": dict(
        h="Bondanje",
        ago="Bondao na {lp} prije {t}.", on="Bondao na {lp} {d}.",
        now="Još se trguje, sada {x}× cijene pri bondanju.", now_="Još se trguje.",
        dead="Prestao se trgovati {t} nakon bondanja.",
        crash="Naglo se srušio {m} min nakon bondanja.", crash_="Naglo se srušio u prvih 6 sati nakon bondanja.",
        stale="Zadnje mjerenje {d}: tada se još trgovao.",
        week="Nakon 7 dana još se trgovao, uz {x}× cijene pri bondanju.", week_="Nakon 7 dana još se trgovao.",
        long="Trgovao se i {n} dana nakon bondanja.",
        cond="Od tokena koji su ovoliko dugo preživjeli, {k} od 100 trgovalo se i nakon tjedan dana (n = {n} praćenih "
             "do tada).",
        sim="Slični raniji tokeni",
        foot="Podaci do {d}. Povijesno mjerenje, nije financijski savjet.",
        link="Cijela provjera bondanja →",
        note="Mjerili smo samo što je bilo nakon bondanja.",
        rule="Da se token prestao trgovati kažemo kad mu cijena ili promet gotovo nestanu; neki se kasnije vrate.",
        m_h="Što se dogodi nakon bondanja",
        m_both="Od 100 tokena koji su bondali, nakon dana ih se trguje {a} (n = {na}), a nakon tjedna oko {b} "
               "(n = {nb}).",
        m_day="Od 100 tokena koji su bondali, nakon dana ih se trguje {a} (n = {na}).",
        m_rug="Oko {a} od 100 naglo propadne u prvih 6 sati (n = {n}).",
        m_half="Pola takvih padova dođe unutar {m} min od bondanja.",
        m_cond="I tko preživi prvi dan, rijetko preživi tjedan: oko {k} od 100.",
        m_link="Preživljavanje nakon bondanja, cijeli pregled →",
        less="manje od 1"),
    "en": dict(
        h="Bonding",
        ago="Bonded on {lp} {t} ago.", on="Bonded on {lp} on {d}.",
        now="Still trading, now {x}x its price at bonding.", now_="Still trading.",
        dead="Trading stopped {t} after bonding.",
        crash="It crashed suddenly {m} min after bonding.",
        crash_="It crashed suddenly in the first 6 hours after bonding.",
        stale="Last measured {d}: it was still trading then.",
        week="After 7 days it was still trading, at {x}x its price at bonding.",
        week_="After 7 days it was still trading.",
        long="It was still trading {n} days after bonding.",
        cond="Of tokens that lasted this long, {k} of 100 were still trading after a week (n = {n} followed until "
             "then).",
        sim="Similar earlier tokens",
        foot="Data to {d}. Past measurement, not financial advice.",
        link="The full bonding check →",
        note="We only measured what happened after it bonded.",
        rule="We say trading stopped when a token's price or its trading had almost gone; some come back later.",
        m_h="What happens after bonding",
        m_both="Of 100 tokens that bonded, {a} still trade after a day (n = {na}) and about {b} after a week "
               "(n = {nb}).",
        m_day="Of 100 tokens that bonded, {a} still trade after a day (n = {na}).",
        m_rug="About {a} of 100 crash suddenly in the first 6 hours (n = {n}).",
        m_half="Half of those crashes come within {m} min of bonding.",
        m_cond="Even those that last a day rarely last a week: about {k} of 100.",
        m_link="Survival after bonding, the full overview →",
        less="less than 1"),
}


def _LT():
    from ui import longtailpub
    return longtailpub


def _site():
    return os.environ.get("SITE_URL", "").strip().rstrip("/")


def _par(hr, en):
    """The two languages of one block; the page language shows one (CSS)."""
    return (f"<div class=bnd-hr lang=hr translate=no>{hr}</div><div class=bnd-en lang=en translate=no>{en}</div>")


def _sto(v, lang):
    """A share as "N" of 100; a small one says "less than 1", never 0 (ui/longtailpub._of100)."""
    return _LT()._of100(v, lang)


def _oko(s, k, lang):
    """The sentence without "about" in front of "less than 1"."""
    less, w = T[lang]["less"], "oko " if lang == "hr" else "about "
    return s.replace(w + less, less).replace(w.capitalize() + less, less.capitalize()) if k == less else s


def _zadnje(data):
    """The newest graduation in the tracker's data (epoch s), or None. Never the time of the computation: that one
    stays fresh when the collection stops."""
    d = data if isinstance(data, dict) else {}
    w = (d.get("lt2") or {}).get("window") if isinstance(d.get("lt2"), dict) else None
    ts = [(d.get("all") or {}).get("last_ts"), (w or {}).get("last_ts")]
    return max((t for t in ts if isinstance(t, (int, float)) and t > 0), default=None)


# ---------- one token -----------------------------------------------------------------------------------------------------

_MEM = {}   # (database, mint) -> (monotonic time, html)


def _budzet(con, kraj):
    con.set_progress_handler(lambda: 1 if time.monotonic() > kraj else 0, 2000)


def _citaj(mint, data, now):
    """(res, row, examples) of a tracked graduation, or None. res is the token check's own dict, filled by its own
    functions from the database (no network part)."""
    from longtail import check as C, checkslicni as S
    LT = _LT()
    con = LT._ro()
    if con is None:
        return None
    kraj = time.monotonic() + BUDZET_S
    try:
        _budzet(con, kraj)
        row = C._db_token(con, mint)
        if row and row.get("launchpad") and row.get("created_ts"):
            res = C._blank(now)
            res.update(state="graduated", mint=mint, pool=row["pool"], launchpad=row["launchpad"],
                       created_ts=row["created_ts"], in_sample=True,
                       age_h=max(0.0, (now - row["created_ts"]) / 3600))
            C._fill_fate(res, row["_p0"], row["_pts"], row["fdv0"] or (row["_p0"] or 0) * 1e9, row=row)
            top5, _liq = C._db_extra(con, row["pool"])
            d = data or {}
            C._cohort_fill(res, top5, d)
            C._rug(res, row, d.get("lt2"))
        else:
            res = None
        if time.monotonic() > kraj:      # an interrupted read looks like an empty one: say nothing
            print(f"bondanje {mint[:6]}: čitanje predugo, pločica izostavljena", flush=True)
            return None
        if not res or not res.get("fate"):
            return None
        # as checkslicni.block: the cut-off at this token's graduation + 7 days keeps later graduations out
        ex = S.similar_examples(con, res["launchpad"], res.get("_fdv0"), mint,
                                min(now, res["created_ts"] + TJEDAN_H * 3600))
        return res, row, ([] if time.monotonic() > kraj else ex)
    finally:
        con.close()


def _ishod(res, row, now, lang):
    """([sentences of the result], may the group sentence follow)."""
    from longtail import check as C
    LT, t, f = _LT(), T[lang], res["fate"]
    day = LT._date(res["created_ts"], lang)
    on = t["on"].format(lp=res["launchpad"], d=day)
    out = []
    rug = res.get("rug") or {}
    if rug.get("state") == "rug":
        m = rug.get("minute")
        out.append(t["crash_"] if m is None else t["crash"].format(m=m if m >= 1 else t["less"]))
    if f["dead"]:
        return [on] + (out or [t["dead"].format(t=LT._hours(f["dead_after_h"], lang))]), False
    x = f.get("now_x")
    x = C._x(x, lang) if x and x <= C.PEAK_ODD_X else None      # a bad candle is no price (the check's own bound)
    last_ts, last = row.get("last_ts"), row.get("last") or 0
    if res["age_h"] >= TJEDAN_H:
        if last < TJEDAN_H - 1:          # the readings stop before the week was over
            return [on] + out + ([t["stale"].format(d=LT._date(last_ts, lang))] if last_ts else []), False
        out.append(t["week"].format(x=x) if x else t["week_"])
        if f.get("alive_d"):
            out.append(t["long"].format(n=f["alive_d"]))
        return [on] + out, False
    if not last_ts or now - last_ts > SVJEZE_H * 3600:
        return [on] + out + ([t["stale"].format(d=LT._date(last_ts, lang))] if last_ts else []), False
    return ([t["ago"].format(lp=res["launchpad"], t=C._ago(res["age_h"], lang))] + out
            + [t["now"].format(x=x) if x else t["now_"]]), True


def _jezik(res, row, ex, do_ts, now, lang):
    from longtail import checkslicni as S
    from ui.html import esc
    LT, t = _LT(), T[lang]
    lines, live = _ishod(res, row, now, lang)
    why = []
    c = next((c for c in res.get("cond") or [] if c["to_h"] == TJEDAN_H), None) if live else None
    if c:
        why.append(t["cond"].format(k=_sto(c["share"], lang), n=LT._num(c["n"], lang)))
    fb = res.get("first_buyers")
    if fb:                               # the reason of the card this tile replaces (ui/tokenstranica.graduation_html)
        from ui.tokenstranica import GRAD_T
        hi = fb["pct"] >= 0.5
        why.append(GRAD_T[lang]["top5_hi" if hi else "top5_lo"].format(
            s=LT._pct(fb["share"], lang), p=LT._pct(fb["pct"] if hi else 1 - fb["pct"], lang)))
    out = [f"<h2 class=s>{t['h']}</h2><p><b>{esc(LT._tidy(' '.join(lines)))}</b></p>"]
    out += [f"<p>{esc(w)}</p>" for w in why]
    sim = S.html(ex, lang)
    if sim:
        out.append(f"<details><summary>{t['sim']}</summary>{sim}</details>")
    out.append(f"<p class=bnd-m>{t['rule']} {LT._tidy(t['foot'].format(d=LT._date(do_ts, lang)))}</p>"
               f"<p class=tkv-l><a href=\"{_site()}{CHECK[lang]}?token={res['mint']}\">{t['link']}</a></p>"
               + LT.credit(lang))
    return "".join(out)


def plocica(mint, now=None):
    """The tile of the app's token page; "" for a token that is no measured graduation, without the tracker's
    database, when the reading takes too long or on any failure."""
    if not BONDANJE_APP:
        return ""
    try:
        from longtail import check as C
        if not isinstance(mint, str) or not C.ADDR_RE.fullmatch(mint):
            return ""
        LT = _LT()
        key, t0 = (LT.db_path(), mint), time.monotonic()
        hit = _MEM.get(key)
        if hit and t0 - hit[0] < TTL_S:
            return hit[1]
        now = time.time() if now is None else now
        data, state = LT.summary()
        got = _citaj(mint, data, now)
        html = ""
        if got:
            res, row, ex = got
            do_ts = _zadnje(data) or row.get("last_ts") or row["created_ts"]
            html = (f"<section class='tkv-p bnd' id=bondanje><style>{CSS}</style>"
                    + _par(*(_jezik(res, row, ex, do_ts, now, j) for j in ("hr", "en"))) + "</section>")
        if len(_MEM) > 2000:
            _MEM.clear()
        if state != "computing":         # the first computation after a deploy: the next view has the group sentence
            _MEM[key] = (t0, html)
        return html
    except Exception as e:  # noqa: BLE001 - the page never breaks over this tile
        print(f"bondanje {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def napomena():
    """For the "Ne pratimo" panel of a token whose tile printed (its CSS comes with the tile)."""
    return _par(f"<p>{T['hr']['note']}</p>", f"<p>{T['en']['note']}</p>")


# ---------- all graduations (/market) ----------------------------------------------------------------------------------------

def _recenice(x, lang):
    """The sentences of the section from the tracker's block; a value that is not ripe leaves its sentence out."""
    LT, t, out = _LT(), T[lang], []
    g = ((x.get("curve") or {}).get("groups") or {}).get("all") or {}
    c1, c7 = LT._cpd(g, 24), LT._cpd(g, TJEDAN_H)
    d1, d7 = LT._ok(c1), LT._ok(c7)
    if d1:
        a, b = _sto(c1["s"], lang), _sto(c7["s"], lang) if d7 else None
        s = t["m_both" if d7 else "m_day"].format(a=a, na=LT._num(c1["old"], lang), b=b,
                                                 nb=LT._num(c7["old"], lang) if d7 else "")
        out.append(_oko(s, b, lang))
    sh = (x.get("rugs") or {}).get("share6h") or {}
    if (sh.get("n") or 0) >= LT.MIN_GROUP:
        k = _sto((sh.get("rug") or 0) / sh["n"], lang)
        out.append(_oko(t["m_rug"].format(a=k, n=LT._num(sh["n"], lang)), k, lang))
        rm = (x.get("deaths") or {}).get("rug_minutes") or {}
        if (rm.get("total") or 0) >= LT.MIN_GROUP and rm.get("median_min") is not None:
            m = int(round(rm["median_min"]))
            out.append(t["m_half"].format(m=m if m >= 1 else t["less"]))
    if d1 and d7 and c1["s"] > 0:
        k = _sto(min(1.0, c7["s"] / c1["s"]), lang)
        out.append(_oko(t["m_cond"].format(k=k), k, lang))
    return out


def trziste_html(now=None):
    """The section of /market; "" without the tracker's block, without a ripe number, or when the newest graduation
    is over SVJEZE_D days old."""
    if not BONDANJE_APP:
        return ""
    try:
        LT = _LT()
        now = time.time() if now is None else now
        data, _state = LT.summary()
        x = LT._x(data) if data else None
        do_ts = _zadnje(data)
        if not x or not do_ts or now - do_ts > SVJEZE_D * 86400:
            return ""
        out = []
        for lang in ("hr", "en"):
            t, lines = T[lang], _recenice(x, lang)
            if not lines:
                return ""
            out.append(f"<h2 data-sec=\"\">{t['m_h']}</h2>" + "".join(f"<p>{s}</p>" for s in lines)
                       + f"<p class=bnd-m>{t['rule']} {LT._tidy(t['foot'].format(d=LT._date(do_ts, lang)))}</p>"
                         f"<p><a href=\"{_site()}{PUB[lang]}\">{t['m_link']}</a></p>" + LT.credit(lang))
        return f"<section class=bnd id=nakon-bondanja><style>{CSS}</style>{_par(*out)}</section>"
    except Exception as e:  # noqa: BLE001 - the page never breaks over this section
        print(f"bondanje /market: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
