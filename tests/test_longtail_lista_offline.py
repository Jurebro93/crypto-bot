"""The judges' sample list served by the live site (HK-LISTA, 8.12.2026), offline.

/graduation-survival/sample.tsv answers, from the tracker's read-only connection, exactly what longtail/sample.py
export_list writes for the newest UTC day whose graduations are all at least 9 days old, at most 200 rows, under one
`#` comment line: text/plain, X-Robots-Tag noindex, nofollow, an hour in caches, never in the sitemap or robots.txt,
503 (never 500) when the store is missing, empty or unreadable, no column but pool, token, launchpad and created_ts.
`run_longtail.py sample --fetch-list` downloads it (one keyless GET, patched here), checks it with read_list, writes it
only when it is valid and continues as `sample`. The three tracker pages still answer 200 with noindex."""
import calendar
import errno
import http.client
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from longtail import collect, sample, store  # noqa: E402
from longtail.gecko import Gecko  # noqa: E402
from ui import longtailpub as L  # noqa: E402

import run_longtail  # noqa: E402

DAY = 86400
NOW = int(time.time())
TARGET = (NOW - 10 * DAY) // DAY * DAY    # the UTC day that holds "10 days ago": every graduation of it is old enough
OLDER = TARGET - 3 * DAY
HEAD = re.compile(r"# MemeSonar graduation survival sample: graduations recorded on (\d{4}-\d{2}-\d{2}) UTC, "
                  r"(\d+) pools; public on-chain identifiers only")
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
LP = {"pump.fun": ("pumpswap", "pump"), "letsbonk": ("raydium", "bonk"), "bags": ("meteora-damm-v2", "BAGS")}
NAME = "SecretName / SOL"
LIST_URL = "https://list.example.invalid/graduation-survival/sample.tsv"


def _addr(rng, suffix=""):
    return "".join(rng.choice(B58) for _ in range(44 - len(suffix))) + suffix


def build_store(path, n_target=250, young=True):
    """Made-up graduations (no real pool, mint or wallet): n_target on the 10-day-old UTC day (three launchpads, one
    row of an unknown DEX, one without a launchpad column value), 5 on an older day, young ones on the day that holds
    "9 days ago" and 2 days ago, plus wallet tables (early_trades, snipers) whose addresses must never be served.
    Returns (expected rows of the target day oldest first, wallets, young pools)."""
    rng = random.Random(11)
    con = store.connect(path)
    rows = []
    lps = list(LP)
    for i in range(n_target):
        lp = lps[i % 3]
        dex, suf = LP[lp]
        pool, tok, ts = _addr(rng), _addr(rng, suf), TARGET + 600 + i * 60
        con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, launchpad) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (pool, tok, NAME, dex, ts, ts + 60, 4.2e-5, 42000.0,
                                                   None if i == 7 else lp))
        rows.append((pool, tok, lp, ts))
    con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, launchpad) VALUES (?,?,?,?,?,?,?)",
                (_addr(rng), _addr(rng), NAME, "orca", TARGET + 30, TARGET + 90, None))   # unknown DEX: skipped
    for i in range(5):
        con.execute("INSERT INTO pools (pool, token, dex, created_ts, first_seen_ts, launchpad) VALUES (?,?,?,?,?,?)",
                    (_addr(rng), _addr(rng, "BAGS"), "meteora-damm-v2", OLDER + 3600 * i, OLDER, "bags"))
    youngs = []
    if young:
        limit = (NOW - 9 * DAY) // DAY * DAY
        for ts in (limit + 60, NOW - 2 * DAY, NOW - 3600):
            p = _addr(rng)
            youngs.append(p)
            con.execute("INSERT INTO pools (pool, token, dex, created_ts, first_seen_ts, launchpad) "
                        "VALUES (?,?,?,?,?,?)", (p, _addr(rng, "pump"), "pumpswap", ts, ts, "pump.fun"))
    wallets = [_addr(rng) for _ in range(6)]
    for k, (pool, _tok, _lp, ts) in enumerate(rows[:6]):
        con.execute("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                    (pool, f"tx{k}", wallets[k], ts + 5, "buy", 120.0, 0.6, 1e6))
        con.execute("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)", (pool, 40, 25, 9000.0, 0.4, 0.3, 1))
    con.commit()
    con.close()
    known = sorted(rows, key=lambda r: (r[3], r[0]))
    return known[:200], wallets, youngs


def _bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _data_lines(text):
    return [ln for ln in text.splitlines() if ln and not ln.startswith("#")]


class _ListResp:
    def __init__(self, body, status=200):
        self._b, self.status = body, status

    def read(self, n=-1):
        return self._b if n is None or n < 0 else self._b[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _ListServer:
    """urlopen for --fetch-list: serves one body at LIST_URL, records every request."""

    def __init__(self, body=None, error=None):
        self.body, self.error, self.reqs = body, error, []

    def __call__(self, req, timeout=None):
        self.reqs.append(req)
        if self.error is not None:
            raise self.error
        if req.full_url != LIST_URL:
            raise AssertionError("unexpected request " + req.full_url)
        return _ListResp(self.body)


class _Json:
    def __init__(self, data):
        self._b = json.dumps(data).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _empty_gecko(req, timeout=None):
    """The public API answering nothing for any pool (they drop out of the numbers, as in production)."""
    url = req.full_url
    if "/pools/multi/" in url:
        return _Json({"data": []})
    if "/ohlcv/hour" in url:
        return _Json({"data": {"attributes": {"ohlcv_list": []}}})
    raise AssertionError("unexpected request " + url)


class _Clock:
    """ui.longtailpub's `time` with the clock at NOW, the moment the store above is built around: a run that crosses
    a UTC midnight between loading this file and running a test must not move the served day (8.12., review)."""

    def __getattr__(self, name):
        return getattr(time, name)

    @staticmethod
    def time():
        return float(NOW)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "survival.db")
        cls.expected, cls.wallets, cls.youngs = build_store(cls.db)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db})
        self.env.start()
        self.clock = mock.patch.object(L, "time", _Clock())
        self.clock.start()
        L.drop_cache()

    def tearDown(self):
        self.clock.stop()
        self.env.stop()
        L.drop_cache()


