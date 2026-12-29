"""8.12. (revizija 7.12., paket "poslovi", stavka 6), offline: the Hyperliquid whales are read every 6 hours, not every 2.

What the 1,440 requests a day were: 12 passes x up to 120 accounts, one free keyless position read each (plus one
download of the public leaderboard a day). Now 4 passes x 120 = 480 a day. The card on the macro page says when its
reading was taken (EN and HR), stays while the reading is younger than two intervals like every other source, and a
failed pass is tried again at the next hourly pass instead of six hours later.

    python3 -m unittest tests.test_poslovi_kitovi_offline
"""
import calendar
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C  # noqa: E402
from makrosit import dodaci, kitovi, tumac  # noqa: E402

T0 = calendar.timegm((2026, 12, 8, 14, 5, 0))
H = 3600
DATA = {"n_accounts": 118, "n_pos": 1, "calls": 118,
        "coins": {"BTC": {"long_usd": 2e6, "short_usd": 1e6, "n_long": 2, "n_short": 1, "mark": 100_000.0}},
        "top": [{"addr": "0x1111…1111", "coin": "BTC", "side": "long", "usd": 2e6, "entry": 99_000.0, "liq": 90_000.0,
                 "lev": 5, "dist": -0.1}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "makro_sit.db")
        self.con = C.connect(self.db)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def day(self, fn, hours=24):
        """The collector's hourly pass for `hours` hours; the times the whale source was read."""
        every, daily, _fn, needs = C.SOURCES["hl_kitovi"]
        with mock.patch.dict(C.SOURCES, {"hl_kitovi": (every, daily, fn, needs)}):
            for k in range(hours):
                now = T0 + k * H
                if C.due(self.con, "hl_kitovi", now, night=False):
                    C.tick(self.con, now=now, night=False, only=["hl_kitovi"], log=None)
        return [r[0] for r in self.con.execute("SELECT ts FROM snap WHERE src='hl_kitovi' ORDER BY ts")]


class Cadence(Base):
    def test_four_passes_a_day_not_twelve(self):
        tried = self.day(lambda now, con: dict(DATA))
        self.assertEqual([(t - T0) // H for t in tried], [0, 6, 12, 18])        # before: every 2 h, 12 passes
        self.assertEqual(len(tried) * kitovi.N_MAX, 480)                        # position reads a day (was 1,440)
        self.assertEqual((C.SOURCES["hl_kitovi"][0], kitovi.EVERY_H), (6 * H, 6))

    def test_nothing_else_changed_its_interval(self):
        self.assertEqual({k: v // H for k, v in C.EVERY.items()},
                         {"binance": 1, "bybit": 1, "okx": 1, "okx_liq": 1, "hyperliquid": 1, "coinbase": 1,
                          "cg_global": 6, "okx_fhist": 8, "fred": 24, "stable": 24, "deribit": 24, "hl_kitovi": 6,
                          "zidovi": 1, "cg_vol": 24, "likv": 1, "novac": 24, "likv_test": 24,   # 17.12.
                          "odbijanje": 24,   # 18.12.
                          "hl_svijece": 24,  # 28.12.
                          "btcminuta": 1, "zakljucak": 1,    # 23.12.
                          "signali": 1, "sol_cvd": 1, "vijesti": 1, "top30": 1,      # 25.12.
                          "cg_perp": 1, "knjiga": 1, "signali_hl": 1, "top30cg": 1, "male": 1, "hl_karta": 1,      # 28.12.: next to the old ones until they go
                          "korel": 24, "cg_deriv": 1})
        self.assertEqual(C.RETRY, {"hl_kitovi": H})        # no keyed source is retried sooner than before

    def test_a_failed_pass_is_tried_again_at_the_next_hour(self):
        calls = []

        def flaky(now, con):
            calls.append((now - T0) // H)
            if len(calls) in (2, 3):                       # the second pass fails twice
                raise ValueError("Hyperliquid ne odgovara")
            return dict(DATA)
        self.day(flaky)
        self.assertEqual(calls, [0, 6, 7, 8, 14, 20])      # 6 h after each good reading; a failure waits one hour
        st = C.status(self.con, T0 + 9 * H)["hl_kitovi"]
        self.assertFalse(st["stale"])

    def test_other_sources_do_not_retry_sooner(self):
        C._store(self.con, "cg_global", T0, err="429")
        self.assertFalse(C.due(self.con, "cg_global", T0 + 2 * H, night=False))
        self.assertTrue(C.due(self.con, "cg_global", T0 + 6 * H, night=False))


class Page(Base):
    def snap(self, now):
        return tumac.snapshot(now, self.db, os.path.join(self.tmp, "nema-market.db"))

    def test_reading_stays_between_passes_and_carries_its_time(self):
        C._store(self.con, "hl_kitovi", T0, dict(DATA))
        self.con.commit()
        for h in (0, 5, 7, 11):                            # before: gone 4 h after the reading
            M = self.snap(T0 + h * H + 60)
            self.assertEqual((M.get("kitovi") or {}).get("ts"), T0, h)
        self.assertNotIn("kitovi", self.snap(T0 + 13 * H))  # two missed passes: late, not shown (as every source)

    def test_card_says_when_it_was_read(self):
        M = {"btc": {"price": 100_000.0}, "kitovi": dict(DATA, ts=T0)}
        en, hr = dodaci.card_kitovi(M, "en"), dodaci.card_kitovi(M, "hr")
        self.assertIn("Read Dec 8 at 14:05 UTC.", en["note"])
        self.assertIn("Pročitano 8.12. u 14:05 UTC.", hr["note"])
        self.assertIn("every six hours", en["note"])
        self.assertIn("svakih šest sati", hr["note"])
        for c in (en, hr):
            self.assertNotIn("two hours", c["note"])
            self.assertNotIn("dva sata", c["note"])

    def test_a_reading_without_time_still_draws(self):
        c = dodaci.card_kitovi({"kitovi": dict(DATA)}, "hr")
        self.assertNotIn("UTC", c["note"])
        self.assertIn("svakih šest sati", c["note"])

    def test_page_text_names_the_new_interval(self):
        from ui import makrosit as page
        self.assertIn("whale positions every six hours", page.T["en"]["src"])
        self.assertIn("pozicije kitova svakih šest sati", page.T["hr"]["src"])
        html = page.card_html(dodaci.card_kitovi({"kitovi": dict(DATA, ts=T0)}, "hr"), "hr")
        self.assertIn("Pročitano 8.12. u 14:05 UTC.", html)


if __name__ == "__main__":
    unittest.main()
