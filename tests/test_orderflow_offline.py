"""Order flow metrics (orderflow/) and their place in the live feed. Offline."""
import asyncio
import json
import os
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from live import pumpportal, store as live_store
from orderflow import store
from orderflow.metrics import OrderFlowBook, TokenOrderFlow, Trade

NOW = 1_800_000_000


def trade(sec_ago, side, sol, wallet="w", price=1.0, mcap=1000.0, sig=None):
    return Trade(NOW - sec_ago, side, sol, wallet, price, mcap, sig or f"{sec_ago}{side}{sol}{wallet}")


def message(sig, side="buy", mint="M", sol=1.0, wallet="w", tokens=10.0):
    return json.dumps({"signature": sig, "mint": mint, "traderPublicKey": wallet, "txType": side, "solAmount": sol,
                       "tokenAmount": tokens, "marketCapSol": 1000, "pool": "pump-amm"})


class Metrics(unittest.TestCase):
    def flow(self, *trades, **k):
        f = TokenOrderFlow(**k)
        for t in trades:
            f.add(t)
        return f.metrics(NOW)

    def test_volumes_delta_and_imbalance(self):
        m = self.flow(trade(600, "buy", 3), trade(300, "sell", 1, price=1.02))
        self.assertEqual((m.buy_vol, m.sell_vol, m.cvd, m.imbalance, m.trades, m.span_s), (3, 1, 2, 0.5, 2, 600))
        self.assertEqual(m.price_chg, 0.02)

    def test_the_window_forgets_by_time_and_by_count(self):
        self.assertEqual(self.flow(trade(900, "buy", 5), trade(899, "buy", 1)).buy_vol, 1)
        self.assertEqual(self.flow(*(trade(500 - i, "buy", 1) for i in range(400))).trades, 300)
        self.assertIsNone(self.flow(trade(901, "buy", 5)))
        self.assertIsNone(self.flow())

    def test_unique_buyers_of_two_minutes(self):
        m = self.flow(trade(121, "buy", 1, "old"), trade(100, "buy", 1, "a"), trade(50, "buy", 2, "a"),
                      trade(20, "buy", 1, "b"), trade(10, "sell", 1, "c"))
        self.assertEqual(m.unique_buyers, 2)

    def test_absorption_needs_volume_and_a_still_price(self):
        still = lambda sol, end, **k: self.flow(trade(60, "sell", sol / 2, **k), trade(5, "sell", sol / 2, price=end, **k)).absorption
        self.assertEqual(still(10, 1.0), 1.0)                 # 1 % of the market cap sold, the price did not move
        self.assertEqual(still(10, 0.975), 0.5)
        self.assertEqual(still(10, 0.90), 0.0)
        self.assertEqual(still(1, 1.0), 0.1)                  # hardly any volume
        self.assertIsNone(still(10, 1.0, mcap=None))
        self.assertIsNone(self.flow(trade(5, "buy", 10)).absorption)   # one trade has no price move

    def test_the_same_trade_twice_and_zero_volume(self):
        self.assertEqual(self.flow(trade(9, "buy", 1, sig="x"), trade(9, "buy", 1, sig="x")).trades, 1)
        self.assertEqual(self.flow(trade(9, "buy", 0)).imbalance, 0.0)


