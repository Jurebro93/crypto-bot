"""RASPON-STRANICE (8.12., revizija, prijedlog 5, drugi dio): the ONE range (raspon/) on the token pages, the app list
"U rasponu sada", the band data for the chart, the one count on the calls page and the range in the public API.

    * the block sits right under the price on the public page (midcap page and top 100 coin page, EN and HR) and under
      the verdict in the app; it is hidden for malo / ceka / izvan and for a token without a row; a stale reading never
      says "in a range" (the public page leaves the block out, the app says the data are not fresh)
    * four numbers: width, how long, full moves, earlier ranges that broke down (k of n): never moves without breaks
    * the third sentence says where the range is heading only when an earlier range exists, with the right direction
    * the old 30-day range rows, the bounce rows and the bounce table are gone from the page, the interpretation and
      the AI opinion's basis; the owner-only "Naša zona ulaza" section prints exactly what it printed before
    * the list: gated tokens left out, the price closest to the low first, the count sentence, the empty sentences
    * no threshold, parameter or formula of the calculation in any text or API field

Offline: temporary databases, no network."""
import contextlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_tokenstranice_offline as TT  # noqa: E402
from raspon import jezgra, store as RS  # noqa: E402
from tokenstranice import podaci, tumac  # noqa: E402
from ui import i18n, javniapi, marketcalls, public, tokens, tokenstranica  # noqa: E402
from tests.test_top20_offline import na_popis  # noqa: E402

D, H, NOW = TT.D, 3600, TT.NOW
A, B, C, F, G, P = TT.A, TT.B, TT.C, TT.F, TT.G, TT.P
X = "RaspXxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxpump"     # in raspon.db, unknown to the collector (gated)

# the names of the calculation's parameters: none may appear in a text or an API field ("proboj", "prozor" are also
# plain words of the sentences, "probojem iznad vrha", so the check is on the key names and on the values below)
PARAM_WORDS = tuple(k for k in jezgra.parametri() if "_" in k) + ("SMJER_DIO", "threshold", "parametar", "parameter")


def stanje(mint, sym, status, **kw):
    """A stanje row; a live range only with status raspon."""
    row = {"mint": mint, "simbol": sym, "status": status, "izracun_ts": NOW - 600, "clan": 1, "u_rasponu": 0,
           "obradeno_ts": NOW - 4 * H, "prva_ts": NOW - 60 * D, "svijeca_n": 300, "cijena": 0.0114,
           "cijena_ts": NOW - 300, "zavrseno": 0, "dolje": 0, "gore": 0, "izblijedio": 0, "rupa": 0,
           "med_zivot_s": None}
    row.update(kw)
    return row


def live(mint, sym, lo, hi, pol, od=NOW - 6 * D, hodova=2, **kw):
    return stanje(mint, sym, "raspon", u_rasponu=1, od_ts=od, lo=lo, hi=hi, hodova=hodova, polozaj=pol, **kw)


def build(path, rows, eps, pk_ts=NOW - 600):
    """raspon.db with the stanje rows and the epizode (mint, od_ts, do_ts, lo, hi, kako, hodova)."""
    if os.path.exists(path):
        os.remove(path)
    con = RS.connect(path)
    tids = {}
    for r in rows:
        tid, _ = RS.tid_of(con, r["mint"], r.get("simbol"), NOW - 90 * D)
        tids[r["mint"]] = tid
        RS.put_stanje(con, dict(r, tid=tid))
    for mint, od, do, lo, hi, kako, hod in eps:
        tid = tids.get(mint) or RS.tid_of(con, mint, None, NOW - 90 * D)[0]
        con.execute("INSERT INTO epizode (tid, od_ts, lo, hi, pol0, do_ts, kako, hodova, upisano_ts) "
                    "VALUES (?,?,?,?,?,?,?,?,?)", (tid, od, lo, hi, 0.5, do, kako, hod, od))
    RS.kv_put(con, "ucinak", {"ts": pk_ts, "tokena": len(rows), "zavrseno": 40, "dolje": 14, "gore": 15,
                              "izblijedio": 11, "rupa": 0})
    RS.kv_put(con, "pokrivenost", {"ts": pk_ts, "tokena": len(rows), "po_statusu": {}})
    con.commit()
    con.close()


# MIDA: a live range at 35 % of its height, three ended ranges before it (one broke down), the one just before it
# higher: the range is moving down. PENG (top 100): a live range at 60 %, no earlier range: no third sentence.
A_EPS = [(A, NOW - 40 * D, NOW - 32 * D, 0.030, 0.045, "gore", 1),
         (A, NOW - 30 * D, NOW - 22 * D, 0.025, 0.035, "izblijedio", 0),
         (A, NOW - 14 * D, NOW - 7 * D, 0.018, 0.026, "dolje", 2),
         (A, NOW - 6 * D, None, 0.010, 0.014, None, 2)]
P_EPS = [(P, NOW - 3 * D, None, 0.025, 0.033, None, 1)]


def default_rows():
    return [live(A, "MIDA", 0.010, 0.014, 0.35, zavrseno=3, dolje=1, gore=1, izblijedio=1, med_zivot_s=8 * D),
            live(P, "PENG", 0.025, 0.033, 0.60, od=NOW - 3 * D, hodova=1)]


