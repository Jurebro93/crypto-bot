"""Bubblemaps KOL-ovi (research/bubblemaps.py, 16.12.2026, vlasnik: "dodaj ove influencere na listu i vidi njihove
zadnje pozive ... koje korelacije naći da ih je platio jedan izvor"): the list in kol/shillers.json, the one-off X read
(stubbed, under its own cap), the joint calls against random sets, the campaigns, creators, pre-call buyers, groups,
own wallets, outcomes, the log lines and the job's gates.

    python3 -m unittest tests.test_bubblemaps_offline
"""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kol import shillers, store as kstore  # noqa: E402
from research import bubblemaps as B  # noqa: E402
from wallets import store as wstore  # noqa: E402

NOW = int(time.time()) // 60 * 60
H = 3600
T1 = "9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump"
T2 = "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr"
T3 = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
LST = {"aaa": ("AAA", 100000), "bbb": ("Bbb", 50000), "ccc": ("ccc", 10000), "ddd": ("ddd", 5000)}


def call(con, handle, token, ts, r24=0.1, mx=0.5, rug=0, pre=0.0, sym=None, tid=None):
    con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind, symbol, mcap0, r24h, max24, rug, pre2h, "
                "measured_ts) VALUES (?,?,?,?,'call',?,50000,?,?,?,?,?)",
                (tid or f"{handle}-{token}-{ts}", token, handle, ts, sym, r24, mx, rug, pre, ts + 90000))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.kp, self.ep, self.wp, self.lp = (os.path.join(d, n) for n in ("kol.db", "early.db", "wallets.db",
                                                                         "survival.db"))
        env = mock.patch.dict(os.environ, {"DATA_DIR": d})
        env.start()
        self.addCleanup(env.stop)
        con = kstore.connect(self.kp)
        for h in ("AAA", "Bbb", "ccc", "ddd"):
            con.execute("INSERT INTO kols (handle, followers, score) VALUES (?, 1000, 0.5)", (h,))
        # the campaign: three listed accounts on T1 within two hours, AAA first
        call(con, "AAA", T1, NOW - 10 * H, sym="CAMP", r24=-0.6, mx=0.2, rug=1)
        call(con, "Bbb", T1, NOW - 9 * H)
        call(con, "ccc", T1, NOW - 8 * H)
        call(con, "AAA", T2, NOW - 5 * H, sym="TWO")
        call(con, "Bbb", T2, NOW - 30 * H)   # more than 24 h apart: not joint
        call(con, "ddd", T3, NOW - 2 * H, sym="LONE")
        # other accounts: each calls its own tokens, nobody together
        for i in range(30):
            con.execute("INSERT INTO kols (handle, followers) VALUES (?, 10)", (f"x{i}",))
            for j in range(2):
                call(con, f"x{i}", f"OTHER{i}_{j}", NOW - (i + j) * H, r24=0.3, mx=1.2)
        con.execute("INSERT INTO kol_ids (wallet, twitter) VALUES ('WALLETAAA1234567890', '@AAA')")
        con.commit()
        con.close()
        ec = sqlite3.connect(self.ep)
        ec.executescript("""
            CREATE TABLE precall_links (wallet TEXT, handle TEXT, n INTEGER, expected REAL, lift REAL, med_min REAL);
            CREATE TABLE precall_buys (token TEXT, wallet TEXT, buy_ts INTEGER, sol_in REAL, sold_ts INTEGER,
                sol_out REAL, payer TEXT, src TEXT);
            CREATE TABLE precall_launch (mint TEXT, launch_ts INTEGER, symbol TEXT, creator TEXT);
            CREATE TABLE precall_tokens (token TEXT, dev TEXT);
            CREATE TABLE group_member (member TEXT, kind TEXT, gid TEXT);
            CREATE TABLE group_list (id TEXT, kind TEXT, members TEXT, size INTEGER, grade TEXT);
            CREATE TABLE preshill_networks (id TEXT, members TEXT, size INTEGER, grade TEXT, shill INTEGER);""")
        ec.executemany("INSERT INTO precall_links VALUES (?,?,?,1,8,3)",
                       [("PAYER111111111111111", "AAA", 4), ("PAYER111111111111111", "ddd", 2),
                        ("SOLO2222222222222222", "Bbb", 5)])
        # PRE1 bought T1 before the first listed call and T3 before ddd's call: two accounts
        ec.executemany("INSERT INTO precall_buys VALUES (?,?,?,?,?,?,NULL,NULL)",
                       [(T1, "PRE1111111111111111", NOW - 11 * H, 2.0, NOW - 8 * H, 5.0),
                        (T3, "PRE1111111111111111", NOW - 3 * H, 1.0, None, 0.0),
                        (T1, "LATE111111111111111", NOW - 9 * H, 1.0, None, 0.0)])
        ec.execute("INSERT INTO precall_launch VALUES (?, 0, 'CAMP', 'CREATOR11111111111')", (T1,))
        ec.execute("INSERT INTO precall_tokens VALUES (?, 'CREATOR11111111111')", (T3,))
        ec.executemany("INSERT INTO group_member VALUES (?, 'caller', 'g1')", [("aaa",), ("BBB",), ("x1",)])
        ec.execute("INSERT INTO group_list VALUES ('g1', 'caller', '[]', 3, 'bad')")
        ec.execute("INSERT INTO preshill_networks VALUES ('n1', ?, 25, 'bad', 1)", (json.dumps(["ccc", "zzz"]),))
        ec.commit()
        ec.close()
        wc = wstore.connect(self.wp)
        wc.execute("INSERT INTO wallet_trades VALUES ('WALLETAAA1234567890', 's1', ?, ?, 100, 1, 'buy')",
                   (NOW - 11 * H, T1))
        wc.commit()
        wc.close()
        lc = sqlite3.connect(self.lp)
        lc.execute("CREATE TABLE creators (token TEXT, src TEXT, creator TEXT, pda INTEGER, read_ts INTEGER)")
        lc.execute("INSERT INTO creators VALUES (?, 'x', 'CREATOR11111111111', 0, 0)", (T2,))
        lc.commit()
        lc.close()
        self.paths = {"kol_db": self.kp, "early_db": self.ep, "wallet_db": self.wp, "hype_db": None,
                      "longtail_db": self.lp}


