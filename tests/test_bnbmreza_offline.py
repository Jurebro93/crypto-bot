"""BNB Chain as the second network (ui/bnbmreza.py, 29.11.): the switch Solana | BNB Chain, the BNB token list and token
page in the app and on the public site from a synthetic bnb.db and from none, noindex everywhere, never in the sitemap
or robots.txt Allow lines, aggregate early-buyer statistics only (addresses only in the owner's copy), no internal
names in user text, English strings for the app pages."""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bnb import store  # noqa: E402
from ui import admstrip, bnbmreza as B  # noqa: E402
from tests.test_skrivanje_offline import INTERNAL, RECIPE, _text  # noqa: E402

NOW = 1_764_400_000
TOK = "0x" + "a1" * 20
TOK2 = "0x" + "b2" * 20
W1 = "0x" + "c3" * 20
W2 = "0x" + "d4" * 20
HOSTILE = re.compile(r"<script>alert|\"><img")


def build_db(path):
    con = store.connect(path)
    con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, dex, mcap, liq, vol24, seen_ts, meme) VALUES "
                "('bsc', ?, 'CAKEDOG', 'Cake Dog', 'pancakeswap_v2', 42e6, 1.5e6, 3.2e6, ?, 1)", (TOK, NOW - 1800))
    con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, mcap, liq, vol24, seen_ts, meme) VALUES "
                "('bsc', ?, 'XSS', '<script>alert(1)</script>', 5e6, 2e5, 4e5, ?, 1)", (TOK2, NOW - 1800))
    con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, mcap, meme) VALUES ('bsc', ?, 'USDT', 'Tether', 9e9, 0)",
                ("0x" + "ee" * 20,))
    rows = []
    for i in range(30):   # hourly candles: 0.010 -> 0.0129 (+~29 % in the last 24 h)
        rows.append(("bsc", TOK, "1h", NOW - (29 - i) * 3600, 0, 0, 0, 0.010 + i * 0.0001, 500))
    for i in range(10):
        rows.append(("bsc", TOK, "1d", NOW - (9 - i) * 86400, 0, 0, 0, 0.008 + i * 0.0005, 5000))
    rows += [("bsc", TOK2, "1d", NOW - 86400, 0, 0, 0, 0.5, 900), ("bsc", TOK2, "1d", NOW, 0, 0, 0, 0.4, 900)]
    con.executemany("INSERT INTO bnb_candles VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_ts, peak_x, tier, peak_mc, mcap0, n_part, src, fetched)"
                " VALUES ('bsc', 'e1', 'pumpa', ?, 'CAKEDOG', ?, ?, 3.4, 'pumpa15', 21e6, 4e6, 57, 'gt', 1)", (TOK, NOW - 7200, NOW - 3600))
    con.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_ts, peak_x, tier, peak_mc, mcap0, n_part, src, fetched)"
                " VALUES ('bsc', 'e2', 'pumpa', ?, 'CAKEDOG', ?, ?, 2.0, 'pumpa2', 9e6, 3e6, 10, 'gt', 0)", (TOK, NOW - 900000, NOW - 890000))
    part = "INSERT INTO bnb_part (chain, eid, wallet, owner, buy_ts, bought_before, sold_into, lead_s, usd_in, usd_out) VALUES (?,?,?,?,?,?,?,?,?,?)"
    con.execute(part, ("bsc", "e1", W1, W1, NOW - 9000, 1, 1, 1800, 1000.0, 3000.0))
    con.execute(part, ("bsc", "e1", W2, W2, NOW - 8000, 1, 0, 800, 500.0, None))
    con.execute("INSERT INTO bnb_pp (chain, owner, cls, n_tokens, pumps, updated) VALUES ('bsc', ?, 'prije_pumpe', 3, '[]', ?)", (W1, NOW))
    con.execute("INSERT INTO bnb_runs (ts, kind, secs, calls, detail) VALUES (?, 'pass', 10, '{}', '')", (NOW - 600,))
    con.commit()
    con.close()


