"""Paket USKLADI-ODGOVORI (revizija 8.12.2026., vlasnik: "Odobravam sve prijedloge"; "ishod svakog poziva nakon troška
... tko kupuje prije pumpe ... da sve bude jasno, da se lako nađe").

The app answers with the home page's own numbers, in the home page's words. Checked here, offline:
  * /kol opens on Ljestvica (Makro is the second tab, its pane in the page but hidden, old #makro links still open it);
    the subtitle is the home page's headline; the first sentence is ui/naslovnica.kol_number() (same share, n, cost,
    30 days, day) with two or three reasons; nothing of it without the number; the macro sentence moved into its pane;
  * every per-call number on /kol says "prije troška" (leaderboard hint and tooltip, Upravo zvali column, profile
    24 h row); the profile no longer says "jednom u 5 dana"; the section leads carry no thresholds;
  * kolsummary.verdict_stats (read by the trading code) is untouched by the page;
  * /wallets: the home page's headline, one sentence with ui/naslovnica.kop_number() worded to its verdict, three
    reasons, nothing without verdicts, kopirljivost.db read at most once per 10 minutes;
  * /prijava: no "Igrači", the early-access form of the pricing page and the public data, the home page's title in
    the share card with this page's own description, still noindex;
  * every new string has its English entry in ui/i18n_en.json (one line).
No network: kol.db, minute.db and kopirljivost.db are temporary files; any URL fetch fails the test.

    python3 -m unittest tests.test_uskladi_odgovori_offline
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import minute, store  # noqa: E402
from ui import i18n, kolsummary as ks, loginpage, naslovnica as N, pages, redak as R  # noqa: E402
from ui import kol as ukol  # noqa: E402

D = 86400
NOW = int(time.time())


def text(html):
    """Visible text: tags out, whitespace (NBSP too) to one space."""
    return re.sub(r"\s+", " ", re.sub(r"(?s)<style>.*?</style>|<script.*?</script>|<[^>]+>", "", html)).replace(
        " ", " ")


def walk(html):
    """English walk of a piece of HTML: the segments the static dictionary (ui/i18n_en.json) does not have."""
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


# the words of this package: an English walk must find every segment that holds one of them in ui/i18n_en.json
OURS = ("troška", "Presudu na ljestvici", "Ljestvica ispod", "Ishod svakog", "tko je zvao", "kopirlj", "Tko kupuje",
        "premalo kopija", "dovoljno kopija", "brzoj listi", "dalje od nule", "nesigurna")


class NoNet(unittest.TestCase):
    def setUp(self):
        net = mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in this test"))
        net.start()
        self.addCleanup(net.stop)


class KolFixture(NoNet):
    """kol.db (the full schema of kol/store) + minute.db: 120 clean calls of @ana and @ben 2-22 days ago, every 4th
    +20 % a day later (after the 3 % round trip: 30 of 120 up), the rest -10 %; @cid one call; all measured in the
    first hour. The home page's number on it: 25 %, n = 120."""

    N_CALLS = 120

    def setUp(self):
        super().setUp()
        ks._VCACHE.clear()
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.kdb = os.path.join(self.d, "kol.db")
        self.mdb = os.path.join(self.d, "minute.db")
        self.now = NOW
        con = store.connect(self.kdb)
        mcon = minute.connect(self.mdb)
        for i in range(self.N_CALLS):
            ts = self.now - 2 * D - i * 600
            h = "ana" if i % 2 else "ben"
            con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind, r24h, mcap0, first_by_kol, url, text, "
                        "max24, pre2h, source) VALUES (?,?,?,?,?,?,?,1,?,?,?,?,?)",
                        (f"c{i}", f"T{i}", h, ts, "call", 0.2 if i % 4 == 0 else -0.1, 1e6, "https://x.com/a/1", "gem",
                         0.3, 0, "x"))
            mcon.execute("INSERT INTO call_path (tweet_id, token, handle, ts, entry, t10, sl_min, r60) "
                         "VALUES (?,?,?,?,?,?,?,?)", (f"c{i}", f"T{i}", h, ts, 1.0, 3, None, 0.1))
        for h in ("ana", "ben", "cid"):
            con.execute("INSERT INTO kols (handle, name, followers, score, stats) VALUES (?,?,?,?,?)",
                        (h, h.title(), 900, 50, "{}"))
        con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind, r24h, mcap0, first_by_kol, url, text) "
                    "VALUES ('z','Z','cid',?,'call',0.1,1e6,1,'u','x')", (self.now - 3 * D,))
        con.commit()
        con.close()
        mcon.commit()
        mcon.close()
        old = store.DB
        store.DB = self.kdb
        self.addCleanup(setattr, store, "DB", old)
        env = mock.patch.dict(os.environ, {"MINUTE_DB": self.mdb, "KOL_DB": self.kdb})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(ks._VCACHE.clear)

    def page(self, sentence="Makro rečenica."):
        with mock.patch("ui.kol.ap_follows", return_value={}), \
                mock.patch.object(ukol, "rang_pane", lambda now=None: ""), \
                mock.patch("makroinf.web.tab_html", return_value="<p>makro lista</p>"), \
                mock.patch.object(ukol, "makro_sentence", lambda v=None, now=None: sentence):
            return ukol.page({})


