"""The quality score in the app (25.12., vlasnik: "dodati u tablicu, neku ocjenu i opisati tu ocjenu kako je napravljena
... i poredati ih automatski po toj ocjeni"): the one place where a page reads kvaliteta/ocjena.py and ocjena2.py.
Which of the two versions is shown is "prikaz" in kvaliteta/config.json (the owner's choice after seeing both orders in his
block of the method page); the words always belong to the version that made the number, and two versions never meet in a list.

    stanje(now)            the last daily pass as the pages need it (svjeze / zadano / red)
    za_redak(t, st, now)   what one row of a list prints: {"n", "nepotpuno", "razlozi", "kratko", "bez", "red"}
    kartica(mint, ...)     the small card on the token page of the app, with what we know about the holders under it
    page(qs)               /ocjena-kvalitete: how the score is made, in plain words

The words name which facts are measured and which count most; no share, no limit and no formula is ever printed (the
owner's rule). They say the score describes the token today; nothing here may say that it foretells the price.
Display only: nothing that trades reads this module (tests/test_ocjena_offline.py)."""
import json
import math
import time

from kvaliteta import ocjena as O
from kvaliteta import ocjena2 as T
from kvaliteta import prekidaci
from kvaliteta import zdravlje as Z
from ui import redak as R
from ui.html import esc

PUT = "/ocjena-kvalitete"
CEKA = "Čeka ocjenu"
PROVJERAVAMO = "Provjeravamo"
NEPOTPUNO = "nepotpuno"
NEMA_IZRACUNA = "Ocjene se trenutno ne računaju."
UVOD = ("Poredano po našoj ocjeni kvalitete.", "Ocjena opisuje token danas, ne predviđa cijenu.")
KAKO = f'<a class="ms-acc" href="{PUT}">Kako nastaje ocjena?</a>'
PAD = 0.5     # liquidity or value now under this share of the one the score was made with: the number is not shown
PALO = "Cijena ili likvidnost naglo je pala, pa ocjenu sada ne prikazujemo."


def stanje(now=None, path=None):
    """The version in use, and only that one: when the second is chosen and has no good recent day, there are no scores. The
    first one never comes back by itself with another order and reasons about selling."""
    if prekidaci.prikaz() != 2:
        return O.citaj(now, path)
    s = T.citaj(now, path)
    return s if s["svjeze"] and s["zadano"] else dict(s, svjeze=False, zadano=False, red={})


def _v2(st):
    return (st.get("verzija") or 1) >= 2


def broj(x):
    """The number as printed (a whole one), None without a score."""
    return None if x is None else int(round(x))


def _slab(kod):
    return kod.endswith("_lose") or kod in ("mlad", "bez_d", "print")


def za_redak(t, st, now=None):
    """t: a token as a list holds it ({"mint", "liq", "liq_kind", "mcap", "fdv_only", "created_ts"}). "red" is its group in the list: 0 =
    scored, 1 = being checked, 2 = without a score."""
    now = now or time.time()
    r = (st.get("red") or {}).get(t.get("mint"))
    out = {"n": None, "nepotpuno": False, "razlozi": [], "kratko": [], "bez": None, "red": 2, "veza": None, "povjerenje": None, "slab": False}
    if r is None or r["ocjena"] is None:
        kod = r["bez"] if r else O.MLAD if t.get("created_ts") and Z.mlad(t["created_ts"], now) else None
        return dict(out, bez=O.BEZ[kod][0] if kod in O.BEZ else CEKA)
    # both must be the figure of ALL pools: one pool against all of them would look like a fall
    if t.get("liq_kind") == "all" and t.get("liq") is not None and r["liq"] and t["liq"] < PAD * r["liq"] \
            or t.get("mcap") and not t.get("fdv_only") and r["mc"] and t["mcap"] < PAD * r["mc"]:
        return dict(out, bez=PROVJERAVAMO, red=1)
    rijeci = T.rijeci if _v2(st) else O.rijeci
    return dict(out, n=broj(r["ocjena"]), nepotpuno=r["povjerenje"] == O.NISKA, razlozi=rijeci(r["razlozi"]), red=0,
                kratko=rijeci(r["razlozi"], kratko=True),
                veza=r.get("veza", r.get("trosak")), povjerenje=r["povjerenje"],
                slab=bool(r["razlozi"]) and _slab(r["razlozi"][-1][0]) and not _slab(r["razlozi"][0][0]))


