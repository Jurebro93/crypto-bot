"""Check one token by its address (longtail/check.py, longtail/pumpcurve.py), offline only.

Every outside call goes to a fake opener built from the response shapes measured on 8 Dec 2026 (tests/fixtures/ltcheck);
urllib.request.urlopen itself is patched to fail. Covered: the three bonding-curve addresses checked against the real
accounts, every state, the call budget (database token: 0 CoinGecko + 1 RPC; other token: 2 CoinGecko + 1 RPC), the
pool_fates mirror, a pasted wallet never kept anywhere, no authority address, never SOLANA_RPC_URL, the daily cap,
two at a time, the per-visitor limit, both breakers, the cache, bots, summary() still computing, no network at all,
EN = HR keys, and the command line (credit line, never the key)."""
import base64
import contextlib
import copy
import io
import json
import os
import random
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from longtail import pumpcurve as PC  # noqa: E402
from tests.test_longtailui_offline import NOW, build_db  # noqa: E402
from ui import longtailpub as LT  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ltcheck")
MINT = "4uM56EuDmKs2iHTdwWp94hairzeNUxfumwJmb5pXpump"          # graduated on 8 Dec 2026 (PumpSwap pool below)
GRAD_POOL = "4kmManL1aBcD7xs9EKUJ54a2W7oNhVNRS4bJiBTsJLpB"
CREATED = 1796723738                                              # 2026-12-08T09:55:38Z, the PumpSwap pool_created_at
PAIRS = {   # mint -> bonding-curve account, read on 8 Dec 2026 (owner 6EF8...F6P; complete 1 for 4uM56, 0 for two)
    "GWsSUHXdtMSrpbKFgs3uh2pWJZwDWCDQd5PTE5KMpump": "AunKiWRmxwWzDvDYMgNXqxadmSMj8nGKqQfNpMz2qxSA",
    "4uM56EuDmKs2iHTdwWp94hairzeNUxfumwJmb5pXpump": "CLdhuykigyvDudChaQ9z2kiFATqynJjjPs4dvnjRXfiY",
    "5UMftQAfZ1rJiWpachkbwbkp6PdFvB3WWz4zkFNBpump": "FW7DHgxKN5fFVsaSSGNhWEiUcvDq3cuQyFLLsR5qYjjL",
}
WALLET = PC.b58encode(__import__("hashlib").sha256(b"someone's wallet").digest())
AUTH = PC.b58encode(__import__("hashlib").sha256(b"an authority").digest())
SYSTEM = "11111111111111111111111111111111"
SLOT = 478949407


def _fix(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


def wait_for_tracker(timeout=60.0):
    """Wait until the tracker's background refresh has ended. The tracker computes its summary in a thread and then
    writes a copy next to the database, so a test folder removed while that thread still runs can meet the write and
    fail with "Directory not empty" (9.12.: seen once the summary took longer to compute). Call it before removing a
    folder that held a tracker database."""
    for t in threading.enumerate():
        if t.name == "longtail-ui" and t is not threading.current_thread():
            t.join(timeout)


def curve_bytes(flag, n=81):
    return PC.CURVE_DISC + struct.pack("<5Q", 1, 2, 3, 4, 5) + bytes([flag]) + b"\0" * (n - 49)


def curve_acc(flag):
    return {"owner": PC.PUMP_PROGRAM, "lamports": 1, "executable": False, "space": 81,
            "data": [base64.b64encode(curve_bytes(flag)).decode(), "base64"]}


def mint_acc(mint_auth=None, freeze_auth=None, exts=None, t22=True):
    v = copy.deepcopy(_fix("rpc_mint_token2022.json" if t22 else "rpc_mint_token.json")["result"]["value"])
    info = v["data"]["parsed"]["info"]
    info["mintAuthority"], info["freezeAuthority"] = mint_auth, freeze_auth
    if exts:
        info["extensions"] = info.get("extensions", []) + [{"extension": e, "state": {"authority": AUTH}} for e in exts]
    return v


POOL_ACC = {"owner": K.PUMPSWAP_PROGRAM, "lamports": 1, "executable": False, "space": 300, "data": ["AAAA", "base64"]}
WALLET_ACC = {"owner": SYSTEM, "lamports": 5_000_000, "executable": False, "space": 0, "data": ["", "base64"]}


def candles(created=CREATED, n=1, p0=6e-5, last=5e-5):
    ts0 = created - created % 3600
    out = []
    for i in range(n):
        c = last if i == n - 1 else p0 * (1 + 0.1 * i)
        out.append([ts0 + i * 3600, p0 if i == 0 else c, c * 1.1, c * 0.9, c, 1000.0])
    return {"data": {"id": "x", "type": "ohlcv_request_response", "attributes": {"ohlcv_list": list(reversed(out))}}}


class Resp:
    def __init__(self, body):
        self.b = json.dumps(body).encode()

    def read(self):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Net:
    """A fake opener: CoinGecko by path, the RPC by its JSON body. Records every request."""

    def __init__(self, pools=None, ohlcv=None, accounts=None, cg_err=None, rpc_err=None):
        self.pools = pools if pools is not None else _fix("token_pools.json")
        self.ohlcv = ohlcv if ohlcv is not None else candles()
        self.accounts = accounts if accounts is not None else {}
        self.cg_err, self.rpc_err = cg_err, rpc_err
        self.reqs = []

    def cg(self):
        return [r for r in self.reqs if r["data"] is None]

    def rpc(self):
        return [r for r in self.reqs if r["data"] is not None]

    def __call__(self, req, timeout):
        self.reqs.append({"url": req.full_url, "headers": dict(req.header_items()), "data": req.data,
                          "timeout": timeout})
        if req.data is not None:
            if self.rpc_err:
                raise self.rpc_err
            body = json.loads(req.data)
            assert body["method"] == "getMultipleAccounts", body["method"]
            keys = body["params"][0]
            self.last_keys = keys
            return Resp({"jsonrpc": "2.0", "id": 1, "result": {"context": {"slot": SLOT},
                                                               "value": [self.accounts.get(k) for k in keys]}})
        if self.cg_err:
            raise self.cg_err
        if "/ohlcv/hour" in req.full_url:
            return Resp(self.ohlcv)
        if "/tokens/" in req.full_url and req.full_url.split("?")[0].endswith("/pools"):
            return Resp(self.pools)
        raise AssertionError("unexpected request " + req.full_url.split("?")[0])


def http(code):
    return urllib.error.HTTPError("https://x.invalid", code, "err", {}, None)


def _fail_urlopen(*a, **k):
    raise AssertionError("urllib.request.urlopen must not be called in an offline test")


class Base(unittest.TestCase):
    def setUp(self):
        K.reset()
        self.p_open = mock.patch("urllib.request.urlopen", side_effect=_fail_urlopen)
        self.urlopen = self.p_open.start()
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_CG_KEY": "", "LONGTAIL_DB": "/nonexistent/survival.db",
                                                "SOLANA_RPC_URL": "https://fake-paid.invalid"})
        self.env.start()
        os.environ.pop(K.RPC_ENV, None)
        LT.drop_cache()

    def tearDown(self):
        self.p_open.stop()
        self.env.stop()
        LT.drop_cache()
        K.reset()

    def assertNoFakePaid(self, net):
        for r in net.reqs:
            self.assertNotIn("fake-paid", r["url"])


