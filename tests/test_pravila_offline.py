"""8.12. (revizija, prijedlog 4: "maknuti ono što krši vlasnikova pravila"). Vlasnik 27.11.: korisnici vide rezultat i
2-3 razloga, nikad težine, pragove ni formule; ništa ne najavljuje proizvod kojeg više nema (Autopilot je ugašen).

What a signed-in user who is not an admin reads (run_ui strips every `adm-only` element from his copy with
ui/admstrip.strip; a `title` attribute cannot be stripped, so tooltips are plain for everybody), and what the public
pages say in both languages. Each test failed on the code before this change. No network."""
import contextlib
import html as H
import importlib
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402,F401  (wires the page modules like the server does)
from trade import settings  # noqa: E402
from ui import admstrip, confidence, data, evidence, explain, glossary, glossary_public, glossarypage  # noqa: E402
from ui import help as uihelp, html as uihtml, kol as uikol, pages, public, rangtable, sansa, tokenchart  # noqa: E402
from ui import tokenstranica  # noqa: E402

NOW = int(time.time())
MINT = "Q9CzZ4iT5XTkrMq18opv2WB1PFEmtu7yJZ1Sr4sTpump"
# a number that splits good from bad, a weight, a points table or a formula, in the words these pages used for them
RECIPE = re.compile(r"(barem|najmanje|ispod|iznad|manje od|više od|at least|under|below|fewer than|more than)\s+\$?\d"
                    r"|\d\s*\+|[≥≤]|×\s*0[,.]\d|Wilson|težin|oduzima bodove|bodova za", re.I)
SERVICES = re.compile(r"Helius|Apify|twitterapi|xquik|PumpPortal", re.I)


def text(html):
    """What a reader sees: tags gone, tooltips kept (a title is read on hover or long press)."""
    html = re.sub(r"(?s)<(script|style).*?</\1>", "", str(html))
    html = re.sub(r'title="([^"]*)"', r'> \1 <x', html)
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", html)))


def user(html):
    """The copy a non-admin gets."""
    return text(admstrip.strip(str(html)))


def read(rel):
    with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as f:
        return f.read()


# ---------- 1. token page in the app ("Kako je dobio ocjenu") --------------------------------------------------------

