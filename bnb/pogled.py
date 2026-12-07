"""Read helpers for the UI (a BNB tab: the UI agents build it from these; read-only, never raises, stable shapes).

    summary()      -> {"chain": "bsc", "updated": int|None, "tokens": int, "pumps": int, "read": int,
                       "groups": int, "confirmed": int, "trades": int, "db_mb": float, "last_pass": str|None,
                       "calls": {"rpc": str, "free": {source: int}}|None}
    funnel()       -> {"pumpe15_1h", "pumpe15_1d", "pumpe2_1h", "pumpe2_1d", "duboko", "procitano", "izvan_dosega",
                       "prazno", "rani", "rani_prodali", "blizu_praga", "grupe", "potvrdjeno": int,
                       "pokrivenost_pre_med", "pokrivenost_skok_med": float|None, "n_pokrivenost": int,
                       "klase": {cls: int}}   ({} before the first pass)
    groups(cls="prije_pumpe", limit=50)
                   -> [{"address": str, "cls": str, "why": str, "confirmed": bool, "n_tokens": int, "n_pumps15": int,
                        "n_pumps2": int, "med_lead_min": float|None, "pnl_usd": float|None, "last_seen": int|None,
                        "pumps": [{"symbol", "token", "t0", "tier", "lead_min", "usd_in", "usd_out"}]}]
                      confirmed first, then by pump tokens; cls=None: every stored class (exclusions too)
    measurement(limit=100)
                   -> {"by_source": {source: {"signals", "measured", "misses", "open": int, "mean_net_50_pct",
                       "mean_net_250_pct", "win_pct": float|None, "median_delay_s": float|None}},
                       "rows": [{"id", "source", "address", "token", "symbol", "seen_ts", "delay_s", "entry_ts",
                       "entry_price", "entry_mcap", "mc_bucket", "liq", "status", "exit_ts", "exit_reason",
                       "ret_gross", "cost_50", "cost_250", "ret_net_50", "ret_net_250"}]}  newest first

Statistics, never accusations: an address on the list bought before and sold into pumps more often than the rules
let pass; nothing says who it is or why.
"""
import json

from bnb import store

FUNNEL_KEYS = ("pumpe15_1h", "pumpe15_1d", "pumpe2_1h", "pumpe2_1d", "duboko", "procitano", "izvan_dosega", "prazno",
               "rani",
               "rani_prodali", "blizu_praga", "grupe", "potvrdjeno", "pokrivenost_pre_med", "pokrivenost_skok_med",
               "n_pokrivenost", "klase")


def _ev_ok(a="bnb_events"):
    """SQL: the event is shown (7.12.): a tier, a peak under MAX_PEAK_X and a start market cap not above 1000x the
    token's market cap now (a dust close made quadrillion-dollar starts; rows are kept, only not shown)."""
    return (f"{a}.tier IS NOT NULL AND {a}.peak_x < {store.MAX_PEAK_X} AND NOT EXISTS (SELECT 1 FROM bnb_tokens bt "
            f"WHERE bt.chain = '{store.CHAIN}' AND bt.token = {a}.token AND {a}.mcap0 > 1000 * COALESCE(bt.mcap, bt.fdv))")


def _con(path=None):
    return store.ro(path)


def _one(con, sql, args=()):
    r = store.q(con, sql, args)
    return r[0][0] if r and r[0][0] is not None else 0


