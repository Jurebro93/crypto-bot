"""Vrata kvalitete (kvaliteta/vrata.py): one rule for trading, liquidity against value and "is it a meme". No network."""
import os
import re
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kvaliteta import vrata  # noqa: E402

PUMP = "AbCdEfGh1111111111111111111111111111111pump"
PLAIN = "PlainMint1111111111111111111111111111111111"


def facts(**kw):
    c = {"mint": PUMP, "symbol": "DOGGO", "name": "Doggo", "mcap": 20e6, "liq": 400_000, "vol24": 250_000}
    c.update(kw)
    return c


class Pravilo(unittest.TestCase):
    def test_owner_example_fails_on_trading_first(self):
        # "likvidnost 30.000, market cap 118 milijuna i 0 voljoma"
        p = vrata.presudi(facts(mcap=118e6, liq=30_000, vol24=0))
        self.assertFalse(p.ok)
        self.assertEqual(p.kod, vrata.BEZ_TRGOVANJA)
        self.assertEqual(p.svi, (vrata.BEZ_TRGOVANJA, vrata.TANKA_LIKVIDNOST))

    def test_healthy_meme_passes(self):
        p = vrata.presudi(facts())
        self.assertTrue(p.ok)
        self.assertIsNone(p.kod)
        self.assertEqual((p.hr, p.en, p.svi), ("", "", ()))

    def test_thin_liquidity_against_value(self):
        p = vrata.presudi(facts(mcap=117.1e6, liq=109_400, vol24=1.9e6))   # /coin/one on 7.12.
        self.assertEqual(p.kod, vrata.TANKA_LIKVIDNOST)
        self.assertTrue(vrata.presudi(facts(mcap=100e6, liq=250_000)).ok)

    def test_zero_volume_is_a_value_missing_volume_is_unknown(self):
        self.assertEqual(vrata.presudi(facts(vol24=0)).kod, vrata.BEZ_TRGOVANJA)
        self.assertEqual(vrata.presudi(facts(vol24=None)).kod, vrata.NEMA_PODATAKA)
        self.assertEqual(vrata.presudi(facts(liq=None)).kod, vrata.NEMA_PODATAKA)
        self.assertEqual(vrata.presudi(facts(mcap=None)).kod, vrata.NEMA_PODATAKA)

    def test_fdv_stands_in_when_no_market_cap(self):
        self.assertTrue(vrata.presudi(facts(mcap=None, fdv=20e6)).ok)
        self.assertEqual(vrata.presudi(facts(mcap=None, fdv=900e6)).kod, vrata.TANKA_LIKVIDNOST)

    def test_hysteresis_band(self):
        edge = facts(vol24=vrata.PRAG["vol24"] * 0.9, liq=20e6 * vrata.PRAG["udio_likv"] * 0.9)
        self.assertFalse(vrata.presudi(edge).ok)                       # outside: the full floor to come back
        self.assertTrue(vrata.presudi(edge, u_pracenju=True).ok)       # inside: it does not flap on the edge
        low = facts(vol24=vrata.PRAG["vol24"] * 0.5)
        self.assertFalse(vrata.presudi(low, u_pracenju=True).ok)

    def test_thresholds_are_the_exported_names(self):
        self.assertEqual(vrata.VOL24, vrata.PRAG["vol24"])
        self.assertEqual(vrata.UDIO_LIKV, vrata.PRAG["udio_likv"])

    def test_reasons_are_words_in_both_languages_never_numbers(self):
        for kod in vrata.KODOVI:
            hr, en = vrata.razlog(kod, "hr"), vrata.razlog(kod, "en")
            self.assertTrue(hr and en and hr != en)
            for txt in (hr, en):
                self.assertIsNone(re.search(r"\d|%|\$", txt), txt)
        for txt in vrata.BEZ_POTVRDE:
            self.assertIsNone(re.search(r"\d|%|\$", txt), txt)
        self.assertEqual(vrata.razlog("nepoznato"), "")

    def test_why_round_trip(self):
        w = vrata.why_text(vrata.TANKA_LIKVIDNOST)
        self.assertTrue(w.startswith("izvan praćenja"))
        self.assertEqual(vrata.kod_iz_why(w), vrata.TANKA_LIKVIDNOST)
        self.assertIsNone(vrata.kod_iz_why("MC $1.0M ispod $2M"))
        self.assertIsNone(vrata.kod_iz_why(None))