class TokenPage(unittest.TestCase):
    def _render(self):
        sig = {"ts": NOW - 300, "token": MINT, "symbol": "GIGAFROG", "name": "Giga Frog", "score": 60, "price": 0.000412,
               "mcap": 412_000, "liquidity": 61_000, "sources": "dex", "url": None,
               "features": '{"turnover": 1.0, "smart_money": 1, "rast_holdera": 0.7, "momentum": 0.5}',
               "weights": '{"turnover": 2, "smart_money": 3, "rast_holdera": 1, "momentum": 1}'}
        rug = {"mint": MINT, "symbol": "GIGAFROG", "verdict": "OPREZ", "score": 62, "checked_at": NOW - 600,
               "top10_pct": 23.5,
               "data": {"name": "Giga Frog", "hard_fails": [], "flags": ["top 10 drži velik dio"],
                        "positives": ["mint ugašen"], "authorities": {}, "holders": {"top10_pct": 23.5},
                        "market": {"liquidity": 61000, "mcap": 412000}}}
        pc = [{"decision": "skip", "reason": "score_low", "origin": "hype", "first_ts": NOW - 3600, "rug_flags": ["x"],
               "score": 40, "features": {}, "rug_verdict": "OPREZ", "liquidity": 61000, "mcap": 412000, "trade_id": None}]
        tier = {"razina": 2, "klasa": "B", "t0": "prolaz", "t0_razlog": "likvidnost ok", "put_skokovitost": 0.4,
                "put_brzina": 0.2, "put_zadrzavanje": 0.7, "credits": 120}
        pair = {"url": "https://dexscreener.com/solana/pair", "dexId": "pumpswap",
                "baseToken": {"name": "Giga Frog", "symbol": "GIGAFROG"}, "priceUsd": "0.000412", "marketCap": 412_000,
                "liquidity": {"usd": 61_000}, "volume": {"h1": 41_000}, "txns": {"h1": {"buys": 166, "sells": 78}},
                "priceChange": {"m5": 3.7, "h1": 18.4, "h6": 59.2, "h24": 142.0},
                "pairCreatedAt": (time.time() - 11 * 3600) * 1000}
        with contextlib.ExitStack() as st:
            E = st.enter_context
            for name, val in (("event_tokens", []), ("hype_signals", [sig]), ("rug_reports", [rug]),
                              ("paper_candidates", pc), ("paper_trades", []), ("sightings", []), ("token_pulse", []),
                              ("hype_snapshots", []), ("token_tier", tier), ("q", []), ("copy_rank", {}),
                              ("read_output", None)):
                E(mock.patch.object(data, name, return_value=val))
            E(mock.patch.object(evidence, "live_pair", return_value=pair))
            E(mock.patch.object(evidence, "details", return_value=(0, {"smart_buyers": ["a", "b", "c"]})))
            E(mock.patch.object(evidence, "tweets", return_value=(0, [])))
            E(mock.patch.object(tokenchart, "calls", return_value=[]))
            E(mock.patch("ui.kol.token_section", return_value=""))
            E(mock.patch("ui.quickbuy.dugo_info", return_value=(None, None)))
            E(mock.patch("topcheck.store.read_all", return_value={}))
            E(mock.patch("rugfilter.archive.get", return_value=None))
            E(mock.patch("rugfilter.archive.recovered", return_value=None))
            E(mock.patch("rugfilter.collapse.peaks", return_value={}))
            E(mock.patch("live.pulse.token_html", return_value=""))
            return pages.token(MINT, {"sve": "1"})[1]

    def test_user_reads_reasons_not_the_points_table(self):
        body = self._render()
        u, adm = user(body), text(body)
        self.assertIn("Kako je dobio ocjenu", u)                      # the section itself is still there
        for recipe in ("Kreće od 100", "oduzima bodove", "≥75", "50-74", "smart walleti dodaju", "Σ(signal"):
            self.assertNotIn(recipe, u, recipe)
        self.assertIn("Presuda slijedi iz tih razloga", u)            # what he reads instead
        self.assertIn("Kreće od 100", adm)                            # the admin's copy keeps the detail

    def test_cost_and_service_of_the_analysis_are_the_admins(self):
        body = self._render()
        self.assertIn("Slojevita analiza", user(body))
        self.assertNotIn("Helius", user(body))
        self.assertNotIn("kredita", user(body))
        self.assertIn("120 Helius kredita", text(body))

    def test_hype_layer_is_named_without_its_pass_mark(self):
        self.assertEqual(sansa.LAYERS[0], "Hype")
        self.assertNotIn("Hype ≥ 50", user(self._render()))
        sig = {"score": 61.0, "features": "{}"}
        with mock.patch.object(evidence, "details", return_value=(0, {})):
            labels = [c[0] for c in evidence.checks(MINT, sig=sig, det={}, rug=None, ev=None, cand=None)]
        self.assertEqual(labels[0], "Hype")
        self.assertLessEqual(set(sansa.LAYERS), set(labels))           # every layer of the Šansa has its check row
        self.assertNotIn("Hype ≥ 50", uihelp.HELP)


class ConfidenceReasons(unittest.TestCase):
    """ui/confidence: the sentences under "Kako je dobio ocjenu" and in the Za/Protiv line are read by everyone."""

    def _texts(self, **kw):
        return {k: t for k, _pts, t in confidence.parts_keyed(**kw)}

    def test_no_points_weights_or_growth_limit(self):
        t = self._texts(hype=70, features={"rast_holdera": 0.9},
                        extra={"pumpfun": {"top10HoldersPercent": 50, "bundlerOwnedPercent": 20}})
        self.assertEqual(t["hype"], "Hype ocjena 70/100 (aktivnost, volumen, kupci, tema).")
        self.assertEqual(t["rast_holdera"], "Broj holdera brzo raste.")
        self.assertIn("Dosadašnji podaci ne pokazuju da to škodi", t["holders_conc"])
        one = self._texts(hype=70, extra={"pumpfun": {"top10HoldersPercent": 50, "bundlerOwnedPercent": None}})
        unknown = self._texts(hype=70, extra={"pumpfun": {"top10HoldersPercent": None, "bundlerOwnedPercent": None}})
        for s in list(t.values()) + list(one.values()) + list(unknown.values()):
            self.assertNotRegex(s, r"bodov|težin|daje do|barem \d", s)

    def test_token_list_still_reads_the_hype_number(self):
        # ui/tokens parses the hype number out of this sentence; the prefix it looks for is unchanged
        m = re.match(r"^Hype ocjena (\d+)", self._texts(hype=70)["hype"])
        self.assertEqual(m.group(1), "70")


