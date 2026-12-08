"""The ways into the token check (HK-PLUS-ULAZI, 8.12.2026), offline.

- The tracker page (ui/longtailpub.survival_page, EN and HR): a form under the title that posts `token` to the check
  page of its language (also in the "collecting" state without a database), one "check" link per rendered row of
  "Latest graduations" that carries ?pool= (never token=) and only for a base58 pool, nothing extra when ui/ltcheck is
  missing or broken (the page still answers 200), the footer link kept.
- /hackathon and /hr/hackathon: one line in "How Solana is used" and one in "For the judges" that link to the check
  page and name `python3 -m longtail.check <mint>`; the CoinGecko table shows the check's calls as their own row.
- The check's CoinGecko requests go into the tracker's call counter (table calls, job "check"): written right after a
  live check, never for a database token, never into a database that does not exist, kept in memory while the
  database is locked and written once later (never twice); the judges' card names the job.
- Review findings: run_ui's check POST survives Content-Length "abc" and "-1"; a HEAD request to longtail/serve.py (and
  to run_ui) never starts a live check."""
import http.client
import os
import re
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from longtail import store  # noqa: E402
from tests import test_ltcheck_offline as TT  # noqa: E402
from tests.test_longtailui_offline import NOW, build_db  # noqa: E402
from tests.test_ltcheck_offline import CREATED, GRAD_POOL, MINT, PAIRS, POOL_ACC, Net, curve_acc, mint_acc  # noqa: E402
import ui  # noqa: E402
from ui import hackathon as H  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from ui import ltcheck as C  # noqa: E402
from ui.html import esc  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64)"
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def _latest_table(html, lang):
    """The rows of the "Latest graduations" table."""
    h = L.T[lang]["live_h"]
    part = html.split(f"<h2 id=latest class=s>{h}</h2>", 1)[1].split("</table>", 1)[0]
    return re.findall(r"<tr><td(?: class=lt-tok)?>.*?</tr>", part)   # hk/q: the token cell carries lt-tok


class _NoCheckModule:
    """ui.ltcheck unimportable for the duration (a `from ui import ltcheck` raises ImportError)."""

    def __enter__(self):
        self.had = hasattr(ui, "ltcheck")
        self.mod = getattr(ui, "ltcheck", None)
        if self.had:
            delattr(ui, "ltcheck")
        self.p = mock.patch.dict(sys.modules, {"ui.ltcheck": None})
        self.p.start()
        return self

    def __exit__(self, *a):
        self.p.stop()
        if self.had:
            ui.ltcheck = self.mod
        return False


# ---------- the tracker page ------------------------------------------------------------------------------------------

