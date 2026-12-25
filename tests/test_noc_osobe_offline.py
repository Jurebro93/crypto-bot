"""Noćni posao osoba (8.12., revizija, prijedlog 12): the pass is bounded in memory, resumable and fail-safe.

  - the streaming read (scan + compact first buys) gives exactly the links of the old full read
  - the pass never reads the trades of every candidate at once: only the persons' members, in chunks
  - a retry the same night continues from the stored links (the resumable cursor) and spends the cursor at the end
  - a pass that is stopped leaves the last complete result in place; os_links is not rebuilt (nobody reads it)

    python3 -m unittest tests.test_noc_osobe_offline
"""
import json
import os
import sqlite3
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from osobe import dokazi, run, store  # noqa: E402
from tests.test_osobe_offline import NOW, Fixture, A1, A2, A3  # noqa: E402


def _ev(links):
    return {k: {kind: e["n"] for kind, e in v.items()} for k, v in links.ev.items()}


class NocOsobeTest(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()

    def test_streaming_links_equal_the_full_read(self):
        p = self.fx.p
        cands, _why = dokazi.candidates(p)
        old = dokazi.Links()
        tr = dokazi.trades(p, cands, NOW)
        dokazi.add_payers(old, tr)
        dokazi.add_cobuys(old, tr, set(cands))
        for chunk in (1, 2, 400):
            new = dokazi.Links()
            paid, fb, n = dokazi.scan(p, cands, NOW, chunk=chunk)
            self.assertEqual(n, len(tr))
            dokazi.add_payers_counted(new, paid)
            dokazi.add_cobuys_first(new, fb)
            self.assertEqual(_ev(new), _ev(old), chunk)
        self.assertTrue(any("isti_blok" in v for v in _ev(old).values()))

    def test_two_buys_in_the_same_second_one_without_a_slot(self):
        """23.-25.12.: the job died every night with "'<' not supported between NoneType and int"."""
        fb = dokazi.FirstBuys()
        rows = [(w, m, NOW, slot, "buy", 1.0, None) for m in ("m1", "m2", "m3", "m4", "m5")
                for w, slot in (("A", None), ("B", 7), ("C", 7))]
        fb.add(rows, {"A", "B", "C"})
        links = dokazi.Links()
        dokazi.add_cobuys_first(links, fb)
        self.assertIn("isti_blok", links.ev[("B", "C")])

    def test_never_reads_every_candidates_trades(self):
        sizes = []
        real = dokazi.trades

        def spy(p, wallets, now, *a, **k):
            sizes.append(len(set(wallets)))
            return real(p, wallets, now, *a, **k)
        wc = sqlite3.connect(self.fx.p["wallet_db"])   # scored wallets that belong to nobody: candidates only
        wc.executemany("INSERT INTO wallets (wallet, first_seen, last_seen, tier, score) VALUES (?,?,?,?,?)",
                       [((f"Solo{i}" + "1" * 44)[:44], NOW, NOW, "A", 50) for i in range(5)])
        wc.commit()
        wc.close()
        with mock.patch.object(dokazi, "trades", spy):
            summ = self.fx.run()
        cands = summ["candidates"]
        self.assertGreater(cands, summ["wallets"])
        self.assertTrue(sizes)
        self.assertLessEqual(max(sizes), summ["wallets"], sizes)   # members only, never all candidates

    def test_resume_from_stored_links_and_cursor_spent(self):
        self.fx.run()
        con = self.fx.con()
        pid = con.execute("SELECT pid FROM os_member WHERE wallet = ?", (A1,)).fetchone()[0]
        self.assertIsNone(store.kv(con, run.WORK_KEY))   # spent after a complete pass
        # a pass stopped after stage 1 left its links: the retry must not read the trades again
        store.kv(con, run.WORK_KEY, {"ts": NOW, "candidates": 7,
                                     "items": [[min(A1, A2), max(A1, A2), 0.9, {"financiranje": {"n": 1, "d": []}}],
                                               [min(A2, A3), max(A2, A3), 0.9, {"isti_blok": {"n": 2, "d": []}}]]})
        con.commit()
        con.close()
        with mock.patch.object(run, "build_links", side_effect=AssertionError("stage 1 ran again")):
            summ = self.fx.run(now=NOW + 3600)
        self.assertEqual(summ["candidates"], 7)
        con = self.fx.con()
        self.assertEqual({r[0] for r in con.execute("SELECT wallet FROM os_member WHERE pid = ?", (pid,))},
                         {A1, A2, A3})
        self.assertIsNone(store.kv(con, run.WORK_KEY))
        con.close()

    def test_stale_cursor_is_not_reused(self):
        con = sqlite3.connect(self.fx.p["osobe_db"])
        con.executescript(store.SCHEMA)
        store.kv(con, run.WORK_KEY, {"ts": NOW - run.RESUME_S - 1, "candidates": 1, "items": []})
        con.commit()
        con.close()
        summ = self.fx.run()
        self.assertGreater(summ["candidates"], 1)

    def test_stopped_pass_keeps_last_complete_result(self):
        first = self.fx.run()
        con = self.fx.con()
        before = con.execute("SELECT pid, members FROM os_persons ORDER BY pid").fetchall()
        con.close()
        self.assertEqual(run.last_complete(self.fx.p["osobe_db"]), first["ts"])
        with mock.patch("osobe.grupe.run", side_effect=MemoryError("stopped")):
            with self.assertRaises(MemoryError):
                self.fx.run(now=NOW + 86400)
        con = self.fx.con()
        self.assertEqual(con.execute("SELECT pid, members FROM os_persons ORDER BY pid").fetchall(), before)
        self.assertEqual(json.loads(con.execute("SELECT value FROM os_kv WHERE key = 'zadnji'").fetchone()[0])["ts"],
                         first["ts"])
        self.assertIsNotNone(store.kv(con, run.WORK_KEY))   # the next retry continues from stage 2
        con.close()
        self.assertEqual(run.last_complete(self.fx.p["osobe_db"]), first["ts"])

    def test_os_links_not_rebuilt(self):
        con = sqlite3.connect(self.fx.p["osobe_db"])
        con.executescript(store.SCHEMA)
        con.execute("INSERT INTO os_links VALUES ('a', 'b', 0.9, '[]', '{}', 1)")
        con.commit()
        con.close()
        self.fx.run()
        con = self.fx.con()
        self.assertEqual(con.execute("SELECT a, b, updated FROM os_links").fetchall(), [("a", "b", 1)])
        con.close()


class ZadnjiPotpuniTest(unittest.TestCase):
    """8.12. (noc handover): the hourly health log says when both night calculations last finished in full."""

    def test_health_line_names_both_and_never_breaks(self):
        from ops import health
        with mock.patch("osobe.run.last_complete", return_value=NOW - 5 * 3600), \
                mock.patch("wallets.kopirljivost.last_complete", return_value=None):
            self.assertEqual(health.complete_line(now=NOW),
                             "zdravlje: zadnji potpuni izračun: osobe prije 5 h, kopirljivost nikad")
        with mock.patch("osobe.run.last_complete", side_effect=sqlite3.DatabaseError("x")):
            self.assertIn("osobe ? (DatabaseError)", health.complete_line(now=NOW))


if __name__ == "__main__":
    unittest.main()
