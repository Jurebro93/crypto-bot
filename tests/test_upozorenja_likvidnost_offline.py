"""UPOZORENJA, liquidity (22.12.2026.): upozorenja/likvidnost.py and the pool column of the midcap collector.

    * the rule: a withdrawal is found, a price fall alone is not (each kind of pool), nor one bad reading, a slow
      slide, a change of pool, old data or too few readings
    * the step: only followed tokens, only falls that began after the follow, one alert a token a day, the reason,
      nothing from a smaller pool, no write lock on league.db when there is nothing to write, every source may be gone
    * the collector writes which pool a snapshot came from, one row per change, also while tokens.pool stands still

Offline: temporary databases, no network."""
import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import upozorenja  # noqa: E402
from league import store as lstore  # noqa: E402
from upozorenja import likvidnost as L, store as US  # noqa: E402
from veliki import midcap  # noqa: E402

NOW, H, MIN = 1_797_000_000, 3600, 60
A = "MidA" + "a" * 36 + "pump"
B = "MidB" + "b" * 36 + "pump"


def niz(fn, now=NOW, sati=3.5, pool="P1"):
    """Readings every 90 s up to now; fn(minutes before now) -> (price, liquidity[, pool])."""
    out = []
    for k in range(int(sati * H / 90), -1, -1):
        r = fn(k * 1.5)
        out.append((now - k * 90, r[0], r[1], r[2] if len(r) > 2 else pool))
    return out


def sum_(p, rs=1.0, a=0.5):
    """Liquidity of a pool at price p (1 = the old price) with the part rs of it left."""
    return 400_000 * rs * p ** a


