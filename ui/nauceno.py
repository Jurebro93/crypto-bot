"""Naučeno (29.12.2026., vlasnik: "da alat konstantno uči iz povijesnih podataka što je utjecalo na promjenu smjera i na kretanje"): our record and what the tool has learned, the last view of
Tržište in the new look (ui/ekran.py). Its address is /trziste?v=nauceno; for a reader without the new look that is an unknown view like any other, and he gets Sada.

    stranica(html, lang, now)    a finished page of /trziste of this reader, whichever view it is -> (the same page with this view in it, when its numbers are from)
    podaci(now)                  everything it reads: prognoza/ and ucenje/, each through its own podaci.py

From the top: in how many weeks the price ended inside Bitcoin's range for seven days, a square a week; the direction, which is not shown, and what would have to happen first; what goes together
with Bitcoin on a day and what is left of it on the next; the diary of last Monday; what we had to unlearn, when there is such a thing. The jobs of prognoza/ and ucenje/ have counted everything,
here are only the words and the drawing: what happened, never why and never where it goes. "Ended inside", never "held" or "stayed": on the way the price leaves many ranges. What was worked out
afterwards never stands as something we said, a week that was hidden or is missing keeps its place, a hint is never told as a link, and old numbers say from when they are. A block without data says
so in one line, a database that cannot be read is not called empty. Stored rows only, worked out on every visit, no copy is kept; both languages are written here. Of all pages only this one reads
ucenje/ (tests/test_ucenje_offline.py)."""
import datetime as dt
import math
import re
import time

from makrosit.tumac import num
from prognoza import podaci as F
from ucenje import podaci as U
from ucenje.dnevnik import IME, OBRNUTO, sutra
from ui import danas, ekran, prognozastr
from ui.btcminuta import plural
from ui.html import esc
from ui.likvidacije import datum
from ui.zakljucci import PROVJERENO, RAZINA, SLUCAJNO, bez_slucajnih

D = 86400
STARO_D = 2                          # a morning later than this has been missed: the top bar says from when the numbers are
GODINA_D = 300                       # a day farther away has its year
GOTOV = ("da", "ne")                 # the squares that count: the range was there to be seen, or worked out as if, and the week is over
VEZE_D = 10                          # the links are measured every Monday up to the Sunday before: an older end says its date

