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
# 8.12. (audit liste-5, app-b-3, ostalo-10: "+5,1 %" on a token with 0 $ traded, "+2 438 %" from five-day-old candles,
# "+1 763 %" since the launch of a token under a day old): a 24 h change only from a candle of the last hours and its
# reference a day before it, or from the refresh's own 24 h change; never for a pool younger than a day.
CHG_HOUR_S = 3 * 3600    # the newest hourly candle at most this old (vs now)
CHG_REF_S = (23 * 3600, 26 * 3600)   # the reference hourly close: this far before the newest one
YOUNG_S = 86400          # a pool younger than this has no 24 h change
PRICE_AGE_S = 2 * 86400  # a candle close this much older than the row's values is not the row's price


def _prices(con, tokens, now=None):
    """{token: (price, price_ts, chg24 %)} from the stored candles: the newest real close, the change of the hourly closes when the newest one is at most CHG_HOUR_S old and a
    close CHG_REF_S before it exists, else of today's daily close against yesterday's; otherwise no change."""
    import time as _t
    now = int(now or _t.time())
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
        if h and h[-1][0] >= now - CHG_HOUR_S:
            ref = [c for ts, c in h if h[-1][0] - CHG_REF_S[1] <= ts <= h[-1][0] - CHG_REF_S[0]]
            if ref and ref[-1]:
                chg = (h[-1][1] / ref[-1] - 1) * 100
        if chg is None and len(d) >= 2 and d[-1][0] >= now - 86400 and d[-1][0] - d[-2][0] == 86400 and d[-2][1]:
            chg = (d[-1][1] / d[-2][1] - 1) * 100
        if chg is not None and abs(chg) > MAX_CHG:   # 7.12.: never a bad print as "+27 226 460 259 %"
            chg = None
        out[tok] = (last[1], last[0], chg)
    return out


FRESH_S = 48 * 3600   # 7.12.: the list shows tokens seen within 48 h of the newest list update (without the refresh)
STALE_S = 26 * 3600   # the newest list update older than this: the page says the data may be stale (every pass refreshes the values)
# 8.12. (audit liste-3, ostalo-3: a token that rugged stayed listed at its old values for up to 48 h): with the
# per-pass refresh (bnb_stanje, bnb/pumpe.osvjezi) a row whose values are more than ROW_MAX_S older than the newest
# row's is not shown. Without the refresh (no table, no rows, or its newest row older than STALE_S) the 48 h rule.
ROW_MAX_S = 6 * 3600


def _not_listed(con, rows):
    """{token} of rows that are not meme coins by today's rule (bnb/pumpe.meme: stored rows of an older rule are
    re-filtered at read time) or trade like a stablecoin (the last daily closes all ~1 $)."""
    from bnb import pumpe
    out = {r[0] for r in rows if not pumpe.meme(r[1], r[2])[0]}
    # 25.12. (brzina): the last closes of the listed tokens only, each a seek on the primary key; it ranked every candle
    # of every token on each page build
    for tok in {r[0] for r in rows} - out:
        cs = [c for (c,) in store.q(con, "SELECT c FROM bnb_candles WHERE chain = ? AND token = ? AND res = '1d' "
                                         "AND v >= ? ORDER BY ts DESC LIMIT 5", (store.CHAIN, tok, store.VOL_FLOOR["1d"]))]
        if cs and pumpe.stable_price(cs):
            out.add(tok)
    return out


def presuda(tok, sym, name, mcap, fdv, liq, vol24):
    """kvaliteta/vrata's verdict for one BNB row (8.12., prijedlog 1): it trades, its liquidity fits its value, and no
    evidence that it is not a meme coin (bnb/pumpe.meme). Missing meme evidence does not fail here (there is no BSC
    class store); the row's `meme` says whether we hold positive evidence (bnb/pumpe.meme_dokaz), and only then is it
    called a meme coin. None when the gate cannot be read (the row is then shown as before)."""
    try:
        from kvaliteta import vrata
        from bnb import pumpe
        ok, _why = pumpe.meme(sym, name)
        dokaz = False if not ok else (True if pumpe.meme_dokaz(tok, sym, name) else None)
        return vrata.ocijeni({"mint": tok, "symbol": sym, "name": name, "mcap": mcap, "fdv": fdv, "liq": liq,
                              "vol24": vol24, "meme": dokaz, "chain": store.CHAIN}, klasa=None, strogo=False)
    except Exception:  # noqa: BLE001
        return None


