"""28.12.: the graduation tracker follows a random part of the new graduations (longtail/config.json "own_key" uzorak), offline.

Off as shipped (1.0). With 0.10 every graduation is still counted from Solana, a hash of its address decides once whether its price
is followed, and nothing outside the sample is ever asked for. A smaller budget is refused until then.

  python3 -m unittest tests.test_uzorak_offline
"""
import contextlib
import functools
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from html import unescape
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from event_calendar import http as H  # noqa: E402
from longtail import check as C, creators, gecko as G, kljuc, kohorta as K, lanac, lt2, store, vlastiti as V  # noqa: E402
from paket import gradnja as PG  # noqa: E402
from prijekupnje import izracun  # noqa: E402
from report import pregled as P  # noqa: E402
from tests import (test_kljuc_offline as TK, test_lt2_offline as TL, test_ltcheck_offline as TC, test_prijekupnje_uzorak as TU,  # noqa: E402
                   test_tjedni_pregled_offline as TP)
from tests.test_petina_offline import izvor  # noqa: E402
from ui import bondanjeui as B, longtailpub as L, makrosit as MS, paketstr as PS, provjeraui as PU, tokenstranica as TS  # noqa: E402

DAY, SAD = 86400, TL.NOW2
OD = SAD - 10 * DAY             # the made-up tracker of the pages below: the sample began ten days ago


def dio(x):
    return mock.patch.object(kljuc, "uzorak", lambda: x)


class Izbor(TK.Base):
    """Who is in: decided by the address, when the graduation is found, for good."""

    def pusti(self, n, od=0, svakih=60, ime="P"):
        for i in range(n):
            self.node.add(f"{ime}s{i}", self.t + od + i * svakih, f"{ime}{i}")
        return [f"{ime}{i}" for i in range(n)]

    def stanja(self):
        return dict(tuple(r) for r in self.q("SELECT pool, state FROM own_new"))

    def upitani(self):
        """Every pool that is named in any request."""
        return {p for path, _k in self.cg.log for p in (path.split("/multi/")[1].split("?")[0].split(",") if "/multi/" in path
                                                        else [path.split("/pools/")[1].split("/")[0]] if "/pools/" in path else [])}

    def test_shipped_off_and_a_value_without_sense_means_every_one(self):
        self.assertEqual(kljuc.settings()["uzorak"], 1.0)
        for x in (None, "0.1", True, 0, -1, 1, 2, float("nan"), [0.1]):
            with mock.patch.object(kljuc, "settings", lambda: {"uzorak": x}):       # noqa: B023
                self.assertEqual(kljuc.uzorak(), 1.0, x)
        with mock.patch.object(kljuc, "settings", lambda: {"uzorak": 0.1}):
            self.assertEqual(kljuc.uzorak(), 0.1)

    def test_off_nothing_is_outside_and_nothing_is_noted(self):
        o = self.own()
        self.pusti(60)
        self.run_for(o, 2 * 3600)
        self.assertEqual(set(self.stanja().values()), {"in"})
        self.assertIsNone(store.kv_get(self.con, "own:uzorak"))
        self.assertEqual(lt2.uzorak(self.con), [])
        self.assertNotIn("sample", " ".join(self.said))

    def test_all_are_counted_and_only_the_part_is_asked_for(self):
        with dio(0.1):
            o = self.own()
            self.t = prvi = (self.t // DAY + 1) * DAY - 60
            svi = self.pusti(750, od=120, svakih=120)               # one day, and the next one's beginning
            self.run_for(o, DAY + 7200)
            unutra = {p for p in svi if V.rank(p) < 0.1}
            self.assertGreater(len(unutra), 50)
            st = self.stanja()
            self.assertEqual(set(st), set(svi))                     # the whole list is there
            self.assertEqual({p for p, s in st.items() if s != "izvan"}, unutra)
            self.assertEqual({p for p, in self.q("SELECT pool FROM pools")}, unutra)
            self.assertEqual(self.upitani(), unutra)
            d = K._day(self.t - DAY)
            self.assertEqual(self.q("SELECT n FROM capture_days WHERE src='migr' AND day=?", d)[0][0],
                             sum(1 for i in range(750) if 120 + i * 120 - 60 < DAY))        # the day's count is that of all
            self.assertRegex(" ".join(self.said), r"migrations in 24 h: 7\d\d \(6\d\d outside the sample\)")
        self.assertEqual(lt2.uzorak(self.con), [{"since_ts": prvi, "share": 0.1}])

    def test_the_address_alone_decides(self):
        """Another price, another liquidity, another time and order: the same ones are in."""
        skupovi = []
        for seme in (1, 2):
            self.tearDown()
            self.doCleanups()
            self.setUp()
            r = random.Random(seme)
            with dio(0.1):
                o = self.own()
                for i in r.sample(range(300), 300):
                    self.node.add(f"s{i}", self.t + 30 + r.randrange(3000), f"P{i}")
                    self.cg.price[f"P{i}"], self.cg.liq[f"P{i}"] = r.choice((1e-7, 3e-5, 4e-4)), r.choice((0, 40, 12000))
                self.run_for(o, 3600)
                skupovi.append({p for p, s in self.stanja().items() if s != "izvan"})
        self.assertEqual(skupovi[0], skupovi[1])
        self.assertEqual(skupovi[0], {f"P{i}" for i in range(300) if V.rank(f"P{i}") < 0.1})

    def test_a_token_keeps_its_place_when_the_part_changes(self):
        with dio(1.0):
            o = self.own()
            self.pusti(100, svakih=30, ime="A")
            self.run_for(o, 3600)
        with dio(0.1):
            self.pusti(100, od=60, svakih=30, ime="B")
            self.node.add("gap", self.t - 5, "GAP")                 # created before the change, found after it: followed as before
            self.run_for(o, 3600)
            b = self.stanja()
            od = lt2.uzorak(self.con)[0]["since_ts"]
            self.assertEqual({p for p, s in b.items() if s == "izvan"}, {f"B{i}" for i in range(100) if V.rank(f"B{i}") >= 0.1})
            self.assertEqual(b["GAP"], "in")
            pratimo = {p for p, in self.q("SELECT pool FROM own_state WHERE next_ts IS NOT NULL")}
            self.assertGreaterEqual(len([p for p in pratimo if p[0] == "A"]), 100)         # and those from before are read on
        with dio(0.5):
            pola = self.t
            self.pusti(100, od=60, svakih=30, ime="C")
            self.run_for(o, 3600)
            c = self.stanja()
            self.assertEqual({p: s for p, s in c.items() if p[0] == "B"}, {p: s for p, s in b.items() if p[0] == "B"})
            self.assertEqual({p for p, s in c.items() if s == "izvan" and p[0] == "C"}, {f"C{i}" for i in range(100) if V.rank(f"C{i}") >= 0.5})
            self.assertEqual(lt2.uzorak(self.con), [{"since_ts": od, "share": 0.1, "until_ts": pola}, {"since_ts": pola, "share": 0.5}])
        with dio(1.0):                                              # back: every new one again, the ones outside stay outside
            nazad = self.t
            self.pusti(50, od=60, svakih=30, ime="D")
            o2 = V.Own(self.con, self.gk, self.node, None, None, lambda *a: None)           # a restart remembers the changes
            self.run_for(o2, 3600)
            self.assertEqual({s for p, s in self.stanja().items() if p[0] == "D"}, {"in"})
            self.assertEqual(sum(s == "izvan" for p, s in self.stanja().items() if p[0] == "B"), sum(s == "izvan" for s in b.values()))
            vremena = lt2.uzorak(self.con)
            self.assertEqual(vremena, [{"since_ts": od, "share": 0.1, "until_ts": pola}, {"since_ts": pola, "share": 0.5, "until_ts": nazad}])
            for a, b, kojih in ((0, od, []), (od - 9, od + 1, vremena[:1]), (od, pola, vremena[:1]), (pola - 1, pola + 1, vremena), (pola, nazad, vremena[1:]),
                                (nazad - 1, nazad + DAY, vremena[1:]), (nazad, nazad + DAY, []), (nazad, None, [])):          # a day asks for itself
                self.assertEqual(lt2.uzorak(self.con, a, b), kojih, (a, b))
            self.assertEqual(len(json.loads(store.kv_get(self.con, "own:uzorak"))), 3)

    def test_the_change_counts_only_once_it_is_written_down(self):
        """Another job can hold the database at that moment. Nothing may be left out before the pages can know since when."""
        with dio(1.0):
            o = self.own()
            self.run_for(o, 300)
        self.con.execute("PRAGMA busy_timeout=0")
        drugi = sqlite3.connect(self.tmp.name + "/s.db", isolation_level=None)
        self.addCleanup(drugi.close)
        drugi.execute("BEGIN IMMEDIATE")
        with dio(0.1):
            self.pusti(60, od=5, svakih=2, ime="L")
            self.run_for(o, 180)
            self.assertIn("database is locked", " ".join(self.said))
            self.assertEqual((o.parts, lt2.uzorak(self.con)), ([], []))
            drugi.execute("ROLLBACK")
            slobodno = self.t
            self.pusti(60, od=90, svakih=5, ime="M")
            self.run_for(o, 1800)
        [x] = lt2.uzorak(self.con)
        self.assertEqual([[x["since_ts"], x["share"]]], o.parts)
        self.assertGreaterEqual(x["since_ts"], slobodno)
        st = self.stanja()
        self.assertLessEqual({st[f"L{i}"] for i in range(60)}, {"in", "late"})          # created before it: followed
        self.assertEqual({p for p, s in st.items() if s == "izvan"}, {f"M{i}" for i in range(60) if V.rank(f"M{i}") >= 0.1})

    def test_dust_is_dust_on_both_sides(self):
        with dio(0.1), mock.patch.object(lanac, "_sol", lambda tx, pool: 0.6):
            o = self.own()
            self.pusti(40, svakih=20)
            self.run_for(o, 1800)
        self.assertEqual(set(self.stanja().values()), {"small"})
        self.assertEqual(self.cg.log, [])

    @contextlib.contextmanager
    def prava_mjesavina(self):
        """Solana's list as it was on 22.12.: of 50 pools 34 graduations (P), 8 of dust (D) and 8 of tokens without the suffix (O)."""
        def migracija(tx):
            m = TK.fake_migration(tx)
            return dict(m, token="T" + m["pool"]) if m and m["pool"][0] == "O" else m
        with mock.patch.object(lanac, "_sol", lambda tx, pool: 0.6 if pool[0] == "D" else 85.0), mock.patch.object(K, "migration", migracija):
            yield

    @mock.patch.object(V, "READS_MIN", 0)
    def test_dust_and_other_tokens_take_no_place_in_the_plan(self):
        """They are never asked for, so nothing is kept for them: with a tenth followed they are four of five on the list."""
        with dio(0.1), self.prava_mjesavina():
            o = self.own()
            for ime, n in (("P", 408), ("D", 96), ("O", 96)):
                self.pusti(n, svakih=DAY // n, ime=ime)
            self.run_for(o, DAY + 600, 300)
            unutra = sum(V.rank(f"P{i}") < 0.1 for i in range(408))
            self.assertEqual({s: sum(x == s for x in self.stanja().values()) for s in ("small", "other")}, {"small": 96, "other": 96})
            self.assertAlmostEqual(o.expected(self.t), 1.05 * unutra, delta=3)
        with dio(1.0):                                              # as shipped: the plan counts the whole list, as before
            self.assertAlmostEqual(o.expected(self.t), 1.05 * (unutra + 192), delta=6)

    @mock.patch.object(V, "READS_MIN", 0)
    def test_the_plan_of_the_day_counts_the_sample_only(self):
        with dio(0.1):
            o = self.own()
            self.assertAlmostEqual(o.expected(self.t), 47.25)       # a tenth of the 450 expected before a day is counted
            self.pusti(720, svakih=120)
            self.run_for(o, DAY + 600, 300)
            unutra = sum(V.rank(f"P{i}") < 0.1 for i in range(720))
            self.assertAlmostEqual(o.expected(self.t), 1.05 * unutra, delta=4)

    def test_every_sampled_one_has_its_first_price_with_two_hundred_calls(self):
        """The trap the sample is for: 450 a day beside the dust, one in eight already under a graduation's range at the first look. And
        the first six hours of all of them are read too."""
        os.environ.update(CG_DAILY_CALLS="3065", CG_TRACKER_DAY="200", CG_MEME_UDIO="0.2")
        self.t = TK.utc(2027, 1, 20)
        r = random.Random(3)
        with dio(0.1), self.prava_mjesavina():
            o = self.own()
            for i in range(900):
                self.node.add(f"s{i}", self.t + 60 + int(r.random() * 2 * DAY), f"P{i}")
                self.cg.price[f"P{i}"] = 3e-5 if r.random() > .13 else 1e-5
            for ime in "DO":
                for i in range(212):
                    self.node.add(f"{ime}s{i}", self.t + 60 + int(r.random() * 2 * DAY), f"{ime}{i}")
            self.run_for(o, 2 * DAY + 8 * 3600, 120)
        self.assertLessEqual(max(n for n, in self.q("SELECT SUM(n) FROM own_calls GROUP BY day")), 200)
        n, bez = self.q("SELECT COUNT(*), SUM(price0 IS NULL) FROM pools")[0]
        self.assertEqual((n, bez), (sum(V.rank(f"P{i}") < 0.1 for i in range(900)), 0))
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools p WHERE NOT EXISTS (SELECT 1 FROM early e WHERE e.pool = p.pool)")[0][0], 0)

    def test_the_new_ones_are_looked_at_in_time_beside_the_old_paths(self):
        """The paths of the full days before it wait for weeks. On a small budget they took every call the first looks of a tenth did
        not need, the re-reads took the rest, and a new graduation was first looked at after half an hour."""
        os.environ.update(CG_DAILY_CALLS="3065", CG_TRACKER_DAY="200", CG_MEME_UDIO="0.2")
        self.t = TK.utc(2027, 1, 20)
        r = random.Random(5)
        for i in range(1200):
            self.node.add(f"s{i}", self.t + 60 + int(r.random() * 2 * DAY), f"P{i}")
        with dio(0.1):
            o = self.own()
            for i in range(3000):
                if V.rank(f"STARI{i}") < 0.1:                       # those were read in the eight days, first of all
                    continue
                ts = self.t - int((8 + r.random() * 5) * DAY)
                self.con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) VALUES "
                                 "(?,?,'x','pumpswap',?,?,3e-5,30000,'pump.fun')", (f"STARI{i}", f"S{i}pump", ts, ts + 60))
            self.con.commit()
            self.run_for(o, 2 * DAY, 60)
        dan = dict(tuple(r) for r in self.q("SELECT kind, n FROM own_calls WHERE day = '2027-01-21'"))
        self.assertGreaterEqual(dan["read"], 85)
        self.assertLessEqual(sum(dan.values()), 200)
        kasno = [r["first_seen_ts"] - r["created_ts"] > V.LATE_S for r in self.q(
            "SELECT created_ts, first_seen_ts FROM pools WHERE pool LIKE 'P%' AND created_ts >= ?", TK.utc(2027, 1, 21))]
        self.assertGreater(len(kasno), 45)
        self.assertLess(sum(kasno) / len(kasno), .25)
        self.assertEqual(self.q("SELECT COUNT(*) FROM pools p WHERE pool LIKE 'P%' AND created_ts < ? AND NOT EXISTS "
                                "(SELECT 1 FROM early e WHERE e.pool = p.pool)", self.t - 12 * 3600)[0][0], 0)

    def test_every_one_followed_the_readings_ask_as_before(self):
        with dio(1.0):
            o = self.own()
            self.assertAlmostEqual(o.expected(self.t), 472.5)
            with mock.patch.object(H, "cg_tracker_free", lambda now=None: 0):
                self.assertTrue(o.spare(self.t))
        with dio(0.1):
            self.assertAlmostEqual(o.expected(self.t), V.READS_MIN)
            for slobodno, ima in ((V.NEW_FREE + 1, True), (V.NEW_FREE, False)):
                with mock.patch.object(H, "cg_tracker_free", lambda now=None: slobodno):       # noqa: B023
                    self.assertEqual(o.spare(self.t), ima)

    def test_the_creator_of_one_outside_is_read_too(self):
        with dio(0.1):
            o = self.own()
            self.pusti(60, svakih=10)
            self.run_for(o, 1800)
        due = creators.curve_due(self.con, self.t)
        self.assertEqual(set(due), {TK.token(f"P{i}") for i in range(60)})
        self.assertEqual(len(creators.curve_due(self.con, self.t, 7)), 7)
        self.con.executemany("INSERT INTO creators VALUES (?,'curve','W',0,1)", [(t,) for t in due])
        self.assertEqual(creators.curve_due(self.con, self.t), [])
        self.con.execute("DROP TABLE own_new")                      # a database of a tracker that never ran on the own key
        self.assertEqual(creators.curve_due(self.con, self.t), [])


