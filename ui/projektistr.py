"""The pages of the first 20 serious projects in the app (27.12., vlasnik: "Stranica za svaki projekt, kao osobna iskaznica
firme"): the one place where a page reads projekti/.

    popis(now)             /projekti: all of them, the most valuable first
    stranica(id, now)      /projekti/<id>: (title, body), None for an unknown id
    redak(mint)            the line of a token page that belongs to a project (PUMP, JUP, RAY), "" elsewhere
    top30_veze()           {CoinGecko id: {lang: (href, words)}} for the app's table of the 30 largest coins
    trazi(q)               the search: by symbol, name or another name of the project

First the conclusion (projekti/zakljucak.py), then short answers; what is longer is closed under them. A text of the card that has
run out is not shown, the computed sentence stays. Facts and no advice. Hacks and courts name and link who reported them: they
are claims about people and companies. Both languages are written here (translate=no), run_ui sends a reader his own.
Admins also see what has run out, what is uncertain and the sources. No network; nothing that trades reads this."""
import re
import time

from projekti import podaci as P, zakljucak as ZK
from ui.html import esc

PUT = "/projekti"
N = "\u00a0"
MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MJ_HR = ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna", "listopada", "studenoga", "prosinca")

TX = {
    "hr": dict(
        naslov="Projekti", natrag="Projekti", od="od {g}.",
        uvod="Kod {a} od {n} projekata dio zarade ili naknada ide na kupnju ili uništavanje tokena ili onima koji ga zaključaju. "
             "Kod ostalih ({l}) vlasnici zasad ne dobivaju ništa od prihoda.", i=" i ",
        desno="Iznos desno: koliko vrijede svi tokeni na tržištu.",
        tap="Dodirni projekt: čime se bavi, tko ga drži, je li bio hakiran i koji je rizik.",
        vrijedi="Svi tokeni na tržištu vrijede oko {v}.", nfa="Činjenice, nije savjet.",
        h=dict(radi="Što radi", zar="Od čega zarađuje", iza="Tko stoji iza", vl="Što dobivaju vlasnici tokena", novi="Dolaze li novi tokeni",
               drzi="Tko ga drži", hak="Je li bio hakiran", sud="Sud i vlasti", rizici="Rizici", ulog="Tko je uložio"),
        vise="Više o tome", brojke="Prikaži brojke", stariji="Stariji slučajevi ({n})", gotovo="Završeno ({n})", popis="Prikaži popis ({n})",
        nacin=dict(otkup_unistenje="Novcem od naknada kupuje se token i trajno se uništava.",
                   unistenje="Dio tokena trajno se uništava, ali tko samo drži token, ne dobiva isplatu.",
                   otkup_drzi="Dijelom zarade kupuje se token, ali se većinom čuva, a ne uništava.",
                   kupovao="Vlasnici ne dobivaju isplatu; projekt je u 2026. povremeno kupovao token i čuva ga.",
                   zakljucani="Dio prihoda dobivaju samo oni koji zaključaju token.",
                   nista="Vlasnici zasad ne dobivaju ništa od prihoda.",
                   mreza="Dio naknada trajno se uništava. Tko zaključa token, dobiva nagradu."),
        kratko=dict(otkup_unistenje="kupuje i uništava token", unistenje="uništava dio tokena", otkup_drzi="kupuje i čuva token", kupovao="povremeno kupovao token u 2026.",
                    zakljucani="dijeli onima koji zaključaju token", nista="vlasnicima zasad ništa", mreza="uništava dio naknada"),
        svi="Gotovo svi tokeni već su na tržištu.", svi_novi="Gotovo svi dosad stvoreni tokeni na tržištu su, ali novi i dalje nastaju.",
        raste="Broj tokena nema gornju granicu i novi stalno nastaju.", raste_malo="Broj tokena nema gornju granicu, ali novih nastaje malo.",
        dio="Na tržištu je oko {n}" + N + "% tokena, ostali tek mogu doći.", zaklj="Oko polovice tokena vlasnici su sami zaključali.",
        ponuda_no="Ne znamo koliko je tokena već na tržištu.",
        tvrtke="Tvrtke s burze ({n}) drže oko {k}{v}{p}. Najviše ima {ime}.", tvrtka="Jedna tvrtka s burze, {ime}, drži oko {k}{v}{p}.",
        udio=", što je jednako oko {p} tokena na tržištu", vrijednost=" ({v})", nula="Ne znamo za tvrtku s burze koja ga drži.",
        prom=("U 30 dana količina je porasla za {p}.", "U 30 dana količina je pala za {p}.", "U 30 dana količina se gotovo nije promijenila."),
        kit="Od {r} velikih računa koje pratimo na burzi Hyperliquid, na rast cijene klade se {a} ({v1}), a na pad {b} ({v2}). "
            "Dio oklada na pad može biti i zaštita.",
        put={1: "jednom", 2: "dvaput", 3: "triput"}, puta="{n} puta",
        hak_da="Da, {n}: {g}.", hak_gr="Greška samog projekta {n} je oštetila korisnike ({g}).", hak_ne="Provalu u sam projekt nismo našli.",
        hak_oko="Bilo je i slučajeva oko njega.", nema="Do {m} nismo našli nijedan slučaj.", nema_otv="Do {m} nismo našli otvoren slučaj.",
        povrat=dict(sve="Novac je vraćen.", dio="Vraćen je dio.", korisnicima="Korisnici su obeštećeni."),
        stanje="Stanje {d}: {s}.", krug_ne="ulaganje", a_nz="iznos nije poznat",
        web="Službena stranica", graf="Cijena i graf tokena", brojke_od="Brojke od {d}",
        adm="Provjera činjenica", adm_t="Provjereno {a}, sljedeća provjera {b}", adm_i="Isteklo: {x}.", adm_0="Ništa nije isteklo.",
        adm_n="Nesigurno", adm_iz="Izvori", adm_l="Rokovi provjere činjenica", red_t="Projekt iza tokena",
        red="{ime}: čime se bavi, što dobivaju vlasnici i koji je rizik", top="Više o projektu"),
    "en": dict(
        naslov="Projects", natrag="Projects", od="since {g}",
        uvod="At {a} of {n} projects part of the earnings or fees buys or destroys the token or goes to those who lock it. "
             "At the others ({l}) holders get nothing of the income so far.", i=" and ",
        desno="The amount on the right: what all tokens on the market are worth.",
        tap="Tap a project: what it does, who holds it, whether it was hacked and what the risk is.",
        vrijedi="All tokens on the market are worth about {v}.", nfa="Facts, not advice.",
        h=dict(radi="What it does", zar="How it earns", iza="Who is behind it", vl="What token holders get", novi="Are new tokens coming",
               drzi="Who holds it", hak="Has it been hacked", sud="Courts and authorities", rizici="Risks", ulog="Who invested"),
        vise="More about this", brojke="Show the numbers", stariji="Older cases ({n})", gotovo="Finished ({n})", popis="Show the list ({n})",
        nacin=dict(otkup_unistenje="Money from fees buys the token, which is destroyed for good.",
                   unistenje="Some of the tokens are destroyed for good; those who only hold the token are not paid.",
                   otkup_drzi="Part of the earnings buys the token, but it is mostly kept, not destroyed.",
                   kupovao="Holders get no payout; in 2026 the project bought the token from time to time and keeps it.",
                   zakljucani="Only those who lock the token get part of the income.",
                   nista="Holders get nothing of the income so far.",
                   mreza="Part of the fees is destroyed for good. Those who lock the token get a reward."),
        kratko=dict(otkup_unistenje="buys and destroys the token", unistenje="destroys some tokens", otkup_drzi="buys and keeps the token", kupovao="bought the token at times in 2026",
                    zakljucani="shares with those who lock the token", nista="nothing for holders so far", mreza="destroys part of the fees"),
        svi="Almost all tokens are already on the market.", svi_novi="Almost all tokens made so far are on the market, but new ones are still being made.",
        raste="There is no upper limit and new tokens keep being made.", raste_malo="There is no upper limit, but few new tokens are made.",
        dio="About {n}% of the tokens are on the market; the rest can still come.", zaklj="Holders have locked about half of the tokens themselves.",
        ponuda_no="We do not know how many tokens are already on the market.",
        tvrtke="Listed companies ({n}) hold about {k}{v}{p}. {ime} has the most.", tvrtka="One listed company, {ime}, holds about {k}{v}{p}.",
        udio=", equal to about {p} of the tokens on the market", vrijednost=" ({v})", nula="We know of no listed company that holds it.",
        prom=("The amount grew by {p} in 30 days.", "The amount fell by {p} in 30 days.", "The amount has hardly changed in 30 days."),
        kit="Of the {r} large accounts we follow on the Hyperliquid exchange, {a} are betting on a rise in the price ({v1}) and {b} on a fall ({v2}). "
            "Some bets on a fall may be protection.",
        put={1: "once", 2: "twice"}, puta="{n} times",
        hak_da="Yes, {n}: {g}.", hak_gr="A mistake by the project itself cost users money {n} ({g}).", hak_ne="We found no break-in into the project itself.",
        hak_oko="There were also cases around it.", nema="We found no case up to {m}.", nema_otv="We found no open case up to {m}.",
        povrat=dict(sve="The money was returned.", dio="Part was returned.", korisnicima="Users were compensated."),
        stanje="As of {d}: {s}.", krug_ne="investment", a_nz="amount not known",
        web="Official website", graf="Price and chart of the token", brojke_od="Numbers from {d}",
        adm="Check of the facts", adm_t="Checked {a}, next check {b}.", adm_i="Run out: {x}.", adm_0="Nothing has run out.",
        adm_n="Uncertain", adm_iz="Sources", adm_l="When the facts are due for a check", red_t="The project behind the token",
        red="{ime}: what it does, what holders get and what the risk is", top="More about the project"),
}

