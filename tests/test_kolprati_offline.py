"""8.12.2026 (revizija, prijedlog 9, paket INFLUENCERI-STRANICE): the leaderboard is ordered by the measured result
with the number of measured calls, the profile has two screens.

- ui/kolprati is the home page's own computation per account: its numbers add up to ui/naslovnica.kol_number.
- The result without the best token comes from first calls (a token posted 8 times is one call).
- The six statistics of the contract are on the profile when their data exists (first screen or "Brojke"); a statistic
  without data is absent, never a zero; the fade needs minute data; call power is read from the stored result only.
- The public leaderboard, the app leaderboard and the API order and label by the same computation.
- Deleted calls are hollow dots on the chart of first calls.
Offline: temp kol.db, minute.db and moc.db only.
"""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import minute, store as kstore  # noqa: E402
from ui import javniteret, kolprati as KP, kolstats as KS, kolsummary, naslovnica as N, public  # noqa: E402

D = 86400
NOW = int(time.time())


def tok(name):
    return (name + "x" * 44)[:44]


def call(con, tid, token, handle, ts, r1=0.1, r24=-0.2, mx=0.3, pre=None, src="kol_timeline", mcap=100000,
         kind="call", sym=None, checked=None, deleted=None):
    con.execute("INSERT INTO calls (tweet_id, token, symbol, handle, ts, kind, source, r1h, r24h, max24, pre2h, mcap0, "
                "url, first_by_kol, checked_ts, deleted_ts, text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,'gem')",
                (tid, token, sym or token[:5], handle, ts, kind, src, r1, r24, mx, pre, mcap,
                 f"https://x.com/{handle}/status/{tid}", checked, deleted))


def make(d):
    """kol.db, minute.db and moc.db in d.
    @full: data for all six statistics. 13 clean first calls in 30 days (LUCKY +1000 % posted 8 times, 12 others at
      -50 % .. +20 %), one late first call, one found through a winner search, one unmeasured; 8 with a known price
      before the post (1 of them late); 9 posts re-checked, 2 gone from X (one a loser); 6 minute paths (4 rose, 3
      under the entry an hour later); a call-power row in moc.db.
    @plain: 11 clean calls, nothing else (no price before the post, no re-check, no minute path, no call power); two
      of its tokens are @full's, called ten minutes later.
    @good: 10 clean calls, every one +30 %.  @few: 3 clean calls.  @bot: a bot.  tg:chan: a Telegram channel."""
    kdb, mdb, modb = (os.path.join(d, x) for x in ("kol.db", "minute.db", "moc.db"))
    con = kstore.connect(kdb)
    mcon = minute.connect(mdb)
    r24s = [-0.5, -0.5, -0.5, -0.5, -0.4, -0.4, -0.3, -0.3, 0.2, 0.2, -0.2, -0.2]
    for i, r in enumerate(r24s):
        ts = NOW - (3 + i) * D
        call(con, f"f{i}", tok(f"FU{i:02d}"), "full", ts, r24=r, pre=(0.1 if i < 7 else None),
             checked=(NOW - D if i < 8 else None), deleted=(NOW - D if i in (0, 8) else None), sym=f"FU{i:02d}")
        if i < 6:
            mcon.execute("INSERT INTO call_path (tweet_id, token, handle, ts, entry, t10, sl_min, r60) VALUES (?,?,?,?,?,?,?,?)",
                         (f"f{i}", tok(f"FU{i:02d}"), "full", ts, 1.0, 4 + i if i < 4 else None, None if i < 4 else 6,
                          0.2 if i < 3 else -0.3))
    for j in range(8):
        call(con, f"lucky{j}", tok("LUCKY"), "full", NOW - 20 * D + j * 3600, r24=10.0, mx=12.0, sym="LUCKY")
    call(con, "late0", tok("LATE"), "full", NOW - 6 * D, pre=1.5, r24=2.0, sym="LATEC", checked=NOW - D)
    call(con, "win0", tok("WIN"), "full", NOW - 7 * D, r24=5.0, src="kol_win", pre=0.0, sym="WINNR")
    call(con, "un0", tok("UNM"), "full", NOW - 2 * D, r1=None, r24=None, mx=None, sym="UNMEAS")
    call(con, "dust", tok("DUST"), "full", NOW - 4 * D, r24=3.0, mcap=11300, sym="DUSTY")
    call(con, "old0", tok("OLD"), "full", NOW - 45 * D, r24=4.0, sym="OLDIE")
    for i in range(11):     # its first two tokens are @full's, called ten minutes after @full
        call(con, f"p{i}", tok(f"FU{i:02d}" if i < 2 else f"PL{i:02d}"), "plain", NOW - (3 + i) * D + 600,
             r24=0.1 if i % 2 else -0.6)
    for i in range(10):
        call(con, f"g{i}", tok(f"GO{i:02d}"), "good", NOW - (3 + i) * D, r24=0.3)
    for i in range(3):
        call(con, f"w{i}", tok(f"FE{i:02d}"), "few", NOW - (3 + i) * D, r24=0.5)
    call(con, "b0", tok("BOT"), "botty", NOW - 3 * D, r24=9.0)
    call(con, "t0", tok("TGC"), "tg:chan", NOW - 3 * D, r24=9.0)
    rows = [("full", 48000, 40, {"measured": 20}, 0), ("plain", 3000, 45, {"measured": 11}, 0),
            ("good", 2000, 35, {"measured": 10}, 0), ("few", 900, 50, {"measured": 3}, 0),
            ("botty", 100, 10, {"measured": 1}, 1)]
    con.executemany("INSERT INTO kols (handle, name, followers, score, stats, bot) VALUES (?,?,?,?,?,?)",
                    [(h, h.title(), f, sc, json.dumps(st), b) for h, f, sc, st, b in rows])
    con.commit()
    mcon.commit()
    con.close()
    mcon.close()
    moc_result(modb, NOW)
    return kdb, mdb, modb