def _stanje(con):
    """{token: {price, mcap, fdv, liq, vol24, chg24, pool_created, ts}} of the refresh ({} without the table)."""
    keys = ("price", "mcap", "fdv", "liq", "vol24", "chg24", "pool_created", "ts")
    return {r[0]: dict(zip(keys, r[1:])) for r in store.q(
        con, "SELECT token, price, mcap, fdv, liq, vol24, chg24, pool_created, ts FROM bnb_stanje WHERE chain = ?",
        (store.CHAIN,))}


def _name(n):
    """A stored name as people read it ("Quantum%20Node" -> "Quantum Node")."""
    from urllib.parse import unquote
    return unquote(n) if n and "%" in n else n


def _vrijednosti(r, st):
    """(mcap, fdv, liq, vol24, state_ts, pool_created, s) of one bnb_tokens row (token, symbol, name, dex, mcap, fdv,
    vol24, liq, seen_ts, pool_created): the refresh's values when they are not older than the discovery's."""
    tok, _sym, _nm, _dex, mcap, fdv, vol, liq, seen, created = r
    s = st.get(tok)
    if s and (s.get("ts") or 0) >= (seen or 0):
        return s["mcap"], s["fdv"], s["liq"], s["vol24"], int(s["ts"]), s.get("pool_created") or created, s
    return mcap, fdv, liq, vol, int(seen or 0), created, None


def _redak(r, st, px, ev, now, z=None):
    """One list row (LKEYS + mcap_fdv, fdv, meme, state_ts, prati, kod) or None when the gate takes it off the list.
    z: the token's stored record (zapis/, chain "bnb"): only the printed values may come from it (_iz_zapisa); the gate
    and the freshness rules read the row's own values."""
    tok, sym, name, dex = r[0], r[1], _name(r[2]), r[3]
    mcap, fdv, liq, vol, state_ts, created, s = _vrijednosti(r, st)
    p = presuda(tok, sym, name, mcap, fdv, liq, vol)
    price, pts, chg = px.get(tok, (None, None, None))
    if price is not None and pts is not None and pts < state_ts - PRICE_AGE_S:
        price, pts, chg = None, None, None   # an old candle is not the row's price
    if s and s.get("price") and (pts is None or s["ts"] >= pts):
        price, pts = s["price"], int(s["ts"])
        if s.get("chg24") is not None and s["ts"] >= now - 86400:
            chg = s["chg24"]
    if created and created > now - YOUNG_S:
        chg = None
    if chg is not None and abs(chg) > MAX_CHG:
        chg = None
    n, n15, last = ev.get(tok, (0, 0, None))
    d = dict(zip(LKEYS, (tok, sym, name, dex, price, pts, mcap if mcap is not None else fdv, chg, vol, liq, n or 0,
                         n15 or 0, last, state_ts)))
    d.update(mcap_fdv=mcap is None and fdv is not None, fdv=fdv, state_ts=state_ts,
             meme=bool(p is not None and p.meme is True), prati=p is None or p.ok, kod=None if p is None else p.kod)
    return _iz_zapisa(d, z) if z else d


# 8.12. (zapis/, prijedlog 10 korak 3): the BNB rows of the stored record (zapis/pisi.py writes them from za_zapis below
# in its scheduled pass, no call of its own); the list and the token page print the record's values
ZAPIS_CHAIN = "bnb"


def _zapisi(tokens, now=None):
    """{token: stored record} of BNB tokens ({} without the record: the pages as before). Never raises."""
    try:
        from zapis import citaj
        return citaj.za_tokene(list(tokens or ()), chain=ZAPIS_CHAIN, now=now)
    except Exception:  # noqa: BLE001
        return {}


