"""The judges' cluster is retired (22.12.2026; owner: "makni stranicu za suce"), offline: every old address leads to the
tracker or the API usage page in its language (302, query kept, every host, no login), the README form answers 303
without looking at the password, analysis.json is 410, and no public page names the hackathon or links to it."""
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_ltcheck_offline import wait_for_tracker  # noqa: E402
from tests.test_longtailui_offline import NOW, build_db  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from ui import ltcheck as C  # noqa: E402

EN, HR = "/graduation-survival", "/hr/prezivljavanje-nakon-bondanja"
OLD = {   # old address -> where it leads
    "/hackathon": EN, "/hackathon/what-to-do": EN, "/hackathon/winners": EN, "/hackathon/winners/some-token-1": EN,
    "/hackathon/wallets": EN, "/hackathon/no-such-page": EN, "/hackathon/a/b/c": EN,
    "/hackathon/coingecko": "/graduation-survival/api-usage",
    "/hr/hackathon": HR, "/hr/hackathon/sto-sada": HR, "/hr/hackathon/pobjednici": HR,
    "/hr/hackathon/pobjednici/some-token-1": HR, "/hr/hackathon/novcanici": HR, "/hr/hackathon/nema-je": HR,
    "/hr/hackathon/coingecko": HR + "#method",
}
WORDS = re.compile(r"hackathon|judges|za suce|\bsuci\b|long tail", re.I)


class Redirects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(cls.tmp.name, "none", "survival.db"),
                                               "HACKATHON_README_PASS": "test-only-not-real"})
        cls.env.start()
        os.environ.setdefault("DB_DIR", cls.tmp.name)
        import run_ui
        cls.run_ui = run_ui
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.env.stop()
        cls.tmp.cleanup()

    def req(self, method, path, body=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=60)
        headers = {"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {}
        if host:
            headers["Host"] = host
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def test_every_old_address(self):
        for path, to in OLD.items():
            for p in (path, path + "/"):
                for method in ("GET", "HEAD"):
                    st, hd, body = self.req(method, p)
                    self.assertEqual((st, hd.get("Location"), body), (302, to, b""), (method, p))
                    self.assertNotIn("Set-Cookie", hd)

    def test_the_query_is_kept(self):
        self.assertEqual(self.req("GET", "/hackathon/winners?utm_source=x&a=1")[1]["Location"], EN + "?utm_source=x&a=1")
        self.assertEqual(self.req("GET", "/hr/hackathon/coingecko?a=1")[1]["Location"], HR + "?a=1#method")

    def test_targets_answer_and_have_the_anchor(self):
        for to in sorted(set(OLD.values())):
            st, hd, body = self.req("GET", to.partition("#")[0])
            self.assertEqual(st, 200, to)
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, follow")
            if "#" in to:
                self.assertIn(b"id=method ", body)

    def test_on_the_site_and_on_the_app_host_without_a_login(self):
        R = self.run_ui
        with mock.patch.object(R, "SITE_URL", "https://site.test"), mock.patch.object(R, "APP_URL", "https://app.site.test"), \
                mock.patch.object(R, "AUTH", True):
            for host in ("site.test", "app.site.test"):
                for path, to in OLD.items():
                    st, hd, _b = self.req("GET", path, host=host)
                    self.assertEqual((st, hd.get("Location")), (302, to), (host, path))
                st, hd, _b = self.req("POST", "/hackathon", "p=x", host=host)
                self.assertEqual((st, hd.get("Location")), (303, EN), host)
                self.assertEqual(self.req("GET", "/hackathon/analysis.json", host=host)[0], 410)

    def test_the_readme_form_is_a_303_and_the_password_is_never_looked_at(self):
        from ui import hackathon
        with mock.patch.object(hackathon, "post", side_effect=AssertionError("the form is gone")):
            for path, to in (("/hackathon", EN), ("/hr/hackathon", HR), ("/hackathon/", EN)):
                for typed in ("p=test-only-not-real", "p=wrong"):   # the right one opens nothing either
                    st, hd, body = self.req("POST", path, typed)
                    self.assertEqual((st, hd.get("Location"), body), (303, to, b""), path)
                    self.assertNotIn("Set-Cookie", hd)

    def test_a_bad_content_length_still_gets_an_answer(self):
        for bad in ("abc", "-1"):
            c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=20)
            c.putrequest("POST", "/hackathon")
            c.putheader("Content-Length", bad)
            c.endheaders()
            self.assertEqual(c.getresponse().status, 303, bad)
            c.close()

    def test_analysis_json_is_gone(self):
        for path in ("/hackathon/analysis.json", "/hackathon/analysis.json/", "/hackathon/analysis.json?a=1"):
            st, hd, body = self.req("GET", path)
            self.assertEqual(st, 410, path)
            self.assertEqual(json.loads(body), {"error": "gone"})
            self.assertTrue(hd["Content-Type"].startswith("application/json"))
            self.assertIn("noindex", hd["X-Robots-Tag"])
            self.assertNotIn("Location", hd)
        st, _hd, body = self.req("HEAD", "/hackathon/analysis.json")
        self.assertEqual((st, body), (410, b""))

    def test_only_the_cluster(self):
        for path in ("/", "/hr", "/hackathonx", "/hackathon-x/y", "/hr/hackathonx", "/en/hackathon", "/x/hackathon", EN, HR,
                     "/graduation-survival/check", ""):
            self.assertIsNone(self.run_ui.hackathon_redirect(path), path)
        a, b = self.req("GET", "/hackathonx"), self.req("GET", "/nothing-like-this")
        self.assertEqual(a[0], b[0])                                       # like any unknown address
        self.assertNotIn(a[1].get("Location"), (EN, HR))

    def test_the_cluster_modules_are_not_loaded_for_a_redirect(self):
        with mock.patch.dict(sys.modules, {"ui.hackathon": None, "ui.hkpages": None, "ui.hkbar": None}):
            self.assertEqual(self.req("GET", "/hackathon/winners")[0], 302)
            self.assertEqual(self.req("POST", "/hr/hackathon", "p=x")[0], 303)


