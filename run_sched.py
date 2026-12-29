"""One small scheduler for the loops that work only now and then (learning, exits, market volume, spend, correlations).

Before, each of them was its own Python process sleeping 24/7: ~18 MB each just to exist, and after its first
daily fit a process kept the fit's memory for good (Python does not hand it back). Here every run is a short
process that ends and gives its memory back; this process only keeps the clock. Same commands, same times:

  exits_rb run_exits.py rollback every exits/config.json rollback_every_h hours: a losing exit profile goes back fast
  market  run_market.py collect every MARKET_EVERY_MIN minutes (default 60); light (no heavy lock, 9.11.);
                                then the names and icons of tokens for the app (imenik/, 25.12.)
  usage   run_usage.py tick     every USAGE_EVERY_MIN minutes (default 15); light (no heavy lock, 9.11.)
  makrosit run_makro.py tick    every MAKRO_SIT_EVERY_MIN minutes (default 60): macro situation sources; light
  makrosit_ws run_makro.py ws   always on (restarted when it exits): Binance / Bybit liquidation websockets; light
  makrosit_tok run_makro.py tok always on (restarted when it exits): who starts the trades, hourly sums; light
  trziste run_market.py trziste every TRZISTE_EVERY_MIN minutes (default 360): market timeline vs tokens, analysis only
  web     run_web.py daily      once a day at 02:00 Zagreb time (WEB_DAILY_HOUR): public tables fresh + site log row; light
  events  run_events.py tick    every EVENTS_EVERY_MIN minutes (default 5): events.db sync, feed health, stale requests; light
  evreport run_events.py ev     once a day at 23:30 Zagreb: the EV report per feature phase (events/evreport.py); light
  trosak  run_usage.py dnevno   once a day at 23:59 UTC: one cost line per source + usage.db daily_cost; light
  kriticar run_critic.py trades every KRITICAR_EVERY_MIN minutes (default 5): open-trade critic, a call only on a change
  kriticar_dan run_critic.py daily  at the first check after a start when today (Zagreb) has none, then daily at
                                KRITICAR_DAILY_HOUR:40 (default 06:40, before the 07:00 morning e-mail); light
  kriticar_dubinski run_critic.py deep --auto  every 10 min a look: the deep session when due (critic/deep.py); light
  tocnost run_tocnost.py noc     once a day at 03:00 Zagreb (TOCNOST_HOUR): accuracy of every shown score, heavy lock
  tokenstranice run_tokenstranice.py sat  every TOKENSTRANICE_EVERY_MIN (60): the token pages + AI opinions; light
  osobe   run_osobe.py noc      once a Zagreb night at 03:20: wallets grouped into persons (osobe/); heavy lock, no API
  helius  run_longtail.py helius every LONGTAIL_HELIUS_EVERY_MIN (20) inside 01-06 Zagreb: first buyers, then the first
                                30 minutes of a sample, from Helius (longtail/firstbuyers.py, its own caps); light
  dubina  kvaliteta/dubina.py prolaz  once a day at 00:40 Zagreb: the deep set's daily note and weekly decision; light
  prihodi prihodi/posao.py prolaz    once a day at 09:10 Zagreb (first right after a start): income of projects; light;
                                only while prihodi/config.json is on (off as shipped)
  projekti projekti/posao.py prolaz  once a day at 09:25 Zagreb (first right after a start): companies that hold the 30
                                projects' tokens and their value, at most 31 CoinGecko calls; light
  projekti_serija projekti/posao.py serija  once a day at 06:20 Zagreb (first right after a start), again every 3 h only while
                                a coin is missing: the daily prices of the 30 projects and Bitcoin, 31 CoinGecko calls a day; light
  prognoza prognoza/posao.py prolaz  every 60 min a look: once the day's closing prices are in, the range of every project and
                                how often such ranges held; our own prices only, no network; light
  zapisnik zapisnik/posao.py prolaz  every 60 min a look: copies what other jobs have said about the market, with the moment it was
                                said and the moment it came in, and judges it when its day has come; no network; light
  ucenje  ucenje/posao.py prolaz     every 30 min a look: once an hour the open bets and the market's odds, once a day the hours that are over and what
                                each day was made of, on Mondays the links, the signs and the diary; one free interface, unseen; light
  top20   kvaliteta/top20.py prolaz  every 3 h a look: the 20 memecoins of the app; one CoinGecko call a day and about 30
                                once a week; light
  likvidacije likvidacije/posao.py prolaz  every 2 h a look, one pass a day from 08:00 Zagreb (a second only when Bitcoin moved 4 %): what
                                big accounts on X wrote about liquidations, about 2 cents a pass from the X budget; light
  silom   silom/posao.py prolaz      every 3 h a look, one day's files from 12:00 UTC on: bets the exchange closed by force; light;
                                only while silom/config.json is on (off as shipped) or the owner has the preview of the new look
  ocjena  kvaliteta/ocjena.py prolaz  once a day at 06:20 Zagreb (first right after a start): the quality score; light
  tkotrguje kvaliteta/tkotrguje.py prolaz  once a day at 06:40 Zagreb (first right after a start): who trades a token; light
  lanac   lanac/posao.py prolaz      once a day at 10:25 Zagreb (first right after a start, never 01-06): projects on the chain; light
  popis   run_holderi.py popis  every 60 min inside 01-06 Zagreb: the weekly holder count of the deep set from Helius
                                (holderi/popis.py, its own caps and switch); light
  paket   run_paket.py gradi    once a day at 01:20 Zagreb: starter of the graduation data set's build; does nothing
                                while PAKET_GRADI is off (the default); light, the build itself takes heavy lane a
  svjedodzba7 kol/tjedan.py job once a day at 02:30 Zagreb: what a token cost 7 days after an influencer's call, free
                                GeckoTerminal only, at most SVJEDODZBA_7D_NOC requests (default 0 = off), ends by 05:30; light
  tjedno  report/pregled.py job once a day at 04:30 Zagreb: the owner's weekly text, one closed week a night; light
  cekanje run_wallets.py cekanje --job  every 60 min inside 01-06 Zagreb a look: does waiting for a dip below his entry
                                pay (wallets/cekanje.py); nightly until complete, then weekly; takes heavy lane a itself
  rotacija research/rotacija_kitova.py job  every 30 min a look: what big holders' buys of smaller tokens did; once after a
                                deploy with a new version, then weekly 01-06 Zagreb; takes heavy lane a itself, under 10 min
  objave  objave/posao.py prolaz  once a day at 08:20 Zagreb (first right after a start): post drafts for the owner; light
  prijekupnje run_prijekupnje.py prolaz  every 6 h: "How this token started" of the coin pages from our own databases
                                (prijekupnje/, its own switch, at most 40 tokens and about 60 s a pass, never 01-06); light

8.12. (revizija 7.12.): learn, learn6, exits (refit), shadow, masovno, postai, corr, tokenstatus and kolfill are no longer
scheduled (retired microcap jobs, off with the owner's focus switch since 15.11.; RETIRED keeps their commands). The
four kriticar* jobs start a process only while the owner's switch openai_kritika is on (kriticar_off).

14.12. (val 2, raspored): dubina and popis are scheduled only when their file is in the tree (VAL2, val2_jobs): without
the file there is no thread and no process. popis starts no process while both its switches in holderi/config.json (the
count, publication) are off (popis_off).

21.12. (značajke): paket, svjedodzba7 and tjedno follow the same rule. 22.12.: so does prijekupnje, last in the list. Its
first pass on the server is its timed run: over 60 s in its log line means "ukljuceno": false in prijekupnje/config.json.
"""
import datetime as dt
import json
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))


