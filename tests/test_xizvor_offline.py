"""25.12.2026.: the new X reader (kol/xizvor.py), shipped off, its limits, the pauses and the paid trial's refusal.
Every request is a fake; the accounts are invented.

    python3 -m unittest tests.test_xizvor_offline
"""
import calendar
import contextlib
import copy
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from hype import apify  # noqa: E402
from kol import collect, discover, store, twapi, xizvor as xi, xprekid as xp, xproba  # noqa: E402
from makroinf import fetch, racuni, store as mstore, xapi  # noqa: E402
from ops import health  # noqa: E402
from usage import xbudzet  # noqa: E402

NOW = int(time.time())
H, D = 3600, 86400
CFG = json.load(open(os.path.join(ROOT, "kol", "config.json"), encoding="utf-8"))
SHIPPED = json.load(open(os.path.join(ROOT, "kol", "xizvor.json"), encoding="utf-8"))
TIHO = lambda *a, **k: None  # noqa: E731


def fixture(n):
    with open(os.path.join(ROOT, "tests", "fixtures", n), encoding="utf-8") as f:
        return json.load(f)


def kada(ts):
    return time.strftime("%a %b %d %H:%M:%S +0000 %Y", time.gmtime(ts))


def objava(tid, h, ts, text="gm btc", **k):
    return {"id": str(tid), "text": text, "createdAt": kada(ts), "author": {"userName": h, "followers": 9}, **k}


def http(code):
    return urllib.error.HTTPError("https://x.invalid", code, "x", {}, io.BytesIO(b"{}"))


def granice(ime, q):
    """(since, until) as this tool reads them, None = a form it does not know (measured 25.12.: 0 rows, SUCCEEDED)."""
    def t(s):
        return calendar.timegm(time.strptime(s, "%Y-%m-%d_%H:%M:%S_UTC"))
    if ime == "apidojo":
        if "since_time:" in q or "until_time:" in q:
            return None
        a, b = re.search(r" since:(\S+)", q), re.search(r" until:(\S+)", q)
        return (t(a[1]) if a else 0), (t(b[1]) if b else 1 << 40)
    if re.search(r" (since|until):", q):
        return None
    a, b = re.search(r" since_time:(\d+)", q), re.search(r" until_time:(\d+)", q)
    return int(a[1]) if a else 0, int(b[1]) if b else 1 << 40


class X:
    """A fake platform: accounts with posts, answered newest first up to maxItems per run; code/status = a failure.
    until: "radi" (kept), "gluh" (ignored), "prazno" (0 rows). visi: {tool: rows it has when it hangs}. gluhi: accounts
    whose query is silently answered with nothing."""

    def __init__(self, svijet=(), code=None, status="SUCCEEDED", usage=0, since=True, until="radi", visi=None, gluhi=()):
        self.until, self.visi, self.gluhi, self.prekinuti = until, visi or {}, set(gluhi), []
        self.abort_radi = True
        self.svijet, self.code, self.status, self.usage, self.since = list(svijet), code, status, usage, since
        self.runs, self.items = [], {}
        self.smrt, self.mreza = False, 0

    def __call__(self, path, body=None, params=None, timeout=60):
        if path.endswith("/runs"):
            self.runs.append((path, body, params))
            if self.code:
                raise self.code if isinstance(self.code, Exception) else http(self.code)
            if self.smrt:
                raise SystemExit("deploy")                        # the process dies while the run goes on
            rid = f"r{len(self.runs)}"
            self.ime = "apidojo" if "apidojo" in path else "xquik"
            if self.ime in self.visi:
                self.items[rid] = self.odgovor(body)[:self.visi[self.ime]]
                return {"data": {"id": rid, "status": "RUNNING", "defaultDatasetId": rid, "usageTotalUsd": 0}}
            self.items[rid] = self.odgovor(body) if self.status == "SUCCEEDED" else []
            return {"data": {"id": rid, "status": self.status, "defaultDatasetId": rid, "usageTotalUsd": self.usage}}
        if path.startswith("/datasets/"):
            if self.mreza:
                self.mreza -= 1
                raise ConnectionResetError("x")
            return self.items[path.split("/")[2]]
        if path.endswith("/abort"):
            rid = path.split("/")[2]
            self.prekinuti.append(rid)
            if not self.abort_radi:
                raise http(500)
            return {"data": {"id": rid, "status": "ABORTED", "defaultDatasetId": rid, "usageTotalUsd": self.usage}}
        if path.startswith("/actor-runs/") and self.visi:
            time.time.pomak += 30                                     # the clock of the test goes on with every question
            rid = path.split("/")[2]
            return {"data": {"id": rid, "status": "RUNNING", "defaultDatasetId": rid, "usageTotalUsd": 0}}
        if path.startswith("/actor-runs/"):
            return {"data": {"id": path.split("/")[2], "status": "SUCCEEDED", "usageTotalUsd": self.usage}}
        if path == "/users/me/limits":
            return {"data": {"current": {"monthlyUsageUsd": 1.0}, "limits": {"maxMonthlyUsageUsd": 100}}}
        raise AssertionError(path)

    def odgovor(self, body):
        out = []
        for q in body["searchTerms"]:
            hs = {h.lower() for h in re.findall(r"from:(\w+)", q)}
            g = granice(self.ime, q)
            if g is None or hs & self.gluhi or (g[1] < 1 << 40 and self.until == "prazno"):
                out.append({"noResults": True})
                continue
            a, b = g[0] if self.since else 0, g[1] if self.until == "radi" else 1 << 40
            hit = [p for p in self.svijet if (not hs or p["author"]["userName"].lower() in hs)
                   and a <= collect.tweet_ts(p["createdAt"]) < b]
            out += sorted(hit, key=lambda p: -collect.tweet_ts(p["createdAt"])) or [{"noResults": True}]
        if self.ime == "xquik":   # the real shape: author.username
            out = [dict(t, author={"username": t["author"]["userName"], "followers": 9}) if t.get("author") else t for t in out]
        return out[:body["maxItems"]]


