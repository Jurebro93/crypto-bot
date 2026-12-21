"""The graduation data set, steps 2 and 3: the owner's pages under /prijave/skup, the public description behind the
switch PAKET_JAVNO, and the two additions to the prices page (ui/paketstr.py, run_ui.py, ui/cijene.py).

Offline, over HTTP against the real handler with a site host and an app host: four accounts (Ana basic, Ivan friend,
Marko admin, Jure admin and owner), a build made from the synthetic tracker of test_paket_gradnja_offline. No network.

    python3 -m unittest tests.test_paket_stranice_offline
"""
import importlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_ui  # noqa: E402
import test_paket_gradnja_offline as GT  # noqa: E402
from league import roles  # noqa: E402
from longtail import lt2  # noqa: E402
from paket import gradnja as G  # noqa: E402
from trade import settings  # noqa: E402
from ui import cijene, i18n, paketstr as S  # noqa: E402

SITE, APP = "memesonar.test", "app.memesonar.test"
PUBLIC = ("/data-package", "/hr/skup-podataka", "/data-package/sample.csv")
ADDRESS = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


def visible(html):
    return re.sub(r"\s+", " ", re.sub(r"(?s)<style>.*?</style>|<script.*?</script>|<[^>]+>", " ", html))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from kol import store as kstore
        from league import store as lstore
        cls.kstore, cls.lstore = kstore, lstore
        cls.old_env = dict(os.environ)
        cls.tmp = tempfile.mkdtemp()
        cls.old_db = (settings.DB, lstore.DB, kstore.DB)
        settings.DB, lstore.DB = os.path.join(cls.tmp, "trade.db"), os.path.join(cls.tmp, "league.db")
        kstore.DB = os.path.join(cls.tmp, "kol.db")
        cls.track = os.path.join(cls.tmp, "tracker")
        os.makedirs(cls.track)
        cls.t = GT.make_tracker(cls.track)
        for k in ("PAKET_JAVNO", "PAKET_GRADI"):
            os.environ.pop(k, None)
        os.environ.update(DATA_DIR=cls.tmp, UI_USERS="Ana,Ivan,Marko,Jure", UI_PASS_ANA="anapw", UI_PASS_IVAN="ivanpw",
                          UI_PASS_MARKO="markopw", UI_PASS_JURE="jurepw", TRADE_OWNER="Jure", UI_ADMINS="Jure,Marko",
                          UI_SNAP_DIR=os.path.join(cls.tmp, "snap"), KOL_DB=os.path.join(cls.tmp, "kol.db"),
                          LONGTAIL_DB=cls.t["db"], SITE_URL=f"https://{SITE}", APP_URL=f"https://{APP}",
                          RENDER_EXTERNAL_URL=f"https://{SITE}", GA4_ID="", GA4_MEASUREMENT_ID="", GTM_ID="")
        roles.reset_cache()
        importlib.reload(run_ui)
        roles.set_role("Ivan", "prijatelj", "Jure")
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.who = {n: cls.login(n, pw) for n, pw in (("Ana", "anapw"), ("Ivan", "ivanpw"), ("Marko", "markopw"),
                                                     ("Jure", "jurepw"))}
        cls.out = os.path.join(cls.tmp, "paket")
        cls.state = G.build(now=GT.NOW, base=cls.out, db=cls.t["db"], log=lambda _s: None)
        cls.keep = os.path.join(cls.tmp, "paket-keep")

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        settings.DB, cls.lstore.DB, cls.kstore.DB = cls.old_db
        os.environ.clear()
        os.environ.update(cls.old_env)
        roles.reset_cache()
        importlib.reload(run_ui)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def _open(req):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            return urllib.request.build_opener(NoRedirect).open(req, timeout=60)
        except urllib.error.HTTPError as e:
            return e

    @classmethod
    def login(cls, name, pw):
        body = urllib.parse.urlencode({"name": name, "pw": pw, "next": "/"}).encode()
        r = cls._open(urllib.request.Request(cls.base + "/prijava", data=body,
                                             headers={"Origin": f"https://{APP}", "Host": APP}))
        return r.headers["Set-Cookie"].split(";")[0]

    def get(self, path, name=None, host=APP, cookie=""):
        """(status, headers, body bytes) of a GET with the given Host; name: one of the four signed-in accounts."""
        hdr = {"Host": host}
        c = "; ".join(x for x in (self.who[name] if name else "", cookie) if x)
        if c:
            hdr["Cookie"] = c
        r = self._open(urllib.request.Request(self.base + path, headers=hdr))
        return r.code, r.headers, r.read()

    def javno(self, on=True):
        return mock.patch.dict(os.environ, {"PAKET_JAVNO": "1" if on else "0"})

    def no_build(self):
        """The build moved away for the length of a test."""
        os.rename(self.out, self.keep)
        self.addCleanup(lambda: os.path.isdir(self.keep) and os.rename(self.keep, self.out))

    def setUp(self):
        fresh = mock.patch.object(S, "_limiter", None)
        fresh.start()
        self.addCleanup(fresh.stop)


