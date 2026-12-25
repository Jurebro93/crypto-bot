"""25.12.: the clean-ups copy a small daily row to cuvanje.db BEFORE they remove anything, and remove only what was
copied (ops/cuvanje.py). Made-up data, no network.

    python3 -m unittest tests.test_cuvanje_offline
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from holderi import store as hstore  # noqa: E402
from kol import store as kstore  # noqa: E402
from makrosit import collect  # noqa: E402
from ops import cuvanje, prune  # noqa: E402
from veliki import midcap  # noqa: E402

D = 86400
DAY = 20_000                    # a UTC day number
NOW = DAY * D + 15 * 3600       # 15:00 of it


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        p = mock.patch.dict(os.environ)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("CUVANJE_DB", None)
        self.lines = []

    def p(self, name):
        return os.path.join(self.d, name)

    def arch(self, sql, args=()):
        con = sqlite3.connect(self.p("cuvanje.db"))
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def broken(self):
        """The archive cannot be written: a folder stands where the file should be."""
        os.mkdir(self.p("nema"))
        os.environ["CUVANJE_DB"] = self.p("nema")


class Holderi(Base):
    def setUp(self):
        super().setUp()
        self.con = hstore.connect(self.p("holderi.db"))
        self.addCleanup(self.con.close)

    def snap(self, mint, ts, first=5.0, n=20):
        for k in range(n):
            pct = first if k == 0 else 1.0
            self.con.execute("INSERT INTO snap VALUES (?,?,?,?,?,?,?,?,?)",
                             (mint, ts, k, f"Vlasnik{k}", f"acct{k}", pct * 1e7, pct, "whale" if k == 0 else "normal", None))
        self.con.execute("INSERT INTO profile VALUES (?,?,?,?,?,?)", (mint, ts, "SYM", 5e6, "rugcheck", json.dumps(
            {"shares": {"whale": first, "normal": 19.0, "lp": 0.0}, "exchanges": {"mexc": 1.5}, "n": n,
             "creator": "Tvorac1"})))

    def count(self, t):
        return self.con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]

    def test_last_snapshot_of_the_day_is_kept_then_the_day_goes(self):
        old = (DAY - 46) * D
        self.snap("MINT", old + 3600, first=9.0)
        self.snap("MINT", old + 20 * 3600, first=6.0)                  # the day's last
        self.snap("MINT", (DAY - 45) * D + 60)                         # 45 days: this day is not over the limit yet
        self.snap("MINT", NOW - D)
        for ts, amt in ((old + 100, 5.0), (old + 7000, 0.0)):
            self.con.execute("INSERT INTO xbal VALUES ('Burza','MINT',?,?,?)", (ts, amt, amt / 10))
        self.con.commit()
        hstore.prune(self.con, NOW, log=self.lines.append)
        rows = self.arch("SELECT h.dan, h.ts, h.izvor, h.mcap, h.ponuda, h.udjeli, h.top FROM holderi_d h JOIN adr a ON "
                         "a.id = h.token WHERE a.a = 'MINT'")
        self.assertEqual(len(rows), 1)
        dan, ts, izvor, mcap, ponuda, udjeli, top = rows[0]
        self.assertEqual((dan, ts, izvor, mcap, ponuda), (DAY - 46, old + 20 * 3600, "rugcheck", 5e6, 1e9))
        udjeli, top = json.loads(udjeli), json.loads(top)
        self.assertEqual(udjeli["vrste"], {"whale": 6.0, "normal": 19.0})
        self.assertEqual(udjeli["burze"], {"mexc": 1.5})
        self.assertEqual(len(top), 20)
        self.assertEqual(top[0][1:], [6.0, "w"])
        self.assertEqual(self.arch("SELECT a FROM adr WHERE id = ?", (top[0][0],)), [("Vlasnik0",)])
        self.assertEqual(self.arch("SELECT a FROM adr WHERE id = ?", (udjeli["tvorac"],)), [("Tvorac1",)])
        self.assertEqual([json.loads(r[0])[0][1] for r in self.arch("SELECT stanja FROM burze_d")], [0.0])
        self.assertEqual((self.count("profile"), self.count("snap"), self.count("xbal")), (2, 40, 0))

    def test_nothing_is_removed_when_the_copy_cannot_be_written(self):
        self.snap("MINT", (DAY - 60) * D)
        self.con.execute("INSERT INTO xbal VALUES ('Burza','MINT',?,1,1)", ((DAY - 60) * D,))
        self.con.commit()
        self.broken()
        hstore.prune(self.con, NOW, log=self.lines.append)
        self.assertEqual((self.count("profile"), self.count("snap"), self.count("xbal")), (1, 20, 1))
        self.assertIn("ništa se ne čisti", self.lines[0])
        os.environ.pop("CUVANJE_DB")                                   # the next pass of the same day tries again
        hstore.prune(self.con, NOW + 600, log=self.lines.append)
        self.assertEqual((self.count("profile"), self.count("snap"), self.count("xbal")), (0, 0, 0))
        self.assertEqual(self.arch("SELECT COUNT(*) FROM holderi_d"), [(1,)])

    def test_a_row_missing_from_the_archive_stays(self):
        self.snap("A", (DAY - 60) * D)
        self.snap("B", (DAY - 60) * D)
        self.con.commit()
        real = cuvanje._have
        with mock.patch.object(cuvanje, "_have", lambda out, t, pairs: [x for x in real(out, t, pairs) if x[0] != "B"]):
            hstore.prune(self.con, NOW, log=self.lines.append)
        self.assertEqual(self.con.execute("SELECT DISTINCT mint FROM snap").fetchall(), [("B",)])
        self.assertEqual(self.con.execute("SELECT DISTINCT mint FROM profile").fetchall(), [("B",)])
        hstore.prune(self.con, NOW + 600, log=self.lines.append)       # not marked as done: the rest follows
        self.assertEqual(self.count("snap"), 0)

    def test_a_long_backlog_is_taken_in_parts(self):
        for k in range(12):
            self.snap(f"M{k}", (DAY - 60) * D, n=2)
        self.con.commit()
        r = cuvanje.holderi(self.con, NOW, 45, log=None, limit=5)
        self.assertEqual((r["spremljeno"], self.count("profile")), (5, 7))
        self.assertGreater(r["ceka"], 0)
        cuvanje.holderi(self.con, NOW, 45, log=None)
        self.assertEqual((self.count("profile"), self.arch("SELECT COUNT(*) FROM holderi_d")), (0, [(12,)]))

    def test_one_line_a_day_with_counts(self):
        self.snap("MINT", (DAY - 60) * D)
        self.con.commit()
        for ts in (NOW, NOW + 600, NOW + 1200):
            hstore.prune(self.con, ts, log=self.lines.append)
        self.assertEqual(self.lines, [])                               # the day is not over
        for ts in (NOW + D, NOW + D + 600, NOW + D + 7200):
            hstore.prune(self.con, ts, log=self.lines.append)
        self.assertEqual(len(self.lines), 1)
        self.assertIn("čuvanje: holderi", self.lines[0])
        self.assertIn("spremljeno 1 redaka, zatim očišćeno 21, čeka 0", self.lines[0])

    def test_size_of_a_token_day(self):
        """The estimate in the module text: about 0.6 kB a token a day (real addresses, a few new owners a day)."""
        con = cuvanje.connect(self.p("cuvanje.db"))
        con.execute("PRAGMA page_size")
        toks, days = 40, 30
        for d in range(days):
            for m in range(toks):
                mint = f"{m:044d}"
                ts = (DAY - 80 + d) * D
                self.con.executemany("INSERT INTO snap VALUES (?,?,?,?,?,?,?,?,?)", [
                    (mint, ts, k, f"{m * 100 + (k if k else 20 + d):044d}", "a", 1234567.89 * (k + 1), 1.23456 / (k + 1),
                     "normal", None) for k in range(20)])
                self.con.execute("INSERT INTO profile VALUES (?,?,?,?,?,?)", (mint, ts, "S", 5123456.7, "rugcheck", json.dumps(
                    {"shares": {"lp": 12.345, "exchange": 8.123, "whale": 4.321, "normal": 20.456, "team": 0.0},
                     "exchanges": {"mexc": 3.21, "gate": 4.91}, "n": 20})))
        self.con.commit()
        con.close()
        cuvanje.holderi(self.con, NOW, 45, log=None)
        size = os.path.getsize(self.p("cuvanje.db"))
        self.assertEqual(self.arch("SELECT COUNT(*) FROM holderi_d"), [(toks * days,)])
        self.assertLess(size / (toks * days), 900)


class Midcap(Base):
    def setUp(self):
        super().setUp()
        self.con = midcap.connect(self.p("midcap.db"))
        self.addCleanup(self.con.close)
        old = NOW - 40 * D
        for i, (m, member, out) in enumerate((("ISPAO", 0, old), ("PRATI", 1, None), ("SVJEZE", 0, NOW - 5 * D))):
            self.con.execute("INSERT INTO tokens (mint, id, member, out_since) VALUES (?,?,?,?)", (m, i, member, out))
            for t in ("c15", "c1h", "c1d"):
                self.con.executemany(f"INSERT INTO {t} VALUES (?,?,1,2,0.5,1.5,?)",
                                     [(m, NOW - 3 * D + k * D, 100 + k) for k in range(3)])
        self.con.commit()

    def left(self, t):
        return dict(self.con.execute(f"SELECT token, COUNT(*) FROM {t} GROUP BY token"))

    def test_daily_candles_are_copied_before_they_go(self):
        midcap.prune(self.con, midcap.config(), NOW)
        for t in ("c15", "c1h", "c1d"):
            self.assertEqual(self.left(t), {"PRATI": 3, "SVJEZE": 3})
        self.assertEqual(self.arch("SELECT a.a, COUNT(*), SUM(s.v) FROM svijece_d s JOIN adr a ON a.id = s.token GROUP BY 1"),
                         [("ISPAO", 3, 303.0)])

    def test_without_a_copy_the_daily_candles_stay(self):
        self.broken()
        midcap.prune(self.con, midcap.config(), NOW)
        self.assertEqual(self.left("c1d"), {"ISPAO": 3, "PRATI": 3, "SVJEZE": 3})
        for t in ("c15", "c1h"):                                       # 25.12.: nor do the short ones go
            self.assertEqual(self.left(t), {"ISPAO": 3, "PRATI": 3, "SVJEZE": 3})

    def test_a_day_without_a_daily_candle_is_put_together_from_the_hours(self):
        """Hourly candles and no daily ones: until 25.12. nothing of such a token stayed."""
        d = (NOW - 5 * D) // D * D
        self.con.execute("DELETE FROM c1d WHERE token = 'ISPAO'")
        self.con.execute("DELETE FROM c1h WHERE token = 'ISPAO'")
        self.con.execute("DELETE FROM c15 WHERE token = 'ISPAO'")
        self.con.executemany("INSERT INTO c1h VALUES ('ISPAO',?,?,?,?,?,?)",
                             [(d + 3600, 1.0, 3.0, 0.9, 2.0, 10), (d + 7200, 2.0, 5.0, 1.5, 4.0, 20)])
        self.con.execute("INSERT INTO c15 VALUES ('ISPAO',?,9,9,9,9,9)", (d + 900,))          # the hours already have this day
        self.con.execute("INSERT INTO c15 VALUES ('ISPAO',?,7,8,6,7.5,3)", (d + D + 900,))
        self.con.commit()
        self.broken()
        midcap.prune(self.con, midcap.config(), NOW)
        self.assertEqual(self.left("c1h")["ISPAO"], 2)
        self.assertEqual(cuvanje.midcap(self.con, ["ISPAO"], NOW, log=None), set())

    def test_hours_become_days_in_the_archive(self):
        d = (NOW - 9 * D) // D * D
        self.con.executemany("INSERT INTO c1h VALUES ('ISPAO',?,?,?,?,?,?)",
                             [(d + 3600, 1.0, 3.0, 0.9, 2.0, 10), (d + 7200, 2.0, 5.0, 1.5, 4.0, 20)])
        self.con.execute("INSERT INTO c15 VALUES ('ISPAO',?,9,9,9,9,9)", (d + 900,))
        self.con.execute("INSERT INTO c15 VALUES ('ISPAO',?,7,8,6,7.5,3)", (d + D + 900,))
        self.con.commit()
        midcap.prune(self.con, midcap.config(), NOW)
        self.assertEqual(self.arch(f"SELECT ts, o, h, l, c, v FROM svijece_d WHERE ts < {d + 3 * D} ORDER BY ts"),
                         [(d, 1.0, 5.0, 0.9, 4.0, 30.0), (d + D, 7.0, 8.0, 6.0, 7.5, 3.0)])
        self.assertNotIn("ISPAO", self.left("c1h"))

    def test_a_returned_token_completes_an_unfinished_candle_and_changes_nothing_else(self):
        midcap.prune(self.con, midcap.config(), NOW)
        ts = NOW - 3 * D
        self.con.executemany("INSERT INTO c1d VALUES ('ISPAO',?,1,3,0.5,2,?)", [(ts, 50), (ts + D, 500)])
        self.con.commit()
        self.assertEqual(cuvanje.midcap(self.con, ["ISPAO"], NOW, log=None), {"ISPAO"})
        self.assertEqual(self.arch("SELECT v, c FROM svijece_d ORDER BY ts"), [(100.0, 1.5), (500.0, 2.0), (102.0, 1.5)])


class Kitovi(Base):
    def setUp(self):
        super().setUp()
        self.con = collect.connect(self.p("makro_sit.db"))
        self.addCleanup(self.con.close)

    def put(self, ts, usd, n_acc=119, ok=1, src="hl_kitovi"):
        data = {"coins": {"BTC": {"long_usd": usd, "short_usd": 2.0, "n_long": 3, "n_short": 4, "mark": 90000.0,
                                  "near_long": {"px": 80000.123456, "usd": 5.0, "n": 1, "dist": -0.1}}},
                "n_accounts": n_acc, "n_pos": 7, "top": [{"addr": "0x1234…abcd", "coin": "BTC", "usd": usd}]}
        self.con.execute("INSERT INTO snap VALUES (?,?,?,?,?)", (src, ts, ok, json.dumps(data) if ok else None, None))
        self.con.commit()

    def tick(self):
        with mock.patch.object(collect, "SOURCES", {}):
            collect.tick(self.con, NOW, log=self.lines.append)

    def test_one_row_a_coin_a_day_with_the_number_of_accounts(self):
        old = (DAY - 41) * D
        self.put(old, 1e6)
        self.put(old + 6 * 3600, 3e6, n_acc=117)
        self.put(old + 12 * 3600, 0, ok=0)                             # the day's last reading failed
        self.put((DAY - 40) * D + 10, 9e6)                             # this day is not over the limit yet
        self.put(old, 1, src="okx")
        self.tick()
        self.assertEqual(self.arch("SELECT coin, dan, ts, racuna, long_usd, n_short, cijena FROM kitovi_d"),
                         [("BTC", DAY - 41, old + 6 * 3600, 117, 3e6, 4, 90000.0)])
        self.assertIn("near_long", json.loads(self.arch("SELECT likvidacije FROM kitovi_d")[0][0]))
        self.assertEqual(self.arch("SELECT racuna, pozicija FROM kitovi_top"), [(117, 7)])
        self.assertEqual(self.con.execute("SELECT src, ts FROM snap").fetchall(), [("hl_kitovi", (DAY - 40) * D + 10)])

    def test_unsaved_whales_stay_and_the_other_sources_go_as_before(self):
        old = (DAY - 50) * D
        self.put(old, 1e6)
        self.put(old, 1, src="okx")
        self.broken()
        self.tick()
        self.assertEqual(self.con.execute("SELECT src FROM snap").fetchall(), [("hl_kitovi",)])


class Pozivi(Base):
    def setUp(self):
        super().setUp()
        self.path = self.p("kol.db")
        con = kstore.connect(self.path)
        old = NOW - 40 * D
        con.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind, mcap0, p0, text) VALUES (?,?,?,?,?,?,?,?)", [
            ("t1", "T1", "tihi", old, "call", None, None, "tekst"), ("t2", "T1", "tihi", old + 60, "call", 250000.0, 0.1, "x"),
            ("t3", "T2", "tihi", old, "brag", 9e6, 1.0, "x"), ("t4", "T1", "izmjeren", old, "call", 1e6, 1.0, "x")])
        con.executemany("INSERT INTO kols (handle, name, followers, first_seen, last_seen, stats) VALUES (?,?,?,?,?,?)", [
            ("tihi", "Tihi", 1200, old, old, "{}"), ("izmjeren", "I", 5, old, old, '{"measured": 3}')])
        con.commit()
        con.close()

    def rows(self, sql):
        con = sqlite3.connect(self.path)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def test_account_token_day_and_value_are_kept(self):
        os.environ["DATA_PRUNE"] = "on"
        out = prune.kol(self.path, NOW)
        self.assertEqual((out["neaktivni_x"], out["neaktivni_x_pozivi"]), (1, 3))
        self.assertEqual(self.rows("SELECT handle FROM calls"), [("izmjeren",)])
        self.assertEqual(self.rows("SELECT handle FROM kols"), [("izmjeren",)])
        got = self.arch("SELECT r.a, t.a, p.dan, p.vrsta, p.n, p.mcap, p.objava FROM pozivi_x p JOIN adr r ON r.id = p.racun "
                        "JOIN adr t ON t.id = p.token ORDER BY t.a")
        day = (NOW - 40 * D) // D
        self.assertEqual(got, [("tihi", "T1", day, "call", 2, 250000.0, "t1"), ("tihi", "T2", day, "brag", 1, 9e6, "t3")])
        self.assertEqual(self.arch("SELECT ime, pratitelja FROM racuni_x"), [("Tihi", 1200)])

    def test_without_a_copy_the_account_and_its_calls_stay(self):
        os.environ["DATA_PRUNE"] = "on"
        self.broken()
        prune.kol(self.path, NOW)
        self.assertEqual(len(self.rows("SELECT 1 FROM calls")), 4)
        self.assertEqual(len(self.rows("SELECT 1 FROM kols")), 2)

    def test_a_call_that_comes_between_the_copy_and_the_delete_stays(self):
        os.environ["DATA_PRUNE"] = "on"
        real = cuvanje.pozivi

        def late(con, handles, now, log=print):
            out = real(con, handles, now, log)
            other = sqlite3.connect(self.path)
            other.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES ('t9', 'T9', 'tihi', ?, 'call')", (NOW,))
            other.execute("UPDATE kols SET last_seen = ? WHERE handle = 'tihi'", (NOW,))
            other.commit()
            other.close()
            return out
        with mock.patch.object(cuvanje, "pozivi", late):
            prune.kol(self.path, NOW)
        self.assertEqual(self.rows("SELECT tweet_id FROM calls WHERE handle = 'tihi'"), [("t9",)])
        self.assertEqual(self.rows("SELECT last_seen FROM kols WHERE handle = 'tihi'"), [(NOW,)])
        self.assertEqual(self.arch("SELECT SUM(n) FROM pozivi_x"), [(3,)])

    def test_an_account_that_goes_silent_twice_and_a_call_without_a_token(self):
        os.environ["DATA_PRUNE"] = "on"
        prune.kol(self.path, NOW)
        con = sqlite3.connect(self.path)
        ts = NOW - 35 * D
        con.execute("INSERT INTO kols (handle, name, followers, first_seen, last_seen, stats) VALUES ('tihi', 'Tihi', 9900, ?, ?, "
                    "'{}')", (ts, ts))
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES ('t7', '', 'tihi', ?, 'call')", (ts,))
        con.commit()
        con.close()
        prune.kol(self.path, NOW)
        self.assertEqual(self.rows("SELECT handle FROM kols"), [("izmjeren",)])
        self.assertEqual(self.rows("SELECT tweet_id FROM calls"), [("t4",)])
        self.assertEqual(self.arch("SELECT pratitelja, zadnji FROM racuni_x ORDER BY zadnji"),
                         [(1200, NOW - 40 * D), (9900, ts)])
        self.assertEqual(self.arch("SELECT token, n, objava FROM pozivi_x WHERE token = 0"), [(0, 1, "t7")])

    def test_a_late_call_of_a_saved_day_is_counted_and_a_repeat_is_not(self):
        os.environ["DATA_PRUNE"] = "on"
        prune.kol(self.path, NOW)
        old = NOW - 40 * D
        n = lambda: self.arch("SELECT p.n, p.ts, p.objava FROM pozivi_x p JOIN adr t ON t.id = p.token WHERE t.a = 'T1'")  # noqa: E731
        self.assertEqual(n(), [(2, old, "t1")])
        con = sqlite3.connect(self.path)
        con.execute("INSERT INTO kols (handle, name, followers, first_seen, last_seen, stats) VALUES ('tihi','Tihi',1,?,?,'{}')",
                    (old, old))
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES ('t8','T1','tihi',?,'call')", (old + 90,))
        con.commit()
        con.close()
        prune.kol(self.path, NOW)
        self.assertEqual(self.rows("SELECT tweet_id FROM calls WHERE handle = 'tihi'"), [])
        self.assertEqual(n(), [(3, old, "t1")])
        # the copy went through and the removal did not: the next pass brings the same calls again
        con = sqlite3.connect(self.path)
        con.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES (?,'T5','tihi',?,'call')",
                        [("a", old), ("b", old + 5)])
        con.commit()
        for _ in range(2):
            cuvanje.pozivi(con, ["tihi"], NOW, log=None)
        con.close()
        self.assertEqual(self.arch("SELECT p.n FROM pozivi_x p JOIN adr t ON t.id = p.token WHERE t.a = 'T5'"), [(2,)])

    def test_counting_only_writes_no_archive(self):
        os.environ["DATA_PRUNE"] = "dry"
        prune.kol(self.path, NOW)
        self.assertFalse(os.path.exists(self.p("cuvanje.db")))


class Disk(Base):
    def test_start_sh_puts_the_archive_on_the_persistent_disk(self):
        with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as f:
            sh = f.read()
        self.assertIn('touch "$DATA_DIR/cuvanje.db"; ln -sfn "$DATA_DIR/cuvanje.db" cuvanje.db', sh)
        self.assertIn("simianx.db minute.db; do", sh)
        subprocess.run(["bash", "-n", os.path.join(ROOT, "start.sh")], check=True)

    def test_a_link_leads_to_the_folder_of_the_real_file(self):
        real = os.path.join(self.d, "disk")
        os.mkdir(real)
        open(os.path.join(real, "makro_sit.db"), "w").close()
        os.symlink(os.path.join(real, "makro_sit.db"), self.p("makro_sit.db"))
        self.assertEqual(cuvanje.db_path(self.p("makro_sit.db")), os.path.join(os.path.realpath(real), "cuvanje.db"))

    def test_an_empty_file_from_start_sh_is_a_working_archive(self):
        open(self.p("cuvanje.db"), "w").close()
        con = cuvanje.connect(self.p("cuvanje.db"))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM holderi_d").fetchone()[0], 0)
        con.close()


if __name__ == "__main__":
    unittest.main()