CSS = """<style>
.pj{max-width:760px}.pj h1{margin:0 0 2px}.ms .pj h2{font-size:17px;margin:0 0 4px;letter-spacing:-.01em}.pj p{margin:0 0 6px;font-size:16px;line-height:1.5}
.pj .m{color:var(--mut);font-size:14px;line-height:1.45}.pj section{padding:16px 0 12px;border-top:1px solid var(--line)}.pj .ms-nat{margin:0 0 2px}
.pj .zak{background:var(--soft);border-radius:18px;padding:14px 18px 10px;margin:14px 0 18px}.pj .zak p{font-size:17px;line-height:1.45;margin:0 0 8px}
.pj .zak p.m{font-size:14px;margin:0}.pj a{color:var(--acc)}
.ms .pj details{border:0;background:none;padding:0;margin:0}.ms .pj summary{list-style:none;cursor:pointer;color:var(--acc);font-size:15px;font-weight:600;
 min-height:44px;display:flex;align-items:center;gap:8px;padding:0}.pj summary::-webkit-details-marker{display:none}
.ms .pj summary:after{content:"";width:7px;height:7px;border:solid var(--acc);border-width:0 2px 2px 0;transform:translateY(-2px) rotate(45deg)}
.ms .pj details[open]>summary:after{transform:translateY(2px) rotate(225deg)}.pj summary:focus-visible,.pj a:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.pj ul{margin:0;padding:0;list-style:none}.pj li{padding:9px 0;border-top:1px solid var(--line);font-size:15.5px;line-height:1.5}.pj li:first-child{border-top:0}
.pj .riz li{border:0;padding:4px 0 4px 18px;position:relative}.pj .riz li:before{content:"";position:absolute;left:3px;top:14px;width:6px;height:6px;border-radius:50%;background:var(--mut)}
.pj li b.d{display:block;font-size:14px;font-weight:600}.pj li span.m{display:block}.pj li a{white-space:nowrap}
.pj li.dv{display:flex;justify-content:space-between;gap:14px}.pj li.dv span:last-child{text-align:right;white-space:nowrap}
.pj .veze .lt-src,.pj .lt-src{margin:0 0 6px!important}.pj .veze>a{display:flex;align-items:center;min-height:44px;font-weight:600;font-size:15.5px;text-decoration:none}
.pj-l{border-bottom:1px solid var(--line);margin:14px 0 10px}.pj .pj-l a{display:grid;grid-template-columns:minmax(0,1fr) auto 10px;gap:1px 12px;align-items:center;min-height:64px;box-sizing:border-box;
 padding:10px 0;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}.pj-l b{font-size:16.5px;font-weight:650}.pj-l b small{color:var(--mut);font-weight:500;font-size:14px;margin-left:4px}
.pj-l span{font-size:15px;font-variant-numeric:tabular-nums}.pj-l a>small{grid-column:1/3;color:var(--mut);font-size:14px;line-height:1.4}
.pj-l i{grid-column:3;grid-row:1/3;width:8px;height:8px;border:solid var(--mut);border-width:2px 2px 0 0;transform:rotate(45deg)}.pj-l a:hover b{color:var(--acc)}
.pj .adm{font-size:14px;overflow-wrap:anywhere}.pj .adm li a{white-space:normal}
</style>"""


