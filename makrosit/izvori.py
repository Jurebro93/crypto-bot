"""One switch per source and place (28.12.2026.): which source may stand behind what a reader sees, and where.

izvori.json has ONE LINE a source: "dohvat" (is it asked at all) and the four places: "javno" (public pages), "app", "obavijesti"
(notifications), "objave" (drafts of posts). A 0 takes everything built on that source off that place, also what was calculated from it
and what is already stored; nothing is deleted. "novo" lists the blocks that show their new source; without the name a block shows the
old one, so both can be collected side by side and one word goes back.
Env IZVORI_UGASI does the same without a deploy of the code, only in the direction OFF: "binance" (every place and no request) or
"binance:javno", separated by commas.

How a block knows its sources: a stored row that is made of changing parts says so itself ("_iz": [sources], written by whoever makes it);
every other row is in OD. A name that stands in neither, a source without a line and a file that cannot be read all mean NO: the block
is then missing instead of shown by mistake (without the file only SIGURNI stay).

    smije(sources, place)           may something made of ALL these sources be shown there
    procisti(name, row, place)      the stored row as that place may read it: whole, without the forbidden parts, or None
    datoteka(name, dict, place)     the same for a measured file of the repository
    dohvat(sources)                 may the collector ask
    novo(block)                     does the block show its new source
    otisak()                        changes with every change of the lines above: the page copies on the disk carry it (ui/pagecache)

place None = our own calculation, nothing is shown (the labels of the demo, the archive): everything passes. Nothing that trades reads this.
"""
import contextlib
import hashlib
import json
import os
import threading

MJESTA = ("javno", "app", "obavijesti", "objave")
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "izvori.json")
SIGURNI = ("coingecko", "hyperliquid", "altme", "sluzbeno", "x", "vlastito")
NAZIV = {"binance": "Binance", "okx": "OKX", "bybit": "Bybit", "kraken": "Kraken", "coinbase": "Coinbase", "deribit": "Deribit", "sp500": "Yahoo", "bitstamp": "Bitstamp",
         "llama": "DefiLlama", "coingecko": "CoinGecko", "hyperliquid": "Hyperliquid", "altme": "alternative.me",
         "sluzbeno": {"hr": "FRED (Federal Reserve Bank of St. Louis)|Federal Reserve|ECB", "en": "FRED (Federal Reserve Bank of St. Louis)|the Federal Reserve|the ECB"}}
# the stored rows of makro_sit.db (snap.src) and the measured files, when they do not say it themselves
OD = {
    "binance": ("binance",), "bybit": ("bybit",), "okx": ("okx",), "okx_fhist": ("okx",), "okx_liq": ("okx",), "cg_deriv": ("coingecko",), "cg_perp": ("coingecko",), "knjiga": ("hyperliquid",), "signali_hl": ("hyperliquid",), "top30cg": ("coingecko", "hyperliquid"), "male": ("hyperliquid", "coingecko", "vlastito"),
    "hyperliquid": ("hyperliquid",), "hl_kitovi": ("hyperliquid",), "coinbase": ("coinbase", "binance"), "sol_cvd": ("binance", "okx"),
    "cg_global": ("coingecko",), "cg_vol": ("coingecko",), "stable": ("llama",), "deribit": ("deribit",),
    "zidovi": ("binance", "okx", "coinbase", "kraken"), "signali": ("binance",), "top30": ("binance", "coingecko", "hyperliquid"),
    "likv": ("binance",), "likv_test": ("binance",), "btcminuta": ("binance", "bybit", "okx", "coinbase"),
    "odbijanje": ("binance", "altme", "sluzbeno", "x"), "vijesti": ("sluzbeno",),
    "fred": ("sluzbeno",), "novac": ("sluzbeno",), "povijest": ("hyperliquid",), "korel": ("coingecko",),      # their core; see procisti()
    "zakljucak": ("binance", "bybit", "okx", "coinbase", "llama", "coingecko", "hyperliquid", "altme", "sluzbeno", "x", "vlastito"),
    "hl_karta": ("hyperliquid",), "hrpe_povijest.json": ("hyperliquid",), "hl_svijece": ("hyperliquid",),
    "vrh_tablica.json": ("llama", "binance"), "volumen_tablica.json": ("llama",),
    "btc_hl.json": ("hyperliquid",), "signali_povijest.json": ("binance",),
    "top30_povijest.json": ("binance",), "vijesti_povijest.json": ("binance",),
}
# rows whose parts stand on their own: part -> its sources; procisti() drops a part, not the row
FRED = {"DGS10": ("sluzbeno",), "DTWEXBGS": ("sluzbeno",), "DFF": ("sluzbeno",), "SP500": ("sp500",)}
NOVAC = {"m2": ("sluzbeno",), "m2_src": ("sluzbeno",), "m3": ("sluzbeno",), "btc": ("bitstamp",), "test": ("sluzbeno", "bitstamp"), "mcap": ("coingecko",)}
POVIJEST = {"bn_fund": ("binance",), "bn_oi": ("binance",), "bn_ls": ("binance",), "hl_fund": ("hyperliquid",), "cbp": ("coinbase", "binance")}
KOREL = {"inf": ("x",), "inf_w": ("x",), "fng": ("altme",), "fund": ("okx", "binance"), "oi": ("okx", "binance"), "stable": ("llama",),
         "dxy": ("sluzbeno",), "exvol": ("coingecko", "llama"), "memevol": ("llama",), "liq": ("binance",),      # exvol: turned into $ with
         "btc": ("llama",), "sol": ("llama",), "tot": ("coingecko",)}                                            # market.db's Bitcoin price