def moc_result(path, ts, rows=None):
    from veliki import moc
    con = moc.connect(path)
    rows = [{"handle": "Full", "followers": 48000, "posts": 18, "tokens": 11, "x1h": 0.004, "x4h": 0.01, "x24h": 0.021,
             "lo": 0.002, "hi": 0.04, "clusters": 12, "ranked": True}] if rows is None else rows
    con.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)", (moc.KV, json.dumps({"ts": ts, "top": rows,
                                                                                         "bottom": []})))
    con.commit()
    con.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)   # review 9.12.: no temp databases left behind
        self.kdb, self.mdb, self.modb = make(self.d)
        self._env = mock.patch.dict(os.environ, {"KOL_DB": self.kdb, "MINUTE_DB": self.mdb, "MOC_DB": self.modb,
                                                 "RENDER_EXTERNAL_URL": "https://example.com"})
        self._env.start()
        self._db = kstore.DB
        kstore.DB = self.kdb
        self._clear()

    def tearDown(self):
        self._env.stop()
        kstore.DB = self._db
        self._clear()

    def _clear(self):
        public._cache.clear()
        KS._BASE.clear()
        kolsummary._VCACHE.clear()
        javniteret.forget()

    def con(self):
        return sqlite3.connect(self.kdb)

    def page(self, path):
        code, raw, _ = public.route(path)
        return code, raw.decode()


class Computation(Base):
    def test_per_account_numbers_add_up_to_the_home_page_number(self):
        b = KP.board(self.con(), NOW)
        self.assertNotIn("botty", b)                # no bots, no Telegram channels: the home page's own rows
        self.assertNotIn("tg:chan", b)
        with mock.patch.object(N, "KOL_MIN_N", 1):
            k = N.kol_number(NOW, self.kdb)
        self.assertEqual(sum(s["n"] for s in b.values()), k["n"])
        self.assertAlmostEqual(sum(s["plus"] for s in b.values()) / k["n"], k["share"])
        # and a shorter window is the same rows cut, not another query
        by = KP.rows(self.con(), NOW)
        self.assertEqual(KP.cut(by, NOW, 7), KP.rows(self.con(), NOW, 7))
        self.assertEqual(KP.cut(by, NOW, 30), by)

    def test_result_and_result_without_the_best_token_from_first_calls(self):
        s = KP.board(self.con(), NOW)["full"]
        self.assertEqual(s["n"], 13)                 # 12 + LUCKY once: not 8 times, no late / winner-search / dust / old
        nets = [(1 + r) * (1 - N.COST) - 1 for r in [-0.5] * 4 + [-0.4] * 2 + [-0.3] * 2 + [0.2] * 2 + [-0.2] * 2]
        lucky = 11.0 * (1 - N.COST) - 1
        self.assertAlmostEqual(s["result"], (sum(nets) + lucky) / 13)
        self.assertAlmostEqual(s["nobest"], sum(nets) / 12)          # LUCKY left out once, the other 12 stay
        self.assertEqual(s["best"]["symbol"], "LUCKY")
        self.assertEqual((s["plus"], s["minus"]), (3, 10))
        self.assertGreater(s["result"], 0)
        self.assertLess(s["nobest"], 0)
        self.assertEqual(s["key"], "jedan_token")
        self.assertEqual(KP.board(self.con(), NOW)["good"]["key"], "isplatilo_se")
        self.assertEqual(KP.board(self.con(), NOW)["plain"]["key"], "ne_isplati_se")
        few = KP.board(self.con(), NOW)["few"]
        self.assertEqual((few["key"], few["enough"], few["n"]), ("premalo", False, 3))

    def test_the_range_is_the_one_the_audit_checked(self):
        lo, hi = KP.wilson(14, 34)
        self.assertEqual((round(lo * 100), round(hi * 100)), (26, 58))
        self.assertEqual(KP.wilson(0, 0), (None, None))
        self.assertEqual(KP.fmt_range(lo, hi, "en"), "26–58%")
        self.assertEqual(KP.fmt_range(lo, hi, "hr"), "26–58 %")

    def test_detail_counts_called_measured_and_matches_the_board(self):
        c = self.con()
        d = KP.detail(c, "full", NOW)
        # called: 12 + LUCKY + LATE + WIN + UNM (the dust call is under the site-wide floor, OLD is out of the window)
        self.assertEqual(d["called"], 16)
        self.assertEqual(d["s"], KP.board(c, NOW)["full"])
        self.assertEqual(d["late"], {"known": 8, "late": 1})         # the winner-search call does not count here
        self.assertEqual(d["deleted"], {"checked": 10, "deleted": 2, "known": 2, "losers": 1})
        self.assertEqual(d["fade"], {"n": 6, "hits": 4, "med": 5.5, "back": 3})
        self.assertEqual(d["power"]["posts"], 18)
        self.assertAlmostEqual(d["power"]["x24h"], 0.021)

    def test_a_statistic_without_data_is_absent_not_zero(self):
        d = KP.detail(self.con(), "plain", NOW)
        self.assertEqual((d["late"], d["fade"], d["deleted"], d["power"]), (None, None, None, None))
        keys = [k for k, _t in KP.reasons(d, "hr")]
        self.assertEqual(sorted(keys), ["hit", "nobest"])
        d = KP.detail(self.con(), "few", NOW)          # below the minimum sample: no percentage at all
        self.assertEqual(KP.reasons(d, "en"), [])
        self.assertNotIn("%", KP.sentence(d, "en"))

    def test_fade_needs_minute_data(self):
        self.assertIsNotNone(KP.fade("full", NOW))
        with mock.patch.dict(os.environ, {"MINUTE_DB": os.path.join(self.d, "nema.db")}):
            self.assertIsNone(KP.fade("full", NOW))
            self.assertNotIn("fade", [k for k, _t in KP.reasons(KP.detail(self.con(), "full", NOW), "hr")])
        self.assertIsNone(KP.fade("plain", NOW))                      # no minute path of this account
        mcon = sqlite3.connect(self.mdb)                              # a handful of paths is not a statistic
        mcon.execute("DELETE FROM call_path WHERE tweet_id IN ('f0', 'f1')")
        mcon.commit()
        mcon.close()
        self.assertIsNone(KP.fade("full", NOW))

    def test_fade_counts_only_the_first_call_of_a_token(self):
        """Review 9.12.: a minute path of a repeat is not a first call. A token first called before the window (its
        repeat inside it has a minute path) and a token whose first call has no minute path (a later repeat has one)
        stay out of the fade; the five real first calls are the statistic."""
        con, mcon = self.con(), sqlite3.connect(self.mdb)
        path = ("INSERT INTO call_path (tweet_id, token, handle, ts, entry, t10, sl_min, r60) "
                "VALUES (?,?,?,?,1.0,?,NULL,?)")
        for i in range(5):
            ts = NOW - (3 + i) * D
            call(con, f"rep{i}", tok(f"RP{i:02d}"), "rep", ts, r24=0.1)
            mcon.execute(path, (f"rep{i}", tok(f"RP{i:02d}"), "rep", ts, 5, 0.1))
        call(con, "old1", tok("ROLD"), "rep", NOW - 40 * D, r24=0.1)                  # first call, before the window
        call(con, "old2", tok("ROLD"), "rep", NOW - 5 * D, r24=0.1)                   # its repeat, minute-measured
        mcon.execute(path, ("old2", tok("ROLD"), "rep", NOW - 5 * D, None, -0.5))
        call(con, "nom1", tok("RNOM"), "rep", NOW - 6 * D, r24=0.1)                   # first call, no minute path
        call(con, "nom2", tok("RNOM"), "rep", NOW - 4 * D, r24=0.1)                   # its repeat, minute-measured
        mcon.execute(path, ("nom2", tok("RNOM"), "rep", NOW - 4 * D, None, -0.5))
        con.commit()
        mcon.commit()
        mcon.close()
        fd = KP.detail(con, "rep", NOW)["fade"]
        con.close()
        self.assertEqual((fd["n"], fd["hits"], fd["back"]), (5, 5, 0))

    def test_call_power_is_read_only_from_a_fresh_stored_result(self):
        self.assertIsNotNone(KP.power("full", NOW))
        self.assertIsNone(KP.power("plain", NOW))                     # the result does not carry this account
        moc_result(self.modb, NOW - 5 * D)                            # stale
        self.assertIsNone(KP.power("full", NOW))
        moc_result(self.modb, NOW, rows=[])                           # empty
        self.assertIsNone(KP.power("full", NOW))
        with mock.patch.dict(os.environ, {"MOC_DB": os.path.join(self.d, "nema.db")}):   # missing
            self.assertIsNone(KP.power("full", NOW))
        src = open(os.path.join(ROOT, "ui", "kolprati.py"), encoding="utf-8").read()
        self.assertNotIn("urllib", src)
        self.assertNotIn("moc.rank", src)                             # nothing is recomputed or fetched here

    def test_order_by_measured_result_then_the_too_few(self):
        b = KP.board(self.con(), NOW)
        self.assertEqual(KP.order(["few", "plain", "good", "full", "nobody"], b), ["full", "good", "plain", "few", "nobody"])

    def test_missing_database_reads_as_no_data(self):
        self.assertEqual(KP.shared(os.path.join(self.d, "nema.db"))["board"], {})
        empty = sqlite3.connect(":memory:")
        self.assertEqual(KP.rows(empty, NOW), {})
        self.assertEqual(KP.first_calls(empty, "full", NOW), [])
        d = KP.detail(empty, "full", NOW, minute_path=os.path.join(self.d, "nema.db"),
                      moc_path=os.path.join(self.d, "nema.db"))
        self.assertEqual((d["called"], d["s"]["n"], d["s"]["key"]), (0, 0, "premalo"))


