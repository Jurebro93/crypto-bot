"""Popisi čitaju zapis (zapis/; prijedlog 10, korak 3): popis midcapova (/tokens), dugoročni popis, Pregled, javna lista
top 100 i njezini hubovi (Solana meme coins, Gainers, Trending, New, How to buy, Rug check, EN i HR), alati po tokenu
(/how-to-buy/<x>, /rug-check/<x>, prognoza) i BNB Chain (popis i stranica tokena) ispisuju ISTU tržišnu vrijednost,
likvidnost i volumen kao stranica tokena.

  - bez zapis.db, s praznom tablicom, s redcima drugih tokena ili s pokvarenom datotekom: svaki popis je kakav je bio
  - token kojem znamo samo FDV: na popisu ima oznaku "FDV" i objašnjenje, nikad se ne zove tržišna vrijednost
  - tko je na popisu i kojim redom odlučuju vrijednosti samog popisa (vrata, rang, pravilo dnevnih lista), ne zapis
  - zaštita kupnje i usporedba s pozivom (midcaplist.mcap_now) i dalje čitaju svoje očitanje
  - BNB: pisač piše retke chain "bnb" iz onoga što BNB sakupljači već spremaju, bez ijednog poziva
Bez mreže, privremene baze."""
import os
import re
import sqlite3
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_zapis_stranice_offline as ZS  # noqa: E402
from tokenstranice import podaci  # noqa: E402
from ui import coins, coinseo, midcaplist, pregledsvjeze, public, tokens  # noqa: E402
from ui import redak as R  # noqa: E402
from zapis import citaj, pisi  # noqa: E402

D, H, NOW, A, P, NB = ZS.D, ZS.H, ZS.NOW, ZS.A, ZS.P, ZS.NB
Q = "BonqQqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"      # a second top 100 coin, bigger than PENG on the list
text = ZS.text


def newer_coin(**over):
    """Token A's facts with a Jupiter reading newer than the midcap snapshot: the record's market cap is then 13M, not
    the list's 12M, and its liquidity and volume that same all-pool reading (1.61M, 3.1M), not the one pool's 600k."""
    f = ZS.troll_like()
    f["coin"] = dict(f["coin"], ts=NOW, mcap=13e6, fdv=13e6, price=0.013)
    f.update(over)
    return f


FDV_ONLY = {"snap": {"ts": NOW - 60, "px": 0.012, "mc": None, "liq": 600e3, "v24": 2e6}, "token": {"symbol": "MIDA"},
            "coin": {"ts": NOW - H, "symbol": "MIDA", "price": 0.012, "liq": None, "mcap": None, "fdv": 40e6,
                     "vol24": None, "holders": None}}


class Base(ZS.Base):
    def lst(self, now=NOW):
        return midcaplist.load(now)

    def row(self, mint, now=NOW):
        return next(t for t in self.lst(now)["tokens"] if t["mint"] == mint)

    def states(self, render):
        """render() in the four states of production before the first writer pass (and after a broken disk)."""
        out = {"missing": render()}
        self.assertFalse(os.path.exists(self.zpath))
        pisi.connect(self.zpath).close()
        out["empty"] = render()
        self.put(ZS.V, {"snap": {"ts": NOW - 60, "px": 1.0, "mc": 5e6, "liq": 1e5, "v24": 1e4}})
        out["other"] = render()
        with open(self.zpath, "wb") as f:
            f.write(b"not a database")
        out["broken"] = render()
        return out


# ---------- the midcap list (/tokens) ---------------------------------------------------------------------------------