class Baza(unittest.TestCase):
    ON = True

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = t.name
        xp._MEM.clear()
        self.addCleanup(xp._MEM.clear)
        env = {"XBUDZET_DB": os.path.join(self.d, "xb.db"), "DATA_DIR": self.d, "APIFY_TOKEN": "tajni-kljuc",
               "MAKROINF_DB": os.path.join(self.d, "makroinf.db")}
        self.net = mock.Mock(side_effect=AssertionError("network"))
        for p in (mock.patch.object(xp, "STATE", os.path.join(self.d, "x_prekid.json")), mock.patch.dict(os.environ, env),
                  mock.patch.object(apify, "DB", os.path.join(self.d, "hype.db")), mock.patch("usage.meter.record"),
                  mock.patch("builtins.print"), mock.patch("urllib.request.urlopen", self.net), mock.patch("time.sleep")):
            p.start()
            self.addCleanup(p.stop)
        for k in ("TWITTERAPI_IO_KEY", "X_DAY_USD", "X_MONTH_USD"):
            os.environ.pop(k, None)
        apify._month.update(ts=time.time(), usage=1.0, cap=100.0, end=NOW + 20 * D)
        self.con = store.connect(os.path.join(self.d, "kol.db"))
        self.addCleanup(self.con.close)
        if self.ON:
            self.postavi(redoslijed=["apidojo"])

    def postavi(self, **k):
        c = copy.deepcopy(SHIPPED)
        c.pop("strop_mjesec_iznimka", None)       # the usual limits whatever month the tests run in
        for i, v in k.pop("izvori", {}).items():
            c["izvori"][i].update(v)
        c.update(k)
        p = os.path.join(self.d, f"xizvor{time.time_ns()}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(c, f)
        m = mock.patch.object(xi, "CONFIG", p)
        m.start()
        self.addCleanup(m.stop)

    def platforma(self, *a, **k):
        x = X(*a, **k)
        m = mock.patch.object(apify, "_api", x)
        m.start()
        self.addCleanup(m.stop)
        return x

    @contextlib.contextmanager
    def kasnije(self, s):
        t = time.time() + s
        with mock.patch("time.time", return_value=t):
            yield

    def upit(self, *hs, since=NOW - H):
        return xi.Upit("(" + " OR ".join(f"from:{h}" for h in hs) + ")", since, None, tuple(hs))


class Iskljuceno(Baza):
    """As shipped: nothing new runs, nothing changes, and the old reserve can not start by itself."""
    ON = False

    def test_the_servers_switch(self):
        """X_CITAC switches the shipped file on and off; the limits always come from the file."""
        for v, want in (("xquik,apidojo", ["xquik", "apidojo"]), (" XQUIK , apidojo,xquik", ["xquik", "apidojo"]),
                        ("off", []), ("0", []), ("nepoznat", []), ("", [])):
            with self.subTest(v=v), mock.patch.dict(os.environ, {"X_CITAC": v}):
                self.assertEqual(xi.config()["redoslijed"], want)
                self.assertIs(xi.ukljuceno(), bool(want))
                self.assertEqual(xi.strop("strop_dan_usd"), 1.0 if want else None)
                self.assertIn(xi.strop("strop_mjesec_usd"), (30.0, 35.0) if want else (None,))
        self.assertFalse(xi.ukljuceno())                                   # and nothing of it stays behind
        self.postavi(redoslijed=["apidojo"])
        with mock.patch.dict(os.environ, {"X_CITAC": "off"}):
            self.assertFalse(xi.ukljuceno())
        self.assertTrue(xi.ukljuceno())

    def test_one_month_has_its_own_limit(self):
        """25.12.: the owner allowed 35 $ for December 2026 only; the day's limit stays."""
        def u(*d):
            return mock.patch.object(xi.time, "gmtime", lambda *a: time.struct_time(d + (0, 1, 0)))
        self.assertEqual(SHIPPED["strop_mjesec_iznimka"], {"2026-12": 35.0})
        with mock.patch.dict(os.environ, {"X_CITAC": "xquik,apidojo"}):
            for d, want in (((2026, 12, 31, 23, 59, 59), 35.0), ((2027, 1, 1, 0, 0, 0), 30.0),
                            ((2026, 11, 30, 12, 0, 0), 30.0), ((2027, 12, 5, 0, 0, 0), 30.0)):
                with self.subTest(d=d), u(*d):
                    self.assertEqual(xi.strop("strop_mjesec_usd"), want)
                    self.assertEqual(xi.strop("strop_dan_usd"), 1.0)
                    self.assertEqual((xbudzet.day_cap(), xbudzet.month_cap()), (1.0, want))
        with u(2026, 12, 26, 0, 0, 0):
            self.assertIsNone(xi.strop("strop_mjesec_usd"))                # switched off: no limit of this file
            for bad, want in ((["x"], 30.0), ({"2026-12": "abc"}, 0.0), ({"2026-12": -1}, 0.0), (None, 30.0)):
                self.postavi(redoslijed=["apidojo"], strop_mjesec_iznimka=bad)
                self.assertEqual(xi.strop("strop_mjesec_usd"), want)       # an unreadable limit buys nothing

    def test_the_servers_switch_without_the_limits_is_off(self):
        p = os.path.join(self.d, "pokvareno.json")
        with mock.patch.dict(os.environ, {"X_CITAC": "xquik"}), mock.patch.object(xi, "CONFIG", p):
            self.assertFalse(xi.ukljuceno())                               # no file
            with open(p, "w", encoding="utf-8") as f:
                f.write("{")
            self.assertFalse(xi.ukljuceno())                               # a broken one

    def test_the_shipped_switch_is_off_with_the_owners_proposal_prepared(self):
        self.assertEqual(SHIPPED["redoslijed"], [])
        self.assertEqual((SHIPPED["strop_dan_usd"], SHIPPED["strop_mjesec_usd"]), (1.0, 30.0))
        self.assertEqual((SHIPPED["influencera"], SHIPPED["influenceri_svakih_min"], SHIPPED["makro_racuna"]),
                         (122, 240, 150))
        self.assertLessEqual(SHIPPED["dnevno_usd"]["influenceri"], CFG["timeline_twapi"]["dubina_dan_usd"])
        x, a = SHIPPED["izvori"]["xquik"], SHIPPED["izvori"]["apidojo"]
        self.assertEqual((x["provjeren"], x["usd"], x["upita_po_pokretu"], x["rok_s"]), (True, 0.00015, 3, 90))
        self.assertEqual((a["provjeren"], a["usd"], a["until_provjeren"]), (True, 0.0004, False))
        self.assertFalse(x["until_provjeren"])        # the trial does not say that it was tried
        self.assertIn('["xquik", "apidojo"] = uključeno', SHIPPED["_comment"])
        self.assertIsNone(xi.strop("strop_dan_usd"))

    def test_budgets_and_gates_are_as_before(self):
        self.assertEqual((xbudzet.day_cap(), xbudzet.month_cap()), (5.0, 100.0))
        with open(apify.CONFIG, encoding="utf-8") as f:
            self.assertEqual(apify.config(), json.load(f))
        for job in (None, "discover", "moc"):
            self.assertFalse(twapi.spremno(job))
            with mock.patch.dict(os.environ, {"TWITTERAPI_IO_KEY": "x"}):
                self.assertTrue(twapi.spremno(job))
        with self.assertRaises(xp.Stoji):
            xi.search([self.upit("izmisljeni_a")], "influenceri")

    def test_without_the_old_key_the_old_reserve_buys_nothing(self):
        self.con.execute("INSERT INTO kols (handle, followers, score) VALUES ('izmisljeni_a', 90000, 50)")
        self.con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES ('1','T','izmisljeni_a',?,'call')",
                         (NOW - H,))
        x = self.platforma()
        with self.assertRaises(apify.BudgetExceeded):
            collect.timeline(self.con, CFG, now=NOW)
        self.assertEqual(x.runs, [])

    def test_trial_refuses_without_the_flag(self):
        x, red = self.platforma(), []
        with mock.patch.object(xproba, "STATE", os.path.join(self.d, "p.json")):
            self.assertEqual(xproba.main([], red.append), 2)
            self.assertEqual(xproba.main(["--samo", "xquik"], red.append), 2)
        self.assertEqual(x.runs, [])
        self.assertIn("ništa nije pokrenuto", red[-1])
        self.assertLess(sum(xproba.najvise_ukupno().values()), 1.0)

    def test_trial_cap_holds_over_runs_and_restarts(self):
        x = self.platforma([objava(k, "izmisljeni_a", NOW - k) for k in range(1, 400)])
        n = 0
        cfg = apify.config()
        cfg["daily_usd"]["x_proba"] = 50
        with mock.patch.object(xproba, "STATE", os.path.join(self.d, "p.json")), \
                mock.patch.object(xbudzet, "DAY_USD", 1e6), mock.patch.object(xbudzet, "MONTH_USD", 1e6), \
                mock.patch.object(apify, "config", lambda: cfg):
            with self.assertRaises(xproba.Strop):
                for n in range(50):
                    xproba.pokreni("apidojo", xi._ulaz("apidojo", ["from:izmisljeni_a"], 300), 300)
            self.assertLessEqual(sum(xproba._stanje()), 1.0)
            with open(xproba.STATE, "w") as f:
                f.write("{")                                  # a broken record is a used-up trial
            with self.assertRaises(xproba.Strop):
                xproba.pokreni("apidojo", {"maxItems": 20}, 20)
        self.assertEqual(len(x.runs), n)
        self.assertLessEqual(apify.spent("x_proba"), 1.0)
        self.assertTrue(all(p["maxTotalChargeUsd"] <= 0.121 for _a, _b, p in x.runs))

    def test_trial_runs_end_to_end_on_a_fake_platform(self):
        hs = [f"izmisljen{k}" for k in range(20)]
        tok = "So11111111111111111111111111111111111111112"
        for k, h in enumerate(hs * 2):
            self.con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind, source, match) VALUES (?,?,?,?,'call',"
                             "'kol_timeline','ca')", (str(k), tok, h, NOW - H))
        self.con.commit()
        x, red = self.platforma([objava(100 + k, h, NOW - 1800 - k, likeCount=30) for k, h in enumerate(hs)]), []
        with mock.patch.object(xproba, "STATE", os.path.join(self.d, "p.json")), \
                mock.patch.object(store, "DB", os.path.join(self.d, "kol.db")):
            self.assertEqual(xproba.main([xproba.DOPUSTENJE, "--samo", "apidojo"], red.append), 0)
            self.assertLess(sum(xproba._stanje()), 1.0)
        self.assertTrue(any(r.startswith("apidojo 3 pun pokret: prolaz") for r in red), red)
        self.assertTrue(any(r.startswith("8 trošak") for r in red))
        self.assertEqual({p for p, _b, _q in x.runs}, {"/acts/apidojo~tweet-scraper/runs"})
        self.assertNotIn("x_proba", apify.config()["daily_usd"])


