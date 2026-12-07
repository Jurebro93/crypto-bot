"""7.12. (audit "besmislice"): numbers that contradicted themselves or the page next to them. One test per fix that is
not covered by its module's own test file (BNB: test_bnb_offline / test_bnbmreza_offline / test_bnb_stranica_offline)."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

D = 86400


class RugShare(unittest.TestCase):
    def test_share_not_count(self):
        from ui import coinseo
        self.assertTrue(coinseo.passes7(7, 9))
        self.assertFalse(coinseo.passes7(6, 9))
        self.assertFalse(coinseo.passes7(6, 8))     # 6/8 = 75 % < 7/9 = 77.8 %
        self.assertTrue(coinseo.passes7(7, 8))
        self.assertFalse(coinseo.passes7(0, 0))
        self.assertEqual(coinseo.of9(8, 8), 9.0)
        bars = coinseo.rug_bars([(8, 8), (8, 9), (8, 9), (3, 9)], "U", "M", "D")
        self.assertEqual([b[0] for b in bars], ["3/9", "8/9", "8/8"])   # each coin's own n, lowest share first
        self.assertEqual(bars[1][1], 2)
        self.assertEqual([b[2] for b in bars], ["D", "U", "U"])


class TopList(unittest.TestCase):
    def test_count_in_text_and_listable(self):
        from ui import coins, public
        x = public._top_n(public.C["en"], 87)
        self.assertIn("Top 87", x["lb_title"])
        self.assertEqual(public._top_n(public.C["en"], 100)["lb_title"], public.C["en"]["lb_title"])
        self.assertIn("top 87", public._top_n(public.LBX["en"], 87)["today_h"])
        self.assertFalse(coins.listable({"symbol": "USDC", "name": "USD Coin"}))
        self.assertFalse(coins.listable({"symbol": "BONK", "name": "Bonk (Wormhole)"}))
        self.assertFalse(coins.listable({"symbol": "WIF", "name": "dogwifhat bridged"}))
        self.assertTrue(coins.listable({"symbol": "WIF", "name": "dogwifhat"}))


class Window(unittest.TestCase):
    def test_from_now_and_stale(self):
        from ui import bogatije as B
        now = 1_800_000_000
        pts = [(now - i * D, 1.0 + i) for i in range(60, -1, -1)]
        w = B._window(pts, now=now)
        self.assertGreaterEqual(w[0][0], now - 30 * D)
        old = [(t - 10 * D, v) for t, v in pts]
        self.assertEqual(B._window(old, now=now), [])


class Bounces(unittest.TestCase):
    def test_episodes(self):
        from veliki import metrics
        from tokenstranice import podaci
        daily = []
        for i in range(30):   # a 30-day range 1.0-2.0
            daily.append((i * D, 1.5, 2.0, 1.0, 1.5, 1e5))
        for i in range(30, 35):   # five days in a row at the bottom
            daily.append((i * D, 1.05, 1.1, 1.0, 1.05, 1e5))
        for i in range(35, 45):
            daily.append((i * D, 1.5, 1.8, 1.4, 1.6, 1e5))
        m = metrics.compute(daily, [], [], [], now=45 * D)
        self.assertEqual(m["bounce_n"], 1)
        self.assertEqual(len(podaci.bounce_list(daily)), 1)


class Mood(unittest.TestCase):
    def test_rule_reads_the_shown_percent(self):
        from makroinf import mood
        self.assertEqual(mood.verdict(646, 354, 0), "jasno_bik")      # 64.6 % is shown as 65 %
        self.assertEqual(mood.verdict(644, 356, 0), "blago_bik")
        self.assertEqual(mood.verdict(554, 446, 0), "neizvjesno")    # 55 % shown: "55 % or less"


class OldAddress(unittest.TestCase):
    def test_makro_situacija(self):
        import run_ui
        self.assertEqual(run_ui.old_public_redirect("/makro-situacija"), "/hr/makro-situacija")
        self.assertIsNone(run_ui.old_public_redirect("/hr/makro-situacija"))


class MacroSituation(unittest.TestCase):
    def test_ls_signal_agrees_with_side(self):
        from makrosit import tumac
        now = 1_800_000_000
        ls = [(now - (30 - i) * D, 0.6 + i * 0.01) for i in range(30)] + [(now, 0.98)]
        c = tumac.card_ls({"ls": ls, "now": now}, "en")
        self.assertIn("leans short", c["now"])
        self.assertNotEqual(c["level"], "high")
        self.assertNotIn("most small traders are long", c["means"].lower())

    def test_liq_without_binance(self):
        from makrosit import dodaci
        M = {"liqx": {"cov": {"bybit": 1.0}, "h24": {"bybit": {"long": 5e6, "short": 1e6},
                                                     "okx": {"long": 1e6, "short": 1e6}}, "days": []},
             "liq": {"h24": {"hours": 24}}}
        c = dodaci.card_liq(M, "en")
        self.assertNotIn("Binance", c["title"])
        self.assertIn("Binance: no data right now", c["note"])

    def test_whales_one_reference_price(self):
        from makrosit import dodaci
        M = {"btc": {"price": 100_000.0},
             "kitovi": {"n_accounts": 3, "coins": {"BTC": {"long_usd": 1e6, "short_usd": 0.0,
                                                           "cl_long": {"px": 90_000.0, "usd": 1e6, "dist": -0.5}}},
                        "top": [{"coin": "BTC", "side": "long", "usd": 1e6, "liq": 90_000.0, "dist": -0.5,
                                 "addr": "0xab…cd"}]}}
        c = dodaci.card_kitovi(M, "en")
        self.assertIn("−10", c["now"].replace("-", "−"))


class Graduations(unittest.TestCase):
    def test_band_and_dedupe(self):
        from longtail import analyze as A
        self.assertTrue(A.is_grad(80_000))
        self.assertFalse(A.is_grad(2_000_000))
        rows = [{"token": "M", "created_ts": 20, "pool": "b"}, {"token": "M", "created_ts": 10, "pool": "a"},
                {"token": None, "pool": "c"}]
        self.assertEqual(sorted(r["pool"] for r in A.first_per_token(rows)), ["a", "c"])


class Clock(unittest.TestCase):
    def test_zagreb(self):
        from ui import redak
        ts = 1_796_000_000   # a winter day: UTC + 1
        self.assertEqual(redak.zg(ts).tm_hour, time.gmtime(ts + 3600).tm_hour)


if __name__ == "__main__":
    unittest.main()