def summary(path=None):
    con = _con(path)
    out = {"chain": store.CHAIN, "updated": None, "tokens": 0, "pumps": 0, "read": 0, "groups": 0, "confirmed": 0,
           "trades": 0, "db_mb": round(store.size_mb(path), 1), "last_pass": None, "calls": None}
    if con is None:
        return out
    try:
        out["tokens"] = _one(con, "SELECT COUNT(*) FROM bnb_tokens WHERE meme = 1")
        out["pumps"] = _one(con, f"SELECT COUNT(*) FROM bnb_events WHERE {_ev_ok()}")
        out["read"] = _one(con, "SELECT COUNT(*) FROM bnb_cover WHERE depth >= ?", (store.FETCH_DEPTH,))
        out["groups"] = _one(con, "SELECT COUNT(*) FROM bnb_pp WHERE cls = 'prije_pumpe'")
        out["confirmed"] = _one(con, "SELECT COUNT(*) FROM bnb_pp WHERE cls = 'prije_pumpe' AND confirmed_ts IS NOT NULL")
        out["trades"] = _one(con, "SELECT COUNT(*) FROM bnb_trades")
        r = store.q(con, "SELECT ts, kind, calls FROM bnb_runs ORDER BY ts DESC LIMIT 1")
        if r:
            out["updated"], out["last_pass"] = int(r[0][0]), r[0][1]
            try:
                out["calls"] = json.loads(r[0][2])
            except (TypeError, ValueError):
                out["calls"] = None
    finally:
        con.close()
    return out


def funnel(path=None):
    con = _con(path)
    if con is None:
        return {}
    try:
        f = (store.kv_json(con, "last", default={}) or {}).get("lijevak") or {}
    finally:
        con.close()
    return {k: f.get(k) for k in FUNNEL_KEYS} if f else {}


def groups(cls="prije_pumpe", limit=50, path=None):
    con = _con(path)
    if con is None:
        return []
    try:
        sql = ("SELECT owner, cls, why, confirmed_ts, n_tokens, n_pumps15, n_pumps2, med_lead_min, pnl_usd, last_seen, "
               "pumps FROM bnb_pp")
        args = []
        if cls:
            sql += " WHERE cls = ?"
            args.append(cls)
        rows = store.q(con, sql + " ORDER BY (confirmed_ts IS NULL), n_tokens DESC, n_pumps15 DESC LIMIT ?",
                       (*args, int(limit)))
    finally:
        con.close()
    out = []
    for o, cl, why, cts, nt, n15, n2, lead, pnl, last, pumps in rows:
        try:
            ps = json.loads(pumps or "[]")
        except ValueError:
            ps = []
        out.append({"address": o, "cls": cl, "why": why, "confirmed": cts is not None, "n_tokens": nt or 0,
                    "n_pumps15": n15 or 0, "n_pumps2": n2 or 0, "med_lead_min": lead, "pnl_usd": pnl,
                    "last_seen": last,
                    "pumps": [{k: p.get(k) for k in ("symbol", "token", "t0", "tier", "lead_min", "usd_in", "usd_out")}
                              for p in ps]})
    return out


MKEYS = ("id", "source", "address", "token", "symbol", "seen_ts", "delay_s", "entry_ts", "entry_price", "entry_mcap",
         "mc_bucket", "liq", "status", "exit_ts", "exit_reason", "ret_gross", "cost_50", "cost_250", "ret_net_50",
         "ret_net_250")


def measurement(limit=100, path=None):
    con = _con(path)
    if con is None:
        return {"by_source": {}, "rows": []}
    try:
        from bnb import prati
        by = prati.summary(con)
        rows = store.q(con, "SELECT id, source, wallet, token, symbol, seen_ts, delay_s, entry_ts, entry_price, "
                            "entry_mcap, mc_bucket, liq, status, exit_ts, exit_reason, ret_gross, cost_50, cost_250, "
                            "ret_net_50, ret_net_250 FROM bnb_mjera ORDER BY seen_ts DESC LIMIT ?", (int(limit),))
    finally:
        con.close()
    return {"by_source": by, "rows": [dict(zip(MKEYS, r)) for r in rows]}


PKEYS = ("eid", "token", "symbol", "t0", "peak_ts", "peak_x", "tier", "peak_mc", "mcap0", "n_part", "src", "fetched")