class Proracun(TK.Base):
    """The smaller budget comes after the sample, never before it."""

    def dnevno(self):
        return H.cg_tracker_cap(3065), H.cg_udio()

    def test_a_small_budget_is_refused_while_every_one_is_followed(self):
        self.addCleanup(os.environ.pop, "CG_MEME_UDIO", None)
        os.environ.update(CG_DAILY_CALLS="3065", CG_TRACKER_DAY="200", CG_MEME_UDIO="0.2")
        self.assertEqual(self.dnevno(), (1000, 0.5))
        red = H.cg_tracker_line(self.t)
        self.assertIn("CG_TRACKER_DAY=200 and CG_MEME_UDIO=0.2 refused: too little for the graduations followed", red)
        self.assertIn("tracker 0 of 1000", red)
        o = self.own()
        self.run_for(o, 60)
        self.assertIn("CG_TRACKER_DAY=200", " ".join(self.said))    # and the tracker's own log has it
        with dio(0.1):
            self.assertEqual(self.dnevno(), (200, 0.2))
            self.assertNotIn("too little for the graduations", H.cg_tracker_line(self.t))
        with dio(0.1):
            for dnevno, ima in (("199", 1000), ("100", 1000), ("200", 200), ("250", 250)):
                os.environ["CG_TRACKER_DAY"] = dnevno
                self.assertEqual(self.dnevno(), (ima, 0.2), dnevno)
        os.environ["CG_TRACKER_DAY"] = "200"
        for x, ima in ((0.15, (1000, 0.2)), (0.25, (1000, 0.5)), (0.5, (1000, 0.5))):        # a larger part needs more than that too
            with dio(x):
                self.assertEqual(self.dnevno(), ima, x)
                self.assertIn("too little for the graduations", H.cg_tracker_line(self.t))

    def test_what_is_no_small_budget_is_as_before(self):
        self.addCleanup(os.environ.pop, "CG_MEME_UDIO", None)
        self.assertEqual(self.dnevno(), (1000, 0.5))
        self.assertNotIn("too little for the graduations", H.cg_tracker_line(self.t))
        for x, y, ima in (("0", "0", (0, 0)), ("5000", "1", (1000, 1)), ("1000", "0.5", (1000, 0.5)), ("abc", "", (1000, 0.5))):
            os.environ.update(CG_TRACKER_DAY=x, CG_MEME_UDIO=y)     # 0 stops it: nothing is read, so nothing is left out by its result
            self.assertEqual(self.dnevno(), ima)
            self.assertNotIn("too little for the graduations", H.cg_tracker_line(self.t))
        self.assertEqual(H.cg_tracker_cap(900), 300)                # a third of a small day, as before