TX = {
    "hr": dict(
        naslov="Naučeno", h1="U {k} od {n} {t} cijena je završila u rasponu.", h1_0="Naš zapis tek počinje.", h1_ne="Naš zapis trenutačno nije dostupan.", nije="Trenutačno nije dostupno.",
        t=("tjedna", "tjedna", "tjedana"), sto="Raspon su dvije cijene između kojih bi Bitcoin mogao biti za sedam dana.",
        poslije="Te smo tjedne izračunali poslije.", neke="Unaprijed smo rekli samo {k}, ostale smo izračunali poslije.", sve="Svaki smo rekli unaprijed.",
        vrsta=dict(poslije="izračunato poslije", unaprijed="rečeno unaprijed", skriven="raspon nismo pokazali", nema="nemamo podatke"), odkad="{v}, od {d}", od="{k} od {n}", traje="traje do {d}",
        promasaj="Najveći promašaj: tjedan od {d}, raspon {r}, na kraju {c}.", skriveni="Taj raspon nismo pokazali.",
        putem="U barem {k} od tih {n} {t} cijena je putem bila i izvan raspona.", crtkan="Crtkan: tjedan još traje.",
        crtica="Crtica: {x}.", bez="raspon tada nismo pokazali", bi=", a promašio bi {k} od {n} puta", rupa="za {n} {t} nemamo podatke", znalo="Izračunato poslije: samo iz cijena koje su se tada znale.",
        peti="Raspon je zamišljen da promaši otprilike svaki peti tjedan.",
        zadnja="Zadnja četiri tjedna", prognoza="Prognoza", stupci=("Tjedan od", "Raspon", "Na kraju"), do="{a} do {b}", kvadrat=dict(da="unutar", ne="promašaj", nt="nema podatka"), brojke="Prikaži brojke",
        smjer="Kamo ide cijena", ne="Ne pokazujemo.", poznat=("poznati znak", "poznata znaka", "poznatih znakova"), nacin=("način", "načina", "načina"), daju=("daje", "daju", "daje"),
        uz="Uz {p} {z} iz prognoze provjerili smo još {n} {j} da se pogodi rast ili pad.", samo="Provjerili smo {n} {j} da se pogodi rast ili pad.", jos="Provjerili smo i {n} {j} da se pogodi rast ili pad.",
        nijedan="Nijedan nije prošao.", naznake="Naznaku {daju} {k}, a to još nije dokaz.", ceka="Još {n} {j} dovoljno podataka.", cekaju=("čeka", "čekaju", "čeka"),
        kad="Kad bismo to pokazali", zapis="Svaku procjenu zapišemo prije nego što se zna ishod i više je ne mijenjamo.",
        tek="Pokazat ćemo je tek ako kroz {n} {j} bude bolja od pogađanja.", tek0="Pokazat ćemo je tek ako bude bolja od pogađanja.",
        jutro={1: ("jutro", "jutra", "jutara"), 7: ("tjedan", "tjedna", "tjedana")}, sud="sud najranije {d}", ocjena="čeka ocjenu", stanje="stanje {d}",
        presudeno="Načini procjene: presuđeno {n}, prošlo {k}.", bez_brojki="Brojke trenutačno nisu dostupne.",
        veze="Što ide zajedno s Bitcoinom", nema="Još nije izmjereno.", malo="Još nemamo dovoljno podataka.", isti="Istog dana zajedno s Bitcoinom {ide} {k}.", ide=("ide", "idu", "ide"), svih="svih {n}",
        isti0="Zasad nijedna veza nije dovoljno čvrsta.", sutra="Dan poslije veza se još vidi kod {m}.", samo_n="Samo naznaku {daju} {k} od {n} provjerenih veza.", takvih=("takvu vezu", "takve veze", "takvih veza"),
        dani=("isti dan", "dan poslije"), dana="{n} dana, od {a} do {b}",
        razina=dict(potvrdeno="potvrđeno", naznaka="naznaka", nema="nema veze", premalo="premalo podataka"),
        brojke_v="Prvi broj: na koliko je od dana s najvećim pomakom Bitcoin išao na istu stranu. Kad veze nema, to je oko pola. Drugi broj: jačina veze, od −1 do 1. Gledamo samo radne dane.",
        dnevnik="Dnevnik", tjedan="tjedan do {d}", prazan="Prvi još nije napisan.", stariji="Stariji dnevnici", oducili="Što smo odučili",
        dijelovi=("Tjedan", "Što smo naučili", "Što smo odučili", "Naš zapis, svi coini zajedno", "Do prvog suda"),
        analiza="Analiza: prate li memecoini tržište", utc="Tjedan ide od kraja jednog dana do kraja istog dana u idućem tjednu, po svjetskom vremenu (UTC). Mjerenje, nije savjet."),
    "en": dict(
        naslov="Learned", h1="In {k} of {n} {t} the price ended inside the range.", h1_0="Our record is only beginning.", h1_ne="Our record is not available right now.", nije="Not available right now.",
        t=("week", "weeks", "weeks"), sto="The range is two prices between which Bitcoin could be after seven days.",
        poslije="We worked these weeks out afterwards.", neke="We said only {k} in advance and worked out the others afterwards.", sve="We said each of them in advance.",
        vrsta=dict(poslije="worked out afterwards", unaprijed="said in advance", skriven="range not shown", nema="no data"), odkad="{v}, from {d}", od="{k} of {n}", traje="runs until {d}",
        promasaj="Worst miss: the week from {d}, range {r}, at the end {c}.", skriveni="We did not show that range.",
        putem="In at least {k} of those {n} {t} it was also outside on the way.", crtkan="Dashed: the week still runs.",
        crtica="Dash: {x}.", bez="range not shown", bi=", it would have missed {k} of {n} times", rupa="no data for {n} {t}", znalo="Worked out afterwards: only from the prices known at the time.",
        peti="The range is meant to miss about one week in five.",
        zadnja="The last four weeks", prognoza="Forecast", stupci=("Week from", "Range", "At the end"), do="{a} to {b}", kvadrat=dict(da="inside", ne="miss", nt="no data"), brojke="Show the numbers",
        smjer="Where the price goes", ne="We do not show it.", poznat=("well-known sign", "well-known signs", "well-known signs"), nacin=("way", "ways", "ways"), daju=("gives", "give", "give"),
        uz="Besides the {p} {z} of the forecast we checked {n} more {j} to guess a rise or a fall.", samo="We checked {n} {j} to guess a rise or a fall.", jos="We also checked {n} {j} to guess a rise or a fall.",
        nijedan="None passed.", naznake="{k} {daju} a hint, which is no proof yet.", ceka="{n} more {j} for enough data.", cekaju=("waits", "wait", "wait"),
        kad="When we would show it", zapis="We record every estimate before the outcome is known and never change it.",
        tek="We will show it only if it does better than guessing over {n} {j}.", tek0="We will show it only if it does better than guessing.",
        jutro={1: ("morning", "mornings", "mornings"), 7: ("week", "weeks", "weeks")}, sud="earliest verdict {d}", ocjena="waiting for the verdict", stanje="as of {d}",
        presudeno="Ways of guessing: {n} judged, {k} passed.", bez_brojki="The numbers are not available right now.",
        veze="What goes together with Bitcoin", nema="Not measured yet.", malo="We do not have enough data yet.", isti="On the same day {k} {ide} together with Bitcoin.", ide=("goes", "go", "go"), svih="all {n}",
        isti0="So far no link is firm enough.", sutra="The day after, a link is still seen for {m}.", samo_n="{k} of {n} links checked {daju} only a hint.", takvih=("link", "links", "links"),
        dani=("same day", "day after"), dana="{n} days, from {a} to {b}",
        razina=dict(potvrdeno="confirmed", naznaka="hint", nema="no link", premalo="too little data"),
        brojke_v="First number: on how many of the days with the largest moves Bitcoin went the same way. Without a link it is about half. Second number: how strong the link is, from −1 to 1. Working days only.",
        dnevnik="Diary", tjedan="week to {d}", prazan="The first one is not written yet.", stariji="Older diaries", oducili="What we unlearned",
        dijelovi=("The week", "What we learned", "What we unlearned", "Our record, all coins together", "Until the first verdict"),
        analiza="Analysis: do memecoins follow the market", utc="A week runs from the end of one day to the end of the same day a week later, world time (UTC). A measurement, not advice."),
}