# ---------- /kol ----------------------------------------------------------------------------------------------------

class KolPage(KolFixture):
    def test_opens_on_ljestvica_and_old_makro_links_still_work(self):
        # 14.12. (val 2, spoji-influenceri): two views; "Upravo zvali" is a fold under the ranking and "Za kopiranje"
        # the admin's archive (tests/test_spoji_influenceri_offline.py)
        # 25.12.: the views are the row of the page (ui/html.RED), with the fold as "Zadnji pozivi"
        from ui import html as H
        self.assertEqual([h for h, _n in H.RED["/kol"]], ["/kol#ljestvica", "/kol#pozivi", "/kol#makro"])   # 26.12.: no Telegram
        title, body = self.page()
        self.assertEqual(title, "Influenceri")
        self.assertIn('<a href="/kol#ljestvica" class="on" aria-current="page">Ljestvica</a>', H.red("/kol"))
        self.assertNotIn('class="ms-seg"', body)
        self.assertIn("<div class=kl-pane data-pane=ljestvica id=kl-ljestvica>", body)       # the server shows it
        self.assertNotIn("data-pane=ljestvica id=kl-ljestvica hidden", body)
        self.assertIn("<div class=kl-pane data-pane=makro id=kl-makro hidden>", body)
        panes = re.findall(r"data-pane=(\w+) id=[\w-]+", body)
        self.assertEqual(panes, ["ljestvica", "makro"])
        self.assertIn("<details class=kl-fold id=pozivi><summary>Zadnji pozivi</summary>",
                      body[body.index("data-pane=ljestvica"):body.index("data-pane=makro")])
        self.assertIn("hs==='makro'", body)                         # /kol#makro opens the Makro pane
        self.assertIn("'.kl-pane[data-pane=\"'+p+'\"] [data-src]'", body)   # the fallback list loads in its pane
        # the macro sentence (the page's answer until 8.12.) lives in its own pane now
        mak = body[body.index("data-pane=makro"):]
        self.assertTrue(mak.split(">", 1)[1].startswith('<p class="kl-mak">Makro rečenica.</p>'), mak[:200])
        self.assertGreater(body.index("Makro rečenica."), body.index("data-pane=ljestvica"))

    def test_answer_is_the_home_page_number(self):
        k = N.kol_number(self.now, self.kdb)
        self.assertEqual((k["n"], k["share"]), (120, 0.25))
        _t, body = self.page()
        # subtitle: the home page's headline
        self.assertEqual(ukol.HEADLINE, N.T["hr"]["prods"][0][1])
        self.assertIn(str(R.top("Influenceri", ukol.HEADLINE)), body)
        head = body[:body.index("data-pane=ljestvica")]
        self.assertEqual(head.count('class="kl-ans"'), 1)
        ans = body[body.index('<p class="kl-ans"'):]
        ans = ans[:ans.index("</p>") + 4]
        d, m = int(k["day"][8:]), int(k["day"][5:7])
        self.assertEqual(text(ans), f"25 % poziva influencera bilo je u plusu dan nakon objave, nakon troška od 3 % "
                                    f"(120 poziva, zadnjih 30 dana, do {d}.{m}.).")
        why = re.search(r"<ul class=kl-why>(.*?)</ul>", head).group(1)
        lis = re.findall(r"<li>(.*?)</li>", why)
        self.assertTrue(2 <= len(lis) <= 3, lis)
        self.assertIn("„Nakon troška” znači", why)
        self.assertIn("prije troška", why)                          # the leaderboard's own numbers say what they are
        self.assertLess(head.index("kl-ans"), head.index("kl-why"))
        for s in ("u toj manjini", "Od 60 naviše", "naviše je dobar", "0,3", "Wilson", "težin", "prag"):
            self.assertNotIn(s, text(head), s)

    def test_answer_from_a_patched_number(self):
        for k, want in (({"share": 0.21, "n": 6183, "day": "2026-12-07"},
                         "21 % poziva influencera bilo je u plusu dan nakon objave, nakon troška od 3 % (6 183 poziva, "
                         "zadnjih 30 dana, do 7.12.)."),
                        ({"share": 0.3, "n": 101, "day": "2026-12-07"},
                         "30 % poziva influencera bilo je u plusu dan nakon objave, nakon troška od 3 % (101 poziv, "
                         "zadnjih 30 dana, do 7.12.).")):
            with mock.patch.object(N, "kol_number", lambda now=None, path=None, k=k: k):
                _t, body = self.page()
            head = body[:body.index("data-pane=ljestvica")]
            ans = head[head.index('<p class="kl-ans"'):]
            self.assertEqual(text(ans[:ans.index("</p>") + 4]), want)
            self.assertEqual(len(re.findall(r"<li>", re.search(r"<ul class=kl-why>(.*?)</ul>", head).group(1))), 3)

    def test_no_answer_without_the_number(self):
        with mock.patch.object(N, "KOL_MIN_N", self.N_CALLS + 1):      # too few calls: the home page shows none either
            self.assertIsNone(N.kol_number(self.now, self.kdb))
            _t, body = self.page()
        self.assertNotIn('class="kl-ans"', body)
        self.assertNotIn("class=kl-why", body)
        self.assertIn("<div class=kl-pane data-pane=ljestvica id=kl-ljestvica>", body)
        with mock.patch.object(N, "kol_number", side_effect=RuntimeError("x")):   # a broken read: the page stands
            _t, body = self.page()
        self.assertNotIn('class="kl-ans"', body)
        self.assertIn("Ljestvica", body)
        store.DB = os.path.join(self.d, "nema.db")                     # no kol.db at all: Ljestvica pane, Makro hidden
        _t, body = self.page()
        self.assertIn("KOL ljestvica još nema podataka.", body)
        self.assertIn("<div class=kl-pane data-pane=ljestvica id=kl-ljestvica>", body)
        self.assertIn("data-pane=makro id=kl-makro hidden", body)
        self.assertIn("hs==='makro'", body)

    def test_every_per_call_number_says_before_cost(self):
        """8.12. evening (revizija, prijedlog 9): the leaderboard's rows are the account's measured result and share
        in plus AFTER cost (the home page's computation per account), and the hint under the list says so. Until then
        the rows were per-call 1 h and 24 h shares before cost, which this test pinned (the hint's "24 h: ... prije
        troška" and the row tooltip with the hit rule); those are gone with the old order. What is the number of one
        call ("Upravo zvali", the profile's 24 h row, the chart of first calls) still says "prije troška"."""
        with mock.patch("ui.midcaplist.split_calls", lambda rows, key: (rows, [])):   # every token still listed
            _t, body = self.page()
        self.assertIn("Rezultat: prosjek po pozivu dan nakon objave, nakon troška kupnje i prodaje", text(body))
        self.assertIn("U plusu: koliko je takvih poziva bilo u plusu dan kasnije, nakon troška", text(body))
        board = body[body.index("data-pane=ljestvica"):body.index("data-pane=makro")]
        for old in ('title="1 h:', "prije stopa", "data-h1"):
            self.assertNotIn(old, board, old)
        rec = body[body.index("<details class=kl-fold id=pozivi>"):]   # 14.12.: a fold under the ranking
        self.assertIn("kretanje od poziva, prije troška", rec)
        with mock.patch("ui.kol.ap_follows", return_value={}):
            _t, prof = ukol.kol_page("ana", {})
            with mock.patch.object(ukol, "_social_live", return_value=False), \
                    mock.patch.object(ukol, "live_handles", return_value={"ana"}):    # on the fast list, not live
                _t, slow = ukol.kol_page("ana", {})
        self.assertIn("u plusu dan kasnije, prije troška", prof)
        self.assertIn("visina je rezultat dan kasnije, prije troška", prof)   # the chart of first calls: one call each
        self.assertNotIn("5 dana", text(prof))
        self.assertIn("na brzoj listi; uživo samo dok traje osvježavanje", slow)
        self.assertNotIn("5 dana", text(slow))                          # the 5-day rule ended on 27.11.

    def test_section_leads_carry_no_thresholds(self):
        for sid, lead in ukol.LEADS.items():
            out = lead.format(good=60)
            for s in ("naviše je dobar", "0,3", "+0,3", "60"):
                self.assertNotIn(s, out, (sid, s))
        self.assertIn("S malo poziva ocjena je još nesigurna.", ukol.LEADS["ljestvica"])
        html = ukol._leads("<h2 id=ljestvica>Ljestvica</h2>", {"good_score": 60})
        self.assertNotIn("60", html.split("</h2>", 1)[1])

    def test_verdict_stats_untouched(self):
        before = ks.verdict_stats(14, self.now, self.kdb, self.mdb)
        self.page()
        ks._VCACHE.clear()
        self.assertEqual(ks.verdict_stats(14, self.now, self.kdb, self.mdb), before)


