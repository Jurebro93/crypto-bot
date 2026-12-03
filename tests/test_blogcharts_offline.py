"""Measured charts, tools, video facade and FAQ inside three blog posts (ui/blogcharts.py, ui/blog.py; 3.12.2026.).

With data: the charts come from fixture databases (midcap snap, kol calls, tg follower list) through refresh() and
render as inline SVG with a table view. Without data: no chart, no dash or zero placeholder; the interactive tools
still render (their bands and verdicts are rules, not measurements). No network."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ui import blog, blogcharts as BC, public, sitelog  # noqa: E402

POSTS = {"fake-volume-check": ("volliq_calc", "volliq_chart", "volliq_drop"),
         "best-crypto-telegram-channels": ("tg_outcome", "tg_check", "tg_follow"),
         "memecoin-telegram-groups-explained": ("tg_mix", "tg_kind")}
VIDEOS = {"fake-volume-check": "SmwBgm5t770", "best-crypto-telegram-channels": "CakdQBB5QnQ"}   # 3.12.: no good video for the third post
H = 3600


def _midcap(path, tokens=120):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE snap (id INTEGER, ts INTEGER, px REAL, mc INTEGER, liq INTEGER, v5 INTEGER, v1h INTEGER, "
                "v6 INTEGER, v24 INTEGER, PRIMARY KEY (id, ts)) WITHOUT ROWID")
    t0 = 1_800_000_000
    for i in range(tokens):
        ratio = (0.5, 3, 10, 30, 80, 300)[i % 6]
        crash = i % 6 == 4                         # the 50-200x band halves
        for h in range(0, 80, 4):
            px = 1.0 * (0.4 if crash and h >= 24 else 1.0)
            con.execute("INSERT INTO snap (id, ts, px, mc, liq, v24) VALUES (?,?,?,?,?,?)",
                        (i, t0 + i * 60 + h * H, px, 5_000_000, 100_000, int(100_000 * ratio)))
    con.commit()
    con.close()


def _kol(path):
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE kols (handle TEXT PRIMARY KEY, bot INTEGER);
        CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, kind TEXT, source TEXT, pre2h REAL,
            r1h REAL, r24h REAL, max24 REAL, bad INTEGER);""")
    con.execute("INSERT INTO kols VALUES ('tg:alertbot', 1)")
    rows = []
    for i in range(60):
        rows.append((f"t{i}", f"T{i}", "tg:people", 1_700_000_000, "call", "tg", 0.1, 0.1 if i % 3 else -0.2,
                     -0.95 if i % 10 == 0 else -0.3, 0.2))
        rows.append((f"x{i}", f"X{i}", "someone", 1_700_000_000, "call", "x", 0.1, 0.2 if i % 2 else -0.1, -0.5, 0.3))
    for i in range(150):
        rows.append((f"b{i}", f"B{i}", "tg:alertbot", 1_700_000_000, "bot", "tg", None, None, None, None))
    con.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind, source, pre2h, r1h, r24h, max24, bad) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,NULL)", rows)
    con.commit()
    con.close()


