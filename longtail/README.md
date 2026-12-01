# Graduation Survival Tracker

**Question:** what happens to pump.fun tokens after they graduate to PumpSwap? How many are still alive after 1 hour,
6 hours, 1 day, 3 days and 1 week? Does it matter how concentrated the top holders were at graduation, or whether
the mint or freeze authority was still set?

Built for the CoinGecko x Superteam **Long Tail** hackathon (track: Analytics, Data & Media), as a new, separate
module of MemeSonar. Everything in `longtail/`, `run_longtail.py` and `tests/test_longtail_offline.py` was written
from 1 December 2026; nothing else in this repository is part of the submission.

## How it works

1. **Discover** (CoinGecko onchain): new Solana pools on the `pumpswap` DEX whose base mint ends in `pump`, quoted in
   SOL, seeded with at least $5k of liquidity (real graduations; dust pools are skipped). With an API key this is
   `/onchain/pools/megafilter?dexes=pumpswap&sort=pool_created_at_desc`; without one, the public `/new_pools`.
2. **Onchain check** (Solana RPC, read-only): `getAccountInfo` on the mint (mint and freeze authority still set?)
   and `getTokenLargestAccounts` (share in the pool vault and in the next 10 accounts). When the RPC refuses,
   CoinGecko's `/top_holders` fills the holder shares.
3. **Re-read** (CoinGecko `/pools/multi`, 30 pools per call): every 10 min in the first 6 h, hourly to 48 h, then
   every 6 h until day 7.
4. **Path** (CoinGecko hourly OHLCV): once a pool is 7 days old its full hourly path is stored (one call per pool).
   With a key, `backfill` loads a past window from megafilter (it keeps dead pools, so there is no survivorship bias)
   and measures a complete 7-day cohort immediately.
5. **Survival**: one death rule for everything. A pool is dead from the first moment its price is at or below 10 %
   of the graduation price, or (after day one) less than $500 traded in 24 h, or it is gone. Kaplan-Meier estimates
   at 1 h, 6 h, 24 h, 72 h and 168 h, split by top-10 holder share, graduation FDV and authority flags, plus median
   peak multiple and the share that ever reached 2x.

## Run it

Python 3.10+, no packages beyond the standard library.

```
export COINGECKO_API_KEY=...        # optional; without it the public GeckoTerminal API is used (slower)
export SOLANA_RPC_URL=...           # optional; default is public mainnet-beta
python3 run_longtail.py backfill --from 336 --to 168   # key needed: graduations 14 to 7 days ago, full paths
python3 run_longtail.py run         # live collector (discover, refresh, store paths)
python3 run_longtail.py report      # writes longtail_data/site/index.html and survival.json
python3 -m unittest tests.test_longtail_offline        # offline tests
```

Data lives in `longtail_data/survival.db` (or `$LONGTAIL_DIR`). Never commit keys: they are read from the environment.

## Limits

* Holder shares come from one moment (graduation, or the moment of backfill for past pools; the report says which).
* Hourly candles miss wicks inside the hour; the 10 % rule uses closes.
* This measures; it does not trade and it is not financial advice.
