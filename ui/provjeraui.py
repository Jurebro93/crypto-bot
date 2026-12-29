"""ui/provjeraui.py: "How this token started" on the token page (feature `provjera`, 21.12.2026).

Not the rug check (ui/provjeri.py, ui/provjeraruga.py) and not the token check of the tracker (ui/ltcheck.py): this
is the block and the tile that say what we measured about the START of a graduated token, from prijekupnje/:
the creator wallet's earlier graduations and the earlier record of the first buyers after graduation.

    javno_on()               the owner's switch for the public coin page: env PROVJERA_JAVNO = "1" (default OFF; with
                             it off every public page is byte for byte as before)
    javno_html(mint, lang)   the block inside "More" of a public coin page ("" when off or without data)
    plocica(mint, lang)      the public tile, with a link to the block ("" when off, without data or without a line)
    app_html(mint)           the tile of the app's token page, both languages (translate=no pairs: no translation
                             call), with one link to the token check; "" with config "app" false or without data
    novcanik_redak(wallet)   the row "among the first buyers after bonding" of the app's wallet page (both languages)
    nota_poziva(lang)        the chart note sentence for call results on the markers

Rules (PRAVILA of the feature): counts and dates only, never a wallet address (not shortened either), no threshold,
no weight, no formula, no "buy"; a part without data prints nothing; "Not financial advice" in the block. A public
page reads only the row the job stored (one keyed read, cached); the app may compute a token without a row on view,
inside a small time budget, and writes nothing. All texts of the feature live in this file.
"""
import os
import time

from prijekupnje import izracun, spremi

SWITCH = "PROVJERA_JAVNO"
ID = "pocetak"
CSS = (".pkp-en{display:none}html[lang=en] .pkp-en{display:block}html[lang=en] .pkp-hr{display:none}"
       ".pkp-app p.pkp-m,.pkp p.pkp-m{color:var(--mut);font-size:13.5px}.pkp p.pkp-t{font-weight:700;margin-top:14px}"
       ".pkp-app p.pkp-t{font-weight:700;margin-top:12px}")
CHECK = {"en": "/graduation-survival/check", "hr": "/hr/provjera-bondanja"}     # ui/ltcheck.PATHS (frozen cluster)
METHOD = {"en": "/graduation-survival", "hr": "/hr/prezivljavanje-nakon-bondanja"}   # ui/longtailpub.PUB

