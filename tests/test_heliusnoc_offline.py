"""usage/heliusnoc.py (14.12., val 2, helius-poslovi): the night's Helius use of all jobs, offline.

    python3 -m unittest tests.test_heliusnoc_offline
"""
import calendar
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ops import heavy  # noqa: E402
from usage import heliusnoc, meter  # noqa: E402


def utc(*a):
    return calendar.timegm(a)


def usage_db(d, rows):
    path = os.path.join(d, "usage.db")
    con = sqlite3.connect(path)
    con.executescript(meter.SCHEMA)
    con.executemany("INSERT INTO usage VALUES (?,?,?,?,?,?,?)",
                    [(h, svc, "x.py", "m", 1, 0, amt) for h, svc, amt in rows])
    con.commit()
    con.close()
    return path


class Prozor(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(heavy, "NIGHT", "1-6")
        p.start()
        self.addCleanup(p.stop)

    def test_winter_and_summer(self):
        # winter (CET = UTC+1): 02:00 Zagreb = 01:00 UTC, the window opened at 00:00 UTC
        self.assertEqual(heliusnoc.noc_od(utc(2026, 12, 15, 1, 0, 0)), utc(2026, 12, 15, 0, 0, 0))
        self.assertEqual(heliusnoc.noc_do(utc(2026, 12, 15, 1, 0, 0)), utc(2026, 12, 15, 5, 0, 0))
        self.assertIsNone(heliusnoc.noc_od(utc(2026, 12, 15, 11, 0, 0)))    # 12:00 Zagreb
        # summer (CEST = UTC+2): 02:00 Zagreb = 00:00 UTC, the window opened at 23:00 UTC the day before
        self.assertEqual(heliusnoc.noc_od(utc(2027, 7, 1, 0, 0, 0)), utc(2027, 6, 30, 23, 0, 0))
        self.assertIsNone(heliusnoc.noc_od(utc(2027, 7, 1, 10, 0, 0)))      # 12:00 Zagreb
        self.assertTrue(heliusnoc.je_noc(utc(2026, 12, 15, 1, 0, 0)))
        self.assertFalse(heliusnoc.je_noc(utc(2026, 12, 15, 11, 0, 0)))
        self.assertFalse(heliusnoc.je_noc(utc(2026, 12, 15, 5, 0, 0)))      # 06:00 Zagreb: closed

    def test_night_now_gets_a_datetime(self):
        seen = []
        real = heavy.night_now

        def spy(now=None):
            seen.append(now)
            return real(now)
        with mock.patch.object(heavy, "night_now", spy):
            heliusnoc.je_noc(utc(2026, 12, 15, 1, 0, 0))
            heliusnoc.noc_od(utc(2026, 12, 15, 1, 0, 0))
        self.assertEqual(len(seen), 2)
        for x in seen:
            self.assertIsNotNone(x.tzinfo)

    def test_wrapping_window_and_window_off(self):
        with mock.patch.object(heavy, "NIGHT", "22-6"):
            # 23:30 Zagreb 14.12. and 03:00 Zagreb 15.12. are the same night, opened 22:00 Zagreb 14.12. = 21:00 UTC
            self.assertEqual(heliusnoc.noc_od(utc(2026, 12, 14, 22, 30, 0)), utc(2026, 12, 14, 21, 0, 0))
            self.assertEqual(heliusnoc.noc_od(utc(2026, 12, 15, 2, 0, 0)), utc(2026, 12, 14, 21, 0, 0))
            self.assertEqual(heliusnoc.noc_do(utc(2026, 12, 14, 22, 30, 0)), utc(2026, 12, 15, 5, 0, 0))
        with mock.patch.object(heavy, "NIGHT", ""):
            self.assertIsNone(heliusnoc.noc_od(utc(2026, 12, 15, 1, 0, 0)))
            self.assertIsNone(heliusnoc.potroseno(utc(2026, 12, 15, 1, 0, 0), "/nema/usage.db"))


class Zbroj(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(heavy, "NIGHT", "1-6")
        p.start()
        self.addCleanup(p.stop)
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def test_only_tonights_helius_hours(self):
        now = utc(2026, 12, 15, 2, 30, 0)
        path = usage_db(self.d.name, [
            (utc(2026, 12, 14, 23, 0, 0), "helius", 5000),    # before the window
            (utc(2026, 12, 15, 0, 0, 0), "helius", 1000),
            (utc(2026, 12, 15, 1, 0, 0), "helius", 200.0),
            (utc(2026, 12, 15, 2, 0, 0), "helius", 30),
            (utc(2026, 12, 15, 2, 0, 0), "apify", 9999),      # another service
        ])
        self.assertEqual(heliusnoc.potroseno(now, path), 1230)
        self.assertEqual(heliusnoc.ostalo(now, path), 250_000 - 1230)
        self.assertEqual(heliusnoc.ostalo(now, path, strop=1000), 0)
        self.assertIsNone(heliusnoc.potroseno(utc(2026, 12, 15, 12, 0, 0), path))   # day time
        self.assertIsNone(heliusnoc.ostalo(utc(2026, 12, 15, 12, 0, 0), path))

    def test_unreadable_file_is_none_and_nothing_is_created(self):
        now = utc(2026, 12, 15, 2, 30, 0)
        missing = os.path.join(self.d.name, "nema.db")
        self.assertIsNone(heliusnoc.potroseno(now, missing))
        self.assertIsNone(heliusnoc.ostalo(now, missing))
        self.assertFalse(os.path.exists(missing))
        bad = os.path.join(self.d.name, "bad.db")
        with open(bad, "w") as f:
            f.write("nije baza")
        self.assertIsNone(heliusnoc.ostalo(now, bad))
        empty = os.path.join(self.d.name, "empty.db")
        sqlite3.connect(empty).close()          # no table
        self.assertIsNone(heliusnoc.ostalo(now, empty))


if __name__ == "__main__":
    unittest.main()