class Charts(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.db = os.path.join(self.d, "public.db")
        sitelog.DB = self.db
        os.environ["RENDER_EXTERNAL_URL"] = "https://example.com"
        public._cache.clear()

    def tearDown(self):
        sitelog.DB = None
        os.environ.pop("RENDER_EXTERNAL_URL", None)
        public._cache.clear()

    def _page(self, en, lang):
        v = blog.get_en(en, lang)
        return blog.page(v["slug"], lang)

    def _fill(self):
        mid, kol = os.path.join(self.d, "midcap.db"), os.path.join(self.d, "kol.db")
        _midcap(mid)
        _kol(kol)
        vl = BC.measure_volliq(mid)
        mix, out = BC.measure_tg(kol, now=1_800_000_000)
        follow = {"n": 40, "buckets": [10, 15, 8, 4, 3]}
        return BC.refresh(now=1_800_000_000, measured={"volliq": vl, "tgmix": mix, "tgout": out, "tgfollow": follow},
                          db=self.db), vl, mix, out

    def test_measure_from_fixtures(self):
        keys, vl, mix, out = self._fill()
        self.assertEqual(keys, ["tgfollow", "tgmix", "tgout", "volliq"])
        self.assertEqual(vl["n"], 120)
        self.assertEqual([b[0] for b in vl["bands"]], [20] * 6)
        self.assertEqual([b[1] for b in vl["bands"]], [0, 0, 0, 0, 20, 0])
        self.assertEqual(mix, {"bot": 150, "botch": 0, "call": 60, "other": 0})
        self.assertEqual(out["tg"]["n"], 60)
        self.assertAlmostEqual(out["tg"]["rug"], 0.1)
        self.assertAlmostEqual(out["x"]["up1h"], 0.5)

    def test_band_edges(self):
        self.assertEqual(BC.band_of(0.2), 0)
        self.assertEqual(BC.band_of(1), 1)
        self.assertEqual(BC.band_of(49.9), 3)
        self.assertEqual(BC.band_of(50), 4)
        self.assertEqual(BC.band_of(5000), 5)

    def test_pages_with_data(self):
        self._fill()
        for en, names in POSTS.items():
            for lang in ("en", "hr"):
                page = self._page(en, lang)
                self.assertNotIn("<!--w:", page)
                main = re.search(r"<main.*?</main>", page, re.S).group(0)
                ids = {"volliq_chart": "vl", "volliq_drop": "dr", "volliq_calc": "vq", "tg_outcome": "ou",
                       "tg_check": "tc", "tg_follow": "fo", "tg_mix": "mx", "tg_kind": "tk"}
                for n in names:
                    self.assertIn(f"id={ids[n]}{lang}", main, (en, lang, n))
                self.assertIn("<svg", main)
                if en in VIDEOS:
                    self.assertIn(f"i.ytimg.com/vi/{VIDEOS[en]}/hqdefault.jpg", main)
                    self.assertIn(f"youtube-nocookie.com/embed/{VIDEOS[en]}?autoplay=1", main)
                self.assertNotIn("<iframe", main)            # facade: no iframe before the click
                if en in VIDEOS:
                    self.assertIn("loading=lazy", main)

    def test_pages_without_data(self):
        for en, names in POSTS.items():
            for lang in ("en", "hr"):
                main = re.search(r"<main.*?</main>", self._page(en, lang), re.S).group(0)
                self.assertNotIn("<!--w:", main)
                self.assertNotIn("class=bsv", main)          # no measured chart without data
                self.assertNotIn("NaN", main)
                if "volliq_calc" in names:
                    self.assertIn(f"id=vq{lang}", main)      # the calculator works on its rules alone
                    self.assertIn('"s": null', main)
                if "tg_check" in names:
                    self.assertIn(f"id=tc{lang}", main)
                if "tg_kind" in names:
                    self.assertIn(f"id=tk{lang}", main)

    def test_too_little_data_hides(self):
        small = {"volliq": {"n": 10, "bands": [[2, 0]] * 6, "from": "2026-12-01", "to": "2026-12-01", "h": 72},
                 "tgmix": {"bot": 5, "call": 3}, "tgfollow": {"n": 3, "buckets": [1, 1, 1, 0, 0]},
                 "tgout": {"tg": {"n": 5, "up1h": .2, "rug": .1, "med24": -.5}, "x": {"n": 50, "up1h": .3, "rug": .1,
                                                                                    "med24": -.4}}}
        BC.refresh(now=1_800_000_000, measured=small, db=self.db)
        st = BC.charts(self.db)
        for f in (BC.volliq_chart, BC.volliq_drop_chart, BC.tg_mix_chart, BC.tg_outcome_chart, BC.tg_follow_chart):
            for lang in ("en", "hr"):
                self.assertEqual(f(lang, st), "", f.__name__)

    def test_faq_and_lastmod(self):
        for en in POSTS:
            for lang in ("en", "hr"):
                v = blog.get_en(en, lang)
                self.assertGreaterEqual(len(v["faq"]), 4)
                page = self._page(en, lang)
                lds = [json.loads(x.replace("<\\/", "</")) for x in
                       re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]
                graph = [g for d in lds for g in d.get("@graph", [d])]
                faq = [g for g in graph if g.get("@type") == "FAQPage"]
                self.assertEqual(len(faq), 1, (en, lang))
                self.assertEqual(len(faq[0]["mainEntity"]), len(v["faq"]))
                post = next(g for g in graph if g.get("@type") == "BlogPosting")
                self.assertGreaterEqual(post["dateModified"], "2026-12-03")
                self.assertIn(v["faq"][0][0], page)
        # an English FAQ never leaks onto a Croatian page of another post
        self.assertNotIn("faq", blog.get_en("what-is-pump-fun", "hr") or {})

    def test_internal_links(self):
        for en in POSTS:
            for lang, want in (("en", ("/rug-check", "/pricing")), ("hr", ("/hr/provjera", "/hr/cijene"))):
                page = self._page(en, lang)
                for h in want:
                    self.assertIn(f"href={h}", page, (en, lang, h))

    def test_video_facade(self):
        h = blog.video_facade("SmwBgm5t770", "A <b> title", "Chan", "hr")
        self.assertIn("A &lt;b&gt; title", h)
        self.assertIn("loading=lazy", h)
        self.assertNotIn("<iframe", h)
        self.assertEqual(blog.video_facade("bad id", "t", "c"), "")


if __name__ == "__main__":
    unittest.main()
