"""USKLADI-NASLOVNICA (8.12.2026., vlasnik: "... da bude u skladu s naslovnom stranicom, da sve bude jasno, da se lako
nađe, da su podaci dobro interpretirani i korisni"): the home page / and /hr say what the app says.

  * the four product cards carry the app's four names (ui/html.CETIRI): Influenceri, Novčanici, Provjera ruga,
    Launchpadi; title, canonical, hreflang, H1, meta description and JSON-LD stay byte-identical;
  * a signed-in visitor gets "U aplikaciji →" / "In the app →" on each card to its app page (EN through /jezik); a
    visitor who is not signed in sees only the public links (no link into the login wall);
  * the rug check's accuracy is never a bare "right 70 %": the share of the tokens it flagged that collapsed next to the
    share of all checked tokens (ui/rugtocnost), counted in the background; without that summary no rug sentence.
No network.

    python3 -m unittest tests.test_uskladi_naslovnica_offline
"""
import calendar
import html as _html
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from league import roles  # noqa: E402
from tocnost import store as tstore  # noqa: E402
from ui import html as H, landing, naslovnica as N, rugtocnost as RT  # noqa: E402
from tests.test_rugtocnost_offline import RUG, TOP, save  # noqa: E402

DAY = 86400
NOW = calendar.timegm((2026, 12, 8, 3, 0, 0))
FOUR_HR = ["Influenceri", "Novčanici", "Provjera ruga", "Launchpadi"]
FOUR_EN = ["Influencers", "Wallets", "Rug check", "Launchpads"]
APP = "https://app.memesonar.app"
SITE = "https://memesonar.app"


def section(page, sid):
    m = re.search(r"(?s)<section id=%s\b.*?</section>" % sid, page)
    return m.group(0) if m else ""


def articles(page):
    return re.findall(r"(?s)<article>.*?</article>", section(page, "proizvodi"))


def visible(page):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"(?s)<style>.*?</style>|<script.*?</script>|<[^>]+>", " ", page)))


class Base(unittest.TestCase):
    def setUp(self):
        tstore.clear_cache()
        self.addCleanup(tstore.clear_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"RENDER_EXTERNAL_URL": SITE, "APP_URL": APP,
                                           "TOCNOST_DB": os.path.join(self.tmp.name, "tocnost.db"),
                                           "KOL_DB": os.path.join(self.tmp.name, "kol.db"),
                                           "GA4_ID": "", "GA4_MEASUREMENT_ID": "", "GTM_ID": ""})
        env.start()
        self.addCleanup(env.stop)
        saved = dict(landing._STATS)
        landing._STATS.update(ts=time.time(), v={}, busy=True)    # no background recount from a test

        def restore():
            landing._STATS.clear()
            landing._STATS.update(saved)
        self.addCleanup(restore)

    def page(self, lang, logged_in=False, dokaz=None):
        return N.page_html({}, logged_in=logged_in, lang=lang, v={"dokaz": dokaz} if dokaz else {})


# ---------- 1. the four names -------------------------------------------------------------------------------------