# ---------- 2. wallets: column tooltips, row details, hints, verdict -------------------------------------------------

class RangTable(unittest.TestCase):
    ROW = {"name": "w", "score": 61, "n": 12, "n7": 3, "copyable": False, "why": "medijan likvidnosti $9.0k, ispod $15k",
           "liq": 9000, "parts": {"win": 0.55, "median": 0.4, "pf": 0.7, "copy": 0.2, "recency": 0.8}, "pen": 0.6,
           "conc": 0.7, "proven": False, "slip": 0.03, "lag_s": 30, "lag_src": "copy_log"}

    def test_column_tooltips_say_what_not_how_much(self):
        for key, title in rangtable.TITLES.items():
            self.assertNotRegex(title, RECIPE, key)
            self.assertNotRegex(title, r"Autopilot|15k|od 10|90 %", key)
        self.assertIn("Jedan sretan pogodak", rangtable.TITLES["sc"])

    def test_row_details_for_a_user_and_for_an_admin(self):
        full = rangtable.details(self.ROW, "wallet")
        u = user(full)
        self.assertNotIn("Dijelovi ocjene", u)
        self.assertNotIn("× 0,6", u)
        self.assertNotIn("15k", u)
        self.assertNotIn("Autopilot", u)
        self.assertNotIn("manje od 10", u)
        self.assertIn("Ocjenu najviše diže svježina, najviše je koči kopirljivost", u)
        self.assertIn("jedan trade nosi većinu zarade, pa je ocjena niža", u)
        self.assertIn("Nije kopirljivo: likvidnost na ulazu je premala", u)
        self.assertIn("Još nije dokazan: premalo zatvorenih", u)
        adm = text(full)                                                # the admin still sees every number
        self.assertIn("Dijelovi ocjene", adm)
        self.assertIn("ispod $15k", adm)

    def test_copy_reason_in_plain_words(self):
        self.assertEqual(explain.copy_why({"liq": 9000}), "likvidnost na ulazu je premala")
        self.assertEqual(explain.copy_why({"liq": None}), "likvidnost na ulazu nepoznata")
        self.assertEqual(explain.copy_why(None), "likvidnost na ulazu nepoznata")
        w = {"score": 90, "stats": {"closed": 50, "win_rate": 0.7, "realized_sol": 9, "median_hold_min": 60,
                                    "trades_per_day": 2},
             "labels": [], "rang": {"copyable": False, "why": "medijan likvidnosti $9.0k, ispod $15k", "liq": 9000,
                                    "score": 80, "n": 30}}
        ok, why = explain.shortlist(w)
        self.assertFalse(ok)
        self.assertIn("nije kopirljiv: likvidnost na ulazu je premala", why)
        self.assertFalse([x for x in why if "15k" in x])


class WalletsPage(unittest.TestCase):
    def test_hint_keeps_the_rule_numbers_for_the_admin(self):
        from wallets import dokazani
        full = str(pages._wallets_hint())
        u = user(full)
        # 8.12. (prijedlog 8): the mark is named for what it measures ("Dokazan dvaput" before)
        self.assertIn("U plusu i na novijima: u plusu na starijim tradeovima i opet na novijima", u)
        self.assertNotRegex(u, r"\d")                                   # no rule number at all in the user's hint
        self.assertIn(f"{dokazani.RULE['min_closed']}+ zatvorenih", text(full))
        self.assertIn("Pojmovnik", u)

    def test_marks_do_not_name_the_autopilot(self):
        self.assertEqual([h for h, _ in pages.MARK_HEAD], ["U plusu i na novijima", "Pratimo ga", "Naše kopije 14 d"])
        self.assertNotIn("ispod 0.1 SOL", read("ui/pages.py"))        # the "sitni kupac" label lost its limit


# ---------- 3. public influencer pages, meme coin list, pricing wording ----------------------------------------------

