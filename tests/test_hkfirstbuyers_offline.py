"""First buyers and the first 30 minutes for every graduation (10.12., Helius plan: readers and pages).

Offline: a synthetic survival.db (tests/test_hkanaliza_offline.make_dbs) whose early_trades holds rows of both kinds:
every trade of the first 30 minutes (snipers.complete = 1) and, for half of the pools, only the first buys of the first
10 buyers with an fb_read row (src 'helius' or 'gecko'; some next to the rows of an older incomplete trades read), plus
early30 rows with deep.snipers' two definitions for the pools without a complete trades read. The rows are written the
way longtail/firstbuyers.py writes them: a Helius row has usd NULL, a CoinGecko row its USD; firstbuyers.mark_stored
gives every complete trades read with stored rows its own fb_read row (src 'gecko'). No network, no key.

Checks: 10 rows per pool give the same first buyers, wallets, winners and factor results as every trade; fb_read 'ok'
without rows, 'empty', 'partial' and 'error' (an fb_read row decides over a complete trades read); one wallet
definition per pool (a Helius read never mixed with CoinGecko rows); sniper_conc / early_dump from early30 with n in
the "tested" sources; the inventory lines; the first-buyer file and the token check's block (file and bounded fresh
read, never a pool cut at the range's edge); the tracker's first 30 minutes with its coverage; the sellers' window
without first-buy-only pools.
"""
import contextlib
import html as H
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_hkanaliza_offline as HT  # noqa: E402
import test_lt2_offline as L2T  # noqa: E402
from longtail import check as C, hkanaliza as K, lt2, store  # noqa: E402
from ui import longtailpub as LT, ltcheck  # noqa: E402

NOW, DAY = HT.NOW, 86400
# the fb_read / early30 tables of longtail/store.py (created here as well, so the test does not depend on its schema)
CONTRACT_DDL = """
CREATE TABLE IF NOT EXISTS fb_read (pool TEXT PRIMARY KEY, src TEXT, status TEXT, n INTEGER, pages INTEGER,
  credits INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS early30 (pool TEXT PRIMARY KEY, src TEXT, status TEXT, window_s INTEGER, n_buys INTEGER,
  n_sells INTEGER, n_buyers INTEGER, top5_share REAL, sold30_share REAL, pages INTEGER, credits INTEGER,
  read_ts INTEGER);
"""


def first10(rows):
    """The first FIRST_N distinct buyers of (wallet, ts, side, tx) rows, as the analysis orders them."""
    first = {}
    for w, ts, side, tx in rows:
        if side == "buy" and (w not in first or ts < first[w][0]):
            first[w] = (ts, tx)
    return sorted(((w, t, tx) for w, (t, tx) in first.items()), key=lambda x: (x[1], x[0]))[:K.FIRST_N]


def mark_stored(con, now=NOW):
    """What longtail/firstbuyers.mark_stored does once before its first read: every pool with a complete
    trades read whose rows early_trades holds gets an fb_read row (src 'gecko', 'ok' with up to FIRST_N buyers, else
    'empty'); a complete read that found no trade gets 'empty'. A pool that already has an fb_read row is left as it
    is."""
    complete = dict(con.execute("SELECT pool, n_trades FROM snipers WHERE complete = 1"))
    seen, buyers = set(), {}
    for pool, wallet, side in con.execute("SELECT pool, wallet, side FROM early_trades ORDER BY rowid"):
        if pool in complete:
            seen.add(pool)
            if side == "buy" and wallet:
                b = buyers.setdefault(pool, set())
                if len(b) < K.FIRST_N:
                    b.add(wallet)
    rows = []
    for pool, n_trades in complete.items():
        if pool in seen:
            n = len(buyers.get(pool, ()))
            rows.append((pool, "gecko", "ok" if n else "empty", n, None, 0, now - DAY))
        elif not n_trades:
            rows.append((pool, "gecko", "empty", 0, None, 0, now - DAY))
    con.executemany("INSERT OR IGNORE INTO fb_read VALUES (?,?,?,?,?,?,?)", rows)


def no_buys(path, pools):
    """The fixture's pools whose stored first 30 minutes hold no buy (every trade a sell): the full and the 10-row
    database both, so the two give the same answers."""
    con = sqlite3.connect(path)
    con.execute("UPDATE early_trades SET side = 'sell' WHERE pool IN (%s)" % ",".join("?" * len(pools)), tuple(pools))
    con.commit()
    con.close()


def empty_pools(path):
    con = sqlite3.connect(path)
    pools = [r[0] for r in con.execute("SELECT pool FROM pools ORDER BY created_ts")]
    con.close()
    return pools[1:7:2]


