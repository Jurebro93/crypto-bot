"""Pages next to the hackathon entry (14.12.2026), offline: what a judge sees on a coin page and on the two market pages.

1. Dead links: the coin page links an X account to /influencer/<handle> only when that page exists, by the route's own
   rule (ui/public.profile answers for the public rows only: ui/public.known_handles); every other account is the
   same text without a link. Both coin page templates and the top 100 page's own table of calls.
2. Credit: "Data by CoinGecko API" (ui/longtailpub.credit, the tracker's helper) directly under the blocks whose
   numbers come through the CoinGecko API: the price chart when its closes are stored GeckoTerminal daily candles (the
   line under the title then says so instead of "from our own data"), the count of exchanges in the safety table and
   the listing block when CoinGecko is its source. A chart from our own price snapshots and a listing table read from
   the exchanges' own lists carry none.
3. The Graduation section: the summary of "More" names it when the page has one, the script that opens "More" for a
   fragment is still there, and the similar group's count reads as on the token check (same numbers).
4. /macro-situation: the credit in the Bitcoin dominance card, under the big exchanges' volume in "What moves
   together", next to the tracker's survival line, and in the funding and open interest cards (and next to the funding
   line of "Market now") only while CoinGecko's fallback stands in for an exchange. /solana-meme-coins shows no
   CoinGecko API data and carries no credit.

Fixtures: tests/test_tokenstranice_offline.py (databases), tests/test_makrosit_offline.py (the macro readings)."""
import html as H
import json
import os
import re
import sqlite3
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_tokenstranice_offline as TT  # noqa: E402
from makrosit import korelacije as KR  # noqa: E402
from makrosit import tumac  # noqa: E402
from tests import test_makrosit_offline as TM  # noqa: E402
from tests.test_makrosit_trziste_offline import LT2  # noqa: E402
from ui import bogatije as B  # noqa: E402
from ui import coins, longtailpub as LT, makrosit as U, public, tokenstranica as T  # noqa: E402
from tests import prekidaci  # noqa: E402

def setUpModule():
    """28.12.: these tests speak of the blocks as they were before a word of makrosit/izvori.json was flipped; the new ones have tests of their own. So they do not run with the real file."""
    global _STANJE
    _STANJE = prekidaci.sve(novo=("signali",))
    _STANJE.start()


def tearDownModule():
    _STANJE.stop()

D = 86400
PHRASE = "Data by CoinGecko API"
LINE = {lang: LT.credit(lang) for lang in ("en", "hr")}
OWN = {"en": "from our own data", "hr": "iz naših podataka"}
GT = {"en": "GeckoTerminal daily candles (CoinGecko's on-chain API)",
      "hr": "dnevne svijeće s GeckoTerminala (CoinGeckov on-chain API)"}
STATS = json.dumps({"measured": 14, "hit_rate": .4, "med_max24": .5, "rug_rate": .05, "prepump_rate": 0})


def more(html):
    """The one "More" block of a coin page."""
    i = html.index("<details class=tkv-more")
    return html[i:html.index("</summary>", i)]


