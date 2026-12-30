"""Coini and the page of a coin in the new look (29.12.2026., vlasnik: "da je makro naš fokus i veliki coinovi"; ui/ekran.py): what yesterday was, and whether a coin
went with the market or alone.

    stranica(html, path, upit, lang)    today's finished /projekti or /projekti/<id> of this reader -> (the new page, when its prices are from)

    /projekti         one sentence about yesterday, every big coin as a dot, the next two dates, then a row a coin, the largest move against its habit first;
                      ?v=vrijednost the most valuable first, ?v=datumi all dates
    /projekti/<id>    the conclusion of its day, its price, the market or alone, its year beside Bitcoin, the range of seven days; then "O projektu": today's
                      page as it is, without the three blocks that now stand on top. What those said more is closed under the new ones

No formula of its own: a day is told by projekti/dan.py in the words and pictures of ui/danstr.py and ui/danas.py, the market by makrosit/stanje.py, the range by
prognoza/. All that is new on a page is of one day, the last finished one, and the top bar says when it ended; only a range can start from the day before, for an hour
of the morning, and says so. The subject of a sentence is the price, one gender for all names. Stored rows only, a few small reads. Both languages are written here;
the licence credit stands once, at the foot."""
import datetime as dt
import re
import time
from urllib.parse import parse_qs

from makrosit import stanje as ST
from projekti import dan as D, kretanje as KR, podaci as P, serija as S
from ui import danas, danstr, graf, prognozastr, projektistr
from ui.danas import DALJE, N, _safe
from ui.html import esc

PUT = projektistr.PUT
VELIKA = 6.5                       # px: the radius of a dot, larger than on Danas
USKORO = 2                         # so many of the next dates stand on the list
GOTOVO = .15                       # "almost all" of a change went with somebody while the rest is no larger part of it
VRH, DNO, VISINA = 22, 120, 142    # px of the year's chart: the highest and the lowest place of a line, the axis; room for words over and under them
NATPIS = 47                        # percent of its width the words beside the pale line take on the narrowest phone

