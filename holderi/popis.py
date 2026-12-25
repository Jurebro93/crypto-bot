"""Weekly holder count of the deep set (14.12., val 2, helius-poslovi; revizija 8.12., prijedlog 8: „Holderi dobivaju
tjedno brojanje svih holdera").

For every member of the deep set (kvaliteta/dubina) that has a stored record (zapis), once a week and only inside the
night window, all token accounts with a balance are paged through Helius DAS getTokenAccounts (10 credits a page of
1,000) and the distinct owners of each page are counted (the rule of hype/pulse.holder_count). No owner
is stored, written or logged: the number is kept, and since 25.12. the sums by size of holding (kvaliteta/vlasnici.py).

    prolaz()            the job (run_holderi.py popis; the scheduler calls it every 60 minutes in the night window)
    objavi_iz_knjige()  copies finished counts of the ledger into zapis.db `census` (no network), only with "objavi"
    stanje()            prints the ledger (run_holderi.py popis-stanje; no network)

Switches, holderi/config.json "popis" (only a JSON true turns one on; both ship OFF):
    "ukljuceno"   the count itself. Off: no Helius call, nothing is written.
    "objavi"      publication. Off: the census table stays empty, so every page, the API and the app answer exactly
                  as before; the count is only measured and booked in the ledger.

25.12. (version 2 of the quality score): a second way of reading, Helius getProgramAccountsV2 (1 credit a page of up to
10,000 accounts, empty ones included), for the deep set AND every token of the list. Its switch is "holderi_v2" in
kvaliteta/config.json and ships OFF: it needs the owner's yes. The first night one token is read both ways; the new way
is used only after the two counts agreed within V2_SLAGANJE. The caps, the ledger and the rules below are the same.

Hard caps (a config value can only lower them): NOC_MAX credits a night, TJEDAN_MAX in 7 days, STRANICA_MAX pages a
token, RPS_MAX requests a second; the month's Helius brake (usage/heliuskocnica) halves or stops them; the night's
Helius use of ALL jobs (usage/heliusnoc, 250,000) is checked before every token and an unreadable usage.db means no
spend. A count cut by the window or a cap is never published.

Booking comes before spending (21.12., review): the attempt row is written BEFORE the first request of a token, with
the credits it reserves, and the reservation is raised (a short write) before any page that would pass it. So the
ledger always holds at least what was paid, also when the run is killed or the disk fills up; a ledger that cannot
be written stops the run before the paid call. The row is completed with the real numbers when the token ends.

Ledger (holderi.db, created here): popis (mint, ts, n, stranica, kredita, stanje, napomena), one row per attempt:
    gotov      complete and inside the agreement band of the record's number
    sumnjivo   complete but outside the band (never published; repeated after a week)
    prekinut   cut by the window or a credit cap, or left unfinished by a killed run, napomena "u tijeku" (repeated
               the next night)
    velik      cut by the page cap of a token (never published; not counted again for 30 days, unless the page cap
               is raised above the pages reached)
    greska     the API failed twice (repeated the next night)

This file is a module only: it is never started by its path (holderi/signal.py would shadow the standard library's
signal for a script started inside holderi/).
"""
import json
import os
import sqlite3
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HERE, "config.json")
PREFIX = "popis holdera: "
SKRIPTA = "popis holdera"   # the name of these credits in the usage meter

