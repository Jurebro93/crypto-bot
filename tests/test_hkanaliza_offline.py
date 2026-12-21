"""Hackathon analysis (longtail/hkanaliza.py) and its free DexScreener collector (longtail/dexsnap.py), 9.12.2026.

Offline: synthetic SQLite databases in a temp dir, a fake DexScreener client, no network. Covers point in time (a
call, a wallet buy or a paid order after the entry is ignored; a first buyer's record counts only tokens finished
before the entry), Wilson numbers, held / not held, winner selection and lookalikes, the cache round trip, missing
databases (a valid dict with what there is), the collector (snapshots at 30 min / 2 h, the order backfill, polite
spacing, failures) and the contract shape (SAMPLE).

make_dbs() is also the generator of the production-size synthetic database used to time compute() (n_pools=12000).
"""
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import dexsnap, hkanaliza as K, lt2, pumpcurve, store  # noqa: E402

H, DAY = 3600, 86400
NOW = 1796900000          # 2026-12-09
END = NOW - 2 * DAY       # the newest hourly candle of the fixture


def _addr(rng, curve=True, suffix=""):
    """A made-up base58 address (32 random bytes); curve=True: an ordinary key (listable), never a real account."""
    while True:
        raw = bytes(rng.getrandbits(8) for _ in range(32))
        if not curve or pumpcurve.on_curve(raw):
            a = pumpcurve.b58encode(raw)
            return (a[:-len(suffix)] + suffix) if suffix else a


def make_dbs(d, n_pools=400, seed=7, days=120, trades_per_pool=40, n_wallets=3000, calls=True, wallets=True,
             mentions=True, dex=True, tool=True, bond=True):
    """Synthetic databases in folder d. A planted signal: tokens with an influencer call in their first hours (40 %)
    go 2x before halving far more often, in every month. Returns the paths and the facts the tests check."""
    rng = random.Random(seed)
    paths = {"survival": os.path.join(d, "survival.db"), "kol": os.path.join(d, "kol.db"),
             "wallets": os.path.join(d, "wallets.db"), "hype": os.path.join(d, "hype.db"),
             "paper": os.path.join(d, "paper.db"), "proposals": os.path.join(d, "proposals.db"),
             "bond": os.path.join(d, "bond_model.db"), "dex": os.path.join(d, dexsnap.DB_NAME)}
    con = store.connect(paths["survival"])
    good_wallets = [_addr(rng) for _ in range(30)]
    crowd = [_addr(rng) for _ in range(n_wallets)]
    creators = [_addr(rng) for _ in range(max(5, n_pools // 4))]
    start = END - days * DAY - 8 * DAY
    facts = {"called": set(), "pools": []}
    pools, candles, obs, sn, et, hold, cr, trend = [], [], [], [], [], [], [], []
    call_rows, mention_rows, wtrades, dex_rows = [], [], [], []
    for i in range(n_pools):
        pool, tok = _addr(rng, curve=False), _addr(rng, curve=False, suffix="pump")
        created = start + int(i * (days * DAY) / n_pools) + rng.randint(0, 3000)
        called = rng.random() < 0.4
        winner = rng.random() < (0.7 if called else 0.15)
        p0 = 6e-5
        pools.append((pool, tok, f"T{i} / SOL", "pumpswap", created, created + 60, p0, p0 * 1e9,
                      rng.uniform(8000, 40000), None, 0, 0, None, None, None, None, None, "pump.fun"))
        # hourly path: winners climb to 3-5x in the first two days; losers fade; some die (stop trading)
        h0 = created - created % H
        price, peak_at = p0, rng.randint(8, 48)
        target = rng.uniform(3, 5) if winner else rng.uniform(0.3, 1.4)
        die_at = rng.randint(10, 120) if (not winner and rng.random() < 0.5) else None
        for k in range(169):
            ts = h0 + k * H
            if ts + H > END:
                break
            if k <= peak_at:
                price = p0 * (1 + (target - 1) * k / peak_at) * rng.uniform(0.95, 1.05)
            else:
                price *= rng.uniform(0.93, 1.03)
            if die_at is not None and k >= die_at:
                price = p0 * 0.05
                candles.append((pool, ts, price, price, price, price, 100.0))
                break
            candles.append((pool, ts, price, price * 1.02, price * 0.98, price, rng.uniform(4000, 60000)))
        if h0 + 169 * H <= END:
            candles.append((pool, -1, None, None, None, None, None))
        obs.append((pool, created + 600, 0.17, p0, p0 * 1e9, 20000, 1000, 5000, 10, 50))
        sn.append((pool, 100, 40, 3000, rng.uniform(0.2, 0.8), rng.uniform(0.1, 0.9), 1))
        buyers = []
        if winner:
            buyers += rng.sample(good_wallets, 2)
        buyers += rng.sample(crowd, max(0, trades_per_pool - len(buyers)))
        for j, w in enumerate(buyers):
            et.append((pool, f"tx{i}_{j}", w, created + 5 + j * 20, "buy" if j % 4 else "sell", 50.0, 0.3, 1000.0))
        hold.append((pool, 200, int(200 * rng.uniform(1.0, 2.2)), 600, 900))
        cr.append((tok, "curve", rng.choice(creators), 0, created))
        if rng.random() < 0.1:
            trend.append((created + 2 * H, "pools", rng.randint(1, 20), pool, tok, "T", 1e5))
        if called:
            facts["called"].add(tok)
            call_rows.append((f"tw{i}", tok, f"caller{rng.randint(1, 30)}", created + rng.randint(1800, 3 * H),
                              "call", 90000.0, 1.5 if winner else 0.2, "kol_timeline"))
        else:   # a call AFTER the 6 h entry: must not count for entries before it
            if rng.random() < 0.5:
                call_rows.append((f"tw{i}", tok, "latecaller", created + 30 * H, "call", 400000.0, 0.1,
                                  "kol_timeline"))
            elif winner:   # found by a search for a token that pumped: never a call condition (9.12. review)
                call_rows.append((f"tw{i}", tok, "searched", created + H, "call", 80000.0, 1.5, "kol_search"))
        if rng.random() < 0.3:
            mention_rows.append((created + rng.randint(60, 4 * H), "x_user", tok))
        if rng.random() < 0.2:
            wtrades.append((good_wallets[0], f"sig{i}", created + 2400, tok, 1e6, -0.5, "buy"))
        if dex:
            orders = ([{"type": "tokenProfile", "status": "approved", "paymentTimestamp": (created + 1200) * 1000}]
                      if rng.random() < 0.3 else [])
            dex_rows.append((tok, NOW - DAY, created, "ok", 0, json.dumps(orders), "[]"))
        facts["pools"].append((pool, tok, created, called, winner))
    con.executemany("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                    "mint_auth, freeze_auth, pool_pct, top10_pct, holders_src, last_ts, dead_ts, launchpad) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", pools)
    con.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", candles)
    con.executemany("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?)", obs)
    con.executemany("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)", sn)
    con.executemany("INSERT INTO early_trades VALUES (?,?,?,?,?,?,?,?)", et)
    con.executemany("INSERT INTO holders VALUES (?,?,?,?,?)", hold)
    con.executemany("INSERT INTO creators VALUES (?,?,?,?,?)", cr)
    con.executemany("INSERT OR IGNORE INTO trending VALUES (?,?,?,?,?,?,?)", trend)
    con.commit()
    con.close()
    if calls:
        k = sqlite3.connect(paths["kol"])
        k.execute("CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, kind TEXT, mcap0 REAL, "
                  "max24 REAL, bad TEXT, source TEXT)")
        k.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind, mcap0, max24, source) "
                      "VALUES (?,?,?,?,?,?,?,?)", call_rows)
        k.execute("CREATE INDEX calls_handle ON calls (handle, ts)")
        k.commit()
        k.close()
    if wallets:
        w = sqlite3.connect(paths["wallets"])
        w.execute("CREATE TABLE wallet_pnl (wallet TEXT, ts INTEGER, realized_sol REAL, unrealized_sol REAL, "
                  "win_rate REAL, closed INTEGER, score REAL, copy_score REAL)")
        w.execute("CREATE TABLE wallet_trades (wallet TEXT, sig TEXT, ts INTEGER, mint TEXT, tokens REAL, sol REAL, "
                  "kind TEXT)")
        # re-scored daily while it is followed (9.12. second review: a trade counts while the latest score is fresh)
        w.executemany("INSERT INTO wallet_pnl VALUES (?,?,0,0,0,0,80,70)",
                      [(good_wallets[0], start - DAY + k * DAY) for k in range(days + 12)])
        w.executemany("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", wtrades)
        w.commit()
        w.close()
    if mentions:
        h = sqlite3.connect(paths["hype"])
        h.execute("CREATE TABLE kol_mentions (ts INTEGER, handle TEXT, ca TEXT, tickers TEXT, text TEXT)")
        h.executemany("INSERT INTO kol_mentions (ts, handle, ca) VALUES (?,?,?)", mention_rows)
        h.execute("CREATE TABLE tg_mentions (channel TEXT, post TEXT, time TEXT, ca TEXT, tickers TEXT)")
        h.commit()
        h.close()
    if dex:
        x = dexsnap.connect(paths["dex"])
        x.executemany("INSERT INTO dex_orders (token, read_ts, created_ts, status, tries, orders, boosts, ok_ts) "
                      "VALUES (?,?,?,?,?,?,?,?)", [r + (r[1],) for r in dex_rows])
        x.execute("INSERT INTO kv VALUES ('since', ?)", (str(NOW - DAY),))
        x.commit()
        x.close()
    if tool:
        p = sqlite3.connect(paths["proposals"])
        p.execute("CREATE TABLE proposals (id INTEGER PRIMARY KEY, token TEXT, created_ts INTEGER, mcap0 REAL)")
        for pool, tok, created, called, winner in facts["pools"][::25]:
            p.execute("INSERT INTO proposals (token, created_ts, mcap0) VALUES (?,?,?)", (tok, created + 3 * H, 1.5e5))
        p.commit()
        p.close()
    if bond:
        from bondmodel import model as bm
        b = bm.connect(paths["bond"])
        b.execute("INSERT INTO runs (ts, cilj, izvori, od_ts, do_ts, n_rows, n_test, pos_test, base, auc, auc_se, p1, "
                  "p5, lift1, lift5, verdict, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (NOW, "bond", "[]", start, END, 9000, 6000, 60, 0.01, 0.72, 0.02, 0.08, 0.04, 8, 4, "ok",
                   json.dumps({"model": {"features": ["kupnja_log", "dev_ranije_bondao"], "w": [0, 0.6, 0.3]}})))
        b.close()
    return paths, facts


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.paths, cls.facts = make_dbs(cls.tmp.name)
        cls.d = K.compute(now=NOW, **cls.paths)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class TestWilson(unittest.TestCase):
    def test_numbers(self):
        p, lo, hi = K.wilson(30, 100)
        self.assertAlmostEqual(p, 0.3)
        self.assertAlmostEqual(lo, 0.2189, places=3)
        self.assertAlmostEqual(hi, 0.3958, places=3)
        self.assertEqual(K.wilson(0, 0), (None, None, None))
        p, lo, hi = K.wilson(0, 20)
        self.assertEqual(lo, 0.0)
        self.assertLess(hi, 0.2)

    def test_exact_bounds_at_zero_and_all(self):
        """9.12. (review): 0 of n has a lower bound of exactly 0 and n of n an upper bound of exactly 1 (the float
        rounding left 5e-20 for n = 11, 44, 6,397 ..., and "lo > base" then found a rule at 0 % against 0 %)."""
        for n in (1, 6, 11, 21, 44, 6397, 8598, 19999):
            self.assertEqual(K.wilson(0, n)[1], 0.0, n)
            self.assertEqual(K.wilson(n, n)[2], 1.0, n)


