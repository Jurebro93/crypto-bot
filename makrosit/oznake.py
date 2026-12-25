"""Macro LABELS on the shadow book and the demo entries (5.12.2026., vlasnik: "dodaj makro podatke u knjigu sjene").

What it is: at an entry (a shadow-book row of veliki/sjena, a pullback shadow, a demo / explorer / učenik entry in
veliki_trades) a compact snapshot of the macro situation as it was KNOWN at that moment is stored next to the row, so
the book can be read per macro bucket ("do trades under high funding or a rising dollar do worse?").

  where   league.db makro_oznaka, a side table keyed by (tbl, rid) = (the row's table, its id): raw values (JSON) and
          one TEXT column per factor (FACTORS) with a coarse bucket. Additive: no existing table changes; a missing
          factor column is added with a guarded ALTER TABLE ADD COLUMN (ensure()), so a live database on Render
          migrates by itself and old rows are untouched (they simply have no label = "nepoznato").
  when    snapshot(ts): the macro state as of the START of the entry's hour (asof = ts // 3600 * 3600), cached per
          hour, so a thousand entries an hour cost one read of makro_sit.db (no network, ever).
  point-in-time
          only rows of makro_sit.db snap stored at or before asof (collect.before), and only if no older than twice
          the source's refresh (collect.EVERY: hourly 2 h, cg_global 12 h, okx_fhist 16 h, the nightly ones 2 days);
          a staler source = "nepoznato", never filled from a later row. Series inside a snapshot (funding history,
          daily OI, DVOL, stablecoins, FRED) are cut at asof as well. Buckets are ranked against the indicator's OWN
          history known at asof (the last 30 days of points before it), never against later values. The one soft spot:
          liquidations (collect.liq_h) are summed per UTC hour and an hour's sum can be completed by the next pass; only
          hours that ENDED by asof are counted (the events happened before the entry, but a live entry may have seen a
          slightly smaller sum than a later backfill).
  missing makro_sit.db absent or unreadable: no label is written and nothing fails; a factor without data or without
          enough history (MIN_HIST points) = "nepoznato".

Nothing that decides trading reads this (CLAUDE.md 18.11. / 23.11.): not the rule, not live.market_gates or the demo
filters (demo never stops: these are labels, not gates), not veliki/nauceno's model (its FEATS stay as they were, so
the stored model, the učenik's registered rule and the owner's pravi_novac_nauceno switch are unchanged), not the
executor. Readers: veliki/sjena.table (by = a factor), cells() below (the check per macro bucket over token-days,
with confirmation on later days), the MCP tool get_shadow_book and the morning report (a factor's line only once a
cell is confirmed).
"""
import json
import os
import time

H, D = 3600, 86400
TABLE = "makro_oznaka"
MIN_HIST = 10            # points of trailing history before a value is ranked (as makrosit/tumac.MIN_HIST)
LV = (0.2, 0.8)          # rank <= low -> low bucket, >= high -> high bucket (as tumac.LV)
HIST_D = 30              # trailing window of the ranking
MIN_CLUSTERS = 20        # token-days per half before a cell is spoken of (veliki/sjena.MIN_CLUSTERS)
UNKNOWN = "nepoznato"
FACTORS = ("m_fund", "m_fund_sol", "m_oi", "m_ls", "m_liq", "m_meme", "m_cbp", "m_dvol", "m_pc", "m_stable",
           "m_stable_sol", "m_usd", "m_10y", "m_spx", "m_dom")
FACTOR_HR = {"m_fund": "funding BTC", "m_fund_sol": "funding SOL", "m_oi": "open interest BTC (dnevna promjena)",
             "m_ls": "long/short BTC", "m_liq": "likvidacije 24 h", "m_meme": "funding meme perpova",
             "m_cbp": "Coinbase premija", "m_dvol": "DVOL (BTC volatilnost)", "m_pc": "put/call BTC opcija",
             "m_stable": "stablecoini 7 d", "m_stable_sol": "stablecoini na Solani 7 d", "m_usd": "dolar (DTWEXBGS ili EUR/USD) 5 d",
             "m_10y": "US 10y prinos 5 d", "m_spx": "S&P 500 5 d", "m_dom": "BTC dominacija 7 d"}
TABLES = ("veliki_sjena", "veliki_sjena_pov", "veliki_trades")
CACHE_MAX = 256
_CACHE = {}


# ---------- small helpers ---------------------------------------------------------------------------------------------

