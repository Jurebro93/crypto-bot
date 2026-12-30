"""The ledger (28.12., zapisnik/): a claim that is written cannot be changed, the job copies only what was really said before its day, judges it once, seals every
week, and nothing that trades reads it. Offline: made-up prices, the clock is passed in, the other jobs are the real ones."""
import contextlib
import datetime as dt
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
from makroinf import store as MI  # noqa: E402
from makrosit import collect as C, zakljucak as Z  # noqa: E402
from prognoza import podaci as FP, posao as FJ  # noqa: E402
from scripts import seed_prognoza as SG  # noqa: E402
from zapisnik import podaci as P, posao as J  # noqa: E402

H, D = 3600, 86400
NOW = 1798439400                       # Monday, 28 December 2026, 06:30 UTC
DAN = NOW // D - 1                     # the last finished UTC day, 27 December
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
SVE = P.STALNO + ", ishod, tocno, ocijenjeno"


def iso(dan):
    return dt.date.fromordinal(dan + J.NULTI).isoformat()


def na_satu(con, now):
    """The table writes down by its own clock when a row came in (upisano): on this connection it shows the moment `now`."""
    con.create_function("strftime", 2, lambda _oblik, _kad: now)
    return con


# ---------- the table -------------------------------------------------------------------------------------------------------

class Tablica(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.con.close)
        self.con.executescript(P.SCHEMA)
        for i in (1, 2, 3):
            self.assertTrue(P.upisi(self.con, "raspon7", "btc", i, "1", 1, rok=100, p=.8, lo=1, hi=2, osnova=.79, hr="a", en="b", izvor_id=str(i)))

    def redovi(self):
        return self.con.execute(f"SELECT {SVE} FROM tvrdnja ORDER BY id").fetchall()

    def test_a_written_claim_cannot_be_changed_deleted_or_replaced(self):
        prije = self.redovi()
        novi = "(kad, vrsta, coin, v, vidljivo, lo) VALUES (1, 'raspon7', 'btc', '1', 0, 99)"
        for q in (*(f"UPDATE tvrdnja SET {s}='9' WHERE id=1" for s in ("id", "rowid", "_rowid_", "oid", "upisano", *P.STUPCI)), "UPDATE tvrdnja SET kad=kad+1",
                  "UPDATE OR REPLACE tvrdnja SET id=2 WHERE id=1", "UPDATE OR REPLACE tvrdnja SET rowid=2 WHERE id=1", "UPDATE OR IGNORE tvrdnja SET hr='c'",
                  "DELETE FROM tvrdnja", "DELETE FROM tvrdnja WHERE id=2"):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "zapis se ne", msg=q):
                self.con.execute(q)
            self.assertEqual(self.redovi(), prije, q)
        for q in (f"INSERT INTO tvrdnja {novi}", f"INSERT OR REPLACE INTO tvrdnja {novi}", f"REPLACE INTO tvrdnja {novi}", f"INSERT INTO tvrdnja {novi} ON CONFLICT DO UPDATE SET lo=99",
                  *(f"INSERT OR REPLACE INTO tvrdnja ({k}, kad, vrsta, coin, v, vidljivo) VALUES ({x}, 77, 'x', 'y', 'z', 0)" for k in ("id", "rowid") for x in ("2", "'2'", "2.0"))):
            self.assertEqual(self.con.execute(q).rowcount, 0, q)
            self.assertEqual(self.redovi(), prije, q)

    def test_the_table_writes_down_itself_when_a_row_came_in(self):
        """kad is what the source says. Without a time of its own a claim that came in after its day would look like one that was in time."""
        prije = int(time.time())
        self.assertTrue(P.upisi(self.con, "raspon7", "eth", 1000, "1", 1, rok=2000))
        kad, upisano = self.con.execute("SELECT kad, upisano FROM tvrdnja WHERE coin='eth'").fetchone()
        self.assertEqual(kad, 1000)
        self.assertTrue(prije <= upisano <= time.time(), upisano)
        with self.assertRaises(TypeError):                                       # and nobody hands it over
            P.upisi(self.con, "raspon7", "eth", 1001, "1", 1, rok=2000, upisano=1001)

    def test_the_result_is_written_once_whole_and_not_before_its_day(self):
        for q in ("ishod=5", "tocno=1", "ishod=5, tocno=1"):                     # without its time it could be written again
            with self.assertRaisesRegex(sqlite3.IntegrityError, "ishod se upisuje jednom"):
                self.con.execute(f"UPDATE tvrdnja SET {q} WHERE id=1")
        for q in ("UPDATE tvrdnja SET ishod=5, tocno=1, ocijenjeno=99 WHERE id=1",                       # rok is 100
                  *(f"{x} INTO tvrdnja (kad, vrsta, coin, v, vidljivo, rok, ishod, tocno, ocijenjeno) VALUES (50, 'raspon7', 'eth', '1', 1, 100, 5, 1, 99)" for x in ("INSERT", "REPLACE"))):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "ocijenjeno >= rok", msg=q):
                self.con.execute(q)
        self.assertEqual(len(self.redovi()), 3)
        self.con.execute("UPDATE tvrdnja SET ishod=5, tocno=0, ocijenjeno=100 WHERE id=1")
        prije = self.redovi()
        for q in ("ishod=1", "tocno=1", "ocijenjeno=200", "ocijenjeno=NULL", "ishod=1, tocno=1, ocijenjeno=200"):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "ishod se upisuje jednom"):
                self.con.execute(f"UPDATE tvrdnja SET {q} WHERE id=1")
        self.assertEqual(self.redovi(), prije)
        self.assertEqual(prije[0][-3:], (5.0, 0, 100))

    def test_a_claim_about_a_day_that_is_over_is_refused(self):
        for rok in (50, 49):
            with self.assertRaises(sqlite3.IntegrityError):
                P.upisi(self.con, "raspon7", "eth", 50, "1", 1, rok=rok)
        for i in (0, -1):                                                        # -1 is what a new row has before it gets its number: with such a row nothing more would come in
            with self.assertRaises(sqlite3.IntegrityError):
                self.con.execute("INSERT INTO tvrdnja (id, kad, vrsta, coin, v, vidljivo) VALUES (?, 77, 'x', 'y', 'z', 0)", (i,))
        self.assertTrue(P.upisi(self.con, "raspon7", "eth", 50, "1", 1, rok=51))

    def test_a_fingerprint_stays(self):
        self.con.execute("INSERT INTO otisak VALUES ('2026-W53', 3, 'a', 1)")
        for q in ("UPDATE otisak SET sha='b'", "DELETE FROM otisak"):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "otisak se ne"):
                self.con.execute(q)
        self.con.execute("INSERT OR REPLACE INTO otisak VALUES ('2026-W53', 3, 'b', 2)")
        for ime in ("rowid", "_rowid_", "oid"):                                  # by its hidden number a row would be replaced without a word
            with self.assertRaises(sqlite3.OperationalError, msg=ime):
                self.con.execute(f"INSERT OR REPLACE INTO otisak ({ime}, tjedan, n, sha, ts) VALUES (1, 'x', 1, 'x', 2)")
        self.assertEqual(self.con.execute("SELECT * FROM otisak").fetchall(), [("2026-W53", 3, "a", 1)])

    def test_the_first_text_of_a_day_stays(self):
        """What lane C will use for `opis`: the source corrects its past, the sentence people read does not change."""
        kraj = (DAN + 1) * D
        self.assertTrue(P.upisi(self.con, "opis", "eth", kraj, "1", 1, hr="Ethereum je jučer pao 12,4 %.", en="Ethereum fell 12.4% yesterday."))
        self.assertFalse(P.upisi(self.con, "opis", "eth", kraj, "1", 1, hr="Ethereum je jučer pao 12,6 %.", en="Ethereum fell 12.6% yesterday."))
        self.assertEqual(self.con.execute("SELECT hr, en, rok, osnova, vidljivo FROM tvrdnja WHERE vrsta='opis'").fetchall(),
                         [("Ethereum je jučer pao 12,4 %.", "Ethereum fell 12.4% yesterday.", None, None, 1)])
        with self.assertRaises(TypeError):                                       # a name the ledger does not know is not swallowed
            P.upisi(self.con, "opis", "eth", kraj + D, "1", 1, tekst="x")

    def test_the_upkeep_of_the_databases_keeps_the_rules(self):
        """ops/dbs finds the file by itself and rewrites it at a start: rows, numbers and triggers stay."""
        from ops import dbs
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "zapisnik.db")
        with contextlib.closing(sqlite3.connect(p)) as c, c:
            c.executescript(P.SCHEMA)
            for i in range(50):
                P.upisi(c, "raspon7", "btc", i, "1", 1, rok=100)
        with mock.patch.object(dbs.disk, "DATA_DIR", d), mock.patch("builtins.print") as javlja:
            self.assertEqual(dbs.files(), [p])
            dbs.startup()
        self.assertIn("zapisnik.db", str(javlja.call_args_list))
        with contextlib.closing(sqlite3.connect(p)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*), MIN(id), MAX(id) FROM tvrdnja").fetchone(), (50, 1, 50))
            for q in ("DELETE FROM tvrdnja", "UPDATE tvrdnja SET lo=1", "UPDATE tvrdnja SET rowid=99 WHERE id=1"):
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute(q)


