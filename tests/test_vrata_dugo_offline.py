"""The quality gate on /dugorocno (8.12., audit app-b-1, app-b-4): a token that does not trade or whose pool is too
thin for its value is on no list; the market cap and the FDV are stored separately and the FDV is labelled. Offline
on synthetic candles."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dugo import run, score as sc, sources, store  # noqa: E402
from kvaliteta import vrata  # noqa: E402
from learn import weights as lw  # noqa: E402
from tests.test_dugo_offline import D, NOW, series  # noqa: E402

# mint: liquidity, value, 24 h volume
TOKS = {
    "FART": (5e5, 2e7, 1e6),
    "GOOD": (5e5, 2e7, 1e6),
    "WAKE": (5e5, 2e7, 1e6),                  # fell hard and woke up, trades
    "OWNR": (30_000, 118e6, 0),               # the owner's example: "30.000 likvidnosti, 118 milijuna, 0 voljoma"
    "THIN": (150_000, 118e6, 1e6),            # trades, but the pool is too thin for the value
    "QUIET": (5e5, 2e7, 0),                   # a healthy pool nobody trades in
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        p = mock.patch.dict(os.environ, {"KVALITETA_DB": os.path.join(self.tmp, "kvaliteta.db")})
        p.start()
        self.addCleanup(p.stop)
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        self._old = lw.LEARNED_DIR
        lw.LEARNED_DIR = self.tmp
        self.addCleanup(lambda: setattr(lw, "LEARNED_DIR", self._old))
        self.path = os.path.join(self.tmp, "dugo.db")
        self.con = store.connect(self.path)
        self.addCleanup(self.con.close)
        self.cfg = run.config()
        sol = series(300, 100, 0.001, 0.03, seed=11)
        self.cfg["temelj"] = {"SOL": "SOL"}
        self.cfg["uzori"] = {"FART": "FART"}
        solref = {c[0]: c[4] for c in sol}
        self.con.executemany("INSERT INTO ref VALUES ('SOL',?,?)", list(solref.items()))
        self.con.executemany("INSERT INTO ref VALUES ('BTC',?,?)", list(solref.items()))
        for m, (liq, mc, vol) in TOKS.items():
            # the same price history for every token (fell hard, woke up), so only the market numbers tell them apart
            cs = series(300, 1, 0.0, 0.04, seed=20, ref=solref, beta=1.2, dips=[(150, -0.85)])
            cs = cs[:-25] + [(d, p * 1.6, p * 1.7, p * 1.5, p * 1.6, 3e5) for d, p, *_ in cs[-25:]]   # woke up
            store.put_candles(self.con, m, cs)
            self.con.execute("""INSERT INTO tokens (mint, symbol, source, first_seen, last_dex, liquidity, mcap, vol24,
                buys24, sells24, ch24, candles_ts, created_ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                             (m, m, "test", NOW, NOW, liq, mc, vol, 600, 400, 2, NOW, NOW - 300 * D))
        self.con.commit()

    def listed(self, now=NOW):
        out = run.rank(self.con, self.cfg, now)
        return {k: {m for m, _ in v} for k, v in out.items()}


class Popisi(Base):
    def test_before_the_gate_the_own_rule_took_them(self):
        f = {"starost_d": 300, "pad_od_vrha": -0.9, "od_dna_30d": 0.5}
        self.assertTrue(sc.eligible("budjenje", f, 30_000, 118e6, self.cfg))       # the finding: nothing about volume
        with mock.patch.object(run, "gate", lambda *a, **k: {}):
            got = self.listed()
        self.assertTrue({"OWNR", "THIN", "QUIET"} <= got["budjenje"])

    def test_dead_and_thin_tokens_are_on_no_list(self):
        got = self.listed()
        every = set().union(*got.values())
        self.assertEqual(every & {"OWNR", "THIN", "QUIET"}, set())
        self.assertTrue({"GOOD", "WAKE"} <= got["budjenje"])
        self.assertEqual(store.gate_out(self.con), {"OWNR": vrata.BEZ_TRGOVANJA, "THIN": vrata.TANKA_LIKVIDNOST,
                                                    "QUIET": vrata.BEZ_TRGOVANJA})
        # nothing is deleted and nothing is called dead: the token and its candles stay, the status is as it was
        self.assertEqual(self.con.execute("SELECT status FROM tokens WHERE mint='OWNR'").fetchone()[0], "ok")
        self.assertGreater(self.con.execute("SELECT COUNT(*) FROM candles WHERE mint='OWNR'").fetchone()[0], 200)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM snap WHERE mint IN ('OWNR','THIN','QUIET')").fetchone()[0], 0)
        # the demo long-term book opens nothing in them
        run.book(self.con, self.cfg, NOW)
        booked = {m for (m,) in self.con.execute("SELECT mint FROM book")}
        self.assertTrue(booked)
        self.assertEqual(booked & {"OWNR", "THIN", "QUIET"}, set())

    def test_it_returns_by_itself_and_an_edge_token_does_not_flap(self):
        self.listed()
        self.con.execute("UPDATE tokens SET vol24=1e6, last_dex=? WHERE mint='QUIET'", (NOW + D,))
        self.con.execute("UPDATE tokens SET vol24=?, last_dex=? WHERE mint='GOOD'", (vrata.VOL24 * 0.9, NOW + D))
        self.con.execute("UPDATE tokens SET vol24=?, last_dex=? WHERE mint='OWNR'", (vrata.VOL24 * 0.9, NOW + D))
        self.con.execute("UPDATE tokens SET liquidity=118e6*0.01, last_dex=? WHERE mint='OWNR'", (NOW + D,))
        self.con.execute("UPDATE tokens SET last_dex=?", (NOW + D,))
        got = self.listed(NOW + D)
        self.assertIn("QUIET", got["budjenje"])                    # trades again: back
        self.assertIn("GOOD", got["budjenje"])                     # was listed yesterday, just under: stays
        self.assertNotIn("OWNR", got["budjenje"])                  # was not listed: the same number does not let it in
        self.assertNotIn("QUIET", store.gate_out(self.con))

    def test_gate_unreadable_changes_nothing(self):
        with mock.patch.object(vrata, "ocijeni", side_effect=RuntimeError("x")):
            got = self.listed()
        self.assertTrue({"OWNR", "THIN", "QUIET", "GOOD"} <= got["budjenje"])
        self.assertEqual(store.gate_out(self.con), {})

    def test_page_shows_volume_and_no_dead_row(self):
        self.listed()
        self.con.commit()
        from ui import dugo as page
        old_db, old_cfg = store.DB, run.config
        store.DB, run.config = self.path, (lambda: self.cfg)
        try:
            body = page.page({})[1]
        finally:
            store.DB, run.config = old_db, old_cfg
        bud = body[body.index("<h2>Bude se</h2>"):body.index("<h2", body.index("<h2>Bude se</h2>") + 4)]
        self.assertIn("Volumen 24 h", bud)
        self.assertIn("WAKE", bud)
        for gone in ("OWNR", "THIN", "QUIET"):
            self.assertNotIn(f">{gone}<", body)
        self.assertIn("Nije na popisima (3)", body)
        self.assertNotIn("10.000", body.replace("\xa0", " "))     # the note gives the reason, never the gate's numbers
        self.assertNotIn("0,2 %", body.replace("\xa0", " "))