class Base(TT.Base):
    def setUp(self):
        super().setUp()
        self.old_rdb = os.environ.get("RASPON_DB")
        self.rdb = os.path.join(self.d, "raspon.db")
        os.environ["RASPON_DB"] = self.rdb
        build(self.rdb, default_rows(), A_EPS + P_EPS)

    def tearDown(self):
        if self.old_rdb is None:
            os.environ.pop("RASPON_DB", None)
        else:
            os.environ["RASPON_DB"] = self.old_rdb
        super().tearDown()

    def rebuild(self, rows, eps=(), pk_ts=NOW - 600):
        build(self.rdb, rows, list(eps), pk_ts)
        public._cache.clear()

    def pages(self, slug):
        return {lang: self.html(path)[1] for lang, path in (("en", f"/coin/{slug}"), ("hr", f"/hr/coin/{slug}"))}

    def app(self, mint, sym="MIDA"):
        """The app's token page (ui/pages.token) with every outside source stubbed (as tests/test_zapis_stranice)."""
        from ui import data, evidence, pages, tokenchart
        pair = {"url": "https://dexscreener.com/solana/pair", "dexId": "raydium",
                "baseToken": {"name": "Mida Coin", "symbol": sym}, "priceUsd": "0.0114", "marketCap": 12_100_000,
                "fdv": 12_100_000, "liquidity": {"usd": 600_000}, "volume": {"h1": 41_000},
                "txns": {"h1": {"buys": 166, "sells": 78}}, "priceChange": {"m5": 0.2, "h1": 1.4, "h6": 2.2, "h24": 4.5},
                "pairCreatedAt": (time.time() - 120 * D) * 1000}
        rug = {"mint": mint, "symbol": sym, "verdict": "PROLAZI", "score": 94, "checked_at": NOW - 600, "top10_pct": 18.5,
               "data": {"name": "Mida Coin", "hard_fails": [], "flags": [], "positives": [], "authorities": {},
                        "holders": {"top10_pct": 18.5}}}
        top = {mint: {"verdict": "prosao", "rc": {"holders": 1000, "top10": 18.5}, "safety": {}, "state": {}}}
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


def walk_en(html):
    """The app page in English (ui/i18n walk with the static dictionary only): (missing segments, English page)."""
    missing = []
    i18n._load()
    tok = i18n.LANG.set("en")
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            names = i18n._NAMES.set(i18n._names_rx(html))
            out = i18n._walk(html)
            i18n._NAMES.reset(names)
    finally:
        i18n.LANG.reset(tok)
    return missing, out


def block(html):
    """The range block's HTML (from <section ... id=raspon> to its </section>), "" without one."""
    m = re.search(r"<section class=['\"]?rsp[^>]*id=raspon>.*?</section>", html, re.S)
    return m.group(0) if m else ""


# ---------- the token pages ------------------------------------------------------------------------------------------

