"""25.12. (design check, item 1): the wallet page called a wallet "Vrijedi kopirati ... kopirljiv" above a box that
said "Nije kopirljivo" at every delay, and its holding time was "4 h" there and "3 d" on /wallets. No network."""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_ui  # noqa: E402,F401  (wires the page modules like the server does)
from tests.test_novcanici_offline import D, NOW, ListPage, WalletPage, _w  # noqa: E402
from ui import pages  # noqa: E402
from wallets import kopirljivost as K  # noqa: E402
import test_raspon_stranice_offline as RB  # noqa: E402

ROW = {"passed": 1, "closed_before": 41, "realized_before": 22.4, "win_before": 0.63, "closed_after": 5,
       "realized_after": 4.5, "win_after": 0.8, "cut": NOW - 5 * D, "as_of": NOW}
NASLOV = "Zarađuje, ali kopiranje ne bi zaradilo"


def baza(verdicts):
    """kopirljivost.db with {source: (verdict at 5 s, 30 s, 120 s)}."""
    path = os.path.join(tempfile.mkdtemp(), "kopirljivost.db")
    con = sqlite3.connect(path)
    con.executescript(K.SCHEMA)
    for c in (("n_est", "INTEGER"), ("mean_meas", "REAL"), ("mean_x1", "REAL")):
        con.execute(f"ALTER TABLE kopirljivost ADD COLUMN {c[0]} {c[1]}")
    for s, vs in verdicts.items():
        for d, v in zip(K.DELAYS, vs):
            con.execute("INSERT INTO kopirljivost (kind, source, delay, n, mean, verdict, updated) VALUES "
                        "('novcanik', ?, ?, 42, -0.016, ?, ?)", (s, d, v, NOW))
    con.commit()
    con.close()
    return path


class Mjerenje(unittest.TestCase):
    def test_no_means_what_the_box_says(self):
        for vs, want in ((("nije",) * 3, True), (("nije", "malo", "malo"), True), (("kopirljivo", "nije", "nije"), False),
                         (("malo",) * 3, False), (("kopirljivo",) * 3, False)):
            by = {d: {"verdict": v} for d, v in zip(K.DELAYS, vs)}
            self.assertEqual(K.ne_kopira(by), want, vs)
            self.assertEqual(K.headline({d: r["verdict"] for d, r in by.items()}) == "Nije kopirljivo", want, vs)
        self.assertFalse(K.ne_kopira({}))
        path = baza({"A": ("nije",) * 3, "B": ("kopirljivo", "nije", "nije"), "C": ("malo",) * 3})
        self.assertEqual(K.ne_kopiraju(path=path), {"A"})
        self.assertEqual(K.ne_kopiraju(path=path + ".nema"), set())


class Presuda(unittest.TestCase):
    def test_verdict_never_contradicts_the_measurement(self):
        word, kind, facts, say = pages._verdict(_w("P", 60), ROW, NOW, True)
        self.assertEqual((word, kind), (NASLOV, "warn"))
        self.assertIn("nije kopirljiv", facts)
        self.assertNotIn("stigne pratiti", say)
        self.assertIn("Drži oko 4 h.", say)
        self.assertEqual(pages._verdict(_w("P", 60), ROW, NOW)[0], "Dokazan dvaput")   # no measurement; 25.12.: the mark, never "Vrijedi kopirati" (advice)

    def test_wallet_page_reads_the_measurement(self):
        t = WalletPage("test_subpages")
        t.setUp()
        with mock.patch.object(K, "db_path", return_value=baza({"PROVEN": ("nije",) * 3})):
            html = t.render("PROVEN")[1]
        self.assertIn("Nije kopirljivo. Što bismo", html)
        self.assertIn(NASLOV, html)
        self.assertNotIn("Vrijedi kopirati", html)
        self.assertNotIn("pa ga bot stigne", html)


class Popis(unittest.TestCase):
    def render(self, verdicts, **stats):
        t = ListPage("test_empty_copy_list")
        t.setUp()
        t.ws[1]["stats"].update(stats)
        with mock.patch.object(K, "db_path", return_value=baza(verdicts)):
            return t.render({})[1]

    def test_hero_and_table_say_the_same(self):
        html = self.render({"PROVEN": ("nije",) * 3})
        hero = html[html.index("Na vrhu liste"):html.index("data-wf")]   # 25.12.: the tabs left the body
        self.assertIn("zarađuje, ali kopiranje ne bi zaradilo", hero)
        self.assertIn('ms-dot warn', hero)
        self.assertNotIn("kopirljiv", hero)
        row = html[html.index('data-name="proven"'):]
        row = row[:row.index("</tr>")]
        self.assertIn("<span class=warn>ne</span>", row)
        self.assertNotIn("<span class=pos>da</span>", row)
        ok = self.render({})
        self.assertIn("u plusu i na novijim tradeovima · kopirljiv", ok)
        self.assertNotIn("kopiranje ne bi zaradilo", ok)

    def test_one_holding_time(self):
        # the page of the wallet reads stats.median_hold_min; the ranking's own 30-day median (240 min) is another number
        html = self.render({}, median_hold_min=120)
        self.assertIn("Drži oko 2 h.", html)
        row = html[html.index('data-name="proven"'):]
        self.assertIn("<td>2 h</td>", row[:row.index("</tr>")])
        self.assertIn("<td>4 h</td>", html)   # another wallet keeps its own

    def test_new_sentences_have_english(self):
        html = self.render({"PROVEN": ("nije",) * 3})
        i = html.index('<div class="ms-facts">', html.index("Na vrhu liste"))
        j = html.index('<span class="warn">Nije kopirljivo: po')
        part = (html[i:html.index("</div>", i) + 6] + html[j:html.index("</span>", j) + 7] + "".join(
            f"<p>{x}</p>" for x in (NASLOV, "dokazan dvaput · nije kopirljiv · ocjena za kopiranje 59,8", "Drži oko 3 d.",
                                    "Drži oko 40 min.", pages.KOPIJA_NAPOMENA)))
        missing, out = RB.walk_en(part)
        self.assertEqual(missing, [])
        self.assertIn("Makes money, but copying it would not have", out)


if __name__ == "__main__":
    unittest.main()
