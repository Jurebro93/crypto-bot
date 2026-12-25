"""The wallet page as pictures (25.12.): which blocks a rich, a thin and an insajderi-only wallet get, what it says when
history was not read, the English copy and that the page asks no network. ui/skokpodaci is the real module on a
synthetic insajderi.db (until the merge it was a stub)."""
import json
import os
import re
import sys
import shutil
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402,F401
import ui  # noqa: E402
from insajderi import store as istore  # noqa: E402
from ui import data, i18n, novgraf, pages, skokpodaci  # noqa: E402
from wallets import store as wstore  # noqa: E402

from tests.test_novgraf_offline import skok, text  # noqa: E402

NOW = 1_800_000_000
D = 86400
# real-looking addresses (base58, 44 characters): short() and the English layer treat them like the live ones
RICH, THIN, FOUR, ONLY, NONE, PAIR = (c + "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAs" for c in "RTFNZP")
STATS = {"positions": 45, "closed": 33, "open": 5, "win_rate": 0.62, "closed_pnl_sol": 14.2, "roi_on_cost": 0.31,
         "median_hold_min": 95, "median_buy_sol": 0.8, "trades_per_day": 4.1, "history_days": 32, "top_trade_share": 0.3,
         "profit_factor": 2.1, "median_roi": 0.12, "big_wins": 3}
ROI = (0.4, -0.3, 1.4, -0.7, 0.2, 0.8, 5.2, -0.1, 0.3, -0.95)


def make_db(tmp, now=NOW):
    path = os.path.join(tmp, "wallets.db")
    con = wstore.connect(path)

    def wal(w, n_closed, n_open=0, stats=None):
        con.execute("INSERT INTO wallets (wallet, first_seen, last_seen, scored_at, stats, labels, score) VALUES (?,?,?,?,?,?,?)",
                    (w, now - 40 * D, now, now, json.dumps(stats) if stats else None, "[]", 62 if stats else None))
        rows = []
        for i in range(n_closed + n_open):
            t = now - (n_closed + n_open - i) * 20 * 3600 + (i % 5) * 1800
            cost = 0.3 + (i * 7 % 11) / 5
            mint = f"{w[0]}Mint111111111111111111111111111111111{i + 111}"
            rows.append((w, f"{w}b{i}", t, mint, 1000.0, -cost, "buy"))
            if i < n_closed:
                rows.append((w, f"{w}s{i}", t + (120, 1500, 9000, 30000, 200000, 900000)[i % 6], mint, -1000.0,
                             cost * (1 + ROI[i % 10]), "sell"))
        con.executemany("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", rows)
    wal(RICH, 37, 5, STATS)
    wal(FOUR, 4, 1, dict(STATS, closed=4, open=1, positions=5))
    wal(PAIR, 2, 0, dict(STATS, closed=2, open=0, positions=2))
    wal(THIN, 1, 1)
    con.commit()
    con.close()
    return path


