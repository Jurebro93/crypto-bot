"""What the pages of projects read. No network.

A card (kartoni/<id>.json) is written and checked by a person; no program changes it. A text about the present carries `do`,
its last day: after it the text is gone by itself (vrijedi), null never runs out.

    id, simbol, ime, ime_en?      the id is the address of the page and the same as in prihodi/projekti.json
    cg, mint, karta               CoinGecko id; the token's Solana address; karta: its page /token/<mint> is worth a link
    web, vrsta, traziti, od       official page; kind (VRSTE); other names for the search; first year
    nacin                         how income reaches holders (NACINI)
    ponuda, zakljucano            what "all tokens" means: "ukupno", "najvise", "raste" (no upper limit); holders locked about half
    nastaju?, malo_novih?         new tokens are still made although a total is known; no upper limit, but few new ones
    ponuda_sporna?, na_trzistu?   two sources disagree on the circulating amount: no share is computed, this text stands instead
    sto_radi {hr,en}; zaraduje, tko_stoji_iza, vlasnicima, novi_tokeni {hr,en,do}; rizici [{hr,en,do}]
    zakljucak {za, rizik}         [{hr,en,do}] parts of the conclusion (projekti/zakljucak.py), the most important first;
                                  zamjena: true = used only when nothing before it holds any more (it says nearly the same)
    hakovi [{datum, iznos_usd|null, vrsta (HAK), opis {hr,en}, vraceno (POVRAT), napomena {hr,en}|null, izvor, izdavac, izvor2?,
                                  jos_izvori? [{izvor, izdavac}] linked beside the first}]
    sud [{datum, opis {hr,en}, otvoreno, stanje {hr,en}, stanje_na: the day that state was reported, izvor, izdavac}]
    ulaganja [{datum, iznos_usd|null, krug {hr,en}|null, ulagaci, ulagaci_en?, izvor}]
    provjereno, sljedeca          when a person last checked the card and when he should again
    izvori, nesigurno             for the admin only

projekti.db (posao.py): a stored day is "ok", "odbijeno" (with the reason, never shown) or "ne prati" (the source does not
follow this coin: we know nothing, which is not "no company holds it"). Unknown is None, never 0.
"""
import datetime as dt
import json
import os
import sqlite3
import time
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KARTONI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kartoni")
D = 86400
STARO_D, KRAJ_D = 2, 7         # an older reading says its day; an even older one is not shown
KIT_KV = "hl_projekti"         # makrosit/kitovi.py writes it into makro_sit.db
KIT_H, KIT_N, KIT_USD = 24, 5, 1e6

VRSTE = {   # hr, en
    "burza": ("Zamjena tokena", "Swaps"), "poluga": ("Burza s polugom", "Leverage exchange"),
    "launchpad": ("Pokretanje tokena", "Token launches"), "posudba": ("Zajmovi", "Lending"),
    "staking": ("Zaključavanje (staking)", "Staking"), "stabilni": ("Dolarski token", "Dollar token"),
    "podaci": ("Podaci", "Data"), "racunala": ("Računalna snaga", "Computing power"),
    "imovina": ("Obveznice i dionice kao tokeni", "Bonds and stocks as tokens"), "lanac": ("Mreža", "Network"),
}
# kupovao: bought it at times in the past, no running buyback; holders get nothing of the income, as with nista
NACINI = ("otkup_unistenje", "unistenje", "otkup_drzi", "kupovao", "zakljucani", "nista", "mreza")
BEZ_DIJELA = ("nista", "kupovao")
# hacked itself; its own mistake that cost people money, no break-in; somebody else's around it; a stolen account; a pushed price
HAK = ("projekt", "greska", "tudi", "racun", "namjestanje")
POVRAT = ("sve", "dio", "korisnicima", "nepoznato", "nije_krada")
TEKST = ("zaraduje", "tko_stoji_iza", "vlasnicima", "novi_tokeni")
OBAVEZNO = ("id", "simbol", "ime", "cg", "vrsta", "nacin", "ponuda", "sto_radi", *TEKST, "rizici", "zakljucak", "hakovi", "sud", "ulaganja", "provjereno")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tvrtke (id TEXT, dan TEXT, ts INTEGER, stanje TEXT, razlog TEXT, ukupno REAL, n INTEGER, popis TEXT, PRIMARY KEY (id, dan));
CREATE TABLE IF NOT EXISTS cijene (id TEXT, dan TEXT, ts INTEGER, stanje TEXT, razlog TEXT, px REAL, mc REAL, u_optjecaju REAL, ukupno REAL, najvise REAL,
  PRIMARY KEY (id, dan));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