class InTheFeed(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.con = live_store.connect(os.path.join(t.name, "hype.db"))
        self.addCleanup(self.con.close)
        self.book = OrderFlowBook()
        self.book.follow(["M"])
        self.feed = pumpportal.Feed(self.con, log=lambda *_: None, flow=self.book)

    def rows(self):
        return self.con.execute("SELECT mint, minute, trades, buy_vol FROM orderflow_metrics ORDER BY minute").fetchall()

    def test_every_trade_updates_one_row_a_minute(self):
        minute = NOW // 60 * 60
        for i, ts in enumerate((minute, minute + 30, minute + 60)):
            self.feed.take(message(f"s{i}"), ts)
            self.feed.flush(ts, force=True)
        self.assertEqual(self.rows(), [("M", minute, 2, 2.0), ("M", minute + 60, 3, 3.0)])
        self.assertEqual(store.latest(self.con, "M", minute + 61).trades, 3)
        self.assertIsNone(store.latest(self.con, "M", minute + 600))      # old numbers are not the present

    def test_a_followed_wallets_trade_of_another_token_is_not_its_order_flow(self):
        self.feed.take(message("s", mint="OTHER"), NOW)
        self.feed.flush(NOW, force=True)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM live_trades").fetchone()[0], 1)

    def test_a_busy_database_loses_nothing(self):
        real, self.feed.con = self.feed.con, BusyOnce(self.feed.con)
        self.feed.take(message("s"), NOW)
        self.assertEqual(self.feed.flush(NOW, force=True), 0)
        self.assertEqual(self.rows(), [])
        self.feed.flush(NOW + 2, force=True)
        self.feed.con = real
        self.assertEqual([r[2] for r in self.rows()], [1])

    def test_the_window_is_filled_after_a_restart(self):
        self.feed.take(message("s1"), NOW - 60)
        self.feed.take(message("old"), NOW - 1000)
        self.feed.flush(NOW, force=True)
        book = OrderFlowBook()
        store.follow(self.con, book, ["M"], NOW)
        self.assertEqual(book.pending(NOW)["M"].trades, 1)
        self.assertEqual(book.follow(["M"]), set())                       # a reconnect keeps the window
        book.follow([])
        self.assertEqual((book.tokens, book.pending(NOW)), ({}, {}))

    def test_a_followed_wallets_trades_from_before_do_not_fill_the_window(self):
        for i in range(3):                                                # the wallet buys, then we follow the token
            self.feed.take(message(f"w{i}", mint="N", sol=5.0), NOW - 60 + i)
        self.feed.flush(NOW - 50, force=True)
        store.follow(self.con, self.book, ["M", "N"], NOW)
        self.assertIsNone(self.book.tokens["N"].metrics(NOW))
        self.feed.take(message("s", "sell", mint="N", sol=5.0), NOW)
        self.feed.flush(NOW, force=True)
        self.assertEqual(store.latest(self.con, "N", NOW)[1:7], (1, 0, 0.0, 5.0, -5.0, -1.0))
        book = OrderFlowBook()                                            # a restart: only what the window had
        store.follow(self.con, book, ["N"], NOW + 30)
        self.assertEqual([t.sig for t in book.tokens["N"].trades], ["s"])
        self.con.execute("DELETE FROM orderflow_metrics")
        book = OrderFlowBook()
        store.follow(self.con, book, ["N"], NOW + 30)
        self.assertEqual(len(book.tokens["N"].trades), 0)

    def stored(self):
        return self.con.execute("SELECT COUNT(*) FROM live_trades").fetchone()[0]

    def test_a_broken_order_flow_never_costs_a_trade(self):
        said = []
        self.feed.log = said.append
        for n, name in enumerate(("add", "pending"), 1):
            with mock.patch.object(self.book, name, side_effect=ZeroDivisionError), \
                    mock.patch.object(pumpportal, "_LAST_FLOW_LOG", [0.0]):
                self.feed.take(message(f"s{n}"), NOW + n)
                self.assertEqual(self.feed.flush(NOW + n, force=True), 1)
                self.feed.take(message(f"t{n}"), NOW + n)
                self.assertEqual(self.feed.flush(NOW + n, force=True), 1)
            self.assertEqual((self.stored(), self.feed.trades, self.con.in_transaction), (2 * n, [], False))
            self.assertEqual(len(said), n)                                # one line a minute, not one a trade
        self.feed.take(message("ok"), NOW + 9)
        self.feed.flush(NOW + 9, force=True)
        self.assertEqual(self.rows()[-1][2], 3)                           # what could not be written waited

    def test_a_broken_table_never_costs_a_trade(self):
        self.con.execute("DROP TABLE orderflow_metrics")
        self.con.execute("CREATE TABLE orderflow_metrics (x)")
        for i in range(3):
            self.feed.take(message(f"s{i}"), NOW + i)
            self.assertEqual(self.feed.flush(NOW + i, force=True), 1)
        self.assertEqual((self.stored(), self.con.in_transaction), (3, False))

    def test_the_loop_stays_connected_with_a_broken_order_flow(self):
        """The real run() on a made-up socket: one connection, every trade stored, the dump check still runs."""
        seen, left = {"connects": 0, "checks": 0}, [message(f"r{i}") for i in range(30)]

        class Socket:
            async def __aenter__(self):
                seen["connects"] += 1
                return self

            async def __aexit__(self, *a):
                return False

            async def send(self, _m):
                pass

            async def recv(self):
                await asyncio.sleep(0.1)
                return left.pop() if left else "{}"
        ws = mock.Mock(connect=lambda *a, **k: Socket())

        def check(*_a):
            seen["checks"] += 1
        with mock.patch.dict("sys.modules", {"websockets": ws}), mock.patch.object(pumpportal, "_fokus", lambda: False), \
                mock.patch.object(pumpportal, "wanted", lambda **k: (["M"], [], {"M"})), \
                mock.patch.object(pumpportal, "_mjera", lambda log: None), \
                mock.patch("live.pulse.check_dumps", check), \
                mock.patch.object(store, "refill", side_effect=RuntimeError), \
                mock.patch.object(OrderFlowBook, "pending", side_effect=ZeroDivisionError):
            end = time.time() + 5
            asyncio.run(pumpportal.run(self.con, log=lambda *_: None, stop=lambda: time.time() > end))
        self.assertEqual((seen["connects"], self.stored()), (1, 30))
        self.assertGreater(seen["checks"], 0)

    def test_without_a_book_the_feed_works_as_before(self):
        feed = pumpportal.Feed(self.con, log=lambda *_: None)
        feed.take(message("s"), NOW)
        self.assertEqual(feed.flush(NOW, force=True), 1)


class BusyOnce:
    """A connection whose first transaction finds the database locked."""

    def __init__(self, con):
        self.con, self.busy = con, True

    def execute(self, sql, *a):
        if self.busy and sql.startswith("BEGIN"):
            self.busy = False
            raise sqlite3.OperationalError("database is locked")
        return self.con.execute(sql, *a)

    def __getattr__(self, name):
        return getattr(self.con, name)


if __name__ == "__main__":
    unittest.main()
