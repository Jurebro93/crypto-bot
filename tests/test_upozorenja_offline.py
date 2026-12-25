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
    """UPOZORENJA for the length of a with block (None = unset). The notification centre, which shares the tick, is off:
    tests/test_centar_offline.py is about it."""

    def __init__(self, v):
        self.v = v

    def __enter__(self):
        self.old = os.environ.get("UPOZORENJA")
        self.centar = mock.patch.dict(os.environ, {"OBAVIJESTI_CENTAR": "off"})
        self.centar.start()
        if self.v is None:
            os.environ.pop("UPOZORENJA", None)
        else:
            os.environ["UPOZORENJA"] = self.v

    def __exit__(self, *a):
        self.centar.stop()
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
        self.assertEqual(tables(self.ldb), ["upoz_kv", "upoz_likv", "upoz_postavke", "upoz_prati", "upoz_procitano", "upoz_raspon",
                                             "upoz_raspon_mint", "upoz_stanje", "upoz_vidio", "upoz_vijest", "upoz_vijest_dan",
                                             "upoz_vijest_vidljivo", "upoz_vijest_vrsta"])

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
            self.assertIn("Javljamo ti za ovaj token", UI.gumb("Ana", A))
            self.assertIn("Ne javljaj više", UI.gumb("Ana", A))
            iva = UI.gumb("Iva", A)
            self.assertIn("Javi mi za ovaj token", iva)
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
                          "vrati u njega i kad mu likvidnost naglo padne.", hr)
            tok = i18n.LANG.set("en")
            try:
                en = UI.gumb("Ana", A)
                self.assertTrue(en.startswith("<div translate=no lang=en"))
                self.assertIn("Alert me on this token", en)
                self.assertIn("On the <a href=\"/upozorenja\">Alerts</a> page you will see when it gets a new range or "
                              "comes back into it and when its liquidity suddenly falls.", en)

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
        # (23.12.: and in the first one for a token that looks staged: its holder keeps the liquidity warning)
        self.assertEqual(src.count("_upz_mjesto("), 2)
        small, rest = src.split("if small_untracked or nezdrav:\n        actions =", 1)[1].split("    else:\n        actions =", 1)
        self.assertIn('_upz_mjesto(mint, now) if nezdrav else ""', small)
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

    def test_a_second_new_range_inside_six_hours_is_held_not_lost(self):
        self.tick()
        self.set([R(A, "MIDA", 0.011, 0.015, 0.012, od=NOW - H)])
        self.assertEqual(self.tick(NOW + 300), 1)
        two = lambda t: [R(A, "MIDA", 0.020, 0.028, 0.024, od=NOW + H, t=t)]   # noqa: E731
        self.set(two(NOW + 2 * H))
        self.assertEqual(self.tick(NOW + 2 * H), 0)                           # inside the 6 hours: no alert yet ...
        self.assertEqual(self.con.execute("SELECT od_ts FROM upoz_stanje").fetchone()[0], NOW - H)   # ... and not forgotten
        self.set(two(NOW + 7 * H))
        self.assertEqual(self.tick(NOW + 7 * H), 1)                           # the first pass after them writes it
        self.assertEqual(self.tick(NOW + 7 * H + 300), 0)
        rows = [tuple(r) for r in self.con.execute("SELECT vrsta, ts, lo, hi, od_ts FROM upoz_raspon ORDER BY id")]
        self.assertEqual(rows, [("novi", NOW + 300, 0.011, 0.015, NOW - H), ("novi", NOW + 7 * H, 0.020, 0.028, NOW + H)])

    def test_the_first_pass_does_not_take_a_position_from_a_stale_price(self):
        # the range job stood still before the switch went on: a three days old price far under the low
        self.set([R(A, "MIDA", 0.010, 0.014, 0.0075, izracun_ts=NOW - 3 * D, cijena_ts=NOW - 3 * D)])
        self.assertEqual(self.tick(), 0)
        self.assertEqual(self.con.execute("SELECT unutra FROM upoz_stanje").fetchone()[0], 1)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012, t=NOW + H)])              # the first fresh look: inside
        self.assertEqual(self.tick(NOW + H), 0)                               # not "was below and came back"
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

    def test_lock_wait_is_inside_the_budget_and_restored(self):
        con = lstore.connect(lstore.DB)
        seen = []
        with Mode("1"), mock.patch("upozorenja.raspon.tick_raspon",
                                   lambda c, now, rok=None: seen.append(c.execute("PRAGMA busy_timeout").fetchone()[0]) or 0):
            self.assertEqual(upozorenja.tick(con, NOW), {"raspon": 0, "likvidnost": 0, "ucinak": None})
            self.assertEqual(upozorenja.tick(con, NOW + 5), {})                # nothing due: nothing touched
        self.assertEqual(seen, [2000])
        self.assertEqual(con.execute("PRAGMA busy_timeout").fetchone()[0], 30000)
        con.close()

    def test_a_busy_database_is_waited_for_inside_the_budget(self):
        # league.db is in rollback-journal mode: the step must ask for the write lock first, so that it WAITS
        import io
        import threading
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0
        con = lstore.connect(lstore.DB)
        with Mode("1"):
            upozorenja.tick(con, NOW)                                          # tables exist from here on
            for k in upozorenja._ZADNJE:
                upozorenja._ZADNJE[k] = 0.0
            drugi = sqlite3.connect(lstore.DB, check_same_thread=False)
            drugi.execute("BEGIN IMMEDIATE")                                   # a form is writing
            threading.Timer(0.3, drugi.rollback).start()
            err = io.StringIO()
            t0 = time.monotonic()
            with mock.patch("upozorenja.raspon.tick_raspon",
                            lambda c, now, rok=None: c.execute("INSERT OR REPLACE INTO upoz_kv VALUES ('k', '1')") and 7), \
                    mock.patch("sys.stderr", err):
                out = upozorenja.tick(con, NOW)
            self.assertGreaterEqual(time.monotonic() - t0, 0.25)
            self.assertEqual((out or {}).get("raspon"), 7)                     # it waited and ran
            self.assertEqual(err.getvalue(), "")
            # held for longer than the budget: no line on stderr, nothing left open, again in a minute
            for k in upozorenja._ZADNJE:
                upozorenja._ZADNJE[k] = 0.0
            drugi.execute("BEGIN IMMEDIATE")
            err = io.StringIO()
            with mock.patch.object(upozorenja, "BUDZET_S", 0.2), mock.patch("sys.stderr", err), \
                    mock.patch("upozorenja.raspon.tick_raspon", side_effect=AssertionError("ran without the lock")):
                mono = time.monotonic()
                self.assertEqual(upozorenja.tick(con, NOW), {})
            drugi.rollback()
            drugi.close()
            self.assertEqual(err.getvalue(), "")
            self.assertFalse(con.in_transaction)
            due = upozorenja._ZADNJE["raspon"] + upozorenja.RASPON_S - mono
            self.assertTrue(upozorenja.PONOVI_S - 2 <= due <= upozorenja.PONOVI_S + 2, due)
        self.assertEqual(con.execute("PRAGMA busy_timeout").fetchone()[0], 30000)
        con.close()

    def test_a_step_the_budget_cut_waits_its_whole_period(self):
        def slow(con, now):
            con.execute("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 4000000000) "
                        "SELECT COUNT(*) FROM c").fetchone()
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0
        con = lstore.connect(lstore.DB)
        with Mode("1"), mock.patch.object(upozorenja, "BUDZET_S", 0.2), \
                mock.patch("upozorenja.raspon.tick_raspon", lambda c, now, rok=None: 0), \
                mock.patch("upozorenja.novcanici.ucinak", slow):
            mono = time.monotonic()
            self.assertIsNone(upozorenja.tick(con, NOW))                       # cut: the line on stderr stays
        due = upozorenja._ZADNJE["ucinak"] + upozorenja.UCINAK_S - mono
        self.assertGreater(due, upozorenja.UCINAK_S - 5)                       # not again in a minute
        # an error that is not the budget is still tried again after a minute
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0
        with Mode("1"), mock.patch("upozorenja.raspon.tick_raspon", lambda c, now, rok=None: 0), \
                mock.patch("upozorenja.novcanici.ucinak", side_effect=RuntimeError("pad")):
            mono = time.monotonic()
            self.assertIsNone(upozorenja.tick(con, NOW))
        due = upozorenja._ZADNJE["ucinak"] + upozorenja.UCINAK_S - mono
        self.assertTrue(upozorenja.PONOVI_S - 2 <= due <= upozorenja.PONOVI_S + 2, due)
        con.close()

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



