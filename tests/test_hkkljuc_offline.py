"""14.12.2026 (owner: "Može"): the hackathon CoinGecko key is for the hackathon project only. The market page and the
wallet research read with the bot's own key; the old routes stay behind a setting each."""
import os
import unittest
from unittest import mock

from longtail import gecko as G
from longtail import jobs
from makrosit import collect as C

ENV = ("LONGTAIL_CG_KEY", "COINGECKO_API_KEY", "COINGECKO_DEMO", "MAKRO_HACKATHON_KEY", "LONGTAIL_WALLET_OWN_KEY",
       "LONGTAIL_OWN_FROM")


class Keys(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.pop(k, None) for k in ENV}
        jobs._OWN.clear()

    def tearDown(self):
        for k, v in self.old.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        jobs._OWN.clear()

    def test_market_page_does_not_use_the_hackathon_key(self):
        os.environ.update(LONGTAIL_CG_KEY="hack-key-for-tests", LONGTAIL_OWN_FROM="never")
        self.assertEqual(C._longtail_ok(), (False, ""))
        with mock.patch.object(C, "_longtail_count") as counted, mock.patch.object(C, "_json") as direct, \
                mock.patch("event_calendar.http.cg_get_json", return_value={"data": {}}) as own:
            C.cg("/global")
        counted.assert_not_called()          # nothing is booked in the tracker's calls table
        direct.assert_not_called()           # no request carries the hackathon key
        self.assertEqual(own.call_count, 1)  # the bot's own route and budget

    def test_market_page_old_route_needs_its_setting(self):
        os.environ.update(LONGTAIL_CG_KEY="hack-key-for-tests", LONGTAIL_OWN_FROM="never", MAKRO_HACKATHON_KEY="1",
                          LONGTAIL_DIR="/nonexistent-longtail-dir")
        try:
            ok, key = C._longtail_ok()
        finally:
            os.environ.pop("LONGTAIL_DIR", None)
        self.assertEqual((ok, key), (True, "hack-key-for-tests"))

    def test_wallet_research_reads_with_the_own_key(self):
        hack = G.Gecko(key="hack-key-for-tests", demo=False)
        hack.on_call = mock.Mock()
        os.environ["COINGECKO_API_KEY"] = "own-key-for-tests"
        own = jobs.wallet_client(hack)
        self.assertIsNot(own, hack)
        self.assertEqual((own.key, own.base, own.header), ("own-key-for-tests", G.PRO, "x-cg-pro-api-key"))
        self.assertIsNone(own.on_call)                    # its calls are not counted as calls of the hackathon key
        self.assertIs(jobs.wallet_client(hack), own)      # one client for the process

    def test_wallet_research_keeps_the_trackers_client_otherwise(self):
        hack = G.Gecko(key="hack-key-for-tests", demo=False)
        self.assertIs(jobs.wallet_client(hack), hack)                      # no own key in this process
        os.environ["COINGECKO_API_KEY"] = "own-key-for-tests"
        os.environ["LONGTAIL_WALLET_OWN_KEY"] = "0"
        self.assertIs(jobs.wallet_client(hack), hack)                      # switched back
        os.environ.pop("LONGTAIL_WALLET_OWN_KEY",
       "LONGTAIL_OWN_FROM")
        os.environ["COINGECKO_DEMO"] = "1"
        self.assertIs(jobs.wallet_client(hack), hack)                      # a demo key cannot read the paid host
        os.environ.pop("COINGECKO_DEMO")
        os.environ["COINGECKO_API_KEY"] = "hack-key-for-tests"
        self.assertIs(jobs.wallet_client(hack), hack)                      # the same key: nothing to switch

    def test_the_usage_page_says_since_when(self):
        from ui import longtailpub as L
        name, note = L.GROUPS["research"]
        self.assertIn("not part of this tracker", name)
        self.assertIn("until 14 December 2026", note)
        self.assertIn("own key", note)


if __name__ == "__main__":
    unittest.main()
