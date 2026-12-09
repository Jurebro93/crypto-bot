"""Revizija 7.12., paket BNB (prijedlozi 1 i 3 na BNB stranicama), 8.12.:

  * the quality gate (kvaliteta/vrata) on the BNB list, the BNB token pages and the /pregled BNB chips: a token that
    does not trade or whose liquidity is too thin for its value leaves the list (stored rows stay); the classes the
    blacklist missed (governance, index fund, SPV, pegged, company shares) are not meme coins; "meme coin" only with
    positive evidence, the other tokens we follow under their own heading;
  * a row is never shown with values older than the page says: a refresh every pass (free DexScreener, never
    GeckoTerminal / CoinGecko), the stamp is the oldest row's time, the 48 h rule only while there is no refresh;
  * the 24 h change only from candles of the last hours (or the refresh's own 24 h change), never from old candles
    or for a pool younger than a day;
  * /pregled: a +200 % pump is 3,0x, no bad print, no token that has left the list;
  * the /bnb tile counts the pumps of the last 24 h; the e-mail says what its funnel numbers are and counts the
    wallets as /bnb does;
  * a real zero volume reads "0 $" / "$0", a dash only when the value is missing.
Offline: synthetic bnb.db, no network."""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bnb import izvor, pogled, pumpe, run, store  # noqa: E402
from ui import bnbmreza as B  # noqa: E402

NOW = 1_800_000_000
H, D = 3600, 86400


def addr(i, suffix=""):
    a = f"{i:040x}"
    return "0x" + (a[:40 - len(suffix)] + suffix if suffix else a)


GOOD = addr(1, "4444")        # a four.meme launch: positive meme evidence
DOGGY = addr(2)               # "Doggy Inu": meme evidence by name
PLAIN = addr(3)               # trades, no evidence either way: "other tokens we follow"
ZEROVOL = addr(4)             # 118 M $, 30k $ liquidity, nothing traded (the owner's case)
THIN = addr(5)                # 50 M $ on 20k $ of liquidity
HYNIX = addr(6)               # "SK Hynix": a company share
DTF = addr(7)                 # "Reserve AI Power DTF (BSC)": an index fund
RUG = addr(8, "7777")         # listed yesterday, rugged since: the refresh sees 0,02 $ of liquidity
GONE = addr(9)                # DexScreener no longer answers for it: its values grow old


def tok(con, t, sym, name, mcap, liq, vol, seen, fdv=None, created=None):
    con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, dex, mcap, fdv, liq, vol24, seen_ts, pool_created, "
                "meme) VALUES ('bsc',?,?,?,'pancakeswap_v2',?,?,?,?,?,?,1)", (t, sym, name, mcap, fdv, liq, vol, seen,
                                                                             created))


def stanje(con, t, ts, price=1.0, mcap=None, liq=None, vol=None, chg=None, created=None, fdv=None):
    con.execute("INSERT OR REPLACE INTO bnb_stanje (chain, token, pool, price, mcap, fdv, liq, vol24, chg24, "
                "pool_created, ts) VALUES ('bsc',?,?,?,?,?,?,?,?,?,?)", (t, "0xp", price, mcap, fdv, liq, vol, chg,
                                                                         created, ts))


