"""Old and new side by side (28.12.2026.): while both are collected, one line a block with both numbers and whether they are close. Printed once a day (run_sched) and by hand:

    python3 run_makro.py usporedba

It reads stored rows only, through the same functions as the page (tumac.snapshot, once as if no word stood in "novo" of izvori.json, once as if all did). A block that has no
number on one side says so. The limits (GRANICE) were written before any reading was seen; "daleko" means: look before changing the word, not that the new number is wrong
(the new one often counts more contracts or another exchange)."""
import time

H, D = 3600, 86400
GRANICE = {"funding": .00005,      # of the 8-hour rate (0.005 %)
           "oi": (.75, 1.35),      # new / old of one exchange: the new one adds the coin's other contracts there
           "lista": 25,            # of the 30 largest coins in both
           "trend": .9,            # share of the common coins with the same side of the averages
           "promjena": .01,        # change over 30 days
           "cijena": .03}          # the most traded price of the week


def _r(blok, sto, staro, novo, blizu):
    return {"blok": blok, "sto": sto, "staro": staro, "novo": novo, "blizu": blizu if staro is not None and novo is not None else None}


def _pc(x, d=2):
    return "nema" if x is None else f"{100 * x:+.{d}f} %"


def redci(now, path=None, market_path=None):
    """[{"blok", "sto", "staro", "novo", "blizu": True / False / None (one side is missing)}]."""
    from makrosit import izvori as I, tumac as T
    with I.kao():
        a = T.snapshot(now, path, market_path)
    with I.kao(*I.RIJECI):
        b = T.snapshot(now, path, market_path)
    out = []
    for c in ("BTC", "ETH", "SOL"):
        for ex in ("binance", "bybit", "okx"):
            x, y = ((m.get("funding") or {}).get(c, {}).get(ex) for m in (a, b))
            if x is not None or y is not None:
                out.append(_r("funding", f"{c} {ex}", _pc(x, 4) if x is not None else None, _pc(y, 4) if y is not None else None, None not in (x, y) and abs(x - y) <= GRANICE["funding"]))
            x, y = ((m.get("oi_now") or {}).get(c, {}).get(ex) for m in (a, b))
            if x and y:
                out.append(_r("funding", f"{c} {ex} uloženo", f"{x / 1e9:.2f} mlrd.", f"{y / 1e9:.2f} mlrd.", GRANICE["oi"][0] <= y / x <= GRANICE["oi"][1]))
    s, n = ({x["s"]: x for x in (m.get("top30") or {}).get("coins") or [] if "none" not in x} for m in (a, b))
    if s or n:
        iste = sorted(set(s) & set(n))
        out.append(_r("top30", "coina na oba popisa", str(len(s)) if s else None, f"{len(n)}, zajedno {len(iste)}" if n else None, len(iste) >= GRANICE["lista"]))
        if iste:
            t = sum(s[k]["side"] == n[k]["side"] for k in iste) / len(iste)
            r = sorted(abs(s[k]["ch"][1] - n[k]["ch"][1]) for k in iste if None not in (s[k]["ch"][1], n[k]["ch"][1]))
            out.append(_r("top30", "isti trend", "100 %", f"{100 * t:.0f} %", t >= GRANICE["trend"]))
            if r:
                out.append(_r("top30", "razlika promjene u 30 dana (sredina)", "0", _pc(r[len(r) // 2]), r[len(r) // 2] <= GRANICE["promjena"]))
    s, n = ({(x["s"], f): v["side"] for x in (m.get("signali") or {}).get("coins") or [] for f, v in x["tf"].items()} for m in (a, b))
    if s or n:
        z = [s[k] == n[k] for k in set(s) & set(n)]
        out.append(_r("signali", "isti trend", str(len(s)) if s else None, f"{sum(z)} od {len(z)}" if n else None, bool(z) and sum(z) / len(z) >= GRANICE["trend"]))
        p, q = ((m.get("signali") or {}).get("prof") or {} for m in (a, b))
        for c in sorted(set(p) & set(q)):
            out.append(_r("signali", f"{c} najviše trgovano oko", f"{p[c]['top']:.6g}", f"{q[c]['top']:.6g}", abs(q[c]["top"] / p[c]["top"] - 1) <= GRANICE["cijena"]))
    for blok, sto, f in (("stabilne", "promjena ponude u 30 dana", lambda m: T.chg_over((m.get("stable") or {}).get("total") or [], 30)),
                         ("dionice", "promjena dionica u 30 dana", lambda m: T.chg_over((m.get("fred") or {}).get("SP500") or [], 30))):
        x, y = f(a), f(b)
        if x is not None or y is not None:
            out.append(_r(blok, sto, None if x is None else _pc(x), None if y is None else _pc(y), None not in (x, y) and abs(x - y) <= GRANICE["promjena"]))
    for blok, sto, k in (("likvidacije", "najveće oklade", "hrpe"), ("knjiga", "nalozi blizu cijene", "knjiga"), ("sati", "američki sati", "sati"), ("pomak", "pomak u danu", "pomak")):
        out.append(_r(blok, sto, "drugo mjerilo", "ima" if b.get(k) else None, bool(b.get(k))))
    return out


def ispisi(now=None, log=print, **kw):
    """The report; True when every block has its new number and none is far."""
    r = redci(int(now or time.time()), **kw)
    for x in r:
        log(f"usporedba {x['blok']}: {x['sto']}: staro {x['staro'] or 'nema'}, novo {x['novo'] or 'nema'} -> {'blizu' if x['blizu'] else 'daleko' if x['blizu'] is False else 'nema obje strane'}")
    ok = all(x["blizu"] for x in r)
    log(f"usporedba: {sum(bool(x['blizu']) for x in r)} od {len(r)} blizu" + ("" if ok else "; prije promjene riječi u izvori.json pogledaj retke „daleko” i „nema”"))
    return ok
