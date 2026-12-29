"""The whole market or only this coin (28.12., projekti/dan.py): the one place where a page reads that module.

    blok(c, t, lang)         the block of a project's page (ui/projektistr.BLOKOVI): what the price did on the last finished day, with the others or alone, every
                             big coin of that day as a dot, how much of its movement goes with Bitcoin, the numbers closed
    redak_danas(lang, now)   the same day of the whole market in one or two sentences, for the first screen
    rijeci_top30(now)        {CoinGecko id: {lang: a few words}}, for the rows of the 30 largest coins
    opisi(now)               the sentences of that day as rows for the ledger: the source corrects its past, what was said once must not change

The last three are ready and no page calls them (28.12.): what stands on the first screen waits for the owner.

A day is a UTC day, close to close, and only one that is over; it is "yesterday" only while that is true in Zagreb, else it has its date. The words say
what went together, never why, and nothing about where the price goes. Their subject is the price, one gender for all 30 names. Both languages are written
here (translate=no), run_ui sends a reader his own. No network, a missing number is a missing sentence; nothing that trades reads this."""
import datetime as dt
import math
import os
import time

from projekti import dan as D, podaci as P, serija as S
from ui import prognozastr
from ui.html import esc
from ui.zakljucci import mnozina, od100

N = "\u00a0"
NISTA = D.NISTA                     # a smaller change reads 0,0 %
KASNI_D = 2                         # the first screen says nothing of a day that ended longer ago
CEKA_S = 21 * 3600                  # after the end of a day: by then the last try for its prices is over (run_sched.py, projekti_serija)
PRATI, SLABO = 60, 30               # so many of 100 parts with Bitcoin and it "follows" it, under so many only "loosely"
RASPON = .03                        # the picture shows at least so much on both sides of zero: a quiet day looks quiet
PLOT, TOCKA, RAZMAK, IME = 288, 4.5, 11, 72     # px: the plot of the narrowest phone, a dot's radius, the least distance of two centres, half a name
RUB = 25                            # percent: nearer to an edge a name goes inwards from its dot

