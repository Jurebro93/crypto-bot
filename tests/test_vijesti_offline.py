"""Official news and big dates (makrosit/vijesti.py) and the page "Kripto tržište" (ui/vijestistr.py), 25.12.2026. Offline: the feeds
are shortened copies of the real ones (tests/fixtures/vijesti), titles and links only."""
import calendar
import contextlib
import io
import json
import os
import re
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from league import roles  # noqa: E402
from makrosit import collect as C  # noqa: E402
from makrosit import vijesti as V  # noqa: E402
from ui import html as H_  # noqa: E402
from ui import vijestistr as U  # noqa: E402
from tests import prekidaci  # noqa: E402

def setUpModule():
    """28.12.: these tests speak of the blocks as they were before a word of makrosit/izvori.json was flipped; the new ones have tests of their own. So they do not run with the real file."""
    global _STANJE
    _STANJE = prekidaci.sve(novo=("signali",))
    _STANJE.start()


def tearDownModule():
    _STANJE.stop()

FX = os.path.join(ROOT, "tests", "fixtures", "vijesti")
H, D = 3600, 86400
NOW = calendar.timegm((2026, 12, 25, 17, 0, 0))
STATEMENT = (b"<p>The Committee decided to maintain the target range for the federal funds rate.</p><p>Voting against were two members, "
             b"who preferred to raise the target range.</p>")
RAISED = b"<p>In support of its goals, the Committee decided\n to <b>raise</b> the target range for the federal funds rate</p>"


def feed(src):
    with open(os.path.join(FX, src + (".json" if src == "fr" else ".xml")), "rb") as f:
        return f.read()


class Net:
    """Stands in for vijesti._http. over: {feed: (code, body) or an exception}."""
    def __init__(self, **over):
        self.over, self.seen, self.con = over, [], None

    def __call__(self, url, headers=None, timeout=10):
        if self.con is not None:
            assert not self.con.in_transaction, "the database is held while a website answers"
        src = next((s for s, f in V.FEEDS.items() if f.url == url), "gdelt" if url.startswith(V.GDELT_URL) else "fomc")
        self.seen.append((src, dict(headers or {})))
        x = self.over.get(src)
        if isinstance(x, Exception):
            raise x
        code, body = x or (200, RAISED if src == "fomc" else b"{}" if src == "gdelt" else feed(src))
        return code, {"ETag": f'"{src}1"', "Last-Modified": "Fri, 25 Dec 2026 10:00:00 GMT"}, body

    def names(self):
        return [s for s, _h in self.seen]


def rss(title, link="https://www.sec.gov/x", date="Fri, 25 Dec 2026 10:00:00 GMT"):
    return (f"<rss><channel><item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate></item></channel></rss>").encode()


def text(html):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<style>.*?</style>", "", html))))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = C.connect(os.path.join(self.tmp.name, "makro_sit.db"))
        self.addCleanup(self.con.close)
        # nothing here may reach the network
        p = mock.patch.object(socket, "create_connection", side_effect=AssertionError("mreža"))
        p.start()
        self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in ("VIJESTI_GDELT", "TRZISTE_NASLOVNICA"):
            os.environ.pop(k, None)

    def run_(self, now=NOW, clock=None, **over):
        net = Net(**over)
        net.con = self.con
        with mock.patch.object(V, "_http", net):
            self.res = V.src_vijesti(now, self.con, **({"clock": clock} if clock else {}))
        return net

    def rows(self, sql="SELECT * FROM vi_n ORDER BY id", *a):
        return self.con.execute(sql, a).fetchall()

    def add(self, src, title, ts=NOW - H, url=None, dan=0):
        url = url or f"https://{V.FEEDS[src].host}/{abs(hash((title, ts)))}"
        V.save(self.con, src, [(title, url, ts, dan)], NOW)
        self.con.commit()


class Rules(unittest.TestCase):
    def test_traps_of_the_words(self):
        for t, want in (("Order To Determine Whether To Approve", []), ("SEC Rules on DOGE cost cutting", []),
                        ("Avalanche kills three in the Alps", []), ("Avalanche ETF approved", ["AVAX"]),
                        ("Ethereum Classic fork", ["ETC"]), ("Bitcoin Cash halving", ["BCH"]),
                        ("Bitcoin and Bitcoin Cash", ["BTC", "BCH"]), ("Shiba Inu wins dog show", []),
                        ("LINK arms", []), ("Stellar results", []), ("Stellar network token", ["XLM"]),
                        ("NEAR the border", []), ("Quant fund charged", []), ("Dogecoin ETF", ["DOGE"]),
                        ("3x Long Bitcoin ETF and 3x Long Ether ETF", ["BTC", "ETH"])):
            self.assertEqual(V.coins(t), want, t)
        self.assertEqual(V.kind("sec", "SEC Updates Cryptography Standards, Whether or Not Used"), ("ostalo", 0))
        self.assertEqual(V.kind("sec", "SEC and Crypto Assets"), ("nadzor", 2))

    def test_kinds(self):
        f = "Self-Regulatory Organizations; Cboe; {} To List and Trade Shares of the X Bitcoin ETF"
        for src, t, want in (
                ("fed", "Federal Reserve issues FOMC statement", ("fed_odluka", 3)),
                ("fed", "Minutes of the Federal Open Market Committee, October 27-28", ("fed_zapisnik", 1)),
                ("fed", "Minutes of the Board's discount rate meetings", ("ostalo", 0)),
                ("ecb", "Monetary policy decisions", ("ecb_odluka", 3)),
                ("ecb", "Monetary policy decisions explained", ("ostalo", 0)),
                ("wh", "ADJUSTING IMPORTS OF COAL", ("carine", 2)), ("wh", "Digital Asset Reserve", ("sad_kripto", 3)),
                ("fr", f.format("Order Granting Approval of a Rule Change"), ("fond_odobren", 2)),
                ("fr", f.format("Notice of Filing and Order Granting Accelerated Approval"), ("fond_odobren", 2)),
                ("fr", f.format("Order Disapproving a Rule Change"), ("fond_odbijen", 2)),
                ("fr", f.format("Notice of Filing of a Rule Change"), ("fond_zahtjev", 2)),
                ("fr", f.format("Order Instituting Proceedings To Determine Whether To Approve or Disapprove a Rule Change"),
                 ("fond_postupak", 1)),
                ("fr", "Self-Regulatory Organizations; NYSE; Fees for Bitcoin Options", ("ostalo", 0)),
                ("fr", "Regulation Crypto Assets", ("sec_pravilo", 2)), ("fr", "Regulation NMS", ("ostalo", 0))):
            self.assertEqual(V.kind(src, t), want, t)

    def test_every_shown_kind_has_both_sentences(self):
        for k, (hr, en) in V.TEXT.items():
            self.assertTrue(hr.endswith(".") and en.endswith("."), k)

    def test_direction_ignores_the_dissent(self):
        self.assertEqual(V.fomc_direction(STATEMENT), "ista")
        self.assertEqual(V.fomc_direction(RAISED), "gore")
        self.assertIsNone(V.fomc_direction(b"two members preferred to raise the target range"))

    def test_titles_and_links(self):
        self.assertEqual(V.clean_title(" A &amp; B <b>c</b>\n\u202e d &#8217;"), "A & B c d \u2019")
        self.assertEqual(len(V.clean_title("x" * 900)), V.TITLE_MAX)
        for url, ok in (("https://www.sec.gov/a", True), ("http://www.sec.gov/a", False), ("javascript:alert(1)", False),
                        ("https://www.sec.gov.evil.com/a", False), ("https://www.sec.gov@evil.com/", False),
                        ("https://evil.com/www.sec.gov", False), ('https://www.sec.gov/"onx', False),
                        ("https://www.sec.gov:81/", False), ("", False), (None, False)):
            self.assertEqual(V.link_ok("sec", url), ok, url)
        self.assertFalse(V.link_ok("gdelt", "https://www.sec.gov/a"))
        self.assertFalse(V.link_ok("nepoznat", "https://www.sec.gov/a"))