class TestShape(Base):
    def test_contract_fields(self):
        d = self.d
        for k in ("v", "computed", "window", "method", "inventory", "tried", "rules", "boxes", "social",
                  "before_bonding", "wallets", "winners", "collecting"):
            self.assertIn(k, d)
        self.assertEqual(d["v"], 1)
        self.assertEqual(d["window"]["n_graduations"], 400)
        self.assertIn("pump.fun", d["window"]["launchpads"])
        self.assertTrue(3 <= len(d["method"]) <= 6)
        self.assertGreater(d["tried"], 50)
        self.assertTrue(3 <= len(d["boxes"]) <= 6, d["boxes"])
        for b in d["boxes"]:
            self.assertIn(b["kind"], ("enter", "avoid", "wait", "before_bonding"))
            self.assertNotIn(" buy ", " " + " ".join(b["lines"]).lower().replace("bought", "") + " ")
        json.dumps(d)

    def test_sample_shape_matches(self):
        s = K.SAMPLE
        self.assertEqual(set(s) - {"found", "held_n"}, set(self.d) - {"found", "held_n", "compute_s"})
        self.assertEqual(set(s["rules"][0]) , set(self.d["rules"][0]))
        if self.d["winners"]:
            self.assertEqual(set(s["winners"][0]), set(self.d["winners"][0]))
        for w in s["wallets"] + [b for x in s["winners"] for b in x["first_buyers"]]:
            self.assertFalse(lt2._on_curve(w["wallet"]))   # made-up strings, never a real key
        b58 = __import__("re").compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
        addrs = [w["wallet"] for w in s["wallets"]]
        for x in s["winners"]:
            addrs += [x["token"], x["pool"]] + [b["wallet"] for b in x["first_buyers"]]
            addrs += [lk["pool"] for lk in x["lookalikes"]] + [lk["token"] for lk in x["lookalikes"]]
        for a in addrs:
            self.assertRegex(a, b58)
            self.assertTrue(a.startswith("SMPL"))

    def test_wallet_text_names_the_winners(self):
        """9.12. (integration): the wallets page shows a wallet's five most recent tokens next to its text, not the
        winners, so the text names the winners and never points at "the tokens below"."""
        ws = [w for w in self.d["wallets"] if w["in_winners"]]
        self.assertTrue(ws)
        for w in self.d["wallets"]:
            self.assertNotIn("below", w["text"])
        for w in ws:
            self.assertIn(f"first buyers of {w['in_winners']} of the winners", w["text"])

    def test_planted_rule_found_and_held(self):
        r = [x for x in self.d["rules"] if x["outcome"]["key"] == "x2_before_half" and x["direction"] == "up"
             and [f["key"] for f in x["factors"]] == ["calls1"] and x["launchpad"] == "all"]
        self.assertTrue(r, [x["id"] for x in self.d["rules"]])
        held = [x for x in r if x["held"]]
        self.assertTrue(held)
        x = held[0]
        self.assertGreater(x["rate"], x["base"]["rate"])
        self.assertLessEqual(x["lo"], x["rate"])
        self.assertGreaterEqual(x["hi"], x["rate"])
        self.assertIn("n = ", x["text"])
        self.assertIsNotNone(x["entry_to_top"]["median"])
        self.assertIn("h24_median", x["after"])
        self.assertTrue(any(x["id"] in b["rule_ids"] for b in self.d["boxes"]) or
                        any(b["kind"] == "enter" for b in self.d["boxes"]))

    def test_inventory_and_collecting(self):
        src = {i["source"] for i in self.d["inventory"]}
        self.assertTrue({"tracker", "kol", "dexscreener", "bondmodel"} <= src)
        self.assertTrue(self.d["collecting"])
        self.assertEqual(self.d["before_bonding"]["n"], 6000)
        self.assertIn("never saw", self.d["before_bonding"]["text"])


class TestSlug(unittest.TestCase):
    def test_slug_is_plain_ascii(self):
        """9.12. (integration): the pages accept only [a-z0-9-] in a winner's address; a symbol like 狗狗 or Ünï gave
        "狗狗-heshvd", which the pages had to rewrite to another slug than the one in analysis.json."""
        pool = "HEshVDDdh8my4Eg19jTndnQJnYeJLAdFRCcJPX4tx8KL"
        self.assertEqual(K._slug("狗狗", pool), "token-heshvd")
        self.assertEqual(K._slug("Ünï", pool), "n-heshvd")
        self.assertEqual(K._slug("$WIF", pool), "wif-heshvd")
        self.assertEqual(K._slug(None, pool), "token-heshvd")


class TestWinners(Base):
    def test_selection(self):
        w = self.d["winners"]
        self.assertTrue(K.WINNERS_MIN <= len(w) <= K.WINNERS_MAX, len(w))
        xs = [x["top"]["x_from_entry"] for x in w]
        self.assertTrue(all(x > 1 for x in xs))
        self.assertEqual(len({x["slug"] for x in w}), len(w))
        days = sorted(x["graduated_ts"] for x in w)
        self.assertTrue(all(b - a >= 2 * DAY for a, b in zip(days, days[1:])) or len(w) <= K.WINNERS_MIN)
        for x in w:
            self.assertIn(x["entry"]["kind"], ("tool", "rule"))
            self.assertIsNotNone(x["after"]["h24_x"])
            self.assertTrue(x["timeline"])
            self.assertEqual(x["timeline"], sorted(x["timeline"], key=lambda t: t["ts"] or 0))
            self.assertTrue(x["why"])
            self.assertEqual(len(set(x["why"])), len(x["why"]))
            self.assertFalse(any(" x / telegram" in y or "coingecko" in y or "dexscreener" in y for y in x["why"]))
            self.assertFalse(any("order on" in y for y in x["why"]) and any("ad or boost" in y for y in x["why"]))
            self.assertTrue(x["slug"].endswith(x["pool"][:6].lower()))
            self.assertRegex(x["slug"], r"^[a-z0-9][a-z0-9-]{0,79}$")   # the pages' own slug rule (ui/hkpages.SLUG)
            for fb in x["first_buyers"]:
                self.assertTrue(lt2._on_curve(fb["wallet"]))
                self.assertLessEqual(fb["prior"]["x2"], fb["prior"]["n"])
        # the tracked wallets' trades are read again for the chosen winners only
        self.assertTrue(any(x["tracked_wallets"] for x in w))

    def test_lookalikes_died(self):
        n = 0
        for x in self.d["winners"]:
            for lk in x["lookalikes"]:
                n += 1
                self.assertNotEqual(lk["pool"], x["pool"])
                self.assertIn("died", lk["outcome"])
                self.assertNotIn("_fv", lk)
                # 9.12. (review): the move to the top always with the price 24 h AND 7 days after the entry
                self.assertIn("24 h after the entry", lk["outcome"])
                self.assertIn("7 days after the entry", lk["outcome"])
        self.assertGreater(n, 0)

    def test_unlike_lines_name_only_what_the_lookalike_lacked(self):
        """9.12. (review): "Unlike X (similar start, died), it had: A; B" must not name a condition X also had (the
        lookalike's own conditions were dropped after the first one, so the second was listed whatever X had)."""
        n = 0
        for x in self.d["winners"]:
            by = {lk["symbol"]: lk for lk in x["lookalikes"]}
            for s in x["spot_next"]:
                if not s.startswith("Unlike "):
                    continue
                sym = s[len("Unlike "):].split(" (", 1)[0]
                had = s.split("it had: ", 1)[1].rstrip(".").split("; ")
                also = by[sym]["why_similar"].split("; also ", 1)
                shared = also[1].split("; ") if len(also) > 1 else []
                for h in had:
                    n += 1
                    self.assertNotIn(h, shared, (x["symbol"], s, by[sym]["why_similar"]))
        self.assertGreater(n, 0)

    def test_top_in_the_timeline_with_both_later_prices(self):
        for x in self.d["winners"]:
            top = [t for t in x["timeline"] if t["kind"] == "top"]
            self.assertEqual(len(top), 1)
            self.assertIn("24 h after the entry", top[0]["text"])
            self.assertIn("7 days after", top[0]["text"])

    def test_wallets(self):
        ws = self.d["wallets"]
        self.assertTrue(ws)
        for w in ws:
            self.assertTrue(lt2._on_curve(w["wallet"]))
            self.assertLessEqual(w["x2"], w["first_buyer_in"])
            self.assertIn("graduations", w["text"])


def _rec(eid="age_6h", te=None, created=1_000_000, steady=None):
    te = te if te is not None else created + 6 * H
    return (eid, "P1", te, 1.0, 1e5, (te - created) / H, True, True, True, 2.0, te + H, 1.0, 1.0, steady, None, None,
            None)