# ---------- numbers and days ------------------------------------------------------------------------------------------------

def _broj(v, dec, lang):
    s = f"{v:,.{dec}f}"
    s = s.rstrip("0").rstrip(".") if dec else s
    return s if lang == "en" else s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def _skala(v, lang, novac):
    """(number as text, the word after it)."""
    for f, hr, en in ((1e12, "bil.", " trillion"), (1e9, "mlrd.", " billion"), (1e6, "mil.", " million")):
        if v >= .9995 * f:
            x = v / f
            return _broj(x, 0 if x >= 99.5 else 1, lang), N + hr if lang == "hr" else en
    if v >= 9995 and novac and lang == "hr":
        return _broj(v / 1e3, 0, lang), N + "tisuća"
    if v >= 9995:
        v = round(v, -3)
    return _broj(v, 0, lang), ""


def iznos(v, lang):
    """1700000000 -> "1,7 mlrd. $" / "$1.7 billion"."""
    a, b = _skala(v, lang, True)
    return f"{a}{b}{N}$" if lang == "hr" else f"${a}{b}"


def kolicina(v, simbol, lang):
    a, b = _skala(v, lang, False)
    return f"{a}{b}{N}{simbol}"


def _post(x, lang):
    """A part of 1 as percent: one decimal under 10 %, never 0 for something."""
    p = 100 * x
    if p < .1:
        return f"0,1{N}%" if lang == "hr" else "0.1%"
    s = _broj(p, 0 if p >= 9.95 else 1, lang)
    return f"{s}{N}%" if lang == "hr" else f"{s}%"


