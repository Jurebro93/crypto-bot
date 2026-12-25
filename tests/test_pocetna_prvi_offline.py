"""9.12. (POCETNA, vlasnik: "Moze oboje napravi odmah"): the first screen of the public home page (/ and /hr: a search
box, then "in a range now", "latest influencer calls" and "market today", each with one sentence and a link) and the
same three blocks on top of the app's Pregled (under the row of four links). A block without fresh data is left out;
the head and JSON-LD of / and /hr do not change. No network.

    python3 -m unittest tests.test_pocetna_prvi_offline
"""
import json
import os
import re
import sqlite3
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ui import landing, naslovnica as N, public  # noqa: E402
from tests import test_naslovnica_offline as TN  # noqa: E402

NOW = int(time.time())
ADDR = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
MINT = "5UUH9RTDiSpq6HKS6bp4NdU9PNJpXRXuiw6ShBTBhgH2"


def prvi(now=NOW, **over):
    """A first screen as ui/naslovnica.prvi_ekran returns it."""
    p = {"ts": now,
         "raspon": {"n": 9, "rows": [{"sym": "TROLL", "slug": "troll", "pol": 0.12},
                                     {"sym": "ALPHA", "slug": "alpha", "pol": 0.44},
                                     {"sym": "ANSEM", "slug": "ansem", "pol": 1.08}]},
         "pozivi": [{"handle": "caller_one", "sym": "TROLL", "r": 0.04, "ts": now - 26 * 3600},
                    {"handle": "second", "sym": "WIF", "r": -0.31, "ts": now - 30 * 3600}],
         "trziste": {"en": {"state": "washed", "label": "Fear, leverage washed out", "color": "#2a78d6",
                            "text": "Fear dominates and many leveraged bets have been wiped out."},
                     "hr": {"state": "washed", "label": "Strah, poluga očišćena", "color": "#2a78d6",
                            "text": "Vlada strah i mnoge oklade s polugom su izbrisane."}},
         "trazi": {"c": [["TROLL", "Troll", "troll", MINT]], "k": ["caller_one", "second"]}}
    p.update(over)
    return p


def head(html):
    return html.split("</head>", 1)[0]


def first_screen(html):
    """From the h1 to the promise that follows the three blocks."""
    return html[html.index("<h1>"):html.index("<section class=ns-intro>")]


def block(html, bid):
    i = html.index(f"<article class=ns-b id={bid}>")
    return html[i:html.index("</article>", i)]