T = {
    "en": dict(
        h="How this token started",
        sub="What we measured about the start of this token. Graduation is the moment a token leaves the launchpad "
            "and starts trading freely. Measured data, not financial advice.",
        cr_h="Who launched it",
        cr_n="Earlier graduations from the creator wallet in our data: {n} ({d1} to {d2}).",
        cr_n1="Earlier graduations from the creator wallet in our data: {n} ({d1}).",
        cr_24="Died within a day: {d} of {o}. Usual for graduations of the same months: about {e} of {o}.",
        cr_7="Still alive after 7 days: {a} of {o7}.",
        cr_part="Read in full: {r} of {n}.",
        cr_0="No earlier graduation from this creator wallet in our data. We did not see every graduation, and a new "
             "wallet for each token is common.",
        cr_note="We count only graduations we tracked (since 20 March 2025), and we did not see every one. Tokens "
                "that never left the launchpad are not counted. Earlier tokens are shown as known today.",
        cr_izvan="Outside our random sample, so we do not follow their price: {k}.",      # 28.12. (longtail/vlastiti.py)
        cr_read=" Creator wallet as read on {d}.",
        fb_h="First buyers after graduation",
        fb_k="First buyers we counted: {k}.",
        fb_time=" All bought within {s} s of graduation.",
        fb_time0=" All bought in the same second as graduation.",
        fb_time_m=" All bought within {m} min of graduation.",
        fb_rec="Also among the first buyers of earlier tokens in our data: {j} of {k}. Earlier tokens per wallet: "
               "{ab}. Different earlier tokens in total: {n}{od}.",
        fb_ab="from {a} to {b}",
        fb_od=" (period: {d1} to this token's graduation)",
        fb_out="Died in their first week: {d}. At least doubled in price during that week: {x}. At the rate of all "
               "tokens we measured in the same period ({N} of them) it would be about {De} and about {Xe}.",
        fb_none="None of them appears among the first buyers of earlier tokens in our data. We did not read the first "
                "buyers of every token.",
        fb_note="These are the first buyers after graduation, not long-term holders; service addresses are left out. "
                "The numbers say what happened to those tokens, not what the wallets earned. An earlier token counts "
                "only if its first week had ended before this token graduated.",
        fb_uz=" Of the tokens that graduated {kad} only a random sample is in this record.",
        asof="Graduation data as of {d}.", method="How we measure graduations →",
        tile_cr="Creator, earlier tokens: {d} of {o} died within a day (usual for those months: about {e} of {o})",
        tile_cr_n="Creator: earlier graduations in our data: {n}",
        tile_fb="First buyers seen before among first buyers: {j} of {k}",
        tile_more="What we measured →",
        part="how it started",
        note_calls="Next to the earliest call of each account shown here: how much the price changed 1 hour and 24 "
                   "hours after the post, before trading costs. What happened after it, not why.",
        link="See the wallets in the token check →",
        nov_h="Among the first buyers after bonding",
        nov="in {n} tokens ({d1} to {d2}): in their first week {x} at least doubled and {d} died. Of all tokens we "
            "measured in that period (n = {N}) {bx} of 100 doubled and {bd} of 100 died. These are token outcomes, not "
            "the wallet's profit. Past measurement, not financial advice."),
    "hr": dict(
        h="Kako je token počeo",
        sub="Što smo izmjerili o početku ovog tokena. Bondanje je trenutak kad token napusti launchpad i počne se "
            "slobodno trgovati. Izmjereni podaci, ne financijski savjet.",
        cr_h="Tko ga je lansirao",
        cr_n="Ranija bondanja s novčanika kreatora u našim podacima: {n} (od {d1} do {d2}).",
        cr_n1="Ranija bondanja s novčanika kreatora u našim podacima: {n} ({d1}).",
        cr_24="Umrlo unutar jednog dana: {d} od {o}. Uobičajeno za bondanja istih mjeseci: oko {e} od {o}.",
        cr_7="Živo nakon 7 dana: {a} od {o7}.",
        cr_part="Potpuno očitano: {r} od {n}.",
        cr_0="U našim podacima nema ranijeg bondanja s ovog novčanika kreatora. Nismo vidjeli svako bondanje, a novi "
             "novčanik za svaki token je uobičajen.",
        cr_note="Brojimo samo bondanja koja smo pratili (od 20. ožujka 2025.), a nismo vidjeli svako. Tokeni koji "
                "nisu napustili launchpad nisu ubrojeni. Raniji tokeni prikazani su kako ih znamo danas.",
        cr_izvan="Izvan našeg slučajnog uzorka, pa im cijenu ne pratimo: {k}.",
        cr_read=" Novčanik kreatora očitan {d}",          # a Croatian date ends with its own full stop
        fb_h="Prvi kupci nakon bondanja",
        fb_k="Prvi kupci koje smo brojili: {k}.",
        fb_time=" Svi su kupili unutar {s} s od bondanja.",
        fb_time0=" Svi su kupili u istoj sekundi kad je token bondao.",
        fb_time_m=" Svi su kupili unutar {m} min od bondanja.",
        fb_rec="I ranije među prvim kupcima u našim podacima: {j} od {k}. Raniji tokeni po novčaniku: {ab}. Ukupno "
               "različitih ranijih tokena: {n}{od}.",
        fb_ab="od {a} do {b}",
        fb_od=" (razdoblje: od {d1} do bondanja ovog tokena)",
        fb_out="Umrlo u prvom tjednu: {d}. Barem se udvostručilo u tom tjednu: {x}. Po stopi svih tokena "
               "izmjerenih u istom razdoblju (njih {N}) bilo bi oko {De} i oko {Xe}.",
        fb_none="Nijedan od njih nije među prvim kupcima ranijih tokena u našim podacima. Nismo očitali prve kupce "
                "svakog tokena.",
        fb_note="To su prvi kupci nakon bondanja, ne dugoročni holderi; servisne adrese su izostavljene. Brojevi "
                "govore što se dogodilo s tim tokenima, ne koliko su novčanici zaradili. Raniji token se broji samo "
                "ako mu je prvi tjedan završio prije bondanja ovog tokena.",
        fb_uz=" Od tokena koji su bondali {kad} u toj je povijesti samo slučajan uzorak.",
        asof="Podaci o bondanju na dan {d}", method="Kako mjerimo bondanja →",
        tile_cr="Kreator, raniji tokeni: umrlo unutar dana {d} od {o} (uobičajeno za te mjesece: oko {e} od {o})",
        tile_cr_n="Kreator: ranija bondanja u našim podacima: {n}",
        tile_fb="Prvi kupci koje smo već vidjeli među prvim kupcima: {j} od {k}",
        tile_more="Što smo izmjerili →",
        part="početak tokena",
        note_calls="Uz najraniji ovdje prikazani poziv svakog računa: koliko se cijena promijenila 1 sat i 24 sata "
                   "nakon objave, prije troškova trgovanja. Što se dogodilo nakon objave, ne zašto.",
        link="Pogledaj novčanike u provjeri tokena →",
        nov_h="Među prvim kupcima nakon bondanja",
        nov="u {n} tokena (od {d1} do {d2}): u prvom tjednu {x} ih se barem udvostručilo, a {d} ih je umrlo. Od svih "
            "tokena izmjerenih u tom razdoblju (n = {N}) udvostručilo se {bx} od 100, a umrlo {bd} od 100. To su ishodi "
            "tokena, ne zarada novčanika. Povijesno mjerenje, nije financijski savjet."),
}


