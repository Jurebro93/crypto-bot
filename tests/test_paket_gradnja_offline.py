"""The graduation data set, step 1: the builder (paket/gradnja.py) and the night starter (run_paket.py).

Offline: the big synthetic tracker of test_lt2_offline plus a made-up first-buyer file; made-up pools and wallets, no
network, no real account.

    python3 -m unittest tests.test_paket_gradnja_offline
"""
import csv
import gzip
import hashlib
import io
import json
import os
import random
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_paket  # noqa: E402
import test_lt2_offline as F  # noqa: E402
from longtail import check as C, hkanaliza as HK, lt2, store  # noqa: E402
from ops import heavy  # noqa: E402
from paket import gradnja as G  # noqa: E402
from ui import longtailpub as LT  # noqa: E402

NOW = F.NOW2
FORBIDDEN_API = None   # the word list of tests/test_javniapi_offline.py, read in setUpModule


def make_tracker(folder, per_day=120, seed=1):
    """survival.db (the big fixture) + first-buyer reads + hkfirstbuyers.db. Returns the facts the tests check."""
    db = os.path.join(folder, "survival.db")
    con = store.connect(db)
    info = F.build_lt2(con, per_day=per_day, seed=seed)
    con.close()
    ro = lt2._ro(db)
    rows = sorted(lt2.fates(ro), key=lambda r: (r["created_ts"], r["pool"]))
    ro.close()
    rng = random.Random(7)
    buyers = [F._wallet(f"buy{i}") for i in range(40)]
    busy, pda = F._wallet("busy"), F._wallet("buypda", pda=True)
    fbs, src, fates, partial, unread = {}, {}, {}, [], []
    con = sqlite3.connect(db)
    for i, r in enumerate(rows):
        pool = r["pool"]
        fates[pool] = (r["created_ts"], (r["peak_x"] or 0) >= 2, r["event"] is not None and r["event"] <= 168)
        if i % 11 == 10:                       # never read
            unread.append(pool)
            continue
        who = [busy] + rng.sample(buyers, rng.randint(3, 9)) + ([pda] if i % 9 == 0 else [])
        fbs[pool] = [(w, r["created_ts"] + 2 + 3 * k) for k, w in enumerate(who[:10])]
        kind = i % 11
        if kind == 9:                          # a read that stopped before the 10th buyer, next to a complete summary
            con.execute("INSERT INTO fb_read VALUES (?,?,?,?,?,?,?)", (pool, "helius", "partial", 4, 9, 90, NOW))
            con.execute("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)", (pool, 50, 20, 900.0, 0.4, 0.3, 1))
            partial.append(pool)
        elif kind % 3 == 0:
            con.execute("INSERT INTO fb_read VALUES (?,?,?,?,?,?,?)", (pool, "helius", "ok", 10, 3, 30, NOW))
            src[pool] = "helius"
        elif kind % 3 == 1:
            con.execute("INSERT INTO fb_read VALUES (?,?,?,?,?,?,?)", (pool, "gecko", "ok", 10, 1, 0, NOW))
            src[pool] = "gecko"
        else:
            con.execute("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)", (pool, 50, 20, 900.0, 0.4, 0.3, 1))
            src[pool] = "trades"
    con.commit()
    con.close()
    HK.write_fb({"computed": NOW, "mark": 0, "first_buyers": fbs, "src": src, "fates": fates}, HK.fb_path(db))
    creators = set()
    con = sqlite3.connect(db)
    creators.update(w for (w,) in con.execute("SELECT creator FROM creators") if w)
    con.close()
    return {"db": db, "rows": rows, "fbs": fbs, "src": src, "partial": partial, "unread": unread,
            "wallets": creators | set(buyers) | {busy, pda}, "busy": busy, "pda": pda, "info": info}


