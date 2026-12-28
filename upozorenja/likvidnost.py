"""Upozorenja: the liquidity of a followed token fell suddenly (22.12.2026.; called by upozorenja.tick at most once in
5 minutes, inside league/auto.loop). No network: only what the collectors already store.

    pripremi(con, now, rok)   reads and decides, WITHOUT the write lock of league.db -> (the rows to write, usually none;
                              did it look at every token before the time was up)
    upisi(con, redovi)        writes them (the caller holds the lock and commits)
    ocijeni(citanja, now, kp) the rule itself, on plain readings: pure, no database
    pool_sada(mint)           for the page: the pool the token is read from now
    nepraceni(mints, now)     for the page: the tokens whose falls we do not report, because we read only a small pool

Reads: upoz_prati (who follows what since when), midcap.db snap (price and liquidity about every 150 s) with snap_pool
(which pool each reading came from), the token's stored record (every pool together, for one check) and, only for a
token that is about to get an alert, hype.db chain_trades (what the wallets we track did at that time).

What the numbers are. DexScreener's batch answer holds ONE pool of a token, not always the largest and not always the
same one. So a reading is compared only with readings of the SAME pool, and a fall that comes with a change of pool says
nothing. The stored record holds the liquidity of all pools together from another source (Jupiter). The two sources do
not agree: on 49 Solana tokens of 2M-200M $ (22.12.) Jupiter's figure was larger than the pool for 31, and for 17 of
these the pool was the deepest one. So "larger" proves nothing: only a figure several times the pool's own level AT THE
TIME OF THE FIGURE makes it a small pool, whose fall is not the token's. Then there is no alert, the page says so, and
the pass logs how many followed tokens that is.

The price effect. Liquidity in dollars falls with the price although nobody took anything out:
    * constant product pool: with the price at p times the old one the dollars are at sqrt(p) times
    * concentrated and bin pools: between p and sqrt(p) times, never below p (value / price can only grow while the
      price falls), so p is their safe bound
The collector stores the kind with the pool. KP lists the constant product ones, checked on live pairs (22.12.: both
halves of the pool worth the same within 5 %: raydium without a label 37 of 37, raydium CPMM 20 of 21, pumpswap 40 of
46; CLMM, DLMM and wp almost never); every other kind gets the safe bound. A price rise is never held against a pool
(expected at most 1). Both must hold: the dollars fell a lot, and a lot is missing beyond what the price explains.
Where only the safe bound is known, a withdrawal together with a price crash cannot be told from the crash. There a
pool that is left almost empty is reported all the same (prazno), and the text says that we cannot separate the two.

Sudden and confirmed: the level before is the median of the hours before the newest minutes, and EVERY reading of the
newest minutes must be low. One bad reading cannot make an alert, one good reading holds it back; a slow slide moves
the median along. The fall lies between the last normal reading and the first low one; when these are far apart (the
collector stood still, or another pool was read) we know neither when it fell nor that it was sudden: no alert. The same
for old data, too few readings and a pool we do not know.

An alert is written only when some follower will see it: the last normal reading is later than his start, and he had no
alert of this token in 24 hours (store.vidljivi, the page's own rule). After an alert only newer readings count, so one
fall is never written twice.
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
PRAZNO = 0.05           # a pool of another kind than KP with at most this part of its dollars left is almost empty
RUPA_S = 1200           # the last normal reading is at most this long before the first low one
KP = ("pumpswap", "raydium", "raydium:CPMM")    # snap_pool.vrsta of the constant product pools
MANJI = 3.0             # all pools together at least this many times the pool: the pool is a small one of several
DRUGI = 1.2             # from here up the alert mentions that a part may be in other pools
OKO_S = 1800            # the pool's level at the time of the all-pool figure: its readings of the half hour before it
CIJENA_PALA = 0.90      # the price "fell with it" from here down
PRODALO_MIN = 2         # tracked wallets that sold, before we name them as what happened at that time
PRODAJE_PRIJE_S = 1800  # their sales are counted from half an hour before the fall
REZERVA_S = 0.4         # stop reading this long before the pass's deadline: time to write what was found
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_OD = {"mint": ""}      # where the next pass starts when a pass had no time for every token
_LOG = {"manji": 0}     # the last logged number of followed tokens we skip because we read only a small pool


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

    def povuceno(c):
        return c[2] <= PAD_USD * l0 and dio(c) <= OSTALO

    def gotovo_prazan(c):
        return c[2] <= PRAZNO * l0
    nisko, prazno = povuceno, False
    if not all(povuceno(c) for c in novo):
        if kp or not all(gotovo_prazan(c) for c in novo):
            return None
        nisko, prazno = gotovo_prazan, True
    pad_ts, prije_ts = novo[0][0], None
    for c in reversed(prije):                           # back to the first reading of this low run
        if not nisko(c):
            prije_ts = c[0]
            break
        pad_ts = c[0]
    if prije_ts is None or pad_ts - prije_ts > RUPA_S:
        return None                                     # when it fell is not known
    p1, l1 = median(c[1] for c in novo), median(c[2] for c in novo)
    return {"pad_ts": int(pad_ts), "prije_ts": int(prije_ts), "prazno": prazno, "pool": pool, "liq_prije": l0, "liq_sada": l1,
            "cijena_prije": p0, "cijena_sada": p1, "ostalo": round(l1 / (l0 * ocekivano(p1 / p0, kp)), 4), "zadnje_ts": int(zadnje)}


def _pooli(mcon, tid):
    """[(ts, pool, vrsta)] of one token, oldest first: one row per change."""
    return mcon.execute("SELECT ts, pool, vrsta FROM snap_pool WHERE id=? ORDER BY ts", (tid,)).fetchall()


def _citanja(mcon, tid, od, do, pooli):
    """The readings of one token in [od, do] with the pool of each."""
    out, k, pool = [], 0, None
    for ts, px, liq in mcon.execute("SELECT ts, px, liq FROM snap WHERE id=? AND ts>=? AND ts<=? ORDER BY ts",
                                    (tid, int(od), int(do))):
        while k < len(pooli) and pooli[k][0] <= ts:
            pool = pooli[k][1] or None
            k += 1
        out.append((ts, px, liq, pool))
    return out


def _zapisi(mints, now):
    """{mint: (all-pool liquidity, its time)} of the tokens whose stored record has a fresh one."""
    try:
        from tokenstranice import podaci
        out = {}
        for m, z in podaci.zapisi_of(mints, now).items():
            n = z.get("now") or {}
            if n.get("liq_kind") == "all" and "liq" not in (n.get("staro") or ()) and n.get("liq") and n.get("liq_ts"):
                out[m] = (float(n["liq"]), int(n["liq_ts"]))
        return out
    except Exception:  # noqa: BLE001 - no record is no objection
        return {}


def _svi_omjer(mcon, tid, pooli, svi):
    """How many times the pool we read now all pools together are, or None when not known. Both sides from the same
    time: a figure from before a fall, held against the level after it, would make any pool look small."""
    if not svi or not pooli or not pooli[-1][1]:
        return None
    razina = [c[2] for c in _citanja(mcon, tid, svi[1] - OKO_S, svi[1] + 120, pooli) if c[3] == pooli[-1][1] and c[2]]
    return round(svi[0] / median(razina), 2) if razina else None


class _Baze:
    """The open databases of the readings: the collector's, and that of the few tokens only the app follows (28.12., veliki/dodatni.py)."""

    def __init__(self):
        from veliki import dodatni, midcap
        self.glavna = _ro(midcap.db_path())
        self.nasi = dodatni.svi() if self.glavna is not None else ()
        self.druga = _ro(dodatni.db_path()) if self.nasi else None

    def za(self, mint):
        return self.druga if self.druga is not None and mint in self.nasi else self.glavna

    def close(self):
        for c in (self.glavna, self.druga):
            if c is not None:
                c.close()


