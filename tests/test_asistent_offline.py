"""The assistant's key (ui/asistent, run_ui._asistent_gate): what it opens, what it never opens. A real server on
127.0.0.1, no other network. The walk over ALL routes reads them from the source, so a route added later is in it."""
import ast
import contextlib
import glob
import hashlib
import http.client
import importlib
import io
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from league import members, profiles, roles, store  # noqa: E402
from ui import asistent as asi, landing  # noqa: E402

KEY = "k" * 20 + "0123456789abcdefghij"
SHA = hashlib.sha256(KEY.encode()).hexdigest()
MINT = "So11111111111111111111111111111111111111112"
OLD_DB = store.DB
PAGES = ["/" + p for p in ("tokens wallets kol market trziste racun vodic novo pojmovnik trazi telegram-kanali ekipe "
                           "strategije provjera-ruga dugorocno osobe bnb bnb/tokeni usage analitika criteria izvjestaj "
                           "outputs zahtjevi korisnici api api/izbornik api/trazi api/pojam kol-makro vise/sustav "
                           "stanje tocnost novcanici-admin tjedni-pregled prijave").split()]


def walk_paths(tree, names=None):
    """Every string that looks like an address, in the whole tree or in the functions `names`."""
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names] if names else [tree]
    return {c.value for n in nodes for c in ast.walk(n)
            if isinstance(c, ast.Constant) and isinstance(c.value, str) and re.fullmatch(r"/[^\s<>\"'()\\]*", c.value)}


def post_routes():
    """All addresses a form or the router knows: run_ui.py, league/roles.POSTS, every string and form action of ui/."""
    out = {p for p, _r in roles.POSTS}
    for f in [os.path.join(ROOT, "run_ui.py"), *glob.glob(os.path.join(ROOT, "ui", "*.py")),
              *glob.glob(os.path.join(ROOT, "makroinf", "*.py"))]:
        with open(f, encoding="utf-8") as h:
            src = h.read()
        out |= walk_paths(ast.parse(src))
        out |= set(re.findall(r"action=[\\\"']*(/[^\s\"'>\\]*)", re.sub(r"\{[^{}\n]*\}", "1", src)))
    out |= {p + "1" for p in out if p.endswith("/")} | {"/zahtjevi/1/obrisi", "/zahtjevi/1/pozovi/x", "/run/wallets"}
    return sorted(p for p in {p.split("?")[0].split("#")[0] for p in out} if not p.startswith("//") and p.isascii())


