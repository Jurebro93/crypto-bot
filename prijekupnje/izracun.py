"""prijekupnje/izracun.py: the numbers of "How this token started" for one token (21.12.2026, feature `provjera`).

Read-only. Two parts, each absent when we have no data for it (never "none" by default):

  creator      the creator wallet's earlier graduations in the tracker (longtail/lt2.creator_history): only
               graduations created before this token's, outcomes as known today
  first buyers the first buyers after graduation from the analysis' small file (hkfirstbuyers.db, `fb` by primary
               key) and the merged earlier record of those wallets (`rec`): an earlier token counts once however
               many of the wallets bought it, and only when its first week had ended before this token graduated.
               Next to it the same counts at the rate of ALL tokens measured in the same period (spremi.baza_za).

No wallet address leaves this module: the answer holds counts and timestamps only. The frozen hackathon cluster is
imported read-only (lt2._token_pool, _creator_of, creator_history, month_rates, read_cache, not_shown, _on_curve;
hkanaliza.fb_path, FB_V); nothing of ui.* is imported and LT.summary() is never called (it starts the tracker's
full recompute). No statement here reads `early_trades`.
"""
import os
import re
import sqlite3
import time

from longtail import hkanaliza as HK
from longtail import lt2

V = 1                      # version of the stored answer: a row of another version is recomputed
DAY = 86400
# Internal bounds. They are never shown to a user.
KREATOR_MAX_WEB = 50       # above this many tokens of one creator wallet the web process computes no creator part
KREATOR_MAX_JOB = 2000     # above this the job does not either
CITAJ_MAX = 500            # lt2.HIST_MAX: creator_history reads the newest 500 graduations of a wallet
MIN_USPOREDBA = 5          # a comparison line needs this many earlier tokens
BAZA_MIN = 200             # ... and the base this many tokens
NOVCANIK_MIN = 3           # fewer tokens of one wallet say nothing on its page
WEB_BUDZET_S = 1.5         # a page view stops reading after this long (the tile is then absent)

OK, DRUGI_POOL, PRAZNO = "ok", "drugi_pool", "prazno"


_MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def re_mint(mint):
    """True for a string shaped like a Solana address (what may go into a link)."""
    return isinstance(mint, str) and bool(_MINT.fullmatch(mint))


class Prekoracenje(Exception):
    """The web budget ran out."""


def ro(path, timeout=2.0):
    """A read-only connection to an existing database file, or None (missing, empty or unreadable). Never creates."""
    try:
        if not path or not os.path.isfile(path) or not os.path.getsize(path):
            return None
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)
    except (sqlite3.Error, OSError):
        return None


def otvori():
    """(survival.db, hkfirstbuyers.db) read-only; either is None when its file is not there. The first-buyer file
    counts only in the version this code knows (hkanaliza.FB_V)."""
    lcon = ro(lt2.db_path())
    fcon = ro(HK.fb_path()) if lcon is not None else None
    if fcon is not None:
        try:
            v = fcon.execute("SELECT value FROM meta WHERE key = 'v'").fetchone()
            if not v or v[0] != str(HK.FB_V):
                raise sqlite3.Error("version")
        except sqlite3.Error:
            fcon.close()
            fcon = None
    return lcon, fcon


def usporedba_cr(cr):
    """May the creator's died-within-a-day count stand next to the usual count? One rule for the page and for the
    owner's list (the internal minimum is never shown)."""
    return bool(cr and (cr.get("old_24h") or 0) >= MIN_USPOREDBA and cr.get("expected_died_24h") is not None)


def usporedba_fb(fb):
    """May the first buyers' died / doubled counts stand next to the counts at the rate of all measured tokens?"""
    return bool(fb and (fb.get("n_tok") or 0) >= MIN_USPOREDBA and (fb.get("base_n") or 0) >= BAZA_MIN
                and fb.get("exp_dead") is not None and fb.get("exp_x2") is not None)


def ima_blok(res):
    """Would a page print the block for this answer? State ok and at least one part (a creator part with no
    earlier graduation still prints its one sentence)."""
    j = (res or {}).get("javno") or {}
    return bool(res and res.get("stanje") == OK and (j.get("cr") or (j.get("fb") or {}).get("k")))