# a triple is for up, down and hardly moved (the others: up, down and split), a pair for up and down
TX = {
    "hr": dict(
        naslov="Cijelo tržište ili samo ovaj coin?", jucer="jučer", coina=("velikog coina", "velika coina", "velikih coina"),
        cijena=("Cijena je {kad} porasla {x}", "Cijena je {kad} pala {x}", "Cijena se {kad} gotovo nije pomaknula"),
        btc=("Bitcoin je porastao {x}", "Bitcoin je pao {x}", "Bitcoin se gotovo nije pomaknuo"), btc_isto=("Bitcoin {x}", "Bitcoin {x}"),
        btc_taj=("Bitcoin je istog dana porastao {x}", "Bitcoin je istog dana pao {x}", "Bitcoin se istog dana gotovo nije pomaknuo"),
        kao=("Da je išla za Bitcoinom kao zadnjih mjeseci, porasla bi oko {x}.", "Da je išla za Bitcoinom kao zadnjih mjeseci, pala bi oko {x}.",
             "Da je išla za Bitcoinom kao zadnjih mjeseci, gotovo se ne bi pomaknula."),
        s_kim=dict(cijelo="cijelim tržištem", ostali="većinom velikih coina", btc="Bitcoinom"), koliko=("jače", "slabije"),
        vecina=("Većina velikih coina istog je dana porasla.", "Većina velikih coina istog je dana pala.",
                "Ostali veliki coini istog su dana bili podijeljeni: neki su porasli, neki pali."),
        ni_vecina=("Ni većina velikih coina nije porasla toliko.", "Ni većina velikih coina nije pala toliko."),
        obican="{cijena}, a {btc}. {vecina} Za ovaj coin takav dan nije neobičan.", trziste="{cijena}, zajedno s {s_kim}. {kao}",
        oboje="{cijena}, zajedno s {s_kim}, ali {koliko} nego inače. {kao}", drugi="{cijena}, slično kao i većina velikih coina. {btc_taj}.",
        podijeljeni="{cijena}, a {btc}. {ni_vecina}",
        premalo="{cijena}, a {btc}. {vecina} Ovu cijenu pratimo tek od {od}, a to je premalo dana da bismo rekli ide li inače za Bitcoinom.",
        rupa="{cijena}, a {btc}. {vecina} Zasad ne možemo reći ide li ova cijena inače za Bitcoinom.",
        sam="Cijena je {kad} išla svojim putem: {ona}, a {btc}. {vecina} {jos}", ona=("porasla je {x}", "pala je {x}", "gotovo se nije pomaknula"), samo="samo ",
        jos=("Kroz {r} cijena se nijednom nije toliko odvojila od Bitcoina.", "Kroz {r} cijena se toliko odvojila od Bitcoina još {k} {puta}."),
        inace=("Inače uglavnom ide za Bitcoinom.", "Inače samo dijelom ide za Bitcoinom.", "Inače slabo ide za Bitcoinom."),
        udio="Od 100 dijelova njezina kretanja kroz {r} {u} {ide} zajedno s Bitcoinom.",
        tocke="Svaka točka je jedan veliki coin: lijevo su oni koji su tog dana pali, desno oni koji su porasli.",
        red=dict(s="Da je išla za Bitcoinom kao zadnjih mjeseci", svoje="Razlika: samo {ime}", jos="Dana s barem tolikom razlikom", srednji="Srednji od {n} {coina}"),
        pod=dict(inace="inače oko {x}", od="{k} od {n}", pola="pola bolje, pola lošije"), svi="Svi coini, od najboljeg: {l}.",
        dan="Dan {d} računa se od ponoći do ponoći po svjetskom vremenu (UTC), a zadnji mjeseci su tri mjeseca prije njega. Ovo opisuje što je bilo, a ne "
            "kamo ide cijena.",
        mirno="{Kad} je tržište bilo mirno: Bitcoin {b}, a srednji od {n} {coina} {m}.",
        cijelo=("{Kad} je poraslo cijelo tržište: Bitcoin {b0}, a srednji od {n} {coina} {m0}.", "{Kad} je palo cijelo tržište: Bitcoin {b0}, a srednji od {n} {coina} {m0}."),
        bitcoin=("{Kad} je rastao uglavnom Bitcoin ({b}), a srednji od {n} {coina} samo {m}.", "{Kad} je padao uglavnom Bitcoin ({b}), a srednji od {n} {coina} samo {m}."),
        suprotno=("{Kad} je Bitcoin porastao {b0}, a srednji od {n} {coina} pao je {m0}.", "{Kad} je Bitcoin pao {b0}, a srednji od {n} {coina} porastao je {m0}."),
        ostali=("{Kad} su porasli uglavnom drugi coini: srednji od {n} {coina} {m}, a Bitcoin {b}.",
                "{Kad} su pali uglavnom drugi coini: srednji od {n} {coina} {m}, a Bitcoin {b}."),
        cesto=("To se od {od} dogodilo {k} od {v} puta kad je Bitcoin porastao 5\u00a0% ili više.", "To se od {od} dogodilo {k} od {v} puta kad je Bitcoin pao 5\u00a0% ili više."),
        rijec=dict(obican="običan dan", trziste="s {s_kim}", oboje="s {s_kim}, {koliko}", drugi="kao i drugi", podijeljeni="drukčije od Bitcoina", sam="svojim putem"),
        rijec_s=dict(cijelo="tržištem", ostali="drugima", btc="Bitcoinom")),
    "en": dict(
        naslov="The whole market or only this coin?", jucer="yesterday", coina=("big coins",) * 3,
        cijena=("{Kad} the price rose {x}", "{Kad} the price fell {x}", "{Kad} the price hardly moved"),
        btc=("Bitcoin rose {x}", "Bitcoin fell {x}", "Bitcoin hardly moved"), btc_isto=("Bitcoin rose {x}", "Bitcoin fell {x}"),
        btc_taj=("Bitcoin rose {x} that day", "Bitcoin fell {x} that day", "Bitcoin hardly moved that day"),
        kao=("Had it followed Bitcoin as in recent months, it would have risen about {x}.", "Had it followed Bitcoin as in recent months, it would have fallen about {x}.",
             "Had it followed Bitcoin as in recent months, it would hardly have moved."),
        s_kim=dict(cijelo="the whole market", ostali="most of the big coins", btc="Bitcoin"), koliko=("more", "less"),
        vecina=("Most of the big coins rose that day.", "Most of the big coins fell that day.", "The other big coins were split that day: some rose, some fell."),
        ni_vecina=("Most of the big coins did not rise that much either.", "Most of the big coins did not fall that much either."),
        obican="{cijena} and {btc}. {vecina} Such a day is not unusual for this coin.", trziste="{cijena}, together with {s_kim}. {kao}",
        oboje="{cijena}, together with {s_kim} but {koliko} than usual. {kao}", drugi="{cijena}, much like most of the big coins. {btc_taj}.",
        podijeljeni="{cijena} and {btc}. {ni_vecina}",
        premalo="{cijena} and {btc}. {vecina} We have followed this price only since {od}: too few days to say whether it usually follows Bitcoin.",
        rupa="{cijena} and {btc}. {vecina} For now we cannot say whether this price usually follows Bitcoin.",
        sam="{Kad} the price went its own way: {ona} while {btc}. {vecina} {jos}", ona=("it rose {x}", "it fell {x}", "it hardly moved"), samo="only ",
        jos=("Over {r} the price never moved this far away from Bitcoin.", "Over {r} the price moved this far away from Bitcoin on {k} other {puta}."),
        inace=("It usually follows Bitcoin.", "It usually follows Bitcoin only in part.", "It usually follows Bitcoin only loosely."),
        udio="Of 100 parts of its movement over {r}, {u} {ide} together with Bitcoin.",
        tocke="Each dot is one big coin: on the left those that fell that day, on the right those that rose.",
        red=dict(s="Had it followed Bitcoin as in recent months", svoje="The difference: {ime} alone", jos="Days with at least such a difference",
                 srednji="The middle one of {n} {coina}"),
        pod=dict(inace="usually about {x}", od="{k} of {n}", pola="half better, half worse"), svi="All coins, from the best: {l}.",
        dan="The day {d} runs from midnight to midnight, world time (UTC); the recent months are the three before it. This describes what happened, not where "
            "the price goes.",
        mirno="{Kad} the market was quiet: Bitcoin {b}, the middle one of {n} {coina} {m}.",
        cijelo=("{Kad} the whole market rose: Bitcoin {b0}, the middle one of {n} {coina} {m0}.", "{Kad} the whole market fell: Bitcoin {b0}, the middle one of {n} {coina} {m0}."),
        bitcoin=("{Kad} it was mostly Bitcoin that rose ({b}), the middle one of {n} {coina} only {m}.",
                 "{Kad} it was mostly Bitcoin that fell ({b}), the middle one of {n} {coina} only {m}."),
        suprotno=("{Kad} Bitcoin rose {b0} while the middle one of {n} {coina} fell {m0}.", "{Kad} Bitcoin fell {b0} while the middle one of {n} {coina} rose {m0}."),
        ostali=("{Kad} it was mostly the other coins that rose: the middle one of {n} {coina} {m}, Bitcoin {b}.",
                "{Kad} it was mostly the other coins that fell: the middle one of {n} {coina} {m}, Bitcoin {b}."),
        cesto=("Since {od} that happened {k} of the {v} times Bitcoin rose 5% or more.", "Since {od} that happened {k} of the {v} times Bitcoin fell 5% or more."),
        rijec=dict(obican="usual day", trziste="with {s_kim}", oboje="with {s_kim}, {koliko}", drugi="like the others", podijeljeni="unlike Bitcoin", sam="its own way"),
        rijec_s=dict(cijelo="the market", ostali="the others", btc="Bitcoin")),
}
_K = {"v": (None, None)}             # (the state of the file and the day, the table counted from it)