class Public(TN.Base):
    def page(self, lang, p=None):
        landing._STATS.update(ts=time.time(), v=({"prvi": p} if p is not None else {}), busy=True)
        return landing.page_html({}, lang=lang)

    def test_both_languages_search_then_three_blocks(self):
        for lang, want in (("en", ("In a range now · 9 tokens", "Latest influencer calls", "Market today",
                                   "+4%", "−31%", "Fear, leverage washed out", "Search")),
                           ("hr", ("U rasponu sada · 9 tokena", "Zadnji pozivi influencera", "Tržište danas",
                                   "+4 %", "−31 %", "Strah, poluga očišćena", "Traži"))):
            h = self.page(lang, prvi())
            order = [h.index(x) for x in ("<h1>", "id=ns-q", "id=u-rasponu", "id=zadnji-pozivi", "id=trziste",
                                          "<section class=ns-intro>", "id=proizvodi", "id=cijena", "id=pristup")]
            self.assertEqual(order, sorted(order), lang)
            fs = first_screen(h)
            for x in want:
                self.assertIn(x, fs, (lang, x))
            self.assertEqual(fs.count("<li>"), 5, lang)                       # 3 range rows + 2 calls
            self.assertEqual(h.count("<h1"), 1)
            self.assertIn(f"<h1>{N.T[lang]['h1']}</h1>", h)                    # the h1 itself is unchanged
            self.assertIn(N.T[lang]["sub"], h)                                 # the promise and its buttons stay
            self.assertIn(N.T[lang]["cta1"], h)

    def test_each_block_links_to_its_page(self):
        for lang, lst, coin, lb, prof, macro in (
                ("en", "/solana-meme-coins", "/coin/troll", "/influencers", "/influencer/caller_one", "/macro-situation"),
                ("hr", "/hr/solana-meme-coini", "/hr/coin/troll", "/hr/influenceri", "/hr/influencer/caller_one",
                 "/hr/makro-situacija")):
            h = self.page(lang, prvi())
            r, c, m = block(h, "u-rasponu"), block(h, "zadnji-pozivi"), block(h, "trziste")
            self.assertIn(f'class=ns-pl href="{lst}"', r)
            self.assertIn(f'href="{coin}"', r)
            self.assertIn(f'class=ns-pl href="{lb}"', c)
            self.assertIn(f'href="{prof}"', c)
            self.assertIn(f'class=ns-pl href="{macro}"', m)
            for b in (r, c, m):                                               # one sentence and one link each
                self.assertEqual(b.count("class=ns-pl"), 1)
            self.assertIn(f"action={lst}", h)                                 # the search without JavaScript

    def test_missing_or_stale_data_hides_the_block(self):
        ids = {"raspon": "id=u-rasponu", "pozivi": "id=zadnji-pozivi", "trziste": "id=trziste"}
        for lang in ("en", "hr"):
            for key, bid in ids.items():
                h = self.page(lang, prvi(**{key: None}))
                self.assertNotIn(bid, h, (lang, key))
                for other, obid in ids.items():
                    if other != key:
                        self.assertIn(obid, h, (lang, key, other))
            for p in (prvi(raspon=None, pozivi=None, trziste=None), prvi(now=NOW - N.PRVI_MAX_S - 60), None):
                h = self.page(lang, p)
                self.assertNotIn("class=ns-now", h)                          # no block, no empty frame
                self.assertIn("id=ns-q", h)                                   # the search stays
                self.assertIn(N.T[lang]["sub"], h)
            h = self.page(lang, prvi(pozivi=[]))
            self.assertNotIn("id=zadnji-pozivi", h)

    def test_a_stopped_range_job_never_says_zero(self):
        from tokenstranice import podaci
        with mock.patch.object(podaci, "raspon_svjez", return_value=False), \
                mock.patch.object(podaci, "u_rasponu", return_value=[]):
            self.assertIsNone(N.prvi_raspon(NOW))
        with mock.patch.object(podaci, "raspon_svjez", return_value=True), \
                mock.patch.object(podaci, "u_rasponu", return_value=[]):
            r = N.prvi_raspon(NOW)
        self.assertEqual(r, {"n": 0, "rows": []})
        for lang, none in (("en", "No tracked token is in a range right now."),
                           ("hr", "Trenutno nijedan praćeni token nije u rasponu.")):
            fs = first_screen(self.page(lang, prvi(raspon=r)))
            self.assertIn(none, fs)
            self.assertNotRegex(fs, r"· 0 token")
            stale = first_screen(self.page(lang, prvi(raspon=None)))
            self.assertNotIn("id=u-rasponu", stale)

    def test_head_and_json_ld_unchanged(self):
        for lang in ("en", "hr"):
            with_, without = self.page(lang, prvi()), self.page(lang, None)
            self.assertEqual(head(with_), head(without), lang)
            t = N.T[lang]
            hd = head(with_)
            self.assertIn(f"<title>{t['title']}</title>", hd)
            self.assertIn(f'<meta name=description content="{t["desc"]}">', hd)
            canon = "https://memesonar.app" + ("/" if lang == "en" else "/hr")
            self.assertIn(f'<link rel=canonical href="{canon}">', hd)
            for hl, u in (("en", "/"), ("hr", "/hr"), ("x-default", "/")):
                self.assertIn(f'<link rel=alternate hreflang={hl} href="https://memesonar.app{u}">', hd)
            ld = re.findall(r'(?s)<script type="application/ld\+json">(.*?)</script>', with_)
            self.assertEqual(len(ld), 1)
            self.assertEqual(ld, re.findall(r'(?s)<script type="application/ld\+json">(.*?)</script>', without))
            json.loads(ld[0])

    def test_seo_audit_passes_with_the_first_screen(self):
        from ops import seoaudit as A
        for lang in ("en", "hr"):
            h = self.page(lang, prvi())
            _f, issues = A.check(A.BASE + N.href("home", lang), 200, h)
            self.assertEqual(issues, [], (lang, issues))

    def test_no_wallet_address_no_thresholds_no_internal_names(self):
        for lang in ("en", "hr"):
            h = self.page(lang, prvi())
            fs = first_screen(h)
            shown = re.sub(r'(?s)<script type=application/json id=ns-qd>.*?</script>', "", fs)
            self.assertIsNone(ADDR.search(shown), lang)                       # the only address is a coin's, in the search data
            text = TN.visible(fs)
            for x in TN.BANNED:
                self.assertNotIn(x, text, (lang, x))
            t = N.T[lang]
            for k in ("r_p", "r_0", "c_p", "q_ph", "r_hn", "m_h"):
                self.assertEqual(re.findall(r"\d+", t[k]), ["24"] if k == "c_p" else [], (lang, k))   # 24 h: the public delay
            self.assertNotIn("—", text)

    def test_search_box_without_a_new_url(self):
        for lang in ("en", "hr"):
            h = self.page(lang, prvi())
            form = h[h.index("<form class=ns-q"):h.index("</form>", h.index("<form class=ns-q"))]
            self.assertNotIn(" name=", form)                                  # no query string: no new URL to crawl
            self.assertIn(f"placeholder=\"{N.T[lang]['q_ph']}\"", form)
            data = json.loads(re.search(r"(?s)<script type=application/json id=ns-qd>(.*?)</script>", h).group(1))
            self.assertEqual(data["k"], ["caller_one", "second"])
            self.assertIn("ns-qd", h)
            no_data = self.page(lang, prvi(trazi=None))
            self.assertIn("id=ns-q", no_data)                                 # the plain form stays
            self.assertNotIn("id=ns-qd", no_data)
            self.assertNotIn("fetch(", h)                                     # nothing is fetched

    def test_count_without_public_rows_keeps_only_the_first_sentence(self):
        # review 9.12.: tokens in a range, none with a public coin page: no "the closest to the low come first" over
        # a list that is not there
        for lang, gone in (("en", "closest to the low"), ("hr", "najbliže dnu")):
            b = block(self.page(lang, prvi(raspon={"n": 4, "rows": []})), "u-rasponu")
            self.assertIn(N.T[lang]["r_p1"], b)
            self.assertNotIn(gone, b)
            self.assertNotIn("<ul", b)
            self.assertIn("4 token", b)
            self.assertIn(gone, block(self.page(lang, prvi()), "u-rasponu"))      # with rows: both sentences

    def test_search_data_cannot_end_the_script(self):
        # review 9.12.: coin names are written by whoever launched the coin
        bad = "</script><!--<script>x"
        for lang in ("en", "hr"):
            h = self.page(lang, prvi(trazi={"c": [["EVIL", bad, "evil", MINT]], "k": ["caller_one"]}))
            raw = re.search(r"(?s)<script type=application/json id=ns-qd>(.*?)</script>", h).group(1)
            self.assertNotIn("<", raw)
            self.assertEqual(json.loads(raw)["c"][0][1], bad)
            self.assertIn("id=proizvodi", h)
        self.assertIn("if(!q){", N.SEARCH_JS)                                  # "$" or "@" alone opens no coin

    def test_one_or_two_blocks_share_the_width(self):
        # review 9.12.: a partly filled first screen leaves no empty columns on a wide screen
        for keys, n in (((), 3), (("pozivi",), 2), (("pozivi", "trziste"), 1)):
            h = self.page("en", prvi(**{k: None for k in keys}))
            self.assertIn(f"<div class='ns-trio c{n}'>", h)
        self.assertIn(".ns-cl li>span:first-child{min-width:0;display:flex;flex-direction:column}", N.CSS)