class TrackerEntry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path)

    @classmethod
    def tearDownClass(cls):
        TT.wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        L.drop_cache()
        self.p_open = mock.patch("urllib.request.urlopen", side_effect=AssertionError("no outside call"))
        self.urlopen = self.p_open.start()

    def tearDown(self):
        self.p_open.stop()
        self.env.stop()
        L.drop_cache()

    def test_form_under_the_title_posts_to_the_check_page(self):
        for lang, label, btn in (("en", "Just graduated? Check a token", "Check"),
                                 ("hr", "Upravo bondao? Provjeri token", "Provjeri")):
            html = L.survival_page(lang, now=NOW)
            head = html.split("<section class=ph1>", 1)[1].split("</section>", 1)[0]
            m = re.search(r'<form class=lt-ck method=post action="([^"]+)">(.*?)</form>', head)
            self.assertIsNotNone(m, lang)
            self.assertEqual(m.group(1), C.PATHS[lang])
            form = m.group(2)
            self.assertIn(f"<label for=lt-ck-t>{label}</label>", form)
            for attr in ("type=text", "id=lt-ck-t", "name=token", "autocomplete=off", "inputmode=text",
                         f"maxlength={C.MAX_INPUT}", "required"):
                self.assertIn(attr, form, (lang, attr))
            self.assertIn(f"<button type=submit>{btn}</button>", form)
            self.assertNotIn("value=", form)                           # the field is always empty
            self.assertLess(html.index("<form class=lt-ck"), html.index("class='lt-hl lt-tot'"))   # above the tiles
            self.assertLess(html.index("<h1>"), html.index("<form class=lt-ck"))
            self.assertEqual(html.count("<form class=lt-ck"), 1)
        self.urlopen.assert_not_called()

    def test_phone_css(self):
        css = L.CSS
        self.assertIn(".lt-ck input{", css)
        self.assertIn("font-size:16px", css.split(".lt-ck input{", 1)[1].split("}", 1)[0])   # iOS does not zoom
        self.assertIn("min-width:0", css.split(".lt-ck input{", 1)[1].split("}", 1)[0])     # never wider than the screen

    def test_one_check_link_per_row_with_pool_never_token(self):
        for lang, word in (("en", "check"), ("hr", "provjeri")):
            html = L.survival_page(lang, now=NOW)
            rows = _latest_table(html, lang)
            self.assertGreater(len(rows), 5)
            d, _state = L.summary()
            self.assertEqual(len(rows), len(d["latest"][:25]))
            for row, p in zip(rows, d["latest"][:25]):
                links = re.findall(r'<a class=lt-ckl href="([^"]+)" rel=nofollow aria-label="[^"]*">([^<]+)</a>', row)
                self.assertEqual(len(links), 1, row)
                href, text = links[0]
                self.assertEqual(text, word)
                self.assertEqual(href, f"{C.PATHS[lang]}?pool={p['pool']}")
                self.assertIn(f"https://www.geckoterminal.com/solana/pools/{p['pool']}", row)   # the same pool
            self.assertNotIn("?token=", html)
            self.assertNotIn("&token=", html)
            self.assertEqual(html.count("<a class=lt-ckl "), len(rows))
            self.assertNotIn("<script>alert", html)                     # the hostile name stays escaped
        self.urlopen.assert_not_called()

    def test_no_link_for_a_pool_that_is_not_base58(self):
        d, _state = L.summary()
        bad = dict(d, latest=[dict(p) for p in d["latest"]])
        bad["latest"][0]["pool"] = 'x"><script>x</script>'
        bad["latest"][1]["pool"] = None
        with mock.patch.object(L, "summary", return_value=(bad, "ok")):
            html = L.survival_page("en", now=NOW)
        rows = _latest_table(html, "en")
        self.assertNotIn("lt-ckl", rows[0])
        self.assertNotIn("lt-ckl", rows[1])
        self.assertIn("lt-ckl", rows[2])
        self.assertNotIn("<script>x", html)

    def test_collecting_state_keeps_the_form_without_rows(self):
        missing = os.path.join(self.tmp.name, "nema", "survival.db")
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": missing}):
            L.drop_cache()
            for lang in ("en", "hr"):
                html = L.survival_page(lang)
                self.assertIn(f'<form class=lt-ck method=post action="{C.PATHS[lang]}">', html)
                self.assertNotIn("lt-ckl\"", html.split("</style>", 1)[1])
                self.assertIn(f"<a href={C.PATHS[lang]}>", html)       # the footer link is kept
        self.assertFalse(os.path.exists(os.path.dirname(missing)))

    def test_footer_link_kept(self):
        self.assertIn("<a href=/graduation-survival/check>Check a bonded token →</a>", L.survival_page("en", now=NOW))
        self.assertIn("<a href=/hr/provjera-bondanja>Provjeri bondani token →</a>", L.survival_page("hr", now=NOW))

    def _assert_plain(self, html):
        self.assertNotIn("<form class=lt-ck", html)
        self.assertNotIn("class=lt-ckl", html)
        self.assertNotIn("/graduation-survival/check", html)
        self.assertNotIn("/hr/provjera-bondanja", html)
        self.assertIn("Hackathon →", html)                              # the rest of the footer stays
        self.assertIn("<svg", html)

    def test_without_the_check_module_the_page_renders_as_before(self):
        with _NoCheckModule():
            with self.assertRaises(ImportError):
                from ui import ltcheck  # noqa: F401
            for lang in ("en", "hr"):
                self._assert_plain(L.survival_page(lang, now=NOW))
            from ui import public
            for path in (L.PUB["en"], L.PUB["hr"]):
                public.drop_caches()
                code, raw, _ct = public.route(path)
                self.assertEqual(code, 200, path)
                self.assertNotIn(b"<form class=lt-ck", raw)
            public.drop_caches()

    def test_with_a_broken_check_module_the_page_renders_as_before(self):
        with mock.patch.object(ui, "ltcheck", types.SimpleNamespace(), create=True):
            for lang in ("en", "hr"):
                self._assert_plain(L.survival_page(lang, now=NOW))

    def test_text_keys_in_step(self):
        keys = ("ck_label", "ck_ph", "ck_btn", "ck_row", "ck_row_t")
        for k in keys:
            self.assertIn(k, L.T["en"], k)
            self.assertIn(k, L.T["hr"], k)
            self.assertNotIn("—", L.T["en"][k] + L.T["hr"][k])
        self.assertEqual(set(L.T["en"]), set(L.T["hr"]))