class TokenPage(Base):
    def test_midcap_page_block_under_the_price_en_and_hr(self):
        self.refresh()
        pg = self.pages("mida")
        en, hr = block(pg["en"]), block(pg["hr"])
        self.assertTrue(en and hr)
        for s in ("In a range · at 35% of its height", "Width", "40%", "Lasting", "6 days",
                  "Full moves from low to high", "<b>2</b>", "Earlier ranges that broke down", "1 of 3",
                  "low $0.01", "high $0.014",
                  "The range is moving down: this one sits lower than the previous one, which ran from $0.018 to $0.026."):
            self.assertIn(s, en, s)
        # 9.12. (proposal 6, two screens): raspon/'s own sentence is now one of the verdict's reasons on the first
        # screen, not repeated in the tile
        verdict = re.search(r"<section class=tkv-v id=presuda>.*?</section>", pg["en"], re.S).group(0)
        self.assertIn("The range from $0.01 to $0.014 has lasted 6 days", verdict)
        self.assertIn("In a range · at 35% of its height", verdict)
        self.assertEqual(pg["en"].count("The range from $0.01 to $0.014 has lasted 6 days"), 1)
        for s in ("U rasponu · na 35 % visine", "Širina", "40 %", "Traje", "6 dana", "Punih hodova od dna do vrha",
                  "Ranijih raspona puklo dolje", "1 od 3", "dno $0,01", "vrh $0,014",
                  "Raspon se spušta: ovaj je niži od prethodnog, koji je bio od $0,018 do $0,026."):
            self.assertIn(s, hr, s)
        # 9.12. (proposal 6): the first tile of the second screen: after the cards, the verdict and the chart, before
        # the statistics (which now sit behind "More")
        for html in pg.values():
            i = html.index("id=raspon")
            self.assertGreater(i, html.index("<div class=cards>"))
            self.assertGreater(i, html.index('<figure class="gf"'))
            self.assertLess(i, html.index("<details class=tkv-more"))

    def test_top100_coin_page_block_en_and_hr_without_an_earlier_range(self):
        self.refresh()
        pg = self.pages("peng")
        en, hr = block(pg["en"]), block(pg["hr"])
        self.assertIn("In a range · at 60% of its height", en)
        self.assertIn("U rasponu · na 60 % visine", hr)
        self.assertIn("none ended yet", en)
        self.assertIn("nijedan završen", hr)
        for s in ("moving down", "moving up", "holding", "The ranges"):
            self.assertNotIn(s, en, s)
        for s in ("spušta", "penje", "drži istu razinu", "Rasponi"):
            self.assertNotIn(s, hr, s)
        self.assertGreater(pg["en"].index("id=raspon"), pg["en"].index("<div class=cards>"))

    def test_app_block_both_languages_no_translation_call(self):
        self.refresh()
        html = self.app(A)
        b = block(html)
        self.assertIn("rsp-app", b)
        self.assertIn("U rasponu · na 35 % visine", b)
        self.assertIn("In a range · at 35% of its height", b)
        self.assertIn('lang=hr translate=no', b)
        self.assertIn('lang=en translate=no', b)
        self.assertLess(html.index("ms-verdict"), html.index("id=raspon"))   # under the verdict
        missing, out = walk_en(b)                                       # the block needs no dictionary entry
        self.assertEqual(missing, [])
        self.assertIn("In a range · at 35% of its height", out)
        self.assertIn("U rasponu · na 35", out)                 # left in Croatian (hidden by the English page's CSS)
        css = tokenstranica.RASPON_CSS
        self.assertIn("html[lang=en] .rsp-app .rsp-en{display:block}", css)
        self.assertIn("html[lang=en] .rsp-app .rsp-hr{display:none}", css)

    def test_hidden_for_unmeasured_untracked_and_unknown_tokens(self):
        for st in ("malo", "ceka", "izvan"):
            self.rebuild([stanje(A, "MIDA", st), live(P, "PENG", 0.025, 0.033, 0.6)], P_EPS)
            self.assertEqual(tokenstranica.raspon_html(A, "en"), "", st)
            self.assertEqual(tokenstranica.raspon_html(A, "hr"), "", st)
            self.assertEqual(tokenstranica.raspon_html(A, "hr", app=True), "", st)
        self.assertEqual(tokenstranica.raspon_html("Nijedan" + "x" * 37, "en"), "")      # no row at all
        self.rebuild([stanje(A, "MIDA", "malo")])
        self.refresh()
        for lang, html in self.pages("mida").items():
            self.assertNotIn("id=raspon", html, lang)
        os.remove(self.rdb)                                                         # no raspon.db at all
        public._cache.clear()
        self.assertEqual(self.html("/coin/mida")[0], 200)
        self.assertNotIn("id=raspon", self.html("/coin/mida")[1])
        self.assertEqual(tokenstranica.raspon_html(A, "hr", app=True), "")

    def test_stale_never_says_in_a_range(self):
        rows = default_rows()
        rows[0]["izracun_ts"] = NOW - 7 * H                                         # older than a row may be
        self.rebuild(rows, A_EPS + P_EPS)
        self.assertEqual(podaci.raspon_of(A)["status"], "zastarjelo")
        self.assertEqual(tokenstranica.raspon_html(A, "en"), "")
        self.assertEqual(tokenstranica.raspon_html(A, "hr"), "")
        app = tokenstranica.raspon_html(A, "hr", app=True)
        self.assertIn("Podaci o rasponu nisu svježi (zadnji izračun ", app)
        self.assertIn("The range data are not fresh (last computed ", app)
        for s in ("U rasponu", "In a range", "Width", "Širina"):
            self.assertNotIn(s, app, s)
        self.refresh()
        for lang, html in self.pages("mida").items():
            self.assertNotIn("U rasponu ·", html, lang)
            self.assertNotIn("In a range", html, lang)
        self.assertNotIn("U rasponu", self.app(A))

    def test_not_in_a_range_says_how_the_last_one_ended(self):
        z = (A, NOW - 10 * D, NOW - 2 * D, 0.011, 0.015, "dolje", 1)
        self.rebuild([stanje(A, "MIDA", "nema", zavrseno=2, dolje=1, gore=1)],
                     [(A, NOW - 20 * D, NOW - 12 * D, 0.020, 0.028, "gore", 3), z])
        en, hr = tokenstranica.raspon_html(A, "en"), tokenstranica.raspon_html(A, "hr")
        self.assertIn("Not in a range", en)
        self.assertIn("It is not in a range now: the last one (from $0.011 to $0.015) ended on", en)
        self.assertIn("with a drop below its low", en)
        self.assertIn("Nije u rasponu", hr)
        self.assertIn("Sada nije u rasponu: zadnji raspon (od $0,011 do $0,015) završio je", hr)
        self.assertIn("Ranijih raspona puklo dolje", hr)
        self.assertIn("1 od 2", hr)
        self.assertIn("Rasponi se spuštaju", hr)                  # the last one sat lower than the one before it
        self.assertNotIn("U rasponu ·", hr)
        self.assertNotIn("In a range ·", en)

    def test_the_app_says_whose_record_it_is(self):
        """28.12.: in the app "tokens we follow" are the 20; this record is that of all the tokens we measure. The public pages keep their words."""
        self.refresh()
        app = tokenstranica.raspon_html(A, "hr", app=True)
        self.assertIn("kod svih tokena koje mjerimo padom ispod dna završilo je", app)
        self.assertIn("across all the tokens we measure ", app)
        self.assertNotRegex(app, "praćenih tokena|tracked tokens")
        self.assertIn("kod svih praćenih tokena", tokenstranica.raspon_html(A, "hr"))
        self.assertIn("across all tracked tokens", tokenstranica.raspon_html(A, "en"))

    def test_moves_never_without_breaks(self):
        self.refresh()
        for html in list(self.pages("mida").values()) + [tokenstranica.raspon_html(A, "hr", app=True)]:
            for b in (block(html),):
                moves = len(re.findall(r"Full moves|Punih hodova", b))
                breaks = len(re.findall(r"broke down|puklo dolje", b))
                self.assertGreater(moves, 0)
                self.assertEqual(moves, breaks)

    def test_no_threshold_or_formula_in_the_block(self):
        self.refresh()
        texts = list(self.pages("mida").values()) + [tokenstranica.raspon_html(A, "hr", app=True)]
        p = jezgra.parametri()
        for html in texts:
            b = re.sub(r"<style>.*?</style>", "", block(html), flags=re.S)
            for w in PARAM_WORDS:
                self.assertNotIn(w, b, w)
            for s in ("formula", "=", "×", "log"):
                self.assertNotIn(s, re.sub(r"<[^>]+>", "", b), s)
            for k in ("proboj", "sirina_min", "sirina_max"):     # the definition's percentages as such
                self.assertIsNone(re.search(r"(?<![\d,.])%d ?%%" % round(p[k] * 100), b), k)


