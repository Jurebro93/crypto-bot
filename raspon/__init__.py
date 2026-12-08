"""raspon/: the ONE calculation of an established range (revizija 7.12.2026., prijedlog 5; vlasnik: "Jednom kad se
uspostavi range da se može tradati. To može biti jedan od bitnih podataka.").

A measured datum with its honest track record, not a trading rule: the audit's test of buying near the low of a
range lost money after cost under every reading of the definition, so whatever shows this datum must also show how
often the low broke. Nothing that trades (demo, istraživač, the shadow book, real money) reads this package.

    jezgra.py    the definition (the referee's "latched" range) and the state machine; pure
    svijece.py   the input: 4-hour candles from midcap.db's hourly candles and price snapshots, the pool-side guard
    store.py     raspon.db: svijece, epizode, stanje (all additive, nothing is deleted)
    posao.py     the job: python3 raspon/posao.py prolaz | status
    citaj.py     the read API for pages and tools (also re-exported here)
    recenice.py  two plain sentences per token, hr and en
    config.json  every parameter, in one place; internal, never in user-visible text

The older range calculations stay as they are (each has its own readers): rangedca/detect.py (range_dca demo,
zonewatch, the market-calls card), veliki/rule.py zone_of (the 7-day rule), veliki/intra.py zone (the daily rule,
istraživač, the shadow book), oscilator/, tokenstranice/podaci.py range_of + veliki/metrics.py (the public 30-day
range and bounces). Whether any of them reads this one later is the owner's decision.
"""
from raspon.citaj import pokrivenost, povijest, u_rasponu_sada, ucinak, za_token   # noqa: F401
