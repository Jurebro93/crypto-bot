"""The 20 memecoins the app shows (28.12., vlasnik: "Cilj je sada strogo filtrirati da ostane top 20 meme coinova"): a short list that changes slowly, in
place of every token the collector holds. The collector, the quality score, the demo, the learning, the alerts and the public pages keep their
own wide sets: nothing that trades, scores, learns or is public reads this file (tests/test_top20_offline.py).

    mjesta()              {mint: row}: status u20 | klupa | van, place, code of the reason, since when, volume of a usual day, warning
    popis()               the rows of the 20, in order
    samo20(tokens)        only the tokens that are among the 20, for a list read elsewhere (the screens go through ui/midcaplist)
    promjena(), izasli()  the last day the list changed; who left and why
    razlog(kod, lang)     the reason in words

    python3 kvaliteta/top20.py prolaz | stanje

The rule (its numbers are in PRAG and never in a text a user reads; how it was measured: 128 tokens, 7 dates of 2026):
  asked    every Solana memecoin the lists may show (the quality gate, the health rule), of any value, and everyone in the 20 or near it
  volume   the usual day of all exchanges together: the weaker of two medians, the last 30 days and the last 7
  against  too little volume; too small a value; little volume that also falls much faster than the others'; a volume the exchanges we know do
           not confirm; traded for less than three months; nearly everything in ten wallets; nobody has measured it for a month
  at once  it moved to another network, its price crashed, or the gate or the health rule hides it
  order    the place by volume and the place by value added up. 20 are the list, the next ten the bench ("klupa")
  slow     in: 7 days in a row among the first 20 while there is room, or among the first 15 when it is full (the weakest one leaves); out: 7
           days in a row behind place 25 or with a reason against it. Fewer than 20 good ones: a shorter list, nobody comes in to fill it

The job (run_sched.py, a look every 3 hours): one /coins/markets call a day for all candidates; the last 100 days of a token once (at most NAJVISE
calls a pass, the 20 first), and again only when days are missing; one list of ids a week, read once more the next day when it says that a token moved;
once a week which exchanges report the volume of the 20 and the bench (28.12.: the 100 with the largest volume, out of the coin's own answer; the list of all
of them needs a higher plan from 20 January 2027). A token without an id is measured by its trading on the chain, one with an id only by
the source: its chain volume is a small part and would look like a crash. A day is judged only when most of the tokens that need a past have
one and a reading of that day; anything else changes nothing. Until the first judged day the list is the one of top20_pocetak.json (decided by
hand from the same rule on 28 December), which the readers also use while there is no database.

top20.db (TOP20_DB, else DATA_DIR/top20.db): one writer (this job), readers read-only, nothing is ever deleted. The volumes come through a licensed
source: drawn on pages with its credit, never sent out through our own API or an export.
"""
import argparse
import datetime as dt
import functools
import json
import math
import os
import sqlite3
import sys
import time
import urllib.error
from statistics import median

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from event_calendar import http   # noqa: E402
from kvaliteta import dubina, vrata, zdravlje   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POCETAK = os.path.join(ROOT, "kvaliteta", "top20_pocetak.json")
CG = "https://api.coingecko.com/api/v3"
D, H = 86400, 3600
U20, KLUPA, VAN = "u20", "klupa", "van"

PRAG = {
    "promet": 200e3,         # $ of a usual day, all exchanges together
    "vrijednost": 5e6,       # tokens on the market x price
    "pada": 0.6,             # "falls much faster than the others": its change of volume under this part of the middle one ...
    "pada_do": 1e6,          # ... asked only of a volume under this (the fall alone announced nothing)
    "grupa_od": 20e3,        # who trades less than this does not count in the middle change
    "poznato": 0.10,         # the exchanges we know and the chain account for at least this part of the volume
    "dob_d": 90,             # days of trading: with fewer there is nothing to compare a month with
    "srusio": 0.25,          # the price under this part of its own usual one of 90 days
    "top10": 80.0,           # % held by the ten largest wallets, without pools, exchanges and tokens that are not on the market
}
MJESTA, KLUPA_DO, PRVIH, IZLAZ, ZAREDOM, ODJEDNOM = 20, 30, 15, 25, 7, 5
DANA_30, DANA_7, DANA_60 = 25, 5, 30     # of the 30 / 7 / 60 days so many must have been read
UDIO = 0.8                  # of the asked tokens so many must have come back
NAJVISE, NAJVISE_DAN = 15, 60            # calls a pass and a day, whatever fails
RAZMAK_S, TTL, POVIJEST_D = 2.0, 3600, 100
KRIVO = (ValueError, TypeError, KeyError, AttributeError)      # an answer of a strange form
TJEDAN_S = 7 * D - 12 * H   # "once a week" of a job that looks every 3 hours
OPREZ_D = 60                # a warning written by hand is shown this long; then its facts have to be read again
SKRIVEN_S = 6 * H           # the gate must have refused a token this long: one bad reading takes nobody off the list
BEZ_D = 30                  # days without a single reading of a token that was measured before
KONACNO = (401, 403, 404, 429)     # answers of the paid address that the public one is not asked about once more
PONOC_S = H                 # the last price before midnight is a close while it is no older than this; the collector reads one every few minutes