_K = {"v": None}


def db_path():
    if os.environ.get("PROJEKTI_DB"):
        return os.environ["PROJEKTI_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "projekti.db")


def dan_zg(now=None):
    return dt.datetime.fromtimestamp(now or time.time(), ZoneInfo("Europe/Zagreb")).date().isoformat()


# ---------- cards ------------------------------------------------------------------------------------------------------

def _procitaj(mapa):
    out = []
    for f in sorted(os.listdir(mapa)) if os.path.isdir(mapa) else []:
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(mapa, f), encoding="utf-8") as x:
                k = json.load(x)
            fali = [p for p in OBAVEZNO if p not in k]
            if fali or k["id"] != f[:-5]:
                raise ValueError(f"fali {', '.join(fali) or 'pravi id'}")
            out.append(k)
        except Exception as e:  # noqa: BLE001 - a broken card leaves out only its own project
            print(f"projekti: karton {f}: {type(e).__name__}: {e}"[:200], flush=True)
    return out


def kartoni():
    """Every card, by id. Read once per process; do not change what comes back."""
    if _K["v"] is None:
        _K["v"] = _procitaj(KARTONI)
    return _K["v"]


def karton(id=None, cg=None, mint=None):
    """One card or None. The id in any case. A mint finds only a project with karta: elsewhere the token on Solana is a
    small part of its trading."""
    i = (id or "").lower()
    return next((k for k in kartoni() if (i and k["id"] == i) or (cg and k["cg"] == cg) or (mint and k.get("karta") and k.get("mint") == mint)), None)


def vrijedi(t, dan=None):
    """May this text still be shown on the day (ISO, Zagreb; today when None)."""
    return bool(t) and (t.get("do") is None or (dan or dan_zg()) <= t["do"])


def rizici(k, dan=None):
    return [r for r in k["rizici"] if vrijedi(r, dan)]


def prvi(k, sto, dan=None):
    """The part of the conclusion that holds today: sto "za" or "rizik"; None when none does."""
    return next((t for t in k["zakljucak"][sto] if vrijedi(t, dan)), None)


def isteklo(k, dan=None):
    """What of the card has run out, for the admin: ["novi_tokeni", "rizici 2", "za 1", ...]."""
    out = [f for f in TEKST if not vrijedi(k[f], dan)]
    out += [f"rizici {i}" for i, r in enumerate(k["rizici"], 1) if not vrijedi(r, dan)]
    return out + [f"{s} {i}" for s in ("za", "rizik") for i, r in enumerate(k["zakljucak"][s], 1) if not vrijedi(r, dan)]


# ---------- measured ---------------------------------------------------------------------------------------------------

def _redci(sql, args=(), path=None):
    path = path or db_path()
    if not os.path.exists(path) or not os.path.getsize(path):
        return []
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql, args)]
    except sqlite3.Error:
        return []
    finally:
        if con:
            con.close()


def _zadnji(tablica, now, path):
    """{id: the last good row} not older than KRAJ_D days."""
    q = _redci(f"SELECT t.* FROM {tablica} t JOIN (SELECT id, MAX(dan) m FROM {tablica} WHERE stanje='ok' GROUP BY id) z "
               "ON t.id=z.id AND t.dan=z.m WHERE t.ts>?", (now - KRAJ_D * D,), path)
    return {r["id"]: r for r in q}


