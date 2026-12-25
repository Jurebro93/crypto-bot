"""14.12. (val 2, x-dubina): the weekly rule which X accounts are read in depth (kol/dubina_x.py), the date-gated
timeline list and its ceiling (kol/collect.py), the search and push-rule switches (run_kol.py) and the order of the
token search (veliki/moc.py). Synthetic SQLite in temp dirs, fake `get`, no network."""
import calendar
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import collect, dubina_x, store  # noqa: E402

DAY, H = 86400, 3600
NOW = calendar.timegm((2026, 12, 24, 12, 0, 0))     # Thursday, ISO week 2026-W52, after primijeni_od
PRIJE = calendar.timegm((2026, 12, 22, 12, 0, 0))   # one day before primijeni_od (Europe/Zagreb)
TL = {"every_h": 1, "kols": 400, "core": 3, "min_calls": 1, "min_followers": 10 ** 9, "refresh_d": 1, "max_items": 10}


def KONFIG():
    with open(os.path.join(ROOT, "kol", "config.json")) as f:
        return json.load(f)


def cfg(**dx):
    d = dict(dubina_x.DEFAULT, najmanje=0, cilj=5, najvise=7)
    d.update(dx)
    return {"timeline": dict(TL), "timeline_twapi": {"every_min": 120, "per_query": 10, "daily_usd": 3.2,
                                                     "reserve_usd": 0.5, "burst_usd": 0.03, "tjedno_d": 7,
                                                     "dubina_dan_usd": 0.75}, "dubina_x": d}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = store.connect(os.path.join(self.tmp.name, "kol.db"))
        self.addCleanup(self.con.close)
        self.moc = os.path.join(self.tmp.name, "moc.db")
        env = mock.patch.dict(os.environ, {"MOC_DB": self.moc, "DATA_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for p in (mock.patch("usage.meter.record"), mock.patch("kol.discover.list_stars", return_value=[]),
                  mock.patch("kol.shillers.x_handles", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        self.lines = []
        self.n = 0

    def kol(self, h, score=50, bot=0, lo=None, first_seen=None):
        self.con.execute("INSERT OR REPLACE INTO kols (handle, score, stats, bot, first_seen) VALUES (?,?,?,?,?)",
                         (h, score, json.dumps({} if lo is None else {"score_lo": lo}), bot, first_seen))

    def call(self, h, token, ts, measured=True, source="kol_timeline"):
        self.n += 1
        self.con.execute("INSERT INTO calls (tweet_id, handle, token, ts, kind, source, max24, r24h, pre2h) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (f"t{self.n}", h, token, int(ts), "call", source,
                                                        0.5 if measured else None, 0.2 if measured else None, 0.0))

    def prvi(self, h, n, now=NOW):
        """n measured first calls of `h` inside the public leaderboard's window."""
        for i in range(n):
            self.call(h, f"{h}-tok{i}-{now}", now - 3 * DAY - i * H)   # a new token each time: a FIRST call

    def odluci(self, c, now=NOW, duboki=(("M1", "M2", "M3"), 100), prati=({}, {})):
        return dubina_x.odluci(self.con, c, now=now, log=self.lines.append, duboki=duboki, prati=prati)

    def red(self, h):
        r = self.con.execute("SELECT status, kod, promasaja, puta, do_ts, razlog, x FROM dubina_x WHERE handle = ?",
                             (h.lower(),)).fetchone()
        return r and dict(zip(("status", "kod", "promasaja", "puta", "do_ts", "razlog", "x"), r))

    def clanovi(self):
        return [h for (h,) in self.con.execute("SELECT handle FROM dubina_x WHERE status = 'u_dubini' ORDER BY rang")]

    def moc_posts(self, rows):
        con = sqlite3.connect(self.moc)
        con.execute("CREATE TABLE IF NOT EXISTS posts (id TEXT PRIMARY KEY, handle TEXT, ts INTEGER, text TEXT, "
                    "likes INTEGER, retweets INTEGER, views INTEGER, followers INTEGER, token TEXT, fetched_ts INTEGER)")
        for i, (h, tok, ts) in enumerate(rows):
            con.execute("INSERT INTO posts (id, handle, ts, token) VALUES (?,?,?,?)", (f"p{h}{i}{ts}", h, int(ts), tok))
        con.commit()
        con.close()


class Odluka(Base):
    def test_measured_first_calls_and_deep_set_posts(self):
        self.prvi("Deset", 10)
        self.prvi("devet", 9)
        self.kol("Deset")
        # 3 token-days on two deep-set tokens: one from kol.db, two from the token search
        self.call("dvaTokena", "M1", NOW - 2 * DAY, measured=False)
        self.moc_posts([("dvaTokena", "M2", NOW - 3 * DAY), ("dvaTokena", "M2", NOW - 4 * DAY),
                        # 3 token-days on ONE token: a project's own account, does not pass
                        ("jedanToken", "M1", NOW - 1 * DAY), ("jedanToken", "M1", NOW - 2 * DAY),
                        ("jedanToken", "M1", NOW - 3 * DAY),
                        ("botko", "M1", NOW - 1 * DAY), ("botko", "M2", NOW - 2 * DAY), ("botko", "M3", NOW - 3 * DAY),
                        ("izvan", "NEKI", NOW - DAY), ("izvan", "DRUGI", NOW - 2 * DAY), ("izvan", "TRECI", NOW - 3 * DAY),
                        ("star", "M1", NOW - 40 * DAY), ("star", "M2", NOW - 41 * DAY), ("star", "M3", NOW - 42 * DAY)])
        self.kol("botko", bot=1)
        out = self.odluci(cfg())
        self.assertEqual(self.clanovi(), ["deset", "dvatokena"])
        self.assertEqual((self.red("Deset")["kod"], self.red("Deset")["x"]), ("prvi_pozivi", "Deset"))
        self.assertEqual(self.red("dvaTokena")["kod"], "duboki_tokeni")
        for h in ("devet", "jedanToken", "botko", "izvan", "star"):
            self.assertIsNone(self.red(h), h)
        self.assertEqual((out["u_dubini"], out["po_kodu"]), (2, {"prvi_pozivi": 1, "duboki_tokeni": 1}))
        self.assertIn("tjedna odluka 2026-W52: 2 u dubini (prati 0, prvi pozivi 1, duboki tokeni 1, dopuna 0)",
                      self.lines[-1])
        self.assertEqual(self.con.execute("SELECT tjedan, u_dubini FROM dubina_x_odluke").fetchall(), [("2026-W52", 2)])

    def test_two_spellings_of_one_account_are_summed(self):
        self.prvi("Isti", 6)
        self.prvi("isti", 5)
        self.odluci(cfg())
        self.assertEqual(self.clanovi(), ["isti"])

    def test_caps_b_stops_at_cilj_a_at_najvise_and_padding(self):
        for i in range(9):
            self.prvi(f"a{i}", 10 + i)                    # nine pass A, najvise is 7
        self.moc_posts([(f"b{i}", m, NOW - (j + 1) * DAY) for i in range(3) for j, m in enumerate(("M1", "M2", "M3"))])
        self.odluci(cfg())
        self.assertEqual(self.clanovi(), [f"a{i}" for i in range(8, 1, -1)])   # the 7 largest; B found no place
        # a smaller A group: B fills up to cilj (5), padding reaches najmanje and goes again when the rule suffices
        self.setUp()
        for i in range(3):
            self.prvi(f"a{i}", 10 + i)
        self.moc_posts([(f"b{i}", m, NOW - (j + 1) * DAY - k * DAY) for i in range(4) for j, m in
                        enumerate(("M1", "M2", "M3")) for k in range(i + 1)])
        for h, lo in (("pad1", 90), ("pad2", 80), ("pad3", 70), ("rugko", 99), ("botko", 98)):
            self.kol(h, lo=lo, bot=1 if h == "botko" else 0)
        self.con.execute("UPDATE kols SET stats = ? WHERE handle = 'rugko'", (json.dumps({"rugger": True, "score_lo": 99}),))
        self.kol("bezocjene", score=None)
        self.odluci(cfg(najmanje=7))
        self.assertEqual(self.clanovi(), ["a2", "a1", "a0", "b3", "b2", "pad1", "pad2"])
        self.assertEqual(self.red("pad1")["kod"], "jezgra")
        self.prvi("a9", 12, now=NOW + 7 * DAY)
        self.prvi("a8", 11, now=NOW + 7 * DAY)
        for i in range(3):
            self.prvi(f"a{i}", 10 + i, now=NOW + 7 * DAY)
        self.moc_posts([(f"b{i}", m, NOW + 6 * DAY - j * DAY) for i in (2, 3) for j, m in enumerate(("M1", "M2", "M3"))])
        self.odluci(cfg(najmanje=7), now=NOW + 7 * DAY)
        self.assertEqual(sorted(self.clanovi()), ["a0", "a1", "a2", "a8", "a9", "b2", "b3"])
        self.assertEqual((self.red("pad1")["status"], self.red("pad1")["kod"]), ("tjedno", "ispod_praga"))

    def test_leaving_after_two_misses_and_returning(self):
        self.prvi("stalni", 10)
        self.prvi("pada", 10)
        self.odluci(cfg())
        calls0 = self.con.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        t1 = NOW + 30 * DAY                                  # "pada" has no call in the window any more
        self.prvi("stalni", 10, now=t1)
        self.odluci(cfg(), now=t1)
        self.assertEqual((self.red("pada")["status"], self.red("pada")["promasaja"]), ("u_dubini", 1))
        t2 = t1 + 7 * DAY
        self.prvi("stalni", 10, now=t2)
        self.odluci(cfg(), now=t2)
        r = self.red("pada")
        self.assertEqual((r["status"], r["kod"], r["do_ts"], r["puta"]), ("tjedno", "ispod_praga", t2, 1))
        self.assertIn("vraća se sam", r["razlog"])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM calls").fetchone()[0], calls0 + 20)   # nothing removed
        self.assertEqual(dubina_x.skup(os.path.join(self.tmp.name, "kol.db"))[0]["handle"], "stalni")
        self.assertEqual(len(dubina_x.skup(os.path.join(self.tmp.name, "kol.db"), svi=True)), 2)
        t3 = t2 + 7 * DAY
        self.prvi("pada", 10, now=t3)
        self.prvi("stalni", 10, now=t3)
        self.odluci(cfg(), now=t3)
        r = self.red("pada")
        self.assertEqual((r["status"], r["puta"], r["promasaja"], r["do_ts"]), ("u_dubini", 2, 0, t2))

    def test_the_cap_never_removes_a_member(self):
        for i in range(7):
            self.prvi(f"a{i}", 10)
        self.odluci(cfg())
        t1 = NOW + 7 * DAY
        for i in range(7):
            self.prvi(f"a{i}", 10, now=t1)
        for i in range(4):
            self.prvi(f"veci{i}", 20, now=t1)
        self.odluci(cfg(), now=t1)
        self.assertEqual(sorted(self.clanovi()), [f"a{i}" for i in range(7)])

    def test_postponed_not_due_and_one_miss_a_week(self):
        self.prvi("a", 10)
        self.assertIsNone(self.odluci(cfg(), duboki=((), 0)))             # empty deep set: nothing written
        self.assertIn("duboki skup tokena je prazan", self.lines[-1])
        self.assertIsNone(self.con.execute("SELECT 1 FROM sqlite_master WHERE name = 'dubina_x'").fetchone())
        self.assertEqual(dubina_x.skup(os.path.join(self.tmp.name, "kol.db")), [])
        self.assertTrue(self.odluci(cfg()))
        self.assertIsNone(self.odluci(cfg(), now=NOW + H))                 # same ISO week, same deep set
        n = len(self.lines)
        dubina_x.odluci(self.con, cfg(), now=NOW + H, log=self.lines.append, duboki=(("M1",), 100), javi_nije=True)
        self.assertIn("nije na redu (odluka tjedna 2026-W52 postoji)", self.lines[n])
        # an existing set and no measured first call to read (database error -> {}): postponed, set unchanged
        with mock.patch("ui.kolprati.rows", return_value={}):
            self.assertIsNone(self.odluci(cfg(), now=NOW + 7 * DAY))
        self.assertIn("nema izmjerenih prvih poziva", self.lines[-1])
        self.assertEqual(self.clanovi(), ["a"])
        self.assertIsNone(self.odluci(cfg(), now=NOW + 7 * DAY, duboki=((), 0)))
        self.assertEqual(self.clanovi(), ["a"])
        # next week "a" fails once; a newer decision of the deep set in the SAME week is due, but adds no miss
        t1 = NOW + 30 * DAY
        self.prvi("novi", 10, now=t1)
        self.assertTrue(self.odluci(cfg(), now=t1, duboki=(("M1",), 100)))
        self.assertEqual(self.red("a")["promasaja"], 1)
        self.assertTrue(self.odluci(cfg(), now=t1 + H, duboki=(("M1",), 200)))
        self.assertEqual((self.red("a")["status"], self.red("a")["promasaja"]), ("u_dubini", 1))
        self.assertIsNone(self.odluci(cfg(), now=t1 + 2 * H, duboki=(("M1",), 200)))

    def test_a_flagged_bot_leaves_at_once(self):
        self.prvi("postao_bot", 10)
        self.prvi("ok", 10)
        self.odluci(cfg())
        self.kol("postao_bot", bot=1)
        t1 = NOW + 7 * DAY
        self.prvi("ok", 10, now=t1)
        with mock.patch("ui.kolprati.rows", return_value={"ok": [0] * 10, "postao_bot": [0] * 10}):
            self.odluci(cfg(), now=t1)
        r = self.red("postao_bot")
        self.assertEqual((r["status"], r["kod"], r["razlog"], r["do_ts"]), ("tjedno", "bot", "označen kao bot", t1))

    def test_follows_real_money_always_others_while_places_last(self):
        for i in range(6):
            self.prvi(f"a{i}", 10 + i)
        self.kol("PraviDva")
        self.kol("botprati", bot=1)
        pravi = {"pravi1", "PraviDva", "botprati", "tg:kanal", "w:adresa"}
        svi = pravi | {"igrac1", "igrac2", "igrac3"}
        self.prvi("igrac2", 4)                                 # more measured calls: first among the other follows
        out = self.odluci(cfg(), prati=(pravi, svi))
        self.assertEqual(self.clanovi()[:2], ["pravi1", "pravidva"])     # real-money follows first, never cut
        self.assertEqual(self.clanovi()[2:], ["a5", "a4", "a3", "a2", "a1"])   # then the rule, up to najvise (7)
        self.assertEqual(self.red("pravidva")["x"], "PraviDva")
        for h in ("botprati", "tg:kanal", "w:adresa", "igrac1", "igrac2", "igrac3"):
            self.assertIsNone(self.red(h), h)
        self.assertEqual(out["pracenih_izvan"], 3)
        self.assertIn("praćenih izvan dubine 3", self.lines[-1])
        self.setUp()
        for i in range(5):
            self.prvi(f"a{i}", 10 + i)
        self.prvi("igrac2", 4)
        out = self.odluci(cfg(), prati=(set(), {"igrac1", "igrac2", "igrac3"}))
        self.assertEqual(self.clanovi()[-2:], ["igrac2", "igrac1"])      # two places left under najvise
        self.assertEqual((self.red("igrac2")["kod"], out["pracenih_izvan"]), ("prati", 1))

    def test_a_failed_write_keeps_the_stored_set(self):
        self.prvi("a", 10)
        self.odluci(cfg())
        prije = self.con.execute("SELECT * FROM dubina_x").fetchall()
        t1 = NOW + 7 * DAY
        self.prvi("b", 10, now=t1)
        with mock.patch.object(dubina_x.json, "dumps", side_effect=RuntimeError("disk")):
            self.assertIsNone(self.odluci(cfg(), now=t1))
        self.assertIn("odluka nije uspjela (RuntimeError", self.lines[-1])
        self.assertEqual(self.con.execute("SELECT * FROM dubina_x").fetchall(), prije)
        self.assertEqual(json.loads(self.con.execute("SELECT value FROM kv WHERE key = 'dubina_x'").fetchone()[0])["tjedan"],
                         "2026-W52")
        import run_kol
        with mock.patch.object(dubina_x, "odluci", side_effect=RuntimeError("x")), \
                mock.patch.object(sys, "stderr", new=mock.Mock()):
            self.assertIsNone(run_kol.cmd_dubina_x(None, self.con, cfg()))

    def test_a_leaving_member_is_not_padded_back_in_the_same_decision(self):
        # 21.12. (review 1-XD-B1): the row was written twice and the set ended one short of the decision line
        self.prvi("alfa", 12)
        self.prvi("beta", 12)
        self.kol("alfa", lo=99)                               # the best padding candidate by score
        for i in range(6):
            self.kol(f"pad{i}", lo=90 - i)
        c = cfg(najmanje=5)
        self.odluci(c)
        for k in (1, 2):                                      # two weekly decisions without a first call of alfa
            t = NOW + 30 * DAY + k * 7 * DAY
            self.prvi("beta", 12, now=t)
            out = self.odluci(c, now=t)
        self.assertEqual((self.red("alfa")["status"], self.red("alfa")["kod"]), ("tjedno", "ispod_praga"))
        self.assertEqual(len(self.clanovi()), out["u_dubini"])
        self.assertEqual(sorted(self.clanovi()), ["beta", "pad0", "pad1", "pad2", "pad3"])
        self.assertEqual((out["u_dubini"], out["izasli"], out["po_kodu"]["jezgra"]), (5, 1, 4))

    def test_padding_counts_accounts_not_spellings(self):
        # 21.12. (review 1-XD-B3, 0-XD-3): Foo and foo are one account and take one place, with the better score
        for h, lo in (("Foo", 80), ("foo", 90), ("Bar", 50), ("Baz", 40), ("Qux", 30)):
            self.kol(h, lo=lo)
        self.prvi("clan", 10)
        self.kol("CLAN")                                      # a member's spelling still comes from kols
        out = self.odluci(cfg(najmanje=4))
        self.assertEqual(self.clanovi(), ["clan", "bar", "baz", "foo"])       # padding is listed by handle
        self.assertEqual(out["u_dubini"], 4)
        self.assertEqual([self.red(h)["x"] for h in ("clan", "foo", "bar")], ["CLAN", "foo", "Bar"])

    def test_same_week_decision_keeps_padding(self):
        # 21.12. (review 0-XD-4): a second decision in the stored ISO week: nobody leaves, padding included
        for i in range(4):
            self.kol(f"p{i}", lo=90 - 10 * i)
        self.prvi("clan", 10)
        c = cfg(najmanje=4)
        self.odluci(c)
        self.assertEqual(self.clanovi(), ["clan", "p0", "p1", "p2"])
        self.kol("p3", lo=95)                                 # now better than every padding member
        out = self.odluci(c, now=NOW + 60, duboki=(("M1", "M2", "M3"), 200))
        self.assertEqual((sorted(self.clanovi()), out["izasli"]), (["clan", "p0", "p1", "p2"], 0))
        t1 = NOW + 7 * DAY                                    # next week padding is ranked again
        self.prvi("clan", 10, now=t1)
        self.odluci(c, now=t1, duboki=(("M1", "M2", "M3"), 200))
        self.assertEqual(sorted(self.clanovi()), ["clan", "p0", "p1", "p3"])
        self.assertEqual(self.red("p2")["status"], "tjedno")

    def test_switch_off_stops_the_decision_and_a_failed_attempt_waits(self):
        # 21.12. (review 1-XD-B4)
        self.prvi("a", 10)
        self.con.commit()
        n = len(self.lines)
        self.assertIsNone(self.odluci(cfg(ukljuceno=False)))
        self.assertEqual(len(self.lines), n)
        self.assertIsNone(self.con.execute("SELECT 1 FROM sqlite_master WHERE name = 'dubina_x'").fetchone())
        dubina_x.odluci(self.con, cfg(ukljuceno=False), now=NOW, log=self.lines.append, duboki=(("M1",), 1),
                        javi_nije=True)
        self.assertIn("isključeno", self.lines[-1])
        # a failure after the reads: the next rounds of the night do not repeat them, a later night does
        with mock.patch.object(dubina_x, "token_dana", side_effect=RuntimeError("boom")):
            self.assertIsNone(self.odluci(cfg()))
        self.assertIn("odluka nije uspjela (RuntimeError", self.lines[-1])
        with mock.patch("ui.kolprati.rows", side_effect=AssertionError("read again")) as rows:
            self.assertIsNone(self.odluci(cfg(), now=NOW + H))
            self.assertIsNone(self.odluci(cfg(), now=NOW + 5 * H))
            self.assertFalse(rows.called)
        # the sub-command (a person asked) is not held back
        self.assertTrue(dubina_x.odluci(self.con, cfg(), now=NOW + H, log=self.lines.append,
                                        duboki=(("M1", "M2", "M3"), 100), javi_nije=True))
        # a postponed decision (no measured first call to read) waits the same way
        t1 = NOW + 7 * DAY
        with mock.patch("ui.kolprati.rows", return_value={}) as rows:
            self.assertIsNone(self.odluci(cfg(), now=t1))
            self.assertIsNone(self.odluci(cfg(), now=t1 + H))
            self.assertEqual(rows.call_count, 1)
        self.prvi("a", 10, now=t1 + 6 * H)
        self.assertTrue(self.odluci(cfg(), now=t1 + 6 * H))
        # unreadable numbers in the stored state do not fail the decision
        self.con.execute("UPDATE kv SET value = ? WHERE key = 'dubina_x'",
                         (json.dumps({"tjedan": dubina_x.tjedan(t1), "dubina_odluka_ts": "abc"}),))
        self.con.execute("UPDATE kv SET value = 'x' WHERE key = 'dubina_x_pokusaj'")
        self.assertTrue(self.odluci(cfg(), now=t1 + 7 * H))
        self.assertNotIn("nije uspjela", self.lines[-1])

    def test_the_night_step_keeps_an_earlier_steps_open_writes(self):
        # 21.12. (review 1-XD-B5): the rollback of a failed decision took another step's uncommitted rows with it
        import run_kol
        self.con.execute("INSERT INTO kv VALUES ('prior_step', 'x')")
        with mock.patch.object(dubina_x, "_duboki", return_value=(("M1",), 100)), \
                mock.patch.object(dubina_x, "token_dana", side_effect=RuntimeError("boom")), \
                mock.patch("builtins.print") as pr:
            self.assertIsNone(run_kol.cmd_dubina_x(None, self.con, cfg()))
        self.assertIn("odluka nije uspjela", pr.call_args[0][0])
        self.con.rollback()
        self.assertEqual(self.con.execute("SELECT value FROM kv WHERE key = 'prior_step'").fetchall(), [("x",)])

    def test_module_holds_no_removal_and_light_imports(self):
        with open(os.path.join(ROOT, "kol", "dubina_x.py")) as f:
            src = f.read()
        self.assertNotIn("DELETE", src)
        self.assertNotIn("DROP", src)
        top = [ln for ln in src.splitlines() if ln.startswith(("import ", "from "))]
        self.assertEqual(top, ["import datetime as dt", "import heapq", "import json", "import sqlite3", "import time"])


class Popis(Base):
    """kol/collect.timeline_handles with a decision."""

    def fixture(self):
        for h, lo in (("s1", 90), ("s2", 80), ("s3", 70), ("s4", 60)):   # today's score core is s1..s3
            self.kol(h, lo=lo, first_seen=NOW - 100 * DAY)
            self.call(h, f"{h}-x", NOW - DAY, measured=False)
        for h in ("Clan1", "clan2", "clan3", "cita6", "cita8", "nikad"):
            self.kol(h, score=None, first_seen=NOW - 100 * DAY)
            self.call(h, f"{h}-x", NOW - DAY, measured=False)
        self.con.execute("INSERT INTO watch (handle, score) VALUES ('s1', 90)")
        # 21.12. (review 1-XD-B2): SQLite allows NULL in a TEXT PRIMARY KEY; the depth branch must not fall on it
        self.con.execute("INSERT INTO kols (handle, score, stats, bot) VALUES (NULL, 1, '{}', 1)")
        for h, d in (("cita6", 6), ("cita8", 8), ("s4", 6), ("zvijezda3", 3), ("zvijezda9", 9)):
            self.con.execute("INSERT INTO searches (target, kind, last_ts) VALUES (?, 'timeline_kol', ?)",
                             (f"tl:{h}", NOW - d * DAY))
        self.con.commit()

    def decide(self, members=("Clan1", "clan2", "clan3"), now=NOW - 7 * DAY):
        with mock.patch("ui.kolprati.rows", return_value={h: [0] * (20 - i) for i, h in enumerate(members)}):
            self.assertTrue(self.odluci(cfg(), now=now))

    def test_without_a_decision_the_list_is_todays(self):
        self.fixture()
        base = collect.timeline_handles(self.con, cfg(), NOW)
        self.assertEqual(base[:3], ["s1", "s2", "s3"])
        st = {}
        self.assertEqual(collect.timeline_handles(self.con, cfg(), NOW, stats=st, dubina=True), base)   # no table
        self.assertEqual(st, {})
        self.decide()
        self.assertEqual(collect.timeline_handles(self.con, cfg(ukljuceno=False), NOW, dubina=True), base)
        self.assertEqual(collect.timeline_handles(self.con, cfg(), NOW), base)          # the Apify path: no dubina=True
        self.assertNotEqual(collect.timeline_handles(self.con, cfg(), NOW, dubina=True), base)

    def test_the_date_gate(self):
        self.fixture()
        base = collect.timeline_handles(self.con, cfg(), PRIJE)
        self.decide(now=PRIJE - 7 * DAY)
        self.assertIsNone(dubina_x.u_dubini(self.con, cfg(), PRIJE))
        self.assertIsNone(dubina_x.u_dubini(self.con, cfg(), calendar.timegm((2026, 12, 22, 22, 59, 0))))   # 23:59 CET
        self.assertEqual(dubina_x.u_dubini(self.con, cfg(), calendar.timegm((2026, 12, 22, 23, 0, 0))),     # 00:00 CET
                         ["Clan1", "clan2", "clan3"])
        st = {}
        self.assertEqual(collect.timeline_handles(self.con, cfg(), PRIJE, stats=st, dubina=True), base)
        self.assertNotIn("dubina_set", st)
        for bad in (None, "", "sutra", "2026-13-45", 20261223):
            self.assertIsNone(dubina_x.u_dubini(self.con, cfg(primijeni_od=bad), NOW), bad)
        self.assertEqual(KONFIG()["dubina_x"]["primijeni_od"], "2026-12-23")
        self.assertEqual(dubina_x.DEFAULT["primijeni_od"], "2026-12-23")

    def test_depth_every_round_the_rest_weekly(self):
        self.fixture()
        self.decide()
        st = {}
        with mock.patch("kol.discover.list_stars", return_value=["zvijezda3", "zvijezda9", "CLAN2"]):
            got = collect.timeline_handles(self.con, cfg(), NOW, stats=st, dubina=True)
        self.assertEqual(got[:4], ["s1", "Clan1", "clan2", "clan3"])        # watch, then the members in rang order
        self.assertNotIn("cita6", got)
        self.assertIn("cita8", got)
        self.assertIn("nikad", got)                                         # never read: due
        self.assertNotIn("s4", got)                                         # a scored account read 6 days ago: weekly too
        self.assertIn("s2", got)                                            # no score core any more: s2 is just due
        self.assertNotIn("zvijezda3", got)
        self.assertIn("zvijezda9", got)
        self.assertEqual(len(got), len({h.lower() for h in got}))           # CLAN2 from the stars list is not doubled
        self.assertEqual(st["dubina_set"], frozenset({"s1", "clan1", "clan2", "clan3"}))
        self.assertEqual(st["tjedno"], len(got) - 4)

    def test_a_bot_member_is_not_read_and_few_members_means_todays_list(self):
        self.fixture()
        self.decide()
        self.kol("clan2", score=None, bot=1)
        got = collect.timeline_handles(self.con, cfg(), NOW, dubina=True)
        self.assertNotIn("clan2", got)
        self.assertEqual(got[:3], ["s1", "Clan1", "clan3"])
        base = collect.timeline_handles(self.con, cfg(), NOW)
        lines = []
        c = cfg(najmanje=8)                                                  # 3 stored members < 8 // 2
        self.assertIsNone(dubina_x.u_dubini(self.con, c, NOW, log=lines.append))
        self.assertEqual(lines, ["dubina X: premalo članova (3), popis kao dosad"])
        with mock.patch("builtins.print"):
            self.assertEqual(collect.timeline_handles(self.con, c, NOW, dubina=True), base)
        # 21.12. (review 1-XD-B2): any row the depth branch cannot read gives today's list, not an empty round
        with mock.patch.object(dubina_x, "u_dubini", return_value=["Clan1", 7]):
            self.assertEqual(collect.timeline_handles(self.con, cfg(), NOW, dubina=True), base)
        self.con.execute("ALTER TABLE dubina_x RENAME TO dubina_x_stara")
        lines.clear()
        self.assertIsNone(dubina_x.u_dubini(self.con, cfg(), NOW, log=lines.append))   # no table: None, quiet
        self.assertEqual(lines, [])
        self.assertIsNone(dubina_x.u_dubini(None, cfg(), NOW))
        # 21.12. (review 0-XD-1): a table that exists and cannot be read says so once
        zakljucana = mock.Mock()
        zakljucana.execute.side_effect = sqlite3.OperationalError("database is locked")
        self.assertIsNone(dubina_x.u_dubini(zakljucana, cfg(), NOW, log=lines.append))
        self.assertEqual(len(lines), 1)
        self.assertIn("popis nije pročitan (OperationalError: database is locked)", lines[0])
        self.assertTrue(dubina_x.na_snazi(cfg(), NOW))
        self.assertFalse(dubina_x.na_snazi(cfg(), PRIJE))
        self.assertFalse(dubina_x.na_snazi(cfg(ukljuceno=False), NOW))
        self.assertFalse(dubina_x.na_snazi(cfg(primijeni_od="sutra"), NOW))
        self.assertFalse(dubina_x.na_snazi(None, "x"))


class Krug(Base):
    """kol/collect.timeline_twapi: job name per query, the daily ceiling, the unchanged since rule."""

    def setUp(self):
        super().setUp()
        self.booked = []
        for p in (mock.patch("usage.xbudzet.book", side_effect=lambda cat, usd, now=None, job="", **k:
                             self.booked.append((cat, job))),
                  mock.patch("usage.xbudzet.room", return_value=True), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)
        self.asked = []
        for i in range(12):
            self.kol(f"c{i:02d}", score=None, first_seen=NOW - 100 * DAY)
            self.call(f"c{i:02d}", f"x{i}", NOW - DAY, measured=False)
        for i in range(25):
            self.kol(f"r{i:02d}", score=None, first_seen=NOW - 100 * DAY)
            self.call(f"r{i:02d}", f"y{i}", NOW - DAY, measured=False)
        self.con.commit()

    def get(self, q, cursor):
        self.asked.append(q)
        return {"tweets": [], "has_next_page": False}

    def decide(self):
        with mock.patch("ui.kolprati.rows", return_value={f"c{i:02d}": [0] * (40 - i) for i in range(12)}):
            self.assertTrue(self.odluci(cfg(najvise=20), now=NOW - 7 * DAY))

    def test_job_names_and_the_six_hour_rule(self):
        self.decide()
        c = cfg(najvise=20)
        collect.timeline_twapi(self.con, c, get=self.get, now=NOW)
        self.assertEqual(len(self.asked), 4)                                 # 12 members + 25 due, 10 a query
        jobs = [j for _c, j in self.booked]
        self.assertEqual(jobs, ["timeline", "timeline", "tjedno", "tjedno"])   # query 2 holds c10, c11 and 8 others
        self.assertEqual({cat for cat, _j in self.booked}, {"otkrivanje"})
        self.assertTrue(all(q.endswith(f"since_time:{NOW - 6 * H - 300}") for q in self.asked))
        self.assertTrue(self.asked[0].startswith("from:c00 OR from:c01"))

    def test_before_the_date_every_query_is_timeline_and_the_budget_is_the_paced_one(self):
        self.decide()
        c = cfg(najvise=20)
        t = PRIJE - PRIJE % DAY + 1                                          # 00:00:01 UTC: almost nothing paced yet
        seen = []
        from kol import twapi
        orig = twapi.search

        def spy(con, query, since, budget, **kw):
            seen.append((budget, kw.get("job")))
            return orig(con, query, since, budget, **kw)
        with mock.patch.object(twapi, "search", side_effect=spy):
            collect.timeline_twapi(self.con, c, get=self.get, now=t)
        self.assertTrue(seen)
        self.assertEqual({j for _b, j in seen}, {"timeline"})
        self.assertAlmostEqual(seen[0][0], collect.paced_budget(c, t), places=6)

    def test_the_daily_ceiling_stops_the_round_and_keeps_the_rest_pending(self):
        self.decide()
        c = cfg(najvise=20)
        day = "2026-12-24"
        seen = []
        from kol import twapi
        orig = twapi.search

        def spy(con, query, since, budget, **kw):
            seen.append(budget - twapi.spent(con, kw.get("now")))
            return orig(con, query, since, budget, **kw)
        with mock.patch.object(twapi, "search", side_effect=spy):
            collect.timeline_twapi(self.con, c, get=self.get, now=NOW)     # 12:00 UTC: 0,75 * 0,5 + 0,03 = 0,405
        self.assertAlmostEqual(seen[0], 0.405, places=6)
        self.assertLess(0.405, collect.paced_budget(c, NOW))                # today's pacing would allow 1,38
        # the counter at the ceiling: nothing asked, everybody waits for the next round
        self.con.execute("UPDATE searches SET last_ts = 0 WHERE target = 'timeline_tw'")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES (?, '0.41')", (f"twtl:{day}",))
        self.asked.clear()
        collect.timeline_twapi(self.con, c, get=self.get, now=NOW + 60)
        self.assertEqual(self.asked, [])
        pend = json.loads(self.con.execute("SELECT value FROM kv WHERE key = 'tw_pending'").fetchone()[0])
        self.assertEqual(pend, [f"c{i:02d}" for i in range(12)])   # the others were read a minute ago: not due
        # late in the day the ceiling is the key itself, whatever the pacing allows
        self.con.execute("UPDATE searches SET last_ts = 0 WHERE target = 'timeline_tw'")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES (?, '0.75')", (f"twtl:{day}",))
        collect.timeline_twapi(self.con, c, get=self.get, now=NOW + 11 * H)
        self.assertEqual(self.asked, [])
        # without the list in force the same counter does not stop the round (today's behaviour)
        self.con.execute("UPDATE searches SET last_ts = 0")
        collect.timeline_twapi(self.con, cfg(najvise=20, ukljuceno=False), get=self.get, now=NOW + 11 * H)
        self.assertTrue(self.asked)

    def test_shipped_values_the_job_is_never_allowed_more_than_before_the_list(self):
        # 21.12. (val 2, audit C-1): whatever the depth list makes the round ask, with the shipped kol/config.json
        # the job's allowance at any hour is at most the ceiling and at most what the paced budget allowed before
        self.decide()
        k = KONFIG()
        c = cfg(najvise=20)
        c["timeline_twapi"] = dict(c["timeline_twapi"], **{x: k["timeline_twapi"][x] for x in (
            "daily_usd", "reserve_usd", "burst_usd", "dubina_dan_usd")})
        self.assertEqual(k["timeline_twapi"]["dubina_dan_usd"], 0.75)
        from kol import twapi
        day0 = NOW - NOW % DAY
        for hour in range(24):
            t = day0 + hour * H + 1
            seen = []

            def spy(con, query, since, budget, **kw):
                seen.append(budget - twapi.spent(con, kw.get("now")))
                return []
            self.con.execute("UPDATE searches SET last_ts = 0")
            with mock.patch.object(twapi, "search", side_effect=spy):
                collect.timeline_twapi(self.con, c, get=self.get, now=t)
            self.assertTrue(seen, hour)
            self.assertLessEqual(max(seen), min(0.75, collect.paced_budget(c, t)) + 1e-9, hour)

    def test_the_ceiling_holds_when_the_list_cannot_be_read(self):
        # 21.12. (review 0-XD-1): a round with u_dubini None after the date ran with today's list AND today's budget
        self.decide()
        c = cfg(najvise=20)
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('twtl:2026-12-24', '0.75')")
        with mock.patch.object(dubina_x, "u_dubini", return_value=None):
            collect.timeline_twapi(self.con, c, get=self.get, now=NOW + 10 * H)
        self.assertEqual(self.asked, [])                                     # the day is at the ceiling
        self.con.execute("UPDATE searches SET last_ts = 0 WHERE target = 'timeline_tw'")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('twtl:2026-12-24', '0.10')")
        with mock.patch.object(dubina_x, "u_dubini", return_value=None):
            collect.timeline_twapi(self.con, c, get=self.get, now=NOW + 10 * H + 60)
        self.assertTrue(self.asked)                                          # under it: today's list is read
        self.assertEqual({j for _c, j in self.booked}, {"timeline"})
        # before the date the same counter stops nothing (today's behaviour)
        self.asked.clear()
        self.con.execute("UPDATE searches SET last_ts = 0")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('twtl:2026-12-22', '0.75')")
        collect.timeline_twapi(self.con, c, get=self.get, now=PRIJE + 10 * H)
        self.assertTrue(self.asked)

    def test_depth_accounts_go_before_the_weekly_backlog(self):
        # 21.12. (review 0-XD-2): accounts a cut round did not reach (weekly ones) went first, depth behind them
        self.decide()
        c = cfg(najvise=20)
        pend = [f"r{i:02d}" for i in range(25)] + ["c11"]
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('tw_pending', ?)", (json.dumps(pend),))
        collect.timeline_twapi(self.con, c, get=self.get, now=NOW)
        self.assertTrue(self.asked[0].startswith("from:c11 OR from:c00 OR from:c01"), self.asked[0])
        self.assertEqual(sum(q.count("from:c") for q in self.asked[:2]), 12)
        self.assertTrue(self.asked[1].split(" since")[0].endswith("from:r07"), self.asked[1])   # pending weekly next
        # while the list is not in force the order is today's: pending first, whoever it is
        self.asked.clear()
        self.con.execute("UPDATE searches SET last_ts = 0")
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('tw_pending', ?)", (json.dumps(["r24", "r23"]),))
        collect.timeline_twapi(self.con, cfg(najvise=20, ukljuceno=False), get=self.get, now=NOW + 3 * H)
        self.assertTrue(self.asked[0].startswith("from:r24 OR from:r23"), self.asked[0])

    def test_the_list_line(self):
        self.decide()
        c = cfg(najvise=20)
        c["timeline_twapi"]["mrtvi"] = {"dani": 0}
        collect.timeline_twapi(self.con, c, get=self.get, now=NOW)          # mrtvi off: only the new keys, no KeyError
        line = [a[0][0] for a in __import__("builtins").print.call_args_list if "popis" in str(a[0][0])][0]
        self.assertTrue(line.endswith(", u dubini 12, tjedna provjera 25"), line)


class KrugUbijen(Base):
    """21.12. (val 2, fix C-2): the kv counter twtl:<day> is in the round's open transaction, so a round killed
    before its commit forgot what it spent and the 0.75 $ ceiling started from zero. The X budget ledger
    (usage/xbudzet, the real one on a temp usage.db) commits after every request: the ceiling counts it too."""

    def setUp(self):
        super().setUp()
        self.usage = os.path.join(self.tmp.name, "usage.db")
        for p in (mock.patch.dict(os.environ, {"XBUDZET_DB": self.usage}), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)
        for i in range(12):
            self.kol(f"c{i:02d}", score=None, first_seen=NOW - 100 * DAY)
            self.call(f"c{i:02d}", f"x{i}", NOW - DAY, measured=False)
        for i in range(25):
            self.kol(f"r{i:02d}", score=None, first_seen=NOW - 100 * DAY)
            self.call(f"r{i:02d}", f"y{i}", NOW - DAY, measured=False)
        with mock.patch("ui.kolprati.rows", return_value={f"c{i:02d}": [0] * (40 - i) for i in range(12)}):
            self.assertTrue(self.odluci(cfg(najvise=20), now=NOW - 7 * DAY))
        self.con.commit()
        self.con.close()
        self.path = os.path.join(self.tmp.name, "kol.db")
        self.paid = 0.0

    def crash_loop(self, c, now, starts):
        from kol import twapi

        def get(q, cursor):   # every request is answered with a full page; the process dies at every third one,
            self.paid += twapi.cost(20)   # which is paid but booked nowhere (nothing can count a request it never saw)
            get.n += 1
            self.asks[-1] += 1
            if get.n % 3 == 0:
                self.booked_usd -= twapi.cost(20)
                raise KeyboardInterrupt()
            return {"tweets": [{"id": f"k{get.n}-{k}", "createdAt": None, "text": ""} for k in range(20)],
                    "has_next_page": False}
        get.n = 0
        self.asks, self.booked_usd = [], 0.0
        for start in range(starts):
            self.asks.append(0)
            con = store.connect(self.path)
            try:
                collect.timeline_twapi(con, c, get=get, now=now + start)
            except KeyboardInterrupt:
                pass
            con.close()                                        # no commit: what a killed round leaves

    def test_killed_rounds_cannot_pass_the_daily_ceiling(self):
        c = cfg(najvise=20)
        self.crash_loop(c, NOW + 8 * H, 400)                   # 20:00 UTC on 24.12.: allowed so far 0,655 $
        allowed = 0.75 * (20 / 24) + 0.03
        seen = self.paid + self.booked_usd                     # what the answered requests that returned cost
        self.assertLessEqual(seen, allowed + 0.003 + 1e-9, seen)   # the ceiling, plus the page that reaches it
        self.assertGreater(seen, 0.5)                          # and the loop really did spend up to it
        self.assertLessEqual(self.paid, seen * 3 / 2 + 0.003 + 1e-9)
        self.assertEqual(sum(self.asks[150:]), 0, self.asks[150:])   # 250 further starts: not one request
        con = store.connect(self.path)
        self.addCleanup(con.close)
        kv = con.execute("SELECT value FROM kv WHERE key LIKE 'twtl:%'").fetchone()   # the kv forgot the killed rounds
        self.assertLess(float(kv[0]) if kv else 0.0, 0.05)
        self.assertGreater(collect._tl_ledger(NOW + 8 * H), 0.5)

    def test_the_ledger_is_read_only_while_the_ceiling_is_in_force_and_never_breaks_the_round(self):
        from usage import xbudzet
        asked = []

        def get(q, cursor):
            asked.append(q)
            return {"tweets": [], "has_next_page": False}
        c = cfg(najvise=20)
        xbudzet.book("otkrivanje", 0.60, NOW, "timeline")
        xbudzet.book("otkrivanje", 0.15, NOW, "tjedno")
        xbudzet.book("otkrivanje", 0.4, NOW - DAY, "timeline")     # another day
        xbudzet.book("pozivi", 0.3, NOW, "moc")                    # another job
        self.assertAlmostEqual(collect._tl_ledger(NOW), 0.75)
        con = store.connect(self.path)
        self.addCleanup(con.close)
        collect.timeline_twapi(con, c, get=get, now=NOW + 11 * H)
        self.assertEqual(asked, [])                                # the day is at the ceiling by the ledger alone
        # list switched off (today's path): the ledger is not consulted, the paced budget decides as before
        con.execute("UPDATE searches SET last_ts = 0 WHERE target = 'timeline_tw'")
        with mock.patch.object(collect, "_tl_ledger", side_effect=AssertionError("read")):
            collect.timeline_twapi(con, cfg(najvise=20, ukljuceno=False), get=get, now=NOW + 11 * H)
        self.assertTrue(asked)
        # no ledger, or one that cannot be read: 0, the round runs on the kv counter
        with mock.patch.dict(os.environ, {"XBUDZET_DB": os.path.join(self.tmp.name, "nema", "usage.db")}):
            self.assertEqual(collect._tl_ledger(NOW), 0.0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "nema")))
        with open(os.path.join(self.tmp.name, "kvar.db"), "w") as f:
            f.write("nije baza")
        with mock.patch.dict(os.environ, {"XBUDZET_DB": os.path.join(self.tmp.name, "kvar.db")}):
            self.assertEqual(collect._tl_ledger(NOW), 0.0)