def kriticar_off(cmd):
    """8.12. (revizija 7.12., raspored-2): True when cmd is a critic job (run_critic.py) and the owner's switch
    openai_kritika is not on. Each of the four critic jobs used to start a process that opened trade.db only to answer
    "isključen": 288 + 144 + 24 + 1 = 457 starts a day since the owner switched the critic off (27.11.). The switch is
    read here (read-only, cached a few seconds by trade/settings.flag) at every scheduled start, so turning it on
    brings the jobs back at their next time; the switch and its default are not changed. A switch that cannot be read
    counts as off (settings.flag: advice only, nothing waits for it)."""
    if len(cmd) < 2 or os.path.basename(str(cmd[1])) != "run_critic.py":
        return False
    from trade import settings
    return settings.flag("openai_kritika") != "live"


POPIS_CFG = os.path.join(ROOT, "holderi", "config.json")


def popis_off(cmd, path=None):
    """14.12. (val 2, raspored): True when cmd is the weekly holder count (run_holderi.py popis) and neither of its
    switches in holderi/config.json, "popis"."ukljuceno" (the count) and "popis"."objavi" (publication), is a JSON
    true (the job's own rule: only true turns one on). With both off no process is started, so the loop never only
    starts and exits (prijedlog 2, the same idea as kriticar_off). 21.12. (review): "objavi" counts too, because with
    the count off and publication on the job still copies the finished counts of its ledger to the page table (no
    network, no Helius call); read "ukljuceno" alone and those counts would never reach the page. The file is read at
    every scheduled start (one small read; normally 5 starts a night, 6 on the night the clocks go back, one more
    after each scheduler restart inside the window: `every` keeps no state, and the job's own night and weekly caps
    bound the spend, not this schedule). The switches and their defaults are not changed here. A file that cannot be
    read raises: run() keeps the old behaviour and the job decides."""
    if len(cmd) < 3 or os.path.basename(str(cmd[1])) != "run_holderi.py" or cmd[2] != "popis":
        return False
    with open(path or POPIS_CFG, encoding="utf-8") as f:
        cfg = json.load(f)
    p = cfg.get("popis") if isinstance(cfg, dict) else None
    return not (isinstance(p, dict) and (p.get("ukljuceno") is True or p.get("objavi") is True))


def run(name, args, light=False):
    from ops import heavy   # one heavy job at a time (2.11.: overlapping jobs ran the 512 MB server out of memory)
    cmd = [sys.executable, os.path.join(ROOT, args[0]), *args[1:]]
    try:   # 15.11. (owner switch fokus_midcap, ops/fokus.py): the microcap jobs (learn, shadow, masovno, postai, corr,
        from ops import fokus   # token status, kolfill, exits fit) do not start while it is on
        if fokus.skip_cmd(cmd):
            return 0
    except Exception:  # noqa: BLE001 - unreadable: the old behaviour
        pass
    try:   # 19.11. (vlasnik: influenceri i Telegram jednom u 5 dana, ops/drustveni.py): postai and kolfill run only
        from ops import drustveni   # inside the refresh window; outside it one line a day per job, nothing started
        if drustveni.skip_cmd(cmd):
            return 0
    except Exception:  # noqa: BLE001 - unreadable: the old behaviour
        pass
    try:   # 8.12. (revizija 7.12., raspored-2): the OpenAI critic's four jobs do not start while its switch is off
        if kriticar_off(cmd):
            return 0
    except Exception:  # noqa: BLE001 - unreadable: the old behaviour (the critic's own check decides)
        pass
    try:   # 14.12. (val 2, raspored): the weekly holder count does not start while both its switches are off
        if popis_off(cmd):
            return 0
    except Exception:  # noqa: BLE001 - unreadable: the old behaviour (the job's own check decides)
        pass
    # 7.11. 10:45: a "light" job waits on an API (masovno: 500 GeckoTerminal calls at 30/min = 17 min), uses little
    # memory and would otherwise hold the lock most of the time: the token status, shadow, collect and the learning
    # fit all queued behind it for 12+ min after every deploy. Light jobs run without the lock.
    code = (subprocess.run(cmd, cwd=ROOT) if light else heavy.run(cmd, cwd=ROOT)).returncode
    if code:
        print(f"{name}: izlaz {code}", file=sys.stderr, flush=True)
    return code


