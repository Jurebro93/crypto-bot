"""imena.db (IMENA_DB, else DATA_DIR/imena.db, else the repo folder) and what the app may show from it.

    tokeni   one row a mint: the cleaned symbol and name, Jupiter's icon link, when it was asked and when to ask again
             stanje: ceka (nobody asked yet) | ima (Jupiter knows it) | nema (it does not)
    gledano  when a wallet's page was last looked through (posao.py)
    kv       the pause after a 429, the day's counters

Names are written by strangers. ocisti() decides what of a name is kept, simboli() never gives the name of a token that
carries a known coin's symbol on another address: the page then shows the address, as before. Reading is a few indexed
look-ups in one small file; every failure answers {}."""
import os
import re
import sqlite3
import threading
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIMBOL_MAX, IME_MAX = 16, 32
WAIT_S = 1.0
POZNATI_S = 600
SCHEMA = """
CREATE TABLE IF NOT EXISTS tokeni (mint TEXT PRIMARY KEY, simbol TEXT, ime TEXT, ikona TEXT, potvrden INTEGER DEFAULT 0,
    ts INTEGER, stanje TEXT NOT NULL DEFAULT 'ceka', nema_n INTEGER DEFAULT 0, sljedece INTEGER DEFAULT 0,
    prio INTEGER DEFAULT 99, vidjeno INTEGER DEFAULT 0, ikona_ts INTEGER, ikona_b INTEGER DEFAULT 0,
    ikona_n INTEGER DEFAULT 0, ikona_sljedece INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS tokeni_red ON tokeni (stanje, prio, vidjeno);
CREATE TABLE IF NOT EXISTS gledano (novcanik TEXT PRIMARY KEY, ts INTEGER);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v INTEGER);
"""


def db_path():
    if os.environ.get("IMENA_DB"):
        return os.environ["IMENA_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "imena.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=10)
    con.executescript(SCHEMA)
    return con


def _ro(path, wait=WAIT_S):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=wait)


# ---------- a stranger's name ------------------------------------------------------------------------------------------
_PRAZNO = dict.fromkeys(map(ord, "\u115f\u1160\u3164\uffa0\u2800"))   # letters and signs that draw nothing
_SLICNO = str.maketrans(dict(zip("авекмнорстухіјѕԁɡαβεικμνορτυχı0134", "abekmhopctyxijsdgabeikmvoptyxioiea")))
_LINK = re.compile(r"://|\bwww\b|\bt\s*\.?\s*me\s*/|@|"
                   r"[\w-]\s*[.․。]\s*(?:com|io|xyz|net|org|app|fun|me|gg|co|ai|dev|finance|site|online|top|club|"
                   r"link|live|pro|vip|win|cash|money|trade|exchange|info|biz|ru|cc|tk|to|ly|eth|sol)(?![a-z])", re.I)
_IZNOS = re.compile(r"(?!\d+$)[+\-−–]?\s*[$€]?\s*\d[\d.,\s]*(?:sol|usdc?|%|[$€]|k|m|x|×)?", re.I)   # "+5 SOL"; "67" is a name
_ADRESA = re.compile(r"…|\.{3}|[1-9A-HJ-NP-Za-km-z]{20,}")
_NASE = ("memesonar",)
# words our own pages print where a token's name could stand: a verdict, a state, a label, a button
_RIJECI = """
admin administrator support podrška podrska official službeno sluzbeno moderator vlasnik owner system sustav sistem
verified verificirano potvrđeno potvrdeno provjereno provjeren provjera checked safe sigurno siguran sigurna trusted
pouzdano pouzdan preporuka preporuceno preporučeno recommended dokazan dokazano proven proventwice dokazandvaput
kopirljiv copyable prolazi passes oprez caution warning upozorenje odbačen odbacen rejected rug scam prijevara
otvoreno otvorena open zatvoreno zatvorena closed ostalitokeni ostali othertokens token tokeni tokens kupi buy prodaj
sell kupnja prodaja kupio prodao bought sold rezultat result ukupno total zarada profit gubitak loss nepoznato unknown
nista ništa nothing novčanik novcanik novčanici novcanici wallet wallets presuda verdict ocjena score prijava login
odjava logout lozinka password postavke settings početna pocetna home error greška greska claim airdrop connectwallet
spojinovcanik spojinovčanik rezultatnepoznat bezprodaje prikažisve prikazisve
"""


