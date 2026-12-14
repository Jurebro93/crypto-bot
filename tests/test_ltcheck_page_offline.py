"""The page "Check a graduated token" (ui/ltcheck.py, EN /graduation-survival/check, HR /hr/provjera-bondanja), offline.

The core (longtail/check.py) runs for real against the fake opener of tests/test_ltcheck_offline.py; urllib.request.
urlopen itself is patched to fail. Covered: EN and HR render for every state with data-state; invalid and not_token
never echo the input; a hostile token name is escaped; no authority or wallet string from the fixtures; the CoinGecko
credit link; noindex,nofollow meta; a bot gets a page without outside calls; the empty form and the example link make
no outside call; ?pool= is resolved from the database; the POST body is capped; EN = HR keys.
HK-PLUS-GRAF (class Spark, PageDb.test_chart_caption_names_the_source): the small chart of the token's path under the
headline (no chart below 2 points, a clean SVG that parses as XML, inside its viewBox with a 50x spike, log scale for a
pump, the death marker, axis ages only where reached, no other number, EN and HR captions naming the data's source).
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
import xml.etree.ElementTree as ET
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
        self.assertIn("Data by CoinGecko API", html)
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

    def test_a_silent_node_shows_the_last_read_with_its_time_and_an_honest_count(self):
        # 14.12. (judge check, second round): 8 of 32 loads showed "Solana read unavailable right now". The read of
        # an earlier check of the same token (at most 10 minutes old) is shown with its time, never as "now"
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        t0 = CREATED + 600                                              # 10:05:38 UTC
        first = self.post(MINT, net=Net(accounts=acc), now=t0)
        self.assertIn(f"Read from Solana now (slot {SLOT:,}): ", first)
        self.assertIn("<p class=ltc-cl>This answer took 2 CoinGecko calls and 1 Solana read.</p>", first)
        silent = Net(accounts=acc, rpc_err=TimeoutError())
        html = self.post(MINT, net=silent, now=t0 + 240)
        self.assertEqual((len(silent.cg()), len(silent.rpc())), (0, 2))
        self.assertEqual(state_of(html), "graduated")
        self.assertIn(f"<li>Read from Solana at 10:05:38 UTC (slot {SLOT:,}), 4 min ago: ", html)
        self.assertIn(" The Solana node did not answer just now.</li>", html)
        self.assertIn("<p class=ltc-cl>This answer took 2 Solana reads that got no answer.</p>", html)
        self.assertNotIn("Read from Solana now", html)
        self.assertNotIn("unavailable right now", html)
        K._st["brk"]["rpc"].update(fails=0, until=0.0)
        hr = self.post(MINT, "hr", net=Net(accounts=acc, rpc_err=TimeoutError()), now=t0 + 250)
        self.assertIn("<li>Pročitano sa Solane u 10:05:38 UTC (slot ", hr)
        self.assertIn("), prije 4 min: ", hr)
        self.assertIn(" Solana čvor upravo sada nije odgovorio.</li>", hr)
        self.assertIn("<p class=ltc-cl>Za ovaj odgovor: 2 čitanja sa Solane bez odgovora.</p>", hr)
        self.assertNotIn("upravo sada (slot", hr)
        K._st["brk"]["rpc"].update(fails=0, until=0.0)
        late = self.post(MINT, net=Net(accounts=acc, rpc_err=TimeoutError()), now=t0 + K.LAST_READ_S + 1)
        self.assertIn("<li>Solana read unavailable right now.</li>", late)     # older than 10 minutes: as before
        self.assertNotIn("Read from Solana at", late)
        self.assertIn("2 Solana reads that got no answer", late)
        for html in (first, html, hr, late):
            self.assertNotIn("\u2014", html)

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

    def test_the_calls_line_is_the_count_of_this_request(self):
        # HK5 (9.12.): a database token asks CoinGecko nothing and Solana once; the same check a minute later is
        # answered from what is stored (no outside call). The line says so; it adds no call of its own.
        r0 = self._valid(lambda r: r["event"] is None and NOW - r["created_ts"] < 20 * 3600)
        acc = {r0["token"]: mint_acc(), r0["pool"]: POOL_ACC, PAIRS.get(r0["token"], "x"): None}
        from longtail import pumpcurve as PC
        acc[PC.curve_address(r0["token"])] = curve_acc(1)
        net = Net(accounts=acc, cg_err=AssertionError("no CoinGecko call for a database token"))
        K.reset()
        html = P.handle("GET", EN, {"token": r0["token"]}, None, "1.2.3.4", UA, "en", con=self.con, now=NOW,
                        fetch=net)[1].decode()
        self.assertEqual(state_of(html), "graduated")
        self.assertEqual((len(net.cg()), len(net.rpc())), (0, 1))
        self.assertIn("<p class=ltc-cl>This answer took 1 Solana read.</p>", html)
        html = P.handle("GET", HR, {"token": r0["token"]}, None, "1.2.3.4", UA, "hr", con=self.con, now=NOW + 30,
                        fetch=net)[1].decode()
        self.assertEqual((len(net.cg()), len(net.rpc())), (0, 1))     # nothing new went out
        self.assertIn("<p class=ltc-cl>Odgovoreno iz naše baze, bez vanjskog poziva.</p>", html)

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

    def test_chart_caption_names_the_source(self):
        # Database tokens: a pool younger than the window has only the tracker's re-reads (obs), an older one its
        # hourly candles (collect.finalize). HK-PLUS-GRAF: the chart's caption names the one it was drawn from (the
        # brief's "hourly candles" holds only for the second); still 0 CoinGecko calls.
        young = self._valid(lambda r: NOW - r["created_ts"] < 100 * 3600 and NOW - r["created_ts"] > 8 * 3600)
        old = self._valid(lambda r: NOW - r["created_ts"] > 8 * 86400)
        for row, src, key in ((young, "reads", "sp_cap_reads"), (old, "candles", "sp_cap")):
            net = Net(accounts={row["token"]: mint_acc()}, cg_err=AssertionError("no CoinGecko call"))
            K.reset()
            res = K.check(row["token"], con=self.con, now=NOW, fetch=net)
            self.assertEqual((res["state"], res["path_src"]), ("graduated", src))
            self.assertGreaterEqual(len(res["path"]), 2)
            for lang in ("en", "hr"):
                K.reset()
                code, body = P.handle("GET", P.PATHS[lang], {"token": row["token"]}, None, "1.2.3.4", UA, lang,
                                      con=self.con, now=NOW, fetch=Net(accounts={row["token"]: mint_acc()},
                                                                       cg_err=AssertionError("no CoinGecko call")))
                html = body.decode()
                self.assertIn(f"<figcaption>{esc(P.T[lang][key])}</figcaption>", html)
            self.assertEqual(len(net.cg()), 0)
        self.assertEqual(P.T["en"]["sp_cap_reads"], "Price since graduation, the tracker's price reads, CoinGecko")
        # a result without a path has no source either
        K.reset()
        self.assertIsNone(K.check("nope")["path_src"])


# ---------- HK-PLUS-GRAF: the small chart of the token's path -------------------------------------------------------

ALLOWED_TEXT = {"0 h", "24 h", "7 d", "1x"}


def svg_tree(svg):
    """The chart parses as XML: every attribute quoted, every element closed (an unquoted value before "/>" keeps an
    element open in an HTML page and swallows the axis labels after it)."""
    return ET.fromstring(svg)


def coords(root):
    """Every drawn coordinate as (x, y), the circle's outer edge included."""
    out = []
    for el in root.iter():
        a = el.attrib
        for kx, ky in (("x", "y"), ("x1", "y1"), ("x2", "y2"), ("cx", "cy")):
            if kx in a and ky in a:
                out.append((float(a[kx]), float(a[ky])))
        if "points" in a:
            out += [tuple(map(float, p.split(","))) for p in a["points"].split()]
        if el.tag == "circle":
            r = float(a["r"]) + float(a.get("stroke-width", 0)) / 2
            cx, cy = float(a["cx"]), float(a["cy"])
            out += [(cx - r, cy - r), (cx + r, cy + r)]
    return out