def build(path, with_refresh=True):
    con = store.connect(path)
    seen = NOW - 20 * H   # the last discovery, 20 h ago
    tok(con, GOOD, "GOOD", "Good Launch", 40e6, 2e6, 3e6, seen, created=NOW - 30 * D)
    tok(con, DOGGY, "DOGGY", "Doggy Inu", 30e6, 1e6, 2e6, seen, created=NOW - 30 * D)
    tok(con, PLAIN, "PLN", "Plain Protocol", 20e6, 1e6, 5e5, seen, created=NOW - 30 * D)
    tok(con, ZEROVOL, "ZEROVOL", "Zero Vol", 118e6, 30_000, 0, seen)
    tok(con, THIN, "THIN", "Thin Pool", 50e6, 20_000, 5e5, seen)
    tok(con, HYNIX, "SKHYB", "SK Hynix", 15e6, 5e5, 4e5, seen)
    tok(con, DTF, "POWER", "Reserve AI Power DTF (BSC)", 1.6e6, 2e5, 3e4, seen)
    tok(con, RUG, "LAURA", "Forever Laura", 82e6, 1.5e6, 8e7, seen)
    tok(con, GONE, "GONE", "Gone Away", 10e6, 5e5, 3e5, seen)
    if with_refresh:   # the pass 1 h ago answered for every listed token but GONE
        for t, mc, lq, v in ((GOOD, 41e6, 2e6, 3e6), (DOGGY, 30e6, 1e6, 2e6), (PLAIN, 20e6, 1e6, 5e5),
                             (ZEROVOL, 118e6, 30_000, 0), (THIN, 50e6, 20_000, 5e5), (HYNIX, 15e6, 5e5, 4e5),
                             (DTF, 1.6e6, 2e5, 3e4), (RUG, None, 0.02, 8.9e7)):
            stanje(con, t, NOW - H, mcap=mc, liq=lq, vol=v, chg=4.2, created=NOW - 30 * D)
    con.commit()
    con.close()


class Db(unittest.TestCase):
    REFRESH = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "bnb.db")
        build(self.path, self.REFRESH)
        self.env = mock.patch.dict(os.environ, {"BNB_DB": self.path})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def con(self):
        return store.connect(self.path)


# ---------- 1. the gate and the meme claim ---------------------------------------------------------------------------

