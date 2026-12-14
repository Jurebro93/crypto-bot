"""The Hackathon cluster pages (ui/hkpages.py, ui/hkbar.py, 9.12.2026, HK-STRANICE), offline.

Every route answers in EN and HR from a fixture dict of the analysis contract (v = 1) and from "no cache" (the
"Being measured, back soon" line); an unknown winner or subpath is a 404; noindex, nofollow in the meta and the header;
no "None"/"nan" in a page; wallet addresses only on the cluster pages (never on /hackathon itself, the home page or a
coin page); a token name with </script> or quotes cannot break a page; the cluster bar is on every cluster page, the
tracker and the token check; the menu starts with the Hackathon group and the home page has its banner while the
switch is on. The fixture is made up: symbols like SAMPLE1, addresses that are base58 but belong to nobody."""
import html as html_lib
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import hackathon as H  # noqa: E402
from ui import hkbar  # noqa: E402
from ui import hkpages as K  # noqa: E402

B58 = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


def addr(tag):
    """A made-up base58 string of 44 characters (no 0, O, I, l), not a real account."""
    s = (tag + "Hk9Test8Wa77etNotRea1Account2345678abcdefghijkmnopqrstuvwxyz")[:44]
    assert re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{44}", s), s
    return s


W1, W2, W3, CR, P1, P2, P3, T1 = (addr(x) for x in ("Wa", "Wb", "Wc", "Cr", "Pa", "Pb", "Pc", "Ta"))
EVIL = 'Evil</script><script>alert(1)</script>"q\'<b>'


def fixture():
    ts = 1764000000
    return {
        "v": 1, "computed": ts + 9 * 86400,
        "window": {"from": ts - 60 * 86400, "to": ts, "n_graduations": 12345, "launchpads": ["pump.fun", "letsbonk"]},
        "method": ["Each graduation counts from when we first saw it.", "Rules were found on older months and checked "
                   "on the newest month."],
        "inventory": [{"source": "Tracker", "what": "graduations with hourly candles", "rows": 12345,
                       "from_ts": ts - 60 * 86400, "to_ts": ts},
                      {"source": None, "what": "dropped: no source"}],
        "tried": 48,
        "rules": [
            {"id": "r1", "launchpad": "pump.fun", "entry": {"kind": "age", "value": 30, "label": "30 min after bonding"},
             "factors": [{"key": "mcap", "label": "Market value at entry", "value": "≥ $250k"}],
             "outcome": {"key": "x2_before_half", "label": "2× before halving"},
             "n": 812, "rate": 0.31, "lo": 0.28, "hi": 0.34, "base": {"n": 5000, "rate": 0.18},
             "older": {"n": 600, "rate": 0.32, "lo": 0.28, "hi": 0.36}, "newest": {"n": 212, "rate": 0.29,
                                                                                    "lo": 0.23, "hi": 0.35},
             "held": True, "entry_to_top": {"median": 1.8, "p75": 3.4}, "after": {"h24_median": 0.71,
                                                                                    "d7_median": 0.42},
             "text": "In the past, 31% of pump.fun graduations above $250k 30 min after bonding reached 2× before "
                     "halving (n = 812)."},
            {"id": "r2", "launchpad": "bags", "entry": {"kind": "mcap", "value": None, "label": None},
             "factors": None, "outcome": None, "n": None, "rate": float("nan"), "lo": None, "hi": None,
             "base": None, "older": None, "newest": {}, "held": False, "entry_to_top": None, "after": None,
             "text": None},
        ],
        "boxes": [
            {"kind": "enter", "title": "Above $250k, 30 min after bonding", "lines": [
                "In the past: 31% reached 2× before halving (n = 812; without the condition 18%, n = 5,000).",
                "Price 24 h after the entry: median 0.71× the entry price."], "rule_ids": ["r1"]},
            {"kind": "avoid", "title": "A creator wallet with dead launches", "lines": [
                "In the past: 9% reached 2× (n = 402).", None, ""], "rule_ids": []},
            {"kind": "wait", "title": None, "lines": None},
            {"kind": "before_bonding", "title": "Before bonding", "lines": ["Measured on 3,000 tokens (n = 3,000)."]},
        ],
        "social": {"n_tokens_with_mentions": 3, "text": "Mentions from the free data we already collect.",
                   "rows": [{"token": T1, "symbol": "SAMPLE1", "mentions_before_entry": 4},
                            {"token": None, "symbol": None}]},
        "before_bonding": {"n": 3000, "auc": 0.61, "top1_precision": 0.22, "top5_precision": 0.15,
                           "base_rate": 0.08, "text": "Before bonding the signal is weak.",
                           "signals": ["buyers in the first hour", None]},
        "wallets": [
            {"wallet": W1, "first_buyer_in": 14, "x2": 6, "dead": 5, "tracked": True,
             "recent": [{"symbol": "SAMPLE1", "pool": P1, "ts": ts, "x": 3.2}, {"symbol": None}],
             "text": "First buyer in 14 graduated tokens in 60 days."},
            {"wallet": "not-an-address", "first_buyer_in": 3},
            {"wallet": W2, "first_buyer_in": None, "x2": None, "dead": float("nan"), "tracked": None,
             "recent": None, "text": None},
        ],
        "winners": [
            {"slug": "sample1", "token": T1, "pool": P1, "name": EVIL, "symbol": "SAMPLE1", "launchpad": "pump.fun",
             "graduated_ts": ts - 5 * 86400, "fdv_grad": 69000,
             "entry": {"kind": "tool", "ts": ts - 5 * 86400 + 1800, "mcap": 250000, "price": 0.00025,
                       "source": "rule", "rule_id": "r1"},
             "top": {"ts": ts - 4 * 86400, "x_from_entry": 7.5, "mcap": 1875000},
             "after": {"h24_x": 0.8, "d7_x": 2.1, "now_x": 0.4},
             "why": ["Fresh wallets kept buying in the first hour.", None],
             "spot_next": ["Market value above $250k 30 min after bonding."],
             "timeline": [{"ts": ts - 5 * 86400, "kind": "bonding", "text": "Graduated on pump.fun"},
                          {"ts": ts - 4 * 86400, "kind": "top", "text": "Top at 7.5× the entry"},
                          {"ts": None, "kind": "x", "text": None}],
             "first_buyers": [{"wallet": W1, "ts": ts - 5 * 86400 + 30, "prior": {"n": 14, "x2": 6, "dead": 5},
                               "tracked": True}, {"wallet": "bad", "ts": 1}],
             "tracked_wallets": [{"wallet": W3, "ts": ts - 5 * 86400 + 600, "side": "buy", "sol": 1.5}],
             "calls": [{"handle": "@sample_caller", "ts": ts - 5 * 86400 + 3600, "mcap": 400000}],
             "mentions": [{"ts": ts - 5 * 86400, "n": 3}, {"ts": None, "n": 1}],
             "dex": {"paid_profile_ts": ts - 5 * 86400 + 900, "website": "https://sample.invalid", "x": "sample_x",
                     "telegram": None, "boosts": 2, "as_of": ts + 9 * 86400},
             "creator": {"wallet": CR, "launched": 7, "died": 5, "crashed": 2, "period": "60 days"},
             "holders": {"top10_share": 0.31, "n": 1520, "note": None},
             "lookalikes": [{"symbol": "SAMPLE2", "pool": P2, "why_similar": "same first-hour buyers",
                             "outcome": "died in 6 hours"}]},
            {"slug": "sample3", "symbol": "SAMPLE3", "name": "Sample three", "entry": {"kind": "tool", "ts": None},
             "top": {"x_from_entry": 3.0}, "after": {"h24_x": None, "d7_x": 1.1}},
            {"slug": "Bad Slug!", "symbol": "SAMPLE4"},
            {"slug": "sample5", "symbol": None, "name": None, "entry": None, "top": None, "after": None,
             "why": None, "timeline": None, "first_buyers": None, "dex": None, "creator": None, "holders": None},
        ],
        "collecting": [{"what": "DexScreener snapshots", "since_ts": ts + 9 * 86400,
                        "text": "DexScreener snapshots 30 min and 2 h after bonding"}, {"what": None}],
    }


def main(html):
    body = html.split("<main", 1)[1].split("</main>", 1)[0]
    return re.sub(r"(?s)<style>.*?</style>", "", body)


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", main(html)))


SUBS = [(key, lang) for key in ("what", "winners", "wallets", "coingecko") for lang in ("en", "hr")]


