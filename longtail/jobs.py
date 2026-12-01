"""The one long-running loop of the hackathon data collection (run_longtail.py jobs), with its call budget.

Owner, 1.12.2026: "iskoristi ključ do kraja, prikupi što više podataka" (plan A + B + C approved).
The hackathon key (LONGTAIL_CG_KEY: 500,000 calls to 31.12., 500 a minute) is spent like this:

  live   (all day)   discovery of graduations (pump.fun every minute, letsbonk / bags every 5 min), re-reads, the
                     7-day hourly path, and per live pool: snipers + 1-second candles at 35 min, minute candles of
                     the first 6 h at 6 h, holder counts at 24 h; trending pools every 10 min.          ~6k a day
  wallet (all day)   MemeSonar wallets, labelled cg_hackathon (longtail/wallets.py): PnL of top traders for every
                     midcap pump and every graduation that reached 2x, trades around each pump.     WALLET_DAY a day
  hist   (01-06 CET) history: graduations of every launchpad hour by hour back to HIST_SINCE, each with its hourly
                     path, its first 6 h in minutes and (under 30 days) its holder counts.   HIST_NIGHT a night
Everything stops at STOP_AT calls used this month (read from /key every hour), keeping a reserve for the demo.
"""
import os
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from longtail import collect, deep, store
from longtail import gecko as G
from longtail import wallets

ZG = ZoneInfo("Europe/Zagreb")
STOP_AT = int(os.environ.get("LONGTAIL_STOP_AT", "450000"))
HIST_NIGHT = int(os.environ.get("LONGTAIL_HIST_NIGHT", "25000"))
WALLET_DAY = int(os.environ.get("LONGTAIL_WALLET_DAY", "8000"))
HIST_SINCE = os.environ.get("LONGTAIL_HIST_SINCE", "2026-09-01")
OTHER_DEXES = ("raydium", "meteora-damm-v2")   # letsbonk / bags graduations (collect.LAUNCHPADS)


class Budget:
    def __init__(self, con, gk):
        self.con, self.gk = con, gk
        self.job = "live"
        gk.on_call = self._count
        self.used_month = None
        self._checked = 0

    def _count(self, _path):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.con.execute("INSERT INTO calls VALUES (?,?,1) ON CONFLICT(day, job) DO UPDATE SET n = n + 1",
                         (day, self.job))

    def today(self, job):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        r = self.con.execute("SELECT n FROM calls WHERE day=? AND job=?", (day, job)).fetchone()
        return r[0] if r else 0

    def night_used(self):
        """hist calls since the start of the current Zagreb night window."""
        z = datetime.now(ZG)
        start = z.replace(hour=1, minute=0, second=0, microsecond=0)
        day = start.astimezone(timezone.utc).strftime("%Y-%m-%d")
        r = self.con.execute("SELECT SUM(n) FROM calls WHERE job='hist' AND day>=?", (day,)).fetchone()
        return r[0] or 0

    def check(self):
        if time.time() - self._checked < 3600 and self.used_month is not None:
            return
        self._checked = time.time()
        job, self.job = self.job, "meta"
        try:
            k = G.key_usage(self.gk)
            self.used_month = int(k.get("current_total_monthly_calls") or 0)
            store.kv_set(self.con, "key_usage", k)
        except Exception as e:  # noqa: BLE001
            print("key check failed:", e, flush=True)
        finally:
            self.job = job

    def stopped(self):
        return self.used_month is not None and self.used_month >= STOP_AT


def night():
    return 1 <= datetime.now(ZG).hour < 6


def live_deep(con, gk, now):
    """Deep reads for pools we saw being born (first seen within an hour of creation)."""
    q = lambda sql, *a: con.execute(sql, a).fetchall()  # noqa: E731
    young = "first_seen_ts - created_ts < 3600 AND fdv0 >= 20000"
    for r in q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND created_ts > ? AND pool NOT IN "
               "(SELECT pool FROM snipers)", now - 35 * 60, now - 20 * 3600):
        deep.snipers(con, gk, r["pool"])
        deep.seconds(con, gk, r["pool"])
    for r in q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND pool NOT IN (SELECT pool FROM early)",
               now - 6 * 3600 - 300):
        deep.early(con, gk, r["pool"])
    for r in q(f"SELECT pool FROM pools WHERE {young} AND created_ts <= ? AND created_ts > ? AND pool NOT IN "
               "(SELECT pool FROM holders)", now - 24 * 3600, now - 6 * 86400):
        deep.holders(con, gk, r["pool"])
    con.commit()