def kol_db(path, now=NOW):
    """kol.db: four public accounts and a bot; calls inside and outside the public window."""
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE kols (handle TEXT PRIMARY KEY, name TEXT, followers INTEGER, score REAL, stats TEXT,
        bot INTEGER);
        CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, url TEXT, symbol TEXT, kind TEXT,
        mcap0 REAL, r1h REAL, r24h REAL, max24 REAL, vol_lift REAL, views INTEGER, first_by_kol INTEGER, p0 REAL, bad TEXT,
        pre2h REAL, source TEXT);""")
    for h, score, bot in (("Alpha_Caller", 70, 0), ("beta", 60, 0), ("gamma", 50, 0), ("delta", 40, 0),
                          ("spambot", 90, 1), ("hidden", 30, 0)):
        stats = '{"measured": 10}' if h != "hidden" else '{"measured": 1}'     # "hidden" has no public profile
        con.execute("INSERT INTO kols VALUES (?,?,?,?,?,?)", (h, h, 5000, score, stats, bot))

    def call(i, handle, ts, r24, sym="SYM", source="x"):
        con.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(i), f"T{i}", handle, ts, "u", sym, "call", 1e6, 0.0, r24, 0.3, 1, 100, 1, 1, None, 0, source))
    day = 86400
    call(1, "Alpha_Caller", now - day - 3600, 0.5, "NEWEST")        # newest public call
    call(2, "Alpha_Caller", now - day - 7200, 0.9, "OLDER")         # same account again: skipped
    call(3, "spambot", now - day - 1800, 2.0, "BOT")               # a bot: never
    call(4, "hidden", now - day - 1900, 2.0, "HID")                 # no public profile: never
    call(5, "beta", now - day - 4 * 3600, -0.5, "fuckcoin")         # the word filter keeps it off
    call(6, "gamma", now - day - 5 * 3600, 0.0, "")                 # no symbol: skipped
    call(7, "delta", now - day - 6 * 3600, -0.2, "DLT")
    call(8, "gamma", now - day - 7 * 3600, 0.1, "GMM")
    call(9, "beta", now - 3600, 3.0, "FRESH")                       # inside the 24 h delay: not public yet
    call(10, "delta", now - 5 * day, 1.0, "OLD")                    # outside the window
    con.commit()
    con.close()


class Data(TN.Base):
    def test_latest_calls_public_accounts_after_cost(self):
        kol_db(os.path.join(self.tmp, "kol.db"))
        public._cache.clear()
        got = N.prvi_pozivi(NOW)
        self.assertEqual([c["handle"] for c in got], ["Alpha_Caller", "beta", "delta"])
        self.assertEqual(got[0]["sym"], "NEWEST")
        self.assertAlmostEqual(got[0]["r"], 1.5 * (1 - N.COST) - 1)
        self.assertEqual(got[1]["sym"], "f***")
        self.assertTrue(all(c["ts"] <= NOW - 86400 for c in got))

    def test_latest_calls_none_without_recent_calls(self):
        kol_db(os.path.join(self.tmp, "kol.db"), now=NOW - 10 * 86400)
        self.assertIsNone(N.prvi_pozivi(NOW))
        os.remove(os.path.join(self.tmp, "kol.db"))
        self.assertIsNone(N.prvi_pozivi(NOW))

    def test_in_range_count_and_rows_with_a_public_page(self):
        from tokenstranice import podaci
        rows = [{"mint": f"M{i}", "simbol": s, "polozaj": i / 10} for i, s in enumerate(
            ("A", "B", "", "D", "E", "F", "G", "H"))]
        slugs = {f"M{i}": f"s{i}" for i in (0, 2, 3, 4, 5, 6, 7)}             # M1 has no public page
        with mock.patch.object(podaci, "raspon_svjez", return_value=True), \
                mock.patch.object(podaci, "u_rasponu", return_value=rows), \
                mock.patch.object(public, "coin_slugs", return_value=slugs):
            r = N.prvi_raspon(NOW)
        self.assertEqual(r["n"], 8)                                           # the ONE count of the site
        self.assertEqual([x["sym"] for x in r["rows"]], ["A", "D", "E", "F", "G"])
        self.assertEqual(len(r["rows"]), N.PRVI_RASPON_N)

    def test_market_state_first_sentence_or_nothing(self):
        from makrosit import tumac
        sm = {"en": {"state": "calm", "label": "Calm", "text": "No strong warning sign. Second sentence."},
              "hr": {"state": "calm", "label": "Mirno", "text": "Nema jakog znaka upozorenja. Druga rečenica."}}
        with mock.patch.object(tumac, "load", return_value={"M": {}, "en": ([], sm["en"]), "hr": ([], sm["hr"])}):
            m = N.prvi_trziste(NOW)
        self.assertEqual(m["hr"]["text"], "Nema jakog znaka upozorenja.")
        self.assertEqual(m["en"]["label"], "Calm")
        self.assertEqual(m["en"]["color"], "#16a34a")
        self.assertEqual(m["en"]["reasons"], [])                              # calm: its readings stay on the macro page
        with mock.patch.object(tumac, "load", return_value={"M": {}, "en": ([], sm["en"]), "hr": ([], None)}):
            self.assertIsNone(N.prvi_trziste(NOW))                            # fewer than 3 fresh cards
        hot = {"state": "washed", "label": "Fear", "text": "Fear dominates. More.", "reasons": ["a", "b", "c"]}
        with mock.patch.object(tumac, "load", return_value={"M": {}, "en": ([], hot), "hr": ([], hot)}):
            m = N.prvi_trziste(NOW)
        self.assertEqual(m["hr"]["reasons"], ["a", "b"])                      # the macro page's reasons, at most two
        fs = first_screen(Public.page(self, "en", prvi(trziste=m)))
        self.assertIn("<ul class=ns-why><li>A</li><li>B</li></ul>", fs)

    def test_search_data(self):
        from ui import coins
        crow = [{"slug": "troll", "symbol": "TROLL", "name": "Troll", "mint": MINT},
                {"slug": "bad", "symbol": "fuckit", "name": "x", "mint": "m2"}, {"slug": None, "symbol": "X"}]
        infl = [{"handle": "caller_one"}, {"handle": "second"}]
        with mock.patch.object(coins, "shown", return_value=crow), mock.patch.object(public, "influencers",
                                                                                    return_value=infl):
            d = N.prvi_trazi()
        self.assertEqual(d, {"c": [["TROLL", "Troll", "troll", MINT]], "k": ["caller_one", "second"]})
        with mock.patch.object(coins, "shown", return_value=[]), mock.patch.object(public, "influencers",
                                                                                  return_value=[]):
            self.assertIsNone(N.prvi_trazi())

    def test_background_count_carries_the_first_screen(self):
        with mock.patch.object(N, "prvi_ekran", return_value=prvi()) as pe:
            v = landing.compute()
        pe.assert_called_once()
        self.assertEqual(v["prvi"]["raspon"]["n"], 9)

    def test_one_broken_part_costs_only_itself(self):
        with mock.patch.object(N, "prvi_raspon", side_effect=RuntimeError("x")), \
                mock.patch.object(N, "prvi_pozivi", return_value=[{"handle": "a", "sym": "B", "r": 0.1, "ts": NOW}]), \
                mock.patch.object(N, "prvi_trziste", return_value=None), \
                mock.patch.object(N, "prvi_trazi", return_value=None):
            p = N.prvi_ekran(NOW)
        self.assertIsNone(p["raspon"])
        self.assertEqual(p["pozivi"][0]["handle"], "a")
        self.assertEqual(p["ts"], NOW)


# ---------- the app's Pregled ---------------------------------------------------------------------------------------

from tests import test_pregled_svjeze_offline as PSV  # noqa: E402
from ui import pocetna, pregledsvjeze as PS  # noqa: E402

RANGE_ROWS = [{"mint": f"Mint{i}", "simbol": f"R{i}", "polozaj": i / 10, "sirina": 0.4, "traje_s": 3 * 86400,
               "hodova": 2, "povijest": {"zavrseno": 1, "dolje": 0}} for i in range(7)]
MARKET = prvi()["trziste"]


class Pregled(PSV.Base):
    def page(self, rows=RANGE_ROWS, svjez=True, market=MARKET):
        from tokenstranice import podaci
        with mock.patch.object(podaci, "raspon_svjez", return_value=svjez), \
                mock.patch.object(podaci, "u_rasponu", return_value=rows), \
                mock.patch.object(N, "prvi_trziste", return_value=market):
            return super().page()

    def test_open_blocks_then_the_rest_folded(self):
        # 25.12. (vlasnik odobrio kraći Pregled): open are the fresh blocks; the range and the market moved into the fold
        h = self.page()
        i = [h.index(x) for x in ("class=pg-4", "Upravo sada", "Tokeni koji se sada miču", "Svježi pozivi influencera",
                                  "<details class=pg-sve", "U rasponu sada", "Tržište danas", "Novčanici koji kupuju prije pumpe")]
        self.assertEqual(i, sorted(i))
        self.assertEqual(h.count("Svježi pozivi influencera"), 1)            # moved up, not shown twice
        calls = h[h.index("Svježi pozivi influencera"):h.index("<details class=pg-sve")]
        self.assertLessEqual(calls.count('class="ms-row'), PS.N_OPEN)
        self.assertGreater(calls.count('class="ms-row'), 0)
        rng = h[h.index("U rasponu sada"):h.index("Tržište danas")]
        self.assertIn('href="/tokens?t=raspon"', rng)                         # the app page that lists them
        self.assertIn("U rasponu je 7 tokena. Prvi su oni najbliže dnu.", rng)
        self.assertEqual(rng.count('href="/token/Mint'), pocetna.TRIO_RASPON_N)
        mk = h[h.index("Tržište danas"):h.index("Novčanici koji kupuju prije pumpe")]
        self.assertEqual(mk.count('href="/trziste?v=makro"'), 2)               # 25.12.: the app's own view, once per language
        self.assertNotIn("makro-situacija", mk)
        for x in ("Strah, poluga očišćena",
                  "Fear, leverage washed out", "translate=no"):
            self.assertIn(x, mk)
        self.assertIn('href="/kol"', calls)                                   # the influencer page of the app

    def test_missing_or_stale_data_hides_the_block(self):
        h = self.page(svjez=False, rows=[], market=None)
        self.assertNotIn("U rasponu sada", h)
        self.assertNotIn("Tržište danas", h)
        self.assertNotRegex(h, r"\b0 tokena")
        self.assertIn("Svježi pozivi influencera", h)
        h = self.page(rows=[])
        self.assertIn("Trenutno nijedan praćeni token nije u rasponu.", h)   # fresh data, really none

    def test_english_without_a_translation_call(self):
        from ui import i18n
        tok = i18n.LANG.set("en")
        try:
            from ui import tokens
            body = (pocetna.raspon_blok(svjez=True, rows=[]) + pocetna.trziste_blok(m=MARKET)
                    + f"<p class=pg-a>{tokens.raspon_head(7)}</p><p class=pg-a>{tokens.raspon_head(21)}</p>")
            out = i18n.translate(body)
            missing = i18n.last_missing()
        finally:
            i18n.LANG.reset(tok)
        self.assertIn("In a range now", out)
        self.assertIn("Market today", out)
        self.assertIn("No tracked token is in a range right now.", out)
        self.assertIn("7 tokens are in a range.", out)
        self.assertEqual(missing, 0)                                          # every new segment has a static English

    def test_cadence_follows_the_setting(self):
        from ops import drustveni
        from ui import redak as R
        with mock.patch.object(pocetna, "kol_row", return_value=R.row("x")), \
                mock.patch.object(drustveni, "notice_dates", return_value=(None, None)):
            with mock.patch.dict(os.environ, {"SOCIAL_WINDOW": "", "SOCIAL_EVERY_D": "3"}):
                self.assertIn("Influenceri: osvježava se svaki dan.", pocetna.kol_later_row())
            with mock.patch.dict(os.environ, {"SOCIAL_WINDOW": "1", "SOCIAL_EVERY_D": "3"}):
                h = pocetna.kol_later_row()
            self.assertIn("osvježava se jednom u 3 dana", h)
            self.assertNotIn("5 dana", h)
        self.assertEqual(pocetna._cadence(1), "svaki dan")
        self.assertEqual(pocetna._cadence(5), "jednom u 5 dana")
        self.assertEqual(pocetna._cadence(0.25), "svakih 6 h")
        self.assertIsNone(pocetna._cadence(None))


class PregledEmpty(PSV.Base):
    SEED = False

    def test_nothing_fresh_says_so(self):
        # 25.12.: the calls are again one of first_screen's own blocks (they were shown higher up from 9.12.)
        html, _fold, _act = PS.first_screen(self.now, d={})
        self.assertIn("class=pg-none", html)
        call = {"handle": "a", "mint": "M", "ts": self.now, "symbol": "S", "move": None, "mcap": None}
        with mock.patch.object(PS, "pozivi", return_value=[call]), mock.patch.object(PS, "_call_reason", return_value="a"):
            html, _fold, _act = PS.first_screen(self.now, d={})
        self.assertNotIn("class=pg-none", html)
        self.assertIn("Svježi pozivi influencera", html)


if __name__ == "__main__":
    unittest.main()
