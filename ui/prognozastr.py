"""How far the price of a project may go (28.12., prognoza/): the one place where a page reads prognoza/.

    blok(id, now, lang)    the block of a project's page: the range in words, a bar around the price it starts from, how often such a range held, no direction
    pregled(now)           /trziste?v=prognoza: Bitcoin's range in words, the direction, then every coin on one percent scale, the calmest first

What may be shown is decided by the job (prognoza/posao.py); here are only the words, the conclusion first and the numbers closed under it. A range that
does not hold often enough is not shown and the page says how often it did; the same bars then show between which prices the coins were in the last month
(projekti/kretanje.mjesec), and are called the past. "After h days", never "stayed inside": on the way the price leaves many of
them. Never up or down, unless a sign we measured told it, and then with its counts. Both languages are written here (translate=no), run_ui sends a
reader his own. No network; nothing that trades reads this."""
import datetime as dt
import math
import re
import time
from zoneinfo import ZoneInfo

from prognoza import podaci as P
from projekti import kretanje as KR
from ui import zakljucci as Z
from ui.html import esc
from ui.zakljucci import mnozina

PUT = "/trziste?v=prognoza"
N = "\u00a0"
MJ = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

TX = {
    "hr": dict(
        naslov="Koliko bi se cijena mogla pomaknuti", naslov_p="Koliko se cijena micala", proslo="U zadnjih {n} dana cijena je bila između {a} i {b}.",
        raspon="Za {h} dana ({d}) cijena bi mogla biti između {a} i {b}.",
        btc="Za {h} dana ({d}) Bitcoin bi mogao biti između {a} i {b}: od oko {x} niže do oko {y} više.",
        unatrag="U provjeri unatrag ({r}, svi projekti zajedno) cijena je nakon {h} dana bila unutar takvog raspona u {k} od 100 slučajeva.",
        knjiga="Kroz {r} pokazali smo {n} takvih raspona, a cijena je nakon {h} dana bila unutar njih {k} {p}.",
        smjer="Kamo će cijena, gore ili dolje, ne znamo.", smjer_da="Kamo će cijena, gore ili dolje, ne možemo pouzdano reći.",
        smjer_n="Kamo će cijene, gore ili dolje, ne znamo: provjerili smo {n} {z} kroz {r} i nijedan to nije pouzdano rekao.",
        smjer_m="Kamo će cijene, gore ili dolje, uglavnom ne znamo: provjerili smo {n} {z} kroz {r}, a zasad {v} {m}.",
        znak="{o} cijena je nakon {h} dana bila viša u {a} od 100 slučajeva, a u suprotnom slučaju u {b}. Slučajeva: {n}, kroz {r}. Može prestati.",
        ceka="Prvi raspon izračunat ćemo kad se skupe cijene.", ceka_novo="Novi raspon izračunat ćemo kad stignu nove cijene.",
        mlad="Za ovaj projekt još nemamo dovoljno cijena za raspon.",
        stoji="Raspon trenutačno ne prikazujemo: u zadnje vrijeme cijena je nakon {h} dana bila unutar njega u {k} od 100 slučajeva, a trebala bi u oko 80.",
        jos="Raspon za {h} dana još ne prikazujemo: vrijedio je u {k} od 100 slučajeva, ali smo ga dosad provjerili kroz samo {r}.",
        nfa="Mjerenje prošlosti, nije savjet.", pocetna="Na Početnoj stoji i mišljenje za idući dan, iz drugih znakova. Ni ono nije dokazano.",
        svi="Svi projekti na jednom grafu", brojke="Prikaži brojke",
        h2="Koliko bi se koja cijena mogla pomaknuti u {h} dana", h2_p="Koliko su se cijene micale u zadnjih {n} dana", za="Za {h} dana",
        kako="Što je crta dulja, to se cijena jače miče. Na nuli je cijena {d}. Dodirni projekt za više.",
        kako_p="Crta ide od najniže do najviše cijene u tih {n} dana. Na nuli je cijena {d}. To je prošlost i ne govori što dolazi. Dodirni projekt za više.",
        skupine=("Za usporedbu", "Najmirnije", "U sredini", "Najnemirnije"), red="{i}: za {h} dana od {x} niže do {y} više", red_p="{i}: u zadnjih {n} dana od {x} niže do {y} više",
        pocetak="Cijena od koje računamo ({d})", dolje="Najniže", gore="Najviše", sam="Samo ovaj projekt, unutar raspona", zajedno="Svi zajedno, unutar raspona",
        lani="Svi zajedno, zadnjih pola godine", putem="Putem barem jednom izvan raspona, po dnevnim cijenama", razd="Provjereno kroz", od100="{k} od 100",
        stupci=("Projekt", "Cijena", "Za {h} dana", "Unutar*"),
        zvj="Cijene su od {d}. * U provjeri unatrag: u koliko je od 100 slučajeva cijena tog projekta nakon {h} dana bila unutar raspona.",
        provjera="Kako smo provjerili raspon", dana="{h} dana",
        provjera_t="Raspon je zamišljen da vrijedi u oko 80 od 100 slučajeva. Za svaki dan u prošlosti izračunali smo ga samo iz cijena do tog dana i pogledali gdje je cijena bila poslije. Koliko je puta od 100 bila unutar njega:",
        provjereno=dict(unutar="Svi projekti", zadnjih="Zadnjih pola godine", polovice="Starija / novija polovica", dva="Bitcoin / Ethereum", deset="10 najvećih / ostali",
                        putem="Putem barem jednom izvan, po dnevnim cijenama", n="Provjerenih raspona", razdoblja="Odvojenih razdoblja", sirina="Uobičajen raspon: Bitcoin", ostali="Uobičajen raspon: ostali"),
        caveat="Provjera je rađena na projektima koji su veliki danas. Oni koji su u međuvremenu propali nisu u brojkama, pa je pravi udio vjerojatno malo manji.",
        znakovi="Znakovi za smjer", znak_h="Znak",
        znakovi_t="Prvi broj: u koliko je od 100 slučajeva cijena poslije bila viša kad je znak bio tu. Drugi broj: isto, u suprotnom slučaju. Kod znakova koji počinju s „među” i „blizu” to je suprotna trećina projekata: "
                  "najlošiji u tjednu, najdalji od vrha ili najnemirniji. Slični brojevi znače da znak ništa ne govori. Provjera je bilo {m}.",
        razina={"naznaka": "naznaka", "potvrdeno": "potvrđeno", "premalo": "premalo podataka"},
        razdoblje={7: ("tjedan", "tjedna", "tjedana"), 30: ("mjesec", "mjeseca", "mjeseci")},
        z={"prosjek50": ("Prosjek 50 dana iznad prosjeka 200", "Kad je prosječna cijena zadnjih 50 dana iznad prosjeka zadnjih 200,"),
           "prosjek200": ("Cijena iznad prosjeka 200 dana", "Kad je cijena iznad prosjeka zadnjih 200 dana,"),
           "btc30": ("30 dana jači od Bitcoina", "Kad je projekt zadnjih 30 dana jači od Bitcoina,"),
           "btc90": ("90 dana jači od Bitcoina", "Kad je projekt zadnjih 90 dana jači od Bitcoina,"),
           "tjedan": ("Među najboljima u tjednu", "Kod trećine projekata koji su zadnji tjedan prošli najbolje"),
           "vrh": ("Blizu vrha godine", "Kod trećine projekata najbližih svojem vrhu u godini"),
           "pola": ("Najviše upola niže od vrha godine", "Kad cijena nije pala više od pola ispod vrha godine,"),
           "mirni": ("Među najmirnijima", "Kod trećine projekata s najmirnijom cijenom")}),
    "en": dict(
        naslov="How far the price could move", naslov_p="How much the price has moved", proslo="In the last {n} days the price was between {a} and {b}.",
        raspon="In {h} days ({d}) the price could be between {a} and {b}.",
        btc="In {h} days ({d}) Bitcoin could be between {a} and {b}: from about {x} lower to about {y} higher.",
        unatrag="In our check of the past ({r}, all projects together) the price was inside such a range after {h} days in {k} of 100 cases.",
        knjiga="Over {r} we have shown {n} such ranges, and after {h} days the price was inside them {k} {p}.",
        smjer="Whether the price will go up or down, we do not know.", smjer_da="Whether the price will go up or down, we cannot say reliably.",
        smjer_n="Whether prices will go up or down, we do not know: we checked {n} {z} over {r} and none of them told it reliably.",
        smjer_m="Whether prices will go up or down, we mostly do not know: we checked {n} {z} over {r}, and so far {m} {v}.",
        znak="{o} the price was higher after {h} days in {a} of 100 cases, and in {b} in the opposite case. Cases: {n}, over {r}. It can stop.",
        ceka="We will work out the first range once the prices are collected.", ceka_novo="We will work out a new range once new prices arrive.",
        mlad="We do not have enough prices of this project for a range yet.",
        stoji="We are not showing the range right now: lately the price was inside it after {h} days in {k} of 100 cases, and it should be in about 80.",
        jos="We are not showing the range for {h} days yet: it held in {k} of 100 cases, but so far we could check it over only {r}.",
        nfa="A measurement of the past, not advice.", pocetna="The Home page also has an opinion for the next day, from other signs. It is not proven either.",
        svi="All projects on one chart", brojke="Show the numbers",
        h2="How far each price could move in {h} days", h2_p="How much prices moved in the last {n} days", za="In {h} days",
        kako="The longer the line, the more the price moves. Zero is the price on {d}. Tap a project for more.",
        kako_p="The line goes from the lowest to the highest price of those {n} days. Zero is the price on {d}. It is the past and does not say what comes. Tap a project for more.",
        skupine=("For comparison", "Calmest", "In between", "Wildest"), red="{i}: in {h} days from {x} lower to {y} higher", red_p="{i}: in the last {n} days from {x} lower to {y} higher",
        pocetak="The price we count from ({d})", dolje="Lowest", gore="Highest", sam="This project alone, inside the range", zajedno="All together, inside the range",
        lani="All together, the last half-year", putem="Outside the range at least once on the way, by daily prices", razd="Checked over", od100="{k} of 100",
        stupci=("Project", "Price", "In {h} days", "Inside*"),
        zvj="Prices are from {d}. * In our check of the past: in how many of 100 cases the price of that project was inside the range after {h} days.",
        provjera="How we checked the range", dana="{h} days",
        provjera_t="The range is meant to hold in about 80 of 100 cases. For every past day we worked it out only from the prices up to that day and looked where the price was later. How many times of 100 it was inside:",
        provjereno=dict(unutar="All projects", zadnjih="The last half-year", polovice="Older / newer half", dva="Bitcoin / Ethereum", deset="The 10 largest / the rest",
                        putem="Outside at least once on the way, by daily prices", n="Ranges checked", razdoblja="Separate periods", sirina="Usual range: Bitcoin", ostali="Usual range: the rest"),
        caveat="We checked projects that are large today. Those that failed in the meantime are not in the numbers, so the true share is probably a little lower.",
        znakovi="Signs of direction", znak_h="Sign",
        znakovi_t="First number: in how many of 100 cases the price was higher afterwards when the sign was there. Second: the same in the opposite case. For the signs that start with “among” and “near” that is the opposite third of the projects: "
                  "the worst of the week, the farthest from the top or the wildest. Similar numbers mean the sign tells nothing. We made {m} checks.",
        razina={"naznaka": "hint", "potvrdeno": "confirmed", "premalo": "too little data"},
        razdoblje={7: ("week", "weeks", "weeks"), 30: ("month", "months", "months")},
        z={"prosjek50": ("50-day average above the 200-day one", "When the average price of the last 50 days is above that of the last 200,"),
           "prosjek200": ("Price above its 200-day average", "When the price is above its average of the last 200 days,"),
           "btc30": ("Stronger than Bitcoin over 30 days", "When the project did better than Bitcoin over the last 30 days,"),
           "btc90": ("Stronger than Bitcoin over 90 days", "When the project did better than Bitcoin over the last 90 days,"),
           "tjedan": ("Among the best of the week", "For the third of the projects that did best in the last week,"),
           "vrh": ("Near the top of the year", "For the third of the projects nearest to their top of the year,"),
           "pola": ("At most half below the top of the year", "When the price is not more than half below its top of the year,"),
           "mirni": ("Among the calmest", "For the third of the projects with the calmest price,")}),
}

