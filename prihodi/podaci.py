"""What the pages read about projects with income (prihodi.db, written once a day by prihodi/posao.py). No network. While the
switch is off (prihodi/config.json) every reader answers as if nothing were stored.

The one number is the token's value against a year of the project's income: income of the last 90 days x 365 / 90 (the last
30 days for a project younger than 90 days, `razdoblje` = 30). It is a fact about today, not a verdict: a low number often
means that the income is falling, that many tokens are still to come, or that holders get nothing of it. So every row
carries those facts next to it.

Networks (vrsta "lanac") have places of their own: only the fees they destroy are counted, not what their validators earn.

Unknown is None, never 0. The pages get the last GOOD reading of a project, `staro` = True once it is older than STARO_D
days; an old reading has no place.

    dan        one row per project and Zagreb day, never deleted. stanje "ok", or "odbijeno" with the reason: the day's
               answer was not believable, the numbers stay NULL and what came is in `sirovo`. A good row with something in
               `sirovo` had money for holders that was not believable ("drz"): what came is there
    dnevno     income ("p") and money for holders ("d") per part and UTC day, as last read
    dohvat     when a part's days were last read, and its first day with income
    kv         counters and notes of the job
"""
import json
import os
import sqlite3
import statistics
import time

from prihodi import ukljuceno

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POPIS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "projekti.json")
D = 86400
STARO_D = 3            # a reading older than this is marked and has no place
ISTO = 0.10            # a change under this either way is "about the same"
NAGLO = 1.75           # the last 30 days run this many times faster or slower than the 90 days
VISE = 1.0             # holders got more than the project earned in the same time
LANAC = "lanac"

VRSTE = {   # hr, en
    "burza": ("Zamjena tokena", "Swaps"), "poluga": ("Burza s polugom", "Leverage exchange"),
    "launchpad": ("Pokretanje tokena", "Token launches"), "posudba": ("Zajmovi", "Lending"),
    "staking": ("Zaključavanje (staking)", "Staking"), "stabilni": ("Dolarski token", "Dollar token"),
    "podaci": ("Podaci", "Data"), "most": ("Most između mreža", "Bridge"), "kartice": ("Igre i sličice", "Games and cards"),
    "racunala": ("Računalna snaga", "Computing power"), "novcanik": ("Kripto novčanik", "Crypto wallet"),
    "ostalo": ("Ostalo", "Other"), "lanac": ("Mreža", "Network"),
}
DRZATELJI = ("mjereno", "nista", "nepoznato")
PONUDA = ("ukupno", "najvise", "raste")

