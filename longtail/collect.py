"""Discover graduations, re-read them on a schedule, fetch their hourly path once they are a week old."""
import time
from datetime import datetime, timezone

from longtail import gecko as G
from longtail import store

WSOL = "So11111111111111111111111111111111111111112"
HORIZON_H = 168
# re-read cadence by age: young pools move fast
CADENCE = ((6, 10 * 60), (48, 60 * 60), (HORIZON_H + 1, 6 * 3600))


def _ts(iso):
    if not iso:
        return None
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


MIN_GRAD_FDV = 20_000.0  # pump.fun graduates near $30k+ FDV; below this it is not a graduation
MIN_GRAD_LIQ = 5_000.0   # a real graduation seeds the pool with the curve's SOL (~$10k+); dust pools are skipped


# launchpad -> (graduation DEX on CoinGecko, mint suffix the launchpad's vanity addresses end in)
LAUNCHPADS = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}


def launchpad_of(snap):
    for name, (dex, suffix) in LAUNCHPADS.items():
        if snap["dex"] == dex and (snap["token"] or "").endswith(suffix):
            return name
    return None


def is_graduation(snap, check_liq=True):
    """A launchpad graduation: the launchpad's DEX, its mint suffix, quoted in SOL, seeded with real liquidity."""
    ok = launchpad_of(snap) is not None and snap["quote"] == WSOL
    return ok and (not check_liq or (snap["liq"] or 0) >= MIN_GRAD_LIQ)


def _obs(con, snap, now, created):
    age = (now - created) / 3600 if created else None
    con.execute("INSERT OR IGNORE INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)",
                (snap["pool"], int(now), age, snap["price"], snap["fdv"], snap["liq"], snap["vol_h1"],
                 snap["vol_h24"], snap["tx_h1"], snap["tx_h24"]))
    if snap["price"]:
        con.execute("UPDATE pools SET peak=MAX(COALESCE(peak,0),?), last_ts=? WHERE pool=?",
                    (snap["price"], int(now), snap["pool"]))


def onchain(con, rpc, gk, pool, token, when="graduation"):
    """Mint/freeze authority from Solana RPC; holder shares from RPC, or CoinGecko top holders when RPC refuses."""
    info = rpc.mint_info(token) if rpc else None
    pool_pct = top10 = None
    src = None
    if info and rpc:
        pool_pct, top10 = rpc.holder_shares(token, info["supply"])
        src = "rpc" if top10 is not None else None
    if top10 is None and gk is not None and gk.pro:
        hs = gk.top_holders(token) or []
        if hs:
            shares = [float(h.get("percentage") or 0) for h in hs]
            pool_pct, top10, src = round(shares[0], 2), round(sum(shares[1:11]), 2), "coingecko"
    con.execute("UPDATE pools SET mint_auth=?, freeze_auth=?, pool_pct=?, top10_pct=?, holders_src=? WHERE pool=?",
                (None if not info else int(info["mint_auth"]), None if not info else int(info["freeze_auth"]),
                 pool_pct, top10, src and f"{src}@{when}", pool))


def discover(con, gk, rpc=None, now=None, pages=None, dex="pumpswap"):
    now = now or time.time()
    pages = pages or (2 if gk.pro else 3)
    new = 0
    for p in gk.graduations(dex=dex, pages=pages):
        s = G.snapshot(p)
        if not s["pool"] or not is_graduation(s):
            continue
        created = _ts(s["created"]) or int(now)
        cur = con.execute("INSERT OR IGNORE INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, "
                          "liq0, peak, launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (s["pool"], s["token"], s["name"], s["dex"], created, int(now), s["price"], s["fdv"],
                           s["liq"], s["price"], launchpad_of(s)))
        if cur.rowcount:
            new += 1
            _obs(con, s, now, created)
            onchain(con, rpc, gk, s["pool"], s["token"])
    con.commit()
    return new


def due(con, now):
    out = []
    for r in con.execute("SELECT pool, created_ts, last_ts FROM pools WHERE created_ts > ?",
                         (int(now - HORIZON_H * 3600),)):
        age_h = (now - r["created_ts"]) / 3600
        gap = next(g for lim, g in CADENCE if age_h < lim)
        if not r["last_ts"] or now - r["last_ts"] >= gap:
            out.append(r["pool"])
    return out


def refresh(con, gk, now=None):
    now = now or time.time()
    pools = due(con, now)
    created = {r["pool"]: r["created_ts"] for r in con.execute("SELECT pool, created_ts FROM pools")}
    seen = set()
    for p in gk.pools(pools):
        s = G.snapshot(p)
        if s["pool"] in created:
            _obs(con, s, now, created[s["pool"]])
            seen.add(s["pool"])
    for missing in set(pools) - seen:   # no pool any more: record it, analysis treats it as dead
        con.execute("INSERT OR IGNORE INTO obs (pool, ts, age_h, price, liq, vol_h24, tx_h24) VALUES (?,?,?,0,0,0,0)",
                    (missing, int(now), (now - created[missing]) / 3600))
        con.execute("UPDATE pools SET last_ts=? WHERE pool=?", (int(now), missing))
    con.commit()
    return len(pools)


