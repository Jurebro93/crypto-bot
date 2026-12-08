"""HK-UZORAK (8.12.2026, Long Tail hackathon H16, H18, H17, H12), offline: each sample on the graduation survival page
says what it is, the tiles and the table agree, the live table does not contradict itself.

1. H16a: "First 30 minutes" names the days it covers and compares its groups with every graduation of the same days
   (computed with the page's own rule; a graduation outside those days does not change the row), EN and HR.
2. H16b: the month section says older months are a partial sample while the production count is missing or says so
   (PARTIAL_MONTHS), above the charts and the table, without any per-month completeness number; EN and HR.
3. H18: the curve's end label and the table's 7-day cell are the same string (the thinned line keeps the step at each
   checkpoint, the label reads the table's value); a launchpad under SMALL_N says "small sample" in its table row and
   under its end label; the totals row has no API call tile (the data window instead, the judges' card one link away)
   and "half are dead after" appears once in the headline area; EN and HR.
"""
import os
import random
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from longtail import store  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from test_longtailui_offline import NOW, _text, build_db  # noqa: E402

DAY = 86400


def _compute(path, now=NOW):
    con = L._ro(path)
    try:
        return L.compute(con, now=now)
    finally:
        con.close()


def _fates(path):
    con = L._ro(path)
    try:
        return L.pool_fates(con)
    finally:
        con.close()


def _add_old_pool(path, days_ago=60, pool="OutsideWindowPooL111111111111111111111111111",
                  token="OutsideWindowMint11111111111111111111111pump"):
    """One graduation long before the sniper window: hourly candles to day 7, alive, no sniper read."""
    con = store.connect(path)
    created = NOW - days_ago * DAY
    created -= created % 3600
    p0 = 5e-5
    con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pool, token, "OLD / SOL", "pumpswap", created, created + 9 * DAY, p0, p0 * 1e9, 12000, p0,
                 "pump.fun"))
    for k in range(170):
        ts = created + k * 3600
        con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, ts, p0, p0, p0, p0, 3000))
    con.commit()
    con.close()