def kljuc(t, o):
    """The order of a list: the printed number, then the tie of the version (more real holders; in the first
    version the cheaper sale), then the larger value; the rest by value."""
    return (o["red"], -(o["n"] or 0), o["veza"] if o["veza"] is not None else 1.0, -(t.get("mcap") or 0))


def aria(o):
    return f"Ocjena kvalitete {o['n']} od 100"


def celija(o):
    """The number of one row ("–" without one); an incomplete one has a dot and the word."""
    if o["n"] is None:
        return f'<span class="mc-o mut">{esc(R.DASH)}</span>'
    nep = f'<i class="mc-dot" title="{NEPOTPUNO}"></i><small><span>{NEPOTPUNO}</span></small>' if o["nepotpuno"] else ""
    return f'<span class="mc-o" aria-label="{aria(o)}"><b>{o["n"]}</b>{nep}</span>'


def dva(o):
    """At most two short reasons for one line of a list: the first, and the last (a weak fact is always the last one). In the
    lower half the weak one comes first: a phone shows only one, and it should say why the score is low."""
    r = o["kratko"]
    r = list(r) if len(r) < 3 else [r[0], r[-1]]
    return r[::-1] if o["n"] is not None and o["n"] < 50 and o["slab"] else r


# ---------- the card on the token page ------------------------------------------------------------------------------------

NE_ZNAMO = "Ne znamo"
X_STARO_S = 3 * 86400     # the mentions end longer ago than this: the page says that later days are missing
KARTICA_CSS = """<style>.ok-k{background:var(--soft);border-radius:18px;padding:14px 18px;margin:18px 0 0}.ok-k h2,.ok-k h3{font-size:17px;margin:0}
.ok-k h3{margin:16px 0 4px}.ok-n{font-size:20px;margin:4px 0;font-variant-numeric:tabular-nums}.ok-n b{font-size:28px}
.ok-k ul{margin:4px 0;padding-left:20px;line-height:1.5}.ok-p{font-size:15px;color:var(--mut);margin:4px 0}
.ok-c{margin:0;font-size:15px;line-height:1.45}.ok-c>div{padding:9px 0;border-top:1px solid var(--line)}.ok-c dt{color:var(--mut)}
.ok-c dd{margin:0}.ok-c dd>b,.ok-g{font-weight:700;font-size:18px;font-variant-numeric:tabular-nums}.ok-c p{margin:0;font-size:14px;color:var(--mut)}
.ok-f{font-size:15px;color:var(--mut);border-top:1px solid var(--line);padding-top:9px}.ok-f p{margin:0}.ok-k .ok-f ul{margin:0}
.ok-w{display:flex;flex-wrap:wrap;gap:2px 22px;margin-top:3px}.ok-w>div>div:first-child{color:var(--mut)}.ok-w b{font-variant-numeric:tabular-nums}
.ok-en{display:none}html[lang=en] .ok-en{display:block}html[lang=en] .ok-hr{display:none}.ok-k p{margin:4px 0}.ok-sam h3{margin-top:0}
.ok-mj>div{display:flex;justify-content:space-between;gap:14px;align-items:baseline}.ok-mj dd{white-space:nowrap}.ok-k .ok-mj dd>b{font-size:16px}
@media(min-width:760px){.ok-c{display:grid;grid-template-columns:1fr 1fr;column-gap:32px}.ok-c .ok-s{grid-column:1/-1}}</style>"""


def _dan(ts, godina=False):
    return time.strftime("%d.%m.%Y." if godina else "%d.%m.", time.gmtime(ts))


def _b(x):
    """A number that is not to be translated."""
    return f'<b translate="no">{esc(x)}</b>'


def _postotak(x, dec=0, sign=False):
    return f"{R.num(100 * x, dec, sign)}{R.NBSP}%"