CSS = """<style>
.rp-b{margin:14px 0 12px}.rp-b .v{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:0;font-size:14px;line-height:1.3}.rp-b .v b{font-weight:600;text-align:center}
.rp-b small{font-weight:400;color:var(--mut);font-size:14px;white-space:nowrap}.rp-b div{position:relative;height:10px;margin:8px 0 0;border-radius:5px;background:var(--soft)}
.rp-b i{position:absolute;top:0;bottom:0;border-radius:5px;background:var(--acc);opacity:.8}.rp-b div:after{content:"";position:absolute;left:50%;top:-5px;bottom:-3px;width:2px;margin-left:-1px;background:var(--fg)}
.pj .rp-b .k{display:flex;justify-content:space-between;gap:10px;margin:6px min(var(--b),calc(50% - 104px)) 0 min(var(--a),calc(50% - 104px));font-size:15px;font-weight:600;white-space:nowrap}
.rp-b .k small{margin-left:5px}.rp-b em{display:block;margin:12px 0 0;font-style:normal;font-size:14px;color:var(--mut)}
.rp h2{margin-top:26px!important}.rp-l{border-bottom:1px solid var(--line);margin:10px 0 6px}.rp-l>*{display:grid;grid-template-columns:104px minmax(0,1fr);column-gap:10px}
.pj .rp-l a,.rp-l div{min-height:48px;color:var(--fg);text-decoration:none;font-size:15.5px;line-height:1.25}.rp-l b{grid-area:1/1;align-self:end;font-weight:550;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rp-l>*>small{grid-area:2/1;color:var(--mut);font-size:14px;font-variant-numeric:tabular-nums;white-space:nowrap}.rp-l span{grid-area:1/2/3/3;position:relative;background:var(--crte)}
.rp-l span:after{content:"";position:absolute;left:50%;top:0;bottom:0;width:2px;margin-left:-1px;background:var(--fg);opacity:.55}
.rp-l i{position:absolute;top:50%;height:10px;margin-top:-5px;border-radius:5px;background:var(--acc);opacity:.8}.rp-l a b{color:var(--acc)}.rp-l a:hover i{opacity:1}
.rp-l h3{margin:0;padding:12px 0 6px;border-top:1px solid var(--line);font-size:14px;font-weight:600;color:var(--mut);align-items:end}
.rp-l h3 em{position:relative;height:18px;font-style:normal;font-weight:400}.rp-l h3 small{position:absolute;bottom:0;transform:translateX(-50%);font-size:12.5px;white-space:nowrap}
.rp table{width:100%;font-size:14px}.rp th,.rp td{padding:8px 6px 8px 0;white-space:normal;vertical-align:baseline}
.rp .n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}.rp td small{display:block;color:var(--mut)}
@media(min-width:701px){.rp-l>*{grid-template-columns:150px minmax(0,1fr) 104px}.pj .rp-l a,.rp-l div{min-height:44px}.rp-l b{align-self:center}.rp-l>*>small{grid-area:1/3;align-self:center;text-align:right}
 .rp-l span{grid-area:1/2}}
</style>"""


