"""Nalazi (research/nalazi.py, 15.12.2026, vlasnik: "valjda mora postojati jedan trader koji je profitabilan"): the
read-only summary of the night jobs' tables, the split of the copyability verdicts into their real reasons, the own
results by style, the proven-twice list, the influencers' first-hour exit, the Hyperliquid portfolio parse, the log
lines and the job's gates (night window, a fresh file).

    python3 -m unittest tests.test_nalazi_offline
"""
import datetime as dt
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kol import minute  # noqa: E402
from research import nalazi as N  # noqa: E402
from wallets import dokazani as wdok, kopirljivost as K, store as wstore  # noqa: E402

NOW = int(time.time()) // 60 * 60
WIN = {"u": {"10": 2, "15": 3, "20": 5, "30": 8}, "d": {}}
LOSS = {"u": {}, "d": {"10": 1, "15": 1, "20": 2, "25": 2, "30": 2, "40": 3}}


def kop_row(con, kind, src, delay, verdict, n_sig=30, n_missed=0, n=30, med=0.01, mean=0.05, ci_lo=0.01, newer=0.03):
    con.execute("INSERT INTO kopirljivost VALUES (?,?,?,?,?,0,0,?,?,?,0.5,?,0.2,?,0.03,40,?,?)",
                (kind, src, delay, n_sig, n_missed, n, med, mean, ci_lo, newer, verdict, NOW))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.kp, self.wp, self.mp = (os.path.join(d, n) for n in ("kopirljivost.db", "wallets.db", "minute.db"))
        con = sqlite3.connect(self.kp)
        con.executescript(K.SCHEMA)
        for delay in N.DELAYS:
            kop_row(con, "novcanik", "W_GOOD", delay, "kopirljivo", mean=0.08, ci_lo=0.02)
            # rejected only by the median rule: mean, low end, newer third > 0, median < 0
            kop_row(con, "novcanik", "W_MED", delay, "nije", med=-0.05, mean=0.12, ci_lo=0.01, newer=0.04)
            kop_row(con, "novcanik", "W_BAD", delay, "nije", med=-0.1, mean=-0.08, ci_lo=-0.2, newer=-0.1)
            # enough signals, 70 % of the buys unpriced, the priced ones in the plus
            kop_row(con, "novcanik", "W_GAP", delay, "malo", n_sig=40, n_missed=28, n=12, mean=0.2, newer=0.1)
            kop_row(con, "novcanik", "W_FEW", delay, "malo", n_sig=5, n=5)
            kop_row(con, "influencer", "kol1", delay, "malo", n_sig=8, n=8)
        con.execute("INSERT INTO kv VALUES ('zadnji', ?)", (json.dumps({"ts": NOW, "partial": True}),))
        con.commit()
        con.close()
        con = wstore.connect(self.wp)
        con.executescript(wdok.SCHEMA)

        def wal(w, style, closed, pnl, last=1.0):
            st = {"closed": closed, "closed_pnl_sol": pnl, "style": style, "win_rate": 0.4, "last_trade_days": last}
            con.execute("INSERT INTO wallets (wallet, labels, stats, scored_at) VALUES (?,?,?,?)",
                        (w, json.dumps(["x"]), json.dumps(st), NOW))
        wal("W_GOOD", "swing", 40, 12.5)
        wal("W_MED", "scalper", 25, 3.0, last=20)
        wal("W_BOT", "bot", 900, 55.0)
        wal("W_SNIP", "sniper", 50, -2.0)
        wal("W_LOSS", "swing", 30, -4.0)
        wal("W_SMALL", "swing", 3, 9.0)        # fewer than 10 closed: not counted
        con.execute("INSERT INTO wallets (wallet, scored_at) VALUES ('W_NOSTATS', ?)", (NOW,))
        for w, p in (("W_GOOD", 1), ("W_LOSS", 0)):
            con.execute("INSERT INTO dokazani VALUES (?,?,10,2.0,0.6,4,1.5,0.5,?)", (w, NOW - 86400, p))
            con.execute("INSERT INTO dokazani VALUES (?,?,12,2.5,0.6,5,1.8 ,0.5,?)", (w, NOW, p))
        con.commit()
        con.close()
        mc = sqlite3.connect(self.mp)
        mc.executescript(minute.SCHEMA)
        i = 0
        for h, pat in (("winner", [WIN] * 14), ("loser", [LOSS] * 12), ("few", [WIN] * 4)):
            for lv in pat:
                i += 1
                ts = NOW - 5 * 86400 + i * 600
                mc.execute("INSERT INTO call_path (tweet_id, token, handle, ts, entry, r60, first_caller, measured_ts) "
                           "VALUES (?,?,?,?,1.0,0.0,1,?)", (str(i), f"T{i}", h, ts, NOW))
                mc.execute("INSERT INTO call_lv VALUES (?,?,?,?)", (str(i), f"T{i}", ts, json.dumps(lv)))
        mc.commit()
        mc.close()