MALO, MALEN, PADA, SUMNJIV, MLAD, RUKE = "malo_prometa", "premala_vrijednost", "promet_pada", "nevjerojatan_promet", "premlad", "drzi_ih_malo"
SRUSIO, PRESELIO, SLABIJI, BEZ = "srusio_se", "preselio", "slabiji", "bez_podataka"
RAZLOG = {   # words, never numbers
    MALO: ("Premalo se trguje.", "Too little trading."),
    MALEN: ("Premalen je za ovaj popis.", "Too small for this list."),
    PADA: ("Malo se trguje, a promet mu pada puno brže nego drugima.", "It trades little, and its trading falls much faster than the others'."),
    SUMNJIV: ("Brojci o njegovu prometu ne vjerujemo.", "We do not believe its trading figure."),
    MLAD: ("Premlad je: trguje se manje od tri mjeseca.", "Too young: it has traded for less than three months."),
    RUKE: ("Gotovo sve tokene drži nekoliko novčanika.", "A few wallets hold almost all of the tokens."),
    SRUSIO: ("Cijena mu se srušila.", "Its price has crashed."),
    PRESELIO: ("Preselio se na drugu mrežu.", "It has moved to another network."),
    SLABIJI: ("Drugi se više trguju i više vrijede.", "Others trade more and are worth more."),
    BEZ: ("Nemamo svježe podatke o njemu.", "We have no fresh data on it."),
}


def razlog(kod, lang="hr"):
    """The reason in words, also for the codes of the gate and of the health rule; "" for an unknown one."""
    r = RAZLOG.get(kod) or vrata.RAZLOG.get(kod) or zdravlje.RAZLOG.get(kod)
    return (r[0] if lang == "hr" else r[1]) if r else ""


# ---------- the rule (pure) ------------------------------------------------------------------------------------------------

def mjera(r, t):
    """What the stored days {day number: (volume, value, price)} of a token say on day t; a fact with too few days is None."""
    def niz(od, do, i):
        return [r[d][i] for d in range(od, do + 1) if d in r and r[d][i] is not None]
    v30, v7, v60, mc, px, sada = niz(t - 29, t, 0), niz(t - 6, t, 0), niz(t - 89, t - 30, 0), niz(t - 6, t, 1), niz(t - 89, t, 2), niz(t - 1, t, 2)
    mjesec = median(v30) if len(v30) >= DANA_30 else None
    prije = median(v60) if len(v60) >= DANA_60 else None
    zadnji = max((d for d in r if d <= t and r[d][0] is not None), default=None)
    return {"mjesec": mjesec, "promet": min(mjesec, median(v7)) if mjesec is not None and len(v7) >= DANA_7 else None,
            "omjer": mjesec / prije if mjesec is not None and prije else None, "vrijednost": median(mc) if len(mc) >= DANA_7 else None,
            "bez": zadnji is not None and t - zadnji >= BEZ_D,
            # two readings in a row: one wrong price must not throw anybody out at once
            "pao": len(sada) == 2 and len(px) >= DANA_60 * 2 and max(sada) < PRAG["srusio"] * median(px)}


def kodovi(x, c, grupa, t):
    """(every reason against a token on day t, the one to be said first; does it leave at once). x: mjera(); c: what else we know of it
    (kandidati()); grupa: the middle change of volume of all."""
    z = [PRESELIO] if c.get("preselio") else []
    z += [c["skriven"]] if c.get("skriven") else []
    z += [SRUSIO] if x["pao"] else []
    odmah = bool(z)
    # a member is doubted only when two weekly readings agree; who wants to come in needs one good reading
    p = c.get("poznato") or ()
    if p and p[0] < PRAG["poznato"] and (c.get("status") != U20 or len(p) > 1 and p[1] < PRAG["poznato"]):
        z.append(SUMNJIV)
    # without a date of our own: the source's past of it begins too late
    dana = (t + 1) - c["rodjen"] / D if c.get("rodjen") else t + 1 - c["prvi"] if c.get("prvi") else PRAG["dob_d"]
    if dana < PRAG["dob_d"]:
        z.append(MLAD)
    v = x["promet"]
    if v is not None and v < PRAG["pada_do"] and grupa and x["omjer"] is not None and x["omjer"] < PRAG["pada"] * grupa:
        z.append(PADA)
    if v is not None and v < PRAG["promet"]:
        z.append(MALO)
    if x["vrijednost"] is not None and x["vrijednost"] < PRAG["vrijednost"]:
        z.append(MALEN)
    if c.get("top10") is not None:
        n = 1 - min(1.0, c.get("optjecaj") or 1.0)      # what the source does not count as being on the market is locked or the team's
        if n < 1 and (c["top10"] - 100 * n) / (1 - n) >= PRAG["top10"]:
            z.append(RUKE)
    return z + ([BEZ] if x["bez"] else []), odmah


def rang(xs):
    """{mint: place} of [(mint, volume, value)]: both places added up; with the same sum the larger volume."""
    po = [{x[0]: k for k, x in enumerate(sorted(xs, key=lambda x: (-x[i], x[0])))} for i in (1, 2)]
    return {m: k for k, m in enumerate(sorted(po[0], key=lambda m: (po[0][m] + po[1][m], po[0][m])), 1)}


def slika(dani, kand, t):
    """({mint: (place or None, [reasons], leaves at once)} on day t, {mint: mjera()}). A token nothing speaks against but whose volume or value
    is not known is left out: that day changes nothing for it."""
    x = {m: mjera(dani.get(m) or {}, t) for m in kand}
    g = [v["omjer"] for v in x.values() if v["omjer"] is not None and v["mjesec"] >= PRAG["grupa_od"]]
    z = {m: kodovi(x[m], c, median(g) if g else None, t) for m, c in kand.items()}
    mj = rang([(m, x[m]["promet"], x[m]["vrijednost"]) for m in kand if not z[m][0] and None not in (x[m]["promet"], x[m]["vrijednost"])])
    return {m: (mj.get(m), *z[m]) for m in kand if z[m][0] or m in mj}, x


