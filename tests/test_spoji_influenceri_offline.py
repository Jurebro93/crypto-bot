"""14.12.2026 (val 2, paket spoji-influenceri; revizija 8.12., prijedlozi 7, 8 i 9): influencers in the app are one
page with two views and one profile.

- /kol has two views (Ljestvica | Makro); "Upravo zvali" and the call power on larger tokens are folds under the
  ranking; the rows to /kol/analize, the old "Za kopiranje" ranking and the insider row are ONE admin block, so a
  member's copy has no link to a page that prints rules and thresholds.
- Old addresses keep working as a 303: /kol-makro -> /kol#makro (everyone), /kol/analize and /ekipe -> /kol#ljestvica
  and /kol/<ime>/vise -> /kol/<ime>#ostalo (everyone but an admin). The targets carry their own fragment, and the
  script of /kol sends an old /kol#<id> to /kol/analize only when the admin block is in the page: no loop.
- The call-power fold reads the stored result of veliki/moc.py (top and bottom); nothing is computed or fetched.
- The profile says the rule in words (no "+10 %", no "stop −20 %", no score for a member) and has "svi pozivi ·
  s kim zove zajedno · kako mjerimo" behind "Više"; the possible link with a wallet is sentences only, for a public
  tracked X account, never with an address and never on a public page.
- The macro profile has two screens too; app texts do not print the minimum number of episodes.
- Every new or reworded text has its English pair in ui/i18n_en.json (no new paid translation of fixed text).
Offline: temp kol.db, minute.db, moc.db, makroinf.db and league.db only.
"""
import importlib
import json
import os
import re
import sqlite3
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# the fixtures of the two packages this one builds on (modules, not classes: their own tests are not run twice)
from tests import test_kolprati_offline as TK  # noqa: E402
from tests import test_makrojavno_offline as TM  # noqa: E402
from ui import admstrip, kol as ukol, kolprati as KP, public  # noqa: E402

NOW, D = TK.NOW, 86400
WALLET = TK.tok("WALLET")                       # an address that must never be printed
# three accounts of a stored call-power result: one with an app profile (stored there in another casing), one with a
# macro profile only, one with neither; a weakest account, and one that is in both lists
MOC_TOP = [{"handle": "Full", "posts": 18, "tokens": 11, "x24h": 0.021, "lo": -0.012, "hi": 0.034},
           {"handle": "MakroTip", "posts": 30, "tokens": 4, "x24h": 0.011, "lo": 0.001, "hi": 0.03},
           {"handle": "Nitko", "posts": 9, "tokens": 2, "x24h": 0.004, "lo": None, "hi": None}]
MOC_BOTTOM = [{"handle": "Slab", "posts": 12, "tokens": 3, "x24h": -0.05, "lo": -0.09, "hi": -0.01},
              {"handle": "nitko", "posts": 9, "tokens": 2, "x24h": 0.004, "lo": None, "hi": None}]
MAKRO_VIEW = {"ranked": [{"handle": "MakroTip"}], "few": [{"handle": "slab"}]}
# a word of every text this package adds or rewords: a segment holding one of them must be in the static dictionary
NEW_WORDS = ("Moć poziva na većim", "Najjači", "Najslabiji", "tokena: <", "> do <", "(administrator)", "stari prikaz",
             "zadnji pozivi, s kim zove", "svi pozivi", "kim zove zajedno", "kako mjerimo", "kratkom razmaku",
             "zajednički tokeni", "prvi poziv računa", "kao da si kupio", "Čisto mjerenje", "koliko taj postotak",
             "Prošli pozivi", "osjetno poraste", "osjetan rast", "veći pad", "većeg pada", "Prvi sat: što se",
             "po horizontu, sve izjave", "nedovoljno dokaza", "premalo izmjerenih epizoda",
             "Premalo izmjerenih epizoda", "dovoljno izmjerenih epizoda", "epizoda: premalo za presudu", "· ocjena",
             "Moguća veza", "ljestvica trgovaca", "ljestvice trgovaca", "Taj je novčanik", "pod tim imenom",
             "Svi izmjereni računi", "Dan nakon objave", "izmjerenih ishoda", "Izmjerenih epizoda")
# the tooltips of the small squares carry the token's symbol and the time ("FU00 · 11.12. 10:00 · veći pad"): one
# segment per symbol, as before the rewording, so no fixed pair can cover them
TOOLTIP = re.compile(r"^\S+ · .+ · (osjetan rast u \{\d+\} min|veći pad)$")


def moc_store(path, top=MOC_TOP, bottom=MOC_BOTTOM, ts=NOW, **more):
    """A stored result as veliki/moc.py writes it (kv row: ts, top, bottom, ranked_n)."""
    from veliki import moc
    con = moc.connect(path)
    con.execute("INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)",
                (moc.KV, json.dumps({"ts": ts, "top": top, "bottom": bottom, "ranked_n": len(top) + 2, **more})))
    con.commit()
    con.close()


def text(html):
    """The page as a reader sees it: no styles or scripts, the hard space as a space, a block's end as a space;
    title= texts stay."""
    html = re.sub(r"(?s)<style>.*?</style>|<script>.*?</script>", "", html)
    html = re.sub(r'title="([^"]*)"', r"> \1 <", html)
    html = re.sub(r"</?(?:span|b|a|small|i|em|code)\b[^>]*>", "", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html).replace(" ", " ")).strip()


def ours(missing):
    return [k for k in missing if any(w in k for w in NEW_WORDS) and not TOOLTIP.match(k)]


class Kol(TK.Base):
    def setUp(self):
        super().setUp()
        moc_store(self.modb)

    def board(self, rang="<p>stari rang za kopiranje</p>", view=MAKRO_VIEW):
        with mock.patch("ui.kol.ap_follows", return_value={}), \
                mock.patch.object(ukol, "rang_pane", lambda now=None: rang), \
                mock.patch("makroinf.web.tab_html", return_value="<p>makro</p>"), \
                mock.patch("makroinf.web.view", return_value=view), \
                mock.patch.object(ukol, "makro_sentence", lambda v=None, now=None: "Makro."):
            return ukol.page({})[1]

    def profile(self, h):
        with mock.patch("ui.kol.ap_follows", return_value={}):
            return ukol.kol_page(h, {})[1]

    def ids(self, rows, bought=None):
        con = sqlite3.connect(self.kdb)
        con.executemany("INSERT INTO kol_ids (wallet, name, twitter, source) VALUES (?,?,?,?)", rows)
        if bought is not None:
            con.execute("UPDATE kols SET stats = ? WHERE handle = 'full'", (json.dumps({"measured": 20, "bought": bought}),))
        con.commit()
        con.close()
        self._clear()


