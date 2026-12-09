"""Graduation Survival Tracker on the public site (ui/longtailpub.py, 2.12.2026): the survival page (EN + HR) and the
judges' API usage card render from a synthetic survival.db and from none or an empty one, the numbers equal
longtail/analyze.summary, noindex everywhere, never in the sitemap or robots.txt Allow lines, ui/seoindex.py unchanged,
no API key, header or file path in any page, hostile token names escaped."""
import os
import random
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import analyze, store  # noqa: E402
from ui import longtailpub as L  # noqa: E402

NOW = 1_764_633_600   # 2025-12-02 00:00 UTC (any fixed moment works)
SECRET = "CG-sekret-ne-smije-van-123"
WSOL = "So11111111111111111111111111111111111111112"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
# target survival at 1 h / 6 h / 24 h / 3 d / 7 d per launchpad (realistic shapes, the pump.fun one from the backfill)
SHAPES = {"pump.fun": (0.65, 0.32, 0.22, 0.12, 0.049), "letsbonk": (0.58, 0.27, 0.17, 0.09, 0.04),
          "bags": (0.72, 0.41, 0.30, 0.18, 0.08)}
LP = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}


def _addr(rng, suffix=""):
    return "".join(rng.choice(B58) for _ in range(44 - len(suffix))) + suffix


def _death_age(rng, shape):
    """Inverse of a survival curve through (0,1), the checkpoints and beyond 7 d (log-time interpolation)."""
    u = rng.random()
    pts = [(0.02, 1.0)] + list(zip((1, 6, 24, 72, 168), shape))
    for (t0, s0), (t1, s1) in zip(pts, pts[1:]):
        if s1 <= u <= s0:
            f = (s0 - u) / (s0 - s1) if s0 > s1 else 0
            import math
            return math.exp(math.log(t0) + f * (math.log(t1) - math.log(t0)))
    return None   # survives the week


def build_db(path, counts=None, now=NOW, seed=7, recent=40, sniper_share=0.5, calls_days=12, hostile=True,
             late_h=0):
    """A synthetic tracker database: completed 7-day cohorts with hourly candles (backfill shape), young pools with live
    re-reads (obs), sniper reads, the call counter and a /key reading. Deterministic for a seed.
    9.12. (LT2): every pool is first seen a minute after its creation (the live collector), so survival counted from
    the moment we saw a graduation equals survival as found; with `late_h` the completed cohorts are first seen that
    many hours after creation (the night history, which finds a graduation a week or more later)."""
    rng = random.Random(seed)
    counts = counts or {"pump.fun": 160, "letsbonk": 60, "bags": 30}
    con = store.connect(path)
    for lp, n in counts.items():
        dex, suf = LP[lp]
        for i in range(n):
            young = i < recent * n // sum(counts.values())
            created = int(now - (rng.uniform(1, 160) * 3600 if young else rng.uniform(8, 16) * 86400))
            created -= created % 60
            pool, tok = _addr(rng), _addr(rng, suf)
            p0 = rng.uniform(2.5e-5, 1.4e-4)
            fdv0 = p0 * 1e9
            death = _death_age(rng, SHAPES[lp])
            peak_x = rng.choice((1.1, 1.3, 1.6, 1.9)) if rng.random() > 0.29 else rng.uniform(2, 9)
            peak_at = (death or 168) * rng.uniform(0.1, 0.6)
            name = f"TOKEN{i} / SOL"
            if hostile and lp == "pump.fun" and i == 0:
                name = "<script>alert(1)</script> / SOL"
            con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                        "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (pool, tok, name, dex, created, created + (60 if young or not late_h else int(late_h * 3600)),
                         p0, fdv0, 12000,
                         p0 * peak_x, lp))

            def price(age):
                if death is not None and age >= death:
                    return p0 * rng.uniform(0.02, 0.09)
                if age <= peak_at:
                    return p0 * (1 + (peak_x - 1) * age / max(peak_at, 0.01))
                return p0 * max(0.15, peak_x * (1 - 0.5 * (age - peak_at) / 168))

            if young:   # live re-reads every 10 min to 6 h, hourly after
                age = 0.1
                while created + age * 3600 <= now:
                    pr = price(age)
                    vol = 20000 if (death is None or age < death) else 50
                    con.execute("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (pool, int(created + age * 3600), age, pr, pr * 1e9, 9000, vol / 24, vol, 10, 200))
                    age += 1 / 6 if age < 6 else 1
            else:       # hourly candles to day 7 (hour-aligned like CoinGecko)
                ts = created - created % 3600
                while ts < created + 169 * 3600:
                    age = (ts + 3600 - created) / 3600
                    pr = price(age)
                    v = 3000 if (death is None or age < death) else 5
                    con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, ts, pr, pr * 1.05, pr * 0.95, pr, v))
                    ts += 3600
            if rng.random() < sniper_share:
                top5 = rng.uniform(0.2, 0.9)
                con.execute("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)",
                            (pool, rng.randint(80, 900), rng.randint(30, 300), rng.uniform(2e3, 4e4), top5,
                             rng.uniform(0.1, 0.9), 1))
    for k in range(calls_days):
        day = __import__("time").strftime("%Y-%m-%d", __import__("time").gmtime(now - (calls_days - 1 - k) * 86400))
        for job, n in (("live", rng.randint(5200, 7400)), ("hist", rng.randint(18000, 25000)),
                       ("wallet", rng.randint(3000, 8000)), ("meta", 24)):
            con.execute("INSERT INTO calls VALUES (?,?,?)", (day, job, n))
        if k >= calls_days - 3:   # 7.12.: deep history and the daily target in the last days
            con.execute("INSERT INTO calls VALUES (?,?,?)", (day, "deep_hist", 9000 + k))
            store.kv_set(con, f"pace:target:{day}", 22338 + k)
    month = __import__("time").strftime("%Y-%m", __import__("time").gmtime(now))
    used = con.execute("SELECT COALESCE(SUM(n), 0) FROM calls WHERE day LIKE ?", (month + "%",)).fetchone()[0] + 1234
    store.kv_set(con, "key_usage", {"plan": "Analyst", "monthly_call_credit": 500000,
                                    "current_total_monthly_calls": used, "current_remaining_monthly_calls": 500000 - used,
                                    "rate_limit_request_per_minute": 500, "api_key": SECRET})
    con.commit()
    con.close()