class Oblik(Baza):
    def test_both_answers_give_the_same_posts(self):
        u = [xi.Upit("q", 0, None, ("izmisljeni_a", "izmisljeni_b", "izmisljeni_c"))]
        a, ka = xi.slozi("apidojo", fixture("x_apidojo.json"), u, 100)
        b, kb = xi.slozi("xquik", fixture("x_xquik.json"), u, 100)
        self.assertEqual((ka, kb, len(a.objave)), (None, None, 4))

        def bez(p):
            return {**p, "createdAt": collect.tweet_ts(p["createdAt"])}
        self.assertEqual([bez(p) for p in a.objave], [bez(p) for p in b.objave])
        self.assertEqual((a.odbaceno, b.odbaceno), (0, 1))                # the one without an author is never guessed
        c = a.objave[2]
        self.assertEqual((c["quoted_tweet"]["text"], c["quoted_tweet"]["author"]["userName"]),
                         ("btc to the moon", "drugi_izmisljeni"))
        row = fetch.parse(c)
        self.assertEqual((row["handle"], row["quoted_handle"]), ("Izmisljeni_C", "drugi_izmisljeni"))
        self.assertTrue(a.objave[1]["isReply"])
        self.assertIsNone(fetch.parse(a.objave[3]))                       # a repost

    def test_posts_go_to_their_own_account_and_strangers_are_dropped(self):
        ups = [self.upit("izmisljeni_a"), self.upit("izmisljeni_b")]
        r, _k = xi.slozi("apidojo", [objava(1, "Izmisljeni_B", NOW - 9), objava(2, "izmisljeni_a", NOW - 9),
                                     objava(3, "stranac", NOW - 9), objava(1, "izmisljeni_b", NOW - 9)], ups, 100)
        self.assertEqual([[p["id"] for p in x["objave"]] for x in r.po_upitu], [["2"], ["1"]])
        self.assertEqual((len(r.objave), r.odbaceno), (2, 1))

    def test_a_changed_shape_is_a_fault_not_an_empty_answer(self):
        self.platforma([])
        with mock.patch.object(X, "odgovor", lambda s, b: [{"id": str(k), "tekst": "x"} for k in range(9)]), \
                self.assertRaises(xp.Stoji):
            xi.search([self.upit("izmisljeni_a")], "influenceri")
        self.assertEqual(xp.stanje("apidojo")["razlog"], "oblik")

    def test_queries_fit_and_hold_every_account_once(self):
        hs = [f"izmisljeni{k:04d}" for k in range(150)]
        for gr, dod in ((300, ""), (300, xi.makro_dodatak()), (480, xi.makro_dodatak())):
            ups = xi.upiti(hs + ["?los račun", "izmisljeni0001"], dod, gr)
            self.assertEqual([h for _q, x in ups for h in x], hs)
            for q, x in ups:
                for ime in ("apidojo", "xquik"):
                    self.assertLessEqual(len(xi._s_vremenom(xi.Upit(q, NOW, NOW, x), ime)), gr)
                self.assertTrue(q.startswith("(") and len(x) <= 10)
        with self.assertRaises(ValueError):
            xi.upiti(hs, fetch.KW_QUERY + " -filter:retweets", 300)


class Pauze(Baza):
    def padne(self, x, vrsta, iznimka=xp.Stoji):
        with self.assertRaises(iznimka):
            xi.search([self.upit("izmisljeni_a")], vrsta)

    def test_every_failure_has_its_pause_and_one_try(self):
        for code, prva, druga in ((410, D, D), (404, D, D), (401, 6 * H, 6 * H), (403, 6 * H, 6 * H), (402, 6 * H, 6 * H),
                                  (429, 300, 600)):
            with self.subTest(code):
                x = self.platforma(code=code)
                for _k in range(4):
                    self.padne(x, "influenceri")
                    self.padne(x, "makro")
                self.assertEqual(len(x.runs), 1)
                s = xp.stanje("apidojo")
                self.assertAlmostEqual(s["until"] - time.time(), prva, delta=5)
                with self.kasnije(prva + 5):
                    self.padne(x, "makro")
                    self.padne(x, "makro")
                    self.assertAlmostEqual(xp.stanje("apidojo")["until"] - time.time(), druga, delta=5)
                self.assertEqual(len(x.runs), 2)
                x.code = None
                with self.kasnije(prva + druga + 20):
                    self.assertEqual(xi.search([self.upit("izmisljeni_a")], "makro").objave, [])
                self.assertEqual((xp.stanje("apidojo"), xi.stoji("makro")), ({}, False))

    def test_three_in_a_row_for_an_outage(self):
        for kw in ({"code": 503}, {"status": "FAILED"}, {"code": urllib.error.URLError("x")}):
            with self.subTest(str(kw)):
                x = self.platforma(**kw)
                self.padne(x, "makro", RuntimeError)
                self.padne(x, "makro", RuntimeError)
                self.padne(x, "makro")
                self.padne(x, "makro")
                self.assertEqual(len(x.runs), 3)
                with xp._brava():
                    xp._write({})

    def test_a_good_answer_starts_the_count_again(self):
        x = self.platforma()
        for _k in range(4):
            x.code = 500
            self.padne(x, "makro", RuntimeError)
            self.padne(x, "makro", RuntimeError)
            x.code = None
            xi.search([self.upit("izmisljeni_a")], "makro")
        self.assertEqual(xp.stanje("apidojo"), {})

    def test_silence_from_many_accounts_is_not_an_answer(self):
        x = self.platforma()
        ups = [self.upit(*[f"izmisljen{k}{j}" for j in range(9)], since=NOW - 4 * H) for k in range(5)]
        for _k in range(2):
            with self.assertRaises(RuntimeError):
                xi.search(ups, "influenceri")
        with self.assertRaises(xp.Stoji):
            xi.search(ups, "influenceri")
        self.assertEqual((len(x.runs), xp.stanje("apidojo")["razlog"]), (3, "prazno"))

    def test_no_money_is_not_a_fault(self):
        x = self.platforma()
        xbudzet.book("otkrivanje", 0.99, time.time(), "x")
        with self.assertRaises(xbudzet.Cap):
            xi.search([self.upit("izmisljeni_a")], "influenceri")
        with mock.patch.object(xi, "_mjesta", lambda *a: 50), self.assertRaises(apify.BudgetExceeded):
            xi.search([self.upit("izmisljeni_a")], "influenceri")
        self.assertEqual((x.runs, xp.stanje("apidojo")), ([], {}))

    def test_the_reserve_takes_only_the_next_request_and_only_when_verified(self):
        self.postavi(redoslijed=["apidojo", "xquik"], izvori={"xquik": {"provjeren": False}})
        x = self.platforma(code=410)
        for _k in range(3):
            self.padne(x, "makro")
        self.assertEqual(len(x.runs), 1)
        xp.vrati("apidojo", {"n": 0})
        self.postavi(redoslijed=["apidojo", "xquik"], izvori={"xquik": {"provjeren": True}})
        self.padne(x, "makro")
        x.code = None
        xi.search([self.upit("izmisljeni_a")], "makro")
        self.assertEqual([p.split("/")[2] for p, _b, _q in x.runs],
                         ["apidojo~tweet-scraper"] * 2 + ["xquik~x-tweet-scraper"])

    def test_a_source_deaf_to_time_is_stopped(self):
        x = self.platforma([objava(k, "izmisljeni_a", NOW - D - k) for k in range(30)], since=False)
        self.assertEqual(xi.search([self.upit("izmisljeni_a")], "influenceri").objave, [])
        self.padne(x, "influenceri")
        self.assertEqual((len(x.runs), xp.stanje("apidojo")["razlog"]), (1, "vrijeme"))

    def test_a_refused_key_is_tried_again_at_the_start(self):
        x = self.platforma(code=401)
        self.padne(x, "makro")
        xp.nakon_pokretanja()
        self.padne(x, "makro")
        self.padne(x, "makro")
        self.assertEqual(len(x.runs), 2)

    def test_the_old_source_is_never_asked_while_the_switch_is_on(self):
        g = mock.Mock()
        with mock.patch.dict(os.environ, {"TWITTERAPI_IO_KEY": "x"}):
            with self.assertRaises(xp.Stoji):
                xp.zovi(g)
            with self.assertRaises(xp.Stoji):
                twapi.user_info(self.con, "izmisljeni_a", now=NOW)
            self.assertTrue(xapi.ugasen())
            self.assertFalse(twapi.spremno("discover"))      # not on the list of jobs
        g.assert_not_called()

    def test_health_names_the_source_without_the_key(self):
        self.padne(self.platforma(code=402), "makro")
        self.assertIn("izvor apidojo stoji od", health.x_line())
        self.assertNotIn("tajni", health.x_line())