class Pages(unittest.TestCase):
    def setUp(self):
        self.d = fixture()
        self.load = mock.patch.object(K, "load", return_value=self.d)
        self.load.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "none", "survival.db"),
                                                "LONGTAIL_DIR": os.path.join(self.tmp.name, "none")})
        self.env.start()
        os.environ.pop("HACKATHON_MENU", None)

    def tearDown(self):
        self.env.stop()
        self.load.stop()
        self.tmp.cleanup()

    def routes(self):
        out = [K.SUB[k][0 if lang == "en" else 1] for k, lang in SUBS]
        return out + ["/hackathon/winners/sample1", "/hr/hackathon/pobjednici/sample1", "/hackathon/winners/sample3",
                      "/hackathon/winners/sample5"]

    def test_every_route_answers_in_both_languages(self):
        for path in self.routes():
            code, body, ctype = K.route(path)
            self.assertEqual((code, ctype), (200, "text/html"), path)
            html = body.decode()
            self.assertIn('<meta name=robots content="noindex,nofollow">', html, path)
            self.assertNotIn('content="noindex,follow"', html, path)
            self.assertIn("<nav class=hkbar", html, path)
            self.assertEqual(html.count(" aria-current=page>"), 1, path)
            self.assertIn("<html lang=hr>" if path.startswith("/hr/") else "<html lang=en>", html, path)
        for path in ("/hackathon/winners/nope", "/hr/hackathon/pobjednici/nope", "/hackathon/winners/Bad%20Slug",
                     "/hackathon/nothing", "/hr/hackathon/x/y", "/hackathon/winners/"):
            code, body, _ct = K.route(path)
            self.assertEqual(code, 404, path)
            self.assertIn('content="noindex,nofollow"', body.decode(), path)
        self.assertIsNone(K.route("/hackathon"))            # ui/hackathon renders the overview
        self.assertIsNone(K.route("/graduation-survival"))

    def test_no_none_or_nan_anywhere(self):
        pages = [K.route(p)[1].decode() for p in self.routes()]
        pages += [H.page(lang) for lang in ("en", "hr")]
        for html in pages:
            t = text(html)
            self.assertNotRegex(t, r"\bNone\b|\bnan\b|\bNaN\b|\bnull\b|\binf\b")

    def test_what_to_do_shows_boxes_rules_and_honesty(self):
        html = K.route("/hackathon/what-to-do")[1].decode()
        body = main(html)
        self.assertEqual(body.count("<div class=hk-box>"), 3)      # the box without title and lines is left out
        self.assertIn("Not financial advice", body)
        self.assertIn("Rule combinations measured: 48", text(html))
        self.assertIn("31% (28–34%)", body)                         # rate with its interval
        self.assertIn("18% (n = 5,000)", body)                       # base rate with n
        self.assertIn("0.71× · 0.42×", body)                         # price 24 h and 7 d after entry
        self.assertIn("1.8× · 3.4×", body)                           # entry to top, median and p75
        self.assertLess(body.index("30 min after bonding"), body.index("<td>no</td>"))   # the held rule first
        self.assertIn("<tr id=rule-r1>", body)
        self.assertIn('<a href=#rule-r1>The rule behind it (1) ↓</a>', body)   # the box links its rule's row
        self.assertEqual(body.count("<a href=#rule-"), 1)            # only ids that exist
        self.assertNotRegex(text(html), r"\b[Bb]uy\b")              # never "buy"
        self.assertRegex(text(html), r"Computed \d{4}-\d\d-\d\d \d\d:\d\d UTC\.")   # when the cache was computed
        self.assertIn("Izračunato ", text(K.route("/hr/hackathon/sto-sada")[1].decode()))
        hr = K.route("/hr/hackathon/sto-sada")[1].decode()
        self.assertIn("Izmjerenih kombinacija pravila: 48", text(hr))
        self.assertIn("31 % (28–34 %)", main(hr))
        self.assertIn("Not financial advice", hr)

    def test_winner_cards_always_carry_24h_and_7d(self):
        body = html_lib.unescape(main(K.route("/hackathon/winners")[1].decode()))
        cards = re.findall(r"<div class=hkp-card>.*?</div>", body)
        self.assertEqual(len(cards), 4)                              # "Bad Slug!" opens /hackathon/winners/badslug
        for c in cards:
            self.assertIn("24 h after entry", c)
            self.assertIn("7 d after entry", c)
        self.assertIn("tool's recommendation, recorded", cards[0])  # recorded with its time
        self.assertIn("rule entry", cards[1])                       # "tool" without a time is a rule entry
        self.assertNotIn("tool's recommendation", cards[1])
        self.assertIn('href="/hackathon/winners/sample1"', body)
        self.assertIn('href="/hackathon/winners/badslug"', body)     # 9.12. (review): only its plain letters
        self.assertNotIn("/hackathon/winners/Bad", body)

    def test_winner_page_facts_wallets_and_labels(self):
        html = K.route("/hackathon/winners/sample1")[1].decode()
        body = main(html)
        for a in (W1, W3, CR, T1):
            self.assertIn(a, body)
        self.assertIn(f'href="https://solscan.io/account/{W1}"', body)
        self.assertIn(f'href="https://solscan.io/account/{CR}"', body)
        self.assertNotIn("account/bad", body)
        self.assertIn("7.5×", body)
        self.assertIn("24 h after entry: 0.80×", body)
        self.assertIn("7 d after entry: 2.1×", body)
        self.assertIn("Paid DexScreener profile ordered", body)
        self.assertIn("Links as seen today", body)
        self.assertNotIn('href="https://sample.invalid"', body)       # the token's own links are text, not links
        self.assertIn("Launched 7 tokens (60 days): 5 died, 2 crashed fast.", text(html))
        self.assertIn("@sample_caller", body)
        self.assertIn("SAMPLE2", body)
        for word in ("scammer", "insider", "scam", "fraud"):
            self.assertNotIn(word, text(html).lower())

    def test_escaping_of_token_names(self):
        for path in ("/hackathon/winners/sample1", "/hackathon/winners", "/hr/hackathon/pobjednici/sample1"):
            html = K.route(path)[1].decode()
            self.assertNotIn("</script><script>alert(1)", html, path)
            self.assertNotIn("<b>", main(html).replace("<b>Hackathon", ""), path)
            self.assertEqual(html.count("<script>alert"), 0, path)
        html = K.route("/hackathon/winners/sample1")[1].decode()
        self.assertIn("Evil&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;&quot;q&#x27;&lt;b&gt;", html)
        title = re.search(r"<title>(.*?)</title>", html).group(1)
        self.assertNotIn("<", title)

    def test_wallets_page(self):
        for lang, path in (("en", "/hackathon/wallets"), ("hr", "/hr/hackathon/novcanici")):
            body = main(K.route(path)[1].decode())
            self.assertIn(f'href="https://solscan.io/account/{W1}"', body)
            self.assertIn(W2, body)
            self.assertNotIn("not-an-address", body)
            self.assertIn("SAMPLE1", body)
            self.assertIn(f"?pool={P1}", body)
            self.assertIn("Not financial advice", body)

    def test_wallets_page_says_how_to_read_a_wallet_in_many_graduations(self):
        # 14.12. (second round): one wallet is among the first buyers of 9,294 of 13,649 graduations; one neutral
        # sentence in the introduction, no label and no new number
        want = {"en": "A wallet among the first buyers of a large share of all graduations buys much of what graduates, "
                      "so its record says more about the average graduation of the same period than about choosing well.",
                "hr": "Novčanik koji je među prvim kupcima velikog dijela svih bondanja kupuje mnogo od onoga što bonda, "
                      "pa njegov rezultat više govori o prosječnom bondanju istog razdoblja nego o dobrom odabiru."}
        for lang, path in (("en", "/hackathon/wallets"), ("hr", "/hr/hackathon/novcanici")):
            html = K.route(path)[1].decode()
            intro = html.split("<section class=ph1>", 1)[1].split("</section>", 1)[0]
            self.assertIn(f"<p class=hk-note>{html_lib.escape(want[lang], quote=True)}</p>", intro)
            self.assertNotRegex(want[lang], r"\d")

    def test_coingecko_page_lists_the_pages(self):
        for lang, path in (("en", "/hackathon/coingecko"), ("hr", "/hr/hackathon/coingecko")):
            body = main(K.route(path)[1].decode())
            for href, *_x in K.CG_PAGES[lang]:
                self.assertIn(f'href="{href}"', body)
            self.assertIn("id=coingecko", body)                      # the calls table of the judges' page

    def test_overview_blocks_in_order_and_without_addresses(self):
        for lang in ("en", "hr"):
            html = H.page(lang)
            body = main(html)
            self.assertIsNone(B58.search(body), lang)                # no address on /hackathon itself
            ids = ["id=finding", "id=hk-try", "id=winners", "id=numbers", "id=coingecko", "id=readme"]
            pos = [body.find(x) for x in ids]
            self.assertTrue(all(p >= 0 for p in pos), list(zip(ids, pos)))
            self.assertEqual(pos, sorted(pos), lang)
            self.assertLess(body.index("<nav class=hkbar"), body.index("<h1>"))
            self.assertIn('aria-current=page><strong>' + ("Overview" if lang == "en" else "Pregled") + "</strong>", body)
            self.assertIn(f'href="{K.SUB["what"][0 if lang == "en" else 1]}"', body)
            self.assertIn(f'href="{K.SUB["winners"][0 if lang == "en" else 1]}"', body)
            self.assertEqual(body.count("<div class=hkp-card>"), 2)  # the teaser: winners with a page and a top
            self.assertIn(".hk-box{", html)                          # the boxes are styled here too
            self.assertIn("31%" if lang == "en" else "31%", body)
            self.assertIn('<meta name=robots content="noindex,nofollow">', html)
            self.assertNotIn("</script><script>alert(1)", html)

    def test_bar_links_and_highlight(self):
        for lang in ("en", "hr"):
            b = hkbar.bar(lang, "wallets")
            hrefs = re.findall(r'href="([^"]+)"', b)
            self.assertEqual(len(hrefs), 8)
            self.assertEqual(hrefs[0], H.PATHS[lang])
            self.assertIn(H.TRACKER[lang], hrefs)
            self.assertEqual(hrefs[-1], H.PATHS[lang] + "#readme")
            self.assertEqual(b.count(" aria-current=page>"), 1)
            self.assertIn("flex-wrap:wrap", b)
            # 9.12. evening (owner: the links did not look like links to other pages): a heading that says each card
            # opens its own page, a note under every page name, an arrow on the others and "you are here" on this one
            self.assertIn("Each card opens its own page" if lang == "en" else "Svaka kartica otvara svoju stranicu", b)
            self.assertEqual(b.count("<small>"), 8)
            self.assertEqual(b.count("<i aria-hidden=true>\u2192</i>"), 7)
            self.assertIn("You are here" if lang == "en" else "Ovdje ste", b)
            self.assertIn("grid-template-columns:1fr 1fr", b)                   # two columns on phones


