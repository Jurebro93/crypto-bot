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



def R(mint, sym, lo, hi, px, od=NOW - 6 * D, t=NOW, **kw):
    """A live range row with the price px, computed at t - 600 with a price of t - 300."""
    kw = {"izracun_ts": t - 600, "cijena_ts": t - 300, **kw}
    return RSP.live(mint, sym, lo, hi, (px - lo) / (hi - lo), od=od, cijena=px, **kw)


class Ranges(RSP.Base):
    """upozorenja/raspon.tick_raspon on the fixtures of the range pages."""

    def setUp(self):
        super().setUp()
        from upozorenja import raspon as UR
        self.UR = UR
        self.con = lstore.connect(lstore.DB)
        self.logs = []
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012, zavrseno=3, dolje=1, gore=1, izblijedio=1)])

    def tearDown(self):
        self.con.close()
        super().tearDown()

    def set(self, rows):
        self.rebuild(rows, [])

    def tick(self, now=NOW):
        n = self.UR.tick_raspon(self.con, now, log=lambda *a, **k: self.logs.append(a[0]))
        self.con.commit()
        return n

    def events(self):
        return [tuple(r) for r in self.con.execute("SELECT mint, vrsta, strana, ts FROM upoz_raspon ORDER BY id")]

    def test_first_pass_is_silent_then_a_first_range_is_new(self):
        self.assertEqual(self.tick(), 0)
        self.assertEqual(self.events(), [])
        self.assertEqual([tuple(r) for r in self.con.execute("SELECT mint, unutra, od_ts FROM upoz_stanje")],
                         [(A, 1, NOW - 6 * D)])
        self.assertIn("prvi prolaz", self.logs[0])
        self.assertEqual(self.tick(NOW + 300), 0)                             # nothing changed: nothing said
        # a token that gets its FIRST range after the switch went on is an event (not skipped like the first pass)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012), R(P, "PENG", 0.025, 0.033, 0.03, od=NOW)])
        self.assertEqual(self.tick(NOW + 600), 1)
        self.assertEqual(self.events(), [(P, "novi", None, NOW + 600)])
        self.assertEqual(self.tick(NOW + 900), 0)                             # the same pass again: still one
        self.assertEqual(len(self.events()), 1)

    def test_a_new_od_ts_is_one_event(self):
        self.tick()
        self.set([R(A, "MIDA", 0.011, 0.015, 0.012, od=NOW - H)])
        self.assertEqual(self.tick(NOW + 300), 1)
        self.assertEqual(self.tick(NOW + 600), 0)
        self.assertEqual(self.events(), [(A, "novi", None, NOW + 300)])
        r = self.con.execute("SELECT lo, hi, od_ts, cijena FROM upoz_raspon").fetchone()
        self.assertEqual(tuple(r), (0.011, 0.015, NOW - H, 0.012))
        # another new range inside 6 hours: remembered, no second alert of the same kind; after 6 hours it is one
        self.set([R(A, "MIDA", 0.012, 0.016, 0.013, od=NOW)])
        self.assertEqual(self.tick(NOW + H), 0)
        self.set([R(A, "MIDA", 0.013, 0.017, 0.014, od=NOW + 7 * H, t=NOW + 8 * H)])
        self.assertEqual(self.tick(NOW + 8 * H), 1)
        self.assertEqual([e[3] for e in self.events()], [NOW + 300, NOW + 8 * H])

    def test_below_then_inside_is_a_return_from_below(self):
        self.tick()
        self.set([R(A, "MIDA", 0.010, 0.014, 0.0095)])                        # clearly under the low
        self.assertEqual(self.tick(NOW + 300), 0)
        self.assertEqual(self.con.execute("SELECT unutra FROM upoz_stanje").fetchone()[0], 0)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.0099)])                        # under the low still, inside the margin
        self.assertEqual(self.tick(NOW + 600), 0)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.0105)])
        self.assertEqual(self.tick(NOW + 900), 1)
        self.assertEqual(self.events(), [(A, "povratak", "ispod", NOW + 900)])
        self.assertEqual(self.tick(NOW + 1200), 0)

    def test_above_then_inside_is_a_return_from_above(self):
        self.tick()
        self.set([R(A, "MIDA", 0.010, 0.014, 0.0145)])
        self.tick(NOW + 300)
        self.assertEqual(self.con.execute("SELECT unutra FROM upoz_stanje").fetchone()[0], -1)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.0139)])
        self.assertEqual(self.tick(NOW + 600), 1)
        self.assertEqual(self.events(), [(A, "povratak", "iznad", NOW + 600)])

    def test_a_price_on_the_edge_makes_no_event(self):
        self.tick()
        for i, px in enumerate((0.00999, 0.01001, 0.00996, 0.01002, 0.00992, 0.0101), 1):   # around the low, inside the margin
            self.set([R(A, "MIDA", 0.010, 0.014, px)])
            self.assertEqual(self.tick(NOW + 300 * i), 0, px)
        self.assertEqual(self.events(), [])
        # two real returns inside 6 hours: one alert
        for i, px in enumerate((0.009, 0.011, 0.009, 0.011), 10):
            self.set([R(A, "MIDA", 0.010, 0.014, px)])
            self.tick(NOW + 300 * i)
        self.assertEqual(self.events(), [(A, "povratak", "ispod", NOW + 3300)])

    def test_a_stale_row_makes_no_event_and_changes_nothing(self):
        self.tick()
        before = [tuple(r) for r in self.con.execute("SELECT * FROM upoz_stanje")]
        for kw in ({"cijena_ts": NOW - 7 * H}, {"izracun_ts": NOW - 7 * H}, {"cijena_ts": None}):
            self.set([R(A, "MIDA", 0.011, 0.015, 0.009, od=NOW - H, **kw)])   # a new range AND outside: would be an event
            self.assertEqual(self.tick(NOW + 300), 0, kw)
            self.assertEqual([tuple(r) for r in self.con.execute("SELECT * FROM upoz_stanje")], before, kw)
        self.assertEqual(self.events(), [])

    def test_counts_are_stored_as_they_were(self):
        self.tick()
        self.set([R(A, "MIDA", 0.011, 0.015, 0.012, od=NOW - H, zavrseno=3, dolje=1, gore=1, izblijedio=1)])
        self.tick(NOW + 300)
        want = (3, 1, 1, 1, 40, 14, 0.012, NOW - 300)
        q = "SELECT tok_n, tok_dolje, tok_gore, tok_izblijedio, svi_n, svi_dolje, cijena, cijena_ts FROM upoz_raspon"
        self.assertEqual(tuple(self.con.execute(q).fetchone()), want)
        self.set([R(A, "MIDA", 0.011, 0.015, 0.013, od=NOW - H, zavrseno=9, dolje=7, gore=1, izblijedio=1)])
        self.tick(NOW + 600)
        self.assertEqual([tuple(r) for r in self.con.execute(q)], [want])       # the old row is not rewritten

    def test_zonewatch_knob_changes_nothing(self):
        import inspect
        src = inspect.getsource(self.UR)
        self.assertNotIn("zonewatch", src)
        self.assertNotIn("environ", src)

        def run(env):
            US.ensure(self.con)
            for t in ("upoz_raspon", "upoz_stanje", "upoz_kv"):
                self.con.execute(f"DELETE FROM {t}")       # the test's own temporary database
            self.con.commit()
            with mock.patch.dict(os.environ, env):
                self.set([R(A, "MIDA", 0.010, 0.014, 0.012)])
                self.tick()
                for i, px in enumerate((0.0097, 0.0101, 0.0145, 0.0139), 1):
                    self.set([R(A, "MIDA", 0.010, 0.014, px, t=NOW + 7 * H * i)])
                    self.tick(NOW + 7 * H * i)
            return self.events()
        self.assertEqual(run({}), run({"ZONEWATCH_HYST": "0.5"}))
        self.assertEqual(len(self.events()), 2)

    def test_without_the_range_database(self):
        os.remove(self.rdb)
        self.assertEqual(self.tick(), 0)
        self.assertEqual(tables(lstore.DB), [])


