"""UPOZORENJA, the pages (21.12.2026.): /upozorenja, the button fragment and the two forms over HTTP, per role and
per value of the switch; the texts of the page in both languages.

    * off: GET /upozorenja -> 302 /racun, the fragment is an empty 200, the forms 404, the menu as before
    * "admin": only the owner gets the page, the fragment and the forms; everyone else the off answers
    * "1": every logged-in player; a form without the form token is 403
    * a GET writes nothing; English needs no translation call; no parameter, threshold or address in a text

Offline: temporary databases, a local server on a free port, no network."""
import hashlib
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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_raspon_stranice_offline as RSP  # noqa: E402
import run_ui  # noqa: E402
from league import roles  # noqa: E402
from trade import settings  # noqa: E402
from ui import i18n, upozorenja as UI  # noqa: E402
from upozorenja import raspon as UR, store as US  # noqa: E402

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
        self.assertIn("<h1 class=ms-h1 translate=no>Upozorenja</h1>", body)
        self.assertIn("<title>Upozorenja · MemeSonar</title>", body)
        self.assertIn("Javi mi za ovaj token", self.get(f"/upozorenja/gumb?m={A}", "Jure")[2])
        code, _loc, body = self.post("/upozorenja/ukljuci", "Jure", {"m": A})
        self.assertEqual(code, 200)
        self.assertIn("Javljamo ti za ovaj token", body)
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
        self.assertIn("Javljamo ti za ovaj token", body)
        self.assertIn(("Ana", A, 1), self.rows())
        self.assertIn("Javljamo ti za ovaj token", self.get(f"/upozorenja/gumb?m={A}", "Ana")[2])
        self.assertIn("Javi mi za ovaj token", self.get(f"/upozorenja/gumb?m={A}", "Marko")[2])          # not Ana's state
        self.assertIn("Alerts for this token are on", self.get(f"/upozorenja/gumb?m={A}", "Ana", lang="en")[2])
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



def boom(keys):
    raise AssertionError(f"translation call: {keys}")


def text(html):
    """What a reader sees: no styles, scripts or tags."""
    html = re.sub(r"<(style|script)\b.*?</\1>", " ", html, flags=re.S)
    import html as _html
    return _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)))


def R(mint, sym, lo, hi, px, od=NOW - 6 * D, t=NOW, **kw):
    kw = {"izracun_ts": t - 600, "cijena_ts": t - 300, **kw}
    return RSP.live(mint, sym, lo, hi, (px - lo) / (hi - lo), od=od, cijena=px, **kw)


def param_words():
    """Names and telling values of the internal parameters: none may be in a text of the page."""
    from raspon import jezgra
    from wallets import dokazani, kopirljivost, rang
    words = {k for k in jezgra.parametri() if "_" in k}
    for mod in (dokazani, rang, kopirljivost, UR):
        words |= {k for k in vars(mod) if k.isupper() and "_" in k and len(k) > 5}
    words |= {"_IZVAN", "RAZMAK_S", "threshold", "parametar", "parameter", "potvrda", "demo", "kopija", "kašnjenje",
              "prag ", "ponder", "weight"}
    return sorted(words)


