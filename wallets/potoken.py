"""Novčanici na jednom tokenu (prijedlog 8, stranični dio; vlasnik 8.12.2026.: „Odobravam sve prijedloge”): what the
wallets we track did on ONE token, read-only from what the collectors already store. No call, no write, no new job.

    za_token(mint, now=None, delay_s=0, paths=None)   the answer below, or None when there is nothing to show

Sources (every one may be missing, empty or stale; the part that needs it is then left out, never shown as 0):
    hype.db chain_trades        buys and sells of the webhook's tracked wallets (kol/chainwatch, kept KEEP_DAYS)
    hype.db chain_trades_dugo   the long copy of the deep set's rows (HELIUS-WEBHOOK; detected at run time)
    column token_amount         the token amount of a swap (HELIUS-WEBHOOK; detected at run time, in both tables)
    holderi.db moves            a large holder's traced send of supply to an exchange wallet (holderi/run.trace)
    raspon.db                   the declared ranges with the bounds they were declared with (raspon/citaj.povijest)
                                and the 4-hour candles the ranges came from
    midcap.db snap              the token's price at the time of a buy (DexScreener, every 150 s, kept 14 days)
    the token's stored record   the price that values the net flow (tokenstranice/podaci.zapis_of, the one module
                                that imports the record; its fresh price only)

Periods. The data cover only what the tables hold: the live table KEEP_DAYS, the long copy from its first row of this
token (no backfill). Every window is min(its length, the data we hold), and the answer carries its start (od_ts) and
whether it is the full length (puni), so the page says "od <datum>" and never "30 dana" over fewer days. On a public
page (delay_s > 0) every window ends delay_s ago: fresh wallet activity is the members' live signal.

"Kupuju pri dnu raspona" is point in time: a buy counts only when, AT the buy, the token was in a range declared
before it (od_ts <= ts < do_ts) and the price then (the newest snapshot at or before the buy, else the open of the
4-hour candle the buy is in) sat in the lower part of THAT range. Today's range is never used for an old buy.

Answer (None when no part has anything; every part None when it has nothing to say):
    {"mint", "kraj": end of every window, "pocetak": first second of the data we hold,
     "h24": {"kupilo", "prodalo"} (distinct wallets; only without a delay),
     "d7":  {"kupilo", "prodalo", "od_ts", "puni"},
     "dugo": {"novcanika", "od_ts", "puni"} (distinct wallets that traded the token in the long window),
     "tok": {"kolicina" (bought - sold, token units), "usd" (at the record's price, None without a fresh one),
             "od_ts", "puni", "novcanika"} | None   (only with token_amount, a complete window and enough rows),
     "dno": {"kupnji", "novcanika", "od_ts", "puni"} | None,
     "burze": {"slanja", "posiljatelja", "burze": [names], "zadnje_ts", "od_ts", "puni"} | None   (None also when no send
              was traced: the trace is capped per pass, so no send seen is never said as "nobody sent")}
Users see counts and dates only: the window lengths, the lower part of a range and the minimum rows are internal.
"""
import bisect
import os
import sqlite3
import threading
import time
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D, H = 86400, 3600

# internal settings (never in user-visible text)
CFG = {
    "dugo_d": 30,          # the long window (distinct wallets, buys near the range low)
    "tjedan_d": 7,         # the week window (buyers / sellers, net flow, exchange sends)
    "dno_dio": 1 / 3,      # "near the low": the lower third of the declared range
    "px_max_s": H,         # a snapshot older than this before the buy is not the price of the buy
    "tok_min_redova": 5,   # net flow only from this many swaps ...
    "tok_min_novcanika": 3,  # ... by this many different wallets
    "cache_s": 120,
}
SVIJECA_S = 4 * H
SLANJE = ("to_exchange", "deposit_sweep")   # holderi/run.trace: a holder's own send to an exchange wallet
_C = {}
_LOCK = threading.Lock()


# ---------- paths and connections ----------------------------------------------------------------------------------

def _data(name, env):
    if os.environ.get(env):
        return os.environ[env]
    d = os.environ.get("DATA_DIR")
    if d and os.path.isdir(d):
        return os.path.join(d, name)
    return os.path.join(ROOT, name)