class Kopirljivost(Base):
    def test_counts_split_the_reasons(self):
        r = N.kopirljivost(self.kp)
        c = r["counts"]["novcanik"]["30"]
        self.assertEqual(c["kopirljivo"], 1)
        self.assertEqual(c["nije"], 2)
        self.assertEqual(c["samo_medijan"], 1)
        self.assertEqual(c["malo"], 2)
        self.assertEqual(c["malo_signala"], 1)
        self.assertEqual(c["rupe"], 1)
        self.assertEqual(c["rupe_plus"], 1)
        self.assertEqual(c["bez_cijene"], 28)
        self.assertEqual(r["counts"]["influencer"]["5"]["malo_signala"], 1)
        self.assertTrue(r["zadnji"]["partial"])

    def test_lists(self):
        r = N.kopirljivost(self.kp)
        self.assertEqual([x["source"] for x in r["kopirljivi"]], ["W_GOOD"])
        self.assertEqual(r["kopirljivi_sva_kasnjenja"], ["W_GOOD"])
        self.assertEqual([x["source"] for x in r["samo_medijan"]], ["W_MED"])
        self.assertEqual([x["source"] for x in r["rupe_plus"]], ["W_GAP"])
        self.assertAlmostEqual(r["kopirljivi"][0]["mean"], 0.08)

    def test_missing_db(self):
        self.assertIn("error", N.kopirljivost(os.path.join(self.tmp.name, "nema.db")))


class Wallets(Base):
    def test_own_results_by_style(self):
        own, info = N.vlastiti(self.wp, wanted=["W_GOOD", "W_MED"])
        self.assertEqual(own["counts"]["ocijenjeno"], 6)   # W_NOSTATS has no stats
        self.assertEqual(own["counts"]["s_10_zatvorenih"], 5)
        self.assertEqual(own["po_stilu"]["bot_sniper"], {"ukupno": 2, "u_plusu": 1, "u_plusu_aktivni_7d": 1,
                                                         "zbroj_plus_sol": 55.0})
        h = own["po_stilu"]["covjek"]
        self.assertEqual((h["ukupno"], h["u_plusu"], h["u_plusu_aktivni_7d"]), (3, 2, 1))
        self.assertEqual([x["wallet"] for x in own["top"]["covjek"]], ["W_GOOD", "W_MED"])
        self.assertEqual(info["W_GOOD"]["style"], "swing")
        self.assertEqual(info["W_MED"]["labels"], ["x"])

    def test_dokazani_latest_pass(self):
        d = N.dokazani(self.wp)
        self.assertEqual((d["as_of"], d["ocijenjeno"], d["proslo"]), (NOW, 2, 1))
        self.assertEqual(d["top"][0]["wallet"], "W_GOOD")
        self.assertEqual(d["top"][0]["closed_after"], 5)


class Influencers(Base):
    def test_first_hour_exit(self):
        r = N.influenceri(self.mp, now=NOW)
        c = r["counts"]
        self.assertEqual(c["racuna"], 3)
        self.assertEqual(c["s_10"], 2)          # "few" has 4 calls
        self.assertEqual(c["prolazi"] + c["nedokazano"] + c["ne_isplati"], 2)
        top = {x["handle"]: x for x in r["top"]}
        self.assertGreater(top["winner"]["ev_raw"], 0)
        self.assertLess(top["loser"]["ev_raw"], 0)
        self.assertEqual(r["top"][0]["handle"], "winner")


