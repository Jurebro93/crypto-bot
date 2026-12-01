import unittest

from usage import heliuskocnica as hk

DAY = 86400
START = 1796083200   # 2026-12-01 00:00 UTC
END = START + 31 * DAY


class Kocnica(unittest.TestCase):
    def r(self, used, at):
        return (at, used, 10_000_000, START, END)

    def test_no_reading_is_ok(self):
        self.assertEqual(hk.state(START + DAY, reading=()), "ok")

    def test_normal_pace_ok(self):
        now = START + 10 * DAY
        self.assertEqual(hk.state(now, reading=self.r(3_000_000, now)), "ok")
        self.assertEqual(hk.factor(now, reading=self.r(3_000_000, now)), 1.0)

    def test_fast_pace_slows(self):
        now = START + 10 * DAY
        self.assertEqual(hk.state(now, reading=self.r(3_300_000, now)), "sporo")
        self.assertEqual(hk.factor(now, reading=self.r(3_300_000, now)), 0.5)

    def test_stop_at_95(self):
        now = START + 30 * DAY
        self.assertEqual(hk.state(now, reading=self.r(9_600_000, now)), "stop")
        self.assertEqual(hk.factor(now, reading=self.r(9_600_000, now)), 0.0)

    def test_stale_reading_is_ignored(self):
        now = START + 20 * DAY
        self.assertEqual(hk.state(now, reading=self.r(9_900_000, now - 3 * DAY)), "ok")


if __name__ == "__main__":
    unittest.main()
