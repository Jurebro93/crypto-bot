"""Bets with borrowed money that the exchange closed by force (28.12., silom/): the one place where a page reads silom/. In the app only, under Tržište > Makro
in the row `likv`, above the two charts made of posts on X: what was measured stands first, and no sentence mixes the two.

    redak(lang, v)      (the line of the closed row, two cards: how many failed, with the price of the three days above it, and where the open ones would);
                        v = podaci_za(). The line is "" once the picture of the open bets is no longer about today: the row then has a line of the posts under us.
                        danas=HTML: what answers the same question for today (the largest bets, read every hour: ui/makro_hrpe.py) then stands in its place
    potpis(lang, v)     the credit the licence asks for, once at the foot of the page
    danas(lang, v, dan) the sentences for the first screen of the new look (ui/danas.py) after a day with a large hour and no fewer failed bets than usual,
                        else ""; that page carries potpis() too

While the switch is off (silom/config.json) podaci_za() is {} and every one of them is empty. The conclusion first, the numbers closed under it. Real numbers of one exchange, which the app does not name: "na jednoj velikoj burzi". A bet that
was closed is a failed one, "propala oklada"; "na silu" stands once, as the explanation. The words never say what moved the price, which came first or where the price
goes. What is said of one hour is said of silom/podaci.vrh(), the one with the most dollars; no sentence calls it the worst, because another hour can have a larger part of
its trading. A picture that is no longer about today (_proslo) is told in the past tense with its date, and so are its numbers. The two colours are the page's own
(ui/makrosit: longs, shorts), as in the charts below; the letters are those of the new look (28, 18, 16, 14 and 12 px). An hour is told by the reader's clock (Zagreb, UTC in
English), a day in the closed numbers is one UTC day. A tap, the mouse or the arrow keys choose a bar; its numbers stand under the chart.
"""
import datetime as dt
import json
import re
import time

from likvidacije.slozi import ZG
from makrosit import izvori
from makrosit.tumac import num, pct, price
from silom import podaci as P
from ui.html import esc
from ui.likvidacije import datum, iznos
from ui.zakljucci import mnozina

N = "\u00a0"
GORE, CIJENA, IZMEDU, STUPCI, PUCA, DNO = 20, 104, 36, 96, 100, 20        # px: the words on top, the price, the words between, the bars of the two charts, the scale
HYDRO, CC = "https://reservoir.hydromancer.xyz", "https://creativecommons.org/licenses/by/4.0/"