class MidcapList(Base):
    def test_without_a_record_the_list_is_as_before(self):
        def render():
            d = self.lst()
            # 14.12. (val 2, spoji-tokeni): the two size tabs are one view ("Najveći"); raspon=[] names the default
            # view, so it never depends on the range data of the machine that runs the test
            return (d["tokens"], tokens.page({}, now=NOW, d=self.lst(), raspon=[])[1],
                    tokens.page({"t": "najveci"}, now=NOW, d=self.lst())[1])
        got = self.states(render)
        for k in ("empty", "other", "broken"):
            self.assertEqual(got[k], got["missing"], k)
        a = next(t for t in got["missing"][0] if t["mint"] == A)
        self.assertEqual((a["mcap"], a["liq"], a["vol24"]), (12e6, 600e3, 2e6))   # midcap.db's own reading
        self.assertNotIn("liq_kind", a)
        self.assertNotIn("title=", re.search(r'<a class="mc-r mc-5 mc-20" href="/token/' + A + r'".*?</a>', got["missing"][2]).group(0))

    def test_list_row_prints_the_token_pages_numbers(self):
        self.put(A, newer_coin())
        self.refresh()
        a = self.row(A)
        self.assertEqual((a["mcap"], a["liq"], a["vol24"], a["liq_kind"], a["fdv_only"]), (13e6, 1.61e6, 3.1e6, "all", False))
        v = podaci.liq_view(podaci.now_of(self.ctx(), A))                   # the token page's one value per field
        self.assertEqual((v["mcap"], v["liq"], v["vol24"]), (a["mcap"], a["liq"], a["vol24"]))
        pg = self.pages("mida")
        self.assertIn("<b>$13.0M</b><span>Market cap</span>", pg["en"])
        self.assertIn("<b>$1.6M</b><span>Liquidity (all pools)</span>", pg["en"])
        self.assertIn("<b>$3.1M</b><span>24h volume</span>", pg["en"])
        html = tokens.page({"t": "najveci"}, now=NOW, d=self.lst())[1]          # 14.12.: the 2-15 M $ tab is in "Najveći"
        row = re.search(r'<a class="mc-r mc-5 mc-20" href="/token/' + A + r'".*?</a>', html).group(0)
        self.assertIn(f'<span class="mc-m">13,0M{NB}$</span>', row)
        self.assertNotIn("3,1M", row)      # 28.12.: the list prints the usual day of all exchanges (kvaliteta/top20.py), a dash until it is measured
        self.assertIn(f'<span class="mc-l" title="Likvidnost svih poolova">1,6M{NB}$</span>', row)
        self.assertNotIn("600k", row)
        self.assertNotIn("12,0M", row)

    def test_fdv_only_is_marked_with_its_meaning(self):
        self.put(A, FDV_ONLY)
        self.refresh()
        a = self.row(A)
        self.assertEqual((a["mcap"], a["fdv_only"]), (40e6, True))
        html = tokens.page({}, now=NOW, d=self.lst(), raspon=[])[1]            # 14.12.: the view is named ("Najveći")
        row = re.search(r'<a class="mc-r mc-5 mc-20" href="/token/' + A + r'".*?</a>', html).group(0)
        self.assertIn(f'<span class="mc-m" title="{tokens.FDV_TITLE}">40,0M{NB}$ FDV</span>', row)
        self.assertIn("potpuno razrijeđena vrijednost", tokens.FDV_TITLE)
        self.assertNotIn("12,0M", row)

    def test_a_stale_record_gives_way_to_the_lists_own_reading(self):
        old = NOW - 2 * D
        self.put(A, newer_coin(snap={"ts": old, "px": 0.012, "mc": 12e6, "liq": 600e3, "v24": 2e6},
                               coin=dict(newer_coin()["coin"], ts=old),
                               klasa=dict(ZS.troll_like()["klasa"], ts=old)), now=old)
        a = self.row(A)
        self.assertEqual((a["mcap"], a["liq"], a["vol24"]), (12e6, 600e3, 2e6))
        self.assertNotIn("liq_kind", a)

    def test_buy_guard_and_call_comparison_keep_their_reading(self):
        self.put(A, newer_coin())
        self.assertEqual(midcaplist.mcap_now([A], NOW), {A: (12e6, True)})   # the 30k lock and the call's move: as before
        self.assertEqual(self.row(A)["mcap"], 13e6)                          # the row people read: the token page's

    def test_one_error_leaves_every_row_as_it_was(self):
        self.put(A, newer_coin())
        with mock.patch.object(podaci, "list_view", side_effect=RuntimeError("x")):
            a = self.row(A)
        self.assertEqual((a["mcap"], a["liq"]), (12e6, 600e3))
        self.assertNotIn("liq_kind", a)


# ---------- Pregled ("Upravo sada") ---------------------------------------------------------------------------------------

