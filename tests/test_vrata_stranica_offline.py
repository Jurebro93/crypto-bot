"""The quality gate on the token page and its paid AI opinion (8.12., audit coin-3): "X is a Solana meme coin" only
with evidence that it is one, and no opinion is asked for a token that fails the gate. No network."""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import vrata  # noqa: E402
from tokenstranice import misljenje, store as TS  # noqa: E402
from ui import tokenstranica  # noqa: E402

NOW = 1_797_000_000
D = 86400
OK = (30e6, 400_000, 1e6)          # market cap, liquidity, 24 h volume
# mint, slug, symbol, name, numbers, Jupiter tags (None = Jupiter does not know the token)
PAGES = [
    ("GOLDMINT", "xaut0", "XAUt0", "Tether Gold", (102.4e6, 436.5e3, 59.8e3), ["verified", "rwa", "commodities"]),
    ("CARDSMINT", "cards", "CARDS", "Collector Crypt", (115.2e6, 2.6e6, 477.4e3), ["verified", "defi"]),
    ("PENGUMINT", "pengu", "PENGU", "Pudgy Penguins", (264.1e6, 1.2e6, 1.1e6), ["verified", "meme"]),
    ("DOGMINTpump", "dog", "DOG", "Dog Coin", OK, None),                         # minted on pump.fun: evidence
    ("GEODMINT", "geod", "GEOD", "Geodnet Token", (53.9e6, 224.9e3, 185.5e3), ["verified", "community"]),
    ("DEADMINTpump", "dead", "DEAD", "Dead Coin", (118e6, 30_000, 0), None),     # the owner's example
    ("THINMINTpump", "thin", "THIN", "Thin Coin", (118e6, 100_000, 1e6), None),
]


