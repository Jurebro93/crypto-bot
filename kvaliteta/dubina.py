"""Duboki skup (14.12., val 2; revizija 7.12., prijedlozi 8 i 9; vlasnik 8.12.: "Odobravam sve prijedloge"): ONE small
set of tradeable meme coins that the wallet jobs and the X depth follow. Not a top list by size: a token is in while
people really trade it (24 h volume, liquidity, liquidity against value, number of different traders, a value floor).

    from kvaliteta import dubina
    rows = dubina.skup()        # the members, largest 24 h volume first; [] = "no deep set yet": keep today's behaviour
    mints = dubina.mintovi()    # frozenset of the members' mints
    dubina.skup(svi=True)       # every known token with its status and the reason in words (hr / en)

    python3 kvaliteta/dubina.py prolaz    # the daily pass: one reading, and the weekly decision when it is due
    python3 kvaliteta/dubina.py status    # the last decision, the members, the tokens out and why, the candidates

How it is decided. Once a day zabiljezi() takes one reading of the class store (kvaliteta.db, table klasa: the free
Jupiter response the dashboard already downloads; no network here) and notes for every meme candidate whether it
passes the deep profile that day (table dan). Once a week, on the first pass of an ISO week in Europe/Zagreb,
odluci() decides the membership from the days noted in the last CFG["prozor_dana"] days: a member stays while it
passed at least half of them, a token outside enters when it passed more than half, and the set never grows over
CFG["max_tokena"]. One reading a week swapped a third of the set on one-day numbers (measured 7.12. against 14.12.),
and a pump-day token would enter on a single reading.

A token that leaves is never removed: its row stays with the status "izvan", the reason and the time, and it comes
back by itself when it passes again. No statement in this file removes a row or a table.

Fail safe: a stale or missing class store, the same snapshot twice or a source without trader counts writes nothing
(one line a day says so); a decision is never taken from zero days, never leaves fewer than CFG["min_clanova"]
members and runs in one transaction, so an error leaves the set exactly as it was. skup() never raises.

dubina.db (DUBINA_DB, else DATA_DIR/dubina.db, else the repo folder): one writer (this job), readers read-only.
    skup  one row per token ever kept as a candidate: status u_skupu (member) / izvan (was a member, left: kod = why,
          do_ts = when) / kandidat (seen, not in: kod = what is missing, NULL = passing and waiting for enough days;
          with no reading in the decision window it keeps its last failing reason, else nije_viden);
          od_ts = the last entry, puta = how many times it entered, dana_ok / dana = days passed / days noted at the
          last decision, the newest numbers and their time (broj_ts), odluka_ts = the last applied decision
    dan   one row per token and Zagreb date: did it pass, and the first failing code when it did not
    kv    klasa_ts_zadnji (the class snapshot of the last reading), zabiljezeno_ts, odluka_ts

The floors and the settings below are internal: they never appear in text a user reads (the reasons are words). The
set is a work list, not a list for display: a page that shows one of its tokens applies its own rules (the gate, the
word filter of the public list, noindex) and shows only hr / en, never a code or a floor.
"""
import argparse
import collections
import datetime as dt
import os
import sqlite3
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py: ["kvaliteta/dubina.py", "prolaz"])
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kvaliteta import vrata   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "dubina: "
TZ = "Europe/Zagreb"

# internal settings (never in user text): the window of the weekly decision in calendar days, the fewest noted days a
# later decision needs, the cap, the fewest members a decision may leave, the pre-filter of the daily reading as a
# share of the two floors, the source check (rows, share with a trader count), the read cache in seconds
CFG = {"prozor_dana": 7, "min_dana": 3, "max_tokena": 40, "min_clanova": 10, "pred_filtar": 0.5,
       "izvor_min_redova": 20, "izvor_min_udio": 0.9, "cache_s": 300}
# the owner's two lists, both empty until he decides (14.12.): mints he confirms as meme coins (the gate gets them as
# the caller's own proof, here only) and mints that are never in the set
MEME_POTVRDA = frozenset()
ISKLJUCI = frozenset()

U_SKUPU, IZVAN, KANDIDAT = "u_skupu", "izvan", "kandidat"

