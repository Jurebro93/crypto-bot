"""The page "Check a graduated token" (ui/ltcheck.py, EN /graduation-survival/check, HR /hr/provjera-bondanja), offline.

The core (longtail/check.py) runs for real against the fake opener of tests/test_ltcheck_offline.py; urllib.request.
urlopen itself is patched to fail. Covered: EN and HR render for every state with data-state; invalid and not_token
never echo the input; a hostile token name is escaped; no authority or wallet string from the fixtures; the CoinGecko
credit link; noindex,nofollow meta; a bot gets a page without outside calls; the empty form and the example link make
no outside call; ?pool= is resolved from the database; the POST body is capped; EN = HR keys.
The server hook test (after the integrator's run_ui.py patch; skipped while ltcheck is not wired): GET and POST on both
paths answer 200 with noindex, nofollow and no-store, the tracker routes answer as before, the paths are not in
sitemap.xml or robots.txt, and public.route is never called for them. The same for the judge's local server
(longtail/serve.py, skipped until its hook is in). The page has no canonical link (brief item 4)."""
import copy
import http.client
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from tests import test_ltcheck_offline as TT  # noqa: E402
from tests.test_ltcheck_offline import (AUTH, CREATED, GRAD_POOL, MINT, NOW, PAIRS, POOL_ACC, SLOT, WALLET,  # noqa: E402
                                        WALLET_ACC, Net, _fix, curve_acc, mint_acc)
from ui import longtailpub as LT  # noqa: E402
from ui.html import esc  # noqa: E402
from ui import ltcheck as P  # noqa: E402

EN, HR = P.PATHS["en"], P.PATHS["hr"]
UA = "Mozilla/5.0 (X11; Linux x86_64)"


def state_of(html):
    m = re.search(r'<section class=ltc-res data-state="([a-z_]+)">', html)
    return m.group(1) if m else None


