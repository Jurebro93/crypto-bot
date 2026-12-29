"""The 30 largest coins on the public macro page (25.12.2026., vlasnik), drawn from the stored state only
(makrosit/top30.py) and the measured past (top30_povijest.json).

One sentence counted from the table, then one row per coin; a tap opens the coin's facts (_facts). It describes: breadth and
strength are no proof that money moves from one coin to another, and the page does not say so. The rule of the list, the cut
for a strong move and the RSI's settings stay in the code.
"""
import time

from makrosit import signali as S
from makrosit import top30 as T3
from makrosit.tumac import pct, usd
from ui.html import esc
from ui.makro_signali import MONTHS, TX as SX, _ago, _explain, _share, nb

FIRST = 10             # rows before the closed rest
TILT = 0.04            # takers' net share from here on: one side clearly pushed more (52 % or 48 % of the trading)
CLEAR = 0.6            # this share of the coins ahead of Bitcoin (or behind it): "most"; between the two "about half"

TX = {
    "en": dict(
        h2="The 30 largest coins",
        # (over the month, in the last 7 days): 1 most coins ahead of Bitcoin, -1 behind it, 0 about half. 28.12.: one sentence stood for all five with a 0 in them and said that
        # neither side was ahead, on 132 of the last 365 days above counts that showed one
        x={(1, 1): "Most large coins did better than Bitcoin, over the month and in the last 7 days.",
           (-1, -1): "Bitcoin did better than most large coins, over the month and in the last 7 days.",
           (1, -1): "Over the month most large coins did better than Bitcoin, but in the last 7 days Bitcoin did better than most.",
           (-1, 1): "Over the month Bitcoin did better than most large coins, but in the last 7 days most did better than it.",
           (0, 1): "In the last 7 days most large coins did better than Bitcoin, over the month about half of them.",
           (0, -1): "In the last 7 days Bitcoin did better than most large coins, over the month better than about half of them.",
           (1, 0): "Over the month most large coins did better than Bitcoin, in the last 7 days about half of them.",
           (-1, 0): "Over the month Bitcoin did better than most large coins, in the last 7 days better than about half of them.",
           (0, 0): "Neither Bitcoin nor the other large coins are clearly ahead, over the month or in the last 7 days: about half did better than it."},
        counts="Of the {m} coins besides Bitcoin, {s} did better than it in 30 days and {w} in the last 7 days. Of all {n} coins, {u} cost "
               "more than 30 days ago.",
        at="Prices at the end of {d} (UTC). Tap a coin for more.",
        coin="Coin", trend="Trend", vs="vs Bitcoin", buy="Buyers", d="{n} days", up="up", down="down", flat="level",
        new="new sign", none="no fresh data", rest="Show the other {n}",
        aria="{c}: trend {t}, against Bitcoin in 30 days {r}, buyers {b}",
        f_price="Price", f_vs="Against Bitcoin", f_trend="Trend", f_buy="Who starts the trades", f_fund="Borrowed bets",
        f_meme="Memecoins afterwards", f_news="Last official news",
        tr={1: "Up: the average price of the last 50 days is above that of the last 200.",
            -1: "Down: the average price of the last 50 days is below that of the last 200.",
            0: "The average prices of the last 50 and 200 days are the same."},
        tr_no="Too new on Binance to tell.", sign="New sign {a}: {w}.",
        buy_t="Buyers started {b} of the trading on Binance in 7 days{x}.", buy_x=(", so sellers pushed more", "", ", so they pushed more"),
        fund=("Those who bet on a fall pay those who bet on a rise, {v} a day.",
              "Those who bet on a rise pay those who bet on a fall, {v} a day."),
        meme="3 days after its strong {k} the average of the memecoins was higher in {a} of {n} cases; usually it is {b}.",
        kind={"up": "rises", "down": "falls"},
        v={"no": "We found no reliable difference.", "part": "A hint of a difference, but among so many checks one can come up by chance.",
           "yes": "That held in the newer years too, but it can stop at any time.", "few": "Too few cases to say."},
        few="Too few strong moves so far to say.", unknown="Not measured yet.",
        link={"no": "We checked what memecoins did in the 3 days after a strong move of each coin. Where there were enough cases, "
                    "we found no reliable difference.",
              "yes": "We checked what memecoins did in the 3 days after a strong move of each coin. A difference held only for "
                     "{c}. Among so many checks one can come up by chance, and it can stop at any time."},
        nfa="A measurement of the past, not financial advice.",
        exp=(("Trend", "Whether the average price of the last 50 days is above or below that of the last 200. It changes slowly. "
                       "A dot marks a new sign of the last 7 days. Such daily signs are rare: for each of the six coins we checked "
                       "there were too few to say what they meant for memecoins."),
             ("Against Bitcoin", "How much better or worse the coin did than Bitcoin in that time. +5% means it did 5% better. "
                                 "It does not show where money went."),
             ("Buyers", "Every trade has a buyer and a seller. The one who did not want to wait started it. Around 50% means "
                        "neither side pushed more. Only Binance is counted."),
             ("Borrowed bets", "On one large exchange people bet with borrowed money, and one side pays the other a small fee. When neither side is "
                               "stronger, those who bet on a rise pay about 0.03% a day. We show the average of the last day."),
             ("After a strong move", "A strong move is a day much larger than usual for that coin. A difference counts only when "
                                     "it held in the older part of the time and again in the newer one. Large coins often move together, "
                                     "and we can miss a smaller difference."),
             ("Which coins", "The largest by total value, checked once a day. Stablecoins, funds, gold and copies of other coins "
                             "are left out."))),
    "hr": dict(
        h2="30 najvećih coina",
        x={(1, 1): "Većina velikih coina prošla je bolje od Bitcoina, i kroz mjesec i u zadnjih 7 dana.",
           (-1, -1): "Bitcoin je prošao bolje od većine velikih coina, i kroz mjesec i u zadnjih 7 dana.",
           (1, -1): "Kroz mjesec je većina velikih coina prošla bolje od Bitcoina, ali u zadnjih 7 dana Bitcoin je bio bolji od većine.",
           (-1, 1): "Kroz mjesec je Bitcoin prošao bolje od većine velikih coina, ali u zadnjih 7 dana većina je bila bolja od njega.",
           (0, 1): "U zadnjih 7 dana većina velikih coina prošla je bolje od Bitcoina, a kroz mjesec otprilike pola njih.",
           (0, -1): "U zadnjih 7 dana Bitcoin je prošao bolje od većine velikih coina, a kroz mjesec od otprilike pola njih.",
           (1, 0): "Kroz mjesec je većina velikih coina prošla bolje od Bitcoina, a u zadnjih 7 dana otprilike pola njih.",
           (-1, 0): "Kroz mjesec je Bitcoin prošao bolje od većine velikih coina, a u zadnjih 7 dana od otprilike pola njih.",
           (0, 0): "Ni Bitcoin ni ostali veliki coini nisu jasno ispred, ni kroz mjesec ni u zadnjih 7 dana: otprilike pola ih je prošlo bolje od njega."},
        # no number at the end of a sentence: "7 dana 2. Od 24 coina" reads as "second" in Croatian (28.12.)
        counts="Od {m} coina bez Bitcoina bolje od njega prošlo ih je {s} u 30 dana i {w} u zadnjih 7 dana. Od {n} coina {u} ih vrijedi više "
               "nego prije 30 dana.",
        at="Cijene na kraju dana {d} (UTC). Dodirni coin za više.",
        coin="Coin", trend="Trend", vs="prema BTC-u", buy="Kupci", d="{n} dana", up="gore", down="dolje", flat="jednako",
        new="novi znak", none="nema svježih podataka", rest="Prikaži ostalih {n}",
        aria="{c}: trend {t}, prema Bitcoinu u 30 dana {r}, kupci {b}",
        f_price="Cijena", f_vs="Prema Bitcoinu", f_trend="Trend", f_buy="Tko pokreće trgovanje", f_fund="Oklade posuđenim novcem",
        f_meme="Meme coini nakon toga", f_news="Zadnja službena vijest",
        tr={1: "Gore: prosječna cijena zadnjih 50 dana iznad je prosjeka zadnjih 200.",
            -1: "Dolje: prosječna cijena zadnjih 50 dana ispod je prosjeka zadnjih 200.",
            0: "Prosječne cijene zadnjih 50 i 200 dana su jednake."},
        tr_no="Prekratko je na Binanceu da bi se vidjelo.", sign="Novi znak {a}: {w}.",
        buy_t="Kupci su u 7 dana pokrenuli {b} trgovanja na Binanceu{x}.", buy_x=(", dakle više su gurali prodavači", "", ", dakle više su gurali oni"),
        fund=("Oni koji se klade na pad plaćaju onima koji se klade na rast, {v} na dan.",
              "Oni koji se klade na rast plaćaju onima koji se klade na pad, {v} na dan."),
        meme="3 dana nakon njegovih jakih {k} prosjek meme coina bio je viši u {a} slučajeva (ukupno {n}), a inače je u {b}.",
        kind={"up": "rastova", "down": "padova"},
        v={"no": "Pouzdanu razliku nismo našli.", "part": "Naznaka razlike, ali među toliko provjera jedna može ispasti i slučajno.",
           "yes": "To je vrijedilo i u novijim godinama, ali može prestati u svakom trenutku.",
           "few": "Premalo slučajeva da bi se išta reklo."},
        few="Dosad je bilo premalo jakih pomaka da bi se išta reklo.", unknown="Još nije izmjereno.",
        link={"no": "Provjerili smo što su meme coini radili u 3 dana nakon jakog pomaka svakog coina. Gdje je bilo dovoljno "
                    "slučajeva, pouzdanu razliku nismo našli.",
              "yes": "Provjerili smo što su meme coini radili u 3 dana nakon jakog pomaka svakog coina. Razlika je vrijedila samo "
                     "za {c}. Među toliko provjera jedna može ispasti i slučajno, a može i prestati u svakom trenutku."},
        nfa="Mjerenje prošlosti, nije financijski savjet.",
        exp=(("Trend", "Je li prosječna cijena zadnjih 50 dana iznad ili ispod prosjeka zadnjih 200. Mijenja se sporo. Točka "
                       "označava novi znak u zadnjih 7 dana. Takvi dnevni znakovi su rijetki: kod svakog od šest coina koje smo "
                       "provjerili bilo ih je premalo da bismo rekli što su značili za meme coine."),
             ("Prema Bitcoinu", "Koliko je coin u tom vremenu prošao bolje ili lošije od Bitcoina. +5 % znači da je prošao 5 % "
                                "bolje. To ne pokazuje kamo je novac otišao."),
             ("Kupci", "Svaka trgovina ima kupca i prodavača. Pokrenuo ju je onaj koji nije htio čekati. Oko 50 % znači da nijedna "
                       "strana nije gurala više. Broji se samo Binance."),
             ("Oklade posuđenim novcem", "Na jednoj velikoj burzi ljudi se klade posuđenim novcem, a jedna strana plaća drugoj malu naknadu. Kad "
                                         "nijedna strana nije jača, oni koji se klade na rast plaćaju oko 0,03 % na dan. Prikazujemo prosjek "
                                         "zadnjeg dana."),
             ("Nakon jakog pomaka", "Jak pomak je dan puno veći od uobičajenog za taj coin. Razlika se broji samo ako je vrijedila "
                                    "u starijem dijelu vremena i opet u novijem. Veliki coini često se kreću zajedno, a manju "
                                    "razliku možemo i propustiti."),
             ("Koji coini", "Najveći po ukupnoj vrijednosti, provjereno jednom na dan. Bez stablecoina, fondova, zlata i kopija "
                            "drugih coina."))),
}