class Page(RSP.Base):
    """ui/upozorenja.page on the fixtures of the range pages (A = MIDA and P = PENG in a range)."""

    def setUp(self):
        super().setUp()
        from league import store as lstore
        self.ldb = lstore.DB
        self.lstore = lstore
        self.old_mode = os.environ.get("UPOZORENJA")
        os.environ["UPOZORENJA"] = "1"
        UI._KES.clear()

    def tearDown(self):
        if self.old_mode is None:
            os.environ.pop("UPOZORENJA", None)
        else:
            os.environ["UPOZORENJA"] = self.old_mode
        UI._KES.clear()
        super().tearDown()

    def set(self, rows, **kw):
        self.rebuild(rows, [], **kw)
        UI._KES.clear()

    def tick(self, now):
        con = self.lstore.connect(self.ldb)
        n = UR.tick_raspon(con, now, log=lambda *a, **k: None)
        con.commit()
        con.close()
        return n

    def both(self, user="Ana", now=NOW):
        """{"hr": body, "en": body}; the English one must need no translation call."""
        out = {"hr": UI.page(user, now)[1]}
        tok = i18n.LANG.set("en")
        try:
            UI._KES.clear()
            en = UI.page(user, now)[1]
            self.assertEqual(i18n.translate(en, call=boom), en)
            self.assertEqual(i18n.last_missing(), 0)
            missing, _ = RSP.walk_en(en)
            self.assertEqual(missing, [])
        finally:
            i18n.LANG.reset(tok)
            UI._KES.clear()
        out["en"] = en
        self.check_texts(out)
        return out

    def check_texts(self, pg):
        for j, html in pg.items():
            t = text(html)
            self.assertTrue(html.count("translate=no") >= 1 and f'<div class="ms-page upz" translate=no lang={j}>' in html)
            self.assertNotIn("\u2014", html, j)                                  # no em dash
            self.assertNotIn("\u2013", t, j)
            for w in param_words():
                self.assertNotIn(w.lower(), t.lower(), (j, w))
            for v in ("6 h", "6 sati", "6 hours", "5 min", "citanje", "uzorak"):
                self.assertNotIn(v, t, (j, v))
            self.assertNotRegex(t, r"(?<![\d,.])1 ?%", j)                           # the module own margin
            self.assertNotRegex(t, r"\b(Kupi|kupite|Buy|buy now|preporučujemo|we recommend)\b", j)
        self.assertIn("Ovo su izmjerene činjenice, ne preporuka. Nije financijski savjet.", pg["hr"])
        self.assertIn("These are measured facts, not a recommendation. Not financial advice.", pg["en"])
        self.assertNotIn('"', text(pg["hr"]))                                   # Croatian quotes are „…”
        self.assertNotIn("“", text(pg["hr"]))

    def follow(self, mint, user="Ana", now=NOW):
        self.assertEqual(UI.post("/upozorenja/ukljuci", {"m": mint}, user, now)[0], True)

    def test_empty_state(self):
        pg = self.both()
        hr, en = text(pg["hr"]), text(pg["en"])
        self.assertIn("Ovdje vidiš kad se tokenu za koji si uključio upozorenje cijena vrati u raspon ili taj "
                      "token dobije novi raspon, kad mu likvidnost naglo padne te kad novčanik s našeg popisa "
                      "prvi put kupi neki token.", hr)
        self.assertIn("comes back into its range or gets a new range, when its liquidity suddenly falls, and when "
                      "a wallet from our list buys a token for the first time.", en)
        for old in ("dobro birao", "picked well"):                                # the record below can be poor
            self.assertNotIn(old, hr + en)
        from ui import tokens
        self.assertIsNone(tokens.redirect_for("/tokens", {"t": "raspon"}))          # the link is served, not dropped
        self.assertIn("Još nemaš nijedno upozorenje. Otvori token i dodirni „Javi mi za ovaj token”.", hr)
        self.assertIn('<a href="/tokens?t=raspon">Tokeni koji su sada u rasponu</a>', pg["hr"])
        self.assertIn("You have no alert yet. Open a token and tap “Alert me on this token”.", en)
        self.assertIn('<a href="/tokens?t=raspon">Tokens in a range now</a>', pg["en"])
        self.assertNotIn("Tokeni za koje želiš upozorenje", hr)
        self.assertIn("Kako čitati", hr)
        self.assertIn("Za raspon cijenu gledamo jednom na sat, pa to upozorenje može kasniti do sat vremena i kratke izlete ne vidimo.", hr)
        self.assertIn("For ranges we look at the price once an hour, so that alert can be up to an hour late and we do not see short "
                      "moves.", en)

    def test_one_token_without_alerts_and_the_now_sentence(self):
        self.follow(A)
        pg = self.both()
        hr, en = text(pg["hr"]), text(pg["en"])
        self.assertIn("Tokeni za koje želiš upozorenje", hr)
        self.assertIn("Tokens you get alerts for", en)
        self.assertIn(f'<a href="/token/{A}">MIDA</a>', pg["hr"])
        self.assertIn("Raspon od $0,01 do $0,014 traje 6 dana; cijena je sada oko sredine, na 35 % visine raspona.", hr)
        self.assertIn("The range from $0.01 to $0.014 has lasted 6 days; the price is now around the middle, 35% of the "
                      "way from the low to the high.", en)
        self.assertIn(f'<form method=post action="/upozorenja/iskljuci"><input type=hidden name=m value="{A}">'
                      "<button type=submit>Ne javljaj više</button></form>", pg["hr"])
        self.assertIn("<button type=submit>Stop alerts</button>", pg["en"])
        self.assertNotIn("upz-e", pg["hr"].split("</style>", 1)[1])            # no alert yet
        self.assertNotIn("Još nemaš nijedno", hr)
        # another user sees none of it
        other = UI.page("Iva", NOW)[1]
        self.assertNotIn("MIDA", other)
        self.assertIn("Još nemaš nijedno upozorenje.", other)

    def test_new_range_alert_with_the_record_stored_then(self):
        self.follow(A)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012, zavrseno=3, dolje=1, gore=1, izblijedio=1)])
        self.tick(NOW)
        od = NOW - 2 * H
        self.set([R(A, "MIDA", 0.011, 0.015, 0.012, od=od, zavrseno=3, dolje=1, gore=1, izblijedio=1)])
        self.assertEqual(self.tick(NOW + 300), 1)
        # the record changes later: the old alert still says what was known then
        self.set([R(A, "MIDA", 0.011, 0.015, 0.012, od=od, zavrseno=9, dolje=8, gore=1, izblijedio=0)])
        pg = self.both(now=NOW + 600)
        hr, en = text(pg["hr"]), text(pg["en"])
        self.assertIn(f"MIDA ima novi raspon: od $0,011 do $0,015. Traje od {UI._kad(od, 'hr')}.", hr)
        self.assertIn(f"MIDA has a new range: from $0.011 to $0.015. Running since {UI._kad(od, 'en')}.", en)
        self.assertRegex(UI._kad(od, "en"), r"^\d{1,2} [A-Z][a-z]{2} \d\d:\d\d UTC$")
        self.assertIn("Ovaj token je prije imao 3 raspona: 1 je završio padom ispod dna, 1 probojem iznad vrha, 1 bez "
                      "proboja; kod svih praćenih tokena padom ispod dna završilo je 35 % raspona (14 od 40).", hr)
        self.assertIn("This token has had 3 earlier ranges: 1 ended with a drop below the low, 1 with a break above the "
                      "high, 1 without a break; across all tracked tokens 35% of ranges ended with a drop below the low "
                      "(14 of 40).", en)
        self.assertNotIn("9 raspona", hr)
        self.assertNotIn("Kako su dosad završavali", hr)                        # only under a return
        self.assertIn(f"data-ts={NOW + 300}", pg["hr"])
        # the token's own part of the record carries no percent while it has few ended ranges
        own = re.search(r"Ovaj token je prije imao[^;.]*", hr).group(0)
        self.assertNotIn("%", own)

    def test_return_alerts_both_sides(self):
        self.follow(A)
        self.follow(P)
        rows = lambda a, p, t: [R(A, "MIDA", 0.010, 0.014, a, t=t), R(P, "PENG", 0.025, 0.033, p, t=t)]  # noqa: E731
        self.set(rows(0.012, 0.030, NOW))
        self.tick(NOW)
        self.set(rows(0.009, 0.035, NOW + 300))
        self.assertEqual(self.tick(NOW + 300), 0)
        self.set(rows(0.011, 0.031, NOW + 3900))
        self.assertEqual(self.tick(NOW + 3900), 2)
        pg = self.both(now=NOW + 4000)
        hr, en = text(pg["hr"]), text(pg["en"])
        # dated by the price we measured inside the range (5 minutes before the evaluator looked), not by its clock
        self.assertNotIn(UI._kad(NOW + 3900, "hr"), hr)
        kad = UI._kad(NOW + 3900 - 300, "hr")
        self.assertIn(f"Cijena tokena MIDA bila je ispod dna raspona i vratila se u njega ({kad}). "
                      "Raspon: od $0,01 do $0,014.", hr)
        self.assertIn(f"Cijena tokena PENG bila je iznad vrha raspona i vratila se u njega ({kad}). "
                      "Raspon: od $0,025 do $0,033.", hr)
        kad = UI._kad(NOW + 3900 - 300, "en")
        self.assertIn(f"The price of MIDA was below the low of its range and came back into it ({kad}). "
                      "Range: from $0.01 to $0.014.", en)
        self.assertIn(f"The price of PENG was above the high of its range and came back into it ({kad}). "
                      "Range: from $0.025 to $0.033.", en)
        self.assertIn("Kako su dosad završavali rasponi (ne povratci): Ovom tokenu još nismo vidjeli kraj nijednog raspona; "
                      "kod svih praćenih tokena padom ispod dna završilo je 35 % raspona (14 od 40).", hr)
        self.assertIn("How ranges ended so far (not returns): We have not seen any range of this token end yet; across "
                      "all tracked tokens 35% of ranges ended with a drop below the low (14 of 40).", en)

    def test_a_new_range_alert_of_a_range_that_ended_is_a_dated_fact(self):
        self.follow(A)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012)])
        self.tick(NOW)
        od1, t1 = NOW + H, NOW + 2 * H
        self.set([R(A, "MIDA", 0.011, 0.015, 0.012, od=od1, t=t1)])
        self.assertEqual(self.tick(t1), 1)
        pg = self.both(now=t1 + 60)                                            # that range is the live one: present tense
        self.assertIn(f"MIDA ima novi raspon: od $0,011 do $0,015. Traje od {UI._kad(od1, 'hr')}.", text(pg["hr"]))
        t2 = NOW + 9 * H
        self.set([R(A, "MIDA", 0.020, 0.028, 0.024, od=NOW + 8 * H, t=t2)])
        self.assertEqual(self.tick(t2), 1)
        pg = self.both(now=t2 + 60)
        hr, en = text(pg["hr"]), text(pg["en"])
        self.assertIn(f"MIDA ima novi raspon: od $0,02 do $0,028. Traje od {UI._kad(NOW + 8 * H, 'hr')}.", hr)
        self.assertNotIn("MIDA ima novi raspon: od $0,011", hr)                # the ended one is no longer "new" or "running"
        self.assertIn(f"MIDA je {UI._kad(t1, 'hr')} dobio raspon od $0,011 do $0,015.", hr)
        self.assertNotIn("MIDA has a new range: from $0.011", en)
        self.assertIn(f"MIDA got a range from $0.011 to $0.015 on {UI._kad(t1, 'en')}.", en)
        self.assertEqual(hr.count("Traje od"), 1)

    def test_at_most_five_alerts_a_token_newest_first(self):
        self.follow(A)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012)])
        self.tick(NOW)
        for i in range(1, 8):
            t = NOW + i * 7 * H
            self.set([R(A, "MIDA", 0.010 + i / 1000, 0.014 + i / 1000, 0.012 + i / 1000, od=t - H, t=t)])
            self.assertEqual(self.tick(t), 1)
        html = UI.page("Ana", NOW + 50 * H)[1]
        ts = [int(x) for x in re.findall(r"data-ts=(\d+)", html)]
        self.assertEqual(ts, [NOW + i * 7 * H for i in (7, 6, 5, 4, 3)])
        self.assertNotIn("?t=", html)

    def fall(self, mint, pad_ts, razlog="nepoznato", n=None, pool="PoolA", sim="MIDA", **kw):
        r = dict(ts=pad_ts + 900, liq_prije=420_000, liq_sada=130_000, cijena_prije=0.012, cijena_sada=0.009, ostalo=0.36)
        r.update(kw)
        con = self.lstore.connect(self.ldb)
        US.ensure(con)
        con.execute("INSERT INTO upoz_likv (mint, simbol, ts, pad_ts, prije_ts, svi_omjer, pool, liq_prije, liq_sada, cijena_prije, "
                    "cijena_sada, ostalo, razlog, razlog_n) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mint, sim, r["ts"], pad_ts, pad_ts - 90, r.get("svi_omjer"), pool, r["liq_prije"], r["liq_sada"], r["cijena_prije"],
                     r["cijena_sada"], r["ostalo"], razlog, n))
        con.commit()
        con.close()

    def test_liquidity_fall_fact_since_when_and_one_reason(self):
        self.follow(A)
        cases = (("nepoznato", None, "Razlog ne znamo.", "We do not know the reason."),
                 ("cijena", None, "U isto vrijeme pala je i cijena, za 25 %, ali likvidnost je pala više nego što to "
                  "objašnjava cijena.", "the price fell too, by 25%, but liquidity fell more than the price explains."),
                 ("cijena_mozda", None, "za 25 %. Ne možemo razlučiti koliko je novca povučeno iz poola, a koliko je "
                  "likvidnost pala zbog cijene.", "by 25%. We cannot tell how much money was taken out of the pool"),
                 ("novcanici", 3, "U isto vrijeme prodala su ga 3 novčanika koja pratimo.",
                  "At the same time 3 wallets we track sold it."),
                 ("novcanici", 5, "U isto vrijeme prodalo ga je 5 novčanika koje pratimo.", "5 wallets we track sold it."),
                 ("novcanici", 21, "U isto vrijeme prodao ga je 21 novčanik koji pratimo.", "21 wallets we track sold it."))
        for i, (razlog, n, hr, en) in enumerate(cases):
            con = self.lstore.connect(self.ldb)
            US.ensure(con)
            con.execute("DELETE FROM upoz_likv")
            con.commit()
            con.close()
            self.fall(A, NOW + H, razlog, n)
            pg = self.both(now=NOW + 2 * H)
            self.assertIn(hr, text(pg["hr"]))
            self.assertIn(en, text(pg["en"]))
            self.assertIn("naglo je pala: s 420,0 k $ na 130,0 k $ (", text(pg["hr"]))
            self.assertIn("suddenly fell: from $420.0k to $130.0k (", text(pg["en"]))
            self.assertIn("Token pratiš od ", text(pg["hr"]))
            self.assertIn("You have followed this token since ", text(pg["en"]))
            for v in ("PoolA", "0.36", "0,36", "60 %", "65 %", "60%", "65%"):
                self.assertNotIn(v, pg["hr"] + pg["en"], v)

    def test_liquidity_fall_before_the_follow_or_of_another_token_is_not_shown(self):
        self.follow(A)
        self.fall(A, NOW - H)
        self.fall(P, NOW + H)
        self.assertNotIn("naglo je pala", text(self.both()["hr"]))
        self.follow(P, user="Iva", now=NOW + 5)
        self.assertNotIn("naglo je pala", text(self.both()["hr"]))
        self.assertIn("naglo je pala", text(self.both(user="Iva")["hr"]))

    def test_liquidity_fall_says_when_we_read_another_pool_now(self):
        self.follow(A)
        self.fall(A, NOW + H)
        for pool, want in (("PoolA", False), (None, False), ("PoolB", True)):
            with mock.patch("upozorenja.likvidnost.pool_sada", return_value=pool):
                pg = self.both()
            self.assertEqual("možda samo preseljena" in text(pg["hr"]), want, pool)
            self.assertEqual("may only have moved" in text(pg["en"]), want, pool)

    def test_liquidity_fall_mentions_other_pools_and_a_crash_to_nothing(self):
        self.follow(A)
        for omjer, want in ((None, False), (1.02, False), (2.2, True)):
            con = self.lstore.connect(self.ldb)
            US.ensure(con)
            con.execute("DELETE FROM upoz_likv")
            con.commit()
            con.close()
            self.fall(A, NOW + H, "cijena_mozda", svi_omjer=omjer, cijena_sada=0.0000012)
            pg = self.both()
            self.assertEqual("pa dio može biti u drugim poolovima" in text(pg["hr"]), want, omjer)
            self.assertEqual("a part may be in other pools" in text(pg["en"]), want, omjer)
            self.assertIn("pala je i cijena, za više od 99 %.", text(pg["hr"]))
            self.assertIn("fell too, by more than 99%.", text(pg["en"]))

    def test_a_token_whose_liquidity_we_do_not_watch_says_so(self):
        self.follow(A)
        for got, want in ((set(), 0), ({A}, 1), (None, 0)):                       # None: the read failed
            with mock.patch("upozorenja.likvidnost.nepraceni", return_value=got):
                pg = self.both()
            self.assertEqual(text(pg["hr"]).count("Pad likvidnosti ovog tokena sada ne javljamo"), want)
            self.assertEqual(text(pg["en"]).count("We do not report liquidity falls of this token now"), want)

    def test_a_broken_liquidity_read_never_breaks_the_page(self):
        self.follow(A)
        self.fall(A, NOW + H, liq_prije=None)
        self.assertIn("Tokeni za koje želiš upozorenje", text(self.both()["hr"]))

    def test_stale_token(self):
        self.follow(A)
        self.set([R(A, "MIDA", 0.010, 0.014, 0.012, t=NOW - 9 * H)])
        pg = self.both()
        kad = NOW - 9 * H - 600
        self.assertIn(f"Podaci o rasponu ovog tokena su stari, zadnji izračun {UI._kad(kad, 'hr')}.", text(pg["hr"]))
        self.assertIn(f"The range data of this token is old, last computed {UI._kad(kad, 'en')}.", text(pg["en"]))
        self.assertNotIn("cijena je sada", text(pg["hr"]))

    def test_twenty_tokens_and_the_cap_sentence_of_the_button(self):
        mints = ["Cap" + "abcdefghijkmnopqrstuv"[i] + "c" * 36 + "pump" for i in range(21)]
        self.set(RSP.default_rows() + [RSP.stanje(m, f"CAP{i}", "nema") for i, m in enumerate(mints)])
        for i, m in enumerate(mints[:20]):
            self.follow(m, now=NOW + i)
        pg = self.both()
        self.assertEqual(pg["hr"].count("<div class=upz-t>"), 20)
        self.assertIn("Sada nije u rasponu i dosad mu nismo izmjerili nijedan.", text(pg["hr"]))
        tok = i18n.LANG.set("en")
        try:
            en = UI.gumb("Ana", mints[20], "max")
            self.assertIn("You have alerts on 20 tokens. That is the most. Turn one off to add another.", en)
            self.assertEqual(i18n.translate(en, call=boom), en)
            self.assertEqual(i18n.last_missing(), 0)
        finally:
            i18n.LANG.reset(tok)

    def test_how_to_read_counts_the_ended_ranges(self):
        con = sqlite3.connect(self.rdb)
        con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('ucinak', ?)",
                    (json.dumps({"ts": NOW, "zavrseno": 277, "dolje": 212, "tokena": 400, "tokena_s_rasponom": 131,
                                 "od_ts": 1796688000}),))
        con.commit()
        con.close()
        UI._KES.clear()
        pg = self.both()
        self.assertIn("Brojimo samo završene raspone tokena koje smo tada pratili: 277 raspona na 131 tokenu, od 8.12. "
                      "Jedan token može imati više raspona.", text(pg["hr"]))
        self.assertIn("We count only ended ranges of tokens we tracked at the time: 277 ranges on 131 tokens, since "
                      "8 Dec. One token can have several ranges.", text(pg["en"]))
        for n, t, hr, en in ((1, 1, "1 raspon na 1 tokenu", "1 range on 1 token,"),
                             (21, 2, "21 raspon na 2 tokena", "21 ranges on 2 tokens,"),
                             (101, 21, "101 raspon na 21 tokenu", "101 ranges on 21 tokens,"),
                             (11, 11, "11 raspona na 11 tokena", "11 ranges on 11 tokens,"),
                             (40, 12, "40 raspona na 12 tokena", "40 ranges on 12 tokens,")):
            con = sqlite3.connect(self.rdb)
            con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('ucinak', ?)",
                        (json.dumps({"ts": NOW, "zavrseno": n, "dolje": 0, "tokena": 400, "tokena_s_rasponom": t,
                                     "od_ts": 1796688000}),))
            con.commit()
            con.close()
            UI._KES.clear()
            pg = self.both()
            self.assertIn(f"pratili: {hr}, od 8.12.", text(pg["hr"]))
            self.assertIn(f"at the time: {en} since", text(pg["en"]))

    def test_get_writes_nothing(self):
        self.follow(A)
        self.tick(NOW)
        before = sha(self.ldb)
        mtime = os.stat(self.ldb).st_mtime_ns
        with mock.patch.object(self.lstore, "connect", side_effect=AssertionError("a writing connection on GET")):
            for user in ("Ana", "Iva", None):
                UI.page(user, NOW)
                UI.gumb(user, A)
        self.assertEqual(sha(self.ldb), before)
        self.assertEqual(os.stat(self.ldb).st_mtime_ns, mtime)
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.ldb)) if n.startswith("league.db-")], [])

    def test_page_without_any_database(self):
        os.remove(self.rdb)
        UI._KES.clear()
        html = UI.page("Ana", NOW)[1]
        self.assertIn("Još nemaš nijedno upozorenje.", html)
        self.assertFalse(os.path.exists(self.ldb) and os.path.getsize(self.ldb))

    def test_whole_page_in_english_needs_no_new_segment(self):
        # the body is translate=no and the browser title is "<name of the page> · <site>", an entry that exists
        self.follow(A)
        tok = i18n.LANG.set("en")
        try:
            title, body = UI.page("Ana", NOW)
            whole = run_ui.page(title, body, "/upozorenja")
        finally:
            i18n.LANG.reset(tok)
        self.assertEqual(title, "Alerts")
        base = run_ui.page("Račun", "<p>x</p>", "/racun")
        miss, out = RSP.walk_en(whole)
        miss0, _ = RSP.walk_en(base)
        self.assertEqual(sorted(set(miss) - set(miss0)), [])
        self.assertIn("<title>Alerts · MemeSonar</title>", out)
        # the menu row: its name, and the row's own segment (the row carries an inline span)
        self.assertEqual(UI.I18N, {"Upozorenja": "Alerts", "Upozorenja<1/>": "Alerts<1/>"})


