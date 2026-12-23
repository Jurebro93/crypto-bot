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


class DanZaostalo(Base):
    """23.12. (vlasnik: "Da, prebaci na Helius"): a day pass finishes the pumps the night left, inside the day cap."""

    def pumps(self):
        con = store.connect(self.p["insajderi_db"])
        try:
            c = store.config(cfg(helius_dan_zaostalo=True))
            evs = ev.load_horizon(con, c, self.now)
            return ([e["eid"] for e in run._zaostale(con, c, self.now)], evs,
                    {e["eid"] for e in chain.due_events(con, evs, self.now) if e.get("tier")})
        finally:
            con.close()

    def ready(self, night_ago=0):
        self.go("once", credits=0)                                   # events built, nothing read
        con = store.connect(self.p["insajderi_db"])
        e = con.execute("SELECT eid FROM i2_events WHERE win_end <= ? ORDER BY win_end LIMIT 2", (self.now,)).fetchall()
        con.executemany("UPDATE i2_events SET tier = 'pumpa2', kind = 'jump' WHERE eid = ?", [tuple(x) for x in e])
        con.commit()
        con.close()
        m = mock.patch.object(ev, "mark_tiers", lambda *a, **k: None)
        m.start()
        self.addCleanup(m.stop)
        self.kv("night_last", self.now - night_ago)

    def on(self, kind="incr", **k):
        self.go(kind, helius_samo_noc=True, helius_dan_zaostalo=True, **k)
        return self.last_run()

    def test_reads_only_the_left_pumps_within_the_cap(self):
        self.ready()
        left, evs, _due = self.pumps()
        self.assertEqual(len(left), 2)
        self.assertGreater(len(evs), 2)
        seen = []

        def deep(con, p, c, e, now, budget, **k):
            seen.append((e["eid"], budget))
            return 100
        with mock.patch.object(chain, "fetch_event_deep", deep), \
                mock.patch.object(chain, "fetch_event", side_effect=AssertionError("a call event was read by day")):
            _kind, credits, d = self.on()
        self.assertEqual({x[0] for x in seen}, set(left))
        self.assertLessEqual(max(b for _e, b in seen), CAP)
        self.assertEqual((credits, d["pumpe_kr"], d["pozivi_kr"]), (200, 200, 0))
        self.assertEqual(self.kol[-1], (0, 0))                       # the wallets step stays silent by day

    def test_a_pump_after_the_night_waits_for_its_night(self):
        self.ready(night_ago=300 * 86400)
        left, _evs, due = self.pumps()
        self.assertEqual(left, [])
        self.assertTrue(due)

    def test_spent_cap_and_brake_stop_it(self):
        self.ready()
        with mock.patch.object(run, "_kocnica", lambda *a: 0.0):
            self.assertEqual(self.on()[1:2], (0,))
        con = store.connect(self.p["insajderi_db"])
        store.add_spent(con, self.now, CAP)
        con.close()
        n0 = len(self.ch.calls)
        self.assertEqual(self.on("once")[1], 0)
        self.assertEqual(len(self.ch.calls), n0)

    def test_off_or_missing_is_the_silent_day(self):
        self.ready()
        for v in ({}, {"helius_dan_zaostalo": False}, {"helius_dan_zaostalo": "true"}):
            self.go("incr", helius_samo_noc=True, **v)
            self.assertEqual(self.last_run()[2]["budget"], 0)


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
            self.go("night", helius_samo_noc=True, helius_duboki_prvi=True)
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
            # 21.12. (finding 0-R1): the order has its own switch; the night-only switch alone (as shipped) and
            # anything but a JSON true keep the old order
            for k in ({}, {"helius_samo_noc": False}, {"helius_samo_noc": True},
                      {"helius_samo_noc": True, "helius_duboki_prvi": False},
                      {"helius_samo_noc": True, "helius_duboki_prvi": 1},
                      {"helius_samo_noc": True, "helius_duboki_prvi": "da"}):
                self.setUp()
                self._tier_some()
                got, calls = seen(lambda: {base[-1]}, **k)
                self.assertEqual(got, base)
                self.assertEqual(calls, 0)                        # the deep set is not even read
                self.assertTrue(self.prvi)
                self.assertFalse(any(self.prvi))                  # fetch_due gets an empty prvi
            self.setUp()
            self._tier_some()
            for k in ({"helius_samo_noc": True, "helius_duboki_prvi": True}, {"helius_duboki_prvi": True}):
                self.setUp()
                self._tier_some()
                got, calls = seen(lambda: {base[-1]}, **k)
                self.assertEqual(calls, 1)
                self.assertLess(got.index(base[-1]), base.index(base[-1]))   # with its switch on it does move forward

    def test_duboki_reads_the_deep_set_and_never_raises(self):
        import kvaliteta
        fake = mock.Mock()
        fake.mintovi.return_value = frozenset({"A", "B"})
        with mock.patch.dict(sys.modules, {"kvaliteta.dubina": fake}), \
                mock.patch.object(kvaliteta, "dubina", fake, create=True):
            self.assertEqual(DUBOKI(), {"A", "B"})
            fake.mintovi.side_effect = RuntimeError("x")
            self.assertEqual(DUBOKI(), set())