def datum(d, lang):
    """"2026-11-12" -> "12.11.2026." / "12 Nov 2026"; also "2026-11" and "2026"."""
    x = [int(a) for a in d.split("-")]
    if lang == "hr":
        return ".".join(str(a) for a in reversed(x)) + "."
    return " ".join([str(d) for d in x[2:]] + [MJ[m - 1] for m in x[1:2]] + [str(x[0])])


def _do(k, lang):
    """"prosinca 2026." / "December 2026": when a person last looked."""
    g, m = k["provjereno"].split("-")[:2]
    return f"{MJ_HR[int(m) - 1]} {g}." if lang == "hr" else time.strftime("%B", (2000, int(m), 1, 0, 0, 0, 0, 1, 0)) + f" {g}"


def ime(k, lang):
    return k["ime"] if lang == "hr" else k.get("ime_en") or k["ime"]


def _tvrtka(s):
    """The name of a listed company without its former name and its legal form."""
    return re.sub(r"\s*\(formerly[^)]*\)|,?\s+(?:Inc|Ltd|Corp|Corporation|PLC)\.?$", "", re.sub(r"\s*\(formerly[^)]*\)", "", s).strip())


def _vrsta(k, lang):
    return P.VRSTE[k["vrsta"]][lang == "en"]


# ---------- the blocks of a page --------------------------------------------------------------------------------------------

def _p(*xs, cls=""):
    s = " ".join(x for x in xs if x)
    return f"<p{f' class={cls}' if cls else ''}>{esc(s)}</p>" if s else ""


def _zatvoreno(sazetak, html):
    return f"<details><summary>{esc(sazetak)}</summary>{html}</details>" if html else ""


def _blok(naslov, html):
    return f'<section><h2 data-sec="">{esc(naslov)}</h2>{html}</section>' if html else ""