class Pregled(Base):
    def items(self):
        return [{"mint": A, "symbol": "MIDA", "mcap": 12e6, "tracked": True, "last_ts": NOW - 60, "first_ts": NOW - 600,
                 "n_wallets": 2, "n_owners": 2, "n_groups": 1, "max_pumps": 3, "kinds": ["skupina"], "persons": [],
                 "n_persons": 0}]

    def test_row_value_is_the_token_pages_market_cap(self):
        self.assertEqual(pregledsvjeze._zapis_mcap(self.items(), NOW), self.items())     # no record: as before
        self.put(A, newer_coin())
        got = pregledsvjeze._zapis_mcap(self.items(), NOW)
        self.assertEqual((got[0]["mcap"], got[0]["fdv_only"]), (13e6, False))
        html = pregledsvjeze.upravo_html(got, NOW)
        self.assertIn(f"13,0M{NB}$", html)
        self.assertNotIn("12,0M", html)

    def test_fdv_only_row_is_marked(self):
        self.put(A, FDV_ONLY)
        got = pregledsvjeze._zapis_mcap(self.items(), NOW)
        self.assertEqual((got[0]["mcap"], got[0]["fdv_only"]), (40e6, True))
        html = str(pregledsvjeze.upravo_html(got, NOW))
        self.assertIn(f'40,0M{NB}$ <span class=mut title="{tokens.FDV_TITLE}">FDV</span>', html)

    def test_moving_midcaps_follow_the_list(self):
        self.put(A, newer_coin())
        d = self.lst()
        for t in d["tokens"]:
            t.update(snap_ts=NOW - 60, c1h=5.0, c24=9.0)
        got = {t["mint"]: t for t in pregledsvjeze.micu_se(d, NOW)}
        self.assertEqual(got[A]["mcap"], 13e6)


# ---------- the public top 100 list, its hubs and the per-coin tool pages -------------------------------------------------

