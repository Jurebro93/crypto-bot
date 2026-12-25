"""TOKENSTRANICA (9.12., second redesign wave of the 7.12. audit, proposal 6): the token page in two screens with one
real chart.

    * first screen (public /coin/<slug> for a tracked midcap and for a top 100 coin, EN and HR): name, price, 24 h
      change, the three record numbers once each, a verdict with at most three reasons, and one graf chart (axes,
      ranges, volume, the range band from raspon/'s pojas, first calls and tracked wallets' buys as markers)
    * second screen: the tiles Range and Safety ("k of n checks pass" and the ones that fail), plus Wallets when the
      wallet block has something to say
    * everything else in the same HTML behind ONE "More" <details>; no static chart without axes anywhere
    * the SEO head (title, description, canonical, hreflang, robots) and the FAQ JSON-LD are what they were
    * wallet markers are counts per day, a day late on a public page, never an address; call markers are the first
      clean call of each account; no threshold, weight or formula in any word the page prints
    * a missing source (no raspon.db, no hype.db, no history) leaves the page without that part, never broken

Offline: the fixture databases of tests/test_tokenstranice_offline.py and tests/test_raspon_stranice_offline.py."""
import html as H
import json
import os
import re
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_raspon_stranice_offline as RB  # noqa: E402
from tokenstranice import podaci  # noqa: E402
from ui import bogatije, coins, graf, public, tokenstranica as T  # noqa: E402

D, NOW, A, P = RB.D, RB.NOW, RB.A, RB.P
LABELS = {"en": ("<span>Price</span>", "<span>Market cap</span>", "<span>24h change</span>"),
          "hr": ("<span>Cijena</span>", "<span>Tržišna vrijednost</span>", "<span>Promjena 24 h</span>")}
# the head of the fixture pages as the base commit (a6092f1) printed it, word for word
HEAD = {
    "/coin/mida": ['<title>MIDA price, chart, holders and who called it | MemeSonar</title>',
                   '<meta name=description content="Mida Coin (MIDA) on Solana: market cap $12.0M, typical daily range '
                   '24.4 %, 2 measured influencer calls, holder classes and listing status. Updated hourly.">',
                   '<link rel=canonical href="https://example.com/coin/mida">',
                   '<link rel=alternate hreflang=en href="https://example.com/coin/mida">',
                   '<link rel=alternate hreflang=hr href="https://example.com/hr/coin/mida">',
                   '<link rel=alternate hreflang=x-default href="https://example.com/coin/mida">'],
    "/hr/coin/mida": ['<title>MIDA cijena, graf, holderi i tko ga je zvao | MemeSonar</title>',
                      '<meta name=description content="Mida Coin (MIDA) na Solani: tržišna vrijednost $12,0M, tipičan '
                      'dnevni raspon 24,4 %, 2 izmjerenih poziva influencera, klase holdera i burze.">',
                      '<link rel=canonical href="https://example.com/hr/coin/mida">',
                      '<link rel=alternate hreflang=en href="https://example.com/coin/mida">',
                      '<link rel=alternate hreflang=hr href="https://example.com/hr/coin/mida">',
                      '<link rel=alternate hreflang=x-default href="https://example.com/coin/mida">'],
    "/coin/peng": ['<meta name=robots content="noindex,follow">',
                   '<title>PENG price, market cap &amp; holders: is Pudgy Peng safe?</title>',
                   '<meta name=description content="Pudgy Peng (PENG) is the #1 Solana meme coin with a $500.0M market cap '
                   'and 50,000 holders. Price chart, safety check, liquidity and the influencers who called…">',
                   '<link rel=canonical href="https://example.com/coin/peng">',
                   '<link rel=alternate hreflang=en href="https://example.com/coin/peng">',
                   '<link rel=alternate hreflang=hr href="https://example.com/hr/coin/peng">',
                   '<link rel=alternate hreflang=x-default href="https://example.com/coin/peng">'],
    "/hr/coin/peng": ['<meta name=robots content="noindex,follow">',
                      '<title>PENG cijena, market cap i holderi: je li Pudgy Peng siguran?</title>',
                      '<meta name=description content="Pudgy Peng (PENG) je #1 Solana meme coin s tržišnom vrijednošću '
                      '$500,0M i 50.000 holdera. Graf cijene, sigurnosna provjera, likvidnost i influenceri koji su ga…">',
                      '<link rel=canonical href="https://example.com/hr/coin/peng">',
                      '<link rel=alternate hreflang=en href="https://example.com/coin/peng">',
                      '<link rel=alternate hreflang=hr href="https://example.com/hr/coin/peng">',
                      '<link rel=alternate hreflang=x-default href="https://example.com/coin/peng">'],
}
HEAD_RX = (r'<title>.*?</title>|<meta name=description[^>]*>|<link rel=canonical[^>]*>|<link rel=alternate[^>]*>'
           r'|<meta name=robots[^>]*>')