def vlastiti_kljuc(con):
    """The tables and the date of the tracker on MemeSonar's own key, 24 days ago."""
    lanac.ensure(con)
    store.kv_set(con, "own:since", OD - 14 * DAY)


def dodaj_izvan(con, info, n=40):
    """n graduations a day outside the sample since OD, as the tracker writes them down: no price, no pools row, a creator. Every tenth is
    launched by a wallet that comes back, three by one that no followed graduation has."""
    vlastiti_kljuc(con)
    store.kv_set(con, "own:uzorak", json.dumps([[OD, 0.1]]))
    red = []
    for i in range(10 * n):
        ts, tok = OD + 60 + i * DAY // n, TL._wallet(f"izvan{i}")
        who = info["repeat"][1 + i // 10 % 6] if i % 10 == 0 else TL._wallet("samo-izvan") if i in (1, 2, 3) else TL._wallet(f"k{i}")
        con.execute("INSERT INTO own_new VALUES (?,?,?,?,?,85,'izvan',0,0)", (f"IZV{i}", tok, f"sig{i}", ts, ts + 40))
        con.execute("INSERT INTO creators VALUES (?,'curve',?,0,?)", (tok, who, SAD))
        red.append((tok, who, ts))
    con.execute("INSERT INTO wallet_kind VALUES (?,?,0,?)", (TL._wallet("samo-izvan"), lt2.SYSTEM_PROGRAM, SAD))
    con.commit()
    return red


class Brojke(unittest.TestCase):
    """What the numbers count once some graduations are only counted: shares of the followed ones, launches of all."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, True)
        cls.con = store.connect(os.path.join(cls.dir, "s.db"))
        cls.addClassCleanup(cls.con.close)
        cls.info = TL.build_lt2(cls.con)
        vlastiti_kljuc(cls.con)
        cls.bez = lt2.compute(cls.con, SAD, lt2.fates(cls.con))
        store.kv_set(cls.con, "own:uzorak", json.dumps([[OD, 0.1]]))
        cls.prije_redci = lt2.fates(cls.con)                        # the same time, before the ones outside are written down
        cls.prije = lt2.compute(cls.con, SAD, cls.prije_redci)
        cls.izvan = dodaj_izvan(cls.con, cls.info)
        cls.redci = lt2.fates(cls.con)
        cls.x = lt2.compute(cls.con, SAD, cls.redci)

    def test_the_block_says_since_when_which_part_and_of_how_many(self):
        self.assertNotIn("sample", self.bez)
        prati = sum(1 for r in self.redci if r["launchpad"] == "pump.fun" and r["created_ts"] >= OD)
        self.assertEqual(self.x["sample"], {"periods": [{"since_ts": OD, "share": 0.1}], "followed": prati, "counted": prati + 400})
        code, body = lt2.public_json({"lt2": self.x})
        self.assertEqual((code, json.loads(body)["sample"]), (200, self.x["sample"]))
        self.assertEqual(lt2.survival_csv({"lt2": self.x}), lt2.survival_csv({"lt2": self.prije}))

    def test_every_share_is_that_of_the_followed_ones(self):
        for k in ("n", "cohort", "coverage", "curve", "deaths", "where", "rugs", "similar", "below"):
            self.assertEqual(self.x[k], self.prije[k], k)
        for a, b in zip(self.x["months"], self.prije["months"]):
            self.assertEqual({k: a[k] for k in ("key", "n", "cp", "ripe", "complete")}, {k: b[k] for k in ("key", "n", "cp", "ripe", "complete")})

    def test_found_per_day_and_the_coverage_count_all_of_them(self):
        m = {r["key"]: r for r in self.x["months"]}
        p = {r["key"]: r for r in self.prije["months"]}
        po_mj = {}
        for _t, _w, ts in self.izvan:
            po_mj[lt2._month(ts)] = po_mj.get(lt2._month(ts), 0) + 1
        for k, r in m.items():
            dana = p[k]["n"] / p[k]["per_day"]
            self.assertAlmostEqual(r["per_day"], (p[k]["n"] + po_mj.get(k, 0)) / dana, delta=.3)
        k = max(po_mj)
        self.assertGreater(m[k]["coverage"], p[k]["coverage"] + .4)         # a tenth followed is not a tenth found

    def test_a_wallets_launches_are_counted_in_full(self):
        """fates, the one-pool reading of the token check and the wallet's history agree, and how they ended comes from the followed ones."""
        svi = {}
        for r in self.redci:
            if r["creator"]:
                svi.setdefault(r["creator"], []).append(r["created_ts"])
        for _t, w, ts in self.izvan:
            svi.setdefault(w, []).append(ts)
        promjena = 0
        for a, b in zip(sorted(self.prije_redci, key=lambda r: r["pool"]), sorted(self.redci, key=lambda r: r["pool"])):
            self.assertEqual({k: v for k, v in a.items() if k != "prior"}, {k: v for k, v in b.items() if k != "prior"})
            if b["creator"]:
                self.assertEqual(b["prior"], sum(t < b["created_ts"] for t in svi[b["creator"]]))
                promjena += b["prior"] != a["prior"]
        self.assertGreater(promjena, 5)
        for r in [r for r in self.redci if r["creator"] in self.info["repeat"]][:25]:
            self.assertEqual(lt2.fate_one(self.con, r["pool"])["prior"], r["prior"])
        w = self.info["repeat"][2]
        ukupno, van = len(svi[w]), sum(x == w for _t, x, _ts in self.izvan)
        h = lt2.creator_history(self.con, w, now=SAD)
        self.assertEqual((h["n"], h["outside"], h["first_ts"], h["last_ts"]), (ukupno, van, min(svi[w]), max(svi[w])))
        self.assertLessEqual(h["old_24h"], ukupno - van)
        do = OD + 5 * DAY
        h = lt2.creator_history(self.con, w, before_ts=do, now=SAD)
        self.assertEqual(h["n"], sum(t < do for t in svi[w]))
        prvi = [TL._wallet("nitko"), self.info["repeat"][7]]
        self.assertNotIn("outside", lt2.creator_history(self.con, prvi[0], now=SAD))

    def test_the_wallets_with_the_most_graduations(self):
        cr, pr = self.x["creators"], self.prije["creators"]
        self.assertEqual(cr["n_known"], pr["n_known"] + 400)
        self.assertEqual(cr["multi_wallets"], pr["multi_wallets"] + 1)
        top = {t["wallet"]: t for t in cr["top"]}
        samo = top[TL._wallet("samo-izvan")]            # three launches, none followed: the count stands, nothing is said of their end
        self.assertEqual((samo["n"], samo["outside"], samo["old_24h"], samo["old_7d"], samo["rugs_known"]), (3, 3, 0, 0, 0))
        for t in pr["top"]:
            n = top[t["wallet"]]
            self.assertEqual(n["n"], t["n"] + n.get("outside", 0))
            self.assertEqual({k: n[k] for k in ("died_24h", "old_24h", "rugs", "rugs_known", "alive_7d", "old_7d")},
                             {k: t[k] for k in ("died_24h", "old_24h", "rugs", "rugs_known", "alive_7d", "old_7d")})
        self.assertEqual([t["n"] for t in cr["top"]], sorted((t["n"] for t in cr["top"]), reverse=True))


class Ulaz(unittest.TestCase):
    """From which age a followed token counts. One drawn by its address is in whether or not it lived to our first look."""

    @classmethod
    def setUpClass(cls):
        cls.con = store.connect(":memory:")
        cls.addClassCleanup(cls.con.close)
        vlastiti_kljuc(cls.con)
        r, cls.umro = random.Random(8), {}
        for i in range(900):
            uz = i % 3 > 0                                          # two of three since the sample began, one from the full days before it
            ts = (OD if uz else OD - 5 * DAY) + int(r.random() * 1.5 * DAY)
            x = r.random()
            smrt = r.uniform(.03, 1) if x < .4 else r.uniform(1, 6) if x < .7 else r.uniform(6, 24) if x < .82 else 1e9
            pool, cijena = f"{'U' if uz else 'S'}{i}", (lambda age: 3e-5 if age < smrt else 1e-6)       # noqa: B023
            cls.con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) VALUES "
                            "(?,?,'x','pumpswap',?,?,3e-5,30000,'pump.fun')", (pool, f"T{i}pump", ts, ts + 2400))
            sat = ts // 3600 * 3600
            if i % 2:                                               # the week read hour by hour; the others have our readings only
                cls.con.execute("INSERT INTO candles VALUES (?,-1,0,0,0,0,0)", (pool,))
                cls.con.executemany("INSERT INTO candles VALUES (?,?,3e-5,3e-5,1e-6,?,900)",
                                    [(pool, t, cijena((t + 3600 - ts) / 3600)) for t in range(sat, sat + 169 * 3600, 3600)])
                kraj = next((t + 3600 for t in range(sat, sat + 169 * 3600, 3600) if (t + 3600 - ts) / 3600 >= smrt), None)
            else:
                dobi = [2 / 3 + k / 2 for k in range(12)] + list(range(7, 24)) + list(range(24, 169, 3))
                cls.con.executemany("INSERT INTO obs (pool, ts, age_h, price, liq, vol_h24, fdv) VALUES (?,?,?,?,9e3,9e4,?)",
                                    [(pool, ts + int(a * 3600), a, cijena(a), cijena(a) * 1e9) for a in dobi])
                a = next((a for a in dobi if a >= smrt), None)
                kraj = None if a is None else -(-(ts + a * 3600) // 3600) * 3600
            cls.umro[pool] = None if kraj is None else (kraj - ts) / 3600
        store.kv_set(cls.con, "own:uzorak", json.dumps([[OD, 0.1]]))
        cls.con.commit()
        cls.redci = {r["pool"]: r for r in lt2.fates(cls.con)}

    def test_the_shares_are_those_of_all_drawn(self):
        uz = [r for p, r in self.redci.items() if p[0] == "U"]
        self.assertEqual((len(uz), {r["entry_h"] for r in uz}), (600, {0.0}))
        c = lt2._table(uz, SAD, (1, 6, 24))["cp"]
        for cp in (1, 6, 24):
            istina = sum(self.umro[r["pool"]] is None or self.umro[r["pool"]] > cp for r in uz) / 600
            self.assertAlmostEqual(c[cp]["s"], istina, delta=.0001, msg=cp)
        kasnije = lt2._table([dict(r, entry_h=2 / 3) for r in uz], SAD, (1, 6, 24))["cp"]          # counted from a first look at 40 minutes
        for cp in (1, 6, 24):
            self.assertGreater(kasnije[cp]["s"], c[cp]["s"] * 1.03, cp)

    def test_one_from_before_counts_from_our_first_look(self):
        self.assertEqual({round(r["entry_h"], 4) for p, r in self.redci.items() if p[0] == "S"}, {.6667})

    def test_the_token_check_counts_the_same(self):
        for p in ("U1", "U2", "U4", "S0", "S3"):
            self.assertEqual(lt2.fate_one(self.con, p), self.redci[p])

    def test_only_what_solana_lists(self):
        """A pool of another launchpad was found on a list of living pools: it counts from the day we found it."""
        uz = lt2.uzorak(self.con)
        self.assertTrue(lt2._drawn(uz, "pump.fun", OD))
        for lp, ts in (("letsbonk", OD + 60), ("pump.fun", OD - 1), ("pump.fun", None), (None, OD + 60)):
            self.assertFalse(lt2._drawn(uz, lp, ts))
        self.assertFalse(lt2._drawn([{"since_ts": OD, "share": .1, "until_ts": OD + 60}], "pump.fun", OD + 60))


class Stranica(unittest.TestCase):
    """The public tracker pages, the data files and what they say, from the same made-up tracker with and without the sample."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, True)
        cls.db = {}
        for ime in ("bez", "uz"):
            cls.db[ime] = os.path.join(cls.dir, ime + ".db")
            con = store.connect(cls.db[ime])
            info = TL.build_lt2(con)
            vlastiti_kljuc(con)
            if ime == "uz":
                dodaj_izvan(con, info)
            con.execute("INSERT INTO calls VALUES (?, 'live', 700)", (time.strftime("%Y-%m-%d", time.gmtime(SAD)),))
            con.commit()
            con.close()
        cls.html = {(i, g): cls.nacrtaj(i, lambda: L.survival_page(g, SAD)) for i in cls.db for g in ("en", "hr")}       # noqa: B023

    @classmethod
    def nacrtaj(cls, ime, fn):
        con = L._ro(cls.db[ime])
        try:
            cls.data = L.compute(con, SAD)
        finally:
            con.close()
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": cls.db[ime]}), mock.patch.object(L, "summary", lambda: (cls.data, "ok")):
            return fn()

    @staticmethod
    def tekst(html):
        html = re.sub(r"(?s)<(script|style).*?</\1>", " ", html)
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))

    def test_without_the_sample_no_sentence_changes(self):
        for g in ("en", "hr"):
            self.assertIs(L._tx(L.T2, {"n": 1}, g), L.T2[g])
            self.assertIs(L._tx(L.T, None, g), L.T[g])
            t = self.tekst(self.html["bez", g])
            for r in ("random sample", "slučajnom uzorku", "slučajnog uzorka", "[s]", "[dio]"):
                self.assertNotIn(r, t)

    def test_nothing_says_every_one_or_seen_live_any_more(self):
        zabranjeno = {"en": ("Every pump.fun graduation we saw", "measured on every graduation", "graduations we saw live", "seen live", "Seen live",
                             "we saw from the start", "is read for a random part", "counts every graduation as we found it",
                             "counts every graduation from its start", "graduations we tracked", "Graduations we tracked", "of all graduations die",
                             "<th>Newest</th>"),
                      "hr": ("Svako pump.fun bondanje koje smo vidjeli", "izmjereno na svakom", "vidjeli uživo", "viđeno uživo", "Viđeno uživo", "viđenih uživo",
                             "vidjeli od početka", "čita se za slučajni dio", "Siva linija broji svako bondanje", "bondanja koja smo pratili s ",
                             "svih bondanja umre", "<th>Najnovije</th>")}
        for g, izrazi in zabranjeno.items():
            for i in izrazi:
                self.assertNotIn(i, unescape(self.html["uz", g]), i)
            self.assertTrue([i for i in izrazi if i in unescape(self.html["bez", g])])
            self.assertNotRegex(self.tekst(self.html["uz", g]), r"\[[^\]]*[|a-zN][^\]]*\]")       # no mark is left unfilled

    def test_the_page_says_it_on_top_in_the_method_and_once_at_a_chart_that_crosses_the_day(self):
        d = {"en": "1 Mar 2026", "hr": "1. 3. 2026."}
        self.assertEqual(L._date(OD, "en"), d["en"])
        rec = {"en": (f"Since {d['en']} we count every new pump.fun graduation and follow the price of a random sample, about one in ten.",
                      f"These are the shares of a random sample since {d['en']}, about one in ten.", "“found per day” and “coverage” still count every graduation",
                      "So far {N} counted since that day, {n} of them followed."),
               "hr": (f"Od {d['hr']} brojimo svako novo pump.fun bondanje, a cijenu pratimo na slučajnom uzorku, otprilike svakom desetom.",
                      f"Od {d['hr']} udjeli su izmjereni na slučajnom uzorku, otprilike svakom desetom.", "„dnevno” i „pokrivenost” i dalje broje svako bondanje",
                      "Otad je izbrojeno {N}, a praćeno {n}.")}
        for g, (vrh, graf, mjeseci, metoda) in rec.items():
            t = self.tekst(self.html["uz", g])
            u = self.nacrtaj("uz", lambda: self.data["lt2"]["sample"])
            for x in (vrh, graf, mjeseci, metoda.format(N=L._num(u["counted"], g), n=L._num(u["followed"], g))):
                self.assertEqual(t.count(x), 1, x)
            slika = self.html["uz", g][self.html["uz", g].index("id=\"fig-rugs\""):]
            self.assertIn(graf, unescape(slika[:slika.index("</figure>")]))

    def test_while_the_numbers_are_computed_the_page_already_says_it(self):
        """After a deploy without a stored copy: the lead, the description and the note have no block to follow, only the store."""
        def bez_brojki():
            with mock.patch.object(L, "summary", lambda: (None, "computing")):
                return L.survival_page(g, SAD)
        for g, sve, uvod, opis, nota in (
                ("en", "Every pump.fun, letsbonk and bags graduation we can see", "Graduations from pump.fun, letsbonk and bags, followed from the minute",
                 "among those we follow.", "Since 1 Mar 2026 we count every new pump.fun graduation and follow the price of a random sample"),
                ("hr", "Svako pump.fun, letsbonk i bags bondanje koje vidimo", "Bondanja s pump.funa, letsbonka i bagsa, praćena od minute",
                 "izmjereno na bondanjima koja pratimo.", "Od 1. 3. 2026. brojimo svako novo pump.fun bondanje, a cijenu pratimo na slučajnom uzorku")):
            uz, bez = (unescape(self.nacrtaj(i, bez_brojki)) for i in ("uz", "bez"))
            for r in (uvod, f'{opis}"', nota):                                      # the description whole, not cut short
                self.assertIn(r, uz)
                self.assertNotIn(r, bez)
            self.assertIn(sve, bez)
            self.assertNotIn(sve, uz)

    def test_the_newest_token_of_a_wallet_is_the_newest_we_follow(self):
        """Nine of ten later launches are outside: the row's own "First to last" would contradict a plain "Newest"."""
        for g, naslov in (("en", "Newest we follow"), ("hr", "Najnovije praćeno")):
            self.assertIn(f"<th>{naslov}</th>", self.html["uz", g])
        top = [t for t in self.nacrtaj("uz", lambda: self.data["lt2"]["creators"]["top"]) if t.get("outside") and t["recent"]]
        self.assertTrue([t for t in top if t["recent"][0]["created_ts"] < t["last_ts"]])

    def test_the_older_note_keeps_only_what_still_holds(self):
        bez, uz = (self.nacrtaj(i, lambda: L.own_note("en", L._x(self.data))) for i in ("bez", "uz"))
        self.assertIn("read for a random part", bez)
        for r in ("Every new pump.fun graduation is still counted", "read for a random part", "On busy days"):
            self.assertNotIn(r, uz)
        self.assertIn("Between 15 Feb 2026 and 1 Mar 2026 the first 6 hours were not read minute by minute for every graduation on busy days", uz)
        with mock.patch.object(L, "own_since", lambda: OD - 3600):                  # the sample from the first day: there is no such time
            self.assertNotIn("too high", L.own_note("en", {"sample": {"periods": [{"since_ts": OD, "share": .1}]}}))
        for r in ("letsbonk and bags", "first 30 minutes", "price it opened at"):
            self.assertIn(r, uz)
        self.assertEqual(self.nacrtaj("bez", lambda: L.own_note("hr")), self.nacrtaj("bez", lambda: L.own_note("hr", L._x(self.data))))

    def test_back_to_every_one_the_page_tells_a_time_that_is_over(self):
        """A tenth for three days, a quarter for three more, then every one again, four days ago: each part with its day, nothing in the
        present tense, and the newest graduations are the newest again."""
        self.db["kraj"] = os.path.join(self.dir, "kraj.db")
        shutil.copy(self.db["uz"], self.db["kraj"])
        con = store.connect(self.db["kraj"])
        store.kv_set(con, "own:uzorak", json.dumps([[OD, .1], [OD + 3 * DAY, .25], [OD + 6 * DAY, 1.0]]))
        con.execute("DELETE FROM own_new WHERE created_ts >= ?", (OD + 6 * DAY,))
        con.commit()
        pratimo = sum(1 for r in lt2.fates(con) if r["launchpad"] == "pump.fun" and OD <= r["created_ts"] < OD + 6 * DAY)
        con.close()
        sve = pratimo + 240
        rec = {"en": ("From 1 Mar 2026 to 7 Mar 2026 we counted every new pump.fun graduation and followed the price of a random sample, about one in ten, "
                      "since 4 Mar 2026 about 25 of 100. The sample was chosen by the address, before anyone knew how the token would do, so the ones that "
                      "fell at once are in it too. For that time the percentages are those of the sample. Since 7 Mar 2026 we follow every new graduation "
                      "again.", "Outside that time the first 6 hours are not read minute by minute for every graduation on busy days",
                      "These are the shares of a random sample from 1 Mar 2026 to 7 Mar 2026, about one in ten, since 4 Mar 2026 about 25 of 100.",
                      "The price was followed for a random sample of them from 1 Mar 2026 to 7 Mar 2026", f"In that time {sve} counted, {pratimo} of them followed.",
                      "Newest graduations and their status now."),
               "hr": ("Od 1. 3. 2026. do 7. 3. 2026. brojili smo svako novo pump.fun bondanje, a cijenu pratili na slučajnom uzorku, otprilike svakom desetom, "
                      "od 4. 3. 2026. otprilike 25 od 100. Uzorak se birao po adresi, prije nego što itko zna kako će token proći, pa su u njemu i oni koji "
                      "su pali odmah. Postoci za to vrijeme vrijede za uzorak. Od 7. 3. 2026. opet pratimo svako novo bondanje.",
                      "Izvan tog vremena, kad je bondanja puno, prvih 6 sati ne čita se u minutama za svako",
                      "Od 1. 3. 2026. do 7. 3. 2026. udjeli su izmjereni na slučajnom uzorku, otprilike svakom desetom, od 4. 3. 2026. otprilike 25 od 100.",
                      "Od 1. 3. 2026. do 7. 3. 2026. cijenu smo pratili na slučajnom uzorku", f"U tom vremenu je izbrojeno {sve}, a praćeno {pratimo}.",
                      "Najnovija bondanja i njihovo stanje sada.")}
        for g, recenice in rec.items():
            t = self.tekst(self.nacrtaj("kraj", lambda: L.survival_page(g, SAD)))       # noqa: B023
            for r in recenice:
                self.assertEqual(t.count(r), 1, r)
        api = self.tekst(self.nacrtaj("kraj", L.api_page))
        self.assertIn("CoinGecko was asked only for a random sample of them from 1 Mar 2026 to 7 Mar 2026, about one in ten, since 4 Mar 2026 about 25 of 100; the "
                      "others were counted, at no call.", api)

    def test_the_words_for_the_time_and_the_part(self):
        dan = lambda ts, lang: f"d{ts}"                                             # noqa: E731
        a, b, c = {"since_ts": 1, "until_ts": 5, "share": .1}, {"since_ts": 5, "share": .25}, {"since_ts": 9, "share": .1}
        for uz, en, hr in (([a], "from d1 to d5", "od d1 do d5"), ([b], "since d5", "od d5"), ([a, b], "since d1", "od d1"),
                           ([a, c], "from d1 to d5 and since d9", "od d1 do d5 i od d9")):
            self.assertEqual((lt2.kada(uz, "en", dan), lt2.kada(uz, "hr", dan)), (en, hr))
        self.assertEqual((lt2.dio([a, b], "en", dan), lt2.dio([a, b], "hr", dan)),
                         ("about one in ten, since d5 about 25 of 100", "otprilike svakom desetom, od d5 otprilike 25 od 100"))
        self.assertEqual(lt2.dio([a, c], "en", dan), "about one in ten")

    def test_a_wallet_with_launches_outside_shows_how_many_are_followed(self):
        for g, rijec in (("en", "followed"), ("hr", "praćeno")):
            red = [r for r in self.html["uz", g].split("<tr>") if TL._wallet("samo-izvan") in r]
            self.assertEqual(len(red), 1)
            polja = [self.tekst(c).strip() for c in red[0].split("<td")[1:]]
            self.assertRegex(red[0], rf"3<small class=lt-b>(0 {rijec}|{rijec}: 0)</small>")
            self.assertEqual([p[-1] for p in polja[2:5]], ["–"] * 3)            # nothing is said of how they ended
            self.assertNotIn("lt-b>0 followed", self.html["bez", g])

    def test_the_usage_page_the_list_and_the_shipped_numbers_of_calls(self):
        bez, uz = (self.tekst(self.nacrtaj(i, L.api_page)) for i in ("bez", "uz"))
        rec = "CoinGecko is asked only for a random sample of them since 1 Mar 2026, about one in ten; the others are counted, at no call."
        self.assertNotIn(rec, bez)
        self.assertIn(rec, uz)
        self.assertIn("at most about 1,000 calls a day", bez)
        with dio(0.1), mock.patch.dict(os.environ, {"CG_TRACKER_DAY": "200"}):
            self.assertIn("at most about 200 calls a day", self.tekst(self.nacrtaj("uz", L.api_page)))
        with dio(1.0), mock.patch.dict(os.environ, {"CG_TRACKER_DAY": "200"}):
            self.assertIn("at most about 1,000 calls a day", self.tekst(self.nacrtaj("uz", L.api_page)))


class Popis(unittest.TestCase):
    """The public list of one day (sample.tsv) and the free sample of the data package: a day is told as it was followed, and once a tenth is
    followed the list goes on from day to day."""

    PRVI = SAD // DAY * DAY - 30 * DAY

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = os.path.join(self.dir, "s.db")
        self.con = store.connect(self.db)
        self.addCleanup(self.con.close)

    def dan(self, i, n):
        """n followed graduations of the i-th day."""
        t = self.PRVI + i * DAY
        self.con.executemany("INSERT INTO pools (pool, token, dex, launchpad, created_ts, first_seen_ts) VALUES (?,?,'pumpswap','pump.fun',?,?)",
                             [(f"D{i}_{j}", f"t{i}_{j}pump", t + j * DAY // n, t + j * DAY // n + 60) for j in range(n)])
        self.con.commit()

    def glava(self, i):
        from longtail import sample
        r = sample.export_list(self.con, time.strftime("%Y-%m-%d", time.gmtime(self.PRVI + i * DAY))).splitlines()[0]
        return re.search(r"tracker recorded( \(.*?\))? with created_ts", r).group(1)

    def test_each_day_as_it_was_followed(self):
        dvadeset = 14 * 3600 + 20 * 60
        for parts, dani in (
                ([], {5: None}),
                ([[self.PRVI + 5 * DAY + dvadeset, .1], [self.PRVI + 9 * DAY + 3600, 1.0]], {
                    4: None, 5: " (until 14:20 UTC all of that day's; then a random sample of that day's, about 10 of 100)",
                    6: " (a random sample of that day's, about 10 of 100)",
                    9: " (until 01:00 UTC a random sample of that day's, about 10 of 100; then all of that day's)", 10: None}),
                ([[self.PRVI + 5 * DAY, .1], [self.PRVI + 7 * DAY + dvadeset, .25]], {
                    5: " (a random sample of that day's, about 10 of 100)",
                    7: " (until 14:20 UTC a random sample of that day's, about 10 of 100; then a random sample of that day's, about 25 of 100)",
                    20: " (a random sample of that day's, about 25 of 100)"})):
            store.kv_set(self.con, "own:uzorak", json.dumps(parts))
            self.assertEqual({i: self.glava(i) for i in dani}, dani)

    def test_the_list_goes_on_from_day_to_day(self):
        """28 followed a day (December's pace): under the fifty rows a full day needs, over the smallest group."""
        for i in range(21):
            self.dan(i, 280 if i < 10 else 28)
        self.dan(21, 12)                                            # the collector was down for most of it: the day before it stands
        dan = lambda: re.search(r"recorded on (\S+) UTC", L.sample_text(self.db, now=SAD)).group(1)       # noqa: E731
        d = lambda i: time.strftime("%Y-%m-%d", time.gmtime(self.PRVI + i * DAY))       # noqa: E731
        self.assertEqual(dan(), d(9))                               # without the sample 28 rows are a day with a hole
        store.kv_set(self.con, "own:uzorak", json.dumps([[self.PRVI + 10 * DAY, .1]]))
        self.assertEqual(dan(), d(20))
        rows = [dict(r) for r in self.con.execute("SELECT pool, created_ts FROM pools")]
        live = {r["pool"]: True for r in rows}
        uz = functools.partial(lt2.uzorak, self.con)
        for f, i, kaze in ((lambda a, b: [], 9, False), (uz, 20, True)):            # the package's sample keeps to the day of the public list
            t, _e, day, _m = PG.sample_pick(rows, live, None, SAD, f)
            self.assertEqual(day, d(i))
            glava = PG.sample_text(t, [], day, None, {r["pool"]: [""] * len(PG.GRAD_COLS) for r in t}, f)[0].splitlines()[0]
            self.assertIn(f"the first 100 graduations by time {'in our random sample of' if kaze else 'of'} {day} (UTC)", glava)


class Provjera(TC.Base):
    """The token check: a graduation we count but do not follow is told so, and only the free address is asked for its price."""

    def setUp(self):
        super().setUp()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.con = store.connect(os.path.join(self.dir, "s.db"))
        self.addCleanup(self.con.close)
        lanac.ensure(self.con)
        os.environ.update(DATA_DIR=self.dir, COINGECKO_API_KEY="own-key", CG_DAILY_CALLS="3000")
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in ("DATA_DIR", "COINGECKO_API_KEY", "CG_DAILY_CALLS")])
        self.sad = TC.CREATED + 3 * 3600

    def zapis(self, stanje):
        store.kv_set(self.con, "own:uzorak", json.dumps([[TC.CREATED - DAY, 0.1]]))
        self.con.execute("INSERT INTO own_new VALUES (?,?,'s',?,?,85,?,0,0)", (TC.GRAD_POOL, TC.MINT, TC.CREATED, TC.CREATED + 40, stanje))
        self.con.commit()

    def pitaj(self, **mreza):
        net = TC.Net(ohlcv=TC.candles(n=3), accounts={TC.MINT: TC.mint_acc(), TC.GRAD_POOL: TC.POOL_ACC}, **mreza)
        return C.check(TC.MINT, con=self.con, now=self.sad, fetch=net), net

    def test_one_outside_is_told_so_and_read_for_free(self):
        self.zapis("izvan")
        r, net = self.pitaj()
        self.assertEqual((r["state"], r["outside"], r["in_sample"], r["pool"], r["launchpad"]), ("graduated", True, False, TC.GRAD_POOL, "pump.fun"))
        self.assertIsNotNone(r["fate"])                                             # the rule itself still answers
        self.assertEqual(len(net.cg()), 2)
        for q in net.cg():
            self.assertTrue(q["url"].startswith(G.PUBLIC), q["url"])
            self.assertNotIn("own-key", json.dumps(q["headers"]))
        st = H._cg_read()
        self.assertEqual((st["jobs"], st["free"]), ({}, {"provjera": 2}))
        en, hr = C.headline(r, "en"), C.headline(r, "hr")
        self.assertIn("outside the tracker's random sample", en)
        self.assertIn("nije u slučajnom uzorku trackera", hr)
        self.assertNotIn("not yet", en)
        self.assertNotIn("još nije", hr)

    def test_any_other_one_as_before(self):
        self.zapis("wait")
        r, net = self.pitaj()
        self.assertNotIn("outside", r)
        self.assertIn("not yet in the tracker's sample", C.headline(r, "en"))
        self.assertTrue(all(q["url"].startswith(G.PRO) for q in net.cg()))
        self.assertEqual(H._cg_read()["jobs"], {"provjera": 2})

    def test_without_an_answer_it_is_still_known_that_it_graduated(self):
        self.zapis("izvan")
        for greska in ({"cg_err": TC.http(500)}, {"pools": {"data": []}}):
            C.reset()
            r, _net = self.pitaj(**greska)
            self.assertEqual((r["state"], r["created_ts"], r["fate"]), ("graduated", TC.CREATED, None))
            self.assertRegex(C.headline(r, "en"), r"^Graduated from pump\.fun 3\.0 h ago, outside the tracker's random sample")

    def test_the_wallet_that_launched_it_and_its_buyers(self):
        h = {"n": 7, "outside": 5, "old_24h": 2, "died_24h": 1, "expected_died_24h": 1.6, "first_ts": TC.CREATED - 9 * DAY, "last_ts": TC.CREATED - DAY}
        r = {"state": "graduated", "in_sample": True, "creator": {"known": True, "src": "curve", "wallet": TC.WALLET, "hist": C._history(h, "P", TC.CREATED)}}
        en, hr = (" ".join(C.creator_lines(r, g)["facts"]) for g in ("en", "hr"))
        self.assertIn("7 earlier graduations we counted from this wallet. Outside our random sample, so we do not follow their price: 5.", en)
        self.assertIn("koja smo izbrojili: 7. Izvan našeg slučajnog uzorka, pa im cijenu ne pratimo: 5.", hr)
        self.assertIn("(all graduations of the same months: about 2 of 2)", en)
        r["sample"] = {"first_ts": 1, "random": [{"since_ts": OD, "share": .1}]}
        self.assertIn("(all followed graduations of the same months: about 2 of 2)", " ".join(C.creator_lines(r, "en")["facts"]))
        r["creator"]["hist"] = dict(r["creator"]["hist"], stands_out=True)
        self.assertIn("Ranija bondanja istog novčanika koja smo izbrojili: 7. Umrlo unutar jednog dana: 1 od 2 (sva praćena bondanja",
                      C._creator_reason(r, "hr"))
        self.assertNotIn("outside", C._history(dict(h, outside=0), "P", TC.CREATED))
        f = {"state": "ok", "buyers": [{"wallet": None, "after_s": 3, "prior": None}], "first_n": 10}
        for od, ima in ((None, False), (OD, True)):
            en, hr = (C.first10_lines({"state": "graduated", "first10": dict(f, **({"random": [{"since_ts": od, "share": .1}]} if od else {}))}, g)["lead"]
                      for g in ("en", "hr"))
            self.assertEqual(("only our random sample" in en, "samo naš slučajni uzorak" in hr), (ima, ima))

    def test_after_the_way_back_the_check_tells_a_time_that_is_over(self):
        r = {"state": "graduated", "launchpad": "pump.fun", "sample": {"first_ts": OD - 90 * DAY, "n": 9, "random": [{"since_ts": OD, "until_ts": OD + 6 * DAY, "share": .1}]}}
        self.assertEqual(C._sample(r, "en"), "pump.fun graduations tracked since 1 Dec 2025, a random sample from 1 Mar 2026 to 7 Mar 2026")
        self.assertEqual(C._sample(r, "hr"), "bondanja s launchpada pump.fun praćena od 1. 12. 2025., a od 1. 3. 2026. do 7. 3. 2026. slučajan uzorak")
        f = {"state": "ok", "buyers": [{"wallet": None, "after_s": 3, "prior": None}], "first_n": 10, "random": r["sample"]["random"]}
        en, hr = (C.first10_lines({"state": "graduated", "first10": f}, g)["lead"] for g in ("en", "hr"))
        self.assertIn("Of the graduations from 1 Mar 2026 to 7 Mar 2026 only our random sample is in these records", en)
        self.assertIn("Iz razdoblja od 1. 3. 2026. do 7. 3. 2026. u toj je povijesti samo naš slučajni uzorak", hr)

    def test_the_rugs_of_similar_tokens_are_those_of_the_followed_ones(self):
        g = {"bucket": "<$50k", "days": [], "rug": {"share": .7, "n": 10074}, "where": None}
        for uz, en, hr in ((None, "seen live", "viđenih uživo"), ([{"since_ts": OD, "share": .1}], "followed live", "praćenih uživo")):
            r = {"state": "graduated", "launchpad": "pump.fun", "similar_long": g, "sample": {"random": uz} if uz else {}}
            self.assertIn(f"(n = 10,074 {en}, first 6 hours measured)", C.similar_long_lines(r, "en")["rug"])
            self.assertIn(f"(n = 10.074 {hr}, s izmjerenih prvih 6 sati)", C.similar_long_lines(r, "hr")["rug"])

    def test_the_records_of_buyers_are_a_sample_only_once_a_week_of_it_counts(self):
        from longtail import hkanaliza as HK
        store.kv_set(self.con, "own:uzorak", json.dumps([[TC.CREATED, 0.1]]))
        for dana, ima in ((3, False), (8, True)):
            pool, ts = f"P{dana}", TC.CREATED + dana * DAY
            self.con.execute("INSERT INTO fb_read VALUES (?,'chain','ok',1,1,0,?)", (pool, ts))
            self.con.execute("INSERT INTO early_trades VALUES (?,?,?,?,'buy',NULL,1,1)", (pool, "tx" + pool, TC.WALLET, ts + 5))
            self.con.commit()
            res = {"pool": pool, "created_ts": ts}
            with mock.patch.object(HK, "fb_path", lambda *a: self.dir + "/nema.db"):
                C._first10(res, self.con)
            self.assertEqual((res["first10"]["state"], res["first10"].get("random")), ("ok", [{"since_ts": TC.CREATED, "share": .1}] if ima else None))


class StranicaCoina(unittest.TestCase):
    """The coin's page in the app and on the site: one sentence for a graduation we do not follow, nothing new for any other token."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir, True)
        cls.db = os.path.join(cls.dir, "s.db")
        con = store.connect(cls.db)
        vlastiti_kljuc(con)
        store.kv_set(con, "own:uzorak", json.dumps([[OD, 0.1]]))
        cls.van, cls.ceka = TL._wallet("coin-izvan"), TL._wallet("coin-ceka")
        for i, (tok, st) in enumerate(((cls.van, "izvan"), (cls.ceka, "wait"))):
            con.execute("INSERT INTO own_new VALUES (?,?,?,?,?,85,?,0,0)", (f"X{i}", tok, f"s{i}", OD + DAY, OD + DAY + 40, st))
        con.commit()
        con.close()

    def setUp(self):
        for p in (mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db}), mock.patch.object(L, "summary", lambda: (None, "empty"))):
            p.start()
            self.addCleanup(p.stop)
        TS._GRAD.clear()
        B._MEM.clear()

    def test_the_app_tile(self):
        t = Stranica.tekst(B.plocica(self.van, now=SAD))
        self.assertIn("Bondao na pump.fun 2. 3. 2026. Bondanje smo izbrojili, ali nismo mjerili što je bilo poslije: to smo mjerili na slučajnom "
                      "uzorku, otprilike svakom desetom.", t)
        self.assertIn("Bonded on pump.fun on 2 Mar 2026. We counted it but did not measure what happened after: we measured that on a random "
                      "sample, about one in ten.", t)
        self.assertEqual(B.napomena(B.plocica(self.van, now=SAD)), "")             # "we only measured what came after bonding" would be false
        self.assertIn("Mjerili smo samo", B.napomena())
        for m in (self.ceka, TL._wallet("nepoznat")):
            self.assertEqual(B.plocica(m, now=SAD), "")

    def test_neither_speaks_of_the_price_or_of_another_time(self):
        """The app's page can show the price of the same coin above the tile. A later change of the part, or its end, is not this token's."""
        con = store.connect(self.db)
        self.addCleanup(lambda: (store.kv_set(con, "own:uzorak", json.dumps([[OD, 0.1]])), con.close()))
        for parts in ([[OD, .1]], [[OD, .1], [OD + 3 * DAY, .25]], [[OD, .1], [OD + 3 * DAY, 1.0]]):
            store.kv_set(con, "own:uzorak", json.dumps(parts))
            TS._GRAD.clear()
            B._MEM.clear()
            for t in (B.plocica(self.van, now=SAD), TS.graduation_html(self.van, "hr") + TS.graduation_html(self.van, "en")):
                t = Stranica.tekst(t)
                self.assertRegex(t, r"to smo mjerili na slučajnom uzorku, otprilike svakom desetom\..*we measured that on a random sample, about one in ten\.")
                self.assertNotRegex(t, r"(?i)cijen|price|ne pratimo|do not follow")

    def test_the_public_card(self):
        en, hr = (Stranica.tekst(TS.graduation_html(self.van, g)) for g in ("en", "hr"))
        self.assertIn("We counted it but did not measure what happened after: we measured that on a random sample, about one in ten.", en)
        self.assertIn("Bondao na pump.fun 2. 3. 2026. Bondanje smo izbrojili", hr)
        for m in (self.ceka, TL._wallet("nepoznat")):
            self.assertEqual((TS.graduation_html(m, "en"), TS._grad_row(m)), ("", None))


class Tjedno(TP.Base):
    """The owner's weekly text about a week of which a random part was followed (the draft for X: tests/test_objave_offline.py)."""

    def setUp(self):
        super().setUp()
        lanac.ensure(self.s)
        self.week(n_alive=8, n_dead=22)                     # 30 followed ones, about one in five hours

    def izvan(self, od=TP.S1, sati=168):
        self.s.executemany("INSERT INTO own_new VALUES (?,?,'s',?,?,85,'izvan',0,0)",
                           [(f"V{i}", f"v{i}pump", od + i * 1800 + 5, od + i * 1800 + 60) for i in range(2 * sati)])

    def blok(self):
        con = self.sro()
        self.addCleanup(con.close)
        g, rows = P.grad(con, TP.S1, TP.E1, TP.NOW)
        r, _tok = P.rug(con, rows, TP.NOW)
        return {"start": TP.S1, "end": TP.E1, "blocks": {"grad": g, "rug": r, "prev": {}, "kol": {}}}

    def test_an_hour_without_a_followed_one_is_no_hole(self):
        """One in ten of 450 a day: every seventh hour has none. Without this the text would say that our collection was down."""
        self.assertTrue(self.blok()["blocks"]["grad"]["down"])
        self.izvan()
        g = self.blok()["blocks"]["grad"]
        self.assertEqual((g["gap_h"], g["down"], g["n"], g["all"], g["why"]), (0, False, 30, 30 + 336, []))

    def test_a_real_hole_is_still_one(self):
        self.izvan(sati=120)
        self.assertGreater(self.blok()["blocks"]["grad"]["gap_h"], 30)

    def test_the_text_counts_all_and_names_the_sample(self):
        self.crash("w009")
        self.izvan()
        d = self.blok()
        en, hr = P.text(d, "en"), P.text(d, "hr")
        self.assertIn("Between 14 Dec 2026 and 20 Dec 2026, 366 pump.fun tokens graduated", en)
        self.assertIn("follow the price of a random sample, 30 tokens.", en)
        self.assertIn("Od 14.12.2026. do 20.12.2026. bondalo je 366 pump.fun tokena. Brojimo ih sve, a cijenu pratimo na slučajnom uzorku: 30 tokena.", hr)
        self.assertIn("Worst rug of the week among the tokens we followed", en)
        self.assertIn("Najgori rug tjedna među tokenima koje smo pratili", hr)
        for t in (en, hr):
            self.assertNotRegex(t, r"misses many|propusti mnogo|was down|nije radilo|Worst rug of the week\n|Najgori rug tjedna\n")
        self.assertEqual(sorted(re.findall(r"\{(\w+)\}", P.T["en"]["grad_uz"])), sorted(re.findall(r"\{(\w+)\}", P.T["hr"]["grad_uz"])))


    def test_the_week_of_the_change_is_neither_all_nor_a_sample(self):
        """On Friday afternoon the tracker went over to a tenth: most of the week's tokens are every graduation from before."""
        petak = TP.S1 + 4 * DAY + 14 * 3600 + 1200
        for parts, od, do, en, hr in (([[petak, .1]], petak, TP.E1, "from 18 Dec 2026 to 20 Dec 2026", "od 18.12.2026. do 20.12.2026."),
                                      ([[TP.S0, .1], [petak, 1.0]], TP.S1, petak, "from 14 Dec 2026 to 18 Dec 2026", "od 14.12.2026. do 18.12.2026.")):
            store.kv_set(self.s, "own:uzorak", json.dumps(parts))
            self.s.execute("DELETE FROM own_new")
            self.izvan(od, 24)
            d = self.blok()
            g = d["blocks"]["grad"]
            self.assertEqual((g["part"], g["n"], g["all"]), ([od, do], 30, 78))
            t = {i: P.text(d, i) for i in ("en", "hr")}
            self.assertIn(f"We count all of them. We follow the price of every one, but {en} only of a random sample: 30 tokens in all.", t["en"])
            self.assertIn(f"Brojimo ih sve. Cijenu pratimo za svaki, a {hr} samo za slučajan uzorak: ukupno 30 tokena.", t["hr"])
            self.assertNotRegex(t["en"] + t["hr"], "follow the price of a random sample|cijenu pratimo na slučajnom uzorku|misses many|propusti mnogo")
        store.kv_set(self.s, "own:uzorak", json.dumps([[TP.S0, .1]]))               # a sample from before the week to after it: all of it
        self.assertNotIn("part", self.blok()["blocks"]["grad"])

    def test_the_seven_day_line_knows_such_a_week_too(self):
        self.week(start=TP.S0, tag="p", hours=175)
        for parts, ima in (([[TP.S0 + 3 * DAY, .1]], True), ([[TP.S0, .1]], False), ([[TP.S1, .1]], False), ([], False)):
            store.kv_set(self.s, "own:uzorak", json.dumps(parts))
            con = self.sro()
            p = P.prev(con, TP.S1, TP.NOW)
            con.close()
            self.assertEqual((p["ok"], "part" in p), (True, ima), parts)


class PrviKupci(TU.World):
    """The record of a token's first buyers on its page, and of one wallet: earlier tokens "in our data" are a sample from some day on."""

    def pisi(self):
        """A writer on the world's tracker database, which its tests share: what it adds is taken out again."""
        lw = store.connect(self.p["lt"])
        lanac.ensure(lw)

        def natrag():
            lw.execute("DELETE FROM creators WHERE token IN (SELECT token FROM own_new)")
            lw.execute("DROP TABLE own_new")
            lw.execute("DELETE FROM kv WHERE key='own:uzorak'")
            lw.commit()
            lw.close()
        self.addCleanup(natrag)
        return lw

    def test_the_page_says_from_when_the_record_holds_a_sample(self):
        lcon, fcon, pcon = self.cons()
        lw = self.pisi()
        prije = izracun.za_mint(TU.MINT, lcon, fcon, pcon, {}, now=TU.NOW)["javno"]
        for od, ima in ((TU.G - 20 * DAY, True), (TU.G - 3 * DAY, False)):          # the first weeks of its tokens are over, or not yet
            store.kv_set(lw, "own:uzorak", json.dumps([[od, .1]]))
            j = izracun.za_mint(TU.MINT, lcon, fcon, pcon, {}, now=TU.NOW)["javno"]
            self.assertEqual(j["fb"].pop("uz", None), [{"since_ts": od, "share": .1}] if ima else None)
            self.assertEqual(j, prije)
        self.assertNotIn("uz", prije["fb"])
        for g, rec in (("en", "Of the tokens that graduated since 20 Nov 2026 only a random sample is in this record."),
                       ("hr", "Od tokena koji su bondali od 20. 11. 2026. u toj je povijesti samo slučajan uzorak.")):
            bez, uz = PU.kupci_recenice(prije["fb"], g), PU.kupci_recenice(dict(prije["fb"], uz=[{"since_ts": TU.G - 20 * DAY, "share": .1}]), g)
            self.assertEqual((uz[0], uz[1]), (bez[0], bez[1] + " " + rec))
        store.kv_set(lw, "own:uzorak", json.dumps([[TU.G - 20 * DAY, .1], [TU.G - 9 * DAY, 1.0]]))       # over since: said with its end
        fb = izracun.za_mint(TU.MINT, lcon, fcon, pcon, {}, now=TU.NOW)["javno"]["fb"]
        self.assertTrue(PU.kupci_recenice(fb, "en")[1].endswith("graduated from 20 Nov 2026 to 1 Dec 2026 only a random sample is in this record."))
        self.assertTrue(PU.kupci_recenice(fb, "hr")[1].endswith("su bondali od 20. 11. 2026. do 1. 12. 2026. u toj je povijesti samo slučajan uzorak."))

    def test_the_launches_outside_are_named_beside_the_count(self):
        """"How this token started" counts all launches of the wallet. The ones outside the sample are never read, so they are neither
        missing ("read in full") nor "graduations we tracked"."""
        lcon, fcon, pcon = self.cons()
        lw = self.pisi()
        cr = lambda: izracun.za_mint(TU.MINT, lcon, fcon, pcon, {}, now=TU.NOW)["javno"]["cr"]       # noqa: E731
        prije = cr()
        self.assertEqual((prije["n"], prije["citano"], "izvan" in prije), (3, 3, False))
        store.kv_set(lw, "own:uzorak", json.dumps([[TU.G - 9 * DAY, .1]]))
        for i, ts in enumerate((TU.G - 8 * DAY, TU.G - 2 * DAY, TU.G + DAY)):       # the last one graduated after this token: not counted
            tok = TU.addr(f"izvan{i}")
            lw.execute("INSERT INTO own_new VALUES (?,?,'s',?,?,85,'izvan',0,0)", (f"I{i}", tok, ts, ts + 40))
            lw.execute("INSERT INTO creators VALUES (?,'curve',?,0,?)", (tok, TU.CREATOR, ts + 600))
        lw.commit()
        x = cr()
        self.assertEqual((x["n"], x["izvan"], x["citano"]), (5, 2, 3))
        self.assertEqual({k: v for k, v in x.items() if k not in ("n", "izvan", "last_ts")}, {k: v for k, v in prije.items() if k not in ("n", "last_ts")})
        for g, prvo, van, dijelom, nota, stara in (
                ("en", "in our data: 5 (", "Outside our random sample, so we do not follow their price: 2.", "Read in full: 2 of 3.",
                 "We count only graduations we found (since 20 March 2025), and we did not see every one.", "graduations we tracked"),
                ("hr", "u našim podacima: 5 (", "Izvan našeg slučajnog uzorka, pa im cijenu ne pratimo: 2.", "Potpuno očitano: 2 od 3.",
                 "Brojimo samo bondanja koja smo našli (od 20. ožujka 2025.), a nismo vidjeli svako.", "koja smo pratili")):
            r, n = PU.kreator_recenice(x, g)
            self.assertIn(prvo, r[0])
            self.assertEqual(r[1], van)
            self.assertNotRegex(" ".join(r), "Read in full|Potpuno očitano")
            self.assertIn(nota, n)
            self.assertNotIn(stara, n)
            self.assertIn(dijelom, PU.kreator_recenice(dict(x, citano=2), g)[0])            # one of the followed ones is really missing
            self.assertIn(stara, PU.kreator_recenice(prije, g)[1])
            self.assertNotIn(van.split(",")[0], " ".join(PU.kreator_recenice(prije, g)[0]))

    def test_the_row_of_a_wallet_says_it_too(self):
        r = {"n": 12, "x2": 2, "dead": 9, "d1": OD, "d2": OD + 9 * DAY, "base_n": 900, "base_x2": 90, "base_dead": 800}
        for uz, ima in ((None, False), ([{"since_ts": OD, "share": .1}], True)):
            with mock.patch.object(izracun, "novcanik", lambda w: dict(r, **({"uz": uz} if uz else {}))):       # noqa: B023
                t = str(PU.novcanik_redak("w")[0]["reason"])
            self.assertEqual(("samo slučajan uzorak" in t, "only a random sample" in t), (ima, ima))


class Drugdje(unittest.TestCase):
    """The macro page, the data package, the link to an example; and who reads any of this at all."""

    def test_the_macro_page(self):
        m = [{"key": "2027-01", "cp": {"24": .18}, "ripe": {"24": True}, "complete": True}]
        od = 1800000000
        for g, bez, uz, nota in (("en", "of the tokens that left the curve in January, 18%", "of the tokens we followed after they left the curve in January, 18%",
                                  "A random sample of them since Jan 15."),
                                 ("hr", "od tokena koji su u siječnju izašli s krivulje, nakon 24 sata živo je 18 %",
                                  "od tokena koje smo pratili nakon izlaska s krivulje u siječnju, nakon 24 sata živo je 18 %", "Slučajan uzorak od 15.1.")):
            for blk, rec, ima in (({"months": m}, bez, False), ({"months": m, "sample": {"periods": [{"since_ts": od, "share": .1}]}}, uz, True)):
                sv = MS.survival({"lt2": blk})
                self.assertIn(rec, MS.surv_text(sv, g, od))
                self.assertEqual(nota in json.dumps(MS.now_tabs(g, {}, {}, None, sv), ensure_ascii=False), ima)

    def test_the_data_package(self):
        c = {"tracked_since": "2026-12-02"}
        r = dict(c, random=[{"since_ts": 1800000000, "share": .1}])
        for g in ("en", "hr"):
            self.assertTrue(PS.lower_text(r, g).startswith(PS.lower_text(c, g)))
        self.assertEqual(PS.lower_text(r, "en"), PG.lower_bound(r))
        self.assertIn(" Of the graduations since 2027-01-15 the file holds a random sample, about one in ten, chosen by the address", PG.lower_bound(r))
        self.assertIn(" Za razdoblje od 15. 1. 2027. datoteka počiva na slučajnom uzorku novih bondanja, otprilike svakom desetom", PS.lower_text(r, "hr"))

    def test_the_link_to_the_latest_one(self):
        from ui import ltcheck
        pool = TL._wallet("zadnje")
        for blk, en, hr in (({}, "Try the latest graduation →", "Probaj zadnje bondanje →"),
                            ({"sample": {"periods": [{"since_ts": 1, "share": .1}]}}, "Try the latest graduation we follow →", "Probaj zadnje bondanje koje pratimo →"),
                            ({"sample": {"periods": [{"since_ts": 1, "until_ts": 9, "share": .1}]}}, "Try the latest graduation →", "Probaj zadnje bondanje →")):
            with mock.patch.object(L, "summary", lambda: ({"latest": [{"pool": pool}], "lt2": blk}, "ok")):        # noqa: B023
                self.assertIn(en, ltcheck._form("en"))
                self.assertIn(hr, ltcheck._form("hr"))
        with mock.patch.object(L, "summary", lambda: (None, "computing")):
            self.assertNotIn("latest graduation", ltcheck._form("en"))

    def test_nothing_that_trades_scores_or_notifies_knows_of_it(self):
        """The demo, the researcher, the shadow book, the copying, the scores and the notices read no word of the sample; the tracker, its own
        pages and the budget do."""
        rx = re.compile(r"own:uzorak|\bown_new\b|\b(kljuc|lt2|bondanjeui)\.(uzorak|kada|dio|_outside|izvan\w*)\b")
        self.assertEqual({p for p, t in izvor().items() if rx.search(t)},
                         {"event_calendar/http.py", "paket/gradnja.py", "prijekupnje/izracun.py", "report/pregled.py", "ui/bondanjeui.py",
                          "ui/longtailpub.py", "ui/makrosit.py", "ui/provjeraui.py", "ui/tokenstranica.py"}
                         | {f"longtail/{x}.py" for x in ("check", "creators", "lanac", "lt2", "sample", "vlastiti")})


if __name__ == "__main__":
    unittest.main()
