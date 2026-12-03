"""3.12. (vlasnik: "vratiti stranice koje su dobivale impresije"): earning() also keeps the pages with >= 10 Search
Console impressions in the last 90 days (gsc_pages90), not only the last 7 + 7 days."""
import os
import tempfile
import unittest
from unittest import mock

from analytics import gsc
from ui import seoindex

BASE = "https://memesonar.app"


class Earn90(unittest.TestCase):
    def setUp(self):
        self.an = os.path.join(tempfile.mkdtemp(), "analytics.db")
        con = gsc.connect(self.an)
        con.execute("INSERT INTO gsc_pages VALUES (?,?,?,0,0)", (BASE + "/recent", 2, 0))
        con.executemany("INSERT INTO gsc_pages90 VALUES (?,?,0)", [(BASE + "/best-time-to-trade-crypto", 100),
                                                                     (BASE + "/solana-market", 88),
                                                                     (BASE + "/blog/rare", 3)])
        con.commit()
        con.close()

    def test_ninety_days_with_a_floor(self):
        with mock.patch.dict(os.environ, {"ANALYTICS_DB": self.an}):
            e = seoindex.earning()
            self.assertEqual(e, {"/recent", "/best-time-to-trade-crypto", "/solana-market"})
            with mock.patch.dict(os.environ, {"SEO_EARN90_MIN": "1"}):
                self.assertIn("/blog/rare", seoindex.earning())

    def test_old_database_without_the_table(self):
        import sqlite3
        p = os.path.join(tempfile.mkdtemp(), "a.db")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE gsc_pages (page TEXT PRIMARY KEY, imp_cur REAL, imp_prev REAL, clicks_cur REAL, "
                    "clicks_prev REAL)")
        con.execute("INSERT INTO gsc_pages VALUES (?,1,0,0,0)", (BASE + "/x",))
        con.commit()
        con.close()
        with mock.patch.dict(os.environ, {"ANALYTICS_DB": p}):
            self.assertEqual(seoindex.earning(), {"/x"})

    def test_pages_lines_stores_ninety_days(self):
        calls = []

        def q(start, end, dims, limit):
            calls.append((end - start).days + 1)
            return [{"keys": [BASE + "/a"], "impressions": 12, "clicks": 1}]
        gsc.pages_lines(path=self.an, q=q)
        self.assertIn(90, calls)
        con = gsc.connect(self.an)
        self.assertEqual(con.execute("SELECT page, imp FROM gsc_pages90").fetchall(), [(BASE + "/a", 12)])
        con.close()


if __name__ == "__main__":
    unittest.main()
