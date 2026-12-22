"""Upozorenja: the liquidity of a followed token fell suddenly (22.12.2026.; called by upozorenja.tick at most once in
5 minutes, inside league/auto.loop). No network: only what the collectors already store.

    pripremi(con, now, rok)   reads and decides, WITHOUT the write lock of league.db -> the rows to write (usually none)
    upisi(con, redovi)        writes them (the caller holds the lock and commits)
    ocijeni(citanja, now, kp) the rule itself, on plain readings: pure, no database
    pool_sada(mints)          for the page: the pool each token is read from now

Reads: upoz_prati (who follows what since when), midcap.db snap (price and liquidity about every 90 s) with snap_pool
(which pool each reading came from), the token's stored record (every pool together, for one check) and, only for a
token that is about to get an alert, hype.db chain_trades (what the wallets we track did at that time).

What the numbers are. DexScreener's batch answer holds ONE pool of a token, not always the largest and not always the
same one. So a reading is compared only with readings of the SAME pool, a fall that comes with a change of pool says
nothing, and when the stored record shows that all pools together hold more than the pool we read, that pool is a
smaller one of several and its fall is not the token's: no alert.

The price effect. Liquidity in dollars falls with the price although nobody took anything out:
    * constant product pool: with the price at p times the old one the dollars are at sqrt(p) times
    * concentrated and bin pools: between p and sqrt(p) times, never below p (value / price can only grow while the
      price falls), so p is their safe bound
We know the kind only for pumpswap (always constant product); "raydium" and "meteora" are names of several kinds, so
they get the safe bound. A price rise is never held against a pool (expected at most 1). Both must hold: the dollars
fell a lot, and a lot is missing beyond what the price explains.

Sudden and confirmed: the level before is the median of the hours before the newest minutes, and EVERY reading of the
newest minutes must be low. One bad reading cannot make an alert, one good reading holds it back; a slow slide moves
the median along. Old data, too few readings, a pool we do not know: no alert.

At most one alert a token in 24 hours. An alert is written only when the fall began after somebody began to follow the
token; the page shows a user only falls after his own start.
"""
import os
import sqlite3
import time
from statistics import median

from upozorenja import store

# internal, never in a text
SVJEZE_S = 600          # the newest reading may be this old
POTVRDA_S = 600         # every reading of the newest 10 minutes must be low ...
POTVRDA_N, POTVRDA_RASPON_S = 4, 420    # ... at least 4 of them, at least 7 minutes apart
PRIJE_S = 3 * 3600      # the level before: the median of the 3 hours before those minutes ...
PRIJE_N, PRIJE_RASPON_S = 20, 3600      # ... from at least 20 readings over at least an hour
PAD_USD = 0.60          # the dollars are at most this part of the level before
OSTALO = 0.65           # and at most this part of what the price alone would have left
RAZMAK_S = 86400
KP = ("pumpswap",)      # DEXes whose pools are always constant product
CIJENA_PALA = 0.90      # the price "fell with it" from here down
PRODALO_MIN = 2         # tracked wallets that sold, before we name them as what happened at that time
PRODAJE_PRIJE_S = 1800  # their sales are counted from half an hour before the fall
REZERVA_S = 0.4         # stop reading this long before the pass's deadline: time to write what was found
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_OD = {"mint": ""}      # where the next pass starts when a pass had no time for every token


def _hype_path():
    return os.environ.get("HYPE_DB") or os.path.join(ROOT, "hype.db")


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.3)
    except sqlite3.Error:
        return None


def ocekivano(omjer, kp):
    """The part of the dollars a pool keeps when only the price moved (omjer = price now / before)."""
    return min(1.0, omjer ** 0.5 if kp else omjer)


def ocijeni(citanja, now, kp=False):
    """citanja: [(ts, price, liquidity, pool)] oldest first. The fall as a dict, or None (no fall, or not known)."""
    if not citanja or now - citanja[-1][0] > SVJEZE_S:
        return None
    zadnje, pool = citanja[-1][0], citanja[-1][3]
    granica = zadnje - POTVRDA_S
    novo = [c for c in citanja if c[0] >= granica]
    if not pool or any(c[3] != pool for c in novo):
        return None                                     # unknown pool, or it changed in these minutes
    dobro = [c for c in citanja if c[3] == pool and c[1] and c[1] > 0 and c[2] is not None]
    novo = [c for c in dobro if c[0] >= granica]
    prije = [c for c in dobro if granica - PRIJE_S <= c[0] < granica]
    if len(novo) < POTVRDA_N or novo[-1][0] - novo[0][0] < POTVRDA_RASPON_S or now - novo[-1][0] > SVJEZE_S:
        return None
    if len(prije) < PRIJE_N or prije[-1][0] - prije[0][0] < PRIJE_RASPON_S:
        return None
    p0, l0 = median(c[1] for c in prije), median(c[2] for c in prije)
    if not l0 or l0 <= 0:
        return None

    def dio(c):
        return c[2] / (l0 * ocekivano(c[1] / p0, kp))

    def nisko(c):
        return c[2] <= PAD_USD * l0 and dio(c) <= OSTALO
    if not all(nisko(c) for c in novo):
        return None
    pad_ts = novo[0][0]
    for c in reversed(prije):                           # back to the first reading of this low run
        if not nisko(c):
            break
        pad_ts = c[0]
    p1, l1 = median(c[1] for c in novo), median(c[2] for c in novo)
    return {"pad_ts": int(pad_ts), "pool": pool, "liq_prije": l0, "liq_sada": l1, "cijena_prije": p0, "cijena_sada": p1,
            "ostalo": round(l1 / (l0 * ocekivano(p1 / p0, kp)), 4), "zadnje_ts": int(zadnje)}