TX = {
    "hr": dict(
        naslov="Coini", pomak=("porasla", "pala"),
        dan=dict(trziste="Cijena je {pomak} zajedno s {s_kim}.", oboje="Cijena je {pomak} s {kratko}, ali {koliko} nego inače.", drugi="Cijena je {pomak} kao i većina velikih coina.",
                 podijeljeni="Cijena nije išla za Bitcoinom.", obican="Bio je to običan dan.", sam="Cijena je išla svojim putem.", premalo="Još ne znamo ide li cijena za Bitcoinom."),
        ili="Tržište ili sam?", s="Zajedno s Bitcoinom", svoje="Samo {i}", razlika="Razlika", kao="da je išla za njim kao inače", obicno="toliko se miče i običnog dana",
        dakle=("{Pomak} je {x}, dakle gotovo sve je išlo zajedno s {s_kim}.", "{Pomak} je {x}, dakle više od toga.", "{Pomak} je {x}, dakle manje od toga."),
        prije=("Dan prije cijena nije išla za Bitcoinom", "Dan prije cijena je išla s Bitcoinom"), isto="{btc}, a {i} {samo}{x}.", drugo="{btc}, a ova je cijena {pomak} {x}.",
        nista="{btc}, a ova se cijena gotovo nije pomaknula.", godina=("Cijena uz Bitcoin", "Zadnjih godinu dana"), cijena=("Inače", "Cijena inače"), kao_btc="da je išla kao Bitcoin",
        opis="{i} {a}, Bitcoin {b}.", sam="O projektu",
        po={"": ("Najveći pomaci", "{Kad}, mjereno prema tome koliko se koji coin inače miče.", "Po vrijednosti", "?v=vrijednost#svi"),
            "vrijednost": ("Po vrijednosti", "Vrijednost svih tokena i pomak {kad}.", "Po pomaku", "#svi")},
        zajedno="zajedno ", usporedba="za usporedbu", malo="premalo podataka za usporedbu", bez="još nema cijene", bez_pomaka="pomak nije poznat", samo_px="Cijena jučer na kraju dana.",
        kraj_dana="Cijena na kraju dana {kad}", cijene="Cijene su s kraja tog dana.", top30=("Ovih {n} pratimo pobliže. Najveći po vrijednosti su u ", "Top 30"),
        rijec=danstr.TX["hr"]["rijec"],
        dolazi="Što dolazi", svi="Svi datumi", veliki="Veliki coini"),
    "en": dict(
        naslov="Coins", pomak=("rose", "fell"),
        dan=dict(trziste="The price {pomak} together with {s_kim}.", oboje="The price {pomak} with {kratko}, but {koliko} than usual.", drugi="The price {pomak} like most of the big coins.",
                 podijeljeni="The price did not follow Bitcoin.", obican="It was an ordinary day.", sam="The price went its own way.", premalo="We do not know yet whether it follows Bitcoin."),
        ili="With the market or on its own?", s="Together with Bitcoin", svoje="{i} alone", razlika="The difference", kao="if it had followed Bitcoin as usual", obicno="as much as on an ordinary day",
        dakle=("It {pomak} {x}, so almost all of it went together with {s_kim}.", "It {pomak} {x}, so more than that.", "It {pomak} {x}, so less than that."),
        prije=("The day before it did not follow Bitcoin", "The day before it went with Bitcoin"), isto="{btc}, {i} {samo}{x}.", drugo="{btc} while this price {pomak} {x}.",
        nista="{btc} while this price hardly moved.", godina=("The price beside Bitcoin", "The last year"), cijena=("It", "The price"), kao_btc="had it moved like Bitcoin",
        opis="{i} {a}, Bitcoin {b}.", sam="About the project",
        po={"": ("Largest moves", "{Kad}, measured against how much each coin usually moves.", "By value", "?v=vrijednost#svi"),
            "vrijednost": ("By value", "The value of all tokens and how they moved {kad}.", "By size of move", "#svi")},
        zajedno="together ", usporedba="for comparison", malo="too little data to compare", bez="no price yet", bez_pomaka="change not known", samo_px="The price at the end of yesterday.",
        kraj_dana="The price at the end of {kad}.", cijene="The prices are from the end of that day.", top30=("These are the {n} we follow closely. The largest by value are in ", "Top 30"),
        rijec=dict(obican="ordinary day", trziste="with {s_kim}", oboje="with {s_kim}, but {koliko}", drugi="like the others", podijeljeni="unlike Bitcoin", sam="its own way"),
        dolazi="What comes next", svi="All dates", veliki="Big coins"),
}

