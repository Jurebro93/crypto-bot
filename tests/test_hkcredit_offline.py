"""HK-PRIJAVA (14.12.2026): the sponsor's rule for the Long Tail entry, offline: "Credit the data. Show "Data by
Coingecko API" wherever the data appears".

1. One wording: the visible credit is exactly "Data by CoinGecko API" in every module of the entry that shows one (the
   tracker and the coin page's Graduation card through ui/longtailpub.credit, the token check page, the check's command
   line, the static report, the judges' page), in English on the Croatian pages too; the earlier wording is gone from
   those modules and from the judges' part of the README.
2. Every page kind of the Hackathon cluster that shows data carries that credit as a link to CoinGecko's API page next
   to the data, EN and HR: the overview (under the finding and its boxes, under the winner cards, under the answer
   tiles, under the charts, in the line above the survival tables, under the calls table), What to do now (under the
   boxes and under each table of measured conditions and rules), Winners (under the cards), one winner (under its
   facts and, since the judge check of 14.12., under how to spot the next one, the timeline, the first buyers'
   record, the holders and the similar tokens), Wallets (under the table), CoinGecko API (under the calls table).
3. No credit next to nothing: without the analysis cache ("Being measured, back soon") and with a cache from before the
   first graduations the cluster's own blocks carry none.
The analysis fixture is the made-up one of tests/test_hkstranice_offline.py; the tracker database is synthetic.
"""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import check, report  # noqa: E402
from tests.test_hkstranice_offline import fixture, main, tested_rows  # noqa: E402
from tests.test_longtailui_offline import build_db  # noqa: E402
from tests.test_ltcheck_offline import wait_for_tracker  # noqa: E402
from ui import hackathon as H  # noqa: E402
from ui import hkpages as K  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from ui import ltcheck  # noqa: E402

PHRASE = "Data by CoinGecko API"
OLD = "Powered by"
# the credit as a link: CoinGecko's API page, the same address on every page of the entry, opened in a new tab
LINK = re.compile(r'<a href="https://www\.coingecko\.com/en/api/" target=_blank rel="noopener">([^<]*)</a>')
LINE = '<p class=lt-src style="font-size:13.5px;margin:6px 4px 12px"><a href="https://www.coingecko.com/en/api/"'
ENTRY_SOURCES = ("ui/longtailpub.py", "ui/ltcheck.py", "ui/hackathon.py", "ui/hkpages.py", "ui/hkbar.py",
                 "ui/tokenstranica.py", "longtail/check.py", "longtail/report.py", "longtail/README.md")
README_CUT = "MemeSonar (the rest of this repository, not part of the entry)"
MEASURING = {"en": "Being measured, back soon.", "hr": "Mjeri se, vraćamo se uskoro."}


def credits(case, body):
    """The positions of every link to CoinGecko's API page in `body`; each one reads exactly the credit."""
    found = list(LINK.finditer(body))
    for m in found:
        case.assertEqual(m.group(1), PHRASE)
    case.assertEqual(body.count(PHRASE), len(found), "the credit is always the link")
    case.assertNotIn(OLD, body)
    return [m.start() for m in found]


def analysis():
    d = fixture()
    d["window"]["newest_days"] = 30
    d["tested"] = tested_rows()
    return d


class Wording(unittest.TestCase):
    def test_one_wording_in_every_module_of_the_entry(self):
        for lang in ("en", "hr"):   # the brand phrase stays in English on the Croatian pages
            self.assertEqual(L.T[lang]["credit"], PHRASE)
            self.assertEqual(ltcheck.T[lang]["credit"], PHRASE)
            self.assertIn(f'<a href="{L.CG_API_URL}" target=_blank rel="noopener">{PHRASE}</a>', L.credit(lang))
            self.assertTrue(L.credit(lang).startswith(LINE))
        self.assertEqual(L.CG_API_URL, "https://www.coingecko.com/en/api/")
        self.assertEqual(ltcheck.CG_API, L.CG_API_URL)
        self.assertEqual(H.CG_CREDIT, PHRASE)
        self.assertEqual(H.CG_API_URL, L.CG_API_URL)   # 14.12. (review): the judges' page linked it without the slash
        self.assertTrue(check.CREDIT.startswith(PHRASE + " (https://www.coingecko.com/en/api/)"), check.CREDIT)
        self.assertEqual(report.CREDIT, f'<a href="https://www.coingecko.com/en/api/">{PHRASE}</a>')

    def test_the_earlier_wording_is_gone(self):
        for name in ENTRY_SOURCES:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                self.assertFalse(OLD in f.read(), name)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            judges = f.read().split(README_CUT, 1)[0]
        self.assertFalse(OLD in judges, "README.md still has the earlier wording")
        self.assertTrue(f'"{PHRASE}"' in judges, "README.md does not name the credit")