def _dijeli(a, b):
    return a / b if a is not None and b else None


def trziste(now=None, path=None):
    """{id: {"mc": $ of all tokens on the market, "px", "u_optjecaju", "ponuda": part of all tokens on the market 0..1 or None,
    "ponuda_raste", "zakljucano", "dan", "ts", "staro"}}. ponuda is None for a card with ponuda_sporna."""
    now = now or time.time()
    z, out = _zadnji("cijene", now, path), {}
    for k in kartoni():
        r = z.get(k["id"])
        if not r:
            continue
        puno = max(r["najvise"] or 0, r["ukupno"] or 0) if k["ponuda"] == "najvise" else r["ukupno"]
        p = None if k.get("ponuda_sporna") else _dijeli(r["u_optjecaju"], puno)
        out[k["id"]] = {"mc": r["mc"], "px": r["px"], "u_optjecaju": r["u_optjecaju"], "ponuda": min(p, 1.0) if p else None,
                        "ponuda_raste": k["ponuda"] == "raste", "zakljucano": bool(k.get("zakljucano")),
                        "dan": r["dan"], "ts": r["ts"], "staro": now - r["ts"] > STARO_D * D}
    return out


def tvrtke(id, now=None, path=None):
    """Listed companies that hold the token: {"n", "ukupno": tokens, "usd" or None, "udio": part of the tokens on the market or None,
    "promjena30": change of the amount in 30 days or None, "popis": [{"ime", "kolicina", "usd", "nabavno"}] largest first,
    "dan", "ts", "staro"}. n == 0: the source follows the coin and knows of no company. None: we do not know, say nothing.
    udio is ours (amount / tokens on the market of the same days); the source divides by a number we cannot check."""
    now = now or time.time()
    r = _zadnji("tvrtke", now, path).get(id)
    if not r:
        return None
    t = trziste(now, path).get(id)
    k = karton(id)
    udio = _dijeli(r["ukupno"], t["u_optjecaju"]) if t and k and not k.get("ponuda_sporna") else None
    popis = json.loads(r["popis"] or "[]")
    od = (dt.date.fromisoformat(r["dan"]) - dt.timedelta(days=30)).isoformat()
    stari = _redci("SELECT ukupno FROM tvrtke WHERE id=? AND stanje='ok' AND dan<=? AND dan>=? ORDER BY dan DESC LIMIT 1",
                   (id, od, (dt.date.fromisoformat(od) - dt.timedelta(days=5)).isoformat()), path)
    prije = stari[0]["ukupno"] if stari else None
    return {"n": r["n"], "ukupno": r["ukupno"], "usd": r["ukupno"] * t["px"] if t and t["px"] else None,
            "udio": udio if udio is not None and udio <= 1 else None, "promjena30": r["ukupno"] / prije - 1 if prije else None,
            "popis": popis, "dan": r["dan"], "ts": r["ts"], "staro": now - r["ts"] > STARO_D * D}


def kitovi(now=None, path=None):
    """{"ts", "racuna": accounts read, "coini": {id: {"long", "short": $, "n_long", "n_short"}}} of the large accounts we read on
    Hyperliquid; only projects with at least KIT_N accounts and KIT_USD in all. None without a reading under KIT_H hours old."""
    now = now or time.time()
    if path is None:
        from makrosit import collect
        path = collect.DB
    r = _redci("SELECT v FROM kv WHERE k=?", (KIT_KV,), path)
    try:
        d = json.loads(r[0]["v"]) if r else None
        if not d or now - d["ts"] > KIT_H * 3600:
            return None
        po = {k["simbol"]: k["id"] for k in kartoni()}
        out = {po[s]: {"long": a, "short": b, "n_long": na, "n_short": nb} for s, (a, b, na, nb) in d["coini"].items()
               if s in po and na + nb >= KIT_N and a + b >= KIT_USD}
        return {"ts": d["ts"], "racuna": d["racuna"], "coini": out}
    except (ValueError, TypeError, KeyError):
        return None
