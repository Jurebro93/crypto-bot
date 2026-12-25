"""SOL CVD (makrosit/cvd.py): the numbers, what is known when, the sources and the shadow multiplier. Offline."""
import json
import random
import sqlite3
import unittest
import urllib.error
from unittest import mock

from makrosit import collect as C
from makrosit import cvd

H = 3600
T0 = 1_797_000_000 // H * H
N = cvd.BASE + cvd.WINDOW + 24
NOW = T0 + N * H + 600


def noise(seed, n=N, last=0.0):
    """n hours of volume 1000 with small random net buying; the last day is moved by `last` of the volume."""
    r = random.Random(seed)
    return [(T0 + k * H, 1000.0, r.gauss(-20, 60) + (1000 * last if k >= n - cvd.WINDOW else 0)) for k in range(n)]


def kline(row):
    hour, vol, net = row
    return [hour * 1000, "60", "61", "59", "60.5", "16", (hour + H) * 1000 - 1, str(vol), 9, "8", str((vol + net) / 2), "0"]


class Net:
    """collect._get replacement; the hosts in `down` refuse."""

    def __init__(self, spot, perp, down=()):
        self.spot, self.perp, self.down, self.seen = spot, perp, down, []

    def __call__(self, url, body=None, headers=None, timeout=10):
        self.seen.append(url)
        if any(d in url for d in self.down):
            raise urllib.error.HTTPError(url, 451, "refused", {}, None)
        q = dict(x.split("=") for x in url.split("?")[1].split("&"))
        n = int(q["limit"])
        if "okx" in url:
            rows = [r for r in reversed(self.perp) if r[0] * 1000 < int(q.get("end", 1 << 60))][:n]
            return json.dumps({"code": "0", "data": [[str(h * 1000), str((v - d) / 2), str((v + d) / 2)]
                                                     for h, v, d in rows]}).encode()
        return json.dumps([kline(r) for r in (self.perp if "fapi" in url else self.spot)[-n:]]).encode()


class Numbers(unittest.TestCase):
    def test_the_four_regimes_and_neutral(self):
        for spot, perp, want in ((1, 1, "accumulation"), (1, -1, "absorption"), (-1, 1, "distribution"),
                                 (-1, -1, "selloff"), (0.1, 3, "neutral"), (3, -0.1, "neutral"), (None, 1, None)):
            self.assertEqual(cvd.classify(spot, perp), want)

    def test_regime_of_a_moved_day(self):
        for a, b, want in ((.2, .2, "accumulation"), (.2, -.2, "absorption"), (-.2, .2, "distribution"),
                           (-.2, -.2, "selloff")):
            spot, perp = noise(1, last=a), noise(2, last=b)
            s = cvd.states(spot, perp)[-1]
            self.assertEqual(s.regime, want)
            self.assertAlmostEqual(s.spot_cvd, sum(r[2] for r in spot[-24:]))
            self.assertAlmostEqual(s.perp, sum(r[2] for r in perp[-24:]) / 24000)
            self.assertEqual(s.ts, T0 + N * H)

    def test_a_past_hour_never_changes(self):
        spot, perp = noise(1, last=.2), noise(2, last=-.2)
        whole = {s.ts: s for s in cvd.states(spot, perp)}
        for cut in (700, 745, 760):
            self.assertEqual(cvd.states(spot[:cut], perp[:cut])[-1], whole[T0 + cut * H])

    def test_a_missing_hour_is_not_filled(self):
        spot, perp = noise(1), noise(2)
        gone = spot[-10][0]
        got = {s.ts for s in cvd.states([r for r in spot if r[0] != gone], perp)}
        self.assertIn(gone, got)                                  # the window that closed just before it
        self.assertFalse(got & {gone + k * H for k in range(1, 11)})

    def test_too_short_a_past_has_no_regime(self):
        s = cvd.states(noise(1)[:400], noise(2)[:400])[-1]
        self.assertIsNone(s.regime)
        self.assertIsNotNone(s.spot)

    def test_multiplier_and_filter(self):
        self.assertEqual(cvd.adjust(60, "selloff"), (48.0, False))
        self.assertEqual(cvd.adjust(60, "neutral"), (60, True))
        self.assertEqual(cvd.adjust(95, "accumulation"), (100.0, True))
        self.assertEqual(cvd.adjust(60, None), (60, True))        # not known: nothing changes
        self.assertEqual(cvd.adjust(None, "selloff"), (None, True))
        self.assertEqual(set(cvd.WEIGHT), set(cvd.REGIMES))