CSS = """<style>
.nu-q{box-sizing:border-box}.nu-k{display:grid;grid-template-columns:repeat(13,1fr);gap:5px;margin-top:14px}.nu-k,.nu-k+.ds-x{max-width:350px}
.nu-q{aspect-ratio:1;border-radius:5px;background:var(--fg)}.nu-q.ne{background:none;box-shadow:inset 0 0 0 1.6px var(--blijedo)}.nu-q.tr{background:none;border:1.5px dashed var(--blijedo)}.nu-q.nt{background:linear-gradient(var(--blijedo),var(--blijedo)) center/46% 2px no-repeat}td .nu-q{display:inline-block;width:10px;margin-right:8px;border-radius:3px}.nu td:has(.nu-q){white-space:nowrap}.nu td:has(.nu-q)+.n{white-space:normal}
.nu table{margin:0}.nu td{padding:7px 0;font-size:14px;line-height:20px;border:0;border-top:1px solid var(--line);white-space:normal}.nu tr:hover td{background:none}
.nu th{position:static;padding:0 0 6px;border:0;font-size:12px;line-height:16px;font-weight:400;vertical-align:bottom;white-space:normal;cursor:default}
.nu .n{padding-left:10px;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}.nu td small{display:block;font-size:14px;line-height:20px;color:var(--mut)}
.nu .nu-g th{padding:12px 0 2px;border-top:1px solid var(--line);color:var(--mut);text-align:left}.nu .nu-g+tr td{border-top:0}
.nu .ds-sve{margin-top:12px;padding:0;border:solid var(--line);border-width:1px 0}.nu .ds-sve>:last-child{margin-bottom:16px}.nu>:has(>:last-child>.ds-sve:last-child)+.ds-l{margin-top:0;border:0}
.nu-s{margin-top:16px;padding:14px 16px;border-radius:12px;background:var(--soft)}.nu-s p{margin-top:4px}.nu-s div{height:8px;margin-top:12px;border-radius:4px;background:var(--line2);overflow:hidden}.nu-s div i{display:block;height:100%;background:var(--fg)}
.nu .nu-v{margin:14px 0 8px}.nu-v td{vertical-align:baseline}.nu .nu-v td:first-child{font-size:16px;line-height:24px}.nu .nu-v .n{padding-left:12px;text-align:left}.nu .nu-v .n:has(.premalo){padding-left:30px;text-indent:-18px;white-space:normal}
.nu-z{display:inline-block;width:12px;height:12px;margin-right:6px;border-radius:50%;box-shadow:inset 0 0 0 1.5px var(--fg);vertical-align:-1px}.nu-z.potvrdeno{background:var(--fg)}.nu-z.naznaka{background:linear-gradient(90deg,var(--fg) 50%,transparent 50%)}
.nu-z.nema,.nu-z.premalo{box-shadow:inset 0 0 0 1.5px var(--blijedo)}.nu-z.premalo{background:repeating-linear-gradient(135deg,var(--blijedo) 0 1.3px,transparent 1.3px 4px)}
@media(max-width:700px){main:has(>.nu)>.ek-red{margin-right:-20px;padding-right:40px}}
@media(max-width:340px){.nu .nu-v td:first-child{font-size:14px;line-height:20px}}
.nu ul{list-style:none;margin:0;padding:0}.nu li{margin:0;padding:12px 0;border-top:1px solid var(--line)}.nu li:first-child{padding-top:0;border:0}.nu li span{display:block}.nu h3{margin:20px 0 6px;font-size:16px;line-height:24px;font-weight:600}
@media(min-width:1001px){.nu .ds-2>:only-child{grid-column:1/-1}.nu .ds-2>:only-child ul{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:72px}.nu .ds-2>:only-child li:nth-child(2){padding-top:0;border:0}}
</style>"""


