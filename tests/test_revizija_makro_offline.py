"""Revizija 7.12.2026., paket "makro" (prijedlog 3): numbers and labels on the market pages that contradicted each other.

  - /macro-situation: one funding number for the headline, the verdict and the summary, with "around zero" for a
    reading too small to name a paying side (makro-1); the long/short sentences from one reading (makro-2); the
    resting rate is never "higher than usual" (makro-7); every card says which day its number is from and a card
    without a reading is not on the page (live check)
  - /solana-market, /solana-dex-volume: the strip above the numbers is the last full day, named and dated, from the
    same daily series as the tables (it read "last 24 hours" over a day-old figure, makro-3); a DEX's share is its
    part of the headline total (makro-6)
  - /best-time-to-trade-crypto: the hand-typed "entries in the US session were the most expensive" is gone; the
    sentence says what the page measures for its busiest session, or nothing (makro-4); the source line names
    the real sources (makro-5); "rose 50%+ within 24 h" is said to be the peak before costs (ostalo-9)
  - /graduation-survival: a survival figure for an age is shown only once enough tokens of the group are old enough
    to have reached it, a dash until then (December read "7 days: 5,2 %" for tokens younger than 7 days, liste-9);
    "with minute candles" counts the same filtered graduations as "tracked" (liste-10, ostalo-4); the API card says
    how far back the history has got, not only where it is heading (ostalo-7)
  - the two Telegram blog posts: 40,772 means one thing (calls a person wrote) in both posts and both languages,
    the chart carries the total of all posts, and the bot share says what it is a share of (ostalo-5)
  - /telegram-channels: the follower pass counts the channels the public pages show first and the rest in the order of
    their last attempt (it recounted the start of the alphabet and never reached the rest); the page says "once a
    week" only while its counts are that fresh, otherwise how many are older and since when; a change column without
    a value is not drawn and a change over three weeks is not printed under "7 days" (ostalo-6)
No network, no keys: every input is written here.

    python3 -m unittest tests.test_revizija_makro_offline
"""
import copy
import json
import os
import re
import sys
import tempfile
import time
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import analyze as LA, store as lstore  # noqa: E402
from makrosit import tumac as T  # noqa: E402
from market import collect as mcollect, store as mstore  # noqa: E402
from tests import test_longtailui_offline as ltbase  # noqa: E402
from tests import test_marketpub_offline as mbase  # noqa: E402
from tests import test_telegram_1911_offline as tgbase  # noqa: E402
from tg import pratitelji, store as tstore  # noqa: E402
from ui import blog  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from ui import makrosit as U  # noqa: E402
from ui import marketpub as MP  # noqa: E402
from ui import public  # noqa: E402
from ui import javniteret, seoindex, telegrampub  # noqa: E402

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