class DeadLinks(TT.Base):
    def profile(self, handle):
        from kol import store as kstore
        kc = kstore.connect(os.environ["KOL_DB"])
        kc.execute("INSERT OR REPLACE INTO kols (handle, name, followers, score, stats) VALUES (?,?,?,?,?)",
                   (handle, handle.title(), 5000, 50, STATS))
        kc.commit()
        kc.close()
        public._cache.clear()

    def every_link_answers(self, html, path):
        for href in set(re.findall(r'href="((?:/hr)?/influencer/[^"]+)"', html)):
            self.assertEqual(self.html(href)[0], 200, (path, href))

    def test_no_page_no_link(self):
        self.refresh()
        self.assertEqual(self.html("/influencer/goodcaller")[0], 404)       # no public row: the route has no page
        for path, pre in (("/coin/mida", "/influencer/"), ("/hr/coin/mida", "/hr/influencer/")):
            html = self.html(path)[1]
            self.assertIn("<td>@goodcaller</td>", html, path)                  # the same text, in the same cell
            self.assertNotIn(f"{pre}goodcaller", html, path)
            self.assertIn(f"{pre.replace('influencer', 'telegram')}alphachan", html, path)
            self.every_link_answers(html, path)

    def test_a_page_that_exists_is_linked(self):
        self.refresh()
        self.profile("GoodCaller")                                             # the profile's own spelling
        self.assertEqual(self.html("/influencer/goodcaller")[0], 200)
        for path, pre in (("/coin/mida", "/influencer/"), ("/hr/coin/mida", "/hr/influencer/")):
            html = self.html(path)[1]
            self.assertIn(f'<td><a href="{pre}GoodCaller">@goodcaller</a></td>', html, path)
            self.every_link_answers(html, path)

    def test_top_100_table_of_calls(self):
        """The top 100 page before its first snapshot prints the calls itself (ui/public.coin_page)."""
        from kol import store as kstore
        kc = kstore.connect(os.environ["KOL_DB"])
        for tid, h in (("p1", "nopage"), ("p2", "haspage")):
            kc.execute("INSERT INTO calls (tweet_id, token, handle, ts, url, kind, mcap0, r1h, r24h, max24) VALUES "
                       "(?,?,?,?,?,'call',?,?,?,?)", (tid, TT.P, h, TT.NOW - 3 * D, "u", 4e8, 0.1, 0.2, 0.3))
        kc.commit()
        kc.close()
        self.profile("haspage")
        for path, pre in (("/coin/peng", "/influencer/"), ("/hr/coin/peng", "/hr/influencer/")):
            html = self.html(path)[1]
            self.assertIn(f'<td><a href="{pre}haspage">@haspage</a></td>', html, path)
            self.assertIn("<td>@nopage</td>", html, path)
            self.assertNotIn(f"{pre}nopage", html, path)
            self.every_link_answers(html, path)


class ChartCredit(unittest.TestCase):
    PX = [(1_780_000_000 + k * D, 0.01 + 0.001 * (k % 5)) for k in range(30)]
    VOL = [(ts, 1000.0 + k) for k, (ts, _p) in enumerate(PX)]

    def test_geckoterminal_candles_say_so_and_carry_the_credit(self):
        for lang in ("en", "hr"):
            t = B.T[lang]
            html = B.chart("t", "MIDA", {"px": self.PX, "vol": self.VOL, "gt": True,
                                         "marks": [(self.PX[5][0], "call", 1, "@a")]}, lang)
            note = t["ch_gt"].format(what=t["ch_gt_pxv"]) + t["ch_gt_own"] + t["ch_tap"]
            self.assertLessEqual(len(note), 300, lang)                         # ui/graf cuts a note at 300 characters
            self.assertIn(f'<p class="gf-note">{note}</p>', H.unescape(html), lang)
            self.assertIn(GT[lang], note)
            self.assertNotIn(OWN[lang], html, lang)
            self.assertTrue(html.endswith("</figure>" + LINE[lang]), lang)     # directly under the chart
            self.assertEqual(html.count(PHRASE), 1, lang)
            self.assertNotIn("—", note)
            # closes only, nothing of ours drawn: neither volume nor "everything else" is claimed
            bare = B.chart("t", "MIDA", {"px": self.PX, "gt": True}, lang)
            self.assertIn(f'<p class="gf-note">{t["ch_gt"].format(what=t["ch_gt_px"]) + t["ch_tap"]}</p>',
                          H.unescape(bare))

    def test_our_own_series_keeps_its_line_and_gets_no_credit(self):
        for lang in ("en", "hr"):
            for series in ({"px": self.PX, "vol": self.VOL}, {"px": self.PX, "gt": False}):
                html = B.chart("c", "PENG", series, lang)
                self.assertIn(OWN[lang], html, lang)
                self.assertNotIn(PHRASE, html, lang)
                self.assertNotIn("GeckoTerminal", html, lang)
            self.assertEqual(B.chart("c", "PENG", {"px": self.PX[:1], "gt": True}, lang), "")   # no chart: no credit


