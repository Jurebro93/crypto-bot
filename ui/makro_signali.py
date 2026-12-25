"""Two parts of the public macro page (25.12.2026., vlasnik): the card "What this means for memecoins" at its top, with the
signs on the chart and what they meant before, and "Who pushes the price" (buy against sell orders for SOL per exchange,
volume by price). Drawn from stored rows only (makrosit/signali.py, makrosit/zidovi.py, signali_povijest.json).

The card describes and never forecasts: it says how often a sign was seen, how often memecoins rose after it and how often
they usually do, and that no reliable difference was found when none was. It never adds the signs up into a score. The RSI's
length, the rules of the turning points and our cuts stay in the code.
"""
import time

from makrosit import signali as S
from makrosit.tumac import num, pct, usd
from ui.html import esc

H, D = 3600, 86400
FIRST = 3              # new signs shown before the closed list
TILT = 0.10            # from here on an exchange clearly has more orders on one side
EVEN = 0.02            # takers' net share below this: neither side
MEASURE_D = 180        # days of order books before their meaning can be checked
EX = {"binance": "Binance", "okx": "OKX", "hyperliquid": "Hyperliquid"}
MONTHS = {"en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December"),
          "hr": ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna",
                 "listopada", "studenoga", "prosinca")}

TX = {
    "en": dict(
        h2="What this means for memecoins", state="The market now:",
        none="We checked what these signs meant for memecoins before. Where there were enough cases, none reliably came before a "
             "rise or a fall.",
        some="We checked what these signs meant for memecoins before. Where there were enough cases, most did not reliably come "
             "before a rise or a fall.",
        rest="For the rest there are still too few cases to say.",
        tab="Trend and new signs", frames={"1h": "1 hour", "4h": "4 hours", "1d": "1 day"},
        side={1: "above", -1: "below", 0: "level"}, cap="Is the short average price above or below the long one?",
        new="new sign", stale="no fresh data",
        new_h="New signs", no_new="No new sign right now.", more="{n} more",
        what={"up": "the short average rose above the long one", "down": "the short average fell below the long one",
              "bull": "the price fell lower, but the selling was weaker (bullish divergence)",
              "bear": "the price rose higher, but the buying was weaker (bearish divergence)"},
        ago="{x} ago", h="{n} h", d="{n} days", d1="1 day", soon="less than an hour ago",
        ahead={"1h": "24 hours", "4h": "3 days", "1d": "7 days"},
        no="Seen {n} times since {y}. Memecoins rose in {a} of the cases over the next {h}; usually it is {b}. We found no "
           "reliable difference.",
        yes="Seen {n} times since {y}. Memecoins rose in {a} of the cases over the next {h}; usually it is {b}. That held in "
            "the newer years too, but it can stop at any time.",
        part="Seen {n} times since {y}. Memecoins rose in {a} of the cases over the next {h}; usually it is {b}. There were hints "
             "of a difference, but not clear enough to rely on.",
        few="Seen only {n}. Too few to say anything.", times=("{n} time", "{n} times"), never="Not seen before in our data.",
        unknown="We have not measured its past yet.",
        nfa="A measurement of the past, not financial advice.",
        explain="Explain", exp=(
            ("Short and long average", "The average price of the last 50 and of the last 200 candles (SMA 50 and SMA 200). When "
             "the short one crosses the long one, many people call it a golden or a death cross. A candle is one hour, "
             "four hours or one day."),
            ("Divergence", "RSI shows how strong the recent rises are against the falls. When the price makes a lower low but RSI "
             "does not, the selling was weaker: a bullish divergence. The reverse is a bearish one. We see it a few "
             "candles later, and that later moment is the one we count from."),
            ("How we checked", "After every such sign since the end of 2021 we looked at how a group of memecoins on Binance "
             "changed, and compared it with ordinary days. A sign counts as reliable only when it held in the older years "
             "and again in the newer ones. This check often misses even a clear difference, above all on the 4-hour chart, so "
             "\u201cwe found no difference\u201d does not mean there is none."),
            ("Can a computer do better?", "We let a program learn from the past which days are good for memecoins. On days it had "
             "not seen, it was no better than always giving the most common answer, so we do not show what it says."),
            ("What it does not say", "We looked only at memecoins that got onto Binance. Most never do, so this says nothing "
             "about them. Signs in opposite directions at the same time are normal.")),
        group="At first that group was only {early}; today it has {n} coins.", both=" and ",
        f_h2="Who pushes the price", f_intro="Are there more orders to buy or to sell, and at which price was most traded?",
        ob_h="Orders waiting for SOL", ob_p="Buy and sell orders close to the price, on each exchange.",
        buy="to buy", sell="to sell",
        ob_buy="More orders to buy than to sell on all of them right now.",
        ob_sell="More orders to sell than to buy on all of them right now.",
        ob_even="Neither side clearly has more orders on all of them right now.",
        ob_one="Only one exchange answered, so we draw no conclusion.",
        ob_since="We have collected this since {d}. What it means for the price can only be checked from about {m}. "
                 "Orders can be withdrawn at any moment.",
        vp_h="Where most was traded", vp_p="Trading on Binance in the last 7 days, by price. A longer bar means more was traded "
                                           "there.",
        coin="Coin", top="most", now="now", lg=("more buying", "more selling", "about even"),
        vp_s="Most was traded around {p}. The price is now {x}.", above="{v} above that", below="{v} below that",
        same="about the same",
        vp_t="Buyers started {a} of the trading in the last 24 hours and {b} in 7 days.",
        vp_no="We checked this too: neither who started the trading nor the distance from that price reliably came before a "
              "move of memecoins.",
        tip="{a} to {b}: {v} traded, buyers started {s}", tip0="Tap a bar for its numbers.",
        f_exp=(("Who started the trade", "Every trade has a buyer and a seller. The one who did not want to wait and took the "
                "other's offer started it. When buyers do that more often, they push the price up."),
               ("How exact it is", "Volume by price is an estimate: we spread each hour's trading evenly between that hour's lowest and "
                "highest price. Only Binance is counted, and small memecoins trade little there.")),
        src="Source: public data of Binance, OKX and Hyperliquid, once an hour."),
    "hr": dict(
        h2="Što ovo znači za meme coine", state="Tržište sada:",
        none="Provjerili smo što su ovi znakovi prije značili za meme coine. Gdje je bilo dovoljno slučajeva, nijedan nije "
             "pouzdano najavio rast ni pad.",
        some="Provjerili smo što su ovi znakovi prije značili za meme coine. Gdje je bilo dovoljno slučajeva, većina nije "
             "pouzdano najavila rast ni pad.",
        rest="Za ostale je još premalo slučajeva da bi se išta reklo.",
        tab="Trend i novi znakovi", frames={"1h": "1 sat", "4h": "4 sata", "1d": "1 dan"},
        side={1: "iznad", -1: "ispod", 0: "jednako"}, cap="Je li kratki prosjek cijene iznad ili ispod dugog?",
        new="novi znak", stale="nema svježih podataka",
        new_h="Novi znakovi", no_new="Trenutačno nema novog znaka.", more="Još {n}",
        what={"up": "kratki prosjek prešao je iznad dugog", "down": "kratki prosjek pao je ispod dugog",
              "bull": "cijena je pala niže, ali je prodaja bila slabija (bikovska divergencija)",
              "bear": "cijena je narasla više, ali je kupnja bila slabija (medvjeđa divergencija)"},
        ago="prije {x}", h="{n} h", d="{n} dana", d1="1 dan", soon="prije manje od sata",
        ahead={"1h": "sljedeća 24 sata", "4h": "sljedeća 3 dana", "1d": "sljedećih 7 dana"},
        no="Dosad {n} puta od {y}. Meme coini su u {h} rasli u {a} slučajeva, a inače rastu u {b}. Pouzdanu razliku "
           "nismo našli.",
        yes="Dosad {n} puta od {y}. Meme coini su u {h} rasli u {a} slučajeva, a inače rastu u {b}. To je vrijedilo i "
            "u novijim godinama, ali može prestati u svakom trenutku.",
        part="Dosad {n} puta od {y}. Meme coini su u {h} rasli u {a} slučajeva, a inače rastu u {b}. Bilo je naznaka razlike, "
             "ali nisu dovoljno jasne da bismo se na njih oslonili.",
        few="Dosad samo {n}. Premalo da bi se išta reklo.", times=("{n} put", "{n} puta"),
        never="U našim podacima ga prije nije bilo.",
        unknown="Njegovu prošlost još nismo izmjerili.",
        nfa="Mjerenje prošlosti, nije financijski savjet.",
        explain="Objasni", exp=(
            ("Kratki i dugi prosjek", "Prosječna cijena zadnjih 50 i zadnjih 200 svijeća (SMA 50 i SMA 200). Kad kratki prijeđe "
             "preko dugog, mnogi to zovu zlatni ili smrtni križ. Jedna svijeća je sat, četiri sata ili dan."),
            ("Divergencija", "RSI pokazuje koliko su zadnji rastovi jaki prema padovima. Kad cijena napravi niže dno, a RSI ne, "
             "prodaja je bila slabija: to je bikovska divergencija. Obrnuto je medvjeđa. Vidimo je tek nekoliko svijeća "
             "kasnije i brojimo od tog kasnijeg trenutka."),
            ("Kako smo provjerili", "Nakon svakog takvog znaka od kraja 2021. gledali smo kako se promijenila grupa meme coina "
             "s Binancea i usporedili to s običnim danima. Znak je pouzdan samo ako je vrijedio u starijim godinama i "
             "opet u novijima. Ova provjera često ne vidi ni jasnu razliku, najviše na grafu od 4 sata, pa \u201enismo našli "
             "razliku\u201d ne znači da je nema."),
            ("Može li računalo bolje?", "Pustili smo program da iz prošlosti uči koji su dani dobri za meme coine. Na danima koje "
             "nije vidio nije bio bolji od toga da uvijek da najčešći odgovor, pa ne prikazujemo što kaže."),
            ("Što ne govori", "Gledali smo samo meme coine koji su došli na Binance. Većina nikad ne dođe, pa ovo ne govori "
             "ništa o njima. Znakovi u suprotnim smjerovima u isto vrijeme su normalni.")),
        group="Na početku su u toj grupi bili samo {early}, a danas ih je {n}.", both=" i ",
        f_h2="Tko gura cijenu", f_intro="Ima li više naloga za kupnju ili prodaju i na kojoj se cijeni najviše trgovalo?",
        ob_h="Nalozi koji čekaju za SOL", ob_p="Nalozi za kupnju i prodaju blizu cijene, na svakoj burzi.",
        buy="kupnja", sell="prodaja",
        ob_buy="Na svima je sada više naloga za kupnju nego za prodaju.",
        ob_sell="Na svima je sada više naloga za prodaju nego za kupnju.",
        ob_even="Nijedna strana sada nema jasno više naloga na svim burzama.",
        ob_one="Javila se samo jedna burza, pa ne zaključujemo ništa.",
        ob_since="Skupljamo od {d}. Što ovo znači za cijenu moći će se provjeriti tek od otprilike {m}. Nalozi se mogu "
                 "povući u svakom trenutku.",
        vp_h="Gdje se najviše trgovalo", vp_p="Trgovanje na Binanceu u zadnjih 7 dana, po cijeni. Dulja crta znači da se ondje "
                                              "više trgovalo.",
        coin="Coin", top="najviše", now="sada", lg=("više kupnje", "više prodaje", "podjednako"),
        vp_s="Najviše se trgovalo oko {p}. Cijena je sada {x}.", above="{v} iznad toga", below="{v} ispod toga",
        same="otprilike ista",
        vp_t="Kupci su pokrenuli {a} prometa u zadnja 24 sata i {b} u 7 dana.",
        vp_no="Provjerili smo i ovo: ni to tko je pokrenuo trgovanje ni udaljenost od te cijene nisu pouzdano najavili kretanje "
              "meme coina.",
        tip="{a} do {b}: promet {v}, kupci pokrenuli {s}", tip0="Dodirni crtu za brojke.",
        f_exp=(("Tko pokreće trgovanje", "Svaka trgovina ima kupca i prodavača. Pokrenuo ju je onaj koji nije htio čekati, nego je uzeo "
                "tuđu ponudu. Kad to češće rade kupci, guraju cijenu gore."),
               ("Koliko je točno", "Promet po cijeni je procjena: trgovanje svakog sata rasporedili smo jednako između najniže i najviše "
                "cijene tog sata. Broji se samo Binance, a mali meme coini ondje se malo trguju.")),
        src="Izvor: javni podaci s Binancea, OKX-a i Hyperliquida, jednom na sat."),
}


