"""Audit of 7 Dec 2026, proposal 11 ("one state card and four charts that react"), on /macro-situation and
/hr/makro-situacija (ui/makrosit.py):

  - "Market now": one line each for Solana DEX volume, Bitcoin funding, the betting ratio and new-token survival,
    then ONE chart (ui/graf) with four tabs: Solana volume, funding, fear and greed, new tokens;
  - the static charts without axes (line, cols, xcols, dual) are not drawn any more: each is one line with its numbers;
  - the Hyperliquid whale card stays right after the chart, outside "More", byte for byte as in the fixture (made by
    the code before this change, its words renewed on 28.12.: tests/fixtures/makro/kitovi_card_*.html);
  - the headline facts of the Solana market pages (season index, launchpads, launchpad and DEX volume, best time) sit
    inside "More";
  - the survival sentence reads the tracker's own summary: the Graduation Survival 2 block when it gives a number,
    else today's month table, else nothing (no sentence, no tab);
  - the number and its words agree (funding: sign and paying side; long/short: the ratio as shown and the side).
Offline: synthetic market.db / kol.db (tests/test_marketpub_offline) and the makro fixture (tests/test_makrosit_offline).
"""
import calendar
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import dodaci  # noqa: E402
from makrosit import tumac as T  # noqa: E402
from market import store  # noqa: E402
from tests import test_makrosit_offline as TM  # noqa: E402
from tests.test_marketpub_offline import _kol, _market  # noqa: E402
from ui import longtailpub, marketpub  # noqa: E402
from ui import makro_likv  # noqa: E402
from ui import makrosit as U  # noqa: E402
from tests import prekidaci  # noqa: E402

def setUpModule():
    """28.12.: these tests speak of the blocks as they were before a word of makrosit/izvori.json was flipped; the new ones have tests of their own. So they do not run with the real file."""
    global _STANJE
    _STANJE = prekidaci.sve(novo=("signali",))
    _STANJE.start()


def tearDownModule():
    _STANJE.stop()

MONEY = 2   # 17.12.: the M2 and M3 tabs (makrosit/novac.py), present whenever the money supply row is

D = 86400
FIX = os.path.join(TM.ROOT, "tests", "fixtures", "makro")
NOW26 = calendar.timegm((2026, 12, 5, 12, 0, 0))      # the tracker summary's "computed" in the fixtures below
T0 = calendar.timegm((2026, 12, 8, 14, 5, 0))
# the reading the whale-card snapshot was made from (by ui/makrosit.py at a732329, before this change)
KIT = {"n_accounts": 118, "n_pos": 3, "calls": 118, "ts": T0,
       "coins": {"BTC": {"long_usd": 2e6, "short_usd": 1e6, "n_long": 2, "n_short": 1, "mark": 100_000.0},
                 "SOL": {"long_usd": 4e5, "short_usd": 9e5, "n_long": 1, "n_short": 2, "mark": 140.0},
                 "WIF": {"long_usd": 2.5e5, "short_usd": 0.0, "n_long": 1, "n_short": 0, "mark": 0.8}},
       "top": [{"addr": "0x1111…1111", "coin": "BTC", "side": "long", "usd": 2e6, "entry": 99_000.0, "liq": 90_000.0,
                "lev": 5, "dist": -0.1},
               {"addr": "0x2222…2222", "coin": "SOL", "side": "short", "usd": 9e5, "entry": 150.0, "liq": None,
                "lev": 3, "dist": None},
               {"addr": "0x3333…3333", "coin": "WIF", "side": "long", "usd": 2.5e5, "entry": 0.9, "liq": 0.75,
                "lev": 10, "dist": -0.06}]}


def lt2_month(key, s, ripe=True, complete=True, n=900):
    return {"key": key, "n": n, "per_day": 30.0, "cp": {"1": 0.9, "24": s, "168": None}, "ripe": {"24": ripe},
            "coverage": None, "coverage_src": None, "complete": complete}