def make_jumps(tmp):
    """insajderi.db: nine jumps of RICH, three of ONLY, and names for every token whose address does not end in 7."""
    path = os.path.join(tmp, "insajderi.db")
    con = istore.connect(path)
    rows = [(RICH, skok(i, "oba" if i % 3 else "prije", sol_out=0.4 + i * 0.5)) for i in range(1, 10)]
    rows += [(ONLY, skok(1)), (ONLY, skok(4, "prije")), (ONLY, skok(6, "prodao", kind="call"))]
    for n, (w, x) in enumerate(rows):
        con.execute("INSERT INTO i2_events (eid, kind, token, symbol, t0, mcap0, peak_mc, peak_x, peak_ts, n_part) "
                    "VALUES (?,?,?,?,?,?,?,?,?,1)", (f"e{n}", x["kind"], x["token"], x["symbol"], x["t0"], x["mcap0"],
                                                     x["peak_mc"], x["peak_x"], x["peak_ts"]))
        con.execute("INSERT INTO i2_part (eid, wallet, buy_ts, sol_in, sol_out, first_sell_ts, bought_before, sold_into) "
                    "VALUES (?,?,?,?,?,?,?,?)", (f"e{n}", w, x["buy_ts"], x["sol_in"], x["sol_out"], x["first_sell_ts"],
                                                 int(x["vrsta"] != "prodao"), x["sold_into"]))
    for i in range(111, 160):
        m = f"RMint111111111111111111111111111111111{i}"
        if not m.endswith("7"):
            con.execute("INSERT INTO i2_events (eid, kind, token, symbol, t0) VALUES (?,?,?,?,?)",
                        (m, "jump", m, "TKN" + m[-3:], NOW - 90 * D))
    con.commit()
    con.close()
    return path


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.path = make_db(cls.tmp)
        cls.jumps = make_jumps(cls.tmp)

    def render(self, addr, qs=None, mod=None):
        groups = dict(data.GROUPS)
        mod = mod or skokpodaci
        try:
            none = [os.path.join(self.tmp, "none.db")]
            for g in ("hype", "rug", "paper"):
                data.GROUPS[g] = none
            data.GROUPS["wallets"] = [self.path]
            with mock.patch.object(wstore, "DB", self.path), mock.patch.object(data, "WALLET_DB", self.path), \
                    mock.patch.dict(os.environ, {"INSAJDERI_DB": self.jumps}), \
                    mock.patch.dict(sys.modules, {"ui.skokpodaci": mod}), \
                    mock.patch.object(ui, "skokpodaci", mod, create=True), \
                    mock.patch("ui.pravitrade.followed_wallets", return_value=set()), \
                    mock.patch("wallets.prices.sol_prices", return_value={}), \
                    mock.patch("time.time", return_value=NOW), \
                    mock.patch("socket.create_connection", side_effect=AssertionError("network")):
                return pages.wallet(addr, qs or {})[1]
        finally:
            data.GROUPS.clear()
            data.GROUPS.update(groups)