def read_gz(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_sample(path):
    with open(path, encoding="utf-8", newline="") as f:
        first = f.readline()
        return first, list(csv.DictReader(f))


def snapshot(folder):
    """{file name: bytes} of the files directly in a folder."""
    out = {}
    for n in sorted(os.listdir(folder)):
        p = os.path.join(folder, n)
        if os.path.isfile(p):
            with open(p, "rb") as f:
                out[n] = f.read()
    return out


def setUpModule():
    global FORBIDDEN_API
    import test_javniapi_offline as JT
    # "_source" is left out: creator_source and first_buyers_source are column names the brief fixes (facts about
    # where a row was read, not an internal table); every other word of the API's list holds for the files too
    FORBIDDEN_API = tuple(w for w in JT.FORBIDDEN if w != "_source")


class Built(unittest.TestCase):
    """One tracker and one build for the whole class."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.t = make_tracker(cls.tmp)
        cls.out = os.path.join(cls.tmp, "paket")
        cls.logged = []
        cls.state = G.build(now=NOW, base=cls.out, db=cls.t["db"], log=cls.logged.append)
        cls.grad = read_gz(os.path.join(cls.out, G.GRAD))
        cls.first = read_gz(os.path.join(cls.out, G.FIRST))
        cls.by_pool = {r["pool"]: r for r in cls.grad}
        cls.fate = {r["pool"]: r for r in cls.t["rows"]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def raw(self, name):
        with open(os.path.join(self.out, name), "rb") as f:
            return f.read()


class Graduations(Built):
    def test_one_row_per_token_dead_ones_included(self):
        self.assertEqual(len(self.grad), len(self.t["rows"]))
        self.assertEqual(len({r["token"] for r in self.grad}), len(self.grad))
        self.assertEqual(list(self.grad[0]), list(G.GRAD_COLS))
        self.assertNotIn("dead", self.grad[0])
        dead = [r for r in self.grad if r["death_age_h"]]
        self.assertEqual(len(dead), sum(1 for r in self.t["rows"] if r["event"] is not None))
        self.assertGreater(len(dead), 300)
        self.assertGreater(len(self.grad) - len(dead), 50)
        self.assertEqual([r["graduated_utc"] for r in self.grad], sorted(r["graduated_utc"] for r in self.grad))

    def test_blank_beyond_what_is_known(self):
        seen = {"blank": 0, "filled": 0}
        for r in self.grad:
            known = float(r["known_to_age_h"])
            f = self.fate[r["pool"]]
            if r["death_age_h"]:
                self.assertLessEqual(float(r["death_age_h"]), known + 0.01)
                self.assertAlmostEqual(float(r["death_age_h"]), f["event"], delta=0.006)
            else:
                self.assertIsNone(f["event"])
            for col, age in G.PRICE_AGES:
                if age > known:
                    self.assertEqual(r[col], "", (r["pool"], col))
                    seen["blank"] += 1
                elif r[col]:
                    self.assertAlmostEqual(float(r[col]), f["px"][str(age)], places=4)
                    seen["filled"] += 1
        self.assertGreater(seen["blank"], 500)
        self.assertGreater(seen["filled"], 200)

    def test_seen_live_is_the_trackers_own_test(self):
        for r in self.grad:
            self.assertEqual(r["seen_live"], "1" if lt2._complete(self.fate[r["pool"]]) else "0")
        c = self.state["counts"]
        live = sum(1 for r in self.grad if r["seen_live"] == "1")
        self.assertEqual((c["all"], c["tracked"], c["later"]), (len(self.grad), live, len(self.grad) - live))
        self.assertGreater(c["later"], 300)
        # 21.12. (review 0-P1): the date belongs to the count: the first tracked graduation, not the start of the
        # tracker's latest unbroken run (rows tracked before that run are in the count too)
        self.assertEqual(c["tracked_since"], min(r["graduated_utc"] for r in self.grad if r["seen_live"] == "1")[:10])

    def test_cause_and_start_value(self):
        for r in self.grad:
            f = self.fate[r["pool"]]
            self.assertEqual(r["cause"], f["cause"] or "")
            self.assertEqual(r["crash_minute"] != "", f["cause"] == "rug" and f["crash_min"] is not None)
            self.assertEqual(float(r["fdv_start_usd"]), round(f["fdv0"]))
        self.assertEqual(self.state["counts"]["rug_read"], sum(1 for f in self.t["rows"] if f["rug"] is not None))

    def test_names_cannot_run_as_formulas(self):
        self.assertEqual([G.safe_cell(x) for x in ("=1+1", "+a", "-b", "@c", "ok / SOL", "a\nb", None)],
                         ["'=1+1", "'+a", "'-b", "'@c", "ok / SOL", "a b", ""])


class Creators(Built):
    def test_counters_are_point_in_time(self):
        by = {}
        for f in self.t["rows"]:
            if f["creator"]:
                by.setdefault(f["creator"], []).append(f)
        checked = finished = 0
        for items in by.values():
            for f in items:
                r = self.by_pool[f["pool"]]
                earlier = [x for x in items if x["created_ts"] < f["created_ts"]]
                fin = [x for x in earlier if x["created_ts"] + 7 * 86400 < f["created_ts"]]
                dead = [x for x in fin if x["event"] is not None and x["event"] <= 168]
                self.assertEqual((int(r["creator_earlier_graduations"]), int(r["creator_earlier_finished"]),
                                  int(r["creator_earlier_dead_7d"])), (len(earlier), len(fin), len(dead)), f["pool"])
                self.assertEqual(int(r["creator_earlier_graduations"]), f["prior"])     # the tracker's own count
                checked += 1
                finished += len(fin)
        self.assertGreater(checked, 1000)
        self.assertGreater(finished, 500)
        for f in self.t["rows"]:
            if not f["creator"]:
                r = self.by_pool[f["pool"]]
                self.assertEqual((r["creator_id"], r["creator_source"], r["creator_earlier_graduations"],
                                  r["creator_earlier_finished"], r["creator_earlier_dead_7d"]), ("", "", "", "", ""))

    def test_a_token_launched_ten_minutes_earlier_is_earlier_but_not_finished(self):
        base = {"creator": "C", "event": 1.0}
        rows = [dict(base, pool="a", created_ts=1_000_000), dict(base, pool="b", created_ts=1_000_600),
                dict(base, pool="c", created_ts=1_000_000 + 7 * 86400), dict(base, pool="d", created_ts=1_000_001 + 7 * 86400)]
        cc = G.creator_counters(rows)
        self.assertEqual(cc["a"], (0, 0, 0))
        self.assertEqual(cc["b"], (1, 0, 0))          # ten minutes later: earlier, its week not over
        self.assertEqual(cc["c"], (2, 0, 0))          # exactly a week later: still not "ended before"
        self.assertEqual(cc["d"], (3, 1, 1))
        self.assertFalse(G.finished_before(1_000_000, 1_000_000 + 7 * 86400))
        self.assertTrue(G.finished_before(1_000_000, 1_000_001 + 7 * 86400))


class FirstBuyers(Built):
    def test_rows_ranks_and_sources(self):
        self.assertEqual(list(self.first[0]), list(G.FIRST_COLS))
        con = lt2._ro(self.t["db"])
        src = HK._fb_src(con, {r["pool"] for r in self.t["rows"]})
        con.close()
        self.assertEqual(src, self.t["src"])
        self.assertEqual(set(src.values()), {"helius", "gecko", "trades"})
        src = {p: G.SOURCE_NAME[k] for p, k in src.items()}      # the files' own names for the three reads
        tok = {r["token"]: r["pool"] for r in self.grad}
        by = {}
        for r in self.first:
            by.setdefault(tok[r["token"]], []).append(r)
        self.assertEqual(set(by), set(src))
        for pool, items in by.items():
            self.assertEqual([int(r["rank"]) for r in items], list(range(1, len(items) + 1)))
            self.assertEqual({r["source"] for r in items}, {src[pool]})
            self.assertEqual(len(items), len(self.t["fbs"][pool]))
            self.assertEqual([int(r["seconds_after_graduation"]) for r in items], [2 + 3 * k for k in range(len(items))])
            g = self.by_pool[pool]
            self.assertEqual((g["first_buyers_source"], g["first_buyers_n"]), (src[pool], str(len(items))))
        self.assertTrue(self.t["partial"])
        for pool in self.t["partial"] + self.t["unread"]:      # a partial read gives no buyer rows
            self.assertNotIn(pool, by)
            self.assertEqual((self.by_pool[pool]["first_buyers_source"], self.by_pool[pool]["first_buyers_n"]), ("", ""))
        c = self.state["counts"]
        self.assertEqual(c["first_buyers_known"], len(src))
        self.assertEqual(sum(c["first_buyers_by_source"].values()), len(src))
        self.assertEqual(c["busiest_buyers"][0], len(src))                    # the busy wallet is in every read
        self.assertEqual(c["buyers"], 42)

    def test_counters_equal_the_token_check(self):
        """The same numbers as longtail/check.py _first10 (rec rows with fin_ts < created_ts, another pool)."""
        tok = {r["token"]: r["pool"] for r in self.grad}
        by = {}
        for r in self.first:
            by.setdefault(tok[r["token"]], []).append(r)
        pools = sorted(by, key=lambda p: self.fate[p]["created_ts"])
        picked = pools[::37] + pools[-25:]
        some = 0
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": self.t["db"], "LONGTAIL_SHOW_WALLETS": "1"}):
            con = lt2._ro(self.t["db"])
            try:
                for pool in picked:
                    res = {"pool": pool, "created_ts": self.fate[pool]["created_ts"], "state": "graduated"}
                    C._first10(res, con)
                    f10 = res["first10"]
                    self.assertEqual(f10["state"], "ok")
                    self.assertEqual(G.SOURCE_NAME[f10["src"]], by[pool][0]["source"])
                    got = [(int(r["seconds_after_graduation"]), int(r["buyer_earlier_first10_tokens"]),
                            int(r["buyer_earlier_2x_7d"]), int(r["buyer_earlier_dead_7d"])) for r in by[pool]]
                    want = [(b["after_s"], b["prior"]["n"], b["prior"]["x2"], b["prior"]["dead"]) for b in f10["buyers"]]
                    self.assertEqual(got, want, pool)
                    some += sum(x[1] for x in got)
            finally:
                con.close()
        self.assertGreater(len(picked), 40)
        self.assertGreater(some, 1000)                                        # real records, not zeros against zeros

    def test_ordinary_key_column(self):
        con = sqlite3.connect(HK.fb_path(self.t["db"]))
        wallets = [w for (w,) in con.execute("SELECT wallet FROM fb ORDER BY pool, rank")]
        con.close()
        self.assertEqual({r["buyer_is_ordinary_key"] for r in self.first}, {"0", "1"})
        secret = self.raw(G.SECRET)
        pda_id = G.wallet_id(secret, self.t["pda"])
        for r in self.first:
            self.assertEqual(r["buyer_is_ordinary_key"], "0" if r["buyer_id"] == pda_id else "1")
        self.assertIn(self.t["pda"], wallets)


class Ids(Built):
    def test_no_wallet_address_in_any_output(self):
        self.assertGreater(len(self.t["wallets"]), 1000)
        logs = "\n".join(self.logged)
        for name in (*G.FILES, G.STATE):
            body = self.raw(name)
            text = (gzip.decompress(body) if name.endswith(".gz") else body).decode("utf-8")
            for w in self.t["wallets"]:
                self.assertNotIn(w, text, name)
        for w in self.t["wallets"]:
            self.assertNotIn(w, logs)
        self.assertNotIn(self.raw(G.SECRET).hex(), json.dumps(self.state))

    def test_same_wallet_same_id_in_both_files_and_after_a_second_build(self):
        secret = self.raw(G.SECRET)
        self.assertEqual(len(secret), 32)
        self.assertEqual(os.stat(os.path.join(self.out, G.SECRET)).st_mode & 0o777, 0o600)
        self.assertEqual(self.state["ids"], hashlib.sha256(secret).hexdigest()[:8])
        busy = G.wallet_id(secret, self.t["busy"])
        self.assertRegex(busy, r"^w_[0-9a-f]{12}$")
        self.assertEqual(sum(1 for r in self.first if r["buyer_id"] == busy), len(self.t["src"]))
        for f in self.t["rows"][:200]:
            if f["creator"]:
                self.assertEqual(self.by_pool[f["pool"]]["creator_id"], G.wallet_id(secret, f["creator"]))
        # a wallet that is both a creator and a first buyer has one id
        both = next(f for f in self.t["rows"] if f["creator"])
        self.assertEqual(G.wallet_id(secret, both["creator"]), self.by_pool[both["pool"]]["creator_id"])
        before = {n: self.raw(n) for n in (G.GRAD, G.FIRST, G.SAMPLE)}
        state = G.build(now=NOW + 60, base=self.out, db=self.t["db"], log=lambda _s: None)
        self.assertEqual(self.raw(G.SECRET), secret)
        self.assertEqual(state["ids"], self.state["ids"])
        for n, body in before.items():
            self.assertEqual(self.raw(n), body, n)                   # same data, same ids: the same bytes


class Sample(Built):
    def test_hundred_and_hundred_by_time_with_blank_prices(self):
        first, rows = read_sample(os.path.join(self.out, G.SAMPLE))
        self.assertTrue(first.startswith("# "))
        s = self.state["sample"]
        self.assertEqual((len(rows), s["tracked_rows"], s["earlier_rows"]), (200, 100, 100))
        self.assertIn(s["tracked_day"], first)
        self.assertIn(s["earlier_month"], first)
        self.assertEqual(list(rows[0]), list(G.GRAD_COLS))
        for r in rows:
            self.assertEqual([r[c] for c in G.SAMPLE_BLANK], [""] * 5)
            full = dict(self.by_pool[r["pool"]])
            for c in G.SAMPLE_BLANK:
                full[c] = ""
            self.assertEqual(r, full)
        a, b = rows[:100], rows[100:]
        self.assertEqual({r["seen_live"] for r in a}, {"1"})
        self.assertEqual({r["graduated_utc"][:10] for r in a}, {s["tracked_day"]})
        day = sorted((r for r in self.grad if r["seen_live"] == "1" and r["graduated_utc"][:10] == s["tracked_day"]),
                     key=lambda r: r["graduated_utc"])
        self.assertGreater(len(day), 100)
        self.assertEqual([r["pool"] for r in a], [r["pool"] for r in day[:100]])        # the first 100 by time
        self.assertEqual({r["seen_live"] for r in b}, {"0"})
        self.assertEqual({r["graduated_utc"][:7] for r in b}, {s["earlier_month"]})
        month = sorted((r for r in self.grad if r["seen_live"] == "0" and r["graduated_utc"][:7] == s["earlier_month"]),
                       key=lambda r: r["graduated_utc"])
        self.assertEqual([r["pool"] for r in b], [r["pool"] for r in month[:100]])
        # "the last calendar month before tracking began": before the tracker's own start of the unbroken live run
        self.assertLess(s["earlier_month"], G._month(lt2._since(self.t["rows"])))

    def test_tracked_day_is_the_day_of_the_public_sample_list(self):
        text = LT.sample_text(self.t["db"], NOW)
        self.assertIn(f"graduations recorded on {self.state['sample']['tracked_day']} UTC", text.splitlines()[0])

    def test_small_tracker_gives_what_there_is(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        t = make_tracker(tmp, per_day=8)
        st = G.build(now=NOW, base=os.path.join(tmp, "paket"), db=t["db"], log=lambda _s: None)
        first, rows = read_sample(os.path.join(tmp, "paket", G.SAMPLE))
        self.assertEqual(len(rows), st["sample"]["tracked_rows"] + st["sample"]["earlier_rows"])
        self.assertLess(st["sample"]["tracked_rows"], 50)
        self.assertGreater(st["sample"]["tracked_rows"], 0)
        self.assertIn(f"graduations recorded on {st['sample']['tracked_day']} UTC",
                      LT.sample_text(t["db"], NOW).splitlines()[0])


class NothingInternal(Built):
    def test_no_internal_columns_or_words(self):
        cols = set(G.GRAD_COLS) | set(G.FIRST_COLS)
        for bad in ("sens", "stands_out", "good", "dead_rec", "mint_auth", "freeze_auth", "top10_pct", "holders",
                    "dead", "wallet", "address"):
            self.assertNotIn(bad, cols)
        readme = self.raw(G.README).decode("utf-8")
        texts = {G.README: readme, G.STATE: self.raw(G.STATE).decode("utf-8"),
                 G.SAMPLE: self.raw(G.SAMPLE).decode("utf-8"),
                 G.GRAD: gzip.decompress(self.raw(G.GRAD)).decode("utf-8").split("\n", 1)[0],
                 G.FIRST: gzip.decompress(self.raw(G.FIRST)).decode("utf-8").split("\n", 1)[0]}
        for name, text in texts.items():
            low = text.lower()
            for w in FORBIDDEN_API:
                self.assertNotIn(w.lower(), low, (name, w))
            for w in ("sens", "not_shown", "wallet_kind", "sqlite", "survival.db", "hkfirstbuyers", "fb_read",
                      "PAKET_", "DATA_DIR", "70/5", "gecko\n", "apify", "twitterapi"):
                self.assertNotIn(w.lower(), low, (name, w))
        con = sqlite3.connect(self.t["db"])
        crash = con.execute("SELECT sens FROM crash LIMIT 1").fetchone()[0]
        con.close()
        self.assertNotIn(crash, gzip.decompress(self.raw(G.GRAD)).decode("utf-8"))

    def test_readme_quotes_the_public_method(self):
        readme = self.raw(G.README).decode("utf-8")
        self.assertEqual(LT.T2["en"]["m_dead"][1], G.DEAD_RULE)
        self.assertEqual(LT.T2["en"]["m_rug"][1], G.RUG_RULE)
        for part in (G.DEAD_RULE, G.RUG_RULE, G.LICENCE, G.lower_bound(self.state["counts"]), G.METHOD_URL,
                     "not financial advice",
                     "CoinGecko on-chain API (GeckoTerminal)", self.state["ids"], self.state["version"]):
            self.assertIn(part, readme)
        for col in (*G.GRAD_COLS, *G.FIRST_COLS):
            if not col.startswith("price_x_"):
                self.assertRegex(readme, rf"(?m)^{col}\b", col)
        self.assertIn("price_x_24h, _3d, _7d", readme)
        c = self.state["counts"]
        self.assertIn(f"{c['rug_read']:,} tokens", readme)
        self.assertIn(f"{c['tracked']:,} tokens were tracked from the first hour", readme)
        self.assertEqual(G.db_path(), lt2.db_path())
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": "/x/y.db"}):
            self.assertEqual(G.db_path(), lt2.db_path())


class State(Built):
    def test_files_match_their_numbers(self):
        st = G.read_state(self.out)
        self.assertEqual(st, json.loads(json.dumps(self.state)))
        for name in G.FILES:
            body = self.raw(name)
            self.assertEqual(st["files"][name]["bytes"], len(body), name)
            self.assertEqual(st["files"][name]["sha256"], hashlib.sha256(body).hexdigest(), name)
        self.assertEqual(st["files"][G.GRAD]["rows"], len(self.grad))
        self.assertEqual(st["files"][G.FIRST]["rows"], len(self.first))
        self.assertEqual(st["files"][G.SAMPLE]["rows"], 200)
        self.assertEqual(sorted(os.listdir(self.out)), sorted((*G.FILES, G.STATE, G.SECRET)))   # no temp file left
        self.assertIn("vrh memorije", self.logged[-1])
        self.assertIn(f"{G.GRAD} {len(self.grad)}", self.logged[-1])

    def test_counts(self):
        st, c = self.state, self.state["counts"]
        rows = self.t["rows"]
        self.assertEqual(st["data_from"], self.grad[0]["graduated_utc"][:10])
        self.assertEqual(st["data_to"], self.grad[-1]["graduated_utc"][:10])
        self.assertEqual(st["data_to_ts"], max(r["created_ts"] for r in rows))
        self.assertEqual(st["first_buyers_to"], G._day(NOW))
        self.assertFalse(st["collection_ended"])
        self.assertEqual(c["creator_known"], sum(1 for r in rows if r["creator"]))
        self.assertEqual(c["creators"], len({r["creator"] for r in rows if r["creator"]}))
        self.assertEqual(c["later"], c["all"] - c["tracked"])                 # never copied from another count
        self.assertEqual(c["tracked_7d"], sum(1 for r in rows if lt2._complete(r) and r["created_ts"] + 7 * 86400 <= NOW))
        self.assertEqual(sum(c["launchpads"].values()), c["all"])
        self.assertEqual(sum(m["n"] for m in st["months"]), c["all"])
        self.assertEqual(sum(m["tracked"] for m in st["months"]), c["tracked"])
        self.assertEqual(sum(m["creator_known"] for m in st["months"]), c["creator_known"])
        self.assertEqual(sum(m["first_buyers_known"] for m in st["months"]), c["first_buyers_known"])
        self.assertLessEqual(c["later_per_day_min"], c["later_per_day_max"])
        con = lt2._ro(self.t["db"])
        cap = lt2._capture(con)
        con.close()
        extra = c["capture"]["extra"]
        self.assertEqual(c["capture"], {"missed_live": cap["missed_live"], "hours": cap["hours"],
                                        "since": G._day(cap["since_ts"]), "n": cap["ours"], "extra": extra})
        # 21.12. (review 0-P4): the n behind the capture share is in the state, and it is the tracker's own share
        self.assertGreater(extra, 0)
        self.assertEqual(round(extra / (cap["ours"] + extra), 4), cap["missed_live"])
        a = c["alive_7d"]
        self.assertGreater(a["later"], a["tracked"])                           # the fixture's history is survivors

    def test_collection_ended_and_no_capture(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        db = os.path.join(tmp, "survival.db")
        shutil.copy(self.t["db"], db)
        con = sqlite3.connect(db)
        con.execute("DELETE FROM capture")       # a temp copy of made-up rows
        con.commit()
        con.close()
        st = G.build(now=NOW + 3 * 86400, base=os.path.join(tmp, "paket"), db=db, log=lambda _s: None)
        self.assertTrue(st["collection_ended"])
        self.assertNotIn("capture", st["counts"])
        self.assertIsNone(st["first_buyers_to"])                               # no first-buyer file next to the copy
        self.assertEqual(st["files"][G.FIRST]["rows"], 0)
        self.assertNotIn(b"In a check of", snapshot(os.path.join(tmp, "paket"))[G.README])

    def test_a_build_that_raises_leaves_the_old_version(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "paket")
        shutil.copytree(self.out, out)
        before = snapshot(out)
        with mock.patch.object(G, "readme_text", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                G.build(now=NOW + 9 * 86400, base=out, db=self.t["db"], log=lambda _s: None)
        real = os.replace

        def third_fails(a, b, n=[0]):
            n[0] += 1
            if n[0] == 1:
                raise OSError("disk")
            return real(a, b)
        with mock.patch.object(G.os, "replace", side_effect=third_fails):
            with self.assertRaises(OSError):
                G.build(now=NOW + 9 * 86400, base=out, db=self.t["db"], log=lambda _s: None)
        self.assertEqual(snapshot(out), before)
        with self.assertRaises(RuntimeError):                                  # no tracker: nothing is created
            G.build(now=NOW, base=os.path.join(tmp, "new"), db=os.path.join(tmp, "none.db"), log=lambda _s: None)
        self.assertFalse(os.path.exists(os.path.join(tmp, "new")))

    def test_the_tracker_is_never_written(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        for name in os.listdir(self.tmp):
            if name.endswith(".db"):
                shutil.copy(os.path.join(self.tmp, name), os.path.join(tmp, name))
        con = sqlite3.connect(os.path.join(tmp, "survival.db"))                # fold the WAL into the file first
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.close()
        want = {n: b for n, b in snapshot(tmp).items() if n.endswith(".db")}
        self.assertEqual(len(want), 2)
        G.build(now=NOW, base=os.path.join(tmp, "paket"), db=os.path.join(tmp, "survival.db"), log=lambda _s: None)
        self.assertEqual({n: b for n, b in snapshot(tmp).items() if n in want}, want)


class Starter(Built):
    """run_paket.py gradi: ends at once unless the switch is on, a build is due and it is night."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.calls = []
        p = mock.patch.object(heavy, "run", side_effect=lambda args, **kw: self.calls.append((args, kw)) or
                              __import__("subprocess").CompletedProcess(args, 0))
        p.start()
        self.addCleanup(p.stop)

    def env(self, on="1", **more):
        return mock.patch.dict(os.environ, {"DATA_DIR": self.dir, "LONGTAIL_DB": self.t["db"], "PAKET_GRADI": on, **more})

    def night(self, yes):
        return mock.patch.object(heavy, "night_now", return_value=yes)

    def nothing_written(self):
        self.assertEqual(os.listdir(self.dir), [])

    def test_switch_off_means_nothing(self):
        for value in ("", "0", "true", "on", " 2"):
            with self.env(on=value), self.night(True):
                self.assertFalse(G.gradi_on())
                self.assertEqual(run_paket.main(["gradi"]), 0)
                self.assertEqual(run_paket.main(["gradi", "sada"]), 0)
                self.assertEqual(run_paket.main(["izradi"]), 0)
        with mock.patch.dict(os.environ, {"DATA_DIR": self.dir, "LONGTAIL_DB": self.t["db"]}), self.night(True):
            os.environ.pop("PAKET_GRADI", None)
            self.assertEqual(run_paket.main(["gradi", "sada"]), 0)
            self.assertEqual(run_paket.main(["izradi"]), 0)
        self.assertEqual(self.calls, [])
        self.nothing_written()

    def test_outside_the_night_nothing_starts(self):
        with self.env(), self.night(False):
            self.assertEqual(run_paket.main(["gradi"]), 0)
            self.assertEqual(run_paket.main(["gradi", "sada"]), 0)
        self.assertEqual(self.calls, [])
        self.nothing_written()

    def test_due_at_night_runs_the_child_under_the_heavy_lane(self):
        with self.env(), self.night(True):
            self.assertTrue(G.due())
            self.assertEqual(run_paket.main(["gradi"]), 0)
        (args, kw), = self.calls
        self.assertEqual(args[1:], [os.path.join(ROOT, "run_paket.py"), "izradi"])
        self.assertEqual((kw["lane"], kw["night"]), ("a", True))
        self.nothing_written()                                   # the starter itself writes nothing

    def test_not_due_ends_at_once_and_sada_skips_only_that(self):
        shutil.copytree(self.out, os.path.join(self.dir, "paket"))      # a whole build: the files and their state
        st = dict(self.state)
        with open(os.path.join(self.dir, "paket", G.STATE), "w") as f:
            json.dump(st, f)
        with self.env(), self.night(True):
            # built today: not due, whatever the data
            with mock.patch.object(G.time, "time", return_value=NOW + 3600):
                self.assertFalse(G.due())
                self.assertEqual(run_paket.main(["gradi"]), 0)
            self.assertEqual(self.calls, [])
            # six days later and nothing newer in the tracker: a frozen source is not rebuilt
            self.assertFalse(G.due(now=NOW + 7 * 86400))
            # newer data and six days: due
            st["data_to_ts"] -= 10
            with open(os.path.join(self.dir, "paket", G.STATE), "w") as f:
                json.dump(st, f)
            self.assertFalse(G.due(now=NOW + 5 * 86400))
            self.assertTrue(G.due(now=NOW + 6 * 86400))
            with mock.patch.object(G.time, "time", return_value=NOW + 3600):
                self.assertEqual(run_paket.main(["gradi", "sada"]), 0)
        self.assertEqual(len(self.calls), 1)

    def test_the_child_builds_and_a_failure_is_exit_1(self):
        with self.env():
            self.assertEqual(run_paket.main(["izradi"]), 0)
            st = G.read_state()
            self.assertEqual(st["counts"]["all"], len(self.grad))
            self.assertEqual(sorted(os.listdir(os.path.join(self.dir, "paket"))), sorted((*G.FILES, G.STATE, G.SECRET)))
        with self.env(LONGTAIL_DB=os.path.join(self.dir, "none.db")), mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(run_paket.main(["izradi"]), 1)
            self.assertIn("ostaje prethodna verzija", err.getvalue())
        with self.env():
            self.assertEqual(G.read_state(), st)

    def test_the_starter_imports_nothing_of_the_tracker(self):
        import subprocess
        code = ("import sys, run_paket; from paket import gradnja; from ops import heavy; "
                "bad = [m for m in sys.modules if m.startswith(('longtail', 'ui'))]; print(bad); sys.exit(1 if bad else 0)")
        r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_lock_won_after_the_night_does_not_build(self):
        """ops.heavy.run(night=True) is what refuses a late start: the real function, the lock in a temp file."""
        mock.patch.stopall()
        with self.env(), mock.patch.object(heavy, "LOCK", os.path.join(self.dir, "lock")), \
                mock.patch.object(heavy, "night_now", side_effect=[True, False]), \
                mock.patch("subprocess.run") as sub, mock.patch("builtins.print"):
            self.assertEqual(run_paket.main(["gradi"]), 0)
            sub.assert_not_called()
        self.assertFalse(os.path.exists(os.path.join(self.dir, "paket")))


def build_copy(case, src_db, change=None, now=NOW):
    """A build from a temp copy of the fixture's two databases, after `change(connection)`. Returns (state, folder)."""
    tmp = tempfile.mkdtemp()
    case.addCleanup(shutil.rmtree, tmp, True)
    db = os.path.join(tmp, "survival.db")
    shutil.copy(src_db, db)
    shutil.copy(HK.fb_path(src_db), HK.fb_path(db))
    if change:
        con = sqlite3.connect(db)
        change(con)
        con.commit()
        con.close()
    out = os.path.join(tmp, "paket")
    return G.build(now=now, base=out, db=db, log=lambda _s: None), out


class Review1(Built):
    """Round 1 of the review (21.12.): the count and its date, the README's words, an interrupted build, the id key."""

    def test_tracked_count_and_its_date_are_one_thing(self):                 # 0-P1
        c = self.state["counts"]
        live = [r for r in self.grad if r["seen_live"] == "1"]
        self.assertEqual(c["tracked"], len(live))
        self.assertEqual(c["tracked_since"], min(r["graduated_utc"] for r in live)[:10])
        self.assertEqual(c["tracked_to"], max(r["graduated_utc"] for r in live)[:10])
        # the fixture has tracked rows before the tracker's unbroken live run: they are counted, so the date covers them
        self.assertLess(c["tracked_since"], G._day(lt2._since(self.t["rows"])))
        readme = self.raw(G.README).decode("utf-8")
        self.assertIn(f"{c['tracked']:,} tokens were tracked from the first hour (seen_live = 1), since "
                      f"{c['tracked_since']}.", readme)

    def test_a_day_without_live_collection_does_not_move_the_date(self):     # 0-P1
        day = max(r["created_ts"] for r in self.t["rows"]) // 86400 * 86400 - 6 * 86400
        self.assertGreater(sum(1 for r in self.t["rows"] if day <= r["created_ts"] < day + 86400), 20)

        def gap(con):
            con.execute("UPDATE pools SET first_seen_ts = created_ts + 5 * 3600 WHERE created_ts >= ? AND created_ts < ?",
                        (day, day + 86400))
        st, out = build_copy(self, self.t["db"], gap)
        c = st["counts"]
        grad = read_gz(os.path.join(out, G.GRAD))
        live = [r for r in grad if r["seen_live"] == "1"]
        self.assertLess(c["tracked"], self.state["counts"]["tracked"])           # the gap day is no longer tracked
        self.assertEqual(c["tracked"], len(live))
        self.assertEqual(c["tracked_since"], self.state["counts"]["tracked_since"])
        self.assertEqual(sum(1 for r in live if r["graduated_utc"][:10] < c["tracked_since"]), 0)
        self.assertGreater(sum(1 for r in live if r["graduated_utc"][:10] < G._day(day)), 0)
        self.assertEqual(sum(m["tracked"] for m in st["months"]), c["tracked"])

    def test_readme_says_what_peak_x_and_2x_cover(self):                     # 0-P3
        readme = " ".join(self.raw(G.README).decode("utf-8").split())
        self.assertNotIn("highest hourly close of the first 7 days", readme)
        self.assertIn("peak_x highest hourly close up to death_age_h (else up to known_to_age_h, at most the first 7 "
                      "days), as a multiple of the starting price (seen_live = 1: our first reading; seen_live = 0: the "
                      "open of the first hourly candle)", readme)
        self.assertIn("before they were seen dead, within their first 7 days", readme)
        # what the words stand on: a token seen dead keeps the peak of the hours before it
        dead = [r for r in self.t["rows"] if r["event"] is not None and r["event"] < 168]
        self.assertTrue(dead)
        for r in dead:
            self.assertEqual(r["known_h"], r["event"])

    def test_every_source_value_is_explained_in_readme(self):                # 0-P5
        readme = self.raw(G.README).decode("utf-8")
        self.assertEqual(G.CREATOR_SOURCES, lt2.CREATOR_SRC)
        for v in ({r["creator_source"] for r in self.grad} | {r["first_buyers_source"] for r in self.grad}
                  | {r["source"] for r in self.first} | set(G.CREATOR_SOURCES) | set(G.SOURCE_NAME.values())
                  | {G.OTHER}) - {""}:
            self.assertRegex(readme, rf"(?<![\w.]){v}(?![\w.])", v)
        self.assertEqual([G.creator_source(k) for k in ("gt", "curve", "launchlab", "dbc", "new_kind", None, "")],
                         ["gt", "curve", "launchlab", "dbc", "other", "", ""])
        row = dict(self.fate[self.grad[0]["pool"]], creator="X" * 40, creator_src="new_kind")
        line = G.grad_row(row, True, lambda w: "w_0", None, None, 0)
        self.assertEqual(line[G.GRAD_COLS.index("creator_source")], "other")
        self.assertEqual(readme.count("other = a read of another kind") + readme.count("other: a read of another kind"), 2)

    def test_month_and_sample_count_come_from_the_build(self):               # 0-P6
        readme = self.raw(G.README).decode("utf-8")
        since = self.state["counts"]["tracked_since"]
        month = f"{G.MONTHS_EN[int(since[5:7]) - 1]} {since[:4]}"
        self.assertIn(f"Before {month} the file holds a small part of all graduations", readme)
        self.assertNotIn("December", readme)                                    # the fixture's tracking began earlier
        self.assertIn("a free sample of 200 rows", readme)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        t = make_tracker(tmp, per_day=8)
        st = G.build(now=NOW, base=os.path.join(tmp, "paket"), db=t["db"], log=lambda _s: None)
        n = st["files"][G.SAMPLE]["rows"]
        self.assertLess(n, 200)
        small = snapshot(os.path.join(tmp, "paket"))[G.README].decode("utf-8")
        self.assertIn(f"a free sample of {n} rows", small)
        self.assertNotIn("200 rows", small)
        self.assertEqual(G.lower_bound({"tracked_since": "2026-12-02"}), G.LOWER_BOUND.format(month="December 2026"))
        self.assertEqual(G.lower_bound({"tracked_since": None}), G.LOWER_BOUND_0)
        self.assertNotIn("{", G.lower_bound({}))

    def test_capture_is_put_into_words_only_from_enough_graduations(self):   # 0-P4
        from longtail import analyze
        self.assertEqual(G.MIN_N, analyze.MIN_GROUP)
        cap = self.state["counts"]["capture"]
        self.assertIs(G.capture_shown(self.state["counts"]), cap)
        readme = " ".join(self.raw(G.README).decode("utf-8").split())
        self.assertIn(f"watched hours since {cap['since']} ({cap['n'] + cap['extra']:,} graduations), ", readme)
        for n, extra, shown in ((1, 1, False), (10, 9, False), (10, 10, True), (19, 1, True), (5, None, False)):
            c = {"capture": dict(cap, n=n, extra=extra)}
            self.assertEqual(G.capture_shown(c) is not None, shown, (n, extra))
        self.assertIsNone(G.capture_shown({}))
        st = json.loads(json.dumps(self.state))
        st["counts"]["capture"].update(n=1, extra=1, missed_live=0.5)
        self.assertNotIn("In a check of", G.readme_text(st))

    def test_an_interrupted_build_is_due_again(self):                        # 1-P-B2
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "paket")
        shutil.copytree(self.out, out)
        soon = NOW + 3600
        self.assertFalse(G.interrupted(G.read_state(out), out))
        self.assertFalse(G.due(now=soon, base=out, db=self.t["db"]))             # whole, built an hour ago, no new data
        # killed between the moves: a new data file beside the old state, and temp files left behind
        with open(os.path.join(out, G.GRAD), "ab") as f:
            f.write(b"x")
        self.assertTrue(G.due(now=soon, base=out, db=self.t["db"]))
        shutil.copy(os.path.join(self.out, G.GRAD), os.path.join(out, G.GRAD))
        self.assertFalse(G.due(now=soon, base=out, db=self.t["db"]))
        with open(os.path.join(out, G.STATE + ".6309.tmp"), "wb") as f:
            f.write(b"{}")
        self.assertTrue(G.due(now=soon, base=out, db=self.t["db"]))
        os.remove(os.path.join(out, G.STATE + ".6309.tmp"))
        os.remove(os.path.join(out, G.SAMPLE))
        self.assertTrue(G.due(now=soon, base=out, db=self.t["db"]))
        # the real thing: the process dies at the third move, the next night's starter runs the build again
        shutil.rmtree(out)
        shutil.copytree(self.out, out)
        real = os.replace

        def dies(a, b, n=[0]):
            n[0] += 1
            if n[0] == 3:
                raise KeyboardInterrupt        # as a kill: no handler of the build moves the rest
            return real(a, b)

        def newer(con):
            con.execute("UPDATE pools SET name = name || ' x' WHERE pool = (SELECT MIN(pool) FROM pools)")
        db2 = os.path.join(tmp, "survival.db")
        shutil.copy(self.t["db"], db2)
        shutil.copy(HK.fb_path(self.t["db"]), HK.fb_path(db2))
        con = sqlite3.connect(db2)
        newer(con)
        con.commit()
        con.close()
        with mock.patch.object(G.os, "replace", side_effect=dies), mock.patch.object(G.os, "remove", side_effect=OSError):
            with self.assertRaises(KeyboardInterrupt):
                G.build(now=NOW + 7200, base=out, db=db2, log=lambda _s: None)
        st = G.read_state(out)
        self.assertEqual(st["built_ts"], NOW)                                    # the old state beside newer files
        self.assertTrue(G.interrupted(st, out))
        self.assertTrue(G.due(now=NOW + 86400, base=out, db=db2))
        with mock.patch.dict(os.environ, {"DATA_DIR": tmp, "LONGTAIL_DB": db2, "PAKET_GRADI": "1"}), \
                mock.patch.object(heavy, "night_now", return_value=True), \
                mock.patch.object(heavy, "run", side_effect=lambda args, **kw: __import__("subprocess").CompletedProcess(
                    args, run_paket.main(["izradi"]))), \
                mock.patch.object(G.time, "time", return_value=NOW + 86400):
            self.assertEqual(run_paket.main(["gradi"]), 0)
            st = G.read_state()
            self.assertFalse(G.due())
        self.assertEqual(st["built_ts"], NOW + 86400)
        self.assertEqual(sorted(os.listdir(out)), sorted((*G.FILES, G.STATE, G.SECRET)))
        for name in G.FILES:
            with open(os.path.join(out, name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), st["files"][name]["sha256"], name)

    def test_the_id_key_is_written_whole_or_not_at_all(self):                # 1-P-B3
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        key = G._secret(tmp)
        path = os.path.join(tmp, G.SECRET)
        self.assertEqual((len(key), os.listdir(tmp), os.stat(path).st_mode & 0o777), (32, [G.SECRET], 0o600))
        self.assertEqual(G._secret(tmp), key)                                    # made once
        # a write that fails leaves no key file at all (the next build makes one), never a short one
        os.remove(path)
        with mock.patch.object(G.os, "write", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                G._secret(tmp)
        self.assertEqual(os.listdir(tmp), [])
        key = G._secret(tmp)
        # an empty or short key file: a clear message that names it, the file is left as it is, no new key
        for bad in (b"", b"short"):
            with open(path, "wb") as f:
                f.write(bad)
            with self.assertRaises(RuntimeError) as e:
                G._secret(tmp)
            self.assertIn(path, str(e.exception))
            self.assertIn("32", str(e.exception))
            with open(path, "rb") as f:
                self.assertEqual(f.read(), bad)
            self.assertEqual(os.listdir(tmp), [G.SECRET])
        # a key another process made in between is kept and used
        os.remove(path)
        real_link = os.link

        def raced(a, b):
            with open(b, "wb") as f:
                f.write(b"k" * 32)
            return real_link(a, b)
        with mock.patch.object(G.os, "link", side_effect=raced):
            self.assertEqual(G._secret(tmp), b"k" * 32)
        self.assertEqual(os.listdir(tmp), [G.SECRET])
        # the starter's child says which file, with exit 1
        with open(path, "wb") as f:
            f.write(b"")
        os.rename(path, os.path.join(tmp, "k"))
        os.makedirs(os.path.join(tmp, "paket"))
        os.rename(os.path.join(tmp, "k"), os.path.join(tmp, "paket", G.SECRET))
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"DATA_DIR": tmp, "LONGTAIL_DB": self.t["db"], "PAKET_GRADI": "1"}), \
                mock.patch.object(sys, "stderr", err):
            self.assertEqual(run_paket.main(["izradi"]), 1)
        self.assertIn("id key file", err.getvalue())
        self.assertNotIn("FileExistsError", err.getvalue())
        self.assertEqual(os.listdir(os.path.join(tmp, "paket")), [G.SECRET])


if __name__ == "__main__":
    unittest.main()