class TwoViews(Kol):
    def test_two_views_two_folds_and_one_admin_block(self):
        # 25.12.: the row of the page (ui/html.RED) has the two views, the fold with the calls and the Telegram list
        from ui import html as H
        self.assertEqual([h for h, _n in H.RED["/kol"]], ["/kol#ljestvica", "/kol#pozivi", "/kol#makro"])   # 26.12.: no Telegram
        body = self.board()
        self.assertEqual(re.findall(r"data-pane=(\w+) id=", body), ["ljestvica", "makro"])
        for hs in ("ljestvica", "makro"):      # 25.12. (review): else a link from another page opens past the title and the sentence
            self.assertNotRegex(body, rf'\bid="?{hs}\b')
        first = body[body.index("data-pane=ljestvica"):body.index("data-pane=makro")]
        moc = first.index("<details class=kl-fold id=moc><summary>Moć poziva na većim tokenima</summary>")
        calls = first.index("<details class=kl-fold id=pozivi><summary>Zadnji pozivi</summary>")
        self.assertLess(first.index("class=kl-th"), moc)                 # under the ranking, not above it
        self.assertLess(moc, calls)
        self.assertNotIn(" open", first[moc:moc + 40] + first[calls:calls + 40])     # both closed until asked for
        # the admin block: after both panes, with the rows to /kol/analize, the old ranking and the insider row
        a = body.index("<div class=adm-only id=kl-adm>")
        self.assertGreater(a, body.index("data-pane=makro"))
        adm = body[a:body.index("<script>", a)]
        for want in ('href="/kol/analize#zajedno"', 'href="/kol-insajderi"', "stari rang za kopiranje",
                     "<details id=kopiranje><summary>Za kopiranje (stari prikaz)</summary>", "Analize (administrator)"):
            self.assertIn(want, adm, want)
        self.assertEqual(body.count("id=kl-adm"), 1)
        # a member's copy: no link to the pages that print rules, no old ranking, and the page's script is whole
        mem = admstrip.strip(body)
        for bad in ('href="/kol/analize', "href=/kol/analize", "kol-insajderi", "id=kopiranje", "Za kopiranje",
                    "stari rang", "id=kl-adm", "(administrator)"):
            self.assertNotIn(bad, mem, bad)
        script = ukol.KL_JS.replace("__OLD__", json.dumps(list(ukol.OLD_IDS)))
        self.assertTrue(mem.endswith(script))
        self.assertEqual(re.findall(r"data-pane=(\w+) id=", mem), ["ljestvica", "makro"])
        for keep in ("<details class=kl-fold id=moc>", "<details class=kl-fold id=pozivi>", "Makro."):
            self.assertIn(keep, mem, keep)
        # the page without any data has the two views as well
        with mock.patch.object(ukol.store, "ro", return_value=None), \
                mock.patch.object(ukol, "makro_pane", lambda now=None: "<div class=kl-pane data-pane=makro id=kl-makro hidden></div>"):
            empty = ukol.page({})[1]
        self.assertEqual(re.findall(r"data-pane=(\w+) id=", empty), ["ljestvica", "makro"])

    def test_script_goes_to_the_analyses_only_from_the_admin_copy(self):
        js = ukol.KL_JS
        self.assertIn("if(__OLD__.includes(hs)&&q('#kl-adm')){location.replace('/kol/analize#'+hs);return}", js)
        self.assertEqual(js.count("/kol/analize"), 1)                    # no redirect there without the guard
        # the old tab ids are folds now: a member's #kopiranje has nothing on this page and goes to the wallets
        self.assertIn("if(hs==='kopiranje'){if(k){k.open=true;k.scrollIntoView()}else{location.replace('/wallets');return}}", js)
        self.assertIn("if(hs==='pozivi'||hs==='moc'){pane('ljestvica');", js)
        self.assertIn("if(!hs||hs==='makro'||hs==='ljestvica')pane(hs||'ljestvica')", js)   # 25.12.: "Back" to /kol too
        # the fragments the redirects and the folds use are not old ids (an old id leaves the page)
        for h in ("ljestvica", "makro", "pozivi", "moc", "kopiranje", "ostalo"):
            self.assertNotIn(h, ukol.OLD_IDS, h)

    def test_anchor_targets_clear_the_sticky_header(self):
        # 21.12.: the old addresses land on /kol#makro, /kol#ljestvica and /kol/<ime>#ostalo; the header stays on top
        # of the page (60 px), so every target keeps a scroll margin. 25.12.: under the header stays the row of views too,
        # so on every page that has it all targets keep the room of both; on a profile the row does not stay: 80 px
        from ui import html as H
        self.assertIn(".kl-vise{scroll-margin-top:80px}", ukol.KL_CSS)
        self.assertIn("main:has(>.ms-red:not(.mir)) [id]{scroll-margin-top:125px}", H.BAR_CSS)
        self.assertIn('class="ms-red" ', H.red("/kol"))
        self.assertIn('class="ms-red mir" ', H.red("/kol/full"))
        page = self.board()
        for target in ("<div class=kl-pane data-pane=ljestvica id=kl-ljestvica>", "<div class=kl-pane data-pane=makro id=kl-makro",
                       "<details class=kl-fold id=moc>", "<details class=kl-fold id=pozivi>"):
            self.assertIn(target, page, target)                          # the classes the margins hang on
        self.assertIn("<details class=kl-vise id=ostalo>", self.profile("full"))

    def test_call_power_rows_without_a_profile_keep_the_arrow_column(self):
        # 21.12.: a row with no profile to open is a <div> without the arrow; it reserves the arrow's width (the 12 px
        # gap, the arrow and its margin), so its numbers stand in the column of the rows above
        self.assertIn(".kl-moc div.ms-row{padding-right:22px}", ukol.KL_CSS)
        self.assertTrue(str(ukol.moc_row({"handle": "nobody", "x24h": 0.01})).startswith('<div class="ms-row">'))
        linked = str(ukol.moc_row({"handle": "full", "x24h": 0.01}, "/kol/full"))
        self.assertTrue(linked.startswith('<a class="ms-row" href="/kol/full">'))
        self.assertIn("ms-chev", linked)

    def test_old_addresses(self):
        S = ukol.spojeno
        for admin in (False, True):
            for qs in (None, {}, {"str": "1"}, {"x": "1"}):
                self.assertEqual(S("/kol-makro", qs, admin), "/kol#makro", (admin, qs))
            for qs in ({"str": "2"}, {"str": "7"}, {"str": ""}):          # the list's next pages stay pages
                self.assertIsNone(S("/kol-makro", qs, admin), (admin, qs))
            for p in ("/kol", "/kol/full", "/kol/full/pozivi", "/kol-makro/lista", "/kol-makro/biblioteka",
                      "/kol-makro/MacroMan", "/kol-insajderi", "/kol//vise", "/kol/a/b/vise", "/kol/full/vise/x",
                      "/ekipe/x", "/ekipe2", "/", "/tokens", "/wallets", "/pregled", "/influencers", "/vise"):
                self.assertIsNone(S(p, {}, admin), (admin, p))
        for p, to in (("/kol/analize", "/kol#ljestvica"), ("/ekipe", "/kol#ljestvica"),
                      ("/kol/full/vise", "/kol/full#ostalo"), ("/kol/a b/vise", "/kol/a%20b#ostalo"),
                      ("/kol/tg:kanal/vise", "/kol/tg%3Akanal#ostalo")):
            self.assertEqual(S(p, {}, False), to, p)
            self.assertEqual(S(p, None), to, p)                           # not an admin unless said so
            self.assertIsNone(S(p, {}, True), p)                          # the admin keeps the page
        for bad in ((None,), (5, {}), ("/kol-makro", "str=1"), ("/kol-makro", 3, False)):   # never raises
            self.assertIsNone(S(*bad), bad)


