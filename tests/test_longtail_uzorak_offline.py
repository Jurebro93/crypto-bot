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
4. H17: a drained pool (its pool price says nothing, the FDV of the same reading has fallen) is dead on the page and in
   the report by the same rule; rows that share a name carry the first four characters of the pool address.
5. The static report leaves a checkpoint empty until MIN_GROUP of the group are old enough (one MIN_GROUP).
6. H12: on a phone the checkpoint table keeps names whole and "Latest graduations" shows FDV now and the peak first.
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


def setUpModule():
    # 9.12. (LT2): this file is about the tracker without the Graduation Survival 2 block: today's sections, which the
    # page keeps when longtail/lt2 is missing or fails and for a copy on disk from before it. The page with the block
    # is tests/test_lt2_page_offline.py.
    global _NO_LT2
    _NO_LT2 = mock.patch.object(L, "_lt2", return_value=None)
    _NO_LT2.start()


def tearDownModule():
    _NO_LT2.stop()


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
        self.assertEqual(d["first30_all"], L._lite(same, NOW, entry=False))   # 9.12. (LT2): this row stays as found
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

    def test_a_window_inside_one_month_names_that_month_once(self):
        # review 8.12.: "Dec 2025 – Dec 2025" read oddly when every graduation fell in one month
        d = {"totals": {"n": 30, "launchpads": 1, "months": 1, "first_ts": NOW - 20 * 3600, "last_ts": NOW - 3600,
                        "minute": 0, "snipers": 0, "calls": 5}}
        for lang in ("en", "hr"):
            one = L._month_year(NOW - 3600, lang)
            row = L.totals_html(d, lang).split("<p", 1)[0]
            self.assertIn(f"<b>{one}</b><span>{L.T[lang]['tot'][3]}</span>", row, lang)
            self.assertNotIn(" – ", row, lang)
        d["totals"]["first_ts"] = NOW - 40 * DAY   # two months: both, as before
        self.assertIn(f"<b>{L._month_year(NOW - 40 * DAY, 'en')} – {L._month_year(NOW - 3600, 'en')}</b>",
                      L.totals_html(d, "en"))


DRAINED ="DrainedPooL" + "2" * 33   # 44 characters, a valid pool address shape (linked on the page)


