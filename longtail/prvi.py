"""The first buyers of a new graduation, read free from Solana (22.12.2026; for the time after the hackathon key).

The own CoinGecko plan gives only a pool's last 300 trades, which do not reach back to the start of a busy pool, and
the Helius read has a total cap. So, soon after a graduation: the pool's signature list back to its beginning, then its
oldest successful transactions one by one until deep.FIRST_N buyers are known (firstbuyers.trades_of, the same parser
and the same meaning of "buyer" as the Helius read). Stored as fb_read src 'chain', 0 credits.

Work goes in slices of a few seconds between the collector's minute reads. What cannot be read whole (a very busy pool,
a transaction the node never gives) is left without a row: no half list is ever stored, and the Helius night read may
still take that pool inside its own caps.
"""
import time

from longtail import deep
from longtail import firstbuyers as F
from longtail import kohorta as K

SLICE_S = 8
MIN_AGE_S = 90              # the first minutes' lists are short; read before a busy pool grows a long one
MAX_AGE_S = 20 * 3600       # later the Helius night read takes over
SIG_PAGES = 12              # 1000 signatures each
TX_MAX = 120                # transactions read for one pool at most
TRIES = 4                   # an unread transaction is asked again in this many slices
TX_OPTS = {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}


class First:
    """One pool at a time, kept in memory between slices (a restart starts that pool again)."""

    def __init__(self, con, rpc):
        self.con, self.rpc = con, rpc
        self.job = None
        self.skip = {}          # pool -> not before this time (or never again in this process)

    def due(self, now):
        for pool, token, created in self.con.execute(
                "SELECT pool, token, created_ts FROM pools p WHERE p.launchpad = 'pump.fun' AND created_ts <= ? AND "
                "created_ts >= ? AND fdv0 >= 20000 AND fdv0 <= 500000 AND NOT EXISTS (SELECT 1 FROM fb_read f WHERE "
                "f.pool = p.pool) ORDER BY created_ts DESC", (int(now - MIN_AGE_S), int(now - MAX_AGE_S))).fetchall():
            if self.skip.get(pool, 0) <= now:
                return pool, token, created
        return None

    def _later(self, pool, until):
        self.skip[pool] = until
        self.job = None

    def slice(self, now, seconds=SLICE_S):
        """Work for at most about `seconds`. True when something was read."""
        if self.job is None:
            self.skip = {p: t for p, t in self.skip.items() if t > now}
            d = self.due(now)
            if d is None:
                return False
            self.job = {"pool": d[0], "token": d[1], "created": d[2], "sigs": [], "before": None, "pages": 0,
                        "listed": False, "i": 0, "n": 0, "txs": [], "fail": 0}
        j, end = self.job, K._clock() + seconds
        while K._clock() <= end:
            if not j["listed"]:
                opts = {"limit": 1000, "before": j["before"]} if j["before"] else {"limit": 1000}
                res = self._call("getSignaturesForAddress", [j["pool"], opts])
                if res is None:
                    return True
                j["pages"] += 1
                j["sigs"] += [s for s in res if s.get("signature") and s.get("err") is None
                              and j["created"] <= (s.get("blockTime") or 0) <= j["created"] + F.WINDOW_S]
                if len(res) < 1000 or (res[-1].get("blockTime") or now) < j["created"]:
                    j["listed"] = True
                    j["sigs"].reverse()        # oldest first
                elif j["pages"] >= SIG_PAGES:
                    self._later(j["pool"], now + MAX_AGE_S)
                    return True
                else:
                    j["before"] = res[-1]["signature"]
                continue
            if j["i"] >= len(j["sigs"]):       # the whole list is read and fewer than FIRST_N bought
                if now < j["created"] + F.WINDOW_S + 60:
                    self._later(j["pool"], j["created"] + F.WINDOW_S + 60)    # its 30 minutes are not over
                else:
                    self._store(now)
                return True
            if j["n"] >= TX_MAX:
                self._later(j["pool"], now + MAX_AGE_S)
                return True
            tx = self._call("getTransaction", [j["sigs"][j["i"]]["signature"], TX_OPTS])
            if tx is None:
                return True
            j["i"], j["n"], j["fail"] = j["i"] + 1, j["n"] + 1, 0
            j["txs"] += F.trades_of([tx], j["token"], j["pool"], j["created"])
            if len(deep.first_buys(j["txs"])) >= deep.FIRST_N:
                self._store(now)
                return True
        return True

    def _call(self, method, params):
        res = self.rpc.call(method, params)
        if res is None:
            self.job["fail"] += 1
            if self.job["fail"] >= TRIES:      # that pool waits an hour; the others go on
                self._later(self.job["pool"], time.time() + 3600)
        return res

    def _store(self, now):
        j, fb = self.job, deep.first_buys(self.job["txs"])
        self.con.executemany("INSERT OR IGNORE INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                             [(j["pool"], t[0], t[1], t[2], "buy", None, t[5], t[6]) for t in fb])
        self.con.execute("INSERT OR REPLACE INTO fb_read VALUES (?,?,?,?,?,?,?)",
                         (j["pool"], "chain", "ok" if fb else "empty", len(fb), j["pages"], 0, int(now)))
        self.con.commit()
        self.job = None
