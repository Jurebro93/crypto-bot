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
    rast_sporan?                  that amount grew in the last year far more than the project's own schedule allows: the growth is not said
    sto_radi {hr,en}; zaraduje, tko_stoji_iza, vlasnicima, novi_tokeni {hr,en,do}; rizici [{hr,en,do}]
    drzi? {hr,en,do}              the largest holder we know of that is neither a listed company nor a fund: the first sentence of "who holds it"
    zakljucak {za, rizik}         [{hr,en,do}] parts of the conclusion (projekti/zakljucak.py), the most important first;
                                  zamjena: true = used only when nothing before it holds any more (it says nearly the same)
    hakovi [{datum, iznos_usd|null, vrsta (HAK), opis {hr,en}, kratko? {hr,en}, vraceno (POVRAT), napomena {hr,en}|null, izvor, izdavac,
                                  izvor2?, jos_izvori? [{izvor, izdavac}] linked beside the first}]
    sud [{datum, opis {hr,en}, kratko? {hr,en}, otvoreno, stanje {hr,en}, stanje_na: the day that state was reported, izvor, izdavac, jos_izvori?}]
                                  kratko: one line of at most KRATKO characters for the chart of the price; all of the last year have it
    ulaganja [{datum, iznos_usd|null, krug {hr,en}|null, ulagaci, ulagaci_en?, izvor}]
    dogadaji [{datum: the day, or the month when only that is known ("2027-01"), do?: the last day a month can still be ahead, when its text says "early" or
               "in the middle" (else its end), tocno: the project or an authority set it, vrsta (DOGADAJ),
               hr, en, kratko {hr,en}: one line for the calendar of all projects, graf?: true = a big unlock the chart marks once its day has
               passed (only one that comes without anybody's decision), izvor, izdavac, jos_izvori?}]
                                  dates ahead, at most five; what has passed stays here and is no longer coming (dogadaji())
    redovito? {hr,en,do,izvor,izdavac}   a release that repeats (every month, every 90 days): said while no single one of them is among the dates ahead
    provjereno, sljedeca          when a person last checked the card and when he should again: at the latest the day after its next date
    izvori, nesigurno             for the admin only

fondovi.json is written the same way: products on a stock exchange that follow the price of a coin (fondovi()).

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
FONDOVI = os.path.join(os.path.dirname(KARTONI), "fondovi.json")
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
# prijavljeni: as zakljucani, but nothing is locked; staking: the reward is new tokens, hardly any income; mreza_sve: as mreza, but all fees are destroyed
NACINI = ("otkup_unistenje", "unistenje", "otkup_drzi", "kupovao", "zakljucani", "prijavljeni", "staking", "nista", "mreza", "mreza_sve")
BEZ_DIJELA = ("nista", "kupovao")
# hacked itself; its own mistake that cost people money, no break-in; somebody else's around it; a stolen account; a pushed price
HAK = ("projekt", "greska", "tudi", "racun", "namjestanje")
POVRAT = ("sve", "dio", "korisnicima", "nepoznato", "nije_krada")
DOGADAJ = ("otkljucavanje", "nadogradnja", "glasanje", "sud", "ostalo")
KRATKO = 64
DOGADAJI_DO = "2027-06-30"      # dates were looked for up to this day, in every card; a person moves it once he has gone through all of them again
TEKST = ("zaraduje", "tko_stoji_iza", "vlasnicima", "novi_tokeni")
OBAVEZNO = ("id", "simbol", "ime", "cg", "vrsta", "nacin", "ponuda", "sto_radi", *TEKST, "rizici", "zakljucak", "hakovi", "sud", "ulaganja", "dogadaji",
            "provjereno")

SCHEMA = """
CREATE TABLE IF NOT EXISTS tvrtke (id TEXT, dan TEXT, ts INTEGER, stanje TEXT, razlog TEXT, ukupno REAL, n INTEGER, popis TEXT, PRIMARY KEY (id, dan));
CREATE TABLE IF NOT EXISTS cijene (id TEXT, dan TEXT, ts INTEGER, stanje TEXT, razlog TEXT, px REAL, mc REAL, u_optjecaju REAL, ukupno REAL, najvise REAL,
  PRIMARY KEY (id, dan));
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
_K = {"v": None, "f": None}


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
    out = [f for f in (*TEKST, "drzi", "redovito") if f in k and not vrijedi(k[f], dan)]
    out += [f"rizici {i}" for i, r in enumerate(k["rizici"], 1) if not vrijedi(r, dan)]
    return out + [f"{s} {i}" for s in ("za", "rizik") for i, r in enumerate(k["zakljucak"][s], 1) if not vrijedi(r, dan)]


def _red(e):
    return e.get("do") or (e["datum"] + "-31")[:10], -len(e["datum"])     # only a month: until its end or its own last day, behind the days before that


def dogadaji(k, dan=None):
    """What is still coming for one project, the nearest first."""
    dan = dan or dan_zg()
    return sorted((e for e in k["dogadaji"] if _red(e)[0] >= dan), key=_red)


def kalendar(dan=None):
    """[(card, event)] of what is still coming for all projects, the nearest first."""
    return sorted(((k, e) for k in kartoni() for e in dogadaji(k, dan)), key=lambda x: _red(x[1]))


def fondovi(id=None):
    """{"sad": [...], "eu": [...]} of one project: products on the US exchanges and in Frankfurt that follow its price, the oldest first; an empty list:
    none there; None: we do not know. Each {"oznaka", "ime", "od": first day or None, "izvor", "isin" (Frankfurt), "ugovori"?: True = it holds contracts on the
    price, not the coin}. Without an id the whole file, with "provjereno" and "sljedeca". A check goes through the lists of the exchanges themselves (the file
    of all tradable instruments of Frankfurt, by ISIN; the two symbol files of the US) and looks for every product of our coins here, not the other way
    round: the first version compared only its own rows and missed 31 of 69 in Frankfurt."""
    if _K["f"] is None:
        try:
            with open(FONDOVI, encoding="utf-8") as f:
                _K["f"] = json.load(f)
        except (OSError, ValueError) as e:
            print(f"projekti: fondovi: {type(e).__name__}"[:200], flush=True)
            _K["f"] = {}
    return (_K["f"].get("projekti") or {}).get(id) if id else _K["f"]


def prvi_fond(id):
    """[(day, "sad" or "eu", items of fondovi that started that day)]: the first funds on the US exchanges that follow the coin itself, and the first
    products in Frankfurt when they came before those. Only days that are known."""
    f, out = fondovi(id) or {}, []
    for gdje in ("sad", "eu"):
        x = [x for x in f.get(gdje, ()) if x["od"] and not x.get("ugovori")]
        if x and not (out and out[0][0] <= x[0]["od"]):
            out.append((x[0]["od"], gdje, [y for y in x if y["od"] == x[0]["od"]]))
    return out


def oznake(k, od, do):
    """[(day, "hak" | "sud" | "otkljucavanje" | "fond", entry)]: what happened between two days, for the chart of the price, the oldest first. Only what
    has its exact day; the entry of a fund is ("sad" or "eu", items)."""
    x = [(h["datum"], "hak", h) for h in k["hakovi"]] + [(s["datum"], "sud", s) for s in k["sud"]]
    x += [(e["datum"], "otkljucavanje", e) for e in k["dogadaji"] if e.get("graf")] + [(d, "fond", (gdje, f)) for d, gdje, f in prvi_fond(k["id"])]
    return sorted((o for o in x if len(o[0]) == 10 and od <= o[0] <= do), key=lambda o: o[0])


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


def _iz_serije(now, path):
    """The last whole day of the daily prices (serija.py) in the form of a row of `cijene`, without the amounts."""
    od = dt.datetime.fromtimestamp(now - KRAJ_D * D, dt.timezone.utc).date().isoformat()
    q = _redci("SELECT id, MAX(dan) dan, px, mc FROM serija WHERE dan>=? AND mc>0 GROUP BY id", (od,), path)
    return {r["id"]: {**r, "ts": int(dt.datetime.fromisoformat(r["dan"] + "T00:00:00+00:00").timestamp()) + D, "u_optjecaju": None, "ukupno": None, "najvise": None}
            for r in q}


def trziste(now=None, path=None):
    """{id: {"mc": $ of all tokens on the market, "px", "u_optjecaju", "ponuda": part of all tokens on the market 0..1 or None,
    "ponuda_raste", "zakljucano", "dan", "ts", "staro"}}. ponuda is None for a card with ponuda_sporna. A card without a reading (just
    added, or a week of failures) has the value of the last day in serija, its amounts are None."""
    now = now or time.time()
    z, out = _zadnji("cijene", now, path), {}
    if any(k["id"] not in z for k in kartoni()):
        z = {**_iz_serije(now, path), **z}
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