class Gate(Db):
    def test_only_traded_real_memes_and_tokens_stay(self):
        rows = pogled.token_list(now=NOW)
        syms = [r["symbol"] for r in rows]
        self.assertEqual(syms, ["GOOD", "DOGGY", "PLN"])   # biggest market cap first
        for gone in ("ZEROVOL", "THIN", "SKHYB", "POWER", "LAURA", "GONE"):
            self.assertNotIn(gone, syms)
        by = {r["symbol"]: r for r in rows}
        self.assertTrue(by["GOOD"]["meme"] and by["DOGGY"]["meme"])
        self.assertFalse(by["PLN"]["meme"])
        # nothing is deleted: the stored rows are all still there
        con = self.con()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM bnb_tokens").fetchone()[0], 9)
        con.close()

    def test_meme_rules(self):
        for sym, name in (("SKHYB", "SK Hynix"), ("ANTB", "Anthropic"), ("qntb", "Quantinuum"),
                          ("AGT", "Alaya Governance Token"), ("xOPAI", "Paimon Tradable OpenAI SPV Token"),
                          ("POWER", "Reserve AI Power DTF (BSC)"), ("TT", "BSC-Peg Thunder Token"),
                          ("B13B", "CEA Industries"), ("CELL", "Cellframe ERC20 v2")):
            self.assertFalse(pumpe.meme(sym, name)[0], name)
        for sym, name in (("FLOKI", "FLOKI"), ("BabyDoge", "Baby Doge Coin"), ("WKC", "WIKI CAT"), ("SI", "Super Inu")):
            self.assertTrue(pumpe.meme(sym, name)[0], name)
            self.assertTrue(pumpe.meme_dokaz(addr(50), sym, name), name)
        self.assertTrue(pumpe.meme_dokaz(addr(51, "4444"), "B", "B"))
        self.assertTrue(pumpe.meme_dokaz(addr(52, "7777"), "X", "X"))
        self.assertTrue(pumpe.meme_dokaz(addr(53), "哈基米", "哈基米"))
        self.assertFalse(pumpe.meme_dokaz(addr(54), "ARK", "ARK"))
        self.assertFalse(pumpe.meme_dokaz(addr(55), "Q", "Quack AI Token"))

    def test_public_list_sections_and_claim(self):
        for lang, other, lead in (("en", "Other BNB Chain tokens we follow", "2 meme coins on BNB Chain"),
                                  ("hr", "Ostali BNB Chain tokeni koje pratimo", "2 meme coina na BNB Chainu")):
            html = B.public_list(lang, now=NOW)
            self.assertIn(lead, html)
            self.assertIn(other, html)
            self.assertLess(html.index("GOOD"), html.index(other))
            self.assertLess(html.index(other), html.index("PLN"))
            for gone in ("ZEROVOL", "SKHYB", "Forever Laura"):
                self.assertNotIn(gone, html)
            text = re.sub(r"<[^>]+>", " ", html)
            self.assertNotRegex(text, r"0[.,]2 ?%|10[.,]?000|\bthreshold|\bprag")   # never a threshold

    def test_app_list_sections(self):
        _t, body = B.app_list({}, now=NOW)
        self.assertIn("Meme coini na BNB Chainu: 2. Ostali tokeni koje pratimo: 1.", body)
        self.assertNotIn("drugih tokena", body)   # 8.12. (review): no "1 drugih tokena"
        self.assertIn("Ostali BNB Chain tokeni koje pratimo", body)
        self.assertNotIn("ZEROVOL", body)
        _t, rast = B.app_list({"v": "rast"}, now=NOW)
        self.assertNotIn("Ostali BNB Chain tokeni", rast)   # the sorted views keep one list

    def test_token_page_out_of_tracking(self):
        d = pogled.token(ZEROVOL, now=NOW)
        self.assertFalse(d["token"]["prati"])
        self.assertEqual(d["token"]["kod"], "bez_trgovanja")
        en = B.public_token(ZEROVOL, "en", now=NOW)
        self.assertIn("Out of tracking.", en)
        self.assertIn("The token barely trades.", en)
        hr = B.public_token(ZEROVOL, "hr", now=NOW)
        self.assertIn("Izvan praćenja.", hr)
        self.assertIn("Tokenom se gotovo ne trguje.", hr)
        _t, app = B.app_token(ZEROVOL, {}, now=NOW)
        self.assertIn("Izvan praćenja.", app)
        self.assertNotIn("Izvan praćenja", B.public_token(GOOD, "hr", now=NOW))
        g = pogled.token(GONE, now=NOW)["token"]   # values too old for the list
        self.assertEqual((g["prati"], g["kod"]), (False, "nema_podataka"))
        self.assertTrue(pogled.token(GOOD, now=NOW)["token"]["prati"])

    def test_gate_unreadable_changes_nothing(self):
        with mock.patch.object(pogled, "presuda", return_value=None):
            syms = {r["symbol"] for r in pogled.token_list(now=NOW)}
        self.assertIn("ZEROVOL", syms)   # as before 8.12.
        self.assertNotIn("GONE", syms)   # the freshness rule still holds


# ---------- 2. stale values ------------------------------------------------------------------------------------------