def _iz_zapisa(d, z):
    """d (a list row) with the record's price, market cap or FDV, liquidity and 24 h volume where the record holds a
    fresh value that is not older than the row's own (so a page never prints an older value than before), in place."""
    try:
        staro = set(z.get("staro_lista") or ())
        own = d.get("state_ts") or 0
        upd = {}
        if z.get("price") and "price" not in staro and (z.get("price_ts") or 0) >= (d.get("price_ts") or 0):
            upd.update(price=z["price"], price_ts=int(z["price_ts"]))
        if z.get("mcap_kind") == "mc" and z.get("mcap") and "mcap" not in staro and (z.get("mcap_ts") or 0) >= own:
            upd.update(mcap=z["mcap"], mcap_fdv=False)
        elif (z.get("mcap_kind") == "fdv" and z.get("fdv") and "fdv" not in staro and "mcap" not in staro
              and (z.get("fdv_ts") or 0) >= own):
            upd.update(mcap=z["fdv"], fdv=z["fdv"], mcap_fdv=True)
        for k in ("liq", "vol24"):
            if z.get(k) is not None and k not in staro and (z.get(f"{k}_ts") or 0) >= own:
                upd[k] = z[k]
    except Exception:  # noqa: BLE001
        return d
    d.update(upd)
    return d


def za_zapis(path=None, now=None):
    """[{token, symbol, pool, dex, price, price_ts, price_src, mcap, fdv, liq, vol24, ts, src}] for zapis/pisi.py: the
    values this module prints for each meme row of the newest FRESH_S (_okvir; the gate is not applied, a token page
    shows its values also when it is off the list), computed WITHOUT reading the record. src "dex" = DexScreener (the
    per-pass refresh or the discovery's own answer), "gt" = GeckoTerminal (discovery list, candle close). No network.
    [] without the database."""
    import time as _t
    now = int(now or _t.time())
    con = _con(path)
    if con is None:
        return []
    try:
        rows, st, _w = _okvir(con, now)
        px = _prices(con, [r[0] for r in rows], now)
        meta = {t: (pool, src) for t, pool, src in store.q(
            con, "SELECT token, pool, src FROM bnb_tokens WHERE chain = ? AND meme = 1", (store.CHAIN,))}
        spool = dict(store.q(con, "SELECT token, pool FROM bnb_stanje WHERE chain = ?", (store.CHAIN,)))
    finally:
        con.close()
    out = []
    for r in rows:
        try:
            d = _redak(r, st, px, {}, now)
            mcap, fdv, liq, vol, ts, _c, s = _vrijednosti(r, st)
            pool, src0 = meta.get(r[0], (None, None))
            src = "dex" if s or src0 == "ds" else "gt" if src0 == "gt" else "dex"
            psrc = None
            if d.get("price") is not None:
                psrc = "dex" if s and s.get("price") and d["price_ts"] == int(s["ts"]) else "gt"
            out.append({"token": r[0], "symbol": r[1], "pool": (spool.get(r[0]) if s else None) or pool, "dex": r[3],
                        "price": d.get("price"), "price_ts": d.get("price_ts"), "price_src": psrc, "mcap": mcap,
                        "fdv": fdv, "liq": liq, "vol24": vol, "ts": ts, "src": src})
        except Exception:  # noqa: BLE001 - one token's bad data never stops the pass
            continue
    return out


def _okvir(con, now):
    """(rows, stanje, window_s): the bnb_tokens rows of the newest FRESH_S, the refresh's values, and how old a row's
    values may be behind the newest row's (ROW_MAX_S with a working refresh, else FRESH_S as before 8.12.)."""
    rows = store.q(con, "SELECT token, symbol, name, dex, mcap, fdv, vol24, liq, seen_ts, pool_created FROM bnb_tokens "
                        "WHERE chain = ? AND meme = 1 AND seen_ts >= (SELECT MAX(seen_ts) FROM bnb_tokens WHERE chain = ? "
                        "AND meme = 1) - ?", (store.CHAIN, store.CHAIN, FRESH_S))
    st = _stanje(con)
    radi = bool(st) and max((s.get("ts") or 0) for s in st.values()) >= now - STALE_S
    return rows, st, (ROW_MAX_S if radi else FRESH_S)


