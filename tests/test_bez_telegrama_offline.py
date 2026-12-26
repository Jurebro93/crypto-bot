"""26.12.2026. (vlasnik: "Telegram kanale ćemo kompletno maknuti ... Možeš ih samo ostaviti kao listu na javnoj stranici i
generalno nekakve zaključke ... U samoj aplikaciji u izborniku ih makni skroz.").

  - the app: no Telegram channel in any menu, for every role; not in the search, not among a token's callers; the old
    addresses lead to the public list in the reader's language, with one hop and no login
  - the public list (ui/telegrampub): the sentence on top and the counts per channel from a small kol.db (enough calls,
    too few, none yet), both languages; the same rule as the home page's number; X compared in the SAME 30 days
  - cost: kol.db is read once (ui/seoindex.ensure), never by a page request; again only when the rule changes
  - nothing starts the follower job
No network.

    python3 -m unittest tests.test_bez_telegrama_offline
"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import store as kstore  # noqa: E402
from tg import store as tstore  # noqa: E402
from ui import coins, javniteret, naslovnica, public, seoindex, telegrampub  # noqa: E402

D = 86400
KRAJ = 1_795_089_600       # 19 Nov 2026 12:00 UTC: the last stored Telegram call
NOW = KRAJ + 37 * D


def tok(i):
    return f"T{i:06d}pump"


def main(html):
    return html[html.index("<h1>"):html.index("</main>")]


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", main(html)))


class Fixture(unittest.TestCase):
    """kol.db with calls, tg.db with the channels, public.db for the kept numbers; what the server has."""

    def make(self, calls, channels):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name
        self.kol = os.path.join(self.d, "kol.db")
        con = kstore.connect(self.kol)
        con.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind, r1h, r24h, max24, mcap0, pre2h) "
                        "VALUES (?,?,?,?,'call',0.1,?,?,?,?)", [(f"c{i}", *c) for i, c in enumerate(calls)])
        con.commit()
        con.close()
        con = tstore.connect(os.path.join(self.d, "tg.db"))
        con.executemany("INSERT INTO channels (name, title, status, subs, checked_ts) VALUES (?,?,'active',?,?)", channels)
        con.commit()
        con.close()
        db = os.path.join(self.d, "public.db")
        coins.connect(db).close()
        for p in (mock.patch.dict(os.environ, {"KOL_DB": self.kol, "TG_DB": os.path.join(self.d, "tg.db"), "SEO_DB": db,
                                               "DATA_DIR": self.d, "RENDER_EXTERNAL_URL": "https://example.com",
                                               "TOKENSTRANICE_DB": os.path.join(self.d, "ts.db"),
                                               "ANALYTICS_DB": os.path.join(self.d, "an.db")}),
                  mock.patch.object(coins, "DB", db),
                  mock.patch.object(seoindex, "poke", lambda: None)):         # no recount in the background
            p.start()
            self.addCleanup(p.stop)
        self.clean()
        self.addCleanup(self.clean)

    def clean(self):
        seoindex.reset()
        public._cache.clear()
        javniteret.forget()

    def ensure(self):
        with mock.patch("builtins.print"):
            seoindex.ensure(now=NOW, log=False)
        public._cache.clear()
        javniteret.forget()

    def get(self, path):
        code, raw, _ = public.route(path)
        self.assertEqual(code, 200, path)
        return raw.decode()


def calls(handle, n, plus, start=0, end=KRAJ, r24=0.2, mcap=100_000, pre=0.0):
    """n first calls on n tokens, an hour apart back from `end`; the first `plus` were up `r24` a day later, the rest down."""
    return [(tok(start + i), handle, end - i * 3600, r24 if i < plus else -0.5, 0.5, mcap, pre) for i in range(n)]


CHANNELS = [("AlphaCalls", "Alpha", 9000, KRAJ), ("beta_gems", None, 500, KRAJ + 30 * D), ("stari_calls", "Stari", 70, KRAJ)]
FULL = (calls("tg:alphacalls", 120, 30)
        + calls("tg:beta_gems", 6, 2, start=200) + calls("tg:beta_gems", 8, 8, start=300, end=KRAJ - 60 * D)
        + calls("tg:stari_calls", 12, 12, start=400, end=KRAJ - 40 * D)      # nothing in the last 30 days
        # posted in the window but not measured by the rule: no 24 h price, late, very small, a repeat of a token
        + [(tok(500), "tg:alphacalls", KRAJ - D, None, None, 100_000, 0.0),
           (tok(501), "tg:alphacalls", KRAJ - D, 3.0, 5.0, 100_000, 1.5),
           (tok(502), "tg:alphacalls", KRAJ - D, 3.0, 5.0, 5_000, 0.0),
           (tok(119), "tg:alphacalls", KRAJ - 60, 3.0, 5.0, 100_000, 0.0)]
        + calls("tg:nepoznat", 5, 5, start=600)                               # not on the list: counts nowhere
        + calls("anax", 100, 40, start=700) + calls("anax", 50, 50, start=900, end=KRAJ + 20 * D)   # later X calls are out
        + calls("w:novcanik", 50, 50, start=1000))


class JavniPopis(Fixture):
    def test_the_conclusion_and_the_counts(self):
        self.make(FULL, CHANNELS)
        self.ensure()
        m = telegrampub.mjera()
        self.assertEqual(m["kanali"]["alphacalls"], [123, 120, 30])           # 120 + 3 unmeasured; the repeat is no call
        self.assertEqual(m["kanali"]["beta_gems"], [6, 6, 2])
        self.assertNotIn("stari_calls", m["kanali"])
        self.assertEqual(m["x"], [100, 40])
        en, hr = self.get("/telegram-channels"), self.get("/hr/telegram-kanali")
        self.assertIn("In the last 30 days of our tracking (to 19 Nov 2026) these channels posted 129 token calls; 126 of "
                      "them count in the result. One day after the post, after a cost of 3%, 25 of 100 "
                      "such calls were in profit; for influencers on X in the same 30 days it was 40 of 100 (100 calls).", text(en))
        self.assertIn("U zadnjih 30 dana praćenja (do 19. 11. 2026.) ovi su kanali objavili 129 poziva tokena, a u rezultat "
                      "ulazi 126. Dan nakon objave, nakon troška od 3 %, u plusu je bilo 25 od 100 takvih poziva; "
                      "kod influencera s X-a u istih 30 dana 40 od 100 (100 poziva).", text(hr))
        self.assertIn("Left out: calls whose price we could not measure, calls made after the price had already doubled, and "
                      "very small tokens.", text(en))
        self.assertIn("Ne ulaze pozivi kojima nismo izmjerili cijenu, pozivi nakon što se cijena već udvostručila i vrlo "
                      "mali tokeni", text(hr))
        self.assertIn("called for the first time in those 30 days", text(en))
        self.assertIn("u tih 30 dana zvao prvi put", text(hr))
        self.assertIn("how many of those calls were in profit", en.split("</head>")[0])
        self.assertIn("no longer updated", en)
        self.assertIn("više se ne osvježava", hr)
        self.assertIn("25 of 100 120 measured", text(en))
        self.assertIn("too few calls 6 measured", text(en))                  # under 10 measured calls: no share
        self.assertIn("premalo poziva izmjereno: 6", text(hr))
        self.assertIn("premalo poziva izmjereno: 0", text(hr))               # listed, silent in the window
        self.assertLess(en.index("AlphaCalls"), en.index("beta_gems"))       # most followers first
        self.assertIn("19 Dec 2026", en)                                      # the day of a count
        self.assertLess(en.index("id=zakljucak"), en.index("<table"))        # the conclusion first
        for html in (en, hr):
            self.assertIn('content="noindex,follow"', html.split("</head>")[0])
            self.assertNotRegex(text(html), r"(?i)scam|prevar|accurate|točn[oi]|best|najbolj|tjedno|weekly|copy|kopiraj")
            self.assertEqual(html.count('/telegram/'), 3)

    def test_the_number_is_the_home_pages_rule(self):
        """The X side equals ui/naslovnica's own count over the same days; a call up 2 % is not in profit after 3 %."""
        self.make(FULL + calls("ivox", 20, 20, start=2000, r24=0.02), CHANNELS)
        self.ensure()
        con = sqlite3.connect(self.kol)
        n = naslovnica._clean(con, NOW, KRAJ + 1 - 30 * D, KRAJ + 1)[0][0]
        con.close()
        self.assertEqual(telegrampub.mjera()["x"], [n, 40])
        self.assertEqual(n, 120)

    def test_a_token_first_called_before_the_window_is_not_counted_again(self):
        self.make(calls("tg:alphacalls", 120, 30) + calls("tg:alphacalls", 5, 5, start=50, end=KRAJ - 60 * D), CHANNELS)
        self.ensure()
        self.assertEqual(telegrampub.mjera()["kanali"]["alphacalls"][0], 115)

    def test_an_old_result_is_not_shown_under_a_new_cost(self):
        self.make(FULL, CHANNELS)
        self.ensure()
        with mock.patch.object(naslovnica, "COST", 0.5), \
                mock.patch.object(telegrampub, "izracunaj", side_effect=sqlite3.OperationalError("locked")):
            self.ensure()                                                     # the recount fails: the list alone
            html = self.get("/telegram-channels")
        self.assertNotIn("id=zakljucak", html)
        self.assertNotIn("50%", text(html))
        self.assertIn("AlphaCalls", html)

    def test_too_few_calls_give_no_share(self):
        self.make(calls("tg:alphacalls", 40, 30) + calls("anax", 200, 100, start=700), CHANNELS)
        self.ensure()
        en, hr = self.get("/telegram-channels"), self.get("/hr/telegram-kanali")
        self.assertNotIn("in profit", en.split("</head>")[0])                 # the description promises no share either
        self.assertNotIn("u plusu", hr.split("</head>")[0])
        en, hr = text(en), text(hr)
        self.assertIn("posted 40 token calls; 40 of them count in the result. That is too few to say", en)
        self.assertIn("To je premalo da kažemo kako su pozivi prošli.", hr)
        self.assertNotIn("such calls were in profit", en)
        self.assertNotIn("influencers on X", en)
        self.assertIn("75 of 100 40 measured", en)                        # the channel itself has enough

    def test_too_few_x_calls_give_no_comparison(self):
        self.make(calls("tg:alphacalls", 120, 30) + calls("anax", 99, 50, start=700), CHANNELS)
        self.ensure()
        en = text(self.get("/telegram-channels"))
        self.assertIn("25 of 100 such calls were in profit.", en)
        self.assertNotIn("influencers on X", en)

    def test_the_list_stands_without_the_numbers(self):
        self.make(FULL, CHANNELS)
        with mock.patch.object(telegrampub, "izracunaj", side_effect=sqlite3.OperationalError("locked")):
            self.ensure()
            en, hr = self.get("/telegram-channels"), self.get("/hr/telegram-kanali")
        for html, col in ((en, "In profit a day later"), (hr, "U plusu dan kasnije")):
            self.assertNotIn("id=zakljucak", html)
            self.assertNotIn(col, html)
            self.assertIn("AlphaCalls", html)
            self.assertIn("follower" if html is en else "pratitelja", html)
        self.assertTrue(telegrampub.mjera() is None)
        self.ensure()                                                         # the next pass gets them
        self.assertIn("id=zakljucak", self.get("/telegram-channels"))

    def test_kol_db_is_read_once_and_never_by_a_request(self):
        self.make(FULL, CHANNELS)
        real, seen = telegrampub.izracunaj, []
        with mock.patch.object(telegrampub, "izracunaj", side_effect=lambda *a: seen.append(1) or real(*a)):
            self.ensure()
            self.ensure()
            seoindex.reset()                                                  # a restart: the kept row is enough
            self.ensure()
            self.assertEqual(len(seen), 1)
            with mock.patch.object(naslovnica, "COST", 0.05):                 # another rule: counted again
                self.ensure()
            self.assertEqual(len(seen), 2)
        self.ensure()
        seoindex.state()
        opened, connect = [], sqlite3.connect

        def spy(p, *a, **k):
            opened.append(str(p))
            return connect(p, *a, **k)
        with mock.patch.object(sqlite3, "connect", spy):
            for path in ("/telegram-channels", "/hr/telegram-kanali", "/telegram/alphacalls"):
                self.get(path)
        self.assertFalse([p for p in opened if "kol.db" in p], opened)

    def test_a_first_result_drops_the_page_built_without_it(self):
        self.make(FULL, CHANNELS)
        with mock.patch.object(telegrampub, "izracunaj", return_value=None):
            self.ensure()
        self.assertNotIn("id=zakljucak", self.get("/telegram-channels"))
        with mock.patch("builtins.print"):
            seoindex.ensure(now=NOW, log=False)                               # only what ensure() itself drops
        self.assertIn("id=zakljucak", self.get("/telegram-channels"))

    def test_no_telegram_calls_no_result(self):
        self.make(calls("anax", 200, 100), CHANNELS)
        self.ensure()
        self.assertIsNone(telegrampub.mjera())


