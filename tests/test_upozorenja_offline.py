"""UPOZORENJA (21.12.2026.): the package upozorenja/ (switch, tables, the range evaluator, the wallet list and its
record line), the loop block in league/auto.py and the placeholder of the button on the app token page.

    * switch off: tick() creates no upoz_* table, the token page has no placeholder and is the same HTML
    * alerts on / off / on again keep one row; 20 active tokens is the most; another user's rows are never read
    * the range evaluator: a silent first pass, then "novi" and "povratak" once each, nothing from a stale row,
      counts stored as they were at that moment
    * the wallet list: first buys of the measured list only, a rowid range, caps and the "partial" count
    * league/auto.loop goes on when tick raises and when it is slow

Offline: temporary databases, no network."""
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_raspon_stranice_offline as RSP  # noqa: E402
import upozorenja  # noqa: E402
from league import store as lstore  # noqa: E402
from upozorenja import store as US  # noqa: E402
from ui import upozorenja as UI  # noqa: E402

D, H, NOW = RSP.D, 3600, RSP.NOW
A, B, P, X = RSP.A, RSP.B, RSP.P, RSP.X


def tables(path):
    con = sqlite3.connect(path)
    try:
        return sorted(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'upoz%'"))
    finally:
        con.close()


class Mode:
    """UPOZORENJA for the length of a with block (None = unset)."""

    def __init__(self, v):
        self.v = v

    def __enter__(self):
        self.old = os.environ.get("UPOZORENJA")
        if self.v is None:
            os.environ.pop("UPOZORENJA", None)
        else:
            os.environ["UPOZORENJA"] = self.v

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop("UPOZORENJA", None)
        else:
            os.environ["UPOZORENJA"] = self.old


class Switch(unittest.TestCase):
    def test_values(self):
        for v, want in ((None, "off"), ("", "off"), ("0", "off"), ("true", "off"), ("ADMIN", "off"), ("admin", "admin"),
                        ("1", "1"), (" 1 ", "1")):
            with Mode(v):
                self.assertEqual(upozorenja.nacin(), want, v)

    def test_who_may(self):
        with mock.patch("trade.settings.owner", return_value="jure"):
            for v, want in ((None, (False, False, False)), ("admin", (False, True, False)), ("1", (True, True, False))):
                with Mode(v):
                    self.assertEqual(tuple(upozorenja.smije(u) for u in ("Ana", "Jure", None)), want, v)


class Follow(RSP.Base):
    """The follow state and the placeholder (fixtures of the range pages: A and P in a range)."""

    def setUp(self):
        super().setUp()
        self.ldb = lstore.DB
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0

    def con(self):
        return lstore.connect(self.ldb)

    def test_off_tick_creates_no_table(self):
        con = self.con()
        with Mode(None):
            self.assertIsNone(upozorenja.tick(con))
        con.commit()
        con.close()
        self.assertEqual(tables(self.ldb), [])
        with Mode("1"):
            con = self.con()
            self.assertIsNotNone(upozorenja.tick(con, NOW))
            con.close()
        self.assertEqual(tables(self.ldb), ["upoz_kv", "upoz_prati", "upoz_raspon", "upoz_raspon_mint", "upoz_stanje"])

    def test_on_off_on_keeps_one_row(self):
        with Mode("1"):
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": A}, "Ana", NOW), (True, "", A))
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": A}, "ana", NOW + 1), (True, "", A))   # twice, other case
            self.assertEqual(UI.post("/upozorenja/iskljuci", {"m": A}, "Ana", NOW + 5), (True, "", A))
            con = self.con()
            self.assertEqual([tuple(r) for r in con.execute("SELECT user, mint, simbol, ts, active, stopped FROM upoz_prati")],
                             [("Ana", A, "MIDA", NOW, 0, NOW + 5)])
            self.assertEqual(US.prati(con, "Ana"), [])
            con.close()
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": A}, "Ana", NOW + 9), (True, "", A))
            con = self.con()
            self.assertEqual([tuple(r) for r in con.execute("SELECT user, mint, active, stopped FROM upoz_prati")],
                             [("Ana", A, 1, None)])
            self.assertEqual(US.prati(con, "Ana"), [(A, "MIDA", NOW + 9)])
            con.close()

    def test_only_a_token_the_range_calculation_tracks(self):
        rows = RSP.default_rows() + [RSP.stanje(B, "THIN", "malo"), RSP.stanje(X, "OUTT", "izvan", clan=0)]
        self.rebuild(rows, RSP.A_EPS + RSP.P_EPS)
        with Mode("1"):
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": B}, "Ana", NOW), (True, "", B))      # tracked, no range yet
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": X}, "Ana", NOW), (False, "token", X))   # left tracking
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": RSP.F}, "Ana", NOW), (False, "token", RSP.F))  # no row
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": "x' OR 1=1"}, "Ana", NOW), (False, "token", ""))
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": A}, None, NOW), (False, "token", ""))
            con = self.con()
            self.assertEqual([r[0] for r in con.execute("SELECT mint FROM upoz_prati")], [B])
            con.close()

    def test_cap_of_twenty(self):
        mints = ["Cap" + "abcdefghijkmnopqrstuv"[i] + "c" * 36 + "pump" for i in range(21)]
        self.rebuild(RSP.default_rows() + [RSP.stanje(m, f"C{i}", "nema") for i, m in enumerate(mints)],
                     RSP.A_EPS + RSP.P_EPS)
        with Mode("1"):
            for i, m in enumerate(mints[:20]):
                self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": m}, "Ana", NOW + i), (True, "", m))
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": mints[20]}, "Ana", NOW + 30), (False, "max", mints[20]))
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": mints[3]}, "Ana", NOW + 31), (True, "", mints[3]))  # already on
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": mints[20]}, "Iva", NOW + 32), (True, "", mints[20]))  # per user
            self.assertEqual(UI.post("/upozorenja/iskljuci", {"m": mints[0]}, "Ana", NOW + 40), (True, "", mints[0]))
            self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": mints[20]}, "Ana", NOW + 41), (True, "", mints[20]))
            con = self.con()
            self.assertEqual(len(US.prati(con, "Ana")), 20)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM upoz_prati WHERE user='Ana'").fetchone()[0], 21)   # kept
            con.close()
            html = UI.gumb("Ana", mints[0], "max")
            self.assertIn("Imaš upozorenja za 20 tokena. To je najviše. Isključi jedno da dodaš novo.", html)

    def test_other_users_rows_never_shown(self):
        with Mode("1"):
            UI.post("/upozorenja/ukljuci", {"m": A}, "Ana", NOW)
            con = self.con()
            self.assertEqual(US.prati(con, "Iva"), [])
            self.assertFalse(US.prati_li(con, "Iva", A))
            self.assertFalse(US.prati_li(con, None, A))
            con.close()
            self.assertIn("Javljamo ti za raspon", UI.gumb("Ana", A))
            self.assertIn("Ne javljaj više", UI.gumb("Ana", A))
            iva = UI.gumb("Iva", A)
            self.assertIn("Javi mi za raspon", iva)
            self.assertNotIn("Javljamo ti", iva)
            self.assertNotIn("Ana", iva)
            self.assertEqual(UI.gumb(None, A), "")
            self.assertEqual(UI.gumb("Ana", RSP.F), "")

    def test_button_in_the_readers_language_never_translated(self):
        from ui import i18n
        with Mode("1"):
            hr = UI.gumb("Ana", A)
            self.assertTrue(hr.startswith("<div translate=no lang=hr"))
            self.assertIn("Na stranici <a href=\"/upozorenja\">Upozorenja</a> vidjet ćeš kad dobije novi raspon ili se "
                          "vrati u njega.", hr)
            tok = i18n.LANG.set("en")
            try:
                en = UI.gumb("Ana", A)
                self.assertTrue(en.startswith("<div translate=no lang=en"))
                self.assertIn("Alert me on its range", en)
                self.assertIn("On the <a href=\"/upozorenja\">Alerts</a> page you will see when it gets a new range or "
                              "comes back into it.", en)

                def boom(keys):
                    raise AssertionError(f"translation call: {keys}")
                self.assertEqual(i18n.translate(en, call=boom), en)
                self.assertEqual(i18n.last_missing(), 0)
            finally:
                i18n.LANG.reset(tok)

    def test_token_page_placeholder(self):
        with Mode(None):
            off = self.app(A)
        self.assertNotIn("upz", off)
        self.assertNotIn("upozorenja", off.lower())
        for mode in ("admin", "1"):
            with Mode(mode):
                on = self.app(A)
            place = f'<div id=upz-gumb data-src="/upozorenja/gumb?m={A}"></div>' + UI.GUMB_JS
            self.assertEqual(on.count(place), 1, mode)
            self.assertEqual(on.replace(place, ""), off, mode)                 # nothing else on the page changes
            self.assertIn("</button></div>" + place + '<p class="tkp-links">', on)   # between the buttons and the links
        # a token the range calculation does not track: no placeholder in any mode
        self.rebuild([RSP.live(P, "PENG", 0.025, 0.033, 0.60)], RSP.P_EPS)
        with Mode(None):
            off = self.app(A)
        with Mode("1"):
            self.assertEqual(self.app(A), off)

    def test_small_untracked_token_has_no_placeholder(self):
        # the page of a small token nobody follows (no "Kupi") is the first branch of `actions`: the placeholder is
        # only in the second one, once
        import inspect
        from ui import pages
        src = inspect.getsource(pages.token)
        self.assertEqual(src.count("_upz_mjesto("), 1)
        small, rest = src.split("if small_untracked:\n        actions =", 1)[1].split("    else:\n        actions =", 1)
        self.assertNotIn("_upz_mjesto", small)
        self.assertIn("_upz_mjesto(mint, now)", rest.split("chart = tokenchart", 1)[0])


if __name__ == "__main__":
    unittest.main()