class Words(Base):
    def test_croatian_and_english_in_step_without_thresholds_or_copying(self):
        self.assertEqual(sorted(KP.TXT["hr"]), sorted(KP.TXT["en"]))
        for lang in ("hr", "en"):
            t = KP.TXT[lang]
            flat = []
            for v in t.values():
                flat += list(v.values()) if isinstance(v, dict) else list(v) if isinstance(v, tuple) else [v]
            for s in flat:
                self.assertIsNone(re.search(r"\d\s*%|\d+k|kopir|copy|—", s), s)     # no threshold, no "za kopiranje"
                self.assertEqual(len(re.findall(r"\{\w+\}", s)), len(set(re.findall(r"\{\w+\}", s))), s)
        self.assertEqual(sorted(KP.TXT["hr"]["title"]), sorted(KP.KEYS))
        self.assertEqual(KP.TXT["hr"]["word"]["premalo"], "premalo izmjerenih poziva")

    def test_call_power_sentence_says_what_the_stored_result_counts(self):
        """Review 9.12.: veliki/moc.py ranks the posts it already has (the macro accounts' posts, every one) together
        with the posts of its paid search (only popular ones), so the sentence must not say that every counted post is
        a popular one; it says that part of them comes from that search. No number of likes is named."""
        from veliki import moc
        src = open(moc.__file__, encoding="utf-8").read()
        self.assertIn("for p in bought + free:", src)                  # both sources go into the ranking
        hr, en = KP.TXT["hr"]["power"], KP.TXT["en"]["power"]
        self.assertNotIn("Brojimo samo objave", hr)
        self.assertNotIn("We count only posts", en)
        self.assertIn("Dio objava nalazimo pretragom koja vraća samo popularnije objave", hr)
        self.assertIn("Some posts come from a search that returns only the more popular ones", en)
        for x in (hr, en):
            self.assertNotRegex(x, r"\d")

    def test_all_six_statistics_have_a_sentence_when_their_data_exists(self):
        d = KP.detail(self.con(), "full", NOW)
        for lang in ("hr", "en"):
            rs = KP.reasons(d, lang)
            self.assertEqual(sorted(k for k, _t in rs), sorted(KP.STATS))
            html, rest = KP.first_screen(d, lang)
            self.assertEqual(len(re.findall(r"<li data-st=", html)), 3)          # the three strongest
            self.assertEqual(len(rest), 3)                                          # the other three go to "Brojke"
            self.assertEqual({k for k, _t in rs[:3]}, {"nobest", "fade", "power"})
        hr = dict(KP.reasons(d, "hr"))
        self.assertIn("3 od 13 izmjerenih (jedan poziv po tokenu), otprilike 8–50 %", hr["hit"])
        self.assertIn("bez najboljeg tokena (LUCKY) −30 %: cijeli plus dolazi od jednog pogotka", hr["nobest"])
        self.assertIn("Tokeni s poznatom cijenom prije objave: 8; samo kod 1", hr["late"])
        self.assertIn("Minutno izmjerenih prvih poziva: 6. Kod 4 je cijena u prvom satu osjetno porasla, tipično za 6 min",
                      hr["fade"])
        self.assertIn("kod 3 je bila ispod cijene iz minute objave", hr["fade"])
        self.assertIn("Provjerenih objava: 10. Na X-u više nije dostupno: 2. Dan kasnije u minusu: 1 od 2", hr["deleted"])
        self.assertIn("(tokena: 11, objava: 18)", hr["power"])
        self.assertIn("+2,1 % prema uobičajenom kretanju", hr["power"])
        en = dict(KP.reasons(d, "en"))
        self.assertIn("3 of 13 measured (one call per token), roughly 8–50%", en["hit"])
        self.assertIn("the whole plus comes from one hit", en["nobest"])
        self.assertIn("No longer available on X: 2", en["deleted"])
        self.assertIn("+2.1% against that token's usual move".replace("'", "&#x27;"), en["power"])

    def test_first_screen_has_the_verdict_three_numbers_and_at_most_three_reasons(self):
        d = KP.detail(self.con(), "full", NOW)
        html, _rest = KP.first_screen(d, "hr", [("calls", "svi pozivi")])
        self.assertIn("Plus nosi jedan token", html)
        self.assertIn("Prvih poziva u zadnjih 30 dana, jedan po tokenu: 16. Čisto izmjereno dan kasnije: 13, od toga 3 u "
                      "plusu nakon troška i 10 u minusu.", html)
        self.assertEqual(re.findall(r"<div><b>(\d+)</b><span>([^<]+)</span></div>", html),
                         [("16", "Pozvano"), ("13", "Izmjereno"), ("3", "U plusu")])
        self.assertLessEqual(html.count("<li"), 3)
        self.assertIn('<a href="#calls">svi pozivi</a>', html)
        d = KP.detail(self.con(), "few", NOW)
        html, rest = KP.first_screen(d, "en")
        self.assertIn("Too few measured calls", html)
        self.assertNotIn("<li", html)
        self.assertEqual(rest, [])
        self.assertEqual(re.findall(r"<div><b>(\d+)</b><span>([^<]+)</span></div>", html),
                         [("3", "Called"), ("3", "Measured"), ("3", "Up")])