def _add_drained_pool(path, fdv_after=5.0, created_h=2.0, pool=DRAINED,
                      token="DrainedMint" + "2" * 29 + "pump"):
    """The 8 Dec live row (pump.fun, FDV 46.0k $ at graduation, 5 $ now, reserve 0.006 $): readings every 10 minutes;
    at 1 h the liquidity is pulled, the pool's own price jumps far above the graduation price (it says nothing once the
    reserve is empty) while the FDV of the same reading falls to a few dollars."""
    con = store.connect(path)
    created = NOW - int(created_h * 3600)
    p0 = 4.6e-5
    con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (pool, token, "Roman / SOL", "pumpswap", created, created + 60, p0, p0 * 1e9, 12000, p0, "pump.fun"))
    k = 1
    while created + k * 600 <= NOW:
        age = k / 6
        if k < 6:
            pr, fdv, liq = p0 * 1.2, p0 * 1.2 * 1e9, 9000
        else:
            pr, fdv, liq = p0 * 243, fdv_after, 0.006
        con.execute("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (pool, created + k * 600, round(age, 4), pr, fdv, liq, 800, 20000, 10, 200))
        k += 1
    con.commit()
    con.close()


class DrainedPool(unittest.TestCase):
    """H17 (a): the "alive" row with FDV 46k $ -> 5 $ came from the pool price of a drained pool; the same DEAD_PRICE
    rule now reads each live reading by the lower of its pool price and the price its FDV implies (analyze.obs_price),
    in the page (pool_fates) and in the report (analyze.paths) alike."""

    def test_reading_price(self):
        from longtail import analyze as A
        p0, f0 = 4.6e-5, 46000.0
        self.assertEqual(A.obs_price(p0 * 2, None, p0, f0), p0 * 2)       # no FDV in the reading: its price, as before
        self.assertEqual(A.obs_price(p0 * 2, 0, p0, f0), p0 * 2)
        self.assertEqual(A.obs_price(p0 * 2, 92000.0, p0, None), p0 * 2)  # no FDV at graduation: its price
        self.assertAlmostEqual(A.obs_price(p0 * 2, 92000.0, p0, f0), p0 * 2)   # both agree: the same number
        self.assertAlmostEqual(A.obs_price(p0 * 243, 5.0, p0, f0), p0 * 5 / 46000)   # drained: the FDV's fall
        self.assertAlmostEqual(A.obs_price(None, 5.0, p0, f0), p0 * 5 / 46000)

    def test_drained_pool_is_dead_on_the_page_and_in_the_report(self):
        from longtail import analyze as A
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "d.db")
            build_db(p, counts={"pump.fun": 30}, calls_days=1, hostile=False)
            _add_drained_pool(p)
            row = next(r for r in _fates(p) if r["pool"] == DRAINED)
            con = L._ro(p)
            try:
                _row, p0, pts = A.paths(con)[DRAINED]
            finally:
                con.close()
        self.assertIsNotNone(row["event"])                   # was None: "alive" with FDV 5 $
        self.assertAlmostEqual(row["event"], 1.0, places=3)  # the first reading after the liquidity left
        self.assertLess(row["peak_x"], 2)                    # was 243x: the empty pool's price
        self.assertEqual(row["fdv_now"], 5.0)
        ev, _last, _peak = A.fate(p0, pts)
        self.assertEqual(ev, row["event"])                   # one rule for the page and the report

    def test_drained_pool_shows_dead_in_latest_graduations(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "d.db")
            build_db(p, counts={"pump.fun": 30}, calls_days=1, hostile=False)
            _add_drained_pool(p)
            d = _compute(p)
        r = next(x for x in d["latest"] if x["pool"] == DRAINED)
        self.assertIsNotNone(r["event"])
        for lang in ("en", "hr"):
            html = _page(d, lang)
            tr = next(x for x in html.split("<tr>") if DRAINED in x)
            self.assertIn("lt-st d", tr, lang)
            self.assertNotIn("lt-st a", tr, lang)

    def test_a_reading_without_fdv_counts_its_price_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "d.db")
            build_db(p, counts={"pump.fun": 10}, calls_days=1, hostile=False)
            _add_drained_pool(p, fdv_after=None)
            row = next(r for r in _fates(p) if r["pool"] == DRAINED)
        self.assertIsNone(row["event"])

    def test_no_synthetic_pool_moves(self):
        """The test databases' pools read the same FDV as their price (fdv = price x 1e9): none of them changes fate."""
        from longtail import analyze as A
        moved, n = 0, 0
        for seed in (7, 11, 23):
            with tempfile.TemporaryDirectory() as tmp:
                p = os.path.join(tmp, "s.db")
                build_db(p, seed=seed, calls_days=1, hostile=False)
                new = {r["pool"]: (r["event"], r["peak_x"]) for r in _fates(p)}
                with mock.patch.object(A, "obs_price", lambda price, fdv, p0, fdv0: price):
                    old = {r["pool"]: (r["event"], r["peak_x"]) for r in _fates(p)}
            self.assertEqual(set(new), set(old))
            n += len(new)
            for k in new:
                ev_n, pk_n = new[k]
                ev_o, pk_o = old[k]
                same = (ev_n is None) == (ev_o is None) and (ev_n is None or abs(ev_n - ev_o) < 1e-9)
                moved += 0 if same and abs(pk_n - pk_o) < 0.011 else 1
        self.assertEqual(moved, 0, f"{moved} of {n} pools moved")


def _latest_row(name, pool, h=3):
    return {"launchpad": "pump.fun", "name": name, "pool": pool, "created_ts": NOW - h * 3600, "event": None,
            "peak_x": 1.2, "fdv0": 46000, "fdv_now": 52000, "last_ts": NOW - 600}


class DuplicateNames(unittest.TestCase):
    """H17 (b): rows that share a name in "Latest graduations" carry the first four characters of the pool address."""

    def test_only_repeated_names_get_the_pool_suffix(self):
        g = _km_group(150, 0, 0, 50)
        latest = [_latest_row("Roman / SOL", "RoMa" + "1" * 40, 1), _latest_row("ONE / SOL", "OnEx" + "2" * 40, 2),
                  _latest_row("Roman / SOL", "Rx7q" + "3" * 40, 3), _latest_row("Roman / SOL", "Zz9a" + "4" * 40, 4)]
        d = {"n": g["n"], "computed": NOW, "launchpads": {"pump.fun": g}, "all": g, "fdv": {}, "latest": latest,
             "first30": {}, "months": {}, "totals": {}}
        for lang in ("en", "hr"):
            html = _page(d, lang)
            tab = html.split("<h2 id=latest", 1)[1].split("</table>", 1)[0]
            rows = [r for r in tab.split("<tr>") if "<td>" in r]
            self.assertEqual(len(rows), 4)
            for r, suf in zip(rows, ("RoMa", None, "Rx7q", "Zz9a")):
                small = re.findall(r"<small class=lt-pid>([^<]*)</small>", r)
                self.assertEqual(small, [suf] if suf else [], (lang, r))
            self.assertEqual(tab.count("<small class=lt-pid>"), 3)

    def test_unique_names_carry_no_suffix(self):
        g = _km_group(150, 0, 0, 50)
        latest = [_latest_row(f"T{i} / SOL", f"P{i}xx" + "5" * 40, i + 1) for i in range(5)]
        d = {"n": g["n"], "computed": NOW, "launchpads": {"pump.fun": g}, "all": g, "fdv": {}, "latest": latest,
             "first30": {}, "months": {}, "totals": {}}
        for lang in ("en", "hr"):
            self.assertNotIn("lt-pid", _page(d, lang))


