"""Survival of graduated tokens: one death rule for live observations and for hourly paths.

Dead at age t (absorbing, the first time any holds):
  * price <= DEAD_PRICE (10 %) of the graduation price (a live reading: the lower of its pool price and the price its
    FDV implies, obs_price), or
  * age >= 24 h and the trailing 24 h volume < DEAD_VOL_USD ($500), or
  * the pool is gone from CoinGecko.
Survival per checkpoint is a Kaplan-Meier estimate: a pool observed only up to age a counts as "at risk" until a.
"""
import json
import statistics
import time

CHECKPOINTS = (1, 6, 24, 72, 168)
DEAD_PRICE = 0.10
DEAD_VOL_USD = 500.0
# 8.12. (HK-UZORAK): the one group size for every reader (the page ui/longtailpub.py, the static report
# longtail/report.py, longtail/provjera.py): a group or split with fewer graduations says "too few" instead of a number,
# and a checkpoint is shown once this many of a group are old enough to have reached it (old_enough).
MIN_GROUP = 20
MIN_GRAD_FDV = 20_000.0   # same as collect.MIN_GRAD_FDV: dust pools are not graduations
# 7.12. (audit): a launchpad graduates at ~70-100k $; a pool with > 500k $ FDV at its start is a later pool of an
# older token (a migration / a second pool), not a graduation. Rows stay; the analysis and the page leave them out.
MAX_GRAD_FDV = 500_000.0


def is_grad(fdv0):
    return MIN_GRAD_FDV <= fdv0 <= MAX_GRAD_FDV


def first_per_token(rows, key=lambda r: r):
    """The rows with one per token (the earliest created pool: the graduation), rows without a token kept."""
    best, out = {}, []
    for r in rows:
        x = key(r)
        tok = x.get("token")
        if not tok:
            out.append(r)
            continue
        cur = best.get(tok)
        if cur is None or (x.get("created_ts") or 0) < (key(cur).get("created_ts") or 0):
            best[tok] = r
    return out + list(best.values())


def obs_price(price, fdv, p0, fdv0):
    """The price of one live reading (obs) as the death rule reads it: the lower of the pool's price and the price its
    FDV implies (that FDV against the FDV at graduation, times the graduation price).

    8.12. (HK-UZORAK, H17): CoinGecko's pool price comes from the pool's own reserves. Once the liquidity is pulled the
    pool stays listed and its price says nothing (it can stay near, or jump far above, the graduation price) while the
    FDV of the same reading has fallen to a few dollars: on 8 Dec a 2-hour-old pump.fun graduation (FDV 46.0k $ at
    graduation, 5 $ now, reserve 0.006 $) was shown "alive". Read this way the same DEAD_PRICE rule sees the fall. A
    reading without an FDV (or with no FDV at graduation) counts its price alone, as before."""
    if not fdv or not fdv0 or not p0:
        return price
    via = fdv / fdv0 * p0
    return via if price is None else min(price, via)


def paths(con):
    """{pool: (row, [(age_h, price, vol24), ...])}, from candles when a pool has them, else from live obs (each
    reading's price by obs_price)."""
    pools = {r["pool"]: r for r in con.execute("SELECT * FROM pools")}
    out = {}
    for pool, row in pools.items():
        c = con.execute("SELECT ts, o, c, v FROM candles WHERE pool=? AND ts>0 ORDER BY ts", (pool,)).fetchall()
        pts = []
        if c:
            vols = []
            for x in c:
                vols.append((x["ts"], x["v"] or 0))
                v24 = sum(v for t, v in vols if t > x["ts"] - 86400)
                age = (x["ts"] + 3600 - row["created_ts"]) / 3600
                pts.append((age, x["c"], v24))
            p0 = row["price0"] or c[0]["o"]
        else:
            p0 = row["price0"]
            f0 = row["fdv0"] or (p0 or 0) * 1e9
            for x in con.execute("SELECT age_h, price, vol_h24, fdv FROM obs WHERE pool=? ORDER BY ts", (pool,)):
                if x["age_h"] is not None:
                    pts.append((x["age_h"], obs_price(x["price"], x["fdv"], p0, f0), x["vol_h24"]))
        fdv0 = row["fdv0"] or (p0 or 0) * 1e9
        if p0 and pts and is_grad(fdv0):
            out[pool] = (dict(row), p0, pts)
    keep = {r["pool"] for r, _p0, _pts in first_per_token(list(out.values()), key=lambda v: v[0])}
    return {k: v for k, v in out.items() if k in keep}


