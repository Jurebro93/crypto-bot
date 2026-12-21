"""Insajderi 2.0, 14.12. (val 2, helius-poslovi): the chain is read by the night pass only, deep set first; offline.

  - no switch: the budgets of once / incr / night and the Helius order are exactly those before
  - switch on: once and incr spend 0 Helius (the influencers' wallets too) while a night pass is recent; a late or
    missing night pass gives them their old rule back; --credits N always reads
  - the night budget follows the month's Helius brake
  - the deep set's events are read first, inside the pump call and inside the call-event call
  - i2_runs.detail carries the credits per tier, the size of the deep set and what is still waiting

    python3 -m unittest tests.test_insajderi_noc_helius_offline
"""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from insajderi import chain, events as ev, kolwallets, run, store  # noqa: E402
from tests.test_insajderi2_offline import TOK, build_world, cfg, t0_of  # noqa: E402
from usage import meter  # noqa: E402

CAP = 1000
DUBOKI = run._duboki   # the real reader (the tests below patch run._duboki)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p, self.ch = build_world(self.tmp.name)
        self.now = t0_of(6) + 2 * 86400
        self.lines = []
        self.kol = []
        real = kolwallets.budget

        def fake_pass(con, p, c, now, kind="incr", fetch=None, credits=None, log=print, **k):
            self.kol.append((credits, real(con, p, c, now, credits)))
            return {}
        m = mock.patch.object(kolwallets, "run_pass", fake_pass)
        m.start()
        self.addCleanup(m.stop)
        d = mock.patch.object(run, "_duboki", lambda: set())
        d.start()
        self.addCleanup(d.stop)

    def kv(self, k, v):
        con = store.connect(self.p["insajderi_db"])
        store.kv(con, k, v)
        con.commit()
        con.close()

    def go(self, kind, credits=None, **k):
        c = cfg(**dict(dict(helius_day=CAP, deploy_share=0.4, incr_share=0.1, kol_helius_share=0.1, once_gap_h=0,
                            night_gap_h=0), **k))
        return run.run(kind, now=self.now, cfg=c, credits=credits, fetch=self.ch.fetch, log=self.lines.append, **self.p)

    def last_run(self):
        con = store.connect(self.p["insajderi_db"])
        try:
            ts, kind, credits, detail = con.execute("SELECT * FROM i2_runs ORDER BY rowid DESC LIMIT 1").fetchone()
            return kind, credits, json.loads(detail)
        finally:
            con.close()

    def budget(self, kind, credits=None, **k):
        self.go(kind, credits, **k)
        return self.last_run()[2]["budget"]


class BezPrekidaca(Base):
    def test_budgets_as_before(self):
        self.kv("night_last", self.now - 5 * 3600)     # whatever night_last says
        self.assertEqual(self.budget("once"), int(CAP * 0.4))
        d = self.last_run()[2]
        for k in ("pumpe_kr", "pozivi_kr", "duboki", "ceka"):
            self.assertNotIn(k, d)
        self.assertEqual(self.kol[-1][0], None)

    def test_incr_and_night_as_before(self):
        self.assertEqual(self.budget("incr"), int(CAP * 0.1))
        self.setUp()
        b = self.budget("night")
        self.assertGreater(b, CAP * 0.85)               # all that is left minus the wallets' reserve (at most 10 %)
        self.assertLessEqual(b, CAP)
        self.assertNotIn("ceka", self.last_run()[2])
        self.assertFalse([ln for ln in self.lines if "po razredu" in ln or "nije odrađen" in ln])

    def test_explicit_false_is_no_switch(self):
        self.kv("night_last", self.now - 5 * 3600)
        self.assertEqual(self.budget("incr", helius_samo_noc=False), int(CAP * 0.1))

    def test_fetch_due_order_without_prvi(self):
        seen = self._order(None)
        self.assertEqual(seen, self._order(set()))
        con = store.connect(self.p["insajderi_db"])
        c = store.config(cfg())
        want = [e["eid"] for e in sorted(chain.due_events(con, ev.load_horizon(con, c, self.now), self.now),
                                         key=chain.order_key)]
        con.close()
        self.assertEqual(seen, want)
        self.assertGreater(len(seen), 2)

    def _order(self, prvi):
        """The order in which fetch_due would read the due events (nothing is read: the fetchers are patched)."""
        self.go("once", credits=0)                       # events built, nothing fetched
        con = store.connect(self.p["insajderi_db"])
        c = store.config(cfg())
        evs = ev.load_horizon(con, c, self.now)
        seen = []
        with mock.patch.object(chain, "fetch_event", lambda con, p, c, e, *a, **k: seen.append(e["eid"]) or 0), \
                mock.patch.object(chain, "fetch_event_deep", lambda con, p, c, e, *a, **k: seen.append(e["eid"]) or 0):
            if prvi is None:
                chain.fetch_due(con, self.p, c, evs, self.now, 10_000, fetch=self.ch.fetch, log=lambda m: None)
            else:
                chain.fetch_due(con, self.p, c, evs, self.now, 10_000, fetch=self.ch.fetch, log=lambda m: None,
                                prvi=prvi)
        con.close()
        return seen