class LaneAShapes(unittest.TestCase):
    """9.12. (review): the shapes lane HK-ANALIZA really writes: rule ids with dots and "+", a tool entry with its
    recorded time, the creator's period as {from, to, n}, DexScreener orders not read, a wallet's recent peak, a winner
    whose symbol is not ASCII."""

    RID = "mcap_250k.pump.fun.calls1+good_caller+creator_dead.x2_before_half"

    def setUp(self):
        d = fixture()
        d["rules"][0]["id"] = self.RID
        d["boxes"][0]["rule_ids"] = [self.RID]
        w = d["winners"][0]
        ts = w["entry"]["ts"]
        w["entry"].update(ts=ts + 240, recorded_ts=ts, recorded_mcap=240000)
        w["creator"] = {"wallet": None, "launched": 4, "died": 3, "crashed": 1,
                        "period": {"from": 1764000000 - 40 * 86400, "to": 1764000000 - 5 * 86400, "n": 6}}
        w["dex"] = {"paid_profile_ts": None, "paid": [], "website": None, "x": None, "telegram": None, "boosts": None,
                    "as_of": None, "orders_read": False}
        d["winners"].append({"slug": "狗狗-smplpo", "symbol": "狗狗", "name": "狗狗 / SOL", "pool": P3,
                             "entry": {"kind": "rule", "ts": 1764000000}, "top": {"x_from_entry": 5.0},
                             "after": {"h24_x": 1.2, "d7_x": 0.3}})
        self.d = d
        self.load = mock.patch.object(K, "load", return_value=d)
        self.load.start()

    def tearDown(self):
        self.load.stop()

    def test_boxes_link_rules_whose_ids_have_dots(self):
        body = main(K.route("/hackathon/what-to-do")[1].decode())
        row = re.search(r"<tr id=(rule-[^ >]+)><td>30 min after bonding", body)
        self.assertTrue(row, "the held rule's row has no id")
        self.assertIn(f"<a href=#{row.group(1)}>", body)
        self.assertEqual(len(re.findall(r"<tr id=rule-", body)), len(set(re.findall(r"<tr id=(rule-[^ >]+)", body))))

    def test_tool_recommendation_shows_the_recorded_time(self):
        rec = K._stamp(self.d["winners"][0]["entry"]["recorded_ts"])
        later = K._stamp(self.d["winners"][0]["entry"]["ts"])
        for path in ("/hackathon/winners", "/hackathon/winners/sample1"):
            body = html_lib.unescape(main(K.route(path)[1].decode()))
            self.assertIn(f"tool's recommendation, recorded {rec} UTC", body, path)
            self.assertNotIn(f"recorded {later}", body, path)

    def test_creator_record_with_its_period_without_an_address(self):
        t = text(K.route("/hackathon/winners/sample1")[1].decode())
        self.assertIn("4", t)
        self.assertRegex(t, r"Creator")
        self.assertIn(K._date(self.d["winners"][0]["creator"]["period"]["from"], "en"), t)
        self.assertIn(K._date(self.d["winners"][0]["creator"]["period"]["to"], "en"), t)
        self.assertNotIn("account/None", t)
        hr = text(K.route("/hr/hackathon/pobjednici/sample1")[1].decode())
        self.assertIn("Sva bondanja ovog kreatora u našim podacima: 6, od ", hr)
        self.assertNotIn("..", hr)

    def test_dex_orders_not_read_claim_nothing(self):
        t = text(K.route("/hackathon/winners/sample1")[1].decode())
        self.assertNotIn("No paid DexScreener profile seen", t)
        d = self.d["winners"][0]
        d["dex"] = {"paid_profile_ts": None, "paid": [{"ts": 1764000000, "kind": "boost", "before_entry": False}],
                    "orders_read": True}
        t = text(K.route("/hackathon/winners/sample1")[1].decode())
        self.assertIn("boost", t)
        self.assertIn(K._stamp(1764000000), t)

    def test_wallet_recent_tokens_carry_no_bare_multiple(self):
        body = main(K.route("/hackathon/wallets")[1].decode())
        self.assertIn("SAMPLE1", body)
        self.assertNotIn("3.2×", body)       # a peak without the price 24 h and 7 d after an entry is not shown

    def test_a_winner_with_a_non_ascii_symbol_still_has_a_page(self):
        body = main(K.route("/hackathon/winners")[1].decode())
        self.assertIn("狗狗", body)
        hrefs = re.findall(r'href="(/hackathon/winners/[^"]+)"', body)
        self.assertEqual(len(hrefs), 5, hrefs)
        self.assertEqual(hrefs[-1], "/hackathon/winners/smplpo")
        self.d["winners"].append(dict(self.d["winners"][-1], symbol="SECOND"))   # the same slug twice: one card
        self.assertEqual(len(re.findall(r'href="/hackathon/winners/smplpo"',
                                        main(K.route("/hackathon/winners")[1].decode()))), 1)
        for h in hrefs:
            self.assertTrue(re.fullmatch(r"/hackathon/winners/[a-z0-9][a-z0-9-]*", h), h)
            self.assertEqual(K.route(h)[0], 200, h)
        self.assertIn("狗狗", main(K.route(hrefs[-1])[1].decode()))

    def test_a_rule_entry_names_its_rule_and_links_it(self):
        """9.12. (second review): a judge reading "rule entry" on a winner page could not tell which rule. Lane
        HK-ANALIZA sends entry.rule_id and entry.source (the entry's label); the facts name it and link the rule's row
        on "What to do now" when the rule is in the table (a fallback id like "mcap_250k.all.base" is not)."""
        w = self.d["winners"][1]                                       # sample3
        w["entry"] = {"kind": "rule", "ts": 1764000000, "mcap": 250000, "rule_id": self.RID,
                      "source": "that first reached 250k $ market cap"}
        for lang, path, what in (("en", "/hackathon/winners/sample3", "/hackathon/what-to-do"),
                                 ("hr", "/hr/hackathon/pobjednici/sample3", "/hr/hackathon/sto-sada")):
            body = main(K.route(path)[1].decode())
            self.assertIn(f'href="{what}#rule-{self.RID}"', body, lang)
            self.assertIn("30 min after bonding", body, lang)            # the rule's own entry label first
            self.assertNotIn("tool's recommendation", body)
        self.assertIn("rule entry: 30 min after bonding", text(K.route("/hackathon/winners/sample3")[1].decode()))
        w["entry"]["source"] = "rule entry"                              # lane A's SAMPLE: a kind, not a label
        self.assertNotIn("rule entry: rule entry", text(K.route("/hackathon/winners/sample3")[1].decode()))
        w["entry"]["source"] = "that first reached 250k $ market cap"
        w["entry"]["rule_id"] = "mcap_250k.all.base"                    # the fallback: named, not linked
        html = K.route("/hackathon/winners/sample3")[1].decode()
        self.assertNotIn("#rule-", main(html))
        self.assertIn("rule entry: tokens that first reached 250k $ market cap", text(html))

    def test_judge_readability(self):
        """9.12. (second review): what a judge reading the pages for the first time could not tell."""
        self.d["rules"][0]["entry"]["label"] = "that first reached 250k $ market cap"   # lane A's label, a fragment
        what = main(K.route("/hackathon/what-to-do")[1].decode())
        self.assertIn(f"<tr id=rule-{self.RID}><td>Tokens that first reached 250k $ market cap", what)
        for path, want in (("/hackathon/wallets", "Followed by MemeSonar"), ("/hr/hackathon/novcanici",
                                                                           "Prati ga MemeSonar"),
                           ("/hackathon/winners/sample1", "Followed by MemeSonar")):
            self.assertIn(want, text(K.route(path)[1].decode()), path)
            self.assertNotIn(">Tracked<", K.route(path)[1].decode(), path)
        note = "Analiza piše svoje rečenice na engleskom"   # 9.12. (integration): translated here where it can be
        for path in ("/hr/hackathon/sto-sada", "/hr/hackathon/pobjednici", "/hr/hackathon/novcanici",
                     "/hr/hackathon/pobjednici/sample1"):
            self.assertIn(note, text(K.route(path)[1].decode()), path)  # lane A writes them in English
        self.assertNotIn(note, text(K.route("/hr/hackathon/coingecko")[1].decode()))

    def test_no_rule_measured_yet_is_not_called_a_finding(self):
        """9.12. (second review): lane HK-ANALIZA's empty answer (no graduations yet: rules [], tried 0) made the
        overview say "No rule held on the newest data yet", as if rules had been measured and failed."""
        empty = {"v": 1, "computed": 1764000000, "window": {"from": None, "to": None, "n_graduations": 0},
                 "method": ["The tracker has no graduations with a price path yet."], "tried": 0, "rules": [],
                 "boxes": [{"kind": "wait", "title": "Being measured", "lines": ["No graduations yet."]}],
                 "winners": [], "wallets": []}
        for lang, want, nope in (("en", "Being measured, back soon.", "No rule held"),
                                 ("hr", "Mjeri se, vraćamo se uskoro.", "Nijedno pravilo")):
            body = text("<main>" + K.overview_finding(lang, empty) + "</main>")
            self.assertIn(want, body)
            self.assertNotIn(nope, body)
            self.assertIn("No graduations yet.", body)                  # the box still says why
        for r in self.d["rules"]:                                        # rules measured, none held: said so
            r["held"] = False
        self.assertIn("No rule held", text("<main>" + K.overview_finding("en", self.d) + "</main>"))

    def test_croatian_to_the_top_in_the_genitive(self):
        """9.12. (second review): the HR card read "od ulaz po pravilu do vrha" / "od preporuka alata do vrha"; the
        owner's words are "od preporuke alata (ili ulaza po pravilu) do vrha"."""
        body = text(K.route("/hr/hackathon/pobjednici")[1].decode())
        self.assertIn("od preporuke alata do vrha", body)               # sample1: a recorded recommendation
        self.assertIn("od ulaza po pravilu do vrha", body)
        self.assertNotIn("od ulaz po", body)
        self.assertNotIn("od preporuka", body)
        en = text(K.route("/hackathon/winners")[1].decode())
        self.assertIn("from the tool's recommendation to the top", html_lib.unescape(en))
        self.assertIn("from the rule entry to the top", en)

    def test_absurd_timestamps_cost_no_block(self):
        self.d["computed"] = 1e300
        self.d["winners"][0]["top"]["ts"] = 1e300
        with mock.patch("builtins.print") as log:
            what = main(K.route("/hackathon/what-to-do")[1].decode())
            win = main(K.route("/hackathon/winners/sample1")[1].decode())
        self.assertIn("<div class=hk-box>", what)
        self.assertIn("id=facts", win)
        self.assertFalse(log.called, log.call_args_list)

    def test_rules_for_all_launchpads_say_so(self):
        self.d["rules"][0]["launchpad"] = "all"
        self.assertIn("30 min after bonding (all launchpads)", text(K.route("/hackathon/what-to-do")[1].decode()))
        self.assertIn("30 min after bonding (svi launchpadi)", text(K.route("/hr/hackathon/sto-sada")[1].decode()))


class NoCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DIR": os.path.join(self.tmp.name, "lt"),
                                                "LONGTAIL_DB": os.path.join(self.tmp.name, "lt", "survival.db")})
        self.env.start()
        K._memo.update(key=None, d=None, json=None)

    def tearDown(self):
        self.env.stop()
        K._memo.update(key=None, d=None, json=None)
        self.tmp.cleanup()

    def test_being_measured_everywhere(self):
        self.assertIsNone(K.load())
        for key, lang in SUBS:
            code, body, _ct = K.route(K.SUB[key][0 if lang == "en" else 1])
            self.assertEqual(code, 200)
            if key != "coingecko":
                want = "Being measured, back soon." if lang == "en" else "Mjeri se, vraćamo se uskoro."
                self.assertIn(want, body.decode(), (key, lang))
        # 9.12. (integration): before the first analysis a winner's address cannot be told apart from an unknown one,
        # so it is "being measured" (200, noindex, nofollow, the Winners item current), not a 404; a malformed slug or
        # an unknown subpath stays a 404
        for path, want in (("/hackathon/winners/sample1", "Being measured, back soon."),
                           ("/hr/hackathon/pobjednici/sample1", "Mjeri se, vraćamo se uskoro.")):
            code, body, _ct = K.route(path)
            self.assertEqual(code, 200, path)
            self.assertIn(want, body.decode(), path)
            self.assertIn('content="noindex,nofollow"', body.decode(), path)
            cur = K.SUB["winners"][0 if path.startswith("/hackathon") else 1]
            self.assertIn(f'href="{cur}" aria-current=page', body.decode(), path)
        self.assertEqual(K.route("/hackathon/winners/Bad_Slug")[0], 404)
        self.assertEqual(K.route("/hackathon/nope")[0], 404)
        for lang, want in (("en", "Being measured, back soon."), ("hr", "Mjeri se, vraćamo se uskoro.")):
            body = main(H.page(lang))
            self.assertEqual(body.count(want), 2, lang)              # the finding and the winners
        code, body, ctype = K.route(K.JSON_PATH)
        self.assertEqual((code, ctype), (404, "application/json"))
        self.assertEqual(json.loads(body), {"error": "not computed yet"})
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "lt")))   # reading creates nothing

    def test_cache_file_is_read_and_served(self):
        os.makedirs(os.path.join(self.tmp.name, "lt"))
        path = K.cache_path()
        d = fixture()
        d["winners"][0]["name"] = "Plain"
        d["rules"][1]["rate"] = None                                 # JSON has no nan
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
        with mock.patch.dict(sys.modules, {"longtail.hkanaliza": None}):   # before lane HK-ANALIZA: read directly
            self.assertEqual(K.load()["tried"], 48)
            code, body, ctype = K.route(K.JSON_PATH)
            self.assertEqual((code, ctype), (200, "application/json"))
            self.assertEqual(json.loads(body)["tried"], 48)
            self.assertEqual(K.route("/hackathon/winners/sample1")[0], 200)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(d, v=2), f)                               # another version: not read
        os.utime(path, ns=(1, 1))
        with mock.patch.dict(sys.modules, {"longtail.hkanaliza": None}):
            self.assertIsNone(K.load())
        with open(path, "w", encoding="utf-8") as f:
            f.write("{broken")
        os.utime(path, ns=(2, 2))
        with mock.patch.dict(sys.modules, {"longtail.hkanaliza": None}):
            self.assertIsNone(K.load())

    def test_lane_a_reader_is_used_when_present(self):
        import types
        mod = types.ModuleType("longtail.hkanaliza")
        mod.read_cache = lambda path=None: {"v": 1, "tried": 7}
        os.makedirs(os.path.join(self.tmp.name, "lt"))
        with open(K.cache_path(), "w", encoding="utf-8") as f:
            f.write("{}")
        with mock.patch.dict(sys.modules, {"longtail.hkanaliza": mod}):
            self.assertEqual(K.load(), {"v": 1, "tried": 7})
            mod.read_cache = lambda path=None: (_ for _ in ()).throw(OSError("x"))
            K._memo.update(key=None)
            self.assertIsNone(K.load())                              # a broken reader is "being measured"

    def test_any_shape_renders(self):
        bad = {"v": 1, "window": [], "method": "x", "inventory": {}, "tried": "many", "rules": [None, 1, "x", {}],
               "boxes": "x", "social": [], "before_bonding": 3, "wallets": {}, "collecting": None,
               "winners": [None, {"slug": "ok", "entry": "x", "top": [], "after": 1, "why": "x", "timeline": [1],
                                  "first_buyers": [None], "dex": [], "creator": "x", "holders": [], "lookalikes": 5,
                                  "calls": [{"handle": None}], "mentions": "x"}]}
        with mock.patch.object(K, "load", return_value=bad):
            for path in ["/hackathon/what-to-do", "/hackathon/winners", "/hackathon/winners/ok", "/hackathon/wallets"]:
                code, body, _ct = K.route(path)
                self.assertEqual(code, 200, path)
                self.assertNotRegex(text(body.decode()), r"\bNone\b|\bnan\b")
            for lang in ("en", "hr"):
                self.assertIn("<h1>", H.page(lang))


