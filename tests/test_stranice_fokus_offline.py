"""Stranice nakon promjene fokusa (19.11., vlasnik: "Kome treba ova stranica... baš ništa na njoj nema"; "kompletna
aplikacija treba refurbish s obzirom na promjenu fokusa"): nova stranica Tokeni (midcap popis, skokovi, skupine
novčanika prije skoka), navigacija (Pregled, Novčanici, Tokeni, Influenceri, Više), umirovljene stranice mikrokap
strategija, Pregled (novčanici prvi, Autopilot sklopljen na dnu), filtar poziva na tokene ispod 30k $, stranica tokena
(bez "Kupi" ispod 30k kad ga ne pratimo, riječi pauze), Makro prva kartica Influencera, bez Telegram redaka.
Bez mreže; baze su privremene (scripts/seed_tokeni.py)."""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.autopilot_staro import setUpModule, tearDownModule  # noqa: E402,F401   # 27.11.: tests the removed Autopilot (AUTOPILOT_OFF=0)

from scripts import seed_tokeni as SEED  # noqa: E402
from ui import admstrip, html, midcaplist, pauza, tokens, umirovljeno  # noqa: E402
from ui import redak as R  # noqa: E402

NB = R.NBSP


class Base(unittest.TestCase):
    EMPTY = False

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.paths = SEED.paths_in(self.d)
        self.now = int(time.time())
        env = {"MIDCAP_DB": self.paths["midcap"], "INSAJDERI_DB": self.paths["insajderi"],
               "TOKENSTRANICE_DB": self.paths["tokenstranice"]}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        from kol import store as kstore
        p2 = mock.patch.object(kstore, "DB", self.paths["kol"])
        p2.start()
        self.addCleanup(p2.stop)
        self.seed = SEED.seed(self.paths, empty=self.EMPTY, now=self.now, paused=True)
        pauza.reset()
        self.addCleanup(pauza.reset)

    def page(self, qs=None):
        # 14.12. (val 2, spoji-tokeni): /tokens without ?t= opens on the range list while that list is fresh and has a
        # token. raspon=[] says "fresh, nobody in a range", so these tests see "Najveći" whatever range data the
        # machine that runs them has
        return tokens.page(qs or {}, now=self.now, raspon=[])[1]