class ClusterPages(unittest.TestCase):
    """One test per page kind of the cluster's subpages, from the analysis fixture, EN and HR."""

    def setUp(self):
        self.d = analysis()
        self.load = mock.patch.object(K, "load", return_value=self.d)
        self.load.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "none", "survival.db"),
                                                "LONGTAIL_DIR": os.path.join(self.tmp.name, "none")})
        self.env.start()
        L.drop_cache()

    def tearDown(self):
        self.env.stop()
        self.load.stop()
        L.drop_cache()
        self.tmp.cleanup()

    def body(self, path):
        code, raw, ctype = K.route(path)
        self.assertEqual((code, ctype), (200, "text/html"), path)
        return main(raw.decode())

    def test_what_to_do_now(self):
        for path in ("/hackathon/what-to-do", "/hr/hackathon/sto-sada"):
            body = self.body(path)
            pos = credits(self, body)
            self.assertEqual(len(pos), 3, path)
            boxes, tested, rules = (body.index(x) for x in ("<div class=hk-boxes>", "<h2 id=tested", "<h2 id=rules"))
            after = body.index("<h2 id=before-bonding")
            self.assertTrue(boxes < pos[0] < tested < pos[1] < rules < pos[2] < after, path)
            self.assertIn("</div></div>" + LINE, body, path)               # right under the yellow boxes
            self.assertEqual(body.count("</table></div>" + LINE), 2, path)   # right under each of the two tables
            self.assertIn("Not financial advice", body)

    def test_winners(self):
        for path in ("/hackathon/winners", "/hr/hackathon/pobjednici"):
            body = self.body(path)
            pos = credits(self, body)
            self.assertEqual(len(pos), 1, path)
            self.assertLess(body.rindex("<div class=hkp-card>"), pos[0], path)   # under the last card
            self.assertIn("</div></div>" + LINE, body, path)

    def test_one_winner(self):
        for path in ("/hackathon/winners/sample1", "/hr/hackathon/pobjednici/sample1"):
            body = self.body(path)
            pos = credits(self, body)
            self.assertTrue(body.index("<h2 id=facts") < pos[0] < body.index("<h2 id=why"), path)
            self.assertIn("</dl>" + LINE, body, path)                      # right under the facts
            # 14.12. (judge check): also under each block further down that is built on CoinGecko prices or holder
            # counts, and under no other block (calls, mentions, paid orders and the creator are not CoinGecko data)
            ids = re.findall(r"<h2 id=([a-z0-9-]+)", body)
            self.assertEqual(ids, ["facts", "why", "spot", "timeline", "first-buyers", "tracked", "calls", "mentions",
                                   "dexscreener", "creator", "holders", "lookalikes"], path)
            cut = [body.index(f"<h2 id={i}") for i in ids] + [len(body)]
            with_credit = [i for n, i in enumerate(ids) if any(cut[n] < x < cut[n + 1] for x in pos)]
            self.assertEqual(with_credit, ["facts", "spot", "timeline", "first-buyers", "holders", "lookalikes"], path)
            self.assertEqual(len(pos), 6, path)                            # one each

    def test_wallets(self):
        for path in ("/hackathon/wallets", "/hr/hackathon/novcanici"):
            body = self.body(path)
            pos = credits(self, body)
            self.assertEqual(len(pos), 1, path)
            self.assertIn("</table></div>" + LINE, body, path)
            self.assertLess(body.rindex("solscan.io/account/"), pos[0], path)   # under the last row

    def test_coingecko_page(self):
        u = {"jobs": {"live": 1000, "hist": 234, "check": 7}, "days": [["2026-12-01", 1]]}
        with mock.patch.object(H, "_usage", return_value=u), mock.patch.object(H, "_job_calls", return_value={}):
            for path in ("/hackathon/coingecko", "/hr/hackathon/coingecko"):
                body = self.body(path)
                pos = credits(self, body)
                self.assertEqual(len(pos), 1, path)
                self.assertTrue(body.index("<tr class=hk-sum>") < pos[0] < body.index("<h2 id=cg-pages"), path)
                self.assertIn(f'</table></div><p class=hk-attr><a href="{H.CG_API_URL}" target=_blank '
                              f'rel="noopener">{PHRASE}</a> · ', body, path)

    def test_no_credit_next_to_nothing(self):
        empty = {"v": 1, "computed": 1764000000, "window": {"from": None, "to": None, "n_graduations": 0},
                 "method": ["The tracker has no graduations with a price path yet."], "tried": 0, "rules": [],
                 "boxes": [{"kind": "wait", "title": "Being measured", "lines": ["No graduations yet."]}],
                 "winners": [], "wallets": []}
        for d in (None, empty):
            with mock.patch.object(K, "load", return_value=d):
                for path in ("/hackathon/what-to-do", "/hr/hackathon/sto-sada", "/hackathon/winners",
                             "/hr/hackathon/pobjednici", "/hackathon/wallets", "/hr/hackathon/novcanici",
                             "/hackathon/winners/sample1"):
                    code, raw, _ct = K.route(path)
                    body = main(raw.decode())
                    self.assertNotIn(PHRASE, body, (path, d is None))
                    self.assertNotIn("coingecko.com/en/api", body, (path, d is None))
                    if code == 200 and (d is None or "winners" in path or "pobjednici" in path or "wallets" in path
                                        or "novcanici" in path):
                        self.assertIn(MEASURING["hr" if path.startswith("/hr/") else "en"], body, path)
            for lang in ("en", "hr"):
                for block in (K.overview_finding(lang, d), K.overview_winners(lang, d)):
                    self.assertNotIn(PHRASE, block, (lang, d is None))
                    self.assertIn(MEASURING[lang], block, (lang, d is None))


