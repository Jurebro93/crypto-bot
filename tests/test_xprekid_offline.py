"""25.12.2026.: the shared stop for the X source that was switched off (kol/xprekid.py): one 410 stops every process,
one try in 24 h, a stopped source is never an empty result and nothing is marked as done. And the price of the big
accounts' reader (hype/apify.py, kol/collect.stars). Every request is a fake; the accounts are invented.

    python3 -m unittest tests.test_xprekid_offline
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hype import apify  # noqa: E402
from kol import collect, crew, deleted, discover, novcanici_x, store, trending, twapi, xhook, xprekid as xp  # noqa: E402
from makroinf import discover as mdisc, racuni, store as mstore, xapi  # noqa: E402

NOW = int(time.time())
D = 86400
CFG = json.load(open(os.path.join(ROOT, "kol", "config.json"), encoding="utf-8"))
TIHO = lambda *a, **k: None  # noqa: E731


def http(code):
    return urllib.error.HTTPError("https://x.invalid", code, "x", {}, io.BytesIO(b"{}"))


class Mrtav:
    """A source that answers every request with the same code."""

    def __init__(self, code=410):
        self.code, self.n = code, 0

    def __call__(self, *a, **k):
        self.n += 1
        raise http(self.code)


class Baza(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name
        xp._MEM.clear()
        self.addCleanup(xp._MEM.clear)
        env = {"TWITTERAPI_IO_KEY": "test", "XBUDZET_DB": os.path.join(self.d, "xb.db"), "DATA_DIR": self.d,
               "MAKROINF_DB": os.path.join(self.d, "makroinf.db"), "APIFY_TOKEN": "test"}
        for p in (mock.patch.object(xp, "STATE", os.path.join(self.d, "x_prekid.json")), mock.patch.dict(os.environ, env),
                  mock.patch("usage.meter.record"), mock.patch("builtins.print"),
                  mock.patch("urllib.request.urlopen", side_effect=AssertionError("network"))):
            p.start()
            self.addCleanup(p.stop)
        self.con = store.connect(os.path.join(self.d, "kol.db"))
        self.addCleanup(self.con.close)

    def otvori(self):
        with self.assertRaises(xp.Stoji):
            xp.zovi(Mrtav())


class Prekidac(Baza):
    def test_one_410_then_nothing_for_24_h_then_one_try(self):
        g = Mrtav()
        for _k in range(50):
            with self.assertRaises(xp.Stoji):
                twapi.search(self.con, "from:izmisljeni", NOW - 60, 1.0, get=g)
        self.assertEqual(g.n, 1)
        since = xp.stanje()["since"]
        with mock.patch("time.time", return_value=time.time() + xp.PAUZA_S + 5):
            for _k in range(3):
                with self.assertRaises(xp.Stoji):
                    xp.zovi(g)
        self.assertEqual(g.n, 2)
        self.assertEqual((xp.stanje()["since"], xp.stanje()["n"]), (since, 2))      # the first date stays

    def test_an_answer_closes_it(self):
        self.otvori()
        ok = lambda q, c: {"tweets": [], "has_next_page": False}   # noqa: E731
        with mock.patch("time.time", return_value=time.time() + xp.PAUZA_S + 5):
            self.assertEqual(twapi.search(self.con, "x", NOW, 1.0, get=ok), [])
        self.assertEqual((xp.stanje(), xp.stoji()), ({}, False))

    def test_the_try_is_taken_before_its_answer(self):
        self.otvori()
        other = Mrtav()

        def slow():   # while the try is out, everybody else keeps waiting
            with self.assertRaises(xp.Stoji):
                xp.zovi(other)
            return {}
        with mock.patch("time.time", return_value=time.time() + xp.PAUZA_S + 5):
            xp.zovi(slow)
        self.assertEqual(other.n, 0)

    def test_two_processes_share_it(self):
        self.otvori()
        code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom kol import xprekid as x\n"
                "def g(): print('REQUEST')\ntry:\n    x.zovi(g)\nexcept x.Stoji:\n    print('STOJI')\n")
        out = subprocess.run([sys.executable, "-c", code, ROOT], capture_output=True, text=True, cwd=self.d,
                             env={**os.environ, "DATA_DIR": self.d}, timeout=60).stdout.split()
        self.assertEqual(out, ["STOJI"])

    def test_other_faults_do_not_open_it(self):
        for e in (http(401), http(402), http(429), http(500), http(503), TimeoutError(), ValueError()):
            with self.assertRaises(type(e)):
                xp.zovi(mock.Mock(side_effect=e))
            self.assertEqual(xp.stanje(), {})

    def test_works_when_the_file_cannot_be_written(self):
        g = Mrtav()
        with mock.patch.object(xp, "_write", return_value=False):
            for _k in range(3):
                with self.assertRaises(xp.Stoji):
                    xp.zovi(g)
        self.assertEqual(g.n, 1)

    def test_the_text_names_no_service(self):
        self.otvori()
        for bad in ("twitterapi", "410", "http"):
            self.assertNotIn(bad, xp.tekst().lower())

    def test_every_module_of_the_old_service_goes_through_it(self):
        """A module that has an address of the service, or takes its raw request functions, uses xprekid.zovi."""
        rx = re.compile(r"https://api\.twitterapi\.io|or twapi\._get|twapi\._get(_url)?\(")
        seen = []
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in (".git", "tests", "node_modules", "__pycache__")]
            for f in files:
                if f.endswith(".py"):
                    p = os.path.join(base, f)
                    with open(p, encoding="utf-8") as fh:
                        s = fh.read()
                    if rx.search(s):
                        seen.append(os.path.relpath(p, ROOT))
                        self.assertTrue("xprekid.zovi(" in s, p)
        self.assertIn("kol/twapi.py", seen)
        self.assertIn("makroinf/xapi.py", seen)


class Pozivatelji(Baza):
    def test_all_functions_raise_and_none_asks(self):
        self.otvori()
        g = Mrtav()
        for fn in (lambda: twapi.search(self.con, "x", NOW, 1.0, get=g), lambda: twapi.user_info(self.con, "a", get=g),
                   lambda: twapi.tweets(self.con, ["1"], get=g), lambda: twapi.followings(self.con, "a", get=g),
                   lambda: crew.fetch_engagers("1", g, NOW)):
            with self.assertRaises(xp.Stoji):
                fn()
        with mock.patch("urllib.request.urlopen", g), self.assertRaises(xp.Stoji):
            xhook._api("GET", "get_rules")
        self.assertEqual(g.n, 0)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM kv WHERE key LIKE 'twapi:%'").fetchone()[0], 0)

    def test_an_answered_error_is_not_an_empty_list(self):
        with self.assertRaises(RuntimeError):
            twapi.search(self.con, "x", NOW, 1.0, get=lambda q, c: {"status": "error", "msg": "x"})

    def test_timeline_round_marks_nobody_as_read(self):
        g = Mrtav()
        with mock.patch.object(collect, "timeline_handles", return_value=[f"racun{k:03d}" for k in range(495)]):
            for _k in range(3):
                collect.timeline_twapi(self.con, CFG, get=g)
        self.assertEqual(g.n, 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM searches").fetchone()[0], 0)

    def test_a_failed_search_leaves_the_token_on_the_list(self):
        for code in (410, 500):
            for m, fn, tgt in ((discover, "winners", "winner_targets"), (trending, "search", "targets")):
                rows = [("TOKENA", NOW - 9), ("TOKENB", NOW - 9)] if m is trending else \
                    [("TOKENA", NOW - 9, NOW), ("TOKENB", NOW - 9, NOW)]
                xp.radi(log=None)
                g = Mrtav(code)
                with mock.patch.object(m, tgt, return_value=rows):
                    getattr(m, fn)(self.con, CFG, get=g, now=NOW)
                self.assertEqual(g.n, 1 if code == 410 else 2, (code, fn))
                self.assertEqual(self.con.execute("SELECT COUNT(*) FROM searches").fetchone()[0], 0, (code, fn))

    def test_a_good_search_is_marked(self):
        ok = lambda q, c: {"tweets": [], "has_next_page": False}   # noqa: E731
        with mock.patch.object(discover, "winner_targets", return_value=[("TOKENA", NOW - 9, NOW)]), \
                mock.patch.object(trending, "targets", return_value=[("TOKENB", NOW - 9)]):
            discover.winners(self.con, CFG, get=ok, now=NOW)
            trending.search(self.con, CFG, get=ok, now=NOW)
        self.assertEqual({t for t, in self.con.execute("SELECT target FROM searches")}, {"win:TOKENA", "trend:TOKENB"})

    def test_nothing_is_judged_deleted(self):
        for k in range(8):
            self.con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES (?, 'T', 'izmisljen', ?, 'call')",
                             (str(k), NOW - 3 * D if k % 2 else NOW - 600))
        self.con.commit()
        self.otvori()
        self.assertEqual(deleted.check(self.con, CFG, log=TIHO), (0, 0))
        self.assertEqual(deleted.flash_check(self.con, CFG, log=TIHO), (0, 0))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM calls WHERE deleted_ts IS NOT NULL OR checked_ts IS NOT "
                                          "NULL OR COALESCE(flash_n, 0) > 0").fetchone()[0], 0)

    def test_macro_stop_is_a_cap_that_finishes_nothing(self):
        con = mstore.connect(os.path.join(self.d, "makroinf.db"))
        self.addCleanup(con.close)
        c = mstore.config()
        g = Mrtav()
        with self.assertRaises(xapi.Ugasen):
            xapi.user(con, "izmisljen", "dan", c, NOW, g)
        with self.assertRaises(xapi.CapReached):
            xapi.search_page(con, "x", "", "dan", c, NOW, g)
        self.assertEqual(g.n, 1)
        for key, step in (("otkrivanje", mdisc.step), ("otkrivanje2", mdisc.step2)):
            st0 = {"step": "pratitelji", "start": NOW - D, "krug": 1, "dodano": [], "pratitelji": {}, "pretraga": []}
            mstore.kv(con, key, json.dumps(st0))
            con.execute("INSERT OR IGNORE INTO accounts (handle, status, category, owner_seed, source) VALUES "
                        "('sjeme', 'aktivan', 'makro', 1, 'vlasnik')")
            con.commit()
            with mock.patch.object(mdisc, "_followings", side_effect=xapi.Ugasen("x")), \
                    mock.patch.object(mdisc, "_select", side_effect=AssertionError("odabir")):
                out = step(con, c, NOW, g, TIHO, time.time() + 60)
            self.assertEqual((out["step"], out["dodano"], bool(out["cap"])), ("pratitelji", 0, True), key)
            self.assertEqual(mstore.kv_json(con, key, {})["step"], "pratitelji")

    def test_macro_circle_is_not_closed(self):
        con = mstore.connect(os.path.join(self.d, "makroinf.db"))
        self.addCleanup(con.close)
        who = racuni.CIRCLE_OF[0]
        for k in range(60):
            con.execute("INSERT INTO tweets (id, handle, ts, text) VALUES (?,?,?,'gm @izmisljeni_a')", (str(k), who, NOW))
        con.commit()
        self.otvori()
        self.assertEqual(racuni.circle(con, mstore.config(), NOW, Mrtav(), TIHO), [])
        self.assertIsNone(mstore.kv(con, f"krug:{who}"))

    def test_wallet_search_stops_after_one(self):
        g = Mrtav()
        with self.assertRaises(xp.Stoji):
            twapi.search(self.con, "a", NOW, 1.0, get=g)
        novcanici_x.search(self.con, CFG, get=g, log=TIHO)
        self.assertEqual(g.n, 1)


class Trosak(Baza):
    """kol_stars: the price is known, booked once, and never raises what is spent."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(apify, "DB", os.path.join(self.d, "hype.db"))
        p.start()
        self.addCleanup(p.stop)
        apify._month.update(ts=time.time(), usage=1.0, cap=100.0, end=NOW + 20 * D)

    def pokreni(self, usage, n, source="kol_stars", seen=None):
        def api(path, body=None, params=None, timeout=60):
            if path.endswith("/items"):
                return [{"id": str(k)} for k in range(n)]
            if seen is not None:
                seen.append((path, body, params))
            return {"data": {"id": "r", "status": "SUCCEEDED", "defaultDatasetId": "d", "usageTotalUsd": usage}}
        with mock.patch.object(apify, "_api", api):
            return apify.run(source, "a/b", {"searchTerms": [str(time.time_ns())], "maxItems": 30})

    def test_30_posts_cost_0012_once(self):
        from usage import xbudzet
        for usage in (0, None, 0.012):
            before, xb = apify.spent("kol_stars"), xbudzet.state()["today"]
            self.pokreni(usage, 30)
            self.assertAlmostEqual(apify.spent("kol_stars") - before, 0.012)
            self.assertAlmostEqual(xbudzet.state()["today"] - xb, 0.012)

    def test_a_larger_reported_amount_wins(self):
        self.pokreni(0.02, 30)
        self.assertAlmostEqual(apify.spent("kol_stars"), 0.02)

    def test_other_sources_are_booked_as_before(self):
        self.pokreni(0.001, 10, source="kol_search")
        self.assertAlmostEqual(apify.spent("kol_search"), 0.005)

    def test_daily_cap_unchanged_and_kept(self):
        cfg = apify.config()
        self.assertEqual((cfg["daily_usd"]["kol_stars"], cfg["unit_usd"]["kol_stars"]), (0.1, 0.0004))
        done = 0
        with self.assertRaises(apify.BudgetExceeded):
            for _k in range(30):
                self.pokreni(0, 30)
                done += 1
        self.assertLessEqual(done, 9)
        self.assertGreaterEqual(done, 8)          # the usual eight rounds a day fit

    def test_no_run_without_room_for_the_whole_run(self):
        from usage import xbudzet
        asked, seen = [], []
        with mock.patch.object(xbudzet, "room", lambda cat, usd, *a, **k: asked.append(usd) or False), \
                self.assertRaises(apify.BudgetExceeded):
            self.pokreni(0, 30, seen=seen)
        self.assertAlmostEqual(asked[0], 0.012)
        self.assertEqual(seen, [])

    def krug(self, now, posts):
        """One round of the big accounts; returns the query. posts: ages in seconds before now."""
        q = []

        def run(source, actor, inp, **k):
            q.append(inp)
            return [{"id": f"{now}{i}", "fullText": "gm", "author": {"userName": "velik"},
                     "createdAt": time.strftime("%a %b %d %H:%M:%S +0000 %Y", time.gmtime(now - a))}
                    for i, a in enumerate(posts)]
        collect.stars(self.con, {"stars": {"handles": ["velik", "drugi"]}}, run=run, now=now)
        self.assertEqual((len(q), q[0]["maxItems"]), (1, 30))
        return q[0]["searchTerms"][0]

    @staticmethod
    def od(ts):   # the form the tool understands (measured 25.12.); since_time finds nothing there
        return time.strftime("since:%Y-%m-%d_%H:%M:%S_UTC", time.gmtime(ts))

    def test_only_new_posts_are_asked_for(self):
        h = 3 * 3600
        self.assertEqual(self.krug(NOW, [60]), "from:velik OR from:drugi")
        self.assertEqual(self.krug(NOW + h, [60]), f"(from:velik OR from:drugi) {self.od(NOW - 300)}")
        self.assertIn(self.od(NOW + h - 300), self.krug(NOW + 2 * h, [60]))

    def test_an_empty_answer_is_checked_and_a_deaf_source_is_never_asked_again(self):
        h = 3 * 3600
        self.krug(NOW, [60])
        self.assertIn(" since:", self.krug(NOW + h, []))
        self.assertNotIn("since", self.krug(NOW + 2 * h, [h + 7200]))    # a post the empty answer hid
        for k in range(3, 6):
            self.assertNotIn("since", self.krug(NOW + k * h, [60]))

    def test_a_quiet_window_keeps_the_filter(self):
        h = 3 * 3600
        self.krug(NOW, [60])
        self.krug(NOW + h, [])
        self.assertNotIn("since", self.krug(NOW + 2 * h, [60]))
        self.assertIn(self.od(NOW + 2 * h - 300), self.krug(NOW + 3 * h, [60]))


if __name__ == "__main__":
    unittest.main()