def _tekst(k, polje, lang, dan):
    return k[polje][lang] if P.vrijedi(k[polje], dan) else ""


def _vrh(c, t, lang):
    k, m = c["k"], c["t"]
    v = m and m["mc"]
    red = " · ".join([k["simbol"], _vrsta(k, lang), t["od"].format(g=k["od"])])
    z = c["z"]
    zak = "".join(f"<p>{f'<b>{esc(a)}</b> ' if a else ''}{esc(b)}</p>" for a, b in z[lang])
    return (f"<h1>{esc(ime(k, lang))}</h1>{_p(red, cls='m')}{_p(t['vrijedi'].format(v=iznos(v, lang))) if v else ''}"
            f"<div class=zak>{zak}{_p(t['nfa'], cls='m')}</div>")


def _posao(c, t, lang):
    k, h = c["k"], t["h"]
    zar, iza = _p(_tekst(k, "zaraduje", lang, c["dan"])), _zatvoreno(h["iza"], _p(_tekst(k, "tko_stoji_iza", lang, c["dan"])))
    return _blok(h["radi"], _p(k["sto_radi"][lang]) + ("" if zar else iza)) + (_blok(h["zar"], zar + iza) if zar else "")


def _vlasnici(c, t, lang):
    return _blok(t["h"]["vl"], _p(t["nacin"][c["k"]["nacin"]]) + _zatvoreno(t["vise"], _p(_tekst(c["k"], "vlasnicima", lang, c["dan"]))))


def ponuda(k, m, t, lang):
    """How much is on the market, as sentences; [] when we cannot say."""
    if k.get("na_trzistu"):
        return [k["na_trzistu"][lang]]
    out = []
    if k["ponuda"] == "raste":
        out = [t["raste_malo" if k.get("malo_novih") else "raste"]]
    elif m and m["ponuda"]:
        out = [t["dio"].format(n=round(100 * m["ponuda"])) if m["ponuda"] < ZK.SVI else t["svi_novi" if k.get("nastaju") else "svi"]]
    return out + ([t["zaklj"]] if k.get("zakljucano") else [])


def _novi(c, t, lang):
    r, vise = ponuda(c["k"], c["t"], t, lang), _p(_tekst(c["k"], "novi_tokeni", lang, c["dan"]))
    return _blok(t["h"]["novi"], _p(*r) + _zatvoreno(t["vise"], vise) if r else vise or _p(t["ponuda_no"]))


def _drzi(c, t, lang):
    k, v, w, out = c["k"], c["v"], c["w"], ""
    if v and v["n"] == 0:
        out = _p(t["nula"])
    elif v and v["popis"]:
        d = dict(n=v["n"], ime=_tvrtka(v["popis"][0]["ime"]), k=kolicina(v["ukupno"], k["simbol"], lang),
                 v=t["vrijednost"].format(v=iznos(v["usd"], lang)) if v["usd"] else "",
                 p=t["udio"].format(p=_post(v["udio"], lang)) if v["udio"] else "")
        x = v["promjena30"]
        prom = "" if x is None else t["prom"][2 if abs(x) < .01 else int(x < 0)].format(p=_post(abs(x), lang))
        red = "".join(f"<li class=dv><span>{esc(_tvrtka(r['ime']))}</span><span>{esc(kolicina(r['kolicina'], k['simbol'], lang))}"
                      + (f"<span class=m>{esc(iznos(r['usd'], lang))}</span>" if r.get("usd") else "") + "</span></li>" for r in v["popis"][:5])
        out = _p(t["tvrtke" if v["n"] > 1 else "tvrtka"].format(**d), prom) + (_zatvoreno(t["brojke"], f"<ul>{red}</ul>") if v["n"] > 1 else "")
    if w:
        out += _p(t["kit"].format(r=c["racuna"], a=w["n_long"], v1=iznos(w["long"], lang), b=w["n_short"], v2=iznos(w["short"], lang)))
    return _blok(t["h"]["drzi"], out)


def _puta(n, t):
    return t["put"].get(n) or t["puta"].format(n=n)