# ---------- pumpcurve -------------------------------------------------------------------------------------------------

class Curve(unittest.TestCase):
    def test_three_verified_pairs(self):
        for mint, curve in PAIRS.items():
            self.assertEqual(PC.curve_address(mint), curve)

    def test_pda_is_off_curve_and_a_keypair_address_is_on_it(self):
        for curve in PAIRS.values():
            self.assertFalse(PC.on_curve(PC.b58decode(curve)))
        for mint in PAIRS:   # pump.fun mints are keypair addresses: points on ed25519
            self.assertTrue(PC.on_curve(PC.b58decode(mint)))
        self.assertFalse(PC.on_curve(b"\x01" * 31))

    def test_base58_round_trip(self):
        rng = random.Random(3)
        for _ in range(50):
            b = bytes(rng.randrange(256) for _ in range(32))
            self.assertEqual(PC.b58decode(PC.b58encode(b)), b)
        self.assertEqual(PC.b58encode(b"\0\0\1"), "112")
        for bad in ("0OIl", "abc!", "with space"):
            with self.assertRaises(ValueError):
                PC.b58decode(bad)

    def test_parse_curve(self):
        self.assertEqual(PC.parse_curve(curve_bytes(1)), "complete")
        self.assertEqual(PC.parse_curve(curve_bytes(0)), "open")
        self.assertEqual(PC.parse_curve(curve_bytes(0, n=49)), "open")
        self.assertEqual(PC.parse_curve(curve_bytes(2)), "unknown")
        self.assertEqual(PC.parse_curve(curve_bytes(1)[:48]), "unknown")
        self.assertEqual(PC.parse_curve(b"\0" * 8 + curve_bytes(1)[8:]), "unknown")
        for junk in (None, b"", "text", 5, [1, 2]):
            self.assertEqual(PC.parse_curve(junk), "unknown")


# ---------- states out of the database ----------------------------------------------------------------------------------

