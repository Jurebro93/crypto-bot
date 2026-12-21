"""Tjedni pregled (feature `tjedno`, 21.12.2026.): the weekly text with measured numbers, offline.

report/pregled.py builds one small JSON per closed week from survival.db (the tracker's own rule) and kol.db (the one
clean definition) and turns it into plain text; ui/pregledstr.py shows it to the owner only. No network, no key, no
AI: every database and every file is temporary."""
import ast
import calendar
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import store as kstore  # noqa: E402
from longtail import analyze as A  # noqa: E402
from longtail import lt2, store  # noqa: E402
from report import pregled as P  # noqa: E402
from ui import kolprati as KP, kolstats as KS, naslovnica as N  # noqa: E402

H, DAY, WEEK = 3600, 86400, 7 * 86400
S0 = P.FIRST_WEEK                 # Monday 7 Dec 2026
S1, E1 = S0 + WEEK, S0 + 2 * WEEK  # the week of 14 Dec
NOW = E1 + DAY + 3 * H            # Tuesday 22 Dec 03:00 UTC = 04:00 in Zagreb
P0 = 5e-5                         # graduation price: FDV 50k $
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
MINT = "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.sdb = os.path.join(self.dir, "survival.db")
        self.kdb = os.path.join(self.dir, "kol.db")
        self.env = mock.patch.dict(os.environ, {"DATA_DIR": self.dir, "LONGTAIL_DB": self.sdb, "KOL_DB": self.kdb})
        self.env.start()
        os.environ.pop("LONGTAIL_DIR", None)
        self._s = self._k = None

    def tearDown(self):
        for c in (self._s, self._k):
            if c is not None:
                c.close()
        self.env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    # ----- survival.db ---------------------------------------------------------------------------------------------
    @property
    def s(self):
        if self._s is None:
            self._s = store.connect(self.sdb)
        return self._s

    def pool(self, pool, created, seen=None, token=None, lp="pump.fun", name=None, p0=P0):
        dex, suf = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk")}[lp]
        self.s.execute(
            "INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (pool, token or ("Mint" + pool + suf), name or (pool + " / SOL"), dex, created,
             created + 60 if seen is None else seen, p0, p0 * 1e9, lp))

    def candles(self, pool, created, hours, close=1.0, vol=5000.0):
        base = created - created % H
        for h in hours:
            c = (close(h) if callable(close) else close) * P0
            self.s.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, base + h * H, c, c, c, c, vol))

    def alive(self, pool, created, hours=30, **kw):
        self.pool(pool, created, **kw)
        self.candles(pool, created, range(hours))

    def dead(self, pool, created, at=3, **kw):
        self.pool(pool, created, **kw)
        self.candles(pool, created, range(at + 1), close=lambda h: 1.0 if h < at else 0.05)

    def crash(self, pool, flag=1, minute=12, pre=3.0, bottom=0.3, n_min=300):
        self.s.execute("INSERT INTO crash (pool, read_ts, src, n_min, crash, crash_min, pre_x, bottom_x) "
                       "VALUES (?,?,?,?,?,?,?,?)", (pool, NOW, "t", n_min, flag, minute if flag else None,
                                                    pre if flag else None, bottom if flag else None))

    def week(self, start=S1, n_alive=20, n_dead=10, tag="w", hours=30):
        """n_alive + n_dead graduations spread over every hour of the week, all seen in their first minute."""
        n = n_alive + n_dead
        for i in range(n):
            created = start + (i * 168 // n) * H + 600
            (self.alive if i < n_alive else self.dead)(f"{tag}{i:03d}", created, **({"hours": hours} if i < n_alive else {}))
        self.s.commit()

    def sro(self):
        self.s.commit()
        return P._ro(self.sdb)

    # ----- kol.db ----------------------------------------------------------------------------------------------------
    @property
    def k(self):
        if self._k is None:
            self._k = kstore.connect(self.kdb)
        return self._k

    def call(self, handle, token, ts, r24=-0.2, **kw):
        self._n = getattr(self, "_n", 0) + 1
        self.k.execute(
            "INSERT INTO calls (tweet_id, token, symbol, handle, ts, kind, source, r1h, r24h, max24, pre2h, mcap0, url, "
            "first_by_kol, text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,'gem')",
            (f"t{self._n}", (token + "x" * 44)[:44], token[:5], handle, int(ts), kw.get("kind", "call"),
             kw.get("src", "kol_timeline"), 0.1, r24, kw.get("mx", 0.3), None, 100000, "u"))

    def kro(self):
        self.k.commit()
        return P._ro(self.kdb)

    def crowd(self, n_acc=20, per=12, up_every=2, start=S1):
        """n_acc accounts, `per` calls each in the 30 days, 3 of them inside the week, one in `up_every` up."""
        for a in range(n_acc):
            for i in range(per):
                ts = (start + (i + 1) * DAY + a * 60) if i < 3 else (start - (i - 2) * DAY + a * 60)
                self.call(f"acc{a:02d}", f"T{a:02d}{i:02d}", ts, r24=0.5 if i % up_every == 0 else -0.3)


# ---------- step 1a: weeks, graduations, gates, rug -----------------------------------------------------------------------

class Weeks(Base):
    def test_first_week_is_a_monday(self):
        self.assertEqual(S0, calendar.timegm((2026, 12, 7, 0, 0, 0)))
        self.assertEqual(P.monday(S0), "2026-12-07")

    def test_monday_not_built_tuesday_built_nothing_before_7_dec(self):
        self.assertIsNone(P.week(S0 + 3 * DAY))                       # inside the first week
        self.assertIsNone(P.week(S1 + DAY - 1))                       # Monday 14 Dec, 23:59: the week just ended
        self.assertEqual(P.week(S1 + DAY), (S0, S1))                  # Tuesday 00:00
        self.assertEqual(P.week(E1 + 12 * H), (S0, S1))               # Monday 21 Dec noon: still the earlier week
        self.assertEqual(P.week(NOW), (S1, E1))
        self.assertEqual(P.weeks(NOW), [(S0, S1), (S1, E1)])
        self.assertEqual(P.weeks(S0 - 30 * DAY), [])
        self.assertIsNone(P.week_of("2026-11-30"))                    # a Monday before the first week
        self.assertIsNone(P.week_of("2026-12-15"))                    # not a Monday
        self.assertIsNone(P.week_of("../x"))
        self.assertEqual(P.week_of("2026-12-14"), (S1, E1))

    def test_todo_lists_missing_weeks_oldest_first(self):
        self.assertEqual(P.todo(NOW), [(S0, S1), (S1, E1)])
        P.build((S0, S1), NOW)
        P.build((S0, S1), NOW)
        P.build((S0, S1), NOW)                                        # no database: final after three tries
        self.assertEqual(P.todo(NOW), [(S1, E1)])


class Grad(Base):
    def test_share_equals_the_trackers_table(self):
        self.week()
        con = self.sro()
        g, rows = P.grad(con, S1, E1, NOW)
        con.close()
        ref = [r for r in lt2.fates(self.s) if r["launchpad"] == "pump.fun" and S1 <= r["created_ts"] < E1]
        tab = lt2._table([r for r in ref if lt2._complete(r)], NOW, cps=(24, 168))["cp"][24]
        self.assertTrue(tab["ripe"])
        self.assertEqual((g["n"], g["live"], g["p24"], g["n24"]), (30, 30, tab["s"], tab["old"]))
        self.assertAlmostEqual(g["p24"], 20 / 30, places=3)
        self.assertTrue(g["done"])
        self.assertEqual(g["why"], [{"code": "rupa", "h": 138}])       # the fixture fills 30 of the 168 hours
        for r in rows:                                                # nothing of the creator, no pool in what is kept
            self.assertEqual(set(r) - set(P._KEEP), {"_pool"})
            self.assertNotIn("creator", r)

    def test_late_seen_pool_is_tracked_but_not_in_survival(self):
        self.week()
        self.alive("late", S1 + 5 * H, seen=S1 + 9 * H)
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertEqual((g["n"], g["live"], g["n24"]), (31, 30, 30))
        self.assertAlmostEqual(g["p24"], 20 / 30, places=3)

    def test_second_pool_of_a_token_and_other_launchpad_not_counted(self):
        self.week()
        self.alive("old1", S0 + 5 * H, token="MintSAMEpump")           # graduated the week before
        self.alive("old2", S1 + 5 * H, token="MintSAMEpump")           # a later pool of the same token
        self.alive("bonk", S1 + 6 * H, lp="letsbonk")
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertEqual(g["n"], 30)

    def test_token_younger_than_a_day_changes_nothing(self):
        self.week(n_alive=20, n_dead=10)
        early = E1 + 12 * H                                            # asked too early on purpose
        con = self.sro()
        a, _ = P.grad(con, S1, E1, early)
        con.close()
        for i in range(6):                                             # all younger than 24 h at `early`, all dead
            self.dead(f"young{i}", E1 - (i + 1) * 1800)
        con = self.sro()
        b, _ = P.grad(con, S1, E1, early)
        r, _tok = P.rug(con, _, early)
        con.close()
        self.assertEqual(a, b)
        self.assertEqual(r["m"], 0)

    def test_fewer_than_the_group_minimum_gives_no_percentage(self):
        self.week(n_alive=A.MIN_GROUP - 6, n_dead=5)
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertEqual(g["n"], A.MIN_GROUP - 1)
        self.assertIsNone(g["p24"])
        self.assertEqual(g["why"][0]["code"], "premalo")
        self.assertTrue(g["done"])                                     # another night would not change it
        d = P._blank(S1, E1)
        d["blocks"]["grad"] = g
        self.assertNotIn("%", "\n".join(P._grad_lines(d, P.T["en"], "en", "a", "b")))

    def test_reads_that_end_at_three_hours_give_the_reason_not_a_percentage(self):
        self.week(n_alive=25, n_dead=5, hours=3)
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertIsNone(g["p24"])
        self.assertEqual(g["why"][0], {"code": "nedovrseno", "x": 25, "n": 30, "h": 24})
        self.assertFalse(g["done"])                                    # tomorrow's reads may settle it

    def test_hours_without_a_new_token(self):
        for i in range(30):                                            # everything in the first 30 hours
            self.alive(f"g{i:02d}", S1 + i * H + 60)
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertEqual(g["gap_h"], 168 - 30)
        self.assertTrue(g["down"])
        self.assertIn({"code": "rupa", "h": 138}, g["why"])
        for i in range(30, 168):                                       # now every hour has one
            self.alive(f"g{i:03d}", S1 + i * H + 60, hours=2)
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertEqual((g["gap_h"], g["down"]), (0, False))

    def test_hour_with_only_another_launchpad_is_not_a_gap(self):
        """21.12. (review 0-T-D6): the collector wrote pools in every hour; the first 13 hours hold letsbonk only."""
        for i in range(168):
            self.alive(f"b{i:03d}", S1 + i * H + 30, lp="letsbonk", hours=2)
            if i >= 13:
                self.alive(f"p{i:03d}", S1 + i * H + 60, hours=2)
        con = self.sro()
        g, _rows = P.grad(con, S1, E1, NOW)
        con.close()
        self.assertEqual((g["n"], g["gap_h"], g["down"]), (155, 0, False))
        self.assertNotIn("rupa", [w["code"] for w in g["why"]])
        d = P._blank(S1, E1)
        d["blocks"]["grad"] = g
        self.assertNotIn(P.T["en"]["grad_down"], P.text(d, "en"))

    def test_seven_day_line_only_for_an_earlier_week_from_7_dec(self):
        self.week(start=S0, tag="p", hours=175)
        self.week(start=S1)
        con = self.sro()
        first = P.prev(con, S0, NOW)
        self.assertEqual((first["ok"], first["done"], first["why"]), (False, True, [{"code": "prvi_tjedan"}]))
        p = P.prev(con, S1, NOW)
        ref = [r for r in lt2.fates(self.s) if S0 <= r["created_ts"] < S1]
        tab = lt2._table(ref, NOW, cps=(24, 168))["cp"][168]
        self.assertEqual((p["ok"], p["p7"], p["n7"], p["e1"], p["e2"]), (True, tab["s"], 30, S0, S1))
        # the week itself never gets a seven-day number: its tokens are not seven days old
        s, _n, why, _retry = P._share(P._live(P.week_rows(con, S1, E1, NOW)), NOW, 168)
        con.close()
        self.assertIsNone(s)
        self.assertEqual(why["code"], "premalo")

    def test_seven_day_line_waits_for_reads(self):
        self.week(start=S0, tag="p", hours=30)                         # read to 30 h only
        con = self.sro()
        p = P.prev(con, S1, NOW)
        con.close()
        self.assertEqual((p["ok"], p["done"], p["why"][0]["code"]), (False, False, "nedovrseno"))


class Rug(Base):
    def rugs(self):
        self.week()
        for name, pre, token in (("ra", 3.0, None), ("rb", 5.0, MINT), ("wild", 100.0, None)):
            self.dead(name, S1 + 10 * H, at=0, token=token)
            self.crash(name, pre=pre, bottom=pre * 0.02)
        for i in range(4):
            self.crash(f"w{i:03d}", flag=0)
        self.dead("lateR", S1 + 11 * H, at=0, seen=S1 + 20 * H)        # a rug seen late: not in the share
        self.crash("lateR", pre=9.0)
        self.dead("nomin", S1 + 12 * H, at=0)                          # a crash read with no minute candle
        self.crash("nomin", n_min=0)

    def test_worst_is_the_largest_confirmed_and_a_wild_one_is_skipped(self):
        self.rugs()
        con = self.sro()
        _g, rows = P.grad(con, S1, E1, NOW)
        r, token = P.rug(con, rows, NOW)
        con.close()
        self.assertEqual((r["m"], r["k"]), (7, 3))                     # 4 clean reads + 3 rugs, seen live only
        self.assertEqual(r["skipped"], 1)
        self.assertIn({"code": "rug_preskocen", "c": 1}, r["why"])
        w = r["worst"]
        self.assertAlmostEqual(w["x"], 5.0 * P0 * 1e9)
        self.assertEqual((w["min"], w["p"], w["name"], w["created_ts"]), (12, 0.98, "rb", S1 + 10 * H))
        self.assertEqual(token, MINT)

    def test_no_rug_and_no_read(self):
        self.week()
        con = self.sro()
        _g, rows = P.grad(con, S1, E1, NOW)
        r, token = P.rug(con, rows, NOW)
        self.assertEqual((r["ok"], r["m"], token), (False, 0, None))
        self.assertEqual(r["why"], [{"code": "rug_nema_ocitanja"}])
        con.close()
        for i in range(4):
            self.crash(f"w{i:03d}", flag=0)
        con = self.sro()
        _g, rows = P.grad(con, S1, E1, NOW)
        r, _token = P.rug(con, rows, NOW)
        con.close()
        self.assertEqual((r["ok"], r["m"], r["k"], r["worst"]), (True, 4, 0, None))
        d = P._blank(S1, E1)
        d["blocks"]["rug"] = r
        self.assertEqual(P._rug_lines(d, P.T["en"], "en", True), [P.T["en"]["rug_none"]])

    def test_hostile_name_never_reaches_the_file_as_written(self):
        self.week()
        bad = "Cat https://evil.io/x @shill </textarea><script>alert(1)</script> / SOL"
        self.dead("evil", S1 + 10 * H, at=0, name=bad, token=MINT)
        self.crash("evil", pre=4.0, bottom=0.01)
        self.dead("label", S1 + 11 * H, at=0, name="Total Scam Coin / SOL")
        self.crash("label", pre=2.0, bottom=0.01)
        self.s.commit()
        self.kro().close()
        d = P.build((S1, E1), NOW)
        with open(P.file_of(S1), encoding="utf-8") as f:
            raw = f.read()
        name = d["blocks"]["rug"]["worst"]["name"]
        self.assertTrue(name.startswith("Cat"))
        self.assertLessEqual(len(name), P.NAME_MAX)
        for s in ("<", ">", "@shill", "http", "evil.io", "</textarea", "<script"):
            self.assertNotIn(s, raw, s)
        self.assertIsNone(P.clean_name("Total Scam Coin / SOL"))      # a label word: the sentence without a name
        self.assertIsNone(P.clean_name("@only / SOL"))
        self.assertIsNone(P.clean_name(None))
        self.assertEqual(P.clean_name("Ab " * 30 + " / SOL"), ("Ab " * 14)[:40])
        self.assertEqual(len(P.clean_name("Moon " * 30 + " / SOL")), 39)

    def test_name_that_is_an_address_or_a_link_is_no_name(self):
        """21.12. (review 0-T-D2): an address, a link on any domain, hidden or look-alike characters."""
        for bad in (MINT + " / SOL", "send SOL to 9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM now / SOL",
                    "0x" + "ab" * 20 + " / SOL", "bit.ly/freemoney join t.co/abc / SOL",
                    "\uff41\uff42\uff43\uff0e\uff43\uff4f\uff4d / SOL", "A" * 90 + " / SOL",
                    "7xKX\u200btg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU / SOL", "pay me at cat.finance / SOL"):
            self.assertIsNone(P.clean_name(bad), bad)
        self.assertEqual(P.clean_name("\u202eevil\u200b\u2066 x / SOL"), "evil x")
        self.assertEqual(P.clean_name("Moon/Cat v2.0 / SOL"), "Moon Cat v2.0")
        self.assertEqual(P.clean_name("\uff2d\uff4f\uff4f\uff4e Cat / SOL"), "Moon Cat")
        # a token named after its own mint: the stored file holds the address once, under owner_only, and no name
        self.week()
        self.dead("addr", S1 + 10 * H, at=0, name=MINT + " / SOL", token=MINT)
        self.crash("addr", pre=4.0, bottom=0.01)
        self.dead("addr2", S1 + 11 * H, at=0, name="send to 9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM / SOL")
        self.crash("addr2", pre=3.0, bottom=0.01)
        self.s.commit()
        self.kro().close()
        d = P.build((S1, E1), NOW)
        with open(P.file_of(S1), encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(B58.findall(raw), [MINT])
        self.assertEqual(raw.count(MINT), 1)
        self.assertIsNone(d["blocks"]["rug"]["worst"]["name"])
        for lang in ("en", "hr"):
            t = P.text(d, lang, names=True)
            self.assertEqual(B58.findall(t), [])
            self.assertIn(P.T[lang]["rug_plain"][:12], t)

    def test_locked_crash_read_is_an_error_not_a_skipped_candidate(self):
        """21.12. (review 1-TJ-B3): a failed read of the biggest rug must not make a smaller one "the biggest"."""
        import sqlite3

        class Con:
            def __init__(self, con, msg):
                self.con, self.msg = con, msg

            def execute(self, sql, *a):
                if "pre_x, bottom_x FROM crash" in sql:
                    raise sqlite3.OperationalError(self.msg)
                return self.con.execute(sql, *a)

            def close(self):
                self.con.close()

        self.rugs()
        con = self.sro()
        _g, rows = P.grad(con, S1, E1, NOW)
        with self.assertRaises(sqlite3.OperationalError):
            P.rug(Con(con, "database is locked"), rows, NOW)
        r, _token = P.rug(Con(con, "no such table: crash"), rows, NOW)   # a table that is not there yet: no row
        self.assertEqual((r["worst"], r["skipped"]), (None, 3))
        con.close()
        self.kro().close()
        ro = P._ro
        with mock.patch.object(P, "_ro", side_effect=lambda p: Con(ro(p), "database is locked") if p == self.sdb else ro(p)):
            d = P.build((S1, E1), NOW)
        self.assertEqual(d["blocks"]["rug"], {"done": False, "ok": False,
                                              "why": [{"code": "greska", "what": "OperationalError"}]})
        self.assertTrue(d["blocks"]["grad"]["done"])
        self.assertEqual(d["owner_only"], {})
        d = P.build((S1, E1), NOW + DAY)                               # the next night reads it
        self.assertEqual((d["blocks"]["rug"]["worst"]["name"], d["blocks"]["rug"]["skipped"]), ("rb", 1))


# ---------- step 1b: influencer calls ------------------------------------------------------------------------------------

class Kol(Base):
    def run_kol(self, now=NOW):
        con = self.kro()
        try:
            return P.kol(con, S1, E1, now)
        finally:
            con.close()

    def test_week_totals_add_up_and_tokens_are_distinct(self):
        self.crowd()
        self.call("acc00", "T0100", S1 + 3 * DAY, r24=0.4)             # a token another account called: one token
        k = self.run_kol()
        con = self.kro()
        by = {}
        for h, tok, ts, r, sym in N._clean(con, NOW, S1, E1, "ORDER BY handle, ts", "handle, token, ts, r24h, symbol"):
            by.setdefault(h, []).append((ts, tok, sym, r))
        con.close()
        board = {h: KP.summary(v) for h, v in by.items()}
        self.assertEqual(k["n"], sum(s["n"] for s in board.values()))
        self.assertEqual(k["n"], 61)
        self.assertEqual((k["a"], k["t"]), (20, 60))
        self.assertAlmostEqual(k["up"], sum(s["plus"] for s in board.values()) / k["n"])
        self.assertEqual(k["N"], 241)
        self.assertEqual(k["K"], k["N"] - (20 * 6 + 1))
        self.assertTrue(k["ok"] and k["done"])

    def test_plus_two_percent_is_not_up_and_loss_share(self):
        self.call("one", "AAA", S1 + DAY, r24=0.02)
        self.call("one", "BBB", S1 + 2 * DAY, r24=-0.95)
        self.call("one", "CCC", S1 + 2 * DAY + 5, r24=0.04)
        self.call("one", "DDD", S1 + 3 * DAY, r24=N.LOSS_X)
        for i in range(8):                                             # to the minimum for a percentage, and above
            self.call("one", f"E{i}", S1 + 4 * DAY + i, r24=-0.5)
        k = self.run_kol()
        self.assertEqual((k["n"], k["up"], k["loss"]), (12, 1 / 12, 2 / 12))
        self.assertEqual((k["K"], k["N"]), (11, 12))

    def test_week_with_a_handful_of_calls_gets_no_percentage(self):
        """21.12. (review 0-T-D3): 1 or 3 calls in the week print no share; the card says why."""
        from ui import pregledstr as PS
        for n in (1, 3, KS.MIN_CLEAN - 1):
            self.k.execute("DELETE FROM calls")
            for i in range(n):
                self.call("one", f"A{i}", S1 + DAY + i, r24=0.5)
            for i in range(30):                                        # plenty in the 30 days before the week
                self.call("old", f"O{i}", S1 - DAY - i, r24=0.5)
            k = self.run_kol()
            self.assertEqual((k["ok"], k["done"], k["n"], k["up"], k["loss"], k["worst"]), (False, True, n, None, None, None))
            self.assertEqual(k["why"], [{"code": "kol_malo", "n": n}])
            d = P._blank(S1, E1)
            d["blocks"]["kol"] = k
            for lang in ("en", "hr"):
                t = P.text(d, lang, names=True)
                self.assertNotIn("%", t.replace("3%", "").replace("3 %", ""))
                self.assertNotIn(P.T[lang]["kol_h"], t)
            self.assertIn(f"Pozivi influencera: taj tjedan je premalo izmjerenih prvih poziva za pošten postotak (n = {n}).",
                          PS.missing(d))
        self.call("one", "Z", S1 + 2 * DAY, r24=0.5)                   # the minimum is reached
        k = self.run_kol()
        self.assertEqual((k["ok"], k["n"], k["up"]), (True, KS.MIN_CLEAN, 1.0))

    def test_equal_accounts_are_not_named_by_luck(self):
        """21.12. (review 0-T-D1): 56 accounts with 10 to 33 calls and the SAME true rate. A name must be rare (at
        most 5 weeks in 100), whatever the rate. The rows go through kol() itself; only the read is replaced."""
        import random
        for p_up, seed in ((0.17, 1), (0.30, 2), (0.50, 3)):
            rnd, named, runs = random.Random(seed), 0, 300
            for _ in range(runs):
                rows = []
                for a in range(56):
                    n = rnd.randint(10, 33)
                    for i in range(n):
                        ts = S1 + DAY + i if i < 3 else S1 - DAY - i
                        rows.append((f"acc{a:02d}", f"T{a}_{i}", ts, 0.5 if rnd.random() < p_up else -0.3, "S"))
                with mock.patch.object(N, "_clean", return_value=rows):
                    k = P.kol(None, S1, E1, NOW)
                self.assertEqual((k["ok"], k["a"]), (True, 56))
                named += k["worst"] is not None
            self.assertLessEqual(named, runs * 0.05, (p_up, named))

    def test_same_rate_everywhere_names_nobody(self):
        self.crowd()
        k = self.run_kol()
        self.assertIsNone(k["worst"])
        d = P._blank(S1, E1)
        d["blocks"]["kol"] = k
        en = P.text(d, "en", names=True)
        # 21.12.: the 240 calls cover 30 days, not the week, and the sentence says so
        self.assertRegex(en, r"In the 30 days to \d+ \w+(?: \d{4})? no account stood out from the average\. All accounts "
                             r"together: 120 of 240")
        self.assertNotIn("average that week", en)
        hr = P.text(d, "hr", names=True)
        self.assertRegex(hr, r"U 30 dana do \S+ nijedan račun nije odskočio od prosjeka\. Svi računi zajedno: 120 od 240")
        self.assertNotIn("@", en)

    def test_clearly_worse_account_is_named_only_with_a_call_in_the_week(self):
        self.crowd()
        for i in range(12):                                            # 3 in the week, 9 before, none up
            self.call("Misser_1", f"M{i:02d}", (S1 + (i + 1) * DAY) if i < 3 else (S1 - (i - 2) * DAY), r24=-0.4)
        for i in range(12):                                            # as bad, but silent this week
            self.call("quiet", f"Q{i:02d}", S1 - (i + 1) * DAY, r24=-0.4)
        for i in range(KS.MIN_CLEAN - 1):                              # as bad, below the minimum
            self.call("few", f"F{i:02d}", (S1 + (i + 1) * DAY) if i < 3 else (S1 - (i - 2) * DAY), r24=-0.4)
        k = self.run_kol()
        self.assertEqual(k["worst"], {"h": "Misser_1", "n": 12, "k": 12})
        s = json.dumps(k)
        self.assertNotIn("hi", k["worst"])                             # the range is internal
        self.assertNotIn("quiet", s)
        self.assertNotIn("few", s)

    def test_ties_lowest_share_then_handle(self):
        self.crowd()
        for h in ("zeta", "Alfa"):
            for i in range(12):
                self.call(h, f"{h}{i:02d}", (S1 + (i + 1) * DAY) if i < 3 else (S1 - (i - 2) * DAY), r24=-0.4)
        self.assertEqual(self.run_kol()["worst"]["h"], "Alfa")

    def test_call_younger_than_a_day_changes_nothing(self):
        self.crowd()
        early = E1 + H                                                 # asked too early on purpose
        a = self.run_kol(early)
        for i in range(5):
            self.call("acc00", f"Y{i}", E1 - (i + 1) * H, r24=3.0)     # younger than 24 h at `early`
        self.assertEqual(self.run_kol(early), a)

    def test_no_calls_is_a_missing_block(self):
        self.k.commit()
        k = self.run_kol()
        self.assertEqual((k["ok"], k["done"], k["why"]), (False, True, [{"code": "kol_nema"}]))

    def test_unusual_handle_is_never_named(self):
        self.crowd()
        for i in range(12):
            self.call("bad<h>", f"B{i:02d}", (S1 + (i + 1) * DAY) if i < 3 else (S1 - (i - 2) * DAY), r24=-0.4)
        self.assertIsNone(self.run_kol()["worst"])


# ---------- step 1c: build, text, title, job -----------------------------------------------------------------------------

class Build(Base):
    def full(self, start=S1):
        self.week(start=S0, tag="p", hours=175)
        self.week(start=S1)
        self.dead("rb", S1 + 10 * H, at=0, token=MINT, name="Moon Cat / SOL")
        self.crash("rb", pre=5.0, bottom=0.04)
        for i in range(4):
            self.crash(f"w{i:03d}", flag=0)
        self.s.commit()
        self.crowd()
        for i in range(12):
            self.call("Misser_1", f"M{i:02d}", (S1 + (i + 1) * DAY) if i < 3 else (S1 - (i - 2) * DAY), r24=-0.4)
        self.k.commit()

    def test_file_text_and_title(self):
        self.full()
        d = P.build((S1, E1), NOW)
        path = P.file_of(S1)
        self.assertEqual(path, os.path.join(self.dir, "tjedno", "2026-12-14.json"))
        self.assertFalse(re.match(r"report-\d{4}-\d\d-\d\d\.html$", os.path.basename(path)))
        self.assertTrue(P.complete(d))
        self.assertEqual(d, P.load(path))
        self.assertEqual((d["tries"], d["final"], d["owner_only"]), (1, False, {"token": MINT}))
        self.assertLess(os.path.getsize(path), 4000)
        self.assertEqual(P.title(d, "en"), "MemeSonar weekly: 14 Dec 2026 to 20 Dec 2026")
        self.assertEqual(P.title(d, "hr"), "MemeSonar tjedno: 14.12.2026. do 20.12.2026.")
        en, hr = P.text(d, "en", names=True), P.text(d, "hr", names=True)
        for s in ("We tracked 31 pump.fun tokens that graduated", "One day later 65% of 31 tokens were still alive",
                  "From the week before (7 Dec 2026 to 13 Dec 2026), 67% of 30 tokens were still alive after seven days.",
                  "1 of the 5 tokens we could check crashed in their first six hours",
                  "The biggest: Moon Cat, graduated 14 Dec 2026 at 10:00 UTC. It was worth about $250,000 just before "
                  "the fall, 12 minutes after graduation, and then lost more than 99% of its price.",
                  "We measured 63 first calls (the first time an account posts a token) on 63 tokens from 21 X accounts",
                  "63% were up one day after the post, after a 3% trading cost.",
                  "The account that missed most: @Misser_1. In the 30 days to 20 Dec 2026, 12 of its 12 first calls "
                  "were not up a day later, after the same 3% trading cost. All accounts together: 132 of 252.",
                  "Not financial advice.", "How we measure: memesonar.app/graduation-survival"):
            self.assertIn(s, en)
        for s in ("Pratili smo 31 pump.fun token koji je bondao u tjednu od 14.12.2026. do 20.12.2026. Naš popis",
                  "Dan kasnije još je živjelo 65 % od 31 tokena",
                  "nakon sedam dana živjelo je 67 % od 30.",
                  "Najveći: Moon Cat, bondao 14.12.2026. u 10:00 UTC. Vrijedio je oko 250.000 $ tik prije pada, 12 "
                  "minuta nakon bondanja, a zatim je izgubio više od 99 % cijene.",
                  "Račun koji je najviše promašio: @Misser_1. U 30 dana do 20.12.2026., od 12 prvih poziva tog računa, "
                  "12 dan kasnije nije bilo u plusu nakon istog troška od 3 %. Svi računi zajedno: 132 od 252.",
                  "Nije financijski savjet."):
            self.assertIn(s, hr)
        # the same blocks in both languages, in the same order
        self.assertEqual(len(en.split("\n\n")), len(hr.split("\n\n")))
        self.assertEqual([len(b.split("\n")) for b in en.split("\n\n")], [len(b.split("\n")) for b in hr.split("\n\n")])
        self.assertEqual(len(en.split("\n\n")), 5)
        # names off (the default): no handle, no token name
        for lang in ("en", "hr"):
            plain = P.text(d, lang)
            self.assertEqual(plain, P.text(d, lang, names=False))
            for s in ("Misser_1", "@", "Moon Cat"):
                self.assertNotIn(s, plain)
            self.assertEqual(len(plain.split("\n\n")), 5)
        self.assertIn("One account missed clearly more than the rest. In the 30 days to 20 Dec 2026, 12 of its 12",
                      P.text(d, "en"))
        self.assertIn("The biggest was worth about $250,000", P.text(d, "en"))
        self.assertIn("Jedan račun promašio je jasno više od ostalih. U 30 dana do", P.text(d, "hr"))
        self.assertIn("Najveći je vrijedio oko 250.000 $", P.text(d, "hr"))
        # no wallet-length string anywhere but owner_only.token; no em dash; nothing of the creator
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(B58.findall(raw), [MINT])
        self.assertEqual(raw.count(MINT), 1)
        for t in (en, hr, P.text(d, "en"), P.text(d, "hr"), P.title(d, "en"), P.title(d, "hr")):
            self.assertEqual(B58.findall(t), [])
            self.assertNotIn("\u2014", t)
            self.assertNotIn("\u2013", t)
        self.assertNotIn("creator", raw)
        self.assertNotIn("pool", raw.replace("pools", ""))

    def test_templates_same_keys_and_no_other_digits(self):
        self.assertEqual(set(P.T["en"]), set(P.T["hr"]))
        for lang in ("en", "hr"):
            for k, v in P.T[lang].items():
                self.assertEqual(set(re.findall(r"\d+", re.sub(r"\{\w+\}", "", v))) - {"3", "90", "30", "00"}, set(), (lang, k))
                self.assertNotIn("\u2014", v)
                self.assertEqual(sorted(re.findall(r"\{(\w+)\}", v)), sorted(re.findall(r"\{(\w+)\}", P.T["en"][k])), k)
        self.assertNotIn("buy", " ".join(P.T["en"].values()).lower())
        self.assertNotIn("kupi", " ".join(P.T["hr"].values()).lower())

    def test_number_formats(self):
        self.assertEqual((P._pct(0.18, "en"), P._pct(0.18, "hr")), ("18%", "18 %"))
        self.assertEqual((P._pct(0.026, "en"), P._pct(0.026, "hr")), ("2.6%", "2,6 %"))
        self.assertEqual((P._pct(0.0996, "en"), P._pct(0.05, "en"), P._pct(0, "en")), ("10%", "5%", "0%"))
        self.assertEqual((P._num(5473, "en"), P._num(5473, "hr")), ("5,473", "5.473"))
        self.assertEqual((P._about(1234567, "en"), P._about(86400, "hr"), P._about(42, "en")),
                         ("1,200,000", "86.000", "42"))

    def test_no_double_full_stop_in_any_text(self):
        """21.12. (reviews 0-T-D4, 1-TJ-B2): the Croatian date ends with a full stop, the sentence must not add one."""
        self.full()
        d = P.build((S1, E1), NOW)
        for src in (d, sample()):
            for lang in ("en", "hr"):
                for names in (False, True):
                    self.assertNotIn("..", P.text(src, lang, names))
                self.assertNotIn("..", P.title(src, lang))
        self.assertIn("u tjednu od 14.12.2026. do 20.12.2026. Naš popis", P.text(d, "hr"))

    def test_words_follow_the_count(self):
        """21.12. (review 0-T-D5): 1, 2-4 and 5+ in Croatian (11-14 as 5+, 21 as 1, 22 as 2), 1 and more in English."""
        got = {n: P._pl(n, "hr", ("a", "b", "c")) for n in (0, 1, 2, 4, 5, 11, 12, 14, 21, 22, 25, 101, 111, 112, 1234)}
        self.assertEqual("".join(got.values()), "cabbcccc" + "abc" + "accb")
        self.assertEqual([P._pl(n, "en", ("a", "b", "c")) for n in (0, 1, 2, 11, 21)], ["c", "a", "c", "c", "c"])
        self.assertEqual({k: len(v) for k, v in P.W["en"].items()}, {k: 3 for k in P.W["hr"]})

        def text(lang, n=1900, k=1100, m=12, calls=640, toks=500, accs=56, wn=14, wk=14, K=2270, N=2740, worst=True):
            d = sample()
            d["blocks"]["grad"]["n"] = n
            d["blocks"]["rug"]["k"] = k
            d["blocks"]["rug"]["worst"]["min"] = m
            d["blocks"]["kol"].update(n=calls, t=toks, a=accs, K=K, N=N,
                                      worst={"h": "Misser_1", "n": wn, "k": wk} if worst else None)
            return P.text(d, lang, names=True)
        hr = {n: text("hr", n=n, k=n, m=n, calls=n, toks=n, wn=n, wk=n) for n in (1, 2, 5, 11, 21, 22)}
        for n, tok, fell, mins, calls, toks, ncalls, were in (
                (1, "token koji je bondao", "se srušio u prvih šest sati i nije se oporavio", "minutu", "prvi poziv",
                 "tokenu", "prvog poziva", "nije bio"),
                (2, "tokena koja su bondala", "su se srušila u prvih šest sati i nisu se oporavila", "minute",
                 "prva poziva", "tokena", "prva poziva", "nisu bila"),
                (5, "tokena koji su bondali", "se srušilo u prvih šest sati i nije se oporavilo", "minuta",
                 "prvih poziva", "tokena", "prvih poziva", "nije bilo"),
                (11, "tokena koji su bondali", "se srušilo u prvih šest sati i nije se oporavilo", "minuta",
                 "prvih poziva", "tokena", "prvih poziva", "nije bilo"),
                (21, "token koji je bondao", "se srušio u prvih šest sati i nije se oporavio", "minutu", "prvi poziv",
                 "tokenu", "prvog poziva", "nije bio"),
                (22, "tokena koja su bondala", "su se srušila u prvih šest sati i nisu se oporavila", "minute",
                 "prva poziva", "tokena", "prva poziva", "nisu bila")):
            for s in (f"Pratili smo {n} pump.fun {tok} u tjednu od", f", {n} {fell} unutar tih šest sati.",
                      f"tik prije pada, {n} {mins} nakon bondanja", f"Izmjerili smo {n} {calls} (prvi put",
                      f" na {n} {toks} s 56 X računa.", f"od {n} {ncalls} tog računa, {n} dan kasnije {were} u plusu"):
                self.assertIn(s, hr[n], (n, s))
        self.assertIn("Izmjerili smo 1.234 prva poziva", text("hr", calls=1234))
        self.assertIn("Svi računi zajedno: 1 od 21 prvog poziva dan kasnije nije bio u plusu.",
                      text("hr", K=1, N=21, worst=False))
        self.assertIn("Svi računi zajedno: 3 od 12 prvih poziva dan kasnije nisu bila u plusu.",
                      text("hr", K=3, N=12, worst=False))
        en = text("en", n=1, k=1, m=1, calls=1, toks=1, accs=1, wn=1, wk=1)
        for s in ("We tracked 1 pump.fun token that graduated", "1 of the 1,600 tokens we could check crashed in their first six hours and did",
                  "the fall, 1 minute after graduation", "We measured 1 first call (the first time",
                  " on 1 token from 1 X account that week.", "1 of its 1 first call was not up a day later"):
            self.assertIn(s, en)
        self.assertIn("All accounts together: 1 of 12 first calls was not up a day later.",
                      text("en", K=1, N=12, worst=False))
        for n in (2, 11, 21):
            en = text("en", n=n, k=n, m=n, calls=n, toks=n, accs=n, wn=n, wk=n)
            for s in (f"We tracked {n} pump.fun tokens that", "crashed in their first six hours and did not recover within",
                      f"{n} minutes after", f"We measured {n} first calls (", f"on {n} tokens from {n} X accounts that",
                      f"{n} of its {n} first calls were not up"):
                self.assertIn(s, en)

    def test_collection_down_sentence(self):
        for i in range(30):
            self.alive(f"g{i:02d}", S1 + i * H + 60)
        self.s.commit()
        self.kro().close()
        d = P.build((S1, E1), NOW)
        self.assertIn("Our collection was down for part of that week.", P.text(d, "en"))
        self.assertIn("Naše skupljanje dio tog tjedna nije radilo.", P.text(d, "hr"))

    def test_complete_file_is_kept_unless_forced(self):
        self.full()
        d = P.build((S1, E1), NOW)
        with mock.patch.object(P, "week_rows", side_effect=AssertionError("read")), \
                mock.patch.object(P, "kol", side_effect=AssertionError("read")):
            again = P.build((S1, E1), NOW + DAY)
        self.assertEqual(again, d)
        self.call("acc00", "NEW", S1 + 4 * DAY, r24=0.9)
        self.k.commit()
        forced = P.build((S1, E1), NOW + DAY, force=True)
        self.assertEqual((forced["tries"], forced["built"]), (1, NOW + DAY))
        self.assertEqual(forced["blocks"]["kol"]["n"], d["blocks"]["kol"]["n"] + 1)

    def test_retry_computes_only_blocks_not_done(self):
        self.week(start=S0, tag="p", hours=175)
        self.week(start=S1)
        self.s.commit()
        d = P.build((S1, E1), NOW)                                     # no kol.db yet
        self.assertEqual([b for b in P.BLOCKS if d["blocks"][b]["done"]], ["grad", "prev", "rug"])
        self.assertEqual(d["blocks"]["kol"]["why"], [{"code": "nema_baze", "what": "kol"}])
        self.assertFalse(P.complete(d))
        self.assertNotIn("Influencer calls", P.text(d, "en"))
        self.assertEqual(P.todo(NOW), [(S0, S1), (S1, E1)])
        self.crowd()
        self.k.commit()
        with mock.patch.object(P, "week_rows", side_effect=AssertionError("read again")):
            d2 = P.build((S1, E1), NOW + DAY)
        self.assertEqual((d2["tries"], d2["final"]), (2, False))
        self.assertTrue(P.complete(d2))
        self.assertEqual(d2["blocks"]["grad"], d["blocks"]["grad"])
        self.assertIn("Influencer calls", P.text(d2, "en"))

    def test_missing_databases_give_a_file_with_reasons_and_three_tries(self):
        out = []
        for i in range(4):
            self.assertEqual(P.main(["now", "2026-12-14", "--dan"], clock=lambda: NOW + i, out=out.append), 0)
        d = P.load(P.file_of(S1))
        self.assertEqual(d["blocks"]["grad"]["why"], [{"code": "nema_baze", "what": "survival"}])
        self.assertEqual(d["blocks"]["kol"]["why"], [{"code": "nema_baze", "what": "kol"}])
        self.assertEqual((d["tries"], d["final"]), (1, False))        # `now` always starts over (force)
        for i in range(5):
            d = P.build((S1, E1), NOW + 10 + i)
        self.assertEqual((d["tries"], d["final"], d["built"]), (P.MAX_TRIES, True, NOW + 11))
        self.assertTrue(P.complete(d))
        en = P.text(d, "en")
        self.assertEqual(len(en.split("\n\n")), 2)                     # intro and foot only
        self.assertFalse(os.path.exists(self.sdb))                     # a read-only open never creates the file
        self.assertFalse(os.path.exists(self.kdb))

    def test_broken_block_never_raises(self):
        self.full()
        with mock.patch.object(P, "kol", side_effect=RuntimeError("x")), \
                mock.patch.object(P, "rug", side_effect=ValueError("y")):
            d = P.build((S1, E1), NOW)
        self.assertTrue(d["blocks"]["grad"]["done"])
        self.assertEqual(d["blocks"]["rug"]["why"], [{"code": "greska", "what": "ValueError"}])
        self.assertEqual(d["blocks"]["kol"]["why"], [{"code": "greska", "what": "RuntimeError"}])

    def test_fresh_only_for_a_complete_file_of_the_last_day(self):
        self.assertFalse(P.fresh(NOW))
        self.week()
        self.s.commit()
        P.build((S1, E1), NOW)                                         # kol missing: not complete
        self.assertFalse(P.fresh(NOW + H))
        self.crowd()
        self.k.commit()
        P.build((S1, E1), NOW + H)
        self.assertTrue(P.fresh(NOW + 2 * H))
        self.assertFalse(P.fresh(NOW + H + DAY + 1))
        with mock.patch.object(P, "listing", side_effect=OSError("x")):
            self.assertFalse(P.fresh(NOW + 2 * H))

    def test_week_closed_with_nothing_measured_is_not_ready(self):
        """21.12. (review 1-TJ-B4): no database on three nights makes the file final, but there is nothing to read."""
        from report import dnevni
        for i in range(3):
            d = P.build((S1, E1), NOW + i)
        self.assertTrue(d["final"] and P.complete(d))
        self.assertFalse(P.fresh(NOW + H))
        self.assertNotIn("Tjedni pregled je spreman (vidi ga samo vlasnik): /tjedni-pregled", dnevni.ukratko({}, None, NOW + H))

    def test_file_of_the_wrong_shape_is_rebuilt(self):
        """21.12. (review 1-TJ-B5): valid JSON whose block is not an object must not stop the night job."""
        self.week(start=S0, tag="p")
        self.s.commit()
        self.crowd(start=S0)
        self.k.commit()
        os.makedirs(P.folder(), exist_ok=True)
        for bad in (5, [1], "x", None):
            d = P._blank(S0, S1)
            d["blocks"]["grad"] = bad
            with open(P.file_of(S0), "w", encoding="utf-8") as f:
                json.dump(d, f)
            self.assertIsNone(P.load(P.file_of(S0)), bad)
            self.assertEqual(P.todo(NOW)[0], (S0, S1))
            self.assertFalse(P.fresh(NOW))
            out = []
            self.assertEqual(P.job(now=NOW, clock=lambda: NOW, out=out.append), 0)
            self.assertIn("week 2026-12-07", out[0])
            self.assertIn("blocks done 4/4", out[0])
            self.assertTrue(P.complete(P.load(P.file_of(S0))))


class Job(Base):
    def test_outside_the_night_nothing_is_read(self):
        out = []
        with mock.patch.object(P, "_ro", side_effect=AssertionError("read")), \
                mock.patch.object(P, "todo", side_effect=AssertionError("listed")):
            self.assertEqual(P.job(now=NOW + 9 * H, out=out.append), 0)            # 13:00 in Zagreb
            self.assertEqual(P.main(["now", "2026-12-14"], clock=lambda: NOW + 9 * H, out=out.append), 0)
        self.assertEqual(len(out), 2)
        self.assertIn("outside 01-06", out[0])
        self.assertFalse(os.path.exists(P.folder()))
        self.assertTrue(P.night(NOW))
        self.assertFalse(P.night(NOW + 2 * H))                                     # 06:00 in Zagreb
        self.assertFalse(P.closing(NOW + H + 44 * 60))                             # 05:44
        self.assertTrue(P.closing(NOW + H + 45 * 60))                              # 05:45

    def test_one_week_a_night_oldest_first_with_a_log_line(self):
        self.week(start=S0, tag="p", hours=175)
        self.week(start=S1)
        self.s.commit()
        self.crowd()
        self.crowd(start=S0, n_acc=3)
        self.k.commit()
        out = []
        self.assertEqual(P.job(now=NOW, clock=lambda: NOW, out=out.append), 0)
        self.assertEqual(P.listing(), ["2026-12-07"])
        self.assertRegex(out[0], r"^tjedno: week 2026-12-07 in \d+\.\d s, pools read 30, blocks done 4/4, try 1$")
        self.assertEqual(P.job(now=NOW, clock=lambda: NOW, out=out.append), 0)
        self.assertEqual(P.listing(), ["2026-12-14", "2026-12-07"])
        self.assertIn("pools read 60", out[1])
        self.assertEqual(P.job(now=NOW, clock=lambda: NOW, out=out.append), 0)
        self.assertEqual(out[2], "tjedno: no week to build")

    def test_a_start_too_late_in_the_night_uses_no_try(self):
        late, out = NOW + H + 46 * 60, []                                          # 05:46 in Zagreb
        for _ in range(3):
            self.assertEqual(P.job(now=late, clock=lambda: late, out=out.append), 0)
        self.assertEqual(P.main(["now", "2026-12-14"], clock=lambda: late, out=out.append), 0)
        self.assertEqual(out, ["tjedno: too close to the end of the night, nothing read"] * 4)
        self.assertEqual(P.listing(), [])                                          # no file, no try used
        self.assertEqual(P.main(["now", "2026-12-14", "--dan"], clock=lambda: late, out=out.append), 0)
        self.assertEqual(P.listing(), ["2026-12-14"])                              # the owner's --dan still works

    def test_stop_at_the_end_of_the_night_leaves_blocks_not_done(self):
        self.week()
        self.s.commit()
        self.crowd()
        self.k.commit()
        late = NOW + H + 50 * 60                                                   # 05:50 in Zagreb
        out = []
        self.assertEqual(P.job(now=NOW, clock=lambda: late, out=out.append), 0)
        d = P.load(P.file_of(S0))
        for b in P.BLOCKS:                                                         # nothing was started
            self.assertEqual((d["blocks"][b]["done"], d["blocks"][b]["why"]), (False, [{"code": "stop"}]), b)
        self.assertEqual(d["tries"], 1)
        self.assertIn("stopped before the end of the night", out[0])
        # the stop also works in the middle of a block
        calls = []

        def stop():
            calls.append(1)
            return len(calls) > 1
        d = P.build((S1, E1), NOW, stop=stop)
        self.assertFalse(d["blocks"]["grad"]["done"])
        self.assertEqual(d["blocks"]["grad"]["why"], [{"code": "stop"}])

    def test_night_that_ends_in_the_survival_reads_still_has_the_calls(self):
        """21.12. (review 0-T-D7): the stop comes at the first pool, on every night; the calls block is done on the
        first one, so the final file is not empty."""
        self.week()
        self.s.commit()
        self.crowd()
        self.k.commit()
        inside = []
        rows = P.week_rows

        def slow(*a, **kw):
            inside.append(1)
            return rows(*a, **kw)
        with mock.patch.object(P, "week_rows", side_effect=slow):
            d = P.build((S1, E1), NOW, stop=lambda: bool(inside))
        self.assertTrue(d["blocks"]["kol"]["done"] and d["blocks"]["kol"]["ok"])
        for b in ("grad", "rug", "prev"):
            self.assertEqual((d["blocks"][b]["done"], d["blocks"][b]["why"]), (False, [{"code": "stop"}]), b)
        with mock.patch.object(P, "kol", side_effect=AssertionError("read again")), \
                mock.patch.object(P, "week_rows", side_effect=slow):
            for i in (1, 2):
                d = P.build((S1, E1), NOW + i * DAY, stop=lambda: bool(inside))
        self.assertTrue(d["final"])
        self.assertIn("Influencer calls", P.text(d, "en"))
        self.assertTrue(P.fresh(NOW + 2 * DAY + H))

    def test_bad_arguments(self):
        out = []
        self.assertEqual(P.main([], out=out.append), 0)
        self.assertEqual(P.main(["now", "2026-12-21", "--dan"], clock=lambda: NOW, out=out.append), 0)   # not closed
        self.assertEqual(P.main(["now", "x", "--dan"], clock=lambda: NOW, out=out.append), 0)
        self.assertIn("usage", out[0])
        self.assertIn("not a closed week", out[1])
        self.assertEqual(P.listing(), [])

    def test_module_imports_nothing_that_sends(self):
        with open(P.__file__, encoding="utf-8") as f:
            src = f.read()
        names = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names |= {node.module or ""} | {f"{node.module}.{a.name}" for a in node.names}
        for bad in ("report.mail", "report.dump", "mail", "dump", "urllib", "urllib.request", "http", "http.client",
                    "socket", "smtplib", "requests", "subprocess", "share", "trade", "trade.settings"):
            self.assertNotIn(bad, names)
        for word in ("TJEDNO-B64", "send(", "emit(", "tjedno_log"):
            self.assertNotIn(word, src)


# ---------- step 2: the owner's page and its route -----------------------------------------------------------------------

def sample(start=S1, tries=1, **blocks):
    """A stored week as build() writes it, with every block filled (hostile strings come through `blocks`)."""
    d = P._blank(start, start + WEEK)
    d["blocks"]["grad"] = {"done": True, "ok": True, "why": [{"code": "rupa", "h": 3}], "n": 1900, "live": 1700,
                           "p24": 0.18, "n24": 1700, "gap_h": 3, "down": False}
    d["blocks"]["prev"] = {"done": True, "ok": True, "why": [], "e1": start - WEEK, "e2": start, "p7": 0.026, "n7": 1650}
    d["blocks"]["rug"] = {"done": True, "ok": True, "why": [{"code": "rug_preskocen", "c": 1}], "m": 1600, "k": 1100,
                          "skipped": 1, "worst": {"name": "Moon Cat", "created_ts": start + 10 * H, "x": 250000.0,
                                                  "min": 12, "p": 0.97}}
    d["blocks"]["kol"] = {"done": True, "ok": True, "why": [], "n": 640, "t": 500, "a": 56, "up": 0.17, "loss": 0.23,
                          "K": 2270, "N": 2740, "worst": {"h": "Misser_1", "n": 14, "k": 14}}
    d["blocks"].update(blocks)
    d.update(built=NOW, tries=tries, owner_only={"token": MINT})
    return d


class Page(Base):
    def put(self, d, name=None):
        os.makedirs(P.folder(), exist_ok=True)
        with open(os.path.join(P.folder(), (name or d["monday"]) + ".json"), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def test_empty_folder(self):
        from ui import pregledstr as PS
        title, body = PS.page({})
        self.assertEqual(title, "Tjedni pregled")
        self.assertIn("Još nema nijednog tjednog pregleda", body)
        self.assertNotIn("<textarea", body)
        self.assertFalse(os.path.exists(P.folder()))                   # a page view creates nothing

    def test_markup_defaults_and_parameters(self):
        from ui import pregledstr as PS
        for i in range(6):
            self.put(sample(S0 + i * WEEK))
        newest = P.monday(S0 + 5 * WEEK)
        _t, body = PS.page({})
        order = ["<h1>Tjedni pregled za Substack</h1>", f"tjedan={newest}", ">EN</a>", "S imenima", "id=tp-naslov",
                 "Kopiraj naslov", "<textarea id=tp-tekst", "Kopiraj tekst", "Pogledaj token prije objave",
                 "Što nije ušlo i zašto", "Ovaj tekst nitko ne objavljuje umjesto tebe. Pročitaj ga, zalijepi u "
                 "Substack i objavi sam.", "document.execCommand('copy')", "navigator.clipboard"]
        at = [body.index(x) for x in order]
        self.assertEqual(at, sorted(at))
        self.assertEqual(len(set(re.findall(r"tjedan=(\d{4}-\d\d-\d\d)&amp;lang=en&amp;imena=0\"(?: class=on)?>\d", body))), 4)
        self.assertNotIn(P.monday(S0), body)                           # only the last four weeks are linked
        self.assertIn('value="MemeSonar weekly: 11 Jan 2027 to 17 Jan 2027"', body)   # English, the newest week
        self.assertIn("One account missed clearly more than the rest.", body)          # names off
        self.assertNotIn("Misser_1", body)
        self.assertNotIn("Moon Cat", body)
        self.assertIn(f'href="/token/{MINT}"', body)
        self.assertEqual(body.count(MINT), 1)
        self.assertIn("Skupljanje: 3 sata tog tjedna prošla su bez ijednog novog tokena.", body)
        self.assertIn("Rug: 1 kandidat preskočen jer cijena prije pada nije potvrđena.", body)
        for css in ("height:60vh", "font-size:16px", "min-height:44px", "width:100%", "flex-wrap:wrap"):
            self.assertIn(css, body)
        _t, hr = PS.page({"tjedan": "2026-12-14", "lang": "hr", "imena": "1"})
        self.assertIn('value="MemeSonar tjedno: 14.12.2026. do 20.12.2026."', hr)
        self.assertIn("@Misser_1", hr)
        self.assertIn("Najveći: Moon Cat, bondao", hr)
        self.assertIn("tjedan=2026-12-14&amp;lang=hr&amp;imena=0", hr)
        # anything outside the fixed sets falls back to the defaults; a path is never built from the query
        for qs in ({"tjedan": "../x"}, {"tjedan": "2026-11-30"}, {"tjedan": "2031-01-06"}, {"tjedan": "2026-12-14x"},
                   {"lang": "de"}, {"imena": "yes"}, {"lang": ["hr"], "imena": ["1"], "tjedan": "../../etc/passwd"},
                   {"tjedan": '"><script>'}):
            with mock.patch.object(P, "load", wraps=P.load) as ld:
                _t, got = PS.page(qs)
            self.assertEqual(ld.call_args[0][0], os.path.join(P.folder(), newest + ".json"), qs)
            if "lang" not in qs or qs["lang"] == "de":
                self.assertEqual(got, body, qs)
            self.assertNotIn("<script>'", got)
            self.assertNotIn("passwd", got)

    def test_no_rug_no_link_and_everything_in(self):
        from ui import pregledstr as PS
        d = sample()
        d["blocks"]["rug"].update(worst=None, why=[])
        d["blocks"]["grad"]["why"] = []
        self.put(d)
        _t, body = PS.page({})
        self.assertNotIn("/token/", body)
        self.assertNotIn(MINT, body)
        self.assertIn("Sve je ušlo.", body)

    def test_hostile_text_in_the_file_is_escaped(self):
        from ui import pregledstr as PS
        bad = '</textarea><script>alert(1)</script>"><img src=x onerror=1>'
        d = sample()
        d["blocks"]["rug"]["worst"]["name"] = bad
        d["blocks"]["kol"]["worst"]["h"] = bad
        d["blocks"]["grad"]["why"] = [{"code": "rupa", "h": bad}, {"code": bad}, bad]
        d["blocks"]["rug"]["why"] = [{"code": "rug_preskocen", "c": bad}]
        d["owner_only"] = {"token": bad}
        self.put(d)
        for qs in ({}, {"imena": "1"}, {"imena": "1", "lang": "hr"}):
            _t, body = PS.page(qs)
            self.assertNotIn("<img", body)
            self.assertNotIn("alert(1)</script>", body)
            self.assertEqual(body.count("</textarea>"), 1)
            self.assertEqual(body.count("<script>"), 1)
            self.assertNotIn("/token/", body)
        self.assertIn("&lt;/textarea&gt;", PS.page({"imena": "1"})[1])
        self.assertIn("One account missed clearly more than the rest.", PS.page({"imena": "1"})[1])   # not a handle
        # a file that is not ours, or broken numbers, never breaks the page
        with open(os.path.join(P.folder(), "2026-12-21.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIn("ne može se pročitati", PS.page({})[1])
        d = sample(S1 + WEEK)
        d["blocks"]["kol"]["up"] = "x"
        self.put(d)
        self.assertIn("ne može se pročitati", PS.page({})[1])

    def test_an_unfinished_week_says_so_above_the_copy_buttons(self):
        from ui import pregledstr as PS
        d = sample()
        self.put(d)
        self.assertNotIn(PS.UNFINISHED, PS.page({})[1])
        d["blocks"]["kol"] = {"done": False, "ok": False, "why": [{"code": "stop"}]}
        self.put(d)
        body = PS.page({})[1]
        self.assertLess(body.index(PS.UNFINISHED), body.index("id=tp-naslov"))
        self.assertEqual(body.count(PS.UNFINISHED), 2)                             # and in the list below, as before
        d.update(final=True, tries=3)
        self.put(d)
        self.assertNotIn(PS.UNFINISHED, PS.page({})[1])

    def test_missing_lines(self):
        from ui import pregledstr as PS
        d = P._blank(S1, E1)
        d["blocks"]["grad"] = {"done": False, "ok": True, "n": 5,
                               "why": [{"code": "nedovrseno", "x": 25, "n": 30, "h": 24}]}
        d["blocks"]["prev"] = {"done": True, "ok": False, "why": [{"code": "prvi_tjedan"}]}
        d["blocks"]["rug"] = {"done": False, "ok": False, "why": [{"code": "stop"}]}
        d["blocks"]["kol"] = {"done": False, "ok": False, "why": [{"code": "nema_baze", "what": "kol"}]}
        got = PS.missing(d)
        self.assertEqual(got[0], "Preživljavanje nakon jednog dana: očitanja još nisu stigla dovoljno daleko za 25 od "
                                 "30 tokena.")
        self.assertEqual(len(got), 5)
        self.assertIn("pokušat će se ponovno sljedeće noći", got[-1])
        d.update(final=True, tries=3)
        self.assertIn("zaključen", PS.missing(d)[-1])
        for line in got + PS.missing(d):                               # no internal constant is shown as a rule
            self.assertNotIn("0,9", line)
            self.assertNotIn("90 %", line)
        codes = {"nema_baze", "greska", "stop", "nema_tokena", "nema_tokena_prije", "premalo", "nedovrseno", "rupa",
                 "prvi_tjedan", "rug_nema_ocitanja", "rug_preskocen", "kol_nema", "kol_malo"}
        with open(P.__file__, encoding="utf-8") as f:
            src = f.read()
        used = set(re.findall(r'"code": "(\w+)"', src)) | set(re.findall(r'_failed\("(\w+)"', src))
        self.assertEqual(used, codes)
        for c in codes:
            self.assertTrue(PS._why(c, {}), c)
        # 21.12. (review 0-T-D5): the reason follows its count
        for n, hours, skipped in ((1, "1 sat tog tjedna prošao je", "1 kandidat preskočen jer"),
                                  (2, "2 sata tog tjedna prošla su", "2 kandidata preskočena jer"),
                                  (5, "5 sati tog tjedna prošlo je", "5 kandidata preskočeno jer"),
                                  (11, "11 sati tog tjedna prošlo je", "11 kandidata preskočeno jer"),
                                  (21, "21 sat tog tjedna prošao je", "21 kandidat preskočen jer"),
                                  (22, "22 sata tog tjedna prošla su", "22 kandidata preskočena jer")):
            self.assertEqual(PS._why("rupa", {"h": n}), f"Skupljanje: {hours} bez ijednog novog tokena.")
            self.assertEqual(PS._why("rug_preskocen", {"c": n}), f"Rug: {skipped} cijena prije pada nije potvrđena.")

    def test_reason_of_the_wrong_shape_gives_the_card_not_an_error(self):
        """21.12. (review 1-TJ-B5): a hand-edited file must not turn the owner's page into the error page."""
        from ui import pregledstr as PS
        for bad in (-5, 1e30, float("nan"), True, {"code": "rupa"}):
            d = sample()
            d["blocks"]["rug"]["why"] = bad
            self.put(d)
            _t, body = PS.page({})                                     # must not raise
            self.assertIn("Tjedni pregled za Substack", body)
            if not isinstance(bad, dict):
                self.assertIn("Datoteka ovog tjedna ne može se pročitati.", body)
                self.assertNotIn("<textarea", body)
        for bad in (5, [1]):
            d = sample()
            d["blocks"]["grad"] = bad
            self.put(d)
            self.assertIn("Datoteka ovog tjedna ne može se pročitati.", PS.page({})[1])


class Route(unittest.TestCase):
    """Through run_ui: only the owner gets the page; everyone else is refused before anything is read."""

    def setUp(self):
        import importlib
        import threading
        import urllib.request
        from league import profiles, roles
        from league import store as lstore
        from trade import settings
        self.d = tempfile.mkdtemp()
        self.mods = (lstore, settings, roles)
        self.old = (lstore.DB, settings.DB, dict(os.environ))
        lstore.DB, settings.DB = os.path.join(self.d, "league.db"), os.path.join(self.d, "trade.db")
        os.environ.update(DATA_DIR=self.d, UI_USERS="Ivan,Jure", UI_PASS_IVAN="ivanpw", UI_PASS_JURE="jurepw",
                          TRADE_OWNER="Jure", KOL_DB=os.path.join(self.d, "kol.db"))
        for k in ("UI_ADMINS", "SITE_URL", "APP_URL", "UI_PASSWORD", "MCP_API_KEY"):
            os.environ.pop(k, None)
        profiles.reset_cache()
        roles.reset_cache()
        import run_ui
        importlib.reload(run_ui)
        self.ui = run_ui
        self.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        self.srv.verbose = False
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        self.opener = urllib.request.build_opener(NoRedirect)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        lstore, settings, roles = self.mods
        lstore.DB, settings.DB = self.old[0], self.old[1]
        os.environ.clear()
        os.environ.update(self.old[2])
        roles.reset_cache()
        shutil.rmtree(self.d, ignore_errors=True)

    def call(self, path, data=None, cookie=""):
        import urllib.error
        import urllib.parse
        import urllib.request
        h = {"Cookie": cookie} if cookie else {}
        if data is not None:
            h["Origin"] = self.base
            data = {**data, "_csrf": self.ui.csrf_token(cookie.split("=", 1)[1] if cookie else "")}
        req = urllib.request.Request(self.base + path, headers=h,
                                     data=urllib.parse.urlencode(data).encode() if data is not None else None)
        try:
            r = self.opener.open(req)
        except urllib.error.HTTPError as e:
            r = e
        return r.code, r.headers, r.read().decode("utf-8", "replace")

    def login(self, name, pw):
        code, hdr, _ = self.call("/prijava", {"name": name, "pw": pw, "next": "/"})
        self.assertEqual(code, 303)
        return hdr["Set-Cookie"].split(";")[0]

    def test_owner_only_and_nothing_read_for_anyone_else(self):
        from ui import pregledstr as PS
        os.makedirs(P.folder(), exist_ok=True)
        with open(os.path.join(P.folder(), "2026-12-14.json"), "w", encoding="utf-8") as f:
            json.dump(sample(), f)
        jure, ivan = self.login("Jure", "jurepw"), self.login("Ivan", "ivanpw")
        with mock.patch.object(PS, "page", side_effect=AssertionError("built")), \
                mock.patch.object(P, "listing", side_effect=AssertionError("listed")), \
                mock.patch.object(P, "load", side_effect=AssertionError("read")):
            code, _h, body = self.call("/tjedni-pregled?tjedan=2026-12-14", cookie=ivan)
            self.assertEqual(code, 403)
            self.assertNotIn("MemeSonar weekly", body)
            self.assertNotIn(MINT, body)
            self.assertIn(self.call("/tjedni-pregled")[0], (302, 303, 401))            # logged out
        code, hdr, body = self.call("/tjedni-pregled", cookie=jure)
        self.assertEqual(code, 200)
        self.assertIn("MemeSonar weekly: 14 Dec 2026 to 20 Dec 2026", body)
        self.assertIn("Kopiraj tekst", body)
        self.assertIn("noindex", (hdr.get("X-Robots-Tag") or "") + body)
        code, _h, body = self.call("/tjedni-pregled?lang=hr&imena=1", cookie=jure)
        self.assertIn("@Misser_1", body)
        self.assertNotIn("/tjedni-pregled", self.call("/sitemap.xml")[2])
        self.assertNotIn("tjedni-pregled", self.call("/robots.txt")[2])


# ---------- step 3: the line in the morning report ---------------------------------------------------------------------

class ReportLine(Base):
    LINE = "Tjedni pregled je spreman (vidi ga samo vlasnik): /tjedni-pregled"

    def test_line_only_with_a_fresh_complete_file(self):
        from report import dnevni
        base = dnevni.ukratko({}, None, NOW)
        self.assertNotIn(self.LINE, base)                              # no file: the summary is as before
        self.week()
        self.s.commit()
        P.build((S1, E1), NOW)                                         # incomplete (no kol.db)
        self.assertEqual(dnevni.ukratko({}, None, NOW + H), base)
        self.crowd()
        self.k.commit()
        d = P.build((S1, E1), NOW + H)
        self.assertTrue(P.complete(d))
        got = dnevni.ukratko({}, None, NOW + 4 * H)
        self.assertEqual(got, base + [self.LINE])
        self.assertFalse(re.search(r"\d", self.LINE))                  # no number of the draft goes into the mail
        self.assertEqual(dnevni.ukratko({}, None, NOW + H + DAY + 60), base)     # older than a day
        with mock.patch.object(P, "fresh", side_effect=RuntimeError("x")):
            self.assertEqual(dnevni.ukratko({}, None, NOW + 4 * H), base)


# ---------- last: menu, role and English ----------------------------------------------------------------------------------

class MenuAndEnglish(Page):
    """The owner's menu row, the role table, and an English walk of every state of the page with only the static
    dictionary ui/i18n_en.json: a segment it would queue for the paid machine translation fails the test."""

    def walk(self, html):
        from ui import i18n
        missing = []
        i18n._load()
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_auto", {}), \
                    mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
                names = i18n._NAMES.set(i18n._names_rx(html))
                try:
                    out = i18n._walk(html)
                finally:
                    i18n._NAMES.reset(names)
        finally:
            i18n.LANG.reset(tok)
        return missing, out

    def test_menu_row_and_role(self):
        from league import roles
        from ui import html as UH
        row = [p for p in UH.VLASNIK if p["href"] == "/tjedni-pregled"]
        self.assertEqual(len(row), 1)
        self.assertEqual(UH.VLASNIK[-1]["href"], "/tjedni-pregled")
        self.assertEqual((row[0]["name"], row[0]["desc"]), ("Tjedni pregled", "Tjedni tekst s brojkama za Substack."))
        for r in ("osnovni", "prijatelj"):
            self.assertEqual(roles.deny_get("/tjedni-pregled", r), "admin")
        self.assertIsNone(roles.deny_get("/tjedni-pregled", "admin"))
        self.assertNotIn("/tjedni-pregled", UH._pages_json())          # not in the search list every user gets
        self.assertIn("/tjedni-pregled", [p["href"] for p in UH.pages_extra("admin", owner=True)])
        self.assertNotIn("/tjedni-pregled", [p["href"] for p in UH.pages_extra("admin", owner=False)])

    def test_english_walk_has_no_missing_segment(self):
        from ui import html as UH
        from ui import pregledstr as PS
        pages = [PS.page({})[1]]                                       # no file yet
        first = sample()
        first["blocks"]["grad"]["why"] = [{"code": "rupa", "h": 5}]
        first["blocks"]["rug"]["why"] = [{"code": "rug_preskocen", "c": 5}]
        self.put(first)
        pages += [PS.page({})[1], PS.page({"lang": "hr", "imena": "1"})[1]]
        d = sample(S1 + WEEK)
        codes = ("nema_baze", "greska", "stop", "nema_tokena", "nema_tokena_prije", "premalo", "nedovrseno", "rupa",
                 "prvi_tjedan", "rug_nema_ocitanja", "rug_preskocen", "kol_nema")
        d["blocks"]["grad"]["why"] = ([{"code": c, "n": 12, "x": 5, "h": 25, "c": 5} for c in codes]
                                      + [{"code": c, "n": 12, "x": 5, "h": 168, "what": "kol"} for c in codes])
        d["blocks"]["kol"]["done"] = False
        d["blocks"]["rug"]["why"] = [{"code": "rug_preskocen", "c": 5}]
        self.put(d)
        pages.append(PS.page({})[1])                                   # every reason, week not finished
        d["final"] = True
        d["blocks"]["rug"].update(worst=None, why=[])
        d["blocks"]["grad"]["why"] = []
        self.put(d)
        pages.append(PS.page({})[1])                                   # closed after three nights
        with open(os.path.join(P.folder(), "2027-01-04.json"), "w", encoding="utf-8") as f:
            f.write("{x")
        pages.append(PS.page({})[1])                                   # a file that cannot be read
        pages.append(UH.page(*PS.page({"tjedan": "2026-12-14"}), "/tjedni-pregled"))
        for i, html in enumerate(pages):
            missing, out = self.walk(html)
            self.assertEqual(missing, [], i)
        en = self.walk(pages[1])[1]
        for s in ("Weekly review for Substack", "Copy title", "Copy text", "With names", "What was left out and why",
                  "Look at the token before you publish", "Nobody publishes this text for you."):
            self.assertIn(s, en)
        self.assertIn("MemeSonar weekly: 14 Dec 2026 to 20 Dec 2026", en)          # the text itself is left alone
        self.assertIn("Past measurements, not a forecast. Not financial advice.", en)
        hr_text = self.walk(pages[2])[1]
        self.assertIn("Nije financijski savjet.", hr_text)                         # a Croatian draft stays Croatian

    def test_english_walk_of_the_counted_reasons(self):
        """21.12. (reviews 0-T-D3, 0-T-D5): the reasons added in the fix round (few calls; 1 and 2-4 hours or
        candidates). Their English entries are delivered as a fragment for the integrator (this lane does not edit
        ui/i18n_en.json), so the walk runs once the first of them is in the dictionary and then needs all of them."""
        from ui import i18n
        from ui import pregledstr as PS
        i18n._load()
        if i18n.lookup("{0} sat tog tjedna prošao je bez ijednog novog tokena.") is None:
            self.skipTest("the fix-round entries are not in ui/i18n_en.json yet (integrator)")
        d = sample()
        d["blocks"]["grad"]["why"] = [{"code": "rupa", "h": h} for h in (1, 2, 5)]
        d["blocks"]["rug"]["why"] = [{"code": "rug_preskocen", "c": c} for c in (1, 2, 5)]
        d["blocks"]["kol"]["why"] = [{"code": "kol_malo", "n": 3}]
        self.put(d)
        missing, out = self.walk(PS.page({})[1])
        self.assertEqual(missing, [])
        self.assertIn("Hours of that week that passed without a single new token: 1.", out)


if __name__ == "__main__":
    unittest.main()