class CallPower(Kol):
    def test_stored_result_as_the_pages_read_it(self):
        pr = KP.power_rows(NOW)
        self.assertEqual(sorted(pr), ["bottom", "n", "rows", "top", "ts"])
        self.assertEqual((pr["ts"], pr["n"]), (float(NOW), 5))
        self.assertEqual([r["handle"] for r in pr["top"]], ["Full", "MakroTip", "Nitko"])
        self.assertEqual([r["handle"] for r in pr["bottom"]], ["Slab", "nitko"])
        self.assertEqual([r["handle"] for r in pr["rows"]], ["Full", "MakroTip", "Nitko", "Slab"])   # each account once
        empty = {"ts": None, "n": 0, "top": [], "bottom": [], "rows": []}
        moc_store(self.modb, ts=NOW - 5 * D)                                  # stale
        self.assertEqual(KP.power_rows(NOW), empty)
        moc_store(self.modb, top="x", bottom=None)                            # not what the job writes
        self.assertEqual(KP.power_rows(NOW)["rows"], [])
        with mock.patch.dict(os.environ, {"MOC_DB": os.path.join(self.d, "nema.db")}):   # missing
            self.assertEqual(KP.power_rows(NOW), empty)
        with mock.patch("veliki.moc.latest", side_effect=RuntimeError("x")):  # unreadable: never raises
            self.assertEqual(KP.power_rows(NOW), empty)
            self.assertIsNone(KP.power("full", NOW))

    def test_the_profile_reads_top_and_bottom_only(self):
        # no job stores every ranked account ("svi") today; a result that carried them is read only when asked for
        moc_store(self.modb, svi=MOC_TOP + MOC_BOTTOM + [{"handle": "Sredina", "posts": 8, "tokens": 2, "x24h": 0.002}])
        self.assertIsNone(KP.power("sredina", NOW))
        self.assertIsNone(KP.power("sredina", NOW, wide=False))
        self.assertEqual(KP.power("SREDINA", NOW, wide=True)["posts"], 8)
        self.assertNotIn("Sredina", [r["handle"] for r in KP.power_rows(NOW, wide=False)["rows"]])
        # the public profile and the first screen ask as before: the same row as the stored one
        con = self.con()
        d = KP.detail(con, "full", NOW)
        con.close()
        self.assertEqual(d["power"], {"x24h": 0.021, "posts": 18, "tokens": 11, "lo": -0.012, "hi": 0.034})
        self.assertEqual(KP.power("slab", NOW)["x24h"], -0.05)                # the weakest are found too

    def test_fold_lists_the_strongest_and_the_weakest(self):
        with mock.patch("makroinf.web.view", return_value=MAKRO_VIEW) as view:
            fold = ukol.moc_fold(NOW, {"full": "full"})
        view.assert_called_once()                                             # one read of the macro accounts
        self.assertTrue(fold.startswith("<details class=kl-fold id=moc><summary>Moć poziva na većim tokenima</summary>"))
        self.assertTrue(fold.endswith("</details>"))
        strong, weak = fold.split("<b>Najslabiji</b>")
        self.assertIn("<b>Najjači</b>", strong)
        rows = re.findall(r"<li>(.*?)</li>", fold)
        # 21.12. (review): an account stored in both lists is printed once, among the weakest (the weakest stay whole)
        self.assertEqual(len(rows), 4)
        # a row links to the account's app profile in the spelling stored there, else to its macro profile, else nowhere
        self.assertIn('href="/kol/full"', rows[0])
        self.assertIn('href="/kol-makro/MakroTip"', rows[1])
        self.assertIn('href="/kol-makro/slab"', rows[2])
        self.assertNotIn("href", rows[3])
        self.assertIn("@Slab", weak)
        self.assertIn("@nitko", weak)
        self.assertNotIn("itko", strong)
        for bad in ("x.com", "twitter.com", "http", "/influencer", "/macro-influencer"):   # no link leaves the app
            self.assertNotIn(bad, fold, bad)
        t = text(fold)
        self.assertIn("@Full tokena: 11 · objava: 18 +2,1 % od −1,2 % do +3,4 %", t)
        self.assertIn("@nitko tokena: 2 · objava: 9 +0,4 %", t)
        self.assertNotIn("+0,4 % od", t)                                      # no range without both ends
        self.assertIn("@Slab tokena: 3 · objava: 12 −5,0 % od −9,0 % do −1,0 %", t)
        self.assertIn("Ovo je mjerenje, a ne preporuka.", t)
        for bad in ("token-dana", "različitim tokenima", "interval", "95", "90 %", "klaster", "Wilson"):
            self.assertNotIn(bad, t, bad)
        # each number and handle of a row text is its own element: one dictionary entry whatever the signs are
        self.assertIn("od <span class=kl-n translate=no>−1,2 %</span> do <span class=kl-n translate=no>+3,4 %</span>", rows[0])
        self.assertIn("<span class=kl-n translate=no>@Full</span>", rows[0])

    def test_fold_with_a_short_ranking_is_one_list_under_a_neutral_heading(self):
        # 21.12. (review): veliki/moc.py stores top = the first 20 and bottom = the last 5 of the ranking, so with 6 to
        # 20 ranked accounts every "weakest" is also in "top". The list then holds the whole ranking, accounts with a
        # negative move included: it is not headed "Najjači", and the weakest do not vanish
        ranked = [{"handle": f"acc{i}", "posts": 9, "tokens": 3, "x24h": (3 - i) / 100, "lo": (2 - i) / 100,
                   "hi": (5 - i) / 100} for i in range(8)]
        moc_store(self.modb, top=ranked[:20], bottom=ranked[-5:][::-1])
        fold = ukol.moc_fold(NOW, {})
        self.assertIn("<b>Svi izmjereni računi</b>", fold)
        self.assertNotIn("Najjači", fold)
        self.assertNotIn("Najslabiji", fold)
        self.assertEqual(re.findall(r"@acc\d", text(fold)), [f"@acc{i}" for i in range(8)])     # each once, best first
        self.assertIn("@acc7 tokena: 3 · objava: 9 −4,0 %", text(fold))
        # 22 ranked: the overlap is partial; the weakest five stay whole and the strongest list ends before them
        ranked = [{"handle": f"r{i:02d}", "posts": 9, "tokens": 3, "x24h": (10 - i) / 100, "lo": (9 - i) / 100,
                   "hi": (12 - i) / 100} for i in range(22)]
        moc_store(self.modb, top=ranked[:20], bottom=ranked[-5:][::-1])
        fold = ukol.moc_fold(NOW, {})
        strong, weak = fold.split("<b>Najslabiji</b>")
        self.assertIn("<b>Najjači</b>", strong)
        self.assertEqual(re.findall(r"@r\d\d", text(strong)), [f"@r{i:02d}" for i in range(17)])
        self.assertEqual(re.findall(r"@r\d\d", text(weak)), [f"@r{i:02d}" for i in (21, 20, 19, 18, 17)])
        # the sub-texts of these rows may wrap on a phone instead of being cut
        self.assertIn("<ul class=\"ms-list kl-moc\">", fold)
        self.assertIn(".kl-moc .ms-row .ms-t,.kl-moc .ms-row .ms-s{white-space:normal}", ukol.KL_CSS)

    def test_fold_is_absent_without_a_fresh_result_and_never_raises(self):
        self.assertIn("id=moc", ukol.moc_fold(NOW, {}))
        with mock.patch("makroinf.web.view", side_effect=RuntimeError("x")):     # the rows stand without macro links
            fold = ukol.moc_fold(NOW, {"full": "full"})
        self.assertIn('href="/kol/full"', fold)
        self.assertNotIn("/kol-makro/", fold)
        with mock.patch("makroinf.web.view", return_value=None):                 # before the first macro scores
            self.assertNotIn("/kol-makro/", ukol.moc_fold(NOW, {}))
        moc_store(self.modb, top=MOC_TOP[:1], bottom=[])
        one = ukol.moc_fold(NOW, {})
        self.assertIn("<b>Svi izmjereni računi</b>", one)                        # five or fewer ranked: the whole
        self.assertNotIn("Najslabiji", one)                                      # ranking, one list
        self.assertNotIn("Najjači", one)
        moc_store(self.modb, ts=NOW - 5 * D)
        self.assertEqual(ukol.moc_fold(NOW, {"full": "full"}), "")
        with mock.patch.dict(os.environ, {"MOC_DB": os.path.join(self.d, "nema.db")}):
            self.assertEqual(ukol.moc_fold(NOW, {}), "")
            body = self.board()
        self.assertNotIn("id=moc", body)
        self.assertIn("<details class=kl-fold id=pozivi>", body)                 # the page stands without the fold
        with mock.patch.object(KP, "power_rows", side_effect=RuntimeError("x")):
            self.assertEqual(ukol.moc_fold(NOW, {}), "")

    def test_fold_on_the_page_links_by_the_stored_handles(self):
        body = self.board()
        fold = body[body.index("<details class=kl-fold id=moc>"):body.index("<details class=kl-fold id=pozivi>")]
        self.assertIn('href="/kol/full"', fold)                                  # stored as "Full" by the measurement
        self.assertIn('href="/kol-makro/MakroTip"', fold)
        self.assertEqual(len(re.findall(r"<li>", fold)), 4)