def _racun(now):
    """projekti/dan.racun of all stored prices, counted once until the file changes or a day ends: one table serves every page."""
    p, stanje = P.db_path(), [S._dan(now)]
    for f in (p, p + "-wal"):
        try:
            x = os.stat(f)
            stanje.append((f, x.st_mtime_ns, x.st_size))
        except OSError:
            pass
    if _K["v"][0] != stanje:
        T = D.racun(S.cijene(now))
        if not T:                                      # not kept: the file may only be locked for a moment
            return T
        _K["v"] = stanje, T
    return _K["v"][1]


# ---------- numbers and days ------------------------------------------------------------------------------------------------

def _smjer(x):
    """The place of its words in a triple."""
    return 2 if abs(x) < NISTA else int(x < 0)


def _p(x, lang):
    """The size of a change, always with one decimal: "12,4 %" / "12.4%"."""
    s = f"{abs(100 * x):,.1f}"
    return s.translate(str.maketrans(",.", ".,")) + N + "%" if lang == "hr" else s + "%"


def _z(x, lang):
    return ("" if abs(x) < NISTA else "+" if x > 0 else "−") + _p(x, lang)


def _kad(dan, now, lang):
    """{"kad", "Kad"}: the day inside a sentence and as its first words; now=None: the day before is meant, whenever it is written."""
    from ui.projektistr import datum
    t = TX[lang]["jucer"]
    if now is not None and (dt.date.fromisoformat(P.dan_zg(now)) - dt.date.fromisoformat(dan)).days != 1:
        t = datum(dan, lang) if lang == "hr" else f"on {datum(dan, lang)}"
    return {"kad": t, "Kad": t[:1].upper() + t[1:]}


