"""ucenje.db: what is collected for learning, what was found, and how a page reads it. No network; posao.py is the only writer. A day is a UTC day, close to close, its number counts from
1.1.1970.; nothing is ever deleted.

    sat        one row an hour and market (sat = its start): px the last price, promet all its trading in $, premija its mean premium, funding what was paid at its end, all of the exchange's own
               record of that hour, read once the day is over; oi the open bets in coins, both sides added up as the exchange counts them, read inside the hour at the second `kad`: nobody gives
               that later, so a missed one stays a hole. Two neighbours can be half an hour or an hour and a half apart: whoever compares them needs `kad`. Until the day is over the row holds
               what was read inside the hour. cijeli: 1 = price and trading are the hour's own, 2 = premium and funding, 3 = all. natrag 1 = nothing of it was read in time, it was filled in later
    dan        the last price of a UTC day; "dolar" is the Federal Reserve's broad index
    trziste    how far each market is read: svijeca, premija = the end of its last whole hour, svijeca_od, premija_od = its first one; pitano = when it last gave less than it should; dani, sati,
               kraj = its past is in: the days, the last 5,000 hours, the premium up to its beginning
    izgledi    the market's odds, once an hour (burza.izgledi): p the middle of bid and ask, promet $ traded in the 24 hours before; ts = when the last of them had been read
    uzrok      a day of a coin, shared out (uzrok.py), as logarithms that add up to `pomak`; an empty row = that day stays a hole. prisilno: of 100 $ traded that day so many were bets the
               exchange closed by force (silom/), a number of its own, not a part. razmak_h: in how many hours the gap of the bets was unusual. broji: the parts that counted, by the newest
               control from before that day, so that the story of a day never changes; the days of the first look have none before them and go by the first one, which rests on them too.
               v = the recipe
    kontrola   does a part count: its share of the last PROZOR days (90 of 100 draws between lo and hi), what it gets on average from wrong hours, how many of the wrong versions give as much;
               stvaran = did it beat them that night, stoji = does it count: that takes three controls in a row, as every level of the app (the first one looks at the two nights before it too)
    mjesec     a month of Bitcoin or Ether, added up from the same days, by the parts that counted on the last of them: udio with lo and hi of each and of the rest, velicina of the rest
               (uzrok.velicina); izmjereno = the share of the part as measured, whether it counts or not. Under three blocks of days (15) all of it is empty
    veza       a series and Bitcoin, on the same working day (sutra 0) and the next one (1)
    veze       the states of those links, that change only after three weeks in a row (ui/zakljucci.knjiga)
    pitanje    the register of signs (pitanja.py): od = the first day that counts, pomak = how many days its twin is moved, redni = the number of signs ever tried, this one included
    odgovor    what each has shown so far, once a week: r, z, razina ("suprotno" = there is something, but against the written direction), and the same of its twin (br, bz, blizanac);
               provjera = the number of signs ever tried by then
    verzija    the frozen ways of guessing a direction (smjer.py), the size and the rule of their one trial, and the verdict, once
    dnevnik    what the week has shown, every Monday, five parts; otisak covers `redaka` rows (dnevnik.otisak)

What a page may read; none of it raises, and without the database or the row each gives None or nothing:

    necitljivo()            is the database there but not readable at this moment
    dan(coin, d)            one day, d = "2026-12-04": the change in %, the parts in points of it, "neobjasnjeno" last. A part that did not count when the day was written is in "neobjasnjeno".
                            "bitcoin" is measured by the hour; the page of a project already says it by the day (projekti/dan.py), and the two numbers may not stand side by side
    mjeseci(coin)           the months of Bitcoin and Ether, the oldest first; none of the other coins, because "with Bitcoin" would contradict the page of the project (Solana 82 of 100 here, 68
                            there on the same days) and the share of what is left would hide most of it (uzrok.py)
    veze()                  the links, as they stand now
    dnevnici()              the diary of every Monday
    sljedeca_odluka(now)    the odds of the next decision of the Federal Reserve
    sazetak(now)            what is ready, since when, and how long until the first verdict
"""
import datetime as dt
import json
import math
import os
import sqlite3
import time