class First30Window(unittest.TestCase):
    """H16a: the first-30-minute section says which days it covers and compares with all graduations of those days."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path, counts={"pump.fun": 300, "letsbonk": 40, "bags": 20}, sniper_share=0.6)
        cls.d = _compute(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _with_sn(self):
        con = sqlite3.connect(self.path)
        pools = {r[0] for r in con.execute("SELECT pool FROM snipers WHERE n_trades > 0")}
        con.close()
        return pools

    def test_comparison_row_covers_exactly_the_window(self):
        d = self.d
        rows = _fates(self.path)
        sn = self._with_sn()
        created = [r["created_ts"] for r in rows if r["pool"] in sn]
        a, b = min(created), max(created)
        self.assertEqual(d["first30_win"], [a, b])
        same = [r for r in rows if a <= r["created_ts"] <= b]
        self.assertEqual(d["first30_all"], L._lite(same, NOW))
        self.assertEqual(d["first30_all"]["n"], len(same))
        self.assertGreater(d["first30_all"]["n"], d["n_snipers"])   # more than the split groups: every graduation

    def test_a_graduation_outside_the_window_does_not_change_the_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "s.db")
            build_db(p, counts={"pump.fun": 300, "letsbonk": 40, "bags": 20}, sniper_share=0.6)
            before = _compute(p)
            _add_old_pool(p)
            after = _compute(p)
        self.assertEqual(after["n"], before["n"] + 1)                 # the page counts the old graduation ...
        self.assertEqual(after["first30_all"], before["first30_all"])  # ... the comparison row does not
        self.assertEqual(after["first30_win"], before["first30_win"])

    def test_page_names_the_days_and_shows_the_row(self):
        d = self.d
        for lang, words in (("en", ("This section covers only graduations from", "All graduations of the same days",
                                    "about the last 30 days")),
                            ("hr", ("Ovaj odjeljak obuhvaća samo bondanja od", "Sva bondanja istih dana",
                                    "otprilike zadnjih 30 dana"))):
            html = L.first30_html(d, lang)
            txt = _text(html)
            for w in words:
                self.assertIn(w, txt, (lang, w))
            self.assertIn(L._date(d["first30_win"][0], lang), txt)
            self.assertIn(L._date(d["first30_win"][1], lang), txt)
            n = L._num(d["first30_all"]["n"], lang)
            self.assertIn(L.T[lang]["fdv_n"].format(n=n), txt)
            # the row comes before the split groups, and once
            self.assertEqual(txt.count(L.T[lang]["f30_all"]), 1)
            self.assertLess(html.index(L.T[lang]["f30_all"]), html.index("<div class=lt-sn>"))
            self.assertNotIn("—", txt)

    def test_unripe_ages_are_a_dash_in_the_comparison_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "young.db")
            # every graduation younger than 7 days: the 7-day cell of the comparison row is a dash, the 24 h one a number
            build_db(p, counts={"pump.fun": 80}, recent=80, sniper_share=1.0, calls_days=1, hostile=False)
            d = _compute(p)
        g = d["first30_all"]
        self.assertGreaterEqual(g["old24"], L.MIN_GROUP)
        self.assertEqual(g["old168"], 0)
        html = L.first30_html(d, "en")
        row = html.split(L.T["en"]["f30_all"], 1)[1].split("</div></div>", 1)[0]
        self.assertIn(f"<strong>{L._pct(g['s24'], 'en')}</strong>", row)
        self.assertIn("7 d<i></i><strong>–</strong>", row)

    def test_old_copy_without_the_row_shows_the_section_as_before(self):
        d = {k: v for k, v in self.d.items() if k not in ("first30_win", "first30_all")}
        for lang in ("en", "hr"):
            html = L.first30_html(d, lang)
            self.assertNotIn(L.T[lang]["f30_all"], html)
            self.assertIn("<div class=lt-sn>", html)

    def test_no_sniper_reads_no_window_sentence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "nosn.db")
            build_db(p, counts={"pump.fun": 40}, sniper_share=0, calls_days=1, hostile=False)
            d = _compute(p)
        self.assertNotIn("first30_win", d)
        html = L.first30_html(d, "en")
        self.assertNotIn("This section covers only", html)
        self.assertIn("Sniper reads are still being collected", html)


class PartialMonths(unittest.TestCase):
    """H16b: older months are a partial sample; the page says so above the month charts and table."""
    SAY = {"en": "Older months are a partial sample, still being filled at night; compare months with care.",
           "hr": "Stariji mjeseci su djelomičan uzorak koji se još dopunjuje noću; mjesece uspoređuj oprezno."}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path, counts={"pump.fun": 200, "letsbonk": 30, "bags": 30})
        cls.d = _compute(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_sentence_while_the_count_is_missing_or_says_partial(self):
        self.assertTrue(L.PARTIAL_MONTHS)   # 8.12.: no production count before the merge: the safe side
        for lang in ("en", "hr"):
            html = L.months_html(self.d, lang)
            self.assertIn(self.SAY[lang], html)
            i = html.index(self.SAY[lang])
            self.assertLess(html.index("<h2 id=months"), i)
            self.assertLess(i, html.index("<svg"))           # above the charts ...
            self.assertLess(i, html.index("<table"))         # ... and above the table
            self.assertEqual(html.count(self.SAY[lang]), 1)
            self.assertNotIn("—", _text(html))

    def test_no_sentence_once_a_count_shows_full_months(self):
        with mock.patch.object(L, "PARTIAL_MONTHS", False):
            for lang in ("en", "hr"):
                html = L.months_html(self.d, lang)
                self.assertNotIn(self.SAY[lang], html)
                self.assertIn("<h2 id=months", html)

    def test_no_month_section_no_sentence(self):
        for lang in ("en", "hr"):
            self.assertEqual(L.months_html({"months": {}}, lang), "")


def _km_group(n_early, n_late, n_after, n_alive, seed=1):
    """A launchpad group through the page's own _group (km, _thin): deaths before 7 d, just before 7 d, just after
    7 d (the curve goes on past 168 h, as the production one does) and survivors; every token 10 days old."""
    rng = random.Random(seed)
    items = []
    for n, lo, hi in ((n_early, 1, 150), (n_late, 150, 167.99), (n_after, 168.01, 169)):
        for _ in range(n):
            e = rng.uniform(lo, hi)
            items.append({"event": e, "last": e})
    items += [{"event": None, "last": 169.5} for _ in range(n_alive)]
    for r in items:
        r.update(peak_x=1.0, created_ts=NOW - 10 * DAY)
    return L._group(items, NOW)


def _page(d, lang):
    with mock.patch.object(L, "summary", return_value=(d, "ok")):
        return L.survival_page(lang, now=NOW)


def _end_labels(html):
    """{launchpad: (number or None, has the small-sample line)} from the survival curve's end labels."""
    html = html.split("<h2 id=curve", 1)[1].split("<h2 id=table", 1)[0]
    out = {}
    for m in re.finditer(r"<text class=lb [^>]*>([^<]*?)(?: ([0-9.,]+ ?%))?(<tspan class=tg[^>]*>[^<]*</tspan>)?</text>",
                         html):
        out[m.group(1)] = (m.group(2), bool(m.group(3)))
    return out


