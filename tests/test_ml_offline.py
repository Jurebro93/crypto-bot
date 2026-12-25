"""The learned chance next to the present score (ml/): recorded at the decision, trained, exported, read in pure Python,
judged on later days, and without any effect while the switch is off. Offline, on made-up data. The XGBoost tests need
ml/requirements-train.txt, the one that rebuilds old decisions needs talipp."""
import json
import math
import os
import random
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

from indicators import store as ta_store
from indicators import technical
from learn import gbm, weights
from live import store as live_store
from makrosit import collect as C
from makrosit import cvd
from ml import data, features, infer, shadow, train
from orderflow import store as flow_store
from orderflow.metrics import Metrics
from tests import test_sjena_offline as sj
from veliki import live, prioritet, sjena

H, D = 3600, 86400
T0 = 1_790_000_000 // D * D
NOW = T0 + 12 * H + 600
needs_xgboost = unittest.skipUnless(train.backend() == "xgboost", "xgboost is not installed")


def state(regime="selloff", src="binance"):
    return cvd.State(NOW, regime, -0.1, -0.1, -1.0, -1.1, -1e6, -1e6, src)


def signals(ts=NOW - 600, rsi=40.0):
    return technical.Signals(ts, 120, 1e-4, 0.02, 1, 3, 0.01, None, None, rsi, None, None)


def quiet(*_a):
    pass


