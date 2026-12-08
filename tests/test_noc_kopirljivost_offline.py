"""Noćni posao kopirljivosti (8.12., revizija, prijedlog 12): chunked, resumable and fail-safe.

  - the tokens are priced in chunks: the result is the same as one big chunk
  - a pass stopped in the middle leaves the last complete result and a cursor; the retry continues from the next chunk
    on the same window and ends with the same table as an uninterrupted pass; the cursor and the work rows are spent
  - the last complete pass has its own stamp; the page box shows its date in one line

    python3 -m unittest tests.test_noc_kopirljivost_offline
"""
import os
import sqlite3
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from wallets import kopija, kopirljivost as K  # noqa: E402
from tests.test_kopirljivost_offline import NOW, Pass, wal  # noqa: E402


def table(path):
    con = sqlite3.connect(path)
    try:
        return sorted(con.execute("SELECT kind, source, delay, n_sig, n_missed, n, med, verdict FROM kopirljivost"))
    finally:
        con.close()


class NocKopirljivost(Pass):
    def test_whole_pass(self):   # the inherited fixture only; its own test runs in test_kopirljivost_offline
        pass

    def test_budget_cut_is_partial(self):
        pass

    def test_cli_night_gate(self):
        pass

    def _run(self, path, now=NOW):
        return K.run(now=now, log=lambda m: None, p=self.p, budget_s=0, fee=0.0, path=path)

    def test_chunks_give_the_same_result(self):
        full = os.path.join(self.tmp.name, "a.db")
        self._run(full)
        small = os.path.join(self.tmp.name, "b.db")
        with mock.patch.object(K, "CHUNK_MINTS", 7):
            _res, meta = self._run(small)
        self.assertFalse(meta["partial"])
        self.assertEqual(table(small), table(full))
        self.assertTrue(table(full))

    def test_stopped_pass_resumes_and_keeps_last_result(self):
        ref = os.path.join(self.tmp.name, "ref.db")
        self._run(ref)
        out = self.out
        self._run(out, now=NOW - 86400)        # yesterday's complete pass
        before = table(out)
        stamp = K.last_complete(out)
        self.assertEqual(stamp, NOW - 86400)
        real = kopija.Prices.token
        calls = {"n": 0}

        def dies(self_, mint):
            calls["n"] += 1
            if calls["n"] > 20:
                raise MemoryError("watchdog")
            return real(self_, mint)
        with mock.patch.object(K, "CHUNK_MINTS", 10), mock.patch.object(kopija.Prices, "token", dies):
            res, meta = self._run(out)
        self.assertEqual((res, meta), ({}, {}))            # failed, never raised
        self.assertEqual(table(out), before)               # the last complete result is still there
        self.assertEqual(K.last_complete(out), stamp)
        con = sqlite3.connect(out)
        cur = K._kv(con, "rad")
        n_rad = con.execute("SELECT COUNT(*) FROM kp_rad").fetchone()[0]
        con.close()
        self.assertEqual((cur["hi"], cur["done"]), (NOW, 20))   # two chunks of 10 stored
        self.assertGreater(n_rad, 0)
        logs = []
        with mock.patch.object(K, "CHUNK_MINTS", 10):
            res, meta = K.run(now=NOW + 1800, log=logs.append, p=self.p, budget_s=0, fee=0.0, path=out)
        self.assertEqual(meta["resumed_from"], 20)
        self.assertEqual(meta["ts"], NOW)                  # the same window as the stopped pass
        self.assertFalse(meta["partial"])
        self.assertTrue(any("nastavljam" in x for x in logs))
        self.assertEqual(table(out), table(ref))
        self.assertEqual(K.last_complete(out), NOW)
        con = sqlite3.connect(out)
        self.assertIsNone(K._kv(con, "rad"))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM kp_rad").fetchone()[0], 0)
        con.close()

    def test_stale_cursor_starts_over(self):
        con = K.connect(self.out)
        K._kv(con, "rad", {"hi": NOW - K.RESUME_S - 10, "done": 999})
        con.execute("INSERT INTO kp_rad VALUES ('novcanik', 'x', 5, 't', 1, 0.5, 0.03, 1, NULL)")
        con.commit()
        con.close()
        _res, meta = self._run(self.out)
        self.assertNotIn("resumed_from", meta)
        self.assertEqual(meta["ts"], NOW)
        self.assertNotIn(("novcanik", "x", 5), [r[:3] for r in table(self.out)])

    def test_box_shows_last_complete_date(self):
        self._run(self.out)
        html = str(K.box("novcanik", wal("good"), self.out))
        self.assertIn("Zadnji potpuni izračun", html)
        for word in ("prag", "formula", "težin"):
            self.assertNotIn(word, html)


if __name__ == "__main__":
    unittest.main()