# ---------- /wallets ------------------------------------------------------------------------------------------------

class WalletsPage(NoNet):
    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.kp = os.path.join(self.d, "kopirljivost.db")
        env = mock.patch.dict(os.environ, {"KOPIRLJIVOST_DB": self.kp})
        env.start()
        self.addCleanup(env.stop)
        pages._KOP.update(ts=0, v=None)
        self.addCleanup(pages._KOP.update, ts=0, v=None)

    def fill(self, good=3, nije=9):
        from wallets import kopirljivost as K
        c = K.connect(self.kp)
        for i in range(good + nije):
            c.execute("INSERT INTO kopirljivost (kind, source, delay, n, verdict, updated) VALUES (?,?,?,?,?,?)",
                      ("novcanik", f"w{i}", 30, 25, "kopirljivo" if i < good else "nije", NOW - 7200))
        c.execute("INSERT INTO kopirljivost (kind, source, delay, n, verdict, updated) VALUES "
                  "('novcanik','x',30,2,'malo',?)", (NOW,))
        c.commit()
        c.close()

    def render(self, qs):
        ws = []                                                         # the opening does not depend on the list
        with mock.patch("ui.data.wallets", return_value=ws), \
                mock.patch.object(pages, "rangtable_rows", return_value=[]), \
                mock.patch("ui.preporuka.copies_from_strat", return_value={}), \
                mock.patch("ui.jobs.status", return_value=(None, None, "")), \
                mock.patch.object(pages, "_last_buy", return_value=None), \
                mock.patch.object(pages, "_syms_for", return_value={}), \
                mock.patch.object(pages, "_activity_rows", return_value=""), \
                mock.patch.object(pages, "autopilot_marks", return_value={"proven": {}, "followed": set(), "recs": {},
                                                                          "as_of": NOW - 3600}):
            return pages.wallets(qs)

    def test_headline_sentence_and_reasons(self):
        self.fill()
        k = N.kop_number(self.kp)
        self.assertEqual((k["good"], k["rated"], k["n"]), (3, 12, 300))
        self.assertEqual(pages.WALLETS_HEADLINE, N.T["hr"]["prods"][1][1])
        _t, html = self.render({})
        self.assertIn(str(R.top("Novčanici", "Tko kupuje prije pumpe")), html)
        ans = html[html.index("<p class=nv-ans"):]
        ans = ans[:ans.index("</p>") + 4]
        d, m = int(k["day"][8:]), int(k["day"][5:7])
        self.assertEqual(text(ans), "Od 12 novčanika s dovoljno kopija, 3 su pouzdano kopirljiva uz kašnjenje od 30 s, "
                                    f"nakon stvarnog troška (kopiranja s cijenom: 300, do {d}.{m}.).")
        lis = re.findall(r"<li>(.*?)</li>", re.search(r"<ul class=nv-why>(.*?)</ul>", html).group(1))
        self.assertTrue(2 <= len(lis) <= 3, lis)
        self.assertLess(html.index("nv-ans"), html.index("data-wf"))         # first, then the search field and the tables
        for s in ("bi bilo u plusu", "interval", "ci_lo", "medijan", "MIN_N", "prag"):
            self.assertNotIn(s, text(ans) + " ".join(lis), s)
        for v in ("svi", "aktivnost"):     # every tab opens the same way; ?v=tablica (all columns) stays as it was
            _t, other = self.render({"v": v})
            self.assertIn("Tko kupuje prije pumpe", other, v)
            self.assertIn("nv-odgovor", other, v)

    def test_nothing_without_verdicts_and_read_once_per_ten_minutes(self):
        from wallets import kopirljivost as K
        K.connect(self.kp).close()                                      # an empty database
        _t, html = self.render({})
        self.assertIn("Tko kupuje prije pumpe", html)
        self.assertNotIn("class=nv-ans", html)
        self.assertNotIn("class=nv-why", html)
        self.fill()                                                      # verdicts arrive: the page waits for its TTL
        with mock.patch.object(N, "kop_number", wraps=N.kop_number) as kn:
            self.assertNotIn("class=nv-ans", self.render({})[1])
            self.assertEqual(kn.call_count, 0)
            pages._KOP.update(ts=time.time() - pages.KOP_TTL - 1)
            self.assertIn("class=nv-ans", self.render({})[1])
            self.assertIn("class=nv-ans", self.render({"v": "svi"})[1])
            self.assertEqual(kn.call_count, 1)
        self.assertEqual(pages.KOP_TTL, 600)

    def test_word_forms(self):
        def one(good, rated=40):
            with mock.patch.object(pages, "_kop_number", return_value={"good": good, "rated": rated, "n": 900,
                                                                       "day": "2026-12-07"}):
                return text(str(pages._kop_answer(NOW)))
        self.assertIn("Od 40 novčanika s dovoljno kopija, nijedan nije pouzdano kopirljiv uz", one(0))
        # review 8.12.: one wallet is the word "jedan" (English "one is"); 21 keeps the number (English "21 are")
        self.assertIn(", jedan je pouzdano kopirljiv uz", one(1))
        self.assertIn(", 21 je pouzdano kopirljiv uz", one(21))
        self.assertIn(", 2 su pouzdano kopirljiva uz", one(2))
        self.assertIn(", 24 su pouzdano kopirljiva uz", one(24))
        self.assertIn(", 5 je pouzdano kopirljivo uz", one(5))
        self.assertIn(", 12 je pouzdano kopirljivo uz", one(12))
        self.assertIn(", 11 je pouzdano kopirljivo uz", one(11))
        self.assertIn("do 7.12.", one(3))
        with mock.patch.object(pages, "_kop_number", return_value=None):
            self.assertEqual(str(pages._kop_answer(NOW)), "")