TX = {
    "hr": dict(
        h_a="Koliko je oklada propalo na jednoj velikoj burzi", h_b="Gdje bi propale sljedeće oklade", h_b0="Gdje bi oklade propale {d}",
        svaki="U jednom satu svaki {n}.\u00a0dolar bio je propala oklada.", malo_ih="Ni u satu s najviše propalih oklada nije ih propalo mnogo.",
        gdje="Bilo je to {d}, u trgovanju Bitcoinom na jednoj velikoj burzi.",
        sto="Kad cijena ode predaleko protiv oklade s posuđenim novcem, burza okladu zatvori na silu: oklada je propala.",
        okvir="Tri dana zaredom s najviše propalih oklada u mjesecu do {d}. Najviši stupac je taj sat.",
        cijena="Cijena Bitcoina: od {a} do {b}", silom="Propale oklade po satima", vrh="{v} u jednom satu", dodir="dodirni za brojke",
        rast="oklade na rast", pad="oklade na pad", sat="{d} od {a} do {b} h",
        h_par="Dva jednaka pada, dvije različite priče", vise="propale oklade: {n} od 100 dolara trgovanja", manje="propale oklade: samo {n} od 100 dolara; ostalo je bilo obično trgovanje",
        nista="gotovo bez propalih oklada; bilo je to obično trgovanje",
        obican=("U običnom satu na propale oklade otpada manje od pola dolara od 100.", "U običnom satu na propale oklade otpada manje od 1 dolara od 100.", "U običnom satu na propale oklade otpada oko {n} od 100 dolara."),
        prvo="To ne kaže što je bilo prvo, pomak cijene ili propale oklade.",
        dan="Zadnji dan, {d}: na jednoj velikoj burzi propalo je {a} oklada na rast i {b} oklada na pad Bitcoina.",
        jucer="Jučer je na jednoj velikoj burzi propalo {a} oklada na rast i {b} oklada na pad Bitcoina.",
        obican_d="Običan dan je oko {v}.",
        svaki_j="U\u00a0jednom satu svaki {n}.\u00a0dolar trgovanja bio je propala oklada, a u običnom {o}.", obican_j=("manje od pola dolara od 100", "manje od 1 dolara od 100", "oko {n} od 100 dolara"),
        o_sat="{s}: propalo {v}, {n} od 100 dolara trgovanja, cijena {p}.", o_nula="{s}: propalo {v}, cijena {p}.", nula="gotovo ništa", malo="manje od 0,1\u00a0mil.\u00a0$", manje1="manje od 1",
        brojke="Prikaži brojke", th_a=("Dan", "Bitcoin", "Na rast", "Na pad", "Od 100 $"),
        sitno_a="Iznosi propalih oklada su u milijunima dolara. Zadnji stupac: koliko je to od 100 dolara trgovanja. Dan se broji od ponoći do ponoći po svjetskom vremenu (UTC). "
                "Ovo je samo jedna burza, na svima zajedno ih je više.",
        puca="Padne li Bitcoin 5 %, na jednoj velikoj burzi propale bi oklade na rast vrijedne {a}. Poraste li 5 %, propale bi oklade na pad vrijedne {b}.",
        pukle="Da je Bitcoin {d} pao 5 %, na jednoj velikoj burzi propale bi oklade na rast vrijedne {a}. Da je porastao 5 %, propale bi oklade na pad vrijedne {b}.",
        stanje="Stanje {d}, pri cijeni od {p}. Pokazuje tko je izložen, a ne kamo ide cijena.", stanje0="Stanje {d}, pri cijeni od {p}. Pokazuje tko je tada bio izložen, a ne kamo ide cijena.",
        o_nize="Od {a} do {b} % niže: {v}, {n} {r}.", o_vise="Od {a} do {b} % više: {v}, {n} {r}.", o_jedan=" Jedan sam drži {v}.", o_jedan0=" Jedan sam držao je {v}.", racuna=("račun", "računa", "računa"),
        th_b=("Ako Bitcoin", "Propalo bi", "Računa"), th_b0=("Da je Bitcoin {d}", "Propalo bi", "Računa"), nize="padne {n} %", nize0="pao {n} %", vise_k="poraste {n} %", vise_k0="porastao {n} %",
        sitno_b="Vlasnik okladu može promijeniti ili zatvoriti u svakom trenutku. Nije savjet.",
        opis_a="Cijena Bitcoina i propale oklade po satima, od {a} do {b}.", opis_b="Oklade na Bitcoin {d} prema cijeni na kojoj bi propale, do 15 % niže i više.",
        potpis="Propale oklade: podaci {h}, {c}, zbrojili smo ih po satu i cijeni."),
    "en": dict(
        h_a="How many bets failed on one large exchange", h_b="Where the next bets would fail", h_b0="Where bets would have failed on {d}",
        svaki="In a single hour one dollar in {n} was a failed bet.", malo_ih="Even in the hour with the most failed bets few failed.",
        gdje="That was on {d}, in Bitcoin trading on one large exchange.",
        sto="When the price goes too far against a bet with borrowed money, the exchange closes the bet by force: it has failed.",
        okvir="The three days in a row with the most failed bets in the month to {d}. The highest bar is that hour.",
        cijena="Bitcoin's price: from {a} to {b}", silom="Failed bets, hour by hour", vrh="{v} in one hour", dodir="tap for the numbers",
        rast="bets on a rise", pad="bets on a fall", sat="{d}, {a:02d}:00 to {b:02d}:00 UTC",
        h_par="Two equal falls, two different stories", vise="failed bets: {n} of 100 dollars traded", manje="failed bets: only {n} of 100 dollars; the rest was ordinary trading",
        nista="almost no failed bets; it was ordinary trading",
        obican=("In a usual hour failed bets are less than half a dollar of 100.", "In a usual hour failed bets are less than 1 dollar of 100.", "In a usual hour failed bets are about {n} of 100 dollars."),
        prvo="This does not say which came first, the move of the price or the failed bets.",
        dan="The last day, {d}: {a} of bets on a rise and {b} of bets on a fall of Bitcoin failed on one large exchange.", obican_d="A usual day has about {v}.",
        jucer="Yesterday {a} of bets on a rise and {b} of bets on a fall of Bitcoin failed on one large exchange.",
        svaki_j="In a single hour one dollar in {n} of all trading was a failed bet, in a usual hour {o}.", obican_j=("less than half a dollar of 100", "less than 1 dollar of 100", "about {n} of 100 dollars"),
        o_sat="{s}: {v} failed, {n} of 100 dollars traded, price {p}.", o_nula="{s}: {v} failed, price {p}.", nula="almost nothing", malo="less than $0.1M", manje1="less than 1",
        brojke="Show the numbers", th_a=("Day", "Bitcoin", "On a rise", "On a fall", "Of $100"),
        sitno_a="Amounts of failed bets are in millions of dollars. Last column: how much that is of 100 dollars traded. A day runs from midnight to midnight UTC. "
                "This is only one exchange, all of them together have more.",
        puca="If Bitcoin falls 5%, bets on a rise worth {a} would fail on one large exchange. If it rises 5%, bets on a fall worth {b} would fail.",
        pukle="Had Bitcoin fallen 5% on {d}, bets on a rise worth {a} would have failed on one large exchange. Had it risen 5%, bets on a fall worth {b} would have.",
        stanje="As of {d}, at a price of {p}. It shows who is exposed, not where the price goes.", stanje0="As of {d}, at a price of {p}. It shows who was exposed then, not where the price goes.",
        o_nize="{a} to {b}% lower: {v}, {n} {r}.", o_vise="{a} to {b}% higher: {v}, {n} {r}.", o_jedan=" One of them alone holds {v}.", o_jedan0=" One of them alone held {v}.", racuna=("account", "accounts", "accounts"),
        th_b=("If Bitcoin", "Would fail", "Accounts"), th_b0=("Had Bitcoin on {d}", "Would have failed", "Accounts"), nize="falls {n}%", nize0="fallen {n}%", vise_k="rises {n}%", vise_k0="risen {n}%",
        sitno_b="The owner can change or close a bet at any moment. Not advice.",
        opis_a="Bitcoin's price and the bets that failed, hour by hour, {a} to {b}.", opis_b="Bets on Bitcoin on {d} by the price at which they would fail, up to 15% lower and higher.",
        potpis="Failed bets: data by {h}, {c}, summed up by us per hour and price."),
}