def _godine(xs, t, lang):
    g = sorted({x["datum"][:4] for x in xs})
    g = [x + "." for x in g] if lang == "hr" else g
    return (", ".join(g[:-1]) + t["i"] if g[1:] else "") + g[-1] + (" godine" if lang == "hr" else "")


def hak_recenica(k, t, lang):
    svi = k["hakovi"]
    if not svi:
        return t["nema"].format(m=_do(k, lang))
    svoji, greske = ([h for h in svi if h["vrsta"] == v] for v in ("projekt", "greska"))
    out = [t["hak_da"].format(n=_puta(len(svoji), t), g=_godine(svoji, t, lang))] if svoji else [t["hak_ne"]]
    if greske:
        out.append(t["hak_gr"].format(n=_puta(len(greske), t), g=_godine(greske, t, lang).removesuffix(" godine")))
    return " ".join(out + ([t["hak_oko"]] if len(svi) > len(svoji) + len(greske) else []))


def _izdavac(x):
    return "".join(f' <a href="{esc(i["izvor"])}" target=_blank rel="noopener nofollow">{esc(i["izdavac"])}</a>' for i in (x, *x.get("jos_izvori", ())))


def _hak(h, t, lang):
    d = " · ".join([datum(h["datum"], lang)] + ([iznos(h["iznos_usd"], lang)] if h["iznos_usd"] else []))
    uz = " ".join(x for x in (t["povrat"].get(h["vraceno"]), (h.get("napomena") or {}).get(lang)) if x)
    return f"<li><b class=d>{esc(d)}</b>{esc(h['opis'][lang])}{_izdavac(h)}{f'<span class=m>{esc(uz)}</span>' if uz else ''}</li>"


def _hakovi(c, t, lang):
    red = [_hak(h, t, lang) for h in sorted(c["k"]["hakovi"], key=lambda h: h["datum"], reverse=True)]
    return _blok(t["h"]["hak"], _p(hak_recenica(c["k"], t, lang)) + (f"<ul>{red[0]}</ul>" if red else "")
                 + _zatvoreno(t["stariji"].format(n=len(red) - 1), f"<ul>{''.join(red[1:])}</ul>" if red[1:] else ""))


def _slucaj(s, t, lang):
    st = s["stanje"][lang].rstrip(".")      # an open case also says from when its state is
    st = t["stanje"].format(d=datum(s["stanje_na"], lang), s=st) if s["otvoreno"] else st[:1].upper() + st[1:] + "."
    return f"<li><b class=d>{esc(datum(s['datum'], lang))}</b>{esc(s['opis'][lang])}{_izdavac(s)}<span class=m>{esc(st)}</span></li>"


def _sud(c, t, lang):
    svi = sorted(c["k"]["sud"], key=lambda s: s["datum"], reverse=True)
    otv, gotovo = ([_slucaj(s, t, lang) for s in svi if s["otvoreno"] is o] for o in (True, False))
    m = _do(c["k"], lang)
    return _blok(t["h"]["sud"], (f"<ul>{''.join(otv)}</ul>" if otv else _p(t["nema_otv" if gotovo else "nema"].format(m=m)))
                 + _zatvoreno(t["gotovo"].format(n=len(gotovo)), f"<ul>{''.join(gotovo)}</ul>" if gotovo else ""))


def _rizici(c, t, lang):
    r = P.rizici(c["k"], c["dan"])
    return _blok(t["h"]["rizici"], f"<ul class=riz>{''.join(f'<li>{esc(x[lang])}</li>' for x in r)}</ul>" if r else "")


def _ulog(c, t, lang):
    red = ""
    for u in sorted(c["k"]["ulaganja"], key=lambda u: u["datum"], reverse=True):
        a = iznos(u["iznos_usd"], lang) if u["iznos_usd"] else "" if "iznos" in (u["krug"] or {}).get("hr", "") else t["a_nz"]
        d = " · ".join([datum(u["datum"], lang)] + ([a] if a else []))
        tko = ", ".join((u.get("ulagaci_en") if lang == "en" else None) or u["ulagaci"])
        krug = (u["krug"] or {}).get(lang) or t["krug_ne"]
        red += f"<li><b class=d>{esc(d)}</b>{esc(krug[:1].upper() + krug[1:])}{f'<span class=m>{esc(tko)}</span>' if tko else ''}</li>"
    return _blok(t["h"]["ulog"], _zatvoreno(t["popis"].format(n=len(c["k"]["ulaganja"])), f"<ul>{red}</ul>" if red else ""))