# ---------- numbers ------------------------------------------------------------------------------------------------------

def cijena(x, lang):
    """Three figures that count: 78449 -> "78.400 $" / "$78,400", 0.012345 -> "0,0123 $" / "$0.0123"."""
    y = float(f"{x:.3g}")
    s = f"{y:,.{max(0, 2 - math.floor(math.log10(y)))}f}"
    return s.translate(str.maketrans(",.", ".,")) + N + "$" if lang == "hr" else "$" + s


def posto(x, lang, znak=True):
    """-0.093 -> "−9 %" / "−9%"; what rounds to nothing has no sign."""
    n = f"{abs(100 * x):.0f}"
    return ("" if n == "0" or not znak else "+" if x > 0 else "−") + n + (N if lang == "hr" else "") + "%"


def trenutak(dan, lang, sat=False):
    """The moment a UTC day ends, in Zagreb: "5.1." / "5 Jan"; sat: with the hour. Every price of a daily series is of such a moment, and says so."""
    t = dt.datetime.fromtimestamp((dan + 1) * P.D, ZoneInfo("Europe/Zagreb"))
    if lang == "hr":
        return f"{t.day}.{t.month}." + (f" u {t.hour} h" if sat else "")
    return f"{t.day} {MJ[t.month - 1]}" + (f" at {t.hour}:00 in Zagreb" if sat else "")