# ---------- words -------------------------------------------------------------------------------------------------------

def _sat(ts, lang):
    return dt.datetime.fromtimestamp(ts, ZG if lang == "hr" else dt.timezone.utc)


def _dan(ts, lang, kratko=False):
    return datum(_sat(ts, lang).date().isoformat(), lang, kratko)


def _kada(ts, lang):
    """The hour that starts at ts: "3. 12. od 10 do 11 h" / "Dec 3, 09:00 to 10:00 UTC"."""
    h = _sat(ts, lang).hour
    return TX[lang]["sat"].format(d=_dan(ts, lang, True), a=h, b=h + 1)


def _pomak(x, lang, dec=1):
    return pct(x, lang, dec, signed=x is None or abs(x) >= .0005).replace("-", "−").replace(" ", N)


def _px(x, lang):
    return price(x, lang).replace(" ", N)


def _iznos(u, lang, malo="malo"):
    """An amount; one that would be rounded to nothing is told in words, never as 0."""
    return iznos(u, lang) if u >= 5e4 else TX[lang][malo]


def _od100(u, lang):
    return TX[lang]["manje1"] if u < .95 else str(round(u))


def _jako(s):
    """A sentence as HTML, its amounts in bold."""
    return re.sub(r"[\d.,]+\u00a0(?:mil|mlrd)\.\u00a0\$|\$[\d.,]+[MB]", r"<b>\g<0></b>", esc(s))


def _naj(lang, sati, r):
    """The conclusion of the first card: the forced part of its hour r as "every 7th dollar". That there were few only when not one hour of the month was a large one."""
    return TX[lang]["svaki" if any((x["udio"] or 0) >= P.VELIK_SAT for x in sati) else "malo_ih"].format(n=round(100 / r["udio"]))


def _obican(lang, o, kljuc="obican"):
    """What a usual hour has, o = its forced part of 100 dollars."""
    return TX[lang][kljuc][0 if o < .5 else 1 if o < 1 else 2].format(n=round(o))