CSS = """<style>
.ds .ms-nat{font-weight:600}.co{--pale:#a9b1c2}#svi,#datumi{scroll-margin-top:64px}
.co-l{margin-top:8px;border-bottom:1px solid var(--line)}.co-l a{display:grid;grid-template-columns:minmax(0,1fr) auto 18px;gap:0 10px;align-items:baseline;min-height:62px;padding:8px 0;
 box-sizing:border-box;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}.co-l h3{margin:0;padding:18px 0 8px;border-top:1px solid var(--line);font-size:16px}
.co-l small{color:var(--mut);font-size:14px;line-height:20px}.co-l b small{margin-left:3px;font-weight:400}.co-l a>small{grid-area:2/1}.co-l .co-s{grid-area:2/1/3/3}
.co-l span{grid-area:1/2;text-align:right;white-space:nowrap}.co-l i{grid-area:2/2;text-align:right;white-space:nowrap;font-style:normal;font-weight:600;font-size:14px;line-height:20px}
.co-l .ds-up{color:var(--good-t)}.co-l .ds-d{color:var(--dolje)}.co-l svg{grid-area:1/3/3/4;align-self:center;width:18px;height:18px;fill:none;stroke:var(--acc);stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
.co-v p a{padding:14px 4px;margin:0 -4px}.co-ime{margin:4px 0 -4px!important}.co-ime span{color:var(--mut)}
.co-r{list-style:none;margin:8px 0 0;padding:0}.co-r li{display:flex;gap:12px;padding:11px 0;border-top:1px solid var(--line)}.co-r li:first-child{border-top:0}.co-r li>span{flex:1;min-width:0}
.co-r small{display:block;color:var(--mut);font-size:14px;line-height:20px}.co-r b{white-space:nowrap}.co-r i{flex:none;width:12px;height:12px;margin-top:6px;border-radius:3px;background:var(--fg)}.co-r .co-p{background:var(--pale)}
.co-m{margin-top:12px;padding:14px 16px;border-radius:12px;background:var(--soft)}.co-m p{margin-top:4px!important;font-size:14px;line-height:20px}
.co-g{position:relative;height:142px;margin:14px 6px 0 1px;border-bottom:1px solid var(--line);font-size:12px;line-height:16px}.co-g svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.co-g path{fill:none;stroke:var(--fg);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}.co-g .co-p{stroke:var(--blijedo);stroke-width:1.75}.co-g span{position:absolute;color:var(--mut);white-space:nowrap}
.co-g i{position:absolute;left:100%;width:10px;height:10px;margin:-5px 0 0 -5px;border-radius:50%;background:var(--fg);box-shadow:0 0 0 2px var(--bg)}
.co-x{height:22px}.co-x span{position:absolute;transform:translateX(-50%)}.co-x span:first-child{transform:none}.co-x span:last-child{right:0;transform:none}
.co-b{margin-top:8px}.co-b>summary{justify-content:flex-start;gap:4px;min-height:44px}.co-b>.pj{padding:2px 0 12px}
:is(.co,.co~.ms) .pj :is(p,li,h3),.co~.ms .pj .pj-l :is(b,span),.co~.ms .pj .veze>a,.co~.ms .pj summary{font-size:16px}.co~.ms .pj h2{font-size:16px;line-height:24px;font-weight:600}
:is(.co,.co~.ms) .pj :is(.m,b.d,.gf-note,.lt-src),.co~.ms .pj .pj-l h3{font-size:14px}.co~.ms .lt-src{font-size:14px!important}.co~.ms .lt-src a{display:inline-flex;align-items:center;min-height:44px}
@media(max-width:1000px){main:has(>.co){padding-top:4px}}
@media(min-width:1001px){.co-v{display:grid;grid-template:auto 1fr/minmax(0,1fr) minmax(0,1fr);column-gap:72px}.co-v>:nth-child(2){grid-area:1/2/3/3}.co-v>:nth-child(2) .ds-h{margin-top:12px}
 .co-j a{grid-template-columns:minmax(0,1fr) minmax(0,1fr) 130px 90px 18px;align-items:center;min-height:48px}.co-j.co-d a{grid-template-columns:minmax(0,1fr) minmax(0,2fr) 130px 18px}
 .co-j a>:is(small,.co-s,span,i){grid-area:auto}.co-j a>svg{grid-area:1/-2}.co-j i{font-size:16px}}
</style>"""


# ---------- words -----------------------------------------------------------------------------------------------------------

def zakljucak(x, lang):
    """The day of a coin (projekti/dan.coin) in one short sentence."""
    t = danstr.TX[lang]
    s = TX[lang]["dan"][danstr.vrsta_dana(x)].format(pomak=TX[lang]["pomak"][x["px"] < 0], kratko=danstr._s_kim(x, t, "rijec_s")["s_kim"], **danstr._s_kim(x, t, "s_kim"))
    return re.sub(" ([is]) ", rf" \1{N}", s)          # no line ends in a word of one letter


def _uz(x, lang):
    """The same in a few words, for its row on the list, "" while too few days are known. English has words of its own here: those of ui/danstr.py stand on pages of the old
    look too."""
    return "" if x["vrsta"] == "premalo" else TX[lang]["rijec"][danstr.vrsta_dana(x)].format(**danstr._s_kim(x, danstr.TX[lang], "rijec_s"))


def _kraj_dana(dan, d, lang):
    """The price of a coin is that of a finished day, beside Danas and its price of now: said wherever one stands."""
    return TX[lang]["samo_px"] if dan == danas._jucer(d["now"]) else TX[lang]["kraj_dana"].format(kad=danas._kad(dan, d, lang))


def _bivsi(k, lang):
    """The former name of a coin that was renamed, as its card has it behind the new one: "bivši Toncoin"."""
    return projektistr.ime(k, lang).partition(" (")[2].rstrip(")")


def _cijena(x, lang):
    """From 1,000 $ on in whole dollars, as on Danas; under it in the three figures of all the other pages."""
    return danas._usd(x, lang) if x >= 1000 else prognozastr.cijena(x, lang)


