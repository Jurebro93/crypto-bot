"""The passes (run_bnb.py): backfill (here, overnight: Steps 1-3 against the real sources, resumable), pass (production:
the same, bounded by pass_max_s["pass"] and calls_day), track (the tracking poller and the measurement), report.

Resumable by construction: the universe, the candles (candles_ts), every read slice (bnb_fetch), every swap (tx, log
index) and every read event (bnb_cover) are stored as they are done, so a stop loses at most the slice in flight.
"""
import json
import time

from bnb import chain, izvor, klasa, pumpe, store
from bnb import rpc as brpc


def calls_today(con, now):
    return int(float(store.kv(con, f"calls:{store.day(now)}") or 0))


def add_calls(con, now, n):
    if n > 0:
        store.kv(con, f"calls:{store.day(now)}", calls_today(con, now) + int(n))
        con.commit()


def _rpc(c):
    return brpc.Rpc(c["rpc_logs"], gap=float(c["rpc_gap_s"]))


def _misc(c):
    return brpc.Rpc(c.get("rpc_misc") or c["rpc_logs"], gap=float(c["rpc_gap_s"]))


def fill(con, c, now, clock, log=print, kind="backfill", max_events=None, gt_budget=None):
    """Steps 1-3 once. -> summary dict."""
    out = {"kind": kind}
    t0 = time.monotonic()
    out["px"] = chain.fill_prices(con, now)
    last = int(float(store.kv(con, "discover_ts") or 0))
    if now - last > float(c["discover_h"]) * 3600:
        kept, seen = pumpe.discover(con, c, now, log)
        store.kv(con, "discover_ts", int(now))
        con.commit()
        out["discover"] = {"kept": kept, "seen": seen}
        log(f"{store.PREFIX}tokeni: {kept} memecoina u pojasu od {seen} viđenih")
    else:   # 8.12.: between discoveries the list's values come from one free DexScreener read a pass
        try:
            n, asked = pumpe.osvjezi(con, c, now, log)
            out["osvjezeno"] = {"n": n, "asked": asked}
        except Exception as e:  # noqa: BLE001 - the pass goes on; the list then shows only what is fresh enough
            log(f"{store.PREFIX}osvježavanje popisa nije uspjelo: {type(e).__name__}")
    rpc = _rpc(c)
    blocks = px = None
    read, rounds, b = 0, 0, {}
    cap = int(c["calls_day"])
    while True:
        rounds += 1
        # candles in rounds of gt_round calls, then the pumps they found are read at once: the first results come
        # within minutes, not after the whole universe's candles (GeckoTerminal is the slow source: ~4-16 s a call)
        step = int(gt_budget) if gt_budget is not None else int(c.get("gt_round") or 40)
        # the first round of a backfill reads what earlier runs already found before it asks for more candles
        if rounds == 1 and kind == "backfill" and chain.due(con, pumpe.load(con), now, c):
            b = {"tokens": 0, "candled": 0, "gt_calls": 0, "events_new": 0, "events": 0, "left": 1}
        else:
            b = pumpe.build(con, c, now, clock, log, gt_budget=step)
        log(f"{store.PREFIX}svijeće: {b['candled']} tokena ({b['gt_calls']} GeckoTerminal poziva, ostalo {b['left']}); "
            f"pumpi {b['events']} (novih {b['events_new']})")
        todo = chain.due(con, pumpe.load(con), now, c)
        if max_events:
            todo = todo[:int(max_events)]
        out["due"] = len(todo)
        if todo and blocks is None:
            blocks = chain.Blocks(rpc, c["block_s"])
            px = chain.Px(con)
        for e in todo:
            if clock.over():
                out["cut"] = "vrijeme"
                break
            if store.size_mb() > float(c["db_max_mb"]):
                out["cut"] = f"bnb.db iznad {c['db_max_mb']} MB"
                break
            if kind == "pass" and calls_today(con, now) >= cap:
                out["cut"] = "dnevni strop poziva"
                break
            n0 = rpc.n
            r = chain.fetch_event(con, c, e, rpc, blocks, px, now, clock, log)
            add_calls(con, now, rpc.n - n0)
            read += r["complete"]
            if r.get("no_history"):
                out["cut"] = "RPC ne daje povijest"
                log(f"{store.PREFIX}RPC za logove ne daje stare blokove: čitanje pumpi preskočeno do sljedećeg prolaza")
                break
            log(f"{store.PREFIX}{e.get('symbol')} {e['tier']} {time.strftime('%d.%m. %H:%M', time.gmtime(e['t0']))}: "
                f"{r['swaps']} swapova, {r['calls']} poziva, {r['reach']}{'' if r['complete'] else ' (nedovršeno)'}; "
                f"baza {store.size_mb():.0f} MB")
        if kind == "backfill" and read:   # a list after every round: partial results are on disk
            evs = pumpe.load(con)
            chain.build_parts(con, c, evs)
            _st, f = klasa.run(con, c, evs, now, _misc(c))
            if store.size_mb() > 0.75 * float(c["db_max_mb"]):   # backfill: keep the swaps while there is room
                out["pruned"] = out.get("pruned", 0) + chain.prune_trades(con, c, pumpe.load(con), now)
            store.kv_json(con, "last", dict(out, lijevak=f, read=read))
            con.commit()
            log(klasa.funnel_line(f))
        if out.get("cut") or clock.over() or not b.get("left") or gt_budget is not None or max_events:
            break
    out["pumpe"] = b
    out["read"] = read
    events = pumpe.load(con)
    chain.build_parts(con, c, events)
    st, f = klasa.run(con, c, events, now, _misc(c))
    if kind == "pass" or store.size_mb() > 0.75 * float(c["db_max_mb"]):
        out["pruned"] = out.get("pruned", 0) + chain.prune_trades(con, c, pumpe.load(con), now)
    out["lijevak"] = f
    out["secs"] = round(time.monotonic() - t0, 1)
    out["calls"] = {"rpc": brpc.calls_line(), "free": dict(izvor.CALLS)}
    store.kv_json(con, "last", out)
    con.execute("INSERT INTO bnb_runs VALUES (?,?,?,?,?)", (int(now), kind, out["secs"], json.dumps(out["calls"]),
                                                           json.dumps(f, ensure_ascii=False)))
    con.commit()
    log(klasa.funnel_line(f))
    return out