class MarketPages(unittest.TestCase):
    """The synthetic market.db + kol.db of tests/test_marketpub_offline, plus an hourly snapshot that says something
    else than the daily series (the page must not show it as "the last 24 hours")."""

    @classmethod
    def setUpClass(cls):
        mbase.MarketPub.setUpClass()
        cls.addClassCleanup(mbase.MarketPub.tearDownClass)
        con = mstore.connect(mstore.DB)
        hour = mbase.NOW // 3600 * 3600
        for ts, k in ((hour, 1.0), (hour - D, 3.0)):
            con.executemany("INSERT OR REPLACE INTO snap VALUES (?,?,?,?)",
                            [(ts, "all:launchpad", 999e6 * k, 0), (ts, "all:dex", 9.99e9 * k, 0),
                             (ts, "all:terminal", 9.9e8 * k, 0)])
        con.commit()
        con.close()
        MP.snapshot(force=True)
        public._cache.clear()

    def strip(self, path):
        html = public.route(path)[1].decode()
        self.assertIn("class=livebar", html)
        return html.split("<div class=livebar>")[1].split("</div>")[0]

    def test_strip_is_the_last_full_day_from_the_daily_series(self):
        d = MP.snapshot()
        day, ser = d["day"], d["ser"]
        for path, lang, title, vs, gone in (
                ("/solana-market", "en", "Last full day", "vs the day before", ("Last 24 hours", "read at")),
                ("/solana-dex-volume", "en", "Last full day", "vs the day before", ("Last 24 hours", "read at")),
                ("/hr/solana-trziste", "hr", "Zadnji puni dan", "prema danu prije", ("Zadnja 24 sata", "očitano u"))):
            raw = self.strip(path)
            bar = text(raw)
            self.assertIn(f"{title} ({MP._date(day, lang, year=False)})", bar)
            self.assertIn(vs, bar)
            for g in gone + ("24 h",):
                self.assertNotIn(g, bar)
            self.assertNotIn("lvdot", raw)                       # no "live" dot on a figure of a finished day
            for k in ("launchpad", "dex", "terminal"):
                v, p = ser[k][day], ser[k][day - D]
                self.assertIn(f"{MP.usd(v, lang)} {MP.pct(v / p - 1, lang)}", bar, (path, k))
            self.assertNotIn(MP.usd(999e6, lang), bar)           # the hourly snapshot is not what the strip shows
            self.assertNotIn("-67%", bar)

    def test_strip_needs_a_day(self):
        self.assertEqual(MP.livebar({"day": None, "ser": {}}, "en"), "")
        self.assertEqual(MP.livebar({"day": mbase.DAY, "ser": {"launchpad": {}}}, "hr"), "")
        one = MP.livebar({"day": mbase.DAY, "ser": {"launchpad": {mbase.DAY: 5e6}}}, "en")   # no day before: no change
        self.assertIn("$5.0M", one)
        self.assertNotIn("%", one)

    def test_best_time_says_what_it_measures(self):
        h = MP.snapshot()["hours"]
        us = h["sess"]["us"]
        self.assertEqual(max(h["sess"], key=lambda k: h["sess"][k]["vol"]), "us")
        en = text(public.route("/best-time-to-trade-crypto")[1].decode())
        hr = text(public.route("/hr/najbolje-vrijeme-za-trgovanje-kriptom")[1].decode())
        self.assertNotIn("most expensive", en)
        self.assertNotIn("najskuplj", hr)
        self.assertIn(f"In our data the United States session has the most volume ({MP.pct(us['vol'], signed=False)} of "
                      f"the day), and {MP.pct(us['rate'], signed=False)} of the influencer calls posted in it rose 50%+ "
                      f"within 24 h, against {MP.pct(h['rate'], signed=False)} of all calls.", en)
        self.assertIn(f"Kod nas najviše volumena ima sesija SAD ({MP.pct(us['vol'], 'hr', signed=False)} dnevnog "
                      f"volumena), a {MP.pct(us['rate'], 'hr', signed=False)} poziva influencera objavljenih u njoj "
                      f"naraslo je 50%+ u 24 h, prema {MP.pct(h['rate'], 'hr', signed=False)} svih poziva.", hr)
        self.assertIn("from 10,650 tokens", en)                  # the citation of the linked study stays

    def test_best_time_says_that_the_fifty_percent_is_a_peak(self):
        """ostalo-9: "44% rose 50%+ within 24 h" next to the pricing page's "the median call ended at -39% after
        cost": the first is the highest price of the 24 hours, and the page did not say so."""
        en = text(public.route("/best-time-to-trade-crypto")[1].decode())
        hr = text(public.route("/hr/najbolje-vrijeme-za-trgovanje-kriptom")[1].decode())
        self.assertIn("at any moment of those 24 hours, before trading costs. It is not where the call ended.", en)
        self.assertIn("u bilo kojem trenutku tih 24 sata", hr)
        self.assertIn("prije troška trgovanja. To nije ishod na kraju.", hr)

    def test_best_time_makes_no_claim_on_thin_data(self):
        d = copy.deepcopy(MP.snapshot())
        for v in d["hours"]["sess"].values():
            v["n"] = 12
        with mock.patch.object(MP, "snapshot", return_value=d):
            for lang, said in (("en", "session has the most volume"), ("hr", "Kod nas najviše volumena")):
                page = text(MP.besttime(lang))
                self.assertNotIn(said, page)
                self.assertNotIn("most expensive", page)
                self.assertNotIn("najskuplj", page)
                self.assertIn("fast traders are awake too." if lang == "en" else "brzi trejderi su budni.", page)

    def test_best_time_names_its_real_sources(self):
        for path, own, llama, old in (
                ("/best-time-to-trade-crypto", "MemeSonar's own tracking for the hours", "DefiLlama for the volume by weekday",
                 ("DefiLlama for volume", "Volumes are what DefiLlama reports for Solana;")),
                ("/hr/najbolje-vrijeme-za-trgovanje-kriptom", "MemeSonarovo vlastito praćenje za sate",
                 "DefiLlama za volumen po danu u tjednu", ("DefiLlama za volumen,", "Volumeni su ono što DefiLlama"))):
            html = public.route(path)[1].decode()
            asof = html.split("class=asof")[1].split("</p>")[0]
            self.assertIn(own, asof)
            self.assertIn(llama, asof)
            for o in old:
                self.assertNotIn(o, html)
        self.assertIn("Volumes are what DefiLlama reports for Solana;", public.route("/solana-market")[1].decode())

    def test_dex_share_is_of_the_headline_total(self):
        """makro-6: "$12.04B" on top, "$2.29B ... 20.1%" in the table (it is 19.0 % of that total)."""
        con = mstore.connect(mstore.DB)
        con.executemany("INSERT OR REPLACE INTO daily VALUES (?,?,?)",
                        [(mbase.DAY - i * D, mcollect.WHOLE, 2.5e9) for i in range(120)])
        con.commit()
        con.close()
        try:
            MP.snapshot(force=True)
            public._cache.clear()
            d = MP.snapshot()
            d7 = MP._sum7(d["ser"]["dex"], d["day"])
            self.assertAlmostEqual(d7, 7 * 2.5e9)
            top = d["plats"]["dex"][0]
            listed = sum(p["v7"] for p in d["plats"]["dex"])
            self.assertGreater(d7, listed * 1.2)
            page = text(public.route("/solana-dex-volume")[1].decode())
            self.assertIn(MP.usd(d7), page)
            self.assertIn(f"({MP.pct(top['v7'] / d7, signed=False, dec=1)} of the total)", page)
            self.assertNotIn(f"({MP.pct(top['v7'] / listed, signed=False, dec=1)} of the total)", page)
        finally:
            con = mstore.connect(mstore.DB)
            con.execute("DELETE FROM daily WHERE slug=?", (mcollect.WHOLE,))   # the temporary test database only
            con.commit()
            con.close()
            MP.snapshot(force=True)
            public._cache.clear()