def token_list(limit=400, path=None, now=None):
    """[{token, symbol, name, dex, price, price_ts, mcap, mcap_fdv (True: the value is the FDV, no market cap stored),
    chg24 (%), vol24, liq, pumps, pumps15, last_pump, seen_ts (= state_ts: the time of the row's values), meme (True:
    positive evidence that it is a meme coin), prati, kod}] of the stored BNB tokens the quality gate lets through,
    whose values are fresh enough (_okvir), biggest market cap first ([] without the database)."""
    import time as _t
    now = int(now or _t.time())
    con = _con(path)
    if con is None:
        return []
    try:
        rows, st, window = _okvir(con, now)
        drop = _not_listed(con, rows)
        rows = [r for r in rows if r[0] not in drop]
        ev = {t: (n, n15, last) for t, n, n15, last in store.q(
            con, f"SELECT token, COUNT(*), SUM(tier = 'pumpa15'), MAX(t0) FROM bnb_events WHERE {_ev_ok()} "
                 "GROUP BY token")}
        px = _prices(con, [r[0] for r in rows], now)
    finally:
        con.close()
    out = [d for d in (_redak(r, st, px, ev, now) for r in rows) if d["prati"]]
    newest = max((d["state_ts"] for d in out), default=0)
    out = [d for d in out if d["state_ts"] >= newest - window]
    zm = _zapisi([d["token"] for d in out], now)   # 8.12.: the printed values from the record (after the gate)
    for d in out:
        if zm.get(d["token"]):
            _iz_zapisa(d, zm[d["token"]])
    out.sort(key=lambda d: -(d.get("mcap") or 0))
    return out[:int(limit)]


def na_popisu(tokens, path=None, now=None):
    """{token} of `tokens` the list would show now (the gate and the freshness of token_list, without the candles);
    None when the database cannot be read (the caller then filters nothing)."""
    import time as _t
    now = int(now or _t.time())
    con = _con(path)
    if con is None:
        return None
    try:
        rows, st, window = _okvir(con, now)
        drop = _not_listed(con, rows)
    finally:
        con.close()
    out = [d for d in (_redak(r, st, {}, {}, now) for r in rows if r[0] not in drop) if d["prati"]]
    newest = max((d["state_ts"] for d in out), default=0)
    want = set(tokens or ())
    return {d["token"] for d in out if d["state_ts"] >= newest - window and d["token"] in want}


def izvan_popisa(tokens, path=None, now=None):
    """{token} of `tokens` that have a stored row (bnb_tokens) but are not on the list now (the gate, not a meme coin
    any more, or values too old); a token we never stored is not in it (we know nothing against it). None when the
    database cannot be read (the caller then filters nothing)."""
    want = {t for t in tokens or () if t}
    if not want:
        return set()
    on = na_popisu(want, path, now)
    if on is None:
        return None
    con = _con(path)
    if con is None:
        return None
    try:
        known = {t for (t,) in store.q(con, f"SELECT token FROM bnb_tokens WHERE chain = ? AND token IN "
                                            f"({','.join('?' * len(want))})", (store.CHAIN, *sorted(want)))}
    finally:
        con.close()
    return known - on


def as_of(rows):
    """The time of the OLDEST values among `rows` (what "Updated" may say: no row is older than it), or None."""
    ts = [r.get("state_ts") or r.get("seen_ts") for r in rows or [] if r.get("state_ts") or r.get("seen_ts")]
    return min(ts) if ts else None


def stale(rows, now=None):
    """True (and a logged warning) when the newest list update of `rows` is older than STALE_S."""
    import logging
    import time as _t
    seen = max((r.get("state_ts") or r.get("seen_ts") or 0 for r in rows or []), default=0)
    old = bool(seen) and (now or _t.time()) - seen > STALE_S
    if old:
        logging.getLogger("bnb.pogled").warning("BNB popis: zadnje osvježenje prije %.1f h", ((now or _t.time()) - seen) / 3600)
    return old


def pumps_24h(now=None, path=None):
    """{"pumpa15": n, "pumpa2": n}: the shown pumps (_ev_ok) that started in the last 24 h ({} without the database).
    8.12. (audit app-b-5): the /bnb tile "pumpi u 1 danu" counted every pump ever found on daily candles."""
    import time as _t
    now = int(now or _t.time())
    con = _con(path)
    if con is None:
        return {}
    try:
        rows = store.q(con, f"SELECT tier, COUNT(*) FROM bnb_events WHERE {_ev_ok()} AND t0 >= ? AND t0 <= ? "
                            "GROUP BY tier", (now - 86400, now + 60))
    finally:
        con.close()
    out = {"pumpa15": 0, "pumpa2": 0}
    out.update({t: int(n) for t, n in rows if t in out})
    return out