# whom a job of the collector asks and cannot do without (what it asks besides, it asks dohvat() for itself)
PITA = {"binance": ("binance",), "bybit": ("bybit",), "okx": ("okx",), "okx_fhist": ("okx",), "okx_liq": ("okx",), "hyperliquid": ("hyperliquid",),
        "hl_kitovi": ("hyperliquid",), "coinbase": ("coinbase", "binance"), "sol_cvd": ("binance",), "cg_global": ("coingecko",), "cg_vol": ("coingecko",), "cg_perp": ("coingecko",),
        "stable": ("llama",), "deribit": ("deribit",), "signali": ("binance",), "top30": ("binance", "coingecko"), "likv": ("binance",),
        "btcminuta": ("hyperliquid",), "odbijanje": ("hyperliquid",), "hl_svijece": ("hyperliquid",), "knjiga": ("hyperliquid",), "signali_hl": ("hyperliquid",), "top30cg": ("coingecko",)}
BURZE = {"binance": "binance", "binance_f": "binance", "okx": "okx", "bybit": "bybit", "coinbase": "coinbase", "kraken": "kraken", "hyperliquid": "hyperliquid"}
NEPOZNAT = "?"
_C = {"key": None, "v": None}


def _ucitaj():
    """{"izvori": {source: {place: bool}}, "novo": set, "ok": bool}, read again when the file or the env changes."""
    env = os.environ.get("IZVORI_UGASI", "")
    try:
        st = os.stat(FILE)
        key = (st.st_mtime_ns, st.st_size, FILE, env)
    except OSError:
        key = (None, FILE, env)
    if _C["key"] == key:
        return _C["v"]
    polja = ("dohvat",) + MJESTA
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        iz = {k: {p: r.get(p) == 1 for p in polja} for k, r in d["izvori"].items()}
        v = {"izvori": iz, "novo": {str(x) for x in d.get("novo") or []}, "ok": True}
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as e:
        print(f"izvori.json se ne može pročitati ({type(e).__name__}): ostaju samo izvori koji to sigurno smiju", flush=True)
        v = {"izvori": {k: dict.fromkeys(polja, True) for k in SIGURNI}, "novo": set(), "ok": False}
    for x in env.replace(" ", "").split(","):
        ime, _, mjesto = x.partition(":")
        if ime in v["izvori"]:
            v["izvori"][ime].update({mjesto: False} if mjesto in polja else dict.fromkeys(polja, False) if not mjesto else {})
    _C.update(key=key, v=v)
    return v


def smije(izvori, mjesto):
    if mjesto is None:
        return True
    if mjesto not in MJESTA:
        raise ValueError(f"nepoznato mjesto {mjesto}")
    iz = _ucitaj()["izvori"]
    return bool(izvori) and all(iz.get(x, {}).get(mjesto, False) for x in izvori)


def dohvat(izvori):
    iz = _ucitaj()["izvori"]
    return all(iz.get(x, {}).get("dohvat", False) for x in izvori)


# what each block read before and reads now ("novo" in izvori.json picks one): the other side is not on any page, so nobody is told that it is late
ZAMJENA = {"funding": (("binance", "bybit", "okx", "okx_fhist"), ("cg_perp",)), "likvidacije": (("likv", "likv_test", "okx_liq"), ("hl_karta",)),
           "knjiga": (("zidovi",), ("knjiga",)), "signali": (("signali",), ("signali_hl",)),
           "top30": (("top30",), ("top30cg",)), "sati": (("coinbase",), ()), "pomak": (("deribit",), ()), "stabilne": (("stable",), ())}


# sources with one block only: once "novo" holds its word nothing of them is on a page any more, whatever their line above says (28.12.: with the words of the first
# step the public page still named three exchanges and nothing of theirs was on it)
SAMO_U = {"kraken": "knjiga", "deribit": "pomak", "sp500": "dionice", "bitstamp": "novac"}


def nebitni():
    """The sources whose block is drawn from their replacement (or not yet from them)."""
    return {s for blok, (stari, novi) in ZAMJENA.items() for s in (stari if novo(blok) else novi)}


RIJECI = ("funding", "likvidacije", "knjiga", "signali", "top30", "sati", "pomak", "stabilne", "dionice", "korelacije", "novac", "cijene", "bnb", "burze")      # every word "novo" knows
_KAO = threading.local()