class Prekidaci(unittest.TestCase):
    def _search(self, on):
        import run_kol
        called = []

        def fn(name):
            return lambda con, cfg: called.append(name) or 0
        from kol import discover, graduates, novcanici_x, trending
        ps = [mock.patch("hype.apify.enabled", return_value=True),
              mock.patch.object(trending, "collect_today", return_value=0),
              mock.patch.object(graduates, "collect", return_value=0),
              mock.patch.object(novcanici_x, "search", fn("novcanici")),
              mock.patch.object(collect, "followup", fn("followup")), mock.patch.object(collect, "timeline", fn("timeline")),
              mock.patch.object(collect, "stars", fn("stars")), mock.patch.object(discover, "winners", fn("winners")),
              mock.patch.object(trending, "search", fn("trending")), mock.patch.object(discover, "audit", fn("audit")),
              mock.patch.object(discover, "graph", fn("graph")), mock.patch("builtins.print")]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        c = {} if on is None else {"discover": {"trazenje_novih": on}}
        run_kol.cmd_search(None, mock.Mock(), c)
        out = [str(a[0][0]) for a in __import__("builtins").print.call_args_list]
        for p in ps:
            p.stop()
        return called, out

    def test_search_for_new_accounts_switch(self):
        svi = ["novcanici", "followup", "timeline", "stars", "winners", "trending", "audit", "graph"]
        self.assertEqual(self._search(None)[0], svi)
        self.assertEqual(self._search(True)[0], svi)
        called, out = self._search(False)
        self.assertEqual(called, ["novcanici", "timeline", "stars", "audit"])
        self.assertEqual(len([s for s in out if "traženje novih računa je pauzirano" in s]), 1)
        self.assertIs(KONFIG()["discover"]["trazenje_novih"], True)         # shipped: as before

    def test_push_rules_switch(self):
        import run_kol
        from kol import xhook
        self.assertIs(xhook.DEFAULT["samo_praceni"], False)
        self.assertIs(KONFIG()["xhook"]["samo_praceni"], False)
        for val, window, want in ((True, True, True), (False, True, False), (False, False, True), (None, True, False)):
            c = {"xhook": {} if val is None else {"samo_praceni": val}}
            with mock.patch.object(run_kol, "_social", return_value=window), mock.patch.object(xhook, "sync") as sync:
                run_kol.cmd_xhook(None, mock.Mock(), c)
            self.assertIs(sync.call_args.kwargs["only_followed"], want, (val, window))

    def test_night_step_and_sub_command(self):
        import run_kol
        self.assertEqual(run_kol.NIGHT_STEPS.index("cmd_dubina_x") + 1, run_kol.NIGHT_STEPS.index("cmd_score"))
        self.assertEqual(run_kol.NIGHT_STEPS.index("cmd_dubina_x"), 6)
        for steps in (run_kol.DAY_STEPS, run_kol.WALLET_DAY_STEPS, run_kol.WALLET_NIGHT_STEPS):
            self.assertNotIn("cmd_dubina_x", steps)
        with mock.patch.object(run_kol, "cmd_dubina_x") as f, mock.patch("ops.sentry.init"):
            run_kol.main(["dubina-x"])
        self.assertEqual(f.call_args[0][0].cmd, "dubina-x")