W = ["7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAs" + c for c in "ABCDEFGH"]
T1 = "Tok1" + "t" * 36 + "pump"
T2 = "Tok2" + "t" * 36 + "pump"
BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


class WalletSection(Page):
    """Section B and the record line (league.db signal_mjera, source kopija)."""

    def setUp(self):
        super().setUp()
        from league import mjera
        from upozorenja import novcanici
        self.UN = novcanici
        con = self.lstore.connect(self.ldb)
        mjera.ensure(con)
        US.ensure(con)
        con.commit()
        con.close()
        novcanici._KES.clear()

    def tearDown(self):
        self.UN._KES.clear()
        super().tearDown()

    test_page_without_any_database = None       # the parent's case: this class starts with a league.db

    def sig(self, wallet, token, seen, symbol=None, mcap=None, source="kopija"):
        con = self.lstore.connect(self.ldb)
        con.execute("INSERT INTO signal_mjera (source, kind, gid, wallet, token, symbol, their_buy_ts, seen_ts, entry_mcap, "
                    "status) VALUES (?,?,?,?,?,?,?,?,?,'open')", (source, source, wallet, wallet, token, symbol, seen, seen, mcap))
        con.commit()
        con.close()
        self.UN._KES.clear()

    def record(self, **u):
        con = self.lstore.connect(self.ldb)
        US.kv_put(con, self.UN.UCINAK_K, u)
        con.commit()
        con.close()

    def both(self, user="Ana", now=NOW):
        self.UN._KES.clear()
        pg = {}
        orig = UI.page

        def page(u, n=None):
            self.UN._KES.clear()
            return orig(u, n)
        with mock.patch.object(UI, "page", page):
            pg = super().both(user, now)
        for j, html in pg.items():                                             # no full address in what a reader sees
            self.assertEqual(BASE58.findall(text(html)), [], j)
        return pg

    def test_empty_list_comes_first_without_a_followed_token(self):
        pg = self.both()
        hr, en = text(pg["hr"]), text(pg["en"])
        self.assertIn("Kupnje novčanika s našeg popisa", hr)
        self.assertIn("Na popisu su novčanici koje pratimo i koji su u našem mjerenju prošlih kupnji prošli provjeru. To je "
                      "odabir unatrag: ne znači da će tako biti i dalje.", hr)
        self.assertIn("U zadnjih 48 sati nismo vidjeli nijednu prvu kupnju novčanika s popisa.", hr)
        self.assertIn("Još nemamo dovoljno izmjerenih kupnji da pokažemo što je bilo nakon njih.", hr)
        self.assertIn("Buys by wallets from our list", en)
        self.assertIn("The list holds wallets we track that passed our check of their past buys. It is a look back: it does "
                      "not mean it will stay so.", en)
        self.assertIn("In the last 48 hours we saw no first buy by a wallet from the list.", en)
        self.assertIn("We do not have enough measured buys yet to show what happened after them.", en)
        self.assertLess(hr.index("Kupnje novčanika s našeg popisa"), hr.index("Još nemaš nijedno upozorenje"))
        for a, b in (("„Prvi put” znači prvi put otkako mjerimo kupnje tog novčanika.",
                      "“First time” means the first time since we started measuring that wallet's buys."),
                     ("Ne vidimo svaku kupnju: neki novčanici s popisa nisu stalno praćeni.",
                      "We do not see every buy: some wallets on the list are not tracked all the time."),
                     ("Broj u plusu ne govori koliko je tko zaradio ili izgubio.",
                      "The number in profit does not say how much anyone made or lost.")):
            self.assertIn(a, hr)
            self.assertIn(b, en)
        # with a followed token the tokens come first
        self.follow(A)
        hr = text(self.both()["hr"])
        self.assertLess(hr.index("Tokeni za koje želiš upozorenje"), hr.index("Kupnje novčanika s našeg popisa"))

    def test_one_wallet_with_and_without_market_cap(self):
        t1, t2 = NOW - 3 * H, NOW - 2 * H
        self.sig(W[0], T1, t1, symbol="ONE", mcap=12_340_000)
        self.sig(W[1], T2, t2)
        pg = self.both()
        hr, en = text(pg["hr"]), text(pg["en"])
        self.assertIn(f"ONE : 1 novčanik s popisa kupio ga je prvi put, {UI._kad(t1, 'hr')}.".replace("ONE :", "ONE:"),
                      hr.replace("ONE :", "ONE:"))
        self.assertIn("Tržišna vrijednost kad smo vidjeli kupnju: 12,3 M $.", hr)
        self.assertIn("Tržišnu vrijednost nismo izmjerili.", hr)
        self.assertIn(f": 1 wallet from the list bought it for the first time, {UI._kad(t1, 'en')}.", en)
        self.assertIn("Market cap when we saw the buy: $12.3M.", en)
        self.assertIn("We did not measure the market cap.", en)
        self.assertIn(f'<a href="/token/{T1}">ONE</a>', pg["hr"])
        self.assertIn(f'<a href="/token/{T2}">Tok2…pump</a>', pg["hr"])         # no symbol: the shortened token address
        self.assertIn(f'<a href="/wallet/{W[0]}"><code>{W[0][:4]}…{W[0][-4:]}</code></a>', pg["hr"])
        self.assertNotIn(" SOL", hr)
        self.assertNotIn("Danas prikazujemo samo dio", hr)

    def test_several_wallets_and_croatian_plurals(self):
        for n, word in ((2, "2 novčanika s popisa kupila su ga prvi put"), (5, "5 novčanika s popisa kupilo ga je prvi put")):
            con = self.lstore.connect(self.ldb)
            con.execute("DELETE FROM signal_mjera")                             # the test's own temporary database
            con.commit()
            con.close()
            for i in range(n):
                self.sig(W[i], T1, NOW - (10 - i) * 600, symbol="MANY", mcap=2_000_000 + i)
            pg = self.both()
            hr, en = text(pg["hr"]), text(pg["en"])
            k1, k2 = NOW - 10 * 600, NOW - (10 - n + 1) * 600
            self.assertIn(f": {word}, od {UI._kad(k1, 'hr')} do {UI._kad(k2, 'hr')}.", hr)
            self.assertIn(f": {n} wallets from the list bought it for the first time, from {UI._kad(k1, 'en')} to "
                          f"{UI._kad(k2, 'en')}.", en)
            self.assertEqual(pg["hr"].count("<div class=upz-w>"), n)
            self.assertIn(f"Novčanici ({n})", hr)
            self.assertIn("Tržišna vrijednost kad smo vidjeli kupnju: 2,0 M $.", hr)

    def test_wallets_that_bought_in_the_same_minute(self):
        t = NOW - 2 * H - (NOW - 2 * H) % 60
        for n, hr in ((2, "2 novčanika s popisa kupila su ga prvi put"), (5, "5 novčanika s popisa kupilo ga je prvi put")):
            con = self.lstore.connect(self.ldb)
            con.execute("DELETE FROM signal_mjera")                             # the test's own temporary database
            con.commit()
            con.close()
            for i in range(n):
                self.sig(W[i], T1, t + i * 7, symbol="SAME")
            pg = self.both()
            self.assertIn(f": {hr}, {UI._kad(t, 'hr')}.", text(pg["hr"]))
            self.assertIn(f": {n} wallets from the list bought it for the first time, {UI._kad(t, 'en')}.", text(pg["en"]))
            self.assertNotIn(" do " + UI._kad(t, "hr"), text(pg["hr"]))
            self.assertNotIn(" to " + UI._kad(t, "en"), text(pg["en"]))

    def test_partial(self):
        toks = ["Tk" + c + "t" * 37 + "pump" for c in "abcdefgh"]
        for i, t in enumerate(toks):
            self.sig(W[0], t, NOW - (20 - i) * 600, symbol=f"P{i}")
        pg = self.both()
        self.assertIn("Danas prikazujemo samo dio kupnji: još 3 nisu prikazane.", text(pg["hr"]))
        self.assertIn("Today we show only a part of the buys: 3 more are not shown.", text(pg["en"]))
        for x, hr, en in ((1, "još 1 nije prikazana.", "1 more is not shown."),
                          (5, "još 5 nije prikazano.", "5 more are not shown."),
                          (21, "još 21 nije prikazana.", "21 more are not shown."),
                          (12, "još 12 nije prikazano.", "12 more are not shown.")):
            with mock.patch.object(self.UN, "nedavne", return_value={"tokeni": [], "nije_prikazano": x,
                                                                     "djelomicno": True, "neprovjereno": False}):
                pg = self.both()
            self.assertIn("Danas prikazujemo samo dio kupnji: " + hr, text(pg["hr"]))
            self.assertIn("Today we show only a part of the buys: " + en, text(pg["en"]))
        # pairs nobody checked (beyond the lookup cap): "a part", without a number that would count repeats
        con = self.lstore.connect(self.ldb)
        con.execute("DELETE FROM signal_mjera")                                 # the test's own temporary database
        con.commit()
        con.close()
        for i, t in enumerate(toks):
            self.sig(W[i], t, NOW - 5 * D)
            self.sig(W[i], t, NOW - 2 * H + i)
        self.sig(W[0], T1, NOW - H, symbol="NEW")
        with mock.patch.object(self.UN, "MAX_PAROVA", 5):
            pg = self.both()
        self.assertIn("NEW", text(pg["hr"]))
        self.assertNotIn("Danas prikazujemo samo dio kupnji: još", text(pg["hr"]))
        self.assertIn("Danas prikazujemo samo dio kupnji iz zadnjih 48 sati.", text(pg["hr"]))
        self.assertNotIn("more are not shown", text(pg["en"]))
        self.assertIn("Today we show only a part of the buys of the last 48 hours.", text(pg["en"]))
        with mock.patch.object(self.UN, "ID_PROZOR", 4):
            pg = self.both()
        self.assertIn("Danas prikazujemo samo dio kupnji iz zadnjih 48 sati.", text(pg["hr"]))
        self.assertIn("Today we show only a part of the buys of the last 48 hours.", text(pg["en"]))

    def test_record_line_only_from_twenty_token_days_also_when_poor(self):
        od, do = self.UN.OD_TS + 3600, self.UN.OD_TS + 5 * D
        u = dict(ts=NOW, vidjeno=140, izmjereno=90, plus=21, bez=38, otvoreno=12, od_ts=od, do_ts=do)
        self.record(token_dana=19, **u)
        pg = self.both()
        self.assertIn("Još nemamo dovoljno izmjerenih kupnji da pokažemo što je bilo nakon njih.", text(pg["hr"]))
        self.assertNotIn("u plusu,", text(pg["hr"]))
        self.record(token_dana=20, **u)
        pg = self.both()
        self.assertIn("Što je bilo nakon takvih kupnji, od 16.12. do 21.12.: vidjeli smo ih 140. Za 90 smo izmjerili ishod "
                      "nakon troška trgovanja: 21 u plusu, 69 u minusu. Za 38 nismo mogli izmjeriti (bez cijene ili "
                      "likvidnosti). Za 12 još čekamo ishod.", text(pg["hr"]))
        self.assertIn("What happened after such buys, from 16 Dec to 21 Dec: we saw 140. For 90 we measured the result "
                      "after trading cost: 21 in profit, 69 at a loss. 38 could not be measured (no price or liquidity). "
                      "For 12 we are still waiting for the result.",
                      text(pg["en"]))
        self.assertNotIn("%", text(pg["hr"]).split("Što je bilo nakon")[1].split("Kako čitati")[0])

    def test_record_line_says_dead_tokens_and_token_days_apart(self):
        od, do = self.UN.OD_TS + 3600, self.UN.OD_TS + 5 * D
        self.record(ts=NOW, vidjeno=160, izmjereno=120, plus=101, bez=0, nestalo=40, otvoreno=0, token_dana=21,
                    td_plus=2, od_ts=od, do_ts=do)
        pg = self.both()
        self.assertIn("Za 120 smo izmjerili ishod nakon troška trgovanja: 101 u plusu, 19 u minusu. Za 0 nismo mogli "
                      "izmjeriti (bez cijene ili likvidnosti). Za 40 je cijena nestala nakon kupnje; njih ne brojimo ni u "
                      "plus ni u minus. Kad isti token isti dan brojimo jednom: 2 u plusu, 19 u minusu.", text(pg["hr"]))
        self.assertNotIn("još čekamo", text(pg["hr"]))                             # nothing open: not said
        self.assertIn("101 in profit, 19 at a loss. 0 could not be measured (no price or liquidity). For 40 the price "
                      "disappeared after the buy; they are in neither count. Counting the same token on the same day "
                      "once: 2 in profit, 19 at a loss.", text(pg["en"]))
        self.assertIn("Svaku kupnju brojimo zasebno, i kad isti novčanik isti token kupi ponovno nakon više od jednog "
                      "dana.", text(pg["hr"]))
        self.assertIn("Every buy counts separately, also when the same wallet buys the same token again after more than "
                      "a day.", text(pg["en"]))
        self.assertNotIn("%", text(pg["hr"]).split("Što je bilo nakon")[1].split("Kako čitati")[0])

    def test_a_stored_record_of_another_shape_never_breaks_the_page(self):
        od, do = self.UN.OD_TS + 3600, self.UN.OD_TS + 5 * D
        for bad in ("x", [1, 2], {"token_dana": "many", "od_ts": od, "do_ts": do, "vidjeno": 1, "izmjereno": 1, "plus": 1,
                                  "bez": 0},
                    {"token_dana": 30, "od_ts": 1, "do_ts": 2},
                    {"token_dana": 30, "od_ts": od, "do_ts": do, "vidjeno": 9, "izmjereno": None, "plus": 1, "bez": 0}):
            con = self.lstore.connect(self.ldb)
            US.kv_put(con, self.UN.UCINAK_K, bad)
            con.commit()
            con.close()
            pg = self.both()
            self.assertIn("Još nemamo dovoljno izmjerenih kupnji da pokažemo što je bilo nakon njih.", text(pg["hr"]), bad)
            self.assertIn("We do not have enough measured buys yet", text(pg["en"]), bad)
            self.assertIn("Nije financijski savjet.", text(pg["hr"]))



