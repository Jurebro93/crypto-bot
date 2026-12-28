"""The quality score, version 2 (25.12., vlasnik: selling does not matter, every token of the list can be sold; what matters
is who holds it: "koliko broj holdera raste kroz vrijeme, koliko prosječan holder drži, koliki je social community", our
good wallets and whales, mentions on X). It describes a token TODAY and does not say how the price moves later.

    a  people who hold it     growth of holders, how many hold something real, whether they stay, the usual holding
    b  who holds it           how spread it is, whether the largest stay or add, our good wallets
    c  interest on X          only in version 3 (kvaliteta/config.json "x_brojanje", paid, OFF)
    d  is it alive            days with real trading, age up to one year; never more than a third of the score

What is proven: nothing here predicts a price, and no text may say so. d describes today (version 1's look back on our own
list found no use of a long life, so it is small). Every share below is judgement. Selling cost and liquidity give no
points and are no reason; a token must still be on the list, and a sudden fall hides the number. One gate uses liquidity: an
address of a program counts as a pool, and not as a holder, only when the liquidity of that same day can explain it.

Who is scored, the sources, the frozen days and the rules of a failed pass are version 1's (kvaliteta/ocjena.py), whose
rows are never changed or mixed with these. Unknown is unknown:
    a fact most candidates lack is off for EVERYBODY and the rest is scaled up (aktivni(): on again only after a week)
    one token's gap gets the middle of the set, is stored as filled ("popunjeno"), marked, and never shown as measured
    a fact that can be staged and was not confirmed ("strop") may cost points but never brings more than the middle:
    growth of the raw holder count without two full reads (dust!), a jump of equal wallets, a top 10 whose pool is unproven
    real holders and our wallets count only when two full reads saw them
    too little really known: no score. The last known bad top 10 keeps its limit however old it is

Tables in ocjena.db: `dan` rows with verzija 2 or 3 (a, b, c, d = the parts above), `sada2` = what the pages read, with
the facts of the token page (detalji). No wallet address is written there. NOTHING that decides about a trade, a follow
list or a switch may read this file (tests/test_ocjena_offline.py scans for it). The numbers never appear in a text.

Started by kvaliteta/ocjena.py prolaz, after version 1. No network, no paid call."""
import collections
import json
import math
import sqlite3
import statistics
import time

from kvaliteta import ocjena as O
from kvaliteta import prekidaci, spominjanja, vlasnici

D, H = O.D, O.H
PREFIX = "ocjena 2: "
DIO = {"rast": "a", "stvarni": "a", "ostaju": "a", "tipicno": "a", "rasporeno": "b", "najveci": "b", "nasi": "b",
       "x_rast": "c", "x_kolicina": "c", "trguje": "d", "starost": "d"}
UDIO = {2: {"rast": 20, "stvarni": 20, "ostaju": 7, "tipicno": 3, "rasporeno": 15, "najveci": 10, "nasi": 5, "trguje": 14, "starost": 6},
        3: {"rast": 16, "stvarni": 16, "ostaju": 5.6, "tipicno": 2.4, "rasporeno": 12.5, "najveci": 8.3, "nasi": 4.2,
            "x_rast": 12, "x_kolicina": 8, "trguje": 10.5, "starost": 4.5}}
PRAG = {
    "zivot_max": 1 / 3,        # part d never carries more than this
    "rast_max": 0.03,          # holder change in 30 days with full points; the same fall brings none
    "stvarni_usd": 100.0, "tipicno_usd": 10.0, "sitno_usd": 1.0, "veci_usd": 1000.0,
    "tip": (10.0, 25.0, 200.0, 1000.0),       # the usual holding: nothing, full from, full to, nothing
    "ostaju": (0.60, 0.95), "najveci": (0.60, 1.05), "top10": (60.0, 15.0), "ostalih": 0.35,
    "nasi": (0.0, 0.5, 0.75, 1.0),
    "x_kolicina": (1.0, 4.0),  # log10 of the posts of 30 days
    "citanje_max_d": 10, "top_max_d": 14, "burza_puno": 1 / 3,
    "drugo_d": (5, 35),        # how much older the read is that confirms the newest one
    "neizvjesno": 0.10,        # largest holders we lost sight of may leave at most this much of the answer open
    "pool_x": 1.2, "pool_visak": 10.0,   # a pool may hold this many times what liquidity explains, and this many % more
    "ukljuci_prvi": 0.60, "ukljuci": 0.70, "ukljuci_dana": 7, "iskljuci": 0.50,
    "poznato_min": 0.60, "ocijenjeno_min": 0.60, "ocijenjeno_ostaje": 0.50,   # shown from the first on, until under the second
    "cesto": 1 / 3,            # a reason more of the list has than this goes behind the rarer ones
    "v1_jos_d": 30,            # version 1 is still computed so long after version 2 is shown, for the comparison
}
GRANICA = {"vlasnici_lose": 35, "volumen_lose": 50, "print": 50, "pad_lose": 50}
U_RUKAMA, SLAB = (70.0, 60.0), (0.20, 0.30)