def lite(n, s24, old24):
    return {"n": n, "s24": s24, "s168": None, "at24": n, "at168": 0, "old24": old24, "old168": 0, "half_dead_h": 9.0}


MONTHS = {"2026-10": {"pump.fun": lite(400, 0.35, 400), "letsbonk": lite(60, 0.28, 60)},
          "2026-11": {"pump.fun": lite(300, 0.41, 280), "letsbonk": lite(50, 0.30, 40), "bags": lite(10, 0.9, 10)}}
LT2 = {"computed": NOW26, "months": MONTHS,
       "lt2": {"months": [lt2_month("2026-09", 0.25), lt2_month("2026-10", 0.27), lt2_month("2026-11", 0.31),
                          lt2_month("2026-12", 0.44, complete=False)]}}
LITE = {"computed": NOW26, "months": MONTHS}
NONE = {"computed": NOW26, "months": {"2026-11": {"pump.fun": lite(15, 0.5, 15), "bags": lite(300, 0.4, 12)}},
        "lt2": {"months": [lt2_month("2026-12", None, ripe=False), lt2_month("2026-11", 0.5, ripe=False)]}}


def text(html):
    main = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html.split("<main", 1)[1], flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", main))


class Survival(unittest.TestCase):
    def test_lt2_block_is_preferred(self):
        sv = U.survival(LT2)
        self.assertIsNone(sv["lp"])                                       # every launchpad together
        self.assertEqual(sv["month"], (2026, 11))                         # newest COMPLETE month (December is not)
        self.assertEqual(U.surv_text(sv, "en", NOW26),
                         "New tokens: of the tokens that left the curve in November, 31% are alive after 24 hours.")
        self.assertEqual(U.surv_text(sv, "hr", NOW26),
                         "Novi tokeni: od tokena koji su u studenome izašli s krivulje, nakon 24 sata živo je 31 %.")
        self.assertEqual(len(sv["lines"]), 1)
        # 9.12. (review): the line holds only the complete months (the block's months are "as found", never a trend);
        # December, not seen from the start, is not drawn
        self.assertEqual([round(v, 2) for _t, v in sv["lines"][0][1]], [0.25, 0.27, 0.31])
        self.assertFalse(sv["partial"])

    def test_lt2_chart_never_mixes_incomplete_months_into_the_line(self):
        """The lt2 months are as found: an older month found weeks later looks healthier (its dead tokens were already
        gone). A line through every month drew a fall in survival that was only our capture."""
        # the shape longtail/lt2.py gives: old months found late (high, incomplete), the live months complete
        blk = {"months": [lt2_month("2025-12", 0.59, complete=False), lt2_month("2026-01", 0.54, complete=False),
                          lt2_month("2026-02", 0.55, complete=False), lt2_month("2026-03", 0.18),
                          lt2_month("2026-04", 0.20)]}
        sv = U.survival({"computed": NOW26, "lt2": blk})
        self.assertEqual(sv["month"], (2026, 4))
        self.assertEqual([round(v, 2) for _t, v in sv["lines"][0][1]], [0.18, 0.20])
        self.assertFalse(sv["partial"])
        # one complete month: the sentence, but no line of one point (ui/graf leaves the tab out)
        one = {"months": blk["months"][:4]}
        sv = U.survival({"computed": NOW26, "lt2": one})
        self.assertEqual((sv["month"], sv["p"]), ((2026, 3), 0.18))
        self.assertEqual(len(sv["lines"][0][1]), 1)
        tabs = U.now_tabs("en", {}, {}, None, sv)
        self.assertEqual([x["key"] for x in tabs], ["surv"])
        from ui import graf
        self.assertEqual(graf.html("t", None, {"tabs": tabs}, "en"), "")
        # no complete month at all: every ripe month is drawn, with the note that months are a partial sample
        none = {"months": blk["months"][:3]}
        sv = U.survival({"computed": NOW26, "lt2": none})
        self.assertEqual(sv["month"], (2026, 2))
        self.assertEqual(len(sv["lines"][0][1]), 3)
        self.assertTrue(sv["partial"])
        self.assertIn(U.T["en"]["n_part"], U.now_tabs("en", {}, {}, None, sv)[0]["note"])

    def test_today_keys_when_there_is_no_lt2_block(self):
        sv = U.survival(LITE)
        self.assertEqual((sv["month"], sv["lp"], sv["p"]), ((2026, 11), "pump.fun", 0.41))
        self.assertEqual(U.surv_text(sv, "en", NOW26), "New tokens: of the pump.fun tokens that left the curve in "
                                                        "November, 41% are alive after 24 hours.")
        self.assertEqual(U.surv_text(sv, "hr", NOW26), "Novi tokeni: od pump.fun tokena koji su u studenome izašli "
                                                        "s krivulje, nakon 24 sata živo je 41 %.")
        names = [n for n, _p in sv["lines"]]
        self.assertEqual(names, ["pump.fun", "letsbonk"])                  # bags: 10 graduations, not shown
        self.assertEqual(len(dict(sv["lines"])["letsbonk"]), 2)

    def test_lt2_without_a_number_falls_back_to_today_keys(self):
        d = dict(LITE, lt2={"months": [lt2_month("2026-11", 0.5, ripe=False), lt2_month("2026-12", None)]})
        self.assertEqual(U.survival(d)["lp"], "pump.fun")

    def test_neither_gives_a_number(self):
        for d in (NONE, {}, None, {"lt2": [], "months": []}, {"lt2": {"months": [{"key": "x"}, 5, None]}},
                  {"months": {"2026-11": {"pump.fun": {"n": "a", "s24": 3}}, "bad": 4}}):
            self.assertIsNone(U.survival(d), d)
            self.assertEqual(U.surv_text(U.survival(d), "en"), "")

    def test_an_older_year_is_named(self):
        d = {"computed": NOW26, "months": {"2025-11": {"pump.fun": lite(300, 0.41, 280)}}}
        self.assertIn("in November 2025, 41%", U.surv_text(U.survival(d), "en", NOW26))
        self.assertIn("u studenome 2025. izašli", U.surv_text(U.survival(d), "hr", NOW26))

    def test_reads_the_trackers_own_summary(self):
        """survival_data() goes through ui/longtailpub.summary(), the function the tracker page calls."""
        from tests.test_longtailui_offline import build_db
        tmp = tempfile.mkdtemp()
        try:
            path = os.path.join(tmp, "survival.db")
            build_db(path)
            with mock.patch.dict(os.environ, {"LONGTAIL_DB": path}):
                longtailpub.drop_cache()
                with mock.patch.object(longtailpub, "summary", wraps=longtailpub.summary) as sm:
                    d = U.survival_data()
                self.assertEqual(sm.call_count, 1)
                self.assertIsInstance(d, dict)
                # 9.12.: the tracker's summary carries the Graduation Survival 2 block (main #268), so the sentence is
                # every launchpad together, the newest complete month the tracker shows, with the tracker's own number
                from longtail import lt2
                sv = U.survival(d)
                self.assertIsNotNone(sv)
                self.assertIsNone(sv["lp"])
                key = "%04d-%02d" % sv["month"]
                self.assertEqual(round(1 - sv["p"], 4), lt2.month_rates(d["lt2"])[key])
                self.assertIn(key, [m["key"] for m in d["lt2"]["months"] if m["complete"] and m["ripe"]["24"]])
                self.assertRegex(U.surv_text(sv, "en"), r"^New tokens: of the tokens that left the curve in "
                                                        r"[A-Z][a-z]+( \d{4})?, \d+% are alive after 24 hours\.$")
                # without that block, today's month table of the same summary still gives a launchpad's sentence
                sv = U.survival({k: v for k, v in d.items() if k != "lt2"})
                self.assertIn(sv["lp"], longtailpub.LAUNCHPADS)
                self.assertRegex(U.surv_text(sv, "en"), r"^New tokens: of the [a-z.]+ tokens that left the curve in "
                                                        r"[A-Z][a-z]+( \d{4})?, \d+% are alive after 24 hours\.$")
        finally:
            longtailpub.drop_cache()
            shutil.rmtree(tmp, ignore_errors=True)


