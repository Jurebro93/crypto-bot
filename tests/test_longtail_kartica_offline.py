"""HK-KARTICA (8.12.2026, Long Tail hackathon H4, H6, A3, H15 default, H3 rest), offline.

1. The source credit "Powered by CoinGecko API" with its link sits next to the data: under the headline tiles, under
   the survival curve, under "Latest graduations" (EN and HR), in the head of the judges' card and on the token page's
   "Graduation" card; never on a page that shows no data.
2. The judges' card (/graduation-survival/api-usage) says what is true since 8 Dec: the reads lane F's switches stop
   (longtail/paused.py, longtail/config.json) are marked "until 8 Dec 2026" and follow the switches at render time;
   /trades is still called (only the raw trades are no longer stored); no "paced to use the credit", no pacing formula,
   no "Plan: Other", no "March 2025"; wallet research and the market page are one entry "Other MemeSonar research (not
   part of this entry)" in the text, the chart legend and the table, with the same totals.
3. longtail/README.md: the run block names the tracker's own key, .env.example and the keyless sample / serve; the
   history sentence says where the data reach (15 Sep 2025 on 8 Dec), not "back to March 2025".
"""
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from longtail import paused, store  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from test_longtailui_offline import INTERNAL, NOW, _text, build_db  # noqa: E402

CG = 'href="https://www.coingecko.com/en/api/"'
CREDIT = "Powered by CoinGecko API"
ALL_OFF = {"collect": {n: False for n in paused.SWITCHES}}
ALL_ON = {"collect": {n: True for n in paused.SWITCHES}}
PAUSED_EPS = ("/ohlcv/second", "holders_chart", "trending_pools", "top_traders")
UNTIL = "until 8 Dec 2026"


def _anchors(html):
    return re.findall(r'<a [^>]*href="https://www\.coingecko\.com/en/api/"[^>]*>[^<]*</a>', html)


def _jobs(html):
    """The job entries of the card: [(name line, html of the entry)]."""
    sec = html.split("<h2 id=jobs", 1)[1].split("<h2 id=table", 1)[0]
    out = []
    for part in sec.split("<div><b>")[1:]:
        out.append((_text(part.split("</b>", 1)[0]).strip(), part))
    return out


def setUpModule():
    # 9.12. (LT2): this file is about the tracker without the Graduation Survival 2 block: today's sections, which the
    # page keeps when longtail/lt2 is missing or fails and for a copy on disk from before it. The page with the block
    # is tests/test_lt2_page_offline.py.
    global _NO_LT2
    _NO_LT2 = mock.patch.object(L, "_lt2", return_value=None)
    _NO_LT2.start()


def tearDownModule():
    _NO_LT2.stop()


