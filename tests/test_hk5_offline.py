"""HK5 (9.12.2026): the judges' page /hackathon and the token check, offline.

Covered: the headline finding under the title (from the tracker's complete-cohort row "all" at 7 days, with its n
and no start date; the collecting sentence below the tracker's smallest group or for a row that is not whole; never the
spec's sample numbers) and the two buttons "Open the tracker" and "Check a token" (to the form on the page, only when
the form is there). The sentence on alive above or below the graduation price (the oldest ripe age, counts that add
up to their n, nothing while no age is ripe). The source under each tile and chart (CoinGecko onchain OHLCV with the
GeckoTerminal mark, "known for X of Y" from the coverage only on a filled tile), the criteria index whose every link
lands on a section of the page, the sum of the calls the CoinGecko table shows, and no "credit", cost or setting name
anywhere on the page. The one-click examples (a rug in the first 6 hours, a graduation from a wallet with earlier graduations): on
/hackathon only as links that carry the kind (?example=rug), never an address and never ?pool=; no link for an example
that does not exist; the check resolves the kind from the tracker's summary and checks nothing for an unknown one.
"""
import html as html_lib
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from tests import test_lt2_check_offline as LC  # noqa: E402
from tests.test_lt2_check_offline import hk_main, hk_part, summary_with, wallet  # noqa: E402
from ui import hackathon as H  # noqa: E402
from ui import ltcheck as P  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64)"
H_MIN = H._min_n()
B58 = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


class Examples(LC.HkBase):
    def with_examples(self, rug="rug", creator=("cr", 4)):
        self.rug = wallet(rug) if rug else None
        self.cr = wallet(creator[0]) if creator else None
        self.block["examples"] = {"rug": self.rug,
                                  "creator": {"pool": self.cr, "prior": creator[1]} if creator else None}

    def test_two_links_under_the_form_with_the_kind_only(self):
        self.with_examples()
        for lang, rug, cr in (("en", "A rug in the first 6 hours →", "From a wallet with 4 earlier graduations →"),
                              ("hr", "Rug u prvih 6 sati →", "Od novčanika s 4 ranija bondanja →")):
            html = self.page(lang)
            # 9.12. (HK-STRANICE): the form is block 2 of the page, above the winners and the answers
            lead = hk_main(html).split("<div id=hk-try>", 1)[1].split("<h2 ", 1)[0]
            path = P.PATHS[lang]
            self.assertIn(f'<a href="{path}?example=rug" rel=nofollow>{rug}</a>', lead)
            self.assertIn(f'<a href="{path}?example=creator" rel=nofollow>{cr}</a>', lead)
            self.assertLess(lead.index("<form class=hk-form"), lead.index("?example=rug"))   # under the form
            for addr in (self.rug, self.cr):
                self.assertNotIn(addr, html)
            self.assertNotIn("?pool=", html)
            self.assertIsNone(B58.search(hk_main(html)), lang)
            self.assertEqual(html.count(f'href="{path}"'), 3)       # the two lines the page already had + the bar
            self.assertEqual(lead.count("<h3>"), 1)
            self.assertEqual(hk_part(html, "answers", "numbers").count("<h3>"), 2)   # the two key charts

    def test_no_link_for_an_example_that_does_not_exist(self):
        for ex in ({"rug": None, "creator": None}, None, {"rug": "not an address", "creator": {"pool": "x"}}):
            if ex is None:
                self.block.pop("examples", None)                     # a copy computed before HK5
            else:
                self.block["examples"] = ex
            for lang in ("en", "hr"):
                html = self.page(lang)
                self.assertNotIn("?example=", html, ex)
                self.assertNotIn("<p class=hk-ex>", html, ex)
        self.with_examples(creator=None)
        html = self.page("en")
        self.assertIn("?example=rug", html)
        self.assertNotIn("?example=creator", html)
        for prior in (0, True, "4", None):                            # a count that is not a whole number above 0
            self.with_examples(rug=None, creator=("cr", prior))
            html = self.page("en")
            self.assertNotIn("?example=", html, prior)

    def test_croatian_forms_of_the_count(self):
        ex = {"rug": None}
        for n, want in ((1, "s 1 ranijim bondanjem"), (3, "s 3 ranija bondanja"), (5, "s 5 ranijih bondanja"),
                        (21, "s 21 ranijim bondanjem"), (12, "s 12 ranijih bondanja")):
            ex["creator"] = (wallet("cr"), n)
            (_h, label), = P.example_links("hr", ex)
            self.assertIn(want, label, n)
        ex["creator"] = (wallet("cr"), 1)
        self.assertEqual(P.example_links("en", ex)[0][1], "From a wallet with 1 earlier graduation")

    def test_the_check_page_resolves_the_kind_and_shows_the_links(self):
        self.with_examples()
        seen = []

        def fake_check(text=None, **kw):
            seen.append((text, kw.get("pool")))
            raise RuntimeError("stop here")                          # the page answers with its calm sentence
        with summary_with(self.block), mock.patch.object(K, "check", fake_check):
            for kind, pool in (("rug", self.rug), ("creator", self.cr)):
                code, body = P.handle("GET", P.PATHS["en"], {"example": kind}, None, "1.2.3.4", UA, "en")
                self.assertEqual(code, 200)
                self.assertEqual(seen[-1], (None, pool))
            n = len(seen)
            for qs in ({"example": "alive30"}, {"example": ""}, {"example": "rug" * 50}, {}):
                code, body = P.handle("GET", P.PATHS["hr"], qs, None, "1.2.3.4", UA, "hr")
                html = body.decode()
                self.assertEqual(code, 200)
                self.assertIn('method=post action="/hr/provjera-bondanja"', html)   # the empty form
            self.assertEqual(len(seen), n)                            # nothing was checked
            self.assertIn(f'href="{P.PATHS["hr"]}?example=rug"', html)
            self.assertIn(f'href="{P.PATHS["hr"]}?example=creator"', html)
        self.block["examples"] = {"rug": None, "creator": None}
        with summary_with(self.block), mock.patch.object(K, "check", fake_check):
            html = P.handle("GET", P.PATHS["en"], {"example": "rug"}, None, "1.2.3.4", UA, "en")[1].decode()
            self.assertEqual(len(seen), n)                            # no such graduation: the form, no check
            self.assertNotIn("?example=", html)