class Body(Base):
    def test_comment_line_then_the_export_with_four_columns(self):
        code, body = L.sample_tsv()
        self.assertEqual(code, 200)
        text = body.decode("utf-8")
        lines = text.splitlines()
        m = HEAD.fullmatch(lines[0])
        self.assertIsNotNone(m, lines[0])
        self.assertTrue(lines[1].startswith("# rule: every graduation the tracker recorded"), lines[1])
        self.assertEqual(lines[2], "# columns: " + "\t".join(sample.COLUMNS))
        rows = _data_lines(text)
        self.assertEqual(int(m.group(2)), len(rows))
        for ln in rows:
            parts = ln.split("\t")
            self.assertEqual(len(parts), 4, ln)
            self.assertIn(parts[2], collect.LAUNCHPADS)
            int(parts[3])
        # the body is exactly the comment line plus what export_list writes for that day
        con = sample.open_ro(self.db)
        try:
            exported = sample.export_list(con, m.group(1), cap=200, now=None)
        finally:
            con.close()
        strip = lambda t: re.sub(r"exported \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", "exported", t)  # noqa: E731
        self.assertEqual(strip(text.split("\n", 1)[1]), strip(exported))
        # and read_list takes it as it is
        p = os.path.join(self.tmp, "served.tsv")
        with open(p, "wb") as f:
            f.write(body)
        self.assertEqual(len(sample.read_list(p)), len(rows))

    def test_the_day_is_the_newest_one_at_least_nine_days_old(self):
        code, body = L.sample_tsv()
        self.assertEqual(code, 200)
        text = body.decode("utf-8")
        day = HEAD.fullmatch(text.splitlines()[0]).group(1)
        start = calendar.timegm(time.strptime(day, "%Y-%m-%d"))
        self.assertEqual(start, TARGET)
        self.assertLessEqual(start + DAY, time.time() - 9 * DAY)   # the whole day is at least 9 days old
        for ln in _data_lines(text):
            ts = int(ln.split("\t")[3])
            self.assertTrue(TARGET <= ts < TARGET + DAY, ln)
            self.assertLessEqual(ts, time.time() - 9 * DAY)
        for p in self.youngs:
            self.assertNotIn(p, text)

    def test_nine_day_boundary(self):
        # exactly 9 days after the target day ends, that day is old enough; a second earlier it is not, and the older
        # day with graduations is served instead
        at = L.sample_text(self.db, now=TARGET + DAY + 9 * DAY)
        self.assertIn(time.strftime("recorded on %Y-%m-%d UTC", time.gmtime(TARGET)), at)
        before = L.sample_text(self.db, now=TARGET + DAY + 9 * DAY - 1)
        self.assertIn(time.strftime("recorded on %Y-%m-%d UTC, 5 pools", time.gmtime(OLDER)), before)
        self.assertIsNone(L.sample_text(self.db, now=OLDER + 9 * DAY))   # nothing old enough yet

    def test_at_most_200_rows_oldest_first(self):
        _code, body = L.sample_tsv()
        rows = [tuple(ln.split("\t")) for ln in _data_lines(body.decode("utf-8"))]
        self.assertEqual(len(rows), 200)
        self.assertEqual(rows, [(p, t, lp, str(ts)) for p, t, lp, ts in self.expected])

    def test_only_public_columns_never_a_wallet(self):
        _code, body = L.sample_tsv()
        text = body.decode("utf-8")
        for w in self.wallets:
            self.assertNotIn(w, text)
        self.assertNotIn(NAME, text)
        self.assertNotIn("42000", text)
        self.assertNotIn("4.2e-05", text)
        con = sample.open_ro(self.db)
        try:
            known = {(r["pool"], r["token"]) for r in con.execute("SELECT pool, token FROM pools")}
        finally:
            con.close()
        for ln in _data_lines(text):
            pool, tok, _lp, _ts = ln.split("\t")
            self.assertIn((pool, tok), known)
        self.assertEqual(sample.COLUMNS, ("pool", "token", "launchpad", "created_ts"))

    def test_read_only_no_network_and_kept_an_hour(self):
        before = _bytes(self.db)
        files = sorted(os.listdir(self.tmp))

        def no_net(*a, **k):
            raise AssertionError("no network call")

        with mock.patch("urllib.request.urlopen", no_net), mock.patch("socket.create_connection", no_net):
            code, body = L.sample_tsv()
        self.assertEqual(code, 200)
        self.assertEqual(_bytes(self.db), before)
        self.assertEqual(sorted(os.listdir(self.tmp)), files)   # no ui_survival.json, no journal, nothing new
        opened = []
        real = L._ro

        def counting(path=None):
            opened.append(path)
            return real(path)

        with mock.patch.object(L, "_ro", counting):
            self.assertEqual(L.sample_tsv(), (200, body))
            self.assertEqual(opened, [])                    # within the hour: from memory
            L._sample_mem["t"] -= L.SAMPLE_TTL_S + 1
            self.assertEqual(L.sample_tsv()[0], 200)
            self.assertEqual(len(opened), 1)                # after it: read again