# ---------- the sources -----------------------------------------------------------------------------------------------------

class Baza(unittest.TestCase):
    """The real jobs' databases in a folder of their own."""

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.db, self.pdb, self.fdb, self.mdb, self.idb = (os.path.join(self.d, x) for x in ("zapisnik.db", "projekti.db", "prognoza.db", "makro_sit.db", "makroinf.db"))
        for p in (mock.patch.dict(os.environ, {"ZAPISNIK_DB": self.db, "PROJEKTI_DB": self.pdb, "PROGNOZA_DB": self.fdb, "MAKROINF_DB": self.idb}),
                  mock.patch.object(C, "DB", self.mdb),
                  mock.patch("ui.ekran.nacin", return_value="nitko")):      # 28.12.: today's home page, with the direction; the new one: tests/test_ekran_offline.py
            p.start()
            self.addCleanup(p.stop)
        self.log = []

    def sql(self, q, *a, db=None):
        with contextlib.closing(sqlite3.connect(db or self.db)) as c, c:
            return c.execute(q, a).fetchall()

    def prolaz(self, now=NOW, uredno=True):
        pravi = sqlite3.connect
        with mock.patch.object(sqlite3, "connect", side_effect=lambda *a, **k: na_satu(pravi(*a, **k), now)):
            self.assertEqual(J.prolaz(now, log=self.log.append), uredno, self.log)

    def redovi(self, vrsta, sto="kad, coin, rok, lo, hi, osnova, ishod, tocno"):
        return self.sql(f"SELECT {sto} FROM tvrdnja WHERE vrsta=? ORDER BY kad, id", vrsta)

    # daily closes of Bitcoin: {day number: price}
    def dani(self, px):
        from projekti import serija
        with contextlib.closing(sqlite3.connect(self.pdb)) as c, c:
            c.executescript(serija.SCHEMA)
            c.executemany("INSERT OR REPLACE INTO serija VALUES ('btc',?,?,1,1)", [(iso(d), x) for d, x in px.items()])

    # hourly closes of Bitcoin: {moment: price}
    def sati(self, px):
        con = MI.connect(self.idb)
        with contextlib.closing(con), con:
            con.executemany("INSERT OR REPLACE INTO px VALUES ('bitcoin','h',?,?)", list(px.items()))

    def zakljucak(self, ts, lean="up", src="ai", model="gpt-6-luna", **kw):
        with contextlib.closing(sqlite3.connect(self.mdb)) as c, c:
            Z.ensure(c)
            r = {"price": 1.0, "p24": None, "p7": None, "data": json.dumps({"lean": lean, "conclusion_hr": f"Hrvatski {ts}.", "conclusion_en": f"English {ts}."}), **kw}
            c.execute("INSERT INTO zk (ts, src, model, key, price, lean, data, p24, p7) VALUES (?,?,?,'k',?,?,?,?,?)", (ts, src, model, r["price"], lean, r["data"], r["p24"], r["p7"]))


