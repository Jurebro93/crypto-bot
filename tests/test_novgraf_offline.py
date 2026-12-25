"""ui/novgraf: the pictures on a wallet page (25.12.). Each block at its limit and one below, groups add up, edges land
in one group, the bars add up to the last point of the line, every chart has a name. No database, no network."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ui import novgraf as G, walletchart  # noqa: E402

NOW = 1_800_000_000


def pos(i, res=1.0, cost=1.0, hold=30.0, unreal=0.0, first=None, status="closed"):
    return {"mint": f"M{i:03d}", "status": status, "realized": res - unreal, "unrealized": unreal, "cost": cost, "buys": 1,
            "roi": res / cost, "hold_min": hold, "first_buy": first or NOW - i * 3600, "last_ts": NOW - i * 60}


def skok(i, vrsta="oba", **k):
    d = {"token": f"T{i:03d}", "symbol": f"SYM{i}", "t0": NOW - i * 86400, "tier": None, "kind": "jump", "vrsta": vrsta,
         "buy_ts": NOW - i * 86400 - 7200, "lead_s": None, "sol_in": 1.0, "sol_out": 3.0, "sold_into": 1, "mcap0": 1e6,
         "peak_mc": 3e6, "peak_x": 2.0, "peak_ts": NOW - i * 86400 + 3600, "first_sell_ts": NOW - i * 86400 + 1800}
    if vrsta == "prije":
        d.update(sol_out=None, sold_into=0, first_sell_ts=None)
    if vrsta == "prodao":
        d.update(buy_ts=None, sol_in=None)
    d.update(k)
    return d


def novc(rows, **k):
    c = {v: sum(1 for r in rows if r["vrsta"] == v) for v in ("oba", "prije", "prodao")}
    return dict({"tokena_oba": c["oba"], "tokena_prije": c["prije"], "tokena_prodao": c["prodao"], "skokovi": rows,
                 "odrezano": False}, **k)


def text(html):
    return re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", "", str(html), flags=re.S))


class PoTokenu(unittest.TestCase):
    def test_limit(self):
        self.assertEqual(G.po_tokenu([pos(i) for i in range(2)], {}), "")
        self.assertEqual(G.po_tokenu([pos(i) for i in range(3)], {}).count("class=ng-t "), 3)

    def test_all_up_to_ten_then_best_worst_and_rest(self):
        ten = [pos(i, i - 4.5) for i in range(10)]
        html = G.po_tokenu(ten, {})
        self.assertEqual(html.count("class=ng-t "), 10)
        self.assertNotIn("Ostali", html)
        many = [pos(i, i - 4.5) for i in range(37)]
        show, rest = G.najbolji_najgori(many)
        self.assertEqual((len(show), len(rest)), (10, 27))
        self.assertAlmostEqual(sum(map(G.rez, show + rest)), sum(map(G.rez, many)))    # = the last point of the line
        self.assertEqual(len({p["mint"] for p in show + rest}), 37)
        html = G.po_tokenu(many, {})
        self.assertIn("Ostali tokeni: 27", html)
        self.assertIn(G._sol(sum(map(G.rez, rest))), html)

    def test_dead_leftover_is_a_loss_not_a_zero(self):
        p = dict(pos(1), realized=0.0, unrealized=-2.0, roi=-1.0)
        self.assertEqual(G.rez(p), -2.0)
        self.assertIn("−2,00", G.po_tokenu([p, pos(2), pos(3)], {}))

    def test_bars_stay_inside_and_loss_goes_left(self):
        html = G.po_tokenu([pos(1, 3), pos(2, -1), pos(3, 0.5)], {})
        for left, width in re.findall(r"left:([\d.]+)%;width:([\d.]+)%", html):
            self.assertLessEqual(float(left) + float(width), 100.02)
        self.assertIn('class=n style="left:0.00%;width:25.00%"', html)
        self.assertIn("−1,00", html)
        self.assertIn("+3,00", html)

    def test_names_are_escaped(self):
        html = G.po_tokenu([pos(i) for i in range(3)], {"M001": '<script>x"'})
        self.assertNotIn("<script>", html)

    def test_small_amount_never_reads_zero(self):
        self.assertEqual(G._sol(0.002).replace("\u00a0", " "), "+0,002 SOL")


class Skupine(unittest.TestCase):
    def test_limits(self):
        nine, ten = [pos(i) for i in range(9)], [pos(i) for i in range(10)]
        self.assertEqual((G.raspodjela(nine), G.drzanje(nine)), ("", ""))
        self.assertIn("Dobici i gubici", G.raspodjela(ten))
        self.assertIn("Koliko drži", G.drzanje(ten))
        ten[0]["hold_min"] = None                       # ten closed, nine with a known time
        self.assertEqual(G.drzanje(ten), "")

    def test_edges_land_in_one_group(self):
        rois = [-1, -0.5, -0.1, 0, 0.49, 0.5, 0.99, 1.0, 3.99, 4.0]
        c = G.skupine_povrata([pos(i, r) for i, r in enumerate(rois)])
        self.assertEqual(c, [1, 3, 1, 2, 2, 1])
        self.assertEqual(sum(c), len(rois))
        t = [0, 4.9, 5, 59, 60, 360, 1440, 10079, 10080, 99999]
        c = G.skupine_drzanja([pos(i, hold=m) for i, m in enumerate(t)])
        self.assertEqual(c, [2, 2, 1, 1, 2, 2])

    def test_charts_have_a_name_and_a_legend(self):
        ps = [pos(i, 1 if i % 3 else -0.8) for i in range(12)]
        html = G.raspodjela(ps)
        self.assertIn('role=img aria-label="Broj tradeova po rezultatu: ispod −50\u00a0% 4,', html)
        self.assertIn("u minusu: 4", html)
        self.assertIn("u plusu: 8", html)
        self.assertIn("role=img aria-label=", G.drzanje(ps))


class PrijeSkoka(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(G.prije_skoka(None, {}), "")
        self.assertEqual(G.prije_skoka(novc([]), {}), "")

    def test_five_open_the_rest_folded(self):
        five = G.prije_skoka(novc([skok(i) for i in range(5)]), {})
        self.assertNotIn("Prikaži sve", five)
        html = G.prije_skoka(novc([skok(i) for i in range(6)]), {"T000": "PRVI"})
        self.assertLess(html.index("SYM4"), html.index("<details"))
        self.assertGreater(html.index("SYM5"), html.index("<details"))
        self.assertIn("PRVI", html)
        self.assertIn("prodao u skok: 6.", html)
        self.assertNotIn("Samo kupio prije", html)
        self.assertIn("+2,00", html)
        self.assertIn("kupio oko 2 sata prije skoka", html)

    def test_kinds(self):
        html = G.prije_skoka(novc([skok(1, "prije", kind="call"), skok(2, "prodao")]), {})
        self.assertIn("prije poziva", html)
        self.assertIn("bez prodaje u skok", html)
        self.assertIn("prodavao u skok", html)
        self.assertIn("rezultat nepoznat", html)
        self.assertNotIn("+3,00", html)                   # what came out alone is not a result

    def test_cut_note(self):
        d = novc([skok(i) for i in range(6)], odrezano=True, tokena_oba=80)
        self.assertIn("Prikazano 6 od 80 tokena", G.prije_skoka(d, {}))
        self.assertNotRegex(text(G.prije_skoka(d, {})).lower(), "insajder|insider|prevar")


class Brojke(unittest.TestCase):
    def test_buy_size_range_from_ten_buys(self):
        ps = {i: pos(i, cost=1 + i) for i in range(9)}
        self.assertIsNone(G.ulog(ps, {"median_buy_sol": 5.0})["sub"])
        ps[9] = pos(9, cost=10)
        self.assertRegex(G.ulog(ps, {"median_buy_sol": 5.5})["sub"], r"^od 1,90 do 9,10\sSOL$")
        self.assertIsNone(G.ulog(ps, {}))

    def test_hour_needs_buys_days_and_a_habit(self):
        base = NOW - NOW % 86400 + 15 * 3600
        ps = [pos(i, first=base - (i % 12) * 86400 + (i % 4) * 3600) for i in range(30)]
        row = G.sat_kupnje(dict(enumerate(ps)))
        self.assertRegex(row["value"], r"^između \d+ i \d+ h$")
        self.assertIn("100", row["sub"])
        self.assertIsNone(G.sat_kupnje(dict(enumerate(ps[:29]))))
        few_days = [pos(i, first=base - (i % 9) * 86400) for i in range(40)]
        self.assertIsNone(G.sat_kupnje(dict(enumerate(few_days))))
        spread = [pos(i, first=base - (i % 12) * 86400 + (i % 24) * 3600) for i in range(48)]
        self.assertIsNone(G.sat_kupnje(dict(enumerate(spread))))

    def test_line_says_where_it_ended(self):
        html = walletchart.earnings([(NOW - 86400 * 3, 0), (NOW - 86400, 2.0), (NOW, 3.25)])
        self.assertIn("na kraju +3,25 SOL", html)
        self.assertIn('class="endv', html)
        self.assertEqual(html.count('class="hit"'), 2)


if __name__ == "__main__":
    unittest.main()
