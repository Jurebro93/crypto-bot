"""The 30 largest coins on the macro page (makrosit/top30.py, top30povijest.py, ui/makro_top30.py). No network."""
import json
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import collect as C  # noqa: E402
from makrosit import signali as S  # noqa: E402
from makrosit import top30 as T  # noqa: E402
from makrosit import top30povijest as Q  # noqa: E402
from makrosit import tumac  # noqa: E402
from tests.test_signali_offline import text, walk  # noqa: E402
from ui import makro_top30 as U  # noqa: E402
from ui import makrosit as MS  # noqa: E402

H, D = 3600, 86400
NOW = 20800 * D + 600          # ten minutes after midnight UTC
NAMES = ["BTC", "ETH", "SOL", "SHIB"] + [f"C{i}" for i in range(36)]


def cg(s, rank, price=None, name=None, ch=(5, 9, 30), **kw):
    return {"id": s.lower(), "symbol": s.lower(), "name": name or f"Coin {s}", "current_price": price,
            "market_cap": 1e12 / rank, **{f"price_change_percentage_{k}_in_currency": v for k, v in zip(("7d", "30d", "200d"), ch)}, **kw}


class Net:
    """Binance daily candles and price list, one CoinGecko answer, Hyperliquid."""

    def __init__(self, names=NAMES):
        self.names, self.now, self.seen, self.cg_down, self.dead = list(names), NOW, [], False, ()
        self.extra, self.short = [], {}

    def rows(self, s):
        end = 20900 * D
        return [r for r in walk(1100, sum(map(ord, s)), end, D) if r[0] <= self.now][-self.short.get(s, 1000):]

    def price(self, s):
        return self.rows(s)[-1][4]

    def __call__(self, url, body=None, headers=None, timeout=10):
        self.seen.append(url)
        if "hyperliquid" in url:
            uni = [("k" + s if s == "SHIB" else s) for s in self.names]
            return json.dumps([{"universe": [{"name": n} for n in uni]},
                               [{"funding": "0.00001", "markPx": str(self.price(s) * (1000 if s == "SHIB" else 1))}
                                for s in self.names]]).encode()
        if "ticker/price" in url:
            return json.dumps([{"symbol": s + "USDT", "price": str(self.price(s))} for s in self.names]).encode()
        s = re.search(r"symbol=(\w+)USDT", url)[1]
        rows, m = self.rows(s), re.search(r"startTime=(\d+)", url)
        rows = [] if s in self.dead else [r for r in rows if not m or r[0] * 1000 >= int(m[1])]
        return json.dumps([[r[0] * 1000, *map(str, r[1:5]), "1", 0, str(r[5]), 1, "1", str(r[6]), "0"] for r in rows]).encode()

    def cg(self, path):
        self.seen.append("cg" + path)
        if self.cg_down:
            raise OSError("down")
        return self.extra + [cg(s, i + 1, self.price(s)) for i, s in enumerate(self.names)]

    def count(self, what):
        return sum(what in u for u in self.seen)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "m.db")
        self.con = C.connect(self.db)
        C.HL_ALL.clear()

    def tearDown(self):
        self.con.close()
        C.HL_ALL.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tick(self, net, now, only=("hyperliquid", "top30")):
        net.now = now
        with mock.patch.object(C, "_get", net), mock.patch.object(C, "cg", net.cg):
            return C.tick(self.con, now, only=list(only), log=None)["top30"]

    def full(self, net=None):
        net = net or Net()
        for i in range(3):
            self.assertEqual(self.tick(net, NOW + i * H), "ok")
        return net


class List(unittest.TestCase):
    def test_what_may_be_in_it(self):
        rows = [cg("BTC", 1, 50000), cg("USDT", 2, 1.0), cg("DAI", 3, 1.0, ch=(0, 0.1, 0)), cg("XAUT", 4, 3600, "Tether Gold"),
                cg("WBTC", 5, 50000, "Wrapped Bitcoin"), cg("STETH", 6, 1500, "Lido Staked Ether"), cg("EURC", 7, 1.07),
                cg("BUIDL", 8, 1.0, "BlackRock Fund"), cg("XMR", 9, 400), cg("CC", 10, 0.08), cg("ADA", 11, 0.4),
                cg("FLAT", 12, 2.0, ch=(0.5, 0.4, -20)), cg("GRAM", 13, 0.74, "Gram (prev. Toncoin)"), cg("BAD", 14), cg("ADA", 15, 0.4)]
        px = {f"{r['symbol'].upper()}USDT": r["current_price"] for r in rows if r["symbol"] not in ("cc", "bad")}
        px["XMRUSDT"] = 120.0                                  # stopped long ago: its last price is another one
        good, missing = T.eligible(rows, px)
        self.assertEqual([c["s"] for c in good], ["BTC", "ADA", "FLAT", "GRAM"])
        self.assertEqual([c["s"] for c in missing], ["XMR", "CC"])
        self.assertEqual(good[-1]["name"], "Gram")

    def test_the_edge_does_not_flicker(self):
        a = [{"id": str(i), "s": str(i), "mc": 100 - i} for i in range(20)]
        ids = lambda xs: [c["id"] for c in xs]  # noqa: E731
        self.assertEqual(ids(T.choose(a, (), 10)), [str(i) for i in range(10)])
        self.assertIn("13", ids(T.choose(a, {"13"}, 10)))
        self.assertNotIn("9", ids(T.choose(a, {"13"}, 10)))
        self.assertNotIn("15", ids(T.choose(a, {"15"}, 10)))
        self.assertEqual(len(T.choose(a, {"13", "12"}, 10)), 10)