class SurvivalAges(unittest.TestCase):
    """liste-9: Kaplan-Meier carries the last value forward, so a young group had a "7 days" number."""

    def young(self, n=60):
        """A month of graduations 1 to 5 days old: 95 % dead within hours, the rest alive at their current age."""
        items = []
        for i in range(n):
            age_h = 24 + (i * 96.0) / n
            dead = i % 20 != 0
            items.append({"created_ts": int(NOW - age_h * 3600), "event": 3.0 if dead else None,
                          "last": 3.0 if dead else age_h})
        return items

    def test_old_enough_counts_ages_not_survivors(self):
        created = [NOW - 2 * H, NOW - 30 * H, NOW - 8 * D, None]
        self.assertEqual(LA.old_enough(created, NOW), {1: 3, 6: 2, 24: 2, 72: 1, 168: 1})
        self.assertEqual(LA.old_enough([], NOW, (24, 168)), {24: 0, 168: 0})

    def test_young_month_has_a_dash_for_seven_days(self):
        g = L._lite(self.young(), NOW)
        self.assertEqual((g["n"], g["old24"], g["old168"]), (60, 60, 0))
        self.assertAlmostEqual(g["s168"], 0.05, places=3)       # the carried-forward value still sits in the data
        for lang, shown in (("en", "5.0%"), ("hr", "5,0 %")):
            html = L.months_html({"months": {"2026-12": {"pump.fun": g}}}, lang)
            self.assertIn(f"<td class=n>{shown} / –<small>60</small></td>", html)
            self.assertNotIn(f"/ {shown}<small>", html)
            chart24, chart7 = html.split("<svg")[1], html.split("<svg")[2]
            self.assertEqual((chart24.count("<circle"), chart7.count("<circle")), (1, 0))
        f30 = L.first30_html({"first30": {"top5_lt30": g}, "n_snipers": 60}, "en")
        self.assertIn("<div class=lt-br>7 d<i></i><strong>–</strong></div>", f30)
        self.assertIn("<strong>5.0%</strong>", f30)             # its 24 hours are old enough

    def test_too_young_for_a_day_has_two_dashes(self):
        items = [{"created_ts": NOW - 5 * H, "event": 1.0, "last": 1.0} for _ in range(40)]
        g = L._lite(items, NOW)
        self.assertEqual((g["old24"], g["old168"]), (0, 0))
        self.assertIn("<td class=n>– / –<small>40</small></td>",
                      L.months_html({"months": {"2026-12": {"pump.fun": g}}}, "en"))

    def test_an_old_group_with_few_survivors_keeps_its_numbers(self):
        """300 graduations a month ago, 9 still alive: only 9 are "still followed" at 7 days, but all 300 are old
        enough, so the 3 % is a real seven-day figure and stays on the page."""
        items = [{"created_ts": NOW - 30 * D, "event": None if i < 9 else 5.0, "last": 720.0 if i < 9 else 5.0}
                 for i in range(300)]
        g = L._lite(items, NOW)
        self.assertEqual((g["at168"], g["old168"]), (9, 300))
        self.assertIn("<td class=n>3.0% / 3.0%<small>300</small></td>",
                      L.months_html({"months": {"2026-11": {"pump.fun": g}}}, "en"))

    def test_data_built_without_the_count_shows_no_number(self):
        g = {"n": 60, "s24": 0.2, "s168": 0.05, "at24": 12, "at168": 3, "half_dead_h": 2.0}
        self.assertIn("<td class=n>– / –<small>60</small></td>", L.months_html({"months": {"2026-12": {"bags": g}}}, "en"))