# 14.12. (val 2, dubina): the deep set's own floors. Internal: never in text a user reads. The gate's floors stay in
# kvaliteta/vrata.py. "vrijednost" = the collector's lower bound (veliki/config.json data_min_mcap; owner 19.11.)
PRAG_DUBOKI = {"vol24": 50_000.0, "likv": 100_000.0, "udio_likv": 0.005, "trgovaca": 300, "vrijednost": 2_000_000.0,
               "izlaz": 0.75}
MALO_TRGOVACA, PREMALI, SKUP_PUN, ISKLJUCEN = "malo_trgovaca", "premali", "skup_pun", "iskljucen"
NIJE_VIDEN = "nije_viden"   # a candidate with no reading in the decision window and no earlier failing reason
RAZLOG = {   # words, never numbers
    MALO_TRGOVACA: ("Tokenom trguje premalo različitih novčanika.", "Too few different wallets trade the token."),
    PREMALI: ("Token je manji od onih koje pratimo.", "The token is smaller than the ones we track."),
    SKUP_PUN: ("Skup je trenutačno pun.", "The set is full for now."),
    ISKLJUCEN: ("Token je isključen iz skupa.", "The token is excluded from the set."),
    NIJE_VIDEN: ("Nije viđen u zadnjem tjednu.", "Not seen in the last week."),
}
RED = (vrata.BEZ_TRGOVANJA, vrata.TANKA_LIKVIDNOST, MALO_TRGOVACA, PREMALI, vrata.NIJE_MEME, vrata.NEMA_PODATAKA)


def _f(x):
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def razlog(kod, lang="hr"):
    """The plain-language reason of a code of this module or of the gate ('' for an unknown one)."""
    r = RAZLOG.get(kod) or vrata.RAZLOG.get(kod)
    return (r[0] if lang == "hr" else r[1]) if r else ""


def presudi_duboko(c, u_skupu=False):
    """The deep set's verdict from the facts alone: first the gate itself (strict: positive meme evidence), then the
    deep floors. c as for vrata.presudi() plus "traders24". u_skupu: a member leaves only under "izlaz" of a floor."""
    P = PRAG_DUBOKI
    k = P["izlaz"] if u_skupu else 1.0
    osnova = vrata.presudi(c, u_pracenju=u_skupu, strogo=True)
    svi = set(osnova.svi)
    vol, liq, tr = _f(c.get("vol24")), _f(c.get("liq")), _f(c.get("traders24"))
    vrijednost = _f(c.get("mcap")) or _f(c.get("fdv"))
    if vol is not None and vol < P["vol24"] * k:
        svi.add(vrata.BEZ_TRGOVANJA)
    if liq is not None and (liq < P["likv"] * k or (vrijednost and liq < P["udio_likv"] * k * vrijednost)):
        svi.add(vrata.TANKA_LIKVIDNOST)
    if tr is None:
        svi.add(vrata.NEMA_PODATAKA)
    elif tr < P["trgovaca"] * k:
        svi.add(MALO_TRGOVACA)
    if vrijednost and vrijednost < P["vrijednost"] * k:
        svi.add(PREMALI)
    if not svi:
        return vrata.Presuda(True, None, "", "", True, ())
    red = tuple(x for x in RED if x in svi)
    hr, en = vrata.BEZ_POTVRDE if (red[0] == vrata.NIJE_MEME and osnova.meme is None) else (
        RAZLOG.get(red[0]) or vrata.RAZLOG[red[0]])
    return vrata.Presuda(False, red[0], hr, en, osnova.meme, red)


# ---------- dubina.db ------------------------------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS skup (mint TEXT PRIMARY KEY, simbol TEXT, ime TEXT, status TEXT NOT NULL, kod TEXT,
    prvi_ts INTEGER, od_ts INTEGER, do_ts INTEGER, puta INTEGER DEFAULT 0, dana_ok INTEGER, dana INTEGER,
    vol24 REAL, liq REAL, mcap REAL, traders24 INTEGER, broj_ts INTEGER, odluka_ts INTEGER);