def _staro(v, now):
    """How many days ago the picture of the open bets was taken."""
    return (_sat(now, "en").date() - dt.date.fromisoformat(v["slika"]["dan"])).days


def _proslo(v, now):
    """Is that picture about its own day only: some days old, or the price has since moved, so that "5 % lower" is another price today than it was in the picture."""
    px = v["slika"]["px"]
    return _staro(v, now) > P.STARO_D or abs((v.get("sada") or v["dani"][-1]["px"] or px) / px - 1) >= P.ODMAK


def recenica_pucanja(lang, v, now):
    """What breaks 5 % down and 5 % up; about today while the picture is fresh, else about its own day. "" without a picture of the last month."""
    if not v.get("slika") or _staro(v, now) > P.DANA:
        return ""
    t = TX[lang]["pukle" if _proslo(v, now) else "puca"]
    return t.format(d=datum(v["slika"]["dan"], lang), a=_iznos(P.do(v["slika"], -5)[0], lang), b=_iznos(P.do(v["slika"], 5)[0], lang)).replace("5 %", f"5{N}%")


def podaci_za(M):
    """What the cards show, {} while the switch is off, or the numbers of that exchange are off the app (makrosit/izvori.json). M: the macro reading, with today's price on the
    same exchange ("sada")."""
    v = P.citaj() if izvori.smije(("hyperliquid",), "app") else {}
    return v and {**v, "sada": (M.get("btc") or {}).get("price")}


def danas(lang, v, dan):
    """For the first screen, as HTML: its yesterday ("2026-12-03"), only when we have that day, its hour was a large one (P.VELIK_SAT) and at least as much
    failed as on a usual day: of 171 days (July to December 2026) 59 had such an hour, 13 of them with fewer failed bets than usual."""
    t, d, r = TX[lang], next((x for x in v.get("dani", ()) if x["dan"] == dan), None), P.vrh([r for r in v.get("sati", ()) if P.dan_od(r["sat"]) == dan])
    if not r or r["udio"] < P.VELIK_SAT or d["rast"] + d["pad"] < v["obican_dan"]:
        return ""
    return (_jako(t["jucer"].format(a=_iznos(d["rast"], lang), b=_iznos(d["pad"], lang)))
            + esc(f" {t['obican_d'].format(v=iznos(v['obican_dan'], lang))} {t['svaki_j'].format(n=round(100 / r['udio']), o=_obican(lang, v['obican'], 'obican_j'))}"))


# ---------- the parts both charts share ----------------------------------------------------------------------------------

def _graf(lang, H, n, i, crtez, natpisi, opis, strane=False):
    """A chart of n equal bars, H px high: bar i is marked and its numbers stand under the picture; the script changes the choice. strane: each side has its own half of the
    picture, and its name stands under it; there the mark ends under the number that stands over the highest bar."""
    vrh = GORE + 16 * strane
    legenda = "".join(f"<span><i class={k} aria-hidden=true></i>{esc(TX[lang][k])}</span>" for k in ("rast", "pad"))
    return (f"<div class=zns-g data-i={i} data-t='{esc(json.dumps(natpisi, ensure_ascii=False))}'><svg width='100%' height={H} role=img aria-label='{esc(opis)}'>"
            f"<rect class=zns-m x='{100 * i / n:.2f}%' y={vrh} width='{100 / n:.2f}%' height={H - vrh - DNO} />{crtez}</svg>"
            f"<p class='zns-l{' zns-lp' if strane else ''}'>{legenda}</p><p class=zns-t aria-live=polite>{esc(natpisi[i])}</p></div>")


def _tekst(cls, x, y, tekst, sidro="start", dx=0):
    return f"<text class={cls} x='{x:.2f}%' y={y:.1f} dx={dx} text-anchor={sidro}>{esc(tekst)}</text>"


def _brojke(lang, glava, redci, sitno, jos=""):
    n = lambda i: " class=n" if i else ""   # noqa: E731
    th = "".join(f"<th{n(i)}>{esc(x)}</th>" for i, x in enumerate(glava))
    td = "".join("<tr>" + "".join(f"<td{n(i)}>{esc(x)}</td>" for i, x in enumerate(r)) + "</tr>" for r in redci)
    return (f"<details class=zns-b><summary>{esc(TX[lang]['brojke'])}</summary><table class='nomob nostk nocols nopage'><thead><tr>{th}</tr></thead><tbody>{td}</tbody></table>"
            f"{jos}<p class=zns-s>{esc(sitno)}</p></details>")