def _pc(x, lang):
    """A signed change, whole numbers from 10 % on; a dash when not known."""
    return "–" if x is None else nb(pct(x, lang, 0 if abs(x) >= 0.0995 else 1))


def _count(st):
    """{"n": coins with a price 30 days ago, "u": of them higher now, "m": coins compared with Bitcoin, "s" / "w": of them ahead of it in 30 / 7 days},
    None without enough rows."""
    own = [c["ch"][1] for c in st["coins"] if "ch" in c and c["ch"][1] is not None]
    rel = [c["rel"][:2] for c in st["coins"] if "rel" in c and None not in c["rel"][:2] and c["s"] != "BTC"]
    if not own or not rel:
        return None
    w, s = (sum(v > 0 for v in xs) for xs in zip(*rel))          # the last 7 and 30 days
    return {"n": len(own), "u": sum(v > 0 for v in own), "m": len(rel), "s": s, "w": w}


def lead(lang, st):
    """The sentence above the table: which coins are stronger, never where money goes. The numbers come after it (counts)."""
    c = _count(st)
    if not c:
        return ""
    return TX[lang]["x"][tuple(1 if v >= CLEAR * c["m"] else -1 if v <= (1 - CLEAR) * c["m"] else 0 for v in (c["s"], c["w"]))]


