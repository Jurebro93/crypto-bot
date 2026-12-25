"""Rotacija kitova (research/rotacija_kitova.py, 25.12.2026.): synthetic databases with a PLANTED effect (tokens rise after
the holders' buys, more after they sold their large coin) and a planted NULL (nothing happens) must be told apart; the
coverage and cost lines, missing prices, staged tokens, the 20-token floor, read-only access, missing tables, the gates.

    python3 -m unittest tests.test_rotacija_kitova_offline
"""
import hashlib
import json
import math
import os
import random
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from holderi import store as hstore  # noqa: E402
from kol import chainwatch  # noqa: E402,F401
from ops import heavy  # noqa: E402
from research import rotacija_kitova as R  # noqa: E402
from wallets import povijest, store as wstore  # noqa: E402

D, H = 86400, 3600
NOW = 1_797_000_000 // D * D
SOL = 100.0
CHAIN = "CREATE TABLE chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL, PRIMARY KEY (sig, mint))"
I2 = ("CREATE TABLE i2_trades (mint TEXT, wallet TEXT, sig TEXT, ts INTEGER, slot INTEGER, side TEXT, sol REAL, tokens REAL,"
      " payer TEXT, tacct TEXT, PRIMARY KEY (sig, wallet, mint))")
MID = ("CREATE TABLE tokens (mint TEXT PRIMARY KEY, id INTEGER UNIQUE, symbol TEXT, mcap REAL, created_ts INTEGER, member "
       "INTEGER);CREATE TABLE snap (id INTEGER, ts INTEGER, px REAL, mc INTEGER, liq INTEGER, PRIMARY KEY (id, ts));"
       "CREATE TABLE c15 (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (token, ts));"
       "CREATE TABLE c1h (token TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL, PRIMARY KEY (token, ts));"
       "CREATE TABLE zdravlje (mint TEXT PRIMARY KEY, ishod TEXT, kod TEXT);")
N_TOK, N_CTL, N_HOLD, DAYS = 56, 40, 14, 40