class PublicTexts(unittest.TestCase):
    def test_leaderboard_explains_the_verdict_in_words(self):
        for lang, title in (("en", "How to read the table"), ("hr", "Kako čitati tablicu")):
            t = public.L[lang]
            self.assertEqual(t["how_h"], title)
            # 8.12. evening (revizija, prijedlog 9): the leaderboard's verdict is the measured result of following the
            # calls (was the minute-based "holds up / quick exit only"), so the line that explains it changed; the
            # rule stays: in words, with no cut-off, in any line of the explanation
            verdict = t["how"][3]
            for line in t["how"]:
                self.assertNotRegex(line, r"\{h1\}|\{d24\}|\{n\}", lang)   # the cut-offs are no longer filled in
                self.assertNotRegex(line, r"\d+\s?%", lang)
        self.assertIn("the result is positive, also without the best token", public.L["en"]["how"][3])
        self.assertIn("rezultat je pozitivan i bez najboljeg tokena", public.L["hr"]["how"][3])

    def test_profile_note_has_no_call_count_limit(self):
        for lang in ("en", "hr"):
            note = public.P2[lang]["few_note"]
            self.assertNotIn("{m}", note, lang)
            self.assertNotRegex(note, r"\d", lang)
        self.assertIn("Too few clean measured calls", public.P2["en"]["few_note"])
        self.assertIn("Premalo čistih izmjerenih poziva", public.P2["hr"]["few_note"])

    def test_meme_coin_list_faq_names_what_counts_not_the_limits(self):
        for lang in ("en", "hr"):
            a = public.LBX[lang]["a_in"]
            self.assertNotRegex(a, r"\$\s?\d|\d\s?%|1[.,]000", lang)
        self.assertIn("enough liquidity, holders, market value and daily volume", public.LBX["en"]["a_in"])
        self.assertIn("dovoljno likvidnosti, holdera, tržišne vrijednosti i dnevnog volumena", public.LBX["hr"]["a_in"])

    def test_no_sentence_says_the_pro_plan_can_be_bought_today(self):
        for lang, soon in (("en", "which opens soon"), ("hr", "koji se uskoro otvara")):
            for name, s in (("lb_lock", public.L[lang]["lb_lock"]), ("locked", public.L[lang]["locked"]),
                            ("lock", public.P2[lang]["lock"])):
                self.assertIn("Pro", s, (lang, name))
                self.assertIn(soon, s, (lang, name))

    def test_robots_keeps_the_gone_autopilot_pages_crawlable(self):
        """Brief item 3 asked to drop "Allow: /autopilot$" and "Allow: /hr/autopilot$". robots.txt ends in "Disallow: /",
        so without those lines both paths would be blocked and a crawler could never read their 410. They stay."""
        txt = public.robots()
        self.assertIn("Disallow: /\n", txt)
        for p in ("/autopilot$", "/hr/autopilot$"):
            self.assertIn(f"Allow: {p}\n", txt)
            self.assertNotIn(f"Disallow: {p}", txt)

    def test_token_page_lock_does_not_promise_autopilot_trades(self):
        for lang in ("en", "hr"):
            flat = repr(tokenstranica.L[lang])
            self.assertNotIn("Autopilot", flat, lang)
        self.assertIn("Our demo trades on this token", repr(tokenstranica.L["en"]))
        self.assertIn("Naši demo tradeovi na ovom tokenu", repr(tokenstranica.L["hr"]))


# ---------- 4. glossary: in the app for a user, and the public one in both languages --------------------------------