class WithData(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "bnb.db")
        build_db(self.path)
        self.env = mock.patch.dict(os.environ, {"BNB_DB": self.path})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_read_helpers(self):
        from bnb import pogled
        rows = pogled.token_list(now=NOW)   # 8.12.: the 24 h change needs candles of the last hours of `now`
        self.assertEqual([r["token"] for r in rows], [TOK, TOK2])   # memecoins only, biggest mcap first
        r = rows[0]
        self.assertAlmostEqual(r["price"], 0.0129, places=6)
        self.assertAlmostEqual(r["chg24"], (0.0129 / 0.0106 - 1) * 100, places=3)
        self.assertEqual((r["pumps"], r["pumps15"]), (2, 1))
        self.assertAlmostEqual(rows[1]["chg24"], -20.0, places=3)   # from the daily closes
        d = pogled.token(TOK.upper().replace("0X", "0x"), now=NOW)
        self.assertEqual(len(d["pumps"]), 2)
        self.assertEqual(d["buyers"]["early"], 2)
        self.assertEqual(d["buyers"]["sold"], 1)
        self.assertEqual(d["buyers"]["usd_out"], 3000.0)
        self.assertEqual(d["wallets"][0]["address"], W1)
        self.assertTrue(d["wallets"][0]["listed"])
        self.assertIsNone(pogled.token("0x" + "ee" * 20))   # not a memecoin
        self.assertIsNone(pogled.token("nope"))

    def test_list_refilter_fresh_fdv_stale(self):
        """7.12.: stored rows of an older rule are re-filtered (a tokenized stock, a ~1 $ stablecoin), tokens not seen
        within 48 h of the newest update are off the list, an FDV-only value is labelled FDV, an old list says so."""
        from bnb import pogled
        con = store.connect(self.path)
        # 8.12.: every row trades (liquidity and volume), so the quality gate is not what takes them off here
        add = ("INSERT INTO bnb_tokens (chain, token, symbol, name, mcap, fdv, liq, vol24, seen_ts, meme) "
               "VALUES ('bsc',?,?,?,?,?,1e6,1e6,?,1)")
        con.execute(add, ("0x" + "11" * 20, "NVDAB", "NVIDIA", 8e6, None, NOW - 1800))
        con.execute(add, ("0x" + "12" * 20, "STBL", "Stable Thing", 7e6, None, NOW - 1800))
        con.execute(add, ("0x" + "13" * 20, "OLDIE", "Old One", 6e6, None, NOW - 3 * 86400))
        con.execute(add, ("0x" + "14" * 20, "FDVONLY", "Fdv Only", None, 3e6, NOW - 1800))
        con.executemany("INSERT INTO bnb_candles VALUES (?,?,?,?,?,?,?,?,?)",
                        [("bsc", "0x" + "12" * 20, "1d", NOW - i * 86400, 0, 0, 0, 1.0 + i * 0.001, 5000) for i in range(4)])
        con.commit()
        con.close()
        rows = pogled.token_list()
        syms = [r["symbol"] for r in rows]
        self.assertEqual(syms, ["CAKEDOG", "XSS", "FDVONLY"])
        self.assertTrue(rows[-1]["mcap_fdv"])
        self.assertFalse(rows[0]["mcap_fdv"])
        self.assertIn("FDV", B.public_list("en"))
        self.assertFalse(pogled.stale(rows, NOW))
        with self.assertLogs("bnb.pogled", "WARNING"):
            self.assertTrue(pogled.stale(rows, NOW + 27 * 3600))
        _t, body = B.app_list({}, now=NOW + 27 * 3600)
        self.assertIn("Podaci možda nisu svježi", body)

    def test_app_list_and_switch(self):
        title, body = B.app_list({}, now=NOW)
        self.assertEqual(title, "BNB Chain tokeni")
        # 25.12.: the list is a view of Tokeni, so the views are the row of the page (ui/html.red; 14.12.: chips in the
        # body), no network pill here (the public lists keep it), and the list's own three views stay in the body
        self.assertNotIn("class=mreza", body)
        segs = re.findall(r'<nav class="ms-seg">(.*?)</nav>', body)
        self.assertEqual(len(segs), 1)
        from ui import html as H
        row = H.red("/bnb/tokeni")
        self.assertEqual(re.findall(r'href="([^"]+)"', row),
                         ["/tokens?t=raspon", "/tokens?t=najveci", "/tokens?t=skok", "/tokens?t=novi", "/bnb/tokeni"])
        self.assertIn('<a href="/bnb/tokeni" class="on" aria-current="page">BNB</a>', row)
        self.assertEqual(re.findall(r'href="([^"]+)"', segs[0]), ["/bnb/tokeni", "/bnb/tokeni?v=rast", "/bnb/tokeni?v=pumpe"])
        self.assertLess(body.index("Osvježeno"), body.index(segs[0]))   # after the answer and its age, before the views
        self.assertIn(f'href="/bnb/token/{TOK}"', body)
        self.assertIn("CAKEDOG", body)
        self.assertIn("2 pumpe", body)
        self.assertIsNone(HOSTILE.search(body))
        _t, rast = B.app_list({"v": "rast"}, now=NOW)
        self.assertLess(rast.index("CAKEDOG"), rast.index(">XSS<"))
        _t, pumps = B.app_list({"v": "pumpe"}, now=NOW)
        self.assertNotIn(f'/bnb/token/{TOK2}"', pumps)

    def test_app_token_page(self):
        title, body = B.app_token(TOK, {}, now=NOW)
        self.assertIn("CAKEDOG", title)
        for h in ("Cijena", "Pumpe", "Rani kupci"):
            self.assertIn(f"<span>{h}</span>", body)
        self.assertIn("<svg", body)
        self.assertIn("15 M $ i više", body)
        self.assertIn("Podaci, ne financijski savjet", body)
        self.assertIn(W1, body)                      # the owner's copy
        self.assertIn('href="/bnb"', body)           # the owner's analysis page
        user = admstrip.strip(body)                   # every non-admin
        self.assertNotIn(W1, user)
        self.assertNotIn(W1[:6] + "…", user)
        self.assertNotIn('href="/bnb"', user)
        self.assertNotIn(W1, admstrip.strip(body, "own-only"))   # an admin who is not the owner
        txt = _text(user)
        self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
        self.assertIsNone(RECIPE.search(txt))
        self.assertIsNone(B.app_token("x<script>", {}))
        _t, unknown = B.app_token("0x" + "ff" * 20, {}, now=NOW)
        self.assertIn("Podaci se skupljaju", unknown)

    def test_public_pages(self):
        for lang in ("en", "hr"):
            html = B.public_list(lang)
            self.assertIn('<meta name=robots content="noindex,follow">', html)
            self.assertIn("class=mreza", html)
            self.assertIn(B.PUB[lang]["prof"] + TOK, html)
            self.assertIsNone(HOSTILE.search(html))
            page = B.public_token(TOK, lang)
            self.assertIn('<meta name=robots content="noindex,follow">', page)
            self.assertIn("CAKEDOG", page)
            self.assertNotIn(W1, page)                 # never an address on the public site
            self.assertNotIn(W2, page)
            self.assertNotIn("/bnb\"", page)
            txt = _text(page)
            self.assertIsNone(INTERNAL.search(txt), INTERNAL.search(txt))
            self.assertIn("ne financijski savjet" if lang == "hr" else "not financial advice", txt)
        self.assertIsNone(B.public_token("0xzz", "en"))
        self.assertIn("Data is being collected", B.public_token("0x" + "ff" * 20, "en"))

    def test_public_route(self):
        from ui import public
        for path in ("/bnb-chain-meme-coins", "/hr/bnb-chain-meme-coini", f"/bnb-chain/coin/{TOK}", f"/hr/bnb-chain/coin/{TOK}"):
            public.drop_caches()
            code, raw, ctype = public.route(path)
            self.assertEqual(code, 200, path)
            self.assertIn(b"noindex", raw)
            self.assertTrue(B.is_public(path))
        code, _raw, _c = public.route("/bnb-chain/coin/nije-adresa")
        self.assertEqual(code, 404)

    def test_english_strings_for_the_app(self):
        from ui import i18n
        missing = []
        tok = i18n.LANG.set("en")
        coll = i18n._COLLECT.set(missing)
        try:
            for _t, body in (B.app_list({}, now=NOW), B.app_list({"v": "pumpe"}, now=NOW), B.app_token(TOK, {}, now=NOW),
                             B.app_token("0x" + "ff" * 20, {}, now=NOW)):
                names = i18n._NAMES.set(i18n._names_rx(body))
                try:
                    i18n._walk(body)
                finally:
                    i18n._NAMES.reset(names)
        finally:
            i18n._COLLECT.reset(coll)
            i18n.LANG.reset(tok)
        self.assertEqual(missing, [], json.dumps(missing, ensure_ascii=False, indent=0))