class SurvivalPage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        L.drop_cache()
        self.addCleanup(L.drop_cache)

    def test_a_week_young_tracker_shows_no_seven_day_number(self):
        # 9.12.: ported to the Graduation Survival 2 page (main #268). A tracker younger than a week shows its 24-hour
        # survival as a number and its 7-day survival nowhere as a number: "being filled" / "puni se" in the headline
        # and the chart's reading, "–" in the chart's table and its at-risk row, no dot at 7 days, an empty month cell
        p = os.path.join(self.tmp.name, "mlado.db")
        now = int(time.time())
        ltbase.build_db(p, counts={"pump.fun": 90}, recent=90, now=now, sniper_share=1.0, calls_days=1, hostile=False)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            for lang, a24, a7, fill, days7, pct in (
                    ("en", "alive after 1 day", "alive after 7 days", "being filled", "7 days", r"\d[\d.,]*%"),
                    ("hr", "živo nakon 1 dana", "živo nakon 7 dana", "puni se", "7 dana", r"\d[\d.,]* %")):
                html = L.survival_page(lang)
                self.assertIn(f"<div><b><em>{fill}</em></b><span>{a7}</span>", html)
                self.assertRegex(html, rf"<div><b>{pct}</b><span>{a24}</span>")
                fig = html.split('id="fig-alive"')[1].split("</figure>")[0]
                self.assertIn(f"{days7}: {fill}.", re.search(r'<figcaption class="lt-read">(.*?)</figcaption>', fig).group(1))
                rows = {age: cell for lp, age, cell in
                        re.findall(r'<tr><td>([^<]*)</td><td>([^<]*)</td><td class="n">([^<]*)</td>', fig) if lp == "pump.fun"}
                self.assertEqual(rows["7 d"], "–", rows)                     # the chart's table
                self.assertRegex(rows["24 h"], rf"^{pct}$", rows)             # 24 h is there
                svg = re.search(r"<svg.*?</svg>", fig, re.S).group(0)
                texts = re.findall(r"<text[^>]*>(.*?)</text>", svg, re.S)
                self.assertEqual([t for t in texts if "%" in t and t.replace(" ", "") not in ("0%", "25%", "50%", "75%", "100%")],
                                 [], texts)                                  # no percent next to the curve, only the axis
                risk = texts[texts.index("at risk" if lang == "en" else "praćeno") + 1:][:8]   # 1 h ... 90 d
                self.assertEqual(risk[4], "–", risk)                         # nobody at risk at 7 d yet
                dots = re.findall(r"<title>(.*?)</title>", svg)
                self.assertEqual([t for t in dots if t.startswith(days7)], [], dots)          # and no dot at 7 d
                self.assertTrue([t for t in dots if t.startswith(("1 day:", "1 dan:"))], dots)
                month = re.search(r"<tr><td>\d\d/\d{4}</td>(.*?)</tr>", html.split("id=months")[1]).group(1)
                cells = re.findall(r'<td class="n">(.*?)</td>', month)      # n, 1 h, 6 h, 24 h, 3 d, 7 d, ...
                self.assertRegex(cells[3], rf"^{pct}$", cells)
                self.assertNotRegex(cells[5], r"\d", cells)
                first30 = html.split("id=first30")[1]
                self.assertIn("<div class=lt-br>7 d<i></i><strong>–</strong></div>", first30)
                self.assertNotIn("<div class=lt-br>7 d<i><em", first30)
            blk = L.summary()[0]["lt2"]["curve"]["groups"]["all"]["cp"]
        self.assertEqual((blk["168"]["old"], blk["168"]["ripe"]), (0, False))
        self.assertTrue(blk["24"]["ripe"])
        g = L.compute(L._ro(p), now=now)["launchpads"]["pump.fun"]
        self.assertEqual(g["cp"]["168"]["old"], 0)
        self.assertGreaterEqual(g["cp"]["24"]["old"], L.MIN_GROUP)
        self.assertLess(g["span_h"], 168)

    def test_a_copy_written_before_this_version_is_not_shown(self):
        p = os.path.join(self.tmp.name, "survival.db")
        ltbase.build_db(p, counts={"pump.fun": 40}, calls_days=1, hostile=False)
        old = L.compute(L._ro(p), now=ltbase.NOW)
        old.pop("v")
        old["launchpads"]["pump.fun"]["n"] = 123456                          # a marker only the old copy has
        with open(L._cache_file(p), "w") as f:
            json.dump(old, f)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            d, state = L.summary()
        self.assertEqual(state, "ok")
        self.assertEqual(d["v"], L.DATA_V)
        self.assertEqual(d["launchpads"]["pump.fun"]["n"], 40)

    def test_the_history_job_says_how_far_back_it_has_got(self):
        """ostalo-7: the API card said "back to PumpSwap's start (March 2025)", the survival page "from 1 Sep 2026"."""
        p = os.path.join(self.tmp.name, "survival.db")
        ltbase.build_db(p, counts={"pump.fun": 40}, calls_days=1, hostile=False)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            first = L.summary()[0]["totals"]["first_ts"]
            card = unescape(text(L.api_page("en")))
            window = unescape(text(L.survival_page("en")))
        day = L._date(first, "en")
        self.assertNotIn("back to PumpSwap's start (March 2025)", card)
        # 8.12. (HK-KARTICA, H3): the card names no start month at all; the date below is where the data have got to
        self.assertNotIn("March 2025", card)
        self.assertIn(f"So far the data reach back to {day}.", card)
        self.assertIn(f"Graduations from {day} to", window)                  # the same day as the survival page's window

    def test_minute_candles_count_the_same_graduations_as_tracked(self):
        """liste-10 / ostalo-4: "7.830 tracked" above "8.173 with minute candles"."""
        p = os.path.join(self.tmp.name, "survival.db")
        ltbase.build_db(p, counts={"pump.fun": 50}, calls_days=1, hostile=False)
        con = lstore.connect(p)
        pools = [r[0] for r in con.execute("SELECT pool FROM pools ORDER BY pool")]
        tok = con.execute("SELECT token FROM pools WHERE pool=?", (pools[0],)).fetchone()[0]
        # two pools the page does not count as graduations: a later pool of an old token (too big at its start) and a
        # second pool of a token already counted. Both have minute candles.
        con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, launchpad) "
                    "VALUES ('VelikiPool', 'VelikiToken', 'BIG / SOL', 'pumpswap', ?, ?, 0.002, 2000000, 1, 0.002, 'pump.fun')",
                    (ltbase.NOW - 9 * D, ltbase.NOW - D))
        con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, launchpad) "
                    "VALUES ('DrugiPool', ?, 'DUP / SOL', 'pumpswap', ?, ?, 0.00005, 50000, 1, 0.00005, 'pump.fun')",
                    (tok, ltbase.NOW - D, ltbase.NOW - D))
        for pool in ("VelikiPool", "DrugiPool"):
            con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, ltbase.NOW - 7200, 1e-4, 1e-4, 1e-4, 1e-4, 900))
        con.executemany("INSERT INTO early (pool, src, n_min) VALUES (?, 'test', ?)",
                        [(x, 360) for x in pools[:30]] + [(pools[30], 0), ("VelikiPool", 360), ("DrugiPool", 360)])
        con.commit()
        con.close()
        d = L.compute(L._ro(p), now=ltbase.NOW)
        self.assertEqual(d["totals"]["n"], 50)
        self.assertEqual(d["totals"]["minute"], 30)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            page = text(L.survival_page("en"))
        self.assertIn("30 with minute candles", page)