def counts(lang, st):
    c = _count(st)
    return TX[lang]["counts"].format(**c) if c else ""


def _after(lang, s, hist):
    """What memecoins did after this coin's strong moves."""
    t, cells = TX[lang], hist.get("cells") or {}
    got = [(k, cells.get(f"{s}|{k}")) for k in ("up", "down")]
    if not all(o for _k, o in got):
        return [t["unknown"]]
    if all(o["v"] == "few" for _k, o in got):
        return [t["few"]]
    out = []
    for k, o in got:
        x = t["meme"].format(k=t["kind"][k], a=_share(o["up"], lang), n=o["n"], b=_share(o["upu"], lang)) + " " if o["n"] else ""
        out.append(x + t["v"][o["v"]])
    return out


def _facts(lang, c, now, hist, news=None):
    """[(label, [short lines])] of one coin, shown when its row is opened. news: its last official one (makrosit/vijesti.py)."""
    t = TX[lang]

    def spans(xs):
        return " · ".join(f"{t['d'].format(n=n)}: {_pc(x, lang)}" for n, x in zip(T3.SPANS, xs))
    out = [(t["f_price"], [spans(c["ch"])])]
    if c["s"] != "BTC":
        out.append((t["f_vs"], [spans(c["rel"])]))
    what = SX[lang]["what"]
    out.append((t["f_trend"], [t["tr"].get(c["side"], t["tr_no_cg" if "mc" in c else "tr_no"])]
                + [t["sign"].format(a=_ago(now - ts, SX[lang]), w=what[k]) for k, ts in c["sig"]]))
    if c["net"] is not None:
        b = (1 + c["net"]) / 2
        out.append((t["f_buy"], [t["buy_t"].format(b=_share(b, lang), x=t["buy_x"][_tilt(c["net"])])]))
    if c.get("fund"):
        out.append((t["f_fund"], [t["fund"][c["fund"] > 0].format(v=pct(abs(c["fund"]), lang, 3, signed=False))]))
    out.append((t["f_meme"], _after(lang, c["s"], hist)))
    if news and news.get("tekst"):          # our own sentence, never the title of the source
        out.append((t["f_news"], [f"{news['tekst']} ({_ago(max(0, now - news['ts']), SX[lang])})"]))
    return out