class Glossary(unittest.TestCase):
    def _term(self, name):
        return next(t for t in glossary.TERMS.values() if t["name"] == name)

    def test_autopilot_term_says_it_is_shut_down(self):
        t = self._term("Autopilot")
        self.assertIn("Ugašeno je", t["short"])
        self.assertNotIn("Bot sam kupuje", t["short"])
        self.assertNotIn("Render", t["long"])
        for name in ("Moonshot", "Demo račun"):
            self.assertNotIn("Autopilot", self._term(name)["long"], name)
            self.assertNotIn("autopilot", self._term(name).get("vidi") or [], name)

    def test_short_texts_every_user_reads_carry_no_limits(self):
        for name in ("X buzz", "Rotacijski dev", "Organiziranost", "Dugoročni token", "Kandidat", "Nedovoljno podataka"):
            self.assertNotRegex(self._term(name)["short"], RECIPE, name)
            self.assertNotRegex(self._term(name)["short"], r"\d\d\+|\$\d", name)
        for name in ("Likvidnost", "Holderi", "Bundler", "Kasni pozivi"):   # long text of the public categories
            self.assertNotRegex(self._term(name)["long"], RECIPE, name)
        self.assertNotIn("oduzimaju bodove", self._term("Kasni pozivi")["long"])
        # review 8.12.: the same pattern in sibling terms every user reads (osnove and kol short texts)
        self.assertNotIn("manje od pola vrijednosti", self._term("Honeypot")["long"])
        self.assertNotIn("$25", self._term("Honeypot")["long"])
        self.assertNotIn("manje bodova", self._term("Bez ruga")["short"])

    def test_call_power_says_late_calls_lower_it_in_both_languages(self):
        """The public glossary (EN and HR /hr/rjecnik, which reads the app term's long text) names what the score is
        made of, without saying how it is weighed."""
        e = next(x for x in glossary_public.ENTRIES if x["en"] == "call-power")
        self.assertNotIn("take points away", e["long"])
        self.assertIn("late calls lower it", e["long"])
        hr = glossary_public.hr_term(e)["long"]
        self.assertNotIn("Kasni pozivi oduzimaju", hr)
        self.assertIn("kasni pozivi je spuštaju", hr)

    def test_user_copy_of_the_app_glossary(self):
        page = glossarypage.page({})
        page = page[1] if isinstance(page, tuple) else page
        arts = dict(re.findall(r'<article class="gl-term[^"]*" id="([^"]+)"[^>]*>(.*?)</article>',
                               admstrip.strip(page), re.S))
        self.assertGreater(len(arts), 100)
        for key in ("autopilot", "x-buzz", "bundler", "holderi", "likvidnost"):
            self.assertIn(key, arts)
            self.assertNotRegex(text(arts[key]), RECIPE, key)
        self.assertNotIn("bot trguje pravim novcem", text(page))      # the old intro of /pravi-trade, merged as a term
        self.assertNotIn("stanje Autopilota", text(page))

    def test_page_intros(self):
        self.assertNotIn("Autopilot", " ".join(uihtml.INTRO["/pregled"]))
        intro = " ".join(uihtml.INTRO["/pravi-trade"])
        self.assertNotIn("bot trguje", intro)
        self.assertNotIn("Render", intro)                              # no internal service name in a page intro
        self.assertIn("ugašene", intro)

    def test_column_help_has_no_cut_offs(self):
        for key in ("Klasa", "Engagement", "Dobrih KOL-ova", "Češće od slučaja", "Ocjena veze", "Ocijenjenih KOL-ova",
                    "Oznaka", "Omjer", "Organiziranost"):
            self.assertIn(key, uihelp.HELP)
            self.assertNotRegex(uihelp.HELP[key], RECIPE, key)
            self.assertNotRegex(uihelp.HELP[key], r"[<>]\s?\$|\d×|\d x |1,3|0,9|\b1%", key)

    def test_public_glossary_in_both_languages(self):
        by = {e["en"]: e for e in glossary_public.ENTRIES}
        for slug in ("liquidity", "bundler", "long-term-tokens", "holders", "late-call"):
            e = by[slug]
            hr = glossary_public.hr_term(e)
            for lang, s in (("en", e["short"] + " " + e["long"]), ("hr", hr["short"] + " " + hr["long"])):
                self.assertNotRegex(s, RECIPE, (slug, lang))
                self.assertNotRegex(s, r"MemeSonar ignores|0\.2%|\$5M\+|\$100k\+|15%", (slug, lang))
        self.assertIn("A large share of supply in bundled wallets is a red flag", by["bundler"]["long"])
        self.assertIn("Velik udio u rukama bundlera", glossary_public.hr_term(by["bundler"])["long"])


# ---------- 5. Autopilot as a current product, internal service names ------------------------------------------------