class Source(Base):
    def test_load_is_spread_and_a_day_costs_little(self):
        net = Net()
        self.assertEqual(self.tick(net, NOW), "ok")
        self.assertEqual((net.count("klines"), net.count("cg/"), net.count("ticker")), (S.FIRST_MAX, 1, 1))
        self.assertIsNone(T.stored(self.con, NOW))             # not before most coins are in
        self.tick(net, NOW + H)
        self.tick(net, NOW + 2 * H)
        self.assertEqual(net.count("klines"), 30)
        st = T.stored(self.con, NOW + 2 * H)
        self.assertEqual((len(st["coins"]), st["at"]), (30, 20800 * D))
        net.seen.clear()
        for h in range(3, 24):
            self.tick(net, NOW + h * H)
        self.assertEqual(len(net.seen) - net.count("hyperliquid"), 0)
        self.tick(net, NOW + D)
        self.assertEqual((net.count("klines"), net.count("cg/"), net.count("ticker")), (30, 1, 1))
        self.assertEqual(T.stored(self.con, NOW + D)["at"], 20801 * D)

    def test_coingecko_is_asked_once_a_day_even_when_it_fails(self):
        net = self.full()
        net.cg_down = True
        net.seen.clear()
        for h in range(5):
            self.assertEqual(self.tick(net, NOW + D + h * H), "ok")
        self.assertEqual(net.count("cg/"), 1)
        self.assertEqual(len(T.stored(self.con, NOW + D)["coins"]), 30)          # yesterday's list, today's candles
        other = C.connect(os.path.join(self.tmp, "x.db"))
        self.con, old = other, self.con
        self.assertIn("OSError", self.tick(net, NOW))
        self.assertIn("no list", self.tick(net, NOW + H))
        old.close()

    def test_numbers(self):
        net = self.full()
        st = T.stored(self.con, NOW + 2 * H)
        by = {c["s"]: c for c in st["coins"]}
        px = {s: {r[0]: r[4] for r in net.rows(s) if r[0] + D <= NOW} for s in ("BTC", "ETH")}
        last = 20799 * D
        for i, k in enumerate((7, 30, 90)):
            e, b = (px[s][last] / px[s][last - k * D] for s in ("ETH", "BTC"))
            self.assertAlmostEqual(by["ETH"]["ch"][i], e - 1)
            self.assertAlmostEqual(by["ETH"]["rel"][i], e / b - 1)
        self.assertEqual(by["BTC"]["rel"], [0, 0, 0])
        week = [r for r in net.rows("ETH") if last - 6 * D <= r[0] <= last]
        self.assertEqual(len(week), 7)
        self.assertAlmostEqual(by["ETH"]["net"], 2 * sum(r[6] for r in week) / sum(r[5] for r in week) - 1)
        c = [r[4] for r in net.rows("ETH") if r[0] <= last]
        self.assertEqual(by["ETH"]["side"], 1 if sum(c[-50:]) / 50 > sum(c[-200:]) / 200 else -1)
        for x in st["coins"]:
            self.assertTrue(all(NOW + 2 * H - 7 * D < t <= NOW + 2 * H for _k, t in x["sig"]))

    def test_funding_needs_half_a_day_and_the_same_coin(self):
        net = self.full()
        fund = lambda: {c["s"]: c["fund"] for c in T._load(self.con, "top_stanje")["coins"]}  # noqa: E731
        self.assertIsNone(fund()["ETH"])
        for h in range(3, 14):
            self.tick(net, NOW + h * H)
        self.assertAlmostEqual(fund()["ETH"], 0.00024)
        self.assertAlmostEqual(fund()["SHIB"], 0.00024)        # kSHIB there
        self.assertEqual(net.count("hyperliquid"), 14)         # the pass's own request, none added
        C.HL_ALL.update(ts=NOW + 20 * H, f={"ETH": (0.5, 1e9)})
        f = T._funding(self.con, NOW + 20 * H, [{"s": "ETH"}])
        self.assertAlmostEqual(f["ETH"], 0.00024)              # another coin's price: not counted

    def test_young_and_stopped_coins(self):
        net = Net()
        net.short = {"ETH": 60}
        self.full(net)
        by = {c["s"]: c for c in T.stored(self.con, NOW + 2 * H)["coins"]}
        self.assertIsNone(by["ETH"]["side"])
        self.assertIsNone(by["ETH"]["rel"][2])
        self.assertIsNotNone(by["ETH"]["rel"][1])
        net.dead = ("SOL",)
        for d in range(1, 6):
            self.tick(net, NOW + d * D)
            if d == 1:
                self.assertEqual({c["s"] for c in T.stored(self.con, NOW + D)["coins"] if "none" in c}, {"SOL"})
        st = T.stored(self.con, NOW + 5 * D)
        self.assertNotIn("SOL", {c["s"] for c in st["coins"]})  # its candles stopped: out, and named under the table
        self.assertIn("SOL", st["out"])
        self.assertIsNone(T.stored(self.con, NOW + 9 * D))      # an old state is not shown

    def listed(self):
        lst = T._load(self.con, "top_lista")
        return [c["s"] for c in lst["rows"]], lst["out"]

    def test_a_coin_that_left_comes_back(self):
        net = self.full()
        net.names = [s for s in NAMES if s != "ETH"] + ["ETH"]
        for d in range(1, 8):
            self.tick(net, NOW + d * D)
        self.assertNotIn("ETH", self.listed()[0])
        net.names = list(NAMES)
        self.tick(net, NOW + 8 * D)
        rows, out = self.listed()
        self.assertEqual((rows[1], out), ("ETH", []))
        by = {c["s"]: c for c in T.stored(self.con, NOW + 8 * D)["coins"]}
        self.assertNotIn("none", by["ETH"])                    # and its missed days are read in one request
        self.assertIsNotNone(by["ETH"]["rel"][0])

    def test_an_outage_of_a_week_throws_nobody_out(self):
        net = Net(NAMES + [f"Z{i}" for i in range(30)])
        self.full(net)
        before = self.listed()
        now = net.now = NOW + 7 * D
        with mock.patch.object(C, "_get", net):                # the source of the signs reads Bitcoin first
            S._fetch(self.con, now, [("BTC", "BTCUSDT"), ("SOL", "SOLUSDT")], T.FRAME)
        self.tick(net, now)
        self.assertEqual(self.listed(), before)
        self.assertFalse([c for c in T.stored(self.con, now)["coins"] if "none" in c])

    def test_a_stopped_pair_is_tried_again_later_and_silence_of_all_stops_nobody(self):
        net = self.full()
        net.dead = ("SOL",)
        for d in range(1, 6):
            self.tick(net, NOW + d * D)
        self.assertEqual(self.listed()[1], ["SOL"])
        net.dead = ()
        for d in range(6, 40):
            self.tick(net, NOW + d * D)
        rows, out = self.listed()
        self.assertEqual((rows[2], out), ("SOL", []))
        net.dead = tuple(NAMES)                                # empty answers for every coin: the exchange, not the coins
        for d in range(40, 50):
            self.tick(net, NOW + d * D)
        self.assertEqual(self.listed(), (rows, []))

    def test_shares_the_tables_of_the_signs(self):
        net = self.full()
        n = self.con.execute("SELECT COUNT(*) FROM si_k WHERE sym='BTC'").fetchone()[0]
        net.now = NOW + 2 * H
        with mock.patch.object(C, "_get", net):
            S._fetch(self.con, NOW + 2 * H, [("BTC", "BTCUSDT")], T.FRAME)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM si_k WHERE sym='BTC'").fetchone()[0], n)