def _tilt(net):
    """0 / 1 / 2: sellers, neither, buyers pushed clearly more."""
    return 1 + (net >= TILT) - (net <= -TILT)


def _row(lang, c, now, hist, news=None, dod=None, proj=None):
    t = TX[lang]
    name = f"<b>{esc(c['s'])}</b><small>{esc(c['name'])}</small>"
    if "none" in c:
        return f"<div class='t3r off'><span class=c>{name}</span><span class=na>{esc(t['none'])}</span></div>"
    word = {1: t["up"], -1: t["down"], 0: t["flat"]}.get(c["side"], "–")
    ico = {1: "↑", -1: "↓", 0: "→"}.get(c["side"], "")
    dot = f"<em title='{esc(t['new'])}'></em>" if any(now - ts < S.AHEAD["1d"] for _k, ts in c["sig"]) else ""
    rel = [None] * 3 if c["s"] == "BTC" else c["rel"]
    cells = "".join(f"<span class='n {('up' if x > 0 else 'dn') if x is not None else 'na'}{'' if i == 1 else ' wd'}'>"
                    f"{esc(_pc(x, lang))}</span>" for i, x in enumerate(rel))
    buy = usd(c["mc"], lang) if "mc" in c else _share((1 + c["net"]) / 2, lang) if c["net"] is not None else "–"     # 28.12.: the coin's value in place of the buyers
    lab = t["aria_cg" if "mc" in c else "aria"].format(c=c["name"], t=word, r=_pc(rel[1], lang), b=buy)
    dl = "".join(f"<dt>{esc(a)}</dt><dd>{'<br>'.join(esc(nb(x)) for x in xs)}</dd>" for a, xs in _facts(lang, c, now, hist, news) + (dod[0] if dod else []))
    veze = ([proj] if proj else []) + ([dod[1]] if dod else [])
    vise = f"<p class=pr-l>{''.join(f'<a href={chr(34)}{esc(h)}{chr(34)}>{esc(n)} →</a>' for h, n in veze)}</p>" if veze else ""
    sid = f' id="t30-{esc(c["id"])}"' if dod else ""
    return (f"<details class=t3d{sid}><summary class=t3r aria-label='{esc(lab)}'><span class=c>{name}</span>"
            f"<span class={ {1: 'up', -1: 'dn'}.get(c['side'], 'na')}>{f'<i>{ico}</i>' if ico else ''}{esc(word)}{dot}</span>{cells}"
            f"<span class=n>{esc(nb(buy))}</span><i class=chev aria-hidden=true></i></summary><dl>{dl}</dl>{vise}</details>")