class Top100(Base):
    """PENG (rank 2 on a list where BONQ is rank 1): the list row says $500M / $3.0M; its record a newer $700M / $3.4M."""

    def setUp(self):
        super().setUp()
        coins.store([{"id": Q, "symbol": "BONQ", "name": "Bonq Dog", "mcap": 600e6, "fdv": 600e6, "usdPrice": 0.2,
                      "liquidity": 5e6, "holderCount": 80_000, "audit": {"mintAuthorityDisabled": True,
                                                                         "freezeAuthorityDisabled": True},
                      "stats24h": {"priceChange": 9.0, "buyVolume": 2e6, "sellVolume": 2e6}},
                     {"id": P, "symbol": "PENG", "name": "Pudgy Peng", "mcap": 500e6, "fdv": 500e6, "usdPrice": 0.03,
                      "liquidity": 3e6, "holderCount": 50_000, "audit": {"mintAuthorityDisabled": True,
                                                                        "freezeAuthorityDisabled": True},
                      "stats24h": {"priceChange": 2.0, "buyVolume": 1e6, "sellVolume": 1e6}}], now=NOW)
        self.refresh()

    def record(self, **klasa):
        k = {"ts": NOW + 60, "symbol": "PENG", "liq": 3.4e6, "mcap": 700e6, "fdv": 700e6, "vol24": 2.6e6}
        k.update(klasa)
        self.put(P, {"coin": {"ts": NOW, "symbol": "PENG", "price": 0.03, "liq": 3e6, "mcap": 500e6, "fdv": 500e6,
                              "vol24": 2e6, "holders": 50_000}, "klasa": k}, now=NOW + 60)

    def hubs(self):
        out = {}
        for path in ("/solana-meme-coins", "/hr/solana-meme-coini", "/how-to-buy", "/hr/kako-kupiti", "/rug-check",
                     "/hr/provjera", coinseo.LISTS["gainers"]["en"], coinseo.LISTS["gainers"]["hr"],
                     coinseo.LISTS["trending"]["en"], coinseo.LISTS["new"]["en"], "/how-to-buy/peng",
                     "/hr/kako-kupiti/peng", "/rug-check/peng", "/hr/provjera/peng", "/coin/peng/price-prediction",
                     "/hr/coin/peng/prognoza"):
            public._cache.clear()
            out[path] = self.html(path)[1]
        return out

    def test_without_a_record_every_hub_is_as_before(self):
        got = self.states(lambda: (self.hubs(), [dict(r) for r in coins.shown()]))
        for k in ("empty", "other", "broken"):
            self.assertEqual(got[k][1], got["missing"][1], k)
            for path, page in got["missing"][0].items():
                self.assertEqual(got[k][0][path], page, (k, path))
        self.assertNotIn("live", got["missing"][1][1])

    def test_lists_hubs_tool_pages_and_coin_page_print_one_value(self):
        self.record()
        pg = self.pages("peng")
        self.assertIn("<b>$700.0M</b><span>Market cap</span>", pg["en"])
        self.assertIn("<b>$3.4M</b><span>Liquidity (all pools)</span>", pg["en"])
        self.assertIn("<b>$2.6M</b><span>24h volume</span>", pg["en"])
        rows = {r["mint"]: r for r in coins.shown()}
        self.assertEqual((rows[P]["mcap"], rows[P]["liq"], rows[P]["vol24"]), (700e6, 3.4e6, 2.6e6))
        self.assertEqual((rows[P]["live"]["mcap"], rows[P]["live"]["liq"]), (500e6, 3e6))
        h = self.hubs()
        lst = re.search(r"<tr[^>]*>(?:(?!</tr>).)*Pudgy Peng(?:(?!</tr>).)*</tr>", h["/solana-meme-coins"]).group(0)
        for v in ("$700.0M", "$3.4M", "$2.6M"):
            self.assertIn(v, lst)
        self.assertNotIn("$500.0M", lst)
        self.assertIn("$700,0M", h["/hr/solana-meme-coini"])
        for path in ("/how-to-buy", "/rug-check", coinseo.LISTS["gainers"]["en"]):   # trending/new: PENG not listed
            row = re.search(r"<tr[^>]*>(?:(?!</tr>).)*PENG(?:(?!</tr>).)*</tr>", h[path]).group(0)
            self.assertIn("$700.0M", row, path)
            self.assertNotIn("$500.0M", row, path)
        self.assertIn("$700,0M", h["/hr/kako-kupiti"])
        self.assertIn("$700,0M", h["/hr/provjera"])
        self.assertIn("$3.4M", text(h["/how-to-buy/peng"]))                    # the slippage of the same pool depth
        self.assertIn("$3,4M", text(h["/hr/kako-kupiti/peng"]))
        self.assertNotIn("$3.0M", text(h["/how-to-buy/peng"]))
        self.assertIn("$3.4M", text(h["/rug-check/peng"]))
        self.assertIn("$3,4M", text(h["/hr/provjera/peng"]))
        self.assertIn("with a $700.0M market cap", text(h["/coin/peng/price-prediction"]))
        self.assertIn("market cap mu je $700,0M", text(h["/hr/coin/peng/prognoza"]))

    def test_order_and_membership_stay_the_lists_own(self):
        before = [(r["mint"], r["rank"]) for r in coins.shown()]
        gainers = [x["mint"] for x in coinseo._pick("gainers", coins.shown())]
        self.record(liq=10_000)                       # the record's pool is far thinner than the list's 3.0M
        after = coins.shown()
        self.assertEqual([(r["mint"], r["rank"]) for r in after], before)  # BONQ stays first although PENG now prints more
        self.assertEqual(before, [(Q, 1), (P, 2)])
        self.assertGreater(after[1]["mcap"], after[0]["mcap"])
        self.assertEqual([x["mint"] for x in coinseo._pick("gainers", after)], gainers)   # still on the gainers list
        self.assertIn(P, gainers)

    def test_fdv_only_on_the_hubs_is_marked_and_never_called_market_cap(self):
        self.put(P, {"coin": {"ts": NOW, "symbol": "PENG", "price": 0.03, "liq": 3e6, "mcap": None, "fdv": 650e6,
                              "vol24": 2e6, "holders": 50_000}})
        row = {r["mint"]: r for r in coins.shown()}[P]
        self.assertEqual((row["mcap"], row["zapis_view"]["mcap_kind"], row["zapis_view"]["fdv"]), (None, "fdv", 650e6))
        h = self.hubs()
        for path, lang in (("/how-to-buy", "en"), ("/hr/kako-kupiti", "hr"), ("/rug-check", "en"), ("/hr/provjera", "hr")):
            fdv = "$650.0M" if lang == "en" else "$650,0M"
            self.assertIn(f'{fdv} <span class=mut title="{coinseo.T[lang]["fdv_t"]}">FDV</span>', h[path], path)
        for path, lang in (("/solana-meme-coins", "en"), ("/hr/solana-meme-coini", "hr")):   # the top 100 list too
            fdv = "$650.0M" if lang == "en" else "$650,0M"
            mark = f'{fdv} <span class=mut title="{coinseo.T[lang]["fdv_t"]}">FDV</span>'
            self.assertIn(f"<div class='m mut'>{mark}</div>", h[path], path)
            self.assertIn(f"<td class='n x'>{mark}</td>", h[path], path)
            self.assertNotIn(f"{public.C[lang]['cols'][4]} –", h[path], path)
        self.assertIn("fully diluted value", coinseo.T["en"]["fdv_t"])
        self.assertIn("potpuno razrijeđena vrijednost", coinseo.T["hr"]["fdv_t"])
        en, hr = text(h["/coin/peng/price-prediction"]), text(h["/hr/coin/peng/prognoza"])
        self.assertIn("only its fully diluted value (FDV) of $650.0M", en)
        self.assertIn("samo potpuno razrijeđenu vrijednost (FDV) od $650,0M", hr)
        self.assertIn("we do not compute them", en)
        self.assertNotIn("Market cap needed", en)
        self.assertNotIn("market cap of", en)
        self.assertNotIn("$500.0M", en)

    def test_daily_list_page_keeps_its_rows(self):
        self.record(liq=10_000)
        page = self.hubs()[coinseo.LISTS["gainers"]["en"]]
        self.assertIn("PENG", page)
        self.assertIn("BONQ", page)