class Page(TT.Base):
    def post(self, token, lang="en", net=None, now=CREATED + 14 * 60, ua=UA, client="10.1.1.1"):
        code, body = P.handle("POST", P.PATHS[lang], {}, {"token": token}, client, ua, lang, now=now, fetch=net)
        self.assertEqual(code, 200)
        html = body.decode("utf-8")
        self.assertIn('<meta name=robots content="noindex,nofollow">', html)
        self.assertNotIn('content="noindex,follow"', html)
        self.assertNotIn("rel=canonical", html)   # brief item 4: canonical not added
        self.assertIn(f'href="{P.CG_API}"', html)
        self.assertIn("Powered by CoinGecko API", html)
        self.assertIn(">" + P.T[lang]["btn"] + "<", html)
        return html

    def both(self, token, net_fn, expect, **kw):
        out = {}
        for lang in ("en", "hr"):
            K.reset()
            html = self.post(token, lang, net_fn(), **kw)
            self.assertEqual(state_of(html), expect, lang)
            out[lang] = html
        return out

    def test_graduated(self):
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        out = self.both(MINT, lambda: Net(accounts=acc), "graduated")
        en, hr = out["en"], out["hr"]
        self.assertIn("Graduated from pump.fun 14 min ago", en)
        self.assertIn("prije 14 min", hr)
        self.assertIn(f"https://solscan.io/token/{MINT}", en)
        self.assertIn(f"https://solscan.io/account/{GRAD_POOL}", en)
        self.assertIn(f"https://www.geckoterminal.com/solana/pools/{GRAD_POOL}", en)
        self.assertEqual(en.count('rel="nofollow noopener"'), 4)   # three links and the credit
        self.assertIn(f"{EN}?token={MINT}", en)          # the copyable link, query only
        self.assertIn(f"{HR}?token={MINT}", hr)
        self.assertIn(f"slot {SLOT:,}", en)
        self.assertIn("FDV at graduation", en)
        self.assertIn("$60.0k", en)                       # p0 6e-5 x 1e9 supply
        self.assertIn("$50.0k", en)                       # now 5e-5
        self.assertIn("FDV pri bondanju", hr)
        self.assertIn("$60,0k", hr)                       # HR: decimal comma in the whole result block
        self.assertIn("$50,0k", hr)
        self.assertNotIn("$60.0k", hr)
        self.assertIn("Liquidity (CoinGecko)", en)
        self.assertIn("Checked at", en)
        self.assertRegex(hr, r"Provjereno \d{1,2}\. \d{1,2}\. \d{4}\. u \d\d:\d\d UTC")
        self.assertNotIn("Provjereno u ", hr)
        self.assertNotIn('value="' + MINT, en)           # the form field is empty again

    def test_core_keeps_fdv_at_graduation(self):
        r = K.check(MINT, now=CREATED + 600, fetch=Net(accounts={MINT: mint_acc()}))
        self.assertAlmostEqual(r["fdv0"], 6e-5 * 1e9, places=0)
        self.assertNotIn("_fdv0", r)
        K.reset()
        self.assertIsNone(K.check("nope")["fdv0"])

    def test_on_curve_not_indexed_not_launchpad(self):
        pools = _fix("token_pools.json")
        pools["data"] = [p for p in pools["data"] if p["relationships"]["dex"]["data"]["id"] == "pump-fun"]
        out = self.both(MINT, lambda: Net(pools=pools, accounts={MINT: mint_acc(), PAIRS[MINT]: curve_acc(0)}),
                        "on_curve")
        self.assertIn("bonding curve", out["en"])
        self.assertIn("bonding krivulji", out["hr"])
        out = self.both(MINT, lambda: Net(pools={"data": []}, accounts={MINT: mint_acc()}), "not_indexed")
        self.assertIn("Try again in a minute", out["en"])
        self.assertIn("Pokušaj ponovno za minutu", out["hr"])
        orca = copy.deepcopy(_fix("token_pools.json"))
        for p in orca["data"]:
            p["relationships"]["dex"]["data"]["id"] = "orca"
        out = self.both(MINT, lambda: Net(pools=orca, accounts={MINT: mint_acc()}), "not_launchpad")
        self.assertIn("letsbonk", out["en"])
        self.assertIn(f"https://solscan.io/token/{MINT}", out["en"])
        self.assertNotIn("geckoterminal.com/solana/pools", out["en"])

    def test_invalid_never_echoed(self):
        for bad in ("<script>alert('ECHO-ME')</script>", "ECHO-ME-plain-text", "0xECHOME", "z" * 44):
            out = self.both(bad, lambda: Net(), "invalid")
            for html in out.values():
                self.assertNotIn("ECHO-ME", html)
                self.assertNotIn("ECHOME", html)
                self.assertNotIn("z" * 44, html)
                self.assertNotIn("<script>alert", html)
        self.assertIn("That is not a Solana token address.", out["en"])
        self.assertIn("To nije adresa Solana tokena.", out["hr"])

    def test_long_body_is_invalid_without_a_call(self):
        net = Net()
        html = self.post(MINT + " " * 300, net=net)
        self.assertEqual(state_of(html), "invalid")
        self.assertEqual(net.reqs, [])
        self.assertNotIn(MINT, html)

    def test_wallet_is_not_token_and_never_shown(self):
        out = self.both(WALLET, lambda: Net(pools={"data": []}, accounts={WALLET: WALLET_ACC}), "not_token")
        for html in out.values():
            self.assertNotIn(WALLET, html)
            self.assertNotIn("solscan.io", html)
        # every pasted address is read once at CoinGecko and on Solana before it is known to be a wallet, so the page
        # never claims that wallets are "not looked up"; it says a wallet gets no answer
        self.assertIn(esc(K.T["en"]["not_token"]), out["en"])
        self.assertIn(esc(K.T["hr"]["not_token"]), out["hr"])
        for html in out.values():
            self.assertNotIn("not looked up", html)
            self.assertNotIn("se ne provjeravaju", html)
        # by GET (a hand-made ?token=<wallet>): the same answer, nothing echoed
        K.reset()
        code, body = P.handle("GET", EN, {"token": WALLET}, None, "10.1.1.2", UA, "en", now=CREATED,
                              fetch=Net(pools={"data": []}, accounts={WALLET: WALLET_ACC}))
        self.assertEqual(state_of(body.decode()), "not_token")
        self.assertNotIn(WALLET, body.decode())

    def test_no_authority_in_page(self):
        acc = {MINT: mint_acc(mint_auth=AUTH, freeze_auth=AUTH, exts=["permanentDelegate"]), GRAD_POOL: POOL_ACC,
               PAIRS[MINT]: curve_acc(1)}
        out = self.both(MINT, lambda: Net(accounts=acc), "graduated")
        for html in out.values():
            self.assertNotIn(AUTH, html)
        self.assertIn("mint authority still set", out["en"])
        self.assertIn("permanentDelegate", out["en"])

    def test_hostile_name_escaped(self):
        pools = copy.deepcopy(_fix("token_pools.json"))
        for p in pools["data"]:
            p["attributes"]["name"] = "<img src=x onerror=alert(1)> / SOL"
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(0)}
        pools["data"] = [p for p in pools["data"] if p["relationships"]["dex"]["data"]["id"] == "pump-fun"]
        res = K.check(MINT, now=CREATED, fetch=Net(pools=pools, accounts=acc))
        self.assertIn("<img", res["name"])
        res["state"] = "graduated"   # render the name wherever the page could show it
        for lang in ("en", "hr"):
            html = P._result(res, lang, P.PATHS[lang])
            self.assertNotIn("<img src=x", html)

    def test_unavailable_and_busy(self):
        out = self.both(MINT, lambda: Net(cg_err=OSError("down"), rpc_err=OSError("down")), "unavailable")
        self.assertIn("Live data is unavailable right now", out["en"])
        self.assertNotIn(MINT, out["en"])
        self.assertTrue(K._sem.acquire(blocking=False))
        self.assertTrue(K._sem.acquire(blocking=False))
        try:
            out = self.both(MINT, lambda: Net(accounts={MINT: mint_acc()}), "busy")
        finally:
            K._sem.release()
            K._sem.release()
        self.assertIn("Busy right now", out["en"])
        self.assertIn("zauzeto", out["hr"])

    def test_core_failure_is_a_calm_page(self):
        with mock.patch.object(K, "check", side_effect=RuntimeError("boom ECHO")):
            code, body = P.handle("POST", EN, {}, {"token": MINT}, "1.1.1.1", UA, "en")
        html = body.decode()
        self.assertEqual((code, state_of(html)), (200, "unavailable"))
        self.assertNotIn("ECHO", html)
        self.assertNotIn(MINT, html)

    def test_bot_never_calls_out(self):
        net = Net(cg_err=AssertionError("no call for a bot"), rpc_err=AssertionError("no call for a bot"))
        for ua in ("Googlebot/2.1", "facebookexternalhit preview", "AhrefsBot", "python fetch",
                   # the real link-preview agents that fetch a shared ?token= link
                   "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)", "WhatsApp/2.23.20.0 A"):
            for method, qs, form in (("GET", {"token": MINT}, None), ("POST", {}, {"token": MINT}),
                                     ("GET", {"pool": GRAD_POOL}, None), ("GET", {}, None)):
                K.reset()
                code, body = P.handle(method, EN, qs, form, "1.2.3.4", ua, "en", fetch=net)
                self.assertEqual(code, 200)
        self.assertEqual(net.reqs, [])
        self.urlopen.assert_not_called()

    def test_empty_form_and_unknown_pool_make_no_call(self):
        net = Net(cg_err=AssertionError("no call"), rpc_err=AssertionError("no call"))
        for lang in ("en", "hr"):
            code, body = P.handle("GET", P.PATHS[lang], {}, None, "1.2.3.4", UA, lang, fetch=net)
            html = body.decode()
            self.assertEqual(code, 200)
            self.assertIsNone(state_of(html))
            self.assertIn(f'method=post action="{P.PATHS[lang]}"', html)
            self.assertIn("name=token", html)
            self.assertIn("font-size:16px", html)
            self.assertIn(LT.PUB[lang], html)   # back to the tracker
            self.assertIn('<meta name=robots content="noindex,nofollow">', html)
            self.assertNotIn("rel=canonical", html)
            self.assertIn(f'href="{P.CG_API}"', html)
            # ?pool= unknown to the database (there is none here): not_indexed, no outside call, and the page says
            # so instead of claiming CoinGecko has no pool or that the Solana read failed (neither was asked)
            code, body = P.handle("GET", P.PATHS[lang], {"pool": GRAD_POOL}, None, "1.2.3.4", UA, lang, fetch=net)
            html = body.decode()
            self.assertEqual(state_of(html), "not_indexed")
            self.assertIn(esc(P.T[lang]["pool_unknown"]), html)
            for k in ("not_indexed", "not_indexed_grad", "sol_na"):
                self.assertNotIn(esc(K.T[lang][k]), html)
            self.assertNotIn(GRAD_POOL, html)
        self.assertEqual(net.reqs, [])
        self.urlopen.assert_not_called()

    def test_text_keys_equal(self):
        self.assertEqual(set(P.T["en"]), set(P.T["hr"]))
        from ui import public
        for lang in ("en", "hr"):   # the meta description is shown whole in both languages, never cut with "…"
            self.assertEqual(public.seo_desc(P.T[lang]["desc"]), P.T[lang]["desc"], lang)
        for v in P.T["en"].values():
            self.assertNotIn("—", v)
        for v in P.T["hr"].values():
            self.assertNotIn("—", v)

    def test_is_path(self):
        self.assertTrue(P.is_path(EN) and P.is_path(HR))
        for p in ("/graduation-survival", "/graduation-survival/check/x", "/hr/prezivljavanje-nakon-bondanja"):
            self.assertFalse(P.is_path(p))