def to_ten(path, now=NOW, marked=True):
    """Rewrite the fixture's survival.db the way the new reads leave it: every other pool keeps only the first buys of
    its first 10 buyers (appended at the end, as longtail/firstbuyers.py writes them: a Helius read with usd NULL, a
    CoinGecko read with its USD), with an fb_read 'ok' row; a quarter of those also keep the later rows of an older
    incomplete trades read; their snipers row becomes incomplete (or is gone, the older months) and early30 carries
    the same two shares.
    Three pools with a complete trades read hold only sells (empty_pools, no_buys). marked: firstbuyers.mark_stored has
    run (every complete read with rows has its 'gecko' row; the three without a buy are 'empty'), as after its first
    night. Returns the facts."""
    empty = empty_pools(path)
    no_buys(path, empty)
    con = sqlite3.connect(path)
    con.executescript(CONTRACT_DDL)
    pools = [r[0] for r in con.execute("SELECT pool FROM pools ORDER BY created_ts")]
    picked, kept_old, src = pools[::2], set(), {}
    add = []
    for i, p in enumerate(picked):
        rows = con.execute("SELECT wallet, ts, side, tx, usd, sol, tokens FROM early_trades WHERE pool=?",
                           (p,)).fetchall()
        top = first10([r[:4] for r in rows])
        keep = {tx for _w, _t, tx in top}
        if i % 4 == 0:   # an older incomplete read: its rows after the first buyers stay where they were
            kept_old.add(p)
            con.execute("DELETE FROM early_trades WHERE pool=? AND tx IN (%s)" % ",".join("?" * len(keep)),
                        (p, *keep))
        else:
            con.execute("DELETE FROM early_trades WHERE pool=?", (p,))
        src[p] = "helius" if i % 3 else "gecko"
        add += [(p, tx, w, ts, "buy", None if src[p] == "helius" else usd, sol, tok)
                for w, ts, side, tx, usd, sol, tok in rows if tx in keep]
        top5, sold = con.execute("SELECT top5_buy_share, sold_30m_share FROM snipers WHERE pool=?", (p,)).fetchone()
        if i % 2:
            con.execute("DELETE FROM snipers WHERE pool=?", (p,))
        else:
            con.execute("UPDATE snipers SET complete = 0 WHERE pool=?", (p,))
        con.execute("INSERT INTO fb_read VALUES (?,?,?,?,?,?,?)", (p, src[p], "ok", len(top), 1, 0, now - DAY))
        con.execute("INSERT INTO early30 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (p, "helius", "ok", 1800, 30, 10, 30, top5, sold, 2, 0, now - DAY))
    con.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)", add)
    if marked:
        mark_stored(con, now)
        for p in pools:
            if p not in src and p not in empty:
                src[p] = "gecko"
    con.commit()
    con.close()
    return {"pools": pools, "picked": picked, "kept_old": kept_old, "src": src, "empty": empty, "marked": marked}