def korak(st, sl, danas, ceka=()):
    """One judged day, in place. st: {mint: row of the table stanje}; sl: slika(); danas: the date a change carries; ceka: tokens that may not
    come in yet. -> [(mint, "u" | "van", code)]"""
    prom = []

    def mj(m):
        return (sl.get(m) or (None,))[0] or 99
    for m in sl:
        r = st.setdefault(m, {"mint": m, "simbol": None, "status": VAN, "mjesto": None, "kod": None, "od": None, "d20": 0, "d15": 0, "losih": 0})
        r["d20"] = r["d20"] + 1 if mj(m) <= MJESTA else 0
        r["d15"] = r["d15"] + 1 if mj(m) <= PRVIH else 0
        r["losih"] = r["losih"] + 1 if mj(m) > IZLAZ else 0
    na = {m for m, r in st.items() if r["status"] == U20}

    def van(m):
        na.discard(m)
        st[m].update(status=VAN, od=danas, d20=0, d15=0, losih=0)
        prom.append((m, "van", (sl[m][1] or [SLABIJI])[0]))

    def ulaz(m):
        na.add(m)
        st[m].update(status=U20, od=danas, losih=0)
        prom.append((m, "u", None))
    odmah = {m for m in na & set(sl) if sl[m][2]}
    if len(odmah) > ODJEDNOM:        # so many on one day is a source that broke, not the tokens: they wait their seven days
        odmah = set()
    for m in sorted(na & set(sl)):
        if m in odmah or st[m]["losih"] >= ZAREDOM:
            van(m)
    for m in sorted((m for m in sl if m not in na and m not in ceka and st[m]["d20"] >= ZAREDOM), key=mj):
        slab = max(na & set(sl), key=lambda k: (mj(k), k), default=None)
        if len(na) < MJESTA:
            ulaz(m)
        elif st[m]["d15"] >= ZAREDOM and slab and mj(slab) > mj(m):
            van(slab)
            ulaz(m)
    for m, (k, z, _o) in sl.items():
        if m in na:
            st[m]["kod"] = None
        elif not z and k <= KLUPA_DO:
            st[m].update(status=KLUPA, kod=None)
        else:
            st[m].update(status=VAN, kod=(z or [SLABIJI])[0], mjesto=None)
    # a member that could not be judged keeps its place among the others
    for k, m in enumerate(sorted(na, key=lambda m: (mj(m) if m in sl else st[m]["mjesto"] or 99, st[m]["mjesto"] or 99)), 1):
        st[m]["mjesto"] = k
    for k, m in enumerate(sorted((m for m in sl if st[m]["status"] == KLUPA), key=mj), MJESTA + 1):
        st[m]["mjesto"] = k
    return prom