class PageDb(TT.Base):
    # the core tests' synthetic database, without inheriting (and so running again) their test methods
    setUpClass = classmethod(TT.WithDb.setUpClass.__func__)
    tearDownClass = classmethod(TT.WithDb.tearDownClass.__func__)
    _real_addresses = staticmethod(TT.WithDb._real_addresses)
    def setUp(self):
        super().setUp()
        os.environ["LONGTAIL_DB"] = self.path
        self.con = LT._ro(self.path)
        self.rows = LT.pool_fates(self.con)

    def tearDown(self):
        self.con.close()
        super().tearDown()

    _valid = TT.WithDb._valid

    def test_database_token_by_pool_link_and_example(self):
        r0 = self._valid(lambda r: r["event"] is None and NOW - r["created_ts"] < 20 * 3600)
        acc = {r0["token"]: mint_acc(), r0["pool"]: POOL_ACC, PAIRS.get(r0["token"], "x"): None}
        from longtail import pumpcurve as PC
        acc[PC.curve_address(r0["token"])] = curve_acc(1)
        net = Net(accounts=acc, cg_err=AssertionError("no CoinGecko call for a database token"))
        for lang in ("en", "hr"):
            K.reset()
            code, body = P.handle("GET", P.PATHS[lang], {"pool": r0["pool"]}, None, "1.2.3.4", UA, lang,
                                  con=self.con, now=NOW, fetch=net)
            html = body.decode()
            self.assertEqual(state_of(html), "graduated")
            self.assertIn(f"https://solscan.io/token/{r0['token']}", html)
            self.assertIn(f"?token={r0['token']}", html)
            # the cohort's n is the count still followed at the target age, and the sentence says so
            self.assertIn("still followed at " if lang == "en" else "još praćenih u dobi od ", html)
            self.assertNotRegex(html, r"\(n = [\d.,]+\)")
        self.assertEqual(len(net.cg()), 0)
        # the empty form's example link: the latest graduation's pool from summary(), no outside call
        d, state = LT.summary()
        self.assertEqual(state, "ok")
        latest = d["latest"][0]["pool"]
        code, body = P.handle("GET", EN, {}, None, "1.2.3.4", UA, "en", fetch=net)
        self.assertIn(f'href="{EN}?pool={latest}"', body.decode())
        self.assertEqual(len(net.cg()), 0)

    def test_hostile_database_name_escaped(self):
        row = next((r for r in self.rows if "<script>" in (r["name"] or "") and K._valid(r["token"])), None)
        if row is None:
            self.skipTest("no hostile row with a valid address")
        net = Net(accounts={row["token"]: mint_acc()})
        res = K.check(row["token"], con=self.con, now=NOW, fetch=net)
        html = P._result(res, "en", EN)
        self.assertNotIn("<script>", html)

    def test_cap_page_says_paused_and_shows_what_is_known(self):
        r0 = self._valid(lambda r: True)
        with mock.patch.object(K, "DAY_CAP", 0):
            code, body = P.handle("POST", EN, {}, {"token": r0["token"]}, "1.2.3.4", UA, "en", con=self.con,
                                  now=NOW, fetch=Net())
        html = body.decode()
        self.assertEqual(state_of(html), "graduated")
        self.assertIn("paused for today", html)
        self.assertIn(P.T["en"]["still"], html)


