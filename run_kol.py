"""KOL / influencer tracking: every call on X, what the price and volume did after it, call groups, call power
per KOL, and the wallets that sell into calls. Writes kol.db (only this script writes it).

    python3 run_kol.py loop                 # on the server: everything below every --every minutes
    python3 run_kol.py collect              # copy calls from tweets the bot already paid for (free)
    python3 run_kol.py search               # follow-up search + timeline of the best KOLs (Apify, budgeted)
    python3 run_kol.py measure              # price/volume after each call (GeckoTerminal, free)
    python3 run_kol.py flows                # who bought before / sold into a call (Helius, ~40 credits each)
    python3 run_kol.py score                # call power, groups, signals for the hype score
    python3 run_kol.py top                  # print the leaderboard
    python3 run_kol.py live                 # sync the real-time monitor with the watchlist (xquik, on the server)
    python3 run_kol.py backfill --tokens retro.json --budget 11   # one-off history: X posts on past tokens + KOL timelines

Budgets: Apify sources kol_search and kol_timeline in hype/apify.json, Helius flows_per_day in kol/config.json.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kol import collect, flows, measure, score, store  # noqa: E402

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kol", "config.json")


def config():
    with open(CONFIG) as f:
        return json.load(f)


def cmd_collect(a, con=None, cfg=None):
    con = con or store.connect()
    n = collect.from_hype_cache(con) + collect.from_webhook(con)
    con.commit()   # 9.11. (review izvori): xhook.drain opens its own connection; the kols upsert above left this one
    #                holding the write lock, so the drain waited 60 s and left the spool untouched every round
    try:   # 9.11. (audit P3/P21): webhook payloads spooled while the databases were locked
        from kol import chainwatch, xhook
        n += xhook.drain()
        chainwatch.drain()
    except Exception as e:  # noqa: BLE001
        print(f"collect spool: {type(e).__name__}: {e}", file=sys.stderr)
    for name, fn in (("chain", collect.from_chain),):   # 19.11.: no Telegram calls any more (kol/tgout.py)
        try:
            k = fn(con)
            n += k
            if k:
                print(f"collect {name}: {k} novih")
        except Exception as e:
            print(f"collect {name}: {type(e).__name__}: {e}", file=sys.stderr)
    con.commit()
    print(f"collect: {n} novih poziva")
    return n


def _popis_dana(con, ime, dohvati, now=None):
    """The rows of a GeckoTerminal list that is asked once a UTC day; [] when today's is in. 28.12. (vlasnik: memecoini na 20 %
    resursa): both lists show the last 24 hours, yet every round asked for them (13 requests, about 35 times a day). A list
    that answered only in part is stored and asked for again in the next round."""
    from event_calendar import http
    dan, cijeli = time.strftime("%Y-%m-%d", time.gmtime(now)), [True]
    st = json.loads((con.execute("SELECT value FROM kv WHERE key = 'liste_dan'").fetchone() or ("{}",))[0])
    if st.get(ime) == dan:
        return []

    def get(url, params):
        d = None                # a refusal raises; while another job holds the shared address the answer is None, without an error
        try:
            d = http.get_json(url, params, ttl=600, headers={"Accept": "application/json"})
        finally:
            cijeli[0] = cijeli[0] and d is not None
        return d
    rows = dohvati(get)
    if rows and cijeli[0]:
        con.execute("INSERT OR REPLACE INTO kv VALUES ('liste_dan', ?)", (json.dumps({**st, ime: dan}),))
    return rows


def cmd_search(a, con=None, cfg=None):
    from hype import apify
    con, cfg = con or store.connect(), cfg or config()
    if not apify.enabled():
        print("search: nema APIFY_TOKEN, preskačem")
        return 0
    n = 0
    from kol import discover
    from kol import graduates, novcanici_x, trending
    try:
        k = trending.collect_today(con, cfg, gecko=_popis_dana(
            con, "trending", lambda get: trending.fetch_gecko(get, pages=trending.config(cfg)["pages"])))
        con.commit()
        if k:
            print(f"trending: {k} novih tokena danas (GeckoTerminal + DexScreener boosts)")
    except Exception as e:  # noqa: BLE001
        print(f"trending: {type(e).__name__}: {e}", file=sys.stderr)
    try:   # 5.11.: graduated pump.fun tokens (PumpSwap pools by activity): the pool of tokens that did not die
        c = graduates.config(cfg)
        k = graduates.collect(con, cfg, rows=_popis_dana(con, "bondani", lambda get: graduates.fetch(get, c["pages"], c["sorts"])))
        con.commit()
        if k:
            print(f"bondani: {k} novih tokena u popisu (GeckoTerminal pumpswap)")
    except Exception as e:  # noqa: BLE001
        print(f"bondani: {type(e).__name__}: {e}", file=sys.stderr)
    from usage import xbudzet
    # 27.11. (vlasnik): priority 1 of the X budget first (calls on the tokens our watched wallets buy)
    steps = (("novcanici", novcanici_x.search),
             ("followup", collect.followup), ("timeline", collect.timeline), ("stars", collect.stars),
             ("winners", discover.winners), ("trending", trending.search), ("audit", discover.audit),
             ("graph", discover.graph))
    # 14.12. (val 2, x-dubina; proposal 9): one switch pauses the paid search for NEW accounts. Shipped true = as
    # before. The weekly profile check of known top accounts (audit) is not a search for new ones and always runs.
    if not (cfg.get("discover") or {}).get("trazenje_novih", True):
        steps = tuple(s for s in steps if s[0] not in NOVI_RACUNI)
        print("search: traženje novih računa je pauzirano (prijedlog 9), preskačem " + ", ".join(NOVI_RACUNI))
    for name, fn in steps:
        try:
            k = fn(con, cfg)
            con.commit()
            n += k
            print(f"search {name}: {k} novih poziva")
        except (apify.BudgetExceeded, xbudzet.Cap) as e:
            print(f"search {name}: {e}")
        except Exception as e:
            print(f"search {name}: {type(e).__name__}: {e}", file=sys.stderr)
    return n


NOVI_RACUNI = ("followup", "winners", "trending", "graph")   # the steps of cmd_search that look for new accounts


def cmd_deleted(a, con=None, cfg=None):
    """Re-check measured X calls by tweet id: deleted posts get deleted_ts (kol/deleted.py), the score punishes
    accounts that delete their losers."""
    from kol import deleted
    con, cfg = con or store.connect(), cfg or config()
    return deleted.check(con, cfg)


def cmd_snap(a, con=None, cfg=None):
    """DexScreener price/volume snapshot of every token called in the last day, then outcomes from snapshots."""
    from kol import snap
    con, cfg = con or store.connect(), cfg or config()
    k = snap.take(con)
    n = snap.measure(con, cfg)
    print(f"snap: {k} tokena snimljeno (DexScreener), {n} poziva izmjereno iz snimki")


def cmd_measure(a, con=None, cfg=None):
    con, cfg = con or store.connect(), cfg or config()
    t, c = measure.run(con, cfg, verbose=getattr(a, "verbose", False))
    print(f"measure: {t} tokena, {c} poziva izmjereno")
    from kol import sessions
    b = sessions.backfill(con, cfg, measure.ohlcv)
    if b:
        print(f"sesije: satni volumen za {b} starijih tokena")


def cmd_minute(a, con=None, cfg=None):
    """9.11. (Jure): 1-minute candles right after each call -> +5/10/15/20/30 % before the stop, per account and crew.
    One pass (the loop below is the normal way); writes minute.db, reads kol.db."""
    from kol import minute
    minute.loop(cfg or config(), once=True)


def cmd_minute_loop(a, con=None, cfg=None):
    """start.sh: keep minute python3 run_kol.py minute-loop. The only writer of minute.db: fills the history as fast
    as the free GeckoTerminal budget allows (crews first), then keeps up with new calls."""
    from kol import minute
    minute.loop(cfg or config())


def cmd_flows(a, con=None, cfg=None):
    con, cfg = con or store.connect(), cfg or config()
    if not os.environ.get("HELIUS_API_KEY"):
        print("flows: nema HELIUS_API_KEY, preskačem")
        return
    n, cr = flows.run(con, cfg, verbose=getattr(a, "verbose", False))
    print(f"flows: {n} poziva provjereno, {cr} Helius kredita")


def cmd_score(a, con=None, cfg=None):
    con, cfg = con or store.connect(), cfg or config()
    n, g, s = score.run(con, cfg)
    print(f"score: {n} KOL-ova, {g} grupnih poziva, {s} svježih signala")


def cmd_top(a):
    con = store.connect()
    rows = con.execute("SELECT handle, followers, score, power_rel, stats FROM kols WHERE score IS NOT NULL "
                       "ORDER BY score DESC LIMIT ?", (a.n,)).fetchall()
    for h, f, s, p, st in rows:
        st = json.loads(st or "{}")
        print(f"{s:5.1f}  @{h:<20} {f or 0:>8,} pratitelja  {st.get('measured', 0):>3} poziva  "
              f"pogodak {st.get('hit_rate', 0):.0%}  moć/pratitelj {p or 0:.2f}x")


def _load_tokens(path):
    """JSON list or JSONL of {mint, launch_ts, peak_ts, winner, peak_mult?, symbol?}."""
    with open(path) as f:
        txt = f.read().strip()
    return json.loads(txt) if txt.startswith("[") else [json.loads(l) for l in txt.splitlines() if l.strip()]


def cmd_backfill(a):
    """History in one night: posts on past winners and non-winners, then the found KOLs' timelines, then prices."""
    from hype import apify
    from kol import backfill
    cfg_a = apify.config()
    cfg_a["daily_usd"]["kol_backfill"] = a.budget  # one-off budget for this run only, the server keeps 0
    apify.config = lambda: cfg_a
    con, cfg = store.connect(), config()
    # on the server (start.sh, KOL_BACKFILL_USD): once per budget value, so a redeploy does not pay again
    done = (con.execute("SELECT value FROM kv WHERE key = 'backfill_done'").fetchone() or (None,))[0]
    if done == str(a.budget) and not a.force:
        print(f"backfill: budžet ${a.budget} već odrađen, preskačem (--force za ponovno)")
        return
    from kol import trending
    pool = _load_tokens(a.tokens) if a.tokens else backfill.tokens_from_db(con, max_age_d=getattr(a, "max_age_d", 90))
    pool += [t for t in trending.for_backfill(con) if t["mint"] not in {x["mint"] for x in pool}]   # 5.11.: trending too
    toks = backfill.pick(pool, a.winners, a.losers, exclude=backfill.done_targets(con, "backfill_token"))
    print(f"backfill: {len(toks)} tokena ({a.winners} pobjednika + {a.losers} ostalih), budžet ${a.budget}"
          + ("" if a.tokens else " (lista iz kol.db)"), flush=True)
    try:
        backfill.search_tokens(con, toks, apify.run, a.per_token)
        since = min(t["launch_ts"] for t in toks) if toks else int(time.time()) - 30 * 86400
        backfill.search_timelines(con, backfill.top_handles(con, a.kols), apify.run, since, a.per_kol)
    except apify.BudgetExceeded as e:
        print(f"backfill: {e}")
    con.execute("INSERT OR REPLACE INTO kv VALUES ('backfill_done', ?)", (str(a.budget),))
    con.commit()
    print(f"backfill: pretraga gotova, potrošeno ${apify.spent('kol_backfill'):.2f}", flush=True)
    cmd_collect(a, con, cfg)
    cfg["measure_tokens_per_run"] = 100000
    cmd_measure(a, con, cfg)
    cmd_score(a, con, cfg)


