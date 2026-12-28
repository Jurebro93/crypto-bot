"""25.12. (brzina; the owner: "ne može se čekati 30 sekundi da se ekran otvori"): the main screens open from a copy at
once (after a deploy, after a POST, hours later), say from when their data is, never cross roles, and the page builds
read what they need once. No network, temporary databases only."""
import gzip
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import run_ui  # noqa: E402
from ui import data, pagecache as pc  # noqa: E402


def html(entry):
    _code, raw, gz = entry
    return (raw if raw is not None else gzip.decompress(gz)).decode()


def wait_for(fn, s=5):
    end = time.time() + s
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.01)
    return False


class Cache(unittest.TestCase):
    NAMES = ("SNAP_DIR", "_cleared_at", "_changed_at", "_dropped_at")

    def setUp(self):
        self.saved = {n: getattr(pc, n) for n in self.NAMES}
        self.sets = (set(pc._snap_paths), set(pc._snap_views))
        self.tmp = tempfile.TemporaryDirectory()
        pc.SNAP_DIR = self.tmp.name
        pc._cleared_at = pc._changed_at = pc._dropped_at = 0.0
        pc.views([("/glavna", ""), ("/glavna", "t=novi")])
        self.forget()

    def tearDown(self):
        wait_for(lambda: not pc._busy)
        self.forget()
        for n, v in self.saved.items():
            setattr(pc, n, v)
        for live, old in zip((pc._snap_paths, pc._snap_views), self.sets):
            live.clear()
            live.update(old)
        self.tmp.cleanup()

    @staticmethod
    def forget():
        for d in (pc._store, pc._took, pc._failed, pc._fails, pc._alerted, pc._looked, pc._from_disk):
            d.clear()

    K = ("/glavna", "t=novi", None)

    def put(self, key, body, age=0, code=200):
        pc._store[key] = (time.time() - age, code, None, gzip.compress(body))

    # ---- serving ----

    def test_an_hours_old_copy_is_served_at_once_with_its_real_age(self):
        self.put(self.K, b"staro", age=5 * 3600)
        go = threading.Event()
        t0 = time.time()
        got = pc.get(self.K, lambda: go.wait(5) and (200, b"novo"))
        self.assertLess(time.time() - t0, 0.5)
        self.assertEqual(html(got), "staro")
        self.assertAlmostEqual(time.time() - pc.served()[0], 5 * 3600, delta=5)
        go.set()
        self.assertTrue(wait_for(lambda: gzip.decompress(pc._store[self.K][3]) == b"novo"))

    def test_a_view_with_a_filter_survives_a_deploy(self):
        pc.get(self.K, lambda: (200, b"v1"))
        self.forget()                                    # a new process
        got = pc.get(self.K, lambda: (200, b"v2"))
        self.assertEqual(html(got), "v1")
        self.assertTrue(wait_for(lambda: gzip.decompress(pc._store[self.K][3]) == b"v2"))

    def test_only_registered_views_reach_the_disk(self):
        pc.get(("/glavna", "t=izmisljeno", None), lambda: (200, b"x"))
        pc.get(("/osobno", "", None), lambda: (200, b"x"))
        pc._keep(self.K + ("hr", "noadm"), (time.time(), 200, None, b"x"))     # a role's copy
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_the_age_is_the_start_of_the_build(self):
        t0 = time.time()
        pc.get(self.K, lambda: time.sleep(0.3) or (200, b"x"))
        self.assertLess(pc._store[self.K][0], t0 + 0.2)
        self.assertLess(os.path.getmtime(pc._snap_file(self.K)), t0 + 0.2)     # and the same on disk

    def test_the_last_saved_copy_is_never_repacked_as_new(self):
        self.put(self.K, b"staro", age=7200)
        pc._refresh(self.K, lambda: pc.Old((200, b"staro")), child=True)
        self.assertGreater(time.time() - pc._store[self.K][0], 7000)
        calls = []
        pc._start(self.K, lambda: calls.append(1) or (200, b"x"))              # and not tried again at once
        time.sleep(0.05)
        self.assertEqual(calls, [])

    def test_a_slow_page_is_not_rebuilt_all_the_time(self):
        self.assertEqual(pc.fresh_for(self.K), pc.FRESH_S)
        pc._took[self.K] = 60
        self.assertEqual(pc.fresh_for(self.K), 300)
        pc._took[self.K] = 1000
        self.assertEqual(pc.fresh_for(self.K), pc.SLOW_FRESH_MAX_S)

    def test_a_visitor_does_not_queue_behind_a_child_build(self):
        with pc._child_slots:
            t0 = time.time()
            self.assertEqual(html(pc.get(("/mala", "", None), lambda: (200, b"evo"))), "evo")
            self.assertLess(time.time() - t0, 1)

    def test_a_visitor_without_a_copy_does_not_join_a_queued_build(self):
        """The warmer waits for its child slot behind another page (minutes): the visitor builds his page himself, and
        the queued build then finds it done."""
        child = []
        with pc._child_slots:
            t = threading.Thread(target=pc._render, args=(self.K, lambda: child.append(1) or (200, b"dijete")),
                                 kwargs={"child": True}, daemon=True)
            t.start()
            time.sleep(0.1)
            t0 = time.time()
            self.assertEqual(html(pc.get(self.K, lambda: (200, b"evo"))), "evo")
            self.assertLess(time.time() - t0, 1)
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertEqual(child, [])

    def test_a_queued_build_still_runs_when_the_copy_is_from_before_the_change(self):
        with pc._child_slots:
            t = threading.Thread(target=pc._render, args=(self.K, lambda: (200, b"poslije")), kwargs={"child": True},
                                 daemon=True)
            t.start()
            time.sleep(0.1)
            pc.get(self.K, lambda: (200, b"prije"))
            time.sleep(0.02)
            pc.changed()
        t.join(5)
        self.assertEqual(gzip.decompress(pc._store[self.K][3]), b"poslije")

    # ---- a build that fails ----

    def test_a_failing_build_is_known_until_one_succeeds(self):
        self.put(self.K, b"staro", age=5000)
        self.assertFalse(pc.failing(self.K))
        with mock.patch("builtins.print"):
            pc._refresh(self.K, lambda: 1 / 0, child=True)
        self.assertTrue(pc.failing(self.K))
        self.assertEqual(html(pc.get(self.K, self.fail)), "staro")
        pc._refresh(self.K, lambda: (200, b"novo"), child=True)
        self.assertFalse(pc.failing(self.K))

    def test_repeated_failures_behind_an_old_copy_are_reported_once(self):
        with mock.patch("ops.sentry.message") as msg, mock.patch("builtins.print"):
            self.put(self.K, b"mlado", age=600)
            for _ in range(5):
                pc._refresh(self.K, lambda: 1 / 0, child=True)
            msg.assert_not_called()                                    # nobody sees really old data yet
            self.put(self.K, b"staro", age=7200)
            for _ in range(5):
                pc._refresh(self.K, lambda: 1 / 0, child=True)
            msg.assert_called_once()
            self.assertIn("/glavna?t=novi", msg.call_args[0][0])
            for _ in range(5):                                         # a wrong address is not an outage
                pc.get(("/token/nema", "", None), lambda: (404, b"nema"))
            msg.assert_called_once()

    def test_a_copy_past_the_limit_is_not_served_from_memory_either(self):
        k = ("/glavna", "", None)
        self.put(k, b"prastaro", age=pc.SNAP_MAX_S + 60)
        with mock.patch("builtins.print"):
            code, raw, _ = pc.get_bg(k, lambda: 1 / 0, lambda: (503, b"slaze se"))
            wait_for(lambda: not pc._busy)
        self.assertEqual((code, raw), (503, b"slaze se"))

    def test_a_page_with_a_buy_button_has_a_limit(self):
        key = ("/token/x", "", None)
        self.put(key, b"staro", age=1000)
        self.assertEqual(html(pc.get(key, lambda: (200, b"novo"), max_age=900)), "novo")

    # ---- a change (POST) ----

    def test_a_change_keeps_the_main_views_and_says_so(self):
        self.put(self.K, b"prije", age=5)
        self.put(("/mala", "", None), b"prije", age=5)
        pc.changed()
        self.assertEqual(html(pc.get(("/mala", "", None), lambda: (200, b"poslije"))), "poslije")
        self.assertEqual(html(pc.get(self.K, lambda: (200, b"poslije"))), "prije")
        self.assertTrue(pc.served()[1])
        self.assertTrue(wait_for(lambda: gzip.decompress(pc._store[self.K][3]) == b"poslije"))
        pc.get(self.K, lambda: (200, b"?"))
        self.assertFalse(pc.served()[1])

    def test_a_change_that_is_on_no_main_screen_leaves_them_fresh(self):
        self.put(self.K, b"x", age=5)
        pc.changed(main=False)
        pc.get(self.K, self.fail)
        self.assertFalse(pc.served()[1])

    def test_a_small_page_read_before_the_change_is_not_kept(self):
        key = ("/mala", "", None)

        def build():
            pc.changed()        # the POST lands while the page is being built
            return 200, b"prije"
        pc.get(key, build)
        self.assertNotIn(key, pc._store)

    # ---- copies for a role or a language ----

    def test_a_copy_belongs_to_one_page_and_one_role(self):
        k1, k2 = self.K + ("hr", "noadm"), self.K + ("hr", "noown")
        self.assertEqual(html(pc.derive(k1, 100.0, lambda: (200, b"clan"))), "clan")
        self.assertEqual(html(pc.derive(k2, 100.0, lambda: (200, b"admin"))), "admin")
        self.assertEqual(html(pc.derive(k1, 100.0, self.fail)), "clan")
        self.assertEqual(pc.served()[0], 100.0)
        self.assertEqual(html(pc.derive(k1, 200.0, lambda: (200, b"clan 2"))), "clan 2")     # a newer page: a new copy

    def test_a_slow_copy_is_made_behind_and_carries_its_own_time(self):
        k = self.K + ("en",)
        pc.derive(k, 1000.0, lambda: (200, b"old en"), behind=True)
        self.assertEqual(html(pc.derive(k, 1060.0, lambda: (200, b"new en"), behind=True)), "old en")
        self.assertEqual(pc.served()[0], 1000.0)
        self.assertTrue(wait_for(lambda: pc._store[k][0] == 1060.0))
        self.assertEqual(html(pc.derive(k, 1060.0 + pc.STALE_S + 1, lambda: (200, b"en 3"), behind=True)), "en 3")

    def test_a_post_keeps_the_role_and_english_copies_of_a_main_view(self):
        """Else every click after a POST translated the whole page again until the page itself was rebuilt."""
        k, small = self.K + ("en",), ("/mala", "", None, "en")
        ts = time.time() - 60
        pc.derive(k, ts, lambda: (200, b"en"), behind=True)
        pc.derive(small, ts, lambda: (200, b"en"))
        pc.changed(main=False)
        self.assertEqual(html(pc.derive(k, ts, self.fail, behind=True)), "en")
        self.assertFalse(pc.served()[1])
        self.assertNotIn(small, pc._store)
        pc.changed()
        self.assertEqual(html(pc.derive(k, ts, self.fail, behind=True)), "en")
        self.assertTrue(pc.served()[1])                                   # and the reader is told
        k2 = self.K + ("hr", "noadm")                                     # first made after the POST: kept as well
        pc.derive(k2, ts, lambda: (200, b"clan"))
        self.assertIn(k2, pc._store)

    def test_half_translated_is_not_kept(self):
        k = self.K + ("en",)
        pc.derive(k, 1.0, lambda: (200, b"pola", False))
        self.assertNotIn(k, pc._store)

    def test_the_limits_drop_the_main_views_last(self):
        self.put(self.K, os.urandom(2000), age=9000)
        with mock.patch.object(pc, "MAX_ENTRIES", 2):
            for i in range(4):
                pc._keep((f"/s{i}", "", None), (time.time() + i, 200, None, b"x"))
        self.assertEqual(set(pc._store), {self.K, ("/s3", "", None)})

    # ---- the warmer ----

    def test_warm_builds_only_when_somebody_looks_or_the_data_changed(self):
        now = time.time()
        due = lambda changed=lambda ts: True: pc._due(self.K, now, 240, 3600, changed)
        self.assertTrue(due())                                        # no copy at all
        self.put(self.K, b"x", age=600)
        self.assertFalse(due())                                       # nobody looks, not an hour old
        pc.looked(self.K)
        self.assertTrue(due())
        self.put(self.K, b"x", age=100)
        self.assertFalse(due())                                       # looked at, still fresh
        pc._looked.clear()
        self.put(self.K, b"x", age=4000)
        self.assertTrue(due())
        self.assertFalse(due(lambda ts: False))                       # the data did not change

    def test_a_copy_with_the_menu_from_before_a_deploy_does_not_wait(self):
        """25.12. (navigacija): up to 7 days old copies hold the menu; nobody has to open them to get the new one."""
        now, seen = time.time(), []
        due = lambda: pc._due(self.K, now, 240, 3600, lambda ts: False, lambda k, gz: seen.append(k) or gz == b"star")  # noqa: E731
        pc._store[self.K] = (now - 600, 200, None, b"star")
        self.assertFalse(due())                                       # built by this process: never even looked at
        self.assertEqual(seen, [])
        pc._from_disk.add(self.K)
        self.assertTrue(due())
        pc._store[self.K] = (now - 100, 200, None, b"star")
        self.assertFalse(due())                                       # built two minutes ago: the next pass
        pc._store[self.K] = (now - 600, 200, None, b"nov")
        self.assertFalse(due())

    def test_warm_builds_the_filters_too(self):
        built = []
        pc.warm(["/glavna", "/glavna?t=novi"], lambda v: built.append(v) or (200, v.encode()), idle_s=3600)
        self.assertTrue(wait_for(lambda: len(built) == 2 and self.K in pc._store))
        self.assertEqual(built, ["/glavna", "/glavna?t=novi"])


