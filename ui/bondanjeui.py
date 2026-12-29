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
a token that traded again after it had almost stopped is told so (our newest reading, else the page's live pair, by the
same rule), and the section disappears when the newest graduation is over SVJEZE_D days old.

Every text comes in both languages (translate=no pairs, as ui/provjeraui.app_html): no translation call. Results and
reasons with n, no threshold, no "buy", no wallet address. Nothing here raises.
"""
import os
import sqlite3
import time

BONDANJE_APP = True        # False: neither the tile nor the /market section (the token page is then as before)

BUDZET_S = 0.5             # a page view stops reading the token after this long (the tile is then absent)
CEKAJ_MS = 250             # a locked store is waited for this long, never the 10 s of the public pages' connection
TTL_S = 600                # a token's answer is kept in the process this long, the miss too
TTL_KRATKO_S = 60          # ... an answer cut short by the budget or by a locked store only this long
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
        dip="Gotovo se prestao trgovati {t} nakon bondanja, a kasnije se opet trgovao:",
        dip_live="Gotovo se prestao trgovati {t} nakon bondanja, a danas se opet trguje.",
        again="Kasnije se opet trgovao:", again_live="Danas se opet trguje.",
        last="zadnje mjerenje {d}, {x}× cijene pri bondanju.", last_="zadnje mjerenje {d}.",
        gone="Trgovanje smo zadnji put vidjeli {d}, a na zadnjem mjerenju {z} više se gotovo nije trgovao.",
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
        izvan="Bondanje smo izbrojili, ali nismo mjerili što je bilo poslije: to smo mjerili na slučajnom uzorku, {dio}.",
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
        dip="Trading had almost stopped {t} after bonding, but it traded again later:",
        dip_live="Trading had almost stopped {t} after bonding, but it is trading again today.",
        again="It traded again later:", again_live="It is trading again today.",
        last="last measured {d}, at {x}x its price at bonding.", last_="last measured {d}.",
        gone="We last saw it trading on {d}; at the last reading, {z}, there was almost no trading left.",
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
        izvan="We counted it but did not measure what happened after: we measured that on a random sample, {dio}.",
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


def _zadnje(data, blok=False):
    """The newest graduation behind the printed numbers (epoch s), or None. Never the time of the computation: that
    one stays fresh when the collection stops. blok=True: of the "lt2" block, which can be an older copy than the rest
    (ui/longtailpub._refresh keeps the last good one); the other part only when the first has no date."""
    d = data if isinstance(data, dict) else {}
    w = (d.get("lt2") or {}).get("window") if isinstance(d.get("lt2"), dict) else None
    ts = [(d.get("all") or {}).get("last_ts"), (w or {}).get("last_ts")]
    return next((t for t in (reversed(ts) if blok else ts) if isinstance(t, (int, float)) and t > 0), None)


def _otvori():
    """(read-only connection or None, is the store locked). The first read waits CEKAJ_MS at most."""
    con = _LT()._ro()
    if con is None:
        return None, False
    try:
        con.execute(f"PRAGMA busy_timeout={CEKAJ_MS}")
        con.execute("SELECT 1 FROM pools LIMIT 1").fetchone()
        return con, False
    except sqlite3.Error as e:
        con.close()
        return None, "locked" in str(e).lower() or "busy" in str(e).lower()


def _zbroj(zakljucano):
    """LT.summary(); with the store locked the copy already in memory, because summary() would wait for the store."""
    LT = _LT()
    if not zakljucano:
        return LT.summary()
    data = LT._mem["data"] if LT._mem["db"] == LT.db_path() else None
    return data, "ok" if data else "empty"


# ---------- one token -----------------------------------------------------------------------------------------------------

_MEM = {}   # (database, mint) -> (kept until (monotonic), html, what _danas needs or None, html when trading today)


def _budzet(con, kraj):
    con.set_progress_handler(lambda: 1 if time.monotonic() > kraj else 0, 2000)


def _trguje(p0, age_h, price, vol):
    """One reading by the tracker's own rule: True (trading), False (almost no price or no trading left), None (the
    reading does not say)."""
    from longtail import analyze as A
    if A.fate(p0, [(0, price, None)])[0] is not None:
        return False
    if vol is None and (price is None or age_h >= 24):
        return None
    return A.fate(p0, [(age_h, price, vol)])[0] is None


def _ocitanja(con, row):
    """{"ziv": when we last saw it trading, "zad": (time, trading?) of the newest reading that says it, "cij": (time,
    multiple of the price at bonding) of the newest price}; None for what we do not have. Hourly candles, live readings
    and the last full day candle together: a silent pool has no candles, so its live readings can reach further."""
    from longtail import analyze as A
    LT, p0, t0, pool = _LT(), row["_p0"], row["created_ts"], row["pool"]
    out = {"ziv": None, "zad": None, "cij": None}
    if not p0:
        return out
    pts = [(t0 + age * 3600, p, v) for age, p, v in (row["_pts"] if row.get("_src") == "candles" else ())]
    f0 = row["fdv0"] or p0 * 1e9
    pts += [(r[0], A.obs_price(r[1], r[3], p0, f0), r[2])
            for r in LT._q(con, "SELECT ts, price, vol_h24, fdv FROM obs WHERE pool=?", pool)]
    for (read,) in LT._q(con, "SELECT read_ts FROM life WHERE pool=? AND status='ok' AND read_ts>0", pool):
        dan = read // 86400 * 86400 - 86400
        pts += [(dan + 86400, r[0], r[1])
                for r in LT._q(con, "SELECT c, v FROM daily WHERE pool=? AND ts=?", pool, dan)]
    for ts, p, v in sorted(pts, key=lambda x: x[0]):
        z = _trguje(p0, (ts - t0) / 3600, p, v)
        if p is not None and p > 0:
            out["cij"] = (ts, round(p / p0, 3))
        if z is not None:
            out["zad"] = (ts, z)
        if z:
            out["ziv"] = ts
    if row.get("long") and row.get("event") is None:      # followed by day candles and trading to the end of them
        kraj = t0 + row["last"] * 3600
        if kraj > (out["ziv"] or 0):
            out["ziv"] = kraj
            out["zad"] = max(out["zad"] or (0, True), (kraj, True))
    return out


def _citaj(con, mint, data, now):
    """((res, row, examples) of a tracked graduation or None, was everything read in time). res is the token check's
    own dict, filled by its own functions from the database (no network part)."""
    from longtail import check as C, checkslicni as S
    kraj = time.monotonic() + BUDZET_S
    try:                             # one read transaction: a lock taken from here on cannot pass for "no such token"
        con.execute("BEGIN")
        con.execute("SELECT 1 FROM pools LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        return None, False
    _budzet(con, kraj)
    row = C._db_token(con, mint, prior=False)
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
        row["_oc"] = _ocitanja(con, row)
    else:
        res = None
    if time.monotonic() > kraj:      # an interrupted read looks like an empty one: say nothing
        print(f"bondanje {mint[:6]}: čitanje predugo, pločica izostavljena", flush=True)
        return None, False
    if not res or not res.get("fate"):
        return None, True
    # as checkslicni.block: the cut-off at this token's graduation + 7 days keeps later graduations out
    ex = S.similar_examples(con, res["launchpad"], res.get("_fdv0"), mint,
                            min(now, res["created_ts"] + TJEDAN_H * 3600), prior=False)
    na_vrijeme = time.monotonic() <= kraj
    return (res, row, ex if na_vrijeme else []), na_vrijeme


def _vratio(res, row):
    """Did the token trade again after it died by the rule: (time, multiple) of our newest reading, or None."""
    o = row["_oc"]
    if o["zad"] and o["zad"][1] and o["cij"] and o["cij"][0] == o["zad"][0] \
            and o["zad"][0] > res["created_ts"] + res["fate"]["dead_after_h"] * 3600 + 36:   # 36 s: its rounding
        return o["cij"]
    return None


def _danas(pair, t0, p0, f0, now):
    """Is the token trading today by the page's live pair (dexscreener), judged by the same rule. No pair, no price or
    no volume: not known, so False."""
    from longtail import analyze as A
    try:
        vol, p = (pair.get("volume") or {}).get("h24"), float(pair["priceUsd"])
        if vol is None or not p > 0:
            return False
        fdv = pair.get("fdv") or pair.get("marketCap")
        return _trguje(p0, (now - t0) / 3600, A.obs_price(p, float(fdv) if fdv else None, p0, f0), float(vol)) is True
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def _ishod(res, row, now, lang, danas=False):
    """([sentences of the result], may the group sentence follow). danas: the page's live pair shows it trading."""
    from longtail import check as C
    LT, t, f = _LT(), T[lang], res["fate"]
    day = LT._date(res["created_ts"], lang)
    on = t["on"].format(lp=res["launchpad"], d=day)
    out = []
    rug = res.get("rug") or {}
    if rug.get("state") == "rug":
        m = rug.get("minute")
        out.append(t["crash_"] if m is None else t["crash"].format(m=m if m >= 1 else t["less"]))
    def puta(v):
        return C._x(v, lang) if v and v <= C.PEAK_ODD_X else None   # a bad candle is no price (the check's own bound)

    def mjereno(ts):
        return [t["stale"].format(d=LT._date(ts, lang))] if ts else []
    if f["dead"]:
        kad, opet = LT._hours(f["dead_after_h"], lang), _vratio(res, row)
        if opet:
            x = puta(opet[1])
            out += [(t["again"] if out else t["dip"]).format(t=kad),
                    t["last" if x else "last_"].format(d=LT._date(opet[0], lang), x=x)]
        elif danas:
            out.append((t["again_live"] if out else t["dip_live"]).format(t=kad))
        return [on] + (out or [t["dead"].format(t=kad)]), False
    # the outcome can rest on candles that end days before our last live reading (a silent pool has none): the date is
    # the one of the last reading that shows trading, and a later one without it is told
    oc, last = row["_oc"], row.get("last") or 0
    ziv = oc["ziv"] or res["created_ts"] + last * 3600
    if oc["zad"] and not oc["zad"][1] and oc["zad"][0] > ziv:
        return [on] + out + [t["gone"].format(d=LT._date(ziv, lang), z=LT._date(oc["zad"][0], lang))], False
    if res["age_h"] >= TJEDAN_H:
        if last < TJEDAN_H - 1:          # the readings stop before the week was over
            return [on] + out + mjereno(ziv), False
        x = puta(f.get("now_x"))
        out.append(t["week"].format(x=x) if x else t["week_"])
        if f.get("alive_d"):
            out.append(t["long"].format(n=f["alive_d"]))
        return [on] + out, False
    if now - ziv > SVJEZE_H * 3600:
        return [on] + out + mjereno(ziv), False
    svjeza = oc["cij"] and now - oc["cij"][0] <= SVJEZE_H * 3600          # "now" needs a fresh price
    x = puta(oc["cij"][1]) if svjeza else None
    return ([t["ago"].format(lp=res["launchpad"], t=C._ago(res["age_h"], lang))] + out
            + [t["now"].format(x=x) if x else t["now_"]]), True


