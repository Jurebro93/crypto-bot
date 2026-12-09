"""Bogatije javne stranice (3.12.2026., SEO: Google je pregledao /influencer/<h> i /coin/<slug>, a nije ih indeksirao):
simulator "da si pratio svaki poziv" (isti račun na poslužitelju i u skripti, trošak nikad ispod 3 %), vremenska crta
poziva, usporedba s medijanom računa, sažetak iz brojki, interaktivni graf cijene / tržišne vrijednosti, provjera ruga
na prvi pogled, FAQ s JSON-LD-om, datum osvježavanja, unutarnje poveznice. Bez podataka element se ne prikazuje.
Bez mreže."""
import json
import os
import re
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_tokenstranice_offline as TT  # noqa: E402
from kol import store as kstore  # noqa: E402
from ui import bogatije as B, kolstats as KS, public  # noqa: E402

D = 86400


def _island(html, prefix):
    m = re.search(r"<script type=application/json id=(" + prefix + r"[\w-]*)>(.*?)</script>", html, re.S)
    return json.loads(m.group(2)) if m else None


class Units(unittest.TestCase):
    CALLS = [{"ts": 100, "symbol": "AAA", "token": "a", "r1h": 0.1, "r6h": None, "r24h": 0.5, "max24": 0.8},
             {"ts": 200, "symbol": "BBB", "token": "b", "r1h": -0.2, "r6h": -0.4, "r24h": -0.5, "max24": 0.2},
             {"ts": 300, "symbol": "CCC", "token": "c", "r1h": 0.0, "r6h": 0.1, "r24h": None, "max24": 0.05}]

    def test_simulate_math_rules_and_cost_floor(self):
        s = B.simulate(self.CALLS, 100, "24h")
        self.assertEqual((s["n"], s["skip"], s["win"]), (2, 1, 1))
        self.assertAlmostEqual(s["back"], 100 * 1.5 * 0.97 + 100 * 0.5 * 0.97)
        self.assertAlmostEqual(s["pl"], s["back"] - 200)
        self.assertEqual(s["best"][1]["symbol"], "AAA")
        self.assertEqual(B.simulate(self.CALLS, 100, "24h", cost=0.0)["back"], s["back"])     # never under 3 %
        tp = B.simulate(self.CALLS, 100, "tp50")    # AAA peaked +80 %: sold at +50 %; BBB never reached it: 24 h
        self.assertAlmostEqual(tp["back"], 100 * 1.5 * 0.97 + 100 * 0.5 * 0.97)
        tp15 = B.simulate(self.CALLS, 100, "tp15")
        self.assertAlmostEqual(tp15["back"], 100 * 1.15 * 0.97 + 100 * 1.15 * 0.97)
        self.assertEqual(B.simulate(self.CALLS, 100, "6h")["n"], 2)
        self.assertIsNone(B.simulate([], 100, "24h"))

    def test_no_data_no_element(self):
        self.assertEqual(B.chart("x", "S", {"px": [(1, 1.0)], "mc": []}, "en"), "")
        self.assertEqual(B.scatter("x", self.CALLS[:2], "en"), "")
        self.assertEqual(B.simulator("x", self.CALLS[:2], "en"), "")
        self.assertEqual(B.rug_card([], "en"), "")
        self.assertEqual(B.coin_summary("S", [], [], {}, None, "en"), "")
        self.assertEqual(B.faq([], "Q"), ("", ""))
        self.assertEqual(B.chips("H", []), "")
        self.assertEqual(B.updated(None, "en"), "")
        self.assertIsNone(B.rug_qa("S", [], "en"))
        self.assertIsNone(B.who_qa("S", {"n": 0}, [], "en"))

    def test_rug_answer_names_meme_coins_only_for_a_meme(self):
        """8.12. (coin-3): a token without evidence that it is a meme coin is not told 'meme coins are very risky'."""
        checks = [("Mint authority", "revoked", "ok")]
        for lang, word in (("en", "meme coins"), ("hr", "meme coini")):
            self.assertIn(word, B.rug_qa("S", checks, lang)[1])
            self.assertNotIn(word, B.rug_qa("S", checks, lang, meme=False)[1])
            self.assertNotIn(word, B.rug_qa("S", [], lang, flag_ts=1_800_000_000, meme=False)[1])

    def test_chart_ranges_and_escaped_island(self):
        # 9.12. (proposal 6): the token chart is graf's (axes, ranges as radio tabs, a table under it); the old
        # canvas-free SVG with its JSON island and the market cap line are gone. The title is still escaped.
        now = 1_800_000_000 // D * D
        px = [(now - k * D, 1 + k / 100) for k in range(60)][::-1]
        html = B.chart("x", "<b>EVIL</script>", {"px": px, "vol": [(t, 1e6) for t, _ in px]}, "en")
        self.assertTrue(html.startswith('<figure class="gf" id="gf-x">'), html[:80])
        labels = re.findall(r'<label for="gf-x-\d">([^<]+)</label>', html)
        self.assertEqual(labels, ["7D", "30D", "90D"])     # 59 days of history: 180 d would be the same picture as 90 d
        self.assertEqual(re.findall(r'id="(gf-x-\d)" aria-label="[^"]+" checked>', html), ["gf-x-1"])   # 30 days first
        self.assertIn('class="gf-y"', html)                 # a price axis
        self.assertIn('class="gf-x"', html)                 # a time axis
        self.assertNotIn("<b>EVIL", html)
        self.assertNotIn("EVIL</script>", html)
        self.assertNotIn("rqd-", html)                      # no JSON island any more
        self.assertNotIn("data-m=mc", html)
        self.assertEqual(B.chart("x", "S", {"px": px[:1]}, "en"), "")       # one close is no chart
        short = B.chart("x", "S", {"px": px[:3]}, "en")                      # three closes: one view, no range tabs
        self.assertIn('class="gf"', short)
        self.assertNotIn("<label for=", short)

    def test_scatter_and_simulator_server_render(self):
        calls = [dict(c, ts=1_700_000_000 + i * D) for i, c in enumerate(self.CALLS * 3)]
        sc = B.scatter("p", [{"ts": c["ts"], "r24h": c["r24h"], "r1h": c["r1h"], "sym": c["symbol"]} for c in calls], "en")
        self.assertEqual(sc.count("<circle data-i="), 6)     # the three without a 24 h result are not drawn
        self.assertIn("higher after 24 h (3)", sc)
        sim = B.simulator("p", calls, "hr")
        s = B.simulate(calls)
        self.assertIn(f"data-o=n>{s['n']}<", sim)
        self.assertIn("Prodaj 24 sata nakon objave", sim)
        self.assertEqual(len(_island(sim, "rqm-")["c"]), 9)
        self.assertIn("<option value=3 selected>", sim)

    def test_croatian_number_forms(self):
        self.assertEqual([B.hr_n(n, "a", "b", "c") for n in (1, 2, 4, 5, 11, 12, 21, 22, 25)],
                         ["a", "b", "b", "c", "c", "c", "a", "b", "c"])


