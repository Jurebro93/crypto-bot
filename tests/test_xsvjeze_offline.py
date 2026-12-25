"""25.12.2026.: the dated sentence while new posts from X do not arrive (ui/xsvjeze.py) on every page of the table, in
Croatian and English; it goes away by itself after a good read. Offline, invented accounts.

    python3 -m unittest tests.test_xsvjeze_offline
"""
import datetime
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import store as kstore, xprekid  # noqa: E402
from makroinf import appviews, public as mpub, store as mstore, web as mweb  # noqa: E402
from ops import health  # noqa: E402
from tests import test_kolprati_offline as tkp, test_makrojavno_offline as tmj  # noqa: E402
from tests.test_makrojavno_offline import setUpModule, tearDownModule  # noqa: E402,F401
from ui import kol as ukol, kolprati as KP, naslovnica, pocetna, public, xsvjeze as xs  # noqa: E402

NOW = int(time.time())
D, H = 86400, 3600
READ = NOW - 6 * D                      # the last good read and the newest post it brought
_d = datetime.datetime.fromtimestamp(READ, ZoneInfo("Europe/Zagreb"))
HR = f"{_d.day}.{_d.month}."
EN = f"{_d.day} {xs._MON[_d.month - 1]}"


def ucitaj_kol(p, read=READ):
    """An influencer read at `read`; a few calls of another reader today and the round's own mark change nothing."""
    con = kstore.connect(p)
    con.execute("DELETE FROM searches")
    con.execute("UPDATE calls SET source = 'x_buzz' WHERE source = 'kol_timeline' AND ts > ?", (read,))
    con.executemany("INSERT INTO searches (target, kind, last_ts) VALUES (?,?,?)",
                    [("tl:izmisljeni", "timeline", read), ("timeline_tw", "timeline", NOW), ("stars", "stars", NOW)])
    con.executemany("INSERT OR REPLACE INTO calls (tweet_id, token, handle, ts, kind, source) VALUES (?,?,?,?,?,?)",
                    [("900001", "XTOK", "izmisljeni", read, "call", "kol_timeline"),
                     ("900002", "XTOK", "velik", NOW - H, "call", "kol_stars")])
    con.commit()
    con.close()
    xs._CACHE.clear()


def ucitaj_makro(con, read=READ, cls=None):
    con.execute("DELETE FROM daily_fetch")
    con.execute("INSERT INTO daily_fetch VALUES ('MacroMan', ?, 3)", (read,))
    con.execute("DELETE FROM tweets WHERE ts > ?", (read,))
    con.execute("INSERT OR REPLACE INTO tweets (id, handle, ts, text, fetched_ts, kw, cls_ts) VALUES "
                "('990', 'MacroMan', ?, 'gm', ?, 1, ?)", (read, read, cls or read))
    con.commit()
    xs._CACHE.clear()


