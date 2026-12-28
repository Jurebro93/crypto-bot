import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import html, search  # noqa: E402


class NavTest(unittest.TestCase):
    def test_every_page_in_menu_once_and_natjecanje_visible(self):
        hrefs = [p["href"] for _, items in html.SECTIONS for p in items]
        self.assertEqual(len(hrefs), len(set(hrefs)))
        out = html.page("x", "<h1>x</h1>", "/token/abc")
        # 10.11. (Jure, prijedlog 3.5): the side menu keeps only the core items + Više; 8.12. (IZBORNIK): five items,
        # the last one Račun (it was "Više"), each with its icon
        self.assertNotIn('href="/vise"', out)
        self.assertIn('href="/racun"', out)
        self.assertIn('href="/kol"', html.side_menu("/tokens", "/token/abc"))   # 19.11.: Natjecanje is gone
        self.assertRegex(html.side_menu("/tokens", "/token/abc"), r'<a href="/tokens" class="on"><svg[^>]*>.*?</svg>Tokeni</a>')
        self.assertIn('id=q name=q', out)

    def test_every_page_is_at_most_two_taps_away(self):
        # 8.12. (IZBORNIK): "Sve stranice" (/mapa) is gone; every page of the menu is a menu item, a link in the row
        # of its item or (25.12.) in the overview behind "Izbornik", or a row on Račun (admins: its admin part). The one exception is /pojmovnik, kept as a
        # deep link: the glossary itself is on Vodič (two taps), which links the full page
        from ui import racun, vodic
        reach = html.side_menu("/pregled", "/pregled") + racun.page({})[1] + "".join(html.red(h) for h in html.PET) + html.sve_html()
        for _, items in html.SECTIONS:
            for p in items:
                if p["href"] == "/pojmovnik":
                    self.assertIn('href="/pojmovnik"', vodic.page({})[1])
                    self.assertIn('href="/vodic"', reach)
                    continue
                self.assertIn(f'href="{p["href"]}"', reach)

    def test_logos(self):
        for k in html.LOGOS:
            svg, name = html.logo(20, k)
            self.assertTrue(svg.startswith("<svg") and name)


class SearchTest(unittest.TestCase):
    def setUp(self):
        search._CACHE.clear()
        self.d = tempfile.mkdtemp()
        self.old = search.data.HYPE_DB
        search.data.HYPE_DB = os.path.join(self.d, "hype.db")
        con = sqlite3.connect(search.data.HYPE_DB)
        con.execute("CREATE TABLE hype_signals (ts INTEGER, token TEXT, symbol TEXT, name TEXT, pair TEXT, url TEXT, score REAL)")
        con.executemany("INSERT INTO hype_signals VALUES (?,?,?,?,?,?,?)",
                        [(1, "9xFart1111111111111111111111111111pump", "FARTCOIN", "Fartcoin", "", "", 1),
                         (2, "9xFart1111111111111111111111111111pump", "FARTCOIN", "Fartcoin", "", "", 1),
                         (3, "7yOther111111111111111111111111111pump", "FARTDOG", "Fart Dog", "", "", 1)])
        con.commit()
        con.close()

    def tearDown(self):
        search.data.HYPE_DB = self.old

    def test_pages_without_diacritics(self):
        self.assertEqual(search.pages("najveci")[0]["href"], "/tokens")
        for q in ("dugorocni", "bnb"):                                       # 28.12.: no way to a list of small tokens
            self.assertFalse([p for p in search.pages(q) if p["href"] in ("/dugorocno", "/bnb", "/bnb/tokeni")], q)
        self.assertEqual(search.pages("novcanici")[0]["href"], "/wallets")   # 19.11.: Natjecanje is gone
        # 9.12.: the shared search results leave out the admin groups (Potrošnja is under Sustav)
        self.assertNotIn("/usage", [p["href"] for p in search.pages("potrosnja")])

    def test_tokens_by_name_exact_first(self):
        r = search.search("fartcoin")
        self.assertEqual(r["tokens"][0]["sym"], "FARTCOIN")
        self.assertEqual(len({t["mint"] for t in r["tokens"]}), len(r["tokens"]))
        json.loads(search.api("fart"))

    def test_address(self):
        r = search.search("9xFart1111111111111111111111111111pump")
        self.assertTrue(r["addr"])
        self.assertEqual(r["tokens"][0]["sym"], "FARTCOIN")
        _, body = search.page({"q": "1111111111111111111111111111111A"})
        self.assertIn("/wallet/", body)


if __name__ == "__main__":
    unittest.main()