def pumps(limit=80, path=None):
    """[{eid, token, symbol, t0, peak_ts, peak_x, tier, peak_mc, mcap0, n_part, src, fetched}] of the pumps found
    (bnb_events with a tier), newest first. 24.11. (vlasnik: "želim to sve prikazano u frontendu"): the /bnb page."""
    con = _con(path)
    if con is None:
        return []
    try:
        rows = store.q(con, f"SELECT {', '.join(PKEYS)} FROM bnb_events WHERE {_ev_ok()} "
                            "ORDER BY t0 DESC LIMIT ?",
                       (int(limit),))
    finally:
        con.close()
    return [dict(zip(PKEYS, r)) for r in rows]


# 29.11. (vlasnik: "počni prikazivati [BNB] kao drugu mrežu. Počni prikazivati BNB tokene."): the BNB token list and
# token page of the product (ui/bnbmreza.py). Read-only from what the bnb job stored; never a network call.
ADDR_RX = r"0x[0-9a-f]{40}"
LKEYS = ("token", "symbol", "name", "dex", "price", "price_ts", "mcap", "chg24", "vol24", "liq", "pumps", "pumps15",
         "last_pump", "seen_ts")


MAX_CHG = 50_000.0   # % in 24 h; above it the change is a bad print, shown as "—" (7.12.)


def _prices(con, tokens):
    """{token: (price, price_ts, chg24 %)} from the stored candles: the newest close, the change against the close
    ~24 h earlier (hourly candles), else against the previous daily close."""
    out = {}
    if not tokens:
        return out
    want = set(tokens)
    hour, day = {}, {}
    for res, keep, dest in (("1h", 30, hour), ("1d", 2, day)):
        rows = store.q(con, "SELECT token, ts, c FROM (SELECT token, ts, c, ROW_NUMBER() OVER (PARTITION BY token "
                            "ORDER BY ts DESC) rn FROM bnb_candles WHERE chain = ? AND res = ? AND v >= ?) WHERE rn <= ? "
                            "ORDER BY token, ts", (store.CHAIN, res, store.VOL_FLOOR[res], keep))
        for tok, ts, c in rows:
            if tok in want and c:
                dest.setdefault(tok, []).append((int(ts), float(c)))
    for tok in want:
        h, d = hour.get(tok) or [], day.get(tok) or []
        last = max(h[-1:] + d[-1:], default=None)
        if not last:
            continue
        chg = None
        if h and h[-1][0] >= last[0] - 2 * 86400:
            ref = [c for ts, c in h if ts <= h[-1][0] - 23 * 3600]
            if ref and ref[-1]:
                chg = (h[-1][1] / ref[-1] - 1) * 100
        if chg is None and len(d) >= 2 and d[-2][1]:
            chg = (d[-1][1] / d[-2][1] - 1) * 100
        if chg is not None and abs(chg) > MAX_CHG:   # 7.12.: never a bad print as "+27 226 460 259 %"
            chg = None
        out[tok] = (last[1], last[0], chg)
    return out


FRESH_S = 48 * 3600   # 7.12.: the list shows tokens seen within 48 h of the newest list update
STALE_S = 26 * 3600   # the newest list update older than this: the page says the data may be stale (discover runs every 20 h)


def _not_listed(con, rows):
    """{token} of rows that are not meme coins by today's rule (bnb/pumpe.meme: stored rows of an older rule are
    re-filtered at read time) or trade like a stablecoin (the last daily closes all ~1 $)."""
    from bnb import pumpe
    out = {r[0] for r in rows if not pumpe.meme(r[1], r[2])[0]}
    cl = {}
    for tok, c in store.q(con, "SELECT token, c FROM (SELECT token, c, ROW_NUMBER() OVER (PARTITION BY token ORDER BY "
                               "ts DESC) rn FROM bnb_candles WHERE chain = ? AND res = '1d' AND v >= ?) WHERE rn <= 5",
                          (store.CHAIN, store.VOL_FLOOR["1d"])):
        cl.setdefault(tok, []).append(c)
    return out | {t for t, cs in cl.items() if pumpe.stable_price(cs)}