def _ishodi(con, tok, wallets):
    """{(wallet, tok): klasa.results' answer} of the given wallets, from all their events on the token."""
    if not wallets:
        return {}
    from bnb import klasa
    evs = {}
    for r in store.q(con, "SELECT p.wallet, p.usd_in, p.usd_out, p.buy_ts, p.first_sell_ts, p.n_sells, "
                          "e.t0, e.win_end, p.sold_into FROM "
                          f"bnb_part p JOIN bnb_events e ON e.eid = p.eid WHERE e.token = ? AND {_ev_ok('e')} AND "
                          "(p.bought_before = 1 OR p.sold_into = 1)", (tok,)):
        if r[0] in wallets:
            evs.setdefault((r[0], tok), []).append(r[1:])
    return klasa.results(con, evs)


def token(addr, path=None, owner_rows=30, now=None):
    """One BNB token: {"token": {...list keys, mcap_fdv, meme, state_ts, prati (False: out of tracking), kod (the gate's
    code, "nema_podataka" when its values are too old for the list), pool, pool_created}, "candles_1d": [(ts, close)],
    "candles_1h": [(ts, close)] (the last 7 days), "pumps": [{eid, t0, peak_ts, peak_x, tier, mcap0, peak_mc, fetched,
    early, sold}], "buyers": {"events_read", "early", "sold", "usd_in", "usd_out", "med_lead_min"},
    "wallets": [{address, pumps, usd_in, usd_out, lead_min, listed}] (address level: the OWNER's copy only)}
    or None (unknown token or no database)."""
    import re
    import time as _t
    now = int(now or _t.time())
    addr = str(addr or "").strip().lower()
    if not re.fullmatch(ADDR_RX, addr):
        return None
    con = _con(path)
    if con is None:
        return None
    try:
        r = store.q(con, "SELECT token, symbol, name, dex, mcap, fdv, vol24, liq, seen_ts, pool_created, pool "
                         "FROM bnb_tokens WHERE chain = ? AND token = ? AND meme = 1", (store.CHAIN, addr))
        if not r:
            return None
        tok, pool = addr, r[0][10]
        st = _stanje(con)
        drop = _not_listed(con, [r[0][:10]])
        px = _prices(con, [addr], now)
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
        sold = store.q(con, "SELECT p.wallet, p.owner, p.eid, p.usd_in, p.usd_out, p.lead_s, e.t0 FROM bnb_part p "
                            f"JOIN bnb_events e ON e.eid = p.eid WHERE e.token = ? AND {_ev_ok('e')} "
                            "AND p.bought_before = 1 AND p.sold_into = 1", (tok,))
        res = _ishodi(con, tok, {r[0] for r in sold})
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
    # 25.12.: neighbouring pumps hold the same buys and sales, so in / out are the wallet's trade once: its result on the
    # token (klasa.results), or, when that is not known, the amounts of its newest pump alone
    for w, o, eid, ui, uo, lead, t0 in sorted(sold, key=lambda r: -(r[6] or 0)):
        b = by.get(w)
        if b is None:
            x = res.get((w, tok))
            i, o_ = (x[0], x[1]) if x and x[1] is not None else (ui or 0.0, uo or 0.0)
            b = by[w] = {"address": w, "owner": o, "pumps": set(), "usd_in": i, "usd_out": o_, "leads": []}
        b["pumps"].add(eid)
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
    t = _redak(r[0][:10], st, px, {tok: (len(pumps), sum(1 for p in pumps if p["tier"] == "pumpa15"),
                                         pumps[0]["t0"] if pumps else None)}, now, z=_zapisi([tok], now).get(tok))
    if t["prati"] and tok in drop:   # a stablecoin by its price, or not a meme coin by today's rule
        t.update(prati=False, kod="nije_meme")
    elif t["prati"]:   # 8.12.: values too old for the list: "we have no fresh trading and liquidity data"
        on = na_popisu([tok], path, now)
        if on is not None and tok not in on:
            t.update(prati=False, kod="nema_podataka")
    t.update(pool=pool, pool_created=r[0][9])
    return {"token": t, "candles_1d": c1d, "candles_1h": c1h, "pumps": pumps, "buyers": buyers, "wallets": wallets}