class Profile(Kol):
    def test_member_copy_says_the_rule_in_words(self):
        body = self.profile("full")
        mem = admstrip.strip(body)
        more = mem[mem.index("<details class=kl-vise id=ostalo>"):]
        self.assertIn("<summary><span>Više<small>prvi sat nakon poziva, zadnji pozivi, s kim zove</small></span></summary>"
                      '<p class=kl-links><a href="/kol/full/pozivi">svi pozivi</a> · <a href="#zajedno">s kim zove zajedno'
                      '</a> · <a href="#kako">kako mjerimo</a></p>', more)
        order = [more.index(x) for x in ('id="brojke"', 'id="zajedno"', 'id="kako"', "<div class=kl-g2>")]
        self.assertEqual(order, sorted(order))
        t = text(mem)
        for bad in ("bodovi", "prije stopa", "stop −20", "+10 % u ", "+10 % za ", "dođe do +10", "zeleno +10",
                    "· ocjena ", "Kako je dobio ocjenu"):
            self.assertNotIn(bad, t, bad)
        self.assertNotIn("/vise", mem)
        for want in ("osjetan rast prije većeg pada", "zeleno: osjetan rast ili u plusu · crveno: ne",
                     "Koliko ga tržište sluša", "Brzi izlaz: prodaja kad cijena osjetno poraste, na većem padu ili nakon "
                     "sat vremena.", "Pozivi na vrlo male tokene se ne broje. Pojmovnik"):
            self.assertIn(want, t, want)
        self.assertRegex(t, r"U prvom satu \d+ od \d+ poziva osjetno poraste\.")
        self.assertRegex(t, r"FU0\d · [^<>]*? · (osjetan rast u \d+ min|veći pad)")       # the squares' tooltips
        # the admin's copy keeps the score and the rows to the archive
        self.assertIn("<span class=adm-only> · ocjena 40</span>", body)
        adm = body[body.index("<div class=adm-only><ul"):]
        adm = adm[:adm.index("</ul></div>")]
        self.assertIn('href="/kol/full/vise#ocjena"', adm)
        self.assertIn('href="/kol/full/vise#ekipa"', adm)

    def test_who_they_call_with_and_how_we_measure(self):
        more = self.profile("full")
        more = more[more.index("<details class=kl-vise id=ostalo>"):]
        z = more[more.index('id="zajedno"'):more.index('id="kako"')]
        self.assertIn("<span>S kim zove zajedno</span>", z)
        self.assertIn("Isti token u kratkom razmaku zvali su i ovi računi, u zadnjih 30 dana. To pokazuje tko objavljuje "
                      "iste tokene u isto vrijeme, a ne dogovor među njima.", text(z))
        self.assertEqual(re.findall(r'href="([^"]+)"', z), ["/kol/plain"])       # @plain called two of his tokens
        self.assertIn("@plain zajednički tokeni: 2", text(z))
        how = more[more.index('id="kako"'):more.index("<div class=kl-g2>")]
        lines = re.findall(r"<li>(.*?)</li>", how)
        self.assertEqual(len(lines), 5)
        self.assertEqual(lines[2], ukol.METHOD_3)
        self.assertEqual([lines[i] for i in (0, 1, 3, 4)], [KP.TXT["hr"]["method"][i] for i in (0, 1, 3, 4)])
        self.assertNotIn("još se ne prikazuju", how)                             # the app does list fresh calls
        # an account nobody called with: no section and no link to it
        good = self.profile("good")
        self.assertNotIn('id="zajedno"', good)
        self.assertNotIn("#zajedno", good)
        self.assertIn('<a href="#kako">kako mjerimo</a>', good)
        # the texts the app says in its own words are the app's: the public texts are not edited
        for v in KP.TXT["hr"].values():
            self.assertNotIn(ukol.METHOD_3, v if isinstance(v, (list, tuple)) else [v])
        # a bot and an account whose numbers cannot be read keep the page they had: no fold, no new sections
        for h in ("botty",):
            self.assertNotIn("kl-vise id=ostalo", self.profile(h))
            self.assertNotIn('id="kako"', self.profile(h))

    def test_possible_link_is_sentences_only_and_only_for_a_public_account(self):
        self.assertNotIn("Moguća veza", self.profile("full"))                    # no leaderboard lists a wallet
        self.ids([(WALLET, "Full", "FULL", "kolscan"), (TK.tok("BOTW"), "B", "botty", "kolscan"),
                  (TK.tok("RUCNO"), "P", "plain", "rucno")])
        body = self.profile("full")
        mem = admstrip.strip(body)
        more = mem[mem.index("<details class=kl-vise id=ostalo>"):]
        self.assertGreater(more.index('id="veza"'), more.index('id="kako"'))     # inside "Više", after the method
        v = more[more.index("<h2", more.index('id="kako"') + 1):more.index("<div class=kl-g2>")]
        self.assertEqual(text(v), "Moguća veza s novčanikom Javna ljestvica trgovaca (KOLscan) vodi jedan novčanik pod "
                                  "imenom ovog računa. To je moguća veza, a ne dokaz da je novčanik njegov.")
        self.assertIn("(<span class=kl-n translate=no>KOLscan</span>)", v)
        for bad in ("<table", "<a ", "href", "solscan", WALLET, WALLET[:6]):
            self.assertNotIn(bad, v, bad)
        self.assertNotIn(WALLET, body)                                           # nor anywhere else on the profile
        # one wallet and a counted purchase: "that wallet"
        self.ids([], bought=4)
        v = self.profile("full")
        self.assertIn("a ne dokaz da je novčanik njegov. Taj je novčanik kupio 4 od tokena koje je račun zvao.",
                      text(v[v.index('id="veza"'):]))
        # 21.12. (review): two leaderboards are always two wallets (a wallet has one row and one source), and the count
        # of bought tokens is over all of them: never "one wallet" and never "that wallet" then
        self.ids([(TK.tok("WALLET2"), "Full", "full", "fomo")])
        v = self.profile("full")
        v = text(v[v.index('id="veza"'):])
        self.assertIn("Javne ljestvice trgovaca (FOMO, KOLscan) vode više novčanika pod imenom ovog računa. To je moguća "
                      "veza, a ne dokaz da su novčanici njegovi. Novčanici koji se vode pod tim imenom kupili su 4 od "
                      "tokena koje je račun zvao.", v)
        for bad in ("jedan novčanik", "Taj je novčanik"):
            self.assertNotIn(bad, v, bad)
        # one leaderboard that lists two wallets under the handle
        con = sqlite3.connect(self.kdb)
        con.execute("UPDATE kol_ids SET source = 'kolscan' WHERE source = 'fomo'")
        con.commit()
        con.close()
        self._clear()
        v = self.profile("full")
        v = text(v[v.index('id="veza"'):])
        self.assertIn("Javna ljestvica trgovaca (KOLscan) vodi više novčanika pod imenom ovog računa. To je moguća veza, "
                      "a ne dokaz da su novčanici njegovi. Novčanici koji se vode pod tim imenom kupili su 4 od", v)
        # a second wallet from a source we cannot name: the named leaderboard lists one, the purchases are of both
        con = sqlite3.connect(self.kdb)
        con.execute("UPDATE kol_ids SET source = 'rucno' WHERE wallet = ?", (TK.tok("WALLET2"),))
        con.commit()
        con.close()
        self._clear()
        v = self.profile("full")
        v = text(v[v.index('id="veza"'):])
        self.assertIn("(KOLscan) vodi jedan novčanik pod imenom ovog računa.", v)
        self.assertNotIn("Taj je novčanik", v)
        self.assertIn("Novčanici koji se vode pod tim imenom kupili su 4 od", v)
        con = sqlite3.connect(self.kdb)
        con.execute("UPDATE kol_ids SET source = 'fomo' WHERE wallet = ?", (TK.tok("WALLET2"),))
        con.commit()
        con.close()
        self._clear()
        # never: a bot, a source we cannot name, an account without a public profile, a Telegram channel, a wallet page
        self.assertNotIn("Moguća veza", self.profile("botty"))
        self.assertNotIn("Moguća veza", self.profile("plain"))
        con = self.con()
        try:
            k = {"bot": 0}
            self.assertIn('id="veza"', ukol._veza(con, k, "full", {}))
            self.assertEqual(ukol._veza(con, {"bot": 1}, "full", {}), "")
            self.assertEqual(ukol._veza(con, k, "tg:full", {}), "")
            self.assertEqual(ukol._veza(con, k, "w:full", {}), "")
            self.assertEqual(ukol._veza(con, k, "good", {"bought": 3}), "")      # public, but no wallet listed
            with mock.patch.object(public, "known_handles", return_value={"good": "good"}):
                self.assertEqual(ukol._veza(con, k, "full", {}), "")             # not a public profile
            with mock.patch.object(public, "known_handles", side_effect=RuntimeError("x")):
                self.assertEqual(ukol._veza(con, k, "full", {}), "")             # never raises
        finally:
            con.close()
        self.assertEqual(ukol._veza(con, k, "full", {}), "")                     # a closed database: no section
        # no public page says it, in either language
        for path in ("/influencer/full", "/hr/influencer/full", "/influencers", "/hr/influenceri"):
            code, html = self.page(path)
            self.assertEqual(code, 200, path)
            for bad in ("oguća veza", "ossible link", "ljestvica trgovaca", "trader leaderboard", WALLET, "KOLscan"):
                self.assertNotIn(bad, html, (path, bad))

    def test_new_text_is_in_the_english_dictionary(self):
        from ui import kolchart, kolsummary as ks, redak as R
        self.ids([(WALLET, "Full", "full", "kolscan"), (TK.tok("WALLET2"), "Full", "full", "fomo")], bought=4)
        pages = [self.board(), self.profile("full"), self.profile("plain"), self.profile("few")]
        con = sqlite3.connect(self.kdb)
        con.execute("DELETE FROM kol_ids WHERE source = 'fomo'")                  # the one-leaderboard sentence
        con.commit()
        con.close()
        self._clear()
        pages.append(self.profile("full"))
        self.ids([(TK.tok("WALLET3"), "Full", "full", "kolscan")], bought=0)      # one leaderboard, two wallets
        pages.append(self.profile("full"))
        moc_store(self.modb, top=MOC_TOP + MOC_BOTTOM[:1], bottom=MOC_BOTTOM[:1])  # the whole ranking in one list
        pages.append(self.board())
        one, two, whole = pages[-3:]
        del pages[-3:]
        pages[4:4] = [one]
        pages += [two, whole]
        self.assertIn("A public trader leaderboard (<span class=kl-n translate=no>KOLscan</span>) lists several wallets "
                      "under this account's name. That is a possible link, not proof that the wallets are theirs.",
                      TK.english(two)[1])
        self.assertIn("<b>All measured accounts</b>", TK.english(whole)[1])
        # the reworded sentences and labels, whatever the account's numbers are
        base = {"n1": 30, "hits1": 21, "n24": 30, "plus24": 2, "sentence": "x"}
        pages.append("".join(f"<p>{ks.verdict_counts({**base, **x})}</p>" for x in (
            {"key": "samo_brzo"}, {"key": "ne_isplati_se", "hits1": 9}, {"key": "drzi_se", "plus24": 16},
            {"key": "samo_brzo", "n24": 3}, {"key": "ne_isplati_se", "n24": 3})))
        # the whole first-hour verdict is fixed text: its reworded first sentence and the sentence about the day after
        missing, out = TK.english(pages[-1])
        self.assertEqual(missing, [])
        for want in ("In the first hour 21 of 30 calls rise noticeably. If you hold for a day, 28 of 30 end up down.",
                     "Only 9 of 30 calls rise noticeably in the first hour. A day later 2 of 30 are up.",
                     "In the first hour 21 of 30 calls rise noticeably. A day later 16 of 30 are up.",
                     "In the first hour 21 of 30 calls rise noticeably. How they stand a day later is not known yet.",
                     "<p>Only 21 of 30 calls rise noticeably in the first hour.</p>"):
            self.assertIn(want, out, want)
        pages.append(str(R.rows([R.row("X", "y", "Da", s, sub_tone="mut") for s in (
            "osjetan rast u prvoj minuti", "osjetan rast za 6 min", "osjetan rast u 7 min", "veći pad u prvom satu",
            "osjetan rast prije većeg pada")])))
        pages.append("".join(f"<p><span>{w}</span><span> · {n} {ukol._poziva(n)}</span><span class=adm-only> · ocjena 40"
                             "</span></p>" for w in ks.VERDICT_WORD.values() for n in (1, 3, 5, 21)))
        sr = {"h1": [{"token": "T", "sym": "S", "ts": NOW - 5000, "hit": True, "t10": 4, "sl": None, "r60": 0.1},
                     {"token": "T", "sym": "S", "ts": NOW - 4000, "hit": False, "t10": None, "sl": 5, "r60": -0.2}],
              "d24": [], "end": NOW, "since": NOW - 14 * D}
        pages.append(str(kolchart.strips(sr)))
        for i, html in enumerate(pages):
            missing, _out = TK.english(html)
            self.assertEqual(ours(missing), [], i)
        _m, out = TK.english(pages[0])
        for want in ("<summary>Call power on larger tokens</summary>", "<b>Strongest</b>", "<b>Weakest</b>",
                     "This is a measurement, not a recommendation.", "tokens: <span", "Analyses (administrator)",
                     "<summary>For copying (old view)</summary>"):
            self.assertIn(want, out, want)
        self.assertRegex(out, r"from <span class=kl-n translate=no>[^<]+</span> to <span class=kl-n translate=no>")
        _m, out = TK.english(pages[1])
        for want in ("More<small>the first hour after a call, latest calls, who they call with</small>",
                     ">all calls</a>", ">who they call with</a>", ">how we measure</a>", "<span>Who they call with</span>",
                     "shared tokens: <span", "A clean measurement means:", "Possible link to a wallet",
                     "Public trader leaderboards (<span class=kl-n translate=no>FOMO, KOLscan</span>) list several wallets "
                     "under this account's name. That is a possible link, not proof that the wallets are theirs.",
                     "The wallets listed under this name bought <span class=kl-n translate=no>4</span> of the tokens the "
                     "account called.",
                     "a noticeable rise before a larger drop", "green: a noticeable rise or up · red: no",
                     "Calls on very small tokens do not count.", "<span class=adm-only> · score 40</span>"):
            self.assertIn(want, out, want)
        self.assertRegex(out, r"In the first hour \d+ of \d+ calls rise noticeably\.")
        en = TK.english(pages[4])[1]
        self.assertIn("A public trader leaderboard (<span class=kl-n translate=no>KOLscan</span>) lists a wallet", en)
        self.assertIn("That wallet bought <span class=kl-n translate=no>4</span> of the tokens the account called.", en)
        # the dictionary file: one line as it is kept, and every pair that was there is there unchanged
        with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
            raw = f.read()
        d = json.loads(raw)
        self.assertEqual(raw, json.dumps(d, ensure_ascii=False) + "\n")
        for hr, en in (("Moć poziva na većim tokenima", "Call power on larger tokens"),
                       ("<1>Najjači</1>", "<1>Strongest</1>"), ("Moguća veza s novčanikom", "Possible link to a wallet")):
            self.assertEqual(d.get(hr), en)