def _link(lang, st, hist):
    """One sentence for all coins of the table about what followed strong moves."""
    cells = hist.get("cells") or {}
    by = {}
    for c in st["coins"]:
        for k in ("up", "down"):
            by.setdefault((cells.get(f"{c['s']}|{k}") or {}).get("v"), {})[c["s"]] = 1
    if "yes" in by:
        return TX[lang]["link"]["yes"].format(c=", ".join(by["yes"]))
    return TX[lang]["link"]["no"] if "no" in by or "part" in by else ""        # a hint stays in its coin's own facts


TX["en"].update(val="Value", aria_cg="{c}: trend {t}, against Bitcoin in 30 days {r}, worth {b}", tr_no_cg="Too new to tell.",
                koji="The largest by total value, checked once a day. Stablecoins, funds, gold, copies of other coins and coins that hardly trade are left out.")
TX["hr"].update(val="Vrijednost", aria_cg="{c}: trend {t}, prema Bitcoinu u 30 dana {r}, vrijedi {b}", tr_no_cg="Premlad je da bi se vidjelo.",
                koji="Najveći po ukupnoj vrijednosti, provjereno jednom na dan. Bez stablecoina, fondova, zlata, kopija drugih coina i coina kojima se jedva trguje.")

HINT = {
    "hr": "Naznaka: nakon jako {k} dana za {c} veliki meme coini su tri dana poslije bili viši u {a} od {n} slučajeva, a inače bi ih "
          "bilo oko {u}. To nije potvrđeno i može biti slučajnost: gledali smo {m} {w}, a coini se često kreću zajedno.",
    "en": "Hint: three days after a very {k} day for {c}, large memecoins were higher in {a} of {n} cases; usually it would be about {u}. "
          "This is not confirmed and may be chance: we made {m} such comparisons, and the coins often move together."}
DAY = {"hr": {"up": "dobrog", "down": "lošeg"}, "en": {"up": "good", "down": "bad"}}