class Owner(Server):
    URLS = ("/prijave/skup", "/prijave/skup/README.txt", "/prijave/skup/pregled?lang=en")

    def test_only_the_owner(self):
        for path in self.URLS:
            code, _h, body = self.get(path)
            self.assertEqual(code, 401, path)                                  # a visitor: the login form
            self.assertIn(b"name=pw", body)
            for name in ("Ana", "Ivan", "Marko"):                              # basic, friend, an admin who is not the owner
                code, h, body = self.get(path, name)
                self.assertEqual(code, 403, (path, name))
                self.assertNotIn(self.state["version"].encode(), body)
                self.assertNotIn(b"MemeSonar graduation data set", body)
                self.assertNotIn("Content-Disposition", h)
        with self.javno(True):                                                 # the public switch opens nothing here
            self.assertEqual(self.get("/prijave/skup/graduations.csv.gz", "Marko")[0], 403)
            self.assertEqual(self.get("/prijave/skup/graduations.csv.gz")[0], 401)

    def test_status_page(self):
        code, h, body = self.get("/prijave/skup", "Jure")
        text = body.decode("utf-8")
        self.assertEqual(code, 200)
        self.assertEqual(h["Cache-Control"], "no-store")
        self.assertEqual(h["X-Robots-Tag"], "noindex, nofollow")
        self.assertIn("<h1>Skup podataka o bondanju</h1>", text)
        self.assertIn("Ne šalji kupcu dok ne potvrdimo uvjete CoinGecka.", text)
        self.assertIn(f"Verzija <b>{self.state['version']}</b>", text)
        self.assertIn("Javni opis je <b>isključen</b>", text)
        for name in G.FILES:
            self.assertIn(f"href='/prijave/skup/{name}'", text)
        self.assertIn("href='/prijave/skup/pregled?lang=hr'", text)
        self.assertIn(S.num(self.state["counts"]["all"], "hr"), text)
        self.assertIsNone(ADDRESS.search(visible(text)))
        with self.javno(True):
            self.assertIn("Javni opis je <b>uključen</b>", self.get("/prijave/skup", "Jure")[2].decode("utf-8"))
        link = self.get("/prijave", "Jure")[2].decode("utf-8")
        self.assertIn("<a href='/prijave/skup'>Skup podataka o bondanju: stanje i preuzimanje</a>", link)

    def test_files_are_streamed_with_the_right_bytes(self):
        for name in G.FILES:
            code, h, body = self.get(f"/prijave/skup/{name}", "Jure")
            with open(os.path.join(self.out, name), "rb") as f:
                want = f.read()
            self.assertEqual((code, body), (200, want), name)
            self.assertEqual(h["Cache-Control"], "no-store")
            self.assertEqual(h["X-Robots-Tag"], "noindex, nofollow")
            self.assertEqual(h["Content-Length"], str(len(want)))
            self.assertEqual(h["Content-Disposition"], f'attachment; filename="{name}"')
            self.assertIsNone(h.get("Content-Encoding"))
            self.assertEqual(h["Content-Type"], S.CTYPE[name])

    def test_any_other_name_is_404(self):
        for name in (G.STATE, G.SECRET, "nesto.csv", "graduations.csv", "../survival.db", "..%2Ftajna", "pregled/x",
                     "README.txt/", ""):
            code, h, body = self.get(f"/prijave/skup/{name}", "Jure")
            self.assertIn(code, (404, 301), name)                              # 301: the site-wide trailing-slash rule
            if code == 404:
                self.assertNotIn("Content-Disposition", h)
            with open(os.path.join(self.out, G.SECRET), "rb") as f:
                self.assertNotIn(f.read(), body)

    def test_pages_read_only_the_state_file(self):
        with mock.patch.object(sqlite3, "connect", side_effect=AssertionError("a page opened a database")), \
                mock.patch.object(lt2, "fates", side_effect=AssertionError("a page computed fates")), \
                mock.patch.dict(os.environ, {"PAKET_JAVNO": "1"}):
            title, body = S.owner_page()
            self.assertIn(self.state["version"], body)
            self.assertEqual(S.owner_answer("/prijave/skup/pregled", {"lang": "en"})[0], "html")
            self.assertEqual(S.public_answer("/data-package", "1.2.3.4")[0], 200)
            self.assertEqual(S.public_answer("/data-package/sample.csv", "1.2.3.4")[0], 200)
            self.assertTrue(S.pricing_line("en"))

    def test_no_build_yet(self):
        self.no_build()
        code, _h, body = self.get("/prijave/skup", "Jure")
        self.assertEqual(code, 200)
        self.assertIn("Skup još nije izrađen.", body.decode("utf-8"))
        self.assertNotIn("graduations.csv.gz", body.decode("utf-8"))
        for path in ("/prijave/skup/README.txt", "/prijave/skup/pregled?lang=hr", "/prijave/skup/sample.csv"):
            self.assertEqual(self.get(path, "Jure")[0], 404, path)

    def test_never_run_through_the_translator(self):
        with mock.patch.object(i18n, "translate", side_effect=AssertionError("translated")):
            for path in ("/prijave/skup", "/prijave/skup/pregled?lang=hr", "/prijave/skup/nema"):
                code, _h, body = self.get(path, "Jure", cookie=f"{i18n.COOKIE}=en")
                self.assertIn(code, (200, 404), path)
            self.assertEqual(self.get("/prijave/skup", "Marko", cookie=f"{i18n.COOKIE}=en")[0], 403)
        body = self.get("/prijave/skup", "Jure", cookie=f"{i18n.COOKIE}=en")[2].decode("utf-8")
        self.assertIn("Ne šalji kupcu dok ne potvrdimo uvjete CoinGecka.", body)

    def test_no_post_and_no_new_role_entry(self):
        self.assertEqual(roles.deny_get("/prijave/skup", "osnovni"), "admin")
        self.assertEqual(roles.deny_get("/prijave/skup/README.txt", "prijatelj"), "admin")
        self.assertNotIn("/prijave/skup", roles.PAGES)
        r = self._open(urllib.request.Request(self.base + "/prijave/skup", data=b"x=1", method="POST",
                                              headers={"Host": APP, "Cookie": self.who["Jure"], "Origin": f"https://{APP}"}))
        self.assertNotEqual(r.code, 200)