_RATES = {}   # cache file -> (mtime, rates)


def stope():
    """{'YYYY-MM': share of that month's graduations that died within a day} from the tracker's cache file only,
    kept in the process by the file's mtime. {} without the file: no expected figure is then shown."""
    path = lt2.cache_path()
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _RATES.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        rates = lt2.month_rates(lt2.read_cache(7 * DAY, path))
    except Exception:  # noqa: BLE001 - an unreadable block: no expected figure
        rates = {}
    _RATES.clear()
    _RATES[path] = (mt, rates)
    return rates


def pool_kartice(lcon, mint):
    """The pool the token page's Graduation card describes: the card's one query (ui/tokenstranica._grad_row),
    repeated here because this package imports nothing from ui.*; a test keeps the two in step. None = no card."""
    r = lcon.execute("SELECT p.pool FROM pools p WHERE p.token = ? AND p.fdv0 >= 20000 ORDER BY p.created_ts LIMIT 1",
                     (mint,)).fetchone()
    return r[0] if r else None


def broj_kreatora(lcon, creator):
    """How many tokens name this wallet as their creator (one indexed count: the gate before creator_history)."""
    return int(lcon.execute("SELECT COUNT(DISTINCT token) FROM creators WHERE creator = ?", (creator,)).fetchone()[0])


def _kreator(lcon, mint, pool, grad_ts, rates, web, now):
    """(the creator part or None, True when the wallet is above the bound of this caller)."""
    creator, src = lt2._creator_of(lcon, mint)
    if not creator:        # unknown, or a program-derived address (lt2._pick_creator skips pda = 1)
        return None, False
    if broj_kreatora(lcon, creator) > (KREATOR_MAX_WEB if web else KREATOR_MAX_JOB):
        return None, True
    # 21.12. (review): the frozen creator_history reads a pool row without a creation time as "created at 0", so
    # a LATER token of this wallet with such a row would count as an earlier graduation. The helper cannot be
    # told to skip it: with any such row among the wallet's tokens there is no creator part (one keyed read).
    if lcon.execute("SELECT 1 FROM pools WHERE COALESCE(created_ts, 0) <= 0 AND token IN "
                    "(SELECT token FROM creators WHERE creator = ?) LIMIT 1", (creator,)).fetchone():
        return None, False
    h = lt2.creator_history(lcon, creator, before_ts=grad_ts, exclude_pool=pool, limit=CITAJ_MAX,
                            month_rates=rates or None, now=now)
    citano = len(h.pop("items", ()) or ())      # the rows themselves are thrown away
    rd = lcon.execute("SELECT read_ts FROM creators WHERE token = ? AND src = ?", (mint, src)).fetchone()
    exp = h.get("expected_died_24h")
    # 28.12.: "izvan" of the n are outside the tracker's random sample: counted, their price never read (longtail/vlastiti.py)
    return {"n": int(h["n"]), **({"izvan": int(h["outside"])} if h.get("outside") else {}),
            "citano": int(citano), "old_24h": int(h["old_24h"]), "died_24h": int(h["died_24h"]),
            "expected_died_24h": None if exp is None else int(round(exp)),
            "old_7d": int(h["old_7d"]), "alive_7d": int(h["alive_7d"]),
            "first_ts": h.get("first_ts"), "last_ts": h.get("last_ts"),
            "read_ts": int(rd[0]) if rd and rd[0] else None}, False