class StaticReport(unittest.TestCase):
    """Item 5: the static report (longtail/report.py) leaves a checkpoint empty until MIN_GROUP of the group are old
    enough to have reached it, the same rule as the page; MIN_GROUP is defined once, in longtail/analyze.py."""

    def _summary(self, path, now=NOW):
        from longtail import analyze as A
        con = L._ro(path)
        try:
            return A.summary(con, now=now)
        finally:
            con.close()

    def _all_row(self, html):
        return next(r for r in html.split("<tr>") if r.startswith("<th>all</th>"))

    def test_a_young_group_shows_a_dash_at_seven_days(self):
        from longtail import report
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "y.db")
            build_db(p, counts={"pump.fun": 60}, recent=60, calls_days=1, hostile=False)   # all under 7 days old
            for i in range(5):   # and five that are 60 days old and alive: too few to stand for "7 days"
                _add_old_pool(p, pool=f"OLdPooL{i}" + "3" * 37, token=f"OLdMint{i}" + "3" * 33 + "pump")
            s = self._summary(p)
        a = s["groups"]["all"]
        self.assertEqual(a["old"][168], 5)
        self.assertGreaterEqual(a["old"][1], L.MIN_GROUP)
        self.assertGreater(a["checkpoints"][168]["at_risk"], 0)   # km() alone prints a number there
        cells = re.findall(r"<td>([^<]*)(?:<small>[^<]*</small>)?</td>", self._all_row(report.render(s)))
        cps = dict(zip(report.CHECKPOINTS, cells[1:6]))
        self.assertEqual(cps[168], report.NA)
        self.assertEqual(cps[1], f'{a["checkpoints"][1]["survival"] * 100:.0f}%')

    def test_an_old_group_keeps_every_number_and_a_small_split_shows_dashes(self):
        from longtail import report
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "o.db")
            build_db(p, counts={"pump.fun": 80}, recent=0, calls_days=1, hostile=False)   # all 8-16 days old
            s = self._summary(p)
        html = report.render(s)
        a = s["groups"]["all"]
        for cp in report.CHECKPOINTS:
            c = a["checkpoints"][cp]
            if c["at_risk"]:
                cell = f'<td>{c["survival"] * 100:.0f}%<small> /{c["at_risk"]}</small></td>'
                self.assertIn(cell, self._all_row(html))
        small = [k for k, v in s["groups"].items() if v["n"] < L.MIN_GROUP]
        for k in small:
            row = next(r for r in html.split("<tr>") if r.startswith(f"<th>{k}</th>"))
            self.assertNotIn("%", row, k)

    def test_a_summary_read_back_from_json_is_read_the_same_way(self):
        import json
        from longtail import report
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "y.db")
            build_db(p, counts={"pump.fun": 60}, recent=60, calls_days=1, hostile=False)
            s = self._summary(p)
        old = json.loads(json.dumps(s["groups"]["all"]["old"]))
        self.assertEqual(report._cell(s["groups"]["all"]["checkpoints"][168], old.get("168")), f"<td>{report.NA}</td>")
        self.assertEqual(report._cell({"survival": 0.5, "at_risk": 30}, None), f"<td>{report.NA}</td>")
        self.assertEqual(report._cell({"survival": 0.5, "at_risk": 30}, L.MIN_GROUP), "<td>50%<small> /30</small></td>")

    def test_empty_report_keeps_its_empty_state(self):
        from longtail import report
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "e.db")
            store.connect(p).close()
            html = report.render(self._summary(p))
        self.assertIn("No graduation has a measured path yet.", html)
        self.assertNotIn("<svg", html.split("</style>", 1)[1])

    def test_one_definition_of_the_group_size(self):
        from longtail import analyze as A, provjera
        self.assertIs(L.MIN_GROUP, A.MIN_GROUP)
        self.assertIs(provjera.MIN_GROUP, A.MIN_GROUP)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        defs = []
        for d in ("longtail", "ui"):
            for f in sorted(os.listdir(os.path.join(root, d))):
                if f.endswith(".py"):
                    with open(os.path.join(root, d, f)) as fh:
                        if re.search(r"^MIN_GROUP\s*=", fh.read(), re.M):
                            defs.append(f"{d}/{f}")
        # ui/learnprogress.py has a MIN_GROUP of its own (another page, another meaning)
        self.assertEqual([x for x in defs if x != "ui/learnprogress.py"], ["longtail/analyze.py"])