def _udio(x):
    """A share as people read it: a tiny one keeps its first digit and is not printed as zero."""
    return _postotak(x, 0 if not x or x >= 0.1 else 1 if x >= 0.001 else min(8, -math.floor(math.log10(x)) - 2))


def _prozori(par):
    return '<div class="ok-w">' + "".join(f"<div><div>{esc(n)}:</div><div>{v}</div></div>" for n, v in par) + "</div>"


def _red(ime, glavno, uz="", siroko=False):
    return f'<div{" class=ok-s" if siroko else ""}><dt>{esc(ime)}</dt><dd>{glavno}{uz}</dd></div>'


def _graf(niz, puna):
    """Holders over time from one source: only the last stretch without a hole of more than three days, so no line is drawn
    over days we did not read. "" under 14 daily points."""
    from ui import graf
    i = len(niz) - 1
    while i > 0 and niz[i][0] - niz[i - 1][0] <= 3:
        i -= 1
    niz = [(d * 86400 + 43200, n) for d, n in niz[i:]]
    if len(niz) < 14:
        return ""
    out = {lang: graf.html(f"oh-{lang}", [{"kind": "line", "name": ime, "fmt": "int", "data": niz}], {"title": naslov, "frame": False}, lang)
           for lang, ime, naslov in (("hr", "Holderi", "Broj holdera kroz vrijeme"), ("en", "Holders", "Number of holders over time"))}
    return (f'<div class="tc"><div class="tc-hr" lang=hr translate=no>{out["hr"]}</div><div class="tc-en" lang=en translate=no>{out["en"]}</div></div>'
            + ("" if puna else graf.assets()))


def _x(x):
    """(main, windows) of the mentions, None when we know nothing. The windows end on the last day of the data."""
    if not x or x.get("stanje") == "netrazen":
        return None
    if x["stanje"] == "nejasan":
        return f'<div class="ok-g">{NE_ZNAMO}</div>', "<p>Isto se zove više tokena ili je to obična riječ, pa ne znamo na što ljudi misle.</p>"
    w, najm = [], x.get("najmanje") or {}
    for n in ("7", "30", "90", "180", "360"):
        v = (x.get("prozori") or {}).get(n)
        if v is not None:
            w.append((f"{n} dana", _b(R.num(v))))
        elif najm.get(n):
            w.append((f"{n} dana", f"<span>najmanje</span> {_b(R.num(najm[n]))}"))
    fali = len(w) < 5
    if not w:
        return None
    broj_ = x["stanje"] == "brojano"
    return ('<div class="ok-g">' + ("Objave" if broj_ else "Različiti računi") + "</div>",
            _prozori(w) + ("<p>Gdje piše najmanje, nismo mogli pročitati sve objave.</p>" if najm else "")
            + ("<p>Brojimo objave, a ne ljude. Mogu uključivati botove i plaćene objave.</p>" if broj_ else
               f"<p>Do {_dan(x['do'], True)}</p>" + ("<p>Nakon toga nemamo potpune podatke, pa ne znamo je li tiho.</p>" if time.time() - x["do"] > X_STARO_S else "") +
               "<p>Brojimo objave s barem malo lajkova, bez računa koje plaćaju i bez botova.</p>")
            + ("<p>Duža razdoblja prikazat ćemo kad skupimo toliko dana.</p>" if fali else ""))