class Live(Base):
    def run_check(self, net, text=MINT, now=CREATED + 14 * 60, **kw):
        return K.check(text, now=now, fetch=net, **kw)

    def test_graduated_live_two_cg_one_rpc(self):
        net = Net(accounts={MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)})
        r = self.run_check(net)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (2, 1))
        self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))
        self.assertEqual(net.last_keys, [MINT, GRAD_POOL, PAIRS[MINT]])
        body = json.loads(net.rpc()[0]["data"])
        self.assertEqual(body["params"][1], {"encoding": "jsonParsed", "commitment": "confirmed"})
        self.assertNotIn("origin", {k.lower() for k in net.rpc()[0]["headers"]})
        self.assertEqual(r["mint"], MINT)
        self.assertEqual(r["pool"], GRAD_POOL)
        self.assertEqual(r["launchpad"], "pump.fun")
        self.assertFalse(r["in_sample"])
        self.assertEqual(r["created_ts"], CREATED)
        self.assertAlmostEqual(r["age_h"], 14 / 60, places=2)
        self.assertEqual(r["liq_usd"], 10.0271)
        self.assertFalse(r["fate"]["dead"])
        self.assertAlmostEqual(r["fate"]["now_x"], 5 / 6, places=2)
        self.assertEqual(r["solana"], {"slot": SLOT, "curve": "complete", "pool_program": "pumpswap",
                                       "mint_auth": False, "freeze_auth": False, "risky_ext": [],
                                       "token_program": "token-2022"})
        self.assertTrue(r["path"])
        self.assertNoFakePaid(net)
        for u in (x["url"] for x in net.reqs):
            self.assertTrue(u.startswith(K.RPC_DEFAULT) or u.startswith("https://api.geckoterminal.com/api/v2"), u)
        self.assertIn("include=dex%2Cbase_token%2Cquote_token", net.cg()[0]["url"])
        self.assertIn("limit=200", net.cg()[1]["url"])
        self.assertLessEqual(max(x["timeout"] for x in net.cg()), K.CG_TIMEOUT_S)
        self.assertLessEqual(net.rpc()[0]["timeout"], K.RPC_TIMEOUT_S)
        en = K.headline(r, "en")
        self.assertTrue(en.startswith("Graduated from pump.fun 14 min ago"), en)
        self.assertIn("still alive by the tracker's rule", en)
        self.assertIn("0.83x", en)
        self.assertIn("not yet in the tracker's sample", en)
        self.assertIn("prije 14 min", K.headline(r, "hr"))
        rs = K.reasons(r, "en")
        self.assertTrue(any(f"slot {SLOT:,}" in x for x in rs), rs)
        self.assertTrue(any("PumpSwap program" in x for x in rs))
        self.assertTrue(any("mint and freeze authority revoked" in x for x in rs))

    def test_old_pool_reads_the_trackers_window_only(self):
        # the tracker stores 170 hourly candles from creation (collect.finalize): the same window, still one call
        net = Net(accounts={MINT: mint_acc()}, ohlcv=candles(n=200, last=1e-5))
        r = self.run_check(net, now=CREATED + 30 * 86400)
        self.assertIn(f"before_timestamp={CREATED + 170 * 3600}", net.cg()[1]["url"])
        self.assertLessEqual(max(a for a, _x in r["path"]), 171)
        self.assertGreater(r["fate"]["now_x"], 1)   # the last point inside the window, not the one at 200 h
        # a pool aged 185 h without before_timestamp: the candles past the window are left out as well
        K.reset()
        net = Net(accounts={MINT: mint_acc()}, ohlcv=candles(n=190, last=1e-5))
        r = self.run_check(net, now=CREATED + 185 * 3600)
        self.assertIn(f"before_timestamp={CREATED + 170 * 3600}", net.cg()[1]["url"])
        self.assertLessEqual(max(a for a, _x in r["path"]), 171)
        K.reset()
        net = Net(accounts={MINT: mint_acc()}, ohlcv=candles(n=100))
        self.run_check(net, now=CREATED + 100 * 3600)
        self.assertNotIn("before_timestamp", net.cg()[1]["url"])

    def test_candles_failure_keeps_the_graduation(self):
        class N(Net):
            def __call__(self, req, timeout):
                if "/ohlcv/" in req.full_url:
                    self.reqs.append({"url": req.full_url, "headers": {}, "data": None, "timeout": timeout})
                    raise http(429)
                return super().__call__(req, timeout)
        net = N(accounts={MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)})
        r = self.run_check(net)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual(r["pool"], GRAD_POOL)
        self.assertIsNone(r["fate"])
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (2, 1))
        self.assertEqual(K._st["brk"]["cg"]["fails"], 1)
        self.assertNotIn("cg", K._st["cache"].get(MINT, {}))   # a partial answer is not cached
        self.assertTrue(K.headline(r, "en").startswith("Graduated from pump.fun"))

    def test_on_curve_and_graduated_without_cg_pool(self):
        pools = _fix("token_pools.json")
        pools["data"] = [p for p in pools["data"] if p["relationships"]["dex"]["data"]["id"] == "pump-fun"]
        net = Net(pools=pools, accounts={MINT: mint_acc(), PAIRS[MINT]: curve_acc(0)})
        r = self.run_check(net)
        self.assertEqual(r["state"], "on_curve")
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (1, 1))
        self.assertIn(f"slot {SLOT:,}", K.headline(r, "en"))
        self.assertIn("bonding krivulji", K.headline(r, "hr"))
        K.reset()
        net = Net(pools=pools, accounts={MINT: mint_acc(), PAIRS[MINT]: curve_acc(1)})
        r = self.run_check(net)
        self.assertEqual(r["state"], "not_indexed")
        self.assertIn("Graduated on Solana", K.headline(r, "en"))

    def test_not_indexed(self):
        net = Net(pools={"data": []}, accounts={MINT: mint_acc()})
        r = self.run_check(net)
        self.assertEqual(r["state"], "not_indexed")
        self.assertEqual(r["mint"], MINT)
        self.assertIn("no pool for this token yet", K.headline(r, "en"))
        K.reset()
        net = Net(pools={"data": []}, accounts={MINT: mint_acc(), PAIRS[MINT]: curve_acc(0)})
        self.assertEqual(self.run_check(net)["state"], "on_curve")
        K.reset()
        net = Net(cg_err=http(404), accounts={MINT: mint_acc(), PAIRS[MINT]: curve_acc(1)})
        r = self.run_check(net)
        self.assertEqual(r["state"], "not_indexed")
        self.assertIn("Graduated on Solana", K.headline(r, "en"))

    def test_not_launchpad(self):
        pools = _fix("token_pools.json")
        for p in pools["data"]:
            p["relationships"]["dex"]["data"]["id"] = "orca"
        net = Net(pools=pools, accounts={MINT: mint_acc()})
        r = self.run_check(net)
        self.assertEqual(r["state"], "not_launchpad")
        self.assertEqual(r["calls"]["cg"], 1)
        self.assertIn("pump.fun, letsbonk and bags", K.headline(r, "en"))

    def test_invalid_makes_no_call(self):
        net = Net()
        for bad in ("", "   ", "hello", "0x1234", "<script>", "1" * 44, "z" * 44, None, 12345,
                    MINT + "x", "So1111111111111111111111111111111111111111" + "2!"):
            r = K.check(bad, fetch=net)
            self.assertEqual(r["state"], "invalid")
            self.assertIsNone(r["mint"])
            self.assertEqual(K.reasons(r, "en"), [])
        self.assertEqual(net.reqs, [])
        self.urlopen.assert_not_called()
        self.assertEqual(K.headline(K.check("nope"), "en"), "That is not a Solana token address.")

    def test_wallet_is_not_token_and_never_kept(self):
        net = Net(pools={"data": []}, accounts={WALLET: WALLET_ACC})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            r = K.check("  " + WALLET + " ", fetch=net, client="10.0.0.9", now=CREATED)
            rc = K.main([WALLET])  # the CLI: same answer, input not printed (urlopen patched: unavailable or refused)
        self.assertEqual(r["state"], "not_token")
        blob = json.dumps(r) + json.dumps(K.stats()) + repr(K._st) + out.getvalue() + err.getvalue()
        blob += K.headline(r, "en") + K.headline(r, "hr") + "".join(K.reasons(r, "en") + K.reasons(r, "hr"))
        self.assertNotIn(WALLET, blob)
        self.assertNotIn(WALLET[:8], blob)
        self.assertNotIn(PC.curve_address(WALLET), blob)
        self.assertNotIn(WALLET, K._st["cache"])
        self.assertNotIn("10.0.0.9", repr(K._st))
        self.assertIn(rc, (0, 2))
        self.assertIn("not a token address", K.headline(r, "en"))
        self.assertEqual(K.reasons(r, "en"), [])

    def test_no_authority_address_in_result(self):
        net = Net(accounts={MINT: mint_acc(mint_auth=AUTH, freeze_auth=AUTH, exts=("permanentDelegate", "cpiGuard")),
                            GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)})
        r = self.run_check(net)
        blob = json.dumps(r) + "".join(K.reasons(r, "en") + K.reasons(r, "hr"))
        self.assertNotIn(AUTH, blob)
        self.assertTrue(r["solana"]["mint_auth"])
        self.assertTrue(r["solana"]["freeze_auth"])
        self.assertEqual(r["solana"]["risky_ext"], ["permanentDelegate"])
        rs = K.reasons(r, "en")
        self.assertTrue(rs[0].startswith("Read from Solana now"), rs)   # something risky: Solana goes first
        self.assertIn("permanentDelegate", rs[0])
        self.assertIn("mint authority still set", rs[0])

    def test_rpc_url_never_solana_rpc_url(self):
        net = Net(accounts={MINT: mint_acc()})
        self.run_check(net)
        self.assertNoFakePaid(net)
        self.assertTrue(net.rpc()[0]["url"].startswith(K.RPC_DEFAULT))
        K.reset()
        with mock.patch.dict(os.environ, {K.RPC_ENV: "https://my-check-rpc.invalid"}):
            net = Net(accounts={MINT: mint_acc()})
            self.run_check(net)
            self.assertEqual(net.rpc()[0]["url"], "https://my-check-rpc.invalid")

    def test_key_host_and_header_from_gecko_never_in_result(self):
        with mock.patch.dict(os.environ, {"LONGTAIL_OWN_FROM": "never", "LONGTAIL_CG_KEY": "secret-test"}):
            net = Net(accounts={MINT: mint_acc()})
            r = self.run_check(net)
        self.assertTrue(net.cg()[0]["url"].startswith("https://pro-api.coingecko.com/api/v3/onchain"))
        self.assertEqual({k.lower(): v for k, v in net.cg()[0]["headers"].items()}["x-cg-pro-api-key"], "secret-test")
        self.assertNotIn("secret-test", json.dumps(r) + json.dumps(K.stats()))

    def test_no_network_is_unavailable(self):
        self.urlopen.side_effect = urllib.error.URLError("no network")
        r = K.check(MINT, now=CREATED)
        self.assertEqual(r["state"], "unavailable")
        self.assertIsNone(r["mint"])
        self.assertEqual(r["solana"], {"error": "unavailable"})
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (1, 1))
        self.assertIn("unavailable", K.headline(r, "en"))
        for err in (TimeoutError(), OSError("x"), http(500), ValueError("bad json")):
            K.reset()
            self.urlopen.side_effect = err
            self.assertEqual(K.check(MINT, now=CREATED)["state"], "unavailable")

    def test_garbage_responses_never_raise(self):
        for pools, acc in (({"data": "x"}, {MINT: {"data": 5}}), ({"nope": 1}, {MINT: "x"}),
                           ({"data": [{"attributes": None}]}, {})):
            K.reset()
            r = self.run_check(Net(pools=pools, accounts=acc))
            self.assertIn(r["state"], K.STATES)

    def test_bot_never_calls(self):
        for ua in ("Googlebot/2.1", "facebookexternalhit preview", "Slackbot-LinkExpanding", "SomeCrawler",
                   "python fetch"):
            net = Net(accounts={MINT: mint_acc()})
            r = self.run_check(net, ua=ua)
            self.assertEqual(net.reqs, [], ua)
            self.assertEqual(r["limited"], "bot")
            self.assertEqual(r["state"], "unavailable")
            self.assertIsNone(r["mint"])
        self.assertEqual(K.stats()["refused"], 5)

    def test_daily_cap(self):
        with mock.patch.object(K, "DAY_CAP", 2):
            for i in range(2):
                net = Net(accounts={MINT: mint_acc()})
                self.run_check(net, now=CREATED + 1000 * i)   # past the 60 s RPC cache
                self.assertTrue(net.reqs)
            net = Net(accounts={MINT: mint_acc()})
            r = self.run_check(net, now=CREATED + 5000)
            self.assertEqual(net.reqs, [])
            self.assertEqual(r["limited"], "cap")
            self.assertIn("paused for today", K.headline(r, "en"))
            self.assertIn("pauzirani su za danas", K.headline(r, "hr"))
            net = Net(accounts={MINT: mint_acc()})
            r = self.run_check(net, now=CREATED + 86400)   # a new UTC day
            self.assertTrue(net.reqs)
        st = K.stats()
        self.assertEqual(set(st), {"day", "checks", "cg", "rpc", "cached", "refused", "uncached", "cap"})

    def test_two_at_a_time(self):
        self.assertTrue(K._sem.acquire(blocking=False))
        self.assertTrue(K._sem.acquire(blocking=False))
        try:
            net = Net(accounts={MINT: mint_acc()})
            r = self.run_check(net)
            self.assertEqual(r["state"], "busy")
            self.assertEqual(net.reqs, [])
            r = self.run_check(net, client="9.9.9.9")
            self.assertEqual(K.stats()["uncached"], 0)   # a busy answer uses neither the cap nor the visitor's hour
            self.assertEqual(K._st["visitors"].get(K._visitor("9.9.9.9")), [])
            self.assertIn("Busy", K.headline(r, "en"))
        finally:
            K._sem.release()
            K._sem.release()
        net = Net(accounts={MINT: mint_acc()})
        self.assertEqual(self.run_check(net)["state"], "graduated")
        self.assertTrue(K._sem.acquire(blocking=False))   # released again after the check
        self.assertTrue(K._sem.acquire(blocking=False))
        K._sem.release()
        K._sem.release()

    def test_per_visitor_limit(self):
        with mock.patch.object(K, "VISITOR_HOUR", 3):
            for i in range(3):
                net = Net(accounts={MINT: mint_acc()})
                self.run_check(net, now=CREATED + 100 * i, client="1.2.3.4")
                self.assertTrue(net.reqs, i)
            net = Net(accounts={MINT: mint_acc()})
            r = self.run_check(net, now=CREATED + 400, client="1.2.3.4")
            self.assertEqual(net.reqs, [])
            self.assertEqual(r["limited"], "visitor")
            net = Net(accounts={MINT: mint_acc()})
            self.run_check(net, now=CREATED + 500, client="5.6.7.8")
            self.assertTrue(net.reqs)
            net = Net(accounts={MINT: mint_acc()})
            self.run_check(net, now=CREATED + 4000, client="1.2.3.4")   # an hour later
            self.assertTrue(net.reqs)
        self.assertNotIn("1.2.3.4", repr(K._st))

    def test_cg_breaker(self):
        net = Net(cg_err=http(429), accounts={MINT: mint_acc()})
        for i in range(2):
            self.run_check(net, now=CREATED + 100 * i)
        self.assertEqual(len(net.cg()), 2)
        net2 = Net(accounts={MINT: mint_acc()})
        r = self.run_check(net2, now=CREATED + 300)
        self.assertEqual(net2.cg(), [])
        self.assertEqual(r["limited"], "paused")
        net3 = Net(accounts={MINT: mint_acc()})
        self.run_check(net3, now=CREATED + 300 + K.BREAK_S + 1)
        self.assertEqual(len(net3.cg()), 2)

    def test_cg_breaker_not_on_404(self):
        net = Net(cg_err=http(404), accounts={MINT: mint_acc()})
        for i in range(4):
            self.run_check(net, now=CREATED + 100 * i)
        self.assertEqual(len(net.cg()), 4)

    def test_rpc_breaker(self):
        net = Net(rpc_err=urllib.error.URLError("down"))
        for i in range(3):
            r = self.run_check(net, now=CREATED + 100 * i)
        self.assertEqual(len(net.rpc()), 3)
        self.assertEqual(r["solana"], {"error": "unavailable"})
        self.assertTrue(any("Solana read unavailable right now" in x for x in K.reasons(r, "en")))
        net2 = Net(accounts={MINT: mint_acc()})
        r = self.run_check(net2, now=CREATED + 400)
        self.assertEqual(net2.rpc(), [])
        self.assertEqual(len(net2.cg()), 2)
        self.assertEqual(r["state"], "graduated")
        self.assertTrue(any("Solana read unavailable right now" in x for x in K.reasons(r, "en")))
        self.assertTrue(any("Čitanje sa Solane trenutno nije dostupno" in x for x in K.reasons(r, "hr")))

    def test_a_solana_read_that_times_out_is_sent_once_more(self):
        # 14.12. (judge check): the public node did not answer 8 of 32 page loads in time and the page said "Solana
        # read unavailable right now"; one more try inside the same RPC_TIMEOUT_S
        class Slow(Net):
            def __init__(self, fails, err, **kw):
                super().__init__(**kw)
                self.fails, self.err = fails, err

            def __call__(self, req, timeout):
                if req.data is not None and len(self.rpc()) < self.fails:
                    self.reqs.append({"url": req.full_url, "data": req.data, "timeout": timeout})
                    raise self.err
                return super().__call__(req, timeout)

        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        for err in (TimeoutError(), urllib.error.URLError(TimeoutError("timed out"))):
            K.reset()
            net = Slow(1, err, accounts=acc)
            r = self.run_check(net)
            self.assertEqual(len(net.rpc()), 2)                           # the same read, twice
            self.assertEqual(net.rpc()[0]["data"], net.rpc()[1]["data"])
            self.assertEqual(r["calls"]["rpc"], 2)                        # both requests are counted
            self.assertEqual(r["solana"]["slot"], SLOT)
            self.assertTrue(any(f"slot {SLOT:,}" in x for x in K.reasons(r, "en")))
            self.assertLessEqual(net.rpc()[0]["timeout"], K.RPC_TRY_S)
            # the second try ends where the one read ended before (this fake fails at once, so all of it is left)
            self.assertLessEqual(net.rpc()[1]["timeout"], K.RPC_TIMEOUT_S)
        self.assertLess(K.RPC_TRY_S + K.RPC_RETRY_MIN_S, K.RPC_TIMEOUT_S)   # a first try that times out leaves a second
        K.reset()
        net = Slow(5, TimeoutError(), accounts=acc)                       # the node stays silent: two tries, no more
        r = self.run_check(net)
        self.assertEqual((len(net.rpc()), r["calls"]["rpc"]), (2, 2))
        self.assertEqual(r["solana"], {"error": "unavailable"})
        self.assertTrue(any("Solana read unavailable right now" in x for x in K.reasons(r, "en")))
        for err in (urllib.error.URLError("down"), http(429), http(500), OSError("refused")):
            K.reset()                                                     # a refusal: one try, as before
            net = Slow(5, err, accounts=acc)
            r = self.run_check(net)
            self.assertEqual((len(net.rpc()), r["calls"]["rpc"]), (1, 1), err)

    # 14.12. (judge check, second round): the last answered read of a token is kept for when the node is silent

    ACC = {MINT: None, GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
    T0 = CREATED + 600              # 2026-12-08 10:05:38 UTC, the time of the read that was answered
    AT = "10:05:38"

    def _answered(self):
        acc = dict(self.ACC, **{MINT: mint_acc()})
        r = self.run_check(Net(accounts=acc), now=self.T0)
        self.assertEqual(r["solana"]["slot"], SLOT)
        self.assertNotIn("reused", r["solana"])                           # read in this answer: "now" is true
        self.assertNotIn("read_ts", r["solana"])
        self.assertTrue(any(x.startswith(f"Read from Solana now (slot {SLOT:,})") for x in K.reasons(r, "en")))
        return acc, r

    def _sol(self, r, lang="en"):
        start = ({"en": "Read from Solana", "hr": "Pročitano sa Solane"}[lang], K.T[lang]["sol_na"])
        return next(x for x in K.reasons(r, lang) if x.startswith(start))

    def test_a_read_with_no_answer_shows_the_last_read_with_its_time(self):
        acc, first = self._answered()
        what = "the pump.fun bonding curve is complete; the pool is an account of the PumpSwap program; mint and " \
               "freeze authority revoked"
        for err, sent in ((TimeoutError(), 2), (urllib.error.URLError("down"), 1), (http(429), 1)):
            K._st["brk"]["rpc"].update(fails=0, until=0.0)                # this test is not about the breaker
            net = Net(accounts=acc, rpc_err=err)
            r = self.run_check(net, now=self.T0 + 240)                    # past the 60 s cache: a live read is sent
            self.assertEqual((len(net.rpc()), r["calls"]["rpc"]), (sent, sent), err)
            self.assertEqual(r["state"], "graduated")
            want = dict(first["solana"], read_ts=self.T0, reused="no_answer")
            self.assertEqual(r["solana"], want)                           # the earlier read, slot included
            self.assertEqual(self._sol(r), f"Read from Solana at {self.AT} UTC (slot {SLOT:,}), 4 min ago: {what}. "
                                           "The Solana node did not answer just now.")
            self.assertEqual(self._sol(r, "hr"),
                             f"Pročitano sa Solane u {self.AT} UTC (slot {SLOT:,}".replace(",", ".")
                             + "), prije 4 min: pump.fun bonding krivulja je završena; pool je račun PumpSwap "
                               "programa; ovlasti za izdavanje i zamrzavanje su ukinute. Solana čvor upravo sada "
                               "nije odgovorio.")
            for lang in ("en", "hr"):
                text = " ".join(K.reasons(r, lang))
                self.assertNotIn("Read from Solana now", text)
                self.assertNotIn("upravo sada (slot", text)
                self.assertNotIn("unavailable", text)

    def test_the_kept_read_is_never_used_after_ten_minutes_or_for_another_token(self):
        acc, _first = self._answered()
        net = Net(accounts=acc, rpc_err=TimeoutError())
        r = self.run_check(net, now=self.T0 + K.LAST_READ_S)              # exactly ten minutes old: still shown
        self.assertEqual(r["solana"]["reused"], "no_answer")
        self.assertIn("10 min ago", self._sol(r))
        K._st["brk"]["rpc"].update(fails=0, until=0.0)
        r = self.run_check(Net(accounts=acc, rpc_err=TimeoutError()), now=self.T0 + K.LAST_READ_S + 1)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual(r["solana"], {"error": "unavailable"})           # as before: nothing invented
        self.assertEqual(self._sol(r), "Solana read unavailable right now.")
        self.assertEqual(K.LAST_READ_S, 600)
        K.reset()                                                         # no earlier read at all
        r = self.run_check(Net(accounts=acc, rpc_err=TimeoutError()), now=self.T0 + 240)
        self.assertEqual(r["solana"], {"error": "unavailable"})
        self.assertEqual(self._sol(r), "Solana read unavailable right now.")
        self.assertEqual(self._sol(r, "hr"), "Čitanje sa Solane trenutno nije dostupno.")
        K.reset()                                                         # a read of one token is not another's
        self._answered()
        other = "GWsSUHXdtMSrpbKFgs3uh2pWJZwDWCDQd5PTE5KMpump"
        self.assertIsNone(K._kept_read(other, self.T0 + 1))
        self.assertEqual(K._kept_read(MINT, self.T0 + 1)[0], self.T0)

    def test_a_read_from_the_short_cache_says_its_time_not_now(self):
        acc, first = self._answered()
        net = Net(accounts=acc)
        r = self.run_check(net, now=self.T0 + 40)                         # inside RPC_CACHE_S: no request at all
        self.assertEqual(net.reqs, [])
        self.assertEqual(r["solana"], dict(first["solana"], read_ts=self.T0, reused="recent"))
        sol = self._sol(r)
        self.assertTrue(sol.startswith(f"Read from Solana at {self.AT} UTC (slot {SLOT:,}), 40 s ago: "), sol)
        self.assertNotIn("did not answer", sol)                           # none was sent, so none went unanswered
        self.assertTrue(self._sol(r, "hr").startswith(f"Pročitano sa Solane u {self.AT} UTC (slot "))
        self.assertIn("), prije 40 s: ", self._sol(r, "hr"))

    def test_with_reads_paused_the_kept_read_is_shown_without_a_request(self):
        acc, _first = self._answered()
        for i in range(K.RPC_BREAK_N):                                    # the node refuses: the breaker opens
            self.run_check(Net(accounts=acc, rpc_err=urllib.error.URLError("down")), now=self.T0 + 100 * (i + 1))
        net = Net(accounts=acc)
        r = self.run_check(net, now=self.T0 + 400)
        self.assertEqual((net.rpc(), r["limited"], r["calls"]["rpc"]), ([], "paused", 0))
        self.assertEqual((r["solana"]["reused"], r["solana"]["read_ts"]), ("earlier", self.T0))
        sol = self._sol(r)
        self.assertTrue(sol.startswith(f"Read from Solana at {self.AT} UTC (slot {SLOT:,}), 6 min ago: "), sol)
        self.assertNotIn("did not answer", sol)                           # no request went out in this answer

    def test_the_kept_read_never_decides_the_state(self):
        pools = _fix("token_pools.json")
        pools["data"] = [p for p in pools["data"] if p["relationships"]["dex"]["data"]["id"] == "pump-fun"]
        open_acc = {MINT: mint_acc(), PAIRS[MINT]: curve_acc(0)}
        r = self.run_check(Net(pools={"data": []}, accounts=open_acc), now=self.T0)
        self.assertEqual(r["state"], "on_curve")                          # decided by the live read of the curve
        self.assertIn(f"slot {SLOT:,}", K.headline(r, "en"))
        # ten minutes later CoinGecko still has no pool and the node is silent: the read of before is shown with
        # its time, but it no longer says where the token is, and the headline names no slot
        net = Net(pools={"data": []}, accounts=open_acc, rpc_err=TimeoutError())
        r = self.run_check(net, now=self.T0 + K.CACHE_S + 60)
        self.assertEqual((len(net.cg()), len(net.rpc())), (1, 2))
        self.assertEqual(r["state"], "not_indexed")
        self.assertEqual(r["solana"]["reused"], "no_answer")
        self.assertNotIn("slot", K.headline(r, "en"))
        self.assertIn("6 min ago: the token is still on the pump.fun bonding curve", self._sol(r))
        K._st["brk"]["rpc"].update(fails=0, until=0.0)
        net = Net(pools=pools, accounts=open_acc, rpc_err=TimeoutError())  # CoinGecko lists its curve pool
        r = self.run_check(net, now=self.T0 + K.CACHE_S + 120)
        self.assertEqual((r["state"], r["solana"]["reused"]), ("on_curve", "no_answer"))
        self.assertEqual(K.headline(r, "en"), "Still on the pump.fun bonding curve.")
        # CoinGecko and the node both silent: unavailable as before, nothing of the kept read is shown
        K._st["brk"]["rpc"].update(fails=0, until=0.0)
        r = self.run_check(Net(cg_err=http(500), accounts=open_acc, rpc_err=TimeoutError()),
                           now=self.T0 + K.CACHE_S + 180)
        self.assertEqual((r["state"], r["mint"], r["solana"]), ("unavailable", None, {"error": "unavailable"}))

    def test_the_kept_reads_are_bounded_hold_no_address_and_survive_threads(self):
        self.assertLessEqual(K.LAST_READ_N, 500)
        sol = {"slot": 1, "curve": "open", "pool_program": None, "mint_auth": False, "freeze_auth": False,
               "risky_ext": [], "token_program": "token"}
        mints = [PC.b58encode(__import__("hashlib").sha256(b"mint %d" % i).digest()) for i in range(K.LAST_READ_N + 40)]
        for i, m in enumerate(mints):
            K._keep_read(m, self.T0 + i * 0.001, sol)
        self.assertEqual(len(K._st["last"]), K.LAST_READ_N)
        self.assertIsNone(K._kept_read(mints[0], self.T0 + 1))            # the oldest read left first
        self.assertEqual(K._kept_read(mints[-1], self.T0 + 1)[1], sol)
        K._keep_read(mints[-1], self.T0 + K.LAST_READ_S + 5, sol)         # a write drops what is too old to be used
        self.assertEqual(list(K._st["last"]), [mints[-1]])
        got = K._kept_read(mints[-1], self.T0 + K.LAST_READ_S + 6)
        got[1]["slot"] = 99                                               # a copy: the kept read cannot be changed
        self.assertEqual(K._kept_read(mints[-1], self.T0 + K.LAST_READ_S + 6)[1]["slot"], 1)
        K.reset()
        self.assertEqual(len(K._st["last"]), 0)
        # a wallet is never kept, and what is kept of a token holds no address
        self.run_check(Net(pools={"data": []}, accounts={WALLET: WALLET_ACC}), text=WALLET, now=self.T0)
        self.assertEqual(len(K._st["last"]), 0)
        self.run_check(Net(accounts=dict(self.ACC, **{MINT: mint_acc(AUTH, AUTH)})), now=self.T0)
        kept = K._st["last"][MINT][1]
        self.assertEqual(set(kept), {"slot", "curve", "pool_program", "mint_auth", "freeze_auth", "risky_ext",
                                     "token_program"})
        self.assertNotIn(AUTH, repr(K._st["last"]))
        self.assertFalse(K.ADDR_RE.search(json.dumps(kept)))
        errs = []

        def work(k):
            try:
                for i in range(300):
                    m = mints[(k * 37 + i) % len(mints)]
                    K._keep_read(m, self.T0 + i, sol)
                    K._kept_read(m, self.T0 + i)
            except Exception as e:  # noqa: BLE001
                errs.append(e)
        ths = [threading.Thread(target=work, args=(k,)) for k in range(8)]
        for th in ths:
            th.start()
        for th in ths:
            th.join(30)
        self.assertEqual(errs, [])
        self.assertLessEqual(len(K._st["last"]), K.LAST_READ_N)

    def test_the_texts_no_longer_promise_a_single_request(self):
        # a second request can leave on a timeout, so "one call" / "one try per request" were no longer true
        from ui import hackathon as H
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "README.md"), encoding="utf-8") as f:
            readme = " ".join(f.read().split())
        self.assertNotIn("one to the public Solana RPC", readme)
        self.assertIn("one read of the public Solana RPC, sent once more if the node does not answer in time", readme)
        self.assertNotIn("with one read-only `getMultipleAccounts` call", readme)
        doc = " ".join(K.__doc__.split())
        self.assertNotIn("one try per request", doc)
        self.assertIn("sent once more inside the same 4 s when the node does not answer in time", doc)
        self.assertEqual(K.RPC_TIMEOUT_S, 4.0)
        en, hr = H.T["en"]["sol_check"], H.T["hr"]["sol_check"]
        self.assertNotIn("one read-only call", en)
        self.assertNotIn("jedan poziv", hr)
        self.assertIn("sent once more if the node does not answer in time", en)
        self.assertIn("poslan još jednom ako čvor ne odgovori na vrijeme", hr)
        self.assertEqual(K.LAST_READ_S, 600)                              # "10 minutes" in the three texts
        for text in (en, readme, doc):
            self.assertRegex(text, r"(past|last|for) 10 min")
        self.assertIn("proteklih 10 minuta", hr)

    def test_cache(self):
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        net = Net(accounts=acc)
        self.run_check(net, now=CREATED + 600)
        self.assertEqual(len(net.reqs), 3)
        net = Net(accounts=acc)
        r = self.run_check(net, now=CREATED + 630)
        self.assertEqual(net.reqs, [])
        self.assertEqual(r["calls"], {"cg": 0, "rpc": 0, "cached": True})
        self.assertEqual(r["state"], "graduated")
        self.assertAlmostEqual(r["age_h"], 630 / 3600, places=3)
        net = Net(accounts=acc)
        r = self.run_check(net, now=CREATED + 720)   # Solana part older than 60 s: one RPC call only
        self.assertEqual((len(net.cg()), len(net.rpc())), (0, 1))
        net = Net(accounts=acc)
        self.run_check(net, now=CREATED + 600 + K.CACHE_S + 1)
        self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))
        self.assertEqual(K.stats()["cached"], 1)

    def test_no_call_at_import(self):
        import importlib
        importlib.reload(PC)
        importlib.reload(K)
        self.urlopen.assert_not_called()

    def test_pool_entry_unknown_without_database(self):
        net = Net()
        r = K.check(pool=GRAD_POOL, fetch=net)
        self.assertEqual(r["state"], "not_indexed")
        self.assertEqual(net.reqs, [])


