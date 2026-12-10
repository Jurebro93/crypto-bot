"""10.12.2026 (owner: "Kreni s preporukom za Helius, do 1,0 M"; Faza 1 and Faza 2), without network and without a key:
longtail/firstbuyers.py reads the first buyers of every graduation and the first 30 minutes of a frozen sample from
Helius. Recorded-shape answers (jsonParsed getTransactionsForAddress pages) from a fake: the buyer is the owner of the
receiving token account, never the fee payer (nor a fee account); 10 buyers and the job stops; the probe, the pilot
gate and the gate of the last reads; the caps (a night for both modes, the total per mode since the approval, the
monthly brake, a config that can only lower them); the night window; a restart goes on where it stopped and never pays
for a pool twice; a pool that keeps failing ends as 'error'; early30 says what snipers says on the same trades."""
import contextlib
import fcntl
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
import unittest.mock as mock
import urllib.error

from datetime import datetime, timezone

from longtail import deep, firstbuyers as fb, hkanaliza, store

POOL, MINT = "PoolAaaa1111", "MintAaaa1111pump"
RELAY, AUTH = "Relayer11111", "VaultAuth111"
DAY = 86400
NOW = int(time.time())


def _bal(owner, mint, amount, dec):
    return {"owner": owner, "mint": mint, "uiTokenAmount": {"amount": str(int(round(amount * 10 ** dec))),
                                                            "decimals": dec}}


def htx(sig, ts, moves, signers, mint=MINT, lamports=None, err=None, new=()):
    """A jsonParsed transaction: moves = {owner: (mint change, WSOL change)}; owners in `new` had no token account
    of the mint before (created in this transaction, as a buyer's first ATA)."""
    pre, post = [], []
    for o, (dm, dq) in moves.items():
        if dm is not None:
            base = 0.0 if o in new else 1000.0
            if o not in new:
                pre.append(_bal(o, mint, base, 6))
            post.append(_bal(o, mint, base + dm, 6))
        if dq is not None:
            pre.append(_bal(o, fb.WSOL, 500.0, 9))
            post.append(_bal(o, fb.WSOL, 500.0 + dq, 9))
    keys = [{"pubkey": s, "signer": True} for s in signers]
    keys += [{"pubkey": o, "signer": False} for o in moves if o not in signers]
    pre_l = [10 ** 10] * len(keys)
    post_l = list(pre_l)
    for o, d in (lamports or {}).items():
        post_l[[k["pubkey"] for k in keys].index(o)] += int(d * 1e9)
    return {"blockTime": ts, "slot": ts, "meta": {"err": err, "preTokenBalances": pre, "postTokenBalances": post,
                                                  "preBalances": pre_l, "postBalances": post_l},
            "transaction": {"signatures": [sig], "message": {"accountKeys": keys}}}


def buy(sig, ts, wallet, sol, tokens=None, payer=None, pool=POOL, mint=MINT):
    tokens = tokens if tokens is not None else sol * 1000
    return htx(sig, ts, {wallet: (tokens, None), pool: (-tokens, sol)}, [payer, wallet] if payer else [wallet],
               mint=mint, new={wallet})


def sell(sig, ts, wallet, sol, tokens=None, pool=POOL, mint=MINT):
    tokens = tokens if tokens is not None else sol * 1000
    return htx(sig, ts, {wallet: (-tokens, None), pool: (tokens, -sol)}, [wallet], mint=mint)


def liquidity(sig, ts, who, tokens, sol, pool=POOL, mint=MINT):
    """The migration: the bonding curve puts tokens and SOL into the pool (both the same way for each side)."""
    return htx(sig, ts, {who: (-tokens, -sol), pool: (tokens, sol)}, [who], mint=mint)


class FakeHelius:
    """getTransactionsForAddress as the job asks it: the pool's transactions inside (since, until], oldest first,
    `page` a page, a pagination token while more are left. Every call is recorded."""

    def __init__(self, txs=None, page=100, fail=None):
        self.txs, self.page, self.calls = txs or {}, page, []
        self.fail = fail or (lambda pool, n: None)    # -> an exception to raise for this call, or None
        self.scripts = []

    def __call__(self, pool, since, until, token=None):
        self.calls.append((pool, token))
        from usage import meter
        self.scripts.append(getattr(meter._ctx, "script", None))
        e = self.fail(pool, len(self.calls))
        if e:
            raise e
        rows = sorted((t for t in self.txs.get(pool, []) if since < t["blockTime"] <= until),
                      key=lambda t: t["blockTime"])
        i = int(token or 0)
        nxt = str(i + self.page) if i + self.page < len(rows) else None
        return rows[i:i + self.page], nxt

    def pools(self):
        return [c[0] for c in self.calls]


def add_pool(con, pool, created, token=None, candles=True, launchpad="pump.fun", fdv0=5e4):
    con.execute("INSERT INTO pools (pool, token, dex, launchpad, created_ts, first_seen_ts, price0, fdv0) VALUES "
                "(?,?,?,?,?,?,?,?)", (pool, token or pool + "pump", "pumpswap", launchpad, int(created),
                                      int(created) + 60, 5e-5, fdv0))
    if candles:
        con.execute("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", (pool, int(created), 1, 1, 1, 1, 1))


def one_buy(pool, created, wallet=None):
    return [buy(pool + "s", created + 5, wallet or "W" + pool, 1.0, pool=pool, mint=pool + "pump")]


ON = {"firstbuyers": True, "window30": True}


class Base(unittest.TestCase):
    def setUp(self):
        root = os.environ.get("TMPDIR") or None
        self.dir = tempfile.mkdtemp(dir=root)
        env = mock.patch.dict(os.environ, {"LONGTAIL_DIR": self.dir})   # the lock file lands here, never in the repo
        env.start()
        self.addCleanup(env.stop)
        self.path = os.path.join(self.dir, "survival.db")
        self.con = store.connect(self.path)
        self.addCleanup(self.con.close)
        self.lines = []

    def log(self, line):
        self.lines.append(line)

    def run_(self, fetch, cfg=None, modes=None, night=lambda: True, brake=lambda now: 1.0, con=None, limit=None):
        r = fb.Run(con or self.con, fetch, cfg=dict(ON, **(cfg or {})), log=self.log, night_fn=night,
                   brake_fn=brake, sleep=lambda s: None, limit=limit)
        return r, r.go(modes or fb.MODES)

    def pools(self, n, start_days=40, txs=None, gap=3600):
        """n graduations, oldest first (an hour apart, from start_days ago), each with one buy unless txs says."""
        out = {}
        for i in range(n):
            p, c = f"P{i:04d}", NOW - start_days * DAY + i * gap
            add_pool(self.con, p, c)
            out[p] = (txs or one_buy)(p, c)
        self.con.commit()
        return out

    def kv(self, key):
        return store.kv_get(self.con, key)

    def count(self, table, where="1=1"):
        return self.con.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]


# ---------- who traded ------------------------------------------------------------------------------------------------