# ---------- the server hook (after the integrator's run_ui.py patch) ------------------------------------------------

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _wired(rel="run_ui.py"):
    """True once the integrator's hook is in that file (read as text: nothing is imported at collection time)."""
    try:
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            return "ltcheck" in f.read()
    except OSError:
        return False


@unittest.skipUnless(_wired(), "ui/ltcheck is not wired into run_ui.py yet (integrator hook)")
class Hook(TT.Base):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("DB_DIR", tempfile.mkdtemp())
        import run_ui
        cls.run_ui = run_ui
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=30)
        headers = {"User-Agent": UA}
        if body is not None:
            body = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, data.decode("utf-8", "replace")

    def test_paths_answer_noindex_nofollow_no_store(self):
        from ui import public
        seen = []
        real = public.route

        def spy(path, *a, **k):
            seen.append(path)
            return real(path, *a, **k)
        with mock.patch.object(public, "route", side_effect=spy):
            for path in (EN, HR):
                self.assertTrue(self.run_ui.PUBLIC_PATH.match(path), path)
                for method, p, body in (("GET", path, None), ("GET", path + "?token=nope", None),
                                        ("POST", path, {"token": "nope"})):
                    st, h, html = self.req(method, p, body)
                    self.assertEqual(st, 200, (method, p))
                    self.assertEqual(h.get("x-robots-tag"), "noindex, nofollow", (method, p))
                    self.assertEqual(h.get("cache-control"), "no-store", (method, p))
                    self.assertIn("ltc-f", html)
            self.assertFalse([p for p in seen if P.is_path(p)], seen)

    def test_tracker_routes_unchanged(self):
        for path in (LT.PUB["en"], LT.PUB["hr"], LT.API["en"]):
            st, h, _ = self.req("GET", path)
            self.assertEqual(st, 200, path)
            self.assertEqual(h.get("x-robots-tag"), "noindex, follow", path)

    def test_not_in_sitemap_or_robots(self):
        _, _, sm = self.req("GET", "/sitemap.xml")
        _, _, rb = self.req("GET", "/robots.txt")
        for path in (EN, HR):
            self.assertNotIn(path, sm)
            self.assertNotIn(path, rb)