class Empty(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"BNB_DB": os.path.join(self.tmp.name, "nema.db")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_no_database(self):
        _t, body = B.app_list({})
        self.assertIn("Podaci se skupljaju", body)
        self.assertNotIn("class=mreza", body)                            # 25.12.: the row of the page instead of the pill
        from ui import html as H
        whole = H.page("BNB", body, "/bnb/tokeni")
        self.assertLess(whole.index('<a href="/bnb/tokeni" class="on" aria-current="page">BNB</a>'), whole.index("Podaci se skupljaju"))
        _t, body = B.app_token(TOK, {})
        self.assertIn("Podaci se skupljaju", body)
        self.assertIn("Data is being collected", B.public_list("en"))
        self.assertIn("Podaci se skupljaju", B.public_token(TOK, "hr"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "nema.db")))   # read-only: nothing created

    def test_empty_database(self):
        p = os.path.join(self.tmp.name, "prazno.db")
        store.connect(p).close()
        with mock.patch.dict(os.environ, {"BNB_DB": p}):
            _t, body = B.app_list({})
            self.assertIn("Podaci se skupljaju", body)
            self.assertIn("Data is being collected", B.public_list("en"))


class Indexing(unittest.TestCase):
    PATHS = ("/bnb-chain-meme-coins", "/hr/bnb-chain-meme-coini", f"/bnb-chain/coin/{TOK}", f"/hr/bnb-chain/coin/{TOK}")

    def test_not_indexable_not_in_sitemap_not_allowed(self):
        from ui import public, seoindex
        for p in self.PATHS:
            self.assertFalse(seoindex.indexable(p), p)
        urls = {u for en, hr, _p, _m in seoindex.core_urls() for u in (en, hr) if u}
        self.assertFalse(any("bnb" in u for u in urls))
        self.assertNotIn("bnb", public.sitemap())
        allow = [ln[len("Allow: "):] for ln in public.robots().splitlines() if ln.startswith("Allow: ")]
        for p in self.PATHS:
            hit = [a for a in allow if (p == a.rstrip("$") if a.endswith("$") else p.startswith(a))]
            self.assertEqual(hit, [], p)

    def test_seo_core_unchanged(self):
        import subprocess
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # 8.12. (package "vrata", owner-approved audit plan): ui/seoindex.py may change for the token-page sitemap
        # rule, so this guard checks what it is for: no changed line of the indexing core touches the BNB pages
        r = subprocess.run(["git", "-C", here, "diff", "-U0", "origin/main", "--", "ui/seoindex.py"], capture_output=True,
                           text=True)
        if r.returncode == 0:
            changed = [ln for ln in r.stdout.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
            hit = [ln for ln in changed if any(w in ln.lower() for w in ("bnb",))]
            self.assertEqual(hit, [], "ui/seoindex.py must not change for the BNB pages")

    def test_server_headers(self):
        import run_ui
        for p in self.PATHS:
            self.assertTrue(run_ui.is_public(p), p)
        with open(run_ui.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertIn('bnbmreza.is_public(path)', src)
        self.assertIn('"noindex, nofollow"', src)

    def test_switch_on_solana_pages(self):
        sw = B.public_switch("en", "sol")
        self.assertIn('href="/bnb-chain-meme-coins" class=bnb rel=nofollow', sw)
        self.assertIn('class="sol on"', sw)
        self.assertIn("/hr/bnb-chain-meme-coini", B.public_switch("hr", "sol"))
        from ui import public
        with mock.patch("ui.coins.top", return_value=[]):
            html = public.coin_list("en")
        self.assertIn("class=mreza", html)
        self.assertIn("rel=nofollow", html)
        from ui import tokens
        # 25.12.: on the app's Tokeni page the way to BNB is the row of the page (14.12.: a chip), not the pill
        _t, body = tokens.page({}, now=NOW, d={"tokens": [], "pumps": []}, raspon=[])
        self.assertNotIn("class=mreza", body)
        from ui import html as H
        self.assertIn('<a href="/bnb/tokeni" class="">BNB</a>', H.page("Tokeni", body, "/tokens"))

    def test_app_routes(self):
        import run_ui
        from ui import html as H
        with mock.patch.dict(os.environ, {"BNB_DB": os.path.join(tempfile.mkdtemp(), "nema.db")}):
            self.assertEqual(run_ui.route("/bnb/tokeni", {})[0], "BNB Chain tokeni")
            self.assertEqual(run_ui.route(f"/bnb/token/{TOK}", {})[0], "BNB Chain token")
            self.assertIsNone(run_ui.route("/bnb/token/xyz", {}))
            self.assertEqual(run_ui.route("/bnb", {})[0], "BNB Chain: pumpe i novčanici")   # the owner's page stays
        self.assertEqual(H.nav_item("/bnb/tokeni"), "/tokens")
        self.assertEqual(H.nav_item("/bnb"), "/bnb")


if __name__ == "__main__":
    unittest.main()