class Attribution(unittest.TestCase):
    def test_buyer_is_the_owner_of_the_receiving_token_account_not_the_fee_payer(self):
        tx = buy("s1", 100, "Buyer1", 2.0, tokens=5000, payer=RELAY)
        self.assertEqual(fb.legs(tx, MINT, POOL), [("Buyer1", "buy", 5000.0, 2.0)])
        # the fee payer signs alone and the tokens land in another wallet's account: that wallet bought
        tx = htx("s2", 100, {"Owner2": (700.0, None), POOL: (-700.0, 0.7)}, [RELAY], new={"Owner2"})
        self.assertEqual(fb.legs(tx, MINT, POOL), [("Owner2", "buy", 700.0, 0.7)])   # SOL to the lamport
        self.assertNotIn(RELAY, {w for w, *_ in fb.legs(tx, MINT, POOL)})

    def test_sell_and_the_vault_authority_of_another_dex(self):
        tx = sell("s3", 100, "Seller", 1.5, tokens=900)
        self.assertEqual(fb.legs(tx, MINT, POOL), [("Seller", "sell", 900.0, 1.5)])
        # Raydium CPMM / Meteora: the vaults belong to an authority that does not sign, mint and SOL the other way
        tx = htx("s4", 100, {"Buyer": (300.0, None), AUTH: (-300.0, 0.3)}, ["Buyer"], new={"Buyer"})
        self.assertEqual(fb.legs(tx, MINT, "OtherPool"), [("Buyer", "buy", 300.0, 0.3)])

    def test_liquidity_failed_and_foreign_transactions_hold_no_trade(self):
        self.assertEqual(fb.legs(liquidity("m", 100, "Curve", 1e6, 80.0), MINT, POOL), [])
        self.assertEqual(fb.legs(dict(buy("f", 100, "B", 1.0), meta=dict(buy("f", 100, "B", 1.0)["meta"],
                                                                             err={"x": 1})), MINT, POOL), [])
        self.assertEqual(fb.legs(buy("o", 100, "B", 1.0, mint="OtherMint"), MINT, POOL), [])

    def test_two_buyers_in_one_transaction_share_the_pool_sol_by_tokens(self):
        tx = htx("b", 100, {"A": (300.0, None), "B": (100.0, None), POOL: (-400.0, 2.0)}, ["A", "B"],
                 new={"A", "B"})
        got = sorted(fb.legs(tx, MINT, POOL))
        self.assertEqual([(w, s, t) for w, s, t, _ in got], [("A", "buy", 300.0), ("B", "buy", 100.0)])
        self.assertAlmostEqual(got[0][3], 1.5)
        self.assertAlmostEqual(got[1][3], 0.5)

    def test_without_a_pool_sol_leg_the_traders_own_sol_change(self):
        tx = htx("n", 100, {"Buyer": (500.0, None), POOL: (-500.0, None)}, ["Buyer"], lamports={"Buyer": -0.25},
                 new={"Buyer"})
        (w, side, tokens, sol), = fb.legs(tx, MINT, POOL)
        self.assertEqual((w, side, tokens), ("Buyer", "buy", 500.0))
        self.assertAlmostEqual(sol, 0.25)

    def test_a_fee_taken_in_the_mint_is_not_a_buyer(self):
        # 10.12. (review): a platform / referral fee account (a PDA that does not sign) receives part of the tokens
        tx = htx("f1", 100, {"Buyer": (990.0, None), "FeePDA": (10.0, None), POOL: (-1000.0, 1.0)}, ["Buyer"],
                 new={"Buyer", "FeePDA"})
        self.assertEqual(fb.legs(tx, MINT, POOL), [("Buyer", "buy", 990.0, 1.0)])
        # on a sell the fee account receives tokens of the input: it did not buy
        tx = htx("f2", 100, {"Seller": (-1000.0, None), "FeePDA": (10.0, None), POOL: (990.0, -1.0)}, ["Seller"])
        self.assertEqual(fb.legs(tx, MINT, POOL), [("Seller", "sell", 1000.0, 1.0)])
        # a signer who buys for itself and a second wallet in one transaction: both bought (a bundle)
        tx = htx("f3", 100, {"Buyer": (600.0, None), "Second": (400.0, None), POOL: (-1000.0, 1.0)}, ["Buyer"],
                 new={"Buyer", "Second"})
        self.assertEqual(sorted(w for w, *_ in fb.legs(tx, MINT, POOL)), ["Buyer", "Second"])
        # several sides and no SOL of its own: a wallet that did not sign is a transfer leg
        tx = htx("f4", 100, {"A": (500.0, None), "B": (-300.0, None), "Drop": (50.0, None), POOL: (-250.0, None)},
                 ["A", "B"], lamports={"A": -0.5, "B": 0.3}, new={"A", "Drop"})
        self.assertEqual(sorted(w for w, *_ in fb.legs(tx, MINT, POOL)), ["A", "B"])

    def test_a_buyer_who_wrapped_more_sol_than_it_spent_is_a_buyer(self):
        # its WSOL account ends 0.1 up, its lamports 1.1 down: SOL went the other way from the tokens
        tx = htx("w1", 100, {"Buyer": (1000.0, 0.1), POOL: (-1000.0, 1.0)}, ["Buyer"], lamports={"Buyer": -1.1},
                 new={"Buyer"})
        self.assertEqual(fb.legs(tx, MINT, POOL), [("Buyer", "buy", 1000.0, 1.0)])
        # the migration is still no trade (the pool's tokens and SOL both go in)
        self.assertEqual(fb.legs(liquidity("m", 100, "Curve", 1e6, 80.0), MINT, POOL), [])

    def test_a_transaction_in_an_unknown_shape_is_skipped_not_fatal(self):
        bad = {"blockTime": 100, "meta": {"preTokenBalances": [{"owner": "X", "mint": MINT,
                                                                 "uiTokenAmount": "?"}]},
               "transaction": None}
        good = buy("g", 101, "B", 1.0)
        self.assertEqual([t[1] for t in fb.trades_of([bad, good], MINT, POOL, 100)], ["B"])


# ---------- one pool --------------------------------------------------------------------------------------------------

class ReadPool(unittest.TestCase):
    C = 1_000_000

    def txs(self, n_buyers, repeat=True):
        out = [liquidity("mig", self.C, "Curve", 1e6, 80.0)]
        for i in range(n_buyers):
            out.append(buy(f"b{i}", self.C + 10 + i, f"W{i:02d}", 0.1 + i / 100))
            if repeat:
                out.append(buy(f"r{i}", self.C + 10 + i, f"W{i:02d}", 5.0))      # a second buy: not a new buyer
        out.append(sell("s0", self.C + 30, "W00", 0.05))
        return out

    def test_ten_buyers_then_it_stops(self):
        f = FakeHelius({POOL: self.txs(25)}, page=12)    # 6 buyers on the first page, the 10th on the second
        r = fb.read_pool(f, "firstbuyers", POOL, MINT, self.C, 2)
        self.assertEqual((r["status"], r["n"], r["pages"], r["credits"]), ("ok", 10, 2, 20))
        self.assertEqual([row[2] for row in r["rows"]], [f"W{i:02d}" for i in range(10)])
        self.assertEqual({row[4] for row in r["rows"]}, {"buy"})
        self.assertEqual([row[1] for row in r["rows"]][:2], ["b0", "b1"])         # the first buy of each
        self.assertEqual([row[5] for row in r["rows"]], [None] * 10)               # usd unknown
        self.assertAlmostEqual(r["rows"][0][6], 0.1)                               # SOL into the pool
        f = FakeHelius({POOL: self.txs(25)}, page=100)
        r = fb.read_pool(f, "firstbuyers", POOL, MINT, self.C, 2)
        self.assertEqual((r["status"], r["n"], r["pages"], len(f.calls)), ("ok", 10, 1, 1))

    def test_empty_partial_and_fewer_than_ten(self):
        f = FakeHelius({POOL: [liquidity("mig", self.C, "Curve", 1e6, 80.0)]})
        r = fb.read_pool(f, "firstbuyers", POOL, MINT, self.C, 2)
        self.assertEqual((r["status"], r["n"], r["found"]), ("empty", 0, False))
        f = FakeHelius({POOL: self.txs(4)}, page=100)
        r = fb.read_pool(f, "firstbuyers", POOL, MINT, self.C, 2)
        self.assertEqual((r["status"], r["n"]), ("ok", 4))                          # the window ended: all of them
        f = FakeHelius({POOL: self.txs(9, repeat=False) * 1}, page=3)
        r = fb.read_pool(f, "firstbuyers", POOL, MINT, self.C, 2)
        self.assertEqual((r["status"], r["n"], r["pages"]), ("partial", 5, 2))     # the page cap came first

    def test_the_window_is_the_first_30_minutes(self):
        txs = self.txs(3) + [buy("late", self.C + fb.WINDOW_S + 5, "Late", 1.0)]
        f = FakeHelius({POOL: txs})
        r = fb.read_pool(f, "firstbuyers", POOL, MINT, self.C, 2)
        self.assertNotIn("Late", [row[2] for row in r["rows"]])


# ---------- early30 = snipers on the same trades --------------------------------------------------------------------

class GeckoAPI:
    pro = True

    def __init__(self, trades):
        self.trades, self.calls = trades, 0

    def get(self, path, **kw):
        self.calls += 1
        return {"data": [{"attributes": a} for a in self.trades], "meta": {"next_cursor": None}}