# ---------- the tracker's database ----------------------------------------------------------------------------------

class WithDb(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path)
        cls._real_addresses(cls.path)

    @staticmethod
    def _real_addresses(path):
        """The synthetic database draws 44 random base58 characters, which often decode to 33 bytes: give every pool
        and token a valid 32-byte address (pump.fun tokens keep their vanity suffix shape only by launchpad column)."""
        import hashlib
        import sqlite3
        con = sqlite3.connect(path)
        # LT2 (9.12.): the tracker counts a graduation only from when it first saw it. The check's cohort tests need
        # a sample it saw from the start (in the shared builder most pools are found 8 days late, which leaves no
        # group big enough once the numbers are counted that way)
        con.execute("UPDATE pools SET first_seen_ts = created_ts + 60")
        for pool, tok in con.execute("SELECT pool, token FROM pools").fetchall():
            np_ = PC.b58encode(hashlib.sha256(b"pool" + pool.encode()).digest())
            nt = PC.b58encode(hashlib.sha256(b"token" + tok.encode()).digest())
            con.execute("UPDATE pools SET pool=?, token=? WHERE pool=?", (np_, nt, pool))
            for t in ("candles", "obs", "snipers"):
                con.execute(f"UPDATE {t} SET pool=? WHERE pool=?", (np_, pool))
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        wait_for_tracker()   # a refresh still running would write into the folder while it is removed
        cls.tmp.cleanup()

    def setUp(self):
        super().setUp()
        os.environ["LONGTAIL_DB"] = self.path
        self.con = LT._ro(self.path)
        self.rows = LT.pool_fates(self.con)

    def tearDown(self):
        self.con.close()
        super().tearDown()

    def _valid(self, pred):
        for r in sorted(self.rows, key=lambda r: r["created_ts"]):
            if K._valid(r["token"]) and K._valid(r["pool"]) and r["launchpad"] == "pump.fun" and pred(r):
                return r
        self.skipTest("no such row in the synthetic database")

    def test_pool_fate_equals_pool_fates(self):
        ref = {r["pool"]: r for r in self.rows}
        pools = [r[0] for r in self.con.execute("SELECT pool FROM pools")]
        self.assertGreater(len(ref), 100)
        for p in pools:
            mine = K.pool_fate(self.con, p)
            if p in ref:
                self.assertEqual(mine, ref[p], p)
            else:
                self.assertIsNone(mine, p)
        self.assertIsNone(K.pool_fate(self.con, "nope"))

    def test_database_token_zero_cg_one_rpc(self):
        r0 = self._valid(lambda r: r["event"] is None and NOW - r["created_ts"] < 20 * 3600)
        acc = {r0["token"]: mint_acc(), r0["pool"]: POOL_ACC, PC.curve_address(r0["token"]): curve_acc(1)}
        net = Net(accounts=acc, cg_err=AssertionError("no CoinGecko call for a database token"))
        r = K.check(r0["token"], con=self.con, now=NOW, fetch=net)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (0, 1))
        self.assertEqual((len(net.cg()), len(net.rpc())), (0, 1))
        self.assertTrue(r["in_sample"])
        self.assertEqual(r["pool"], r0["pool"])
        self.assertFalse(r["fate"]["dead"])
        self.assertEqual(r["fate"]["peak_x"], r0["peak_x"])
        self.assertLessEqual(len(r["path"]), K.PATH_MAX)
        # cohort: S(target) / S(age) from the cached summary, shown only where the group is ripe
        data, state = LT.summary()
        self.assertEqual(state, "ok")
        g = data["launchpads"]["pump.fun"]
        ripe = [to for to in (24, K.WINDOW_H) if to > r["age_h"] and LT._ripe(g["cp"][str(to)].get("old"))
                and (g["cp"][str(to)].get("at_risk") or 0) >= LT.MIN_GROUP]
        self.assertEqual([c["to_h"] for c in r["cond"]], ripe)       # a line exactly for the ripe checkpoints
        self.assertTrue(r["cond"])
        for c in r["cond"]:
            want = K._s_at(g["curve"], c["to_h"]) / K._s_at(g["curve"], r["age_h"])
            self.assertAlmostEqual(c["share"], min(1.0, want), places=3)
            self.assertEqual(c["n"], g["cp"][str(c["to_h"])]["at_risk"])
            self.assertGreaterEqual(c["n"], LT.MIN_GROUP)
        rs = K.reasons(r, "en")
        self.assertLessEqual(len(rs), 3)
        self.assertIn("pump.fun graduations tracked since", rs[0])
        self.assertIn("n = ", rs[0])
        self.assertTrue(any(f"slot {SLOT:,}" in x for x in rs))
        hr = K.reasons(r, "hr")
        self.assertIn("praćena od", hr[0])
        for x in rs + hr + [K.headline(r, "en"), K.headline(r, "hr")]:
            for bad in ("probab", "predict", "vjerojatn", "predviđ", "weight", "threshold", "10 %", "$500", "500 $"):
                self.assertNotIn(bad, x.lower())

    def test_the_similar_group_line_says_what_its_number_counts(self):
        """14.12. (judge check): "15% were alive after a day, 2.4% after 7 days (n = 10,570 ...)" read as if both
        shares were counted on 10,570 tokens; that number is the size of the group, and each graduation is counted
        from when it was first seen (the tracker shows the number still followed at each age)."""
        res = {"state": "graduated", "mint": "M", "launchpad": "pump.fun", "sample": {"first_ts": 1742428800},
               "similar": {"n": 10570, "s24": 0.15, "s168": 0.024, "ripe24": True, "ripe168": True,
                           "bucket": "<$50k"}}
        en, hr = K.reasons(res, "en")[0], K.reasons(res, "hr")[0]
        self.assertIn("15% were alive after a day, 2.4% after 7 days (10,570 similar graduations, each counted "
                      "from when we first saw it; pump.fun graduations tracked since", en)
        self.assertIn("(sličnih bondanja: 10.570, svako brojeno od trenutka kad smo ga prvi put vidjeli; bondanja "
                      "s launchpada pump.fun praćena od", hr)
        for x in (en, hr):
            self.assertNotIn("n = 10", x)

    def test_first_buyers_only_from_database(self):
        sn = {p for (p,) in self.con.execute("SELECT pool FROM snipers WHERE n_trades > 0")}
        r0 = self._valid(lambda r: r["pool"] in sn)
        net = Net(accounts={r0["token"]: mint_acc()})
        r = K.check(r0["token"], con=self.con, now=NOW, fetch=net)
        self.assertIsNotNone(r["first_buyers"])
        top5 = self.con.execute("SELECT top5_buy_share FROM snipers WHERE pool=?", (r0["pool"],)).fetchone()[0]
        data, _ = LT.summary()
        self.assertEqual(r["first_buyers"]["pct"], LT.percentile(data["top5_q"], top5))
        self.assertTrue(any("5 largest buyers of the first 30 minutes" in x for x in K.reasons(r, "en")))

    def test_old_token_past_window(self):
        r0 = self._valid(lambda r: NOW - r["created_ts"] > 8 * 86400)
        net = Net(accounts={r0["token"]: mint_acc()})
        r = K.check(r0["token"], con=self.con, now=NOW, fetch=net)
        self.assertEqual(r["cond"], [])
        h = K.headline(r, "en")
        dead = bool(r["fate"]["dead"])   # review N11: a token that died inside the window is not called "past" it
        self.assertEqual("past the tracker's 7-day window" in h, not dead)
        self.assertTrue("counted as dead" in h or "still alive at 7 days" in h, h)
        self.assertNotIn("now ", h)   # the last measured price is the one at 7 days, never called "now"
        self.assertIn("at 7 days, peak", h)
        self.assertIn("nakon 7 dana, vrh", K.headline(r, "hr"))
        self.assertEqual("izvan je trackerova prozora od 7 dana" in K.headline(r, "hr"), not dead)

    def test_summary_computing_no_cohort(self):
        r0 = self._valid(lambda r: r["event"] is None)
        for st in ((None, "computing"), (None, "empty")):
            K.reset()
            with mock.patch.object(LT, "summary", return_value=st):
                r = K.check(r0["token"], con=self.con, now=NOW, fetch=Net(accounts={r0["token"]: mint_acc()}))
            self.assertEqual(r["state"], "graduated")
            self.assertEqual(r["cond"], [])
            self.assertIsNone(r["similar"])
            self.assertIsNone(r["first_buyers"])
        with mock.patch.object(LT, "summary", side_effect=RuntimeError("boom")):
            K.reset()
            r = K.check(r0["token"], con=self.con, now=NOW, fetch=Net(accounts={r0["token"]: mint_acc()}))
            self.assertEqual(r["state"], "graduated")

    def test_database_token_without_network(self):
        r0 = self._valid(lambda r: True)
        self.urlopen.side_effect = urllib.error.URLError("no network")
        r = K.check(r0["token"], con=self.con, now=NOW)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual(r["solana"], {"error": "unavailable"})
        self.assertEqual(r["calls"]["cg"], 0)

    def test_pool_entry(self):
        r0 = self._valid(lambda r: True)
        net = Net(accounts={r0["token"]: mint_acc()}, cg_err=AssertionError("no CoinGecko call"))
        r = K.check(pool=r0["pool"], con=self.con, now=NOW, fetch=net)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual(r["mint"], r0["token"])
        net = Net(cg_err=AssertionError("no call"), rpc_err=AssertionError("no call"))
        unknown = PC.b58encode(b"\x07" * 32)
        r = K.check(pool=unknown, con=self.con, now=NOW, fetch=net)
        self.assertEqual(r["state"], "not_indexed")
        self.assertEqual(net.reqs, [])
        self.assertIsNone(r["mint"])

    def test_bot_gets_database_answer(self):
        r0 = self._valid(lambda r: True)
        net = Net()
        r = K.check(r0["token"], con=self.con, now=NOW, fetch=net, ua="Googlebot")
        self.assertEqual(net.reqs, [])
        self.assertEqual(r["state"], "graduated")
        self.assertEqual(r["limited"], "bot")

    def test_cap_answer_from_database_says_paused(self):
        r0 = self._valid(lambda r: True)
        with mock.patch.object(K, "DAY_CAP", 0):
            r = K.check(r0["token"], con=self.con, now=NOW, fetch=Net())
        self.assertEqual(r["state"], "graduated")
        self.assertTrue(any("paused for today" in x for x in K.reasons(r, "en")))


