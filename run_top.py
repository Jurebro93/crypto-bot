#!/usr/bin/env python3
"""Svježa provjera preporučenih tokena (topcheck/): every few minutes for the top recommended tokens only.

    python3 run_top.py once            # one pass
    python3 run_top.py loop --every 180

Per pass, for the top TOP_N Natjecanje suggestions plus what Pregled features (ui.overview.watch_tokens):
  * DexScreener pairs (one free batch call)          -> market state: pumpa / pad uz oporavak / pada / stabilno
  * RugCheck report (free, every RC_EVERY_MIN, at most RC_PER_PASS a pass, failures back off 5 -> 120 min, light
    /report/summary as fallback)                       -> mint/freeze authority, LP, top holders, dev, Token-2022 traps
  * Jupiter round trip (free, every SELL_EVERY_MIN)  -> honeypot test: buy $25 then sell it back, how much returns
  * full rug filter (Helius, already paid) at most every FULL_EVERY_H per token, FULL_PER_DAY a day (~525 credits
    each, default cap 30/day ~ 16k credits of the plan's ~330k/day), saved to rug.db like every other rug check
The fresh hype score itself comes from the scan: these tokens are in hype.pulse.retained, re-scored every 2 min.
Writes topcheck.db only (plus rug.db through run_rug.save). Never trades.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.parse

from topcheck import jupred, safety, state, store

HERE = os.path.dirname(os.path.abspath(__file__))
RUG_DB = os.environ.get("RUG_DB", os.path.join(HERE, "rug.db"))
WSOL = "So11111111111111111111111111111111111111112"
RC_EVERY_MIN = float(os.environ.get("TOP_RC_EVERY_MIN", "30"))
RC_PER_PASS = int(os.environ.get("TOP_RC_PER_PASS", "8"))   # RugCheck answered 400 to bursts from the server
SELL_EVERY_MIN = float(os.environ.get("TOP_SELL_EVERY_MIN", "30"))
SELL_PER_PASS = int(os.environ.get("TOP_SELL_PER_PASS", "5"))   # lite-api.jup.ag allows only a few quotes a minute
JUP_GAP_S = jupred.GAP_S     # 22.12.: one queue with the token page's round trips (topcheck/jupred.py)
FULL_EVERY_H = float(os.environ.get("TOP_FULL_EVERY_H", "12"))
FULL_PER_DAY = int(os.environ.get("TOP_FULL_PER_DAY", "30"))
SELL_USD = 25.0


def log(msg):
    print(f"topcheck: {msg}", file=sys.stderr, flush=True)


def best_pairs(mints):
    from dexscreener import client as dex
    best = {}
    for p in dex.tokens("solana", list(mints)):
        t = (p.get("baseToken") or {}).get("address")
        if t not in mints:
            continue
        liq = (p.get("liquidity") or {}).get("usd") or 0
        if t not in best or liq > ((best[t].get("liquidity") or {}).get("usd") or 0):
            best[t] = p
    return best


class RugCheckBusy(Exception):
    """RugCheck refused twice in this pass (400/429 from the server's IP): no more RugCheck calls until the next."""


def rugcheck(mint, pool=None):
    """Summary of the full RugCheck report; when that is refused, the light /report/summary (authorities and LP from
    its risk list, no holders). (summary or None, refused?)."""
    from rugfilter import rugcheck as rc
    try:
        return safety.summarize_rc(rc.report(mint, ttl=int(RC_EVERY_MIN * 60) - 30), extra_pools=[pool] if pool else ()), False
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
    try:
        from event_calendar import http
        light = http.get_json(f"{rc.BASE}/tokens/{mint}/report/summary", ttl=int(RC_EVERY_MIN * 60) - 30, retries=0)
        out = safety.summarize_light(light)
        if out:
            return out, True
    except Exception as e2:
        err += f"; sažetak: {type(e2).__name__}: {e2}"
    log(f"RugCheck {mint[:6]}: {err}")
    return None, True


def rc_due(old, now):
    """Fresh RugCheck needed? After failures wait 5, 10, 20 … up to 120 min (the same mints were asked every pass)."""
    fails = old.get("rc_fail") or 0
    if fails:
        return now - (old.get("rc_fail_ts") or 0) >= min(120, 5 * 2 ** (fails - 1)) * 60
    return not old.get("rc_json") or now - (old.get("rc_ts") or 0) > RC_EVERY_MIN * 60


class JupiterBusy(Exception):
    """lite-api.jup.ag said 429: no more quotes this pass."""


_LAST_JUP = [0.0]


def _jup_red(fn):
    try:
        fn()
    except OSError:      # without the queue's file this process still paces itself
        pass


def _jup(params):
    from event_calendar import http
    wait = JUP_GAP_S - (time.time() - _LAST_JUP[0])
    try:   # 22.12.: the turn in the queue shared with the token page; without its file this process still paces itself
        wait = jupred.mjesto()
    except OSError:
        pass
    if wait > 0:
        time.sleep(wait)
    _LAST_JUP[0] = time.time()
    url = "https://lite-api.jup.ag/swap/v1/quote?" + urllib.parse.urlencode({**params, "slippageBps": 2000})
    try:
        d = http.get_json(url, ttl=0, timeout=15, retries=0)
        _jup_red(jupred.proslo)        # an answer ends the row of refusals
        return d
    except Exception as e:
        msg = str(e)
        if "429" in msg:
            _jup_red(jupred.odbijen)   # the visitors' round trips stand back first
            raise JupiterBusy() from e
        if "400" in msg or "COULD_NOT_FIND" in msg or "NOT_TRADABLE" in msg:
            _jup_red(jupred.proslo)
            return {"error": msg[:80]}
        log(f"Jupiter: {type(e).__name__}: {e}")
        return None


def sell_quote(mint, sol_usd):
    """Honeypot test as a round trip: quote buying SELL_USD of SOL worth of the token, then selling exactly that
    amount back. The share of SOL that returns does not depend on anybody's price feed (a stale DexScreener price
    must not look like a honeypot). Result carries `_usd_out` for sell_test()."""
    if not sol_usd:
        return None
    lamports = int(SELL_USD / sol_usd * 1e9)
    buy = _jup({"inputMint": WSOL, "outputMint": mint, "amount": lamports})
    if buy is None:
        return None
    if buy.get("error") or not buy.get("outAmount"):
        return {"error": "nema rute za kupnju ni prodaju"}
    q = _jup({"inputMint": mint, "outputMint": WSOL, "amount": int(buy["outAmount"])})
    if isinstance(q, dict) and q.get("outAmount"):
        q["_usd_out"] = int(q["outAmount"]) / lamports * SELL_USD
        q.pop("routePlan", None)
    return q


def latest_full(mint):
    if not os.path.exists(RUG_DB):
        return None
    try:
        con = sqlite3.connect(f"file:{RUG_DB}?mode=ro", uri=True, timeout=10)
        r = con.execute("SELECT checked_at, verdict, data FROM rug_reports WHERE mint=? ORDER BY checked_at DESC LIMIT 1",
                        (mint,)).fetchone()
        con.close()
    except sqlite3.Error:
        return None
    if not r:
        return None
    try:
        d = json.loads(r[2] or "{}")
    except ValueError:
        d = {}
    return {"checked_at": r[0], "verdict": r[1], "data": _full_data(d)}


def _full_data(r):
    """9.11. (audit P29): the judge needs more than the hard fails: the flags (snipers, bundles, fresh wallets, clusters
    under the hard line), the score and the concentration numbers, so OPREZ is a warn with its reason."""
    r = r or {}
    L, h, c = r.get("launch") or {}, r.get("holders") or {}, r.get("cluster") or {}
    out = {"hard_fails": r.get("hard_fails") or [], "flags": r.get("flags") or [], "score": r.get("score"),
           "holders": {"top10_pct": h.get("top10_pct")},
           "launch": {"bundle_pct": L.get("bundle_pct"), "sniper_pct": L.get("sniper_pct")},
           "cluster": {"holding_pct": c.get("holding_pct")}}
    if r.get("wash_score") is not None:   # 11.11. (Grok #74 / #77): safety.volume_check reads it
        out["wash_score"] = r["wash_score"]
    return out


def live_trades(hc, mint, now):
    """11.11. (Grok #74 / #77): the token's PumpPortal trades of the last hour (hype.db live_trades, only while run_live
    is subscribed to it) as rugfilter/analysis rows for safety.volume_check; [] without the table. Indexed read
    (live_trades_mint_ts), no API call."""
    if hc is None:
        return []
    try:
        return [{"side": s, "wallet": w, "amount": sol or 0, "ts": ts} for s, w, sol, ts in hc.execute(
            "SELECT side, wallet, sol, ts FROM live_trades WHERE mint=? AND ts>=? LIMIT 3000", (mint, int(now) - 3600))]
    except sqlite3.Error:
        return []


def _hype_ro():
    path = os.environ.get("HYPE_DB") or os.path.join(HERE, "hype.db")
    if not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return None


def full_check(con, mint, now):
    """Fresh full rug filter (Helius) when the newest one is older than FULL_EVERY_H and the daily cap allows."""
    have = latest_full(mint)
    if have and now - (have["checked_at"] or 0) < FULL_EVERY_H * 3600:
        return have
    if not os.environ.get("HELIUS_API_KEY"):
        return have
    if not store.budget_take(con, time.strftime("%Y-%m-%d", time.gmtime(now)), FULL_PER_DAY):
        return have
    con.commit()
    from ops import heavy
    with heavy.slot(wait=0, label="topcheck") as got:   # the full check pulls many transactions: never on top of another heavy job
        if not got:
            return have
        try:
            from rugfilter.check import check
            import run_rug
            r = check(mint)
            run_rug.save(r)
            return {"checked_at": r["checked_at"], "verdict": r["verdict"], "data": _full_data(r)}
        except Exception as e:
            log(f"rug filter {mint[:6]}: {type(e).__name__}: {e}")
            return have


def pass_once(n=None):
    from ui import overview
    now = time.time()
    try:   # 15.11. navečer (owner switch fokus_midcap, ops/fokus.py): the rug / holder check of what we hold + the
        from ops import fokus   # midcap list (by 24 h volume) instead of the microcap suggestions
        fk = fokus.on()
    except Exception:  # noqa: BLE001
        fk = False
    if fk:
        mints = list(dict.fromkeys(fokus.held_tokens() + [r["mint"] for r in fokus.midcap_rows()][:n or overview.TOP_N]))
    else:
        mints = overview.watch_tokens(n=n or overview.TOP_N)
    if not mints:
        log("nema preporučenih tokena")
        return 0
    try:
        pairs = best_pairs(set(mints))
    except Exception as e:
        log(f"DexScreener: {type(e).__name__}: {e}")
        pairs = {}
    try:
        from ui.paper import jup_prices
        sol_usd = (jup_prices([WSOL]).get(WSOL) or (None,))[0]
    except Exception:
        sol_usd = None
    con = store.connect()
    hc = _hype_ro()   # 11.11.: PumpPortal trades for the volume check
    jup_busy, jup_left = False, SELL_PER_PASS
    rc_busy, rc_left, rc_refusals = False, RC_PER_PASS, 0
    try:
        for rank, mint in enumerate(mints, 1):
            old = store.get(con, mint) or {}
            p = pairs.get(mint)
            st = state.classify(p)
            price = float(p.get("priceUsd") or 0) if p else None
            row = {"token": mint, "symbol": (p or {}).get("baseToken", {}).get("symbol") or old.get("symbol"),
                   "rank": rank, "ts": int(now), "price": price or old.get("price"),
                   "mcap": (p.get("marketCap") or p.get("fdv")) if p else old.get("mcap"),
                   "liq": ((p.get("liquidity") or {}).get("usd")) if p else old.get("liq"),
                   "state": st["state"] if st else None, "state_json": json.dumps(st, ensure_ascii=False) if st else None}
            rc = json.loads(old.get("rc_json") or "null")
            pool = (p or {}).get("pairAddress")
            row["rc_ts"], row["rc_fail"], row["rc_fail_ts"] = old.get("rc_ts"), old.get("rc_fail") or 0, old.get("rc_fail_ts")
            if rc_due(old, now) and not rc_busy and rc_left > 0:
                rc_left -= 1
                fresh, refused = rugcheck(mint, pool)
                if fresh is not None and not (fresh.get("light") and rc and not rc.get("light")
                                              and now - (old.get("rc_ts") or 0) < 6 * 3600):
                    rc, row["rc_ts"] = fresh, int(now)   # a light summary never replaces a full report < 6 h old
                if refused:
                    row["rc_fail"], row["rc_fail_ts"] = row["rc_fail"] + 1, int(now)
                    rc_refusals += 1
                    if rc_refusals >= 2:
                        rc_busy = True
                        log("RugCheck odbija upite: ostali tokeni u idućem prolazu")
                else:
                    row["rc_fail"], row["rc_fail_ts"] = 0, None
            row["rc_json"] = json.dumps(rc) if rc is not None else None
            sell = json.loads(old.get("sell_json") or "null")
            row["sell_ts"] = old.get("sell_ts")
            due = sell is None or now - (old.get("sell_ts") or 0) > SELL_EVERY_MIN * 60
            if due and not jup_busy and jup_left > 0:
                jup_left -= 1
                try:
                    q = sell_quote(mint, sol_usd)
                except JupiterBusy:
                    jup_busy, q = True, None
                    log("Jupiter 429: test prodaje nastavlja u idućem prolazu")
                if q is not None:
                    sell, row["sell_ts"] = safety.sell_test(q, SELL_USD), int(now)
            row["sell_json"] = json.dumps(sell) if sell is not None else None
            full = full_check(con, mint, now) if rank <= (n or overview.TOP_N) else latest_full(mint)
            row["full_ts"] = (full or {}).get("checked_at")
            sf = safety.judge(mint, rc, sell, full, pair=p, trades=live_trades(hc, mint, now))
            row["verdict"], row["safety_json"] = sf["verdict"], json.dumps(sf, ensure_ascii=False)
            store.put(con, row)
            con.commit()
            if sf["verdict"] == "pao" and old.get("verdict") != "pao":
                log(f"{row['symbol'] or mint[:6]} pao na rug checku: {'; '.join(sf['fails'][:2])}")
        store.unrank(con, mints)
        con.commit()
    finally:
        con.close()
        if hc is not None:
            hc.close()
    log(f"provjereno {len(mints)} preporučenih tokena")
    return len(mints)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["once", "loop"])
    ap.add_argument("--every", type=int, default=int(os.environ.get("TOP_EVERY_S", "180")))
    ap.add_argument("--n", type=int, default=None)
    a = ap.parse_args()
    if a.cmd == "once":
        pass_once(a.n)
        return
    while True:
        t0 = time.time()
        try:
            pass_once(a.n)
        except Exception as e:  # one bad pass must not end the loop
            log(f"prolaz nije uspio: {type(e).__name__}: {e}")
        time.sleep(max(30, a.every - (time.time() - t0)))


if __name__ == "__main__":
    main()