class MocRed(unittest.TestCase):
    """The order of the paid token search (veliki/moc.py). 21.12. (finding 0-R1): deep-set tokens go first only with
    the switch dubina_x.moc_duboki_prvi; as shipped (false) the search is the one of origin/main, deep set or not."""

    def test_deep_set_tokens_are_searched_first_only_with_the_switch(self):
        from veliki import moc, replay
        toks = [{"mint": m, "symbol": m} for m in ("A", "B", "C", "D")]
        got = []

        def sweep(con, tokens, symmap, now, **kw):
            got.append(tokens if tokens is toks else [t["mint"] for t in tokens])
            return {}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        symbols_arg = []
        real_symbols = moc.symbols

        def symbols(ts):
            symbols_arg.append([t["mint"] for t in ts])
            return real_symbols(ts)

        def run():
            moc.run(now=NOW, log=lambda s: None, path=os.path.join(tmp.name, "moc.db"), get=lambda q, c: {})
        with mock.patch("veliki.midcap.ro", return_value=mock.Mock()), \
                mock.patch.object(replay, "tokens", return_value=(toks, [], [])), \
                mock.patch.object(moc, "sweep", side_effect=sweep), mock.patch.object(moc, "symbols", side_effect=symbols), \
                mock.patch.object(moc, "free_posts", return_value=[]):
            with mock.patch.object(moc, "duboki_prvi", return_value=True):
                with mock.patch("kvaliteta.dubina.mintovi", return_value=frozenset({"C", "D"})):
                    run()
                with mock.patch("kvaliteta.dubina.mintovi", return_value=frozenset()):
                    run()
                with mock.patch("kvaliteta.dubina.mintovi", side_effect=RuntimeError("nema")):
                    run()
            with mock.patch.object(moc, "duboki_prvi", return_value=False), \
                    mock.patch("kvaliteta.dubina.mintovi", return_value=frozenset({"C", "D"})) as m:
                run()
                self.assertEqual(m.call_count, 0)                           # switch off: the deep set is not read
        self.assertEqual(got[:2], [["C", "D", "A", "B"], ["A", "B", "C", "D"]])
        self.assertIs(got[2], toks)
        self.assertIs(got[3], toks)                                         # the very list origin/main passes
        self.assertEqual(symbols_arg, [["A", "B", "C", "D"]] * 4)           # everything but the sweep keeps today's order

    def test_the_switch_reads_only_a_json_true(self):
        from veliki import moc
        self.assertIs(KONFIG()["dubina_x"]["moc_duboki_prvi"], False)       # ships off; only the owner turns it on
        self.assertIs(dubina_x.DEFAULT["moc_duboki_prvi"], False)
        self.assertIs(moc.duboki_prvi(), False)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = os.path.join(tmp.name, "config.json")
        self.assertIs(moc.duboki_prvi(os.path.join(tmp.name, "nema.json")), False)
        for raw, want in (('{"dubina_x": {"moc_duboki_prvi": true}}', True), ('{"dubina_x": {"moc_duboki_prvi": 1}}', False),
                          ('{"dubina_x": {"moc_duboki_prvi": "da"}}', False), ('{"dubina_x": {}}', False), ("{}", False),
                          ('{"dubina_x": null}', False), ("[]", False), ("{pokvareno", False),
                          ('{"moc_duboki_prvi": true}', False)):
            with open(p, "w") as f:
                f.write(raw)
            self.assertIs(moc.duboki_prvi(p), want, raw)