class Signs(unittest.TestCase):
    """The number and its words agree, on the card and in the "Market now" line."""

    def hist(self, vals):
        end = 1796370815
        return [(end - (len(vals) - i) * D, v) for i, v in enumerate(vals)]

    def test_funding_sign_and_paying_side(self):
        for v, sign, en, hr in ((0.0001, "+", "longs pay shorts", "longovi plaćaju shortovima"),
                                (0.0005, "+", "longs pay shorts", "longovi plaćaju shortovima"),
                                (-0.0001, "-", "shorts pay longs", "shortovi plaćaju longovima"),
                                (0.00001, None, "Around zero", "Oko nule"),
                                (-0.00001, None, "Around zero", "Oko nule")):
            for lang, words in (("en", en), ("hr", hr)):
                c = T.card_funding({"funding": {"BTC": {"binance": v, "okx": v}}}, lang)
                html = U.now_html(lang, {}, {"funding": c}, None, None)
                line = re.search(r"<li><b>[^<]+</b>: ([^<]+)</li>", html).group(1)
                self.assertIn(words, line, (v, lang, line))
                if sign:
                    self.assertTrue(line.startswith(sign), (v, line))
                    self.assertNotIn(("shorts pay" if sign == "+" else "longs pay"), line)

    LS = ((2.04, "2.04", "leans long", "prema longu"), (0.5, "0.50", "leans short", "prema shortu"),
          (0.996, "1.00", "leans long", "prema longu"),      # shown as 1.00: was "Only 1.00 ...: leans short"
          (0.994, "0.99", "leans short", "prema shortu"), (1.0, "1.00", "leans long", "prema longu"))

    def ls_card(self, cur, lang):
        return T.card_ls({"ls": self.hist([1.0 + (i % 7) / 10 for i in range(30)] + [cur])}, lang)

    def test_long_short_side_follows_the_ratio_as_shown(self):
        for cur, shown, side_en, side_hr in self.LS:
            for lang, side in (("en", side_en), ("hr", side_hr)):
                c = self.ls_card(cur, lang)
                num = shown if lang == "en" else shown.replace(".", ",")
                self.assertEqual(c["value"], num)
                self.assertIn(side, c["line"], (cur, lang, c["line"]))
                self.assertTrue(c["line"].startswith(num) or c["line"].startswith(("Only " + num, "Samo " + num)))
                if shown == "1.00":
                    self.assertFalse(c["line"].startswith(("Only", "Samo")), c["line"])

    def test_long_short_line_in_market_now(self):
        for cur, _shown, side_en, side_hr in self.LS:
            for lang, side in (("en", side_en), ("hr", side_hr)):
                c = self.ls_card(cur, lang)
                html = U.now_html(lang, {}, {"ls": c}, None, None)
                self.assertIn(f"<li><b>{U.T[lang]['fx_ls'].split(':')[0]}</b>: {c['line']}</li>", html)
                self.assertIn(side, html)