@unittest.skipUnless(_wired(os.path.join("longtail", "serve.py")),
                     "ui/ltcheck is not wired into longtail/serve.py yet (integrator hook, HK-BEZKLJUCA's file)")
class ServeHook(TT.Base):
    """The judge's local server (longtail/serve.py) answers the check page like run_ui: 200, noindex, nofollow,
    no-store; the tracker pages keep their own header."""

    @classmethod
    def setUpClass(cls):
        from longtail import serve
        cls.srv = serve.make_server(port=0)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    req = Hook.req

    def test_paths_answer_noindex_nofollow_no_store(self):
        for path in (EN, HR):
            for method, p, body in (("GET", path, None), ("GET", path + "?token=nope", None),
                                    ("POST", path, {"token": "nope"}), ("POST", path + "/", {"token": "nope"})):
                st, h, html = self.req(method, p, body)
                self.assertEqual(st, 200, (method, p))
                self.assertEqual(h.get("x-robots-tag"), "noindex, nofollow", (method, p))
                self.assertEqual(h.get("cache-control"), "no-store", (method, p))
                self.assertIn("ltc-f", html)
                if p.endswith("?token=nope") or body:
                    self.assertEqual(state_of(html), "invalid")
        st, h, _ = self.req("POST", "/graduation-survival", {"token": "nope"})
        self.assertEqual(st, 404)
        self.urlopen.assert_not_called()

    def test_tracker_pages_keep_their_header(self):
        st, h, _ = self.req("GET", LT.PUB["en"])
        self.assertEqual(h.get("x-robots-tag"), "noindex, follow")


if __name__ == "__main__":
    unittest.main()
