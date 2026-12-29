"""28.12.: who starts more of the trading (makrosit/hltok.py), one row an hour from the live trades. No network."""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import hltok as T  # noqa: E402

H = 3600
NOW = 1_798_000_000 // H * H + 600
USERS = ["0x" + "a" * 40, "0x" + "b" * 40]


def msg(*trades, channel="trades"):
    return json.dumps({"channel": channel, "data": [{"coin": c, "side": s, "px": str(p), "sz": str(z), "time": int(t * 1000), "hash": "0x0", "tid": 1,
                                                     "users": USERS} for c, s, p, z, t in trades]})


class Parse(unittest.TestCase):
    def test_side_hour_and_dollars(self):
        r = T.parse(msg(("BTC", "B", 50000, .1, NOW), ("BTC", "A", 50000, .2, NOW - H), ("@142", "B", 50000, 1, NOW)))
        self.assertEqual([x[:4] for x in r], [(NOW // H * H, "BTC", "B", 5000.0), (NOW // H * H - H, "BTC", "A", 10000.0),
                                              (NOW // H * H, "BTC/spot", "B", 50000.0)])
        self.assertEqual([x[4] for x in r], [hash(USERS[0]), hash(USERS[1]), hash(USERS[0])])      # the one who did not want to wait

    def test_everything_else_is_nothing(self):
        for m in (msg(channel="pong"), '{"channel":"subscriptionResponse","data":{"method":"subscribe"}}', "[]", '{"channel":"trades","data":null}',
                  '{"channel":"trades","data":[{"coin":"BTC","side":"B"}]}', msg(("BTC", "X", 1, 1, NOW)), msg(("BTC", "B", 1e9, 1e9, NOW)), msg(("BTC", "B", 0, 1, NOW))):
            self.assertEqual(T.parse(m), [], m)

    def test_the_snapshot_of_a_new_subscription_is_not_counted_again(self):
        m = msg(("BTC", "B", 50000, .1, NOW - 5), ("BTC", "B", 50000, .1, NOW + 1))
        self.assertEqual(len(T.parse(m, NOW * 1000)), 1)


class Store(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.executescript(T.SCHEMA)
        self.addCleanup(self.con.close)

    def hours(self, coin, buy, sell, n=24, secs=3600, frm=1, top=.1):
        h0 = NOW // H * H
        T.flush(self.con, {(h0 - k * H, coin): (buy, sell, 1, 1, 50, top) for k in range(frm, frm + n)}, {h0 - k * H: secs for k in range(frm, frm + n)})

    def test_two_writes_of_an_hour_add_up_and_seconds_never_pass_the_hour(self):
        for _ in range(2):
            T.flush(self.con, {(0, "BTC"): (1.0, 2.0, 1, 2, 7, .4)}, {0: 3000})
        self.assertEqual(self.con.execute("SELECT * FROM tok_h").fetchall(), [(0, "BTC", 2.0, 4.0, 2, 4, 7, .4)])
        self.assertEqual(self.con.execute("SELECT secs FROM tok_cov").fetchone()[0], 3600)

    def test_who(self):
        self.hours("BTC", 6e6, 4e6)
        x = T.who(self.con, "BTC", NOW)
        self.assertEqual((round(x["buyers"], 3), x["side"]), (.6, 1))
        self.assertIsNone(T.who(self.con, "WIF", NOW))                      # never traded
        self.hours("DOGE", 5.1e6, 4.9e6)
        self.assertEqual(T.who(self.con, "DOGE", NOW)["side"], 0)
        for buy, side, word in ((5.26e6, 1, 53), (5.24e6, 0, 52), (4.74e6, -1, 47), (4.76e6, 0, 48)):       # the word follows the number the page prints
            self.con.execute("DELETE FROM tok_h WHERE coin='SPX'")
            self.hours("SPX", buy, 1e7 - buy)
            x = T.who(self.con, "SPX", NOW)
            self.assertEqual((x["side"], round(100 * x["buyers"])), (side, word))
        self.hours("PNUT", 6e4, 4e4)
        self.assertIsNone(T.who(self.con, "PNUT", NOW))                     # a few accounts are not "the buyers"

    def test_one_account_is_not_the_buyers(self):
        self.hours("TRUMP", 6e6, 4e6, top=.8)
        self.assertIsNone(T.who(self.con, "TRUMP", NOW))

    def test_half_heard_says_nothing(self):
        self.hours("BTC", 6e6, 4e6, secs=2000)
        self.assertIsNone(T.who(self.con, "BTC", NOW))

    def test_only_finished_hours_and_no_table_is_no_error(self):
        self.hours("BTC", 6e6, 4e6)
        self.hours("BTC", 9e9, 0, n=1, frm=0)                               # the hour that still runs
        self.assertAlmostEqual(T.who(self.con, "BTC", NOW)["buyers"], .6)
        empty = sqlite3.connect(":memory:")
        self.addCleanup(empty.close)
        self.assertIsNone(T.who(empty, "BTC", NOW))
        self.assertIsNone(T.since(empty))


class FakeWS:
    def __init__(self, script):
        self.script, self.sent, self.closed = list(script), [], False

    def send(self, m):
        self.sent.append(m)

    def recv(self):
        x = self.script.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    def close(self):
        self.closed = True


class Loop(unittest.TestCase):
    def test_listens_and_comes_back_after_an_error(self):
        t, stop, sums = [float(NOW)], threading.Event(), T.Sums()

        def clock():
            t[0] += 4
            return t[0]
        conns = [FakeWS([msg(("BTC", "B", 50000, 1, NOW + 60)), ConnectionError("x")]), FakeWS([TimeoutError()])]
        stop.wait = lambda s=None: False
        made = []

        def connect(url):
            self.assertEqual(url, T.URL)
            made.append(conns[len(made)])
            return made[-1]
        T.listen(sums, stop, coins=("BTC", "@142"), connect=connect, log=None, clock=clock, max_conns=2)
        self.assertEqual(len(made), 2)
        self.assertTrue(all(c.closed for c in made))
        self.assertEqual([json.loads(m)["subscription"]["coin"] for m in made[0].sent], ["BTC", "@142"])
        s, c = sums.take()
        self.assertEqual(s, {(NOW // H * H, "BTC"): (50000.0, 0.0, 1, 0, 1, 1.0)})
        self.assertGreater(sum(c.values()), 0)

    def test_a_trade_from_before_the_connection_is_not_counted_again(self):
        """28.12. (check): every new subscription begins with the last trades, also with those the connection before it has already counted."""
        t, stop, sums = [float(NOW)], threading.Event(), T.Sums()

        def clock():
            t[0] += 4
            return t[0]
        stop.wait = lambda s=None: False
        old, new, later = ("BTC", "B", 50000, 1, NOW - 100), ("BTC", "B", 50000, 2, NOW + 12), ("BTC", "A", 50000, 1, NOW + 200)
        conns = [FakeWS([msg(old, new), ConnectionError("x")]), FakeWS([msg(new, later), ConnectionError("x")])]
        T.listen(sums, stop, coins=("BTC",), connect=lambda url: conns.pop(0), log=None, clock=clock, max_conns=2)
        self.assertEqual(sums.take()[0][NOW // H * H, "BTC"][:4], (100000.0, 50000.0, 1, 1))

    def test_a_locked_database_loses_nothing(self):
        sums = T.Sums()
        sums.add([(0, "BTC", "B", 6.0, 1)])
        s, c = sums.take()
        sums.add([(0, "BTC", "A", 2.0, 2)])
        sums.back(s, c)
        self.assertEqual(sums.take()[0], {(0, "BTC"): (6.0, 2.0, 1, 1, 2, .75)})

    def test_accounts_live_as_long_as_their_hour(self):
        sums = T.Sums()
        sums.add([(0, "BTC", "B", 6.0, 1)])
        sums.take()
        sums.add([(0, "BTC", "A", 2.0, 2)])
        self.assertEqual(sums.take()[0][(0, "BTC")][4:], (2, .75))                # the whole hour, not only the last minute
        sums.add([(H, "BTC", "A", 2.0, 2)])
        s, c = sums.take()
        sums.back(s, c)                                                           # the write at the turn of the hour failed
        sums.add([(0, "BTC", "B", 1.0, 1)])                                       # and one trade of the old hour came late
        self.assertEqual(sums.take()[0][(0, "BTC")][4:], (2, 7 / 9))              # its accounts are still known, so it is not "one account made it all"
        sums.add([(2 * H, "BTC", "A", 2.0, 2)])
        sums.take()
        self.assertEqual(set(sums.a), {(H, "BTC"), (2 * H, "BTC")})

    def test_run_writes_and_stops(self):
        d = tempfile.mkdtemp()
        stop = threading.Event()
        old, T.listen = T.listen, lambda sums, stop, **k: (sums.add([(NOW // H * H, "BTC", "B", 7.0, 1)]), sums.connected(NOW, NOW + 60), stop.set())
        try:
            T.run(os.path.join(d, "m.db"), log=None, stop=stop, flush_s=5)
        finally:
            T.listen = old
        con = sqlite3.connect(os.path.join(d, "m.db"))
        self.assertEqual(con.execute("SELECT coin, buy_usd FROM tok_h").fetchall(), [("BTC", 7.0)])
        con.close()

    def test_no_address_is_ever_kept(self):
        sums = T.Sums()
        sums.add(T.parse(msg(("BTC", "B", 50000, 1, NOW), ("BTC", "A", 50000, 1, NOW))))
        con = sqlite3.connect(":memory:")
        con.executescript(T.SCHEMA)
        T.flush(con, *sums.take())
        rows = con.execute("SELECT * FROM tok_h").fetchall()
        con.close()
        self.assertEqual(rows, [(NOW // H * H, "BTC", 50000.0, 50000.0, 1, 1, 2, .5)])
        self.assertNotIn("0xa", str(sums.a))


class Page(unittest.TestCase):
    """The part "Tko pokreće trgovanje" of the section "Tko gura cijenu" (ui/makro_tok.py)."""

    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.executescript(T.SCHEMA)
        self.addCleanup(self.con.close)

    def day(self, coin, buyers, usd=1e7, top=.1):
        h0 = NOW // H * H
        T.flush(self.con, {(h0 - k * H, coin): (usd * buyers, usd * (1 - buyers), 9, 9, 50, top) for k in range(1, 25)}, {h0 - k * H: 3600 for k in range(1, 25)})

    def words(self, lang="hr"):
        import re
        from ui import makro_tok as U
        return re.sub(r"\s+", " ", re.sub(r"<style>.*?</style>|<[^>]+>", " ", U.html(lang, T.view(self.con, NOW)), flags=re.S)).replace("\u00a0", " ").strip()

    def test_the_answer_first_and_the_numbers_closed(self):
        from ui import makro_tok as U
        for c, b in (("BTC", .56), ("ETH", .51), ("SOL", .45), ("kPEPE", .60)):
            self.day(c, b)
        self.day("TRUMP", .7, top=.8)                       # one account
        self.day("BTC/spot", .9)                            # collected, never shown
        w = self.words()
        self.assertTrue(w.startswith("Tko pokreće trgovanje U zadnja 24 sata na jednoj velikoj burzi više su trgovanja kod Bitcoina i PEPE\u2011a pokrenuli kupci, a kod Solane prodavači. "
                                     "Kod Ethereuma je podjednako. Kod nekih meme tokena ondje trguje premalo ljudi"), w)
        self.assertNotIn("TRUMP", w)
        self.assertNotIn("spot", w)
        self.assertIn("kupci 56 %, promet 240,0 mil. $", w)
        h = U.html("hr", T.view(self.con, NOW))
        self.assertLess(h.index("pokrenuli kupci"), h.index("<details"))
        self.assertLess(h.index("<details"), h.index("kupci 56"))
        self.assertIn("In the last 24 hours, on one large exchange, buyers started more of the trading in Bitcoin and PEPE, and sellers in Solana. In Ethereum it was about even.",
                      self.words("en"))
        self.assertNotRegex(self.words("en"), "[čćšžđ]")

    def test_it_never_says_what_that_means_for_the_price(self):
        self.day("BTC", .56)
        for lang, x in (("hr", "Što to znači za cijenu, još ne znamo"), ("en", "What it means for the price, we do not know yet")):
            self.assertIn(x, self.words(lang))

    def test_before_the_first_day_and_before_the_first_hour(self):
        from ui import makro_tok as U
        self.assertEqual(U.html("hr", T.view(self.con, NOW)), "")
        T.flush(self.con, {(NOW // H * H - H, "BTC"): (5e6, 4e6, 1, 1, 9, .1)}, {NOW // H * H - H: 3600})
        self.assertIn("Prvi odgovor stiže nakon jednog dana", self.words())
        self.assertNotIn("..", self.words())
        T.flush(self.con, {}, {NOW // H * H - 9 * 24 * H: 3600})                     # listening since last week, with a hole today: that is not the first day
        w = self.words()
        self.assertIn("Trenutno nema dovoljno podataka za odgovor", w)
        self.assertNotIn("Prvi odgovor", w)
        self.assertEqual(U.said("hr", T.view(self.con, NOW)), "")
        self.assertEqual(U.said("hr", None), "")

    def test_even_everywhere(self):
        self.day("BTC", .5)
        self.assertIn("ni kupci ni prodavači nisu pokrenuli jasno više trgovanja", self.words())

    def test_one_side_alone_and_every_answer_names_how_far_it_reaches(self):
        from ui import makro_tok as U
        for b, hr, en in ((.6, "kod Bitcoina pokrenuli kupci.", "buyers started more of the trading in Bitcoin."), (.4, "kod Bitcoina pokrenuli prodavači.", "sellers started more of the trading in Bitcoin."),
                          (.5, "nisu pokrenuli jasno više", "neither buyers nor sellers")):
            self.con.execute("DELETE FROM tok_h")
            self.con.execute("DELETE FROM tok_cov")
            self.day("BTC", b)
            v = T.view(self.con, NOW)
            for lang, w, burza in (("hr", hr, "na jednoj velikoj burzi"), ("en", en, "on one large exchange")):
                self.assertIn(w, U.said(lang, v))
                self.assertIn(burza, U.said(lang, v))                            # the closed row of the app shows this sentence alone

    def test_a_check_whose_day_has_passed_is_not_announced(self):
        from ui import makro_tok as U
        self.day("BTC", .56)
        v = T.view(self.con, NOW)
        self.assertIn("prvu provjeru radimo", U.html("hr", v))
        v["since"] = NOW - U.MEASURE_D * 86400
        for lang, w in (("hr", "prvu provjeru"), ("en", "first check")):
            self.assertNotIn(w, U.html(lang, v))

    def test_the_same_keys_in_both_languages(self):
        from ui import makro_tok as U
        self.assertEqual(set(U.T["hr"]), set(U.T["en"]))


class Nothing(unittest.TestCase):
    def test_nothing_that_trades_reads_it(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for d in ("trade", "paper", "veliki", "live", "strat", "market", "fast", "exits"):
            for f in sorted(os.listdir(os.path.join(root, d))) if os.path.isdir(os.path.join(root, d)) else ():
                if f.endswith(".py"):
                    with open(os.path.join(root, d, f), encoding="utf-8") as fh:
                        self.assertNotIn("hltok", fh.read(), f)


if __name__ == "__main__":
    unittest.main()