def _kupci(fcon, pool, grad_ts, baza):
    """The first-buyer part, or None without rows. baza(grad_ts, t0) -> (n, dead, x2) or None (spremi.baza_za)."""
    rows = fcon.execute("SELECT wallet, ts FROM fb WHERE pool = ? ORDER BY rank", (pool,)).fetchall()
    hidden = lt2.not_shown()
    ws = [(w, int(ts)) for w, ts in rows if w and ts is not None and w not in hidden and lt2._on_curve(w)]
    if not ws:
        return None
    # 21.12. (review): span_s is None when every counted buyer was recorded BEFORE the pool's creation time: our
    # two clocks disagree there, and the page then prints no timing at all (0 stays a measured "same second")
    span = max(ts for _w, ts in ws) - int(grad_ts)
    out = {"k": len(ws), "span_s": span if span >= 0 else None, "j": 0, "n_min": None,
           "n_max": None, "n_tok": 0, "n_x2": 0, "n_dead": 0, "base_n": None, "exp_dead": None, "exp_x2": None,
           "t0": None}     # t0: the earliest first-week end among the buyers' earlier tokens (start of the period)
    per = []
    for w, _ts in ws:      # the frozen rule of longtail/check._first10: finished before this graduation, another pool
        n = fcon.execute("SELECT COUNT(*) FROM rec WHERE wallet = ? AND fin_ts < ? AND pool != ?",
                         (w, grad_ts, pool)).fetchone()[0]
        if n:
            per.append(int(n))
    if not per:
        return out
    out.update(j=len(per), n_min=min(per), n_max=max(per))
    marks = ",".join("?" * len(ws))
    n_tok, n_x2, n_dead, t0 = fcon.execute(
        "SELECT COUNT(*), SUM(x2), SUM(dead), MIN(f) FROM (SELECT pool, MAX(x2) x2, MAX(dead) dead, MIN(fin_ts) f "
        f"FROM rec WHERE wallet IN ({marks}) AND fin_ts < ? AND pool != ? GROUP BY pool)",
        [w for w, _ts in ws] + [grad_ts, pool]).fetchone()
    out.update(n_tok=int(n_tok or 0), n_x2=int(n_x2 or 0), n_dead=int(n_dead or 0),
               t0=None if t0 is None else int(t0))
    b = baza(grad_ts, t0) if baza is not None and t0 is not None else None
    if b and b[0] > 0 and out["n_tok"]:
        out.update(base_n=int(b[0]), exp_dead=int(round(out["n_tok"] * b[1] / b[0])),
                   exp_x2=int(round(out["n_tok"] * b[2] / b[0])))
    return out


def _uzorak(lcon, do_ts):
    """The times in which the tracker followed only a random part of the new graduations (28.12., lt2.uzorak) and whose tokens can be in
    a record of first weeks that ended before do_ts; [] when there are none."""
    return lt2.uzorak(lcon, 0, do_ts - HK.WEEK) if lcon is not None else []


def novcanik(wallet):
    """{"n", "x2", "dead", "d1", "d2", "base_n", "base_x2", "base_dead"} of one wallet (22.12., the app's wallet page):
    in how many tokens whose first week is over it was among the first buyers after graduation, what those tokens did
    in that week, and the same counts of ALL tokens measured in the same period. d1 / d2: the first and the last
    graduation. The file is read live and the base is rebuilt by the job, so a token whose week ended after the base's
    last day is not counted: both sides hold the same period. None without a base, for a service or program address and under NOVCANIK_MIN tokens. Opens and closes
    its own read-only connections; stops after WEB_BUDZET_S (Prekoracenje)."""
    from prijekupnje import spremi
    if not re_mint(wallet) or wallet in lt2.not_shown() or not lt2._on_curve(wallet):
        return None
    lcon, fcon = otvori()
    pcon = spremi.ro()
    cons = (lcon, fcon, pcon)
    try:
        if fcon is None or pcon is None:
            return None
        _budzet(cons, WEB_BUDZET_S)
        kraj = spremi.zadnji_dan(pcon)
        if kraj is None:
            return None
        n, x2, dead, t0, t1 = fcon.execute("SELECT COUNT(DISTINCT pool), SUM(x2), SUM(dead), MIN(fin_ts), MAX(fin_ts) "
                                           "FROM rec WHERE wallet = ? AND fin_ts < ?",
                                           (wallet, (kraj + 1) * DAY)).fetchone()
        if not n or n < NOVCANIK_MIN:
            return None
        b = spremi.baza_za(pcon, t1 + DAY, t0)       # up to and including the day the last of its tokens' weeks ended
        if not b or b[0] < BAZA_MIN:
            return None
        uz = _uzorak(lcon, (kraj + 1) * DAY)
        return {"n": int(n), "x2": int(x2 or 0), "dead": int(dead or 0), "d1": int(t0) - HK.WEEK, "d2": int(t1) - HK.WEEK,
                "base_n": int(b[0]), "base_dead": int(b[1]), "base_x2": int(b[2]), **({"uz": uz} if uz else {})}
    except sqlite3.OperationalError as e:
        if "interrupt" in str(e).lower():
            raise Prekoracenje() from None
        raise
    finally:
        for c in cons:
            if c is not None:
                c.close()


