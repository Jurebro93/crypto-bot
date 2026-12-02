import unittest

from topcheck import safety


def rc(lp, market=None):
    return {"mint_auth": None, "freeze_auth": None, "rugged": False, "launchpad": None, "lp_locked": lp,
            "lp_market": market, "has_market": True, "top10": 20.0, "insiders": 0, "dev_pct": 0, "creator_tokens": 0,
            "holders": 5000, "fee": 0, "perm_delegate": False, "non_transferable": False, "transfer_hook": False,
            "frozen_default": False, "danger": [], "warn_risks": []}


class LpRizik(unittest.TestCase):
    """2.12. (vlasnik: „Zašto je rugan kad nije"): an unlocked LP is not a rug on concentrated pools or big tokens."""

    def lp(self, r, pair=None):
        out = safety.judge("Mint111", r, pair=pair)
        return (out.get("checks") or {}).get("lp", (None, ""))[0]

    def test_concentrated_pool_not_a_fail(self):
        self.assertEqual(self.lp(rc(0.0, "meteora_dlmm")), "ok")
        self.assertEqual(self.lp(rc(0.0, "raydium_clmm")), "ok")

    def test_big_token_only_warns(self):
        self.assertEqual(self.lp(rc(0.0, "raydium"), pair={"marketCap": 45_000_000}), "warn")

    def test_small_token_on_plain_pool_still_fails(self):
        self.assertEqual(self.lp(rc(0.0, "raydium"), pair={"marketCap": 300_000}), "fail")


if __name__ == "__main__":
    unittest.main()