class Collection(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.con.executescript(C.SCHEMA)
        self.addCleanup(self.con.close)

    def run_pass(self, net, now=NOW):
        with mock.patch.object(C, "_get", net):
            C.tick(self.con, now, night=False, only=("sol_cvd",), log=None)
        return C.latest(self.con, "sol_cvd")

    def test_first_and_next_pass(self):
        spot, perp = noise(1, N + 1, .2), noise(2, N + 1, .2)
        net = Net(spot, perp)                                     # the last hour is still open at NOW
        self.run_pass(net)
        self.assertEqual(len(net.seen), 2)
        self.assertEqual(self.con.execute("SELECT COUNT(*), MAX(hour) FROM cvd_h").fetchone(), (2 * N - 2, T0 + (N - 1) * H))
        st = cvd.regime_at(self.con, NOW)
        self.assertEqual((st.regime, st.perp_src, st.ts), ("accumulation", "binance", T0 + N * H))
        net = Net(spot, perp)
        self.run_pass(net, NOW + H)
        self.assertEqual(len(net.seen), 2)
        self.assertTrue(all("limit=4" in u for u in net.seen))
        self.assertEqual(cvd.regime_at(self.con, NOW + H).ts, T0 + (N + 1) * H)

    def test_only_what_was_read_by_then(self):
        self.run_pass(Net(noise(1), noise(2)))
        self.assertIsNone(cvd.regime_at(self.con, NOW - 60))
        past = cvd.regime_at(self.con, NOW - 60 - H, seen=False)
        self.assertEqual(past.ts, T0 + (N - 1) * H)
        self.assertIsNone(cvd.regime_at(self.con, NOW + 4 * H))   # too old
        self.assertIsNone(cvd.regime_at(sqlite3.connect(":memory:"), NOW))

    def test_okx_when_binance_futures_refuses(self):
        net = Net(noise(1, last=-.2), noise(2, last=.2), down=("fapi",))
        self.run_pass(net)
        self.assertEqual(len(net.seen), 2 + cvd.OKX_PAGES)
        st = cvd.regime_at(self.con, NOW)
        self.assertEqual((st.regime, st.perp_src), ("distribution", "okx"))
        net = Net(noise(1), noise(2), down=("fapi",))
        self.run_pass(net, NOW + H)
        self.assertEqual(len(net.seen), 3)

    def test_a_failure_stays_in_its_row(self):
        net = Net(noise(1), noise(2), down=("fapi", "okx"))
        self.run_pass(net)
        ok, err = self.con.execute("SELECT ok, err FROM snap WHERE src='sol_cvd'").fetchone()
        self.assertEqual(ok, 0)
        self.assertIn("perp", err)
        self.assertEqual(self.con.execute("SELECT DISTINCT market FROM cvd_h").fetchall(), [("spot",)])   # kept

    def test_old_hours_are_kept(self):
        self.run_pass(Net(noise(1), noise(2)))
        n = self.con.execute("SELECT COUNT(*) FROM cvd_h").fetchone()
        with mock.patch.object(C, "_get", Net([], [], down=("http",))):
            C.tick(self.con, NOW + 90 * 86400, night=False, only=("sol_cvd",), log=None)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM cvd_h").fetchone(), n)


if __name__ == "__main__":
    unittest.main()
