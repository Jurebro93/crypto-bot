"""Long Tail survival tracker without network: death rule, Kaplan-Meier, collector bookkeeping."""
import os
import tempfile
import unittest

from longtail import analyze, collect, store


def pool_json(addr, token, price, liq, vol24=10_000, created="2026-12-01T00:00:00Z", dex="pumpswap"):
    return {"attributes": {"address": addr, "name": "T / SOL", "pool_created_at": created,
                           "base_token_price_usd": str(price), "fdv_usd": str(price * 1e9), "reserve_in_usd": str(liq),
                           "volume_usd": {"h1": "1", "h24": str(vol24)},
                           "transactions": {"h1": {"buys": 1, "sells": 1}, "h24": {"buys": 5, "sells": 5}}},
            "relationships": {"base_token": {"data": {"id": "solana_" + token}},
                              "quote_token": {"data": {"id": "solana_" + collect.WSOL}},
                              "dex": {"data": {"id": dex}}}}


class FakeGecko:
    pro = False
    calls = 0

    def __init__(self, new, state):
        self.new, self.state = new, state

    def graduations(self, pages=3, **_):
        return self.new

    def pools(self, addrs):
        return [self.state[a] for a in addrs if a in self.state]


class T(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "s.db")
        self.con = store.connect(self.db)

    def test_fate_price_and_volume_rules(self):
        self.assertEqual(analyze.fate(1.0, [(1, 0.5, 9e3), (2, 0.09, 9e3)])[0], 2)          # -91 %: dead
        self.assertEqual(analyze.fate(1.0, [(10, 0.5, 100)])[0], None)                       # low volume, < 24 h
        self.assertEqual(analyze.fate(1.0, [(25, 0.5, 100)])[0], 25)                         # low volume after day 1
        ev, last, peak = analyze.fate(1.0, [(1, 3.0, 9e3), (30, 1.2, 9e3)])
        self.assertEqual((ev, last, peak), (None, 30, 3.0))

    def test_km_censoring(self):
        res, _ = analyze.km([(2, 2), (None, 30), (None, 200), (50, 50)])
        self.assertAlmostEqual(res[1]["survival"], 1.0)
        self.assertAlmostEqual(res[6]["survival"], 0.75)
        self.assertAlmostEqual(res[72]["survival"], 0.375)   # 1 death of 2 at risk at 50 h
        self.assertEqual(res[72]["at_risk"], 1)

    def test_discover_filters_and_refresh_marks_gone(self):
        good = pool_json("P1", "Aaapump", 1e-4, 20_000)
        dust = pool_json("P2", "Bbbpump", 1e-8, 10)
        other = pool_json("P3", "Ccc", 1e-5, 20_000)
        gk = FakeGecko([good, dust, other], {})
        now = 1_796_100_000
        self.assertEqual(collect.discover(self.con, gk, None, now=now), 1)
        self.assertEqual(collect.discover(self.con, gk, None, now=now + 60), 0)   # same pool again: no duplicate
        gk.state = {}   # pool vanished
        collect.refresh(self.con, gk, now=now + 3600)
        row = self.con.execute("SELECT price, liq FROM obs WHERE pool='P1' ORDER BY ts DESC").fetchone()
        self.assertEqual((row["price"], row["liq"]), (0, 0))
        s = analyze.summary(self.con)
        self.assertEqual(s["n"], 1)
        self.assertEqual(s["pools"][0]["event"] is not None, True)

    def test_due_cadence(self):
        now = 1_796_100_000
        self.con.execute("INSERT INTO pools (pool, created_ts, last_ts) VALUES ('young', ?, ?)", (now - 3600, now - 300))
        self.con.execute("INSERT INTO pools (pool, created_ts, last_ts) VALUES ('mid', ?, ?)", (now - 30 * 3600, now - 4000))
        self.con.execute("INSERT INTO pools (pool, created_ts, last_ts) VALUES ('old', ?, ?)", (now - 900 * 3600, 0))
        self.assertEqual(sorted(collect.due(self.con, now)), ["mid"])


if __name__ == "__main__":
    unittest.main()


class Wallets(unittest.TestCase):
    def test_trade_row_and_labels(self):
        import sqlite3
        from longtail import deep, wallets
        a = {"block_timestamp": "2026-12-01T00:00:00Z", "kind": "buy", "tx_hash": "S1", "tx_from_address": "W1",
             "from_token_address": deep.WSOL, "from_token_amount": "0.5", "to_token_amount": "1000",
             "volume_in_usd": "36"}
        tx, w, ts, side, usd, sol, tok = deep.trade_row(a, "Mpump")
        self.assertEqual((tx, w, side, sol, tok), ("S1", "W1", "buy", 0.5, 1000.0))
        icon = sqlite3.connect(":memory:")
        icon.executescript("CREATE TABLE i2_trades (mint TEXT, wallet TEXT, sig TEXT, ts INTEGER, slot INTEGER, side TEXT,"
                           " sol REAL, tokens REAL, payer TEXT, tacct TEXT, PRIMARY KEY (sig, wallet, mint));"
                           "CREATE TABLE i2_fetch (key TEXT PRIMARY KEY, ts INTEGER, credits INTEGER, n_tx INTEGER, "
                           "complete INTEGER);")
        wallets.ensure(icon)
        icon.execute("INSERT INTO i2_trades VALUES ('Mpump','W0','S0',1,1,'buy',1,1,NULL,NULL)")   # a Helius row

        class G:   # fake: main pool + one page holding the Helius trade again and a new one
            calls = 0

            def get(self, path, **kw):
                if path.endswith("/pools"):
                    return {"data": [{"attributes": {"address": "P"}}]}
                b = dict(a, tx_hash="S0", tx_from_address="W0")
                return {"data": [{"attributes": a}, {"attributes": b}], "meta": {"next_cursor": None}}
        added, complete = wallets.event_trades(icon, G(), "e1", "Mpump", 1_796_000_000)
        self.assertEqual((added, complete), (1, True))
        self.assertEqual(icon.execute("SELECT sig, src FROM i2_src").fetchall(), [("S1", "cg_hackathon")])
