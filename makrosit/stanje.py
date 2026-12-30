"""The one sentence about the market (28.12.2026., vlasnik: "da je makro naš fokus i veliki coinovi"): what the new first screen says before any number. No
other place may say it in words of its own. Pure: numbers in, words out, both languages; no clock, no database, no network.

    stanje(r, T, jucer, sat, imena, put)    {"kod", "smjer", "velicina", "neobicni", "hr": (sentence, line under it), "en": the same}, None when there is
                                            nothing to say
    gotov(T, dan, imena)                    the same of the finished day `dan` alone, for the screen that shows only that day (Coini)
    tiho(put)                               did Bitcoin's price stay near all the way, without a sudden move

    r       Bitcoin's change in the last 24 hours; None when its price is missing or too old: then there is no sentence at all
    T       projekti/dan.racun(), the finished UTC days of Bitcoin and of the big coins; T["put"], when it is known: the way of Bitcoin's price inside yesterday,
            (from, to, was it sudden, the lowest, the highest price)
    jucer   the date of yesterday where the reader is; sat: hours since the last UTC midnight; imena: {lang: {id: name}}
    put     (from, to, was it sudden): the largest move of Bitcoin's price inside those 24 hours (makrosit/btcminuta: its sudden move, else the way from the
            price 24 hours ago to the farthest one). None: not known, then only the change counts

The rule, written down on 28.12.2026. before its sentences were read on real days; what two reviews of a year of them found is in 5 to 9 (29.12.):
  1  The size of a move is its place among the sizes of the finished days of a year before it: under half of them 0, from half on 1, from 9 of 10 on 2, from
     49 of 50 on 3.
  2  Two things are known: the last 24 hours of Bitcoin, and the last finished day of the whole market (projekti/dan.trziste), which counts only while it is
     yesterday. A calm day of the market has the size 0, one that was calm only by its closes that of the way inside it, any other the larger one of Bitcoin's
     and of the middle coin's; the last two at least 1.
  3  The larger one is told. Of two alike the one most of the last 24 hours belong to: yesterday until noon (UTC), then the last 24 hours. A change larger than on every day of
     that year is not called one that comes a few times a year (29.12.).
  4  Yesterday is told by who moved: the whole market, mostly Bitcoin, mostly the others. The last 24 hours are told of Bitcoin alone: what the others did in
     them we do not know.
  5  "Mostly Bitcoin" is not said when most of the others went the other way: then both ways are told.
  6  A calm word needs a calm way, of the last 24 hours and of yesterday alike. "A little" is said only while no number it stands on reaches DALEKO; "calm"
     only while the price did not go so far on its way either, and made no sudden move. A price that did, and is back near where it was (a change of the size
     0, or of a BLIZU-th part of the move), is told by that move, with the size of that move. A finished day with such a way ended near its own beginning,
     which need not be that of the move (on 7 of 15 days half of the move or more was left): it is told without a direction, by its lowest and its highest
     price and its change.
  7  Both 0: a calm day. When it was an unusual one for some of the coins (projekti/dan.coin, its own way), it says so: for the one by its name, for more by
     their number. "Unusual for it" is what we measure, not "the farthest": on a third of such days another coin moved more, as it often does.
  8  Never why, and never what comes next. A sentence has at most NAJVISE letters; the line under it holds the numbers it stands on.
  9  A finished day alone (29.12.) is told in the words of 4 and 6, from the same T: two screens never tell one day in two ways."""
from makrosit.tumac import pct, price
from projekti import dan as D
from ui.zakljucci import mnozina

GRANICE = (.5, .9, .98)
NAJVISE = 60
PODNE = 12
DALEKO, BLIZU = .03, 5
N = "\u00a0"