class TestPointInTime(unittest.TestCase):
    def _ctx(self, **kw):
        ctx = {"calls": {}, "calls_from": 0, "callers": K._Callers(), "tracked_since": {}, "tracked_first": {},
               "tracked_from": 0,
               "first_buyers": {}, "prior": K._Prior(), "creators": {}, "mentions": {}, "mentions_from": 0,
               "dex_paid": {}, "holders_full": {}, "snipers": {}, "trending": {}, "trending_cov": None, "liq0": {}}
        ctx["prior"].freeze()
        ctx.update(kw)
        return ctx

    def test_call_after_entry_ignored(self):
        created = 1_000_000
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        ctx = self._ctx(calls={"T1": [(r[K.R_TE] + 60, "late", 5e5)]})
        self.assertFalse(K._factors(r, f, ctx)["calls1"])
        ctx = self._ctx(calls={"T1": [(r[K.R_TE] - 60, "early", 5e4)]})
        self.assertTrue(K._factors(r, f, ctx)["calls1"])

    def test_paid_order_and_wallet_after_entry_ignored(self):
        created = 1_000_000
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        te = r[K.R_TE]
        def first(rows, since):
            return K._tracked_scan(rows, {"T1"}, since)[1]

        def tracking(start):   # 9.12. (second review): a wallet followed from `start` on, re-scored daily
            trk = K._Tracking()
            for k in range(5):
                trk.add("W", start + k * DAY, 80, 70)
            return trk.done()
        since = tracking(created - DAY)
        ctx = self._ctx(dex_paid={"T1": [(te + 5, "tokenProfile")]}, tracked_since=since,
                        tracked_first=first([("W", te + 5, "T1", -1, "buy")], since))
        fv = K._factors(r, f, ctx)
        self.assertFalse(fv["dex_paid"])
        self.assertFalse(fv["tracked_buy"])
        # a sell before the entry is not a buy; a buy before it is
        rows = [("W", te - 120, "T1", 1, "sell"), ("W", te + 5, "T1", -1, "buy")]
        self.assertFalse(K._factors(r, f, self._ctx(tracked_since=since, tracked_first=first(rows, since)))
                         ["tracked_buy"])
        rows.append(("W", te - 60, "T1", -1, "buy"))
        self.assertTrue(K._factors(r, f, self._ctx(tracked_since=since, tracked_first=first(rows, since)))
                        ["tracked_buy"])
        # a wallet that became tracked only after its buy does not count either
        since = tracking(te - 10)
        ctx = self._ctx(tracked_since=since, tracked_first=first([("W", te - 60, "T1", -1, "buy")], since))
        self.assertFalse(K._factors(r, f, ctx)["tracked_buy"])
        # the winners' trade list keeps only trades made while tracked, sorted
        tr = K._tracked_scan([("W", te + 9, "T1", -2, "buy"), ("W", te - 60, "T1", -1, "buy"),
                              ("V", te, "T1", -1, "buy")], {"T1"}, since, {"T1"})[2]
        self.assertEqual(tr, {"T1": [(te + 9, "W", "buy", -2)]})
        # unread orders: unknown, not "no order"
        self.assertNotIn("dex_paid", K._factors(r, f, self._ctx()))

    def test_a_stopped_source_is_said_in_the_method(self):
        fates = {"A": {"created_ts": 100 * DAY}, "B": {"created_ts": 110 * DAY}}
        ctx = {"first_buyers": {"A": [("W", 1)]}, "holders_full": {"A": (1,), "B": (1,)},
               "trending_cov": (0, 109 * DAY)}
        line = K._coverage_line(fates, ctx, 110 * DAY)
        self.assertIn("first buyers up to", line)
        self.assertNotIn("holder", line)
        self.assertNotIn("trending", line)
        ctx["first_buyers"]["B"] = [("W", 2)]
        self.assertIsNone(K._coverage_line(fates, ctx, 110 * DAY))
        m = K._method(10, 20, 30, 4, 2, 50 * DAY, line)
        self.assertEqual(len(m), 6)
        self.assertEqual(len(K._method(10, 20, 30, 4, 2, 50 * DAY, None)), 5)

    def test_first_buyer_record_only_from_finished_tokens(self):
        created = 10 * K.WEEK
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        te = r[K.R_TE]
        pr = K._Prior()
        for k in range(3):    # three earlier tokens that went 2x, their first week over before the entry
            pr.add("W", te - DAY - k, True, False)
        pr.add("W", te + DAY, False, True)   # finishes after the entry: not known yet
        pr.freeze()
        self.assertEqual(pr.at("W", te), (3, 3, 0))
        ctx = self._ctx(prior=pr, first_buyers={"P1": [("W", created + 10)]})
        self.assertTrue(K._factors(r, f, ctx)["fb_good"])
        pr2 = K._Prior()
        for k in range(3):
            pr2.add("W", te + DAY + k, True, False)
        pr2.freeze()
        ctx = self._ctx(prior=pr2, first_buyers={"P1": [("W", created + 10)]})
        self.assertFalse(K._factors(r, f, ctx)["fb_good"])
        # an entry inside the first 30 minutes cannot know its first buyers
        r0 = _rec(created=created, te=created + 600)
        self.assertNotIn("fb_good", K._factors(r0, f, ctx))

    def test_creator_record_known_before_entry(self):
        created = 1_000_000
        cidx = {"C": [(created - 3 * DAY, created - 2 * DAY, None), (created - DAY, created + 10 * H, None),
                      (created, None, None)]}
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": "C"}
        r = _rec(created=created)
        self.assertEqual(K._creator_at(cidx, f, r[K.R_TE]), (2, 1, 0))   # the second death comes after the entry
        fv = K._factors(r, f, self._ctx(creators=cidx))
        self.assertTrue(fv["creator_prior"])
        self.assertTrue(fv["creator_dead"])

    def test_caller_record_only_from_measured_calls(self):
        created = 10 * K.WEEK
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        te = r[K.R_TE]
        cs = K._Callers()
        for k in range(6):           # six earlier calls, all doubled, their 24 h over before the entry
            cs.add("ace", te - 10 * DAY + k * H + DAY, True)
        ctx = self._ctx(calls={"T1": [(te - 600, "ace", 5e4)]}, callers=cs)
        self.assertTrue(K._factors(r, f, ctx)["good_caller"])
        cs2 = K._Callers()
        for k in range(6):           # the same calls, but made 2 h before the entry: not measured yet
            cs2.add("ace", te - 2 * H + k + DAY, True)
        ctx = self._ctx(calls={"T1": [(te - 600, "ace", 5e4)]}, callers=cs2)
        self.assertFalse(K._factors(r, f, ctx)["good_caller"])
        self.assertEqual(cs2.at("ace", te), (0, 0))

    def test_calls_found_by_token_searches_do_not_count(self):
        """9.12. (review): kol.db also holds calls found by X searches for chosen tokens (follow-ups of tokens that
        already pumped, winners' searches, trending, the scanner's buzz search). Their timestamps are before the
        entry, but whether they are in the data depends on how the token did: only calls read from accounts'
        timelines or the live hook count for the call conditions and the callers' records."""
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "kol.db")
            k = sqlite3.connect(p)
            k.execute("CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, kind TEXT, mcap0 REAL, "
                      "max24 REAL, bad TEXT, source TEXT)")
            rows = [("a", "T1", "acct", 1000, "call", 5e4, 1.5, None, "kol_timeline"),
                    ("b", "T1", "srch", 900, "call", 4e4, 2.0, None, "kol_search"),
                    ("c", "T2", "srch", 800, "call", 4e4, 2.0, None, "kol_win"),
                    ("d", "T2", "live", 1200, "call", 4e4, 0.1, None, "x_hook")]
            k.executemany("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?)", rows)
            k.commit()
            k.close()
            acct, every, first = K._calls({"kol": p}, {"T1", "T2"})
            self.assertEqual([c[1] for c in acct["T1"]], ["acct"])
            self.assertEqual([c[1] for c in acct["T2"]], ["live"])
            self.assertEqual(sorted(c[1] for c in every["T1"]), ["acct", "srch"])   # the winners list keeps them
            self.assertEqual(first, 1000)
            cs = K._callers({"kol": p})
            self.assertEqual(cs.at("srch", 10 ** 9), (0, 0))
            self.assertEqual(cs.at("acct", 10 ** 9), (1, 1))
            self.assertEqual(cs.at("live", 10 ** 9), (1, 0))

    def test_price_seven_days_after(self):
        created = 1_000_000
        h0 = created - created % H
        pts = [(h0 + (k + 1) * H, 1.0 + k / 100, 6000.0) for k in range(168)]
        f = {"event": None, "known_h": 168.5, "fin": True}
        o = K._outcomes(pts, 2, created, f, (pts[2][0] - created) / H)   # an entry ~2 h after bonding
        self.assertIsNotNone(o[6])                                        # the end of the hourly week counts
        o = K._outcomes(pts, 30, created, f, (pts[30][0] - created) / H)  # ~30 h: needs the day candles
        self.assertIsNone(o[6])
        dead = {"event": 40.0, "known_h": 40.0, "fin": True}
        o = K._outcomes(pts[:40], 5, created, dead, 6.0)
        self.assertIsNotNone(o[6])                                        # dead by then: its last price
        self.assertFalse(o[2])                                            # not alive 7 days after bonding

    def test_liquidity_only_when_read_at_graduation_and_before_entry(self):
        created = 1_000_000
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        self.assertTrue(K._factors(r, f, self._ctx(liq0={"P1": (30000.0, created + 60)}))["liq_deep"])
        self.assertNotIn("liq_deep", K._factors(r, f, self._ctx(liq0={"P1": (30000.0, r[K.R_TE] + 60)})))

    def test_paid_orders_read_before_the_entry_are_unknown(self):
        """9.12. (review): /orders lists the orders paid up to the moment it was read; read before the entry with
        nothing paid by then, an order paid between the read and the entry is unseen: unknown, not "no"."""
        created = 1_000_000
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        te = r[K.R_TE]
        ctx = self._ctx(dex_paid={"T1": []}, dex_read={"T1": created + 2 * H})
        self.assertNotIn("dex_paid", K._factors(r, f, ctx))
        ctx = self._ctx(dex_paid={"T1": [(te + 600, "tokenProfile")]}, dex_read={"T1": created + 2 * H})
        self.assertNotIn("dex_paid", K._factors(r, f, ctx))
        ctx = self._ctx(dex_paid={"T1": []}, dex_read={"T1": te + 60})
        self.assertFalse(K._factors(r, f, ctx)["dex_paid"])
        ctx = self._ctx(dex_paid={"T1": [(created + 600, "tokenProfile")]}, dex_read={"T1": created + 2 * H})
        self.assertTrue(K._factors(r, f, ctx)["dex_paid"])

    def test_holder_growth_only_once_a_daily_chart_could_show_the_first_hour(self):
        """9.12. (review): at_1h is the first holders-chart point at or after the first hour; a chart read with
        days=30 / max has coarse points, so that point can be up to a day later. Known only from 25 h on."""
        created = 1_000_000
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        ctx = self._ctx(holders_full={"P1": (100, 200, 300, 400)})
        for te in (created + H + 60, created + 6 * H, created + 24 * H):
            self.assertNotIn("holder_growth", K._factors(_rec(created=created, te=te), f, ctx))
        self.assertTrue(K._factors(_rec(created=created, te=created + 25 * H), f, ctx)["holder_growth"])

    def test_steady_volume_needs_age(self):
        created = 1_000_000
        h0 = created - created % H
        pts = [(h0 + (k + 1) * H, 1.0, 6000.0) for k in range(8)]
        self.assertIsNone(K._steady(pts, 1, created))
        self.assertTrue(K._steady(pts, 6, created))
        pts[5] = (pts[5][0], 1.0, 10.0)
        self.assertFalse(K._steady(pts, 6, created))