SCHEMA = """
CREATE TABLE IF NOT EXISTS dan (id TEXT, dan TEXT, ts INTEGER, stanje TEXT, razlog TEXT, px REAL, mc REAL, u_optjecaju REAL,
  ukupno REAL, najvise REAL, p30 REAL, p30_prije REAL, p90 REAL, d30 REAL, d90 REAL, mlad INTEGER, skok INTEGER, sirovo TEXT,
  PRIMARY KEY (id, dan));
CREATE TABLE IF NOT EXISTS dnevno (dio TEXT, vrsta TEXT, dan INTEGER, usd REAL, PRIMARY KEY (dio, vrsta, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dohvat (dio TEXT, vrsta TEXT, ts INTEGER, prvi INTEGER, zadnji INTEGER, PRIMARY KEY (dio, vrsta));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
_POPIS = {"v": None}


def db_path():
    if os.environ.get("PRIHODI_DB"):
        return os.environ["PRIHODI_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "prihodi.db")


def popis():
    """The curated list, in the order of the file."""
    if _POPIS["v"] is None:
        with open(POPIS, encoding="utf-8") as f:
            _POPIS["v"] = json.load(f)
    return _POPIS["v"]


def _ro(path):
    if not ukljuceno() or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _dijeli(a, b):
    return a / b if a is not None and b else None


def redak(p, r, now):
    """One project as the pages read it: p from the list, r = its last good row of `dan` (dict)."""
    raz = 30 if r["mlad"] else 90
    osnova = r["p30"] if r["mlad"] else r["p90"]
    god = osnova * 365 / raz if osnova and osnova > 0 else None
    tempo = r["p30"] * 365 / 30 if r["p30"] and r["p30"] > 0 else None
    x, x30 = _dijeli(r["mc"], god), _dijeli(r["mc"], tempo)
    prom = r["p30"] / r["p30_prije"] - 1 if r["p30"] is not None and (r["p30_prije"] or 0) > 0 else None
    ds = p["drzatelji"]
    dr = r["d30"] if r["mlad"] else r["d90"]
    dio = _dijeli(dr, osnova) if ds == "mjereno" and osnova and osnova > 0 else 0.0 if ds == "nista" else None
    if dio is not None and dio < 0:
        dio = None
    stanje = "nepoznato" if dio is None else "nista" if dio < 0.005 else "vise" if dio > VISE + 0.005 else "dio"
    puno = max(r["najvise"] or 0, r["ukupno"] or 0) if p["ponuda"] == "najvise" else r["ukupno"]
    pon = _dijeli(r["u_optjecaju"], puno)
    return {
        "id": p["id"], "simbol": p["simbol"], "ime": p["ime"], "ime_en": p.get("ime_en") or p["ime"], "cg": p["cg"],
        "mint": p.get("mint"), "vrsta": p["vrsta"], "lanac": p["vrsta"] == LANAC, "zaradjuje": tuple(p["zaradjuje"]),
        "mjesto": None, "od": None, "x": x, "razdoblje": raz,
        "x30": x30, "naglo": bool(x and x30 and not (1 / NAGLO < x30 / x < NAGLO)),
        "vrijednost": r["mc"], "cijena": r["px"], "prihod_god": god, "prihod30": r["p30"], "prihod30_prije": r["p30_prije"],
        "prihod90": r["p90"], "promjena": prom, "smjer": None if prom is None else "raste" if prom > ISTO else "pada" if prom < -ISTO else "isto",
        "skok": bool(r["skok"]),
        "drzatelji": dio, "drzatelji_stanje": stanje, "drzatelji_usd": dr if ds == "mjereno" else 0.0 if ds == "nista" else None,
        "ponuda": min(pon, 1.0) if pon else None, "ponuda_raste": p["ponuda"] == "raste", "zakljucano": bool(p.get("zakljucano")),
        "x_svi": _dijeli(r["px"] * puno, god) if r["px"] and puno else None,
        "dan": r["dan"], "ts": r["ts"], "staro": now - r["ts"] > STARO_D * D,
    }


def _mjesta(redovi):
    """Places by x inside each group (projects, networks); only fresh rows that have the number."""
    for lanac in (False, True):
        g = sorted((r for r in redovi if r["lanac"] is lanac and r["x"] and not r["staro"]), key=lambda r: r["x"])
        for i, r in enumerate(g, 1):
            r["mjesto"], r["od"] = i, len(g)


def citaj(now=None, path=None):
    """Everything the screens need, {"dan", "ts", "staro", "projekti", "lanci"}; both lists by place, rows without a place
    last. Without the database: the same keys, empty."""
    now = now or time.time()
    out = {"dan": None, "ts": None, "staro": True, "projekti": [], "lanci": []}
    con = _ro(path or db_path())
    if con is None:
        return out
    try:
        con.row_factory = sqlite3.Row
        q = con.execute("SELECT d.* FROM dan d JOIN (SELECT id, MAX(dan) m FROM dan WHERE stanje='ok' GROUP BY id) z "
                        "ON d.id=z.id AND d.dan=z.m").fetchall()
        zadnji = {r["id"]: dict(r) for r in q}
    except sqlite3.Error:
        return out
    finally:
        con.close()
    red = [redak(p, zadnji[p["id"]], now) for p in popis() if p["id"] in zadnji]
    if not red:
        return out
    _mjesta(red)
    red.sort(key=lambda r: (r["mjesto"] is None, r["mjesto"] or 0, -(r["vrijednost"] or 0)))
    out["ts"] = max(r["ts"] for r in red)
    out["dan"] = max(r["dan"] for r in red)
    out["staro"] = now - out["ts"] > STARO_D * D
    out["projekti"] = [r for r in red if not r["lanac"]]
    out["lanci"] = [r for r in red if r["lanac"]]
    return out


def nadji(d, mint=None, cg=None, id=None):
    """The row of one token in what citaj() returned, None when it has no income row. Never by its symbol: many tokens
    share one."""
    for r in d["projekti"] + d["lanci"]:
        if (mint and r["mint"] == mint) or (cg and r["cg"] == cg) or (id and r["id"] == id):
            return r
    return None


def jedan(mint=None, cg=None, id=None, now=None, path=None):
    """nadji() for a page that shows one token. A mint outside the list costs no database read."""
    if not any((mint and p.get("mint") == mint) or (cg and p["cg"] == cg) or (id and p["id"] == id) for p in popis()):
        return None
    return nadji(citaj(now, path), mint, cg, id)


PO = {"cijena": lambda r: r["mjesto"], "prihod": lambda r: _minus(r["prihod30"]), "rast": lambda r: _minus(r["promjena"]),
      "drzatelji": lambda r: _minus(r["drzatelji"])}


def _minus(v):
    return None if v is None else -v


def poredaj(redovi, po="cijena"):
    """The rows in another order ("cijena", "prihod", "rast", "drzatelji"); unknown and old ones always last, and by growth
    the projects whose growth came from a few days stand after all the others."""
    f = PO.get(po, PO["cijena"])
    return sorted(redovi, key=lambda r: (r["staro"] or f(r) is None, po == "rast" and r["skok"] and (r["promjena"] or 0) > 0, f(r) or 0,
                                         r["mjesto"] or 1e9))


def povijest(id, dana=365, path=None):
    """[{"dan", "x", "prihod30", "vrijednost"}] of the good days, oldest first."""
    p = next((p for p in popis() if p["id"] == id), None)
    con = _ro(path or db_path()) if p else None
    if con is None:
        return []
    try:
        con.row_factory = sqlite3.Row
        q = [dict(r) for r in con.execute("SELECT * FROM dan WHERE id=? AND stanje='ok' ORDER BY dan DESC LIMIT ?", (id, dana))]
    except sqlite3.Error:
        return []
    finally:
        con.close()
    return [{"dan": r["dan"], "x": redak(p, r, r["ts"])["x"], "prihod30": r["p30"], "vrijednost": r["mc"]} for r in reversed(q)]


def sazetak(d):
    """The counts a conclusion sentence is made of, from the projects with a place (no networks); None under 12 of them.
    `niski` = the quarter with the lowest value against income, `ostali` = the rest: how many of each have falling income."""
    g = [r for r in d["projekti"] if r["mjesto"]]
    if len(g) < 12:
        return None
    k = max(1, round(len(g) / 4))

    def pada(rs):
        s = [r for r in rs if r["smjer"]]
        return {"pada": sum(r["smjer"] == "pada" for r in s), "od": len(s)}
    zn = [r for r in g if r["drzatelji"] is not None]
    return {
        "n": len(g), "medijan": statistics.median(r["x"] for r in g), "najnizi": g[0], "najvisi": g[-1],
        "smjer": {s: sum(r["smjer"] == s for r in g) for s in ("raste", "pada", "isto")},
        "niski": pada(g[:k]), "ostali": pada(g[k:]),
        "drzatelji": {"nista": sum(r["drzatelji_stanje"] == "nista" for r in zn), "pola": sum(r["drzatelji"] >= 0.5 for r in zn),
                      "od": len(zn), "nepoznato": len(g) - len(zn)},
        "prihod30": sum(r["prihod30"] for r in g),
    }