def poly(root):
    return [tuple(map(float, p.split(","))) for p in root.find("polyline").attrib["points"].split()]


def texts(root):
    return [t.text for t in root.findall("text")]


class Spark(TT.Base):
    def setUp(self):
        super().setUp()
        self.W, self.H = P.SP_W, P.SP_H

    def path(self, mults, step=1.0, a0=0.07):
        return [(round(a0 + i * step, 3), m) for i, m in enumerate(mults)]

    def assertInside(self, svg):
        root = svg_tree(svg)
        pts = coords(root)
        self.assertTrue(pts)
        for x, y in pts:
            self.assertTrue(0 <= x <= self.W and 0 <= y <= self.H, (x, y))
        for t in root.findall("text"):   # anchor plus a generous text width stays in the box
            x, w = float(t.attrib["x"]), P.SP_CHAR * len(t.text)
            lo, hi = {"start": (x, x + w), "end": (x - w, x), "middle": (x - w / 2, x + w / 2)}[t.attrib["text-anchor"]]
            self.assertTrue(0 <= lo and hi <= self.W, (t.text, lo, hi))
        return root

    def test_fewer_than_two_points_no_chart(self):
        for path in ([], None, [(0.07, 1.2)], [("a", "b")], [(0.5, float("nan")), (1.5, 1.1)], [(None, 1), (1, None)],
                     [(0.0, 1.0), (0.0, 2.0)], [(-1, 1.0), (-2, 1.5)], [(0.5, 1.1), (1.5, float("inf"))]):
            for lang in ("en", "hr"):
                self.assertEqual(P.spark_svg(path, None, lang), "", path)
        res = {"state": "graduated", "path": [(0.07, 0.9)], "fate": {"dead": False, "dead_after_h": None}}
        self.assertEqual(P._spark(res, "en"), "")
        self.assertNotIn("ltc-sp", P._result(dict(res, mint=None, checked_ts=None), "en", EN))

    def test_markup_is_one_clean_svg(self):
        svg = P.spark_svg(self.path([1, 1.3, 0.8, 1.6, 1.2]), None, "en")
        root = svg_tree(svg)
        self.assertEqual(root.tag, "svg")
        self.assertEqual(root.attrib["role"], "img")
        self.assertEqual(root.attrib["viewBox"], f"0 0 {self.W} {self.H}")
        self.assertNotIn("width", root.attrib)    # the page's CSS sizes it: width 100 %, height from the viewBox
        self.assertNotIn("height", root.attrib)
        self.assertEqual(root[0].tag, "title")    # the screen reader's text comes first
        self.assertEqual(root[0].text, P.T["en"]["sp_title"])
        # every element is a direct child of the svg (nothing swallowed by an element left open)
        self.assertEqual({el.tag for el in root}, {"title", "line", "text", "polyline", "circle"})
        self.assertEqual(sorted(texts(root)), sorted(["1x", "0 h"]))
        low = svg.lower()
        for bad in ("<script", "javascript:", "href", "<foreignobject", "<image", "<style", "<rect"):
            self.assertNotIn(bad, low)
        self.assertNotRegex(low, r"\son[a-z]+=")
        self.assertEqual(len(root.findall("circle")), 1)   # one dot: the peak
        self.assertEqual(len(root.findall("polyline")), 1)

    def test_50x_spike_stays_inside_the_viewbox(self):
        for mults in ([1.1, 1.4, 50, 3, 1.2, 0.9, 0.6], [1.2, 50, 0.0, 0.0, 1e-9], [50] * 3 + [0.5] * 200,
                      [1e6, 1e-6, 1e6, 0]):
            for dead in (None, 0.0, 3.2, 10_000):
                for lang in ("en", "hr"):
                    self.assertInside(P.spark_svg(self.path(mults), dead, lang))
        # ages past the 7-day window, a death age past the line's end, a negative death age
        long = self.path([1 + (i % 7) / 3 for i in range(200)])
        for dead in (169.4, 500.0, -3.0):
            root = self.assertInside(P.spark_svg(long, dead, "en"))
            d = [el for el in root.findall("line") if el.attrib.get("class") == "d"][0]
            self.assertTrue(P.SP_L <= float(d.attrib["x1"]) <= self.W - P.SP_R)

    def test_a_pump_does_not_flatten_the_rest(self):
        # a 20x hour among prices between 0.8x and 1.6x: the y axis is logarithmic, so the rest keeps its shape
        rest = [1.0, 1.3, 0.8, 1.6, 1.1, 0.9, 1.4]
        root = svg_tree(P.spark_svg(self.path(rest[:3] + [20.0] + rest[3:]), None, "en"))
        ys = [y for x, y in poly(root)]
        spike = min(ys)
        others = [y for y in ys if y != spike]
        plot_h = self.H - P.SP_TOP - P.SP_BOT
        self.assertGreater(max(others) - min(others), plot_h * 0.18)   # linear would leave about 3 % of the height
        # without the pump the scale is linear from zero: 1x sits at 1/1.6 of the height
        root = svg_tree(P.spark_svg(self.path(rest), None, "en"))
        r = [el for el in root.findall("line") if el.attrib.get("class") == "r"][0]
        y1 = self.H - P.SP_BOT
        self.assertAlmostEqual(float(r.attrib["y1"]), y1 - plot_h / 1.6, delta=0.11)

    def test_dead_path_shows_the_death_marker(self):
        path = self.path([1.2, 1.5, 0.6, 0.2, 0.05, 0.04, 0.03] + [0.02] * 30)
        for lang in ("en", "hr"):
            t = P.T[lang]
            svg = P.spark_svg(path, 4.07, lang)
            root = self.assertInside(svg)
            d = [el for el in root.findall("line") if el.attrib.get("class") == "d"]
            self.assertEqual(len(d), 1)
            self.assertEqual(d[0].attrib["stroke"], P.SP_DEAD)
            self.assertIn(t["sp_dead"], texts(root))
            self.assertEqual(root[0].text, t["sp_title"] + t["sp_title_dead"])
            # the line sits at the death age on the same time axis as the path
            px = dict((round(a, 2), x) for (a, _m), (x, _y) in zip([(0.0, 1.0)] + path, poly(root)))
            self.assertAlmostEqual(float(d[0].attrib["x1"]), px[4.07], delta=0.11)
            alive = P.spark_svg(path, None, lang)
            self.assertNotIn('class="d"', alive)
            self.assertNotIn(esc(t["sp_dead"]), alive)
            self.assertNotIn(esc(t["sp_title_dead"].strip()), alive)
        # the marker says what it is, never the rule itself
        for lang in ("en", "hr"):
            for k in ("sp_dead", "sp_title_dead", "sp_title"):
                self.assertNotRegex(P.T[lang][k], r"\d|%|\$|volume|volumen|price below|ispod")

    def test_axis_ages_only_where_reached_and_no_other_numbers(self):
        cases = ((self.path([1.1, 1.2, 0.9] * 3), ["0 h"]),                       # 9 hours
                 (self.path([1.1, 1.2, 0.9] * 12), ["0 h", "24 h"]),              # 36 hours
                 (self.path([1.1, 1.2, 0.9] * 57), ["0 h", "24 h", "7 d"]))       # 171 hours
        for path, ages in cases:
            for lang in ("en", "hr"):
                root = svg_tree(P.spark_svg(path, 30.0 if len(path) > 30 else None, lang))
                tx = [x for x in texts(root) if x != P.T[lang]["sp_dead"]]
                self.assertEqual(sorted(tx), sorted(ages + ["1x"]), lang)
                for x in texts(root):   # no number on the chart but the axis ages and 1x
                    self.assertTrue(x in ALLOWED_TEXT or not re.search(r"\d", x), x)
                self.assertNotRegex(root[0].text, r"\d")
        # past the window the line ends at 7 days, at the plot's right edge, starting at hour 0 = 1x
        root = svg_tree(P.spark_svg(cases[2][0], None, "en"))
        pts = poly(root)
        self.assertAlmostEqual(pts[-1][0], self.W - P.SP_R, delta=0.06)
        self.assertAlmostEqual(pts[0][0], P.SP_L, delta=0.06)
        r = [el for el in root.findall("line") if el.attrib.get("class") == "r"][0]
        self.assertAlmostEqual(pts[0][1], float(r.attrib["y1"]), delta=0.06)

    def test_peak_dot_is_the_highest_point(self):
        path = self.path([1.1, 1.6, 0.9, 1.3])
        root = svg_tree(P.spark_svg(path, None, "en"))
        c = root.find("circle").attrib
        self.assertEqual(min(y for _x, y in poly(root)), float(c["cy"]))
        self.assertEqual(c["fill"], P.SP_LINE)
        # a dead token that bounces later above its old high: the dot stays on the headline's peak (analyze.fate's
        # peak stops at the death age)
        path = self.path([1.3, 1.8, 0.5, 0.05, 0.04, 0.3, 2.5, 0.6])
        from longtail import analyze as A   # the rule the headline's peak comes from
        ev, _last, peak = A.fate(1.0, [(a, m, 1e6) for a, m in path])
        self.assertEqual((round(ev, 2), round(peak, 2)), (3.07, 1.8))
        root = svg_tree(P.spark_svg(path, ev, "en"))
        c = root.find("circle").attrib
        pts = poly(root)   # hour 0 first, then the path
        self.assertEqual((float(c["cx"]), float(c["cy"])), pts[2])
        self.assertLess(min(y for _x, y in pts), float(c["cy"]))   # the later bounce is higher, without a dot

    def test_phone_width_and_theme(self):
        css = P.CSS
        self.assertRegex(css, r"\.ltc-sp\{[^}]*max-width:400px")
        self.assertRegex(css, r"\.ltc-sp svg\{[^}]*width:100%;height:auto")
        self.assertRegex(css, r"\.ltc-sp text\{[^}]*fill:var\(--mut\)")   # follows the page's colours
        self.assertRegex(css, r"\.ltc-sp figcaption\{")
        self.assertNotRegex(css, r"\.ltc-sp[^{]*\{[^}]*(?<!max-)width:\d+px")   # no fixed pixel width in the chart

    def test_page_places_the_chart_under_the_headline_with_captions(self):
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        caps = {"en": "Price since graduation, hourly candles, CoinGecko",
                "hr": "Cijena od bondanja, satne svijeće, CoinGecko"}
        for lang in ("en", "hr"):
            K.reset()
            net = Net(accounts=acc, ohlcv=TT.candles(n=6))
            code, body = P.handle("POST", P.PATHS[lang], {}, {"token": MINT}, "10.1.1.1", UA, lang,
                                  now=CREATED + 5 * 3600, fetch=net)
            html = body.decode("utf-8")
            self.assertEqual(state_of(html), "graduated")
            self.assertEqual(P.T[lang]["sp_cap"], caps[lang])
            self.assertIn(f"<figcaption>{esc(caps[lang])}</figcaption>", html)
            h, f = html.index("class=ltc-h"), html.index("<figure class=ltc-sp>")
            ul = html.index("<ul>", html.index("ltc-res"))
            self.assertLess(h, f)
            self.assertLess(f, ul)   # under the headline, above the reasons
            self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))   # 0 extra calls: the core's own candles
            fig = html[f:html.index("</figure>", f)]
            self.assertNotIn("<script", fig)
            svg_tree(fig[fig.index("<svg"):fig.index("</svg>") + 6])
        # one candle (14 minutes after graduation): no chart, the rest of the result as before
        K.reset()
        code, body = P.handle("POST", EN, {}, {"token": MINT}, "10.1.1.1", UA, "en", now=CREATED + 14 * 60,
                              fetch=Net(accounts=acc))
        html = body.decode("utf-8")
        self.assertEqual(state_of(html), "graduated")
        self.assertNotIn("ltc-sp", html.split("</style>")[-1])

    def test_not_graduated_and_broken_chart_leave_the_result_alone(self):
        res = {"state": "on_curve", "path": [(0.1, 1), (1.1, 2)], "fate": None, "solana": {"slot": 1}}
        self.assertEqual(P._spark(res, "en"), "")
        res = {"state": "graduated", "path": [(0.1, 1), (1.1, 2)], "fate": {"dead": False, "dead_after_h": None},
               "launchpad": "pump.fun", "age_h": 2.0, "in_sample": False}
        with mock.patch.object(P, "spark_svg", side_effect=RuntimeError("boom")):
            html = P._result(res, "en", EN)
        self.assertIn("class=ltc-h", html)
        self.assertNotIn("ltc-sp", html)
        # a result from an older core without path_src: the caption claims no resolution
        self.assertIn(esc(P.T["en"]["sp_cap_any"]), P._spark(res, "en"))
        self.assertIn(esc(P.T["hr"]["sp_cap_any"]), P._spark(res, "hr"))

    def test_text_keys(self):
        for k in ("sp_cap", "sp_cap_reads", "sp_cap_any", "sp_title", "sp_title_dead", "sp_dead"):
            self.assertTrue(P.T["en"][k] and P.T["hr"][k], k)
            for lang in ("en", "hr"):
                self.assertNotIn("—", P.T[lang][k])

    def test_a_read_without_a_price_is_not_drawn_as_a_crash(self):
        # Review of HK-PLUS-GRAF: a tracker re-read whose snapshot had no price (obs.price NULL) became 0x in the path,
        # so an alive token's chart fell to the bottom and ended there while the headline said "now 1.2x". A pool that
        # is gone (collect.refresh stores price 0) is a real death and keeps its point.
        from longtail import pumpcurve as PC
        from longtail import store
        d = tempfile.mkdtemp()
        con = store.connect(os.path.join(d, "survival.db"))
        p0, now = 6e-5, NOW
        mints = {}
        for name, rows in (("gap", [(0.2, 1.1), (2, 1.4), (5, None), (9, 1.3), (20, 1.2), (29, None)]),
                           ("gone", [(0.2, 1.1), (3, 1.6), (10, 0.0)])):
            pool = PC.b58encode(__import__("hashlib").sha256(b"pool " + name.encode()).digest())
            mint = PC.b58encode(__import__("hashlib").sha256(b"mint " + name.encode()).digest())
            created = int(now - 30 * 3600)
            con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, "
                        "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (pool, mint, name, "pumpswap", created, created, p0, 60000.0, 10000.0, "pump.fun"))
            for a, m in rows:
                con.execute("INSERT INTO obs (pool, ts, age_h, price, fdv, liq, vol_h24) VALUES (?,?,?,?,?,?,?)",
                            (pool, int(created + a * 3600), a, None if m is None else m * p0, None, 5000.0,
                             0.0 if m == 0 else 9000.0))
            mints[name] = mint
        con.commit()
        try:
            res = K.check(mints["gap"], con=con, now=now,
                          fetch=Net(accounts={mints["gap"]: mint_acc()}, cg_err=AssertionError("no CoinGecko call")))
            self.assertEqual(res["fate"]["now_x"], 1.2)
            self.assertEqual(res["path"], [(0.2, 1.1), (2.0, 1.4), (9.0, 1.3), (20.0, 1.2)])
            root = svg_tree(P.spark_svg(res["path"], None, "en"))
            ys = [y for _x, y in poly(root)]
            self.assertLess(max(ys), self.H - P.SP_BOT - 20)   # nothing on the floor: 0.9x..1.4x on a linear axis
            K.reset()
            res = K.check(mints["gone"], con=con, now=now,
                          fetch=Net(accounts={mints["gone"]: mint_acc()}, cg_err=AssertionError("no CoinGecko call")))
            self.assertTrue(res["fate"]["dead"])
            self.assertEqual(res["path"][-1], (10.0, 0.0))
        finally:
            con.close()
            import shutil
            shutil.rmtree(d, ignore_errors=True)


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