# ---------- /prijava ------------------------------------------------------------------------------------------------

class Login(NoNet):
    def test_croatian(self):
        h = loginpage.html("/", "", "", (), "https://memesonar.app", "hr")
        for s in ("Igrači", "Samo na pozivnicu", "#pristup", "Zatraži pristup"):
            self.assertNotIn(s, h, s)
        self.assertIn("<b>Imaš svoj račun:</b>", h)
        self.assertIn("Aplikacija je za sada otvorena samo pozvanima. Javni podaci su besplatni", h)
        self.assertIn('href="https://memesonar.app/hr/cijene#cekanje-forma">Rani pristup →</a>', h)
        self.assertIn('href="https://memesonar.app/hr">Javni podaci →</a>', h)
        self.assertIn(f'<meta property="og:title" content="{N.T["hr"]["title"]}">', h)
        self.assertIn(f'<meta property="og:description" content="{loginpage.T["hr"]["og"]}">', h)
        self.assertNotIn(N.T["hr"]["desc"], h)
        self.assertIn("<meta name=robots content=noindex>", h)

    def test_english(self):
        h = loginpage.html("/", "", "", (), "https://memesonar.app", "en")
        self.assertNotIn("Players", h)
        self.assertIn("<b>You have your own account:</b>", h)
        self.assertIn('href="https://memesonar.app/pricing#cekanje-forma">Early access →</a>', h)
        self.assertIn('href="https://memesonar.app/">Public data →</a>', h)
        self.assertIn(f'<meta property="og:title" content="{N.T["en"]["title"]}">', h)
        self.assertIn(f'<meta property="og:description" content="{loginpage.T["en"]["og"]}">', h)
        self.assertIn("<meta name=robots content=noindex>", h)
        for lang in ("hr", "en"):
            self.assertEqual(set(loginpage.T["hr"]), set(loginpage.T[lang]))


