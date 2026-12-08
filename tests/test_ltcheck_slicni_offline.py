"""Earlier graduations like this one under the check result (longtail/checkslicni.py and its insert in ui/ltcheck.py),
offline only, on the synthetic tracker database of tests/test_longtailui_offline.build_db.

Covered: the examples are exactly the closest earlier graduations of the same launchpad by an independent oracle built
from ui.longtailpub.pool_fates (never the same token, never a pool younger than 7 days, only the same launchpad, one
pool per token, outcomes equal pool_fates and check.pool_fate); a pool whose path stops before 7 days without a death
is left out; at most k + 3 SQL statements even when every candidate fails, at most MAX_ROWS rows from the pools
statement; an empty, missing or foreign database gives [] and no block; bad inputs make no statement; hostile names
are escaped and cut to 40 characters; EN = HR keys; on the page the block sits under the reasons for a graduation
from the database and for one checked live (with the live FDV and no extra outside call), and never for on_curve,
not_launchpad, invalid or not_token."""
import copy
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import analyze as A  # noqa: E402
from longtail import check as K  # noqa: E402
from longtail import checkslicni as S  # noqa: E402
from longtail import pumpcurve as PC  # noqa: E402
from longtail import store  # noqa: E402
from tests import test_ltcheck_offline as TT  # noqa: E402
from tests.test_ltcheck_offline import (CREATED, GRAD_POOL, MINT, NOW, PAIRS, POOL_ACC, WALLET, WALLET_ACC,  # noqa: E402
                                        Net, _fix, curve_acc, mint_acc)
from ui import longtailpub as LT  # noqa: E402
from ui import ltcheck as P  # noqa: E402
from ui.html import esc  # noqa: E402

DAY = 86400
UA = "Mozilla/5.0 (X11; Linux x86_64)"
GT = re.compile(r'href="https://www\.geckoterminal\.com/solana/pools/([1-9A-HJ-NP-Za-km-z]+)"')


def expected(rows, lp, fdv0, now, excl=None, k=S.K):
    """The oracle: from pool_fates rows (one per token, the tracker's rule), the same launchpad, older than 7 days,
    starting value within the internal window, a known outcome at 7 days, closest first."""
    lo, hi = max(fdv0 / S.FACTOR, A.MIN_GRAD_FDV), min(fdv0 * S.FACTOR, A.MAX_GRAD_FDV)
    keep = []
    for r in rows:
        if r["launchpad"] != lp or not r["created_ts"] or r["created_ts"] >= now - 7 * DAY:
            continue
        if not r["fdv0"] or not lo <= r["fdv0"] <= hi or (excl and r["token"] == excl):
            continue
        if not ((r["event"] is not None and r["event"] <= 168) or r["last"] >= 168):
            continue
        keep.append(r)
    keep.sort(key=lambda r: (abs(math.log(r["fdv0"]) - math.log(fdv0)), -r["created_ts"], r["pool"]))
    return keep[:k]


def block_of(html):
    m = re.search(r"<div class=ltc-sim>.*?</div>", html, re.S)
    return m.group(0) if m else ""


class Db(TT.Base):
    setUpClass = classmethod(TT.WithDb.setUpClass.__func__)
    tearDownClass = classmethod(TT.WithDb.tearDownClass.__func__)
    _real_addresses = staticmethod(TT.WithDb._real_addresses)

    def setUp(self):
        super().setUp()
        os.environ["LONGTAIL_DB"] = self.path
        self.con = LT._ro(self.path)
        self.rows = LT.pool_fates(self.con)
        self.ref = {r["pool"]: r for r in self.rows}
        self.tmp2 = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.con.close()
        TT.wait_for_tracker()   # a refresh still running may write next to a copied database
        self.tmp2.cleanup()
        super().tearDown()

    def copy_db(self):
        p = os.path.join(self.tmp2.name, f"copy{len(os.listdir(self.tmp2.name))}.db")
        shutil.copy(self.path, p)
        return p, sqlite3.connect(p)

    def statements(self, con, fn):
        seen = []
        con.set_trace_callback(seen.append)
        try:
            out = fn()
        finally:
            con.set_trace_callback(None)
        return out, seen