class TelegramBlogNumbers(unittest.TestCase):
    """ostalo-5: one post called 40,772 "posts with a contract address", its sister post "real calls"; the text said
    "almost half of everything with an address is bots" (36,600 of 40,772 reads as 90 %)."""

    POSTS = ("best-crypto-telegram-channels", "memecoin-telegram-groups-explained")
    N = {"en": {"all": "80,658", "person": "40,772", "bot": "36,600", "fwd": "3,286", "ch": "1,916"},
         "hr": {"all": "80.658", "person": "40.772", "bot": "36.600", "fwd": "3.286", "ch": "1.916"}}

    def page(self, en_slug, lang):
        return blog.page(blog.get_en(en_slug, lang)["slug"], lang)

    def rows(self, html):
        """{value text: (label, note)} of the bar chart that holds the post counts."""
        fig = next(f for f in re.findall(r"<figure class=bv.*?</figure>", html, re.S) if re.search(r"40[.,]772", f))
        return {v: (lab, note) for lab, v, note in
                re.findall(r"<tr><td>(.*?)</td><td class=n>(.*?)</td><td class=mut>(.*?)</td></tr>", fig)}

    def test_40772_means_calls_a_person_wrote_everywhere(self):
        for slug in self.POSTS:
            for lang, word in (("en", "person"), ("hr", "osob")):
                n = self.N[lang]
                lab, note = self.rows(self.page(slug, lang))[n["person"]]
                self.assertIn(word, lab, (slug, lang))
                self.assertNotIn(n["ch"], note, (slug, lang))       # "from 1,916 channels" belongs to the total

    def test_the_chart_has_the_total_and_it_is_the_sum_of_the_kinds(self):
        def num(x):
            return int(re.sub(r"[.,]", "", x))
        for lang in ("en", "hr"):
            n = self.N[lang]
            rows = self.rows(self.page(self.POSTS[0], lang))
            self.assertIn(n["all"], rows, lang)
            self.assertIn(n["ch"], rows[n["all"]][1], lang)
            self.assertEqual(num(n["all"]), sum(num(n[k]) for k in ("person", "bot", "fwd")))
            for k in ("person", "bot", "fwd"):
                self.assertIn(n[k], rows, (lang, k))
            # the sister post draws the three kinds; its caption carries the same total
            self.assertIn(n["all"], self.page(self.POSTS[1], lang), lang)

    def test_the_bot_share_says_what_it_is_a_share_of(self):
        old = {"en": ("everything posted with a contract address", "everything with an address is a template",
                      "47 % of all posts with a contract address", "47 % of all Telegram posts"),
               "hr": ("svega objavljenog s adresom", "svega s adresom je predložak",
                      "47 % svih objava s adresom", "47 % svih Telegram objava")}
        for slug in self.POSTS:
            for lang in ("en", "hr"):
                n = self.N[lang]
                t = text(self.page(slug, lang))
                for phrase in old[lang]:
                    self.assertNotIn(phrase, t, (slug, lang))
                # 47 % = 36,600 of (36,600 + 40,772): wherever the share is printed, both counts stand next to it
                self.assertEqual(round(100 * 36600 / (36600 + 40772)), 47)
                for m in re.finditer(r"47 %", t):
                    near = t[max(0, m.start() - 220):m.end() + 220]
                    self.assertIn(n["bot"], near, (slug, lang, near))
                    self.assertIn(n["person"], near, (slug, lang, near))

    def test_measured_calls_are_a_share_of_the_calls_a_person_wrote(self):
        for lang, n, of in (("en", "2,194", "2,194 of 40,772"), ("hr", "2.194", "2.194 od 40.772")):
            html = self.page(self.POSTS[0], lang)
            self.assertIn(of, text(html), lang)
            self.assertIn("40", self.rows(html)[n][1], lang)        # the row says which calls it is a part of