LIGHT_START_DELAY_S = float(os.environ.get("SCHED_LIGHT_DELAY_S", "180"))


def night_ok(night):
    """9.11. (Jure: heavy jobs after midnight only): a job marked night runs only inside ops/heavy.NIGHT (Zagreb)."""
    if not night:
        return True
    from ops import heavy
    return heavy.night_now()


def every(name, args, minutes, light=False, night=False):
    # 7.11. 16:13: a light job starts the moment the scheduler does, i.e. in the middle of start.sh's database
    # maintenance (WAL, pruning: 67 s with hype.db write-locked); the token status died on "database is locked".
    # Light jobs now wait LIGHT_START_DELAY_S first.
    if light:
        time.sleep(LIGHT_START_DELAY_S)
    while True:
        if night_ok(night):
            run(name, args, light=light)
            time.sleep(minutes * 60)
        else:
            time.sleep(300)   # outside the night window: look again in 5 min


STATE = os.path.join(os.environ.get("DATA_DIR") or ROOT, "sched_state.json")


def _last_day(name):
    try:
        with open(STATE) as f:
            return json.load(f).get(name)
    except (OSError, ValueError):
        return None


def _set_last_day(name, day):
    try:
        try:
            with open(STATE) as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {}
        state[name] = day
        with open(STATE + ".tmp", "w") as f:
            json.dump(state, f)
        os.replace(STATE + ".tmp", STATE)
    except OSError as e:
        print(f"{name}: stanje rasporeda nije spremljeno: {e}", file=sys.stderr, flush=True)


def daily(name, args, config, due=None):
    """After run_at_utc, once per UTC day. The day of the last run is kept on the disk (sched_state.json), so a
    restart does not run it again: before 1.11. every deploy (10+ a day) re-ran the daily learning, ~50 empty runs.
    due(): an extra reason to run now (at most once per process start), e.g. exit rules fitted under old mechanics."""
    last_day, forced = _last_day(name), False
    while True:
        try:
            with open(os.path.join(ROOT, config)) as f:
                hh, mm = map(int, json.load(f)["run_at_utc"].split(":"))
            now = dt.datetime.now(dt.timezone.utc)
            if not forced and due and due():
                forced = True
                print(f"{name}: pokrećem odmah ({due.__doc__ or 'potrebno'})", flush=True)
                run(name, args)
            elif (now.hour, now.minute) >= (hh, mm) and last_day != now.date().isoformat():
                run(name, args)
                last_day = now.date().isoformat()
                _set_last_day(name, last_day)
                if name == "learn":  # the daily fit also re-fits the weights: the 6-hourly one need not repeat it now
                    _set_last_day("learn6", time.time())
        except Exception as e:  # noqa: BLE001 - the scheduler must not die (start.sh restarts everything)
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(300)


def _env_hour(name, default):
    """An hour 0-23 from the environment; a typo falls back to the default instead of stopping this whole process
    (it holds the clock of every job above, not only the one the variable is for)."""
    try:
        h = int(os.environ.get(name, default))
        return h if 0 <= h <= 23 else default
    except ValueError:
        return default


WEB_TZ = "Europe/Zagreb"
WEB_HOUR = _env_hour("WEB_DAILY_HOUR", 2)
LOCAL_RETRY_S, LOCAL_TRIES = 1800, 3


def local_due(hour, last_day, now=None, tz=WEB_TZ, minute=0):
    """The local date (ISO) a once-a-day job is due for right now, or None: it is `hour`:00 or later in `tz` and the
    job has not run for that local date yet. Local time, not UTC (10.11., Jure: "zadatak u 2 po noći"): 02:00 in
    Zagreb is 01:00 UTC in winter and 00:00 UTC in summer. The night the clocks go back, 02:00 comes twice and the
    date keeps it to one run; the night they go forward there is no 02:00 and the job runs at 03:00."""
    from zoneinfo import ZoneInfo
    local = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo(tz))
    day = local.date().isoformat()
    return day if (local.hour, local.minute) >= (hour, minute) and last_day != day else None


def daily_local(name, args, hour, light=True, minute=0, retry_s=LOCAL_RETRY_S, max_tries=LOCAL_TRIES):
    """Once per Zagreb day, at `hour`:00 or at the first check after it (a restart in the morning catches up), the
    day kept on the disk like daily(). 10.11.: the web refresh (run_web.py daily) only re-reads our own databases for
    a few seconds, so it runs light: under the heavy lock it would queue behind the night's long jobs (KOL history,
    the fits) and "02:00" would mean 05:00. A failed run is tried again retry_s later, max_tries times a day at most, then
    the day is given up with one line."""
    if light:
        time.sleep(LIGHT_START_DELAY_S)   # not in the middle of start.sh's database maintenance (see every())
    last_day, tries, tries_day = _last_day(name), 0, None
    while True:
        wait = 300
        try:
            day = local_due(hour, last_day, minute=minute) if minute else local_due(hour, last_day)
            if day:
                if day != tries_day:   # failures count per day: two late failures must not cost the next night
                    tries, tries_day = 0, day
                ok = run(name, args, light=light) == 0
                tries = 0 if ok else tries + 1
                if ok or tries >= max_tries:
                    if not ok:
                        print(f"{name}: {max_tries} neuspjela pokušaja, sljedeći put sutra", file=sys.stderr, flush=True)
                    last_day, tries = day, 0
                    _set_last_day(name, day)
                else:
                    wait = retry_s
        except Exception as e:  # noqa: BLE001 - the scheduler must not die
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(wait)