class Fresh(Db):
    def test_refresh_hides_a_rug_and_unanswered_tokens_and_stamps_the_oldest(self):
        rows = pogled.token_list(now=NOW)
        self.assertNotIn("LAURA", [r["symbol"] for r in rows])   # 0,02 $ of liquidity, no market cap
        self.assertNotIn("GONE", [r["symbol"] for r in rows])    # 20 h old values behind 1 h old ones
        self.assertEqual(pogled.as_of(rows), NOW - H)
        self.assertEqual({r["seen_ts"] for r in rows}, {NOW - H})
        self.assertEqual(rows[0]["mcap"], 41e6)   # the refresh's value, not the discovery's
        html = B.public_list("en", now=NOW)
        self.assertIn("Updated " + B._utc(NOW - H, "en"), html)

    def test_stamp_is_never_newer_than_a_row(self):
        con = self.con()
        stanje(con, DOGGY, NOW - 5 * H, mcap=30e6, liq=1e6, vol=2e6)
        con.commit()
        con.close()
        rows = pogled.token_list(now=NOW)
        self.assertIn("DOGGY", [r["symbol"] for r in rows])
        self.assertEqual(pogled.as_of(rows), NOW - 5 * H)

    def test_refresh_reads_dexscreener_only_30_a_call(self):
        con = self.con()
        calls = []

        def ds_tokens(chain, addrs, ttl=60):
            calls.append(list(addrs))
            return [{"chainId": "bsc", "dexId": "pancakeswap", "labels": [], "pairAddress": "0x" + "9" * 40,
                     "baseToken": {"address": a, "symbol": "S", "name": "N"},
                     "quoteToken": {"address": "0xbb4cdb9cbd36b01bd1cbaebf2de08d9173bc095c", "symbol": "WBNB"},
                     "priceUsd": "0.5", "marketCap": 2e6, "fdv": 2e6, "liquidity": {"usd": 1e5}, "volume": {"h24": 5e4},
                     "priceChange": {"h24": -3.5}, "pairCreatedAt": (NOW - 9 * D) * 1000} for a in addrs]
        for i in range(40):
            tok(con, addr(100 + i), f"M{i}", f"Meme Cat {i}", 1e6, 1e5, 5e4, NOW - 20 * H)
        con.commit()
        from dexscreener import client as ds
        with mock.patch.object(ds, "tokens", side_effect=ds_tokens), \
                mock.patch.object(izvor, "gt", side_effect=AssertionError("no GeckoTerminal / CoinGecko call")):
            n, asked = pumpe.osvjezi(con, store.config(), NOW, log=lambda *_: None)
        self.assertEqual(asked, 49)
        self.assertEqual(len(calls), 2)             # ceil(49 / 30)
        self.assertTrue(all(len(c) <= 30 for c in calls))
        r = con.execute("SELECT price, chg24, ts FROM bnb_stanje WHERE token = ?", (addr(100),)).fetchone()
        self.assertEqual(r, (0.5, -3.5, NOW))
        con.close()

    def test_fill_refreshes_between_discoveries_and_survives_a_failure(self):
        con = self.con()
        store.kv(con, "discover_ts", NOW - H)
        con.commit()
        c = store.config()
        with mock.patch.object(run.chain, "fill_prices", return_value=0), \
                mock.patch.object(pumpe, "build", return_value={"tokens": 0, "candled": 0, "gt_calls": 0,
                                                                "events_new": 0, "events": 0, "left": 0}), \
                mock.patch.object(run.chain, "due", return_value=[]), \
                mock.patch.object(run.klasa, "run", return_value=({}, {})), \
                mock.patch.object(pumpe, "osvjezi", return_value=(7, 9)) as o:
            out = run.fill(con, c, NOW, store.Clock(None), log=lambda *_: None, kind="pass", gt_budget=1)
        o.assert_called_once()
        self.assertEqual(out["osvjezeno"], {"n": 7, "asked": 9})
        with mock.patch.object(run.chain, "fill_prices", return_value=0), \
                mock.patch.object(pumpe, "build", return_value={"tokens": 0, "candled": 0, "gt_calls": 0,
                                                                "events_new": 0, "events": 0, "left": 0}), \
                mock.patch.object(run.chain, "due", return_value=[]), \
                mock.patch.object(run.klasa, "run", return_value=({}, {})), \
                mock.patch.object(pumpe, "osvjezi", side_effect=RuntimeError("down")):
            out = run.fill(con, c, NOW, store.Clock(None), log=lambda *_: None, kind="pass", gt_budget=1)
        self.assertNotIn("osvjezeno", out)
        con.close()


