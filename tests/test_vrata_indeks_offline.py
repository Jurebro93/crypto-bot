"""The quality gate in the sitemap rule of the token pages (8.12., audit liste-7, coin-3): tokenised gold and a card
platform token leave the sitemap and get noindex, the meme coins stay; one threshold source. No network."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import vrata  # noqa: E402
from tokenstranice import store as TS  # noqa: E402
from ui import seoindex  # noqa: E402

NOW = 1_797_000_000
D = 86400
# what the page of 7.12. held (mcap, liquidity, 24 h volume), and the class Jupiter gives the token
PAGES = [
    ("PENGU", "pengu", "PENGU", "Pudgy Penguins", (264.1e6, 1.2e6, 1.1e6), ["verified", "meme"], None),
    ("WIF", "wif", "$WIF", "dogwifhat", (124.7e6, 3.7e6, 9.6e5), ["verified", "meme", "strict"], None),
    ("USELESS", "useless", "USELESS", "USELESS COIN", (78.2e6, 1.4e6, 1.7e6), ["verified", "launchpad"], "letsbonk.fun"),
    ("XAUT", "xaut0", "XAUt0", "Tether Gold", (102.4e6, 436.5e3, 59.8e3), ["verified", "rwa", "commodities"], None),
    ("CARDS", "cards", "CARDS", "Collector Crypt", (115.2e6, 2.6e6, 477.4e3), ["verified", "defi"], None),
    ("GEOD", "geod", "GEOD", "Geodnet Token", (53.9e6, 224.9e3, 185.5e3), ["verified", "community"], None),
]


def data(sym, name, nums, **kw):
    mc, liq, vol = nums
    px = [((NOW // D - 30 + k) * D, 0.01) for k in range(30)]
    d = {"symbol": sym, "name": name, "enough": 1, "days": 30, "now": {"mcap": mc, "liq": liq, "vol24": vol},
         "hist": {"px": px}, "calls": {"stats": {"n": 5}}, "holders": {"n_top": 50, "top10_ex": 30.0},
         "m": {"cat": "A"}, "range": {"n": 30}}
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        env = {"TOKENSTRANICE_DB": os.path.join(d, "tokenstranice.db"), "KVALITETA_DB": os.path.join(d, "kvaliteta.db"),
               "MIDCAP_DB": os.path.join(d, "midcap.db"), "DATA_DIR": d}
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(seoindex, "_coin_rows", lambda: [])):
            p.start()
            self.addCleanup(p.stop)
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        self.addCleanup(lambda: vrata._SVJEZA.update(path=None, at=0.0, ts=None))
        con = TS.connect()
        for mint, slug, sym, name, nums, _tags, _pad in PAGES:
            con.execute("INSERT INTO pages (mint, slug, symbol, name, src, first_ts, last_ts, active, enough, mcap, vol24, "
                        "data, updated) VALUES (?,?,?,?,?,?,?,1,1,?,?,?,?)",
                        (mint, slug, sym, name, "midcap", NOW - 40 * D, NOW, nums[0], nums[2],
                         json.dumps(data(sym, name, nums)), NOW))
        con.commit()
        con.close()

    def classes(self, now=NOW):
        vrata.spremi_klase([{"id": m, "symbol": sym, "name": name, "tags": tags, "launchpad": pad, "liquidity": n[1],
                             "mcap": n[0], "stats24h": {"buyVolume": n[2], "sellVolume": 0}}
                            for m, _slug, sym, name, n, tags, pad in PAGES], now=now)

    def coins(self, now=NOW):
        elig, base = seoindex._coins(now)
        return [e[0] for e in elig], base


class Sitemap(Base):
    def test_gold_and_card_platform_leave_and_memes_stay(self):
        self.classes()
        elig, base = self.coins()
        self.assertEqual(set(elig), {"/coin/pengu", "/coin/wif", "/coin/useless"})
        self.assertEqual([e for e in elig][0], "/coin/pengu")                    # still ordered by market cap
        # not in base = out of the core at once = noindex and no sitemap line (seoindex._refresh)
        for gone in ("/coin/xaut0", "/coin/cards", "/coin/geod"):
            self.assertNotIn(gone, base)
        rows = {p: {"en": p, "hr": "/hr" + p, "section": "coin", "added": "2026-12-01", "rank": 0}
                for p in ("/coin/pengu", "/coin/wif", "/coin/cards", "/coin/xaut0", "/coin/useless")}
        listed = [(-i, e, (e, "/hr" + e, "0.7", "2026-12-08")) for i, e in enumerate(elig)]
        seoindex._refresh(rows, {"seeded:coin": "2026-12-01"}, "coin", [x[2] for x in listed], base, "2026-12-08", 30)
        self.assertEqual(set(rows), {"/coin/pengu", "/coin/wif", "/coin/useless"})

    def test_why_the_rule_of_7_december_let_them_through(self):
        from veliki import universe
        self.assertFalse(universe.non_meme("XAUt0", "Tether Gold"))              # the list has XAUT, not XAUt0
        self.assertFalse(universe.non_meme("CARDS", "Collector Crypt"))          # nothing by name either
        # the gate: gold by its symbol and name even before any class is stored
        self.assertFalse(seoindex.coin_listable(data("XAUt0", "Tether Gold", (102.4e6, 436.5e3, 59.8e3)), 1, "XAUT"))
        # the card platform only by its class (no name gives it away): listed without the class store, out with it
        cards = data("CARDS", "Collector Crypt", (115.2e6, 2.6e6, 477.4e3))
        self.assertTrue(seoindex.coin_listable(cards, 1, "CARDS"))
        self.classes()
        self.assertFalse(seoindex.coin_listable(cards, 1, "CARDS"))
        self.assertEqual(vrata.ocijeni({"mint": "CARDS", "symbol": "CARDS", "mcap": 115.2e6, "liq": 2.6e6,
                                        "vol24": 477.4e3}).kod, vrata.NIJE_MEME)

    def test_without_the_class_store_nothing_leaves_for_lack_of_evidence(self):
        elig, base = self.coins()                                               # no class store at all: fail safe
        self.assertEqual(set(elig), {"/coin/pengu", "/coin/wif", "/coin/useless", "/coin/cards", "/coin/geod"})
        self.assertNotIn("/coin/xaut0", base)
        self.classes(NOW - 10 * D)                                              # a stale store: tags still count
        elig, _ = self.coins()
        self.assertEqual(set(elig), {"/coin/pengu", "/coin/wif", "/coin/useless", "/coin/geod"})

    def test_market_rules_are_the_gates(self):
        self.assertFalse(hasattr(seoindex, "COIN_MIN_VOL24"))                    # one place for the thresholds
        self.assertFalse(hasattr(seoindex, "COIN_MIN_LIQ_SHARE"))
        ok = (100e6, 1e6, 5e5)
        self.assertTrue(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", ok)))
        self.assertFalse(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", (100e6, 1e6, vrata.VOL24 * 0.99))))
        self.assertTrue(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", (100e6, 1e6, vrata.VOL24))))
        thin = 100e6 * vrata.UDIO_LIKV
        self.assertFalse(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", (100e6, thin * 0.99, 5e5))))
        self.assertTrue(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", (100e6, thin, 5e5))))
        self.assertFalse(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", ok), active=0))
        self.assertFalse(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", ok, holders={"top10_ex": 95.0})))

    def test_missing_number_or_unreadable_gate_changes_nothing(self):
        d = data("PENGU", "Pudgy Penguins", (100e6, 1e6, 5e5))
        d["now"] = {"mcap": 100e6}                                              # liquidity and volume not read this hour
        self.assertTrue(seoindex.coin_listable(d))
        with mock.patch.object(vrata, "ocijeni", side_effect=RuntimeError("x")):
            self.assertIsNone(seoindex.coin_verdict(data("PENGU", "Pudgy Penguins", (100e6, 1e6, 5e5))))
            self.assertTrue(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", (100e6, 1e6, 5e5))))
            self.assertFalse(seoindex.coin_listable(data("PENGU", "Pudgy Penguins", (100e6, 1e6, 5e5),
                                                         holders={"top10_ex": 95.0})))


if __name__ == "__main__":
    unittest.main()