class Elsewhere(unittest.TestCase):
    """The bar on the tracker and the check, the menu, the banner, and no address outside the cluster."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "none", "survival.db"),
                                                "LONGTAIL_DIR": os.path.join(self.tmp.name, "none"),
                                                "KOL_DB": os.path.join(self.tmp.name, "kol.db")})
        self.env.start()
        os.environ.pop("HACKATHON_MENU", None)
        self.load = mock.patch.object(K, "load", return_value=fixture())
        self.load.start()

    def tearDown(self):
        self.load.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_bar_on_tracker_and_check(self):
        from ui import longtailpub, ltcheck
        longtailpub.drop_cache()
        for lang in ("en", "hr"):
            tr = longtailpub.survival_page(lang)
            self.assertIn("<nav class=hkbar", tr)
            self.assertIn(f'href="{H.TRACKER[lang]}" aria-current=page', tr)
            code, body = ltcheck.handle("GET", ltcheck.PATHS[lang], {}, None, "127.0.0.1", "UA", lang)
            html = body.decode()
            self.assertEqual(code, 200)
            self.assertIn(f'href="{ltcheck.PATHS[lang]}" aria-current=page', html)

    def test_check_page_says_not_financial_advice(self):
        """9.12. (second review): the check shows how similar graduations fared (percentages); owner, 9.12.: on the
        check page too, always with "Not financial advice"."""
        from ui import ltcheck
        for lang, want in (("en", "Not financial advice"), ("hr", "Nije financijski savjet")):
            code, body = ltcheck.handle("GET", ltcheck.PATHS[lang], {}, None, "127.0.0.1", "UA", lang)
            self.assertEqual(code, 200)
            self.assertIn(want, text(body.decode()))

    def test_menu_starts_with_the_hackathon_group(self):
        from ui import sitenav
        for lang in ("en", "hr"):
            m = sitenav.menu(lang)
            self.assertEqual(m[0][0], "hackathon")
            self.assertEqual(m[0][2], H.PATHS[lang])
            flat = [h for _k, _l, _h, _d, rows in m for h, _n, _x in rows]
            self.assertEqual(len(flat), len(set(flat)))              # the tracker and Hackathon only once
            self.assertIn(H.TRACKER[lang], [h for h, _n, _x in m[0][4]])
            foot = re.findall(r"href=([^ >]+)", sitenav.footer(lang))
            self.assertEqual(foot[0], H.PATHS[lang])
            self.assertEqual(len(foot), 7)
            self.assertNotIn(H.TRACKER[lang], foot)
            self.assertTrue(sitenav.mobile(lang).index(H.PATHS[lang]) < sitenav.mobile(lang).index("/blog"))
        with mock.patch.object(H, "MENU", False):
            for lang in ("en", "hr"):
                self.assertNotEqual(sitenav.menu(lang)[0][0], "hackathon")
                self.assertNotIn(H.PATHS[lang], sitenav.footer(lang) + sitenav.mobile(lang))

    def test_tablet_top_bar_switches_to_the_phone_menu_while_the_group_is_on(self):
        """9.12. (second review): with the fifth group the desktop bar needs about 860 px; from 761 to about 860 px
        (iPad portrait) its labels wrapped and Pricing was pushed off the screen (measured in headless Chrome). While
        the Hackathon group is there, the phone menu (☰) is used up to 960 px."""
        from ui import sitenav
        for lang in ("en", "hr"):
            self.assertEqual(sitenav.nav(lang).count("'dd hm hkdd'"), 1)
        css = sitenav.CSS.replace("\n", "")
        m = re.search(r"@media\(max-width:(\d+)px\)\{([^@]*?\.hkdd[^@]*)\}", css)
        self.assertTrue(m, "no rule for the bar with the Hackathon group")
        self.assertGreaterEqual(int(m.group(1)), 900)
        self.assertIn(".mnav{display:block}", m.group(2))
        self.assertIn(".hm{display:none}", m.group(2))
        with mock.patch.object(H, "MENU", False):
            for lang in ("en", "hr"):
                self.assertNotIn("hkdd", sitenav.nav(lang))

    def test_home_banner_only_while_the_menu_is_on_and_no_address(self):
        from ui import landing
        for lang, want in (("en", "Long Tail hackathon: for judges →"), ("hr", "Long Tail hackathon: za suce →")):
            html = landing.page_html({}, lang=lang)
            self.assertIn(want, html)
            self.assertIn(f"href={H.PATHS[lang]} ", html)
            for a in (W1, W2, W3, CR, T1, P1):
                self.assertNotIn(a, html)
            with mock.patch.object(H, "MENU", False):
                self.assertNotIn("ns-hk", landing.page_html({}, lang=lang))

    def test_no_cluster_address_on_a_coin_page(self):
        from ui import public
        for path in ("/coin/sample1", "/hr/coin/sample1", "/solana-meme-coins"):
            r = public.route(path)
            html = r[1].decode("utf-8", "replace") if r else ""
            for a in (W1, W2, W3, CR, T1, P1):
                self.assertNotIn(a, html, path)


class Server(unittest.TestCase):
    """Through run_ui: status, X-Robots-Tag noindex, nofollow, the JSON route and the public path rule."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"LONGTAIL_DIR": os.path.join(cls.tmp.name, "lt"),
                                               "LONGTAIL_DB": os.path.join(cls.tmp.name, "lt", "survival.db")})
        cls.env.start()
        os.environ.setdefault("DB_DIR", cls.tmp.name)
        import run_ui
        cls.run_ui = run_ui
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.env.stop()
        cls.tmp.cleanup()

    def _get(self, path, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=60)
        c.request(method, path)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data.decode("utf-8", "replace")

    def test_routes_headers_and_json(self):
        with mock.patch.object(K, "load", return_value=fixture()):
            for path in ["/hackathon", "/hr/hackathon"] + [K.SUB[k][i] for k in K.SUB for i in (0, 1)] + \
                    ["/hackathon/winners/sample1", "/hr/hackathon/pobjednici/sample1"]:
                st, hd, html = self._get(path)
                self.assertEqual(st, 200, path)
                self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow", path)
                self.assertIn('content="noindex,nofollow"', html, path)
                self.assertTrue(self.run_ui.PUBLIC_PATH.match(path), path)
                st, _hd, body = self._get(path, "HEAD")
                self.assertEqual((st, body), (200, ""), path)
            st, hd, body = self._get("/hackathon/winners/nope")
            self.assertEqual((st, hd.get("X-Robots-Tag")), (404, "noindex, nofollow"))
        st, hd, body = self._get(K.JSON_PATH)
        self.assertEqual(st, 404)
        self.assertTrue(hd.get("Content-Type", "").startswith("application/json"))
        self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")
        self.assertIn("error", json.loads(body))
        d = fixture()
        d["rules"][1]["rate"] = None
        with mock.patch.object(K, "load", return_value=d):
            K._memo.update(json=None)
            st, hd, body = self._get(K.JSON_PATH)
            self.assertEqual(st, 200)
            self.assertEqual(json.loads(body)["tried"], 48)
            self.assertEqual(hd.get("X-Robots-Tag"), "noindex, nofollow")

    def test_a_broken_cluster_module_costs_only_its_own_pages(self):
        """9.12. (review): run_ui imports ui/hkpages only for the cluster's own paths."""
        import ui
        saved = getattr(ui, "hkpages", None)
        try:
            if saved is not None:
                del ui.hkpages
            with mock.patch.dict(sys.modules, {"ui.hkpages": None}):   # every import of it fails
                st, _hd, _b = self._get("/graduation-survival/sample.tsv")
                self.assertIn(st, (200, 404, 503))                       # answered, not a dropped connection
                st, hd, _b = self._get("/hackathon/what-to-do")
                self.assertEqual((st, hd.get("X-Robots-Tag")), (404, "noindex, nofollow"))
                st, hd, html = self._get("/hackathon")
                self.assertEqual(st, 200)
                self.assertIn('content="noindex,nofollow"', html)
        finally:
            if saved is not None:
                ui.hkpages = saved

    def test_not_in_sitemap(self):
        from ui import public
        public.drop_caches()
        sm = public.route("/sitemap.xml")[1].decode()
        self.assertNotIn("hackathon", sm)
        self.assertNotIn("hackathon", public.route("/robots.txt")[1].decode())


def _plain(h):
    return html_lib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)))


class JudgeRead(unittest.TestCase):
    """9.12. (integration, judge read of the pages rendered from lane A's real output)."""

    def test_collecting_names_what_is_collected(self):
        """The list showed only lane A's text ("Collected for every new graduation from ...") and never what."""
        d = fixture()
        d["collecting"] = [{"what": "Paid DexScreener orders of past graduations", "since_ts": 1764000000,
                            "text": "Read for 12,000 tokens so far."}]
        h = K.collecting_html("en", d)
        self.assertIn("Paid DexScreener orders of past graduations", h)
        self.assertIn("Read for 12,000 tokens so far.", h)

    def test_mentions_table_says_it_lists_the_winners_and_links_them(self):
        d = fixture()
        d["social"]["rows"] = [{"token": T1, "symbol": "SAMPLE1", "slug": "sample1", "mentions_before_entry": 4}]
        for lang, want in (("en", "The winners"), ("hr", "Pobjednici")):
            h = K._social(lang, d)
            self.assertIn(want, _plain(h))
            self.assertIn(K.winner_path("sample1", lang), h)

    def test_before_bonding_line_says_launches_and_group_sizes(self):
        """"Measured on 6,000 tokens before they graduated" read as if all 6,000 graduated (base rate 1 %)."""
        d = fixture()
        d["before_bonding"].update({"n": 6000, "base_rate": 0.01, "top1_precision": 0.08, "top1_n": 60,
                                    "top1_lo": 0.036, "top1_hi": 0.18, "top5_precision": 0.04, "top5_n": 300,
                                    "top5_lo": 0.023, "top5_hi": 0.069})
        en = _plain(K._before_bonding("en", d))
        self.assertNotIn("before they graduated", en)
        self.assertIn("6,000 pump.fun launches", en)
        self.assertIn("n = 60", en)
        self.assertIn("n = 300", en)
        hr = _plain(K._before_bonding("hr", d))
        self.assertIn("6.000 pump.fun lansiranja", hr)
        self.assertIn("n = 60", hr)


