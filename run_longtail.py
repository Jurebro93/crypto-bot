"""Long Tail survival tracker CLI (see longtail/README.md).

  python3 run_longtail.py discover          # one pass: new PumpSwap graduations
  python3 run_longtail.py refresh           # re-read pools that are due
  python3 run_longtail.py backfill --from 336 --to 168   # Pro key: a past cohort, measured at once
  python3 run_longtail.py run               # collector loop (survival only)
  python3 run_longtail.py jobs              # everything: live + deep + wallets + nightly history, with budget
  python3 run_longtail.py report            # longtail_data/site/index.html + survival.json
  python3 run_longtail.py lt2 crash --limit 5   # one step of one Graduation Survival 2 job, once, counted like in the
                                            # loop: life | crash | creators | capture | sellers | cohort
  python3 run_longtail.py helius            # 10.12. (Helius plan): the night read of first buyers, then of the first
                                            # 30 minutes of a sample (longtail/firstbuyers.py; 01-06 Zagreb only, caps
                                            # inside; run_sched.py starts it); helius firstbuyers | window30 [--limit N]
                                            # one mode; helius status; helius reset:<mode> after a stopped pilot

Without any key (the judge path; longtail_sample/ only, never longtail_data/):
  python3 run_longtail.py sample            # load longtail/sample_pools.tsv keyless -> longtail_sample/survival.db + site/
  python3 run_longtail.py sample --list FILE --dir DIR [--rpc]   # another list; --rpc: mint/freeze authority read now
  python3 run_longtail.py sample --fetch-list [--list-url URL]   # list missing: download it from the live site first
                                            # (one keyless GET of /graduation-survival/sample.tsv, checked, then sample)
  python3 run_longtail.py serve             # the three tracker pages on http://127.0.0.1:8765/graduation-survival
  python3 run_longtail.py sample --export 2026-11-20 [--cap 200] [--out FILE]   # where the tracker runs: one day's
                                            # graduations as a list (database opened read-only, no API call)
"""
import argparse
import os

from longtail import analyze, collect, report, store
from longtail.gecko import Gecko
from longtail.solana import Rpc

SAMPLE_LIST = os.path.join("longtail", "sample_pools.tsv")
SAMPLE_DIR = "longtail_sample"
UNREACHABLE = "CoinGecko unreachable"   # how longtail.gecko's RuntimeError starts after its five tries


def main(argv=None):
    try:   # 2.12.: errors go to Sentry like every long-running job (ops/sentry.py; a no-op without SENTRY_DSN)
        from ops import sentry
        sentry.init("longtail")
    except Exception as e:  # noqa: BLE001
        print(f"sentry: {type(e).__name__}: {e}", flush=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["discover", "refresh", "finalize", "backfill", "run", "jobs", "report",
                                    "sample", "serve", "lt2", "helius"])
    ap.add_argument("what", nargs="?", default=None,
                    help="lt2: which step to run once (life, crash, creators, capture, sellers, cohort); helius: "
                         "firstbuyers | window30 | status | reset:<mode> (none: both modes)")
    ap.add_argument("--limit", type=int, default=None,
                    help="lt2: at most this many calls in the step; helius: at most this many graduations a mode")
    ap.add_argument("--from", dest="hmax", type=int, default=336, help="backfill: hours ago, oldest")
    ap.add_argument("--to", dest="hmin", type=int, default=168, help="backfill: hours ago, newest")
    ap.add_argument("--pages", type=int, default=10)
    ap.add_argument("--no-rpc", action="store_true")
    ap.add_argument("--list", default=SAMPLE_LIST, help="sample: the list file (pool, token, launchpad, created_ts)")
    ap.add_argument("--dir", default=SAMPLE_DIR, help="sample / serve: the sample's own folder")
    ap.add_argument("--rpc", action="store_true", help="sample: read mint/freeze authority now (public Solana RPC)")
    ap.add_argument("--fetch-list", action="store_true",
                    help="sample: when the --list file is missing, download it from the live site first (one GET)")
    ap.add_argument("--list-url", default=None, help="sample --fetch-list: where the list is downloaded from "
                                                     "(default https://memesonar.app/graduation-survival/sample.tsv)")
    ap.add_argument("--export", metavar="YYYY-MM-DD", help="sample: export that UTC day's graduations as a list")
    ap.add_argument("--cap", type=int, default=200, help="sample --export: at most this many rows")
    ap.add_argument("--out", default=SAMPLE_LIST, help="sample --export: where the list is written")
    ap.add_argument("--db", default=None, help="sample --export: the tracker database (default: its usual path)")
    ap.add_argument("--port", type=int, default=8765, help="serve: local port")
    a = ap.parse_args(argv)
    if a.cmd == "sample":
        return _sample(a)
    if a.cmd == "serve":
        return _serve(a)
    if a.cmd == "lt2":
        return _lt2(a)
    if a.cmd == "helius":   # no CoinGecko or RPC client: Helius only, through longtail/firstbuyers.py
        from longtail import firstbuyers
        return firstbuyers.main(a.what, limit=a.limit)
    gk = Gecko()
    rpc = None if a.no_rpc else Rpc()
    con = store.connect()
    if a.cmd == "discover":
        try:
            found = collect.discover(con, gk, rpc)
        except RuntimeError as e:
            # 14.12. (clean-clone check): without a key the public API's limit ("too many requests", likely right
            # after the sample load) is one line and exit 1, never a traceback; with a key nothing changes
            if getattr(gk, "key", None) != "" or not str(e).startswith(UNREACHABLE):
                raise
            print("discover: the public GeckoTerminal API is not answering (too many requests, or no connection). "
                  "Wait a minute and run the same command again.")
            return 1
        print("new graduations:", found)
    elif a.cmd == "refresh":
        print("refreshed:", collect.refresh(con, gk))
    elif a.cmd == "finalize":
        print("paths stored:", collect.finalize(con, gk))
    elif a.cmd == "backfill":
        print("backfilled pools:", collect.backfill(con, gk, rpc, a.hmin, a.hmax, a.pages))
    elif a.cmd == "run":
        collect.loop(gk, rpc)
    elif a.cmd == "jobs":       # the full collection (A + B + C) with its budget, longtail/jobs.py
        from longtail import jobs
        jobs.run(gk, rpc)
    elif a.cmd == "report":
        out = os.path.join(os.path.dirname(store.path()), "site")
        print(report.write(analyze.summary(con), out))
    print("CoinGecko calls:", gk.calls, "| RPC calls:", rpc.calls if rpc else 0)


