"""The background step (run_market.py collect, every hour, light): one pass of three small things, never in a page view.

  1. skupi()    looks through the pages of some wallets the way the page picks its tokens (ui/pages._recent,
                ui/novgraf.najbolji_najgori, the jumps) and notes the mints that stand there without a name or an icon.
                Followed and proven wallets first, then the groups and the copy ranking, then the other scored ones; within
                a wallet what its first screen shows, the newest trades first. Tokens that look staged stay out.
  2. pitaj()    Jupiter's free token search, 100 mints a request, at most ZAHTJEVA requests a pass and ZAHTJEVA_DAN a day.
                A token it does not know is asked again after a day, a week, a month, three months. A 429 pauses us for
                half an hour, doubling to six hours.
  3. ikone()    the icon links Jupiter gave, a few a pass, into the icon store of ui/tokenicons (IKONA_DAN a day, our own
                part of the store at most IKONE_MB, nothing while the disk is short).

The health check of new tokens (veliki/provjera.py) lives on the same free limit: 5 requests in 10 seconds, of which its round may
take 4. So we send one request in RAZMAK_S, read when its last round was (midcap.db zdravlje_kv), wait for a round that
is due or running, and send nothing while its own last round went unanswered.
"""
import json
import os
import shutil
import sqlite3
import time
import urllib.error
import urllib.request

from imenik import citaj

URL = "https://lite-api.jup.ag/tokens/v2/search?query="
SKUP = 100
ZAHTJEVA, ZAHTJEVA_DAN, RAZMAK_S = 4, 100, 12
PAUZA_S, PAUZA_MAX_S = 1800, 6 * 3600
D = 86400
OPET_D = (1, 7, 30, 90)          # a token Jupiter does not know; the same steps for an icon that did not arrive
OBNOVI_S = 60 * D                # a known one is read again only in the room left in a request
KRUG_S = 600                     # veliki/provjera.KRUG_S
NOVCANIKA, SKUPI_S = 60, 25      # wallets looked through in a pass, at most this many seconds
UDIO = (40, 12, 8)               # of these: followed, listed, scored; what one group does not need goes to the others
GLEDAJ_S = (6 * 3600, D, 7 * D)  # a followed wallet's page again after this, a listed one's, another's
POPIS_N, SKOK_N, TRADEOVA_MAX = 60, 60, 20000
REDAKA_MAX = 60000               # the table stays small: past this the least needed rows make room
IKONA_PROLAZ, IKONA_DAN, IKONA_S, IKONE_MB = 40, 600, 150, 20
DISK_MIN = 2e9


def _kv(con, k, v=None):
    if v is not None:
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, int(v)))
        con.commit()
        return int(v)
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r[0] if r else 0


