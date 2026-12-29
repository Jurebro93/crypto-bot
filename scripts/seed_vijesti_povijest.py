"""What Bitcoin and the other large coins did when something big was in the news (25.12.2026.; measured again on other prices
28.12.2026.): a MEASUREMENT of the past for the view "Vijesti" (ui/vijestistr.py), not a forecast; nothing that trades reads it.
Writes makrosit/vijesti_povijest.json, so that no number on the page is typed by hand:

    python3 scripts/seed_vijesti_povijest.py --cache DIR --clanci FILE        # by hand, on 1 April and 1 October; ~31 free requests, minutes

  events     scripts/vijesti_dogadaji.json, a list closed before any price was read. Before a new run: add what its rule asks for
             up to a new last day ("do"), then measure
  days       daily candles (UTC days) of makrosit/hlsvijece.py since the exchange's own trading in a coin began, its first, not
             whole day left out: Bitcoin from 27 Feb 2023. Shorter candles do not reach far enough back (1 h: 5 Fed decisions and 7
             releases of inflation), so nothing is said of the first hour any more
  direction  was Bitcoin higher at the end of the day AFTER the event's day than at the end of that day; usual ("inace"): the same
             on all days of the window. The hours between a release and the end of its day are not in it
  size       only Fed, inflation and the jobs report, whose day is known in advance: how far it was from the lowest to the highest
             price of that day, the measure of the cards "Bitcoin u minuti" and "Koliko se Bitcoin miče u danu". "pomak": the middle
             one of the events; "obican": the middle one of their ordinary days; "vise": on how many of them the day went further
             than the middle one of its own ordinary days, which chance alone gives in half
  ordinary   of an event: the same coin, at most NEAR days before or after, Monday to Friday like the event (a weekend with
             weekends), not the day of any listed event nor the day before or after one; at least LEAST of them. The jobs report
             came later (LATER): for it its own days are not ordinary either, for the others, already on the page, nothing moved
  velike     the other large coins together: for every day the middle one of their ranges, at least COINS of them
  puno       days with unusually many articles about bitcoin (above 95 of 100 of the last year's days, against the four weeks
             before): how far the price went on the day before, that day and the day after, and the direction. FILE is GDELT's answer
             to mode=timelinevolraw, query=bitcoin, format=json (one free request); its name and link stand under the sentence
Under MIN_N cases: only the number of cases is written, the page says that it is too little. The verdict "v" is
ui/zakljucci.level, unchanged, for LOOKS looks: direction after Fed, inflation, the jobs report and tariffs; size for Bitcoin, the others
together and Dogecoin; and for LOOKS_NEWS looks of the days with many articles. The other coins' numbers are a description without a verdict.

The rules were written down before the first candle was asked for (28.12.2026., 18:36 and 18:46 UTC), the one of the jobs report before
its numbers were counted (29.12.2026., 4:17 UTC); nothing else was tried for the page. Nothing was confirmed. Two lone hints came out (the
others together on days of inflation, 29 of 44; the day of many articles itself, 34 of 52), and the page does not tell them: with the events
moved to random ordinary days at least one of the nine looks of 28.12. is a hint in 345 of 1,000 runs, a confirmed finding comes in 34.
Until then the page said that many articles come on the day of a big move or the day after; on these prices that did not hold, so the
sentence is gone.
"""
import argparse
import datetime as dt
import json
import math
import os
import statistics as st
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import hlsvijece as L  # noqa: E402
from makrosit import vijesti as V  # noqa: E402

DOGADAJI = os.path.join(ROOT, "scripts", "vijesti_dogadaji.json")
D = 86400
MIN_N = 20
NEAR, LEAST, COINS = 60, 20, 5
GROUPS = {"fed": "FED", "cpi": "CPI", "posao": "JOBS", "carine": "TARIFF", "ratovi": "WAR", "slomovi": "COLLAPSE", "krade": "HACK"}
DATES = ("fed", "cpi", "posao")   # their day is known in advance
LATER = ("JOBS",)                 # added on 29.12.2026.
LOOKS, LOOKS_NEWS = 13, 4
MIN_SIZE = .05                    # a smaller difference of a share is not worth a word (as in ui/makro_top30._part)