@contextlib.contextmanager
def kao(*rijeci):
    """Inside, in this thread only: as if exactly these words stood in "novo" (makrosit/usporedba.py)."""
    prije, _KAO.v = getattr(_KAO, "v", None), frozenset(rijeci)
    try:
        yield
    finally:
        _KAO.v = prije


def cijene():
    """Whose prices stand in market.db and veliki.db: the word "cijene" changes the writer (market/cijene.py)."""
    return ("coingecko",) if novo("cijene") else ("llama",)


def novo(blok):
    v = getattr(_KAO, "v", None)
    return blok in (_ucitaj()["novo"] if v is None else v)


def otisak():
    v = _ucitaj()
    s = json.dumps([sorted((k, *(int(r[m]) for m in MJESTA)) for k, r in v["izvori"].items()), sorted(v["novo"])])
    return hashlib.sha256(s.encode()).hexdigest()[:8]


def od(ime, d=None):
    """The sources of a stored row or file."""
    iz = d.get("_iz") if isinstance(d, dict) else None
    return tuple(iz) if iz else OD.get(ime, (NEPOZNAT,))


def _dio(d, cijeli, mjesto):
    """The parts of d that may be shown; what begins with "_" goes along. None when nothing is left."""
    out = {k: v for k, v in d.items() if k.startswith("_") or smije(cijeli.get(k, (NEPOZNAT,)), mjesto)}
    return out if any(not k.startswith("_") for k in out) else None


def niz(stupac):
    """The series of a column of the links: "btc_f3", "btc0", "tot_f3", "exvol0", "memevol_f3"."""
    return next((n for n in ("memevol", "exvol", "btc", "sol", "tot") if stupac.startswith(n)), stupac)


def _nizovi(d):
    """{series: sources} of one stored run; d["_niz"] wins over KOREL."""
    return {**KOREL, **{k: tuple(v) for k, v in (d.get("_niz") or {}).items()}}


def od_veze(kljuc, d):
    """The sources of one link ("row|column" or "contra")."""
    a, b = ("inf", "btc") if kljuc == "contra" else (kljuc.split("|")[0], niz(kljuc.split("|")[1]))
    iz = _nizovi(d)
    return sorted({*iz.get(a, (NEPOZNAT,)), *iz.get(b, (NEPOZNAT,))})


def _korel(d, mjesto):
    """A link of two series needs the sources of both."""
    iz = _nizovi(d)

    def ok(*nizovi):
        return all(smije(iz.get(n, (NEPOZNAT,)), mjesto) for n in nizovi)

    def veza(k):
        return ok("inf", "btc") if k == "contra" else ok(k.split("|")[0], niz(k.split("|")[1]))
    par = {k: p for k, p in (d.get("pairs") or {}).items() if veza(k)}
    if d.get("pairs") and not par:
        return None
    out = {**d, "pairs": par, "concl": [c for c in d.get("concl") or [] if veza(c["key"])]}
    for k, nizovi in (("contra", ("inf", "btc")), ("chart_inf", ("inf", "btc")), ("chart_vol", ("memevol", "exvol")), ("btc_chart", ("btc",)),
                      ("m2_inf", ("inf", "dxy"))):
        if k in out and not ok(*nizovi):
            out[k] = {} if isinstance(out[k], dict) else []
    out["n"] = {k: v for k, v in (d.get("n") or {}).items() if ok(k)}
    return out


def procisti(ime, d, mjesto):
    if not d or mjesto is None:
        return d or None
    if ime == "fred":
        return _dio({k: v for k, v in d.items() if k != "_errs"}, FRED, mjesto)
    if ime == "novac":
        return _dio({k: v for k, v in d.items() if k != "errs"}, {**NOVAC, **{k: tuple(v) for k, v in (d.get("_dijelovi") or {}).items()}}, mjesto)
    if ime == "povijest":
        return _dio(d, POVIJEST, mjesto)
    if ime == "korel":
        return _korel(d, mjesto)
    if ime == "zidovi" and d.get("ex"):
        return d if smije({BURZE.get(x, NEPOZNAT) for x in d["ex"]}, mjesto) else None
    return d if smije(od(ime, d), mjesto) else None


def datoteka(ime, d, mjesto):
    return d if d and smije(od(ime, d), mjesto) else {}


def burza(ex, mjesto):
    """May the numbers of this one exchange, stored by its own name, be shown."""
    return smije((BURZE.get(ex, NEPOZNAT),), mjesto)


def popis(lang, mjesto="javno"):
    """The names for the line "Sources:" of the public page: what may stand there today and has a block, in the order of izvori.json."""
    out = [x for k in _ucitaj()["izvori"] if k in NAZIV and smije((k,), mjesto) and not novo(SAMO_U.get(k)) for x in (NAZIV[k] if isinstance(NAZIV[k], str) else NAZIV[k][lang]).split("|")]
    return ", ".join(out[:-1]) + (" i " if lang == "hr" else " and ") + out[-1] if len(out) > 1 else "".join(out)