def cinjenice(d, graf_ima=False):
    """The facts about the holders of one token (kvaliteta/ocjena2.detalji) as HTML; "" when we have none. What we do not
    know is named in one line at the end, never printed as a zero."""
    if not d:
        return ""
    red, fali = [], []

    def stavi(ime, x, siroko=False):
        if x is None:
            fali.append(ime)
        else:
            red.append(_red(ime, x[0], x[1], siroko))
    h, v, x = d.get("holderi"), d.get("velicine"), None
    if h:
        par = []
        for n in (7, 30, 90):
            p = h.get(f"p{n}")
            par.append((f"{n} dana", _b(_postotak(h["n"] / p - 1, 1, True)) if p else
                        "još ne mjerimo toliko dugo" if h["dan"] - h["prvi"] < n - 1 else "ne znamo"))
        x = (_b(R.num(h["n"])), _prozori(par) + f"<p>Stanje {_dan(h['dan'] * 86400)}</p>")
    stavi("Holderi", x, True)
    if v:
        stavi("Drže više od 10 $", (_b(R.num(v["od10"])), _prozori([("više od 1000 $", _b(R.num(v["od1000"]))),
                                                                  ("manje od 1 $", _b(_udio(v["sitnis"])))] if v.get("sitnis") is not None else [])
                                    + f"<p>Stanje {_dan(v['ts'])}</p>"))
        z = d.get("pravi")
        if z:       # the change that can decide the score, so a reason never stands against the count above without it
            stavi("Promjena onih s više od sitniša", (_b(_postotak(z["v"], 1, True)), "<p>U mjesec dana.</p>"))
        stavi("Obično drže", (_b(R.usd(v["medijan"])), "<p>Srednji holder među onima s više od 10 $.</p>") if v.get("medijan") else None)
        stavi("U prosjeku drže", (_b(R.usd(v["prosjek"])), "<p>Bez 20 najvećih.</p>") if v.get("prosjek") else None)
    else:
        fali.append("Koliko tko drži")
    o = d.get("ostaju")
    if o and o.get("v") is None:
        stavi("Ostali unutra", ('<div class="ok-g">Mjerimo</div>', f"<p>Mjerimo od {_dan(o['od'])}, prvi broj stiže nakon mjesec dana.</p>")
              if time.time() - o["od"] < 35 * 86400 else None)
    else:
        stavi("Ostali unutra", (_b(_udio(o["v"])), "<p>Od holdera s više od 10 $ prije mjesec dana.</p>") if o else None)
    t = d.get("top10")
    stavi("10 najvećih drži", (_b(_udio(t["v"] / 100)), f"<p>Bez burzi i poolova koje prepoznamo. Stanje {_dan(t['ts'])}</p>") if t else None)
    z = d.get("najveci")
    stavi("Najveći holderi od prije mjesec dana", (_b(_udio(z["v"])), "<p>Toliko danas drže od tadašnje količine.</p>") if z else None)
    m = d.get("nasi")
    if m and m.get("potpuno"):
        x = (_b(str(m["n"])), (f"<p>Drže <span translate=no>{_udio(m['udio'])}</span> svih tokena.</p>" if m["n"] and m.get("udio") is not None else "")
             + "<p>Pregledali smo sve holdere.</p>")
    else:
        x = (_b(str(m["n"])), "<p>Među 20 najvećih holdera. Ostale nismo pregledali.</p>") if m else None
    if x:
        x = (x[0], x[1] + '<p><a class="ms-acc" href="#pratimo">Zabilježene kupnje</a></p>')
    stavi("Naši dobri novčanici", x)
    k = d.get("strpljivi")
    if k and k["n"]:
        stavi("Strpljivi veliki holderi", (_b(str(k["n"])), "<p>Dugo drže velik iznos i nekog drugog tokena. Nismo provjerili kako trguju.</p>"
                                           + ("" if k["potpuno"] else "<p>Među 20 najvećih holdera. Ostale nismo pregledali.</p>")))
    stavi("Spominjanja na X-u", _x(d.get("x")), True)
    c = d.get("zajednica")
    stavi("Zajednica", (_b(R.num(c["n"])), '<p>ljudi prati ga na CoinGecku</p><p><a class="ms-acc" href="https://www.coingecko.com" '
                        'target="_blank" rel="noopener nofollow">Data provided by CoinGecko</a></p>') if c else None)
    if not red:
        return ""
    return (f'<dl class="ok-c">{"".join(red)}</dl>' + (_graf(h["niz"], graf_ima) if h else "")
            + ('<div class="ok-f"><p>Još ne znamo:</p><ul>' + "".join(f"<li>{esc(f)}</li>" for f in fali) + "</ul></div>" if fali else ""))