class Stop(BaseException):
    pass


class Loop(unittest.TestCase):
    """league/auto.loop with every block stubbed: the alerts block is last and never stops a pass."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.old = lstore.DB
        lstore.DB = os.path.join(self.d, "league.db")
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0

    def tearDown(self):
        lstore.DB = self.old

    def run_loop(self, passes, **extra):
        from league import auto
        seen = {"copy": 0, "kopija": 0, "sell": 0, "snap": 0, "closed": 0}

        def count(k, ret):
            def f(*a, **kw):
                seen[k] += 1
                return ret
            return f

        def nap(_every):
            seen["closed"] += 1
            if seen["closed"] >= passes:
                raise Stop()
        names = ["fast.paper.run_once", "konsenzus.live.run_once", "insajderi.live.run_once", "insajderi.pp_live.run_once",
                 "ui.autopilot.maybe_sync", "league.simianx_feed.run_once", "league.dca.run_once",
                 "rangedca.trade.run_once", "momentum.trade.run_once", "proposals.paper.run_once",
                 "league.rekt.maybe_check"]
        ps = [mock.patch(n, return_value=[]) for n in names]
        ps += [mock.patch("league.copy.run_once", count("copy", [])),
               mock.patch("wallets.kopija_demo.run_once", count("kopija", [])),
               mock.patch("league.auto.run_once", count("sell", [])),
               mock.patch("league.history.maybe_snapshot", count("snap", 0)),
               mock.patch("league.mjera.tick", return_value=None),
               mock.patch("trade.capgate.start_line"), mock.patch("trade.capgate.day_tick"),
               mock.patch("league.auto._nap", nap)]
        ps += [mock.patch(k, v) for k, v in extra.items()]
        import contextlib
        with contextlib.ExitStack() as st:
            for p in ps:
                st.enter_context(p)
            with self.assertRaises(Stop):
                auto.loop(lambda *a, **k: {})
        return seen

    def test_block_is_the_last_one_before_close(self):
        import inspect
        from league import auto
        src = inspect.getsource(auto.loop)
        a, b, c = src.index("history.maybe_snapshot(con, market)"), src.index("_upz_tick(con)"), src.index("con.close()")
        self.assertTrue(a < b < c)
        for name in ("kopija_demo.run_once", "run_once(con, market)", "dca.run_once", "copy.run_once"):
            self.assertLess(src.index(name), b, name)

    def test_loop_goes_on_when_tick_raises(self):
        with Mode("1"):
            seen = self.run_loop(3, **{"upozorenja.tick": mock.Mock(side_effect=RuntimeError("pad"))})
        self.assertEqual(seen, {"copy": 3, "kopija": 3, "sell": 3, "snap": 3, "closed": 3})

    def test_off_is_one_read_and_no_table(self):
        with Mode(None):
            seen = self.run_loop(2)
        self.assertEqual(seen["snap"], 2)
        self.assertEqual(tables(lstore.DB), [])

    def test_a_slow_step_is_cut_by_the_budget(self):
        def slow(con, now, rok=None, log=print):
            con.execute("INSERT INTO upoz_kv (k, v) VALUES ('pola', '1')")      # half-written work of the cut step
            con.execute("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 4000000000) "
                        "SELECT COUNT(*) FROM c").fetchone()
        t0 = time.monotonic()
        with Mode("1"), mock.patch.object(upozorenja, "BUDZET_S", 0.3), \
                mock.patch("upozorenja.raspon.tick_raspon", slow):
            seen = self.run_loop(2)
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertEqual(seen, {"copy": 2, "kopija": 2, "sell": 2, "snap": 2, "closed": 2})
        con = sqlite3.connect(lstore.DB)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM upoz_kv").fetchone()[0], 0)   # rolled back, nothing half-written
        con.close()

    def test_tick_never_commits_an_open_transaction_of_another_block(self):
        con = lstore.connect(lstore.DB)
        con.execute("CREATE TABLE t (x)")
        con.commit()
        con.execute("INSERT INTO t VALUES (1)")
        self.assertTrue(con.in_transaction)
        with Mode("1"):
            self.assertIsNone(upozorenja.tick(con, NOW))
        self.assertTrue(con.in_transaction)
        con.rollback()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM t").fetchone()[0], 0)
        con.close()
        self.assertEqual(tables(lstore.DB), [])

    def test_gates(self):
        calls = []
        with Mode("1"), mock.patch("upozorenja.raspon.tick_raspon", lambda con, now, rok=None: calls.append(now) or 0), \
                mock.patch("upozorenja.time.monotonic", side_effect=lambda: clock[0]):
            con = lstore.connect(lstore.DB)
            for t in (1000.0, 1100.0, 1299.0, 1301.0, 1400.0, 1602.0):
                clock = [t]
                upozorenja.tick(con, int(t))
            con.close()
        self.assertEqual(calls, [1000, 1301, 1602])                            # at most once in 5 minutes


if __name__ == "__main__":
    unittest.main()