# ---------- the Hackathon page ----------------------------------------------------------------------------------------

def _section(html, start, end):
    return html.split(f"<h2 id={start} class=s>", 1)[1].split(f"<h2 id={end} class=s>", 1)[0]


class HackathonLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path)
        con = store.connect(cls.path)
        cls.day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
        con.execute("INSERT INTO calls VALUES (?,?,?)", (cls.day, "check", 1234))
        con.commit()
        con.close()

    @classmethod
    def tearDownClass(cls):
        TT.wait_for_tracker()   # the tracker may still be writing its copy next to this database
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        L.drop_cache()
        H._sol.update(t=0.0, db=None, data=None)

    def tearDown(self):
        self.env.stop()
        L.drop_cache()
        H._sol.update(t=0.0, db=None, data=None)

    def test_judges_and_solana_link_the_check_page_and_name_the_command(self):
        for lang in ("en", "hr"):
            html = H.page(lang)
            for start, end in (("solana", "judges"), ("judges", "readme")):
                sec = _section(html, start, end)
                self.assertIn(f'<a href="{C.PATHS[lang]}">{C.T[lang]["title"]}</a>', sec, (lang, start))
                self.assertIn("<code>python3 -m longtail.check &lt;mint&gt;</code>", sec, (lang, start))
            self.assertEqual(html.count(f'href="{C.PATHS[lang]}"'), 2)

    def test_check_row_in_the_coingecko_table(self):
        for lang, label in (("en", "Token check (on request)"), ("hr", "Provjera tokena (na zahtjev)")):
            sec = _section(H.page(lang), "coingecko", "solana")
            row = [r for r in re.findall(r"<tr>.*?</tr>", sec) if label in r]
            self.assertEqual(len(row), 1, lang)
            self.assertIn("1,234" if lang == "en" else "1.234", row[0])
            self.assertIn("/networks/solana/tokens/{token}/pools", row[0])

    def test_no_check_row_without_check_calls(self):
        p = os.path.join(self.tmp.name, "bez.db")
        build_db(p, counts={"pump.fun": 30}, calls_days=2, hostile=False)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            L.drop_cache()
            self.assertNotIn("Token check (on request)", H.page("en"))

    def test_without_the_check_module_no_line_and_no_break(self):
        with _NoCheckModule():
            for lang in ("en", "hr"):
                html = H.page(lang)
                self.assertNotIn(C.PATHS[lang], html)
                self.assertNotIn("longtail.check", html)
                self.assertIn(esc(H.T[lang]["sol_note"]), html)
                self.assertIn(esc(H.T[lang]["run_more"]), html)

    def test_judges_card_names_the_job(self):
        u = L.usage()
        self.assertEqual(u["jobs"].get("check"), 1234)
        html = L.api_page("en")
        self.assertIn("Token check (on request): 1,234 calls", html)
        self.assertIn("<th class=n>Token check</th>", html)


# ---------- the call counter ------------------------------------------------------------------------------------------

def _run_retry():
    """Run what the background timer runs, now, and cancel the scheduled timer so it does not fire later into another
    test's database."""
    t = K._cnt["timer"]
    if t is not None:
        t.cancel()
    K._retry()


def _check_rows(path):
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT day, n FROM calls WHERE job='check' ORDER BY day").fetchall()
    finally:
        con.close()