class Pages(TT.Base):
    """The token page fixture plus @richcaller (14 clean calls, two of them of the token MIDA) and three accounts that
    make the median account."""

    def fixtures(self):
        super().fixtures()
        kc = kstore.connect(os.environ["KOL_DB"])
        toks = [TT.A, TT.A] + [f"Rich{i:02d}" + "r" * 38 for i in range(12)]
        for i, tok in enumerate(toks):
            r24 = (0.6, -0.4, 0.2, -0.7, 1.5, -0.1, 0.05, -0.3, 0.9, -0.5, 0.1, -0.2, 0.3, -0.6)[i]
            kc.execute("INSERT INTO calls (tweet_id, token, handle, ts, url, kind, symbol, mcap0, r1h, r6h, r24h, max24) "
                       "VALUES (?,?,?,?,?,'call',?,?,?,?,?,?)",
                       (f"rc{i}", tok, "richcaller", TT.NOW - (2 + i) * D, f"https://x.com/richcaller/status/{500 + i}",
                        "MIDA" if tok == TT.A else f"R{i}", 3e6, r24 / 4, r24 / 2, r24, max(r24, 0) + 0.1))
        for h in ("m1", "m2", "m3"):
            for i in range(10):
                kc.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind, symbol, mcap0, r1h, r24h, max24) VALUES "
                           "(?,?,?,?,'call','X',1e6,?,?,?)", (f"{h}{i}", f"T{i}", h, TT.NOW - (3 + i) * D,
                                                               0.05 * (i % 3 - 1), 0.1 * (i % 5 - 2), 0.2))
        st = json.dumps({"measured": 14, "hit_rate": .4, "med_max24": .5, "rug_rate": .05, "prepump_rate": 0})
        for h in ("richcaller", "goodcaller", "m1", "m2", "m3"):
            kc.execute("INSERT OR REPLACE INTO kols (handle, name, followers, score, stats) VALUES (?,?,?,?,?)",
                       (h, h.title(), 5000, 50, st))
        kc.commit()
        kc.close()
        KS._BASE.clear()

    def tearDown(self):
        KS._BASE.clear()
        super().tearDown()

    def test_profile_with_data(self):
        self.refresh()
        code, html = self.html("/influencer/richcaller")
        self.assertEqual(code, 200)
        self.assertNotIn("noindex", html.split("</head>")[0])
        # 8.12. (audit influenceri-1): two calls of MIDA count once, so 13 clean calls, not 14
        # 8.12. evening (revizija, prijedlog 9): the chart is the profile's second screen and is titled as the chart
        # of first calls ("First calls: the result a day later"; was "Every measured call on a timeline")
        for s in ("In short", "Out of 13 clean measured calls @richcaller posted", "rq-sim", "If you had followed every call",
                  "First calls: the result a day later", "@richcaller against the median influencer", "Median of 4 accounts",
                  "Questions about @richcaller", "What was @richcaller's best call?",
                  "How much would I have made following every @richcaller call?", "Which coins has @richcaller called?",
                  "Most recent: ", "Coins @richcaller called", 'href="/coin/mida"', "Updated ", '"dateModified"',
                  'href="/check-influencer"', 'href="/rug-check"', 'href="/pricing"', '"FAQPage"'):
            self.assertIn(s, html, s)
        sim = B.simulate(KS.clean_calls(self._kol(), "richcaller"))
        self.assertIn(f"would have turned {B._money(sim['inv'], 'en')} into {B._money(sim['back'], 'en')}", html)
        self.assertEqual(len(_island(html, "rqm-")["c"]), 13)   # the simulator follows each token once
        ld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        faq = next(x for x in ld if x["@type"] == "FAQPage")
        self.assertEqual(len(faq["mainEntity"]), 6)
        self.assertTrue(next(x for x in ld if x["@type"] == "ProfilePage")["dateModified"].endswith("Z"))
        self.assertEqual(html.count("<details>"), 6)            # the FAQ is visible, not only in JSON-LD
        hr = self.html("/hr/influencer/richcaller")[1]
        for s in ("Ukratko", "Od 13 čistih izmjerenih poziva koje je @richcaller objavio", "Da si pratio svaki poziv",
                  "Coini koje je @richcaller zvao", 'href="/hr/coin/mida"', "Osvježeno ", 'href="/hr/provjeri-influencera"',
                  'href="/hr/cijene"', "Koji je bio najbolji poziv od @richcaller?"):
            self.assertIn(s, hr, s)

    def _kol(self):
        import sqlite3
        return sqlite3.connect(os.environ["KOL_DB"])

    def test_profile_with_little_data(self):
        self.refresh()
        kc = kstore.connect(os.environ["KOL_DB"])
        kc.execute("UPDATE kols SET stats=? WHERE handle='goodcaller'", (json.dumps({"measured": 3}),))
        kc.commit()
        kc.close()
        public._cache.clear()
        code, html = self.html("/influencer/goodcaller")
        self.assertEqual(code, 200)
        self.assertIn("noindex", html.split("</head>")[0])
        for s in ("class='rq rq-sim'", "class=rq-sum", "class='rq rq-sc'", "FAQPage", "against the median influencer"):
            self.assertNotIn(s, html, s)
        self.assertIn('href="/check-influencer"', html)

    def test_coin_pages_rich_sections(self):
        self.refresh()
        code, html = self.html("/coin/mida")
        self.assertEqual(code, 200)
        # 9.12. (proposal 6): one graf chart of the price (axes, ranges), the old rq-ch chart and its market cap line
        # are gone; the sections below now sit behind one "More"
        for s in ('<figure class="gf" id="gf-t">', "MIDA price history", "Rug check at a glance",
                  "Who holds the supply", "Over the last ", "clean influencer calls of MIDA by 3 accounts",
                  "Every measured call on a timeline", "Influencers who called MIDA", 'href="/influencer/goodcaller"',
                  "Is MIDA a rug pull?", "On our last check MIDA passed", '"dateModified"', "Updated ",
                  'href="/rug-check"', 'href="/check-influencer"', 'href="/pricing"'):
            self.assertIn(s, html, s)
        self.assertEqual(html.count("<svg viewBox='0 0 640 220'"), 0)     # no static chart without axes
        self.assertEqual(html.count('<figure class="gf"'), 1)               # one chart, price not drawn twice
        self.assertEqual(html.count("<details class=tkv-more"), 1)
        ld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        names = [q["name"] for x in ld if x["@type"] == "FAQPage" for q in x["mainEntity"]]
        self.assertIn("Is MIDA a rug pull?", names)
        self.assertIn("Who called MIDA?", names)
        hr = self.html("/hr/coin/mida")[1]
        for s in ("Provjera ruga na prvi pogled", "Je li MIDA rug pull?", "Influenceri koji su zvali MIDA", "Osvježeno ",
                  'href="/hr/provjera"', "U zadnjih "):
            self.assertIn(s, hr, s)

    def test_thin_and_top100_coin_pages(self):
        code, html = self.html("/coin/peng")      # top 100 before any snapshot or candle: audit only
        self.assertEqual(code, 200)
        self.assertIn("Rug check at a glance", html)
        self.assertIn("Is PENG a rug pull?", html)
        self.assertIn('href="/rug-check/peng"', html)
        for s in ("class='rq rq-sc'", "Influencers who called", "class='rq rq-ch'", 'class="gf"'):
            self.assertNotIn(s, html, s)
        self.refresh()
        code, html = self.html("/coin/thin")
        self.assertEqual(code, 200)
        for s in ("class='rq rq-sc'", "Influencers who called", "Is THIN a rug pull?"):
            self.assertNotIn(s, html, s)


if __name__ == "__main__":
    unittest.main()
