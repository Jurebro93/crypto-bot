"""The judges' page /hackathon and /hr/hackathon (ui/hackathon.py, 8.12.2026): 200 with no store, an empty store and a
small synthetic one; noindex (meta + header); not in the sitemap; the two exact headings; no cost, key, setting name,
wallet address or threshold on the page; the README password flow (no setting -> no form, wrong -> no README and no
echo, right -> README and no-store, attempt limit); the Markdown renderer escapes; the menu item and its switch."""
import http.client
import os
import re
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import store  # noqa: E402
from tests.test_longtailui_offline import SECRET, build_db  # noqa: E402
from tests.test_ltcheck_offline import wait_for_tracker  # noqa: E402
from ui import hackathon as H  # noqa: E402
from ui import longtailpub as L  # noqa: E402

FAKE_PASS = "test-only-not-a-real-password"
WALLET = "TestWa11etNotARea1Account1111111111111111111"   # 8.12.: synthetic base58, not a real account
B58_LONG = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


def _main(html):
    """The page body only (the shared site frame around it has its own tests)."""
    body = html.split("<main", 1)[1].split("</main>", 1)[0]
    body = re.sub(r"(?s)<nav class=hkbar.*?</nav>", "", body)   # 9.12.: the cluster bar has its own tests
    return re.sub(r"(?s)<style>.*?</style>", "", body)


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _reset():
    L.drop_cache()
    H._sol.update(t=0.0, db=None, data=None)
    H._tries.clear()


class Base(unittest.TestCase):
    db = None

    def setUp(self):
        _reset()
        env = {"LONGTAIL_DB": self.db, "LONGTAIL_CG_KEY": SECRET}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        for k in ("HACKATHON_README_PASS", "HACKATHON_VIDEO_URL", "HACKATHON_TRACK", "HACKATHON_MENU"):
            os.environ.pop(k, None)
        self.delay = mock.patch.object(H, "WRONG_DELAY_S", 0)
        self.delay.start()

    def tearDown(self):
        self.delay.stop()
        self.env.stop()
        _reset()


class NoStore(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "missing", "survival.db")

    @classmethod
    def tearDownClass(cls):
        wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def test_both_languages_render_collecting_state(self):
        for lang in ("en", "hr"):
            html = H.page(lang)
            self.assertIn('<meta name=robots content="noindex,nofollow">', html)   # 9.12.: the cluster follows nothing
            self.assertIn(H.T[lang]["empty"], _text(html))
        self.assertFalse(os.path.exists(self.db))   # read only: nothing is created
        self.assertIn("How Coingecko API is used", H.page("en"))
        self.assertIn("How Solana is used", H.page("en"))

    def test_empty_store(self):
        os.makedirs(os.path.dirname(self.db), exist_ok=True)
        store.connect(self.db).close()
        try:
            for lang in ("en", "hr"):
                html = H.page(lang)
                self.assertIn(H.T[lang]["empty"], _text(html))
                self.assertIn(H.T[lang]["cg_none"], _text(html))
        finally:
            os.remove(self.db)