class Past(unittest.TestCase):
    def test_a_strong_move_is_judged_by_the_days_before_it(self):
        r, p, rows = random.Random(4), 100.0, []
        for i in range(300):
            p *= 1.2 if i == 200 else 0.8 if i == 250 else 1 + r.choice((-0.01, 0.01))
            rows.append((i * D, p, p, p, p, 1.0, 0.5))
        self.assertEqual(Q.strong(rows), [("up", 201 * D), ("down", 251 * D)])
        self.assertEqual(Q.strong(rows[:201]), [("up", 201 * D)])        # the same without the future
        self.assertEqual(Q.strong(rows[195:260]), [])                    # too few days before

    def test_a_verdict_must_survive_other_random_draws(self):
        def run(first, later):
            it = iter(later)
            with mock.patch.object(Q.P, "judge", side_effect=lambda *a: {"v": next(it, first)}) as j:
                return Q.steady({"v": first, "n": 9}, [], [], 72, 0), j.call_count
        self.assertEqual(run("part", []), ({"v": "part", "n": 9}, Q.AGAIN))
        self.assertEqual(run("yes", ["yes", "part", "yes"])[0]["v"], "part")
        self.assertEqual(run("part", ["yes", "no"]), ({"v": "no", "n": 9}, 2))
        self.assertEqual(run("few", []), ({"v": "few", "n": 9}, 0))

    def test_measure(self):
        memes = {c: walk(24 * 200, i, end=D * 20100) for i, c in enumerate("ABCD")}
        days = {"BTC": walk(200, 9, end=D * 20100, step=D), "A": walk(200, 5, end=D * 20100, step=D)}
        out = Q.measure(days, memes, nb=30, log=lambda *a: None)
        self.assertEqual(set(out["cells"]), {"BTC|up", "BTC|down", "A|up", "A|down"})
        self.assertGreater(out["cells"]["BTC|up"]["n"], 0)
        self.assertNotEqual(out["cells"]["A|up"]["usual"], out["cells"]["BTC|up"]["usual"])    # without the coin itself

    def test_the_committed_file(self):
        h = T.history()
        self.assertEqual(sum(h[k] for k in ("yes", "part", "no", "few")), len(h["cells"]))
        self.assertEqual(len(h["cells"]), 2 * Q.POOL)
        self.assertEqual((h["yes"], h["part"]), (0, 0))        # the news and the page say: no reliable difference
        self.assertIn("no reliable difference", U._link("en", {"coins": [{"s": "BTC"}, {"s": "XRP"}]}, h))
        # the page says that daily signs were too rare in the coins measured
        self.assertTrue(all(o["v"] == "few" for k, o in S.history()["cells"].items() if "|1d|" in k and " " not in k))