class NoAutopilotForUsers(unittest.TestCase):
    def test_influencer_tooltips_tell_the_speed_not_the_service(self):
        for badge in (uikol.speed_badge(True, True), uikol.speed_badge(True, False), uikol.speed_badge(False, True)):
            self.assertNotRegex(badge, SERVICES)
            self.assertIn("⚡ uživo", badge)
        self.assertIn("u sekundama", uikol.speed_badge(True, True))

    def test_influencer_pages_source(self):
        """Strings of ui/kol.py that are rendered for everybody (the tdesc() texts are never rendered)."""
        src = read("ui/kol.py")
        for old in ("po tome bira Autopilot", "Praćenje (xquik)", "(Helius provjera ide", "Helius provjera tokova",
                    "ispod 5, ne rangiraju se", "nitko nema 5 poziva", "nema 10 izmjerenih poziva",
                    "manje od 10 poziva", "Ispod 0,1% = slabo"):
            self.assertNotIn(old, src, old)

    def test_teams_page_does_not_send_users_to_the_autopilot(self):
        """Both real-money invitations on /ekipe sit behind the switch that removed the Autopilot from the menu; the
        rendered page is checked in tests/test_minute_offline.py (test_ekipe_page_renders_with_crew_cards)."""
        from ops import autopilot_off
        src = read("ui/ekipe.py")
        for line in ("Zaprati ekipu pravim novcem", "bot može pratiti pravim novcem"):
            i = src.index(line)
            self.assertIn("if not autopilot_off.on():", src[i - 420:i], line)
        with mock.patch.dict(os.environ, {"AUTOPILOT_OFF": "1"}):
            self.assertTrue(autopilot_off.on())

    def test_other_pages(self):
        for rel, old in (("ui/simianx.py", "na stranici Autopilot"), ("ui/simianx.py", ">Autopilot</a>"),
                         ("ui/pocetna.py", "s Helius webhooka")):
            self.assertNotIn(old, read(rel), (rel, old))


# ---------- 6. the old view of a retired page is the admin's (HTTP) --------------------------------------------------

class RetiredArchive(unittest.TestCase):
    def setUp(self):
        from league import roles, store as lstore
        self.roles, self.lstore = roles, lstore
        self.old_env = dict(os.environ)
        d = tempfile.mkdtemp()
        self.old_db = (settings.DB, lstore.DB)
        settings.DB, lstore.DB = os.path.join(d, "trade.db"), os.path.join(d, "league.db")
        os.environ.update(DATA_DIR=d, UI_USERS="Ivan,Jure", UI_PASS_IVAN="ivanpw", UI_PASS_JURE="jurepw",
                          TRADE_OWNER="Jure", UI_ADMINS="Jure", UI_SNAP_DIR=os.path.join(d, "snap"))
        roles.reset_cache()
        importlib.reload(run_ui)
        self.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        self.srv.verbose = False
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        settings.DB, self.lstore.DB = self.old_db
        os.environ.clear()
        os.environ.update(self.old_env)
        self.roles.reset_cache()
        importlib.reload(run_ui)

    def _open(self, req):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            r = urllib.request.build_opener(NoRedirect).open(req)
        except urllib.error.HTTPError as e:
            r = e
        return r

    def login(self, name, pw):
        body = urllib.parse.urlencode({"name": name, "pw": pw, "next": "/"}).encode()
        r = self._open(urllib.request.Request(self.base + "/prijava", data=body, headers={"Origin": self.base}))
        return r.headers["Set-Cookie"].split(";")[0]

    def get(self, path, cookie):
        r = self._open(urllib.request.Request(self.base + path, headers={"Cookie": cookie}))
        return r.code, r.headers.get("Location"), r.read().decode("utf-8", "replace")

    def test_parameter_opens_the_old_view_only_for_an_admin(self):
        ivan, jure = self.login("Ivan", "ivanpw"), self.login("Jure", "jurepw")
        self.assertEqual(self.roles.role("Ivan"), "osnovni")
        code, loc, _ = self.get("/paper?arhiva=1", ivan)
        # 8.12. (IZBORNIK, revizija, prijedlog 7): the retired pages send every signed-in visitor on (303) instead of
        # showing the one-line page; ?arhiva=1 changes nothing for a non-admin
        self.assertEqual((code, loc), (303, "/pregled"))
        code, loc, body = self.get("/paper", ivan)
        self.assertEqual((code, loc), (303, "/pregled"))
        self.assertNotIn("arhiva=1", body)                             # and he gets no link to the old view
        with mock.patch.object(run_ui, "route", return_value=("Demo trading", "<p>STARI PRIKAZ</p>")):
            code, loc, body = self.get("/paper?arhiva=1", jure)
        self.assertEqual(code, 200)
        self.assertIn("STARI PRIKAZ", body)
        code, loc, _ = self.get("/wallets?arhiva=1", ivan)             # a page that is not retired is not touched
        self.assertNotEqual((code, loc), (302, "/wallets"))


if __name__ == "__main__":
    unittest.main()