class Examples(Db):
    def test_closest_same_launchpad_known_outcome_equal_pool_fates(self):
        n = 0
        for lp in LT.LAUNCHPADS:
            for f in (30_000.0, 60_000.0, 120_000.0):
                ex = S.similar_examples(self.con, lp, f, None, NOW)
                want = expected(self.rows, lp, f, NOW)
                self.assertEqual(len(want), S.K, (lp, f))
                self.assertEqual([e["pool"] for e in ex], [r["pool"] for r in want], (lp, f))
                for e in ex:
                    r = self.ref[e["pool"]]   # every example is a pool_fates row: one per token, is_grad, valid path
                    self.assertEqual(r["launchpad"], lp)
                    self.assertEqual(set(e), {"name", "created_ts", "dead_after_h", "alive_7d", "peak_x", "pool"})
                    self.assertEqual((e["name"], e["created_ts"], e["peak_x"]), (r["name"], r["created_ts"],
                                                                                 r["peak_x"]))
                    if r["event"] is not None and r["event"] <= 168:
                        self.assertEqual(e["dead_after_h"], round(r["event"], 2))
                        self.assertFalse(e["alive_7d"])
                    else:
                        self.assertIsNone(e["dead_after_h"])
                        self.assertTrue(e["alive_7d"])
                        self.assertGreaterEqual(r["last"], 168)
                    self.assertEqual(K.pool_fate(self.con, e["pool"]), r)   # the core's single-pool mirror agrees
                    self.assertLess(e["created_ts"], NOW - 7 * DAY)
                    n += 1
        self.assertEqual(n, 3 * 3 * S.K)

    def test_never_the_same_token(self):
        top = S.similar_examples(self.con, "pump.fun", 60_000.0, None, NOW)[0]
        tok = self.ref[top["pool"]]["token"]
        f0 = self.ref[top["pool"]]["fdv0"]
        self.assertEqual(S.similar_examples(self.con, "pump.fun", f0, None, NOW)[0]["pool"], top["pool"])
        ex = S.similar_examples(self.con, "pump.fun", f0, tok, NOW)
        self.assertEqual(len(ex), S.K)
        self.assertNotIn(top["pool"], [e["pool"] for e in ex])
        self.assertNotIn(tok, [self.ref[e["pool"]]["token"] for e in ex])
        self.assertEqual([e["pool"] for e in ex], [r["pool"] for r in expected(self.rows, "pump.fun", f0, NOW, tok)])

    def test_old_token_gets_only_graduations_before_its_own(self):
        """Review 8.12.: the heading says "earlier". A checked token older than 7 days got the closest graduations
        older than 7 days by the clock, so most of them came after its own graduation (180 of 212 such tokens in this
        database). Every example now graduated before the checked token."""
        n = 0
        for r in sorted(self.rows, key=lambda r: r["created_ts"]):
            if not r["launchpad"] or not r["fdv0"] or NOW - r["created_ts"] < 9 * DAY:
                continue
            loose = expected(self.rows, r["launchpad"], r["fdv0"], NOW, r["token"])
            want = expected(self.rows, r["launchpad"], r["fdv0"], r["created_ts"] + 7 * DAY, r["token"])
            if len(want) < S.MIN_SHOWN or not any(x["created_ts"] > r["created_ts"] for x in loose):
                continue
            res = {"state": "graduated", "launchpad": r["launchpad"], "fdv0": r["fdv0"], "mint": r["token"],
                   "created_ts": r["created_ts"], "checked_ts": NOW}
            for lang in ("en", "hr"):
                blk = S.block(res, lang, con=self.con)
                self.assertEqual(GT.findall(blk), [x["pool"] for x in want])
            for x in want:
                self.assertLess(x["created_ts"], r["created_ts"])
            n += 1
        self.assertGreater(n, 0)   # the rule bites: there were later graduations among the closest by the clock
        # a token younger than 7 days (or a result without its graduation time) keeps the clock's 7-day rule
        young = {"state": "graduated", "launchpad": "pump.fun", "fdv0": 60_000.0, "mint": None, "checked_ts": NOW}
        want = [x["pool"] for x in expected(self.rows, "pump.fun", 60_000.0, NOW)]
        self.assertEqual(GT.findall(S.block(young, "en", con=self.con)), want)
        self.assertEqual(GT.findall(S.block(dict(young, created_ts=NOW - 3600), "en", con=self.con)), want)
        self.assertEqual(GT.findall(S.block(dict(young, created_ts="x"), "en", con=self.con)), want)

    def test_never_younger_than_7_days(self):
        now = NOW - 4 * DAY   # pools 4-7 days old at this moment have full candles (a known path) and must still wait
        for lp in LT.LAUNCHPADS:
            ex = S.similar_examples(self.con, lp, 60_000.0, None, now)
            self.assertTrue(ex)
            for e in ex:
                self.assertLess(e["created_ts"], now - 7 * DAY)
            self.assertEqual([e["pool"] for e in ex], [r["pool"] for r in expected(self.rows, lp, 60_000.0, now)])
        # the rule bites: without it, a younger pool with a complete path would have been among the closest
        loose = expected(self.rows, "pump.fun", 60_000.0, now + 7 * DAY)
        self.assertTrue(any(now - 7 * DAY <= r["created_ts"] < now for r in loose))

    def test_not_another_launchpad_even_when_closer(self):
        lb = expected(self.rows, "letsbonk", 60_000.0, NOW)
        pump = {r["pool"] for r in self.rows if r["launchpad"] == "pump.fun"}
        ex = S.similar_examples(self.con, "letsbonk", 60_000.0, None, NOW)
        self.assertEqual([e["pool"] for e in ex], [r["pool"] for r in lb])
        self.assertFalse(pump & {e["pool"] for e in ex})
        self.assertEqual(S.similar_examples(self.con, "moonshot", 60_000.0, None, NOW), [])
        # the pump.fun DEX but not a pump.fun graduation by the tracker's rule (no launchpad column, no "pump" mint
        # suffix): ui.longtailpub._launchpad says None, so it is never a pump.fun example, however close its start
        p, w = self.copy_db()
        w.row_factory = sqlite3.Row
        best = S.similar_examples(self.con, "pump.fun", 60_000.0, None, NOW)[0]["pool"]
        a = dict(w.execute("SELECT * FROM pools WHERE pool=?", (best,)).fetchone())
        other = PC.b58encode(__import__("hashlib").sha256(b"other dex pool").digest())
        otok = PC.b58encode(__import__("hashlib").sha256(b"other token").digest())
        self.assertFalse(otok.endswith("pump"))
        b = dict(a, pool=other, token=otok, launchpad=None, fdv0=60_000.0)
        w.execute(f"INSERT INTO pools ({','.join(b)}) VALUES ({','.join('?' * len(b))})", list(b.values()))
        w.execute("INSERT INTO candles SELECT ?, ts, o, h, l, c, v FROM candles WHERE pool=?", (other, best))
        w.commit()
        w.close()
        con = LT._ro(p)
        self.assertIsNone(next(r for r in LT.pool_fates(con) if r["pool"] == other)["launchpad"])
        ex = S.similar_examples(con, "pump.fun", 60_000.0, None, NOW)
        self.assertEqual(len(ex), S.K)
        self.assertNotIn(other, [e["pool"] for e in ex])
        con.close()

    def test_one_pool_per_token_and_only_pools_pool_fates_keeps(self):
        p, w = self.copy_db()
        w.row_factory = sqlite3.Row
        top = S.similar_examples(self.con, "pump.fun", 60_000.0, None, NOW)
        a = dict(w.execute("SELECT * FROM pools WHERE pool=?", (top[0]["pool"],)).fetchone())
        later = PC.b58encode(__import__("hashlib").sha256(b"later pool").digest())
        earlier = PC.b58encode(__import__("hashlib").sha256(b"earlier pool").digest())
        cols = ",".join(a)
        # a second, later pool of the same token with the same start: never shown (not the token's graduation)
        b = dict(a, pool=later, created_ts=a["created_ts"] + 3600)
        w.execute(f"INSERT INTO pools ({cols}) VALUES ({','.join('?' * len(a))})", list(b.values()))
        w.execute("INSERT INTO candles SELECT ?, ts + 3600, o, h, l, c, v FROM candles WHERE pool=?", (later, a["pool"]))
        w.commit()
        con = LT._ro(p)
        ex = S.similar_examples(con, "pump.fun", 60_000.0, None, NOW)
        self.assertIn(a["pool"], [e["pool"] for e in ex])
        self.assertNotIn(later, [e["pool"] for e in ex])
        # an earlier pool of the same token (far from this start): pool_fates now keeps that one, so `a` is not the
        # token's graduation any more and must not be shown
        c = dict(a, pool=earlier, created_ts=a["created_ts"] - 3600, fdv0=450_000.0, price0=4.5e-4)
        w.execute(f"INSERT INTO pools ({cols}) VALUES ({','.join('?' * len(a))})", list(c.values()))
        w.execute("INSERT INTO candles SELECT ?, ts - 3600, o * 10, h * 10, l * 10, c * 10, v FROM candles WHERE pool=?",
                  (earlier, a["pool"]))
        w.commit()
        w.close()
        con.close()
        con = LT._ro(p)
        kept = {r["pool"] for r in LT.pool_fates(con)}
        self.assertNotIn(a["pool"], kept)
        ex = S.similar_examples(con, "pump.fun", 60_000.0, None, NOW)
        self.assertEqual(len(ex), S.K)
        for e in ex:
            self.assertIn(e["pool"], kept)
        self.assertFalse({a["pool"], later, earlier} & {e["pool"] for e in ex})
        con.close()

    def test_path_that_stops_early_is_left_out(self):
        p, w = self.copy_db()
        # every pool alive and steady, but its candles stop after 20 hours: the outcome at 7 days is unknown
        w.execute("UPDATE candles SET o=(SELECT price0 FROM pools p WHERE p.pool=candles.pool), "
                  "c=(SELECT price0 FROM pools p WHERE p.pool=candles.pool), v=3000")
        w.execute("DELETE FROM candles WHERE ts >= (SELECT created_ts FROM pools p WHERE p.pool=candles.pool) + 72000")
        w.commit()
        w.close()
        con = LT._ro(p)
        self.assertTrue(all(r["event"] is None and r["last"] < 168 for r in LT.pool_fates(con)
                            if r["created_ts"] < NOW - 7 * DAY))
        for k in (1, 3, 5):
            # left out by whatever rule is in the tree (with longtail/lt2.py, its fate_one)
            self.assertEqual(S.similar_examples(con, "pump.fun", 60_000.0, None, NOW, k=k), [])
            with mock.patch.dict(sys.modules, {"longtail.lt2": None}):   # the module's own read and its budget
                ex, st = self.statements(con, lambda: S.similar_examples(con, "pump.fun", 60_000.0, None, NOW, k=k))
            self.assertEqual(ex, [])
            self.assertEqual(len(st), k + 3)   # the pools statement and k + 2 outcome reads, then it stops
        res = {"state": "graduated", "launchpad": "pump.fun", "fdv0": 60_000.0, "mint": None, "checked_ts": NOW}
        self.assertEqual(S.block(res, "en", con=con), "")
        con.close()