def _dno(c, t, lang):
    from ui.makrosit import cg_credit
    k = c["k"]
    v = [(f"/token/{k['mint']}", t["graf"], "")] if k.get("karta") else []
    v.append((k["web"], t["web"], ' target=_blank rel="noopener nofollow"'))
    out = "<section class=veze>" + "".join(f'<a href="{esc(h)}"{x}>{esc(n)} →</a>' for h, n, x in v)
    dani = [x["dan"] for x in (c["t"], c["v"]) if x]
    if dani:
        out += _p(t["brojke_od"].format(d=datum(min(dani), lang)) + ("" if lang == "hr" else "."), cls="m") + cg_credit(lang)
    return out + "</section>" + _admin(c, t, lang)


def _admin(c, t, lang):
    k = c["k"]
    ist = P.isteklo(k, c["dan"])
    izv = "".join(f"<li>{esc(x['tvrdnja'])}: <a href=\"{esc(x['url'])}\" target=_blank rel=\"noopener nofollow\">{esc(x['url'])}</a></li>" for x in k.get("izvori") or [])
    nes = "".join(f"<li>{esc(x if isinstance(x, str) else str(x))}</li>" for x in k.get("nesigurno") or [])
    return (f'<section class="adm adm-only"><h2 data-sec="">{esc(t["adm"])}</h2>'
            + _p(t["adm_t"].format(a=datum(k["provjereno"], lang), b=datum(k["sljedeca"], lang)), t["adm_i"].format(x=", ".join(ist)) if ist else t["adm_0"])
            + _zatvoreno(t["adm_n"], f"<ul>{nes}</ul>" if nes else "") + _zatvoreno(t["adm_iz"], f"<ul>{izv}</ul>" if izv else "") + "</section>")


