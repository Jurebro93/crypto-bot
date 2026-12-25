"""The macro page's section "when the price bounced after a fall" (makrosit/odbijanje.py; 18.12.2026., vlasnik).

Same rules as the rest of the page: a measurement of the past with its number of cases, a sign is called reliable only
when the newer years confirm what the older showed, nothing is called a signal, never "buy". A table per coin (inside a
scroll box on a phone), the day's state next to each sign.
"""
import time

from makrosit.tumac import num, pct, price
from ui.html import esc
from ui.makro_likv import MONTHS, nb

COINS = ("BTC", "ETH")
ORDER = ("fund", "vol", "fng", "dd", "m2", "inf", "liq")

TX = {
    "en": dict(
        h2="When the price bounced after a fall",
        intro="Bitcoin and Ethereum since 2021. Every day the price closed 10 % or more below its 30-day high, what "
              "came first: a 10 % rise (a bounce) or a fall by as much again? And did funding, volume, fear and "
              "greed, money supply or the other signs look different on the days before a bounce?",
        base="{c}, {f} to {l}: {n} days in a fall ({e}). The price bounced first in {s} of them and fell further "
             "first in {o}. {rel}",
        base_none="That is not reliably different from half and half.",
        base_lo="Reliably fewer than half: after a fall like this, another fall came first more often.",
        base_hi="Reliably more than half: after a fall like this, a bounce came first more often.",
        few="{c}: not enough days in a fall yet ({n}; from {m} on something is said).",
        now_dip="Now ({d}): {p}, {dd} below the 30-day high, day {r} of this fall.",
        now_no="Now ({d}): {p}, {dd} below the 30-day high: not in a fall of 10 %.",
        th=("Sign", "Low", "High", "Days", "Reliable?", "Now"),
        cap="Low and High: how often the price bounced first on the days the sign was in its low or its high third.",
        yes="yes", no="no", few_n="too few days",
        third={-1: "low", 0: "middle", 1: "high"},
        signs={"fund": "Funding (last 3 days)", "vol": "Volume (last 3 days against usual)", "fng": "Fear and greed",
               "dd": "Depth of the fall (low = deeper)", "m2": "US money supply M2 (3-month change)",
               "inf": "Macro influencers' mood", "liq": "Liquidation pools (above minus below)"},
        none="No sign passed the check, for either coin ({k} comparisons): what the older years showed did not "
             "repeat in the newer ones. From these numbers the bottom cannot be called reliably.",
        some="Passed the check ({k} comparisons were made, so one can still pass by chance):",
        hit="{c}: on the days when the sign \u201c{sign}\u201d was in its {side} third, the price bounced first in {s} "
            "(n = {n}); in the opposite third in {o}.",
        hit_side={-1: "low", 1: "high"},
        src="Sources: Binance (daily candles, funding), alternative.me (fear and greed), Federal Reserve (M2). "
            "Recomputed once a night.",
        explain="Explain", what="How it is measured",
        what_txt="Each day in a fall is followed for 30 days: did the price first rise 10 % from that day's close, or "
                 "fall by as much? Days where neither happened are left out. For every sign we take only what was "
                 "known that day (money supply: the newest month already published) and compare its value with what "
                 "happened. Days in a fall come in runs, so we count separate falls too and resample whole blocks of "
                 "days. A sign is called reliable only when it showed on the older part of the history AND the newer "
                 "part, which had no say in finding it, shows the same.",
        warn="What it does not say",
        warn_txt="This is a description of the past, not a forecast and not a trading signal. A few dozen separate "
                 "falls are a small sample, and a link that held can stop at any time. Not financial advice."),
    "hr": dict(
        h2="Kad se cijena odbila nakon pada",
        intro="Bitcoin i Ethereum od 2021. Svaki dan kad je cijena zatvorila 10 % ili više ispod vrha zadnjih 30 "
              "dana, što je došlo prvo: rast od 10 % (odbijanje) ili pad za još toliko? I jesu li funding, promet, "
              "strah i pohlepa, novčana masa ili ostali znakovi izgledali drugačije prije odbijanja?",
        base="{c}, {f} – {l}: {n} dana u padu ({e}). Cijena se prvo odbila u {s} tih dana, a prvo pala dalje u "
             "{o}. {rel}",
        base_none="To se ne razlikuje pouzdano od pola-pola.",
        base_lo="Pouzdano manje od pola: nakon ovakvog pada češće je prvo došao još jedan pad.",
        base_hi="Pouzdano više od pola: nakon ovakvog pada češće je prvo došlo odbijanje.",
        few="{c}: još premalo dana u padu ({n}; od {m} naviše nešto se kaže).",
        now_dip="Sada ({d}): {p}, {dd} ispod vrha zadnjih 30 dana, {r}. dan ovog pada.",
        now_no="Sada ({d}): {p}, {dd} ispod vrha zadnjih 30 dana: nije u padu od 10 %.",
        th=("Znak", "Nizak", "Visok", "Dana", "Pouzdano?", "Sada"),
        cap="Nizak i Visok: koliko se često cijena prvo odbila u danima kad je znak bio u niskoj, odnosno visokoj "
            "trećini.",
        yes="da", no="ne", few_n="premalo dana",
        third={-1: "nisko", 0: "srednje", 1: "visoko"},
        signs={"fund": "Funding (zadnja 3 dana)", "vol": "Promet (zadnja 3 dana prema uobičajenom)",
               "fng": "Strah i pohlepa", "dd": "Dubina pada (nisko = dublji pad)",
               "m2": "Novčana masa M2 u SAD-u (promjena u 3 mjeseca)", "inf": "Raspoloženje makro influencera",
               "liq": "Gomile likvidacija (iznad minus ispod)"},
        none="Nijedan znak nije prošao provjeru, ni za jedan coin ({k} usporedbi): ono što su pokazale starije "
             "godine nije se ponovilo u novijima. Iz ovih brojki dno se ne može pouzdano pogoditi.",
        some="Prošlo provjeru (napravljeno je {k} usporedbi, pa jedna može proći i slučajno):",
        hit="{c}: u danima kad je znak \u201e{sign}\u201d bio u {side} trećini, cijena se prvo odbila u {s} (n = {n}); u "
            "suprotnoj trećini u {o}.",
        hit_side={-1: "niskoj", 1: "visokoj"},
        src="Izvori: Binance (dnevne svijeće, funding), alternative.me (strah i pohlepa), Federal Reserve (M2). "
            "Računa se jednom noću.",
        explain="Objasni mi", what="Kako se mjeri",
        what_txt="Svaki dan u padu pratimo 30 dana: je li cijena prvo porasla 10 % od zatvaranja tog dana ili pala za "
                 "isto toliko? Dani u kojima se nije dogodilo ni jedno ni drugo ne broje se. Za svaki znak uzimamo samo "
                 "ono što se taj dan znalo (novčana masa: zadnji već objavljeni mjesec) i uspoređujemo ga s onim što "
                 "se dogodilo. Dani u padu dolaze u nizovima, pa brojimo i zasebne padove i ponovno izvlačimo cijele "
                 "blokove dana. Znak zovemo pouzdanim samo kad se pokazao na starijem dijelu povijesti I kad noviji "
                 "dio, koji nije sudjelovao u traženju, pokaže isto.",
        warn="Što ovo ne govori",
        warn_txt="Ovo je opis prošlosti, nije prognoza i nije signal za trgovanje. Nekoliko desetaka zasebnih padova "
                 "mali je uzorak, a veza koja je vrijedila može prestati u bilo kojem trenutku. Nije financijski "
                 "savjet."),
}


