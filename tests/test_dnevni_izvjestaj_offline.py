"""The morning e-mail, new layout (report/dnevni.py, 7.12.): what is new (PR merges + novosti), the freshness table,
the BNB section, the Solana wallets, the server; honest without databases; run_report.build uses it."""
import json
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from report import dnevni  # noqa: E402

NOW = 1_796_000_000   # 2026-12-04 ~ 05:33 UTC
HOSTILE = re.compile(r"<script>alert|<img src=x|\"><img")

GIT = ("1795990000\tMerge pull request #231: BNB u sučelju (/bnb)\n"
       "1795985000\tSEO: jezgra indeksa i sitemapa (#230)\n"
       "1795980000\tMerge pull request #229 from Jurebro93/risk-off-iznimka\n"
       "1795970000\tMerge branch 'main' into x\n"
       "1795960000\tobičan commit na mainu\n")


class Parse(unittest.TestCase):
    def test_merges(self):
        prs = dnevni.parse_merges(GIT)
        self.assertEqual([p["pr"] for p in prs], ["231", "230", "229", None])
        self.assertEqual(prs[0]["title"], "BNB u sučelju (/bnb)")
        self.assertEqual(prs[1]["title"], "SEO: jezgra indeksa i sitemapa")   # squash merge: the number at the end
        self.assertEqual(prs[2]["title"], "risk off iznimka")                 # GitHub's default subject: the branch name
        self.assertEqual(prs[3]["title"], "običan commit na mainu")


