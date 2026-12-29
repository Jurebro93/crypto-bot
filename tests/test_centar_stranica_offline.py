"""OBAVIJESTI, the pages (25.12.2026.): the bell, /obavijesti, its four forms and Početna in the phone bar, over HTTP and per
role (Ana: basic, Marko: admin, Jure: owner). Offline: temporary databases, a local server on a free port."""
import json
import os
import re
import sqlite3
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_upozorenja_stranica_offline as UST  # noqa: E402
from ui import asistent, centar as UI, html as H, i18n  # noqa: E402
from upozorenja import centar as C, store as S  # noqa: E402

SVI = ("Ana", "Marko", "Jure")


def redak(con, i, ts, kat="veliki", vrsta="kit", user="", istek=None, href="/macro-situation#kitovi", hr=None):
    con.execute("INSERT INTO upoz_vijest (id, ts, kat, vrsta, user, kljuc, hr, en, href, istek, data) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (i, int(ts), kat, vrsta, user, f"kit:0123456789:{i}", hr or f"Vijest {i}.", f"News {i}.", href,
                 int(ts + 9 * 86400) if istek is None else istek, '{"coin": "TAJNO"}'))


class Http(UST.Http):
    """The server and the three logins of the alerts' tests; its own tests are not run again here."""

    def setUp(self):
        super().setUp()
        os.environ.pop("OBAVIJESTI_CENTAR", None)
        C._BROJ.clear()
        self.db = sqlite3.connect(self.lstore.DB)
        self.addCleanup(self.db.close)
        S.ensure(self.db)
        for t in ("vijest", "vidio", "procitano", "postavke"):
            self.db.execute(f"DELETE FROM upoz_{t}")
        now = time.time()
        for i in range(1, 4):
            redak(self.db, i, now - (4 - i) * 3600)
        redak(self.db, 4, now - 60, "influenceri", "poziv_moj", "Ana", href="/token/x", hr="Samo za <Anu>.")
        redak(self.db, 5, now, "moji", "nov", hr="Samo uz upozorenja.")
        redak(self.db, 6, now, istek=0, hr="Skriveno.")
        self.db.commit()

    def broj(self, name):
        code, _l, b = self.get("/obavijesti/broj", name)
        return code, json.loads(b)["n"] if b else None

    def stanje(self):
        return [self.db.execute(f"SELECT * FROM upoz_{t} ORDER BY 1, 2").fetchall() for t in ("vidio", "procitano", "postavke")]

    test_1_off_answers_and_no_table = test_2_admin_mode_is_the_owner_only = None
    test_3_everyone_mode_forms_and_token = test_4_neighbouring_addresses_still_resolve = None

    def test_the_page_and_the_count_are_per_user_and_a_get_writes_nothing(self):
        self.assertEqual([self.broj(u) for u in SVI], [(200, 4), (200, 3), (200, 3)])
        for u in SVI:
            code, _l, b = self.get("/obavijesti", u)
            self.assertEqual(code, 200)
            self.assertEqual(b.count('class="obv-r'), 4 if u == "Ana" else 3, u)
            self.assertEqual("Samo za &lt;Anu&gt;." in b, u == "Ana")
            for x in ("Skriveno", "TAJNO", "0123456789", "Samo uz upozorenja", "Moji tokeni"):
                self.assertNotIn(x, b)
            self.assertIn('<meta name=novo', b)
        self.assertEqual(self.stanje(), [[], [], []])
        self.assertEqual(self.get("/obavijesti")[0], 401)
        self.assertEqual(self.get("/obavijesti/broj")[0], 401)
        self.assertEqual(self.get("/obavijesti?k=veliki", "Ana")[2].count('class="obv-r'), 3)
        for q in ("?k=nema", "?prije=x", "?prije=" + "9" * 40, "?prije=²"):
            self.assertEqual(self.get("/obavijesti" + UST.urllib.parse.quote(q, safe="?=&"), "Ana")[2].count('class="obv-r'), 4, q)

    def test_with_the_alerts_on_the_wallet_list_shows(self):
        os.environ["UPOZORENJA"] = "1"
        self.assertEqual(self.broj("Marko"), (200, 4))
        b = self.get("/obavijesti", "Marko")[2]
        self.assertIn("Samo uz upozorenja", b)
        self.assertIn("Moji tokeni i novčanici", b)
        self.assertIn('href="/upozorenja"', b)

    def test_the_forms(self):
        for p in UI.POSTS:
            self.assertEqual(self.post(p, "Ana", {"i": 4, "k": "novo"}, token=False)[0], 403)
            self.assertEqual(self.post(p, "Ana", {"i": 4, "k": "novo"}, origin=False)[0], 403)
        self.assertEqual(self.stanje(), [[], [], []])
        self.assertEqual(self.post("/obavijesti/nema", "Ana", {"i": 4})[0], 404)
        self.assertEqual(self.post(UI.POSTS[0], "Ana", {"i": "4"})[0], 200)
        self.assertEqual((self.broj("Ana"), self.broj("Marko")), ((200, 0), (200, 3)))
        self.assertEqual(self.get("/obavijesti", "Ana")[2].count('class="obv-r nov"'), 4)
        self.assertEqual(self.post(UI.POSTS[1], "Ana", {"i": "3"})[0], 200)
        self.assertEqual(self.get("/obavijesti", "Ana")[2].count('class="obv-r nov"'), 3)
        self.assertEqual(self.post(UI.POSTS[2], "Ana", {"i": "4"}, ajax=False)[:2], (303, "/obavijesti"))
        self.assertEqual(self.get("/obavijesti", "Ana")[2].count('class="obv-r nov"'), 0)
        self.assertEqual(self.get("/obavijesti", "Marko")[2].count('class="obv-r nov"'), 3)
        self.assertEqual(self.post(UI.POSTS[3], "Marko", {"k": "veliki", "u": "0"}, ajax=False)[:2],
                         (303, "/obavijesti?p=1#postavke"))
        self.assertEqual(self.broj("Marko"), (200, 0))
        b = self.get("/obavijesti", "Marko")[2]
        self.assertEqual(b.count('class="obv-r'), 0)
        self.assertIn("<span class=obv-x data-k=veliki> (isključeno)</span>", b)      # in words, not only in grey
        self.assertIn("<span class=obv-x data-k=trziste hidden> (isključeno)</span>", b)
        self.post(UI.POSTS[3], "Marko", {"k": "veliki", "u": "1"})
        self.assertEqual(self.broj("Marko"), (200, 3))
        for i in ("", "x", "-1", "9" * 30):
            self.assertEqual(self.post(UI.POSTS[0], "Ana", {"i": i})[0], 503, i)

    def test_a_quiet_influencer_chip_says_what_it_waits_for(self):
        self.assertIn("Zadnjih dana toga nije bilo", self.get("/obavijesti?k=influenceri", "Marko")[2])
        self.assertNotIn("Zadnjih dana toga nije bilo", self.get("/obavijesti?k=influenceri", "Ana")[2])
        self.assertNotIn("Zadnjih dana toga nije bilo", self.get("/obavijesti", "Marko")[2])
        self.assertIn("There was none in the last days", self.get("/obavijesti?k=influenceri", "Marko", lang="en")[2])

    def test_the_switch(self):
        os.environ["OBAVIJESTI_CENTAR"] = "admin"
        self.assertEqual([self.broj(u)[0] for u in SVI], [404, 404, 200])
        self.assertEqual(self.get("/obavijesti", "Marko")[:2], (302, "/racun"))
        self.assertEqual(self.post(UI.POSTS[0], "Ana", {"i": "4"})[0], 404)
        os.environ["OBAVIJESTI_CENTAR"] = "off"
        self.assertEqual([self.broj(u)[0] for u in SVI], [404] * 3)
        self.assertEqual(self.get("/obavijesti", "Jure")[:2], (302, "/racun"))
        self.assertNotIn("class=zv", H.page("t", "x", "/novo"))

    @mock.patch("ui.ekran.nacin", return_value="nitko")      # 28.12.: the menu's words below are those of today's look, whoever sees the new one (ui/ekran.json)
    def test_english_needs_no_translation(self, _nacin):
        with mock.patch.object(i18n, "_queue", side_effect=UST.boom):
            b = self.get("/obavijesti", "Ana", lang="en")[2]
        t = UST.text(b[b.index('<div class="ms-page obv"'):b.index("</main>")])
        self.assertIn("News 3.", t)
        self.assertIn("Mark all as read", t)
        self.assertNotRegex(t, "[čćžšđČĆŽŠĐ]")
        # 25.12.: a row saved with the public address leads to the same part inside the app, in both languages
        for x in (b, self.get("/obavijesti", "Ana")[2]):
            self.assertIn('href="/trziste?v=makro#kitovi"', x)
            self.assertNotIn("/macro-situation", x)
            self.assertNotIn("/makro-situacija", x)
        self.assertIn(">Home</a>", b)
        self.assertIn("<title>Notifications · ", b)


