"""The ONE definition of an established range ("uspostavljeni raspon"), pure: no database, no clock, no network.

The definition is the "latched" range of the audit referee (7.12.2026.): 69 memecoins, 166 days of 4-hour candles,
331 declared ranges, median life 10 days, 70 % ended by breaking down, half gave no further full move. The unlatched
test alone flickers (1,253 episodes, median life 12 hours, 72 % shorter than a day), which is useless to show.
tests/test_raspon_offline.py repeats those figures on the same candles, so this code and the audit agree.

Candles are (ts, o, h, l, c): ts = the candle's open in UTC seconds, a multiple of svijeca_s, oldest first.

1. The range test (test_raspona), on the `prozor` candles that end with the newest closed candle:
     low = the lowest low, high = the highest high, width = high / low - 1
     width between sirina_min and sirina_max                          (wide enough to matter, not a trend leg)
     |last close / first close - 1| < width / pomak_dio              (no net drift: it went sideways)
     the price came into the lower outer zone and into the upper outer zone at least dodira_min times each,
     alternating (an outer zone = the band's lowest / highest 1 / zona_dio; a candle that reaches both counts as
     both, in the order of its direction)
2. Declared once (nastavi): at the first candle where the test passes the range is declared with THOSE bounds.
   They never move afterwards. The test is not asked again while a range is live.
3. It ends when a candle CLOSES more than `proboj` outside the bounds ("dolje" under the low, "gore" above the
   high), or when blijedi_svijeca candles pass without the price reaching either outer zone ("izblijedio").
   A wick outside does not end it. The search for the next range starts with the candle after the end.
4. Full moves (hodova): after the declaration, every time the price reaches the upper outer zone after having been
   in the lower one. The count of one candle that reaches both zones follows the referee's code exactly (the lower
   zone is read first); see the test "dvostruki dodir" for what that means.
5. Missing candles are filled flat at the previous close (no trade = no move), as the referee did. A hole longer
   than rupa_svijeca candles is not invented: the live range ends as "rupa" (we lost sight of it; it counts
   neither as broken down nor as broken up) and the search starts again after the hole.

State between runs (obradi) is a small dict, so a range declared on Monday keeps its bounds on Friday even when the
older candles are gone from the source tables:
    {"seg_ts": first candle of the unbroken stretch, "obradeno_ts": last candle read,
     "ep": None | {"od_ts", "lo", "hi", "pol0", "hodova", "faza", "dodir_ts"}}

Config keys (raspon/config.json; internal, never in user-visible text):
    svijeca_s        candle length in seconds (14400 = 4 h)
    prozor           candles in the test window (42 = 7 days)
    sirina_min/max   allowed width of the band, as a fraction (0.2 - 0.8)
    pomak_dio        the net drift must stay under width / pomak_dio (3)
    zona_dio         an outer zone is 1 / zona_dio of the band (3: the lower and the upper third)
    dodira_min       visits needed in each outer zone inside the window (2)
    proboj           a close this far outside the bounds ends the range (0.07)
    blijedi_svijeca  candles without reaching an outer zone after which the range has faded (60 = 10 days)
    rupa_svijeca     the longest run of missing candles that is still filled flat (42 = one window)
"""
import json
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
DOLJE, GORE, IZBLIJEDIO, RUPA = "dolje", "gore", "izblijedio", "rupa"
PROBOJI = (DOLJE, GORE, IZBLIJEDIO)   # ends that the track record counts (a hole is unknown, not an outcome)
_P = {}


def parametri(path=None):
    """The config as a dict (cached per path); keys that start with "_" are notes."""
    path = path or os.path.join(HERE, "config.json")
    if path not in _P:
        with open(path, encoding="utf-8") as f:
            _P[path] = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    return dict(_P[path])