class Makro(TM.Base):
    """The macro profile in the app (makroinf/web._profile): two screens, the call-power row, no minimum number."""

    def setUp(self):
        super().setUp()
        self.modb = os.path.join(self.tmp.name, "moc.db")
        p = mock.patch.dict(os.environ, {"MOC_DB": self.modb})
        p.start()
        self.addCleanup(p.stop)

    def prof(self, h):
        TM.web._FRAG.clear()
        return TM.web.profile_page(h)[1]

    def test_two_screens_and_the_call_power_row(self):
        web = TM.web
        moc_store(self.modb, top=[{"handle": "macroman", "posts": 18, "tokens": 11, "x24h": 0.021, "lo": -0.012,
                                   "hi": 0.034}], bottom=[], ts=TM.NOW)
        html = self.prof("MacroMan")
        cut = html.index("<details class=kl-vise id=ostalo><summary><span>Više<small>po horizontu, sve izjave</small>"
                         "</span></summary>")
        first, more = html[:cut], html[cut:]
        for want in ("Prediktivna kvaliteta", "Stav sada", "Tri ocjene"):
            self.assertIn(want, first, want)
        for late in ("Po horizontu", "Izjave · ", "Moć poziva"):
            self.assertNotIn(late, first, late)
        self.assertLess(more.index("Moć poziva na većim tokenima"), more.index("Po horizontu"))
        self.assertLess(more.index("Po horizontu"), more.index("Izjave · "))
        # 21.12. (review): the title in full is a heading (it does not fit the name of a row on a phone); the row
        # under it has a short name and may wrap
        self.assertRegex(more, r'<h2 class="ms-h2[^"]*"><span>Moć poziva na većim tokenima</span></h2>'
                               r'<ul class="ms-list kl-moc"><li>')
        missing, en = TK.english(html)
        self.assertEqual(ours(missing), [])
        self.assertIn("<span>Call power on larger tokens</span></h2>", en)
        self.assertIn('<div class="ms-t">A day after the post</div>', en)
        row = re.search(r"<li>((?:(?!</li>).)*Dan nakon objave.*?)</li>", more, flags=re.S).group(1)
        self.assertNotIn("href", row)
        self.assertEqual(text(row), "Dan nakon objave tokena: 11 · objava: 18 +2,1 % od −1,2 % do +3,4 %")
        self.assertNotIn("@", row)
        self.assertIn(".kl-moc .ms-row .ms-t,.kl-moc .ms-row .ms-s{white-space:normal}", html)
        end = more.index("</details>" + ukol.VISE_JS)                    # the fold opens for a link to its inside
        self.assertGreater(more.index("Ocjene se osvježavaju"), end)     # the foot stays below the fold
        # without a stored row of this account the profile is the same, without the row
        moc_store(self.modb, top=[{"handle": "netko", "posts": 5, "tokens": 2, "x24h": 0.01}], bottom=[], ts=TM.NOW)
        html = self.prof("MacroMan")
        self.assertNotIn("Moć poziva", html)
        self.assertIn("<details class=kl-vise id=ostalo>", html)
        with mock.patch.object(KP, "power", side_effect=RuntimeError("x")):    # the profile stands without it
            self.assertIn("Po horizontu", self.prof("MacroMan"))
        # the public macro profile is not this page: no fold and no call-power row there
        self.live()
        web.sync()
        moc_store(self.modb, top=[{"handle": "macroman", "posts": 18, "tokens": 11, "x24h": 0.021}], bottom=[], ts=TM.NOW)
        for path in ("/macro-influencer/MacroMan", "/hr/makro-influencer/MacroMan"):
            code, pub = self.get(path)
            self.assertEqual(code, 200, path)
            for bad in ("kl-vise", "Moć poziva", "Call power on larger"):
                self.assertNotIn(bad, pub, (path, bad))

    def test_app_texts_do_not_print_the_minimum_number(self):
        web = TM.web
        n = web.MIN_EP
        tab = web.tab_html()
        few = self.prof("SmallFry")
        self.assertIn("<span class='mi-b few'>nedovoljno dokaza</span>", tab)
        self.assertIn("su tri odvojene ocjene; račun s premalo izmjerenih epizoda nema ranga.", tab)
        self.assertIn("Premalo izmjerenih epizoda: bez ranga i bez presude, samo ono što su rekli.", tab)
        # 21.12. (review): the count after a colon, so the sentence is right for 1, 3 or 7 episodes
        self.assertIn("Izmjerenih epizoda: 3. Premalo za presudu. Dotad nema ranga; brojke ispod su samo informativne.",
                      few)
        self.assertNotIn("Izmjereno 3 epizoda", few)
        for bad in (f"treba {n}", f"ispod {n} ", f"Manje od {n} ", f"nema {n} izmjerenih", f"od {n} epizoda", "potrebnih"):
            self.assertNotIn(bad, tab, bad)
            self.assertNotIn(bad, few, bad)
        v = web.view()
        with mock.patch.object(web, "view", return_value={**v, "ranked": [], "few": v["ranked"] + v["few"]}):
            none = web._tab_html()                                        # nobody ranked yet
        self.assertIn("Još nijedan račun nema dovoljno izmjerenih epizoda; poredak se pojavi čim ih skupe.", none)
        # 21.12. (review): the consensus hero does not print the minimum number of outcomes either
        with mock.patch.object(web, "view", return_value={**v, "index": None}):
            hero = web._tab_html()
        self.assertIn("Indeks se računa kad najtočniji računi s dovoljno izmjerenih ishoda imaju stav o BTC-u; dotad "
                      "svaki račun stoji sam za sebe.", hero)
        self.assertNotIn("5+", hero)
        missing, out = TK.english(hero)
        self.assertEqual(ours(missing), [])
        self.assertIn("The index is computed when the most accurate accounts with enough measured outcomes have a view "
                      "on BTC; until then each account stands on its own.", out)
        self.assertNotIn(f"nema {n} izmjerenih", none)
        # English: the reworded texts and the new fold title are fixed pairs
        for i, html in enumerate((tab, few, none, self.prof("MacroMan"))):
            missing, _out = TK.english(html)
            self.assertEqual(ours(missing), [], i)
        _m, out = TK.english(tab)
        self.assertIn("not enough evidence", out)
        # (the method box is looked up sentence by sentence; its other sentences are not this package's)
        for tail in ("", " <a href='/x'>Cijela metodologija →</a>"):
            _m, how = TK.english(f"<p>račun s premalo izmjerenih epizoda nema ranga.{tail}</p>")
            self.assertIn("an account with too few measured episodes has no rank.", how)
        self.assertIn("Too few measured episodes: no rank and no verdict, only what they said.", out)
        self.assertIn("No account has enough measured episodes yet; the ranking appears as soon as they collect them.",
                      TK.english(none)[1])
        _m, out = TK.english(few)
        self.assertIn("Measured episodes: 3. Too few for a verdict. No rank until then; the numbers below are for "
                      "information only.", out)
        self.assertIn("More<small>by horizon, every statement</small>", out)