class NoTraceLeft(unittest.TestCase):
    """The words are nowhere in the source of the public pages (text, links, styles, comments)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.db)

    @classmethod
    def tearDownClass(cls):
        wait_for_tracker()
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db, "KOL_DB": os.path.join(self.tmp.name, "kol.db"),
                                                "HACKATHON_MENU": "1"})
        self.env.start()
        L.drop_cache()

    def tearDown(self):
        self.env.stop()
        L.drop_cache()

    def clean(self, html, name):
        self.assertGreater(len(html), 1000, name)
        m = WORDS.search(html)
        self.assertIsNone(m, (name, m and html[max(0, m.start() - 80):m.end() + 80]))

    def test_tracker_api_page_and_check(self):
        for lang in ("en", "hr"):
            self.clean(L.survival_page(lang, now=NOW), lang)
            code, body = C.handle("GET", C.PATHS[lang], {}, None, "127.0.0.1", "UA", lang)
            self.assertEqual(code, 200)
            self.clean(body.decode(), lang)
        self.clean(L.api_page("en"), "api")

    def test_home_pages_and_the_frame_of_the_others(self):
        from ui import landing, public
        for lang in ("en", "hr"):
            self.clean(landing.page_html({}, lang=lang), lang)
        for path in ("/glossary", "/hr/rjecnik", "/macro-situation", "/hr/makro-situacija"):
            r = public.route(path)
            if r and r[0] == 200:
                self.clean(r[1].decode(), path)
        public.drop_caches()

    def test_the_check_links_no_rules(self):
        from longtail import check as K
        for lang in ("en", "hr"):
            self.assertNotIn("fb_link", K.T[lang])
        self.assertEqual(set(K.T["en"]), set(K.T["hr"]))

    def test_sitemap_and_robots_never_knew_it(self):
        from ui import public
        public.drop_caches()
        for path in ("/sitemap.xml", "/robots.txt"):
            self.assertNotIn(b"hackathon", public.route(path)[1])


if __name__ == "__main__":
    unittest.main()