# ---------- the sentences ---------------------------------------------------------------------------------------------------

def vrsta_dana(x):
    """The kind of a coin's day as every text names it: near the others on a day they were split says only that it did not follow Bitcoin."""
    return "podijeljeni" if x["vrsta"] == "drugi" and not x["vecina"] else x["vrsta"]


def _s_kim(x, t, rijeci):
    """{"s_kim", "koliko"}: with whom it went, in the words t[rijeci], and whether more or less than it does with Bitcoin."""
    k = "cijelo" if x["market"] == "cijelo" else "ostali" if x["vrsta"] == "oboje" and x["market"] != "bitcoin" else "btc"
    return {"s_kim": t[rijeci][k], "koliko": t["koliko"][x["s"] is not None and x["s"] * x["px"] > 0 and abs(x["px"]) < abs(x["s"])]}


def recenica(x, now, od, lang):
    """The conclusion of one coin in words. x = projekti/dan.coin(), od = the first day we have of it."""
    from ui.projektistr import datum
    t, kad, px, b, vrsta = TX[lang], _kad(x["dan"], now, lang), x["px"], x["btc"], vrsta_dana(x)
    f = lambda k, v, samo="": t[k][_smjer(v)].format(x=samo + _p(v, lang), **kad)   # noqa: E731
    isto = px * b > 0 and min(abs(px), abs(b)) >= NISTA             # both up or both down: its own way then needs an "only" at the smaller of the two
    samo = [t["samo"] if isto and vrsta == "sam" and abs(v) == min(abs(px), abs(b)) else "" for v in (px, b)]
    d = {**kad, **_s_kim(x, t, "s_kim"), "cijena": f("cijena", px), "ona": f("ona", px, samo[0]), "btc": f("btc_isto" if isto else "btc", b, samo[1]),
         "btc_taj": f("btc_taj", b), "vecina": t["vecina"][_smjer(x["vecina"])], "ni_vecina": t["ni_vecina"][int(b < 0)], "od": datum(od, lang)}
    if vrsta != "premalo":
        k = x["jos"]
        puta = mnozina(k, "put", "puta", "puta") if lang == "hr" else "day" if k == 1 else "days"
        d.update(kao=f("kao", x["s"]), jos=t["jos"][k > 0].format(r=prognozastr._povijest(x["dana"], lang), k=k, puta=puta))
    elif (dt.date.fromisoformat(x["dan"]) - dt.date.fromisoformat(od)).days > 2 * D.NAJMANJE:
        vrsta = "rupa"                                              # old enough, but too many of the last days are missing
    return t[vrsta].format(**d)