class Unavailable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        L.drop_cache()
        self.addCleanup(L.drop_cache)

    def _answer(self, path):
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": path}):
            L.drop_cache()
            return L.sample_tsv()

    def test_empty_or_unreadable_store_is_503_with_one_sentence(self):
        missing = os.path.join(self.tmp, "nema", "survival.db")
        zero = os.path.join(self.tmp, "zero.db")
        open(zero, "wb").close()
        empty = os.path.join(self.tmp, "empty.db")
        store.connect(empty).close()
        garbage = os.path.join(self.tmp, "garbage.db")
        with open(garbage, "wb") as f:
            f.write(b"this is not a database at all " * 200)
        young = os.path.join(self.tmp, "young.db")
        con = store.connect(young)
        con.execute("INSERT INTO pools (pool, token, dex, created_ts, launchpad) VALUES "
                    "('P1', 'M1pump', 'pumpswap', ?, 'pump.fun')", (NOW - 2 * DAY,))
        con.commit()
        con.close()
        for p in (missing, zero, empty, garbage, young):
            code, body = self._answer(p)
            self.assertEqual(code, 503, p)
            self.assertEqual(body, L.SAMPLE_UNAVAILABLE)
        self.assertFalse(os.path.exists(os.path.dirname(missing)))   # nothing created
        text = L.SAMPLE_UNAVAILABLE.decode()
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(text.strip().count("."), 1)
        self.assertTrue(text.strip().endswith("."))

    def test_a_broken_read_is_503_not_500(self):
        p = os.path.join(self.tmp, "s.db")
        build_store(p, n_target=3, young=False)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}), \
                mock.patch.object(sample, "export_list", side_effect=RuntimeError("boom")), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(L.sample_tsv(), (503, L.SAMPLE_UNAVAILABLE))

    def test_503_is_not_kept(self):
        p = os.path.join(self.tmp, "later.db")
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
            self.assertEqual(L.sample_tsv()[0], 503)
            build_store(p, n_target=3, young=False)
            code, body = L.sample_tsv()
            self.assertEqual(code, 200)
            # no day has SAMPLE_MIN_ROWS rows: the fullest old-enough day (5 rows) is served, not the newest (3)
            self.assertEqual(len(_data_lines(body.decode())), 5)


