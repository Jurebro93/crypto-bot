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
    @plain: 11 clean calls, nothing else (no price before the post, no re-check, no minute path, no call power).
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
    for i in range(11):
        call(con, f"p{i}", tok(f"PL{i:02d}"), "plain", NOW - (3 + i) * D, r24=0.1 if i % 2 else -0.6)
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


if __name__ == "__main__":
    unittest.main()