class Blocks(Base):
    def heads(self, html):
        return re.findall(r"<h2[^>]*><span>([^<]+)</span>", html)

    def test_rich(self):
        html = self.render(RICH)
        self.assertEqual(self.heads(html), ["Kako je zarađivao", "Rezultat po tokenu", "Dobici i gubici", "Koliko drži",
                                            "Prije skoka", "Zadnji tradeovi", "Više o njemu"])
        self.assertIn("Ostali tokeni: 27", html)
        self.assertIn("grafovi iz svih spremljenih tradeova", html)       # 33 scored, 37 saved
        self.assertIn("Obično uloži", html)
        self.assertIn("otvorenih 5, zatvorenih 33", html)
        self.assertEqual(html.count("Sve pozicije kao popis"), 1)
        self.assertNotIn('class="ws"', html)                                # the squares gave way to the columns
        self.assertIn("TKN152", html)
        self.assertEqual(html.count('id="prije-skoka"'), 1)

    def test_bars_and_rest_are_the_last_point_of_the_line(self):
        html = self.render(RICH)
        part = html[html.index("<ul class=ng-b"):]
        part = part[:part.index("</ul>")]
        vals = [float(v.replace("−", "-").replace("+", "").replace(",", "."))
                for v in re.findall(r'class="v [a-z]*">([^<\s\u00a0]+)', part)]
        self.assertEqual(len(vals), 11)
        end = float(re.search(r'class="endv".*?class="n">([^<]+) SOL', html).group(1).replace("−", "-").replace("+", "").replace(",", "."))
        self.assertAlmostEqual(sum(vals), end, delta=0.06)

    def test_thin_wallets_get_less_never_an_empty_chart(self):
        four = self.render(FOUR)
        self.assertEqual(self.heads(four), ["Kako je zarađivao", "Rezultat po tokenu", "Svaka zatvorena pozicija",
                                            "Zadnji tradeovi", "Više o njemu"])
        self.assertNotIn("iz zadnje ocjene, a grafovi", four)
        pair = self.render(PAIR)
        self.assertIn("Premalo zatvorenih pozicija za graf.", pair)
        self.assertNotIn("<svg viewBox", pair)
        self.assertIn('class="ws"', pair)
        thin = self.render(THIN)
        self.assertIn("Još nije analiziran", thin)
        self.assertNotIn("u sljedećem krugu", thin)
        self.assertNotIn('class="ws"', thin)
        self.assertNotIn("<svg viewBox", thin)

    def test_known_only_around_jumps(self):
        html = self.render(ONLY)
        self.assertEqual(self.heads(html), ["Prije skoka", "Više o njemu"])
        self.assertIn("Još nije analiziran", html)
        self.assertIn("Vidjeli smo ga samo oko skokova cijene", html)
        self.assertNotIn("nema u registru", html)
        self.assertNotIn("Pratimo ga", html)
        reg = self.render(ONLY, {"v": "registar"})
        self.assertIn("Viđen oko skokova cijene", reg)
        self.assertNotIn("Nema zapisa gdje je viđen", reg)
        for v in ("ocjena", "brojke", "povijest", "pozicije"):
            self.assertIn("/wallet/" + ONLY, self.render(ONLY, {"v": v}))

    def test_unknown_and_missing_module(self):
        self.assertIn("nema u registru", self.render(NONE))
        broken = types.ModuleType("ui.skokpodaci")                         # no functions at all
        html = self.render(RICH, mod=broken)
        self.assertIn("Rezultat po tokenu", html)
        self.assertNotIn("Prije skoka</span>", html)
        self.assertIn("nema u registru", self.render(ONLY, mod=broken))

    def test_wording(self):
        for a in (RICH, FOUR, THIN, ONLY):
            t = text(self.render(a)).lower()
            self.assertNotRegex(t, r"insajder|insider|prevarant|scam")
            self.assertNotRegex(t, r"x\.com|twitter|@")

    def test_icons_only_from_disk(self):
        html = self.render(RICH)
        for src in re.findall(r"<img[^>]+src=\"([^\"]+)", html):
            self.assertTrue(src.startswith("/img/t/"))

    def test_positions_page_names_and_icons(self):
        with mock.patch.object(skokpodaci, "imena", side_effect=skokpodaci.imena) as asked:
            html = self.render(RICH, {"v": "pozicije"})
        self.assertEqual(html.count("class=ng-n"), 42)
        self.assertIn("TKN114", html)
        self.assertEqual([len(c.args[0]) for c in asked.call_args_list], [42])   # one look-up for the whole page


class English(Base):
    def test_every_segment_is_in_the_checked_in_dictionary(self):
        bad = {}
        for a in (RICH, FOUR, PAIR, THIN, ONLY):
            page = "<main>" + self.render(a) + "</main>"
            seen = []
            with mock.patch.object(i18n, "_auto", {}), mock.patch.object(i18n, "_queue", lambda k, label=False: seen.append(k)):
                tok = i18n.LANG.set("en")
                try:
                    out = i18n.translate(page)
                    self.assertEqual((a, i18n.last_missing(), seen), (a, 0, []))
                finally:
                    i18n.LANG.reset(tok)
            for hr in ("Prije skoka", "Dobici", "Koliko drži", "uložio", "tokenu", "Prikaži"):
                if hr in text(out):
                    bad.setdefault(a, []).append(hr)
        self.assertEqual(bad, {})


class News(unittest.TestCase):
    def test_one_entry_in_two_languages(self):
        with open(os.path.join(ROOT, "share", "novosti.json"), encoding="utf-8") as f:
            rows = [r for r in json.load(f) if "novčanik" in r["naslov"].lower() and r["datum"] == "2026-12-25"]
        self.assertEqual(len(rows), 1)
        self.assertTrue(all(rows[0].get(k) for k in ("naslov", "tekst", "naslov_en", "tekst_en")))


if __name__ == "__main__":
    unittest.main()