def token_list(limit=400, path=None):
    """[{token, symbol, name, dex, price, price_ts, mcap, mcap_fdv (True: the value is the FDV, no market cap stored),
    chg24 (%), vol24, liq, pumps, pumps15, last_pump, seen_ts}] of the stored BNB memecoins seen within FRESH_S of the
    newest list update, biggest market cap first ([] without the database)."""
    con = _con(path)
    if con is None:
        return []
    try:
        rows = store.q(con, "SELECT token, symbol, name, dex, COALESCE(mcap, fdv), vol24, liq, seen_ts, mcap IS NULL "
                            "AND fdv IS NOT NULL FROM bnb_tokens WHERE chain = ? AND meme = 1 AND seen_ts >= "
                            "(SELECT MAX(seen_ts) FROM bnb_tokens WHERE chain = ? AND meme = 1) - ? "
                            "ORDER BY COALESCE(mcap, fdv, 0) DESC LIMIT ?",
                       (store.CHAIN, store.CHAIN, FRESH_S, int(limit)))
        drop = _not_listed(con, rows)
        rows = [r for r in rows if r[0] not in drop]
        ev = {t: (n, n15, last) for t, n, n15, last in store.q(
            con, f"SELECT token, COUNT(*), SUM(tier = 'pumpa15'), MAX(t0) FROM bnb_events WHERE {_ev_ok()} "
                 "GROUP BY token")}
        px = _prices(con, [r[0] for r in rows])
    finally:
        con.close()
    out = []
    for tok, sym, name, dex, mc, vol, liq, seen, is_fdv in rows:
        n, n15, last = ev.get(tok, (0, 0, None))
        p, pts, chg = px.get(tok, (None, None, None))
        d = dict(zip(LKEYS, (tok, sym, name, dex, p, pts, mc, chg, vol, liq, n or 0, n15 or 0, last, seen)))
        d["mcap_fdv"] = bool(is_fdv)
        out.append(d)
    return out


def stale(rows, now=None):
    """True (and a logged warning) when the newest list update of `rows` is older than STALE_S."""
    import logging
    import time as _t
    seen = max((r.get("seen_ts") or 0 for r in rows or []), default=0)
    old = bool(seen) and (now or _t.time()) - seen > STALE_S
    if old:
        logging.getLogger("bnb.pogled").warning("BNB popis: zadnje osvježenje prije %.1f h", ((now or _t.time()) - seen) / 3600)
    return old