class ListTest(unittest.TestCase):
    def test_sheet_in_shillers(self):
        lst = B.listed()
        self.assertEqual(len(lst), 59)
        self.assertEqual(lst["trading_axe"], ("trading_axe", 275000))
        self.assertEqual(lst["cookerflips"][0], "cookerFlips")
        # the table's total: the 59 named accounts plus the unidentified one
        self.assertEqual(sum(u for _h, u in lst.values()) + B.UNIDENTIFIED_USD, 4139947)
        for h in ("trading_axe", "anglio", "qtdegen"):
            self.assertTrue(shillers.is_shill(h))
            self.assertIn("Bubblemaps", shillers.info(h)["note"])

    def test_events_window(self):
        maps = {"a": {"t": 0}, "b": {"t": 3600}, "c": {"t": 100000}, "d": {"u": 5}}
        ev = B.events(maps, window=24 * 3600, min_n=2)
        self.assertEqual(ev["t"][0], 2)
        self.assertNotIn("u", ev)
        self.assertEqual(B.events(maps, window=200000, min_n=3)["t"][0], 3)

    def test_tickers(self):
        self.assertEqual(B.tickers("aping $WIF and $bonk, not $SOL or $5 or 100$"), {"WIF", "BONK"})


class AnalyzeTest(Base):
    def test_analyze(self):
        res = B.analyze(now=NOW, paths=self.paths, n_control=20, lst=LST)
        self.assertNotIn("error", res)
        acc = {a["racun"]: a for a in res["racuni"]}
        self.assertEqual(acc["AAA"]["poziva"], 2)
        self.assertEqual(acc["AAA"]["zadnji_pozivi"][0]["simbol"], "TWO")
        self.assertEqual(res["s_pozivima"], 4)
        z = res["zajedno"]
        self.assertEqual(z["zajedno"][3], 1)
        self.assertEqual(z["zajedno"][2], 1)   # T2 was 25 h apart
        self.assertEqual(z["kontrola_setova"], 20)
        self.assertEqual(z["kontrola"]["3"]["prosjek"], 0)
        camp = res["kampanje"]
        self.assertEqual(len(camp), 1)
        c = camp[0]
        self.assertEqual((c["token"], c["simbol"], c["racuna"], c["prvi"], c["raspon_min"]), (T1, "CAMP", 3, "AAA", 120))
        self.assertEqual(c["launchpad"], "pump.fun")
        self.assertEqual(c["rug"], 1)
        self.assertTrue(c["kreator"].startswith("CREATO"))
        self.assertEqual(res["prvi_u_kampanjama"], [["AAA", 1]] if isinstance(res["prvi_u_kampanjama"][0], list)
                         else [("AAA", 1)])
        # one creator behind T1 (AAA, Bbb, ccc), T2 (AAA, Bbb) and T3 (ddd)
        cr = res["kreatori"][0]
        self.assertEqual((cr["tokena"], cr["racuna"]), (3, 4))
        pr = res["prije_poziva"]
        self.assertEqual([v["novcanik"] for v in pr["kupci_prije"]], ["PRE1111111111111111"])
        self.assertEqual(pr["kupci_prije"][0]["racuna"], 2)
        self.assertEqual([v["novcanik"] for v in pr["veze"]], ["PAYER111111111111111"])
        g = res["grupe"]
        self.assertEqual(g["grupe"][0]["nasih"], 2)
        self.assertEqual(g["grupe"][0]["ocjena"], "bad")
        self.assertEqual(g["mreze"][0]["racuni"], ["ccc"])
        w = res["novcanici"]
        self.assertEqual(w[0]["racun"], "aaa")
        self.assertEqual(w[0]["kupio_prije_poziva"], 1)
        out = res["ishod"]
        self.assertEqual(out["oni"]["poziva"], 6)
        self.assertEqual(out["ostali"]["poziva"], 60)
        self.assertEqual(out["ostali"]["udio_2x"], 1.0)
        self.assertLess(out["oni"]["r24h_med"], out["ostali"]["r24h_med"])

    def test_lines(self):
        res = B.analyze(now=NOW, paths=self.paths, n_control=5, lst=LST)
        ls = B.lines(res)
        self.assertTrue(all(x.startswith(B.PREFIX) and len(x) <= B.LINE_MAX + len(B.PREFIX) for x in ls))
        text = "\n".join(ls)
        self.assertIn("lista kampanje", text)
        self.assertIn("zajednički pozivi", text)
        self.assertIn("ishod prvih poziva", text)

    def test_missing_db(self):
        res = B.analyze(now=NOW, paths={"kol_db": os.path.join(self.tmp.name, "none.db")}, lst=LST)
        self.assertIn("error", res)
        self.assertEqual(B.lines(res), [B.PREFIX + "greška " + res["error"]])