def daily_local_first(name, args, hour, light=True, minute=0, *again):
    """15.11. (vlasnik: the critic's first review right after the deploy): daily_local, but the first check after a
    start runs the job at once when it has not run for today's Zagreb date (the day kept on the disk like daily());
    then the usual daily_local at hour:minute. again: its retry_s and max_tries."""
    if light:
        time.sleep(LIGHT_START_DELAY_S)
    try:
        day = local_due(0, _last_day(name))
        if day and run(name, args, light=light) == 0:
            _set_last_day(name, day)
    except Exception as e:  # noqa: BLE001 - the scheduler must not die
        print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    daily_local(name, args, hour, light, minute, *again)


def utc_due(hh, mm, last_day, now=None):
    """The UTC date a once-a-day job at hh:mm UTC is due for right now, or None (11.11.: the daily cost line)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    day = now.date().isoformat()
    return day if (now.hour, now.minute) >= (hh, mm) and last_day != day else None


def daily_utc(name, args, hh, mm):
    """Once per UTC day at hh:mm UTC (light), sleeping to the minute rather than polling every 5 min: the cost line
    has to come in the last minute before UTC midnight, when every daily counter of the bot resets."""
    time.sleep(LIGHT_START_DELAY_S)
    last_day = _last_day(name)
    while True:
        try:
            day = utc_due(hh, mm, last_day)
            if day:
                run(name, args, light=True)
                last_day = day
                _set_last_day(name, day)
            now = dt.datetime.now(dt.timezone.utc)
            target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target <= now:
                target += dt.timedelta(days=1)
            time.sleep(max(5.0, min(300.0, (target - now).total_seconds())))
        except Exception as e:  # noqa: BLE001 - the scheduler must not die
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            time.sleep(60)


def every_hours(name, args, config, key="every_h", night=False):
    """Every config `key` hours, the last run's time kept on the disk like daily(), so 10+ deploys a day do not
    re-run it each time. night (9.11.): due or not, it waits for the night window (ops/heavy.NIGHT)."""
    while True:
        try:
            with open(os.path.join(ROOT, config)) as f:
                hours = float(json.load(f).get(key) or 0)
            last = _last_day(name)
            if hours and night_ok(night) and (not isinstance(last, (int, float)) or time.time() - last >= hours * 3600):
                run(name, args)
                _set_last_day(name, time.time())
        except Exception as e:  # noqa: BLE001
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(300)


def forever(name, args, off_env=None):
    """5.12. (makrosit/wsliq.py): a long-running light job (a websocket listener), started after the light delay and
    restarted whenever it exits: after 30 s, doubling to 30 min while it keeps dying young; a run of 10 minutes or more
    resets the wait. off_env: an environment switch that keeps it off ("0")."""
    if off_env and os.environ.get(off_env, "1") == "0":
        print(f"{name}: isključeno ({off_env}=0)", flush=True)
        return
    time.sleep(LIGHT_START_DELAY_S)
    wait = 30.0
    while True:
        t0 = time.time()
        try:
            run(name, args, light=True)
        except Exception as e:  # noqa: BLE001 - the scheduler must not die
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        wait = 30.0 if time.time() - t0 >= 600 else min(1800.0, wait * 2)
        time.sleep(wait)


def exits_refit():
    """pravila izlaza naučena su pod starom mehanikom izlaza"""
    # reads the small JSON itself: this process lives 24/7, so it does not import the learning code
    try:
        from paper import sim
        d = os.environ.get("LEARNED_DIR") or os.path.join(os.environ.get("DATA_DIR") or ROOT, "learned")
        with open(os.path.join(d, "exits.json")) as f:
            state = json.load(f)
        return bool(state.get("profiles")) and state.get("sim_version", 1) != sim.SIM_VERSION
    except Exception:  # noqa: BLE001 - no file yet / unreadable: nothing to re-fit
        return False


# 9.11. 21:40 (Jure: "brave zakaži za iza ponoć"): everything that recomputes or learns (learn6, exits rollback,
# shadow, corr) runs only in the night window (ops/heavy.NIGHT, 01-06 Zagreb); the daily fits moved into it
# (learn/config.json run_at_utc 02:30, exits/config.json 03:30). By day only the light, fresh jobs run: market,
# usage, masovno (light, night-aware itself), postai (API-bound, light since 9.11.), token status.
# 8.12.: no longer scheduled (see JOBS); the commands as they were, for whoever brings one back
RETIRED = {
    "learn": ["run_learn.py", "fit"], "learn6": ["run_learn.py", "fit", "--samo-tezine"],
    "exits": ["run_exits.py", "fit"], "shadow": ["run_learn.py", "shadow"], "masovno": ["run_learn.py", "masovno"],
    "postai": ["run_learn.py", "postai"], "corr": ["run_corr.py", "run"], "tokenstatus": ["run_hype.py", "status"],
    "kolfill": ["kol/backfill_calls.py", "--budget", "60"],
}

JOBS = [
    # 8.12. (revizija 7.12., raspored-1; vlasnik odobrio prijedlog 2): nine jobs of the retired microcap learning are no
    # longer scheduled: learn, learn6, exits (the daily refit), shadow, masovno, postai, corr, tokenstatus, kolfill. All
    # nine are OFF jobs of the owner's focus switch (ops/fokus.py) since 15.11., so run() only skipped them; RETIRED
    # below keeps their commands, the runners and their data stay. exits_rb (the safety rollback of a losing exit
    # profile, a KEPT job) stays.
    ("exits_rb", every_hours, (["run_exits.py", "rollback"], "exits/config.json", "rollback_every_h", True)),
    # 9.11. (audit P63): market and usage are small HTTP reads (tens of MB) and were queued behind the KOL round for up
    # to 42 min, so the macro gate (market/makro.py, 3 h window) and the spend warnings aged by an hour: light, no lock
    ("market", every, (["run_market.py", "collect"], float(os.environ.get("MARKET_EVERY_MIN", "60")), True)),
    ("usage", every, (["run_usage.py", "tick"], float(os.environ.get("USAGE_EVERY_MIN", "15")), True)),
    # 4.12. (vlasnik: makro situacija s tumačenjem; makrosit/): derivatives every hour, FRED / stablecoins / options once
    # a day in the night window (the job decides itself); small free HTTP reads, light, no lock
    ("makrosit", every, (["run_makro.py", "tick"], float(os.environ.get("MAKRO_SIT_EVERY_MIN", "60")), True)),
    # 5.12. (vlasnik: likvidacije s više burzi): Binance and Bybit publish liquidations only on websockets; one small
    # listener keeps only hourly sums (makrosit/wsliq.py; ~25 MB, well under 1 % CPU); MAKRO_WS=0 keeps it off
    ("makrosit_ws", forever, (["run_makro.py", "ws"], "MAKRO_WS")),
    # 28.12.: the accounts with the largest open bets on Hyperliquid (makrosit/likvhl.py): about 240 small requests an hour, once a night half an hour of
    # choosing them; a process of its own so the hourly macro pass does not wait for it. Light, no lock
    ("makrosit_racuni", every, (["run_makro.py", "racuni"], float(os.environ.get("MAKRO_RACUNI_EVERY_MIN", "60")), True)),
    # 28.12.: while the old and the new sources are both read: their numbers next to each other in the log, once a day, stored rows only (makrosit/usporedba.py)
    ("makrosit_usporedba", every, (["run_makro.py", "usporedba"], float(os.environ.get("MAKRO_USPOREDBA_EVERY_MIN", "1440")), True)),
    # 28.12.: who starts more of the trading, buyers or sellers (makrosit/hltok.py): one listener keeps one row an hour and
    # coin (measured: 23 MB, 0.06 % of one CPU, 3 kB/s); MAKRO_TOK=0 keeps it off
    ("makrosit_tok", forever, (["run_makro.py", "tok"], "MAKRO_TOK")),
    # 20.11. (vlasnik: BTC, Fear & Greed i volumen meme platformi uz skokove i padove tokena; market/trziste.py): analysis
    # only, local databases + one free DefiLlama call (the first run backfills: up to 6 free calls); light, nice 10
    ("trziste", every, (["run_market.py", "trziste"], float(os.environ.get("TRZISTE_EVERY_MIN", "360")), True)),
    # 8.12. (revizija 7.12., prijedlog 10; vlasnik odobrio): one record per token (price, value, liquidity, volume,
    # holders, each with its source and time) from the databases we already fill into zapis.db, read by the token
    # pages; no network, read-only on the sources, nice 10, light, no lock; the first run creates the empty tables
    ("zapis", every, (["zapis/pisi.py", "prolaz"], float(os.environ.get("ZAPIS_EVERY_MIN", "10")), True)),
    # 8.12. (revizija 7.12., raspon; vlasnik odobrio): one latched range calculation from midcap.db into raspon.db; no
    # network, read-only on midcap.db, at most 60 s a pass, nice 10; only the closed 4-hour steps, so hourly is enough
    ("raspon", every, (["raspon/posao.py", "prolaz"], float(os.environ.get("RASPON_EVERY_MIN", "60")), True)),
    # 19.11. (vlasnik: "Makni 'za whatsapp' ... jer je nepotrebno"): the daily WhatsApp digest job is gone
    # 10.11. (Jure: "podaci bi se trebali jednom dnevno osvježiti na cijelom webu ... zadatak u 2 po noći"): public
    # tables rebuilt from our own databases, blog data blocks counted again, one row in the site log (run_web.py)
    ("web", daily_local, (["run_web.py", "daily"], WEB_HOUR)),
    # 11.11. (Jure, events.db): every 5 min the append-only sync of the old tables into events.db, the feed health check
    # (no events of an active type for > 60 min, 08-24 Zagreb -> alert) and stale MCP requests (events/night.tick);
    # light: keyset reads by rowid, a few hundred rows a pass
    ("events", every, (["run_events.py", "tick"], float(os.environ.get("EVENTS_EVERY_MIN", "5")), True)),
    # 11.11.: the EV report per feature phase at 23:30 Zagreb (events/evreport.py: table + output/ev-report-*); light
    ("evreport", daily_local, (["run_events.py", "ev"], 23, True, 30)),
    # 11.11. (Jure, preporuka 8 iz analize troška): the day's cost line per source at 23:59 UTC (00:59 CET), the minute
    # before every daily counter resets at UTC midnight; same numbers in usage.db daily_cost (usage/daily.py); light
    ("trosak", daily_utc, (["run_usage.py", "dnevno"], 23, 59)),
    # 15.11. (vlasnik: "OpenAI kao kritičar"; critic/, owner switch openai_kritika): the open-trade critic's check every
    # KRITICAR_EVERY_MIN (a call only on a change, at least every 15 min while real money is open) and the daily review
    # (first right after a start when today has none, then 06:40 Zagreb); both wait on the API: light
    ("kriticar", every, (["run_critic.py", "trades"], float(os.environ.get("KRITICAR_EVERY_MIN", "5")), True)),
    ("kriticar_dan", daily_local_first, (["run_critic.py", "daily"], _env_hour("KRITICAR_DAILY_HOUR", 6), True, 40)),
    # 15.11. navečer: the deep session (critic/deep.py decides: the first right after this deploy, then every 24 h in
    # the night window); the SQL is read-only, paced and capped per query
    ("kriticar_dubinski", every, (["run_critic.py", "deep", "--auto"], 10.0, True)),
    # 15.11. (vlasnik: "kritičar može interpretirati te podatke ... u malim boksevima"): the critic's public reads of
    # the market pages (critic/market.py decides: at most 2 a day, 6 h apart, the cheap model, a few cents a month); light
    ("kriticar_trziste", every, (["run_critic.py", "market"], 60.0, True)),
    # 15.11. (vlasnik: "svi novi tokeni ... svoj page sa statistikom, feedbackom, tko ga je zvao ... i mišljenje";
    # tokenstranice/): every hour the token pages from our own databases (read-only) and a small batch of AI opinions
    # (gpt-6-luna, its own cap 0.30 $/day); nice 10 inside, light (no heavy lock: it only reads and waits on the API)
    # 27.11. (vlasnik: "Every score shown on the site gets its own measured accuracy"; tocnost/): read-only on the
    # source databases, writes only tocnost.db; in the night window under the heavy lock (not light)
    ("tocnost", daily_local, (["run_tocnost.py", "noc"], _env_hour("TOCNOST_HOUR", 3), False)),
    ("tokenstranice", every, (["run_tokenstranice.py", "sat"], float(os.environ.get("TOKENSTRANICE_EVERY_MIN", "60")),
                              True)),
    # 27.11. (vlasnik: novčanici grupirani u osobe, profil, moguće veze s praćenim X računima, moć grupnih poziva;
    # osobe/): reads the other jobs' databases only, no API; once a Zagreb night at 03:20 under the heavy-job lock
    ("osobe", daily_local, (["run_osobe.py", "noc"], 3, False, 20)),
    # 9.12. (vlasnik, Hackathon klaster: "Imaš povijesne podatke, poveži"; longtail/hkanaliza.py): every 10 min the
    # free DexScreener step (snapshots 30 min / 2 h after bonding, paid-order backfill at 20 requests a minute, at most
    # 4 min a pass), and the analysis itself when its cache is missing or 3 h old (the first pass after a deploy: 3 min
    # wait, up to 4 min of requests, then the analysis, so within ~10 min). Light, no heavy lock: it only reads
    # (mode=ro), writes its own small hkdex.db and one JSON file, measured under 2 min and ~150 MB on a production-size
    # copy; under the lock it would queue behind the night's 800-1150 MB jobs for hours and, holding it, would delay
    # them. In the night window (01-06 Zagreb) it only collects and does not recompute (only when no cache exists at
    # all), so it adds no memory next to the night jobs.
    ("hkanaliza", every, (["longtail/hkanaliza.py", "job"], float(os.environ.get("HKANALIZA_EVERY_MIN", "10")), True)),
    # 10.12. (vlasnik: "Kreni s preporukom za Helius, do 1,0 M"; longtail/firstbuyers.py): the night read of the first
    # buyers of every graduation, then of the first 30 minutes of a frozen sample. Night only (01-06 Zagreb, checked
    # again before every pool), its own process and lock file, so the collector's live work never waits for it; it
    # waits on the network at 3 requests a second (light, no heavy lock). Caps, the pilot gate and the monthly brake
    # are inside the job; switches in longtail/config.json "helius". A run that finds nothing to do ends at once.
    ("helius", every, (["run_longtail.py", "helius"], float(os.environ.get("LONGTAIL_HELIUS_EVERY_MIN", "20")), True,
                       True)),
    # 15.12. (vlasnik: "valjda mora postojati jedan trader koji je profitabilan ... Napravi taj izračun na serveru";
    # research/nalazi.py): an hourly look; the pass runs when its JSON is missing or 20 h old, never in 01-06 Zagreb.
    # Read-only on the night jobs' tables (aggregates in SQL), plus up to 120 free Hyperliquid reads 1.5 s apart;
    # light, no heavy lock, nice 10
    ("nalazi", every, (["research/nalazi.py", "job"], float(os.environ.get("NALAZI_EVERY_MIN", "60")), True)),
    # 16.12. (vlasnik: Bubblemaps "These KOLs are repeatedly paid by one source": "dodaj ih na listu i vidi njihove
    # zadnje pozive ... koje korelacije naći"; research/bubblemaps.py): an hourly look; first the one-off read of their
    # last 14 days on X (X budget "otkrivanje", the job's own cap 1 $), then the read-only analysis every 20 h, never in
    # 01-06 Zagreb; light, nice 10
    ("bubblemaps", every, (["research/bubblemaps.py", "job"], float(os.environ.get("BUBBLEMAPS_EVERY_MIN", "60")),
                           True)),
]

# 14.12. (val 2, raspored; vlasnik 14.12.: "Napravi val 2", prijedlozi 8 i 12): the jobs wave 2 adds, each with the file
# that must be in the tree for it to be scheduled. Without the file there is no thread and no process: a package that
# is not merged (or is reverted) must not leave a loop that only starts and exits, and the jobs above never depend on
# it. All are light: none waits for a heavy lane (ops/heavy.py), so the night queue of lane a does not grow (only
# paket's build, once its switch is on, queues there by itself).
VAL2 = [
    # the deep set of tokens (kvaliteta/dubina.py): the day's note of the quality gate's verdicts and, on the first
    # pass of an ISO week, the weekly decision. 00:40 Zagreb, so everything that runs 01-06 (the insajderi night pass,
    # the KOL round's night steps, popis) reads this week's set. Our own databases only, no network, under a second.
    ("dubina", daily_local, (["kvaliteta/dubina.py", "prolaz"], 0, True, 40), "kvaliteta/dubina.py"),
    # the weekly holder count of the deep set (holderi/popis.py), started through run_holderi.py: a path inside
    # holderi/ would put holderi/signal.py in front of the standard library. Every 60 min inside 01-06 Zagreb; the job
    # checks the night, its switch, its caps and what is due itself, and a run with nothing due ends at once. Light:
    # it waits on the network and has its own lock file. While its switches are off run() starts no process (popis_off).
    # Normally 5 starts a night; 6 when the clocks go back, one more after a restart inside the window (no state).
    ("popis", every, (["run_holderi.py", "popis"], 60.0, True, True), "holderi/popis.py"),
    # 21.12. (značajke; vlasnik: "Može sve"): three night jobs. No paid call, no AI call, nothing sent anywhere. All
    # three are started once a Zagreb day; after a restart by day the catch-up start finds itself outside 01-06, does
    # nothing and counts as that day's run, so the first real pass is the next night. A failed run costs one line.
    # The graduation data set (paket/gradnja.py): a starter that ends at once while PAKET_GRADI is not "1" (the
    # default); switched on, it runs the build as a child under heavy lane a, night only, at most every 6 days.
    ("paket", daily_local, (["run_paket.py", "gradi"], 1, True, 20), "run_paket.py"),
    # The price 7 days after an influencer's call (kol/tjedan.py) into its own svjedodzba.db; kol.db is only read. Free
    # GeckoTerminal only (event_calendar/http.CG_NEVER refuses it the paid key), at most SVJEDODZBA_7D_NOC requests a
    # night (default 0 = off), gives way to kol/measure and ends by 05:30. Light: it waits on the network.
    ("svjedodzba7", daily_local, (["kol/tjedan.py", "job"], 2, True, 30), "kol/tjedan.py"),
    # The owner's weekly text (report/pregled.py): our own databases read-only, no network, one small JSON a week, stops
    # by 05:45. Light until the first night's log line says how long it reads (else: the heavy lane).
    ("tjedno", daily_local, (["report/pregled.py", "job"], 4, True, 30), "report/pregled.py"),
    # 22.12. (vlasnik: "da, napravi mjerenje"; wallets/cekanje.py): does waiting for a price below his entry beat buying
    # at once. An hourly look inside 01-06 Zagreb that ends at once when nothing is due (nightly until one pass is
    # complete, then weekly). Light here: the job itself takes heavy lane a, at most 15 min a start, and stops by 05:45.
    # `every`, not daily_local: a restart by day must not count as the night's run.
    ("cekanje", every, (["run_wallets.py", "cekanje", "--job"], 60.0, True, True), "wallets/cekanje.py"),
    # 25.12. (vlasnik: "za najveće holdere, odnosno whale-ove ... potencijalno možda rotacija profita"; research/
    # rotacija_kitova.py): what the big holders' buys of smaller tokens did, read-only from our own databases, no network.
    # A look every 30 min that ends at once when nothing is due: one pass after a deploy with a new version of the
    # measurement (only when heavy lane a is free at that moment), then weekly in 01-06 Zagreb. Light here: the job
    # itself takes heavy lane a, under 10 min. A pass that dies is started at most twice a day.
    ("rotacija", every, (["research/rotacija_kitova.py", "job"], float(os.environ.get("ROTACIJA_EVERY_MIN", "30")),
                         True), "research/rotacija_kitova.py"),
    # 25.12. (vlasnik: one quality score for the older and larger tokens; kvaliteta/ocjena.py): once at the first start,
    # then 06:20 Zagreb. Our own databases read-only, no network, writes only ocjena.db; under a minute, a second run on
    # the same day ends at once. The first run also keeps the old holder readings that holderi/store.prune removes.
    ("ocjena", daily_local_first, (["kvaliteta/ocjena.py", "prolaz"], 6, True, 20), "kvaliteta/ocjena.py"),
    # 25.12. (vlasnik: which part of the volume is people and which bots; kvaliteta/tkotrguje.py): once at the first start, then
    # 06:40 Zagreb. The wallet groups of the newest read price jump of each listed token. Our own databases read-only, no network,
    # writes only tkotrguje.db, about 6 minutes at most, nice 10; shows nothing where we read too little.
    ("tkotrguje", daily_local_first, (["kvaliteta/tkotrguje.py", "prolaz"], 6, True, 40), "kvaliteta/tkotrguje.py"),
    # 27.12. (vlasnik: "da, dodaj praćenje Heliusom, prvo PUMP kao probu"; lanac/): does a project buy its own token, do the team
    # and investors send tokens to exchanges, what do the largest holders do. Helius under its own hard ceiling (lanac/projekti.json,
    # at most 3,000 credits a day; by a dry run about 95 a day, 985 once a week, 700 more once a month), 2 requests a second,
    # light; the first pass reads 30 days back, a few minutes.
    # At night (01-06) it ends at once and is tried at its hour. Writes only lanac.db.
    ("lanac", daily_local_first, (["lanac/posao.py", "prolaz"], 10, True, 25), "lanac/posao.py"),
    # 25.12. (vlasnik: "zanimljive postove ... data driven"; objave/posao.py): at most three post drafts a day for the
    # owner's page /objave, after the quality score of 06:20. Our own databases read-only, no network, no AI call,
    # nothing posted; writes only objave.db.
    ("objave", daily_local_first, (["objave/posao.py", "prolaz"], 8, True, 20), "objave/posao.py"),
    # 27.12. (vlasnik: "napravi rang na karticama i tablicu po prihodu"; prihodi/posao.py): what projects with a token earn,
    # once at the first start, then 09:10 Zagreb, when the day before is whole. No paid source but one CoinGecko call a day
    # from the app's budget; about a minute of waiting on the network (4 on the first pass); writes only prihodi.db. A pass
    # without an answer writes nothing and is tried again.
    ("prihodi", daily_local_first, (["prihodi/posao.py", "prolaz"], 9, True, 10), "prihodi/posao.py"),
    # 27.12. (vlasnik: "da, kreni sa stranicama za prvih 20 projekata"; projekti/posao.py): which listed companies hold the
    # tokens of the projects (30 since 28.12.) and what those are worth. At most 31 small CoinGecko calls from the app's budget (1 % of
    # a day), about a minute of waiting on the network, at most 3 passes a day; writes only projekti.db.
    ("projekti", daily_local_first, (["projekti/posao.py", "prolaz"], 9, True, 25), "projekti/posao.py"),
    # 28.12. (vlasnik: "Kako njihove stranice poboljšati"; projekti/serija.py): the price of every project and of Bitcoin day by day, up
    # to two years, for the chart on a project's page and the forecast. The finished UTC day is ready at 00:35 UTC, so 06:20 Zagreb;
    # one CoinGecko call a coin (31 a day), only for the coins still missing. A pass that leaves some counts as failed and is
    # repeated every 3 h, at most 6 times a day; never more than 62 calls for one day. Writes only projekti.db.
    ("projekti_serija", daily_local_first, (["projekti/posao.py", "serija"], 6, True, 20, 3 * 3600, 6), "projekti/serija.py"),
    # 28.12. (vlasnik: "Što se tiče analiza i predikcije gdje će ići"; prognoza/posao.py): how far the price of each project may
    # go in 7 and 30 days and how often such ranges held. Only the closing prices we already store (projekti/serija.py), no network.
    # A look every hour, because those prices come in one or more passes after 06:20 Zagreb: a look with nothing to do ends in
    # under a second, a day costs a second of CPU, the weekly measurement a few more. Writes only prognoza.db; nothing that
    # trades reads it.
    ("prognoza", every, (["prognoza/posao.py", "prolaz"], 60.0, True), "prognoza/posao.py"),
    # 28.12. (vlasnik: "da pokušamo predvidjeti smjer, a da alat konstantno uči"; zapisnik/posao.py): the ledger. It copies the ranges and the
    # conclusions of the home page that other jobs have stored, with the time each was said, judges them when their day has come and seals every
    # week with a fingerprint in the log. No network, no AI; a look takes a quarter of a second. Writes only zapisnik.db; no page and nothing that
    # trades reads it.
    ("zapisnik", every, (["zapisnik/posao.py", "prolaz"], 60.0, True), "zapisnik/posao.py"),
    # 28.12. (vlasnik: "da alat konstantno uči iz povijesnih podataka što je utjecalo na promjenu smjera i na kretanje"; ucenje/posao.py): the open interface of
    # one exchange, no key, at most one request a second: about 17 small ones once an hour, 65 more after midnight UTC, and 60 a look for about the first day while
    # the past is filled in. A look every 30 minutes, so that an hour which failed once is read at the second try; one with nothing to do ends in a moment. About 20 s
    # of processor and 100 MB once, when the past is in, then under 2 s a night; no heavy lock, no AI. Writes only ucenje.db; one page
    # (ui/nauceno.py) and nothing that trades reads it.
    ("ucenje", every, (["ucenje/posao.py", "prolaz"], 30.0, True), "ucenje/posao.py"),
    # 28.12. (vlasnik: "strogo filtrirati da ostane top 20 meme coinova"; kvaliteta/top20.py): the short list of the app. A look every
    # 3 hours asks CoinGecko only for what is due: one call a day, one list of ids and about 30 calls about the exchanges once a week, about
    # 35 once at the start (at most 15 a look). A look with nothing to ask takes a second. Writes only top20.db.
    ("top20", every, (["kvaliteta/top20.py", "prolaz"], 180.0, True), "kvaliteta/top20.py"),
    # 28.12. (vlasnik: "da, stavi oba grafa u aplikaciju i na javnu stranicu"; likvidacije/posao.py): what 27 accounts on X wrote about
    # liquidations, three searches of at most 60 posts through hype/apify under the X budget (about 2 cents on a usual day, 15 at most). Every 2 h
    # a look: the hourly closes of Bitcoin and Ether (2 CoinGecko calls, about 20 a day of the app's plan), then the job decides itself whether to read
    # (from 08:00 Zagreb, once a day, never 01-06). Writes likvidacije.db and the two prices in makroinf.db.
    ("likvidacije", every, (["likvidacije/posao.py", "prolaz"], 120.0, True), "likvidacije/posao.py"),
    # 28.12. (vlasnik: "makro tržište smjer u kojem želim ići ... leveraged shorts i longs"; silom/posao.py): how many bets with borrowed money
    # the exchange closed by force, hour by hour, and where the open ones break. The first look asks the exchange once for Bitcoin's past prices; then a look every
    # 3 hours that asks for nothing while no finished day is missing, while the two keys are not in the environment, before 12:00 UTC and at night (01-06). A day: about
    # 30 MB from the archive, read in a child process of at most 300 MB under the heavy lock, and 30 requests to the exchange over 3 minutes. Writes only silom.db;
    # nothing that trades reads it.
    ("silom", every, (["silom/posao.py", "prolaz"], 180.0, True), "silom/posao.py"),
    # 22.12. (vlasnik: "ukomponiraj korisne podatke u samu aplikaciju"; run_prijekupnje.py): the stored answers of "How
    # this token started". Our own databases, no network; the pass ends itself at 40 tokens or 60 s, and at once inside
    # 01-06 Zagreb or with "ukljuceno" false in prijekupnje/config.json. The app computes a missing answer on view.
    ("prijekupnje", every, (["run_prijekupnje.py", "prolaz"], 360.0, True), "run_prijekupnje.py"),
]


def _ugasen(name):
    """28.12.: two packages have a switch of their own, off as shipped (prihodi/config.json, silom/config.json): off = no job at all. 29.12.: the second one works also for the
    preview of the new look (ui/ekran.json)."""
    if name == "prihodi":
        import prihodi
        return not prihodi.ukljuceno()
    if name == "silom":
        import silom
        return not silom.radi()
    return False


def val2_jobs(root=None, jobs=None):
    """The VAL2 entries whose file exists under root, as JOBS entries (name, fn, args), in the order of VAL2."""
    root = ROOT if root is None else root
    return [(name, fn, args) for name, fn, args, need in (VAL2 if jobs is None else jobs)
            if os.path.exists(os.path.join(root, need)) and not _ugasen(name)]


try:
    JOBS = JOBS + val2_jobs()
except Exception as e:  # noqa: BLE001 - whatever happens to the new entries, the jobs above start as before
    print(f"val2: {type(e).__name__}: {e}", file=sys.stderr, flush=True)


def main():
    try:   # 10.11. (Jure): errors go to Sentry (ops/sentry.py); a no-op without SENTRY_DSN, never stops the start
        from ops import sentry
        sentry.init("sched")
    except Exception as e:  # noqa: BLE001
        print(f"sentry: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    for name, fn, args in JOBS:
        threading.Thread(target=fn, args=(name, *args), name=name, daemon=True).start()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
