"""zapisnik.db: what was said about the market before its day came, and what came of it. No network. posao.py is the only writer.

    tvrdnja    one row a claim, and the table itself refuses to change, delete or replace one (the triggers). Every kind is read the same way:
                   at `rok` the price of `coin` will be between lo and hi (None: open on that side), with the chance p if one was said
               kad        when it was said, always before rok
               upisano    when the row came in here, by the table's own clock. A claim that stood somewhere else until then can come in after rok, when its
                          result could already be known; sazetak() counts such ones (kasno)
               osnova     how often such a claim comes true anyway; None: there is nothing to judge, the row is only kept
               hr, en     the sentence, if there was one; v: which recipe or model said it; vidljivo: 1 = a reader could see it; izvor_id: its row at the source
               ishod      the price at rok; tocno: was it so, 1 or 0, None without a verdict; ocijenjeno: when that was written, once and never before rok
    otisak     a fingerprint of what was said (sha): the columns STALNO of the n rows that came in since the one before it, in the order of id. The first one is
               of nothing and marks the beginning. The results are not in it: what the price was on a day anybody can look up

    kind            the claim                                                       osnova
    raspon7, 30     the range of prognoza/ for so many days, as a reader saw it     how often such ranges held in the check of the past
    smjer24, 7      the conclusion of the home page a day and a week later: "up"    how often the price goes that way: the share of the year before
                    is Bitcoin above its first hourly price after it was said
    smjer_novcic    "up tomorrow" with nothing but the usual chance p               the same: whoever claims a direction has to beat it
    ucenje1_, 7_    "up in a day, a week" with the chance p, or "up", "down" with    how often the price goes that way: the share of the year before
                    none, by each way of guessing of ucenje/smjer.py; unseen
    opis            the sentence about a day that is over, never judged             None
"""
import hashlib
import json
import math
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAZMAK_S = 600                    # a claim this little too early still starts a new day: the hourly passes are never exactly on time
TKO = ("ai", "rules")             # who can have said a direction: how v begins
GODINA, NAJMANJE = 365, 180       # the usual share of rises: that of the last year, from at least half of it
STUPCI = ("kad", "vrsta", "coin", "rok", "p", "lo", "hi", "osnova", "hr", "en", "v", "vidljivo", "izvor_id")
STALNO = "id, upisano, " + ", ".join(STUPCI)     # what never changes and what the fingerprint covers
UPIS = f"INSERT INTO tvrdnja ({', '.join(STUPCI)}) VALUES ({', '.join(':' + s for s in STUPCI)})"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS tvrdnja (id INTEGER PRIMARY KEY CHECK (id > 0), upisano INTEGER NOT NULL DEFAULT (CAST(strftime('%s', 'now') AS INTEGER)),
  kad INTEGER NOT NULL, vrsta TEXT NOT NULL, coin TEXT NOT NULL, rok INTEGER CHECK (rok > kad),
  p REAL, lo REAL, hi REAL, osnova REAL, hr TEXT, en TEXT, v TEXT NOT NULL, vidljivo INTEGER NOT NULL, izvor_id TEXT,
  ishod REAL, tocno INTEGER, ocijenjeno INTEGER CHECK (ocijenjeno >= rok), UNIQUE (vrsta, coin, kad, v));
-- without a rowid, by which a row could be replaced past the triggers
CREATE TABLE IF NOT EXISTS otisak (tjedan TEXT PRIMARY KEY, n INTEGER, sha TEXT, ts INTEGER) WITHOUT ROWID;
CREATE TRIGGER IF NOT EXISTS tvrdnja_stalna BEFORE UPDATE OF {STALNO} ON tvrdnja BEGIN SELECT RAISE(ABORT, 'zapis se ne mijenja'); END;
-- the same for a new id under its other names (rowid), which the list above does not see; UPDATE OR REPLACE would delete another row that way
CREATE TRIGGER IF NOT EXISTS tvrdnja_broj BEFORE UPDATE ON tvrdnja WHEN NEW.id <> OLD.id BEGIN SELECT RAISE(ABORT, 'zapis se ne mijenja'); END;
CREATE TRIGGER IF NOT EXISTS tvrdnja_ishod BEFORE UPDATE OF ishod, tocno, ocijenjeno ON tvrdnja
  WHEN OLD.ocijenjeno IS NOT NULL OR NEW.ocijenjeno IS NULL BEGIN SELECT RAISE(ABORT, 'ishod se upisuje jednom, kad dođe dan'); END;