def cg_trade(tx, wallet, ts, kind, sol, usd_per_sol=150.0):
    a = {"block_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)), "kind": kind, "tx_hash": tx,
         "tx_from_address": wallet, "volume_in_usd": str(sol * usd_per_sol)}
    if kind == "buy":
        a.update(from_token_address=deep.WSOL, from_token_amount=str(sol), to_token_amount=str(sol * 1000))
    else:
        a.update(to_token_address=deep.WSOL, to_token_amount=str(sol), from_token_amount=str(sol * 1000))
    return a


class Early30(Base):
    # (tx, wallet, seconds after the graduation, side, SOL)
    TRADES = [("t01", "W1", 10, "buy", 3.0), ("t02", "W2", 20, "buy", 1.0), ("t03", "W4", 100, "buy", 2.0),
              ("t04", "W5", 200, "buy", 0.2), ("t05", "W6", 250, "buy", 0.3), ("t06", "W3", 400, "buy", 0.5),
              ("t07", "W1", 600, "sell", 2.5), ("t08", "W7", 1000, "buy", 4.0), ("t09", "W2", 1500, "sell", 0.9),
              ("t10", "W8", 1790, "buy", 0.1), ("t11", "W4", 1795, "sell", 1.0), ("t12", "W9", 2000, "buy", 7.0)]

    def test_early30_says_what_snipers_says(self):
        c = NOW - 20 * DAY
        add_pool(self.con, POOL, c, token=MINT)
        self.con.commit()
        cg = [cg_trade(tx, w, c + s, side, sol) for tx, w, s, side, sol in reversed(self.TRADES)]   # newest first
        deep.snipers(self.con, GeckoAPI(cg), POOL, keep_trades=False)
        snip = tuple(self.con.execute("SELECT n_trades, n_buyers, top5_buy_share, sold_30m_share, complete FROM "
                                      "snipers WHERE pool=?", (POOL,)).fetchone())
        hx = [liquidity("mig", c, "Curve", 1e6, 80.0)]
        hx += [(buy if side == "buy" else sell)(tx, c + s, w, sol) for tx, w, s, side, sol in self.TRADES]
        r = fb.read_pool(FakeHelius({POOL: hx}, page=4), "window30", POOL, MINT, c, 50)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(snip[4], 1)
        self.assertEqual((r["n_buys"] + r["n_sells"], r["n_buyers"]), snip[:2])
        self.assertAlmostEqual(r["top5"], snip[2])
        self.assertAlmostEqual(r["sold"], snip[3])
        self.assertEqual((r["n_buys"], r["n_sells"], r["window_s"], r["pages"]), (8, 3, fb.WINDOW_S, 3))
        # the tracker's two conditions come out the same from either source
        self.assertEqual(r["top5"] >= hkanaliza.SNIPER_CONC, snip[2] >= hkanaliza.SNIPER_CONC)
        self.assertEqual(r["sold"] >= hkanaliza.EARLY_DUMP, snip[3] >= hkanaliza.EARLY_DUMP)
        # and the first buyers of both sources are the same wallets in the same order
        g = [row[0] for row in self.con.execute("SELECT wallet FROM early_trades WHERE pool=? ORDER BY ts, wallet",
                                                (POOL,))]
        f = fb.read_pool(FakeHelius({POOL: hx}), "firstbuyers", POOL, MINT, c, 2)
        self.assertEqual([row[2] for row in f["rows"]], g)

    def test_a_window_cut_by_the_page_cap_is_partial(self):
        c = NOW - 20 * DAY
        hx = [buy(f"t{i}", c + i * 10, f"W{i}", 1.0) for i in range(12)]
        r = fb.read_pool(FakeHelius({POOL: hx}, page=2), "window30", POOL, MINT, c, 3)
        self.assertEqual((r["status"], r["pages"], r["window_s"]), ("partial", 3, 50))

    def test_a_read_that_cannot_reach_the_window_end_stops_early(self):
        # 10.12. (review): a trade every 2 seconds for 30 minutes is 90 pages of 10; the cap is 20. After the first
        # 5 minutes the pace of the latest page says so, and the read stops there instead of paying for 20 pages
        c = NOW - 20 * DAY
        hx = [buy(f"t{i}", c + 2 * i, f"W{i}", 1.0) for i in range(900)]
        f = FakeHelius({POOL: hx}, page=10)
        r = fb.read_pool(f, "window30", POOL, MINT, c, 20)
        self.assertEqual((r["status"], r["heavy"], r["pages"]), ("partial", True, 16))
        self.assertGreaterEqual(r["window_s"], fb.HEAVY_AFTER_S)

    def test_a_busy_opening_that_slows_down_is_read_to_the_end(self):
        c = NOW - 20 * DAY
        hx = [buy(f"b{i}", c + 1 + i // 10, f"B{i}", 1.0) for i in range(60)]          # 60 trades in 6 seconds
        hx += [buy(f"s{i}", c + 10 + 100 * i, f"S{i}", 1.0) for i in range(18)]      # then one every 100 s
        r = fb.read_pool(FakeHelius({POOL: hx}, page=10), "window30", POOL, MINT, c, 20)
        self.assertEqual((r["status"], r["heavy"], r["window_s"]), ("ok", False, fb.WINDOW_S))
        self.assertFalse(fb.hopeless(c, c + 5, c + 6, 3, 20))       # judged only after the first 5 minutes


# ---------- settings and caps ---------------------------------------------------------------------------------------

class Settings(unittest.TestCase):
    def test_config_can_only_lower_the_caps(self):
        s = fb.settings({"helius": {"firstbuyers": True, "window30": "true", "night_credits": 10 ** 9,
                                    "total_credits": {"firstbuyers": 10 ** 9, "window30": 1000}, "rps": 50,
                                    "fb_pages": 99, "w30_pages": 500, "sample": 10 ** 6, "calib": 10 ** 6}})
        self.assertEqual((s["firstbuyers"], s["window30"]), (True, False))      # only a JSON true
        self.assertEqual(s["night_credits"], fb.NIGHT_CREDITS)
        self.assertEqual(s["total_credits"], {"firstbuyers": 260_000, "window30": 1000})
        self.assertEqual((s["rps"], s["fb_pages"], s["sample"]), (3.0, 2, 3000))
        # 10.12. (review): the page cap of window30 and the calibration part cannot rise above the code's defaults
        self.assertEqual((s["w30_pages"], s["calib"]), (50, 100))
        s = fb.settings({"helius": {"w30_pages": 60, "calib": 300}})
        self.assertEqual((s["w30_pages"], s["calib"]), (fb.DEFAULT["w30_pages"], fb.DEFAULT["calib"]))
        s = fb.settings({"helius": {"w30_pages": 20, "calib": 10, "fb_pages": 1}})
        self.assertEqual((s["w30_pages"], s["calib"], s["fb_pages"]), (20, 10, 1))          # lowering still works
        self.assertEqual(fb.settings({})["firstbuyers"], False)

    def test_shipped_config(self):
        with open(os.path.join(os.path.dirname(fb.__file__), "config.json"), encoding="utf-8") as f:
            s = fb.settings(json.load(f))
        self.assertEqual((s["firstbuyers"], s["window30"], s["night_credits"], s["rps"]), (True, True, 240_000, 3.0))
        # 10.12. (review): with the history pilot's day cap of the same night, the plan's 250k a night
        from wallets import povijest
        self.assertEqual(fb.NIGHT_CREDITS + int(povijest.config()["kredita_dan"]), 250_000)
        self.assertEqual(s["total_credits"], {"firstbuyers": 260_000, "window30": 600_000})

    def test_the_night_job_is_scheduled(self):
        import run_sched
        job = [j for j in run_sched.JOBS if j[0] == "helius"]
        self.assertEqual(len(job), 1)
        name, fn, args = job[0]
        self.assertIs(fn, run_sched.every)
        self.assertEqual(args[0], ["run_longtail.py", "helius"])
        self.assertEqual(args[2:], (True, True))           # light (waits on the network), night only


class Caps(Base):
    def setUp(self):
        super().setUp()
        self.txs = self.pools(30)
        store.kv_set(self.con, "firstbuyers:stage", "run")      # probe and pilot behind it: only the caps here
        store.kv_set(self.con, "firstbuyers:stored", "1")

    def test_night_cap(self):
        f = FakeHelius(self.txs)
        r, out = self.run_(f, {"night_credits": 50}, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 4)      # 10 credits each; a fifth could cost 20 and 40 + 20 > 50
        self.assertIn("tonight's cap", out["firstbuyers"])
        self.assertEqual(fb.spent(self.con, night=fb.night_key()), 40)

    def test_the_night_cap_holds_for_both_modes_together(self):
        self.con.execute("INSERT INTO helius_spend VALUES (?,?,?,?,?)", (fb.night_key(), "window30", 40, 4, 4))
        self.con.commit()
        f = FakeHelius(self.txs)
        r, out = self.run_(f, {"night_credits": 50})
        self.assertEqual(f.calls, [])
        self.assertIn("tonight's cap", out["firstbuyers"])
        self.assertNotIn("window30", out)                     # the stop holds for every mode: the run ends

    def test_total_cap_per_mode_since_the_approval(self):
        # 10.12. (review): counted from the owner's approval in all; a new billing cycle does not free it again
        self.con.executemany("INSERT INTO helius_spend VALUES (?,?,?,?,?)",
                             [("2026-12-10", "firstbuyers", 10, 1, 1), ("2026-12-31", "firstbuyers", 10, 1, 1),
                              ("2026-12-09", "firstbuyers", 10 ** 6, 1, 1)])
        self.con.commit()
        f = FakeHelius(self.txs)
        r, out = self.run_(f, {"total_credits": {"firstbuyers": 60}}, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 3)       # 20 before (the night before the approval does not count) + 3 x 10;
        self.assertEqual(fb.spent(self.con, job="firstbuyers", since="2026-12-10"), 50)   # a 4th could cost 20
        self.assertIn("total cap of firstbuyers", out["firstbuyers"])
        self.assertIn("since 2026-12-10", out["firstbuyers"])
        self.assertFalse(hasattr(fb, "cycle_from"))     # no account reading can move the start

    def test_the_monthly_brake(self):
        f = FakeHelius(self.txs)
        r, out = self.run_(f, brake=lambda now: 0.0)
        self.assertEqual(f.calls, [])
        self.assertIn("brake", out["firstbuyers"])
        f = FakeHelius(self.txs)
        r, out = self.run_(f, {"night_credits": 100}, brake=lambda now: 0.5, modes=("firstbuyers",))
        self.assertEqual((r.night_cap, len(f.calls)), (50, 4))

    def test_the_brake_is_asked_again_during_a_long_run(self):
        f = FakeHelius(self.txs)
        # asked at the start, before the list and before each pool: the month reaches its brake after the 3rd read
        said = iter([1.0] * 5 + [0.0] * 99)
        with mock.patch.object(fb, "BRAKE_EVERY_S", 0):
            r, out = self.run_(f, brake=lambda now: next(said), modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 3)
        self.assertIn("brake", out["firstbuyers"])

    def test_night_window(self):
        f = FakeHelius(self.txs)
        left = iter([True] * 4 + [False] * 99)       # asked before the list, then before each pool
        r, out = self.run_(f, night=lambda: next(left), modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 3)
        self.assertIn("night window", out["firstbuyers"])
        self.assertEqual(self.count("fb_read"), 3)
        lines = []
        f = FakeHelius(self.txs)
        self.assertEqual(fb.main(con=self.con, fetch=f, night_fn=lambda: False, cfg=ON, log=lines.append,), 0)
        self.assertEqual((f.calls, len(lines)), ([], 1))
        self.assertIn("night window", lines[0])

    def test_limit_by_hand(self):
        f = FakeHelius(self.txs)
        r, out = self.run_(f, modes=("firstbuyers",), limit=2)
        self.assertEqual(len(f.calls), 2)
        self.assertIn("--limit", out["firstbuyers"])


# ---------- probe and pilot -----------------------------------------------------------------------------------------

class Pilot(Base):
    def test_probe_pilot_run_and_done(self):
        txs = self.pools(230)
        f = FakeHelius(txs)
        r, out = self.run_(f, modes=("firstbuyers",))
        asked = f.pools()
        self.assertEqual(asked[:3], ["P0000", "P0114", "P0229"])              # the oldest, the middle, the newest
        self.assertEqual(len(asked), len(set(asked)), "a pool was read twice")
        self.assertEqual(len(asked), 230)
        self.assertEqual(self.kv("firstbuyers:stage"), "run")
        self.assertEqual(json.loads(self.kv("firstbuyers:pilot"))["n"], 200)
        self.assertEqual(self.kv("firstbuyers:done"), "1")
        self.assertTrue(any("pilot passed" in x for x in self.lines))
        self.assertEqual(self.count("fb_read", "src='helius' AND status='ok' AND n=1"), 230)
        self.assertEqual(self.count("early_trades"), 230)
        self.assertEqual(fb.spent(self.con, job="firstbuyers"), 2300)
        # the pilot saw every age: the 27 graduations it left for later lie all over the list, not at its end
        later = sorted(int(p[1:]) for p in asked[203:])
        self.assertEqual(len(later), 27)
        self.assertLess(later[0], 30)
        self.assertGreater(later[-1], 200)
        self.assertEqual(fb.spread_first(list(range(1000)), 5)[:6], [0, 250, 500, 749, 999, 1])

    def test_a_pilot_that_finds_too_few_buyers_stops_the_mode(self):
        def txs(p, c):     # 2 of 5 graduations show a buyer (40 % < 85 %)
            return one_buy(p, c) if int(p[1:]) % 5 in (0, 1) else [liquidity("m" + p, c, "Curve", 1e6, 80.0,
                                                                                pool=p, mint=p + "pump")]
        t = self.pools(260, txs=txs)
        f = FakeHelius(t)
        r, out = self.run_(f, modes=("firstbuyers",))
        stop = [x for x in self.lines if "pilot STOPPED" in x]
        self.assertEqual(len(stop), 1)
        self.assertRegex(stop[0], r"pilot STOPPED after \d+ of 200 reads \(it could no longer pass\)")
        self.assertRegex(stop[0], r"[34]\d% of the graduations with a buyer")
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        # 10.12. (review): it stops at the read after which 85 % of 200 can no longer have a buyer (the 31st without
        # one), not after all 200 pilot reads; nothing is read after it
        pl = json.loads(self.kv("firstbuyers:pilot"))
        self.assertEqual(pl["n"] - pl["found"], 31)
        self.assertLess(pl["n"], 70)
        self.assertEqual(len(f.calls), 3 + pl["n"])            # 3 probe calls, the pilot reads, nothing after
        f2 = FakeHelius(t)
        r, out = self.run_(f2, modes=("firstbuyers", "window30"))
        self.assertEqual(f2.calls, [])
        self.assertIn("stopped (firstbuyers: pilot STOPPED", out["firstbuyers"])
        self.assertIn("waits for firstbuyers", out["window30"])
        lines = []
        empties = self.count("fb_read", "status='empty'")
        self.assertEqual(empties, 1 + 31)             # one probe read and the pilot's 31 found no buyer
        time.sleep(1.01)                              # the reset comes a second after those reads
        self.assertEqual(fb.main("reset:firstbuyers", con=self.con, log=lines.append), 0)
        self.assertEqual(self.kv("firstbuyers:stage"), "run")
        # 10.12. (review): the reset lets the empty reads be read once more (after the cause is fixed); here the cause
        # is not fixed, so the gate of the last reads stops the mode again after ROLL_N reads
        due = fb.fb_due(self.con, NOW)
        self.assertEqual(len(due), 260 - len(f.calls) + empties)
        f3 = FakeHelius(t)
        r, out = self.run_(f3, modes=("firstbuyers",))
        self.assertEqual(len(f3.calls), fb.ROLL_N)
        self.assertEqual(len(set(f3.pools())), fb.ROLL_N)
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        self.assertIn("last 100 reads STOPPED", self.kv("firstbuyers:stop_reason"))
        self.assertIn("stopped by its gate", out["firstbuyers"])
        # a pool read again after the reset is not read a third time
        again = {p for p in f3.pools() if p in {d[0] for d in due}}
        self.assertFalse(again & {d[0] for d in fb.fb_due(self.con, NOW)})

    def test_gate_lines(self):
        ok, line = fb.gate("firstbuyers", {"n": 200, "credits": 5200, "pages": 520, "found": 190})
        self.assertFalse(ok)
        self.assertIn("26.0 credits a graduation (limit 25)", line)
        ok, line = fb.gate("firstbuyers", {"n": 200, "credits": 2400, "pages": 240, "found": 180})
        self.assertTrue(ok)
        # 10.12. (review): 55 % with a buyer no longer passes (a graduation almost always has a buy in 30 minutes)
        self.assertFalse(fb.gate("firstbuyers", {"n": 200, "credits": 2400, "pages": 240, "found": 110})[0])
        # 90 % in all, but the oldest third of the list only 70 %: stopped (the run goes oldest first)
        p = {"n": 200, "credits": 2400, "pages": 240, "found": 180, "n0": 67, "found0": 47, "n1": 67, "found1": 67,
             "n2": 66, "found2": 66}
        ok, line = fb.gate("firstbuyers", p)
        self.assertFalse(ok)
        self.assertIn("by age third (oldest first) 70% / 100% / 100% with a buyer", line)
        self.assertTrue(fb.gate("firstbuyers", dict(p, found0=60, found=193))[0])
        self.assertTrue(fb.gate("firstbuyers", dict(p, n0=10, found0=0, found=180))[0])   # a third under 20 reads
        ok, line = fb.gate("window30", {"n": 200, "credits": 62000, "pages": 6200, "found": 200})
        self.assertFalse(ok)
        self.assertIn("31.0 pages a graduation (limit 30)", line)
        self.assertFalse(fb.gate("window30", {})[0])
        # window30: more than 10 % of the reads not to the window's end
        ok, line = fb.gate("window30", {"n": 100, "credits": 20000, "pages": 2000, "found": 100, "partial": 11})
        self.assertFalse(ok)
        self.assertIn("11% not read to the window's end (limit 10%)", line)
        self.assertTrue(fb.gate("window30", {"n": 100, "credits": 20000, "pages": 2000, "found": 100,
                                             "partial": 10})[0])

    def test_a_window30_pilot_stops_once_its_verdict_is_certain(self):
        """10.12. (review): 30 % of the sample are busy pools whose read ends 'partial' (the page cap or hopeless()).
        The gate allows 10 % of 200; the pilot stops at the 21st partial read, not after 200 paid reads."""
        c, txs = {}, {}
        for i in range(260):
            p = f"M{i:04d}"
            c[p] = int(datetime(2026, 6 + i % 4, 10, tzinfo=timezone.utc).timestamp()) + i * 3600
            add_pool(self.con, p, c[p])
            busy = int(fb._rank(p), 16) % 10 < 3
            n = 12 if busy else 2
            txs[p] = [buy(f"{p}{k}", c[p] + (1790 // n) * k, f"W{k}", 1.0, pool=p, mint=p + "pump") for k in range(n)]
        self.con.commit()
        for k, v in (("firstbuyers:stage", "run"), ("firstbuyers:done", "1"), ("window30:stage", "pilot")):
            store.kv_set(self.con, k, v)
        f = FakeHelius(txs, page=1)
        r, out = self.run_(f, {"firstbuyers": False, "sample": 250, "calib": 0, "w30_pages": 5}, modes=("window30",))
        pl = json.loads(self.kv("window30:pilot"))
        self.assertEqual(out["window30"], "stopped by its pilot (it could no longer pass)")
        self.assertEqual(self.kv("window30:stage"), "stopped")
        self.assertEqual(pl["partial"], int(fb.W30_MAX_PARTIAL * fb.PILOT_N) + 1)
        self.assertLess(pl["n"], 70)
        self.assertEqual(self.count("early30"), pl["n"])
        self.assertEqual(len({p for p, _t in f.calls}), pl["n"])       # no pool read after the stop
        self.assertRegex(self.kv("window30:stop_reason"), r"pilot STOPPED after \d+ of 200 reads .* not read to the "
                                                                  r"window's end \(limit 10%\)")
        # a verdict that can still go either way does not stop the pilot
        self.assertIsNone(fb.best_case("window30", {"n": 200, "partial": 30}))
        self.assertTrue(fb.gate("window30", fb.best_case("window30", {"n": 60, "credits": 900, "pages": 90,
                                                                      "found": 60, "partial": 20}))[0])
        self.assertFalse(fb.gate("window30", fb.best_case("window30", {"n": 60, "credits": 900, "pages": 90,
                                                                       "found": 60, "partial": 21}))[0])
        # firstbuyers: an age third is judged on its own best case; one under 20 reads may stay ungated
        p = {"n": 60, "credits": 600, "pages": 60, "found": 50, "n0": 20, "found0": 10, "n1": 19, "found1": 9}
        self.assertTrue(fb.gate("firstbuyers", fb.best_case("firstbuyers", p))[0])
        self.assertFalse(fb.gate("firstbuyers", fb.best_case("firstbuyers", dict(p, n=170, n0=80, found0=40,
                                                                                 found=160)))[0])

    def test_a_pilot_whose_oldest_third_is_unreadable_stops(self):
        def txs(p, c):     # the oldest third: 3 of 10 without a buyer; the rest all with one (90 % in all)
            i = int(p[1:])
            return [liquidity("m" + p, c, "Curve", 1e6, 80.0, pool=p, mint=p + "pump")] if i < 100 and i % 10 < 3 \
                else one_buy(p, c)
        t = self.pools(300, txs=txs)
        f = FakeHelius(t)
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        reason = self.kv("firstbuyers:stop_reason")
        self.assertIn("pilot STOPPED", reason)
        # 10.12. (review): stopped once the oldest third can no longer reach 85 %, before the newest third is gated
        self.assertRegex(reason, r"pilot STOPPED after 1\d\d of 200 reads .*by age third \(oldest first\) 7\d% / 100%")
        self.assertEqual(json.loads(self.kv("firstbuyers:pilot"))["cuts"], [NOW - 40 * DAY + 100 * 3600,
                                                                            NOW - 40 * DAY + 200 * 3600])

    def test_a_probe_that_finds_nobody_stops_before_the_pilot(self):
        t = self.pools(10, txs=lambda p, c: [liquidity("m" + p, c, "Curve", 1e6, 80.0, pool=p, mint=p + "pump")])
        f = FakeHelius(t)
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 3)
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        self.assertIn("probe STOPPED", self.kv("firstbuyers:stop_reason"))

    def test_a_probe_that_cannot_reach_helius_tries_again_later(self):
        t = self.pools(10)
        f = FakeHelius(t, fail=lambda pool, n: urllib.error.URLError("down"))
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 1)
        self.assertIsNone(self.kv("firstbuyers:stage"))
        self.assertEqual(out["firstbuyers"], "probe could not reach Helius")

    def test_one_transient_error_answer_in_the_probe_takes_the_next_pool(self):
        # 10.12. (review): one "node behind" on night 1 no longer stalls the mode until a reset
        t = self.pools(10)
        f = FakeHelius(t, fail=lambda pool, n: fb.AnswerError("internal", code=-32603) if n == 2 else None)
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertTrue(any("probe passed (3 of 3" in x for x in self.lines))
        self.assertEqual(len(set(f.pools()[:4])), 4)          # the oldest, the middle, the newest, then one more
        self.assertEqual(self.kv("firstbuyers:stage"), "pilot")
        self.assertEqual(len(f.calls), 4 + 7)                 # the pilot reads the other 7, the failed one too
        self.assertEqual(self.count("fb_read", "status='ok'"), 10)

    def test_two_error_answers_or_a_definitive_one_stop_the_probe(self):
        t = self.pools(10)
        f = FakeHelius(t, fail=lambda pool, n: fb.AnswerError("internal", code=-32603) if n in (1, 3) else None)
        self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 3)
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        self.assertIn("2 answered with an error (transient)", self.kv("firstbuyers:stop_reason"))
        Base.setUp(self)
        t = self.pools(10)
        f = FakeHelius(t, fail=lambda pool, n: fb.AnswerError("method not found", code=-32601) if n == 1 else None)
        self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 1)
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        self.assertIn("(definitive)", self.kv("firstbuyers:stop_reason"))

    def test_a_probe_with_only_a_transient_answer_tries_again_later(self):
        t = self.pools(1)
        f = FakeHelius(t, fail=lambda pool, n: fb.AnswerError("internal", code=-32603))
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 1)
        self.assertIsNone(self.kv("firstbuyers:stage"))
        self.assertIn("tried again at the next run", out["firstbuyers"])

    def test_the_gate_of_the_last_reads_stops_a_run_that_drifts(self):
        def txs(p, c):     # from the 40th graduation on, half of them without a buyer
            i = int(p[1:])
            return [liquidity("m" + p, c, "Curve", 1e6, 80.0, pool=p, mint=p + "pump")] if i >= 40 and i % 2 \
                else one_buy(p, c)
        t = self.pools(120, txs=txs)
        store.kv_set(self.con, "firstbuyers:stage", "run")
        store.kv_set(self.con, "firstbuyers:stored", "1")
        with mock.patch.object(fb, "ROLL_N", 50):
            f = FakeHelius(t)
            r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")
        self.assertIn("last 50 reads STOPPED", self.kv("firstbuyers:stop_reason"))
        self.assertLess(len(f.calls), 120)
        self.assertEqual(out["firstbuyers"], "stopped by its gate on the last reads")