class SamoNoc(Base):
    def test_recent_night_pass_silences_once_and_incr(self):
        self.kv("night_last", self.now - 5 * 3600)
        for kind in ("once", "incr"):
            n0 = len(self.ch.calls)
            self.assertEqual(self.budget(kind, helius_samo_noc=True), 0)
            self.assertEqual(len(self.ch.calls), n0)                 # no chain read at all
            self.assertEqual(self.last_run()[1], 0)
            self.assertEqual(self.kol[-1], (0, 0))                   # the wallets step: credits 0 -> budget 0
        con = store.connect(self.p["insajderi_db"])
        self.assertEqual(store.helius_spent(con, self.now), 0)
        con.close()
        self.assertFalse([ln for ln in self.lines if "nije odrađen" in ln])

    def test_late_night_pass_gives_the_old_rule_back(self):
        self.kv("night_last", self.now - 31 * 3600)
        self.assertEqual(self.budget("incr", helius_samo_noc=True), int(CAP * 0.1))
        self.assertEqual(self.kol[-1][0], None)
        self.assertTrue([ln for ln in self.lines if "noćni prolaz nije odrađen 31 h: dnevni prolaz čita lanac" in ln])
        self.kv("night_last", self.now - 29 * 3600)
        self.assertEqual(self.budget("incr", helius_samo_noc=True), 0)
        self.assertEqual(self.budget("incr", helius_samo_noc=True, noc_kasni_h=24), int(CAP * 0.1) - 0)

    def test_missing_key_gives_the_old_rule(self):
        b = self.budget("once", helius_samo_noc=True)
        self.assertEqual(b, int(CAP * 0.4))
        (ln,) = [x for x in self.lines if "dnevni prolaz čita lanac" in x]      # 21.12. (review): no nonsense age
        self.assertIn("noćni prolaz još nije zabilježen: dnevni prolaz čita lanac", ln)
        self.assertNotIn(" h:", ln)
        self.assertGreater(self.last_run()[1], 0)                    # it read
        self.assertEqual(self.kol[-1][0], None)

    def test_late_line_once_per_missed_night_and_day(self):       # 21.12. (review)
        def n():
            return len([x for x in self.lines if "dnevni prolaz čita lanac" in x])
        self.kv("night_last", self.now - 31 * 3600)
        for kind in ("incr", "once", "incr"):
            self.go(kind, helius_samo_noc=True)
        self.assertEqual(n(), 1)
        self.now += 86400                                         # still missing the next day: said again, once
        self.go("incr", helius_samo_noc=True)
        self.go("incr", helius_samo_noc=True)
        self.assertEqual(n(), 2)
        self.kv("night_last", self.now - 40 * 3600)               # another night pass ran and is late again
        self.go("incr", helius_samo_noc=True)
        self.assertEqual(n(), 3)

    def test_credits_argument_still_reads(self):
        self.kv("night_last", self.now - 5 * 3600)
        self.assertEqual(self.budget("incr", credits=500, helius_samo_noc=True), 500)
        self.assertGreater(self.last_run()[1], 0)
        self.assertEqual(self.kol[-1][0], 500)

    def test_tiho_helper(self):
        con = store.connect(self.p["insajderi_db"])
        on, off = {"helius_samo_noc": True}, {}
        store.kv(con, "night_last", self.now - 3600)
        self.assertTrue(run._tiho(con, on, "once", None, self.now))
        self.assertTrue(run._tiho(con, on, "incr", None, self.now))
        self.assertFalse(run._tiho(con, on, "night", None, self.now))
        self.assertFalse(run._tiho(con, on, "incr", 0, self.now))
        self.assertFalse(run._tiho(con, off, "incr", None, self.now))
        self.assertFalse(run._tiho(con, {"helius_samo_noc": False}, "incr", None, self.now))
        store.kv(con, "night_last", "smece")
        self.assertFalse(run._tiho(con, on, "incr", None, self.now))
        con.close()

    def test_night_writes_night_last_so_the_day_goes_silent(self):
        self.go("night", helius_samo_noc=True)
        self.assertEqual(self.budget("incr", helius_samo_noc=True), 0)