def rows_of(html):
    """[(handle, row html)] of the ranked rows of the first leaderboard table (the "rising" tab)."""
    body = html.split("<tbody>")[1].split("</tbody>")[0]
    return [(m.group(1), m.group(0)) for m in re.finditer(r"<tr><td class=mut>\d+</td><td class=lbr><a href=\"[^\"]*/"
                                                          r"([A-Za-z0-9_]+)\">.*?</tr>", body)]


class Leaderboard(Base):
    def test_ordered_by_the_measured_result_with_the_number_of_calls(self):
        for path, few, word in (("/influencers", "Too few measured calls", "one token carries the plus"),
                                ("/hr/influenceri", "Premalo izmjerenih poziva", "plus nosi jedan token")):
            code, html = self.page(path)
            self.assertEqual(code, 200)
            lang = "hr" if path.startswith("/hr") else "en"
            rows = rows_of(html)
            b = KP.board(self.con())
            self.assertEqual([h for h, _r in rows], ["full", "good", "plain"])           # by result, best first
            self.assertEqual([h for h, _r in rows], KP.order(["plain", "good", "full"], b))
            for h, row in rows:
                cells = re.findall(r"<td[^>]*>(.*?)</td>", row)
                self.assertEqual(cells[2], f"<b>{KP.fmt_pct(b[h]['result'], lang, True)}</b>", h)
                self.assertEqual(cells[3], str(b[h]["n"]), h)                             # measured calls next to it
                self.assertIn(KP.fmt_range(b[h]["lo"], b[h]["hi"], lang), cells[4], h)
                self.assertIn(KP.TXT[lang]["word"][b[h]["key"]], cells[5], h)
            self.assertIn(word, rows[0][1])
            # below the minimum sample: after the table, under its label, the name only
            tail = html.split("</tbody>")[1].split("data-p=stars")[0]
            self.assertIn(few, tail)
            m = re.search(r"<a href=\"[^\"]*/few\">@few</a>", tail)
            self.assertIsNotNone(m)
            chips = tail.split("<div class=chips>")[1].split("</div>")[0]
            self.assertIsNone(re.search(r"\d\s*%|\(\d", chips), chips)                  # no number next to them
            main = html.split("<main")[1]
            for bad in ("za kopiranje", "Za kopiranje", "+15", "−20", "wilson", "Wilson"):
                self.assertNotIn(bad, main, bad)

    def test_first_line_is_the_home_page_number(self):
        # the fixture has 37 measured calls: below the home page's minimum there is no number, on both pages
        self.assertIsNone(N.kol_number(path=self.kdb))
        self.assertNotIn("id=lb-answer", self.page("/influencers")[1])
        self._clear()
        with mock.patch.object(N, "KOL_MIN_N", 1):
            k = N.kol_number(path=self.kdb)
            for path, lang in (("/influencers", "en"), ("/hr/influenceri", "hr")):
                html = self.page(path)[1]
                line = html.split("id=lb-answer")[1].split("</p>")[0]
                self.assertIn(f"<b>{N.pct(k['share'], lang)}</b> {N.T[lang]['p_kol']}", line)
                self.assertIn(N.T[lang]["p_kol_m"].format(n=N.num(k["n"], lang), d=N.day_text(k["day"], lang)), line)
        # the rows of the board are that number's rows
        b = KP.board(self.con())
        self.assertEqual((sum(s["n"] for s in b.values()), sum(s["plus"] for s in b.values())),
                         (k["n"], round(k["share"] * k["n"])))

    def test_without_the_database_the_page_still_renders(self):
        fol = KP.shared(os.path.join(self.d, "nema.db"))
        self.assertEqual((fol["by"], fol["board"], fol["low"], fol["total"]), ({}, {}, {}, None))
        self.assertEqual(public._lb_answer("en", None), "")
        self.assertEqual(public._lb_answer("hr", {"n": 3, "plus": 3, "ts": NOW}), "")     # a handful is not a number
        with mock.patch.object(public, "follow", return_value=fol):
            html = public.leaderboard("en")
        self.assertNotIn("<tbody>", html)                    # nobody has a result: every account is "too few"
        self.assertIn("Too few measured calls", html)
        self.assertIn('href="/influencer/full">@full</a>', html)
        # review 9.12.: the empty table does not say "no measured calls yet" above a list of accounts that have some
        self.assertNotIn(public.L["en"]["none"], html.split("data-p=stars")[0])
        self.assertIn("no account has enough measured calls for a result yet", html)
        with mock.patch.object(public, "follow", return_value=fol):
            hr = public.leaderboard("hr")
        self.assertNotIn(public.L["hr"]["none"], hr.split("data-p=stars")[0])
        self.assertIn("još nitko nema dovoljno izmjerenih poziva za rezultat", hr)