CREATE TABLE IF NOT EXISTS dan (mint TEXT, dan TEXT, ok INTEGER, kod TEXT, ts INTEGER,
    PRIMARY KEY (mint, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""
_CACHE = {}   # (path, svi) -> (monotonic time, rows)
_KLJUCEVI = ("mint", "symbol", "name", "status", "kod", "hr", "en", "od_ts", "do_ts", "puta", "dana_ok", "dana",
             "mcap", "liq", "vol24", "traders24", "broj_ts", "odluka_ts")


def db_path():
    if os.environ.get("DUBINA_DB"):
        return os.environ["DUBINA_DB"]
    data = os.environ.get("DATA_DIR")
    if data and os.path.isdir(data):
        return os.path.join(data, "dubina.db")
    return os.path.join(ROOT, "dubina.db")


def connect(path=None):
    """The writer's connection (this job only)."""
    con = sqlite3.connect(path or db_path(), timeout=30)
    try:   # readers (the other jobs) never wait for the job's pass
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        pass
    con.executescript(SCHEMA)
    return con


def ro(path=None):
    """A read-only connection, or None without the file."""
    path = path or db_path()
    con = None
    try:
        if not os.path.exists(path) or not os.path.getsize(path):
            return None
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM skup LIMIT 1")
        return con
    except (sqlite3.Error, OSError):
        if con is not None:
            con.close()
        return None


def _kv(con, k):
    try:
        r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return r[0] if r else None
    except sqlite3.Error:
        return None


def _kv_put(con, k, v):
    con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (k, str(v)))


def _int(x):
    try:
        return int(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def _lokalno(ts):
    """The moment in Europe/Zagreb (the week and the day of this job are local, as the scheduler's daily jobs)."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.fromtimestamp(ts, ZoneInfo(TZ))
    except Exception:  # noqa: BLE001 - no time zone data: UTC is one or two hours off, never a crash
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc)


_PRINT = print   # the default `log` of the functions below


def _reci(log, tekst):
    """One line, always with the prefix; the default writer flushes at once (Render reads the lines live)."""
    if log is _PRINT:
        print(PREFIX + tekst, flush=True)
    else:
        log(PREFIX + tekst)


def _u_komadima(xs, n=500):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


# ---------- the daily reading ----------------------------------------------------------------------------------------
_STUPCI = "mint, symbol, name, tags, launchpad, liq, mcap, fdv, vol24, traders24, ts"


def _procitaj_klase(klase_path, now, zadnji, clanovi):
    """(klasa_ts, candidate rows, rows of the members missing among them) or (None, why not). ONE read-only connection
    to kvaliteta.db, everything fetched and the connection closed before anything is computed or written, so the
    dashboard's writer never waits for this job."""
    p = klase_path or vrata.db_path()
    try:
        if not os.path.exists(p) or not os.path.getsize(p):
            return None, "nema spremišta klasa"
        kcon = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    except (sqlite3.Error, OSError):
        return None, "spremište klasa se ne može otvoriti"
    try:
        r = kcon.execute("SELECT v FROM kv WHERE k='klasa_ts'").fetchone()
        ts = _int(r[0]) if r else None
        if not ts:
            return None, "spremište klasa nema vrijeme upisa"
        if now - ts > vrata.PRAG["broj_max_h"] * 3600:
            return None, f"spremište klasa je staro {(now - ts) / 3600:.0f} h"
        if zadnji and ts <= zadnji:
            return None, "ista snimka klasa je već zabilježena"
        P, udio = PRAG_DUBOKI, CFG["pred_filtar"]
        kandidati = kcon.execute(f"SELECT {_STUPCI} FROM klasa WHERE ts >= ? AND vol24 >= ? AND liq >= ?",
                                 (ts - 3600, P["vol24"] * udio, P["likv"] * udio)).fetchall()
        ima = {r[0] for r in kandidati}
        clanski = []
        for dio in _u_komadima(m for m in clanovi if m not in ima):
            clanski += kcon.execute(f"SELECT {_STUPCI} FROM klasa WHERE mint IN ({','.join('?' * len(dio))})",
                                    dio).fetchall()
        return ts, kandidati, clanski
    except sqlite3.Error:
        return None, "spremište klasa se ne može pročitati"
    finally:
        kcon.close()


def _vlastiti():
    """Our own pump.fun launches are candidates nowhere (veliki/midcap.members does the same)."""
    try:
        from pumptokeni import own
        return frozenset(own.mints() or ())
    except Exception:  # noqa: BLE001
        return frozenset()


def _preskoceni_simboli():
    """The owner's list of 15.11. ("Skip Good Guy": such a symbol never enters any list)."""
    try:
        from veliki import universe
        return frozenset(str(s).strip().upper() for s in universe.SKIP_SYMBOLS)
    except Exception:  # noqa: BLE001
        return frozenset()


def _zadnje_citanje(zab_ts, now):
    if not zab_ts:
        return "još nema nijednog čitanja"
    n = (_lokalno(now).date() - _lokalno(zab_ts).date()).days
    return "zadnje čitanje danas" if n <= 0 else f"zadnje čitanje prije {n} d"


def zabiljezi(now=None, path=None, klase_path=None, log=print):
    """The daily reading: which meme candidates pass the deep profile today. Writes table dan and the numbers of
    skup, or nothing at all (stale store, same snapshot, a source without trader counts). Returns
    {"dan", "kandidata", "prolazi"} or None when nothing was noted."""
    now = int(now or time.time())
    con = connect(path)
    try:
        clanovi = {r[0] for r in con.execute("SELECT mint FROM skup WHERE status=?", (U_SKUPU,))}
        zab_ts = _int(_kv(con, "zabiljezeno_ts"))
        procitano = _procitaj_klase(klase_path, now, _int(_kv(con, "klasa_ts_zadnji")), clanovi)
        zasto = procitano[1] if procitano[0] is None else None
        if zasto is None:
            klasa_ts, kandidati, clanski = procitano
            if len(kandidati) < CFG["izvor_min_redova"]:
                zasto = "izvor ima premalo tokena"
            elif sum(1 for r in kandidati if r[9] is not None) < CFG["izvor_min_udio"] * len(kandidati):
                zasto = "izvor bez broja trgovaca"
        if zasto is not None:
            _reci(log, f"dan nije zabilježen ({zasto}); {_zadnje_citanje(zab_ts, now)}")
            return None
        poznati = set(clanovi)
        for dio in _u_komadima(r[0] for r in kandidati):
            poznati.update(r[0] for r in con.execute(
                f"SELECT mint FROM skup WHERE mint IN ({','.join('?' * len(dio))})", dio))
        vlastiti, preskoci = _vlastiti(), _preskoceni_simboli()
        dan = _lokalno(now).date().isoformat()
        dani, brojke, viden = [], [], set()
        for mint, simbol, ime, tags, pad, liq, mcap, fdv, vol24, tr, ts in list(kandidati) + list(clanski):
            if not mint or mint in viden:
                continue
            viden.add(mint)
            if mint in vlastiti or mint in ISKLJUCI or str(simbol or "").strip().upper() in preskoci:
                continue
            if ts is None or ts < klasa_ts - 3600:   # a member that is no longer on the list: its old row is no number
                continue
            c = {"mint": mint, "symbol": simbol, "name": ime, "tags": tags, "launchpad": pad, "liq": liq, "mcap": mcap,
                 "fdv": fdv, "vol24": vol24, "traders24": tr}
            if mint in MEME_POTVRDA:
                c["meme"] = True
            p = presudi_duboko(c, u_skupu=mint in clanovi)
            if p.meme is not True and mint not in poznati:
                continue
            dani.append((mint, dan, 1 if p.ok else 0, p.kod, now))
            brojke.append((mint, simbol, ime, KANDIDAT, now, _f(vol24), _f(liq), _f(mcap) or _f(fdv), _int(tr), ts))
        zapisani = {r[0] for r in dani}
        for mint in clanovi:   # a member without a fresh class row: we do not know, and that is a day it did not pass
            if mint not in zapisani and mint not in vlastiti and mint not in ISKLJUCI:
                dani.append((mint, dan, 0, vrata.NEMA_PODATAKA, now))
        with con:   # one transaction
            con.executemany("INSERT OR REPLACE INTO dan (mint, dan, ok, kod, ts) VALUES (?,?,?,?,?)", dani)
            # the numbers only: status, od_ts, do_ts and puta of a known token belong to the weekly decision
            con.executemany("""INSERT INTO skup (mint, simbol, ime, status, prvi_ts, vol24, liq, mcap, traders24, broj_ts)
                VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(mint) DO UPDATE SET simbol=excluded.simbol, ime=excluded.ime,
                vol24=excluded.vol24, liq=excluded.liq, mcap=excluded.mcap, traders24=excluded.traders24,
                broj_ts=excluded.broj_ts""", brojke)
            _kv_put(con, "klasa_ts_zadnji", klasa_ts)
            _kv_put(con, "zabiljezeno_ts", now)
    finally:
        con.close()
    _CACHE.clear()
    prolazi = sum(r[2] for r in dani)
    _reci(log, f"dan {dan}: {len(dani)} kandidata, {prolazi} prolazi")
    return {"dan": dan, "kandidata": len(dani), "prolazi": prolazi}


# ---------- the weekly decision --------------------------------------------------------------------------------------

def _najcesci(kodovi):
    """The most frequent failing code of a token's days (ties: the order of presudi_duboko), None without one."""
    if not kodovi:
        return None
    broj = collections.Counter(kodovi)
    return min(broj, key=lambda k: (-broj[k], RED.index(k) if k in RED else len(RED)))


def _odluka(con, now):
    """The decision inside the caller's transaction. None = not due or nothing noted; {"linija"} alone = not applied;
    {"linija", "u_skupu", "uslo", "izaslo", "ceka"} = applied."""
    zadnja = _int(_kv(con, "odluka_ts"))
    danas = _lokalno(now)
    # the pair (ISO year, ISO week): 28.12.2026 is 2026-W53 and 4.1.2027 is 2027-W01
    if zadnja is not None and tuple(_lokalno(zadnja).isocalendar())[:2] == tuple(danas.isocalendar())[:2]:
        return None
    do = danas.date()
    od = do - dt.timedelta(days=CFG["prozor_dana"] - 1)
    ok_dana, kodovi, dani, citani = collections.Counter(), collections.defaultdict(list), set(), set()
    for mint, dan, ok, kod in con.execute("SELECT mint, dan, ok, kod FROM dan WHERE dan >= ? AND dan <= ?",
                                          (od.isoformat(), do.isoformat())):
        dani.add(dan)
        citani.add(mint)
        if ok:
            ok_dana[mint] += 1
        elif kod:
            kodovi[mint].append(kod)
    n_dana = len(dani)
    if not n_dana:   # nothing noted in the window (stale store, refused readings): never an empty set for a week
        return None
    prva = zadnja is None
    if not prva and n_dana < CFG["min_dana"]:
        return {"linija": f"odluka odgođena (zabilježeno {n_dana} od {CFG['min_dana']} dana), skup ostaje"}
    redovi = con.execute("SELECT mint, simbol, status, kod, traders24 FROM skup").fetchall()
    ostaje, izlazi, kvalificirani, ostali = [], [], [], []
    for mint, simbol, status, kod, tr in redovi:
        iskljucen = mint in ISKLJUCI
        k = 0 if iskljucen else ok_dana.get(mint, 0)
        if status == U_SKUPU:
            (ostaje if 2 * k >= n_dana and not iskljucen else izlazi).append(mint)
        # before the first set exists there is no member to protect: a token enters by the rule a member stays by
        elif k and (2 * k > n_dana or (prva and 2 * k >= n_dana)):
            kvalificirani.append((-k, -(tr or 0), mint))
        else:
            ostali.append(mint)
    kvalificirani.sort()
    mjesta = max(0, CFG["max_tokena"] - len(ostaje))   # the cap never pushes a member out
    ulazi = [m for _, _, m in kvalificirani[:mjesta]]
    pun = [m for _, _, m in kvalificirani[mjesta:]]
    n = len(ostaje) + len(ulazi)
    if n < CFG["min_clanova"]:
        return {"linija": f"odluka nije primijenjena (u skupu bi bilo {n}, najmanje je {CFG['min_clanova']}), "
                          "skup ostaje"}
    info = {m: (s or "?", st, kd) for m, s, st, kd, _ in redovi}

    def zasto(mint):
        return ISKLJUCEN if mint in ISKLJUCI else _najcesci(kodovi.get(mint))

    def zasto_ostali(mint):
        """NULL means "passing and waiting", so a row with no reading in the window never gets it: a token that left
        keeps its reason; a candidate keeps its last failing reason, and without one it is "not seen"."""
        kod = zasto(mint)
        if kod or mint in citani:
            return kod
        _, status, stari = info[mint]
        if status == IZVAN:
            return stari
        return stari if stari and stari != SKUP_PUN else NIJE_VIDEN

    con.executemany("UPDATE skup SET kod=NULL WHERE mint=?", [(m,) for m in ostaje])
    con.executemany("UPDATE skup SET status=?, do_ts=?, kod=? WHERE mint=?",
                    [(IZVAN, now, zasto(m), m) for m in izlazi])
    con.executemany("UPDATE skup SET status=?, od_ts=?, do_ts=NULL, kod=NULL, puta=COALESCE(puta, 0) + 1 WHERE mint=?",
                    [(U_SKUPU, now, m) for m in ulazi])
    con.executemany("UPDATE skup SET kod=? WHERE mint=?", [(SKUP_PUN, m) for m in pun])
    # everyone else: what is missing now, or the last known reason while it is not seen at all
    con.executemany("UPDATE skup SET kod=? WHERE mint=?", [(zasto_ostali(m), m) for m in ostali])
    con.executemany("UPDATE skup SET dana_ok=?, dana=?, odluka_ts=? WHERE mint=?",
                    [(ok_dana.get(m, 0), n_dana, now, m) for m in info])   # EVERY row: readers see one decision time
    _kv_put(con, "odluka_ts", now)
    ceka = len(pun) + sum(1 for m in ostali if ok_dana.get(m, 0) and m not in ISKLJUCI)
    uslo = ": " + ", ".join(info[m][0] for m in ulazi) if ulazi else ""
    izaslo = ": " + ", ".join(f"{info[m][0]} ({razlog(zasto(m)).rstrip('.') or 'bez razloga'})"
                              for m in izlazi) if izlazi else ""
    return {"linija": f"tjedna odluka: {n} u skupu (ušlo {len(ulazi)}{uslo}; izašlo {len(izlazi)}{izaslo}); čeka {ceka}",
            "u_skupu": n, "uslo": ulazi, "izaslo": izlazi, "ceka": ceka}


def odluci(now=None, path=None, log=print):
    """The weekly decision (due on the first pass of an ISO week in Europe/Zagreb), all of it in one transaction: an
    error leaves the set unchanged. Returns the applied decision ({"u_skupu", "uslo", "izaslo", "ceka", "linija"}) or
    None (not due, nothing noted, postponed or not applied)."""
    now = int(now or time.time())
    con = connect(path)
    con.isolation_level = None   # the transaction is ours: BEGIN IMMEDIATE ... COMMIT
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            ishod = _odluka(con, now)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()
    _CACHE.clear()
    if not ishod:
        return None
    _reci(log, ishod["linija"])
    return ishod if "u_skupu" in ishod else None


# ---------- THE read function ----------------------------------------------------------------------------------------

def _citaj_skup(path, svi):
    con = ro(path)
    if con is None:
        return []
    try:
        if _int(_kv(con, "odluka_ts")) is None:   # no decision applied yet: no set, for svi=True too
            return []
        gdje = "" if svi else "WHERE status='u_skupu' "
        cur = con.execute(
            "SELECT mint, simbol, ime, status, kod, od_ts, do_ts, puta, dana_ok, dana, mcap, liq, vol24, traders24, "
            f"broj_ts, odluka_ts FROM skup {gdje}ORDER BY CASE status WHEN 'u_skupu' THEN 0 WHEN 'izvan' THEN 1 "
            "ELSE 2 END, vol24 DESC, mint")
        out = []
        for r in cur:
            if r[0] in ISKLJUCI and r[3] == U_SKUPU:   # the owner's list holds at once, for both kinds of read; the
                if not svi:                            # stored row follows at the next weekly decision
                    continue
                r = r[:3] + (IZVAN, ISKLJUCEN) + r[5:]
            out.append(dict(zip(_KLJUCEVI, r[:5] + (razlog(r[4], "hr"), razlog(r[4], "en")) + r[5:])))
        if svi:   # stable: the volume order stays inside each group
            out.sort(key=lambda x: {U_SKUPU: 0, IZVAN: 1}.get(x["status"], 2))
        return out
    finally:
        con.close()


def skup(svi=False, path=None, max_age_s=None):
    """The deep set: [{"mint", "symbol", "name", "status", "kod", "hr", "en", "od_ts", "do_ts", "puta", "dana_ok",
    "dana", "mcap", "liq", "vol24", "traders24", "broj_ts", "odluka_ts"}] of the members, largest 24 h volume first
    (symbol / mcap / liq / vol24 named as in veliki/midcap.members). svi=True: every known token, members first, then
    the tokens that left and the candidates, each with its status and the reason in words (hr / en).

    [] = no deep set (no file, no decision applied yet, or any error): the caller keeps the behaviour it had before
    the set existed and never reads it as "follow nothing". Never raises. Read-only, cached CFG["cache_s"] seconds
    (max_age_s overrides). The last decided set is returned however old it is; odluka_ts in every row is its age.
    A member the owner put on ISKLJUCI is not a member for any reader from that moment (svi=True shows it as izvan)."""
    try:
        p = path or db_path()
        kljuc = (p, bool(svi))
        dob = CFG["cache_s"] if max_age_s is None else max_age_s
        c = _CACHE.get(kljuc)
        if c and time.monotonic() - c[0] < dob:
            return [dict(r) for r in c[1]]
        rows = _citaj_skup(p, bool(svi))
        if rows:
            _CACHE[kljuc] = (time.monotonic(), rows)
        else:
            _CACHE.pop(kljuc, None)
        return [dict(r) for r in rows]
    except Exception:  # noqa: BLE001 - a reader must never fall because of this file
        return []


def mintovi(path=None):
    """frozenset of the members' mints (empty = no deep set yet)."""
    return frozenset(r["mint"] for r in skup(path=path))


# ---------- the job --------------------------------------------------------------------------------------------------

def prolaz(now=None, path=None, klase_path=None, log=print):
    """The daily pass: the reading, then the decision when it is due. Each step on its own: an error in one is one
    line and the other still runs. False when a step raised (the scheduler then tries again)."""
    ok = True
    for ime, korak in (("čitanje", lambda: zabiljezi(now, path, klase_path, log)),
                       ("odluka", lambda: odluci(now, path, log))):
        try:
            korak()
        except Exception as e:  # noqa: BLE001
            ok = False
            _reci(log, f"{ime} nije uspjelo ({type(e).__name__}: {e})")
    return ok


def _kad(ts):
    return _lokalno(ts).strftime("%d.%m.%Y. %H:%M") if ts else "nikad"


def _usd(x):
    x = _f(x)
    if x is None:
        return "?"
    return f"{x / 1e6:.1f} M $" if x >= 1e6 else f"{x / 1e3:.0f} tis. $"


def status(path=None, log=print, kandidata=15):
    """What the owner asks: when was the set decided, who is in with which numbers, who left and why, who waits."""
    con = ro(path)
    if con is None:
        _reci(log, "baze još nema (posao još nije prošao)")
        return
    try:
        odluka, zab = _int(_kv(con, "odluka_ts")), _int(_kv(con, "zabiljezeno_ts"))
        redovi = con.execute(
            "SELECT simbol, status, kod, od_ts, do_ts, puta, dana_ok, dana, mcap, liq, vol24, traders24 FROM skup "
            "ORDER BY CASE status WHEN 'u_skupu' THEN 0 WHEN 'izvan' THEN 1 ELSE 2 END, dana_ok DESC, vol24 DESC, mint"
        ).fetchall()
    except sqlite3.Error as e:
        _reci(log, f"baza se ne može pročitati ({e})")
        return
    finally:
        con.close()
    po = collections.Counter(r[1] for r in redovi)
    _reci(log, f"zadnja odluka {_kad(odluka)}, zadnje čitanje {_kad(zab)}; {po[U_SKUPU]} u skupu, {po[IZVAN]} izvan, "
               f"{po[KANDIDAT]} kandidata")
    ostalo = kandidata
    for simbol, st, kod, od_ts, do_ts, puta, dana_ok, dana, mcap, liq, vol24, tr in redovi:
        dani = f"{dana_ok if dana_ok is not None else '?'}/{dana if dana is not None else '?'} dana"
        if st == U_SKUPU:
            _reci(log, f"  u skupu  {simbol or '?'}: promet {_usd(vol24)}, likvidnost {_usd(liq)}, vrijednost "
                       f"{_usd(mcap)}, trgovaca {tr if tr is not None else '?'}, {dani}, od {_kad(od_ts)}, "
                       f"ulazaka {puta or 0}")
        elif st == IZVAN:
            _reci(log, f"  izvan    {simbol or '?'}: {razlog(kod) or 'bez razloga'} Od {_kad(do_ts)}, {dani}.")
        elif ostalo > 0:
            ostalo -= 1
            _reci(log, f"  kandidat {simbol or '?'}: {razlog(kod) or 'Prolazi, čeka dovoljno dana.'} {dani}.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Duboki skup tokena: dnevno čitanje naših baza i tjedna odluka. Bez mreže.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prolaz", help="dnevno čitanje i, kad je red, tjedna odluka")
    sub.add_parser("status", help="zadnja odluka, članovi, tokeni izvan skupa s razlogom, kandidati")
    a = ap.parse_args(argv)
    if a.cmd == "prolaz":
        return 0 if prolaz() else 1
    status()
    return 0


if __name__ == "__main__":
    sys.exit(main())