class WithData(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.db)
        con = sqlite3.connect(cls.db)
        pools = [r[0] for r in con.execute("SELECT pool FROM pools ORDER BY pool")]
        for i, p in enumerate(pools[:12]):   # 12 authority reads (3 with an authority on), 5 RPC and 4 CG holder reads
            hs = "rpc@graduation" if i < 5 else ("coingecko@graduation" if i < 9 else None)
            con.execute("UPDATE pools SET mint_auth=?, freeze_auth=0, holders_src=? WHERE pool=?",
                        (1 if i < 3 else 0, hs, p))
        con.execute("CREATE TABLE IF NOT EXISTS early_trades (pool TEXT, tx TEXT, wallet TEXT, ts INTEGER, side TEXT, "
                    "usd REAL, sol REAL, tokens REAL, PRIMARY KEY (tx, wallet, pool))")
        con.execute("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)", (pools[0], "tx1", WALLET, 1, "buy", 1, 1, 1))
        con.commit()
        cls.n_pools = len(pools)
        con.close()

    @classmethod
    def tearDownClass(cls):
        wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def test_sections_in_order_with_numbers(self):
        html = H.page("en")
        body = _text(_main(html))
        order = ["Who it is for", "Live numbers", "How Coingecko API is used", "How Solana is used", "For the judges",
                 "README"]
        pos = [body.find(x) for x in order]
        self.assertTrue(all(p >= 0 for p in pos), list(zip(order, pos)))
        self.assertEqual(pos, sorted(pos))
        d, _state = L.summary()
        lt2 = d.get("lt2") if isinstance(d.get("lt2"), dict) else {}
        cp24 = ((((lt2.get("curve") or {}).get("groups") or {}).get("all") or {}).get("cp") or {}).get("24")
        if cp24:   # Graduation Survival 2: the tiles and the table read the same numbers from summary()["lt2"]
            self.assertIn("The answers first", body)
            if cp24.get("ripe"):
                self.assertIn(L._pct(cp24["s"], "en"), body)
                self.assertIn(f"n = {cp24['old']:,}", body)                       # every number carries its n
            else:
                self.assertIn("being filled", body)
        else:      # before it: the tracker's own count and the three tiles
            self.assertIn(f"{d['all']['n']:,}", body)
            self.assertIn(L._pct(d["all"]["cp"]["24"]["survival"], "en"), body)
            self.assertIn(f"n = {d['all']['cp']['24']['at_risk']}", body)        # every number carries its n
        for lp in d["launchpads"]:
            self.assertIn(lp, body)
        self.assertIn(H.HACKATHON_URL, html)
        self.assertIn(f'href="{H.HACKATHON_URL}" target=_blank rel="noopener"', html)
        self.assertIn(H.REPO_URL, html)
        self.assertIn('href="https://www.coingecko.com/en/api/"', html)
        self.assertIn("Data by CoinGecko API", body)      # 14.12. (HK-PRIJAVA): the track's wording of the credit
        self.assertNotIn("Powered by", body)

    def test_coingecko_table_only_this_projects_jobs(self):
        body = _text(_main(H.page("en")))
        u = L.usage()
        for job in ("live", "hist", "deep_hist", "meta"):
            self.assertIn(f"{u['jobs'][job]:,}", body, job)
        self.assertNotIn(f"{u['jobs']['wallet']:,}", body)   # wallet research is not part of the entry
        self.assertIn("not shown on any page", body)
        self.assertNotIn("top_traders", body)

    def test_solana_counts_by_source(self):
        c = H.solana_counts()
        self.assertEqual(c, {"pools": self.n_pools, "auth": 12, "auth_on": 3, "rpc_holders": 5, "cg_holders": 4})
        body = _text(_main(H.page("en")))
        self.assertIn(f"12 of the {self.n_pools} pools in the store", body)
        self.assertIn("3 of those 12", body)
        self.assertIn("largest accounts: 5 pools", body)
        self.assertIn("for 4 pools, when the Solana node refused", body)
        self.assertIn("not from direct Solana reads", body)

    def test_hr_in_step(self):
        en, hr = _text(_main(H.page("en"))), _text(_main(H.page("hr")))
        d, _s = L.summary()
        self.assertIn(f"{d['all']['n']:,}".replace(",", "."), hr)
        self.assertIn("Kako se koristi CoinGecko API", hr)
        self.assertIn("Kako se koristi Solana", hr)
        self.assertIn(f"12 od {self.n_pools} poolova u bazi", hr)
        self.assertIn("Live numbers", en)
        self.assertIn("Brojke uživo", hr)
        self.assertEqual(H.page("en").count("<table"), H.page("hr").count("<table"))
        self.assertEqual(H.page("en").count("<h2"), H.page("hr").count("<h2"))

    def test_nothing_forbidden_on_the_page(self):
        for lang in ("en", "hr"):
            html = H.page(lang)
            body = _main(html)
            self.assertNotIn(SECRET, html)
            self.assertNotIn(WALLET, html)
            self.assertIsNone(B58_LONG.search(body), lang)        # no wallet or pool address at all
            for bad in ("USD", "credit", "kredit", "cost", "trošak", "Analyst", "500,000", "500.000",
                        "threshold", "prag", "weight", "težin", "formula", "Kaplan", "HACKATHON_", "LONGTAIL_",
                        "COINGECKO_", "SOLANA_RPC", "api_key", "x-cg-", ".py", ".db", "/tmp/", "/home/"):
                self.assertNotIn(bad, body, (lang, bad))
            # 9.12. (Graduation Survival 2): a chart of the tracker may label market-value bands in dollars; the
            # page's own text still never names money (no price of the key, no spend)
            own = re.sub(r"(?s)<div class=hk-fig>.*?</figure>\s*</div>", "", body)
            self.assertNotIn("$", own, lang)

    def test_video_and_track_only_when_set(self):
        body = _text(_main(H.page("en")))
        self.assertNotIn("Demo video", body)
        self.assertNotIn("Track:", body)
        with mock.patch.dict(os.environ, {"HACKATHON_VIDEO_URL": "https://youtu.be/abc123",
                                          "HACKATHON_TRACK": "Analytics, Data & Media"}):
            html = H.page("en")
        self.assertIn('href="https://youtu.be/abc123"', html)
        self.assertIn("Analytics, Data &amp; Media", html)
        with mock.patch.dict(os.environ, {"HACKATHON_TRACK": "Analytics"}):   # HR: "Kategorija", not "Trag" (a trace)
            body = _text(_main(H.page("hr")))
        self.assertIn("Kategorija: Analytics", body)
        self.assertNotIn("Trag:", body)
        with mock.patch.dict(os.environ, {"HACKATHON_VIDEO_URL": "javascript:alert(1)"}):
            self.assertNotIn("javascript:", H.page("en"))