def fate(p0, pts):
    """(event_age or None, last_age, peak_multiple)."""
    peak = 1.0
    for age, price, vol24 in pts:
        if price is not None and price > 0:
            peak = max(peak, price / p0)
        dead = (price is not None and price <= DEAD_PRICE * p0) or (age >= 24 and (vol24 or 0) < DEAD_VOL_USD)
        if dead:
            return age, age, peak
    return None, pts[-1][0], peak


def km(items, checkpoints=CHECKPOINTS):
    """items: [(event_age or None, last_age)]. Kaplan-Meier survival at each checkpoint + n at risk."""
    times = sorted({e for e, _ in items if e is not None})
    s, curve = 1.0, []
    for t in times:
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= t)
        deaths = sum(1 for e, _ in items if e == t)
        if at_risk:
            s *= 1 - deaths / at_risk
        curve.append((t, s))
    res = {}
    for cp in checkpoints:
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= cp)
        res[cp] = {"survival": round(val, 4), "at_risk": at_risk}
    return res, curve


def old_enough(created, now, checkpoints=CHECKPOINTS):
    """{checkpoint: how many of the graduations (their unix times in `created`) happened at least that many hours
    before `now`}.

    8.12. (audit liste-9): km() carries the last value forward, so a group whose tokens are ALL younger than a
    checkpoint still gets a number there (on 7.12. the December row read "7 days: 5.2 %" for tokens younger than
    7 days: that was the survival at their current age). A reader shows a checkpoint only once enough of the group
    is old enough to have reached it. km()'s own `at_risk` is not that count: it leaves out every token that died
    earlier, so an old group with few survivors would be hidden as well."""
    return {cp: sum(1 for c in created if c and now - c >= cp * 3600) for cp in checkpoints}


def bucket_top10(v):
    if v is None:
        return "unknown"
    return "<15%" if v < 15 else ("15-30%" if v < 30 else ">=30%")


def bucket_fdv(v):
    if not v:
        return "unknown"
    return "<$50k" if v < 50_000 else ("$50-100k" if v < 100_000 else ">=$100k")


def summary(con, now=None):
    """Per group: n, the Kaplan-Meier checkpoints and curve, and "old" (old_enough: how many of the group are old enough
    for each checkpoint at `now`, the current time unless given), so a reader can leave a checkpoint empty that km()
    would only carry forward."""
    now = time.time() if now is None else now
    data = paths(con)
    rows = []
    for pool, (row, p0, pts) in data.items():
        ev, last, peak = fate(p0, pts)
        rows.append({"pool": pool, "token": row["token"], "name": row["name"], "created_ts": row["created_ts"],
                     "event": ev, "last": last, "peak_x": round(peak, 2), "top10": row["top10_pct"],
                     "holders_at_grad": (row["holders_src"] or "").endswith("@graduation"),
                     "mint_auth": row["mint_auth"], "freeze_auth": row["freeze_auth"], "fdv0": row["fdv0"]})
    groups = {"all": rows}
    for r in rows:
        if r["holders_at_grad"]:   # holder shares only count when read at graduation (live collector)
            groups.setdefault("top10 " + bucket_top10(r["top10"]), []).append(r)
        groups.setdefault("grad fdv " + bucket_fdv(r["fdv0"]), []).append(r)
        if r["mint_auth"] or r["freeze_auth"]:
            groups.setdefault("authority still set", []).append(r)
    out = {"n": len(rows), "rule": {"dead_price": DEAD_PRICE, "dead_vol_usd": DEAD_VOL_USD}, "groups": {}}
    for name, items in groups.items():
        res, curve = km([(r["event"], r["last"]) for r in items])
        peaks = [r["peak_x"] for r in items]
        out["groups"][name] = {
            "n": len(items), "checkpoints": res, "curve": [(round(t, 2), round(s, 4)) for t, s in curve],
            "old": old_enough([r["created_ts"] for r in items], now),
            "median_peak_x": round(statistics.median(peaks), 2) if peaks else None,
            "share_2x": round(sum(p >= 2 for p in peaks) / len(peaks), 3) if peaks else None,
            "median_death_h": round(statistics.median([r["event"] for r in items if r["event"] is not None]), 1)
            if any(r["event"] is not None for r in items) else None,
        }
    out["pools"] = sorted(rows, key=lambda r: -r["created_ts"])[:200]
    return out


if __name__ == "__main__":
    from longtail import store
    print(json.dumps(summary(store.connect()), indent=1)[:3000])