class Http(unittest.TestCase):
    """The old addresses over HTTP, per role: the redirect comes after the login and before the role check."""

    def test_redirects_per_role(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        kdb, mdb, modb = TK.make(tmp.name)
        env = {"DATA_DIR": tmp.name, "UI_USERS": "Ivan,Mara,Jure", "UI_PASS_IVAN": "ivanpw", "UI_PASS_MARA": "marapw",
               "UI_PASS_JURE": "jurepw", "UI_PASSWORD": "", "TRADE_OWNER": "Jure", "KOL_DB": kdb, "MINUTE_DB": mdb,
               "MOC_DB": modb, "MAKROINF_DB": os.path.join(tmp.name, "makroinf.db")}
        clear = ("SITE_URL", "APP_URL", "UI_ADMINS", "UI_TEST_PASSWORD")
        old = {k: os.environ.get(k) for k in list(env) + list(clear)}
        os.environ.update(env)
        for k in clear:
            os.environ.pop(k, None)
        from kol import store as kstore
        from league import profiles, roles, store as lstore

        def restore():
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            profiles.reset_cache()
            roles.reset_cache()
            import run_ui as ru
            importlib.reload(ru)   # the module reads the env at import: back to the suite's own
        self.addCleanup(restore)
        from ui import pagecache
        for p in (mock.patch.object(lstore, "DB", os.path.join(tmp.name, "league.db")), mock.patch.object(kstore, "DB", kdb),
                  mock.patch.object(pagecache, "SNAP_DIR", "")):   # no page of this test is kept on disk
            p.start()
            self.addCleanup(p.stop)
        pagecache.clear()
        self.addCleanup(pagecache.clear)
        profiles.reset_cache()
        roles.reset_cache()
        import run_ui
        importlib.reload(run_ui)
        # the admin's two heavy pages are built by a child process in production: here a stand-in, the route is the test
        p = mock.patch.object(run_ui, "build_in_child", lambda path: (200, b"<html><body>arhiva</body></html>"))
        p.start()
        self.addCleanup(p.stop)
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        op = urllib.request.build_opener(NoRedirect)

        def call(path, data=None, cookie=""):
            req = urllib.request.Request(base + path, headers={"Cookie": cookie} if cookie else {},
                                         data=urllib.parse.urlencode(data).encode() if data else None)
            try:
                r = op.open(req)
            except urllib.error.HTTPError as e:
                r = e
            return r.code, r.headers, r.read().decode("utf-8", "replace")

        def login(name, pw):
            code, hdr, _ = call("/prijava", {"name": name, "pw": pw, "next": "/kol"})
            self.assertEqual(code, 303, name)
            return hdr["Set-Cookie"].split(";")[0]
        roles.set_role("Mara", "prijatelj", "Jure")
        ivan, mara, jure = login("Ivan", "ivanpw"), login("Mara", "marapw"), login("Jure", "jurepw")
        self.assertEqual([roles.role(x) for x in ("Ivan", "Mara", "Jure")], ["osnovni", "prijatelj", "admin"])
        for path in ("/kol-makro", "/kol/analize", "/ekipe", "/kol/full/vise"):   # a guest gets the login, not a hint
            self.assertEqual(call(path)[0], 401, path)
        for who in (ivan, mara):                                                   # the basic and the friend role
            for path, to in (("/kol-makro", "/kol#makro"), ("/kol-makro?str=1", "/kol#makro"),
                             ("/kol/analize", "/kol#ljestvica"), ("/kol/analize?x=1", "/kol#ljestvica"),
                             ("/ekipe", "/kol#ljestvica"), ("/kol/full/vise", "/kol/full#ostalo"),
                             ("/kol/a%20b/vise", "/kol/a%20b#ostalo")):
                code, hdr, body = call(path, cookie=who)
                self.assertEqual((code, hdr["Location"], body), (303, to, ""), path)
            # 26.12.: a Telegram channel has no page in the app; its address leads to the public list
            self.assertEqual(call("/kol/tg:kanal/vise", cookie=who)[1]["Location"], "/hr/telegram-kanali")
            self.assertEqual(call("/kol-makro?str=2", cookie=who)[0], 200)         # the list's next page stays a page
            self.assertEqual(call("/kol/full/pozivi", cookie=who)[0], 200)
            code, _h, body = call("/kol/full", cookie=who)
            self.assertEqual(code, 200)
            self.assertNotIn("/vise", body)                                        # nothing on the profile leads there
            self.assertIn('<a href="#kako">', body)
        # the admin: the Makro address is the view for him too, the three archive pages stay pages
        code, hdr, _ = call("/kol-makro", cookie=jure)
        self.assertEqual((code, hdr["Location"]), (303, "/kol#makro"))
        code, hdr, body = call("/kol/full/vise", cookie=jure)
        self.assertEqual((code, hdr.get("Location")), (200, None))
        self.assertIn("Kako je dobio ocjenu", body)
        self.assertIn("/kol/full/vise#ocjena", call("/kol/full", cookie=jure)[2])
        for path in ("/kol/analize", "/ekipe"):
            code, hdr, _ = call(path, cookie=jure)
            self.assertNotEqual(code, 303, path)
            self.assertIsNone(hdr.get("Location"), path)
        # 21.12.: the fragment the Makro view fetches is cut for everyone but an admin (the mood rule is adm-only)
        from makroinf import web as miweb
        with mock.patch.object(miweb, "tab_html", lambda *a, **k: "<p>stav</p><p class='mi-rule adm-only'>PRAVILO</p>"):
            for who in (ivan, mara):
                self.assertEqual(call("/kol-makro/lista", cookie=who)[::2], (200, "<p>stav</p>"))
            self.assertIn("PRAVILO", call("/kol-makro/lista", cookie=jure)[2])


class Untouched(unittest.TestCase):
    def test_what_other_owners_print_is_not_edited_here(self):
        """The public pages print KP.TXT, KP.CSS and KP.JS: this package's texts live in ui/kol.py, and its only
        shared strings in ui/kolprati.py are none. veliki/moc.py is read, never written, by the pages."""
        with open(os.path.join(ROOT, "ui", "kolprati.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("moc.rank", src)
        self.assertIsNone(re.search(r"\burllib\b", src))
        for key in ("tog_h", "method_h", "more_links", "method"):
            self.assertIn(key, KP.TXT["hr"])
            self.assertIn(key, KP.TXT["en"])
        self.assertEqual(len(KP.TXT["hr"]["method"]), 5)
        self.assertNotIn("veza", " ".join(str(v) for v in KP.TXT["hr"].values()).lower())
        # the redirect helper is string work: it runs on every GET and opens no database
        with mock.patch.object(ukol.store, "ro", side_effect=AssertionError("no database here")), \
                mock.patch.object(ukol.store, "connect", side_effect=AssertionError("no database here")):
            self.assertEqual(ukol.spojeno("/ekipe", {}), "/kol#ljestvica")
            self.assertIsNone(ukol.spojeno("/tokens", {}))


if __name__ == "__main__":
    unittest.main()