class Password(Base):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "nothing.db")
        cls.readme = os.path.join(cls.tmp.name, "README.md")
        with open(cls.readme, "w", encoding="utf-8") as f:
            f.write("# Judges\n\nSecret-free text with <b>raw</b> HTML.\n\n## How Coingecko API is used\n\n- one\n")

    @classmethod
    def tearDownClass(cls):
        wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def setUp(self):
        super().setUp()
        self.rp = mock.patch.object(H, "README_PATH", self.readme)
        self.rp.start()

    def tearDown(self):
        self.rp.stop()
        super().tearDown()

    def test_no_setting_no_form(self):
        html = H.page("en")
        self.assertNotIn("type=password", html)
        self.assertIn("The README opens on GitHub.", _text(html))
        out, opened = H.post("en", "anything", "1.2.3.4")
        self.assertFalse(opened)
        self.assertNotIn("Judges", _text(_main(out)))
        with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": ""}):
            self.assertFalse(H.post("en", "", "1.2.3.4")[1])   # empty setting never matches an empty password

    def test_password_sentence_only_above_the_form(self):
        # 8.12. (review): "the password below" is said only where a form follows, in both languages
        below = {"en": "password below", "hr": "lozinka ispod"}
        for lang in ("en", "hr"):
            for html in (H.page(lang), H.page(lang, readme="<p>Secret-free text</p>")):
                self.assertNotIn("type=password", html)
                self.assertFalse(below[lang] in _text(html).lower(), f"{lang}: '{below[lang]}' with no form")
            with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": FAKE_PASS}):
                html = H.page(lang)
                self.assertIn("type=password", html)
                self.assertTrue(below[lang] in _text(html).lower(), f"{lang}: '{below[lang]}' missing above the form")
                # 9.12.: the token check's form comes first on the page now; this is the README's own form
                self.assertLess(html.index(H.T[lang]["rd_pw"]),
                                html.index(f'<form class=hk-form method=post action="{H.PATHS[lang]}#readme"'))

    def test_wrong_then_right(self):
        with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": FAKE_PASS}):
            self.assertIn("type=password", H.page("en"))
            typed = "guess-<script>x</script>-9137"
            out, opened = H.post("en", typed, "1.2.3.4")
            self.assertFalse(opened)
            self.assertIn("That password is not right.", out)
            self.assertNotIn("9137", out)
            self.assertNotIn("Secret-free text", out)
            out, opened = H.post("hr", FAKE_PASS, "1.2.3.4")
            self.assertTrue(opened)
            self.assertIn("Secret-free text", out)
            self.assertIn("&lt;b&gt;raw&lt;/b&gt;", out)
            self.assertNotIn(FAKE_PASS, out)
            self.assertNotIn("type=password", out)

    def test_attempt_limit(self):
        with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": FAKE_PASS}):
            for _ in range(H.ATTEMPTS):
                self.assertFalse(H.post("en", "no", "9.9.9.9")[1])
            out, opened = H.post("en", FAKE_PASS, "9.9.9.9")   # even the right one is refused now
            self.assertFalse(opened)
            self.assertIn("Too many attempts", out)
            self.assertTrue(H.post("en", FAKE_PASS, "8.8.8.8")[1])   # another address is not affected
            H._tries["9.9.9.9"] = [x - H.WINDOW_S - 1 for x in H._tries["9.9.9.9"]]
            self.assertTrue(H.post("en", FAKE_PASS, "9.9.9.9")[1])   # the window passed

    def test_missing_readme_file(self):
        with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": FAKE_PASS}), \
                mock.patch.object(H, "README_PATH", os.path.join(self.tmp.name, "none.md")):
            out, opened = H.post("en", FAKE_PASS, "1.1.1.1")
        self.assertFalse(opened)
        self.assertIn("not available on this server", out)

    def test_real_readme_renders(self):
        self.rp.stop()
        try:
            html = H.readme_html()
            self.assertIsNotNone(html)
            self.assertNotIn("<script", html)
        finally:
            self.rp.start()