def popuni(svijece, korak):
    """The candles with every missing step filled flat at the previous close. Input sorted by ts, one row a ts."""
    out = []
    for r in svijece:
        r = tuple(r[:5])
        if out:
            while r[0] - out[-1][0] > korak:
                p = out[-1][4]
                out.append((out[-1][0] + korak, p, p, p, p))
            if r[0] <= out[-1][0]:
                continue
        out.append(r)
    return out


def test_raspona(c, i, p):
    """(low, high) when the `prozor` candles before index i (c[i - prozor:i]) pass the range test, else None."""
    n = int(p["prozor"])
    if i < n:
        return None
    w = c[i - n:i]
    hi = max(r[2] for r in w)
    lo = min(r[3] for r in w)
    if lo <= 0:
        return None
    sirina = hi / lo - 1
    if not p["sirina_min"] <= sirina <= p["sirina_max"]:
        return None
    if abs(w[-1][4] / w[0][4] - 1) >= sirina / p["pomak_dio"]:
        return None
    pojas = hi - lo
    donja, gornja = lo + pojas / p["zona_dio"], hi - pojas / p["zona_dio"]
    niz = []
    for r in w:
        dolje, gore = r[3] <= donja, r[2] >= gornja
        if dolje and gore:
            z = "DG" if r[4] >= r[1] else "GD"
        else:
            z = "D" if dolje else "G" if gore else ""
        for x in z:
            if not niz or niz[-1] != x:
                niz.append(x)
    if niz.count("D") < p["dodira_min"] or niz.count("G") < p["dodira_min"]:
        return None
    return lo, hi


def polozaj(lo, hi, cijena):
    """Where the price sits between the low (0.0) and the high (1.0); under 0 / over 1 outside the band."""
    if lo is None or hi is None or cijena is None or hi <= lo:
        return None
    return (cijena - lo) / (hi - lo)


def novo_stanje(seg_ts):
    return {"seg_ts": int(seg_ts), "obradeno_ts": None, "ep": None}


def _kraj(ep, ts, kako):
    return {"od_ts": ep["od_ts"], "do_ts": int(ts), "lo": ep["lo"], "hi": ep["hi"], "pol0": ep["pol0"],
            "hodova": ep["hodova"], "kako": kako}


def nastavi(c, i0, st, p):
    """Read the candles c[i0:] of ONE unbroken (filled) stretch, from the state left after c[i0 - 1].
    c must reach back far enough for the window: the caller keeps `prozor` candles before i0 whenever they exist.
    Returns ([ended ranges], st); st["ep"] is the live range or None. Times in the result: od_ts = the close of the
    candle that declared the range, do_ts = the close of the candle that ended it."""
    h, n = int(p["svijeca_s"]), int(p["prozor"])
    zona, proboj, blijedi = p["zona_dio"], p["proboj"], int(p["blijedi_svijeca"])
    gotove = []
    ep = st.get("ep")
    for i in range(i0, len(c)):
        r = c[i]
        if ep is None:
            if (r[0] - st["seg_ts"]) // h >= n and i + 1 >= n:
                e = test_raspona(c, i + 1, p)
                if e:
                    lo, hi = e
                    ep = {"od_ts": r[0] + h, "lo": lo, "hi": hi, "pol0": (r[4] - lo) / (hi - lo), "hodova": 0,
                          "faza": None, "dodir_ts": r[0]}
            continue
        lo, hi = ep["lo"], ep["hi"]
        if r[4] < lo * (1 - proboj):
            gotove.append(_kraj(ep, r[0] + h, DOLJE))
            ep = None
            continue
        if r[4] > hi * (1 + proboj):
            gotove.append(_kraj(ep, r[0] + h, GORE))
            ep = None
            continue
        pojas = hi - lo
        if r[3] <= lo + pojas / zona:
            ep["faza"], ep["dodir_ts"] = "D", r[0]
        if r[2] >= hi - pojas / zona:
            if ep["faza"] == "D":
                ep["hodova"] += 1
            ep["faza"], ep["dodir_ts"] = "G", r[0]
        if (r[0] - ep["dodir_ts"]) // h >= blijedi:
            gotove.append(_kraj(ep, r[0] + h, IZBLIJEDIO))
            ep = None
    st["ep"] = ep
    if len(c) > i0:
        st["obradeno_ts"] = c[-1][0]
    return gotove, st