class Direction(Base):
    def row_with_prev(self, prev, cur=(0.010, 0.014)):
        self.rebuild([live(A, "MIDA", cur[0], cur[1], 0.4, zavrseno=1, gore=1)],
                     [(A, NOW - 14 * D, NOW - 7 * D, prev[0], prev[1], "gore", 1),
                      (A, NOW - 6 * D, None, cur[0], cur[1], None, 1)])
        return tokenstranica.raspon_html(A, "hr"), tokenstranica.raspon_html(A, "en")

    def test_down_up_and_level(self):
        hr, en = self.row_with_prev((0.018, 0.026))
        self.assertIn("Raspon se spušta: ovaj je niži od prethodnog, koji je bio od $0,018 do $0,026.", hr)
        self.assertIn("The range is moving down", en)
        hr, en = self.row_with_prev((0.005, 0.007))
        self.assertIn("Raspon se penje: ovaj je viši od prethodnog, koji je bio od $0,005 do $0,007.", hr)
        self.assertIn("The range is moving up", en)
        hr, en = self.row_with_prev((0.0102, 0.0139))
        self.assertIn("Raspon drži istu razinu: prethodni je bio od $0,0102 do $0,0139.", hr)
        self.assertIn("The range is holding its level", en)

    def test_absent_without_an_earlier_range(self):
        self.rebuild([live(A, "MIDA", 0.010, 0.014, 0.4)], [(A, NOW - 6 * D, None, 0.010, 0.014, None, 1)])
        hr, en = tokenstranica.raspon_html(A, "hr"), tokenstranica.raspon_html(A, "en")
        self.assertIn("U rasponu · na 40 % visine", hr)
        for s in ("spušta", "penje", "drži istu razinu", "Rasponi"):
            self.assertNotIn(s, hr, s)
        self.assertEqual(len(re.findall(r"<p>", block(hr))), 2)          # the two sentences of raspon/, no third
        self.assertEqual(len(re.findall(r"<p>", block(en))), 2)

    def test_smjer_alone(self):
        r = {"status": "raspon", "od_ts": 100}
        self.assertIsNone(podaci.smjer(r, [{"od_ts": 100, "do_ts": None, "dno": 1.0, "vrh": 1.3}]))
        self.assertIsNone(podaci.smjer(r, []))
        self.assertIsNone(podaci.smjer({"status": "zastarjelo"}, [{"od_ts": 1, "dno": 1, "vrh": 2}]))
        s = podaci.smjer(r, [{"od_ts": 100, "do_ts": None, "dno": 2.0, "vrh": 2.6},
                             {"od_ts": 50, "do_ts": 90, "dno": 1.0, "vrh": 1.3}])
        self.assertEqual((s["kamo"], s["zivi"]), ("gore", True))


# ---------- the old range displays are gone; the owner's zone section is unchanged ---------------------------------