def _znak(x):
    return "ds-u" if abs(x) < danstr.NISTA else "ds-d" if x < 0 else "ds-up"


def _obicno(x):
    """On at least a third of the days before, its own part was as large."""
    return 3 * x["jos"] >= x["dana"]


def _s_bitcoinom(x):
    """Did the coin go with Bitcoin that day. None when neither is worth saying: little happened, or it went with the others while Bitcoin stood."""
    if x["vrsta"] in ("sam", "drugi"):
        return None if _obicno(x) else False
    return True if x["vrsta"] == "trziste" or x["vrsta"] == "oboje" and x["market"] in ("cijelo", "bitcoin") else None


# ---------- the list --------------------------------------------------------------------------------------------------------

def _simbol(ime, simbol, oznaka):
    """The symbol beside the name, unless it is the same word."""
    return f" <{oznaka}>{esc(simbol)}</{oznaka}>" if simbol.lower() != ime.lower() else ""


def _red(href, ime, simbol, desno, pod, pomak="", siroko=False):
    return (f'<a href="{href}"><b>{esc(ime)}{_simbol(ime, simbol, "small")}</b><small{" class=co-s" if siroko else ""}>{esc(pod)}</small><span>{esc(desno)}</span>'
            f"{pomak}{DALJE}</a>")


def _lista(naziv, red, vrsta=""):
    """vrsta: " co-j" one line a row on a laptop, " co-j co-d" the same with a longer text and no change."""
    return f'<nav class="co-l{vrsta}" aria-label="{esc(naziv)}">{red}</nav>'


def _datumi(d, lang, svi=False):
    """What comes next in all coins: the first dates, or all of them month by month."""
    t, z, imena, red, mjesec = TX[lang], projektistr.TX[lang], prognozastr._imena(lang), "", ""
    for k, e in projektistr.datumi(P.dan_zg(d["now"]), d["m"])[:None if svi else USKORO]:
        if len(e["datum"]) < 8:                        # only the month is known
            kad = projektistr.kada(e, lang)
        else:
            kad = ("{d}" if e["tocno"] else z["oko"]).format(d=danas._dm(dt.date.fromisoformat(e["datum"]), lang))
        m = projektistr._mjesec(e["datum"], lang, projektistr.MJ_IME)
        red += (f"<h3>{esc(m)}</h3>" if svi and m != mjesec else "") + _red(f"{PUT}/{k['id']}", imena[k["id"]], k["simbol"], kad, e["kratko"][lang], siroko=True)
        mjesec = m
    if not red:
        return ""
    if svi:
        return f"<h1>{esc(t['dolazi'])}</h1><p class='ds-s ds-m'>{esc(z['pomak'])}</p>" + _lista(t["dolazi"], red, " co-j co-d")
    return f"<section id=datumi>{danas._naslov(t['dolazi'], t['svi'], PUT + '?v=datumi')}{_lista(t['dolazi'], red)}</section>"


def _svi(d, v, lang):
    """A row a coin: price, change and in a few words with whom it went, Bitcoin first. v "": then the coins the sentence calls the day unusual for, then the others, the
    largest move against its own habit first. A coin without the price of the day before has no change; without Bitcoin's nobody has one."""
    x, px, t, imena, red = d["dan"], d["px"], TX[lang], prognozastr._imena(lang), []
    i, svi, prvi = x and d["T"]["dani"].index(x["dan"]), x["svi"] if x else {}, (d["stanje"] or {}).get("neobicni", [])
    for k in projektistr.po_vrijednosti(d["m"]):
        id, neobicno = k["id"], 0
        c, mc = D.coin(d["T"], id, i) if x else None, v and (d["m"].get(id) or {}).get("mc")
        ispred = [s for s in (mc and projektistr.iznos(mc, lang), _bivsi(k, lang)) if s]
        if id not in svi:
            pod, neobicno = t["bez_pomaka" if id in px else "bez"] if x else projektistr._vrsta(k, lang), -1
        else:
            pod = c and _uz(c, lang) or t["malo"]
            if c and c["vrsta"] in ("trziste", "oboje") and not ispred:
                pod = t["zajedno"] + pod
            if c and c["obicno"]:
                neobicno = abs(c["px"]) / c["obicno"]
        mjesto = 0 if v else (prvi.index(id) if id in prvi else len(prvi), -neobicno)
        red.append((mjesto, f"{PUT}/{id}", id, k["simbol"], " · ".join((*ispred, pod))))
    red.sort(key=lambda r: r[0])
    if D.BTC in px:
        red.insert(0, (0, "/trziste", D.BTC, "BTC", t["usporedba"]))
    red = "".join(_red(href, imena[id], simbol, _cijena(px[id], lang) if id in px else "", pod, f"<i class={_znak(svi[id])}>{danstr._z(svi[id], lang)}</i>" if id in svi else "")
                  for _n, href, id, simbol, pod in red)
    if not x:
        cega = f"<p class='ds-s ds-m'>{esc(t['samo_px'])}</p>" if px else ""      # of yesterday (popis), and there is no change beside it
        return f"<section id=svi>{danas._naslov(t['veliki'])}{cega}{_lista(t['veliki'], red, ' co-j')}</section>"
    (naslov, kako, drugo, put), kad = t["po"][v], danas._kad(x["dan"], d, lang)
    return (f"<section id=svi>{danas._naslov(naslov, drugo, PUT + put)}<p class='ds-s ds-m'>{esc(kako.format(kad=kad, Kad=kad[:1].upper() + kad[1:]))} {esc(t['cijene'])}</p>"
            f"{_lista(naslov, red, ' co-j')}</section>")