# a pair is for up and down; {kako} is a word of "kako" by the size of the move
TX = {
    "hr": dict(
        kako=("blago ", "", "naglo "), cijelo=("Jučer je {kako}poraslo cijelo tržište.", "Jučer je {kako}palo cijelo tržište."),
        bitcoin=("Jučer je rastao uglavnom Bitcoin.", "Jučer je padao uglavnom Bitcoin."), ostali=("Jučer su porasli uglavnom drugi coini.", "Jučer su pali uglavnom drugi coini."),
        suprotno=("Jučer je Bitcoin rastao, a drugi coini padali.", "Jučer je Bitcoin padao, a drugi coini rasli."),
        miran="Miran dan. Nema se što objašnjavati.", neobican="Miran dan, ali neobičan za {tko}.",
        sada={0: ("Bitcoin zadnja 24 sata miruje.",) * 2, 1: ("Bitcoin je u zadnja 24 sata {kako}porastao.", "Bitcoin je u zadnja 24 sata {kako}pao."),
              2: ("Bitcoin je porastao jače nego u 9 od 10 dana.", "Bitcoin je pao jače nego u 9 od 10 dana."),
              3: ("Nagli rast Bitcoina kakav dođe nekoliko puta godišnje.", "Nagli pad Bitcoina kakav dođe nekoliko puta godišnje."),
              4: ("Bitcoin nije ovako porastao u zadnjih {n} dana.", "Bitcoin nije ovako pao u zadnjih {n} dana.")},
        natrag=("Bitcoin je {kako}porastao, ali je blizu jučerašnje cijene.", "Bitcoin je {kako}pao, ali je blizu jučerašnje cijene."),
        coina=("velikog coina", "velika coina", "velikih coina"), svi="Bitcoin {b}, srednji od {n} {coina} {m}.", jucer="Jučer: ", za=("coin", "coina", "coina"),
        nemiran="Bitcoin se jučer dosta micao, a završio blizu početka.", izmedu="Bio je između {a} i {b}, a na kraju dana {x}.",
        jos=" i još {k}", neobicni="{c}{jos}, a Bitcoin {b}.", pomak=("Porastao je {x}, od {a} do {b}.", "Pao je {x}, od {a} do {b}."),
        toliko="Toliko ili više pomaknuo se u {k} od zadnjih {n} dana.", nijednom="Prije toga najveći je pomak u jednom danu bio {x}.",
        gotov=dict(miran="Jučer je bio miran dan.", neobican="Jučer je bio miran dan, ali neobičan za {tko}.", jucer="")),
    "en": dict(
        kako=(" a little", "", " sharply"), cijelo=("The whole market rose{kako} yesterday.", "The whole market fell{kako} yesterday."),
        bitcoin=("Yesterday it was mostly Bitcoin that rose.", "Yesterday it was mostly Bitcoin that fell."),
        ostali=("Yesterday it was mostly the other coins that rose.", "Yesterday it was mostly the other coins that fell."),
        suprotno=("Yesterday Bitcoin rose while the other coins fell.", "Yesterday Bitcoin fell while the other coins rose."),
        miran="A quiet day. Nothing to explain.", neobican="A quiet day, but unusual for {tko}.",
        sada={0: ("Bitcoin has been calm for the last 24 hours.",) * 2, 1: ("Bitcoin rose{kako} in the last 24 hours.", "Bitcoin fell{kako} in the last 24 hours."),
              2: ("Bitcoin rose more than on 9 of 10 days.", "Bitcoin fell more than on 9 of 10 days."),
              3: ("A sudden rise of Bitcoin, seen a few times a year.", "A sudden fall of Bitcoin, seen a few times a year."),
              4: ("Bitcoin has not risen like this in the last {n} days.", "Bitcoin has not fallen like this in the last {n} days.")},
        natrag=("Bitcoin rose{kako}, yet it is near yesterday's price.", "Bitcoin fell{kako}, yet it is near yesterday's price."),
        coina=("big coins",) * 3, svi="Bitcoin {b}, the middle one of {n} {coina} {m}.", jucer="Yesterday: ", za=("coin", "coins", "coins"),
        nemiran="Bitcoin swung yesterday but ended near its start.", izmedu="It was between {a} and {b}, and {x} at the end of the day.",
        jos=" and {k} more", neobicni="{c}{jos}; Bitcoin {b}.", pomak=("It rose {x}, from {a} to {b}.", "It fell {x}, from {a} to {b}."),
        toliko="It moved this much or more on {k} of the last {n} days.", nijednom="Before that, its largest move in one day was {x}.",
        gotov=dict(miran="Yesterday was a quiet day.", neobican="Yesterday was quiet, but unusual for {tko}.", jucer="")),
}


def velicina(x, prije):
    """The size of a move, 0 to 3, among the sizes of the days before it; None when too few of them are known."""
    if len(prije) < D.NAJMANJE:
        return None
    return sum(sum(v < abs(x) for v in prije) >= g * len(prije) for g in GRANICE)


def tiho(put):
    return not put or not put[2] and abs(put[1] / put[0] - 1) < DALEKO


def _p(x, lang):
    return pct(x, lang).replace("-", "−").replace(" ", N).lstrip("+" if abs(x) < D.NISTA else "")