# ---------- text and the command line -----------------------------------------------------------------------------

class Text(Base):
    def test_en_hr_same_keys(self):
        self.assertEqual(set(K.T["en"]), set(K.T["hr"]))
        for k in K.T["en"]:
            import string
            f = lambda s: sorted(x[1] for x in string.Formatter().parse(s) if x[1])  # noqa: E731
            self.assertEqual(f(K.T["en"][k]), f(K.T["hr"][k]), k)

    def test_every_state_has_a_headline(self):
        for st in K.STATES:
            r = K._blank(NOW)
            r["state"] = st
            for lang in ("en", "hr"):
                h = K.headline(r, lang)
                self.assertTrue(h and "{" not in h and "—" not in h, (st, lang, h))
                self.assertLessEqual(len(K.reasons(r, lang)), 3)

    def test_cli_prints_credit_and_never_the_key(self):
        net = Net(accounts={MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)})
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"LONGTAIL_OWN_FROM": "never", "LONGTAIL_CG_KEY": "secret-test"}), \
                mock.patch.object(K, "_urlopen", net), mock.patch.object(time, "time", return_value=CREATED + 840), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = K.main([MINT])
            rc2 = K.main([MINT, "--json", "--lang", "hr"])
        self.assertEqual((rc, rc2), (0, 0))
        text = out.getvalue() + err.getvalue()
        self.assertIn(K.CREDIT, text)
        self.assertIn("Data by CoinGecko API (https://www.coingecko.com/en/api/)", text)
        self.assertIn("Graduated from pump.fun", text)
        self.assertIn("calls: CoinGecko 2, Solana RPC 1", text)
        self.assertNotIn("secret-test", text)
        self.assertEqual(len(net.cg()), 2)   # the key was used for the calls, just never printed

    def test_cli_network_failure_exit_2(self):
        self.urlopen.side_effect = urllib.error.URLError("no network")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = K.main([MINT])
            rc_bad = K.main(["not-an-address"])
        self.assertEqual(rc, 2)
        self.assertEqual(rc_bad, 0)
        self.assertIn("Could not read live data", err.getvalue())
        self.assertIn("asked to slow down", err.getvalue())     # 15.12.: the usual keyless cause is named
        self.assertIn("Wait a minute and run the same command again.", err.getvalue())