def _social(job):
    """19.11. (vlasnik: influenceri i Telegram jednom u 5 dana): the refresh window of ops/drustveni (open on error)."""
    try:
        from ops import drustveni
        return drustveni.gate(job)
    except ImportError:
        return True


def cmd_live(a, con=None, cfg=None):
    from kol import live
    con, cfg = con or store.connect(), cfg or config()
    if not _social("kol_live"):   # outside the window the paid xquik monitor is stopped once, then nothing
        live.pause(con, cfg)
        return
    r = live.sync(con, cfg)
    if r is None:
        print("live: nema javnog URL-a (RENDER_EXTERNAL_URL) ili APIFY_TOKEN, preskačem")


def cmd_traces(a, con=None, cfg=None):
    """Suspicious transfers around tracked wallets (kol/traces.py) from hype.db chain_transfers (27.11.: the daily
    transfer batch of kol/rotacija, cmd_rotacija runs before it in the night round; the webhook is SWAP only)."""
    from kol import chainwatch, traces
    con, cfg = con or store.connect(), cfg or config()
    n = traces.run(con, chainwatch.HYPE_DB, cfg)
    if n:
        print(f"tragovi: {n} novih (primio pa zvao / veza / supply)")


def cmd_crew(a, con=None, cfg=None):
    """Who engages on fresh calls of reaching accounts and whether they bought before (kol/crew.py)."""
    from kol import chainwatch, crew
    con, cfg = con or store.connect(), cfg or config()
    crew.run(con, cfg, chainwatch.HYPE_DB)