def podaci(now=None):
    now, ne = now or time.time(), U.necitljivo()
    return {"now": now, "raspon": F.citaj(now), "necitljivo": ne, "ucenje": {} if ne else U.sazetak(now), "veze": [] if ne else U.veze(), "dnevnici": [] if ne else U.dnevnici()}


# ---------- days and weeks ----------------------------------------------------------------------------------------------------

def _broj(iso):
    return dt.date.fromisoformat(iso).toordinal() - U.NULTI


def _dan(dan, d, lang, kratko=True):
    """A UTC day, by its number or its date: "29. 11." / "Nov 29", kratko=False: "29. studenoga" / "November 29"."""
    iso = U.iso(dan) if isinstance(dan, int) else dan
    daleko = abs(d["now"] / D - _broj(iso)) > GODINA_D
    return datum(iso, lang, kratko) + ((f" {iso[:4]}" + "." * kratko if lang == "hr" else f", {iso[:4]}") if daleko else "")


def _tjedni(d):
    """The weeks to draw, the oldest first. "vrsta": the range was worked out "poslije" (the check of the past), said "unaprijed", written down in time but "skriven" from everybody, or "nema": there is
    none. "znak", its square: "da" the price ended inside, "ne" it did not, "tr" the week still runs, "nt" the range was not shown, or a number is missing. The check of the past stands before our own
    weeks until there are enough of those (prognozastr._koliko)."""
    out = []
    for x in d["raspon"].get("tjedni") or []:
        vrsta = "poslije" if not x["uzivo"] else "nema" if not x["lo"] else "unaprijed" if x["prikazano"] else "skriven"
        stize = x["unutar"] is None and (x["dan"] + (9 if x["lo"] else 2)) * D > d["now"]      # the result comes on the morning after the week, the range on its first one; a day late they are missing
        if not stize or vrsta == "unaprijed":
            out.append({**x, "vrsta": vrsta, "znak": "tr" if stize else "nt" if vrsta == "skriven" or x["unutar"] is None else "da" if x["unutar"] else "ne"})
    nasi = [x for x in out if x["uzivo"]]
    return nasi if sum(x["znak"] in GOTOV for x in nasi) >= F.BROJI[7] else out


def _p(s):
    """Small print."""
    return f"<p class='ds-s ds-m ds-n'>{esc(s)}</p>" if s else ""


def _zatvoreno(naziv, sadrzaj):
    return f"<details class=ds-sve><summary>{esc(naziv)}{danas.DALJE}</summary>{sadrzaj}</details>"