def _godina(x, lang):
    """How much of its movement goes with Bitcoin, the conclusion before the number."""
    if x["udio"] is None:
        return ""
    t, u = TX[lang], od100(x["udio"])
    ide = mnozina(u, "ide", "idu", "ide") if lang == "hr" else "goes" if u == 1 else "go"
    return t["inace"][0 if u >= PRATI else 2 if u < SLABO else 1] + " " + t["udio"].format(r=prognozastr._povijest(x["dana"], lang), u=u, ide=ide)


def _srednji(x, lang):
    t = TX[lang]
    return t["red"]["srednji"].format(n=x["n"], coina=mnozina(x["n"], *t["coina"]))


# ---------- the picture -----------------------------------------------------------------------------------------------------

def _mjesta(svi, na_vrhu, raspon=RASPON, r=TOCKA):
    """({id: (percent of the width, px of its centre above the axis)}, the scale, (lowest, highest) change): every coin at its change, as low as the others leave
    room. Bitcoin is the first and so on the axis, those with a name the last and on top of their neighbours: one name fits below, the other above. r: the radius."""
    lo, hi = min(*svi.values(), -raspon), max(*svi.values(), raspon)
    m, sredina, razmak, out = lambda v: 4 + 92 * (v - lo) / (hi - lo), sorted(svi.values())[len(svi) // 2], RAZMAK + 2 * (r - TOCKA), {}
    for i in sorted(svi, key=lambda i: (i in na_vrhu, i != D.BTC, abs(svi[i] - sredina), i)):
        x, y, zauzeto = m(svi[i]), r + 3, []
        for a, b in out.values():
            d = abs(x - a) * PLOT / 100
            if d < razmak:
                q = math.sqrt(razmak ** 2 - d * d)
                zauzeto.append((b - q, b + q))
        for od, do in sorted(zauzeto):
            y = max(y, do) if i in na_vrhu or od < y else y
        out[i] = x, y
    return out, m, (lo, hi)


def slika(x, lang, id=None):
    """Every big coin of that day as a dot on one line of percent, Bitcoin and the coin `id` with their names. Its places are percents of the width and its
    sizes pixels, so it needs neither a script nor a style and its letters stay as large as those of the page. x = coin() or trziste() of projekti/dan.py."""
    svi, imena = x["svi"], prognozastr._imena(lang)
    mjesta, m, (lo, hi) = _mjesta(svi, (id,))
    dno, opis = max(b for _a, b in mjesta.values()) + TOCKA + 2, [f"Bitcoin {_z(x['btc'], lang)}", f"{_srednji(x, lang)} {_z(x['srednji'], lang)}"]
    sidro = lambda a: "start" if a < RUB else "end" if a > 100 - RUB else "middle"   # noqa: E731
    if id in svi:                                      # its name stands above every dot it could cover
        x0 = mjesta[id][0]
        lijevo, desno = {"start": (0, 2), "middle": (1, 1), "end": (2, 0)}[sidro(x0)]
        ime = max(b for a, b in mjesta.values() if -lijevo * IME - 9 < (a - x0) * PLOT / 100 < desno * IME + 9) + TOCKA + 8
        dno = max(dno, ime + 13)                       # px from the top to the axis; heights are counted from the axis up

    def tekst(a, y, s, ime=True):
        stil = 'font-size=14 font-weight=600 fill="var(--fg)" stroke="var(--bg)" stroke-width=4 style="paint-order:stroke"' if ime else 'font-size=13 fill="var(--mut)"'
        return f'<text x="{a:.1f}%" y="{dno - y:.0f}" text-anchor={sidro(a) if ime else "middle"} {stil}>{esc(s)}</text>'

    def crta(a, y1, y2, boja):
        return f'<line x1="{a:.1f}%" x2="{a:.1f}%" y1="{dno - y1:.0f}" y2="{dno - y2:.0f}" stroke="var(--{boja})" />'

    def tocka(i, boja=""):
        a, y = mjesta[i]
        return f'<circle cx="{a:.1f}%" cy="{dno - y:.1f}" r={TOCKA + bool(boja)}{boja}><title>{esc(imena.get(i, i))} {_z(svi[i], lang)}</title></circle>'
    out = f'<line x1=0 x2="100%" y1="{dno:.0f}" y2="{dno:.0f}" stroke="var(--line2)" />' + crta(m(0), dno - 2, -5, "line2")
    bx, by = mjesta[D.BTC]
    korak = next((k for k in (.01, .02, .05, .1, .2, .5, 1, 2, 5) if hi - lo <= 6 * k), 10)
    for v in (korak * n for n in range(math.ceil(lo / korak), math.floor(hi / korak) + 1)):
        if abs(m(v) - bx) > 9:                         # the line to Bitcoin's name goes through this row
            out += tekst(m(v), -18, prognozastr.posto(v, lang) if v else "0", False)
    out += '<g fill="var(--mut)" fill-opacity=.75>' + "".join(tocka(i) for i in svi if i not in (id, D.BTC)) + "</g>"
    out += crta(bx, by, -26, "fg") + tocka(D.BTC, ' fill="var(--fg)"') + tekst(bx, -40, opis[0])
    if id in svi:
        opis.append(f"{imena.get(id, id)} {_z(svi[id], lang)}")
        out += crta(x0, ime - 4, mjesta[id][1], "acc") + tocka(id, ' fill="var(--acc)"') + tekst(x0, ime, opis[-1])
    return f'<svg width="100%" height="{dno + 46:.0f}" role=img aria-label="{esc("; ".join(opis))}" style="display:block;margin:14px 0 6px;overflow:visible">{out}</svg>'


# ---------- the block of a project ------------------------------------------------------------------------------------------

def razlika(x):
    """Its own part of the change: the difference of the two numbers as they are shown, so that they add up."""
    return round(x["px"], 3) - round(x["s"], 3)


def _brojke(x, id, lang):
    """The change, what Bitcoin gives of it and the rest, one under the other so that they add up; then the others."""
    from ui.projektistr import datum
    t, imena, z = TX[lang], prognozastr._imena(lang), lambda v: _z(v, lang)
    red = [(imena[id], z(x["px"]), "")]
    if x["s"] is not None:
        red += [(t["red"]["s"], z(x["s"]), ""), (t["red"]["svoje"].format(ime=imena[id]), z(razlika(x)), t["pod"]["inace"].format(x=_p(x["inace"], lang))),
                (t["red"]["jos"], t["pod"]["od"].format(k=x["jos"], n=x["dana"]), "")]
    red += [("Bitcoin", z(x["btc"]), ""), (_srednji(x, lang), z(x["srednji"]), t["pod"]["pola"])]
    svi = ", ".join(f"{imena.get(i, i)} {z(v)}".replace(" ", N) for i, v in sorted(x["svi"].items(), key=lambda v: -v[1]))
    return ("<ul>" + "".join(f"<li class=dv><span>{esc(a)}</span><span>{esc(b)}{f'<span class=m>{esc(m)}</span>' if m else ''}</span></li>" for a, b, m in red) + "</ul>"
            + f"<p class=m>{esc(t['svi'].format(l=svi))}</p><p class=m>{esc(t['dan'].format(d=datum(x['dan'], lang)))}</p>")


def blok(c, t, lang):
    """The section of one project; "" without a finished day to speak of. It stands only under the block of the price (c["s"]), whose credit and day at the foot
    of the page are also its own."""
    from ui.projektistr import _blok, _zatvoreno
    id, now = c["k"]["id"], c["now"]
    x = c["s"] and D.coin(_racun(now), id)
    if not x or x["dan"] < S._dan(now - (P.KRAJ_D + 1) * P.D):
        return ""
    p = lambda s, cls="": f"<p{cls}>{esc(s)}</p>" if s else ""   # noqa: E731
    return _blok(TX[lang]["naslov"], p(recenica(x, now, c["s"]["od"], lang)) + slika(x, lang, id) + p(TX[lang]["tocke"], " class=m") + p(_godina(x, lang))
                 + _zatvoreno(t["brojke"], _brojke(x, id, lang)))


# ---------- ready, on no page yet -------------------------------------------------------------------------------------------

def _svjez(x, now):
    return x and x["vrsta"] and (dt.date.fromisoformat(P.dan_zg(now)) - dt.date.fromisoformat(x["dan"])).days <= KASNI_D


def redak_danas(lang, now=None):
    """What the market did on the last finished day: all of it, mostly Bitcoin, mostly the others, or nothing. "" when that day is too long ago."""
    from ui.projektistr import datum
    now = now or time.time()
    x = D.trziste(_racun(now))
    if not _svjez(x, now):
        return ""
    t, b, m, kad, vrsta = TX[lang], x["btc"], x["srednji"], _kad(x["dan"], now, lang)["Kad"], x["vrsta"]
    s = t["suprotno" if vrsta == "bitcoin" and b * m < 0 and abs(m) >= NISTA else vrsta]
    s = s if vrsta == "mirno" else s[int((m if vrsta == "ostali" else b) < 0)]
    s = s.format(Kad=kad, n=x["n"], coina=mnozina(x["n"], *t["coina"]), b=_z(b, lang), m=_z(m, lang), b0=_p(b, lang), m0=_p(m, lang))
    if vrsta == "bitcoin" and x["velikih"]:
        s += " " + t["cesto"][int(b < 0)].format(od=datum(x["od"], lang), k=x["samo_btc"], v=x["velikih"])
    return s


def _svi(now):
    """[(card, projekti/dan.coin())] of the projects whose last day is the last one of the market."""
    T = _racun(now)
    x = D.trziste(T)
    svi = [(k, D.coin(T, k["id"])) for k in P.kartoni()] if _svjez(x, now) else []
    return [(k, c) for k, c in svi if c and c["dan"] == x["dan"]]


def rijec(x, lang):
    """The kind of a coin's day in a few words, "" while too few days are known."""
    t = TX[lang]
    return "" if x["vrsta"] == "premalo" else t["rijec"][vrsta_dana(x)].format(**_s_kim(x, t, "rijec_s"))


def rijeci_top30(now=None):
    return {k["cg"]: {j: rijec(x, j) for j in TX} for k, x in _svi(now or time.time()) if x["vrsta"] != "premalo"}


def opisi(now=None):
    """What the ledger takes, a row a project for its upisi(con, **row): the sentence of the last finished day in the words of the morning after it,
    whenever it is asked for. A row there never changes, so there is none while a coin that had its price the day before still waits for the one of that day."""
    now, svi = now or time.time(), _svi(now or time.time())
    if not svi:
        return []
    dan, nizovi = dt.datetime.fromisoformat(svi[0][1]["dan"] + "T00:00:00+00:00"), S.cijene(now)
    kad, prije = int(dan.timestamp()) + P.D, (dan - dt.timedelta(days=1)).date().isoformat()
    if now < kad + CEKA_S and any(n[-1][0] == prije for n in nizovi.values()):
        return []
    return [{"vrsta": "opis", "coin": k["id"], "kad": kad, "v": str(D.PRAVILO), "vidljivo": 1, **{j: recenica(x, None, nizovi[k["id"]][0][0], j) for j in TX}}
            for k, x in svi]