class Credit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path)
        con = sqlite3.connect(cls.path)
        cls.tok = con.execute("SELECT token FROM pools WHERE launchpad='pump.fun' AND fdv0 >= 20000 "
                              "ORDER BY created_ts LIMIT 1").fetchone()[0]
        con.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        L.drop_cache()
        from ui import tokenstranica
        tokenstranica._GRAD.clear()

    def tearDown(self):
        self.env.stop()
        L.drop_cache()

    def test_survival_pages_credit_next_to_each_data_block(self):
        for lang in ("en", "hr"):
            html = L.survival_page(lang, now=NOW)
            pos = [m.start() for m in re.finditer(re.escape(CG), html)]
            self.assertEqual(len(pos), 3, lang)
            for a in _anchors(html):
                self.assertIn(CREDIT, a)
                self.assertIn('rel="noopener"', a)
            tiles, curve = html.index("<div class=lt-hl>"), html.index("<h2 id=curve")
            curve_end, table = html.index("</svg>", curve), html.index("<h2 id=table")
            latest, method = html.index("<h2 id=latest"), html.index("<h2 id=method")
            self.assertTrue(tiles < pos[0] < curve, (lang, "under the headline tiles"))
            self.assertTrue(curve_end < pos[1] < table, (lang, "under the survival curve"))
            self.assertTrue(latest < pos[2] < method, (lang, "under Latest graduations"))
            self.assertIn("https://www.geckoterminal.com/solana/pools/", html)   # the pool links stay as they are
            txt = _text(html)
            self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
            self.assertNotIn("—", txt)

    def test_no_credit_next_to_nothing(self):
        for p in (os.path.join(self.tmp.name, "nema", "survival.db"), os.path.join(self.tmp.name, "prazna.db")):
            if p.endswith("prazna.db"):
                store.connect(p).close()
            with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
                L.drop_cache()
                for lang in ("en", "hr"):
                    html = L.survival_page(lang)
                    self.assertNotIn(CG, html, (p, lang))
                    self.assertNotIn(CREDIT, html, (p, lang))
                self.assertNotIn(CG, L.api_page("en"))

    def test_judges_card_head_credit(self):
        html = L.api_page("en")
        pos = [m.start() for m in re.finditer(re.escape(CG), html)]
        self.assertEqual(len(pos), 1)
        self.assertTrue(html.index("<h1>") < pos[0] < html.index("<h2 id=daily"))
        self.assertIn(CREDIT, _text(html))

    def test_token_card_credit(self):
        from ui import tokenstranica as TS
        for lang, head in (("en", "Graduation"), ("hr", "Bondanje")):
            TS._GRAD.clear()
            html = TS.graduation_html(self.tok, lang)
            self.assertIn(head, html)
            self.assertEqual(html.count(CG), 1, lang)
            self.assertIn(CREDIT, _text(html))
            self.assertIn('rel="noopener"', _anchors(html)[0])
            self.assertLess(html.index(CG), html.rindex("</div>"))   # inside the card
        self.assertEqual(TS.graduation_html("NotATrackedMint1111111111111111111111111", "en"), "")
        self.assertEqual(TS.graduation_html("NotATrackedMint1111111111111111111111111", "hr"), "")