class NocniBudzet(Base):
    def reading(self, used, lim=10_000_000):
        con = meter.connect(self.p["usage_db"])
        con.execute("INSERT INTO account VALUES (?,?,?,?,?,?,?)",
                    (self.now - 60, "helius", used, lim, self.now - 10 * 86400, self.now + 20 * 86400, None))
        con.commit()
        con.close()

    def test_at_most_the_cap_and_detail(self):
        b = self.budget("night", helius_samo_noc=True)
        self.assertLessEqual(b, CAP)
        self.assertGreater(b, CAP * 0.85)
        kind, spent, d = self.last_run()
        self.assertLessEqual(spent, CAP)
        self.assertEqual(d["pumpe_kr"] + d["pozivi_kr"], spent)
        self.assertEqual(d["duboki"], 0)
        self.assertEqual(set(d["ceka"]), {"pumpa15", "pumpa2", "ostalo"})
        con = store.connect(self.p["insajderi_db"])
        want = run._ceka(con, store.config(cfg()), self.now)
        con.close()
        self.assertEqual(d["ceka"], want)
        ln = [x for x in self.lines if "Helius po razredu" in x]
        self.assertEqual(len(ln), 1)
        self.assertIn(f"čeka: pumpa15 {want['pumpa15']}, pumpa2 {want['pumpa2']}, ostalo {want['ostalo']}", ln[0])
        self.assertIn("duboki skup prvi: 0 tokena", ln[0])

    def test_small_cap_leaves_events_waiting(self):
        self.budget("night", helius_samo_noc=True, helius_day=30)
        d = self.last_run()[2]
        self.assertGreater(sum(d["ceka"].values()), 0)

    def test_brake_halves_and_stops(self):
        full = self.budget("night", helius_samo_noc=True)
        self.setUp()
        self.reading(9_000_000)                # 30 % into the cycle, 90 % used: the pace passes the limit -> "sporo"
        half = self.budget("night", helius_samo_noc=True)
        self.assertEqual(half, int(full * 0.5))
        self.setUp()
        self.reading(9_600_000)                # 96 % used -> "stop"
        n0 = len(self.ch.calls)
        self.assertEqual(self.budget("night", helius_samo_noc=True), 0)
        self.assertEqual(len(self.ch.calls), n0)
        self.assertEqual(self.budget("incr", helius_samo_noc=True), 0)     # night_last was written: the day is silent

    def test_brake_is_not_read_without_the_switch(self):
        full = self.budget("night")
        self.setUp()
        self.reading(9_600_000)
        self.assertEqual(self.budget("night"), full)

    def test_kocnica_never_creates_a_file(self):
        missing = os.path.join(self.tmp.name, "nema-usage.db")
        self.assertEqual(run._kocnica(self.now, missing), 1.0)
        self.assertFalse(os.path.exists(missing))
        self.assertEqual(run._kocnica(self.now, None), 1.0)