def stanje(r, T, jucer=None, sat=0, imena=None, put=None, rijeci=None):
    if r is None or not T:
        return None
    put, jucer_put = put or (1, 1 + r, False), T.get("put")
    pomak, btc, x, dan, natrag, neobicni = put[1] / put[0] - 1, D._velicine(T["r"][D.BTC], len(T["dani"])), D.trziste(T), 0, False, []
    sada = velicina(r, btc)
    if sada is None:
        return None
    if not tiho(put):
        natrag = abs(r) < DALEKO and (not sada or BLIZU * abs(r) <= abs(pomak))
        sada = max(1, velicina(pomak, btc) if natrag else sada)
    if not x or x["dan"] != jucer or x["vrsta"] is None:
        x = None                                       # the prices of yesterday have not come yet: nothing is known of the others
    else:
        i, miran = T["dani"].index(x["dan"]), x["vrsta"] == "mirno"
        if miran and tiho(jucer_put):
            neobicni = sorted((k for k in T["s"] if (D.coin(T, k, i) or {}).get("vrsta") == "sam"), key=lambda k: -abs(x["svi"][k] - x["srednji"]))
        else:
            pomaci = [(jucer_put[1] / jucer_put[0] - 1, T["r"][D.BTC])] if miran else [(x["btc"], T["r"][D.BTC]), (x["srednji"], T["m"])]
            dan = max(1, *(velicina(v, D._velicine(red, i)) or 0 for v, red in pomaci))
    if dan and (dan > sada or dan == sada and sat < PODNE):
        kod, s, glasno = x["vrsta"], x["srednji"] if x["vrsta"] == "ostali" else x["btc"], not tiho(jucer_put) or max(abs(x["btc"]), abs(x["srednji"])) >= DALEKO
        if kod == "mirno":
            kod, s = "nemiran", 0
        elif kod == "bitcoin" and D._vecina(x["svi"], None) * s < 0:
            kod = "suprotno"
    elif sada or not x:
        kod, s, glasno = ("natrag", pomak, True) if natrag else ("sada", r, not tiho(put))
    else:
        kod, s, glasno = "neobican" if neobicni else "miran", 0, False
    v, n, vise = max(dan, sada), len(neobicni), sum(q >= abs(r) for q in btc)
    out = {"kod": kod, "smjer": (s > 0) - (s < 0), "velicina": v, "neobicni": neobicni}
    kako = 1 + put[2] if kod == "natrag" else max(v - 1, int(glasno))
    for lang, t in TX.items():
        t = {**t, **t.get(rijeci, {})}
        ime = lambda k: (imena or {}).get(lang, {}).get(k, k)   # noqa: E731
        k, coini = t[kod][v if vise else 4] if kod == "sada" else t[kod], [f"{ime(i)} {_p(x['svi'][i], lang)}" for i in neobicni[:2]]
        tko = ime(neobicni[0]) if n == 1 else f"{n} {mnozina(n, *t['za'])}"
        tko = tko[:-1] + "u" if n == 1 and lang == "hr" and tko.endswith("a") else tko           # neobičan za Solanu
        recenica = (k if isinstance(k, str) else k[s < 0]).format(kako=t["kako"][kako], tko=tko, n=len(btc))
        if kod == "sada":
            red = t["toliko" if vise else "nijednom"].format(k=vise, n=len(btc), x=pct(max(btc), lang, signed=False).replace(" ", N))
        elif kod == "natrag":
            a, b = (price(q, lang).replace(" ", N) for q in put[:2])
            red = t["pomak"][s < 0].format(x=pct(abs(pomak), lang, signed=False).replace(" ", N), a=a, b=b)
        elif kod == "nemiran":
            red = t["izmedu"].format(x=_p(x["btc"], lang), **{k: price(q, lang).replace(" ", N) for k, q in zip("ab", jucer_put[3:])})
        elif n > 1:
            red = t["jucer"] + t["neobicni"].format(c=", ".join(coini), jos=t["jos"].format(k=n - 2) if n > 2 else "", b=_p(x["btc"], lang))
        else:
            red = "".join(c + ", " for c in coini) + t["svi"].format(b=_p(x["btc"], lang), n=x["n"], coina=mnozina(x["n"], *t["coina"]), m=_p(x["srednji"], lang))
            red = t["jucer"] + red if kod in ("miran", "neobican") else red
        out[lang] = (recenica, red)
    return out


def gotov(T, dan, imena=None):
    x = D.trziste(T)
    return stanje(0, T, dan, imena=imena, rijeci="gotov") if x and x["dan"] == dan and x["vrsta"] is not None else None