class Card(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path)
        con = store.connect(cls.path)
        days = [r[0] for r in con.execute("SELECT DISTINCT day FROM calls ORDER BY day")]
        for i, day in enumerate(days[-4:]):   # the market page's few calls on the same key (job "makro")
            con.execute("INSERT INTO calls VALUES (?,?,?)", (day, "makro", 30 + i))
        store.kv_set(con, "key_usage", {"plan": "Other", "monthly_call_credit": 500000,
                                        "current_total_monthly_calls": 123456,
                                        "current_remaining_monthly_calls": 376544,
                                        "rate_limit_request_per_minute": 500})
        con.commit()
        cls.raw = {r[0]: r[1] for r in con.execute("SELECT job, SUM(n) FROM calls GROUP BY job")}
        con.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        L.drop_cache()
        paused.use(ALL_OFF)
        self.addCleanup(paused.use, None)

    def tearDown(self):
        self.env.stop()
        L.drop_cache()

    def _lis(self, html):
        return re.findall(r"<li>.*?</li>", html)

    def test_paused_calls_are_not_listed_as_current(self):
        html = L.api_page("en")
        txt = _text(html)
        seen = set()
        for li in self._lis(html):
            for ep in PAUSED_EPS:
                if ep in li:
                    seen.add(ep)
                    self.assertIn(UNTIL, li, li)
        self.assertEqual(seen, set(PAUSED_EPS))   # still named, as reads of the past
        live = L.job_text("live")[2]
        self.assertIn("; second candles, holder counts and trending until 8 Dec 2026", live)
        self.assertEqual(live.count("second candles"), 1)
        deep = L.job_text("deep_hist")[2]
        self.assertIn("; the first 15 minutes in seconds and holder counts until 8 Dec 2026", deep)
        self.assertIn(UNTIL, txt)
        for bad in ("paced to use the credit", "Plan: Other", "March 2025"):
            self.assertNotIn(bad, txt)
        self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
        self.assertNotIn("—", txt)

    def test_trades_are_still_called(self):
        html = L.api_page("en")
        trades = [li for li in self._lis(html) if "/trades" in li]
        self.assertGreaterEqual(len(trades), 3)   # live, deep history, wallet research
        for li in trades:
            self.assertNotIn("until 8 Dec", li)
        self.assertEqual(sum("raw trades are no longer stored" in li for li in trades), 2)   # live + deep history
        for job, read in (("live", "sniper reads of the first 30 minutes"),
                          ("deep_hist", "every trade of the first 30 minutes (snipers)")):
            self.assertIn(read, L.job_text(job)[2].split(";")[0], job)

    def test_card_follows_the_switches(self):
        paused.use({"collect": {"seconds": True, "early_trades": True}})
        html = L.api_page("en")
        for li in self._lis(html):
            if "/ohlcv/second" in li:
                self.assertNotIn("until", li)
            if "holders_chart" in li or "top_traders" in li or "trending_pools" in li:
                self.assertIn(UNTIL, li)
        self.assertNotIn("no longer stored", html)
        live = L.job_text("live")[2]
        self.assertIn("second candles", live.split(";")[0])
        self.assertIn("; holder counts and trending until 8 Dec 2026", live)
        paused.use(ALL_ON)
        html = L.api_page("en")
        self.assertNotIn("until 8 Dec", html)
        self.assertNotIn("below the old daily target", html)
        self.assertNotIn("no longer stored", html)
        for job in ("live", "deep_hist", "wallet"):
            self.assertNotIn("until", L.job_text(job)[2], job)
            self.assertNotIn(";", L.job_text(job)[2].split(".")[0], job)

    def test_paused_date_comes_from_the_config(self):
        paused.use({"paused_since": "2026-12-09", "collect": {}})
        self.assertIn("until 9 Dec 2026", L.api_page("en"))
        self.assertEqual(L.paused_reads()[1], "9 Dec 2026")

    def test_missing_module_or_config_keeps_the_text(self):
        with mock.patch.dict(sys.modules, {"longtail.paused": None}):
            off, day = L.paused_reads()
            html = L.api_page("en")
        self.assertEqual(day, "8 Dec 2026")
        self.assertTrue({"seconds", "holders", "trending", "top_traders", "early_trades"} <= off)
        self.assertIn("; second candles, holder counts and trending until 8 Dec 2026", _text(html))
        with mock.patch.object(paused, "config", side_effect=RuntimeError("broken")):
            self.assertEqual(L.paused_reads(), (off, day))
        paused.use(None)
        with mock.patch.object(paused, "PATH", os.path.join(self.tmp.name, "nema.json")):
            paused.use(None)
            self.assertEqual(L.paused_reads()[0] & set(L.PAUSE_KIND), set(L.PAUSE_KIND))

    def test_every_switch_has_a_kind(self):
        self.assertEqual(set(L.PAUSE_KIND), set(paused.SWITCHES))
        self.assertEqual(L.PAUSE_KIND["early_trades"], "storage")
        for name in ("seconds", "holders", "trending", "top_traders", "liq"):
            self.assertEqual(L.PAUSE_KIND[name], "call", name)

    def test_below_target_sentence_and_pacing_without_formula(self):
        html = L.api_page("en")
        daily, pace, jobs = html.index("<h2 id=daily"), html.index("<h2 id=pace"), html.index("<h2 id=jobs")
        self.assertIn("below the old daily target on purpose", _text(html[daily:pace]))
        sec = _text(html[pace:jobs])
        self.assertIn("served first", sec)
        self.assertIn("spread over the days", sec)
        self.assertIsNone(re.search(r"\d", sec), sec)
        for bad in ("split evenly", "three quarters", "one quarter", "raises the next", "target"):
            self.assertNotIn(bad, sec)

    def test_plan_name_only_when_known(self):
        txt = _text(L.api_page("en"))
        self.assertNotIn("Plan:", txt)
        self.assertNotIn("Other.", txt.split("Calls per day")[0])
        self.assertIn("500,000", txt)          # the monthly credit stays
        self.assertIn("123,456", txt)          # and the calls used
        with mock.patch.object(L, "key_reading", return_value={"plan": "Analyst", "monthly_call_credit": 500000,
                                                               "current_total_monthly_calls": 1}):
            self.assertIn("Plan: Analyst", _text(L.api_page("en")))

    def test_research_is_one_entry_with_the_same_totals(self):
        html = L.api_page("en")
        txt = _text(html)
        names = [n for n, _h in _jobs(html)]
        group = [h for n, h in _jobs(html) if n.startswith("Other MemeSonar research (not part of this entry):")]
        self.assertEqual(len(group), 1, names)
        self.assertFalse([n for n in names if n.startswith(("Wallet research", "Market page"))], names)
        g = _text(group[0])
        for w in ("Wallet research", "Market page"):
            self.assertEqual(txt.count(w), g.count(w), w)   # only inside the one group
            self.assertGreater(g.count(w), 0, w)
        self.assertIn("same key", g)
        self.assertIn("shown on these pages", g)
        leg = html.split("<h2 id=daily", 1)[1].split("</div></div>", 1)[0]
        self.assertIn("Other MemeSonar research (not part of this entry)", _text(leg))
        self.assertNotIn("Wallet research", leg)
        self.assertNotIn("Market page", leg)
        table = html.split("<h2 id=table", 1)[1]
        self.assertIn("<th class=n>Other MemeSonar research</th>", table)
        self.assertNotIn("Wallet research", table)
        self.assertNotIn("Market page", table)
        raw = L.usage()                    # usage() keeps every job: the Hackathon page reads it
        self.assertEqual(raw["jobs"]["wallet"], self.raw["wallet"])
        self.assertEqual(raw["jobs"]["makro"], self.raw["makro"])
        self.assertNotIn("research", raw["jobs"])
        u = L.grouped(raw)
        research = self.raw["wallet"] + self.raw["makro"]
        self.assertEqual(u["jobs"]["research"], research)
        self.assertNotIn("wallet", u["jobs"])
        self.assertEqual(u["total"], sum(self.raw.values()))
        self.assertEqual(sum(sum(d.values()) for _day, d in u["days"]), sum(self.raw.values()))
        pct = L._pct(research / u["total"], "en")
        self.assertIn(f"Other MemeSonar research (not part of this entry): {L._num(research, 'en')} calls ({pct})",
                      names)
        svg = html.split("<h2 id=daily", 1)[1].split("</svg>", 1)[0]
        self.assertNotRegex(svg, r"· (?:wallet|makro):")

    def test_group_can_be_split_again(self):
        with mock.patch.dict(L.GROUP, clear=True):
            html = L.api_page("en")
            names = [n for n, _h in _jobs(html)]
            self.assertTrue(any(n.startswith("Wallet research:") for n in names), names)
            self.assertTrue(any(n.startswith("Market page:") for n in names), names)
            self.assertFalse(any("Other MemeSonar research" in n for n in names), names)
            self.assertEqual(L.grouped(L.usage())["total"], sum(self.raw.values()))