class Stranica(unittest.TestCase):
    PAGE = b"<html><body><main><h1>Tokeni</h1></main></body></html>"

    def test_a_young_page_is_untouched(self):
        gz = gzip.compress(self.PAGE)
        self.assertEqual(run_ui.with_age(None, gz, 1000.0, False, now=1100.0), (None, gz))

    def test_an_old_page_says_when_and_offers_the_new_one(self):
        now = 1_798_200_000.0
        raw, _ = run_ui.with_age(None, gzip.compress(self.PAGE), now - 1500, False, href="/tokens?t=novi&x=1", now=now)
        s = raw.decode()
        self.assertIn("<main><p id=pc-age", s)
        self.assertIn("(prije 25 min)", s)
        self.assertIn('href="/tokens?t=novi&amp;x=1" onclick="location.reload();return false"', s)      # its # stays
        raw, _ = run_ui.with_age(self.PAGE, None, now - 3 * 3600, False, lang="en", now=now)
        self.assertIn(b"(3 h ago)", raw)

    def test_a_copy_from_before_the_change_says_so_even_when_young(self):
        raw, _ = run_ui.with_age(self.PAGE, None, 1000.0, True, now=1005.0)
        self.assertIn("prije zadnje promjene", raw.decode())
        raw, _ = run_ui.with_age(self.PAGE, None, 1000.0, True, lang="en", now=1005.0)
        self.assertNotIn(b"you made", raw)                                # it may have been somebody else

    def test_a_failed_build_is_said_and_no_new_page_is_promised(self):
        for lang, said, promise in (("hr", "nije uspio", "se priprema"), ("en", "failed", "being prepared")):
            s = run_ui.with_age(self.PAGE, None, 1000.0, False, lang=lang, now=9000.0, failed=True)[0].decode()
            self.assertIn(said, s)
            self.assertNotIn(promise, s)

    # ---- open real money on a stored /pregled ----

    def trade_db(self, d, rows):
        p = os.path.join(d, "trade.db")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE IF NOT EXISTS positions (mode TEXT, status TEXT, sol_in REAL)")
        con.execute("DELETE FROM positions")
        con.executemany("INSERT INTO positions VALUES ('live', ?, 0.1)", [(r,) for r in rows])
        con.commit()
        con.close()
        return p

    def test_the_open_money_line_is_read_on_every_view(self):
        from trade import settings
        from ui import i18n, pocetna
        stored = b"<main><!--pg-open--><!--/pg-open--><p>ostalo</p></main>"
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(settings, "DB", self.trade_db(d, ["open"])):
            got = run_ui.with_open_real(None, gzip.compress(stored))[0]   # opened in the background since the copy
            self.assertIn("Otvoreno pravim novcem: 1 pozicija", got.decode())
            self.assertEqual(run_ui.with_open_real(got, None), (got, None))
            old = b"<main><h1>x</h1>" + str(pocetna.open_real_line((2, 0.2))).encode() + b"</main>"
            fixed = run_ui.with_open_real(None, gzip.compress(old))[0].decode()   # saved before the marks existed
            self.assertEqual(fixed.count("Otvoreno pravim novcem"), 1)
            self.assertIn("1 pozicija", fixed)
            tok = i18n.LANG.set("en")
            try:
                self.assertIn("Open with real money: positions: 1, total 0.100 SOL".encode(), run_ui.with_open_real(stored, None)[0])
                self.assertIn("<!--pg-open-->", i18n.translate(stored.decode()))
            finally:
                i18n.LANG.reset(tok)
            self.trade_db(d, ["closed"])                                  # the stop closed it, no click
            self.assertNotIn(b"Otvoreno pravim novcem", run_ui.with_open_real(got, None)[0])
            gz = gzip.compress(stored)
            self.assertEqual(run_ui.with_open_real(None, gz), (None, gz))         # nothing to change: untouched
        with mock.patch.object(settings, "DB", "/nema/trade.db"):
            self.assertEqual(run_ui.with_open_real(got, None), (got, None))       # unreadable: the stored line stays

    def test_pregled_has_the_place_for_the_money_line(self):
        import inspect
        from ui import pocetna
        self.assertIn("<!--pg-open-->", inspect.getsource(pocetna.page))
        src = inspect.getsource(run_ui.Handler._do_get)
        self.assertIn("with_open_real", src)
        self.assertIn('_owner(self.user), "nofree"', src)   # the owner's copy is never another admin's

    def test_a_post_that_crashes_still_marks_the_pages(self):
        h = run_ui.Handler.__new__(run_ui.Handler)
        h.path = "/paper/izlaz"

        def boom():
            h._promjena = "/paper/izlaz"
            raise RuntimeError("nakon spremanja")
        with mock.patch.object(pc, "changed") as ch, mock.patch.object(h, "_asistent_gate", return_value=False), \
                mock.patch.object(h, "_do_post", side_effect=boom):
            self.assertRaises(RuntimeError, h.do_POST)
        ch.assert_called_once_with(main=True)

    def test_roads_to_one_view_share_one_copy(self):
        c = run_ui.canon
        self.assertEqual(c("/pregled", "utm_source=x&fbclid=1&ok=1"), "")
        self.assertEqual(c("/tokens", "t=skok&utm_medium=mail"), "t=skok")
        self.assertEqual(c("/tokens", "t=najveci"), "")                          # 28.12.: the page opens in this view
        self.assertEqual(c("/tokens", "t=nema"), "")
        self.assertEqual(c("/wallets", "v=svi&s=plus"), "v=svi&s=plus")
        # 25.12. (navigacija): the page has views; ?d= belongs to the analysis, 90 days is its default
        for q, want in (("d=30", "v=analiza&d=30"), ("d=180&v=analiza", "v=analiza&d=180"), ("d=90", "v=analiza"), ("sve=1", "v=analiza&sve=1"),
                        ("d=31", ""), ("v=nema&x=1", ""), ("v=makro&d=30&utm_source=x", "v=makro"), ("v=top30", "v=top30"), ("v=vijesti", "v=vijesti")):
            self.assertEqual(c("/trziste", q), want, q)
            self.assertEqual(c("/trziste", want), want)
        self.assertEqual(c("/kol", "sve=1"), "sve=1")

    def test_unknown_parameters_of_wallets_market_and_bnb_make_no_copy(self):
        c = run_ui.canon
        for path, q, want in (("/wallets", "x=1&v=nema", ""), ("/wallets", "v=lista", ""), ("/wallets", "all=1", "v=svi"),
                              ("/wallets", "s=copy&v=svi", "v=svi"), ("/wallets", "sve=1&s=zarada&v=svi", "v=svi&s=zarada&sve=1"),
                              ("/wallets", "v=aktivnost&s=zarada", "v=aktivnost"), ("/wallets", "v=tablica&min_score=60&min_closed=x", "v=tablica&min_score=60"),
                              ("/bnb/tokeni", "v=rast&x=1", "v=rast"), ("/bnb/tokeni", "v=mcap", ""), ("/market", "x=1&v=2", "")):
            self.assertEqual(c(path, q), want, (path, q))
            self.assertEqual(c(path, want), want, (path, q))

    def test_the_views_of_trziste_have_a_copy_on_disk_but_are_not_warmed(self):
        for v in ("top30", "makro", "vijesti", "analiza"):
            self.assertIn(("/trziste", f"v={v}"), run_ui.MAIN_VIEWS)
            self.assertNotIn(f"/trziste?v={v}", run_ui.WARM)
            # a notification opens these: a copy of hours ago is built anew before the answer (the analysis changes a few times a day)
            self.assertEqual(f"/trziste?v={v}" in run_ui.SVJEZE, v != "analiza")
        self.assertIn("/trziste", run_ui.SVJEZE)                          # 28.12.: Sada never names an older state of the market than Makro
        self.assertIn(("/market", ""), run_ui.MAIN_VIEWS)
        with mock.patch.object(pc, "SNAP_DIR", "/x"), mock.patch.object(pc, "_snap_views", set()), mock.patch.object(pc, "_snap_paths", set()):
            pc.views(run_ui.MAIN_VIEWS)
            files = {pc._snap_file((p, q, None)) for p, q in run_ui.MAIN_VIEWS}
        self.assertEqual(len(files), len(run_ui.MAIN_VIEWS))              # each view its own file

    def test_the_mark_of_the_menu(self):
        """A page carries the mark of the menu it was built with; only the light pages are built again because of it."""
        from ui import html as H
        page = gzip.compress(H.page("x", "<h1>x</h1>" + "y" * 9000, "/tokens").encode())
        self.assertFalse(run_ui.stari_izbornik(("/tokens", "", None), page))
        self.assertTrue(run_ui.stari_izbornik(("/tokens", "", None), gzip.compress(b"<html><head><meta charset=utf-8>" + b"x" * 9000)))
        H.izbornik_znak.cache_clear()
        self.addCleanup(H.izbornik_znak.cache_clear)
        with mock.patch.object(H, "PREGLED_SVEGA", H.PREGLED_SVEGA[:-1] + (("Drugo", H.PREGLED_SVEGA[-1][1]),)):
            self.assertTrue(run_ui.stari_izbornik(("/tokens", "", None), page))
            for heavy in run_ui.HEAVY:                                    # minutes of CPU right after a deploy: on a visit
                self.assertFalse(run_ui.stari_izbornik((heavy, "", None), page), heavy)

    def test_every_warmed_view_is_stored_under_its_own_address(self):
        for path, query in run_ui.MAIN_VIEWS:
            self.assertEqual(run_ui.canon(path, query), query)

    def test_money_pages_are_never_a_stored_view(self):
        """/pregled is stored; its one line about real money is not (test_the_open_money_line_is_read_on_every_view)."""
        for path, _q in run_ui.MAIN_VIEWS:
            self.assertFalse(path.startswith(("/pravi-trade", "/paper", "/token/")), path)
        self.assertIsNone(run_ui.route("/pravi-trade", {}))              # not a cached route at all
        for p in ("/pravi-trade/switch", "/paper/izlaz", "/osobe/sakrij"):
            self.assertFalse(p.startswith(run_ui.POST_BEZ_GLAVNIH), p)

    def test_the_answer_of_a_post_forgets_the_pages_once(self):
        h = run_ui.Handler.__new__(run_ui.Handler)
        with mock.patch.object(pc, "changed") as ch, \
                mock.patch("http.server.BaseHTTPRequestHandler.send_response"):
            h.send_response(200)
            ch.assert_not_called()
            h._promjena = "/paper/izlaz"
            h.send_response(303)
            h.send_response(200)
            ch.assert_called_once_with(main=True)
            h._promjena = "/postavke/profil"
            h.send_response(303)
            ch.assert_called_with(main=False)
            ch.reset_mock()
            h._promjena = "/pravi-trade/switch"
            h.send_response(403)
            ch.assert_not_called()

    def test_a_light_view_is_built_by_a_child_without_the_heavy_lock(self):
        from ops import health, heavy
        done = mock.Mock(returncode=0, stdout=b"<html>x</html>", stderr=b"")
        with mock.patch.object(heavy, "slot", side_effect=AssertionError("lock")), \
                mock.patch.object(health, "container_free_mb", return_value=900.0), \
                mock.patch("subprocess.run", return_value=done) as sr:
            self.assertEqual(run_ui.build_in_child("/tokens?t=novi"), (200, b"<html>x</html>"))
        self.assertEqual(sr.call_args[0][0][-2:], ["--render", "/tokens?t=novi"])

    def test_what_a_module_prints_never_gets_into_the_page(self):
        """25.12.: a print of a module stood above <!doctype html> in the page the child built."""
        import io
        out, err = io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), io.StringIO()

        def build(p, qs):
            print("OperationalError: no such table")
            return 200, b"<!doctype html>x"
        with mock.patch.object(run_ui, "build", build), mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", err):
            run_ui.main(["--render", "/trziste?d=30"])
        self.assertEqual(out.buffer.getvalue(), b"<!doctype html>x")
        self.assertIn("ui-tijek: /trziste: OperationalError: no such table", err.getvalue())

    def test_little_memory_means_the_last_copy(self):
        from ops import health
        snap = (time.time() - 100, 200, None, gzip.compress(b"stara"))
        with mock.patch.object(health, "container_free_mb", return_value=100.0), mock.patch("builtins.print"), \
                mock.patch.object(pc, "_load_snap", return_value=snap), mock.patch("subprocess.run") as sr:
            got = run_ui.build_in_child("/tokens?t=novi")
        sr.assert_not_called()
        self.assertIsInstance(got, pc.Old)

    def test_data_changed(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"DATA_DIR": d}):
            self.assertTrue(run_ui.data_changed(0))                      # nothing to read: never "unchanged"
            open(os.path.join(d, "a.db"), "w").close()
            self.assertTrue(run_ui.data_changed(time.time() - 60))
            self.assertFalse(run_ui.data_changed(time.time() + 60))