class TenRows(unittest.TestCase):
    """The same graduations read two ways: every trade of the first 30 minutes, or the first 10 buyers only."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        full, ten = os.path.join(cls.tmp, "full"), os.path.join(cls.tmp, "ten")
        os.makedirs(full)
        cls.paths, _f = HT.make_dbs(full, n_pools=240, dex=False, tool=False, bond=False)
        no_buys(cls.paths["survival"], empty_pools(cls.paths["survival"]))
        shutil.copytree(full, ten, dirs_exist_ok=True)
        cls.tpaths = {k: (v.replace(full, ten) if isinstance(v, str) else v) for k, v in cls.paths.items()}
        cls.facts = to_ten(cls.tpaths["survival"])
        cls.d_full = K.compute(now=NOW, **cls.paths)
        cls.fb = []
        cls.d_ten = K.compute(now=NOW, fb_out=cls.fb, **cls.tpaths)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def con(self, which="ten"):
        return sqlite3.connect((self.tpaths if which == "ten" else self.paths)["survival"])

    def test_same_first_buyers(self):
        pools = set(self.facts["pools"])
        with_buys = pools - set(self.facts["empty"])
        a, b = self.con("full"), self.con("ten")
        try:
            full = K._first_buyers(a, pools)
            with mock.patch.object(K, "CHUNK", 300):   # pools split over chunks, and old rows far from the new ones
                src = K._fb_src(b, pools)
                ten = K._first_buyers(b, set(src), src)
            self.assertEqual(set(full), with_buys)
            self.assertEqual(set(ten), with_buys)
            self.assertEqual(set(src), with_buys)   # the 'empty' reads decide: no first buyers, not "none had a record"
            for p in with_buys:
                self.assertEqual(list(full[p]), list(ten[p]), p)
        finally:
            a.close()
            b.close()

    def test_same_wallets_winners_and_factors(self):
        self.assertTrue(self.d_full["wallets"])
        self.assertEqual(self.d_full["wallets"], self.d_ten["wallets"])
        self.assertEqual([w["first_buyers"] for w in self.d_full["winners"]],
                         [w["first_buyers"] for w in self.d_ten["winners"]])
        self.assertEqual(self.d_full["rules"], self.d_ten["rules"])

        def rows(d, keys=("fb_good", "fb_dead", "sniper_conc", "early_dump")):
            return [(r["key"], r["entry"]["id"], r["outcome"]["key"], r["status"], r["n"], r["rate"], r["n_without"])
                    for r in d["tested"] if r["key"] in keys]
        self.assertTrue(rows(self.d_full))
        self.assertEqual(rows(self.d_full), rows(self.d_ten))
        self.assertEqual(self.d_full["wallets_basis"], self.d_ten["wallets_basis"])
        self.assertEqual(self.d_ten["wallets_basis"]["n_graduations"], 240 - len(self.facts["empty"]))

    def test_inventory_says_where_first_buyers_come_from(self):
        inv = {r["what"]: r for r in self.d_ten["inventory"]}
        n_gecko = sum(1 for s in self.facts["src"].values() if s == "gecko")
        n_hel = sum(1 for s in self.facts["src"].values() if s == "helius")
        self.assertEqual(n_gecko + n_hel, 240 - len(self.facts["empty"]))
        self.assertEqual(inv["graduations with their first buyers (the first 10 per token)"]["rows"],
                         240 - len(self.facts["empty"]))
        # firstbuyers.mark_stored marked every complete trades read with stored rows (src 'gecko'): no pool is left on
        # the trades alone
        self.assertNotIn("first buyers from every stored trade of the first 30 minutes", inv)
        self.assertEqual(inv["first buyers from CoinGecko's trades read back to the graduation"]["rows"], n_gecko)
        self.assertEqual(inv["first buyers from Solana's transaction history, read from the bonding moment"]["rows"],
                         n_hel)
        self.assertEqual(inv["first buyers from Solana's transaction history, read from the bonding moment"]["source"],
                         "solana")
        self.assertEqual(inv["graduations whose first-buyer read found no buys"]["rows"], len(self.facts["empty"]))
        self.assertIn("stored early trades and first buys (about)", inv)
        full = {r["what"]: r for r in self.d_full["inventory"]}
        self.assertEqual(full["first buyers from every stored trade of the first 30 minutes"]["rows"],
                         240 - len(self.facts["empty"]))
        self.assertNotIn("graduations whose first-buyer read found no buys", full)
        self.assertNotIn("first buyers from Solana's transaction history, read from the bonding moment", full)
        # the pages translate every new line
        from ui import hkpages as HP
        for what in inv:
            if "first buy" in what or "early trades" in what:
                self.assertIn(what, HP.HR_EXACT, what)
        self.assertEqual(HP.HR_INV_SOURCE["solana"], "Solana")

    def test_first_buyer_file(self):
        self.assertEqual(len(self.fb), 1)
        path = K.fb_path(self.tpaths["survival"])
        self.assertEqual(os.path.dirname(path), os.path.dirname(os.path.realpath(self.tpaths["survival"])))
        K.write_fb(self.fb[0], path)
        f = sqlite3.connect(path)
        try:
            meta = dict(f.execute("SELECT key, value FROM meta"))
            self.assertEqual(meta["v"], str(K.FB_V))
            self.assertEqual(int(meta["pools"]), 240 - len(self.facts["empty"]))
            n_fb = sum(len(x) for x in self.fb[0]["first_buyers"].values())
            self.assertEqual(f.execute("SELECT COUNT(*) FROM fb").fetchone()[0], n_fb)
            done = self.fb[0]["computed"]
            # a token's outcome only once its first week is over
            fin = f.execute("SELECT MAX(fin_ts) FROM rec").fetchone()[0]
            self.assertLessEqual(fin, done)
            weeks = {p for p, fa in self.fb[0]["fates"].items() if fa[0] + K.WEEK <= done}
            self.assertEqual({r[0] for r in f.execute("SELECT DISTINCT pool FROM rec")}, weeks)
        finally:
            f.close()

    def test_stale_temp_files_removed(self):
        """review 10.12.: a write killed half way leaves its temp file (about 30 MB in production); the next write
        removes it, and never the temp file of a write running at the same moment."""
        with tempfile.TemporaryDirectory() as t:
            path = os.path.join(t, K.FB_NAME)
            old, fresh = f"{path}.11.tmp", f"{path}.12.tmp"
            for f in (old, fresh):
                with open(f, "wb") as fh:
                    fh.write(b"x")
            os.utime(old, (NOW - 2 * K.STALE_TMP_S, NOW - 2 * K.STALE_TMP_S))
            os.utime(fresh, (NOW - 10, NOW - 10))
            with mock.patch.object(K.time, "time", return_value=NOW):
                K.write_fb({"computed": NOW, "mark": 1, "first_buyers": {}, "src": {}, "fates": {}}, path)
            self.assertFalse(os.path.exists(old))
            self.assertTrue(os.path.exists(fresh))
            self.assertTrue(os.path.exists(path))


@contextlib.contextmanager
def env(db, **more):
    with mock.patch.dict(os.environ, {"LONGTAIL_DB": db, "LONGTAIL_SHOW_WALLETS": "1", **more}):
        yield


class TokenCheck(unittest.TestCase):
    """The token check's first 10 buyers: from the analysis' file, or for a pool read since, from a bounded read."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.paths, _f = HT.make_dbs(cls.tmp, n_pools=160, dex=False, tool=False, bond=False)
        cls.facts = to_ten(cls.paths["survival"])
        fb = []
        K.compute(now=NOW, fb_out=fb, **cls.paths)
        cls.payload = fb[0]
        K.write_fb(cls.payload, K.fb_path(cls.paths["survival"]))
        cls.db = cls.paths["survival"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.con = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)

    def tearDown(self):
        self.con.close()

    def res(self, pool, created):
        return {"pool": pool, "created_ts": created, "state": "graduated"}

    def prior(self, w, created, pool):
        done = self.payload["computed"]
        n = x2 = dead = 0
        for q, fb in self.payload["first_buyers"].items():
            fa = self.payload["fates"][q]
            if q == pool or fa[0] + K.WEEK > done or fa[0] + K.WEEK >= created or w not in [x for x, _t in fb]:
                continue
            n, x2, dead = n + 1, x2 + bool(fa[1]), dead + bool(fa[2])
        return {"n": n, "x2": x2, "dead": dead}

    def test_from_the_file_with_records(self):
        # the newest graduation (records of every older one), read the new way (fb_read, 10 rows only)
        pool = max((p for p in self.facts["picked"]), key=lambda p: self.payload["fates"][p][0])
        created = self.payload["fates"][pool][0]
        r = self.res(pool, created)
        with env(self.db):
            C._first10(r, self.con)
        f = r["first10"]
        self.assertEqual(f["state"], "ok")
        self.assertTrue(f["records"])
        self.assertEqual(f["src"], self.facts["src"][pool])
        want = list(self.payload["first_buyers"][pool])
        self.assertEqual([b["wallet"] for b in f["buyers"]], [w for w, _t in want])
        self.assertEqual([b["after_s"] for b in f["buyers"]], [t - created for _w, t in want])
        self.assertEqual([b["prior"] for b in f["buyers"]], [self.prior(w, created, pool) for w, _t in want])
        self.assertGreater(sum(b["prior"]["n"] for b in f["buyers"]), 0)
        # the page: explorer links, the counts as text, no label
        with env(self.db):
            html = ltcheck._first10(r, "en")
            hr = ltcheck._first10(r, "hr")
        self.assertIn(f"https://solscan.io/account/{want[0][0]}", html)
        self.assertIn("<table>", html)
        self.assertIn(C.T["hr"]["fb_h"], hr)
        self.assertEqual(html.count("<tr>"), len(want) + 1)
        self.assertNotIn("hackathon", (html + hr).lower())   # 22.12.: no link to the removed rules page
        for word in ("scam", "rug", "bot", "sniper"):
            self.assertNotIn(word, html.lower().replace("solscan", ""))
        lines = C.first10_lines(r, "en")
        self.assertEqual(lines["th"], C.T["en"]["fb_th"].split("|"))
        self.assertEqual(set(lines), set(C.first10_lines(r, "hr")))

    def test_older_than_30_days(self):
        pool = min(self.payload["first_buyers"], key=lambda p: self.payload["fates"][p][0])
        created = self.payload["fates"][pool][0]
        self.assertLess(created, NOW - 30 * DAY)
        r = self.res(pool, created)
        with env(self.db):
            C._first10(r, self.con)
        self.assertEqual(r["first10"]["state"], "ok")
        want = list(self.payload["first_buyers"][pool])
        self.assertEqual([b["wallet"] for b in r["first10"]["buyers"]], [w for w, _t in want])
        self.assertEqual([b["prior"] for b in r["first10"]["buyers"]], [self.prior(w, created, pool) for w, _t in want])
        # a newer graduation of the same buyers: a record counts only tokens whose first week ended before it
        later = max(self.payload["first_buyers"], key=lambda p: self.payload["fates"][p][0])
        r2 = self.res(later, self.payload["fates"][later][0])
        with env(self.db):
            C._first10(r2, self.con)
        self.assertEqual([b["prior"] for b in r2["first10"]["buyers"]],
                         [self.prior(w, r2["created_ts"], later) for w, _t in self.payload["first_buyers"][later]])

    def test_hidden_and_switched_off(self):
        pool = self.facts["picked"][3]
        created = self.payload["fates"][pool][0]
        w0 = self.payload["first_buyers"][pool][0][0]
        r = self.res(pool, created)
        with env(self.db), mock.patch.object(lt2, "not_shown", return_value={w0}):
            C._first10(r, self.con)
            html = ltcheck._first10(r, "en")
        self.assertIsNone(r["first10"]["buyers"][0]["wallet"])
        self.assertNotIn(w0, html)
        self.assertIn(H.escape(C.T["en"]["fb_hidden"]), html)
        r = self.res(pool, created)
        with env(self.db, LONGTAIL_SHOW_WALLETS="0"):
            C._first10(r, self.con)
        self.assertTrue(all(b["wallet"] is None for b in r["first10"]["buyers"]))

    def test_empty_none_and_no_file(self):
        pool = self.facts["empty"][0]
        # a complete trades read without a buy, marked 'empty' by firstbuyers.mark_stored: says so, never a list
        self.assertNotIn(pool, self.payload["first_buyers"])
        r = self.res(pool, self.con.execute("SELECT created_ts FROM pools WHERE pool=?", (pool,)).fetchone()[0])
        with env(self.db):
            C._first10(r, self.con)
        self.assertEqual(r["first10"]["state"], "empty")
        self.assertEqual(r["first10"]["buyers"], [])
        r = self.res("Unknown1111111111111111111111111111111111", NOW - DAY)
        with env(self.db):
            C._first10(r, self.con)
            self.assertEqual(ltcheck._first10(r, "en"), "")
        self.assertEqual(r["first10"]["state"], "none")
        # no file (an older deploy, or the job has not run): no records, never a crash
        with tempfile.TemporaryDirectory() as t:
            other = os.path.join(t, "survival.db")
            shutil.copy(self.db, other)
            c = sqlite3.connect(f"file:{other}?mode=ro", uri=True)
            try:
                pool = self.facts["picked"][1]
                r = self.res(pool, self.payload["fates"][pool][0])
                with env(other):
                    C._first10(r, c)
                self.assertIsNone(C._fb_file(other))
                # without the file only the newest FRESH_ROWS rows are looked at: in this small fixture that is all
                self.assertEqual(r["first10"]["state"], "ok")
                self.assertFalse(r["first10"]["records"])
                self.assertTrue(all(b["prior"] is None for b in r["first10"]["buyers"]))
                self.assertEqual(C.first10_lines(r, "en")["sum"], C.T["en"]["fb_norec"])
            finally:
                c.close()

    def test_a_pool_read_since_the_file(self):
        """A graduation whose first buyers were read after the analysis ran: found in the rows after the file's mark,
        with each buyer's record from the file. Also an 'empty' read, and a read only 'partial' (never shown)."""
        with tempfile.TemporaryDirectory() as t:
            other = os.path.join(t, "survival.db")
            shutil.copy(self.db, other)
            shutil.copy(K.fb_path(self.db), K.fb_path(other))
            known = [w for w, _t in self.payload["first_buyers"][self.facts["picked"][0]]][:4]
            created = NOW - 2 * 3600
            c = sqlite3.connect(other)
            ws = known + [f"NewWallet{i:02d}" + "1" * 33 for i in range(8)]
            c.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                          [("FreshPool", f"ftx{i}", w, created + 3 + i * 7 - (i == 5) * 10, "buy", None, 0.5, 1e6)
                           for i, w in enumerate(ws)])
            c.execute("INSERT INTO fb_read VALUES ('FreshPool', 'helius', 'ok', 12, 1, 0, ?)", (NOW,))
            c.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                          [("HalfPool", f"htx{i}", w, created + i, "buy", None, 0.5, 1e6) for i, w in enumerate(ws)])
            c.execute("INSERT INTO fb_read VALUES ('HalfPool', 'helius', 'partial', 12, 1, 0, ?)", (NOW,))
            c.execute("INSERT INTO fb_read VALUES ('NoBuys', 'helius', 'empty', 0, 1, 0, ?)", (NOW,))
            # review 10.12.: a complete CoinGecko read 8.12.-10.12. stored no rows (raw trades paused), so Helius read
            # it; that read stopped at its page cap ('partial', 4 buyers) or failed ('error')
            c.executemany("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)",
                          [("CutPool", 900, 300, 100, 0.5, 0.2, 1), ("ErrPool", 900, 300, 100, 0.5, 0.2, 1)])
            c.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                          [("CutPool", f"ctx{i}", w, created + i, "buy", None, 0.5, 1e6) for i, w in enumerate(ws[:4])])
            c.execute("INSERT INTO fb_read VALUES ('CutPool', 'helius', 'partial', 4, 2, 20, ?)", (NOW,))
            c.execute("INSERT INTO fb_read VALUES ('ErrPool', 'helius', 'error', 0, 0, 0, ?)", (NOW,))
            # a Helius read 'ok' next to the rows of an older incomplete CoinGecko read (usd set, the signer as wallet)
            c.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                          [("MixPool", f"gtx{i}", f"Signer{i:02d}" + "2" * 36, created + 1 + i, "buy", 25.0, 0.5, 1e6)
                           for i in range(6)])
            c.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                          [("MixPool", f"mtx{i}", w, created + 2 + i * 3, "buy", None, 0.5, 1e6)
                           for i, w in enumerate(ws[:10])])
            c.execute("INSERT INTO fb_read VALUES ('MixPool', 'helius', 'ok', 10, 1, 10, ?)", (NOW,))
            c.commit()
            plan = " ".join(r[-1] for r in c.execute(
                "EXPLAIN QUERY PLAN SELECT wallet, ts FROM early_trades WHERE rowid > ? AND rowid <= ? AND pool = ? "
                "AND side = 'buy'", (1, 2, "x")))
            c.close()
            self.assertIn("INTEGER PRIMARY KEY", plan)
            self.assertNotIn("SCAN", plan)
            c = sqlite3.connect(f"file:{other}?mode=ro", uri=True)
            try:
                with env(other):
                    r = self.res("FreshPool", created)
                    C._first10(r, c)
                    f = r["first10"]
                    self.assertEqual(f["state"], "ok")
                    self.assertEqual(len(f["buyers"]), K.FIRST_N)
                    order = sorted(((created + 3 + i * 7 - (i == 5) * 10, w) for i, w in enumerate(ws)))[:K.FIRST_N]
                    self.assertEqual([b["after_s"] for b in f["buyers"]], [ts - created for ts, _w in order])
                    self.assertTrue(f["records"])
                    self.assertGreater(sum(b["prior"]["n"] for b in f["buyers"]), 0)
                    r = self.res("HalfPool", created)
                    C._first10(r, c)
                    self.assertEqual(r["first10"]["state"], "none")
                    for p in ("CutPool", "ErrPool"):   # the fb_read row decides, not the complete trades read
                        r = self.res(p, created)
                        C._first10(r, c)
                        self.assertEqual((r["first10"]["state"], r["first10"]["src"], r["first10"]["buyers"]),
                                         ("none", None, []), p)
                        self.assertEqual(ltcheck._first10(r, "en"), "")
                    r = self.res("MixPool", created)   # the Helius read only, never the CoinGecko signers
                    C._first10(r, c)
                    self.assertEqual([b["after_s"] for b in r["first10"]["buyers"]], [2 + 3 * i for i in range(10)])
                    self.assertEqual([b["wallet"] for b in r["first10"]["buyers"]][:4], ws[:4])
                    r = self.res("NoBuys", created)
                    C._first10(r, c)
                    self.assertEqual(r["first10"]["state"], "empty")
                    self.assertIn(C.T["en"]["fb_empty"], H.unescape(ltcheck._first10(r, "en")))
                    # rows older than the newest FRESH_ROWS are never read for a pool missing from the file, and a
                    # pool cut at the range's lower edge is not shown (its first buyers may lie below it)
                    tail = 6 + 10 + 4 + len(ws)          # MixPool, CutPool and HalfPool rows after FreshPool's
                    with mock.patch.object(C, "FRESH_ROWS", tail + 3):   # the last 3 rows of FreshPool
                        r = self.res("FreshPool", created)
                        C._first10(r, c)
                    self.assertEqual((r["first10"]["state"], r["first10"]["buyers"]), ("none", []))
                    with mock.patch.object(C, "FRESH_ROWS", tail + len(ws) + 1):   # all of FreshPool and one row more
                        r = self.res("FreshPool", created)
                        C._first10(r, c)
                    self.assertEqual(len(r["first10"]["buyers"]), K.FIRST_N)
            finally:
                c.close()