def day(txt):
    """The number of the UTC day "2026-12-17"."""
    return dt.date.fromisoformat(txt).toordinal() - dt.date(1970, 1, 1).toordinal()


def weekday(d):
    return (d + 3) % 7 < 5        # 1.1.1970. was a Thursday


def ranges(rows):
    """{day: high / low - 1} of daily candles, without the first, not whole day."""
    return {r[0] // D: r[2] / r[3] - 1 for r in rows[1:]}


def together(coins):
    """The same of many coins as if they were one: the middle one of the day."""
    out = {}
    for c in coins:
        for d, x in c.items():
            out.setdefault(d, []).append(x)
    return {d: st.median(xs) for d, xs in out.items() if len(xs) >= COINS}


def level(hits, usual, looks=LOOKS):
    """The verdict of a share, by the rule of the whole app; hits: 0 / 1 of every case in the order of time."""
    from ui import zakljucci as Z

    def part(xs):
        r = sum(xs) / len(xs) - usual if xs else None
        return {"r": r, "z": r / (usual * (1 - usual) / len(xs)) ** .5 if xs else None, "n": len(xs)}
    h = len(hits) // 2
    return Z.level({**part(hits), "min": MIN_SIZE, "stariji": part(hits[:h]), "noviji": part(hits[h:])}, looks)


def direction(days, closes, usual, looks=LOOKS):
    """After how many of these days Bitcoin stood higher a day later."""
    hits = [int(closes[d + 1] > closes[d]) for d in days if d in closes and d + 1 in closes]
    return {"n": len(hits), **({"gore": sum(hits), "v": level(hits, usual, looks)} if len(hits) >= MIN_N else {})}


def size(days, x, quiet, looks=LOOKS):
    """How far the price went on these days, against the ordinary days around each of them; None under MIN_N cases."""
    got = []
    for d in days:
        o = [x[k] for k in range(d - NEAR, d + NEAR + 1) if k in quiet and k in x and weekday(k) == weekday(d)]
        if d in x and len(o) >= LEAST:
            got.append((x[d], st.median(o)))
    if len(got) < MIN_N:
        return None
    hits = [int(a > b) for a, b in got]
    return {"n": len(got), "pomak": round(100 * st.median(a for a, _b in got), 1), "obican": round(100 * st.median(b for _a, b in got), 1),
            "vise": sum(hits), "v": level(hits, .5, looks)}


def much_news(counts):
    """[every day with unusually many articles about bitcoin]. counts: GDELT's answer, [{"date": "20260104T...", "value": articles about
    bitcoin, "norm": all articles}]."""
    share, over, out = {}, {}, []
    for r in counts:
        if r["norm"] > 20000:
            share[day(f"{r['date'][:4]}-{r['date'][4:6]}-{r['date'][6:8]}")] = 1e5 * r["value"] / r["norm"]
    for d in sorted(share):
        w = [share[k] for k in range(d - 28, d) if k in share and weekday(k) == weekday(d)]
        if len(w) >= 6:
            over[d] = math.log((1 + share[d]) / (1 + st.median(w)))
    for d in sorted(over):
        past = sorted(over[k] for k in range(d - 365, d) if k in over)
        if len(past) >= 150 and over[d] > past[int(.95 * (len(past) - 1))]:
            out.append(d)
    return out


def news(counts, x, closes, usual, first, last):
    """Do the big moves come before the many articles or after them? x: the ranges of Bitcoin's days."""
    a, b = day(first), day(last)
    many = much_news(counts)
    near = {k for d in many for k in (d - 1, d, d + 1)}
    quiet, kept = {d for d in range(a, b + 1) if d not in near}, []
    for d in many:
        if a < d <= b and (not kept or d - kept[-1] >= 3):
            kept.append(d)
    return {"n": len(kept), "provjera": LOOKS_NEWS, "smjer": direction(kept, closes, usual, LOOKS_NEWS),
            **{k: size([d + i for d in kept], x, quiet, LOOKS_NEWS) for k, i in (("prije", -1), ("isti", 0), ("poslije", 1))}}


def measure(candles, ev, first, last, counts=None):
    """candles: {coin: daily candles}; ev: [{"skupina", "dan"}]; first, last: the days ("2023-02-27") between which events count."""
    a, b = day(first), day(last)
    by = {}
    for e in ev:
        if a <= day(e["dan"]) <= b:
            by.setdefault(e["skupina"], []).append(day(e["dan"]))
    near = {g: {k for d in ds for k in (d - 1, d, d + 1)} for g, ds in by.items()}
    quiet = set(range(a, b + 1)).difference(*(ks for g, ks in near.items() if g not in LATER))
    x = {c: ranges(rows) for c, rows in candles.items()}
    closes = {r[0] // D: r[4] for r in candles["BTC"][1:]}
    all_days = [d for d in range(a, b + 1) if d in closes and d + 1 in closes]
    usual = sum(closes[d + 1] > closes[d] for d in all_days) / len(all_days)

    def both(series, verdict):
        """The sizes of one coin, {} when one of them has too few cases."""
        out = {k: size(by.get(GROUPS[k], []), series, quiet - near.get(GROUPS[k], set())) for k in DATES}
        return {} if None in out.values() else {k: v if verdict else {i: j for i, j in v.items() if i != "v"} for k, v in out.items()}
    coins = {c: both(x[c], c in ("BTC", "DOGE")) for c in sorted(x)}
    return {"_iz": L.IZ, "source": L.SOURCE, "od": first, "do": last, "dogadaja": sum(map(len, by.values())), "provjera": LOOKS,
            "inace": round(usual, 3), "skupine": {k: direction(by.get(g, []), closes, usual) for k, g in GROUPS.items()},
            **({"puno": news(counts, x["BTC"], closes, usual, first, last)} if counts else {}),
            "velike": both(together([s for c, s in x.items() if c != "BTC"]), True), "valute": {c: v for c, v in coins.items() if v}}


def write(res, path=V.POVIJEST):
    """One coin and one group a line, so a change of the file can be read."""
    def line(v):
        return json.dumps(v, ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(
            f' "{k}": ' + ("{\n" + ",\n".join(f'  "{a}": {line(b)}' for a, b in v.items()) + "\n }" if isinstance(v, dict) and v else line(v))
            for k, v in res.items()) + "\n}\n")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--cache", required=True, help="the folder of the candles, outside the repository, kept between runs")
    p.add_argument("--clanci", help="GDELT's answer with the daily number of articles about bitcoin; without it nothing is said of them")
    p.add_argument("--out", default=V.POVIJEST)
    a = p.parse_args(argv)
    with open(DOGADAJI, encoding="utf-8") as f:
        ev = json.load(f)
    counts = None
    if a.clanci:
        with open(a.clanci, encoding="utf-8") as f:
            counts = json.load(f)["timeline"][0]["data"]
    now, r = int(time.time()), L.Reader(a.cache, log=lambda *x: print(*x, flush=True))
    names = r.coins()
    pair = {c: L.name_of(c, names) for c in V.NAMES}
    candles = {c: r.load(p, "1d", now) for c, p in pair.items() if p}
    if not candles.get("BTC"):
        raise SystemExit("no candles of Bitcoin: nothing written")
    print("not on the exchange:", ", ".join(c for c, p in pair.items() if not p) or "-", flush=True)
    write(measure({c: x for c, x in candles.items() if len(x) > 1}, ev["dogadaji"], ev["od"], ev["do"], counts), a.out)


if __name__ == "__main__":
    main()