class Details(unittest.TestCase):
    """9.12. (main session, from the live old version): the result names the token, never says "0 $" of liquidity,
    and never headlines an implausible peak as a number."""

    def fate(self, peak):
        return {"dead": False, "dead_after_h": None, "now_x": 1.4, "peak_x": peak, "long": False}

    def test_the_token_name_is_shown_cut_and_escaped(self):
        res = {"state": "graduated", "name": "Cat <b>Coin</b> / SOL"}
        self.assertEqual(P.token_name(res), "Cat <b>Coin</b>")
        long = {"state": "graduated", "name": "A" * 60 + " / SOL"}
        self.assertEqual(len(P.token_name(long)), P.NAME_MAX)
        self.assertTrue(P.token_name(long).endswith("…"))
        self.assertEqual(P.token_name({"state": "invalid", "name": "X / SOL"}), "")
        self.assertEqual(P.token_name({"state": "graduated", "name": None}), "")
        with mock.patch.object(K, "headline", return_value="Graduated."), \
                mock.patch.object(K, "reasons", return_value=[]):
            for lang in ("en", "hr"):
                html = P._result(dict(res, launchpad="pump.fun"), lang, P.PATHS[lang])
                self.assertIn("<p class=ltc-nm><b>Cat &lt;b&gt;Coin&lt;/b&gt;</b></p><p class=ltc-h>", html)
                page = P._page(lang, html, P.token_name(res))
                self.assertIn(f"<title>{esc('Cat <b>Coin</b> · ' + P.T[lang]['title'])}", page)
                self.assertNotIn("<b>Coin</b>", page)
        self.assertIn(f"<title>{esc(P.T['en']['title'])}", P._page("en", ""))

    def test_liquidity_below_one_dollar_says_no_liquidity(self):
        # HK5 (9.12.): below 1 $ the words "no liquidity", never "0 $"; unknown (None) stays out (null, not zero)
        words = {"en": "no liquidity", "hr": "nema likvidnosti"}
        for liq, shown, said in ((0, True, True), (0.4, True, True), (None, False, False), (float("nan"), False, False),
                                 (1.0, True, False), (25000.0, True, False)):
            for lang in ("en", "hr"):
                html = P._facts({"launchpad": "pump.fun", "liq_usd": liq}, lang)
                self.assertEqual(P.T[lang]["f_liq"] in html, shown, (liq, lang))
                self.assertEqual(f"<b>{words[lang]}</b>" in html, said, (liq, lang))
                self.assertNotIn("$0<", html)
                self.assertNotIn("0 $<", html)
                self.assertNotIn("$0.", html)

    def test_an_implausible_peak_in_the_similar_list_is_words(self):
        # HK5 (9.12.): the list of earlier similar graduations uses the headline's bound (check.PEAK_ODD_X)
        from longtail import checkslicni as S
        ex = [{"name": f"T{i}", "created_ts": NOW - 9 * 86400, "alive_7d": True, "peak_x": px, "pool": None}
              for i, px in enumerate((2.5, 9972.4, K.PEAK_ODD_X))]
        for lang, plain, edge in (("en", "peak 2.5x", "peak 1000.0x"), ("hr", "vrh 2,5x", "vrh 1000,0x")):
            html = S.html(ex, lang)
            self.assertIn(plain, html)
            self.assertIn(edge, html)                    # the bound itself is still a number
            self.assertNotIn("9972", html.replace(".", "").replace(",", ""))
            self.assertEqual(html.count(S.T[lang]["peak_odd"]), 1)
        self.assertEqual(S.T["en"]["peak_odd"], "unusually high peak")
        self.assertEqual(S.T["hr"]["peak_odd"], "neobično visok vrh")

    def test_the_calls_line_counts_what_the_answer_took(self):
        cases = ((2, 1, "This answer took 2 CoinGecko calls and 1 Solana read.",
                  "Za ovaj odgovor: 2 poziva CoinGecku i 1 čitanje sa Solane."),
                 (0, 1, "This answer took 1 Solana read.", "Za ovaj odgovor: 1 čitanje sa Solane."),
                 (1, 0, "This answer took 1 CoinGecko call.", "Za ovaj odgovor: 1 poziv CoinGecku."),
                 (0, 0, "Answered from our database, no outside call.", "Odgovoreno iz naše baze, bez vanjskog poziva."))
        for cg, rpc, en, hr in cases:
            res = {"state": "graduated", "in_sample": True, "calls": {"cg": cg, "rpc": rpc, "cached": not (cg or rpc)}}
            self.assertEqual(P.calls_line(res, "en"), f"<p class=ltc-cl>{en}</p>")
            self.assertEqual(P.calls_line(res, "hr"), f"<p class=ltc-cl>{hr}</p>")
        # review 9.12.: a token outside our sample answered from the check's short memory did not come from our
        # database; a pool our database does not know (nothing cached) still says it was looked up there
        outside = {"state": "graduated", "in_sample": False, "calls": {"cg": 0, "rpc": 0, "cached": True}}
        self.assertEqual(P.calls_line(outside, "en"), "<p class=ltc-cl>No new outside call: this answer reuses a "
                                                      "check from the last few minutes.</p>")
        self.assertEqual(P.calls_line(outside, "hr"), "<p class=ltc-cl>Bez novog vanjskog poziva: ovaj odgovor "
                                                      "koristi provjeru iz zadnjih nekoliko minuta.</p>")
        unknown = {"state": "not_indexed", "in_sample": False, "calls": {"cg": 0, "rpc": 0, "cached": False}}
        self.assertIn("Answered from our database", P.calls_line(unknown, "en"))
        for st in ("invalid", "busy", "unavailable"):      # no answer at all: no "from our database" either
            self.assertEqual(P.calls_line({"state": st, "calls": {"cg": 0, "rpc": 0}}, "en"), "")
        self.assertIn("1 Solana read", P.calls_line({"state": "unavailable", "calls": {"cg": 0, "rpc": 1}}, "en"))
        # 14.12. (judge check): a read the node did not answer was shown as "This answer took 1 Solana read."
        failed = {"state": "graduated", "in_sample": True, "solana": {"error": "unavailable"},
                  "calls": {"cg": 0, "rpc": 2, "cached": False}}
        self.assertEqual(P.calls_line(failed, "en"),
                         "<p class=ltc-cl>This answer took 2 Solana reads that got no answer.</p>")
        self.assertEqual(P.calls_line(failed, "hr"),
                         "<p class=ltc-cl>Za ovaj odgovor: 2 čitanja sa Solane bez odgovora.</p>")
        failed["calls"]["rpc"], failed["solana"] = 1, {"slot": 5, "curve": "complete"}   # the second try answered
        self.assertEqual(P.calls_line(failed, "en"), "<p class=ltc-cl>This answer took 1 Solana read.</p>")
        # 14.12. (second round): an earlier read shown because this answer's own reads got no answer
        failed["calls"]["rpc"] = 2
        failed["solana"] = {"slot": 5, "curve": "complete", "read_ts": NOW - 240, "reused": "no_answer"}
        self.assertEqual(P.calls_line(failed, "en"),
                         "<p class=ltc-cl>This answer took 2 Solana reads that got no answer.</p>")
        failed["calls"], failed["solana"]["reused"] = {"cg": 0, "rpc": 0, "cached": True}, "recent"
        self.assertEqual(P.calls_line(failed, "en"),
                         "<p class=ltc-cl>Answered from our database, no outside call.</p>")
        self.assertEqual(P.calls_line({"state": "graduated"}, "en"), "")
        self.assertEqual(P.calls_line({"state": "graduated", "calls": None}, "en"), "")
        with mock.patch.object(K, "headline", return_value="Graduated."), \
                mock.patch.object(K, "reasons", return_value=[]):
            html = P._result({"state": "graduated", "launchpad": "pump.fun", "checked_ts": NOW,
                              "calls": {"cg": 2, "rpc": 1, "cached": False}}, "en", EN)
        self.assertLess(html.index("Checked at"), html.index("<p class=ltc-cl>This answer took"))

    def test_an_implausible_peak_is_not_headlined_as_a_number(self):
        for lang in ("en", "hr"):
            base = {"state": "graduated", "launchpad": "pump.fun", "age_h": 30.0, "in_sample": True,
                    "path": [(0, 1.0), (1, 2.0)]}
            ok = K.headline(dict(base, fate=self.fate(12.5)), lang)
            self.assertIn("12,5x" if lang == "hr" else "12.5x", ok)
            odd = K.headline(dict(base, fate=self.fate(9972.4)), lang)
            self.assertNotIn("9972", odd.replace(".", "").replace(",", ""))
            self.assertIn(K.T[lang]["now_peak_odd"].split(", ", 1)[1], odd)
            bare = K.headline(dict(base, path=[], fate=self.fate(1943.7)), lang)
            self.assertNotIn("1943", bare.replace(".", "").replace(",", ""))
            self.assertIn(K.T[lang]["now_peak_odd_nc"].split(", ", 1)[1], bare)
            self.assertNotIn(K.T[lang]["now_peak_odd"].split(", ")[-1], bare)