INTERNAL = re.compile(r"\w+\.(?:py|db)\b|longtail_data|/home/|/tmp/|x-cg-pro-api-key|x-cg-demo|LONGTAIL_CG_KEY|"
                      r"COINGECKO_API_KEY|insajderi|i2_src|cg_hackathon")


def _text(html):
    html = re.sub(r"(?s)<script.*?</script>", "", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def setUpModule():
    # 9.12. (LT2): this file is about the tracker without the Graduation Survival 2 block: today's sections, which the
    # page keeps when longtail/lt2 is missing or fails and for a copy on disk from before it. The page with the block
    # is tests/test_lt2_page_offline.py.
    global _NO_LT2
    _NO_LT2 = mock.patch.object(L, "_lt2", return_value=None)
    _NO_LT2.start()


def tearDownModule():
    _NO_LT2.stop()


class WithData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path, "LONGTAIL_CG_KEY": SECRET})
        self.env.start()
        L.drop_cache()

    def tearDown(self):
        self.env.stop()
        L.drop_cache()

    def test_same_numbers_as_the_tracker(self):
        # 9.12. (LT2): each graduation counts from the moment we first saw it; in this database every one was seen a
        # minute after its creation, so the numbers still equal the collector's own summary (as found)
        con = store.connect(self.path)
        ref = analyze.summary(con)
        mine = L.compute(L._ro(self.path), now=NOW)
        self.assertEqual(mine["n"], ref["n"])
        a = ref["groups"]["all"]
        for cp in analyze.CHECKPOINTS:
            self.assertEqual(mine["all"]["cp"][str(cp)]["survival"], a["checkpoints"][cp]["survival"], cp)
            self.assertEqual(mine["all"]["cp"][str(cp)]["at_risk"], a["checkpoints"][cp]["at_risk"], cp)
        self.assertAlmostEqual(mine["all"]["share_2x"], a["share_2x"], places=3)
        self.assertEqual(set(mine["launchpads"]), {"pump.fun", "letsbonk", "bags"})
        self.assertEqual(sum(g["n"] for g in mine["launchpads"].values()), mine["n"])
        self.assertTrue(mine["latest"])
        self.assertGreater(mine["n_snipers"], 0)

    def test_survival_pages(self):
        for lang in ("en", "hr"):
            html = L.survival_page(lang, now=NOW)
            head = html.split("</head>", 1)[0]
            self.assertIn('<meta name=robots content="noindex,follow">', head)
            self.assertIn("<svg", html)
            self.assertNotIn("<script>alert", html)
            self.assertIn("&lt;script&gt;", html)
            for lp in ("pump.fun", "letsbonk", "bags"):
                self.assertIn(lp, html)
            txt = _text(html)
            self.assertIn("CoinGecko on-chain API (GeckoTerminal)", txt)
            self.assertIn("not financial advice" if lang == "en" else "ne financijski savjet", txt)
            self.assertNotIn(SECRET, html)
            self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
            self.assertIn("/graduation-survival/api-usage", html)
            self.assertNotIn("cdn.", html.split("<body>", 1)[1].split("<footer", 1)[0])   # no chart library

    def test_api_card(self):
        html = L.api_page("en")
        self.assertIn('<meta name=robots content="noindex,follow">', html.split("</head>", 1)[0])
        self.assertNotIn(SECRET, html)
        self.assertNotIn("api_key", html)
        txt = _text(html)
        self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
        self.assertIn("500,000", txt)        # the plan's credit from the /key reading
        self.assertIn("Analyst", txt)
        self.assertIn("top_traders", txt)    # endpoints per job
        self.assertIn("megafilter", txt)
        self.assertIn("<svg", html)

    def test_public_route_and_server(self):
        from ui import public
        import run_ui
        for path in ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage"):
            public.drop_caches()
            code, raw, _ct = public.route(path)
            self.assertEqual(code, 200, path)
            self.assertIn(b"noindex", raw)
            self.assertNotIn(SECRET.encode(), raw)
            self.assertTrue(run_ui.PUBLIC_PATH.match(path), path)
            self.assertTrue(L.is_public(path))
        public.drop_caches()
        with open(run_ui.__file__, encoding="utf-8") as f:
            self.assertIn("longtailpub.is_public(path)", f.read())

    def test_hostile_key_reading(self):
        con = L._ro(self.path)
        k = L.key_reading(con)
        self.assertNotIn("api_key", k)
        self.assertEqual(k["monthly_call_credit"], 500000)