# ---------- card 1: how many failed ------------------------------------------------------------------------------------

def _graf_sati(lang, w):
    """The price of the three days and, under it, what was closed by force in every hour: bets on a rise at the bottom of a bar, bets on a fall on it."""
    t, sati, n = TX[lang], w["sati"], len(w["sati"])
    px, naj = [r["px"] for r in sati if r["px"]], w["vrh"]["rast"] + w["vrh"]["pad"]
    vrh, dno = GORE + CIJENA + IZMEDU, GORE + CIJENA + IZMEDU + STUPCI
    x = lambda i: 100 * i / n   # noqa: E731
    y = lambda p: GORE + 4 + (CIJENA - 8) * (max(px) - p) / ((max(px) - min(px)) or 1)   # noqa: E731
    dani = "".join(f"<line class=dn x1='{x(i):.2f}%' x2='{x(i):.2f}%' y1={GORE} y2={dno} />" + _tekst("da", x(i), dno + 15, _dan(r["sat"], lang, True), dx=4)
                   for i, r in enumerate(sati) if not _sat(r["sat"], lang).hour)
    crta = " ".join(f"{i + .5} {y(r['px']):.1f}" for i, r in enumerate(sati) if r["px"])
    put = {"rast": "", "pad": ""}
    for i, r in enumerate(sati):
        d = dno
        for k in put:
            h = r[k] / naj * STUPCI
            if h >= .5:                                  # under half a pixel there is nothing to see; the words under the chart say it
                put[k] += f"M{i + .12:.2f} {d:.1f}h.76v{-max(h, 1):.1f}h-.76z"
                d -= max(h, 1) + 1
    slika = (f"<svg width='100%' height={dno + 1} viewBox='0 0 {n} {dno + 1}' preserveAspectRatio=none><path class=cr d='M{crta}'/>"
             + "".join(f"<path class={k} d='{d}'/>" for k, d in put.items()) + f"</svg><line class=os x1=0 x2='100%' y1={dno} y2={dno} />")
    i = sati.index(w["vrh"])
    lijevo = i < n / 2                                   # the words stand beside the highest bar, on the side with more room
    slika += _tekst("vr", x(i + lijevo), vrh + 11, t["vrh"].format(v=iznos(naj, lang)), "start" if lijevo else "end", 5 if lijevo else -5)
    prije = (-9, 0)
    for broj, r in enumerate(w["par"] or (), 1):
        i, yy = sati.index(r), y(r["px"])
        yy += 22 if i - prije[0] < 7 and abs(yy - prije[1]) < 22 else 0         # two marks never lie on each other
        slika += f"<circle cx='{x(i + .5):.2f}%' cy={yy:.1f} r=10 />" + _tekst("br", x(i + .5), yy + 4.5, broj, "middle")
        prije = i, yy
    natpisi = [t["o_sat" if r["rast"] + r["pad"] >= 5e4 and r["udio"] else "o_nula"].format(
        s=_kada(r["sat"], lang), v=_iznos(r["rast"] + r["pad"], lang, "nula"), n=_od100(r["udio"] or 0, lang), p=_pomak(r["pomak"], lang)) for r in sati]
    return _graf(lang, dno + DNO, n, sati.index(w["vrh"]), dani + slika + _tekst("da", 0, 12, t["cijena"].format(a=_px(px[0], lang), b=_px(px[-1], lang)))
                 + _tekst("da", 0, vrh - 14, f"{t['silom']} · {t['dodir']}"), natpisi, t["opis_a"].format(a=_dan(sati[0]["sat"], lang), b=_dan(sati[-1]["sat"], lang)))


def _dva_pada(lang, par):
    t, vise = TX[lang], max(par, key=lambda r: r["udio"])
    red = "".join(f"<li><b>{esc(_kada(r['sat'], lang))}: {esc(_pomak(r['pomak'], lang))}</b>"
                  f"<span>{esc(t['vise' if r is vise else 'manje' if r['udio'] >= .95 else 'nista'].format(n=_od100(r['udio'], lang)))}</span></li>" for r in par)
    return f"<h3>{esc(t['h_par'])}</h3><ol class=zns-p>{red}</ol>"