class Profile(Base):
    def test_two_screens_then_more(self):
        for path, lang in (("/influencer/full", "en"), ("/hr/influencer/full", "hr")):
            code, html = self.page(path)
            self.assertEqual(code, 200)
            t = KP.TXT[lang]
            main = html.split("<main")[1]
            a, b, c = main.index("id=follow"), main.index("<div class='rq rq-sc'"), main.index("<details class=fp-more id=more>")
            self.assertLess(a, b)                                        # first screen, then the chart, then "Više"
            self.assertLess(b, c)
            first = main[a:b]
            self.assertIn(t["title"]["jedan_token"], first)
            self.assertEqual(re.findall(r"<div><b>(\d+)</b><span>([^<]+)</span></div>", first),
                             [("16", t["tiles"][0]), ("13", t["tiles"][1]), ("3", t["tiles"][2])])
            self.assertEqual(re.findall(r"<li data-st=(\w+)>", first), ["nobest", "fade", "power"])
            # all six statistics are in the HTML: three on the first screen, three under "Brojke" inside "Više"
            more = main[c:main.index("</details>", main.rindex("id=method"))]
            self.assertEqual(sorted(re.findall(r"<li data-st=(\w+)>", main)), sorted(KP.STATS))
            self.assertEqual(sorted(re.findall(r"<li data-st=(\w+)>", more.split("id=numbers")[1].split("</ul>")[0])),
                             ["deleted", "hit", "late"])
            # everything the page had before is under "Više", in the same HTML
            for anchor in ("id=numbers", "id=calls", "id=together", "id=method"):
                self.assertIn(anchor, more, anchor)
            self.assertIn("rq-sim", more)                                 # the simulator
            self.assertIn("FAQPage", html)
            for bad in ("za kopiranje", "copy trading", "wilson", "Wilson"):
                self.assertNotIn(bad, main, bad)
            self.assertNotIn("noindex", html.split("</head>")[0])
            # who they call with: public profiles only, with the number of shared tokens
            tog = more.split("id=together")[1].split("</div>")[0]
            self.assertIn(f"/{'hr/' if lang == 'hr' else ''}influencer/plain\">@plain (2)</a>", tog)

    def test_questions_inside_more_keep_the_closed_sign(self):
        # review 9.12.: the site rule "details[open] summary:after" also matched the questions nested in the open "Više"
        # block, so every closed question showed the open sign; a closed nested question shows "+" again
        html = self.page("/influencer/full")[1]
        main = html.split("<main")[1]
        self.assertIn("<details><summary>", main[main.index("<details class=fp-more id=more>"):])
        self.assertIn('details[open] summary:after{content:"–"}', html)
        self.assertIn('details.fp-more[open] details:not([open])>summary::after{content:"+"}', html)

    def test_deleted_calls_are_hollow_dots(self):
        html = self.page("/influencer/full")[1]
        svg = html.split("<div class='rq rq-sc'")[1].split("</svg>")[0]
        dots = re.findall(r"<circle[^>]*>", svg)
        gone = [d for d in dots if "data-del=1" in d]
        self.assertEqual(len(dots), 14)                # one dot per clean first call ever measured (13 + the old one)
        self.assertEqual(len(gone), 2)                 # FU00 and FU08 are no longer on X
        self.assertEqual(re.findall(r"<title>[^<]*(FU\d\d)[^<]* · post gone from X</title>", svg), ["FU08", "FU00"])
        self.assertIn("including those older than the last 30 days", html)   # the first screen counts 30 days
        for d in gone:
            self.assertIn("fill='none'", d)
            self.assertIn("stroke=", d)
        for d in dots:
            if d not in gone:
                self.assertNotIn("fill='none'", d)
        self.assertIn("hollow dot: the post later disappeared from X (2)", html)
        hr = self.page("/hr/influencer/full")[1]
        self.assertIn("prazna točka: objava je kasnije nestala s X-a", hr)
        # an account with no deleted call: the same chart as before, no hollow dot, no legend line
        plain = self.page("/influencer/plain")[1]
        self.assertNotIn("data-del=1", plain)
        self.assertNotIn("hollow dot", plain)

    def test_a_statistic_without_data_is_absent(self):
        html = self.page("/influencer/plain")[1]
        self.assertEqual(sorted(re.findall(r"<li data-st=(\w+)>", html)), ["hit", "nobest"])
        self.assertNotIn("id=numbers", html)                              # nothing left for "Brojke"
        for word in ("No longer available on X", "Minute-measured", "against that token"):
            self.assertNotIn(word, html, word)
        few = self.page("/influencer/few")[1]
        first = few.split("id=follow")[1].split("<div class='rq rq-sc'")[0].split("<details")[0]
        self.assertIn("Too few measured calls", first)
        self.assertNotIn("<li data-st=", few)
        self.assertNotIn("%", re.sub(r"<[^>]+>", " ", first))            # no percentage from three calls
        self.assertIn("noindex", few.split("</head>")[0])                 # as before: thin profiles stay out

    def test_scatter_without_deleted_points_is_unchanged(self):
        from ui import bogatije as B
        pts = [{"ts": NOW - (3 + i) * D, "r24h": 0.1 * (i - 2), "r1h": 0.0, "sym": f"S{i}"} for i in range(5)]
        plain = B.scatter("t", pts, "en")
        self.assertNotIn("data-del", plain)
        self.assertNotIn("fill='none'", plain)
        self.assertEqual(B.scatter("t", [dict(p, deleted=False) for p in pts], "en"), plain)
        self.assertEqual(B.scatter("t", [dict(p, deleted=False) for p in pts], "en", gone=("x ({n})", "y")), plain)
        marked = B.scatter("t", [dict(p, deleted=(i == 1)) for i, p in enumerate(pts)], "en", gone=("gone ({n})", "gone"))
        self.assertEqual(marked.count("data-del=1"), 1)
        self.assertIn("gone (1)", marked)

    def test_no_wallet_address_and_no_window_comparison(self):
        for path in ("/influencer/full", "/hr/influencer/full", "/influencers", "/hr/influenceri"):
            html = self.page(path)[1]
            main = re.sub(r"<script.*?</script>", "", html.split("<main")[1], flags=re.S)
            text = re.sub(r"<[^>]+>", " ", main)
            for token in set(re.findall(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b", text)):
                self.fail(f"an address-like string in the text of {path}: {token}")
            for bad in ("earlier 30", "prethodnih 30", "previous 30"):
                self.assertNotIn(bad, text, bad)


class Api(Base):
    def test_influencer_answer_carries_the_page_numbers(self):
        from ui import javniapi as A
        code, out = A.influencer_result("@Full")
        self.assertEqual(code, 200)
        f = out["following_first_calls"]
        s = KP.board(self.con())["full"]
        self.assertEqual((f["window_days"], f["first_calls"], f["measured_calls"], f["up_a_day_later"]), (30, 16, 13, 3))
        self.assertEqual(f["verdict"], "one_token_carries_the_plus")
        self.assertEqual(f["result_after_cost"], round(s["result"], 3))
        self.assertEqual(f["result_after_cost_without_best_token"], round(s["nobest"], 3))
        self.assertEqual(f["up_a_day_later_share"], round(3 / 13, 3))
        self.assertEqual(f["up_a_day_later_share_range"], [round(s["lo"], 3), round(s["hi"], 3)])
        self.assertEqual((f["early_share"], f["calls_with_known_price_before"]), (0.875, 8))
        self.assertEqual(f["fade"], {"minute_measured_calls": 6, "rose_in_first_hour": 4, "typical_minutes_to_rise": 5.5,
                                     "below_post_price_after_1h": 3})
        self.assertEqual((f["checked_posts"], f["deleted_posts"]), (10, 2))
        self.assertEqual(f["call_power"], {"move_24h_vs_usual": 0.021, "posts": 18, "tokens": 11})
        # the fields the answer had before are unchanged
        for k in ("handle", "measured_calls", "enough_data", "price_up_after_1h_share", "median_24h_return",
                  "fell_90pct_share", "vs_median_account", "measured_since", "note"):
            self.assertIn(k, out)
        txt = json.dumps(out).lower()
        for bad in ("score", "weight", "threshold", "wilson", "copy", "wallet"):
            self.assertNotIn(bad, txt, bad)

    def test_no_data_is_null_not_zero(self):
        from ui import javniapi as A
        f = A.influencer_result("plain")[1]["following_first_calls"]
        self.assertEqual((f["measured_calls"], f["verdict"]), (11, "not_worth_following"))
        for k in ("early_share", "calls_with_known_price_before", "fade", "checked_posts", "deleted_posts", "call_power"):
            self.assertIsNone(f[k], k)
        f = A.influencer_result("few")[1]["following_first_calls"]         # below the minimum sample: counts only
        self.assertEqual((f["measured_calls"], f["up_a_day_later"], f["verdict"]), (3, 3, "too_few_measured_calls"))
        for k in ("result_after_cost", "result_after_cost_without_best_token", "up_a_day_later_share",
                  "up_a_day_later_share_range"):
            self.assertIsNone(f[k], k)

    def test_answer_is_as_before_when_the_numbers_cannot_be_read(self):
        from ui import javniapi as A
        with mock.patch.object(KP, "detail", side_effect=RuntimeError("x")):
            code, out = A.influencer_result("full")
        self.assertEqual(code, 200)
        self.assertIsNone(out["following_first_calls"])
        self.assertEqual(out["handle"], "full")
        self.assertGreater(out["measured_calls"], 0)
        self.assertEqual(A.influencer_result("botty")[0], 404)             # bots stay unknown, as before


def english(html):
    """(the segments ui/i18n_en.json does not have, the English page): an English walk with the automatic
    translation switched off, so a segment that would need a paid call in production shows up as missing."""
    from ui import i18n
    missing = []
    i18n._load()
    tok_ = i18n.LANG.set("en")
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            names = i18n._NAMES.set(i18n._names_rx(html))
            out = i18n._walk(html)
            i18n._NAMES.reset(names)
    finally:
        i18n.LANG.reset(tok_)
    return missing, out


# words of the text this package adds to the app: a segment holding one of them must be in the static dictionary
APP_WORDS = ("· izmjereno", "Čisto izmjereno", "remalo izmjerenih poziva", "dovoljno izmjerenih poziva",
             "broju izmjerenih poziva", "izmjereni rezultat", "izmjerenom rezultatu", "pratiti", "jedan token", "Prosjek po pozivu", "prvi poziv", "Prvih poziva", "Minutno",
             "Provjerenih objava", "Zove rano", "Zove kasno", "poznatom cijenom", "većim tokenima", "Poredano",
             "Rezultat", "točka", "nestala", "Prvi sat nakon poziva", "otprilike", "Najbolji izmjereni",
             "viša nakon", "niža nakon", "Zašto", "Brojke", "Pozvano", "Ljestvica ispod", "following_first_calls")


class App(Base):
    """The app: /kol is ordered by the same computation as the public leaderboard and the home page's number,
    /kol/<ime> has the two screens and everything it had before behind "Više"."""

    def board_page(self, follows=None):
        from ui import kol as ukol
        with mock.patch("ui.kol.ap_follows", return_value=follows or {}), \
                mock.patch.object(ukol, "rang_pane", lambda now=None: ""), \
                mock.patch("makroinf.web.tab_html", return_value="<p>makro</p>"), \
                mock.patch.object(ukol, "makro_sentence", lambda v=None, now=None: "Makro."):
            return ukol.page({})[1]

    def profile(self, h):
        from ui import kol as ukol
        with mock.patch("ui.kol.ap_follows", return_value={}):
            return ukol.kol_page(h, {})[1]

    def sets(self, body, days):
        """[(handle, attributes, row html)] of the lists of one period (both groups of accounts), in page order."""
        out = []
        for part in body.split("<div class=kl-set ")[1:]:
            if re.match(rf"data-g=\w+ data-d={days}[ >]", part):
                out += re.findall(r'<a class="kl-kr" href="/kol/([^"]+)"([^>]*)>(.*?)</a>', part, flags=re.S)
        return out

    def test_leaderboard_is_ordered_by_the_measured_result(self):
        from ui import kol as ukol
        body = self.board_page()
        self.assertEqual(ukol.BOARD_DEFAULT, N.KOL_DAYS)               # opens on the home page number's window
        self.assertEqual(len(re.findall(r"<div class=kl-set data-g=\w+ data-d=\d+>", body)), 1)
        self.assertIn(f"<div class=kl-set data-g=rising data-d={N.KOL_DAYS}>", body)
        rows = [r for r in self.sets(body, N.KOL_DAYS) if r[0] != "botty"]
        self.assertEqual([h for h, _a, _r in rows], ["full", "good", "plain", "few"])
        b = KP.board(self.con(), NOW)
        for h, attrs, row in rows[:3]:
            s = b[h]
            self.assertIn(f'data-res="{round(s["result"], 4)}"', attrs)
            self.assertIn(f'data-sh="{round(s["share"], 4)}" data-n="{s["n"]}"', attrs)
            self.assertIn(f"<span>{KP.TXT['hr']['word'][s['key']]}</span>", row)
            self.assertIn(f"· izmjereno {s['n']} · u plusu ", row)
            self.assertIn("otprilike " + KP.fmt_range(s["lo"], s["hi"], "hr"), row)
        self.assertRegex(rows[0][2], r'<span class="c1 pos">\+46 %</span>')      # the result, after cost
        self.assertRegex(rows[2][2], r'<span class="c1 neg">−30 %</span>')
        # below the minimum sample: listed after, labelled, without a number
        h, attrs, row = rows[3]
        self.assertEqual(attrs.strip(), "")
        self.assertIn("<span>premalo izmjerenih poziva</span>", row)
        self.assertNotIn("izmjereno", row)
        self.assertIn('<span class="c1 mut">–</span><span class="x c2 mut">–</span><span class="x n">–</span>', row)
        shown = body[body.index(f"<div class=kl-set data-g=rising data-d={N.KOL_DAYS}>"):]
        self.assertLess(shown.index('href="/kol/plain"'), shown.index("<b>Premalo izmjerenih poziva</b> · ne rangiraju se"))
        self.assertLess(shown.index("<b>Premalo izmjerenih poziva</b> · ne rangiraju se"), shown.index('href="/kol/few"'))
        # columns and sort: result, share in plus, measured calls; no threshold, no method name, no second verdict
        ljestvica = body[body.index("data-pane=ljestvica"):body.index("data-pane=makro")]
        for want in ("<span>Rezultat</span><span class=d>U plusu</span><span class=d>Izmjereno</span>",
                     '<option value="res" selected>Poredano po rezultatu</option>',
                     '<option value="sh">Poredano po udjelu u plusu</option>',
                     '<option value="n">Poredano po broju izmjerenih poziva</option>'):
            self.assertIn(want, ljestvica)
        for bad in ("prije stopa", "Wilson", "data-h1", "Ocjena", "drži se", "samo brzo", "za kopiranje"):
            self.assertNotIn(bad, ljestvica, bad)
        self.assertIn("so.value", body)                                # the sort reads the row's data-<value>

    def test_leaderboard_rows_add_up_to_the_first_line(self):
        """The page's first line is ui/naslovnica.kol_number; the rows under it are the same calls per account."""
        from ui import kol as ukol
        with mock.patch.object(N, "KOL_MIN_N", 1):
            k = N.kol_number(NOW, self.kdb)
            body = self.board_page()
        self.assertIn('class="kl-ans"', body)
        kols = [{"handle": h, "s": {}} for h in ("full", "plain", "good", "few", "botty")]
        ranked, few = ukol.board(kols, {}, fol=KP.board(self.con(), NOW))
        self.assertEqual([r["k"]["handle"] for r in ranked], ["full", "good", "plain"])
        self.assertEqual([r["k"]["handle"] for r in few], ["few"])     # the bot has no measured call: not listed
        rows = ranked + few
        self.assertEqual(sum(r["f"]["n"] for r in rows), k["n"])
        self.assertAlmostEqual(sum(r["f"]["plus"] for r in rows) / k["n"], k["share"])
        self.assertEqual([r["k"]["handle"] for r in ranked],
                         [h for h in KP.order(["few", "plain", "good", "full"], KP.board(self.con(), NOW)) if h != "few"])

    def test_hero_is_the_best_result_that_holds_without_the_best_token(self):
        from ui import kol as ukol
        # 25.12.: an account with few measured calls is on the list but never on top as a proof
        self.assertNotIn("Najbolji koga se isplatilo pratiti", self.board_page(follows={"good": "kol"}))
        with mock.patch.object(ukol, "HERO_MIN", 1):
            body = self.board_page(follows={"good": "kol"})
        hero = body[body.index("data-pane=ljestvica"):body.index("<div class=kl-ctl>")]
        self.assertIn("Najbolji koga se isplatilo pratiti", hero)
        self.assertIn("@good", hero)                                   # @full is first, but one token carries its plus
        self.assertNotIn("@full", hero)
        self.assertIn("<span>isplatilo se pratiti</span>", hero)
        self.assertIn("<span class=adm-only> · Autopilot ga prati</span>", hero)
        self.assertIn("a i bez najboljeg tokena", hero)
        self.assertNotIn("prije stopa", hero)
        with mock.patch.object(KP, "rows", side_effect=RuntimeError("x")):     # the results cannot be read
            body = self.board_page()
        self.assertIn("Još nema presude", body)
        self.assertNotIn("data-res", body)
        self.assertIn("<span>premalo izmjerenih poziva</span>", body)

    def test_profile_two_screens_then_more(self):
        body = self.profile("full")
        cut = body.index("<details class=kl-vise")
        two, more = body[:cut], body[cut:]
        self.assertIn('<div class="ms-panel ms-verdict kl-fp" id=pracenje>', two)
        self.assertIn("<span>Plus nosi jedan token</span>", two)
        tiles = re.findall(r"<div><b>(\d+)</b><span>(\w+(?: \w+)?)</span></div>", two)
        self.assertEqual(tiles, [("16", "Pozvano"), ("13", "Izmjereno"), ("3", "U plusu")])
        self.assertEqual(len(re.findall(r"<li data-st=\w+>", two)), 3)
        self.assertIn("rq rq-sc", two)                                 # the second screen: the chart of first calls
        self.assertEqual(two.count("<circle "), 14)
        self.assertEqual(two.count("data-del=1"), 2)                   # posts gone from X: hollow dots
        self.assertEqual(two.count("class='rq "), 1)                   # one chart
        for bad in ("prije stopa", "Nakon 60 min", "Wilson", "kopir"):
            self.assertNotIn(bad, two, bad)
        # everything the profile had is behind "Više", in the same HTML; the other statistics are under "Brojke"
        self.assertIn("<summary><span>Više<small>", more)
        self.assertEqual(sorted(re.findall(r"data-st=(\w+)", body)), sorted(KP.STATS))
        self.assertEqual(len(re.findall(r"<li data-st=\w+>", more)), 3)
        self.assertIn('id="brojke"', more)
        for old in ("Prvi sat nakon poziva · zadnjih 14 dana", "Nakon 60 min", "Nakon 24 h", "10 $ u svaki poziv",
                    "Stižemo li ga", "Autopilot ga ne prati", "Zadnji pozivi", "Više o njemu", "/kol/full/vise#ocjena"):
            self.assertIn(old, more, old)
        self.assertNotIn("Presuda za zadnjih", body)                   # one thing on the page is called the verdict
        self.assertTrue(more.rstrip().endswith("</div>"))
        self.assertNotIn(tok("LUCKY"), re.sub(r'href="[^"]*"', "", two))   # symbols, never an address in the text

    def test_profile_shows_only_the_statistics_that_have_data(self):
        body = self.profile("plain")
        self.assertEqual(re.findall(r"data-st=(\w+)", body), ["nobest", "hit"])
        self.assertNotIn('id="brojke"', body)
        self.assertIn("<span>Ne isplati se pratiti</span>", body)
        body = self.profile("few")                                     # below the minimum sample: counts only
        two = body[:body.index("<details class=kl-vise")]
        self.assertIn("<span>Premalo izmjerenih poziva</span>", two)
        self.assertEqual(re.findall(r"data-st=(\w+)", body), [])
        self.assertNotIn("%", re.sub(r"<style>.*?</style>|<script>.*?</script>|<svg.*?</svg>|<span class=rq-yl.*?</span>", "",
                                     two[two.index("id=pracenje"):two.index("rq rq-sc")], flags=re.S))

    def test_profile_is_as_it_was_without_the_first_screen(self):
        full = self.profile("full")
        for h in ("botty", "full"):
            with mock.patch.object(KP, "detail", side_effect=RuntimeError("x")):
                body = self.profile(h)
            self.assertNotIn("id=pracenje", body, h)
            self.assertNotIn("kl-vise id=ostalo", body, h)
            self.assertIn("Presuda za zadnjih 14 dana", body, h)
            self.assertIn("Nakon 60 min", body, h)
        # with the first screen the old content is the same HTML, only inside "Više" and under its new label
        old = body[body.index("<div class=kl-g2>"):body.rindex("</div>")]
        self.assertIn(old.replace("Presuda za zadnjih 14 dana", "Prvi sat nakon poziva · zadnjih 14 dana"), full)
        self.assertNotIn("id=pracenje", self.profile("botty"))         # a bot never gets the first screen

    def test_new_app_text_is_in_the_english_dictionary(self):
        from ui import javniapistr, kol as ukol
        with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(raw, json.dumps(json.loads(raw), ensure_ascii=False) + "\n")     # one line, as it is kept
        with mock.patch.object(N, "KOL_MIN_N", 1), mock.patch.object(ukol, "HERO_MIN", 1):   # the first line, its reasons, the top
            pages = [self.board_page(follows={"good": "kol"})]
        self.assertIn("class=kl-why", pages[0])
        pages += [self.profile("full"), self.profile("plain"), self.profile("few")]
        with mock.patch.object(KP, "rows", side_effect=RuntimeError("x")):
            pages.append(self.board_page())
        # every sentence of the profile, whatever the account's numbers are
        for key in ("sent", "sent0", "sent_none", "hit", "nobest_flip", "nobest_plus", "nobest_minus", "late_kasno",
                    "late_rano", "late_rano0", "late_mid", "fade", "fade0", "del_los", "del_some", "del_none", "power"):
            names = re.findall(r"\{(\w+)\}", KP.TXT["hr"][key])
            pages.append("<li>" + KP.say("hr", key, wrap=ukol._n, **{n: "7" for n in names}) + "</li>")
        for i, html in enumerate(pages):
            missing, out = english(html)
            self.assertEqual([k for k in missing if any(w in k for w in APP_WORDS)], [], i)
        _m, out = english(pages[0])
        for want in ("Best account it paid to follow", "Ordered by result", "<span>paid to follow</span>", "roughly ",
                     "Too few measured calls", "The leaderboard below orders accounts by that same measurement"):
            self.assertIn(want, out, want)
        _m, out = english(pages[1])
        for want in ("<span>One token carries the plus</span>", "the whole plus comes from one hit",
                     "First calls: the result a day later", "hollow dot: the post later disappeared from X (2)",
                     'title="post gone from X"', "More<small>"):
            self.assertIn(want, out, want)
        row = re.search(r"<tr><td><code>following_first_calls</code></td>.*?</tr>", javniapistr.DOCS, flags=re.S)
        missing, out = english(row.group(0))
        self.assertEqual(missing, [])
        self.assertIn("A value we do not have is null, not zero.", out)


if __name__ == "__main__":
    unittest.main()
