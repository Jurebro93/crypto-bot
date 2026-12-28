"""8.12. (revizija 7.12., paket "poslovi", stavka 3; CoinGecko 5.B), offline:

  - the key's day cap was "what the day has spent so far + a full day's share of what is left", recomputed at every
    6-hourly reading of the account, so it grew with the spend (7.12.: 2,601 -> 3,361 -> 4,602 while the even share
    was about 2,300) and the month's credit was gone in three weeks. It is now the same number at every reading of
    the day: the even pace of the month;
  - when the cap bites, backfills give way first (the fallen tokens' history of veliki), then the other collectors,
    and the live jobs keep the whole slice.

    python3 -m unittest tests.test_poslovi_cgstrop_offline
"""
import os
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from event_calendar import http  # noqa: E402

H = 3600
DEC7 = int(time.mktime(time.strptime("2026-12-07 00:00:00", "%Y-%m-%d %H:%M:%S"))) - time.timezone


def reading(used, n_at, ts, credit=100_000):
    return {"plan": "Basic", "credit": credit, "used": used, "remaining": credit - used, "ts": ts,
            "day": http._day(ts), "n_at": n_at}


class EvenPace(unittest.TestCase):
    def test_the_cap_does_not_grow_with_the_days_spend(self):
        self.assertEqual(time.strftime("%Y-%m-%d %H", time.gmtime(DEC7)), "2026-12-07 00")
        # the three readings of 7.12. from the audit (used this month, calls of the day at the reading)
        logged = [(3 * H + 60, 36_992, 281), (9 * H + 60, 37_782, 1_073), (16 * H + 120, 39_005, 2_363)]
        caps = [http.cg_cap_from(reading(used, n_at, DEC7 + t), DEC7 + t) for t, used, n_at in logged]
        even = (100_000 - (36_992 - 281) - 5_000) // 25           # the month's rest at the start of the day / 25 days
        self.assertEqual(even, 2_331)
        for c in caps:                                            # before: 2,601 -> 3,361 -> 4,602
            self.assertLessEqual(abs(c - even), 25, caps)
        self.assertLess(max(caps) - min(caps), 30)

    def test_a_day_that_spends_exactly_its_cap_keeps_the_same_cap(self):
        r0 = 60_000                                               # left at the start of the day, 25 days to go
        cap0 = http.cg_cap_from(reading(100_000 - r0, 0, DEC7), DEC7)
        self.assertEqual(cap0, (r0 - 5_000) // 25)
        for hours in (6, 12, 18, 23):
            spent = cap0 * hours // 24
            c = http.cg_cap_from(reading(100_000 - r0 + spent, spent, DEC7 + hours * H), DEC7 + hours * H)
            self.assertEqual(c, cap0)

    def test_month_lasts_at_the_cap(self):
        left, day = 95_000, DEC7 - 6 * 86400                      # 1.12.: a full Basic credit
        for k in range(31):
            now = day + k * 86400
            cap = http.cg_cap_from(reading(100_000 - left, 0, now), now)
            evening = now + 18 * H                                # the cap in the evening, most of it spent
            spent = int(cap * 0.75)
            self.assertEqual(http.cg_cap_from(reading(100_000 - left + spent, spent, evening), evening), cap)
            left -= cap
        self.assertGreaterEqual(left, 5_000 - 31)                 # the 5 % reserve is still there on the 31st
        self.assertGreater(cap, 2_800)                            # and the last day is as rich as the first


@mock.patch.dict(os.environ, {"CG_MEME_UDIO": "1"})      # the order on the whole key, without the memecoins' part (tests/test_petina_offline.py)
class Order(unittest.TestCase):
    def test_backfills_give_way_first_then_the_other_collectors(self):
        st = http._cg_blank("2026-12-07")
        now, cap = DEC7 + 5 * H + 1800, 2400                      # hour 5: 600 allowed by now, 100 an hour
        self.assertIn(http.CG_BACKFILL[0], ("velikipovijest",))
        self.assertFalse(set(http.CG_BACKFILL) & set(http.CG_PRIORITY))
        first = {}
        for job in ("velikipovijest", "masovno", "midcap", "bnb", "kol", "veliki", "minute"):
            n = 0
            while n <= 700:
                st["n"] = n
                if not http.cg_allow(st, job, now, cap, night=True)[0]:
                    break
                n += 1
            first[job] = n                                        # the count at which the job is first refused
        self.assertEqual(first["velikipovijest"], 500)            # a whole hour's share before the slice ends
        self.assertEqual(first["masovno"], 500)
        self.assertEqual((first["midcap"], first["bnb"], first["kol"]), (550, 550, 550))   # as before
        self.assertEqual((first["veliki"], first["minute"]), (600, 600))                   # as before

    def test_backfill_runs_on_the_key_only_while_an_hours_share_is_unused(self):
        st = http._cg_blank("2026-12-07")
        now, cap = DEC7 + 5 * H + 60, 2400
        st["n"] = 500                                             # the cap bites: the earlier hours were used in full
        self.assertEqual(http.cg_allow(st, "velikipovijest", now, cap), (False, "satni dio potrošen"))
        self.assertTrue(http.cg_allow(st, "midcap", now, cap)[0])
        st["n"] = 300                                             # the key is idle: the history may use it
        self.assertTrue(http.cg_allow(st, "velikipovijest", now, cap)[0])


if __name__ == "__main__":
    unittest.main()