class DayRule(unittest.TestCase):
    """9.12. (the live list had 1 row): the newest old-enough day with at least SAMPLE_MIN_ROWS rows within the
    look-back, else the day with the most rows (the newer one on a tie)."""
    NOW2 = 1796814000 // DAY * DAY + 11 * 3600            # 9 Dec 2026 11:00 UTC
    LIMIT = (NOW2 - 9 * DAY) // DAY * DAY                 # the first day that is not old enough

    def make(self, per_day):
        """per_day: {days before LIMIT (1 = the newest old-enough day, 0 or less = too young): rows}"""
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        db = os.path.join(tmp, "survival.db")
        con = store.connect(db)
        i = 0
        for back, n in per_day.items():
            start = self.LIMIT - back * DAY
            for j in range(n):
                i += 1
                con.execute("INSERT INTO pools (pool, token, dex, created_ts, first_seen_ts, launchpad) VALUES "
                            "(?,?,?,?,?,?)", (f"P{i:040d}", f"T{i:039d}pump", "pumpswap", start + 60 * j + 30,
                                              start + 60 * j + 90, "pump.fun"))
        con.commit()
        con.close()
        return db

    def day(self, text):
        return HEAD.fullmatch(text.splitlines()[0]).groups()

    def back(self, n):
        return time.strftime("%Y-%m-%d", time.gmtime(self.LIMIT - n * DAY))

    def test_a_thin_newest_day_gives_way_to_the_newest_full_one(self):
        db = self.make({1: 1, 2: 7, 4: 60, 6: 120, -1: 500})
        self.assertEqual(self.day(L.sample_text(db, now=self.NOW2)), (self.back(4), "60"))

    def test_without_a_full_day_the_fullest_newer_one_on_a_tie(self):
        db = self.make({1: 1, 3: 30, 5: 12, 8: 30})
        self.assertEqual(self.day(L.sample_text(db, now=self.NOW2)), (self.back(3), "30"))

    def test_a_full_newest_day_is_kept(self):
        db = self.make({1: 80, 2: 200})
        self.assertEqual(self.day(L.sample_text(db, now=self.NOW2)), (self.back(1), "80"))

    def test_nothing_old_enough(self):
        db = self.make({-1: 100, 0: 100})
        self.assertIsNone(L.sample_text(db, now=self.NOW2))


