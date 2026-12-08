"""The gate on the public Solana lists (8.12., audit liste-6, presjek-1, coin-8): one filtered set for the top list,
the daily lists and the hubs, ranks computed after the filter, the class store written from the same Jupiter response,
and an age that is never an exact count of a floored date. No network."""
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kvaliteta import vrata  # noqa: E402
from ui import coins, coinseo, public  # noqa: E402
from tests.test_coins_offline import tok  # noqa: E402
from tests.seo_kandidati import setUpModule, tearDownModule  # noqa: E402,F401

HUBS = ("/solana-meme-coins", "/hr/solana-meme-coini", "/rug-check", "/hr/provjera", "/how-to-buy", "/hr/kako-kupiti",
        "/solana-meme-coins/trending", "/hr/solana-meme-coini/popularni", "/solana-meme-coins/gainers",
        "/solana-meme-coins/new")


def _list():
    """12 real memes and, in between by market cap, three rows the 7 Dec display filter hid on the main list only:
    two bridged copies and a non-meme by the symbol list (SPX #2, ACT #5, NPC #9 of 15)."""
    out = [tok(f"Meme{i:04d}", f"M{i}", 1e6 * (40 - 3 * i), liq=1e6 * (40 - 3 * i) * 0.02, name=f"Meme {i}")
           for i in range(12)]
    out.append(tok("SpxMint1111", "SPX", 38.5e6, liq=1.7e6, name="SPX6900 (Wormhole)"))
    out.append(tok("ActMint1111", "ACT", 29.5e6, liq=5e5, name="Act I : The AI Prophecy"))
    out.append(tok("NpcMint1111", "NPC", 17.5e6, liq=3e5, name="Non-Playable Coin (Wormhole)"))
    return out


def _ld(html, typ):
    for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        d = json.loads(m)
        if d.get("@type") == typ:
            return d
    return None


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = (coins.DB, os.environ.get("KOL_DB"), os.environ.get("DUGO_DB"), os.environ.get("KVALITETA_DB"),
                    os.environ.get("MIDCAP_DB"))
        coins.DB = os.path.join(self.tmp, "public.db")
        os.environ["KOL_DB"] = os.path.join(self.tmp, "kol.db")
        os.environ["DUGO_DB"] = os.path.join(self.tmp, "dugo.db")
        os.environ["KVALITETA_DB"] = os.path.join(self.tmp, "kvaliteta.db")
        os.environ["MIDCAP_DB"] = os.path.join(self.tmp, "midcap.db")
        os.environ["RENDER_EXTERNAL_URL"] = "https://example.com"
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        public._cache.clear()

    def tearDown(self):
        coins.DB = self.old[0]
        for k, v in zip(("KOL_DB", "DUGO_DB", "KVALITETA_DB", "MIDCAP_DB"), self.old[1:]):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        os.environ.pop("RENDER_EXTERNAL_URL", None)
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        public._cache.clear()


