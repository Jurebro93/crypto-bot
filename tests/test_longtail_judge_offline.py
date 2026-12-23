"""The keyless judge path of the Graduation Survival Tracker (HK-BEZKLJUCA, 8.12.2026), offline:
longtail/serve.py serves only the three tracker pages (noindex, follow; / -> 302; anything else 404) and writes no file
but longtailpub's cache; longtail/sample.py reads and exports the list (four public columns, read-only database) and
loads it with a keyless client (ceil(N/30) + N calls, no wallet or holder table touched); run_longtail.py sample / serve
never build the environment's client and never create longtail_data/; longtail/report.py is honest when empty.
14.12.2026 (review of the judge path): the load keeps to the public API's limit of about 10 calls a minute, waits out
"too many requests" and reads the same pool again, and a limit that does not lift is one line and exit 1 (never a
traceback), after which the same command continues with the pools it has not read."""
import http.client
import io
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from longtail import analyze, collect, report, store  # noqa: E402
from longtail.gecko import PUBLIC, Gecko  # noqa: E402
from test_longtailui_offline import NOW, build_db  # noqa: E402

import run_longtail  # noqa: E402

WSOL = "So11111111111111111111111111111111111111112"
# made-up addresses (not real pools, mints or wallets), each with its launchpad's suffix
FAKE = [("PooLa1111111111111111111111111111111111111", "MintA111111111111111111111111111111111pump", "pump.fun"),
        ("PooLb2222222222222222222222222222222222222", "MintB2222222222222222222222222222222222bonk", "letsbonk"),
        ("PooLc3333333333333333333333333333333333333", "MintC3333333333333333333333333333333333BAGS", "bags")]


class _Resp:
    def __init__(self, data):
        self._b = json.dumps(data).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    """urlopen for a keyless Gecko: pools/multi and hourly OHLCV from fixed data; records every request."""

    def __init__(self, created, empty=()):
        self.created, self.empty, self.reqs = created, set(empty), []

    def __call__(self, req, timeout=None):
        self.reqs.append(req)
        url = req.full_url
        if "/pools/multi/" in url:
            addrs = url.split("/pools/multi/", 1)[1].split("?")[0].split(",")
            data = []
            for pool, tok, lp in FAKE:
                if pool in addrs and pool not in self.empty:
                    data.append({"attributes": {"address": pool, "name": f"T{lp[:3]} / SOL",
                                                "pool_created_at": None, "base_token_price_usd": "0.00004",
                                                "fdv_usd": "40000", "reserve_in_usd": "9000",
                                                "volume_usd": {"h1": "100", "h24": "2000"},
                                                "transactions": {"h1": {"buys": 1, "sells": 1}}},
                                 "relationships": {"base_token": {"data": {"id": "solana_" + tok}},
                                                   "quote_token": {"data": {"id": "solana_" + WSOL}},
                                                   "dex": {"data": {"id": collect.LAUNCHPADS[lp][0]}}}})
            return _Resp({"data": data})
        if "/ohlcv/hour" in url:
            pool = url.split("/pools/", 1)[1].split("/", 1)[0]
            if pool in self.empty:
                return _Resp({"data": {"attributes": {"ohlcv_list": []}}})
            c0 = self.created - self.created % 3600
            rows = [[c0 + h * 3600, 5e-5, 6e-5, 4e-5, 5e-5 * (1 - h / 400), 3000] for h in range(170)]
            return _Resp({"data": {"attributes": {"ohlcv_list": rows[::-1]}}})
        raise AssertionError("unexpected request " + url)


class Limited:
    """A FakeOpener behind the public API's limit: "too many requests" (HTTP 429) whenever refuse(url) says so."""

    def __init__(self, inner, refuse):
        self.inner, self.refuse, self.refused = inner, refuse, 0

    def __call__(self, req, timeout=None):
        if self.refuse(req.full_url):
            self.refused += 1
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b""))
        return self.inner(req, timeout)


def _hour_path(pool):
    return f"/pools/{pool}/ohlcv/hour"


def _write_list(path, created, rows=FAKE):
    with open(path, "w") as f:
        f.write("# rule: test list\n")
        for pool, tok, lp in rows:
            f.write(f"{pool}\t{tok}\t{lp}\t{created}\n")


