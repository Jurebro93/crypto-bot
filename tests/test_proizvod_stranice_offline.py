"""3.12. (SEO): the new blocks of /pricing and /check-influencer (both languages): the measured outcome chart and the
calculator, the plan toggle and comparison, the influencer histogram, the period slider, the quiz, the video facade,
FAQ + JSON-LD with dateModified. Numbers only from the data; without data the block is not there. No network.

    python3 -m unittest tests.test_proizvod_stranice_offline
"""
import json
import os
import re
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ui import cijene, naslovnica as N, provjeri  # noqa: E402
from tests.test_naslovnica_offline import BANNED, NOW, Base, kol_fixture, main_text, visible  # noqa: E402
from tests.test_skrivanje_offline import INTERNAL  # noqa: E402


def ld(html):
    raw = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    return [json.loads(r) for r in raw]


def accounts_fixture(path, n_acc=25, per=10):
    """n_acc influencers with `per` calls each; influencer k has k % 10 + 1 calls up +30 %, the rest -20 %."""
    kol_fixture(path, n=0)
    con = sqlite3.connect(path)
    rows, tid = [], 0
    for k in range(n_acc):
        for j in range(per):
            tid += 1
            rows.append((f"a{tid}", f"T{tid}", f"acc{k}", NOW - 3 * 86400 - j * 60, "u", "S", "call", 1e6, 0.01,
                         0.3 if j < k % 10 + 1 else -0.2, 0.3, 1, 1, 1, 1, None, 0, "x"))
    con.executemany("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


class Numbers(Base):
    def test_outcome_distribution_and_windows_from_the_data(self):
        kol_fixture(os.environ["KOL_DB"])
        d = N.outcome_dist(NOW)
        self.assertEqual(d["n"], 120)                          # bots, the late call and the winner search left out
        self.assertEqual(d["buckets"], [12, 0, 78, 30, 0, 0])  # -95 %, -10 %, +20 % less a 3 % cost
        self.assertAlmostEqual(d["loss"], 12 / 120)
        self.assertAlmostEqual(d["up"], 30 / 120)
        self.assertAlmostEqual(d["median"], 0.9 * 0.97 - 1)
        self.assertAlmostEqual(d["loss_mean"], 0.05 * 0.97 - 1)
        w = N.window_numbers(NOW)
        self.assertEqual([x["days"] for x in w], list(N.WINDOWS))
        self.assertTrue(all(x["n"] == 120 and abs(x["up"] - 0.25) < 1e-9 for x in w))
        self.assertIsNone(N.account_spread(NOW))               # one influencer: no histogram
        self.assertEqual(set(N.proof(NOW)) >= {"dist", "accounts", "windows"}, True)

    def test_account_spread(self):
        accounts_fixture(os.environ["KOL_DB"])
        a = N.account_spread(NOW)
        self.assertEqual((a["accounts"], a["n"]), (25, 250))
        self.assertEqual(sum(a["bins"]), 25)
        wins = sum(k % 10 + 1 for k in range(25))
        self.assertAlmostEqual(a["avg"], wins / 250)
        self.assertEqual(a["beat"], sum(1 for k in range(25) if (k % 10 + 1) / 10 > wins / 250))

    def test_small_samples_give_nothing(self):
        kol_fixture(os.environ["KOL_DB"], n=20)
        self.assertIsNone(N.outcome_dist(NOW))
        self.assertIsNone(N.window_numbers(NOW))
        self.assertIsNone(N.account_spread(NOW))


class Pages(Base):
    def data(self):
        kol_fixture(os.environ["KOL_DB"])
        d = {"dist": N.outcome_dist(NOW), "windows": N.window_numbers(NOW)}
        accounts_fixture(os.path.join(self.tmp, "acc.db"))
        d["accounts"] = N.account_spread(NOW, os.path.join(self.tmp, "acc.db"))
        return d

    def test_with_data_every_block_and_the_seo_audit(self):
        from ops import seoaudit as A
        d = self.data()
        for lang in ("hr", "en"):
            pr = cijene.page(lang, data=d)
            self.assertIn("id=ishodi", pr)
            self.assertIn("<svg class=cj-svg", pr)
            self.assertIn("id=cjcalc", pr)
            self.assertIn("data-loss='0.1000'", pr)
            self.assertIn("data-med='-0.1270'", pr)
            self.assertIn("10 %" if lang == "hr" else "10%", main_text(pr))
            self.assertIn(N.num(120, lang), main_text(pr))
            ck = provjeri.page(lang, data=d)
            self.assertIn("id=prosjek", ck)
            self.assertIn("id=pvwin", ck)
            self.assertEqual(ck.count("class=pv-q "), 3)
            self.assertIn("25 influencera" if lang == "hr" else "25 influencers", main_text(ck))
            for path, html in ((N.href("pricing", lang), pr), (N.href("check", lang), ck)):
                f, issues = A.check(A.BASE + path, 200, html)
                self.assertEqual(issues, [], (path, issues))
                text = visible(html)
                self.assertIsNone(INTERNAL.search(text), path)
                for b in BANNED:
                    self.assertNotIn(b, text, (path, b))

    def test_without_data_no_block_and_no_dash(self):
        for lang in ("hr", "en"):
            pr = cijene.page(lang, data={})
            ck = provjeri.page(lang, data={})
            for html, gone in ((pr, ("id=ishodi", "id=cjcalc", "class=cj-svg")),
                               (ck, ("id=prosjek", "id=pvwin", "class=pv-q", "class=cj-svg"))):
                for g in gone:
                    self.assertNotIn(g, html, g)
                body = html.split("<main", 1)[1].split("</main>", 1)[0]
                self.assertNotRegex(visible(body), r"(^|\s)[–—](\s|$)")
            # the parts that need no data stay: comparison, toggle, FAQ, video facade, links
            self.assertIn("id=cjcmp", pr)
            self.assertIn("name=cjbill", pr)
            self.assertIn("data-f=", pr)
            self.assertIn("i.ytimg.com/vi/" + provjeri.VIDEO["id"], ck)
            self.assertIn("loading=lazy", ck)
            self.assertNotIn("<iframe", ck)                     # the player loads only on a click
            self.assertIn("youtube-nocookie.com/embed/", ck)    # (in the script)
            for html in (pr, ck):
                for href in (("/hr/influenceri", "/hr/provjera", "/hr/solana-meme-coini", "/hr/indeks-sezone-meme-coina")
                             if lang == "hr" else ("/influencers", "/rug-check", "/solana-meme-coins",
                                                   "/meme-coin-season-index")):
                    self.assertIn(f"href={href}", html, href)

    def test_faq_jsonld_and_updated_date(self):
        for lang in ("hr", "en"):
            for page, faq in ((cijene.page(lang, data={}), cijene.T[lang]["faq"]),
                              (provjeri.page(lang, data={}), provjeri.X[lang]["faq"])):
                graph = ld(page)[0]["@graph"]
                web = next(g for g in graph if g["@type"] == "WebPage")
                self.assertEqual(web["dateModified"], cijene.UPDATED)
                self.assertEqual(web["inLanguage"], lang)
                qa = next(g for g in graph if g["@type"] == "FAQPage")["mainEntity"]
                self.assertEqual([q["name"] for q in qa], [q for q, _a in faq])
                self.assertGreaterEqual(len(qa), 6)
                for q, _a in faq:
                    self.assertIn(q, visible(page))               # every FAQ answer is also on the page
                self.assertIn(f"datetime={cijene.UPDATED}", page)
        self.assertIn("Ažurirano 3. 12. 2026.", visible(cijene.page("hr", data={})))
        self.assertIn("Updated 3 Dec 2026", visible(provjeri.page("en", data={})))

    def test_result_page_keeps_the_blocks(self):
        kol_fixture(os.environ["KOL_DB"])
        html = provjeri.check("hr", {"h": "caller1"}, "c" * 32, "4.4.4.4")
        self.assertIn("@caller1: 120 izmjerenih poziva", main_text(html))
        self.assertIn("id=citanje", html)


if __name__ == "__main__":
    unittest.main()