# ---------- window30 ------------------------------------------------------------------------------------------------

class Window30(Base):
    CALIB = ("K0", "K1", "K2", "K3", "K4")

    def setUp(self):
        super().setUp()
        self.c = {}
        for m in range(4):                         # four months (June to September 2026), 5 / 10 / 20 / 40 graduations
            for i in range(5 * 2 ** m):
                p = f"M{m}{i:03d}"
                self.c[p] = int(datetime(2026, 6 + m, 10, tzinfo=timezone.utc).timestamp()) + i * 3600
                add_pool(self.con, p, self.c[p])
        for i, p in enumerate(self.CALIB):         # complete CoinGecko sniper reads: the calibration part
            self.c[p] = int(datetime(2026, 7, 20, tzinfo=timezone.utc).timestamp()) + i * 3600
            add_pool(self.con, p, self.c[p])
            self.con.execute("INSERT INTO snipers (pool, n_trades, complete) VALUES (?, 4, 1)", (p,))
        self.con.commit()

    def test_waits_for_firstbuyers(self):
        f = FakeHelius({})
        r, out = self.run_(f, {"firstbuyers": False}, modes=("firstbuyers", "window30"))
        self.assertEqual((out["window30"], f.calls), ("waits for firstbuyers (its pilot and its list)", []))
        store.kv_set(self.con, "firstbuyers:stage", "run")       # pilot passed, list not done yet
        r, out = self.run_(f, {"firstbuyers": False}, modes=("window30",))
        self.assertIn("waits", out["window30"])
        self.assertEqual(self.count("early30_sample"), 0)

    def test_sample_is_spread_over_months_frozen_and_deterministic(self):
        cfg = fb.conf({"sample": 22, "calib": 2})
        self.assertEqual(fb.ensure_sample(self.con, NOW, cfg, log=lambda *_: None), 22)
        by = dict(self.con.execute("SELECT month || part, COUNT(*) FROM early30_sample GROUP BY month, part"))
        months = sorted(m for m in by if m.endswith("month"))
        self.assertEqual(sorted(by[m] for m in months), [5, 5, 5, 5])      # 20 over 4 months, the small one full
        self.assertEqual(sum(v for k, v in by.items() if k.endswith("calib")), 2)
        calib = {r[0] for r in self.con.execute("SELECT pool FROM early30_sample WHERE part='calib'")}
        self.assertLessEqual(calib, set(self.CALIB))
        first = sorted(r[0] for r in self.con.execute("SELECT pool FROM early30_sample"))
        add_pool(self.con, "M3999", NOW - 10 * DAY)
        self.con.commit()
        self.assertEqual(fb.ensure_sample(self.con, NOW, fb.conf({"sample": 3000}), log=lambda *_: None), 22)
        self.assertEqual(sorted(r[0] for r in self.con.execute("SELECT pool FROM early30_sample")), first)
        other = store.connect(os.path.join(self.dir, "other.db"))      # another copy, built in another order
        self.addCleanup(other.close)
        for p, c in reversed(list(self.c.items())):
            add_pool(other, p, c)
        for p in self.CALIB:
            other.execute("INSERT INTO snipers (pool, n_trades, complete) VALUES (?, 4, 1)", (p,))
        fb.ensure_sample(other, NOW, cfg, log=lambda *_: None)
        self.assertEqual(sorted(r[0] for r in other.execute("SELECT pool FROM early30_sample")), first)

    def test_spread(self):
        self.assertEqual(fb.spread({"a": [1, 2], "b": [3, 4, 5, 6], "c": [7, 8, 9, 10]}, 8), [1, 2, 3, 4, 5, 7, 8, 9])
        self.assertEqual(fb.spread({"a": [1]}, 5), [1])
        self.assertEqual(fb.spread({}, 5), [])

    def test_reads_the_sample_after_firstbuyers(self):
        store.kv_set(self.con, "firstbuyers:stage", "run")
        store.kv_set(self.con, "firstbuyers:done", "1")
        txs = {p: [buy(p + str(i), c + 10 * i, f"W{i}", 1.0, pool=p, mint=p + "pump") for i in range(5)]
               + [sell(p + "s", c + 400, "W0", 0.5, pool=p, mint=p + "pump")] for p, c in self.c.items()}
        f = FakeHelius(txs, page=2)
        r, out = self.run_(f, {"firstbuyers": False, "sample": 30, "calib": 3}, modes=("window30",))
        self.assertEqual(self.kv("window30:stage"), "run")            # judged on what it read (>= 20)
        self.assertEqual(self.count("early30", "status='ok'"), 30)
        row = self.con.execute("SELECT * FROM early30 LIMIT 1").fetchone()
        self.assertEqual((row["src"], row["n_buys"], row["n_sells"], row["n_buyers"], row["pages"], row["credits"],
                          row["window_s"]), ("helius", 5, 1, 5, 3, 30, fb.WINDOW_S))
        self.assertAlmostEqual(row["sold30_share"], 0.2)
        self.assertEqual(set(f.scripts), {None})        # Run alone: main() names the job (see Main)

    def test_too_many_pages_stop_window30(self):
        store.kv_set(self.con, "firstbuyers:stage", "run")
        store.kv_set(self.con, "firstbuyers:done", "1")
        txs = {p: [buy(p + str(i), c + 10 * i, f"W{i}", 1.0, pool=p, mint=p + "pump") for i in range(40)]
               for p, c in self.c.items()}
        f = FakeHelius(txs, page=1)
        r, out = self.run_(f, {"firstbuyers": False, "sample": 25, "calib": 0}, modes=("window30",))
        self.assertEqual(self.kv("window30:stage"), "stopped")
        self.assertIn("pages a graduation (limit 30)", self.kv("window30:stop_reason"))


