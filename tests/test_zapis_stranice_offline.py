"""Stranice tokena čitaju zapis (zapis/; prijedlog 10, korak 2): javna stranica tokena (EN i HR, midcap i top 100),
blok u aplikaciji (/token/...) i odgovor javnog API-ja ispisuju JEDNU vrijednost po polju.

  - bez zapis.db, s praznom tablicom ili bez retka za token: stranica je kakva je bila (provjereno prvo: to je stanje
    produkcije od deploya do prvog prolaza pisača)
  - token nalik TROLL-u (jedan pool 600k, lista 1,6M, klasa 1,7M; holderi 68.860 / 219.464 / naš dnevni broj): jedna
    likvidnost i jedan broj holdera na javnoj stranici (EN i HR), u aplikaciji i u API-ju
  - token kojem znamo samo FDV: piše "potpuno razrijeđena vrijednost" / "fully diluted value", nikad tržišna vrijednost
  - zastario zapis: vrijednost starim putem, uz vrijeme te vrijednosti
  - token kojeg nema ni u jednom izvoru: crtica, nikad 0
  - volumen 0 je "$0"
  - ništa što odlučuje o trgovanju ne čita zapis (tests/test_zapis_offline.py, NobodyTrades)
Bez mreže, privremene baze."""
import contextlib
import os
import re
import sqlite3
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_tokenstranice_offline as TT  # noqa: E402
from tokenstranice import podaci, store as TS  # noqa: E402
from ui import javniapi, public, tokenstranica  # noqa: E402
from zapis import citaj, pisi  # noqa: E402

D, H, NOW, A, P, V = TT.D, 3600, TT.NOW, TT.A, TT.P, TT.V
NEMA = "Nema" + "x" * 36 + "pump"                           # a token no source knows
NB = " "
# the three liquidity readings and the holder counts of one token, each written so that no other number of the
# fixture pages can be mistaken for it
LIQ_POOL, LIQ_LIST, LIQ_KLASA = ("$600.0k", "$600,0k", f"600k{NB}$"), ("$1.6M", "$1,6M", f"1,6M{NB}$"), \
    ("$1.7M", "$1,7M", f"1,7M{NB}$")