class Budget(Db):
    """The statement budget of the module's own read (the path used when longtail/lt2.py is missing or fails). LT2,
    9.12.: with lt2 each outcome is one lt2.fate_one call, whose statements are lt2's; that path is bounded by the
    pools read (tests/test_lt2_check_offline.py, OneRuleExamples), so these tests pin lt2 as not importable."""

    def setUp(self):
        super().setUp()
        self.no_lt2 = mock.patch.dict(sys.modules, {"longtail.lt2": None})
        self.no_lt2.start()

    def tearDown(self):
        self.no_lt2.stop()
        super().tearDown()

    def test_at_most_k_plus_3_statements(self):
        for lp in LT.LAUNCHPADS:
            for k in (1, 3, 5, 8):
                ex, st = self.statements(self.con, lambda: S.similar_examples(self.con, lp, 60_000.0, None, NOW, k=k))
                self.assertEqual(len(ex), k)
                self.assertLessEqual(len(st), k + 3, (lp, k, st))
                self.assertTrue(all(s.lstrip().upper().startswith("SELECT") for s in st))

    def test_pools_statement_returns_at_most_max_rows(self):
        p, w = self.copy_db()
        rows = []
        for i in range(300):   # 300 pools closer than any real one, older than 7 days, without any path
            pool = PC.b58encode(__import__("hashlib").sha256(b"nopath%d" % i).digest())
            tok = PC.b58encode(__import__("hashlib").sha256(b"noptok%d" % i).digest())
            rows.append((pool, tok, f"NP{i}", "pumpswap", NOW - 9 * DAY - i, 6e-5, 60_000.0 * (1 + i * 1e-7), "pump.fun"))
        w.executemany("INSERT INTO pools (pool, token, name, dex, created_ts, price0, fdv0, launchpad) "
                      "VALUES (?,?,?,?,?,?,?,?)", rows)
        w.commit()
        w.close()
        con = LT._ro(p)
        self.assertEqual(len(S._candidates(con, "pump.fun", 60_000.0, None, NOW)), S.MAX_ROWS)
        with mock.patch.object(S, "MAX_ROWS", 7):
            self.assertEqual(len(S._candidates(con, "pump.fun", 60_000.0, None, NOW)), 7)
        ex, st = self.statements(con, lambda: S.similar_examples(con, "pump.fun", 60_000.0, None, NOW))
        self.assertEqual(ex, [])                     # the closest pools have no path: nothing is guessed
        self.assertLessEqual(len(st), S.K + 3)
        con.close()
        # on the real rows a smaller cap still gives the same closest examples (the statement orders by closeness)
        full = S.similar_examples(self.con, "pump.fun", 60_000.0, None, NOW)
        with mock.patch.object(S, "MAX_ROWS", 7):
            self.assertEqual(S.similar_examples(self.con, "pump.fun", 60_000.0, None, NOW), full)

    def test_bad_inputs_make_no_statement(self):
        for args in (("pump.fun", None), ("pump.fun", 0), ("pump.fun", -5.0), ("pump.fun", "x"),
                     ("pump.fun", float("inf")), ("pump.fun", float("nan")), (None, 60_000.0), ("", 60_000.0),
                     ("moonshot", 60_000.0)):
            ex, st = self.statements(self.con, lambda: S.similar_examples(self.con, args[0], args[1], None, NOW))
            self.assertEqual((ex, st), ([], []), args)
        ex, st = self.statements(self.con, lambda: S.similar_examples(self.con, "pump.fun", 60_000.0, None, NOW, k=0))
        self.assertEqual((ex, st), ([], []))
        self.assertEqual(S.similar_examples(None, "pump.fun", 60_000.0, None, NOW), [])
        self.assertEqual(S.similar_examples(self.con, "pump.fun", 60_000.0, None, None), [])
        # a starting value far outside a graduation's range: no window, no statement
        ex, st = self.statements(self.con, lambda: S.similar_examples(self.con, "pump.fun", 5_000_000.0, None, NOW))
        self.assertEqual((ex, st), ([], []))