def ph1(html):
    return html.split("<section class=ph1>", 1)[1].split("</section>", 1)[0]


class Headline(LC.HkBase):
    def all_row(self, **kw):
        row = next(r for r in self.block["rugs"]["rows"] if r["key"] == "all")
        row.update(kw)
        return row

    def test_the_sentence_reads_the_complete_cohort_row(self):
        self.all_row(n=200, rug=50, slow=120, alive=30)
        en, hr = ph1(self.page("en")), ph1(self.page("hr"))
        self.assertIn("<p class=hk-lede>Of 100 graduations we followed for 7 days, 25 rugged in the first 6 hours, 60 "
                      "died slowly and 15 still trade after 7 days (n = 200, graduations seen from the start).</p>", en)
        self.assertIn("<p class=hk-lede>Od 100 bondanja koja smo pratili 7 dana, 25 doživjelo je rug u prvih 6 sati, "
                      "60 umrlo je polako, a 15 se još trguje nakon 7 dana (n = 200, bondanja viđena od početka).</p>",
                      hr)
        self.assertLess(en.index("</h1>"), en.index("hk-lede"))
        self.assertLess(en.index("hk-lede"), en.index("hk-btns"))     # the sentence, then the buttons
        # the contract's own row: 255 / 345 / 40 of 640 add up to 100 after rounding (40 / 54 / 6)
        self.all_row(n=640, rug=255, slow=345, alive=40)
        self.assertIn("40 rugged in the first 6 hours, 54 died slowly and 6 still trade after 7 days (n = 640,",
                      ph1(self.page("en")))
        self.all_row(n=1234, rug=1000, slow=233, alive=1)
        self.assertIn("less than 1 still trade after 7 days (n = 1,234,", ph1(self.page("en")))
        self.assertIn("(n = 1.234, bondanja", ph1(self.page("hr")))
        for lang in ("en", "hr"):                                     # no start date in the sentence
            lede = re.search(r"<p class=hk-lede>([^<]*)</p>", ph1(self.page(lang))).group(1)
            self.assertNotRegex(lede, r"20\d\d|since|\d\. \d")   # no year, no "since", no HR date

    def test_too_few_or_not_whole_is_the_collecting_sentence(self):
        bad = [dict(n=H_MIN - 1, rug=1, slow=H_MIN - 3, alive=1), dict(n=100, rug=50, slow=40, alive=11),
               dict(n=100, rug=True, slow=59, alive=40), dict(n=100, rug=-1, slow=61, alive=40),
               dict(n=100, rug=None, slow=60, alive=40), dict(n=100.0, rug=50, slow=40, alive=10)]
        for row in bad:
            self.all_row(**row)
            for lang in ("en", "hr"):
                head = ph1(self.page(lang))
                self.assertIn(f"<p class=hk-lede>{H.T[lang]['hl_wait']}</p>", head, row)
                self.assertNotIn(" of 100" if lang == "en" else " od 100", head, row)
        self.block["rugs"]["rows"] = [r for r in self.block["rugs"]["rows"] if r["key"] != "all"]
        self.assertIn(H.T["en"]["hl_wait"], ph1(self.page("en")))
        self.block["rugs"] = "not a dict"
        self.assertIn(H.T["en"]["hl_wait"], ph1(self.page("en")))
        for lang in ("en", "hr"):                                      # without the LT2 part: the page of before
            self.assertNotIn("hk-lede", ph1(self.page(lang, block=None)))

    def test_never_the_sample_numbers_of_the_spec(self):
        for lang in ("en", "hr"):
            for k in ("hl", "hl_wait"):
                self.assertEqual(re.findall(r"\d+", H.T[lang][k]), ["100", "7", "6", "7"] if k == "hl" else
                                 ["6", "7", "7"], (lang, k))
        for row in (dict(n=3, rug=1, slow=1, alive=1), None):
            if row:
                self.all_row(**row)
            else:
                self.block["rugs"] = {}
            for lang in ("en", "hr"):
                self.assertNotRegex(ph1(self.page(lang)), r"\b(31|63|650)\b")

    def test_two_buttons_and_the_form_they_lead_to(self):
        for lang, live, check in (("en", "Open the tracker", "Check a token"), ("hr", "Otvori tracker", "Provjeri token")):
            html = self.page(lang)
            head = ph1(html)
            self.assertIn(f'<a class=p href="{H.TRACKER[lang]}">{live}</a>', head)
            self.assertIn(f'<a class=p href="#hk-try">{check}</a>', head)
            self.assertLess(head.index(live), head.index(check))
            self.assertEqual(hk_main(html).count("id=hk-try"), 1)
            self.assertIn("<form class=hk-form", hk_main(html).split("id=hk-try", 1)[1])
            old = self.page(lang, block=None)   # 9.12. (HK-STRANICE): the form is on the page without the LT2 part too
            self.assertIn(f'<a class=p href="#hk-try">{check}</a>', ph1(old))
            self.assertIn(f'<a class=p href="{H.TRACKER[lang]}">{live}</a>', ph1(old))
            with mock.patch.object(H, "_try", return_value=""):        # no form: the button goes to the check page
                self.assertIn(f'<a class=p href="{P.PATHS[lang]}">{check}</a>', ph1(self.page(lang, block=None)))
            with mock.patch.object(H, "_check_page", return_value=None), \
                    mock.patch.object(H, "_try", return_value=""):    # no check module: no button at all
                self.assertNotIn(check, ph1(self.page(lang, block=None)))