# ---------- the long-term list (/dugorocno) -------------------------------------------------------------------------------

class Dugo(unittest.TestCase):
    def setUp(self):
        import tempfile
        import test_vrata_dugo_offline as VD
        self.VD = VD
        self.base = VD.Base(methodName="setUp")
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.zpath = os.path.join(tempfile.mkdtemp(dir=self.base.tmp), "zapis.db")
        p = mock.patch.dict(os.environ, {"ZAPIS_DB": self.zpath})
        p.start()
        self.addCleanup(p.stop)

    def page(self):
        from dugo import run, store
        from ui import dugo as page
        self.base.listed()
        self.base.con.commit()
        old_db, old_cfg = store.DB, run.config
        store.DB, run.config = self.base.path, (lambda: self.base.cfg)
        try:
            return page.page({})[1]
        finally:
            store.DB, run.config = old_db, old_cfg

    def bud(self, body, mint):
        b = body[body.index("<h2>Bude se</h2>"):body.index("<h2", body.index("<h2>Bude se</h2>") + 4)]
        return re.search(r"<tr>(?:(?!</tr>).)*>" + mint + r"<(?:(?!</tr>).)*</tr>", b).group(0)

    def test_without_a_record_the_page_is_as_before_and_with_one_the_row_reads_it(self):
        before = self.page()
        pisi.connect(self.zpath).close()
        self.assertEqual(self.page(), before)
        now = int(time.time())
        con = pisi.connect(self.zpath)
        con.executemany("INSERT INTO zapis (chain, mint, symbol, mcap, mcap_kind, mcap_src, mcap_ts, liq, liq_kind, liq_src,"
                        " liq_ts, vol24, vol24_kind, vol24_src, vol24_ts, kvaliteta, updated_ts) VALUES "
                        "('solana', ?, ?, ?, 'mc', 'jup', ?, ?, 'all', 'jup', ?, ?, 'all', 'jup', ?, 'ok', ?)",
                        [("GOOD", "GOOD", 2.1e7, now, 7.1e5, now, 1.3e6, now, now)])
        con.commit()
        con.close()
        row = self.bud(self.page(), "GOOD")
        for v in ("$21.00M", "$710.0k", "$1.30M"):
            self.assertIn(v, row)
        self.assertEqual(self.bud(before, "WAKE"), self.bud(self.page(), "WAKE"))   # a token without a record: as before

    def test_fdv_mark_says_what_it_is(self):
        from ui import dugo as page
        cell = page._val(118e6, True)[0]
        self.assertEqual(cell, f'$118.00M <span class=mut title="{tokens.FDV_TITLE}">FDV</span>')
        self.assertEqual(page._val(2e7, False)[0], "$20.00M")


# ---------- BNB Chain: the writer and the two pages ---------------------------------------------------------------------

TOK = "0x" + "a1" * 20
TOK3 = "0x" + "f3" * 20