class Files(unittest.TestCase):
    """Every database and the model in a temporary folder."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.hype = os.path.join(d.name, "hype.db")
        for p in (mock.patch.object(live_store, "HYPE_DB", self.hype), mock.patch.object(weights, "LEARNED_DIR", d.name),
                  mock.patch.object(C, "DB", os.path.join(d.name, "makro_sit.db")),
                  mock.patch.dict(shadow._REGIME, {"key": None, "state": None}),
                  mock.patch.dict(infer._LIVE, {"ts": None, "path": None, "state": {}})):
            p.start()
            self.addCleanup(p.stop)
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.executescript(sjena.SCHEMA)

    def shadow_row(self, token, ts, profil="pravilo", ret=None, closed=None):
        return self.con.execute("INSERT INTO veliki_sjena (token, opened_ts, profil, status, closed_ts, ret) VALUES "
                                "(?,?,?,?,?,?)", (token, ts, profil, "closed" if closed else "open", closed, ret)).lastrowid

    def signals(self, **rows):
        con = sqlite3.connect(self.hype)
        ta_store.ensure(con)
        flow_store.ensure(con)
        for mint, s in rows.items():
            ta_store.save(con, {mint: s}, s.ts + 60)
        con.commit()
        return con


def decisions(con, days=60, tokens=30, seed=3, score_works=False, rule=True):
    """A made-up book: a coin with rsi < 45 and buyers on top usually wins; the order flow is known for a third of the
    rows. The present score is noise, or (score_works) knows the result."""
    r, rid = random.Random(seed), 0
    shadow.ensure(con)
    for d in range(days):
        for k in range(tokens):
            for hour in (6, 7, 18):
                rid += 1
                ts = T0 + d * D + hour * H + k
                rsi, imb = r.uniform(20, 80), r.uniform(-1, 1) if r.random() < 0.33 else None
                win = r.random() < ((0.75 if rsi < 45 and (imb is None or imb > 0) else 0.2) if rule else 0.4)
                x = features.build(signals(rsi=rsi), None, state(r.choice(cvd.REGIMES)))
                if imb is not None:
                    x["of_imbalance"] = imb
                score = (50 if win else 10) + r.random() if score_works else r.uniform(0, 60)
                con.execute("INSERT INTO ml_shadow VALUES (?,?,?,?,?,?,?,?,NULL,NULL,?,?,?)",
                            (rid, f"T{k}", ts, score, "selloff", "binance", score * 0.8, k % 2, json.dumps(x),
                             ts + r.randint(1, 70) * H, 0.2 if win else -0.1))
    con.commit()


class Features(unittest.TestCase):
    def test_unknown_is_left_out_and_never_zero(self):
        self.assertEqual(features.build(), {})
        flow = Metrics(NOW, 5, 60, 3.0, 1.0, 2.0, 0.5, 2, None, None)
        x = features.build(signals(), flow, state())
        self.assertEqual((x["ta_rsi"], x["of_imbalance"], x["m_spot_z"], x["m_regime_selloff"]), (40.0, 0.5, -1.0, 1.0))
        for k in ("ta_div", "of_price_chg", "of_absorption", "m_regime_neutral", "ta_bars", "ta_close"):
            self.assertNotIn(k, x)

    def test_the_other_perpetual_source_loses_the_regime_only(self):
        x = features.build(signals(), None, state(src="okx"))
        self.assertEqual(features.for_source(x, "okx", "okx"), x)
        self.assertEqual({k[:3] for k in features.for_source(x, "okx", "binance")}, {"ta_"})


class Recorded(Files):
    def test_a_decision_with_what_was_known_then(self):
        con = self.signals(AAA=signals())
        flow_store.save(con, {"AAA": Metrics(NOW - 60, 5, 60, 3.0, 1.0, 2.0, 0.5, 2, None, None)})
        flow_store.save(con, {"AAA": Metrics(NOW + 60, 9, 60, 9.0, 0.0, 9.0, 1.0, 9, None, None)})      # later
        ta_store.save(con, {"AAA": signals(NOW, rsi=99.0)}, NOW + 300)                                  # seen later
        con.commit()
        con.close()
        ids = [self.shadow_row("AAA", NOW, p) for p in ("skalp", "pravilo")]
        with mock.patch.object(shadow, "regime", return_value=state()):
            self.assertTrue(shadow.attach(self.con, "AAA", ids, NOW, {"score": 60}))
        rid, score, regime, macro, ok, p, x = self.con.execute(
            "SELECT rid, score, regime, macro_score, macro_pass, p, feats FROM ml_shadow").fetchone()
        self.assertEqual((rid, score, regime, macro, ok, p), (ids[1], 60, "selloff", 48.0, 0, None))
        self.assertEqual((json.loads(x)["ta_rsi"], json.loads(x)["of_imbalance"]), (40.0, 0.5))

    def test_only_the_rules_exit_is_a_decision(self):
        self.assertFalse(shadow.attach(self.con, "AAA", [self.shadow_row("AAA", NOW, "skalp")], NOW, None))
        self.assertFalse(shadow.attach(self.con, "AAA", [], NOW, None))

    def test_missing_databases_and_a_broken_module_stop_nothing(self):
        self.assertTrue(shadow.attach(self.con, "AAA", [self.shadow_row("AAA", NOW)], NOW, None))
        self.assertEqual(self.con.execute("SELECT score, regime, macro_pass, feats FROM ml_shadow").fetchone(),
                         (None, None, 1, "{}"))
        with mock.patch.object(features, "build", side_effect=RuntimeError), mock.patch("builtins.print"):
            self.assertFalse(shadow.attach(self.con, "AAA", [self.shadow_row("AAA", NOW)], NOW, None))

    def test_results_are_copied_before_the_book_forgets_them(self):
        rid = self.shadow_row("AAA", NOW)
        shadow.attach(self.con, "AAA", [rid], NOW, {"score": 1})
        self.assertEqual(shadow.settle(self.con), 0)                                                  # still open
        self.con.execute("UPDATE veliki_sjena SET status='closed', closed_ts=?, ret=0.07 WHERE id=?", (NOW + H, rid))
        sjena.cleanup(self.con, NOW + (sjena.KEEP_D + 1) * D)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM veliki_sjena").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT closed_ts, ret FROM ml_shadow").fetchone(), (NOW + H, 0.07))

    def test_a_locked_database_is_waited_for_once(self):
        """The caller holds league.db's write lock meanwhile."""
        con = sqlite3.connect(C.DB)
        self.addCleanup(con.close)
        cvd.ensure(con)
        con.execute("BEGIN EXCLUSIVE")
        t0 = time.monotonic()
        with self.assertRaises(sqlite3.OperationalError):
            shadow.regime(NOW)
        self.assertLess(time.monotonic() - t0, 2)
        t0 = time.monotonic()
        self.assertIsNone(shadow.regime(NOW))
        self.assertLess(time.monotonic() - t0, 0.2)
        con.rollback()
        with mock.patch.object(cvd, "regime_at", return_value="new"):
            self.assertEqual(shadow.regime(NOW + shadow.REGIME_S), "new")

    def test_the_newest_days_wait_for_their_slow_results(self):
        decisions(self.con, days=10, tokens=2)
        last = self.con.execute("SELECT MAX(closed_ts) FROM ml_shadow").fetchone()[0]
        self.assertEqual(max(r["ts"] for r in data.rows(self.con)) // D, (last - data.WAIT_S) // D)


class Trained(Files):
    def fitted(self, how):
        decisions(self.con)
        st = train.run(self.con, now=T0 + 60 * D, how=how, log=quiet)
        self.assertIsNotNone(st)
        return st

    def learns(self, how):
        st = self.fitted(how)
        c = st["test"]
        self.assertGreaterEqual(c["n"], train.MIN_JUDGE)
        self.assertTrue(c["bolji"], c)
        self.assertGreater(c["model"]["mean"], c["kontrola"]["mean"] + 0.05)
        self.assertFalse(st["passed"])                                       # only the trial can pass it
        self.assertEqual(infer.load(), json.loads(json.dumps(st)))
        good = infer.probability({"ta_rsi": 30.0, "of_imbalance": 0.5}, None, st)
        self.assertGreater(good, infer.probability({"ta_rsi": 70.0}, None, st) + 0.2)
        self.assertIsNone(infer.probability({}, None, st))

    def test_the_built_in_trainer(self):
        self.learns("gbm")

    @needs_xgboost
    def test_xgboost(self):
        self.learns("xgboost")

    @needs_xgboost
    def test_the_export_says_what_xgboost_says(self):
        import numpy as np
        import xgboost
        r, kept = random.Random(5), {}
        rs = [{"token": f"T{i % 40}", "ts": T0 + i * 1800, "hit": 0,
               "features": {k: v for k, v in features.build(signals(rsi=float(r.randint(20, 80))), None, state()).items()
                            if r.random() < 0.8}} for i in range(3000)]
        for x in rs:
            x["hit"] = int(r.random() < (0.7 if x["features"].get("ta_rsi", 50) < 45 else 0.3))
        real = train.export

        def export(b, feats, base):
            kept.update(b=b, feats=feats)
            return real(b, feats, base)
        with mock.patch.object(train, "export", export):
            m = train.fit_xgb(rs)
        cut = np.float32(math.nextafter(m["edges"]["ta_rsi"][0], math.inf))      # XGBoost's own number: the last on the
        xs = [x["features"] for x in rs] + [{}] + [                              # right, and its neighbour on the left
            {"ta_rsi": float(v)} for v in (cut, np.nextafter(cut, np.float32(-np.inf)))]
        want = kept["b"].predict(xgboost.DMatrix(np.array([[x.get(f, train.NONE) for f in kept["feats"]] for x in xs],
                                                          dtype="float32")), output_margin=True)
        self.assertGreater(len({round(float(w), 4) for w in want}), 5)
        for x, w in zip(xs, want):
            self.assertAlmostEqual(gbm.raw(json.loads(json.dumps(m)), x), float(w), 5)

    def test_noise_is_not_called_better(self):
        decisions(self.con, rule=False)
        st = train.run(self.con, how="gbm", log=quiet)
        self.assertFalse(st and st["test"]["bolji"])

    def test_not_better_than_a_score_that_works(self):
        decisions(self.con, score_works=True)
        self.assertFalse(train.run(self.con, how="gbm", log=quiet)["test"]["bolji"])

    def test_too_little_data_is_said(self):
        decisions(self.con, days=20)
        said = []
        self.assertIsNone(train.run(self.con, how="gbm", log=said.append))
        self.assertIn("premalo podataka", said[-1])
        self.assertFalse(os.path.exists(infer.path()))

    def test_nothing_from_the_judged_days_is_learned(self):
        decisions(self.con)
        learned, judged, _src = train.parts(self.con)
        start = min(r["ts"] for r in judged)
        self.assertLessEqual(max(r["closed_ts"] for r in learned), start)
        self.assertLessEqual(max(r["ts"] for r in learned) + data.WAIT_S, start)

    def in_trial(self, trained_day, **k):
        train._save({"model": self.model(), "trained_ts": T0 + trained_day * D, "perp_src": "binance", "passed": False, **k})

    def test_only_later_days_pass_it(self):
        decisions(self.con)
        for trained_day, passed in ((60, False), (30, True), (55, False)):   # no, enough and too few later days
            self.in_trial(trained_day, passed=not passed)
            st = train.check(self.con, log=quiet)
            self.assertIs(st["passed"], passed)
            self.assertIs(bool(st.get("trial")), passed)                     # too few days: no verdict yet

    def test_the_trial_has_one_verdict(self):
        """Useless on the first days, then right: later days do not give it another chance."""
        decisions(self.con)
        self.in_trial(20)
        self.con.execute("UPDATE ml_shadow SET ret=-ret WHERE ts<?", (T0 + 36 * D,))
        first = json.loads(json.dumps(train.check(self.con, log=quiet)))
        self.assertFalse(first["passed"])
        self.assertEqual((first["trial"]["dana"], first["trial"]["do"] // D), (14, T0 // D + 33))
        self.con.execute("UPDATE ml_shadow SET ret=ABS(ret) WHERE ts<?", (T0 + 36 * D,))
        self.assertEqual(train.check(self.con, log=quiet), first)

    def test_the_window_of_the_trial_does_not_grow(self):
        decisions(self.con)
        rs = [r for r in data.rows(self.con) if r["ts"] > T0 + 20 * D]
        window = train.trial_window(rs)
        self.assertEqual(train.trial_window(rs[:len(window) + 50]), window)
        self.assertIsNone(train.trial_window(rs[:len(window)]))

    def test_later_days_can_only_take_the_pass_away(self):
        decisions(self.con)
        self.in_trial(20)
        self.assertTrue(train.check(self.con, log=quiet)["passed"])
        self.assertTrue(train.check(self.con, log=quiet)["passed"])          # still good on the newest days
        self.con.execute("UPDATE ml_shadow SET ret=-ret WHERE ts>?", (T0 + 40 * D,))
        self.assertFalse(train.check(self.con, log=quiet)["passed"])
        self.con.execute("UPDATE ml_shadow SET ret=-ret WHERE ts>?", (T0 + 40 * D,))
        self.assertFalse(train.check(self.con, log=quiet)["passed"])         # for good

    def test_decisions_without_a_result_are_counted(self):
        decisions(self.con)
        self.con.execute("UPDATE ml_shadow SET ret=NULL WHERE token='T3' AND ts>?", (T0 + 20 * D,))
        self.in_trial(20)
        said = []
        c = train.check(self.con, log=said.append)["trial"]
        self.assertEqual(c["bez_ishoda"]["sve"], 14)
        self.assertLess(c["bez_ishoda"]["model"], 14)
        self.assertIn("bez ishoda (token ostao bez cijene) 14", said[-1])

    def test_both_trainers_get_one_decision_a_token_a_day(self):
        decisions(self.con)
        learned = train.parts(self.con)[0]
        n = train.size(learned)
        self.assertEqual(n["odluka"], n["token_dana"])
        with mock.patch.dict(train.CFG, {"max_rows": 100}):
            self.assertEqual(train.parts(self.con)[0], learned[-100:])

    def test_a_model_in_trial_is_not_replaced_unasked(self):
        decisions(self.con)
        self.in_trial(30)
        self.assertIsNone(train.run(self.con, how="gbm", log=quiet))

    def model(self):
        """rsi <= 45 is a win"""
        return {"feats": ["ta_rsi"], "edges": {"ta_rsi": [45.0]}, "base": 0.0, "lr": 1.0,
                "trees": [{"f": 0, "t": 0, "l": {"v": 1.0}, "r": {"v": -1.0}}]}


@unittest.skipUnless(technical.available(), "talipp is not installed")
class Rebuilt(Files):
    def test_old_decisions_from_stored_candles(self):
        mid, makro = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        self.addCleanup(mid.close)
        self.addCleanup(makro.close)
        mid.execute("CREATE TABLE c1h (token TEXT, ts INTEGER, c REAL)")
        r, px, bars = random.Random(1), 1e-4, []
        for i in range(120):
            px *= math.exp(r.gauss(0, 0.03))
            bars.append((T0 + i * H, px))
        mid.executemany("INSERT INTO c1h VALUES ('AAA',?,?)", bars)
        ts = T0 + 100 * H + 900
        for t in (ts, T0 + 100 * H + 60, T0 + 5 * H):                        # the last: no average yet, nothing known
            self.shadow_row("AAA", t, ret=0.1, closed=t + H)
        self.shadow_row("AAA", ts, ret=0.1, closed=ts + H, profil="skalp")
        rows = data.history(self.con, mid, makro, "binance", 1 << 40)
        want = {s.ts: s for s in technical.series(bars[:100], H)}
        self.assertEqual([(x["ts"], x["features"]) for x in rows],
                         [(T0 + 100 * H + 60, features.build(want[T0 + 99 * H])),       # that candle was not stored yet
                          (ts, features.build(want[T0 + 100 * H]))])
        self.assertEqual(data.history(self.con, mid, makro, "binance", T0), [])


class Switch(Files):
    PRIO = {t: {"mint": t, "score": s, "parts": {}} for t, s in (("AAA", 30), ("BBB", 20), ("CCC", 10))}
    REAL = "pravi"

    def setUp(self):
        super().setUp()
        for p in (mock.patch("trade.settings.LEAGUE_USER", self.REAL), mock.patch("veliki.ucenik.real_on", lambda: False)):
            p.start()
            self.addCleanup(p.stop)

    def stored(self, passed=True):
        train._save({"model": Trained.model(self), "trained_ts": 1, "perp_src": "binance", "passed": passed})
        infer._LIVE["ts"] = None

    def tried(self, *users):
        """What veliki/live.tick does: the order of the score, then the model's for the demo."""
        toks = prioritet.order(["CCC", "XXX", "BBB", "AAA"], self.PRIO)
        self.assertEqual(toks, ["AAA", "BBB", "CCC", "XXX"])
        lst, univ = live._model_order(toks, toks, ["demo", *users], int(time.time()))
        return "".join(t[0] for t in lst), "".join(t[0] for t in univ)

    def test_off_the_model_is_not_even_read(self):
        self.stored()
        with mock.patch.dict(os.environ), mock.patch.object(infer, "live", side_effect=AssertionError), \
                mock.patch.object(shadow, "snapshot", side_effect=AssertionError):
            os.environ.pop("ML_OCJENA", None)
            self.assertEqual(self.tried(), ("ABCX", "ABCX"))

    def switched_on(self):
        now = int(time.time())
        self.signals(AAA=signals(now - 600, rsi=70.0), CCC=signals(now - 600, rsi=30.0)).close()
        p = mock.patch.dict(os.environ, {"ML_OCJENA": "1"})
        p.start()
        self.addCleanup(p.stop)

    def test_on_it_needs_a_model_that_passed(self):
        self.switched_on()
        self.assertEqual(self.tried(), ("ABCX", "ABCX"))                      # no model
        self.stored(passed=False)
        self.assertEqual(self.tried(), ("ABCX", "ABCX"))
        self.stored()
        self.assertEqual(self.tried(), ("CBAX", "CBAX"))                      # BBB has no signals
        with mock.patch.object(shadow, "snapshot", side_effect=RuntimeError), mock.patch("builtins.print"):
            self.assertEqual(self.tried(), ("ABCX", "ABCX"))

    def test_real_money_keeps_the_order_of_the_score(self):
        """The daily rule walks one list for all accounts: unchanged while one of them is real."""
        self.switched_on()
        self.stored()
        self.assertEqual(self.tried(self.REAL), ("CBAX", "ABCX"))
        with mock.patch("veliki.ucenik.real_on", lambda: True):
            self.assertEqual(self.tried(), ("CBAX", "ABCX"))

    def test_the_ranking_of_real_entries_is_made_before_the_model(self):
        import inspect
        src = inspect.getsource(live.tick)
        self.assertLess(src.index("real_rank = {t: k for k, t in enumerate(prioritet.order(lst, pr, real=True))}"),
                        src.index("_model_order("))


class Book(sj._Base):
    """The shadow book itself: the same rows with the module, without it and with it broken."""

    def setUp(self):
        super().setUp()
        sjena.reset()
        self.addCleanup(sjena.reset)
        live.ensure(self.lg)

    def rows(self):
        sjena.reset()
        self.lg.execute("DROP TABLE IF EXISTS veliki_sjena")
        q = (1.0e-4, 2_000_000.0, "https://dexscreener.com/solana/raydium", 5e7, "MID")
        n = sjena.consider(self.lg, sj.tok(1), q, self.now, sj.Z, None, {"score": 12.5})
        self.assertEqual(n, len(sjena.PROFILES))
        return [r[1:] for r in map(tuple, self.lg.execute("SELECT * FROM veliki_sjena ORDER BY id"))]

    def test_the_book_is_the_same(self):
        with mock.patch.object(shadow, "attach", return_value=False):
            without = self.rows()
        self.assertEqual(self.rows(), without)
        self.assertEqual(tuple(self.lg.execute("SELECT token, ts, score FROM ml_shadow").fetchone()),
                         (sj.tok(1), int(self.now), 12.5))
        with mock.patch.object(shadow, "snapshot", side_effect=RuntimeError), mock.patch("builtins.print"):
            self.assertEqual(self.rows(), without)


if __name__ == "__main__":
    unittest.main()