class Kickers(Base):
    def test_the_cards_carry_the_apps_four_names(self):
        for lang, want in (("hr", FOUR_HR), ("en", FOUR_EN)):
            for li in (False, True):
                got = re.findall(r"<div class=k>(.*?)</div>", section(self.page(lang, li), "proizvodi"))
                self.assertEqual([_html.unescape(x) for x in got], want, (lang, li))
        self.assertEqual([p["name"] for p in H.CETIRI], FOUR_HR)          # the same names as the app menu
        self.assertEqual([k for k, *_r in N.T["hr"]["prods"]], FOUR_HR)
        self.assertEqual([k for k, *_r in N.T["en"]["prods"]], FOUR_EN)

    def test_old_names_are_gone_from_the_home_page(self):
        for lang in ("hr", "en"):
            text = visible(section(self.page(lang), "proizvodi"))
            for old in ("Novčanici i osobe", "Rizik tokena", "pump.fun statistika", "Wallets and people", "Token risk",
                        "pump.fun statistics"):
                self.assertNotIn(old, text, (lang, old))

    def test_headlines_and_public_links_unchanged(self):
        heads = {"hr": ["Ishod svakog poziva, nakon troška", "Tko kupuje prije pumpe",
                        "Provjera ruga s izmjerenom točnošću", "Launchpadi u brojkama"],
                 "en": ["The outcome of every call, after cost", "Who buys before the pump",
                        "A rug check with measured accuracy", "Launchpads in numbers"]}
        public = {"hr": ["/hr/influenceri", "/hr/provjeri-influencera", "/hr/cijene", "/hr/metodologija#novcanici",
                         "/hr/provjera", "/hr/solana-meme-coini", "/hr/solana-launchpadi", "/hr/solana-trziste"],
                  "en": ["/influencers", "/check-influencer", "/pricing", "/methodology#wallets", "/rug-check",
                         "/solana-meme-coins", "/solana-launchpads", "/solana-market"]}
        for lang in ("hr", "en"):
            sec = section(self.page(lang), "proizvodi")
            self.assertEqual([_html.unescape(x) for x in re.findall(r"<h3>(.*?)</h3>", sec)], heads[lang])
            self.assertEqual(re.findall(r"<a href=([^ >]+)>", sec), public[lang])

    def test_title_canonical_hreflang_h1_description_and_json_ld_are_byte_identical(self):
        want = {
            "hr": ("MemeSonar · izmjereni podaci o Solana memecoinima",
                   "Što su pozivi influencera i novčanici stvarno donijeli nakon troška. Uz svaku ocjenu i njezina "
                   "izmjerena točnost. Podaci, ne financijski savjet.",
                   "Izmjereni podaci o Solana memecoinima", SITE + "/hr"),
            "en": ("MemeSonar · measured data on Solana memecoins",
                   "What influencer calls and wallets really returned after cost, with the measured accuracy next to "
                   "every score. Data, not financial advice.",
                   "Measured data on Solana memecoins", SITE + "/")}
        for lang, (title, desc, h1, canon) in want.items():
            for li in (False, True):
                p = self.page(lang, li)
                self.assertIn(f"<title>{_html.escape(title)}</title>", p)
                self.assertIn(f'<meta name=description content="{_html.escape(desc)}">', p)
                self.assertIn(f'<meta property="og:description" content="{_html.escape(desc)}">', p)
                self.assertIn(f'<meta name="twitter:description" content="{_html.escape(desc)}">', p)
                self.assertIn(f'<link rel=canonical href="{canon}">', p)
                self.assertIn(f'<link rel=alternate hreflang=en href="{SITE}/"><link rel=alternate hreflang=hr '
                              f'href="{SITE}/hr">', p)
                self.assertIn(f'<link rel=alternate hreflang=x-default href="{SITE}/">', p)
                self.assertIn(f"<h1>{h1}</h1>", p)
                self.assertEqual(p.count("<h1"), 1)
                self.assertIn(f'"inLanguage":"{lang}","description":{N._j(desc)}}}', p)
                self.assertEqual(p.count("<link rel=canonical"), 1)


# ---------- 2. one tap into the app -------------------------------------------------------------------------------