class Novac(Baza):
    def test_30_posts_cost_0012_once_and_the_limit_is_sent(self):
        x = self.platforma([objava(k, "izmisljeni_a", NOW - k) for k in range(30)])
        for usage in (0, 0.012):
            x.usage = usage
            prije = apify.spent("x_influenceri"), xbudzet.state()["today"]
            r = xi.search([self.upit("izmisljeni_a")], "influenceri", 100)
            self.assertAlmostEqual(r.usd, 0.012)
            self.assertAlmostEqual(apify.spent("x_influenceri") - prije[0], 0.012)
            self.assertAlmostEqual(xbudzet.state()["today"] - prije[1], 0.012)
        self.assertAlmostEqual(x.runs[0][2]["maxTotalChargeUsd"], 101 * 0.0004)
        self.assertEqual(self.net.call_count, 0)

    def test_the_lower_limit_wins(self):
        self.assertEqual((xbudzet.day_cap(), xbudzet.month_cap()), (1.0, 30.0))
        with mock.patch.dict(os.environ, {"X_DAY_USD": "0.5", "X_MONTH_USD": "60"}):
            self.assertEqual((xbudzet.day_cap(), xbudzet.month_cap()), (0.5, 30.0))
        self.postavi(redoslijed=["apidojo"], strop_dan_usd=50, strop_mjesec_usd=500)
        self.assertEqual((xbudzet.day_cap(), xbudzet.month_cap()), (5.0, 100.0))
        self.postavi(redoslijed=["apidojo"], strop_dan_usd="abc", strop_mjesec_usd=-1)
        self.assertEqual((xbudzet.day_cap(), xbudzet.month_cap()), (0.0, 0.0))

    def test_a_day_of_reading_stays_under_one_dollar_and_macro_gets_its_part(self):
        dan = NOW // D * D
        x = self.platforma()
        potroseno = {"influenceri": 0, "makro": 0}
        broj = [0]

        def odgovor(_s, body):
            broj[0] += 1
            return [objava(f"{broj[0]}{k}", "izmisljeni_a", time.time() - 5) for k in range(body["maxItems"])]
        with mock.patch.object(X, "odgovor", odgovor), \
                mock.patch.object(apify, "monthly", lambda: (1.0, 100.0)):
            for sat in range(0, 24):
                with mock.patch("time.time", return_value=dan + sat * H + 60.0):
                    for posao in ("influenceri", "makro"):
                        for _k in range(10):
                            try:
                                potroseno[posao] += xi.search([self.upit("izmisljeni_a", since=dan - H)], posao, 300).usd
                            except (xbudzet.Cap, apify.BudgetExceeded):
                                break
        self.assertGreater(len(x.runs), 5)
        self.assertLessEqual(sum(potroseno.values()), 1.0 + 1e-9)
        self.assertLessEqual(potroseno["influenceri"], 0.75 + 1e-9)
        self.assertGreaterEqual(potroseno["makro"], 0.17)       # 150 accounts, about 420 posts

    def test_the_month_limit_stops_reading(self):
        d1 = time.strftime("%Y-%m-01", time.gmtime(NOW))
        kraj = time.time() + (2 * D if time.gmtime(NOW).tm_mday == 1 else 0)   # the 1st has no earlier day in its month
        c = xbudzet.connect()
        c.execute("INSERT INTO xb_spend VALUES (?,?,?,?,?)", (d1, "pozivi", "x", 30.0, 1))
        c.commit()
        c.close()
        x = self.platforma()
        with mock.patch("time.time", return_value=kraj), self.assertRaises(xbudzet.Cap):
            xi.search([self.upit("izmisljeni_a")], "influenceri")
        self.assertEqual(x.runs, [])

    def test_a_run_we_lost_is_booked_in_full(self):
        self.platforma(code=TimeoutError())
        with self.assertRaises(RuntimeError):
            xi.search([self.upit("izmisljeni_a")], "makro", 100)
        self.assertAlmostEqual(apify.spent("x_makro"), 101 * 0.0004)
        for k, code in enumerate((502, ConnectionResetError()), 2):       # it may have started: booked too
            with self.subTest(str(code)):
                self.platforma(code=code)
                xp._write({})
                with self.assertRaises(RuntimeError):
                    xi.search([self.upit("izmisljeni_a")], "makro", 100)
                self.assertAlmostEqual(apify.spent("x_makro"), k * 101 * 0.0004)
        self.assertAlmostEqual(xbudzet.state()["today"], 3 * 101 * 0.0004)

    def test_a_clear_refusal_costs_nothing(self):
        import socket
        for code in (400, 402, 429, urllib.error.URLError(ConnectionRefusedError()), urllib.error.URLError(socket.gaierror())):
            with self.subTest(str(code)):
                xp._write({})
                self.platforma(code=code)
                with self.assertRaises((RuntimeError, xp.Stoji)):
                    xi.search([self.upit("izmisljeni_a")], "makro", 100)
                self.assertAlmostEqual(apify.spent("x_makro"), 0)
                self.assertAlmostEqual(xbudzet.state()["today"], 0)

    def test_a_killed_process_leaves_the_money_booked_and_the_cap_closes(self):
        x = self.platforma()
        x.smrt = True
        for _k in range(12):
            try:
                xi.search([self.upit("izmisljeni_a")], "influenceri", 300)
            except SystemExit:
                continue
            except (xbudzet.Cap, apify.BudgetExceeded):
                break
        else:
            self.fail("the cap never closed")
        self.assertAlmostEqual(apify.spent("x_influenceri"), sum(p["maxTotalChargeUsd"] for _a, _b, p in x.runs))
        self.assertAlmostEqual(xbudzet.state()["today"], apify.spent("x_influenceri"))
        self.assertLessEqual(xbudzet.state()["today"], 0.75 + 1e-9)

    def test_a_run_lost_after_its_start_gets_its_real_price_later(self):
        x = self.platforma([objava(k, "izmisljeni_a", NOW - k) for k in range(30)], usage=0.012)
        x.mreza = 99
        with self.assertRaises(RuntimeError):
            xi.search([self.upit("izmisljeni_a")], "makro", 100)
        self.assertAlmostEqual(apify.spent("x_makro"), 101 * 0.0004)
        dan = xbudzet._day(time.time())
        with self.kasnije(2 * H):
            apify.doknjizi(["x_makro"])
            self.assertAlmostEqual(apify.spent("x_makro"), 0.012)
        c = xbudzet.connect()
        self.addCleanup(c.close)
        self.assertAlmostEqual(xbudzet._spent(c, dan)["ostatak"], 0.012)

    def test_one_network_error_does_not_throw_a_paid_run_away(self):
        x = self.platforma([objava(k, "izmisljeni_a", NOW - k) for k in range(30)])
        x.mreza = 2
        self.assertEqual(len(xi.search([self.upit("izmisljeni_a")], "makro", 100).objave), 30)
        self.assertEqual((len(x.runs), xp.stanje("apidojo")), (1, {}))

    def test_two_processes_cannot_use_the_same_money(self):
        # both have passed the check of what is left (0.13 $) before either of them books
        xbudzet.book("otkrivanje", 0.87, time.time(), "x")
        x = self.platforma()
        with mock.patch.object(xi, "_mjesta", lambda *a: 299), mock.patch.object(apify, "check", lambda *a, **k: None), \
                mock.patch.object(xbudzet, "allowance", lambda s, L, f: {
                    k: {"left": max(0.0, L - sum(s.values()))} for k in xbudzet.KEYS}):
            stvarno, drugi = x.odgovor, []

            def usred(body):   # the second process starts while the first one's run is still going
                if not drugi:
                    drugi.append(1)
                    with self.assertRaises(apify.BudgetExceeded):
                        xi.search([self.upit("izmisljeni_b")], "makro", 300)
                return stvarno(body)
            x.odgovor = usred
            xi.search([self.upit("izmisljeni_a")], "influenceri", 300)
        self.assertEqual((drugi, len(x.runs)), ([1], 1))
        self.assertLessEqual(xbudzet.state()["today"], 1.0)

    def test_no_record_no_run(self):
        x = self.platforma()
        with mock.patch.object(xbudzet, "rezerviraj", side_effect=apify.sqlite3.OperationalError("locked")), \
                self.assertRaises(apify.BudgetExceeded):
            xi.search([self.upit("izmisljeni_a")], "makro", 100)
        self.assertEqual((x.runs, apify.spent("x_makro"), xp.zapis("apidojo")), ([], 0, {}))

    def test_what_the_platform_adds_later_is_booked_once(self):
        x = self.platforma([objava(1, "izmisljeni_a", NOW - 5)])
        xi.search([self.upit("izmisljeni_a")], "makro")
        x.usage = 0.05
        self.assertEqual(apify.doknjizi(["x_makro"]), 0)                  # too early
        with self.kasnije(2 * H):
            self.assertAlmostEqual(apify.doknjizi(["x_makro"]), 0.0496)
            self.assertEqual(apify.doknjizi(["x_makro"]), 0)
            self.assertAlmostEqual(apify.spent("x_makro"), 0.05)

    def test_two_processes_correct_a_run_only_once(self):
        x = self.platforma([objava(k, "aa", NOW - 60 - k) for k in range(5)])
        x.mreza = 3                                                        # the rows did not come: the highest price stays
        with self.assertRaises(RuntimeError):
            xi.search([self.upit("aa")], "influenceri", 100)
        self.assertAlmostEqual(xbudzet.state()["today"], 101 * 0.0004)
        x.usage, stvarno, unutra = 0.002, x.__call__, []

        def drugi(path, *a, **k):
            if path.startswith("/actor-runs/") and not unutra:             # the other process looks at the same run
                unutra.append(1)
                apify.doknjizi(["x_influenceri"])
            return stvarno(path, *a, **k)
        with self.kasnije(2 * H), mock.patch.object(apify, "_api", drugi):
            apify.doknjizi(["x_influenceri"])
        self.assertAlmostEqual(apify.spent("x_influenceri"), 0.002)
        self.assertAlmostEqual(sum(xbudzet._spent(xbudzet.connect(), xbudzet._day(NOW)).values()), 0.002)

    def test_the_old_stars_query_reserves_its_price_under_the_same_cap(self):
        self.postavi(redoslijed=["apidojo"], strop_dan_usd=0.0156)
        x = self.platforma([objava(k, "aa", NOW - 60 - k) for k in range(30)])
        stvarno, drugi = x.odgovor, []

        def usred(body):                                                   # another process, while the run goes on
            if not drugi:
                drugi.append(1)
                with self.assertRaises((xbudzet.Cap, apify.BudgetExceeded)):
                    xi.search([self.upit("bb")], "influenceri", 20)
            return stvarno(body)
        x.odgovor = usred
        with mock.patch.object(xbudzet, "_frac", lambda now: 1.0):
            apify.run("kol_stars", collect.X_ACTOR, {"searchTerms": ["from:aa"], "maxItems": 30, "sort": "Latest"})
        self.assertEqual((drugi, len(x.runs)), ([1], 1))
        self.assertLessEqual(xbudzet.state()["today"], 0.0156 + 1e-9)

    def test_the_key_is_in_the_header_only(self):
        with mock.patch("urllib.request.urlopen", side_effect=http(500)) as u, self.assertRaises(urllib.error.HTTPError):
            apify._api("/acts/a~b/runs", {"x": 1}, {"waitForFinish": 1})
        req = u.call_args[0][0]
        self.assertNotIn("tajni", req.full_url)
        self.assertEqual(req.get_header("Authorization"), "Bearer tajni-kljuc")