def nepraceni(mints, now):
    """The tokens of `mints` whose falls we do not report because the pool we read is a small one of several."""
    svi = _zapisi(mints, now)
    if not svi:
        return set()
    baze = _Baze()
    if baze.glavna is None:
        return set()
    out = set()
    try:
        for m in svi:
            mcon = baze.za(m)
            t = mcon.execute("SELECT id FROM tokens WHERE mint=?", (m,)).fetchone()
            if t and (_svi_omjer(mcon, t[0], _pooli(mcon, t[0]), svi[m]) or 0) >= MANJI:
                out.add(m)
    except sqlite3.Error:                               # no snap_pool yet, or the file is busy
        pass
    finally:
        baze.close()
    return out


def _razlog(mint, d, rok):
    """(razlog, n): "novcanici" with how many tracked wallets sold at that time (more than bought), "cijena" when the
    price fell with it ("cijena_mozda" when we cannot tell a withdrawal from the price fall), else "nepoznato". It says
    what happened at the same time, not what caused it."""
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
    if d["prazno"]:
        return "cijena_mozda", None
    if d["cijena_sada"] <= CIJENA_PALA * d["cijena_prije"]:
        return "cijena", None
    return "nepoznato", None


def _ocijeni_token(mcon, tid, pooli, now, odkad, bilo):
    """The new fall of one token that at least one follower will see, or None. odkad: the start of each follower;
    bilo: the token's alerts so far, oldest first."""
    ceka = []                                           # followers who saw no alert of this token in 24 hours
    for f in odkad:
        v = store.vidljivi(bilo, f)
        if not v or now - v[-1]["ts"] >= store.RAZMAK_S:
            ceka.append(f)
    if not ceka:
        return None
    od = max(now - SVJEZE_S - POTVRDA_S - PRIJE_S, bilo[-1]["ts"] + 1 if bilo else 0)
    cit = _citanja(mcon, tid, od, now + 60, pooli)
    vrste = {v for _t, p, v in pooli if p and p == cit[-1][3]} if cit else set()
    d = ocijeni(cit, now, bool(vrste) and vrste <= set(KP))
    return d if d and d["prije_ts"] > min(ceka) else None