def _part(c):
    """One stored case as ui/zakljucci.level reads it (the share of rises). The stored intervals are 99 % for the older
    60 % of the cases and 90 % for the newer rest; the uncertainty is the larger of theirs and of plain counting."""
    if not c or any(c.get(k) is None for k in ("n", "up", "upu", "up_old", "up_new")):
        return None
    n, d = c["n"], c["up"] - c["upu"]
    so, sn = ((c[k][2] - c[k][1]) / 2 / q for k, q in (("up_old", 2.576), ("up_new", 1.645)))
    se = max((c["up"] * (1 - c["up"]) / n) ** .5, ((.6 * so) ** 2 + (.4 * sn) ** 2) ** .5)
    if min(so, sn, se) <= 0:
        return None
    return {"r": d, "z": d / se, "n": n, "min": .05, "stariji": {"r": c["up_old"][0], "z": c["up_old"][0] / so, "n": round(.6 * n)},
            "noviji": {"r": c["up_new"][0], "z": c["up_new"][0] / sn, "n": n - round(.6 * n)}}


def hint(lang, st, hist):
    """25.12. (vlasnik: "ima naznaka da se događa to i to ... sve mora biti data backed"): the hint of the LARGEST coin that
    passes the written rule, with its counts; '' when none does or when there are no more than chance alone gives. 28.12.: the coins
    fall on the same days, so chance is measured with them moved together (makrosit/top30povijest.py, "chance"); without that number
    nothing is shown."""
    from ui import zakljucci as Z
    cells = hist.get("cells") or {}
    if (hist.get("chance") or 1) > .05:
        return ""
    m = sum(1 for c in cells.values() if c.get("up_old") and c.get("up_new"))
    lv = {k: Z.level(_part(c), m) for k, c in cells.items()}
    if Z.slucajnost(list(lv.values()), m):
        return ""
    for c in st["coins"]:
        for k in ("down", "up"):
            if lv.get(f"{c['s']}|{k}") == "naznaka":
                x = cells[f"{c['s']}|{k}"]
                return HINT[lang].format(k=DAY[lang][k], c=c["name"], a=round(x["up"] * x["n"]), n=x["n"],
                                         u=round(x["upu"] * x["n"]), m=m,
                                         w=Z.mnozina(m, "takvu usporedbu", "takve usporedbe", "takvih usporedbi"))
    return ""


def html(lang, M, hist=None, dodatak=None, projekti=None):
    """The section, '' without a stored state. dodatak: {coin id: ([(label, [lines])], (href, words))}, more facts of a coin,
    only in the application (ui/prihodistr.top30_dodatak); the public page passes none. projekti: {coin id: (href, words)}, the coin's own page
    in the app (ui/projektistr.top30_veze); the public page passes none."""
    st = M.get("top30")
    if not st:
        return ""
    from ui.makrosit import cg_credit
    t, now = TX[lang], M["now"]
    hist = T3.history(M.get("mjesto")) if hist is None else hist
    from makrosit import vijesti
    news = vijesti.za_tablicu([c["s"] for c in st["coins"]], lang, now)        # {} when anything fails
    rows = [_row(lang, c, now, hist, (news.get(c["s"]) or {}).get("zadnja"), (dodatak or {}).get(c.get("id")), (projekti or {}).get(c.get("id")))
            for c in st["coins"]]
    g = time.gmtime(st["at"] - 1)          # the prices are of the day that ended at `at`
    day = f"{g.tm_mday}.{g.tm_mon}.{g.tm_year}." if lang == "hr" else f"{g.tm_mday} {MONTHS['en'][g.tm_mon - 1]} {g.tm_year}"
    head = (f"<div class='t3r t3h' aria-hidden=true><span>{esc(t['coin'])}</span><span>{esc(t['trend'])}</span>"
            + "".join(f"<span class='n{'' if n == 30 else ' wd'}'>{esc(t['vs'])}<br>{esc(t['d'].format(n=n))}</span>" for n in T3.SPANS)
            + (f"<span class=n>{esc(t['val'])}</span><span></span></div>" if st.get("cg") else f"<span class=n>{esc(t['buy'])}<br>{esc(t['d'].format(n=7))}</span><span></span></div>"))
    exp = [(a, t["koji"] if a == t["exp"][-1][0] else b) for a, b in t["exp"] if a != t["buy"]] if st.get("cg") else t["exp"]
    rest = (f"<details class=t3m><summary>{esc(t['rest'].format(n=len(rows) - FIRST))}</summary>{''.join(rows[FIRST:])}"
            f"</details>") if len(rows) > FIRST else ""
    notes = [_link(lang, st, hist), hint(lang, st, hist)]
    return (f"<h2 class=s id=g-top30>{esc(t['h2'])}</h2><section class='msc t3{' t3v' if st.get('cg') else ''}'>"
            f"<p class=t3l>{esc(lead(lang, st))}</p><p>{esc(counts(lang, st))}</p><p class=mnote>{esc(t['at'].format(d=day))}</p>{head}"
            f"{''.join(rows[:FIRST])}{rest}{''.join(f'<p>{esc(x)}</p>' for x in notes if x)}"
            f"<p class=mnote>{esc(t['nfa'])}</p>{_explain(SX[lang], [(a, nb(b)) for a, b in exp])}{cg_credit(lang)}</section><style>{CSS}</style>")