def popis(v, lang, now):
    """(the list, the day it is of)."""
    t, d = TX[lang], {"now": now, "m": _safe(P.trziste, now) or {}, "stanje": None}
    if v == "datumi":
        return f'<a class=ms-nat href="{PUT}">{t["naslov"]}</a>' + (_safe(_datumi, d, lang, True) or ""), None
    d["T"] = _safe(danas._tablica, now) or {}
    x = d["dan"] = _safe(danas._dan, d["T"], now)
    dan = x["dan"] if x else danas._jucer(now)
    d["px"] = _safe(S.na_dan, dan) or {}
    if x and dan == danas._jucer(now):
        d["stanje"] = _safe(ST.gotov, d["T"], dan, {j: prognozastr._imena(j) for j in TX})
    glava = danas.recenica(d, lang) or f"<h1>{t['naslov']}</h1>" + ("" if d["px"] else f"<p class=ds-m>{esc(danas.TX[lang]['ceka'])}</p>")
    slika, (koji, veza) = _safe(danas._coini, d, lang, VELIKA, ""), t["top30"]
    if slika and d["m"]:                               # the 30 of Top 30 are others: ours have a page of their own
        slika += f"<p class='ds-s ds-m'>{esc(koji.format(n=len(projektistr.po_vrijednosti(d['m']))))}<a href=\"/trziste?v=top30\">{esc(veza)}</a>.</p>"
    polja = "".join(f"<div>{p}</div>" for p in (glava, slika, _safe(_datumi, d, lang)) if p)
    return f"<div class=co-v>{polja}</div>" + (_safe(_svi, d, v, lang) or ""), d["px"] and dan


# ---------- a coin ------------------------------------------------------------------------------------------------------------

def _brojke(html, lang):
    """What a block says more, closed: parts of today's page, the folds inside them open under their titles."""
    naslov = esc(projektistr.TX[lang]["brojke"])
    html = re.sub(r"<(/?)summary>", r"<\1h3>", re.sub(rf"</?details[^>]*>|<summary>{naslov}</summary>", "", html))
    return f'<details class="ds-sve co-b"><summary>{naslov}{DALJE}</summary><div class=pj>{html}</div></details>'


def _dan_prije(c, x, lang):
    """The day before, when it went with Bitcoin and this day not, or the other way round: the title says which. Never "the opposite": on such a day it may have gone with most
    of the other coins, as on this one."""
    y, t = D.coin(c["T"], c["id"], c["T"]["dani"].index(x["dan"]) - 1), TX[lang]
    if not y or {_s_bitcoinom(x), _s_bitcoinom(y)} != {True, False}:
        return ""
    b, p, z, s_njim = y["btc"], y["px"], danstr.TX[lang], _s_bitcoinom(y)
    s = t["nista" if abs(p) < danstr.NISTA else "isto" if b * p > 0 and abs(b) >= danstr.NISTA else "drugo"].format(
        btc=z["btc"][danstr._smjer(b)].format(x=danstr._p(b, lang)), i=c["ime"], samo=z["samo"] if not s_njim and abs(p) < abs(b) / 2 else "", pomak=t["pomak"][p < 0], x=danstr._p(p, lang))
    return f"<div class=co-m><b>{esc(t['prije'][s_njim])}</b><p>{esc(s)}</p></div>"


