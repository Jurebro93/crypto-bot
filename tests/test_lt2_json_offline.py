"""Graduation Survival 2: the two public data files, /graduation-survival/data.json and /graduation-survival/survival.csv
(longtail/lt2.public_json, survival_csv, data_answer), through run_ui and through the judges' local server. Offline:
a temporary database of made-up pools and wallets, no network.
"""
import csv
import http.client
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from longtail import lt2, serve, store  # noqa: E402
from ui import longtailpub as L  # noqa: E402

import test_lt2_offline as F  # noqa: E402

JSON_PATH, CSV_PATH = "/graduation-survival/data.json", "/graduation-survival/survival.csv"
# names that belong to the code, never to a reader: switches, constants, tables, the services behind the numbers
INTERNAL = ("LONGTAIL", "SHOW_WALLETS", "LIFE_DONE", "SILENT_ZERO", "SELL_LIFT", "SELL_RUGS_MIN", "REPEAT_MIN",
            "MIN_GROUP", "TOP_N", "COMPLETE_ENTRY", "RUG_MIN_AGE", "STAND_", "HIST_MAX", "DATA_DIR", "_KEY")
INTERNAL_ANY_CASE = ("sens", "not_shown", "wallet_kind", "crash_sellers", "seller_stats", "chain_cohort",
                     "capture_days", "sqlite", "coingecko", "geckoterminal", "helius", "onrender", "silent_zero",
                     "life_done", "sell_lift")
# 9.12. (review F7): CoinGecko and GeckoTerminal are the public source of the prices and market caps, named in the
# "attribution" field of data.json (CoinGecko's API terms); everywhere else in both bodies they stay forbidden
ATTRIBUTION = ("MemeSonar, memesonar.app/graduation-survival. Prices and market caps: CoinGecko on-chain API "
               "(GeckoTerminal)")
PUBLIC_SOURCES = ("coingecko", "geckoterminal")


def without_attribution(text):
    """The body with the attribution field's value taken out (the one place the public source names may stand)."""
    try:
        d = json.loads(text)
    except ValueError:
        return text
    if isinstance(d, dict) and "attribution" in d:
        d["attribution"] = ""
        return json.dumps(d, ensure_ascii=False)
    return text