W = ["7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAs" + c for c in "ABCDEFGH"]     # wallets of the list


def tok(i):
    return "Tok" + "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"[i] + "t" * 36 + "pump"


def sig(con, wallet, token, seen, source="kopija", symbol=None, mcap=None, status="open", ret=None, day=None,
        buy=None):
    con.execute("INSERT INTO signal_mjera (source, kind, gid, wallet, token, symbol, their_buy_ts, seen_ts, entry_mcap, "
                "status, ret_net_01, token_day) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (source, source, wallet, wallet, token, symbol, buy if buy is not None else seen - 20, seen, mcap,
                 status, ret, day))


class Wallets(unittest.TestCase):
    """upozorenja/novcanici: the list of first buys and the record line."""

    def setUp(self):
        from league import mjera
        from upozorenja import novcanici as UN
        self.UN = UN
        self.d = tempfile.mkdtemp()
        self.old = lstore.DB
        lstore.DB = os.path.join(self.d, "league.db")
        self.con = lstore.connect(lstore.DB)
        mjera.ensure(self.con)
        self.con.commit()
        UN._KES.clear()

    def tearDown(self):
        self.con.close()
        lstore.DB = self.old
        self.UN._KES.clear()

    def read(self, now=NOW):
        self.con.commit()
        self.UN._KES.clear()
        return self.UN.nedavne(now)

    def test_a_pair_is_shown_once_grouped_by_token_newest_first(self):
        sig(self.con, W[0], tok(0), NOW - 5 * H, symbol="AAA", mcap=3_000_000)
        sig(self.con, W[1], tok(0), NOW - 4 * H, mcap=3_500_000)
        sig(self.con, W[0], tok(0), NOW - 1 * H)                                # the same pair again inside the window
        sig(self.con, W[2], tok(1), NOW - 2 * H, symbol=None)
        d = self.read()
        self.assertEqual([t["token"] for t in d["tokeni"]], [tok(1), tok(0)])   # the newest first buy first
        t0 = d["tokeni"][1]
        self.assertEqual(t0["kupnje"], [(W[0], NOW - 5 * H - 20), (W[1], NOW - 4 * H - 20)])   # each wallet once, by time
        self.assertEqual((t0["simbol"], t0["mcap"]), ("AAA", 3_000_000))        # the market cap of the first buy we saw
        self.assertEqual((d["tokeni"][0]["simbol"], d["tokeni"][0]["mcap"]), (None, None))
        self.assertEqual((d["nije_prikazano"], d["djelomicno"]), (0, False))

    def test_an_earlier_row_of_the_pair_hides_it(self):
        sig(self.con, W[0], tok(0), NOW - 9 * D)                                # bought it before: not a first time
        sig(self.con, W[0], tok(0), NOW - H)
        sig(self.con, W[1], tok(0), NOW - 9 * D, source="bundle")               # another source's row is no earlier buy
        sig(self.con, W[1], tok(0), NOW - 2 * H)
        d = self.read()
        self.assertEqual([t["kupnje"] for t in d["tokeni"]], [[(W[1], NOW - 2 * H - 20)]])

    def test_other_sources_and_old_rows_are_never_shown(self):
        for src in ("prije_pumpe", "prije_pumpe_kandidat", "bundle", "insajderi2"):
            sig(self.con, W[0], tok(1), NOW - H, source=src)
        sig(self.con, W[1], tok(2), NOW - 49 * H)                               # older than 48 hours
        sig(self.con, W[2], tok(3), NOW - 47 * H)
        d = self.read()
        self.assertEqual([t["token"] for t in d["tokeni"]], [tok(3)])
        self.assertEqual(self.read(NOW + 2 * H)["tokeni"], [])

    def test_more_than_five_tokens_of_one_wallet(self):
        for i in range(8):
            sig(self.con, W[0], tok(i), NOW - (10 - i) * 600)
        sig(self.con, W[1], tok(0), NOW - 300)
        d = self.read()
        mine = [t["token"] for t in d["tokeni"] if any(w == W[0] for w, _ in t["kupnje"])]
        self.assertEqual(sorted(mine), sorted(tok(i) for i in (3, 4, 5, 6, 7)))  # its 5 newest
        self.assertEqual((d["nije_prikazano"], d["djelomicno"]), (3, True))
        self.assertIn(tok(0), [t["token"] for t in d["tokeni"]])                # another wallet's buy of a hidden token stays

    def test_more_than_thirty_tokens(self):
        for i in range(34):
            sig(self.con, W[i % 8], tok(i), NOW - (40 - i) * 600)
        d = self.read()
        self.assertEqual(len(d["tokeni"]), 30)
        self.assertEqual([t["token"] for t in d["tokeni"]][:2], [tok(33), tok(32)])
        self.assertEqual((d["nije_prikazano"], d["djelomicno"]), (4, True))

    def test_pairs_beyond_the_lookup_cap_are_not_counted_as_hidden_first_buys(self):
        # 12 repeat pairs (bought days ago and again now) and ONE real first buy; the cap leaves 3 pairs unchecked
        with mock.patch.object(self.UN, "MAX_PAROVA", 10):
            for i in range(12):
                sig(self.con, W[i % 8], tok(i), NOW - 5 * D)
            for i in range(12):
                sig(self.con, W[i % 8], tok(i), NOW - 2 * H + i)
            sig(self.con, W[0], tok(20), NOW - H, symbol="NEW")
            d = self.read()
        self.assertEqual([(t["simbol"], len(t["kupnje"])) for t in d["tokeni"]], [("NEW", 1)])
        self.assertEqual(d["nije_prikazano"], 0)                                # nothing we KNOW to be a first buy is hidden
        self.assertEqual((d["djelomicno"], d["neprovjereno"]), (True, True))    # but the page says it shows a part
        # under the cap the count is the hidden first buys only (repeats never counted)
        self.con.execute("DELETE FROM signal_mjera")                            # the test's own temporary database
        for i in range(12):
            sig(self.con, W[1], tok(i), NOW - 5 * D)
            sig(self.con, W[1], tok(i), NOW - 2 * H + i)
        for i in range(12, 19):
            sig(self.con, W[0], tok(i), NOW - H + i)
        d = self.read()
        self.assertEqual((len(d["tokeni"]), d["nije_prikazano"], d["neprovjereno"]), (5, 2, False))

    def test_the_read_is_a_rowid_range_and_the_lookup_uses_the_key_index(self):
        plan = " ".join(r[3] for r in self.con.execute("EXPLAIN QUERY PLAN " + self.UN.SQL_NEDAVNE, (5000, 0)))
        self.assertIn("USING INTEGER PRIMARY KEY (rowid>?)", plan)
        self.assertNotIn("SCAN signal_mjera", plan.replace("SCAN signal_mjera USING", ""))
        self.assertNotIn("signal_mjera_key", plan.split("SCALAR")[0])
        plan = " ".join(r[3] for r in self.con.execute("EXPLAIN QUERY PLAN " + self.UN.SQL_RANIJE, ("w", "t", 1, 1)))
        self.assertIn("INDEX signal_mjera_key (source=? AND gid=? AND token=? AND seen_ts<?)", plan)

    def test_a_window_that_does_not_reach_48_hours_is_partial(self):
        with mock.patch.object(self.UN, "ID_PROZOR", 10):
            for i in range(30):
                sig(self.con, W[i % 8], tok(i), NOW - (30 - i) * 60)
            d = self.read()
            self.assertEqual(len(d["tokeni"]), 10)                              # only the newest ids were read
            self.assertEqual((d["nije_prikazano"], d["djelomicno"]), (0, True))
        self.con.execute("DELETE FROM signal_mjera")                            # the test's own temporary database
        with mock.patch.object(self.UN, "ID_PROZOR", 10):
            sig(self.con, W[0], tok(0), NOW - 60 * H)
            for i in range(1, 12):
                sig(self.con, W[1], tok(i), NOW - 50 * H, source="bundle")
            sig(self.con, W[2], tok(2), NOW - H)
            self.assertEqual(self.read()["djelomicno"], False)                  # the window reaches past 48 hours

    def test_read_is_cached_and_read_only(self):
        sig(self.con, W[0], tok(0), NOW - H)
        self.con.commit()
        a = self.UN.nedavne(NOW)
        sig(self.con, W[1], tok(1), NOW - H)
        self.con.commit()
        self.assertIs(self.UN.nedavne(NOW), a)
        with mock.patch.object(lstore, "connect", side_effect=AssertionError("a writing connection")):
            self.assertEqual(len(self.read()["tokeni"]), 2)
        self.assertEqual(self.UN.nedavne(NOW, path=os.path.join(self.d, "nema.db")), self.UN._prazno())

    def fill(self, token_days, start=None):
        start = self.UN.OD_TS + 3600 if start is None else start
        for i in range(token_days):
            day = time.strftime("%Y-%m-%d", time.gmtime(start + (i % 4) * D))
            sig(self.con, W[i % 8], tok(i % 40 + (i // 40)), start + (i % 4) * D + i, status="closed",
                ret=0.05 if i % 3 == 0 else -0.04, day=day)

    def test_record_line_counts(self):
        od = self.UN.OD_TS
        self.assertEqual(time.strftime("%Y-%m-%d %H:%M", time.gmtime(od)), "2026-12-16 00:00")
        self.fill(19)
        day = time.strftime("%Y-%m-%d", time.gmtime(od + 3600))
        sig(self.con, W[7], tok(0), od + 7200, status="closed", ret=0.5, day=day)        # tok(0) again that day: no new token-day
        sig(self.con, W[6], tok(0), od + 7300, status="closed", ret=None, day=day)       # closed without a result: not measured
        sig(self.con, W[5], tok(45), od + 7400, status="miss")
        sig(self.con, W[5], tok(46), od + 7500, status="miss")
        sig(self.con, W[4], tok(47), od + 9 * D, status="open")
        sig(self.con, W[3], tok(44), od - 60, status="closed", ret=0.9, day="2026-12-15")   # before 16 Dec: left out
        sig(self.con, W[3], tok(43), od + 60, source="bundle", status="closed", ret=0.9, day=day)
        u = self.UN.ucinak(self.con, NOW)
        self.con.commit()
        self.assertEqual({k: u[k] for k in ("vidjeno", "izmjereno", "plus", "bez", "otvoreno", "token_dana")},
                         {"vidjeno": 24, "izmjereno": 20, "plus": 8, "bez": 2, "otvoreno": 2, "token_dana": 19})
        self.assertEqual((u["od_ts"], u["do_ts"]), (od + 3600, od + 9 * D))
        self.assertEqual(self.UN.ucinak_citaj(self.con), u)
        self.assertLess(u["token_dana"], self.UN.MIN_TOKEN_DANA)
        sig(self.con, W[2], tok(42), od + 5 * D, status="closed", ret=-0.2, day="2026-12-21")
        self.assertEqual(self.UN.ucinak(self.con, NOW)["token_dana"], 20)

    def test_record_line_dead_tokens_and_token_days(self):
        od = self.UN.OD_TS + 3600
        day = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))             # noqa: E731
        for i in range(19):                                                     # 19 token-days, one losing buy each
            sig(self.con, W[0], tok(i), od + i, status="closed", ret=-0.04, day=day(od))
        for i in range(8):                                                      # one token-day, 8 wallets, all in profit
            sig(self.con, W[i], tok(30), od + 100 + i, status="closed", ret=0.2, day=day(od))
        sig(self.con, W[0], tok(30), od + 25 * H, status="closed", ret=0.1, day=day(od + 25 * H))   # the pair again a day later
        sig(self.con, W[1], tok(31), od + 200, status="closed", ret=0.3, day=day(od))   # mixed token-day: mean below zero
        sig(self.con, W[2], tok(31), od + 201, status="closed", ret=-0.5, day=day(od))
        for i in range(4):                                                      # entered, then the price was gone
            sig(self.con, W[i], tok(32), od + 300 + i, status="miss", day=day(od))
        self.con.execute("UPDATE signal_mjera SET entry_ts = seen_ts + 30 WHERE token = ?", (tok(32),))
        for i in range(3):                                                      # never entered (guard, no first quote)
            sig(self.con, W[i], tok(33), od + 400 + i, status="miss")
        u = self.UN.ucinak(self.con, NOW)
        self.assertEqual({k: u[k] for k in ("vidjeno", "izmjereno", "plus", "bez", "nestalo", "otvoreno")},
                         {"vidjeno": 37, "izmjereno": 30, "plus": 10, "bez": 3, "nestalo": 4, "otvoreno": 0})
        self.assertEqual((u["token_dana"], u["td_plus"]), (22, 2))              # 19 + tok30 twice + tok31; in profit: tok30 x 2
        plan = " ".join(r[3] for r in self.con.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM signal_mjera WHERE source='kopija' AND seen_ts >= ? "
            "GROUP BY token, token_day", (0,)))
        self.assertIn("signal_mjera_key", plan)

    def test_tick_stores_the_record_once_an_hour(self):
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0
        self.fill(5)
        self.con.commit()
        with Mode("1"):
            out = upozorenja.tick(self.con, NOW)
            self.assertEqual(out["ucinak"]["vidjeno"], 5)
            sig(self.con, W[0], tok(30), self.UN.OD_TS + 99, status="miss")
            self.con.commit()
            self.assertNotIn("ucinak", upozorenja.tick(self.con, NOW + 60) or {})
        self.assertEqual(self.UN.ucinak_citaj(self.con)["vidjeno"], 5)


if __name__ == "__main__":
    unittest.main()