class NoData(TT.Base):
    RES = {"state": "graduated", "launchpad": "pump.fun", "fdv0": 60_000.0, "mint": MINT, "checked_ts": NOW}

    def test_empty_missing_and_foreign_database(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "survival.db")
            store.connect(p).close()   # the schema, no rows
            con = LT._ro(p)
            self.assertEqual(S.similar_examples(con, "pump.fun", 60_000.0, None, NOW), [])
            self.assertEqual(S.block(self.RES, "en", con=con), "")
            con.close()
            q = os.path.join(d, "other.db")   # a database without the tracker's tables
            w = sqlite3.connect(q)
            w.execute("CREATE TABLE x (a)")
            w.commit()
            w.close()
            con = LT._ro(q)
            self.assertEqual(S.similar_examples(con, "pump.fun", 60_000.0, None, NOW), [])
            self.assertEqual(S.block(self.RES, "hr", con=con), "")
            con.close()
            with mock.patch.dict(os.environ, {"LONGTAIL_DB": p}):
                self.assertEqual(S.block(self.RES, "en"), "")
        # no database file at all (the base sets LONGTAIL_DB to a path that does not exist)
        self.assertEqual(S.block(self.RES, "en"), "")
        self.assertEqual(S.block(None, "en"), "")
        self.assertEqual(S.block({"state": "graduated"}, "en"), "")

    def test_text_keys_equal(self):
        self.assertEqual(set(S.T["en"]), set(S.T["hr"]))
        for lang in ("en", "hr"):
            for v in S.T[lang].values():
                self.assertNotIn("—", v)
                for bad in ("will ", "predict", "probab", "factor", "faktor", "threshold", "prag"):
                    self.assertNotIn(bad, v.lower())