# ---------- restarts, locks, errors ---------------------------------------------------------------------------------

class Resume(Base):
    def test_a_restart_goes_on_where_it_stopped(self):
        txs = self.pools(12)
        store.kv_set(self.con, "firstbuyers:stage", "run")
        f1 = FakeHelius(txs)
        self.run_(f1, modes=("firstbuyers",), limit=5)
        con2 = store.connect(self.path)        # a new process
        self.addCleanup(con2.close)
        f2 = FakeHelius(txs)
        self.run_(f2, modes=("firstbuyers",), con=con2)
        self.assertEqual(set(f1.pools()) & set(f2.pools()), set())
        self.assertEqual(len(f1.pools()) + len(f2.pools()), 12)
        self.assertEqual(fb.spent(self.con, job="firstbuyers"), 120)
        f3 = FakeHelius(txs)
        r, out = self.run_(f3, modes=("firstbuyers",), con=con2)
        self.assertEqual((f3.calls, out["firstbuyers"]), ([], "nothing due"))

    def test_mark_stored_once(self):
        c = NOW - 30 * DAY
        for p in ("A", "B", "C", "D"):
            add_pool(self.con, p, c)
        self.con.executemany("INSERT INTO snipers (pool, n_trades, complete) VALUES (?,?,?)",
                             [("A", 30, 1), ("B", 0, 1), ("C", 5, 1), ("D", 8, 0)])
        self.con.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)",
                             [("A", f"t{i}", f"W{i}", c + i, "buy", 1.0, None, 1.0) for i in range(12)]
                             + [("D", "d1", "WD", c + 900, "buy", 1.0, None, 1.0)])
        self.con.commit()
        with mock.patch.object(fb, "RANGE_ROWS", 5):
            self.assertEqual(fb.mark_stored(self.con, NOW, log=self.log), 2)
        got = {r[0]: tuple(r)[1:4] for r in self.con.execute("SELECT * FROM fb_read")}
        self.assertEqual(got, {"A": ("gecko", "ok", 10), "B": ("gecko", "empty", 0)})
        self.assertEqual(fb.mark_stored(self.con, NOW, log=self.log), 0)
        self.assertEqual([p for p, *_ in fb.fb_due(self.con, NOW)], ["C", "D"])

    def test_what_is_due(self):
        c = NOW - 30 * DAY
        add_pool(self.con, "OLD", c - 100)
        add_pool(self.con, "NEW", c)
        add_pool(self.con, "YOUNG", NOW - 3600)                         # left to the live CoinGecko read
        add_pool(self.con, "BARE", c, candles=False)                    # no candles, no readings: not counted
        add_pool(self.con, "SECOND", c + 50, token="OLDpump")           # not its token's first pool
        add_pool(self.con, "NOPAD", c, launchpad="")                    # not a launchpad graduation
        add_pool(self.con, "SEEN", c)
        self.con.execute("INSERT INTO fb_read VALUES ('SEEN', 'gecko', 'ok', 3, 1, 0, 1)")
        # 10.12. (review): only graduation-sized pools (lt2.fates: 20k-500k $ FDV, price0 x 1e9 without an fdv0)
        add_pool(self.con, "DUST", c, fdv0=5000)
        add_pool(self.con, "HUGE", c, fdv0=2e6)
        add_pool(self.con, "NOFDV", c + 1, fdv0=None)                    # price0 5e-5 x 1e9 = 50k $: counted
        add_pool(self.con, "DUSTFIRST", c - 200, token="LATEpump", fdv0=1000)
        add_pool(self.con, "LATE", c + 2, token="LATEpump")             # its token's first graduation-sized pool
        self.con.commit()
        self.assertEqual([p for p, *_ in fb.fb_due(self.con, NOW)], ["OLD", "NEW", "NOFDV", "LATE"])

    def test_the_gecko_read_does_not_overwrite_helius(self):
        c = NOW - 20 * DAY
        add_pool(self.con, POOL, c, token=MINT)
        self.con.execute("INSERT INTO fb_read VALUES (?, 'helius', 'ok', 10, 1, 10, 1)", (POOL,))
        self.con.commit()
        deep.snipers(self.con, GeckoAPI([cg_trade("t1", "W1", c + 5, "buy", 1.0)]), POOL, keep_trades=False)
        self.assertEqual(tuple(self.con.execute("SELECT src, n FROM fb_read").fetchone()), ("helius", 10))
        self.assertEqual(self.count("early_trades"), 0)

    def test_a_locked_file_keeps_the_write_for_later(self):
        self.con.execute("PRAGMA busy_timeout = 20")
        other = sqlite3.connect(self.path, timeout=0.02)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        other.execute("INSERT INTO kv VALUES ('other', '1')")
        w = fb.Writer(self.con, log=self.log, sleep=lambda s: None)
        r = {"pool": "X", "rows": [("X", "t", "W", 1, "buy", None, 1.0, 1.0)], "status": "ok", "n": 1, "pages": 1,
             "credits": 10}
        self.assertFalse(w.put(fb._store_fn("firstbuyers", r, "2026-12-11", NOW, None)))
        self.assertEqual(len(w.pending), 1)
        self.assertEqual(len([x for x in self.lines if "busy" in x]), 1)
        self.assertFalse(w.close())                     # still locked after every try: said, nothing lost silently
        other.commit()
        self.assertTrue(w.put(lambda con: con.execute("INSERT INTO kv VALUES ('after', '1')")))
        self.assertEqual((self.count("fb_read"), self.count("early_trades"), self.count("kv", "key='after'")),
                         (1, 1, 1))
        self.assertEqual(fb.spent(self.con, night="2026-12-11"), 10)