class OldRangeGone(Base):
    def test_page_has_no_30_day_range_rows_nor_bounces(self):
        self.refresh()
        pg = self.pages("mida")
        for s in ("30-day range", "Position in the 30-day range", "Visits to the 30-day bottom",
                  "Bounces that reached +15 % in 7 days", "Median best / worst 7 days after",
                  "Last bounces from the bottom of the 30-day range", "of its 30-day range"):
            self.assertNotIn(s, pg["en"], s)
        for s in ("Raspon 30 dana", "Položaj u rasponu 30 dana", "Dolasci na dno 30 dana", "Odbijanja koja su dosegla",
                  "Zadnja odbijanja s dna", "30-dnevnog raspona"):
            self.assertNotIn(s, pg["hr"], s)
        self.assertIn("Typical daily range", pg["en"])          # the daily range (volatility) stays
        self.assertIn("Tipičan dnevni raspon", pg["hr"])

    def test_interpretation_and_opinion_basis_without_old_range(self):
        d = {"range": {"med": 12.0, "p25": 8.0, "p75": 16.0, "n": 30, "lo30": 0.01, "hi30": 0.02, "pos30": 40.0,
                       "width30": 100.0},
             "m": {"bounce_n": 4, "hit15": 0.5, "med_up7": 20.0, "med_dn7": -9.0, "days_history": 60},
             "bounces": [{"ts": NOW - 5 * D, "up7": 20.0, "dn7": -9.0}]}
        for lang in ("en", "hr"):
            h = tokenstranica.interpret_html(d, lang)
            self.assertNotIn(tumac.T[lang]["pos"].split("{")[0], h)
            self.assertNotIn(tumac.T[lang]["bounce"].split("{")[0], h)
        facts = " ".join(podaci.basis(d)["facts"])
        self.assertNotIn("30-day range", facts)
        self.assertNotIn("bottom of its", facts)
        self.assertIn("Typical day", facts)
        s = tokenstranica.stats_html(d, "en")
        self.assertNotIn("30-day", s)
        self.assertNotIn("Last bounces", s)
        self.assertIn("Typical daily range", s)
        # the stored numbers themselves stay (seo, the snapshot)
        self.assertEqual(d["range"]["pos30"], 40.0)
        self.assertEqual(podaci.sane({"range": {"pos30": -4.0}})["range"]["pos30"], 0.0)

    def test_stored_opinion_that_quotes_the_old_range_waits_for_its_rewrite(self):
        self.refresh()
        new = podaci.BASIS_MARK + ' "facts": ["Typical day, from its low to its high: 12 %."]}'
        old = (podaci.BASIS_MARK + ' "facts": ["Position in its 30-day range: 40 % (0 % is the bottom, 100 % the top).", '
               '"Visits to the bottom of its 30-day range: 4; 50 % of them reached +15 % within 7 days."]}')

        def put(text, basis):
            con = sqlite3.connect(os.environ["TOKENSTRANICE_DB"])
            con.execute("INSERT OR REPLACE INTO opinions (mint, ts, model, data, cost_usd, basis) VALUES (?,?,?,?,?,?)",
                        (A, NOW, "m", json.dumps({"en": {"text": text, "risks": ["Thin pool"]},
                                                  "hr": {"text": text, "risks": ["Tanak pool"]}}), 0.002, basis))
            con.commit()
            con.close()
            public._cache.clear()
            TT.TS.reset_cache()
        ok = "Typical daily range of 12 % and steady volume on 20 of 30 days; the price fell 20 % in 30 days."
        for basis in (new, old):
            put(ok, basis)
            self.assertIn("steady volume on 20 of 30 days", self.html("/coin/mida")[1])
        bounced = "It bounced off the bottom four times in a month with steady volume every day."
        for bad, basis in (("It sits at 40 % of its 30-day range and steady volume keeps coming in every day.", new),
                           ("It sits at 40 % of its 30-day range and steady volume keeps coming in every day.", old),
                           (bounced, old)):
            put(bad, basis)
            html = self.html("/coin/mida")[1]
            self.assertNotIn(bad[:30], html)
            self.assertIn("No AI opinion yet", html)

    def test_a_rewritten_opinion_that_says_bounce_stays_on_the_page(self):
        """9.12. (review): the bounce words hide only an opinion written from the old basis. The daily rewrite gets the
        new basis (no 30-day range, no bounces); if it says "bounce" in another sense it is shown, or every paid
        rewrite of that token would be hidden again."""
        self.refresh()
        text = "The price tends to bounce when Bitcoin rises; steady volume on 20 of 30 days."
        con = sqlite3.connect(os.environ["TOKENSTRANICE_DB"])
        con.execute("INSERT OR REPLACE INTO opinions (mint, ts, model, data, cost_usd, basis) VALUES (?,?,?,?,?,?)",
                    (A, NOW, "m", json.dumps({"en": {"text": text, "risks": ["Thin pool"]},
                                              "hr": {"text": "Cijena nakon odskoka Bitcoina obično raste.",
                                                     "risks": ["Tanak pool"]}}), 0.002,
                     json.dumps(podaci.basis({"symbol": "MIDA", "range": {"med": 12.0, "p25": 8.0, "p75": 15.0,
                                                                          "pos30": 40.0, "lo30": 0.01, "hi30": 0.02},
                                              "m": {"bounce_n": 4, "hit15": 0.5}}), ensure_ascii=False)))
        con.commit()
        con.close()
        public._cache.clear()
        TT.TS.reset_cache()
        self.assertIn("tends to bounce when Bitcoin rises", self.html("/coin/mida")[1])
        self.assertIn("nakon odskoka Bitcoina", self.html("/hr/coin/mida")[1])

    def test_owner_zone_section_byte_identical(self):
        """ui/tokenstranica._ours_html ("Naša zona ulaza i tradeovi", the state of the daily trading rule): the exact
        output of the base commit for four inputs, since 25.12. inside one element that run_ui cuts out of every copy
        but the owner's and the admins'."""
        cases = [
            ({"ours": {"zone": {"ok": True, "lo": 0.0102, "hi": 0.0131, "s_hi": 0.011, "width": 0.284},
                       "trades": [{"ts": 1765000000, "what": "demo kupnja", "status": "zatvoreno", "ret": 0.123,
                                   "why": "dno zone"},
                                  {"ts": 1765086400, "what": "pravi novac", "status": "otvoreno", "ret": -0.04,
                                   "why": None}]}},
             '<h2>Naša zona ulaza i tradeovi</h2><p>Dnevno pravilo (48 h zona): dno $0,0102, vrh $0,0131, ulaz ispod '
             '$0,0110 (širina 28 %).</p><div class=tw><table><thead><tr><th>Otvoreno</th><th>Što</th><th>Status</th>'
             '<th class=n>Rezultat</th><th class=n>Razlog</th></tr></thead><tbody><tr><td>2025-12-06</td><td>demo kupnja'
             '</td><td>zatvoreno</td><td class=n><span class=pos>+12%</span></td><td class=n>dno zone</td></tr><tr><td>'
             '2025-12-07</td><td>pravi novac</td><td>otvoreno</td><td class=n><span class=neg>-4%</span></td><td class=n>'
             '</td></tr></tbody></table></div>'),
            ({"ours": {"zone": {"ok": False, "why": "premalo svijeća"}, "trades": []}},
             '<h2>Naša zona ulaza i tradeovi</h2><p class=mut>Dnevno pravilo trenutno nema zonu: premalo svijeća.</p>'
             '<p class=mut>Još nismo trgovali ovim tokenom.</p>'),
            ({"ours": {}}, '<h2>Naša zona ulaza i tradeovi</h2><p class=mut>Još nismo trgovali ovim tokenom.</p>'),
            ({}, '<h2>Naša zona ulaza i tradeovi</h2><p class=mut>Još nismo trgovali ovim tokenom.</p>'),
        ]
        for d, want in cases:
            self.assertEqual(tokenstranica._ours_html(d), f"<section class=adm-only>{want}</section>")