def _tri_dana(lang, v):
    """What the first card draws: its three days from midnight to midnight of the reader's clock."""
    return P.prozor(v, int(_sat(v["prvi"] * P.D, lang).utcoffset().total_seconds()))


def _zatvoreno(lang, v, now):
    """The first card, "" when not one hour with a forced closing is known, or no price yet (the past comes without one: silom/posao.cijene)."""
    t, w = TX[lang], _tri_dana(lang, v)
    if not w["vrh"] or not w["vrh"]["udio"] or not any(r["px"] for r in w["sati"]):
        return ""
    d, jucer = v["dani"][-1], v["dani"][-1]["dan"] == P.dan_od(now - P.D)
    zadnji = (f"<p class=zns-s>{esc(t['jucer' if jucer else 'dan'].format(d=datum(d['dan'], lang), a=_iznos(d['rast'], lang), b=_iznos(d['pad'], lang)))} "
              f"{esc(t['obican_d'].format(v=iznos(v['obican_dan'], lang)))}</p>")
    m = lambda x: num(x / 1e6, lang, 0 if x >= 1e7 else 1)   # noqa: E731
    redci = [(datum(x["dan"], lang, True), _pomak(x["pomak"], lang), m(x["rast"]), m(x["pad"]), "–" if x["udio"] is None else num(x["udio"], lang, 1)) for x in reversed(v["dani"])]
    return (f"<section class=zns><h3 class=zns-h>{esc(_naj(lang, v['sati'], w['vrh']))}</h3><p>{esc(t['gdje'].format(d=_dan(w['vrh']['sat'], lang)))} {esc(t['sto'])}</p>"
            f"<p class=zns-s>{esc(t['okvir'].format(d=datum(d['dan'], lang)))}</p>{_graf_sati(lang, w)}{_dva_pada(lang, w['par']) if w['par'] else ''}"
            f"<p class=zns-s>{esc(_obican(lang, v['obican']))} {esc(t['prvo'])}</p>{zadnji if jucer else ''}{_brojke(lang, t['th_a'], redci, t['sitno_a'], '' if jucer else zadnji)}</section>")


# ---------- card 2: where the open ones would fail ------------------------------------------------------------------------

def _graf_pucanja(lang, slika, proslo=False):
    """A bar for every per cent from the price: the bets on a rise break under it, those on a fall over it. proslo: as _proslo() says."""
    t, n, dno, po = TX[lang], 2 * P.KORAKA, GORE + PUCA, {k["korak"] + P.KORAKA: k for k in slika["koraci"]}
    usd = [po[i]["rast"] + po[i]["pad"] if i in po else 0 for i in range(n)]
    naj, out, natpisi = usd.index(max(usd)), "", []
    for i, u in enumerate(usd):
        h, k, x = max(u / usd[naj] * (PUCA - 16), 1.5), i - P.KORAKA, po.get(i)
        if u:           # the free end is round: the box cuts off the lower corners
            out += (f"<svg x='{100 * (i + .1) / n:.2f}%' y={dno - h:.1f} width='{80 / n:.2f}%' height={h:.1f}><rect class={'rast' if k < 0 else 'pad'} width='100%' height={h + 6:.1f} rx=3 /></svg>")
        r = x["n_rast"] + x["n_pad"] if x else 0
        s = t["o_nize" if k < 0 else "o_vise"].format(a=-k - 1 if k < 0 else k, b=-k if k < 0 else k + 1, v=_iznos(u, lang, "nula"), n=num(r, lang), r=mnozina(r, *t["racuna"]) if lang == "hr" else t["racuna"][r != 1])
        natpisi.append((s + (t["o_jedan" + "0" * proslo].format(v=iznos(x["naj"], lang)) if r > 1 and x["naj"] >= u / 2 else "")).replace(" %", N + "%"))
    out += _tekst("vr", 100 * (naj + .5) / n, GORE + 11, iznos(usd[naj], lang), "start" if naj < 3 else "end" if naj > n - 4 else "middle")
    out += (f"<line class=os x1=0 x2='100%' y1={dno} y2={dno} /><line class=sad x1='50%' x2='50%' y1=2 y2={dno + 5} />" + _tekst("vr", 50, 12, _px(slika["px"], lang), dx=6)
            + "".join(_tekst("da", 100 * (k + P.KORAKA) / n, dno + 15, _pomak(k / 100, lang, 0), "middle") for k in (-10, -5, 5, 10)))
    return _graf(lang, dno + DNO, n, naj, out, natpisi, t["opis_b"].format(d=datum(slika["dan"], lang)), strane=True)