class MocOdlucenSkup(unittest.TestCase):
    """21.12. (finding 0-R1): a DECIDED deep set in a real dubina.db, a real midcap.db and the real paid sweep with a
    fake `get`. As shipped the searches, their order, the money booked and what is stored are those of a run with no
    deep set (origin/main's code path: sweep gets replay.tokens in its own order); with the switch on the deep set's
    tokens are searched first."""

    def setUp(self):
        import tests.test_veliki_replay_offline as rp
        from kvaliteta import dubina
        self.rp, self.dubina = rp, dubina
        self.addCleanup(dubina._CACHE.clear)
        for p in (mock.patch("usage.meter.record"), mock.patch("usage.xbudzet.room", return_value=True),
                  mock.patch("usage.xbudzet.book", return_value=None)):
            p.start()
            self.addCleanup(p.stop)

    def world(self, deep=None):
        from veliki import moc
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mpath, path, ddb = (os.path.join(tmp.name, n) for n in ("midcap.db", "moc.db", "dubina.db"))
        self.rp.make_db(mpath, n_tok=6, days=20)
        env = mock.patch.dict(os.environ, {"DUBINA_DB": ddb})
        env.start()
        self.addCleanup(env.stop)
        self.dubina._CACHE.clear()
        if deep:
            con = self.dubina.connect(ddb)
            for m in deep:
                con.execute("INSERT INTO skup (mint, simbol, ime, status, kod, vol24, odluka_ts) VALUES (?,?,?,?,?,?,?)",
                            (m, "S", "I", self.dubina.U_SKUPU, "ok", 1e6, self.rp.NOW - 3600))
            con.execute("INSERT OR REPLACE INTO kv VALUES ('odluka_ts', ?)", (str(self.rp.NOW - 3600),))
            con.commit()
            con.close()
            self.assertEqual(self.dubina.mintovi(), frozenset(deep))        # the set is decided and readable
        queries = []

        def get(q, cursor):
            queries.append(q)
            return {"tweets": [{"id": "p" + q[:14], "createdAt": self.rp.NOW - 2 * DAY, "text": "looks ready",
                                "likeCount": 80, "viewCount": 1, "author": {"userName": "whale", "followers": 7}}],
                    "has_next_page": False}

        def run(on=None):
            ps = [] if on is None else [mock.patch.object(moc, "duboki_prvi", return_value=on)]
            for x in ps:
                x.start()
            try:
                res = moc.run(self.rp.NOW, lambda s: None, path, mpath, os.path.join(tmp.name, "nema.db"), get=get)
            finally:
                for x in ps:
                    x.stop()
            con = sqlite3.connect(path)
            stored = con.execute("SELECT id, handle, ts, token FROM posts ORDER BY rowid").fetchall()
            kv = con.execute("SELECT key FROM kv WHERE key LIKE 's:%' ORDER BY rowid").fetchall()
            con.close()
            return queries, res.get("sweep"), stored, kv
        return run

    def main_order(self):
        """The mints in the order origin/main hands them to the sweep: replay.tokens as it returns them."""
        from veliki import midcap, replay
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        mpath = os.path.join(tmp.name, "midcap.db")
        self.rp.make_db(mpath, n_tok=6, days=20)
        con = midcap.ro(mpath)
        try:
            return [t["mint"] for t in replay.tokens(con, min_days=1)[0]]
        finally:
            con.close()

    def test_shipped_switch_searches_exactly_as_without_a_deep_set(self):
        order = self.main_order()
        self.assertEqual(len(order), 6)
        base = self.world()()                                               # no dubina.db, the shipped config file
        self.assertEqual(len(base[0]), 6)
        self.assertEqual([next(m for m in order if m in q) for q in base[0]], order)   # origin/main's order
        deep = order[-2:]                                                   # the two searched last become the deep set
        run = self.world(deep)                                              # decided set, the shipped config file
        with mock.patch("kvaliteta.dubina.mintovi", wraps=self.dubina.mintovi) as citanje:
            got = run()
        self.assertEqual(citanje.call_count, 0)                             # dubina.db is not even opened
        self.assertEqual(got, base)                # same queries in the same order, same spend, same rows stored
        self.assertEqual(self.world(deep)(on=False), base)

    def test_switch_on_searches_the_decided_set_first(self):
        order = self.main_order()
        deep = order[-2:]
        base = self.world()()
        got = self.world(deep)(on=True)
        self.assertEqual([next(m for m in order if m in q) for q in got[0]], deep + order[:-2])
        self.assertEqual(sorted(got[0]), sorted(base[0]))                   # the same searches, only the order differs
        self.assertEqual(got[1], base[1])                                   # same count, same money
        self.assertEqual(self.world()(on=True), base)                       # switch on, no deep set: as before