def _date(ts, lang):
    g = time.gmtime(ts)
    return f"{g.tm_mday}. {g.tm_mon}. {g.tm_year}." if lang == "hr" else f"{g.tm_mday} {MONTHS['en'][g.tm_mon - 1]} {g.tm_year}"


def _month(ts, lang):
    g = time.gmtime(ts)
    return f"{MONTHS[lang][g.tm_mon - 1]} {g.tm_year}" + ("." if lang == "hr" else "")


def _falls(n, lang):
    if lang != "hr":
        return f"{n} separate fall" + ("" if n == 1 else "s")
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} zaseban pad"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} zasebna pada"
    return f"{n} zasebnih padova"


def _sh(x, lang):
    return pct(x, lang, 0, signed=False)


def _coin(lang, coin, x, min_n):
    """(html of one coin's block, [sentences of the signs that passed], signs tested)."""
    t = TX[lang]
    out = [f"<h3>{coin}</h3>"]
    if x.get("share") is None:
        out.append(f"<p>{esc(t['few'].format(c=coin, n=x.get('n') or 0, m=min_n))}</p>")
    else:
        lo, hi = x.get("lo"), x.get("hi")
        rel = t["base_lo"] if hi is not None and hi < 0.5 else t["base_hi"] if lo is not None and lo > 0.5 else t["base_none"]
        out.append("<p>" + esc(nb(t["base"].format(
            c=coin, f=_month(x["first"], lang), l=_month(x["last"], lang), n=num(x["n"], lang, 0), e=_falls(x["episodes"], lang),
            s=_sh(x["share"], lang), o=_sh(1 - x["share"], lang), rel=rel))) + "</p>")
    now = x.get("now") or {}
    if now.get("dd") is not None:
        out.append("<p>" + esc(nb(t["now_dip" if now.get("dip") else "now_no"].format(
            d=_date(now["day"], lang), p=price(now["price"], lang), dd=pct(-now["dd"], lang, 0, signed=False),
            r=now.get("run") or 0))) + "</p>")
    feats = x.get("feats") or {}
    rows, hits, tested = [], [], 0
    for key in ORDER:
        f = feats.get(key)
        if not f or not f.get("n"):
            continue
        name = t["signs"][key]
        th = (now.get("thirds") or {}).get(key)
        if f.get("low"):
            tested += 1
            cells = [_sh(f["low"][1], lang), _sh(f["high"][1], lang)]
            ok = t["yes"] if f.get("robust") else t["no"]
            if f.get("robust"):
                side = 1 if f["high"][1] > f["low"][1] else -1
                a, b = (f["high"], f["low"]) if side > 0 else (f["low"], f["high"])
                hits.append(t["hit"].format(c=coin, sign=name, side=t["hit_side"][side],
                                            s=_sh(a[1], lang), n=a[0], o=_sh(b[1], lang)))
        else:
            cells = ["–", "–"]
            ok = t["few_n"]
        rows.append(f"<tr><td>{esc(name)}</td><td class=n>{esc(nb(cells[0]))}</td><td class=n>{esc(nb(cells[1]))}</td>"
                    f"<td class=n>{num(f['n'], lang, 0)}</td><td>{esc(ok)}</td>"
                    f"<td>{esc(t['third'][th]) if th is not None and now.get('dip') else '–'}</td></tr>")
    if rows:
        out.append(f"<p class=mnote>{esc(t['cap'])}</p><div class=tw><table><thead><tr>" + "".join(
            f"<th{' class=n' if i in (1, 2, 3) else ''}>{esc(h)}</th>" for i, h in enumerate(t["th"]))
            + f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")
    return "".join(out), hits, tested


def _all(lang, M):
    """([the coins' blocks], [sentences of the signs that passed], signs tested)."""
    from makrosit import odbijanje as O
    coins = (M.get("odb") or {}).get("coins") or {}
    blocks, hits, tested = [], [], 0
    for c in COINS:
        if c in coins:
            h, hs, k = _coin(lang, c, coins[c], O.MIN_N)
            blocks.append(h)
            hits += hs
            tested += k
    return blocks, hits, tested


def said(lang, M):
    """([sentences of the signs that passed the check], what is said when none did or "")."""
    _blocks, hits, tested = _all(lang, M)
    return hits, TX[lang]["none"].format(k=tested) if tested and not hits else ""


def odb_html(lang, M):
    """The section, '' without a stored measurement."""
    blocks, hits, tested = _all(lang, M)
    if not blocks:
        return ""
    t = TX[lang]
    if hits:
        concl = f"<p><b>{esc(t['some'].format(k=tested))}</b></p>" + "".join(f"<p>{esc(nb(s))}</p>" for s in hits)
    elif tested:
        concl = f"<p><b>{esc(t['none'].format(k=tested))}</b></p>"
    else:
        concl = ""
    exp = (f"<details class=mx><summary><span>{esc(t['explain'])}</span><i class=chev aria-hidden=true></i></summary>"
           f"<dl><dt>{esc(t['what'])}</dt><dd>{esc(t['what_txt'])}</dd><dt>{esc(t['warn'])}</dt>"
           f"<dd>{esc(t['warn_txt'])}</dd></dl></details>")
    return (f"<h2 class=s id=g-odb>{esc(t['h2'])}</h2><p class=gp>{esc(nb(t['intro']))}</p>"
            f"<section class='msc odb'>{concl}{''.join(blocks)}<p class=mnote>{esc(t['src'])}</p>{exp}</section>"
            f"<style>{CSS}</style>")


CSS = """
.odb{padding:16px}.odb h3{font-size:16px;margin:16px 0 4px}.odb p{margin:8px 0}.odb .tw{overflow-x:auto;margin:8px 0}
.odb table{font-size:13.5px;width:100%}.odb td,.odb th{padding:8px 8px;white-space:nowrap}
.odb td:first-child,.odb th:first-child{white-space:normal;min-width:110px;padding-left:12px}
.odb td.n,.odb th.n{text-align:right;font-variant-numeric:tabular-nums}
"""