class Rang(Base):
    def test_pick_never_ranks_a_bridged_copy_or_a_non_meme(self):
        got = [t["symbol"] for t in coins.pick(_list())]
        self.assertEqual(len(got), 12)
        for s in ("SPX", "ACT", "NPC"):
            self.assertNotIn(s, got)
        coins.store(coins.pick(_list()), now=int(time.time()))
        self.assertEqual([r["rank"] for r in coins.top()], list(range(1, 13)))

    def test_gold_and_project_tokens_are_not_picked(self):
        lst = [tok("Meme0001", "DOGGO", 30e6, liq=6e5),
               tok("GoldMint11", "XAUt0", 102.4e6, liq=436_500, tags=("verified", "rwa", "commodities"), name="Tether Gold"),
               tok("CardMint11", "CARDS", 115.2e6, liq=2.6e6, tags=("verified", "defi"), name="Collector Crypt"),
               tok("ProjMint11", "PRJ", 50e6, liq=1e6, tags=("verified",), name="Project Token"),
               tok("abcdefpump", "PUMPY", 3e6, tags=("verified",))]
        self.assertEqual([t["symbol"] for t in coins.pick(lst)], ["DOGGO", "PUMPY"])

    def test_thresholds_come_from_the_gate(self):
        self.assertIs(coins.MIN_VOL, vrata.VOL24)
        self.assertIs(coins.MIN_LIQ_SHARE, vrata.UDIO_LIKV)
        with open(coins.__file__) as f:
            src = f.read()
        self.assertNotIn("0.002", src)
        self.assertNotRegex(src, r"MIN_VOL\s*=\s*10")

    def _old_rows(self):
        """Rows as the code before the gate stored them: all 15 ranked, the three hidden ones at 2, 5 and 9."""
        raw = sorted(_list(), key=lambda t: -t["mcap"])
        coins.store(raw, now=int(time.time()))
        self.assertEqual(len(coins.top()), 15)

    def test_shown_filters_and_renumbers(self):
        self._old_rows()
        rows = coins.shown()
        self.assertEqual(len(rows), 12)
        self.assertEqual([r["rank"] for r in rows], list(range(1, 13)))
        self.assertFalse({"SPX", "ACT", "NPC"} & {r["symbol"] for r in rows})

    def test_top_list_ranks_have_no_gaps(self):
        self._old_rows()
        html = public.route("/solana-meme-coins")[1].decode()
        ranks = [int(x) for x in re.findall(r"<td class=mut>(\d+)</td>", html)]
        self.assertEqual(ranks, list(range(1, 13)))
        ld = _ld(html, "ItemList")
        self.assertEqual([e["position"] for e in ld["itemListElement"]], list(range(1, 13)))
        self.assertIn("Top 12 ", html)

    def test_every_hub_shows_the_same_set(self):
        self._old_rows()
        for path in HUBS:
            code, raw, _ = public.route(path)
            html = raw.decode()
            self.assertEqual(code, 200, path)
            main = html.split("<main")[1].split("</main>")[0]
            for bad in ("SPX6900", "Wormhole", "AI Prophecy", "Non-Playable"):
                self.assertNotIn(bad, main, (path, bad))
        rug = public.route("/rug-check")[1].decode()
        nums = [int(x) for x in re.findall(r"<tr data-q=\"[^\"]*\"[^>]*><td>(\d+)</td>", rug)]
        self.assertEqual(nums, list(range(1, 13)))           # the rug hub counts the same 12, ranked the same
        self.assertEqual(len(coinseo.urls()), 2 + len(coinseo.LISTS) + 12 * 3)

    def test_similar_chips_and_landing_board_use_the_shown_set(self):
        """8.12. (integration, vrata handover): the 'similar' chips of a coin page and the landing board read
        coins.shown(), so rows stored before the gate never link from them either."""
        self._old_rows()
        hidden = {r["slug"] for r in coins.top() if r["symbol"] in ("SPX", "ACT", "NPC")}
        self.assertEqual(len(hidden), 3)
        slug = next(r["slug"] for r in coins.shown() if r["symbol"] == "M1")
        code, raw, _ = public.route(f"/coin/{slug}")
        self.assertEqual(code, 200)
        from ui import sitenav
        for html in (raw.decode(), sitenav.coin_board("en")):
            self.assertIn("/coin/", html)
            for h in hidden:
                self.assertNotIn(f"/coin/{h}\"", html, h)

    def test_gate_failure_keeps_the_stored_list(self):
        self._old_rows()
        keep = vrata.klase_za
        vrata.klase_za = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
        try:
            self.assertEqual(len(coins.shown()), 15)
        finally:
            vrata.klase_za = keep


class Klase(Base):
    def test_refresh_writes_the_class_store_from_the_same_response(self):
        data = _list() + [tok("GoldMint11", "XAUt0", 102.4e6, liq=436_500, tags=("verified", "rwa", "commodities"),
                              name="Tether Gold")]
        calls = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake(req, timeout=0):
            calls.append(req.full_url)
            return Resp(json.dumps(data).encode())

        keep = coins.urllib.request.urlopen
        coins.urllib.request.urlopen = fake
        try:
            self.assertEqual(coins.refresh(), 12)
        finally:
            coins.urllib.request.urlopen = keep
        self.assertEqual(calls, [coins.SRC])                       # one request, as before
        k = vrata.klase_za(["GoldMint11", "SpxMint1111", "Meme0001"])
        self.assertEqual(len(k), 3)
        self.assertIn("rwa", k["GoldMint11"]["tags"])
        self.assertTrue(vrata.klasa_svjeza())
        p = vrata.ocijeni({"mint": "GoldMint11", "symbol": "X", "name": "X", "mcap": 1e8, "liq": 4e5, "vol24": 6e4})
        self.assertEqual(p.kod, vrata.NIJE_MEME)

    def test_class_store_failure_never_breaks_the_list(self):
        keep_s, keep_u = vrata.spremi_klase, coins.urllib.request.urlopen

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        vrata.spremi_klase = lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("disk"))
        coins.urllib.request.urlopen = lambda req, timeout=0: Resp(json.dumps(_list()).encode())
        try:
            self.assertEqual(coins.refresh(), 12)
        finally:
            vrata.spremi_klase, coins.urllib.request.urlopen = keep_s, keep_u


