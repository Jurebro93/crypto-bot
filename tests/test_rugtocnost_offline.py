"""Provjera ruga s izmjerenom točnošću (8.12.2026., USKLADI-RUG): the shared helper ui/rugtocnost.py on synthetic
tocnost.db files. Which score it picks and under which name, what counts as "risky" and "passed", the period it names
(the window start, the end and the rule's last change, never "days it had not seen"), HR and EN. No network."""
import calendar
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tocnost import izvori, stat, store  # noqa: E402
from ui import rugtocnost as RT  # noqa: E402

DAY = 86400
NOW = calendar.timegm((2026, 12, 8, 3, 0, 0))     # the night of 8.12.: rug counted from 8.11. (30 days), topcheck from 27.11.


def rows(counts, now=NOW):
    """Stat rows: {bucket: (n, k)} -> n checked cases of that verdict, k of them collapsed (outcome 1)."""
    out, i = [], 0
    for b, (n, k) in counts.items():
        for j in range(n):
            i += 1
            ts = now - 5 * DAY + i
            out.append({"subject": f"{b}-{j}", "ts": ts, "bucket": b, "outcome": int(j < k), "resolved_ts": ts + DAY})
    return out


def save(path, scores, now=NOW):
    """scores: {score: {bucket: (n, k)}} -> one night in tocnost.db, as tocnost/noc.py writes it."""
    con = store.connect(path)
    try:
        for score, counts in scores.items():
            store.save(con, now, score, stat.aggregate(rows(counts, now), izvori.SPECS[score], now))
        con.commit()
    finally:
        con.close()


RUG = {"PROLAZI": (800, 48), "OPREZ": (300, 50), "VISOK RIZIK": (100, 40), "ODBAČEN": (40, 11)}
TOP = {"prolazi": (60, 3), "oprez": (20, 4), "pao": (30, 12)}


class Base(unittest.TestCase):
    def setUp(self):
        store.clear_cache()
        self.addCleanup(store.clear_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "tocnost.db")


class Sazetak(Base):
    def test_risky_sums_the_enough_plus_buckets(self):
        save(self.db, {"rug": RUG, "topcheck": TOP})
        d = RT.sazetak(self.db)
        self.assertEqual(d["score"], "rug")
        self.assertEqual(d["name"], ("provjera ruga", "the rug check"))
        self.assertEqual(d["risky"], (40 + 11, 100 + 40))        # VISOK RIZIK + ODBAČEN
        self.assertEqual(d["passed"], (48, 800))                  # PROLAZI
        self.assertEqual(d["all"], (48 + 50 + 40 + 11, 1240))     # every verdict, OPREZ included
        self.assertEqual(d["since"], izvori.SPECS["rug"]["since"])
        self.assertEqual(d["day"], "2026-12-08")
        self.assertEqual(d["od"], NOW - 30 * DAY)                 # the 30-day window began after the rule change
        self.assertEqual(d["do"], NOW - DAY)

    def test_a_plus_bucket_without_enough_cases_is_left_out(self):
        save(self.db, {"rug": dict(RUG, **{"ODBAČEN": (5, 5)})})
        self.assertEqual(RT.sazetak(self.db)["risky"], (40, 100))
        store.clear_cache()
        save(self.db, {"rug": dict(RUG, **{"VISOK RIZIK": (4, 1)})}, now=NOW + 60)
        self.assertEqual(RT.sazetak(self.db)["risky"], (11, 40))

    def test_no_plus_bucket_with_enough_cases(self):
        save(self.db, {"rug": dict(RUG, **{"VISOK RIZIK": (4, 1), "ODBAČEN": (3, 3)})})
        d = RT.sazetak(self.db)
        self.assertEqual(d["score"], "rug")
        self.assertIsNone(d["risky"])
        self.assertEqual(d["passed"], (48, 800))
        store.clear_cache()
        save(self.db, {"rug": {"PROLAZI": (5, 0), "VISOK RIZIK": (4, 1)}}, now=NOW + 60)
        d = RT.sazetak(self.db)
        self.assertIsNone(d["risky"])
        self.assertIsNone(d["passed"])
        self.assertEqual(d["all"], (1, 9))
        self.assertIsNone(RT.recenica(d, "hr"))                    # no accuracy claim without a comparison
        self.assertIsNone(RT.recenica(d, "en"))
        self.assertIsNone(RT.kratko(d, "hr"))

    def test_no_data(self):
        self.assertIsNone(RT.sazetak(os.path.join(self.tmp.name, "nema.db")))
        store.connect(self.db).close()                             # the tables, no night yet
        store.clear_cache()
        self.assertIsNone(RT.sazetak(self.db))
        bad = os.path.join(self.tmp.name, "smece.db")
        with open(bad, "wb") as f:
            f.write(b"not a database" * 100)
        store.clear_cache()
        self.assertIsNone(RT.sazetak(bad))                         # never raises
        for d in (None, {}):
            self.assertIsNone(RT.recenica(d, "hr"))
            self.assertIsNone(RT.kratko(d, "en"))

    def test_topcheck_fallback_carries_its_own_name(self):
        save(self.db, {"rug": dict(RUG, **{"VISOK RIZIK": (4, 1), "ODBAČEN": (3, 3)}), "topcheck": TOP})
        d = RT.sazetak(self.db)
        self.assertEqual(d["score"], "topcheck")
        self.assertEqual(d["name"], ("obavezna provjera ruga na stranici tokena", "the required rug check on the token page"))
        self.assertEqual(d["risky"], (12, 30))
        self.assertEqual(d["passed"], (3, 60))
        self.assertEqual(d["since"], izvori.SPECS["topcheck"]["since"])
        self.assertEqual(d["od"], izvori.SPECS["topcheck"]["since"])   # the rule changed inside the 30 days
        store.clear_cache()
        save(self.db, {"topcheck": TOP}, now=NOW + 60)             # no rug rows at all
        self.assertEqual(RT.sazetak(self.db)["score"], "topcheck")