class Overview(unittest.TestCase):
    """/hackathon and /hr/hackathon with a tracker database and the analysis fixture."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db})
        self.env.start()
        for k in ("HACKATHON_README_PASS", "HACKATHON_MENU"):
            os.environ.pop(k, None)
        L.drop_cache()
        H._sol.update(t=0.0, db=None, data=None)

    def tearDown(self):
        self.env.stop()
        L.drop_cache()
        H._sol.update(t=0.0, db=None, data=None)

    def test_overview_credits_each_block_of_data(self):
        for lang in ("en", "hr"):
            with mock.patch.object(K, "load", return_value=analysis()):
                body = main(H.page(lang))
            marks = ["id=finding", "id=hk-try", "id=winners", "id=answers", "id=numbers", "id=coingecko", "id=solana"]
            at = [body.index(x) for x in marks]
            self.assertEqual(at, sorted(at), lang)
            pos = credits(self, body)
            per = [sum(1 for p in pos if a < p < b) for a, b in zip(at, at[1:])]
            # the finding and its boxes; nothing by the form; the winner cards; the tiles and the charts; the line
            # above the survival tables; the calls table
            self.assertEqual(per, [1, 0, 1, 2, 1, 1], lang)
            self.assertEqual(len(pos), 6, lang)
            self.assertEqual(body.count(LINE), 4, lang)                    # the tracker's own line, four times
            answers = body[at[3]:at[4]]
            self.assertIn("</em></div></div>" + LINE, answers, lang)        # right under the last tile
            self.assertLess(answers.rindex("</figure></div>"), answers.rindex(LINE), lang)   # under the last chart
            self.assertIn("</div></div>" + LINE, body[at[0]:at[1]], lang)  # right under the yellow boxes
            self.assertIn("</div></div>" + LINE, body[at[2]:at[3]], lang)  # right under the winner cards
            self.assertRegex(body[at[4]:at[5]], rf'UTC\. <a href="{re.escape(H.CG_API_URL)}" target=_blank '
                                                rf'rel="noopener">{PHRASE}</a></p>')
            self.assertIn(f'<p class=hk-attr><a href="{H.CG_API_URL}" target=_blank rel="noopener">{PHRASE}</a> · ',
                          body[at[5]:at[6]], lang)

    def test_overview_without_the_analysis_credits_only_the_tracker_blocks(self):
        with mock.patch.object(K, "load", return_value=None):
            body = main(H.page("en"))
        at = [body.index(x) for x in ("id=finding", "id=winners", "id=answers", "id=numbers", "id=coingecko",
                                      "id=solana")]
        pos = credits(self, body)
        self.assertEqual([sum(1 for p in pos if a < p < b) for a, b in zip(at, at[1:])], [0, 0, 2, 1, 1])
        self.assertEqual(body[at[0]:at[2]].count(MEASURING["en"]), 2)


if __name__ == "__main__":
    unittest.main()