def _par(r, lang):
    """The two ends of a range against its price: "−11 / +12 %"."""
    return " / ".join(posto(r[k] / r["px"] - 1, lang) for k in ("lo", "hi")).replace((N if lang == "hr" else "") + "% /", " /")


def _broj(n, lang):
    return f"{n:,}".replace(",", ".") if lang == "hr" else f"{n:,}"


def _razdoblja(n, h, lang):
    return f"{n} {mnozina(n, *TX[lang]['razdoblje'][h]) if lang == 'hr' else TX[lang]['razdoblje'][h][n != 1]}"


def _povijest(dana, lang):
    """How far back the prices go, in words that follow "kroz" / "over"."""
    g, m = round(dana / 365), round(dana / 30.4)
    if dana < 330:
        return f"zadnja {m} mjeseca" if lang == "hr" and m < 5 else f"zadnjih {m} mjeseci" if lang == "hr" else f"the last {m} months"
    if lang == "hr":
        return {1: "zadnju godinu", 2: "zadnje dvije godine", 3: "zadnje tri godine", 4: "zadnje četiri godine"}.get(g, f"zadnjih {g} godina")
    return {1: "the last year", 2: "the last two years", 3: "the last three years", 4: "the last four years"}.get(g, f"the last {g} years")


# ---------- sentences ----------------------------------------------------------------------------------------------------