class Recenica(Base):
    def test_hr_and_en_name_n_and_the_period(self):
        save(self.db, {"rug": RUG})
        d = RT.sazetak(self.db)
        hr, en = RT.recenica(d, "hr"), RT.recenica(d, "en")
        self.assertEqual(hr, "Od tokena koje je provjera ruga označila rizičnima, 36 % (51 od 140) je idući dan bilo "
                             "rugano ili srušeno; od onih koje je propustila 6 % (48 od 800), a od svih provjerenih "
                             "12 % (149 od 1.240 provjera od 8.11. do 7.12.; pravilo je zadnji put promijenjeno 4.11.).")
        self.assertEqual(en, "Of the tokens the rug check flagged as risky, 36% (51 of 140) were rugged or collapsed the "
                             "next day; of those it let through 6% (48 of 800), and of all checked tokens 12% (149 of "
                             "1,240 checks from Nov 8 to Dec 7; the rule last changed on Nov 4).")
        for s in (hr, en):
            for gone in ("nije vidjela", "nije vidio", "had not seen", "not seen", "VISOK RIZIK", "ODBAČEN",
                         "PROLAZI", "$", "MIN", "dir"):
                self.assertNotIn(gone, s)

    def test_shapes(self):
        save(self.db, {"rug": dict(RUG, **{"PROLAZI": (6, 0)})})
        d = RT.sazetak(self.db)
        self.assertIsNone(d["passed"])
        self.assertTrue(RT.recenica(d, "hr").startswith("Od tokena koje je provjera ruga označila rizičnima, 36 % (51 od "
                                                        "140) je idući dan bilo rugano ili srušeno, a od svih provjerenih"))
        self.assertIn("propustila", RT.recenica(dict(d, risky=None, passed=(48, 800)), "hr"))
        self.assertTrue(RT.recenica(dict(d, risky=None, passed=(48, 800)), "en").startswith(
            "Of the tokens the rug check let through, 6% (48 of 800) were rugged"))
        self.assertEqual(RT.kratko(d, "hr"), "provjera ruga: od tokena koje označi rizičnima, 36 % idući dan srušeno; "
                                             "od svih provjerenih 23 %")   # (48 + 50 + 40 + 11 - 48) of 446
        self.assertEqual(RT.kratko(d, "en"), "the rug check: of the tokens it flags as risky, 36% collapsed the next day; "
                                             "of all checked tokens 23%")

    def test_topcheck_names_itself_and_its_own_period(self):
        save(self.db, {"topcheck": TOP})
        d = RT.sazetak(self.db)
        hr, en = RT.recenica(d, "hr"), RT.recenica(d, "en")
        self.assertIn("obavezna provjera ruga na stranici tokena", hr)
        self.assertIn("the required rug check on the token page", en)
        self.assertIn("110 provjera od 27.11. do 7.12.; pravilo je zadnji put promijenjeno 27.11.", hr)
        self.assertIn("110 checks from Nov 27 to Dec 7; the rule last changed on Nov 27", en)
        self.assertTrue(RT.kratko(d, "hr").startswith("obavezna provjera ruga na stranici tokena: "))

    def test_a_share_never_rounds_to_none_or_to_all(self):
        # review 8.12.: 3 of 2 000 is not "0 %" and 399 of 400 is not "100 %"; exact 0 and exact all stay as they are
        save(self.db, {"rug": {"PROLAZI": (2000, 3), "OPREZ": (300, 50), "VISOK RIZIK": (400, 399)}})
        d = RT.sazetak(self.db)
        hr, en = RT.recenica(d, "hr"), RT.recenica(d, "en")
        self.assertIn("označila rizičnima, >99 % (399 od 400)", hr)
        self.assertIn("od onih koje je propustila <1 % (3 od 2.000)", hr)
        self.assertIn("flagged as risky, >99% (399 of 400)", en)
        self.assertIn("of those it let through <1% (3 of 2,000)", en)
        for s in (hr, en):
            self.assertNotIn(" 0 %", s)
            self.assertNotIn(" 0%", s)
            self.assertNotIn("100", s)
        self.assertIn('translate=no>&lt;1\u00a0%</span> (', RT.recenica(d, "hr", html=True))
        self.assertTrue(RT.kratko(d, "hr").startswith("provjera ruga: od tokena koje označi rizičnima, >99 % idući dan"))
        self.assertEqual((RT._pct(0, 50, "hr", False), RT._pct(50, 50, "en", False)), ("0 %", "100%"))

    def test_html_form_has_the_same_words(self):
        save(self.db, {"rug": RUG})
        d = RT.sazetak(self.db)
        h = RT.recenica(d, "hr", html=True)
        self.assertEqual(h.count('<span class="rt-n" translate=no>'), 12)
        plain = re.sub(r"<[^>]+>", "", h).replace(" ", " ")
        self.assertEqual(plain, RT.recenica(d, "hr").replace("1.240", "1 240"))


if __name__ == "__main__":
    unittest.main()