def quiet(*a):
    pass


class TelegramCounter(tgbase.Tmp):
    """ostalo-6, the job: on 7.12. only names beginning with "a" had a new count on the public list."""
    T0 = 1_796_700_000   # 2026-12-08

    def db(self, names, status="active", **cols):
        con = tstore.connect(self.p("tg.db"))
        keys = "".join(", " + k for k in cols)
        con.executemany(f"INSERT INTO channels (name, status{keys}) VALUES (?, ?{', ?' * len(cols)})",
                        [(n, status, *cols.values()) for n in names])
        con.commit()
        return con

    def run_pass(self, con, now, fetch, limit, shown=()):
        """One pass as start.sh runs it (no argument says which channels come first): the pass asks the public list
        itself. -> (names asked in order, the pass record)."""
        asked = []

        def traced(name):
            asked.append(name)
            return fetch(name)
        with mock.patch.object(seoindex, "tg_filtered", lambda now=None: {n: 12 for n in shown}):
            out = pratitelji.run(con, now, fetch=traced, sleep=lambda s: None, log=quiet, limit=limit)
        return asked, out

    def test_the_channels_a_public_page_shows_are_counted_first(self):
        names = [f"a{i:03d}chan" for i in range(30)] + ["zebra_calls", "yeti_gems"]
        con = self.db(names)
        asked, out = self.run_pass(con, self.T0, lambda n: tgbase.page("2K"), 5, shown=("Zebra_Calls", "yeti_gems"))
        self.assertEqual(asked[:2], ["yeti_gems", "zebra_calls"])      # before the 30 names ahead of them in the alphabet
        got = {k for (k,) in con.execute("SELECT kanal FROM tg_pratitelji")}
        self.assertLessEqual({"yeti_gems", "zebra_calls"}, got)
        self.assertEqual((out["first"], out["asked"], out["rows"]), (2, 5, 5))
        con.close()

    def test_the_pass_reads_the_public_list_itself(self):
        """Nothing mocked between the job and the list: kol.db says which channels the public pages show."""
        names = [f"a{i:03d}chan" for i in range(10)] + ["zebra_calls"]
        con = self.db(names)
        # 8.12. (merge with influenceri): one token per call; repeats of one token count as one clean call
        calls = [(f"tg:zebra_calls/{j}", f"{tgbase.TOK[:-3]}{j:03d}", "tg:zebra_calls", tgbase.NOW - (3 + j) * D, 0.1,
                  0.2, 100_000, 0.5, 0.1) for j in range(12)]
        asked = []

        def fetch(name):
            asked.append(name)
            return tgbase.page("4K")
        with mock.patch.dict(os.environ, {"TG_DB": self.p("tg.db"), "KOL_DB": self.kol(calls)}):
            self.assertEqual(pratitelji._javni(), {"zebra_calls"})
            pratitelji.run(con, self.T0, fetch=fetch, sleep=lambda s: None, log=quiet, limit=2)
        self.assertEqual(asked, ["zebra_calls", "a000chan"])
        con.close()

    def test_a_long_list_is_walked_to_its_end_not_restarted_every_week(self):
        """30 channels, 3 pages a pass, one pass a day: in name order with a weekly period the pass would count the
        first 21 names over and over and never reach the last 9."""
        names = [f"chan_{i:02d}x" for i in range(30)]
        con = self.db(names)
        seen = set()
        for day in range(10):
            asked, _out = self.run_pass(con, self.T0 + day * D, lambda n: tgbase.page("1K"), 3)
            self.assertEqual(len(asked), 3)
            seen.update(asked)
        self.assertEqual(seen, set(names))
        con.close()

    def test_a_channel_that_cannot_be_read_does_not_hold_the_line(self):
        names = ["aa_dead1", "ab_dead2", "ac_live1", "ad_live2", "ae_live3", "af_live4"]
        con = self.db(names)

        def fetch(name):
            if "dead" in name:
                return "<html>redirect</html>"                          # no counter on the page
            return tgbase.page("3K")
        first, out1 = self.run_pass(con, self.T0, fetch, 2)
        self.assertEqual(first, ["aa_dead1", "ab_dead2"])
        second, out2 = self.run_pass(con, self.T0 + D, fetch, 2)
        self.assertEqual(second, ["ac_live1", "ad_live2"])               # not the two dead ones again
        self.assertEqual((out1["rows"], out1["fails"], out1["nopage"], out2["rows"]), (0, 2, 2, 2))
        third, _out = self.run_pass(con, self.T0 + 2 * D, fetch, 4)
        self.assertEqual(third, ["ae_live3", "af_live4", "aa_dead1", "ab_dead2"])   # their turn comes again, last
        self.assertEqual(con.execute("SELECT COUNT(*) FROM channels").fetchone()[0], 6)   # nothing leaves the list
        con.close()

    def test_no_more_pages_than_before_and_no_priority_without_the_list(self):
        """A guard, true before and after: the cap of a pass is what it was, and a public list that cannot be read
        does not stop the count."""
        con = self.db([f"chan_{i:03d}" for i in range(40)])
        asked = []

        def fetch(name):
            asked.append(name)
            return tgbase.page("1K")
        with mock.patch.object(seoindex, "tg_filtered", side_effect=RuntimeError("no kol.db")):
            out = pratitelji.run(con, self.T0, fetch=fetch, sleep=lambda s: None, log=quiet, limit=7)
        self.assertEqual((len(asked), out["rows"], out["due"]), (7, 7, 40))
        self.assertEqual(pratitelji.MAX_PER_PASS, 400)
        con.close()

    def test_the_old_readers_count_is_kept_as_a_row_before_it_is_overwritten(self):
        old = self.T0 - 20 * D
        con = self.db(["alpha_calls"], subs=900, checked_ts=old, fails=0)
        con.execute("INSERT INTO channels (name, status, subs, checked_ts, fails) VALUES ('beta_calls', 'active', 500, ?, 2)",
                    (old,))
        con.commit()
        self.run_pass(con, self.T0, lambda n: tgbase.page("1,000"), 5)
        rows = con.execute("SELECT kanal, ts, pratitelji FROM tg_pratitelji ORDER BY kanal, ts").fetchall()
        self.assertEqual(rows, [("alpha_calls", old, 900), ("alpha_calls", self.T0, 1000),
                                ("beta_calls", self.T0, 1000)])        # beta: its old count has no sure day
        self.run_pass(con, self.T0 + 7 * D, lambda n: tgbase.page("1,100"), 5)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM tg_pratitelji").fetchone()[0], 5)   # kept once, not again
        con.close()

    def test_a_change_is_printed_only_for_its_own_period(self):
        con = self.db(["alpha_calls", "beta_calls", "gamma_calls"])
        con.executemany("INSERT INTO tg_pratitelji VALUES (?,?,?)", [
            ("alpha_calls", self.T0 - 21 * D, 1000), ("alpha_calls", self.T0, 1500),       # three weeks apart
            ("beta_calls", self.T0 - 8 * D, 700), ("beta_calls", self.T0, 800),            # a week and a late pass
            ("gamma_calls", self.T0 - 60 * D, 100), ("gamma_calls", self.T0 - 33 * D, 200),
            ("gamma_calls", self.T0 - 7 * D, 390), ("gamma_calls", self.T0, 400)])
        con.commit()
        con.close()
        rows = {r["kanal"]: r for r in pratitelji.pregled(self.p("tg.db"))}
        self.assertEqual((rows["alpha_calls"]["d7"], rows["alpha_calls"]["d30"]), (None, None))
        self.assertEqual((rows["beta_calls"]["d7"], rows["beta_calls"]["d30"]), (100, None))
        self.assertEqual((rows["gamma_calls"]["d7"], rows["gamma_calls"]["d30"]), (10, 200))