class AppLinks(Base):
    PATHS = ["/kol", "/wallets", "/provjera-ruga", "/market"]

    def app_hrefs(self, page):
        """[href or None] of the app link of each card, in order."""
        out = []
        for art in articles(page):
            got = re.findall(r'<a class=app href="([^"]+)">([^<]+)</a>', art)
            self.assertLessEqual(len(got), 1)
            out.append(_html.unescape(got[0][0]) if got else None)
        return out

    def test_signed_in_hr_links_go_straight_to_the_app_pages(self):
        p = self.page("hr", True)
        self.assertEqual(self.app_hrefs(p), [APP + x for x in self.PATHS])
        self.assertEqual(section(p, "proizvodi").count("U aplikaciji →"), 4)

    def test_signed_in_en_links_switch_the_app_to_english_first(self):
        p = self.page("en", True)
        self.assertEqual(self.app_hrefs(p), [APP + "/jezik?l=en&next=" + x for x in self.PATHS])
        self.assertEqual(section(p, "proizvodi").count("In the app →"), 4)
        self.assertIn('href="https://app.memesonar.app/jezik?l=en&amp;next=/kol"', p)   # & escaped in the attribute

    def test_not_signed_in_no_link_into_the_app(self):
        for lang in ("hr", "en"):
            p = self.page(lang, False)
            sec = section(p, "proizvodi")
            self.assertNotIn("app.memesonar.app", sec, lang)
            self.assertNotIn("class=app", sec, lang)
            self.assertNotIn("U aplikaciji", sec)
            self.assertNotIn("In the app", sec)
            self.assertEqual(self.app_hrefs(p), [None] * 4)
            # the landing wrapper passes the flag through
            self.assertNotIn("class=app", section(landing.page_html({}, lang=lang), "proizvodi"))
        self.assertIn("class=app", section(landing.page_html({}, logged_in=True, lang="hr"), "proizvodi"))

    def test_launchpads_link_follows_the_basic_role_answer(self):
        # the owner's default answer (8.12.): basic users may open Launchpadi, so /market is in nobody's way
        self.assertIsNone(roles.deny_get("/market", "osnovni"))
        # on "no" (/market back in roles.PAGES) card 4 keeps only its public links; the other three are unchanged
        with mock.patch.dict(roles.PAGES, {"/market": "prijatelj"}):
            for lang in ("hr", "en"):
                p = self.page(lang, True)
                hrefs = self.app_hrefs(p)
                self.assertEqual(hrefs[3], None, lang)
                self.assertEqual(sum(1 for h in hrefs if h), 3, lang)
                self.assertEqual(len(re.findall(r"<a href=", articles(p)[3])), 2, lang)

    def test_a_page_closed_to_the_basic_role_gets_no_link(self):
        with mock.patch.dict(roles.PAGES, {"/wallets": "admin"}):
            self.assertEqual(self.app_hrefs(self.page("hr", True))[1], None)

    def test_one_host_setup_links_stay_relative(self):
        with mock.patch.dict(os.environ, {"APP_URL": ""}):
            self.assertEqual(self.app_hrefs(self.page("hr", True)), self.PATHS)
            self.assertEqual(self.app_hrefs(self.page("en", True)), ["/jezik?l=en&next=" + x for x in self.PATHS])

    def test_the_link_follows_the_app_menu(self):
        # the home page reads the menu's own path: when the menu moves Launchpadi, the card follows
        moved = [dict(p, href="/trziste#launchpadi") if p["name"] == "Launchpadi" else p for p in H.CETIRI]
        with mock.patch.object(H, "CETIRI", moved), mock.patch.dict(roles.PAGES, {"/trziste": "osnovni"}):
            self.assertEqual(self.app_hrefs(self.page("hr", True))[3], APP + "/trziste#launchpadi")
            self.assertEqual(self.app_hrefs(self.page("en", True))[3], APP + "/jezik?l=en&next=/trziste#launchpadi")

    def test_a_broken_link_lookup_never_costs_the_page(self):
        with mock.patch.object(N, "app_links", side_effect=RuntimeError("x")):
            p = self.page("hr", True)
        self.assertEqual(len(articles(p)), 4)
        self.assertNotIn("class=app", p)


# ---------- 3. the rug check with a comparison --------------------------------------------------------------------

BARE = re.compile(r"(?i)točna je|is right|točnost provjere ruga|accuracy of the rug check|nije vidjela|had not seen")