# 27.12. (vlasnik: "napravi rang na karticama"): the token's place among the tokens we measure (many more than the 20 the app shows), by facts already stored
MJESTA = {   # fact: is more better, (its line, in the sentence) hr / en
    "rast": (True, ("Rast broja holdera u 30 dana", "rastu broja holdera"), ("Growth in holders, 30 days", "growth in holders")),
    "ljudi": (True, ("Udio običnih ljudi u trgovanju", "udjelu običnih ljudi u trgovanju"), ("Share of trading by ordinary people", "trading by ordinary people")),
    "najveci": (False, ("Koliko malo drži 10 najvećih", "tome koliko malo drži 10 najvećih"), ("How little the 10 largest hold", "how little the 10 largest hold")),
    "dob": (True, ("Koliko dugo postoji", "tome koliko dugo postoji"), ("How long it has existed", "how long it has existed")),
}
MT = {
    "hr": dict(h="Mjesto među tokenima koje mjerimo", od="{m}. od {n}", oba="U odnosu na ostale najbolje stoji po {a}, a najslabije po {b}.",
               sve="Po svemu što ovdje uspoređujemo u boljoj je polovici.", nista="Po svemu što ovdje uspoređujemo u slabijoj je polovici.", sredina="Po ovome je oko sredine.",
               kako="Prvo mjesto: najveći rast, najviše običnih ljudi, najmanje u rukama najvećih ili najstariji token. Broj holdera mogu "
                    "povećati i prazni novčanici."),
    "en": dict(h="Place among the tokens we measure", od="{m} of {n}", oba="Against the others it does best by {a} and worst by {b}.",
               sve="By everything we compare here it is in the better half.", nista="By everything we compare here it is in the weaker half.", sredina="By these it is about in the middle.",
               kako="First place: the most growth, the most ordinary people, the least held by the largest, or the oldest token. Empty wallets can "
                    "raise the number of holders too."),
}


def mjesta(mint, now=None, ljudi=None, f=None):
    """[(fact, place, of how many)]; only facts that at least O.PRAG["min_skup"] tokens have. ljudi: (place, of how many) by
    the share of ordinary people, which the page reads. A token the daily pass refused (staged, not enough read) has none."""
    f = T.za_mjesta(now) if f is None else f
    if not any(mint in x for x in f.values()):
        return []
    out = []
    for k, (vise, *_t) in MJESTA.items():
        x = f.get(k) or {}
        if k == "ljudi":
            m = ljudi
        else:
            m = (1 + sum(v > x[mint] if vise else v < x[mint] for v in x.values()), len(x)) if mint in x else None
        if m and m[1] >= O.PRAG["min_skup"]:
            out.append((k, *m))
    return out


def mjesta_html(red):
    """The places as a part of the score's card, one sentence first; "" without any."""
    if not red:
        return ""
    dio = {k: (m - 1) / (n - 1) for k, m, n in red}
    a, b = min(dio, key=dio.get), max(dio, key=dio.get)
    out = ""
    for j, lang in enumerate(("hr", "en"), 1):
        t = MT[lang]
        s = (t["oba"].format(a=MJESTA[a][j][1], b=MJESTA[b][j][1]) if dio[a] <= 0.5 < dio[b] and dio[b] - dio[a] >= 0.25 else
             "" if len(red) < 2 else t["sve"] if dio[b] <= 0.5 else t["nista"] if dio[a] > 0.5 else t["sredina"])
        out += (f'<div class="ok-{lang}" lang={lang} translate=no><h3>{t["h"]}</h3>' + (f"<p>{esc(s)}</p>" if s else "") + '<dl class="ok-c ok-mj">'
                + "".join(f"<div><dt>{esc(MJESTA[k][j][0])}</dt><dd><b>{t['od'].format(m=m, n=n)}</b></dd></div>" for k, m, n in red)
                + f'</dl><p class="ok-p">{t["kako"]}</p></div>')
    return out


