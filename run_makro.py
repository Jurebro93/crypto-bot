"""Macro situation collection (makrosit/collect.py) for the public page /macro-situation (ui/makrosit.py).

    python3 run_makro.py tick              # the due sources (the scheduler runs this every hour, light)
    python3 run_makro.py all               # every source now (manual check)
    python3 run_makro.py all --only okx    # one source now
    python3 run_makro.py status            # last reading and error per source
    python3 run_makro.py ws                # Binance + Bybit liquidation websockets (long-running; run_sched starts it)
    python3 run_makro.py vijesti-proba     # does GDELT answer from here: 4 requests, 3 minutes, stores nothing
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from makrosit import collect  # noqa: E402

if __name__ == "__main__":
    if sys.argv[1:2] == ["ws"]:
        from makrosit import wsliq  # noqa: E402
        wsliq.main()
    elif sys.argv[1:2] == ["vijesti-proba"]:
        from makrosit import vijesti  # noqa: E402
        vijesti.proba(log=lambda s: print(s, flush=True))
    else:
        collect.main()
