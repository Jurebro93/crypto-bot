"""How much a token is mentioned on X (25.12., version 2 and 3 of the quality score).

    iz_objava(tokens, now)   from the posts we already hold (moc.db): how many DIFFERENT accounts named the token in the
                             last 7, 30, 90, 180 and 360 days OF THE DATA. Free. Shown beside the score, no points.
    prolaz(tokens)           the official X API counts posts a day (counts/all, 0.010 $ a request of up to 31 days). PAID:
                             behind "x_brojanje" in kvaliteta/config.json, which ships OFF. With it version 3 of the score
                             has a part for X.
    brojanja(con, mint)      the windows of those counts

A window exists only when every one of its days is covered by data. A day on which our reader read nothing, for any token,
or only a fraction of a usual day, is a hole and not a quiet day (the source closed on 19.12.2026; a new reader starts
small). A search of one token goes back 30 days and stops after about 100 posts (veliki/moc.sweep), so a day also has to be
covered by the searches of THIS token (doseg()): a window before its first search is unknown, one that a search was cut
short in is "at least N" (najmanje), never printed as the whole number. The windows end on the last day that closes a whole week, so an old whole number is shown with its date instead
of a new half one. A token never searched is unknown; a token searched
without a result has zero. Accounts that are paid to post, and bots, are left out. A ticker several tokens share, or that
is an ordinary word, says nothing about this token: unknown."""
import collections
import datetime as dt
import json
import math
import os
import re
import sqlite3
import statistics
import time
import urllib.parse
import urllib.request

D = 86400
PREFIX = "spominjanja: "
PROZORI = (7, 30, 90, 180, 360)
STRANICA = 20             # posts on one page of a search
DAN_CIJEL = 1 / 3         # a day with fewer posts than this share of the usual day was not read whole
RIJECI = frozenset("WEN AURA BAN ARC DREAMS CRIME CLASH HOUSE MOTHER DADDY MOON PUMP DOG CAT MEME LOVE GOLD CASH "
                   "ALPHA BETA HOPE LUCK KING QUEEN BABY MIND FREE REAL THE".split())