CREATE TRIGGER IF NOT EXISTS tvrdnja_brisanje BEFORE DELETE ON tvrdnja BEGIN SELECT RAISE(ABORT, 'zapis se ne briše'); END;
-- also stops INSERT OR REPLACE, which would delete the old row without the trigger above; a second run adds nothing
CREATE TRIGGER IF NOT EXISTS tvrdnja_ponovo BEFORE INSERT ON tvrdnja WHEN EXISTS (SELECT 1 FROM tvrdnja x WHERE x.id = NEW.id
  OR (x.vrsta = NEW.vrsta AND x.coin = NEW.coin AND x.kad = NEW.kad AND x.v = NEW.v)) BEGIN SELECT RAISE(IGNORE); END;
CREATE TRIGGER IF NOT EXISTS otisak_stalan BEFORE UPDATE ON otisak BEGIN SELECT RAISE(ABORT, 'otisak se ne mijenja'); END;
CREATE TRIGGER IF NOT EXISTS otisak_brisanje BEFORE DELETE ON otisak BEGIN SELECT RAISE(ABORT, 'otisak se ne briše'); END;
CREATE TRIGGER IF NOT EXISTS otisak_ponovo BEFORE INSERT ON otisak WHEN EXISTS (SELECT 1 FROM otisak WHERE tjedan = NEW.tjedan) BEGIN SELECT RAISE(IGNORE); END;
"""


def db_path():
    if os.environ.get("ZAPISNIK_DB"):
        return os.environ["ZAPISNIK_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "zapisnik.db")


def redak(vrsta, coin, kad, v, vidljivo, *, hr=None, en=None, rok=None, p=None, lo=None, hi=None, osnova=None, izvor_id=None):
    """One claim as UPIS takes it."""
    return locals()


def upisi(con, *a, **k):
    """Writes one claim of another package (redak); False when it is already there: the first text of a kind, coin, moment and v stays, whatever the source
    corrects later. con: the connection posao.py hands to its steps, so that the job stays the only one that writes here; the caller does not commit.
        upisi(con, "opis", "eth", the moment that day ended, "1", 1, hr="Ethereum je jučer ...", en="Ethereum ...")"""
    return con.execute(UPIS, redak(*a, **k)).rowcount == 1


def udio_rasta(dani, dan, h):
    """How often (0 to 1) the price was higher than h days before, over the year that ended with the day `dan`. dani: {day number: close}."""
    x = [dani[d] > dani[d - h] for d in range(dan - GODINA + 1, dan + 1) if d in dani and d - h in dani]
    return round(sum(x) / len(x), 4) if len(x) >= NAJMANJE else None


def sha(redovi):
    """The fingerprint of rows (the columns STALNO, by id): sha256 of one JSON list a line. Whoever is given the rows can work it out again."""
    h = hashlib.sha256()
    for r in redovi:
        h.update((json.dumps(r, ensure_ascii=False) + "\n").encode())
    return h.hexdigest()


# ---------- the reader ----------------------------------------------------------------------------------------------------

def _dio(po):
    """{"r", "z", "n"} of some periods, as ui/zakljucci.level reads them. po: [[was it so - how often it is so anyway, ...]], a list a period: all claims that end
    at the same moment are one case, because the coins move together."""
    n, svih = len(po), sum(map(len, po))
    r = sum(map(sum, po)) / svih if svih else None
    se = math.sqrt(sum((sum(x) - len(x) * r) ** 2 for x in po) * n / (n - 1)) / svih if n > 1 else 0
    return {"r": r, "z": r / se if se else None, "n": n}


def _izvan(r):
    """How far past the end of its claim the price ended: -0.17 = 17 % below lo, 0.05 = 5 % above hi."""
    return r["ishod"] / (r["lo"] if r["lo"] is not None and r["ishod"] < r["lo"] else r["hi"]) - 1


def odvojene(svi):
    """The claims that count: of those whose days overlap only the first, so that one day is not counted four times. All coins go in step: with that first one count those of the
    other coins that end at the same moment, and a coin that missed it waits for the next (a coin on weeks of its own would make two cases of one week). Which ones they are is
    known before any result."""
    do, uzeti, out = 0, set(), []
    for r in svi:
        if r["kad"] >= do - RAZMAK_S:
            do, uzeti = r["rok"], set()
        if r["rok"] == do and r["coin"] not in uzeti:
            uzeti.add(r["coin"])
            out.append(r)
    return out


def _zbroji(vrste):
    from ui import zakljucci as Z          # the one rule of the app for what may be said
    out = {}
    for vrsta, svi in vrste.items():
        broji, po = [r for r in odvojene(svi) if r["tocno"] is not None], {}
        for r in broji:
            po.setdefault(r["rok"], []).append(r["tocno"] - r["osnova"])
        n, po = len(broji), [po[k] for k in sorted(po)]
        pola = len(po) // 2
        p = {**_dio(po), "n": n, "n_odv": len(po), "min": Z.MIN_RAZLIKA, "stariji": _dio(po[:pola]), "noviji": _dio(po[pola:])}
        lose = [r for r in svi if r["tocno"] == 0 and (r["lo"] or r["hi"])]
        najgori = max(lose, key=lambda r: abs(math.log1p(_izvan(r)))) if lose else None
        sansa = [((r["p"] - r["tocno"]) ** 2, (r["osnova"] - r["tocno"]) ** 2) for r in broji if r["p"] is not None]
        out[vrsta] = {
            "n": n, "tocno": sum(r["tocno"] for r in broji), "kasno": sum(r["upisano"] >= r["rok"] for r in broji),
            "inace": sum(r["osnova"] for r in broji) / n if n else None, "razdoblja": len(po), "razina": Z.level(p, len(vrste)),
            "promasaj": najgori and {**{k: najgori[k] for k in ("coin", "kad", "rok", "lo", "hi", "ishod")}, "izvan": _izvan(najgori)},
            "sansa": tuple(sum(x) / len(sansa) for x in zip(*sansa)) or None}
    return out


def sazetak(path=None):
    """{(kind, who, seen): {...}} for every kind that can be judged, also while nothing is judged yet; {} without a ledger. Never raises.
        who          "ai" or "rules" said the direction, "" for every other kind; seen: 1 = a reader could see the claim, 0 = nobody could. Each has numbers of its
                     own, not to be added up: what was shown keeps its number after it is no longer shown, and on one day both the AI and the rules may have spoken
        n, tocno     the claims that count (odvojene) and how many of them came true
        kasno        how many of the n came in only after their day: for those the ledger vouches no more than the table they were copied from
        inace        the usual share, 0 to 1: how often they would have come true anyway (the mean of osnova)
        razdoblja    how many separate periods they cover
        razina       ui/zakljucci.level of the difference between the two shares. A direction is worth something only from "naznaka" up and with tocno above the
                     usual; for a range "nema" is the good answer: it holds as often as we say
        promasaj     the worst miss of all, {"coin", "kad", "rok", "lo", "hi", "ishod", "izvan": how far past the end, a share}; None without one
        sansa        (ours, the usual share's): the mean square of chance minus result, the smaller the better; None where no chance was said"""
    try:
        con = sqlite3.connect(f"file:{path or db_path()}?mode=ro", uri=True, timeout=5)
        try:
            con.row_factory, vrste = sqlite3.Row, {}
            for r in con.execute("""SELECT upisano, kad, vrsta, coin, rok, p, lo, hi, osnova, v, vidljivo, ishod, tocno FROM tvrdnja
                                    WHERE osnova IS NOT NULL AND rok IS NOT NULL ORDER BY kad, id"""):
                tko = r["v"].split("/")[0]
                vrste.setdefault((r["vrsta"], tko if tko in TKO else "", r["vidljivo"]), []).append(r)
        finally:
            con.close()
        return _zbroji(vrste)
    except (sqlite3.Error, ArithmeticError, TypeError, ValueError):
        return {}