ENV_LIKE = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]*[A-Z0-9]\b")
MONTHLY_COST = re.compile(r"\$\s?\d[\d.,]*[^.\n]{0,40}?(?:\b(?:a|per)\s+month|/\s*(?:mo\b|month)|mjesečno)|"
                          r"\d[\d.,]*\s?\$\s*(?:/\s*mj|mjesečno|a month|per month)|"
                          r"\b(?:monthly|mjesečn\w*)\b[^.\n]{0,40}?\$\s?\d", re.I)


class JudgesReadme(Base):
    """9.12. (finding F10): what /hackathon serves of README.md is for judges: no setting names (UPPER_SNAKE words that
    end in _KEY, _URL or _TOKEN, or that README.md names anywhere), no "Render", no "Helius", no dollar cost per month.
    The operator part stays in README.md on GitHub."""
    setUpClass = classmethod(Password.setUpClass.__func__)          # an empty store; README_PATH is the real file
    tearDownClass = classmethod(Password.tearDownClass.__func__)

    def served(self, lang):
        with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": FAKE_PASS}):   # the real README.md
            html, opened = H.post(lang, FAKE_PASS, f"7.7.7.{len(lang)}")
        self.assertTrue(opened)
        return html

    def test_the_served_text_names_no_setting_host_or_monthly_cost(self):
        with open(os.path.join(H.ROOT, "README.md"), encoding="utf-8") as f:
            whole = f.read()
        listed = set(ENV_LIKE.findall(whole))
        self.assertTrue({"LONGTAIL_CG_KEY", "HELIUS_API_KEY"} <= listed)   # the file itself still has them
        self.assertIn("Helius", whole)
        for lang in ("en", "hr"):
            for html in (self.served(lang), H.page(lang)):
                text = _text(_main(html))
                for name in ENV_LIKE.findall(text):
                    self.assertFalse(name.endswith(("_KEY", "_URL", "_TOKEN")), (lang, name))
                    self.assertNotIn(name, listed, (lang, name))
                self.assertIsNone(re.search(r"\bRender\b", text), lang)
                self.assertNotIn("Helius", text)
                self.assertIsNone(MONTHLY_COST.search(text), lang)
            self.assertIn("Graduation Survival Tracker", self.served(lang))   # the entry itself is there

    def test_the_cut_keeps_the_entry_and_drops_only_the_operator_parts(self):
        md = ("# Entry\n\nIntro.\n\n### Settings\n\n`SOME_KEY` is read.\n\n```\n# a shell comment\n```\n\n"
              "## The method\n\nKept.\n\n---\n\n" + H.README_CUT + "\n\n# Operator\n\nHelius, Render, $99 per month.\n")
        part = H.judges_part(md)
        self.assertIn("Intro.", part)
        self.assertIn("## The method", part)
        self.assertIn("Kept.", part)
        for gone in ("Settings", "SOME_KEY", "a shell comment", H.README_CUT, "Operator", "Helius", "---"):
            self.assertNotIn(gone, part)
        self.assertEqual(H.judges_part("plain text, no cut line"), "plain text, no cut line\n")
        self.assertIn("<h2>Entry</h2>", H.render_md(part))

    def test_monthly_cost_pattern(self):
        for bad in ("$49 per month", "about $3.24 a month", "$150/month", "monthly plan of $129", "$29 mjesečno",
                    "29 $ mjesečno"):
            self.assertIsNotNone(MONTHLY_COST.search(bad), bad)
        for ok in ("less than $500 was traded in a day", "calls used this month"):
            self.assertIsNone(MONTHLY_COST.search(ok), ok)