class Krug(Baza):
    def citaj(self, racuni, now=NOW):
        spremljeno, oznaceno = [], []

        def spremi(o):
            spremljeno.extend(p["id"] for p in o)
            return len(o)
        r = xi.citaj(self.con, racuni, "influenceri", spremi, lambda hs, o: oznaceno.extend(hs), now=now, log=TIHO)
        return r, spremljeno, oznaceno

    def test_a_cut_run_loses_nothing_and_buys_nothing_twice(self):
        self.postavi(redoslijed=["apidojo"], objava_po_pokretu=40, racuna_po_upitu=2)
        hs = [f"izmisljeni{k}" for k in range(4)]
        svijet = [objava(1000 * j + k, h, NOW - 60 - 97 * k - j) for j, h in enumerate(hs) for k in range(30)]
        x = self.platforma(svijet)
        r, sve, oz = self.citaj([(h, NOW - H) for h in hs])
        self.assertEqual((oz, r["ostalo"] > 0), (hs[:2], True))            # the second query was not reached
        self.assertTrue(xi.rupe(self.con, NOW))
        ceka = hs[2:]
        for k in range(20):
            r, novo, oz = self.citaj([(h, NOW - H) for h in ceka], NOW + k)
            self.assertLessEqual(set(oz), set(ceka))                       # nobody is marked twice
            ceka = [h for h in ceka if h not in oz]
            sve += novo
            if not r["ostalo"]:
                break
        self.assertEqual(ceka, [])
        self.assertEqual(sorted(set(sve)), sorted(p["id"] for p in svijet if collect.tweet_ts(p["createdAt"]) >= NOW - H))
        self.assertLessEqual(len(sve) - len(set(sve)), len(x.runs) * 2)       # only the post on the edge of a gap
        self.assertEqual(xi.rupe(self.con, NOW), [])

    def test_accounts_a_cut_run_did_not_reach_stay_due_whatever_the_upper_limit_does(self):
        for until in ("radi", "gluh", "prazno"):
            with self.subTest(until):
                self.con.execute("DELETE FROM kv")
                self.postavi(redoslijed=["apidojo"], objava_po_pokretu=40, racuna_po_upitu=2)
                hs = [f"izmisljeni{k}" for k in range(4)]
                svijet = [objava(1000 * j + k, h, NOW - 60 - 97 * k - j) for j, h in enumerate(hs) for k in range(30)]
                self.platforma(svijet, until=until)
                r, _s, oz = self.citaj([(h, NOW - H) for h in hs])
                self.assertEqual((oz, r["racuna"]), (hs[:2], 2))
                self.assertEqual([g[2] for g in xi.rupe(self.con, NOW)], [hs[:2]])
                novo, oz = [], []
                for k in range(3):
                    _r, n, o = self.citaj([(h, NOW - H) for h in hs[2:] if h not in oz], NOW + 60 + k)
                    novo, oz = novo + n, oz + o
                self.assertEqual(oz, hs[2:])
                self.assertTrue({p["id"] for p in svijet if p["author"]["userName"] in hs[2:]} & set(novo))

    def test_an_error_of_one_query_leaves_its_accounts_unread(self):
        hs = [f"izmisljeni{k:02d}" for k in range(50)]
        x = self.platforma([objava(k, h, NOW - 60) for k, h in enumerate(hs)])
        for imenuje in (True, False):
            with self.subTest(imenuje):
                stari = X.odgovor

                def odgovor(s, body):
                    zadnji = body["searchTerms"][-1]
                    out = stari(s, dict(body, searchTerms=body["searchTerms"][:-1]))
                    return out + [{"error": "rate limited", **({"searchTerm": zadnji} if imenuje else {})}]
                with mock.patch.object(X, "odgovor", odgovor):
                    r, sve, oz = self.citaj([(h, NOW - H) for h in hs])
                self.assertEqual((r["racuna"], len(sve), oz, r["ostalo"]), (40, 40, hs[:40], 1))
                self.assertEqual((xi.rupe(self.con, NOW), len(x.runs[-1][1]["searchTerms"])), ([], 5))
                self.assertEqual(xp.zapis("apidojo"), {})

    def test_a_silent_source_marks_nobody_in_the_short_last_run_either(self):
        x = self.platforma()
        hs = [f"izmisljeni{k:03d}" for k in range(122)]
        r, _s, oz = self.citaj([(h, NOW - 4 * H) for h in hs])
        self.assertEqual((len(x.runs), oz, r["racuna"]), (3, [], 0))
        self.assertEqual(xp.zapis("apidojo")["n"], 2)
        r, _s, oz = self.citaj([(h, NOW - 4 * H) for h in hs])
        self.assertEqual((len(x.runs), oz), (4, []))
        self.assertEqual(xp.stanje("apidojo")["razlog"], "prazno")

    def test_long_names_do_not_hide_a_silent_source(self):
        x = self.platforma()
        hs = [f"izmisljen{k:06d}" for k in range(150)]                     # 15 characters: fewer accounts in a run
        for _k in range(3):
            r = xi.citaj(self.con, [(h, NOW - 20 * H) for h in hs], "makro", len, lambda *a: self.fail("marked"),
                         xi.makro_dodatak(), NOW, log=TIHO)
        self.assertEqual((r["racuna"], xp.stanje("apidojo")["razlog"]), (0, "prazno"))
        self.assertLessEqual(len(x.runs), 3)

    def test_a_quiet_group_is_read_when_the_round_brought_posts(self):
        hs = [f"izmisljeni{k:03d}" for k in range(122)]
        self.platforma([objava(1, hs[0], NOW - 60), objava(2, hs[60], NOW - 60)])
        r, _s, oz = self.citaj([(h, NOW - 4 * H) for h in hs])
        self.assertEqual((sorted(oz), r["ostalo"], xp.zapis("apidojo")), (hs, 0, {}))

    def test_a_few_quiet_accounts_are_no_fault(self):
        self.platforma()
        r, _s, oz = self.citaj([("izmisljeni1", NOW - 4 * H)])
        self.assertEqual((oz, r["stao"], xp.zapis("apidojo")), (["izmisljeni1"], None, {}))

    def test_a_gap_and_new_posts_of_one_account_never_share_a_run(self):
        self.postavi(redoslijed=["apidojo"], objava_po_pokretu=40)
        svijet = ([objava(1000 + k, "aa", NOW - 3 * H - 60 * k) for k in range(30)]
                  + [objava(2000 + k, "bb", NOW - 3 * H - 600 * k) for k in range(40)])
        x = self.platforma(svijet)
        xi._kv(self.con, "x_rupe", [[NOW - 10 * H, NOW - 2 * H, ["aa", "bb"]]])
        sve = self.citaj([("aa", NOW - 20 * H), ("cc", NOW - 20 * H)])[1]
        for _p, body, _q in x.runs:
            hs = [h for q in body["searchTerms"] for h in re.findall(r"from:(\w+)", q)]
            self.assertEqual(len(hs), len(set(hs)))
        for k in range(20):
            if not xi.rupe(self.con, NOW):
                break
            sve += self.citaj([], NOW + k)[1]
        self.assertEqual({p["id"] for p in svijet if p["author"]["userName"] == "bb"} - set(sve), set())

    def test_a_failure_marks_nobody(self):
        x = self.platforma(code=410)
        r, _s, oz = self.citaj([(f"izmisljeni{k}", NOW - H) for k in range(122)])
        self.assertEqual((len(x.runs), oz, r["racuna"]), (1, [], 0))
        self.assertTrue(r["stao"] and r["ostalo"])
        r, _s, oz = self.citaj([("izmisljeni1", NOW - H)])
        self.assertEqual((len(x.runs), oz), (1, []))

    def test_missed_posts_are_not_bought_by_themselves(self):
        self.assertEqual(xi.od_kad(self.con, NOW - 6 * D, NOW), NOW - 6 * H)
        self.assertEqual(xi.od_kad(self.con, NOW + 4 * H, NOW + 8 * H), NOW + 4 * H - 300)
        self.assertEqual(xi.od_kad(self.con, NOW, NOW + 9 * D), NOW + 7 * D)