class Indexing(unittest.TestCase):
    def test_not_in_sitemap_not_allowed_in_robots_not_indexable(self):
        from ui import public, seoindex
        path = L.SAMPLE["en"]
        self.assertEqual(path, "/graduation-survival/sample.tsv")
        public.drop_caches()
        sm = public.route("/sitemap.xml")[1].decode()
        rb = public.route("/robots.txt")[1].decode()
        self.assertNotIn("sample.tsv", sm)
        self.assertNotIn("sample.tsv", public.sitemap())
        self.assertNotIn("sample.tsv", rb)
        allow = [ln[len("Allow: "):] for ln in rb.splitlines() if ln.startswith("Allow: ")]
        self.assertEqual([a for a in allow if (path == a.rstrip("$") if a.endswith("$") else path.startswith(a))], [])
        self.assertFalse(seoindex.indexable(path))
        urls = {u for en, hr, _p, _m in seoindex.core_urls() for u in (en, hr) if u}
        self.assertFalse(any("sample.tsv" in u for u in urls))
        public.drop_caches()

    def test_english_only_and_a_public_path(self):
        import run_ui
        self.assertEqual(list(L.SAMPLE), ["en"])
        self.assertTrue(run_ui.PUBLIC_PATH.match(L.SAMPLE["en"]))
        self.assertEqual(run_ui.slash_redirect(L.SAMPLE["en"] + "/"), L.SAMPLE["en"])
        self.assertIsNone(L.public_route(L.SAMPLE["en"]))   # not an HTML page of ui/public.route
        self.assertEqual(sample.LIST_URL, "https://memesonar.app" + L.SAMPLE["en"])


class Server(Base):
    """Through run_ui: the list's status and headers, the 503, HEAD, and the three tracker pages unchanged."""
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ.setdefault("DB_DIR", cls.tmp)
        import run_ui
        cls.run_ui = run_ui
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        super().tearDownClass()

    def _req(self, method, path, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=60)
        c.request(method, path, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def test_sample_route(self):
        st, hd, body = self._req("GET", L.SAMPLE["en"])
        self.assertEqual(st, 200)
        self.assertEqual(hd.get("Content-Type"), "text/plain; charset=utf-8")
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(hd.get("Cache-Control"), "public, max-age=3600")
        self.assertNotIn("Set-Cookie", hd)
        text = body.decode("utf-8")
        self.assertIsNotNone(HEAD.fullmatch(text.splitlines()[0]))
        self.assertEqual(len(_data_lines(text)), 200)
        st, hd, body = self._req("HEAD", L.SAMPLE["en"])
        self.assertEqual((st, body), (200, b""))
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        st, hd, _b = self._req("GET", L.SAMPLE["en"] + "/")
        self.assertEqual(st, 301)
        self.assertTrue(hd.get("Location", "").endswith(L.SAMPLE["en"]))

    def test_gzip_when_asked(self):
        import gzip
        st, hd, body = self._req("GET", L.SAMPLE["en"], {"Accept-Encoding": "gzip"})
        self.assertEqual(st, 200)
        self.assertEqual(hd.get("Content-Encoding"), "gzip")
        self.assertIsNotNone(HEAD.fullmatch(gzip.decompress(body).decode().splitlines()[0]))

    def test_empty_store_is_503_never_500(self):
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp, "nema.db")}):
            L.drop_cache()
            st, hd, body = self._req("GET", L.SAMPLE["en"])
        self.assertEqual(st, 503)
        self.assertEqual(body, L.SAMPLE_UNAVAILABLE)
        self.assertEqual(hd.get("Content-Type"), "text/plain; charset=utf-8")
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(hd.get("Cache-Control"), "no-store")

    def test_a_crash_behind_the_route_is_503_never_500(self):
        with mock.patch.object(L, "sample_tsv", side_effect=RuntimeError("boom")), redirect_stdout(io.StringIO()):
            st, hd, body = self._req("GET", L.SAMPLE["en"])
        self.assertEqual(st, 503)
        self.assertEqual(body, L.SAMPLE_UNAVAILABLE)
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")

    def test_tracker_routes_still_200_and_noindex(self):
        from ui import public
        public.drop_caches()
        for path in ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage"):
            st, hd, html = self._req("GET", path)
            self.assertEqual(st, 200, path)
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, follow", path)
            self.assertIn(b"noindex", html)
            self.assertTrue(hd.get("Content-Type", "").startswith("text/html"), path)
        public.drop_caches()