class SwitchOff(Server):
    """PAKET_JAVNO off (unset, "0", or anything but "1"): every public address answers as it did before."""

    def twin(self, path):
        """An address of the same shape that this feature never knew."""
        return path.replace("data-package", "data-packagx").replace("skup-podataka", "skup-podatakx")

    def same(self, a, b, host):
        ca, ha, ba = self.get(a, host=host)
        cb, hb, bb = self.get(b, host=host)
        self.assertEqual(ca, cb, (a, host))
        self.assertEqual((ha.get("Location") or "").replace(self.twin(a), a), ha.get("Location") or "")
        self.assertEqual(ha.get("Location"), (hb.get("Location") or "").replace(self.twin(a), a) or None)
        self.assertEqual(ha.get("X-Robots-Tag"), hb.get("X-Robots-Tag"))
        self.assertEqual(ba.replace(a.encode(), b"@"), bb.replace(b.encode(), b"@"), (a, host))
        return ca, ha, ba

    def test_the_three_addresses_answer_as_unknown_ones(self):
        self.assertFalse(S.javno_on())
        for value in (None, "0", "", "true", "yes", "on"):
            env = {} if value is None else {"PAKET_JAVNO": value}
            with mock.patch.dict(os.environ, env):
                self.assertFalse(S.javno_on(), value)
                for host in (SITE, APP):
                    for path in PUBLIC:
                        self.same(path, self.twin(path), host)
        # what "as before" is, spelled out: the English paths are app paths (the site sends them to the app, the app
        # shows the login); the Croatian one is an unknown address of the public site
        code, h, _b = self.get("/data-package", host=SITE)
        self.assertEqual((code, h["Location"]), (301, f"https://{APP}/data-package"))
        code, h, _b = self.get("/data-package/sample.csv", host=SITE)
        self.assertEqual((code, h["Location"]), (301, f"https://{APP}/data-package/sample.csv"))
        self.assertEqual(self.get("/data-package", host=APP)[0], 401)
        # (the brief expected the public 404 here; the code of origin/main answers an unknown /hr/... address of a
        # logged-out visitor with the login form, 401, and that is what stays)
        code, h, body = self.get("/hr/skup-podataka", host=SITE)
        self.assertEqual(code, 401)
        self.assertIn(b"name=pw", body)
        code, h, _b = self.get("/hr/skup-podataka", host=APP)
        self.assertEqual((code, h["Location"]), (301, f"https://{SITE}/hr/skup-podataka"))

    def test_prices_page_is_untouched(self):
        with mock.patch.object(cijene, "_paket", return_value=None):           # the page as it was before this feature
            want = {p: self.get(p, host=SITE) for p in ("/pricing", "/hr/cijene")}
        for value in (None, "0"):
            with mock.patch.dict(os.environ, {} if value is None else {"PAKET_JAVNO": value}):
                for path, (code, h, body) in want.items():
                    for q in ("", "?interest=licenca", "?interest=kol"):
                        c2, h2, b2 = self.get(path + q, host=SITE)
                        self.assertEqual((c2, b2), (code, body), (path, q, value))
                        self.assertEqual(h2.get("X-Robots-Tag"), h.get("X-Robots-Tag"))
                        self.assertNotIn(b"data-package", b2)
                        self.assertNotIn(b"skup-podataka", b2)
                        self.assertIn(b"<option value=api_starter selected>", b2)

    def test_sitemap_and_robots_never_change(self):
        got = {}
        for on in (False, True):
            with self.javno(on):
                got[on] = [self.get(p, host=SITE)[2] for p in ("/sitemap.xml", "/robots.txt")]
        self.assertEqual(got[False], got[True])
        for body in got[True]:
            self.assertNotIn(b"data-package", body)
            self.assertNotIn(b"skup-podataka", body)
        self.assertNotIn("PAKET", "".join(run_ui.PUBLIC_PATH.pattern))
        self.assertIsNone(run_ui.PUBLIC_PATH.match("/data-package"))