def obradi(sirove, st, p):
    """Read every candle of `sirove` that is newer than st["obradeno_ts"] (all of them when st is None).
    sirove: the real candles, oldest first; when st is given they must start at or before st["obradeno_ts"] and
    reach back prozor + rupa_svijeca + 1 steps before the first new one (the caller's tail), so the window and the
    flat fill see the same candles as a read from the very beginning would.
    A hole longer than rupa_svijeca ends the live range as "rupa" at the last candle before the hole.
    Returns ([ended ranges], st). The same candles give the same result however the reads are split."""
    h, rupa = int(p["svijeca_s"]), int(p["rupa_svijeca"])
    gotove = []
    if not sirove:
        return gotove, st
    dijelovi, dio = [], [sirove[0]]
    for r in sirove[1:]:
        if (r[0] - dio[-1][0]) // h - 1 > rupa:
            dijelovi.append(dio)
            dio = [r]
        elif r[0] > dio[-1][0]:
            dio.append(r)
    dijelovi.append(dio)
    for dio in dijelovi:
        prvi, zadnji = dio[0][0], dio[-1][0]
        if st is not None and st.get("obradeno_ts") is not None:
            if zadnji <= st["obradeno_ts"]:
                continue
            if prvi > st["obradeno_ts"]:   # nothing connects this stretch to what was read: a hole
                if (prvi - st["obradeno_ts"]) // h - 1 <= rupa:
                    raise ValueError("raspon: nedostaje rep svijeća prije novih (pozivatelj ga mora dati)")
                if st.get("ep"):
                    gotove.append(_kraj(st["ep"], st["obradeno_ts"] + h, RUPA))
                st = novo_stanje(prvi)
        if st is None:
            st = novo_stanje(prvi)
        c = popuni(dio, h)
        i0 = 0
        if st.get("obradeno_ts") is not None:
            while i0 < len(c) and c[i0][0] <= st["obradeno_ts"]:
                i0 += 1
        g, st = nastavi(c, i0, st, p)
        gotove += g
        st["obradeno_ts"] = zadnji
    return gotove, st


def epizode(sirove, p):
    """Every range of one token's whole candle history: ([ended], live or None). The live one has no do_ts."""
    gotove, st = obradi(list(sirove), None, p)
    return gotove, (st or {}).get("ep")


def ucinak(gotove):
    """The track record of ended ranges [{"od_ts", "do_ts", "kako", "hodova"}]: counts by the way they ended, the
    life in seconds (median and quartiles) and the further full moves, over the ranges whose end we saw
    (dolje / gore / izblijedio; "rupa" is counted apart). Every number is computed here, none is typed in."""
    vid = [e for e in gotove if e.get("kako") in PROBOJI]
    zivot = sorted(e["do_ts"] - e["od_ts"] for e in vid)
    out = {"zavrseno": len(vid), "rupa": sum(1 for e in gotove if e.get("kako") == RUPA),
           "dolje": sum(1 for e in vid if e["kako"] == DOLJE), "gore": sum(1 for e in vid if e["kako"] == GORE),
           "izblijedio": sum(1 for e in vid if e["kako"] == IZBLIJEDIO),
           "bez_hoda": sum(1 for e in vid if not e.get("hodova")),
           "jedan_hod": sum(1 for e in vid if e.get("hodova") == 1),
           "dva_plus": sum(1 for e in vid if (e.get("hodova") or 0) >= 2),
           "med_zivot_s": None, "q1_zivot_s": None, "q3_zivot_s": None}
    if zivot:
        out["med_zivot_s"] = statistics.median(zivot)
        out["q1_zivot_s"], out["q3_zivot_s"] = zivot[len(zivot) // 4], zivot[3 * len(zivot) // 4]
    return out