def _p(*xs, cls=""):
    s = " ".join(x for x in xs if x)
    return f"<p{f' class={cls}' if cls else ''}>{esc(s)}</p>" if s else ""


def _vidljivi(d):
    """The horizons that may be shown today, the shortest first."""
    return [h for h in P.H if d["stanje"].get(h, {}).get("prikazano")]


def _koliko(d, h, lang):
    """How often such a range held: our own ledger once it is long enough, until then the check of the past, and it says which."""
    t, kn = TX[lang], d["pogodci"][h]
    if kn:
        return t["knjiga"].format(n=_broj(kn[1], lang), h=h, k=_broj(kn[0], lang), r=_razdoblja(kn[2], h, lang),
                                  p=mnozina(kn[0], "put", "puta", "puta") if lang == "hr" else "time" if kn[0] == 1 else "times")
    m = d["mjera"]["raspon"][h]
    return t["unatrag"].format(h=h, k=round(m["unutar"]), r=_razdoblja(m["razdoblja"], h, lang))


def _ne(d, h, lang):
    """Why a horizon is not shown, with the share that says so."""
    r, u = d["mjera"]["raspon"][h], d["stanje"].get(h, {}).get("udio")
    if r["razdoblja"] < P.RAZDOBLJA:
        return TX[lang]["jos"].format(h=h, k=round(r["unutar"]), r=_razdoblja(r["razdoblja"], h, lang))
    return TX[lang]["stoji"].format(h=h, k=round(r["unutar"] if u is None else u))


def _nista(d, lang):
    """The one sentence when there is no range at all, else ""."""
    if not d or not d["stanje"]:
        return TX[lang]["ceka"]
    return "" if _vidljivi(d) else _ne(d, min(d["mjera"]["raspon"]), lang)


def _poznatih(d):
    """How many of the well-known signs had enough data to be checked."""
    return len({z["znak"] for z in d["mjera"]["smjer"] if z["razina"] != "premalo"})


def _potvrdeni(d):
    return [z for z in d["mjera"]["smjer"] if z["razina"] == "potvrdeno"] if d else []


def _smjer(d, lang):
    """What we know of up and down: [the sentence, one more for every sign that passed]."""
    t, m = TX[lang], d["mjera"]
    n, da = _poznatih(d), _potvrdeni(d)
    if not n:
        return [t["smjer"]]
    x = dict(n=n, r=_povijest(m["do"] - m["od"], lang), m=len(da),
             z=mnozina(n, "poznati znak", "poznata znaka", "poznatih znakova") if lang == "hr" else "well-known sign" if n == 1 else "well-known signs",
             v=mnozina(len(da), "vrijedi", "vrijede", "vrijedi") if lang == "hr" else "holds" if len(da) == 1 else "hold")
    return [t["smjer_m" if da else "smjer_n"].format(**x)] + [
        t["znak"].format(o=t["z"][z["znak"]][1], h=z["h"], a=round(z["poslije"][0]), b=round(z["poslije"][1]), n=_broj(z["n"], lang),
                         r=_razdoblja(z["razdoblja"], z["h"], lang)) for z in da]


# ---------- the block of a project -----------------------------------------------------------------------------------------

def _traka(rasponi, kraj, lang):
    """The ranges as bars on one scale, zero in the middle; the price they start from above it. rasponi: [(h, range)]; kraj: the end of the scale all coins share
    (_kraj), so that a calm one looks calm."""
    px, t, red = rasponi[0][1]["px"], TX[lang], ""
    m = lambda x: 50 + 50 * (x / px - 1) / kraj   # noqa: E731
    for h, r in rasponi:
        a, b = m(r["lo"]), m(r["hi"])
        ends = "".join(f"<span>{esc(cijena(x, lang))}<small>{posto(x / px - 1, lang)}</small></span>" for x in (r["lo"], r["hi"]))
        red += ((f"<em>{esc(t['dana'].format(h=h))}</em>" if rasponi[1:] else "") + f'<div><i style="left:{a:.1f}%;width:{b - a:.1f}%"></i></div>'
                f'<p class=k style="--a:{a:.1f}%;--b:{100 - b:.1f}%">{ends}</p>')
    return (f"<div class=rp-b aria-hidden=true><p class=v><small>{posto(-kraj, lang)}</small><b>{esc(trenutak(rasponi[0][1]['dan'], lang, True))}: {esc(cijena(px, lang))}</b>"
            f"<small>{posto(kraj, lang)}</small></p>{red}</div>")