class Influenceri(Baza):
    MINT = "So11111111111111111111111111111111111111112"

    def setUp(self):
        super().setUp()
        self.hs = [f"izmisljeni{k:03d}" for k in range(130)]
        for m in (mock.patch.object(collect, "timeline_handles", lambda *a, **k: list(self.hs)),):
            m.start()
            self.addCleanup(m.stop)

    def test_122_accounts_every_4_hours(self):
        x = self.platforma([objava(900 + k, h, NOW - 60, f"buy {self.MINT}") for k, h in enumerate(self.hs)])
        self.assertEqual(collect.timeline(self.con, CFG, now=NOW), 122)
        pitano = [h for _p, b, _q in x.runs for q in b["searchTerms"] for h in re.findall(r"from:(\w+)", q)]
        self.assertEqual(sorted(pitano), self.hs[:122])
        self.assertTrue(all("-filter:retweets since:" in q for _p, b, _q in x.runs for q in b["searchTerms"]))
        n = len(x.runs)
        self.assertLessEqual(n, 3)
        self.assertEqual(collect.timeline(self.con, CFG, now=NOW + 3 * H), 0)
        self.assertEqual(len(x.runs), n)
        collect.timeline(self.con, CFG, now=NOW + 4 * H)
        self.assertIn(time.strftime("since:%Y-%m-%d_%H:%M:%S_UTC", time.gmtime(NOW - 300)), x.runs[n][1]["searchTerms"][0])
        self.assertEqual(self.con.execute("SELECT DISTINCT source FROM calls").fetchall(), [("kol_timeline",)])

    def test_when_it_stands_nothing_is_marked(self):
        self.platforma(code=403)
        for k in range(3):
            self.assertEqual(collect.timeline(self.con, CFG, now=NOW + k * 1200), 0)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM searches").fetchone()[0], 0)

    def test_other_searches_run_only_when_their_job_is_allowed(self):
        x = self.platforma([objava(1, "izmisljeni_a", NOW - 60, f"buy {self.MINT}")])
        cilj = mock.patch.object(discover, "winner_targets", lambda *a, **k: [(self.MINT, NOW - H, NOW)])
        cilj.start()
        self.addCleanup(cilj.stop)
        self.assertEqual((discover.winners(self.con, CFG, now=NOW), len(x.runs)), (0, 0))
        self.postavi(redoslijed=["apidojo"], poslovi=["influenceri", "makro", "otkrivanje"])
        self.assertEqual((discover.winners(self.con, CFG, now=NOW), len(x.runs)), (1, 1))
        self.assertAlmostEqual(twapi.spent(self.con, NOW), 0.0004)
        self.assertIsNone(self.con.execute("SELECT 1 FROM kv WHERE key LIKE 'twapi:%'").fetchone())
        self.assertEqual(xbudzet.state(NOW)["jobs"], {"otkrivanje": {"apify_x_otkrivanje": 0.0004}})


class Makro(Baza):
    def setUp(self):
        super().setUp()
        self.m = mstore.connect(os.path.join(self.d, "makroinf.db"))
        self.addCleanup(self.m.close)
        self.hs = [f"izmisljeni{k:03d}" for k in range(160)]
        for k, h in enumerate(self.hs):
            self.m.execute("INSERT INTO accounts (handle, status, regularity, added_ts) VALUES (?,?,?,?)",
                           (h, "neaktivan" if k == 3 else "aktivan", 8 - k / 100, 1))
            self.m.execute("INSERT INTO fetch_log VALUES (?, 'zadnjih', 1, 200, NULL, 'x')", (h,))
        self.m.commit()

    def test_the_150_best_once_in_20_hours(self):
        x = self.platforma([objava(900 + k, h, NOW - 60) for k, h in enumerate(self.hs)])
        r = fetch.incremental(self.m, mstore.config(), NOW, log=TIHO)
        self.assertEqual((r["accounts"], r["new"], r["left"], r["cap"], r["reaktivirano"]), (150, 150, 0, None, 1))
        self.assertEqual({h for (h,) in self.m.execute("SELECT handle FROM daily_fetch")}, set(self.hs[:150]))
        n = len(x.runs)
        self.assertLessEqual(n, 5)
        self.assertEqual(fetch.incremental(self.m, mstore.config(), NOW + 19 * H, log=TIHO)["accounts"], 0)
        self.assertEqual(len(x.runs), n)
        self.assertAlmostEqual(xbudzet.state()["cats"]["ostatak"]["spent"], 150 * 0.0004)

    def test_accounts_nobody_reads_do_not_become_inactive(self):
        self.m.execute("INSERT INTO tweets (id, handle, ts) VALUES ('1', ?, ?), ('2', ?, ?)",
                       (self.hs[0], NOW - 40 * D, self.hs[1], NOW - 40 * D))
        self.m.execute("INSERT INTO daily_fetch VALUES (?, ?, 0)", (self.hs[0], NOW - H))
        mstore.kv(self.m, racuni.CITANO_OD, {self.hs[0]: NOW - 31 * D})
        racuni.mark_inactive(self.m, mstore.config(), NOW)
        st = dict(self.m.execute("SELECT handle, status FROM accounts"))
        self.assertEqual((st[self.hs[0]], st[self.hs[1]]), ("neaktivan", "aktivan"))

    def test_a_dead_source_says_nothing_about_an_account(self):
        stao = NOW - 31 * D                                               # nothing has been read since
        self.m.execute("INSERT INTO tweets (id, handle, ts) VALUES ('1', ?, ?), ('2', ?, ?)",
                       (self.hs[0], stao - D, self.hs[1], stao - 40 * D))
        self.m.executemany("INSERT INTO daily_fetch VALUES (?, ?, 0)", [(h, stao) for h in self.hs[:2]])
        self.postavi(redoslijed=[])
        racuni.mark_inactive(self.m, mstore.config(), NOW)
        st = dict(self.m.execute("SELECT handle, status FROM accounts"))
        self.assertEqual((st[self.hs[0]], st[self.hs[1]]), ("aktivan", "neaktivan"))   # the second was read for 40 days

    def test_after_a_long_stop_the_30_days_start_again(self):
        self.m.execute("INSERT INTO tweets (id, handle, ts) VALUES ('1', ?, ?)", (self.hs[0], NOW - 40 * D))
        self.m.executemany("INSERT INTO daily_fetch VALUES (?, ?, 0)", [(h, NOW - 31 * D) for h in self.hs])
        self.platforma([objava(900, self.hs[1], NOW - 60)])

        def stanje(now):
            fetch.incremental(self.m, mstore.config(), now, log=TIHO)
            racuni.mark_inactive(self.m, mstore.config(), now)
            return self.m.execute("SELECT status FROM accounts WHERE handle = ?", (self.hs[0],)).fetchone()[0]
        self.assertEqual(stanje(NOW), "aktivan")
        c = mstore.kv_json(self.m, racuni.CITANO_OD)
        self.assertEqual(c[self.hs[0]], NOW - 6 * H)
        self.m.execute("UPDATE daily_fetch SET ts = ?", (NOW + 31 * D,))
        racuni.mark_inactive(self.m, mstore.config(), NOW + 31 * D)
        self.assertEqual(self.m.execute("SELECT status FROM accounts WHERE handle = ?", (self.hs[0],)).fetchone()[0],
                         "neaktivan")

    def test_the_word_list_comparison_counts_what_is_missed(self):
        for i, (t, macro) in enumerate((("BTC up", 1), ("bitcoin and memes", 0), ("altseason soon", 1), ("gm", 0))):
            self.m.execute("INSERT INTO tweets (id, handle, ts, text, macro) VALUES (?,?,?,?,?)",
                           (str(i), "izmisljeni_a", NOW, t, macro))
        self.m.commit()
        red = []
        s = xi.usporedba(os.path.join(self.d, "makroinf.db"), red.append)
        self.assertEqual((s["sve"], s["duga"], s["propusteno"], s["makro"], s["makro_propusteno"]), (4, 3, 1, 2, 1))
        self.assertIn("treba proširiti", red[-1])