class World:
    """N_TOK tokens the holders buy and N_CTL only others buy, prices every 15 min. jump(rotated) = the rise in the 12 h
    after a holder's buy (it stays); everything else is noise."""

    def __init__(self, d, jump, seed=1):
        self.p = {k: os.path.join(d, k + ".db") for k in ("wallets", "hype", "holderi", "insajderi", "midcap", "market")}
        self.p.update(kol=None, early=None, range=None, momentum=None, minute=None, league=None, fast=None, events=None)
        rnd = random.Random(seed)
        w = wstore.connect(self.p["wallets"])
        w.executescript(povijest.SCHEMA)
        h = sqlite3.connect(self.p["hype"])
        h.execute(CHAIN)
        ho = hstore.connect(self.p["holderi"])
        i2 = sqlite3.connect(self.p["insajderi"])
        i2.execute(I2)
        m = sqlite3.connect(self.p["midcap"])
        m.executescript(MID)
        mk = sqlite3.connect(self.p["market"])
        mk.execute("CREATE TABLE price (day INTEGER PRIMARY KEY, usd REAL)")
        mk.executemany("INSERT INTO price VALUES (?,?)", [(NOW - i * D, SOL) for i in range(130)])
        self.n = 0
        hold = [f"HOLDER{i:02d}" for i in range(N_HOLD)]
        for x in hold + ["BOTHOLDER", "NOTRADES1", "NOTRADES2"]:
            w.execute("INSERT INTO veliki_holderi VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (x, "BIGCOIN", "BIG", "15-200M", 9e7, 80_000, 0.1, NOW - 200 * D, 200, "snap", NOW))
        w.execute("INSERT INTO wallets (wallet, labels) VALUES ('BOTHOLDER', '[\"bot\"]')")
        lo = NOW - (DAYS + 10) * D
        for x in hold:                                               # his history is read whole, his bag seen every day
            w.execute("INSERT INTO wallets (wallet, history_from, last_tx_ts) VALUES (?,?,?)", (x, NOW - 100 * D, NOW))
        for ts in range(NOW - 70 * D, NOW, D):
            ho.execute("INSERT INTO profile VALUES ('BIGCOIN',?,'BIG',9e7,'t','{}')", (ts,))
            ho.executemany("INSERT INTO snap VALUES ('BIGCOIN',?,?,?,'',90000,0.09,'whale','')",      # 81.000 $, 0,9 $ each
                           [(ts, i, x) for i, x in enumerate(hold)])
        self.toks = [f"TOKEN{i:03d}" for i in range(N_TOK)]
        ctl = [f"OTHER{i:03d}" for i in range(N_CTL)]

        def trade(wal, mint, ts, sol, kind):
            self.n += 1
            w.execute("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)",
                      (wal, f"s{self.n}", ts, mint, 0, -sol if kind == "buy" else sol, kind))
        for x in hold:
            trade(x, "BIGCOIN", lo - 20 * D, 1, "buy")
        events = {}
        for k, t in enumerate(self.toks):
            for j, base in enumerate((lo + 8 * D, lo + 30 * D)):      # one buy in the earlier, one in the later days
                x, rot = hold[(k + j) % N_HOLD], (k // N_HOLD + j) % 2 == 0
                # his other buys come first, then the sale, then the buys after it (7 days after a sale all are "rotation")
                ts = base + (5 * D + rnd.randrange(6 * D) if rot else rnd.randrange(5 * D))
                events.setdefault(t, []).append((ts, rot))
                if (k + j) % 4:
                    trade(x, t, ts, 5, "buy")
                else:                                                # known from the webhook only
                    self.n += 1
                    h.execute("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", (f"s{self.n}", x, t, "buy", ts, 5))
                events[t][-1] += (x,)
        for t, v in events.items():
            for ts, rot, x in v:
                if rot:
                    trade(x, "BIGCOIN", ts - 2 * H, 20, "sell")
        sold = {}
        for t, v in events.items():
            for ts, rot, x in v:
                if rot:
                    sold.setdefault(x, []).append(ts - 2 * H)
        self.rot = {(t, ts): any(ts - 7 * D <= s <= ts for s in sold.get(x, ())) for t, v in events.items()
                    for ts, _r, x in v}
        for i in range(30):
            for _ in range(60):
                trade(f"TRACKED{i:02d}", rnd.choice(ctl + self.toks), lo + rnd.randrange(DAYS * D), 3, "buy")
        for k, t in enumerate(self.toks + ctl):
            supply = 1e9
            px0 = (1e6, 5e6)[k % 2] / supply
            m.execute("INSERT INTO tokens VALUES (?,?,?,?,?,1)", (t, k, t, px0 * supply, lo - 300 * D))
            rise = [(ts, jump(self.rot[(t, ts)])) for ts, _r, _x in events.get(t, ())]
            rows, x, prev = [], 0.0, None
            for ts in range(lo, NOW, 900):
                x = 0.995 * x + rnd.gauss(0, 0.01)
                f = 1.0
                for t0, g in rise:                                   # up for 12 h, fades out from day 12 to 14
                    age = ts - t0
                    if age > 0:
                        f += g * min(1, age / (12 * H)) * max(0.0, min(1.0, (14 * D - age) / (2 * D)))
                px = px0 * math.exp(x) * f
                rows.append((t, ts, prev or px, px, px, px, 0))
                prev = px
            m.executemany("INSERT INTO c15 VALUES (?,?,?,?,?,?,?)", rows)
            m.execute("INSERT INTO snap VALUES (?,?,?,?,?)", (k, lo, px0, px0 * supply, 400_000))
        for c in (w, h, ho, i2, m, mk):
            c.commit()
            c.close()

    def sql(self, key, q, *a):
        c = sqlite3.connect(self.p[key])
        c.execute(q, a)
        c.commit()
        c.close()


def shas(p):
    out = {}
    for k, x in p.items():
        if x:
            with open(x, "rb") as f:
                out[k] = hashlib.sha256(f.read()).hexdigest()
    return out


class Effect(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None)
        dirs = [os.path.join(cls.t.name, n) for n in ("effect", "null", "rot")]
        for d in dirs:
            os.mkdir(d)
        with mock.patch.object(R, "PAUSE_S", 0):
            cls.w = World(dirs[0], lambda rot: 0.6)
            cls.before = shas(cls.w.p)
            cls.effect = R.compute(cls.w.p, NOW, fee=0.01)
            cls.after = shas(cls.w.p)
            cls.nw = World(dirs[1], lambda rot: 0.0, seed=2)
            cls.null = R.compute(cls.nw.p, NOW, fee=0.01)
            cls.rw = World(dirs[2], lambda rot: 0.8 if rot else 0.0, seed=3)
            cls.rota = R.compute(cls.rw.p, NOW, fee=0.01)

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def test_planted_effect_is_found_after_cost(self):
        r = self.effect["dijelovi"]["sve"]["24 h"]
        self.assertEqual(r["presuda"], "bolje", r)
        self.assertGreater(r["prema_slucajnim"]["mean"], 0.3)
        self.assertGreater(r["prema_drugima"]["mean"], 0.3)
        self.assertGreaterEqual(min(r["tokena_ranije"], r["tokena_kasnije"]), 20)
        self.assertGreaterEqual(r["dana"], 8)

    def test_planted_null_is_not_found(self):
        """Five worlds where nothing happens. A 95 % interval is wrong now and then (seed 2 is such a one at 24 h, +2 %, and
        still in the minus after cost), so: at most one false verdict in 30, and never a profit after cost."""
        wrong = 0
        for i, seed in enumerate((2, 4, 5, 6, 7)):
            res = self.null
            if i:
                with tempfile.TemporaryDirectory(dir=self.t.name) as d, mock.patch.object(R, "PAUSE_S", 0):
                    res = R.compute(World(d, lambda rot: 0.0, seed=seed).p, NOW, fee=0.01)
            for name in ("1 h", "24 h", "7 d"):
                r = res["dijelovi"]["sve"][name]
                self.assertNotEqual(r["presuda"], "premalo")
                self.assertLess(abs(r["prema_drugima"]["mean"]), 0.05)
                self.assertLess(r["neto"], 0.02)
                wrong += (r["presuda"] != "nema dokaza") + (res["dijelovi"]["rotacija"][name]["presuda"] != "nema dokaza")
                if r["presuda"] == "bolje":
                    self.assertIn("i dalje nije u plusu", R._row("x", r))
        self.assertLessEqual(wrong, 1)

    def test_rotation_against_the_same_wallets_other_buys(self):
        r = self.rota["dijelovi"]["rotacija"]["24 h"]
        self.assertEqual(r["presuda"], "bolje", r)
        self.assertGreater(r["prema_ostalima"]["mean"], 0.3)
        same = self.effect["dijelovi"]["rotacija"]["24 h"]          # every buy rises alike: rotation adds nothing
        self.assertNotIn(same["presuda"], ("bolje", "lošije"), same)

    def test_databases_are_not_written(self):
        self.assertEqual(self.before, self.after)

    def test_coverage_and_estimate(self):
        h, c = self.effect["holderi"], self.effect["pokrivenost"]
        self.assertEqual((h["holdera"], h["izbaceno_oznaka"]), (N_HOLD + 2, 1))
        self.assertEqual((c["s_tradeovima"], c["bez_tradeova"]), (N_HOLD, 2))
        self.assertEqual((c["helius"]["novcanika"], c["helius"]["kredita_najmanje"], c["helius"]["kredita_najvise"]),
                         (2, 20, 100))

    def test_lines_are_plain_and_hold_no_address(self):
        txt = "\n".join(R.lines(self.effect)) + json.dumps(self.effect)
        for a in ("HOLDER", "TRACKED", "TOKEN0", "NOTRADES"):
            self.assertNotIn(a, txt)
        self.assertIn("SAMO PROCJENA", txt)
        self.assertIn("GLAVNO, sve kupnje, 24 h", txt)
        self.assertIn("WIF: 0 poznatih holdera; nemamo nijednu snimku", txt)
        self.assertRegex(txt, r"dva ili više holdera u 72 h, sva tri roka .*treba 20 u svakom dijelu")
        self.assertRegex(txt, r"razred 15-100M \$, sva tri roka .*: 0 kupnji.*treba 20 u svakom dijelu")

    def test_missing_price_is_counted_and_staged_is_apart(self):
        bez, lazni = self.nw.toks[0], self.nw.toks[1]
        d = tempfile.mkdtemp(dir=self.t.name)
        p = dict(self.nw.p, midcap=os.path.join(d, "midcap.db"))
        with open(self.nw.p["midcap"], "rb") as a, open(p["midcap"], "wb") as z:
            z.write(a.read())
        con = sqlite3.connect(p["midcap"])
        con.execute("DELETE FROM c15 WHERE token=?", (bez,))
        con.execute("DROP TABLE zdravlje")
        from kvaliteta import zdravlje
        con.execute("CREATE TABLE zdravlje (" + ", ".join(zdravlje.STUPCI) + ")")
        con.execute("INSERT INTO zdravlje (mint, ishod, kod) VALUES (?,?,?)", (lazni, zdravlje.NEZDRAV, "namjesteno"))
        con.commit()
        con.close()
        with mock.patch.object(R, "PAUSE_S", 0), mock.patch.object(R, "B", 60):
            res = R.compute(p, NOW, fee=0.01)
        self.assertEqual(res["cijene"]["kupnji"]["bez_ulaza"],
                         self.null["cijene"]["kupnji"].get("bez_ulaza", 0) + 2)
        self.assertEqual(sum(res["cijene"]["kupnji"].get(k, 0) for k in ("ok", "bez_ulaza", "bez_mc", "izvan")),
                         res["kupnje"]["uz_veliki_coin"])
        self.assertEqual((res["dijelovi"]["namjesteni"]["kupnji"], res["dijelovi"]["namjesteni"]["tokena"]), (2, 1))
        self.assertEqual(res["dijelovi"]["sve"]["24 h"]["kupnji"], res["cijene"]["kupnji"]["ok"] - 2)


class Rules(unittest.TestCase):
    def test_reachable_uses_only_what_was_known_then(self):
        coins = {"BIG": 0, "NEW": 100 * D}
        self.assertFalse(R.reachable(29 * D, coins, "X"))
        self.assertTrue(R.reachable(31 * D, coins, "X"))
        self.assertTrue(R.reachable(100 * D, coins, "NEW"))        # it became large only later: still counts
        self.assertFalse(R.reachable(120 * D, coins, "NEW"))       # adding to an old holding
        self.assertFalse(R.reachable(31 * D, {"X": 0}, "X"))

    def test_new_buys_and_together(self):
        self.assertEqual(len(R.new_buys([(0, "w", "m"), (6 * D, "w", "m"), (12 * D, "w", "m"), (20 * D, "w", "m")])), 2)
        b = [(0, "a", "m"), (H, "b", "m"), (2 * H, "c", "m"), (0, "a", "n"), (4 * D, "b", "n"), (0, "a", "o"), (H, "k", "o")]
        self.assertEqual(R.together(b, {"a": "k1", "k": "k1"}), [(H, "m", "b")])

    def test_verdict(self):
        d = {"mean": 1, "ci": [0.1, 2], "early": 1, "late": 1, "bez_najboljeg": 1, "bez_najgoreg": 1}
        self.assertEqual(R.verdict(20, 20, (d, d), 0, 0), "bolje")
        self.assertEqual(R.verdict(19, 40, (d, d), 0, 0), "premalo")
        self.assertEqual(R.verdict(20, 20, (d, dict(d, late=-1)), 0, 0), "nema dokaza")
        self.assertEqual(R.verdict(20, 20, (d, dict(d, bez_najboljeg=-1)), 0, 0), "nema dokaza")
        self.assertEqual(R.verdict(20, 20, (d, d), 0.3, 0.1), "rupe")
        self.assertEqual(R.verdict(20, 20, (d, d), 0.3, 0.3, 0.1), "rupe")             # the same-token control's too
        self.assertEqual(R.verdict(20, 20, (d, d), 0.1, 0.1, 0.6), "rupe")
        self.assertEqual(R.verdict(20, 20, (d, dict(d, ci=None)), 0, 0), "vrijeme")
        bad = {"mean": -1, "ci": [-2, -0.1], "early": -1, "late": -1, "bez_najboljeg": -1, "bez_najgoreg": -1}
        self.assertEqual(R.verdict(20, 20, (bad, bad), 0.1, 0.1, 0.1), "lošije")
        self.assertEqual(R.verdict(20, 20, (bad, bad), 0.1, 0.1, 0.4), "rupe")         # the mean of the survivors

    def test_sample_is_whole_and_order_free(self):
        ms = [f"m{i}" for i in range(500)]
        a, b = R.Sample(20), R.Sample(20)
        for m in ms * 2:
            x = a.add(m)
            x is not None and x.append(1)
        for m in ms[::-1]:
            b.add(m)
        self.assertEqual(set(a.items), set(b.items))
        self.assertTrue(all(len(x) == 2 for x in a.items.values()))

    def test_cost_is_never_under_three_percent(self):
        from wallets import kopija
        tok = {"usd": kopija.Series([(i * 900, 0.01, 2) for i in range(1000)]), "sol": kopija.Series(), "liq": [],
               "supply": 1e9}
        e = R.measure(tok, "m", 1000, 10 ** 9, lambda t: 100.0, 0.0)
        self.assertEqual((e["st"], e["cls"]), ("ok", "2-15M"))
        self.assertTrue(all(x <= -0.03 for x in e["r"].values()), e)

    def test_missing_databases_and_tables_are_lines(self):
        with tempfile.TemporaryDirectory() as t:
            none = dict.fromkeys(("wallets", "hype", "holderi", "insajderi", "midcap", "market", "kol", "early", "range",
                                  "momentum", "minute", "league", "fast", "events"))
            res = R.compute(none, NOW, fee=0.01)
            self.assertIsNone(res["v"])                            # an unreadable list is not a week's result
            txt = "\n".join(R.lines(res))
            self.assertIn("nedostaje ili se ne čita: wallets.db", txt)
            self.assertIn("nema poznatih velikih holdera", txt)
            p = dict(none, wallets=os.path.join(t, "w.db"))
            con = sqlite3.connect(p["wallets"])
            con.execute("CREATE TABLE x (a)")
            con.commit()
            con.executescript(povijest.SCHEMA)
            con.execute("INSERT INTO veliki_holderi VALUES ('W','B','BIG','2-15M',1,60000,1,?,99,'snap',?)",
                        (NOW - 99 * D, NOW))
            con.commit()
            con.close()
            with mock.patch.object(R, "PAUSE_S", 0):
                txt = "\n".join(R.lines(R.compute(p, NOW, fee=0.01)))
            self.assertIn("nedostaje ili se ne čita: wallets.wallet_trades", txt)
            self.assertIn("tradeove imamo za 0 od 1 holdera", txt)

    def test_cut_reading_is_not_a_result(self):
        with tempfile.TemporaryDirectory() as t:
            w = {"wallets": os.path.join(t, "w.db"), "hype": os.path.join(t, "h.db")}
            con = wstore.connect(w["wallets"])
            con.executescript(povijest.SCHEMA)
            con.execute("INSERT INTO veliki_holderi VALUES ('W','B','BIG','2-15M',1,60000,1,?,99,'snap',?)", (NOW - 99 * D, NOW))
            con.commit()
            con.close()
            con = sqlite3.connect(w["hype"])
            con.execute(CHAIN)
            con.execute("INSERT INTO chain_trades VALUES ('s','Q','M','buy',?,5)", (NOW - D,))
            con.commit()
            con.close()
            for k in ("holderi", "insajderi", "midcap", "market", "kol", "early", "range", "momentum", "minute", "league",
                      "fast", "events"):
                w[k] = None
            res = R.compute(w, NOW, budget_s=0, fee=0.01)
        self.assertIsNone(res["v"])
        self.assertIn("nema rezultata", R.lines(res)[-1])
        self.assertEqual(R.due(res, NOW), "prvi")


def events(n_tok, wallets, days, ret=0.06):
    """n_tok holders' buys spread over `days`, all with the same return and random moments that returned -4 %."""
    r = {n: ret for n, *_ in R.HORIZONS}
    n = R.collections.Counter({"izvuceno": 5, **{(h, "izmjereno"): 5 for h, *_ in R.HORIZONS}})
    return [{"token": f"T{i}", "w": wallets[i % len(wallets)], "ts": days[i % len(days)] * D + i, "cls": "2-15M", "r": r,
             "rnd": dict.fromkeys(r, -0.04), "rnd_n": n, "rot": None, "staged": False, "vel": True} for i in range(n_tok)]


def controls(days, good, ret=0.06):
    return [{"token": f"C{d}_{i}", "ts": d * D + i, "cls": "2-15M",
             "r": {n: ret if d in good else -0.04 for n, *_ in R.HORIZONS}} for d in days for i in range(6)]


class Independence(unittest.TestCase):
    BASE = NOW // D // 7 * 7 - 70

    def test_one_wallet_on_two_days_is_no_result(self):
        two = [self.BASE + 1, self.BASE + 36]
        weeks = [d // 7 * 7 + k for d in two for k in range(7)]
        r = R.report(events(50, ["W1"], two), [], controls(weeks, two), time.time() + 60)["sve"]["24 h"]
        self.assertEqual((r["presuda"], r["osoba"], r["dana_ranije"], r["dana_kasnije"]), ("premalo", 1, 1, 1))
        self.assertIn("različitih vlasnika 1, treba 10", R._row("x", r))

    def test_many_wallets_and_days_are_a_result_and_a_cluster_is_one(self):
        days = [self.BASE + 7 * k + 1 for k in range(10)]
        ctl = controls([d + k for d in days for k in range(6)], ())
        evs = events(60, [f"W{i}" for i in range(15)], days)
        r = R.report(evs, [], ctl, time.time() + 60)["sve"]["24 h"]
        self.assertEqual(r["presuda"], "bolje", r)
        self.assertIn("15 različitih vlasnika", R._row("x", r))
        r = R.report([dict(e, who="K") for e in evs], [], ctl, time.time() + 60)["sve"]["24 h"]
        self.assertEqual((r["presuda"], r["osoba"]), ("premalo", 1))

    def test_interval_is_as_wide_as_the_days(self):
        """The buys of one day rise or fall together: 80 tokens on 10 days are 10 observations, not 80."""
        days = [self.BASE + 7 * k + 1 for k in range(10)]
        evs = events(80, [f"W{i}" for i in range(16)], days)
        for e in evs:
            x = 0.4 if e["ts"] // D in (days[0], days[7]) else -0.01
            e["r"] = dict.fromkeys(e["r"], x)
        ctl = controls([d + k for d in days for k in range(6)], ())
        r = R.report([dict(e, rnd=dict.fromkeys(e["r"], 0.0)) for e in evs], [], ctl, time.time() + 60)["sve"]["24 h"]
        self.assertLess(r["prema_slucajnim"]["ci"][0], 0)
        self.assertNotEqual(r["presuda"], "bolje")


class Small(unittest.TestCase):
    """Hand-made databases of one or two holders."""

    def setUp(self):
        t = tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None)
        self.addCleanup(t.cleanup)
        self.p = dict.fromkeys(("wallets", "hype", "holderi", "insajderi", "midcap", "market", "kol", "early", "range",
                                "momentum", "minute", "league", "fast", "events"))
        for k in ("wallets", "hype", "holderi", "midcap", "market"):
            self.p[k] = os.path.join(t.name, k + ".db")
        w = wstore.connect(self.p["wallets"])
        w.executescript(povijest.SCHEMA)
        w.execute("INSERT INTO veliki_holderi VALUES ('W','BIG','BIG','2-15M',9e7,81000,0.09,?,200,'snap',?)", (NOW - 200 * D, NOW))
        w.commit()
        w.close()
        h = sqlite3.connect(self.p["hype"])
        h.execute(CHAIN)
        h.close()
        hstore.connect(self.p["holderi"]).close()
        m = sqlite3.connect(self.p["midcap"])
        m.executescript(MID)
        for k, t_ in enumerate(("SMALL", "SMALL2")):                  # 5M $, 0,005 $ a token, flat
            m.execute("INSERT INTO tokens VALUES (?,?,?,5e6,0,1)", (t_, k, t_))
            m.execute("INSERT INTO snap VALUES (?,?,0.005,5000000,400000)", (k, NOW - 40 * D))
            m.executemany("INSERT INTO c15 VALUES (?,?,0.005,0.005,0.005,0.005,0)",
                          [(t_, ts) for ts in range(NOW - 40 * D, NOW, 900)])
        m.commit()
        m.close()
        mk = sqlite3.connect(self.p["market"])
        mk.execute("CREATE TABLE price (day INTEGER PRIMARY KEY, usd REAL)")
        mk.executemany("INSERT INTO price VALUES (?,?)", [(NOW - i * D, SOL) for i in range(130)])
        mk.commit()
        mk.close()
        self.seen(NOW - 45 * D, NOW, 0.09)

    def sql(self, key, q, *a):
        World.sql(self, key, q, *a)

    def seen(self, lo, hi, pct):
        for ts in range(lo, hi, D):
            self.sql("holderi", "INSERT INTO profile VALUES ('BIG',?,'BIG',9e7,'t','{}')", ts)
            self.sql("holderi", "INSERT INTO snap VALUES ('BIG',?,0,'W','',?,?,'whale','')", ts, pct * 1e6, pct)

    def trade(self, sig, ts, mint, tokens, sol, kind):
        self.sql("wallets", "INSERT INTO wallet_trades VALUES ('W',?,?,?,?,?,?)", sig, ts, mint, tokens, sol, kind)

    def webhook(self, tx, sig, ts):
        for r in chainwatch.parse([dict(tx, signature=sig, timestamp=ts, feePayer="W")]):
            self.sql("hype", "INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", *r)

    def go(self):
        got = []
        real = R.report

        def report(evs, *a):
            got.extend(evs)
            return real(evs, *a)
        with mock.patch.object(R, "PAUSE_S", 0), mock.patch.object(R, "report", report):
            res = R.compute(self.p, NOW, fee=0.01)
        self.txt = "\n".join(R.lines(res))
        return res, got

    def test_a_bag_that_was_small_then_is_not_a_big_holder(self):
        self.sql("holderi", "DELETE FROM snap")
        self.sql("holderi", "DELETE FROM profile")
        self.seen(NOW - 25 * D, NOW - 12 * D, 0.00001)                # 9 $
        self.seen(NOW - 12 * D, NOW, 0.09)                            # 81.000 $
        self.trade("a", NOW - 35 * D, "SMALL", 1e5, -5, "buy")         # nobody looked
        self.trade("b", NOW - 15 * D, "SMALL", 1e5, -5, "buy")         # 9 $ of it
        self.trade("c", NOW - 2 * D, "SMALL2", 1e5, -5, "buy")
        res, evs = self.go()
        k = res["kupnje"]
        self.assertEqual((k["drzi_30_dana"], k["uz_veliki_coin"], k["tada_manje"], k["velicina_nepoznata"]), (3, 1, 1, 1))
        self.assertEqual([(e["token"], e["vel"]) for e in sorted(evs, key=lambda e: e["ts"])],
                         [("SMALL", None), ("SMALL2", True)])
        self.assertEqual(res["dijelovi"]["sve"]["24 h"]["kupnji"], 1)
        self.assertEqual(res["dijelovi"]["nepoznata_velicina"]["24 h"]["kupnji"], 1)
        self.assertIn("50.000 $+ potvrđeno za 1 kupnji, manje od toga 1 (ne broji se), nepoznato 1", self.txt)

    def test_a_snapshot_after_the_buy_proves_nothing(self):
        s = R.Sizes.__new__(R.Sizes)
        s.x = {("W", "BIG"): [[10 * D, 20 * D], [9.0, 81_000.0], [10, 90_000]]}
        self.assertEqual([s.large("W", "BIG", t * D) for t in (9, 10, 17, 18, 19, 20, 27, 28)],
                         [None, False, False, None, None, True, True, None])

    def test_buys_without_sol_are_counted_and_a_direct_swap_is_rotation(self):
        usdc = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
        out, in_ = (lambda m, n: {"mint": m, "tokenAmount": n, "fromUserAccount": "W", "toUserAccount": "P"},
                    lambda m, n: {"mint": m, "tokenAmount": n, "fromUserAccount": "P", "toUserAccount": "W"})
        self.webhook({"tokenTransfers": [out(usdc, 20_000), in_("SMALL", 4e6)]}, "u", NOW - 9 * D)
        self.webhook({"tokenTransfers": [out("BIG", 5000), in_("SMALL2", 9e5)]}, "v", NOW - 10 * D)
        res, evs = self.go()
        k = res["kupnje"]
        self.assertEqual((k["bez_iznosa"], k["zamjena_bez_iznosa"], k["zamjena_velikog"], evs), (1, 1, 1, []))
        self.assertIn("zamjena velikog coina ravno za drugi token 1; iznos iz količine tokena 0, bez poznatog iznosa pa "
                      "nemjereno 2 (od toga zamjena tokena 1)", self.txt)
        # the history keeps the token counts: 4.500 $ of BIG for SMALL, and 5 $ of it for SMALL2
        self.trade("x", NOW - 20 * D, "BIG", -5000, 0.0, "transfer_out")
        self.trade("x", NOW - 20 * D, "SMALL", 9e5, 0.0, "transfer_in")
        self.trade("y", NOW - 30 * D, "BIG", -5, 0.0, "transfer_out")
        self.trade("y", NOW - 30 * D, "SMALL2", 1e3, 0.0, "transfer_in")
        self.trade("z", NOW - 25 * D, "SMALL2", 1e6, 0.0, "transfer_in")          # an airdrop is no buy
        res, evs = self.go()
        self.assertEqual([(e["token"], e["ts"], e["rot"]) for e in evs], [("SMALL", evs[0]["ts"], True)])
        self.assertEqual((res["kupnje"]["po_kolicini"], res["kupnje"]["zamjena_velikog"]), (2, 3))
        self.assertEqual(res["cijene"]["kupnji"], {"ok": 1, "ispod_100_usd": 1})

    def rot(self):
        return {e["token"]: e["rot"] for e in self.go()[1]}

    def test_no_sale_is_known_only_where_sales_would_be_seen(self):
        for sig, d in (("a", 20), ("b", 10)):
            self.sql("holderi", "INSERT INTO holder_buys VALUES ('W',NULL,?,?,5,500,1e5,NULL,'BIG',?)",
                     "SMALL" if d == 20 else "SMALL2", NOW - d * D, sig)
        self.assertEqual(self.rot(), {"SMALL": None, "SMALL2": None})
        self.sql("wallets", "INSERT INTO wallets (wallet, history_from, last_tx_ts) VALUES ('W',?,?)", NOW - 17 * D, NOW - 9 * D)
        self.assertEqual(self.rot(), {"SMALL": None, "SMALL2": False})
        self.sql("wallets", "UPDATE wallets SET last_tx_ts=?", NOW - 11 * D)       # read before the buy
        self.assertEqual(self.rot()["SMALL2"], None)
        for i, d in enumerate((17.5, 15, 12.5, 10)):                              # the webhook on both sides, no silence
            self.sql("hype", "INSERT INTO chain_trades VALUES (?,'W','ELSE','buy',?,1)", f"w{i}", int(NOW - d * D))
        self.assertEqual(self.rot()["SMALL2"], False)
        self.sql("hype", "DELETE FROM chain_trades WHERE sig='w2'")
        self.assertEqual(self.rot()["SMALL2"], None)

    def test_dust_and_transfers_are_no_sale(self):
        self.sql("wallets", "INSERT INTO wallets (wallet, history_from, last_tx_ts) VALUES ('W',?,?)", NOW - 90 * D, NOW)
        self.trade("b", NOW - 10 * D, "SMALL", 1e5, -5, "buy")
        self.trade("s1", NOW - 11 * D, "BIG", -1, 0.01, "sell")                   # 1 $
        self.assertEqual(self.rot(), {"SMALL": False})
        self.trade("s2", NOW - 11 * D, "BIG", -9e3, 0.0, "transfer_out")          # to another wallet
        self.assertEqual(self.rot(), {"SMALL": False})
        self.webhook({"type": "TRANSFER", "tokenTransfers": [{"mint": "BIG", "tokenAmount": 9e3, "fromUserAccount": "W",
                                                             "toUserAccount": "X"}]}, "s3", NOW - 10 * D - H)
        res, evs = self.go()                                                      # a webhook sale of unknown size
        self.assertEqual(evs[0]["rot"], "iznos")
        self.assertEqual(res["dijelovi"]["rotacija"]["24 h"]["prodaja_bez_iznosa"], 1)
        self.trade("s4", NOW - 12 * D, "BIG", -9e3, 20, "sell")                   # 2.000 $
        self.assertEqual(self.rot(), {"SMALL": True})

    def test_the_long_copy_is_not_counted_twice(self):
        self.sql("hype", CHAIN.replace("chain_trades", "chain_trades_dugo"))
        for tab in ("chain_trades", "chain_trades_dugo"):
            self.sql("hype", f"INSERT INTO {tab} VALUES ('a','W','SMALL','buy',?,5)", NOW - 9 * D)
        res, evs = self.go()
        self.assertEqual({k: res["pokrivenost"]["izvori"]["webhook"][k] for k in ("novcanika", "tradeova")},
                         {"novcanika": 1, "tradeova": 1})
        self.assertEqual(len(evs), 1)

    def test_random_moments_count_what_they_could_not_measure(self):
        from wallets import kopija
        tok = {"usd": kopija.Series([(i * 900, 0.005, 2) for i in range(20 * 96)]), "sol": kopija.Series(), "liq": [],
               "supply": 1e9}                                                     # 20 days, then nothing
        e = R.measure(tok, "m", 14 * D, 10 ** 9, lambda t: 100.0, 0.0)
        self.assertEqual(e["r"]["7 d"], "nema")
        lost = 0
        for seed in range(10):
            _out, n = R.random_moments(tok, "m", e, 10 ** 9, lambda t: 100.0, 0.0, seed)
            self.assertEqual(n["izvuceno"], n["bez_ulaza"] + n["bez_mc"] + n["izvan"] + n[("7 d", "izmjereno")]
                             + n[("7 d", "nema")])
            lost += n[("7 d", "nema")]
        self.assertGreater(lost, 5)

    def test_a_slow_reading_leaves_time_for_the_rest(self):
        self.trade("b", NOW - 10 * D, "SMALL", 1e5, -5, "buy")
        self.sql("hype", "INSERT INTO chain_trades VALUES ('q','Q','SMALL','buy',?,5)", NOW - 9 * D)
        real = R.Bases.pages

        def slow(b, key, table, *a, **k):
            for rows in real(b, key, table, *a, **k):
                if table == "chain_trades":
                    time.sleep(1.5)                                               # over 30 % of the whole budget
                yield rows
        with mock.patch.object(R.Bases, "pages", slow), mock.patch.object(R, "PAUSE_S", 0):
            res = R.compute(self.p, NOW, budget_s=4, fee=0.01)
        self.assertEqual((res["v"], res["djelomicno"], res["cijene"]["kupnji"]), (R.VERSION, ["webhook: vrijeme"], {"ok": 1}))


class Job(unittest.TestCase):
    DAY, NIGHT = 1_797_076_800 // D * D + 11 * H, 1_797_076_800 // D * D + 2 * H     # 12:00 and 03:00 Zagreb (winter)

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = os.path.join(t.name, "r.json")
        x = mock.patch.object(heavy, "LOCK", os.path.join(t.name, "lock"))
        x.start()
        self.addCleanup(x.stop)
        self.log = []

    def go(self, now, res=None):
        ok = res or {"v": R.VERSION, "ts": now}
        with mock.patch.object(R, "compute", side_effect=[ok] if isinstance(ok, dict) else ok) as c, \
                mock.patch.object(R, "lines", return_value=["x"]):
            R.job(log=self.log.append, path=self.path, clock=lambda: now)
        return c.call_count

    def test_first_after_deploy_then_weekly_at_night(self):
        self.assertEqual(self.go(self.DAY), 1)
        self.assertEqual(R.load(self.path)["redovi"], ["x"])
        self.assertEqual(self.go(self.DAY + H), 0)
        self.assertEqual(self.go(self.NIGHT + 3 * D), 0)
        self.assertEqual(self.go(self.DAY + 8 * D), 0)             # weekly, but not by day
        self.assertEqual(self.go(self.NIGHT + 8 * D), 1)

    def test_never_inside_another_heavy_job(self):
        with heavy.slot(wait=0) as got:
            self.assertTrue(got)
            self.assertEqual(self.go(self.DAY), 0)
        self.assertIn("drugi teški posao", self.log[0])
        self.assertEqual(self.go(self.DAY), 1)

    def test_a_failing_pass_starts_twice_a_day_and_keeps_the_old_result(self):
        R.save({"v": 0, "ts": 1, "redovi": ["staro"]}, self.path)
        for n in (1, 1, 0):
            self.assertEqual(self.go(self.DAY, [ValueError("x")]), n)
        self.assertEqual(R.load(self.path)["redovi"], ["staro"])
        self.assertEqual(self.go(self.DAY + D), 1)

    def test_an_empty_pass_keeps_the_old_result_and_backs_off(self):
        old = {"v": R.VERSION, "ts": self.DAY - 8 * D, "redovi": ["staro"]}
        R.save(old, self.path)
        empty = {"v": None, "ts": 0}
        self.assertEqual([self.go(self.NIGHT + k * D, empty) for k in range(5)], [1, 1, 1, 0, 0])
        x = R.load(self.path)
        self.assertEqual({k: x[k] for k in old}, old)
        self.assertEqual((x["posao"]["neuspjeha"], x["pokusaj"]), (3, ["x"]))
        self.assertEqual(self.go(self.DAY + 10 * D, empty), 0)      # from then on weekly and at night only
        self.assertEqual(self.go(self.NIGHT + 10 * D), 1)
        self.assertEqual((R.load(self.path)["posao"]["neuspjeha"], R.load(self.path)["redovi"]), (0, ["x"]))

    def test_a_first_result_that_never_comes_is_not_tried_by_day_for_ever(self):
        self.assertEqual([self.go(self.DAY + k * D, {"v": None, "ts": 0}) for k in range(12)], [1, 1, 1] + [0] * 9)
        self.assertEqual(self.go(self.NIGHT + 12 * D, {"v": None, "ts": 0}), 1)
        with mock.patch.object(R, "VERSION", R.VERSION + 1):       # a corrected measurement starts afresh
            self.assertEqual(R.due(R.load(self.path), self.DAY + 13 * D), "prvi")

    def test_scheduled(self):
        import run_sched
        name, fn, args, need = next(j for j in run_sched.VAL2 if j[0] == "rotacija")
        self.assertIs(fn, run_sched.every)
        self.assertEqual((args[0], args[2]), (["research/rotacija_kitova.py", "job"], True))


if __name__ == "__main__":
    unittest.main()