BLOKOVI = (_vrh, _posao, _vlasnici, _novi, _drzi, _hakovi, _sud, _rizici, _ulog, _dno)


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa: BLE001 - one block never takes the page down
        print(f"projekti: {fn.__name__}: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def _okvir(out):
    from ui import makrosit
    return makrosit.app_frame(out) + CSS


def stranica(id, now=None):
    """(title, body) of one project, None when there is no such page."""
    k = P.karton(id)
    if not k:
        return None
    now = now or time.time()
    kit = _safe(P.kitovi, now) or {"racuna": 0, "coini": {}}
    c = {"k": k, "dan": P.dan_zg(now), "t": (_safe(P.trziste, now) or {}).get(k["id"]), "v": _safe(P.tvrtke, k["id"], now),
         "w": kit["coini"].get(k["id"]), "racuna": kit["racuna"]}
    c["z"] = ZK.zakljucak(k, c["t"], c["v"], c["dan"])
    out = {}
    for lang in ("hr", "en"):
        t = TX[lang]
        out[lang] = (f'<div class=pj><a class=ms-nat href="{PUT}">{esc(t["natrag"])}</a>'
                     + "".join(_safe(b, c, t, lang) or "" for b in BLOKOVI) + "</div>")
    return ime(k, "hr"), _okvir(out)


# ---------- the list --------------------------------------------------------------------------------------------------------

def popis(now=None):
    """(title, body): all projects, the most valuable first (without values: by name)."""
    from ui.makrosit import cg_credit
    now = now or time.time()
    m, dan = _safe(P.trziste, now) or {}, P.dan_zg(now)
    svi = sorted(P.kartoni(), key=lambda k: (-((m.get(k["id"]) or {}).get("mc") or 0), k["ime"].lower()))
    nista = [k for k in svi if k["nacin"] in P.BEZ_DIJELA]
    out = {}
    for lang in ("hr", "en"):
        t = TX[lang]
        l = [k["ime"] for k in nista]
        red = ""
        for k in svi:
            v = (m.get(k["id"]) or {}).get("mc")
            red += (f'<a href="{PUT}/{k["id"]}"><b>{esc(ime(k, lang))} <small>{esc(k["simbol"])}</small></b><span>{esc(iznos(v, lang)) if v else ""}</span>'
                    f'<small>{esc(_vrsta(k, lang))} · {esc(t["kratko"][k["nacin"]])}</small><i aria-hidden=true></i></a>')
        dani = [x["dan"] for x in m.values()]
        uvod = t["uvod"].format(a=len(svi) - len(nista), n=len(svi), l=(", ".join(l[:-1]) + t["i"] if l[1:] else "") + l[-1]) if l else ""
        rok = "".join(f"<li class=dv><span>{esc(ime(k, lang))}{esc(': ' + ', '.join(i)) if i else ''}</span><span>{esc(datum(k['sljedeca'], lang))}</span></li>"
                      for k, i in sorted(((k, P.isteklo(k, dan)) for k in svi), key=lambda x: (not x[1], x[0]["sljedeca"])))
        out[lang] = (f"<div class=pj><h1>{esc(t['naslov'])}</h1>{_p(uvod)}{_p(t['tap'], t['desno'] if m else '', cls='m')}<nav class=pj-l aria-label=\"{esc(t['naslov'])}\">{red}</nav>"
                     + (_p(t["brojke_od"].format(d=datum(min(dani), lang)) + ("" if lang == "hr" else "."), t["nfa"], cls="m") + cg_credit(lang) if dani else _p(t["nfa"], cls="m"))
                     + f"<div class=\"adm adm-only\">{_zatvoreno(t['adm_l'], f'<ul>{rok}</ul>')}</div></div>")
    return TX["hr"]["naslov"], _okvir(out)


def page(path, qs=None, now=None):
    """What run_ui.route answers for /projekti and everything under it; None = no such page."""
    return popis(now) if path == PUT else stranica(path[len(PUT) + 1:], now)


# ---------- the ways in -----------------------------------------------------------------------------------------------------

RED_CSS = """<style>.pj-t{display:block;padding:11px 0;margin:10px 0 0;border:solid var(--line);border-width:1px 0;text-decoration:none;color:var(--fg);font-size:15.5px;line-height:1.45}
.pj-t b{display:block;font-size:14px;color:var(--mut);font-weight:600}.pj-t i{font-style:normal;color:var(--acc)}.pj-t .e{display:none}html[lang=en] .pj-t .e{display:block}html[lang=en] .pj-t .h{display:none}</style>"""


def redak(mint):
    """The line under the name of a token that belongs to a project. Never raises."""
    k = _safe(lambda: P.karton(mint=mint)) if mint else None
    if not k:
        return ""
    return (f'{RED_CSS}<a class=pj-t href="{PUT}/{k["id"]}" translate=no>' + "".join(
        f"<span class={c} lang={j}><b>{esc(TX[j]['red_t'])}</b>{esc(TX[j]['red'].format(ime=ime(k, j)))} <i>→</i></span>" for c, j in (("h", "hr"), ("e", "en"))) + "</a>")


def top30_veze():
    return {k["cg"]: {j: (f"{PUT}/{k['id']}", TX[j]["top"]) for j in ("hr", "en")} for k in P.kartoni()}


def trazi(q, najvise=5):
    """[{"href", "ime", "simbol", "vrsta"}]: the whole symbol first, then a whole name, a beginning, a part of 3 letters or more."""
    from ui.search import fold
    f = fold(q).strip().lstrip("$").strip()
    if len(f) < 2:
        return []
    out = []
    for k in P.kartoni():
        imena = [fold(x) for x in (k["simbol"], k["ime"], *k["traziti"])]
        r = (0 if f == imena[0] else 1 if f in imena else 2 if any(x.startswith(f) for x in imena) else
             3 if len(f) > 2 and any(f in x for x in imena) else None)
        if r is not None:
            out.append((r, k["simbol"], {"href": f"{PUT}/{k['id']}", "ime": k["ime"], "simbol": k["simbol"], "vrsta": _vrsta(k, "hr")}))
    return [x for _r, _s, x in sorted(out, key=lambda x: x[:2])][:najvise]