def putovi():
    """{name: path} of the databases read here (each by its own module's rule)."""
    out = {"hype": os.environ.get("HYPE_DB") or os.path.join(ROOT, "hype.db")}
    for k, mod in (("holderi", "holderi.store"), ("raspon", "raspon.store"), ("midcap", "veliki.midcap")):
        try:
            out[k] = __import__(mod, fromlist=["db_path"]).db_path()
        except Exception:  # noqa: BLE001 - that part is then left out
            out[k] = None
    out["zapis"] = None   # the record finds its own file
    return out


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect("file:" + quote(os.path.abspath(path)) + "?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _tablica(con, name):
    return bool(_q(con, "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)))


def _stupci(con, name):
    return {r[1] for r in _q(con, f"PRAGMA table_info({name})")}


# ---------- the wallets' trades ------------------------------------------------------------------------------------

def _izvori(con, mint):
    """[(table, has token_amount)] of the trade tables that exist, and the first second of data for this token."""
    tabs, pocetak = [], None
    if _tablica(con, "chain_trades"):
        tabs.append(("chain_trades", "token_amount" in _stupci(con, "chain_trades")))
        r = _q(con, "SELECT MIN(ts) FROM chain_trades")
        pocetak = r[0][0] if r and r[0][0] is not None else None
    if _tablica(con, "chain_trades_dugo"):
        has = "token_amount" in _stupci(con, "chain_trades_dugo")
        tabs.append(("chain_trades_dugo", has))
        # no backfill: the long copy covers this token from its own first row (never more than that is claimed)
        r = _q(con, "SELECT MIN(ts) FROM chain_trades_dugo WHERE mint=?", (mint,))
        if r and r[0][0] is not None:
            pocetak = r[0][0] if pocetak is None else min(pocetak, r[0][0])
    return tabs, pocetak


def _trades(con, tabs, mint, od, do):
    """[(ts, wallet, side, amount or None)] of the token in [od, do), one row per (sig, wallet, side), oldest first."""
    seen, out = set(), []
    for tab, has in tabs:
        amt = "token_amount" if has else "NULL"
        for sig, w, side, ts, a in _q(con, f"SELECT sig, wallet, side, ts, {amt} FROM {tab} WHERE mint=? AND ts>=? "
                                           "AND ts<?", (mint, int(od), int(do))):
            k = (sig, w, side)
            if k in seen or side not in ("buy", "sell") or not w or ts is None:
                continue
            seen.add(k)
            out.append((int(ts), w, side, a))
    out.sort(key=lambda r: r[0])
    return out


def _tok_od(con, tabs):
    """The first second from which swaps carry their token amount (the column's first filled row in any table), None
    while no table has a filled column. The window's own rows are checked again (all filled, or no flow)."""
    firsts = []
    for tab, has in tabs:
        if not has:
            continue
        key = ("tok_od", tab, con.execute("PRAGMA database_list").fetchone()[2])
        with _LOCK:
            hit = _C.get(key)
        if hit and time.time() - hit[0] < CFG["cache_s"]:   # one scan per file and table per cache_s, not per token
            first = hit[1]
        else:
            r = _q(con, f"SELECT ts FROM {tab} WHERE token_amount IS NOT NULL ORDER BY ts LIMIT 1")
            first = int(r[0][0]) if r and r[0][0] is not None else None
            with _LOCK:
                _C[key] = (time.time(), first)
        if first is not None:
            firsts.append(first)
    return min(firsts) if firsts else None


def _prozor(kraj, dana, pocetak):
    """(start, full) of a window of `dana` days that ends at kraj, cut to the data we hold."""
    od = kraj - dana * D
    if pocetak is not None and pocetak > od:
        return int(pocetak), False
    return int(od), True


def _kupci(rows, od):
    b = {w for ts, w, s, _a in rows if ts >= od and s == "buy"}
    s = {w for ts, w, s_, _a in rows if ts >= od and s_ == "sell"}
    return len(b), len(s)


def _cijena_zapis(mint, paths, now=None):
    """The record's fresh price of the token (None when there is none, or it is stale). Read through
    tokenstranice/podaci, the one module that imports the record (tests/test_zapis_offline.NobodyTrades)."""
    try:
        from tokenstranice import podaci
        z = podaci.zapis_of(mint, now=now, path=(paths or {}).get("zapis"))
    except Exception:  # noqa: BLE001
        return None
    nw = (z or {}).get("now") or {}
    if nw.get("price") is None or "price" in (nw.get("staro") or []):
        return None
    try:
        p = float(nw["price"])
    except (TypeError, ValueError):
        return None
    return p if p > 0 else None


# ---------- near the range low (point in time) ---------------------------------------------------------------------

def _rasponi(mint, path):
    try:
        from raspon import citaj
        return citaj.povijest(mint, limit=500, path=path) or []
    except Exception:  # noqa: BLE001
        return []


def _u_rasponu(eps, ts):
    """The range that was live at ts (declared before it, not ended), or None."""
    for e in eps:
        if e.get("od_ts") is None or e.get("dno") is None or e.get("vrh") is None:
            continue
        if e["od_ts"] <= ts and (e.get("do_ts") is None or ts < e["do_ts"]) and e["vrh"] > e["dno"]:
            return e
    return None


def _cijene(mint, buys, paths):
    """price_at(ts) for the buys: the newest midcap.db snapshot at or before the buy (not older than px_max_s), else
    the open of the raspon.db 4-hour candle the buy is in (its price when the candle began). None without either."""
    snaps, svj = [], {}
    if buys:
        lo, hi = buys[0] - CFG["px_max_s"], buys[-1]
        mc = _ro(paths.get("midcap"))
        try:
            r = _q(mc, "SELECT id FROM tokens WHERE mint=?", (mint,))
            if r and r[0][0] is not None:
                snaps = [(int(t), float(p)) for t, p in _q(mc, "SELECT ts, px FROM snap WHERE id=? AND ts>=? AND ts<=? "
                                                                "AND px>0 ORDER BY ts", (r[0][0], int(lo), int(hi)))]
        finally:
            if mc is not None:
                mc.close()
        rc = _ro(paths.get("raspon"))
        try:
            r = _q(rc, "SELECT tid FROM tokeni WHERE mint=?", (mint,))
            if r:
                svj = {int(t): float(o) for t, o in _q(rc, "SELECT ts, o FROM svijece WHERE tid=? AND ts>=? AND ts<=? "
                                                           "AND o>0", (r[0][0], int(lo) - SVIJECA_S, int(hi)))}
        finally:
            if rc is not None:
                rc.close()
    keys = [t for t, _p in snaps]

    def price_at(ts):
        i = bisect.bisect_right(keys, ts) - 1
        if i >= 0 and ts - keys[i] <= CFG["px_max_s"]:
            return snaps[i][1]
        return svj.get(ts // SVIJECA_S * SVIJECA_S)
    return price_at


def _dno(mint, rows, od, paths):
    buys = [(ts, w) for ts, w, s, _a in rows if s == "buy" and ts >= od]
    if not buys:
        return None
    eps = _rasponi(mint, paths.get("raspon"))
    inside = [(ts, w, e) for ts, w in buys for e in [_u_rasponu(eps, ts)] if e]
    if not inside:
        return None
    price_at = _cijene(mint, [ts for ts, _w, _e in inside], paths)
    hits = []
    for ts, w, e in inside:
        px = price_at(ts)
        if px is None:
            continue
        if 0 <= (px - e["dno"]) / (e["vrh"] - e["dno"]) < CFG["dno_dio"]:   # in the range, in its lower part
            hits.append(w)
    return {"kupnji": len(hits), "novcanika": len(set(hits))} if hits else None


# ---------- exchange sends (holderi) -------------------------------------------------------------------------------

def _burze(mint, od, kraj, path):
    con = _ro(path)
    if con is None:
        return None
    try:
        if not _tablica(con, "moves"):
            return None
        q = ",".join("?" * len(SLANJE))
        rows = _q(con, f"SELECT ts, sender, exchange FROM moves WHERE mint=? AND dest_cls='exchange' AND kind IN ({q}) "
                       "AND ts>=? AND ts<?", (mint, *SLANJE, int(od), int(kraj)))
        if rows:
            try:
                from holderi import burze as B
                names = B.NAMES
            except Exception:  # noqa: BLE001
                names = {}
            ex = sorted({names.get(e, e) for _t, _s, e in rows if e and e != "nepoznata"})
            r = _q(con, "SELECT MIN(ts) FROM moves")   # the holder job's first move: the window never claims more
            od_eff = max(int(od), int(r[0][0])) if r and r[0][0] is not None else int(od)
            return {"slanja": len(rows), "posiljatelja": len({s for _t, s, _e in rows if s}), "burze": ex,
                    "zadnje_ts": max(t for t, _s, _e in rows), "od_ts": od_eff, "puni": od_eff == int(od)}
        # no traced send is not "nobody sent": the holder job traces a capped number of holders per pass and an
        # exchange balance that only grew has no known sender, so the block says nothing then
        return None
    finally:
        con.close()


# ---------- the answer ---------------------------------------------------------------------------------------------

def _izracun(mint, now, delay_s, paths):
    kraj = int(now - (delay_s or 0))
    out = {"mint": mint, "kraj": kraj, "pocetak": None, "h24": None, "d7": None, "dugo": None, "tok": None,
           "dno": None, "burze": None}
    con = _ro(paths.get("hype"))
    rows = []
    try:
        if con is not None:
            tabs, pocetak = _izvori(con, mint)
            if tabs and pocetak is not None and pocetak < kraj:
                out["pocetak"] = int(pocetak)
                od30, puni30 = _prozor(kraj, CFG["dugo_d"], pocetak)
                od7, puni7 = _prozor(kraj, CFG["tjedan_d"], pocetak)
                rows = _trades(con, tabs, mint, od30, kraj)
                if rows:
                    out["dugo"] = {"novcanika": len({w for _t, w, _s, _a in rows}), "od_ts": od30, "puni": puni30}
                    k, p = _kupci(rows, od7)
                    if k or p:
                        out["d7"] = {"kupilo": k, "prodalo": p, "od_ts": od7, "puni": puni7}
                    if not delay_s:
                        k, p = _kupci(rows, kraj - D)
                        if k or p:
                            out["h24"] = {"kupilo": k, "prodalo": p}
                    t0 = _tok_od(con, tabs)
                    if t0 is not None:
                        od_t = max(od7, int(t0))
                        tr = [r for r in rows if r[0] >= od_t]
                        complete = all(a is not None for _t, _w, _s, a in tr)
                        if (complete and len(tr) >= CFG["tok_min_redova"]
                                and len({w for _t, w, _s, _a in tr}) >= CFG["tok_min_novcanika"]):
                            kol = sum(float(a) if s == "buy" else -float(a) for _t, _w, s, a in tr)
                            px = _cijena_zapis(mint, paths, now)
                            out["tok"] = {"kolicina": kol, "usd": kol * px if px else None, "od_ts": od_t,
                                          "puni": od_t == od7 and puni7, "novcanika": len({r[1] for r in tr})}
                    out["dno"] = _dno(mint, rows, od30, paths)
                    if out["dno"]:
                        out["dno"].update(od_ts=od30, puni=puni30)
    finally:
        if con is not None:
            con.close()
    od_b = kraj - CFG["tjedan_d"] * D
    out["burze"] = _burze(mint, od_b, kraj, paths.get("holderi"))
    if not any(out[k] for k in ("h24", "d7", "tok", "dno", "burze")) and not (out["dugo"] or {}).get("novcanika"):
        return None
    return out


def za_token(mint, now=None, delay_s=0, paths=None):
    """What the wallets we track did on `mint` (see the module text), None when there is nothing to show.
    Never raises. Without `now` and `paths` the answer is kept cache_s seconds per (mint, delay, files read)."""
    if not mint:
        return None
    p = dict(putovi(), **(paths or {}))
    key = (mint, int(delay_s or 0), tuple(sorted((k, v or "") for k, v in p.items())))   # (the files read, too)
    use_cache = now is None and paths is None
    t = time.time()
    if use_cache:
        with _LOCK:
            hit = _C.get(key)
        if hit and t - hit[0] < CFG["cache_s"]:
            return hit[1]
    try:
        res = _izracun(mint, t if now is None else now, delay_s, p)
    except Exception as e:  # noqa: BLE001 - a page never breaks over this block
        print(f"potoken {str(mint)[:6]}: {type(e).__name__}: {e}"[:200], flush=True)
        res = None
    if use_cache:
        with _LOCK:
            if len(_C) > 2000:
                _C.clear()
            _C[key] = (t, res)
    return res


def reset_cache():
    with _LOCK:
        _C.clear()