class NewSections(unittest.TestCase):
    """7.12.: totals, survival by graduation month, the first 30 minutes, the daily target and the token card."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path, counts={"pump.fun": 400, "letsbonk": 60, "bags": 30}, sniper_share=0.9)
        con = store.connect(cls.path)
        cls.tok = con.execute("SELECT p.token FROM pools p JOIN snipers s ON s.pool = p.pool WHERE p.launchpad = "
                              "'pump.fun' AND p.fdv0 < 50000 ORDER BY p.created_ts LIMIT 1").fetchone()[0]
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

    def test_compute_new_parts(self):
        d = L.compute(L._ro(self.path), now=NOW)
        tot = d["totals"]
        self.assertEqual(tot["n"], d["n"])
        self.assertEqual(tot["launchpads"], 3)
        self.assertGreaterEqual(tot["months"], 1)
        self.assertGreater(tot["calls"], 0)
        self.assertEqual(sum(g["n"] for by in d["months"].values() for g in by.values()), d["n"])
        n30 = sum(g["n"] for k, g in d["first30"].items() if k.startswith("top5_"))
        self.assertEqual(n30, d["n_snipers"])
        self.assertEqual(len(d["top5_q"]), 101)
        self.assertEqual(L.percentile(d["top5_q"], 2.0), 1.0)
        self.assertEqual(L.percentile(d["top5_q"], -1), 0.0)
        g = d["similar"]["pump.fun|<$50k"]
        self.assertGreater(g["n"], 0)

    def test_page_sections(self):
        # 8.12. (HK-UZORAK, H18): the fourth totals tile is the data window, no longer "CoinGecko API calls used"
        # (the call count stays on the judges' card, linked under the tiles)
        for lang, words in (("en", ("graduations tracked", "Survival by graduation month", "First 30 minutes",
                                    "data window")),
                            ("hr", ("praćenih bondanja", "Preživljavanje po mjesecu bondanja", "Prvih 30 minuta",
                                    "razdoblje podataka"))):
            html = L.survival_page(lang, now=NOW)
            txt = _text(html)
            for w in words:
                self.assertIn(w, txt, (lang, w))
            self.assertIn("n=", html)                         # sample sizes shown
            self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
            self.assertIn('<meta name=robots content="noindex,follow">', html.split("</head>", 1)[0])

    def test_api_card_target_and_jobs(self):
        html = L.api_page("en")
        txt = _text(html)
        self.assertIn("Deep history", txt)
        self.assertIn("Wallet research", txt)
        self.assertIn("target", txt)
        self.assertIn("22,349", txt)                           # the last day's target in the table
        self.assertIn("stroke-dasharray", html)                # the target line on the chart
        self.assertIn("How the credit is paced", txt)
        self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))

    def test_token_card(self):
        from ui import tokenstranica as TS
        for lang, head in (("en", "Graduation"), ("hr", "Bondanje")):
            html = TS.graduation_html(self.tok, lang)
            self.assertIn(head, html)
            self.assertIn(L.PUB[lang], html)
            self.assertIn("pump.fun", html)
            txt = _text(html)
            self.assertTrue("first 30 minutes" in txt or "prvih 30 minuta" in txt, txt)
            self.assertTrue("similar start" in txt or "sličnim početkom" in txt, txt)
            self.assertNotIn(self.tok, html)                   # no address in the card
            self.assertIsNone(re.search(r"\b(?:weight|threshold|formula|percentile)\b", txt, re.I))
        self.assertEqual(TS.graduation_html("NotATrackedMint1111111111111111111111111", "en"), "")

    def test_token_card_without_db(self):
        from ui import tokenstranica as TS
        TS._GRAD.clear()
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "nema.db")}):
            L.drop_cache()
            self.assertEqual(TS.graduation_html(self.tok, "en"), "")
        TS._GRAD.clear()


class Empty(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        L.drop_cache()

    def tearDown(self):
        self.tmp.cleanup()
        L.drop_cache()

    def test_missing_db(self):
        p = os.path.join(self.tmp.name, "nema", "survival.db")
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            for lang in ("en", "hr"):
                html = L.survival_page(lang)
                self.assertIn("noindex", html)
                self.assertIn("Data is being collected" if lang == "en" else "Podaci se skupljaju", html)
            self.assertIn("No API calls recorded yet", L.api_page("en"))
        self.assertFalse(os.path.exists(os.path.dirname(p)))   # read-only: nothing created

    def test_footer_links_to_the_hackathon_page(self):
        """8.12. (Hackathon page item 5): the tracker page links to the judges' page in its own language."""
        p = os.path.join(self.tmp.name, "nema", "survival.db")
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            self.assertIn("<a href=/hackathon>Hackathon →</a>", L.survival_page("en"))
            self.assertIn("<a href=/hr/hackathon>Hackathon →</a>", L.survival_page("hr"))
            self.assertNotIn("Hackathon →", L.api_page("en"))   # the footer link is on the tracker page only

    def test_paused_sources_say_until_8_december(self):
        """8.12. (rev-f lane D): second candles, holders, trending and wallet research stopped on 8.12.;
        the source text says so instead of listing them as still collected."""
        p = os.path.join(self.tmp.name, "nema", "survival.db")
        # 8.12. (HK-KARTICA): the texts follow lane F's switches at render time, so the test fixes them (all off, the
        # shipped default); JOBS holds a template now, the text the card renders is job_text
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}), \
                mock.patch.object(L, "_paused", return_value=(set(L.PAUSE_KIND), "2026-12-08")):
            self.assertIn("second candles, holders and trending pools until 8 Dec 2026", L.survival_page("en"))
            self.assertIn("sekundne svijeće, holderi i trending poolovi do 8.12.2026.", L.survival_page("hr"))
            for job in ("live", "deep_hist", "wallet"):
                self.assertIn("until 8 Dec 2026", L.job_text(job)[2], job)

    def test_empty_db(self):
        p = os.path.join(self.tmp.name, "survival.db")
        store.connect(p).close()
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            html = L.survival_page("en")
            self.assertIn("Data is being collected", html)
            self.assertNotIn("graduations tracked", html)
            self.assertNotIn("Survival by graduation month", html)
            self.assertIn("No API calls recorded yet", L.api_page("en"))

    def test_only_young_pools_and_no_snipers(self):
        p = os.path.join(self.tmp.name, "mlado.db")
        build_db(p, counts={"pump.fun": 12}, recent=12, sniper_share=0, calls_days=1, hostile=False)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            html = L.survival_page("en")
            self.assertIn("Sniper reads are still being collected", html)
            self.assertIn("small sample", html)