# ---------- English -------------------------------------------------------------------------------------------------

class English(KolFixture):
    def test_dictionary_is_one_line(self):
        with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
            raw = f.read()
        d = json.loads(raw)
        self.assertEqual(raw, json.dumps(d, ensure_ascii=False) + "\n")

    def test_kol_in_english(self):
        _t, body = self.page()
        missing, out = walk(body)
        ours = [k for k in missing if any(w in k for w in OURS)]
        self.assertEqual(ours, [])
        self.assertIn("of influencer calls were up a day after the post, after a", out)
        self.assertIn("The outcome of every call, after cost", out)
        self.assertIn("“After cost” means", out)
        self.assertIn(">25%<", out)                                     # ui/i18n.figures: "25 %" -> "25%"
        from ui import html as H
        self.assertIn(">Leaderboard<", walk(H.red("/kol"))[1])
        with mock.patch("ui.kol.ap_follows", return_value={}):
            _t, prof = ukol.kol_page("ana", {})
        missing, out = walk(prof)
        self.assertEqual([k for k in missing if any(w in k for w in OURS)], [])
        self.assertIn("up a day later, before cost", out)
        for sid in ("ljestvica", "tablica", "korelacije", "pozivi"):
            missing, _ = walk(f"<p>{ukol.LEADS[sid].format(good=60)}</p>")
            self.assertEqual(missing, [], sid)

    def test_wallets_in_english(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for good in (0, 1, 2, 5):
            with mock.patch.object(pages, "_kop_number", return_value={"good": good, "rated": 12, "n": 300,
                                                                       "day": "2026-12-07"}):
                html = str(pages._kop_answer(NOW))
            missing, out = walk("<div>" + R.top("Novčanici", pages.WALLETS_HEADLINE) + html + "</div>")
            self.assertEqual([k for k in missing if any(w in k for w in OURS)], [], good)
            self.assertIn("Who buys before the pump", out)
            self.assertIn("Of <span", out)
            self.assertIn("reliably copyable", out)


class ReviewFixes(NoNet):
    """Review of 8.12.: the English verb agrees for 1 and for 21, 31, ...; no "others" reason when every rated wallet
    is copyable; the analyses' call list says its moves are before cost."""

    def answer(self, good, rated=46):
        with mock.patch.object(pages, "_kop_number", return_value={"good": good, "rated": rated, "n": 1312,
                                                                   "day": "2026-12-07"}):
            return str(pages._kop_answer(NOW))

    def test_english_verb_agrees_with_the_count(self):
        for good, want in ((1, "Of 46 wallets with enough copies, one is reliably copyable with a 30 s delay"),
                           (21, "Of 46 wallets with enough copies, 21 are reliably copyable with a 30 s delay"),
                           (31, "Of 46 wallets with enough copies, 31 are reliably copyable with a 30 s delay"),
                           (2, "Of 46 wallets with enough copies, 2 are reliably copyable with a 30 s delay"),
                           (0, "Of 46 wallets with enough copies, none is reliably copyable with a 30 s delay")):
            missing, out = walk("<div>" + self.answer(good) + "</div>")
            self.assertEqual(missing, [], good)
            self.assertIn(want, text(out), good)
        self.assertIn(", jedan je pouzdano kopirljiv uz", text(self.answer(1)))
        self.assertIn(", 21 je pouzdano kopirljiv uz", text(self.answer(21)))

    def test_no_others_reason_when_all_are_copyable(self):
        lis = re.findall(r"<li>(.*?)</li>", self.answer(12, 12))
        self.assertEqual(len(lis), 2, lis)
        self.assertFalse(any("Ostali" in x for x in lis), lis)
        self.assertEqual(len(re.findall(r"<li>", self.answer(3, 12))), 3)

    def test_call_list_lead_says_before_cost(self):
        self.assertIn("prije troška", ukol.LEADS["pozivi"])
        missing, out = walk(f"<p>{ukol.LEADS['pozivi']}</p>")
        self.assertEqual(missing, [])
        self.assertIn("before cost", out)


if __name__ == "__main__":
    unittest.main()