# ---------- the band data for the chart ------------------------------------------------------------------------------

class Band(Base):
    def test_pojas_shape(self):
        b = podaci.pojas(A)
        self.assertEqual(b["status"], "raspon")
        self.assertEqual(b["sada"], {"dno": 0.010, "vrh": 0.014, "od_ts": NOW - 6 * D})
        self.assertEqual([e["kako"] for e in b["ranije"]], ["gore", "izblijedio", "dolje"])      # oldest first
        self.assertEqual(set(b["ranije"][0]), {"od_ts", "do_ts", "dno", "vrh", "kako"})
        self.assertTrue(all(e["do_ts"] for e in b["ranije"]))                                    # the live one apart

    def test_pojas_without_a_live_range_or_a_row(self):
        rows = default_rows()
        rows[0]["izracun_ts"] = NOW - 7 * H
        self.rebuild(rows, A_EPS + P_EPS)
        b = podaci.pojas(A)
        self.assertEqual(b["status"], "zastarjelo")
        self.assertIsNone(b["sada"])                    # a stale reading is never "in a range now"
        self.assertEqual(len(b["ranije"]), 3)
        self.assertIsNone(podaci.pojas("Nijedan" + "x" * 37))
        os.remove(self.rdb)
        self.assertIsNone(podaci.pojas(A))


# ---------- the app list "U rasponu sada" ----------------------------------------------------------------------------