class Rule(unittest.TestCase):
    def test_a_withdrawal_at_a_steady_price(self):
        d = L.ocijeni(niz(lambda m: (1.0, sum_(1, 0.4 if m <= 20 else 1))), NOW)
        self.assertEqual((d["liq_prije"], d["liq_sada"], d["pool"]), (400_000, 160_000, "P1"))
        self.assertAlmostEqual(d["ostalo"], 0.4)
        self.assertAlmostEqual(NOW - d["pad_ts"], 20 * MIN, delta=90)

    def test_a_price_fall_alone_is_never_an_alert(self):
        for p in (0.9, 0.6, 0.4, 0.2, 0.05, 0.01):
            for a in (0.5, 0.75, 1.0):                  # constant product ... the safe bound of a concentrated pool
                fn = lambda m, p=p, a=a: (p, sum_(p, 1, a)) if m <= 30 else (1.0, 400_000)
                d = L.ocijeni(niz(fn), NOW, kp=False)
                if p ** a > L.PRAZNO:
                    self.assertIsNone(d, (p, a))
                else:                                   # almost empty: reported, and marked as "cannot be told apart"
                    self.assertTrue(d["prazno"], (p, a))
            fn = lambda m, p=p: (p, sum_(p)) if m <= 30 else (1.0, 400_000)
            self.assertIsNone(L.ocijeni(niz(fn), NOW, kp=True), p)

    def test_concentrated_pool_value_never_falls_faster_than_the_price(self):
        """The bound itself, on the pool's own formula: value / price only grows while the price falls."""
        def value(p, a, b):                             # liquidity 1 between the prices a and b, in the quote coin
            q = min(max(p, a), b)
            return p * (1 / q ** 0.5 - 1 / b ** 0.5) + (q ** 0.5 - a ** 0.5)
        for a, b in ((0.5, 2.0), (0.9, 1.1), (1.0, 4.0), (0.01, 100.0)):
            for p0 in (0.3, 0.95, 1.0, 1.5, 3.0):
                for f in (0.99, 0.7, 0.4, 0.1):
                    self.assertGreaterEqual(value(p0 * f, a, b) / value(p0, a, b) + 1e-9, f, (a, b, p0, f))

    def test_withdrawal_and_price_fall_together_are_separated(self):
        fn = lambda m: (0.6, sum_(0.6, 0.6)) if m <= 30 else (1.0, 400_000)
        d = L.ocijeni(niz(fn), NOW, kp=True)
        self.assertAlmostEqual(d["ostalo"], 0.6, places=3)
        self.assertAlmostEqual(d["cijena_sada"] / d["cijena_prije"], 0.6)
        # the same readings in a pool whose kind we do not know: the price could explain more of it, so no alert
        self.assertIsNone(L.ocijeni(niz(fn), NOW, kp=False))

    def test_a_withdrawal_with_a_price_crash(self):
        """The usual rug. The price alone explains it only while we do not know the kind of the pool."""
        for left, p, safe in ((0.1, 0.02, True), (0.01, 0.0001, True), (0.3, 0.2, False), (0.4, 0.3, False), (0.5, 0.5, False)):
            rows = niz(lambda m: (p, sum_(p, left)) if m <= 20 else (1.0, 400_000))
            d = L.ocijeni(rows, NOW, kp=True)
            self.assertFalse(d["prazno"])
            self.assertAlmostEqual(d["ostalo"], left, places=3)
            d = L.ocijeni(rows, NOW, kp=False)
            self.assertEqual(bool(d and d["prazno"]), safe, (left, p))

    def test_the_time_of_the_fall_must_be_known(self):
        rows = niz(lambda m: (1.0, 100_000 if m <= 106 else 400_000), sati=4)
        self.assertIsNone(L.ocijeni([r for r in rows if not 11 * MIN < NOW - r[0] < 106 * MIN], NOW))    # no readings
        back = lambda m: (1.0, 400_000) if m >= 150 else (1.0, 90_000, "P2") if m > 12 else (1.0, 150_000)
        self.assertIsNone(L.ocijeni(niz(back, sati=5), NOW))                     # another pool was read meanwhile
        slide = lambda m: (1.0, 400_000 * (1 - 0.5 * min(1, max(0, 180 - m) / 168)), "P2" if 12 < m < 110 else "P1")
        self.assertIsNone(L.ocijeni(niz(slide, sati=5), NOW))
        rows = niz(lambda m: (1.0, 100_000 if m <= 20 else 400_000))
        d = L.ocijeni([r for r in rows if not 20 * MIN < NOW - r[0] < 35 * MIN], NOW)                    # a short gap
        self.assertTrue(14 * MIN < d["pad_ts"] - d["prije_ts"] <= L.RUPA_S)

    def test_a_price_rise_is_not_held_against_the_pool(self):
        self.assertIsNone(L.ocijeni(niz(lambda m: (6.0 if m <= 30 else 1.0, 400_000)), NOW, kp=True))

    def test_a_drained_pool_and_missing_values(self):
        self.assertEqual(L.ocijeni(niz(lambda m: (1.0, 0 if m <= 20 else 400_000)), NOW)["liq_sada"], 0)
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, None if m <= 20 else 400_000)), NOW))
        self.assertIsNone(L.ocijeni(niz(lambda m: (None if m <= 20 else 1.0, 1000)), NOW))
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 0)), NOW))
        self.assertIsNone(L.ocijeni([], NOW))

    def test_one_bad_reading_or_a_short_one_is_nothing(self):
        for bad in ((0,), (1.5,), (0, 1.5, 3), (60,)):
            self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 1_000 if m in bad else 400_000)), NOW), bad)
        # and one good reading among the newest holds it back
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 400_000 if m > 20 or m == 3 else 100_000)), NOW))

    def test_a_fall_that_recovered_and_a_slow_slide(self):
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 100_000 if 15 <= m <= 45 else 400_000)), NOW))
        # to a third over 24 hours: at no moment sudden
        for h in range(0, 24):
            fn = lambda m, h=h: (1.0, 400_000 * (1 / 3) ** (min(24, max(0, h - m / 60)) / 24))
            self.assertIsNone(L.ocijeni(niz(fn), NOW), h)

    def test_another_pool_is_never_compared(self):
        # moved to a smaller pool, and back and forth between two
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 90_000, "P2") if m <= 60 else (1.0, 400_000, "P1")), NOW))
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 90_000, "P2") if m <= 5 else (1.0, 400_000, "P1")), NOW))
        flap = lambda m: (1.0, 90_000, "P2") if 20 < m and int(m) % 4 == 0 else (1.0, 400_000, "P1")
        self.assertIsNone(L.ocijeni(niz(flap), NOW))
        # a real fall of the pool is still seen when another pool was read now and then before it
        real = lambda m: (1.0, 100_000, "P1") if m <= 20 else flap(m)
        self.assertEqual(L.ocijeni(niz(real), NOW)["liq_prije"], 400_000)
        self.assertIsNone(L.ocijeni(niz(lambda m: (1.0, 100_000 if m <= 20 else 400_000, None)), NOW))

    def test_old_or_thin_data(self):
        fall = lambda m: (1.0, 100_000 if m <= 20 else 400_000)
        rows = niz(fall)
        self.assertIsNotNone(L.ocijeni(rows, NOW + 9 * MIN))
        self.assertIsNone(L.ocijeni(rows, NOW + 11 * MIN))                       # the collector stands still
        self.assertIsNone(L.ocijeni(rows[-25:], NOW))                            # hardly any level before
        self.assertIsNone(L.ocijeni([r for r in rows if r[0] < NOW - 20 * MIN or r[0] == NOW], NOW))   # one reading after a gap