class DubokiPrvi(Base):
    def _seen(self, duboki):
        seen = {"pump": [], "rest": []}
        real = chain.fetch_due

        def spy(con, p, c, events, now, budget, **k):
            box = seen["pump"] if events and events[0].get("tier") else seen["rest"]
            self.prvi = k.get("prvi")
            with mock.patch.object(chain, "fetch_event", lambda con, p, c, e, *a, **kk: box.append(e["token"]) or 0), \
                    mock.patch.object(chain, "fetch_event_deep",
                                      lambda con, p, c, e, *a, **kk: box.append(e["token"]) or 0):
                return real(con, p, c, events, now, budget, **k)
        with mock.patch.object(run, "_duboki", duboki), mock.patch.object(chain, "fetch_due", spy):
            self.go("night", helius_samo_noc=True)
        return seen

    def _tier_some(self):
        """Make half of the world's events pumps, so both fetch_due calls have several events."""
        self.go("once", credits=0)
        con = store.connect(self.p["insajderi_db"])
        con.execute("UPDATE i2_events SET tier = 'pumpa2' WHERE token IN (?,?,?)", TOK[:3])
        con.commit()
        con.close()

    def test_deep_set_event_first_in_both_calls(self):
        self._tier_some()
        with mock.patch.object(ev, "mark_tiers", lambda con, c: None):
            base = self._seen(lambda: set())
            self.setUp()
            self._tier_some()
            self.assertGreater(len(base["pump"]), 1)
            self.assertGreater(len(base["rest"]), 1)
            last_p, last_r = base["pump"][-1], base["rest"][-1]
            self.assertNotEqual(base["pump"][0], last_p)
            got = self._seen(lambda: {last_p, last_r})
        self.assertEqual(got["pump"][0], last_p)
        self.assertEqual(got["rest"][0], last_r)
        self.assertEqual(got["pump"][1:], [t for t in base["pump"] if t != last_p])     # the rest keeps its order
        self.assertEqual(got["rest"][1:], [t for t in base["rest"] if t != last_r])
        self.assertEqual(self.last_run()[2]["duboki"], 2)

    def test_empty_set_or_error_is_the_old_order(self):
        self._tier_some()
        with mock.patch.object(ev, "mark_tiers", lambda con, c: None):
            base = self._seen(lambda: set())
            self.setUp()
            self._tier_some()
            import kvaliteta
            with mock.patch.dict(sys.modules, {"kvaliteta.dubina": None}), \
                    mock.patch.object(kvaliteta, "dubina", None, create=True):   # the module cannot be used
                same = self._seen(DUBOKI)
        self.assertEqual(same, base)
        self.assertEqual(self.last_run()[2]["duboki"], 0)

    def test_switch_off_keeps_the_old_order_with_a_deep_set(self):   # 21.12. (review): the way back is complete
        def seen(duboki, **k):
            got = []
            real = chain.fetch_due

            def spy(con, p, c, events, now, budget, **kk):
                self.prvi.append(kk.get("prvi"))
                with mock.patch.object(chain, "fetch_event", lambda con, p, c, e, *a, **x: got.append(e["token"]) or 0), \
                        mock.patch.object(chain, "fetch_event_deep",
                                          lambda con, p, c, e, *a, **x: got.append(e["token"]) or 0):
                    return real(con, p, c, events, now, budget, **kk)
            self.prvi = []
            called = mock.Mock(side_effect=duboki)
            with mock.patch.object(run, "_duboki", called), mock.patch.object(chain, "fetch_due", spy):
                self.go("night", **k)
            return got, called.call_count
        self._tier_some()
        with mock.patch.object(ev, "mark_tiers", lambda con, c: None):
            base, _ = seen(lambda: set())
            self.assertGreater(len(base), 2)
            for k in ({}, {"helius_samo_noc": False}):
                self.setUp()
                self._tier_some()
                got, calls = seen(lambda: {base[-1]}, **k)
                self.assertEqual(got, base)
                self.assertEqual(calls, 0)                        # the deep set is not even read
                self.assertTrue(self.prvi)
                self.assertFalse(any(self.prvi))                  # fetch_due gets an empty prvi
            self.setUp()
            self._tier_some()
            got, calls = seen(lambda: {base[-1]}, helius_samo_noc=True)
            self.assertLess(got.index(base[-1]), base.index(base[-1]))   # with the switch on it does move forward

    def test_duboki_reads_the_deep_set_and_never_raises(self):
        import kvaliteta
        fake = mock.Mock()
        fake.mintovi.return_value = frozenset({"A", "B"})
        with mock.patch.dict(sys.modules, {"kvaliteta.dubina": fake}), \
                mock.patch.object(kvaliteta, "dubina", fake, create=True):
            self.assertEqual(DUBOKI(), {"A", "B"})
            fake.mintovi.side_effect = RuntimeError("x")
            self.assertEqual(DUBOKI(), set())


class Konfiguracija(unittest.TestCase):
    def test_file_parses_and_keeps_values(self):
        with open(os.path.join(ROOT, "insajderi", "config.json"), encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw["helius_day"], 16000)
        self.assertIs(raw["helius_samo_noc"], True)
        self.assertIn("helius_day 60000", raw["_note_1412"])
        self.assertIn("helius_samo_noc false", raw["_note_1412"])
        self.assertEqual((raw["demo_max_open"], raw["demo_per_day"], raw["kol_helius_share"], raw["max_webhook"]),
                         (30, 150, 0.1, 200))
        self.assertNotIn("helius_samo_noc", store.DEFAULT)      # store.py is not touched: a missing key = as before
        self.assertNotIn("noc_kasni_h", store.DEFAULT)


if __name__ == "__main__":
    unittest.main()
