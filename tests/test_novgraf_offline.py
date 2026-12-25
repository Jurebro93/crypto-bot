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
         "rez_sol": 2.0, "rez_dio": None, "izvor": "citanje",
         "peak_mc": 3e6, "peak_x": 2.0, "peak_ts": NOW - i * 86400 + 3600, "first_sell_ts": NOW - i * 86400 + 1800}
    if vrsta == "prije":
        d.update(sol_out=None, sold_into=0, first_sell_ts=None, rez_sol=None)
    if vrsta == "prodao":
        d.update(buy_ts=None, sol_in=None, rez_sol=None)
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

    def test_a_name_is_not_in_an_attribute(self):
        """ui/i18n translates title= also on translate=no elements, so a token's name there went to the paid translator."""
        from unittest import mock
        from ui import i18n
        names = {"M000": "Official Trump", "M001": "Baby Shark Coin", "M002": "WIF"}
        rows = [skok(i, token=f"M{i:03d}") for i in range(3)]
        asked = []
        with mock.patch.object(i18n, "_auto", {}), mock.patch.object(i18n, "_queue", lambda k, label=False: asked.append(k)):
            tok = i18n.LANG.set("en")
            try:
                for h in (G.po_tokenu([pos(i) for i in range(3)], names), G.prije_skoka(novc(rows), names)):
                    out = i18n.translate(h)
                    self.assertEqual((asked, i18n.last_missing()), ([], 0))
                    self.assertIn("Official Trump", out)
            finally:
                i18n.LANG.reset(tok)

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

    def test_columns_are_as_high_as_their_count_and_only_losses_are_red(self):
        ps = [pos(i, r) for i, r in enumerate([-0.9] * 3 + [-0.2] * 6 + [0.2] * 12 + [0.7] * 9 + [2] * 6 + [9] * 3)]
        bars = re.findall(r'<i( class=n)? style="height:(\d+)px">', G.raspodjela(ps))
        self.assertEqual([int(h) for _n, h in bars], [25, 50, 100, 75, 50, 25])
        self.assertEqual([bool(n) for n, _h in bars], [True, True, False, False, False, False])
        self.assertNotIn("<i class=n", G.drzanje(ps))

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

    def test_every_row_has_its_timeline_and_the_first_sale_one_colour(self):
        html = G.prije_skoka(novc([skok(1), skok(2, rez_sol=-1.0, sol_out=0.5), skok(3, "prije")]), {})
        lines = re.findall(r"<div class=nk-tl aria-hidden=true>.*?</div>", html)
        self.assertEqual(len(lines), 3)
        self.assertEqual([x.count("nk-tl-s") for x in lines], [1, 1, 0])
        self.assertIn('nk-tl-b" style="left:0.0%"', lines[0])
        self.assertIn('nk-tl-p" style="left:100.0%"', lines[0])         # bought 2 h before, peak 1 h after
        self.assertIn('nk-tl-s" style="left:83.3%"', lines[0])
        self.assertIn('class="v neg">−1,00', html)
        self.assertNotIn("nk-tl-s neg", html)                            # the legend knows one colour
        self.assertIn(".ng .nk-tl-s{background:var(--fg)}", G.CSS)

    def test_the_result_says_what_it_is_about(self):
        part = G.prije_skoka(novc([skok(1, sol_in=10.0, sol_out=3.0, rez_sol=2.0, rez_dio="prodano")]), {})
        self.assertIn("+2,00", part)
        self.assertNotIn("−7,00", part)
        self.assertIn("rezultat od prodanog dijela", part)
        self.assertIn("rezultat za dio s poznatom kupnjom", G.prije_skoka(novc([skok(1, rez_sol=0.0, rez_dio="kupljeno")]), {}))
        unknown = G.prije_skoka(novc([skok(1, sol_in=10.0, sol_out=3.0, rez_sol=None)]), {})
        self.assertIn("rezultat nepoznat", unknown)
        self.assertNotRegex(text(unknown), r"[+−]\d")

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
        hours = [walletchart.clock(p["first_buy"])[:2] for p in ps]
        a, b = map(int, re.match(r"^(\d+)–(\d+)\sh$", row["value"]).groups())
        self.assertEqual((b - a) % 24, G.SAT_H)
        self.assertTrue(all((int(h) - a) % 24 < G.SAT_H for h in hours), (row["value"], hours))
        self.assertIn("100", row["sub"])
        self.assertIsNone(G.sat_kupnje(dict(enumerate(ps[:29]))))
        few_days = [pos(i, first=base - (i % 9) * 86400) for i in range(40)]
        self.assertIsNone(G.sat_kupnje(dict(enumerate(few_days))))
        spread = [pos(i, first=base - (i % 12) * 86400 + (i % 24) * 3600) for i in range(48)]
        self.assertIsNone(G.sat_kupnje(dict(enumerate(spread))))

    def test_the_hours_fit_a_narrow_phone_in_both_languages(self):
        """25.12.: "between 10 and 16 h" was cut at 360 px and read "between 10 and 1"."""
        from ui import i18n
        base = NOW - NOW % 86400 + 15 * 3600
        v = G.sat_kupnje({i: pos(i, first=base - (i % 12) * 86400) for i in range(30)})["value"]
        self.assertLessEqual(len(v), 8)
        self.assertNotRegex(v, r"[a-gi-zčćžšđ]")              # nothing to translate, so English is as short
        self.assertEqual(i18n._figures_text(v), v)

    def test_a_staged_token_is_on_no_list_and_stays_in_the_sums(self):
        many = [pos(i, i - 4.5) for i in range(37)]
        html = G.po_tokenu(many, {}, frozenset({"M036", "M020"}))
        self.assertNotIn("M036", html)
        self.assertIn("Ostali tokeni: 27", html)
        show, rest = G.najbolji_najgori(many, {"M036"})
        self.assertAlmostEqual(sum(map(G.rez, show + rest)), sum(map(G.rez, many)))
        few = G.po_tokenu(many[:4], {}, {"M001"})
        self.assertNotIn("M001", few)
        self.assertIn("Ostali tokeni: 1", few)
        self.assertEqual(G.po_tokenu(many[:3], {}, {"M000", "M001", "M002"}), "")
        d = novc([skok(i) for i in range(3)])
        html = G.prije_skoka(d, {}, None, {"T001"})
        self.assertNotIn("T001", html)
        self.assertIn("prodao u skok: 3.", html)
        self.assertIn("Bez 1 tokena koji izgledaju namješteno.", html)
        self.assertNotIn("namješteno", G.prije_skoka(d, {}))

    def test_line_says_where_it_ended(self):
        html = walletchart.earnings([(NOW - 86400 * 3, 0), (NOW - 86400, 2.0), (NOW, 3.25)])
        self.assertIn("na kraju +3,25 SOL", html)
        self.assertIn('class="endv', html)
        self.assertEqual(html.count('class="hit"'), 2)


if __name__ == "__main__":
    unittest.main()