class CoinPages(TT.Base):
    def setUp(self):
        super().setUp()
        con = sqlite3.connect(coins.DB)      # the top 100 coin's own daily list prices: its chart, not GeckoTerminal's
        for k in range(1, 41):
            con.execute("INSERT OR REPLACE INTO coin_hist VALUES (?,?,?,?,?,?)",
                        (TT.P, TT.NOW // D * D - k * D + 60, 0.03 + 0.0004 * (k % 9), 500e6, 50_000 - 10 * k, 3e6))
        con.commit()
        con.close()

    def listings(self, mint, n, names):
        from dugo import store as dstore
        dc = dstore.connect(os.environ["DUGO_DB"])
        dc.execute("INSERT OR REPLACE INTO listings VALUES (?,?,?,?,?)", (mint, TT.NOW // D * D, 1, n, json.dumps(names)))
        dc.commit()
        dc.close()

    def test_midcap_chart_is_geckoterminal_candles(self):
        self.refresh()                                                         # MIDA: daily candles with volume (c1d)
        for path, lang in (("/coin/mida", "en"), ("/hr/coin/mida", "hr")):
            html = self.html(path)[1]
            fig = html[html.index('<figure class="gf" id="gf-t">'):]
            self.assertIn(GT[lang], H.unescape(fig[:fig.index("</figure>")]), path)
            self.assertNotIn(OWN[lang], html, path)
            self.assertTrue(fig[fig.index("</figure>"):].startswith("</figure>" + LINE[lang]), path)

    def test_top_100_chart_from_our_price_snapshots_has_no_credit(self):
        self.refresh()                                                         # PENG: the list's own prices only
        for path, lang in (("/coin/peng", "en"), ("/hr/coin/peng", "hr")):
            html = self.html(path)[1]
            fig = html[html.index('<figure class="gf" id="gf-c">'):]
            self.assertIn(OWN[lang], fig[:fig.index("</figure>")], path)
            self.assertFalse(fig[fig.index("</figure>"):].startswith("</figure>" + LINE[lang]), path)
            self.assertNotIn(PHRASE, html, path)                               # nothing on this page is CoinGecko's

    def test_exchange_count_in_the_safety_table(self):
        self.listings(TT.P, 3, ["binance", "kraken", "mexc"])
        self.refresh()
        for path, head in (("/coin/peng", "Safety check"), ("/hr/coin/peng", "Sigurnosna provjera")):
            lang = "hr" if path.startswith("/hr") else "en"
            html = self.html(path)[1]
            block = html[html.index(f"<h2 class=s>{head}</h2>"):]
            block = block[:block.index("<h2", 5)]
            self.assertTrue(block.endswith("</tbody></table></div>" + LINE[lang]), path)   # directly under the table

    def test_listing_block(self):
        d = {"holders": {}, "listing": [{"ex": "Binance", "st": "da", "src": "list"},
                                        {"ex": "OKX", "st": "ne", "src": "list"}]}
        for lang in ("en", "hr"):
            self.assertNotIn(PHRASE, T.holders_html(d, lang))                  # the exchanges' own lists: not CoinGecko's
            cg = T.holders_html(dict(d, holders={"cg_cex": 3, "cg_major": ["Binance"]}), lang)
            line = T.L[lang]["cg_cex"].format(n=3, names=": Binance")
            self.assertIn(f"<p>{line}</p>{LINE[lang]}", cg, lang)             # directly under the CoinGecko sentence
            row = T.holders_html(dict(d, listing=[{"ex": "Binance", "st": "da", "src": "cg"}]), lang)
            self.assertTrue(row.endswith("</table></div>" + LINE[lang]), lang)   # a CoinGecko row: under the table
            self.assertEqual(cg.count(PHRASE), 1)
        self.refresh()                                                         # MIDA's fixture rows are list rows
        page = T._read(mint=TT.A)[0]["data"]
        self.assertTrue(page.get("listing"))
        self.assertNotIn(PHRASE, T.holders_html(page, "en"))


class Graduation(TT.Base):
    ROW = {"created_ts": 1_792_886_400, "launchpad": "pump.fun", "dex": "pumpswap", "fdv0": 33_300.0,
           "top5_buy_share": None, "pool": "pool"}
    DATA = {"similar": {"pump.fun|<$50k": {"n": 10570, "half_dead_h": 1.1, "s24": 0.15},
                        "bags|<$50k": {"n": 45, "half_dead_h": None, "s24": 0.9}}}

    def card(self, lang, row=None):
        with mock.patch.object(T, "_grad_row", return_value=dict(self.ROW, **(row or {}))), \
                mock.patch.object(LT, "summary", return_value=(self.DATA, "ok")):
            return T.graduation_html("M" * 40, lang)

    def test_similar_group_reads_as_on_the_token_check(self):
        en, hr = self.card("en"), self.card("hr")
        self.assertIn("<li>Graduations with a similar start (pump.fun, &lt; $50k FDV at graduation): half were dead "
                      "after 1.1 h; 15% were still alive after a day (10,570 similar graduations, each counted from "
                      "when we first saw it).</li>", en)
        self.assertIn("<li>Bondanja sa sličnim početkom (pump.fun, &lt; $50k FDV pri bondanju): pola ih je bilo mrtvo "
                      "nakon 1,1 h; 15 % ih je bilo živo nakon jednog dana (sličnih bondanja: 10.570, svako brojeno od "
                      "trenutka kad smo ga prvi put vidjeli).</li>", hr)
        self.assertIn("more than half were still alive after 7 days (45 similar graduations, each counted from when we "
                      "first saw it).", self.card("en", {"launchpad": "bags"}))
        self.assertIn("nakon 7 dana (sličnih bondanja: 45, svako brojeno od trenutka kad smo ga prvi put vidjeli).",
                      self.card("hr", {"launchpad": "bags"}))
        for html in (en, hr):
            self.assertNotIn(" tokens)", html)
            self.assertNotIn(" tokena)", html)
            self.assertNotIn("—", html)
            self.assertIn("id=bondanje>", html)
            self.assertEqual(html.count(PHRASE), 1)
        from longtail import check   # the token check's own words for the same count
        self.assertIn("{n} similar graduations, each counted from when we first saw it", check.T["en"]["sim"])
        self.assertIn("sličnih bondanja: {n}, svako brojeno od trenutka kad smo ga prvi put vidjeli", check.T["hr"]["sim"])

    def test_summary_of_more_names_the_section_when_the_page_has_it(self):
        self.refresh()
        word = {"en": "graduation", "hr": "bondanje"}
        for path in ("/coin/mida", "/hr/coin/mida", "/coin/peng", "/hr/coin/peng"):
            lang = "hr" if path.startswith("/hr") else "en"
            public._cache.clear()
            plain = self.html(path)[1]
            self.assertNotIn(word[lang], more(plain), path)                     # no Graduation card: not promised
            self.assertNotIn("id=bondanje", plain, path)
            public._cache.clear()
            with mock.patch.object(T, "_grad_row", return_value=dict(self.ROW)), \
                    mock.patch.object(LT, "summary", return_value=(self.DATA, "ok")):
                html = self.html(path)[1]
            self.assertIn("id=bondanje>", html, path)
            names = re.sub(r"<[^>]+>", " ", more(html))
            self.assertIn(f"· {word[lang]} ·", names, path)
            # the fragment a judge opens: the target is inside "More" and the page's script opens it
            sp = html[html.index("<details class=tkv-more id=more>"):]
            self.assertIn("id=bondanje>", sp, path)
            self.assertIn(T.TK_JS, html, path)
        self.assertIn("getElementById('more')", T.TK_JS)
        self.assertIn("location.hash", T.TK_JS)
        self.assertIn("d.open=true", T.TK_JS)
        self.assertIn("addEventListener('hashchange'", T.TK_JS)


class Macro(TM.Base):
    def full(self, lang):
        M = tumac.snapshot(TM.NOW + 120, self.db, self.mdb)
        cs = tumac.cards(M, lang)
        return M, cs, tumac.summary(M, lang, cs)

    def article(self, html, key):
        i = html.index(f"id={key}>")
        return html[i:html.index("</article>", i)]

    def test_dominance_card_and_no_other_card(self):
        self.collect()
        self.market()
        for lang in ("en", "hr"):
            M, cs, sm = self.full(lang)
            self.assertEqual(U.cg_cards(M, cs), {"dom"})
            html = U.page(lang, {"M": M, lang: (cs, sm)})
            dom = self.article(html, "dom")
            self.assertIn(LINE[lang] + "<details class=mx>", dom, lang)        # under the numbers, above "Explain"
            for k in cs:
                if k != "dom":
                    self.assertNotIn(PHRASE, self.article(html, k), (lang, k))
            self.assertIn("CoinGecko", html.rpartition("Sources: " if lang == "en" else "Izvori: ")[2][:400])      # the sources sentence at the foot names it

    def test_fallback_cards_only_while_the_fallback_stands_in(self):
        cs = {"dom": {}, "funding": {}, "oi": {}, "ls": {}}
        ok, late = {"stale": False}, {"stale": True}
        self.assertEqual(U.cg_cards({"status": {"binance": ok, "bybit": ok, "cg_deriv": ok}}, cs), {"dom"})
        self.assertEqual(U.cg_cards({"status": {"binance": late, "bybit": ok, "cg_deriv": late}}, cs), {"dom"})
        self.assertEqual(U.cg_cards({"status": {"binance": ok, "bybit": late, "cg_deriv": ok}}, cs),
                         {"dom", "funding", "oi"})
        self.assertEqual(U.cg_cards({"status": {"binance": late, "cg_deriv": ok}}, {"funding": {}}), {"funding"})
        self.assertEqual(U.cg_cards({}, {}), set())
        card = {"key": "funding", "title": "T", "value": "1", "line": "l", "what": "w", "now": "n", "means": "m"}
        for lang in ("en", "hr"):
            self.assertNotIn(PHRASE, U.card_html(card, lang))
            self.assertIn(LINE[lang] + "<details class=mx>", U.card_html(card, lang, True))

    def test_what_moves_together(self):
        pairs = {f"{r}|{c}": {"n": 10, "rho": None, "robust": False} for r in KR.ROWS for c in KR.COLS
                 if (r, c) not in KR.SAME}
        M = {"now": TM.NOW, "korel": {"pairs": pairs, "concl": [], "inf_days": 10, "inf_last": TM.NOW - 30 * D}}
        for lang in ("en", "hr"):
            self.assertNotIn(PHRASE, U.korel_html(lang, M), lang)              # no exchange volume number: no credit
        pairs["inf|btc_f3"] = {"n": 64, "rho": -0.41, "robust": True, "strong": True}
        for lang in ("en", "hr"):
            self.assertNotIn(PHRASE, U.korel_html(lang, M), lang)              # a number, but not CoinGecko's
        pairs["exvol|btc_p3"] = {"n": 97, "rho": 0.21, "robust": True}
        for lang in ("en", "hr"):
            html = U.korel_html(lang, M)
            self.assertIn(f"<p class=mnote>{U.esc(U.T[lang]['kor_cg'])}</p>{LINE[lang]}<details class=mx>", html, lang)
            self.assertEqual(html.count(PHRASE), 1)
        del pairs["exvol|btc_p3"]
        pairs["fng|exvol0"] = {"n": 97, "rho": 0.1, "robust": False}           # the column is the same series
        self.assertIn(LINE["en"], U.korel_html("en", M))
        del pairs["fng|exvol0"]
        M["korel"]["chart_vol"] = [(TM.NOW - k * D, 5e8 + k, 9e9 + k) for k in range(8, 0, -1)]   # the index chart
        self.assertIn(LINE["hr"], U.korel_html("hr", M))

    def test_survival_line_of_market_now(self):
        for lang, link in (("en", "How we count"), ("hr", "Kako brojimo")):
            html = U.now_html(lang, {}, {}, None, LT2)
            self.assertIn(f"{link} →</a>{LINE[lang]}</li>", html, lang)        # next to the tracker's number
            self.assertEqual(html.count(PHRASE), 1)
            self.assertNotIn(PHRASE, U.now_html(lang, {}, {"ls": {"line": "x: y"}}, None, None), lang)

    def test_funding_line_of_market_now_while_the_fallback_stands_in(self):
        """The "Market now" funding line prints the funding card's number: the credit follows it only while
        CoinGecko's /derivatives reading stands in for Binance or Bybit (the same rule as the card)."""
        ok, late = {"stale": False}, {"stale": True}
        cs = {"funding": {"value": "+0.0100%", "line": "Positive: longs pay shorts. More."}}
        for lang in ("en", "hr"):
            fb = U.now_html(lang, {"status": {"binance": late, "bybit": ok, "cg_deriv": ok}}, cs, None, None)
            self.assertIn(f"Positive: longs pay shorts.{LINE[lang]}</li>", fb, lang)
            self.assertEqual(fb.count(PHRASE), 1)
            for st in ({"binance": ok, "bybit": ok, "cg_deriv": ok}, {"binance": late, "bybit": ok, "cg_deriv": late}):
                self.assertNotIn(PHRASE, U.now_html(lang, {"status": st}, cs, None, None), (lang, st))


class CoinList(TT.Base):
    def test_the_list_shows_no_coingecko_data_and_no_credit(self):
        self.refresh()
        for path in ("/solana-meme-coins", "/hr/solana-meme-coini"):
            code, html = self.html(path)
            self.assertEqual(code, 200)
            self.assertIn("PENG", html)
            self.assertIn("· Jupiter, MemeSonar</p>", html)                    # the table's own source line
            self.assertNotIn(PHRASE, html, path)
            self.assertNotIn("CoinGecko", html.split("<main", 1)[1].split("</main>")[0], path)


if __name__ == "__main__":
    unittest.main()