EN_PROBE = """
import json, sys
sys.path.insert(0, %r)
from ui import html as H, i18n, racun, upozorenja as UI
st, _ = i18n._load()
before = dict(st)
st.update(UI.I18N)                      # the lane's pairs, added the way the integrator will add them
i18n.LANG.set("en")
calls = []
def call(keys):
    calls.append(list(keys))
    raise RuntimeError("AI call")
t, body = racun.page()
out = i18n.translate(H.page(t, body, "/racun"), call=call)
i = out.find('href="/upozorenja"')
print(json.dumps({"row": out[i:i + 200], "missing": i18n.last_missing(), "calls": calls,
                  "new": sorted(k for k in UI.I18N if k not in before)}))
"""
MENU_PROBE = """
import json, sys
sys.path.insert(0, %r)
from ui import html as H, racun
print(json.dumps({"pod": H.POD["/racun"], "tiho": sorted(H._TIHO), "str": sorted(H._STR), "izravno": H.izravno("/racun"),
                  "stablo": H.stablo(), "pages": H._pages_json(), "racun": racun.page()[1],
                  "side": H.side_menu(H.nav_item("/racun"), "/racun"), "bar": H.bottom_bar("/racun", H.nav_item("/racun")),
                  "upz": H.strana("/upozorenja"), "top": H.top_of("/upozorenja")}))
"""


