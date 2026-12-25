"""Technical indicators of the followed tokens (25.12.2026.): which way the price has been going, from finished candles.

    technical.py  SMA 9/21 and 20/50, RSI(14) and its divergences of a series of closes (talipp), and features(): these
                  and the order flow as one flat dict for a score
    candles.py    finished closes of a token out of midcap.db: only what is already collected, holes are never filled
    store.py      hype.db table ta_signals (one row a token an hour, never rewritten or deleted) and collect(), the
                  hourly pass called by veliki/midcap.run_pass

No new request or cost. Without talipp there are no signals and nothing else changes. Nothing that buys or sells reads
this yet."""