def _jezik(res, row, ex, do_ts, now, lang, danas=False):
    from longtail import checkslicni as S
    from ui.html import esc
    LT, t = _LT(), T[lang]
    lines, live = _ishod(res, row, now, lang, danas)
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


def plocica(mint, now=None, pair=None):
    """The tile of the app's token page; "" for a token that is no measured graduation, without the tracker's
    database, when the reading takes too long or on any failure. pair: the live pair the page already read, so a token
    that came back after our readings ended is not told as one that stopped."""
    if not BONDANJE_APP:
        return ""
    try:
        from longtail import check as C
        if not isinstance(mint, str) or not C.ADDR_RE.fullmatch(mint):
            return ""
        LT = _LT()
        key, now = (LT.db_path(), mint), time.time() if now is None else now
        hit = _MEM.get(key)
        if not hit or time.monotonic() >= hit[0]:
            hit = _slozi(mint, now)
            if len(_MEM) > 2000:
                _MEM.clear()
            if hit[0]:
                _MEM[key] = hit
        _do, html, pocetak, html_danas = hit
        return html_danas if pocetak and _danas(pair, *pocetak, now) else html
    except Exception as e:  # noqa: BLE001 - the page never breaks over this tile
        print(f"bondanje {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def izvan(con, mint):
    """{"d", "uz"} of a graduation outside the tracker's random sample (longtail/vlastiti.py: counted, its price not
    followed): when it bonded and the sample of that time (lt2.uzorak); None for any other token."""
    from longtail import check as C, lt2
    r = C._db_outside(con, mint)
    return {"d": r["created_ts"], "uz": lt2.uzorak(con, r["created_ts"], r["created_ts"] + 1)} if r else None


def izvan_recenice(van, lang):
    """(when it bonded, what we did not measure) of izvan(), for the app's tile and the public card. No word on the price
    today: the app's page can show one beside it."""
    from longtail import lt2
    LT, t = _LT(), T[lang]
    return (LT._tidy(t["on"].format(lp="pump.fun", d=LT._date(van["d"], lang))),
            t["izvan"].format(dio=lt2.dio(van["uz"], lang, LT._date)))


def _slozi(mint, now):
    """One _MEM entry; its first field is 0 when the answer is not to be kept."""
    con, zakljucano = _otvori()
    van = None
    try:
        data, state = _zbroj(zakljucano)
        got, cijelo = _citaj(con, mint, data, now) if con is not None else (None, not zakljucano)
        if con is not None and cijelo and not got:
            van = izvan(con, mint)
    finally:
        if con is not None:
            con.close()
    html, pocetak, html_danas = "", None, ""
    if van:
        def van_jezik(j):
            kad, sto = izvan_recenice(van, j)
            return (f"<h2 class=s>{T[j]['h']}</h2><p><b>{kad}</b></p><p>{sto}</p>"
                    f"<p class=tkv-l><a href=\"{_site()}{CHECK[j]}?token={mint}\">{T[j]['link']}</a></p>")
        html = f"<section class='tkv-p bnd' id=bondanje data-izvan><style>{CSS}</style>{_par(van_jezik('hr'), van_jezik('en'))}</section>"
    if got:
        res, row, ex = got
        do_ts = _zadnje(data) or row.get("last_ts") or row["created_ts"]

        def slika(danas):
            return (f"<section class='tkv-p bnd' id=bondanje><style>{CSS}</style>"
                    + _par(*(_jezik(res, row, ex, do_ts, now, j, danas) for j in ("hr", "en"))) + "</section>")
        html = slika(False)
        if res["fate"]["dead"] and row["_p0"] and not _vratio(res, row):
            pocetak, html_danas = (row["created_ts"], row["_p0"], row["fdv0"] or row["_p0"] * 1e9), slika(True)
    if state == "computing":         # the first computation after a deploy: the next view has the group sentence
        return 0, html, pocetak, html_danas
    return time.monotonic() + (TTL_S if cijelo else TTL_KRATKO_S), html, pocetak, html_danas


def napomena(tile=""):
    """For the "Ne pratimo" panel of a token whose tile printed (its CSS comes with the tile); "" when that tile says
    that what came after bonding was not measured either."""
    return "" if "data-izvan" in tile else _par(f"<p>{T['hr']['note']}</p>", f"<p>{T['en']['note']}</p>")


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


def recenica(x):
    """The section's one sentence (25.12.): of 100 tokens that bonded, how many still trade, and how many crash at once. None
    without a ripe day; the week is left out until it is ripe. The numbers are the ones _recenice prints."""
    from ui import zakljucci as Z
    LT = _LT()
    g = ((x.get("curve") or {}).get("groups") or {}).get("all") or {}
    c1, c7 = LT._cpd(g, 24), LT._cpd(g, TJEDAN_H)
    if not LT._ok(c1):
        return None
    par = lambda v: (_sto(v, "hr"), _sto(v, "en"))   # noqa: E731
    sh = (x.get("rugs") or {}).get("share6h") or {}
    kw = {"a": par(c1["s"])}
    hr, en = "Od 100 tokena koji stignu na običnu burzu, nakon dana se trguje još {a}", "Of 100 tokens that reach a normal " \
        "exchange, {a} still trade after a day"
    if LT._ok(c7):
        kw["b"] = par(c7["s"])
        hr, en = hr + ", a nakon tjedna oko {b}", en + " and about {b} after a week"
    hr, en = hr + ".", en + "."
    if (sh.get("n") or 0) >= LT.MIN_GROUP:
        kw["k"] = par((sh.get("rug") or 0) / sh["n"])
        hr, en = hr + " Oko {k} ih naglo propadne već u prvih 6 sati.", en + " About {k} crash within the first 6 hours."
    s = Z.S("bondanje", hr, en, **kw)
    for i, j in enumerate(("hr", "en")):
        s[j] = _oko(s[j], T[j]["less"] if any(v[i] == T[j]["less"] for v in kw.values()) else None, j)
    return s


def trziste_html(now=None):
    """The section of /market; "" without the tracker's block, without a ripe number, or when the newest graduation
    is over SVJEZE_D days old."""
    if not BONDANJE_APP:
        return ""
    try:
        LT = _LT()
        now = time.time() if now is None else now
        con, zakljucano = _otvori()
        if con is not None:
            con.close()
        data, _state = _zbroj(zakljucano)
        x = LT._x(data) if data else None
        do_ts = _zadnje(data, blok=True)          # every sentence here comes from that block
        if not x or not do_ts or now - do_ts > SVJEZE_D * 86400:
            return ""
        out = []
        for lang in ("hr", "en"):
            t, lines = T[lang], _recenice(x, lang)
            if not lines:
                return ""
            out.append("".join(f"<p>{s}</p>" for s in lines)
                       + f"<p class=bnd-m>{t['rule']} {LT._tidy(t['foot'].format(d=LT._date(do_ts, lang)))}</p>"
                         f"<p><a href=\"{_site()}{PUB[lang]}\">{t['m_link']}</a></p>" + LT.credit(lang))
        from ui import zakljucci as Z
        h2 = _par(*(f"<h2 data-sec=\"\">{T[j]['m_h']}</h2>" for j in ("hr", "en")))
        s = recenica(x)
        return f"<section class=bnd id=nakon-bondanja><style>{CSS}</style>{h2}{Z.blok(s, _par(*out)) if s else _par(*out)}</section>"
    except Exception as e:  # noqa: BLE001 - the page never breaks over this section
        print(f"bondanje /market: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