def kartica(mint, liq=None, now=None, st=None, mcap=None, graf_ima=False, mj=()):
    """"Ocjena kvalitete 82 / 100", how sure we are, the reasons, the link to the method, and under them the facts about the
    holders; "" when the token has neither. liq, mcap: the liquidity of all pools and the value the page prints, when it
    knows them. graf_ima: the page already carries the chart's style and script. mj: what mjesta() returned. Never raises."""
    try:
        st = st or stanje(now)
        o = za_redak({"mint": mint, "liq": liq, "liq_kind": "all" if liq is not None else None, "mcap": mcap}, st, now)
        cinj = cinjenice(T.detalji(mint, now), graf_ima)
        ima = o["n"] is not None or o["red"] == 1
        rang = mjesta_html(mj)
        if not ima and not cinj:
            return f'{KARTICA_CSS}<section class="ok-k ok-sam">{rang}</section>' if rang else ""
        if not ima:
            return f'{KARTICA_CSS}<section class="ok-k"><h2>Tko drži ovaj token</h2>{cinj}{rang}</section>'
        if o["n"] is None:
            tijelo = f'<p class="ok-n"><b>{PROVJERAVAMO}</b></p><p class="ok-p">{PALO}</p>'
        else:
            tijelo = (f'<p class="ok-n" aria-label="{aria(o)}"><b>{o["n"]}</b> / 100</p>'
                      + "<ul>" + "".join(f"<li>{esc(x)}</li>" for x in o["razlozi"]) + "</ul>"
                      + f'<p class="ok-p">Pouzdanost ocjene: {o["povjerenje"]}</p>')
        # with the first version the facts are not what the number is made of, so the heading does not say so
        dolje = f'<h3>{"Što stoji iza ocjene" if _v2(st) else "Tko drži ovaj token"}</h3>{cinj}' if cinj else ""
        return (f'{KARTICA_CSS}<section class="ok-k"><h2>Ocjena kvalitete</h2>{tijelo}'
                f'<p class="ok-p">Opisuje token danas, ne predviđa cijenu. {KAKO}</p>{rang}{dolje}</section>')
    except Exception as e:  # noqa: BLE001 - the page never breaks over this card
        print(f"ocjena: {type(e).__name__}: {e}"[:200])
        return ""


# ---------- the method page -----------------------------------------------------------------------------------------------

DIJELOVI = (
    ("Je li preživio.", "Koliko dugo postoji, drži li vrijednost zadnja tri mjeseca i skače li mu cijena divlje. Ovo vrijedi "
                        "najviše, jer se dug život teško može namjestiti."),
    ("Možeš li ga prodati.", "Procjenjujemo koliko bi izgubio kad bi odjednom prodao veći iznos."),
    ("Trguje li se stvarno.", "Brojimo dane s pravim trgovanjem. Jedan veliki dan ne pomaže."),
    ("Tko ga drži.", "Je li raširen među mnogo ljudi ili ga drži nekoliko novčanika. Burze koje prepoznamo ne brojimo kao jednog "
                     "vlasnika."),
)
PITANJA = (
    ("Što radimo kad nešto ne znamo?", "Napišemo da nema dovoljno podataka. Bez važnih podataka token nema ocjenu. Ako ne znamo samo "
                                       "tko ga drži, ne može dobiti najvišu ocjenu."),
    ("Može li se ocjena namjestiti?", "Teško, ali nije nemoguće. Tokene koji izgledaju namješteno ne ocjenjujemo, a nagli skok "
                                      "volumena ili broja holdera ne donosi bodove."),
    ("Kad se mijenja?", "Jednom dnevno, polako. Samo jak pad cijene ili likvidnosti vidi se odmah. Ako token "
                        "padne na našoj provjeri, nestaje s popisa."),
    ("Što ocjena ne govori?", "Ne govori hoće li cijena rasti. I dobri tokeni često padaju. Provjeravamo drže li se tokeni s višom "
                              "ocjenom kasnije bolje. Ovo nije financijski savjet."),
)