class Menu(unittest.TestCase):
    """The menu constants are built at import: one fresh interpreter per value of the switch."""

    @classmethod
    def setUpClass(cls):
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.out = {}
        for mode in (None, "0", "admin", "1"):
            env = {k: v for k, v in os.environ.items() if k != "UPOZORENJA"}
            env["OBAVIJESTI_CENTAR"] = "off"                                 # its own row: tests/test_centar_stranica_offline.py
            if mode is not None:
                env["UPOZORENJA"] = mode
            r = subprocess.run([sys.executable, "-c", MENU_PROBE % root], env=env, capture_output=True, text=True, cwd=root)
            assert r.returncode == 0, r.stderr[-2000:]
            cls.out[mode] = json.loads(r.stdout)
        cls.root = root

    def test_unset_and_admin_leave_the_menu_as_it_was(self):
        off = self.out[None]
        self.assertEqual(off["pod"][:3], ["/postavke", "/novo", "/nas-token"])
        self.assertNotIn("upozorenja", json.dumps(off).lower())
        self.assertIsNone(off["upz"])
        for mode in ("0", "admin"):
            self.assertEqual(self.out[mode], off, mode)                        # every probe byte for byte

    def test_everyone_mode_adds_one_row_under_racun(self):
        off, on = self.out[None], self.out["1"]
        self.assertEqual(on["pod"], ["/upozorenja"] + off["pod"])
        self.assertEqual(on["upz"]["name"], "Upozorenja")
        self.assertEqual(on["top"], "/racun")
        self.assertEqual([h for h in on["izravno"] if h != "/upozorenja"], off["izravno"])
        self.assertEqual(on["izravno"].index("/upozorenja") + 1, on["izravno"].index("/postavke"))
        self.assertEqual(on["racun"].count('href="/upozorenja"'), 1)
        self.assertIn(">Upozorenja<", on["racun"])
        self.assertNotIn("data-novo>novo</span></a>", on["racun"].split('href="/upozorenja"')[1].split("</a>")[0] + "</a>")
        self.assertEqual(on["str"], off["str"])                                # no card in the search list
        self.assertEqual(on["pages"], off["pages"])
        self.assertEqual(on["bar"], off["bar"])

    def test_the_row_is_english_for_an_english_reader_with_the_lanes_pairs(self):
        import subprocess
        env = dict(os.environ, UPOZORENJA="1")
        r = subprocess.run([sys.executable, "-B", "-c", EN_PROBE % self.root], env=env, capture_output=True, text=True,
                           cwd=self.root)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        d = json.loads(r.stdout)
        self.assertIn(">Alerts<", d["row"])
        self.assertNotIn(">Upozorenja<", d["row"])
        self.assertEqual(d["calls"], [])
        with open(os.path.join(self.root, "ui", "i18n_en.json"), encoding="utf-8") as f:
            have = json.load(f)
        for k, v in UI.I18N.items():                                           # no clash with an existing entry
            self.assertIn(have.get(k, v), (v,))

    def test_no_network_ai_or_sending_in_the_package(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        files = [os.path.join(root, "upozorenja", n) for n in ("__init__.py", "store.py", "raspon.py", "novcanici.py", "izvori.py",
                                                             "centar.py")]
        files += [os.path.join(root, "ui", n) for n in ("upozorenja.py", "centar.py")]
        for f in files:
            with open(f, encoding="utf-8") as fh:
                src = fh.read()
            for bad in ("urllib", "requests", "http.client", "socket", "smtplib", "report.mail", "telegram", "anthropic",
                        "openai", "helius", "subprocess", "zonewatch", "trade.executor", "pravi_novac", "from wallets",
                        "DROP ", "DELETE "):
                self.assertNotIn(bad, src, (os.path.basename(f), bad))
        with open(os.path.join(root, "upozorenja", "__init__.py"), encoding="utf-8") as fh:
            self.assertEqual(fh.read().count("os.environ"), 2)                 # the two switches


if __name__ == "__main__":
    unittest.main()
