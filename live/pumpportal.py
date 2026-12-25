"""PumpPortal data feed (wss://pumpportal.fun/api/data, free, no key): every trade on pump.fun and PumpSwap for the
tokens we watch and the wallets we follow, plus every new pump.fun token. One connection per process, reconnect with
backoff (PumpPortal bans clients that reconnect in a loop).

Messages (fields we use):
  create: signature, mint, traderPublicKey, txType='create', initialBuy, solAmount, marketCapSol, name, symbol, pool
  trade:  signature, mint, traderPublicKey, txType='buy'|'sell', tokenAmount, solAmount, marketCapSol, pool
No timestamp is sent: the receive time is the trade time (sub-second behind the chain).
"""
import json
import os
import sqlite3
import time

from orderflow import store as orderflow
from orderflow.metrics import OrderFlowBook

URL = os.environ.get("PUMPPORTAL_WS", "wss://pumpportal.fun/api/data")


def ws_url():
    """5.11.: PumpPortal answered "'subscribeTokenTrade' and 'subscribeAccountTrade' methods are only available when
    connecting with an API key funded with at least 0.02 SOL". New-token events are free; trades of chosen tokens
    and wallets need PUMPPORTAL_API_KEY (pumpportal.fun -> API key, its wallet topped up with >= 0.02 SOL)."""
    key = os.environ.get("PUMPPORTAL_API_KEY")
    return f"{URL}?api-key={key}" if key else URL
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_TOKENS, MAX_WALLETS = 40, 200
# 6.11.: 150 tokens pulled ~45,000 trades an hour and burned the 0.1 SOL in two hours (PumpPortal: 0.01 SOL per 10k
# trades), then the feed went silent ("funded with at least 0.02 SOL"). Token trades now stop for the day once the
# budget is spent; wallets (few trades) and migrations (free) stay on. 100k trades = 0.1 SOL = about $9 a day.
MAX_TRADES_DAY = int(os.environ.get("LIVE_MAX_TRADES_DAY", "20000"))   # 0 = token trades off, wallets only
HOT_PER_MIN = int(os.environ.get("LIVE_HOT_PER_MIN", "30"))   # 6.11.: a token over this many trades a minute (and not
# our position) is dropped for the day: 40 tokens pulled 12,366 trades in 8 minutes, a few hot ones ate the budget
RECONNECT_UNFUNDED_S = 300   # while the key is reported unfunded, reconnect this often (a top-up is seen on connect)


def parse(msg, now=None):
    """One feed message -> ("trade", row) | ("launch", row) | (None, None). Rows match live/store.py tables."""
    now = int(now or time.time())
    if isinstance(msg, (str, bytes)):
        try:
            msg = json.loads(msg)
        except ValueError:
            return None, None
    if not isinstance(msg, dict):
        return None, None
    kind, mint, sig, w = msg.get("txType"), msg.get("mint"), msg.get("signature"), msg.get("traderPublicKey")
    if not mint or not sig:
        return None, None
    try:
        sol = float(msg.get("solAmount") or 0)
    except (TypeError, ValueError):
        sol = 0.0
    pool = msg.get("pool") or "pump"
    if kind == "create":
        return "launch", (mint, now, w, (msg.get("name") or "")[:60], (msg.get("symbol") or "")[:20],
                          round(sol, 4), sig, pool)
    if kind == "migrate" or msg.get("migration") or kind == "migration":   # bonded: pool becomes pump-amm
        return "launch", (mint, now, w, (msg.get("name") or "")[:60], (msg.get("symbol") or "")[:20],
                          round(sol, 4), sig, "migration")
    if kind in ("buy", "sell"):
        try:
            toks = float(msg.get("tokenAmount") or 0)
        except (TypeError, ValueError):
            toks = 0.0
        px = sol / toks if toks > 0 and sol > 0 else None
        try:
            mcap = float(msg.get("marketCapSol") or 0) or None
        except (TypeError, ValueError):
            mcap = None
        try:
            bal = float(msg["newTokenBalance"]) if msg.get("newTokenBalance") is not None else None
        except (TypeError, ValueError):
            bal = None
        return "trade", (sig, mint, w, kind, round(sol, 6), toks, px, mcap, pool, now, bal)
    return None, None