# ---------- the test folders and the tracker's background refresh ----------------------------------------------

class Folders(unittest.TestCase):
    def test_the_wait_ends_only_after_the_trackers_refresh(self):
        # 9.12.: with a slower summary the removal of a test folder met the refresh's write ("Directory not empty")
        done = []
        gate = threading.Event()

        def refresh():
            gate.wait(5)
            time.sleep(0.2)
            done.append(1)

        t = threading.Thread(target=refresh, daemon=True, name="longtail-ui")
        t.start()
        gate.set()
        wait_for_tracker()
        self.assertEqual(done, [1])
        self.assertFalse(t.is_alive())

    def test_the_wait_is_bounded_and_ignores_other_threads(self):
        stop = threading.Event()
        other = threading.Thread(target=stop.wait, args=(5,), daemon=True, name="something-else")
        stuck = threading.Thread(target=stop.wait, args=(5,), daemon=True, name="longtail-ui")
        other.start()
        stuck.start()
        try:
            t0 = time.time()
            wait_for_tracker(timeout=0.2)
            self.assertLess(time.time() - t0, 2.0)
            self.assertTrue(other.is_alive())
        finally:
            stop.set()
            stuck.join(5)
            other.join(5)

    def test_the_tracker_names_its_refresh_thread_as_the_wait_expects(self):
        with open(LT.__file__, encoding="utf-8") as f:
            self.assertIn('name="longtail-ui"', f.read())


if __name__ == "__main__":
    unittest.main()