class Aplikacija(unittest.TestCase):
    def test_no_menu_leads_to_a_telegram_channel_for_any_role(self):
        from league import roles
        from ui import core, html as H, kol, racun
        parts = [H.sve_html(), H.bottom_bar("/kol"), racun.page({})[1]] + [H.red(p) for p in H.RED]
        parts += [json.dumps(H.pages_extra(r, own), ensure_ascii=False) for r in roles.RANK for own in (False, True)]
        parts += [re.sub(r"<meta name=novo[^>]*>", "", H.page("x", "<h1>x</h1>", p)) for p in ("/pregled", "/kol", "/racun", "/tokens")]
        with mock.patch.object(core, "kol_block", return_value=""), mock.patch.object(core, "wallet_block", return_value=""):
            parts.append(core.blocks())
        for p in parts:
            self.assertNotRegex(p, r"(?i)/telegram-(kanali|channels)|telegram kanal|telegram caller|/kol/tg:")
        self.assertIsNone(H.strana("/telegram-kanali"))
        self.assertFalse([h for hs in H.POD.values() for h in hs if "telegram" in h])
        self.assertNotIn("tgpovijest", kol.OLD_IDS)

    def test_the_paid_list_shows_only_x_accounts(self):
        from kol import shillers
        from ui import kolsummary
        with tempfile.TemporaryDirectory() as d:
            con = kstore.connect(os.path.join(d, "kol.db"))
            self.addCleanup(con.close)
            ch, x = shillers.tg_channels(), shillers.x_handles()
            self.assertTrue(ch and x)                                         # the owner's table itself is untouched
            con.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind, r1h, r24h, max24, first_by_kol) "
                            "VALUES (?,?,?,?,'call',0.1,0.2,0.5,1)",
                            [(f"{h}{i}", tok(i), h, KRAJ + i) for h in ("tg:" + ch[0], x[0]) for i in range(6)])
            con.commit()
            rows = kolsummary.shill_rows(con)
            self.assertEqual({r["handle"].lower() for r in rows}, {h.lower() for h in x})
            self.assertEqual([r["c"]["n"] for r in rows if r["handle"].lower() == x[0].lower()], [6])
            html = kolsummary.shill_html(con, {})
        self.assertIn("@" + x[0], html)
        self.assertNotRegex(html, r"(?i)tg%3A|tg:|✈|telegram|kanal")

    def test_explanations_name_no_channel_as_a_source(self):
        from ui import criteria, glossary, i18n
        with open(criteria.__file__, encoding="utf-8") as f:
            self.assertNotIn("Telegram kanal", f.read())
        with open(glossary.__file__, encoding="utf-8") as f:
            g = f.read()
        new = "Više neovisnih izvora (KOL-ovi, smart novčanici) dira isti token u kratkom roku."
        self.assertIn(new, g)
        with open(os.path.join(os.path.dirname(i18n.__file__), "i18n_en.json"), encoding="utf-8") as f:
            self.assertNotIn("Telegram", json.load(f)[new])

    def test_search_and_token_callers_leave_channels_out(self):
        from ui import search, tokenchart
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "kol.db")
            con = kstore.connect(p)
            con.executemany("INSERT INTO kols (handle, name, followers) VALUES (?,?,?)",
                            [("tg:alphacalls", "Alpha", 9), ("alphaguy", "Alpha Guy", 5)])
            con.executemany("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES (?,?,?,?,'call')",
                            [("1", "TOK", "tg:alphacalls", 100), ("2", "TOK", "alphaguy", 200)])
            con.commit()
            con.close()
            with mock.patch.object(search, "_db", return_value=p), mock.patch.object(kstore, "DB", p):
                self.assertEqual([r["handle"] for r in search.kols("alpha")], ["alphaguy"])
                self.assertEqual([c[1] for c in tokenchart.calls("TOK")], ["alphaguy"])

    def test_old_addresses_lead_to_the_public_list_in_the_readers_language(self):
        import run_ui
        srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        srv.verbose = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        op = urllib.request.build_opener(NoRedirect)
        for path in ("/telegram-kanali", "/telegram-kanali?q=x", "/izvori", "/kol/tg:kanal", "/kol/tg%3Akanal/pozivi"):
            for lang, to in (("hr", "/hr/telegram-kanali"), ("en", "/telegram-channels")):
                req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{path}", headers={"Cookie": f"cb_lang={lang}"})
                with self.assertRaises(urllib.error.HTTPError) as e:
                    op.open(req)
                self.assertEqual((e.exception.code, e.exception.headers["Location"]), (302, to), path)
        self.assertIsNone(run_ui.telegram_redirect("/kol/ansem", "hr"))
        self.assertIsNone(run_ui.telegram_redirect("/telegram-channels", "en"))   # the target never redirects again
        self.assertIsNone(run_ui.telegram_redirect("/hr/telegram-kanali", "hr"))


class Posao(unittest.TestCase):
    def test_nothing_starts_the_follower_count(self):
        import run_sched
        with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as f:
            code = [ln for ln in f if not ln.lstrip().startswith("#")]
        self.assertFalse([ln for ln in code if "run_tg" in ln or "pratitelji" in ln])
        self.assertFalse([j for j in run_sched.JOBS if "run_tg" in str(j)])

    def test_public_texts_promise_no_refresh(self):
        from ui import blog, bloglive
        texts = [str(public.SECTIONS), str(bloglive.BLOCKS["telegram"]), str(bloglive.T_STALO)]
        for path in ("/blog/best-crypto-telegram-channels", "/hr/blog/najbolji-kripto-telegram-kanali",
                     "/blog/memecoin-telegram-groups-explained", "/hr/blog/memecoin-telegram-grupe-signal-whale-sniper"):
            texts.append(public.route(path)[1].decode())
        self.assertTrue(blog.urls())
        for t in texts:
            self.assertNotRegex(t, r"(?i)refreshed weekly|updated weekly|weekly follower|once a week|osvježen jednom tjedno|"
                                   r"svaki tjedan|tjednog popisa|broji se jednom tjedno|tjedno brojanje")


if __name__ == "__main__":
    unittest.main()