class MemeTest(unittest.TestCase):
    def d(self, **kw):
        c = {"mint": PLAIN, "symbol": "TOK", "name": "Token"}
        c.update(kw)
        return vrata.meme_dokaz(c)

    def test_positive_evidence(self):
        self.assertIs(self.d(tags=["verified", "meme"]), True)
        self.assertIs(self.d(launchpad="pump.fun"), True)
        self.assertIs(self.d(launchpad="letsbonk.fun"), True)
        self.assertIs(self.d(mint=PUMP), True)
        self.assertIs(self.d(mint="Dz9mQ9NzkBcCsuGPFJ3r1bS4wgqKMHBPiVuniW8Mbonk"), True)
        self.assertIs(self.d(meme=True), True)                 # the caller's own proof (another chain)

    def test_no_evidence_is_not_a_meme_claim(self):
        self.assertIsNone(self.d())
        self.assertIsNone(self.d(tags=["verified", "community"]))
        self.assertIsNone(self.d(launchpad="stonkfun"))
        self.assertIsNone(self.d(mint=PUMP, chain="bsc"))       # the suffix rule is Solana's

    def test_evidence_against_wins(self):
        self.assertIs(self.d(symbol="XAUt0", name="Tether Gold", tags=["verified", "rwa", "commodities"]), False)
        self.assertIs(self.d(symbol="XAUt0", name="Tether Gold"), False)          # without Jupiter's tags too
        self.assertIs(self.d(symbol="CARDS", name="Collector Crypt", tags=["verified", "defi"]), False)
        self.assertIs(self.d(symbol="TSLAx", name="Tesla xStock", tags=["xstocks"]), False)
        self.assertIs(self.d(symbol="USDC", name="USD Coin", mint=PUMP), False)
        self.assertIs(self.d(symbol="SPX", name="SPX6900 (Wormhole)", tags=["meme"]), False)   # a bridged copy
        self.assertIs(self.d(symbol="BP", name="Backpack", meme=True), False)
        self.assertIs(self.d(launchpad="metadao", mint=PUMP), False)
        self.assertIs(self.d(meme=False, tags=["meme"]), False)

    def test_strict_and_lenient(self):
        c = facts(mint=PLAIN)                                   # trades, real pool, no evidence either way
        p = vrata.presudi(c, strogo=True)
        self.assertEqual(p.kod, vrata.NIJE_MEME)
        self.assertEqual((p.hr, p.en), vrata.BEZ_POTVRDE)
        self.assertIsNone(p.meme)
        self.assertTrue(vrata.presudi(c, strogo=False).ok)      # the class store is down: only evidence against fails
        gold = facts(mint=PLAIN, symbol="XAUt0", name="Tether Gold")
        p = vrata.presudi(gold, strogo=False)
        self.assertEqual(p.kod, vrata.NIJE_MEME)
        self.assertEqual((p.hr, p.en), vrata.RAZLOG[vrata.NIJE_MEME])
        self.assertTrue(vrata.presudi(gold, trazi_meme=False).ok)


def jup(mint, sym, tags=("verified", "meme"), liq=500_000, mcap=20e6, vol=200_000, **kw):
    return {"id": mint, "symbol": sym, "name": kw.get("name", sym), "tags": list(tags), "liquidity": liq, "mcap": mcap,
            "fdv": kw.get("fdv", mcap), "launchpad": kw.get("launchpad"),
            "stats24h": {"buyVolume": vol / 2, "sellVolume": vol / 2, "numTraders": 77}}


