"""Wave 2, package spoji-trziste (14.12.2026.): the market pages become two per side.

THE GOLDEN TEST (this file's first commit, made on untouched origin/main b5c0169). With the switch TRZISTE_SPOJI unset
every public market page, the public macro page and the app's /market must stay byte for byte what they were. The
digests below were recorded BEFORE any code of the package changed and every later step runs under them.

What is hashed:
  - for each of the 12 public market pages (6 x EN/HR, ui/marketpub.PAGES): everything the page function hands to the
    shared public frame (ui/public._shell): language, title, description, both paths, the whole body with its CSS and
    script, the JSON-LD and the frame's options. The frame itself (menu, footer, CSS of other modules) is replaced
    by a stub that writes those arguments down: ui/public.py is not edited by this package, and a menu row another
    package adds must not turn this test red;
  - ui/makrosit.body_html, EN and HR, with the Hyperliquid whale card in it;
  - the body of the app's /market (ui/market.page), which this package does not touch.

Why a frozen clock: the fixture of tests/test_marketpub_offline.py is built from the wall clock (NOW = time.time() at
import), the Dataset JSON-LD prints the build time and ui/makrosit names a month against the current year, so a
digest recorded today would fail tomorrow. Here the fixture is built from ONE fixed timestamp and time.time() answers
that timestamp for the whole test.

When a digest must change on purpose (a later, wanted change of one of these pages): run this module alone, read
the new value in the failure message, replace the constant and say in the commit which page changed and why.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import dodaci  # noqa: E402
from makrosit import tumac  # noqa: E402
from market import store  # noqa: E402
from tests import prekidaci  # noqa: E402
from tests import test_makrosit_offline as TM  # noqa: E402
from tests import test_makrosit_trziste_offline as TT  # noqa: E402
from tests import test_marketpub_offline as TP  # noqa: E402
from ui import makrosit as U  # noqa: E402
from ui import market as APPMARKET  # noqa: E402
from ui import marketcalls, marketnotes, public  # noqa: E402
from ui import likvidacije, makro_signali  # noqa: E402
from ui import marketpub as M  # noqa: E402

D = 86400
FROZEN = TM.NOW + 120          # 2026-12-04 07:55:15 UTC: the makro fixtures' own "now", so both fixtures share one day
BASE_URL = "https://memesonar.app"
ENV_OFF = ("TRZISTE_SPOJI", "SOCIAL_WINDOW", "MAKRO_INDEX")

# recorded on origin/main b5c0169 (14.12.2026.), before any code of this package changed
GOLD_MARKET = {
    "market:en": "860e16992808a6ac13c71bf11dc587499be718df0316e11bf5621b0f5f5683bb",
    "market:hr": "f868eb54f7185e0e1d95b9e1d20c5b75e00e4d05e778032165f4e475f127a4df",
    "launchpads:en": "8d69d9e57bfcc582b18c4abeba183aaed4ce09aae0508033d441d5a942ec3016",
    "launchpads:hr": "12d37ead7a9ad7ed5451c386d8e3205bb46fc64decc2c0e8b55749404625cad6",
    "besttime:en": "696bd1ee8efedd87f6efabebfd5e561b57e379e4edea5881791a0ca1c6d8afd7",
    "besttime:hr": "cad49ddae60e2d71cb3cd39b50d5f77f7ecf7ec61727a1c9afe9df0b0c338d29",
    "season:en": "8e5a4255fc57f1f0ae43f37819e7bbca36611fa986170f0b2c08d1c750e2ee82",
    "season:hr": "da530626d4cf46422dd2880d22540aea276ffb9c5d66be7d425a25cd8a5809d8",
    "dex:en": "05f1bfd44ddbcfd50b36fa64e622f6cb53469ab0a2ec17ca5bd500110b247309",
    "dex:hr": "34c0cdecfb111f2baa6a681a3b45599ee9e1cd982a8d41da8aac98462b7d96fd",
    "calls:en": "6df1f1515fdee40f868c3eadbc0918ef0bafa8fcde054588d51188705cd27f3c",
    "calls:hr": "62288afc95f32c4648b7f3d37578a2868fce49b583c1b552c5d7df6085ca8285",
}
# 21.12.: recorded again on an export of origin/main 680984e, where the macro page gained the liquidation heat map,
# the money supply tabs, the bounces section and the CoinGecko credit lines (#285, #286 and the credit change). The
# other three groups of digests are the same on b5c0169 and on 680984e.
# 25.12. (pregled dizajna, vlasnik odobrio): recorded again: the "washed" state and the heat map's first sentence have
# new words, and green and orange text the readable shade (tests/test_boje_teksta_offline.py); nothing else moved.
# The same day again (review of that change): one line fewer under "How to use this for meme coins", and the words of the
# state badge and of "Shorts pay" in a readable shade.
# 28.12. (vlasnik: "da, stavi oba grafa u aplikaciju i na javnu stranicu"): recorded again. Compared piece by piece with the page
# before it: gone are the map of estimated liquidations and the card with the sums per exchange; changed are the source line, one
# answer of the questions and one sentence on how the correlations are measured. The new section is left out of the digest.
# The same day, after the review of that change: in the source line and in that answer the accounts are no longer "big", the answer speaks of
# its own section, and "leverage washed out" is said only with a low open interest (here it is only fear). Nothing else moved.
# 29.12. (vlasnik: "ti podaci su nam važni i želimo ih prikazati"): recorded again with the old sources, line by line beside the page before
# it. Changed: whose fee it is and what is usual, "large accounts" and "bets" in place of whales and longs, the days of a fall counted since
# spring 2023, the ratio of accounts and the price on the American exchange without what they "often" mean, four answers of the questions.
GOLD_MAKRO = {
    "en": "3c2f3f64fd267c038e2216e4c30ba7e78a4bcdebd0adee211091fb3934dd33c8",
    "hr": "bb73b7b2ad6b12231a90513e6ca39844f55b934adfa85fa14055a2f5013d2db0",
}
# 26.12. (vlasnik: "Ne treba niko znati izvor"): recorded again, only the supplier's name left the third reason and two column tips
# 30.12.: recorded again, only the remark "(za Google i prijatelje)" left the line of the public links
GOLD_APP_MARKET = "e2fea78389139a63a9c8070e3ef0c106eaa8c63ec5cc2b31a808801de4798771"
# the two iframe widgets (/embed/<name>, /hr/embed/<name>), recorded the same way from the b5c0169 tree
GOLD_EMBED = {
    "meme-season:en": "e35d610e8a4fe1bd5f1878eb4e3af82577c48a384474a5ca10aab360dbd3dda0",
    "meme-season:hr": "6bc96111f53ebabc2840ca07193f8d5f663dc834ad1abca64f4fc702916f470a",
    "launchpads:en": "8ba4dfeff2c68b1e2e8e9899af2d3b686ea12015558798ca7614ed4d1844a6e2",
    "launchpads:hr": "29adbb81234758f14baf82d85f6b8dd99008f9582fa53e88dd3ce22b3d8eba52",
}


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def frame_stub(lang, title, desc, path_en, path_hr, body, **kw):
    """Stands in for ui/public._shell: the arguments a page function passes, written down in a fixed order."""
    return json.dumps([lang, title, desc, path_en, path_hr, body, sorted(kw.items())], ensure_ascii=False)


def keep_caches(cls):
    """Other test modules run in the same process and some leave a market database or a built snapshot behind for the
    next one. A class of this file must not change what they find: the market snapshot (ui/marketpub._cache) and the
    rendered public pages (ui/public._cache) are put back exactly as they were when the class started."""
    snap, pages = dict(M._cache), dict(public._cache)

    def back():
        M._cache.clear()
        M._cache.update(snap)
        public._cache.clear()
        public._cache.update(pages)
    cls.addClassCleanup(back)


class Frozen(unittest.TestCase):
    """The synthetic market.db + kol.db of tests/test_marketpub_offline.py built from FROZEN, the clock stopped at
    FROZEN, the environment pinned and the sources that read other local databases (the Critic's note, the range
    count) switched off, so a page depends on nothing but the fixture."""

    @classmethod
    def setUpClass(cls):
        keep_caches(cls)
        cls.ftmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.ftmp, ignore_errors=True)
        mdb, kdb = os.path.join(cls.ftmp, "market.db"), os.path.join(cls.ftmp, "kol.db")
        cls.enterClassContext(mock.patch.object(time, "time", lambda: float(FROZEN)))
        cls.enterClassContext(mock.patch.dict(os.environ, {"KOL_DB": kdb, "RENDER_EXTERNAL_URL": BASE_URL}))
        for k in ENV_OFF:
            os.environ.pop(k, None)
        cls.enterClassContext(mock.patch.object(marketnotes, "critic", lambda now=None: None))
        cls.enterClassContext(mock.patch.object(marketcalls, "_ranges", lambda now=None: None))
        cls.enterClassContext(mock.patch.object(public, "_shell", frame_stub))
        with mock.patch.object(TP, "NOW", FROZEN), mock.patch.object(TP, "DAY", FROZEN // D * D - D):
            TP._market(mdb)
            TP._kol(kdb)
        cls.enterClassContext(mock.patch.object(store, "DB", mdb))
        cls.mkt = M.snapshot(force=True)
        public._cache.clear()

    def market_pages(self):
        return {f"{key}:{lang}": M.FNS[key](lang) for key in M.PAGES for lang in ("en", "hr")}


class MakroData(TM.Base):
    """The makro fixture of tests/test_makrosit_offline.py (collected at its own fixed NOW) with the whale card and
    the tracker summary of tests/test_makrosit_trziste_offline.py."""

    def makro(self):
        self.collect()
        self.market()
        out = {}
        for lang in ("en", "hr"):
            Mk = tumac.snapshot(TM.NOW + 120, self.db, self.mdb)
            cs = tumac.cards(Mk, lang)
            sm = tumac.summary(Mk, lang, cs)
            out[lang] = (Mk, dict(cs, kitovi=dodaci.card_kitovi({"kitovi": TT.KIT}, lang)), sm)
        return out


class Golden(Frozen, MakroData):
    maxDiff = None

    def test_fixture_is_the_frozen_one(self):
        self.assertEqual(time.time(), FROZEN)
        self.assertEqual(self.mkt["day"], FROZEN // D * D - D)
        self.assertEqual(self.mkt["built"], FROZEN)
        self.assertIsNone(self.mkt.get("critic"))
        self.assertTrue(self.mkt["calls"])
        self.assertIsNone(self.mkt["calls"]["ranges"])

    def test_public_market_pages_are_byte_identical(self):
        pages = self.market_pages()
        self.assertEqual(len(pages), 12)
        for k, html in pages.items():
            self.assertIn("<div class=mk>", html, k)            # a real page, not the "no data yet" frame
        got = {k: sha(v) for k, v in pages.items()}
        self.assertEqual(got, GOLD_MARKET, "\nnew digests:\n" + json.dumps(got, indent=4))
        self.assertEqual(self.market_pages(), pages)             # the same call twice: nothing moves between builds

    def test_embeds_are_byte_identical(self):
        got = {f"{name}:{lang}": sha(M.embed(name, lang)) for name in M.EMBEDS for lang in ("en", "hr")}
        self.assertEqual(got, GOLD_EMBED, "\nnew digests:\n" + json.dumps(got, indent=4))

    def test_macro_body_is_byte_identical(self):
        with prekidaci.sve():                  # 28.12.: whatever makrosit/izvori.json says today
            self._macro_body()

    def _macro_body(self):
        d = self.makro()
        got = {}
        for lang in ("en", "hr"):
            Mk, cs, sm = d[lang]
            html = U.body_html(lang, Mk, cs, sm, self.mkt, TT.LT2)
            # 25.12.: the page gained the card with the signs and "Who pushes the price" (ui/makro_signali.py, its own
            # tests). Exactly these two pieces are new: without them the page is byte for byte what it was
            # 28.12.: and the two charts of liquidations (ui/likvidacije.py), in place of the estimated map
            for new in (makro_signali.card_html(lang, Mk, sm), makro_signali.flow_html(lang, Mk), likvidacije.html(lang, likvidacije.podaci_za(Mk))):
                self.assertGreater(len(new), 3000)
                self.assertEqual(html.count(new), 1)
                html = html.replace(new, "")
            self.assertIn("class=ms-sum", html)
            self.assertIn("id=kitovi>", html)
            # 21.12. (merge of main 680984e): main's chart gained the two money supply tabs (TT.MONEY)
            self.assertEqual(html.count('class="gf-r"'), 4 + TT.MONEY)      # every tab of the one chart
            got[lang] = sha(html)
        self.assertEqual(got, GOLD_MAKRO, "\nnew digests:\n" + json.dumps(got, indent=4))

    def test_app_market_body_is_byte_identical(self):
        title, html = APPMARKET.page({}, now=FROZEN)
        self.assertEqual(title, "Launchpadi")
        self.assertIn("Po launchpadu", html)
        self.assertEqual(sha(html), GOLD_APP_MARKET, "\nnew digest: " + sha(html))


class AppBlock(Frozen, MakroData):
    """ui/makrosit.app_block: the state card and "Market now" for the app's /trziste, both languages in one block."""

    def data(self, **kw):
        d = self.makro()
        return dict({"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:], "mkt": self.mkt, "lt": TT.LT2}, **kw)

    def test_both_language_copies_with_their_own_chart(self):
        from ui import graf
        prekidaci.staro(self)                          # its third sentence (longs per short) leaves with the exchanges
        html = U.app_block(self.data())
        for lang in ("hr", "en"):
            t = U.T[lang]
            self.assertEqual(html.count(f'<div class="ms ms-app-{lang}" lang={lang} translate=no>'), 1)
            self.assertEqual(html.count(f'<figure class="gf" id="gf-ms-app-{lang}">'), 1)
            self.assertEqual(graf._cid(f"ms-app-{lang}"), f"ms-app-{lang}")        # a plain id, not a hashed one
            part = html.split(f'<div class="ms ms-app-{lang}"', 1)[1].split("<style>", 1)[0]
            part = part.split('<div class="ms ms-app-en"', 1)[0] if lang == "hr" else part
            self.assertEqual(part.count("<section class=ms-sum"), 1)
            self.assertIn(f"<h2>{t['today']}</h2>", part)
            self.assertIn(f"<h2 class=s>{t['now_h']}</h2>", part)
            self.assertEqual(part.count('class="gf-r"'), 4 + TT.MONEY)            # the same tabs as the page (21.12.)
            for k in ("fx_dex", "fx_fund", "fx_ls"):
                self.assertIn(t[k].split(":")[0], part, k)
            # 25.12. (navigacija): no link out to the public page any more; Makro is a view of the app
            self.assertNotIn(U.PAGE[lang], part)
            # card first, then the sentences, then the chart
            i = [part.index(x) for x in ("class=ms-sum", "class=ms-nl", 'class="gf"')]
            self.assertEqual(i, sorted(i))
        self.assertLess(html.index("ms-app-hr"), html.index("ms-app-en"))
        self.assertEqual(html.count("<style>" + U.CSS), 1)
        self.assertIn("html[lang=en] .ms-app-en{display:block}", html)
        self.assertIn("html[lang=en] .ms-app-hr{display:none}", html)
        self.assertIn(".ms-app-en{display:none}", html)
        self.assertTrue(html.endswith(graf.assets()))
        self.assertEqual(html.count(graf.assets()), 1)

    def test_only_the_card_and_market_now(self):
        import re
        html = U.app_block(self.data())                 # the data hold the whale card: it must not come along
        self.assertNotIn("id=g-now", html)              # the public page's anchor is not repeated in the app
        self.assertNotIn("kitovi", html)
        self.assertNotIn("0x", html.split("<style>", 1)[0])
        self.assertIsNone(re.search(r"0x[0-9a-fA-F]{40}", html))
        for bad in ("ms-more", "id=more", "mfaq", "application/ld+json", "class=msc", "ms-toc", "<h1", "class=crumb",
                    "ms-late", "g-edu", "<article"):
            self.assertNotIn(bad, html.split("<style>", 1)[0], bad)
        for lang in ("hr", "en"):
            self.assertNotIn(U.T[lang]["nodata"], html)
            self.assertNotIn(U.T[lang]["faq"], html.split("<style>", 1)[0])

    def test_the_public_anchor_stays_on_the_public_page_only(self):
        d = self.makro()
        for lang in ("en", "hr"):
            Mk, cs, sm = d[lang]
            self.assertEqual(U.now_html(lang, Mk, cs, self.mkt, TT.LT2).count("id=g-now"), 1)
            self.assertEqual(U.now_html(lang, Mk, cs, self.mkt, TT.LT2, cid=U.NOW_ID),
                             U.now_html(lang, Mk, cs, self.mkt, TT.LT2))
            other = U.now_html(lang, Mk, cs, self.mkt, TT.LT2, cid="ms-app-" + lang)
            self.assertNotIn("id=g-now", other)
            self.assertNotIn("gf-ms-now", other)
            self.assertEqual(U.sum_html(lang, None), "")
            self.assertEqual(U.body_html(lang, Mk, cs, sm, self.mkt, TT.LT2).count(U.sum_html(lang, sm)), 1)

    def test_empty_without_data(self):
        self.assertEqual(U.app_block({"M": {"no_db": True}, "en": ({}, None), "hr": ({}, None)}), "")
        self.assertEqual(U.app_block({}), "")
        # only the summary, no chart data at all: the card alone, still both copies
        d = self.makro()
        html = U.app_block({"M": {}, "en": ({}, d["en"][2]), "hr": ({}, d["hr"][2])})
        self.assertEqual(html.count("<section class=ms-sum"), 2)
        self.assertNotIn('class="gf"', html.split("<style>", 1)[0])

    def test_reads_what_the_public_page_reads_and_fetches_nothing(self):
        import urllib.request
        from ui import longtailpub
        d = self.makro()
        data = {"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:]}
        with mock.patch.object(tumac, "load", return_value=data) as ld, \
                mock.patch.object(M, "snapshot", return_value=self.mkt), \
                mock.patch.object(longtailpub, "summary", return_value=(TT.LT2, "ok")), \
                mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")):
            html = U.app_block()
        self.assertEqual(ld.call_count, 1)
        self.assertEqual(html, U.app_block(dict(data, mkt=self.mkt, lt=TT.LT2)))
        self.assertEqual(html.count('class="gf-r"'), 2 * (4 + TT.MONEY))   # 21.12.: with main's money supply tabs

    def test_the_apps_translation_leaves_the_block_alone(self):
        from ui import i18n
        html = U.app_block(self.data())
        page = "<!doctype html><html lang=hr><body><main>" + html + "</main></body></html>"
        sent = []
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_queue", lambda key, label=False: sent.append(key)):
                out = i18n.translate(page)
        finally:
            i18n.LANG.reset(tok)
        self.assertEqual(sent, [])                                             # not one segment goes to the translator
        self.assertIn("<html lang=en>", out)                                   # the English copy is the one shown
        for lang in ("hr", "en"):
            self.assertIn(f'<div class="ms ms-app-{lang}" lang={lang} translate=no>', out)
        en = html.split('<div class="ms ms-app-en"', 1)[1].split("<style>", 1)[0]
        self.assertIn(en, out)                                                 # the English copy byte for byte


# ---------- the switch TRZISTE_SPOJI: sections of the hub, the 301s, the sitemap candidates -------------------------

STEP1 = "launchpads,dex,calls"
ALL4 = "launchpads,dex,besttime,calls"
# section 6 of the brief: the exact list, 8 URLs at most
TARGETS = {
    "/solana-launchpads": "/solana-market#launchpads", "/hr/solana-launchpadi": "/hr/solana-trziste#launchpadi",
    "/solana-dex-volume": "/solana-market#dex-volume", "/hr/solana-dex-volumen": "/hr/solana-trziste#dex-volumen",
    "/crypto-influencer-calls": "/solana-market#influencer-calls",
    "/hr/pozivi-kripto-influencera": "/hr/solana-trziste#pozivi-influencera",
    "/best-time-to-trade-crypto": "/solana-market#best-time",
    "/hr/najbolje-vrijeme-za-trgovanje-kriptom": "/hr/solana-trziste#najbolje-vrijeme",
}
NEVER = ("/solana-market", "/hr/solana-trziste", "/meme-coin-season-index", "/hr/indeks-sezone-meme-coina")
ALL_PATHS = [p for ps in M.PAGES.values() for p in ps]


def switch(value):
    return mock.patch.dict(os.environ, {M.SWITCH: value})


def frame(page):
    lang, title, desc, en, hr, body, kw = json.loads(page)
    return {"lang": lang, "title": title, "desc": desc, "en": en, "hr": hr, "body": body, "kw": kw}


def sec(body, anchor):
    """The HTML of one section of the hub (its <details> element, by depth counting)."""
    import re
    start = body.index(f"<details class=mk-sec id={anchor}>")
    depth, i = 0, start
    for m in re.finditer(r"<(/?)details\b", body[start:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            i = start + m.end() + 1
            break
    return body[start:i]


class SwitchOff(Frozen):
    def test_nothing_is_merged_by_default(self):
        self.assertNotIn(M.SWITCH, os.environ)
        self.assertEqual(M.SWITCH, "TRZISTE_SPOJI")
        self.assertEqual(M.merged(), ())
        for value in ("", " ", ",", "season", "market", "season,market,foo", "launchpad", "all", "1", "true"):
            with switch(value):
                self.assertEqual(M.merged(), (), value)
        self.assertEqual(M.MERGE_ORDER, ("launchpads", "dex", "besttime", "calls"))
        self.assertEqual(set(M.ANCHOR), set(M.MERGE_ORDER))
        self.assertNotIn("season", M.ANCHOR)
        for lang in ("en", "hr"):
            self.assertEqual(M.sections(lang), "")
            for k in M.MERGE_ORDER:
                self.assertEqual(M.href(k, lang), M.PAGES[k][lang != "en"])
        for path in ALL_PATHS:
            self.assertIsNone(M.moved(path), path)
            self.assertIsNone(M.moved(path + "/"), path)
        for path in ("/", "", None, "/tokens", "/hr", "/embed/launchpads", "/solana-market/x"):
            self.assertIsNone(M.moved(path), path)
        self.assertEqual(M.urls(), [(en, hr, "0.8") for en, hr in M.PAGES.values()])
        self.assertEqual(len(M.urls()), 6)
        self.assertFalse(M._in_sec())

    def test_the_twelve_urls_of_the_list_are_the_pages_of_the_module(self):
        self.assertEqual(set(TARGETS) | set(NEVER), set(ALL_PATHS))
        self.assertEqual(len(TARGETS), 8)


class Merged(Frozen):
    maxDiff = None

    def hub(self, lang):
        return frame(M.market(lang))

    def test_step_one_moves_exactly_six_urls(self):
        with switch(STEP1):
            self.assertEqual(M.merged(), ("launchpads", "dex", "calls"))
            want = {p: t for p, t in TARGETS.items() if "best-time" not in t and "najbolje-vrijeme" not in t}
            self.assertEqual(len(want), 6)
            for path in ALL_PATHS:
                self.assertEqual(M.moved(path), want.get(path), path)
                self.assertEqual(M.moved(path + "/"), want.get(path), path)          # with a trailing slash too
            self.assertEqual(M.urls(), [(en, hr, "0.8") for k, (en, hr) in M.PAGES.items()
                                        if k in ("market", "besttime", "season")])
        with switch(" Launchpads , DEX,calls ,"):                                  # spaces and letter case
            self.assertEqual(M.merged(), ("launchpads", "dex", "calls"))
        with switch("calls,launchpads"):                                            # the hub's order, not the value's
            self.assertEqual(M.merged(), ("launchpads", "calls"))

    def test_all_four_keys_move_eight_urls_and_never_the_hub_or_the_season_index(self):
        for value in (ALL4, ALL4 + ",season,market,foo", "season," + ALL4):
            with switch(value):
                self.assertEqual(M.merged(), M.MERGE_ORDER, value)
                for path in ALL_PATHS:
                    self.assertEqual(M.moved(path), TARGETS.get(path), path)
                for path in NEVER:
                    self.assertIsNone(M.moved(path))
                self.assertEqual(M.urls(), [M.PAGES["market"] + ("0.8",), M.PAGES["season"] + ("0.8",)])
                # the season index is a page in every state: 200 through the public router, with its own <h1>
                for path, lang in zip(M.PAGES["season"], ("en", "hr")):
                    public._cache.clear()
                    code, raw, _ct = public.route(path)
                    self.assertEqual(code, 200, path)
                    f = frame(raw.decode())
                    self.assertEqual((f["en"], f["hr"]), M.PAGES["season"])
                    self.assertEqual(f["body"].count("<h1>"), 1)
        public._cache.clear()

    def test_robots_never_change(self):
        before = (M.ROBOTS, public.robots())
        self.assertEqual(M.ROBOTS, tuple(ALL_PATHS) + ("/embed/", "/hr/embed/"))
        for value in (STEP1, ALL4):
            with switch(value):
                public._cache.clear()
                self.assertEqual((M.ROBOTS, public.robots()), before, value)
        public._cache.clear()

    def test_hub_with_step_one(self):
        off = {lang: self.hub(lang) for lang in ("en", "hr")}
        with switch(STEP1):
            for lang in ("en", "hr"):
                i = lang != "en"
                f = self.hub(lang)
                # the hub's own frame is what it was: title, description, both paths, the JSON-LD, the options
                for k in ("lang", "title", "desc", "en", "hr", "kw"):
                    self.assertEqual(f[k], off[lang][k], (lang, k))
                body = f["body"]
                self.assertEqual(body.count("<h1>"), 1)
                self.assertEqual(body.count("<section class=ph1>"), 1)
                self.assertEqual(body.count("<div class=crumb>"), 1)
                self.assertEqual(body.count("<details class=mk-sec"), 3)
                ids = [M.ANCHOR[k][i] for k in ("launchpads", "dex", "calls")]
                self.assertEqual(ids, [["launchpads", "dex-volume", "influencer-calls"],
                                       ["launchpadi", "dex-volumen", "pozivi-influencera"]][i])
                at = [body.index(f"<details class=mk-sec id={a}>") for a in ids]
                self.assertEqual(at, sorted(at))
                self.assertNotIn(f"id={M.ANCHOR['besttime'][i]}>", body)
                self.assertNotIn("id=tz", body)
                # the heading of the block, then the sections, then the hub's own members box, embed box and chips
                order = [body.index(x) for x in (f"<h2 class=s>{M.T[lang]['sec_h']}</h2>", "<details class=mk-sec",
                                                 "<div class=lkd>", "/embed/meme-season", M.T[lang]["more_h"])]
                self.assertEqual(order, sorted(order))
                self.assertEqual(body.count(M.SEC_CSS), 1)
                self.assertEqual(body.count(M.SEC_JS), 1)
                # with the switch off the same hub minus that block: nothing else on the page moved
                start = body.index(f"<h2 class=s>{M.T[lang]['sec_h']}</h2>")
                end = body.index("<div class=lkd>")
                rest = body[:start] + body[end:]
                for k in ("launchpads", "dex", "calls"):                             # only the chips changed target
                    rest = rest.replace(f"href={M.href(k, lang)}", f"href={M.PAGES[k][i]}")
                self.assertEqual(rest, off[lang]["body"])
                for k, a in zip(("launchpads", "dex", "calls"), ids):
                    one = sec(body, a)
                    self.assertTrue(one.startswith(f"<details class=mk-sec id={a}><summary><h2 class=s>"
                                                   f"{M.NAV[lang][k][0]}</h2></summary><p class=mk-h><b>"), one[:200])
                    self.assertTrue(one.endswith("</details>"))
                    # no second <h1>, no crumb, no chip row of the sub-pages, no members or access box inside
                    for bad in ("<h1", "class=crumb", "class=ph1", "class=livebar", "class=lock>", "class=lkd",
                                M.T[lang]["more_h"], "<style>", "<script", "application/ld+json", "<html", "<main"):
                        self.assertNotIn(bad, one, (k, bad))
                    self.assertNotIn("<div class=chips", one, k)
                    self.assertEqual(one.count("<h2"), 1, k)                      # the summary's own, nothing else
                    self.assertIn("<h3 class=s>", one)
                    self.assertIn(f"<h3 class=s>{M.T[lang]['faq']}</h3><div class=mfaq>", one)
                    self.assertIn("<p class=lead>", one)
                    self.assertIn("<p class=asof>", one)

    def test_chips_follow_the_switch(self):
        with switch(STEP1):
            for lang in ("en", "hr"):
                i = lang != "en"
                hubp = M.PAGES["market"][i]
                for fn in (lambda: M.subnav("season", lang), lambda: M._more("season", lang)):
                    chips = fn()
                    for k in ("launchpads", "dex", "calls"):
                        self.assertIn(f"<a href={hubp}#{M.ANCHOR[k][i]}>", chips.replace(
                            " style='border-color:var(--acc);color:var(--acc)'", ""))
                        self.assertNotIn(f"href={M.PAGES[k][i]}>", chips)
                    self.assertIn(f"href={M.PAGES['besttime'][i]}>", chips)          # not merged: its own address
                self.assertIn(f"<a href={hubp}>", M.subnav("season", lang))          # the hub never gets a fragment
                self.assertIn(f"<a href={M.PAGES['season'][i]} style=", M.subnav("season", lang))
                # a page that stays (the season index) links the sections, and still every page of the family
                body = frame(M.season(lang))["body"]
                self.assertIn(f"href={hubp}#{M.ANCHOR['launchpads'][i]}>", body)

    def test_all_four_sections(self):
        with switch(ALL4):
            for lang in ("en", "hr"):
                i = lang != "en"
                body = self.hub(lang)["body"]
                ids = [M.ANCHOR[k][i] for k in M.MERGE_ORDER]
                at = [body.index(f"<details class=mk-sec id={a}>") for a in ids]
                self.assertEqual(at, sorted(at))                                   # in MERGE_ORDER
                self.assertEqual(body.count("<details class=mk-sec"), 4)
                self.assertEqual(body.count("id=tz>"), 1)                         # one time-zone picker on the page
                self.assertEqual(body.count("<label for=tz>"), 1)
                self.assertEqual(body.count("class=lkd"), 1)                      # ONE members box: the hub's own
                self.assertEqual(body.count("<div class=lock>"), 0)
                self.assertEqual(body.count("<h1>"), 1)
                for k, a in zip(M.MERGE_ORDER, ids):
                    one = sec(body, a)
                    self.assertEqual(one.count("<h2"), 1, (lang, k))
                    self.assertEqual(one.count("</h2>"), 1, (lang, k))
                # the embed boxes: the hub's own (season gauge) and the launchpads section's, one textarea each
                self.assertEqual(body.count("<div class=emb>"), 2)
                self.assertEqual(body.count("<textarea"), 2)
                self.assertEqual(sec(body, ids[0]).count("<textarea"), 1)
                self.assertEqual(body.count("/embed/launchpads"), 1)
                self.assertEqual(body.count("/embed/meme-season"), 1)
                # ids on the page stay unique
                import re
                found = re.findall(r"\sid=[\"']?([A-Za-z0-9_-]+)", body.split("<style>", 1)[0])
                self.assertEqual(len(found), len(set(found)), sorted(x for x in found if found.count(x) > 1))

    def test_headings_go_down_by_pattern_only(self):
        """Every heading of the four bodies is <h2 class=s>: after the pattern none is left, and a heading of
        another shape (the members box) is not touched by it."""
        for lang in ("en", "hr"):
            for k in M.MERGE_ORDER:
                raw = M.part(k, lang)
                self.assertGreater(raw.count("<h2 class=s>"), 1, k)
                self.assertEqual(raw.count("<h2"), raw.count("<h2 class=s>"), k)
                down = M._H2.sub(r"<h3 class=s>\1</h3>", raw)
                self.assertNotIn("<h2", down, (lang, k))
                self.assertNotIn("</h2>", down, (lang, k))
                self.assertEqual(down.count("<h3 class=s>"), raw.count("<h2 class=s>"), k)
            self.assertFalse(M._in_sec())
        box = marketnotes.locked("calls", "en")
        self.assertIn("<div class=lh><h2>", box)
        self.assertEqual(M._H2.sub(r"<h3 class=s>\1</h3>", box), box)

    def test_calls_page_keeps_its_members_box_only_as_a_page(self):
        for lang in ("en", "hr"):
            self.assertEqual(frame(M.calls(lang))["body"].count("class=lkd"), 1)
            self.assertNotIn("class=lkd", M.part("calls", lang))
        with switch("calls"):
            for lang in ("en", "hr"):
                self.assertEqual(self.hub(lang)["body"].count("class=lkd"), 1)

    def stub(self, key, lang):
        """21.12. (review, round 1): the section of a merged page that has nothing to show: its name and the note."""
        return (f"<details class=mk-sec id={M.ANCHOR[key][lang != 'en']}><summary><h2 class=s>{M.NAV[lang][key][0]}</h2>"
                f"</summary><p class=mut>{M.T[lang]['nodata']}</p></details>")

    def test_a_failing_page_keeps_its_anchor_with_a_note(self):
        # 21.12. (review, round 1): was "leaves the hub without that section". The old address answers 301 to the
        # section's anchor, so the anchor must exist: the section stays, closed, with the "no data yet" line.
        def boom(lang):
            raise RuntimeError("x" * 500)
        with switch(ALL4), mock.patch.dict(M.FNS, {"dex": boom}), mock.patch("builtins.print") as pr:
            for lang in ("en", "hr"):
                i = lang != "en"
                page = M.market(lang)
                body = frame(page)["body"]
                self.assertEqual(body.count("<details class=mk-sec"), 4)
                self.assertEqual(sec(body, M.ANCHOR["dex"][i]), self.stub("dex", lang))
                self.assertIn(f"id={M.ANCHOR['calls'][i]}>", body)
                self.assertNotIn("RuntimeError", body)
                self.assertFalse(M._in_sec())                                     # the mode never stays on
                for path in M.PAGES["dex"]:                                       # every 301 lands on an element
                    self.assertIn(f"id={M.moved(path).split('#')[1]}>", frame(M.market("hr" if "/hr/" in path
                                                                                       else "en"))["body"])
            line = pr.call_args_list[0][0][0]
            self.assertTrue(line.startswith("marketpub: odjeljak dex: RuntimeError: "), line)
            self.assertLessEqual(len(line), 200)
            public._cache.clear()
            code, raw, _ct = public.route("/solana-market")                      # and through the public router: 200
            self.assertEqual(code, 200)
            self.assertEqual(frame(raw.decode())["body"].count("<details class=mk-sec"), 4)
        public._cache.clear()

    def test_a_page_without_data_keeps_its_anchor_with_a_note(self):
        # 21.12. (review, round 1): was "is no section" (see the test above)
        with switch(ALL4), mock.patch.dict(self.mkt, {"calls": None}):
            for lang in ("en", "hr"):
                body = self.hub(lang)["body"]
                self.assertEqual(body.count("<details class=mk-sec"), 4)
                self.assertEqual(sec(body, M.ANCHOR["calls"][lang != "en"]), self.stub("calls", lang))
        with switch("calls"), mock.patch.dict(self.mkt, {"calls": None}):          # the only section: still there
            self.assertEqual(M.part("calls", "en"), "")
            body = self.hub("en")["body"]
            self.assertEqual(body.count("<details class=mk-sec"), 1)
            self.assertIn(self.stub("calls", "en"), body)
            self.assertEqual(body.count(M.SEC_JS), 1)
        with switch(""), mock.patch.dict(self.mkt, {"calls": None}):               # switch unset: not one byte
            self.assertEqual(M.sections("en"), "")
            self.assertEqual(M.market("en"), self.gold_hub("en"))

    def test_nothing_moves_while_the_hub_has_no_data(self):
        # 21.12. (review, round 1): without market data the hub is the "no data yet" page and holds no section, so
        # the old address keeps its own page instead of a 301 to an anchor that is not there
        with switch(ALL4):
            with mock.patch.object(M, "snapshot", lambda force=False: None):
                self.assertNotIn("mk-sec", M.market("en"))
                for path in ALL_PATHS:
                    self.assertIsNone(M.moved(path), path)
            with mock.patch.object(M, "snapshot", side_effect=RuntimeError("x")):
                for path in ALL_PATHS:
                    self.assertIsNone(M.moved(path), path)
            for path in ALL_PATHS:                                                  # data back: the list of the brief
                self.assertEqual(M.moved(path), TARGETS.get(path), path)

    def test_season_index_links_follow_the_switch(self):
        # 21.12. (review, round 1): the season index never moves, and none of its links may go through a 301
        import re
        for value in (STEP1, ALL4):
            with switch(value):
                for lang in ("en", "hr"):
                    i = lang != "en"
                    body = frame(M.season(lang))["body"]
                    links = re.findall(r"""href=["']?([^"'\s>]+)""", body)
                    self.assertTrue(links)
                    for h in links:
                        local = h[len(BASE_URL):] if h.startswith(BASE_URL) else h
                        self.assertIsNone(M.moved(local.split("#")[0].split("?")[0]), (value, lang, h))
                    for k in ("launchpads", "dex"):
                        self.assertNotIn(f"href={M.PAGES[k][i]}>", body)
                        self.assertIn(f"<a href={M.PAGES['market'][i]}#{M.ANCHOR[k][i]}>", body)

    def gold_hub(self, lang):
        with switch(""):
            return M.market(lang)

    def test_sections_itself_failing_leaves_the_hub_as_it_was(self):
        off = {lang: self.gold_hub(lang) for lang in ("en", "hr")}
        self.assertEqual({f"market:{k}": sha(v) for k, v in off.items()},
                         {k: v for k, v in GOLD_MARKET.items() if k.startswith("market:")})
        with switch(ALL4), mock.patch.object(M, "sections", side_effect=KeyError("NAV")), \
                mock.patch("builtins.print") as pr:
            for lang in ("en", "hr"):
                got = frame(M.market(lang))
                want = frame(off[lang])
                # the page stands; only the chips point at the sections the owner switched on
                self.assertEqual({k: got[k] for k in got if k != "body"}, {k: want[k] for k in want if k != "body"})
                self.assertNotIn("mk-sec", got["body"])
                self.assertEqual(got["body"].count("<h1>"), 1)
            self.assertTrue(pr.call_args_list[0][0][0].startswith("marketpub: odjeljci: KeyError: "))

    def test_section_mode_is_per_thread(self):
        import threading
        seen = []

        def slow(lang):
            seen.append(M._in_sec())
            other = []
            t = threading.Thread(target=lambda: other.append((M._in_sec(), M.subnav("season", "en") != "")))
            t.start()
            t.join()
            seen.append(other[0])
            return "<p>x</p>"
        with mock.patch.dict(M.FNS, {"dex": slow}):
            self.assertEqual(M.part("dex", "en"), "<p>x</p>")
        self.assertEqual(seen, [True, (False, True)])     # another visitor's page built meanwhile is a whole page
        self.assertFalse(M._in_sec())

    def test_embed_back_link_follows_the_launchpads_page(self):
        import re
        off = {lang: M.embed("launchpads", lang) for lang in ("en", "hr")}
        with switch("launchpads"):
            for lang in ("en", "hr"):
                i = lang != "en"
                html = M.embed("launchpads", lang)
                hubp = M.PAGES["market"][i]
                self.assertIn(f'<link rel=canonical href="{BASE_URL}{hubp}">', html)          # no fragment
                self.assertIn(f'<a href="{BASE_URL}{hubp}#{M.ANCHOR["launchpads"][i]}" target=_blank', html)
                self.assertNotIn(M.PAGES["launchpads"][i], html)
                self.assertEqual(html.replace(f"{hubp}#{M.ANCHOR['launchpads'][i]}", M.PAGES["launchpads"][i])
                                 .replace(f'canonical href="{BASE_URL}{hubp}"',
                                          f'canonical href="{BASE_URL}{M.PAGES["launchpads"][i]}"'), off[lang])
                self.assertEqual(sha(M.embed("meme-season", lang)), GOLD_EMBED[f"meme-season:{lang}"])
                self.assertIsNotNone(M.match(("/hr" if i else "") + "/embed/launchpads"))     # the widget keeps serving
            self.assertEqual(len(re.findall("noindex,follow", M.embed("launchpads", "en"))), 1)

    def test_router_and_menu_do_not_change(self):
        before = ([bool(M.match(p)) for p in ALL_PATHS], M.nav_items("en"), M.nav_items("hr"), dict(M.PAGES))
        with switch(ALL4):
            self.assertEqual(([bool(M.match(p)) for p in ALL_PATHS], M.nav_items("en"), M.nav_items("hr"),
                              dict(M.PAGES)), before)
            self.assertEqual(M.nav_items("en")[0][1], "/solana-market")


    def test_a_merged_page_leaves_the_sitemap_candidates(self):
        """Section 11, item 6: ui/seoindex takes the market pages from marketpub.urls(), so a merged page is no
        candidate any more (out of the core and of the sitemap) and the hub stays one. Its own database in a
        temporary directory, every candidate in the core (the size cap is another package's subject)."""
        import contextlib
        import io
        from ui import seoindex
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.addCleanup(seoindex.reset)

        def core(now):
            with contextlib.redirect_stdout(io.StringIO()):
                seoindex.ensure(now=now, log=False)
                return {u for row in seoindex.core_urls() for u in row[:2] if u}

        with mock.patch.dict(os.environ, {"SEO_DB": os.path.join(d, "public.db"), "SEO_CORE_MAX": "0"}):
            seoindex.reset()
            before = core(FROZEN)
            self.assertLessEqual(set(ALL_PATHS), before)
            with switch("besttime"):
                after = core(FROZEN + 60)
                self.assertEqual(before - after,
                                 {"/best-time-to-trade-crypto", "/hr/najbolje-vrijeme-za-trgovanje-kriptom"})
                self.assertEqual(after - before, set())
                self.assertFalse(seoindex.indexable("/best-time-to-trade-crypto"))
                self.assertTrue(seoindex.indexable("/solana-market"))
                self.assertTrue(seoindex.indexable("/meme-coin-season-index"))
            self.assertEqual(core(FROZEN + 120), before)                       # the key unset: the candidates are back


class Redirect(Frozen):
    """run_ui: the 301 of a merged page, with the request's query kept before the fragment."""

    def test_old_public_redirect(self):
        import run_ui
        self.assertEqual(run_ui.old_public_redirect("/makro-situacija"), "/hr/makro-situacija")    # as before
        self.assertEqual(run_ui.old_public_redirect("/makro-situacija/"), "/hr/makro-situacija")
        for path in ALL_PATHS + ["/", "/tokens", "/trziste", "/market", "/macro-situation"]:
            self.assertIsNone(run_ui.old_public_redirect(path), path)                              # switch unset
        with switch(STEP1):
            self.assertEqual(run_ui.old_public_redirect("/solana-launchpads"), "/solana-market#launchpads")
            self.assertEqual(run_ui.old_public_redirect("/hr/solana-dex-volumen/"), "/hr/solana-trziste#dex-volumen")
            self.assertIsNone(run_ui.old_public_redirect("/best-time-to-trade-crypto"))
            self.assertIsNone(run_ui.old_public_redirect("/solana-market"))
            self.assertEqual(run_ui.old_public_redirect("/makro-situacija"), "/hr/makro-situacija")
            for path in ALL_PATHS:
                want = None if "best-time" in TARGETS.get(path, "x") or "najbolje" in TARGETS.get(path, "x") \
                    else TARGETS.get(path)
                self.assertEqual(run_ui.old_public_redirect(path), want, path)
        with switch(ALL4):
            for path in ALL_PATHS:
                self.assertEqual(run_ui.old_public_redirect(path), TARGETS.get(path), path)
            with mock.patch.object(M, "moved", side_effect=RuntimeError("x")):               # never blocks a page
                self.assertIsNone(run_ui.old_public_redirect("/solana-launchpads"))
                self.assertEqual(run_ui.old_public_redirect("/makro-situacija"), "/hr/makro-situacija")

    def test_with_query(self):
        import run_ui
        self.assertEqual(run_ui._with_query("/a#b", "x=1"), "/a?x=1#b")
        self.assertEqual(run_ui._with_query("/a", "x=1"), "/a?x=1")
        self.assertEqual(run_ui._with_query("/a", ""), "/a")
        self.assertEqual(run_ui._with_query("/a#b", ""), "/a#b")
        self.assertEqual(run_ui._with_query("/hr/solana-trziste#launchpadi", "utm_source=x&y=2"),
                         "/hr/solana-trziste?utm_source=x&y=2#launchpadi")
        # what the handler sent before for a target without a fragment
        for to, q in (("/hr/makro-situacija", "a=1"), ("/influencers", ""), ("/hr", "x=%20y")):
            self.assertEqual(run_ui._with_query(to, q), to + (f"?{q}" if q else ""))


# ---------- the app: /trziste per role, through the real handler ------------------------------------------------------

class AppRoles(unittest.TestCase):
    """Ana: basic user, Ivan: friend, Marko: admin, Jure: admin and owner (the accounts of tests/test_izbornik_offline).
    /trziste is opened to the basic role only inside each test (mock.patch.dict on roles.PAGES), so these tests hold
    with the page friends-only and with it open: the friends' analysis is cut out of the copy of every role below a
    friend BEFORE the page is translated."""

    @classmethod
    def setUpClass(cls):
        import importlib
        import threading
        from kol import store as kstore
        from league import roles
        from league import store as lstore
        from market import trziste as T
        from tests import trziste_fixture as F
        from trade import settings
        from ui import i18n
        from ui import trziste as UT
        import run_ui
        cls.roles, cls.i18n, cls.T, cls.UT = roles, i18n, T, UT
        keep_caches(cls)
        old_env = dict(os.environ)
        tmp = tempfile.mkdtemp()
        old_db = (settings.DB, lstore.DB, kstore.DB)

        def restore():
            settings.DB, lstore.DB, kstore.DB = old_db
            os.environ.clear()
            os.environ.update(old_env)
            roles.reset_cache()
            i18n._static = i18n._auto = None
            run_ui.pagecache.clear()                           # no page built on this fixture stays in the app's cache
            importlib.reload(run_ui)
            shutil.rmtree(tmp, ignore_errors=True)
        cls.addClassCleanup(restore)
        settings.DB, lstore.DB = os.path.join(tmp, "trade.db"), os.path.join(tmp, "league.db")
        kstore.DB = os.path.join(tmp, "kol.db")
        os.environ.update(DATA_DIR=tmp, UI_USERS="Ana,Ivan,Marko,Jure", UI_PASS_ANA="anapw", UI_PASS_IVAN="ivanpw",
                          UI_PASS_MARKO="markopw", UI_PASS_JURE="jurepw", TRADE_OWNER="Jure", UI_ADMINS="Jure,Marko",
                          UI_SNAP_DIR=os.path.join(tmp, "snap"), KOL_DB=os.path.join(tmp, "kol.db"), I18N_OFF="1")
        for k in ("ANTHROPIC_API_KEY",) + ENV_OFF:
            os.environ.pop(k, None)
        i18n._static = i18n._auto = None                       # the checked-in dictionary, no learned one
        # the analysis on the synthetic market of tests/trziste_fixture.py, at the fixture's own "now"
        os.mkdir(os.path.join(tmp, "trz"))
        p, btc = F.build(os.path.join(tmp, "trz"))
        T.run(F.NOW, p, F.fetch_for(btc), log=lambda *a: None, council=False)
        cls.enterClassContext(mock.patch.object(store, "DB", p["market"]))
        cls.enterClassContext(mock.patch.object(T, "paths", lambda: p))
        cls.enterClassContext(mock.patch.object(UT, "page", lambda qs=None, now=None, f=UT.page: f(qs, F.NOW)))
        # the card: the real block on the makro fixture (built once; the app reads it from the stored data)
        h = MakroData("makro")
        h.setUp()
        try:
            d = h.makro()
            cls.card = U.app_block({"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:], "mkt": None, "lt": TT.LT2})
        finally:
            h.tearDown()
        cls.enterClassContext(mock.patch.object(U, "app_block", lambda data=None, izmedju=None: cls.card))
        roles.reset_cache()
        importlib.reload(run_ui)
        cls.run_ui = run_ui
        roles.set_role("Ivan", "prijatelj", "Jure")
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.srv.server_close)
        cls.addClassCleanup(cls.srv.shutdown)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.who = {n: cls.login(n, pw) for n, pw in (("Ana", "anapw"), ("Ivan", "ivanpw"), ("Marko", "markopw"),
                                                     ("Jure", "jurepw"))}

    @staticmethod
    def _open(req):
        import urllib.error
        import urllib.request

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            return urllib.request.build_opener(NoRedirect).open(req, timeout=60)
        except urllib.error.HTTPError as e:
            return e

    @classmethod
    def login(cls, name, pw):
        import urllib.parse
        import urllib.request
        body = urllib.parse.urlencode({"name": name, "pw": pw, "next": "/"}).encode()
        with cls._open(urllib.request.Request(cls.base + "/prijava", data=body, headers={"Origin": cls.base})) as r:
            return r.headers["Set-Cookie"].split(";")[0]

    def get(self, path, name, lang="hr"):
        import urllib.request
        cookie = self.who[name] + (f"; {self.i18n.COOKIE}={lang}" if lang != "hr" else "")
        with self._open(urllib.request.Request(self.base + path, headers={"Cookie": cookie})) as r:
            return r.code, r.read().decode("utf-8", "replace")

    def setUp(self):
        self.run_ui.pagecache.clear()
        self.enterContext(mock.patch.dict(self.roles.PAGES, {"/trziste": "osnovni"}))
        self.queued = []
        self.enterContext(mock.patch.object(self.i18n, "_queue",
                                            lambda key, label=False: self.queued.append(key)))

    BLOCK = ("trziste-tokeni", "pri-only", "tz-more", "Vremenska crta", "tz-fig", "tz-seg", "Tržište i tokeni")
    PATHS = ("/trziste", "/trziste?v=top30", "/trziste?v=makro", "/trziste?v=vijesti")      # every role
    ANALIZA = ("/trziste?v=analiza", "/trziste?d=30")                                       # friends and above

    def rule(self):
        """A distinctive phrase of the BTC colour rule (market/trziste.RULE_HR), which only friends and above read."""
        phrase = self.T.RULE_HR[:16]
        self.assertEqual(phrase, "BTC je zelen kad")
        return phrase

    def assert_stripped(self, body, who):
        for s in self.BLOCK + (self.rule(), "Market and tokens", "Timeline"):
            self.assertNotIn(s, body, (who, s))
        self.assert_one_language(body, "en" if "en" in who else "hr", who)
        self.assertTrue(body.rstrip().endswith("</body></html>"), who)                  # nothing after it was cut
        self.assertIn("</main>", body, who)

    def assert_one_language(self, body, lang, who):
        """25.12. (navigacija): the stored page holds both finished copies, a reader gets his own: every id once."""
        import re
        other = "hr" if lang == "en" else "en"
        self.assertEqual(body.count(f'<div class="ms ms-app-{lang}" lang={lang} translate=no>'), 1, who)
        for s in (f'class="ms ms-app-{other}"', f'class="mut ms-app-{other}"', f"gf-ms-app-{other}"):
            self.assertNotIn(s, body, who)
        ids = re.findall(r'<[a-zA-Z][^>]*?\sid="?([\w-]+)', body.split("<main>")[1].split("</main>")[0])
        self.assertEqual(sorted(ids), sorted(set(ids)), who)

    def assert_whole(self, body, who):
        self.assertEqual(body.count('<section class="pri-only r-pri" id="trziste-tokeni">'), 1, who)
        for s in ("tz-fig", "tz-seg", "BTC"):
            self.assertIn(s, body, (who, s))
        self.assertNotIn("ms-app-hr", body, who)                     # 25.12.: a view holds only its own blocks
        self.assertTrue(body.rstrip().endswith("</body></html>"), who)

    def assert_sent_back(self, path, name, lang="hr"):
        """25.12. (navigacija): the analysis is a view of its own; a lower role goes to /trziste instead of an empty page."""
        import urllib.request
        cookie = self.who[name] + (f"; {self.i18n.COOKIE}={lang}" if lang != "hr" else "")
        with self._open(urllib.request.Request(self.base + path, headers={"Cookie": cookie})) as r:
            self.assertEqual((r.code, r.headers.get("Location"), r.read()), (303, "/trziste", b""), (name, path))

    def test_the_basic_role_never_receives_the_analysis(self):
        for path in self.PATHS:
            for lang in ("hr", "en"):
                code, body = self.get(path, "Ana", lang)
                self.assertEqual(code, 200, path)
                self.assert_stripped(body, ("Ana", lang, path))
        body = self.get("/trziste", "Ana")[1]
        self.assertIn("<h1>Kripto tržište</h1>", body)
        self.assertIn("<title>Kripto tržište · MemeSonar</title>", body)
        body = self.get("/trziste", "Ana", "en")[1]
        self.assertIn("<h1>Crypto market</h1>", body)
        self.assertIn("<title>Crypto market · MemeSonar</title>", body)
        self.assertIn("<html lang=en", body.replace('"', ""))
        for path in self.ANALIZA + ("/trziste?sve=1", "/trziste?d=90&v=nema"):
            for lang in ("hr", "en"):
                self.assert_sent_back(path, "Ana", lang)

    def test_no_circle_for_a_basic_user_with_the_old_fragment(self):
        """A 303 keeps the visitor's #trziste-tokeni: a script that sends it back to ?v=analiza would run for ever, so the
        script lives in the element only friends receive."""
        self.assertNotIn("location.replace", self.get("/trziste", "Ana")[1].split("<main>")[1].split("</main>")[0])
        body = self.get("/trziste", "Ivan")[1]
        self.assertEqual(body.count(self.UT.NA_ANALIZU), 1)
        self.assertIn('location.replace("/trziste?v=analiza#trziste-tokeni")', self.UT.NA_ANALIZU)

    def test_a_friend_and_the_admins_keep_it(self):
        for name in ("Ivan", "Marko", "Jure"):
            for path in self.ANALIZA:
                code, body = self.get(path, name)
                self.assertEqual(code, 200, (name, path))
                self.assert_whole(body, (name, "hr", path))
                for s in ("Vremenska crta", self.rule(), "<h1>Tržište i tokeni</h1>"):
                    self.assertIn(s, body, (name, path, s))
                code, body = self.get(path, name, "en")
                self.assertEqual(code, 200, (name, path))
                self.assert_whole(body, (name, "en", path))
                self.assertIn("<h1>Market and tokens</h1>", body)                         # static pair
            for lang, words in (("hr", "Tržište i tokeni: prate li tokeni tržište"), ("en", "Market and tokens: do tokens follow the market")):
                self.assertIn(f'<a class="ms-acc" href="/trziste?v=analiza">{words}</a>', self.get("/trziste", name, lang)[1])

    def test_after_a_post_every_role_still_gets_its_own_copy(self):
        """25.12. (brzina): a POST no longer empties the main pages; the older copy says so and stays per role."""
        pc = self.run_ui.pagecache
        self.enterContext(mock.patch.object(pc, "_snap_paths", {"/trziste"}))   # main() registers it on the live app
        self.enterContext(mock.patch.object(pc, "SNAP_DIR", ""))
        self.assertEqual(self.get("/trziste", "Jure")[0], 200)
        pc.changed()
        with mock.patch.object(pc, "_start"):        # the new page is not ready yet
            for lang, words in (("hr", "prije zadnje promjene"), ("en", "before the last change")):
                body = self.get("/trziste", "Ivan", lang)[1]
                self.assertIn('id="trziste-tokeni"', body, lang)
                self.assertIn(words, body)
                body = self.get("/trziste", "Ana", lang)[1]
                self.assert_stripped(body, ("Ana", lang))
                self.assertIn(words, body)

    def test_a_role_copy_does_not_wait_for_somebody_elses_heavy_build(self):
        """23.12.: /pregled hung 110 s although it was ready: the copy for the role queued behind the one build slot."""
        import threading
        import time
        pc = self.run_ui.pagecache
        pc.clear()
        self.assertEqual(self.get("/trziste", "Jure")[0], 200)     # the page itself is built and kept
        self.assertTrue(pc._build_slots.acquire(timeout=30))       # another page is being built now
        late = threading.Timer(20, pc._build_slots.release)
        late.start()
        t0 = time.time()
        try:
            for name in ("Ana", "Ivan", "Marko"):
                for lang in ("hr", "en"):
                    self.assertEqual(self.get("/trziste", name, lang)[0], 200, (name, lang))
            self.assertTrue(late.is_alive(), f"waited for the slot: {time.time() - t0:.0f} s")
        finally:
            if late.is_alive():
                late.cancel()
                pc._build_slots.release()

    def test_the_basic_english_view_sends_nothing_to_the_translator(self):
        """15.10, 15.11 and test 9 of section 11: the block is cut out BEFORE the translation and every new Croatian
        segment of the page is a checked-in pair, so the basic role's English view queues nothing at all."""
        for path in self.PATHS:
            self.assertEqual(self.get(path, "Ana", "en")[0], 200)
        self.assertEqual(self.queued, [])
        # while nothing is stored the note is shown instead of the card: a checked-in pair too
        self.run_ui.pagecache.clear()
        with mock.patch.object(U, "app_block", lambda data=None, izmedju=None: ""):
            body = self.get("/trziste", "Ana", "en")[1]
            self.assertIn("<div class=empty>Market data is still being collected.</div>", body)
            self.assertNotIn("ms-app-hr", body)
            self.assertIn("<div class=empty>Podaci o tržištu se još skupljaju.</div>", self.get("/trziste", "Ana")[1])
        self.assertEqual(self.queued, [])
        # the seam does record: a friend's English view holds the analysis, as before this package
        self.run_ui.pagecache.clear()
        self.assertEqual(self.get("/trziste?v=analiza", "Ivan", "en")[0], 200)
        self.assertTrue(self.queued)      # 23.12.: the colour rule itself is translated now; other segments still are not
        for k in ("Kripto tržište · MemeSonar", "Tržište i tokeni: prate li tokeni tržište", "Podaci o tržištu se još skupljaju."):
            self.assertNotIn(k, self.queued)

    def test_requests_in_a_row_get_their_own_copy(self):
        for lang in ("hr", "en"):
            for order in (("Ana", "Ivan", "Ana", "Marko", "Ana"), ("Ivan", "Ana", "Ivan"), ("Jure", "Ana", "Jure")):
                self.run_ui.pagecache.clear()
                for path in ("/trziste",) + self.ANALIZA + ("/trziste",) + self.ANALIZA:
                    for name in order:
                        if name == "Ana" and path != "/trziste":
                            self.assert_sent_back(path, name, lang)
                            continue
                        code, body = self.get(path, name, lang)
                        self.assertEqual(code, 200, (lang, order, path, name))
                        if name == "Ana":
                            self.assert_stripped(body, (lang, order, path, name))
                        elif path == "/trziste":
                            self.assertIn('id="trziste-tokeni"', body, (lang, order, name))
                        else:
                            self.assert_whole(body, (lang, order, path, name))

    def test_an_unknown_role_is_denied_the_block(self):
        """Denied by default: every role that is not at least a friend gets the copy without the block."""
        roles = self.roles
        roles.PAGES.pop("/trziste", None)            # inside setUp's patch.dict: no rule names the page
        with mock.patch.object(roles, "role",
                               lambda name, f=roles.role: "gost" if (name or "").lower() == "ana" else f(name)):
            for lang in ("hr", "en"):
                for path in self.PATHS:
                    code, body = self.get(path, "Ana", lang)
                    self.assertEqual(code, 200, (lang, path))
                    self.assert_stripped(body, ("gost", lang, path))
                for path in self.ANALIZA:
                    self.assert_sent_back(path, "Ana", lang)
            self.assert_whole(self.get("/trziste?v=analiza", "Ivan")[1], "Ivan")

    def test_the_strip_leaves_the_rest_of_the_page(self):
        from ui import admstrip
        self.assertEqual(self.run_ui.PRI_DIJELOVI, ("/trziste",))
        for path, start in [("/trziste", '<p class="ms-hint pri-only r-pri"')] + [(p, '<section class="pri-only r-pri"') for p in self.ANALIZA]:
            whole = self.get(path, "Jure")[1]
            tail = whole[whole.rindex("</main>"):]
            self.assertGreater(len(tail), 1000)                               # the bottom bar and the page scripts
            cut = admstrip.strip(whole, "pri-only")
            self.assertNotIn("trziste-tokeni", cut)
            self.assertTrue(cut.endswith(tail))                               # balanced: nothing after the block is lost
            self.assertEqual(len(whole) - len(cut),
                             len(whole[whole.index(start):whole.rindex("</main>")]))
            code, raw = self.run_ui._dio(200, whole.encode("utf-8"), None, False, "hr")
            self.assertEqual((code, raw.decode("utf-8")), (200, cut))

    def test_a_merged_public_page_answers_301_through_the_handler(self):
        """Section B through the real handler, signed out like a search engine: nothing redirects while the switch is
        unset; with a key listed the page answers 301 to its section, the query kept before the fragment."""
        import urllib.request
        self.addCleanup(public._cache.clear)                                   # no copy built under the switch stays

        def ask(path):
            public._cache.clear()
            with self._open(urllib.request.Request(self.base + path)) as r:
                return r.code, r.headers.get("Location")
        for path in TARGETS:
            self.assertNotEqual(ask(path)[0], 301, path)                       # the default: every address stays
        # 21.12. (review, round 1): this class has no market data. The hub is then the "no data yet" page without
        # sections, so no address moves there: each keeps its own page, switch or not.
        self.addCleanup(M._cache.update, dict(M._cache))                       # the snapshot as this test found it
        M.snapshot(force=True)
        with switch(ALL4):
            self.assertNotIn("mk-sec", M.market("en"))
            for path in TARGETS:
                self.assertEqual(ask(path), (200, None), path)
        tmp = tempfile.mkdtemp()                                               # the market of tests/test_marketpub
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        TP._market(os.path.join(tmp, "market.db"))
        with mock.patch.object(store, "DB", os.path.join(tmp, "market.db")):
            self.assertIsNotNone(M.snapshot(force=True))
            self._moves(ask)

    def _moves(self, ask):
        with switch(STEP1):
            self.assertEqual(ask("/solana-launchpads"), (301, "/solana-market#launchpads"))
            self.assertEqual(ask("/solana-launchpads?utm_source=x&y=2"), (301, "/solana-market?utm_source=x&y=2#launchpads"))
            self.assertEqual(ask("/hr/solana-dex-volumen/"), (301, "/hr/solana-trziste#dex-volumen"))
            self.assertEqual(ask("/hr/pozivi-kripto-influencera"), (301, "/hr/solana-trziste#pozivi-influencera"))
            for path in NEVER + ("/best-time-to-trade-crypto", "/hr/najbolje-vrijeme-za-trgovanje-kriptom"):
                self.assertNotEqual(ask(path)[0], 301, path)
        with switch(ALL4):
            for path, to in TARGETS.items():
                self.assertEqual(ask(path), (301, to), path)
            for path in NEVER:
                self.assertEqual(ask(path)[0], 200, path)
        for path in TARGETS:
            self.assertNotEqual(ask(path)[0], 301, path)                       # the key unset again: the page is back

    def test_launchpads_page_is_not_touched(self):
        for name in ("Ana", "Ivan", "Jure"):
            code, body = self.get("/market", name)
            self.assertEqual(code, 200, name)
            for s in ("trziste-tokeni", "pri-only", "ms-app-hr"):
                self.assertNotIn(s, body, (name, s))


if __name__ == "__main__":
    unittest.main()