HIST = {"cells": {"ETH|up": {"n": 100, "v": "no", "up": 0.43, "upu": 0.48}, "ETH|down": {"n": 90, "v": "part", "up": 0.6, "upu": 0.48},
                  "SOL|up": {"n": 5, "v": "few", "up": 0.4, "upu": 0.48}, "SOL|down": {"n": 0, "v": "few"}}}


class Page(Base):
    def state(self, rel, ch=0.1, week=0.012):
        rows = [{"s": "BTC", "name": "Bitcoin", "side": -1, "ch": [0.1, -0.2, None], "rel": [0, 0, 0], "net": 0.0, "sig": [], "fund": None}]
        for s, x in zip(["ETH", "SOL"] + NAMES[4:], rel):
            rows.append({"s": s, "name": f"<{s}>", "side": 1, "ch": [0.01, ch, 0.2], "rel": [week, x, None], "net": 0.1,
                         "sig": [["bull", NOW - 2 * D]] if s == "SOL" else [], "fund": -0.0002})
        return {"ts": NOW, "at": NOW - 600, "list": NOW, "coins": rows, "out": ["XMR", "CC"]}

    def html(self, lang, rel, **kw):
        return U.html(lang, {"now": NOW, "top30": self.state(rel, **kw)}, HIST)

    def test_the_sentence_counts_the_table(self):
        st = self.state([0.1] * 8 + [-0.1] * 2)
        self.assertEqual(U.lead("en", st), "10 of 11 coins cost more than 30 days ago; of the 10 besides Bitcoin, 8 did better than "
                                           "Bitcoin in 30 days and 10 in the last 7 days: most did better than Bitcoin both times.")
        self.assertIn("Bitcoin je oba puta prošao bolje od većine", U.lead("hr", self.state([-0.1] * 10, week=-0.1)))
        self.assertIn("neither", U.lead("en", self.state([0.1, -0.1] * 5)))

    def test_the_sentence_says_when_the_last_week_went_the_other_way(self):
        st = self.state([0.1] * 10, week=-0.02)
        self.assertIn("10 did better than Bitcoin in 30 days and 0 in the last 7 days: over the month most did better, but in the "
                      "last week Bitcoin did better than most.", U.lead("en", st))
        self.assertIn("u 30 dana prošlo ih je 10, a u zadnjih 7 dana 0: kroz mjesec je većina prošla bolje, ali zadnji tjedan bolji "
                      "je bio Bitcoin.", U.lead("hr", st))
        self.assertIn("but not in the last week", U.lead("en", self.state([-0.1] * 10)))
        for lang, bad in (("en", " now"), ("hr", "sada")):
            for x in U.TX[lang]["x"].values():
                self.assertNotIn(bad, x)

    def test_the_date_is_the_last_finished_day(self):
        day = {"at": 20812 * D}                                # 25 December 2026, 00:00 UTC
        st = {**self.state([0.1] * 3), **day}
        self.assertIn("at the end of 24 December 2026 (UTC)", text(U.html("en", {"now": NOW, "top30": st}, HIST)))
        self.assertIn("na kraju dana 24.12.2026. (UTC)", text(U.html("hr", {"now": NOW, "top30": st}, HIST)))

    def test_rows(self):
        for lang, bits in (("en", ("Show the other 2", "3 days after its strong falls the average of the memecoins was higher in "
                                   "60% of 90 cases; usually it is 48%. A hint", "Too few strong moves so far", "Not measured yet",
                                   "we found no reliable difference.", "Those who bet on a fall pay", "so they pushed more", "(bullish divergence)")),
                           ("hr", ("Prikaži ostalih 2", "3 dana nakon njegovih jakih padova prosjek meme coina bio je viši u 60 % slučajeva "
                                   "(ukupno 90)",
                                   "pouzdanu razliku nismo našli.", "bikovska"))):
            h = self.html(lang, [0.1] * 11)
            w = text(h)
            for b in bits:
                self.assertIn(b, w)
            self.assertEqual(h.count("<details class=t3d>"), 12)
            self.assertIn("&lt;ETH&gt;", h)
            self.assertNotIn("<ETH>", h)
            for b in ("XMR", "besplatn", "free data"):               # 26.12. (vlasnik): what is not in the table is not said
                self.assertNotIn(b, w)
            self.assertIn("coingecko.com", h)
            low = w.lower()
            for bad in ("buy now", "should buy", "kupi ", "standard deviation", "1.5", "money moves", "none"):
                self.assertNotIn(bad, low)
            self.assertIn({"en": "not financial advice", "hr": "nije financijski savjet"}[lang], low)

    def test_the_last_official_news_of_a_coin(self):
        from unittest import mock
        c = {"s": "ETH", "name": "Ether", "ch": [1, 2, 3], "rel": [1, 2, 3], "side": 1, "sig": [], "net": None}
        n = {"tekst": "Vijest <b>", "naslov": "Strani naslov", "url": "https://x", "izvor": "SEC", "ts": 1000, "dan": 0}
        h = U._row("hr", c, 1000 + 5 * 86400, {}, n)
        self.assertIn("Zadnja službena vijest", h)
        self.assertIn("Vijest &lt;b&gt;", h.replace("\u00a0", " "))
        self.assertNotIn("Strani naslov", h)
        self.assertNotIn("Zadnja službena vijest", U._row("hr", c, 1000, {}))

    def test_nothing_stored_nothing_drawn_and_a_broken_state_is_harmless(self):
        self.assertEqual(U.html("en", {"now": NOW}), "")
        body = MS.body_html("en", {"now": NOW, "top30": {"coins": [{}]}}, {}, None)
        self.assertNotIn("g-top30", body)
        self.assertIn("id=more", body)

    def test_whole_page_from_stored_rows_only(self):
        self.full()
        with mock.patch.object(C, "_get", side_effect=AssertionError("the page asked the network")):
            M = tumac.snapshot(NOW + 3 * H, self.db, os.path.join(self.tmp, "none.db"))
            for lang in ("en", "hr"):
                h = MS.body_html(lang, M, {}, None)
                self.assertEqual(h.count("id=g-top30"), 1)
                self.assertEqual(h.count("class=t3d>"), 30)
        self.assertIsNone(tumac.snapshot(NOW + 5 * D, self.db, os.path.join(self.tmp, "none.db"))["top30"])

    def test_nothing_that_trades_reads_it(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = []
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("tests", "node_modules", "__pycache__")]
            for f in files:
                if f.endswith(".py"):
                    with open(os.path.join(d, f), errors="replace") as fh:
                        if re.search(r"import (makro_)?top30\b|makrosit\.top30|import top30", fh.read()):
                            out.append(os.path.relpath(os.path.join(d, f), root))
        self.assertEqual(sorted(out), ["makrosit/collect.py", "makrosit/top30povijest.py", "makrosit/tumac.py",
                                       "ui/makro_top30.py", "ui/makrosit.py", "ui/trzisteapp.py"])   # 25.12.: the app's view


if __name__ == "__main__":
    unittest.main()
