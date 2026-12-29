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

Python 3.10+, no packages beyond the standard library. Without a key, see the tracker pages on your machine:

```
python3 run_longtail.py sample      # loads longtail/sample_pools.tsv from the public API into longtail_sample/
python3 run_longtail.py serve       # the tracker pages on http://127.0.0.1:8765/graduation-survival
```

`sample` stops with a one-line message when the list is not in your copy; `sample --fetch-list` then downloads it
from the live site first (/graduation-survival/sample.tsv, one keyless request). The root `README.md` ("Run it from a
clean copy") has the details. The settings are listed, without values, in the root `.env.example`: copy it to `.env`, fill
in only what you have and load it with `set -a; . ./.env; set +a`, or export them yourself:

```
export LONGTAIL_CG_KEY=...          # optional; key of a paid CoinGecko on-chain plan; without it the public
                                    # GeckoTerminal API is used (slower)
export SOLANA_RPC_URL=...           # optional; default is public mainnet-beta
python3 run_longtail.py backfill --from 336 --to 168   # key needed: graduations 14 to 7 days ago, full paths
python3 run_longtail.py run         # live collector (discover, refresh, store paths)
python3 run_longtail.py report      # writes longtail_data/site/index.html and survival.json
python3 -m unittest discover -s tests -p "test_longtail*_offline.py"   # offline tests
```

Data lives in `longtail_data/survival.db` (or `$LONGTAIL_DIR`). Never commit keys: they are read from the environment.

## Limits

* Holder shares come from one moment (graduation, or the moment of backfill for past pools; the report says which).
* Hourly candles miss wicks inside the hour; the 10 % rule uses closes.
* This measures; it does not trade and it is not financial advice.

## Full collection (`run_longtail.py jobs`)

One loop with a call budget (`longtail/jobs.py`), used to spend the hackathon's Analyst key on as much data as it
allows (500k calls to 31 Dec). Since 8 December some of the reads listed here are off by default (1-second candles,
holder counts, trending pools, top-trader PnL, the stored trades behind the sniper summary): see "8 December: collect
only what the pages read" at the end.

* **live, all day:** graduations of pump.fun (PumpSwap, every minute), letsbonk (Raydium, `bonk` mints) and bags
  (Meteora DAMM v2, `BAGS` mints) every 5 min; re-reads; 7-day hourly paths; per pool we saw being born: the first
  30 minutes of trades (snipers: buyers, top-5 share, early buyers who sold within 30 min), 1-second candles of the
  first 15 minutes, minute candles of the first 6 hours, holder counts at graduation / +1 h / +24 h; trending pools
  every 10 minutes.
* **history, 01-06 CET:** graduations of every launchpad, hour by hour backwards in time, each with its 7-day hourly
  path; at most `LONGTAIL_HIST_NIGHT` (25k) calls a night. On 8 Dec 2026 the data reached back to 15 Sep 2025 (the
  page's data window shows how far they reach now); older months are filled night by night, towards
  `LONGTAIL_HIST_SINCE` (default 2025-03-15, PumpSwap's start).
  A launchpad with no graduation for `LONGTAIL_HIST_EMPTY_DAYS` (7) days in a row is finished; when all are, the step
  returns at once and logs once a night.
* **deep history, all day:** for past graduations, newest first, what live pools get (see below).
* **wallets, all day (MemeSonar only):** CoinGecko `top_traders` PnL for graduations that reached 1.5x, MemeSonar's
  midcap and veliki list tokens (every 3 days), 24 h movers over +50 % and midcap pumps, plus the trades around each
  pump, written into MemeSonar's wallet database with the label `cg_hackathon` (`i2_src`, `i2_cg_pnl`, `i2_cg_tok`,
  `i2_cg_wallet`). Off when that database is not there.
* paced to spend the key by `LONGTAIL_SPEND_BY` (2026-12-25) and stop at `LONGTAIL_STOP_AT` (499k) calls used this
  month (or when `/key` says fewer than `LONGTAIL_RESERVE`, 1,000, remain), read from `/key` every hour.

Key: `LONGTAIL_CG_KEY` until the date in `longtail/config.json` (`own_key`), 31 December 2026.

## After 31 December 2026: MemeSonar's own key

From that date, or earlier when the key above is removed or CoinGecko refuses it, the live site collects with MemeSonar's
own, five times smaller plan (`longtail/kljuc.py` chooses, `longtail/vlastiti.py` collects):

* at most about 1,000 calls a day (a third of the day's budget when that is less, as at the end of a month: so the
  first key stays in place until its last day), taken one by one from the day budget all MemeSonar jobs share: the
  live jobs first, then the tracker, then all other jobs, and what one of them does not use goes to the next the same
  day. No room means the read waits, it never moves to the public API;
* every pump.fun graduation is listed from Solana (`longtail/lanac.py`), dead ones included, and a gap after a restart is
  read back;
* prices come 30 pools a call, less often as a token gets older; minute candles of the first 6 hours for as many
  as fit in the day (those without a graduation price first, then by the hash); the hourly
  7-day path for a random part (a hash of the pool address, never the result); day candles after the first week;
* a graduation is decided by what the migration put into the pool, never by today's liquidity; one that fell before its
  first reading gets its graduation price from the minute candles;
* the trades around midcap pumps for the wallet research no longer come from CoinGecko: they are read from Solana
  (`insajderi/chain.py`);
* creators and first buyers (`longtail/prvi.py`) come from the public Solana node;
* stopped: older history, the coverage check, holder counts, the full trades of the first 30 minutes, new letsbonk and
  bags graduations.

### A random sample instead of every graduation (`own_key.uzorak`, off: 1.0)

With `uzorak` 0.10 in `longtail/config.json` the tracker still counts every pump.fun graduation, but follows the price of
about one in ten, so a quarter of the calls is enough:

* who is in is decided by a hash of the pool address when Solana's list shows the graduation (`vlastiti.rank`), before
  anyone knows how the token will do, and never again. One outside gets the state `izvan` in `own_new` and is never asked
  for; the graduations from before that day are read to the end of their week, all of them;
* from that day on a percentage is that of the sample, with its count. The pages, `data.json` (key `sample`: the periods
  with their part, how many counted and followed), the line beside the CSV, the sample list, the data package and the
  weekly text say so. "Found per day", the coverage and the number of a wallet's launches still count every graduation,
  because the list and the creators are free; first buyers are read for the followed ones only, and the texts say that too;
* a followed one counts from its graduation, not from the age of our first look (`entry_h` 0, as for the pools of a
  complete on-chain day): the list it was drawn from is whole, so nobody is missing for having died before we looked;
* every change of `uzorak` is kept in the database (kv `own:uzorak`), and it counts from the moment it is written down.
  Whoever tells a day, a week or a record asks for that time only (`lt2.uzorak`): the day of the change is told as it was,
  and back at 1.0 the pages say from when to when it was a sample;
* the token check knows from the list that such a token graduated and when, reads its price from the public API and never
  with the paid key, and says that the tracker does not follow it;
* how sure a percentage is, with 450 graduations a day and so about 45 followed (95 of 100 times within): a month (about
  1,350) 2.6 points either way for one hour, 2.0 for one day, 0.9 for seven days; a week (about 315) 5.5, 4.2 and 1.8;
* the order: first `uzorak`, and only eight days later the smaller budget, in the last hour before 00:00 UTC.
  `event_calendar/http.py` (CG_TRACKER) holds the order with its reason and refuses a budget that is too small for the part
  that is followed;
* the smaller budget is 250 calls a day, 96 of them kept for the readings. Measured on two made-up markets with a full past
  before the change, for 14 days: every first price found, 6 of 7 first looks within three minutes, the shares after 6
  hours and after a day within 0.4 points of the right ones (after one hour 1 to 4 too high while a token is younger than
  a week, about as today), every planned 7-day path read. On 200 a fifth of those paths falls behind in two weeks; 300
  changes no share;
* the hourly paths of the full days before the sample are read with what is left, for weeks (the tracker's hourly log line
  says how many wait). The hash decides which come first, so what is not read makes the charts of those days thinner, not
  wrong.

## What's new since 1 Dec

Everything below was added for the hackathon on top of the collector (all of it from 1 December 2026 on):

* **Public page `/graduation-survival`** (Croatian: `/hr/prezivljavanje-nakon-bondanja`), part of the MemeSonar site
  (`ui/longtailpub.py`): Kaplan-Meier survival curves of pump.fun, letsbonk and bags graduations (inline SVG, no chart
  library) with sample sizes and the graduation dates, survival at 1 h / 6 h / 24 h / 3 d / 7 d with the number of
  tokens still followed, "half are dead after", median age at death, share that ever reached 2x, survival by FDV at
  graduation, the sniper split (top-5 buyer concentration and early buyers who sold within 30 min, shown once each
  group has 20+ tokens), a live table of the newest graduations (alive / dead at, age, FDV at graduation and now, peak)
  and a method box. It uses the same death rule and Kaplan-Meier code as `longtail/analyze.py`, reads the database
  read-only in one ordered pass, and keeps the result in memory for 10 minutes.
* **Judges' card `/graduation-survival/api-usage`**: every CoinGecko on-chain API call the tracker made, per job
  (live, history, wallet research, plan check) and per day, the month's totals next to the plan's monthly credit from
  the last `/key` reading, the endpoints each job calls and what the data is used for. No key, header or path is
  stored with the counts or shown.
* Linked from the site menu (Tools) and from the MemeSonar app's token page. For now both pages are `noindex`, not in
  the sitemap and not opened in robots.txt.
* Tests: `tests/test_longtailui_offline.py` (synthetic database: same numbers as `analyze.summary`, pages with data,
  without a database and with an empty one, noindex, not in the sitemap, no key leakage).

### 7 December: spend the whole key by 25 December

* **Spend plan.** Each UTC day gets a target: (499,000 − calls used this month at the start of the day) / days left to
  25 Dec inclusive; after 25 Dec whatever is left, then stop. On 7 Dec that is about 22,300 calls a day. Live
  collection is served first (~7k a day, never limited); history runs at night with at most what is left after live and
  a 4k floor for the rest (`LONGTAIL_REST_MIN`); deep history and wallet research share the rest about 75 / 25, and the
  part one of them cannot use goes to the other. Their allowance is spread over the day (no morning burst). A day that
  ends under target raises the next days' targets by itself. Requests are spaced 0.15 s (~400/min, under the plan's
  500), deep history and wallets run in batches of 40 calls with a pause, and the process runs niced. Each day's target
  is stored (`pace:target:<day>`) and drawn on the API usage page next to the actual calls.
* **History heading back towards March 2025** (was 1 Sep 2026; on 8 Dec the data reached 15 Sep 2025, older months
  follow night by night), with absolute progress per launchpad (the days between two nights
  no longer re-walk or skip hours), a launchpad that did not exist yet finished after a week of empty hours, and the
  empty-history busy loop fixed (it used to log "hist <dex>: ... h back" dozens of times a second once it was done).
* **Deep history** (`deep_hist` in the call counter, `jobs.deep_hist_step`): for every historical graduation without
  them, newest first: minute candles of the first 6 h (1 call, `before_timestamp`), second candles of the first 15 min
  (1 call), holders at graduation / +1 h / +24 h (`holders_chart?days=max`, 1 call) and, for pools under ~30 days
  only, every trade of the first 30 minutes (snipers: buyers, top-5 buyer share, early buyers who sold within 30 min;
  1 to 15 pages). Limit found: `/trades` has no time window, only the newest trades within a trading period of at most
  30 days, so older graduations can get candles and holders but no sniper read. When CoinGecko stops keeping a
  resolution for old pools, a run of 50 empty answers sets an age limit for that read (no calls wasted on it after).
  About 3 calls per graduation older than 30 days, 4 to 8 for younger ones, plus the hourly path from the history job.
* **Wallets, wider:** candidates as above, and a per-wallet aggregate across tokens rebuilt every 6 h without any call
  (`i2_cg_wallet`: tokens, winners it was early in, realized PnL sum, median hold from its own trades, how often it
  bought before the pump and sold into it). MemeSonar reads it with `longtail.wallets.top_wallets()`. Wallet addresses
  are never shown on a public page.
* **Public page:** a totals box (graduations tracked, launchpads, months covered, API calls used), survival by
  graduation month and launchpad over the whole history (two small inline-SVG charts, 24 h and 7 d, plus a month table
  with n), and "First 30 minutes": survival by top-5 buyer share and by early-sell share in three groups each, every
  group with its n and shown from 20 tokens. **API usage page:** the daily target line, a target column, how the credit
  is paced, and what deep history and wallet research ask for and why. Indexing unchanged (noindex, not in the sitemap).
* **Token page card "Graduation" / "Bondanje"** (`ui/tokenstranica.graduation_html`) for any token in `survival.db`:
  graduation date, launchpad and FDV, the top-5 first-buyer share against all measured graduations, and how tokens with a
  similar start fared, with a link to the tracker. Read-only, cached 10 minutes.
* Tests: `tests/test_longtail_offline.py` (spin fix, launchpad finished on empty history, pacing, deep history picks only
  missing pools, age guard, wallet aggregate, candidates) and `tests/test_longtailui_offline.py` (new sections with and
  without data, target line, token card present / absent).

### 8 December: collect only what the pages read

The data disk was filling (`longtail_data/` grew by 807 MB in under ten hours on 7 Dec). Owner's decision: keep
collecting what a page reads, stop filling the tables nothing reads, keep everything collected so far.
`longtail/config.json` has one switch per writer under `"collect"` (`false` or missing: not collected; `true`:
collected again); `longtail/paused.py` holds the list and the bookkeeping.

| switch | no longer filled | what it was |
| --- | --- | --- |
| `seconds` | `seconds` | 1 call per graduation (1-second candles of the first 15 minutes) |
| `holders` | `holders` | 1 call per graduation (holder counts) |
| `trending` | `trending` | 2 calls every 10 minutes |
| `early_trades` | `early_trades` | no call of its own: every trade of the first 30 minutes, kept next to the sniper summary. It was almost all of the database's growth |
| `top_traders` | `i2_cg_pnl`, `i2_cg_tok`, `i2_cg_wallet` (MemeSonar's wallet database) | 1 call per candidate token and the 6-hourly aggregate |
| `liq` | `liq` | never collected (`deep.liq` has no caller); the switch keeps it so |

Collected exactly as before, because a page reads them: `pools`, `obs`, `candles`, `early` (minute candles of the
first 6 h), `snipers` (the summary is computed from the same trades, they are just not stored), the call counter, and
the trades around midcap pumps (`i2_trades` with their `i2_src` label).

* **Nothing is deleted.** The tables and every row collected so far stay and stay readable.
* **The calls not made are spent on nothing else.** The pacing would hand every unused call to another job by itself
  (an idle job's share goes to the other, and a day under target raises the next days' targets). So a read that is off
  is still walked in its old place and order, without the request: the pool or token is noted (`paused_seen`, so it is
  not due again) and one call is counted as not made for the job that would have paid (`paused_calls`: day, job,
  switch, n). `jobs.Budget` counts those like calls made, in the day's target, in each job's allowance and in the stop
  at `LONGTAIL_STOP_AT`. History, minute candles, sniper reads and pump trades get the allowance they had before, no
  more; the hourly pace line in the log says how many calls were not made on purpose.
* **Turning a switch back on** resumes the read from the next pass and also reads what was passed over, as far as the
  API still has it (the notes are ignored while a switch is on).
* The morning report says in one sentence what is paused and since when, and a paused table is never listed as stale;
  the hourly health line carries the same sentence.
* Tests: `tests/test_longtail_paused_offline.py`.

### 8 December: Graduation Survival 2 collection

The richer tracker needs five things the collector did not store: what happens after day 7, whether a pool was pulled
down within minutes, who launched the token, how complete our list of graduations is, and who sold right before a
rug. Six jobs collect exactly that, each counted under its own name in the call counter and each with a switch under
`"collect"` in `longtail/config.json` (`true`: runs; `false` or missing: idle, and its share of the calls goes back to
the others; nothing is counted as "not made").

| switch / job | fills | endpoint | calls |
| --- | --- | --- | --- |
| `crash` | `crash` (one row per pool: fell 80 % within 5 minutes in the first 6 h and never got back to half, when, how deep, four stricter and looser variants) | the minute candles the collector already reads (`/pools/{pool}/ohlcv/minute`) | 0 extra for new pools (the same call fills `early` and `crash`); 1 per older graduation that only has the `early` summary, once, newest first |
| `life` | `daily` (day candles), `life` (status and the next read per pool) | `/pools/{pool}/ohlcv/day` | 1 per graduation alive at the end of its 7-day path (up to 3 when the first candle is later than the pool's first day); alive pools are read again after their 30 / 60 / 90-day point, at most weekly, never after day 92 |
| `creator` | `creators` (token, source `curve` or `gt`, creator, is it a program address), `wallet_kind` (owner program, executable) | Solana RPC `getMultipleAccounts`: the pump.fun curve account (33 bytes from byte 48), then the creator's own account for creators with 2 or more graduations and for wallets that sold right before 2 or more rugs; the GT pass: `/networks/solana/tokens/{mint}/info` (`developer_address`) | curve pass and wallet check: no CoinGecko call, 1 RPC call per 100 tokens, at most 10 a pass, new graduations every 10 minutes. GT pass: 1 CoinGecko call per graduation token, once (about 11.4k for the graduations stored on 8 Dec), then about 220 a day for the new ones, counted as `creator` inside the slot |
| `capture` | `capture` (per creation hour and DEX: ours, listed now, ours still listed, listed but not ours, ours alive at 7 days, of those still listed) | `/pools/megafilter` for the hours since 1 Dec 2026 that the live collector watched | at least 2 per hour and DEX (a page and the empty page that ends it); each hour once when it is a day old, again after 7 and after 30 days |
| `cohort` | another module's tables (`longtail/kohorta.py`, the on-chain sample of older days) | that module's own | counted as `cohort`; skipped when the module is not there |
| `dumpers` | nothing yet | | off, not built |
| `sellers` | `crash_sellers` (per rug: the 10 wallets that sold the most in the 5 minutes before the crash minute and in that minute, each at least $50; per token: every sell of its own creator in the first 30 minutes), `seller_stats` (per wallet: tokens it sold at least $50 of in the first 30 minutes, rugs among them where it sold at least $50 in that window, the dollars, the creation range) | none: the trades of the first 30 minutes that are already stored (`early_trades`) | 0 CoinGecko calls; 01-06 CET only, at most one pass a night, none when nothing changed |

* **Budget.** `LONGTAIL_STOP_AT` and `LONGTAIL_RESERVE` are unchanged and stop these jobs like every other. In the
  day's plan they are one slot, `lt2`, served before history and before deep history / wallets: until the backfill
  is done (kv `lt2:backfill_done`) `min(LONGTAIL_LT2_DAY (30,000), target - live - other - LONGTAIL_REST_MIN)` calls a
  UTC day, used back to back at any hour; after it `LONGTAIL_LT2_DAILY` (1,500) a day, spread over the day. What
  history or deep history spent earlier that day is not taken off the slot, so a backfill day can end above its
  target; the next targets are computed from what is left of the month. The slot is held back from the other jobs only
  while these jobs are reading: after 15 minutes without a read (nothing due, or a job that keeps failing) history and
  deep history get their usual share again. The hourly pace line shows `lt2 N left now`.
* **Order in a pass,** after the live steps: creator (RPC), capture, life, crash, cohort, creator (GT); each takes at
  most 40 calls.
  A pass that already took 20 s starts no further step and the next pass goes on with the job that was cut, so live
  discovery keeps its minute. A step that fails logs one line and waits 10 minutes; the loop goes on. `capture` takes
  at most `LONGTAIL_LT2_CAPTURE_DAY` (1,500) calls a UTC day, so a busy DEX cannot use up the slot. It starts no read
  in the last 5 minutes of a clock hour: CoinGecko counts the "hours ago" window from the moment a request arrives, so
  a read that close to a whole hour could leave out the pools of the hour's first seconds; what is due waits those
  minutes. With every one of these jobs switched off, `lt2:backfill_done` is neither written nor logged.
* **Nothing is asked forever.** Every pool, hour and token has a status row: a pool without minute candles gets a
  `crash` row with `n_min` 0, a day-candle read that fails three times stays `error`, a capture read that fails three
  times is given up, a token without a curve account gets an empty creator, and so does a token CoinGecko does not
  know (404), whose address it refuses (400 / 422) or whose read failed three times (a token whose read failed
  waits an hour while the tokens after it are read, so one bad token never holds up the GT pass).
* **The Solana node** for the creator job is the public one, or the one in `LONGTAIL_CHECK_RPC_URL`. It is given to
  the client explicitly: the node in `SOLANA_RPC_URL` is never used here.
* **The GT creator pass** asks CoinGecko who launched each graduation the curve cannot answer for first: pump.fun
  tokens whose curve creator is a program address or empty (or that have no pump.fun suffix), then letsbonk, then
  bags, then the rest, newest first inside each group. It has its own wait and is switched with `creator`. The answer
  is expected to carry `developer_address` (null is stored as an empty creator). If an answer lacks the field
  entirely, the pass stops for good: kv `creator:gt_stopped` is set, one line is logged, nothing is written for that
  token, `run_longtail.py lt2 creators` says so, and the curve pass still gives the pump.fun creators. Setting that kv
  value to `0` starts the pass again. A creator found this way with 2 or more graduations gets the wallet check on the
  next RPC pass.
* **The sellers pass** (`longtail/sellers.py`) reads only the database. Only graduations whose stored trades reach
  back to the creation (the sniper read was complete) take part, and a token counts for a wallet only where its
  window is observable: the rug flag was read from candles and says no rug, or a rug in minute 29 or earlier (the
  window then lies inside the stored 30 minutes). It runs in slices of about 2 s inside the loop at night, reads
  `early_trades` in rowid ranges (the read lock is held for one query at a time, so the collector commits in between;
  no index is added to that table), keeps the per-wallet sums in a private temporary file instead of memory, and
  rewrites its rows with INSERT OR REPLACE (nothing is deleted). kv `sellers:sig` notes what the data looked like,
  `sellers:night` the night of the last pass and `sellers:last` its counts. A pass that the end of the night cuts
  starts again the next night. Wallets that sold right before two or more rugs get the wallet check of the creator
  job (Solana RPC, a few calls).
* **One step by hand** (counted like in the loop, stops at the same limits):
  `python3 run_longtail.py lt2 <life|crash|creators|capture|sellers|cohort> [--limit N]`; `creators` runs the RPC
  step and then the GT step (`--limit` for each); `sellers` runs the whole pass at once (no CoinGecko call) and says
  so when it is not night.
* `"lt2_in_collector": true` at the top of `longtail/config.json` lets the collector write the page's numbers once an
  hour, when that module has the function for it. Off as shipped.
* **Counts for the owner:** `python3 -m longtail.provjera [--db PATH] [--json]` (read-only, mode=ro, no network call,
  no address in the output) ends with a "Graduation Survival 2 collection" part: the rows of every new table (and of
  the cohort module's `chain_cohort` / `capture_days` when they exist), life status counts, crash rows (read from
  candles, without minutes, no rug, rugs, rugs by minute 29), creators by source with the PDA count and the creators
  with 2 or more graduations, whether the GT pass is stopped, wallet owners (System Program, no account, other,
  invalid), `crash_sellers` pools and rows per window, `seller_stats` wallets, capture hours, the last sellers pass,
  the backfill flag and today's calls per job. A statement that runs longer than 20 s shows `-` instead of a number.
* Tests: `tests/test_lt2_crash_offline.py`, `tests/test_lt2_collect_offline.py`, `tests/test_longtail_provjera_offline.py`.

### 9 December: the hackathon analysis (what the data says, linked together)

The judges' pages used to list numbers ("only 18 % of tokens survive 24 h") without concluding anything.
`longtail/hkanaliza.py` links what MemeSonar already collects and measures concrete, historical conclusions; the
pages read its cache (`hkanaliza.json` next to `survival.db`, also served as `/hackathon/analysis.json`).

* **Population:** every graduation of the tracker, with the tracker's own death rule (`longtail/lt2.fates`).
* **Entries:** moments anyone could have used: a fixed age after bonding (1, 2, 6, 24 h), the first hourly close at a
  market-cap level (100k, 250k, 500k, 1M $), and a recommendation the tool recorded at the time (proposals, demo
  entries; never one decided afterwards).
* **Outcomes:** 2x before halving (hourly closes, first week), alive 24 h after the entry and alive 7 days after
  bonding (the tracker's rule), the move from the entry to the top and the price 24 h and 7 days after the entry.
  Outcomes count only for graduations whose first week is over, so the newest days do not hold only their early
  deaths.
* **Point in time:** every condition uses only what has a timestamp before the entry: influencer calls (kol.db, only
  those read live from accounts we already followed: timelines, the stars' query, the live hook; calls found by
  searching X for a chosen token, such as a token that had already pumped, and the history of accounts found that way
  (the one-off backfill) are in the data because of how tokens did, so they never count), an influencer's record from
  such calls measured before the entry, buys of wallets while they were tracked (their latest score before the buy was
  tier S / A / B and at most 3 days old; wallets.db), first buyers' records from tokens that had finished before the
  entry (first buyers only from early-trades reads that reached back to the graduation), the creator's earlier
  graduations and deaths known by then, steady hourly volume, free X mentions (hype.db; Telegram is out of every
  calculation since 19.11.), a paid DexScreener order paid before the entry (unknown when the orders were read before
  the entry and nothing was paid by then), holder growth (from 25 h after bonding: the holders chart can be a day
  coarse), sniper concentration, early selling, CoinGecko trending, liquidity at graduation. A condition that cannot be
  known for a token at its entry is "unknown" and the token is left out of that comparison (early trades, holders and
  trending are paused since 8 Dec unless switched on, so first buyers, holder growth and trending are unknown for later
  tokens).
* **Honest numbers:** one or two conditions on top of an entry, Wilson 95 % intervals, at least 30 tokens; a rule is
  found on the older months and must hold separately on the newest 30 days. The page says how many combinations were
  measured, how many looked different and how many held; the "what to do now" boxes use only rules that held.
* **Winners:** 5 to 8 tokens chosen by code (the largest move from a recorded recommendation or a held rule's entry to
  the top, both later prices known, different launch weeks), each with its timeline, the facts known at the entry,
  first buyers and their record at that moment, calls, mentions, paid orders, the creator's record, and one or two
  lookalikes that started the same way and died.
* **DexScreener (free):** `longtail/dexsnap.py` reads `/orders/v1/solana/<token>` once per graduation (past paid
  orders and boosts with their payment time), newest first, at most 20 requests a minute and 4 minutes a pass (five
  failures in a row end the pass), into its own `hkdex.db`; new graduations also get a snapshot of their profile,
  links and boosts 30 minutes and 2 hours after bonding (collected from 9 Dec 2026; links seen today are never used
  as a factor).
* **Schedule:** `run_sched.py` job `hkanaliza` every 10 minutes: the DexScreener step, then the analysis when its cache
  is missing or 3 hours old (not in the 01-06 CET night window). Light (no heavy lock), read-only on every database,
  nice 10. On a synthetic copy of production size (12,000 graduations, 1.6 million hourly candles, 1.4 million early
  trades, 200,000 calls, 1 million wallet trades, 1.1 million wallet score rows, 400,000 mentions) one analysis takes
  about 13-22 s and 150 MB.
* By hand: `python3 longtail/hkanaliza.py compute` prints the summary (read-only); `python3 longtail/hkanaliza.py job
  --force` runs the job once. Tests: `tests/test_hkanaliza_offline.py`.
* Not financial advice: every number is a historical measurement with its n.