def _parovi(xs):
    return "<ul>" + "".join(f"<li class=dv><span>{esc(a)}</span><span>{esc(b)}</span></li>" for a, b in xs) + "</ul>"


def _recenice(rasponi, lang):
    """Between which two prices it could be after so many days, and which day that is."""
    return "".join(_p(TX[lang]["raspon"].format(h=h, d=trenutak(r["dan"] + h, lang), a=cijena(r["lo"], lang), b=cijena(r["hi"], lang))) for h, r in rasponi)


def _brojke_projekta(d, id, rasponi, lang, px=cijena):
    """px: how the price it starts from is written."""
    t, out = TX[lang], []
    for h, r in rasponi:
        m = d["mjera"]["raspon"][h]
        od100 = lambda k: t["od100"].format(k=round(k))   # noqa: E731
        out.append((_p(t["za"].format(h=h), cls="m") if rasponi[1:] else "") + _parovi(
            [(t["pocetak"].format(d=trenutak(r["dan"], lang, True)), px(r["px"], lang)),
             *((t[k], f"{cijena(r[x], lang)} ({posto(r[x] / r['px'] - 1, lang)})") for k, x in (("dolje", "lo"), ("gore", "hi")))]
            + ([(t["sam"], od100(m["coini"][id]))] if id in m["coini"] else [])
            + [(t["zajedno"], od100(m["unutar"])), (t["lani"], od100(m["zadnjih"])), (t["putem"], od100(m["putem"])), (t["razd"], _razdoblja(m["razdoblja"], h, lang))]))
    return "".join(out) + _p(t["caveat"], cls="m")


def blok(id, now=None, lang="hr"):
    """The section of one project as HTML; id "btc" is Bitcoin. It is never empty: without a range it shows where the price was in the last month and says why there
    is no range."""
    from ui.makrosit import cg_credit
    from ui.projektistr import _blok, _zatvoreno
    now, t = now or time.time(), TX[lang]
    d = P.citaj(now)
    nista, svi = _nista(d, lang), d.get("rasponi") or {}
    rasponi = [] if nista else [(h, svi[id][h]) for h in _vidljivi(d) if h in svi.get(id, {})]
    smjer = t["smjer_da" if _potvrdeni(d) else "smjer"]
    if not rasponi:
        zasto, svi = _p(nista or t["mlad" if svi else "ceka_novo"], smjer if d else ""), KR.mjesec(_imena(lang), now)
        if id not in svi:
            return _blok(t["naslov"], zasto)
        r = svi[id]
        return CSS + _blok(t["naslov_p"], _p(t["proslo"].format(n=KR.MJESEC, a=cijena(r["lo"], lang), b=cijena(r["hi"], lang))) + _traka([(None, r)], _kraj(svi.values()), lang)
                           + zasto + cg_credit(lang) + f'<div class=veze><a href="{PUT}">{esc(t["svi"])} →</a></div>')
    kraj = _kraj(x[h] for x in svi.values() for h, _r in rasponi if h in x)
    return CSS + _blok(t["naslov"], _recenice(rasponi, lang) + _traka(rasponi, kraj, lang) + _p(*(_koliko(d, h, lang) for h, _r in rasponi), smjer)
                       + _zatvoreno(t["brojke"], _brojke_projekta(d, id, rasponi, lang) + cg_credit(lang)) + f'<div class=veze><a href="{PUT}">{esc(t["svi"])} →</a></div>')


# ---------- the view of all of them ------------------------------------------------------------------------------------------

def _imena(lang):
    from projekti import podaci as PP
    from ui.projektistr import ime
    return {"btc": "Bitcoin", **{k["id"]: re.sub(r"\s*\(.*\)", "", ime(k, lang)) for k in PP.kartoni()}}


def _kraj(rasponi):
    """The end of the scale these ranges share: the first round number of percent above the widest of them."""
    x = max(max(r["hi"] / r["px"] - 1, 1 - r["lo"] / r["px"]) for r in rasponi)
    return next((s / 100 for s in (5, 10, 15, 20, 25, 30, 35, 40, 50, 60, 80, 100, 150, 200, 300, 500) if s >= 100 * x), x)


def _crte(kraj):
    """Where the scale has a line and a label: one or two round numbers on each side of zero."""
    k = next((s for s in (.02, .05, .1, .2, .5, 1, 2) if kraj / s <= 3), kraj)
    n = [k * i for i in (1, 2) if k * i < .95 * kraj]
    return [-x for x in reversed(n)] + [0] + n