class Collect(Base):
    def test_one_pass_then_not_modified(self):
        net = self.run_()
        self.assertEqual(net.names(), ["fed", "sec", "cftc", "wh", "ecb", "fr", "fomc"])
        before = self.rows()
        self.assertEqual(self.res["novo"], len(before))
        self.assertTrue(self.rows("SELECT 1 FROM vi_n WHERE kat='fed_odluka_gore'"))
        net = self.run_(NOW + 3 * H, **{s: (304, b"") for s in V.FEEDS})
        self.assertNotIn("fr", net.names())                         # once a day
        self.assertNotIn("fomc", net.names())                       # its page is read once
        self.assertTrue(all(h == {"If-None-Match": f'"{s}1"', "If-Modified-Since": "Fri, 25 Dec 2026 10:00:00 GMT"}
                            for s, h in net.seen))
        self.assertEqual(self.rows(), before)
        self.assertEqual(V.provjere(self.con)["fed"], NOW + 3 * H)   # 304 is a good reading
        self.run_(NOW + 30 * D)                                     # the same items again: no new rows, none deleted
        self.assertEqual([r[0] for r in self.rows()], [r[0] for r in before])

    def test_at_most_81_requests_a_day(self):
        self.run_()
        n = sum(len(self.run_(NOW + k * H, **{s: (304, b"") for s in V.FEEDS}).seen) for k in range(1, 25))
        self.assertLessEqual(n, 81)

    def test_a_broken_feed_leaves_the_others(self):
        for bad in ((500, b""), TimeoutError(), (200, b"<rss><channel><item>"), (200, b"<rss/>"),
                    (200, b"<!DOCTYPE x [<!ENTITY a 'b'>]>" + rss("SEC Crypto")), (200, rss("SEC Crypto").decode().encode("utf-16"))):
            self.con.executescript("DELETE FROM kv; DELETE FROM vi_n")
            self.run_(sec=bad)
            self.assertEqual(list(self.res["pali"]), ["sec"])
            self.assertIn("fr", self.res["ok"])
            self.assertFalse(self.rows("SELECT 1 FROM vi_n WHERE src='sec'"))
            self.assertIn("sec", self.run_(NOW + H).names())        # the next pass tries again

    def test_a_feed_that_keeps_failing_waits_its_own_interval(self):
        bad = {s: (500, b"") for s in V.FEEDS}
        asked = []
        for k in range(24):
            with contextlib.suppress(ValueError):
                self.run_(NOW + k * H, **{**bad, "ecb": (200, feed("ecb"))})
            asked += [s for s, f in V.FEEDS.items() if V.kv(self.con, f"vi_feed:{s}")["probano"] == NOW + k * H]
        self.assertEqual({s: asked.count(s) for s in ("fed", "sec", "cftc", "wh", "fr")},
                         {"fed": 24, "sec": 24, "cftc": 13, "wh": 13, "fr": 2})       # one early retry, then as usual
        self.run_(NOW + 60 * H)                                 # a good reading: the next failure is retried at once again
        self.run_(NOW + 90 * H, fr=(500, b""))
        self.assertIn("fr", self.run_(NOW + 91 * H).names())

    def test_one_bad_item_does_not_stop_the_rest(self):
        body = json.dumps({"results": [
            {"title": t, "html_url": f"https://www.federalregister.gov/{u}", "publication_date": "2026-12-20"}
            for t, u in (("Bitcoin one", "1"), ("Bitcoin \ud800 two", "2"), (7, "3"), ("Bitcoin four", "4\ud800"), ("Bitcoin five", "5"))]})
        self.run_(fr=(200, body.encode()))
        self.assertIn("fr", self.res["ok"])
        self.assertEqual([r[0] for r in self.rows("SELECT naslov FROM vi_n WHERE src='fr' ORDER BY naslov")],
                         ["Bitcoin ? two", "Bitcoin five", "Bitcoin one"])

    def test_broken_text_is_read_quickly(self):
        t0 = time.process_time()
        V.clean_title("<a" * 1_000_000)
        self.assertIsNone(V.fomc_direction(b"<" * V.MAX_BYTES))
        self.assertLess(time.process_time() - t0, 5)            # took minutes when the time grew with the square

    def test_slow_headers_do_not_hold_the_pass(self):
        free = threading.Event()
        self.addCleanup(free.set)
        op = mock.Mock()
        op.open.side_effect = lambda *a, **k: free.wait(30)
        with mock.patch("urllib.request.build_opener", return_value=op):
            t0 = time.monotonic()
            with self.assertRaises(TimeoutError):
                V._http("https://www.sec.gov/a", None, 0.2)
        self.assertLess(time.monotonic() - t0, 5)

    def test_a_block_rests_a_day(self):
        for code in (403, 429):
            self.con.execute("DELETE FROM kv")
            self.run_(sec=(code, b""))
            self.assertNotIn("sec", self.run_(NOW + 23 * H).names())
            self.assertIn("sec", self.run_(NOW + 24 * H).names())

    def test_raises_only_when_all_failed(self):
        with self.assertRaisesRegex(ValueError, "fed HTTP 500"):
            self.run_(**{s: (500, b"") for s in V.FEEDS})

    def test_the_pass_has_a_limit(self):
        t = iter(range(0, 10000, 20))
        net = self.run_(clock=lambda: next(t))
        self.assertLess(len(net.seen), 3)
        first = set(net.names())
        self.assertFalse(first & set(self.run_(NOW + H).names()[:3]))   # those that waited go first

    def test_foreign_links_and_scripts(self):
        self.run_(sec=(200, rss("Crypto &lt;script&gt;alert(1)&lt;/script&gt; &lt; x", "https://evil.com/x")))
        self.assertFalse(self.rows("SELECT 1 FROM vi_n WHERE src='sec'"))
        self.con.execute("DELETE FROM kv")
        self.run_(sec=(200, rss('Crypto &amp;lt;img src=x onerror=1&amp;gt; "q" &lt; x')))
        page = U.news_html(self.con, "hr", NOW)
        self.assertNotIn("<img", page)
        self.assertIn("&quot;q&quot;", page)
        self.con.execute("UPDATE vi_n SET url='javascript:alert(1)' WHERE src='sec'")   # checked again when drawn
        self.assertNotIn("javascript", U.news_html(self.con, "hr", NOW))

    def test_dates_in_the_future_are_left_out(self):
        self.run_(sec=(200, rss("Crypto", date="Mon, 28 Dec 2026 10:00:00 GMT")))
        self.assertFalse(self.rows("SELECT 1 FROM vi_n WHERE src='sec'"))

    def test_corrected_title_and_new_rules(self):
        self.run_(sec=(200, rss("Something")))
        self.run_(NOW + H, sec=(200, rss("Something about Bitcoin")))
        r = self.rows("SELECT naslov, kat, coini, got FROM vi_n WHERE src='sec'")
        self.assertEqual(r, [("Something about Bitcoin", "nadzor", ",BTC,", NOW)])
        self.con.execute("UPDATE vi_n SET kat='ostalo', vaz=0 WHERE src='sec'")
        with mock.patch.object(V, "RULES_V", V.RULES_V + 1):
            self.run_(NOW + 2 * H)
        self.assertEqual(self.rows("SELECT kat FROM vi_n WHERE url='https://www.sec.gov/x'"), [("nadzor",)])
        self.assertTrue(self.rows("SELECT 1 FROM vi_n WHERE kat='fed_odluka_gore'"))   # the direction stays

    def test_failed_statement_page_is_tried_three_times(self):
        n = sum(self.run_(NOW + k * H, fomc=(500, b"")).names().count("fomc") for k in range(6))
        self.assertEqual(n, V.FOMC_TRIES)
        self.assertTrue(self.rows("SELECT 1 FROM vi_n WHERE kat='fed_odluka'"))

    def test_tick_status_and_never_pruned(self):
        with mock.patch.object(V, "_http", Net()):
            self.assertEqual(C.tick(self.con, NOW, only=["vijesti"], log=None), {"vijesti": "ok"})
        n = len(self.rows())
        with mock.patch.object(V, "_http", Net(**{s: (500, b"") for s in V.FEEDS})), contextlib.redirect_stdout(io.StringIO()):
            res = C.tick(self.con, NOW + 400 * D, only=["vijesti"], log=None)
        self.assertIn("HTTP 500", res["vijesti"])
        self.assertIn("HTTP 500", C.status(self.con, NOW + 400 * D)["vijesti"]["err"])
        self.assertEqual(len(self.rows()), n)

    def test_redirect_to_another_host_is_refused(self):
        import urllib.request
        rq = urllib.request.Request("https://www.sec.gov/a")
        for new in ("https://evil.com/a", "http://www.sec.gov/a"):
            with self.assertRaises(V.Refused):
                V._SameHost().redirect_request(rq, None, 302, "", {}, new)
        self.assertIsNotNone(V._SameHost().redirect_request(rq, None, 302, "", {}, "https://www.sec.gov/b"))

    def test_too_large_answer(self):
        class R(io.BytesIO):
            status, headers = 200, {}
        op = mock.Mock()
        op.open.return_value = R(b"x" * (V.MAX_BYTES + 1))
        with mock.patch("urllib.request.build_opener", return_value=op), self.assertRaises(V.Refused):
            V._http("https://www.sec.gov/a")