class TokeniWithData(Base):
    def test_first_sentence_tabs_and_rows(self):
        d = midcaplist.load(self.now)
        self.assertEqual(len(d["tokens"]), 500)
        self.assertEqual(d["n15"] + d["n2"], 500)
        h = self.page()
        m = re.search(r'<p class="mc-ans">([^<]+)</p>', h)
        self.assertTrue(m.group(1).startswith(f"Pratimo 500 tokena: {d['n15']} vrijedi 15 M $ ili više, {d['n2']} između "
                                              "2 i 15 M $."), m.group(1))
        self.assertIn("U zadnjih 7 dana skočilo ih je", m.group(1))
        # 14.12. (val 2, spoji-tokeni; prijedlog 7): one list with four chips. The two size tabs are one view,
        # "Najveći", which the page opens on when no token is in a range; "Skočili nedavno" is a link under the list
        # 25.12.: the chips are the row of the page (ui/html.red), and "Skočili" is a view of it
        seg = html.red("/tokens")
        self.assertEqual(re.findall(r'href="([^"]+)"', seg),
                         ["/tokens?t=raspon", "/tokens?t=najveci", "/tokens?t=skok", "/tokens?t=novi", "/bnb/tokeni"])
        self.assertIn('href="/tokens?t=najveci" class="on" aria-current="page">Najveći', seg)
        self.assertNotIn('href="/tokens?t=2"', h)
        self.assertIn('href="/tokens?t=skok"', h)
        mcs = [int(x) for x in re.findall(r'data-mc="(\d+)"', h)]
        self.assertEqual(len(mcs), d["n15"] + d["n2"])                   # what both old tabs showed, in one list
        self.assertEqual(sum(1 for x in mcs if x >= 15e6), d["n15"])
        self.assertTrue(all(x >= 2e6 for x in mcs))
        self.assertEqual(mcs, sorted(mcs, reverse=True))                 # market cap first
        # the head: title, the answer sentence, the search field, then the list
        order = [h.index(x) for x in ('<h1 class="ms-h1">Tokeni', '<p class="mc-ans">',
                                      'id="tk-f"', 'class="mc-list"')]
        self.assertEqual(order, sorted(order))
        self.assertIn('href="/token/', h)
        self.assertIn("Simbol ili adresa", h)
        self.assertIn('href="/dugorocno"', h)                            # Dugoročni: a link (its job still runs)
        # gone: the old views and the false sentences ("Novi" is a chip of the new list since 14.12., so it left this list)
        for gone in ("Jaki", "Uz evente", "Stariji od 24 h", "Skeniramo", "svake 2 min", "u zadnja 24 h",
                     "analizirano", "Trenutno nema novih tokena", "Od 15 M $", "2–15 M $"):
            self.assertNotIn(gone, h)

    def test_tier_two_and_jumped_tab(self):
        # 14.12. (val 2, spoji-tokeni): the 2-15 M $ tokens are part of "Najveći" (its address is the default view's);
        # "Skočili nedavno" keeps its address and its list, has a heading and (25.12.) lights its view in the row
        h = self.page({"t": "najveci"})
        self.assertEqual(h, self.page())
        mcs = [int(x) for x in re.findall(r'data-mc="(\d+)"', h)]
        self.assertTrue(any(2e6 <= x < 15e6 for x in mcs) and any(x >= 15e6 for x in mcs))
        h = self.page({"t": "skok"})
        self.assertEqual(re.findall(r'href="([^"]+)" class="on"', html.red("/tokens")), ["/tokens?t=skok"])
        self.assertIn("<h2 class=ms-h2><span>Skočili nedavno</span></h2>", h)
        ts = [int(x) for x in re.findall(r'data-ts="(\d+)"', h)]
        self.assertEqual(len(ts), 20)
        self.assertEqual(ts, sorted(ts, reverse=True))                  # by date
        self.assertRegex(h, r"\+\d+" + NB + r"% u \d+ (h|dan|dana), \d+\.\d+\.")
        self.assertRegex(h, r"prije skoka kupil[aeo] \d+ skupin[ae] novčanika")

    def test_groups_count_matches_the_owner_link(self):
        pl = midcaplist.pumps(self.paths["insajderi"], self.now)
        con = sqlite3.connect(self.paths["insajderi"])
        for p in pl:
            want = con.execute("SELECT COUNT(DISTINCT p.owner) FROM i2_part p JOIN i2_pp g ON g.owner = p.owner "
                               "WHERE g.cls = 'prije_pumpe' AND p.bought_before = 1 AND p.eid = ?", (p["eid"],)).fetchone()[0]
            self.assertEqual(p["groups"], want)
        con.close()
        self.assertTrue(any(p["groups"] for p in pl))
        self.assertTrue(any(not p["groups"] for p in pl))             # no early buyers: the phrase is left out
        self.assertEqual(tokens.groups_phrase(0), "")

    def test_hostile_symbol_and_name_escaped(self):
        with mock.patch("ui.coins.top", return_value=[]):               # "Novi" reads the coins' records: none here
            h = self.page() + self.page({"t": "najveci"}) + self.page({"t": "novi"}) + self.page({"t": "skok"})
        self.assertNotIn("<img src=x onerror=alert(7)>", h)
        self.assertNotIn("<b>name</b>", h)
        self.assertIn("&lt;img src=x onerror=alert(7)&gt;", h)

    def test_fast_with_600_tokens(self):
        SEED.seed(self.paths, n=600, now=self.now)
        t = time.time()
        for q in ({}, {"t": "najveci"}, {"t": "skok"}):
            self.page(q)
        self.assertLess((time.time() - t) / 3, 0.3)                    # ~0.02 s here

    def test_english(self):
        from ui import i18n
        tok = i18n.LANG.set("en")
        try:
            out = i18n.translate(html.page("Tokeni", self.page(), "/tokens"))
        finally:
            i18n.LANG.reset(tok)
        self.assertIn("We track 500 tokens:", out)
        self.assertIn("Jumped recently", out)
        self.assertIn("Symbol or address", out)
        self.assertNotIn("Pratimo", out)