CSS = """
.t3{padding:16px 18px;margin:0 0 14px}.t3 p{margin:8px 0;line-height:1.55}.t3 .t3l{font-size:17px;font-weight:650;margin:0 0 4px}
.t3r{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr) repeat(4,minmax(0,1fr)) 14px;gap:6px;align-items:center;
font-size:14px;padding:9px 0;border-top:1px solid var(--line)}.t3h{border-top:0;color:var(--mut);font-size:12px;line-height:1.3;padding:4px 0}.t3h>span:nth-child(n){white-space:normal}
.t3 .c{min-width:0}.t3 .c b{font-weight:650}.t3 .c small{display:block;color:var(--mut);font-size:12px;overflow:hidden;text-overflow:ellipsis;
white-space:nowrap}.t3 .n{text-align:right;font-variant-numeric:tabular-nums}.t3r>span{white-space:nowrap}.t3 .na{color:var(--mut)}
.t3r i{font-style:normal}.t3r span>i{font-weight:700;margin-right:4px}.ms .t3r .up,.ms .t3r .dn{color:inherit}
.ms .t3r .up i{color:var(--good-t,#15803d)}.ms .t3r .dn i{color:#d1453b}
.t3r em{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--ms-ink);margin-left:5px;vertical-align:2px}
.ms details.t3d,.ms details.t3m{border:0;padding:0;margin:0;background:none}.ms summary.t3r{cursor:pointer;list-style:none;
font-weight:400}.t3r::-webkit-details-marker{display:none}.ms .t3r:after{content:none}
.t3m>summary{cursor:pointer;font-weight:650;font-size:14px;color:var(--ms-ink);padding:12px 0;border-top:1px solid var(--line)}
.t3d dl{display:grid;grid-template-columns:minmax(0,12em) minmax(0,1fr);gap:6px 14px;margin:0 0 12px;padding:10px 12px;
background:var(--ms-soft);border-radius:10px;font-size:14px;line-height:1.5}.t3d dt{color:var(--mut);margin:0}.t3d dd{margin:0}
.t3 .off{grid-template-columns:minmax(0,1.7fr) minmax(0,5fr)}
@media(max-width:640px){.t3 .wd{display:none}.t3r{grid-template-columns:minmax(0,1.2fr) minmax(0,1.1fr) minmax(0,1.15fr) minmax(0,.8fr) 10px;gap:5px}
.t3v .t3r:not(.off){grid-template-columns:minmax(0,1.15fr) minmax(0,.95fr) minmax(0,.9fr) minmax(0,1.35fr) 10px}
.t3d dl{grid-template-columns:1fr;gap:0}.t3d dd{margin:0 0 8px}}
"""