def ex_list(n, name="TOKEN / SOL"):
    out = []
    for i in range(n):
        pool = PC.b58encode(__import__("hashlib").sha256(b"ex%d" % i).digest())
        out.append({"name": name, "created_ts": NOW - (10 + i) * DAY, "dead_after_h": None if i == 1 else 3.14,
                    "alive_7d": i == 1, "peak_x": 1.84, "pool": pool})
    return out


class Html(unittest.TestCase):
    def test_counts_and_words(self):
        self.assertEqual(S.html([], "en"), "")
        self.assertEqual(S.html(ex_list(2), "en"), "")
        self.assertEqual(S.html(ex_list(2), "hr"), "")
        heads = {3: ("Three earlier graduations like this one", "Tri ranija slična bondanja"),
                 4: ("Four earlier graduations like this one", "Četiri ranija slična bondanja"),
                 5: ("Five earlier graduations like this one", "Pet ranijih sličnih bondanja")}
        for n, (en_h, hr_h) in heads.items():
            en, hr = S.html(ex_list(n), "en"), S.html(ex_list(n), "hr")
            self.assertIn(f"<h2>{en_h}</h2>", en)
            self.assertIn(f"<h2>{esc(hr_h)}</h2>", hr)
            self.assertEqual(en.count("<li>"), n)
            self.assertEqual(en.count('rel="nofollow noopener"'), n)
        self.assertEqual(S.html(ex_list(7), "en").count("<li>"), 5)
        en, hr = S.html(ex_list(5), "en"), S.html(ex_list(5), "hr")
        self.assertIn("Same launchpad, closest starting value, outcome known (older than 7 days).", en)
        self.assertIn("Isti launchpad, najbliža početna vrijednost, ishod poznat (starije od 7 dana).", hr)
        self.assertIn("dead after 3.1 h", en)
        self.assertIn("alive at 7 days", en)
        self.assertIn("peak 1.8x", en)
        self.assertIn("graduated " + LT._date(NOW - 10 * DAY, "en"), en)
        self.assertIn("mrtav nakon 3,1 h", hr)
        self.assertIn("živ nakon 7 dana", hr)
        self.assertIn("vrh 1,8x", hr)
        self.assertIn("bondao " + LT._date(NOW - 10 * DAY, "hr"), hr)
        for h in (en, hr):
            self.assertNotIn("<table", h)
            self.assertNotIn("—", h)
            self.assertIn(f'href="https://www.geckoterminal.com/solana/pools/{ex_list(1)[0]["pool"]}"', h)

    def test_hostile_and_long_names(self):
        bad = "<img src=x onerror=alert(1)>" + "A" * 60
        out = S.html(ex_list(5, name=bad), "en")
        self.assertNotIn("<img", out)
        self.assertIn(esc(bad[:40]) + "</a>", out)
        self.assertNotIn("A" * 33, out)        # cut to 40 characters before escaping
        ex = ex_list(5)
        ex[0]["pool"] = 'x" onmouseover="alert(1)'   # never a link from something that is not an address
        ex[1]["name"] = None
        out = S.html(ex, "en")
        self.assertNotIn("onmouseover", out)
        self.assertEqual(out.count('rel="nofollow noopener"'), 4)
        self.assertIn("Unnamed token", out)
        self.assertIn("Token bez imena", S.html(ex, "hr"))