def _dakle(x, lang):
    """How its change compares with what Bitcoin gives of it, from the two numbers as they are written."""
    t, px, svoje, pomak = TX[lang], round(x["px"], 3), danstr.razlika(x), TX[lang]["pomak"][x["px"] < 0]
    k = 0 if x["vrsta"] == "trziste" and abs(svoje) <= GOTOVO * abs(px) else 1 if svoje * px > 0 else 2
    return t["dakle"][k].format(pomak=pomak, Pomak=pomak.capitalize(), x=danstr._p(x["px"], lang), s_kim=danstr._s_kim(x, danstr.TX[lang], "rijec_s")["s_kim"])


def _ili_sam(c, lang):
    """With the market or alone: what the headline has not said yet, the two parts of the change, the day before. The second part is not called the coin's own when the headline
    says that it went like the others: then most of them had such a part."""
    x, t, z = c["x"], TX[lang], danstr.TX[lang]
    if not x:
        return ""
    s, red, vrsta = danstr.recenica(x, c["now"], c["niz"][0][0], lang), "", danstr.vrsta_dana(x)
    if vrsta == "sam":                                 # "The price went its own way: it rose ..."
        s = s.partition(": ")[2]
        s = s[:1].upper() + s[1:]
    elif vrsta in ("trziste", "oboje", "drugi"):
        s = s.rpartition(". ")[2] + ("" if vrsta == "drugi" else " " + _dakle(x, lang))      # the sentence before it is the headline and the change beside the price
    brojke = danstr.slika(x, lang, c["id"]) + f"<p class=m>{esc(z['tocke'])}</p>" + danstr._brojke(x, c["id"], lang)
    if x["s"] is not None:
        svoje, naziv = danstr.razlika(x), t["svoje"].format(i=c["ime"])
        if x["vrsta"] == "drugi" or x["vrsta"] == "oboje" and not _s_bitcoinom(x):
            naziv, brojke = t["razlika"], brojke.replace(esc(z["red"]["svoje"].format(ime=c["ime"])), esc(t["razlika"]))
        pod = t["obicno"] if _obicno(x) else z["pod"]["inace"].format(x=danstr._p(x["inace"], lang))
        for boja, naziv, v, p in ((" class=co-p", t["s"], x["s"], "" if _s_bitcoinom(x) else t["kao"]), ("", naziv, svoje, pod)):
            red += f"<li><i{boja}></i><span>{esc(naziv)}{f'<small>{esc(p)}</small>' if p else ''}</span><b>{danstr._z(v, lang)}</b></li>"
        red = f"<ul class=co-r>{red}</ul>"
    return danas._naslov(t["ili"]) + f"<p>{esc(s)}</p>{red}{_dan_prije(c, x, lang)}{_brojke(brojke, lang)}"


