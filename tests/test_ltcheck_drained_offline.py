"""The token check reads a drained pool the way the tracker does (longtail/check.py, longtail/checkslicni.py), offline.

8.12. (review before the deploy): the tracker reads each live reading by analyze.obs_price (the lower of the pool's
price and the price its FDV implies), so a pool whose liquidity was pulled reads dead in "Latest graduations". The
row's own check link opened a page that said "still alive by the tracker's rule" for the same pool, because the
check's single-pool mirror of pool_fates still took the pool price alone. Covered here:
  * check.pool_fate equals ui.longtailpub.pool_fates for a drained pool (dead) and for a reading without an FDV (the
    price alone, as before);
  * the check's result and headline for that pool, in EN and HR, say dead, never alive, with 0 CoinGecko calls;
  * an earlier graduation without candles whose FDV collapsed is "dead after ..." in the similar examples, not
    "alive at 7 days".
"""
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from longtail import checkslicni as S  # noqa: E402
from longtail import pumpcurve as PC  # noqa: E402
from longtail import store  # noqa: E402
from tests import test_ltcheck_offline as TT  # noqa: E402
from ui import longtailpub as LT  # noqa: E402

NOW = TT.NOW
P0, FDV0 = 4.6e-5, 46_000.0


def addr(tag):
    return PC.b58encode(hashlib.sha256(tag.encode()).digest())


DRAINED, NOFDV, OLD = addr("drained pool"), addr("pool without fdv"), addr("old drained pool")


def mint_of(pool):
    return addr("mint of " + pool)


def net_for(pool, **kw):
    """Solana answers for the pool's mint (a token) and the pool; CoinGecko as the caller says."""
    return TT.Net(accounts={mint_of(pool): TT.mint_acc(), pool: TT.POOL_ACC}, **kw)


def add_pool(con, pool, created, readings):
    """One pump.fun graduation without candles; readings = [(age_h, price, fdv)]."""
    con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pool, mint_of(pool), "DRAINED / SOL", "pumpswap", created, created + 60, P0, FDV0, 12_000,
                 P0, "pump.fun"))
    for age, price, fdv in readings:
        con.execute("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (pool, int(created + age * 3600), age, price, fdv, 0.006, 0, 20_000, 0, 200))


class Drained(TT.Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "survival.db")
        con = store.connect(self.path)
        # the case of 8 Dec: two hours old, the pool price still near the graduation price, the FDV down to 5 $
        add_pool(con, DRAINED, NOW - 2 * 3600, [(0.1, P0 * 1.2, FDV0 * 1.2), (1.0, P0 * 1.1, FDV0 * 1.1),
                                                 (2.0, P0 * 0.96, 5.0)])
        # the same prices without an FDV in the readings: the price alone, as before
        add_pool(con, NOFDV, NOW - 2 * 3600, [(0.1, P0 * 1.2, None), (1.0, P0 * 1.1, None), (2.0, P0 * 0.96, None)])
        # an earlier graduation that never got candles: the FDV collapsed at 3 h, the pool price never moved
        add_pool(con, OLD, NOW - 9 * 86400, [(1.0, P0, FDV0), (3.0, P0, 4.0)]
                 + [(float(h), P0, 4.0) for h in range(12, 181, 12)])
        con.commit()
        con.close()
        os.environ["LONGTAIL_DB"] = self.path
        LT.drop_cache()
        self.con = LT._ro(self.path)
        self.ref = {r["pool"]: r for r in LT.pool_fates(self.con)}

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()
        super().tearDown()

    def test_the_tracker_reads_the_drained_pool_dead(self):
        self.assertEqual(self.ref[DRAINED]["event"], 2.0)
        self.assertIsNone(self.ref[NOFDV]["event"])

    def test_pool_fate_equals_pool_fates_for_a_drained_pool(self):
        for pool in (DRAINED, NOFDV, OLD):
            self.assertEqual(K.pool_fate(self.con, pool), self.ref[pool], pool)

    def test_check_says_dead_like_the_tracker(self):
        net = net_for(DRAINED, cg_err=AssertionError("no CoinGecko call for a database token"))
        res = K.check(pool=DRAINED, con=self.con, now=NOW, client="v", fetch=net)
        self.assertEqual(res["state"], "graduated")
        self.assertTrue(res["in_sample"])
        self.assertEqual(res["calls"]["cg"], 0)
        self.assertEqual(net.cg(), [])
        self.assertTrue(res["fate"]["dead"], res["fate"])
        self.assertEqual(res["fate"]["dead_after_h"], self.ref[DRAINED]["event"])
        for lang in ("en", "hr"):
            head = K.headline(res, lang)
            self.assertIn(K.T[lang]["dead"].split("{")[0], head)
            self.assertNotIn(K.T[lang]["alive"], head)

    def test_a_reading_without_an_fdv_counts_its_price_alone(self):
        res = K.check(pool=NOFDV, con=self.con, now=NOW, client="v", fetch=net_for(NOFDV))
        self.assertEqual(res["state"], "graduated")
        self.assertFalse(res["fate"]["dead"])
        self.assertEqual(res["fate"]["now_x"], 0.96)

    def test_similar_example_without_candles_is_dead_not_alive_at_7_days(self):
        row = LT._q(self.con, "SELECT * FROM pools WHERE pool=?", OLD)[0]
        out = S._outcome(self.con, row)
        self.assertEqual(self.ref[OLD]["event"], 3.0)
        self.assertEqual(out["dead_after_h"], 3.0)
        self.assertFalse(out["alive_7d"])


if __name__ == "__main__":
    unittest.main()