class Markdown(unittest.TestCase):
    def test_escapes_html_and_bad_links(self):
        md = ("# T <img src=x onerror=alert(1)>\n\n<script>alert(1)</script>\n\n"
              "[x](javascript:alert(1)) [y](https://e.com/a?b=1&c=\"2\") ![pic](docs/a.png)\n\n"
              "<!-- hidden note -->\n| a | b |\n|---|---|\n| <i>1</i> | `<x>` |\n\n```\n<b>code</b>\n```\n"
              "- **bold** item\n- second https://example.com/x\n\n1. one\n2. two\n\n> quote\n\n---\n")
        h = H.render_md(md)
        self.assertNotIn("<script", h)
        self.assertNotIn("<img", h)
        self.assertNotIn("<i>", h)
        self.assertNotIn("javascript:", h)
        self.assertNotIn("hidden note", h)
        self.assertIn("&lt;script&gt;", h)
        self.assertIn("<h2>T &lt;img src=x onerror=alert(1)&gt;</h2>", h)
        self.assertIn(f'<a href="{H.REPO_URL}/blob/main/docs/a.png"', h)
        self.assertIn("<table>", h)
        self.assertIn("<code>&lt;x&gt;</code>", h)
        self.assertIn("<pre><code>&lt;b&gt;code&lt;/b&gt;</code></pre>", h)
        self.assertIn("<strong>bold</strong>", h)
        self.assertIn('<a href="https://example.com/x"', h)
        self.assertEqual(h.count('href="https://example.com/x"'), 1)
        self.assertIn("<ol><li>one</li><li>two</li></ol>", h)
        self.assertIn("<blockquote>", h)
        self.assertIn("<hr>", h)
        self.assertNotIn('"2"', h.replace("&quot;2&quot;", ""))

    def test_link_text_is_not_linked_twice(self):
        h = H.render_md("[https://a.com/x](https://a.com/x)")
        self.assertEqual(h.count("<a "), 1)


class Menu(unittest.TestCase):
    def setUp(self):
        os.environ.pop("HACKATHON_MENU", None)

    def _hrefs(self, lang):
        from ui import sitenav
        return [h for _k, _l, _h, _d, rows in sitenav.menu(lang) for h, _n, _x in rows]

    def test_group_first_with_the_tracker_in_both_languages(self):
        # 9.12. (HK-STRANICE): "Hackathon (judges)" is the first group; the tracker moved into it from Market
        for lang in ("en", "hr"):
            hrefs = self._hrefs(lang)
            self.assertEqual(hrefs.index(H.PATHS[lang]), 0)
            self.assertEqual(hrefs.index(H.TRACKER[lang]), 1)
        from ui import sitenav
        self.assertIn(">Hackathon<span class=hkj> (judges)</span>", sitenav.nav("en"))
        self.assertIn("/hr/hackathon", sitenav.mobile("hr"))

    def test_switch_removes_it(self):
        with mock.patch.object(H, "MENU", False):
            self.assertNotIn("/hackathon", self._hrefs("en"))
            self.assertNotIn("/hr/hackathon", self._hrefs("hr"))
        with mock.patch.dict(os.environ, {"HACKATHON_MENU": "0"}):
            self.assertNotIn("/hackathon", self._hrefs("en"))

    def test_not_in_sitemap_or_robots(self):
        from ui import public
        public.drop_caches()
        sm = public.route("/sitemap.xml")[1].decode()
        rb = public.route("/robots.txt")[1].decode()
        self.assertNotIn("hackathon", sm)
        self.assertNotIn("hackathon", rb)


class Server(Base):
    """Through run_ui: status, X-Robots-Tag, no-store on the README answer, HEAD, the public path rule."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.db, counts={"pump.fun": 30, "letsbonk": 5, "bags": 5}, calls_days=3)
        os.environ.setdefault("DB_DIR", cls.tmp.name)
        import run_ui
        cls.run_ui = run_ui
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def _req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=60)
        headers = {"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {}
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data.decode("utf-8", "replace")

    def test_get_both_routes(self):
        for path in ("/hackathon", "/hr/hackathon"):
            st, hd, html = self._req("GET", path)
            self.assertEqual(st, 200, path)
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")   # 9.12. (HK-STRANICE)
            self.assertIn('<meta name=robots content="noindex,nofollow">', html)
            self.assertTrue(self.run_ui.PUBLIC_PATH.match(path))
            st, hd, body = self._req("HEAD", path)
            self.assertEqual((st, body), (200, ""))

    def test_post_wrong_and_right(self):
        with mock.patch.dict(os.environ, {"HACKATHON_README_PASS": FAKE_PASS}):
            st, hd, html = self._req("POST", "/hackathon", "p=wrong-value-5521")
            self.assertEqual(st, 200)
            self.assertNotIn("5521", html)
            self.assertIn("That password is not right.", html)
            st, hd, html = self._req("POST", "/hr/hackathon", "p=" + FAKE_PASS)
            self.assertEqual(st, 200)
            self.assertEqual(hd.get("Cache-Control"), "no-store")
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
            self.assertIn("class=hk-md", html)
            self.assertNotIn("Set-Cookie", hd)

    def test_tracker_routes_unchanged(self):
        for path in ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage"):
            st, hd, _html = self._req("GET", path)
            self.assertEqual(st, 200, path)
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, follow")


if __name__ == "__main__":
    unittest.main()