class TelegramPage(tgbase.Tmp):
    """ostalo-6, the page: "counted once a week" stood over 170 of 179 counts that were three weeks old."""

    def setUp(self):
        super().setUp()
        self.T0 = int(time.time())                                       # the page reads the clock: counts relative to it
        self.names = [f"chan{i:02d}calls" for i in range(20)]
        con = tstore.connect(self.p("tg.db"))
        con.executemany("INSERT INTO channels (name, status, subs, checked_ts) VALUES (?, 'active', ?, ?)",
                        [(n, 1000 + i, self.T0 - 20 * D) for i, n in enumerate(self.names)])
        con.commit()
        con.close()
        env = mock.patch.dict(os.environ, {"TG_DB": self.p("tg.db")})
        env.start()
        self.addCleanup(env.stop)
        listed = mock.patch.object(seoindex, "tg_channels", lambda: ({n: 12 for n in self.names}, True))
        listed.start()
        self.addCleanup(listed.stop)
        one = mock.patch.object(seoindex, "tg_listed", lambda ch: ch in self.names)
        one.start()
        self.addCleanup(one.stop)
        javniteret.forget()
        self.addCleanup(javniteret.forget)

    def count(self, names, ts, n=2000):
        con = tstore.connect(self.p("tg.db"))
        con.executemany("INSERT INTO tg_pratitelji VALUES (?,?,?)", [(k, ts, n) for k in names])
        con.commit()
        con.close()
        javniteret.forget()

    def test_old_counts_are_not_called_weekly(self):
        self.count(self.names[:1], self.T0 - D)                          # 1 of 20 is fresh, 19 are 20 days old
        day = time.strftime("%Y-%m-%d", time.gmtime(self.T0 - 20 * D))
        for lang, bad, said in (
                ("en", ("once a week", "updated weekly"), f"Counts older than a week: 19 of 20, the oldest from {day}."),
                ("hr", ("jednom tjedno", "tjedno |"), f"Brojanja starijih od tjedan dana: 19 od 20, najstarije od {day}.")):
            html = telegrampub.hub(lang)
            for b in bad:
                self.assertNotIn(b, html, lang)                          # title, description and lead
            self.assertIn(said, html, lang)
        self.assertIn("<title>Crypto Telegram call channels: follower counts | MemeSonar</title>",
                      telegrampub.hub("en"))

    def test_croatian_lead_has_one_full_stop_after_the_date(self):
        # review 8.12.: SINCE["hr"] ends with its own full stop, so "do {since}." printed "19. 11. 2026.."
        self.count(self.names, self.T0 - 2 * D)
        html = telegrampub.hub("hr")
        self.assertNotIn("2026..", html)
        self.assertIn("do 19. 11. 2026. Pratitelje brojimo", html)

    def test_fresh_counts_keep_the_weekly_sentence(self):
        self.count(self.names, self.T0 - 2 * D)
        en, hr = telegrampub.hub("en"), telegrampub.hub("hr")
        self.assertIn("Their followers are counted once a week from the channel's public page. Since", en)
        self.assertIn("<title>Crypto Telegram call channels: follower counts, updated weekly", en)
        self.assertIn("Pratitelje brojimo jednom tjedno s javne stranice kanala. Od", hr)
        self.assertNotIn("older than a week", en)

    def test_a_few_old_counts_are_named(self):
        self.count(self.names[1:], self.T0 - 2 * D)                      # 1 of 20 could not be counted
        en, hr = telegrampub.hub("en"), telegrampub.hub("hr")
        self.assertIn("counted once a week from the channel's public page. Counts older than a week: 1 of 20; "
                      "the last column shows the day of each count.", en)
        self.assertIn("jednom tjedno s javne stranice kanala. Brojanja starijih od tjedan dana: 1 od 20; zadnji stupac "
                      "pokazuje dan svakog brojanja.", hr)

    def test_a_change_column_without_a_value_is_not_drawn(self):
        self.count(self.names, self.T0 - D)                              # one count each: no change to show yet
        for lang, c7, c30, last in (("en", "7 days", "30 days", "Counted"), ("hr", "7 dana", "30 dana", "Brojano")):
            html = telegrampub.hub(lang)
            head = html[html.index("<thead>"):html.index("</thead>")]
            self.assertNotIn(c7, head, lang)
            self.assertNotIn(c30, head, lang)
            self.assertIn(last, head, lang)
            row = html[html.index("<tbody><tr>"):html.index("</tr>", html.index("<tbody><tr>"))]
            self.assertEqual(row.count("<td"), len(re.findall(r"<th[ >]", head)), lang)
            self.assertNotIn("–", row, lang)
        self.count(self.names[:1], self.T0 - 8 * D, 1900)                # one channel has a count a week earlier
        html = telegrampub.hub("en")
        head = html[html.index("<thead>"):html.index("</thead>")]
        self.assertIn("7 days", head)
        self.assertNotIn("30 days", head)
        self.assertIn("+100", html)

    def test_a_channel_card_with_an_old_count_gives_its_day(self):
        day = time.strftime("%Y-%m-%d", time.gmtime(self.T0 - 20 * D))
        en = telegrampub.profile(self.names[0], "en")
        hr = telegrampub.profile(self.names[0], "hr")
        self.assertNotIn("once a week", en)
        self.assertNotIn("jednom tjedno", hr)
        self.assertIn(f"Followers: 1,000. Counted on {day} from the channel's public page.", en)
        self.assertIn(f"Pratitelja: 1.000. Brojano {day} s javne stranice kanala.", hr)
        self.count(self.names[:1], self.T0 - D, 1234)
        fresh = telegrampub.profile(self.names[0], "en")
        self.assertIn("Followers: 1,234. Counted once a week from the channel's public page.", fresh)


class LastDayStrip(unittest.TestCase):
    """Review 8.12.: "vs the day before" stood on the strip even when no number on it had a day before to compare."""

    def test_no_comparison_words_without_a_comparison(self):
        day = 1796601600
        for lang, vs in (("en", "vs the day before"), ("hr", "prema danu prije")):
            only = MP.livebar({"day": day, "ser": {"dex": {day: 1e9}}}, lang)
            self.assertIn("class=livebar", only, lang)
            self.assertNotIn(vs, only, lang)
            both = MP.livebar({"day": day, "ser": {"dex": {day: 1e9, day - D: 2e9}}}, lang)
            self.assertIn(vs, both, lang)
            self.assertIn("-50%", both, lang)

if __name__ == "__main__":
    unittest.main()