class NoRefresh(Db):
    REFRESH = False

    def test_without_the_refresh_the_48_h_rule_holds(self):
        """The shared fallback: no bnb_stanje rows -> the list behaves as before (48 h window), gate included."""
        syms = [r["symbol"] for r in pogled.token_list(now=NOW)]
        self.assertIn("GONE", syms)          # 20 h old values are listed without the refresh
        self.assertIn("LAURA", syms)         # the discovery's values (the refresh is what catches the rug)
        self.assertNotIn("ZEROVOL", syms)    # the gate works on the discovery's values
        con = self.con()
        con.execute("DROP TABLE bnb_stanje")   # a database from before 8.12. (test copy)
        con.commit()
        con.close()
        self.assertIn("GONE", [r["symbol"] for r in pogled.token_list(now=NOW)])

    def test_a_stale_refresh_falls_back(self):
        con = self.con()
        stanje(con, GOOD, NOW - 30 * H, mcap=41e6, liq=2e6, vol=3e6)   # the refresh stopped 30 h ago
        con.commit()
        con.close()
        self.assertIn("GONE", [r["symbol"] for r in pogled.token_list(now=NOW)])


# ---------- 3. the 24 h change ---------------------------------------------------------------------------------------

class Change(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "bnb.db")
        store.connect(self.path).close()

    def tearDown(self):
        self.tmp.cleanup()

    def candles(self, t, res, rows):
        con = store.connect(self.path)
        con.executemany("INSERT INTO bnb_candles VALUES (?,?,?,?,?,?,?,?,?)",
                        [("bsc", t, res, ts, 0, 0, 0, c, v) for ts, c in rows for v in (5000,)])
        con.commit()
        con.close()

    def px(self, t, now=NOW):
        con = store.ro(self.path)
        try:
            return pogled._prices(con, [t], now).get(t)
        finally:
            con.close()

    def test_old_hourly_candles_give_no_change(self):
        """app-b-3: the newest hourly candles are 120 h old, 0,001 -> 0,02538 within them: no "+2 438 %"."""
        t = addr(20)
        self.candles(t, "1h", [(NOW - 120 * H - (29 - i) * H, 0.001 if i < 5 else 0.02538) for i in range(30)])
        self.assertIsNone(self.px(t)[2])

    def test_old_daily_candles_give_no_change(self):
        """liste-5: daily candles 9 and 23 days old gave "+5,1 %" on a token with 0 $ traded."""
        t = addr(21)
        self.candles(t, "1d", [(NOW - 23 * D, 1.0), (NOW - 9 * D, 1.051)])
        self.assertIsNone(self.px(t)[2])

    def test_fresh_candles_give_the_change(self):
        t = addr(22)
        self.candles(t, "1h", [(NOW - (29 - i) * H, 1.0 + i * 0.01) for i in range(30)])
        p, _ts, chg = self.px(t)
        self.assertAlmostEqual(chg, (1.29 / 1.06 - 1) * 100, places=6)
        t2 = addr(23)
        day0 = NOW - NOW % D
        self.candles(t2, "1d", [(day0 - D, 2.0), (day0, 2.2)])
        self.assertAlmostEqual(self.px(t2)[2], 10.0, places=6)

    def test_young_pool_and_old_price(self):
        """ostalo-10: a pool under a day old has no 24 h change; an old candle close is not today's price."""
        con = store.connect(self.path)
        young, old = addr(24), addr(25)
        tok(con, young, "YNG", "Young Cat", 4e6, 4e5, 1.2e6, NOW - H, created=NOW - 10 * H)
        stanje(con, young, NOW - H, price=2e-6, mcap=4e6, liq=4e5, vol=1.2e6, chg=1763.5, created=NOW - 10 * H)
        tok(con, old, "OLD", "Old Cat", 4e6, 4e5, 1.2e6, NOW - H, created=NOW - 90 * D)
        con.executemany("INSERT INTO bnb_candles VALUES (?,?,?,?,?,?,?,?,?)",
                        [("bsc", old, "1d", NOW - 9 * D, 0, 0, 0, 0.5, 900), ("bsc", old, "1d", NOW - 10 * D, 0, 0, 0,
                                                                                 0.4, 900)])
        con.commit()
        con.close()
        rows = {r["symbol"]: r for r in pogled.token_list(path=self.path, now=NOW)}
        self.assertIsNone(rows["YNG"]["chg24"])
        self.assertEqual(rows["YNG"]["price"], 2e-6)
        self.assertIsNone(rows["OLD"]["price"])    # a 9-day-old close is not the row's price
        self.assertIsNone(rows["OLD"]["chg24"])

    def test_refresh_change_is_used_when_fresh(self):
        con = store.connect(self.path)
        t = addr(26)
        tok(con, t, "RC", "Rate Cat", 4e6, 4e5, 1.2e6, NOW - 20 * H, created=NOW - 90 * D)
        stanje(con, t, NOW - H, price=0.7, mcap=4e6, liq=4e5, vol=1.2e6, chg=-12.5, created=NOW - 90 * D)
        con.commit()
        con.close()
        r = pogled.token_list(path=self.path, now=NOW)[0]
        self.assertEqual((r["price"], r["chg24"]), (0.7, -12.5))
        self.assertEqual(pogled.token_list(path=self.path, now=NOW + 26 * H)[0]["chg24"], None)