class Rasponi(Baza):
    """Beside the real job of the forecast, on made-up prices of 31 coins."""
    DANA = 330

    def setUp(self):
        super().setUp()
        SG.cijene(self.pdb, NOW + 60 * D, dana=self.DANA + 60)                   # the job sees only the days before its own clock
        self.jutro = lambda n: FJ.prolaz(NOW + n * D, log=lambda *a: None)

    def jutra(self, dana, bez=(), knjiga_bez=()):
        for n in dana:
            if n not in bez:
                self.jutro(n)
            if n not in knjiga_bez:
                self.prolaz(NOW + n * D + 1800)

    def test_every_seventh_morning_as_the_page_counts_and_the_same_verdicts(self):
        self.jutra(range(23), knjiga_bez=(7, 8))                                 # the ledger stood still over a counted morning and takes it over two days later
        dani = self.sql("SELECT DISTINCT kad/86400, upisano/86400 FROM tvrdnja WHERE vrsta='raspon7' ORDER BY 1")
        self.assertEqual(dani, [(DAN + n + 1, DAN + m + 1) for n, m in ((0, 0), (7, 9), (14, 14), (21, 21))])
        izvor = {f"{d}/{i}/{h}": x for d, i, h, *x in self.sql("SELECT dan, id, h, ts, lo, hi, verzija, ishod, unutar FROM zapis WHERE verzija<>'unatrag'", db=self.fdb)}
        red = self.redovi("raspon7", "izvor_id, kad, lo, hi, v, ishod, tocno, coin, rok, p, vidljivo")
        self.assertEqual(len(red), 4 * 31)
        for iid, *x, coin, rok, p, vidljivo in red:
            self.assertEqual(x, izvor[iid])                                      # what stood on the page, when it was written, and one verdict in the app
            d, i, h = iid.split("/")
            self.assertEqual((coin, rok, p, vidljivo), (i, (int(d) + 8) * D, .8, 1))
        mjere = [(d, json.loads(v)["raspon"]["7"]["unutar"]) for d, v in self.sql("SELECT dan, v FROM mjerenja ORDER BY dan", db=self.fdb)]
        self.assertGreater(len({x for _d, x in mjere}), 1)
        for kad, osnova in self.redovi("raspon7", "kad, osnova"):                # the share the reader saw beside it that morning, not a later one
            self.assertAlmostEqual(osnova, [x for d, x in mjere if d < kad // D][-1] / 100, 4)
        with mock.patch.dict(FP.BROJI, {7: 1}), contextlib.closing(sqlite3.connect(self.fdb)) as c:
            k, n, r = FP.pogodci(c, 7)
        s = P.sazetak()["raspon7", "", 1]
        self.assertEqual((s["tocno"], s["n"], s["razdoblja"], s["kasno"]), (k, n, r, 0))      # two pages, one number
        self.assertEqual((n, r), (93, 3))
        self.assertEqual(self.redovi("raspon30"), [])                            # never shown, so never said

    def test_a_second_look_adds_nothing_and_a_late_coin_joins(self):
        self.jutro(0)
        self.sql("DELETE FROM zapis WHERE id='uni' AND verzija<>'unatrag'", db=self.fdb)
        self.prolaz()
        prvo = self.sql(f"SELECT {SVE} FROM tvrdnja ORDER BY id")
        self.assertEqual((len(prvo), self.log[0].split("; ")[1:]), (30, ["raspon7 30"]))
        for sat in (1, 2, 17):
            self.prolaz(NOW + sat * H)
        self.assertEqual((self.sql(f"SELECT {SVE} FROM tvrdnja ORDER BY id"), len(self.log)), (prvo, 1))        # nothing new, nothing to say
        FJ.prolaz(NOW + 3 * H, log=lambda *a: None)
        self.prolaz(NOW + 4 * H)
        self.assertEqual(self.sql(f"SELECT {SVE} FROM tvrdnja ORDER BY id")[:30], prvo)
        self.assertEqual(self.redovi("raspon7", "coin, kad")[30:], [("uni", NOW + 3 * H)])

    def test_a_missed_morning(self):
        self.jutra((0, 8, 14, 21, 28, 35), knjiga_bez=(14, 21))
        # the 7th: the forecast wrote nothing, so there is nothing to copy, not later either. The 14th and the 21st: the ledger stood still for two weeks
        self.assertEqual([[x // D - DAN - 1 for x in r] for r in self.redovi("raspon7", "DISTINCT kad, rok, upisano")], [[0, 7, 0], [14, 21, 28], [21, 28, 28], [28, 35, 28], [35, 42, 35]])
        with mock.patch.dict(FP.BROJI, {7: 1}), contextlib.closing(sqlite3.connect(self.fdb)) as c:
            k, n, r = FP.pogodci(c, 7)
        s = P.sazetak()["raspon7", "", 1]
        self.assertEqual((n, r), (4 * 31, 4))
        self.assertEqual((s["tocno"], s["n"], s["razdoblja"], s["kasno"]), (k, n, r, 2 * 31))       # still one number, and how many of them came in too late

    def test_it_may_start_later_than_the_forecast(self):
        self.jutra(range(5), knjiga_bez=range(5))                                # the ledger came four days after the forecast, and a new measurement before it
        self.sql("INSERT INTO mjerenja SELECT dan+3, ts, json_set(v, '$.raspon.\"7\".unutar', 11) FROM mjerenja", db=self.fdb)
        self.prolaz(NOW + 4 * D)
        red = self.redovi("raspon7")
        self.assertGreater(min(r[5] for r in red), .5)                           # the share that stood beside them that morning
        self.assertEqual((len(red), {r[0] for r in red}), (31, {NOW}))
        self.assertTrue(all(r[2] > NOW + 4 * D for r in red))                    # nobody knows the result yet
        self.jutra(range(5, 9))
        self.assertEqual({k // D - DAN - 1 for k, in self.redovi("raspon7", "kad")}, {0, 7})

    def test_only_what_a_reader_could_see(self):
        self.jutro(0)
        self.sql("UPDATE zapis SET prikazano=0 WHERE dan=? AND h=7", DAN, db=self.fdb)
        self.sql("UPDATE zapis SET prikazano=1 WHERE dan=? AND h=30", DAN, db=self.fdb)
        self.prolaz()
        self.assertEqual(self.redovi("raspon7"), [])
        red = self.redovi("raspon30")
        self.assertEqual((len(red), {r[2] for r in red}), (31, {(DAN + 31) * D}))

    def test_a_result_that_is_not_there_yet_is_waited_for(self):
        self.jutra(range(7))
        self.prolaz(NOW + 7 * D)                                                 # the week is over, the forecast has not looked at it yet
        self.assertEqual({r[-1] for r in self.redovi("raspon7") if r[2] <= NOW + 7 * D}, {None})
        self.jutra((7,))
        self.assertNotIn(None, {r[-1] for r in self.redovi("raspon7") if r[2] <= NOW + 7 * D})
        self.assertIn("ishoda 31", self.log[-1])


class Smjer(Baza):
    """What the home page said about the direction."""

    def setUp(self):
        super().setUp()
        # Bitcoin by the day: three days up, one down, over and over; by the hour: 100 at the start of 23 December, one more every hour, up to now
        self.px, x = {}, 100.0
        for d in range(DAN - 500, DAN + 40):
            x *= 1.01 if d % 4 else .98
            self.px[d] = x
        self.dani({d: x for d, x in self.px.items() if d <= DAN})
        self.sati({t: self.sat(t) for t in (*range(J.SMJER_OD - 5 * D, NOW, H), NOW)})

    @staticmethod
    def sat(t):
        """The first hourly close at t or after it."""
        return 100.0 - (J.SMJER_OD - t) // H

    def test_the_past_since_23_december_is_taken_over_whole(self):
        kad = [J.SMJER_OD + 17 * H + 900 + i * 6 * H for i in range(18)]         # from the first evening on, every six hours, up to 28 December
        for i, ts in enumerate(kad):
            self.zakljucak(ts, ("up", "down", "even")[i % 3], *(("rules", None) if i % 4 == 3 else ("ai", "gpt-6-luna")))
        self.zakljucak(J.SMJER_OD - 1)                                           # older than the conclusion itself: only a replay could have made it
        self.prolaz()
        for vrsta, h in (("smjer24", 1), ("smjer7", 7)):
            red = self.redovi(vrsta, "kad, rok, coin, hr, en, v, vidljivo, izvor_id, p")
            self.assertEqual(red, [(ts, ts + h * D, "btc", f"Hrvatski {ts}.", f"English {ts}.", "rules" if i % 4 == 3 else "ai/gpt-6-luna", 1, str(ts), None)
                                   for i, ts in enumerate(kad)])
        self.assertIn("smjer24 18, smjer7 18; ishoda 15", self.log[-1])          # those whose day is over get their result at once
        self.prolaz(NOW + 60)
        self.assertEqual(len(self.redovi("smjer24")), 18)

    def test_what_came_in_after_its_day_is_counted_as_such(self):
        for ts in (NOW - 3 * D, NOW - 2 * D, NOW - 6 * H):
            self.zakljucak(ts)
        self.prolaz()
        self.assertEqual(self.redovi("smjer24", "kad, upisano, upisano>=rok"), [(NOW - 3 * D, NOW, 1), (NOW - 2 * D, NOW, 1), (NOW - 6 * H, NOW, 0)])
        self.sati({NOW + i * H: self.sat(NOW + i * H) for i in range(1, 25)})
        self.prolaz(NOW + D)
        s = P.sazetak()["smjer24", "ai", 1]
        self.assertEqual((s["n"], s["kasno"]), (3, 2))

    def test_up_down_and_no_direction(self):
        a, b, c = (NOW - 5 * D + i * 6 * H for i in range(3))
        for ts, lean in ((a, "up"), (b, "down"), (c, "even")):
            self.zakljucak(ts, lean)
        self.prolaz()
        gore = {h: sum(self.px[d] > self.px[d - h] for d in range(a // D - 365, a // D)) / 365 for h in (1, 7)}
        for vrsta, h in (("smjer24", 1), ("smjer7", 7)):
            r = self.redovi(vrsta)
            self.assertEqual([x[3:5] for x in r], [(self.sat(a), None), (None, self.sat(b)), (None, None)])       # a price above, a price below, nothing to judge
            self.assertAlmostEqual(r[0][5], gore[h], 3)
            self.assertAlmostEqual(r[1][5], 1 - gore[h], 2)                      # how often a fall comes true anyway
            self.assertIsNone(r[2][5])
        self.assertEqual([x[6:] for x in self.redovi("smjer24")], [(self.sat(a + D), 1), (self.sat(b + D), 0), (self.sat(c + D), None)])        # an hourly close is a little higher every hour
        self.assertEqual({x[6:] for x in self.redovi("smjer7")}, {(None, None)})        # its day has not come

    def test_the_stored_price_and_score_are_not_read(self):
        """zk holds an exchange's price and what it says came after it: absurd ones change nothing."""
        ts = NOW - 3 * D
        self.zakljucak(ts, "up", price=9e9, p24=1.0, p7=1.0)
        self.prolaz()
        self.assertEqual(self.redovi("smjer24")[0][3:], (self.sat(ts), None, self.redovi("smjer24")[0][5], self.sat(ts + D), 1))
        with open(os.path.join(ROOT, "zapisnik", "posao.py"), encoding="utf-8") as f:
            self.assertEqual(re.findall(r"SELECT ([\w, ]+) FROM zk", f.read()), ["ts, src, model, lean, data"])

    def test_a_claim_starts_from_the_first_price_after_it(self):
        """A new conclusion is written right after a sudden move or when the price crosses its average: what had already happened by then is not its merit."""
        ts = NOW // H * H - 2 * D + 1500
        self.sati({ts - 1500 + i * H: x for i, x in ((0, 100.0), (1, 110.0), (24, 90.0), (25, 105.0))})
        self.zakljucak(ts, "up")
        self.zakljucak(ts + 1, "down")
        self.prolaz()
        self.assertEqual([(r[3], r[4], *r[6:]) for r in self.redovi("smjer24")], [(110.0, None, 105.0, 0), (None, 110.0, 105.0, 1)])
        self.assertEqual([J._cijena([(0, 1.0), (t, 2.0)], 1) for t in (5401, 7201, 7202)], [2.0, 2.0, None])        # one an hour and a half later still counts

    def test_a_price_that_ends_where_it_began_says_nothing(self):
        t = NOW // H * H - 2 * D
        self.sati({t: 100.0, t + D: 100.0})
        self.zakljucak(t - 2, "up")
        self.zakljucak(t - 1, "down")
        self.prolaz()
        self.assertEqual([(r[3], r[4], *r[6:]) for r in self.redovi("smjer24")], [(100.0, None, 100.0, None), (None, 100.0, 100.0, None)])
        self.assertNotIn(None, [x for x, in self.sql("SELECT ocijenjeno FROM tvrdnja WHERE vrsta='smjer24'")])       # it is over all the same
        self.assertEqual([J._tocno(x, 1, 2) for x in (.99, 1, 1.5, 2, 2.01)], [0, 1, 1, 1, 0])        # the ends of a range belong to it, as on the page of the forecast

    def test_the_usual_share_knows_nothing_of_later_days(self):
        ts = NOW - 3 * D
        self.zakljucak(ts)
        self.prolaz()
        prvo = self.redovi("smjer24"), self.redovi("smjer7")
        os.remove(self.db)
        self.sql("UPDATE serija SET px=1.0/CAST(strftime('%s', dan) AS REAL) WHERE dan>=?", iso(ts // D), db=self.pdb)        # from that day on everything only falls
        self.prolaz()
        self.assertEqual((self.redovi("smjer24"), self.redovi("smjer7")), prvo)

    def test_it_waits_for_its_prices(self):
        self.zakljucak(NOW + 600)
        self.prolaz(NOW + H - 60)                                                # the hourly closes end before it
        self.assertEqual((self.redovi("smjer24"), len(self.log)), ([], 1))
        self.assertNotIn("bez cijene", self.log[0])                              # an hour or two is usual
        self.zakljucak(NOW + 6 * H)
        self.prolaz(NOW + 26 * H)
        self.assertEqual(self.log[1:], ["zapisnik: zaključaka bez cijene: 2"])   # waiting for more than a day is told
        self.sati({NOW + i * H: self.sat(NOW + i * H) for i in range(1, 27)})
        self.sql("ALTER TABLE serija RENAME TO x", db=self.pdb)                  # and without the daily ones there is no usual share
        self.prolaz(NOW + 26 * H)
        self.assertEqual(self.redovi("smjer24"), [])
        self.sql("ALTER TABLE x RENAME TO serija", db=self.pdb)
        self.prolaz(NOW + 26 * H)
        self.assertEqual([r[:4] for r in self.redovi("smjer24")],
                         [(NOW + 600, "btc", NOW + 600 + D, self.sat(NOW + H)), (NOW + 6 * H, "btc", NOW + 6 * H + D, self.sat(NOW + 6 * H))])

    def test_an_hour_without_a_price_keeps_the_sentence_and_does_not_stop_the_others(self):
        self.sql("DELETE FROM px WHERE ts BETWEEN ? AND ?", NOW - 60 * H, NOW - 50 * H, db=self.idb)
        for ts in (NOW - 70 * H, NOW - 52 * H, NOW - 40 * H):
            self.zakljucak(ts)
        self.prolaz()
        self.assertEqual([(r[0], r[3] is None, r[5] is None) for r in self.redovi("smjer24")],
                         [(NOW - 70 * H, False, False), (NOW - 52 * H, True, True), (NOW - 40 * H, False, False)])

    def test_judged_a_day_and_a_week_later_and_only_once(self):
        self.zakljucak(NOW, "down")
        self.prolaz()
        self.assertEqual(self.redovi("smjer24"), [(NOW, "btc", NOW + D, None, self.sat(NOW), self.redovi("smjer24")[0][5], None, None)])
        self.sati({NOW + i * H: 90.0 if i < 100 else 1000.0 for i in range(1, 24)})
        self.prolaz(NOW + D)                                                     # the day has come, its price has not
        self.assertIsNone(self.redovi("smjer24")[0][-1])
        self.sati({NOW + i * H: 90.0 if i < 100 else 1000.0 for i in range(24, 8 * 24)})
        self.prolaz(NOW + D + 1800)
        self.assertEqual((self.redovi("smjer24")[0][-2:], self.redovi("smjer7")[0][-2:]), ((90.0, 1), (None, None)))
        self.sati({NOW + D: 5000.0})                                             # the source corrects its past
        self.prolaz(NOW + 7 * D + H)
        self.assertEqual((self.redovi("smjer24")[0][-2:], self.redovi("smjer7")[0][-2:]), ((90.0, 1), (1000.0, 0)))

    def test_the_real_pass_and_the_ledger_together(self):
        """One conclusion as the macro pass writes it itself."""
        from tests.test_zakljucak_offline import CASES
        with contextlib.closing(C.connect(self.mdb)) as con:
            C._store(con, "btcminuta", NOW, {**CASES["leverage"](), "ts": NOW})
            with mock.patch.object(Z, "home", return_value={}), mock.patch.object(Z, "METER", False), mock.patch.dict(os.environ, {"ZAKLJUCAK_AI_USD_DAY": "0"}):
                self.assertEqual(C.tick(con, NOW, only=["zakljucak"], log=None), {"zakljucak": "ok"})
        z = Z.load(self.mdb)
        self.prolaz(NOW + 60)
        (kad, hr, en, v, lo, hi), = self.redovi("smjer24", "kad, hr, en, v, lo, hi")
        self.assertEqual((kad, hr, en, v), (NOW, z["conclusion_hr"], z["conclusion_en"], "rules"))
        self.assertEqual((lo is not None, hi is not None), {"up": (True, False), "down": (False, True), "even": (False, False)}[z["lean"]])

    def test_the_mark_visible_follows_the_home_page(self):
        """The ledger must not claim that people saw what they did not, nor the other way round."""
        self.assertTrue(J.SMJER_VIDLJIV_DO is None or NOW < J.SMJER_VIDLJIV_DO < 2 * NOW, "a moment in seconds, not a switch")
        from makrosit import btcminuta as BM
        from tests.test_zakljucak_offline import CASES
        from ui import danas, ekran, html as H, pocetna
        f = {"id": "x", "hr": "Činjenica.", "en": "A fact.", "c_hr": "je tako", "c_en": "it is so"}
        for lean, znak in (("up", "Moglo bi gore"), ("down", "Moglo bi dolje")):
            z = {"ts": NOW, "src": "rules", **Z.text(lean, "weak", [f], [f], (1, 1))}
            with mock.patch.object(BM, "load", return_value={**CASES["leverage"](), "ts": NOW}), mock.patch.object(Z, "load", return_value=z), mock.patch("builtins.print"):
                stranica = H.page(*pocetna.page({}, now=NOW), "/pregled")
                self.assertIn(znak, stranica)                                    # the old page is still made, for its fold; what a reader gets of it is the point
                with open(ekran.FILE, encoding="utf-8") as x:
                    if json.load(x)["tko"] == "svi":
                        stranica = danas.stranica(stranica, "hr", NOW)[0]
                self.assertEqual(J.SMJER_VIDLJIV_DO is None, znak in stranica,
                                 "the change that takes the direction off the home page gives zapisnik/posao.SMJER_VIDLJIV_DO the moment it goes live")

    def test_what_people_saw_stays_seen_however_late_it_comes_in(self):
        kraj = NOW - D                                                           # the direction left the home page a day before the first look
        for ts in (kraj - 3 * D, kraj - 1, kraj, kraj + 6 * H):
            self.zakljucak(ts)
        with mock.patch.object(J, "SMJER_VIDLJIV_DO", kraj):
            self.prolaz()
        for vrsta in J.SMJER:
            self.assertEqual(self.redovi(vrsta, "vidljivo"), [(1,), (1,), (0,), (0,)])


class Novcic(Baza):
    PRVI = J.NOVCIC_OD + 6 * H                                                   # the first morning of the year

    def setUp(self):
        super().setUp()
        rnd, x = random.Random(4), 100.0
        self.px = {}
        for d in range(DAN - 420, DAN + 30):
            x *= 1 + rnd.gauss(.001, .02)
            self.px[d] = x

    def do(self, now):
        self.dani({d: x for d, x in self.px.items() if (d + 1) * D <= now})

    def test_every_morning_from_new_year_on(self):
        self.assertEqual([dt.datetime.fromtimestamp(x, dt.timezone.utc).isoformat()[:16] for x in (J.NOVCIC_OD, J.SMJER_OD)], ["2027-01-01T00:00", "2026-12-23T00:00"])
        for now in range(self.PRVI - 3 * D, self.PRVI + 5 * D, D):
            self.do(now)
            for sat in (0, 1, 11):
                self.prolaz(now + sat * H)
        red = self.redovi("smjer_novcic", "kad, coin, rok, p, osnova, lo, hi, vidljivo, ishod, tocno")
        self.assertEqual([r[0] for r in red], [self.PRVI + i * D for i in range(5)])
        for kad, coin, rok, p, osnova, lo, hi, vidljivo, ishod, tocno in red:
            dan = kad // D - 1
            self.assertEqual((coin, rok, lo, hi, vidljivo), ("btc", (dan + 2) * D, self.px[dan], None, 0))
            self.assertAlmostEqual(p, sum(self.px[d] > self.px[d - 1] for d in range(dan - 364, dan + 1)) / 365, 4)
            self.assertEqual(osnova, p)
            if kad != red[-1][0]:
                self.assertEqual((ishod, tocno), (self.px[dan + 1], int(self.px[dan + 1] > self.px[dan])))
        self.assertEqual(red[-1][-2:], (None, None))

    def test_a_missed_day_stays_empty(self):
        self.do(self.PRVI)
        self.prolaz(self.PRVI)
        self.prolaz(self.PRVI + D)                                               # the close of that day is not here
        self.do(self.PRVI + 2 * D)
        self.prolaz(self.PRVI + 2 * D)
        self.assertEqual([r[0] for r in self.redovi("smjer_novcic")], [self.PRVI, self.PRVI + 2 * D])

    def test_too_short_a_past_has_no_usual_share(self):
        self.dani({d: x for d, x in self.px.items() if self.PRVI // D - 180 <= d < self.PRVI // D})       # 180 days are 179 changes
        self.prolaz(self.PRVI)
        self.assertEqual(self.redovi("smjer_novcic"), [])
        self.assertEqual(J.udio_rasta({d: d for d in range(181)}, 180, 1), 1.0)


# ---------- the week's fingerprint ---------------------------------------------------------------------------------------------

class Otisak(Baza):
    PON = 1798416000 + 7 * D                                                     # Monday, 4 January 2027, 00:00 UTC

    def pisi(self, n, kad):
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.executescript(P.SCHEMA)
            for i in range(n):
                P.upisi(c, "opis", f"c{i}", kad, "1", 1, hr="Čaša, 12,4 %", en="a \"quote\"", p=.1 * i)

    def otisci(self):
        return self.sql("SELECT tjedan, n, sha, ts FROM otisak ORDER BY tjedan")

    def test_every_monday_what_was_written_since_the_last_one(self):
        self.prolaz(self.PON - 5 * D)                                            # the first look of all: before it there was nothing
        self.assertEqual([x[:2] for x in self.otisci()], [("2026-W52", 0)])
        self.pisi(4, self.PON - 4 * D)
        self.prolaz(self.PON - 1)                                                # Sunday, a second before midnight
        self.assertEqual(len(self.otisci()), 1)
        for t in (0, 60, 5 * D):
            self.prolaz(self.PON + t)
        self.pisi(2, self.PON + D)
        self.prolaz(self.PON + 9 * D)                                            # the server stood still on that Monday
        self.prolaz(self.PON + 16 * D)                                           # a week in which nothing was written
        o = self.otisci()
        self.assertEqual([(t, n, ts) for t, n, _s, ts in o],
                         [("2026-W52", 0, self.PON - 5 * D), ("2026-W53", 4, self.PON), ("2027-W01", 2, self.PON + 9 * D), ("2027-W02", 0, self.PON + 16 * D)])
        svi, od = self.sql("SELECT id, upisano, kad, vrsta, coin, rok, p, lo, hi, osnova, hr, en, v, vidljivo, izvor_id FROM tvrdnja ORDER BY id"), 0
        for _t, n, sha, _ts in o:                                                # anybody who has the rows can work it out again
            self.assertEqual(sha, hashlib.sha256("".join(json.dumps(list(r), ensure_ascii=False) + "\n" for r in svi[od:od + n]).encode("utf-8")).hexdigest())
            od += n
        self.assertEqual(od, len(svi))
        self.assertIn(f"zapisnik: otisak 2026-W53: redaka 4, sha256 {o[1][2]}", self.log)        # it stands outside the database too

    def test_a_result_does_not_change_it_and_a_forced_change_is_found(self):
        self.pisi(3, self.PON - 5 * D)
        self.prolaz(self.PON)
        self.pisi(1, self.PON + D)
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE tvrdnja SET ishod=1, tocno=1, ocijenjeno=?", (self.PON + D,))
        self.prolaz(self.PON + 7 * D)
        self.assertNotIn("NE SLAŽE", "".join(self.log))
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.execute("DROP TRIGGER tvrdnja_stalna")
            c.execute("UPDATE tvrdnja SET hr='drugo' WHERE id=2")
        self.prolaz(self.PON + 14 * D)
        self.assertIn("NE SLAŽE SE OTISAK 2026-W53", self.log[-1])
        self.assertNotIn("2027", self.log[-1].split("NE SLAŽE")[1])

    def test_a_late_copy_does_not_break_a_sealed_week(self):
        self.pisi(2, self.PON - D)
        self.prolaz(self.PON)
        self.pisi(3, self.PON - 5 * D)                                           # said before the others, came in after them and after the fingerprint
        for i in (7, 14):
            self.prolaz(self.PON + i * D)
        self.assertEqual([x[:2] for x in self.otisci()], [("2026-W53", 2), ("2027-W01", 3), ("2027-W02", 0)])
        self.assertNotIn("NE SLAŽE", "".join(self.log))

    def test_a_clock_that_goes_back_does_not_raise_an_alarm(self):
        for i, t in enumerate((-3 * D, D, -11 * D, 8 * D, 15 * D)):              # the third look of all is on 24 December
            self.prolaz(self.PON + t)
            self.pisi(2, self.PON + i * H)
        self.assertEqual([x[:2] for x in self.otisci()], [("2026-W52", 0), ("2026-W53", 2), ("2027-W01", 4), ("2027-W02", 2)])
        self.assertNotIn("NE SLAŽE", "".join(self.log))


# ---------- what a page will read ------------------------------------------------------------------------------------------------

class Sazetak(unittest.TestCase):
    OD = NOW // D * D

    def setUp(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        self.db = os.path.join(d, "zapisnik.db")
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.executescript(P.SCHEMA)

    def pisi(self, redovi):
        """[(kind, coin, said, due, price, claim)]: the price None = its day has not come."""
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            for vrsta, coin, kad, rok, ishod, k in redovi:
                self.assertTrue(P.upisi(c, vrsta, coin, kad, "1", 1, rok=rok, **k))
                if ishod is not None:
                    x = int((k.get("lo") is None or k["lo"] <= ishod) and (k.get("hi") is None or ishod <= k["hi"]))
                    c.execute("UPDATE tvrdnja SET ishod=?, tocno=?, ocijenjeno=rok WHERE id=last_insert_rowid()", (ishod, x))

    def smjer(self, pogodci, osnova=.5, razmak=D, vrsta="smjer24", h=1):
        """A row of "up" claims, one every `razmak`; pogodci: 1 the price rose, 0 it fell, None not known yet."""
        self.pisi([(vrsta, "btc", self.OD + i * razmak, self.OD + i * razmak + h * D, x and 101.0 if x is None or x else 99.0, {"lo": 100.0, "osnova": osnova})
                   for i, x in enumerate(pogodci)])

    def s(self):
        """By the kind alone: in these tests one says them all and everybody can see them."""
        s = P.sazetak(self.db)
        self.assertLessEqual({k[1:] for k in s}, {("", 1)})
        return {k[0]: x for k, x in s.items()}

    def test_an_empty_a_missing_and_a_broken_ledger(self):
        self.assertEqual(self.s(), {})
        self.assertEqual(P.sazetak(self.db + "x"), {})
        self.assertFalse(os.path.exists(self.db + "x"))                          # a reader never makes a file
        with open(self.db, "wb") as f:
            f.write(b"nije baza" * 500)
        self.assertEqual(self.s(), {})
        with mock.patch.object(P.sqlite3, "connect", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(self.s(), {})

    def test_before_the_first_result(self):
        self.smjer([None] * 3)
        self.assertEqual(self.s(), {"smjer24": {"n": 0, "tocno": 0, "kasno": 0, "inace": None, "razdoblja": 0, "razina": "premalo", "promasaj": None, "sansa": None}})

    def test_what_people_saw_is_not_added_to_what_they_did_not_nor_the_ai_to_the_rules(self):
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            for i in range(40):                                                  # every day the AI and three hours later the rules; from the 21st on nobody sees them
                for v, sat, vidljivo, tocno in ((f"ai/model-{i % 2}", 0, i < 20, i < 20), ("rules", 3, i < 20, i >= 20)):
                    kad = self.OD + i * D + sat * H
                    self.assertTrue(P.upisi(c, "smjer24", "btc", kad, v, int(vidljivo), rok=kad + D, lo=100.0, osnova=.5))
                    c.execute("UPDATE tvrdnja SET ishod=?, tocno=?, ocijenjeno=rok WHERE id=last_insert_rowid()", (101.0 if tocno else 99.0, tocno))
                self.assertTrue(P.upisi(c, "raspon7", "btc", self.OD + i * 7 * D, f"{1 + i % 2}/2026-12-28", 1, rok=self.OD + (i + 1) * 7 * D, lo=1.0, hi=2.0, osnova=.8))
                c.execute("UPDATE tvrdnja SET ishod=1.5, tocno=1, ocijenjeno=rok WHERE id=last_insert_rowid()")
        s = P.sazetak(self.db)
        self.assertEqual({k: (x["n"], x["tocno"]) for k, x in s.items()},
                         {("smjer24", "ai", 1): (20, 20), ("smjer24", "rules", 1): (20, 0), ("smjer24", "ai", 0): (20, 0), ("smjer24", "rules", 0): (20, 20),
                          ("raspon7", "", 1): (40, 40)})                          # another model or a new recipe does not wipe out a bad past

    def test_how_many_came_in_only_after_their_day(self):
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            for i, razmak in enumerate((-H, -1, 0, 5 * D, 5 * D)):               # an hour and a second before the end of its day, at the end, long after
                kad = self.OD + i * D
                self.assertTrue(P.upisi(na_satu(c, kad + D + razmak), "smjer24", "btc", kad, "1", 1, rok=kad + D, lo=100.0, osnova=.5))
                if i < 4:                                                        # one without a result is in neither number
                    c.execute("UPDATE tvrdnja SET ishod=101, tocno=1, ocijenjeno=rok WHERE id=last_insert_rowid()")
        self.assertEqual((self.s()["smjer24"]["n"], self.s()["smjer24"]["kasno"]), (4, 2))

    def test_one_day_counts_once(self):
        """Four conclusions a day, each about the next 24 hours: the first counts, the next one that does a day later. The worst miss may be any of them."""
        kad = [self.OD + i * 6 * H - (120 if i == 4 else 0) for i in range(9)]   # the fifth comes two minutes early: still the next day
        cijene = [101, 1, 90, 90, 99, 101, 101, 101, 101]
        self.pisi([("smjer24", "btc", ts, ts + D, float(x), {"lo": 100.0, "osnova": .53}) for ts, x in zip(kad, cijene)])
        s = self.s()["smjer24"]
        self.assertEqual((s["n"], s["tocno"], s["razdoblja"]), (3, 2, 3))
        self.assertAlmostEqual(s["inace"], .53)
        self.assertEqual({k: s["promasaj"][k] for k in ("coin", "kad", "rok", "lo", "hi", "ishod")}, {"coin": "btc", "kad": kad[1], "rok": kad[1] + D, "lo": 100.0, "hi": None, "ishod": 1.0})

    def test_which_ones_count_does_not_depend_on_a_result(self):
        self.pisi([("smjer24", "btc", self.OD + i * 6 * H, self.OD + i * 6 * H + D, x, {"lo": 100.0, "osnova": .5}) for i, x in enumerate((None, 101.0, 101.0, 101.0, 99.0))])
        self.assertEqual((self.s()["smjer24"]["n"], self.s()["smjer24"]["tocno"]), (1, 0))      # the first still waits for its price; the second does not take its place

    def test_the_coins_of_a_morning_are_one_period(self):
        rnd, k = random.Random(26), {"p": .8, "lo": 90.0, "hi": 110.0, "osnova": .78}
        red = []
        for t in range(24):
            tjedan = rnd.gauss(0, 7)                                             # the coins fall together
            red += [("raspon7", f"c{c}", self.OD + t * 7 * D + 6 * H, self.OD + (t + 1) * 7 * D, 100 + tjedan + rnd.gauss(0, 4), k) for c in range(30)]
        red[7 * 30 + 3] = (*red[7 * 30 + 3][:4], 60.0, k)                        # the eighth week, one coin far below
        self.pisi(red)
        s, pravi = self.s()["raspon7"], sum(90 <= r[4] <= 110 for r in red)
        self.assertEqual((s["n"], s["tocno"], s["razdoblja"], s["razina"]), (720, pravi, 24, "nema"))        # as often as usual: for a range that is the good answer
        self.assertAlmostEqual(pravi / 720, .8, 1)
        d = [[(90 <= r[4] <= 110) - .78 for r in red[t * 30:(t + 1) * 30]] for t in range(24)]
        obicno = P._dio([[x] for w in d for x in w])                             # every coin a case of its own would look much surer
        self.assertGreater(abs(obicno["z"]), 1.5 * abs(P._dio(d)["z"]))
        self.assertAlmostEqual(obicno["r"], P._dio(d)["r"])
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.executescript("DROP TABLE tvrdnja; " + P.SCHEMA)
        self.pisi(red[:19 * 30])
        self.assertEqual((self.s()["raspon7"]["n"], self.s()["raspon7"]["razina"]), (570, "premalo"))        # many claims, but only nineteen weeks
        self.assertEqual((s["promasaj"]["coin"], s["promasaj"]["kad"] // D * D, round(s["promasaj"]["izvan"], 3)), ("c3", self.OD + 49 * D, -.333))      # 60 against 90; 120 against 110 is less
        self.assertAlmostEqual(s["sansa"][0], .16, 1)

    def test_a_coin_that_missed_a_morning_does_not_go_on_weeks_of_its_own(self):
        """Said every morning about the next seven days, by two coins. Ether missed the first one: counted from its own second morning, every week would be two cases."""
        k = {"lo": 100.0, "osnova": .5}
        self.pisi([("smjer7", c, self.OD + i * D + H, self.OD + (i + 7) * D, 101.0, k) for i in range(28) for c in ("btc", "eth") if (i, c) != (0, "eth")])
        self.assertEqual((self.s()["smjer7"]["razdoblja"], self.s()["smjer7"]["n"]), (4, 7))

    def test_the_worst_miss_above_the_end(self):
        self.pisi([("raspon7", "btc", self.OD, self.OD + 7 * D, 121.0, {"lo": 90.0, "hi": 110.0, "osnova": .8, "p": .8}),
                   ("smjer7", "btc", self.OD, self.OD + 7 * D, 150.0, {"hi": 100.0, "osnova": .4})])
        self.assertAlmostEqual(self.s()["raspon7"]["promasaj"]["izvan"], .1)
        self.assertAlmostEqual(self.s()["smjer7"]["promasaj"]["izvan"], .5)      # said "down", rose by half

    def test_the_four_levels(self):
        rnd = random.Random(3)
        def razina(udio, n):
            with contextlib.closing(sqlite3.connect(self.db)) as c:
                c.executescript("DROP TABLE tvrdnja; " + P.SCHEMA)
            k = round(udio * n)
            x = [1] * k + [0] * (n - k)
            rnd.shuffle(x)
            self.smjer(x)
            s = self.s()["smjer24"]
            self.assertEqual((s["n"], s["tocno"], s["inace"]), (n, k, .5))
            return s["razina"]
        self.assertEqual([razina(*x) for x in ((.9, 29), (.52, 400), (.62, 100), (.75, 200))], ["premalo", "nema", "naznaka", "potvrdeno"])
        self.assertEqual(razina(.54, 4000), "nema")                              # sure, but too small to be worth a word
        self.assertEqual(razina(.3, 200), "potvrdeno")                           # surely worse than usual has the same level: tocno and inace say which way

    def test_the_level_counts_how_many_kinds_were_looked_at(self):
        from ui import zakljucci as UZK
        self.smjer([1, 0] * 20)
        self.smjer([1, 0] * 20, vrsta="smjer7", h=7, razmak=7 * D)
        with mock.patch.object(UZK, "level", wraps=UZK.level) as m:
            self.s()
        self.assertEqual([c.args[1] for c in m.call_args_list], [2, 2])

    def test_the_chance_score(self):
        self.pisi([("smjer_novcic", "btc", self.OD + i * D + 6 * H, self.OD + (i + 1) * D, x, {"lo": 100.0, "p": .5, "osnova": .4}) for i, x in enumerate((101.0, 99.0, 99.0))])
        self.smjer([1, 0])
        s = self.s()
        self.assertAlmostEqual(s["smjer_novcic"]["sansa"][0], .25)
        self.assertAlmostEqual(s["smjer_novcic"]["sansa"][1], (.36 + .16 + .16) / 3)
        self.assertEqual((s["smjer_novcic"]["n"], s["smjer_novcic"]["tocno"], s["smjer24"]["sansa"]), (3, 1, None))

    def test_what_cannot_be_judged_is_left_out_and_breaks_nothing(self):
        self.smjer([1, 0])
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            P.upisi(c, "opis", "eth", self.OD, "1", 1, hr="x", en="y")
            P.upisi(c, "opis", "btc", self.OD, "1", 1, hr="x", en="y", osnova=.5)                    # no day on which it could be judged
            P.upisi(c, "smjer24", "btc", self.OD - 6 * H, "1", 1, rok=self.OD + 18 * H, hr="Moglo bi i gore i dolje.")      # takes no day away from the next one
            P.upisi(c, "izgledi", "fed", self.OD, "1", 1, rok=self.OD + D, p=.9, osnova=.5)          # yes or no, without a price
            c.execute("UPDATE tvrdnja SET ishod=0, tocno=0, ocijenjeno=rok WHERE vrsta='izgledi'")
        s = self.s()
        self.assertEqual((set(s), s["smjer24"]["n"]), ({"smjer24", "izgledi"}, 2))
        self.assertEqual((s["izgledi"]["n"], s["izgledi"]["promasaj"], [round(x, 2) for x in s["izgledi"]["sansa"]]), (1, None, [.81, .25]))


# ---------- the job and its neighbours ----------------------------------------------------------------------------------------------

class Posao(Baza):
    def test_a_broken_source_does_not_stop_the_others(self):
        with open(self.fdb, "wb") as f:
            f.write(b"nije baza" * 500)
        self.dani({d: 100.0 + d % 3 for d in range(DAN - 500, DAN + 1)})
        self.sati({NOW - i * H: 100.0 + i for i in range(200)})
        self.zakljucak(NOW - 2 * D)
        self.prolaz(uredno=False)
        self.assertIn("zapisnik, rasponi: DatabaseError", self.log[0])
        self.assertEqual(len(self.redovi("smjer24")), 1)
        with open(self.mdb, "wb") as f:
            f.write(b"nije baza" * 500)
        os.remove(self.db)
        with mock.patch.object(J, "NOVCIC_OD", 0):
            self.prolaz(uredno=False)
        self.assertIn("zapisnik, smjerovi: DatabaseError", " ".join(self.log[2:]))
        self.assertEqual(len(self.redovi("smjer_novcic")), 1)

    def test_a_source_that_cannot_be_read_does_not_stop_the_verdicts_of_the_others(self):
        """One damaged database, and nothing in the ledger was judged any more, the ranges people see among it."""
        from ucenje import podaci as UP
        rok, udb = DAN * D, os.path.join(self.d, "ucenje.db")
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.executescript(P.SCHEMA)
            for vrsta, izvor in (("smjer_novcic", None), ("ucenje1_udio", f"BTC/{DAN - 1}"), ("ucenje1_sredina", f"BTC/{DAN - 1}")):
                self.assertTrue(P.upisi(c, vrsta, "btc", rok - D + 60, "1", 0, rok=rok, p=.5, lo=1.0, osnova=.5, izvor_id=izvor))
        self.dani({d: 100.0 + d % 3 for d in range(DAN - 500, DAN + 1)})
        with open(udb, "wb") as f:
            f.write(b"nije baza" * 500)
        ishodi = lambda: dict(self.sql("SELECT vrsta, ishod FROM tvrdnja WHERE rok=?", rok))  # noqa: E731
        with mock.patch.dict(os.environ, {"UCENJE_DB": udb}):
            self.prolaz()
            self.assertEqual(ishodi(), {"smjer_novcic": 100.0 + (DAN - 1) % 3, "ucenje1_udio": None, "ucenje1_sredina": None})
            self.assertIn("ishoda 1, ishodi za ucenje nisu čitljivi: DatabaseError", self.log[-1])
            os.remove(udb)
            with contextlib.closing(sqlite3.connect(udb)) as c, c:
                c.executescript(UP.SCHEMA)
                c.execute("INSERT INTO dan VALUES ('BTC', ?, 7.0, 0)", (DAN - 2,))
            self.prolaz(NOW + H)
            self.assertIsNone(ishodi()["ucenje1_udio"])                          # the close of that day is not here: the one before it does not take its place
            self.sql("INSERT INTO dan VALUES ('BTC', ?, 8.0, 0)", DAN - 1, db=udb)
            self.prolaz(NOW + 2 * H)
        self.assertEqual((ishodi()["ucenje1_udio"], ishodi()["ucenje1_sredina"]), (8.0, 8.0))

    def test_a_locked_ledger_loses_nothing(self):
        self.dani({d: 100.0 + d % 3 for d in range(DAN - 500, DAN + 1)})
        self.sati({NOW - i * H: 100.0 + i for i in range(200)})
        self.zakljucak(NOW - 2 * D)
        self.prolaz(NOW - 3 * D)
        pravi = sqlite3.connect
        with contextlib.closing(pravi(self.db, isolation_level=None)) as drugi:
            drugi.execute("BEGIN IMMEDIATE")
            with mock.patch.object(J.sqlite3, "connect", side_effect=lambda *a, **k: pravi(*a, **{**k, "timeout": .05})):
                self.prolaz(uredno=False)
            drugi.execute("ROLLBACK")
        self.assertIn("database is locked", "".join(self.log))
        self.prolaz(NOW + H)
        self.assertEqual(len(self.redovi("smjer24")), 1)

    def test_the_sources_are_only_read(self):
        self.dani({d: 100.0 + d % 3 for d in range(DAN - 500, DAN + 1)})
        self.sati({NOW - i * H: 100.0 + i for i in range(200)})
        self.zakljucak(NOW - 2 * D)
        FJ.prolaz(NOW, log=lambda *a: None)
        def otisci():
            out = {}
            for f in sorted(os.listdir(self.d)):
                if f != "zapisnik.db":
                    with open(os.path.join(self.d, f), "rb") as x:
                        out[f] = hashlib.sha256(x.read()).hexdigest()
            return out
        prije = otisci()
        self.prolaz()
        self.assertEqual(otisci(), prije)

    def test_the_command_of_the_schedule(self):
        e = [x for x in run_sched.VAL2 if x[0] == "zapisnik"]
        self.assertEqual(e, [("zapisnik", run_sched.every, (["zapisnik/posao.py", "prolaz"], 60.0, True), "zapisnik/posao.py")])
        self.assertIn("\n  zapisnik zapisnik/posao.py prolaz  every 60 min", run_sched.__doc__)
        env = {**{k: v for k, v in os.environ.items() if not k.endswith("_DB")}, "DATA_DIR": self.d, "MAKRO_SIT_DB": self.mdb, "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, os.path.join(ROOT, "zapisnik", "posao.py"), "prolaz"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertRegex(r.stdout, r"^zapisnik: otisak \d{4}-W\d\d: redaka 0, sha256 [0-9a-f]{64}\n$")        # the first look on an empty server
        self.assertEqual(sorted(os.listdir(self.d)), ["zapisnik.db"])


class Odvojeno(unittest.TestCase):
    """Nothing that trades, scores or notifies reads any of this, and no page shows it yet."""

    def test_the_repository(self):
        citac = re.compile(r"\b(?:from|import) zapisnik\b|zapisnik\.db|ZAPISNIK_DB|zapisnik/posao\.py|zapisnik\.(?:podaci|posao)")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                p = os.path.relpath(os.path.join(d, f), ROOT)
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml", ".js")) and not p.startswith(("zapisnik/", "tests/")):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(p)
        # 28.12.: the learning tool writes its estimates through the ledger's own rule, reads how many have their result, and nothing that trades reads it either (its own test)
        self.assertEqual(tko, {"run_sched.py", "critic/deep.py", "ucenje/smjer.py", "ucenje/podaci.py", "ucenje/posao.py", "ucenje/dnevnik.py"})

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("zapisnik.db", deep.DENY_DBS)

    def test_no_network_and_one_writer(self):
        for f in ("__init__.py", "podaci.py", "posao.py"):
            with open(os.path.join(ROOT, "zapisnik", f), encoding="utf-8") as x:
                s = x.read()
            self.assertNotRegex(s, r"(?i)urllib|requests|https?:|http\.|import numpy", f)
            if f == "posao.py":
                self.assertEqual(re.findall(r"UPDATE (\w+) SET ([^\"]*?) WHERE", s), [("tvrdnja", "ishod=?, tocno=?, ocijenjeno=?")])
                self.assertNotRegex(s, r"\b(?:DELETE|DROP|REPLACE)\b")
        self.assertEqual(J._redci("/nema/ga.db", "SELECT 1"), [])


if __name__ == "__main__":
    unittest.main()
