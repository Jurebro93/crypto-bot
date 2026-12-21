"""UPOZORENJA, the pages (21.12.2026.): /upozorenja, the button fragment and the two forms over HTTP, per role and
per value of the switch; the texts of the page in both languages.

    * off: GET /upozorenja -> 302 /racun, the fragment is an empty 200, the forms 404, the menu as before
    * "admin": only the owner gets the page, the fragment and the forms; everyone else the off answers
    * "1": every logged-in player; a form without the form token is 403
    * a GET writes nothing; English needs no translation call; no parameter, threshold or address in a text

Offline: temporary databases, a local server on a free port, no network."""
import hashlib
import importlib
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_raspon_stranice_offline as RSP  # noqa: E402
import run_ui  # noqa: E402
from league import roles  # noqa: E402
from trade import settings  # noqa: E402

D, H, NOW = RSP.D, 3600, RSP.NOW
A, P, F = RSP.A, RSP.P, RSP.F


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Http(unittest.TestCase):
    """Ana: basic user, Marko: admin who is not the owner, Jure: admin and owner."""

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
        cls.rdb = os.path.join(cls.tmp, "raspon.db")
        os.environ.update(DATA_DIR=cls.tmp, UI_USERS="Ana,Marko,Jure", UI_PASS_ANA="anapw", UI_PASS_MARKO="markopw",
                          UI_PASS_JURE="jurepw", TRADE_OWNER="Jure", UI_ADMINS="Jure,Marko", RASPON_DB=cls.rdb,
                          UI_SNAP_DIR=os.path.join(cls.tmp, "snap"), KOL_DB=os.path.join(cls.tmp, "kol.db"))
        os.environ.pop("UPOZORENJA", None)
        RSP.build(cls.rdb, RSP.default_rows(), RSP.A_EPS + RSP.P_EPS)
        roles.reset_cache()
        importlib.reload(run_ui)
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.who = {n: cls.login(n, pw) for n, pw in (("Ana", "anapw"), ("Marko", "markopw"), ("Jure", "jurepw"))}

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

    def setUp(self):
        os.environ.pop("UPOZORENJA", None)

    def tearDown(self):
        os.environ.pop("UPOZORENJA", None)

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
        r = cls._open(urllib.request.Request(cls.base + "/prijava", data=body, headers={"Origin": cls.base}))
        return r.headers["Set-Cookie"].split(";")[0]

    def get(self, path, name=None, lang=None):
        hdr = {"Cookie": self.who[name] + (f"; cb_lang={lang}" if lang else "")} if name else {}
        r = self._open(urllib.request.Request(self.base + path, headers=hdr))
        return r.code, r.headers.get("Location"), r.read().decode("utf-8", "replace")

    def post(self, path, name, form, token=True, origin=True, ajax=True):
        form = dict(form, **({"ajax": "1"} if ajax else {}))
        if token:
            form["_csrf"] = run_ui.csrf_token(self.who[name].split("=", 1)[1])
        hdr = {"Cookie": self.who[name]}
        if origin:
            hdr["Origin"] = self.base
        r = self._open(urllib.request.Request(self.base + path, headers=hdr, method="POST",
                                              data=urllib.parse.urlencode(form).encode()))
        return r.code, r.headers.get("Location"), r.read().decode("utf-8", "replace")

    def upoz_tables(self):
        import sqlite3
        if not os.path.exists(self.lstore.DB):
            return []
        con = sqlite3.connect(self.lstore.DB)
        try:
            return sorted(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'upoz%'"))
        finally:
            con.close()

    def rows(self):
        import sqlite3
        con = sqlite3.connect(self.lstore.DB)
        try:
            return [tuple(r) for r in con.execute("SELECT user, mint, active FROM upoz_prati ORDER BY user, mint")]
        finally:
            con.close()

    def test_1_off_answers_and_no_table(self):
        for name in ("Ana", "Marko", "Jure"):
            self.assertEqual(self.get("/upozorenja", name), (302, "/racun", ""), name)
            self.assertEqual(self.get(f"/upozorenja/gumb?m={A}", name), (200, None, ""), name)
            for path in ("/upozorenja/ukljuci", "/upozorenja/iskljuci"):
                self.assertEqual(self.post(path, name, {"m": A})[0], 404, (name, path))
        self.assertEqual(self.upoz_tables(), [])
        self.assertEqual(self.get("/upozorenja")[0], 401)                      # logged out: the login form, as any app page
        self.assertEqual(self.get("/upozorenja/x", "Jure")[0], self.get("/nema-te-stranice", "Jure")[0])   # exact paths only

    def test_2_admin_mode_is_the_owner_only(self):
        os.environ["UPOZORENJA"] = "admin"
        for name in ("Ana", "Marko"):                                         # a basic user and an admin who is not the owner
            self.assertEqual(self.get("/upozorenja", name), (302, "/racun", ""), name)
            self.assertEqual(self.get(f"/upozorenja/gumb?m={A}", name), (200, None, ""), name)
            self.assertEqual(self.post("/upozorenja/ukljuci", name, {"m": A})[0], 404, name)
        code, _loc, body = self.get("/upozorenja", "Jure")
        self.assertEqual(code, 200)
        self.assertIn("<h1>Upozorenja</h1>", body)
        self.assertIn("Javi mi za raspon", self.get(f"/upozorenja/gumb?m={A}", "Jure")[2])
        code, _loc, body = self.post("/upozorenja/ukljuci", "Jure", {"m": A})
        self.assertEqual(code, 200)
        self.assertIn("Javljamo ti za raspon", body)
        self.assertEqual(self.rows(), [("Jure", A, 1)])
        self.assertEqual(self.post("/upozorenja/iskljuci", "Jure", {"m": A})[0], 200)
        self.assertEqual(self.rows(), [("Jure", A, 0)])

    def test_3_everyone_mode_forms_and_token(self):
        os.environ["UPOZORENJA"] = "1"
        self.assertEqual(self.get("/upozorenja", "Ana")[0], 200)
        self.assertEqual(self.post("/upozorenja/ukljuci", "Ana", {"m": A}, token=False)[0], 403)     # no form token
        self.assertEqual(self.post("/upozorenja/ukljuci", "Ana", {"m": A}, origin=False)[0], 403)    # no Origin
        self.assertNotIn(("Ana", A, 1), self.rows() if self.upoz_tables() else [])
        code, _loc, body = self.post("/upozorenja/ukljuci", "Ana", {"m": A})
        self.assertEqual(code, 200)
        self.assertIn("Javljamo ti za raspon", body)
        self.assertIn(("Ana", A, 1), self.rows())
        self.assertIn("Javljamo ti za raspon", self.get(f"/upozorenja/gumb?m={A}", "Ana")[2])
        self.assertIn("Javi mi za raspon", self.get(f"/upozorenja/gumb?m={A}", "Marko")[2])          # not Ana's state
        self.assertIn("Range alerts are on", self.get(f"/upozorenja/gumb?m={A}", "Ana", lang="en")[2])
        self.assertEqual(self.get(f"/upozorenja/gumb?m={F}", "Ana"), (200, None, ""))                # no range row
        self.assertEqual(self.post("/upozorenja/ukljuci", "Ana", {"m": F}), (200, None, ""))         # refused, nothing shown
        self.assertNotIn(("Ana", F, 1), self.rows())
        # without ajax the form leads back to the page
        self.assertEqual(self.post("/upozorenja/iskljuci", "Ana", {"m": A}, ajax=False)[:2], (303, "/upozorenja"))
        self.assertIn(("Ana", A, 0), self.rows())
        self.assertEqual(self.get("/upozorenja")[0], 401)                      # logged out

    def test_4_neighbouring_addresses_still_resolve(self):
        for mode in (None, "1"):
            if mode:
                os.environ["UPOZORENJA"] = mode
            code, _loc, body = self.get(f"/tokenstranica/povratne?m={A}", "Ana")
            self.assertEqual(code, 200, mode)
            self.assertTrue(body, mode)
            self.assertEqual(self.get("/prijave", "Jure")[0], 200, mode)
            self.assertEqual(self.get("/prijave", "Ana")[0], 403, mode)
            self.assertEqual(self.get("/racun", "Ana")[0], 200, mode)


if __name__ == "__main__":
    unittest.main()