class List(Base):
    def setUp(self):
        super().setUp()
        con = sqlite3.connect(os.environ["MIDCAP_DB"])
        con.execute("UPDATE tokens SET member=0 WHERE mint=?", (C,))            # left the collector: gated
        con.commit()
        con.close()
        self.rebuild([live(A, "MIDA", 0.010, 0.014, 0.35, zavrseno=3, dolje=1),
                      live(B, "THIN", 0.0020, 0.0026, -0.05, hodova=0),
                      live(C, "GONE", 0.0030, 0.0040, 0.10),
                      live(F, "TINY", 0.0050, 0.0070, 0.80, hodova=5, zavrseno=2, dolje=2),
                      live(X, "XXX", 0.0010, 0.0014, 0.20),
                      stanje(G, "PENG", "nema")], A_EPS)

    def test_gated_out_and_closest_to_the_low_first(self):
        rows = podaci.u_rasponu()
        self.assertEqual([r["mint"] for r in rows], [B, A, F])          # C left the collector, X it never knew: the public list
        na_popis(self, (F, G, A))                                       # 28.12.: the app shows only those among the 20
        self.assertEqual([r["mint"] for r in podaci.u_rasponu()], [B, A, F])                  # the public list stays
        html = tokens.page({"t": "raspon"}, now=time.time())[1]
        i = [html.index(f'href="/token/{m}"') for m in (A, F)]
        self.assertEqual(i, sorted(i))
        for m in (B, C, X, G):
            self.assertNotIn(f'href="/token/{m}"', html)
        self.assertIn("U rasponu su 2 tokena s popisa Top 20: ", html)
        self.assertRegex(html, r"Već \d+ dana između \$0,01 i \$0,014\. Sada je oko sredine\. Kod njega je dosad 1 od 3 takva razdoblja završilo padom ispod donje cijene\.")
        self.assertRegex(html, r"For \d+ days between \$0\.005 and \$0\.007\. Now it is nearer the high\. So far 2 of its 2 such periods ended with a fall below the low\.")
        na_popis(self, (B, F, G, A))
        html = tokens.page({"t": "raspon"}, now=time.time())[1]
        self.assertLess(html.index(f'href="/token/{B}"'), html.index(f'href="/token/{A}"'))
        self.assertIn("Sada je ispod donje cijene. Kako kod njega takvo razdoblje završi, još nismo vidjeli.", html)
        self.assertIn("left:0.0%", html)                                 # the mark stays on the bar
        for x in ("puni hod", "puklo", "visine raspona"):                # words nobody explains
            self.assertNotIn(x, html)
        from ui import html as HT
        self.assertIn('href="/tokens?t=raspon" class="on"', HT.red("/tokens"))   # 25.12.: the views are the row of the page

    def test_a_gate_that_cannot_answer_keeps_a_token_off(self):
        def bad(mint):
            if mint == A:
                raise sqlite3.OperationalError("locked")
            return {"prikaz": True}
        self.assertEqual([r["mint"] for r in podaci.u_rasponu(stanje=bad)], [B, C, X, F])

    def test_a_row_in_words(self):
        def r(pol=.5, dana=8, n=0, k=0, g=0):
            return tokens._rs_recenice({"dno": .02092, "vrh": 1.5, "polozaj": pol, "traje_s": None if dana is None else dana * D, "povijest": {"zavrseno": n, "dolje": k, "gore": g}})
        self.assertEqual(r(n=5, k=2), ("Već 8 dana između $0,02092 i $1,50. Sada je oko sredine. Kod njega su dosad 2 od 5 takvih razdoblja završila padom ispod donje cijene.",
                                       "For 8 days between $0.02092 and $1.50. Now it is around the middle. So far 2 of its 5 such periods ended with a fall below the low."))
        for x, hr, en in ((dict(dana=1), "Već 1 dan između", "For 1 day between"), (dict(dana=.2), "Manje od jednog dana između", "For less than a day between"), (dict(dana=None), "Između", "Between"),
                          (dict(pol=.1), "Sada je bliže donjoj cijeni.", "Now it is nearer the low."), (dict(pol=1.2), "Sada je iznad gornje cijene.", "Now it is above the high."),
                          (dict(n=1, k=1), "Prošlo takvo razdoblje završilo je padom ispod donje cijene.", "Its last such period ended with a fall below the low."),
                          (dict(n=1, g=1), "završilo je rastom iznad gornje cijene.", "ended with a rise above the high."), (dict(n=1), "završilo je bez jačeg pomaka.", "ended without a stronger move."),
                          (dict(n=6), "Kod njega dosad nijedno od 6 takvih razdoblja nije završilo padom ispod donje cijene.", "So far none of its 6 such periods ended with a fall below the low."),
                          (dict(n=7, k=5), "Kod njega je dosad 5 od 7 takvih razdoblja završilo padom", "So far 5 of its 7 such periods")):
            for a, b in zip((hr, en), r(**x)):
                self.assertIn(a, b)

    def test_head_sentence_forms(self):
        self.assertEqual(tokens.raspon_head(1), "U rasponu je 1 token.")
        self.assertEqual(tokens.raspon_head(3), "U rasponu su 3 tokena. Prvi su oni najbliže dnu.")
        self.assertEqual(tokens.raspon_head(9), "U rasponu je 9 tokena. Prvi su oni najbliže dnu.")
        self.assertEqual(tokens.raspon_head(21), "U rasponu je 21 token. Prvi su oni najbliže dnu.")
        self.assertEqual(tokens.raspon_head(12), "U rasponu je 12 tokena. Prvi su oni najbliže dnu.")

    def test_empty_sentences(self):
        def tab():
            return tokens.raspon_tab(tokens._raspon_rows({A}))
        self.assertIn("Trenutno nijedan praćeni token nije u rasponu.", tokens.raspon_tab([]))
        self.assertIn("Podaci o rasponu nisu svježi", tokens.raspon_tab(None))
        self.assertIn(f'href="/token/{A}"', tab())
        self.rebuild([stanje(A, "MIDA", "nema")])                         # a fresh pass, nobody in a range
        self.assertIn("Trenutno nijedan praćeni token nije u rasponu.", tab())
        self.rebuild([live(A, "MIDA", 0.01, 0.014, 0.3, izracun_ts=NOW - 7 * H)], pk_ts=NOW - 7 * H)   # stale
        self.assertEqual(podaci.u_rasponu(), [])
        self.assertIn("Podaci o rasponu nisu svježi", tab())
        os.remove(self.rdb)
        self.assertIn("Podaci o rasponu nisu svježi", tab())
        with mock.patch.object(podaci, "raspon_svjez", side_effect=RuntimeError("x")):
            self.assertIsNone(tokens._raspon_rows({A}))                  # a reader that fails never takes the page down

    def test_tab_in_the_switch_and_the_default_view(self):
        # 28.12. (vlasnik: only the best 20 memecoins): the page opens on the 20, whatever the range data say
        from ui import html as HT
        na_popis(self, (A, B, F))
        for qs in ({}, {"t": "najveci"}, {"t": "novi"}, {"t": "bnb"}):
            self.assertEqual(tokens.tab_of(qs), "najveci")
        tokens.page({}, now=time.time())
        self.assertIn('href="/tokens?t=najveci" class="on"', HT.red("/tokens"))
        html = tokens.page({"t": "raspon"}, now=time.time())[1]
        sw = HT.red("/tokens")
        self.assertIn('href="/tokens?t=raspon" class="on" aria-current="page">U rasponu', sw)
        self.assertLess(sw.index("Top 20"), sw.index("U rasponu"))
        self.assertIn("U rasponu su 3 tokena s popisa Top 20: ", html)
        self.assertIsNone(tokens.redirect_for("/tokens", {"t": "raspon"}))
        self.assertEqual(tokens.redirect_for("/tokens", {"t": "nesto"}), "/tokens")

    def test_english_from_the_dictionary_alone(self):
        na_popis(self, (A, B, F))
        html = tokens.page({"t": "raspon"}, now=time.time())[1]
        sec = html[html.index('<div class="ms-page ms-wide" id="mc-root">'):html.index("</div>", html.index('class="mc-list"'))]
        missing, out = walk_en(sec)
        self.assertEqual(missing, [])
        for s in ("3 tokens of the Top 20 are in a range: their prices have been moving between the same low and high for a while. The ones nearest the low come first.",
                  "Width of the range"):
            self.assertIn(s, out, s)
        for n in (1, 3, 9, 21):
            for h in (tokens.raspon_head(n), tokens.raspon_uvod(n)):
                m, _ = walk_en(f"<p>{h}</p>")
                self.assertEqual(m, [], n)
        for txt in ("Trenutno nijedan praćeni token nije u rasponu.",
                    "Podaci o rasponu nisu svježi, pa popis sada ne prikazujemo."):
            self.assertEqual(walk_en(f"<p>{txt}</p>")[0], [], txt)

    def test_dictionary_stays_one_line(self):
        path = os.path.join(os.path.dirname(i18n.__file__), "i18n_en.json")
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(raw, json.dumps(json.loads(raw), ensure_ascii=False) + "\n")