class Step(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.old = lstore.DB
        lstore.DB = os.path.join(self.d, "league.db")
        self.mid, self.hype = os.path.join(self.d, "midcap.db"), os.path.join(self.d, "hype.db")
        p = mock.patch.dict(os.environ, {"UPOZORENJA": "1", "OBAVIJESTI_CENTAR": "off", "MIDCAP_DB": self.mid, "HYPE_DB": self.hype,
                                         "ZAPIS_DB": os.path.join(self.d, "zapis.db"),
                                         "RASPON_DB": os.path.join(self.d, "raspon.db")})
        p.start()
        self.addCleanup(p.stop)
        self.reset()
        self.con = lstore.connect(lstore.DB)
        US.ensure(self.con)

    def tearDown(self):
        self.con.close()
        lstore.DB = self.old

    def reset(self):
        L._OD["mint"] = ""
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0

    def follow(self, mint, ts, user="Ana"):
        US.ukljuci(self.con, user, mint, "X", ts)
        self.con.commit()

    def token(self, mint, tid, rows, vrsta="raydium", pool="P1"):
        con = midcap.connect(self.mid)
        con.execute("INSERT OR REPLACE INTO tokens (mint, id, symbol, pool, member) VALUES (?,?,?,?,1)",
                    (mint, tid, "S%d" % tid, pool))
        con.executemany("INSERT OR REPLACE INTO snap (id, ts, px, liq) VALUES (?,?,?,?)", [(tid, t, p, q) for t, p, q, _ in rows])
        last = None
        for t, _p, _q, pl in rows:
            if pl != last:
                con.execute("INSERT OR REPLACE INTO snap_pool VALUES (?,?,?,?)", (tid, t, pl or "", vrsta))
                last = pl
        con.commit()
        con.close()

    def tick(self, now=NOW):
        self.reset()
        with contextlib.redirect_stdout(io.StringIO()):
            return (upozorenja.tick(self.con, now) or {}).get("likvidnost")

    def events(self):
        return [dict(r) for r in self.con.execute("SELECT * FROM upoz_likv ORDER BY ts, mint")]

    FALL = staticmethod(lambda m: (1.0, 100_000 if m <= 20 else 400_000))

    def test_an_alert_with_what_was_measured(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        self.assertEqual(self.tick(), 1)
        e, = self.events()
        self.assertEqual((e["mint"], e["simbol"], e["ts"], e["pool"], e["liq_prije"], e["liq_sada"], e["razlog"]),
                         (A, "S1", NOW, "P1", 400_000, 100_000, "nepoznato"))
        self.assertEqual(US.padovi(self.con, A, NOW - 5 * H)[0]["liq_sada"], 100_000)
        self.assertEqual(US.padovi(self.con, A, NOW), [])

    def test_only_followed_tokens_and_only_falls_after_the_follow(self):
        self.token(A, 1, niz(self.FALL))
        self.assertEqual(self.tick(), 0)
        self.follow(A, NOW - 10 * MIN)                                           # after the fall
        self.assertEqual(self.tick(), 0)
        self.follow(A, NOW - 5 * H, "Iva")                                       # somebody was there before it
        self.assertEqual(self.tick(), 1)
        US.iskljuci(self.con, "Iva", A, NOW)
        self.con.commit()

    def test_one_alert_a_token_in_a_day(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        self.assertEqual([self.tick(NOW), self.tick(NOW + 5 * MIN)], [1, 0])
        for later, want in ((8 * H, 0), (25 * H, 1)):
            t = NOW + later
            self.token(A, 1, niz(lambda m: (1.0, 20_000 if m <= 20 else 100_000), now=t))
            self.assertEqual(self.tick(t), want, later)
        self.assertEqual(len(self.events()), 2)

    def test_the_kind_of_pool_is_used_only_when_we_know_it(self):
        both = niz(lambda m: (0.6, sum_(0.6, 0.6)) if m <= 30 else (1.0, 400_000))
        kinds = (("pumpswap", 1), ("raydium", 1), ("raydium:CPMM", 1), ("raydium:CLMM", 0), ("meteora:DLMM", 0),
                 ("meteora:DYN2", 0), ("orca:wp", 0), ("", 0))
        for tid, (vrsta, want) in enumerate(kinds, 1):
            m = f"Kind{tid}" + "k" * 35 + "pump"
            self.follow(m, NOW - 5 * H)
            self.token(m, tid, both, vrsta=vrsta)
            self.assertEqual(self.tick(), want, vrsta)
        # the same pool seen once with another label: we are not sure, so the safe bound
        m = "Kind9" + "k" * 35 + "pump"
        self.follow(m, NOW - 5 * H)
        self.token(m, 9, both, vrsta="raydium")
        con = midcap.connect(self.mid)
        con.execute("INSERT INTO snap_pool VALUES (9,?,'P1','raydium:CLMM')", (NOW - 7000,))
        con.commit()
        con.close()
        self.assertEqual(self.tick(), 0)

    def test_an_almost_empty_pool_of_an_unknown_kind_says_so(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(lambda m: (0.02, sum_(0.02, 0.1)) if m <= 20 else (1.0, 400_000)), vrsta="meteora:DYN2")
        self.assertEqual(self.tick(), 1)
        self.assertEqual(self.events()[0]["razlog"], "cijena_mozda")

    def trades(self, rows):
        hc = sqlite3.connect(self.hype)
        hc.execute("CREATE TABLE IF NOT EXISTS chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL, "
                   "PRIMARY KEY (sig, mint))")
        hc.execute("DELETE FROM chain_trades")
        hc.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,1)", [(f"s{i}", *r) for i, r in enumerate(rows)])
        hc.commit()
        hc.close()

    def test_the_reason(self):
        t = NOW - 20 * MIN
        price = lambda m: (0.7, 100_000) if m <= 20 else (1.0, 400_000)
        two = [("w1", A, "sell", t), ("w1", A, "sell", t + 5), ("w2", A, "sell", t + 60)]
        cases = ((self.FALL, two, ("novcanici", 2)),
                 (price, two, ("novcanici", 2)),
                 (price, two[:2], ("cijena", None)),                              # one wallet, twice
                 (self.FALL, two[:2], ("nepoznato", None)),
                 (self.FALL, two + [("w3", A, "buy", t), ("w4", A, "buy", t)], ("nepoznato", None)),   # as many bought
                 (self.FALL, [(w, B, s, x) for w, _m, s, x in two], ("nepoznato", None)),              # another token
                 (self.FALL, [(w, m, s, x - 3 * H) for w, m, s, x in two], ("nepoznato", None)))       # long before
        self.follow(A, NOW - 5 * H)
        for i, (fn, rows, want) in enumerate(cases):
            self.con.execute("DELETE FROM upoz_likv")
            self.con.commit()
            self.trades(rows)
            self.token(A, 1, niz(fn))
            self.assertEqual(self.tick(), 1, i)
            e, = self.events()
            self.assertEqual((e["razlog"], e["razlog_n"]), want, i)

    def zapis(self, liq=None, kind="all", ts=NOW - 2 * H, staro=()):
        rec = {A: {"now": {"liq": liq, "liq_kind": kind, "liq_ts": ts, "staro": list(staro)}}} if liq else {}
        return mock.patch("tokenstranice.podaci.zapisi_of", return_value=rec)

    def test_only_a_clearly_small_pool_is_skipped(self):
        """The other source is often larger for the token's main (or only) pool: "larger" alone silences nothing."""
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        for kw, want, omjer in ((dict(liq=410_000), 1, 1.02), (dict(liq=900_000), 1, 2.25), (dict(liq=2_000_000), 0, None),
                                (dict(liq=2_000_000, staro=["liq"]), 1, None), (dict(liq=200_000), 1, 0.5),
                                (dict(liq=2_000_000, kind="pool"), 1, None), ({}, 1, None)):
            self.con.execute("DELETE FROM upoz_likv")
            self.con.commit()
            with self.zapis(**kw):
                self.assertEqual(self.tick(), want, kw)
                self.assertEqual(L.nepraceni((A, B), NOW), set() if want else {A}, kw)
            if want:
                self.assertEqual(self.events()[0]["svi_omjer"], omjer, kw)

    def test_a_figure_from_before_a_fall_does_not_make_the_pool_small(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(lambda m: (1.0, 20_000 if m <= 20 else 100_000 if m <= 240 else 400_000), sati=8))
        with self.zapis(liq=410_000, ts=NOW - 6 * H):                            # 20x the level now, 1x the level then
            self.assertEqual(L.nepraceni((A,), NOW), set())
            self.assertEqual(self.tick(), 1)

    def test_skipped_followed_tokens_are_logged_once(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        lines = []
        with mock.patch.dict(L._LOG, {"manji": 0}), self.zapis(liq=2_000_000):
            for _ in range(2):
                self.assertEqual(L.pripremi(self.con, NOW, log=lambda x, **k: lines.append(x)), ([], True))
        self.assertEqual(len(lines), 1)
        self.assertIn("1 od 1 praćenih tokena preskačemo", lines[0])

    def test_a_new_follower_is_not_bound_by_somebody_elses_alert(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        self.assertEqual(self.tick(), 1)
        self.follow(A, NOW + H, "Iva")
        self.token(A, 1, niz(lambda m: (1.0, 100_000), now=NOW + H))
        self.assertEqual(self.tick(NOW + H), 0)                                  # Iva never gets the fall before her
        t = NOW + 8 * H
        self.token(A, 1, niz(lambda m: (1.0, 20_000 if m <= 20 else 100_000), now=t))
        self.assertEqual([self.tick(t), self.tick(t + 5 * MIN)], [1, 0])
        self.assertEqual([e["ts"] for e in US.padovi(self.con, A, NOW + H)], [t])
        self.assertEqual([e["ts"] for e in US.padovi(self.con, A, NOW - 5 * H)], [NOW])   # Ana: one in 24 hours
        t = NOW + 25 * H                                                         # and Iva's did not use up Ana's day
        self.token(A, 1, niz(lambda m: (1.0, 5_000 if m <= 20 else 20_000), now=t))
        self.assertEqual(self.tick(t), 1)
        self.assertEqual([e["ts"] for e in US.padovi(self.con, A, NOW - 5 * H)], [t, NOW])
        self.assertEqual([e["ts"] for e in US.padovi(self.con, A, NOW + H)], [NOW + 8 * H])

    def test_off_and_on_again_sees_the_next_fall_but_not_the_old_one(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        self.assertEqual(self.tick(), 1)
        US.iskljuci(self.con, "Ana", A, NOW + 10 * MIN)
        self.follow(A, NOW + 11 * MIN)
        self.token(A, 1, niz(lambda m: (1.0, 100_000 if m <= 35 else 400_000), now=NOW + 15 * MIN))
        self.assertEqual(self.tick(NOW + 15 * MIN), 0)
        # two hours later most of the 3 hours before are still from the first fall: only newer readings count
        t = NOW + 2 * H
        self.token(A, 1, niz(lambda m: (1.0, 20_000 if m <= 20 else 100_000 if m <= 140 else 400_000), now=t))
        self.assertEqual(self.tick(t), 1)
        self.assertEqual([(e["ts"], e["liq_prije"]) for e in US.padovi(self.con, A, NOW + 11 * MIN)], [(t, 100_000)])

    def test_a_follow_between_the_last_normal_and_the_first_low_reading(self):
        rows = [r for r in niz(self.FALL) if not 20 * MIN < NOW - r[0] < 35 * MIN]
        self.token(A, 1, rows)
        self.follow(A, NOW - 25 * MIN)                                           # it may have fallen before this
        self.assertEqual(self.tick(), 0)
        self.follow(A, NOW - 40 * MIN, "Iva")
        self.assertEqual(self.tick(), 1)
        self.assertEqual(US.padovi(self.con, A, NOW - 25 * MIN), [])
        self.assertEqual(len(US.padovi(self.con, A, NOW - 40 * MIN)), 1)

    def test_a_pass_the_range_step_used_up_is_tried_again_in_a_minute(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(self.FALL))
        self.reset()
        real, plus, ranges = time.monotonic, [1000.0], []

        def slow(con, now, rok=None):
            ranges.append(now)
            plus[0] += 1.7
            return 0
        out = io.StringIO()
        with mock.patch.object(time, "monotonic", lambda: real() + plus[0]), contextlib.redirect_stdout(out), \
                mock.patch("upozorenja.raspon.tick_raspon", slow):
            self.assertEqual(upozorenja.tick(self.con, NOW)["likvidnost"], 0)
            self.assertIn("nije bilo vremena", out.getvalue())
            plus[0] += 30
            self.assertNotIn("likvidnost", upozorenja.tick(self.con, NOW + 30))
            plus[0] += 31
            self.assertEqual(upozorenja.tick(self.con, NOW + 60), {"likvidnost": 1})
        self.assertEqual(ranges, [NOW])

    def test_no_write_lock_when_there_is_nothing_to_write(self):
        self.follow(A, NOW - 5 * H)
        self.token(A, 1, niz(lambda m: (1.0, 400_000)))
        with mock.patch.object(upozorenja, "KORACI", (("likvidnost", 300),)):
            other = sqlite3.connect(lstore.DB)
            other.execute("BEGIN IMMEDIATE")                                     # a form is writing meanwhile
            t0 = time.monotonic()
            self.assertEqual(self.tick(), 0)
            self.assertLess(time.monotonic() - t0, 1.0)
            other.rollback()
            other.close()
            seen = []
            with mock.patch.object(L, "pripremi", side_effect=lambda con, now, rok=None: seen.append(con.in_transaction) or ([], True)):
                self.tick()
            self.assertEqual(seen, [False])

    def test_missing_sources_are_quiet(self):
        self.follow(A, NOW - 5 * H)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(self.tick(), 0)                                     # no midcap.db
            self.token(A, 1, niz(self.FALL))
            con = sqlite3.connect(self.mid)
            con.execute("DROP TABLE snap_pool")                                  # the collector has not run since the update
            con.commit()
            con.close()
            self.assertEqual(self.tick(), 0)
        self.assertEqual(err.getvalue(), "")
        self.assertIsNone(L.pool_sada(A))

    def test_a_table_added_to_a_database_that_has_the_older_ones(self):
        self.con.execute("DROP TABLE upoz_likv")
        self.con.commit()
        self.assertEqual(US.padovi(self.con, A, 0), [])
        self.follow(A, NOW - 5 * H)
        self.assertTrue(US.has(self.con, "upoz_likv"))
        self.assertEqual([r[0] for r in US.prati(self.con, "Ana")], [A])

    def test_a_pass_without_time_goes_on_with_the_next_token(self):
        for tid, m in ((1, A), (2, B)):
            self.follow(m, NOW - 5 * H)
            self.token(m, tid, niz(self.FALL))
        clock = iter([0.0, 10.0])
        with mock.patch.object(L.time, "monotonic", side_effect=lambda: next(clock)):
            first, whole = L.pripremi(self.con, NOW, rok=5.0)
        self.assertEqual(([r[0] for r in first], whole), ([A], False))
        second, whole = L.pripremi(self.con, NOW)
        self.assertEqual(([r[0] for r in second], whole), ([B, A], True))

    def test_cost_of_a_pass(self):
        """20 followed tokens in a table of 14 days of snapshots: far inside the budget of the pass."""
        con = midcap.connect(self.mid)
        for tid in range(1, 21):
            m = f"Many{tid:02d}" + "m" * 34 + "pump"
            self.follow(m, NOW - 5 * H, f"u{tid % 3}")
            con.execute("INSERT INTO tokens (mint, id, symbol, member) VALUES (?,?,?,1)", (m, tid, "M"))
            con.execute("INSERT INTO snap_pool VALUES (?,?,'P1','raydium')", (tid, NOW - 14 * 86400))
            con.executemany("INSERT INTO snap (id, ts, px, liq) VALUES (?,?,1,400000)",
                            ((tid, NOW - k * 90) for k in range(14 * 960)))
        con.commit()
        con.close()
        t0 = time.monotonic()
        self.assertEqual(L.pripremi(self.con, NOW), ([], True))
        self.assertLess(time.monotonic() - t0, 1.0)


def pair(mint, pool, liq, mcap=12_000_000, px=0.012, vol=900_000):
    return {"chainId": "solana", "dexId": "raydium", "pairAddress": pool, "baseToken": {"address": mint, "symbol": "MIDA",
            "name": "Mida"}, "priceUsd": str(px), "marketCap": mcap, "fdv": mcap, "liquidity": {"usd": liq},
            "volume": {"h24": vol}, "pairCreatedAt": (NOW - 90 * 86400) * 1000}


class Collector(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.pairs = []
        p = mock.patch.dict(midcap.FETCH, {"dex_tokens": lambda mints: self.pairs}, clear=True)
        p.start()
        self.addCleanup(p.stop)
        for name, ret in (("_archived", frozenset()), ("_curve", ())):
            q = mock.patch.object(midcap, name, return_value=ret)
            q.start()
            self.addCleanup(q.stop)
        self.con = midcap.connect(os.path.join(self.d, "midcap.db"))
        self.addCleanup(self.con.close)
        self.c = dict(midcap.config(), min_liq=25_000)

    def snap(self, now, *pairs, cand=None):
        self.pairs = list(pairs)
        return midcap.snapshot(self.con, self.c, now, cand, log=lambda *a: None)

    def pools(self):
        return [(t - NOW, p) for t, p in self.con.execute("SELECT ts, pool FROM snap_pool ORDER BY ts")]

    def test_one_row_per_change_also_in_the_grace(self):
        self.assertEqual(self.snap(NOW, pair(A, "P1", 400_000), cand={A: {"dex": 1}})["snaps"], 1)
        self.snap(NOW + 90, pair(A, "P1", 390_000))
        self.snap(NOW + 180, pair(A, "P2", 90_000))
        self.snap(NOW + 270, pair(A, "P1", 400_000))
        self.assertEqual(self.pools(), [(0, "P1"), (180, "P2"), (270, "P1")])
        # under the collector's own floor the token waits out its grace: tokens.pool stands still, the snaps go on
        self.snap(NOW + 360, pair(A, "P3", 9_000))
        self.assertEqual(self.con.execute("SELECT pool FROM tokens").fetchone()[0], "P1")
        self.assertEqual(self.pools()[-1], (360, "P3"))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM snap").fetchone()[0], 5)

    def test_the_kind_of_the_pool_is_stored(self):
        for lab, want in ((None, "raydium"), ([], "raydium"), (["CPMM"], "raydium:CPMM"), (["CLMM"], "raydium:CLMM")):
            self.assertEqual(midcap.pool_vrsta(dict(pair(A, "P1", 1), labels=lab)), want)
        self.assertEqual(midcap.pool_vrsta({}), "")
        self.snap(NOW, dict(pair(A, "P1", 400_000), labels=["CLMM"]), cand={A: {"dex": 1}})
        self.assertEqual(self.con.execute("SELECT pool, vrsta FROM snap_pool").fetchall()[0][:], ("P1", "raydium:CLMM"))

    def test_a_failing_pool_table_never_costs_the_snapshots(self):
        self.con.execute("DROP TABLE snap_pool")
        self.assertEqual(self.snap(NOW, pair(A, "P1", 400_000), cand={A: {"dex": 1}})["snaps"], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM snap").fetchone()[0], 1)

    def test_prune_keeps_the_pool_of_every_row_that_is_left(self):
        d = 86400
        self.con.executemany("INSERT INTO snap_pool VALUES (1,?,?,'')",
                             [(NOW - 40 * d, "P1"), (NOW - 20 * d, "P2"), (NOW - 3 * d, "P3")])
        self.con.execute("INSERT INTO snap_pool VALUES (2,?,'Q1','')", (NOW - 60 * d,))
        midcap.prune(self.con, self.c, NOW)
        self.assertEqual([r[0] for r in self.con.execute("SELECT pool FROM snap_pool ORDER BY id, ts")], ["P2", "P3", "Q1"])


if __name__ == "__main__":
    unittest.main()