def _pucanja(lang, v, now):
    """The second card, "" without a picture of the open bets from the last month."""
    t, recenica = TX[lang], recenica_pucanja(lang, v, now)
    if not recenica:
        return ""
    d, proslo = datum(v["slika"]["dan"], lang), _proslo(v, now)
    x = lambda k: t[k + "0" * proslo]   # noqa: E731 - the words for a picture of its own day only
    redci = [(x("nize" if k < 0 else "vise_k").format(n=abs(k)), _iznos(u, lang), num(r, lang)) for k, (u, r) in ((k, P.do(v["slika"], k)) for k in (-5, -10, -15, 5, 10, 15))]
    glava = [s.format(d=datum(v["slika"]["dan"], lang, True)) for s in x("th_b")]
    return (f"<section class=zns><h3>{esc(x('h_b').format(d=d))}</h3><p class=zns-1>{_jako(recenica)}</p><p class=zns-s>{esc(x('stanje').format(d=d, p=_px(v['slika']['px'], lang)))}</p>"
            f"{_graf_pucanja(lang, v['slika'], proslo)}{_brojke(lang, glava, redci, t['sitno_b'])}</section>")


# ---------- the block -----------------------------------------------------------------------------------------------------

def redak(lang, v, now=None, danas=""):
    """The line of the closed row, "" when it would not be about today, and both cards with their styles. The row is the heading, so the <h2> is cut off there
    (ui/trzisteapp)."""
    now = now or time.time()
    svjeza = bool(v and v["slika"]) and not _proslo(v, now)
    karte = _zatvoreno(lang, v, now) + (_pucanja(lang, v, now) if svjeza or not danas else "") if v else ""
    if not karte:
        return "", ""
    if danas and not svjeza:
        karte += f"<div class=zns-d>{danas}</div>"
    return (recenica_pucanja(lang, v, now) if svjeza else "",
            f"<h2 class=s>{esc(TX[lang]['h_a'])}</h2><div class=zns-2>{karte}</div><style>{CSS}</style><script>{JS}</script>")


def potpis(lang, v):
    """The credit CC BY 4.0 asks for: who made the data, the licence, and that we changed it."""
    if not v:
        return ""
    veza = lambda url, ime: f'<a href="{url}" rel="nofollow noopener" target=_blank>{ime}</a>'   # noqa: E731
    return f"<p class=zns-c>{TX[lang]['potpis'].format(h=veza(HYDRO, 'Hydromancer Reservoir'), c=veza(CC, 'CC BY 4.0'))}</p>"