class FetchList(Base):
    def _body(self):
        code, body = L.sample_tsv()
        self.assertEqual(code, 200)
        return body

    def test_fetch_writes_and_validates_the_file(self):
        body = self._body()
        srv = _ListServer(body)
        out = os.path.join(self.tmp, "got", "sample_pools.tsv")
        rows = sample.fetch_list(LIST_URL, out, opener=srv)
        self.assertEqual(len(rows), 200)
        with open(out, "rb") as f:
            self.assertEqual(f.read(), body)
        self.assertEqual(sample.read_list(out), rows)
        self.assertEqual(len(srv.reqs), 1)
        req = srv.reqs[0]
        self.assertEqual(req.get_method(), "GET")
        hdrs = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(set(hdrs), {"user-agent", "accept"})   # no key, no cookie, no authorization
        self.assertFalse(os.path.exists(out + ".part"))

    def test_bad_answers_write_nothing(self):
        out = os.path.join(self.tmp, "bad", "sample_pools.tsv")
        html = b"<!doctype html><html><body>Just a moment...</body></html>"
        cases = [_ListServer(html), _ListServer(b"# only a comment\n"),
                 _ListServer(error=urllib.error.HTTPError(LIST_URL, 503, "Service Unavailable", {},
                                                          io.BytesIO(L.SAMPLE_UNAVAILABLE))),
                 _ListServer(error=urllib.error.URLError("no route to host")),
                 _ListServer(b"P\tM\tnot-a-launchpad\t123\n")]
        for srv in cases:
            with self.assertRaises(sample.FetchError) as cm:
                sample.fetch_list(LIST_URL, out, opener=srv)
            msg = str(cm.exception)
            self.assertNotIn("\n", msg)
            self.assertIn(LIST_URL, msg)
            self.assertFalse(os.path.exists(out), msg)
            self.assertFalse(os.path.exists(out + ".part"), msg)

    def test_a_failed_write_is_one_line_and_leaves_no_part_file(self):
        # 8.12. (review): a full disk, a file where the folder should be, or a folder where the list should be was a
        # traceback (and a half-written .part file stayed); now it is one line and nothing is left behind
        body = self._body()
        blocker = os.path.join(self.tmp, "blocker")
        with open(blocker, "w") as f:
            f.write("x")
        in_the_way = os.path.join(self.tmp, "a-folder")
        os.makedirs(in_the_way, exist_ok=True)
        real_open = open

        def full_disk(p, mode="r", *a, **k):
            f = real_open(p, mode, *a, **k)
            if "w" not in mode:
                return f

            class _Full:
                def __enter__(self):
                    return self

                def __exit__(self, *e):
                    f.close()
                    return False

                def write(self, data):
                    f.write(data[:10])
                    f.flush()
                    raise OSError(errno.ENOSPC, "No space left on device")
            return _Full()

        full = os.path.join(self.tmp, "full", "sample_pools.tsv")
        cases = [(os.path.join(blocker, "sample_pools.tsv"), None), (full, full_disk), (in_the_way, None)]
        msgs = {}
        for out, opener_patch in cases:
            with mock.patch.object(sample, "open", opener_patch or real_open, create=True):
                with self.assertRaises(sample.FetchError) as cm:
                    sample.fetch_list(LIST_URL, out, opener=_ListServer(body))
            msg = msgs[out] = str(cm.exception)
            self.assertNotIn("\n", msg)
            self.assertTrue(msg.startswith(f"could not write {out} ("), msg)
            self.assertFalse(os.path.exists(out + ".part"), msg)
        self.assertIn("No space left on device", msgs[full])
        self.assertFalse(os.path.exists(full))
        self.assertTrue(os.path.isdir(in_the_way))
        self.assertEqual(os.listdir(in_the_way), [])