class TestSecondReview(unittest.TestCase):
    """9.12. (second review): data that is in the databases because of how a token did, facts that could be false
    on a public page, and a box sentence without a number."""

    def test_backfilled_timelines_never_count(self):
        """The one-off KOL backfill searched X for winners (and a smaller sample of others), then read the full
        timelines of the accounts it found (source backfill_timeline). Those accounts were chosen because they
        called tokens that pumped, so their history is in the data because of how tokens did: never a call
        condition, never a caller's record, and not the start of the calls' coverage."""
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "kol.db")
            k = sqlite3.connect(p)
            k.execute("CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, kind TEXT, mcap0 REAL, "
                      "max24 REAL, bad TEXT, source TEXT)")
            rows = [("a", "T1", "acct", 1000, "call", 5e4, 1.5, None, "kol_timeline"),
                    ("e", "T3", "found", 700, "call", 4e4, 2.0, None, "backfill_timeline"),
                    ("f", "T1", "found", 800, "call", 4e4, 2.0, None, "backfill_timeline")]
            k.executemany("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?)", rows)
            k.commit()
            k.close()
            acct, every, first = K._calls({"kol": p}, {"T1", "T3"})
            self.assertNotIn("T3", acct)
            self.assertEqual([c[1] for c in acct["T1"]], ["acct"])
            self.assertEqual(first, 1000)
            self.assertEqual(sorted(c[1] for c in every["T1"]), ["acct", "found"])   # still a fact for the winners
            self.assertEqual(K._callers({"kol": p}).at("found", 10 ** 9), (0, 0))

    def test_tracked_means_followed_at_the_trade(self):
        """A wallet counts as tracked at a trade only while its latest score row before the trade was good (tier
        S / A / B) and recent: a wallet that dropped out of tracking is re-scored only when it is seen again, often
        as an early buyer of a token that pumped, and that re-score fetches the trades of the gap, so a buy from
        the gap is in the data because of how the token did."""
        t0 = 10 * K.WEEK
        trk = K._Tracking()
        for ts, sc, cs in ((t0, 80, 70), (t0 + DAY, 80, 70), (t0 + 2 * DAY, 10, 5), (t0 + 20 * DAY, 80, 70)):
            trk.add("W", ts, sc, cs)
        trk.add("V", t0, 10, 5)
        trk.done()
        self.assertFalse(trk.at("W", t0))                 # only after a good score row
        self.assertTrue(trk.at("W", t0 + 1))
        self.assertTrue(trk.at("W", t0 + DAY + 12 * H))
        self.assertFalse(trk.at("W", t0 + 2 * DAY + 1))   # its tier dropped
        self.assertFalse(trk.at("W", t0 + 10 * DAY))      # the gap
        self.assertTrue(trk.at("W", t0 + 20 * DAY + 1))
        self.assertFalse(trk.at("W", t0 + 24 * DAY))      # no fresh score row any more
        self.assertFalse(trk.at("V", t0 + 1))
        self.assertEqual(trk.first, {"W": t0})
        created = t0 + 10 * DAY - 2 * H
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
        r = _rec(created=created)
        firsts = K._tracked_scan([("W", t0 + 10 * DAY, "T1", -1, "buy")], {"T1"}, trk)[1]
        ctx = TestPointInTime._ctx(self, tracked_first=firsts)
        self.assertFalse(K._factors(r, f, ctx)["tracked_buy"])
        firsts = K._tracked_scan([("W", t0 + 1 + H, "T1", -1, "buy")], {"T1"}, trk)[1]
        r2 = _rec(created=t0, te=t0 + 6 * H)
        f2 = dict(f, created_ts=t0)
        self.assertTrue(K._factors(r2, f2, TestPointInTime._ctx(self, tracked_first=firsts))["tracked_buy"])

    def test_tracked_from_wallets_db(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "wallets.db")
            w = sqlite3.connect(p)
            w.execute("CREATE TABLE wallet_pnl (wallet TEXT, ts INTEGER, realized_sol REAL, unrealized_sol REAL, "
                      "win_rate REAL, closed INTEGER, score REAL, copy_score REAL, PRIMARY KEY (wallet, ts))")
            w.execute("CREATE TABLE wallet_trades (wallet TEXT, sig TEXT, ts INTEGER, mint TEXT, tokens REAL, "
                      "sol REAL, kind TEXT)")
            w.executemany("INSERT INTO wallet_pnl VALUES (?,?,0,0,0,0,?,?)",
                          [("W", 1000, 80, 70), ("W", 1000 + 2 * DAY, 10, 5), ("W", 1000 + 30 * DAY, 80, 70)])
            w.executemany("INSERT INTO wallet_trades VALUES (?,?,?,?,1,-1,'buy')",
                          [("W", "s1", 1000 + DAY, "T1"), ("W", "s2", 1000 + 10 * DAY, "T2")])
            w.commit()
            w.close()
            trk, firsts, first = K._tracked({"wallets": p}, {"T1", "T2"})
            self.assertEqual(set(firsts), {"T1"})
            self.assertEqual(trk.first, {"W": 1000})
            self.assertEqual(first, 1000 + DAY)

    def test_tracked_coverage_starts_when_tracking_did(self):
        """A wallet's trade history read at its first scoring reaches back before any wallet was followed. A
        graduation from before the first good score row could not have had a tracked buy, so the factor is unknown
        for it, not "no": the coverage starts at the first good score row, not at the oldest stored trade."""
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "wallets.db")
            w = sqlite3.connect(p)
            w.execute("CREATE TABLE wallet_pnl (wallet TEXT, ts INTEGER, realized_sol REAL, unrealized_sol REAL, "
                      "win_rate REAL, closed INTEGER, score REAL, copy_score REAL, PRIMARY KEY (wallet, ts))")
            w.execute("CREATE TABLE wallet_trades (wallet TEXT, sig TEXT, ts INTEGER, mint TEXT, tokens REAL, "
                      "sol REAL, kind TEXT)")
            w.executemany("INSERT INTO wallet_pnl VALUES (?,?,0,0,0,0,?,?)", [("W", 1000, 80, 70)])
            w.executemany("INSERT INTO wallet_trades VALUES (?,?,?,?,1,-1,'buy')",
                          [("W", "s0", 500, "T0"), ("W", "s1", 1000 + DAY, "T1")])
            w.commit()
            w.close()
            _trk, firsts, first = K._tracked({"wallets": p}, {"T0", "T1"})
            self.assertEqual(set(firsts), {"T1"})
            self.assertEqual(first, 1000)

    def test_first_buyers_only_from_complete_reads(self):
        """The trades API pages from the newest trade back; when the read stops before the graduation (snipers
        complete = 0), the buyers it saw in the first 30 minutes are not the first buyers. They are never listed or
        counted as first buyers (the wallets list names them publicly)."""
        with tempfile.TemporaryDirectory() as t:
            con = store.connect(os.path.join(t, "survival.db"))
            con.executemany("INSERT INTO snipers VALUES (?,?,?,?,?,?,?)",
                            [("PA", 10, 5, 100, 0.5, 0.2, 1), ("PB", 10, 5, 100, 0.5, 0.2, 0)])
            con.commit()
            self.assertEqual(K._fb_pools(con, {"PA", "PB", "PC"}), {"PA"})
            con.close()
            paths, _f = make_dbs(t, n_pools=150, dex=False, tool=False, bond=False)
            s = sqlite3.connect(paths["survival"])
            s.execute("UPDATE snipers SET complete = 0")
            s.commit()
            s.close()
            d = K.compute(now=NOW, **paths)
            self.assertEqual(d["wallets"], [])
            self.assertTrue(all(w["first_buyers"] == [] for w in d["winners"]))

    def test_long_order_lists_stay_readable(self):
        """A token with hundreds of boosts: the stored answer used to be cut at 20,000 characters, which left
        invalid JSON, read back as "no paid order"."""
        with tempfile.TemporaryDirectory() as t:
            con = dexsnap.connect(os.path.join(t, "hkdex.db"))
            boosts = [{"type": "boost", "amount": 10, "paymentTimestamp": (1_790_005_000 + k) * 1000, "chainId": "solana",
                       "tokenAddress": "T" * 44} for k in range(800)]
            orders = [{"type": "tokenProfile", "status": "approved", "paymentTimestamp": 1_790_004_000 * 1000,
                       "padding": "x" * 50}]
            dexsnap._save_orders(con, "T1", 1000, 9000, {"orders": orders, "boosts": boosts})
            o, b = con.execute("SELECT orders, boosts FROM dex_orders WHERE token = 'T1'").fetchone()
            con.close()
            self.assertLessEqual(len(b), 20000)
            paid = dexsnap.paid_times(o, b)
            self.assertEqual(paid[0], (1_790_004_000, "tokenProfile"))
            self.assertEqual(paid[1], (1_790_005_000, "boost"))

    def test_telegram_mentions_left_out(self):
        """Telegram is out of every calculation (owner, 19.11., kol/tgout.py): the mentions condition and the
        winners' mention counts read only the X feed."""
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "hype.db")
            h = sqlite3.connect(p)
            h.execute("CREATE TABLE kol_mentions (ts INTEGER, handle TEXT, ca TEXT, tickers TEXT, text TEXT)")
            h.execute("INSERT INTO kol_mentions (ts, handle, ca) VALUES (5000, 'x_user', 'T2')")
            h.execute("CREATE TABLE tg_mentions (channel TEXT, post TEXT, time TEXT, ca TEXT, tickers TEXT)")
            h.execute("INSERT INTO tg_mentions (channel, time, ca) VALUES ('ch', '1970-01-01T00:16:40+00:00', 'T1')")
            h.commit()
            h.close()
            m, first = K._mentions({"hype": p}, {"T1", "T2"})
            self.assertNotIn("T1", m)
            self.assertEqual(m["T2"], [5000])
            self.assertEqual(first, 5000)
        self.assertNotIn("Telegram", K.FLABEL["mentions"])

    def test_wait_box_measures_the_price_of_waiting(self):
        """The wait box said "Waiting costs the early move" without a number. It now says what the price did
        between the two ages, measured on the tokens trading at both."""
        recs = {"age_1h": [], "age_24h": []}
        for i in range(40):
            created = 1_000_000 + i * DAY
            for a, px, alive in ((1, 1.0, i < 10), (24, 0.5, i < 20)):
                te = created + a * H
                recs[f"age_{a}h"].append(((f"age_{a}h", f"P{i}", te, px, 1e5, float(a), False, True, alive, 1.0,
                                           te, px, px, None, None, None, None), 0, 0))
        box = K._wait_box(recs, 10 ** 10, 30)
        text = " ".join(box["lines"])
        self.assertNotIn("Waiting costs the early move", text)
        # 14.12. (judge check): the title says what the box measures ("waiting" read as advice)
        self.assertEqual(box["title"], "In the past: how later entries fared")
        self.assertIn("0.50x", text)
        self.assertIn("n = 40", text)


class TestMcapEntryNeedsTheStart(unittest.TestCase):
    def test_first_time_at_a_level_only_when_the_path_starts_at_bonding(self):
        """"The first hourly close at or above a market cap" is known only when the hourly path starts at the
        bonding: a path that starts a day later may have crossed the level (and fallen back, or died) before it."""
        created = 1_000_000 - 1_000_000 % H + 600
        f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "known_h": 200, "fin": True}
        meta = {"price0": 1e-4, "fdv0": 1e5}

        def path(start_h):
            return [(created - created % H + k * H, 3e-4, 3e-4, 9000.0) for k in range(start_h, 170)]
        late = [r[0] for r in K._pool_entries(f, meta, path(30), None)]
        self.assertFalse([e for e in late if e.startswith("mcap_")])
        early = [r[0] for r in K._pool_entries(f, meta, path(0), None)]
        self.assertIn("mcap_250k", early)


class TestSocialText(unittest.TestCase):
    def test_names_the_level_with_intervals_and_the_newest_period(self):
        """The mentions comparison named no market cap ("that market cap") and had no interval and no newest check,
        so a chance difference read like a finding."""
        bit = K.FBIT["mentions"]
        recs = []
        for i in range(120):
            created = 1_000_000 + i * DAY
            r = ("mcap_250k", f"P{i}", created + 5 * H, 1.0, 2.5e5, 5.0, i % 2 == 0, True, True, 1.5, 0, 1.0, 1.0,
                 None, None, None, None)
            recs.append((r, bit if i % 3 == 0 else 0, bit))
        ctx = {"mentions": {"T1": [5]}, "calls": {}}
        txt = K._social({"mcap_250k": recs}, {}, ctx, [], split_ts=1_000_000 + 80 * DAY, nd=40)["text"]
        self.assertIn("250k $", txt)
        self.assertNotIn("that market cap", txt)
        self.assertIn("95 % interval", txt)
        self.assertIn("newest 40 days", txt)
        self.assertIn("no clear difference", txt)


class TestLookalikeAge(unittest.TestCase):
    def test_lookalikes_prefer_the_same_age_at_entry(self):
        """A lookalike should have started alike: at a market-cap entry, one that reached the level days later is
        not a comparable start, however close its market cap. The age at the entry is named in the text."""
        def rec(pool, created, age_h, mcap):
            te = created + int(age_h * H)
            return ("mcap_250k", pool, te, 1.0, mcap, age_h, False, False, False, 1.1, te, 0.5, 0.1, None, None,
                    None, None)
        created = 1_000_000
        fates = {p: {"pool": p, "token": "T" + p, "name": p + " / SOL", "created_ts": created + k * DAY,
                     "event": 150.0, "creator": None} for k, p in enumerate(("W", "OLD", "NEAR"))}
        fates["W"]["event"] = None
        r = rec("W", created, 3.0, 2.6e5)
        recs = {"mcap_250k": [(r, 0, 0), (rec("OLD", created + DAY, 100.0, 2.6e5), 0, 0),
                              (rec("NEAR", created + 2 * DAY, 3.5, 3.2e5), 0, 0)]}
        ctx = TestPointInTime._ctx(self)
        look = K._lookalikes(r, fates["W"], {}, fates, ctx, recs)
        self.assertEqual([x["pool"] for x in look], ["NEAR", "OLD"])
        self.assertIn("4 h after bonding", look[0]["why_similar"])