# ---------- top20.db -------------------------------------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS kljuc (mint TEXT PRIMARY KEY, cg TEXT, preselio INTEGER DEFAULT 0, optjecaj REAL, prvi INTEGER, pitan INTEGER);
CREATE TABLE IF NOT EXISTS dan (mint TEXT, dan INTEGER, vol REAL, mc REAL, px REAL, izvor TEXT, PRIMARY KEY (mint, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS potvrda (mint TEXT, ts INTEGER, udio REAL, PRIMARY KEY (mint, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS stanje (mint TEXT PRIMARY KEY, simbol TEXT, status TEXT NOT NULL, mjesto INTEGER, kod TEXT, od TEXT, d20 INTEGER DEFAULT 0,
    d15 INTEGER DEFAULT 0, losih INTEGER DEFAULT 0, promet REAL, promet_dan INTEGER);
CREATE TABLE IF NOT EXISTS promjena (dan TEXT, mint TEXT, smjer TEXT, kod TEXT, PRIMARY KEY (dan, mint, smjer)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
# kljuc: the source's id of an address, preselio = how many lists in a row said that the coin lives elsewhere now (2: it moved), the part of all tokens that
#        is on the market, the first day the source holds and when its past was last asked for
# dan: a finished UTC day as a number (days since 1970), izvor "svi" (all exchanges) or "lanac"
# potvrda: udio None = it answered and named no exchange, or in a strange form: asked again the next day
# stanje: od = the date it came in, or left; None = it was never on the list. d20 / d15 / losih: days in a row
STUPCI = ("mint", "simbol", "status", "mjesto", "kod", "od", "d20", "d15", "losih", "promet", "promet_dan")


def db_path():
    if os.environ.get("TOP20_DB"):
        return os.environ["TOP20_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "top20.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.execute("PRAGMA journal_mode=WAL")      # the pages never wait for the job
    con.executescript(SCHEMA)
    return con


def _ro(path=None):
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _kv(con, k, v=None):
    if v is not None:
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, str(v)))
        return v
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return int(r[0]) if r else None


# ---------- the readers (never raise) ----------------------------------------------------------------------------------------

@functools.lru_cache(1)
def pocetak():
    """The list the app starts with: {"dan", "tokeni": [{"mint", "simbol", "cg", "status", "mjesto", "kod", "novi", "oprez"}]}."""
    with open(POCETAK, encoding="utf-8") as f:
        return json.load(f)


def _redovi(path=None):
    con, rows = _ro(path), []
    if con is not None:
        try:
            rows = [dict(zip(STUPCI, r)) for r in con.execute(f"SELECT {', '.join(STUPCI)} FROM stanje")]
        except sqlite3.Error:
            rows = []
        finally:
            con.close()
    return rows or [dict.fromkeys(STUPCI) | {k: x[k] for k in ("mint", "simbol", "status", "mjesto", "kod")} | {"od": pocetak()["dan"]}
                    for x in pocetak()["tokeni"]]


def mjesta(path=None, now=None):
    """{mint: {"mint", "simbol", "status", "mjesto", "kod", "od": date or None, "promet": $ of a usual day or None, "promet_dan": its last day,
    "oprez": (hr, en) or None}} of every token the list knows."""
    out = {r["mint"]: {**r, "oprez": None} for r in _redovi(path)}
    if dan_broj(now or time.time()) - _broj_dana(pocetak()["dan"]) <= OPREZ_D:
        for x in pocetak()["tokeni"]:
            if x.get("oprez") and x["mint"] in out:
                out[x["mint"]]["oprez"] = tuple(x["oprez"])
    return out


def popis(path=None, status=U20, sve=None):
    """The rows of the 20 (or of the bench), in order. sve: mjesta(), when the caller has it."""
    return sorted((r for r in (mjesta(path) if sve is None else sve).values() if r["status"] == status), key=lambda r: r["mjesto"] or 99)


def samo20(tokens, kljuc="mint", path=None):
    """Only the tokens that are among the 20, in the order they came."""
    na = {r["mint"] for r in popis(path)}
    return [t for t in tokens if t.get(kljuc) in na]


def porasli(dan):
    """(how many of the 20 closed the UTC day `dan` (dan_broj) higher than the day before, how many of them have both closes). A close is the last price the
    collector read before midnight. The prices of the table `dan` are not closes: the job asks for them hours after midnight, and then a coin that fell in the
    morning would count as one that fell yesterday."""
    from veliki import dodatni, midcap
    ms, px = [r["mint"] for r in popis()], {}
    zadnja = ", (SELECT px FROM snap WHERE id=t.id AND ts<? AND ts>=? AND px>0 ORDER BY ts DESC LIMIT 1)"
    for put in (dodatni.db_path(), midcap.db_path()):
        for m, prije, poslije in _citaj(put, f"SELECT t.mint{2 * zadnja} FROM tokens t WHERE t.mint IN ({','.join('?' * len(ms))})",
                                        (dan * D, dan * D - PONOC_S, (dan + 1) * D, (dan + 1) * D - PONOC_S, *ms)):
            if prije and poslije:
                px[m] = poslije > prije
    return sum(px.values()), len(px)


def izasli(sve=None):
    """The rows of those who were on the list, left it and are not near it, the last ones first, of one day by name."""
    red = sorted((r for r in (mjesta() if sve is None else sve).values() if r["status"] == VAN and r["od"]), key=lambda r: (r["simbol"] or "").lower())
    return sorted(red, key=lambda r: r["od"], reverse=True)


def promjena(path=None):
    """{"dan": date, "usli": [symbol], "izasli": [symbol], "prije"} of the last day the list changed. prije: on the day the list began how many tokens the app showed
    until then, else None."""
    con, rows = _ro(path), []
    if con is not None:
        try:
            rows = con.execute("SELECT p.dan, p.smjer, s.simbol FROM promjena p LEFT JOIN stanje s ON s.mint=p.mint WHERE p.dan=(SELECT MAX(dan) FROM "
                               "promjena) ORDER BY s.mjesto IS NULL, s.mjesto, s.simbol").fetchall()
        except sqlite3.Error:
            rows = []
        finally:
            con.close()
    rows = rows or [(pocetak()["dan"], "u" if x.get("novi") else "van", x["simbol"]) for x in pocetak()["tokeni"] if x.get("novi") or x["status"] != U20]
    return {"dan": rows[0][0], "usli": [s or "?" for _d, k, s in rows if k == "u"], "izasli": [s or "?" for _d, k, s in rows if k == "van"],
            "prije": sum(not x.get("novi") for x in pocetak()["tokeni"]) if rows[0][0] == pocetak()["dan"] else None}


# ---------- the job ----------------------------------------------------------------------------------------------------------

def dan_broj(ts):
    return int(ts) // D


def _broj_dana(iso):
    return dt.date.fromisoformat(iso).toordinal() - dt.date(1970, 1, 1).toordinal()


def _iso(s):
    """A date and time in UTC as a timestamp, None when it is unreadable."""
    try:
        return int(dt.datetime.fromisoformat(str(s)[:19]).replace(tzinfo=dt.timezone.utc).timestamp())
    except ValueError:
        return None


def _f(v):
    """A finite number >= 0, else None."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 else None


class Pozivi:
    """The calls of one pass: at most NAJVISE, NAJVISE_DAN a day, one every RAZMAK_S. The rest waits for the next pass when the app's part of the day is
    used up, at a 429 or a refused key, and after two failures in a row. Never through the public address while a key is set: its 429 would also stop the paid
    calls of every other job for a minute."""

    def __init__(self, con, now, spavaj=time.sleep):
        self.con, self.k, self.spavaj, self.n, self.lose, self.potrosen = con, f"poziva:{dan_broj(now)}", spavaj, 0, 0, False
        self.ranije = _kv(con, self.k) or 0

    def smije(self):
        self.potrosen = http.cg_configured() and not http.cg_key()
        return self.n < NAJVISE and self.ranije + self.n < NAJVISE_DAN and self.lose < 2 and not self.potrosen

    def pitaj(self, put, **params):
        if self.n:
            self.spavaj(RAZMAK_S)
        self.n += 1
        with self.con:
            _kv(self.con, self.k, self.ranije + self.n)
        try:
            r = http.cg_get_json(CG + put, params, ttl=TTL, retries=1, konacno=KONACNO)
        except Exception as e:  # noqa: BLE001 - a 404 is an answer about this one coin, a 429 or a refused key one about all of them
            kod = getattr(e, "code", 0)
            self.lose = 0 if kod == 404 else 2 if kod in KONACNO else self.lose + 1
            raise
        self.lose = 0
        return r


def sjeme(con):
    """The first list, once."""
    if con.execute("SELECT 1 FROM stanje LIMIT 1").fetchone():
        return
    p = pocetak()
    with con:
        for x in p["tokeni"]:
            con.execute("INSERT INTO stanje (mint, simbol, status, mjesto, kod, od) VALUES (?,?,?,?,?,?)", (x["mint"], x["simbol"], x["status"], x["mjesto"], x["kod"], p["dan"]))
            con.execute("INSERT OR IGNORE INTO kljuc (mint, cg, preselio) VALUES (?,?,?)", (x["mint"], x["cg"], 2 * (x["kod"] == PRESELIO)))
            if x.get("novi") or x["status"] != U20:
                con.execute("INSERT INTO promjena VALUES (?,?,?,?)", (p["dan"], x["mint"], "u" if x.get("novi") else "van", x["kod"]))


def _citaj(put, sql, args=()):
    """The rows of one of our other databases, [] without it."""
    try:
        con = _ro(put) if put else None
        if con is None:
            return []
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def kandidati(con, now):
    """{mint: what we know of it today} of everyone who may be on the list, from our own databases (no call):
    simbol, status, rodjen (when its trading began), mc (its value), svoje (volume of all pools on the chain, value, price) or None, skriven (why no list may
    show it), top10, cg, preselio (did it move), optjecaj, prvi, pitan (table kljuc), poznato (the last two weekly readings, the newest first), treba (does it
    need a past)."""
    from holderi import store as hstore
    from ui import coins, midcaplist
    from veliki import dodatni, midcap
    from zapis import citaj
    p = midcaplist.paths()
    st = {m: (s, sim) for m, s, sim in con.execute("SELECT mint, status, simbol FROM stanje")}
    out = {t["mint"]: {"simbol": t.get("symbol"), "rodjen": t.get("created_ts"), "mc": t.get("mcap")} for t in midcaplist.load(now, p)["tokens"]}
    if not out:
        raise ValueError("popis sakupljača se ne može pročitati")      # without the others nobody can be compared: nothing changes
    klase = {}
    for r in _citaj(vrata.db_path(), "SELECT mint, symbol, name, tags, launchpad, liq, mcap, fdv, vol24 FROM klasa WHERE ts >= ?", (now - 26 * H,)):
        k = dict(zip(("mint", "symbol", "name", "tags", "launchpad", "liq", "mcap", "fdv", "vol24"), r))
        klase[k["mint"]] = k
        # the evidence decides whether it is a memecoin, not the collector's list of symbols (ACT is on it)
        if (k["mcap"] or 0) >= UDIO * PRAG["vrijednost"] and k["mint"] not in out and vrata.presudi({**k, "symbol": None}).ok:
            out[k["mint"]] = {"simbol": k["symbol"], "mc": k["mcap"]}
    for m, (s, sim) in st.items():
        if s != VAN or m in out:
            out.setdefault(m, {"simbol": sim, "mc": (klase.get(m) or {}).get("mcap")})
    skriveni = dict(_citaj(p.get("midcap"), "SELECT mint, kod FROM vrata WHERE kod IS NOT NULL AND kod<>? AND ts <= ?", (vrata.NEMA_PODATAKA, now - SKRIVEN_S)))
    skriveni.update(dict.fromkeys(midcap._archived(), SRUSIO))
    skriveni.update(_citaj(p.get("midcap"), "SELECT mint, kod FROM zdravlje WHERE ishod=?", (zdravlje.NEZDRAV,)))
    rodjeni = dict(_citaj(dodatni.db_path(), "SELECT mint, created_ts FROM tokens WHERE created_ts > 0"))
    rodjeni.update({m: _iso(c) for m, c in _citaj(coins.DB, "SELECT mint, created FROM coins WHERE created IS NOT NULL")})
    top10 = {}
    for m, x in _citaj(hstore.db_path(), "SELECT mint, data FROM profile WHERE ts >= ? ORDER BY ts", (now - 30 * D,)):
        try:
            top10[m] = _f(json.loads(x).get("top10_ex"))
        except (AttributeError, TypeError, ValueError):
            pass
    kljuc = {r[0]: r[1:] for r in con.execute("SELECT mint, cg, preselio, optjecaj, prvi, pitan FROM kljuc")}
    poznato = {}
    for m, u in con.execute("SELECT mint, udio FROM potvrda WHERE udio IS NOT NULL ORDER BY ts DESC"):
        poznato.setdefault(m, []).append(u)
    zap = citaj.za_tokene(list(out), now=now)
    for m, c in out.items():
        c["cg"], lista, c["optjecaj"], c["prvi"], c["pitan"] = kljuc.get(m) or (None, 0, None, None, None)
        c.update(status=(st.get(m) or (VAN,))[0], preselio=lista > 1, skriven=skriveni.get(m), top10=top10.get(m), poznato=(poznato.get(m) or [])[:2])
        c["rodjen"] = c.get("rodjen") or rodjeni.get(m)
        z, k = zap.get(m) or {}, klase.get(m) or {}
        svjez = z.get("vol24_kind") == "all" and "vol24" not in z["staro_lista"]
        c["svoje"] = ((z["vol24"], z["mcap"] if z.get("mcap_kind") != "fdv" else None, z["price"]) if svjez else
                      (k["vol24"], k["mcap"], None) if k.get("vol24") is not None else None)
        mlad = c["rodjen"] and now - c["rodjen"] < (PRAG["dob_d"] - 5) * D
        c["treba"] = bool(c["cg"]) and not c["preselio"] and not c["skriven"] and not mlad and (c["status"] != VAN or (c["mc"] or 0) >= UDIO * PRAG["vrijednost"])
    return out


def cijene(con, kand, t, pozivi):
    """The one call of a day: value, price and the 24-hour volume of every candidate, kept as the day that has just closed (a finished day we
    hold already stays). A token without an id is measured by its own trading on the chain; one with an id that is missing in the answer has no reading that day."""
    red = sorted((m for m, c in kand.items() if c["cg"] and not c["preselio"]), key=lambda m: (kand[m]["status"] == VAN, -(kand[m]["mc"] or 0)))
    ids = {kand[m]["cg"]: m for m in red[:250]}
    r = pozivi.pitaj("/coins/markets", vs_currency="usd", ids=",".join(sorted(ids)), per_page=250)
    ima = {ids[x["id"]]: x for x in r if isinstance(x, dict) and x.get("id") in ids} if isinstance(r, list) else {}
    if len(ima) < UDIO * len(ids):
        raise ValueError(f"samo {len(ima)} od {len(ids)}")
    with con:
        for m, c in kand.items():
            x, s = ima.get(m), c["svoje"]
            red = (_f(x.get("total_volume")), _f(x.get("market_cap")) or c["mc"], _f(x.get("current_price")), "svi") if x else (*s, "lanac") if s and not c["cg"] else None
            if red and red[0] is not None:
                con.execute("INSERT OR IGNORE INTO dan VALUES (?,?,?,?,?,?)", (m, t, *red))
            if x and _f(x.get("circulating_supply")) and _f(x.get("total_supply")):
                con.execute("UPDATE kljuc SET optjecaj=? WHERE mint=?", (x["circulating_supply"] / x["total_supply"], m))
        _kv(con, "cijene", t)


def procitaj_povijest(d, t):
    """{day number: (volume, value, price)} of one market_chart answer, finished days up to t; raises on a strange form."""
    if not isinstance(d, dict) or not isinstance(d.get("prices"), list):
        raise ValueError("čudan oblik")
    out = {}
    for polje, i in (("total_volumes", 0), ("market_caps", 1), ("prices", 2)):
        for ts, v in d.get(polje) or []:
            dan, ostatak = divmod(int(ts) // 1000 + 300, D)      # the point at 00:00 closes the day before; the one of this moment is not at midnight
            if ostatak <= 600 and dan - 1 <= t:
                out.setdefault(dan - 1, [None] * 3)[i] = _f(v)
    out = {k: (v[0], v[1] or None, v[2]) for k, v in out.items() if v[2]}
    if len(out) < DANA_7:
        raise ValueError("premalo dana")
    return out


def povijest(con, kand, t, now, pozivi, log):
    """The last 100 days of the tokens that need a past and miss days of it: the 20 first, then the bench, then by value."""
    red = []
    for m, c in kand.items():
        od = max(t - 29, c["prvi"] or 0)
        ima = con.execute("SELECT COUNT(*) FROM dan WHERE mint=? AND dan BETWEEN ? AND ? AND izvor='svi'", (m, od, t)).fetchone()[0]
        if c["treba"] and (not c["pitan"] or t - od + 1 - ima >= 3 and now - c["pitan"] > 20 * H):
            red.append(((U20, KLUPA, VAN).index(c["status"]), -(c["mc"] or 0), m))
    for _s, _mc, m in sorted(red):
        if not pozivi.smije():
            break
        try:
            r = procitaj_povijest(pozivi.pitaj(f"/coins/{kand[m]['cg']}/market_chart", vs_currency="usd", days=POVIJEST_D, interval="daily"), t)
        except Exception as e:  # noqa: BLE001 - only this token waits
            if isinstance(e, KRIVO) or getattr(e, "code", None) == 404:
                with con:       # it answered, and not with a past: asked again in a week
                    con.execute("UPDATE kljuc SET pitan=? WHERE mint=?", (now + 6 * D, m))
            log(f"top20: {kand[m]['simbol']}: povijest nije stigla ({type(e).__name__} {getattr(e, 'code', '') or ''})".rstrip())
            continue
        with con:
            con.executemany("INSERT OR REPLACE INTO dan VALUES (?,?,?,?,?,'svi')", [(m, k, *v) for k, v in r.items()])
            con.execute("UPDATE kljuc SET prvi=?, pitan=? WHERE mint=?", (min(r), now, m))
        kand[m]["pitan"], kand[m]["prvi"] = now, min(r)
    return len(red)


def popis_id(con, kand, now, pozivi):
    """Once a week: which id belongs to an address on Solana, which coin we knew lives at another address now, and which id is gone. The last two are
    believed when two lists in a row say so; for a candidate the second one is read the next day. A coin with a new id is asked for its past again, one whose
    id is gone is measured on the chain from then on."""
    r = pozivi.pitaj("/coins/list", include_platform="true")
    adrese, sol = {}, {}
    bilo = {m: (i, n) for m, i, n in con.execute("SELECT mint, cg, preselio FROM kljuc WHERE cg IS NOT NULL")}
    for x in r if isinstance(r, list) else ():
        pl = {k: str(v).strip() for k, v in (x.get("platforms") or {}).items() if v}
        adrese[x["id"]] = pl
        if pl.get("solana") and (pl["solana"] not in sol or bilo.get(pl["solana"], ("",))[0] == x["id"]):
            sol[pl["solana"]] = x["id"]
    nasi = [m for (m,) in con.execute("SELECT s.mint FROM stanje s JOIN kljuc k ON k.mint=s.mint WHERE s.status<>? AND k.cg IS NOT NULL AND k.preselio<2", (VAN,))]
    if len(sol) < 1000 or sum(m in sol for m in nasi) < UDIO * len(nasi):
        raise ValueError(f"pola popisa ({len(sol)})")
    fali = {m: n for m, (i, n) in bilo.items() if m not in sol and n < 2 and (adrese.get(i) or i not in adrese)}      # and how many lists said so before
    with con:
        con.executemany("INSERT INTO kljuc (mint, cg) VALUES (?,?) ON CONFLICT(mint) DO UPDATE SET pitan=CASE WHEN cg IS excluded.cg THEN pitan END, cg=excluded.cg, "
                        "preselio=0", sol.items())
        for m, n in fali.items():
            nestao = n and bilo[m][0] not in adrese
            con.execute("UPDATE kljuc SET cg=?, preselio=? WHERE mint=?", (None if nestao else bilo[m][0], 0 if nestao else n + 1, m))
        _kv(con, "popis_id", now - TJEDAN_S + D if any(not n and m in kand for m, n in fali.items()) else now)


def udio_poznatih(d, lanac, ukupno):
    """The part of the reported volume that the exchanges we know and the chain itself account for. The volume is the smaller of two: the sum of the
    exchanges, and ukupno, the total the source itself gives the token (the one we show). The source also lists exchanges it does not believe and leaves
    out of its total: on 28 December one of them reported twice the whole volume of TRUMP and twelve times that of WIF. What Binance reports is left out of what we
    know and of the sum: its numbers are used in nothing new without its licence."""
    from dugo.holders import TOP_CEX
    svi = zna = 0.0
    for x in d["tickers"]:
        ident, v = str((x.get("market") or {}).get("identifier") or "").lower(), _f((x.get("converted_volume") or {}).get("usd")) or 0.0
        if ident.startswith("binance") or x.get("is_anomaly") or x.get("is_stale"):
            continue
        svi += v
        zna += v if ident in TOP_CEX else 0.0
    return min(1.0, (zna + lanac) / min(svi, ukupno)) if svi and ukupno else None


def potvrde(con, kand, t, now, pozivi, log):
    """Once a week for the 20, the bench and those whose volume we doubt: who reports it. Only beside the day's total of the token; an answer without a share is
    written too, and asked for again the next day. Returns how many it was due for: nobody new comes in without this reading (odluka, "ceka"), so what did not come
    is in the log."""
    zadnja = dict(con.execute("SELECT mint, MAX(CASE WHEN udio IS NULL THEN ts-? ELSE ts END) FROM potvrda GROUP BY mint", (TJEDAN_S - D,)))
    kod = dict(con.execute("SELECT mint, kod FROM stanje"))
    ukupno = dict(con.execute("SELECT mint, vol FROM dan WHERE dan=? AND izvor='svi' AND vol>0", (t,)))
    red = [(zadnja.get(m) or 0, (U20, KLUPA, VAN).index(c["status"]), m) for m, c in kand.items()
           if m in ukupno and c["svoje"] and not c["preselio"] and (c["status"] != VAN or kod.get(m) == SUMNJIV) and now - (zadnja.get(m) or 0) > TJEDAN_S]
    for _ts, _s, m in sorted(red):
        if not pozivi.smije():
            break
        try:
            u = udio_poznatih(pozivi.pitaj(f"/coins/{kand[m]['cg']}", localization="false", tickers="true", market_data="false"), kand[m]["svoje"][0], ukupno[m])
        except Exception as e:  # noqa: BLE001 - only this token waits
            log(f"top20: {kand[m]['simbol']}: burze nisu stigle ({type(e).__name__} {getattr(e, 'code', '') or (str(e)[:60] if isinstance(e, KRIVO) else '')})".replace(" )", ")"))
            if not isinstance(e, KRIVO) and getattr(e, "code", None) != 404:
                continue        # it did not answer
            u = None
        with con:
            con.execute("INSERT OR REPLACE INTO potvrda VALUES (?,?,?)", (m, now, u))
        if u is not None:
            kand[m]["poznato"] = [u, *kand[m]["poznato"]][:2]
    return len(red)


def odluka(con, kand, t, now):
    """Judge the finished days since the last judged one (the first time the last ZAREDOM days, so nobody waits a week) and write the list. A day most
    tokens have no reading for is not judged. -> ([(symbol, "u" | "van")], the last judged day or None)"""
    dani = {}
    for m, k, *v in con.execute("SELECT mint, dan, vol, mc, px FROM dan WHERE dan >= ?", (t - POVIJEST_D - ZAREDOM,)):
        if m in kand:
            dani.setdefault(m, {})[k] = tuple(v)
    st = {r[0]: dict(zip(STUPCI, r)) for r in con.execute(f"SELECT {', '.join(STUPCI)} FROM stanje")}
    treba = [m for m, c in kand.items() if c["treba"]]
    ceka = {m for m, c in kand.items() if c["cg"] and not c["poznato"]}      # no first reading of who reports its volume: it may not come in yet
    danas, prom, suden, x = dubina._lokalno(now).date().isoformat(), [], None, {}
    for k in range(max((_kv(con, "odluka") or 0) + 1, t - ZAREDOM + 1), t + 1):
        sl, y = slika(dani, kand, k)
        if not treba or sum(k in dani.get(m, ()) and y[m]["promet"] is not None for m in treba) < UDIO * len(treba):
            continue
        prom, suden, x = prom + korak(st, sl, danas, ceka), k, y
    with con:
        for m, r in st.items():
            r["simbol"] = (kand.get(m) or {}).get("simbol") or r["simbol"]
            v = (x.get(m) or mjera(dani.get(m) or {}, t))["promet"]
            if v is not None:       # with the last day it was read, which need not be the last day
                r["promet"], r["promet_dan"] = v, max(k for k, y in dani[m].items() if k <= (suden or t) and y[0] is not None)
        con.executemany(f"INSERT OR REPLACE INTO stanje ({', '.join(STUPCI)}) VALUES ({','.join('?' * len(STUPCI))})", [[r.get(k) for k in STUPCI] for r in st.values()])
        con.executemany("INSERT OR REPLACE INTO promjena VALUES (?,?,?,?)", [(danas, *p) for p in prom])
        if suden:
            _kv(con, "odluka", suden)
    return [(st[m]["simbol"], s) for m, s, _k in prom], suden


def prolaz(now=None, path=None, log=print, spavaj=time.sleep):
    """One look: ask for what is due, then judge what can be judged."""
    now = int(now or time.time())
    t = dan_broj(now) - 1
    http.set_cg_job("top20")
    con = connect(path)
    try:
        sjeme(con)
        kand, pozivi, lose = kandidati(con, now), Pozivi(con, now, spavaj), []
        if _kv(con, "cijene") != t and pozivi.smije():
            try:
                cijene(con, kand, t, pozivi)
            except Exception as e:  # noqa: BLE001 - tried again at the next look
                lose.append(f"cijene ({type(e).__name__} {getattr(e, 'code', '') or e})"[:120])
        ceka = povijest(con, kand, t, now, pozivi, log)
        if now - (_kv(con, "popis_id") or 0) > TJEDAN_S and pozivi.smije():
            try:
                popis_id(con, kand, now, pozivi)
            except Exception as e:  # noqa: BLE001
                lose.append(f"popis ({type(e).__name__} {getattr(e, 'code', '') or e})"[:120])
                if isinstance(e, KRIVO):
                    with con:       # a large answer: a strange one is asked for again tomorrow, not at every look
                        _kv(con, "popis_id", now - TJEDAN_S + D)
        burze = potvrde(con, kand, t, now, pozivi, log)
        prom, suden = odluka(con, kand, t, now)
        lose += ["dnevni dio poziva je potrošen"] if pozivi.potrosen else []
        n = dict(con.execute("SELECT status, COUNT(*) FROM stanje GROUP BY status"))
        log(f"top20: {n.get(U20, 0)} na popisu, {n.get(KLUPA, 0)} blizu, kandidata {len(kand)}, poziva {pozivi.n}"
            + (f", povijest: čekalo {ceka}" if ceka else "") + (f", burze: čekalo {burze}" if burze else "") + ("" if suden else ", bez nove odluke")
            + "".join(f"; {r}: {', '.join(s for s, x in prom if x == k)}" for k, r in (("u", "ušli"), ("van", "izašli")) if any(x == k for _s, x in prom))
            + (f"; nije stiglo: {'; '.join(lose)}" if lose else ""))
        return True
    finally:
        con.close()


def stanje(log=print):
    """What the pages read, for the owner."""
    sve = mjesta()
    for r in popis(sve=sve) + popis(status=KLUPA, sve=sve) + izasli(sve):
        log(f"{r['mjesto'] or '':>3} {str(r['simbol'])[:12]:12} {r['status']:6} {'-' if r['promet'] is None else format(r['promet'] / 1e6, '.2f'):>7} M$  {r['od'] or '':10} {razlog(r['kod'])}")
    p = promjena()
    log(f"zadnja promjena {p['dan']}: ušli {', '.join(p['usli']) or '-'}; izašlo {len(p['izasli'])}"
        + ("" if any(r["oprez"] for r in sve.values()) else "; UPOZORENJA U top20_pocetak.json SU STARA, PROVJERITI"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Popis 20 meme coina u aplikaciji. Ništa ne kupuje.")
    ap.add_argument("cmd", choices=("prolaz", "stanje"))
    if ap.parse_args(argv).cmd == "stanje":
        stanje()
        return 0
    try:
        os.nice(10)
    except OSError:
        pass
    return 0 if prolaz() else 1


if __name__ == "__main__":
    sys.exit(main())