class Errors(Base):
    def setUp(self):
        super().setUp()
        self.txs = self.pools(8)
        store.kv_set(self.con, "firstbuyers:stage", "run")
        store.kv_set(self.con, "firstbuyers:stored", "1")

    def test_error_answers_before_any_read_stop_the_mode(self):
        f = FakeHelius(self.txs, fail=lambda pool, n: fb.AnswerError("method not found"))
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), fb.ERR_RUN)
        self.assertEqual(self.kv("firstbuyers:stage"), "stopped")

    def test_transport_errors_end_the_run_only(self):
        f = FakeHelius(self.txs, fail=lambda pool, n: urllib.error.URLError("timeout"))
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), fb.ERR_RUN)
        self.assertEqual(self.kv("firstbuyers:stage"), "run")
        self.assertIn("tried again at the next run", out["firstbuyers"])

    def test_one_bad_pool_is_marked_and_the_rest_read(self):
        f = FakeHelius(self.txs, fail=lambda pool, n: fb.AnswerError("bad") if pool == "P0001" else None)
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(self.con.execute("SELECT status FROM fb_read WHERE pool='P0001'").fetchone()[0], "error")
        self.assertEqual(self.count("fb_read", "status='ok'"), 7)

    def test_an_error_answer_counts_against_the_caps_as_the_meter_counts_it(self):
        """10.12. (review): the usage meter books an HTTP 200 error answer as an empty page (10 credits); the job's own
        ledger (helius_spend, which the caps read) counts it the same."""
        f = FakeHelius(self.txs, fail=lambda pool, n: fb.AnswerError("bad") if pool == "P0001" else None)
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), 8)
        self.assertEqual(fb.spent(self.con, job="firstbuyers"), 8 * 10)     # 7 one-page reads and the error answer
        self.assertEqual((r.used_night, r.used_total["firstbuyers"]), (80, 80))
        from usage import meter
        body = json.dumps({"method": "getTransactionsForAddress", "params": ["x", {"transactionDetails": "full"}]})
        self.assertEqual(meter.helius_cost("https://mainnet.helius-rpc.com/?api-key=k", body,
                                           {"jsonrpc": "2.0", "error": {"code": -32603}})[1], fb.credits_for(0))

    def test_transient_error_answers_do_not_stop_the_mode(self):
        # 10.12. (review): "node behind" / internal error codes are not a verdict on the method
        f = FakeHelius(self.txs, fail=lambda pool, n: fb.AnswerError("node is behind", code=-32005))
        r, out = self.run_(f, modes=("firstbuyers",))
        self.assertEqual(len(f.calls), fb.ERR_RUN)
        self.assertEqual(self.kv("firstbuyers:stage"), "run")
        self.assertIn("tried again at the next run", out["firstbuyers"])
        self.assertEqual(self.count("fb_read"), 0)

    def test_error_kinds(self):
        self.assertEqual(fb.error_kind(fb.AnswerError("x", code=-32603)), "transient")
        self.assertEqual(fb.error_kind(fb.AnswerError("x", code=-32601)), "answer")
        self.assertEqual(fb.error_kind(fb.AnswerError("x", code=-32602)), "answer")
        self.assertEqual(fb.error_kind(fb.AnswerError("method not available on your plan", code=-32000)), "answer")
        self.assertEqual(fb.error_kind(fb.AnswerError("no code")), "answer")
        self.assertEqual(fb.error_kind(fb.AnswerError("Internal error, no explanation", code=-32603)), "transient")
        http = urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
        self.assertEqual(fb.error_kind(http), "answer")
        self.assertEqual(fb.error_kind(urllib.error.HTTPError("u", 503, "x", {}, None)), "transient")
        self.assertEqual(fb.error_kind(urllib.error.URLError("down")), "transient")
        self.assertIsNone(fb.error_kind(KeyError("bug")))

    def test_a_pool_that_keeps_failing_gets_error_and_window30_can_start(self):
        # 10.12. (review): one pool whose reads never get an answer used to keep the list open for ever
        bad = lambda pool, n: urllib.error.URLError("timeout") if pool == "P0003" else None
        outs = []
        for night in range(fb.POOL_TRIES):
            f = FakeHelius(self.txs, fail=bad)
            r, out = self.run_(f, cfg={"sample": 5, "calib": 0})
            outs.append(out)
            self.assertIn("P0003", f.pools())
        self.assertEqual(outs[0]["window30"], "waits for firstbuyers (its pilot and its list)")
        self.assertEqual(self.con.execute("SELECT status FROM fb_read WHERE pool='P0003'").fetchone()[0], "error")
        self.assertEqual(self.kv("firstbuyers:done"), "1")
        self.assertNotIn("waits", outs[-1]["window30"])
        self.assertEqual(json.loads(self.kv("firstbuyers:fails")), {})
        f = FakeHelius(self.txs, fail=bad)
        self.run_(f, modes=("firstbuyers",))
        self.assertNotIn("P0003", f.pools())                  # never asked again

    def test_a_failure_during_an_outage_is_not_counted_against_the_pool(self):
        f = FakeHelius(self.txs, fail=lambda pool, n: urllib.error.URLError("down"))
        for night in range(fb.POOL_TRIES + 1):
            self.run_(f, modes=("firstbuyers",))
        self.assertEqual(self.count("fb_read"), 0)
        self.assertEqual(json.loads(self.kv("firstbuyers:fails") or "{}"), {})

    def test_a_pool_that_failed_once_and_then_answers_is_forgotten(self):
        state = {"n": 0}

        def flaky(pool, n):
            if pool == "P0002" and state["n"] == 0:
                return urllib.error.URLError("once")
            return None
        self.run_(FakeHelius(self.txs, fail=flaky), modes=("firstbuyers",), limit=4)
        self.assertEqual(json.loads(self.kv("firstbuyers:fails")), {"P0002": 1})
        state["n"] = 1
        self.run_(FakeHelius(self.txs, fail=flaky), modes=("firstbuyers",))
        self.assertEqual(json.loads(self.kv("firstbuyers:fails")), {})
        self.assertEqual(self.con.execute("SELECT status FROM fb_read WHERE pool='P0002'").fetchone()[0], "ok")

    def test_a_read_that_failed_half_way_still_counts_its_paid_pages(self):
        p = "P0000"
        self.txs[p] = [buy(f"{p}{i}", NOW - 40 * DAY + i, f"V{i}", 1.0, pool=p, mint=p + "pump") for i in range(3)]
        f = FakeHelius(self.txs, page=1,
                       fail=lambda pool, n: urllib.error.URLError("cut") if pool == p and n == 2 else None)
        r, out = self.run_(f, modes=("firstbuyers",), limit=1)
        self.assertEqual(self.count("fb_read", "pool='P0000'"), 0)
        self.assertEqual(fb.spent(self.con, job="firstbuyers"), 10 + 10)      # the cut read's page, then P0001