def izvori(mint, pool, lcon, fcon, pcon, rates):
    """Which sources were there for this token at this moment (21.12., review): {"stope", "datoteka", "baza",
    "kreator", "kupci"}, all bool. Stored with the answer; the job reads it again later and redoes an old token
    once when something that was missing has arrived (run_prijekupnje.dopuna). The same function on both sides,
    so a redone row never asks to be redone for the same reason. Keyed reads only."""
    def ima(con, sql, args=()):
        try:
            return con is not None and con.execute(sql, args).fetchone() is not None
        except sqlite3.Error:
            return False
    return {"stope": bool(rates), "datoteka": fcon is not None,
            "baza": ima(pcon, "SELECT 1 FROM baza LIMIT 1"),
            "kreator": bool(lt2._creator_of(lcon, mint)[0]),
            "kupci": ima(fcon, "SELECT 1 FROM fb WHERE pool = ? LIMIT 1", (pool,))}


def _budzet(cons, sekundi):
    """Stop every read on these connections once `sekundi` have passed in total (SQLite progress handler)."""
    kraj = time.monotonic() + sekundi

    def stop():
        return 1 if time.monotonic() > kraj else 0
    for c in cons:
        if c is not None:
            c.set_progress_handler(stop, 2000)
    return kraj


def za_mint(mint, lcon, fcon, pcon, rates, web=False, now=None):
    """The answer for one token, or None when the tracker has no graduation pool for it.

    {"stanje": 'ok' | 'drugi_pool' | 'prazno', "pool", "grad_ts", "javno": {"cr": {...} | None, "fb": {...} | None},
     "kreator_prevelik": bool, "kreator_ms": int, "izv": izvori(...)}. `javno` is all a page may print; it holds
    no address.
    lcon / fcon / pcon: survival.db, hkfirstbuyers.db, prijekupnje.db (read-only is enough); fcon and pcon may be None.
    web=True (a page view): the lower creator bound and a total read budget of WEB_BUDZET_S; when it runs out
    Prekoracenje is raised and the caller shows nothing. Nothing is written here."""
    from prijekupnje import spremi
    now = time.time() if now is None else now
    cons = (lcon, fcon, pcon)
    kraj = _budzet(cons, WEB_BUDZET_S) if web else None
    try:
        row = lt2._token_pool(lcon, mint)
        if row is None or not row.get("created_ts"):
            return None
        pool, grad_ts = row["pool"], int(row["created_ts"])
        out = {"stanje": OK, "pool": pool, "grad_ts": grad_ts, "javno": {"cr": None, "fb": None},
               "kreator_prevelik": False, "kreator_ms": 0}
        kp = pool_kartice(lcon, mint)
        if kp is not None and kp != pool:     # the card and this block would describe two pools: say nothing
            out["stanje"] = DRUGI_POOL
            return out
        t = time.monotonic()
        cr, big = _kreator(lcon, mint, pool, grad_ts, rates, web, now)
        out["kreator_ms"] = int((time.monotonic() - t) * 1000)
        out["kreator_prevelik"] = big
        fb = None
        if fcon is not None:
            fb = _kupci(fcon, pool, grad_ts,
                        (lambda g, t0: spremi.baza_za(pcon, g, t0)) if pcon is not None else None)
        uz = _uzorak(lcon, grad_ts)
        if fb and uz:
            fb["uz"] = uz
        out["javno"] = {"cr": cr, "fb": fb}
        out["izv"] = izvori(mint, pool, lcon, fcon, pcon, rates)
        if cr is None and fb is None:
            out["stanje"] = PRAZNO
        if kraj is not None and time.monotonic() > kraj:
            raise Prekoracenje()
        return out
    except sqlite3.OperationalError as e:
        if web and "interrupt" in str(e).lower():
            raise Prekoracenje() from None
        raise
    finally:
        if web:
            for c in cons:
                if c is not None:
                    c.set_progress_handler(None, 0)