def _citanja(mcon, tid, now):
    """The readings of one token with the pool of each (snap_pool: one row per change of pool)."""
    od = int(now - SVJEZE_S - POTVRDA_S - PRIJE_S)
    rows = mcon.execute("SELECT ts, px, liq FROM snap WHERE id=? AND ts>=? AND ts<=? ORDER BY ts",
                        (tid, od, int(now) + 60)).fetchall()
    promjene = mcon.execute("SELECT ts, pool FROM snap_pool WHERE id=? ORDER BY ts", (tid,)).fetchall()
    out, k, pool = [], 0, None
    for ts, px, liq in rows:
        while k < len(promjene) and promjene[k][0] <= ts:
            pool = promjene[k][1] or None
            k += 1
        out.append((ts, px, liq, pool))
    return out


def _manji_pool(mint, liq_prije, now):
    """True when the stored record (all pools together) shows that the pool we read is a smaller one of several."""
    try:
        from tokenstranice import podaci
        n = (podaci.zapis_of(mint, now) or {}).get("now") or {}
        return bool(n.get("liq_kind") == "all" and "liq" not in (n.get("staro") or ()) and n.get("liq")
                    and n["liq"] > liq_prije)
    except Exception:  # noqa: BLE001 - no record is no objection
        return False


def _razlog(mint, d, rok):
    """(razlog, n): "novcanici" with how many tracked wallets sold at that time (more than bought), "cijena" when the
    price fell with it, else "nepoznato". It says what happened at the same time, not what caused it."""
    hc = _ro(_hype_path())
    if hc is not None:
        try:
            if rok is not None:
                hc.set_progress_handler(lambda: 1 if time.monotonic() > rok else 0, 2000)
            strane = {}
            # the time index first: these are at most a few hours of rows
            for w, side in hc.execute("SELECT DISTINCT wallet, side FROM chain_trades WHERE ts BETWEEN ? AND ? AND +mint=?",
                                      (d["pad_ts"] - PRODAJE_PRIJE_S, d["zadnje_ts"], mint)):
                strane.setdefault(side, set()).add(w)
            prodalo, kupilo = len(strane.get("sell", ())), len(strane.get("buy", ()))
            if prodalo >= PRODALO_MIN and prodalo > kupilo:
                return "novcanici", prodalo
        except sqlite3.Error:
            pass                                        # not known is a reason we can state
        finally:
            hc.close()
    if d["cijena_sada"] <= CIJENA_PALA * d["cijena_prije"]:
        return "cijena", None
    return "nepoznato", None


def pripremi(con, now, rok=None):
    """The alerts to write, as rows for upisi(). Reads only; league.db is not locked meanwhile."""
    from veliki import midcap
    prati = {m: od for m, od in con.execute("SELECT mint, MIN(ts) FROM upoz_prati WHERE active=1 GROUP BY mint")}
    if not prati:
        return []
    bilo = {r[0] for r in con.execute("SELECT DISTINCT mint FROM upoz_likv WHERE ts>?", (int(now - RAZMAK_S),))}
    mcon = _ro(midcap.db_path())
    if mcon is None:
        return []
    red = sorted(set(prati) - bilo)
    red = [m for m in red if m > _OD["mint"]] + [m for m in red if m <= _OD["mint"]]
    stani = None if rok is None else rok - REZERVA_S
    out = []
    try:
        if not store.has(mcon, "snap_pool"):            # the collector has not run since the update
            return []
        for mint in red:
            if stani is not None and time.monotonic() > stani:
                break
            t = mcon.execute("SELECT id, symbol, pool, dex FROM tokens WHERE mint=?", (mint,)).fetchone()
            if t is not None:
                cit = _citanja(mcon, t[0], now)
                kp = bool(cit) and cit[-1][3] == t[2] and (t[3] or "").lower() in KP
                d = ocijeni(cit, now, kp)
                if d and d["pad_ts"] > (prati[mint] or 0) and not _manji_pool(mint, d["liq_prije"], now):
                    razlog, n = _razlog(mint, d, stani)
                    out.append((mint, t[1], int(now), d["pad_ts"], d["pool"], d["liq_prije"], d["liq_sada"],
                                d["cijena_prije"], d["cijena_sada"], d["ostalo"], razlog, n))
            _OD["mint"] = mint
    finally:
        mcon.close()
    return out


def upisi(con, redovi, log=print):
    con.executemany(f"INSERT OR IGNORE INTO upoz_likv ({', '.join(store.LIKV_COLS[1:])}) VALUES "
                    f"({','.join('?' * (len(store.LIKV_COLS) - 1))})", redovi)
    log(f"upozorenja: likvidnost: {len(redovi)} novih upozorenja", flush=True)
    return len(redovi)


def pool_sada(mint):
    """The pool the token is read from now, or None when we do not know."""
    from veliki import midcap
    mcon = _ro(midcap.db_path())
    if mcon is None:
        return None
    try:
        r = mcon.execute("SELECT p.pool FROM snap_pool p JOIN tokens t ON t.id=p.id WHERE t.mint=? ORDER BY p.ts DESC "
                         "LIMIT 1", (mint,)).fetchone()
        return (r[0] or None) if r else None
    except sqlite3.Error:
        return None
    finally:
        mcon.close()