class TestSecondReviewFixture(Base):
    def test_wallet_tokens_carry_later_prices(self):
        """A listed wallet's recent tokens show the move to the top (x from the graduation price), so the price 24 h
        and 7 days after the graduation go with it (owner, 9.12.)."""
        self.assertTrue(self.d["wallets"])
        for w in self.d["wallets"]:
            for t in w["recent"]:
                self.assertIn("h24_x", t)
                self.assertIn("d7_x", t)
        self.assertTrue(any(t["h24_x"] is not None for w in self.d["wallets"] for t in w["recent"]))


class TestCandleChunks(unittest.TestCase):
    def test_same_groups_as_one_pass(self):
        with tempfile.TemporaryDirectory() as t:
            con = store.connect(os.path.join(t, "s.db"))
            rng = random.Random(3)
            rows = []
            for p in range(40):
                for k in range(rng.randint(1, 30) if p != 7 else 75):
                    rows.append((f"P{p:03d}", 1000 + k * H, 1.0, 1.0, 1.0, 1.0 + k, 5.0))
                rows.append((f"P{p:03d}", -1, None, None, None, None, None))
            con.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?)", rows)
            con.commit()
            one = {p: [(ts, o, c, v) for ts, o, c, v in grp] for p, _fin, grp in lt2._candle_groups(con)}
            for chunk in (7, 50, 74, 75, 1000):
                got = list(K._candle_groups(con, chunk=chunk))
                self.assertEqual([p for p, _g in got], sorted(one), chunk)
                self.assertEqual(dict(got), one, chunk)
            con.close()


class TestRules(unittest.TestCase):
    def _recs(self, n_old, k_old, n_new, k_new, n_base_old, k_base_old, n_base_new, k_base_new, split=5000):
        """Records of one entry: with the factor calls1 (observable for all), before / after the split."""
        out = []
        bit = K.FBIT["calls1"]

        def add(n, k, newer, fac):
            for i in range(n):
                created = split + 10 if newer else split - 10 - i
                r = ("age_6h", f"P{len(out)}", created + 6 * H, 1.0, 1e5, 6.0, i < k, True, True, 2.0, 0, 1.0, 1.0,
                     None, None, None, None)
                out.append((r, bit if fac else 0, bit))
        add(n_old, k_old, False, True)
        add(n_new, k_new, True, True)
        add(n_base_old, k_base_old, False, False)
        add(n_base_new, k_base_new, True, False)
        return {"age_6h": out}, {r[0][K.R_POOL]: "pump.fun" for r in out}

    def test_held_and_not_held(self):
        recs, lp = self._recs(100, 60, 40, 24, 300, 60, 100, 20)
        found, tried = K._find_rules(recs, lp, 5000)
        f = [x for x in found if x["fac"] == ("calls1",) and x["outcome"] == "x2_before_half"]
        self.assertTrue(f)
        self.assertTrue(f[0]["held"])
        self.assertGreater(tried, 0)
        # the same on the older months, gone on the newest: found, not held
        recs, lp = self._recs(100, 60, 40, 8, 300, 60, 100, 20)
        found, _t = K._find_rules(recs, lp, 5000)
        f = [x for x in found if x["fac"] == ("calls1",) and x["outcome"] == "x2_before_half"]
        self.assertTrue(f)
        self.assertFalse(f[0]["held"])
        # too few on the older months: not even tried
        recs, lp = self._recs(20, 15, 40, 24, 300, 60, 100, 20)
        found, tried = K._find_rules(recs, lp, 5000)
        self.assertFalse([x for x in found if x["fac"] == ("calls1",)])

    def test_zero_against_zero_is_no_rule(self):
        """9.12. (review; the synthetic production-size copy: good_caller "found" at 0 % against 0 %, n = 6,397): with
        no token reaching the outcome, with or without the condition, nothing is higher."""
        recs, lp = self._recs(44, 0, 22, 0, 300, 0, 100, 0)
        found, tried = K._find_rules(recs, lp, 5000)
        self.assertGreater(tried, 0)
        self.assertFalse([x for x in found if x["fac"] == ("calls1",) and x["outcome"] == "x2_before_half"])

    def test_few_rules_box(self):
        boxes = K._boxes([], [], [], 120, {}, 0, {})
        self.assertEqual(boxes[0]["title"], "Few rules held")
        self.assertIn("120", boxes[0]["lines"][0])

    def test_box_says_the_real_length_of_the_newest_period(self):
        """9.12. (review): with less than 60 days of history the newest period is 30 % of it, not 30 days."""
        r = {"id": "x", "direction": "up", "lo": 0.3, "text": "In the past, ... (n = 40).",
             "outcome": {"key": "x2_before_half"}, "after": {"h24_median": 1.1, "d7_median": 0.5},
             "entry_to_top": {"median": 1.8}, "newest": {"rate": 0.5, "n": 25, "base_rate": 0.3}}
        boxes = K._boxes([r], [r], [], 10, {}, 0, {}, 12)
        enter = [b for b in boxes if b["kind"] == "enter"]
        self.assertIn("newest 12 days", " ".join(enter[0]["lines"]))

    def test_two_enter_boxes_when_many_rules_share_the_first_outcome(self):
        """9.12. (integration, production-size run: 24 held rules, the strongest four all x2_before_half): the second
        "enter" box (another outcome) must still be found, not cut off by looking only at the first four."""
        def rule(i, outcome, lo):
            return {"id": f"r{i}", "direction": "up", "lo": lo, "text": f"In the past, rule {i} (n = 40).",
                    "outcome": {"key": outcome}, "after": {"h24_median": 1.1, "d7_median": 0.5},
                    "entry_to_top": {"median": 1.8}, "newest": {"rate": 0.5, "n": 25, "base_rate": 0.3}}
        held = [rule(i, "x2_before_half", 0.7 - i / 100) for i in range(6)] + [rule(9, "alive_7d", 0.6)]
        boxes = K._boxes(held, held, [], 100, {}, 0, {})
        enter = [b for b in boxes if b["kind"] == "enter"]
        self.assertEqual([b["rule_ids"] for b in enter], [["r0"], ["r9"]])
        self.assertEqual(enter[1]["title"], "In the past: more often still trading 7 days after bonding")


class TestWinnerFallback(unittest.TestCase):
    def test_fallback_when_offered_pools_are_not_usable(self):
        """9.12. (review): six recorded recommendations without a 24 h price used to block the plain-entry fallback
        (it counted pools offered, not usable candidates), so the page had no winner at all."""
        fates, tool, plain = {}, [], []
        for i in range(10):
            pool, created = f"P{i}", 1_000_000 + i * 10 * DAY
            fates[pool] = {"pool": pool, "token": f"T{i}", "name": f"W{i} / SOL", "launchpad": "pump.fun",
                           "created_ts": created, "event": None, "known_h": 200, "fin": True, "fdv0": 60000.0,
                           "fdv_now": 30000.0, "creator": None, "peak_x": 3.0}
            te = created + 2 * H
            if i < 6:   # a recorded recommendation, but no price 24 h after it
                tool.append((("tool", pool, te, 1.0, 1e5, 2.0, True, True, True, 3.0, te + H, None, None, None,
                              "proposal", te - 600, 9e4), 0, 0))
            plain.append((("mcap_250k", pool, te, 1.0, 2.5e5, 2.0, True, True, True, 2.0 + i / 10, te + H, 1.2, 0.8,
                           None, None, None, None), 0, 0))
        ctx = {"calls": {}, "calls_from": None, "callers": K._Callers(), "tracked_since": {}, "tracked_first": {},
               "tracked_from": None, "first_buyers": {}, "prior": K._Prior(), "creators": {}, "mentions": {},
               "mentions_from": None, "dex_paid": {}, "dex_read": {}, "holders_full": {}, "snipers": {},
               "trending": {}, "trending_cov": None, "liq0": {}}
        w = K._winners([], {}, {"tool": tool, "mcap_250k": plain}, fates, {}, ctx, {}, 2_000_000)
        self.assertGreaterEqual(len(w), K.WINNERS_MIN)
        self.assertTrue(all(x["fallback"] and x["entry"]["kind"] == "rule" for x in w))
        # 9.12. (second review): a fallback winner was picked afterwards for its move; its timeline says so
        for x in w:
            entry = [t for t in x["timeline"] if t["kind"] == "entry"][0]["text"]
            self.assertIn("picked afterwards", entry)
        self.assertTrue(all(x["after"]["h24_x"] is not None and x["after"]["d7_x"] is not None for x in w))


class TestMissingAndCache(unittest.TestCase):
    def test_no_survival_db(self):
        with tempfile.TemporaryDirectory() as t:
            d = K.compute(now=NOW, survival=os.path.join(t, "nope.db"), kol=os.path.join(t, "x.db"))
            self.assertEqual(d["v"], 1)
            self.assertEqual(d["winners"], [])
            self.assertTrue(d["boxes"])
            self.assertEqual((d["found"], d["held_n"]), (0, 0))   # the extra counts are there on an empty answer too
            self.assertFalse(os.path.exists(os.path.join(t, "nope.db")))

    def test_only_tracker(self):
        with tempfile.TemporaryDirectory() as t:
            paths, _f = make_dbs(t, n_pools=200, calls=False, wallets=False, mentions=False, dex=False, tool=False,
                                 bond=False)
            only = {"survival": paths["survival"]}
            for k in ("kol", "wallets", "hype", "paper", "proposals", "bond", "dex"):
                only[k] = os.path.join(t, "missing_" + k + ".db")
            d = K.compute(now=NOW, **only)
            self.assertEqual(d["window"]["n_graduations"], 200)
            self.assertTrue(d["boxes"])
            self.assertEqual(d["before_bonding"], {})
            json.dumps(d)
            for k in ("kol", "wallets", "hype", "proposals", "dex"):
                self.assertFalse(os.path.exists(only[k]))

    def test_cache_round_trip(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, K.CACHE_NAME)
            self.assertIsNone(K.read_cache(p))
            K.write_cache(K.SAMPLE, p)
            self.assertEqual(K.read_cache(p), json.loads(json.dumps(K.SAMPLE)))
            with open(p, "w") as f:
                json.dump({"v": 2}, f)
            self.assertIsNone(K.read_cache(p))
            with open(p, "w") as f:
                f.write("{not json")
            self.assertIsNone(K.read_cache(p))
            self.assertEqual([x for x in os.listdir(t) if x.endswith(".tmp")], [])

    def test_cache_path_next_to_tracker(self):
        with tempfile.TemporaryDirectory() as t:
            old = os.environ.get("LONGTAIL_DIR")
            os.environ["LONGTAIL_DIR"] = t
            try:
                self.assertEqual(K.cache_path(), os.path.join(t, "hkanaliza.json"))
                self.assertEqual(dexsnap.db_path(), os.path.join(t, "hkdex.db"))
            finally:
                if old is None:
                    os.environ.pop("LONGTAIL_DIR", None)
                else:
                    os.environ["LONGTAIL_DIR"] = old