class RugComparison(Base):
    def setUp(self):
        super().setUp()
        save(os.environ["TOCNOST_DB"], {"rug": RUG, "topcheck": TOP})
        self.rug = RT.sazetak(os.environ["TOCNOST_DB"])
        self.toc = N.toc_number(os.environ["TOCNOST_DB"])
        self.loss = {"share": .18, "n": 6227, "day": "2026-12-07"}

    def strip(self, lang, d):
        return N.proof_html(lang, d)

    def test_fixture(self):
        self.assertEqual(self.toc["score"], "rug")
        self.assertEqual((self.rug["risky"], self.rug["all"]), ((51, 140), (149, 1240)))

    def test_toc_and_loss_give_the_comparison_sentence(self):
        hr = self.strip("hr", {"toc": self.toc, "loss": self.loss, "rug": self.rug})
        self.assertIn("· provjera ruga: od tokena koje označi rizičnima, 36 % idući dan srušeno; od svih provjerenih "
                      "12 %</small>", hr)
        en = self.strip("en", {"toc": self.toc, "loss": self.loss, "rug": self.rug})
        self.assertIn("· the rug check: of the tokens it flags as risky, 36% collapsed the next day; of all checked "
                      "tokens 12%</small>", en)
        for page in (hr, en):
            self.assertIsNone(BARE.search(visible(page)), BARE.search(visible(page)))
            acc = round(self.toc["acc"] * 100)    # 85: the bare accuracy of toc_number is shown nowhere
            self.assertNotIn(f"{acc} %", page)
            self.assertNotIn(f"{acc}%", page)

    def test_toc_without_loss_gives_a_comparison_card_not_a_bare_percentage(self):
        hr = self.strip("hr", {"toc": self.toc, "rug": self.rug})
        self.assertIn("<b>36 %</b><span>tokena koje provjera ruga označi rizičnima bilo je idući dan rugano ili "
                      "srušeno. Od svih provjerenih: 12 %.</span><small>n = 140 označenih rizičnima od ukupno 1.240 "
                      "provjera · od 8. 11. 2026. do 7. 12. 2026.</small>", hr)
        self.assertIn('href="/hr/provjera"', hr)
        en = self.strip("en", {"toc": self.toc, "rug": self.rug})
        self.assertIn("<b>36%</b><span>of the tokens the rug check flags as risky were rugged or collapsed the next "
                      "day. Of all checked tokens: 12%.</span><small>n = 140 flagged as risky out of 1,240 checks · "
                      "from 8 Nov 2026 to 7 Dec 2026</small>", en)
        self.assertIn('href="/rug-check"', en)
        for page in (hr, en):
            self.assertIsNone(BARE.search(visible(page)))
            acc = round(self.toc["acc"] * 100)
            self.assertNotIn(f"<b>{acc} %</b>", page)
            self.assertNotIn(f"<b>{acc}%</b>", page)

    def test_without_the_summary_no_rug_sentence_and_no_rug_card(self):
        for lang in ("hr", "en"):
            with_loss = self.strip(lang, {"toc": self.toc, "loss": self.loss})
            self.assertIn("6,227" if lang == "en" else "6.227", with_loss)     # the loss card itself stays
            self.assertNotIn("provjera ruga", with_loss.lower())
            self.assertNotIn("rug check:", with_loss)
            self.assertIsNone(BARE.search(visible(with_loss)))
            self.assertEqual(self.strip(lang, {"toc": self.toc}), "")    # no loss, no summary: no card at all
            self.assertEqual(self.strip(lang, {"toc": self.toc, "rug": None}), "")

    def test_topcheck_card_names_its_own_check(self):
        top = dict(self.rug, score="topcheck", name=RT.NAMES["topcheck"])
        toc = dict(self.toc, score="topcheck")
        hr = self.strip("hr", {"toc": toc, "rug": top})
        self.assertIn("tokena koje obavezna provjera ruga na stranici tokena označi rizičnima", hr)
        en = self.strip("en", {"toc": toc, "loss": self.loss, "rug": top})
        self.assertIn("the required rug check on the token page: of the tokens it flags as risky", en)

    def test_only_the_passed_part_measured(self):
        d = dict(self.rug, risky=None)
        hr = self.strip("hr", {"toc": self.toc, "rug": d})
        self.assertIn("<b>6 %</b><span>tokena koje provjera ruga propusti bilo je idući dan rugano ili srušeno. "
                      "Od svih provjerenih: 12 %.</span>", hr)
        self.assertIn("<small>n = 800 propuštenih od ukupno 1.240 provjera · od 8. 11. 2026. do 7. 12. 2026.</small>", hr)
        self.assertIn("<small>n = 800 let through out of 1,240 checks · from 8 Nov 2026 to 7 Dec 2026</small>",
                      self.strip("en", {"toc": self.toc, "rug": d}))
        self.assertIn("od tokena koje propusti, 6 % idući dan srušeno; od svih provjerenih 12 %",
                      self.strip("hr", {"toc": self.toc, "loss": self.loss, "rug": d}))

    def test_the_big_share_carries_its_own_sample(self):
        # review 8.12.: every card of the strip names the base of its big number ("n = 6.227 poziva" under 18 %); a
        # share of 10 flagged tokens must not stand above "n = 1.240" as if 1.240 tokens were behind it
        d = dict(self.rug, risky=(4, 10))
        hr = self.strip("hr", {"toc": self.toc, "rug": d})
        self.assertIn("<b>40 %</b>", hr)
        self.assertIn("<small>n = 10 označenih rizičnima od ukupno 1.240 provjera", hr)
        self.assertNotIn("<small>n = 1.240 provjera", hr)
        en = self.strip("en", {"toc": self.toc, "rug": d})
        self.assertIn("<b>40%</b>", en)
        self.assertIn("<small>n = 10 flagged as risky out of 1,240 checks", en)
        self.assertNotIn("<small>n = 1,240 checks", en)

    def test_neither_part_measured_no_card(self):
        d = dict(self.rug, risky=None, passed=None)
        self.assertEqual(self.strip("hr", {"toc": self.toc, "rug": d}), "")
        self.assertNotIn("provjera ruga", self.strip("hr", {"toc": self.toc, "loss": self.loss, "rug": d}))

    def test_a_share_never_contradicts_its_counts(self):
        d = dict(self.rug, risky=(1, 400), all=(1, 12345))
        hr = self.strip("hr", {"toc": self.toc, "rug": d})
        self.assertIn("<b><1 %</b>".replace("<1", "&lt;1"), hr)
        self.assertIn("Od svih provjerenih: &lt;1 %.", hr)

    def test_a_malformed_summary_costs_only_the_rug_parts(self):
        bad = {"score": "rug", "risky": (1,), "all": "x"}
        for lang in ("hr", "en"):
            self.assertEqual(self.strip(lang, {"toc": self.toc, "rug": bad}), "")
            self.assertIn("6,227" if lang == "en" else "6.227", self.strip(lang, {"toc": self.toc, "loss": self.loss,
                                                                                  "rug": bad}))

    def test_other_scores_keep_their_card(self):
        # the brief changes only the rug / topcheck accuracy; another score in first place keeps today's card
        kol = {"score": "kol", "acc": .6, "n": 50, "day": "2026-12-08"}
        hr = self.strip("hr", {"toc": kol, "rug": self.rug})
        self.assertIn("<b>60 %</b>", hr)
        self.assertNotIn("provjera ruga označi", hr)

    def test_no_wallet_address_or_threshold_in_the_new_text(self):
        addr = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
        for lang in ("hr", "en"):
            for d in ({"toc": self.toc, "loss": self.loss, "rug": self.rug}, {"toc": self.toc, "rug": self.rug}):
                text = visible(self.strip(lang, d))
                self.assertIsNone(addr.search(text))
                for bad in ("$", "prag", "threshold", "MIN_N", "enough", "30 %", "bucket", "VISOK RIZIK", "ODBAČEN"):
                    self.assertNotIn(bad, text, (lang, bad))
            for key in ("p_rug_r", "p_rug_p", "p_rug_mr", "p_rug_mp", "in_app"):
                self.assertIsNone(re.search(r"\d", N.T[lang][key].replace("{", "").replace("}", "")), key)

    def test_the_whole_page_shows_the_comparison(self):
        for lang in ("hr", "en"):
            p = self.page(lang, False, {"toc": self.toc, "loss": self.loss, "rug": self.rug})
            self.assertIn("36", section(p, "dokaz"))
            self.assertIsNone(BARE.search(visible(section(p, "dokaz"))))