class Page(TM.Base):
    @classmethod
    def setUpClass(cls):
        cls.mtmp = tempfile.mkdtemp()
        mdb, kdb = os.path.join(cls.mtmp, "market.db"), os.path.join(cls.mtmp, "kol.db")
        _market(mdb)
        _kol(kdb)
        cls.old = store.DB, os.environ.get("KOL_DB")
        store.DB = mdb
        os.environ["KOL_DB"] = kdb
        cls.mkt = marketpub.snapshot(force=True)

    @classmethod
    def tearDownClass(cls):
        store.DB = cls.old[0]
        if cls.old[1] is None:
            os.environ.pop("KOL_DB", None)
        else:
            os.environ["KOL_DB"] = cls.old[1]
        marketpub._cache.update(t=0, d=None)
        shutil.rmtree(cls.mtmp, ignore_errors=True)

    def full(self):
        self.collect()
        self.market()
        out = {}
        for lang in ("en", "hr"):
            M = T.snapshot(TM.NOW + 120, self.db, self.mdb)
            cs = T.cards(M, lang)
            out[lang] = (M, cs, T.summary(M, lang, cs))
        return out

    def page(self, lang, d, lt=LT2, mkt="x", kit=False):
        M, cs, sm = d[lang]
        if kit:
            cs = dict(cs, kitovi=dodaci.card_kitovi({"kitovi": KIT}, lang))
        return U.page(lang, {"M": M, lang: (cs, sm), "mkt": self.mkt if mkt == "x" else mkt, "lt": lt})

    def test_four_tabs_and_no_static_chart(self):
        d = self.full()
        self.assertTrue(self.mkt and self.mkt["day"])
        for lang in ("en", "hr"):
            html = self.page(lang, d)
            t = U.T[lang]
            fig = html.split("id=g-now", 1)[1].split("<details class=ms-more", 1)[0]
            self.assertEqual(fig.count('class="gf-r"'), 4 + MONEY)
            for k in ("tab_dex", "tab_fund", "tab_fng", "tab_surv"):
                self.assertIn(f">{t[k]}</label>", fig)
            for k in ("tab_m2", "tab_m3"):                                  # 17.12.: the money supply tabs
                self.assertIn(f">{makro_likv.TX[lang][k]}</label>", fig)
            self.assertEqual(html.count('class="gf-r"'), 4 + MONEY)        # the only chart of ui/graf on the page
            # none of the static SVG charts without axes (line / cols / xcols / dual of ui/makrosit) is drawn
            self.assertNotIn("<div class=lc>", html)
            self.assertNotIn("class='lc dl'", html)
            self.assertNotIn("viewBox='0 0 300 100'", html)
            self.assertNotIn("class=xlg", html)
            for k in ("funding", "oi", "ls", "cbp", "dvol", "stable", "fng", "dxy", "us10y", "spx", "ff"):
                art = html.split(f"id={k}>", 1)[1].split("</article>", 1)[0]
                self.assertIn("<p class=mfact>", art, k)
            facts = " ".join(re.findall(r"<p class=mfact>(.*?)</p>", html))
            for bad in ("dashed", "isprekidana", "above the line", "iznad crte", "Daily,", "Po danu,", "None", "nan"):
                self.assertNotIn(bad, facts)
            self.assertIn("class=ms-dr", html)                               # bars with their own labels stay
            self.assertIn("class=sc>", html)                                 # the Fear & Greed scale stays
            # the four lines of "Market now" and the link to how survival is counted
            now = text(html).split(t["now_h"], 1)[1].split(t["more_sum"], 1)[0]
            for k in ("fx_dex", "fx_fund", "fx_ls"):
                self.assertIn(t[k].split(":")[0], now, k)
            lab, _s, rest = U.surv_text(U.survival(LT2), lang, NOW26).partition(": ")
            self.assertIn(f"<li><b>{lab}</b>: {rest} <a href={U.SURV_PUB[lang]}>", html)
            self.assertIn(f"href={U.SURV_PUB[lang]}>", html)

    def test_order_and_whale_card_byte_identical(self):
        d = self.full()
        for lang in ("en", "hr"):
            with open(os.path.join(FIX, f"kitovi_card_{lang}.html")) as f:
                want = f.read()
            card = dodaci.card_kitovi({"kitovi": KIT}, lang)
            self.assertEqual(U.card_html(card, lang), want)
            html = self.page(lang, d, kit=True)
            self.assertEqual(html.count(want), 1)
            self.assertEqual(html.count("id=kitovi>"), 1)
            i = {k: html.index(k) for k in ("class=ms-sum", "id=g-now", 'id="gf-ms-now"', want, "<details class=ms-more")}
            self.assertEqual(sorted(i, key=i.get), ["class=ms-sum", "id=g-now", 'id="gf-ms-now"', want,
                                                    "<details class=ms-more"])
            self.assertIn("0x1111…1111", html)                                # the whale table is the only exception
            self.assertEqual(html.count("0x"), want.count("0x"))

    def test_market_facts_inside_more(self):
        d = self.full()
        for lang in ("en", "hr"):
            html = self.page(lang, d)
            t = U.T[lang]
            more = html.split("<details class=ms-more", 1)[1]
            for a in ("g-mkt", "indeks-sezone", "launchpadi", "promet-launchpada", "dex-promet", "najbolje-vrijeme"):
                self.assertIn(f"id={a}>", more, a)
                self.assertNotIn(f"id={a}>", html.split("<details class=ms-more", 1)[0])
            self.assertIn("href=#g-mkt>", more)
            m = text("<main>" + more.split("<ul class=ms-mkt>", 1)[1].split("</ul>", 1)[0])
            self.assertIn("pump.fun", m)
            self.assertIn("Raydium AMM", m)
            self.assertIn("/100", m)
            self.assertIn("14:00", m)                                          # the synthetic volume peaks at 14-17 UTC
            self.assertIn(marketpub.SESSION_NAMES[lang]["us"], m)
            self.assertNotIn("—", m)
            snap = self.mkt
            score = snap["regime"][-1][1]
            self.assertIn(f"{score:.0f}/100 ({marketpub.label(score, lang)})", m)
            self.assertNotIn("None", m)
            for bad in TM.LEAKS + ("_zbest", "HIT_X", "MIN_GROUP", "z score", "30 calls", "30 poziva"):
                self.assertNotIn(bad, text(html), bad)
            self.assertIn(t["more_sum"], html)

    def test_one_bad_regime_row_leaves_the_other_market_facts(self):
        """9.12. (review): a season index row without a score took every market fact down with it (one exception in
        mkt_facts); now that row is skipped and the other facts stay."""
        bad = dict(self.mkt, regime=list(self.mkt["regime"]) + [(self.mkt["day"] + D, None, None, {})])
        for lang in ("en", "hr"):
            good = [a for a, _l, _t in U.mkt_facts(self.mkt, lang)]
            self.assertEqual([a for a, _l, _t in U.mkt_facts(bad, lang)], good)
            self.assertIn("indeks-sezone", good)

    def test_without_survival_or_market_data(self):
        d = self.full()
        for lang in ("en", "hr"):
            t = U.T[lang]
            for lt in (NONE, None):
                html = self.page(lang, d, lt=lt)
                self.assertEqual(html.count('class="gf-r"'), 3 + MONEY)
                self.assertNotIn(f">{t['tab_surv']}</label>", html)
                self.assertNotIn(t["fx_surv"].split(":")[0] + "</b>", html)
                self.assertNotIn(f">{t['fx_surv_a']} →</a>", html)
            html = self.page(lang, d, lt=None, mkt=None)                     # as before: funding, ls, F&G
            self.assertEqual(html.count('class="gf-r"'), 2 + MONEY)
            self.assertNotIn(f">{t['tab_dex']}</label>", html)
            self.assertNotIn("id=g-mkt>", html)
            self.assertIn(t["fx_fund"].split(":")[0], html)
            self.assertIn("id=funding>", html)

    def test_readers_fail_safe_and_fetch_nothing(self):
        d = self.full()
        data = {"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:]}
        with mock.patch.object(marketpub, "snapshot", side_effect=RuntimeError("x")), \
                mock.patch.object(longtailpub, "summary", side_effect=RuntimeError("y")):
            self.assertIsNone(U.market_data())
            self.assertIsNone(U.survival_data())
        for odd in ({"day": 5, "ser": [], "plats": {"launchpad": [{"v7": "x"}]}, "regime": [(1, None)]},
                    {"day": None, "hours": {"vol": [1] * 24, "n": 3, "sess": {"us": {"rate": "x", "n": 50}}}}):
            html = U.page("en", dict(data, mkt=odd, lt={"lt2": {"months": "x"}, "months": {"2026-1": 4}}))
            self.assertIn("id=funding>", html)
        with mock.patch.object(marketpub, "snapshot", return_value=["not", "a", "dict"]), \
                mock.patch.object(longtailpub, "summary", return_value=(None, "computing")):
            self.assertIsNone(U.market_data())
            self.assertIsNone(U.survival_data())
        # page(lang) without data reads makro (tumac.load), the market snapshot and the tracker summary, no network
        with mock.patch.object(T, "load", return_value=data), \
                mock.patch.object(marketpub, "snapshot", return_value=self.mkt), \
                mock.patch.object(longtailpub, "summary", return_value=(LT2, "ok")), \
                mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")):
            for lang in ("en", "hr"):
                html = U.page(lang)
                self.assertEqual(html.count('class="gf-r"'), 4 + MONEY)
                self.assertIn('<meta name=robots content="noindex,follow">', html)   # index_on() unchanged
        with mock.patch.object(T, "load", return_value=data), \
                mock.patch.object(marketpub, "snapshot", side_effect=RuntimeError("x")), \
                mock.patch.object(longtailpub, "summary", side_effect=RuntimeError("y")):
            html = U.page("en")
            self.assertIn("id=funding>", html)
            self.assertEqual(html.count('class="gf-r"'), 2 + MONEY)

    def test_empty_database_page(self):
        M = {"no_db": True, "status": {}, "now": TM.NOW}
        for lang in ("en", "hr"):
            html = U.page(lang, {"M": M, lang: ({}, None), "mkt": None, "lt": None})
            self.assertIn(U.T[lang]["nodata"], html)
            self.assertNotIn("id=g-now", html)
            self.assertNotIn('class="gf-r"', html)
            self.assertIn("<details class=ms-more", html)


class Text(unittest.TestCase):
    def test_languages_in_step_and_hr_style(self):
        self.assertEqual(set(U.T["en"]), set(U.T["hr"]))
        new = ("now_h", "more_sum", "more_p", "fx_", "tab", "long_", "n_", "s_", "fact", "mood", "days_", "g_mkt",
               "mkt_p", "m_", "l_")
        for k, v in U.T["hr"].items():
            if k.startswith(new):
                self.assertNotIn("—", v, k)
                self.assertNotRegex(v, r"\d\.\d", k)                          # decimal commas in Croatian
        for k, v in U.T["en"].items():
            if k.startswith(new):
                self.assertNotIn("—", v, k)

    def test_fact_lines(self):
        pts = [(T0 - (4 - i) * D, v) for i, v in enumerate((1.5, 2.25, 1.0, 3.0, 2.0))]
        for lang, want in (("en", "OKX, daily, the last 5 days: from 1.00 to 3.00; latest 2.00 (Dec 8)."),
                           ("hr", "OKX, po danu, zadnjih 5 dana: od 1,00 do 3,00; zadnja vrijednost 2,00 (8.12.).")):
            cap = "OKX, daily · the dashed line is 1 : 1" if lang == "en" else "OKX, po danu · isprekidana crta je 1 : 1"
            self.assertEqual(U.fact_text({"t": "line", "pts": pts, "fmt": "num2", "cap": cap}, lang), want)
        self.assertEqual(U.fact_text({"t": "line", "pts": pts, "fmt": "num2", "cap": "Daily"}, "en"),
                         "The last 5 days: from 1.00 to 3.00; latest 2.00 (Dec 8).")
        self.assertEqual(U.fact_text({"t": "cols", "pts": pts[-1:], "fmt": "num2", "cap": "Po danu"}, "hr"),
                         "Zadnja vrijednost 2,00 (8.12.).")
        self.assertEqual(U.fact_text({"t": "line", "pts": [], "cap": "x"}, "en"), "")
        self.assertEqual(U._days_words(21, "hr"), "zadnji 21 dan")
        self.assertEqual(U._days_words(22, "hr"), "zadnja 22 dana")
        self.assertEqual(U._days_words(12, "hr"), "zadnjih 12 dana")
        x = {"t": "xcols", "keys": ["binance", "okx"], "names": ["Binance", "OKX"], "cap": "Per day and exchange",
             "days": [(T0 - D, {"binance": 1e6, "okx": 2e6}), (T0, {"binance": 5e5, "okx": 0.0})]}
        self.assertEqual(U.fact_text(x, "en"), "Per day and exchange, the last 2 days: from $500k to $3.0M a day; "
                                               "latest $500k (Dec 8: Binance $500k).")
        du = {"t": "dual", "a": pts, "b": [(a, v * 10) for a, v in pts], "fa": "sent", "fb": "px", "la": "Influencers",
              "lb": "Bitcoin", "cap": "x"}
        s = U.fact_text(du, "en")
        self.assertTrue(s.startswith("Macro influencers' mood: "), s)
        self.assertIn("Bitcoin: ", s)
        self.assertIn("(Dec 8)", s)
        self.assertEqual(U.fact_html({"t": "line", "pts": "bad", "cap": "x"}, "en"), "")
        # 9.12. (review): the window is the calendar days the readings cover, not the number of readings. The dollar,
        # yields and stocks have no reading on weekends: 22 readings from Mon 9 Nov to Tue 8 Dec said "the last 22
        # days".
        wk = [(T0 - i * D, 100.0 + i) for i in range(30) if time.gmtime(T0 - i * D).tm_wday < 5][::-1]
        self.assertEqual(len(wk), 22)
        self.assertEqual(U.fact_text({"t": "line", "pts": wk, "fmt": "num1", "cap": "Daily"}, "en")[:22],
                         "The last 30 days: from")
        self.assertTrue(U.fact_text({"t": "line", "pts": wk, "fmt": "num1", "cap": "Po danu"}, "hr")
                        .startswith("Zadnjih 30 dana: od"))
        wk31 = [(T0 - 30 * D, 99.0)] + wk                         # from Sun 8 Nov: 31 days, "zadnji 31 dan"
        self.assertTrue(U.fact_text({"t": "line", "pts": wk31, "fmt": "num1", "cap": "Po danu"}, "hr")
                        .startswith("Zadnji 31 dan: od"))
        two = [(T0 - 9 * D, 1.0), (T0, 2.0)]
        self.assertTrue(U.fact_text({"t": "cols", "pts": two, "fmt": "num2", "cap": "x"}, "en")
                        .startswith("x, the last 10 days: from 1.00 to 2.00"))
        gap = {"t": "xcols", "keys": ["okx"], "names": ["OKX"], "cap": "Per day and exchange",
               "days": [(T0, {"okx": 2e6}), (T0 - 6 * D, {"okx": 1e6})]}           # out of order, with a gap
        self.assertEqual(U.fact_text(gap, "en"), "Per day and exchange, the last 7 days: from $1.0M to $2.0M a day; "
                                                 "latest $2.0M (Dec 8: OKX $2.0M).")
        # a kept card (the whales) draws its charts as before
        c = {"t": "line", "pts": pts, "fmt": "num2", "cap": "x"}
        self.assertIn("<div class=lc>", U.draw(c, "en", keep=True))
        self.assertTrue(U.draw(c, "en").startswith("<p class=mfact>"))


if __name__ == "__main__":
    unittest.main()