class PhoneTables(unittest.TestCase):
    """H12: at 390 px the checkpoint table keeps launchpad names and the small-sample badge whole, and "Latest
    graduations" shows FDV now and the peak without scrolling sideways (the launchpad and age fold under the name)."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "p.db")
            build_db(p, counts={"pump.fun": 200, "letsbonk": 9, "bags": 43}, calls_days=1, hostile=False)
            cls.d = _compute(p)
        cls.html = {lang: _page(cls.d, lang) for lang in ("en", "hr")}

    def _phone_css(self, html):
        """The page's own phone block (the site shell has media blocks of its own)."""
        css = html.split("@media(max-width:520px){.lt-row{", 1)[1]
        return css.split("</style>", 1)[0]

    def test_checkpoint_table_keeps_names_and_badges_whole(self):
        for lang, html in self.html.items():
            for lp in ("pump.fun", "letsbonk", "bags"):
                self.assertTrue(_table_row(html, lp).startswith("<td class=lt-nw><span class=lt-dot"), (lang, lp))
            self.assertIn("table.lt td.lt-nw{white-space:nowrap;overflow-wrap:normal}", html)
            self.assertIn(".lt-tag{white-space:nowrap}", html)
            # on a phone the badge goes under the name
            self.assertIn("table.lt td.lt-nw .lt-tag{display:table;", self._phone_css(html))

    def test_latest_graduations_put_fdv_now_and_peak_first_on_a_phone(self):
        for lang, html in self.html.items():
            t = L.T[lang]
            tab = html.split("<h2 id=latest", 1)[1].split("</table>", 1)[0]
            head = re.findall(r"<th( class=[^>]*)?>([^<]*)</th>", tab.split("</tr>", 1)[0])
            self.assertEqual([h for _c, h in head], [t["token"], t["lp"], t["age"], t["status"], t["fdvn"], t["peak"],
                                                     t["fdv0"]], lang)
            self.assertEqual([c for c, _h in head][1:3], [" class=lt-lpc", " class='n lt-lpc'"])   # hidden on a phone
            rows = [r for r in tab.split("<tr>")[2:]]
            self.assertEqual(len(rows), min(25, len(self.d["latest"])))
            for r, p in zip(rows, self.d["latest"]):
                ago = L._ago(NOW - p["created_ts"], lang)
                dot = f"<span class=lt-dot style=\"background:{L.COLOR[p['launchpad']]}\"></span>"
                fold = f"<small class=lt-lpm><span>{dot}{p['launchpad']}</span> · <span>{ago}</span></small>"
                self.assertIn(fold, r)
                cells = re.findall(r"<td[^>]*>(.*?)</td>", r)
                self.assertEqual(cells[4], L._usd(p["fdv_now"]))
                self.assertEqual(cells[5], f"{p['peak_x']:.1f}x")
                self.assertEqual(cells[6], L._usd(p["fdv0"]))
            css = self._phone_css(html)
            self.assertIn("table.lt .lt-lpc{display:none}", css)
            self.assertIn("table.lt td small.lt-lpm{display:block;", css)
            desk = html.split("@media(max-width:520px){.lt-row{", 1)[0]
            self.assertIn(".lt-lpm{display:none}", desk)   # a desktop shows the columns instead
            self.assertNotIn(".lt-lpc{display:none}", desk)

    def test_a_long_unbroken_name_stays_inside_the_token_cell(self):
        """8.12. (review): on a phone the site shell caps the first column at 44vw. With `overflow-wrap:normal` a
        40-character name without a space ran over the Status and FDV columns (measured at 360 px: a 401 px name in
        a 158 px cell). `break-word` breaks only a word that would overflow and sizes the column like `normal` for
        every other name (unlike the shell's `anywhere`, which shrinks the column and breaks ordinary names)."""
        for lang, html in self.html.items():
            self.assertTrue("<td class=lt-tok>" in html, lang)   # assertTrue: a failure must not print the page
            self.assertTrue("table.lt td.lt-tok{overflow-wrap:break-word}" in html, lang)
            self.assertFalse("td.lt-tok{overflow-wrap:normal}" in html, lang)
            self.assertFalse("td.lt-tok{overflow-wrap:anywhere}" in html, lang)


if __name__ == "__main__":   # at the end, so a direct run also defines and runs every class above
    unittest.main()