class Cli(Base):
    def setUp(self):
        super().setUp()
        self.work = tempfile.mkdtemp()
        self.cwd = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(shutil.rmtree, self.work, True)
        self.addCleanup(os.chdir, self.cwd)

    def _gecko(self, made):
        def gecko(**kw):
            made.append(kw)
            return Gecko(min_gap=0, opener=_empty_gecko, **kw)
        return gecko

    def test_fetch_list_then_sample(self):
        code, body = L.sample_tsv()
        self.assertEqual(code, 200)
        srv, made, out = _ListServer(body), [], io.StringIO()
        with mock.patch("urllib.request.urlopen", srv), \
                mock.patch.object(run_longtail, "Gecko", side_effect=self._gecko(made)), \
                mock.patch.object(run_longtail, "Rpc", side_effect=AssertionError("no rpc")), \
                mock.patch.dict(os.environ, {"LONGTAIL_OWN_FROM": "never", "LONGTAIL_CG_KEY": "CG-secret"}), redirect_stdout(out):
            rc = run_longtail.main(["sample", "--fetch-list", "--list-url", LIST_URL, "--list", "l.tsv",
                                    "--dir", "smp"])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertEqual(len(srv.reqs), 1)                       # one GET for the list
        with open("l.tsv", "rb") as f:
            self.assertEqual(f.read(), body)
        self.assertIn(f"sample: downloaded 200 graduations from {LIST_URL} to l.tsv", out.getvalue())
        self.assertEqual(made, [{"key": "", "demo": False}])     # then the keyless sample, as without --fetch-list
        self.assertTrue(os.path.exists(os.path.join("smp", "site", "index.html")))
        import sqlite3
        con = sqlite3.connect(os.path.join("smp", "survival.db"))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 200)
        con.close()

    def test_default_list_path_and_url(self):
        srv, out = _ListServer(error=urllib.error.URLError("offline")), io.StringIO()
        with mock.patch("urllib.request.urlopen", srv), redirect_stdout(out), \
                mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")):
            rc = run_longtail.main(["sample", "--fetch-list"])
        self.assertEqual(rc, 2)
        self.assertEqual(srv.reqs[0].full_url, sample.LIST_URL)
        self.assertEqual(run_longtail.SAMPLE_LIST, os.path.join("longtail", "sample_pools.tsv"))

    def test_failure_is_one_line_and_writes_nothing(self):
        err = urllib.error.HTTPError(LIST_URL, 503, "Service Unavailable", {}, io.BytesIO(L.SAMPLE_UNAVAILABLE))
        srv, out = _ListServer(error=err), io.StringIO()
        with mock.patch("urllib.request.urlopen", srv), redirect_stdout(out), \
                mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")):
            rc = run_longtail.main(["sample", "--fetch-list", "--list-url", LIST_URL, "--list", "l.tsv"])
        self.assertEqual(rc, 2)
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("sample --fetch-list: "), lines[0])
        self.assertIn("503", lines[0])
        self.assertEqual(os.listdir(self.work), [])

    def test_a_list_that_cannot_be_written_is_one_line(self):
        _code, body = L.sample_tsv()
        with open("blk", "w") as f:   # a file where the list's folder should be
            f.write("x")
        out = io.StringIO()
        with mock.patch("urllib.request.urlopen", _ListServer(body)), redirect_stdout(out), \
                mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")):
            rc = run_longtail.main(["sample", "--fetch-list", "--list-url", LIST_URL,
                                    "--list", os.path.join("blk", "l.tsv")])
        self.assertEqual(rc, 2)
        lines = out.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("sample --fetch-list: could not write "), lines[0])
        self.assertEqual(sorted(os.listdir(self.work)), ["blk"])

    def test_an_existing_list_is_not_downloaded_again(self):
        code, body = L.sample_tsv()
        with open("l.tsv", "wb") as f:
            f.write(body)
        made, out = [], io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no download")), \
                mock.patch.object(run_longtail, "Gecko", side_effect=self._gecko(made)), redirect_stdout(out):
            rc = run_longtail.main(["sample", "--fetch-list", "--list", "l.tsv", "--dir", "smp"])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertEqual(len(made), 1)

    def test_without_fetch_list_the_message_names_it(self):
        out = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no download")), redirect_stdout(out), \
                mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")):
            rc = run_longtail.main(["sample", "--list", "missing.tsv"])
        self.assertEqual(rc, 2)
        self.assertIn("--fetch-list", out.getvalue())
        self.assertEqual(os.listdir(self.work), [])


if __name__ == "__main__":
    unittest.main()