def finalize(con, gk, now=None, limit=50):
    """Once a pool is past the horizon, store its hourly path (one call per pool) if not stored yet."""
    now = now or time.time()
    # NOT EXISTS probes the candles primary key per pool (7.12.: NOT IN (SELECT DISTINCT ...) built the whole set of a
    # table with millions of rows on every call, and the deep history calls this every minute), newest first
    rows = con.execute("SELECT pool, created_ts FROM pools p WHERE created_ts <= ? AND NOT EXISTS "
                       "(SELECT 1 FROM candles c WHERE c.pool = p.pool) ORDER BY created_ts DESC LIMIT ?",
                       (int(now - HORIZON_H * 3600), limit)).fetchall()
    for r in rows:
        before = r["created_ts"] + (HORIZON_H + 2) * 3600
        for c in G.ohlcv_hour(gk, r["pool"], limit=HORIZON_H + 2, before=before):
            con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?)", (r["pool"], *c[:6]))
        con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,0,0,0,0,0)", (r["pool"], -1))  # marker: fetched
    con.commit()
    return len(rows)


def backfill(con, gk, rpc=None, hours_ago_min=168, hours_ago_max=336, pages=10, log=print, dex="pumpswap",
             finish=True):
    """Pro only: graduation pools created in a past window (megafilter keeps dead pools), then their hourly paths.
    Lets a full 7-day cohort be measured on day one instead of waiting a week. Walks the window one hour at a time
    so megafilter paging never truncates it."""
    if not gk.pro:
        raise SystemExit("backfill needs LONGTAIL_CG_KEY set to a key of a paid CoinGecko on-chain plan "
                         "(megafilter is a paid endpoint; a free Demo key is not enough)")
    now = time.time()
    n = 0
    for h in range(hours_ago_min, hours_ago_max):
        for p in gk.graduations(dex=dex, pages=pages, created_hour_min=h, created_hour_max=h + 1):
            s = G.snapshot(p)
            if not s["pool"] or not is_graduation(s, check_liq=False):
                continue
            cur = con.execute("INSERT OR IGNORE INTO pools (pool, token, name, dex, created_ts, first_seen_ts, launchpad) "
                              "VALUES (?,?,?,?,?,?,?)", (s["pool"], s["token"], s["name"], s["dex"],
                                                          _ts(s["created"]), int(now), launchpad_of(s)))
            n += cur.rowcount
        con.commit()
        log(f"hour -{h}: {n} pools so far, calls {gk.calls}")
    if not finish:
        return n
    finalize(con, gk, now, limit=100_000)
    set_grad_price(con)
    return n


def set_grad_price(con):
    """Graduation price and FDV from the first hourly candle (launchpad supply is 1e9); dust pools drop out here.
    7.12.: one UPDATE (no query per pool: after the long history there are thousands of pools whose path is empty and
    they were re-read on every step), and the peak of the 7-day path for pools that had no live re-reads."""
    con.execute("UPDATE pools SET price0 = (SELECT o FROM candles c WHERE c.pool = pools.pool AND c.ts > 0 AND c.o > 0 "
                "ORDER BY c.ts LIMIT 1) WHERE price0 IS NULL AND EXISTS (SELECT 1 FROM candles c WHERE "
                "c.pool = pools.pool AND c.ts > 0 AND c.o > 0)")
    con.execute("UPDATE pools SET fdv0 = price0 * 1e9 WHERE fdv0 IS NULL AND price0 > 0")
    con.execute("UPDATE pools SET peak = (SELECT MAX(h) FROM candles c WHERE c.pool = pools.pool AND c.ts > 0) "
                "WHERE peak IS NULL AND price0 > 0 AND EXISTS (SELECT 1 FROM candles c WHERE c.pool = pools.pool "
                "AND c.ts > 0)")
    con.commit()


def authority_late(con, rpc):
    # Mint/freeze authority rarely changes after graduation, so a late read is still useful. Holder shares are NOT
    # read for past pools: a week later the dumpers have sold into the pool, so today's split says nothing about
    # graduation (it would make dead tokens look "well distributed").
    if rpc is not None:
        for r in con.execute("SELECT pool, token FROM pools WHERE fdv0 >= ? AND mint_auth IS NULL",
                             (MIN_GRAD_FDV,)).fetchall():
            onchain(con, rpc, None, r["pool"], r["token"], when="backfill")
        con.commit()


def loop(gk, rpc, discover_every=None, refresh_every=300, finalize_every=3600):
    con = store.connect()
    discover_every = discover_every or (120 if gk.pro else 60)
    nxt = {"d": 0, "r": 0, "f": 0}
    while True:
        now = time.time()
        try:
            if now >= nxt["d"]:
                n = discover(con, gk, rpc, now)
                nxt["d"] = now + discover_every
                print(time.strftime("%H:%M:%S"), "new graduations:", n, "calls:", gk.calls, flush=True)
            if now >= nxt["r"]:
                refresh(con, gk, now)
                nxt["r"] = now + refresh_every
            if now >= nxt["f"]:
                finalize(con, gk, now)
                nxt["f"] = now + finalize_every
        except Exception as e:  # noqa: BLE001  keep collecting; one bad response must not stop a 2-week run
            print("error:", e, flush=True)
        time.sleep(5)