class Indexing(unittest.TestCase):
    PATHS = ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage")

    def test_not_indexable_not_in_sitemap_not_allowed(self):
        from ui import public, seoindex
        for p in self.PATHS:
            self.assertFalse(seoindex.indexable(p), p)
        urls = {u for en, hr, _p, _m in seoindex.core_urls() for u in (en, hr) if u}
        self.assertFalse(any("graduation" in u or "bondanja" in u for u in urls))
        sm = public.sitemap()
        self.assertNotIn("graduation-survival", sm)
        self.assertNotIn("prezivljavanje", sm)
        allow = [ln[len("Allow: "):] for ln in public.robots().splitlines() if ln.startswith("Allow: ")]
        for p in self.PATHS:
            hit = [a for a in allow if (p == a.rstrip("$") if a.endswith("$") else p.startswith(a))]
            self.assertEqual(hit, [], p)

    def test_seo_core_unchanged(self):
        import subprocess
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # 8.12. (package "vrata", owner-approved audit plan): ui/seoindex.py may change for the token-page sitemap
        # rule, so this guard checks what it is for: no changed line of the indexing core touches the Long Tail pages
        try:
            r = subprocess.run(["git", "-C", here, "diff", "-U0", "origin/main", "--", "ui/seoindex.py"],
                               capture_output=True, text=True)
        except OSError:   # no git at all
            r = None
        if r is None or r.returncode != 0:   # 8.12. (HK-KARTICA): a judge's copy says "skipped", not a silent pass
            self.skipTest("needs a git clone with origin/main")
        changed = [ln for ln in r.stdout.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
        hit = [ln for ln in changed if any(w in ln.lower() for w in ("graduation", "bondanja", "longtail"))]
        self.assertEqual(hit, [], "ui/seoindex.py must not change for the Long Tail pages")

    def test_linked_from_nav_and_app(self):
        from ui import sitenav
        self.assertIn("/graduation-survival", sitenav.nav("en"))
        self.assertIn("/hr/prezivljavanje-nakon-bondanja", sitenav.nav("hr"))
        # 9.12. (HK-STRANICE): on a phone, the menu's first group opens the judges' page, whose bar links the tracker
        from ui import hackathon, hkbar
        if hackathon.menu_on():
            self.assertIn("/hr/hackathon", sitenav.mobile("hr"))
            self.assertIn("/hr/prezivljavanje-nakon-bondanja", hkbar.bar("hr"))
        else:
            self.assertIn("/hr/prezivljavanje-nakon-bondanja", sitenav.mobile("hr"))
        from ui import tokens
        _t, body = tokens.page({}, now=NOW, d={"tokens": [], "pumps": []})
        self.assertIn("/hr/prezivljavanje-nakon-bondanja", body)


class ApiCard(unittest.TestCase):
    """9.12. (LT2): the reads of Graduation Survival 2 on the judges' card: a row for each job, one stack in the
    chart, its legend and the daily table; every total unchanged."""
    NEW = {"life": 310, "crash": 205, "creator": 150, "capture": 12, "cohort": 44, "dumpers": 31}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path, counts={"pump.fun": 60, "letsbonk": 10, "bags": 10}, calls_days=4)
        con = sqlite3.connect(cls.path)
        cls.before = con.execute("SELECT COALESCE(SUM(n), 0) FROM calls").fetchone()[0]
        cls.day = con.execute("SELECT MAX(day) FROM calls").fetchone()[0]
        for job, n in cls.NEW.items():
            con.execute("INSERT INTO calls VALUES (?,?,?)", (cls.day, job, n))
        con.execute("INSERT INTO calls VALUES (?,?,?)", (cls.day, "a_job_nobody_named", 7))
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        self.no_lt2 = mock.patch.object(L, "_lt2", return_value=None)
        self.no_lt2.start()
        L.drop_cache()

    def tearDown(self):
        self.no_lt2.stop()
        self.env.stop()
        L.drop_cache()

    def test_usage_counts_each_new_job_by_its_name(self):
        u = L.usage()
        for job, n in self.NEW.items():
            self.assertEqual(u["jobs"][job], n, job)           # not folded into "other"
            self.assertEqual(dict(u["days"])[self.day][job], n, job)
        self.assertEqual(u["jobs"]["other"], 7)
        self.assertEqual(u["total"], self.before + sum(self.NEW.values()) + 7)
        self.assertEqual(set(L.LT2_JOBS), set(self.NEW))
        for job in L.LT2_JOBS:
            self.assertIn(job, L.JOBS)
            self.assertIn(job, L.JOB_COLOR)
            name, eps, why, reads = L.JOBS[job]
            self.assertTrue(name and eps and why, job)
            self.assertEqual(L.job_name(job), name)

    def test_stacked_sums_the_new_jobs_and_keeps_the_total(self):
        d = dict(self.NEW, live=100, hist=50, other=7)
        s = L.stacked(d)
        self.assertEqual(s, {"lt2": sum(self.NEW.values()), "live": 100, "hist": 50, "other": 7})
        self.assertEqual(sum(s.values()), sum(d.values()))
        self.assertEqual(L.stacked({}), {})
        self.assertEqual(L.job_name("lt2"), "Graduation Survival 2 reads")
        self.assertEqual(len({L.JOB_COLOR[j] for j in L.LT2_JOBS} | {L.JOB_COLOR["lt2"]}), 1)   # one colour, one stack

    def test_the_card_has_a_row_for_each_job_and_one_stack_in_the_chart(self):
        html = L.api_page("en")
        total = self.before + sum(self.NEW.values()) + 7
        self.assertIn(f"<b>{L._num(total, 'en')}</b><span>calls counted by the tracker</span>", html)
        jobs = html[html.index("<h2 id=jobs"):html.index("<h2 id=table")]
        for job, n in self.NEW.items():
            name = L.job_text(job)[0]
            self.assertIn(f"{L.esc(name)}: {L._num(n, 'en')} calls (", jobs, job)
        self.assertEqual(jobs.count("<div><b><span class=lt-dot"), len(L.grouped(L.usage())["jobs"]))
        leg = html[html.index("<div class=lt-leg>"):html.index("<h2 id=pace")]
        self.assertEqual(leg.count("Graduation Survival 2 reads"), 1)
        for job in self.NEW:
            self.assertNotIn(f">{L.esc(L.job_text(job)[0])}<", leg, job)
        table = html[html.index("<h2 id=table"):]
        head = table[:table.index("</tr>")]
        self.assertEqual(head.count("<th class=n>Graduation Survival 2 reads</th>"), 1)
        row = re.search(rf"<tr><td>{self.day}</td>(.*?)</tr>", table).group(1)
        cells = [int(c.replace(",", "")) for c in re.findall(r"<td class=n>(?:<b>)?([\d,]+)", row)]
        self.assertIn(sum(self.NEW.values()), cells)            # one column holds the six jobs of that day
        day_total = sum(dict(L.usage()["days"])[self.day].values())
        self.assertIn(day_total, cells)                          # the day's total is unchanged by the stacking
        for job in self.NEW:
            for ep, _note in L.job_text(job)[1]:
                self.assertIn(L.esc(ep), jobs, job)
        self.assertNotIn("\u2014", html[html.index("<section class=ph1>"):])
        self.assertIn('<meta name=robots content="noindex,follow">', html.split("</head>", 1)[0])


if __name__ == "__main__":
    unittest.main()