def _dnevno(con, k, now, plus=0):
    """The day's counter `k` (UTC day), raised by `plus`."""
    if _kv(con, k + "_dan") != int(now // D):
        _kv(con, k + "_dan", now // D)
        _kv(con, k, 0)
    return _kv(con, k, _kv(con, k) + plus) if plus else _kv(con, k)


def _q(path, sql, args=()):
    con = None
    try:
        con = citaj._ro(path, 3)
        return con.execute(sql, args).fetchall() if con is not None else []
    except sqlite3.Error:
        return []
    finally:
        if con is not None:
            con.close()


# ---------- 1. what the pages show without a name ----------------------------------------------------------------------
def novcanici():
    """[(group, wallet)]: 0 followed or proven, 1 on a list (the groups before a pump, the copy ranking), 2 scored."""
    from ui import data, pravitrade
    from insajderi import store as istore
    out = {}
    try:
        for w in sorted(pravitrade.followed_wallets()):
            out[w] = 0
    except Exception as e:  # noqa: BLE001 - one list missing: the others
        print(f"imenik: popis praćenih: {type(e).__name__}", flush=True)
    for (ms,) in _q(istore.db_path(), "SELECT members FROM i2_pp WHERE cls IN ('prije_pumpe', 'kandidat') "
                                      "ORDER BY (confirmed_ts IS NULL), last_seen DESC LIMIT 400"):
        try:
            for w in json.loads(ms or "[]")[:20]:
                out.setdefault(w, 1)
        except (ValueError, TypeError):
            pass
    rang = data.copy_rank("wallet")
    for w in sorted(rang, key=lambda x: -(rang[x].get("score") or 0))[:1000]:
        out.setdefault(w, 1)
    for (w,) in _q(data.WALLET_DB, "SELECT wallet FROM wallets WHERE stats IS NOT NULL ORDER BY COALESCE(score, -1) DESC LIMIT 5000"):
        out.setdefault(w, 2)
    return [(g, w) for w, g in out.items() if isinstance(w, str) and w]


def tokeni_novcanika(w, skriveni=()):
    """[(place, last trade, mint)]: place 0 = on the wallet's page, 1 = on its full list of positions."""
    from insajderi import store as istore
    from ui import data, novgraf, pages
    from wallets import pnl
    out = {}
    n = _q(data.WALLET_DB, "SELECT COUNT(*) FROM wallet_trades WHERE wallet=?", (w,))
    if n and n[0][0] > TRADEOVA_MAX:      # a bot: its newest tokens, without building every position
        for m, ts in _q(data.WALLET_DB, "SELECT mint, MAX(ts) FROM (SELECT mint, ts FROM wallet_trades WHERE wallet=? "
                                        "ORDER BY ts DESC LIMIT 2000) GROUP BY mint ORDER BY 2 DESC LIMIT ?", (w, POPIS_N)):
            out[m] = (1, ts or 0)
    else:
        rows = data.wallet_trades(w)
        pos = {m: p for m, p in (pnl.positions(rows) if rows else {}).items() if p.get("status") in ("open", "closed")}
        red = pages._recent(pos)
        for p in red[:POPIS_N]:
            out[p["mint"]] = (1, p.get("last_ts") or 0)
        naj, _ = novgraf.najbolji_najgori([p for p in pos.values() if p["status"] == "closed"], skriveni)
        for p in naj + red[:5]:
            out[p["mint"]] = (0, p.get("last_ts") or 0)
    for m, t0 in _q(istore.db_path(), "SELECT e.token, MAX(e.t0) FROM i2_part p CROSS JOIN i2_events e ON e.eid = p.eid "
                                      "WHERE p.wallet = ? GROUP BY e.token ORDER BY 2 DESC LIMIT ?", (w, SKOK_N)):
        out[m] = (0, max(t0 or 0, out.get(m, (0, 0))[1]))
    return [(mj, ts, m) for m, (mj, ts) in out.items() if m not in skriveni]


def _makni_ikonu(m):
    from ui import tokenicons
    try:
        os.remove(tokenicons._files(m)[0])
    except OSError:
        pass


def _oslobodi_redke(con):
    """The table is full: a twentieth of it goes, the least important rows first (Jupiter's unknown ones count as less),
    among equals the oldest trades. Returns the place of the last one removed: what is not better than it stays out."""
    visak = con.execute("SELECT COUNT(*) FROM tokeni").fetchone()[0] - REDAKA_MAX + max(1, REDAKA_MAX // 20)
    prag = None
    for m, b, red, ts in con.execute("SELECT mint, ikona_b, prio + MIN(COALESCE(nema_n, 0), 3), vidjeno FROM tokeni "
                                     "ORDER BY 3 DESC, vidjeno, mint LIMIT ?", (visak,)).fetchall():
        if b:
            _makni_ikonu(m)
        con.execute("DELETE FROM tokeni WHERE mint=?", (m,))
        prag = (red, -(ts or 0))
    return prag


def _na_redu(con, now):
    """The wallets due now, mixed by UDIO: a long list of followed ones must not keep the others out for good."""
    gledano = dict(con.execute("SELECT novcanik, ts FROM gledano"))
    grupe = [[] for _ in UDIO]
    for ts, g, w in sorted((gledano.get(w) or 0, g, w) for g, w in novcanici()):
        if now - ts >= GLEDAJ_S[g]:
            grupe[g].append(w)
    red = [((i + 1) / UDIO[g], g, w) for g, ws in enumerate(grupe) for i, w in enumerate(ws)]
    return [(g, w) for _, g, w in sorted(red)]


def skupi(con, now, stoperica=time.monotonic):
    """Notes the unnamed mints of the wallets whose turn it is. Returns (wallets looked through, new mints, wallets still
    waiting)."""
    from ui import pages, skokpodaci, tokenicons
    red = _na_redu(con, now)
    skriveni = set(pages._namjesteni() or ())
    redaka, prag = con.execute("SELECT COUNT(*) FROM tokeni").fetchone()[0], None
    t0, pregledano, novih = stoperica(), 0, 0
    for g, w in red[:NOVCANIKA]:
        if stoperica() - t0 > SKUPI_S:
            break
        try:
            nadjeno = {m: (mj, ts) for mj, ts, m in tokeni_novcanika(w, skriveni) if tokenicons.MINT.fullmatch(str(m or ""))}
        except Exception as e:  # noqa: BLE001 - one wallet must not stop the pass
            print(f"imenik: novčanik preskočen: {type(e).__name__}", flush=True)
            nadjeno = {}
        ms = list(nadjeno)
        imena = {}
        for i in range(0, len(ms), skokpodaci.NAMES_MAX):
            imena.update(skokpodaci.imena(ms[i:i + skokpodaci.NAMES_MAX], imenik=False))
        for m, (mj, ts) in nadjeno.items():
            na_disku = tokenicons.na_disku(m)
            if m in imena and na_disku:
                continue
            prio = g * 4 + mj * 2 + (1 if m in imena else 0)
            if con.execute("SELECT 1 FROM tokeni WHERE mint=?", (m,)).fetchone():
                con.execute("UPDATE tokeni SET prio=MIN(prio, ?), vidjeno=MAX(vidjeno, ?) WHERE mint=?", (prio, int(ts), m))
                if not na_disku:           # the store let the picture go: its turn comes again
                    con.execute("UPDATE tokeni SET ikona_ts=NULL, ikona_b=0 WHERE mint=? AND ikona_ts < ?", (m, int(now - 7 * D)))
            else:
                if redaka >= REDAKA_MAX:
                    prag = _oslobodi_redke(con)
                    redaka = con.execute("SELECT COUNT(*) FROM tokeni").fetchone()[0]
                if prag and (prio, -int(ts)) >= prag:
                    continue
                redaka += 1
                con.execute("INSERT INTO tokeni (mint, prio, vidjeno) VALUES (?,?,?)", (m, prio, int(ts)))
                novih += 1
        con.execute("INSERT OR REPLACE INTO gledano VALUES (?,?)", (w, int(now)))
        con.commit()                       # no write lock while the next wallet is read
        pregledano += 1
    return pregledano, novih, len(red) - pregledano


# ---------- 2. Jupiter ---------------------------------------------------------------------------------------------------
class Stani(Exception):
    """No more requests in this pass; pauza: seconds to stay away (0 = only until the next pass)."""

    def __init__(self, zasto, pauza=0):
        super().__init__(zasto)
        self.pauza = pauza


def _jupiter(mints):
    """(Jupiter's list, requests left in its window or None)."""
    req = urllib.request.Request(URL + ",".join(mints), headers={"User-Agent": "MemeSonar/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            odg, ostalo = json.loads(r.read(20_000_000)), r.headers.get("x-ratelimit-remaining")
    except urllib.error.HTTPError as e:
        if e.code == 429:
            try:
                cekaj = int(e.headers.get("Retry-After") or 0)
            except (TypeError, ValueError):
                cekaj = 0
            raise Stani("Jupiter traži stanku (429)", max(PAUZA_S, cekaj)) from None
        raise Stani(f"Jupiter nije odgovorio (HTTP {e.code})") from None
    except (OSError, ValueError) as e:
        raise Stani(f"Jupiter nije odgovorio ({type(e).__name__})") from None
    if not isinstance(odg, list):
        raise Stani("Jupiterov odgovor nije popis")
    return odg, int(ostalo) if str(ostalo or "").isdigit() else None


def zdravlje_kaze(now, path=None):
    """Seconds to wait before a request so that the health check has the limit to itself (0 = go), or None: its last
    round went unanswered, so nothing of ours goes out."""
    if path is None:
        from ui import midcaplist
        path = midcaplist.paths().get("midcap")
    kv = dict(_q(path, "SELECT k, v FROM zdravlje_kv WHERE k IN ('krug', 'jupiter')"))
    krug, odgovoreno = kv.get("krug") or 0, kv.get("jupiter") or 0
    proslo = now - krug
    if not krug or not 0 <= proslo <= 3 * KRUG_S:      # the collector is not running: nobody to give way to
        return 0
    if proslo < 25:
        return 25 - proslo
    if odgovoreno < krug:
        return 60 - proslo if proslo < 60 else None
    return 15 if proslo >= KRUG_S - 60 else 0


def _pusti_zdravlje(sat, spavaj):
    """Waits until the health check does not need the limit; Stani when that takes over three minutes."""
    do = sat() + 200
    while True:
        s = zdravlje_kaze(sat())
        if s is None:
            raise Stani("provjera zdravlja nije dobila odgovor, čekamo")
        if s <= 0:
            return
        if sat() + s > do:
            raise Stani("provjera zdravlja je na redu, čekamo")
        spavaj(s)


def _link(u):
    u = str(u or "").strip()
    if u.lower().startswith("http://"):
        u = "https://" + u[7:]
    return u if len(u) <= 500 and u.startswith(("https://", "ipfs://")) and u.isprintable() else None


def _upisi(con, skup, odg, now):
    """One answered request. Returns (known, unknown)."""
    nadjeni = {t["id"]: t for t in odg if isinstance(t, dict) and t.get("id") in skup}
    for m in skup:
        t = nadjeni.get(m)
        if t is None:
            n = con.execute("SELECT nema_n FROM tokeni WHERE mint=?", (m,)).fetchone()[0] or 0
            # one that had a name keeps it: Jupiter forgets dead tokens
            con.execute("UPDATE tokeni SET stanje='nema', ts=?, nema_n=?, sljedece=? WHERE mint=?",
                        (int(now), n + 1, int(now + OPET_D[min(n, len(OPET_D) - 1)] * D), m))
            continue
        ime = citaj.ocisti(t.get("name"), citaj.IME_MAX)
        # a symbol drawn to look like another word: such a token gets no name at all, not even its long one
        simbol = None if citaj.crtano(t.get("symbol")) else citaj.ocisti(t.get("symbol")) or citaj.ocisti(t.get("name"))
        con.execute("UPDATE tokeni SET stanje='ima', ts=?, nema_n=0, sljedece=?, simbol=?, ime=?, ikona=?, potvrden=? WHERE mint=?",
                    (int(now), int(now + OBNOVI_S), simbol, ime,
                     _link(t.get("icon")), int(t.get("isVerified") is True), m))
    con.commit()
    return len(nadjeni), len(skup) - len(nadjeni)


def pitaj(con, now, dohvat=None, sat=time.time, spavaj=time.sleep):
    """At most ZAHTJEVA requests. Returns {"zahtjeva", "ima", "nema", "stao"}."""
    r = {"zahtjeva": 0, "ima": 0, "nema": 0, "stao": None}
    if _kv(con, "pauza_do") > now:
        return dict(r, stao="stanka nakon 429")
    try:
        while r["zahtjeva"] < ZAHTJEVA:
            if _dnevno(con, "zahtjeva", now) >= ZAHTJEVA_DAN:
                raise Stani("dnevni broj upita je potrošen")
            skup = [m for (m,) in con.execute(
                "SELECT mint FROM tokeni WHERE stanje='ceka' OR (stanje='nema' AND sljedece <= ?) "
                "ORDER BY (stanje='nema'), prio, vidjeno DESC, mint LIMIT ?", (int(now), SKUP))]
            if not skup:
                break
            if len(skup) < SKUP:
                skup += [m for (m,) in con.execute("SELECT mint FROM tokeni WHERE stanje='ima' AND sljedece <= ? "
                                                   "ORDER BY sljedece LIMIT ?", (int(now), SKUP - len(skup)))]
            if r["zahtjeva"]:
                spavaj(RAZMAK_S)
            _pusti_zdravlje(sat, spavaj)
            r["zahtjeva"] += 1
            _dnevno(con, "zahtjeva", now, 1)
            odg, ostalo = (dohvat or _jupiter)(skup)
            _kv(con, "pauza_n", 0)
            ima, nema = _upisi(con, skup, odg, now)
            r["ima"] += ima
            r["nema"] += nema
            if ostalo is not None and ostalo < 2:
                raise Stani("Jupiterova granica je blizu")
    except Stani as e:
        r["stao"] = str(e)
        if e.pauza:
            n = _kv(con, "pauza_n")
            _kv(con, "pauza_do", now + min(PAUZA_MAX_S, e.pauza * 2 ** min(n, 8)))
            _kv(con, "pauza_n", n + 1)
    return r


# ---------- 3. icons -----------------------------------------------------------------------------------------------------
def _oslobodi(con, treba, prio):
    """Room for `treba` more bytes under IKONE_MB: our own icons out of the store, the least important first, then the
    oldest, never one more important than `prio`. False (and nothing removed) when that is not enough."""
    ima = con.execute("SELECT COALESCE(SUM(ikona_b), 0), COALESCE(SUM(CASE WHEN prio < ? THEN ikona_b END), 0) FROM tokeni",
                      (prio,)).fetchone()
    zauzeto, najvise = ima[0], IKONE_MB * 1e6
    if ima[1] + max(treba, 1) > najvise:
        return False
    if zauzeto + treba > najvise:
        for m, b in con.execute("SELECT mint, ikona_b FROM tokeni WHERE ikona_b > 0 AND prio >= ? "
                                "ORDER BY prio DESC, ikona_ts", (prio,)).fetchall():
            if zauzeto + treba <= najvise:
                break
            _makni_ikonu(m)
            con.execute("UPDATE tokeni SET ikona_b=0 WHERE mint=?", (m,))
            zauzeto -= b
        con.commit()
    return True


def _slobodno():
    d = citaj.db_path()
    try:
        return shutil.disk_usage(os.path.dirname(os.path.abspath(d))).free
    except OSError:
        return 0


def ikone(con, now, spavaj=time.sleep, stoperica=time.monotonic):
    """A few icons into the store of ui/tokenicons. Returns how many arrived."""
    from ui import tokenicons
    if _slobodno() < DISK_MIN:
        return 0
    t0, stiglo, pokusaja, zn = stoperica(), 0, 0, citaj.poznati()
    if zn is None:                         # without the known coins a copy cannot be told: next pass
        return 0
    for m, link, sim, p, n, prio in con.execute(
            "SELECT mint, ikona, simbol, potvrden, ikona_n, prio FROM tokeni WHERE ikona > '' AND ikona_ts IS NULL AND "
            "ikona_sljedece <= ? ORDER BY prio, vidjeno DESC, mint LIMIT ?", (int(now), 4 * IKONA_PROLAZ)).fetchall():
        if pokusaja >= IKONA_PROLAZ or stoperica() - t0 > IKONA_S or _dnevno(con, "ikona", now) >= IKONA_DAN:
            break
        if tokenicons.na_disku(m):
            con.execute("UPDATE tokeni SET ikona_ts=? WHERE mint=?", (int(now), m))      # not ours: never removed by us
            con.commit()
            continue
        # a copy of a known coin gets no picture either, nor does a token whose name we refused
        if not sim or citaj.kopija(m, sim, p, zn):
            con.execute("UPDATE tokeni SET ikona_sljedece=? WHERE mint=?", (int(now + 30 * D), m))
            con.commit()
            continue
        if not _oslobodi(con, 0, prio):    # our share is full of more important ones; the rest of the list is no better
            break
        if pokusaja:
            spavaj(2)
        pokusaja += 1
        _dnevno(con, "ikona", now, 1)
        slika = tokenicons.iz_linka(link)
        if slika:
            if not _oslobodi(con, len(slika), prio):
                con.execute("UPDATE tokeni SET ikona_sljedece=? WHERE mint=?", (int(now + 7 * D), m))
                con.commit()
                break
            tokenicons.spremi(m, slika)
            con.execute("UPDATE tokeni SET ikona_ts=?, ikona_b=?, ikona_n=0 WHERE mint=?", (int(now), len(slika), m))
            stiglo += 1
        else:
            con.execute("UPDATE tokeni SET ikona_n=?, ikona_sljedece=? WHERE mint=?",
                        ((n or 0) + 1, int(now + OPET_D[min(n or 0, len(OPET_D) - 1)] * D), m))
        con.commit()
    return stiglo


def prolaz(now=None, log=print, dohvat=None):
    """One pass; never raises (the market job it stands in must not fail over a name)."""
    con = None
    try:
        now = now or time.time()
        con = citaj.connect()
        w, novih, zaostalo = skupi(con, now)
        r = pitaj(con, now, dohvat)
        n = ikone(con, now)
        ceka = con.execute("SELECT COUNT(*) FROM tokeni WHERE stanje='ceka'").fetchone()[0]
        log(f"imena tokena: {w} novčanika pregledano, {zaostalo} čeka red, {novih} novih tokena; {r['zahtjeva']} upita, {r['ima']} poznatih, "
            f"{r['nema']} nepoznatih, {ceka} čeka; {n} ikona" + (f"; {r['stao']}" if r["stao"] else ""))
        return dict(r, novcanika=w, zaostalo=zaostalo, novih=novih, ikona=n, ceka=ceka)
    except Exception as e:  # noqa: BLE001
        log(f"imena tokena: prolaz nije uspio: {type(e).__name__}: {e}"[:200])
        return None
    finally:
        if con is not None:
            con.close()