# ---------- our record --------------------------------------------------------------------------------------------------------

def _tjedan(x, d, lang):
    """A week in words: ("29. 11.", "56.399 do 63.833 $", "46.405 $"), "" for what is not here."""
    lo, hi, bilo = (danas._usd(x[k], lang) if x[k] else "" for k in ("lo", "hi", "ishod"))
    return _dan(x["dan"], d, lang), lo and TX[lang]["do"].format(a=lo.removesuffix(danas.N + "$"), b=hi), bilo


def _kvadrati(red, d, lang):
    """A square a week, and under them how their ranges came about, since when, and how many ended inside. red: weeks worked out afterwards, or our own ones."""
    if not red:
        return ""
    t, gotovi = TX[lang], [x["unutar"] for x in red if x["znak"] in GOTOV]
    vrste = {x["vrsta"] for x in red}                  # the row is called by the best of them: "said in advance" as soon as one was
    lijevo = t["odkad"].format(v=next(v for k, v in t["vrsta"].items() if k in vrste), d=_dan(red[0]["dan"], d, lang))
    desno = t["od"].format(k=sum(gotovi), n=len(gotovi)) if gotovi else t["traje"].format(d=_dan(red[-1]["dan"] + 7, d, lang)) if red[-1]["znak"] == "tr" else ""
    polja = "".join(f'<i class="nu-q {x["znak"]}" title="{esc(" · ".join(filter(None, _tjedan(x, d, lang))))}"></i>' for x in red)
    return f'<div class=nu-k role=img aria-label="{esc(lijevo)}: {esc(desno)}">{polja}</div><p class=ds-x><span>{esc(lijevo)}</span><span>{esc(desno)}</span></p>'


def _promasaj(svi, d, lang):
    """The week that ended farthest past its range, by its share, also one whose range we did not show."""
    t, promasaji = TX[lang], [x for x in svi if x["unutar"] == 0]
    if not promasaji:
        return ""
    x = max(promasaji, key=lambda x: abs(math.log(x["ishod"] / x["lo" if x["ishod"] < x["lo"] else "hi"])))
    _d, raspon, bilo = _tjedan(x, d, lang)
    kaze = t["promasaj"].format(d=_dan(x["dan"], d, lang, False), r=raspon, c=bilo) + f" {t['skriveni']}" * (x["vrsta"] == "skriven")
    return f"<p class=ds-n>{esc(kaze)}</p>"


def _kako(svi, lang):
    """What the squares do not show: a price that left the range on the way, a range that we hid, a number that is missing."""
    t, gotovi, crtica = TX[lang], [x for x in svi if x["znak"] in GOTOV], []
    k, putem = sum(x["unutar"] for x in gotovi), sum(bool(x["unutar"] and x["putem"]) for x in gotovi)
    skriveni, rupa = [x["unutar"] for x in svi if x["vrsta"] == "skriven"], sum(x["znak"] == "nt" and x["vrsta"] != "skriven" for x in svi)
    if skriveni:
        znamo = [x for x in skriveni if x is not None]
        crtica.append(t["bez"] + (t["bi"].format(k=znamo.count(0), n=len(znamo)) if znamo else ""))
    if rupa:
        crtica.append(t["rupa"].format(n=rupa, t=plural(rupa, t["jutro"][7], lang)))
    return " ".join(filter(None, (t["putem"].format(k=putem, n=k, t=plural(k, t["t"], lang)) if putem else "", t["crtica"].format(x="; ".join(crtica)) if crtica else "",
                                  t["crtkan"] if any(x["znak"] == "tr" for x in svi) and any(x["uzivo"] for x in gotovi) else "")))


def _zapis(d, lang):
    t, svi = TX[lang], _tjedni(d)
    if not svi:
        return f"<h1>{esc(t['h1_ne' if d['raspon'] is F.NECITLJIVO else 'h1_0'])}</h1>"
    gotovi = [x for x in svi if x["znak"] in GOTOV]
    k, n, nasi = sum(x["unutar"] for x in gotovi), len(gotovi), sum(x["uzivo"] for x in gotovi)
    tko = "" if not n else t["sve"] if nasi == n else t["neke"].format(k=nasi) if nasi else t["poslije"]
    return (f"<h1>{esc(t['h1'].format(k=k, n=n, t=plural(n, t['t'], lang)) if n else t['h1_0'])}</h1><p class=ds-m>{esc(t['sto'])} {esc(tko)}</p>"
            + _kvadrati([x for x in svi if not x["uzivo"]], d, lang) + _kvadrati([x for x in svi if x["uzivo"]], d, lang)
            + _promasaj(svi, d, lang) + _p(_kako(svi, lang)))