# ---------- the command and the Helius client ----------------------------------------------------------------------

class Main(Base):
    def test_each_mode_is_metered_under_its_own_name_and_the_lock_holds(self):
        txs = self.pools(5)
        store.kv_set(self.con, "firstbuyers:stage", "run")
        store.kv_set(self.con, "firstbuyers:done", "1")
        lines = []
        f = FakeHelius(txs)
        from usage import meter
        with mock.patch.object(meter, "flush"):
            code = fb.main(con=self.con, fetch=f, night_fn=lambda: True, cfg=dict(ON, sample=5, calib=0),
                           log=lines.append, brake_fn=lambda now: 1.0, sleep=lambda s: None)
        self.assertEqual(code, 0)
        self.assertEqual(set(f.scripts), {"firstbuyers", "window30"})
        self.assertTrue(any(x.startswith("helius firstbuyers: 5 graduations read, 50 credits") for x in lines))
        self.assertTrue(any(x.startswith("helius window30:") for x in lines))
        # a second process while the first holds the lock: it ends at once
        with open(fb.lock_path(), "a+") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lines, f = [], FakeHelius(txs)
            fb.main("firstbuyers", con=self.con, fetch=f, night_fn=lambda: True, cfg=ON, log=lines.append)
            self.assertEqual(f.calls, [])
            self.assertIn("another run holds the lock", lines[-1])
        self.assertTrue(os.path.dirname(fb.lock_path()).startswith(self.dir))

    def test_idle_night_and_status(self):
        lines = []
        f = FakeHelius({})
        fb.main(con=self.con, fetch=f, night_fn=lambda: True, cfg=ON, log=lines.append,
                brake_fn=lambda now: 1.0)
        self.assertEqual(self.kv("helius:idle"), fb.night_key())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(fb.main("status", con=self.con, cfg=ON), 0)
        st = json.loads(out.getvalue())
        self.assertEqual((st["night_cap"], st["firstbuyers"]["on"], st["since"]), (240_000, True, "2026-12-10"))
        self.assertEqual(fb.main("reset", con=self.con, log=lines.append), 2)
        self.assertEqual(fb.main("nonsense", con=self.con, log=lines.append), 2)

    def test_without_a_key_nothing_is_read(self):
        lines = []
        with mock.patch.dict(os.environ, {"HELIUS_API_KEY": ""}):
            self.assertEqual(fb.main(con=self.con, night_fn=lambda: True, cfg=ON, log=lines.append), 0)
            fb.main(con=self.con, night_fn=lambda: True, cfg=ON, log=lines.append)
        self.assertEqual(len([x for x in lines if "no HELIUS_API_KEY" in x]), 1)      # once a night


