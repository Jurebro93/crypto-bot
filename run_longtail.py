"""Long Tail survival tracker CLI (see longtail/README.md).

  python3 run_longtail.py discover          # one pass: new PumpSwap graduations
  python3 run_longtail.py refresh           # re-read pools that are due
  python3 run_longtail.py backfill --from 336 --to 168   # Pro key: a past cohort, measured at once
  python3 run_longtail.py run               # collector loop (survival only)
  python3 run_longtail.py jobs              # everything: live + deep + wallets + nightly history, with budget
  python3 run_longtail.py report            # longtail_data/site/index.html + survival.json
"""
import argparse
import os

from longtail import analyze, collect, report, store
from longtail.gecko import Gecko
from longtail.solana import Rpc


def main():
    try:   # 2.12.: errors go to Sentry like every long-running job (ops/sentry.py; a no-op without SENTRY_DSN)
        from ops import sentry
        sentry.init("longtail")
    except Exception as e:  # noqa: BLE001
        print(f"sentry: {type(e).__name__}: {e}", flush=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["discover", "refresh", "finalize", "backfill", "run", "jobs", "report"])
    ap.add_argument("--from", dest="hmax", type=int, default=336, help="backfill: hours ago, oldest")
    ap.add_argument("--to", dest="hmin", type=int, default=168, help="backfill: hours ago, newest")
    ap.add_argument("--pages", type=int, default=10)
    ap.add_argument("--no-rpc", action="store_true")
    a = ap.parse_args()
    gk = Gecko()
    rpc = None if a.no_rpc else Rpc()
    con = store.connect()
    if a.cmd == "discover":
        print("new graduations:", collect.discover(con, gk, rpc))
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


if __name__ == "__main__":
    main()
