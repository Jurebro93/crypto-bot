"""Revizija 7.12.2026., paket "makro" (prijedlog 3): numbers and labels on the market pages that contradicted each other.

  - /macro-situation: one funding number for the headline, the verdict and the summary, with "around zero" for a
    reading too small to name a paying side (makro-1); the long/short sentences from one reading (makro-2); the
    resting rate is never "higher than usual" (makro-7); every card says which day its number is from and a card
    without a reading is not on the page (live check)
No network, no keys: every input is written here.

    python3 -m unittest tests.test_revizija_makro_offline
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import tumac as T  # noqa: E402
from ui import makrosit as U  # noqa: E402

NOW = 1796370815   # 2026-12-04 07:53 UTC
H, D = 3600, 86400


def M(**kw):
    base = {"now": NOW, "status": {}, "fng": []}
    base.update(kw)
    return base


def hist(vals, step=D, end=NOW):
    """[(ts, v)] oldest first, the last point one step before `end`."""
    return [(end - (len(vals) - i) * step, v) for i, v in enumerate(vals)]


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


class Funding(unittest.TestCase):
    """makro-1: "+0,0008 %" stood above "Negative: shorts pay longs" (the average on top, one exchange below)."""

    # the reading of 7.12. 21:11 UTC from the audit: two exchanges positive, two negative, the mean +0.0008 %
    AUDIT = {"bybit": 0.000063, "hyperliquid": 0.000061, "binance": -0.000052, "okx": -0.000042}

    def test_around_zero_is_not_negative(self):
        for lang, value, start, bad in (("en", "+0.0008%", "Around zero", "Negative"),
                                        ("hr", "+0,0008 %", "Oko nule", "Negativan")):
            m = M(funding={"BTC": dict(self.AUDIT), "SOL": {"okx": -0.00001, "bybit": 0.00002}},
                  fng=[(NOW // D * D, 50, "Neutral")], dom={"now": 55.0, "hist": []})
            c = T.card_funding(m, lang)
            self.assertEqual(c["value"], value)
            self.assertTrue(c["line"].startswith(start), c["line"])
            self.assertNotIn(bad, c["now"])
            self.assertNotEqual(c["level"], "neg")
            self.assertTrue(c["means"])
            sm = T.summary(m, lang, T.cards(m, lang))
            self.assertNotIn(T.REASON[lang][("funding", "neg")], sm["reasons"])
            self.assertNotEqual(sm["state"], "washed")
        # Solana is read the same way: the average of its exchanges, and a tiny one is "around zero"
        self.assertIn("On Solana it is around zero.", T.card_funding(m, "en")["now"])

    def test_the_verdict_follows_the_number_shown(self):
        # one exchange positive, the average clearly negative: the page shows a minus and says "negative"
        c = T.card_funding(M(funding={"BTC": {"okx": 0.00003, "binance": -0.0002, "bybit": -0.0002}}), "en")
        self.assertTrue(c["value"].startswith("-"), c["value"])
        self.assertTrue(c["line"].startswith("Negative: shorts pay longs"))
        self.assertEqual(c["level"], "neg")
        # the second reading of the audit (21:26 UTC): OKX and Binance just under zero, the average +0.0042 %
        btc = {"bybit": 0.000084, "hyperliquid": 0.0001, "binance": -0.000008, "okx": -0.000008}
        for lang, value, start in (("en", "+0.0042%", "Positive but small"), ("hr", "+0,0042 %", "Pozitivan, ali malen")):
            c = T.card_funding(M(funding={"BTC": btc}), lang)
            self.assertEqual(c["value"], value)
            self.assertTrue(c["line"].startswith(start), c["line"])
            self.assertNotEqual(c["level"], "neg")
        # Solana: three of four exchanges have longs paying, so the sentence is not "shorts pay"
        sol = {"okx": -0.00001, "binance": 0.0001, "bybit": 0.0001, "hyperliquid": 0.0001}
        c = T.card_funding(M(funding={"BTC": btc, "SOL": sol}), "en")
        self.assertIn("On Solana longs pay.", c["now"])
        self.assertEqual(c["sol_level"], "pos")

    def test_around_zero_is_never_longs_are_crowded(self):
        """A tiny reading that is high against a month of negative days stays out of the "overheated" reasons."""
        past = hist([-0.0001 - (i % 5) * 0.00001 for i in range(90)], 8 * H)
        c = T.card_funding(M(funding={"BTC": {"okx": 0.00001, "binance": 0.000012}}, funding_hist={"BTC": past}), "en")
        self.assertTrue(c["line"].startswith("Around zero"))
        self.assertEqual(c["level"], "normal")
        self.assertIn("higher than on most days", c["now"])      # the comparison itself is still said

    def test_no_cut_off_on_the_card(self):
        for lang in ("en", "hr"):
            c = T.card_funding(M(funding={"BTC": dict(self.AUDIT)}), lang)
            for part in (c["line"], c["now"], c["means"], c["what"], c["sub"]):
                self.assertNotRegex(part, r"0[.,]00\d")


class LongShort(unittest.TestCase):
    """makro-2: "the crowd leans long", then "the crowd is bearish" in the next sentence."""

    def test_low_ratio_above_one_is_not_bearish(self):
        ls = hist([2.6 + (i % 7) / 10 for i in range(30)] + [2.04])
        for lang, lean, bad, still in (("en", "the crowd leans long", "bearish", "the crowd still leans long"),
                                       ("hr", "gomila je nagnuta prema longu", "pesimistična",
                                        "gomila je i dalje nagnuta prema longu")):
            c = T.card_ls(M(ls=ls), lang)
            self.assertIn(lean, c["now"])
            self.assertNotIn(bad, c["now"])
            self.assertIn(still, c["now"])
            self.assertEqual(c["level"], "normal")
            self.assertEqual(c["means"], T.TX[lang]["ls"]["means"]["normal"])

    def test_high_ratio_under_one_still_leans_short(self):
        ls = hist([0.5 + (i % 7) / 100 for i in range(30)] + [0.9])
        for lang, lean, bad, still in (("en", "the crowd leans short", "at extremes", "the crowd still leans short"),
                                       ("hr", "gomila je nagnuta prema shortu", "u krajnostima",
                                        "gomila je i dalje nagnuta prema shortu")):
            c = T.card_ls(M(ls=ls), lang)
            self.assertIn(lean, c["now"])
            self.assertNotIn(bad, c["now"])
            self.assertIn(still, c["now"])
            self.assertEqual(c["level"], "normal")

    def test_agreeing_sides_keep_their_sentences(self):
        low = T.card_ls(M(ls=hist([1.0 + (i % 7) / 10 for i in range(30)] + [0.5])), "en")
        self.assertIn("the crowd is bearish", low["now"])
        self.assertEqual(low["level"], "low")
        high = T.card_ls(M(ls=hist([1.0 + (i % 7) / 10 for i in range(30)] + [3.0])), "hr")
        self.assertIn("u krajnostima gomila često griješi", high["now"])
        self.assertEqual(high["level"], "high")


class FundingPerCoin(unittest.TestCase):
    """makro-7: the resting rate (no premium) was marked "higher than this coin's own recent days"."""

    def coins(self, f8):
        past = hist([-0.00005 + (i % 4) * 0.00001 for i in range(20)])
        return {k: {"f8": f8, "hist": past} for k in ("BTC", "TRUMP", "SPX", "MELANIA", "PNUT")}

    def test_resting_rate_is_not_unusual(self):
        c = T.card_fcoins(M(coins=self.coins(T.HL_BASE * 8)), "en")
        self.assertFalse([r["l"] for r in c["charts"][0]["rows"] if r["mark"]])
        self.assertIsNone(c["charts"][0]["mark"])
        self.assertNotIn(T.TX["en"]["fcoins"]["unusual"].split("{")[0], c["now"])

    def test_a_rate_above_it_and_high_in_its_past_is_marked(self):
        c = T.card_fcoins(M(coins=self.coins(0.0003)), "en")
        self.assertEqual(len([r for r in c["charts"][0]["rows"] if r["mark"]]), 5)
        self.assertIn(T.TX["en"]["fcoins"]["unusual"].split("{")[0], c["now"])


class ReadingDate(unittest.TestCase):
    """Live check: the US market cards showed a value of 3 or 4 December on the 7th without saying so."""

    def m(self):
        day = NOW // D * D
        return M(status={"okx": {"ok_ts": NOW - 600, "stale": False},
                         "hyperliquid": {"ok_ts": NOW - 300, "stale": False},
                         "binance": {"ok_ts": NOW - 5 * D, "stale": True}},
                 updated=NOW - 300,
                 funding={"BTC": {"okx": 0.0001, "hyperliquid": 0.0001}},
                 ls=hist([1.0 + (i % 7) / 10 for i in range(30)] + [1.3]),
                 fng=[(day - D, 20, "Fear"), (day, 18, "Extreme Fear")],
                 fred={"SP500": [(day - (33 - i) * D, 7000.0 + i) for i in range(31)]})   # last close: 1 December

    def test_every_card_says_its_day(self):
        m = self.m()
        for lang, old, today in (("en", "as of Dec 1", "as of Dec 4"), ("hr", "stanje 1.12.", "stanje 4.12.")):
            cs = T.cards(m, lang)
            self.assertEqual(sorted(cs), ["fng", "funding", "ls", "spx"])
            for k, c in cs.items():
                self.assertTrue(c.get("asof"), k)
            self.assertEqual(cs["spx"]["asof"], NOW // D * D - 3 * D)
            self.assertTrue(cs["spx"]["sub"].endswith(old), cs["spx"]["sub"])
            self.assertEqual(cs["fng"]["asof"], NOW // D * D)
            for k in ("fng", "funding", "ls"):
                self.assertTrue(cs[k]["sub"].endswith(today), (k, cs[k]["sub"]))
            # a card is as old as its slowest fresh source; a late source is not counted
            self.assertEqual(cs["funding"]["asof"], NOW - 600)
            self.assertEqual(cs["ls"]["asof"], NOW - 600)
            page = text(U.page(lang, {"M": m, lang: (cs, T.summary(m, lang, cs))}))
            self.assertIn(old, page)
            self.assertIn(today, page)

    def test_a_card_without_a_reading_is_not_on_the_page(self):
        m = self.m()
        cs = T.cards(m, "en")
        html = U.page("en", {"M": m, "en": (cs, T.summary(m, "en", cs))})
        for k in ("spx", "funding", "ls", "fng"):
            self.assertIn(f"id={k}>", html)
        for k in ("us10y", "dxy", "ff", "oi", "cbp", "dom", "stable", "liq", "kitovi", "zidovi", "dvol", "memes",
                  "fcoins"):
            self.assertNotIn(k, cs)
            self.assertNotIn(f"id={k}>", html)


if __name__ == "__main__":
    unittest.main()