class Whales(unittest.TestCase):
    ANSWER = [["day", {"pnlHistory": [[1, "0"], [2, "150.5"]], "accountValueHistory": [[2, "1000"]]}],
              ["month", {"pnlHistory": [[1, "100"], [2, "-400"]]}],
              ["allTime", {"pnlHistory": [[1, "0"], [2, "2500"]], "accountValueHistory": [[1, "10"], [2, "9000"]]}],
              ["perpDay", {"pnlHistory": [[1, "0"], [2, "999"]]}], "junk", ["week", "bad"]]

    def test_parse(self):
        p = N.hl_pnl(self.ANSWER)
        self.assertEqual(p, {"day": 150.5, "month": -500.0, "allTime": 2500.0, "value": 9000.0})
        self.assertEqual(N.hl_pnl(None), {})

    def test_pass_paced_and_counted(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = os.path.join(tmp.name, "makro.db")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT)")
        addrs = ["0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40, "bad"]
        con.execute("INSERT INTO kv VALUES ('hl_kitovi_adrese', ?)", (json.dumps({"ts": NOW, "a": addrs}),))
        con.commit()
        con.close()
        sleeps = []

        def fetch(a):
            if a.startswith("0xc"):
                raise OSError("down")
            return self.ANSWER if a.startswith("0xa") else [["month", {"pnlHistory": [[1, "0"], [2, "50"]]}],
                                                             ["allTime", {"pnlHistory": [[1, "0"], [2, "70"]]}]]
        r = N.kitovi(p, fetch=fetch, sleep=sleeps.append)
        c = r["counts"]
        self.assertEqual((c["adresa"], c["procitano"], c["greske"]), (3, 2, 1))
        self.assertEqual(sleeps, [N.HL_PACE_S] * 2)
        self.assertEqual(c["month"]["u_plusu"], 1)
        self.assertEqual(c["plus_mjesec_i_ukupno"], 1)
        self.assertEqual(r["top_mjesec"][0]["addr"], "0x" + "b" * 40)


class Pass(Base):
    def test_compute_lines_save(self):
        with mock.patch.object(K, "db_path", return_value=self.kp), mock.patch.object(wstore, "DB", self.wp), \
                mock.patch.object(minute, "db_path", return_value=self.mp):
            res = N.compute(now=NOW, hl=False)
        self.assertEqual(res["kopirljivost"]["kopirljivi"][0]["stil"], "swing")
        self.assertEqual(res["kopirljivost"]["kopirljivi"][0]["vlastiti_pnl_sol"], 12.5)
        self.assertEqual(res["dokazani"]["proslo"], 1)
        ls = N.lines(res)
        self.assertTrue(all(x.startswith(N.PREFIX) and len(x) <= len(N.PREFIX) + N.LINE_MAX for x in ls))
        text = "\n".join(ls)
        self.assertIn("samo zbog medijana 1", text)
        self.assertIn("više od pola kupnji bez naše cijene 1", text)
        self.assertIn("lista kopirljivi_30s [1]", text)
        self.assertIn("W_GOOD", text)
        p = N.save(res, os.path.join(self.tmp.name, "nalazi.json"))
        with open(p) as f:
            self.assertEqual(json.load(f)["v"], 1)

    def test_long_lists_are_split(self):
        rows = [{"source": "W" * 40, "mean": 0.1, "n": i} for i in range(80)]
        ls = N.lines({"kopirljivost": {"kopirljivi": rows}, "secs": 1})
        parts = [x for x in ls if "lista kopirljivi_30s" in x]
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(x) <= len(N.PREFIX) + N.LINE_MAX for x in parts))
        self.assertEqual(sum(x.count('"source"') for x in parts), 80)


class Job(unittest.TestCase):
    def test_night_window(self):
        z = ZoneInfo("Europe/Zagreb")
        at = lambda h: dt.datetime(2026, 12, 15, h, 30, tzinfo=z).timestamp()  # noqa: E731
        self.assertTrue(N.in_night(at(1)))
        self.assertTrue(N.in_night(at(5)))
        self.assertFalse(N.in_night(at(6)))
        self.assertFalse(N.in_night(at(0)))
        self.assertFalse(N.in_night(at(17)))

    def test_gates(self):
        with mock.patch.object(N, "compute") as comp:
            self.assertEqual(N.job(night=True), 0)
            comp.assert_not_called()
            with mock.patch.object(N, "fresh", return_value=True):
                self.assertEqual(N.job(night=False), 0)
            comp.assert_not_called()

    def test_runs_when_stale(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = os.path.join(tmp.name, "nalazi.json")
        got = []
        with mock.patch.object(N, "out_path", return_value=out), \
                mock.patch.object(N, "compute", return_value={"v": 1, "secs": 0.1}):
            self.assertEqual(N.job(night=False, log=got.append), 0)
            self.assertTrue(os.path.exists(out))
            self.assertTrue(N.fresh(out))
            self.assertTrue(any("gotovo" in g for g in got))

    def test_scheduled(self):
        import run_sched
        names = {j[0]: j for j in run_sched.JOBS}
        self.assertIn("nalazi", names)
        self.assertEqual(names["nalazi"][2][0], ["research/nalazi.py", "job"])
        self.assertTrue(names["nalazi"][2][2])   # light


if __name__ == "__main__":
    unittest.main()