class Stanje(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.k, self.m = os.path.join(t.name, "kol.db"), os.path.join(t.name, "makroinf.db")
        for p in (mock.patch.object(kstore, "DB", self.k), mock.patch.dict(os.environ, {"MAKROINF_DB": self.m}),
                  mock.patch.object(xprekid, "STATE", os.path.join(t.name, "x.json"))):
            p.start()
            self.addCleanup(p.stop)
        xs._CACHE.clear()
        self.addCleanup(xs._CACHE.clear)
        xprekid._MEM.clear()

    def test_no_data_no_sentence(self):
        for v in ("influenceri", "makro"):
            self.assertEqual((xs.stanje(v)["staro"], xs.napomena(v), xs.hint(v), xs.od_kad(v)), (False, "", "", None))
        kstore.connect(self.k).close()
        xs._CACHE.clear()
        self.assertEqual(xs.napomena("influenceri"), "")

    def test_the_sentence_and_its_end(self):
        ucitaj_kol(self.k)
        self.assertEqual(xs.napomena("influenceri", "hr"),
                         f"Zadnje objave s X-a: {HR} Nove trenutačno ne stižu, pa su podaci stari.")
        self.assertEqual(xs.napomena("influenceri", "en"),
                         f"Latest posts from X: {EN}. New ones are not arriving right now, so this data is old.")
        ucitaj_kol(self.k, NOW - H)                                   # one good read: gone by itself
        self.assertEqual(xs.napomena("influenceri"), "")

    def test_macro_waits_for_processed_posts_too(self):
        con = mstore.connect(self.m)
        self.addCleanup(con.close)
        ucitaj_makro(con)
        self.assertIn(HR, xs.napomena("makro"))
        ucitaj_makro(con, NOW - H, cls=READ)
        self.assertEqual(xs.napomena("makro", "en"),
                         f"New posts from X are arriving but are not processed yet. Latest processed: {EN}.")
        ucitaj_makro(con, NOW - H, cls=NOW - H)
        self.assertEqual(xs.napomena("makro"), "")

    def test_the_word_filter_is_not_processing(self):
        """The model is out since READ; the word filter and the giving up stamp today's posts, nobody read them."""
        from makroinf import classify
        con = mstore.connect(self.m)
        self.addCleanup(con.close)
        ucitaj_makro(con)
        con.execute("UPDATE daily_fetch SET ts = ?", (NOW - H,))
        con.executemany("INSERT INTO tweets (id, handle, ts, text, fetched_ts, kw, cls_ts, cls_v) VALUES (?,?,?,?,?,?,?,?)",
                        [("991", "MacroMan", NOW - H, "good morning", NOW - H, 0, None, None),
                         ("992", "MacroMan", NOW - H, "btc up", NOW - H, 1, None, None),
                         ("993", "MacroMan", NOW - H, "btc?", NOW - H, 1, NOW - 60, "propusteno")])
        con.commit()
        classify.prefilter(con)
        self.assertIsNotNone(con.execute("SELECT cls_ts FROM tweets WHERE id = '991'").fetchone()[0])
        xs._CACHE.clear()
        self.assertTrue(xs.stanje("makro")["neobradeno"])
        self.assertIn(HR, xs.napomena("makro"))
        con.execute("UPDATE tweets SET cls_ts = ?, cls_v = 'v1' WHERE id = '992'", (NOW,))
        con.commit()
        xs._CACHE.clear()
        self.assertEqual(xs.napomena("makro"), "")

    def test_the_note_names_the_day_of_the_posts_not_of_the_processing(self):
        con = mstore.connect(self.m)
        self.addCleanup(con.close)
        ucitaj_makro(con)
        con.execute("UPDATE daily_fetch SET ts = ?", (NOW - H,))
        con.execute("UPDATE tweets SET cls_ts = ?", (NOW - 3 * D,))    # judged three days after it was posted
        con.commit()
        xs._CACHE.clear()
        self.assertIn(HR, xs.napomena("makro"))

    def test_limits(self):
        ucitaj_kol(self.k, NOW - 5 * H)
        self.assertFalse(xs.stanje("influenceri", NOW)["staro"])
        self.assertTrue(xs.stanje("influenceri", NOW + 2 * H)["staro"])

    def test_pushed_posts(self):
        con = kstore.connect(self.k)
        self.addCleanup(con.close)
        self.assertIs(xs.dojava(con), False)
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, source) VALUES ('1','T','a',?,'x_hook')", (NOW - 2 * D,))
        self.assertIs(xs.dojava(con), False)
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, source) VALUES ('2','T','a',?,'x_hook')", (NOW - H,))
        self.assertIs(xs.dojava(con), True)
        self.assertIsNone(xs.dojava(sqlite3.connect(":memory:")))

    def test_health_line(self):
        self.assertIsNone(health.x_line())
        ucitaj_kol(self.k)
        self.assertIn("nove objave ne stižu", health.x_line())        # also while the breaker is closed
        with mock.patch("builtins.print"):
            xprekid.ugasen()
        x = health.x_line()
        self.assertTrue(x.startswith("zdravlje: X: izvor "), x)
        for want in ("stoji od", "idući pokušaj", "influenceri zadnji put pročitani "
                     + time.strftime("%d.%m. %H:%M", time.gmtime(READ)), "makro nikad"):
            self.assertIn(want, x)
        self.assertNotIn("\n", x)
        xprekid.radi(log=None)
        ucitaj_kol(self.k, NOW - H)
        self.assertIsNone(health.x_line())