def _godina(c, lang):
    """Its year beside the same start moved by Bitcoin's changes, and how much of its movement goes with Bitcoin."""
    s, t = c["s"], TX[lang]
    if not s or len(s["godina"]) < KR.GRAF_OD:
        return ""
    btc, red = dict(c["btc"]), [(dt.date.fromisoformat(r[0]).toordinal(), r[1], r[0]) for r in s["godina"]]
    prvi = next((r for r in red if r[2] in btc), None)
    crte = [[(n, p) for n, p, _d in red], [(n, prvi[1] * btc[d] / btc[prvi[2]]) for n, _p, d in red if d in btc]]
    (lo, hi), (d0, d1) = (f(p for c_ in crte for _n, p in c_) for f in (min, max)), (red[0][0], red[-1][0])
    X, Y = lambda n: 100 * (n - d0) / (d1 - d0), lambda p: DNO - (DNO - VRH) * (p - lo) / ((hi - lo) or 1)   # noqa: E731
    svg = "".join(f'<path{cls} vector-effect=non-scaling-stroke d="M{"L".join(f"{X(n):.2f} {Y(p):.1f}" for n, p in c_)}"/>' for cls, c_ in ((" class=co-p", crte[1]), ("", crte[0])) if c_)
    mjesta = []                                        # of the words beside the pale line: over or under both lines, (how far from the pale one, top, side)
    for od, strana in ((100 - NATPIS, "right:0"), (0, "left:0"), (50 - NATPIS / 2, "left:50%;transform:translateX(-50%)")):
        u = [[Y(p) for n, p in c_ if od <= X(n) <= od + NATPIS] for c_ in crte]
        if all(u):
            gore, dolje = min(map(min, u)), max(map(max, u))
            mjesta += [(min(u[1]) - gore, gore - 22, strana), (dolje - max(u[1]), dolje + 5, strana)]
    natpis = "".join(f"<span style='top:{y:.0f}px;{strana}'>{esc(t['kao_btc'])}</span>" for _r, y, strana in [min(mjesta, key=lambda v: round(v[0]))] if mjesta)
    a, b = (danstr._z(c_[-1][1] / c_[0][1] - 1, lang) if c_ else "–" for c_ in crte)
    mjeseci = {}
    for j in range(3):                                 # in a short past two of them can be the same month
        d = dt.date.fromordinal(d0 + (d1 - d0) * j // 3)
        mjeseci.setdefault(projektistr.MJ_IME[d.month - 1] if lang == "hr" else f"{d:%B}", 100 * j / 3)
    mjeseci = "".join(f"<span style='left:{x:.0f}%'>{m}</span>" for m, x in mjeseci.items())
    brojke = re.sub(r"(?s)^<section><h2.*?</h2>|</section>$", "", projektistr._cijena(c, projektistr.TX[lang], lang, _cijena))
    cijele = {graf.fmt(r[1], "cijena", lang): _cijena(r[1], lang) for r in s["godina"] if r[1] >= 1000}      # the chart writes them with cents, under a finger too
    brojke = re.sub(r"\$?\d[\d.,]*(?:\u00a0\$)?", lambda m: cijele.get(m[0], m[0]), brojke) if cijele else brojke
    udio = c["x"] and danstr._godina(c["x"], lang).replace(*t["cijena"], 1)
    godina = s["cijela"] and (not udio or prognozastr._povijest(KR.GOD, lang) in udio)      # the title names the year only when the sentence under it does
    return (danas._naslov(t["godina"][godina]) + (f"<p>{esc(udio)}</p>" if udio else "")
            + f'<div class=co-g role=img aria-label="{esc(t["opis"].format(i=c["ime"], a=a, b=b))}"><svg viewBox="0 0 100 {VISINA}" preserveAspectRatio=none aria-hidden=true>{svg}</svg>'
            f"<i style='top:{Y(crte[0][-1][1]):.1f}px'></i>{natpis}</div><p class='ds-x co-x'>{mjeseci}<span>{esc(danas._kad(s['dan'], c, lang))}</span></p>" + _brojke(brojke, lang))


def _daleko(c, lang):
    """How far it can go in seven days; the longer range and the numbers of both closed. In the first hour after the morning's prices the range still starts from the day
    before: a price that is outside it already says so. One from a newer day than the rest of the top waits, like that day."""
    r = danas._raspon(c["now"], c["id"])
    if not r or not c["dan"] or (r[1]["dan"] + 1) * P.D > danas._kraj(c["dan"]):
        return ""
    vidljivi = [(h, x) for h, x in r[0]["rasponi"][c["id"]].items() if h in prognozastr._vidljivi(r[0])]
    brojke = (prognozastr._recenice(vidljivi, lang) + prognozastr._brojke_projekta(r[0], c["id"], vidljivi, lang, _cijena)
              + f'<div class=veze><a href="{prognozastr.PUT}">{esc(prognozastr.TX[lang]["svi"])} →</a></div>')
    return danas._daleko({"raspon": r, "btc": {"px": c["px"]}, "now": c["now"]}, lang, c["ime"], _cijena) + _brojke(brojke, lang)


def coin(id, lang, now):
    """(the top of a coin's page, the titles of today's blocks it stands for, the day it is of)."""
    k = P.karton(id)
    i, T, p = k["id"], _safe(danstr._racun, now) or {}, prognozastr.TX[lang]
    niz, btc, x = S.niz(i, now), S.niz(D.BTC, now), _safe(D.coin, T, i)
    if x and (dt.date.fromisoformat(P.dan_zg(now)) - dt.date.fromisoformat(x["dan"])).days > danstr.KASNI_D:
        x = None
    if x:                                              # its newer price waits until Bitcoin and enough of the others have theirs, here as on the list
        niz = [r for r in niz if r[0] <= x["dan"]]
    s = _safe(KR.kretanje, niz, btc, now)
    dan = x["dan"] if x else s and s["dan"]
    c = {"k": k, "id": i, "ime": prognozastr._imena(lang)[i], "now": now, "T": T, "x": x, "s": s, "niz": niz, "btc": [r[:2] for r in btc], "dan": dan,
         "px": next((r[1] for r in niz if r[0] == dan), None)}
    dijelovi = [_safe(f, c, lang) or "" for f in (_ili_sam, _godina, _daleko)]
    zamijenjeno = [n for html, imena in zip(dijelovi, ((danstr.TX[lang]["naslov"],), (projektistr.TX[lang]["h"]["cijena"],), (p["naslov"], p["naslov_p"]))) if html for n in imena]
    glava, bivsi = f"<h1>{esc(projektistr.ime(k, lang))}</h1>", _bivsi(k, lang)
    if x:
        glava = (f"<p class=co-ime><b>{esc(c['ime'])}</b>{_simbol(c['ime'], k['simbol'], 'span')}{f' <span>({esc(bivsi)})</span>' if bivsi else ''}</p>"
                 f"<h1>{esc(zakljucak(x, lang))}</h1>")
    if dan:
        kad = danas._kad(dan, c, lang)
        pomak = f"<i class={_znak(x['px'])}>{danstr._z(x['px'], lang)} {esc(kad)}</i>" if x else f"<span>{esc(kad)}</span>"
        glava += f"<p class=ds-c><b>{esc(_cijena(c['px'], lang))}</b>{pomak}</p><p class='ds-s ds-m'>{esc(_kraj_dana(dan, c, lang))}</p>"
    return f"<div class=ds-2><div>{glava}{dijelovi[0]}</div><div>{dijelovi[1]}{dijelovi[2]}</div></div>", zamijenjeno, dan


# ---------- the page ------------------------------------------------------------------------------------------------------------

def stranica(html, path, upit, lang, now=None, napomena=""):
    """napomena: how old the stored page is (run_ui.age_note). Of the page of a coin only what stands under "O projektu" comes from it, so there the line stands."""
    from ui.makrosit import cg_credit
    now, id, v = now or time.time(), path[len(PUT) + 1:], (parse_qs(upit).get("v") or [""])[0]
    i = html.index('<div class="ms ms-app-')
    j = html.index("<div class=pj>", i) + len("<div class=pj>")
    k = html.index("</div></div><style>", j)
    staro, js = html[j:k], ""
    if id:
        vrh, zamijenjeno, dan = coin(id, lang, now)
        staro = staro[staro.index("</h1>") + len("</h1>"):]
        for n in zamijenjeno:
            staro = re.sub(rf'(?s)<section><h2 data-sec="">{re.escape(esc(n))}</h2>.*?</section>', "", staro, count=1)
        novo = f'<a class=ms-nat href="{PUT}">{TX[lang]["naslov"]}</a>{vrh}{danas._naslov(TX[lang]["sam"])}{napomena}'
        if "<figure" in vrh and "<figure" not in html:
            js = graf.assets(events=True)
    else:
        novo, dan = popis(v if v in ("vrijednost", "datumi") else "", lang, now)
        novo += f"<p class='ds-s ds-m ds-f'>{esc(danas.TX[lang]['dan'])}</p>{cg_credit(lang)}" if dan else ""
        a = staro.find('<div class="adm adm-only">')
        staro, js = staro[a:] if a >= 0 else "", danas.JS
    kasni = dan != danas._jucer(now)
    kad = ((danas.od if kasni else danas._trenutak)(danas._kraj(dan), lang), kasni) if dan else None
    return f'{html[:i]}{danas.CSS}{CSS}<div class="ds co">{novo}</div>{js}{html[i:j]}{staro}{html[k:]}', kad