class CroatianFromLaneA(unittest.TestCase):
    """9.12. (integration, judge read): the Croatian pages showed lane HK-ANALIZA's English sentences (boxes, the main
    finding, table cells like "still trading 6 h after bonding (svi launchpadi)", reasons, timeline). Rendered here
    from lane A's real output on its own synthetic databases, so a template lane A changes shows up as a failure here
    (the page itself then keeps the English sentence)."""
    EN = ("In the past", "went 2x", "still trading", "after the entry", "before the entry", "Checked on the newest",
          "nfluencer call", "A tracked wallet", "Bonded (", "Top: ", "same entry", "Same entry", "Among the first",
          "Collected for", "Read for", "We followed", "Every condition", "combinations were measured", "likely to bond",
          "The model sees", "Price after the entry", "first buyer whose", "Rule entry", "Entry at the tool",
          "were still alive", "Rules were found", "Entries are moments", "On the newest", "Of the tokens",
          "A paid DexScreener", "The creator", "Unlike ", "Paid DexScreener", "died ", "graduations with",
          "entries measured", "hourly candles", "Free data only", "The intervals",
          # 9.12. (judge audit): the boxes lead with the newest period; "still trading" is not the price holding
          "Over the whole period", "does not mean", "The effect has weakened", "Too few such", "were still trading",
          "Not financial advice.", "Mentions per hour", "first-buyer condition",
          # 9.12. (judges): what made no clear difference; the bonding model with no reliable signal
          "o clear difference", "Too few tokens", "We also measured", "known only", "What the model weighs",
          "no better than picking", "counted toward", "counted against", "no reliable signal", "older months",
          "Slightly", "needed for a finding")

    @classmethod
    def setUpClass(cls):
        import importlib
        A = importlib.import_module("longtail.hkanaliza")
        fx = importlib.import_module("tests.test_hkanaliza_offline")   # functions only, never its test classes
        cls.tmp = tempfile.TemporaryDirectory()
        paths, _facts = fx.make_dbs(cls.tmp.name)
        cls.d = A.compute(now=fx.NOW, log=lambda s: None, **paths)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def pages(self, lang):
        d = self.d
        out = [K.render_what(lang, d), K.render_winners(lang, d), K.render_wallets(lang, d),
               K.overview_finding(lang, d), K.overview_winners(lang, d)]
        out += [K.render_winner(lang, d, w) for w in K._winners(d)]
        return out

    def test_lane_a_output_has_every_part(self):
        d = self.d
        self.assertTrue(d["rules"] and d["boxes"] and d["winners"] and d["wallets"] and d["method"])
        self.assertTrue(any(w["timeline"] for w in d["winners"]))
        self.assertTrue(any(w["lookalikes"] for w in d["winners"]))

    def test_croatian_pages_carry_no_english_sentence_of_lane_a(self):
        for h in self.pages("hr"):
            body = _plain(h)
            for w in self.EN:
                self.assertNotIn(w, body, (w, body[max(0, body.find(w) - 200):body.find(w) + 200]))
        # 9.12. (judge audit): the boxes lead with the newest period; the rules' own sentences are on the winners
        self.assertIn("Na najnovijih 30 dana su tokeni", _plain(K.render_what("hr", self.d)))
        # 9.12. (judges): lane A's measured conditions, every row in Croatian
        self.assertEqual(_plain(K.render_what("hr", self.d)).count(" Nema jasne razlike ") +
                         _plain(K.render_what("hr", self.d)).count(" Nešto više, ") +
                         _plain(K.render_what("hr", self.d)).count(" Nešto niže, ") +
                         _plain(K.render_what("hr", self.d)).count(" Više; ") +
                         _plain(K.render_what("hr", self.d)).count(" Niže; ") +
                         _plain(K.render_what("hr", self.d)).count(" Premalo tokena "), len(self.d["tested"]))
        # 9.12. (verifier): a winner's "same entry and conditions" line says what the rule's box says (newest first)
        self.assertTrue(any(re.search(r"Isti ulaz i uvjeti: (Na najnovijih|Učinak je u zadnje vrijeme oslabio: na "
                                      r"najnovijih|U prošlosti su tokeni)", _plain(h)) for h in self.pages("hr")))

    def test_english_pages_unchanged(self):
        body = _plain(K.render_what("en", self.d))
        self.assertIn("In the past", body)
        self.assertNotIn("U prošlosti", body)
        for b in self.d["boxes"]:
            self.assertIn(b["title"], body)
            for line in b["lines"]:
                self.assertIn(line, body)

    def test_croatian_rule_has_the_rules_numbers(self):
        for r in self.d["rules"]:
            h = K._hr_rule(r)
            self.assertIsNotNone(h, r["text"])
            self.assertIn(f"n = {K._num(r['n'], 'hr')}", h)
            self.assertIn(K._hr_pint(r["rate"]), h)
            self.assertIn(K._hr_pint(r["base"]["rate"]), h)
            self.assertIn(r["text"].split(" of cases", 1)[0].rsplit(" in ", 1)[1].replace(".", ","), h)   # as lane A

    def test_small_percentages_are_croatian(self):
        s = "In the past, tokens mentioned in the free X feed before they first reached 250k $ market cap went 2x " \
            "before halving in 0 % of cases (95 % interval 0 %-0.2 %, n = 1,889), against 0.4 % without a mention " \
            "(0 %-3 %, n = 108)."
        h = K._tr("hr", s, {})
        self.assertIn("0 %–0,2 %", h)
        self.assertIn("0,4 % bez spominjanja", h)
        self.assertIn("n = 1.889", h)

    def test_main_finding_is_the_first_boxs_lead(self):
        """9.12. (judge audit): the main finding at the top of /hackathon was another rule than the first yellow box;
        it is now that box's first line (the newest period first), and the overview does not repeat the box."""
        d = self.d
        held = {r["id"] for r in d["rules"] if r["held"]}
        i, box = next((i, b) for i, b in enumerate(d["boxes"]) if set(b["rule_ids"]) & held)
        lead = box["lines"][0]
        self.assertTrue(lead.startswith(("On the newest ", "The effect has weakened lately: ")), lead)
        for lang in ("en", "hr"):
            ov = K.overview_finding(lang, d)
            want = K._tr(lang, lead, d)
            self.assertIn(f"<p class=hk-lede>{K.esc(want)}</p>", ov, lang)
            self.assertEqual(_plain(ov).count(_plain(K.esc(want))), 1, lang)     # said once
            self.assertNotIn(K.esc(K._tr(lang, box["title"], d)), ov.split("hk-lede", 1)[1], lang)
            self.assertIn(K.esc(K._tr(lang, box["title"], d)), K.render_what(lang, d), lang)   # the page keeps it
        self.assertTrue(K._tr("hr", lead, d).startswith(("Na najnovijih ", "Učinak je u zadnje vrijeme oslabio")))
        # a "still trading" box keeps its price line in the short form, so it never reads as a price that held
        still = [b for b in d["boxes"] if any(x.startswith(K.STILL_EN) for x in b["lines"])]
        self.assertTrue(still)
        for lang, want in (("en", "Still trading does not mean the price held"),
                           ("hr", "To što se i dalje trguje ne znači da je cijena izdržala")):
            self.assertIn(want, _plain(K.overview_finding(lang, d)), lang)

    def test_weakened_lead_in_croatian(self):
        r = next(r for r in self.d["rules"] if r.get("newest_text"))
        nt = r["newest_text"]
        h = K._tr("hr", K.WEAK_EN + nt[0].lower() + nt[1:], self.d)
        self.assertTrue(h.startswith("Učinak je u zadnje vrijeme oslabio: na najnovijih "), h)
        self.assertIn(f"n = {K._num(r['newest']['n'], 'hr')}", h)

    def test_spot_line_with_the_newest_period_in_croatian(self):
        """9.12. (verifier): "Same entry and conditions: " carries the box's lead (the newest period, "The effect has
        weakened lately: " in front when it has); a newest sentence was translated with the whole period's numbers."""
        r = next(r for r in self.d["rules"] if r.get("newest_text"))
        nt, pre = r["newest_text"], "Same entry and conditions: "
        for s, want in ((nt, "Isti ulaz i uvjeti: Na najnovijih "),
                        (K.WEAK_EN + nt[0].lower() + nt[1:],
                         "Isti ulaz i uvjeti: Učinak je u zadnje vrijeme oslabio: na najnovijih "),
                        (r["text"], "Isti ulaz i uvjeti: U prošlosti ")):
            h = K._tr("hr", pre + s, self.d)
            self.assertTrue(h.startswith(want), h)
            self.assertIn(f"n = {K._num(r['newest']['n'] if s != r['text'] else r['n'], 'hr')}", h)
        self.assertEqual(K._tr("hr", pre + "Something new.", self.d), pre + "Something new.")

    def test_inventory_sources_in_croatian(self):
        """9.12. (verifier): the data table's source column showed lane A's English names ("wallets", "tool")."""
        en, hr = K._method("en", self.d), K._method("hr", self.d)
        self.assertIn("<tr><td>wallets</td>", en)
        for w in ("wallets", "tool", "hype", "bondmodel"):
            self.assertNotIn(f"<tr><td>{w}</td>", hr)
        self.assertIn("<tr><td>novčanici</td>", hr)
        self.assertIn("<tr><td>alat</td>", hr)
        self.assertIn("<tr><td>tracker</td>", hr)                         # the product's name, as on the tracker

    def test_still_trading_outcome_in_croatian(self):
        rows = K._rules_table("hr", self.d)
        if any(r["outcome"]["key"] == "alive_7d" for r in self.d["rules"]):
            self.assertIn("i dalje se trguje 7 dana nakon bondanja", rows)
        self.assertNotIn("živi", rows)
        self.assertEqual(K.HR_OUTCOME_CELL["were still trading 7 days after bonding"],
                         "i dalje se trguje 7 dana nakon bondanja")

    def test_unknown_sentence_stays_as_it_came(self):
        s = "A sentence lane A adds later, with 12,345 tokens."
        self.assertEqual(K._tr("hr", s, self.d), s)
        self.assertEqual(K._tr("en", "In the past, x.", self.d), "In the past, x.")