def _graf(coini, lang, naziv, natpis):
    """A row a coin on one percent scale, each with its two numbers. coini: [(id, name, range)], the calmest first: Bitcoin, which has no page to open, stands on top for
    comparison, the projects under it in three groups. naziv: the name of the chart, natpis: a row in words (i, x, y)."""
    t, kraj = TX[lang], _kraj(r for _i, _n, r in coini)
    m = lambda x: 50 + 50 * x / kraj   # noqa: E731
    btc, svi = ([x for x in coini if (x[0] == "btc") is y] for y in (True, False))
    n = len(svi) // 3 if len(svi) >= 9 else 0
    skupine = [(t["skupine"][0], btc), *(zip(t["skupine"][1:], (svi[:n], svi[n:len(svi) - n], svi[len(svi) - n:])) if n else [("", svi)])]
    skala = "".join(f'<small style="left:{m(x):.1f}%">{posto(x, lang)}</small>' for x in _crte(kraj))
    out = ""
    for ime, red in skupine:
        out += f"<h3>{esc(ime)}<em aria-hidden=true>{skala}</em></h3>" if red else ""
        for i, n, r in red:
            x, y = r["lo"] / r["px"] - 1, r["hi"] / r["px"] - 1
            opis = f'aria-label="{esc(natpis.format(i=n, x=posto(x, lang, False), y=posto(y, lang, False)))}" title="{esc(cijena(r["lo"], lang))} – {esc(cijena(r["hi"], lang))}"'
            crta = f"<b>{esc(n)}</b><small>{_par(r, lang)}</small><span><i style=\"left:{m(x):.1f}%;width:{m(y) - m(x):.1f}%\"></i></span>"
            out += f"<div role=img {opis}>{crta}</div>" if i == "btc" else f'<a href="/projekti/{i}" {opis}>{crta}</a>'
    crte = ",".join(f"linear-gradient(var(--line),var(--line)) {m(x):.1f}% 0/1px 100% no-repeat" for x in _crte(kraj) if x)
    return f'<nav class=rp-l style="--crte:{crte}" aria-label="{esc(naziv)}">{out}</nav>'