class Client(unittest.TestCase):
    def test_pages_go_through_the_limiter_and_never_the_disk_cache(self):
        from wallets import rpc
        sent = []

        def send(req):
            sent.append(req)
            return {"jsonrpc": "2.0", "result": {"data": [buy("s", 101, "B", 1.0)], "paginationToken": "next1"}}
        with mock.patch.object(rpc, "_send", send), \
                mock.patch.object(rpc, "_rpc", side_effect=AssertionError("the disk cache was used")), \
                mock.patch.dict(os.environ, {"HELIUS_API_KEY": "k123"}):
            h = fb.Helius(rps=3)
            data, token = h(POOL, 99, 1899, token="tok0")
        self.assertEqual((len(data), token, h.calls, h.limit.rps), (1, "next1", 1, 3.0))
        body = json.loads(sent[0].data)
        self.assertEqual(body["method"], "getTransactionsForAddress")
        self.assertEqual(body["params"][0], POOL)
        opts = body["params"][1]
        self.assertEqual((opts["sortOrder"], opts["limit"], opts["transactionDetails"], opts["paginationToken"]),
                         ("asc", 100, "full", "tok0"))
        self.assertEqual(opts["filters"]["blockTime"], {"gt": 99, "lte": 1899})
        self.assertIn("api-key=k123", sent[0].full_url)
        # 10.12. (review): the key and the URL are built in wallets/rpc only (rpc.post), never in this module
        src = open(fb.__file__, encoding="utf-8").read()
        self.assertNotIn("api-key", src)
        self.assertNotIn('os.environ.get("HELIUS_API_KEY")', src)
        with mock.patch.dict(os.environ, {"HELIUS_API_KEY": ""}):
            self.assertFalse(fb.Helius.has_key())
            with self.assertRaises(RuntimeError):
                rpc.post("getTransactionsForAddress", [POOL, {}])
        with mock.patch.dict(os.environ, {"HELIUS_API_KEY": "k123"}):
            self.assertTrue(fb.Helius.has_key())
        with mock.patch.object(rpc, "_send", lambda req: {"error": {"code": -32601, "message": "nope"}}), \
                mock.patch.dict(os.environ, {"HELIUS_API_KEY": "k123"}):
            with self.assertRaises(fb.AnswerError) as e:
                fb.Helius()(POOL, 1, 2)
        self.assertEqual((e.exception.code, fb.error_kind(e.exception)), (-32601, "answer"))
        with mock.patch.object(rpc, "_send", lambda req: {"error": {"code": -32603, "message": "internal"}}), \
                mock.patch.dict(os.environ, {"HELIUS_API_KEY": "k123"}):
            with self.assertRaises(fb.AnswerError) as e:
                fb.Helius()(POOL, 1, 2)
        self.assertEqual(fb.error_kind(e.exception), "transient")

    def test_credits(self):
        self.assertEqual([fb.credits_for(n) for n in (0, 1, 100, 101)], [10, 10, 10, 20])
        from usage import meter
        body = json.dumps({"method": "getTransactionsForAddress", "params": ["x", {"transactionDetails": "full"}]})
        self.assertEqual(meter.helius_cost("https://mainnet.helius-rpc.com/?api-key=k", body,
                                           {"result": {"data": [{}] * 100}}), ("getTransactionsForAddress", 10))


if __name__ == "__main__":
    unittest.main()