class JudgeReadWinner(unittest.TestCase):
    """9.12. (integration, judge read): the winner page's DexScreener block and the reasons' heading."""

    def winner(self):
        d = fixture()
        w = d["winners"][0]
        w["dex"] = {"paid_profile_ts": None, "orders_read": True, "telegram": "t.me/sample_channel",
                    "website": "https://sample.invalid", "as_of": 1764000000,
                    "paid": [{"ts": 1764000000, "kind": "tokenAd", "before_entry": True},
                             {"ts": 1764000600, "kind": "trendingBarAd", "before_entry": False}]}
        return d, w

    def test_no_telegram_and_order_kinds_in_words(self):
        """Telegram is out of every figure the cluster shows (owner); DexScreener's order types were shown raw
        ("tokenAd")."""
        d, w = self.winner()
        for lang, ad in (("en", "ad (before the entry)"), ("hr", "oglas (prije ulaza)")):
            h = _plain(K._dex(lang, w))
            self.assertNotIn("Telegram", h)
            self.assertNotIn("t.me", h)
            self.assertNotIn("tokenAd", h)
            self.assertIn(ad, h)
            self.assertIn("https://sample.invalid", h)

    def test_reasons_heading_says_they_were_known_at_the_entry(self):
        d, w = self.winner()
        self.assertIn("what was known at the entry", _plain(K.render_winner("en", d, w)))
        self.assertIn("što se znalo pri ulazu", _plain(K.render_winner("hr", d, w)))

class JudgeAuditPages(unittest.TestCase):
    """9.12. (judge audit, second read): the main finding is the first box's lead and is not repeated in the box list
    on the overview; the mentions table says its window; "how to spot" says how to use the first-buyer condition."""

    def test_overview_headline_is_the_first_box_and_not_repeated(self):
        d = fixture()
        box = d["boxes"][0]
        ov = K.overview_finding("en", d)
        self.assertIn(f"<p class=hk-lede>{K.esc(box['lines'][0])}</p>", ov)
        self.assertNotIn(K.esc(box["title"]), ov)                        # the box list starts from the second box
        self.assertIn(K.esc(d["boxes"][1]["title"]), ov)
        self.assertNotIn(K.esc(d["rules"][0]["text"]), ov)
        self.assertIn(K.esc(box["title"]), K.render_what("en", d))       # What to do now keeps every box
        box["lines"].append("Still trading does not mean the price held: 7 days after the entry the median price "
                            "was 0.05x the entry price (n = 816), 24 h after it 0.71x (n = 2,842); from the entry to "
                            "the top: median 1.04x. Not financial advice.")
        self.assertIn("median price was 0.05x the entry price (n = 816)", _plain(K.overview_finding("en", d)))
        self.assertIn("medijan cijene bio je 0,05x cijene pri ulazu (n = 816)", _plain(K.overview_finding("hr", d)))
        d["rules"][0]["held"] = False                                     # no held rule behind it: no headline box
        self.assertIn("No rule held", _plain(K.overview_finding("en", d)))

    def test_overview_says_what_weakened_means(self):
        """9.12. (verifier): the overview's headline and short boxes said "The effect has weakened lately" with only
        the newest period, so the older months it weakened from were one click away; the short form now keeps the
        whole period and older months line after such a lead."""
        d = fixture()
        whole = ("Over the whole period: 72 % (95 % interval 71 %-73 %, n = 5,706) against 37 % for all such tokens "
                 "(n = 11,999); on the older months, where the rule was found: 82 % (95 % interval 81 %-83 %, "
                 "n = 3,681).")
        for b in d["boxes"][:2]:
            b["lines"] = [K.WEAK_EN + "on the newest 30 days, sample tokens went 2x (n = 50).", whole,
                          "Price after the entry (median): 2.54x after 24 h (n = 5,706) and 0.15x after 7 days "
                          "(n = 5,706); from the entry to the top: median 3.25x. Not financial advice."]
        en, hr = _plain(K.overview_finding("en", d)), _plain(K.overview_finding("hr", d))
        self.assertEqual(en.count("on the older months, where the rule was found: 82 %"), 2, en)   # headline + box 2
        self.assertEqual(hr.count("na starijim mjesecima, na kojima je pravilo pronađeno: 82 %"), 2, hr)
        self.assertNotIn("Price after the entry", en)                    # the short form stays short
        for b in d["boxes"][:2]:                                          # not weakened: the short form as before
            b["lines"][0] = "On the newest 30 days, sample tokens went 2x (n = 50)."
        self.assertNotIn("Over the whole period", _plain(K.overview_finding("en", d)))
        self.assertIn("Over the whole period", _plain(K.render_what("en", d)))

    def winner(self):
        d = fixture()
        w = d["winners"][0]
        w["mentions_window"] = {"from": 1764000000 - 8 * 86400, "to": 1764000000 + 2 * 86400, "before_entry": 4,
                                "entry_ts": 1764000000 - 5 * 86400 + 1800}
        w["spot_factors"] = ["fb_good"]
        return d, w

    def test_mentions_table_says_its_window(self):
        d, w = self.winner()
        en, hr = _plain(K._mentions("en", w)), _plain(K._mentions("hr", w))
        self.assertIn("Mentions per hour from 2025-11-16 16:00 to 2025-11-26 16:00 UTC.", en)
        self.assertIn("Before the entry (2025-11-19 16:30 UTC): 4.", en)
        self.assertIn("Spominjanja po satu od 2025-11-16 16:00 do 2025-11-26 16:00 UTC.", hr)
        self.assertIn("Prije ulaza (2025-11-19 16:30 UTC): 4.", hr)
        del w["mentions_window"]                                          # an older cache: the table as before
        self.assertNotIn("Mentions per hour", _plain(K._mentions("en", w)))

    def test_spot_says_how_to_use_the_first_buyer_condition(self):
        d, w = self.winner()
        # 10.12. (Helius plan): the token check now lists a graduation's first 10 buyers with their record
        from ui import ltcheck
        for lang, want, path in (("en", "can be checked on a graduated token with the token check", "/hackathon/wallets"),
                                 ("hr", "može se provjeriti na bondanom tokenu provjerom tokena",
                                  "/hr/hackathon/novcanici")):
            h = K.render_winner(lang, d, w)
            spot = h.split("id=spot", 1)[1].split("<h2", 1)[0]
            self.assertIn(want, _plain(spot), lang)
            self.assertIn(f'href="{path}"', spot, lang)
            self.assertIn(f'href="{ltcheck.PATHS[lang]}"', spot, lang)
            self.assertNotIn("does not show first buyers", _plain(spot), lang)
        w["spot_factors"] = ["calls1"]
        self.assertNotIn("first 10 buyers", _plain(K.render_winner("en", d, w)))
        del w["spot_factors"]                                             # an older cache: from the lines
        w["spot_next"] = ["Same entry and conditions: In the past, tokens with a first buyer whose earlier tokens "
                          "went 2x at least half the time (3+ finished tokens) went 2x (n = 40)."]
        self.assertIn("first 10 buyers", _plain(K.render_winner("en", d, w)))

    def test_spot_says_the_wallets_page_is_a_short_list(self):
        """9.12. (verifier): the Wallets page lists 15 wallets while the condition counts any first buyer with such a
        record (on the production-size synthetic data 4 of the 8 winners' own such first buyers were not on it), so the
        note says how many wallets the page lists and that a first buyer missing from it can still have the record."""
        d, w = self.winner()
        n = sum(1 for x in d["wallets"] if K.wallet_link(x.get("wallet")))
        self.assertGreater(n, 0)
        en, hr = _plain(K.render_winner("en", d, w)), _plain(K.render_winner("hr", d, w))
        self.assertIn(f"That page lists only {n} wallet", en)
        self.assertIn("a first buyer missing from it can still have such a record", en)
        self.assertIn(f"Ta stranica navodi samo {n} novčanik", hr)
        self.assertIn("prvi kupac kojeg ondje nema i dalje može imati takvu povijest", hr)
        d["wallets"] = []
        self.assertIn("The Wallets page lists no wallets yet.", _plain(K.render_winner("en", d, w)))
        self.assertIn("Stranica Novčanici još ne navodi nijedan novčanik.", _plain(K.render_winner("hr", d, w)))
        self.assertEqual(K._wallets_word("hr", 1), "novčanik")
        self.assertEqual(K._wallets_word("hr", 15), "novčanika")
        self.assertEqual(K._wallets_word("en", 1), "wallet")


def tested_rows():
    """Lane HK-ANALIZA's "tested" rows (9.12., judges: what made no clear difference), one of each kind."""
    def row(key, label, status, **kw):
        r = {"key": key, "label": label, "status": status,
             "entry": {"id": "age_2h", "label": "still trading 2 h after bonding"},
             "outcome": {"key": "x2_before_half", "label": "went 2x before halving"},
             "n": 412, "rate": 0.31, "lo": 0.27, "hi": 0.36, "base": {"n": 4028, "rate": 0.29},
             "newest": {"n": 90, "rate": 0.3, "lo": 0.21, "hi": 0.4}, "held": None, "n_without": None,
             "source": None, "text": "On the older months, ...: no clear difference."}
        r.update(kw)
        return r
    return [
        row("calls1", "at least one influencer call before the entry", "no_difference"),
        row("tracked_buy", "a buy by a wallet we already tracked, before the entry", "no_difference"),
        row("mentions", "a mention in the free X feed before the entry", "no_difference"),
        row("dex_paid", "a paid DexScreener order (profile, ad or boost) before the entry", "no_difference"),
        row("fb_good", "a first buyer whose earlier tokens went 2x at least half the time (3+ finished tokens)",
            "higher", held=True, rate=0.6, lo=0.58, hi=0.62),
        row("creator_dead", "a creator whose earlier graduation had already died", "lower", held=False, rate=0.18,
            lo=0.14, hi=0.22),
        row("fb_dead", "3 or more first buyers whose earlier tokens mostly died", "too_few", n=5, rate=None, lo=None,
            hi=None, newest=None, source={"what": "first buyers", "from_ts": 1764000000, "to_ts": 1765100000,
                                          "paused_since": "2026-12-08"}),
        row("liq_deep", "liquidity of 20k $ or more at graduation", "too_few", n=4000, n_without=12, rate=None),
        {"key": "x", "label": None, "status": "no_difference"}, None, "junk",
        row("weird", "an unknown condition", "maybe"),
    ]