class States(unittest.TestCase):
    """fb_read states and the first-30-minute sources on hand-made rows."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.con = store.connect(os.path.join(self.dir, "survival.db"))
        self.con.executescript(CONTRACT_DDL)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_fb_read_states(self):
        c = self.con
        c.executemany("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)",
                      [("PA", 10, 5, 100, 0.5, 0.2, 1), ("PG", 10, 5, 100, 0.5, 0.2, 1), ("PH", 10, 5, 100, 0.5, 0.2, 0),
                       ("PI", 900, 300, 100, 0.5, 0.2, 1), ("PJ", 900, 300, 100, 0.5, 0.2, 1),
                       ("PK", 10, 5, 100, 0.5, 0.2, 1)])
        c.executemany("INSERT INTO fb_read VALUES (?,?,?,?,?,?,?)",
                      [("PB", "helius", "ok", 2, 1, 0, 1), ("PC", "helius", "ok", 0, 1, 0, 1),
                       ("PD", "helius", "empty", 0, 1, 0, 1), ("PE", "helius", "partial", 2, 1, 0, 1),
                       ("PF", "gecko", "error", 0, 1, 0, 1), ("PG", "gecko", "ok", 2, 1, 0, 1),
                       # review 10.12.: a complete trades read (8.12.-10.12., no rows) that Helius read only in part,
                       # or with an error; and one marked 'empty' (firstbuyers.mark_stored)
                       ("PI", "helius", "partial", 3, 2, 20, 1), ("PJ", "helius", "error", 0, 0, 0, 1),
                       ("PK", "gecko", "empty", 0, None, 0, 1)])
        rows = []
        for p in ("PA", "PB", "PE", "PH", "PI", "PK"):
            rows += [(p, f"{p}t{i}", f"{p}w{i}", 100 + i, "buy", None if p in ("PB", "PE", "PI") else 5.0, 0.1, 1.0)
                     for i in range(3)]
        rows += [("PG", f"PGt{i}", f"PGw{i}", 100 + i, "buy", 5.0, 0.1, 1.0) for i in range(3)]
        # PG: a Helius read stopped at its page cap, then a complete CoinGecko read (gecko 'ok' replaced 'partial'): the
        # Helius rows (usd NULL, the token account's owner) are not mixed with the CoinGecko ones (the signer)
        rows += [("PG", f"PGh{i}", f"PGo{i}", 99 + i, "buy", None, 0.1, 1.0) for i in range(2)]
        # PB: next to its Helius rows, the rows of an older incomplete CoinGecko read (usd set)
        rows += [("PB", f"PBg{i}", f"PBs{i}", 90 + i, "buy", 5.0, 0.1, 1.0) for i in range(2)]
        c.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)", rows)
        c.commit()
        every = {"PA", "PB", "PC", "PD", "PE", "PF", "PG", "PH", "PI", "PJ", "PK"}
        src = K._fb_src(c, every)
        self.assertEqual(src, {"PA": "trades", "PB": "helius", "PC": "helius", "PG": "gecko"})
        self.assertEqual(K._fb_pools(c, every - {"PB"}), {"PA", "PC", "PG"})
        fb = K._first_buyers(c, set(src), src)
        # 'ok' without rows: no first buyers known (never an empty list that would count as "none had a record")
        self.assertEqual(set(fb), {"PA", "PB", "PG"})
        self.assertEqual([w for w, _t in fb["PB"]], ["PBw0", "PBw1", "PBw2"])
        self.assertEqual([w for w, _t in fb["PG"]], ["PGw0", "PGw1", "PGw2"])
        self.assertEqual(K._fb_read_counts(c, every), {"ok": 3, "empty": 2, "partial": 2, "error": 2})
        # the token check the same way (no first-buyer file: the bounded read of the newest rows)
        with env(os.path.join(self.dir, "survival.db")):
            for p, state, srcp, n in (("PA", "ok", "trades", 3), ("PB", "ok", "helius", 3), ("PG", "ok", "gecko", 3),
                                      ("PI", "none", None, 0), ("PJ", "none", None, 0), ("PK", "empty", None, 0),
                                      ("PE", "none", None, 0)):
                r = {"pool": p, "created_ts": 90, "state": "graduated"}
                C._first10(r, c)
                f = r["first10"]
                self.assertEqual((f["state"], f["src"], len(f["buyers"])), (state, srcp, n), p)
            r = {"pool": "PB", "created_ts": 90, "state": "graduated"}
            C._first10(r, c)   # the Helius rows only (100-102 s), not the older CoinGecko read's (90-91 s)
            self.assertEqual([b["after_s"] for b in r["first10"]["buyers"]], [10, 11, 12])

    def test_sniper_sources(self):
        c = self.con
        c.executemany("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)",
                      [("PA", 50, 20, 900, 0.3, 0.1, 1), ("PB", 20, 9, 300, 0.4, 0.2, 0),
                       ("PE", 8, 4, 50, 0.9, 0.9, 0), ("PF", 0, 0, 0, None, None, 0)])
        c.executemany("INSERT INTO early30 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      [("PA", "helius", "ok", 1800, 40, 10, 20, 0.8, 0.8, 2, 0, 1),
                       ("PB", "helius", "ok", 1800, 30, 9, 12, 0.6, 0.5, 2, 0, 1),
                       ("PC", "helius", "ok", 1800, 5, 0, 5, 0.7, 0.0, 1, 0, 1),
                       ("PD", "helius", "partial", 1800, 5, 0, 5, 0.9, 0.9, 1, 0, 1),
                       ("PX", "helius", "ok", 1800, 0, 0, 0, None, None, 1, 0, 1)])
        c.commit()
        sn = K._sniper_rows(c)
        self.assertEqual(sn["PA"], (0.3, 0.1, 1, "trades"))       # a complete trades read first
        self.assertEqual(sn["PB"], (0.6, 0.5, 1, "early30"))      # an incomplete one gives way to early30
        self.assertEqual(sn["PC"], (0.7, 0.0, 1, "early30"))      # no snipers row (older months)
        self.assertNotIn("PD", sn)                                # a partial read is not the first 30 minutes
        self.assertEqual(sn["PE"][2], 0)                          # an incomplete read alone: never a condition
        fates = {p: {"created_ts": 1_790_000_000 + i * DAY} for i, p in enumerate(("PA", "PB", "PC", "PD", "PE"))}
        src = K._tested_sources({"snipers": sn}, fates, {})
        self.assertEqual(src["sniper_conc"]["n"], 3)
        self.assertEqual(src["early_dump"]["n"], 3)
        # review 10.12.: a read with no trades (shares None) is not a graduation where the share is known
        sn2 = dict(sn, PX=(None, None, 1, "early30"), PY=(0.4, None, 1, "trades"))
        fates2 = dict(fates, PX={"created_ts": fates["PA"]["created_ts"] - DAY},
                      PY={"created_ts": fates["PC"]["created_ts"] + DAY})
        src2 = K._tested_sources({"snipers": sn2}, fates2, {})
        self.assertEqual((src2["sniper_conc"]["n"], src2["early_dump"]["n"]), (4, 3))
        self.assertEqual(src2["sniper_conc"]["from_ts"], fates["PA"]["created_ts"])
        self.assertEqual(src2["sniper_conc"]["to_ts"], fates2["PY"]["created_ts"])
        self.assertEqual(src2["early_dump"]["to_ts"], fates["PC"]["created_ts"])
        self.assertEqual((src["sniper_conc"]["from_ts"], src["sniper_conc"]["to_ts"]),
                         (fates["PA"]["created_ts"], fates["PC"]["created_ts"]))
        self.assertIn("known only for 3 graduations from", K._source_note(src["sniper_conc"]))
        from ui import hkpages as HP
        self.assertIn("Sniper summaries are known only for 3 graduations from", HP._src_note("en", src["sniper_conc"]))
        self.assertIn("Podaci o snajperima poznati su samo za 3 bondanja od", HP._src_note("hr", src["sniper_conc"]))
        old = dict(src["sniper_conc"])
        del old["n"]                                              # an older cache: the sentence as before
        self.assertIn("Sniper summaries are known only for graduations from", HP._src_note("en", old))
        # the labels say what is measured (30 minutes for the concentration), in both languages
        lab = dict(K.FACTORS)
        self.assertIn("first 30 minutes", lab["sniper_conc"])
        self.assertIn(lab["sniper_conc"], HP.HR_FACTOR)
        self.assertIn(lab["early_dump"], HP.HR_FACTOR)
        # the tracker: the same order, two small tables only
        f30 = LT.first30_rows(c)
        self.assertEqual(set(f30), {"PA", "PB", "PC", "PE"})
        self.assertEqual(f30["PB"]["top5_buy_share"], 0.6)
        self.assertEqual(f30["PB"]["src"], "early30")
        self.assertEqual(f30["PE"]["src"], "trades")
        self.assertEqual([LT.top5_of(c, p) for p in ("PA", "PB", "PC", "PD", "PE", "PF", "PX")],
                         [0.3, 0.6, 0.7, None, 0.9, None, None])


class Tracker(unittest.TestCase):
    """The tracker's first 30 minutes covers the early30 graduations and says how many and over how many months."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.paths, _f = HT.make_dbs(cls.tmp, n_pools=200, calls=False, wallets=False, mentions=False, dex=False,
                                    tool=False, bond=False)
        no_buys(cls.paths["survival"], empty_pools(cls.paths["survival"]))
        cls.full = sqlite3.connect(f"file:{cls.paths['survival']}?mode=ro", uri=True)
        cls.d_full = LT.compute(cls.full, now=NOW)
        cls.full.close()
        cls.facts = to_ten(cls.paths["survival"])
        cls.con = sqlite3.connect(f"file:{cls.paths['survival']}?mode=ro", uri=True)
        cls.d = LT.compute(cls.con, now=NOW)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_cover(self):
        cov = self.d["first30_cover"]
        self.assertEqual(cov["n"], 200)
        self.assertEqual(cov["n_chain"], len(self.facts["picked"]))
        self.assertGreaterEqual(cov["months"], 4)
        self.assertEqual(self.d["first30_all_kind"], "section")
        self.assertEqual(self.d["n_snipers"], self.d_full["n_snipers"])
        self.assertEqual(self.d["first30"], self.d_full["first30"])      # the same shares, read the other way
        self.assertNotIn("first30_all_kind", self.d_full)
        self.assertEqual(self.d_full["first30_cover"]["n_chain"], 0)

    def test_texts(self):
        en = H.unescape(LT._first30_body(self.d, "en"))
        hr = H.unescape(LT._first30_body(self.d, "hr"))
        m = self.d["first30_cover"]["months"]
        self.assertIn(f"This section covers 200 graduations in {m} months", en)
        self.assertIn("read from Solana's transaction history", en)
        self.assertNotIn("older ones", en)          # review 10.12.: the sample covers the newest weeks too
        self.assertIn(LT.T["en"]["f30_all_sec"], en)
        self.assertIn("Ovaj odjeljak obuhvaća 200 bondanja", hr)
        # review 10.12.: only the formula is shared; the wallet each source counts differs on bundled buys
        self.assertIn("The same formula for both; the Solana read counts the wallet that received the tokens", en)
        self.assertIn("Formula je ista za oba izvora; čitanje sa Solane broji novčanik koji je primio tokene", hr)
        for txt in (en, hr):
            self.assertNotIn("same two measures", txt)
            self.assertNotIn("Obje mjere su iste", txt)
        en = H.unescape(LT._first30_body(self.d_full, "en"))
        self.assertIn("(200 graduations in", en)
        self.assertIn(LT.T["en"]["f30_all"], en)
        old = dict(self.d_full)
        old.pop("first30_cover")                                         # a copy computed before 10.12.
        self.assertIn("This section covers only graduations from", LT._first30_body(old, "en"))
        self.assertNotIn("{n}", LT._first30_body(old, "en"))