def data(sym, nums):
    px = [((NOW // D - 30 + k) * D, 0.01) for k in range(30)]
    return {"symbol": sym, "enough": 1, "days": 30, "now": {"mcap": nums[0], "liq": nums[1], "vol24": nums[2], "price": 1.0},
            "hist": {"px": px}, "calls": {"stats": {}}, "holders": {}, "m": {}, "range": {}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        env = {"TOKENSTRANICE_DB": os.path.join(d, "t.db"), "KVALITETA_DB": os.path.join(d, "k.db"), "DATA_DIR": d,
               "MIDCAP_DB": os.path.join(d, "m.db"), "I18N_OFF": "1"}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        self.addCleanup(lambda: vrata._SVJEZA.update(path=None, at=0.0, ts=None))
        con = TS.connect()
        for mint, slug, sym, name, nums, _tags in PAGES:
            con.execute("INSERT INTO pages (mint, slug, symbol, name, src, first_ts, last_ts, active, enough, mcap, vol24, "
                        "data, updated) VALUES (?,?,?,?,?,?,?,1,1,?,?,?,?)",
                        (mint, slug, sym, name, "midcap", NOW - 40 * D, NOW, nums[0], nums[2], json.dumps(data(sym, nums)), NOW))
        con.commit()
        con.close()

    def classes(self):
        vrata.spremi_klase([{"id": m, "symbol": sym, "name": name, "tags": tags, "liquidity": n[1], "mcap": n[0],
                             "stats24h": {"buyVolume": n[2], "sellVolume": 0}}
                            for m, _slug, sym, name, n, tags in PAGES if tags is not None], now=NOW)


class Recenica(Base):
    def lead(self, slug, lang):
        return re.search(r"<p class=lead>(.*?)</p>", tokenstranica.page(slug, lang)).group(1)

    def test_meme_coin_only_with_evidence(self):
        self.classes()
        for slug, name in (("xaut0", "Tether Gold"), ("cards", "Collector Crypt"), ("geod", "Geodnet Token")):
            en, hr = self.lead(slug, "en"), self.lead(slug, "hr")
            # 9.12. (proposal 6, two screens): the lead sentence carries no numbers; the cards hold them once each
            self.assertTrue(en.startswith(f"{name} is a Solana token."), en)
            self.assertTrue(hr.startswith(f"{name} je Solana token."), hr)
            self.assertNotIn("meme coin", en + hr)
        for slug, name in (("pengu", "Pudgy Penguins"), ("dog", "Dog Coin")):
            self.assertTrue(self.lead(slug, "en").startswith(f"{name} is a Solana meme coin."))
            self.assertTrue(self.lead(slug, "hr").startswith(f"{name} je Solana meme coin."))

    def test_without_the_class_store_the_sentence_is_neutral_not_wrong(self):
        self.assertIn("is a Solana token.", self.lead("pengu", "en"))           # no tag known yet: no claim
        self.assertIn("is a Solana token.", self.lead("xaut0", "en"))
        self.assertIn("is a Solana meme coin.", self.lead("dog", "en"))         # the mint itself is the evidence
        with mock.patch.object(vrata, "je_meme", side_effect=RuntimeError("x")):
            self.assertIn("is a Solana token.", self.lead("dog", "en"))         # the gate unreadable: neutral
        # the rest of the sentence is the same in both forms
        a = tokenstranica.L["en"]["lead"].replace("meme coin", "token")
        self.assertEqual(a, tokenstranica.L["en"]["lead_n"])
        self.assertEqual(tokenstranica.L["hr"]["lead"].replace("meme coin", "token"), tokenstranica.L["hr"]["lead_n"])


class Misljenje(Base):
    def setUp(self):
        super().setUp()
        self.old = (misljenje.METER, misljenje.CALL, misljenje.DAY_USD)
        self.addCleanup(lambda: setattr(misljenje, "METER", self.old[0]) or setattr(misljenje, "CALL", self.old[1])
                        or setattr(misljenje, "DAY_USD", self.old[2]))
        misljenje.METER, misljenje.DAY_USD = False, 5.0
        self.asked = []

        def call(model, instr, user, schema, name, max_out, effort):
            self.asked.append(json.loads(user))
            txt = "With a typical daily range of 12 % and 27 of 30 days above the volume floor, trading is steady."
            return {"data": {"opinion_en": txt, "opinion_hr": txt, "risks_en": ["Thin history"], "risks_hr": ["Kratka povijest"]},
                    "usage": {"in": 900, "out": 700}, "model": model, "cost_usd": 0.002}
        misljenje.CALL = call

    def run_all(self, now=NOW, batch=50):
        con = TS.connect()
        try:
            res = misljenje.run_batch(con, now, log=lambda s: None, batch=batch)
            return res, {m for (m,) in con.execute("SELECT mint FROM ai_calls")}
        finally:
            con.close()

    def test_no_paid_call_for_a_failing_token(self):
        self.classes()
        res, called = self.run_all()
        self.assertEqual(called, {"PENGUMINT", "DOGMINTpump"})
        self.assertEqual((res["n"], len(self.asked)), (2, 2))
        res, called = self.run_all(NOW + 3600)                                   # the failing ones are not retried
        self.assertEqual((res["n"], len(self.asked)), (0, 2))

    def test_a_failing_token_takes_no_place_in_the_batch(self):
        self.classes()
        con = TS.connect()
        due = [m for m, _d in misljenje.due(con, NOW, 2)]
        con.close()
        self.assertEqual(sorted(due), ["DOGMINTpump", "PENGUMINT"])

    def test_reasons(self):
        self.classes()
        codes = {}
        # the class rows carry the fixed NOW; the freshness limit (klasa_max_d) must not depend on the real clock
        with mock.patch("time.time", return_value=float(NOW)):
            for mint, _slug, sym, name, nums, _tags in PAGES:
                p = vrata.ocijeni({"mint": mint, "symbol": sym, "name": name, "mcap": nums[0], "liq": nums[1],
                                   "vol24": nums[2]})
                codes[mint] = p.kod
                self.assertEqual(misljenje.gate_ok(mint, data(sym, nums), sym, name), p.ok)
        self.assertEqual(codes, {"GOLDMINT": vrata.NIJE_MEME, "CARDSMINT": vrata.NIJE_MEME, "PENGUMINT": None,
                                 "DOGMINTpump": None, "GEODMINT": vrata.NIJE_MEME, "DEADMINTpump": vrata.BEZ_TRGOVANJA,
                                 "THINMINTpump": vrata.TANKA_LIKVIDNOST})

    def test_gate_unreadable_is_as_before(self):
        with mock.patch.object(vrata, "ocijeni", side_effect=RuntimeError("x")):
            res, called = self.run_all()
        self.assertEqual(len(called), len(PAGES))


if __name__ == "__main__":
    unittest.main()