class FakeClient:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.order_calls, self.token_calls = [], []

    def tokens(self, chain, addrs):
        self.token_calls.append(list(addrs))
        return [{"baseToken": {"address": a}, "pairAddress": "x", "boosts": {"active": 2},
                 "info": {"websites": [{"url": "https://example.org"}],
                          "socials": [{"type": "twitter", "url": "https://x.com/example"},
                                      {"type": "telegram", "url": "https://t.me/example"}]}} for a in addrs]

    def orders_and_boosts(self, chain, token):
        self.order_calls.append(token)
        if token in self.fail:
            raise OSError("boom")
        return {"orders": [{"type": "tokenProfile", "status": "approved", "paymentTimestamp": 1796000000000}],
                "boosts": [{"amount": 10, "paymentTimestamp": 1796000100000}]}


class TestDexSnap(unittest.TestCase):
    def _lt(self, t, rows):
        p = os.path.join(t, "survival.db")
        con = store.connect(p)
        con.executemany("INSERT INTO pools (pool, token, name, dex, created_ts, fdv0) VALUES (?,?,?,?,?,?)", rows)
        con.commit()
        con.close()
        return p

    def test_snapshots_and_backfill(self):
        with tempfile.TemporaryDirectory() as t:
            now = NOW
            lt = self._lt(t, [("PA", "TA", "A / SOL", "pumpswap", now - 2000, 60000.0),     # 33 min: 30m snapshot
                              ("PB", "TB", "B / SOL", "pumpswap", now - 8000, 60000.0),     # 2.2 h: 2h snapshot
                              ("PC", "TC", "C / SOL", "pumpswap", now - 20 * DAY, 60000.0),  # backfill
                              ("PD", "TD", "D / SOL", "pumpswap", now - 30 * DAY, 9e6)])    # not a graduation
            sleeps, clock = [], [0.0]

            def sleep(s):
                sleeps.append(s)
                clock[0] += s

            c = FakeClient()
            out = dexsnap.collect(now=now, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0])
            self.assertEqual(out["snap"], 2)
            self.assertEqual(sorted(c.order_calls), ["TA", "TB", "TC"])
            self.assertTrue(all(s <= dexsnap.ORDER_GAP_S for s in sleeps))
            self.assertGreaterEqual(len(sleeps), 2)
            con = dexsnap.ro(dexsnap.db_path(lt))
            snaps = {r[0]: r[1:] for r in con.execute("SELECT token, kind, website, x, telegram, boosts, paid "
                                                      "FROM dex_snap")}
            self.assertEqual(snaps["TA"][0], "30m")
            self.assertEqual(snaps["TB"][0], "2h")
            self.assertEqual(snaps["TA"][1:4], ("https://example.org", "https://x.com/example", "https://t.me/example"))
            self.assertEqual(snaps["TA"][5], 1)
            o, b = con.execute("SELECT orders, boosts FROM dex_orders WHERE token='TC'").fetchone()
            self.assertEqual([k for _t, k in dexsnap.paid_times(o, b)], ["tokenProfile", "boost"])
            self.assertEqual(dexsnap.paid_times(o, b)[0][0], 1796000000)   # milliseconds -> seconds
            con.close()
            # the second pass asks nobody again
            c2 = FakeClient()
            dexsnap.collect(now=now + 60, client=c2, lt_db=lt, sleep=sleep, clock=lambda: clock[0])
            self.assertEqual(c2.order_calls, [])

    def test_failure_retried_then_given_up_and_budget(self):
        with tempfile.TemporaryDirectory() as t:
            now = NOW
            lt = self._lt(t, [(f"P{i}", f"T{i}", "X / SOL", "pumpswap", now - (10 + i) * DAY, 60000.0)
                              for i in range(10)])
            clock = [0.0]

            def sleep(s):
                clock[0] += s

            c = FakeClient(fail={"T0"})
            out = dexsnap.collect(now=now, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0], log=lambda s: None,
                                  budget_s=dexsnap.ORDER_GAP_S * 3.5)
            self.assertLessEqual(len(c.order_calls), 5)      # the budget stops the pass
            self.assertEqual(out["errors"], 1)
            for k in range(1, dexsnap.MAX_TRIES + 2):
                c = FakeClient(fail={"T0"})
                dexsnap.collect(now=now + k * 7200, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0],
                                log=lambda s: None)
            con = dexsnap.ro(dexsnap.db_path(lt))
            st, tries = con.execute("SELECT status, tries FROM dex_orders WHERE token='T0'").fetchone()
            con.close()
            self.assertEqual(st, "error")
            self.assertEqual(tries, dexsnap.MAX_TRIES)
            c = FakeClient(fail={"T0"})
            dexsnap.collect(now=now + 99 * 3600, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0],
                            log=lambda s: None)
            self.assertNotIn("T0", c.order_calls)

    def test_outage_ends_the_pass_without_using_up_tries(self):
        with tempfile.TemporaryDirectory() as t:
            now = NOW
            lt = self._lt(t, [(f"P{i}", f"T{i}", "X / SOL", "pumpswap", now - (10 + i) * DAY, 60000.0)
                              for i in range(20)])
            clock = [0.0]

            def sleep(s):
                clock[0] += s

            c = FakeClient(fail={f"T{i}" for i in range(20)})
            out = dexsnap.collect(now=now, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0], log=lambda s: None)
            self.assertEqual(len(c.order_calls), dexsnap.MAX_ERRORS_ROW)
            self.assertEqual(out["errors"], dexsnap.MAX_ERRORS_ROW)
            # one success resets the count: the next pass reads the rest
            c = FakeClient()
            out = dexsnap.collect(now=now + 7200, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0],
                                  log=lambda s: None)
            self.assertEqual(out["errors"], 0)
            self.assertEqual(out["orders"], 20)

    def test_outage_ends_the_snapshots_too(self):
        """9.12. (review): the snapshot step had no budget and no failure count, so an outage with a backlog of new
        graduations (after a restart) held the job for a timeout per token before the analysis could run."""
        with tempfile.TemporaryDirectory() as t:
            now = NOW
            lt = self._lt(t, [(f"P{i}", f"T{i}", "X / SOL", "pumpswap", now - 2000 - i * 30, 60000.0)
                              for i in range(30)])
            clock = [0.0]

            def sleep(s):
                clock[0] += s

            c = FakeClient(fail={f"T{i}" for i in range(30)})
            out = dexsnap.collect(now=now, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0], log=lambda s: None)
            self.assertEqual(len(c.order_calls), dexsnap.MAX_ERRORS_ROW)
            self.assertEqual(out["snap"], dexsnap.MAX_ERRORS_ROW)
            c = FakeClient()
            out = dexsnap.collect(now=now + 60, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0],
                                  log=lambda s: None, budget_s=dexsnap.ORDER_GAP_S * 4.5)
            self.assertLessEqual(len(c.order_calls), 6)          # the budget counts for the snapshots as well

    def test_failed_reread_keeps_the_time_of_the_answer(self):
        """9.12. (second review): a token read in its first week is read again after it; when that read failed, the
        row kept its old answer but took the failed read's time, so an answer from 2 h after bonding (nothing paid
        yet) counted as "no paid order" for a later entry. The answer's own time decides; the failed re-read is
        tried again at most MAX_TRIES times."""
        with tempfile.TemporaryDirectory() as t:
            now = NOW
            created = now - 8 * DAY
            lt = self._lt(t, [("P1", "T1", "X / SOL", "pumpswap", created, 60000.0)])
            con = dexsnap.connect(dexsnap.db_path(lt))
            dexsnap._save_orders(con, "T1", created, created + 2 * H, {"orders": [], "boosts": []})
            con.commit()
            con.close()
            clock = [0.0]

            def sleep(s):
                clock[0] += s

            calls = 0
            for k in range(dexsnap.MAX_TRIES + 3):
                c = FakeClient(fail={"T1"})
                dexsnap.collect(now=now + k * 7200, client=c, lt_db=lt, sleep=sleep, clock=lambda: clock[0],
                                log=lambda s: None)
                calls += len(c.order_calls)
            self.assertEqual(calls, dexsnap.MAX_TRIES)
            _paid, read, _s, _i = K._dex({"dex": dexsnap.db_path(lt)})
            self.assertEqual(read["T1"], created + 2 * H)
            f = {"pool": "P1", "token": "T1", "created_ts": created, "event": None, "creator": None}
            r = _rec(created=created)
            ctx = TestPointInTime._ctx(self, dex_paid=_paid, dex_read=read)
            self.assertNotIn("dex_paid", K._factors(r, f, ctx))

    def test_no_tracker_db(self):
        with tempfile.TemporaryDirectory() as t:
            out = dexsnap.collect(now=NOW, client=FakeClient(), lt_db=os.path.join(t, "none.db"))
            self.assertEqual(out["orders"], 0)
            self.assertFalse(os.path.exists(os.path.join(t, "hkdex.db")))


class TestJob(unittest.TestCase):
    def test_job_writes_cache_and_survives_collector_failure(self):
        with tempfile.TemporaryDirectory() as t:
            make_dbs(t, n_pools=120, calls=False, wallets=False, mentions=False, tool=False, bond=False)
            old = {k: os.environ.get(k) for k in ("LONGTAIL_DIR", "LONGTAIL_DB", "KOL_DB", "WALLET_DB", "HYPE_DB",
                                                  "PAPER_DB", "PROPOSALS_DB", "BOND_MODEL_DB")}
            os.environ["LONGTAIL_DIR"] = t
            os.environ.pop("LONGTAIL_DB", None)
            for k in ("KOL_DB", "WALLET_DB", "HYPE_DB", "PAPER_DB", "PROPOSALS_DB", "BOND_MODEL_DB"):
                os.environ[k] = os.path.join(t, "none_" + k.lower() + ".db")

            class Broken:
                def tokens(self, *a):
                    raise RuntimeError("down")

                def orders_and_boosts(self, *a):
                    raise RuntimeError("down")
            lines = []
            try:
                K.job(now=int(time.time()), client=Broken(), log=lines.append)
                d = K.read_cache()
                self.assertIsNotNone(d)
                self.assertEqual(d["window"]["n_graduations"], 120)
                # fresh cache: the next run only collects
                c = d["computed"]
                K.job(now=int(time.time()), client=Broken(), log=lines.append)
                self.assertEqual(K.read_cache()["computed"], c)
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            self.assertTrue(any(x.startswith("hkanaliza:") for x in lines))

    def test_registered_in_scheduler(self):
        import run_sched
        names = {j[0]: j for j in run_sched.JOBS}
        self.assertIn("hkanaliza", names)
        args = names["hkanaliza"][2]
        self.assertEqual(args[0][0], "longtail/hkanaliza.py")
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                    args[0][0])))