def token(addr, path=None, owner_rows=30):
    """One BNB token: {"token": {...list keys, pool, pool_created}, "candles_1d": [(ts, close)],
    "candles_1h": [(ts, close)] (the last 7 days), "pumps": [{eid, t0, peak_ts, peak_x, tier, mcap0, peak_mc, fetched,
    early, sold}], "buyers": {"events_read", "early", "sold", "usd_in", "usd_out", "med_lead_min"},
    "wallets": [{address, pumps, usd_in, usd_out, lead_min, listed}] (address level: the OWNER's copy only)}
    or None (unknown token or no database)."""
    import re
    addr = str(addr or "").strip().lower()
    if not re.fullmatch(ADDR_RX, addr):
        return None
    con = _con(path)
    if con is None:
        return None
    try:
        r = store.q(con, "SELECT token, symbol, name, dex, COALESCE(mcap, fdv), vol24, liq, seen_ts, pool, pool_created, "
                         "mcap IS NULL AND fdv IS NOT NULL FROM bnb_tokens WHERE chain = ? AND token = ? AND meme = 1",
                    (store.CHAIN, addr))
        if not r:
            return None
        tok, sym, name, dex, mc, vol, liq, seen, pool, created, is_fdv = r[0]
        px = _prices(con, [tok]).get(tok, (None, None, None))
        c1d = [(int(ts), float(c)) for ts, c in store.q(
            con, "SELECT ts, c FROM bnb_candles WHERE chain = ? AND token = ? AND res = '1d' AND c > 0 AND v >= ? ORDER BY ts",
            (store.CHAIN, tok, store.VOL_FLOOR["1d"]))][-180:]
        c1h = store.q(con, "SELECT ts, c FROM bnb_candles WHERE chain = ? AND token = ? AND res = '1h' AND c > 0 AND v >= ? "
                           "ORDER BY ts DESC LIMIT 168", (store.CHAIN, tok, store.VOL_FLOOR["1h"]))
        c1h = [(int(ts), float(c)) for ts, c in reversed(c1h)]
        ev = store.q(con, "SELECT eid, t0, peak_ts, peak_x, tier, mcap0, peak_mc, fetched FROM bnb_events "
                          f"WHERE token = ? AND {_ev_ok()} ORDER BY t0 DESC", (tok,))
        per = {e: (n, s) for e, n, s in store.q(
            con, "SELECT p.eid, SUM(p.bought_before), SUM(p.bought_before AND p.sold_into) FROM bnb_part p "
                 f"JOIN bnb_events e ON e.eid = p.eid WHERE e.token = ? AND {_ev_ok('e')} GROUP BY p.eid", (tok,))}
        sold = store.q(con, "SELECT p.wallet, p.owner, p.eid, p.usd_in, p.usd_out, p.lead_s FROM bnb_part p "
                            f"JOIN bnb_events e ON e.eid = p.eid WHERE e.token = ? AND {_ev_ok('e')} "
                            "AND p.bought_before = 1 AND p.sold_into = 1", (tok,))
        early = _one(con, "SELECT COUNT(DISTINCT p.wallet) FROM bnb_part p JOIN bnb_events e ON e.eid = p.eid "
                          f"WHERE e.token = ? AND {_ev_ok('e')} AND p.bought_before = 1", (tok,))
        listed = {o for (o,) in store.q(con, "SELECT owner FROM bnb_pp WHERE cls IN ('prije_pumpe', 'kandidat')")}
    finally:
        con.close()
    pumps = []
    for eid, t0, pk, x, tier, m0, pmc, fetched in ev:
        n, s = per.get(eid, (None, None))
        pumps.append({"eid": eid, "t0": t0, "peak_ts": pk, "peak_x": x, "tier": tier, "mcap0": m0, "peak_mc": pmc,
                      "fetched": bool(fetched), "early": n, "sold": s})
    by = {}
    for w, o, eid, ui, uo, lead in sold:
        b = by.setdefault(w, {"address": w, "owner": o, "pumps": set(), "usd_in": 0.0, "usd_out": 0.0, "leads": []})
        b["pumps"].add(eid)
        b["usd_in"] += ui or 0.0
        b["usd_out"] += uo or 0.0
        if lead is not None:
            b["leads"].append(lead)
    leads = sorted(x for b in by.values() for x in b["leads"])
    buyers = {"events_read": sum(1 for p in pumps if p["fetched"]), "early": int(early or 0), "sold": len(by),
              "usd_in": sum(b["usd_in"] for b in by.values()) if by else None,
              "usd_out": sum(b["usd_out"] for b in by.values()) if by else None,
              "med_lead_min": round(leads[len(leads) // 2] / 60, 1) if leads else None}
    wallets = sorted(({"address": b["address"], "pumps": len(b["pumps"]), "usd_in": b["usd_in"], "usd_out": b["usd_out"],
                       "lead_min": (round(sorted(b["leads"])[len(b["leads"]) // 2] / 60, 1) if b["leads"] else None),
                       "listed": (b["owner"] or b["address"]) in listed or b["address"] in listed}
                      for b in by.values()), key=lambda w: -(w["usd_out"] - w["usd_in"]))[:int(owner_rows)]
    t = dict(zip(LKEYS, (tok, sym, name, dex, px[0], px[1], mc, px[2], vol, liq, len(pumps),
                         sum(1 for p in pumps if p["tier"] == "pumpa15"), pumps[0]["t0"] if pumps else None, seen)))
    t.update(pool=pool, pool_created=created, mcap_fdv=bool(is_fdv))
    return {"token": t, "candles_1d": c1d, "candles_1h": c1h, "pumps": pumps, "buyers": buyers, "wallets": wallets}