# ---------- 4. /pregled, 5. the tile and the e-mail, 6. zero volume ---------------------------------------------------

class Pregled(Db):
    def ev(self, eid, t, sym, x, t0, mcap0=1e6, tier="pumpa2"):
        con = self.con()
        con.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_x, tier, peak_mc, mcap0) VALUES "
                    "('bsc',?,?,?,?,?,?,?,?,?)", (eid, "jump", t, sym, t0, x, tier, 5e6, mcap0))
        con.commit()
        con.close()

    def test_chips(self):
        from ui import pregledsvjeze as PS
        self.ev("a", GOOD, "GOOD", 2.0, NOW - H)
        self.ev("b", DOGGY, "DOGGY", 5000.0, NOW - 2 * H)                 # a bad print (peak over the cap)
        self.ev("c", PLAIN, "PLN", 1.0, NOW - 3 * H, mcap0=5e12)          # a dust start (1000x today's market cap)
        self.ev("d", ZEROVOL, "ZEROVOL", 1.5, NOW - 4 * H)                # the token has left the list
        self.ev("e", addr(77), "NEWONE", 0.5, NOW - 5 * H)                # a token we never stored: kept
        bnb = PS.bnb_pumpe(NOW, {"bnb": self.path})
        self.assertEqual([b["symbol"] for b in bnb], ["GOOD", "NEWONE"])
        html = PS.micu_html([], bnb, NOW)
        self.assertIn("3,0×", html)   # +200 % is 3,0x (1 + peak_x)
        self.assertIn("1,5×", html)
        self.assertNotIn("2,0×", html)
        self.assertNotIn("5000", html)

    def test_tile_counts_the_last_24_h(self):
        from ui import bnb_stranica as BS
        self.ev("a", GOOD, "GOOD", 2.0, NOW - H, tier="pumpa15")
        self.ev("b", DOGGY, "DOGGY", 1.0, NOW - 2 * D, tier="pumpa15")   # two days ago: not in the tile
        self.ev("c", PLAIN, "PLN", 5000.0, NOW - H)                      # a bad print: never counted
        self.assertEqual(pogled.pumps_24h(NOW), {"pumpa15": 1, "pumpa2": 0})
        html = BS.summary_html(pogled.summary(), {"pumpe15_1d": 18, "pumpe2_1d": 8}, NOW, pogled.pumps_24h(NOW))
        self.assertIn("<div class=v>1 / 0</div><div class=l>pumpi u zadnja 24 h", html)
        self.assertNotIn("pumpi u 1 danu", html)
        self.assertNotIn("18 / 8", html)

    def test_funnel_skips_bad_prints(self):
        from bnb import klasa
        con = self.con()
        evs = [{"eid": "x1", "token": GOOD, "tier": "pumpa15", "peak_x": 2.0, "mcap0": 1e6, "src": "c1d 1d"},
               {"eid": "x2", "token": GOOD, "tier": "pumpa15", "peak_x": 5000.0, "mcap0": 1e6, "src": "c1d 1d"},
               {"eid": "x3", "token": GOOD, "tier": "pumpa2", "peak_x": 1.0, "mcap0": 5e12, "src": "c1d 1d"}]
        f = klasa.funnel(con, store.config(), evs, [], {}, NOW)
        con.close()
        self.assertEqual((f["pumpe15_1d"], f["pumpe2_1d"]), (1, 0))

    def test_email_labels_and_wallet_count(self):
        from report import dnevni
        con = self.con()
        for i in range(5):
            con.execute("INSERT INTO bnb_pp (chain, owner, cls, n_tokens, pumps, updated) VALUES ('bsc',?,?,3,'[]',?)",
                        (f"w{i}", "prije_pumpe", NOW))
        for i in range(30):
            con.execute("INSERT INTO bnb_pp (chain, owner, cls, n_tokens, pumps, updated) VALUES ('bsc',?,?,2,'[]',?)",
                        (f"k{i}", "kandidat", NOW))
        store.kv_json(con, "last", {"lijevak": {"pumpe15_1d": 18, "pumpe15_1h": 3, "pumpe2_1d": 8, "pumpe2_1h": 2}})
        con.commit()
        con.close()
        b = dnevni.bnb(NOW)
        self.assertEqual(b["n_groups"], pogled.summary()["groups"])
        self.assertEqual(b["n_groups"], 5)
        html = dnevni.bnb_html(b, NOW)
        self.assertIn("sve zabilježene pumpe", html)
        self.assertIn("na dnevnim", html)
        self.assertNotIn("u danu", html)