class Asistent(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in ("UI_ADMINS", "TRADE_OWNER", "APP_URL", "SITE_URL", "RENDER_EXTERNAL_URL", "RENDER", "MCP_API_KEY",
                  "REPORT_EMAIL_TO", "TELEGRAM_BOT_TOKEN"):
            os.environ.pop(k, None)
        d = tempfile.mkdtemp()
        os.environ.update(DATA_DIR=d, UI_USERS="Ivan,Jure", UI_PASS_JURE="jurepw", UI_PASSWORD="shared", ASISTENT_KEY_SHA256=SHA)
        store.DB = os.path.join(d, "league.db")
        self.addCleanup(setattr, store, "DB", OLD_DB)
        asi._FAILS.clear()
        landing._IPS.clear()
        profiles.reset_cache()
        roles.reset_cache()
        from ui import pagecache
        pagecache.clear()
        self.addCleanup(pagecache.clear)
        import run_ui
        self.ui = importlib.reload(run_ui)
        srv = self.ui.ThreadingHTTPServer(("127.0.0.1", 0), self.ui.Handler)
        srv.verbose = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.port = srv.server_address[1]
        out = contextlib.redirect_stdout(io.StringIO())
        self.out = out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def call(self, path, method="GET", key=KEY, body=None, **headers):
        h = {k.replace("_", "-"): v for k, v in headers.items()}
        if key:
            h["Authorization"] = f"Bearer {key}"
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read().decode("utf-8", "replace")
        finally:
            c.close()

    def log(self):
        """The record; the status is written just after the answer left, so a moment is given to it."""
        for _ in range(100):
            rows = [(m, p, s) for _t, m, p, s in asi.zadnje(500)]
            if all(s for _m, _p, s in rows):
                break
            time.sleep(.02)
        return rows

    def test_reads_what_an_admin_sees(self):
        landing.submit({"name": "Marko", "contact": "marko@example.com"}, "9.9.9.9")
        for path, text in (("/zahtjevi", "marko@example.com"), ("/korisnici", "Zadnje upotrebe"), ("/racun", "Sustav"),
                           ("/prijave", "Rani pristup"), ("/stanje", "Rječnik stanja")):
            code, h, body = self.call(path + "?x=1", Cookie="cb_lang=hr")
            self.assertEqual(code, 200, path)
            self.assertIn(text, body, path)
            self.assertIsNone(h["Set-Cookie"], path)
            self.assertEqual((h.get_all("Cache-Control"), h.get_all("X-Robots-Tag")),
                             (["no-store"], ["noindex, nofollow"]), path)
        self.assertEqual(self.log()[-1], ("GET", "/zahtjevi", 200))   # path without the query
        self.assertEqual(self.call("/zahtjevi", "HEAD")[0], 200)
        self.assertEqual(self.log()[0][0], "HEAD")
        con = store.connect()
        try:   # no visit is recorded and nobody by that name exists as a player
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='posjeti'").fetchone():
                self.assertIsNone(con.execute("SELECT 1 FROM posjeti WHERE name='asistent'").fetchone())
        finally:
            con.close()
        self.assertTrue(members.reserved("Asistent"))

    def test_the_three_changes_it_may_make(self):
        for i in range(2):
            landing.submit({"name": f"Ana{i}", "contact": f"ana{i}@example.com"}, "9.9.9.9")
        for path in ("/zahtjevi/1/pozovi", "/zahtjevi/2/odbij", "/zahtjevi/pozivnica/jednokratni"):
            code, h, _ = self.call(path, "POST", body="k=x")
            self.assertEqual((code, h["Location"].split("?")[0]), (303, "/zahtjevi"))
            self.assertIsNone(h["Set-Cookie"])
            self.assertEqual(self.log()[0], ("POST", path, 303))
        con = landing._con()
        try:
            self.assertEqual([tuple(r) for r in con.execute("SELECT status, handled_by FROM access_requests ORDER BY id")],
                             [("pozvan", "asistent"), ("odbijen", "asistent")])
            self.assertEqual([tuple(r) for r in con.execute("SELECT kind, created_by FROM invites")],
                             [("jednokratni", "asistent")] * 2)
        finally:
            con.close()

    def test_a_change_that_cannot_be_written_down_does_not_happen(self):
        landing.submit({"name": "Ana", "contact": "ana@example.com"}, "9.9.9.9")
        with mock.patch.object(asi, "_con", side_effect=sqlite3.OperationalError("disk full")):
            self.assertEqual(self.call("/zahtjevi/1/pozovi", "POST")[0], 503)
        self.assertEqual(landing.pending_count(), 1)

    def test_every_other_post_is_refused(self):
        routes = post_routes()
        for known in ("/pravi-trade/buy", "/pravi-trade/switch", "/korisnici/uloga", "/postavke/lozinka", "/zahtjevi/nova",
                      "/zahtjevi/pozivnica/stalni", "/zahtjevi/pozivnica/obrisi", "/run/wallets", "/paper/izlaz",
                      "/prijava", "/registracija", "/api-kljucevi/", "/pump-tokeni/", "/nas-token/", "/osobe/sakrij"):
            self.assertIn(known, routes)                            # the walk really sees the routes
        self.assertGreater(len(routes), 150)
        with mock.patch.object(self.ui.Handler, "_do_post", side_effect=AssertionError("router reached")) as router, \
                mock.patch.object(landing, "admin_post", side_effect=AssertionError("handler reached")):
            for p in routes:
                if asi.post_ok(p) or p.startswith(asi.OTHER_KEYS) or p in asi.OTHER_EXACT:
                    continue
                self.assertEqual(self.call(p, "POST", body="a=1")[0], 403, p)
        router.assert_not_called()
        self.assertEqual({p for p in routes if asi.post_ok(p)},
                         {"/zahtjevi/1/pozovi", "/zahtjevi/1/odbij", "/zahtjevi/pozivnica/jednokratni"})
        for p in ("/zahtjevi/1/pozovi/", "/zahtjevi/1/odbij%0a", "//zahtjevi/1/pozovi/x", "/zahtjevi/%31/pozovi"):
            self.assertEqual(self.call(p, "POST")[0], 403, p)

    def test_every_open_page_answers_and_starts_nothing(self):
        import subprocess
        from ui import jobs
        with mock.patch.object(jobs, "start", side_effect=AssertionError("job")), \
                mock.patch.object(self.ui, "build_in_child", side_effect=lambda p: (200, b"<html>x</html>")), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("process")):
            for p in PAGES:
                code, h, body = self.call(p)
                self.assertIn(code, (200, 301, 302, 303, 503), p)   # 503: a heavy page still being built
                self.assertIsNone(h["Set-Cookie"], p)
                self.assertNotIn("Stranica se nije mogla složiti", body, p)

    def test_reads_that_are_refused(self):
        with open(os.path.join(ROOT, "run_ui.py"), encoding="utf-8") as h:
            known = walk_paths(ast.parse(h.read()), {"_do_get", "_apterm", "route"})
        extra = {"/api-kljucevi", "/admin/export/league.db", "/prijave.csv", "/prijave/skup", "/prijave/skup/x", "/odjava",
                 "/jezik", "/prijava", "/registracija", "/postavke", "/pravi-trade", "/pravi-trade/log", "/pump-tokeni",
                 "/pump-tokeni/csv", "/nas-token", "/kol-insajderi", "/upozorenja", "/api/prijedlog", "/cekamo-deploy",
                 "/outputs/../league.db", "/outputs/a/../../x.md", "/nema-toga", "/zatrazi-pristup", "/usage/x"}
        self.assertFalse({p for p in extra if asi.get_ok(p)})
        with mock.patch.object(self.ui.Handler, "_do_get", side_effect=AssertionError("router reached")) as router:
            for p in sorted(known | extra):
                if asi.get_ok(p) or p.startswith(asi.OTHER_KEYS) or p in asi.OTHER_EXACT or p.startswith("//"):
                    continue
                self.assertEqual(self.call(p)[0], 403, p)
        router.assert_not_called()

    def test_off_short_and_wrong(self):
        for bad in (KEY, SHA[:63], SHA + "0", "g" * 64):                    # the key itself or no real hash: does not exist
            os.environ["ASISTENT_KEY_SHA256"] = bad
            code, _, body = self.call("/zahtjevi")
            self.assertEqual((code, "<form" in body), (401, True), bad)     # the login page, as without the feature
            self.assertIn("Ne radi", asi.html())
        os.environ.pop("ASISTENT_KEY_SHA256")
        os.environ["ASISTENT_KEY"] = KEY                                    # never read
        self.assertIn("<form", self.call("/zahtjevi")[2])
        self.assertEqual((asi.html(), self.log(), asi._FAILS), ("", [], []))
        os.environ["ASISTENT_KEY_SHA256"] = hashlib.sha256(KEY[:31].encode()).hexdigest()
        self.assertEqual(self.call("/zahtjevi", key=KEY[:31])[0], 401)      # its hash fits, but it is too short
        asi._FAILS.clear()
        os.environ["ASISTENT_KEY_SHA256"] = SHA.upper()
        self.assertEqual(self.call("/zahtjevi", key=SHA)[0], 401)           # the hash is not the key
        self.assertEqual(self.call("/zahtjevi")[0], 200)
        asi._FAILS.clear()
        n = len(self.log())
        self.assertEqual(self.call(f"/zahtjevi?key={KEY}&ASISTENT_KEY={KEY}", key=None)[0], 401)
        self.assertEqual(self.call("/zahtjevi", key=None, Cookie=f"cb_s={KEY}; ASISTENT_KEY={KEY}")[0], 401)
        code, h, _ = self.call("/zahtjevi", key="x" * 40)
        self.assertEqual((code, h["Set-Cookie"], len(self.log())), (401, None, n))
        self.assertNotIn("x" * 40, self.out.getvalue())

    def test_the_key_in_its_own_header(self):
        """23.12.: a proxy may write its own Authorization over ours; the key's own header then decides alone."""
        for other in (None, "x" * 40):
            self.assertEqual(self.call("/zahtjevi", key=other, X_Memesonar_Asistent=KEY)[0], 200)
        self.assertEqual(asi._FAILS, [])
        self.assertEqual(self.call("/pravi-trade", key=None, X_Memesonar_Asistent=KEY)[0], 403)
        self.assertEqual(self.call("/zahtjevi", X_Memesonar_Asistent="x" * 40)[0], 401)   # no second try with the other header
        self.assertEqual(len(asi._FAILS), 1)
        self.assertNotIn("Zahtjevi za pristup", self.call("/zahtjevi", X_Memesonar_Asistent=" ", key=None)[2])
        with mock.patch.multiple(self.ui, SITE_URL="https://site.example.com", APP_URL="https://app.example.com"):
            self.assertEqual(self.call("/zahtjevi", key=None, X_Memesonar_Asistent=KEY, Host="site.example.com")[0], 301)

    def test_reads_the_english_app_when_asked(self):
        self.assertIn(">Tržište<", self.call("/zahtjevi")[2])
        body = self.call("/zahtjevi", X_Memesonar_Jezik="en")[2]
        self.assertIn(">Market<", body)
        self.assertNotIn(">Tržište<", body)

    def test_wrong_keys_are_limited_without_touching_the_owner(self):
        for _ in range(asi.IP_MAX):
            self.assertEqual(self.call("/zahtjevi", key="x" * 40)[0], 401)
        self.assertEqual(self.call("/zahtjevi", key="x" * 40)[0], 429)      # this address
        self.assertEqual(self.call("/zahtjevi", key="x" * 40, X_Forwarded_For="7.7.7.7")[0], 401)
        for i in range(asi.ALL_MAX):
            asi.check("Bearer x", f"8.8.8.{i}")
        self.assertEqual(self.call("/zahtjevi", key="x" * 40, X_Forwarded_For="7.7.7.8")[0], 429)   # everybody's wrong keys
        for ip in ("127.0.0.1", "7.7.7.8"):
            self.assertEqual(self.call("/zahtjevi", X_Forwarded_For=ip)[0], 200)   # nobody can lock the right key out
        self.assertLessEqual(len(asi._FAILS), asi.ALL_MAX)
        code, h, _ = self.call("/prijava", "POST", key=None, body="name=Jure&pw=jurepw",
                               Content_Type="application/x-www-form-urlencoded")
        self.assertEqual(code, 303)
        cookie = h["Set-Cookie"].split(";")[0]
        self.assertEqual(self.call("/zahtjevi", key=None, Cookie=cookie)[0], 200)

    def test_browser_form_check_is_as_before(self):
        landing.submit({"name": "Ana", "contact": "ana@example.com"}, "9.9.9.9")
        cookie = f"cb_s={self.ui.make_cookie('Jure')}"
        self.assertEqual(self.call("/zahtjevi/1/pozovi", "POST", key=None, body="", Cookie=cookie)[0], 403)
        self.assertEqual(landing.pending_count(), 1)

    def test_the_owners_pages_stay_closed_for_other_admins(self):
        roles.set_role("Ivan", "admin", "Jure")
        with mock.patch.object(self.ui, "PLAYERS", {**self.ui.PLAYERS, "ivan": ("Ivan", "ivanpw")}):
            ivan, jure = (f"cb_s={self.ui.make_cookie(n)}" for n in ("Ivan", "Jure"))
            for p in asi.OWNER_OK:
                self.assertEqual(self.call(p, key=None, Cookie=ivan)[0], 403, p)
                self.assertEqual(self.call(p, key=None, Cookie=jure)[0], 200, p)

    def test_cookie_next_to_the_key_gives_nothing(self):
        cookie = f"cb_s={self.ui.make_cookie('Jure')}"
        self.assertEqual(self.call("/pravi-trade", Cookie=cookie)[0], 403)
        self.assertEqual(self.call("/zahtjevi/nova", "POST", body="name=X", Cookie=cookie)[0], 403)

    def test_hosts_and_other_keys(self):
        with mock.patch.multiple(self.ui, SITE_URL="https://site.example.com", APP_URL="https://app.example.com"):
            self.assertEqual(self.call("/zahtjevi", Host="app.example.com")[0], 200)
            for host in ("site.example.com", "x.onrender.com"):
                code, h, _ = self.call("/zahtjevi", Host=host)
                self.assertEqual((code, h["Location"]), (301, "https://app.example.com/zahtjevi"))
        with mock.patch.multiple(self.ui, SITE_URL="https://site.example.com", APP_URL=""):   # one host for both: not there
            for host in ("site.example.com", "www.site.example.com", "Site.Example.com:443", "site.example.com."):
                code, _, body = self.call("/zahtjevi", Host=host)
                self.assertNotIn("Zahtjevi za pristup", body, host)
                self.assertNotEqual(code, 200, host)
            self.assertEqual((asi.zadnje(500, promjene=True), asi._FAILS), ([], []))
        n = len(self.log())
        self.assertEqual(self.call("/api/mcp/x", key="wrong")[0], 404)      # its own answer, as before
        for p in ("/api/mcp/trade", "/mcp", "/hook/kol", "/hook/x", "/hook/chain"):   # and the right key opens none of them
            self.assertIn(self.call(p, "POST", body="{}")[0], (401, 404), p)
        self.assertEqual((len(self.log()), asi._FAILS), (n, []))

    def test_no_key_of_the_server_in_a_page(self):
        os.environ.update(KOL_HOOK_KEY="hook-key-0123456789", RENDER_EXTERNAL_URL="https://site.example.com")
        code, _, body = self.call("/usage")
        self.assertEqual(code, 200)
        self.assertIn("/hook/x?key=***", body)
        self.assertNotIn("hook-key-0123456789", body)
        self.assertEqual(asi.redact(b'"/hook/x?key=ab+c/d==" &amp;token=t1&amp;q=x'), b'"/hook/x?key=***" &amp;token=***&amp;q=x')

    def test_a_page_never_answers_a_guess(self):
        """Text the caller typed or somebody stored looks the same whether it is a password of the server or not."""
        os.environ.update(UI_PASS_JURE="correct-horse-9", UI_PASSWORD="shared-pw-77", UI_TEST_PASSWORD="gledam-1234",
                          SMTP_PASSWORD="posta-tajna-5", KOL_HOOK_KEY="hook-key-0123456789")
        right = ("correct-horse-9", "shared-pw-77", "gledam-1234", "posta-tajna-5", "hook-key-0123456789", SHA)
        for path in ("/trazi?q=", "/zahtjevi?ok="):
            for pw in right:
                wrong = pw[:-1] + ("8" if pw[-1] != "8" else "1")
                a, b = (self.call(path + g) for g in (pw, wrong))
                self.assertEqual((a[0], b[0]), (200, 200))
                self.assertIn(wrong, b[2])
                self.assertEqual(a[2].count(pw), b[2].count(wrong), path)
        landing.submit({"name": "correct-horse-9", "contact": "a@example.com"}, "9.9.9.9")
        self.assertIn("correct-horse-9", self.call("/zahtjevi")[2])

    def test_no_open_page_prints_a_key(self):
        """Masking by value is gone, so every open page is read with a marked value behind every key's name."""
        import urllib.request
        names = set()
        for f in glob.glob(os.path.join(ROOT, "**", "*.py"), recursive=True):
            if os.sep + "tests" + os.sep not in f:
                with open(f, encoding="utf-8") as h:
                    names |= set(re.findall(r"environ(?:\.get\(|\[)\s*[\"']([A-Z0-9_]+)[\"']", h.read()))
        names = {n for n in names if re.search(r"KEY|SECRET|TOKEN|PASS|DSN|PRIVATE|RPC", n)} - {"ASISTENT_KEY_SHA256", "SENTRY_DSN"}
        self.assertGreater(len(names), 10)
        os.environ.update({n: f"https://x.invalid/tajna-{n}" if "RPC" in n else f"tajna-{n}" for n in names},
                          RENDER_EXTERNAL_URL="https://site.example.com")
        with mock.patch.object(urllib.request, "urlopen", side_effect=OSError("offline")), \
                mock.patch.object(self.ui, "build_in_child", side_effect=lambda p: self.ui.build(p, {})):
            for p in PAGES:
                for _ in range(100):                                # 503: a heavy page still being built
                    code, _, body = self.call(p)
                    self.assertNotIn("tajna-", body, p)
                    if code != 503:
                        break
                    time.sleep(.05)
                self.assertNotEqual(code, 503, p)

    def test_reads_and_empty_posts_never_push_a_change_out(self):
        with mock.patch.object(asi, "LOG_MAX", 5):
            self.assertEqual(self.call("/zahtjevi/pozivnica/jednokratni", "POST")[0], 303)
            for i in range(9):
                self.call("/nema-toga")
                self.call("/nema-toga", "POST")
                self.call(f"/zahtjevi/{900 + i}/odbij", "POST")     # allowed, but there is no such request
            self.log()
            self.assertEqual([r[1:] for r in asi.zadnje(99, promjene=True)], [("POST", "/zahtjevi/pozivnica/jednokratni", 303)])
            self.assertIn(len(asi.zadnje(99, promjene=False)), (5, 6))   # +1 until the next use cuts it
            for _ in range(9):
                asi.zapisi("POST", "/zahtjevi/1/odbij", promjena=True)   # the outcome was never written down
            self.assertEqual(len(asi.zadnje(99, promjene=True)), 6)
        html = asi.html()
        self.assertLess(html.index("Zadnje promjene (6)"), html.index("Zadnje upotrebe ("))


if __name__ == "__main__":
    unittest.main()