class Counter(TT.Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "survival.db")
        store.connect(self.path).close()
        os.environ["LONGTAIL_DB"] = self.path
        self.now = CREATED + 14 * 60
        self.day = time.strftime("%Y-%m-%d", time.gmtime(self.now))

    def tearDown(self):
        K.reset()
        super().tearDown()
        TT.wait_for_tracker()
        self.tmp.cleanup()

    def net(self, **kw):
        return Net(accounts={MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}, **kw)

    def test_live_check_counts_its_coingecko_calls_as_job_check(self):
        r = K.check(MINT, now=self.now, fetch=self.net(), client="10.0.0.1", ua=UA)
        self.assertEqual(r["state"], "graduated")
        self.assertEqual(r["calls"]["cg"], 2)
        self.assertEqual(_check_rows(self.path), [(self.day, 2)])
        self.assertEqual(K.pending_calls(), {})
        # the same token again: the cache answers, no call and no count
        r = K.check(MINT, now=self.now + 60, fetch=self.net(), client="10.0.0.1", ua=UA)
        self.assertEqual(r["calls"]["cg"], 0)
        self.assertEqual(_check_rows(self.path), [(self.day, 2)])
        # another day adds its own row next to the jobs' rows, which stay as they were
        con = sqlite3.connect(self.path)
        con.execute("INSERT INTO calls VALUES (?,?,?)", (self.day, "live", 7))
        con.commit()
        con.close()
        K.reset()
        K.check(MINT, now=self.now + 86400, fetch=self.net(), client="10.0.0.1", ua=UA)
        day2 = time.strftime("%Y-%m-%d", time.gmtime(self.now + 86400))
        self.assertEqual(_check_rows(self.path), [(self.day, 2), (day2, 2)])
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute("SELECT n FROM calls WHERE job='live'").fetchall(), [(7,)])
        con.close()

    def test_a_failed_request_is_counted_too(self):
        K.check(MINT, now=self.now, fetch=self.net(cg_err=TT.http(503)), client="10.0.0.1", ua=UA)
        self.assertEqual(_check_rows(self.path), [(self.day, 1)])   # one request sent, no retry

    def test_database_token_makes_no_call_and_no_count(self):
        con = sqlite3.connect(self.path)
        con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                    "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (GRAD_POOL, MINT, "T / SOL", "pumpswap", CREATED, CREATED, 6e-5, 60000, 12000, 7e-5, "pump.fun"))
        ts0 = CREATED - CREATED % 3600
        for i in range(3):
            con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (GRAD_POOL, ts0 + i * 3600, 6e-5, 7e-5, 5e-5,
                                                                       6e-5, 1000.0))
        con.commit()
        con.close()
        net = self.net(cg_err=AssertionError("no CoinGecko call for a database token"))
        r = K.check(MINT, now=CREATED + 4 * 3600, fetch=net, client="10.0.0.1", ua=UA)
        self.assertTrue(r["in_sample"])
        self.assertEqual(r["calls"]["cg"], 0)
        self.assertEqual(_check_rows(self.path), [])

    def test_invalid_and_bot_make_no_count(self):
        K.check("nope", now=self.now, fetch=self.net())
        K.check(MINT, now=self.now, fetch=self.net(), client="10.0.0.1", ua="Googlebot/2.1")
        self.assertEqual(_check_rows(self.path), [])

    def test_no_database_nothing_created_nothing_kept(self):
        missing = os.path.join(self.tmp.name, "nema", "survival.db")
        os.environ["LONGTAIL_DB"] = missing
        r = K.check(MINT, now=self.now, fetch=self.net(), client="10.0.0.1", ua=UA)
        self.assertEqual(r["calls"]["cg"], 2)
        self.assertFalse(os.path.exists(os.path.dirname(missing)))
        self.assertEqual(K.pending_calls(), {})

    def test_locked_database_waits_in_memory_and_is_written_once(self):
        lock = sqlite3.connect(self.path, isolation_level=None)
        lock.execute("BEGIN IMMEDIATE")   # the collector in the middle of a write
        try:
            t0 = time.monotonic()
            r = K.check(MINT, now=self.now, fetch=self.net(), client="10.0.0.1", ua=UA)
            took = time.monotonic() - t0
            self.assertEqual(r["state"], "graduated")
            self.assertLess(took, K.COUNT_WAIT_S + 2.0)                  # the check is not held up
            self.assertEqual(K.pending_calls(), {self.day: 2})
            self.assertIsNotNone(K._cnt["timer"])                        # a background retry is scheduled
            self.assertFalse(K.flush_calls(wait=0.05))
        finally:
            lock.execute("ROLLBACK")
            lock.close()
        self.assertEqual(_check_rows(self.path), [])
        _run_retry()                                                     # what the timer runs
        self.assertEqual(_check_rows(self.path), [(self.day, 2)])
        self.assertEqual(K.pending_calls(), {})
        self.assertTrue(K.flush_calls())                                 # nothing left: never written twice
        self.assertEqual(_check_rows(self.path), [(self.day, 2)])

    def test_concurrent_flushes_never_double_count(self):
        K._pend_add(self.now, 5)
        ts = [threading.Thread(target=K.flush_calls) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(_check_rows(self.path), [(self.day, 5)])

    def test_pending_keeps_only_the_last_days(self):
        os.environ["LONGTAIL_DB"] = os.path.join(self.tmp.name, "nema.db")
        for k in range(6):
            K._pend_add(self.now + k * 86400, 1)
        self.assertEqual(len(K.pending_calls()), K.PEND_DAYS)

    def test_database_without_the_counter_table(self):
        other = os.path.join(self.tmp.name, "drugo.db")
        con = sqlite3.connect(other)
        con.execute("CREATE TABLE x (a)")
        con.commit()
        con.close()
        os.environ["LONGTAIL_DB"] = other
        K._pend_add(self.now, 2)
        self.assertTrue(K.flush_calls())
        self.assertEqual(K.pending_calls(), {})
        con = sqlite3.connect(other)
        self.assertEqual([r[0] for r in con.execute("SELECT name FROM sqlite_master")], ["x"])   # nothing created
        con.close()

    # review of HK-PLUS-ULAZI: the counter must never make a visitor wait for the background retry, a check that sent
    # nothing must not wait for the collector's lock, and a request whose answer could not be read is still counted

    def test_a_visitor_never_waits_for_the_background_write(self):
        lock = sqlite3.connect(self.path, isolation_level=None)
        lock.execute("BEGIN IMMEDIATE")   # the collector in the middle of a step
        try:
            K._pend_add(self.now, 3)
            with mock.patch.object(K, "COUNT_RETRY_WAIT_S", 3.0):
                bg = threading.Thread(target=K._retry)   # what the timer runs: waits up to 3 s for the lock
                bg.start()
                time.sleep(0.2)
                t0 = time.monotonic()
                r = K.check(MINT, now=self.now, fetch=self.net(), client="10.0.0.3", ua=UA)
                took = time.monotonic() - t0
                bg.join()
        finally:
            lock.execute("ROLLBACK")
            lock.close()
        self.assertEqual(r["calls"]["cg"], 2)
        self.assertLess(took, K.COUNT_WAIT_S + 1.0)   # not the 3 s of the background write
        self.assertEqual(K.pending_calls(), {self.day: 5})
        _run_retry()
        self.assertEqual(_check_rows(self.path), [(self.day, 5)])

    def test_a_check_without_a_request_does_not_wait_for_the_lock(self):
        K._pend_add(self.now, 2)
        lock = sqlite3.connect(self.path, isolation_level=None)
        lock.execute("BEGIN IMMEDIATE")
        try:
            t0 = time.monotonic()
            r = K.check(MINT, now=self.now, fetch=self.net(), client="10.0.0.4", ua="Googlebot/2.1")   # no call
            took = time.monotonic() - t0
        finally:
            lock.execute("ROLLBACK")
            lock.close()
        self.assertEqual(r["calls"]["cg"], 0)
        self.assertLess(took, K.COUNT_WAIT_S * 0.7)
        self.assertEqual(K.pending_calls(), {self.day: 2})   # kept for the background retry
        _run_retry()
        self.assertEqual(_check_rows(self.path), [(self.day, 2)])

    def test_a_request_whose_answer_cannot_be_read_is_counted(self):
        bad = {"data": [{"type": "pool", "attributes": {"address": GRAD_POOL, "fdv_usd": "n/a"}}]}   # not a number
        r = K.check(MINT, now=self.now, fetch=self.net(pools=bad), client="10.0.0.5", ua=UA)
        self.assertEqual(r["calls"]["cg"], 1)
        self.assertEqual(K.stats()["cg"], 1)
        self.assertEqual(_check_rows(self.path), [(self.day, 1)])

    def test_page_check_is_counted(self):
        code, _body = C.handle("POST", C.PATHS["en"], {}, {"token": MINT}, "10.0.0.2", UA, "en", now=self.now,
                               fetch=self.net())
        self.assertEqual(code, 200)
        self.assertEqual(_check_rows(self.path), [(self.day, 2)])


# ---------- review findings: the servers ------------------------------------------------------------------------------

def _raw(port, request, timeout=8.0):
    """Send raw bytes, read until the server closes; None when no answer came in time."""
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    try:
        s.sendall(request)
        data = b""
        while True:
            try:
                chunk = s.recv(65536)
            except socket.timeout:
                return None
            if not chunk:
                return data
            data += chunk
    finally:
        s.close()


def _wired():
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run_ui.py"),
              encoding="utf-8") as f:
        return "ltcheck" in f.read()