def _rank(cur, hist):
    vals = [v for v in hist if v is not None]
    if cur is None or len(vals) < MIN_HIST:
        return None
    return sum(1 for v in vals if v < cur) / len(vals)


def _lvl(r, low="nisko", mid="normalno", high="visoko"):
    if r is None:
        return UNKNOWN
    return low if r <= LV[0] else high if r >= LV[1] else mid


def _upto(series, asof, days=None):
    """Points of a [(ts, v)] series at or before asof (and within the last `days`), None values dropped."""
    out = []
    for p in series or []:
        try:
            t, v = int(p[0]), p[1]
        except (TypeError, ValueError, IndexError):
            continue
        if v is None or t > asof or (days is not None and t < asof - days * D):
            continue
        out.append((t, float(v)))
    return sorted(out)


def _back(series, days):
    """(last value, value at least `days` before the last point) of a sorted series, or (last, None)."""
    if not series:
        return None, None
    t_end, v_end = series[-1]
    older = [v for t, v in series if t <= t_end - days * D + D // 2]
    return v_end, (older[-1] if older else None)


def _dir(x, up="raste", down="pada"):
    if x is None:
        return UNKNOWN
    return up if x > 0 else down if x < 0 else "ravno"


def _avg(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


# ---------- the snapshot -----------------------------------------------------------------------------------------------

def compute(con, asof):
    """{"asof", "raw": {...}, factor: bucket, ...} from an open makro_sit.db connection, point-in-time at asof."""
    from makrosit import collect as C
    asof = int(asof)

    def at(src):
        return C.before(con, src, asof, 2 * C.EVERY[src])[1]

    raw, b = {}, {f: UNKNOWN for f in FACTORS}
    bn, by, okx, hl, cgd = at("binance"), at("bybit"), at("okx"), at("hyperliquid"), at("cg_deriv") or {}
    fh = at("okx_fhist") or {}
    # funding per 8 h (Hyperliquid's hourly x 8), OKX first, else the mean of the exchanges (as tumac.card_funding)
    for coin, key in (("BTC", "m_fund"), ("SOL", "m_fund_sol")):
        ex = {}
        if bn and (bn.get("funding") or {}).get(coin) is not None:
            ex["binance"] = bn["funding"][coin]
        elif ((cgd.get("binance") or {}).get(coin) or {}).get("funding") is not None:
            ex["binance"] = cgd["binance"][coin]["funding"]
        if by and (by.get("funding") or {}).get(coin) is not None:
            ex["bybit"] = by["funding"][coin]
        elif ((cgd.get("bybit") or {}).get(coin) or {}).get("funding") is not None:
            ex["bybit"] = cgd["bybit"][coin]["funding"]
        if okx and (okx.get("funding") or {}).get(coin) is not None:
            ex["okx"] = okx["funding"][coin]
        if hl and (hl.get(coin) or {}).get("funding_h") is not None:
            ex["hyperliquid"] = hl[coin]["funding_h"] * 8
        cur = ex.get("okx") if ex.get("okx") is not None else _avg(ex.values())
        raw[key] = cur
        if coin == "BTC":
            raw["fund_ex"] = ex
        hist = [v for _t, v in _upto(fh.get(coin), asof, HIST_D)]
        if cur is not None and cur < 0:
            b[key] = "negativno"
        else:
            b[key] = _lvl(_rank(cur, hist))
    # open interest: the change of the last COMPLETED daily point against the one before, ranked among earlier changes
    oi = [p for p in _upto(((okx or {}).get("oi") or {}).get("BTC") or ((bn or {}).get("oi") or {}).get("BTC"),
                           asof, HIST_D + 2) if p[0] + D <= asof]
    if len(oi) >= 2 and oi[-2][1]:
        chg = oi[-1][1] / oi[-2][1] - 1
        raw["oi_btc"], raw["oi_chg"] = oi[-1][1], chg
        prev = [oi[i][1] / oi[i - 1][1] - 1 for i in range(1, len(oi) - 1) if oi[i - 1][1]]
        b["m_oi"] = _lvl(_rank(chg, prev), "pada", "normalno", "raste")
    ls = [p for p in _upto((okx or {}).get("ls") or (bn or {}).get("ls"), asof, HIST_D + 2) if p[0] + D <= asof]
    if ls:
        raw["ls"] = ls[-1][1]
        b["m_ls"] = _lvl(_rank(ls[-1][1], [v for _t, v in ls[:-1]]))
    # liquidations: OKX BTC + SOL, the hours that ended by asof within the last 24 h
    try:
        since = min((int(r[0]) for r in con.execute("SELECT v FROM kv WHERE k LIKE 'liq_since:%'")), default=None)
        if since is not None and since < asof:
            lo = sh = 0.0
            for a, c in con.execute("SELECT long_usd, short_usd FROM liq_h WHERE hour >= ? AND hour + ? <= ?",
                                    (asof - 24 * H, H, asof)):
                lo += a or 0.0
                sh += c or 0.0
            hours = max(0, min(24, (asof - max(since, asof - 24 * H)) // H))
            raw.update(liq_long=lo, liq_short=sh, liq_hours=hours)
            if hours >= 6:
                tot = lo + sh
                b["m_liq"] = ("nema" if not tot else "longovi" if lo / tot >= 0.65 else "shortovi" if lo / tot <= 0.35
                              else "obje")
    except Exception:  # noqa: BLE001 - an old makro_sit.db without liq_h
        pass
    # Hyperliquid meme perps: how many run hot / negative funding (tumac.meme_heat's fixed levels around HL's base)
    if hl:
        from makrosit import tumac
        heats = [tumac.meme_heat((hl.get(m) or {}).get("funding_h")) for m in C.MEMES
                 if (hl.get(m) or {}).get("funding_h") is not None]
        if len(heats) >= 3:
            hot, neg = heats.count("hot"), heats.count("neg")
            raw.update(meme_hot=hot, meme_neg=neg, meme_n=len(heats))
            b["m_meme"] = "vruce" if hot >= 3 and hot >= neg else "negativno" if neg >= 3 else "normalno"
    cb = at("coinbase")
    if cb and cb.get("premium") is not None:
        raw["cbp"] = cb["premium"]
        b["m_cbp"] = "plus" if cb["premium"] > 0 else "minus"
    de = at("deribit")
    if de:
        dv = _upto(de.get("dvol"), asof, HIST_D + 1)
        if dv:
            raw["dvol"] = dv[-1][1]
            b["m_dvol"] = _lvl(_rank(dv[-1][1], [v for _t, v in dv[:-1]]))
        pc = de.get("putcall")
        if pc is not None:
            raw["putcall"] = pc
            b["m_pc"] = "puts" if pc > 1.0 else "calls" if pc < 0.6 else "ravnoteza"
    sb = at("stable")
    if sb:
        for key, name in (("m_stable", "total"), ("m_stable_sol", "solana")):
            last, old = _back(_upto(sb.get(name), asof), 7)
            if last is not None and old:
                raw[key[2:] + "_7d"] = last / old - 1
                b[key] = _dir(last / old - 1)
    fr = at("fred")
    if fr:
        for key, s, diff in (("m_usd", "DTWEXBGS", False), ("m_10y", "DGS10", True), ("m_spx", "SP500", False)):
            pts = _upto(fr.get(s), asof)
            if len(pts) >= 6:   # 5 observations back = 5 trading days
                last, old = pts[-1][1], pts[-6][1]
                x = (last - old) if diff else (last / old - 1 if old else None)
                raw[s.lower() + "_5d"] = x
                b[key] = _dir(x)
        dff = _upto(fr.get("DFF"), asof)
        if dff:
            raw["dff"] = dff[-1][1]
    g = at("cg_global")
    if g and g.get("btc_dom") is not None:
        raw["btc_dom"] = g["btc_dom"]
        ser = [(t, v) for t, v in C.field_series(con, "cg_global", ("btc_dom",), asof - 8 * D) if t <= asof]
        old = [v for t, v in ser if t <= asof - 7 * D + 12 * H]
        if old:
            raw["dom_7d"] = g["btc_dom"] - old[-1]
            b["m_dom"] = _dir(raw["dom_7d"])
    return {"asof": asof, "raw": raw, **b}


def snapshot(ts, path=None):
    """The labels of an entry at ts (see the module text), cached per hour; None when makro_sit.db is absent."""
    from makrosit import collect as C
    asof = int(ts) // H * H
    key = (path or C.DB, asof)
    if key in _CACHE:
        return _CACHE[key]
    con = C.ro(path)
    if con is None:
        return None   # not cached: the database may appear later
    try:
        out = compute(con, asof)
    except Exception as e:  # noqa: BLE001 - labels never cost an entry
        print(f"makro oznake: snimka nije složena ({type(e).__name__}: {str(e)[:100]})", flush=True)
        out = None
    finally:
        con.close()
    if len(_CACHE) >= CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def reset():
    _CACHE.clear()


# ---------- the side table ----------------------------------------------------------------------------------------------

def ensure(con):
    """The side table and every factor column (guarded ALTER TABLE ADD COLUMN: safe on a live, older database)."""
    con.execute(f"CREATE TABLE IF NOT EXISTS {TABLE} (tbl TEXT NOT NULL, rid INTEGER NOT NULL, ts INTEGER, "
                "asof INTEGER, raw TEXT, PRIMARY KEY (tbl, rid))")
    have = {r[1] for r in con.execute(f"PRAGMA table_info({TABLE})")}
    for f in FACTORS:
        if f not in have:
            try:
                con.execute(f"ALTER TABLE {TABLE} ADD COLUMN {f} TEXT")
            except Exception as e:  # noqa: BLE001 - another process added it in between
                if "duplicate column" not in str(e).lower():
                    raise
    con.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_ts ON {TABLE} (tbl, ts)")


def _write(con, tbl, ids, ts, s):
    cols = ("tbl", "rid", "ts", "asof", "raw") + FACTORS
    raw = json.dumps(s.get("raw") or {}, separators=(",", ":"), default=float)
    con.executemany(f"INSERT OR IGNORE INTO {TABLE} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    [(tbl, int(i), int(ts), s["asof"], raw, *(s.get(f) or UNKNOWN for f in FACTORS)) for i in ids])


def attach(con, tbl, ids, ts, path=None):
    """Label rows ids of tbl opened at ts. How many were written; 0 without makro_sit.db. Never raises; the caller
    commits (the label goes in the entry's own transaction)."""
    ids = [i for i in (ids or []) if i is not None]
    if not ids or tbl not in TABLES:
        return 0
    try:
        s = snapshot(ts, path)
        if s is None:
            return 0
        ensure(con)
        _write(con, tbl, ids, ts, s)
        return len(ids)
    except Exception as e:  # noqa: BLE001
        print(f"makro oznake: {tbl} nije označen ({type(e).__name__}: {str(e)[:100]})", flush=True)
        return 0


def first_ts(path=None):
    """The oldest good snapshot of makro_sit.db (the start of the history), None without one."""
    from makrosit import collect as C
    con = C.ro(path)
    if con is None:
        return None
    try:
        r = con.execute("SELECT MIN(ts) FROM snap WHERE ok=1").fetchone()
        return r[0] if r and r[0] else None
    except Exception:  # noqa: BLE001
        return None
    finally:
        con.close()


def backfill(con, path=None, now=None, limit=50000):
    """Label the rows opened since makro_sit.db's history starts that have no label yet, point-in-time (the same
    snapshot() a live entry uses; one per hour). veliki_trades: demo accounts only (never the real LEAGUE_USER).
    {tbl: rows labelled}; {} without makro_sit.db."""
    start = first_ts(path)
    if start is None:
        return {}
    ensure(con)
    real_user = None
    try:
        from trade import settings
        real_user = settings.LEAGUE_USER
    except Exception:  # noqa: BLE001
        pass
    out = {}
    for tbl in TABLES:
        try:
            q = (f"SELECT t.id, t.opened_ts FROM {tbl} t LEFT JOIN {TABLE} o ON o.tbl=? AND o.rid=t.id "
                 "WHERE o.rid IS NULL AND t.opened_ts >= ?")
            args = [tbl, start]
            if tbl == "veliki_trades":
                q += " AND t.user IS NOT ?"
                args.append(real_user)
            rows = con.execute(q + f" ORDER BY t.opened_ts LIMIT {int(limit)}", args).fetchall()
        except Exception:  # noqa: BLE001 - the table does not exist here
            continue
        by_ts = {}
        for rid, ts in rows:
            by_ts.setdefault(int(ts), []).append(rid)
        n = 0
        for ts, ids in sorted(by_ts.items()):   # snapshot() is cached per hour: one read of makro_sit.db an hour
            s = snapshot(ts, path)
            if s is None:
                continue
            _write(con, tbl, ids, ts, s)
            n += len(ids)
        out[tbl] = n
    con.commit()
    return out


def cleanup(con, now, keep_d):
    """Labels of shadow rows older than keep_d days go (the book deletes its own closed rows after sjena.KEEP_D);
    labels of veliki_trades rows are kept like the trades."""
    try:
        con.execute(f"DELETE FROM {TABLE} WHERE tbl IN ('veliki_sjena', 'veliki_sjena_pov') AND ts < ?",
                    (int(now) - int(keep_d) * D,))
    except Exception:  # noqa: BLE001 - no table yet
        pass


# ---------- reading: the book per macro bucket ------------------------------------------------------------------------

def _cols(con):
    """The factor columns the side table has (a read-only connection cannot migrate it); None without the table."""
    try:
        ensure(con)
    except Exception:  # noqa: BLE001 - read-only: read what is there
        pass
    have = {r[1] for r in con.execute(f"PRAGMA table_info({TABLE})")}
    return have or None


def _rows(con, now, days):
    from kvaliteta import zdravlje
    from veliki import nauceno
    have = _cols(con)
    if not have:
        return []
    cols = ", ".join(f"o.{f}" if f in have else "NULL" for f in FACTORS)
    out = []
    for tok, ts, prof, ret, *fs in con.execute(
            f"SELECT s.token, s.opened_ts, s.profil, s.ret, {cols} FROM veliki_sjena s JOIN {TABLE} o "
            "ON o.tbl='veliki_sjena' AND o.rid=s.id WHERE s.status='closed' AND s.ret IS NOT NULL AND s.closed_ts>=?"
            + zdravlje.bez_sql("s.token"),
            (int(now) - days * D,)):
        out.append({"token": tok, "opened_ts": ts, "profil": prof, "ret": nauceno._clip(prof, ret),
                    **dict(zip(FACTORS, fs))})
    return out


def check(rows, factors=FACTORS):
    """Per (factor, bucket, profile): the cell over token-days, split at the middle day of the labelled rows into the
    days it was found on (ranije) and LATER days it had not seen (kasnije). Status:
      premalo           fewer than MIN_CLUSTERS token-days in either half
      potvrdeno_plus / potvrdeno_minus   the 90 % interval above (below) zero in BOTH halves
      nije_potvrdeno    enough data, but not the same clear side in both halves
    razlika = the cell's mean minus the profile's mean on the same half (does the bucket do better or worse than
    the rest of that exit's trades). Rows carry the real round trip (never under 3 %, veliki/sjena.known)."""
    from veliki import nauceno
    if not rows:
        return {"split_day": None, "cells": []}
    days = sorted({r["opened_ts"] // D for r in rows})
    split = days[len(days) // 2] if len(days) > 1 else days[0] + 1
    prof_half, cells = {}, {}
    for r in rows:
        half = "ranije" if r["opened_ts"] // D < split else "kasnije"
        key = ((r["token"], r["opened_ts"] // D), r["ret"])
        prof_half.setdefault((r["profil"], half), []).append(key)
        for f in factors:
            v = r.get(f) or UNKNOWN
            if v == UNKNOWN:
                continue
            cells.setdefault((f, v, r["profil"]), {"ranije": [], "kasnije": []})[half].append(key)
    out = []
    for (f, v, p), hv in cells.items():
        st = {h: nauceno._stat(hv[h]) for h in ("ranije", "kasnije")}
        e, l_ = st["ranije"], st["kasnije"]
        if e["clusters"] < MIN_CLUSTERS or l_["clusters"] < MIN_CLUSTERS:
            status = "premalo"
        elif e["lo"] is not None and l_["lo"] is not None and e["lo"] > 0 and l_["lo"] > 0:
            status = "potvrdeno_plus"
        elif e["hi"] is not None and l_["hi"] is not None and e["hi"] < 0 and l_["hi"] < 0:
            status = "potvrdeno_minus"
        else:
            status = "nije_potvrdeno"
        diff = {}
        for h in ("ranije", "kasnije"):
            base = nauceno._stat(prof_half.get((p, h), []))
            diff[h] = (None if st[h]["ev"] is None or base["ev"] is None else st[h]["ev"] - base["ev"])
        out.append({"factor": f, "bucket": v, "profil": p, "status": status, "valid": status.startswith("potvrdeno"),
                    "ranije": st["ranije"], "kasnije": st["kasnije"], "razlika": diff})
    out.sort(key=lambda c: (FACTORS.index(c["factor"]) if c["factor"] in FACTORS else 99, c["bucket"], c["profil"]))
    return {"split_day": split * D, "cells": out}


def cells(con, now, days=30, factors=FACTORS):
    return check(_rows(con, now, days), factors)


def coverage(con, now, days=30):
    """{"labelled", "closed", "since"}: the book's closed rows of the last `days` with a label, and the first label."""
    t0 = int(now) - days * D
    if not _cols(con):
        return {"labelled": 0, "closed": None, "since": None}
    closed = con.execute("SELECT COUNT(*) FROM veliki_sjena WHERE status='closed' AND ret IS NOT NULL AND closed_ts>=?",
                         (t0,)).fetchone()[0]
    lab = con.execute(f"SELECT COUNT(*) FROM veliki_sjena s JOIN {TABLE} o ON o.tbl='veliki_sjena' AND o.rid=s.id "
                      "WHERE s.status='closed' AND s.ret IS NOT NULL AND s.closed_ts>=?", (t0,)).fetchone()[0]
    since = con.execute(f"SELECT MIN(ts) FROM {TABLE} WHERE tbl='veliki_sjena'").fetchone()[0]
    return {"labelled": lab, "closed": closed, "since": since}


def _r(st):
    return {k: (round(st[k], 4) if isinstance(st.get(k), float) else st.get(k))
            for k in ("n", "clusters", "ev", "hit", "lo", "hi")}


def mcp_block(con, now, days=30, factor=None):
    """The `macro` block of get_shadow_book: coverage, per factor how many cells are confirmed / have enough data,
    the confirmed cells, and (factor given) every cell of that factor."""
    res = cells(con, now, days)
    per = {}
    for c in res["cells"]:
        p = per.setdefault(c["factor"], {"cells": 0, "enough": 0, "valid": 0})
        p["cells"] += 1
        p["enough"] += c["status"] != "premalo"
        p["valid"] += c["valid"]

    def slim(c):
        return {"factor": c["factor"], "bucket": c["bucket"], "profil": c["profil"], "status": c["status"],
                "earlier": _r(c["ranije"]), "later": _r(c["kasnije"]),
                "diff_vs_profile": {k: (None if v is None else round(v, 4)) for k, v in c["razlika"].items()}}
    out = {"coverage": coverage(con, now, days), "days": days,
           "split_ts": res["split_day"], "per_factor": per,
           "valid": [slim(c) for c in res["cells"] if c["valid"]],
           "read_me": ("Macro labels (makro_sit.db, point-in-time: only data stored before the entry's hour, a stale "
                       "source = nepoznato). A cell counts only with >= 20 token-days on the earlier days AND >= 20 on "
                       "the later days it had not seen, with the 90 % interval on the same side of zero in both; "
                       "otherwise 'premalo' / 'nije_potvrdeno' (not enough data yet). Labels exist from 5.12.2026 on. "
                       "Nothing that trades reads these labels.")}
    if factor in FACTORS:
        out["cells"] = [slim(c) for c in res["cells"] if c["factor"] == factor]
    return out


def report_lines(con, now, days=30):
    """The morning report: one line per macro factor that has at least one confirmed cell (the strongest one), []
    while none has (nothing is said before the data is there)."""
    res = cells(con, now, days)
    best = {}
    for c in res["cells"]:
        if not c["valid"]:
            continue
        k = c["kasnije"]
        score = abs(k["ev"] or 0)
        if c["factor"] not in best or score > best[c["factor"]][0]:
            best[c["factor"]] = (score, c)
    out = []
    for f in FACTORS:
        if f not in best:
            continue
        c = best[f][1]
        e, k = c["ranije"], c["kasnije"]
        out.append(f"{FACTOR_HR[f]} {c['bucket']} × {c['profil']}: "
                   f"{'plus' if c['status'] == 'potvrdeno_plus' else 'minus'} potvrđen na kasnijim danima "
                   f"({k['ev']:+.1%}, 90 % [{k['lo']:+.1%}; {k['hi']:+.1%}], {k['clusters']} token-dana; ranije "
                   f"{e['ev']:+.1%}, {e['clusters']} token-dana); samo sjena, ništa ne mijenja trgovanje")
    return out


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="makro oznake knjige sjene")
    p.add_argument("cmd", choices=("backfill", "now"))
    a = p.parse_args(argv)
    if a.cmd == "now":
        print(json.dumps(snapshot(time.time()), ensure_ascii=False, indent=1, default=str))
        return
    from league import store as lstore
    con = lstore.connect()
    try:
        print(backfill(con), flush=True)
    finally:
        con.close()


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    main()