class Fixture(unittest.TestCase):
    """The big synthetic tracker of test_lt2_offline and the pages' summary with its data block."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.db = os.path.join(cls.dir, "survival.db")
        con = store.connect(cls.db)
        cls.info = F.build_lt2(con)
        con.close()
        con = lt2._ro(cls.db)
        with open(os.path.join(cls.dir, "not_shown.txt"), "w") as f:           # as in test_lt2_offline.Big
            f.write(cls.info["repeat"][0] + "\n" + cls.info["sellers"][3] + "\n")
        cls.hidden = mock.patch.object(lt2, "NOT_SHOWN_FILE", os.path.join(cls.dir, "not_shown.txt"))
        cls.hidden.start()
        cls.block = lt2.compute(con, F.NOW2, lt2.fates(con))
        con.close()
        cls.summary = {"v": 3, "computed": F.NOW2, "n": cls.block["n"], "lt2": cls.block}

    @classmethod
    def tearDownClass(cls):
        cls.hidden.stop()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.limiter = mock.patch.object(lt2, "_LIMITER", lt2.Limiter())      # every test starts with no visitor
        self.limiter.start()
        self.addCleanup(self.limiter.stop)


class Files(Fixture):
    def test_json_is_the_block_without_the_token_list(self):
        code, body = lt2.public_json(self.summary, "ok")
        self.assertEqual(code, 200)
        d = json.loads(body.decode("utf-8"))
        self.assertNotIn("latest", d)
        self.assertIn("latest", self.block)
        # 9.12. (HK5): the judges' page examples are per-token pointers for the pages, like the token list
        self.assertNotIn("examples", d)
        self.assertIn("examples", self.block)
        self.assertIn("below", d)
        self.assertEqual(set(d), (set(self.block) - {"latest", "examples"}) | {"generated", "method", "attribution"})
        self.assertEqual(d["generated"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(F.NOW2)))
        self.assertEqual(d["method"], "https://memesonar.app/graduation-survival#method")
        self.assertEqual(d["attribution"], ATTRIBUTION)
        self.assertEqual(lt2.ATTRIBUTION, ATTRIBUTION)
        for k in set(self.block) - {"latest", "examples"}:
            self.assertEqual(d[k], json.loads(json.dumps(self.block[k])), k)
        self.assertEqual(lt2.public_json(self.summary), (code, body))          # the state is optional
        # the listed wallets are in the file (owner decision of 8 Dec), the per-token rows are not
        self.assertTrue(self.info["repeat"][1] in body.decode())
        self.assertEqual(len(d["creators"]["top"]), 7)

    def test_csv_has_one_row_per_group_and_checkpoint(self):
        code, body = lt2.survival_csv(self.summary, "ok")
        self.assertEqual(code, 200)
        text = body.decode("utf-8")
        self.assertEqual(text.splitlines()[0], "group,checkpoint_h,survival,lo,hi,n_risk,old,ripe")
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows), 4 * 8)
        self.assertEqual([r["group"] for r in rows[::8]], ["all", "pump.fun", "letsbonk", "bags"])
        self.assertEqual([r["checkpoint_h"] for r in rows[:8]], ["1", "6", "24", "72", "168", "720", "1440", "2160"])
        c = self.block["curve"]["groups"]["all"]["cp"]["24"]
        self.assertEqual(rows[2], {"group": "all", "checkpoint_h": "24", "survival": str(c["s"]), "lo": str(c["lo"]),
                                   "hi": str(c["hi"]), "n_risk": str(c["n_risk"]), "old": str(c["old"]), "ripe": "1"})
        late = rows[7]                                                          # 90 days: not shown yet
        self.assertEqual((late["survival"], late["lo"], late["hi"], late["ripe"]), ("", "", "", "0"))
        self.assertTrue(text.endswith("\n"))

    def test_no_block_is_a_503_with_a_small_body(self):
        for data, state in ((None, "computing"), (None, "empty"), ({"v": 3, "n": 900}, "ok"), ({"lt2": {}}, "ok"),
                            ({"lt2": None}, "ok"), (self.summary, "computing"), ("x", "ok"), ({"lt2": {"curve": 1}}, "ok")):
            code, body = lt2.public_json(data, state)
            self.assertEqual(code, 503, (data if not isinstance(data, dict) else list(data), state))
            self.assertEqual(json.loads(body), {"status": "computing", "message": "computing, try again in a few minutes"})
            self.assertEqual(lt2.survival_csv(data, state), (503, b"computing, try again in a few minutes\n"))

    def test_nothing_internal_in_either_body(self):
        for fn in (lt2.public_json, lt2.survival_csv):
            for data in (self.summary, None):
                text = without_attribution(fn(data, "ok")[1].decode("utf-8"))
                for word in INTERNAL:
                    self.assertFalse(word in text, word)
                for word in INTERNAL_ANY_CASE:
                    self.assertFalse(word in text.lower(), word)
                self.assertEqual(re.findall(r"\b[A-Z][A-Z0-9]+_[A-Z0-9_]+\b", text), [])      # no NAME_LIKE_THIS
        att = json.loads(lt2.public_json(self.summary, "ok")[1])["attribution"]
        self.assertTrue(att.startswith("MemeSonar, memesonar.app/graduation-survival"))
        for name in ("CoinGecko", "GeckoTerminal"):          # the source of the prices and market caps, by name
            self.assertIn(name, att)
        for word in INTERNAL:
            self.assertNotIn(word, att)
        for word in set(INTERNAL_ANY_CASE) - set(PUBLIC_SOURCES):
            self.assertNotIn(word, att.lower())
        for word in ("render", "$", "month", "key"):           # no host, cost or key in the one line either
            self.assertNotIn(word, att.lower())
        self.assertNotIn("\n", att)
        self.assertLess(len(att), 120)
        text = lt2.public_json(self.summary, "ok")[1].decode("utf-8")
        for w in (self.info["repeat"][0], self.info["repeat"][7], self.info["repeat"][9], self.info["odd"],
                  *self.info["sellers"][2:]):
            self.assertFalse(w in text, w)

    def test_seller_addresses_and_the_not_shown_list_are_applied_when_served(self):
        """Review F2 / F4: a block computed with the seller gate open is served without seller addresses while the gate
        is closed, and an address added to not_shown.txt after the block was computed is blank (with its tokens)."""
        db = lt2._ro(self.db)
        try:
            with mock.patch.object(lt2, "sellers_public", return_value=True):
                blk = lt2.compute(db, F.NOW2, lt2.fates(db))
        finally:
            db.close()
        data = {"v": 4, "computed": F.NOW2, "n": blk["n"], "lt2": blk}
        sel = [t["wallet"] for t in blk["sellers"]["top"]]
        self.assertTrue(sel and all(sel))
        d = json.loads(lt2.public_json(data, "ok")[1])                  # 9 Dec, no switch: closed
        self.assertEqual([t["wallet"] for t in d["sellers"]["top"]], [None] * len(sel))
        self.assertEqual([t["rugs"] for t in d["sellers"]["top"]], [t["rugs"] for t in blk["sellers"]["top"]])
        with mock.patch.dict(os.environ, {"LONGTAIL_SHOW_SELLERS": "1"}), \
                mock.patch.object(lt2.time, "time", return_value=lt2.SELLERS_FROM_TS + 60):
            d = json.loads(lt2.public_json(data, "ok")[1])
        self.assertEqual([t["wallet"] for t in d["sellers"]["top"]], sel)
        first = blk["creators"]["top"][0]["wallet"]
        self.assertIn(first, json.dumps(json.loads(lt2.public_json(data, "ok")[1])))
        with mock.patch.object(lt2, "not_shown", return_value={first}):
            body = lt2.public_json(data, "ok")[1].decode()
        self.assertNotIn(first, body)
        self.assertEqual(json.loads(body)["creators"]["top"][0]["recent"], [])
        self.assertEqual(blk["creators"]["top"][0]["wallet"], first)          # the cached block is not changed

    def test_switch_turned_off_after_the_block_was_computed(self):
        with mock.patch.dict(os.environ, {"LONGTAIL_SHOW_WALLETS": "0"}):
            code, body = lt2.public_json(self.summary, "ok")
        self.assertEqual(code, 200)
        d = json.loads(body)
        self.assertIs(d["show_wallets"], False)
        self.assertEqual(len(d["creators"]["top"]), 7)
        self.assertEqual([(t["wallet"], t["recent"]) for t in d["creators"]["top"]], [(None, [])] * 7)
        self.assertEqual([t["wallet"] for t in d["sellers"]["top"]], [None, None])
        self.assertEqual(d["creators"]["top"][0]["n"], self.block["creators"]["top"][0]["n"])
        text = body.decode()
        for w in self.info["repeat"] + self.info["sellers"]:
            self.assertFalse(w in text, w)
        self.assertIsNotNone(self.block["creators"]["top"][0]["wallet"])         # the cached block is not changed


class Limit(Fixture):
    def test_sixty_an_hour_per_visitor(self):
        self.assertEqual((lt2.DATA_LIMIT, lt2.DATA_WINDOW_S), (60, 3600))
        lim = lt2.Limiter()
        t0 = 1_000_000.0
        for i in range(60):
            self.assertEqual(lim.take("1.1.1.1", t0 + i), 0)
        self.assertEqual(lim.take("1.1.1.1", t0 + 60), 3540)                    # until the first one is an hour old
        self.assertEqual(lim.take("2.2.2.2", t0 + 60), 0)                       # another visitor is not affected
        self.assertEqual(lim.take("1.1.1.1", t0 + 3599.5), 1)
        self.assertEqual(lim.take("1.1.1.1", t0 + 3600), 0)                     # one slot is free again
        self.assertEqual(lim.take("1.1.1.1", t0 + 3600), 1)

    def test_memory_stays_bounded(self):
        lim = lt2.Limiter(limit=2, window_s=10, max_clients=50)
        for i in range(500):
            lim.take(f"c{i}", 100.0 + i)
        self.assertLessEqual(len(lim._hits), 50)
        lim = lt2.Limiter(limit=2, window_s=10_000, max_clients=50)             # nobody is old enough to forget
        for i in range(500):
            lim.take(f"c{i}", 100.0 + i)
        self.assertLessEqual(len(lim._hits), 50)

    def test_answer_headers_limit_and_errors(self):
        calls = []

        def summary():
            calls.append(1)
            return self.summary, "ok"
        self.assertIsNone(lt2.data_answer("/graduation-survival", "v", summary))
        self.assertIsNone(lt2.data_answer("/graduation-survival/data.jsonx", "v", summary))
        self.assertEqual(calls, [])
        for i in range(60):
            code, body, headers = lt2.data_answer(JSON_PATH if i % 2 else CSV_PATH, "v", summary, now=5000.0 + i)
            self.assertEqual(code, 200)
        self.assertEqual(dict(headers), {"Content-Type": "application/json; charset=utf-8",
                                         "X-Robots-Tag": "noindex, nofollow", "Access-Control-Allow-Origin": "*",
                                         "Cache-Control": "public, max-age=600"})
        self.assertEqual(len(calls), 60)
        code, body, headers = lt2.data_answer(JSON_PATH, "v", summary, now=5100.0)     # both files share the limit
        h = dict(headers)
        self.assertEqual((code, json.loads(body)), (429, {"status": "limited",
                                                          "message": "too many requests, try again later"}))
        self.assertEqual((h["Retry-After"], h["Cache-Control"], h["X-Robots-Tag"], h["Access-Control-Allow-Origin"]),
                         ("3500", "no-store", "noindex, nofollow", "*"))
        code, body, headers = lt2.data_answer(CSV_PATH, "v", summary, now=5100.0)
        self.assertEqual((code, body, dict(headers)["Content-Type"]),
                         (429, b"too many requests, try again later\n", "text/csv; charset=utf-8"))
        self.assertEqual(len(calls), 60)                                        # a limited visitor costs nothing
        self.assertEqual(lt2.data_answer(CSV_PATH, "w", summary, now=5100.0)[0], 200)

        def boom():
            raise RuntimeError("no store")
        with redirect_stdout(io.StringIO()):
            code, body, headers = lt2.data_answer(JSON_PATH, "x", boom)
        self.assertEqual(code, 503)
        self.assertEqual((dict(headers)["Cache-Control"], dict(headers)["X-Robots-Tag"]), ("no-store", "noindex, nofollow"))
        self.assertIn("Retry-After", dict(headers))


class _Http:
    def _req(self, method, path, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=60)
        c.request(method, path, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def check_both_files(self):
        st, hd, body = self._req("GET", JSON_PATH)
        self.assertEqual(st, 200)
        self.assertEqual(hd.get("Content-Type"), "application/json; charset=utf-8")
        self.assertEqual(hd.get("Cache-Control"), "public, max-age=600")
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(hd.get("Access-Control-Allow-Origin"), "*")
        self.assertNotIn("Set-Cookie", hd)
        self.assertEqual(int(hd["Content-Length"]), len(body))
        d = json.loads(body)
        self.assertNotIn("latest", d)
        self.assertEqual(d["curve"], json.loads(json.dumps(self.block["curve"])))
        self.assertEqual(d["attribution"], ATTRIBUTION)
        st, hd2, empty = self._req("HEAD", JSON_PATH)
        self.assertEqual((st, empty), (200, b""))
        self.assertEqual({k: hd2.get(k) for k in ("Content-Type", "Cache-Control", "X-Robots-Tag", "Content-Length",
                                                   "Access-Control-Allow-Origin")},
                         {k: hd.get(k) for k in ("Content-Type", "Cache-Control", "X-Robots-Tag", "Content-Length",
                                                 "Access-Control-Allow-Origin")})
        st, hd, body = self._req("GET", CSV_PATH)
        self.assertEqual(st, 200)
        self.assertEqual(hd.get("Content-Type"), "text/csv; charset=utf-8")
        self.assertEqual(hd.get("Cache-Control"), "public, max-age=600")
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertEqual(hd.get("Access-Control-Allow-Origin"), "*")
        self.assertEqual(body.decode().splitlines()[0], "group,checkpoint_h,survival,lo,hi,n_risk,old,ripe")
        self.assertEqual(len(body.decode().splitlines()), 33)
        st, hd, empty = self._req("HEAD", CSV_PATH)
        self.assertEqual((st, empty, hd.get("Content-Type")), (200, b"", "text/csv; charset=utf-8"))
        self.assertEqual(int(hd["Content-Length"]), len(body))

    def check_not_ready(self):
        for path, ctype in ((JSON_PATH, "application/json; charset=utf-8"), (CSV_PATH, "text/csv; charset=utf-8")):
            st, hd, body = self._req("GET", path)
            self.assertEqual(st, 503, path)
            self.assertIn(b"computing, try again in a few minutes", body)
            self.assertEqual(hd.get("Content-Type"), ctype)
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
            self.assertEqual(hd.get("Cache-Control"), "no-store")
            self.assertTrue(hd.get("Retry-After", "").isdigit())
            st, _hd, body = self._req("HEAD", path)
            self.assertEqual((st, body), (503, b""))


class RunUi(Fixture, _Http):
    """Through the web app: status, headers, HEAD, the limit per visitor, and what stays unchanged."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ.setdefault("DB_DIR", cls.dir)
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

    def test_both_files(self):
        with mock.patch.object(L, "summary", return_value=(self.summary, "ok")):
            self.check_both_files()
            st, hd, _b = self._req("GET", JSON_PATH + "/")
            self.assertEqual(st, 301)
            self.assertTrue(hd.get("Location", "").endswith(JSON_PATH))

    def test_503_until_the_summary_carries_the_block(self):
        with mock.patch.object(L, "summary", return_value=({"v": 3, "n": 900, "latest": []}, "ok")):
            self.check_not_ready()
        with mock.patch.object(L, "summary", return_value=(None, "computing")):
            self.check_not_ready()
        with mock.patch.object(L, "summary", side_effect=RuntimeError("boom")), redirect_stdout(io.StringIO()):
            self.check_not_ready()

    def test_429_per_visitor_by_the_forwarded_address(self):
        with mock.patch.object(L, "summary", return_value=(self.summary, "ok")), \
                mock.patch.object(lt2, "_LIMITER", lt2.Limiter(limit=3)):
            one, two = {"X-Forwarded-For": "203.0.113.7"}, {"X-Forwarded-For": "203.0.113.8"}
            for path in (JSON_PATH, CSV_PATH, JSON_PATH):
                self.assertEqual(self._req("GET", path, one)[0], 200)
            st, hd, body = self._req("GET", JSON_PATH, one)
            self.assertEqual(st, 429)
            self.assertEqual(json.loads(body)["message"], "too many requests, try again later")
            self.assertTrue(1 <= int(hd["Retry-After"]) <= 3600)
            self.assertEqual((hd.get("X-Robots-Tag"), hd.get("Cache-Control")), ("noindex, nofollow", "no-store"))
            self.assertEqual(self._req("GET", CSV_PATH, one)[0], 429)
            self.assertEqual(self._req("HEAD", JSON_PATH, one)[0], 429)
            self.assertEqual(self._req("GET", JSON_PATH, two)[0], 200)             # a second address is a second visitor
            # the visitor is the first address of the list a proxy sends
            self.assertEqual(self._req("GET", JSON_PATH, {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"})[0], 429)
            self.assertEqual(self._req("GET", JSON_PATH, {"X-Forwarded-For": "203.0.113.9, 203.0.113.7"})[0], 200)

    def test_public_path_is_exactly_the_tracker_and_its_five_sub_paths(self):
        ok = ("", "/api-usage", "/check", "/sample.tsv", "/data.json", "/survival.csv")
        for sub in ok:
            self.assertTrue(self.run_ui.PUBLIC_PATH.match("/graduation-survival" + sub), sub)
        for sub in ("/data", "/data.jsonx", "/dataxjson", "/data.json/x", "/survival", "/survivalxcsv", "/survival.csv.gz",
                    "/latest.json", "/data.csv", "/survival.json", "/x"):
            self.assertIsNone(self.run_ui.PUBLIC_PATH.match("/graduation-survival" + sub), sub)
        for path in ("/data.json", "/survival.csv", "/hackathon/data.json", "/macro-situation/data.json"):
            self.assertIsNone(self.run_ui.PUBLIC_PATH.match(path), path)
        # the alternation of 8 Dec with the two files added, nothing else
        self.assertIn(r"graduation-survival(/api-usage|/check|/sample\.tsv|/data\.json|/survival\.csv)?|",
                      self.run_ui.PUBLIC_PATH.pattern)
        self.assertEqual(self.run_ui.PUBLIC_PATH.pattern.count("graduation-survival"), 1)

    def test_not_in_the_sitemap_or_robots_and_never_indexable(self):
        from ui import public, seoindex
        public.drop_caches()
        sm = public.route("/sitemap.xml")[1].decode()
        rb = public.route("/robots.txt")[1].decode()
        for path in (JSON_PATH, CSV_PATH):
            name = path.rsplit("/", 1)[1]
            self.assertNotIn(name, sm)
            self.assertNotIn(name, public.sitemap())
            self.assertNotIn(name, rb)
            allow = [ln[len("Allow: "):] for ln in rb.splitlines() if ln.startswith("Allow: ")]
            self.assertEqual([a for a in allow if (path == a.rstrip("$") if a.endswith("$") else path.startswith(a))], [])
            self.assertFalse(seoindex.indexable(path))
            self.assertIsNone(L.public_route(path))                          # not an HTML page
        urls = {u for en, hr, _p, _m in seoindex.core_urls() for u in (en, hr) if u}
        self.assertFalse(any("data.json" in u or "survival.csv" in u for u in urls))
        public.drop_caches()

    def test_the_tracker_pages_and_the_sample_list_answer_as_before(self):
        from ui import public
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db}):
            L.drop_cache()
            public.drop_caches()
            for path in ("/graduation-survival", "/hr/prezivljavanje-nakon-bondanja", "/graduation-survival/api-usage"):
                st, hd, _html = self._req("GET", path)
                self.assertEqual((st, hd.get("X-Robots-Tag")), (200, "noindex, follow"), path)
            public.drop_caches()
            L.drop_cache()


class Serve(Fixture, _Http):
    """Through the judges' local server (longtail/serve.py): the same two files."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": cls.db})
        cls.env.start()
        cls.srv = serve.make_server(port=0, db=cls.db)
        cls.srv.RequestHandlerClass.log_message = lambda *a, **k: None
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        L.drop_cache()
        cls.env.stop()
        super().tearDownClass()

    def test_both_files(self):
        with mock.patch.object(L, "summary", return_value=(self.summary, "ok")):
            self.check_both_files()

    def test_503_until_the_summary_carries_the_block(self):
        with mock.patch.object(L, "summary", return_value=({"v": 3, "n": 900}, "ok")):
            self.check_not_ready()

    def test_429_by_the_client_address(self):
        with mock.patch.object(L, "summary", return_value=(self.summary, "ok")), \
                mock.patch.object(lt2, "_LIMITER", lt2.Limiter(limit=2)):
            self.assertEqual(self._req("GET", JSON_PATH)[0], 200)
            self.assertEqual(self._req("GET", CSV_PATH, {"X-Forwarded-For": "203.0.113.7"})[0], 200)
            st, hd, _body = self._req("GET", JSON_PATH, {"X-Forwarded-For": "203.0.113.8"})   # no proxy here: ignored
            self.assertEqual(st, 429)
            self.assertTrue(hd["Retry-After"].isdigit())

    def test_the_real_summary_of_this_store(self):
        """No mock: the pages' own summary of the database. Until the pages put the block into it the files say
        "computing"; once they do, the files carry it."""
        L.drop_cache()
        st, hd, body = self._req("GET", JSON_PATH)
        self.assertIn(st, (200, 503))
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        d = json.loads(body)
        if st == 503:
            self.assertEqual(d["message"], "computing, try again in a few minutes")
        else:
            self.assertIn("curve", d)
            self.assertNotIn("latest", d)

    def test_other_paths_as_before(self):
        st, hd, body = self._req("GET", "/graduation-survival/data.jsonx")
        self.assertEqual(st, 404)
        self.assertIn(b"serves only the Graduation Survival Tracker pages", body)
        st, hd, _body = self._req("GET", "/graduation-survival")
        self.assertEqual((st, hd.get("X-Robots-Tag")), (200, "noindex, follow"))

    def test_lt2_never_imports_the_pages(self):
        import subprocess
        code = ("import sys; import longtail.lt2 as m; "
                "bad = [k for k in sys.modules if k == 'run_ui' or k == 'ui' or k.startswith('ui.')]; "
                "print(bad); sys.exit(1 if bad else 0)")
        run = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