class Starost(Base):
    def test_floor_date_is_never_an_exact_age(self):
        t = tok("Giga111111", "GIGA", 11e6)
        t["createdAt"], t["firstPool"] = "2024-06-07T10:22:58.336Z", {"createdAt": "2024-06-10T06:00:28.246Z"}
        self.assertEqual(coins.created_of(t), ("2024-06-07T10:22:58.336Z", 1))
        t2 = tok("Wif1111111", "WIF", 120e6)
        t2["createdAt"], t2["firstPool"] = "2024-06-07T10:15:02.516Z", {"createdAt": "2023-11-20T21:02:44Z"}
        self.assertEqual(coins.created_of(t2), ("2023-11-20T21:02:44Z", 0))
        t3 = tok("New1111111", "NEWY", 5e6)
        t3["createdAt"] = "2026-10-30T00:00:00Z"
        self.assertEqual(coins.created_of(t3), ("2026-10-30T00:00:00Z", 0))
        self.assertEqual(coins.created_of(tok("NoDate1111", "ND", 5e6)), (None, None))

    def test_our_own_older_pool_date_wins(self):
        from veliki import midcap
        con = midcap.connect(os.environ["MIDCAP_DB"])
        bonk = int(time.mktime(time.strptime("2022-12-25", "%Y-%m-%d")))
        con.execute("INSERT INTO tokens (mint, id, symbol, created_ts, member) VALUES ('Bonk111111', 1, 'BONK', ?, 1)",
                    (bonk,))
        con.commit()
        con.close()
        t = tok("Bonk111111", "BONK", 900e6, liq=5e6)
        t["createdAt"] = "2024-06-07T10:15:02.516Z"
        g = tok("Giga111111", "GIGA", 11e6)
        g["createdAt"] = "2024-06-07T10:22:58.336Z"
        coins.store([t, g], now=int(time.time()))
        rows = {r["symbol"]: r for r in coins.top()}
        self.assertEqual(rows["BONK"]["created"][:4], "2022")
        self.assertEqual(rows["BONK"]["created_floor"], 0)
        self.assertEqual(rows["GIGA"]["created_floor"], 1)
        days, at_least = coinseo.age_of(rows["BONK"])
        self.assertFalse(at_least)
        self.assertGreater(days, 1400)
        self.assertTrue(coinseo.age_of(rows["GIGA"])[1])
        self.assertRegex(coinseo.age_text(rows["GIGA"], "en"), r"^older than \d\.\d years$")
        self.assertRegex(coinseo.age_text(rows["GIGA"], "hr"), r"^starije od \d,\d god\.$")
        self.assertRegex(coinseo.age_text(rows["BONK"], "en"), r"^\d\.\d years$")
        rows["GIGA"]["a"] = {}
        age = [v for k, v, _s in coinseo.checks(rows["GIGA"], "en") if k == "age"]
        self.assertEqual(len(age), 1)
        self.assertTrue(age[0].startswith("older than"))
        html = public.route("/rug-check/giga")[1].decode()
        self.assertIn("older than", html)
        self.assertNotRegex(html, r"Age</t[dh]>\s*<td[^>]*>\d+ days")

    def test_old_database_gets_the_column(self):
        con = sqlite3.connect(coins.DB)
        con.executescript("""CREATE TABLE coins (mint TEXT PRIMARY KEY, slug TEXT UNIQUE, symbol TEXT, name TEXT, icon TEXT,
            rank INTEGER, mcap REAL, fdv REAL, price REAL, liq REAL, holders INTEGER, vol24 REAL, chg1h REAL, chg24h REAL,
            buys24 INTEGER, sells24 INTEGER, traders24 INTEGER, organic REAL, created TEXT, audit TEXT, updated INTEGER);
            INSERT INTO coins (mint, slug, symbol, rank, created) VALUES ('Old1111111', 'old', 'OLD', 1, '2024-06-07T10:00:00Z');""")
        con.commit()
        con.close()
        coins.store([tok("New1111111", "NEWY", 5e6)], now=int(time.time()))
        r, _h = coins.coin("old")
        self.assertIsNone(r["created_floor"])                 # the old row is kept, the new column is empty
        self.assertIsNone(r["rank"])


if __name__ == "__main__":
    unittest.main()
