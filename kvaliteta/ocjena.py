"""One quality score, 0-100, for the older and larger tokens of the app (25.12., vlasnik: "naći najbolju mjeru
likvidnosti, holdera i volumena, pa neku ocjenu ... dodati u tablicu, opisati kako je izračunata i poredati ih
automatski po toj ocjeni"). It describes a token's quality TODAY. It does not say how the price moves later: no text may
claim that until naprijed() below has shown it on days after the score was written down, and the owner has agreed.

    A survival      how long it has lived, the lowest value of the last 90 days, how calm the price is
    B way out       what selling a fixed amount would cost, and liquidity against the token's value
    C alive         the share of the last 90 days with real volume (days, never the amount)
    D ownership     the top 10 without pools and exchanges, and the trend of the holder count from ONE source

Only A has measured support (separately for its three facts, on past prices); B is arithmetic, C a description, D common
sense and unproven, so it counts least. Who is scored: a meme token on the list "Najveći" (ui/midcaplist.load(): it
passed the quality gate and the health rule), found healthy by kvaliteta/zdravlje.py, at least PRAG["min_d"] days old.
A staged or unhealthy token gets no row at all.

Unknown is unknown: without A, B or C there is no score. Without D the score is limited and marked, and the last known
reading keeps limiting it however old it is, so hiding the holders never pays. No gap is filled with a zero or with an
average. (The candle source leaves out a day without trading, so a missing day counts as one; but several missing days in
the middle of strong trading, or candles that end while the token trades, are a hole in OUR data and not zeros.)

A fact that is a place (age, lowest value, calm, liquidity against value) is a place among the facts of the last
PRAG["ref_d"] days of the whole set, not of one day's list; the number shown is the mean of the last PRAG["glat_d"]
daily results, under the limits of TODAY. So the list does not jump from day to day, but bad news is not smoothed: a
price far under its own level of the last 90 days is such a limit, from the first day on.

ocjena.db (OCJENA_DB, else DATA_DIR/ocjena.db, else the repo folder), one writer (this job), readers read-only:
    dan   one row per token and Zagreb day, written once and never changed: the facts (cinj), the parts, the number
          shown that day. ulaz=1: the token was a candidate that day; ulaz=0: it left the list, and its price, liquidity
          and volume are written for PRAG["prati_d"] more days, so the later test sees the losers too. verzija 0 = old
          holder readings copied once from holderi.db / midcap.db, never used for a score
    sada  what the pages read: the last pass, one row per token, the number or the reason why there is none
    test  results of the checks (unatrag, naprijed, and the one verdict: presuda);  kv  counters

25.12. (evening): the owner wants other facts (who holds it, not whether it can be sold), so there is a version 2 in
kvaliteta/ocjena2.py with its own rows of `dan` and its own table; it reuses the sources and the checks of this file. Which
one the pages show is "prikaz" in kvaliteta/config.json. This one stays as it was, for the comparison.

A change of any number below needs a new VERZIJA; versions are never mixed. The numbers live HERE and never appear in
a text a user reads. NOTHING that decides about a trade (demo or real), a follow list or a switch may read this file or
its database: tests/test_ocjena_offline.py scans the repository for it. No network, no paid call.

    python3 kvaliteta/ocjena.py prolaz    the daily pass (run_sched.py, 06:20 Zagreb and once after the first start)
    python3 kvaliteta/ocjena.py stanje    coverage, the first and last ten, the last test results
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import math
import os
import random
import sqlite3
import statistics
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py: ["kvaliteta/ocjena.py", "prolaz"])
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kvaliteta import vrata, zdravlje   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "ocjena: "
D, H = 86400, 3600
VERZIJA = 1

UDIO = {"a": 40, "b": 25, "c": 20, "d": 15}
PRAG = {
    "min_d": 60,               # younger tokens are not scored; also the fewest days of candles
    "prozor_d": 90,            # the window of the lowest value, calm and trading days
    "starost_max_d": 3 * 365,  # more age than this brings nothing
    "odrez": 0.30,             # one daily move counts at most this much for calm
    "min_pomaka": 20,          # fewer daily moves than this say nothing about calm
    "vol_pola": 10_000.0,      # a day under this is not a trading day, from here a half ...
    "vol_puno": 50_000.0,      # ... and from here a whole one (more brings nothing)
    "prodaja_usd": 5_000.0,    # the sale whose cost is estimated
    "trosak_dobro": 0.005, "trosak_lose": 0.05,
    "omjer_max": 0.10,         # liquidity over this share of the value brings nothing more
    "top10_dobro": 15.0, "top10_lose": 60.0,
    "trend_max": 0.05,         # holder change in 30 days, beyond it nothing more either way
    "trend_od_d": 21, "trend_do_d": 60,
    "liq_max_h": 24, "top10_max_d": 7, "svijece_max_d": 3, "holderi_max_d": 7, "zdravlje_max_h": 48,
    "trend_mirno_d": 10, "trend_min_dana": 3,   # the newest holder count: the middle of these days, a rise needs so many
    "rupa_d": 4,               # so many days in a row without a candle inside strong trading: a hole in the data
    "drugdje": 0.20, "drugdje_c": 0.7,   # the followed pool has under this share of all trading and looks dead: unknown
    "min_mc": 1.6e6, "ostaje_mc": 1.2e6, # scored from here (the list starts higher), and kept until here once scored
    "ref_d": 30, "glat_d": 7, "prati_d": 120,
    "min_skup": 15,            # places among fewer tokens than this mean nothing: no scores
    "pokrivenost": 0.60,       # under this share of candidates with A, B and C the list keeps its old order
    "staro_d": 3,              # sada older than this: the pages behave as if there were no scores
}
# the most a token may get, whatever its parts say
GRANICA = {"u_rukama": 35, "pad": 35, "slab_dio": 50, "print": 50, "bez_d": 70}
U_RUKAMA_PCT, SLAB = 70.0, 0.20
PAD_LOSE, PAD_DOBRO = 0.25, 0.60     # the price now against its usual level of the last 90 days

MLAD, NEMA, NEPROVJEREN, NIJE_MEME, PREMALEN = "premlad", "nema_podataka", "neprovjeren", "nije_meme", "premalen"
VISOKA, SREDNJA, NISKA = "visoka", "srednja", "niska"
# why there is no number (hr, en)
BEZ = {
    MLAD: ("Premlad za ocjenu", "Too young for a score"),
    NEMA: ("Nema dovoljno podataka", "Not enough data"),
    NEPROVJEREN: ("Nije provjeren", "Not checked"),
    NIJE_MEME: ("Nije meme coin", "Not a meme coin"),
    PREMALEN: ("Premalen za ocjenu", "Too small for a score"),
}
# the reasons (hr, en), {n} = a measured fact, never a threshold
RAZLOG = {
    "starost_g": ("Postoji već {n} g.", "Around for {n} years"),
    "starost_mj": ("Postoji već {n} mj.", "Around for {n} months"),
    "starost_barem_g": ("Postoji barem {n} g.", "Around for at least {n} years"),
    "starost_barem_mj": ("Postoji barem {n} mj.", "Around for at least {n} months"),
    "mlad": ("Još je mlad", "Still young"),
    "dno": ("Vrijednost se zadnja 3 mjeseca drži", "Has held its value for 3 months"),
    "dno_lose": ("Vrijednost mu je bila niža nego kod većine", "Its value was lower than most"),
    "mir": ("Cijena je mirnija nego kod većine", "Price is calmer than most"),
    "mir_lose": ("Cijena jako skače", "Price jumps a lot"),
    "prodaja": ("Lako se proda", "Easy to sell"),
    "prodaja_lose": ("Veća prodaja ruši cijenu", "A larger sale pushes the price down"),
    "volumen": ("Trguje se gotovo svaki dan", "Trades almost every day"),
    "volumen_lose": ("Mnogo dana gotovo bez trgovanja", "Many days with almost no trading"),
    "vlasnici": ("Vlasništvo je rašireno", "Ownership is spread out"),
    "vlasnici_lose": ("Nekoliko novčanika drži velik dio", "A few wallets hold a large part"),
    "trend": ("Broj holdera raste", "Holder count is growing"),
    "trend_lose": ("Broj holdera pada", "Holder count is falling"),
    "print": ("Kreator još može stvoriti nove tokene", "The creator can still make new tokens"),
    "bez_d": ("Ne znamo tko ga drži", "We do not know who holds it"),
    "pad_lose": ("Cijena mu je jako pala", "Its price has fallen a lot"),
}
# the same reasons for one narrow line of a list, the word that carries the meaning first
KRATKO = {
    "dno": ("Drži vrijednost", "Holds its value"),
    "dno_lose": ("Vrijedi manje od većine", "Worth less than most"),
    "mir": ("Mirnija cijena", "Calmer price"),
    "prodaja_lose": ("Teže se proda", "Harder to sell"),
    "volumen": ("Stalno se trguje", "Trades steadily"),
    "volumen_lose": ("Slabo se trguje", "Hardly trades"),
    "vlasnici_lose": ("Drži ga malo novčanika", "Held by few wallets"),
    "print": ("Može se izdati još", "More can be made"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS dan (mint TEXT, dan TEXT, verzija INTEGER, izvor TEXT, ulaz INTEGER, cinj TEXT, a REAL,
    b REAL, c REAL, d REAL, sirovo REAL, granica REAL, ocjena REAL, povjerenje TEXT, bez TEXT, px REAL, mc REAL,
    liq REAL, vol REAL, holderi INTEGER, PRIMARY KEY (mint, dan, verzija)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS dan_dan ON dan (dan, verzija);
CREATE TABLE IF NOT EXISTS sada (mint TEXT PRIMARY KEY, ocjena REAL, povjerenje TEXT, bez TEXT, razlozi TEXT,
    trosak REAL, liq REAL, mc REAL, dan TEXT, verzija INTEGER);
CREATE TABLE IF NOT EXISTS test (ts INTEGER, vrsta TEXT, verzija INTEGER, prozor_d INTEGER, rez TEXT);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
DAN = ("mint", "dan", "verzija", "izvor", "ulaz", "cinj", "a", "b", "c", "d", "sirovo", "granica", "ocjena",
       "povjerenje", "bez", "px", "mc", "liq", "vol", "holderi")


# ---------- small helpers -----------------------------------------------------------------------------------------------

def _f(x):
    try:
        x = float(x) if x is not None else None
    except (TypeError, ValueError):
        return None
    return x if x is None or math.isfinite(x) else None


def _poz(x):
    """A positive number or None: a zero price, liquidity or value of these sources means "unknown"."""
    x = _f(x)
    return x if x and x > 0 else None


def _u(x):
    return max(0.0, min(1.0, x))


def _js(x, d=None):
    try:
        return json.loads(x) if x else d
    except (TypeError, ValueError):
        return d


def _datum(ts):
    """The Zagreb date of a moment (the job's day is local, as in kvaliteta/dubina.py)."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.fromtimestamp(ts, ZoneInfo("Europe/Zagreb")).date()
    except Exception:  # noqa: BLE001 - no time zone data
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date()


def _prije(dan, d):
    return (dt.date.fromisoformat(dan) - dt.timedelta(days=d)).isoformat()


def db_path():
    if os.environ.get("OCJENA_DB"):
        return os.environ["OCJENA_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "ocjena.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def _ro(path, strogo=False):
    """A read-only connection, None for a missing or empty file. strogo (the daily pass): a file that is there and can
    not be read, locked or damaged, raises: it is a failure, never "no data". A page gets None instead."""
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1")
        return con
    except sqlite3.Error:
        if con is not None:
            con.close()
        if strogo:
            raise
        return None


def _q(con, sql, args=()):
    """Rows, [] without the database or the table. A source that is LOCKED raises: "busy" is not "no data"."""
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError as e:
        if "no such" in str(e):
            return []
        raise


# ---------- the facts (pure) ----------------------------------------------------------------------------------------------

def _rupe(v):
    """The days that are a hole in our data: PRAG["rupa_d"] or more in a row without a candle while the days before and
    after them were full trading days. v: {day: volume}."""
    dani, out = sorted(v), set()
    for i in range(1, len(dani)):
        x, y = dani[i - 1], dani[i]
        if y - x - 1 >= PRAG["rupa_d"] and min(statistics.median([v[d] for d in dani[max(0, i - 3):i]]),
                                               statistics.median([v[d] for d in dani[i:i + 3]])) >= PRAG["vol_puno"]:
            out.update(range(x + 1, y))
    return out


def iz_svijeca(redovi, do_dana, ponuda, px=None):
    """The facts of the daily candles [(day start, close, volume)] of ONE pool: complete days up to do_dana (day
    number, included), the last PRAG["prozor_d"]. ponuda: tokens in circulation (value now / price now) or None. px:
    the price now, so a fall of today is seen today. None when they cover fewer than PRAG["min_d"] days."""
    od = do_dana - PRAG["prozor_d"] + 1
    sve = {}
    for d, c, v in redovi:
        if int(d) // D <= do_dana and _poz(c):
            sve[int(d) // D] = (float(c), max(0.0, _f(v) or 0.0))
    s = {n: x for n, x in sve.items() if n >= od}
    if not s:
        return None
    prvi = max(od, min(sve))
    raspon = do_dana - prvi + 1 - sum(1 for n in _rupe({n: x[1] for n, x in sve.items()}) if n >= prvi)
    if raspon < PRAG["min_d"]:
        return None
    dani = sorted(s)
    med = [statistics.median([s[j][0] for j in (n - 1, n, n + 1) if j in s]) for n in dani]
    pom = [max(-PRAG["odrez"], min(PRAG["odrez"], math.log(s[n][0] / s[n - 1][0]))) for n in dani if n - 1 in s]
    korak = [0.0 if v < PRAG["vol_pola"] else 0.5 if v < PRAG["vol_puno"] else 1.0 for _c, v in s.values()]
    sred, sada = statistics.median(med), _poz(px) or med[-1]
    razina = math.exp(statistics.fmean(math.log(x) for x in med))   # it follows a new level slowly, without a jump
    dno = min(med + [sada])
    return {"dana": raspon, "zadnji": dani[-1], "c": sum(korak) / raspon,
            "bez_trg": 1 - sum(1 for k in korak if k) / raspon,
            "dno": dno * ponuda if ponuda else None, "razina": razina, "pad": sada / razina,
            "drzi": raspon >= PRAG["prozor_d"] and min(med[-1], sada) >= 0.8 * sred and dno >= 0.6 * sred,
            "nemir": statistics.pstdev(pom) if len(pom) >= PRAG["min_pomaka"] else None,
            "vol7": statistics.median([s[n][1] if n in s else 0.0 for n in range(do_dana - 6, do_dana + 1)])}


def trend(nizovi, now):
    """(change of the holder count scaled to 30 days, source) of the first series with two readings far enough apart.
    nizovi: [(source, [(ts, n)])] in order of trust; a source is never compared with another one. The newest count is
    the middle one of the last PRAG["trend_mirno_d"] days and a rise needs several such days, so holders bought or
    given away in the last days bring nothing; the older one is the middle one of the days around it."""
    for izvor, niz in nizovi:
        po = {}
        for t, n in sorted((int(t), int(n)) for t, n in niz if t and n and n > 0 and t <= now):
            po[t // D] = (t, n)                    # the last reading of a day
        niz = list(po.values())
        if not niz or now - niz[-1][0] > PRAG["holderi_max_d"] * D:
            continue
        novi = [x for x in niz if now - x[0] <= PRAG["trend_mirno_d"] * D]
        t1, n1 = (statistics.median(x[j] for x in novi) for j in (0, 1))
        stari = [x for x in niz if PRAG["trend_od_d"] * D <= t1 - x[0] <= PRAG["trend_do_d"] * D]
        if stari:
            sred = min(stari, key=lambda x: abs(t1 - x[0] - 30 * D))[0]
            oko = [x for x in stari if abs(x[0] - sred) <= 3 * D]
            t0, n0 = (statistics.median(x[j] for x in oko) for j in (0, 1))
            if n1 > n0 and len(novi) < PRAG["trend_min_dana"]:
                continue
            return (n1 / n0 - 1) * 30 * D / (t1 - t0), izvor
    return None, None


def trosak(liq):
    """The share lost to the price on one sale of a fixed amount (an estimate: exact only for a simple pool), None
    without a known liquidity (trade/cost.impact would silently assume one)."""
    from trade import cost
    liq = _poz(liq)
    return cost.impact(PRAG["prodaja_usd"], liq) if liq else None


SLABI = {"a": ("pad_lose", "mlad", "dno_lose", "mir_lose"), "b": ("prodaja_lose",), "c": ("volumen_lose",)}
CINJ_MJESTO = ("starost", "dno", "mir", "omjer")   # the facts that are places in the set


def mjesta(cinjenice):
    """{fact: sorted values} of the set the places are taken in."""
    return {k: sorted(c[k] for c in cinjenice if c.get(k) is not None) for k in CINJ_MJESTO}


def mjesto(ref, k, x):
    r = ref.get(k) or ()
    if x is None or not r:
        return None
    return (bisect.bisect_left(r, x) + bisect.bisect_right(r, x)) / 2 / len(r)


def _dio_d(top10, tr):
    """Part D. Without a trend the top 10 alone decides, but never better than with a holder count that stands still."""
    t = _u((PRAG["top10_lose"] - top10) / (PRAG["top10_lose"] - PRAG["top10_dobro"]))
    if tr is None:
        return min(t, (2 * t + 0.5) / 3)
    return (2 * t + _u((tr + PRAG["trend_max"]) / (2 * PRAG["trend_max"]))) / 3


def dijelovi(c, ref):
    """{"a", "b", "c", "d"}: each 0..1, None = not known. c: cinjenice() of one token."""
    v = c.get("c")
    a = [mjesto(ref, k, c.get(k)) for k in ("starost", "dno", "mir")]
    if v is None or None in a:
        a = None
    else:
        a = (a[0] + a[1] + min(a[2], v)) / 3   # a pool nobody trades in is not "calm"
    b, o = c.get("trosak"), mjesto(ref, "omjer", c.get("omjer"))
    if b is not None and o is not None:
        lo, hi = PRAG["trosak_dobro"], PRAG["trosak_lose"]
        b = (2 * _u(math.log(hi / b) / math.log(hi / lo)) + o) / 3
    else:
        b = None
    return {"a": a, "b": b, "c": v, "d": _dio_d(c["top10"], c.get("trend")) if c.get("top10") is not None else None}


def _zbroj(p):
    z = {k: x for k, x in p.items() if x is not None}
    return 100 * sum(UDIO[k] * x for k, x in z.items()) / sum(UDIO[k] for k in z)


def _rampa(x, lose, dobro, granica):
    """The limit of a bad fact: the whole one from `lose` on, none from `dobro` on, straight between them, so a fact on
    the edge does not throw the score up and down from day to day."""
    return granica + (100.0 - granica) * _u((x - lose) / (dobro - lose))


def presudi(c, ref):
    """One token's day: {"a".."d", "sirovo", "granica", "zasto" (code of the limit), "povjerenje", "bez"}."""
    p = dijelovi(c, ref)
    out = dict(p, sirovo=None, granica=None, zasto=None, povjerenje=None, bez=None)
    if None in (p["a"], p["b"], p["c"]):
        out["bez"] = NEMA
        return out
    out["sirovo"] = _zbroj(p)
    lim = [(100.0, None)]
    top = c["top10"] if c.get("top10") is not None else c.get("top10_staro")
    if top is not None:
        lim.append((_rampa(top, U_RUKAMA_PCT, PRAG["top10_lose"], GRANICA["u_rukama"]), "vlasnici_lose"))
    if c.get("pad") is not None:
        lim.append((_rampa(c["pad"], PAD_LOSE, PAD_DOBRO, GRANICA["pad"]), "pad_lose"))
    if p["d"] is None:
        lim.append((GRANICA["bez_d"], "bez_d"))
        if top is not None:     # the last known reading keeps limiting, however old it is
            lim.append((_zbroj(dict(p, d=_dio_d(top, None))), "bez_d"))
    slab = min("abc", key=lambda k: p[k])
    lim.append((_rampa(p[slab], SLAB, SLAB + 0.1, GRANICA["slab_dio"]), "slab_" + slab))
    if c.get("print"):
        lim.append((GRANICA["print"], "print"))
    g, zasto = min(lim, key=lambda x: x[0])
    out["granica"] = float(g)
    out["zasto"] = zasto if g < out["sirovo"] else "bez_d" if p["d"] is None else "print" if c.get("print") else None
    out["povjerenje"] = (NISKA if p["d"] is None else
                         VISOKA if c.get("trend") is not None and (c.get("dana") or 0) >= PRAG["prozor_d"] else SREDNJA)
    return out


def razlozi(c, p, ref):
    """2-3 [code, n]: a limit first, then the strongest facts, a weak one last."""
    m = {k: mjesto(ref, k, c.get(k)) for k in CINJ_MJESTO}
    dobri, losi = [], []

    def d(tez, kod, n=None):
        dobri.append((tez, kod, n))

    def l(tez, kod):  # noqa: E741
        losi.append((tez, kod))
    st = c.get("dob") or c["starost"]      # the real age; for the score more than a few years bring nothing
    srusen = (c.get("pad") or 1.0) < PAD_DOBRO
    pre = "starost_barem_" if c.get("barem") else "starost_"
    god = (pre + "g", int(st // 365)) if st >= 730 else (pre + "mj", int(st // 30.4))
    if st >= 365:
        d(UDIO["a"] * (0.4 + 0.5 * m["starost"]), *god)
    elif st < 180:
        l(UDIO["a"] * 0.6, "mlad")
    if (c.get("pad") or 1.0) <= 0.5:
        l(UDIO["a"] * 1.2, "pad_lose")
    if c.get("drzi") and m["dno"] >= 0.5:
        d(UDIO["a"] * m["dno"], "dno")
    elif m["dno"] < 0.25:
        l(UDIO["a"] * (0.7 - m["dno"]), "dno_lose")
    if m["mir"] >= 0.6 and p["c"] >= 0.5 and not srusen:
        d(UDIO["a"] * m["mir"] * 0.95, "mir")
    elif m["mir"] < 0.25:
        l(UDIO["a"] * (0.75 - m["mir"]), "mir_lose")
    if c["trosak"] <= 0.01:
        d(UDIO["b"] * 1.0, "prodaja")
    elif c["trosak"] >= 0.025:
        l(UDIO["b"] * 0.9, "prodaja_lose")
    if c["bez_trg"] <= 0.05 and p["c"] >= 0.5:
        d(UDIO["c"] * p["c"], "volumen")
    elif c["bez_trg"] >= 0.3:
        l(UDIO["c"] * 1.2, "volumen_lose")
    if p["d"] is not None:
        if c["top10"] <= 25:
            d(UDIO["d"] * 1.0, "vlasnici")
        elif c["top10"] >= 45:
            l(UDIO["d"] * 1.4, "vlasnici_lose")
        if (c.get("trend") or 0) >= 0.02:
            d(UDIO["d"] * 0.7, "trend")
        elif (c.get("trend") or 0) <= -0.02:
            l(UDIO["d"] * 0.7, "trend_lose")
    else:
        l(1000, "bez_d")
    if c.get("print"):
        l(900, "print")
    out = []
    losi.sort(key=lambda x: -x[0])
    if p["zasto"]:
        kod = p["zasto"]
        if kod.startswith("slab_"):      # the weak fact of that part, when one fact can be named
            kod = next((k for _t, k in losi if k in SLABI[kod[-1]]), None)
        if kod:
            out.append([kod, None])
            losi = [x for x in losi if x[1] != kod]
    # one good fact per part first, so the two are not both about the price
    dio = {"dno": "a", "mir": "a", "prodaja": "b", "volumen": "c", "vlasnici": "d", "trend": "d"}
    dobri.sort(key=lambda x: -x[0])
    vidjeno, prvi, drugi = set(), [], []
    for x in dobri:
        (drugi if dio.get(x[1], "a") in vidjeno else prvi).append(x)
        vidjeno.add(dio.get(x[1], "a"))
    n_dobrih = 3 - len(out) - (1 if losi else 0)
    out += [[k, n] for _t, k, n in (prvi + drugi)[:max(0, n_dobrih)]]
    if losi and len(out) < 3:
        out.append([losi[0][1], None])
    if len(out) < 2 and god[0] not in [k for k, _n in out]:
        out.append(list(god))
    return out


def rijeci(kodovi, lang="hr", kratko=False):
    """The reasons in words; kratko: the short ones for a line of a list."""
    j = 0 if lang == "hr" else 1
    return [((KRATKO.get(k) if kratko else None) or RAZLOG[k])[j].format(n=n) for k, n in kodovi or () if k in RAZLOG]


# ---------- the sources (read-only) -----------------------------------------------------------------------------------------

def putevi():
    from dugo import store as dstore
    from holderi import store as hstore
    from ui import coins, midcaplist
    from zapis import pisi
    p = midcaplist.paths()
    p.update(insajderi=None, kol=None, dugo=dstore.DB, holderi=hstore.db_path(), public=coins.DB,
             kvaliteta=vrata.db_path(), zapis=pisi.db_path())
    return p


class Izvori:
    """Everything one pass reads, each database opened read-only once. One that is there but can not be read raises
    (sqlite3.Error): the pass then changes nothing."""

    def __init__(self, now, p=None):
        from ui import midcaplist
        self.now, self.p = int(now), p or putevi()
        self.lista = midcaplist.load(self.now, self.p)
        self.con = {}
        try:
            for k in ("midcap", "dugo", "holderi", "public", "kvaliteta", "zapis"):
                self.con[k] = _ro(self.p.get(k), strogo=True)
            self._citaj()
        except BaseException:
            self.close()
            raise

    def _citaj(self):
        m, g = self.con["midcap"], self.con["dugo"]
        self.clan = {t["mint"]: t for t in self.lista["tokens"]}
        self.skriveni = {x["mint"]: x["kod"] for x in self.lista.get("skriveni") or ()}
        self.vrata = {k: v for k, v in _q(m, "SELECT mint, kod FROM vrata WHERE kod IS NOT NULL")}
        self.nezdravi = {k for (k,) in _q(m, "SELECT mint FROM zdravlje WHERE ishod=?", (zdravlje.NEZDRAV,))}
        self.mid = {r[0]: r[1:] for r in _q(m, "SELECT mint, id, dex, mcap, liq, vol24, last_ts, created_ts, symbol FROM tokens")}
        self.mid_fill = dict(_q(m, "SELECT mint, ts FROM fill_ts WHERE tbl='c1d'"))
        self.dug = {r[0]: r[1:] for r in _q(g, "SELECT mint, candles_ts, created_ts, liquidity, mcap, vol24, last_dex FROM tokens")}
        self.dug_ime = {r[0]: r[1:] for r in _q(g, "SELECT mint, symbol, name FROM tokens")}
        self.dug_popis = [k for (k,) in _q(g, "SELECT DISTINCT mint FROM snap WHERE day=(SELECT MAX(day) FROM snap)")]
        self.coins = {r[0]: dict(zip(("created", "floor", "audit", "liq", "updated", "organic", "traders24", "price", "mcap"), r[1:])) for r in
                      _q(self.con["public"], "SELECT mint, created, created_floor, audit, liq, updated, organic, traders24, price, mcap FROM coins")}
        self.meme = vrata.klase_za(list(self.clan) + self.dug_popis, self.p.get("kvaliteta"))
        self.klasa = {r[0]: r[1:] for r in _q(self.con["kvaliteta"], "SELECT mint, liq, traders24, ts FROM klasa")}
        if not self.meme and any(m in self.klasa for m in self.clan):     # that reader never raises
            raise sqlite3.OperationalError("kvaliteta.db se ne može pročitati")
        self.nedavni, self.pamti = set(), lambda m: None     # what ocjena.db remembers; prolaz() sets them

    def close(self):
        for c in self.con.values():
            if c is not None:
                c.close()

    def ucitaj(self, mints):
        """The rows read in bulk for the tokens of this pass."""
        from zapis import citaj
        ms = list(dict.fromkeys(mints))
        self.zap = citaj.za_tokene(ms, path=self.p["zapis"], now=self.now)
        if ms and not self.zap and _q(self.con["zapis"], "SELECT 1 FROM zapis LIMIT 1"):     # that reader never raises
            raise sqlite3.OperationalError("zapis tokena se ne može pročitati")
        self.prof = {}
        for i in range(0, len(ms), 500):
            dio = ms[i:i + 500]
            for m, ts, src, data in _q(self.con["holderi"], "SELECT mint, ts, src, data FROM profile WHERE mint IN "
                                       f"({','.join('?' * len(dio))}) ORDER BY ts", dio):
                x = _f((_js(data, {}) or {}).get("top10_ex"))
                if x is not None:
                    self.prof[m] = (ts, x, src)
        for m in ms:
            if m not in self.prof and self.pamti(m):      # holderi.db keeps six weeks, ocjena.db all of it
                self.prof[m] = self.pamti(m)

    def snimka(self, m):
        """(ts, price, value) of the collector's newest snapshot, or Nones."""
        r = self.mid.get(m)
        x = _q(self.con["midcap"], "SELECT ts, px, mc FROM snap WHERE id=? ORDER BY ts DESC LIMIT 1", (r[0],)) if r and r[0] is not None else []
        return x[0] if x else (None, None, None)

    def fdv(self, m):
        """True when only the fully diluted value is known: it is not the token's value and never used as one."""
        z = self.zap.get(m) or {}
        return z.get("mcap_kind") == "fdv" if z.get("mcap_kind") in ("mc", "fdv") else bool((self.clan.get(m) or {}).get("fdv_only"))

    def cijena_vrijednost(self, m):
        """(price, value) read together, no older than two days: their ratio is the number of tokens. The collector's
        snapshot may hold the fully diluted value, so it is not asked about a token whose real one is not known."""
        z = self.zap.get(m) or {}
        if _poz(z.get("price")) and _poz(z.get("mcap")) and z.get("mcap_kind") != "fdv" \
                and self.now - min(z.get("price_ts") or 0, z.get("mcap_ts") or 0) <= 12 * H \
                and abs((z.get("price_ts") or 0) - (z.get("mcap_ts") or 0)) <= H:
            return float(z["price"]), float(z["mcap"])
        if self.fdv(m):
            c = self.coins.get(m) or {}
            ts, px, mc = c.get("updated"), c.get("price"), c.get("mcap")
        else:
            ts, px, mc = self.snimka(m)
        if ts and self.now - ts <= 2 * D and _poz(px) and _poz(mc):
            return float(px), float(mc)
        return None, None

    def cijena(self, m, par=None):
        """The price now: the stored record, else the one the value was read with."""
        z = self.zap.get(m) or {}
        if _poz(z.get("price")) and self.now - (z.get("price_ts") or 0) <= 12 * H:
            return float(z["price"])
        return par

    def cijena_tada(self, m, t):
        """The token's price around the moment t from another source than the candles, or None."""
        r = self.mid.get(m)
        for con, sql, k in (("public", "SELECT ts, price FROM coin_hist WHERE mint=? AND ts BETWEEN ? AND ?", m),
                            ("midcap", "SELECT ts, px FROM snap WHERE id=? AND ts BETWEEN ? AND ?", r[0] if r else None)):
            x = [(abs(ts - t), float(p)) for ts, p in _q(self.con[con], sql, (k, int(t - D), int(t + D))) if _poz(p)] if k is not None else []
            if x:
                return min(x)[1]
        return None

    def promet24(self, m):
        """(24 h volume, True when it covers all pools), None when there is no fresh one."""
        z = self.zap.get(m) or {}
        if _f(z.get("vol24")) is not None and self.now - (z.get("vol24_ts") or 0) <= D:
            return float(z["vol24"]), z.get("vol24_kind") == "all"
        t = self.clan.get(m) or {}
        if _f(t.get("vol24")) is not None and self.now - (t.get("last_ts") or 0) <= D:
            return float(t["vol24"]), t.get("vol24_kind") == "all"
        return None, False

    def likvidnost(self, m):
        """(liquidity of ALL pools, source) from Jupiter's figure, None when none is fresh. One pool is never used."""
        z = self.zap.get(m) or {}
        zd = (self.clan.get(m) or {}).get("zdravlje") or {}
        k, c = self.klasa.get(m) or (None, None, None), self.coins.get(m) or {}
        for izvor, x, ts in (("zapis", z.get("liq") if z.get("liq_kind") == "all" else None, z.get("liq_ts")),
                             ("zdravlje", zd.get("liq"), zd.get("jup_ts")), ("klasa", k[0], k[2]),
                             ("coins", c.get("liq"), c.get("updated"))):
            if _poz(x) and ts and 0 <= self.now - ts <= PRAG["liq_max_h"] * H:
                return float(x), izvor
        return None, None

    def liq_tjedan(self, m):
        """{day: liquidity of all pools} of the last week from the public list's history (Jupiter)."""
        po = collections.defaultdict(list)
        for ts, x in _q(self.con["public"], "SELECT ts, liq FROM coin_hist WHERE mint=? AND ts >= ?", (m, self.now - 7 * D)):
            if _poz(x):
                po[_datum(ts).isoformat()].append(float(x))
        return {d: statistics.median(v) for d, v in po.items()}

    def svijece(self, m):
        """[(source, last complete day, [(day start, close, volume)], when read)] of the two daily series, each fresh."""
        out = []
        dug = self.dug.get(m) or (None,) * 6
        for izvor, con, sql, fetch in (
                ("c1d", "midcap", "SELECT ts, c, v FROM c1d WHERE token=? AND ts >= ? ORDER BY ts", self.mid_fill.get(m)),
                ("dugo", "dugo", "SELECT day, c, v FROM candles WHERE mint=? AND day >= ? ORDER BY day", dug[0])):
            r = _q(self.con[con], sql, (m, self.now - (PRAG["prozor_d"] + 10) * D))
            if not r:
                continue
            fetch = min(fetch or r[-1][0], self.now)
            if self.now - fetch <= PRAG["svijece_max_d"] * D:
                out.append((izvor, int(fetch) // D - 1, r, fetch))   # the day of the read was not over yet
        return out

    def rodjen(self, m, t):
        """(birth, True when it is only "at least this old")."""
        r = (t or {}).get("created_ts")
        c = self.coins.get(m) or {}
        barem = bool(c.get("floor"))
        if not r and c.get("created"):
            r = zdravlje._iso(c["created"])
        if r and barem:   # the source's dates end there: an older pool is proof of an older token
            mid, dug = self.mid.get(m), self.dug.get(m)
            r = min([r] + [x for x in ((mid or (None,) * 7)[6], (dug or (None,) * 2)[1]) if x and x > 0])
        return (r, barem) if r and 0 < r <= self.now else (None, False)

    def holderi(self, m):
        pub = _q(self.con["public"], "SELECT ts, holders FROM coin_hist WHERE mint=? AND ts >= ?", (m, self.now - 70 * D))
        gt = _q(self.con["dugo"], "SELECT day, n FROM holder_info WHERE mint=? AND day >= ?", (m, self.now - 70 * D))
        rc = _q(self.con["midcap"], "SELECT ts, holders FROM safety WHERE mint=? AND ts >= ?", (m, self.now - 70 * D))
        return [("jup", pub), ("gt", gt), ("rc", rc)]

    def sigurnost(self, m):
        """{"print": both sources say new tokens can be made, "lp": locked liquidity %} (stored; lp brings no points)."""
        r = _q(self.con["midcap"], "SELECT mint_auth, lp_locked FROM safety WHERE mint=? ORDER BY ts DESC LIMIT 1", (m,))
        a = _js((self.coins.get(m) or {}).get("audit"), {}) or {}
        return {"print": bool(r and r[0][0] and a.get("mintAuthorityDisabled") is False), "lp": r[0][1] if r else None}


def cinjenice(iz, m, liq_prije=()):
    """The facts of one token of the list (None = not known). liq_prije: its liquidity on earlier days of the week."""
    now, t = iz.now, iz.clan.get(m) or {}
    rod, barem = iz.rodjen(m, t)
    px, mc = iz.cijena_vrijednost(m)
    ponuda = mc / px if px and mc else None
    px = iz.cijena(m, px)
    mc = ponuda * px if ponuda else None
    v24, svi_pool = iz.promet24(m)
    f, drugdje = None, False
    for izvor, dan, r, citano in iz.svijece(m):
        x = iz_svijeca(r, dan, ponuda, px)
        if not x or dan - x["zadnji"] > PRAG["svijece_max_d"] and not (v24 is not None and v24 < PRAG["vol_pola"]):
            continue                                  # the candles ended, but not because nobody trades
        zadnja = _poz(r[-1][1])
        if px and zadnja and not 1 / 3 <= zadnja / px <= 3 and now // D - r[-1][0] // D <= 3:
            tada = iz.cijena_tada(m, min(r[-1][0] + D, citano))      # a real jump, or the candles of something else?
            if not tada or not 1 / 3 <= zadnja / tada <= 3:
                continue
        if f is None or x["dana"] > f["dana"]:
            f = dict(x, svijece=izvor)
            # nearly all the trading is in pools these candles do not see: how often it trades is not known
            drugdje = bool(svi_pool and v24 >= PRAG["vol_puno"] and x["c"] < PRAG["drugdje_c"]
                           and max(_f(y[2]) or 0.0 for y in r[-2:]) < PRAG["drugdje"] * v24)
    f = f or {}
    if drugdje:
        f.update(c=None, bez_trg=None)
    liq, liq_src = iz.likvidnost(m)
    povijest = dict(iz.liq_tjedan(m), **dict(liq_prije))
    danas = _datum(now).isoformat()
    povijest.pop(danas, None)
    liq_r = min(liq, statistics.median(list(povijest.values()) + [liq])) if liq else None
    fdv = iz.fdv(m)
    # liquidity against the usual value, when that was higher: a price that collapsed must not make this look better
    vrijednost = max(mc, f.get("razina", 0.0) * ponuda) if mc else None if fdv else _poz(t.get("mcap"))
    tr, tr_src = trend(iz.holderi(m), now)
    p = iz.prof.get(m)
    sig = iz.sigurnost(m)
    zd = t.get("zdravlje") or {}
    nem = f.get("nemir")
    c = {"starost": min((now - rod) / D, PRAG["starost_max_d"]) if rod else None, "barem": barem,
         "dob": (now - rod) / D if rod else None, "mc": mc, "pad": f.get("pad"), "drugdje": drugdje,
         "dno": f.get("dno"), "drzi": f.get("drzi"), "mir": -nem if nem is not None else None, "c": f.get("c"),
         "bez_trg": f.get("bez_trg"), "dana": f.get("dana"), "svijece": f.get("svijece"), "vol7": f.get("vol7"),
         "liq": liq, "liq_src": liq_src, "liq_r": liq_r, "trosak": trosak(liq_r),
         "omjer": min(PRAG["omjer_max"], liq_r / vrijednost) if liq_r and vrijednost else None,
         "top10": p[1] if p and now - p[0] <= PRAG["top10_max_d"] * D else None,
         "top10_staro": p[1] if p else None, "top10_src": p[2] if p else None, "top10_ts": p[0] if p else None,
         "trend": tr, "trend_src": tr_src, "print": sig["print"],
         # stored from the first day, no points in this version
         "lp": sig["lp"], "dex": (iz.mid.get(m) or (None,) * 2)[1], "organska": zd.get("ocjena"), "organski_udio": zd.get("udio"),
         "trgovaca": zd.get("trg24"), "fdv": fdv}
    return {k: (round(v, 8) if isinstance(v, float) else v) for k, v in c.items()}


def trziste(iz, m):
    """{"px", "mc", "liq", "vol", "holderi"} now, for the later test; None where there is no fresh reading."""
    z, now = iz.zap.get(m) or {}, iz.now
    svjez = lambda ts, h: bool(ts) and now - ts <= h * H   # noqa: E731
    out = dict.fromkeys(("px", "mc", "liq", "vol", "holderi"))
    if svjez(z.get("price_ts"), 48):
        out["px"] = _poz(z.get("price"))
    if svjez(z.get("mcap_ts"), 48):
        out["mc"] = _poz(z.get("mcap"))
    if out["px"] is None:
        ts, px, mc = iz.snimka(m)
        if svjez(ts, 48):
            out["px"], out["mc"] = _poz(px), out["mc"] or (None if iz.fdv(m) else _poz(mc))
    v24, _svi = iz.promet24(m)      # a series that ended while the token trades says nothing about its volume
    niz = [x for x in iz.svijece(m) if x[1] - x[2][-1][0] // D <= PRAG["svijece_max_d"] or (v24 is not None and v24 < PRAG["vol_pola"])]
    if niz:
        _s, dan, r, _c = max(niz, key=lambda x: x[2][-1][0])
        if out["px"] is None and dan - r[-1][0] // D <= 3:
            out["px"] = _poz(r[-1][1])
        v = {int(x[0]) // D: _f(x[2]) or 0.0 for x in r}
        out["vol"] = statistics.median([v.get(d, 0.0) for d in range(dan - 6, dan + 1)])
    out["liq"] = iz.likvidnost(m)[0]
    if svjez(z.get("holders_ts"), 72):
        out["holderi"] = z.get("holders")
    return out


# ---------- the daily pass ---------------------------------------------------------------------------------------------------

def _reci(log, t):
    log(PREFIX + t)


def _kv(con, k, d=None):
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return _js(r[0], d) if r else d


def _kv_put(con, k, v):
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v, ensure_ascii=False)))


def uvjet(iz, m):
    """The code why a token is not a candidate, None = it is. Never asked for a token that looks staged."""
    t = iz.clan.get(m)
    klasa = iz.meme.get(m) or {}
    ime = iz.dug_ime.get(m) or (None, None)
    if vrata.meme_dokaz(dict(klasa, mint=m, symbol=klasa.get("symbol") or (t or {}).get("symbol") or ime[0],
                             name=klasa.get("name") or ime[1])) is False:
        return NIJE_MEME
    if t is None:
        return NEPROVJEREN
    z = t.get("zdravlje") or {}
    if z.get("ishod") != zdravlje.ZDRAV or not z.get("jup_ts") or iz.now - z["jup_ts"] > PRAG["zdravlje_max_h"] * H:
        return NEPROVJEREN
    # the list "Najveći" starts higher than this, so a token at its edge has a number whichever side it is on today
    mc = _poz(t.get("mcap"))
    if mc is None:
        return NEMA
    if mc < PRAG["ostaje_mc" if m in iz.nedavni else "min_mc"]:
        return PREMALEN
    rod, _b = iz.rodjen(m, t)
    if rod is None:
        return NEMA
    return MLAD if iz.now - rod < PRAG["min_d"] * D else None


def zasto_otisao(iz, m):
    """Why a token that was scored is no longer a candidate: its verdict, or that it is only out of our size."""
    if m in iz.nezdravi:
        return "nezdrav"
    if m in iz.vrata:
        return iz.vrata[m]
    if m in iz.skriveni:
        return iz.skriveni[m]
    if m in iz.clan:
        return uvjet(iz, m) or "?"
    mc = (iz.mid.get(m) or (None,) * 3)[2]
    return "izvan_gore" if (mc or 0) >= 150e6 else "izvan"


def _povijest(con, iz, log):
    """Once: the old holder readings, before holderi.store.prune removes them (verzija 0, never scored)."""
    if _kv(con, "povijest") or iz.con["holderi"] is None:
        return
    red = {}
    for m, ts, src, data in _q(iz.con["holderi"], "SELECT mint, ts, src, data FROM profile ORDER BY ts"):
        d = _js(data, {}) or {}
        red.setdefault((m, _datum(ts).isoformat()), {}).update(
            top10=_f(d.get("top10_ex")), top10_src=src, hhi=d.get("hhi"), insajderi=d.get("insider_ex"),
            burze=(d.get("shares") or {}).get("exchange"))
    for m, ts, top10, n, lp in _q(iz.con["midcap"], "SELECT mint, ts, top10, holders, lp_locked FROM safety ORDER BY ts"):
        red.setdefault((m, _datum(ts).isoformat()), {}).update(top10_rc=top10, holderi_rc=n, lp=lp)
    con.executemany("INSERT OR IGNORE INTO dan (mint, dan, verzija, izvor, ulaz, cinj) VALUES (?,?,0,'povijest',0,?)",
                    [(m, d, json.dumps(c)) for (m, d), c in red.items()])
    _kv_put(con, "povijest", {"ts": iz.now, "n": len(red)})
    _reci(log, f"prepisano {len(red)} starih dnevnih očitanja holdera")


def _pamti(con, m, izvor=True):
    """(ts, top 10, source) of the newest reading in our own rows, for a token holderi.db no longer has one of. izvor: the
    figure as the source gave it; False = with what version 2 added to it."""
    for dan, cj in con.execute("SELECT dan, cinj FROM dan WHERE mint=? AND cinj IS NOT NULL ORDER BY dan DESC, verzija DESC", (m,)):
        c = _js(cj, {}) or {}
        x = _f(c.get("top10") if c.get("top10") is not None else c.get("top10_staro"))
        if izvor and c.get("top10_izvor") is not None:
            x = _f(c["top10_izvor"])
        if x is not None:
            ts = c.get("top10_ts") or int(dt.datetime.fromisoformat(dan + "T12:00:00+00:00").timestamp())
            return ts, x, c.get("top10_src")
    return None


def prolaz(now=None, path=None, p=None, log=print, rok_s=60):
    """The daily pass. True when there is nothing more to do today. A source that is locked, damaged or gone since the
    last pass, or a list with hardly any candidates, leaves everything as it was (one transaction) and returns False:
    the scheduler tries again."""
    now = int(now or time.time())
    danas = _datum(now).isoformat()
    con = connect(path)
    iz = None
    t0 = time.monotonic()
    try:
        if con.execute("SELECT 1 FROM dan WHERE dan=? AND verzija=? AND ulaz=1 LIMIT 1", (danas, VERZIJA)).fetchone():
            _reci(log, "danas već izračunato")
            return True
        iz = Izvori(now, p)
        if not iz.lista["ok"] or not iz.clan:
            _reci(log, "popis tokena se ne može pročitati, ništa nije promijenjeno")
            return False
        prije_ts = _kv(con, "sada_ts") or 0
        if now - prije_ts <= PRAG["staro_d"] * D:
            fali = [k for k in _kv(con, "izvori") or () if iz.con.get(k) is None]
            if fali:
                _reci(log, f"nema baze {', '.join(fali)}, ništa nije promijenjeno")
                return False
        _povijest(con, iz, log)
        con.commit()
        bivsi = {m for (m,) in con.execute("SELECT DISTINCT mint FROM dan WHERE ulaz=1 AND verzija=? AND dan >= ?",
                                           (VERZIJA, _prije(danas, PRAG["prati_d"])))}
        lose = iz.nezdravi | set(iz.skriveni) | set(iz.vrata)
        svi = [m for m in dict.fromkeys(list(iz.clan) + iz.dug_popis) if m not in lose or m in iz.clan]
        iz.nedavni = {m for (m,) in con.execute("SELECT DISTINCT mint FROM dan WHERE ulaz=1 AND verzija=? AND dan >= ?",
                                                (VERZIJA, _prije(danas, 7)))}
        iz.pamti = lambda m: _pamti(con, m)
        iz.ucitaj(svi + sorted(bivsi))
        prije = collections.defaultdict(dict)       # the measured liquidity of the earlier days of this week
        sirovi = collections.defaultdict(list)
        for m, d, cj, s in con.execute("SELECT mint, dan, cinj, sirovo FROM dan WHERE verzija=? AND ulaz=1 AND dan > ? AND dan < ?",
                                       (VERZIJA, _prije(danas, PRAG["glat_d"]), danas)):
            x = (_js(cj, {}) or {}).get("liq")
            if x:
                prije[m][d] = x
            if s is not None:
                sirovi[m].append(s)
        bez, cinj = {}, {}
        for m in svi:
            if time.monotonic() - t0 > rok_s:
                raise TimeoutError(f"prolaz traje dulje od {rok_s} s")
            k = uvjet(iz, m)
            if k:
                bez[m] = k
            else:
                cinj[m] = cinjenice(iz, m, prije[m])
        stari = [_js(cj, {}) for (cj,) in con.execute(
            "SELECT cinj FROM dan WHERE verzija=? AND ulaz=1 AND dan > ? AND dan < ?", (VERZIJA, _prije(danas, PRAG["ref_d"]), danas))]
        ref = mjesta(stari + list(cinj.values()))
        presude = {m: presudi(c, ref) for m, c in cinj.items()}
        n_oc = sum(1 for r in presude.values() if r["sirovo"] is not None)
        n_prije = con.execute("SELECT COUNT(*) FROM sada WHERE ocjena IS NOT NULL AND verzija=?", (VERZIJA,)).fetchone()[0] \
            if now - prije_ts <= PRAG["staro_d"] * D else 0
        if n_oc < max(PRAG["min_skup"], n_prije / 2):
            _reci(log, f"premalo tokena s podacima ({n_oc} od {len(cinj)} kandidata, prije {n_prije}, bez ocjene "
                       f"{dict(collections.Counter(bez.values()))}), ništa nije promijenjeno")
            return False
        redovi, sada = [], []
        for m, c in cinj.items():
            r = presude[m]
            ocj = min(statistics.fmean(sirovi[m] + [r["sirovo"]]), r["granica"]) if r["sirovo"] is not None else None
            tr = trziste(iz, m)
            redovi.append((m, danas, VERZIJA, "posao", 1, json.dumps(c), r["a"], r["b"], r["c"], r["d"], r["sirovo"],
                           r["granica"], ocj, r["povjerenje"], r["bez"], tr["px"], tr["mc"], tr["liq"], tr["vol"], tr["holderi"]))
            sada.append((m, ocj, r["povjerenje"], r["bez"], json.dumps(razlozi(c, r, ref)) if ocj is not None else None,
                         c["trosak"], c["liq_r"], c["mc"], danas, VERZIJA))
        for m in sorted(bivsi - set(cinj)):
            tr = trziste(iz, m)
            redovi.append((m, danas, VERZIJA, "posao", 0, None, None, None, None, None, None, None, None, None,
                           zasto_otisao(iz, m), tr["px"], tr["mc"], tr["liq"], tr["vol"], tr["holderi"]))
        sada += [(m, None, None, k, None, None, None, None, danas, VERZIJA) for m, k in bez.items()]
        pok = pokrivenost(cinj, redovi, bez)
        con.executemany(f"INSERT OR IGNORE INTO dan ({', '.join(DAN)}) VALUES ({', '.join('?' * len(DAN))})", redovi)
        con.execute("DELETE FROM sada")
        con.executemany("INSERT INTO sada VALUES (?,?,?,?,?,?,?,?,?,?)", sada)
        _kv_put(con, "pokrivenost", pok)
        _kv_put(con, "sada_ts", now)
        _kv_put(con, "izvori", [k for k, c in iz.con.items() if c is not None])
        con.commit()
        _reci(log, f"{pok['ocijenjeno']} ocijenjeno od {pok['kandidata']} kandidata, bez ocjene {pok['bez']}, bivših "
                   f"{len(bivsi - set(cinj))}, {time.monotonic() - t0:.1f} s")
        _reci(log, "pokrivenost: " + json.dumps(pok, ensure_ascii=False))
    except sqlite3.Error as e:
        _reci(log, f"baza se ne može pročitati ({e}), ništa nije promijenjeno")
        return False
    finally:
        con.rollback()
        con.close()
        if iz is not None:
            iz.close()
    try:                       # the checks are extra: their failure never costs the day's scores
        provjere(now, path, p, log)
    except Exception as e:  # noqa: BLE001
        _reci(log, f"provjera ocjene nije uspjela ({type(e).__name__}: {e})")
    return True


def pokrivenost(cinj, redovi, bez):
    """The counts the shares of the parts wait for: how many candidates have each fact."""
    n = len(cinj)
    po = {k: sum(1 for c in cinj.values() if c.get(k) is not None) for k in
          ("starost", "dno", "mir", "c", "liq", "omjer", "top10", "trend", "lp", "organska", "trgovaca")}
    abc = sum(1 for r in redovi if r[4] and None not in (r[6], r[7], r[8]))
    dana = sorted(c["dana"] for c in cinj.values() if c.get("dana"))
    return {"kandidata": n, "ocijenjeno": sum(1 for r in redovi if r[12] is not None), "abc": abc,
            "zadano": bool(n >= PRAG["min_skup"] and abc >= PRAG["pokrivenost"] * n), "cinjenice": po,
            "dana_medijan": statistics.median(dana) if dana else None,
            "liq_izvor": dict(collections.Counter(c["liq_src"] or "nema" for c in cinj.values())),
            "trend_izvor": dict(collections.Counter(c["trend_src"] or "nema" for c in cinj.values())),
            "top10_izvor": dict(collections.Counter((c["top10_src"] if c["top10"] is not None else None) or "nema" for c in cinj.values())),
            "svijece": dict(collections.Counter(c["svijece"] or "nema" for c in cinj.values())),
            "drugdje": sum(1 for c in cinj.values() if c.get("drugdje")), "fdv": sum(1 for c in cinj.values() if c.get("fdv")),
            "bez": dict(collections.Counter(bez.values()))}


# ---------- does a higher score hold up better later (stored, never read by anything that trades) ---------------------------
# The rule was written on 25.12.2026, before any result: "keeps its X better" may be said for X only with at least three
# windows apart, 40 tokens, under a fifth unknown, an interval above zero and a better order than size alone. The weekly
# results are only progress. The verdict falls ONCE for each window, on a day fixed here, and its interval is wider
# because six questions are asked at once (three outcomes, two windows): looking every week until something passes would
# find a "pass" in pure luck. A pass is one line for the owner; no text changes by itself.
PROLAZ = {"prozora": 3, "tokena": 40, "nepoznato": 0.20}
PRESUDA = {30: 120, 90: 300}      # window: days after the first scored day when its verdict falls
REP, REP_PRESUDA = 0.05, 0.05 / 6
IZGUBLJEN = ("nezdrav", vrata.BEZ_TRGOVANJA, vrata.TANKA_LIKVIDNOST)


def _rang(xs):
    red = sorted(range(len(xs)), key=lambda i: xs[i])
    out, i = [0.0] * len(xs), 0
    while i < len(red):
        j = i
        while j + 1 < len(red) and xs[red[j + 1]] == xs[red[i]]:
            j += 1
        for k in range(i, j + 1):
            out[red[k]] = (i + j) / 2
        i = j + 1
    return out


def rang_korelacija(xs, ys):
    if len(xs) < 5:
        return None
    a, b = _rang(xs), _rang(ys)
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb) if va and vb else None


def _prosjek(slike, i):
    """Mean rank correlation of column i with the outcome (the last column) over the pictures."""
    k = [x for x in (rang_korelacija([r[i] for r in s], [r[-1] for r in s]) for s in slike) if x is not None]
    return statistics.fmean(k) if k else None


def _interval(slike, n=200, seme=7, rep=REP):
    """The interval of _prosjek for the score, tokens AND days drawn again. rep: the share left out on each side.
    slike: [[(mint, score, ..., outcome)]]."""
    rg, out = random.Random(seme), []
    svi = sorted({r[0] for s in slike for r in s})
    for _ in range(n):
        tez = collections.Counter(rg.choices(svi, k=len(svi)))
        x = _prosjek([[r for r in s for _k in range(tez[r[0]])] for s in rg.choices(slike, k=len(slike))], 1)
        if x is not None:
            out.append(x)
    out.sort()
    return [round(out[int(rep * (len(out) - 1))], 3), round(out[int((1 - rep) * (len(out) - 1))], 3)] if len(out) >= 20 else None


def naprijed(con, prozor, danas, verzija=VERZIJA, rep=REP, polja=None, dodatno=None, smije=None):
    """(polja: {outcome: its SQL}; dodatno(day) -> {mint: {name: number}} compared on the same rows, information only;
    smije(day): False = a day that may not be mixed with the others.) The real check, on frozen rows: the score of a day against the price, volume and liquidity prozor days later. A
    token that left as unhealthy or dead is lost, one without a reading is unknown (its share is printed)."""
    dani = [d for (d,) in con.execute("SELECT DISTINCT dan FROM dan WHERE verzija=? AND ulaz=1 AND ocjena IS NOT NULL AND dan <= ? "
                                      "ORDER BY dan", (verzija, _prije(danas, prozor))) if smije is None or smije(d)]
    ulazi = []
    for d in dani:
        if not ulazi or d >= _prije(ulazi[-1], -7):
            ulazi.append(d)
    out = {"prozor_d": prozor, "ulaza": len(ulazi)}
    if not ulazi:
        return out
    prozora = 1 + (dt.date.fromisoformat(ulazi[-1]) - dt.date.fromisoformat(ulazi[0])).days // prozor
    for ime, polje in (polja or {"px": "px", "vol": "vol", "liq": "liq"}).items():
        slike, nep, izg, uk, tokeni = [], 0, 0, 0, set()
        uz = collections.defaultdict(list)
        for d in ulazi:
            cilj = _prije(d, -prozor)
            kraj = {}
            for m, dd, x, bez in con.execute(f"SELECT mint, dan, {polje}, bez FROM dan WHERE verzija=? AND dan BETWEEN ? AND ? ORDER BY dan",
                                             (verzija, cilj, _prije(cilj, -2))):
                if m not in kraj or kraj[m][0] is None:
                    kraj[m] = (x, bez)
            s = []
            for m, o, x0, mc, liq, cj in con.execute(f"SELECT mint, ocjena, {polje}, mc, liq, cinj FROM dan WHERE verzija=? AND dan=? "
                                                     "AND ulaz=1 AND ocjena IS NOT NULL", (verzija, d)):
                if not _poz(x0):
                    continue
                uk += 1
                tokeni.add(m)
                x, bez = kraj.get(m) or (None, None)
                if bez in IZGUBLJEN:
                    izg, y = izg + 1, -1.0
                elif x is None:
                    nep += 1
                    continue
                else:
                    y = x / x0 - 1
                s.append((m, o, mc or 0.0, (_js(cj, {}) or {}).get("starost") or 0.0, liq or 0.0, y))
            if len(s) >= 5:
                slike.append(s)
                jos = dodatno(d) if dodatno else {}
                for k in sorted({k for x in jos.values() for k in x}):
                    uz[k].append([(z[0], jos[z[0]][k], z[-1]) for z in s if (jos.get(z[0]) or {}).get(k) is not None])
        r = {"n": uk, "tokena": len(tokeni), "izgubljeno": izg, "nepoznato": round(nep / uk, 3) if uk else None, "prozora": prozora}
        if slike:
            r.update({k: (None if v is None else round(v, 3)) for k, v in
                      (("ocjena", _prosjek(slike, 1)), ("velicina", _prosjek(slike, 2)), ("starost", _prosjek(slike, 3)),
                       ("likvidnost", _prosjek(slike, 4)))})
            r["interval"] = _interval(slike, 200 if rep >= REP else 1000, rep=rep)
            tr = [sorted(s, key=lambda z: -z[1]) for s in slike if len(s) >= 6]
            if tr:
                r["gornja_trecina"] = round(statistics.median([z[-1] for s in tr for z in s[:len(s) // 3]]), 3)
                r["donja_trecina"] = round(statistics.median([z[-1] for s in tr for z in s[-(len(s) // 3):]]), 3)
        r["prolazi"] = bool(prozora >= PROLAZ["prozora"] and len(tokeni) >= PROLAZ["tokena"] and r["nepoznato"] is not None
                            and r["nepoznato"] < PROLAZ["nepoznato"] and (r.get("interval") or [0])[0] > 0
                            and r["ocjena"] is not None and r["ocjena"] > (r["velicina"] if r["velicina"] is not None else 0))
        if uz:
            r["usporedba"] = {k: x if x is None else round(x, 3) for k, x in ((k, _prosjek(v, 1)) for k, v in uz.items())}
        out[ime] = r
    return out


def unatrag(iz, prozor):
    """Looking back, only parts A and C (there is no history of B and D), a picture every 30 days on the candles of
    tokens we still hold: survivors, so too rosy, and it says nothing about the whole score. Halves apart."""
    slike = []
    niz = {}
    for m, t in iz.clan.items():
        if uvjet(iz, m) not in (None, MLAD):
            continue
        rod, _b = iz.rodjen(m, t)
        px, mc = iz.cijena_vrijednost(m)
        kand = [(len(r), fetch, r) for fetch, r in (
            (iz.mid_fill.get(m), _q(iz.con["midcap"], "SELECT ts, c, v FROM c1d WHERE token=? ORDER BY ts", (m,))),
            ((iz.dug.get(m) or (None,))[0], _q(iz.con["dugo"], "SELECT day, c, v FROM candles WHERE mint=? ORDER BY day", (m,)))) if r]
        if rod and px and mc and kand:
            _n, fetch, r = max(kand, key=lambda x: x[0])
            niz[m] = (rod, mc / px, int(min(fetch or r[-1][0], iz.now)) // D - 1, r)
    zadnji = iz.now // D - 1
    for k in range(12):
        e = zadnji - prozor - 30 * k
        c, y = {}, {}
        for m, (rod, pon, kraj, r) in niz.items():
            if e + prozor > kraj or e * D - rod < PRAG["min_d"] * D:
                continue
            f = iz_svijeca(r, e, pon)
            po = {int(x[0]) // D: x[1] for x in r}
            p0 = next((po[d] for d in range(e, e - 4, -1) if _poz(po.get(d))), None)
            p1 = next((po[d] for d in range(e + prozor, e + prozor - 4, -1) if _poz(po.get(d))), None)
            if f and f["nemir"] is not None and f["dno"] and p0:
                c[m] = {"starost": min((e * D - rod) / D, PRAG["starost_max_d"]), "dno": f["dno"], "mir": -f["nemir"], "c": f["c"]}
                y[m] = p1 / p0 - 1 if p1 else -1.0       # no trade in four days at the end = lost
        if len(c) < PRAG["min_skup"]:
            continue
        ref = mjesta(c.values())
        s = []
        for m, x in c.items():
            a = (mjesto(ref, "starost", x["starost"]) + mjesto(ref, "dno", x["dno"]) + min(mjesto(ref, "mir", x["mir"]), x["c"])) / 3
            s.append((m, UDIO["a"] * a + UDIO["c"] * x["c"], x["starost"], y[m]))
        slike.append(s)
    out = {"prozor_d": prozor, "slika": len(slike), "tokena": len({r[0] for s in slike for r in s})}
    pola = len(slike) // 2
    for ime, dio in (("novija", slike[:pola]), ("starija", slike[pola:])):
        if dio:
            x, st = _prosjek(dio, 1), _prosjek(dio, 2)
            out[ime] = {"a_i_c": x and round(x, 3), "starost": st and round(st, 3), "interval": _interval(dio, 100)}
    return out


def provjere(now, path=None, p=None, log=print):
    """Looking back once per version (again while there was nothing to look at); forward once a week, from the 30th day
    on; the verdict of each window once, on its day."""
    con = connect(path)
    danas = _datum(now).isoformat()
    try:
        ima = {w for w, x in con.execute("SELECT prozor_d, rez FROM test WHERE vrsta='unatrag' AND verzija=?", (VERZIJA,))
               if (_js(x, {}) or {}).get("slika")}
        fali = [w for w in (30, 90) if w not in ima]
        if fali:
            iz = Izvori(now, p)
            try:
                iz.ucitaj(iz.clan)
                rez = [unatrag(iz, w) for w in fali]
            finally:
                iz.close()
            for r in rez:
                if not r["slika"]:
                    _reci(log, f"unatrag {r['prozor_d']} dana: još nema dovoljno povijesti, ponovno sutra")
                    continue
                con.execute("INSERT INTO test VALUES (?,?,?,?,?)", (now, "unatrag", VERZIJA, r["prozor_d"], json.dumps(r)))
                _reci(log, "unatrag, samo dijelovi A i C: " + json.dumps(r))
            con.commit()
        zadnji = con.execute("SELECT MAX(ts) FROM test WHERE vrsta='naprijed' AND verzija=?", (VERZIJA,)).fetchone()[0]
        prvi = con.execute("SELECT MIN(dan) FROM dan WHERE verzija=? AND ocjena IS NOT NULL", (VERZIJA,)).fetchone()[0]
        if prvi and prvi <= _prije(danas, 30) and now - (zadnji or 0) >= 7 * D - 2 * H:
            for w in (30, 90):
                r = naprijed(con, w, danas)
                if not r["ulaza"]:
                    continue
                con.execute("INSERT INTO test VALUES (?,?,?,?,?)", (now, "naprijed", VERZIJA, w, json.dumps(r)))
                _reci(log, "naprijed (samo tijek, nije presuda): " + json.dumps(r))
            con.commit()
        for w, d in PRESUDA.items():
            if not prvi or prvi > _prije(danas, d) or con.execute(
                    "SELECT 1 FROM test WHERE vrsta='presuda' AND verzija=? AND prozor_d=?", (VERZIJA, w)).fetchone():
                continue
            kraj = _prije(prvi, -d)        # the rows up to the fixed day, whenever the job really ran
            r = dict(naprijed(con, w, kraj, rep=REP_PRESUDA), dan=kraj)
            con.execute("INSERT INTO test VALUES (?,?,?,?,?)", (now, "presuda", VERZIJA, w, json.dumps(r)))
            prosli = [k for k in ("px", "vol", "liq") if (r.get(k) or {}).get("prolazi")]
            _reci(log, f"PRESUDA, {w} dana: " + (f"PROLAZI za {', '.join(prosli)}, tekst mijenja samo vlasnik" if prosli else "ne prolazi"))
            _reci(log, "presuda: " + json.dumps(r))
            con.commit()
    finally:
        con.close()


# ---------- the reader of the pages ----------------------------------------------------------------------------------------

def citaj(now=None, path=None):
    """{"svjeze": bool, "zadano": may the list be sorted by the score, "red": {mint: {"ocjena", "povjerenje", "bez",
    "razlozi", "trosak", "liq", "mc"}}}. Never raises; without a fresh pass svjeze is False and red empty."""
    prazno = {"svjeze": False, "zadano": False, "red": {}, "dan": None}
    con = _ro(path or db_path())
    if con is None:
        return prazno
    try:
        now = now or time.time()
        ts = _kv(con, "sada_ts") or 0
        if not 0 <= now - ts + H <= PRAG["staro_d"] * D + H:
            return prazno
        red = {m: {"ocjena": o, "povjerenje": p, "bez": b, "razlozi": _js(r, []) or [], "trosak": t,
                   "veza": t if t is not None else 1.0, "liq": lq, "mc": mc} for
               m, o, p, b, r, t, lq, mc in con.execute("SELECT mint, ocjena, povjerenje, bez, razlozi, trosak, liq, mc FROM sada "
                                                       "WHERE verzija=?", (VERZIJA,))}
        pok = _kv(con, "pokrivenost") or {}
        if not any(x["ocjena"] is not None for x in red.values()):
            return prazno
        return {"svjeze": True, "zadano": bool(pok.get("zadano")), "red": red, "dan": _datum(ts).isoformat(), "verzija": VERZIJA}
    except sqlite3.Error:
        return prazno
    finally:
        con.close()


def za_admina(path=None):
    """{"pokrivenost", "test": [(ts, vrsta, prozor_d, result)]} for the owner's block of the method page."""
    con = _ro(path or db_path())
    if con is None:
        return {}
    try:
        return {"ts": _kv(con, "sada_ts"), "pokrivenost": _kv(con, "pokrivenost"),
                "test": [(t, v, w, _js(r, {})) for t, v, w, r in
                         con.execute("SELECT ts, vrsta, prozor_d, rez FROM test WHERE verzija=? ORDER BY vrsta='presuda' DESC, ts DESC LIMIT 8", (VERZIJA,))]}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def stanje(path=None, log=print):
    a = za_admina(path)
    if not a.get("ts"):
        _reci(log, "još nema izračuna")
        return
    _reci(log, f"zadnji izračun {_datum(a['ts'])}: " + json.dumps(a["pokrivenost"], ensure_ascii=False))
    con = _ro(path or db_path())
    try:
        r = con.execute("SELECT s.mint, s.ocjena, s.povjerenje, d.a, d.b, d.c, d.d, s.razlozi FROM sada s JOIN dan d ON d.mint=s.mint "
                        "AND d.dan=s.dan AND d.verzija=s.verzija WHERE s.ocjena IS NOT NULL ORDER BY s.ocjena DESC").fetchall()
    finally:
        con.close()
    for x in r[:10] + r[max(10, len(r) - 10):]:
        dj = " ".join("-" if v is None else f"{100 * v:.0f}" for v in x[3:7])
        _reci(log, f"  {x[1]:.0f} {x[0]} ({x[2]}) dijelovi {dj}: {', '.join(rijeci(_js(x[7], [])))}")
    for t, v, w, rez in a["test"]:
        _reci(log, f"{v} {w} d ({_datum(t)}): {json.dumps(rez)}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ocjena kvalitete starijih i većih tokena. Samo naše baze, bez mreže.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prolaz", help="dnevni izračun")
    sub.add_parser("stanje", help="pokrivenost, prvih i zadnjih deset, rezultati provjera")
    a = ap.parse_args(argv)
    if a.cmd == "stanje":
        stanje()
        from kvaliteta import ocjena2_provjera
        ocjena2_provjera.stanje()
        return 0
    try:
        os.nice(10)
    except OSError:
        pass
    from kvaliteta import ocjena2     # version 2 on its own: a failure of one never stops the other
    ok = []
    for f in ([prolaz] if ocjena2.v1_jos() else []) + [ocjena2.prolaz]:
        try:
            ok.append(bool(f()))
        except Exception as e:  # noqa: BLE001
            print(f"ocjena: {type(e).__name__}: {e}"[:300], flush=True)
            ok.append(False)
    try:
        ocjena2.dohvati_x()           # paid and off: nothing happens without the owner's switch
    except Exception as e:  # noqa: BLE001
        print(f"spominjanja: {type(e).__name__}"[:200], flush=True)
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())