class TokeniEmpty(Base):
    EMPTY = True

    def test_empty_state_never_claims_a_job(self):
        with mock.patch("ops.fokus.on", return_value=True):
            h = self.page()
        self.assertIn("Popis se puni: prvi podaci nakon sljedećeg osvježavanja.", h)
        with mock.patch("ops.fokus.on", return_value=False):
            h = self.page({"t": "skok"})
        self.assertIn("sakupljač je isključen", h)
        self.assertNotIn("Skeniramo", h)

    def test_databases_missing(self):
        for p in self.paths.values():
            if os.path.exists(p):
                os.remove(p)
        with mock.patch("ops.fokus.on", return_value=True):
            for q in ({}, {"t": "najveci"}, {"t": "novi"}, {"t": "skok"}):
                h = self.page(q)
                self.assertIn("Popis se puni", h)
        self.assertEqual(midcaplist.mcap_now(["x"]), {})


class Redirects(unittest.TestCase):
    def test_old_views_go_to_the_new_default(self):
        self.assertEqual(tokens.redirect_for("/tokens/jaki", {}), "/tokens")
        for qs in ({"view": "novi"}, {"v": "jaki"}, {"tab": "dugo"}, {"t": "nesto"}, {"t": "bnb"}, {"t": ""}):
            self.assertEqual(tokens.redirect_for("/tokens", qs), "/tokens", qs)
        # 14.12. (val 2, spoji-tokeni): the two size tabs are one view now, and ?t=novi is a view of the new list
        for qs in ({"t": "15"}, {"t": "2"}):
            self.assertEqual(tokens.redirect_for("/tokens", qs), "/tokens?t=najveci", qs)
        for qs in ({}, {"t": "raspon"}, {"t": "najveci"}, {"t": "novi"}, {"t": "skok"}):
            self.assertIsNone(tokens.redirect_for("/tokens", qs))
        self.assertEqual(tokens.tab_of({"t": "nesto"}), "najveci")