class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.env = mock.patch.dict(os.environ, {"DATA_DIR": d, "BNB_DB": os.path.join(d, "bnb.db"), "BNB_ON": "1",
                                                "INSAJDERI_DB": os.path.join(d, "nema-insajderi.db"),
                                                "RENDER_GIT_COMMIT": "abcdef1234"})
        self.env.start()
        from bnb import store
        con = store.connect(os.path.join(d, "bnb.db"))
        con.execute("INSERT INTO bnb_tokens (chain, token, symbol, meme) VALUES ('bsc', '0xaaa1', 'CAKEDOG', 1)")
        con.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_x, tier, peak_mc, mcap0, n_part, src, fetched, built_ts)"
                    " VALUES ('bsc', 'e1', 'pumpa', '0xaaa1', 'CAKEDOG', ?, 3.4, 'pumpa15', 21e6, 4e6, 57, 'gt', 1, ?)", (NOW - 7200, NOW - 7000))
        con.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_x, tier, peak_mc, mcap0, n_part, src, fetched, built_ts)"
                    " VALUES ('bsc', 'e2', 'pumpa', '0xbbb2', '<script>alert(1)</script>', ?, 2.1, 'pumpa2', 3e6, 1.2e6, 12, 'dex', 0, ?)",
                    (NOW - 5 * 86400, NOW - 5 * 86400))
        con.execute("INSERT INTO bnb_pp (chain, owner, members, n_members, cls, why, n_pumps15, n_pumps2, n_tokens, med_lead_min, pnl_usd, pumps, confirmed_ts, last_seen, updated)"
                    " VALUES ('bsc', '0xWALLETaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa1111', '[]', 1, 'prije_pumpe', 'x', 2, 1, 3, 37.0, 2600.0, '[]', ?, ?, ?)",
                    (NOW - 400, NOW - 3000, NOW))
        con.execute("INSERT INTO bnb_runs (ts, kind, secs, calls, detail) VALUES (?, 'pass', 1500.0, '{}', '')", (NOW - 600,))
        con.execute("INSERT INTO bnb_kv VALUES ('last', ?)", (json.dumps({"lijevak": {"pumpe15_1d": 5, "pumpe15_1h": 3, "pumpe2_1d": 4,
                    "pumpe2_1h": 2, "procitano": 24, "rani": 300, "rani_prodali": 60, "potvrdjeno": 1}}),))
        con.commit()
        con.close()
        # the novosti file: one entry after the last report, one before
        self.nov = os.path.join(d, "novosti.json")
        with open(self.nov, "w", encoding="utf-8") as f:
            json.dump([{"datum": "2026-12-03", "naslov": "Nova stranica BNB", "tekst": "pumpe i novčanici na BNB lancu."},
                       {"datum": "2026-11-01", "naslov": "Staro", "tekst": "ne ulazi"}], f)
        from ui import novo
        self.novo_patch = mock.patch.object(novo, "FILE", self.nov)
        self.novo_patch.start()
        novo._cache.update(mtime=None, items=[])

    def tearDown(self):
        self.novo_patch.stop()
        self.env.stop()
        self.tmp.cleanup()

    def _data(self, state):
        with mock.patch.object(dnevni, "merges_since", return_value=dnevni.parse_merges(GIT)):
            d = dnevni.collect(NOW, state)
        return {"ts": NOW, "fokus": True, "midcap": {}, "dnevni": d}

    def test_sections_with_the_data(self):
        data = self._data({"sent_ts": NOW - 86400, "report_commit": "old"})
        html = dnevni.render(data, {"naslov": dnevni.title(data["dnevni"])}, "pravila (dnevni)")
        for s in ("Ukratko", "Što je novo u aplikaciji", "Osvježeni podaci", "BNB Chain", "Novčanici prije pumpe (Solana)", "Server"):
            self.assertIn(s, html, s)
        # what is new: the PRs and the novosti entry after the last report, the deploy line
        self.assertIn("#231 BNB u sučelju (/bnb)", html)
        self.assertIn("Nova stranica BNB", html)
        self.assertNotIn("Staro", html)
        self.assertIn("Nova verzija aplikacije od zadnjeg izvještaja (commit abcdef1)", html)
        self.assertIn("4 novih promjena", html)                                   # the title
        # freshness: bnb rows green with counts, a missing database red
        self.assertIn("BNB: pumpe pronađene", html)
        self.assertRegex(html, r"BNB: pumpe pronađene</a></td><td[^>]*><span style=\"color:#15803d\">prije 1 h")
        self.assertIn("1 pumpi", html)
        self.assertIn("nema baze/tablice", html)
        # BNB: the new pump (24 h) with its DexScreener link, the old one not among the new; the wallet row
        bnb = html.split("BNB Chain</div>")[1].split("Novčanici prije pumpe (Solana)")[0]
        self.assertIn('href="https://dexscreener.com/bsc/0xaaa1"', bnb)
        self.assertIn("4,4×", bnb)   # peak_x 3.4 (+340 %) is shown as 1 + x (7.12.)
        self.assertNotIn("alert(1)", bnb)
        self.assertIn("0xWALL", bnb)
        self.assertIn("potvrđeno", bnb)
        self.assertIn("+2,600.00 $", bnb)
        # Solana: honest without the database
        self.assertIn("Baza novčanika (insajderi.db) još ne postoji", html)
        self.assertIsNone(HOSTILE.search(html))
        self.assertIn("Bez AI poziva (pravila)", html)

    def test_honest_without_anything(self):
        from ui import novo
        with mock.patch.dict(os.environ, {"DATA_DIR": tempfile.mkdtemp(), "BNB_DB": "/nonexistent/bnb.db"}), \
                mock.patch.object(dnevni, "merges_since", return_value=[]), \
                mock.patch.object(novo, "FILE", "/nonexistent/novosti.json"):
            novo._cache.update(mtime=None, items=[])
            d = dnevni.collect(NOW, {})
        html = dnevni.render({"ts": NOW, "dnevni": d}, None, "pravila")
        self.assertIn("BNB baza još ne postoji", html)
        self.assertIn("nije bilo promjena u aplikaciji", html)
        self.assertNotIn("Traceback", html)

    def test_build_uses_the_new_layout(self):
        import run_report
        data = self._data({"sent_ts": NOW - 86400})
        del data["dnevni"]
        with mock.patch.object(run_report.collect, "collect", return_value=data), \
                mock.patch.object(run_report, "OUT", self.tmp.name), \
                mock.patch.object(run_report, "STATE", os.path.join(self.tmp.name, "state.json")), \
                mock.patch.object(dnevni, "merges_since", return_value=dnevni.parse_merges(GIT)):
            day, path, html, interp, source = run_report.build(use_ai=True, now=NOW, weekly=False)
        self.assertEqual(source, "pravila (dnevni)")                                # no AI call in the new layout
        self.assertTrue(html.isascii())
        self.assertIn("Osvje&#382;eni podaci", html)
        self.assertIn("BNB Chain", html)
        self.assertTrue(run_report.subject(day, interp).startswith("MemeSonar "))


if __name__ == "__main__":
    unittest.main()