# ---------- the calls page count and the public API -------------------------------------------------------------------

class CountAndApi(Base):
    def test_calls_page_count_is_the_list_length(self):
        self.assertEqual(marketcalls._ranges(), {"active": len(podaci.u_rasponu())})
        self.assertEqual(marketcalls._ranges()["active"], 1)            # MIDA (PENG top 100 is not a collector token)
        rows = default_rows()
        for r in rows:
            r["izracun_ts"] = NOW - 7 * H
        self.rebuild(rows, A_EPS + P_EPS, pk_ts=NOW - 7 * H)
        self.assertIsNone(marketcalls._ranges())                        # stale data: the card goes
        os.remove(self.rdb)
        self.assertIsNone(marketcalls._ranges())

    def api(self, mint):
        m = {"price": 0.0114, "mcap": 12.1e6, "fdv": 12.1e6, "liq": 600e3, "vol_h24": 2e6, "ch_h1": 1.4, "ch_h24": 4.5}
        with mock.patch("ui.mcpapi._hygiene", side_effect=lambda rows, *a, **k: (rows, [])):
            code, out = javniapi.token_result(mint, fresh=False, now=time.time(), market=m)
        self.assertEqual(code, 200)
        return out

    def test_api_range_fields(self):
        r = self.api(A)["range"]
        self.assertEqual(r["status"], "in_range")
        self.assertEqual((r["low_usd"], r["high_usd"], r["width_pct"], r["full_moves"], r["position_pct"]),
                         (0.01, 0.014, 40.0, 2, 35.0))
        self.assertEqual(r["since_ts"], NOW - 6 * D)
        self.assertGreater(r["duration_days"], 5)
        self.assertEqual(r["earlier"], {"ended": 3, "broke_down": 1, "broke_up": 1, "faded": 1})
        self.assertEqual(set(r), {"status", "low_usd", "high_usd", "width_pct", "since_ts", "duration_days",
                                  "full_moves", "position_pct", "earlier"})
        raw = json.dumps(r)
        for w in PARAM_WORDS + ("polozaj", "sirina", "dno", "vrh", "hodova", "recenice", "pokriveno", "izracun"):
            self.assertNotIn(w, raw, w)

    def test_api_other_statuses(self):
        self.rebuild([stanje(A, "MIDA", "nema", zavrseno=2, dolje=1, gore=1), stanje(P, "PENG", "malo")])
        self.assertEqual(self.api(A)["range"], {"status": "not_in_range",
                                                "earlier": {"ended": 2, "broke_down": 1, "broke_up": 1, "faded": 0}})
        self.assertNotIn("range", self.api(P))                       # not measurable yet: no range, as on the page
        self.assertNotIn("range", self.api("Nijedan" + "x" * 37))
        rows = default_rows()
        rows[0]["izracun_ts"] = NOW - 7 * H
        self.rebuild(rows, A_EPS + P_EPS)
        self.assertEqual(self.api(A)["range"], {"status": "stale"})


if __name__ == "__main__":
    unittest.main()