def javno_on():
    """The owner's switch for the public coin page: on only when PROVJERA_JAVNO is exactly "1"."""
    return os.environ.get(SWITCH, "") == "1"


def nota_poziva(lang):
    return T["en" if lang == "en" else "hr"]["note_calls"]


def _LT():
    from ui import longtailpub
    return longtailpub


def _n(x, lang):
    return _LT()._num(x, lang)


def _d(ts, lang):
    return _LT()._date(ts, lang)


# ---------- the sentences -----------------------------------------------------------------------------------------------

# one rule for the page and for the owner's list (run_prijekupnje.py popis): prijekupnje/izracun.py
_usporedba_cr = izracun.usporedba_cr
_usporedba_fb = izracun.usporedba_fb


def kreator_recenice(cr, lang, nula=True):
    """([sentences], note) of the creator part; ([], "") without the part. nula: also the "no earlier graduation"
    sentence (the block only, never a tile)."""
    if not cr:
        return [], ""
    t = T[lang]
    out = []
    n, izvan = int(cr.get("n") or 0), int(cr.get("izvan") or 0)
    if n <= 0:
        if not nula:
            return [], ""
        out.append(t["cr_0"])
    else:
        d1, d2 = cr.get("first_ts"), cr.get("last_ts")
        if d1 and d2 and _d(d1, lang) != _d(d2, lang):
            out.append(t["cr_n"].format(n=_n(n, lang), d1=_d(d1, lang), d2=_d(d2, lang)))
        elif d1 or d2:
            out.append(t["cr_n1"].format(n=_n(n, lang), d1=_d(d1 or d2, lang)))
        else:
            out.append(t["cr_n1"].format(n=_n(n, lang), d1="").replace(" ()", ""))
        if izvan:       # counted, not followed: they are never read, so they are not missing below either
            out.append(t["cr_izvan"].format(k=_n(izvan, lang)))
        if _usporedba_cr(cr):
            out.append(t["cr_24"].format(d=_n(cr["died_24h"], lang), o=_n(cr["old_24h"], lang),
                                         e=_n(cr["expected_died_24h"], lang)))
        if cr.get("old_7d", 0) >= izracun.MIN_USPOREDBA:
            out.append(t["cr_7"].format(a=_n(cr["alive_7d"], lang), o7=_n(cr["old_7d"], lang)))
        if cr.get("citano") is not None and cr["citano"] != n - izvan:
            out.append(t["cr_part"].format(r=_n(cr["citano"], lang), n=_n(n - izvan, lang)))
    note = t["cr_note"] + (t["cr_read"].format(d=_d(cr["read_ts"], lang)) if cr.get("read_ts") else "")
    if izvan:
        note = note.replace("we tracked", "we found").replace("koja smo pratili", "koja smo našli")
    return out, note