# ---------- on the check page ----------------------------------------------------------------------------------------

class OnPage(Db):
    def page(self, method, lang, net, now, qs=None, form=None, ua=UA, con=True):
        code, body = P.handle(method, P.PATHS[lang], qs or {}, form, "1.2.3.4", ua, lang,
                              con=self.con if con else None, now=now, fetch=net)
        self.assertEqual(code, 200)
        return body.decode("utf-8")

    def test_database_token_shows_examples_under_the_reasons(self):
        r0 = TT.WithDb._valid(self, lambda r: r["event"] is None and NOW - r["created_ts"] < 20 * 3600)
        acc = {r0["token"]: mint_acc(), r0["pool"]: POOL_ACC, PC.curve_address(r0["token"]): curve_acc(1)}
        want = [r["pool"] for r in expected(self.rows, r0["launchpad"], r0["fdv0"], NOW, r0["token"])]
        self.assertEqual(len(want), S.K)
        for lang, head in (("en", "Five earlier graduations like this one"), ("hr", "Pet ranijih sličnih bondanja")):
            for ua in (UA, "Googlebot/2.1"):
                K.reset()
                net = Net(accounts=acc, cg_err=AssertionError("no CoinGecko call for a database token"))
                html = self.page("GET", lang, net, NOW, qs={"pool": r0["pool"]}, ua=ua)
                self.assertEqual(re.search(r'data-state="([a-z_]+)"', html).group(1), "graduated")
                blk = block_of(html)
                self.assertIn(f"<h2>{esc(head)}</h2>", blk)
                self.assertEqual(GT.findall(blk), want)
                self.assertNotIn(r0["pool"], blk)    # never the same token
                self.assertEqual(len(net.cg()), 0)
                # under the reasons, before the check time and the facts row
                i = html.index("<div class=ltc-sim>")
                self.assertLess(html.index("</ul>"), i)
                self.assertLess(i, html.index(P.T[lang]["checked"].split("{")[0].strip()))
                self.assertLess(i, html.index("class=ltc-fx"))

    def test_token_checked_live_uses_the_live_start_and_no_extra_call(self):
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        now = CREATED + 14 * 60
        res = K.check(MINT, con=self.con, now=now, fetch=Net(accounts=acc))
        self.assertFalse(res["in_sample"])
        self.assertAlmostEqual(res["fdv0"], 60_000.0, places=0)   # p0 6e-5 of the live candles x 1e9
        want = [r["pool"] for r in expected(self.rows, "pump.fun", res["fdv0"], now, MINT)]
        for lang in ("en", "hr"):
            K.reset()
            net = Net(accounts=acc)
            html = self.page("POST", lang, net, now, form={"token": MINT})
            self.assertEqual(GT.findall(block_of(html)), want)
            self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))   # exactly the check's own calls
            self.assertNotIn(MINT, block_of(html))

    def test_no_block_for_other_states(self):
        pools = _fix("token_pools.json")
        curve_only = copy.deepcopy(pools)
        curve_only["data"] = [p for p in curve_only["data"] if p["relationships"]["dex"]["data"]["id"] == "pump-fun"]
        orca = copy.deepcopy(pools)
        for p in orca["data"]:
            p["relationships"]["dex"]["data"]["id"] = "orca"
        cases = (("on_curve", MINT, lambda: Net(pools=curve_only, accounts={MINT: mint_acc(),
                                                                           PAIRS[MINT]: curve_acc(0)})),
                 ("not_launchpad", MINT, lambda: Net(pools=orca, accounts={MINT: mint_acc()})),
                 ("invalid", "not an address", lambda: Net()),
                 ("not_token", WALLET, lambda: Net(pools={"data": []}, accounts={WALLET: WALLET_ACC})),
                 ("not_indexed", MINT, lambda: Net(pools={"data": []}, accounts={MINT: mint_acc()})))
        for state, text, net in cases:
            for lang in ("en", "hr"):
                K.reset()
                html = self.page("POST", lang, net(), CREATED + 14 * 60, form={"token": text})
                self.assertEqual(re.search(r'data-state="([a-z_]+)"', html).group(1), state)
                self.assertNotIn("ltc-sim", html, (state, lang))
        # and for the state of a check made on any of them, straight through the block
        for st in ("on_curve", "not_launchpad", "invalid", "not_token", "not_indexed", "unavailable", "busy"):
            self.assertEqual(S.block({"state": st, "launchpad": "pump.fun", "fdv0": 60_000.0, "checked_ts": NOW},
                                     "en", con=self.con), "")

    def test_without_a_database_the_page_is_unchanged(self):
        acc = {MINT: mint_acc(), GRAD_POOL: POOL_ACC, PAIRS[MINT]: curve_acc(1)}
        os.environ["LONGTAIL_DB"] = "/nonexistent/survival.db"
        html = self.page("POST", "en", Net(accounts=acc), CREATED + 14 * 60, form={"token": MINT}, con=False)
        self.assertEqual(re.search(r'data-state="([a-z_]+)"', html).group(1), "graduated")
        self.assertNotIn("ltc-sim", html)
        # the block's own failure never breaks the result
        with mock.patch.object(S, "similar_examples", side_effect=RuntimeError("boom")):
            K.reset()
            html = self.page("POST", "en", Net(accounts=acc), CREATED + 14 * 60, form={"token": MINT})
        self.assertEqual(re.search(r'data-state="([a-z_]+)"', html).group(1), "graduated")
        self.assertNotIn("ltc-sim", html)


if __name__ == "__main__":
    unittest.main()