def _ro(path):
    if not path or not os.path.exists(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _fokus():
    """15.11. (owner switch fokus_midcap, ops/fokus.py): True while the microcaps get no resources."""
    try:
        from ops import fokus
        return fokus.on()
    except Exception:  # noqa: BLE001
        return False


def _mjera(log=print):
    """25.11.: the pump measurement's recorder while PUMP_MJERENJE_DO is set and ahead, else None (live/pumpmjerenje)."""
    try:
        from live import pumpmjerenje
        return pumpmjerenje.Biljeznik.iz_okoline(log=log)
    except Exception:  # noqa: BLE001
        return None


def wanted(now=None, paper_db=None, strat_db=None, hype_db=None, kol_db=None, league_db=None, min_mcap=30000,
           fokus=None):
    """(tokens, wallets, open_tokens): what to subscribe to. Tokens: open demo and strategy positions first, then the
    freshest scored candidates (last 2 h, mcap >= min_mcap). Wallets: the Helius webhook list (KOLs, copy, insiders)
    and every wallet a player follows. Capped so one subscription message stays small.
    fokus (15.11., owner switch fokus_midcap; None = read it): only the open positions and the wallets a player follows
    (no freshly bonded tokens, no microcap candidates, no KOL / insider webhook list)."""
    now = now or int(time.time())
    fokus = _fokus() if fokus is None else fokus
    tokens, open_tokens = [], set()
    pc = _ro(paper_db or os.path.join(ROOT, "paper.db"))
    for (t,) in _q(pc, "SELECT token FROM trades WHERE status='open'"):
        open_tokens.add(t)
    sc = _ro(strat_db or os.path.join(ROOT, "strat.db"))
    for (t,) in _q(sc, "SELECT DISTINCT token FROM positions WHERE status='open'"):
        open_tokens.add(t)
    # 13.11. (owner's order point 2: stop / trailing fired ~5 % under their level): the real Autopilot account's open
    # lots and every token with an active exit plan are our positions too, so their trades come in sub-second for the
    # plan's stop and trailing (league/exitplan.fresh_prices). As open positions they keep the feed past the day's
    # budget and are never dropped as too hot; at most LIVE_CAPS max_open real tokens + the planned demo ones.
    lc = _ro(league_db or os.path.join(ROOT, "league.db"))
    try:
        from trade import settings as _ts
        real_user = _ts.LEAGUE_USER
    except Exception:  # noqa: BLE001
        real_user = "pravi-trade"
    for (t,) in _q(lc, "SELECT DISTINCT token FROM trades WHERE status='open' AND user=?", (real_user,)):
        open_tokens.add(t)
    for (t,) in _q(lc, "SELECT DISTINCT token FROM exit_plans WHERE status='active'"):
        open_tokens.add(t)
    tokens += sorted(open_tokens)
    hc = None if fokus else _ro(hype_db or os.path.join(ROOT, "hype.db"))
    for (t,) in _q(hc, "SELECT mint FROM live_launches WHERE pool = 'migration' AND ts >= ? ORDER BY ts DESC LIMIT 60",
                   (now - 7200,)):   # bonded in the last 2 h: the moment worth watching
        if t not in open_tokens and t not in tokens:
            tokens.append(t)
    for (t,) in _q(hc, "SELECT token FROM hype_signals WHERE ts >= ? AND COALESCE(mcap, 0) >= ? "
                       "GROUP BY token ORDER BY MAX(ts) DESC LIMIT ?", (now - 7200, min_mcap, MAX_TOKENS)):
        if t not in open_tokens and t not in tokens:
            tokens.append(t)
    wallets = []
    kc = None if fokus else _ro(kol_db or os.path.join(ROOT, "kol.db"))
    for (v,) in _q(kc, "SELECT value FROM kv WHERE key='chain_hook'"):
        try:
            wallets += json.loads(v).get("wallets") or []
        except ValueError:
            pass
    for (w,) in _q(lc, "SELECT DISTINCT target FROM follows WHERE kind='wallet' AND active=1"):
        if w not in wallets:
            wallets.insert(0, w)
    for c in (pc, sc, hc, kc, lc):
        if c is not None:
            c.close()
    return tokens[:MAX_TOKENS], wallets[:MAX_WALLETS], open_tokens


def subscribe_msgs(tokens, wallets, prev=(set(), set())):
    """Messages to send so the feed matches (tokens, wallets): unsubscribe what is gone, subscribe what is new."""
    out = []
    old_t, old_w = prev
    gone_t, new_t = sorted(old_t - set(tokens)), sorted(set(tokens) - old_t)
    gone_w, new_w = sorted(old_w - set(wallets)), sorted(set(wallets) - old_w)
    if gone_t:
        out.append({"method": "unsubscribeTokenTrade", "keys": gone_t})
    if new_t:
        out.append({"method": "subscribeTokenTrade", "keys": new_t})
    if gone_w:
        out.append({"method": "unsubscribeAccountTrade", "keys": gone_w})
    if new_w:
        out.append({"method": "subscribeAccountTrade", "keys": new_w})
    return out


_LAST_BALANCE_LOG = [0.0]
_LAST_FLOW_LOG = [0.0]


def _guarded(log, f, *args):
    """25.12.: one step of the order flow (orderflow/). It is a help: whatever goes wrong in it, the feed goes on."""
    try:
        return f(*args)
    except Exception as e:  # noqa: BLE001
        if time.time() - _LAST_FLOW_LOG[0] > 60:
            _LAST_FLOW_LOG[0] = time.time()
            log(f"live: tok kupnji preskočen ({type(e).__name__}: {str(e)[:80]}); tradeovi se spremaju dalje")


class Feed:
    """Collects parsed rows and writes them in batches (one commit a second, not one per trade)."""

    def __init__(self, con, followed=frozenset(), log=print, store_launches=True, mjera=None, flow=None):
        self.con, self.followed, self.log = con, set(followed), log
        # 25.11. (pump mjerenje, live/pumpmjerenje.py): while the launch subscription exists ONLY for the measurement
        # (fokus midcap on), `create` rows never reach live_launches (scanner, precall, topics, learning read it);
        # they go to the measurement's own database through `mjera`
        self.store_launches, self.mjera = store_launches, mjera
        self.flow = flow   # 25.12.: orderflow.OrderFlowBook, or None
        self.trades, self.launches = [], []
        self.n_trades = self.n_launches = self.n_other = 0
        self.per_token = {}   # mint -> trades since the last refresh (hot-token detection)
        self.balance_error = False
        self.last_flush = time.time()

    def take(self, msg, now=None):
        kind, row = parse(msg, now)
        if kind == "trade":
            self.trades.append(row)
            if self.flow is not None:
                _guarded(self.log, lambda: self.flow.add(*orderflow.from_live_row(row)))
            m = msg.get("mint") if isinstance(msg, dict) else None
            if m:
                self.per_token[m] = self.per_token.get(m, 0) + 1
        elif kind == "launch":
            if self.mjera is not None:
                try:
                    self.mjera.take(msg if isinstance(msg, dict) else json.loads(msg), now)
                except Exception:  # noqa: BLE001 - the measurement never stops the feed
                    pass
            if self.store_launches:
                self.launches.append(row)
        else:
            text = str(msg)
            if "Minimum balance" in text or "only available when connecting with an API key" in text:
                self.balance_error = True   # unfunded key: resubscribe everything at the next refresh (no restart)
                # 9.11.: the same line came twice a minute for days (every reconnect is a new Feed); once per 30 min
                if (now or time.time()) - _LAST_BALANCE_LOG[0] >= 1800:
                    _LAST_BALANCE_LOG[0] = now or time.time()
                    self.log(f"live: poruka {text[:200]} (PumpPortal podatkovni ključ treba ≥ 0.02 SOL; ponavljam svakih 30 min)")
            elif self.n_other < 20:   # subscription acks and errors: the first few go to the log (5.11.: 0 trades?)
                self.n_other += 1
                self.log(f"live: poruka {text[:200]}")
        return kind

    MAX_BUFFER = 20000   # rows kept in memory while the database is busy (a VACUUM at start-up can hold it ~20 s)

    def flush(self, now=None, force=False):
        """Writes the buffers in one IMMEDIATE transaction. 5.11.: 'database is locked' (another process compacting
        hype.db) crashed the whole worker twice; now the rows stay buffered and the next flush retries."""
        import sqlite3
        from live import store
        now = now or time.time()
        if not force and now - self.last_flush < 1.0:
            return 0
        n = len(self.trades) + len(self.launches)
        if not n:
            self.last_flush = now
            return 0
        try:
            self.con.execute("BEGIN IMMEDIATE")
            store.add_trades(self.con, self.trades)
            store.mirror_chain(self.con, self.trades, self.followed)
            store.add_launches(self.con, self.launches)
            self.con.commit()
        except sqlite3.OperationalError as e:
            try:
                self.con.rollback()
            except sqlite3.Error:
                pass
            if now - getattr(self, "_lock_logged", 0) > 60:
                self._lock_logged = now
                self.log(f"live: baza zauzeta ({str(e)[:60]}), {n} redaka čeka sljedeći pokušaj")
            if len(self.trades) > self.MAX_BUFFER:
                self.trades = self.trades[-self.MAX_BUFFER:]
            if len(self.launches) > self.MAX_BUFFER:
                self.launches = self.launches[-self.MAX_BUFFER:]
            self.last_flush = now
            return 0
        if self.flow is not None:
            _guarded(self.log, orderflow.store_pending, self.con, self.flow, now)   # its own transaction
        self.n_trades += len(self.trades)
        self.n_launches += len(self.launches)
        if self.launches:
            try:   # 11.11. (flag event_tokens, topics/hook.py): string match against the event topics, queued
                from topics import hook as _topics
                _topics.launches(self.launches)
            except Exception:  # noqa: BLE001 - the feed must never notice
                pass
        self.trades, self.launches = [], []
        self.last_flush = now
        return n


def _day_count(con, feed, now):
    """Trades received today (UTC), kept in the live state so a restart does not reset the budget."""
    from live import store
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    try:
        st = json.loads(store.state(con, "trades_day", "{}") or "{}")
    except ValueError:
        st = {}
    if st.get("day") != day:   # a new UTC day: what the feed counted so far belongs to yesterday (first run: to today)
        st = {"day": day, "base": 0, "seen": feed.n_trades if st.get("day") else 0}
    seen = st.get("seen", 0)
    n = st.get("base", 0) + (feed.n_trades - seen if feed.n_trades >= seen else feed.n_trades)   # < seen: restarted
    st["base"], st["seen"] = n, feed.n_trades
    store.set_state(con, "trades_day", json.dumps(st))
    return n


async def run(con, log=print, refresh_s=60, new_tokens=False, migrations=True, stop=None):
    """The live loop: connect, subscribe, read forever; resubscribe when the watched lists change."""
    import asyncio
    import websockets
    from live import pulse, store
    backoff = 5
    flow = OrderFlowBook()
    while not (stop and stop()):
        fk = _fokus()   # 15.11. (owner switch fokus_midcap): no launch firehose, no migrations, positions + follows only
        tokens, wallets, open_tokens = wanted(fokus=fk)
        mj = _mjera(log)   # 25.11. (vlasnik: „mjerenje da”): None unless PUMP_MJERENJE_DO is set and not yet past
        new_sub = (new_tokens and not fk) or mj is not None
        only_mj = mj is not None and not (new_tokens and not fk)   # the subscription exists only for the measurement
        feed = Feed(con, followed=set(wallets), log=log, store_launches=not only_mj, mjera=mj, flow=flow)
        cur = (set(), set())
        try:
            async with websockets.connect(ws_url(), ping_interval=20, ping_timeout=20, max_queue=4096) as ws:
                backoff = 5
                if fk and (new_tokens or migrations):
                    log("live: fokus midcap: bez novih pump.fun lansiranja i migracija; pratim samo otvorene pozicije "
                        "i novčanike koje igrači prate")
                if mj is not None:
                    log("pump mjerenje: uključeno do " + time.strftime("%d.%m.%Y. %H:%M UTC", time.gmtime(mj.dl))
                        + ("; nova lansiranja samo u bazu mjerenja (ne u skenere ni kandidate)" if only_mj else
                           "; nova lansiranja i u bazu mjerenja"))
                if new_sub:   # every new pump.fun launch (free): on by default since 10.11. (run_live.new_tokens_on)
                    await ws.send(json.dumps({"method": "subscribeNewToken"}))
                if migrations and not fk:   # tokens that bonded (graduated to PumpSwap): free, and these are the ones worth a look
                    await ws.send(json.dumps({"method": "subscribeMigration"}))
                for m in subscribe_msgs(tokens, wallets, cur):
                    await ws.send(json.dumps(m))
                cur = (set(tokens), set(wallets))
                _guarded(log, orderflow.follow, con, flow, tokens, time.time())
                store.set_state(con, "connected_ts", int(time.time()))
                store.set_state(con, "subscribed", json.dumps({"tokens": len(tokens), "wallets": len(wallets)}))
                con.commit()
                log(f"live: spojen na PumpPortal, pratim {len(tokens)} tokena i {len(wallets)} novčanika"
                    + ("" if os.environ.get("PUMPPORTAL_API_KEY") else
                       " (BEZ PUMPPORTAL_API_KEY: samo novi tokeni; kupnje/prodaje traže ključ s 0.02 SOL)"))
                last_refresh = last_prune = last_check = time.time()
                over_budget = False
                hot = set()                      # tokens dropped today for being too busy (not our positions)
                hour_start, hour_base = time.time(), 0   # hourly slice of the day budget: spread the learning over the day
                unfunded_since = None   # 6.11.: PumpPortal checks the key's SOL when CONNECTING; after a top-up the
                while not (stop and stop()):   # old socket stays "unfunded" forever, so reconnect every 5 minutes
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=5)
                        feed.take(raw)
                    except asyncio.TimeoutError:
                        pass
                    now = time.time()
                    if mj is not None:
                        try:
                            mj.flush(now)
                            if not mj.active(now):   # the deadline passed: stop recording, drop the extra subscription
                                mj.close()
                                feed.mjera, mj = None, None
                                if only_mj:
                                    await ws.send(json.dumps({"method": "unsubscribeNewToken"}))
                                log("pump mjerenje: rok istekao; bilježenje i pretplata na nova lansiranja ugašeni")
                        except Exception as e:  # noqa: BLE001 - never stops the feed
                            log(f"pump mjerenje: {type(e).__name__}: {str(e)[:80]}")
                    try:
                        if feed.flush(now):
                            store.set_state(con, "last_trade_ts", int(now))
                            con.commit()
                        if now - last_check >= 2:
                            last_check = now
                            pulse.check_dumps(con, open_tokens, now)
                    except sqlite3.OperationalError as e:   # busy database: skip this pass, never die
                        log(f"live: baza zauzeta ({str(e)[:60]}), preskačem prolaz")
                        try:
                            con.rollback()
                        except sqlite3.Error:
                            pass
                        await asyncio.sleep(1)
                        continue
                    if now - last_refresh >= refresh_s:
                        last_refresh = now
                        if _fokus() != fk:   # the owner flipped fokus_midcap: reconnect with the other subscription
                            log("live: prekidač fokus_midcap promijenjen, spajam se ponovno")
                            break
                        tokens, wallets, open_tokens = wanted(fokus=fk)
                        day_n = _day_count(con, feed, now)
                        mins = max(1.0, refresh_s / 60)   # per_token counts cover one refresh interval
                        for m, c in feed.per_token.items():
                            if c / mins > HOT_PER_MIN and m not in open_tokens and m not in hot:
                                hot.add(m)
                                log(f"live: {m[:8]}… {c:.0f} tradeova u minuti, prevruć i skup: isključen do ponoći")
                        feed.per_token = {}
                        if now - hour_start >= 3600:
                            hour_start, hour_base = now, day_n
                        hour_cap = MAX_TRADES_DAY / 24
                        tokens = [t for t in tokens if t not in hot or t in open_tokens]
                        if MAX_TRADES_DAY <= 0:   # Jure 6.11.: "1 SOL dnevno je previše": token trades off, wallets stay
                            tokens = []
                        elif day_n - hour_base >= hour_cap and not over_budget:   # this hour's slice spent: positions only
                            tokens = sorted(open_tokens)
                        elif day_n >= MAX_TRADES_DAY:   # budget for today spent: only open positions keep their feed
                            if not over_budget:
                                log(f"live: {day_n} tradeova danas, dnevni strop {MAX_TRADES_DAY} potrošen; do ponoći "
                                    "UTC pratim samo otvorene pozicije i novčanike")
                            over_budget = True
                            tokens = sorted(open_tokens)
                        elif over_budget:
                            over_budget = False
                            log("live: novi dan, živi tok tokena ponovno uključen")
                        feed.followed = set(wallets)
                        if feed.balance_error:   # the key had no SOL: once it is funded, resubscribe everything
                            feed.balance_error = False
                            cur = (set(), set())
                            unfunded_since = unfunded_since or now
                            if now - unfunded_since >= RECONNECT_UNFUNDED_S:
                                log("live: ključ bez SOL-a, spajam se ponovno (saldo se provjerava pri spajanju)")
                                break
                        else:
                            unfunded_since = None
                        for m in subscribe_msgs(tokens, wallets, cur):
                            await ws.send(json.dumps(m))
                        cur = (set(tokens), set(wallets))
                        _guarded(log, orderflow.follow, con, flow, tokens, now)
                        store.set_state(con, "subscribed", json.dumps({"tokens": len(tokens), "wallets": len(wallets)}))
                        store.set_state(con, "counts", json.dumps({"trades": feed.n_trades, "launches": feed.n_launches}))
                        con.commit()
                    if now - last_prune >= 600:
                        last_prune = now
                        store.prune(con, int(now))
                        con.commit()
                        log(f"live: {feed.n_trades} tradeova i {feed.n_launches} novih tokena od spajanja; "
                            f"pratim {len(tokens)} tokena i {len(wallets)} novčanika")
        except Exception as e:  # noqa: BLE001 - network or database: back off and reconnect, never exit
            try:
                feed.flush(force=True)
            except Exception:  # noqa: BLE001
                pass
            log(f"live: {type(e).__name__}: {str(e)[:120]}; ponovno za {backoff} s")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)
        finally:
            if mj is not None:   # what is buffered goes to the measurement's database before a reconnect
                mj.close()