class Dijelovi(unittest.TestCase):
    def test_home_is_the_first_of_six_for_every_role(self):
        for path, on in (("/pregled", "/pregled"), ("/tokens", "/tokens"), ("/obavijesti", "/racun")):
            b = H.bottom_bar(path)
            self.assertEqual(re.findall(r'href="([^"]+)"', b), ["/pregled", "/tokens", "/kol", "/wallets", "/trziste", "/racun"])
            self.assertIn(f'<a href="{on}" class="on"', b)
            self.assertEqual(b.count('class="on'), 1)
        self.assertRegex(H.bottom_bar("/novo"), r'<a href="/pregled" class=""><span class="bi">.*?</span>Početna</a>')

    def test_the_bell_is_hidden_in_the_page_and_its_script_has_no_words_to_translate(self):
        p = H.page("t", "x", "/novo")
        self.assertRegex(p, r'<a class=zv [^>]*hidden>')
        self.assertNotIn("'", H.ZV_JS)
        self.assertNotIn("setInterval", H.ZV_JS)

    def test_the_count_is_not_a_visit_and_the_assistant_may_only_read(self):
        from league import posjeti
        self.assertFalse(posjeti.counts("/obavijesti/broj"))
        self.assertTrue(posjeti.counts("/obavijesti"))
        self.assertTrue(asistent.get_ok("/obavijesti"))
        self.assertFalse(any(asistent.post_ok(p) for p in UI.POSTS))

    def test_times(self):
        self.assertEqual([UI._prije(s, "hr") for s in (5, 60, 7200, 200_000)], ["upravo sada", "prije 1 min", "prije 2 h", "prije 2 d"])
        zg = lambda s: C.dt.datetime.fromisoformat(s).replace(tzinfo=C.TZ).timestamp()  # noqa: E731
        now = zg("2026-12-26T00:10:00")
        self.assertEqual([UI._dan(zg(x), now, "hr") for x in ("2026-12-26T00:01:00", "2026-12-25T23:59:00", "2026-12-24T12:00:00")],
                         ["Danas", "Jučer", "24. prosinca"])


if __name__ == "__main__":
    unittest.main()