def _tablica(red, d, lang):
    """The weeks as rows, under a line that says how their ranges came about."""
    t, out, prije = TX[lang], "", None
    for x in red:
        if x["vrsta"] != prije:
            prije = x["vrsta"]
            out += f"<tr class=nu-g><th colspan=3 scope=rowgroup>{esc(t['vrsta'][prije])}</th></tr>"
        (dan, raspon, bilo), znak = (esc(v) or "–" for v in _tjedan(x, d, lang)), "nt" if x["unutar"] is None else "da" if x["unutar"] else "ne"
        out += (f'<tr><td><i class="nu-q {znak}" role=img aria-label="{esc(t["kvadrat"][znak])}"></i>{dan}</td><td class=n>{raspon}</td>'
                f'<td class=n>{f"<b>{bilo}</b>" if znak == "ne" else bilo}</td></tr>')
    return prognozastr._tablica(t["stupci"], ()).replace("<tbody>", "<tbody>" + out, 1)


def _zadnja(d, lang):
    """The last four weeks of the calendar, also when one of them was hidden or has no number."""
    t, gotovi = TX[lang], [x for x in _tjedni(d) if x["znak"] != "tr" and (x["dan"] + 8) * D <= d["now"]]
    if len(gotovi) < 4:
        return ""
    svi = _tablica(gotovi, d, lang) + _p(" ".join((prognozastr._koliko(d["raspon"], 7, lang), t["znalo"] if any(x["vrsta"] == "poslije" for x in gotovi) else "", t["peti"])))
    return (danas._naslov(t["zadnja"], t["prognoza"], prognozastr.PUT) + _tablica(gotovi[-4:], d, lang)
            + ("" if 7 in prognozastr._vidljivi(d["raspon"]) else _p(prognozastr._ne(d["raspon"], 7, lang))) + _zatvoreno(t["brojke"], svi))


# ---------- the direction, the links ------------------------------------------------------------------------------------------

def _isprobano(d, lang):
    """How many ways of guessing up or down were tried and what came of them; those of the forecast by the count of its own page. Before the register is written the forecast speaks alone, and it
    speaks for itself when one of its signs holds."""
    t, f, p = TX[lang], d["raspon"], d["ucenje"].get("pitanja") or {}
    n, k, ceka = p.get("smjer"), len(p.get("znakova") or ()), p.get("ceka")
    poznatih, prognoza, vrijede = (prognozastr._poznatih(f), prognozastr._smjer(f, lang)[:1], prognozastr._potvrdeni(f)) if f else (0, [], [])
    if not n:
        return " ".join(prognoza)
    x = dict(n=n, j=plural(n, t["nacin"], lang), p=poznatih, z=plural(poznatih, t["poznat"], lang))
    return " ".join([*(prognoza if vrijede else ()), t["jos" if vrijede else "uz" if poznatih else "samo"].format(**x),
                     t["naznake"].format(k=k, daju=plural(k, t["daju"], lang)) if k else t["nijedan"], *([t["ceka"].format(n=ceka, j=plural(ceka, t["cekaju"], lang))] if ceka else ())])