def _tablica(glava, redovi):
    n = lambda j: " class=n" if j else ""   # noqa: E731
    return ("<table class='nocols nomob nostk nopage'><thead><tr>" + "".join(f"<th{n(j)}>{esc(x)}</th>" for j, x in enumerate(glava)) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td{n(j)}>{x}</td>" for j, x in enumerate(r)) + "</tr>" for r in redovi) + "</tbody></table>")


def _brojke(d, coini, h, lang):
    """Every coin of a horizon: price, low and high, how often its own ranges held."""
    t, svoji = TX[lang], d["mjera"]["raspon"][h]["coini"]
    return _tablica([x.format(h=h) for x in t["stupci"]], [
        (esc(n), esc(cijena(r["px"], lang)), f"{esc(cijena(r['lo'], lang))}<br>{esc(cijena(r['hi'], lang))}", round(svoji[i]) if i in svoji else "–") for i, n, r in coini]
        ) + _p(t["zvj"].format(h=h, d=trenutak(max(r["dan"] for _i, _n, r in coini), lang, True)), cls="m")


def _provjera(d, lang):
    """How it was checked, both horizons beside each other, and why one of them is not shown."""
    t, raspon, stupci = TX[lang], d["mjera"]["raspon"], []
    sirina = lambda x: f"{posto(math.exp(-x) - 1, lang).rstrip(N + '%')} / {posto(math.exp(x) - 1, lang)}"   # noqa: E731
    par = lambda *ks: " / ".join("–" if k is None else str(round(k)) for k in ks)   # noqa: E731
    for h, m in raspon.items():
        s = m["skupine"]
        stupci.append(dict(unutar=par(m["unutar"]), zadnjih=par(m["zadnjih"]), polovice=par(*m["polovice"]), dva=par(s["btc"]["unutar"], s["eth"]["unutar"]),
                           deset=par(s["najveci"]["unutar"], s["ostali"]["unutar"]), putem=par(m["putem"]), n=_broj(m["n"], lang), razdoblja=_razdoblja(m["razdoblja"], h, lang),
                           sirina=sirina(s["btc"]["sirina"]), ostali=sirina(s["ostali"]["sirina"])))
    return (_p(t["provjera_t"]) + _tablica(["", *(t["dana"].format(h=h) for h in raspon)], [(esc(naziv), *(esc(x[k]) for x in stupci)) for k, naziv in t["provjereno"].items()])
            + "".join(_p(_ne(d, h, lang)) for h in raspon if h not in _vidljivi(d)) + _p(t["caveat"], cls="m"))


def _znakovi(d, lang):
    """The closed list of signs with both shares, none where there is too little data; a hint says that it is one, and how many hints chance alone gives."""
    t, m, po = TX[lang], len(d["mjera"]["smjer"]), {}
    for z in d["mjera"]["smjer"]:
        opis = t["razina"].get(z["razina"], "") + (f" ({_broj(z['n'], lang)})" if z["razina"] == "naznaka" else "")
        brojevi = "" if z["razina"] == "premalo" else " / ".join(str(round(x)) for x in z["poslije"])
        po.setdefault(z["znak"], []).append(brojevi + (f"<small>{esc(opis)}</small>" if opis else ""))
    n = sum(z["razina"] == "naznaka" for z in d["mjera"]["smjer"])
    j = lang == "en"
    return (_p(t["znakovi_t"].format(m=m)) + _tablica([t["znak_h"], *(t["dana"].format(h=h) for h in P.H)], [(esc(t["z"][z][0]), *x) for z, x in po.items()])
            + (_p((Z.SLUCAJNO if Z.slucajnost(["naznaka"] * n, m) else Z.RAZINA["naznaka"])[j].format(k=n, m=m)) if n else ""))


def pregled(now=None):
    """The body of the view, both languages."""
    from ui import makrosit
    from ui.projektistr import CSS as PJ, _zatvoreno
    now, out = now or time.time(), {}
    d = P.citaj(now)
    proslo = {} if d and _vidljivi(d) and d["rasponi"] else KR.mjesec(_imena("hr"), now)
    for lang in ("hr", "en"):
        t, nista, imena, svi = TX[lang], _nista(d, lang), _imena(lang), {}
        for h in [] if nista else _vidljivi(d):
            x = sorted(((i, imena[i], r[h]) for i, r in d["rasponi"].items() if h in r and i in imena), key=lambda x: x[2]["hi"] / x[2]["px"])
            if x:
                svi[h] = x                                # {h: [(id, name, range)]}, the calmest coin first
        h = next(iter(svi), None)                         # the conclusion speaks of the shortest horizon
        r = next((r for i, _n, r in svi.get(h, ()) if i == "btc"), None)
        zak = [nista or ("" if svi else t["ceka_novo"])]
        if r:
            zak = [t["btc"].format(h=h, d=trenutak(r["dan"] + h, lang), a=cijena(r["lo"], lang), b=cijena(r["hi"], lang),
                                   x=posto(r["lo"] / r["px"] - 1, lang, False), y=posto(r["hi"] / r["px"] - 1, lang, False))]
        zak += ([_koliko(d, h, lang)] if h else []) + (_smjer(d, lang) if d else [])
        html = f"<div class=zak>{''.join(map(_p, zak))}{_p(t['nfa'], t['pocetna'], cls='m') if d else ''}</div>"
        dan = lambda x: trenutak(max(r["dan"] for _i, _n, r in x), lang, True)   # noqa: E731
        for j, (h, x) in enumerate(svi.items()):
            naziv = t["h2"].format(h=h)
            graf = _p(t["kako"].format(d=dan(x)), cls="m") + _graf(x, lang, naziv, t["red"].replace("{h}", str(h)))
            html += f"<h2>{esc(naziv)}</h2>{graf}" if not j else _zatvoreno(t["za"].format(h=h), _p(_koliko(d, h, lang)) + graf)
        if not svi and proslo:
            x, n = sorted(((i, imena[i], r) for i, r in proslo.items()), key=lambda x: x[2]["hi"] / x[2]["lo"]), str(KR.MJESEC)
            naziv = t["h2_p"].format(n=n)
            html += f"<h2>{esc(naziv)}</h2>" + _p(t["kako_p"].format(n=n, d=dan(x)), cls="m") + _graf(x, lang, naziv, t["red_p"].replace("{n}", n))
        if d:
            html += (_zatvoreno(t["brojke"], "".join(_brojke(d, x, h, lang) for h, x in svi.items())) + _zatvoreno(t["provjera"], _provjera(d, lang))
                     + _zatvoreno(t["znakovi"], _znakovi(d, lang)))
        html += makrosit.cg_credit(lang) if d or proslo else ""
        out[lang] = f"<div class='pj rp'>{html}</div>"
    return makrosit.app_frame(out) + PJ + CSS