class TestJudgeText(unittest.TestCase):
    """9.12. (integration, judge read): the numbers a judge acts on carry their n and interval."""

    def test_before_bonding_states_group_sizes_intervals_and_misses(self):
        """"The top 1 % bonded in 8 % of cases" hid that the top 1 % of 6,000 is 60 launches (interval about 3-18 %)
        and that 92 of 100 of those picks did not bond."""
        detail = {"model": {"features": ["kupnja_log"], "w": [0, 0.5]}}
        bb = K._before_bonding({"bond": {"n_test": 6000, "base": 0.01, "auc": 0.72, "auc_se": 0.02, "p1": 0.08,
                                         "p5": 0.04, "od_ts": 1, "do_ts": 2, "detail": detail}})
        self.assertEqual((bb["top1_n"], bb["top5_n"]), (60, 300))
        self.assertLess(bb["top1_lo"], 0.08)
        self.assertGreater(bb["top1_hi"], 0.15)
        self.assertIn("60 launches", bb["text"])
        self.assertIn("95 % interval", bb["text"])
        self.assertIn("did not bond", bb["text"])
        self.assertIn("AUC 0.72", bb["text"])

    def test_box_newest_line_has_its_interval(self):
        r = {"text": "In the past, X (n = 100).", "after": {"h24_median": 1.2, "d7_median": 0.4},
             "entry_to_top": {"median": 2.0},
             "newest": {"n": 50, "rate": 0.5, "lo": 0.37, "hi": 0.63, "base_rate": 0.3}}
        first = K._box_lines(r, 30)[0]          # 9.12. (judge audit): the newest period leads the box
        self.assertTrue(first.startswith("On the newest 30 days, "), first)
        self.assertIn("50 %", first)
        self.assertIn("95 % interval 37 %-63 %", first)
        self.assertIn("n = 50", first)

    def test_small_rates_keep_a_decimal(self):
        """A Wilson interval of 0/1,889 read "0 %-0 %"; under 1 % one decimal is kept (0.2 %)."""
        self.assertEqual(K._pct(0.0021), "0.2 %")
        self.assertEqual(K._pct(0.0), "0 %")
        self.assertEqual(K._pct(0.53), "53 %")

    def test_wait_box_names_the_period_and_intervals(self):
        """The wait box's n was the older months' only (8,998 where the table says 11,999) without saying so, and
        its rates had no interval."""
        recs = {"age_1h": [], "age_24h": []}
        split = 1_000_000 + 30 * DAY
        for i in range(60):
            created = 1_000_000 + i * DAY
            for a, alive in ((1, i % 3 == 0), (24, i % 2 == 0)):
                te = created + a * H
                recs[f"age_{a}h"].append(((f"age_{a}h", f"P{i}", te, 1.0, 1e5, float(a), False, True, alive, 1.0,
                                           te, 1.0, 1.0, None, None, None, None), 0, 0))
        box = K._wait_box(recs, split, 30)
        first, second = box["lines"][:2]
        # 9.12. (judge audit): the newest period first, then the whole period and the older months
        self.assertTrue(first.startswith("On the newest 30 days, "), first)
        self.assertIn("95 % interval", first)
        self.assertIn("n = 30", first)
        self.assertTrue(second.startswith("Over the whole period: "), second)
        self.assertIn("n = 60", second)
        self.assertIn("older months", second)
        self.assertNotIn("alive", " ".join(box["lines"]))
        self.assertTrue(box["lines"][-1].endswith("Not financial advice."))
        # too few on the newest period: the older months, and it says so
        box = K._wait_box(recs, split + 40 * DAY, 30)
        self.assertIn("older months", box["lines"][0])
        self.assertEqual(box["lines"][1], "Too few on the newest 30 days to check.")


class TestJudgeAuditBoxes(unittest.TestCase):
    """9.12. (judge audit, second read of the pages): "alive 7 d" read as "the price held" next to a median price of
    0.05x 7 days after the entry; boxes led with the whole period (72 %) while the newest 30 days were 54 %; a winner's
    reason "a mention before the entry" sat next to a mentions table that started a day before bonding; the "how to
    spot" lines named conditions without saying which ones a reader can check."""

    def rule(self, outcome="x2_before_half", older=(0.82, 0.81, 0.83, 3681), newest=(0.54, 0.52, 0.56, 2025)):
        r = {"id": "age_1h.all.fb_good." + outcome, "launchpad": "all", "direction": "up",
             "entry": {"kind": "age", "value": 1, "label": "still trading 1 h after bonding"},
             "factors": [{"key": "fb_good", "label": K.FLABEL["fb_good"], "value": True}],
             "outcome": {"key": outcome, "label": K.OUTCOME_LABEL[outcome]},
             "n": 5706, "rate": 0.72, "lo": 0.71, "hi": 0.73, "base": {"n": 11999, "rate": 0.37},
             "older": {"n": older[3], "rate": older[0], "lo": older[1], "hi": older[2], "base_rate": 0.37},
             "newest": {"n": newest[3], "rate": newest[0], "lo": newest[1], "hi": newest[2], "base_rate": 0.36,
                        "base_n": 4000},
             "held": True, "entry_to_top": {"median": 3.25, "p75": 3.8},
             "after": {"h24_median": 2.54, "d7_median": 0.05, "h24_n": 5600, "d7_n": 5500},
             "text": "In the past, tokens still trading 1 h after bonding ... (n = 5,706)."}
        r["newest_text"] = K._newest_text(r, 30)
        return r

    def test_outcomes_are_named_still_trading(self):
        for k in ("alive_24h", "alive_7d"):
            self.assertIn("still trading", K.OUTCOME_LABEL[k])
            self.assertNotIn("alive", K.OUTCOME_LABEL[k])
        self.assertEqual(K.OUTCOME_LABEL["alive_7d"], "were still trading 7 days after bonding")

    def test_box_leads_with_the_newest_period_and_says_it_weakened(self):
        lines = K._box_lines(self.rule(), 30)
        self.assertTrue(lines[0].startswith("The effect has weakened lately: on the newest 30 days, tokens still "
                                            "trading 1 h after bonding with a first buyer"), lines[0])
        self.assertIn("in 54 % of cases (n = 2,025; 95 % interval 52 %-56 %), against 36 % for all such tokens "
                      "(n = 4,000).", lines[0])
        self.assertTrue(lines[1].startswith("Over the whole period: 72 % (95 % interval 71 %-73 %, n = 5,706) "
                                            "against 37 %"), lines[1])
        self.assertIn("on the older months, where the rule was found: 82 % (95 % interval 81 %-83 %, n = 3,681)",
                      lines[1])
        self.assertIn("2.54x after 24 h (n = 5,600) and 0.05x after 7 days (n = 5,500)", lines[2])
        self.assertTrue(lines[2].endswith("Not financial advice."))
        self.assertLessEqual(len(lines), 3)

    def test_overlapping_intervals_are_not_called_weaker(self):
        lines = K._box_lines(self.rule(newest=(0.80, 0.78, 0.83, 500)), 30)
        self.assertTrue(lines[0].startswith("On the newest 30 days, tokens still trading 1 h"), lines[0])

    def test_too_few_on_the_newest_period_is_said(self):
        lines = K._box_lines(self.rule(newest=(0.9, 0.6, 0.98, 10)), 30)
        self.assertEqual(lines[0], self.rule()["text"])
        self.assertEqual(lines[1], "Too few such tokens on the newest 30 days to check (n = 10).")

    def test_still_trading_is_not_the_price_holding(self):
        lines = K._box_lines(self.rule("alive_7d"), 30)
        self.assertIn("were still trading 7 days after bonding in 54 %", lines[0])
        self.assertEqual(lines[2], "Still trading does not mean the price held: 7 days after the entry the median "
                                   "price was 0.05x the entry price (n = 5,500), 24 h after it 2.54x (n = 5,600); "
                                   "from the entry to the top: median 3.25x. Not financial advice.")
        r = self.rule("alive_7d")
        box = [b for b in K._boxes([r], [r], [], 10, {}, 0, {}) if b["kind"] == "enter"][0]
        self.assertEqual(box["title"], "In the past: more often still trading 7 days after bonding")
        self.assertNotIn("alive", " ".join([box["title"]] + box["lines"]))

    def test_mentions_window_starts_at_the_earliest_counted_mention(self):
        created = 1_000_000 * H
        te = created + 6 * H
        mts = [created - 3 * DAY + 600, created + 2 * H + 5, created + 3 * DAY]
        rows, win = K._mention_hours(mts, created, te)
        self.assertEqual(win["before_entry"], 2)
        self.assertEqual(win["from"], created - 3 * DAY)
        self.assertEqual(win["to"], created + 7 * DAY)
        self.assertEqual([r["ts"] for r in rows], [created - 3 * DAY, created + 2 * H, created + 3 * DAY])
        # no mention before the entry: the window starts a day before bonding, as before
        rows, win = K._mention_hours([created + 3 * DAY], created, te)
        self.assertEqual((win["from"], win["before_entry"], len(rows)), (created - DAY, 0, 1))
        # cut at max_rows hours: the window ends at the last hour shown
        rows, win = K._mention_hours([created + i * H for i in range(10)], created, te, max_rows=4)
        self.assertEqual(len(rows), 4)
        self.assertEqual(win["to"], created + 4 * H - 1)


class TestJudgeAuditFixture(Base):
    def test_rules_carry_the_newest_sentence_and_price_counts(self):
        held = [r for r in self.d["rules"] if r["held"]]
        self.assertTrue(held)
        for r in held:
            self.assertTrue(r["newest_text"].startswith("On the newest "), r["newest_text"])
            self.assertIn(f"n = {r['newest']['n']:,}", r["newest_text"])
            self.assertIn("base_n", r["newest"])
            self.assertIn("d7_n", r["after"])
        by_id = {r["id"]: r for r in self.d["rules"]}
        for b in self.d["boxes"]:
            for rid in b["rule_ids"]:
                lead = b["lines"][0]
                nt = by_id[rid]["newest_text"]
                self.assertIn(lead, (nt, K.WEAK_LEAD + nt[0].lower() + nt[1:]))
        for b in self.d["boxes"]:
            self.assertNotIn("alive", " ".join([b["title"]] + b["lines"]))

    def test_spot_lines_lead_with_the_newest_period(self):
        """9.12. (verifier): a winner's "Same entry and conditions" line gave the rule's whole period (72 %) while its
        box leads with the newest 30 days (54 %, "the effect has weakened lately"); the line now says what the box
        says, and the whole period only when the newest period has too few tokens."""
        held = [r for r in self.d["rules"] if r["held"]]
        ok = {K._lead(r) or r["text"] for r in held}
        n = 0
        for w in self.d["winners"]:
            for s in w["spot_next"]:
                if s.startswith("Same entry and conditions: "):
                    self.assertIn(s[len("Same entry and conditions: "):], ok, s)
                    n += 1
        self.assertGreater(n, 0)
        by_id = {r["id"]: r for r in self.d["rules"]}
        for b in self.d["boxes"]:
            for rid in b["rule_ids"]:
                if K._lead(by_id[rid]):
                    self.assertEqual(b["lines"][0], K._lead(by_id[rid]))

    def test_winner_mentions_window_and_spot_factors(self):
        n_spot = 0
        for w in self.d["winners"]:
            win = w["mentions_window"]
            self.assertEqual(win["entry_ts"], w["entry"]["ts"])
            self.assertLessEqual(win["from"], w["graduated_ts"] - DAY)
            self.assertTrue(all(win["from"] <= m["ts"] <= win["to"] for m in w["mentions"]))
            rows = {x["slug"]: x for x in self.d["social"]["rows"]}
            self.assertEqual(win["before_entry"], rows[w["slug"]]["mentions_before_entry"])
            for k in K.FKEYS:
                if any(K.FLABEL[k] in s for s in w["spot_next"]):
                    self.assertIn(k, w["spot_factors"])
            n_spot += len(w["spot_factors"])
        self.assertGreater(n_spot, 0)