def nb(s):
    """No line break between a number and its unit."""
    for u in (" %", " $", " mil.", " tis."):
        s = s.replace(u, "\u00a0" + u[1:])
    return s


def px(x, lang):
    """A price with four meaningful digits, also for a coin far under a cent."""
    dec = 2 if x >= 10 else 3 if x >= 1 else 4
    while x < 10 ** (3 - dec) and dec < 12:
        dec += 1
    s = num(x, lang, dec)
    return f"{s} $" if lang == "hr" else f"${s}"


def _share(x, lang):
    return pct(x, lang, 0, signed=False)


def _ago(sec, t):
    if sec < H:
        return t["soon"]
    d = int(sec // D)
    x = t["h"].format(n=int(sec // H)) if sec < 2 * D else t["d1"] if d == 1 else t["d"].format(n=d)
    return t["ago"].format(x=x)


def _times(n, t, lang):
    one = n == 1 if lang == "en" else n % 10 == 1 and n % 100 != 11
    return t["times"][0 if one else 1].format(n=n)


def past_text(lang, coin, tf, kind, hist=None):
    """What followed this sign before, in one or two short sentences."""
    t, o = TX[lang], S.past(coin, tf, kind, hist)
    if o is None:
        return t["unknown"]
    if not o["n"]:
        return t["never"]
    if o["v"] == "few":
        return t["few"].format(n=_times(o["n"], t, lang))
    y = o["from"][:4] + ("." if lang == "hr" else "")
    s = t[o["v"]].format(n=o["n"], y=y, h=t["ahead"][tf], a=_share(o["up"], lang),
                                                     b=_share(o["upu"], lang)).replace("..", ".")
    return s.replace(f"{o['n']} puta", _times(o["n"], t, lang)) if lang == "hr" else s


def _sign(lang, x, now, hist):
    t = TX[lang]
    return (f"<li><b>{esc(x['s'])}, {esc(t['frames'][x['tf']])}:</b> {esc(t['what'][x['k']])} "
            f"<small>{esc(_ago(now - x['ts'], t))}</small>"
            f"<p>{esc(nb(past_text(lang, x['s'], x['tf'], x['k'], hist)))}</p></li>")


def _grid(lang, st, new, now):
    t = TX[lang]
    marks = {(x["s"], x["tf"]) for x in new}
    head = "".join(f"<span role=columnheader>{esc(t['frames'][f])}</span>" for f in S.FRAMES)
    rows = []
    for c in st["coins"]:
        cells = []
        for f in S.FRAMES:
            side = c["tf"][f]["side"] if S.fresh(c, f, now) else None
            if side is None:
                cells.append("<span role=cell class=na>–</span>")
                continue
            mark = f"<em title='{esc(t['new'])}' aria-label='{esc(t['new'])}'></em>" if (c["s"], f) in marks else ""
            cells.append(f"<span role=cell class={('dn', 'ev', 'up')[side + 1]}><i aria-hidden=true>{'↓→↑'[side + 1]}</i>"
                         f"{esc(t['side'][side])}{mark}</span>")
        if not S.fresh(c, "1h", now):
            cells = [f"<span role=cell class='na all'>{esc(t['stale'])}</span>"]
        rows.append(f"<div role=row><b role=rowheader>{esc(c['s'])}</b>{''.join(cells)}</div>")
    return (f"<p class=mnote>{esc(t['cap'])}</p><div class=sg role=table aria-label='{esc(t['tab'])}'>"
            f"<div role=row class=sgh><span role=columnheader>{esc(t['coin'])}</span>{head}</div>{''.join(rows)}</div>"
            f"<p class=sgl><em></em>{esc(t['new'])}</p>")


def _checked(t, hist):
    """The explanations, with who was in the group of memecoins when the measurement starts and who is now."""
    early, held = hist.get("early"), hist.get("held")
    if not early or not held:
        return t["exp"]
    who = t["both"].join(x for x in (", ".join(early[:-1]), early[-1]) if x)
    return [(a, f"{b} {t['group'].format(early=who, n=held[1])}" if i == 2 else b) for i, (a, b) in enumerate(t["exp"])]


def _explain(t, items):
    dl = "".join(f"<dt>{esc(a)}</dt><dd>{esc(b)}</dd>" for a, b in items)
    return (f"<details class=mx><summary><span>{esc(t['explain'])}</span><i class=chev aria-hidden=true></i></summary>"
            f"<dl>{dl}</dl></details>")


def said(lang, M, hist=None):
    """(what the check of the signs found, "for the rest there are too few cases" or ""), ("", "") without a check."""
    hist = S.history() if hist is None else hist
    if not hist.get("cells"):
        return "", ""
    t, coins = TX[lang], [c["s"] for c in (M.get("signali") or {}).get("coins") or []]
    few = any((S.past(c, f, k, hist) or {}).get("v") == "few" for c in coins for f in S.FRAMES for k in t["what"])
    return t["some" if hist.get("yes") else "none"], t["rest"] if few else ""


def card_html(lang, M, sm=None, hist=None):
    """The card at the top of the page, '' without stored signs."""
    st = M.get("signali")
    if not st or not st.get("coins"):
        return ""
    t, now = TX[lang], M["now"]
    hist = S.history() if hist is None else hist
    ok = {c["s"]: c for c in st["coins"]}
    new = [x for x in st["sig"] if now - x["ts"] < S.AHEAD[x["tf"]] and x["s"] in ok and S.fresh(ok[x["s"]], x["tf"], now)]
    state = (f"<p class=sgs>{esc(t['state'])} <b>{esc(sm['label'])}</b></p>") if sm else ""
    found, rest = said(lang, M, hist)
    lead = f"<p>{esc(found)}{' ' + esc(rest) if rest else ''}</p>" if found else ""
    signs = [_sign(lang, x, now, hist) for x in new]
    more = (f"<details class=sgm><summary>{esc(t['more'].format(n=len(signs) - FIRST))}</summary>"
            f"<ul>{''.join(signs[FIRST:])}</ul></details>") if len(signs) > FIRST else ""
    lst = f"<ul>{''.join(signs[:FIRST])}</ul>{more}" if signs else f"<p>{esc(t['no_new'])}</p>"
    # nothing was checked when no coin has fresh candles: the table says so, and "no new sign" would not be true
    news = f"<h3>{esc(t['new_h'])}</h3>{lst}" if signs or any(S.fresh(c, "1h", now) for c in st["coins"]) else ""
    return (f"<section class='msc sgc' id=g-znak><h2>{esc(t['h2'])}</h2>{state}{lead}{_grid(lang, st, new, now)}"
            f"{news}<p class=mnote>{esc(t['nfa'])}</p>{_explain(t, _checked(t, hist))}</section>"
            f"<style>{CSS}</style>")


# ---------- who pushes the price ----------------------------------------------------------------------------------------

def tilt(ex):
    """"buy" / "sell" when every exchange clearly leans the same way, "one" with a single exchange, else "even"."""
    xs = [(b - a) / (b + a) for b, a in ex.values() if b + a > 0]
    if len(xs) < 2:
        return "one"
    return "buy" if min(xs) >= TILT else "sell" if max(xs) <= -TILT else "even"


def _books(lang, kb):
    if not kb or not kb.get("ex"):
        return ""
    t = TX[lang]
    rows = []
    for ex, (b, a) in kb["ex"].items():
        if b + a <= 0:
            continue
        w = round(100 * b / (b + a), 1)
        rows.append(f"<div class=obr><b>{EX[ex]}</b><div class=obb><i class=b style='width:{w}%'></i>"
                    f"<i class=s style='width:{round(100 - w, 1)}%'></i></div><span>{esc(nb(usd(b, lang)))} "
                    f"{esc(t['buy'])}</span><span class=r>{esc(nb(usd(a, lang)))} {esc(t['sell'])}</span></div>")
    g, m = time.gmtime(kb["since"]), time.gmtime(kb["since"] + MEASURE_D * D)
    day = f"{g.tm_mday}.{g.tm_mon}.{g.tm_year}." if lang == "hr" else f"{g.tm_mday} {MONTHS['en'][g.tm_mon - 1]} {g.tm_year}"
    mon = f"{MONTHS[lang][m.tm_mon - 1]} {m.tm_year}" + ("." if lang == "hr" else "")
    since = t["ob_since"].format(d=day, m=mon).replace("..", ".")
    return (f"<h3>{esc(t['ob_h'])}</h3><p class=mnote>{esc(t['ob_p'])}</p>{''.join(rows)}"
            f"<p><b>{esc(t['ob_' + tilt(kb['ex'])])}</b></p><p class=mnote>{esc(since)}</p>")


def _top(lang, p):
    """Where most was traded, and where the price is now."""
    t, x = TX[lang], p["px"] / p["top"] - 1
    where = t["same"] if abs(x) < 0.005 else t["above" if x > 0 else "below"].format(v=pct(abs(x), lang, signed=False))
    return t["vp_s"].format(p=px(p["top"], lang), x=where)


def _fresh_prof(st, now):
    return {c: p for c, p in ((st or {}).get("prof") or {}).items() if now - p["at"] < H + S.LATE}


def top_line(lang, M):
    """_top of the first coin with fresh data, with its name; "" without one."""
    prof = _fresh_prof(M.get("signali"), M["now"])
    return next((f"{c}: {_top(lang, p)}" for c, p in prof.items()), "")


def _bars(lang, p):
    t, n = TX[lang], len(p["v"])
    step, mx = (p["hi"] - p["lo"]) / n, max(p["v"]) or 1

    def at(x):
        return max(0, min(n - 1, int((x - p["lo"]) / step)))
    top, cur, out = at(p["top"]), at(p["px"]), []
    for i in range(n - 1, -1, -1):
        v, d = p["v"][i], p["n"][i]
        r = d / v if v else 0
        lo = p["lo"] + i * step
        tag = " · ".join(t[k] for k, j in (("now", cur), ("top", top)) if j == i)
        lab = px(p["px"] if i == cur else p["top"] if i == top else p["hi"] if i else p["lo"], lang) \
            if i in (0, n - 1, top, cur) else ""
        tip = nb(t["tip"].format(a=px(lo, lang), b=px(lo + step, lang), v=usd(v, lang), s=_share((1 + r) / 2, lang)))
        out.append(f"<div class='vr{' cur' if i == cur else ''}' data-t='{esc(tip)}'><small>{esc(nb(lab))}</small>"
                   f"<span><i class={'e' if abs(r) < EVEN else 'b' if r > 0 else 's'} "
                   f"style='width:{max(0.5, 100 * v / mx):.1f}%'></i></span><small>{esc(tag)}</small></div>")
    txt = (_top(lang, p),
           t["vp_t"].format(a=_share((1 + p["net1"]) / 2, lang), b=_share((1 + p["net7"]) / 2, lang))
           if p["net1"] is not None and p["net7"] is not None else "")
    return "".join(f"<p>{esc(nb(s))}</p>" for s in txt if s) + "".join(out)


def _volume(lang, st, now, hist):
    prof = _fresh_prof(st, now)
    if not prof:
        return ""
    t, first = TX[lang], next(iter(prof))
    btn = "".join(f"<button type=button data-c='{esc(c)}' aria-pressed={'true' if c == first else 'false'}>{esc(c)}</button>"
                  for c in prof)
    lg = "".join(f"<span><i class={k}></i>{esc(s)}</span>" for k, s in zip("bse", t["lg"]))
    views = "".join(f"<div class=vp data-c='{esc(c)}'{'' if c == first else ' hidden'}>{_bars(lang, p)}</div>"
                    for c, p in prof.items())
    fl = (hist or {}).get("flow") or {}
    chk = f"<p>{esc(t['vp_no'])}</p>" if fl and all(o["v"] == "no" for o in fl.values()) else ""
    return (f"<h3>{esc(t['vp_h'])}</h3><p class=mnote>{esc(t['vp_p'])}</p><div class=vpb role=group "
            f"aria-label='{esc(t['coin'])}'>{btn}</div>{views}<p class=vpl>{lg}</p>"
            f"<p class=vpt aria-live=polite>{esc(t['tip0'])}</p>{chk}")


def flow_html(lang, M, hist=None):
    """"Who pushes the price", '' when neither part has fresh data."""
    hist = S.history() if hist is None else hist
    a, b = _books(lang, M.get("knjige")), _volume(lang, M.get("signali"), M["now"], hist)
    if not a and not b:
        return ""
    t = TX[lang]
    return (f"<h2 class=s id=g-gura>{esc(t['f_h2'])}</h2><p class=gp>{esc(t['f_intro'])}</p>"
            f"<section class='msc sgf' id=sgf>{a}{b}<p class=mnote>{esc(t['src'])} {esc(t['nfa'])}</p>"
            f"{_explain(t, t['f_exp'])}</section><style>{CSS_F}</style><script>{JS}</script>")


CSS = """
.sgc{padding:16px 18px;margin:0 0 14px}.sgc h2{font-size:19px;margin:0 0 6px}.ms .sgc h3{color:var(--fg);font-size:15px;margin:14px 0 4px}
.sgc>p{margin:4px 0 8px;line-height:1.55}.sgc .mnote{margin:8px 0 6px}
.sg{font-size:14px}.sg>div{display:grid;grid-template-columns:62px repeat(3,minmax(0,1fr));gap:6px;align-items:center;
padding:7px 0;border-top:1px solid var(--line)}.sg .sgh{border-top:0;padding:0 0 4px;color:var(--mut);font-size:12px}
.sg b{font-weight:650}.sg span{white-space:nowrap}.sg i{font-style:normal;font-weight:700;margin-right:4px}
.ms .sg .up,.ms .sg .dn{color:inherit}.sg .up i{color:var(--good-t,#15803d)}.sg .dn i{color:#d1453b}.sg .na{color:var(--mut)}.sg .all{grid-column:2/-1}
.sg em,.sgl em{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--ms-ink);margin-left:5px;
vertical-align:2px}.sgl{font-size:12px;color:var(--mut)}.sgl em{margin:0 5px 0 0;vertical-align:1px}
.sgc ul{list-style:none;margin:0;padding:0}.sgc li{border-left:3px solid var(--line);padding:2px 0 2px 12px;margin:0 0 10px;
line-height:1.5}.sgc li p{margin:2px 0 0;color:var(--mut);font-size:14.5px}.sgc li small{color:var(--mut);white-space:nowrap}
.ms details.sgm{border:0;padding:0;margin:0 0 8px}.sgm>summary{cursor:pointer;font-weight:650;font-size:14px;
color:var(--ms-ink);padding:6px 0}.sgm ul{margin-top:8px}
@media(max-width:380px){.sg{font-size:13px}.sg>div{grid-template-columns:50px repeat(3,minmax(0,1fr));gap:4px}
.sg span{position:relative}.sg em{position:absolute;left:0;top:-5px;margin:0}}
"""
CSS_F = """
.sgf{padding:16px}.ms .sgf h3{font-size:16px;margin:4px 0 2px;color:var(--fg)}.sgf p{margin:6px 0;line-height:1.5}.obr,.vp{max-width:680px}
.ms .sgf h3~h3{margin-top:20px}
.obr{display:grid;grid-template-columns:1fr auto;gap:3px 8px;font-size:13.5px;margin:10px 0}.obr b{grid-column:1/-1;
font-weight:650}.obr .r{text-align:right}.obb{grid-column:1/-1;display:flex;gap:2px;height:12px}
.obb i{display:block;height:100%;border-radius:3px}
.sgf i.b{background:var(--good,#16a34a)}.sgf i.e{background:var(--mut);opacity:.45}
.sgf i.s{background:repeating-linear-gradient(135deg,#d1453b 0 4px,#e58a83 4px 6px)}
.vpb{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.vpb button{font:inherit;font-size:14px;padding:7px 13px;
border-radius:999px;border:1px solid var(--line);background:var(--ms-card);color:var(--fg);cursor:pointer}
.vpb button[aria-pressed=true]{background:var(--fg);color:var(--ms-card);border-color:var(--fg)}
.vr{display:grid;grid-template-columns:7.6em minmax(0,1fr) 5.4em;gap:7px;align-items:center;height:14px;font-size:12px}
.vr small{font-size:11px;line-height:1;white-space:nowrap;color:var(--mut)}.vr small:first-child{text-align:right}
.vr span{display:block;height:11px}.vr i{display:block;height:100%;border-radius:0 3px 3px 0}
.vr.cur{background:var(--ms-soft)}.vr.cur small{color:var(--fg);font-weight:650}
.vr:hover,.vr.on{outline:1px solid var(--mut);outline-offset:-1px}
.vpl{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12px;color:var(--mut)}.vpl i{display:inline-block;width:14px;
height:9px;border-radius:2px;margin-right:5px}.vpt{font-size:13.5px;color:var(--mut);min-height:3em}
"""
JS = """(function(){var r=document.getElementById('sgf');if(!r)return;var tip=r.querySelector('.vpt'),on=null;
if(!tip)return;var t0=tip.textContent;function clear(){if(on)on.classList.remove('on');on=null;tip.textContent=t0}
r.querySelectorAll('.vpb button').forEach(function(b){b.addEventListener('click',function(){clear();
r.querySelectorAll('.vpb button').forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});
r.querySelectorAll('.vp').forEach(function(v){v.hidden=v.dataset.c!==b.dataset.c})})});
function show(e){var x=e.target.closest('.vr');if(!x)return;clear();on=x;x.classList.add('on');tip.textContent=x.dataset.t}
r.addEventListener('pointerover',show);r.addEventListener('click',show)})();"""