class Citanja(unittest.TestCase):
    def test_shared_only_in_the_dashboard_and_never_an_empty_answer(self):
        n = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(data, "TTL_DIR", d), \
                mock.patch.dict(data._TTL, clear=True):
            for _ in range(2):
                data.shared("brzina:a", 60, lambda: n.append(1) or {"x": 1})
            self.assertEqual(len(n), 2)
            with mock.patch.object(data, "SHARED", True):
                for _ in range(2):
                    self.assertEqual(data.shared("brzina:b", 60, lambda: n.append(1) or {"x": 1}), {"x": 1})
                self.assertEqual(len(n), 3)
                for _ in range(2):                                       # a locked database answers {}
                    self.assertEqual(data.shared("brzina:c", 60, lambda: n.append(1) or {}), {})
                self.assertEqual(len(n), 5)

    def test_groups_before_a_jump_are_the_same_as_the_old_join(self):
        import random
        from insajderi import store
        from ui import midcaplist
        r = random.Random(3)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "i.db")
            con = store.connect(p)
            for i in range(60):
                con.execute("INSERT INTO i2_pp (owner, cls) VALUES (?, ?)",
                            (f"o{i}", r.choice(["prije_pumpe", "bot", "kandidat"])))
            for e in range(15):
                for w in range(60):
                    if r.random() < 0.5:
                        con.execute("INSERT INTO i2_part (eid, wallet, owner, bought_before) VALUES (?,?,?,?)",
                                    (f"e{e}", f"o{w}", r.choice([None, f"o{r.randrange(60)}", "x"]), r.choice([0, 1])))
            con.commit()
            old = dict(con.execute(
                "SELECT p.eid, COUNT(DISTINCT COALESCE(p.owner, p.wallet)) FROM i2_part p JOIN i2_pp g ON g.owner = "
                "COALESCE(p.owner, p.wallet) WHERE g.cls = 'prije_pumpe' AND p.bought_before = 1 GROUP BY p.eid"))
            self.assertTrue(old)
            self.assertEqual(midcaplist._group_counts(con), old)
            plan = " ".join(x[3] for x in con.execute(
                "EXPLAIN QUERY PLAN SELECT COUNT(*), SUM(buy_ts > 5) FROM i2_part WHERE bought_before = 1"))
            self.assertIn("i2_part_rani", plan)
            con.close()

    def test_newest_market_cap_is_one_seek(self):
        from ui import midcaplist
        now = 1_000_000
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "kol.db")
            con = sqlite3.connect(p)
            con.execute("CREATE TABLE snaps (token TEXT, ts INTEGER, mcap REAL, PRIMARY KEY (token, ts))")
            con.executemany("INSERT INTO snaps VALUES (?,?,?)", [
                ("a", now - 500, 1.0), ("a", now - 10, 2.0), ("b", now - midcaplist.MC_FRESH_S - 1, 9.0), ("c", now, None)])
            con.commit()
            con.close()
            self.assertEqual(midcaplist.mcap_now(["a", "b", "c", "d"], now, {"kol": p}), {"a": (2.0, False)})

    def test_stable_price_reads_only_the_listed_tokens(self):
        from bnb import pogled, store
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE bnb_candles (chain TEXT, token TEXT, res TEXT, ts INTEGER, c REAL, v REAL, "
                    "PRIMARY KEY (chain, token, res, ts))")
        for tok, c in (("0xs", 1.0), ("0xm", 0.02), ("0xother", 1.0)):
            for i in range(6):
                con.execute("INSERT INTO bnb_candles VALUES (?,?,?,?,?,?)", (store.CHAIN, tok, "1d", i, c, 1e9))
        got = pogled._not_listed(con, [("0xs", "PEPEA", "pepe a"), ("0xm", "PEPEB", "pepe b")])
        self.assertEqual(got, {"0xs"})

    def test_symbols_one_at_a_time(self):
        from ui import kol
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE tokens (token TEXT PRIMARY KEY, symbol TEXT)")
        con.execute("INSERT INTO tokens VALUES ('a', 'AAA')")
        s = kol._syms(con)
        self.assertEqual((s.get("a"), s.get("b"), s.get("b", "?")), ("AAA", None, "?"))

    def test_the_page_waits_for_one_short_price_read(self):
        from dexscreener import client
        from ui import evidence
        pair = {"baseToken": {"address": "M"}, "liquidity": {"usd": 5}}
        with mock.patch.object(client, "_get", return_value=[pair]) as g:
            self.assertEqual(evidence.live_pair("M")["baseToken"]["address"], "M")
        self.assertTrue(g.call_args.kwargs["live"])
        self.assertEqual(g.call_args.kwargs["ttl"], client.CACHE_TTL)

    def test_the_long_list_without_a_result_is_cut_and_says_how_many(self):
        from ui import kol
        with mock.patch.object(kol, "board_row", side_effect=lambda r, i, now: f"<a class=kl-kr>{r}</a>"):
            s = kol._set(["x"], list(range(500)), "rising", 30, True, 501, 0)
        self.assertEqual(s.count("kl-kr"), 1 + kol.FEW_MAX)
        self.assertIn("Računa bez dovoljno izmjerenih poziva: 500", s)


if __name__ == "__main__":
    unittest.main()