class SwitchOn(Server):
    def test_pages_on_the_site_host(self):
        with self.javno():
            for path, lang in (("/data-package", "en"), ("/hr/skup-podataka", "hr")):
                code, h, body = self.get(path, host=SITE)
                html = body.decode("utf-8")
                self.assertEqual(code, 200, path)
                self.assertEqual(h["X-Robots-Tag"], "noindex, follow")
                self.assertIn('<meta name=robots content="noindex,follow">', html)
                self.assertIn(f"<html lang={lang}>", html)
                self.assertEqual(html.count("<h1"), 1)
                self.assertIn(f"<h1>{S.T[lang]['title']}</h1>", html)
                self.assertIn(f'<link rel=canonical href="https://{SITE}{path}">', html)
                self.assertIn(f'hreflang=en href="https://{SITE}/data-package"', html)
                self.assertIn(f'hreflang=hr href="https://{SITE}/hr/skup-podataka"', html)
                self.assertNotIn("Set-Cookie", h)
            code, h, body = self.get("/data-package/sample.csv", host=SITE)
            with open(os.path.join(self.out, G.SAMPLE), "rb") as f:
                self.assertEqual((code, body), (200, f.read()))
            self.assertEqual(h["X-Robots-Tag"], "noindex, nofollow")
            self.assertTrue(h["Content-Type"].startswith("text/csv"))
            self.assertEqual(h["Cache-Control"], "no-store")

    def test_the_app_host_sends_to_the_site(self):
        with self.javno():
            for path in PUBLIC:
                for name in (None, "Jure"):
                    code, h, _b = self.get(path + "?a=1", name, host=APP)
                    self.assertEqual((code, h["Location"]), (301, f"https://{SITE}{path}?a=1"), path)
            code, h, _b = self.get("/data-package", host="memesonar.onrender.com")
            self.assertEqual((code, h["Location"]), (301, f"https://{SITE}/data-package"))

    def test_without_a_build_everything_is_404_and_the_prices_page_has_no_link(self):
        self.no_build()
        with self.javno():
            for path in PUBLIC:
                code, h, body = self.get(path, host=SITE)
                self.assertEqual(code, 404, path)
                self.assertIn(b"<h1>404</h1>", body)
            with mock.patch.object(cijene, "_paket", return_value=None):
                want = self.get("/pricing", host=SITE)[2]
            for q in ("", "?interest=licenca"):
                self.assertEqual(self.get("/pricing" + q, host=SITE)[2], want)

    def test_prices_page_link_and_preset_only_with_switch_and_build(self):
        self.assertEqual(cijene.T["en"]["b2b"][cijene.LICENCE_CARD][0], "Data licence")
        self.assertEqual(cijene.T["hr"]["b2b"][cijene.LICENCE_CARD][0], "Licenca podataka")
        with mock.patch.object(cijene, "_paket", return_value=None):
            plain = {p: self.get(p, host=SITE)[2].decode("utf-8") for p in ("/pricing", "/hr/cijene")}
        with self.javno():
            for path, to, text in (("/pricing", "/data-package", "See what is in the graduation data package"),
                                   ("/hr/cijene", "/hr/skup-podataka", "Pogledajte što sadrži skup podataka o bondanju")):
                html = self.get(path, host=SITE)[2].decode("utf-8")
                line = f"<a href={to} style='display:block;margin-top:8px;font-size:14px'>{text}</a>"
                self.assertEqual(html.count(line), 1)
                self.assertEqual(html.replace(line, ""), plain[path])           # one line added, nothing else
                card = html[:html.index(line)].rsplit("<div>", 1)[1]
                self.assertIn(cijene.T["en" if path == "/pricing" else "hr"]["b2b"][3][0], card)
                picked = self.get(path + "?interest=licenca", host=SITE)[2].decode("utf-8")
                self.assertIn("<option value=licenca selected>", picked)
                self.assertNotIn("<option value=api_starter selected>", picked)
                self.assertEqual(picked.replace("<option value=licenca selected>", "<option value=licenca>")
                                 .replace("<option value=api_starter>", "<option value=api_starter selected>"), html)
                for bad in ("?interest=nesto", "?interest=", "?interest=%3Cscript%3E"):
                    self.assertEqual(self.get(path + bad, host=SITE)[2].decode("utf-8"), html, bad)
            self.assertEqual(self.get("/pricing", host=SITE)[1].get("X-Robots-Tag"), None)   # still indexable

    def test_ask_button_leads_to_the_form_with_the_licence_chosen(self):
        with self.javno():
            en = self.get("/data-package", host=SITE)[2].decode("utf-8")
            hr = self.get("/hr/skup-podataka", host=SITE)[2].decode("utf-8")
            self.assertIn('href="/pricing?interest=licenca#b2b-forma"', en)
            self.assertIn('href="/hr/cijene?interest=licenca#b2b-forma"', hr)
            self.assertIn("id=b2b-forma", self.get("/pricing?interest=licenca", host=SITE)[2].decode("utf-8"))
            self.assertIn("href=/data-package/sample.csv download", en)
            self.assertIn("href=/data-package/sample.csv download", hr)
            self.assertIn("href=/graduation-survival#method", en)
            self.assertIn("href=/hr/prezivljavanje-nakon-bondanja#method", hr)

    def test_preview_equals_the_public_page(self):
        with self.javno():
            pub = {lang: self.get(path, host=SITE)[2] for lang, path in (("en", "/data-package"), ("hr", "/hr/skup-podataka"))}
        for lang in ("en", "hr"):                                              # the preview needs no switch
            code, h, body = self.get(f"/prijave/skup/pregled?lang={lang}", "Jure")
            self.assertEqual((code, body), (200, pub[lang]), lang)
            self.assertEqual(h["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(self.get("/prijave/skup/pregled", "Jure")[2], pub["hr"])

    def test_sample_limit_per_visitor(self):
        with self.javno(), mock.patch.object(S, "SAMPLE_LIMIT", 3):
            codes = [self.get("/data-package/sample.csv", host=SITE)[0] for _ in range(5)]
            self.assertEqual(codes, [200, 200, 200, 429, 429])
            self.assertEqual(self.get("/data-package", host=SITE)[0], 200)      # the page itself is not limited


class Text(Server):
    """The description's words: from the state file only, the same blocks in both languages."""

    def test_same_blocks_in_both_languages(self):
        en, hr = S.body("en", self.state), S.body("hr", self.state)
        for tag in ("<h1", "<h2", "<p class=t>", "<div class=dp-tiles>", "<details>", "<tr>", "<th scope=col>", "class='btn",
                    "<p class=dp-src>", "<a "):
            self.assertEqual(en.count(tag), hr.count(tag), tag)
            self.assertGreater(en.count(tag), 0, tag)
        self.assertEqual(en.count("<h2"), 2)
        self.assertEqual(en.count("<tr>"), 1 + len(self.state["months"]))
        self.assertIn("<details><summary>Show month by month</summary>", en)     # closed by default
        self.assertNotIn("<details open", en)
        main = en.split("</style>", 1)[1]
        order = [main.index(x) for x in ("<h1", "dp-tiles", "dp-cta", "What is in it", "What it is good for, and what not",
                                       "<details>", "see the tracker", "CoinGecko on-chain API", "Not financial advice")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(set(S.T["en"]), set(S.T["hr"]))
        for lang, html in (("en", en), ("hr", hr)):
            text = visible(html)
            self.assertNotIn("—", text)
            self.assertNotRegex(text, r"(?i)\bbuy now\b|\bkupi\b|guarantee|zajamč")
            self.assertIn(S.T[lang]["foot"], text)

    def test_numbers_come_from_the_state_with_their_period(self):
        c = self.state["counts"]
        for lang in ("en", "hr"):
            text = visible(S.body(lang, self.state))
            for n in (c["all"], c["creator_known"], c["first_buyers_known"], c["tracked"], c["tracked_7d"], c["later"],
                      c["all"] - c["creator_known"], c["all"] - c["first_buyers_known"], *c["busiest_buyers"]):
                self.assertIn(S.num(n, lang), text, (lang, n))
            since = S.day_text(c["tracked_since"], lang)
            self.assertGreaterEqual(text.count(since), 3)                       # tile, period line, survival paragraph
            self.assertIn(S.span_text(c["tracked_since"], c["tracked_to"], lang), text)
            self.assertIn(S.day_text(c["later_from"], lang), text)
            self.assertIn(S.month_text(c["later_to"], lang), text)
            self.assertIn(self.state["version"], text)
            self.assertIn(S.day_text(c["capture"]["since"], lang), text)
            self.assertIn(S.pct(c["capture"]["missed_live"], lang), text)
            self.assertIn(S.num(c["capture"]["hours"], lang), text)
            # no survival percentage on this page: the one percent sign is the capture figure
            self.assertEqual(text.count("%"), 1)
        changed = json.loads(json.dumps(self.state))
        changed["counts"]["all"] = 987654
        self.assertIn("987,654", visible(S.body("en", changed)))
        self.assertIn("987.654", visible(S.body("hr", changed)))

    def test_no_wallet_on_the_page(self):
        with self.javno():
            for path in ("/data-package", "/hr/skup-podataka"):
                html = self.get(path, host=SITE)[2].decode("utf-8")
                for w in self.t["wallets"]:
                    self.assertNotIn(w, html)
                self.assertIsNone(ADDRESS.search(visible(html)), path)
                self.assertNotRegex(html, r"\bw_[0-9a-f]{12}\b")                # not even an id: counts only
                self.assertNotIn(self.state["ids"], html)

    def test_the_bracketed_clause_follows_the_measured_shares(self):
        why_en, why_hr = S.T["en"]["other_why"], S.T["hr"]["other_why"]
        self.assertTrue(S.more_alive_later(self.state))
        self.assertIn(why_en, visible(S.body("en", self.state)))
        self.assertIn(why_hr, visible(S.body("hr", self.state)))
        for later, tracked in ((0.02, 0.03), (0.03, 0.03), (None, 0.03), (0.4, None)):
            st = json.loads(json.dumps(self.state))
            st["counts"]["alive_7d"].update(later=later, tracked=tracked)
            self.assertFalse(S.more_alive_later(st))
            en, hr = visible(S.body("en", st)), visible(S.body("hr", st))
            self.assertNotIn("look alive", en)
            self.assertNotIn("izgleda živo", hr)
            self.assertIn("found later. Do not measure survival on that part.", en)
            self.assertIn("pronađeno je naknadno. Na tom dijelu ne mjerite preživljavanje.", hr)
        # the shares themselves are never printed
        a = self.state["counts"]["alive_7d"]
        for lang in ("en", "hr"):
            text = visible(S.body(lang, self.state))
            self.assertNotIn(S.pct(a["later"], lang), text)

    def test_optional_paragraphs(self):
        st = json.loads(json.dumps(self.state))
        del st["counts"]["capture"]
        st["counts"]["busiest_buyers"] = [5]
        st["counts"]["launchpads"] = {"pump.fun": 10}
        st["counts"]["later"] = 0
        en = visible(S.body("en", st))
        for gone in ("In a check of", "One wallet is among", "Other launchpads", "found later"):
            self.assertNotIn(gone, en)
        self.assertIn("This is not every graduation.", en)
        self.assertIn(G.LOWER_BOUND, en)
        self.assertEqual(en.count("%"), 0)

    def test_formats(self):
        self.assertEqual(S.span_text("2026-12-02", "2026-12-21", "en"), "2 to 21 Dec 2026")
        self.assertEqual(S.span_text("2026-12-02", "2026-12-21", "hr"), "2. do 21. 12. 2026.")
        self.assertEqual(S.span_text("2026-11-30", "2026-12-21", "en"), "30 Nov 2026 to 21 Dec 2026")
        self.assertEqual((S.day_text("2025-03-20", "en"), S.day_text("2025-03-20", "hr")), ("20 Mar 2025", "20. 3. 2025."))
        self.assertEqual((S.month_text("2026-11", "en"), S.month_text("2026-11", "hr")), ("Nov 2026", "11. 2026."))
        self.assertEqual((S.num(16132, "en"), S.num(16132, "hr")), ("16,132", "16.132"))
        self.assertEqual((S.about(1.5, "en"), S.about(115.2, "hr"), S.about(0.4, "hr")), ("2", "115", "0,4"))
        self.assertEqual((S.dec(1234.5, "en"), S.dec(1234.5, "hr")), ("1,234.5", "1.234,5"))
        self.assertEqual((S.pct(0.4532, "en"), S.pct(0.4532, "hr")), ("45%", "45 %"))
        st = json.loads(json.dumps(self.state))
        st["counts"].update(tracked=5759, tracked_since="2026-12-02", tracked_to="2026-12-21", later=10373,
                            later_from="2025-03-20", later_to="2026-11-30", later_per_day_min=1.5, later_per_day_max=115.0)
        st["version"] = "2026-12-22"
        self.assertEqual(S.period_line(st, "en"), "5,759 tracked from the first hour (2 to 21 Dec 2026). 10,373 found "
                         "later, from 20 Mar 2025 to Nov 2026, between 2 and 115 a day. Version 2026-12-22.")
        self.assertEqual(S.period_line(st, "hr"), "5.759 praćeno od prvog sata (2. do 21. 12. 2026.). 10.373 pronađeno "
                         "naknadno, od 20. 3. 2025. do 11. 2026., između 2 i 115 dnevno. Verzija 2026-12-22.")


if __name__ == "__main__":
    unittest.main()