from ucenje.pitanja import PRIJE_SMJER
from ucenje.uzrok import DIJELOVI, RECEPT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H, D = 3600, 86400
NULTI = dt.date(1970, 1, 1).toordinal()
PROZOR = 180                                     # days behind the question whether a part counts
CEKAJ_S = 2                                      # so long a visitor waits for a database that is being written
JAZ, TRGOVANO, STARI_S = .03, 50_000, 3 * H      # odds are said only with so small a gap and so much traded in a day, and while they are not older than this
FED = ("rast", "isto", "pad")
ZASTO_NE = {"podaci": ("nema podataka", "no data"), "staro": ("nema svježih izgleda", "no fresh odds"), "ponuda": ("nema ponude za svaki ishod", "no offer for every outcome"),
            "raspon": ("prevelik razmak između kupnje i prodaje", "too wide a gap between buying and selling"), "promet": ("premalo trgovanja", "too little trading")}


def _stalno(tablica, kljuc, mijenja="UPDATE"):
    """The triggers that make a written row stay: it is not changed, deleted or replaced (INSERT OR REPLACE would delete the old one without a word)."""
    isti = " AND ".join(f"{k}=NEW.{k}" for k in kljuc)
    return f"""CREATE TRIGGER IF NOT EXISTS {tablica}_stalno BEFORE {mijenja} ON {tablica} BEGIN SELECT RAISE(ABORT, 'zapis se ne mijenja'); END;
CREATE TRIGGER IF NOT EXISTS {tablica}_brisanje BEFORE DELETE ON {tablica} BEGIN SELECT RAISE(ABORT, 'zapis se ne briše'); END;
CREATE TRIGGER IF NOT EXISTS {tablica}_ponovo BEFORE INSERT ON {tablica} WHEN EXISTS (SELECT 1 FROM {tablica} WHERE {isti}) BEGIN SELECT RAISE(IGNORE); END;"""


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS sat (sat INTEGER, coin TEXT, px REAL, promet REAL, premija REAL, funding REAL, oi REAL, kad INTEGER, cijeli INTEGER NOT NULL, natrag INTEGER NOT NULL,
  PRIMARY KEY (sat, coin)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS sat_ocitan ON sat (sat) WHERE coin='BTC' AND oi IS NOT NULL;
CREATE TABLE IF NOT EXISTS trziste (coin TEXT PRIMARY KEY, svijeca INTEGER, premija INTEGER, svijeca_od INTEGER, premija_od INTEGER, pitano INTEGER NOT NULL DEFAULT 0, dani INTEGER NOT NULL DEFAULT 0,
  sati INTEGER NOT NULL DEFAULT 0, kraj INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dan (coin TEXT, dan INTEGER, px REAL NOT NULL, natrag INTEGER NOT NULL, PRIMARY KEY (coin, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS izgledi (pitanje TEXT, ts INTEGER, p REAL NOT NULL, kupnja REAL NOT NULL, prodaja REAL NOT NULL, promet REAL NOT NULL, PRIMARY KEY (pitanje, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS uzrok (coin TEXT, dan INTEGER, v INTEGER, pomak REAL, bitcoin REAL, svijet REAL, objava REAL, posudeno REAL, neobjasnjeno REAL, razmak_h INTEGER, prisilno REAL,
  broji TEXT NOT NULL, natrag INTEGER NOT NULL, ts INTEGER NOT NULL, PRIMARY KEY (coin, dan, v)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kontrola (coin TEXT, dio TEXT, dan INTEGER, dana INTEGER NOT NULL, udio REAL, lo REAL, hi REAL, krivo REAL, jacih INTEGER, krivih INTEGER, stvaran INTEGER NOT NULL,
  stoji INTEGER NOT NULL, PRIMARY KEY (coin, dio, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS mjesec (coin TEXT, mjesec TEXT, dio TEXT, udio REAL, lo REAL, hi REAL, velicina REAL, izmjereno REAL, dana INTEGER NOT NULL,
  PRIMARY KEY (coin, mjesec, dio)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS veza (niz TEXT, sutra INTEGER, dan INTEGER, od INTEGER, n INTEGER, r REAL, z REAL, stariji REAL, noviji REAL, razina TEXT, isto INTEGER, velikih INTEGER, provjera INTEGER,
  PRIMARY KEY (niz, sutra, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pitanje (kljuc TEXT PRIMARY KEY, kad INTEGER NOT NULL, od INTEGER NOT NULL, hr TEXT NOT NULL, en TEXT NOT NULL, uvjet TEXT NOT NULL, h INTEGER NOT NULL,
  smjer INTEGER NOT NULL, najmanje REAL NOT NULL, otisak TEXT NOT NULL, pomak INTEGER NOT NULL, redni INTEGER NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS odgovor (kljuc TEXT, dan INTEGER, n INTEGER, r REAL, z REAL, razina TEXT, br REAL, bz REAL, blizanac TEXT, provjera INTEGER, PRIMARY KEY (kljuc, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS verzija (vrsta TEXT, v TEXT, kad INTEGER NOT NULL, slucajeva INTEGER NOT NULL, pravilo TEXT NOT NULL, otisak TEXT NOT NULL, presuda TEXT, presudeno INTEGER,
  PRIMARY KEY (vrsta, v)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dnevnik (tjedan TEXT PRIMARY KEY, kad INTEGER NOT NULL, hr TEXT NOT NULL, en TEXT NOT NULL, brojke TEXT NOT NULL, redaka INTEGER NOT NULL, otisak TEXT NOT NULL) WITHOUT ROWID;
{_stalno("pitanje", ("kljuc",))}
{_stalno("dnevnik", ("tjedan",))}
{_stalno("verzija", ("vrsta", "v"), "UPDATE OF vrsta, v, kad, slucajeva, pravilo, otisak")}
CREATE TRIGGER IF NOT EXISTS verzija_presuda BEFORE UPDATE ON verzija WHEN OLD.presudeno IS NOT NULL BEGIN SELECT RAISE(ABORT, 'presuda je jedna'); END;
"""


def db_path():
    if os.environ.get("UCENJE_DB"):
        return os.environ["UCENJE_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "ucenje.db")


# ---------- reading ---------------------------------------------------------------------------------------------------------------

def _citaj(f, prazno=None, cekaj=5):
    """f(connection), read-only; `prazno` when there is no database, it is busy or something in it is not as it should be."""
    try:
        con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True, timeout=cekaj)
        try:
            con.row_factory = sqlite3.Row
            return f(con)
        finally:
            con.close()
    except (sqlite3.Error, ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
        return prazno


def necitljivo():
    """True while the database is there but cannot be read: a page asks this once, waits once, and does not take it for "nothing yet"."""
    return os.path.exists(db_path()) and not _citaj(lambda con: con.execute("SELECT COUNT(*) FROM sqlite_master").fetchone(), cekaj=CEKAJ_S)


def iso(n):
    return dt.date.fromordinal(n + NULTI).isoformat()


def zatvaranja(coin, do):
    """{day: the last price} up to the day `do`."""
    return _citaj(lambda con: dict(tuple(r) for r in con.execute("SELECT dan, px FROM dan WHERE coin=? AND dan<=?", (coin, do))), {})


def trziste_kaze(coin, dan, jaz):
    """{days: the market's chance that the price will be higher then}, as it stood in the last hour and a half of the day `dan`; only with a gap of at most `jaz`."""
    def f(con):
        out = {}
        for h in (1, 7):
            r = con.execute("SELECT p, prodaja-kupnja j FROM izgledi WHERE pitanje=? AND ts>=? AND ts<? ORDER BY ts DESC LIMIT 1", (f"{coin}|{h}", (dan + 1) * D - 3 * H // 2, (dan + 1) * D)).fetchone()
            if r and r["j"] <= jaz:
                out[h] = r["p"]
        return out
    return _citaj(f, {})


def broji(con, coin, d=None):
    """{part: does it count}: by the newest control before the day d (without a day: by the newest), and by the first one there is when none is older."""
    return {dio: bool(da) for dio, da in con.execute("SELECT dio, stoji FROM kontrola WHERE coin=?1 AND dan=(SELECT COALESCE(MAX(CASE WHEN dan<?2 THEN dan END), MIN(dan)) FROM kontrola WHERE coin=?1)",
                                                     (coin, 1 << 40 if d is None else d))}


def dani(con, coin, od, do):
    """The whole days `od` to `do` of a coin as they were measured, the oldest first: rows of `uzrok`; a part a coin does not have is 0."""
    c = con.cursor()
    c.row_factory = sqlite3.Row
    return [{**r, **{k: r[k] or 0.0 for k in DIJELOVI}, "broji": r["broji"].split()}
            for r in c.execute("SELECT * FROM uzrok WHERE coin=? AND v=? AND dan>=? AND dan<=? AND pomak IS NOT NULL ORDER BY dan", (coin, RECEPT, od, do))]


def slozi(dani):
    """The days of dani() as they are told together: with the parts that counted on the last of them, all else in the rest. One verdict for all: a part that began to count in the middle of a month
    would otherwise look small (its other days would be missing)."""
    out = []
    for x in dani:
        broji = {k: x[k] if k in dani[-1]["broji"] else 0.0 for k in DIJELOVI[:-1]}
        out.append({**x, **broji, "neobjasnjeno": x["pomak"] - sum(broji.values())})
    return out


def dan(coin, d):
    """{"dan", "pomak": % of change, "dijelovi": [(part, points of it)] of those that count and what is left, "izmjereno": {part: points} as measured, also of those that do not count, "razmak_h",
    "prisilno", "natrag"}. Bitcoin and Ether have no part "bitcoin"."""
    def f(con):
        r = con.execute("SELECT * FROM uzrok WHERE coin=? AND dan=? AND pomak IS NOT NULL ORDER BY v DESC LIMIT 1", (coin, dt.date.fromisoformat(d).toordinal() - NULTI)).fetchone()
        if not r:
            return None
        k = 100 * (math.expm1(r["pomak"]) / r["pomak"] if r["pomak"] else 1)          # the parts are logarithms, a reader thinks in per cent
        x = {p: r[p] * k for p in DIJELOVI if r[p] is not None}
        vrijedi = [(p, x[p]) for p in DIJELOVI if p in r["broji"].split()]
        return {"dan": d, "pomak": r["pomak"] * k, "dijelovi": [*vrijedi, ("neobjasnjeno", r["pomak"] * k - sum(v for _p, v in vrijedi))], "izmjereno": x, "razmak_h": r["razmak_h"],
                "prisilno": r["prisilno"], "natrag": bool(r["natrag"])}
    return _citaj(f)


def mjeseci(coin):
    """[{"mjesec": "2026-12", "dana", "dijelovi": {part: {"udio", "lo", "hi"}}, "izmjereno": {part: its share as measured, also of those that do not count}}]. The same days as in dan(): of 100 parts
    of all movement so many went to each part that counted on the last of them, and all else to "neobjasnjeno"; together they are 100, and one can be under zero: it pulled against the movement.
    "neobjasnjeno" also has "velicina" (uzrok.velicina), and how much our measures do not explain is said by that number, not by its share; the share of "posudeno" is never said at all. A month of
    under 15 days has no numbers yet ("dijelovi": {}): too few days."""
    def f(con):
        out = {}
        for r in sorted(con.execute("SELECT * FROM mjesec WHERE coin=?", (coin,)), key=lambda r: (r["mjesec"], DIJELOVI.index(r["dio"]))):
            x = out.setdefault(r["mjesec"], {"mjesec": r["mjesec"], "dana": r["dana"], "dijelovi": {}, "izmjereno": {}})
            if r["udio"] is not None:
                x["dijelovi"][r["dio"]] = {k: r[k] for k in ("udio", "lo", "hi", "velicina") if r[k] is not None}
            if r["izmjereno"] is not None and r["dio"] != "neobjasnjeno":
                x["izmjereno"][r["dio"]] = r["izmjereno"]
        return list(out.values())
    return _citaj(f, [])


def veze():
    """[{"niz", "sutra": 0 the same day, 1 the next working day, "r", "n", "od", "do": the days it rests on, "stariji", "noviji": the two halves, "isto", "velikih": on so many of the fifth of the
    days on which the series moved most Bitcoin went the same way, "razina", "razina_od": the level that stands and since when}]."""
    def f(con):
        stoji = {k: (s.rstrip("+-"), od) for k, s, od in con.execute("SELECT kljuc, stanje, od FROM veze")}
        out = []
        for r in con.execute("SELECT *, MAX(dan) FROM veza GROUP BY niz, sutra"):
            razina, od = stoji.get(f"{r['niz']}|{r['sutra']}", ("premalo", None))
            out.append({**{k: r[k] for k in ("niz", "sutra", "r", "n", "stariji", "noviji", "isto", "velikih")}, "od": iso(r["od"]), "do": iso(r["dan"]), "razina": razina, "razina_od": od})
        return out
    return _citaj(f, [])


def dnevnici():
    """[{"do": the Sunday that ends the week, "hr", "en": its five parts, "oducili": does the third of them name something}], the newest first."""
    return _citaj(lambda con: [{"do": dt.date.fromisocalendar(int(t[:4]), int(t[6:]), 7).isoformat(), "hr": json.loads(hr), "en": json.loads(en), "oducili": bool(json.loads(b)["nestalo"])}
                               for t, hr, en, b in con.execute("SELECT tjedan, hr, en, brojke FROM dnevnik ORDER BY tjedan DESC")], [])


def sljedeca_odluka(now=None):
    """({"dan": "2027-01-27", "rast", "isto", "pad": the chance that the rate goes up, stays, goes down, "jaz": the widest gap, "promet": $ traded in a day, "ts"}, None), or (None, why not
    in both languages: ZASTO_NE). Never with a link to a place to bet."""
    now = now or time.time()

    def f(con):
        svi = con.execute("SELECT * FROM izgledi WHERE pitanje>'fed|' AND pitanje<'fed}' AND ts>=? AND ts<=?", (now - STARI_S, now)).fetchall()
        zadnji = max((r["ts"] for r in svi), default=None)
        red = {tuple(r["pitanje"].split("|")[1:]): r for r in svi if r["ts"] == zadnji}
        if not red:
            return None, ZASTO_NE["staro"]
        dan = min(d for d, _i in red)
        x = [red.get((dan, i)) for i in FED]
        if None in x:
            return None, ZASTO_NE["ponuda"]
        jaz, promet = max(r["prodaja"] - r["kupnja"] for r in x), sum(r["promet"] for r in x)
        if jaz > JAZ + 1e-9:
            return None, ZASTO_NE["raspon"]
        if promet < TRGOVANO:
            return None, ZASTO_NE["promet"]
        return {"dan": dan, **{i: r["p"] for i, r in zip(FED, x)}, "jaz": jaz, "promet": promet, "ts": x[0]["ts"]}, None
    return _citaj(f, (None, ZASTO_NE["podaci"]))


def tvrdnje(vrsta, v, cekaj=30):
    """The rows of one version in the ledger, by the time they were said; [] without a ledger. It raises when the ledger is there and cannot be read: "no result yet" would then be untrue, and what
    the job writes stays as it is written."""
    from zapisnik import podaci as Z
    if not os.path.exists(Z.db_path()):
        return []
    con = sqlite3.connect(f"file:{Z.db_path()}?mode=ro", uri=True, timeout=cekaj)
    try:
        con.row_factory = sqlite3.Row
        return con.execute("SELECT kad, coin, rok, p, lo, osnova, tocno FROM tvrdnja WHERE vrsta=? AND v=? AND osnova IS NOT NULL ORDER BY kad, id", (vrsta, v)).fetchall()
    finally:
        con.close()


def sudovi(con, cekaj=30):
    """[{"vrsta", "v", "dana": 1 or 7, "jutara": how many separate mornings have their result, "do": the last day of the newest one, before the first result the day the version was written down,
    "treba", "jos_dana", "presuda"}] of the frozen ways, from their list here and from the ledger; it raises as tvrdnje() does."""
    from zapisnik.podaci import odvojene
    out = []
    for vrsta, v, kad, treba, presuda in con.execute("SELECT vrsta, v, kad, slucajeva, presuda FROM verzija ORDER BY kad, vrsta"):
        h, jutra = int(vrsta[len("ucenje")]), {r["rok"] for r in odvojene(tvrdnje(vrsta, v, cekaj)) if r["tocno"] is not None}
        out.append({"vrsta": vrsta, "v": v, "dana": h, "jutara": len(jutra), "do": iso(max(jutra) // D - 1 if jutra else kad // D), "treba": treba, "jos_dana": max(0, treba - len(jutra)) * h,
                    "presuda": json.loads(presuda) if presuda else None})
    return out


def sazetak(now=None):
    """{"sati": {"od", "ima", "rupa"}: hours read in time since the first one, and how many are missing; "coini": {coin: {"od", "do", "dana", "rupa", "broji": [parts that count]}}: the days that are
    shared out; "proslost": is the whole past here; "pitanja": {"upisano", "svih": ever tried, "smjer": so many of them asked about up or down and have had their cases, "ceka": so many written ones
    have not, "znakova": [those with a hint the way it was written, better than every twin], "suprotno": [those that go the other way]}; "potvrdeno": [links that stand]; "sudovi": None while the
    ledger cannot be read; "prvi_sud_dana": days until the first verdict at the earliest; "dnevnika"}; {} without a database."""
    now = now or time.time()

    def f(con):
        od, zadnji, ima = con.execute("SELECT MIN(sat), MAX(sat), COUNT(*) FROM sat WHERE coin='BTC' AND oi IS NOT NULL").fetchone()
        coini = {}
        for r in con.execute("SELECT coin, MIN(dan) od, MAX(dan) zadnji, COUNT(*) n, SUM(pomak IS NULL) rupa FROM uzrok GROUP BY coin"):
            coini[r["coin"]] = {"od": iso(r["od"]), "do": iso(r["zadnji"]), "dana": r["n"] - r["rupa"], "rupa": r["rupa"], "broji": [k for k, v in broji(con, r["coin"]).items() if v]}
        odg = con.execute("SELECT * FROM odgovor o WHERE dan=(SELECT MAX(dan) FROM odgovor WHERE kljuc=o.kljuc)").fetchall()
        najbolji, gledano = max((abs(r["bz"] or 0) for r in odg), default=0), sum(r["razina"] != "premalo" for r in odg)
        n, svih = con.execute("SELECT COUNT(*), MAX(redni) FROM pitanje").fetchone()
        try:
            sud = sudovi(con, CEKAJ_S)
        except sqlite3.Error:                            # the ledger alone: all else here is said without it
            sud = None
        return {"sati": {"od": od, "ima": ima, "rupa": (int(now) // H * H - od) // H + 1 - ima - (zadnji < int(now) // H * H) if od else 0}, "coini": coini,
                "proslost": con.execute("SELECT COUNT(*)>0 AND MIN(dani AND sati AND kraj) FROM trziste").fetchone()[0] == 1,
                "pitanja": {"upisano": n, "svih": svih, "smjer": PRIJE_SMJER + gledano if n else None, "ceka": n - gledano, "suprotno": [r["kljuc"] for r in odg if r["razina"] == "suprotno"],
                            "znakova": [r["kljuc"] for r in odg if r["razina"] in ("naznaka", "potvrdeno") and abs(r["z"]) > najbolji]},
                "potvrdeno": [k for k, s in con.execute("SELECT kljuc, stanje FROM veze ORDER BY kljuc") if s.startswith("potvrdeno")],
                "sudovi": sud, "prvi_sud_dana": min((x["jos_dana"] for x in sud or () if not x["presuda"]), default=None), "dnevnika": con.execute("SELECT COUNT(*) FROM dnevnik").fetchone()[0]}
    return _citaj(f, {})