class TestedSection(unittest.TestCase):
    """9.12. (judges): "What made no clear difference" on What to do now (after the boxes, before the rules) and one
    line on the overview naming the conditions that made no clear difference, linked to it."""

    def d(self):
        d = fixture()
        d["window"]["newest_days"] = 30
        d["tested"] = tested_rows()
        return d

    def test_section_after_the_boxes_before_the_rules(self):
        for lang, path in (("en", "/hackathon/what-to-do"), ("hr", "/hr/hackathon/sto-sada")):
            h = K.render_what(lang, self.d())
            i = h.index("id=tested")
            self.assertGreater(i, h.rindex("class=hk-box"))
            self.assertLess(i, h.index("id=rules"))
            self.assertIn("<div class=hk-tw>", h[i:h.index("id=rules")])

    def test_english_cells(self):
        h = _plain(K.render_what("en", self.d()))
        # 14.12. (judge check): the heading no longer says "What made no clear difference" above rows whose
        # verdict is "Higher" or "Lower"
        self.assertNotIn("What made no clear difference", h)
        for want in ("Other conditions we measured",
                     "We also measured these conditions. They did not change the outcome clearly, or there were too "
                     "few tokens to say.",
                     "At least one influencer call before the entry", "Tokens still trading 2 h after bonding",
                     "31% (27–36%), n = 412", "29%, n = 4,028", "No clear difference",
                     "Higher; held on the newest 30 days", "Lower; not confirmed on the newest 30 days",
                     "Too few tokens with this condition to measure (largest n = 5).",
                     "First buyers are known only for graduations from 24 Nov 2025 to 7 Dec 2025; collection paused "
                     "since 8 Dec 2026.",
                     "Too few tokens without this condition to compare (n without = 12)."):
            self.assertIn(want, h)
        self.assertNotIn("an unknown condition", h)
        self.assertNotIn("None", h)
        self.assertIn("Where the verdict says higher or lower, the condition alone did make a measurable difference", h)
        d = self.d()
        d["tested"] = [r for r in d["tested"] if isinstance(r, dict) and r.get("status") not in ("higher", "lower")]
        self.assertNotIn("Where the verdict says", _plain(K.render_what("en", d)))

    def test_croatian_cells(self):
        h = _plain(K.render_what("hr", self.d()))
        self.assertNotIn("Što nije napravilo jasnu razliku", h)
        for want in ("Ostali uvjeti koje smo mjerili",
                     "Izmjerili smo i ove uvjete. Nisu jasno promijenili ishod ili je bilo premalo tokena da bi se "
                     "moglo reći.",
                     "Barem jedan poziv influencera prije ulaza", "Tokeni još u trgovanju 2 h nakon bondanja",
                     "2x prije pada na pola", "31 % (27–36 %), n = 412", "29 %, n = 4.028", "Nema jasne razlike",
                     "Više; vrijedilo je i na najnovijih 30 dana", "Niže; nije potvrđeno na najnovijih 30 dana",
                     "Premalo tokena s ovim uvjetom za mjerenje (najveći n = 5).",
                     "Prvi kupci poznati su samo za bondanja od 24. 11. 2025. do 7. 12. 2025.; skupljanje je "
                     "pauzirano od 8. 12. 2026.",
                     "Premalo tokena bez ovog uvjeta za usporedbu (n bez uvjeta = 12).",
                     "Gdje zaključak kaže više ili niže, sam je uvjet na starijim mjesecima ipak napravio "
                     "izmjerljivu razliku"):
            self.assertIn(want, h)
        for en in ("No clear difference", "Too few tokens", "We also measured", "influencer call before",
                   "still trading", "went 2x", "known only"):
            self.assertNotIn(en, h)

    def test_older_cache_without_the_field(self):
        d = fixture()
        for lang in ("en", "hr"):
            h = K.render_what(lang, d)
            self.assertNotIn("id=tested", h)
            self.assertIn("id=rules", h)
            self.assertNotIn("#tested", K.overview_finding(lang, d))

    def test_overview_line_names_only_no_difference(self):
        d = self.d()
        en = K.overview_finding("en", d)
        self.assertIn('href="/hackathon/what-to-do#tested"', en)
        self.assertIn("Influencer calls, buys by tracked wallets, X mentions and paid DexScreener orders made no clear "
                      "difference: see what we measured →", _plain(en))
        self.assertNotIn("first buyers", _plain(en).split("made no clear difference")[0])
        hr = K.overview_finding("hr", d)
        self.assertIn('href="/hr/hackathon/sto-sada#tested"', hr)
        self.assertIn("Bez jasne razlike: pozivi influencera, kupnje praćenih novčanika, spominjanja na X-u i "
                      "plaćene DexScreener narudžbe. Pogledaj što smo izmjerili →", _plain(hr))
        for r in d["tested"]:
            if isinstance(r, dict) and r.get("status") == "no_difference":
                r["status"] = "too_few"
        self.assertNotIn("#tested", K.overview_finding("en", d))
        self.assertNotIn("#tested", K.overview_finding("hr", d))

    def test_small_but_clear_difference(self):
        """9.12. (review): an interval clear of the base with less than 1.2x is "slightly higher / lower", never "no
        clear difference", in the table and on the overview line; a row without lane A's "small" is judged on its
        numbers."""
        d = self.d()
        by = {r["key"]: r for r in d["tested"] if isinstance(r, dict)}
        by["calls1"].update(rate=0.301, lo=0.2906, hi=0.312, base={"n": 8998, "rate": 0.2756}, small="higher")
        by["tracked_buy"].update(rate=0.25, lo=0.238, hi=0.262, base={"n": 8998, "rate": 0.2756})
        by["tracked_buy"].pop("small", None)       # an older row: judged on its numbers
        by["mentions"].update(small=None)          # lane A says the interval overlaps
        en = _plain(K.render_what("en", d))
        self.assertIn("30% (29–31%), n = 412 28%, n = 8,998 Slightly higher, but the difference is under the 1.2x "
                      "needed for a finding", en)
        self.assertIn("25% (24–26%), n = 412 28%, n = 8,998 Slightly lower, but the difference is under the "
                      "1.2x needed for a finding", en)
        self.assertEqual(en.count("No clear difference"), 2)    # mentions, dex_paid
        hr = _plain(K.render_what("hr", d))
        self.assertIn("Nešto više, ali razlika je manja od 1,2x, koliko je potrebno za nalaz", hr)
        self.assertIn("Nešto niže, ali razlika je manja od 1,2x, koliko je potrebno za nalaz", hr)
        self.assertNotIn("Slightly", hr)
        self.assertIn("X mentions and paid DexScreener orders made no clear difference",
                      _plain(K.overview_finding("en", d)))
        self.assertNotIn("Influencer calls", _plain(K.overview_finding("en", d)))
        self.assertIn("Bez jasne razlike: spominjanja na X-u i plaćene DexScreener narudžbe.",
                      _plain(K.overview_finding("hr", d)))

    def test_a_condition_in_a_held_rule_is_not_named(self):
        """9.12. (review): the table measures each condition alone on all launchpads; a condition inside a rule that
        held (with another condition, or on one launchpad) feeds a box, so the overview line does not call it "no
        clear difference" next to that box."""
        d = self.d()
        d["rules"][0]["factors"] = [{"key": "steady_vol", "label": "x", "value": True},
                                    {"key": "mentions", "label": "y", "value": True}]
        d["rules"].append({"id": "r9", "held": False, "factors": [{"key": "tracked_buy", "label": "z"}]})
        en = _plain(K.overview_finding("en", d))
        self.assertIn("Influencer calls, buys by tracked wallets and paid DexScreener orders made no clear difference",
                      en)
        self.assertIn("Bez jasne razlike: pozivi influencera, kupnje praćenih novčanika i plaćene DexScreener "
                      "narudžbe.", _plain(K.overview_finding("hr", d)))
        d["rules"][0]["factors"] = "junk"
        self.assertIn("X mentions and paid DexScreener orders made no clear difference",
                      _plain(K.overview_finding("en", d)))
        d["rules"][0]["factors"] = [{"key": "good_caller"}]    # a narrower call condition held
        en = _plain(K.overview_finding("en", d))
        self.assertIn("Buys by tracked wallets, X mentions and paid DexScreener orders made no clear difference", en)
        self.assertNotIn("nfluencer", en.split("made no clear difference")[0][-200:])

    def test_influencer_calls_cover_the_narrower_call_conditions(self):
        d = self.d()
        d["tested"].insert(1, dict(d["tested"][0], key="calls2", label="calls from 2 or more influencers before the "
                                                                       "entry"))
        en = _plain(K.overview_finding("en", d))
        self.assertIn("Influencer calls, buys by tracked wallets, X mentions and paid DexScreener orders made", en)
        d["tested"][0]["status"] = "too_few"
        en = _plain(K.overview_finding("en", d))
        self.assertIn("Calls from 2 or more influencers, buys by tracked wallets, X mentions and paid", en)

    def test_many_names_are_cut(self):
        d = self.d()
        for r in d["tested"]:
            if isinstance(r, dict) and r.get("key") in ("fb_good", "creator_dead", "fb_dead", "liq_deep"):
                r.update(status="no_difference", rate=0.31, lo=0.27, hi=0.36)   # the interval overlaps the base
        en = _plain(K.overview_finding("en", d))
        self.assertIn("Influencer calls, buys by tracked wallets, X mentions, paid DexScreener orders and 4 other "
                      "conditions made no clear difference", en)
        hr = _plain(K.overview_finding("hr", d))
        self.assertIn("Bez jasne razlike: pozivi influencera, kupnje praćenih novčanika, spominjanja na X-u, "
                      "plaćene DexScreener narudžbe i još 4 uvjeta.", hr)
        for r in d["tested"]:
            if isinstance(r, dict) and r.get("key") in ("creator_dead", "fb_dead", "liq_deep"):
                r["status"] = "too_few"
        self.assertIn("paid DexScreener orders and 1 other condition made no clear difference",
                      _plain(K.overview_finding("en", d)))
        self.assertIn("plaćene DexScreener narudžbe i još 1 uvjet.", _plain(K.overview_finding("hr", d)))

    def test_overview_page_carries_the_line(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(K, "load", return_value=self.d()), \
                mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(tmp, "none", "survival.db"),
                                             "LONGTAIL_DIR": os.path.join(tmp, "none")}):
            for lang, href in (("en", "/hackathon/what-to-do#tested"), ("hr", "/hr/hackathon/sto-sada#tested")):
                body = main(H.page(lang))
                self.assertIn(f'href="{href}"', body)
                self.assertIsNone(B58.search(body), lang)                # still no address on /hackathon itself


class JudgeCheck14(unittest.TestCase):
    """14.12. (three checks the day before the deadline): headings that say what stands under them, "Not financial
    advice" inside every box of measured percentages, no holders block that shows one number as four ages."""

    def test_headings_say_what_stands_under_them(self):
        d = fixture()
        for lang, finding, coll, gone in (
                ("en", "Measured entry rules (past data)", "Still being collected", "Being collected from today"),
                ("hr", "Izmjerena pravila ulaza (prošli podaci)", "Još se skuplja", "Skuplja se od danas")):
            self.assertIn(f"<h2 id=finding class=s>{finding}</h2>", K.overview_finding(lang, d))
            what = K.render_what(lang, d)
            self.assertIn(f"<h2 id=collecting class=s>{coll}</h2>", what)   # above "since <a date days ago>"
            self.assertNotIn(gone, what)
        tracker = {lang: K.CG_PAGES[lang][0][2] for lang in ("en", "hr")}
        self.assertIn("alive after 1 hour, 1 day and 7 days (30, 60 and 90 days are still being collected)",
                      tracker["en"])
        self.assertIn("živo nakon 1 sata, 1 dana i 7 dana (30, 60 i 90 dana još se skuplja)", tracker["hr"])

    def boxes(self, lang, d, short):
        return re.findall(r"<div class=hk-box>(.*?)</div>", K.boxes_html(lang, d, short=short))

    def test_every_number_box_says_not_financial_advice(self):
        d = fixture()
        d["boxes"][2] = {"kind": "wait", "title": "In the past: waiting", "rule_ids": [], "lines": [
            "Still trading 7 days after bonding: 12% of entries 1 h after bonding (n = 900). Not financial advice."]}
        for lang, nfa in (("en", "Not financial advice."), ("hr", "Nije financijski savjet (Not financial advice).")):
            for short in (True, False):
                enter, avoid, wait, before = self.boxes(lang, d, short)
                for box in (enter, avoid):                 # the sentence inside the box, once
                    self.assertEqual(box.count(f"<p class=hk-note>{nfa}</p>"), 1, (lang, short))
                    self.assertEqual(box.lower().count("financial advice"), 1, (lang, short))
                # a box whose own line already ends with it does not say it twice
                self.assertEqual(wait.lower().count("financial advice"), 1, (lang, short, wait))
                self.assertNotIn("class=hk-note", wait)
                self.assertNotIn("financial advice", before.lower())   # no measured share in this box
        self.assertEqual(K.boxes_html("en", {"boxes": [{"kind": "avoid", "title": "T", "lines": None}]}).count(
            "financial advice"), 0)                                    # a box with no line gets no lone sentence

    def test_the_wait_box_says_how_later_entries_fared(self):
        for title in ("In the past: waiting", "In the past: how later entries fared"):   # older and newer cache
            d = fixture()
            d["boxes"][2] = {"kind": "wait", "title": title, "lines": ["12% (n = 900)."], "rule_ids": []}
            en, hr = K.boxes_html("en", d), K.boxes_html("hr", d)
            self.assertIn("<h3>In the past: how later entries fared</h3>", en)
            self.assertIn("<h3>U prošlosti: kako su prošli kasniji ulazi</h3>", hr)
            for gone in ("In the past: waiting", "U prošlosti: čekanje"):
                self.assertNotIn(gone, en + hr)

    def test_one_holder_count_is_not_shown_as_four_ages(self):
        d = fixture()
        w = d["winners"][0]
        for lang, head in (("en", "Holders at graduation"), ("hr", "Holderi pri bondanju")):
            w["holders"] = {"at_grad": 15758, "at_1h": 15758, "at_24h": 15758, "max_7d": 15758}
            page = K.render_winner(lang, d, w)
            self.assertNotIn("<h2 id=holders", page)       # the same reading under four ages: not shown
            self.assertNotIn(head, page)
            self.assertIn("<h2 id=lookalikes", page)       # the rest of the page stands
            w["holders"] = {"at_grad": 15758, "at_1h": 15758}
            self.assertNotIn("<h2 id=holders", K.render_winner(lang, d, w))
            w["holders"] = {"at_grad": 310, "at_1h": 980, "at_24h": 4120, "max_7d": 15758}
            page = K.render_winner(lang, d, w)
            self.assertIn("<h2 id=holders", page)          # four different counts: shown as before
            self.assertIn(head, page)
            w["holders"] = {"at_grad": 310}                # one age only
            self.assertIn("<h2 id=holders", K.render_winner(lang, d, w))
            w["holders"] = {"top10_share": 0.31, "n": 1520, "note": None}
            self.assertIn("<h2 id=holders", K.render_winner(lang, d, w))