def _smjer(d, lang):
    """Not shown, and what the next trial of our unseen estimates asks for first (ucenje/smjer.py)."""
    t, sudovi, dan = TX[lang], d["ucenje"].get("sudovi", ()), int(d["now"] // D)
    x = min((x for x in sudovi or () if not x["presuda"] and not x["vrsta"].endswith("_trziste")), key=lambda x: x["jos_dana"], default=None)      # the odds of the market are there only on some mornings
    gotovo, red, traka = [x["presuda"]["prolazi"] for x in sudovi or () if x["presuda"]], [t["zapis"]], ""
    if x:
        n, k, do = x["treba"], min(x["jutara"], x["treba"]), _broj(x["do"])
        red.append(t["tek"].format(n=n, j=plural(n, t["jutro"][x["dana"]], lang)))
        sud = (do + 1 if k else dan) + (n - k) * x["dana"]                       # the first day on which enough results can be here
        sud += -(sud + 3) % 7                                                    # it is judged on Mondays (ucenje/posao.tjedan); 1.1.1970. was a Thursday
        desno = t["ocjena"] if k == n else t["stanje"].format(d=_dan(do, d, lang)) if dan - do > x["dana"] + STARO_D else t["sud"].format(d=_dan(sud, d, lang))
        traka = f'<div aria-hidden=true><i style="width:{100 * k / n:.0f}%"></i></div><p class=ds-x><span>{esc(t["od"].format(k=k, n=n))}</span><span>{esc(desno)}</span></p>'
    elif d["necitljivo"] or sudovi is None:
        traka = f"<p class='ds-s ds-m'>{esc(t['bez_brojki'])}</p>"
    if not x:
        red.append(t["tek0"])
    if gotovo:
        red.append(t["presudeno"].format(n=len(gotovo), k=sum(gotovo)))
    return danas._naslov(t["smjer"]) + f"<p><b>{esc(t['ne'])}</b> {esc(_isprobano(d, lang))}</p><div class=nu-s><b>{esc(t['kad'])}</b><p class=ds-s>{esc(' '.join(red))}</p>{traka}</div>"


def _veze(d, lang):
    """The same day and the day after, side by side: a full sign on the left and an empty one on the right is what goes together and announces nothing."""
    t, i, po = TX[lang], int(lang == "en"), {(x["niz"], x["sutra"]): x for x in d["veze"]}
    nizovi = [n for n in IME if (n, 0) in po]
    if not nizovi:
        return danas._naslov(t["veze"]) + f"<p class=ds-m>{esc(t['nije' if d['necitljivo'] else 'nema'])}</p>"
    do = max(x["do"] for x in d["veze"])
    staro = f"<span class='ds-s ds-m'>{esc(t['stanje'].format(d=_dan(do, d, lang)))}</span>" if d["now"] / D - _broj(do) > VEZE_D else ""
    izmjereno = {f"{n}|{s}": po[n, s]["razina"] if (n, s) in po else "premalo" for n in nizovi for s in (0, 1)}
    razine = bez_slucajnih(izmjereno)
    n, k, m = len(razine), *(sum(razine[f"{x}|{s}"] == "potvrdeno" for x in nizovi) for s in (0, 1))
    naznaka, slabih = (list(x.values()).count("naznaka") for x in (razine, izmjereno))
    kaze = [t["isti"].format(ide=plural(k, t["ide"], lang), k=t["svih"].format(n=k) if k == len(nizovi) else t["od"].format(k=k, n=len(nizovi)))] if k else []
    kaze += [t["sutra"].format(m=m)] if m else [sutra(razine, i)] if k else [t["malo" if set(razine.values()) == {"premalo"} else "isti0"]]
    kaze += [t["samo_n"].format(k=naznaka, n=n, daju=plural(naznaka, t["daju"], lang))] if naznaka else []
    ime = lambda x: esc(IME[x][i][:1].upper() + IME[x][i][1:])   # noqa: E731
    znak = lambda x, s: f'<i class="nu-z {razine[f"{x}|{s}"]}"></i>{esc(t["razina"][razine[f"{x}|{s}"]])}'   # noqa: E731
    obrnuto = lambda x: f"<small>{esc(OBRNUTO[i].strip(' ()'))}</small>" if razine[f"{x}|0"] in RAZINA and po[x, 0]["r"] < 0 else ""   # noqa: E731
    znaci = [RAZINA[r][i] + PROVJERENO[i].format(m=n, v=plural(n, t["takvih"], lang)) * (r == "naznaka") for r in RAZINA if r in razine.values()]
    znaci += [SLUCAJNO[i].format(k=slabih, m=n)] if slabih > naznaka else []

    def broj(x, s):
        x = po.get((x, s))
        return f"{t['od'].format(k=x['isto'], n=x['velikih'])}<small>{num(x['r'], lang, 2).replace('-', '−')}</small>" if x else "–"
    dana = lambda x: f"<small>{esc(t['dana'].format(n=x['n'], a=_dan(x['od'], d, lang), b=_dan(x['do'], d, lang)))}</small>"   # noqa: E731
    brojke = prognozastr._tablica(("", *t["dani"]), [(ime(x) + dana(po[x, 0]), broj(x, 0), broj(x, 1)) for x in nizovi])
    return (f"<div class=ds-h><h2 class=nosec>{esc(t['veze'])}</h2>{staro}</div><p>{esc(' '.join(kaze))}</p>"
            + prognozastr._tablica(("", *t["dani"]), [(ime(x) + obrnuto(x), znak(x, 0), znak(x, 1)) for x in nizovi]).replace("class='", "class='nu-v ", 1)
            + (f"<p class='ds-s ds-m'>{esc(' '.join(znaci))}</p>" if znaci else "") + _zatvoreno(t["brojke"], brojke + _p(t["brojke_v"])))


# ---------- the diary ---------------------------------------------------------------------------------------------------------

def _dijelovi(x, lang, bez=None):
    return "<ul>" + "".join(f"<li><span class='ds-s ds-m'>{esc(a)}</span>{esc(b)}</li>" for j, (a, b) in enumerate(zip(TX[lang]["dijelovi"], x[lang])) if j != bez) + "</ul>"


def _dnevnik(d, lang):
    """The newest one open, the older ones closed under it. What had to be unlearned stands in a block of its own (_oducili)."""
    t, tjedan = TX[lang], lambda x: esc(TX[lang]["tjedan"].format(d=_dan(x["do"], d, lang)))
    if not d["dnevnici"]:
        return danas._naslov(t["dnevnik"]) + f"<p class=ds-m>{esc(t['nije' if d['necitljivo'] else 'prazan'])}</p>"
    x, *stari = d["dnevnici"]
    return (f"<div class=ds-h><h2 class=nosec>{esc(t['dnevnik'])}</h2><span class='ds-s ds-m'>{tjedan(x)}</span></div>" + _dijelovi(x, lang, 2 if x["oducili"] else None)
            + (_zatvoreno(t["stariji"], "".join(f"<h3>{tjedan(x)}</h3>{_dijelovi(x, lang)}" for x in stari)) if stari else ""))


def _oducili(d, lang):
    t, svi = TX[lang], [x for x in d["dnevnici"] if x["oducili"]]
    return danas._naslov(t["oducili"]) + "<ul>" + "".join(
        f"<li><span class='ds-s ds-m'>{esc(t['tjedan'].format(d=_dan(x['do'], d, lang)))}</span>{esc(x[lang][2])}</li>" for x in svi) + "</ul>" if svi else ""


# ---------- the page ----------------------------------------------------------------------------------------------------------

def stranica(html, lang, now=None):
    from ui.makrosit import cg_credit
    d, t = podaci(now), TX[lang]
    polja = [b for b in (danas._safe(f, d, lang) for f in (_zapis, _zadnja, _smjer, _veze, _dnevnik, _oducili)) if b]
    tijelo = (f"{danas.CSS}{CSS}<div class='ds nu'>" + "".join(f"<div class=ds-2>{''.join(f'<div>{p}</div>' for p in polja[k:k + 2])}</div>" for k in range(0, len(polja), 2))
              + f'<a class="ds-l r-pri" href="/trziste?v=analiza"><span>{esc(t["analiza"])}</span>{danas.DALJE}</a></div>'
              f"<div class=ds><p class='ds-s ds-m ds-f'>{esc(t['utc'])}</p>{cg_credit(lang) if d['raspon'].get('tjedni') else ''}</div>")
    i, k = html.index("<main>") + len("<main>"), html.rindex("</main>")
    j = html.index("</div>", html.index("<div id=pglab", i)) + len("</div>")       # the row of views, the arrow up and the words of the long tables stay in front
    red = re.sub(r'(<nav class="ms-red.*?href=")[^"]+(?=" class="on)', rf"\g<1>{ekran.NAUCENO}", html[i:j], count=1, flags=re.S)
    html = re.sub(r"<title>.*?(?= · )", f"<title>{t['naslov']}", html[:i], count=1) + red + tijelo + html[k:]
    kad = d["raspon"].get("kad")
    staro = bool(kad) and d["now"] - kad > STARO_D * D
    return html, kad and ((danas.od if staro else danas._trenutak)(kad, lang), staro)