def _lt2(a):
    """One step of one Graduation Survival 2 job with the loop's counting and stop (longtail/jobs.lt2_once). The
    creator step builds its own Solana client (never the node from SOLANA_RPC_URL)."""
    from longtail import jobs
    steps = ("life", "crash", "creators", "capture", "sellers", "cohort")
    if a.what not in steps:
        print("lt2: say which step: " + " | ".join(steps))
        return 2
    gk = Gecko()
    used = jobs.lt2_once(a.what, gk, limit=a.limit)
    print("CoinGecko calls:", gk.calls)
    return 0 if used is not None else 1


def _sample(a):
    """The keyless sample: never the environment key, never the normal database."""
    from longtail import sample
    if a.export:   # read-only export of one day (where the tracker's database is); no API call
        sample.export_to(a.db or sample.db_path(), a.export, a.cap, a.out)
        return 0
    if a.fetch_list and os.path.exists(a.list):
        print(f"sample: {a.list} is already here; --fetch-list downloads the list only when it is missing")
    elif a.fetch_list:   # 8.12. (HK-LISTA): the live site serves the judges' list; one keyless GET, checked first
        url = a.list_url or sample.LIST_URL
        try:
            got = sample.fetch_list(url, a.list)
        except sample.FetchError as e:
            print(f"sample --fetch-list: {e}")
            return 2
        print(f"sample: downloaded {len(got)} graduations from {url} to {a.list}")
    if not os.path.exists(a.list):
        print(f"no sample list at {a.list}: add --fetch-list to download it from the live site, or pass --list FILE "
              "(tab-separated: pool, token, launchpad, created_ts)")
        return 2
    rows = sample.read_list(a.list)
    os.makedirs(a.dir, exist_ok=True)
    con = store.connect(os.path.join(a.dir, "survival.db"))
    gk = Gecko(key="", demo=False)   # the public GeckoTerminal host, no key header
    rpc = None
    if a.rpc:
        from longtail.solana import DEFAULT_RPC
        rpc = Rpc(url=DEFAULT_RPC)   # the public mainnet RPC, never a node from the environment
    try:
        sample.load(con, rows, gk, rpc=rpc)
    except sample.Stopped as e:   # 14.12. (review): the public API's limit is one line and exit 1, never a traceback
        print(f"sample: {e}")
        con.close()
        return 1
    except KeyboardInterrupt:   # 14.12. (clean-clone check): Ctrl+C is one line too; every pool read so far is kept
        try:
            con.rollback()
            done = con.execute("SELECT COUNT(DISTINCT pool) FROM candles").fetchone()[0]
            con.close()
        except Exception:  # noqa: BLE001 - the line is printed whatever the database says
            done = None
        kept = (f"{done} of {len(rows)} pools are read and kept" if done is not None
                else "the pools read so far are kept")
        print(f"\nsample: stopped; {kept}. Run `python3 run_longtail.py serve --dir {a.dir}` to see them, or the "
              "same command again to continue with the rest.")
        return 130
    print(report.write(analyze.summary(con), os.path.join(a.dir, "site")))
    print("CoinGecko calls:", gk.calls, "| RPC calls:", rpc.calls if rpc else 0)
    print(f"next: python3 run_longtail.py serve --dir {a.dir}")
    con.close()
    return 0


def _serve(a):
    """The three tracker pages from <dir>/survival.db; opens no connection and builds no client itself."""
    from longtail import serve
    db = os.path.join(a.dir, "survival.db")
    if not os.path.exists(db):
        print(f"no sample database at {db} yet (run: python3 run_longtail.py sample); the pages will be empty")
    serve.serve(port=a.port, db=db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