class IzvorStoji(Base):
    """25.12.: the X source closed on 19.12.; nobody leaves the set for days that were not read."""

    def citano(self, dana_unatrag, n=20):
        for k in range(n):
            self.call(f"h{k}", f"T{dana_unatrag}-{k}", NOW - dana_unatrag * DAY - H)

    def test_no_decision_while_too_few_days_were_read(self):
        c = cfg(min_procitanih_dana=25, dan_poziva=20)
        self.prvi("Dobar", 12)
        self.con.commit()
        self.assertIsNotNone(self.odluci(cfg()))                      # in the set while everything was read
        self.assertEqual(self.red("Dobar")["status"], dubina_x.U_DUBINI)
        for t in range(1, 5):                                         # weeks without a source
            self.assertIsNone(self.odluci(c, now=NOW + t * 7 * DAY))
        self.assertEqual((self.red("Dobar")["status"], self.red("Dobar")["promasaja"]), (dubina_x.U_DUBINI, 0))
        self.assertTrue(any("odluka odgođena (objave su čitane" in x for x in self.lines))

    def test_decides_again_when_enough_days_were_read(self):
        c = cfg(min_procitanih_dana=25, dan_poziva=20)
        for d in range(24):
            self.citano(d)
        self.citano(24, n=19)                                         # a day with only a few calls is not a read day
        self.con.commit()
        self.assertIsNone(self.odluci(c))
        self.citano(25)
        self.con.execute("DELETE FROM kv WHERE key = ?", (dubina_x.KV_POKUSAJ,))
        self.con.commit()
        self.assertIsNotNone(self.odluci(c))

    def test_the_shipped_config_has_the_check(self):
        c = dubina_x.config(KONFIG())
        self.assertEqual((c["min_procitanih_dana"], c["dan_poziva"], c["dani"]), (25, 20, 30))

if __name__ == "__main__":
    unittest.main()