URL = "https://api.x.com/2/tweets/counts/all"
KLJUC = "X_API_BEARER"
CIJENA = 0.010            # $ a request
STROP_USD, STROP_D = 10.0, 30     # never more than this in so many days, whatever the config says
SVAKIH_D = 6              # a token is read again after this long (the first read of a token goes back POVIJEST_D)
POVIJEST_D, KOMAD_D = 360, 31
ZAHTJEVA = 150            # requests of one run
UPIT_MAX = 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS spominjanja (mint TEXT, dan TEXT, izvor TEXT, n INTEGER, PRIMARY KEY (mint, dan, izvor)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS x_trosak (ts INTEGER, mint TEXT, usd REAL, stanje TEXT);
"""


# ---------- which tickers name one token only -------------------------------------------------------------------------------

def nejasni(tokens, klasa=()):
    """{mint} whose ticker does not point at this token alone. tokens: [{"mint", "symbol"}]; klasa: [(mint, symbol)] of the
    other known tokens of a real size."""
    from veliki import moc
    po = {}
    for m, s in [(t["mint"], t.get("symbol")) for t in tokens] + list(klasa):
        s = (s or "").strip().upper().lstrip("$")
        if s:
            po.setdefault(s, set()).add(m)
    out = set()
    for t in tokens:
        s = (t.get("symbol") or "").strip().upper().lstrip("$")
        if len(s) < 3 or not s.isalnum() or s in moc.GENERIC or s in RIJECI or len(po.get(s) or ()) > 1:
            out.add(t["mint"])
    return out


# ---------- the posts we hold -----------------------------------------------------------------------------------------------

def _izuzeti(kol_db=None):
    """Paid accounts and bots, lower case."""
    from kol import bots, shillers, store
    out = {h.lower().lstrip("@") for h in shillers.x_handles()}
    p = kol_db or store.DB
    if p and os.path.exists(p):
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            out |= {h.lower().lstrip("@") for h in bots.handles(con)}
        finally:
            con.close()
    return out


def doseg(con, mint, objave):
    """([[from, to]] asked for, [[from, to]] really read) by the searches of one token. Searches older than the first one that
    was written down (moc.dosezi) are judged from the posts they left, carefully: a search that can have filled its first
    page is trusted only as far back as that page reached. objave: [(ts, fetched_ts)] that name the token."""
    from veliki import moc
    x = moc.dosezi(con, mint)
    trazeno, pokriveno = (x["trazeno"], x["pokriveno"]) if x else ([], [])
    stare = {f for (f,) in con.execute("SELECT DISTINCT fetched_ts FROM posts WHERE token=?", (mint,)) if f}
    if not x:
        s = con.execute("SELECT value FROM kv WHERE key=?", (f"s:{mint}",)).fetchone()
        stare |= {int(float(s[0]))} if s and s[0] else set()
    for f in stare:
        if x and f >= x["prvi"]:
            continue
        od = f - moc.SEARCH_DAYS * D
        nadjeno = sorted((t for t, kad in objave if od <= t <= f and (kad or 0) <= f), reverse=True)
        trazeno = trazeno + [[od, f]]
        pokriveno = pokriveno + [[od if len(nadjeno) < STRANICA else nadjeno[STRANICA - 1] + 1, f]]
    return moc.spoji([list(a) for a in trazeno]), moc.spoji([list(a) for a in pokriveno])


def _cijeli_dani(dijelovi):
    return {d for a, b in dijelovi for d in range(-(-a // D), b // D)}


def iz_objava(tokens, now, moc_db=None, kol_db=None, klasa=()):
    """{mint: {"stanje": "ima" | "netrazen" | "nejasan", "do": the last day covered (ts), "prozori": {"7": n or None, ...},
    "najmanje": {"30": n} for the windows a search was cut short in, "placenih": left-out accounts, "pregleda": median views}}; {} without the database. A damaged one raises."""
    from veliki import moc
    p = moc_db or moc.db_path()
    if not p or not os.path.exists(p) or not os.path.getsize(p):
        return {}
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    try:
        po_danu = dict(con.execute("SELECT ts / 86400, COUNT(*) FROM posts WHERE ts <= ? GROUP BY 1", (int(now),)))
        prag = DAN_CIJEL * statistics.median(po_danu.values()) if po_danu else 0
        dani = {d for d, n in po_danu.items() if n >= prag}
        trazen = {k[2:]: float(v) for k, v in con.execute("SELECT key, value FROM kv WHERE key LIKE 's:%'") if v}
        if not dani:
            return {}
        zadnji = max(dani)
        objave = [dict(zip(("id", "handle", "ts", "text", "likes", "views", "followers", "kad"), r)) for r in con.execute(
            "SELECT id, handle, ts, text, likes, views, followers, fetched_ts FROM posts WHERE ts >= ? AND ts <= ?", ((zadnji - 360) * D, int(now)))]
        nej, izuzeti = nejasni(tokens, klasa), _izuzeti(kol_db)
        jasni = [dict(t, symbol=(t.get("symbol") or "").strip().lstrip("$")) for t in tokens if t["mint"] not in nej]
        symmap, _names = moc.symbols(jasni)
        po, kad = {}, {x["id"]: x["kad"] for x in objave}
        for x in moc.mentions_of(objave, symmap, [t["mint"] for t in jasni]):
            po.setdefault(x["token"], []).append(x)
        dosezi = {t["mint"]: doseg(con, t["mint"], [(x["ts"], kad.get(x["id"])) for x in po.get(t["mint"], ())])
                  for t in jasni if t["mint"] in trazen}
    except sqlite3.OperationalError as e:
        if "no such" in str(e):
            return {}
        raise
    finally:
        con.close()
    out = {}
    for t in tokens:
        m = t["mint"]
        if m in nej:
            out[m] = {"stanje": "nejasan"}
            continue
        if m not in trazen:
            out[m] = {"stanje": "netrazen"}
            continue
        trazeno, pokriveno = (_cijeli_dani(x) & dani for x in dosezi[m])
        if not trazeno:
            out[m] = {"stanje": "netrazen"}
            continue
        kraj = max(trazeno)                            # nothing is known after the token was last searched
        kraj = next((k for k in range(kraj, kraj - 60, -1) if all(d in trazeno for d in range(k - 6, k + 1))), kraj)
        red = [x for x in po.get(m, ()) if kraj - PROZORI[-1] < x["ts"] // D <= kraj]
        cisti = [x for x in red if x["handle"].lower() not in izuzeti]
        w, najm = {}, {}
        for n in PROZORI:
            prozor = range(kraj - n + 1, kraj + 1)
            k = len({x["handle"].lower() for x in cisti if x["ts"] // D > kraj - n})
            w[str(n)] = k if all(d in pokriveno for d in prozor) else None
            if w[str(n)] is None and k and all(d in trazeno for d in prozor):
                najm[str(n)] = k
        mj = [x["views"] for x in cisti if x["ts"] // D > kraj - 30 and x["views"]]
        out[m] = {"stanje": "ima", "do": kraj * D, "prozori": w, "najmanje": najm, "placenih": len({x["handle"].lower() for x in red} - {x["handle"].lower() for x in cisti}),
                  "pregleda": int(statistics.median(mj)) if len(mj) >= 5 else None}
    return out


# ---------- the official counts (paid, off) ----------------------------------------------------------------------------------

def upit(simbol, mint, placeni=()):
    """The search of one token: its ticker or address, no retweets, and as many of the accounts left out as fit, in the order
    given (only about 50 do, so the loudest come first: za_izuzeti())."""
    s = (simbol or "").strip().lstrip("$")
    q = f"(${s} OR {mint}) -is:retweet" if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,14}", s) else f"{mint} -is:retweet"
    for h in dict.fromkeys(x.lower().lstrip("@") for x in placeni):
        if re.fullmatch(r"\w{1,15}", h) and len(q) + len(h) + 7 <= UPIT_MAX:
            q += f" -from:{h}"
    return q


def za_izuzeti(con, tokens, moc_db=None, kol_db=None):
    """Paid accounts and bots, the ones with the most posts about these tokens first. Written down at the first use and then
    kept: another list would count something else, and the change against the past would be made up."""
    from kvaliteta import ocjena
    from veliki import moc
    stari = ocjena._kv(con, "x_izuzeti")
    if stari:
        return stari
    lose, kol = _izuzeti(kol_db), collections.Counter()
    p = moc_db or moc.db_path()
    if p and os.path.exists(p) and os.path.getsize(p):
        m = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            nasi = {t["mint"] for t in tokens}
            for h, t, n in m.execute("SELECT lower(handle), token, COUNT(*) FROM posts GROUP BY 1, 2"):
                kol[h] += n if t in nasi else 0
        finally:
            m.close()
    out = sorted(lose, key=lambda h: (-kol[h], h))
    ocjena._kv_put(con, "x_izuzeti", out)
    return out


def _get(url, kljuc):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {kljuc}", "User-Agent": "MemeSonar/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _iso(d):
    return d.isoformat() + "T00:00:00Z"


def potroseno(con, now):
    return con.execute("SELECT COALESCE(SUM(usd), 0) FROM x_trosak WHERE ts > ?", (int(now) - STROP_D * D,)).fetchone()[0]


def prolaz(tokens, now=None, path=None, log=print, get=None, kljuc=None, ukljuceno=None, klasa=(), spavaj=time.sleep, moc_db=None, kol_db=None):
    """One run. tokens: [{"mint", "symbol", "rodjen"}]. Each request is booked before it is sent, so the cap holds also when
    the run dies. Off, without a key or at the cap: no request. Returns the number of requests. Never raises for the source."""
    from kvaliteta import ocjena, prekidaci
    if not (prekidaci.ukljucen("x_brojanje") if ukljuceno is None else ukljuceno):
        return 0
    kljuc = kljuc or os.environ.get(KLJUC)
    if not kljuc:
        log(PREFIX + "nema ključa, ne brojim")
        return 0
    now = int(now or time.time())
    get = get or _get
    danas = dt.datetime.fromtimestamp(now, dt.timezone.utc).date()
    nej = nejasni(tokens, klasa)
    con = ocjena.connect(path)
    n = 0
    try:
        con.executescript(SCHEMA)
        try:
            placeni = za_izuzeti(con, tokens, moc_db, kol_db)
        except sqlite3.Error as e:      # the wrong list would be paid for and kept
            log(PREFIX + f"popis plaćenih računa se ne može pročitati ({type(e).__name__}), ne brojim")
            return 0
        for t in tokens:
            m = t["mint"]
            if m in nej:
                continue
            z = con.execute("SELECT MAX(dan) FROM spominjanja WHERE mint=? AND izvor='x'", (m,)).fetchone()[0]
            od = danas - dt.timedelta(days=POVIJEST_D)
            if t.get("rodjen"):
                od = max(od, dt.datetime.fromtimestamp(t["rodjen"], dt.timezone.utc).date() - dt.timedelta(days=1))
            if z:
                od = max(od, dt.date.fromisoformat(z) + dt.timedelta(days=1))
                if (danas - od).days < SVAKIH_D:
                    continue
            q = upit(t.get("symbol"), m, placeni)
            while od < danas:          # oldest first: a run that stops leaves no hole, the next one goes on from there
                do = min(danas, od + dt.timedelta(days=KOMAD_D))
                if n >= ZAHTJEVA or potroseno(con, now) + CIJENA > STROP_USD + 1e-9:
                    log(PREFIX + ("strop troška" if n < ZAHTJEVA else "ostatak u sljedećem prolazu") + f", {n} zahtjeva, {n * CIJENA:.2f} $")
                    return n
                rid = con.execute("INSERT INTO x_trosak VALUES (?,?,?,'poslano')", (now, m, CIJENA)).lastrowid
                con.commit()
                n += 1
                try:
                    a = get(URL + "?" + urllib.parse.urlencode({"query": q, "granularity": "day", "start_time": _iso(od), "end_time": _iso(do)}), kljuc)
                    po = {x["start"][:10]: int(x["tweet_count"]) for x in a["data"]}
                except Exception as e:  # noqa: BLE001 - the address holds the query only; the key is never printed
                    con.execute("UPDATE x_trosak SET stanje='greska' WHERE rowid=?", (rid,))
                    con.commit()
                    log(PREFIX + f"X ne odgovara ({type(e).__name__}), stajem nakon {n} zahtjeva")
                    return n
                dani = [(od + dt.timedelta(days=k)).isoformat() for k in range((do - od).days)]
                fali = [x for x in dani if x not in po]
                if fali:                # a day the answer leaves out is unknown, not zero: stop here for this token
                    dani = dani[:dani.index(fali[0])]
                con.executemany("INSERT OR REPLACE INTO spominjanja VALUES (?,?,'x',?)", [(m, x, po[x]) for x in dani])
                con.execute("UPDATE x_trosak SET stanje='ok' WHERE rowid=?", (rid,))
                con.commit()
                if fali:
                    break
                od = do
                spavaj(1.1)
        log(PREFIX + f"{n} zahtjeva, {n * CIJENA:.2f} $, zadnjih {STROP_D} dana {potroseno(con, now):.2f} $")
        return n
    finally:
        con.close()


def brojanja(con, mint, now, max_staro_d=SVAKIH_D + 3):
    """{"do", "prozori", "x_rast", "x_kolicina"} of the official counts, None without fresh ones. x_rast: the middle week of
    the last four against the token's own usual week before them, so one loud week does not decide."""
    try:
        r = con.execute("SELECT dan, n FROM spominjanja WHERE mint=? AND izvor='x' ORDER BY dan", (mint,)).fetchall()
    except sqlite3.OperationalError:
        return None
    if not r:
        return None
    kraj = dt.date.fromisoformat(r[-1][0])
    if (dt.datetime.fromtimestamp(now, dt.timezone.utc).date() - kraj).days > max_staro_d:
        return None
    po = dict(r)
    niz = []
    while True:
        k = (kraj - dt.timedelta(days=len(niz))).isoformat()
        if k not in po:
            break
        niz.append(po[k])
    w = {str(n): sum(niz[:n]) if len(niz) >= n else None for n in PROZORI}
    tj = [sum(niz[i:i + 7]) for i in range(0, len(niz) - 6, 7)]
    rast = None
    if len(tj) >= 12:
        rast = math.log2((statistics.median(tj[:4]) + 1) / (statistics.median(tj[4:30]) + 1))
    return {"do": int(dt.datetime(kraj.year, kraj.month, kraj.day, tzinfo=dt.timezone.utc).timestamp()), "prozori": w,
            "x_rast": rast, "x_kolicina": math.log10(1 + w["30"]) if w["30"] is not None else None}