class Vrijeme(Baza):
    """Every tool gets the time in the form it understands; what it does not understand it answers with silence."""

    def test_the_two_forms_and_their_borders(self):
        t = calendar.timegm((2026, 12, 25, 6, 0, 0))
        self.assertEqual(xi.vrijeme("apidojo", t, t + 3599), "since:2026-12-25_06:00:00_UTC until:2026-12-25_06:59:59_UTC")
        self.assertEqual(xi.vrijeme("apidojo", t - 1.0), "since:2026-12-25_05:59:59_UTC")
        self.assertEqual(xi.vrijeme("xquik", t, t + 5), f"since_time:{t} until_time:{t + 5}")
        for ime in ("apidojo", "xquik"):
            self.assertLessEqual(len(" " + xi.vrijeme(ime, t, t)), xi.VRIJEME)
            self.assertEqual(granice(ime, "q " + xi.vrijeme(ime, t, t + 5)), (t, t + 5))
        with mock.patch.dict(os.environ, {"TZ": "America/New_York"}):   # the server's own time zone changes nothing
            time.tzset()
            try:
                self.assertEqual(xi.vrijeme("apidojo", t), "since:2026-12-25_06:00:00_UTC")
            finally:
                os.environ.pop("TZ")
                time.tzset()

    def test_posts_on_the_borders(self):
        for ime in ("apidojo", "xquik"):
            self.postavi(redoslijed=[ime])
            self.platforma([objava(k, "aa", NOW - H + k) for k in (-1, 0, 1, 99, 100, 101)])
            r = xi.search([xi.Upit("(from:aa)", NOW - H, NOW - H + 100, ("aa",))], "influenceri")
            self.assertEqual(sorted(p["id"] for p in r.objave), ["0", "1", "99"], ime)   # from since on, up to until

    def test_the_whole_text_of_a_long_post(self):
        dug = "btc " * 200
        u = [xi.Upit("q", 0, None, ("aa",))]
        red = {"id": "1", "text": dug[:270], "createdAt": kada(NOW), "author": {"username": "aa"},
               "noteTweet": {"text": dug}, "quoted_tweet": {"id": "2", "text": "gm", "noteTweet": {"text": dug + "q"},
                                                            "author": {"username": "bb"}}}
        p = xi.slozi("xquik", [red], u, 9)[0].objave[0]
        self.assertEqual((p["text"], p["quoted_tweet"]["text"]), (dug, dug + "q"))
        self.assertEqual(fetch.parse(p)["text"], fetch.parse(dict(p, text=dug))["text"])
        for prazno in (None, {}, {"text": None}, {"text": ""}):
            self.assertEqual(xi.slozi("xquik", [dict(red, noteTweet=prazno)], u, 9)[0].objave[0]["text"], dug[:270])
        a = objava(3, "aa", NOW, dug[:270], fullText=dug)
        self.assertEqual(xi.slozi("apidojo", [a], u, 9)[0].objave[0]["text"], dug)


class Tisina(Baza):
    """An empty answer is not "read, nothing new" for a big group of accounts."""
    citaj = Krug.citaj
    HS = [f"izmisljeni{k:02d}" for k in range(20)]

    def test_a_silent_query_is_asked_again_and_believed_only_next_to_a_control(self):
        x = self.platforma([objava(k, h, NOW - 60 - k) for k, h in enumerate(self.HS)], gluhi=[self.HS[0]])
        r, sve, oz = self.citaj([(h, NOW - 4 * H) for h in self.HS])
        self.assertEqual((len(x.runs), len(oz), r["ostalo"]), (2, 20, 0))   # asked again next to a control: believed
        self.assertEqual(len(sve), 10 + 3)                                  # the control: up to three known posts
        kontrola = x.runs[1][1]["searchTerms"]
        self.assertEqual(len(kontrola), 2)
        self.assertFalse(set(re.findall(r"from:(\w+)", kontrola[0])) & set(re.findall(r"from:(\w+)", kontrola[1])))

    def test_a_single_silent_group_is_not_believed_without_a_control(self):
        x = self.platforma()
        r, _s, oz = self.citaj([(h, NOW - 4 * H) for h in self.HS[:10]])
        self.assertEqual((oz, r["racuna"], r["ostalo"]), ([], 0, 1))
        x.svijet = [objava(1, "treci", NOW - 60)]
        self.citaj([("treci", NOW - H)])                                    # now there is a known post
        r, _s, oz = self.citaj([(h, NOW - 4 * H) for h in self.HS[:10]])
        self.assertEqual((oz, r["ostalo"], xp.zapis("apidojo")), (self.HS[:10], 0, {}))

    def test_when_the_known_posts_are_not_found_either_the_source_is_at_fault(self):
        x = self.platforma([objava(1, "treci", NOW - 60)])
        self.citaj([("treci", NOW - H)])
        x.gluhi = {"treci"}
        for k in range(1, 4):
            r, _s, oz = self.citaj([(h, NOW - 4 * H) for h in self.HS[:10]])
            self.assertEqual((oz, r["racuna"], xp.zapis("apidojo")["n"]), ([], 0, k))
        self.assertEqual(xp.stanje("apidojo")["razlog"], "prazno")

    def test_the_second_look_finds_what_the_first_one_missed(self):
        x = self.platforma([objava(k, h, NOW - 60 - k) for k, h in enumerate(self.HS)], gluhi=[self.HS[0]])
        stari = X.odgovor

        def odgovor(s, body):
            out = stari(s, body)
            s.gluhi = set()
            return out
        with mock.patch.object(X, "odgovor", odgovor):
            _r, sve, oz = self.citaj([(h, NOW - 4 * H) for h in self.HS])
        self.assertEqual((set(sve), len(oz)), ({str(k) for k in range(20)}, 20))
        self.assertEqual(len(x.runs), 2)


class GornjaGranica(Baza):
    """apidojo's until: was not tried live: whatever it does, no gap is closed wrongly and nothing is bought in circles."""
    citaj = Krug.citaj

    def priprema(self, until, **k):
        svijet = [objava(k, "aa", NOW - 60 - 60 * k) for k in range(100)]
        x = self.platforma(svijet, until=until, **k)
        xi._kv(self.con, "x_rupe", [[NOW - 5 * H, NOW - H, ["aa"]]])
        return x, {p["id"] for p in svijet if collect.tweet_ts(p["createdAt"]) < NOW - H}

    def test_it_works(self):
        x, stare = self.priprema("radi")
        self.assertEqual((set(self.citaj([])[1]), xi.rupe(self.con, NOW)), (stare, []))
        self.assertTrue(xi._until(self.con, "apidojo"))

    def test_an_empty_answer_closes_no_gap_and_is_not_asked_in_circles(self):
        x, stare = self.priprema("prazno")
        for _k in range(5):
            self.citaj([])
        self.assertEqual((len(x.runs), len(xi.rupe(self.con, NOW))), (1, 1))
        with self.kasnije(xi.UNTIL_CEKA_S + 60):                            # one more try a day
            self.citaj([])
            self.citaj([])
        self.assertEqual(len(x.runs), 2)
        self.postavi(redoslijed=["xquik", "apidojo"])                       # the other source reads the gap
        x.until = "radi"
        self.assertEqual((set(self.citaj([])[1]), xi.rupe(self.con, NOW)), (stare, []))

    def test_an_ignored_limit_keeps_what_was_paid_and_is_not_bought_again(self):
        self.postavi(redoslijed=["apidojo"], objava_po_pokretu=40)
        x, _s = self.priprema("gluh")
        sve = self.citaj([])[1]
        self.assertEqual(sorted(map(int, sve)), list(range(40)))            # after the limit, but paid for: kept
        for _k in range(5):
            self.citaj([])
        self.assertEqual((len(x.runs), len(xi.rupe(self.con, NOW))), (1, 1))

    def test_an_ignored_limit_without_a_cut_closes_the_gap(self):
        x, stare = self.priprema("gluh")
        sve = self.citaj([])[1]
        self.assertTrue(stare <= set(sve))
        self.assertEqual((len(x.runs), xi.rupe(self.con, NOW)), (1, []))