class Vrijednost(Base):
    def pairs(self):
        base = {"txns": {"h24": {"buys": 5, "sells": 4}}, "priceChange": {"h24": 1.0}, "volume": {"h24": 1e6},
                "liquidity": {"usd": 5e5}, "pairCreatedAt": (NOW - 300 * D) * 1000, "url": "u"}
        return {"FART": dict(base, baseToken={"symbol": "FART", "name": "Fart"}, pairAddress="p1", marketCap=2e7, fdv=2.5e7),
                "GOOD": dict(base, baseToken={"symbol": "GOOD", "name": "Good"}, pairAddress="p2", marketCap=None, fdv=118e6)}

    def collect(self):
        with mock.patch.object(sources, "universe", lambda cfg, now: {}), \
                mock.patch.object(sources, "gecko_top", lambda *a, **k: []), \
                mock.patch.object(sources, "dex_best", lambda mints: self.pairs()), \
                mock.patch.object(sources, "candles", lambda *a, **k: []), \
                mock.patch.object(sources, "holders_birdeye", lambda m: None), \
                mock.patch.object(sources, "btc_closes", lambda: {}), \
                mock.patch.object(store, "import_seed", lambda con, now=None: 0), \
                mock.patch.object(run, "_log", lambda m: None):
            run.collect(self.con, self.cfg, NOW, candle_budget=0)

    def test_market_cap_and_fdv_are_stored_separately(self):
        self.collect()
        got = {m: (mc, fdv) for m, mc, fdv in self.con.execute("SELECT mint, mcap, fdv FROM vrijednost")}
        self.assertEqual(got, {"FART": (2e7, 2.5e7), "GOOD": (None, 118e6)})
        self.assertEqual(store.fdv_only(self.con), {"GOOD"})
        # the older column keeps its meaning (every reader of it works as before)
        self.assertEqual(self.con.execute("SELECT mcap FROM tokens WHERE mint='GOOD'").fetchone()[0], 118e6)
        self.assertEqual(len(self.con.execute("PRAGMA table_info(tokens)").fetchall()), 17)
        self.assertEqual(len(self.con.execute("PRAGMA table_info(snap)").fetchall()), 10)

    def test_page_labels_the_fdv_only_when_there_is_no_market_cap(self):
        self.collect()
        self.con.execute("UPDATE tokens SET liquidity=5e5")
        self.listed()
        self.con.commit()
        from ui import dugo as page
        from ui.html import esc
        from ui.tokens import FDV_TITLE
        mark = f' <span class=mut title="{esc(FDV_TITLE)}">FDV</span>'     # the mark says what an FDV is
        self.assertIn("potpuno razrijeđena vrijednost", FDV_TITLE)
        self.assertEqual(page._val(118e6, True)[0], "$118.00M" + mark)
        self.assertEqual(page._val(2e7, False)[0], "$20.00M")
        self.assertEqual(page._val(None, True)[0], "–")
        old_db, old_cfg = store.DB, run.config
        store.DB, run.config = self.path, (lambda: self.cfg)
        try:
            body = page.page({})[1]
        finally:
            store.DB, run.config = old_db, old_cfg
        self.assertEqual(body.count("$118.00M" + mark) > 0, True)
        self.assertNotIn("$20.00M" + mark, body)

    def test_database_from_before_the_tables_reads_as_before(self):
        import sqlite3
        path = os.path.join(self.tmp, "staro.db")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE tokens (mint TEXT PRIMARY KEY, mcap REAL)")
        self.assertEqual(store.fdv_only(con), set())
        self.assertEqual(store.gate_out(con), {})
        con.close()


if __name__ == "__main__":
    unittest.main()