class App(tkp.Base):
    """The influencer pages of the app."""

    def setUp(self):
        super().setUp()
        self.mdb2 = os.path.join(self.d, "mi.db")
        p = mock.patch.dict(os.environ, {"MAKROINF_DB": self.mdb2})
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(xs._CACHE.clear)
        ucitaj_kol(self.kdb)

    board_page, profile = tkp.App.board_page, tkp.App.profile

    def prijevod(self, html):
        missing, out = tkp.english(html)
        return [k for k in missing if any(w in k for w in ("ne stižu", "Zadnj", "zadnje objave", "Izračunato", "stižu"))], out

    def test_leaderboard(self):
        h = self.board_page()
        self.assertEqual(h.count("Zadnje objave s X-a:"), 2)          # above the ranking and in the admin's old view
        self.assertIn(HR, h)
        self.assertNotIn(">uživo<", h)
        miss, out = self.prijevod(h)
        self.assertEqual(miss, [])
        self.assertIn("New ones are not arriving right now, so this data is old.", out)
        ucitaj_kol(self.kdb, NOW - H)
        self.assertNotIn("Zadnje objave s X-a:", self.board_page())

    def test_profile_row(self):
        h = self.profile("full")
        self.assertIn("nove objave trenutačno ne stižu; zadnje su od", h)
        self.assertNotIn("1–2 s", h)
        miss, out = self.prijevod(h)
        self.assertEqual(miss, [])
        self.assertIn("new posts are not arriving right now; the latest are from", out)
        ucitaj_kol(self.kdb, NOW - H)
        self.assertIn("vidimo ga tek pri pretrazi", self.profile("full"))

    def test_live_only_while_pushes_arrive(self):
        con = kstore.connect(self.kdb)
        self.addCleanup(con.close)
        con.execute("INSERT OR REPLACE INTO kv VALUES ('xhook', '{\"values\": [\"from:full\"]}')")
        self.assertEqual(ukol.live_handles(con, hot={"tg:kanal", "plain"}), {"tg:kanal"})
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, source) VALUES ('77','T','full',?,'x_hook')", (NOW - H,))
        self.assertEqual(ukol.live_handles(con, hot={"tg:kanal"}), {"tg:kanal", "full"})

    def test_deletions_and_call_power_carry_a_date(self):
        d = KP.detail(self.con(), "full", NOW)
        self.assertTrue(d["checked_last"])
        for lang, w1, w2 in (("hr", f"Zadnja provjera: {xs.dan(d['checked_last'])}", f"Izračunato iz objava do {HR}"),
                             ("en", f"Last check: {xs.dan(d['checked_last'], 'en')}.", f"Computed from posts up to {EN}.")):
            r = dict(KP.reasons(dict(d, power=dict(d["power"], do=READ)), lang))
            self.assertIn(w1, r["deleted"])
            self.assertIn(w2, r["power"])
            self.assertNotIn(w2, dict(KP.reasons(d, lang))["power"])

    def test_call_power_date_from_the_data(self):
        moc = sqlite3.connect(self.modb)
        moc.execute("CREATE TABLE IF NOT EXISTS posts (id TEXT PRIMARY KEY, handle TEXT, ts INTEGER, text TEXT)")
        moc.execute("INSERT INTO posts (id, handle, ts) VALUES ('1', 'a', ?)", (READ,))
        moc.commit()
        xs._CACHE.clear()
        self.assertEqual(xs.objave_moci(NOW), READ)
        self.assertIn("Izračunato iz objava do", ukol.moc_fold(NOW))
        moc.execute("INSERT INTO posts (id, handle, ts) VALUES ('2', 'a', ?)", (NOW - H,))
        moc.commit()
        moc.close()
        xs._CACHE.clear()
        self.assertIsNone(xs.objave_moci(NOW))

    def test_home_of_the_app(self):
        h = str(pocetna.kol_later_row())
        self.assertIn("Zadnje objave s X-a:", h)
        self.assertIn(HR, h)
        self.assertNotIn("svaki dan", h)
        ucitaj_kol(self.kdb, NOW - H)
        h = str(pocetna.kol_later_row())
        self.assertIn("osvježava se svaki dan", h)
        self.assertNotIn("Zadnje objave", h)

    def test_public_leaderboard_and_profile(self):
        for path, lang, day, dnevno, novih in (
                ("/influencers", "en", EN, "Updated daily", None),
                ("/hr/influenceri", "hr", HR, "Osvježava se svaki dan", None),
                ("/influencer/full", "en", EN, "Updated daily", "new calls in the last 24 hours"),
                ("/hr/influencer/full", "hr", HR, "Osvježava se svaki dan", "novih poziva u zadnja 24 sata")):
            ucitaj_kol(self.kdb)
            self._clear()
            code, h = self.page(path)
            self.assertEqual(code, 200, path)
            self.assertIn(xs.napomena("influenceri", lang), h, path)
            self.assertIn(day, xs.napomena("influenceri", lang))
            self.assertNotIn(dnevno, h, path)
            if novih:
                self.assertNotIn(novih, h, path)
            robots = [x for x in h.split("<meta ") if x.startswith("name=robots")]
            ucitaj_kol(self.kdb, NOW - H)
            self._clear()
            svjeze = self.page(path)[1]
            self.assertNotIn("x-staro", svjeze, path)
            if novih:
                self.assertIn(novih, svjeze, path)
            self.assertEqual(robots, [x for x in svjeze.split("<meta ") if x.startswith("name=robots")])

    def test_descriptions_promise_daily_updates_only_while_true(self):
        texts = [(la, t) for la in ("en", "hr") for t in (public.L[la]["lb_desc"], public.P2[la]["desc"],
                                                          public.P2[la]["desc_few"])]
        for la, t in texts:
            out = public._bez_dnevno(t, la)
            self.assertTrue(t.startswith(out) and out.endswith("."), t)
            self.assertNotRegex(out, "daily|svaki dan")
        ucitaj_kol(self.kdb, NOW - H)
        self.assertEqual([public._bez_dnevno(t, la) for la, t in texts], [t for _la, t in texts])

    def test_token_page_does_not_say_nobody_posted_it(self):
        from ui import pages
        h = str(pages._callers_html("NEPOZNAT", 1e6, NOW))
        self.assertIn("Ne znamo je li ga tko objavio: zadnje objave su od", h)
        self.assertIn(HR, h)
        self.assertNotIn("Nitko od praćenih", h)
        self.assertIn("We do not know whether anyone posted it", tkp.english(h)[1])
        ucitaj_kol(self.kdb, NOW - H)
        self.assertIn("Nitko od praćenih računa ga nije objavio.", str(pages._callers_html("NEPOZNAT", 1e6, NOW)))

    def test_admin_list_shows_the_fast_channel_only_while_it_works(self):
        con = kstore.connect(self.kdb)
        self.addCleanup(con.close)
        con.execute("CREATE TABLE IF NOT EXISTS monitor (handle TEXT, last_run INTEGER)")
        con.execute("CREATE TABLE IF NOT EXISTS watch (handle TEXT, score REAL, since INTEGER, reason TEXT)")
        con.execute("INSERT INTO watch (handle, score, since, reason) VALUES ('full', 50, ?, 'x')", (NOW - D,))
        con.execute("INSERT OR REPLACE INTO kv VALUES ('xhook', '{\"values\": [\"from:full\"]}')")
        self.assertNotIn("brzi kanal", str(ukol._watch(con)))
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, source) VALUES ('78','T','full',?,'x_hook')", (NOW - H,))
        self.assertIn("brzi kanal", str(ukol._watch(con)))

    def test_front_page(self):
        k = {"kol": {"share": 0.4, "n": 500, "day": "2026-12-20"}}
        for lang, day, fresh in (("hr", HR, "Osvježavaju se svaki dan."), ("en", EN + ".", "Refreshed every day.")):
            ucitaj_kol(self.kdb)
            h = naslovnica.proof_html(lang, k)
            self.assertIn(day, h.split("<p class=lead>", 1)[1].split("</p>", 1)[0])
            self.assertNotIn(fresh, h)
            ucitaj_kol(self.kdb, NOW - H)
            self.assertIn(fresh, naslovnica.proof_html(lang, k))