class JudgeCheck14(LC.HkBase):
    """14.12. (three checks the day before the deadline), the judges' page: no promise of 30, 60 and 90-day numbers
    that are not there yet, the demo as a button under the title, why the counts of alive at 7 days differ between
    blocks, each stored read in its own row with where it is used, and the first buyers among the Solana reads."""

    VIDEO = "https://video.example/watch/1"

    def test_the_question_does_not_promise_ages_still_being_collected(self):
        en, hr = ph1(self.page("en")), ph1(self.page("hr"))
        self.assertIn("still alive after 1 hour, 1 day and 7 days (30, 60 and 90 days are still being collected), "
                      "how they die", en)
        self.assertIn("još živo nakon 1 sata, 1 dana i 7 dana (30, 60 i 90 dana još se skuplja), kako umiru", hr)
        for gone in ("7 days and 30, 60 and 90 days", "7 dana te 30, 60 i 90 dana"):
            self.assertNotIn(gone, en + hr)

    def test_the_demo_is_a_button_under_the_title(self):
        for lang, label, check in (("en", "Watch the demo (under 3 min)", "Check a token"),
                                   ("hr", "Pogledaj demo (do 3 min)", "Provjeri token")):
            with mock.patch.dict(os.environ, {"HACKATHON_VIDEO_URL": self.VIDEO}):
                html = self.page(lang)
            head = ph1(html)
            btn = f'<a href="{self.VIDEO}" target=_blank rel="noopener">{label}</a>'
            self.assertIn(btn, head.split("<div class=hk-btns>", 1)[1].split("</div>", 1)[0])
            self.assertLess(head.index(check), head.index(btn))                     # after the two main buttons
            self.assertLess(head.index(btn), head.index(H.REPO_URL))
            self.assertEqual(hk_main(html).count(f'href="{self.VIDEO}"'), 2)        # the button and the judges' line
            for bad in ("", "http://video.example/1", "javascript:alert(1)", 'https://x.example/"><b>'):
                with mock.patch.dict(os.environ, {"HACKATHON_VIDEO_URL": bad}):
                    self.assertNotIn(label, self.page(lang), bad)

    def test_why_the_counts_of_alive_at_7_days_differ(self):
        why = {"en": "The counts of alive at 7 days differ a little between the blocks of this page, because each "
                     "rests on its own group:",
               "hr": "Broj živih nakon 7 dana malo se razlikuje među dijelovima ove stranice jer svaki počiva na "
                     "svojoj skupini:"}
        for lang in ("en", "hr"):
            lead = hk_part(self.page(lang), "answers", "numbers")
            self.assertEqual(lead.count(f"<p class=hk-note id=why7>{why[lang]}"), 1, lang)   # the headline's anchor
            self.assertLess(lead.index("<p class=hk-bl>"), lead.index(why[lang]))    # right under that sentence
            note = lead.split(why[lang], 1)[1].split("</p>", 1)[0]
            for part in (("read in minutes", "no price at exactly that age", "from when we first saw it") if lang == "en"
                         else ("pročitano u minutama", "nema cijenu točno u toj dobi", "prvi put vidjeli")):
                self.assertIn(part, note)                              # the three groups, each named
        self.block["below"]["cps"][2]["ripe"] = False                 # the sentence is about 3 days: no such note
        for lang in ("en", "hr"):
            lead = hk_part(self.page(lang), "answers", "numbers")
            self.assertIn("<p class=hk-bl>", lead)
            self.assertNotIn(why[lang], lead)

    def test_the_headline_links_to_the_note_on_the_7_day_counts(self):
        # 14.12. (second round): the headline's "still trade after 7 days" sits far above the note that says why the
        # counts of alive at 7 days differ; a few words under it link to that note on the same page
        link = {"en": "Why the counts of alive at 7 days differ a little on this page",
                "hr": "Zašto se broj živih nakon 7 dana malo razlikuje na ovoj stranici"}
        row = next(r for r in self.block["rugs"]["rows"] if r["key"] == "all")
        row.update(n=200, rug=50, slow=120, alive=30)
        for lang in ("en", "hr"):
            html = self.page(lang)
            self.assertIn(f'<p class=hk-note><a href="#why7">{link[lang]} ↓</a></p>', ph1(html))
            self.assertEqual(html.count(" id=why7>"), 1, lang)
            self.assertLess(html.index('href="#why7"'), html.index(" id=why7>"))
            lede = re.search(r"<p class=hk-lede>([^<]*)</p>", ph1(html)).group(1)
            self.assertNotIn(link[lang], lede)                         # the sentence itself is unchanged
        self.block["below"]["cps"][2]["ripe"] = False                 # no note on 7 days: no link to it
        for lang in ("en", "hr"):
            self.assertNotIn("#why7", self.page(lang))
        self.block["below"]["cps"][2]["ripe"] = True
        row.update(n=H_MIN - 1, rug=1, slow=H_MIN - 3, alive=1)       # the collecting sentence: no link
        self.assertNotIn('href="#why7"', self.page("en"))

    def test_the_pools_in_the_store_are_told_apart_from_the_graduations(self):
        # 14.12. (second round): 16,288 pools next to 13,827 graduations; the line says what the larger number counts
        en, hr = html_lib.unescape(self.solana("en", self.AN)), html_lib.unescape(self.solana("hr", self.AN))
        self.assertIn("4,421 of the 16,288 pools in the store. 12 of those 4,421 still had a mint or freeze authority "
                      "set. The store holds more pools than the tracker counts graduations: a token counts once, by its "
                      "first pool, and only with a price path and a starting market value that fits a graduation.", en)
        self.assertIn("U bazi je više poolova nego što tracker broji bondanja: token se broji jednom, po prvom poolu, i "
                      "samo s putanjom cijene i početnom tržišnom vrijednošću koja odgovara bondanju.", hr)

    def cg(self, lang, collect):
        from longtail import paused
        u = {"jobs": {"live": 1000, "hist": 234}, "days": [["2026-12-01", 1]]}
        cfg = {"paused_since": "2026-12-08", "collect": collect}
        with mock.patch.object(H, "_usage", return_value=u), mock.patch.object(H, "_job_calls", return_value={}), \
                mock.patch.object(paused, "config", return_value=cfg):
            html = H._coingecko(lang)
        return [tuple(html_lib.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", r))
                for r in re.findall(r"<tr>(.*?)</tr>", html)]

    def test_each_stored_read_has_its_row_and_only_a_paused_one_says_so(self):
        rows = self.cg("en", {"seconds": False, "holders": True, "trending": False})
        by = {r[0]: r[1] for r in rows if len(r) == 3}
        self.assertEqual(by["/tokens/{token}/holders_chart"],     # collected (again since 10.12.): no pause note
                         "Holder counts over time: the holder-growth row among the conditions on “What to do now”")
        self.assertEqual(by["/networks/solana/trending_pools"],
                         "CoinGecko's trending list: the trending row among the conditions on “What to do now” "
                         "(collection paused since 8 Dec 2026)")
        self.assertEqual(by["/pools/{pool}/ohlcv/second"],
                         "Second candles of the first 15 minutes: stored, not shown on any page (collection paused "
                         "since 8 Dec 2026)")
        text = " ".join(" ".join(r) for r in rows)
        self.assertEqual(text.count("not shown on any page"), 1)      # said of the second candles only
        self.assertEqual(text.count("counted in the rows above"), 3)
        live = next(r for r in rows if r and r[0].startswith("/onchain/pools/megafilter · /networks/solana/pools/"))
        self.assertIn("/tokens/{token}/top_holders", live[0])
        self.assertIn("the largest-holder share where the Solana node refused that read", live[1])
        self.assertNotIn("paused", " ".join(" ".join(r) for r in self.cg(
            "en", {"seconds": True, "holders": True, "trending": True})))
        hr = {r[0]: r[1] for r in self.cg("hr", {"seconds": False, "holders": False, "trending": False}) if len(r) == 3}
        self.assertEqual(hr["/tokens/{token}/holders_chart"],
                         "Broj holdera kroz vrijeme: redak o rastu broja holdera među uvjetima na stranici „Što sada” "
                         "(prikupljanje stoji od 8. 12. 2026.)")
        self.assertIn("ne prikazuje se ni na jednoj stranici (prikupljanje stoji od", hr["/pools/{pool}/ohlcv/second"])

    AN = {"wallets_basis": {"n_graduations": 13649, "first_n": 10},
          "inventory": [{"source": "tracker", "what": "graduations with their first buyers (the first 10 per token)",
                         "rows": 13649},
                        {"source": "coingecko", "what": "first buyers from CoinGecko's trades read back to the "
                                                        "graduation", "rows": 1938},
                        {"source": "solana", "what": "first buyers from Solana's transaction history, read from the "
                                                     "bonding moment", "rows": 11711}]}

    def solana(self, lang, an, **counts):
        c = dict({"pools": 16288, "auth": 4421, "auth_on": 12, "rpc_holders": 0, "cg_holders": 628}, **counts)
        with mock.patch.object(H, "solana_counts", return_value=c):
            return H._solana(lang, None, an)

    def test_the_first_buyers_lead_the_direct_solana_reads(self):
        from longtail import hkanaliza   # the row the page looks for is the one the analysis writes
        chain = [(src, what) for _key, src, what in hkanaliza.FB_SOURCE_INV if src == H.FB_CHAIN[0]]
        self.assertEqual(len(chain), 1)
        self.assertTrue(chain[0][1].startswith(H.FB_CHAIN[1]), chain)
        self.assertEqual(self.AN["inventory"][2]["what"], chain[0][1])
        html = self.solana("en", self.AN)
        items = re.findall(r"<li>(.*?)</li>", html.split("<ul>", 1)[1].split("</ul>", 1)[0])
        # the count is the one read from the chain (11,711), not every graduation with first buyers (13,649)
        self.assertEqual(items[0], "the first 10 buyers of a graduation, read from the pool&#x27;s own transaction "
                                   "history on Solana: 11,711 graduations so far. "
                                   '<a href="/hackathon/wallets">See Wallets →</a>')
        self.assertTrue(items[1].startswith("mint and freeze authority of the token: 4,421 of the 16,288 pools"))
        self.assertEqual(html_lib.unescape(items[2]), "share held by the largest accounts: no pool has this read from "
                                                      "the Solana node so far (the public node rate-limits it).")
        self.assertNotIn(": 0 pools", html)
        self.assertNotIn("13,649", html)
        hr = self.solana("hr", self.AN)
        self.assertIn("prvih 10 kupaca bondanja, pročitanih iz povijesti transakcija samog poola na Solani: dosad "
                      '11.711 bondanja. <a href="/hr/hackathon/novcanici">Vidi Novčanike →</a>', hr)
        self.assertIn("zasad nijedan pool nema to čitanje sa Solana čvora", hr)
        self.assertIn("share held by the largest accounts: 37 pools.", self.solana("en", self.AN, rpc_holders=37))
        # no row of chain-read first buyers (or no analysis): no such line, the rest as before
        only_cg = dict(self.AN, inventory=self.AN["inventory"][:2])
        for an in (None, {}, only_cg, dict(self.AN, wallets_basis=None), dict(self.AN, inventory="x")):
            html = self.solana("en", an)
            self.assertNotIn("first 10 buyers", html)
            self.assertIn("mint and freeze authority", html)
        alone = self.solana("en", self.AN, auth=0, auth_on=0)          # nothing else read directly yet
        self.assertIn("<ul><li>the first 10 buyers of a graduation", alone)
        self.assertNotIn("So far no pool in the store has a direct Solana read", alone)
        self.assertIn("So far no pool in the store has a direct Solana read", self.solana("en", None, auth=0))


class BelowSentence(LC.HkBase):
    def line(self, lang="en"):
        m = re.search(r"<p class=hk-bl>(.*?)</p>", hk_part(self.page(lang), "answers", "numbers"))
        return m.group(1) if m else None

    def test_the_oldest_ripe_age_with_counts_that_add_up(self):
        en = self.line("en")
        self.assertTrue(en.startswith("Alive, but below the graduation price? At 7 days, of 640 graduations seen from "
                                      "the start and old enough: 22 at or above their graduation price, 48 alive below "
                                      "it, 570 dead. "), en)
        self.assertIn(f'<a href="{H.TRACKER["en"]}#below">1, 3 and 7 days on the tracker →</a>', en)
        hr = self.line("hr")
        self.assertIn("Nakon 7 dana, od 640 bondanja viđenih od početka i dovoljno starih: 22 na cijeni pri bondanju "
                      "ili iznad nje, 48 živo ispod nje, 570 mrtvo.", hr)
        self.assertIn(f'href="{H.TRACKER["hr"]}#below"', hr)
        nums = [int(x.replace(",", "")) for x in re.findall(r"(?<![\d,])\d[\d,]*(?=\s(?:graduations|at or|alive|dead))",
                                                              en)]
        self.assertEqual(nums[0], sum(nums[1:]))                     # 640 = 22 + 48 + 570

    def test_an_unripe_or_unreadable_age_falls_back_or_says_nothing(self):
        cps = self.block["below"]["cps"]
        cps[2]["ripe"] = False
        self.assertIn("At 3 days, of 980 graduations", self.line())
        cps[2]["ripe"] = True
        cps[2]["dead"] = 571                                          # does not add up to its n
        self.assertIn("At 3 days, of 980 graduations", self.line())
        for c in cps:
            c["ripe"] = False
        self.assertIsNone(self.line())
        for c in cps:
            c.update(ripe=True, n=H_MIN - 1, above=1, below=1, dead=H_MIN - 3)   # ripe flag, but fewer than the group
        self.assertIsNone(self.line())
        self.block.pop("below")                                       # a copy computed before HK5
        self.assertIsNone(self.line())
        self.assertIsNone(self.line("hr"))


def tiles(html):
    return [tuple(html_lib.unescape(x) for x in m) for m in TILE.findall(hk_part(html, "answers", "numbers"))]


TILE = re.compile(r"<div><b(?: class=f)?>([^<]*)</b><span>([^<]*)</span><small>([^<]*)</small>"
                  r"<em class=hk-src>([^<]*)</em></div>")


class Sources(LC.HkBase):
    def test_every_tile_names_its_source(self):
        en = tiles(self.page("en"))
        self.assertEqual([x[3] for x in en], [
            "Source: CoinGecko onchain OHLCV (GeckoTerminal), hourly candles",
            "Source: CoinGecko onchain OHLCV (GeckoTerminal), hourly candles",
            "Source: CoinGecko onchain OHLCV (GeckoTerminal), daily candles · known for 1,340 of 1,400",
            "Source: CoinGecko onchain OHLCV (GeckoTerminal), minute candles · known for 2,085 of 2,100",
            # 14.12. (judge check): the creator was READ for that many; how many have a known wallet is another,
            # smaller number (the tracker's "whose creator we know"), so this line does not say "known for"
            "Source: CoinGecko onchain token info and the token's curve account on Solana · creator read for 11,320 "
            "of 11,398"])
        hr = tiles(self.page("hr"))
        self.assertEqual(hr[4][3], "Izvor: CoinGecko onchain podaci o tokenu i račun krivulje tokena na Solani · "
                                   "kreator pročitan za 11.320 od 11.398")
        self.assertEqual(hr[3][3], "Izvor: CoinGecko onchain OHLCV (GeckoTerminal), minutne svijeće · poznato za 2.085 "
                                   "od 2.100")
        self.assertEqual(len(hr), 5)
        # an empty tile already says "known for X of Y" in its own line: the source line does not say it twice
        self.block["rugs"]["share6h"]["n"] = H_MIN - 1
        rug = tiles(self.page("en"))[3]
        self.assertEqual(rug[2], "known for 2,085 of 2,100")
        self.assertEqual(rug[3], "Source: CoinGecko onchain OHLCV (GeckoTerminal), minute candles")
        self.block["coverage"] = {"rug": {"due": 0, "done": 0}, "creator": {"due": 5, "done": 9}}   # not readable
        for _v, _k, _sm, src in tiles(self.page("en")):
            self.assertNotIn("known for", src)
            self.assertNotIn("read for", src)

    def test_every_chart_names_its_source(self):
        lead = hk_part(self.page("en"), "answers", "numbers")
        figs = [html_lib.unescape(x) for x in
                re.findall(r"<div class=hk-fig>.*?</figure></div><p class=hk-src>([^<]*)</p><p class=hk-more>", lead)]
        # 9.12. (HK-STRANICE): the two key charts on the overview; the other two are on the tracker
        self.assertEqual(figs, ["Source: CoinGecko onchain OHLCV (GeckoTerminal), hourly and daily candles",
                                "Source: CoinGecko onchain OHLCV (GeckoTerminal), minute candles · known for 2,085 of "
                                "2,100"])
        self.assertIn("<p class=hk-src>Source: CoinGecko onchain OHLCV (GeckoTerminal), hourly candles</p>",
                      lead.split("<p class=hk-bl>", 1)[1])            # under the sentence on the graduation price
        hr = hk_part(self.page("hr"), "answers", "numbers")
        self.assertEqual(hr.count("<p class=hk-src>Izvor: "), 3)

    def test_the_criteria_index_links_sections_of_the_page(self):
        for lang, block, want in (("en", "own", ["#answers", "#coingecko", "#solana", "#judges", "#hk-try"]),
                                  ("hr", "own", ["#answers", "#coingecko", "#solana", "#judges", "#hk-try"]),
                                  ("en", None, ["#numbers", "#coingecko", "#solana", "#judges", "#hk-try"])):
            html = self.page(lang, block=block)
            ix = re.search(r"<p class=hk-ix>(.*?)</p>", ph1(html)).group(1)
            self.assertTrue(ix.startswith(H.T[lang]["ix_h"] + " "), ix)
            hrefs = re.findall(r'href="([^"]+)"', ix)
            self.assertEqual(hrefs, want, (lang, block))
            for h in hrefs:
                self.assertRegex(hk_main(html), rf"id={h[1:]}[ >]", (lang, h))
        en = re.sub(r"<[^>]+>", "", re.search(r"<p class=hk-ix>(.*?)</p>", ph1(self.page("en"))).group(1))
        self.assertEqual(en, "Judging criteria on this page: Usefulness · CoinGecko data · Solana · Execution · "
                             "Design and demo")

    def test_the_calls_table_adds_up_and_carries_the_geckoterminal_mark(self):
        u = {"jobs": {"live": 1000, "hist": 234, "check": 7, "wallet": 999999}, "days": [["2026-12-01", 1]]}
        with mock.patch.object(H, "_usage", return_value=u), mock.patch.object(H, "_job_calls",
                                                                                return_value={"cohort": 66}):
            for lang, total, label in (("en", "1,307", "Total of the calls in this table"),
                                       ("hr", "1.307", "Zbroj poziva u ovoj tablici")):
                part = hk_part(self.page(lang), "coingecko", "solana")
                self.assertIn(f"<tr class=hk-sum><td colspan=2>{label}</td><td class=n>{total}</td></tr>", part)
                cells = [int(c.replace(",", "").replace(".", "")) for c in
                         re.findall(r"<tr><td class=hk-ep>(?:(?!</tr>).)*<td class=n>([\d.,]+)</td></tr>", part)]
                self.assertEqual(sorted(cells), [7, 66, 234, 1000])     # the rows the sum is made of
                self.assertNotIn("999", part)                             # a job outside the entry is not added
                self.assertIn(f'<a href="{H.GT_URL}" target=_blank rel="noopener">GeckoTerminal</a>', part)
        with mock.patch.object(H, "_usage", return_value={"jobs": {}}), mock.patch.object(H, "_job_calls",
                                                                                          return_value={}):
            self.assertNotIn("hk-sum", hk_part(self.page("en"), "coingecko", "solana"))   # no rows, no sum

    def test_no_credit_cost_or_setting_name_anywhere(self):
        self.block["examples"] = {"rug": wallet("r"), "creator": {"pool": wallet("c"), "prior": 3}}
        for block in ("own", None):
            for lang in ("en", "hr"):
                body = hk_main(self.page(lang, block=block))
                for bad in LC.HK_BAD + ("$", "kredit", "Credit"):
                    self.assertNotIn(bad, body, (lang, block, bad))
                self.assertIsNone(B58.search(body), (lang, block))


if __name__ == "__main__":
    unittest.main()