class Navigation(unittest.TestCase):
    def test_bottom_bar_same_order_for_every_role(self):
        # 8.12. (IZBORNIK, revizija, prijedlog 7): five items, Pregled is the logo and "Više" became Račun
        self.assertEqual([t for _h, _i, t in html.BOTTOM], ["Tokeni", "Influenceri", "Novčanici", "Tržište", "Račun"])
        bar = html.bottom_bar("/pregled")
        for b in (bar, admstrip.strip(bar)):
            names = re.findall(r"</span>([^<]+)</a>", b)   # Tržište twice: /trziste, and /market for the basic role
            self.assertEqual(names, ["Početna", "Tokeni", "Influenceri", "Novčanici", "Tržište", "Račun"])   # Početna 25.12.
        self.assertNotIn("/pravi-trade", bar)
        self.assertIn('<a href="/racun" class="on">', html.bottom_bar("/pravi-trade"))   # "Pravi trade" lives under Račun
        side = html.side_menu("/pregled", "/pregled")
        # 8.12.: the laptop menu follows the home page's order of names (Influenceri, Novčanici, then Tokeni, which
        # holds Provjera ruga, then Tržište, which holds Launchpadi), Račun last; Pregled is the logo above them
        order = [side.index(f'href="{h}"') for h in ("/pregled", "/kol", "/wallets", "/tokens", "/trziste", "/racun")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn('href="/pravi-trade"', side)

    def test_racun_groups_autopilot_and_telegram_link(self):
        # 8.12. (IZBORNIK, revizija, prijedlog 7): the "Više" page with its five groups became Račun (ui/racun.py): the
        # lists are menu items with a row of links under them, Račun keeps the account rows and the admins' part
        from ui import racun
        _t, body = racun.page({})
        heads = [h.strip() for h in re.findall(r"<div class=(?:ms-gt|\"ms-gt own-only\")>([^<]+)", body)]
        self.assertEqual(heads, ["Pretplata", "Vlasnik", "Sustav"])
        self.assertIn('href="/pravi-trade"', body)
        self.assertEqual('href="/autopilot"' in body, not html.AP_OFF)   # 27.11.: no public Autopilot page while off
        pod = html.red("/kol") + html.sve_html()                         # 25.12.: the row and the overview
        self.assertIn('href="/telegram-kanali"', pod)                    # one tap from Influenceri
        self.assertIn(">Telegram kanali</a>", pod)
        self.assertEqual(html.strana("/telegram-kanali")["name"], "Telegram kanali (informativno)")   # what the page calls itself
        # 8.12. (USKLADI-IZBORNIK): the note "osvježava se jednom u 5 dana" is gone; the 5-day rule for influencers
        # was abolished on 27.11. (CLAUDE.md), so the menu must not say it any more
        self.assertNotIn("5 dana", body + pod)
        self.assertNotIn("Pauzirano:", body)                             # the paused-Autopilot line left with its group

    def test_retired_pages_left_the_navigation_and_still_answer(self):
        import run_ui
        hrefs = {p["href"] for _s, items in html.SECTIONS for p in items}
        from ui import racun
        _t, vise = racun.page({})   # 8.12. (IZBORNIK): "Više" became Račun
        for path in umirovljeno.PAGES:
            self.assertNotIn(path, hrefs)
            self.assertNotIn(f'href="{path}"', vise)
            title, body = run_ui.route(path, {})
            self.assertIn(umirovljeno.LINE, body)
            self.assertIn('href="/tokens"', body)
            self.assertIn('href="/wallets"', body)
        self.assertIsNone(umirovljeno.page("/radar", {"arhiva": "1"}))   # the owner's archive view
        self.assertNotIn("/izvori", hrefs)                              # Telegram: one quiet link under Influenceri

    def test_false_sentences_are_gone(self):
        from ui import criteria, glossary  # noqa: F401
        self.assertNotIn("Hype skener</b> (svake 2 min)", criteria.page({})[1])
        with open(os.path.join(os.path.dirname(html.__file__), "glossary.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn('"Hype skener svake 2 minute gleda', src)
        self.assertNotIn("novi, jaki i dugoročni", str(html.SECTIONS))
        from ui import rangtable
        self.assertNotIn("svaka 3 h", rangtable.table([], "wallet", time.time()))


class TokenPage(Base):
    def _token(self, mint, mci, paused=True):
        from ui import pages
        with mock.patch.object(midcaplist, "mcap_now", return_value={mint: mci} if mci else {}), \
                mock.patch.object(pauza, "on", return_value=paused), \
                mock.patch("ui.evidence.live_pair", return_value=None), \
                mock.patch("ui.pages._token_status", return_value=None):
            return pages.token(mint, {})[1]

    def test_untracked_under_30k_has_no_buy(self):
        h = self._token(SEED.COOLDOG, (3100, False))
        self.assertIn("Ovaj token ne pratimo: vrijedi ispod 30.000 $ (pratimo tokene od 2 M $ naviše). Ispod su samo "
                      "podaci s tržišta i poveznice.", h)
        self.assertNotIn(">Kupi</button>", h)
        self.assertNotIn("Kupnja: demo", h)
        self.assertNotIn('id="qb-sheet"', h)

    def test_tracked_and_paused_wording(self):
        m = SEED.mint_of(0)
        h = self._token(m, (50e6, True), paused=True)
        self.assertIn("Na popisu midcap tokena", h)
        self.assertIn(">Kupi</button>", h)
        self.assertIn("Kupnja: samo ručno na Autopilotu. Automatske kupnje pravim novcem su pauzirane.", h)
        self.assertIn("pauzirane", h)                                    # the owner's manual buy row says so
        self.assertNotIn("Natjecanj", h)                                 # 19.11.: no competition buy any more
        self.assertNotIn(">Kupi</button>", admstrip.strip(h))            # only the owner's manual buy is left
        h = self._token(m, (50e6, True), paused=False)
        self.assertIn("Kupnja: ručno na Autopilotu (pravi novac).", h)

    def test_no_telegram_callers(self):
        from ui import pages
        with mock.patch("ui.tokenchart.calls", return_value=[(self.now - 60, "tg:kanal", 1e6), (self.now - 30, "abc", 2e6)]), \
                mock.patch("ui.kol.token_section", return_value=""):
            out = pages._callers_html("M", 3e6, self.now)
        self.assertIn("@abc", out)
        self.assertNotIn("kanal", out)
        self.assertNotIn("(TG)", out)


class Calls(Base):
    def _kol(self):
        from kol import store as kstore
        con = kstore.connect(self.paths["kol"])
        live, dead = SEED.mint_of(0), "Dead1111111111111111111111111111111111pump"
        con.execute("INSERT OR REPLACE INTO kols (handle, followers, score, stats) VALUES ('ana', 5000, 60, '{}')")
        con.execute("INSERT OR REPLACE INTO kols (handle, followers, score, stats) VALUES ('tg:kanal', 0, 70, '{}')")
        for i, (tok, h) in enumerate([(live, "ana"), (dead, "ana"), (SEED.COOLDOG, "ana"), (live, "tg:kanal")]):
            con.execute("INSERT OR REPLACE INTO calls (tweet_id, token, handle, ts, url, text, kind, first_by_kol, mcap0, "
                        "r1h, r24h) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (f"t{i}", tok, h, self.now - (i + 1) * 3600, "https://x.com/a/status/1", "x", "call", 1, 1e6,
                         0.1, 0.2))
        con.commit()
        con.close()
        return live, dead

    def test_split_keeps_tracked_first_and_counts_the_rest(self):
        mc = {"a": (40_000, False), "b": (20e6, True), "c": (10_000, False)}
        shown, hidden = midcaplist.split_calls(["a", "b", "c", "d"], lambda x: x, mc=mc)
        self.assertEqual(shown, ["b", "a"])
        self.assertEqual(hidden, ["c", "d"])
        self.assertEqual(midcaplist.hidden_line(3), "još 3 poziva na tokene koji danas vrijede ispod 30.000 $, nisu prošli provjeru ili još nisu provjereni")
        self.assertEqual(midcaplist.hidden_line(21), "još 21 poziv na tokene koji danas vrijede ispod 30.000 $, nisu prošli provjeru ili još nisu provjereni")

    def test_profile_lists_only_live_tokens_and_statistics_are_unchanged(self):
        from kol import store as kstore
        from ui import kol, kolsummary
        live, _dead = self._kol()
        before = kolsummary.verdict_stats(14, self.now, self.paths["kol"], os.path.join(self.d, "minute.db"))
        con = kstore.ro()
        con.row_factory = sqlite3.Row
        try:
            out = str(kol._last_calls(con, "ana", self.now))
            tab = kol.calls_table(con, "handle = ?", ("ana",), 500, "k", show_kol=False)
            rec = str(kol._recent_html(con, {}, self.now))
        finally:
            con.close()
        kolsummary._CACHE.clear() if hasattr(kolsummary, "_CACHE") else None
        after = kolsummary.verdict_stats(14, self.now, self.paths["kol"], os.path.join(self.d, "minute.db"))
        self.assertEqual(before, after)
        self.assertIn(f"/token/{live}", out.split("kl-dead")[0])
        self.assertIn("još 2 poziva na tokene koji danas vrijede ispod 30.000 $, nisu prošli provjeru ili još nisu provjereni", out)
        self.assertIn("još 2 poziva na tokene koji danas vrijede ispod 30.000 $, nisu prošli provjeru ili još nisu provjereni", tab)
        self.assertNotIn("tg:kanal", rec)
        self.assertNotIn("kanal", tab)

    def test_influenceri_makro_tab_and_no_telegram(self):
        # 8.12. (revizija, USKLADI-ODGOVORI, vlasnik: "Odobravam sve prijedloge"): /kol opens on Ljestvica under the
        # home page's after-cost number; the macro sentence moved from above the tabs into the Makro pane (2nd tab)
        from ui import kol
        # 25.12.: the views are the row of the page (ui/html.red); the leaderboard is the one it opens on
        self.assertIn('href="/kol#ljestvica" class="on"', html.red("/kol"))
        self.assertIn('href="/kol#makro" class=""', html.red("/kol"))
        v = {"index": {"v": 0.42, "n": 6, "lean": "bull", "day": 0}, "ts": self.now - 3600}
        s = kol.makro_sentence(v, self.now)
        self.assertTrue(s.startswith("Konsenzus najtočnijih makro influencera o BTC-u je bikovski (+0,42, 6 računa sa "
                                     "stavom)."), s)
        old = kol.makro_sentence({"index": None, "ts": self.now - 10 * 86400}, self.now)
        self.assertIn("Podaci su stari: zadnji izračun", old)
        self._kol()
        with mock.patch("makroinf.web.tab_html", return_value="<p>lista</p>"), \
                mock.patch("ui.kol.makro_sentence", return_value="Makro rečenica."):
            _t, page = kol.page({})
        self.assertGreater(page.index("Makro rečenica."), page.index("data-pane=makro"))
        self.assertIn('<div class=kl-pane data-pane=makro id=kl-makro hidden><p class="kl-mak">Makro rečenica.</p>', page)
        self.assertIn('data-pane=ljestvica id=kl-ljestvica>', page)
        self.assertNotIn("tg:kanal", page)
        self.assertNotIn("Telegram calleri", page)


class Pregled(Base):
    def test_wallets_first_autopilot_folded_last(self):
        from ui import pocetna
        with mock.patch.object(pocetna, "open_real", return_value=None), mock.patch.object(pauza, "on", return_value=True), \
                mock.patch.object(pocetna, "kol_later_row", return_value=R.rows([R.row("@ana")])), \
                mock.patch.object(pocetna, "makro_line", return_value=R.raw("<p>Makro.</p>")), \
                mock.patch.object(pocetna, "data_foot", return_value=""):
            _t, h = pocetna.page({}, now=self.now)
        i_w = h.index("Novčanici koji kupuju prije pumpe")
        i_s = h.index("Skočili nedavno")
        # 1.12. (vlasnik: "pokaži nešto svježe" na prvom ekranu): the fresh blocks come before the wallet list
        self.assertLess(h.index("Tokeni koji se sada miču"), i_w)
        self.assertNotIn("Upravo sada", h)                              # no buys seeded: the block is left out
        i_m = h.index("Makro influenceri")
        i_ap = h.index('id="pg-autopilot"')
        self.assertLess(i_w, i_s)
        self.assertLess(i_s, i_m)
        self.assertGreater(i_ap, i_m)
        self.assertIn('<details class="pg-ap"', h)                      # collapsed (no "open")
        self.assertNotIn('<details class="pg-ap" open', h)
        self.assertEqual(h.rindex("<details"), h.index('<details class="pg-ap"'))   # the last block
        self.assertIn("Autopilot (pauzirano)", h)
        self.assertNotIn('class="pg-open"', h)
        for gone in ("Najbolji ulaz sada", "Strategije u demu", "Najveći pogodak", "Telegram", "tg:", "uživo, pravi novac"):
            self.assertNotIn(gone, h)

    def test_open_real_position_line_stays_visible(self):
        from ui import pocetna
        tdb = os.path.join(self.d, "t.db")
        con = sqlite3.connect(tdb)
        con.execute("CREATE TABLE positions (id INTEGER PRIMARY KEY, mode TEXT, status TEXT, sol_in REAL)")
        con.executemany("INSERT INTO positions (mode, status, sol_in) VALUES (?,?,?)",
                        [("live", "open", 0.1), ("live", "open", 0.1), ("dry", "open", 5), ("live", "closed", 1)])
        con.commit()
        con.close()
        self.assertEqual(pocetna.open_real(tdb), (2, 0.2))
        with mock.patch.object(pocetna, "open_real", return_value=(2, 0.2)), \
                mock.patch.object(pocetna, "kol_later_row", return_value=""), \
                mock.patch.object(pocetna, "makro_line", return_value=""), \
                mock.patch.object(pocetna, "data_foot", return_value=""):
            _t, h = pocetna.page({}, now=self.now)
        self.assertIn(f"Otvoreno pravim novcem: 2 pozicije, uloženo 0,200{NB}SOL", h)
        self.assertLess(h.index('class="pg-open"'), h.index("Novčanici koji kupuju prije pumpe"))   # near the top
        self.assertLess(h.index('class="pg-open"'), h.index('id="pg-autopilot"'))

    def test_wallet_answers_plain(self):
        from ui import pocetna
        f = pocetna.wallet_facts(self.paths["insajderi"])
        a = pocetna.wallet_answers(f)
        self.assertEqual(len(a), 3)
        self.assertTrue(a[0].startswith("Našli smo 5 skupina novčanika koje kupuju prije skoka cijene"), a[0])
        self.assertEqual(pocetna.wallet_answers(None)[0][:28], "Još tražimo novčanike koji k")


class Removed(unittest.TestCase):
    """19.11. (vlasnik: "Makni event i zadnji sken ... Makni 'za whatsapp' I 'ideje' ... Makni natjecanje.")."""
    GONE = ("/events", "/radar", "/whatsapp", "/prijedlozi", "/natjecanje", "/copy-trading")

    def test_not_in_menu_vise_search_or_map_for_any_role(self):
        from ui import search
        hrefs = {p["href"] for _s, items in html.SECTIONS for p in items}
        from ui import racun, vodic
        _t, vise = racun.page({})    # 8.12. (IZBORNIK): "Više" became Račun, "Sve stranice" became Vodič
        _t, mapa = vodic.page({})
        js = html._pages_json() + json.dumps(html.pages_extra("admin", owner=True))
        for p in self.GONE:
            self.assertNotIn(p, hrefs)
            for body in (vise, admstrip.strip(vise), mapa, js):
                self.assertNotIn(f'"{p}"', body, p)
        for q in ("natjecanje", "eventi", "whatsapp", "ideje", "zadnji sken", "copy"):
            self.assertEqual([x["href"] for x in search.pages(q) if x["href"] in self.GONE], [], q)
        self.assertNotIn("/natjecanje", str(html.NAV_PREFIX))

    def test_redirects_and_posts(self):
        from ui import maknuto
        for p in self.GONE + ("/watch", "/natjecanje/x", "/prijedlozi/y"):
            self.assertIn(maknuto.redirect(p), ("/pregled", "/tokens"), p)
        self.assertEqual(maknuto.redirect("/events"), "/tokens")
        self.assertEqual(maknuto.redirect("/natjecanje"), "/pregled")
        self.assertEqual(maknuto.gone("/natjecanje/buy"), (303, "/pregled"))
        self.assertEqual(maknuto.gone("/natjecanje/copy/follow"), (303, "/pregled"))
        self.assertEqual(maknuto.gone("/prijedlozi/add")[0], 410)
        self.assertEqual(maknuto.gone("/whatsapp/poslano")[0], 410)
        self.assertIsNone(maknuto.gone("/natjecanje/pozivnica/jednokratni"))
        self.assertIsNone(maknuto.redirect("/tokens"))


class RemovedHttp(unittest.TestCase):
    ENV = ("UI_PASSWORD", "UI_PASS_IVAN", "UI_PASS_JURE", "UI_USERS", "UI_ADMINS", "UI_TEST_PASSWORD", "TRADE_OWNER",
           "DATA_DIR")

    def setUp(self):
        from league import profiles, roles, store
        self.old = {k: os.environ.get(k) for k in self.ENV}
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self._old_db = store.DB
        store.DB = os.path.join(self.d, "league.db")
        os.environ.update(DATA_DIR=self.d, UI_USERS="Ivan,Jure", UI_PASS_IVAN="ivanpw", UI_PASS_JURE="jurepw",
                          UI_PASSWORD="shared", UI_TEST_PASSWORD="gledam")
        os.environ.pop("UI_ADMINS", None)
        os.environ.pop("TRADE_OWNER", None)
        profiles.reset_cache()
        roles.reset_cache()

    def tearDown(self):
        from league import roles, store
        store.DB = self._old_db
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        roles.reset_cache()

    def test_http(self):
        import importlib
        import threading
        import urllib.error
        import urllib.parse
        import urllib.request
        import run_ui
        from league import members
        importlib.reload(run_ui)
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        op = urllib.request.build_opener(NoRedirect)

        def call(path, data=None, cookie=""):
            headers = {"Cookie": cookie} if cookie else {}
            if data is not None:
                headers["Origin"] = base
                sess = cookie.split(";")[0].split("=", 1)[1] if cookie.startswith(run_ui.COOKIE + "=") else ""
                data = {**data, "_csrf": run_ui.csrf_token(sess)}
            req = urllib.request.Request(base + path, data=urllib.parse.urlencode(data).encode() if data else None,
                                         headers=headers)
            try:
                r = op.open(req)
            except urllib.error.HTTPError as e:
                r = e
            return r.code, r.headers, r.read().decode("utf-8", "replace")

        code, hdr, _ = call("/prijava", {"name": "Jure", "pw": "jurepw", "next": "/"})
        self.assertEqual(code, 303)
        jure = hdr["Set-Cookie"].split(";")[0]
        self.assertEqual(call("/prijava", cookie=jure)[1]["Location"], "/pregled")   # logged in: Pregled
        for lang in ("hr", "en"):
            ck = jure + f"; cb_lang={lang}"
            for p, to in (("/events", "/tokens"), ("/radar", "/tokens"), ("/whatsapp", "/pregled"),
                          ("/prijedlozi", "/pregled"), ("/natjecanje", "/pregled"), ("/natjecanje/Ivan", "/pregled"),
                          ("/copy-trading", "/pregled"), ("/watch", "/tokens")):
                code, hdr, _ = call(p, cookie=ck)
                self.assertEqual((code, hdr["Location"]), (303, to), (lang, p))
        code, hdr, _ = call("/natjecanje/buy", {"token": "x", "size": "50"}, jure)
        self.assertEqual((code, hdr["Location"]), (303, "/pregled"))
        self.assertEqual(call("/prijedlozi/add", {"text": "x"}, jure)[0], 410)
        # an admin still makes invite links; registration with one lands on Pregled
        code, hdr, _ = call("/natjecanje/pozivnica/jednokratni", {}, jure)
        self.assertEqual(code, 303)
        self.assertTrue(hdr["Location"].startswith("/zahtjevi?ok="), hdr["Location"])
        con = members.connect()
        try:
            tok = con.execute("SELECT token FROM invites ORDER BY rowid DESC LIMIT 1").fetchone()[0]
        finally:
            con.close()
        code, hdr, _ = call("/registracija", {"k": tok, "name": "Novak", "email": "n@x.hr", "pw": "novakpw12345",
                                              "pw2": "novakpw12345"})
        self.assertEqual((code, hdr["Location"]), (303, "/pregled"))
        body = call("/racun", cookie=jure)[2]   # 8.12. (IZBORNIK): "Više" (/vise) became Račun
        for p in ("/natjecanje", "/events", "/whatsapp", "/prijedlozi", "/radar"):
            self.assertNotIn(f'href="{p}"', body)


if __name__ == "__main__":
    unittest.main()