class SurvivalSource(unittest.TestCase):
    """The Method box's "Source" line follows the same switches (EN and HR)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "nema", "survival.db")})
        self.env.start()
        L.drop_cache()
        self.addCleanup(paused.use, None)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        L.drop_cache()

    def test_source_line(self):
        paused.use(ALL_OFF)
        self.assertIn("second candles, holders and trending pools until 8 Dec 2026", L.survival_page("en"))
        self.assertIn("sekundne svijeće, holderi i trending poolovi do 8.12.2026.", L.survival_page("hr"))
        paused.use(ALL_ON)
        en, hr = _text(L.survival_page("en")), _text(L.survival_page("hr"))
        self.assertIn("trades, second candles, holders and trending pools. Solana RPC", en)
        self.assertNotIn("until 8 Dec", en)
        self.assertIn("tradeovi, sekundne svijeće, holderi i trending poolovi. Solana RPC", hr)
        self.assertNotIn("do 8.12.", hr)


class Readme(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "longtail", "README.md"), encoding="utf-8") as f:
            self.text = f.read()
        self.run_block = self.text.split("## Run it", 1)[1].split("\n## ", 1)[0]

    def test_run_block(self):
        self.assertNotIn("export COINGECKO_API_KEY", self.text)
        self.assertIn("LONGTAIL_CG_KEY", self.run_block)
        self.assertIn(".env.example", self.run_block)
        self.assertIn("python3 run_longtail.py sample", self.run_block)
        self.assertIn("python3 run_longtail.py serve", self.run_block)

    def test_history_start(self):
        self.assertNotIn("History back to March 2025", self.text)
        self.assertIn("15 Sep 2025", self.text)
        eight = self.text.split("### 8 December", 1)[1]
        self.assertIn("collect only what the pages read", eight)   # lane F's section stays


if __name__ == "__main__":
    unittest.main()
