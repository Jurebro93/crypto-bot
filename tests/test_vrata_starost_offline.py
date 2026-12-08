"""coin-8 on the token page's statistics row (8.12., review of package "vrata"): when the coin's stored creation date
is only Jupiter's floor, the page's own older pool age is kept instead of the floored "913 days". No network."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import tokenstranica as TS  # noqa: E402


class StatistikaStarost(unittest.TestCase):
    def _age(self, r, own_age):
        seen = {}

        def stats(d, lang, frozen_ts=None):   # 8.12. (merge with coin): stats_html takes the frozen date
            seen["age"] = d["m"]["age_d"]
            seen["min"] = d["m"].get("age_min")
            return ""
        p = {"data": {"m": {"age_d": own_age}}, "active": 1}
        with mock.patch.object(TS, "stats_html", stats), mock.patch.object(TS, "_opinion", lambda m: None), \
                mock.patch.object(TS, "graduation_html", lambda *a: ""), \
                mock.patch.object(TS, "interpret_html", lambda *a: ""), \
                mock.patch.object(TS, "opinion_html", lambda *a: ""), \
                mock.patch.object(TS, "holders_html", lambda *a, **k: ""), \
                mock.patch.object(TS, "insiders_html", lambda *a: ""), \
                mock.patch.object(TS, "feedback_public", lambda *a: ""):
            TS.coin_extra(r, "en", p=p)
        self.last_min = seen["min"]
        return seen["age"]

    def test_floored_date_keeps_the_older_own_age(self):
        r = {"mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "created": "2024-06-07T00:00:00Z",
             "created_floor": 1}
        self.assertEqual(self._age(r, 1443.0), 1443.0)

    def test_exact_date_still_wins_as_on_7_december(self):
        r = {"mint": "M", "created": "2025-01-01T00:00:00Z", "created_floor": 0}
        self.assertLess(self._age(r, 5000.0), 5000.0)
        self.assertFalse(self.last_min)

    def test_floor_that_decides_is_shown_as_more_than(self):
        """The rug check says "older than" for a floored date; the statistics row of the same page says the same."""
        r = {"mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "created": "2024-06-07T00:00:00Z",
             "created_floor": 1}
        age = self._age(r, 30.0)
        self.assertGreater(age, 30.0)
        self.assertTrue(self.last_min)
        self.assertEqual(self._age(r, 5000.0), 5000.0)   # an older own date is exact
        self.assertFalse(self.last_min)
        d = {"m": {"age_d": 913.0, "age_min": True}}
        self.assertIn("more than 913 days", TS.stats_html(d, "en"))
        self.assertIn("više od 913 dana", TS.stats_html(d, "hr"))
        self.assertNotIn("more than", TS.stats_html({"m": {"age_d": 913.0}}, "en"))


if __name__ == "__main__":
    unittest.main()