class ZeroVolume(unittest.TestCase):
    def test_zero_is_zero_and_missing_is_a_dash(self):
        from ui import redak as R
        base = {"token": GOOD, "symbol": "GOOD", "name": "Good", "pumps": 0, "liq": 1e5, "mcap": 1e6}
        self.assertIn(f"0{R.NBSP}$", B._app_row(dict(base, vol24=0.0)))
        self.assertIn(f'<span class="mc-l">{R.DASH}</span>', B._app_row(dict(base, vol24=None)))
        self.assertEqual(B._usd0(0, "en"), "$0")
        self.assertEqual(B._usd0(None, "en"), "–")
        self.assertEqual(B._usd0(12_300, "hr"), "$12,3k")


class Names(Db):
    def test_unquoted_name_and_fdv_label(self):
        con = self.con()
        t = addr(30)
        tok(con, t, "量子节点", "Quantum%20Node", None, 1e5, 9e5, NOW - 20 * H, fdv=4.7e6)
        stanje(con, t, NOW - H, mcap=None, fdv=4.7e6, liq=1e5, vol=9e5)
        con.commit()
        con.close()
        r = [x for x in pogled.token_list(now=NOW) if x["token"] == t][0]
        self.assertEqual(r["name"], "Quantum Node")
        self.assertTrue(r["mcap_fdv"] and r["meme"])
        html = B.public_list("en", now=NOW)
        # 8.12. (prijedlog 10 korak 3): the FDV label carries what FDV means (its title); the text stays "FDV $4.7M"
        self.assertIn(f"<div class='m mut'><span title=\"{B.T['en']['fdv_t']}\">FDV</span> $4.7M</div>", html)
        self.assertIn("fully diluted value", B.T["en"]["fdv_t"])
        self.assertNotIn("Market cap $4.7M", html)


if __name__ == "__main__":
    unittest.main()