def kljuc(s):
    """One spelling for comparing: B0NK, bonk, $BONK and a Cyrillic ВОNК are the same word. "" when no letter is left."""
    s = unicodedata.normalize("NFKD", str(s or "")).casefold().translate(_SLICNO).replace("l", "i")
    return "".join(c for c in s if c.isalnum())


RIJECI = frozenset(kljuc(w) for w in _RIJECI.split())


def ocisti(s, najvise=SIMBOL_MAX):
    """What of a stranger's name we keep, or None: no control, invisible or stacked signs, one line, cut to `najvise`;
    nothing at all when it holds a link, looks like an amount or an address, or is a word of our own pages."""
    s = unicodedata.normalize("NFKC", str(s or "")[:400]).translate(_PRAZNO)
    s = "".join(" " if c.isspace() else c for c in s if c.isspace() or unicodedata.category(c)[0] not in "CM")
    s = " ".join(s.split()).lstrip("$ ").strip()
    if not s or _LINK.search(s) or _ADRESA.search(s) or _IZNOS.fullmatch(s):
        return None
    k = kljuc(s)
    if k in RIJECI or any(kljuc(n) in k for n in _NASE) or not (k or any(unicodedata.category(c) == "So" for c in s)):
        return None
    return s if len(s) <= najvise else s[:najvise - 1].rstrip() + "…"


# ---------- known coins ------------------------------------------------------------------------------------------------
_poznati = {"ts": 0.0, "d": None}
_brava = threading.Lock()


def _procitaj_poznate():
    """{spelling: {mints}} of the coins a reader would take the name for: Jupiter's verified list (public.db), the
    midcaps we follow; the big non-memes (SOL, USDC ...) with an empty set, their address is not on our lists."""
    from ui import coins, midcaplist
    from veliki import universe
    out = {}
    for path, sql in ((coins.DB, "SELECT mint, symbol FROM coins"),
                      (midcaplist.paths().get("midcap"), "SELECT mint, symbol FROM tokens WHERE member=1")):
        con = None
        try:
            con = _ro(path)
            for m, s in con.execute(sql) if con is not None else ():
                if kljuc(s):
                    out.setdefault(kljuc(s), set()).add(m)
        except sqlite3.Error:
            pass
        finally:
            if con is not None:
                con.close()
    for s in universe.NON_MEME | {"BTC", "BNB", "SOLANA", "BITCOIN", "ETHEREUM"}:
        out.setdefault(kljuc(s), set())
    return out


def poznati(now=None):
    now = now or time.time()
    with _brava:
        if _poznati["d"] is None or not 0 <= now - _poznati["ts"] < POZNATI_S:
            _poznati.update(ts=now, d=_procitaj_poznate())
        return _poznati["d"]


def kopija(mint, simbol, potvrden=False, zn=None):
    """Does this token carry the symbol of a known coin that lives on another address? A big non-meme we hold no
    address for counts as itself only when Jupiter has verified it."""
    pravi = (poznati() if zn is None else zn).get(kljuc(simbol))
    if pravi is None or mint in pravi:
        return False
    return bool(pravi) or not potvrden


# ---------- reading ----------------------------------------------------------------------------------------------------
def simboli(mints, path=None):
    """{mint: symbol to show} of the tokens Jupiter named for us; the rest is left out. Never raises, no network."""
    ms, out = [m for m in dict.fromkeys(mints or ()) if m], {}
    con = None
    try:
        con = _ro(path or db_path()) if ms else None
        if con is None:
            return {}
        zn = None
        for i in range(0, len(ms), 400):
            dio = ms[i:i + 400]
            for m, s, p in con.execute("SELECT mint, simbol, potvrden FROM tokeni WHERE simbol > '' AND mint IN "
                                       f"({','.join('?' * len(dio))})", dio):
                zn = poznati() if zn is None else zn
                if not kopija(m, s, p, zn):
                    out[m] = s
    except Exception as e:  # noqa: BLE001 - a name is a nicety; the short address stays
        print(f"imenik: {type(e).__name__}: {e}"[:200], flush=True)
    finally:
        if con is not None:
            con.close()
    return out