class Gdelt(Base):
    ART = json.dumps({"articles": [{"url": "https://news.example/a", "title": "Solana rises", "seendate": "20261225T100000Z"},
                                   {"url": "https://other.example/a", "title": "Solana", "seendate": "20261225T100000Z"}]}).encode()

    def test_off_asks_nothing(self):
        self.assertNotIn("gdelt", self.run_().names())
        os.environ["VIJESTI_GDELT"] = "1"
        self.assertEqual(V.MEDIA, {})                    # no outlet's terms were read yet: still nothing
        self.assertNotIn("gdelt", self.run_(NOW + H).names())

    def test_on_only_listed_outlets_and_apart(self):
        os.environ["VIJESTI_GDELT"] = "1"
        with mock.patch.object(V, "MEDIA", {"news.example": "News"}):
            self.assertEqual(self.run_(gdelt=(200, self.ART)).names().count("gdelt"), 1)
            self.assertEqual(self.rows("SELECT url FROM vi_n WHERE src='gdelt'"), [("https://news.example/a",)])
            self.assertIn("GDELT Project", U.news_html(self.con, "en", NOW))
            self.assertNotIn("SOL", V.po_coinu(self.con, NOW))         # the official list stays official
        self.assertNotIn("Solana rises", U.news_html(self.con, "en", NOW))

    def test_failures_rest(self):
        os.environ["VIJESTI_GDELT"] = "1"
        with mock.patch.object(V, "MEDIA", {"news.example": "News"}):
            got = [k for k in range(30) if "gdelt" in self.run_(NOW + k * H, gdelt=(429, b"")).names()]
        self.assertEqual(got, [0, 1, 2, 26])

    def test_probe_stores_nothing(self):
        out, naps = [], []
        with mock.patch.object(V, "_http", Net(gdelt=(200, self.ART))):
            self.assertEqual(V.proba(out.append, naps.append), 4)
        self.assertEqual(naps, [60, 60, 60])
        self.assertNotIn("Solana", " ".join(out))
        self.assertEqual(self.rows(), [])