def _table_row(html, lp):
    tab = html.split("<h2 id=table", 1)[1].split("</table>", 1)[0]
    return next(r for r in tab.split("<tr>") if f"<b>{lp}</b>" in r)


class TilesAndLabels(unittest.TestCase):
    """H18: one number for the 7-day end label and the table, one word set for small samples, tiles for a trader."""

    def test_end_label_and_table_cell_are_the_same_string(self):
        # 8.12. live: pump.fun's curve ended "18 %", its table cell said "17 %"; this group has the same shape
        g = _km_group(826, 0, 100, 74)
        self.assertEqual(g["cp"]["168"]["survival"], 0.174)
        d = {"n": g["n"], "computed": NOW, "launchpads": {"pump.fun": g}, "all": g, "fdv": {}, "latest": [],
             "first30": {}, "months": {}, "totals": {}}
        for lang in ("en", "hr"):
            html = _page(d, lang)
            label = _end_labels(html)["pump.fun"][0]
            cells = re.findall(r"<td class=n>([^<]*)(?:<small>[^<]*</small>)?</td>", _table_row(html, "pump.fun"))
            seven = cells[5]   # graduations, 1 h, 6 h, 24 h, 3 d, 7 d
            self.assertEqual(label, seven, lang)
            self.assertEqual(seven, L._pct(0.174, lang))

    def test_thinned_line_passes_through_every_checkpoint_value(self):
        for args in ((826, 0, 100, 74), (2000, 600, 1200, 600), (3000, 1000, 3000, 900)):
            g = _km_group(*args)
            self.assertLessEqual(len(g["curve"]), 400 + 1 + len(L.CPS))
            for cp in L.CPS:
                self.assertEqual(L._s_at(g["curve"], cp), g["cp"][str(cp)]["survival"], (args, cp))

    def test_small_launchpads_say_small_sample_in_the_table_and_under_the_curve(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "s.db")
            build_db(p, counts={"pump.fun": 300, "letsbonk": 9, "bags": 43}, calls_days=1, hostile=False)
            d = _compute(p)
        for lang in ("en", "hr"):
            word = L.T[lang]["small"]
            html = _page(d, lang)
            labels = _end_labels(html)
            self.assertEqual(set(labels), {"pump.fun", "letsbonk", "bags"})
            self.assertFalse(labels["pump.fun"][1], lang)
            self.assertTrue(labels["letsbonk"][1] and labels["bags"][1], lang)
            self.assertEqual(len(re.findall(rf"<tspan class=tg[^>]*>{word}</tspan>", html)), 2)
            for lp in ("letsbonk", "bags"):
                self.assertIn(f"<span class=lt-tag>{word}</span>", _table_row(html, lp))
            self.assertNotIn("lt-tag", _table_row(html, "pump.fun"))
            # the stacked labels never overlap: each starts below the previous one and its small-sample line
            curve = html.split("<h2 id=curve", 1)[1].split("<h2 id=table", 1)[0]
            ys = sorted(float(y) for y in re.findall(r'<text class=lb x=\d+ y="([0-9.]+)"', curve))
            self.assertEqual(len(ys), 3)
            self.assertTrue(all(b - a >= 24 + L.TAG_H for a, b in zip(ys, ys[1:])), ys)   # the two upper are tagged

    def test_totals_row_has_no_api_tile_and_one_half_dead_tile(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "t.db")
            build_db(p, counts={"pump.fun": 200, "letsbonk": 9, "bags": 43}, calls_days=3, hostile=False)
            d = _compute(p)
        tot = d["totals"]
        for lang in ("en", "hr"):
            html = _page(d, lang)
            row = html.split("<div class='lt-hl lt-tot'>", 1)[1].split("</div><p", 1)[0]
            self.assertNotIn("API", row, lang)
            self.assertEqual(row.count("<div><b>"), 4)    # four tiles: the same grid as the headline row
            win = f"{L._month_year(tot['first_ts'], lang)} – {L._month_year(tot['last_ts'], lang)}"
            self.assertIn(f"<b>{win}</b><span>{L.T[lang]['tot'][3]}</span>", row)
            self.assertNotIn(L._num(tot["calls"], lang), row)
            head = html.split("</section>", 1)[1].split("<h2 id=curve", 1)[0]
            self.assertEqual(_text(head).count(L.T[lang]["hl_half"]), 1, lang)
            # the call count stays one link away, right under the tiles
            under = html.split("<div class='lt-hl lt-tot'>", 1)[1].split("<div class=lt-hl>", 1)[0]
            self.assertIn(f"<a href={L.API['en']}>{L.T[lang]['api_link']} →</a>", under)
            self.assertNotIn("—", _text(head))


if __name__ == "__main__":
    unittest.main()