class OdlucenSkup(Base):
    """21.12. (finding 0-R1): a DECIDED deep set in a real dubina.db. With the switch as shipped the night pass makes
    the same Helius requests in the same order as without any deep set (the code path of origin/main: fetch_due sorts
    by order_key alone); with helius_duboki_prvi true the deep set's tokens are read first."""

    def setUp(self):
        super().setUp()
        from kvaliteta import dubina
        self.dubina = dubina
        self.ddb = os.path.join(self.tmp.name, "dubina.db")
        e = mock.patch.dict(os.environ, {"DUBINA_DB": self.ddb})
        e.start()
        self.addCleanup(e.stop)
        self.addCleanup(dubina._CACHE.clear)
        dubina._CACHE.clear()
        with open(os.path.join(ROOT, "insajderi", "config.json"), encoding="utf-8") as f:
            raw = json.load(f)
        self.shipped = {k: raw[k] for k in ("helius_samo_noc", "helius_duboki_prvi")}

    def decide(self, mints):
        con = self.dubina.connect(self.ddb)
        for m in mints:
            con.execute("INSERT INTO skup (mint, simbol, ime, status, kod, vol24, odluka_ts) VALUES (?,?,?,?,?,?,?)",
                        (m, "S", "I", self.dubina.U_SKUPU, "ok", 1e6, self.now - 3600))
        con.execute("INSERT OR REPLACE INTO kv VALUES ('odluka_ts', ?)", (str(self.now - 3600),))
        con.commit()
        con.close()
        self.dubina._CACHE.clear()
        self.assertEqual(self.dubina.mintovi(), frozenset(mints))

    def night(self, **k):
        """One night pass over the fake chain: (the chain addresses requested in order, the events read in order as
        (pump or rest, token), fetch_due's prvi arguments, how often the deep set was read, credits booked)."""
        self._tier()
        events, prvi = [], []
        real = chain.fetch_due
        real_e, real_d = chain.fetch_event, chain.fetch_event_deep

        def spy(con, p, c, evs, now, budget, **kk):
            prvi.append(kk.get("prvi"))
            # the order origin/main reads in: the due events by order_key alone
            self.main_order.append([e["token"] for e in sorted(chain.due_events(con, evs, now), key=chain.order_key)])
            return real(con, p, c, evs, now, budget, **kk)

        def one(f):
            def g(con, p, c, e, *a, **kk):
                events.append(("pumpa" if e.get("tier") else "poziv", e["token"]))
                return f(con, p, c, e, *a, **kk)
            return g
        self.main_order = []
        n0 = len(self.ch.calls)
        read = mock.Mock(side_effect=DUBOKI)
        with mock.patch.object(run, "_duboki", read), mock.patch.object(chain, "fetch_due", spy), \
                mock.patch.object(chain, "fetch_event", one(real_e)), \
                mock.patch.object(chain, "fetch_event_deep", one(real_d)), \
                mock.patch.object(ev, "mark_tiers", lambda con, c: None):
            self.go("night", pump_fetch_workers=1, helius_day=10 ** 6, **k)
        return list(self.ch.calls[n0:]), events, prvi, read.call_count, self.last_run()[1]

    def _tier(self):
        self.go("once", credits=0)
        con = store.connect(self.p["insajderi_db"])
        con.execute("UPDATE i2_events SET tier = 'pumpa2' WHERE token IN (?,?,?)", TOK[:3])
        con.commit()
        con.close()

    def test_shipped_switch_reads_exactly_as_without_a_deep_set(self):
        self.assertIs(self.shipped["helius_duboki_prvi"], False)
        base = self.night(**self.shipped)                         # no dubina.db at all
        self.assertFalse(os.path.exists(self.ddb))
        calls0, events0, _prvi, _n, spent0 = base
        self.assertGreater(len(calls0), 4)
        pumps = [t for k, t in events0 if k == "pumpa"]
        rest = [t for k, t in events0 if k == "poziv"]
        self.assertGreater(len(set(pumps)), 1)
        self.assertGreater(len(set(rest)), 1)
        self.assertEqual([pumps, rest], self.main_order)          # and that is origin/main's order
        last = {pumps[-1], rest[-1]}                              # the tokens read last become the deep set
        self.assertFalse(last & {pumps[0], rest[0]})
        self.setUp()
        self.decide(sorted(last))
        calls, events, prvi, n_read, spent = self.night(**self.shipped)
        self.assertEqual(calls, calls0)                           # the same requests in the same order
        self.assertEqual(events, events0)
        self.assertEqual(spent, spent0)
        self.assertEqual(n_read, 0)                               # dubina.db is not even opened
        self.assertTrue(prvi)
        self.assertFalse(any(prvi))
        self.assertEqual(self.last_run()[2]["duboki"], 0)
        self.assertEqual([pumps, rest], self.main_order)

    def test_switch_on_reads_the_decided_set_first(self):
        _c, events0, _p, _n, _s = self.night(**self.shipped)
        pumps = [t for k, t in events0 if k == "pumpa"]
        rest = [t for k, t in events0 if k == "poziv"]
        last = {pumps[-1], rest[-1]}
        self.setUp()
        self.decide(sorted(last))
        calls, events, prvi, n_read, _s = self.night(helius_samo_noc=True, helius_duboki_prvi=True)
        self.assertEqual(n_read, 1)
        self.assertEqual(prvi, [last, last])
        self.assertEqual([t for k, t in events if k == "pumpa"][0], pumps[-1])
        self.assertEqual([t for k, t in events if k == "poziv"][0], rest[-1])
        self.assertEqual(sorted(events), sorted(events0))         # the same events, only the order differs
        self.assertEqual(self.last_run()[2]["duboki"], 2)
        self.assertIn("duboki skup prvi: 2 tokena", [x for x in self.lines if "po razredu" in x][-1])