# hr, en; {n} = a measured fact, never a threshold
RAZLOG = {
    "rast": ("Holdera je sve više", "More and more holders"),
    "rast_lose": ("Holdera je sve manje", "Fewer and fewer holders"),
    "rast_pravi": ("Više je onih s više od sitniša", "More people own more than crumbs"),
    "rast_pravi_lose": ("Manje je onih s više od sitniša", "Fewer people own more than crumbs"),
    "stvarni": ("Drži ga mnogo pravih ljudi", "Many real holders"),
    "stvarni_lose": ("Većina holdera drži sitniš", "Most holders own only crumbs"),
    "ostaju": ("Holderi ostaju", "Holders stay"),
    "ostaju_lose": ("Holderi odlaze", "Holders leave"),
    "rasporeno": ("Nije u rukama nekolicine", "Not in a few hands"),
    "vlasnici_lose": ("Drži ga malo novčanika", "Held by few wallets"),
    "najveci": ("Najveći holderi ostaju", "Largest holders stay"),
    "najveci_lose": ("Najveći drže manje nego prije", "Largest hold less than before"),
    "nasi_1": ("Drži ga {n} naš dobar novčanik", "Held by {n} of our good wallets"),
    "nasi_2": ("Drže ga {n} naša dobra novčanika", "Held by {n} of our good wallets"),
    "nasi_5": ("Drži ga {n} naših dobrih novčanika", "Held by {n} of our good wallets"),
    "x_rast": ("Na X-u se više spominje", "Mentioned more on X"),
    "x_rast_lose": ("Na X-u se manje spominje", "Mentioned less on X"),
    "volumen": ("Trguje se gotovo svaki dan", "Trades almost every day"),
    "volumen_lose": ("Mnogo dana gotovo bez trgovanja", "Many days with almost no trading"),
    "mlad_lose": ("Još je mlad", "Still young"),
    "print": ("Kreator još može stvoriti nove tokene", "The creator can still make new tokens"),
    "pad_lose": ("Cijena mu je jako pala", "Its price has fallen a lot"),
    **{k: O.RAZLOG[k] for k in ("starost_g", "starost_mj", "starost_barem_g", "starost_barem_mj")},
}
KRATKO = {
    "rast_pravi": ("Više pravih holdera", "More real holders"), "rast_pravi_lose": ("Manje pravih holdera", "Fewer real holders"),
    "stvarni": ("Mnogo pravih holdera", "Many real holders"), "stvarni_lose": ("Holderi drže sitniš", "Holders own crumbs"),
    "rasporeno": ("Nije u rukama par ljudi", "Not in a few hands"), "najveci": ("Najveći ostaju", "Largest stay"),
    "najveci_lose": ("Najveći drže manje", "Largest hold less"),
    **{k: ("Naši novčanici: {n}", "Our wallets: {n}") for k in ("nasi_1", "nasi_2", "nasi_5")},
    "volumen": O.KRATKO["volumen"], "volumen_lose": O.KRATKO["volumen_lose"], "print": O.KRATKO["print"],
    "x_rast": ("Više ga spominju na X-u", "Mentioned more on X"), "x_rast_lose": ("Manje ga spominju na X", "Mentioned less on X"),
    "pad_lose": ("Cijena jako pala", "Price fell a lot"),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS sada2 (mint TEXT PRIMARY KEY, ocjena REAL, povjerenje TEXT, bez TEXT, razlozi TEXT, stvarni REAL,
    liq REAL, mc REAL, dan TEXT, verzija INTEGER, detalji TEXT);
"""


def verzija():
    return 3 if prekidaci.ukljucen("x_brojanje") else 2


def _reci(log, t):
    log(PREFIX + t)


# ---------- points of one fact (pure) ------------------------------------------------------------------------------------------

def _dio(x, lose, dobro):
    return O._u((x - lose) / (dobro - lose))


def bodovi(c, ref):
    """{fact: 0..1, None = not known}. ref: {"stvarni": sorted values of the last 30 days of the whole set}."""
    a, b, y, z = PRAG["tip"]
    t = c.get("tipicno")
    if t is not None:
        lt = math.log(max(t, 0.01))
        t = min(_dio(lt, math.log(a), math.log(b)), _dio(lt, math.log(z), math.log(y)))
    ras = [_dio(c["top10"], *PRAG["top10"])] if c.get("top10") is not None else []
    if ras and c.get("ostalih") is not None:
        ras.append(O._u(c["ostalih"] / PRAG["ostalih"]))
    ima = lambda k, f: None if c.get(k) is None else f(c[k])   # noqa: E731
    return {"rast": ima("rast", lambda x: _dio(x, -PRAG["rast_max"], PRAG["rast_max"])),
            "stvarni": O.mjesto(ref, "stvarni", c.get("stvarni")), "tipicno": t,
            "ostaju": ima("ostaju", lambda x: _dio(x, *PRAG["ostaju"])),
            "rasporeno": min(ras) if ras else None,
            "najveci": ima("najveci", lambda x: _dio(x, *PRAG["najveci"])),
            "nasi": ima("nasi", lambda x: PRAG["nasi"][min(3, int(x))]),
            "x_rast": ima("x_rast", lambda x: _dio(x, -1.0, 1.0)),
            "x_kolicina": ima("x_kolicina", lambda x: _dio(x, *PRAG["x_kolicina"])),
            "trguje": c.get("c"), "starost": ima("dob", lambda x: O._u(x / 365))}


def aktivni(prije, udio):
    """The switch of every fact for the whole list: {fact: {"on", "niz"}}. udio: {fact: share of candidates that have it}.
    A new fact starts on when enough have it; later it comes on after a week over a higher line and goes off under a
    lower one, so it does not flicker."""
    out = {}
    for k, u in udio.items():
        s = (prije or {}).get(k)
        if s is None:
            out[k] = {"on": u >= PRAG["ukljuci_prvi"], "niz": 0}
        elif s["on"]:
            out[k] = {"on": u >= PRAG["iskljuci"], "niz": 0}
        else:
            niz = s["niz"] + 1 if u >= PRAG["ukljuci"] else 0
            out[k] = {"on": niz >= PRAG["ukljuci_dana"], "niz": niz}
    return out


def tezine(akt, ver):
    """{active fact: share, together 1}; the life part is held under its ceiling, so it can not crowd out the holders."""
    w = {k: float(UDIO[ver][k]) for k in UDIO[ver] if k in akt}
    d = sum(x for k, x in w.items() if DIO[k] == "d")
    o = sum(w.values()) - d
    if not o:
        return {}
    m = PRAG["zivot_max"]
    if d / (d + o) > m:
        f = o * m / (1 - m) / d
        w = {k: x * (f if DIO[k] == "d" else 1) for k, x in w.items()}
    uk = sum(w.values())
    return {k: x / uk for k, x in w.items()}


def presudi(c, bod, w, sredine):
    """One token's day. bod: bodovi(); w: tezine(); sredine: {fact: the middle points of the set}."""
    out = dict(a=None, b=None, c=None, d=None, sirovo=None, granica=None, zasto=None, povjerenje=None, bez=None, popunjeno=[], poznato=0.0)
    out["poznato"] = round(sum(x for k, x in w.items() if bod.get(k) is not None), 4)
    if out["poznato"] < PRAG["poznato_min"] or bod.get("stvarni") is None and bod.get("rasporeno") is None:
        out["bez"] = O.NEMA
        return out
    out["popunjeno"] = [k for k in w if bod.get(k) is None]
    strop = c.get("strop") or ()
    p = {k: sredine[k] if bod.get(k) is None else min(bod[k], sredine[k]) if k in strop else bod[k] for k in w}
    for d in "abcd":
        z = sum(w[k] for k in w if DIO[k] == d)
        out[d] = sum(w[k] * p[k] for k in w if DIO[k] == d) / z if z else None
    out["sirovo"] = 100 * sum(w[k] * p[k] for k in w)
    lim = [(100.0, None)]
    top = c["top10"] if c.get("top10") is not None else c.get("top10_staro")
    if top is not None:
        lim.append((O._rampa(top, *U_RUKAMA, GRANICA["vlasnici_lose"]), "vlasnici_lose"))
    if c.get("c") is not None:
        lim.append((O._rampa(c["c"], *SLAB, GRANICA["volumen_lose"]), "volumen_lose"))
    if c.get("pad") is not None:
        lim.append((O._rampa(c["pad"], O.PAD_LOSE, O.PAD_DOBRO, GRANICA["pad_lose"]), "pad_lose"))
    if c.get("print"):
        lim.append((GRANICA["print"], "print"))
    g, zasto = min(lim, key=lambda x: x[0])
    out["granica"], out["zasto"] = float(g), zasto if g < out["sirovo"] else "print" if c.get("print") else None
    out["povjerenje"] = (O.NISKA if out["popunjeno"] else
                         O.VISOKA if {"rast", "stvarni", "rasporeno"} <= set(w) and (c.get("dana") or 0) >= O.PRAG["prozor_d"]
                         and (c.get("burza") or 0) < PRAG["burza_puno"] and not {"rast", "rasporeno"} & set(strop) else O.SREDNJA)
    return out


def kandidati(c, bod, w, r):
    """The reasons that are true for one token: {"prvi": the limit, "dobri": [(weight, code, n)], "losi": [...]}. A fact that
    is off, unknown or filled is never a reason, and an unconfirmed one ("strop") never a good one. Growth names the number
    that moved: the printed holder count, or only the holders of more than crumbs."""
    ima = {k: bod[k] for k in w if bod.get(k) is not None}
    strop, sirovi = c.get("strop") or (), c.get("rast_sirovi")
    dobri, losi = [], []

    def ako(k, dobar, los, kod=None, kod_l=None):
        if k in ima:
            if dobar(ima[k]) and k not in strop:
                dobri.append((w[k] * ima[k], kod or k, None))
            elif los(ima[k]):
                losi.append((w[k] * (1 - ima[k]), kod_l or k + "_lose", None))
    if "rast" in ima and c["rast"] >= 0.01 and "rast" not in strop:
        dobri.append((w["rast"] * ima["rast"], "rast" if (sirovi or 0) >= 0.01 else "rast_pravi", None))
    elif "rast" in ima and c["rast"] <= -0.01:
        losi.append((w["rast"] * (1 - ima["rast"]), "rast_lose" if (sirovi or 0) <= -0.01 else "rast_pravi_lose", None))
    ako("stvarni", lambda x: x >= 0.6, lambda x: x < 0.4 and (c.get("sitnis") or 0) >= 0.7)
    ako("ostaju", lambda x: x >= 0.7, lambda x: x <= 0.25)
    ako("rasporeno", lambda x: x >= 0.7, lambda x: x <= 0.35, kod_l="vlasnici_lose")
    ako("najveci", lambda x: c["najveci"] >= 0.95, lambda x: c["najveci"] <= 0.8)
    if ima.get("nasi"):
        n = int(c["nasi"])
        dobri.append((w["nasi"] * ima["nasi"], "nasi_1" if n % 10 == 1 and n % 100 != 11 else
                      "nasi_2" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "nasi_5", n))
    ako("x_rast", lambda x: x >= 0.7, lambda x: x <= 0.3)
    if "trguje" in ima and c.get("bez_trg") is not None:
        if c["bez_trg"] <= 0.05 and ima["trguje"] >= 0.5:
            dobri.append((w["trguje"] * ima["trguje"], "volumen", None))
        elif c["bez_trg"] >= 0.3:
            losi.append((w["trguje"] * (1 - ima["trguje"]), "volumen_lose", None))
    if "starost" in ima:
        st, pre = c["dob"], "starost_barem_" if c.get("barem") else "starost_"
        if st >= 365:
            dobri.append((0.0, pre + "g", int(st // 365)) if st >= 730 else (0.0, pre + "mj", int(st // 30.4)))
        elif st < 180:
            losi.append((w["starost"] * (1 - ima["starost"]), "mlad_lose", None))
    if (c.get("pad") or 1.0) <= 0.5:
        losi.append((1.0, "pad_lose", None))
    if c.get("print"):
        losi.append((2.0, "print", None))
    return {"prvi": r["zasto"], "dobri": dobri, "losi": losi}


VRSTA = {"rast_pravi": "rast", "rast_pravi_lose": "rast_lose", "nasi_1": "nasi", "nasi_2": "nasi", "nasi_5": "nasi", "starost_g": "starost", "starost_mj": "starost",
         "starost_barem_g": "starost", "starost_barem_mj": "starost"}
DIO_KODA = {"rast": "a", "stvarni": "a", "ostaju": "a", "rasporeno": "b", "najveci": "b", "nasi": "b", "x_rast": "c", "volumen": "d", "starost": "d"}


def razlozi(svi):
    """{mint: 2-3 [code, n]} from {mint: kandidati()}: a limit first, then the strongest good ones, one of each part first,
    a weak one last. A reason most of the list has says little, so it goes behind the rarer ones."""
    vr = lambda k: VRSTA.get(k, k)   # noqa: E731
    kol = collections.Counter(k for x in svi.values() for k in {vr(k) for _t, k, _n in x["dobri"] + x["losi"]})
    cesto = {k for k, n in kol.items() if n > PRAG["cesto"] * len(svi)}
    red = lambda x: (vr(x[1]) in cesto, vr(x[1]) == "starost", -x[0])   # noqa: E731
    out = {}
    for m, x in svi.items():
        r = [[x["prvi"], None]] if x["prvi"] else []
        losi = sorted((y for y in x["losi"] if y[1] != x["prvi"]), key=red)
        vidjeno, prvi, drugi = set(), [], []
        for y in sorted(x["dobri"], key=red):
            d = DIO_KODA[vr(y[1])]
            (drugi if d in vidjeno else prvi).append(y)
            vidjeno.add(d)
        n = 3 - len(r) - (1 if losi else 0)
        r += [[k, z] for _t, k, z in (prvi + drugi)[:n]]
        r += [[k, z] for _t, k, z in losi[:max(1, 2 - len(r))]]
        out[m] = r[:3]
    return out


def rijeci(kodovi, lang="hr", kratko=False):
    j = 0 if lang == "hr" else 1
    return [((KRATKO.get(k) if kratko else None) or RAZLOG[k])[j].format(n=n) for k, n in kodovi or () if k in RAZLOG]


# ---------- the facts of one token -----------------------------------------------------------------------------------------------

def putevi():
    from kol import store as ks
    from veliki import moc
    from wallets import store as ws
    p = O.putevi()
    p.update(wallets=ws.DB, kol_db=ks.DB, moc=moc.db_path())
    return p


def _dnevno(niz):
    """[(day number, the middle reading)] of [(ts, n)]."""
    po = collections.defaultdict(list)
    for t, n in niz:
        if t and n and n > 0:
            po[int(t) // D].append(int(n))
    return [(d, int(statistics.median(v))) for d, v in sorted(po.items())]


def _prije(dani, d, tol):
    """The reading closest to d days before the last one, None when none is within tol days."""
    x = min(((abs(dani[-1][0] - d - t), n) for t, n in dani), default=(tol + 1, None))
    return x[1] if x[0] <= tol else None


def nizovi(iz, m):
    """[(source, [(ts, holders)])] in order of trust; a source is never joined with another one."""
    s = iz.holderi(m)
    return s[:1] + [("jup_dan", [(d * D + D // 2, n) for d, n in O._q(iz.con["kvaliteta"], "SELECT dan, holderi FROM klasa_dan WHERE mint=?", (m,))])] + s[1:]


def _cijena30(iz, m, px):
    """The middle price of the last 30 days: a "real" holding is a fixed number of tokens, so a jump makes no new holders."""
    r = [float(x) for (x,) in O._q(iz.con["public"], "SELECT price FROM coin_hist WHERE mint=? AND ts >= ?", (m, iz.now - 30 * D)) if O._poz(x)]
    if len(r) < 10:
        r = [float(c) for _i, _d, s, _c in iz.svijece(m)[:1] for t, c, _v in s if t >= iz.now - 30 * D and O._poz(c)] or r
    return statistics.median(r) if r else px


def _nije_pool(iz, m, ts, lp, c, con):
    """The share of an address that calls itself a pool, when the liquidity of the day it was seen can not explain it: then it
    is a holder. 0.0 = it is a pool, None = that day's liquidity is unknown. Only yes or no: how much liquidity there is, and
    whether it changes later, moves nothing."""
    if not lp or lp < PRAG["pool_visak"]:
        return 0.0
    r = O._q(iz.con["public"], "SELECT liq, mcap FROM coin_hist WHERE mint=? AND ABS(ts - ?) <= ? AND liq > 0 AND mcap > 0 ORDER BY ABS(ts - ?) LIMIT 1",
             (m, ts, 3 * D // 2, ts))
    r = r or con.execute("SELECT liq, mc FROM dan WHERE mint=? AND dan=? AND liq > 0 AND mc > 0 LIMIT 1", (m, O._datum(ts).isoformat())).fetchall()
    if not r and iz.now - ts <= 3 * D // 2 and c["liq"] and c["mc"]:
        r = [(c["liq"], c["mc"])]
    if not r:
        return None
    return lp if lp - 100 * PRAG["pool_x"] * r[0][0] / r[0][1] >= PRAG["pool_visak"] else 0.0


def _najveci(iz, m):
    """(share of their tokens the largest holders of 28-35 days ago still hold, when) from two snapshots of the top 20. One
    who left the top 20 holds at most the smallest amount in it; when that leaves too much open, the answer is unknown."""
    h = iz.con["holderi"]
    t1 = (O._q(h, "SELECT MAX(ts) FROM snap WHERE mint=?", (m,)) or [(None,)])[0][0]
    if not t1 or iz.now - t1 > PRAG["top_max_d"] * D:
        return None, None
    t0 = O._q(h, "SELECT MAX(ts) FROM snap WHERE mint=? AND ts BETWEEN ? AND ?",
              (m, t1 - vlasnici.STARI_DO_D * D, t1 - vlasnici.STARI_OD_D * D))[0][0]
    if not t0:
        return None, None
    q = "SELECT owner, SUM(amount), MIN(cls) FROM snap WHERE mint=? AND ts=? AND owner IS NOT NULL AND amount > 0 GROUP BY owner"
    sada = {o: (a, c) for o, a, c in O._q(h, q, (m, t1))}
    prije = {o: a for o, a, c in O._q(h, q, (m, t0)) if c not in vlasnici.IZVAN and (sada.get(o) or (0, ""))[1] not in vlasnici.IZVAN}
    if len(prije) < 5 or not sada:
        return None, None
    rub = min(a for a, _c in sada.values())
    dno, vrh = (vlasnici.zadrzano({o: (a, sada[o][0] if o in sada else min(x, a)) for o, a in prije.items()}) for x in (0.0, rub))
    return ((dno + vrh) / 2, t1) if vrh - dno <= PRAG["neizvjesno"] else (None, None)


def cinjenice(iz, m, liq_prije, nasi, x_con, ver):
    """(facts, details for the token page) of one candidate; None = not known. Version 1's facts are the base."""
    now, c = iz.now, O.cinjenice(iz, m, liq_prije)
    h, det = iz.con["holderi"], {}
    niz = nizovi(iz, m)
    rast, src = O.trend(niz, now)
    c.update(rast_sirovi=rast, strop=[])
    pravi = False                            # is there a series of the holders of more than crumbs
    # the count shown and its history: the series of the growth, else the first one that has anything fresh
    dani = next((_dnevno(n) for s, n in _cijeli(iz, m) if n and (s == src if src else now - max(t for t, _x in n) <= 7 * D)), [])
    if dani:
        det["holderi"] = {"n": dani[-1][1], "dan": dani[-1][0], "prvi": dani[0][0], "p7": _prije(dani, 7, 1), "p30": _prije(dani, 30, 3),
                          "p90": _prije(dani, 90, 5), "niz": dani[-400:]}
    px = iz.cijena(m, iz.cijena_vrijednost(m)[0])
    # --- a full read of all holders (holderi/popis.py), when there is one
    cit = O._q(h, "SELECT ts, n, decimala, pojasi, najvecih, izuzeto, nasi, stari FROM vlasnici WHERE mint=? AND ts <= ? ORDER BY ts DESC LIMIT 12", (m, now))
    cit = [x for x in cit if x[2] is not None]
    svj = bool(cit) and now - cit[0][0] <= PRAG["citanje_max_d"] * D
    c.update(stvarni=None, tipicno=None, ostaju=None, sitnis=None, najveci=None, nasi=None, x_rast=None, x_kolicina=None, ostalih=None)
    pr = O._q(h, "SELECT ts, data FROM profile WHERE mint=? ORDER BY ts DESC LIMIT 1", (m,))
    udj = ((O._js(pr[0][1], {}) or {}).get("shares") or {}) if pr and now - pr[0][0] <= PRAG["top_max_d"] * D else {}
    burza = O._f(udj.get("exchange"))
    c["burza"] = burza / 100 if burza is not None else None
    px30 = _cijena30(iz, m, px)
    if svj and px30:
        ts, n, dec, poj, naj, izuz, nas, stari = cit[0]
        jed, poj = 10 ** dec / px30, O._js(poj, {})          # raw tokens for one dollar
        P = lambda k: PRAG[k] * jed                            # noqa: E731
        broj = lambda x: vlasnici.broj_od(O._js(x[3], {}), P("stvarni_usd"))   # noqa: E731
        prije = next((x for x in cit[1:] if PRAG["drugo_d"][0] * D <= ts - x[0] <= PRAG["drugo_d"][1] * D), None)
        niz_c = [x for x in cit if ts - x[0] <= 35 * D]
        lazni = lambda xs: vlasnici.namjesteni([O._js(x[3], {}) for x in xs], P("stvarni_usd"))   # noqa: E731
        sad, skok = broj(cit[0]), lazni(niz_c)
        # a holder counts from the second read on, so wallets filled for one read bring nothing; people who keep the token on
        # an exchange are not seen and not guessed
        if prije:
            c["stvarni_n"] = c["stvarni"] = min(sad - skok, broj(prije))
        c["tipicno"] = (lambda x: x / jed if x else None)(vlasnici.medijan_od(poj, P("tipicno_usd")))
        c["sitnis"] = 1 - vlasnici.broj_od(poj, P("sitno_usd")) / n if n else None
        stariji = next((x for x in cit[1:] if O.PRAG["trend_od_d"] * D <= ts - x[0] <= O.PRAG["trend_do_d"] * D), None)
        if stariji and broj(stariji) >= 20:
            bez = sad - lazni([x for x in cit if x[0] >= stariji[0]])
            r2 = (bez / broj(stariji) - 1) * 30 * D / (ts - stariji[0])
            rast = min(rast, r2) if rast is not None else r2      # dust lifts only the raw count
            pravi = True
            det["pravi"] = {"v": r2, "ts": ts}
        if skok:                    # found faking never helps: the worse of the two, and the middle at best
            rast = min(rast or 0.0, 0.0)
            c["strop"].append("rast")
        tada = next((x for x in cit[1:] if vlasnici.STARI_OD_D * D - H <= ts - x[0] <= vlasnici.STARI_DO_D * D + H), None)
        if tada:
            uz = O._q(h, "SELECT k, prvi, zadnji FROM uzorak WHERE mint=?", (m,))
            c["ostaju"] = vlasnici.ostali(uz, ts, tada[0], vlasnici.pojas(max(1, int(P("tipicno_usd")))))
        if prije:
            a, b = O._js(nas, {}), O._js(prije[6], {})
            svi = [k for k, x in a.items() if x[1] >= P("stvarni_usd") and (b.get(k) or (0, 0))[1] >= P("stvarni_usd")]
            ok = [k for k in svi if a[k][0] & vlasnici.DOBRI]
            c["nasi"] = len(ok)
            det["strpljivi"] = {"n": len(svi) - len(ok), "potpuno": True, "ts": ts}
            uk = int(izuz) + sum(int(s) for _k, s in poj.values())
            det["nasi"] = {"n": len(ok), "potpuno": True, "ts": ts, "udio": sum(a[k][1] for k in ok) / uk if uk else None}
        s = O._js(stari)
        if s:
            c["najveci"] = s["udio"]
            det["najveci"] = {"v": s["udio"], "ts": ts}
        pro = vlasnici.prosjek_od(poj, P("tipicno_usd"), O._js(naj, []))
        det["velicine"] = {"ts": ts, "od10": round(vlasnici.broj_od(poj, P("tipicno_usd"))), "od1000": round(vlasnici.broj_od(poj, P("veci_usd"))),
                           "sitnis": c["sitnis"], "medijan": c["tipicno"], "prosjek": pro / jed if pro else None}
    if cit:
        det["ostaju"] = {"v": c["ostaju"], "od": cit[-1][0]}
    if rast is not None and not pravi:        # the raw count alone: thousands of empty wallets would lift it
        rast = min(rast, 0.0)
        c["strop"] = ["rast"]
    c["rast"], c["rast_src"], c["rast_pravi"] = rast, src, pravi
    # --- the top 20 of our own snapshots
    if c["najveci"] is None:
        c["najveci"], t = _najveci(iz, m)
        if c["najveci"] is not None:
            det["najveci"] = {"v": c["najveci"], "ts": t}
    t1 = (O._q(h, "SELECT MAX(ts) FROM snap WHERE mint=?", (m,)) or [(None,)])[0][0]
    snap = O._q(h, "SELECT owner, pct, cls FROM snap WHERE mint=? AND ts=?", (m, t1)) if t1 and now - t1 <= PRAG["top_max_d"] * D else []
    if snap:
        van = sum(p or 0 for _o, p, k in snap if k in vlasnici.IZVAN)
        c["ostalih"] = max(0.0, 100 - sum(p or 0 for _o, p, _k in snap)) / max(1.0, 100 - van)
        if c["nasi"] is None:      # only the largest were read: a match is a fact, no match is unknown and not zero
            t0 = O._q(h, "SELECT MAX(ts) FROM snap WHERE mint=? AND ts <= ?", (m, t1 - 6 * D))[0][0]
            bili = {o for (o,) in O._q(h, "SELECT owner FROM snap WHERE mint=? AND ts=?", (m, t0))} if t0 else set()
            nm = vlasnici.za_token(nasi, m)
            svi = [(nm[o][0], p or 0, nm[o][1] & vlasnici.DOBRI) for o, p, k in snap if o in nm and o in bili and k not in vlasnici.IZVAN
                   and (not c["mc"] or (p or 0) / 100 * c["mc"] >= PRAG["stvarni_usd"])]
            ok = [(o, p) for o, p, d in svi if d]
            kit = {o for o, _p, d in svi if not d} - {o for o, _p in ok}
            if kit:
                det["strpljivi"] = {"n": len(kit), "potpuno": False, "ts": t1}
            if ok:
                c["nasi"] = len({o for o, _p in ok})
                det["nasi"] = {"n": c["nasi"], "potpuno": False, "ts": t1, "udio": sum(p for _o, p in ok) / 100}
    # --- the top 10: fresh for two weeks; an address of a program is a pool only when that day's liquidity explains it
    p = iz.prof.get(m)
    c["top10_izvor"], dodano = p[1] if p else None, 0.0
    if p:
        r = O._q(h, "SELECT data FROM profile WHERE mint=? AND ts=?", (m, p[0]))
        dodano = _nije_pool(iz, m, p[0], O._f(((O._js(r[0][0], {}) or {}).get("shares") or {}).get("lp")) if r else None, c, x_con)
    for k, ok in (("top10", p and now - p[0] <= PRAG["top_max_d"] * D), ("top10_staro", p)):
        c[k] = min(100.0, p[1] + (dodano or 0.0)) if ok else None
    if c["top10"] is not None and dodano is None:
        c["strop"] = c["strop"] + ["rasporeno"]          # at least this much; it may be far more
    elif c["top10"] is not None:
        det["top10"] = {"v": c["top10"], "ts": p[0]}
    w = O._q(iz.con["dugo"], "SELECT day, n FROM praceno WHERE mint=? ORDER BY day DESC LIMIT 1", (m,))
    if w and now - w[0][0] <= 30 * D:
        det["zajednica"] = {"n": w[0][1], "ts": w[0][0]}
    if ver == 3:
        x = spominjanja.brojanja(x_con, m, now)
        if x:
            c["x_rast"], c["x_kolicina"] = x.pop("x_rast"), x.pop("x_kolicina")
            det["x"] = dict(x, stanje="brojano")
    return {k: (round(v, 8) if isinstance(v, float) else v) for k, v in c.items()}, det


def _cijeli(iz, m):
    """nizovi() with their whole history, for the numbers and the line of the token page."""
    q, k = O._q, iz.con
    return [("jup", q(k["public"], "SELECT ts, holders FROM coin_hist WHERE mint=?", (m,))),
            ("jup_dan", [(d * D + D // 2, n) for d, n in q(k["kvaliteta"], "SELECT dan, holderi FROM klasa_dan WHERE mint=?", (m,))]),
            ("gt", q(k["dugo"], "SELECT day, n FROM holder_info WHERE mint=?", (m,))),
            ("rc", q(k["midcap"], "SELECT ts, holders FROM safety WHERE mint=?", (m,)))]


# ---------- the daily pass ---------------------------------------------------------------------------------------------------------

def prolaz(now=None, path=None, p=None, log=print, rok_s=120, ver=None):
    """The daily pass of version 2 (3 with the X counts). The rules of failure are version 1's: a source that can not be
    read, or hardly any candidates, changes nothing and returns False."""
    now, ver = int(now or time.time()), ver or verzija()
    danas = O._datum(now).isoformat()
    con = O.connect(path)
    iz, t0 = None, time.monotonic()
    try:
        con.executescript(SCHEMA)
        if con.execute("SELECT 1 FROM dan WHERE dan=? AND verzija=? AND ulaz=1 LIMIT 1", (danas, ver)).fetchone():
            _reci(log, "danas već izračunato")
            return True
        p = dict(p or putevi())
        iz = O.Izvori(now, p)
        if not iz.lista["ok"] or not iz.clan:
            _reci(log, "popis tokena se ne može pročitati, ništa nije promijenjeno")
            return False
        prije_ts = O._kv(con, "sada2_ts") or 0
        svjez = now - prije_ts <= O.PRAG["staro_d"] * D
        fali = [k for k in O._kv(con, "izvori2") or () if iz.con.get(k) is None] if svjez else []
        if fali:
            _reci(log, f"nema baze {', '.join(fali)}, ništa nije promijenjeno")
            return False
        nasi = vlasnici.nasi_novcanici(p.get("wallets"), p.get("kol_db"), p.get("holderi"))
        q = "SELECT DISTINCT mint FROM dan WHERE ulaz=1 AND verzija=? AND dan >= ?"
        bivsi = {m for (m,) in con.execute(q, (ver, O._prije(danas, O.PRAG["prati_d"])))}
        lose = iz.nezdravi | set(iz.skriveni) | set(iz.vrata)
        svi = [m for m in dict.fromkeys(list(iz.clan) + iz.dug_popis) if m not in lose or m in iz.clan]
        iz.nedavni = {m for (m,) in con.execute(q, (ver, O._prije(danas, 7)))}
        iz.pamti = lambda m: O._pamti(con, m, izvor=False)
        iz.ucitaj(svi + sorted(bivsi))
        prije, sirovi = collections.defaultdict(dict), collections.defaultdict(list)
        for m, d, cj, s in con.execute("SELECT mint, dan, cinj, sirovo FROM dan WHERE verzija=? AND ulaz=1 AND dan > ? AND dan < ?",
                                       (ver, O._prije(danas, O.PRAG["glat_d"]), danas)):
            x = (O._js(cj, {}) or {}).get("liq")
            if x:
                prije[m][d] = x
            if s is not None:
                sirovi[m].append(s)
        bez, cinj, det = {}, {}, {}
        for m in svi:
            if time.monotonic() - t0 > rok_s:
                raise TimeoutError(f"prolaz traje dulje od {rok_s} s")
            k = O.uvjet(iz, m)
            if k:
                bez[m] = k
            else:
                cinj[m], det[m] = cinjenice(iz, m, prije[m], nasi, con, ver)
        if len(cinj) < O.PRAG["min_skup"]:
            _reci(log, f"premalo kandidata ({len(cinj)}), ništa nije promijenjeno")
            return False
        ref = {"stvarni": sorted([x["stvarni"] for x in [O._js(cj, {}) for (cj,) in con.execute(
            "SELECT cinj FROM dan WHERE verzija=? AND ulaz=1 AND dan > ? AND dan < ?", (ver, O._prije(danas, O.PRAG["ref_d"]), danas))]
            + list(cinj.values()) if x.get("stvarni") is not None])}
        bod = {m: bodovi(c, ref) for m, c in cinj.items()}
        udio = {k: sum(1 for b in bod.values() if b[k] is not None) / len(bod) for k in UDIO[ver]}
        akt = aktivni(O._kv(con, f"aktivni:{ver}"), udio)
        w = tezine({k for k, x in akt.items() if x["on"]}, ver)
        if not w:
            _reci(log, f"nema dovoljno podataka o holderima ni za jednu stavku, ništa nije promijenjeno: {json.dumps(udio)}")
            return False
        sredine = {k: statistics.median([b[k] for b in bod.values() if b[k] is not None] or [0.5]) for k in w}
        pres = {m: presudi(c, bod[m], w, sredine) for m, c in cinj.items()}
        n_oc = sum(1 for r in pres.values() if r["sirovo"] is not None)
        n_prije = con.execute("SELECT COUNT(*) FROM sada2 WHERE ocjena IS NOT NULL AND verzija=?", (ver,)).fetchone()[0] if svjez else 0
        if n_oc < max(O.PRAG["min_skup"], n_prije / 2):
            _reci(log, f"premalo tokena s podacima ({n_oc} od {len(cinj)}, prije {n_prije}), ništa nije promijenjeno")
            return False
        raz = razlozi({m: kandidati(c, bod[m], w, pres[m]) for m, c in cinj.items() if pres[m]["sirovo"] is not None})
        try:
            _spominjanja(iz, p, cinj, det, now, ver)
        except Exception as e:  # noqa: BLE001 - shown only, no points: the day's scores do not depend on it
            _reci(log, f"spominjanja se ne mogu pročitati ({type(e).__name__}), ostaju nepoznata")
        redovi, sada = [], []
        for m, c in cinj.items():
            r = pres[m]
            ocj = min(statistics.fmean(sirovi[m] + [r["sirovo"]]), r["granica"]) if r["sirovo"] is not None else None
            tr = O.trziste(iz, m)
            det[m].update(ne_znamo=r["popunjeno"], aktivni=sorted(w))
            zapis = dict(c, akt=sorted(w), popunjeno=r["popunjeno"], poznato=r["poznato"])
            redovi.append((m, danas, ver, "posao", 1, json.dumps(zapis), r["a"], r["b"], r["c"], r["d"], r["sirovo"], r["granica"], ocj,
                           r["povjerenje"], r["bez"], tr["px"], tr["mc"], tr["liq"], tr["vol"], tr["holderi"]))
            sada.append((m, ocj, r["povjerenje"], r["bez"], json.dumps(raz[m]) if ocj is not None else None, c.get("stvarni"), c["liq_r"], c["mc"],
                         danas, ver, json.dumps(det[m])))
        for m in sorted(bivsi - set(cinj)):
            tr = O.trziste(iz, m)
            redovi.append((m, danas, ver, "posao", 0, *[None] * 9, O.zasto_otisao(iz, m), tr["px"], tr["mc"], tr["liq"], tr["vol"], tr["holderi"]))
        sada += [(m, None, None, k, None, None, None, None, danas, ver, None) for m, k in bez.items()]
        bilo = (O._kv(con, "pokrivenost2") or {}) if svjez else {}
        bilo_dobro = bool(bilo.get("zadano")) and bilo.get("verzija") == ver
        dosta = n_oc >= PRAG["ocijenjeno_ostaje" if bilo_dobro else "ocijenjeno_min"] * len(cinj)
        pok = {"kandidata": len(cinj), "ocijenjeno": n_oc, "zadano": dosta, "aktivni": sorted(w), "verzija": ver,
               "rast_pravih": round(sum(1 for c in cinj.values() if c["rast_pravi"]) / len(cinj), 3),
               "udio": {k: round(x, 3) for k, x in udio.items()}, "nepotpuno": sum(1 for r in pres.values() if r["popunjeno"]),
               "x_do": max(((d.get("x") or {}).get("do") or 0 for d in det.values()), default=0) or None,
               "rast_izvor": dict(collections.Counter(c["rast_src"] or "nema" for c in cinj.values())), "bez": dict(collections.Counter(bez.values()))}
        con.executemany(f"INSERT OR IGNORE INTO dan ({', '.join(O.DAN)}) VALUES ({', '.join('?' * len(O.DAN))})", redovi)
        O._kv_put(con, f"aktivni:{ver}", akt)
        if dosta or not bilo_dobro:
            con.execute("DELETE FROM sada2")
            con.executemany("INSERT INTO sada2 VALUES (?,?,?,?,?,?,?,?,?,?,?)", sada)
            O._kv_put(con, "pokrivenost2", pok)
            O._kv_put(con, "sada2_ts", now)
        else:             # a thin day: the pages keep the last good one until it is too old, then there are no scores
            _reci(log, "premalo tokena s ocjenom, na stranicama ostaje zadnji dobar dan")
        O._kv_put(con, "izvori2", [k for k, c in iz.con.items() if c is not None])
        con.commit()
        _reci(log, f"verzija {ver}, {n_oc} ocijenjeno od {len(cinj)} kandidata, {time.monotonic() - t0:.1f} s")
        _reci(log, "pokrivenost: " + json.dumps(pok, ensure_ascii=False))
    except (sqlite3.Error, TimeoutError) as e:
        _reci(log, f"baza se ne može pročitati ({e}), ništa nije promijenjeno")
        return False
    finally:
        con.rollback()
        con.close()
        if iz is not None:
            iz.close()
    from kvaliteta import ocjena2_provjera
    try:
        ocjena2_provjera.provjere(now, path, p, log, ver)
    except Exception as e:  # noqa: BLE001 - extra: a failed check never costs the day's scores
        _reci(log, f"provjera nije uspjela ({type(e).__name__}: {e})")
    return True


def _spominjanja(iz, p, cinj, det, now, ver):
    """The mentions we hold, for the token page only; with the official counts those are shown instead."""
    klasa = [(m, s) for m, s, mc in O._q(iz.con["kvaliteta"], "SELECT mint, symbol, mcap FROM klasa") if (mc or 0) >= 1e6]
    x = spominjanja.iz_objava([{"mint": m, "symbol": (iz.clan.get(m) or {}).get("symbol")} for m in cinj], now, p.get("moc"), p.get("kol_db"), klasa)
    for m in cinj:
        if "x" not in det[m] and m in x:
            det[m]["x"] = x[m]


def dohvati_x(now=None, path=None, log=print):
    """The official X counts of the scored tokens, for tomorrow's pass. Nothing at all while the switch is off."""
    if not prekidaci.ukljucen("x_brojanje"):
        return 0
    now, p = int(now or time.time()), O.putevi()
    iz = O.Izvori(now, p)
    try:
        tok = [{"mint": m, "symbol": t.get("symbol"), "rodjen": iz.rodjen(m, t)[0]} for m, t in iz.clan.items() if O.uvjet(iz, m) is None]
        klasa = [(m, s) for m, s, mc in O._q(iz.con["kvaliteta"], "SELECT mint, symbol, mcap FROM klasa") if (mc or 0) >= 1e6]
    finally:
        iz.close()
    return spominjanja.prolaz(tok, now, path, log, klasa=klasa)


# ---------- the readers of the pages ----------------------------------------------------------------------------------------------------

def citaj(now=None, path=None):
    """As ocjena.citaj(), for version 2 / 3. Never raises."""
    prazno = {"svjeze": False, "zadano": False, "red": {}, "dan": None, "verzija": 2, "aktivni": [], "rast_pravih": 0, "x_do": None}
    con = O._ro(path or O.db_path())
    if con is None:
        return prazno
    try:
        now, ts = now or time.time(), O._kv(con, "sada2_ts") or 0
        pok = O._kv(con, "pokrivenost2") or {}
        prazno.update(aktivni=pok.get("aktivni") or [], rast_pravih=pok.get("rast_pravih") or 0, x_do=pok.get("x_do"))
        if not 0 <= now - ts + H <= O.PRAG["staro_d"] * D + H:
            return prazno
        red, ver = {}, 2
        for m, o, p, b, r, s, lq, mc, ver in con.execute("SELECT mint, ocjena, povjerenje, bez, razlozi, stvarni, liq, mc, verzija FROM sada2"):
            red[m] = {"ocjena": o, "povjerenje": p, "bez": b, "razlozi": O._js(r, []) or [], "trosak": None, "veza": -(s or 0.0), "liq": lq, "mc": mc}
        if not any(x["ocjena"] is not None for x in red.values()):
            return prazno
        return dict(prazno, svjeze=True, zadano=bool(pok.get("zadano")), red=red, dan=O._datum(ts).isoformat(), verzija=ver)
    except sqlite3.Error:
        return prazno
    finally:
        con.close()


def detalji(mint, now=None, path=None):
    """What we know about the holders of one token for its page, None without a fresh pass. Never raises."""
    con = O._ro(path or O.db_path())
    if con is None:
        return None
    try:
        now, ts = now or time.time(), O._kv(con, "sada2_ts") or 0
        if not 0 <= now - ts + H <= O.PRAG["staro_d"] * D + H:
            return None
        r = con.execute("SELECT detalji FROM sada2 WHERE mint=?", (mint,)).fetchone()
        return O._js(r[0]) if r else None
    except sqlite3.Error:
        return None
    finally:
        con.close()


def za_mjesta(now=None, path=None):
    """27.12. (vlasnik: "napravi rang na karticama"): {fact: {mint: value}} of the tokens of the last pass, for a place among
    them: "rast" the change of the number of holders in 30 days, "najveci" what the ten largest hold (%), "dob" the age in
    days. Only stored facts, as the page prints them; a token the pass refused is not in it. {} without a fresh pass."""
    con = O._ro(path or O.db_path())
    if con is None:
        return {}
    out = {"rast": {}, "najveci": {}, "dob": {}}
    try:
        now, ts = now or time.time(), O._kv(con, "sada2_ts") or 0
        if not 0 <= now - ts + H <= O.PRAG["staro_d"] * D + H:
            return {}
        for m, det, cj in con.execute("SELECT s.mint, s.detalji, d.cinj FROM sada2 s LEFT JOIN dan d ON d.mint=s.mint AND d.dan=s.dan AND "
                                      "d.verzija=s.verzija WHERE s.detalji IS NOT NULL"):
            det, cj = O._js(det, {}) or {}, O._js(cj, {}) or {}
            h = det.get("holderi") or {}
            for k, v in (("rast", h["n"] / h["p30"] - 1 if h.get("p30") else None), ("najveci", (det.get("top10") or {}).get("v")), ("dob", cj.get("dob"))):
                if v is not None:
                    out[k][m] = v
        return out
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def za_admina(path=None):
    """The owner's block: coverage, both orders side by side, the results of the checks."""
    con = O._ro(path or O.db_path())
    if con is None:
        return {}
    try:
        red = con.execute("SELECT s.mint, s.ocjena, s.razlozi, v.ocjena FROM sada2 s LEFT JOIN sada v ON v.mint=s.mint WHERE s.ocjena IS NOT NULL").fetchall()
        prva = {m: i for i, (m, _o) in enumerate(sorted(((x[0], x[3]) for x in red if x[3] is not None), key=lambda x: -x[1]), 1)}
        return {"ts": O._kv(con, "sada2_ts"), "pokrivenost": O._kv(con, "pokrivenost2"),
                "poredak": [{"mint": m, "ocjena": o, "razlozi": rijeci(O._js(r, [])), "v1": v, "v1_mjesto": prva.get(m)}
                            for m, o, r, v in sorted(red, key=lambda x: -x[1])],
                "test": [(t, v, d, O._js(r, {})) for t, v, d, r in con.execute(
                    "SELECT ts, vrsta, prozor_d, rez FROM test WHERE verzija IN (2, 3) ORDER BY vrsta='presuda' DESC, ts DESC LIMIT 12")]}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def v1_jos(now=None, path=None):
    """True while version 1 is still to be computed: always while it is shown, and PRAG["v1_jos_d"] days after."""
    if prekidaci.prikaz() != 2:
        return True
    con = O.connect(path)
    try:
        od = O._kv(con, "prikaz2_od")
        if not od:
            od = int(now or time.time())
            O._kv_put(con, "prikaz2_od", od)
            con.commit()
        return (now or time.time()) - od <= PRAG["v1_jos_d"] * D
    finally:
        con.close()