def cmd_xhook(a, con=None, cfg=None):
    """twitterapi.io filter rules for the live X watch (kol/xhook.py)."""
    from kol import xhook
    con, cfg = con or store.connect(), cfg or config()
    # 19.11.: outside the refresh window only the accounts the real-money account follows keep their X push rule
    # (their calls are entries of real money); every other rule is switched off once (xhook.sync only_followed)
    # 14.12. (val 2, x-dubina): xhook.samo_praceni keeps that mode on for good (shipped false = as before)
    only = bool(xhook.config(cfg).get("samo_praceni")) or not _social("kol_xhook")
    from kol import xprekid
    try:
        r = xhook.sync(con, cfg, only_followed=only)
    except xprekid.Stoji as e:   # 25.12.: the source is off: one line, nothing marked as done
        print(f"xhook: {e}")
        return
    if r is None:
        print("xhook: nema TWITTERAPI_IO_KEY ili javnog URL-a, preskačem")


def cmd_dubina_x(a, con=None, cfg=None):
    """14.12. (val 2, x-dubina): the weekly decision which X accounts are read in depth (kol/dubina_x.py). Due once
    an ISO week (or when the deep set of tokens was decided again); every other round it returns at once. No paid
    call. Never raises: on any error the stored set stays in force."""
    try:
        from kol import dubina_x
        con, cfg = con or store.connect(), cfg or config()
        con.commit()   # the step owns its transaction: a failed decision rolls back only its own writes
        return dubina_x.odluci(con, cfg, javi_nije=getattr(a, "cmd", None) == "dubina-x")
    except Exception as e:  # noqa: BLE001
        print(f"dubina X: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def cmd_chain(a, con=None, cfg=None):
    """KOL wallets from public lists (daily) and the Helius webhook that follows their swaps."""
    from kol import chainwatch, idents
    con, cfg = con or store.connect(), cfg or config()
    got = idents.refresh(con, cfg)
    if got:
        print(f"kol novčanici: {got}")
    r = chainwatch.sync(con, cfg["chain"])
    if r is None:
        print("chain: nema HELIUS_API_KEY ili javnog URL-a, preskačem")


def cmd_rotacija(a, con=None, cfg=None):
    """27.11. (kol/rotacija.py): parked wallets back when useful, the weekly webhook rotation (night only, every 7
    days) and the day's transfer batch (Helius, chain.transferi.credits_day); never deletes a row."""
    from kol import rotacija
    con, cfg = con or store.connect(), cfg or config()
    if getattr(a, "force", False):
        print(rotacija.rotate(con, cfg["chain"], force=True))
        return
    rotacija.night(con, cfg["chain"])


def cmd_converge(a, con=None, cfg=None):
    from kol import converge
    con, cfg = con or store.connect(), cfg or config()
    conv = converge.compute(cfg=cfg.get("converge"), good=cfg["good_score"])
    converge.save(con, conv)
    con.commit()
    best = sorted(conv.items(), key=lambda kv: -kv[1]["score"])[:5]
    print(f"konvergencija: {len(conv)} tokena" + "".join(f"\n  {t} {r['score']:.0f} {'+'.join(r['platforms'])}" for t, r in best))


# 9.11. 21:40 (Jure: "brave zakaži za iza ponoć"): by day a round does only the cheap, freshness-critical steps
# (webhook spool, chain list, X watch, live KOLs, snapshots, convergence, crews: seconds to a few minutes); the
# scoring (40+ min of CPU), traces, the GeckoTerminal measure, Helius flows and the deleted-posts check run only in
# the night window (ops/heavy.NIGHT). KOL_FULL_ROUND=1 forces the full round at any hour.
DAY_STEPS = ("cmd_collect", "cmd_chain", "cmd_xhook", "cmd_live", "cmd_snap", "cmd_converge", "cmd_crew")
# 14.12. (val 2, x-dubina): cmd_dubina_x right before the scoring (rounds have been killed inside or after it)
NIGHT_STEPS = ("cmd_collect", "cmd_chain", "cmd_xhook", "cmd_live", "cmd_snap", "cmd_converge", "cmd_dubina_x",
               "cmd_score", "cmd_rotacija", "cmd_traces", "cmd_measure", "cmd_flows", "cmd_deleted", "cmd_crew")


# 19.11. (vlasnik: "stop spending resources on scraping influencers and Telegram channels ... once every 5 days. What
# I want every day is wallets"; ops/drustveni.py): outside the refresh window a round keeps only what wallets need:
# the spool drain and Telegram/chain copy (local), the KOL wallet list + Helius webhook (cmd_chain), the X push rules
# and the xquik monitor switched off (cmd_xhook / cmd_live pause once; the followed accounts of real money keep their
# rule), and at night the traces and Helius flows of wallets around calls. No scoring, measuring, snapshots, crews,
# deletion checks, no search round; the day round then runs without the heavy-job lock.
WALLET_DAY_STEPS = ("cmd_collect", "cmd_chain", "cmd_xhook", "cmd_live")
WALLET_NIGHT_STEPS = ("cmd_collect", "cmd_chain", "cmd_xhook", "cmd_live", "cmd_rotacija", "cmd_traces", "cmd_flows")


def round_steps(full=None, social=None):
    """Names of the steps of one round: the full set at night (or when forced), the light set by day; outside the
    social refresh window (ops/drustveni) the wallet part only."""
    if full is None:
        from ops import heavy
        full = os.environ.get("KOL_FULL_ROUND") == "1" or heavy.night_now()
    if social is None:
        social = _social("kol_krug")
    if not social:
        return WALLET_NIGHT_STEPS if full else WALLET_DAY_STEPS
    return NIGHT_STEPS if full else DAY_STEPS


def cycle(a):
    # 8.11. 21:00: two rounds without bot detection still died at 60 min with no scoring part finished; nothing in
    # the log said where. Every 10 min the main thread's stack goes to stderr, so the next kill shows the exact line.
    import faulthandler
    faulthandler.dump_traceback_later(600, repeat=True)
    con, cfg = store.connect(), config()
    names = round_steps()
    if names is DAY_STEPS:
        print("krug: dnevni (lagani) krug; ocjenjivanje, mjerenje i tokovi idu u noćnom prozoru", flush=True)
    elif names in (WALLET_DAY_STEPS, WALLET_NIGHT_STEPS):
        print("krug: samo novčanici (društveni prozor zatvoren)", flush=True)
    # the quick steps first: the slow GeckoTerminal measure used to come before scoring, and with several deploys an
    # hour the process restarted inside it, so bot flags, groups and the watchlist were rarely recomputed (1.11.)
    # 8.11.: scoring ran 30+ min and the round was killed at 60 min every time for 2+ days, so the webhook list
    # (cmd_chain), the X watch (cmd_xhook), convergence and measuring never ran; the cheap steps go first now
    # 8.11. 18:00: cmd_search (twitterapi.io timelines of ~300 accounts) took 20-31 min of network waiting while
    # holding the heavy-job lock, so the round still died before scoring finished; it goes last now
    # 9.11. 13:30: cmd_measure's session backfill held the round 10+ min and the minute check behind it never ran;
    # the minute check is its own process now (run_kol.py minute-loop, minute.db), not a step of the round
    # 9.11. 18:20: cmd_search (twitterapi.io timelines, GeckoTerminal trending) took 45 min at 16:41 and 20+ min at
    # 18:05 while holding the heavy-job lock: no page build, no exits rollback, no learn, no archive could run and
    # Pregled/Tokeni fell to the last copy or a 503 ("aplikacija puca"). It is network waiting, not memory, so it
    # runs after the round in its own child WITHOUT the lock (cmd_search_round); the collect after it goes with it.
    for name in names:
        step = globals()[name]
        t = time.time()
        try:
            step(a, con, cfg)
        except Exception as e:
            print(f"{step.__name__}: {type(e).__name__}: {e}", file=sys.stderr)
        if time.time() - t >= 60:   # 8.11.: the round was killed at 60 min for days and nobody could tell which step
            print(f"krug: {step.__name__} trajao {time.time() - t:.0f} s", flush=True)
    con.close()


def cmd_search_round(a):
    """The network-bound part of the round (cmd_search, then collect of what it found), in its own process and
    outside the heavy-job lock: it waits on twitterapi.io/GeckoTerminal for 20-45 min and holds little memory."""
    import faulthandler
    faulthandler.dump_traceback_later(600, repeat=True)
    con, cfg = store.connect(), config()
    for step in (cmd_search, cmd_collect):
        t = time.time()
        try:
            step(a, con, cfg)
        except Exception as e:
            print(f"{step.__name__}: {type(e).__name__}: {e}", file=sys.stderr)
        if time.time() - t >= 60:
            print(f"krug: {step.__name__} trajao {time.time() - t:.0f} s", flush=True)
    con.close()


def cmd_loop(a):
    # history collected off-server, imported once per file: kol/seed.db.gz (X backfill) and
    # kol/seed_callanalyser.db.gz (Telegram calls from Nicholas's Call Analyser export, measured off-server)
    for path in (store.SEED, store.SEED_CA):
        try:
            con = store.connect()
            n = store.import_seed(con, path)
            con.close()
            if n:
                print(f"seed {os.path.basename(path)}: {n} povijesnih poziva uvezeno")
        except Exception as e:
            print(f"seed {os.path.basename(path)}: {type(e).__name__}: {e}", file=sys.stderr)
    while True:
        # each round in its own short process (1.11.: this loop sat at ~85 MB between rounds on the 512 MB server,
        # trim could not hand it back); the round's memory goes back to the system when it ends
        import subprocess
        base = [sys.executable, os.path.abspath(__file__)] + (["--verbose"] if a.verbose else [])
        timeout = max(600, a.every * 60 * 3)
        from ops import heavy   # one heavy job at a time on the 512 MB server (2.11.)
        # 19.11. (ops/drustveni): outside the refresh window the round is the wallet part only (round_steps); by day
        # that is seconds of local work and a list sync, so it runs without the heavy-job lock
        social = _social("kol_krug")
        try:
            if social or heavy.night_now():
                heavy.run(base + ["once"], timeout=timeout)
            else:
                subprocess.run(base + ["once"], timeout=timeout, preexec_fn=heavy._nicer)
        except subprocess.TimeoutExpired:
            print("krug: predugo, prekinut", file=sys.stderr)
        if social:
            try:   # 9.11. 18:20: the network-bound search without the lock, so pages and other jobs are not held behind it
                subprocess.run(base + ["search-round"], timeout=timeout, preexec_fn=heavy._nicer)
            except subprocess.TimeoutExpired:
                print("krug: search-round predugo, prekinut", file=sys.stderr)
        time.sleep(a.every * 60)


def main(argv=None):
    try:   # 10.11. (Jure): errors go to Sentry (ops/sentry.py); a no-op without SENTRY_DSN, never stops the start
        from ops import sentry
        sentry.init("kol")
    except Exception as e:  # noqa: BLE001
        print(f"sentry: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("collect", "search", "search-round", "snap", "measure", "minute", "minute-loop", "flows", "score", "once",
                 "live", "chain", "converge", "dubina-x"):
        sub.add_parser(name)
    lp = sub.add_parser("loop")
    lp.add_argument("--every", type=int, default=20, help="minuta između krugova")
    bp = sub.add_parser("backfill")
    bp.add_argument("--tokens", help="JSON/JSONL s tokenima iz retrospektive; bez toga lista iz kol.db (pozivi + snimke)")
    bp.add_argument("--force", action="store_true", help="ponovi i kad je taj budžet već odrađen (kv backfill_done)")
    bp.add_argument("--max-age-d", type=int, default=90, help="tokens called within this many days (2nd round: 180)")
    bp.add_argument("--winners", type=int, default=400)
    bp.add_argument("--losers", type=int, default=400)
    bp.add_argument("--per-token", type=int, default=20, help="postova po tokenu")
    bp.add_argument("--kols", type=int, default=150, help="koliko KOL-ova dobiva povijest timelinea")
    bp.add_argument("--per-kol", type=int, default=100)
    bp.add_argument("--budget", type=float, default=11.0, help="USD za cijeli backfill (Apify)")
    rp = sub.add_parser("rotacija")
    rp.add_argument("--force", action="store_true", help="tjedna rotacija odmah (izvan rasporeda i noći)")
    tp = sub.add_parser("top")
    tp.add_argument("-n", type=int, default=30)
    a = p.parse_args(argv)
    {"collect": cmd_collect, "search": cmd_search, "snap": cmd_snap, "measure": cmd_measure, "flows": cmd_flows, "score": cmd_score,
     "top": cmd_top, "live": cmd_live, "loop": cmd_loop, "once": cycle, "backfill": cmd_backfill,
     "chain": cmd_chain, "converge": cmd_converge, "minute": cmd_minute, "minute-loop": cmd_minute_loop,
     "search-round": cmd_search_round, "rotacija": cmd_rotacija, "dubina-x": cmd_dubina_x}[a.cmd](a)


if __name__ == "__main__":
    try:   # 15.11. (owner switch fokus_midcap, ops/fokus.py): its microcap sub-commands end at once while it is on
        from ops import fokus
        fokus.gate()
    except ImportError:
        pass
    try:   # 19.11. (vlasnik: influenceri i Telegram jednom u 5 dana, ops/drustveni.py): outside the window it ends at once
        from ops import drustveni
        drustveni.gate_main()
    except ImportError:
        pass
    main()