CSS = """
.zns-2{display:grid;grid-template-columns:minmax(0,1fr);gap:36px;margin:4px 0 32px}.ms .zns-2~h2.s{font-size:18px;line-height:24px;border-top:1px solid var(--line);padding-top:24px;margin:0 0 8px}
.ms .zns h3{font-size:18px;line-height:24px;font-weight:600;letter-spacing:-.01em;color:var(--fg);margin:0 0 8px;text-wrap:balance}.ms .zns .zns-g~h3{margin-top:28px}.ms .zns .zns-g+p{margin-top:10px}
.ms .zns-d .hrp{margin-top:0}.ms .zns-d .hrp h3{font-size:18px;line-height:24px;font-weight:600}
.ms .zns .zns-h{font:600 28px/34px "Inter Display",Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;letter-spacing:-.018em;margin:8px 0}
.ms .zns p{font-size:16px;line-height:24px;color:var(--mut);margin:0 0 10px;max-width:none;text-wrap:pretty}.ms .zns .zns-1{color:var(--fg)}.zns b{font-weight:600}.ms .zns .zns-s{font-size:14px;line-height:20px}
.zns-g{margin:14px 0 0;touch-action:pan-y}.zns-g>svg{display:block;overflow:visible;cursor:pointer}.zns-g:focus-visible{outline:2px solid var(--acc,#4f46e5);outline-offset:4px;border-radius:6px}
.ms .zns .zns-t{color:var(--fg);font-size:14px;line-height:20px;min-height:40px;margin:0}
.zns svg .zns-m{fill:#eef1f8}.zns svg .rast{fill:var(--ms-long)}.zns svg .pad{fill:var(--ms-short)}.zns svg .cr{fill:none;stroke:var(--fg);stroke-width:2;stroke-linejoin:round;vector-effect:non-scaling-stroke}
.zns svg .dn{stroke:var(--line)}.zns svg .os{stroke:#c9ced9}.zns svg .sad{stroke:var(--fg)}.zns svg circle{fill:#fff;stroke:var(--fg);stroke-width:1.5}
.zns svg text{font-size:12px;fill:var(--mut);paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}.zns svg .vr,.zns svg .br{fill:var(--fg);font-weight:600}.zns svg .br{stroke:none}
.ms .zns .zns-l{display:flex;flex-wrap:wrap;gap:2px 18px;font-size:14px;line-height:20px;margin:8px 0}.ms .zns .zns-lp{justify-content:space-between}
.zns-l i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:7px}.zns-l i.rast{background:var(--ms-long)}.zns-l i.pad{background:var(--ms-short)}
.zns-p{list-style:none;counter-reset:p;margin:0 0 12px;padding:0}.zns-p li{counter-increment:p;position:relative;padding:10px 0 10px 36px;border-bottom:1px solid var(--line);margin:0;font-size:16px;line-height:24px;color:var(--fg)}
.zns-p li:before{content:counter(p);position:absolute;left:0;top:11px;width:19px;height:19px;border:1.5px solid var(--fg);border-radius:50%;font-size:12px;line-height:19px;text-align:center;font-weight:600}
.zns-p b,.zns-p span{display:block}.zns-p span{font-size:14px;line-height:20px;color:var(--mut)}
.ms .zns details.zns-b{border:0;padding:0;margin:0;background:none}.ms .zns-b>summary{display:flex;align-items:center;gap:9px;min-height:44px;padding:0;font-size:16px;font-weight:600;color:var(--acc,#4f46e5);cursor:pointer;list-style:none}
.zns-b>summary::-webkit-details-marker{display:none}.ms .zns-b>summary:after{content:"";flex:none;width:6px;height:6px;border:solid currentColor;border-width:0 1.75px 1.75px 0;transform:rotate(45deg) translate(-2px,-2px);background:none}
.ms .zns-b[open]>summary:after{transform:rotate(225deg) translate(-2px,-2px)}
.ms .zns table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}.ms .zns th,.ms .zns td{padding:8px 0;font-size:14px;line-height:20px;border-bottom:1px solid var(--line);text-align:left;font-weight:400;color:var(--fg);background:none;white-space:nowrap}
.ms .zns th{font-size:12px;color:var(--mut);text-transform:none;letter-spacing:0}.ms .zns .n{text-align:right;padding-left:8px}.ms .zns .zns-b p{margin:10px 0 0}
.zns-c{font-size:14px;line-height:20px;color:var(--mut);margin:18px 0 0}.zns-c a{padding:14px 0;color:var(--acc)}
@media(min-width:900px){.zns-2{grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:72px;align-items:start}.ms .zns+.zns>h3,.ms .zns+.zns-d .hrp h3{margin-top:12px}}
"""

# One bar is chosen at a time: a tap, the mouse over the chart, a finger drawn sideways or the arrow keys. A finger that only scrolls changes nothing.
JS = ("(function(){document.querySelectorAll('.zns-g:not([data-on])').forEach(function(g){g.dataset.on=1;var s=g.querySelector('svg'),m=s.querySelector('.zns-m'),p=g.querySelector('.zns-t'),"
      "t=JSON.parse(g.dataset.t),n=t.length,i=+g.dataset.i,x=null;function go(k){k=Math.max(0,Math.min(n-1,k));if(k!==i){i=k;m.setAttribute('x',100*i/n+'%');p.textContent=t[i]}}"
      "function at(e){var r=s.getBoundingClientRect();if(r.width)go(Math.floor((e.clientX-r.left)/r.width*n))}s.addEventListener('click',at);"
      "s.addEventListener('pointerdown',function(e){x=e.clientX});['pointerup','pointercancel'].forEach(function(k){s.addEventListener(k,function(){x=null})});"
      "s.addEventListener('pointermove',function(e){if(e.pointerType==='mouse'||x!==null&&Math.abs(e.clientX-x)>8)at(e)});g.tabIndex=0;"
      "g.addEventListener('keydown',function(e){var k=e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0;if(k){e.preventDefault();go(i+k)}})})})()")