@unittest.skipUnless(_wired(), "ui/ltcheck is not wired into run_ui.py")
class RunUiPost(TT.Base):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("DB_DIR", tempfile.mkdtemp())
        import run_ui
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def post(self, length, body=b""):
        req = (f"POST {C.PATHS['en']} HTTP/1.1\r\nHost: 127.0.0.1\r\nUser-Agent: {UA}\r\n"
               f"Content-Type: application/x-www-form-urlencoded\r\nContent-Length: {length}\r\n"
               f"Connection: close\r\n\r\n").encode() + body
        return _raw(self.srv.server_address[1], req)

    def test_bad_content_length_gets_the_page(self):
        for length in ("abc", "-1", "", "1e3"):
            data = self.post(length)
            self.assertIsNotNone(data, f"no answer for Content-Length {length!r}")
            head, _sep, html = data.partition(b"\r\n\r\n")
            self.assertTrue(head.startswith(b"HTTP/1.0 200") or head.startswith(b"HTTP/1.1 200"), (length, head[:40]))
            self.assertIn(b"x-robots-tag: noindex, nofollow", head.lower())
            self.assertIn(b'data-state="invalid"', html, length)
        self.urlopen.assert_not_called()

    def test_good_and_capped_body_still_work(self):
        body = b"token=nope"
        data = self.post(str(len(body)), body)
        self.assertIn(b'data-state="invalid"', data)
        self.assertNotIn(b"nope", data.partition(b"\r\n\r\n")[2])

    def test_head_never_starts_a_check(self):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        c.request("HEAD", f"{C.PATHS['en']}?token={MINT}", headers={"User-Agent": UA})
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.read(), b"")
        c.close()
        self.assertEqual(K.stats()["checks"], 0)
        self.urlopen.assert_not_called()


class ServeHead(TT.Base):
    @classmethod
    def setUpClass(cls):
        from longtail import serve
        cls.srv = serve.make_server(port=0)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, method, path):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        c.request(method, path, headers={"User-Agent": UA})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, data

    def test_head_never_starts_a_check(self):
        for path in (C.PATHS["en"], C.PATHS["hr"]):
            for q in (f"?token={MINT}", f"?pool={GRAD_POOL}"):
                st, h, data = self.req("HEAD", path + q)
                self.assertEqual(st, 200)
                self.assertEqual(data, b"")
                self.assertEqual(h.get("x-robots-tag"), "noindex, nofollow")
                self.assertEqual(h.get("cache-control"), "no-store")
        self.assertEqual(K.stats()["checks"], 0)
        self.urlopen.assert_not_called()

    def test_get_with_the_token_still_checks(self):
        st, _h, data = self.req("GET", f"{C.PATHS['en']}?token=nope")
        self.assertEqual(st, 200)
        self.assertIn(b'data-state="invalid"', data)
        self.assertEqual(K.stats()["checks"], 1)


if __name__ == "__main__":
    unittest.main()