class News(unittest.TestCase):
    def test_the_entry_names_the_croatian_page(self):
        """Review 10.12.: the Croatian news entry (the morning report and the X post read it) names the hackathon page
        as the Croatian page and bar call it."""
        import json
        from ui import hkpages
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "share", "novosti.json"), encoding="utf-8") as f:
            entry = next(e for e in json.load(f) if e["naslov"] == "Prvi kupci na provjeri tokena")
        self.assertEqual(hkpages.T["hr"]["wal_h1"], "Novčanici")
        self.assertIn("Stranica Novčanici na hackathonu", entry["tekst"])
        self.assertNotIn("Wallets", entry["tekst"])


class SellersCover(L2T.Db):
    """lt2's sellers window counts a pool's stored first 30 minutes, not the first buys of a first-buyer read."""
    lt2_tables = True

    def test_first_buy_only_pools_left_out(self):
        self.con.executescript(CONTRACT_DDL)
        base = L2T.NOW2 - 20 * 86400
        for i in range(5):
            self.pool(f"S{i}", base + i * 86400)
            self.candles(f"S{i}", base + i * 86400, range(0, 30))
        rows = [("S0", "a", "buy"), ("S1", "b", "buy"), ("S2", "c", "buy"), ("S2", "d", "sell"), ("S3", "e", "buy")]
        self.con.executemany("INSERT INTO early_trades (pool, tx, wallet, ts, side, usd, sol) VALUES (?,?,?,?,?,?,?)",
                             [(p, tx, "W" * 44, base + 60, side, 10.0, 0.1) for p, tx, side in rows])
        self.con.executemany("INSERT INTO fb_read VALUES (?,?,?,?,?,?,?)",
                             [("S1", "helius", "ok", 1, 1, 0, 1), ("S2", "gecko", "ok", 1, 1, 0, 1)])
        self.con.commit()
        _block, cover = lt2._sellers(self.con, lt2.fates(self.con), False, {}, set())
        self.assertEqual(cover["pools"], 3)                       # S0 (trades), S2 (has a sell), S3; not S1
        self.assertEqual((cover["first_ts"], cover["last_ts"]), (base, base + 3 * 86400))


if __name__ == "__main__":
    unittest.main()