def dijelovi2(akt, rast_pravih=1.0):
    """The parts of the second version in words, only the facts that are really in use today, the part that weighs most today
    first. rast_pravih: the share of the tokens where we also know the growth of the holders of more than crumbs."""
    ver = 3 if {"x_rast", "x_kolicina"} & set(akt) else 2
    vaga = {}
    for k, x in T.tezine(set(akt), ver).items():
        vaga[T.DIO[k]] = vaga.get(T.DIO[k], 0.0) + x
    pravi = rast_pravih >= 0.5
    ima = lambda *k: [t for x, t in k if x in akt]   # noqa: E731
    a = ima(("rast", "Raste li broj holdera." if pravi else "Pada li broj holdera."), ("stvarni", "Koliko ih drži više od sitniša."), ("ostaju", "Ostaju li unutra."),
            ("tipicno", "Koliko obično drže."))
    b = ima(("rasporeno", "Je li raširen ili ga drži nekoliko novčanika."), ("najveci", "Ostaju li najveći holderi."),
            ("nasi", "Drže li ga novčanici koji su na našoj provjeri dobro trgovali."))
    c = ima(("x_rast", "Spominje li se više nego prije."), ("x_kolicina", "Koliko se spominje."))
    d = ima(("trguje", "Trguje li se gotovo svaki dan."), ("starost", "Postoji li već neko vrijeme."))
    out = []
    if a:
        if "rast" in akt and not pravi:
            a.append("Sam rast ne donosi bodove dok ne znamo drže li novi holderi više od sitniša.")
        out.append(("a", "Koliko ga ljudi stvarno drži." if "stvarni" in akt else "Odlaze li ljudi iz njega." if not pravi else "Raste li broj ljudi.",
                    a + ["Jedan čovjek može imati više novčanika, pa je to procjena.", "Ljude koji ga drže na burzi ne vidimo."]))
    if b:
        out.append(("b", "Tko ga drži.", b + ["Burze koje prepoznamo ne brojimo."]))
    if c:
        out.append(("c", "Priča li se o njemu na X-u.", c + ["Brojimo objave, a ne ljude. Mogu uključivati botove i plaćene objave."]))
    if d:
        out.append(("d", "Živi li token.", d))
    return [(n, t) for k, n, t in sorted(out, key=lambda x: -round(vaga.get(x[0], 0.0), 6))]


def pitanja2(akt, x_do=None):
    x = [] if "x_rast" in akt or "x_kolicina" in akt else [("Gdje je X?", [
        *([f"Spominjanja na X-u prikazujemo do {_dan(x_do, True)}", "Nakon toga nemamo potpune podatke, pa zasad ne ulaze u ocjenu."] if x_do and time.time() - x_do > X_STARO_S else
          ["Spominjanja na X-u zasad ne ulaze u ocjenu, jer nemamo dovoljno podataka."])])]
    return x + [
        ("Što kad nešto ne znamo?", ['Napišemo da ne znamo.', "Token zbog toga ne gubi i ne dobiva.", "Ako ne znamo previše, nema ocjenu."]),
        ("Zašto ne gledamo može li se prodati?", ["Svaki token na popisu mora se moći prodati, inače ga ne prikazujemo.", "Zato to ne donosi bodove."]),
        ("Može li se namjestiti?", ["Teško, ali nije nemoguće.", "Tisuće praznih novčanika, kupljeni pratitelji i jedan dan velikog volumena ne pomažu.",
                                    "Namještene tokene koje otkrijemo ne ocjenjujemo."]),
        ("Kad se mijenja?", ["Jednom dnevno, polako.", "Samo jak pad cijene ili likvidnosti vidi se odmah."]),
        ("Je li dokazano?", ["Nije.", "Ovo su stvari koje smatramo važnima.", "Još provjeravamo drže li se tokeni s višom ocjenom kasnije bolje.",
                             "U prvoj provjeri dug život i mirna cijena nisu pomogli, zato sada vrijede malo."]),
        ("Hoće li cijena rasti?", ["Ocjena to ne govori.", "Ovo nije financijski savjet."]),
    ]


METODA_CSS = """<style>.ok-m h1{margin-bottom:10px}.ok-m{font-size:17px;line-height:1.5}.ok-m ol{padding-left:24px;margin:8px 0}.ok-m li{margin:0 0 10px}
.ok-m h2{font-size:20px;margin:26px 0 6px}.ok-m p{margin:0 0 10px}.ok-m li p,.ok-m li h3{margin:0;font-size:17px}.ok-adm{font-size:13px;overflow-wrap:anywhere}.ok-t{overflow-x:auto}.ok-t table{border-collapse:collapse;overflow-wrap:normal}
.ok-t td,.ok-t th{padding:4px 10px 4px 0;text-align:left;vertical-align:top}</style>"""