class Klase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "kvaliteta.db")
        self.old = os.environ.get("KVALITETA_DB")
        os.environ["KVALITETA_DB"] = self.path
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)

    def tearDown(self):
        if self.old is None:
            os.environ.pop("KVALITETA_DB", None)
        else:
            os.environ["KVALITETA_DB"] = self.old
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)

    def test_no_store_is_lenient_and_never_raises(self):
        self.assertEqual(vrata.klase_za([PLAIN]), {})
        self.assertFalse(vrata.klasa_svjeza())
        self.assertTrue(vrata.ocijeni(facts(mint=PLAIN)).ok)
        self.assertFalse(vrata.je_meme(facts(mint=PLAIN)))       # the sentence still needs positive evidence

    def test_store_gives_class_and_best_numbers(self):
        now = int(time.time())
        n = vrata.spremi_klase([jup(PLAIN, "BONKY", liq=5_500_000, mcap=171e6, vol=9e6),
                                jup("Gold1111", "XAUt0", tags=("verified", "rwa", "commodities"), name="Tether Gold"),
                                jup("Proj1111", "PRJ", tags=("verified",))], now=now)
        self.assertEqual(n, 3)
        self.assertTrue(vrata.klasa_svjeza())
        k = vrata.klase_za([PLAIN, "Gold1111", "nepoznat"])
        self.assertEqual(set(k), {PLAIN, "Gold1111"})
        self.assertIn("meme", k[PLAIN]["tags"])
        # one shallow DexScreener pool (187k against 171M) is not "thin" when Jupiter sees 5.5M over every pool
        c = {"mint": PLAIN, "symbol": "BONKY", "mcap": 171e6, "liq": 187_000, "vol24": 40_000}
        self.assertEqual(vrata.presudi(c).kod, vrata.TANKA_LIKVIDNOST)
        self.assertTrue(vrata.ocijeni(c).ok)
        self.assertTrue(vrata.je_meme({"mint": PLAIN}))
        p = vrata.ocijeni({"mint": "Gold1111", "symbol": "XAUt0", "mcap": 102.4e6, "liq": 436_500, "vol24": 59_800})
        self.assertEqual(p.kod, vrata.NIJE_MEME)
        p = vrata.ocijeni({"mint": "Proj1111", "symbol": "PRJ", "mcap": 20e6, "liq": 400_000, "vol24": 90_000})
        self.assertEqual((p.kod, p.hr), (vrata.NIJE_MEME, vrata.BEZ_POTVRDE[0]))   # fresh store, no evidence

    def test_stale_store_keeps_the_class_but_not_the_numbers(self):
        old = int(time.time()) - 10 * 86400
        vrata.spremi_klase([jup(PLAIN, "BONKY", liq=5_500_000, mcap=171e6),
                            jup("Gold1111", "XAUt0", tags=("verified", "rwa"), name="Tether Gold")], now=old)
        self.assertFalse(vrata.klasa_svjeza())
        c = {"mint": PLAIN, "symbol": "BONKY", "mcap": 171e6, "liq": 187_000, "vol24": 40_000}
        self.assertEqual(vrata.ocijeni(c).kod, vrata.TANKA_LIKVIDNOST)     # a 10-day-old liquidity is not a number
        self.assertTrue(vrata.je_meme({"mint": PLAIN}))                    # a tag does not expire
        gold = {"mint": "Gold1111", "symbol": "X", "name": "X", "mcap": 1e8, "liq": 4e5, "vol24": 6e4}
        self.assertEqual(vrata.ocijeni(gold).kod, vrata.NIJE_MEME)
        self.assertTrue(vrata.ocijeni(facts(mint="Novi1111")).ok)          # no evidence + stale store: not failed

    def test_rows_are_never_deleted(self):
        vrata.spremi_klase([jup(PLAIN, "A"), jup("Drugi111", "B")], now=1000)
        vrata.spremi_klase([jup(PLAIN, "A")], now=2000)
        self.assertEqual(set(vrata.klase_za([PLAIN, "Drugi111"])), {PLAIN, "Drugi111"})

    def test_state_of_unknown_token(self):
        s = vrata.stanje("nema", path=os.path.join(self.tmp, "midcap-nema.db"))
        self.assertEqual((s["poznat"], s["pracen"], s["prikaz"], s["kod"]), (False, False, False, None))


if __name__ == "__main__":
    unittest.main()
