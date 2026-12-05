"""5.12. (vlasnik: "dodaj makro podatke u knjigu sjene"), makrosit/oznake.py, offline with a fixture makro_sit.db:

  - point-in-time: a value stored after the entry's hour is never used; a stale source is "nepoznato"; series inside a
    snapshot are cut at the entry; buckets are ranked against history known then
  - no makro_sit.db: no label, nothing fails; a read of the book by a macro factor says "nepoznato"
  - migration: an older side table without some factor columns gets them (ALTER guarded); old rows untouched
  - backfill: only rows since the history starts, demo rows of veliki_trades only (never the real account)
  - the check: 20 token-days on the earlier AND the later days, the same side of zero in both
  - isolation: nothing that decides trading reads the labels (the model's facts, gates, executor)

    python3 -m unittest tests.test_makro_oznake_offline
"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C  # noqa: E402
from makrosit import oznake  # noqa: E402

H, D = 3600, 86400
PAT = re.compile(r"makrosit import oznake|makrosit\.oznake|from makrosit import .*\boznake\b|makro_oznaka|_oz\.")
T0 = 1_764_900_000 // H * H           # an hour start (early December 2025; any fixed hour works)


def hist(n, base, step, end):
    """n points one settlement (8 h) apart, ending at `end`, values base, base+step, ..."""
    return [(end - (n - 1 - i) * 8 * H, base + i * step) for i in range(n)]


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "makro_sit.db")
        oznake.reset()
        self.addCleanup(oznake.reset)

    def store(self, src, ts, data):
        con = C.connect(self.db)
        C._store(con, src, ts, data)
        con.commit()
        con.close()
        oznake.reset()

    def snap(self, ts):
        return oznake.snapshot(ts, self.db)


class PointInTime(Fixture):
    def test_a_value_after_the_entry_is_never_used(self):
        self.store("okx", T0 - 1800, {"funding": {"BTC": 0.0001, "SOL": 0.0002}})
        self.store("okx", T0 + 600, {"funding": {"BTC": 0.0009, "SOL": 0.0009}})     # same hour, after its start
        self.store("okx", T0 + 2 * H, {"funding": {"BTC": -0.0005, "SOL": -0.0005}})  # after the entry
        s = self.snap(T0 + 1200)                       # entry at T0 + 20 min: asof = T0
        self.assertEqual(s["asof"], T0)
        self.assertAlmostEqual(s["raw"]["m_fund"], 0.0001)
        self.assertNotEqual(s["m_fund"], "negativno")

    def test_only_a_later_row_means_unknown(self):
        self.store("okx", T0 + 5 * 60, {"funding": {"BTC": 0.0003}})
        s = self.snap(T0 + 30)
        self.assertIsNone(s["raw"].get("m_fund"))
        self.assertEqual(s["m_fund"], "nepoznato")

    def test_stale_beyond_twice_the_refresh_is_missing(self):
        self.store("okx", T0 - 2 * H - 60, {"funding": {"BTC": 0.0003}})      # hourly source, older than 2 h
        self.store("deribit", T0 - 2 * D - 60, {"dvol": [(T0 - 3 * D, 50.0)], "putcall": 0.7})
        self.store("fred", T0 - D, {"DTWEXBGS": [(T0 - (8 - i) * D, 120 + i) for i in range(8)]})
        s = self.snap(T0)
        self.assertEqual((s["m_fund"], s["m_dvol"], s["m_pc"]), ("nepoznato",) * 3)
        self.assertEqual(s["m_usd"], "raste")                                  # 1 day old daily data is fresh

    def test_buckets_rank_against_history_known_then(self):
        # 30 settlements known at the entry, all far below today's funding: visoko
        self.store("okx_fhist", T0 - H, {"BTC": hist(30, 0.00001, 0.000001, T0 - H), "SOL": []})
        self.store("okx", T0 - 600, {"funding": {"BTC": 0.0002}})
        self.assertEqual(self.snap(T0 + 60)["m_fund"], "visoko")
        # a later history (after the entry) with much higher values changes nothing for this entry
        self.store("okx_fhist", T0 + 3 * H, {"BTC": hist(30, 0.001, 0.0, T0 + 3 * H), "SOL": []})
        self.assertEqual(self.snap(T0 + 60)["m_fund"], "visoko")
        # but an entry after it is ranked against it: the same funding is now low
        self.store("okx", T0 + 4 * H - 600, {"funding": {"BTC": 0.0002}})
        self.assertEqual(self.snap(T0 + 4 * H + 60)["m_fund"], "nisko")
        # too little history: unknown, not a guess
        self.store("okx_fhist", T0 + 10 * H, {"BTC": hist(5, 0.00001, 0.0, T0 + 10 * H)})
        self.store("okx", T0 + 11 * H - 600, {"funding": {"BTC": 0.0002}})
        self.assertEqual(self.snap(T0 + 11 * H)["m_fund"], "nepoznato")

    def test_series_points_after_the_entry_are_cut(self):
        # a snapshot stored before the entry whose series (wrongly or not) holds a later point: never read
        pts = [(T0 - (20 - i) * D, 50.0 + i) for i in range(20)] + [(T0 + 5 * H, 10.0)]
        self.store("deribit", T0 - H, {"dvol": pts, "putcall": 1.2})
        s = self.snap(T0)
        self.assertAlmostEqual(s["raw"]["dvol"], 69.0)
        self.assertEqual((s["m_dvol"], s["m_pc"]), ("visoko", "puts"))

    def test_other_factors(self):
        oi = [(T0 - (12 - i) * D, 1e9 * (1 + 0.001 * i)) for i in range(11)] + [(T0 - 2 * D, 1.2e9),
                                                                                (T0 - D // 2, 0.5e9)]   # partial day
        self.store("okx", T0 - 600, {"funding": {"BTC": 0.0001}, "oi": {"BTC": oi}, "ls": []})
        self.store("coinbase", T0 - 600, {"premium": -0.0004})
        self.store("stable", T0 - 3 * H, {"total": [(T0 - (9 - i) * D, 100.0 + i) for i in range(9)],
                                          "solana": [(T0 - (9 - i) * D, 10.0 - 0.1 * i) for i in range(9)]})
        self.store("fred", T0 - 3 * H, {"DGS10": [(T0 - (9 - i) * D, 4.0 - 0.01 * i) for i in range(9)],
                                        "SP500": [(T0 - (9 - i) * D, 6000.0) for i in range(9)],
                                        "DFF": [(T0 - D, 3.9)]})
        hl = {m: {"funding_h": 0.0001} for m in C.MEMES[:4]}
        hl["BTC"] = {"funding_h": 0.00001}
        self.store("hyperliquid", T0 - 600, hl)
        self.store("cg_global", T0 - 7 * D - H, {"btc_dom": 58.0})
        self.store("cg_global", T0 - H, {"btc_dom": 57.0})
        con = C.connect(self.db)
        con.execute("INSERT INTO kv VALUES ('liq_since:BTC-USDT', ?)", (str(T0 - 30 * H),))
        con.executemany("INSERT INTO liq_h VALUES (?,?,?,?,?)", [(T0 - 3 * H, "BTC-USDT", 9e6, 1e6, 10),
                                                                (T0, "BTC-USDT", 0, 50e6, 3)])   # T0's hour: not ended
        con.commit()
        con.close()
        s = self.snap(T0 + 100)
        self.assertEqual(s["m_oi"], "raste")           # the last COMPLETED day (+20 %), not the partial one
        self.assertEqual(s["m_cbp"], "minus")
        self.assertEqual((s["m_stable"], s["m_stable_sol"]), ("raste", "pada"))
        self.assertEqual((s["m_10y"], s["m_spx"], s["m_usd"]), ("pada", "ravno", "nepoznato"))
        self.assertEqual(s["m_meme"], "vruce")
        self.assertEqual(s["m_liq"], "longovi")
        self.assertEqual(s["m_dom"], "pada")
        self.assertEqual(s["raw"]["dff"], 3.9)
        self.assertEqual(s["m_fund"], "nepoznato")     # no funding history stored: never ranked against nothing


class Storage(Fixture):
    def league(self):
        p = os.path.join(self.tmp.name, "league.db")
        con = sqlite3.connect(p)
        from veliki import sjena
        con.executescript(sjena.SCHEMA)
        con.execute("CREATE TABLE IF NOT EXISTS veliki_trades (id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, "
                    "token TEXT, opened_ts INTEGER, status TEXT)")
        return con

    def test_no_database_no_label_nothing_breaks(self):
        lg = self.league()
        self.assertIsNone(oznake.snapshot(T0, os.path.join(self.tmp.name, "nema.db")))
        self.assertEqual(oznake.attach(lg, "veliki_sjena", [1, 2], T0, os.path.join(self.tmp.name, "nema.db")), 0)
        self.assertEqual(oznake.backfill(lg, os.path.join(self.tmp.name, "nema.db")), {})
        from veliki import sjena
        lg.execute("INSERT INTO veliki_sjena (token, opened_ts, profil, status, closed_ts, ret, rt) VALUES "
                   "('A', ?, 'skalp', 'closed', ?, 0.01, 0.03)", (T0, T0 + 60))
        rows = sjena.table(lg, T0 + 120, by="m_fund")
        self.assertEqual([r["group"] for r in rows], ["nepoznato"])
        with mock.patch.object(C, "DB", os.path.join(self.tmp.name, "nema.db")):
            self.assertEqual(oznake.attach(lg, "veliki_sjena", [1], T0), 0)

    def test_attach_and_migration_of_an_older_side_table(self):
        lg = self.league()
        lg.execute("INSERT INTO veliki_sjena (token, opened_ts, profil, status) VALUES ('OLD', ?, 'skalp', 'open')",
                   (T0 - 10 * D,))
        lg.execute(f"CREATE TABLE {oznake.TABLE} (tbl TEXT NOT NULL, rid INTEGER NOT NULL, ts INTEGER, asof INTEGER, "
                   "raw TEXT, m_fund TEXT, PRIMARY KEY (tbl, rid))")   # an older version: one factor only
        lg.execute(f"INSERT INTO {oznake.TABLE} (tbl, rid, ts, m_fund) VALUES ('veliki_sjena', 999, 1, 'visoko')")
        lg.commit()
        self.store("okx", T0 - 600, {"funding": {"BTC": 0.0001}})
        self.assertEqual(oznake.attach(lg, "veliki_sjena", [5, 6], T0 + 60, self.db), 2)
        cols = {r[1] for r in lg.execute(f"PRAGMA table_info({oznake.TABLE})")}
        self.assertTrue(set(oznake.FACTORS) <= cols)
        self.assertEqual(lg.execute(f"SELECT m_fund, m_dvol FROM {oznake.TABLE} WHERE rid=999").fetchone(),
                         ("visoko", None))                               # the old row is untouched
        r = lg.execute(f"SELECT asof, raw, m_fund, m_dvol FROM {oznake.TABLE} WHERE rid=5").fetchone()
        self.assertEqual((r[0], r[2], r[3]), (T0, "nepoznato", "nepoznato"))
        self.assertAlmostEqual(json.loads(r[1])["m_fund"], 0.0001)
        self.assertEqual(lg.execute("SELECT token FROM veliki_sjena").fetchone()[0], "OLD")
        oznake.ensure(lg)                                                # idempotent
        self.assertEqual(oznake.attach(lg, "nema_tablice", [1], T0, self.db), 0)

    def test_backfill_since_the_history_starts_demo_rows_only(self):
        from trade import settings
        lg = self.league()
        self.store("okx", T0 - 600, {"funding": {"BTC": 0.0001}})
        for ts in (T0 - 5 * D, T0 + 60, T0 + H + 60):
            lg.execute("INSERT INTO veliki_sjena (token, opened_ts, profil, status) VALUES ('A', ?, 'skalp', 'open')",
                       (ts,))
        lg.execute("INSERT INTO veliki_trades (user, token, opened_ts, status) VALUES ('demo-x', 'A', ?, 'open')",
                   (T0 + 60,))
        lg.execute("INSERT INTO veliki_trades (user, token, opened_ts, status) VALUES (?, 'A', ?, 'open')",
                   (settings.LEAGUE_USER, T0 + 60))
        lg.commit()
        got = oznake.backfill(lg, self.db)
        self.assertEqual(got["veliki_sjena"], 2)                         # the row before the history: no label
        self.assertEqual(got["veliki_trades"], 1)                        # the real account's row: never
        rows = dict(lg.execute(f"SELECT rid, asof FROM {oznake.TABLE} WHERE tbl='veliki_sjena'").fetchall())
        self.assertEqual(rows, {2: T0, 3: T0 + H})
        self.assertEqual(oznake.backfill(lg, self.db)["veliki_sjena"], 0)   # idempotent


class BookIntegration(Storage):
    def test_results_clipped_like_the_learner_and_the_book_by_factor(self):
        lg = self.league()
        self.store("okx", T0 - 600, {"funding": {"BTC": -0.0001}})
        self.store("okx", T0 + D - 600, {"funding": {"BTC": -0.0001}})
        n = 0
        for d in range(2):
            for i in range(20):
                ts = T0 + d * D + 60
                cur = lg.execute("INSERT INTO veliki_sjena (token, opened_ts, profil, status, closed_ts, ret, rt) VALUES "
                                 "(?, ?, 'skalp', 'closed', ?, 50.0, 0.03)", (f"T{i}", ts, ts + 600))
                oznake.attach(lg, "veliki_sjena", [cur.lastrowid], ts, self.db)
                n += 1
        lg.commit()
        res = oznake.cells(lg, T0 + 3 * D)
        c = [x for x in res["cells"] if x["factor"] == "m_fund"][0]
        self.assertEqual(c["bucket"], "negativno")
        self.assertLessEqual(c["kasnije"]["ev"], 0.03 + 1e-9)            # +5000 % cannot be a skalp's result
        from veliki import sjena
        rows = sjena.table(lg, T0 + 3 * D, days=7, by="m_fund")
        self.assertEqual([(r["group"], r["clusters"]) for r in rows], [("negativno", 40)])
        b = oznake.mcp_block(lg, T0 + 3 * D, 30, "m_fund")
        self.assertEqual(b["coverage"]["labelled"], 40)
        self.assertEqual(b["per_factor"]["m_fund"]["valid"], 1)
        self.assertEqual(len(b["cells"]), 1)
        lines = oznake.report_lines(lg, T0 + 3 * D)
        self.assertEqual(len(lines), 1)
        self.assertIn("funding BTC negativno × skalp", lines[0])


def rows_for(days, n_tokens, ret_of, bucket="visoko", profil="skalp"):
    out = []
    for d in range(days):
        for i in range(n_tokens):
            out.append({"token": f"T{i}", "opened_ts": (100 + d) * D + 60, "profil": profil, "ret": ret_of(d, i),
                        "m_fund": bucket, **{f: None for f in oznake.FACTORS if f != "m_fund"}})
    return out


class Check(unittest.TestCase):
    def cell(self, rows):
        c = [x for x in oznake.check(rows)["cells"] if x["factor"] == "m_fund"]
        self.assertEqual(len(c), 1)
        return c[0]

    def test_twenty_token_days_on_both_halves(self):
        # 2 days x 19 tokens: 19 token-days per half -> premalo, however good
        self.assertEqual(self.cell(rows_for(2, 19, lambda d, i: 0.05 + 0.001 * i))["status"], "premalo")
        c = self.cell(rows_for(2, 20, lambda d, i: 0.05 + 0.001 * i))
        self.assertEqual((c["status"], c["valid"]), ("potvrdeno_plus", True))
        self.assertEqual((c["ranije"]["clusters"], c["kasnije"]["clusters"]), (20, 20))
        # plus on the earlier days, minus on the later ones: not confirmed
        c = self.cell(rows_for(2, 20, lambda d, i: (0.05 if d == 0 else -0.05) + 0.001 * i))
        self.assertEqual(c["status"], "nije_potvrdeno")
        c = self.cell(rows_for(4, 10, lambda d, i: -0.04 - 0.001 * i))
        self.assertEqual(c["status"], "potvrdeno_minus")
        # an unknown bucket is never a cell
        self.assertEqual(oznake.check(rows_for(2, 20, lambda d, i: 0.05, bucket="nepoznato"))["cells"], [])

import tests.test_sjena_offline as _ts  # noqa: E402  (the module: its tests are not collected here)


class LiveLabels(_ts.LiveBook):
    """A live pass: the book's five rows and the rule's DEMO entry get the label of the entry's hour."""

    def setUp(self):
        super().setUp()
        oznake.reset()
        self.addCleanup(oznake.reset)
        self.mdb2 = os.path.join(self.tmp.name, "makro_sit.db")
        con = C.connect(self.mdb2)
        C._store(con, "okx", int(self.now) // H * H - 600, {"funding": {"BTC": -0.0002}})
        C._store(con, "okx", int(self.now) // H * H + 1, {"funding": {"BTC": 0.0009}})   # after the hour's start
        con.commit()
        con.close()
        p = mock.patch.object(C, "DB", self.mdb2)
        p.start()
        self.addCleanup(p.stop)

    def test_book_and_demo_entry_labelled_point_in_time(self):
        out = self.tick(px=0.95e-4)
        lab = self.lg.execute(f"SELECT tbl, COUNT(*), MIN(m_fund), MAX(asof) FROM {oznake.TABLE} GROUP BY tbl").fetchall()
        got = {r[0]: r[1:] for r in lab}
        self.assertEqual(got["veliki_sjena"], (5, "negativno", int(self.now) // H * H), out)
        self.assertEqual(got["veliki_trades"][:2], (1, "negativno"))
        self.assertEqual([r[0] for r in self.lg.execute("SELECT user FROM veliki_trades")], [_ts.PU])

    def test_without_makro_sit_db_the_pass_is_unchanged(self):
        with mock.patch.object(C, "DB", os.path.join(self.tmp.name, "nema.db")):
            self.tick(px=0.95e-4)
        self.assertEqual(self.n(), 5)
        self.assertEqual([r[0] for r in self.lg.execute("SELECT user FROM veliki_trades")], [_ts.PU])
        self.assertEqual(self.lg.execute("SELECT COUNT(*) FROM sqlite_master WHERE name=?", (oznake.TABLE,)).fetchone()[0],
                         0)


for _n in [n for n in dir(_ts.LiveBook) if n.startswith("test_")]:   # its own tests run in their own file
    setattr(LiveLabels, _n, None)


class Isolation(unittest.TestCase):
    def read(self, rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            return f.read()

    def test_the_learner_model_and_the_gates_do_not_read_it(self):
        from veliki import nauceno
        self.assertFalse([f for f in nauceno.FEATS if f.startswith("m_")])
        f = nauceno.facts({"opened_ts": T0, "m_fund": "visoko", "m_usd": "raste"})
        self.assertFalse([k for k in f if k.startswith("m_")])
        for rel in ("veliki/nauceno.py", "veliki/gate.py", "veliki/riskoff.py", "veliki/makro.py", "veliki/rule.py",
                    "veliki/intra.py", "veliki/istrazivac.py", "trade/executor.py", "trade/settings.py", "run_trade.py"):
            src = self.read(rel)
            self.assertIsNone(PAT.search(src), rel)

    def test_only_writers_and_readers_that_do_not_trade_import_it(self):
        allowed = {"veliki/sjena.py", "veliki/live.py", "veliki/ucenik.py", "report/midcap.py", "makrosit/oznake.py"}
        found = set()
        for d, _dirs, files in os.walk(ROOT):
            if "/tests" in d or "/." in d or "node_modules" in d:
                continue
            for fn in files:
                if fn.endswith(".py"):
                    p = os.path.join(d, fn)
                    with open(p, encoding="utf-8", errors="replace") as f:
                        if PAT.search(f.read()):
                            found.add(os.path.relpath(p, ROOT))
        self.assertEqual(found - allowed, set())

    def test_live_labels_demo_entries_only_and_after_the_decision(self):
        src = self.read("veliki/live.py")
        i = src.index("oznake.attach(")
        self.assertEqual(src.count("oznake.attach("), 1)
        self.assertIn("if not real:", src[i - 300:i])
        self.assertLess(src.index('"INSERT INTO veliki_trades (user, token, symbol'), i)   # after the entry is booked
        u = self.read("veliki/ucenik.py")
        j = u.index("oznake.attach(")
        self.assertLess(u.index("pc = nauceno.predict_checked(m, f)"), j)              # after the forecast decided
        self.assertLess(j, u.index("def _enter_real("))                                # the demo entry, not the twin


if __name__ == "__main__":
    unittest.main()