HOLD_JUP, HOLD_RC, HOLD_DAY = ("68,860", "68.860", f"68{NB}860"), ("219,464", "219.464", f"219{NB}464"), \
    ("4,000", "4.000", f"4{NB}000")


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def troll_like(now=NOW, **over):
    """Token A's facts the way finding 3 found TROLL: three liquidity readings, three holder counts."""
    f = {"snap": {"ts": now - 60, "px": 0.012, "mc": 12e6, "liq": 600e3, "v24": 2e6},
         "token": {"symbol": "MIDA", "pool": "POOL1", "dex": "raydium"},
         "coin": {"ts": now - 2 * H, "symbol": "MIDA", "price": 0.0119, "liq": 1.61e6, "mcap": 11.8e6, "fdv": 11.8e6,
                  "vol24": 3.1e6, "holders": 68_860},
         "klasa": {"ts": now - H, "symbol": "MIDA", "liq": 1.73e6, "mcap": 11.9e6, "fdv": 11.9e6, "vol24": 3.2e6},
         "rc": (now - 5 * H, 219_464), "dan": (now // D * D, 4000)}
    f.update(over)
    return f


class Base(TT.Base):
    """The token-page fixtures (A: a midcap read from one $600k pool, RugCheck 4,321 holders, our daily count 4,000;
    P: the top 100 coin PENG, $3M across all pools, 50,000 holders) plus the record's own database."""

    def setUp(self):
        self._zenv = {k: os.environ.get(k) for k in ("ZAPIS_DB", "KVALITETA_DB", "DATA_DIR", "PUBLIC_DB")}
        super().setUp()
        os.environ.pop("DATA_DIR", None)
        self.zpath = os.path.join(self.d, "zapis.db")
        os.environ["ZAPIS_DB"] = self.zpath
        os.environ["KVALITETA_DB"] = os.path.join(self.d, "kvaliteta-nema.db")
        javniapi._CACHE.clear() if hasattr(javniapi, "_CACHE") else None

    def tearDown(self):
        super().tearDown()
        for k, v in self._zenv.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def put(self, mint, facts, now=NOW):
        con = pisi.connect(self.zpath)
        try:
            pisi.spremi(con, [pisi.sastavi(mint, facts, now)])
        finally:
            con.close()
        public._cache.clear()

    def ctx(self, now=NOW):
        c = podaci.Ctx(now=now, paths=self.paths)
        self.addCleanup(c.close)
        return c

    def page_row(self, mint):
        con = TS.ro()
        try:
            return TS.page(con, mint=mint)
        finally:
            con.close()

    def pages(self, slug):
        return {lang: self.html(path)[1] for lang, path in (("en", f"/coin/{slug}"), ("hr", f"/hr/coin/{slug}"))}

    def app(self, mint, pair=None, rc_holders=219_464):
        """The app's token page (ui/pages.token) with a live DexScreener pair of one $600k pool and the safety check's
        holder count: the two numbers that page printed next to the token-page block's own."""
        from ui import data, evidence, pages, tokenchart
        if pair is None:
            pair = {"url": "https://dexscreener.com/solana/pair", "dexId": "raydium",
                    "baseToken": {"name": "Mida Coin", "symbol": "MIDA"}, "priceUsd": "0.0121", "marketCap": 12_100_000,
                    "fdv": 12_100_000, "liquidity": {"usd": 600_000}, "volume": {"h1": 41_000},
                    "txns": {"h1": {"buys": 166, "sells": 78}}, "priceChange": {"m5": 0.2, "h1": 1.4, "h6": 2.2, "h24": 4.5},
                    "pairCreatedAt": (time.time() - 120 * D) * 1000}
        rug = {"mint": mint, "symbol": "MIDA", "verdict": "PROLAZI", "score": 94, "checked_at": NOW - 600, "top10_pct": 18.5,
               "data": {"name": "Mida Coin", "hard_fails": [], "flags": [], "positives": [], "authorities": {},
                        "holders": {"top10_pct": 18.5}}}
        top = {mint: {"verdict": "prosao", "rc": {"holders": rc_holders, "top10": 18.5}, "safety": {}, "state": {}}}
        patches = [mock.patch.object(data, "event_tokens", return_value=[]),
                   mock.patch.object(data, "hype_signals", return_value=[]),
                   mock.patch.object(data, "rug_reports", return_value=[rug]),
                   mock.patch.object(data, "paper_candidates", return_value=[]),
                   mock.patch.object(data, "sightings", return_value=[]),
                   mock.patch.object(data, "token_pulse", return_value=[]),
                   mock.patch.object(data, "hype_snapshots", return_value=[]),
                   mock.patch.object(data, "token_tier", return_value=None),
                   mock.patch.object(data, "q", return_value=[]),
                   mock.patch.object(evidence, "live_pair", return_value=pair),
                   mock.patch.object(evidence, "details", return_value=(0, {})),
                   mock.patch.object(evidence, "tweets", return_value=(0, [])),
                   mock.patch.object(tokenchart, "calls", return_value=[]),
                   mock.patch("ui.kol.token_section", return_value=""),
                   mock.patch("ui.quickbuy.dugo_info", return_value=(None, None)),
                   mock.patch("ui.pages._token_status", return_value=None),
                   mock.patch("ui.tocnost.log", return_value=None),
                   mock.patch("topcheck.store.read_all", return_value=top),
                   mock.patch("rugfilter.archive.get", return_value=None),
                   mock.patch("rugfilter.archive.recovered", return_value=None),
                   mock.patch("rugfilter.collapse.peaks", return_value={}),
                   mock.patch("live.pulse.token_html", return_value="")]
        with contextlib.ExitStack() as st:
            for x in patches:
                st.enter_context(x)
            return pages.token(mint, {})[1]

    def api(self, mint, market=None):
        m = {"price": 0.0121, "mcap": 12.1e6, "fdv": 12.1e6, "liq": 600e3, "vol_h24": 2e6, "ch_h1": 1.4, "ch_h24": 4.5}
        with mock.patch("ui.mcpapi._hygiene", side_effect=lambda rows, *a, **k: (rows, [])):
            code, out = javniapi.token_result(mint, fresh=False, now=NOW, market=m if market is None else market)
        self.assertEqual(code, 200)
        return out

    def has(self, html, variants):
        return any(v in html for v in variants)


# ---------- the state of production between the deploy and the first writer pass --------------------------------------

class NoRecord(Base):
    def renders(self):
        self.refresh()
        out = {}
        for slug in ("mida", "peng"):
            out.update({f"{slug}/{lang}": h for lang, h in self.pages(slug).items()})
        out["block"] = tokenstranica.private_html(A, {})
        out["app"] = re.sub(r'data-ts="\d+"', "", self.app(A))
        out["api"] = self.api(A)
        return out

    def test_missing_database_empty_table_and_missing_row_are_the_same_page(self):
        self.assertFalse(os.path.exists(self.zpath))
        missing = self.renders()
        self.assertFalse(os.path.exists(self.zpath))                 # a page never creates the record's database
        pisi.connect(self.zpath).close()                             # the scheduler's first run: empty tables
        empty = self.renders()
        self.put(V, {"snap": {"ts": NOW - 60, "px": 1.0, "mc": 5e6, "liq": 1e5, "v24": 1e4}})   # rows of other tokens
        other = self.renders()
        with open(self.zpath, "wb") as f:                            # and a file that is not a database at all
            f.write(b"not a database")
        broken = self.renders()
        for k in missing:
            self.assertEqual(missing[k], empty[k], k)
            self.assertEqual(missing[k], other[k], k)
            self.assertEqual(missing[k], broken[k], k)

    def test_without_a_record_every_number_is_the_old_path(self):
        """What the page printed before the record existed (tests/test_wp_coin_offline.py pins the rest)."""
        r = self.renders()
        nw = podaci.now_of(self.ctx(), A)
        self.assertNotIn("zapis", nw)
        self.assertEqual((nw["liq"], nw["vol24"], nw["mcap"], nw["src"]), (600e3, 2e6, 12e6, "dex"))
        v = podaci.liq_view(nw)
        self.assertEqual((v["liq"], v["liq_kind"], v["vol24_kind"]), (600e3, "pool", "pool"))
        self.assertNotIn("pad", v)
        self.assertNotIn("mcap_kind", v)
        self.assertNotIn("zapis", self.page_row(A)["data"]["now"])
        self.assertNotIn("zapis", self.page_row(A)["data"]["holders"])
        self.assertEqual(podaci.holder_info(self.page_row(A)["data"]["holders"]),
                         {"n": 4000, "kind": "day", "ts": NOW // D * D, "pad": 0})
        en, hr = r["mida/en"], r["mida/hr"]
        self.assertIn("<b>$600.0k</b><span>Liquidity (one pool)</span>", en)
        self.assertIn("<b>$600,0k</b><span>Likvidnost (jedan pool)</span>", hr)
        self.assertIn("<b>$12.0M</b><span>Market cap</span>", en)
        self.assertNotIn(">Liquidity</b>", en)    # 9.12. (proposal 6): the static 14-day chart without axes is gone
        self.assertIn('class="gf"', en)           # one real chart instead
        self.assertIn("Holders (our daily count)", en)
        self.assertIn("The holder count moved from", text(en))                # as before
        for page in (en, hr, r["peng/en"], r["peng/hr"], r["block"]):
            self.assertNotIn(" as of ", text(page))
            self.assertNotIn("stanje ", text(page))
            self.assertNotIn("iluted", page)
            self.assertNotIn("razrijeđen", page)
        self.assertIn("<b>$3.0M</b><span>Liquidity (all pools)</span>", r["peng/en"])
        self.assertIn("<b>50,000</b><span>Holders</span>", r["peng/en"])
        app = r["app"]
        self.assertIn(f"<span>Likvidnost</span><b>600k{NB}$</b>", app)
        self.assertIn(f"<span>Holderi</span><b>219{NB}464</b>", app)                # the safety check's count, and
        self.assertIn("<td>Holderi (naše dnevno brojanje)</td><td class=n><b>4.000</b></td>", app)   # the block's own
        self.assertIn(f'<div class="tkp-px">12,1M{NB}$</div>', app)
        self.assertEqual(r["api"], {"token": A, "risk": "unknown", "late": False, "reasons": [],
                                    "market_cap_usd": 12100000.0, "liquidity_usd": 600000.0, "as_of": NOW})

    def test_api_answer_for_a_token_without_a_record_has_no_new_field(self):
        pisi.connect(self.zpath).close()
        self.assertEqual(sorted(self.api(A)), ["as_of", "late", "liquidity_usd", "market_cap_usd", "reasons", "risk",
                                               "token"])


# ---------- finding 3: one liquidity and one holder count ----------------------------------------------------------------

class Troll(Base):
    def setUp(self):
        super().setUp()
        self.put(A, troll_like())
        self.refresh()

    def test_record_and_view(self):
        z = citaj.za_token(A, path=self.zpath, now=NOW)
        self.assertEqual((z["liq"], z["liq_kind"], z["liq_pool"], z["holders"], z["holders_src"], z["kvaliteta"]),
                         (1.73e6, "all", 600e3, 68_860, "jup", "ok"))
        nw = podaci.now_of(self.ctx(), A)
        self.assertEqual((nw["liq"], nw["vol24"], nw["mcap"], nw["src"]), (600e3, 2e6, 12e6, "dex"))   # the stored fields
        self.assertEqual(nw["zapis"]["staro"], [])
        v = podaci.liq_view(nw)
        self.assertEqual((v["liq"], v["liq_kind"], v["liq_pool"], v["vol24"], v["vol24_kind"], v["mcap"], v["mcap_kind"]),
                         (1.73e6, "all", 600e3, 3.2e6, "all", 12e6, "mc"))
        self.assertEqual(v["liq_agree"], 0)                                   # 2.9 times apart: no verdict on depth
        self.assertNotIn("pad", v)
        self.assertEqual(podaci.liq_view(v), v)                              # a view stays a view
        d = self.page_row(A)["data"]
        self.assertEqual(podaci.holder_info(d["holders"]), {"n": 68_860, "kind": "jup", "ts": NOW - 2 * H, "pad": 0})
        self.assertEqual(podaci.holder_count(d["holders"]), (68_860, "jup"))
        row = self.page_row(A)                                                # what the sitemap rule reads is untouched
        self.assertEqual((row["data"]["now"]["liq"], row["data"]["now"]["vol24"], row["mcap"], row["vol24"]),
                         (600e3, 2e6, 12e6, 2e6))

    def test_public_page_en_and_hr_has_one_liquidity_and_one_holder_count(self):
        pg = self.pages("mida")
        en, hr = pg["en"], pg["hr"]
        self.assertIn("<b>$1.7M</b><span>Liquidity (all pools)</span>", en)
        self.assertIn("<b>$1,7M</b><span>Likvidnost (svi poolovi)</span>", hr)
        self.assertIn("<b>$3.2M</b><span>24h volume</span>", en)
        self.assertIn("<b>$3,2M</b><span>Volumen 24 h</span>", hr)
        self.assertIn("$1.7M of liquidity", text(en))                         # the lead
        self.assertIn("$1,7M likvidnosti", text(hr))
        self.assertIn("Holders (Jupiter's count)", en)
        self.assertIn("Holderi (broji Jupiter)", hr)
        for lang, page in pg.items():
            self.assertTrue(self.has(page, LIQ_KLASA), lang)
            self.assertTrue(self.has(page, HOLD_JUP), lang)
            for other in (LIQ_POOL, LIQ_LIST, HOLD_RC, HOLD_DAY, ("4,321", "4.321"), ("4,090", "4.090")):
                self.assertFalse(self.has(page, other), (lang, other))
            self.assertNotIn(">Liquidity</b>", page)                          # the one pool's chart would be a second one
            self.assertNotIn(">Likvidnost</b>", page)
            self.assertNotIn("holder count moved", text(page))                # a history of another count
            self.assertNotIn("Broj holdera promijenio", text(page))
            self.assertNotIn(" as of ", text(page))
            self.assertNotIn("stanje ", text(page))
            self.assertNotRegex(page, r"jedan_pool|izvori_se_ne_slazu|staro|zapis")   # no internal word on the page

    def test_app_page_has_one_liquidity_and_one_holder_count(self):
        app = self.app(A)
        self.assertIn(f"<span>Likvidnost (svi poolovi)</span><b>1,7M{NB}$</b>", app)
        self.assertIn(f"<span>Holderi</span><b>68{NB}860</b>", app)
        self.assertIn("<td>Holderi</td><td class=n><b>68.860</b></td>", app)   # the block: same count
        self.assertIn("$1,7M", text(app))                                     # the block's sentence: same liquidity
        self.assertIn(f'<div class="tkp-px">12,1M{NB}$</div>', app)           # the live pair's market cap, as before
        self.assertIn("$12,1M", text(app))                                    # and the block reads that one
        for other in (LIQ_POOL, LIQ_LIST, HOLD_RC, HOLD_DAY, ("4.321", f"4{NB}321"), ("$12,0M",)):
            self.assertFalse(self.has(app, other), other)
        self.assertNotIn(">Likvidnost</b>", app)
        self.assertIn(">Kupi</button>", app)                                  # the buy button is where it was

    def test_api_has_one_liquidity_and_one_holder_count(self):
        out = self.api(A)
        self.assertEqual((out["liquidity_usd"], out["liquidity_pools"], out["holders"], out["market_cap_usd"]),
                         (1730000.0, "all", 68_860, 12000000.0))
        self.assertNotIn("fully_diluted_value_usd", out)
        self.assertEqual(sorted(out), ["as_of", "holders", "late", "liquidity_pools", "liquidity_usd", "market_cap_usd",
                                       "reasons", "risk", "token"])
        txt = str(out)
        for bad in ("600000", "1610000", "219464", "4321", "jup", "klasa", "zapis", "staro"):
            self.assertNotIn(bad, txt, bad)

    def test_api_risk_verdict_still_reads_the_live_market(self):
        seen = {}

        def hyg(rows, *a, **k):
            seen.update(rows[0]["market"])
            return rows, []
        with mock.patch("ui.mcpapi._hygiene", side_effect=hyg):
            javniapi.token_result(A, fresh=False, now=NOW, market={"mcap": 12.1e6, "liq": 600e3, "ch_h1": 1, "ch_h24": 2})
        self.assertEqual((seen["market_cap_usd"], seen["liquidity_usd"]), (12.1e6, 600e3))


class TrollTop100(Base):
    """The top 100 page (ui/public.coin_page): the list row says $3.0M, the newer class store $3.4M, one pool $100k."""

    def setUp(self):
        super().setUp()
        self.put(P, {"snap": {"ts": NOW - 600, "px": 0.03, "mc": 500e6, "liq": 100e3, "v24": 400e3},
                     "coin": {"ts": NOW, "symbol": "PENG", "price": 0.03, "liq": 3e6, "mcap": 500e6, "fdv": 500e6,
                              "vol24": 2e6, "holders": 50_000},
                     "klasa": {"ts": NOW + 60, "symbol": "PENG", "liq": 3.4e6, "mcap": 500e6, "fdv": 500e6, "vol24": 2.6e6},
                     "rc": (NOW - 3600, 200_000)}, now=NOW + 60)
        self.refresh()

    def test_one_liquidity_and_one_holder_count_en_and_hr(self):
        pg = self.pages("peng")
        self.assertIn("<b>$3.4M</b><span>Liquidity (all pools)</span>", pg["en"])
        self.assertIn("<b>$3,4M</b><span>Likvidnost (svi poolovi)</span>", pg["hr"])
        self.assertIn("<b>50,000</b><span>Holders</span>", pg["en"])
        self.assertIn("<b>50.000</b><span>Holderi</span>", pg["hr"])
        self.assertIn("$3.4M of liquidity", text(pg["en"]))                   # the lead, the rug check, the text below
        self.assertIn("$3,4M likvidnosti", text(pg["hr"]))
        self.assertIn("<b>$2.6M</b><span>24h volume</span>", pg["en"])
        for lang, page in pg.items():
            for other in (("$3.0M", "$3,0M"), ("$100.0k", "$100,0k"), ("200,000", "200.000"), ("$2.0M", "$2,0M")):
                self.assertFalse(self.has(page, other), (lang, other))
            self.assertNotIn(" as of ", text(page))
            self.assertNotIn("stanje ", text(page))

    def test_a_count_of_our_own_replaces_jupiters_and_its_history(self):
        con = pisi.connect(self.zpath)
        con.execute("INSERT INTO census VALUES ('solana', ?, 61234, ?)", (P, NOW - D))
        con.commit()
        con.close()
        lines = []
        pisi.prolaz(now=NOW + 60, log=lines.append, path=self.zpath)          # the real writer on the fixture databases
        self.assertEqual(citaj.za_token(P, path=self.zpath, now=NOW + 60)["holders_src"], "census", lines)
        public._cache.clear()
        pg = self.pages("peng")
        self.assertIn("<b>61,234</b><span>Holders (our on-chain count)</span>", pg["en"])
        self.assertIn("<b>61.234</b><span>Holderi (naše brojanje na lancu)</span>", pg["hr"])
        for page in pg.values():
            self.assertFalse(self.has(page, ("50,000", "50.000")))
            self.assertNotIn("holder count moved", text(page))


# ---------- a token of which only the fully diluted value is known ------------------------------------------------------

class FdvOnly(Base):
    def setUp(self):
        super().setUp()
        self.put(A, {"snap": {"ts": NOW - 60, "px": 0.012, "mc": None, "liq": 600e3, "v24": 2e6},
                     "token": {"symbol": "MIDA"},
                     "coin": {"ts": NOW - H, "symbol": "MIDA", "price": 0.012, "liq": None, "mcap": None, "fdv": 40e6,
                              "vol24": None, "holders": None}})
        self.refresh()

    def test_record(self):
        z = citaj.za_token(A, path=self.zpath, now=NOW)
        self.assertEqual((z["mcap"], z["mcap_kind"], z["fdv"]), (None, "fdv", 40e6))
        v = podaci.liq_view(podaci.now_of(self.ctx(), A))
        self.assertEqual((v["mcap"], v["mcap_kind"], v["fdv"]), (None, "fdv", 40e6))
        self.assertEqual(self.page_row(A)["data"]["hist"]["mc"], [])          # no market cap history from an FDV
        self.assertEqual(self.page_row(A)["mcap"], 12e6)                      # the stored column: the collector's, as before

    def test_public_page_says_fully_diluted_value_never_market_cap(self):
        pg = self.pages("mida")
        en, hr = pg["en"], pg["hr"]
        self.assertIn("<b>$40.0M</b><span>Fully diluted value</span>", en)
        self.assertIn("<b>$40,0M</b><span>Potpuno razrijeđena vrijednost</span>", hr)
        # 9.12. (proposal 6, two screens): the lead sentence carries no numbers any more; the three record numbers
        # stand once each, in the cards, so the FDV is named there and nowhere as a market cap
        self.assertNotIn("with a fully diluted value of", text(en))
        self.assertNotIn("s potpuno razrijeđenom vrijednošću", text(hr))
        self.assertIn('content="Mida Coin (MIDA) on Solana: fully diluted value $40.0M', en)
        self.assertIn('content="Mida Coin (MIDA) na Solani: potpuno razrijeđena vrijednost $40,0M', hr)
        for page in pg.values():
            self.assertNotIn("<span>Market cap</span>", page)
            self.assertNotIn("<span>Tržišna vrijednost</span>", page)
            self.assertNotIn(">Market cap</b>", page)                         # no market cap chart either
            self.assertNotIn(">Tržišna vrijednost</b>", page)
            t = text(page)
            for bad in ("market cap of", "s tržišnom vrijednošću", "of the market cap", "tržišne vrijednosti",
                        "$12.0M", "$12,0M"):
                self.assertNotIn(bad, t, bad)

    def test_app_page_names_the_fdv(self):
        pair = {"url": "u", "dexId": "raydium", "baseToken": {"name": "Mida Coin", "symbol": "MIDA"}, "priceUsd": "0.012",
                "fdv": 40_500_000, "liquidity": {"usd": 600_000}, "priceChange": {"h24": 4.5}}
        app = self.app(A, pair=pair)
        self.assertRegex(app, rf'<div class="tkp-px">40,5M{NB}\$</div><div class="tkp-s"[^>]*>potpuno razrijeđena '
                              r'vrijednost \(FDV\)</div>')
        self.assertNotIn("Tržišna vrijednost</b>", app)                       # no market cap chart in the block
        self.assertNotIn("tržišne vrijednosti", text(app))                    # no sentence that needs a market cap
        self.assertIn(">Kupi</button>", app)

    def test_api_gives_fdv_under_its_own_name(self):
        out = self.api(A)
        self.assertIsNone(out["market_cap_usd"])
        self.assertEqual(out["fully_diluted_value_usd"], 40000000.0)


# ---------- a record the writer stopped refreshing ---------------------------------------------------------------------

class Stale(Base):
    def setUp(self):
        super().setUp()
        self.put(A, troll_like(NOW - 4 * D), now=NOW - 4 * D)
        self.refresh()
        self.when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(NOW))        # the newest snap row of the fixture

    def test_view_falls_back_field_by_field_with_the_time(self):
        z = citaj.za_token(A, path=self.zpath, now=NOW)
        self.assertEqual(set(z["staro_lista"]), {"price", "mcap", "liq", "vol24", "holders"})
        v = podaci.liq_view(podaci.now_of(self.ctx(), A))
        self.assertEqual((v["price"], v["mcap"], v["liq"], v["liq_kind"], v["vol24"]), (0.012, 12e6, 600e3, "pool", 2e6))
        self.assertEqual(v["pad"], {"price": NOW, "mcap": NOW, "liq": NOW, "vol24": NOW})
        hi = podaci.holder_info(self.page_row(A)["data"]["holders"])
        self.assertEqual(hi, {"n": 4000, "kind": "day", "ts": NOW // D * D, "pad": 1})

    def test_one_fresh_field_is_used_and_the_stale_ones_are_not(self):
        f = troll_like(NOW - 4 * D)
        f["klasa"] = dict(f["klasa"], ts=NOW - H)                             # Jupiter's class row was read an hour ago
        self.put(A, f, now=NOW - 60)
        v = podaci.liq_view(podaci.now_of(self.ctx(), A))
        self.assertEqual((v["liq"], v["liq_kind"], v["vol24"], v["price"]), (1.73e6, "all", 3.2e6, 0.012))
        self.assertEqual(sorted(v["pad"]), ["price"])                         # the record's price is the old one

    def test_public_page_shows_the_old_path_and_says_from_when(self):
        pg = self.pages("mida")
        self.assertIn("<b>$600.0k</b><span>Liquidity (one pool)</span>", pg["en"])
        self.assertIn(f"Price, market cap, liquidity and 24h volume as of {self.when} UTC.", text(pg["en"]))
        self.assertIn(f"Cijena, tržišna vrijednost, likvidnost i volumen 24 h: stanje {self.when} UTC.", text(pg["hr"]))
        day = time.strftime("%Y-%m-%d", time.gmtime(NOW))                    # our daily count is a count of a day
        self.assertIn(f"Holder count as of {day} UTC.", text(pg["en"]))
        self.assertIn(f"Broj holdera: stanje {day} UTC.", text(pg["hr"]))
        for page in pg.values():
            for gone in (LIQ_KLASA, LIQ_LIST, HOLD_JUP, HOLD_RC):
                self.assertFalse(self.has(page, gone), gone)                  # nothing of the stale record is printed
        self.assertIn("Holders (our daily count)", pg["en"])

    def test_app_page_takes_the_live_pair_instead_of_a_stale_liquidity(self):
        app = self.app(A)
        self.assertIn(f"<span>Likvidnost (jedan pool)</span><b>600k{NB}$</b>", app)
        self.assertIn(f"<span>Holderi (naše dnevno brojanje)</span><b>4{NB}000</b>", app)
        day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
        self.assertIn(f'<p class="ms-hint">Broj holdera: stanje {day} UTC.</p>', app)       # under "Tržište": its fields
        self.assertIn(f"Volumen 24 h: stanje {self.when} UTC.", text(app))                  # in the block that uses it
        self.assertEqual(text(app).count("stanje "), 2)
        for gone in (LIQ_KLASA, LIQ_LIST, HOLD_JUP, HOLD_RC, (f"4{NB}321",)):
            self.assertFalse(self.has(app, gone), gone)

    def test_api_falls_back_to_the_live_market(self):
        out = self.api(A)
        self.assertEqual((out["market_cap_usd"], out["liquidity_usd"], out["liquidity_pools"], out["as_of"]),
                         (12100000.0, 600000.0, "one", NOW))
        self.assertNotIn("holders", out)


class StaleTop100(Base):
    def test_list_row_and_its_time(self):
        """The top 100 page's old path is the list row it was opened with: its numbers, and the time of that row."""
        old = NOW - 5 * D
        self.put(P, {"snap": {"ts": old, "px": 0.02, "mc": 300e6, "liq": 100e3, "v24": 400e3},
                     "coin": {"ts": old, "symbol": "PENG", "price": 0.02, "liq": 9e6, "mcap": 300e6, "fdv": 300e6,
                              "vol24": 7e6, "holders": 77_777}}, now=old)
        self.refresh()
        from ui import coins as K
        when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(K.coin("peng")[0]["updated"]))
        pg = self.pages("peng")
        self.assertIn("<b>$3.0M</b><span>Liquidity (all pools)</span>", pg["en"])
        self.assertIn("<b>50,000</b><span>Holders</span>", pg["en"])
        self.assertIn("<b>$500.0M</b><span>Market cap</span>", pg["en"])
        self.assertIn(f"Price, market cap, liquidity, 24h volume and holder count as of {when} UTC.", text(pg["en"]))
        self.assertIn(f"Cijena, tržišna vrijednost, likvidnost, volumen 24 h i broj holdera: stanje {when} UTC.",
                      text(pg["hr"]))
        for page in pg.values():
            for gone in (("$9.0M", "$9,0M"), ("77,777", "77.777"), ("$300.0M", "$300,0M"), ("$7.0M", "$7,0M")):
                self.assertFalse(self.has(page, gone), gone)


# ---------- nothing known, and a measured zero --------------------------------------------------------------------------

class MissingAndZero(Base):
    def test_token_missing_in_every_source_shows_a_dash_never_a_zero(self):
        self.put(V, {})                                                       # a row whose every field is "nema"
        z = citaj.za_token(V, path=self.zpath, now=NOW)
        self.assertEqual(z["kvaliteta"], "nema")
        self.assertEqual([z[k] for k in ("price", "mcap", "liq", "vol24", "holders")], [None] * 5)
        self.refresh()
        v = podaci.liq_view(self.page_row(V)["data"]["now"])
        self.assertIsNone(v["price"])
        self.assertNotIn("pad", v)
        pg = self.pages("veli")
        self.assertIn("<b>–</b><span>Price</span>", pg["en"])
        self.assertIn("<b>–</b><span>Cijena</span>", pg["hr"])
        for page in pg.values():
            self.assertNotRegex(page, r"<b>\$0[^.,\d]")
            self.assertNotIn(" as of ", text(page))
        self.put(NEMA, {})                                                    # the API's answer for such a token
        out = self.api(NEMA, market={})
        self.assertEqual((out["market_cap_usd"], out["liquidity_usd"]), (None, None))
        self.assertNotIn("holders", out)
        self.assertNotIn("liquidity_pools", out)

    def test_zero_volume_is_a_zero_not_a_dash(self):
        mc = sqlite3.connect(os.environ["MIDCAP_DB"])
        mc.execute("UPDATE snap SET v24 = 0 WHERE id = 1 AND ts = ?", (NOW,))
        mc.commit()
        mc.close()
        self.refresh()
        self.assertIn("<b>–</b><span>24h volume (that pool)</span>", self.pages("mida")["en"])   # before the record
        lines = []
        res = pisi.prolaz(now=NOW, log=lines.append, path=self.zpath)          # the real writer on the fixture databases
        self.assertGreaterEqual(res["zapisano"], 1, lines)
        z = citaj.za_token(A, path=self.zpath, now=NOW)
        self.assertEqual((z["vol24"], z["vol24_kind"], z["liq"], z["liq_kind"]), (0.0, "pool", 600e3, "pool"))
        self.refresh()
        pg = self.pages("mida")
        self.assertIn("<b>$0</b><span>24h volume (that pool)</span>", pg["en"])
        self.assertIn("<b>$0</b><span>Volumen 24 h (taj pool)</span>", pg["hr"])
        # 9.12. (proposal 6, two screens): the lead sentence has no numbers and the static liquidity chart without
        # axes is gone; the zero is the card's, once
        self.assertNotIn("traded in the last 24 hours", text(pg["en"]).split("Similar tokens")[0].split("More")[0])
        self.assertIn("<b>$600.0k</b><span>Liquidity (one pool)</span>", pg["en"])
        for page in pg.values():
            self.assertNotIn(">Liquidity</b>", page)                          # no static chart of liquidity

    def test_zero_volume_on_the_top_100_page(self):
        self.refresh()
        self.assertIn("<b>$2.0M</b><span>24h volume</span>", self.pages("peng")["en"])
        self.put(P, {"coin": {"ts": NOW, "symbol": "PENG", "price": 0.03, "liq": 3e6, "mcap": 500e6, "fdv": 500e6,
                              "vol24": 0, "holders": 50_000}})
        pg = self.pages("peng")
        self.assertIn("<b>$0</b><span>24h volume</span>", pg["en"])
        self.assertIn("<b>$0</b><span>Volumen 24 h</span>", pg["hr"])
        for page in pg.values():                                              # 9.12.: the lead has no numbers now
            self.assertEqual(page.count("<b>$0</b>"), 1)
            self.assertFalse(self.has(page, ("$2.0M", "$2,0M")))

    def test_zero_liquidity_is_a_zero_not_a_dash(self):
        # 9.12. (review): a drained pool's measured zero reads like a zero volume. The app page printed "$0" already;
        # the public page printed the dash of "we do not know" for the same record
        mc = sqlite3.connect(os.environ["MIDCAP_DB"])
        mc.execute("UPDATE snap SET liq = 0 WHERE id = 1 AND ts = ?", (NOW,))
        mc.commit()
        mc.close()
        self.refresh()
        self.assertIn("<b>–</b><span>Liquidity (one pool)</span>", self.pages("mida")["en"])   # before the record
        lines = []
        res = pisi.prolaz(now=NOW, log=lines.append, path=self.zpath)          # the real writer on the fixture databases
        self.assertGreaterEqual(res["zapisano"], 1, lines)
        z = citaj.za_token(A, path=self.zpath, now=NOW)
        self.assertEqual((z["liq"], z["liq_kind"]), (0.0, "pool"))
        self.refresh()
        pg = self.pages("mida")
        self.assertIn("<b>$0</b><span>Liquidity (one pool)</span>", pg["en"])
        self.assertIn("<b>$0</b><span>Likvidnost (jedan pool)</span>", pg["hr"])
        for page in pg.values():                                              # 9.12.: the zero is the card's; the lead
            self.assertNotIn("<b>–</b><span>Li", page)                       # sentence carries no numbers any more
            self.assertNotIn("of liquidity", text(page).split("More")[0])
        self.assertEqual(tokenstranica._liq({"liq": 0}, "en"), "–")           # without a record: as it always was
        self.assertEqual(tokenstranica._liq({"liq": None, "zapis": {}}, "en"), "–")

    def test_zero_liquidity_on_the_top_100_page(self):
        self.refresh()
        self.put(P, {"snap": {"ts": NOW, "px": 0.03, "mc": 500e6, "liq": 0, "v24": 2e6}})
        pg = self.pages("peng")
        self.assertIn("<b>$0</b><span>Liquidity (one pool)</span>", pg["en"])
        self.assertIn("<b>$0</b><span>Likvidnost (jedan pool)</span>", pg["hr"])
        for page in pg.values():                                              # 9.12.: the lead has no numbers now
            self.assertFalse(self.has(page, ("$3.0M", "$3,0M")))


# ---------- liquidity and volume that do not cover the same pools ------------------------------------------------------

class MixedCoverage(Base):
    """A record can hold the liquidity of every pool next to the volume of one pool, or the reverse (Jupiter knows only
    one of the two numbers of the token). Every place that names the 24 h volume follows the volume's own coverage:
    the card, the sentence under "What the numbers say", the app's block and the facts the opinion is written from."""

    def facts(self, liq, vol):
        return {"snap": {"ts": NOW - 60, "px": 0.012, "mc": 12e6, "liq": 600e3, "v24": 2e6}, "token": {"symbol": "MIDA"},
                "klasa": {"ts": NOW - H, "symbol": "MIDA", "liq": liq, "mcap": 11.9e6, "fdv": 11.9e6, "vol24": vol}}

    def test_one_pool_liquidity_next_to_all_pool_volume(self):
        self.put(A, self.facts(None, 3.2e6))
        self.refresh()
        v = podaci.liq_view(podaci.now_of(self.ctx(), A))
        self.assertEqual((v["liq"], v["liq_kind"], v["vol24"], v["vol24_kind"]), (600e3, "pool", 3.2e6, "all"))
        pg = self.pages("mida")
        self.assertIn("<b>$600.0k</b><span>Liquidity (one pool)</span>", pg["en"])
        self.assertIn("<b>$3.2M</b><span>24h volume</span>", pg["en"])
        self.assertIn("<b>$3,2M</b><span>Volumen 24 h</span>", pg["hr"])
        self.assertIn("$3.2M traded in 24 hours, 27 % of the market cap.", text(pg["en"]))
        self.assertIn("U 24 sata trgovano $3,2M, 27 % tržišne vrijednosti.", text(pg["hr"]))
        app = self.app(A)
        self.assertIn("Na Solani u 24 sata trgovano $3,2M, 26 % tržišne vrijednosti.", text(app))   # of the live pair's $12.1M; 28.12.: the app says where
        for page in (pg["en"], pg["hr"], app):
            t = text(page)
            for wrong in ("traded in that pool", "U tom poolu", "(that pool)", "(taj pool)", "one pool we read in 24",
                          "U jednom poolu koji čitamo u 24"):
                self.assertNotIn(wrong, t, wrong)                             # all pools traded this, not one
        facts = podaci.basis(self.page_row(A)["data"])["facts"]
        self.assertIn("Traded in the last 24 hours: $3.2M.", facts)

    def test_all_pool_liquidity_next_to_one_pool_volume(self):
        self.put(A, self.facts(1.73e6, None))
        self.refresh()
        v = podaci.liq_view(podaci.now_of(self.ctx(), A))
        self.assertEqual((v["liq"], v["liq_kind"], v["vol24"], v["vol24_kind"]), (1.73e6, "all", 2e6, "pool"))
        pg = self.pages("mida")
        self.assertIn("<b>$1.7M</b><span>Liquidity (all pools)</span>", pg["en"])
        self.assertIn("<b>$2.0M</b><span>24h volume (one pool)</span>", pg["en"])
        self.assertIn("<b>$2,0M</b><span>Volumen 24 h (jedan pool)</span>", pg["hr"])
        self.assertIn("$2.0M traded in 24 hours in the one pool we read.", text(pg["en"]))
        self.assertIn("U jednom poolu koji čitamo u 24 sata trgovano $2,0M.", text(pg["hr"]))
        app = self.app(A)
        self.assertIn("U jednom poolu koji čitamo u 24 sata trgovano $2,0M.", text(app))
        for page in (pg["en"], pg["hr"], app):
            t = text(page)
            for wrong in ("that pool", "taj pool", "U tom poolu", "$2.0M traded in 24 hours,", "trgovano $2,0M,"):
                self.assertNotIn(wrong, t, wrong)        # no pool was named before it; one pool is not the whole market
        facts = podaci.basis(self.page_row(A)["data"])["facts"]
        self.assertIn("Traded in the last 24 hours in the one pool we read: $2.0M.", facts)

    def test_the_same_pool_for_both_keeps_the_short_wording(self):
        self.put(A, self.facts(None, None))
        self.refresh()
        pg = self.pages("mida")
        self.assertIn("<b>$2.0M</b><span>24h volume (that pool)</span>", pg["en"])
        self.assertIn("<b>$2,0M</b><span>Volumen 24 h (taj pool)</span>", pg["hr"])
        self.assertIn("$2.0M traded in that pool in 24 hours.", text(pg["en"]))
        self.assertIn("U tom poolu u 24 sata trgovano $2,0M.", text(pg["hr"]))
        self.assertIn("Traded in the last 24 hours in that pool: $2.0M.", podaci.basis(self.page_row(A)["data"])["facts"])

    def test_top_100_page_names_a_one_pool_volume_next_to_all_pool_liquidity(self):
        self.put(P, {"snap": {"ts": NOW - 600, "px": 0.03, "mc": 500e6, "liq": 100e3, "v24": 400e3},
                     "coin": {"ts": NOW, "symbol": "PENG", "price": 0.03, "liq": 3e6, "mcap": 500e6, "fdv": 500e6,
                              "vol24": None, "holders": 50_000}})
        self.refresh()
        pg = self.pages("peng")
        self.assertIn("<b>$3.0M</b><span>Liquidity (all pools)</span>", pg["en"])
        self.assertIn("<b>$400.0k</b><span>24h volume (one pool)</span>", pg["en"])
        self.assertIn("<b>$400,0k</b><span>Volumen 24 h (jedan pool)</span>", pg["hr"])
        for page in pg.values():
            self.assertNotIn("that pool", text(page))
            self.assertNotIn("taj pool", text(page))


class AppExplanation(Base):
    """ "Cijelo tumačenje" on the app page (ui/narrative.interpret): its sentences print the page's one market cap and
    one liquidity, each named by what it is. They used to print the live pair's one pool without a name next to the
    all-pool figure of "Tržište", and a pair's fully diluted value as "mcap"."""
    FDV_PAIR = {"url": "u", "dexId": "raydium", "baseToken": {"name": "Mida Coin", "symbol": "MIDA"}, "priceUsd": "0.012",
                "fdv": 40_500_000, "liquidity": {"usd": 600_000}, "priceChange": {"h24": 4.5},
                "pairCreatedAt": (time.time() - 120 * D) * 1000}

    def test_without_a_record_the_sentences_are_what_they_were(self):
        self.refresh()
        t = text(self.app(A))
        self.assertIn("mcap $12.1M, likvidnost $600k;", t)
        self.assertIn("Već je na $12.1M mcap, pa je prostor", t)
        t = text(self.app(A, pair=self.FDV_PAIR))                             # (the old wording, left as it is)
        self.assertIn("mcap $40.5M, likvidnost $600k.", t)

    def test_troll_like_token_has_one_named_liquidity(self):
        self.put(A, troll_like())
        self.refresh()
        t = text(self.app(A))
        self.assertIn("mcap $12.1M, likvidnost $1.7M u svim poolovima;", t)
        self.assertNotIn("$600k", t)                                          # the one pool, in this section's format

    def test_stale_record_names_the_live_pairs_one_pool(self):
        self.put(A, troll_like(NOW - 4 * D), now=NOW - 4 * D)
        self.refresh()
        self.assertIn("mcap $12.1M, likvidnost $600k u jednom poolu;", text(self.app(A)))

    def test_fully_diluted_value_is_never_called_mcap(self):
        self.put(A, {"snap": {"ts": NOW - 60, "px": 0.012, "mc": None, "liq": 600e3, "v24": 2e6},
                     "token": {"symbol": "MIDA"},
                     "coin": {"ts": NOW - H, "symbol": "MIDA", "price": 0.012, "liq": None, "mcap": None, "fdv": 40e6,
                              "vol24": None, "holders": None}})
        self.refresh()
        t = text(self.app(A, pair=self.FDV_PAIR))
        self.assertIn("potpuno razrijeđena vrijednost (FDV) $40.5M, likvidnost $600k u jednom poolu.", t)
        self.assertIn("Njegova potpuno razrijeđena vrijednost (FDV) već je $40.5M, pa je prostor", t)
        self.assertNotIn("mcap $40.5M", t)
        self.assertNotIn("$40.5M mcap", t)

    def test_a_token_without_a_pair_names_the_fdv(self):
        from ui import pages
        h = pages._market_html(None, {"has_pair": 0, "gt_fdv": 5.2e6, "gt_vol24": 1200}, None, None, {}, [], None)
        self.assertIn("Potpuno razrijeđena vrijednost (FDV) 5,2M $, promet 24 h", text(h))
        self.assertNotIn("GeckoTerminal", h)
        self.assertNotIn("više nema trgovanja", h)                       # it had a volume: both never stand together
        h = pages._market_html(None, {"has_pair": 0, "gt_fdv": 5.2e6, "gt_vol24": 0, "gt_checked_ts": NOW}, None, None, {}, [], None)
        self.assertIn("Za ovaj token više nema trgovanja. Potpuno razrijeđena vrijednost (FDV) 5,2M $ (stanje ", text(h))
        self.assertNotIn("promet 24 h", text(h))


class FdvPairNextToARecordMarketCap(Base):
    """The app's header: a live pair that carries only the fully diluted value does not replace the fresh market cap of
    the record (the number the public page prints) by a second, larger one."""
    PAIR = {"url": "u", "dexId": "raydium", "baseToken": {"name": "Mida Coin", "symbol": "MIDA"}, "priceUsd": "0.0121",
            "fdv": 40_500_000, "liquidity": {"usd": 600_000}, "priceChange": {"h24": 4.5}}

    def test_fresh_record_market_cap_stays(self):
        self.put(A, troll_like())
        self.refresh()
        v = tokenstranica.app_view(A, self.PAIR)["nw"]
        self.assertEqual((v["mcap"], v["mcap_kind"], v["price"]), (12e6, "mc", 0.0121))
        app = self.app(A, pair=self.PAIR)
        self.assertIn(f'<div class="tkp-px">12,0M{NB}$</div><div class="tkp-s">24 h', app)   # no FDV line under it
        self.assertNotIn("razrijeđena", app)
        self.assertFalse(self.has(app, ("40,5M", "$40.5M")))
        self.assertIn("Tržišna vrijednost $12,0M", text(app))                # the block's sentence: the same number
        self.assertIn("$12.0M", self.pages("mida")["en"])                     # and the public page's

    def test_stale_record_market_cap_gives_way_to_the_named_fdv(self):
        self.put(A, troll_like(NOW - 4 * D), now=NOW - 4 * D)
        self.refresh()
        v = tokenstranica.app_view(A, self.PAIR)["nw"]
        self.assertEqual((v["mcap"], v["mcap_kind"], v["fdv"]), (None, "fdv", 40_500_000))
        app = self.app(A, pair=self.PAIR)
        self.assertRegex(app, rf'<div class="tkp-px">40,5M{NB}\$</div><div class="tkp-s"[^>]*>potpuno razrijeđena '
                              r'vrijednost \(FDV\)</div>')


if __name__ == "__main__":
    unittest.main()