class Sat:
    """time.time that the fake platform can move on."""

    def __init__(self):
        self.pravi, self.pomak = time.time, 0

    def __call__(self):
        return self.pravi() + self.pomak


class Visi(Baza):
    """xquik can stay "busy" for minutes."""
    citaj = Krug.citaj

    def setUp(self):
        super().setUp()
        self.postavi(redoslijed=["xquik", "apidojo"])
        m = mock.patch("time.time", Sat())
        m.start()
        self.addCleanup(m.stop)

    def alati(self, x):
        return [p.split("/")[2].split("~")[0] for p, _b, _q in x.runs]

    def test_the_first_source_reads_and_queries_stay_small(self):
        hs = [f"izmisljeni{k:03d}" for k in range(60)]
        x = self.platforma([objava(k, h, NOW - 60) for k, h in enumerate(hs)])
        r, _s, oz = self.citaj([(h, NOW - H) for h in hs])
        self.assertEqual((set(self.alati(x)), oz, r["ostalo"]), ({"xquik"}, hs, 0))
        for _p, b, q in x.runs:
            self.assertLessEqual(len(b["searchTerms"]), 3)
            self.assertTrue(all(len(t) <= 300 and t.count("from:") <= 10 for t in b["searchTerms"]))
            self.assertEqual((q["timeout"], q["waitForFinish"]), (90, 60))
        self.assertAlmostEqual(r["usd"], 60 * 0.00015)

    def test_a_hung_run_is_stopped_kept_and_paid_once_and_the_reserve_reads_only_the_rest(self):
        hs = [f"izmisljeni{k}" for k in range(4)]
        self.postavi(redoslijed=["xquik", "apidojo"], racuna_po_upitu=2)
        svijet = [objava(100 * j + k, h, NOW - 60 - 300 * k - j) for j, h in enumerate(hs) for k in range(11)]
        x = self.platforma(svijet, visi={"xquik": 10})
        t0 = time.time()
        r, sve, oz = self.citaj([(h, NOW - H) for h in hs])
        self.assertLess(time.time() - t0, 90 + apify.OK_ROK + 61)
        self.assertEqual((x.prekinuti, len(sve), oz, r["ostalo"] > 0), (["r1"], 10, hs[:2], True))
        self.assertAlmostEqual(apify.spent("x_influenceri"), 10 * 0.00015)
        self.assertAlmostEqual(xbudzet.state()["today"], 10 * 0.00015)
        self.assertEqual(xp.stanje("xquik")["razlog"], "visi")
        r, novo, oz = self.citaj([(h, NOW - H) for h in hs[2:]])            # those that were not read
        self.assertEqual((self.alati(x), oz, r["ostalo"]), (["xquik", "apidojo"], hs[2:], 0))
        self.assertEqual(set(sve + novo), {p["id"] for p in svijet})
        self.assertLessEqual(len(set(sve) & set(novo)), 1)                  # only the post on the edge
        self.assertIn("čita rezerva apidojo", health.x_line())

    def test_hung_without_a_row_marks_nobody_and_pauses_at_once(self):
        x = self.platforma([objava(1, "aa", NOW - 60)], visi={"xquik": 0})
        r, _s, oz = self.citaj([("aa", NOW - H)])
        self.assertEqual((x.prekinuti, oz, r["ostalo"], xp.stanje("xquik")["razlog"]), (["r1"], [], 1, "visi"))
        self.assertAlmostEqual(xbudzet.state()["today"], 0)
        self.assertEqual((self.citaj([("aa", NOW - H)])[2], self.alati(x)), (["aa"], ["xquik", "apidojo"]))

    def test_a_long_round_goes_on_with_the_reserve(self):
        hs = [f"izmisljeni{k:03d}" for k in range(60)]
        x = self.platforma([objava(k, h, NOW - 60) for k, h in enumerate(hs)], visi={"xquik": 5})
        r, sve, oz = self.citaj([(h, NOW - H) for h in hs])
        self.assertEqual(self.alati(x), ["xquik", "apidojo"])
        self.assertEqual((oz, len(sve)), (hs[:10] + hs[30:], 35))
        self.assertLess(r["ostalo"], 5)

    def test_hung_without_a_row_in_a_long_round_leaves_only_that_run_unread(self):
        hs = [f"izmisljeni{k:03d}" for k in range(60)]
        x = self.platforma([objava(k, h, NOW - 60) for k, h in enumerate(hs)], visi={"xquik": 0})
        r, _s, oz = self.citaj([(h, NOW - H) for h in hs])
        self.assertEqual((self.alati(x), oz, r["ostalo"], r["stao"]), (["xquik", "apidojo"], hs[30:], 3, None))

    def test_an_abort_that_does_not_get_through_keeps_the_highest_price(self):
        x = self.platforma([objava(k, "aa", NOW - 60 - k) for k in range(30)], visi={"xquik": 5})
        x.abort_radi = False
        r = xi.search([self.upit("aa")], "influenceri", 100)
        self.assertEqual((len(r.objave), r.gotov, r.odrezano), (5, False, True))
        self.assertAlmostEqual(apify.spent("x_influenceri"), 101 * 0.00015 + 0.005)
        x.visi, x.usage = {}, 0.002
        with self.kasnije(2 * H):
            apify.doknjizi(["x_influenceri"])
        self.assertAlmostEqual(apify.spent("x_influenceri"), 0.002)

    def test_a_failed_question_about_a_run_does_not_leave_it(self):
        x = self.platforma([objava(k, "aa", NOW - 60 - k) for k in range(30)], visi={"xquik": 5})
        stvarno, padova = x.__call__, [0]

        def mreza(path, *a, **k):
            if path.startswith("/actor-runs/") and not path.endswith("/abort") and padova[0] < 4:
                padova[0] += 1
                raise http(502)
            return stvarno(path, *a, **k)
        with mock.patch.object(apify, "_api", mreza):
            r = xi.search([self.upit("aa")], "influenceri", 100)
        self.assertEqual((len(r.objave), x.prekinuti, padova[0]), (5, ["r1"], 4))   # its paid rows are kept, it is stopped
        self.assertAlmostEqual(apify.spent("x_influenceri"), 5 * 0.00015)

    def test_a_failed_run_by_number_is_no_answer_either(self):
        self.postavi(redoslijed=["xquik"], poslovi=["pozivi"])
        x = self.platforma()

        def pao(path, *a, **k):
            r = X.__call__(x, path, *a, **k)
            if path.endswith("/runs"):
                r["data"]["status"] = "FAILED"
            return r
        with mock.patch.object(X, "odgovor", lambda s, b: [dict(objava(1, "aa", NOW), author={"username": "aa"})]), \
                mock.patch.object(apify, "_api", pao), self.assertRaises(RuntimeError):
            xi.by_ids(["1", "2"])

    def test_a_partial_answer_by_number_is_no_answer(self):
        self.postavi(redoslijed=["xquik"], poslovi=["pozivi"])
        self.platforma(visi={"xquik": 1})
        with mock.patch.object(X, "odgovor", lambda s, b: [
                dict(objava(1, "aa", NOW), author={"username": "aa"})]), self.assertRaises(xp.Stoji):
            xi.by_ids(["1", "2"])


class Jedna(unittest.TestCase):
    def test_only_the_reader_and_the_trial_name_the_new_tool(self):
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "tests", "node_modules")]
            for f in files:
                if f.endswith(".py") and f not in ("xizvor.py", "xproba.py"):
                    with open(os.path.join(base, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotIn("xquik/x-tweet-scraper", fh.read(), f)


if __name__ == "__main__":
    unittest.main()