ADDR = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def more_span(html):
    """(start, end) of the one <details class=tkv-more> (nested <details> counted), None without one."""
    i = html.find("<details class=tkv-more")
    if i < 0:
        return None
    depth = 0
    for m in re.finditer(r"<details\b|</details>", html[i:]):
        depth += 1 if m.group(0).startswith("<details") else -1
        if depth == 0:
            return i, i + m.end()
    return None


def outside(html):
    """The page's <main> without the "More" block."""
    sp = more_span(html)
    h = html[:sp[0]] + html[sp[1]:] if sp else html
    return h[h.find("<main"):]


def text(html):
    html = re.sub(r"<style.*?</style>|<script.*?</script>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", html)))


def first_screen(html):
    return html[html.find("<main"):html.index("<div class=tkv-t>")]


class Pages(RB.Base):
    def setUp(self):
        super().setUp()
        con = sqlite3.connect(coins.DB)      # the top 100 coin's own daily list prices: a chart for it too
        for k in range(1, 41):
            con.execute("INSERT OR REPLACE INTO coin_hist VALUES (?,?,?,?,?,?)",
                        (P, NOW // D * D - k * D + 60, 0.03 + 0.0004 * (k % 9), 500e6, 50_000 - 10 * k, 3e6))
        con.commit()
        con.close()
        self.refresh()

    def all_pages(self):
        return {path: self.html(path)[1] for path in HEAD}

    def test_first_screen_price_change_verdict_reasons_and_one_chart(self):
        for path, html in self.all_pages().items():
            lang = "hr" if path.startswith("/hr/") else "en"
            first = first_screen(html)
            for label in LABELS[lang]:
                self.assertEqual(first.count(label), 1, (path, label))
            self.assertIn("<h1", first, path)
            v = re.search(r"<section class=tkv-v id=presuda><p class=tkv-vt>(.+?)</p>(.*?)</section>", first, re.S)
            self.assertTrue(v, path)
            reasons = re.findall(r"<li>(.*?)</li>", v.group(2))
            self.assertTrue(1 <= len(reasons) <= 3, (path, reasons))
            self.assertEqual(first.count('<figure class="gf"'), 1, path)
            # the order: price cards, verdict, chart; then the tiles, then "More"
            self.assertLess(html.index("<div class=cards>"), html.index("id=presuda"), path)
            self.assertLess(html.index("id=presuda"), html.index('<figure class="gf"'), path)
            self.assertLess(html.index('<figure class="gf"'), html.index("<div class=tkv-t>"), path)
            self.assertLess(html.index("<div class=tkv-t>"), html.index("<details class=tkv-more"), path)
        mida = self.html("/coin/mida")[1]
        verdict = re.search(r"<section class=tkv-v id=presuda>.*?</section>", mida, re.S).group(0)
        self.assertIn("In a range · at 35% of its height", verdict)        # raspon/'s title is the verdict

    def test_record_numbers_once_outside_more(self):
        want = {"/coin/mida": ("$12.0M", "$600.0k", "$2.0M"), "/hr/coin/mida": ("$12,0M", "$600,0k", "$2,0M"),
                "/coin/peng": ("$500.0M", "$3.0M", "$2.0M"), "/hr/coin/peng": ("$500,0M", "$3,0M", "$2,0M")}
        for path, html in self.all_pages().items():
            t = text(outside(html))
            for v in want[path]:
                self.assertEqual(t.count(v), 1, (path, v))
            self.assertEqual(html.count("<div class=cards>"), 2 if "peng" in path else 1, path)   # top 100: holders in More
        lead = re.search(r"<p class=lead>(.*?)</p>", self.html("/coin/mida")[1]).group(1)
        self.assertNotRegex(lead, r"\$\d")                                     # the lead sentence repeats no number

    def test_no_static_chart_without_axes(self):
        for path, html in self.all_pages().items():
            for s in ("viewBox='0 0 640 220'", "class=charts", "'rq rq-ch'", "rqd-", "data-m=mc", ">Liquidity</b>",
                      ">Likvidnost</b>", ">Holders</b>", ">Holderi</b>"):
                self.assertNotIn(s, html, (path, s))
            self.assertEqual(html.count('<figure class="gf"'), 1, path)
            fig = re.search(r'<figure class="gf".*?</figure>', html, re.S).group(0)
            self.assertIn('class="gf-y"', fig, path)                           # a value axis
            self.assertIn('class="gf-x"', fig, path)                           # a time axis
        self.assertNotIn("charts_html", dir(T))

    def test_one_more_holds_the_rest(self):
        for path, html in self.all_pages().items():
            self.assertEqual(html.count("<details class=tkv-more"), 1, path)
            sp = more_span(html)
            inner, out = html[sp[0]:sp[1]], outside(html)
            hr = path.startswith("/hr/")
            for s in (("Provjera ruga na prvi pogled", "Je li ") if hr else ("Rug check at a glance", "Is ")):
                self.assertIn(s, inner, (path, s))
                self.assertNotIn(s, out, (path, s))
            self.assertIn("<div id=rug>", inner, path)                         # the Safety tile's link lands here
            self.assertIn("href=#rug", out, path)
            self.assertIn(">Više<" if hr else ">More<", inner, path)
            # the h2 outside "More": the tiles and the navigation only
            heads = re.findall(r"<h2[^>]*>(.*?)</h2>", out)
            allowed = ({"Raspon", "Sigurnost", "Novčanici koje pratimo", "Slični tokeni", "Provjeri još"} if hr else
                       {"Range", "Safety", "Wallets we track", "Similar tokens", "Check more"})
            self.assertLessEqual(set(heads), allowed, (path, heads))
        mida = self.html("/coin/mida")[1]
        inner = mida[slice(*more_span(mida))]
        for s in ("Statistics", "What the numbers say", "Who called it", "Holders", "Insiders and smart money",
                  "Questions about MIDA", "Feedback"):
            self.assertIn(f">{s}</h2>", inner, s)
            self.assertNotIn(f">{s}</h2>", outside(mida), s)
        self.assertIn("TK_JS", dir(T))
        self.assertIn("d.open=true", mida)                                     # a link to #rug, #bondanje ... opens it

    def test_on_a_phone_the_lead_cards_sit_three_to_a_row(self):
        # at 390 px the five cards two to a row took about 320 px of the first screen; three to a row and a tighter
        # verdict bring the chart up. The rule reaches the lead cards only (a sibling after the title section), not
        # the holders cards inside "More".
        for path, html in self.all_pages().items():
            self.assertIn("@media(max-width:520px){.ph1~.cards{grid-template-columns:repeat(3,minmax(0,1fr))", html, path)
            main = html[html.find("<main"):]
            self.assertEqual(main.count("<section class=ph1>"), 1, path)
            self.assertNotIn("<section class=ph1>", main[main.index("<details class=tkv-more"):], path)
            self.assertEqual(outside(html).count("<div class=cards>"), 1, path)

    def test_seo_head_unchanged(self):
        """An invariant (it held before the change too): the layout moves nothing in the head."""
        for path, html in self.all_pages().items():
            head = html.split("</head>")[0]
            self.assertEqual(re.findall(HEAD_RX, head), HEAD[path], path)

    def test_faq_json_ld_kept_and_its_answers_are_inside_more(self):
        for path, html in self.all_pages().items():
            ld = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
            faq = [x for x in ld if x.get("@type") == "FAQPage"]
            self.assertEqual(len(faq), 1, path)
            self.assertGreaterEqual(len(faq[0]["mainEntity"]), 2, path)
            sp = more_span(html)
            for q in faq[0]["mainEntity"]:                                     # every answered question is on the page
                self.assertIn(H.escape(q["name"], quote=False).split("?")[0], html[sp[0]:sp[1]], (path, q["name"]))

    def test_tiles_range_and_safety(self):
        for path in ("/coin/mida", "/hr/coin/mida"):
            html = self.html(path)[1]
            tiles = html[html.index("<div class=tkv-t>"):html.index("<details class=tkv-more")]
            self.assertIn("id=raspon", tiles)
            self.assertIn("id=sigurnost", tiles)
            self.assertRegex(text(tiles), r"\d+ (of|od) \d+ (checks pass|provjera prolazi)")
        peng = self.html("/coin/peng")[1]
        tile = re.search(r"<section class=tkv-p id=sigurnost>.*?</section>", peng, re.S).group(0)
        self.assertIn("4 of 5 checks pass", text(tile))
        self.assertIn("Needs a look: liquidity vs market cap.", text(tile))      # the one that does not pass, by name

    def test_chart_has_the_range_band_and_first_call_markers(self):
        html = self.html("/coin/mida")[1]
        fig = re.search(r'<figure class="gf".*?</figure>', html, re.S).group(0)
        self.assertIn('class="gf-bf"', fig)                                    # the band from raspon/'s pojas
        self.assertIn("gf-g-call", fig)                                        # the first calls
        self.assertIn("@goodcaller", fig)
        for bad in ("freshcaller", "latecaller", "biasedcaller", "botty", "badflag", "w:"):
            self.assertNotIn(bad, fig, bad)                                    # too new for the public page or not clean
        self.assertIsNone(ADDR.search(text(fig)))

    def test_without_raspon_db_the_page_still_has_a_verdict_and_a_chart(self):
        os.remove(self.rdb)
        public._cache.clear()
        for path in ("/coin/mida", "/hr/coin/mida"):
            code, html = self.html(path)
            self.assertEqual(code, 200)
            self.assertNotIn("id=raspon", html)
            self.assertIn("id=presuda", html)
            self.assertIn('<figure class="gf"', html)
            self.assertNotIn('class="gf-bf"', html)
            self.assertIn("<details class=tkv-more", html)
        v = re.search(r"<p class=tkv-vt>(.*?)</p>", self.html("/coin/mida")[1]).group(1)
        self.assertTrue(v.startswith("Over the last 30 days the price"), v)

    def test_the_verdict_and_the_chart_under_it_give_one_number(self):
        # 9.12. review: the verdict said "17 % higher than 30 days ago" over a chart whose 30 d tab said +14% (and
        # PENG HR "-4 %" over "-2,6%"): one change, measured once, as the chart's own range tab measures it
        # 25.12.: from the close 30 days back, the statistics' rule (the page said 14 % above and 17 % in its table)
        want = {"/coin/mida": ("rose 17%", "+17%"), "/hr/coin/mida": ("porasla 17 %", "+17%"),
                "/coin/peng": ("fell 3.8%", "-3.8%"), "/hr/coin/peng": ("pala 3,8 %", "\u22123,8%")}
        for path, html in self.all_pages().items():
            said, cap = want[path]
            v = text(re.search(r"<section class=tkv-v id=presuda>.*?</section>", html, re.S).group(0))
            self.assertIn(said, v, path)
            tab = re.search(r'<div class="gf-v" data-k="30d">.*?<span class="gf-(?:pos|neg)?">\(([^)]*)\)</span>', html,
                            re.S)
            self.assertEqual(tab.group(1), cap, path)

    def test_a_flagged_rug_ends_with_one_period(self):
        # the Croatian date ("4. 12. 2026.") ends with its own period: the sentence printed ".." in the verdict, the
        # Safety tile and the rug card
        ts = NOW - 5 * D
        checks = [("Mint authority", "revoked", "ok")]
        for lang in ("en", "hr"):
            for s in (T.presuda(lang, None, None, None, (), ts)[0], text(T.sigurnost_html(checks, lang, ts)),
                      text(bogatije.rug_card(checks, lang, flag_ts=ts))):
                self.assertIn(bogatije._date(ts, lang), s, lang)
                self.assertNotIn("..", s, (lang, s))
                self.assertNotIn(". .", s, (lang, s))

    def test_on_a_wide_screen_the_five_lead_cards_fill_one_row(self):
        for path, html in self.all_pages().items():
            self.assertIn("@media(min-width:901px){.ph1~.cards{grid-template-columns:repeat(5,minmax(0,1fr))}}", html, path)
            lead = re.search(r"<section class=ph1>.*?</section><div class=cards>((?:<div class=card>.*?</div>)+)</div>",
                             html, re.S)
            self.assertEqual(lead.group(1).count("<div class=card>"), 5, path)


class App(RB.Base):
    """The app's /token/<mint> (ui/pages.token): the same two screens; the owner's blocks and the real-money button as
    they were; no new text that would need a translation call."""

    KUPI = '<button type="button" class="tkp-btn p adm-only" data-buy>Kupi</button>'

    def render(self):
        from unittest import mock
        self.refresh()
        pts = [(NOW - 86400 + i * 1200, 11e6 + i * 2e4) for i in range(73)]
        with mock.patch("ui.tokenchart.series", return_value=pts):
            return self.app(A)

    def test_two_screens_and_the_owner_blocks_below(self):
        html = self.render()
        order = ['class="tkp-dh"', '<div class="tc" id="tc">', "ms-panel ms-verdict", self.KUPI, 'class="tkp-mk"',
                 "<div class=tkv-t>", "id=raspon", ">Novčanici koje pratimo<", 'id="provjera-ruga"',
                 "<details class=tkv-more id=more>", ">Tko ga je zvao<", ">Kako je dobio ocjenu<",
                 "id=stranica-tokena", 'id="qb-sheet"']
        pos = [html.index(x) for x in order]
        self.assertEqual(pos, sorted(pos), [o for o, p in sorted(zip(order, pos), key=lambda x: x[1])])
        self.assertEqual(html.count("<details class=tkv-more"), 1)
        self.assertEqual(html.count(self.KUPI), 1)                              # the real-money button, as it was
        more = html[slice(*more_span(html))]
        self.assertNotIn("id=stranica-tokena", more)                           # the owner's block is not folded away
        self.assertNotIn('id="qb-sheet"', more)
        self.assertIn("d.open=true", html)                                     # #slojevi, #puls open "More"
        self.assertNotIn("viewBox='0 0 640 220'", html)                       # no static chart in the fresh block
        self.assertNotIn("class=charts", html)

    def test_buy_sheet_and_button_unchanged(self):
        from ui import quickbuy
        html = self.render()
        self.assertIn(quickbuy.buy_sheet(A, "MIDA", None), html)
        self.assertIn('<div class="tkp-btns">' + self.KUPI, html)

    def test_more_opens_with_sve(self):
        from unittest import mock
        from ui import pages
        self.refresh()
        orig = pages.token
        with mock.patch.object(pages, "token", side_effect=lambda mint, qs: orig(mint, {"sve": "1"})):
            html = self.app(A)                                                 # "Otvori sve" (?sve=1)
        self.assertIn("<details class=tkv-more id=more open>", html)
        self.assertIn("<details class=tkv-more id=more>", self.app(A))         # closed otherwise

    def test_new_app_text_needs_no_translation_call(self):
        html = self.render()
        chart = html[html.index('<div class="tc" id="tc">'):html.index('<div class="ms-panel ms-verdict')]
        summary = re.search(r"<details class=tkv-more id=more><summary>.*?</summary>", html, re.S).group(0)
        for part in (chart, summary):
            missing, out = RB.walk_en(part)
            self.assertEqual(missing, [], missing[:5])
        self.assertIn('<div class="tc-hr" lang=hr translate=no>', chart)
        self.assertIn('<div class="tc-en" lang=en translate=no>', chart)
        self.assertIn("Market cap", chart)
        self.assertIn("Tržišna vrijednost", chart)
        self.assertIn(">More<", summary)
        self.assertIn(">Više<", summary)
        from ui import tokenchart
        for css in (tokenchart.CSS, T.TK_APP_CSS):
            self.assertIn("html[lang=en]", css)


class Units(unittest.TestCase):
    def test_promjena(self):
        now = 1_800_000_000 // D * D
        px = [(now - k * D, 1 + k / 100) for k in range(40)][::-1]
        # 25.12. (design check, item 8): from the close `days` days before the last one (it started a day later, so the
        # verdict and the statistics' row of one page gave two numbers); the chart's range tab starts there too
        self.assertAlmostEqual(T.promjena(px, 30), (1 / 1.30 - 1) * 100)
        self.assertAlmostEqual(T.promjena(px, 7), (1 / 1.07 - 1) * 100)
        self.assertAlmostEqual(T.promjena(px[::-1], 30), T.promjena(px, 30))  # the order of the rows does not matter
        self.assertIsNone(T.promjena(px[-5:], 30))                             # no close 30 days back
        self.assertIsNone(T.promjena(px, 7, now=now + 3 * D))                  # the series stopped: says nothing new
        self.assertIsNone(T.promjena([], 7))
        self.assertIsNone(T.promjena(px[:1], 7))

    def test_verdict_order_and_at_most_three_reasons(self):
        rsp = {"title": "In a range · at 35% of its height", "sent": ["One.", "Two."]}
        chg = {"30d": 17.0, "7d": -2.0}
        cs = {"n": 12, "up1h": 0.58}
        m = {"dd_ath": -0.7, "days_history": 120}
        checks = [("Mint authority", "revoked", "ok"), ("Freeze authority", "set", "bad")]
        v, r = T.presuda("en", rsp, chg, cs, checks, None, m)
        self.assertEqual(v, rsp["title"])
        self.assertEqual(r, ["Our safety check fails on: freeze authority.", "One.", "Two."])
        v, r = T.presuda("en", None, chg, cs, (), None, m)
        self.assertEqual(v, "Over the last 30 days the price rose 17%.")
        self.assertEqual(r, ["After 12 measured influencer calls the price was higher one hour later 58% of the time.",
                             "The last close is 70% under the highest close of the 120 days we have."])
        v, r = T.presuda("hr", None, chg, cs, (), None, m)
        self.assertEqual(v, "U zadnjih 30 dana cijena je porasla 17\u00a0%.")
        self.assertIn("u 58\u00a0% slučajeva", r[0])
        self.assertIn("70\u00a0% ispod", r[1])
        # under 10 % the number keeps one decimal, as the chart's caption gives it
        self.assertEqual(T.presuda("en", None, {"30d": -2.64})[0], "Over the last 30 days the price fell 2.6%.")
        self.assertEqual(T.presuda("hr", None, {"30d": -2.64})[0], "U zadnjih 30 dana cijena je pala 2,6\u00a0%.")
        self.assertEqual(T.presuda("en", None, {"30d": None, "7d": 12.4})[0], "Over the last 7 days the price rose 12%.")
        v, r = T.presuda("en", None, {"30d": 0.4}, {"n": 3, "up1h": 1.0}, (), None, None)
        self.assertEqual((v, r), ("Over the last 30 days the price stayed about where it was.", []))   # 3 calls: none
        v, r = T.presuda("hr", rsp, None, None, (), 1_800_000_000, None)
        self.assertEqual(v, bogatije.T["hr"]["rug_flag"].format(d=bogatije._date(1_800_000_000, "hr")))
        self.assertNotIn("One.", r)                                            # a flagged rug is not "in a range"
        self.assertEqual(T.presuda("en"), ("Too little price history for a verdict yet.", []))

    def test_no_threshold_or_formula_in_any_word(self):
        for lang in ("en", "hr"):
            words = " ".join(str(v) for v in T.TK[lang].values())
            for s in ("CALLS_MIN", "DD_REASON", "FLAT_PCT", "threshold", "prag", "weight", "težin", "formula",
                      "score", "ocjen"):
                self.assertNotIn(s, words, (lang, s))
        self.assertEqual(set(T.TK["en"]), set(T.TK["hr"]))                     # EN and HR change together
        self.assertEqual(set(T.TK["en"]["parts"]), set(T.TK["hr"]["parts"]))

    def test_sigurnost_tile(self):
        checks = [("Mint authority", "revoked", "ok"), ("Freeze authority", "set", "bad"), ("Top 10", "61 %", "warn")]
        h = T.sigurnost_html(checks, "en")
        self.assertIn("1 of 3 checks pass", h)
        self.assertIn("Fails on: freeze authority.", h)
        self.assertIn("Needs a look: top 10.", h)
        self.assertIn("href=#rug", h)
        self.assertIn("1 od 3 provjera prolazi", T.sigurnost_html(checks, "hr"))
        self.assertEqual(T.sigurnost_html([], "en"), "")
        self.assertIn("Every check passes.", T.sigurnost_html(checks[:1], "en"))

    def test_vise_and_tiles(self):
        self.assertEqual(T.vise_html("en", ""), "")
        h = T.vise_html("hr", "<p>x</p>", ("sum", "faq", "nope"))
        self.assertTrue(h.startswith("<details class=tkv-more id=more><summary>Više<span>sažetak · pitanja</span>"))
        self.assertNotIn(" open", h)                                           # closed by default
        self.assertEqual(T.plocice_html("", None), "")
        self.assertEqual(T.plocice_html("<section>a</section>"), "<div class=tkv-t><section>a</section></div>")

    def test_call_markers(self):
        calls = [{"ts": 100, "who": "Alpha", "kind": "x", "clean": 1}, {"ts": 200, "who": "alpha", "kind": "x"},
                 {"ts": 150, "who": "chan", "kind": "tg"}, {"ts": 300, "who": "dirty", "kind": "x", "clean": 0},
                 {"ts": 900, "who": "fresh", "kind": "x"}, {"ts": 120, "who": "", "kind": "x"}]
        self.assertEqual(T.oznake_poziva(calls, now=1000, delay_s=500),
                         [(100, "call", 1, "@Alpha"), (150, "call", 1, "Telegram: chan")])
        self.assertEqual(len(T.oznake_poziva(calls)), 3)                       # the app: no delay
        self.assertEqual(T.oznake_poziva(None), [])


class WalletMarkers(unittest.TestCase):
    """Counts of tracked wallets that bought, per day, from the trade tables wallets/potoken reads: never an address,
    never a trade younger than the public delay, nothing without the database."""

    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp()
        self.db = os.path.join(self.d, "hype.db")
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL, "
                    "PRIMARY KEY (sig, mint))")
        day = NOW // D * D
        w1, w2, w3 = "W1" + "a" * 40, "W2" + "b" * 40, "W3" + "c" * 40
        rows = [("s1", w1, A, "buy", day - 3 * D + 10), ("s2", w2, A, "buy", day - 3 * D + 20),
                ("s3", w1, A, "buy", day - 3 * D + 30),                       # the same wallet again: still one
                ("s4", w3, A, "sell", day - 2 * D + 5),                       # a sale is not a buy marker
                ("s5", w3, A, "buy", day - 2 * D + 5), ("s6", w1, "Other" + "x" * 39, "buy", day - 2 * D),
                ("s7", w2, A, "buy", NOW - 600)]                              # younger than a day: not public yet
        con.executemany("INSERT INTO chain_trades VALUES (?,?,?,?,?,1.0)", rows)
        con.commit()
        con.close()
        self.day = day

    def tearDown(self):
        import shutil
        shutil.rmtree(self.d, ignore_errors=True)

    def test_counts_per_day_delayed_no_address(self):
        got = T.oznake_kupnji(A, now=NOW, delay_s=podaci.PUBLIC_DELAY_S, paths={"hype": self.db})
        self.assertEqual(got, [(self.day - 3 * D, "buy", 2, ""), (self.day - 2 * D, "buy", 1, "")])
        self.assertNotIn("W1", repr(got))
        app = T.oznake_kupnji(A, now=NOW, paths={"hype": self.db}, dana=7, korak=3600)
        self.assertEqual(sum(n for _t, _k, n, _l in app), 4)                   # by the hour, no delay
        self.assertEqual(T.oznake_kupnji(A, now=NOW, paths={"hype": os.path.join(self.d, "none.db")}), [])
        with open(os.path.join(self.d, "bad.db"), "wb") as f:
            f.write(b"not a database")
        self.assertEqual(T.oznake_kupnji(A, now=NOW, paths={"hype": os.path.join(self.d, "bad.db")}), [])

    def test_chart_draws_counts_without_an_address(self):
        px = [(self.day - k * D, 1 + k / 100) for k in range(30)][::-1]
        marks = T.oznake_kupnji(A, now=NOW, delay_s=podaci.PUBLIC_DELAY_S, paths={"hype": self.db})
        h = bogatije.chart("t", "MIDA", {"px": px, "marks": marks}, "en")
        self.assertIn("gf-g-buy", h)
        self.assertIsNone(ADDR.search(h))
        self.assertNotIn("W1a", h)


if __name__ == "__main__":
    unittest.main()