class Dates(Base):
    def test_the_file(self):
        d = V.datumi()
        self.assertEqual([sum(r["vrsta"] == v for r in d) for v in ("fed", "cpi", "posao")], [8, 12, 12])       # 29.12.: the jobs report too
        self.assertTrue(all(r["url"].startswith("https://") for r in d))
        for v in ("cpi", "posao"):
            self.assertEqual({r["ts"] % D // 60 for r in d if r["vrsta"] == v}, {13 * 60 + 30, 12 * 60 + 30})   # winter / summer

    def test_march_2027_is_19_in_zagreb(self):
        ts = calendar.timegm((2027, 3, 17, 18, 0, 0))
        self.assertIn(ts, [r["ts"] for r in V.datumi()])
        self.assertEqual(U.full_when(ts, "hr"), "srijeda 17.3. u 19:00")
        self.assertEqual(U.full_when(ts, "en"), "Wednesday, Mar 17, 18:00 UTC")

    def test_words_of_the_day(self):
        ts = next(r["ts"] for r in V.datumi() if r["vrsta"] == "fed")      # 27.1.2027. 19:00 UTC
        self.assertIn("srijeda 27.1. u 20:00, za 33 dana", U.next_html(None, "hr", NOW))
        self.assertIn("in 33 days", U.next_html(None, "en", NOW))
        for now, hr, en in ((ts - D, "20:00, sutra", "UTC, tomorrow"), (ts - H, "danas u 20:00", "today at 19:00 UTC"),
                            (ts + H, "bilo je danas u 20:00", "was today at 19:00 UTC"),
                            (ts + 20 * H, "bilo je jučer u 20:00", "was yesterday at 19:00 UTC")):
            self.assertIn(hr, U.next_html(None, "hr", now))
            self.assertIn(en, U.next_html(None, "en", now))
        self.assertNotIn("bilo je", U.next_html(None, "hr", ts + 25 * H))
        self.assertEqual(U.next_html(None, "hr", NOW + 800 * D), "")

    def test_changed_schedule(self):
        self.run_()
        self.assertFalse(V.raspored_mijenjan(self.con))       # the item of 12 Nov is older than the check of the file
        kad = V._day(V._file(V.KALENDAR)["provjereno"]) + 3 * D // 2            # after the day on which a person last looked at the file
        V.save(self.con, "fed", [("Federal Reserve announces schedule of Federal Open Market Committee meetings", "https://www.federalreserve.gov/x", kad, 0)], kad)
        self.assertTrue(V.raspored_mijenjan(self.con))
        self.assertIn("Fed je objavio promjenu rasporeda", U.next_html(self.con, "hr", NOW))
        self.con.execute("DELETE FROM kv WHERE k='vi_podsjetnik'")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            V._remind(self.con, NOW)
            V._remind(self.con, NOW + H)                      # one line a day
        self.assertEqual(out.getvalue().count("kalendar.json"), 1)


class Page(Base):
    def test_numbers_are_the_measurement(self):
        """The figures of the measurement of 28 Dec 2026 on whole days since 27 Feb 2023 (31 Fed decisions, 45 inflation releases, 158 events), and of 29 Dec with the 45 jobs
        reports: those of the older kinds stay as they were."""
        p = V.povijest()
        self.assertEqual(p["valute"]["BTC"], {"fed": {"n": 31, "pomak": 4.0, "obican": 3.7, "vise": 17, "v": "nema"},
                                              "cpi": {"n": 45, "pomak": 4.4, "obican": 3.7, "vise": 27, "v": "nema"},
                                              "posao": {"n": 45, "pomak": 3.9, "obican": 3.7, "vise": 27, "v": "nema"}})
        self.assertEqual({k: (x.get("gore"), x["n"]) for k, x in p["skupine"].items()},
                         {"fed": (15, 31), "cpi": (27, 45), "posao": (20, 45), "carine": (15, 37), "ratovi": (None, 17), "slomovi": (None, 3), "krade": (None, 4)})
        self.assertEqual((p["dogadaja"], p["od"], p["do"], len(p["valute"]), p["inace"]), (203, "2023-02-27", "2026-12-17", 23, 0.502))
        self.assertEqual(set(V.NAMES) - set(p["valute"]), {"XLM", "HYPE", "XMR", "ZEC", "ICP", "ALGO", "QNT"})       # too young there, QNT is not there
        self.assertGreaterEqual(min(x[k]["n"] for x in p["valute"].values() for k in ("fed", "cpi", "posao")), 20)
        self.assertEqual(p["_iz"], ["hyperliquid"])

    def test_texts(self):
        self.run_()
        hr, en = (text(U.view(NOW, self.con)[x]) for x in ("hr", "en"))
        for s in ("Takav dan dosad nije bio jasno drukčiji od običnog: cijena Bitcoina najčešće se kretala unutar 4,0 %, a običnog dana unutar 3,7 % (31 odluka od veljače 2023.).",
                  "unutar 4,4 %, a običnog dana unutar 3,7 % (45 objava od veljače 2023.).", "unutar 3,9 %, a običnog dana unutar 3,7 % (45 objava od veljače 2023.).", "kratak pomak odmah nakon objave ovdje ne vidi", "Američka središnja banka digla je kamatu.",
                  "Izbrojili smo 31 odluku Feda (dignuta, spuštena ili ista kamata) od veljače 2023. Nakon 15 od njih Bitcoin je na kraju sljedećeg dana bio viši nego na kraju dana odluke. "
                  "To nije dovoljno da se zna smjer.", "Izbrojili smo 37 takvih odluka od veljače 2023. Nakon 15 od njih", "Neke smo popise slagali ručno",
                  "Besplatno i na stranici ECB-a.", "Bitcoin · 2 vijesti", "Solana · nema službenih vijesti", "Ostale valute (25)", "(31 odluka)", "(44 objave)",
                  "Premalo podataka o ovoj valuti.", "203 događaja od veljače 2023. do 17.12.2026.: kamate, inflaciju, zaposlenost, carine,", "Fed: 15 od 31", "inflacija: 27 od 45",
                  "zaposlenost: 20 od 45", "carine: 15 od 37",
                  "Inače je dan poslije viši 50 od 100 puta.", "Premalo podataka za zaključak: ratovi (17), slomovi kripto firmi i stablecoina (3), velike krađe (4), izbori,",
                  "nakon 52 takva dana cijena je sljedećeg dana bila viša 27 puta", "Velike valute kreću se zajedno.", "131 od 133 puta od rujna 2024.",
                  "drugih velikih valuta unutar 6,0 %, a memecoina Dogecoina unutar 6,0 %", "Veliki datumi dosad nisu donosili jasno drukčije dane.", "a na dan objave o zaposlenosti u SAD-u unutar 3,9 % (običnog dana 3,7 %).",
                  "Na dan objave o zaposlenosti u SAD-u unutar 4,7 %, a običnog dana unutar 4,6 % (45 objava).", "nije financijski savjet", "Službeni raspored: zaposlenost i inflacija",
                  "Napravili smo 17 usporedbi; uz toliko njih neka ispadne drukčija i slučajno. Dan ovdje završava u ponoć po UTC-u, a tada je u Hrvatskoj 1 sat (ljeti 2).",
                  "Gledali smo cijele dane (po UTC-u), pa se"):
            self.assertIn(s, hr)
        for s in ("The US central bank raised its rate.", "So far such a day was not clearly different from an ordinary one: Bitcoin's price typically moved within 4.0%, on an ordinary day "
                  "within 3.7% (31 decisions since February 2023).", "We counted 31 Fed decisions (rate raised, cut or unchanged) since February 2023. After 15 of them Bitcoin was higher",
                  "Also free on the ECB's website.", "Bitcoin · 2 news items", "Solana · no official news", "Other coins (25)", "from February 2023 to 17 Dec 2026", "Fed: 15 of 31",
                  "Too little data for a conclusion: wars (17)", "the price was higher the next day 27 times", "131 of 133 times since September 2024.",
                  "jobs: 20 of 45", "on the day of the US jobs report within 3.9% (3.7% on an ordinary day).", "Official schedule: jobs and inflation",
                  "We made 17 comparisons; among that many one can come out different by chance. A day here ends at midnight UTC.", "We looked at whole days (UTC), so"):
            self.assertIn(s, en)
        self.assertNotRegex(hr, r"(ratovi|krađe|stablecoina): ")                          # under 20 cases no count of rises stands anywhere
        for t in (hr.lower(), en.lower()):
            self.assertIsNone(re.search(r"\bkupi\b|\bprodaj\b|prognoza je|\bbuy\b|\bsell\b|will rise|will fall|{|}|prvom satu|first hour|24 sata|24 hours|\bzbog\b|hyperliquida|binance", t))

    def test_the_number_of_comparisons_comes_from_the_file(self):
        """28.12. (check): the reader was not told how many were made (thirteen with the jobs report, and four of the days with many articles)."""
        p = json.loads(json.dumps(V.povijest()))
        self.assertEqual((p["provjera"], p["puno"]["provjera"]), (13, 4))
        p["provjera"] = 21
        del p["puno"]
        with mock.patch.object(V, "povijest", lambda mjesto="app": p):
            self.assertIn("Napravili smo 21 usporedbu;", text(U.checked_html(self.con, "hr", NOW)))
            self.assertIn("We made 21 comparisons;", text(U.checked_html(self.con, "en", NOW)))

    def test_the_same_past_stands_once_in_a_list(self):
        self.run_()
        for i in range(3):
            self.add("wh", f"Adjusting Imports of Steel {i}", NOW - H - i)
        hr = text(U.news_html(self.con, "hr", NOW))
        self.assertGreater(hr.count("Bijela kuća objavila je odluku o uvozu ili carinama."), 2)
        self.assertEqual(hr.count("Izbrojili smo 37 takvih odluka"), 1)

    def test_a_confirmed_finding_is_not_called_nothing(self):
        """28.12.: the sentences say that nothing was found. When a later measurement confirms something, they go (or change) instead of lying; the new words are written by hand."""
        self.run_()
        for lang, ne, da in (("hr", "nije bio jasno drukčiji", "dosad je bio nemirniji od običnog"), ("en", "not clearly different", "was wilder than an ordinary one")):
            p = json.loads(json.dumps(V.povijest()))
            self.assertFalse([x for x in (*p["skupine"].values(), *p["valute"]["BTC"].values(), p["puno"]["smjer"]) if x.get("v") == "potvrdeno"])
            p["valute"]["BTC"]["fed"]["v"] = p["skupine"]["carine"]["v"] = p["puno"]["smjer"]["v"] = "potvrdeno"
            with mock.patch.object(V, "povijest", lambda mjesto="app": p):
                t = text(U.view(NOW, self.con)[lang])
            self.assertEqual((t.count(ne), t.count(da)), (2, 1))                                       # inflation and the jobs report, the Fed
            for w in ("Pomažu li vijesti", "Does news help", "Veliki datumi", "Big dates", "37 takvih", "37 such", "GDELT"):
                self.assertNotIn(w, t)
            self.assertIn("Velike valute kreću se zajedno" if lang == "hr" else "Large coins move together", t)
            p["valute"]["BTC"]["fed"]["vise"] = 5                                                      # of 31: confirmed the other way
            with mock.patch.object(V, "povijest", lambda mjesto="app": p):
                t = text(U.view(NOW, self.con)[lang])
            self.assertIn("dosad je bio mirniji od običnog" if lang == "hr" else "was calmer than an ordinary one", t)
            self.assertNotIn(da, t)

    def test_what_stands_on_which_source(self):
        """28.12.: without the old exchange the view keeps everything measured; without the exchange of the measurement it keeps the dates and the news."""
        self.run_()
        cijelo = U.view(NOW, self.con)
        with prekidaci.samo(novo=("signali",), binance={"app": 0}, okx={"app": 0}, llama={"app": 0}):
            self.assertEqual(U.view(NOW, self.con), cijelo)
        with prekidaci.samo(novo=("signali",), hyperliquid={"app": 0}):
            hr = text(U.view(NOW, self.con)["hr"])
        for w in ("Što slijedi", "Odluka američke središnje banke", "Važne vijesti", "Bitcoin · 2 vijesti"):
            self.assertIn(w, hr)
        for w in ("najčešće se kretala", "Izbrojili smo", "Kako je sve povezano", "Pomažu li vijesti", "GDELT", "Premalo podataka", "Uz valutu piše", "Gledali smo cijele dane"):
            self.assertNotIn(w, hr)

    def test_order_and_links(self):
        self.run_()
        its = V.vazne(self.con, NOW)
        self.assertEqual(len(its), V.SHOWN)
        self.assertEqual([i["ts"] for i in its], sorted((i["ts"] for i in its), reverse=True))
        self.add("fed", "Federal Reserve issues FOMC statement", NOW - 2 * D)
        self.add("sec", "Crypto news", NOW - H)
        self.assertEqual([i["src"] for i in V.vazne(self.con, NOW)][:2], ["fed", "sec"])   # a fresh top one first
        page = U.view(NOW, self.con)["hr"]
        for a in re.findall(r"<a [^>]*href=\"https:[^>]*>", page):
            self.assertIn('target=_blank rel="noopener noreferrer nofollow"', a)
        self.assertEqual(page.count("<details"), page.count("</details>"))

    def test_the_same_paper_is_one_row(self):
        for i in range(3):
            self.add("fr", "Regulation Crypto Assets", NOW - D, f"https://www.federalregister.gov/{i}", 1)
        self.assertEqual(len(V.vazne(self.con, NOW)), 1)

    def test_late_news(self):
        self.assertIn("Vijesti se još skupljaju.", U.news_html(self.con, "hr", NOW))
        self.run_()
        self.assertNotIn("Zadnja provjera", U.news_html(self.con, "hr", NOW + 5 * H))
        self.assertIn("Zadnja provjera vijesti: 25.12. u 18:00.", U.news_html(self.con, "hr", NOW + 7 * H))
        gone = U.news_html(self.con, "en", NOW + 73 * H)
        self.assertIn("News is not arriving right now. Last checked: Dec 25, 17:00 UTC.", gone)
        self.assertNotIn("<li>", gone)
        self.assertEqual(U.coins_html(self.con, "hr", NOW + 73 * H), "")
        self.run_(NOW + 80 * H, sec=(500, b""))                # one feed fails for days: named, the rest is shown
        part = U.news_html(self.con, "hr", NOW + 80 * H)
        self.assertIn("Zadnja provjera vijesti (SEC): 25.12. u 18:00.", part)
        self.assertIn("<li>", part)

    def test_no_news_in_30_days(self):
        V.kv(self.con, "vi_feed:fed", {"ok": NOW})
        self.assertIn("nema važnih službenih objava", U.news_html(self.con, "hr", NOW))

    def test_old_database_and_a_failing_block(self):
        con = sqlite3.connect(":memory:")                       # no tables at all
        with contextlib.redirect_stdout(io.StringIO()):
            page = U.view(NOW, con)["hr"]
        self.assertIn("Kako je sve povezano", page)
        self.assertIn("Pomažu li vijesti", page)
        con.close()
        with mock.patch.object(C, "DB", os.path.join(self.tmp.name, "nema.db")):
            self.assertIn("Što slijedi", U.view(NOW)["hr"])

    def test_app_block_without_the_new_argument_is_unchanged(self):
        from ui import makrosit
        with mock.patch.object(makrosit, "sum_html", lambda *a: "[S]"), mock.patch.object(makrosit, "now_html", lambda *a, **k: "[N]"):
            old, new = makrosit.app_block({}), makrosit.app_block({}, {"hr": ("[A]", "[B]"), "en": ("[C]", "[D]")})
        # 25.12. (navigacija): the copy ends with the chart; the way on is the line to the view Makro, inside the app
        self.assertIn("translate=no>[S][N]</div>", old)
        self.assertEqual(new.replace("[A]", "").replace("[B]", "").replace("[C]", "").replace("[D]", ""), old)
        self.assertIn("[S][A][N][B]</div>", new)
        self.assertEqual(makrosit._late({"status": {"vijesti": {"stale": True}}, "fng": 1}, {}, "hr"), [])   # the public page has no news

    def test_trziste_page(self):
        """25.12. (navigacija): the news moved from the long page to its own view; Sada keeps one line with the next date."""
        from ui import trziste
        self.run_()
        with mock.patch.object(C, "DB", os.path.join(self.tmp.name, "makro_sit.db")):
            t, page = trziste.page({}, now=NOW)
            nt, news = trziste.page({"v": "vijesti"}, now=NOW)
        self.assertEqual(t, "Kripto tržište")
        self.assertTrue(page.startswith("<h1>Kripto tržište</h1><p class=\"mut ms-app-hr\" lang=hr translate=no>Što sada pokreće"))
        self.assertTrue(page.endswith(trziste.NA_ANALIZU))
        self.assertIn('<a class=sd-r href="/trziste?v=vijesti"><b>Sljedeći važan datum</b>Objava o zaposlenosti u SAD-u, petak 8.1. u 14:30, za 14 dana.', page)      # 29.12.: five days before inflation
        self.assertIn("<b>Next big date</b>US jobs report, Friday, Jan 8, 13:30 UTC, in 14 days.", page)
        self.assertEqual(nt, "Vijesti i datumi")
        self.assertTrue(news.startswith("<h1>Vijesti i datumi</h1>"))
        for s in ("Važne vijesti", "Important news"):
            self.assertIn(s, news)
            self.assertNotIn(s, page)

    def test_view_opens_the_two_first_blocks_only(self):
        self.run_()
        page = U.view(NOW, self.con)["hr"]
        self.assertEqual(re.findall(r"<h2 class=nosec>(.*?)</h2>", page), ["Što slijedi", "Važne vijesti"])
        rows = ["<section class='vj vj-z'><details><summary><strong>Vijesti po valuti</strong>",
                "<section class='vj vj-z'><details><summary><strong>Kako je sve povezano</strong>", "Pomažu li vijesti pogoditi cijenu?"]
        at = [page.index(r) for r in rows]
        self.assertEqual(at, sorted(at))
        self.assertLess(page.index("Važne vijesti"), at[0])
        self.assertIn('href="/trziste?v=makro"', page)            # inside the app, not to the public page
        self.assertNotIn("/hr/makro-situacija", page)

    def test_menu_keeps_its_five_items(self):
        self.assertEqual(H_.strana("/trziste")["name"], "Tržište")
        self.assertEqual(len(H_.PET), 5)

    def test_pregled(self):
        fed = next(r["ts"] for r in V.datumi() if r["vrsta"] == "fed")
        line, link = U.pregled_html("hr", fed - 5 * D)
        self.assertIn("Sljedeće: odluka Feda o kamati, srijeda 27.1. u 20:00.", line)
        self.assertEqual(link, '<a class="ms-acc" href="/trziste">Kripto tržište</a>')
        self.assertIn("Next: Fed rate decision, Wednesday, Jan 27, 19:00 UTC.", U.pregled_html("en", fed - 5 * D)[0])
        self.assertEqual(U.pregled_html("hr", fed - 8 * D)[0], "")
        # both states: once every signed-in user may open the page, nothing hides the link and the line
        self.assertIsNone(roles.deny_get("/trziste", "osnovni"))
        self.assertNotIn("r-pri", "".join(U.pregled_html("hr", fed - 5 * D)))
        self.assertNotIn("r-osn", H_.bottom_bar("/trziste"))
        with mock.patch.dict(roles.PAGES, {"/trziste": "prijatelj"}):
            self.assertIn("r-pri", "".join(U.pregled_html("hr", fed - 5 * D)))


class Table(Base):
    def test_for_the_largest_coins(self):
        self.run_()
        x = V.za_tablicu(["BTC", "SOL", "HYPE", "NEPOZNAT"], "hr", NOW, self.con)
        self.assertEqual(x["BTC"]["n"], 2)
        self.assertEqual(x["BTC"]["zadnja"]["tekst"], "Burza želi uvrstiti fond povezan s: Bitcoin, Ethereum.")
        self.assertEqual((x["BTC"]["zadnja"]["izvor"], x["BTC"]["zadnja"]["dan"]), ("Federal Register", 1))
        self.assertEqual(x["BTC"]["fed"]["vise"], 17)
        self.assertEqual((x["SOL"]["n"], x["SOL"]["zadnja"]), (0, None))
        self.assertEqual(x["NEPOZNAT"], {"n": 0, "zadnja": None, "fed": None, "cpi": None})
        self.assertIsNone(x["HYPE"]["fed"])

    def test_ecb_never_carries_a_coin(self):
        self.add("ecb", "The digital euro and Bitcoin")
        self.assertEqual(V.po_coinu(self.con, NOW), {})
        self.assertEqual(self.rows("SELECT kat, coini FROM vi_n"), [("nadzor", "")])

    def test_errors_give_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(V.za_tablicu(["BTC"], "hr", NOW, sqlite3.connect(":memory:")), {})
        with mock.patch.object(C, "DB", os.path.join(self.tmp.name, "nema.db")):
            self.assertEqual(V.za_tablicu(["BTC"], "en", NOW)["BTC"]["n"], 0)


class Mjereno(unittest.TestCase):
    def test_the_measured_files_change_only_with_a_new_run(self):
        """28.12. (check): Solana's 6.7 in the file could be changed to 1.7 and nothing failed. Nobody types into these files: scripts/seed_vijesti_povijest.py, makrosit/signalpovijest.py
        and makrosit/top30povijest.py write them (again on 1 April and 1 October). After a new run look at the pages, then write the new digest here."""
        import hashlib
        mjereno = {"vijesti_povijest.json": "28542eb1df4417f8", "signali_povijest.json": "dbaa09f7d13abd2a", "top30_povijest.json": "807b8d8a6f55dd59"}
        for ime, otisak in mjereno.items():
            with open(os.path.join(ROOT, "makrosit", ime), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest()[:16], otisak, ime)


class Measurement(unittest.TestCase):
    """scripts/seed_vijesti_povijest.py on invented candles (28.12.2026.)."""
    PRVI, ZADNJI = "2023-02-27", "2026-12-17"

    def setUp(self):
        from scripts import seed_vijesti_povijest as S
        self.S = S
        with open(S.DOGADAJI, encoding="utf-8") as f:
            self.lista = json.load(f)
        self.fed = [S.day(e["dan"]) for e in self.lista["dogadaji"] if e["skupina"] == "FED"]
        self.cpi = [S.day(e["dan"]) for e in self.lista["dogadaji"] if e["skupina"] == "CPI"]
        self.jobs = [S.day(e["dan"]) for e in self.lista["dogadaji"] if e["skupina"] == "JOBS"]

    def candles(self, first="2023-02-26", wild=(), wider=1.0, up=None, last="2026-12-27"):
        """A price that goes 3 % from low to high a day, `wider` times that on the days `wild`; up: the days after which it rises (else it falls on every other day)."""
        out, px = [], 100.0
        for d in range(self.S.day(first), self.S.day(last) + 1):
            o, px = px, px * (1.005 if (d - 1 in up if up is not None and d - 1 in self.fed else d % 2) else .995)
            r = .03 * (1 + .001 * (d % 7)) * (wider if d in wild else 1)
            hi = max(o, px) * 1.001
            out.append((d * D, o, hi, hi / (1 + r), px, 1.0))
        return out

    def measure(self, candles, counts=None):
        return self.S.measure(candles, self.lista["dogadaji"], self.PRVI, self.ZADNJI, counts)

    def test_the_list_of_events(self):
        ev = self.lista["dogadaji"]
        self.assertEqual((len(ev), self.lista["od"], self.lista["do"]), (203, self.PRVI, self.ZADNJI))
        self.assertEqual([e["dan"] for e in ev], sorted(e["dan"] for e in ev))
        self.assertTrue(all(self.PRVI <= e["dan"] <= self.ZADNJI and e["url"].startswith("https://") and e["sto"] for e in ev))
        broj = {g: sum(e["skupina"] == g for e in ev) for g in {e["skupina"] for e in ev}}
        self.assertEqual(broj, {"FED": 31, "CPI": 45, "JOBS": 45, "TARIFF": 37, "WAR": 17, "ETF": 10, "ABROAD": 4, "CRYPTO_US": 4, "HACK": 4, "COLLAPSE": 3, "ELECTION": 3})
        self.assertEqual([{e["utc"] for e in ev if e["skupina"] == g} for g in ("FED", "CPI", "JOBS")], [{"18:00", "19:00"}, {"12:30", "13:30"}, {"12:30", "13:30"}])
        self.assertTrue(all(self.S.weekday(d) for d in self.fed + self.cpi + self.jobs))  # all three always come from Monday to Friday, and so do their ordinary days
        for g in ("TARIFF", "WAR", "HACK", "COLLAPSE", "ABROAD", "CRYPTO_US"):
            ds = [self.S.day(e["dan"]) for e in ev if e["skupina"] == g]
            self.assertGreaterEqual(min(b - a for a, b in zip(ds, ds[1:])), 7, g)         # a repeat within a week is not a new case

    def test_counts_what_it_says(self):
        r = self.measure({"BTC": self.candles(wild=self.fed, wider=2, up=set(self.fed[:28])), "DOGE": self.candles(),
                          **{f"X{i}": self.candles("2023-09-01", self.cpi, 3) for i in range(4)}, "NOVI": self.candles("2026-01-05", self.fed, 2)})
        self.assertEqual(r["skupine"]["fed"], {"n": 31, "gore": 28, "v": "potvrdeno"})
        self.assertEqual([r["skupine"][g] for g in ("ratovi", "slomovi", "krade")], [{"n": 17}, {"n": 3}, {"n": 4}])      # under 20 no share is even written
        b = r["valute"]["BTC"]
        self.assertEqual((b["fed"]["n"], b["fed"]["vise"], b["fed"]["v"], b["fed"]["pomak"], b["fed"]["obican"]), (31, 31, "potvrdeno", 6.0, 3.0))
        self.assertEqual((b["cpi"]["n"], b["cpi"]["obican"]), (45, 3.0))
        self.assertNotIn("NOVI", r["valute"])                                             # 9 Fed decisions
        self.assertNotIn("v", r["valute"]["X0"]["fed"])                                   # a description, no verdict was asked for
        self.assertEqual(r["valute"]["X0"]["cpi"]["pomak"], 9.0)
        self.assertEqual((r["velike"]["cpi"]["pomak"], r["velike"]["cpi"]["v"]), (9.0, "potvrdeno"))        # the middle of the day's coins without Bitcoin
        self.assertEqual((r["dogadaja"], r["provjera"], r["_iz"], "puno" in r), (203, 13, ["hyperliquid"], False))

    def test_a_kind_that_came_later(self):
        """29.12.: the jobs report. Its own days are not ordinary for it, and the numbers of the kinds that stand on the page do not move because of it."""
        c = {"BTC": self.candles(wild=self.jobs, wider=2)}
        r, bez = (self.S.measure(c, [e for e in self.lista["dogadaji"] if s or e["skupina"] != "JOBS"], self.PRVI, self.ZADNJI) for s in (True, False))
        self.assertEqual(bez["valute"], {})                                               # a kind without cases: nothing is said of the coin
        self.assertEqual((r["skupine"]["posao"]["n"], {k: r["skupine"][k] for k in r["skupine"] if k != "posao"}), (45, {k: v for k, v in bez["skupine"].items() if k != "posao"}))
        x = r["valute"]["BTC"]
        self.assertEqual((x["posao"]["pomak"], x["posao"]["obican"], x["posao"]["vise"], x["posao"]["v"]), (6.0, 3.0, 45, "potvrdeno"))
        mirno = self.measure({"BTC": self.candles()})["valute"]["BTC"]
        self.assertEqual([x[k]["obican"] for k in ("fed", "cpi")], [mirno[k]["obican"] for k in ("fed", "cpi")])

    def test_nothing_outside_the_window_or_the_whole_days(self):
        c = {"BTC": self.candles()}
        a = self.measure(c)
        kasnije = [(t, o, h * (9 if t // D > self.S.day(self.ZADNJI) + 1 else 1), lo, p, v) for t, o, h, lo, p, v in c["BTC"]]
        self.assertEqual(self.measure({"BTC": kasnije}), a)                               # days after the last listed one: nobody looked for events there
        prvi = [(t, o, h * (9 if not i else 1), lo, p, v) for i, (t, o, h, lo, p, v) in enumerate(c["BTC"])]
        self.assertEqual(self.measure({"BTC": prvi}), a)                                  # the first day of trading is not a whole day
        S, d = self.S, self.fed[5]
        x = S.ranges(c["BTC"])
        mirno = set(range(d - 90, d + 90)) - {d}
        prije = S.size([d] * 20, x, mirno)
        for k in mirno:
            if not S.weekday(k) or abs(k - d) > S.NEAR:
                x[k] = 9.0
        self.assertEqual(S.size([d] * 20, x, mirno), prije)                               # weekends are quieter, so they are nobody's ordinary day here; nor is a day far away
        self.assertIsNone(S.size([d] * 19, x, mirno))

    def test_days_of_much_news(self):
        S, prvi = self.S, self.S.day("2022-01-01")
        def dan(d):
            return time.strftime("%Y%m%dT000000Z", time.gmtime(d * D))
        puno = {S.day("2023-03-01") + 29 * i for i in range(48)}
        c = [{"date": dan(d), "value": 900 if d in puno else 700 if d - 1 in puno else 300 + d % 5, "norm": 300000} for d in range(prvi, S.day("2026-12-20"))]
        c.append({"date": dan(S.day("2026-12-20")), "value": 5000, "norm": 19000})        # too few articles in all that day: not read
        dani = S.much_news(c)
        self.assertTrue({d for d in puno if d < S.day("2026-12-18")} <= set(dani))
        self.assertNotIn(S.day("2026-12-20"), dani)
        r = self.measure({"BTC": self.candles(wild={d - 1 for d in puno}, wider=2)}, c)["puno"]
        self.assertEqual((r["provjera"], r["n"], r["prije"]["v"]), (4, 48, "potvrdeno"))                                  # the move came the day before
        self.assertEqual((r["prije"]["n"], r["prije"]["vise"]), (47, 47))                  # one Sunday has only 19 ordinary days near the end of the window: not a case
        self.assertLess(r["poslije"]["vise"], r["poslije"]["n"])

    def test_a_whole_run_and_a_half_answer(self):
        """By hand, through the shared reader: what the exchange fills in from elsewhere never gets in, and nothing is written when it does not answer to the end."""
        import urllib.error
        from makrosit import hlsvijece as L
        S, pitano = self.S, []
        def net(body, pada=None):
            pitano.append(body)
            if body["type"] == "meta":
                return {"universe": [{"name": n} for n in ("BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "kPEPE")]}
            c = body["req"]["coin"]
            if c == pada:
                raise urllib.error.HTTPError("x", 503, "x", None, io.BytesIO(b""))
            tudje = [{"t": (S.day("2023-01-01") + i) * D * 1000, "o": "1", "h": "9", "l": "1", "c": "1", "v": "0", "n": 0} for i in range(56)]
            return tudje + [{"t": t * 1000, "o": o, "h": h, "l": lo, "c": p, "v": "5", "n": 7} for t, o, h, lo, p, _v in self.candles()]
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            out = os.path.join(d, "v.json")
            pravi = L.Reader
            def reader(pada=None):
                return lambda folder, log=None: pravi(folder, gate=L.Gate(clock=lambda: 0.0, sleep=lambda s: None, per_min=1e9, gap=0), net=lambda b: net(b, pada), sleep=lambda s: None)
            with mock.patch.object(S.L, "Reader", reader("kPEPE")), self.assertRaises(urllib.error.HTTPError):
                S.main(["--cache", os.path.join(d, "a"), "--out", out])
            self.assertFalse(os.path.exists(out))
            with mock.patch.object(S.L, "Reader", reader()):
                S.main(["--cache", os.path.join(d, "b"), "--out", out])
            with open(out, encoding="utf-8") as f:
                r = json.load(f)
        self.assertEqual(r["valute"]["PEPE"]["fed"]["n"], 31)
        self.assertEqual(r["valute"]["BTC"]["fed"]["obican"], 3.0)
        self.assertNotIn("candle", json.dumps(r["valute"]))
        self.assertEqual({b["type"] for b in pitano}, {"meta", "candleSnapshot"})
        self.assertEqual({b["req"]["interval"] for b in pitano if "req" in b}, {"1d"})


class Public(Base):
    def test_landing_is_unchanged_while_the_switch_is_off(self):
        from ui import naslovnica as N
        for lang, words in (("hr", "MemeSonar prati i cijelo kripto tržište"), ("en", "MemeSonar also follows the whole crypto market")):
            off = N.page_html(lang=lang)
            self.assertNotIn(words, off)
            with mock.patch.dict(os.environ, {"TRZISTE_NASLOVNICA": "1"}):
                block, on = N.trziste_uz(lang), N.page_html(lang=lang)
            self.assertIn(words, block)
            self.assertIn("/prijava", block)                    # what the text names is in the app, not on the public macro page
            self.assertNotIn(N.P_MACRO[lang], block)
            with mock.patch.dict(os.environ, {"TRZISTE_NASLOVNICA": "1"}):
                self.assertIn("/trziste", N.trziste_uz(lang, True))
            self.assertEqual(on.replace(block, ""), off)
            self.assertLess(on.index("id=proizvodi"), on.index("id=cijelo-trziste"))
            self.assertLess(on.index("id=cijelo-trziste"), on.index("id=kako"))

    def test_pricing_names_the_free_ecb_site(self):
        from ui import cijene
        self.assertIn("Objave ECB-a koje prikazujemo besplatne su i na ecb.europa.eu.", cijene.page("hr", data={}))
        self.assertIn("The ECB announcements we show are also free at ecb.europa.eu.", cijene.page("en", data={}))

    def test_nothing_that_trades_reads_it(self):
        allowed = {"ui/makro_top30.py", os.path.join("makrosit", "collect.py"), os.path.join("makrosit", "vijesti.py"), "run_makro.py",
                   os.path.join("ui", "vijestistr.py"), os.path.join("scripts", "seed_vijesti_povijest.py"),        # 28.12.: the measurement, run by hand
                   os.path.join("ui", "danas.py")}        # 28.12.: the new first screen shows the next official date
        found = set()
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__", ".git", "node_modules")]
            for f in files:
                if f.endswith(".py"):
                    p = os.path.join(base, f)
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        s = fh.read()
                    if re.search(r"makrosit\.vijesti|from makrosit import [^\n]*\bvijesti\b|\bvi_n\b", s):
                        found.add(os.path.relpath(p, ROOT))
        self.assertEqual(found, allowed)


if __name__ == "__main__":
    unittest.main()