class TestTested(unittest.TestCase):
    """9.12. (judges: "what made no clear difference"): one measurement per single factor on all launchpads, kept
    next to the rules without changing which rules are found, held or counted."""
    SPLIT = 5000

    def _set(self, eid, age, n_old=400, n_new=100):
        """Records of one entry: calls1 (every 4th) like the rest, creator_dead (the next every 4th) worse, mentions
        known for 10 older tokens only; no other factor is known."""
        out = []
        c, cd, mn = K.FBIT["calls1"], K.FBIT["creator_dead"], K.FBIT["mentions"]
        for newer, n in ((False, n_old), (True, n_new)):
            x2_cd = x2_c = x2_o = 0
            for i in range(n):
                created = self.SPLIT + 10 + i if newer else self.SPLIT - 10 - i
                kind = i % 4
                if kind == 0:     # calls1: 30 % on the older months, like the rest
                    x2 = x2_c < (0.3 * n / 4)
                    x2_c += 1
                elif kind == 1:   # creator_dead: 10 % older, 8 % newest
                    x2 = x2_cd < (n // 40 if not newer else 2)
                    x2_cd += 1
                else:
                    x2 = x2_o < (0.4 * n / 2)
                    x2_o += 1
                fm = (c if kind == 0 else 0) | (cd if kind == 1 else 0)
                om = c | cd | (mn if (not newer and i < 10) else 0)
                fm |= mn if (not newer and i < 5) else 0
                r = (eid, f"P{eid}{int(newer)}{i}", created + age * H, 1.0, 1e5, float(age), x2, True, True, 2.0, 0,
                     1.0, 1.0, None, None, None, None)
                out.append((r, fm, om))
        return out

    def _recs(self):
        recs = {"age_1h": self._set("age_1h", 1), "age_2h": self._set("age_2h", 2),
                "age_6h": self._set("age_6h", 6, n_old=240, n_new=60)}
        lp = {r[K.R_POOL]: "pump.fun" for v in recs.values() for r, _f, _o in v}
        return recs, lp

    def test_measuring_changes_nothing_found(self):
        recs, lp = self._recs()
        found, tried = K._find_rules(recs, lp, self.SPLIT)
        raw = {}
        found2, tried2 = K._find_rules(recs, lp, self.SPLIT, raw)
        self.assertEqual(tried, tried2)
        self.assertEqual(found, found2)
        self.assertTrue(raw["meas"])

    def test_rows(self):
        recs, lp = self._recs()
        raw = {}
        found, _tried = K._find_rules(recs, lp, self.SPLIT, raw)
        rows = K._tested(raw, found, 30, {"dex_paid": {"what": "paid DexScreener orders", "read": 70}})
        keys = [r["key"] for r in rows]
        self.assertEqual(keys, list(K.TESTED_FIRST) + [k for k in K.FKEYS if k not in K.TESTED_FIRST])
        self.assertEqual(keys[:6], ["calls1", "calls2", "good_caller", "tracked_buy", "mentions", "dex_paid"])
        by = {r["key"]: r for r in rows}
        c = by["calls1"]
        self.assertEqual(c["status"], "no_difference")
        # x2 preferred; age_1h and age_2h both have n = 100: the earliest age entry
        self.assertEqual((c["entry"]["id"], c["outcome"]["key"], c["n"]), ("age_1h", "x2_before_half", 100))
        self.assertEqual(c["entry"]["label"], "still trading 1 h after bonding")
        self.assertAlmostEqual(c["rate"], 0.3)
        self.assertLess(c["lo"], 0.3)
        self.assertGreater(c["hi"], 0.3)
        self.assertEqual(c["base"], {"n": 400, "rate": 0.3})
        self.assertEqual(c["newest"]["n"], 25)
        self.assertTrue(c["text"].startswith("On the older months, tokens still trading 1 h after bonding with at "
                                             "least one influencer call before the entry went 2x before halving in "
                                             "30 % of cases (95 % interval "), c["text"])
        self.assertTrue(c["text"].endswith("n = 100), against 30 % for all such tokens (n = 400): no clear "
                                           "difference."), c["text"])
        cd = by["creator_dead"]
        self.assertEqual((cd["status"], cd["held"], cd["entry"]["id"]), ("lower", True, "age_1h"))
        self.assertTrue(cd["text"].endswith(": lower, and it held on the newest 30 days."), cd["text"])
        m = by["mentions"]
        self.assertEqual((m["status"], m["n"], m["rate"]), ("too_few", 5, None))
        self.assertIsNone(m["newest"])
        self.assertTrue(m["text"].startswith("A mention in the free X feed before the entry: too few tokens with this "
                                             "condition to measure (largest n = 5)"), m["text"])
        d = by["dex_paid"]
        self.assertEqual((d["status"], d["n"]), ("too_few", 0))
        self.assertIn("paid orders of past tokens are still being read (70 tokens so far)", d["text"])
        self.assertEqual(d["source"], {"what": "paid DexScreener orders", "read": 70})
        for r in rows:
            self.assertIn(r["status"], ("no_difference", "higher", "lower", "too_few"))
            for k in ("key", "label", "status", "entry", "outcome", "n", "rate", "lo", "hi", "base", "newest",
                      "text"):
                self.assertIn(k, r)
            self.assertEqual(r["label"], K.FLABEL[r["key"]])
            json.dumps(r)

    def test_small_but_clear_difference_is_not_called_no_difference(self):
        """9.12. (review; the synthetic production-size copy: calls1 30 % (29-31 %) against 28 %, n = 7,009): an
        interval clear of the base with less than LIFT is a small difference, not "no clear difference"."""
        raw = {"meas": {("calls1", "age_6h", "x2_before_half"): (7009, 2111, 8998, 2480),
                        ("tracked_buy", "age_6h", "x2_before_half"): (6228, 1743, 8998, 2480),
                        ("mentions", "age_6h", "x2_before_half"): (5000, 1250, 8998, 2480)}, "groups": {}}
        by = {r["key"]: r for r in K._tested(raw, [], 30)}
        c, t, m = by["calls1"], by["tracked_buy"], by["mentions"]
        self.assertEqual((c["status"], c["small"]), ("no_difference", "higher"))
        self.assertGreater(c["lo"], c["base"]["rate"])
        self.assertTrue(c["text"].endswith("against 28 % for all such tokens (n = 8,998): slightly higher, but the "
                                           "difference is under the 1.2x needed for a finding."), c["text"])
        self.assertEqual((t["status"], t["small"]), ("no_difference", None))
        self.assertTrue(t["text"].endswith(": no clear difference."), t["text"])
        self.assertEqual((m["status"], m["small"]), ("no_difference", "lower"))
        self.assertTrue(m["text"].endswith(": slightly lower, but the difference is under the 1.2x needed for a "
                                           "finding."), m["text"])
        for r in by.values():
            if r["status"] != "no_difference":
                self.assertIsNone(r["small"], r["key"])

    def test_found_but_not_held_says_so(self):
        recs, lp = self._recs()
        for v in recs.values():   # the newest creator_dead tokens now do as well as the rest
            for i, (r, fm, om) in enumerate(v):
                if fm & K.FBIT["creator_dead"] and r[K.R_TE] - r[K.R_AGE] * H >= self.SPLIT:
                    v[i] = (r[:K.R_X2] + (True,) + r[K.R_X2 + 1:], fm, om)
        raw = {}
        found, _t = K._find_rules(recs, lp, self.SPLIT, raw)
        cd = {r["key"]: r for r in K._tested(raw, found, 30)}["creator_dead"]
        self.assertEqual((cd["status"], cd["held"]), ("lower", False))
        self.assertTrue(cd["text"].endswith(": lower, but not confirmed on the newest 30 days."), cd["text"])

    def test_source_notes_for_too_few(self):
        src = {"what": "first buyers", "from_ts": 1795000000, "to_ts": 1796600000, "paused_since": "2026-12-08"}
        row = K._tested({"meas": {("fb_good", "age_1h", "x2_before_half"): (3, 1, 50, 10)}, "groups": {}}, [], 30,
                        {"fb_good": src})
        fb = {r["key"]: r for r in row}["fb_good"]
        self.assertEqual(fb["status"], "too_few")
        self.assertEqual(fb["source"], src)
        self.assertIn("first buyers are known only for graduations from 2026-11-18 to 2026-12-06, and their "
                      "collection has been paused since 2026-12-08", fb["text"])

    def test_fixture_has_one_row_per_factor_and_keeps_the_counts(self):
        from unittest import mock
        tmp = tempfile.TemporaryDirectory()
        orig = K._find_rules
        try:
            paths, _f = make_dbs(tmp.name)
            d = K.compute(now=NOW, **paths)
            with mock.patch.object(K, "_find_rules", lambda recs, lp, split, tested=None: orig(recs, lp, split)):
                d0 = K.compute(now=NOW, **paths)    # the same run without the measurements kept
        finally:
            tmp.cleanup()
        self.assertEqual([r["key"] for r in d["tested"]],
                         list(K.TESTED_FIRST) + [k for k in K.FKEYS if k not in K.TESTED_FIRST])
        calls = d["tested"][0]
        self.assertEqual((calls["key"], calls["status"], calls["held"]), ("calls1", "higher", True))
        for k in ("tried", "found", "held_n", "rules", "boxes", "winners", "wallets", "social", "method"):
            self.assertEqual(d[k], d0[k], k)
        self.assertIn("tested", K.SAMPLE)
        self.assertEqual(set(K.SAMPLE["tested"][0]), set(calls))


class TestBondingVerdict(unittest.TestCase):
    """9.12. (judges): the live model's latest test had AUC 0.50 (top 1 % bonded 3 % against 2 %); the box says
    plainly that it was no better than picking at random."""
    LIVE = {"n_test": 6340, "base": 0.02019, "auc": 0.5, "p1": 0.0312, "p5": 0.0284, "od_ts": 1795612353,
            "do_ts": 1795732948, "detail": {"model": {"features": ["kupnja_log"], "w": [0, 0.5]}}}

    def test_random_model_says_so_first(self):
        bb = K._before_bonding({"bond": self.LIVE})
        self.assertIs(bb["reliable"], False)
        self.assertEqual(bb["verdict"], "On its latest test, on pump.fun launches from 2026-11-25 to 2026-11-26, the "
                                        "model was no better than picking at random.")
        boxes = K._boxes([], [], [], 10, {}, 0, bb)
        b = [x for x in boxes if x["kind"] == "before_bonding"][0]
        self.assertEqual(b["title"], "Before bonding: no reliable signal yet")
        self.assertEqual(b["lines"][:2], [bb["verdict"], bb["text"]])

    def test_top_interval_reaching_the_base_rate_is_no_signal(self):
        """9.12. (review): with AUC 0.62 the model ranks better than chance, so the verdict names what failed: its
        top 1 % did not bond clearly more often (the interval reaches down to the base rate)."""
        bb = K._before_bonding({"bond": dict(self.LIVE, auc=0.62)})
        self.assertIs(bb["reliable"], False)
        self.assertEqual(bb["verdict"], "On its latest test, on pump.fun launches from 2026-11-25 to 2026-11-26, the "
                                        "launches it scored highest (its top 1 %) did not bond clearly more often "
                                        "than all launches.")
        bb = K._before_bonding({"bond": dict(self.LIVE, auc=0.62, od_ts=None)})
        self.assertEqual(bb["verdict"], "On its latest test, the launches it scored highest (its top 1 %) did not "
                                        "bond clearly more often than all launches.")

    def test_without_dates(self):
        bb = K._before_bonding({"bond": dict(self.LIVE, od_ts=None, do_ts=None)})
        self.assertEqual(bb["verdict"], "On its latest test, the model was no better than picking at random.")

    def test_a_better_model_keeps_the_wording(self):
        bb = K._before_bonding({"bond": dict(self.LIVE, auc=0.72, base=0.01, p1=0.08, n_test=6000)})
        self.assertIs(bb["reliable"], True)
        self.assertIsNone(bb["verdict"])
        b = [x for x in K._boxes([], [], [], 10, {}, 0, bb) if x["kind"] == "before_bonding"][0]
        self.assertEqual(b["title"], "Before bonding")
        self.assertEqual(b["lines"][0], bb["text"])


if __name__ == "__main__":
    unittest.main()