class Makro(tmj.Base):
    """The macro pages, public and in the app."""

    def setUp(self):
        super().setUp()
        self.addCleanup(xs._CACHE.clear)
        ucitaj_makro(self.con)

    def osvjezi(self):
        mweb._FRAG.clear()
        self.public._cache.clear()

    def test_public_hub_and_profile(self):
        self.live()
        for path, lang, day in (("/macro-influencers", "en", EN), ("/hr/makro-influenceri", "hr", HR),
                                ("/macro-influencer/MacroMan", "en", EN), ("/hr/makro-influencer/MacroMan", "hr", HR)):
            ucitaj_makro(self.con)
            self.osvjezi()
            code, h = self.get(path)
            self.assertEqual(code, 200, path)
            note = xs.napomena("makro", lang)
            self.assertIn(day, note)
            self.assertIn(note, h, path)
            for bad in ("four times a day", "četiri puta dnevno", "updated every day", "osvježavaju se svaki dan",
                        "consensus live", "konsenzus uživo"):
                self.assertNotIn(bad, h, (path, bad))
            self.clean(tmj.main_of(h), path)
            ucitaj_makro(self.con, NOW - H, cls=NOW - H)
            self.osvjezi()
            self.assertNotIn("x-staro", self.get(path)[1], path)

    def test_topics_and_few_note(self):
        tp = {"topics": [{"title_en": "T", "title_hr": "T", "summary_en": "s", "summary_hr": "s", "n_accounts": 1,
                          "n_posts": 1}], "do": READ}
        for lang, w in (("en", "refreshed four times a day"), ("hr", "osvježava se četiri puta dnevno")):
            ucitaj_makro(self.con)
            self.assertNotIn(w, mpub.topics_html(lang, tp))
            ucitaj_makro(self.con, NOW - H, cls=NOW - H)
            self.assertIn(w, mpub.topics_html(lang, tp))

    def test_app_nobody_flipped_is_not_claimed(self):
        h = appviews.flips_html({})
        self.assertIn("Ne znamo je li tko promijenio stav: zadnje objave su od", h)
        self.assertIn(HR, h)
        self.assertNotIn("nitko nije okrenuo", h)
        t = appviews.topics_html(None)
        self.assertIn("Novih tema nema", t)
        self.assertNotIn("četiri puta dnevno", t)
        for x in (h, t, xs.hint("makro")):
            self.assertEqual(tkp.english(x)[0], [])
        self.assertIn("We do not know whether anyone changed their stance", tkp.english(h)[1])
        ucitaj_makro(self.con, NOW - H, cls=READ)
        h = appviews.flips_html({})
        self.assertIn("zadnje obrađene objave su od", h)
        self.assertEqual(tkp.english(h)[0], [])
        ucitaj_makro(self.con, NOW - H, cls=NOW - H)
        self.assertIn("nitko nije okrenuo stav", appviews.flips_html({}))

    def test_app_tab_does_not_call_an_old_view_fresh(self):
        for kw in ({}, {"read": NOW - H, "cls": READ}):                    # none arrive / none are processed
            ucitaj_makro(self.con, **kw)
            self.osvjezi()
            h = mweb.tab_html()
            self.assertNotIn("svjež", h)
            self.assertIn("Javne stranice pokazuju stav s odgodom od 7 dana.", h)
        self.assertEqual([k for k in tkp.english(h)[0] if "odgodom" in k], [])
        ucitaj_makro(self.con, NOW - H, cls=NOW - H)                       # the same scores: the text follows the posts
        self.assertIn("Stav o BTC-u je svjež", mweb.tab_html())

    def test_the_conclusion_does_not_use_an_old_view(self):
        from makrosit import zakljucak
        index = {"index": {"n": 9, "lean": "bull"}, "ts": NOW}             # scored just now, from old posts
        with mock.patch.object(mweb, "view", lambda **k: index):
            for kw in ({}, {"read": NOW - H, "cls": READ}):
                ucitaj_makro(self.con, **kw)
                self.assertNotIn("infl", zakljucak.home(NOW))
            ucitaj_makro(self.con, NOW - H, cls=NOW - H)
            self.assertEqual(zakljucak.home(NOW)["infl"]["n"], 9)

    def test_app_profile(self):
        _t, h = mweb.profile_page("MacroMan")
        self.assertIn("Zadnje objave s X-a:", h)
        self.assertNotIn("svježe", h)
        self.assertNotIn("uključujući zadnjih 7 dana", h)
        ucitaj_makro(self.con, NOW - H, cls=NOW - H)
        self.osvjezi()
        self.assertNotIn("Zadnje objave s X-a:", mweb.profile_page("MacroMan")[1])


if __name__ == "__main__":
    unittest.main()