def hist_step(con, gk, rpc, log):
    """One hour of history for one launchpad (round robin), then the paths and deep reads of what it found."""
    since_h = int((time.time() - datetime.fromisoformat(HIST_SINCE).replace(tzinfo=timezone.utc).timestamp()) / 3600)
    dexes = ("pumpswap",) + OTHER_DEXES
    turn = int(store.kv_get(con, "hist:turn", 0))
    dex = dexes[turn % len(dexes)]
    store.kv_set(con, "hist:turn", turn + 1)
    h = int(store.kv_get(con, f"hist:{dex}", 168))
    if h < since_h:
        collect.backfill(con, gk, None, h, h + 1, pages=10, log=lambda *_: None, dex=dex, finish=False)
        store.kv_set(con, f"hist:{dex}", h + 1)
    collect.finalize(con, gk, limit=60)
    collect.set_grad_price(con)
    for r in con.execute("SELECT pool FROM pools WHERE fdv0 >= 20000 AND created_ts < ? AND pool NOT IN "
                         "(SELECT pool FROM early) LIMIT 60", (int(time.time() - 7 * 3600),)).fetchall():
        deep.early(con, gk, r["pool"])
    for r in con.execute("SELECT pool FROM pools WHERE fdv0 >= 20000 AND created_ts > ? AND created_ts < ? AND pool "
                         "NOT IN (SELECT pool FROM holders) LIMIT 60",
                         (int(time.time() - 29 * 86400), int(time.time() - 86400))).fetchall():
        deep.holders(con, gk, r["pool"])
    con.commit()
    if h % 24 == 0:
        log(f"hist {dex}: {h} h back, calls this night {gk.calls}")
    return h < since_h


def wallet_step(con, icon, gk):
    """Pump events: PnL of top traders + trades around the jump; graduations that reached 2x: PnL."""
    wallets.ensure(icon)
    grads = [r["token"] for r in con.execute(
        "SELECT token FROM pools WHERE price0 > 0 AND peak / price0 >= 2 AND created_ts < ? ORDER BY created_ts DESC "
        "LIMIT 200", (int(time.time() - 86400),))]
    for tok in wallets.due_pnl_tokens(icon, extra=grads, limit=10):
        wallets.pnl(icon, gk, tok)
    for ev in wallets.due_events(icon, limit=3):
        wallets.event_trades(icon, gk, ev["eid"], ev["token"], ev["t0"])


def run(gk, rpc, log=print):
    con = store.connect()
    b = Budget(con, gk)
    icon = None
    try:
        from insajderi import store as istore
        icon = istore.connect()
        icon.row_factory = __import__("sqlite3").Row
    except Exception as e:  # noqa: BLE001  the collector runs without MemeSonar's wallet DB (e.g. a judge's machine)
        log("insajderi.db not available, wallet part off:", e)
    nxt = {}

    def due(name, every):
        now = time.time()
        if now >= nxt.get(name, 0):
            nxt[name] = now + every
            return True
        return False

    while True:
        now = time.time()
        try:
            b.check()
            if b.stopped():
                log(f"budget: {b.used_month} calls used >= {STOP_AT}, collection paused")
                time.sleep(3600)
                continue
            b.job = "live"
            if due("discover", 60):
                n = collect.discover(con, gk, rpc, now, pages=1)
                if due("discover_other", 300):
                    for dex in OTHER_DEXES:
                        n += collect.discover(con, gk, rpc, now, pages=1, dex=dex)
                if n:
                    log(time.strftime("%H:%M:%S"), "new graduations:", n)
            if due("refresh", 300):
                collect.refresh(con, gk, now)
            if due("finalize", 3600):
                collect.finalize(con, gk, now)
            if due("deep", 300):
                live_deep(con, gk, now)
            if due("trending", 600):
                deep.trending_snap(con, gk, now)
            if icon is not None and due("wallet", 900) and b.today("wallet") < WALLET_DAY:
                b.job = "wallet"
                wallet_step(con, icon, gk)
            if night() and b.night_used() < HIST_NIGHT:
                b.job = "hist"
                hist_step(con, gk, rpc, log)
                con.commit()
                continue          # history runs back to back inside the window
        except Exception as e:  # noqa: BLE001  a bad answer must not stop a two-week collection
            log("error:", repr(e)[:300])
        con.commit()
        time.sleep(5)