class BondingVerdictPages(unittest.TestCase):
    """9.12. (judges; the live model's latest test: AUC 0.50): the before-bonding section says plainly that the model
    was no better than picking at random and lists what the model weighs without presenting it as a finding."""
    LIVE = {"n": 6340, "auc": 0.5, "top1_precision": 0.0312, "top5_precision": 0.0284, "top1_n": 64,
            "top1_lo": 0.0086, "top1_hi": 0.107, "top5_n": 317, "top5_lo": 0.015, "top5_hi": 0.0531,
            "base_rate": 0.02019,
            "text": "In the past, on 6,340 pump.fun launches the model never saw, the top 1 % it scored at launch (64 "
                    "launches) bonded within 12 h in 3 % of cases (95 % interval 0.9 %-11 %) and the top 5 % (317 "
                    "launches) in 3 % (2 %-5 %), against 2 % of all launches (AUC 0.50). So about 97 of 100 launches "
                    "in its top 1 % did not bond.",
            "signals": ["how many tokens the creator launched in 24 h (less likely to bond)",
                        "the size of the creator's own first buy (more likely to bond)"],
            "from_ts": 1795612353, "to_ts": 1795732948}

    def d(self, **kw):
        d = fixture()
        d["before_bonding"] = dict(self.LIVE, **kw)
        return d

    def test_older_cache_with_a_random_model(self):
        en = _plain(K._before_bonding("en", self.d()))
        self.assertIn("Before bonding: no reliable signal yet", en)
        self.assertIn("On its latest test (pump.fun launches from 25 Nov 2026 to 26 Nov 2026), the model was no better "
                      "than picking at random.", en)
        self.assertLess(en.index("no better than picking"), en.index("In the past, on 6,340"))
        self.assertIn("What the model weighs (not findings", en)
        self.assertIn("how many tokens the creator launched in 24 h (counted against bonding)", en)
        self.assertNotIn("likely to bond", en)
        self.assertNotIn("Signals measured", en)
        hr = _plain(K._before_bonding("hr", self.d()))
        self.assertIn("Prije bondanja: još nema pouzdanog signala", hr)
        self.assertIn("Na zadnjem testu (pump.fun lansiranja od 25. 11. 2026. do 26. 11. 2026.) model nije bio "
                      "bolji od nasumičnog odabira.", hr)
        self.assertIn("Što model uzima u obzir (nisu nalazi", hr)
        self.assertIn("koliko je tokena kreator lansirao u 24 h (računa se protiv bondanja)", hr)
        self.assertIn("veličina kreatorove prve kupnje (računa se u prilog bondanju)", hr)
        for en_w in ("likely to bond", "no better", "In the past"):
            self.assertNotIn(en_w, hr)

    def test_better_ranking_but_top_group_not_clear(self):
        """9.12. (review): AUC 0.62 is better than chance, so the section does not say "no better than picking at
        random"; it says what failed (the top 1 %'s interval reaches down to the base rate)."""
        for kw in ({"auc": 0.62}, {"auc": 0.62, "reliable": False}):
            en = _plain(K._before_bonding("en", self.d(**kw)))
            self.assertIn("Before bonding: no reliable signal yet", en)
            self.assertIn("On its latest test (pump.fun launches from 25 Nov 2026 to 26 Nov 2026), the launches it "
                          "scored highest (its top 1 %) did not bond clearly more often than all launches.", en)
            self.assertNotIn("picking at random", en)
            self.assertNotIn("no better than chance", en)
            hr = _plain(K._before_bonding("hr", self.d(**kw)))
            self.assertIn("Na zadnjem testu (pump.fun lansiranja od 25. 11. 2026. do 26. 11. 2026.) lansiranja koja je "
                          "model ocijenio najbolje (njegovih najboljih 1 %) nisu bondala jasno češće od svih "
                          "lansiranja.", hr)
            self.assertNotIn("nasumičnog", hr)
        self.assertEqual(K._tr("hr", "On its latest test, on pump.fun launches from 2026-11-25 to 2026-11-26, the "
                                     "launches it scored highest (its top 1 %) did not bond clearly more often than "
                                     "all launches."),
                         "Na zadnjem testu, na pump.fun lansiranjima od 2026-11-25 do 2026-11-26, lansiranja koja je "
                         "model ocijenio najbolje (njegovih najboljih 1 %) nisu bondala jasno češće od svih "
                         "lansiranja.")
        self.assertEqual(K._tr("hr", "On its latest test, the launches it scored highest (its top 1 %) did not bond "
                                     "clearly more often than all launches."),
                         "Na zadnjem testu lansiranja koja je model ocijenio najbolje (njegovih najboljih 1 %) nisu "
                         "bondala jasno češće od svih lansiranja.")

    def test_lane_a_says_reliable(self):
        en = _plain(K._before_bonding("en", self.d(reliable=True)))
        self.assertNotIn("no reliable signal", en)
        self.assertIn("What the model weighs:", en)
        self.assertIn("(less likely to bond)", en)
        self.assertIn("Before bonding", en)
        en = _plain(K._before_bonding("en", self.d(auc=0.72, top1_lo=0.036, base_rate=0.01)))
        self.assertNotIn("no reliable signal", en)

    def test_older_cache_box_says_it_too(self):
        """9.12. (review): the live cache of 19:20 UTC has no "reliable" and its before-bonding box is titled "Before
        bonding" with the AUC 0.50 sentence first; until the job recomputes it, the box says plainly too."""
        d = self.d()
        old = {"kind": "before_bonding", "title": "Before bonding",
               "lines": [self.LIVE["text"], "The model sees only what is known at the launch; it is checked on "
                         "launches it never saw. Not financial advice."], "rule_ids": []}
        d["boxes"][3] = old
        en = _plain(K.boxes_html("en", d))
        self.assertIn("Before bonding: no reliable signal yet On its latest test (pump.fun launches from 25 Nov 2026 "
                      "to 26 Nov 2026), the model was no better than picking at random. In the past, on 6,340", en)
        ov = _plain(K.overview_finding("en", d))
        self.assertIn("Before bonding: no reliable signal yet On its latest test (pump.fun launches", ov)
        hr = _plain(K.boxes_html("hr", d))
        self.assertIn("Prije bondanja: još nema pouzdanog signala Na zadnjem testu (pump.fun lansiranja od 25. 11. "
                      "2026. do 26. 11. 2026.) model nije bio bolji od nasumičnog odabira. U prošlosti", hr)
        # lane A's own verdict is not repeated; a reliable model's box is left as it is
        d["boxes"][3] = {"kind": "before_bonding", "title": "Before bonding: no reliable signal yet",
                         "lines": ["On its latest test, the model was no better than picking at random.",
                                   self.LIVE["text"]], "rule_ids": []}
        self.assertEqual(_plain(K.boxes_html("en", d)).count("no better than picking at random"), 1)
        d = self.d(reliable=True)
        d["boxes"][3] = old
        en = _plain(K.boxes_html("en", d))
        self.assertNotIn("no reliable signal", en)
        self.assertNotIn("picking at random", en)

    def test_croatian_hours_after_a_numeral(self):
        """9.12. (review): "u svakom od zadnja 3 sata", not "zadnjih 3 sati" (2-4 take "zadnja ... sata")."""
        self.assertEqual(K._hr_factor("at least 5k $ traded in each of the last 3 hours"),
                         "barem 5k $ prometa u svakom od zadnja 3 sata")
        self.assertEqual(K._hr_factor("at least 5k $ traded in each of the last 6 hours"),
                         "barem 5k $ prometa u svakom od zadnjih 6 sati")
        self.assertEqual(K._hr_factor("at least 5k $ traded in each of the last 12 hours"),
                         "barem 5k $ prometa u svakom od zadnjih 12 sati")
        self.assertEqual(K._hr_factor("at least 5k $ traded in each of the last 24 hours"),
                         "barem 5k $ prometa u svakom od zadnja 24 sata")

    def test_box_title_and_verdict_in_croatian(self):
        d = fixture()
        verdict = ("On its latest test, on pump.fun launches from 2026-11-25 to 2026-11-26, the model was no better "
                   "than picking at random.")
        d["boxes"][3] = {"kind": "before_bonding", "title": "Before bonding: no reliable signal yet",
                         "lines": [verdict, self.LIVE["text"], "The model sees only what is known at the launch; it is "
                                   "checked on launches it never saw. Not financial advice."], "rule_ids": []}
        hr = _plain(K.boxes_html("hr", d))
        self.assertIn("Prije bondanja: još nema pouzdanog signala", hr)
        self.assertIn("Na zadnjem testu, na pump.fun lansiranjima od 2026-11-25 do 2026-11-26, model nije bio bolji od "
                      "nasumičnog odabira.", hr)
        self.assertEqual(K._tr("hr", "On its latest test, the model was no better than picking at random."),
                         "Na zadnjem testu model nije bio bolji od nasumičnog odabira.")
        ov = _plain(K.overview_finding("hr", d))
        self.assertIn("Na zadnjem testu, na pump.fun lansiranjima", ov)


if __name__ == "__main__":
    unittest.main()