def bnb_db(path, now):
    from bnb import store
    con = store.connect(path)
    con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, pool, dex, mcap, fdv, liq, vol24, src, seen_ts, meme) "
                "VALUES ('bsc', ?, 'CAKEDOG', 'Cake Dog', '0xpool1', 'pancakeswap_v2', 42e6, 50e6, 1.5e6, 3.2e6, 'gt', ?, 1)",
                (TOK, now - 1800))
    con.execute("INSERT INTO bnb_stanje (chain, token, pool, price, mcap, fdv, liq, vol24, chg24, pool_created, ts) VALUES "
                "('bsc', ?, '0xpool2', 0.0129, 43e6, 50e6, 1.6e6, 3.3e6, 4.0, ?, ?)", (TOK, now - 100 * D, now - 600))
    con.execute("INSERT INTO bnb_tokens (chain, token, symbol, name, pool, dex, mcap, fdv, liq, vol24, src, seen_ts, meme) "
                "VALUES ('bsc', ?, 'FROGB', 'Frog Bnb', '0xpool3', 'pancakeswap_v2', NULL, 8e6, 4e5, 6e5, 'ds', ?, 1)",
                (TOK3, now - 1800))
    con.commit()
    con.close()


class Bnb(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        self.now = int(time.time())
        self.bpath, self.zpath = os.path.join(self.d, "bnb.db"), os.path.join(self.d, "zapis.db")
        bnb_db(self.bpath, self.now)
        p = mock.patch.dict(os.environ, {"BNB_DB": self.bpath, "ZAPIS_DB": self.zpath,
                                         "KVALITETA_DB": os.path.join(self.d, "kvaliteta-nema.db")})
        p.start()
        self.addCleanup(p.stop)

    def write(self):
        from bnb import izvor
        lines = []
        with mock.patch.object(izvor, "gt", side_effect=AssertionError("no call")), \
                mock.patch.object(izvor, "tokens", side_effect=AssertionError("no call")):
            res = pisi.prolaz(self.now, log=lines.append, path=self.zpath, paths={"bnb": self.bpath})
        return res, lines

    def test_writer_writes_the_bnb_rows_without_a_call(self):
        from bnb import store
        con = store.connect(self.bpath)
        calls = store.kv(con, f"calls:{store.day(self.now)}")
        con.close()
        res, lines = self.write()
        self.assertEqual((res["tokeni"], res["bnb"]), (0, 2), lines)
        z = citaj.za_token(TOK, chain="bnb", path=self.zpath, now=self.now)
        self.assertEqual((z["price"], z["price_src"], z["mcap"], z["mcap_kind"], z["mcap_src"], z["fdv"]),
                         (0.0129, "dex", 43e6, "mc", "dex", 50e6))
        self.assertEqual((z["liq"], z["liq_kind"], z["vol24"], z["vol24_kind"], z["pool"]),
                         (1.6e6, "pool", 3.3e6, "pool", "0xpool2"))
        self.assertEqual(z["kvaliteta_lista"], ["jedan_pool", "nema"])        # one pool; no holder count on BNB
        f = citaj.za_token(TOK3, chain="bnb", path=self.zpath, now=self.now)
        self.assertEqual((f["mcap"], f["mcap_kind"], f["fdv"], f["mcap_src"], f["fdv_src"]), (None, "fdv", 8e6, None, "dex"))
        self.assertIsNone(citaj.za_token(TOK, path=self.zpath, now=self.now))          # never mixed with Solana rows
        con = store.connect(self.bpath)
        self.assertEqual(store.kv(con, f"calls:{store.day(self.now)}"), calls)          # the call counter did not move
        con.close()

    def test_pages_without_a_record_are_as_before_and_with_it_print_its_values(self):
        from bnb import pogled
        before = (pogled.token_list(now=self.now), pogled.token(TOK, now=self.now))
        pisi.connect(self.zpath).close()
        self.assertEqual((pogled.token_list(now=self.now), pogled.token(TOK, now=self.now)), before)
        with open(self.zpath, "wb") as f:
            f.write(b"not a database")
        self.assertEqual((pogled.token_list(now=self.now), pogled.token(TOK, now=self.now)), before)
        os.remove(self.zpath)
        self.write()
        after = (pogled.token_list(now=self.now), pogled.token(TOK, now=self.now))
        self.assertEqual(after, before)                    # the record holds exactly what the list computes
        row = {r["token"]: r for r in before[0]}[TOK]
        self.assertEqual((row["mcap"], row["liq"], row["vol24"], row["price"]), (43e6, 1.6e6, 3.3e6, 0.0129))

    def test_list_and_token_page_read_the_same_newer_record(self):
        from bnb import pogled
        from ui import bnbmreza as B
        self.write()
        con = sqlite3.connect(self.zpath)
        con.execute("UPDATE zapis SET mcap = 44e6, mcap_ts = ?, liq = 1.7e6, liq_ts = ?, vol24 = 3.4e6, vol24_ts = ? "
                    "WHERE chain = 'bnb' AND mint = ?", (self.now - 60, self.now - 60, self.now - 60, TOK))
        con.commit()
        con.close()
        row = {r["token"]: r for r in pogled.token_list(now=self.now)}[TOK]
        tok = pogled.token(TOK, now=self.now)["token"]
        for d in (row, tok):
            self.assertEqual((d["mcap"], d["liq"], d["vol24"], d["mcap_fdv"]), (44e6, 1.7e6, 3.4e6, False))
        self.assertTrue(row["prati"])
        lst_html, tok_html = B.app_list({}, now=self.now)[1], B.app_token(TOK, now=self.now)[1]
        pub = {lang: (B.public_list(lang, now=self.now), B.public_token(TOK, lang, now=self.now)) for lang in ("en", "hr")}
        pub = {k: tuple(x if isinstance(x, str) else x.decode() if isinstance(x, bytes) else str(x) for x in v)
               for k, v in pub.items()}
        self.assertIn(f"44,0M{NB}$", lst_html)
        self.assertIn(f"44,0M{NB}$", tok_html)
        self.assertNotIn(f"43,0M{NB}$", lst_html + tok_html)
        for lang, (pl, pt) in pub.items():
            v = "$44.0M" if lang == "en" else "$44,0M"
            self.assertIn(v, pl, lang)
            self.assertIn(v, pt, lang)
            self.assertNotIn("$43", pl + pt, lang)

    def test_a_record_older_than_the_rows_own_values_is_not_printed(self):
        from bnb import pogled
        self.write()
        con = sqlite3.connect(self.zpath)
        con.execute("UPDATE zapis SET mcap = 40e6, mcap_ts = ? WHERE chain = 'bnb' AND mint = ?", (self.now - 3600, TOK))
        con.commit()
        con.close()
        self.assertEqual({r["token"]: r for r in pogled.token_list(now=self.now)}[TOK]["mcap"], 43e6)

    def test_fdv_only_bnb_value_carries_its_meaning(self):
        from ui import bnbmreza as B
        r = {"mcap": 8e6, "mcap_fdv": True}
        self.assertIn(f'title="{B.T["en"]["fdv_t"]}"', B._mc_pub(r, "en"))
        self.assertIn(f'title="{B.T["hr"]["fdv_t"]}"', B._mc_pub(r, "hr"))
        self.assertIn(f'title="{tokens.FDV_TITLE}"', B._fdv_title(r))
        self.assertEqual(B._fdv_title({"mcap": 8e6, "mcap_fdv": False}), "")
        self.write()
        for lang, mc in (("en", "$8.0M"), ("hr", "$8,0M")):     # the token card: labelled FDV with its meaning, once
            html = B.public_token(TOK3, lang, now=self.now)
            self.assertIn(f'<div class=card><b>{mc}</b><span><span title="{B.T[lang]["fdv_t"]}">FDV</span></span></div>', html)
            self.assertNotIn(f"<b>{mc} <span", html)


# ---------- the English app text of the new marks ---------------------------------------------------------------------------

class English(unittest.TestCase):
    def test_new_app_strings_have_a_hand_written_english_entry(self):
        import json
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "i18n_en.json"),
                  encoding="utf-8") as f:
            raw = f.read()
        d = json.loads(raw)
        self.assertEqual(json.dumps(d, ensure_ascii=False) + "\n", raw)      # the file's own one-line format
        for hr in (tokens.FDV_TITLE, *tokens.LIQ_TITLE.values()):
            self.assertIn(" ".join(hr.split()), d, hr)
        self.assertEqual(d[tokens.LIQ_TITLE["all"]], "Liquidity of all pools")


if __name__ == "__main__":
    unittest.main()