def _uz(r, lang):
    """The sentence of a record in which only a random sample of the tokens of some time is (28.12., longtail/lt2.uzorak), or ""."""
    from longtail import lt2
    return T[lang]["fb_uz"].format(kad=lt2.kada(r["uz"], lang, _d)) if r.get("uz") else ""


def kupci_recenice(fb, lang, nula=True):
    """([sentences], note) of the first-buyer part; ([], "") without it. nula: also the "none of them" sentence."""
    if not fb or not fb.get("k"):
        return [], ""
    t = T[lang]
    k, s = int(fb["k"]), fb.get("span_s")
    first = t["fb_k"].format(k=_n(k, lang))
    # 21.12. (review): no timing sentence without a measured time (None: the buys are recorded before the pool's
    # own time) and none for a single counted buyer (one buyer is not "all")
    if s is None or k < 2:
        pass
    elif s <= 0:
        first += t["fb_time0"]
    elif s < 60:
        first += t["fb_time"].format(s=s)
    elif s <= 3600:
        first += t["fb_time_m"].format(m=-(-s // 60))
    out = [first]
    j = int(fb.get("j") or 0)
    if j >= 1:
        a, b = fb.get("n_min") or 0, fb.get("n_max") or 0
        ab = _n(a, lang) if a == b else t["fb_ab"].format(a=_n(a, lang), b=_n(b, lang))
        od = t["fb_od"].format(d1=_d(fb["t0"], lang)) if fb.get("t0") else ""    # the part's period, named once
        out.append(t["fb_rec"].format(j=_n(j, lang), k=_n(k, lang), ab=ab, n=_n(fb.get("n_tok") or 0, lang), od=od))
        if _usporedba_fb(fb):
            out.append(t["fb_out"].format(d=_n(fb["n_dead"], lang), x=_n(fb["n_x2"], lang), N=_n(fb["base_n"], lang),
                                          De=_n(fb["exp_dead"], lang), Xe=_n(fb["exp_x2"], lang)))
    elif nula:
        out.append(t["fb_none"])
    return out, t["fb_note"] + _uz(fb, lang)


def plocica_recenice(javno, lang):
    """The short lines of a tile: at most one about the creator and one about the first buyers; [] = no tile."""
    t = T[lang]
    cr, fb = (javno or {}).get("cr"), (javno or {}).get("fb")
    out = []
    if cr and int(cr.get("n") or 0) >= 1:
        if _usporedba_cr(cr):
            out.append(t["tile_cr"].format(d=_n(cr["died_24h"], lang), o=_n(cr["old_24h"], lang),
                                           e=_n(cr["expected_died_24h"], lang)))
        else:
            out.append(t["tile_cr_n"].format(n=_n(cr["n"], lang)))
    if fb and int(fb.get("j") or 0) >= 1:
        out.append(t["tile_fb"].format(j=_n(fb["j"], lang), k=_n(fb["k"], lang)))
    return out


# ---------- the public block and tile -------------------------------------------------------------------------------------

def blok_html(javno, ts, lang):
    """The block from a stored answer ("" when neither part has data). Plain paragraphs, no table, no address."""
    lang = "en" if lang == "en" else "hr"
    t = T[lang]
    cr, cr_note = kreator_recenice((javno or {}).get("cr"), lang)
    fb, fb_note = kupci_recenice((javno or {}).get("fb"), lang)
    if not cr and not fb:
        return ""
    out = [f"<h2 class=s id={ID}>{t['h']}</h2><div class='tpo pkp'><style>{CSS}</style><p>{t['sub']}</p>"]
    for head, lines, note in ((t["cr_h"], cr, cr_note), (t["fb_h"], fb, fb_note)):
        if lines:
            out.append(f"<p class=pkp-t>{head}</p>" + "".join(f"<p>{x}</p>" for x in lines)
                       + f"<p class=pkp-m>{note}</p>")
    out.append(f"<p class=pkp-m>{t['asof'].format(d=_d(ts, lang)) + ' ' if ts else ''}"
               f"<a href={METHOD[lang]}>{t['method']}</a></p></div>")
    return "".join(out)


def _red(mint):
    """The stored answer of a token when it may be shown (state ok, this version), else None."""
    row = spremi.citaj(mint)
    return row if row and row.get("stanje") == izracun.OK else None


def javno_html(mint, lang):
    """The block of a public coin page: "" with the switch off, without a stored row or without data."""
    if not javno_on():
        return ""
    try:
        row = _red(mint)
        return blok_html(row["javno"], row.get("ts"), lang) if row else ""
    except Exception as e:  # noqa: BLE001 - the page never breaks over this block
        print(f"provjera {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def plocica(mint, lang):
    """The public tile: "" with the switch off, when the page has no block, or when no short line can be said."""
    if not javno_on():
        return ""
    try:
        lang = "en" if lang == "en" else "hr"
        row = _red(mint)
        if not row or not blok_html(row["javno"], row.get("ts"), lang):
            return ""
        lines = plocica_recenice(row["javno"], lang)
        if not lines:
            return ""
        t = T[lang]
        return (f"<section class=tkv-p id={ID}-p><h2 data-sec=\"\" class=s>{t['h']}</h2>" + "".join(f"<p>{x}</p>" for x in lines)
                + f"<p class=tkv-l><a href=#{ID}>{t['tile_more']}</a></p></section>")
    except Exception as e:  # noqa: BLE001
        print(f"provjera {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def prva():
    """True when the tile goes first instead of last (config "plocica_prva")."""
    return spremi.config()["plocica_prva"]


# ---------- the app tile --------------------------------------------------------------------------------------------------

APP_TTL_S = 600
_APP = {}   # mint -> (monotonic time, (javno, ts) or None)


def _svjeze(mint):
    """(javno, ts) of a token computed now for the app (read-only, inside izracun.WEB_BUDZET_S), or None: no
    graduation pool, another pool rule, nothing to say, the budget ran out or any failure. Kept APP_TTL_S in the
    process, the miss too. The web process writes nothing."""
    t = time.monotonic()
    hit = _APP.get(mint)
    if hit and t - hit[0] < APP_TTL_S:
        return hit[1]
    val = None
    cons = []
    try:
        lcon, fcon = izracun.otvori()
        cons = [lcon, fcon]
        if lcon is not None:
            pcon = spremi.ro()
            cons.append(pcon)
            res = izracun.za_mint(mint, lcon, fcon, pcon, izracun.stope(), web=True)
            if res and res["stanje"] == izracun.OK:
                val = (res["javno"], int(time.time()))
    except izracun.Prekoracenje:
        print(f"provjera {str(mint)[:6]}: čitanje predugo, pločica izostavljena", flush=True)
    except Exception as e:  # noqa: BLE001 - the page never breaks over this tile
        print(f"provjera {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
    finally:
        for c in cons:
            if c is not None:
                c.close()
    if len(_APP) > 2000:
        _APP.clear()
    _APP[mint] = (t, val)
    return val


def _app_jezik(javno, ts, mint, lang):
    t = T[lang]
    cr, cr_note = kreator_recenice(javno.get("cr"), lang, nula=False)
    fb, fb_note = kupci_recenice(javno.get("fb"), lang, nula=False)
    if not cr and not fb:
        return ""
    # 21.12. (review): the tile carries the block's opening line too (what graduation is, measured data, no advice)
    out = [f"<h2 class=s>{t['h']}</h2><p class=pkp-m>{t['sub']}</p>"]
    for head, lines, note in ((t["cr_h"], cr, cr_note), (t["fb_h"], fb, fb_note)):
        if lines:
            out.append(f"<p class=pkp-t>{head}</p>" + "".join(f"<p>{x}</p>" for x in lines)
                       + f"<p class=pkp-m>{note}</p>")
    site = os.environ.get("SITE_URL", "").strip().rstrip("/")
    out.append((f"<p class=pkp-m>{t['asof'].format(d=_d(ts, lang))}</p>" if ts else "")
               + f"<p class=tkv-l><a href=\"{site}{CHECK[lang]}?token={mint}\">{t['link']}</a></p>")
    return "".join(out)


def app_html(mint):
    """The tile of the app's token page ("" with config "app" false, for a token that is not a tracked graduation
    or without data). Every text node sits in a lang pair marked translate=no, so the app's translation layer sends
    nothing. The stored row first; a token without one is computed on view (see _svjeze). Never raises."""
    try:
        if not spremi.config()["app"] or not izracun.re_mint(mint):
            return ""
        row = spremi.citaj(mint)
        if row is not None:
            got = (row["javno"], row.get("ts")) if row.get("stanje") == izracun.OK else None
        else:
            got = _svjeze(mint)
        if not got:
            return ""
        hr, en = (_app_jezik(got[0], got[1], mint, j) for j in ("hr", "en"))
        if not hr or not en:
            return ""
        return (f"<section class='tkv-p pkp-app' id={ID}><style>{CSS}</style>"
                f"<div class=pkp-hr lang=hr translate=no>{hr}</div>"
                f"<div class=pkp-en lang=en translate=no>{en}</div></section>")
    except Exception as e:  # noqa: BLE001 - the page never breaks over this tile
        print(f"provjera {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


# ---------- the app's wallet page --------------------------------------------------------------------------------------------

NOV_CSS = ("<style>.pkw-en{display:none}html[lang=en] .pkw-en{display:inline}html[lang=en] .pkw-hr{display:none}"
           "</style>")


def novcanik_redak(wallet):
    """[one row for ui/redak.rows] or [] (izracun.novcanik says when there is nothing to say). Never raises."""
    try:
        r = izracun.novcanik(wallet)
        if not r:
            return []
        from ui import redak as rd
        LT, kratko = _LT(), {}
        for j in ("hr", "en"):
            kratko[j] = T[j]["nov"].format(
                n=_n(r["n"], j), d1=_d(r["d1"], j), d2=_d(r["d2"], j), x=_n(r["x2"], j), d=_n(r["dead"], j),
                N=_n(r["base_n"], j), bx=LT._of100(r["base_x2"] / r["base_n"], j),
                bd=LT._of100(r["base_dead"] / r["base_n"], j)) + _uz(r, j)

        def par(hr, en):
            return (f"<span class=pkw-hr lang=hr translate=no>{hr}</span>"
                    f"<span class=pkw-en lang=en translate=no>{en}</span>")
        return [{"name": rd.raw(NOV_CSS + par(T["hr"]["nov_h"], T["en"]["nov_h"])),
                 "reason": rd.raw(par(kratko["hr"], kratko["en"])), "value": rd.num(r["n"])}]
    except izracun.Prekoracenje:
        print(f"provjera {str(wallet)[:6]}: čitanje predugo, redak izostavljen", flush=True)
    except Exception as e:  # noqa: BLE001 - the page never breaks over this row
        print(f"provjera {str(wallet)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
    return []