class Konfiguracija(unittest.TestCase):
    def test_file_parses_and_keeps_values(self):
        with open(os.path.join(ROOT, "insajderi", "config.json"), encoding="utf-8") as f:
            raw = json.load(f)
        self.assertEqual(raw["helius_day"], 16000)
        self.assertIs(raw["helius_samo_noc"], True)
        self.assertIs(raw["helius_dan_zaostalo"], True)          # 23.12.: the night's leftovers, same day cap
        self.assertIs(raw["helius_duboki_prvi"], False)          # 21.12.: ships off; only the owner turns it on
        self.assertIn("helius_duboki_prvi", raw["_note_2112"])
        self.assertNotIn("helius_duboki_prvi", store.DEFAULT)
        self.assertIn("helius_day 60000", raw["_note_1412"])
        self.assertIn("helius_samo_noc false", raw["_note_1412"])
        self.assertEqual((raw["demo_max_open"], raw["demo_per_day"], raw["kol_helius_share"], raw["max_webhook"]),
                         (30, 150, 0.1, 200))
        self.assertNotIn("helius_samo_noc", store.DEFAULT)      # store.py is not touched: a missing key = as before
        self.assertNotIn("noc_kasni_h", store.DEFAULT)


if __name__ == "__main__":
    unittest.main()