class Background(Base):
    def test_the_summary_is_counted_in_the_background_proof(self):
        save(os.environ["TOCNOST_DB"], {"rug": RUG})
        d = N.proof(NOW)
        self.assertEqual(d["rug"], RT.sazetak(os.environ["TOCNOST_DB"]))
        self.assertEqual(d["rug"]["risky"], (51, 140))

    def test_no_tocnost_db_no_summary_and_the_rest_survives(self):
        d = N.proof(NOW)
        self.assertIn("rug", d)
        self.assertIsNone(d["rug"])
        with mock.patch.object(RT, "sazetak", side_effect=RuntimeError("boom")):
            d = N.proof(NOW)
        self.assertIsNone(d["rug"])
        self.assertIn("kol", d)

    def test_a_page_view_never_reads_the_accuracy_table(self):
        save(os.environ["TOCNOST_DB"], {"rug": RUG})
        dokaz = {"toc": N.toc_number(), "loss": {"share": .18, "n": 6227, "day": "2026-12-07"},
                 "rug": RT.sazetak()}
        landing._STATS["v"] = {"dokaz": dokaz}
        with mock.patch.object(RT, "sazetak", side_effect=AssertionError("read on a page view")), \
                mock.patch.object(tstore, "latest", side_effect=AssertionError("read on a page view")):
            for lang in ("hr", "en"):
                p = landing.page_html({}, lang=lang)
                self.assertIn("36", section(p, "dokaz"))


