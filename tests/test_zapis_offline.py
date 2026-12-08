"""Zapis istine po tokenu (zapis/pisi.py, zapis/citaj.py; prijedlog 10, korak 1). Offline, temporary databases."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from zapis import citaj, pisi  # noqa: E402

NOW = 1_800_000_000
H, D = 3600, 86400
TROLL = "5UUH9RTDiSpq6HKS6bp4NdU9PNJpXRXuiw6ShBTBhgH2"


def troll_facts(now=NOW):
    """Finding 3: liquidity 881 k (one pool) / 1.6 M (top list) / 1.7 M (class store); holders 68,860 / 219,464."""
    return {"snap": {"ts": now - 60, "px": 0.1, "mc": 100e6, "liq": 881e3, "v24": 2.0e6},
            "token": {"symbol": "TROLL", "pool": "POOL1", "dex": "raydium"},
            "coin": {"ts": now - 2 * H, "symbol": "TROLL", "price": 0.098, "liq": 1.6e6, "mcap": 98e6, "fdv": 98e6,
                     "vol24": 3.1e6, "holders": 68_860},
            "klasa": {"ts": now - H, "symbol": "TROLL", "liq": 1.7e6, "mcap": 99e6, "fdv": 99e6, "vol24": 3.2e6},
            "rc": (now - 5 * H, 219_464)}


class Sastavi(unittest.TestCase):
    def test_troll_one_liquidity_and_one_holder_count(self):
        r = pisi.sastavi(TROLL, troll_facts(), NOW)
        self.assertEqual((r["liq"], r["liq_kind"], r["liq_src"], r["liq_ts"]), (1.7e6, "all", "jup", NOW - H))
        self.assertEqual(r["liq_pool"], 881e3)
        self.assertEqual((r["holders"], r["holders_src"], r["holders_ts"]), (68_860, "jup", NOW - 2 * H))
        self.assertEqual((r["vol24"], r["vol24_kind"]), (3.2e6, "all"))
        self.assertEqual((r["price"], r["price_src"]), (0.1, "dex"))   # the newest reading
        self.assertEqual((r["mcap"], r["mcap_kind"], r["mcap_src"]), (100e6, "mc", "dex"))
        self.assertEqual((r["pool"], r["dex"], r["symbol"]), ("POOL1", "raydium", "TROLL"))
        self.assertEqual(r["kvaliteta"], "ok")

    def test_all_pools_only_while_fresh(self):
        f = troll_facts()
        f["klasa"]["ts"] = f["coin"]["ts"] = NOW - 2 * D
        r = pisi.sastavi(TROLL, f, NOW)
        self.assertEqual((r["liq"], r["liq_kind"], r["liq_src"]), (881e3, "pool", "dex"))
        self.assertIn("jedan_pool", r["kvaliteta"].split(","))

    def test_fdv_only_token(self):
        f = {"coin": {"ts": NOW - H, "price": 1.0, "liq": 5e5, "mcap": None, "fdv": 40e6, "vol24": 1e5}}
        r = pisi.sastavi("M", f, NOW)
        self.assertIsNone(r["mcap"])
        self.assertEqual((r["mcap_kind"], r["fdv"], r["fdv_src"]), ("fdv", 40e6, "jup"))
        self.assertIn("fdv_umjesto_mc", r["kvaliteta"].split(","))

    def test_snap_value_that_is_the_fdv_goes_to_fdv(self):
        # circulating 30 M, diluted 100 M; the batch reading said 101 M: that is the FDV, not the market cap
        f = {"snap": {"ts": NOW - 60, "px": 1.01, "mc": 101e6, "liq": 1e6, "v24": 1e6},
             "coin": {"ts": NOW - H, "price": 1.0, "liq": 2e6, "mcap": 30e6, "fdv": 100e6, "vol24": 1e6}}
        r = pisi.sastavi("M", f, NOW)
        self.assertEqual((r["mcap"], r["mcap_kind"], r["mcap_src"]), (30e6, "mc", "jup"))
        self.assertEqual((r["fdv"], r["fdv_src"]), (101e6, "dex"))

    def test_stale_field_gets_staro(self):
        f = troll_facts()
        f["snap"]["ts"] = NOW - 3 * D
        f["coin"]["ts"] = NOW - 3 * D
        f["klasa"]["ts"] = NOW - 3 * D
        f["rc"] = (NOW - 10 * D, 219_464)
        r = pisi.sastavi(TROLL, f, NOW)
        self.assertIn("staro", r["kvaliteta"].split(","))
        self.assertEqual(set(r["staro"].split(",")), {"price", "mcap", "liq", "vol24", "holders"})
        f = troll_facts()
        f["rc"], f["coin"]["holders"] = (NOW - 10 * D, 219_464), None
        r = pisi.sastavi(TROLL, f, NOW)
        self.assertEqual((r["holders_src"], r["staro"]), ("rc", "holders"))

    def test_missing_everywhere_is_nema_not_zero(self):
        r = pisi.sastavi("M", {}, NOW)
        for k in ("price", "mcap", "fdv", "liq", "vol24", "holders"):
            self.assertIsNone(r[k], k)
        self.assertEqual(r["mcap_kind"], "nema")
        self.assertEqual(r["kvaliteta"], "nema")
        self.assertEqual(set(r["nema"].split(",")), set(pisi.POLJA))

    def test_zero_volume_stays_zero(self):
        f = {"snap": {"ts": NOW - 60, "px": 1.0, "mc": 5e6, "liq": 1e5, "v24": 0}}
        r = pisi.sastavi("M", f, NOW)
        self.assertEqual((r["vol24"], r["vol24_kind"]), (0.0, "pool"))
        self.assertNotIn("vol24", r["nema"] or "")
        f = {"coin": {"ts": NOW - H, "price": 1.0, "liq": 1e5, "mcap": 5e6, "vol24": 0}}
        self.assertEqual(pisi.sastavi("M", f, NOW)["vol24"], 0.0)

    def test_without_jupiter_old_sources_write(self):
        f = {"snap": {"ts": NOW - 60, "px": 2.0, "mc": 8e6, "liq": 3e5, "v24": 4e5}, "rc": (NOW - H, 1234),
             "token": {"symbol": "X", "pool": "P", "dex": "orca"}}
        r = pisi.sastavi("M", f, NOW)
        self.assertEqual((r["liq"], r["liq_kind"], r["mcap"], r["mcap_kind"]), (3e5, "pool", 8e6, "mc"))
        self.assertEqual((r["holders"], r["holders_src"]), (1234, "rc"))
        self.assertEqual(r["kvaliteta"], "jedan_pool")

    def test_one_pool_far_above_all_pools_is_disagreement(self):
        f = troll_facts()
        f["snap"]["liq"] = 9e6
        self.assertIn("izvori_se_ne_slazu", pisi.sastavi(TROLL, f, NOW)["kvaliteta"].split(","))

    def test_holder_order(self):
        f = troll_facts()
        f["census"] = (NOW - 2 * D, 70_000)
        self.assertEqual(pisi.holder_izbor(f, NOW)[:2], (70_000, "census"))
        f["census"] = None
        f["dan"] = (NOW // D * D, 65_000)
        self.assertEqual(pisi.holder_izbor(f, NOW)[:2], (68_860, "jup"))     # fresh Jupiter first
        f["coin"]["ts"] = NOW - 2 * D
        self.assertEqual(pisi.holder_izbor(f, NOW)[:2], (65_000, "day"))     # stale Jupiter after our day
        f["dan"] = None
        self.assertEqual(pisi.holder_izbor(f, NOW)[:2], (219_464, "rc"))
        f["rc"] = None
        self.assertEqual(pisi.holder_izbor(f, NOW)[:2], (68_860, "jup"))     # stale Jupiter last

    def test_same_order_as_paket1_holder_count(self):
        try:
            from tokenstranice.podaci import holder_count
        except ImportError:
            self.skipTest("paket 1 holder_count not in this tree")
        cases = [({"n_holders_jup": 10, "jup_fresh": 1, "hist": [(1, 20)], "rc": {"holders": 30}},
                  {"coin": {"holders": 10, "ts": NOW - H}, "dan": (1, 20), "rc": (NOW, 30)}),
                 ({"n_holders_jup": 10, "jup_fresh": 0, "hist": [(1, 20)], "rc": {"holders": 30}},
                  {"coin": {"holders": 10, "ts": NOW - 2 * D}, "dan": (1, 20), "rc": (NOW, 30)}),
                 ({"n_holders_jup": 10, "jup_fresh": 0, "rc": {"holders": 30}},
                  {"coin": {"holders": 10, "ts": NOW - 2 * D}, "rc": (NOW, 30)}),
                 ({"n_holders_jup": 10, "jup_fresh": 0}, {"coin": {"holders": 10, "ts": NOW - 2 * D}})]
        for h, f in cases:
            self.assertEqual(holder_count(h), pisi.holder_izbor(f, NOW)[:2])


def _db(path, sql, rows=()):
    con = sqlite3.connect(path)
    con.executescript(sql)
    for q, args in rows:
        con.execute(q, args)
    con.commit()
    con.close()


class Prolaz(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.p = {k: os.path.join(d, f"{k}.db") for k in ("midcap", "veliki", "kvaliteta", "public", "dugo")}
        self.out = os.path.join(d, "zapis.db")
        from veliki import midcap
        _db(self.p["midcap"], midcap.SCHEMA, [
            ("INSERT INTO tokens (mint, id, symbol, pool, dex, member) VALUES (?,?,?,?,?,1)",
             (TROLL, 1, "TROLL", "POOL1", "raydium")),
            ("INSERT INTO tokens (mint, id, symbol, pool, dex, member) VALUES (?,?,?,?,?,1)", ("ZERO", 2, "ZR", "P2", "orca")),
            ("INSERT INTO snap (id, ts, px, mc, liq, v24) VALUES (1,?,?,?,?,?)", (NOW - 3 * H, 0.09, 90e6, 800e3, 1e6)),
            ("INSERT INTO snap (id, ts, px, mc, liq, v24) VALUES (1,?,?,?,?,?)", (NOW - 60, 0.1, 100e6, 881e3, 2e6)),
            ("INSERT INTO snap (id, ts, px, mc, liq, v24) VALUES (2,?,?,?,?,?)", (NOW - 60, 1.0, 3e6, 5e4, 0)),
            ("INSERT INTO safety (mint, ts, holders) VALUES (?,?,?)", (TROLL, NOW - 9 * D, 100_000)),
            ("INSERT INTO safety (mint, ts, holders) VALUES (?,?,?)", (TROLL, NOW - 5 * H, 219_464))])
        from ui import coins
        _db(self.p["public"], coins.SCHEMA, [
            ("INSERT INTO coins (mint, slug, symbol, rank, mcap, fdv, price, liq, holders, vol24, updated) VALUES "
             "(?,?,?,?,?,?,?,?,?,?,?)", (TROLL, "troll", "TROLL", 40, 98e6, 98e6, 0.098, 1.6e6, 68_860, 3.1e6, NOW - 2 * H)),
            ("INSERT INTO coins (mint, slug, symbol, rank, mcap, fdv, price, liq, holders, vol24, updated) VALUES "
             "(?,?,?,?,?,?,?,?,?,?,?)", ("FDVONLY", "fdvonly", "FD", 41, None, 40e6, 1.0, 5e5, 900, 1e5, NOW - H))])
        _db(self.p["kvaliteta"], "CREATE TABLE klasa (mint TEXT PRIMARY KEY, symbol TEXT, name TEXT, tags TEXT, "
                                 "launchpad TEXT, liq REAL, mcap REAL, fdv REAL, vol24 REAL, traders24 INTEGER, ts INTEGER);",
            [("INSERT INTO klasa (mint, symbol, liq, mcap, fdv, vol24, ts) VALUES (?,?,?,?,?,?,?)",
              (TROLL, "TROLL", 1.7e6, 99e6, 99e6, 3.2e6, NOW - H))])
        _db(self.p["veliki"], "CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT);",
            [("INSERT INTO kv VALUES ('list', ?)", (json.dumps({"tokens": [{"mint": "LISTONLY", "symbol": "LO"}]}),))])
        _db(self.p["dugo"], "CREATE TABLE holders (mint TEXT, day INTEGER, n INTEGER, PRIMARY KEY (mint, day));")
        self.logs = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_pass(self, paths=None):
        return pisi.prolaz(NOW, log=self.logs.append, path=self.out, paths=paths or self.p)

    def test_pass_writes_one_row_per_page_token(self):
        res = self.run_pass()
        self.assertEqual((res["tokeni"], res["zapisano"]), (4, 4))
        rows = citaj.za_tokene([TROLL, "ZERO", "FDVONLY", "LISTONLY"], path=self.out, now=NOW)
        t = rows[TROLL]
        self.assertEqual((t["liq"], t["liq_kind"], t["holders"], t["holders_src"]), (1.7e6, "all", 68_860, "jup"))
        self.assertEqual((t["price"], t["price_ts"]), (0.1, NOW - 60))   # the newest snap row
        self.assertEqual((rows["ZERO"]["vol24"], rows["ZERO"]["liq_kind"]), (0.0, "pool"))
        self.assertEqual((rows["FDVONLY"]["mcap"], rows["FDVONLY"]["mcap_kind"]), (None, "fdv"))
        self.assertEqual(rows["LISTONLY"]["kvaliteta"], "nema")
        self.run_pass()   # a second pass updates in place
        con = sqlite3.connect(self.out)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM zapis").fetchone()[0], 4)
        con.close()

    def test_jupiter_list_missing_still_writes(self):
        p = dict(self.p, kvaliteta=os.path.join(self.tmp.name, "nope.db"), public=os.path.join(self.tmp.name, "no.db"))
        res = self.run_pass(p)
        self.assertEqual(res["zapisano"], 3)   # midcap members + the veliki list
        t = citaj.za_token(TROLL, path=self.out, now=NOW)
        self.assertEqual((t["liq"], t["liq_kind"], t["holders"], t["holders_src"]), (881e3, "pool", 219_464, "rc"))

    def test_census_hook_comes_first(self):
        con = pisi.connect(self.out)
        con.execute("INSERT INTO census VALUES ('solana', ?, 71000, ?)", (TROLL, NOW - D))
        con.commit()
        con.close()
        self.run_pass()
        t = citaj.za_token(TROLL, path=self.out, now=NOW)
        self.assertEqual((t["holders"], t["holders_src"]), (71_000, "census"))

    def test_no_sources_at_all_never_raises(self):
        p = {k: os.path.join(self.tmp.name, f"missing-{k}.db") for k in self.p}
        self.assertEqual(self.run_pass(p)["zapisano"], 0)


class Citaj(unittest.TestCase):
    def test_missing_database_or_row_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "zapis.db")
            self.assertIsNone(citaj.za_token(TROLL, path=path))
            self.assertEqual(citaj.za_tokene([TROLL], path=path), {})
            con = pisi.connect(path)
            pisi.spremi(con, [pisi.sastavi(TROLL, troll_facts(), NOW)])
            con.close()
            self.assertIsNone(citaj.za_token("OTHER", path=path))
            self.assertIsNone(citaj.za_token(TROLL, chain="bsc", path=path))
            r = citaj.za_token(TROLL, path=path, now=NOW + 3 * 60)
            self.assertEqual(r["liq_kind"], "all")
            self.assertEqual(r["prikaz"]["hr"]["izvor"]["liq"], "izvor: Jupiter, svi poolovi, prije 1 h")
            self.assertEqual(r["prikaz"]["en"]["izvor"]["liq"], "source: Jupiter, all pools, 1 h ago")
            self.assertEqual(r["prikaz"]["hr"]["liq"], "$1,7M")
            self.assertEqual(r["prikaz"]["en"]["holders"], "68,860")

    def test_display_has_no_thresholds_and_dash_for_missing(self):
        r = pisi.sastavi("M", {}, NOW)
        p = citaj.prikaz(r, "hr", NOW)
        self.assertEqual(p["mcap"], "–")
        self.assertEqual(p["izvor"]["liq"], "nema podatka")
        z = citaj.prikaz(pisi.sastavi("M", {"snap": {"ts": NOW - 240, "px": 1e-5, "mc": 1e7, "liq": 1e5, "v24": 0}},
                                      NOW), "hr", NOW)
        self.assertEqual(z["vol24"], "$0")
        self.assertEqual(z["price"], "$0,00001000")
        self.assertEqual(z["izvor"]["liq"], "izvor: DexScreener, jedan pool, prije 4 min")
        f = citaj.prikaz(pisi.sastavi("M", {"coin": {"ts": NOW - H, "fdv": 4e7}}, NOW), "en", NOW)
        self.assertEqual(f["mcap"], "–")
        self.assertIn("FDV", f["izvor"]["mcap"])
        for lang in ("hr", "en"):
            text = json.dumps(citaj.prikaz(pisi.sastavi(TROLL, troll_facts(), NOW), lang, NOW)["izvor"],
                              ensure_ascii=False)
            self.assertFalse(re.search(r"%|prag|threshold|census|Helius|Birdeye|\.db", text), text)


class CitajReview(unittest.TestCase):
    def test_record_the_writer_stopped_refreshing_reads_as_stale(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "zapis.db")
            con = pisi.connect(path)
            pisi.spremi(con, [pisi.sastavi(TROLL, troll_facts(), NOW)])
            con.close()
            self.assertEqual(citaj.za_token(TROLL, path=path, now=NOW)["kvaliteta"], "ok")
            r = citaj.za_token(TROLL, path=path, now=NOW + 3 * D)
            self.assertEqual(r["kvaliteta"], "staro")
            self.assertEqual(set(r["staro_lista"]), {"price", "mcap", "liq", "vol24", "holders"})
            self.assertIn("staro", r["kvaliteta_lista"])
            self.assertNotIn("ok", r["kvaliteta_lista"])

    def test_rounding_never_shows_a_thousand_of_a_unit(self):
        self.assertEqual(citaj.usd(999_999, "en"), "$1.0M")
        self.assertEqual(citaj.usd(99_960, "en"), "$100k")
        self.assertEqual(citaj.usd(999.6, "hr"), "$1,0k")
        self.assertEqual(citaj.usd(0, "en"), "$0")
        self.assertEqual(citaj.cijena(123.456, "en"), "$123.5")
        self.assertEqual(citaj.cijena(12.3456, "hr"), "$12,35")
        self.assertEqual(citaj.cijena(999.96, "en"), "$1,000")


class NobodyTrades(unittest.TestCase):
    def test_only_zapis_and_its_tests_import_it(self):
        bad = []
        for dp, dn, fn in os.walk(ROOT):
            dn[:] = [x for x in dn if not x.startswith(".") and x not in ("zapis", "tests", "__pycache__")]
            for f in fn:
                if f.endswith(".py"):
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        if re.search(r"^\s*(from zapis\b|import zapis\b)", fh.read(), re.M):
                            bad.append(os.path.join(dp, f))
        self.assertEqual(bad, [])

    def test_no_network_in_the_package(self):
        for f in ("pisi.py", "citaj.py"):
            with open(os.path.join(ROOT, "zapis", f), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotRegex(src, r"(?m)^\s*(import|from)\s+(urllib\.request|requests|http\.client|dexscreener)\b")
            self.assertNotIn("token_pairs(", src)


if __name__ == "__main__":
    unittest.main()