def pripremi(con, now, rok=None, log=print):
    """(the alerts to write, as rows for upisi(); True when every token was looked at). Reads only; league.db is not
    locked meanwhile."""
    prati = {}
    for m, od in con.execute("SELECT DISTINCT mint, ts FROM upoz_prati WHERE active=1"):
        prati.setdefault(m, []).append(od or 0)
    if not prati:
        return [], True
    baze = _Baze()
    if baze.glavna is None:
        return [], True
    red = sorted(prati)
    red = [m for m in red if m > _OD["mint"]] + [m for m in red if m <= _OD["mint"]]
    stani = None if rok is None else rok - REZERVA_S
    out, manji, cijelo = [], 0, True
    try:
        if not store.has(baze.glavna, "snap_pool"):      # the collector has not run since the update
            return [], True
        svi = _zapisi(red, now)
        for mint in red:
            if stani is not None and time.monotonic() > stani:
                cijelo = False
                break
            mcon = baze.za(mint)
            t = mcon.execute("SELECT id, symbol FROM tokens WHERE mint=?", (mint,)).fetchone()
            if t is not None:
                pooli = _pooli(mcon, t[0])
                omjer = _svi_omjer(mcon, t[0], pooli, svi.get(mint))
                if (omjer or 0) >= MANJI:
                    manji += 1
                else:
                    d = _ocijeni_token(mcon, t[0], pooli, now, prati[mint], store.padovi(con, mint))
                    if d:
                        razlog, n = _razlog(mint, d, stani)
                        out.append((mint, t[1], int(now), d["pad_ts"], d["prije_ts"], d["pool"], d["liq_prije"],
                                    d["liq_sada"], d["cijena_prije"], d["cijena_sada"], d["ostalo"], razlog, n, omjer))
            _OD["mint"] = mint
    finally:
        baze.close()
    if cijelo and manji != _LOG["manji"]:
        _LOG["manji"] = manji
        log(f"upozorenja: likvidnost: {manji} od {len(prati)} praćenih tokena preskačemo, čitamo samo manji pool",
            flush=True)
    return out, cijelo


def upisi(con, redovi, log=print):
    con.executemany(f"INSERT OR IGNORE INTO upoz_likv ({', '.join(store.LIKV_COLS[1:])}) VALUES "
                    f"({','.join('?' * (len(store.LIKV_COLS) - 1))})", redovi)
    log(f"upozorenja: likvidnost: {len(redovi)} novih upozorenja", flush=True)
    return len(redovi)


def pool_sada(mint):
    """The pool the token is read from now, or None when we do not know."""
    from veliki import dodatni
    mcon = _ro(dodatni.put(mint))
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