class FetchTest(Base):
    def stub(self, cost):
        seen = []

        def search(con, query, since, budget, max_pages=5, now=None, cat=None, job=None):
            seen.append((query, since, cat, job, max_pages))
            con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = CAST(value AS REAL) + ?",
                        (f"twapi:{time.strftime('%Y-%m-%d', time.gmtime(now))}", str(cost), cost))
            h = query.split(":", 1)[1]
            ts = time.strftime("%a %b %d %H:%M:%S +0000 %Y", time.gmtime(now - 3600))
            return [{"id": f"{h}1", "createdAt": ts, "author": {"userName": h}, "text": f"ape $CAMP {T1}"},
                    {"id": f"{h}2", "createdAt": ts, "author": {"userName": h}, "text": "gm $camp $WIF"}]
        return search, seen

    def test_fetch_saves_calls_and_tickers(self):
        search, seen = self.stub(0.003)
        con = kstore.connect(self.kp)
        log = []
        done = B.fetch(con, now=NOW, search=search, log=log.append, handles=["AAA", "newguy"])
        self.assertTrue(done)
        self.assertEqual([s[0] for s in seen], ["from:AAA", "from:newguy"])
        self.assertEqual(seen[0][1], NOW - B.FETCH_DAYS * 86400)
        self.assertEqual(seen[0][2:], ("otkrivanje", "bubblemaps", B.PAGES))
        n = con.execute("SELECT COUNT(*) FROM calls WHERE source = 'bubblemaps'").fetchone()[0]
        self.assertEqual(n, 2)
        with open(B.posts_path()) as f:
            posts = json.load(f)
        self.assertEqual(posts["newguy"]["tickers"]["CAMP"][0], 2)
        self.assertEqual(posts["newguy"]["with_ca"], 1)
        st = json.loads(con.execute("SELECT value FROM kv WHERE key = 'bubblemaps_fetch'").fetchone()[0])
        self.assertEqual(st["usd"], 0.006)
        # done once: a second run asks nothing
        self.assertTrue(B.fetch(con, now=NOW, search=search, log=log.append, handles=["AAA", "newguy"]))
        self.assertEqual(len(seen), 2)
        # the tickers reach the analysis (3+ accounts needed for the list: two here)
        res = B.analyze(now=NOW, paths=self.paths, n_control=0, lst=LST)
        self.assertEqual(res["objave"]["racuna"], 2)
        self.assertEqual(res["tickeri"], [])
        con.close()

    def test_fetch_cap(self):
        search, seen = self.stub(0.6)
        con = kstore.connect(self.kp)
        log = []
        done = B.fetch(con, now=NOW, search=search, log=log.append, handles=["AAA", "Bbb", "ccc"], total_usd=1.0)
        self.assertTrue(done)
        self.assertEqual(len(seen), 2)   # 0.6 + 0.6 passes the 1 $ cap: the third account is not asked
        self.assertTrue(any("stropu" in x for x in log))
        con.close()

    def test_fetch_waits_for_the_x_budget(self):
        from kol import twapi
        con = kstore.connect(self.kp)
        log = []
        empty = mock.Mock(return_value=[])   # the real search returns [] without a request when the budget is full
        with mock.patch.object(twapi, "search", empty), mock.patch.object(twapi, "key", return_value="k"), \
                mock.patch.object(B, "_room", return_value=False):
            self.assertFalse(B.fetch(con, now=NOW, log=log.append, handles=["AAA"]))
        empty.assert_not_called()
        with mock.patch.object(twapi, "search", empty), mock.patch.object(twapi, "key", return_value="k"), \
                mock.patch.object(B, "_room", return_value=True):
            self.assertFalse(B.fetch(con, now=NOW, log=log.append, handles=["AAA"]))   # asked, nothing spent
        st = json.loads(con.execute("SELECT value FROM kv WHERE key = 'bubblemaps_fetch'").fetchone()[0])
        self.assertEqual(st["done"], [])
        self.assertTrue(any("budžet" in x for x in log))
        con.close()

    def test_fetch_error_keeps_going(self):
        def bad(con, query, *a, **k):
            if "AAA" in query:
                raise OSError("boom")
            return []
        con = kstore.connect(self.kp)
        log = []
        done = B.fetch(con, now=NOW, search=bad, log=log.append, handles=["AAA", "Bbb"])
        self.assertFalse(done)
        st = json.loads(con.execute("SELECT value FROM kv WHERE key = 'bubblemaps_fetch'").fetchone()[0])
        self.assertEqual(st["done"], ["Bbb"])
        self.assertEqual(st["failed"], ["AAA"])
        con.close()


class JobTest(Base):
    def test_night_does_nothing(self):
        with mock.patch.object(B, "fetch") as f, mock.patch.object(B, "analyze") as a:
            self.assertEqual(B.job(night=True), 0)
        f.assert_not_called()
        a.assert_not_called()

    def test_fetch_then_analysis(self):
        con = kstore.connect(self.kp)
        res = {"ts": NOW, "dani": 60, "na_listi": 1, "neidentificiran_usd": 1, "secs": 0}
        log = []
        with mock.patch.object(B, "fetch", return_value=True) as f, \
                mock.patch.object(B, "analyze", return_value=res) as a:
            B.job(now=NOW, log=log.append, night=False, kol_con=con)
            f.assert_called_once()
            a.assert_called_once()
            self.assertTrue(os.path.exists(B.out_path()))
            # fetch finished and the file is fresh: nothing to do
            B._kv(con, "bubblemaps_fetch", {"finished": True})
            B.job(now=NOW, log=log.append, night=False, kol_con=con)
            self.assertEqual(f.call_count, 1)
            self.assertEqual(a.call_count, 1)
        con.close()


if __name__ == "__main__":
    unittest.main()