# ---------- 4. the subtitle --------------------------------------------------------------------------------------

class Subtitle(Base):
    SUB = {"hr": "Što su pozivi influencera i novčanici stvarno donijeli, nakon troška. Uz ocjene koje mjerimo piše i "
                 "koliko su često bile točne, i od kada se broji.",
           "en": "What influencer calls and wallets really returned, after cost. The scores we measure also show how "
                 "often they were right, and since when."}

    def test_the_subtitle_names_the_period_not_unseen_days(self):
        for lang, want in self.SUB.items():
            p = self.page(lang)
            self.assertIn(f"<p class=sub>{want}</p>", p)
            sub = re.search(r"<p class=sub>(.*?)</p>", p).group(1)
            for old in ("nije vidjela", "had not seen", "Uz svaku ocjenu piše", "Every score shows"):
                self.assertNotIn(old, sub, (lang, old))

    def test_the_description_keeps_its_text_until_pocetna(self):
        # owner decision 4, option B (default): meta description, og, twitter and JSON-LD are byte-identical
        self.assertEqual(N.T["hr"]["desc"], "Što su pozivi influencera i novčanici stvarno donijeli nakon troška. Uz "
                                            "svaku ocjenu i njezina izmjerena točnost. Podaci, ne financijski savjet.")
        self.assertEqual(N.T["en"]["desc"], "What influencer calls and wallets really returned after cost, with the "
                                            "measured accuracy next to every score. Data, not financial advice.")


if __name__ == "__main__":
    unittest.main()