NOC_MAX = 12_000
TJEDAN_MAX = 36_000
STRANICA_MAX = 1_200
RPS_MAX = 2
STRANICA = 1000        # entries a page
KREDITA_STR = 10       # credits a page (usage/meter.DAS_METHODS)
TJEDAN_S = 7 * 86400
PONOVI_S = 20 * 3600   # a token with a row of any state newer than this is not due
OBJAVA_MAX_S = 7 * 86400
VELIK_S = 30 * 86400   # a token cut by the page cap is not counted again this long (or until the cap is raised)
REZERVA_KORAK = 500    # credits a reservation grows by when a count runs past it
U_TIJEKU = "u tijeku"
V2 = "getProgramAccountsV2"
V2_STRANICA, V2_KREDITA = 10_000, 1
V2_PRAZNIH = 4         # accounts for one holder, the empty ones included (measured on 54 tokens: 3.3)
V2_SLAGANJE = 0.01     # the two ways of reading must agree this closely before the new one is used
V2_PONOVI_S = 7 * 86400   # a failed comparison is tried again after this long
TOKEN_PROGRAMI = ("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
ZADANO = {"ukljuceno": False, "objavi": False, "svakih_d": 7, "kredita_noc": 12000, "kredita_tjedan": 24000,
          "stranica_token_max": 300, "rps": 2, "slaganje_x": 1.5, "slaganje_x_ostalo": 5.0}
GOTOV, SUMNJIVO, PREKINUT, GRESKA, VELIK = "gotov", "sumnjivo", "prekinut", "greska", "velik"
SCHEMA = """
CREATE TABLE IF NOT EXISTS popis (mint TEXT NOT NULL, ts INTEGER NOT NULL, n INTEGER, stranica INTEGER,
    kredita INTEGER, stanje TEXT, napomena TEXT, PRIMARY KEY (mint, ts));
"""


# ---------- config and paths -------------------------------------------------------------------------------------------

def _broj(x, zadano, najvise=None):
    try:
        v = float(x)
    except (TypeError, ValueError):
        v = float(zadano)
    if isinstance(x, bool) or v != v or v < 0:
        v = float(zadano)
    return v if najvise is None else min(v, float(najvise))


def config(path=None):
    """The "popis" block of holderi/config.json over ZADANO, every cap cut to its code ceiling. A file that cannot be
    read or a missing block: everything off."""
    c = dict(ZADANO)
    try:
        with open(path or CFG, encoding="utf-8") as f:
            raw = json.load(f).get("popis")
        if isinstance(raw, dict):
            c.update(raw)
    except (OSError, ValueError, AttributeError):
        pass
    return {"ukljuceno": c.get("ukljuceno") is True, "objavi": c.get("objavi") is True,
            "svakih_d": max(1.0, _broj(c.get("svakih_d"), ZADANO["svakih_d"])),
            "kredita_noc": int(_broj(c.get("kredita_noc"), ZADANO["kredita_noc"], NOC_MAX)),
            "kredita_tjedan": int(_broj(c.get("kredita_tjedan"), ZADANO["kredita_tjedan"], TJEDAN_MAX)),
            "stranica_token_max": int(_broj(c.get("stranica_token_max"), ZADANO["stranica_token_max"], STRANICA_MAX)),
            "rps": max(0.1, _broj(c.get("rps"), ZADANO["rps"], RPS_MAX)),
            "slaganje_x": max(1.0, _broj(c.get("slaganje_x"), ZADANO["slaganje_x"])),
            "slaganje_x_ostalo": max(1.0, _broj(c.get("slaganje_x_ostalo"), ZADANO["slaganje_x_ostalo"]))}


def putovi(paths=None):
    """{"holderi_db", "zapis_db", "usage_db", "config", "lock"}; `paths` overrides (tests: temporary files only)."""
    p = dict(paths or {})
    if not p.get("holderi_db"):
        from holderi import store
        p["holderi_db"] = store.db_path()
    if not p.get("zapis_db"):
        from zapis import pisi
        p["zapis_db"] = pisi.db_path()
    if not p.get("usage_db"):
        from usage import meter
        p["usage_db"] = meter.DB
    p.setdefault("config", CFG)
    if not p.get("lock"):
        p["lock"] = p["holderi_db"] + ".popis.lock"
    return p


# ---------- the seams the tests patch ----------------------------------------------------------------------------------

def _skup():
    """The members of the deep set, [{"mint", "symbol", ...}]; [] on any failure or before the first weekly decision."""
    try:
        from kvaliteta import dubina
        return [r for r in dubina.skup() if r.get("mint")]
    except Exception:  # noqa: BLE001
        return []


def _v2():
    """The owner's switch of the new way of reading (kvaliteta/config.json)."""
    try:
        from kvaliteta import prekidaci
        return prekidaci.ukljucen("holderi_v2")
    except Exception:  # noqa: BLE001
        return False


def _lista():
    """The tokens of the app's list, [{"mint", "symbol"}]; [] on any failure."""
    try:
        from ui import midcaplist
        return [{"mint": t["mint"], "symbol": t.get("symbol")} for t in midcaplist.load()["tokens"] if (t.get("mcap") or 0) >= 1.6e6]
    except Exception:  # noqa: BLE001
        return []


def _zbirka(path, mint, now):
    """The sums of one read (kvaliteta/vlasnici.Zbirka), None when they cannot be prepared: the count goes on without."""
    try:
        from holderi import burze
        from kvaliteta import vlasnici, vrata
        try:
            nasi = vlasnici.nasi_novcanici(holderi_db=path)
            reg = burze.registry()
        except Exception:  # noqa: BLE001 - our wallets or the exchanges can not be read: no sums, they would be wrong
            return None
        con = knjiga(path)
        try:
            return vlasnici.Zbirka(con, mint, now, nasi, reg, vrata.decimale(mint))
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return None


def _spremi_zbirku(path, z, nacin, log, ime):
    if z is None or not z.n:
        return
    con = None
    try:
        con = knjiga(path)
        z.spremi(con, nacin)
        con.commit()
    except Exception as e:  # noqa: BLE001 - extra: the count itself is already booked
        log(PREFIX + f"{ime}: raspodjela holdera nije spremljena ({type(e).__name__})")
    finally:
        if con is not None:
            con.close()


def _ima_kljuc():
    try:
        from wallets import rpc
        return bool(rpc.has_key())
    except Exception:  # noqa: BLE001
        return False


def _zadani_post(rps):
    from wallets import rpc
    rpc.LIMIT.set_rps(rps)   # one pace for this process (the pattern of insajderi/run.py)
    return rpc.post


def _flush():
    try:
        from usage import meter
        meter.flush()
    except Exception:  # noqa: BLE001
        pass


def _kocnica(now, usage_db):
    """1.0 / 0.5 / 0.0 of the month's Helius brake; 1.0 without a reading (the night guard below then decides: an
    unreadable usage.db means no spend). Never creates a file."""
    try:
        if not os.path.isfile(usage_db):
            return 1.0
        from usage import heliuskocnica
        return float(heliuskocnica.factor(now, usage_db))
    except Exception:  # noqa: BLE001
        return 1.0


def _zapis(mint, path):
    """The stored record of one token or None (no page shows a token without one)."""
    try:
        from zapis import citaj
        return citaj.za_token(mint, path=path)
    except Exception:  # noqa: BLE001
        return None


def _zapis_con(path):
    from zapis import pisi
    return pisi.connect(path)


# ---------- the ledger -------------------------------------------------------------------------------------------------

def knjiga(path):
    """A connection to holderi.db with the ledger table (30 s timeout; the caller closes it)."""
    from holderi import store
    con = store.connect(path)
    con.executescript(SCHEMA)
    return con


def _knjiga_ro(path):
    if not path or not os.path.isfile(path) or not os.path.getsize(path):
        return None
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1 FROM popis LIMIT 1")
        return con
    except sqlite3.Error:
        if con is not None:
            con.close()
        return None


def _zbroj(con, od):
    return int(con.execute("SELECT COALESCE(SUM(kredita), 0) FROM popis WHERE ts >= ?", (int(od),)).fetchone()[0] or 0)


def _upisi(path, mint, ts, n, stranica, kredita, stanje, napomena):
    """One attempt into the ledger, in its own short transaction on its own connection. Raises when it cannot.
    -> the ts of the row (its key with mint)."""
    con = knjiga(path)
    try:
        ts = int(ts)
        while con.execute("SELECT 1 FROM popis WHERE mint = ? AND ts = ?", (mint, ts)).fetchone():
            ts += 1   # the key is (mint, ts): an earlier row is never replaced
        con.execute("INSERT INTO popis VALUES (?,?,?,?,?,?,?)",
                    (mint, ts, n, int(stranica), int(kredita), stanje, napomena))
        con.commit()
        return ts
    finally:
        con.close()


def _dopuni(path, mint, ts, **polja):
    """Update the attempt row (mint, ts) of THIS run: a raised reservation, or the real numbers when the token ends.
    Its own short transaction on its own connection. Raises when it cannot (also when the row is not there)."""
    con = knjiga(path)
    try:
        imena = [k for k in ("n", "stranica", "kredita", "stanje", "napomena") if k in polja]
        cur = con.execute("UPDATE popis SET " + ", ".join(k + " = ?" for k in imena) + " WHERE mint = ? AND ts = ?",
                          [polja[k] for k in imena] + [mint, int(ts)])
        if cur.rowcount != 1:
            raise sqlite3.OperationalError("redak pokušaja nije nađen")
        con.commit()
    finally:
        con.close()


def _velik(con, mint, now, max_str, v2=False):
    """The pages reached when the newest attempt of the last 30 days was cut by the page cap and the cap is not
    higher now; else None. Such a token cannot finish, so it is not started again (it would burn the page cap every
    night and use up the week's credits of the other tokens)."""
    r = con.execute("SELECT stanje, stranica FROM popis WHERE mint = ? AND ts > ? AND stanje != ? AND "
                    "(COALESCE(napomena, '') LIKE '%v2%') = ? ORDER BY ts DESC LIMIT 1",
                    (mint, int(now - VELIK_S), PREKINUT, int(v2))).fetchone()   # a page of the two ways is not the same size
    if r and r[0] == VELIK and int(r[1] or 0) >= max_str:
        return int(r[1] or 0)
    return None


def _dospio(con, mint, now, svakih_d):
    """Due: no gotov / sumnjivo row newer than svakih_d days minus 12 h AND no row of any state newer than 20 h."""
    tjedan = now - (svakih_d * 86400 - 43200)
    r = con.execute("SELECT 1 FROM popis WHERE mint = ? AND ((stanje IN (?, ?) AND ts > ?) OR ts > ?) LIMIT 1",
                    (mint, GOTOV, SUMNJIVO, int(tjedan), int(now - PONOVI_S))).fetchone()
    return r is None


# ---------- one count --------------------------------------------------------------------------------------------------

def _istek(e):
    """True for a request that timed out: the provider may have answered, and billed, after we stopped waiting."""
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


def _pitaj(post, params, spavaj, najvise=2, metoda="getTokenAccounts"):
    """(result dict or None, answers received). One retry 5 s after an error answer or an exception. `najvise`: the
    answers the caller can still pay for (every answer is booked, also an error): no retry past it.
    21.12. (val 2, fix C-4): a request that timed out counts as an answer (unknown outcome = paid), so it is in the
    ledger and under the night and week caps; any other exception (no answer at all) stays unbooked."""
    odgovora = 0
    for pokusaj in (0, 1):
        if odgovora >= najvise:
            break
        try:
            a = post(metoda, params)
        except Exception as e:  # noqa: BLE001 - the text of a network error may carry the URL: never logged
            a = None
            if _istek(e):
                odgovora += 1
        if isinstance(a, dict):
            odgovora += 1
            res = a.get("result")
            if "error" not in a and isinstance(res, dict):
                return res, odgovora
        if pokusaj == 0:
            spavaj(5)
    return None, odgovora


def broji(mint, post, sat, max_stranica, max_kredita, spavaj=None, pokrij=None, zbirka=None):
    """Count the holders of one token. -> {"n", "stranica", "kredita", "kraj"}; kraj: "kraj" (the count is complete),
    "prozor" (the night window closed), "strop" (page or credit cap), "greska", "knjiga" (the reservation could not
    be raised). Every answered request is booked (10 credits), also a failed one, and max_kredita is never passed:
    an error answer is retried only when the retry still fits. pokrij(credits) -> bool is asked before every page
    with the most the count will have paid after it; False = no further paid call. The page is dropped right after
    it is counted."""
    from usage import heliusnoc
    spavaj = spavaj or time.sleep
    n, stranica, kredita = 0, 0, 0
    kursor, nacin = None, None   # nacin: "kursor" or "stranica", decided by the first answer
    while True:
        if not heliusnoc.je_noc(sat()):
            return {"n": n, "stranica": stranica, "kredita": kredita, "kraj": "prozor"}
        if stranica >= max_stranica or kredita + KREDITA_STR > max_kredita:
            return {"n": n, "stranica": stranica, "kredita": kredita, "kraj": "strop"}
        params = {"mint": mint, "limit": STRANICA, "options": {"showZeroBalance": False}}
        if nacin == "kursor":
            params["cursor"] = kursor
        elif nacin == "stranica":
            params["page"] = stranica + 1
        najvise = min(2, (max_kredita - kredita) // KREDITA_STR)
        if pokrij is not None and not pokrij(kredita + najvise * KREDITA_STR):
            return {"n": n, "stranica": stranica, "kredita": kredita, "kraj": "knjiga"}
        res, odgovora = _pitaj(post, params, spavaj, najvise)
        kredita += odgovora * KREDITA_STR
        if res is None:   # an error answer whose retry would pass the credit cap is a cut by the cap
            return {"n": n, "stranica": stranica, "kredita": kredita,
                    "kraj": "strop" if 0 < odgovora == najvise < 2 else "greska"}
        racuni = res.get("token_accounts") or []
        n += len({a.get("owner") for a in racuni if isinstance(a, dict) and a.get("owner")})
        if zbirka is not None:
            zbirka.stranica([(a.get("owner"), a.get("amount")) for a in racuni if isinstance(a, dict)])
        stranica += 1
        dalje = res.get("cursor")
        dug = len(racuni)
        del racuni, res
        if nacin is None:
            nacin = "kursor" if dalje else "stranica"
        if nacin == "kursor":
            if not dug or not dalje:   # a short page is NOT the end in this mode
                return {"n": n, "stranica": stranica, "kredita": kredita, "kraj": "kraj"}
            kursor = dalje
        elif dug < STRANICA:
            return {"n": n, "stranica": stranica, "kredita": kredita, "kraj": "kraj"}


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58(b):
    n, s = int.from_bytes(b, "big"), ""
    while n:
        n, r = divmod(n, 58)
        s = _B58[r] + s
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + s


def broji_v2(mint, post, sat, max_stranica, max_kredita, spavaj=None, pokrij=None, zbirka=None):
    """broji() with getProgramAccountsV2: the token's program and decimals first (1 credit), then pages of up to 10,000
    accounts of which only the owner and the amount are asked for. A short page is not the end: the reading goes on
    until the answer has no key or no accounts. A page seen before (the same key again) ends it as an error."""
    import base64
    import binascii
    from usage import heliusnoc
    spavaj = spavaj or time.sleep
    n, stranica, kredita, kljuc, vidjeno, program = 0, 0, 0, None, set(), None

    def kraj(k):
        return {"n": n, "stranica": stranica, "kredita": kredita, "kraj": k}
    while True:
        if not heliusnoc.je_noc(sat()):
            return kraj("prozor")
        if stranica >= max_stranica or kredita + V2_KREDITA > max_kredita:
            return kraj("strop")
        najvise = min(2, max_kredita - kredita)
        if pokrij is not None and not pokrij(kredita + najvise * V2_KREDITA):
            return kraj("knjiga")
        if program is None:
            metoda, params = "getAccountInfo", [mint, {"encoding": "base64"}]
        else:
            f = [{"memcmp": {"offset": 0, "bytes": mint}}] + ([{"dataSize": 165}] if program == TOKEN_PROGRAMI[0] else [])
            o = {"encoding": "base64", "limit": V2_STRANICA, "filters": f, "dataSlice": {"offset": 32, "length": 40}}
            metoda, params = V2, [program, dict(o, paginationKey=kljuc) if kljuc else o]
        res, odgovora = _pitaj(post, params, spavaj, najvise, metoda)
        kredita += odgovora * V2_KREDITA
        if res is None:
            return kraj("strop" if 0 < odgovora == najvise < 2 else "greska")
        try:
            if program is None:
                v = res["value"]
                b = base64.b64decode(v["data"][0])
                if v["owner"] not in TOKEN_PROGRAMI or len(b) < 82:
                    return kraj("greska")
                program = v["owner"]
                if zbirka is not None:
                    zbirka.decimala = b[44]
                continue
            accts = res["accounts"]
            po = {}
            for a in accts:
                b = base64.b64decode(a["account"]["data"][0])
                q = int.from_bytes(b[32:40], "little") if len(b) == 40 else 0
                if q:
                    po[b[:32]] = po.get(b[:32], 0) + q
        except (KeyError, IndexError, TypeError, ValueError, binascii.Error):
            return kraj("greska")
        n += len(po)
        stranica += 1
        if zbirka is not None:
            zbirka.stranica([(_b58(o), q) for o, q in po.items()])
        dalje = res.get("paginationKey")
        if not dalje or not accts:
            return kraj("kraj")
        if dalje in vidjeno:
            return kraj("greska")
        vidjeno.add(dalje)
        kljuc = dalje
        del accts, res, po


def _v2_stanje(con):
    con.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    r = con.execute("SELECT v FROM kv WHERE k = 'popis_v2'").fetchone()
    return json.loads(r[0]) if r else {}


def _v2_upisi(path, x):
    con = knjiga(path)
    try:
        _v2_stanje(con)
        con.execute("INSERT OR REPLACE INTO kv VALUES ('popis_v2', ?)", (json.dumps(x),))
        con.commit()
    finally:
        con.close()


def _slaze_se(n, r, src, cfg):
    """The sanity band by the source of the record's number (counts of different sources count different things)."""
    if n <= 0:
        return False
    if not r:
        return True
    x = cfg["slaganje_x"] if src in ("jup", "census") else cfg["slaganje_x_ostalo"]
    return r / x <= n <= r * x


# ---------- publication ------------------------------------------------------------------------------------------------

def objavi_iz_knjige(now=None, paths=None, log=print, skup=None):
    """For every current member of the deep set: its newest `gotov` count not older than 7 days goes into zapis.db
    `census` when the census row is missing or older. No network. -> rows written (a locked zapis.db: one line, 0;
    the next run tries again)."""
    now = int(now or time.time())
    p = putovi(paths)
    clanovi = _skup() if skup is None else skup
    kon = _knjiga_ro(p["holderi_db"])
    if kon is None or not clanovi:
        return 0
    try:
        novi = []
        for c in clanovi:
            r = kon.execute("SELECT n, ts FROM popis WHERE mint = ? AND stanje = ? AND ts >= ? AND n > 0 "
                            "ORDER BY ts DESC LIMIT 1", (c["mint"], GOTOV, now - OBJAVA_MAX_S)).fetchone()
            if r:
                novi.append((c["mint"], int(r[0]), int(r[1])))
    finally:
        kon.close()
    if not novi:
        return 0
    pisano = 0
    try:
        zc = _zapis_con(p["zapis_db"])
        try:
            for mint, n, ts in novi:
                stari = zc.execute("SELECT ts FROM census WHERE chain = 'solana' AND mint = ?", (mint,)).fetchone()
                if stari is None or int(stari[0] or 0) < ts:
                    zc.execute("INSERT OR REPLACE INTO census (chain, mint, n, ts) VALUES ('solana', ?, ?, ?)",
                               (mint, n, ts))
                    pisano += 1
            zc.commit()
        finally:
            zc.close()
    except sqlite3.Error as e:
        log(PREFIX + f"objava nije upisana ({type(e).__name__}), sljedeći prolaz pokušava ponovno")
        return 0
    if pisano:
        log(PREFIX + f"objavljeno {pisano} brojanja u zapis tokena")
    return pisano


# ---------- the job ----------------------------------------------------------------------------------------------------

def _ime(c):
    return str(c.get("symbol") or c.get("name") or "?")


def prolaz(now=None, log=print, post=None, paths=None, sat=None, spavaj=None):
    """One run. Returns 0, or 1 when a paid count could not be booked (the run stops: no further paid call without a
    booked row). `now` / `sat`: an epoch number / a function returning one (tests); `post`: wallets.rpc.post."""
    from usage import heliusnoc, meter
    if sat is None:
        if now is None:
            sat = time.time
        else:
            t0, n0 = time.time(), float(now)
            sat = (lambda: n0 + (time.time() - t0))
    now = int(sat())
    p = putovi(paths)
    cfg = config(p["config"])
    if not cfg["ukljuceno"] and not cfg["objavi"]:
        log(PREFIX + "isključeno")
        return 0
    try:
        import fcntl
        os.makedirs(os.path.dirname(os.path.abspath(p["lock"])), exist_ok=True)
        brava = open(p["lock"], "w")
        try:
            fcntl.flock(brava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            brava.close()
            log(PREFIX + "drugi prolaz još radi, preskačem")
            return 0
    except (ImportError, OSError):
        log(PREFIX + "brava nije dostupna, preskačem")
        return 0
    try:
        return _prolaz(now, sat, log, post, p, cfg, spavaj, heliusnoc, meter)
    finally:
        brava.close()


def _prolaz(now, sat, log, post, p, cfg, spavaj, heliusnoc, meter):
    clanovi = duboki = _skup()      # only the deep set's counts are published, whoever else is read
    v2, usporedi = _v2(), False
    if v2:
        kon = knjiga(p["holderi_db"])
        try:
            s2 = _v2_stanje(kon)
        finally:
            kon.close()
        usporedi = not s2 or not s2.get("ok") and now - (s2.get("ts") or 0) > V2_PONOVI_S
        v2 = bool(s2.get("ok"))
        if v2:
            ima = {c["mint"] for c in clanovi}
            clanovi = clanovi + [c for c in _lista() if c["mint"] not in ima]
    if not clanovi:
        log(PREFIX + "nema dubokog skupa")
        return 0
    if cfg["objavi"]:
        objavi_iz_knjige(now, p, log, duboki)
    if not cfg["ukljuceno"]:
        log(PREFIX + "brojanje isključeno")
        return 0
    if not heliusnoc.je_noc(now):
        log(PREFIX + "izvan noćnog prozora")
        return 0
    if post is None and not _ima_kljuc():
        log(PREFIX + "nema Helius ključa")
        return 0
    od = heliusnoc.noc_od(now)
    do = heliusnoc.noc_do(now)
    f = _kocnica(now, p["usage_db"])
    strop_noc, strop_tj = int(cfg["kredita_noc"] * f), int(cfg["kredita_tjedan"] * f)
    max_str = cfg["stranica_token_max"]
    kon = knjiga(p["holderi_db"])
    try:
        noc0 = _zbroj(kon, od) if od is not None else 0
        tj0 = _zbroj(kon, now - TJEDAN_S)
        red, nisu_na_redu, ceka_velik, bez_zapisa = [], [], 0, 0
        for c in clanovi:
            v = _velik(kon, c["mint"], now, max_str, v2)
            if v is not None:
                ceka_velik += 1
                log(PREFIX + f"{_ime(c)}: zadnje brojanje stalo je na stropu stranica ({v}), ne brojim "
                             f"(ponovno za 30 dana ili uz viši strop po tokenu)")
                continue
            dospio = _dospio(kon, c["mint"], now, cfg["svakih_d"])
            if not dospio and not (usporedi and _dospio(kon, c["mint"], now, 1)):   # never twice in one night
                continue
            z = _zapis(c["mint"], p["zapis_db"])
            if z is None:
                bez_zapisa += 1
                continue
            try:
                r = int(z.get("holders") or 0)
            except (TypeError, ValueError):
                r = 0
            e = r // STRANICA + 2 if r > 0 else max_str   # no number: reserve the page cap
            if v2 and r > 0:
                e = r * V2_PRAZNIH // V2_STRANICA + 3
            if e > max_str:
                if not dospio:
                    continue
                ceka_velik += 1
                log(PREFIX + f"{_ime(c)}: oko {e} stranica je iznad stropa po tokenu ({max_str}), ne brojim")
                continue
            (red if dospio else nisu_na_redu).append((e, _ime(c), c["mint"], r, str(z.get("holders_src") or "")))
    finally:
        kon.close()
    red.sort(key=lambda x: (x[0], x[1], x[2]))
    if usporedi and not any(x[3] >= 5000 for x in red):   # none is due: the smallest fitting one is read before its time
        red += sorted((x for x in nisu_na_redu if x[3] >= 5000), key=lambda x: x[0])[:1]
    if usporedi:      # one token of a middling size first: it is read both ways
        j = next((i for i, x in enumerate(red) if x[3] >= 5000), len(red) - 1)
        red[:0] = [red.pop(j)] if red else []
    cijena = V2_KREDITA if v2 else KREDITA_STR
    noc, tj, prebrojano, izlaz, stao = noc0, tj0, 0, 0, None
    if od is None or do is None:
        stao = "noćni prozor nije određen"
    elif f <= 0:
        stao = "mjesečna Helius kočnica"
    elif red and post is None:
        post = _zadani_post(cfg["rps"])
    i = 0
    while stao is None and i < len(red):
        e, ime, mint, r, src = red[i]
        t = sat()
        trazi = e * cijena + (r * V2_PRAZNIH // V2_STRANICA + 5 if usporedi else 0)
        _flush()
        ost = heliusnoc.ostalo(t, p["usage_db"])
        if trazi > strop_noc - noc:
            stao = "noćni strop brojanja"
        elif trazi > strop_tj - tj:
            stao = "tjedni strop brojanja"
        elif ost is None:
            stao = "potrošnja noći nije čitljiva"
        elif ost < trazi:
            stao = "noćni strop svih Helius poslova"
        elif not heliusnoc.je_noc(t):
            stao = "noćni prozor se zatvorio"
        elif do - t < e / cfg["rps"] * 1.5:
            stao = "premalo vremena do kraja prozora"
        if stao:
            break
        lim = min(strop_noc - noc, strop_tj - tj, ost)   # trazi <= lim (the checks above)
        opis = (f"zapis {r} ({src or '-'})" if r else "zapis bez broja") + ("; v2" if v2 else "")
        # 21.12. (review): book before spending. The attempt row with its reservation is written before the first
        # request; when that write fails no paid call is made. A killed run leaves the row (prekinut, "u tijeku"),
        # which keeps the credits in the caps and the token out of the queue for 20 h.
        rez = {"kredita": trazi, "ts": None}
        try:
            rez["ts"] = _upisi(p["holderi_db"], mint, t, None, 0, trazi, PREKINUT, opis + "; " + U_TIJEKU)
        except Exception as ex:  # noqa: BLE001
            log(PREFIX + f"{ime}: pokušaj nije upisan u knjigu ({type(ex).__name__}), ne brojim, stajem")
            izlaz, stao = 1, "knjiga nije dostupna"
            break

        def pokrij(treba, rez=rez, mint=mint, lim=lim):
            if treba <= rez["kredita"]:
                return True
            novo = min(max(treba, rez["kredita"] + REZERVA_KORAK), max(lim, treba))
            try:
                _dopuni(p["holderi_db"], mint, rez["ts"], kredita=novo)
            except Exception:  # noqa: BLE001
                return False
            rez["kredita"] = novo
            return True
        zb = _zbirka(p["holderi_db"], mint, t)
        drugi = None
        with meter.as_script(SKRIPTA):
            b = (broji_v2 if v2 else broji)(mint, post, sat, max_str, lim, spavaj, pokrij, zb)
            if usporedi and b["kraj"] == "kraj":
                drugi = broji_v2(mint, post, sat, max_str, lim - b["kredita"], spavaj, lambda k, b=b: pokrij(b["kredita"] + k))
                b["kredita"] += drugi["kredita"]      # the finished count is booked whatever became of the second one
        if b["kraj"] == "kraj":
            stanje_ = GOTOV if _slaze_se(b["n"], r, src, cfg) else SUMNJIVO
        elif b["kraj"] == "greska":
            stanje_ = GRESKA
        elif b["kraj"] == "strop" and b["stranica"] >= max_str:   # the token is larger than the page cap allows
            stanje_ = VELIK
            opis += f"; prekid: strop stranica ({max_str})"
        else:
            stanje_ = PREKINUT
            opis += "; prekid: " + {"prozor": "prozor", "knjiga": "knjiga"}.get(b["kraj"], "strop")
        try:
            if b["kraj"] == "knjiga":
                raise sqlite3.OperationalError("rezervacija nije povećana")
            _dopuni(p["holderi_db"], mint, rez["ts"], n=b["n"], stranica=b["stranica"], kredita=b["kredita"],
                    stanje=stanje_, napomena=opis)
        except Exception as ex:  # noqa: BLE001 - the reserved row stays: it covers what was paid
            log(PREFIX + f"{ime}: brojanje nije upisano u knjigu ({type(ex).__name__}), ostaje rezervacija "
                         f"{rez['kredita']:,} kr., stajem")
            izlaz, stao = 1, "knjiga nije dostupna"
            noc, tj = noc + rez["kredita"], tj + rez["kredita"]
            break
        noc, tj = noc + b["kredita"], tj + b["kredita"]
        if stanje_ == GOTOV:
            _spremi_zbirku(p["holderi_db"], zb, "v2" if v2 else "das", log, ime)
        if drugi is not None:
            usporedi = False
            if drugi["kraj"] == "kraj":
                ok = b["n"] > 0 and abs(drugi["n"] - b["n"]) <= V2_SLAGANJE * b["n"]
                _v2_upisi(p["holderi_db"], {"ok": ok, "das": b["n"], "v2": drugi["n"], "ts": int(t), "stranica": drugi["stranica"]})
                log(PREFIX + f"{ime}: usporedba načina čitanja, stari {b['n']:,}, novi {drugi['n']:,} ({drugi['stranica']} str., "
                             f"{drugi['kredita']} kr.): " + ("slažu se, od sljedeće noći čita novi" if ok else "ne slažu se, ostaje stari"))
            else:
                log(PREFIX + f"{ime}: novi način čitanja nije završio ({drugi['kraj']}), ostaje stari")
        prebrojano += stanje_ == GOTOV
        log(PREFIX + f"{ime}: {stanje_}, {b['n']:,} holdera, {b['stranica']} str., {b['kredita']:,} kr. ({opis})")
        i += 1
    if cfg["objavi"] and prebrojano:
        objavi_iz_knjige(int(sat()), p, log, duboki)
    _flush()
    svi = heliusnoc.potroseno(sat(), p["usage_db"])
    ceka = len(red) - i + ceka_velik
    log(PREFIX + f"noćas {noc:,}/{strop_noc:,} kr., 7 dana {tj:,}/{strop_tj:,} kr.; svi Helius poslovi noćas "
                 f"{'?' if svi is None else format(svi, ',')}/{heliusnoc.STROP_NOC:,}; prebrojano {prebrojano}, "
                 f"čeka {ceka}" + (f", bez zapisa {bez_zapisa}" if bez_zapisa else "")
        + (f"; stao: {stao}" if stao and (i < len(red) or izlaz) else ""))
    return izlaz


# ---------- the ledger for a person ------------------------------------------------------------------------------------

def stanje(now=None, paths=None, log=print):
    """Prints the newest attempt per token (symbol, our count, the record's count and source, the ratio, state, pages,
    credits, time) and the sums of tonight and of 7 days. No network, nothing is written."""
    from usage import heliusnoc
    now = int(now or time.time())
    p = putovi(paths)
    cfg = config(p["config"])
    log(PREFIX + f"brojanje {'uključeno' if cfg['ukljuceno'] else 'isključeno'}, objava "
                 f"{'uključena' if cfg['objavi'] else 'isključena'}")
    kon = _knjiga_ro(p["holderi_db"])
    if kon is None:
        log(PREFIX + "knjiga je prazna")
        return 0
    try:
        imena = {c["mint"]: _ime(c) for c in _skup()}
        rows = kon.execute("SELECT p.mint, p.ts, p.n, p.stranica, p.kredita, p.stanje FROM popis p JOIN "
                           "(SELECT mint, MAX(ts) AS ts FROM popis GROUP BY mint) z ON z.mint = p.mint AND z.ts = p.ts "
                           "ORDER BY p.ts DESC").fetchall()
        for mint, ts, n, stranica, kredita, st in rows:
            z = _zapis(mint, p["zapis_db"]) or {}
            r, src = z.get("holders"), z.get("holders_src") or "-"
            ime = imena.get(mint) or z.get("symbol") or (mint[:6] + "…")
            omjer = f"{n / r:.2f}x" if n and r else "-"
            log(f"  {ime}: naše {n if n is not None else '-'}, zapis {r if r is not None else '-'} ({src}), omjer "
                f"{omjer}, {st}, {stranica} str., {kredita} kr., {time.strftime('%d.%m. %H:%M', time.gmtime(ts))} UTC")
        od = heliusnoc.noc_od(now)
        log(PREFIX + f"noćas {_zbroj(kon, od) if od is not None else 0:,} kr., 7 dana "
                     f"{_zbroj(kon, now - TJEDAN_S):,} kr., pokušaja ukupno "
                     f"{kon.execute('SELECT COUNT(*) FROM popis').fetchone()[0]}")
    finally:
        kon.close()
    return 0