def _admin():
    """The owner's block: coverage and the results of the checks. The class is cut from every other role's copy."""
    a = O.za_admina()
    if not a.get("ts"):
        return ""
    red = [f"Zadnji izračun {time.strftime('%d.%m.%Y. %H:%M', R.zg(a['ts']))}", json.dumps(a["pokrivenost"], ensure_ascii=False)]
    red += [f"{v}, {w} dana ({time.strftime('%d.%m.%Y.', R.zg(t))}): {json.dumps(x, ensure_ascii=False)}" for t, v, w, x in a["test"]]
    return ('<div class="adm-only ok-adm" translate="no"><h2>Za vlasnika</h2>' + "".join(f"<p>{esc(x)}</p>" for x in red) + _admin2() + "</div>")


def _admin2():
    """The order of the second version beside the first, for the owner's decision which one the list shows."""
    a = T.za_admina()
    if not a.get("ts"):
        return ""
    from ui import midcaplist
    ime = {t["mint"]: t.get("symbol") for t in midcaplist.load()["tokens"]}
    red = "".join(f"<tr><td>{i}</td><td>{esc(ime.get(x['mint']) or x['mint'][:6])}</td><td>{broj(x['ocjena'])}</td><td>{x['v1_mjesto'] or R.DASH}</td>"
                  f"<td>{R.DASH if x['v1'] is None else broj(x['v1'])}</td><td>{esc(', '.join(x['razlozi']))}</td></tr>" for i, x in enumerate(a["poredak"], 1))
    return (f"<h2>Druga ocjena uz prvu</h2><p>Na popisima je sada {'druga' if prekidaci.prikaz() == 2 else 'prva'}.</p>"
            f'<div class="ok-t"><table class="nomob nocols"><thead><tr><th>Mjesto</th><th>Token</th><th>Druga</th><th>Mjesto po prvoj</th><th>Prva</th><th>Razlozi</th></tr></thead>'
            f"<tbody>{red}</tbody></table></div><p>{esc(json.dumps(a['pokrivenost'], ensure_ascii=False))}</p>"
            + "".join(f"<p>{esc(v)}, {w} dana ({_dan(t, True)}): {esc(json.dumps(x, ensure_ascii=False))}</p>" for t, v, w, x in a["test"]))


def page(qs=None):
    st = stanje()
    v2 = _v2(st)
    odl = lambda xs: " ".join(f"<span>{esc(t)}</span>" for t in xs)   # noqa: E731 - one sentence, one entry of the dictionary
    if v2:
        uvod = "Ocjena od 0 do 100 kaže kako token danas stoji u usporedbi s ostalim starijim tokenima koje mjerimo."
        d2 = dijelovi2(st["aktivni"], st.get("rast_pravih") or 0)
        naslov, dijelovi = "Što gledamo, od najvažnijeg", [(n, odl(t)) for n, t in d2]
        pitanja = [(p, odl(t)) for p, t in pitanja2(st["aktivni"], st.get("x_do"))]
    else:
        uvod = "Ocjena od 0 do 100 kaže koliko je token danas kvalitetan u usporedbi s ostalim starijim tokenima koje mjerimo."
        naslov, dijelovi, pitanja = "Gledamo četiri stvari, od najvažnije", [(n, esc(t)) for n, t in DIJELOVI], [(p, esc(o)) for p, o in PITANJA]
    b = [METODA_CSS, '<div class="ms-page ok-m">', R.top("Kako nastaje ocjena"), f"<p>{uvod}</p>", "" if st["svjeze"] else f"<p>{NEMA_IZRACUNA}</p>",
         f"<h2>{naslov}</h2>" if dijelovi else "", "<ol>" if dijelovi else "",
         "".join(f"<li><h3>{esc(n)}</h3><p>{t}</p></li>" if v2 else f"<li><b>{esc(n)}</b> {t}</li>" for n, t in dijelovi), "</ol>" if dijelovi else "",
         "".join(f"<h2>{esc(p)}</h2><p>{o}</p>" for p, o in pitanja),
         '<p><a class="ms-acc" href="/tokens?t=najveci">Pogledaj popis tokena s ocjenama</a></p>', _admin(), "</div>"]
    return "Kako nastaje ocjena", "".join(b)
