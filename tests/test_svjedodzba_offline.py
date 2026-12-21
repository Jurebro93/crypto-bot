"""21.12. (značajke, svjedodzba): the influencer report card. What happened to a token 1 hour, 1 day and 7 days after
an account's first call, and the dated, sourced "listed by Bubblemaps" fact.

Step 0: the night job's name never gets the paid CoinGecko key. Step 1: kol/tjedan.py (the 7-day measurement, its own
small file, free GeckoTerminal only). Step 2: ui/svjedodzba.py (helpers, card, column, mark). Steps 3 and 4: the public
and the app profile. No network, no key, no AI call.

    python3 -m unittest tests.test_svjedodzba_offline
"""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from event_calendar import http  # noqa: E402

GT = "https://api.geckoterminal.com/api/v2/networks/solana/pools/P1/ohlcv/hour?aggregate=1&limit=1000"
DAY0 = 1797724800   # 2026-12-20 00:00 UTC


def _cg_allow_before(st, job, now, cap=None, night=None):
    """cg_allow as it was on origin/main (7444c7f), copied: the edit may add a refusal for CG_NEVER and nothing else."""
    cap = http.cg_cap(now) if cap is None else cap
    n = st.get("n", 0)
    if n >= cap:
        return False, "dnevni strop"
    if job == "masovno":
        night = http.zagreb_night(now) if night is None else night
        if not night:
            return False, "masovno danju ide na besplatni GeckoTerminal"
        if (st.get("jobs") or {}).get("masovno", 0) >= int(http._env_f("CG_MASOVNO_NIGHT", 1000)):
            return False, "masovno: noćni strop ključa"
    limit = http.allowance(cap, now)
    if job in http.CG_BACKFILL:
        limit -= cap / 24 * max(http._env_f("CG_BACKFILL_RESERVE", 1.0), http._env_f("CG_RESERVE", 0.5))
    elif job not in http.CG_PRIORITY:
        limit -= cap / 24 * http._env_f("CG_RESERVE", 0.5)
    if n >= limit:
        return False, "satni dio potrošen"
    return True, ""


class BezPlacenogPoziva(unittest.TestCase):
    """Step 0: job "svjedodzba" stays on the keyless GeckoTerminal in every state of the day's budget."""

    ENV = ("COINGECKO_API_KEY", "COINGECKO_DEMO", "CG_GAP", "CG_DAILY_CALLS", "DATA_DIR", "CG_JOB", "CG_RESERVE",
           "CG_BACKFILL_RESERVE", "CG_MASOVNO_NIGHT")

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in self.ENV}
        for k in self._env:
            os.environ.pop(k, None)
        self._tmp = tempfile.TemporaryDirectory()
        self._gate = http.GATE_DIR
        http.GATE_DIR = self._tmp.name
        self.now = DAY0 + 23 * 3600 + 1800   # 23:30 UTC: the whole day's budget is open
        self._p = mock.patch.object(http, "_now", return_value=self.now)
        self._p.start()
        http.set_cg_job("svjedodzba")

    def tearDown(self):
        self._p.stop()
        http.set_cg_job(None)
        http.GATE_DIR = self._gate
        self._tmp.cleanup()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_job_is_refused_in_every_state_of_the_day(self):
        os.environ["COINGECKO_API_KEY"] = "CG-test"
        for hour in (0, 1, 3, 12, 23):
            for n in (0, 1, 100, 2999, 3000, 10**6):
                for cap in (None, 0, 1, 3000, 10**7):
                    for night in (None, True, False):
                        st = {"day": "x", "n": n, "jobs": {"svjedodzba": n}, "free": {}}
                        got = http.cg_allow(st, "svjedodzba", DAY0 + hour * 3600, cap, night)
                        self.assertEqual(got, (False, "samo besplatni GeckoTerminal"))

    def test_route_and_gate_stay_keyless_with_a_key_set(self):
        os.environ["COINGECKO_API_KEY"] = "CG-test"
        for demo in (None, "1"):
            if demo:
                os.environ["COINGECKO_DEMO"] = demo
            url, headers = http._cg_route(GT, {"A": "b"})
            self.assertEqual(url, GT)
            self.assertEqual(headers, {"A": "b"})
            self.assertEqual(http.cg_key(), "")
            self.assertEqual(http._shared(GT)[0], "geckoterminal.com")   # the slow shared gate, not the paid one
        self.assertFalse(http._cg_take())
        st = http.cg_status()
        self.assertEqual(st["n"], 0)                       # nothing spent from the day's budget
        self.assertEqual(st["jobs"], {})
        self.assertEqual(st["free"], {"svjedodzba": 2})    # and the free calls are counted under the job

    def test_the_request_that_leaves_get_json_is_the_keyless_one(self):
        os.environ["COINGECKO_API_KEY"] = "CG-test"
        seen = []

        def fetch(req, timeout, retries=None):
            seen.append((req.full_url, dict(req.header_items())))
            return {"ok": 1}
        with mock.patch.object(http, "_fetch", fetch), mock.patch.object(http, "CACHE_DIR", self._tmp.name):
            self.assertEqual(http.get_json(GT, ttl=0), {"ok": 1})
            http.set_cg_job("minute")                      # the same URL for a live job does go to the key
            http.get_json(GT + "&x=1", ttl=0)
        self.assertEqual(seen[0][0], GT)
        self.assertFalse([k for k in seen[0][1] if "cg-" in k.lower()])
        self.assertTrue(seen[1][0].startswith("https://pro-api.coingecko.com/"))

    def test_every_other_job_is_answered_as_before(self):
        jobs = ("minute", "veliki", "range", "momentum", "scan", "masovno", "velikipovijest", "kolfill",
                "tokenstatus", "kol", "midcap", "dugo", "holderi", "graf", "python", "svjedodzba2", "", None)
        n_checked = 0
        for reserve in (None, "0", "2"):
            if reserve is None:
                os.environ.pop("CG_RESERVE", None)
            else:
                os.environ["CG_RESERVE"] = reserve
            for job in jobs:
                for hour in (0, 2, 11, 23):
                    for n in (0, 60, 124, 125, 1500, 2999, 3000):
                        for mas in (0, 999, 1000):
                            for cap in (None, 3000, 100):
                                for night in (None, True, False):
                                    st = {"day": "x", "n": n, "jobs": {"masovno": mas}, "free": {}}
                                    now = DAY0 + hour * 3600 + 5
                                    self.assertEqual(http.cg_allow(dict(st), job, now, cap, night),
                                                     _cg_allow_before(dict(st), job, now, cap, night),
                                                     (job, hour, n, mas, cap, night))
                                    n_checked += 1
        self.assertGreater(n_checked, 10000)
        self.assertEqual(http.CG_NEVER, ("svjedodzba",))
        self.assertFalse(set(http.CG_NEVER) & (set(http.CG_PRIORITY) | set(http.CG_BACKFILL)))


if __name__ == "__main__":
    unittest.main()