class Serve(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.dbdir = os.path.join(cls.tmp, "sample")
        os.makedirs(cls.dbdir)
        cls.db = os.path.join(cls.dbdir, "survival.db")
        build_db(cls.db)
        con = sqlite3.connect(cls.db)
        con.row_factory = sqlite3.Row
        from ui import longtailpub as L
        cls.n = L.compute(con)["n"]
        con.close()
        cls.cwd = os.getcwd()
        cls.work = os.path.join(cls.tmp, "cwd")
        os.makedirs(cls.work)
        os.chdir(cls.work)
        cls.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": ""})
        cls.env.start()
        from longtail import serve
        cls.srv = serve.make_server(port=0, db=cls.db)
        cls.port = cls.srv.server_address[1]
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.env.stop()
        from ui import longtailpub as L
        L.drop_cache()
        os.chdir(cls.cwd)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("GET", path)
        r = c.getresponse()
        body = r.read().decode()
        c.close()
        return r, body

    def test_three_pages_noindex_follow_with_numbers(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")):
            for path in ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage"):
                r, body = self.get(path)
                self.assertEqual(r.status, 200, path)
                self.assertEqual(r.getheader("X-Robots-Tag"), "noindex, follow", path)
                self.assertIn("text/html", r.getheader("Content-Type"))
                if path != "/graduation-survival/api-usage":
                    self.assertIn(str(self.n), body, path)
                else:
                    self.assertIn("CoinGecko", body)

    def test_root_redirects_and_rest_is_404(self):
        r, _ = self.get("/")
        self.assertEqual(r.status, 302)
        self.assertEqual(r.getheader("Location"), "/graduation-survival")
        for path in ("/tokens", "/run_ui.py", "/longtail_data/survival.db", "/../survival.db"):
            r, body = self.get(path)
            self.assertEqual(r.status, 404, path)
            self.assertIn("/graduation-survival", body)
            self.assertIn("https://memesonar.app", body)
            self.assertNotIn("survival.db", body)

    def test_the_404_lists_every_page_the_server_answers(self):
        """14.12. (clean-clone run): the message named the three tracker pages, not the token check pages."""
        from longtail import serve
        from ui import ltcheck
        r, body = self.get("/tokens")
        self.assertEqual(r.status, 404)
        listed = [ln.strip() for ln in body.splitlines() if ln.startswith("  /")]
        self.assertEqual(listed, list(serve.PAGES) + [ltcheck.PATHS["en"], ltcheck.PATHS["hr"]])
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")):
            for path in listed:   # every path the message names is answered (the check: its empty form, no call)
                r, _ = self.get(path)
                self.assertEqual(r.status, 200, path)

    def test_no_file_written_but_the_cache(self):
        self.get("/graduation-survival")
        self.assertEqual(os.listdir(self.work), [])
        extra = set(os.listdir(self.dbdir)) - {"survival.db", "ui_survival.json", "ui_survival.json.tmp"}
        self.assertEqual(extra, set())

    def test_serve_never_imports_the_web_app(self):
        code = ("import os, sys; os.environ['LONGTAIL_DB'] = os.path.join(sys.argv[1], 'none.db');"
                "import longtail.serve; from ui import longtailpub as L;"
                "[L.public_route(p)() for p in ('/graduation-survival', '/hr/prezivljavanje-nakon-bondanja',"
                " '/graduation-survival/api-usage')];"
                "print('run_ui' in sys.modules, sorted(os.listdir(sys.argv[1])))")
        d = tempfile.mkdtemp()
        out = subprocess.run([sys.executable, "-c", code, d], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "False []")


class Sample(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.now = NOW
        self.created = NOW - 12 * 86400

    def _load(self, rows=FAKE, empty=()):
        from longtail import sample
        op = FakeOpener(self.created, empty)
        gk = Gecko(key="", min_gap=0, opener=op)
        con = store.connect(os.path.join(self.tmp, "s.db"))
        lst = os.path.join(self.tmp, "list.tsv")
        _write_list(lst, self.created, rows)
        logs = []
        res = sample.load(con, sample.read_list(lst), gk, now=self.now, log=logs.append)
        return con, gk, op, res, logs

    def test_three_rows_load_with_candles_and_price0(self):
        con, gk, op, res, logs = self._load()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 3)
        for pool, tok, lp in FAKE:
            r = con.execute("SELECT * FROM pools WHERE pool=?", (pool,)).fetchone()
            self.assertEqual((r["token"], r["launchpad"], r["dex"]), (tok, lp, collect.LAUNCHPADS[lp][0]))
            self.assertIsNotNone(r["price0"])
            self.assertGreater(con.execute("SELECT COUNT(*) FROM candles WHERE pool=? AND ts>0", (pool,)).fetchone()[0],
                               100)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM candles WHERE pool=? AND ts=-1", (pool,)).fetchone()[0], 1)
        self.assertEqual(gk.calls, math.ceil(3 / 30) + 3)
        self.assertEqual(len(op.reqs), 4)
        self.assertEqual(res, {"pools": 3, "paths": 3, "empty": 0, "calls": 4})
        self.assertIn("4 keyless calls", logs[0])
        self.assertIn("3 of 3 pools got an hourly path", logs[-1])
        self.assertEqual(analyze.summary(con)["n"], 3)

    def test_a_long_load_prints_a_progress_line(self):
        # 14.12. (clean-clone check): the load printed two lines and then nothing for 20 to 40 minutes
        from longtail import sample
        with mock.patch.object(sample, "PROGRESS_EVERY", 1):
            con, gk, op, res, logs = self._load()
        self.assertEqual([x for x in logs if x.endswith("pools read")],
                         ["sample: 1 of 3 pools read", "sample: 2 of 3 pools read"])   # the last pool: the summary line
        self.assertIn("3 of 3 pools got an hourly path", logs[-1])
        con.close()
        con, gk, op, res, logs = self._load()              # at the real step three pools print no progress line
        self.assertEqual([x for x in logs if x.endswith("pools read")], [])
        self.assertGreaterEqual(sample.PROGRESS_EVERY, 5)

    def test_no_key_header_and_public_host_only(self):
        with mock.patch.dict(os.environ, {"LONGTAIL_OWN_FROM": "never", "LONGTAIL_CG_KEY": "CG-secret", "COINGECKO_API_KEY": "CG-secret2"}):
            _con, _gk, op, _res, _logs = self._load()
        for req in op.reqs:
            self.assertTrue(req.full_url.startswith(PUBLIC), req.full_url)
            self.assertNotIn("secret", " ".join(f"{k}{v}" for k, v in req.header_items()).lower())

    def test_empty_answer_drops_out_and_is_reported(self):
        con, _gk, _op, res, logs = self._load(empty={FAKE[1][0]})
        self.assertEqual((res["paths"], res["empty"]), (2, 1))
        self.assertIn("returned nothing for 1", logs[-1])
        self.assertEqual(analyze.summary(con)["n"], 2)

    def test_refuses_a_client_with_a_key(self):
        from longtail import sample
        con = store.connect(os.path.join(self.tmp, "k.db"))
        for key in ("CG-x", None):
            gk = Gecko(key="", min_gap=0, opener=FakeOpener(self.created))
            gk.key = key
            with self.assertRaises(ValueError):
                sample.load(con, [], gk, log=lambda *_: None)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 0)

    def test_no_wallet_holder_or_onchain_data_written(self):
        con, *_ = self._load()
        for t in ("early_trades", "snipers", "holders", "seconds", "trending"):
            self.assertEqual(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0], 0, t)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pools WHERE top10_pct IS NOT NULL OR holders_src IS NOT NULL "
                                     "OR mint_auth IS NOT NULL OR freeze_auth IS NOT NULL OR pool_pct IS NOT NULL")
                         .fetchone()[0], 0)
        self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE name='sample_onchain'").fetchone())

    def test_read_list_rejects_bad_lines(self):
        from longtail import sample
        p = os.path.join(self.tmp, "bad.tsv")
        for line in ("a\tb\tpump.fun\t1\textra\n", "a\tb\tmoonshot\t1\n", "a\tb\tpump.fun\n", "a\tb\tpump.fun\tsoon\n"):
            with open(p, "w") as f:
                f.write("# c\n" + line)
            with self.assertRaises(ValueError, msg=line):
                sample.read_list(p)
        with open(p, "w") as f:
            f.write("# comment\n\nP\tM\tbags\t123\n")
        self.assertEqual(sample.read_list(p), [{"pool": "P", "token": "M", "launchpad": "bags", "created_ts": 123}])

    def test_rpc_only_into_its_own_table(self):
        from longtail import sample

        class FakeRpc:
            calls = 0

            def mint_info(self, mint):
                self.calls += 1
                return {"mint_auth": mint.endswith("pump"), "freeze_auth": False, "supply": 1e9}

            def holder_shares(self, *a, **k):
                raise AssertionError("no holder read in the sample")

        con = store.connect(os.path.join(self.tmp, "r.db"))
        lst = os.path.join(self.tmp, "l.tsv")
        _write_list(lst, self.created)
        logs, rpc = [], FakeRpc()
        sample.load(con, sample.read_list(lst), Gecko(key="", min_gap=0, opener=FakeOpener(self.created)),
                    now=self.now, log=logs.append, rpc=rpc)
        self.assertEqual(rpc.calls, 3)
        rows = con.execute("SELECT token, mint_auth, freeze_auth, read_ts FROM sample_onchain ORDER BY token").fetchall()
        self.assertEqual(len(rows), 3)
        self.assertEqual(sum(r[1] for r in rows), 1)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pools WHERE mint_auth IS NOT NULL OR freeze_auth IS NOT NULL "
                                     "OR holders_src IS NOT NULL").fetchone()[0], 0)
        self.assertIn("read now, not at graduation: 1 of 3 mints", logs[-1])

    def test_keeps_to_the_public_limit_of_about_ten_calls_a_minute(self):
        from longtail import sample
        self.assertGreaterEqual(sample.PUBLIC_GAP_S, 6)    # the public API's docs: "approximately 10 calls/minute"
        rows = [(f"PooL{i:02d}", f"Mint{i:02d}pump", "pump.fun") for i in range(40)]
        lst = os.path.join(self.tmp, "p.tsv")
        _write_list(lst, self.created, rows)
        op, logs = FakeOpener(self.created), []
        gk = Gecko(key="", opener=op)                      # as run_longtail builds it: the client's own keyless pace
        self.assertLess(gk.min_gap, sample.PUBLIC_GAP_S)
        with mock.patch("time.sleep") as slept:
            res = sample.load(store.connect(os.path.join(self.tmp, "p.db")), sample.read_list(lst), gk, now=self.now,
                              log=logs.append)
        self.assertEqual(gk.min_gap, sample.PUBLIC_GAP_S)
        self.assertEqual(res["calls"], 42)                 # 2 pools/multi calls and 40 hourly paths
        waits = [c.args[0] for c in slept.call_args_list]
        self.assertEqual(len(waits), 41)                   # a wait before every call but the first
        self.assertTrue(all(sample.PUBLIC_GAP_S - 1 < w <= sample.PUBLIC_GAP_S for w in waits), waits)
        self.assertIn(f"42 keyless calls to the public GeckoTerminal API, about "
                      f"{round(42 * sample.PUBLIC_GAP_S / 60)} min", logs[0])
        self.assertIn("about 10 calls a minute", logs[0])
        self.assertEqual(max(1, round(sample.calls_needed(200, 200) * sample.PUBLIC_GAP_S / 60)), 21)   # the README

    def test_a_client_without_a_gap_is_left_as_it_is(self):
        _con, gk, _op, _res, _logs = self._load()
        self.assertEqual(gk.min_gap, 0)

    def test_too_many_requests_is_waited_out_and_the_same_pool_is_read(self):
        from longtail import sample
        left = [7]   # the second pool's path is refused 7 times: the client's five tries, then two more

        def refuse(url):
            if _hour_path(FAKE[1][0]) in url and left[0]:
                left[0] -= 1
                return True
            return False

        op = Limited(FakeOpener(self.created), refuse)
        gk = Gecko(key="", min_gap=0, opener=op)
        con = store.connect(os.path.join(self.tmp, "w.db"))
        lst = os.path.join(self.tmp, "w.tsv")
        _write_list(lst, self.created)
        logs = []
        with mock.patch("time.sleep") as slept:
            res = sample.load(con, sample.read_list(lst), gk, now=self.now, log=logs.append)
        self.assertEqual(res, {"pools": 3, "paths": 3, "empty": 0, "calls": 4 + 7})
        self.assertEqual(op.refused, 7)
        waits = [c.args[0] for c in slept.call_args_list]
        self.assertEqual(waits.count(sample.RETRY_WAIT_S), 1)      # the load's own wait, once
        told = [ln for ln in logs if "waiting" in ln]
        self.assertEqual(len(told), 1, logs)
        self.assertIn("too many requests", told[0])
        self.assertIn("1 of 3 pools read so far", told[0])
        for pool, _tok, _lp in FAKE:
            self.assertGreater(con.execute("SELECT COUNT(*) FROM candles WHERE pool=? AND ts>0", (pool,)).fetchone()[0],
                               100)
        self.assertIn("3 of 3 pools got an hourly path", logs[-1])

    def test_a_limit_that_does_not_lift_stops_the_load_and_keeps_what_was_read(self):
        from longtail import sample
        op = Limited(FakeOpener(self.created), lambda url: _hour_path(FAKE[2][0]) in url)
        con = store.connect(os.path.join(self.tmp, "x.db"))
        lst = os.path.join(self.tmp, "x.tsv")
        _write_list(lst, self.created)
        logs = []
        with mock.patch("time.sleep") as slept, self.assertRaises(sample.Stopped) as cm:
            sample.load(con, sample.read_list(lst), Gecko(key="", min_gap=0, opener=op), now=self.now,
                        log=logs.append)
        msg = str(cm.exception)
        self.assertNotIn("\n", msg)
        self.assertIn("2 of 3 pools are read and kept", msg)
        self.assertIn("run the same command again", msg)
        self.assertEqual([c.args[0] for c in slept.call_args_list].count(sample.RETRY_WAIT_S), sample.RETRY_ROUNDS)
        self.assertEqual(op.refused, 5 * (sample.RETRY_ROUNDS + 1))     # the client's five tries, every round
        done = [r[0] for r in con.execute("SELECT pool FROM candles WHERE ts=-1 ORDER BY pool")]
        self.assertEqual(done, sorted(p for p, _t, _l in FAKE[:2]))     # committed; the third has no marker

    def test_an_error_that_is_not_the_clients_giving_up_is_not_swallowed(self):
        from longtail import sample

        def broken(req, timeout=None):
            raise RuntimeError("a bug, not the API")

        con = store.connect(os.path.join(self.tmp, "b.db"))
        lst = os.path.join(self.tmp, "b.tsv")
        _write_list(lst, self.created)
        with mock.patch("time.sleep") as slept, self.assertRaises(RuntimeError) as cm:
            sample.load(con, sample.read_list(lst), Gecko(key="", min_gap=0, opener=broken), now=self.now,
                        log=lambda *_: None)
        self.assertNotIsInstance(cm.exception, sample.Stopped)
        self.assertEqual(str(cm.exception), "a bug, not the API")
        slept.assert_not_called()


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "prod", "survival.db")
        os.makedirs(os.path.dirname(cls.db))
        build_db(cls.db)
        con = sqlite3.connect(cls.db)
        ts = con.execute("SELECT created_ts FROM pools ORDER BY created_ts LIMIT 1 OFFSET 20").fetchone()[0]
        cls.day = __import__("time").strftime("%Y-%m-%d", __import__("time").gmtime(ts))
        start = ts - ts % 86400
        cls.expected = con.execute("SELECT pool, token, launchpad, created_ts FROM pools WHERE created_ts >= ? AND "
                                   "created_ts < ? ORDER BY created_ts, pool", (start, start + 86400)).fetchall()
        con.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_four_columns_header_and_only_that_day(self):
        from longtail import sample
        con = sample.open_ro(self.db)
        text = sample.export_list(con, self.day, cap=200)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("# rule: every graduation the tracker recorded with created_ts on "
                                            + self.day))
        self.assertIn(f"rows {len(self.expected)}", lines[0])
        self.assertIn("exported", lines[0])
        data = [ln.split("\t") for ln in lines if not ln.startswith("#")]
        self.assertGreater(len(data), 0)
        self.assertTrue(all(len(r) == 4 for r in data))
        self.assertEqual([tuple(r) for r in data], [(p, t, lp, str(c)) for p, t, lp, c in self.expected])
        capped = [ln for ln in sample.export_list(con, self.day, cap=2).splitlines() if not ln.startswith("#")]
        self.assertEqual(len(capped), min(2, len(self.expected)))
        # the database is open read-only
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("INSERT INTO kv VALUES ('x', 'y')")
        con.close()

    def test_round_trip_and_no_names(self):
        from longtail import sample
        p = os.path.join(self.tmp, "rt.tsv")
        sample.export_to(self.db, self.day, 200, p)
        rows = sample.read_list(p)
        self.assertEqual(len(rows), len(self.expected))
        with open(p) as f:
            self.assertNotIn("TOKEN", f.read())

    def test_cli_export_reads_only_and_creates_nothing(self):
        work = tempfile.mkdtemp()
        cwd = os.getcwd()
        before = open(self.db, "rb").read()
        try:
            os.chdir(work)
            with mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")), \
                    mock.patch.object(run_longtail.store, "connect", side_effect=AssertionError("no store")):
                rc = run_longtail.main(["sample", "--export", self.day, "--db", self.db, "--out", "list.tsv"])
            self.assertEqual(rc, 0)
            self.assertEqual(sorted(os.listdir(work)), ["list.tsv"])
        finally:
            os.chdir(cwd)
            shutil.rmtree(work, ignore_errors=True)
        self.assertEqual(open(self.db, "rb").read(), before)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.db))), ["survival.db"])

    def test_pasted_copy_imports_only_two_repo_modules(self):
        code = ("import sys; import longtail.collect, ui.longtailpub; before = set(sys.modules);"
                "import longtail.sample; new = sorted(m for m in set(sys.modules) - before if m != 'longtail.sample'"
                " and (m.split('.')[0] in ('longtail', 'ui', 'ops', 'trade', 'run_ui')));"
                "print(new)")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "[]")
        import ast
        with open(os.path.join(ROOT, "longtail", "sample.py")) as f:
            tree = ast.parse(f.read())
        top = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                top |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                top.add(node.module)
        local = {m for m in top if m.split(".")[0] in ("longtail", "ui")}
        self.assertEqual(local, {"longtail", "ui.longtailpub"})
        if hasattr(sys, "stdlib_module_names"):
            self.assertEqual({m for m in top - local if m.split(".")[0] not in sys.stdlib_module_names}, set())

    def test_pasted_copy_runs_from_the_app_directory(self):
        pasted = os.path.join(self.tmp, "sample.py")
        shutil.copy(os.path.join(ROOT, "longtail", "sample.py"), pasted)
        out_file = os.path.join(self.tmp, "pasted.tsv")
        out = subprocess.run([sys.executable, pasted, "--export", self.day, "--db", self.db, "--out", out_file],
                             cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(out_file) as f:
            self.assertEqual(sum(1 for ln in f if not ln.startswith("#")), len(self.expected))


class Cli(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.cwd = os.getcwd()
        os.chdir(self.work)
        self.addCleanup(shutil.rmtree, self.work, True)
        self.addCleanup(os.chdir, self.cwd)

    def test_serve_builds_no_client_and_opens_no_database(self):
        from longtail import serve
        with mock.patch.object(serve, "serve") as srv, \
                mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")), \
                mock.patch.object(run_longtail, "Rpc", side_effect=AssertionError("no rpc")), \
                mock.patch.object(run_longtail.store, "connect", side_effect=AssertionError("no store")):
            run_longtail.main(["serve", "--dir", "smp", "--port", "0"])
        srv.assert_called_once_with(port=0, db=os.path.join("smp", "survival.db"))
        self.assertEqual(os.listdir(self.work), [])

    def test_sample_without_list_says_so_and_creates_nothing(self):
        with mock.patch.object(run_longtail, "Gecko", side_effect=AssertionError("no client")):
            rc = run_longtail.main(["sample", "--list", "missing.tsv"])
        self.assertEqual(rc, 2)
        self.assertEqual(os.listdir(self.work), [])

    def test_sample_loads_into_its_own_folder_keyless(self):
        created = NOW - 12 * 86400
        _write_list("l.tsv", created)
        op = FakeOpener(created)
        made = []

        def gecko(**kw):
            made.append(kw)
            return Gecko(min_gap=0, opener=op, **kw)

        with mock.patch.dict(os.environ, {"LONGTAIL_OWN_FROM": "never", "LONGTAIL_CG_KEY": "CG-secret"}), \
                mock.patch.object(run_longtail, "Gecko", side_effect=gecko), \
                mock.patch.object(run_longtail, "Rpc", side_effect=AssertionError("no rpc without --rpc")):
            rc = run_longtail.main(["sample", "--list", "l.tsv", "--dir", "smp"])
        self.assertEqual(rc, 0)
        self.assertEqual(made, [{"key": "", "demo": False}])
        self.assertEqual(sorted(os.listdir(self.work)), ["l.tsv", "smp"])
        self.assertTrue(os.path.exists(os.path.join("smp", "site", "index.html")))
        self.assertEqual(len(op.reqs), 4)
        con = sqlite3.connect(os.path.join("smp", "survival.db"))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pools").fetchone()[0], 3)
        con.close()

    def test_a_limit_that_does_not_lift_is_one_line_and_the_next_run_continues(self):
        from longtail import sample
        created = NOW - 12 * 86400
        _write_list("l.tsv", created)
        op = Limited(FakeOpener(created), lambda url: _hour_path(FAKE[2][0]) in url)   # the third pool: never
        out = io.StringIO()
        with mock.patch.object(run_longtail, "Gecko", side_effect=lambda **kw: Gecko(min_gap=0, opener=op, **kw)), \
                mock.patch("time.sleep"), redirect_stdout(out):
            rc = run_longtail.main(["sample", "--list", "l.tsv", "--dir", "smp"])   # no exception: no traceback
        self.assertEqual(rc, 1)
        lines = out.getvalue().strip().splitlines()
        self.assertTrue(lines[-1].startswith("sample: the public GeckoTerminal API is still not answering"), lines)
        self.assertIn("2 of 3 pools are read and kept", lines[-1])
        self.assertIn("run the same command again", lines[-1])
        self.assertEqual(sum("waiting" in ln for ln in lines), sample.RETRY_ROUNDS)
        self.assertNotIn("next: python3 run_longtail.py serve", out.getvalue())
        con = sqlite3.connect(os.path.join("smp", "survival.db"))
        self.assertEqual(con.execute("SELECT COUNT(DISTINCT pool) FROM candles WHERE ts>0").fetchone()[0], 2)
        con.close()
        again, out2 = FakeOpener(created), io.StringIO()   # the same command once the API answers again
        with mock.patch.object(run_longtail, "Gecko", side_effect=lambda **kw: Gecko(min_gap=0, opener=again, **kw)), \
                redirect_stdout(out2):
            rc = run_longtail.main(["sample", "--list", "l.tsv", "--dir", "smp"])
        self.assertEqual(rc, 0, out2.getvalue())
        self.assertEqual(len(again.reqs), 2)               # the pools/multi pass and the one path that was missing
        self.assertIn("3 of 3 pools got an hourly path", out2.getvalue())
        self.assertTrue(os.path.exists(os.path.join("smp", "site", "index.html")))

    def test_ctrl_c_during_the_load_is_one_line_and_the_next_run_continues(self):
        # 14.12. (clean-clone check): Ctrl+C in the load printed a 17-line KeyboardInterrupt traceback
        created = NOW - 12 * 86400
        _write_list("l.tsv", created)
        inner = FakeOpener(created)

        def op(req, timeout=None):
            if _hour_path(FAKE[2][0]) in req.full_url:   # the person presses Ctrl+C while the third pool is read
                raise KeyboardInterrupt
            return inner(req, timeout)

        out = io.StringIO()
        with mock.patch.object(run_longtail, "Gecko", side_effect=lambda **kw: Gecko(min_gap=0, opener=op, **kw)), \
                redirect_stdout(out):
            rc = run_longtail.main(["sample", "--list", "l.tsv", "--dir", "smp"])   # no exception: no traceback
        self.assertEqual(rc, 130)
        last = out.getvalue().strip().splitlines()[-1]
        self.assertTrue(last.startswith("sample: stopped; 2 of 3 pools are read and kept."), last)
        self.assertIn("python3 run_longtail.py serve --dir smp", last)
        self.assertIn("same command again to continue", last)
        self.assertNotIn("Traceback", out.getvalue())
        again, out2 = FakeOpener(created), io.StringIO()
        with mock.patch.object(run_longtail, "Gecko", side_effect=lambda **kw: Gecko(min_gap=0, opener=again, **kw)), \
                redirect_stdout(out2):
            rc = run_longtail.main(["sample", "--list", "l.tsv", "--dir", "smp"])
        self.assertEqual(rc, 0, out2.getvalue())
        self.assertEqual(len(again.reqs), 2)               # the pools/multi pass and the one path that was missing
        self.assertIn("3 of 3 pools got an hourly path", out2.getvalue())

    def _refused(self, key):
        """`discover` against an API that answers "too many requests" to every call, with or without a key."""
        op = Limited(FakeOpener(NOW), lambda url: True)
        out = io.StringIO()
        with mock.patch.object(run_longtail, "Gecko", side_effect=lambda: Gecko(key=key, min_gap=0, opener=op)), \
                mock.patch("time.sleep"), redirect_stdout(out):
            rc = run_longtail.main(["discover", "--no-rpc"])
        return rc, out.getvalue(), op

    def test_discover_without_a_key_says_the_public_limit_in_one_line(self):
        # 14.12. (clean-clone check): step 3 of the README right after step 2 ended in a traceback (HTTP 429)
        rc, text, op = self._refused("")
        self.assertEqual(rc, 1)
        self.assertEqual(op.refused, 5)                    # the client's own five tries, nothing added
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("discover: the public GeckoTerminal API is not answering"), lines)
        self.assertIn("run the same command again", lines[0])

    def test_discover_with_a_key_fails_as_before(self):
        with self.assertRaises(RuntimeError) as cm:
            self._refused("CG-test")
        self.assertTrue(str(cm.exception).startswith("CoinGecko unreachable"))

    def test_old_commands_still_build_the_environment_client(self):
        calls = []
        with mock.patch.object(run_longtail, "Gecko", side_effect=lambda *a, **k: calls.append(("gk", a, k)) or
                               mock.Mock(calls=0)), \
                mock.patch.object(run_longtail.store, "connect", side_effect=lambda *a: calls.append(("con", a)) or
                                  mock.Mock()), \
                mock.patch.object(run_longtail.collect, "refresh", return_value=0):
            run_longtail.main(["refresh", "--no-rpc"])
        self.assertEqual(calls, [("gk", (), {}), ("con", ())])


class Report(unittest.TestCase):
    def test_empty_report_is_honest(self):
        con = store.connect(os.path.join(tempfile.mkdtemp(), "e.db"))
        html = report.render(analyze.summary(con))
        body = html.split("</style>", 1)[1]
        for bad in ("Nonex", "/0", "100%", "PumpSwap graduation pools"):
            self.assertNotIn(bad, body, bad)
        self.assertIn("pump.fun, letsbonk and bags", body[:body.index("</h1>")])
        self.assertIn("graduations", body)
        self.assertIn("Data by CoinGecko API", body)
        self.assertIn('href="https://www.coingecko.com/en/api/"', body)
        self.assertIn("or CoinGecko top holders when the RPC refuses", body.replace("\n", " "))

    def test_full_report_keeps_numbers(self):
        d = tempfile.mkdtemp()
        build_db(os.path.join(d, "f.db"))
        s = analyze.summary(store.connect(os.path.join(d, "f.db")))
        html = report.render(s)
        a = s["groups"]["all"]
        self.assertIn(f'<td>{a["checkpoints"][1]["survival"]*100:.0f}%<small> /{a["checkpoints"][1]["at_risk"]}', html)
        self.assertIn(f'{a["median_peak_x"]}x', html)
        self.assertIn("<svg", html)

    def test_missing_top10_is_a_dash_like_the_other_empty_cells(self):
        d = tempfile.mkdtemp()
        build_db(os.path.join(d, "t.db"))
        s = analyze.summary(store.connect(os.path.join(d, "t.db")))
        s["pools"][0]["top10"] = None
        p = s["pools"][0]
        html = report.render(s)
        self.assertIn(f'<td>{p["peak_x"]}x</td><td>\u2013</td></tr>', html)
        self.assertNotIn("<td>-</td>", html)


if __name__ == "__main__":
    unittest.main()
