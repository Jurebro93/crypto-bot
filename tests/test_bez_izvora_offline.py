"""26.12. (vlasnik: „Ne treba niko znati izvor”; „Ovakvi tekstovi su potpuno nepotrebni”): no page a signed-in user opens
names our data suppliers, says what is free or paid, or shows the name of a setting.

Three nets, each for what the others miss:
  Stranice  every page a basic user can open (and the friend's five), built from the seeded databases of scripts/seed_*.py
            in a process of its own (the modules take their database paths from DATA_DIR at import)
  Pogledi   the parts of /trziste that are drawn from the macro page's fixture, in both languages
  Kod       the text in the code of those pages: a sentence that shows only with data no fixture has

Not covered on purpose: the pages of the owner and of the admins (league/roles.PAGES), and the public pages, which keep
their sources. Run alone: python3 -m tests.test_bez_izvora_offline gradi DIR  (writes DIR/stranice.json)."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect, top30  # noqa: E402
from tests import test_spoji_trziste_offline as TS, test_zapis_stranice_offline as Z  # noqa: E402
from ui import btcminuta, makrosit, trzisteapp  # noqa: E402

# suppliers, prices, credits, and the names of settings, databases and files
ZABRANA = re.compile(
    r"(?i:besplatn\w*|free data|helius\w*|twitterapi\w*|\bapify\w*|gecko ?terminal\w*|birdeye\w*|defillama\w*|pumpportal\w*|dexscreener pool|pool (?:ili|or) jupiter|"
    r"solana ?tracker\w*|\bkredit\w*|\bfred\b)|\bIzvori?\b[^.:]{0,20}:|\bSources?\b[^.:]{0,25}:|\bPročitano s:|\bRead from:|"
    r"(?<!@)\b[A-Z][A-Z0-9]{2,}_[A-Z][A-Z0-9_]+\b|\b\w+\.(?:db|py|json)\b(?!\()|\bprekidač \w+_\w+|\bfokus_midcap\b|\bpravi_novac_\w+")

# what may stay, and why: (page or module, the words with their neighbours)
IZNIMKE = (
    ("*", "GMGN-u, Birdeyeu, Solscanu", "which sites the icons next to a token's name open"),
    ("*", "Otvori na: Birdeye", "the button that opens Birdeye for the reader"),
    ("*", "· Birdeye ·", "the same button among the links of a token's page"),
    ("*", "GMGN Birdeye Solscan", "the same buttons in the box of a token"),
    ("*", "Besplatan alat (npr. RugCheck)", "a general term the public glossary shares; the tool is the subject"),
    ("*", "Besplatni račun.", "the plan of the reader's own account"),
    ("*", "Besplatna provjera influencera", "the name of our own free tool"),
    ("*", "tokena dobio besplatno (insider?)", "a wallet that got tokens for nothing: what the row is about"),
    ("*", "tokena dobivenih besplatno", "the same share on a wallet's page"),
    ("*", "Besplatno i na stranici ECB-a.", "a term of the ECB next to its announcements"),
    ("/nas-token/strategija", "PumpPortal: kreiranje tokena", "a link of the reading list on how a token is made"),
    ("ui/kol.py", "Solana Tracker", "the public leaderboard that lists the wallet: the evidence of a possible link (27.11.)"),
)

LJUDI = ("/pregled", "/tokens?t=raspon", "/tokens?t=najveci", "/tokens?t=skok", "/tokens?t=novi", "/trziste", "/trziste?v=top30",
         "/trziste?v=makro", "/trziste?v=vijesti", "/market", "/wallets", "/kol", "/kol/analize", "/kol-makro", "/telegram-kanali",
         "/provjera-ruga", "/bnb", "/bnb/tokeni", "/bnb/tokeni?v=pumpe", "/ocjena-kvalitete", "/pojmovnik", "/vodic", "/racun",
         "/trazi", "/novo", "/osobe", "/api", "/postavke", "/upozorenja", "/obavijesti")
PRIJATELJI = ("/trziste?v=analiza", "/dugorocno", "/strategije", "/ekipe", "/izvjestaj", "/nas-token", "/nas-token/strategija")


def tekst(html):
    """What a reader sees or hears: the words of the page, its tooltips and labels."""
    html = re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", html)
    natpisi = re.findall(r'(?:title|aria-label|placeholder|data-tip|alt)="([^"]*)"', html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html) + " ¦ " + " ¦ ".join(natpisi))


def nalazi(gdje, text):
    out = []
    for m in ZABRANA.finditer(text):
        # the prices of making and advertising the reader's own token are the subject there; only the price words pass
        if gdje.startswith("/nas-token") and m[0].lower().startswith("besplatn"):
            continue
        oko = text[max(0, m.start() - 90):m.end() + 90]
        if not any(g in ("*", gdje) and rijeci in oko for g, rijeci, _zasto in IZNIMKE):
            out.append(f"{gdje}: …{oko}…")
    return out


def gradi(d):
    """Seed every database into d (which is DATA_DIR) and write what each role gets of every page."""
    import sqlite3
    import time
    import urllib.request

    def mreza(*_a, **_k):
        raise OSError("no network in this test")
    urllib.request.urlopen = mreza
    from scripts import seed_novcanici as SN, seed_ocjena as SO, seed_pregled as SP, seed_tkotrguje as ST
    os.environ.update({**SO.okolina(d), **ST.okolina(d), **SP.env(SP.paths_in(d))})      # before any module reads them
    now = int(time.time())
    mints = SO.seed(d)
    SO.seed2(d)
    from kvaliteta import ocjena
    ocjena.prolaz()
    ST.jupiter(now, {m: 0.2 for m in list(mints.values())[:5]})
    SN.seed(SN.paths_in(d))
    SP.seed(SP.paths_in(d))
    # what the seeds leave out: the accounts behind the calls and the token of a BNB pump
    for baza, sql in (("kol", "INSERT OR REPLACE INTO kols (handle, name, followers, score, stats) SELECT DISTINCT handle, handle, 25000, 61, "
                              "'{}' FROM calls"),
                      ("bnb", "INSERT OR REPLACE INTO bnb_tokens (chain, token, symbol, name, mcap, liq, vol24, seen_ts, meme) "
                              f"SELECT DISTINCT 'bsc', token, 'CAKEDOG', 'Cake Dog', 42e6, 1.5e6, 3.2e6, {now}, 1 FROM bnb_events")):
        with sqlite3.connect(os.path.join(d, baza + ".db")) as con:
            con.execute(sql)
    import run_ui
    from ui import admstrip
    from ui import html as H
    from ui import centar, evidence, javniapistr, nastoken, osobe, settings, upozorenja
    from ourtoken import treasury
    treasury.address = lambda: "So11111111111111111111111111111111111111112"          # a vault that cannot be read
    # answered by run_ui.do_GET itself, for one player, not by route()
    SAMI = {"/osobe": lambda q: osobe.page(q, "Ana"), "/api": lambda q: javniapistr.docs_page(),
            "/postavke": lambda q: settings.page(q, "Ana", "member", "hr"), "/upozorenja": lambda q: upozorenja.page("Ana"),
            "/obavijesti": lambda q: centar.page("Ana", q),
            "/nas-token": lambda q: nastoken.page(q, "Ana"), "/nas-token/strategija": lambda q: nastoken.strategy_page(q, "Ana")}
    out = {"osnovni": {}, "prijatelj": {}}
    def jedan(baza, sql):
        con = sqlite3.connect(os.path.join(d, baza + ".db"))
        try:
            return [x for x, in con.execute(sql)]
        finally:
            con.close()
    sve = [("osnovni", p) for p in LJUDI] + [("prijatelj", p) for p in PRIJATELJI]
    sve += [("osnovni", f"/token/{m}") for m in list(mints.values())[:3]]
    for w in jedan("wallets", "SELECT wallet FROM wallets WHERE scored_at IS NOT NULL LIMIT 1"):
        sve += [("osnovni", f"/wallet/{w}"), ("osnovni", f"/wallet/{w}?v=brojke"), ("osnovni", f"/wallet/{w}?v=pozicije")]
    for h in jedan("kol", "SELECT handle FROM calls GROUP BY handle ORDER BY COUNT(*) DESC LIMIT 2"):
        sve += [("osnovni", f"/kol/{h}"), ("osnovni", f"/kol/{h}/vise"), ("osnovni", f"/kol/{h}/pozivi")]
    bnb = jedan("bnb", "SELECT token FROM bnb_events LIMIT 1")[0]
    sve += [("osnovni", f"/bnb/token/{bnb}")]
    for uloga, view in sve:
        path, _q, query = view.partition("?")
        qs = dict(x.split("=", 1) for x in query.split("&") if x)
        res = SAMI[path](qs) if path in SAMI else run_ui.route(path, qs)
        if res is None:
            raise SystemExit(f"{view}: no such page")
        page = H.page(res[0], res[1], path)
        if uloga == "osnovni":
            page = admstrip.strip(page, "pri-only")
        page = admstrip.strip(admstrip.strip(page, "adm-only"), "own-only")
        out[uloga][view] = page
    for m in list(mints.values())[:3]:                                 # the box behind "dokazi" (/api/evidence/<mint>)
        out["osnovni"][f"/api/evidence/{m}"] = admstrip.strip(evidence.fragment(m), "adm-only")
    with open(os.path.join(d, "stranice.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


class Stranice(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        env = {k: v for k, v in os.environ.items() if not re.search(r"_(DB|KEY|TOKEN)$", k)}
        r = subprocess.run([sys.executable, "-m", "tests.test_bez_izvora_offline", "gradi", cls.d], cwd=ROOT, text=True,
                           env=dict(env, DATA_DIR=cls.d), capture_output=True, timeout=300)
        if r.returncode:
            raise AssertionError(r.stderr[-3000:])
        with open(os.path.join(cls.d, "stranice.json"), encoding="utf-8") as f:
            cls.str = json.load(f)

    def test_the_list_is_the_app(self):
        """Every address of the overview behind the button "Izbornik" is opened here, so a new page cannot be forgotten."""
        from league import roles
        from ui import html as H
        ima = {v.partition("?")[0] for ps in self.str.values() for v in ps}
        for _g, ls in H.PREGLED_SVEGA:
            for href, _n in ls:
                self.assertIn(re.split(r"[?#]", href)[0], ima)
        for v in self.str["osnovni"]:
            self.assertIsNone(roles.deny_get(v.partition("?")[0], "osnovni"), v)
        self.assertGreater(len(tekst(self.str["osnovni"]["/bnb"])), 2000)              # with data, not the empty page
        self.assertGreater(len(tekst(self.str["osnovni"]["/tokens?t=najveci"])), 9000)
        for v, html in self.str["osnovni"].items():
            for x in ("Nema poziva od ovog računa", "Ovog novčanika nema u registru", "Ovaj token još nije u našem", "Greška"):
                self.assertNotIn(x, tekst(html), v)

    def test_no_supplier_price_or_setting(self):
        lose = []
        for ps in self.str.values():
            for v, html in ps.items():
                lose += dict.fromkeys(nalazi(v.partition("?")[0], tekst(html)))
        self.assertEqual(lose, [])

    def test_a_licence_credit_stands_once_on_a_page(self):
        """The CoinGecko and alternative.me credits stay until the owner decides (CLAUDE.md, 26.12.), once a page and language."""
        for ps in self.str.values():
            for v, html in ps.items():
                hr = re.sub(r'(?s)<div class="ms ms-app-en".*?(?=<style>)|<div class="?bnd-en.*?</div>', "", html)
                self.assertLessEqual(hr.count("Data by CoinGecko API"), 1, v)
                self.assertLessEqual(tekst(hr).count("alternative.me"), 1, v)


class Izvjestaj(unittest.TestCase):
    """/izvjestaj/raw/<day>: the saved e-mail, which only an admin reads whole."""

    def test_a_friend_reads_it_without_costs_and_suppliers(self):
        from report import dnevni, mail
        from tests import test_dnevni_izvjestaj_offline as D
        from ui import reportpage
        p = D.Page("test_sections_with_the_data")
        p.setUp()
        self.addCleanup(p.tearDown)
        data = p._data({"sent_ts": D.NOW - 86400})
        data["midcap"] = {"troskovi": {"coingecko": {"kljuc": 1}, "twitterapi": {"usd": 1}, "apify": {"usd_bot": 1},
                                       "pumpportal": {"tradeova": 3}, "helius": {"krediti_bot": 5}}}
        data["spend"] = [{"title": "Helius", "detail": "x"}]
        data["dnevni"]["trosak_upozorenja"] = ["Apify 28 $"]
        data["dnevni"]["novcanici"] = {"n_all": 3, "n_conf": 1, "new_conf": 0, "new_groups": 0, "confirmed": [],
                                       "last_run": {"ts": D.NOW, "kind": "pass", "credits": 500}}
        data["dnevni"]["bnb"]["mjera"] = {"bnb_kandidat": {"signals": 4, "measured": 2}}
        data["dnevni"]["novo"]["novosti"].append({"datum": "2026-12-03", "naslov": "Staro", "tekst": "cijena (DexScreener) s Apifyja"})
        data["dnevni"]["novo"]["prs"].append({"ts": D.NOW, "pr": "1", "title": "X preko Apifyja"})
        cijeli = mail.ascii_html(dnevni.render(data, None, "pravila"))
        with open(os.path.join(p.tmp.name, "report-2026-11-30.html"), "w", encoding="ascii") as f:
            f.write(cijeli)
        with mock.patch.object(reportpage, "OUT", p.tmp.name):
            self.assertEqual(reportpage.raw("2026-11-30", admin=True).decode("ascii"), cijeli)
            out = reportpage.raw("2026-11-30").decode("ascii")
        self.assertTrue(out.isascii())
        for tag in ("table", "tr", "td", "div", "ul", "p"):                            # what is cut is cut whole
            self.assertEqual(len(re.findall(rf"<{tag}\b", out)), out.count(f"</{tag}>"), tag)
        t = tekst(unescape(out))
        self.assertEqual(nalazi("/izvjestaj", t), [])
        for w in ("po izvoru", "Hitno", "Trošak", "Server", "Osvježeni podaci", "baz", "commit", "Apify"):
            self.assertNotIn(w, t)
        for w in ("Ukratko", "Nova stranica BNB", "CAKEDOG", "Skupina ukupno 3, potvrđenih 1", "Izvor Signala Izmjereno", "#231"):
            self.assertIn(w, t)


class Pogledi(TS.MakroData):
    """The shared blocks of the macro page: the application's copy without a source, the public one with every word."""

    def setUp(self):
        super().setUp()
        d = self.makro()
        self.data = {"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:]}

    def copies(self, html):
        """{lang: that language's copy}."""
        a, b = html.index('<div class="ms ms-app-hr"'), html.index('<div class="ms ms-app-en"')
        return {"hr": html[a:b], "en": html[b:html.index(f"<style>{makrosit.CSS}", b)]}

    def clean(self, html, credits):
        for lang, x in self.copies(html).items():
            t = tekst(x) + " " + " ".join(re.findall(r"(?s)<script[^>]*>(.*?)</script>", x))
            self.assertEqual(nalazi("/trziste", t), [], lang)
            for w in ("(CoinGecko)", "Federal Reserve", "Podaci kasne", "podaci kasne"):
                self.assertNotIn(w, t, lang)
            self.assertEqual(x.count("Data by CoinGecko API"), credits, lang)
            if credits:
                self.assertTrue(x.rstrip().endswith("</a></p></div>"), lang)          # at the foot

    def test_makro(self):
        self.clean(trzisteapp.makro(self.data), 1)

    def test_order_walls_say_no_reading_place(self):
        html = trzisteapp.makro(self.data)
        for lang, w in (("hr", "Pročitano s: "), ("en", "Read from: ")):
            self.assertIn(w + "Binance", makrosit.body_html(lang, self.data["M"], *self.data[lang]))       # the public page's
            self.assertNotIn(w, html)

    def test_sada(self):
        self.clean(makrosit.app_block(dict(self.data, mkt=None, lt=None)), 0)

    def test_top30(self):
        from tests import test_top30_offline as T
        with mock.patch.object(collect, "ro", return_value=mock.MagicMock()), \
                mock.patch.object(top30, "stored", return_value=T.Page.state(None, [0.1] * 12)):
            self.clean(trzisteapp.top30(T.NOW), 1)

    def test_the_public_page_keeps_its_sources(self):
        for lang, w in (("hr", "Izvori: "), ("en", "Sources: ")):
            html = makrosit.body_html(lang, self.data["M"], *self.data[lang])
            self.assertIn(w + "Binance, Bybit, OKX, Hyperliquid", html)
            self.assertIn("Federal Reserve", html)
            self.assertGreater(html.count("Data by CoinGecko API"), 1)
        for lang in ("hr", "en"):                                                    # each block prints its line only there
            self.assertIn(btcminuta.T[lang]["src"], btcminuta.how_html(btcminuta.T[lang]))
            self.assertEqual(nalazi("/pregled", btcminuta.how_html(btcminuta.T[lang], True)), [])


class Token(Z.Base):
    """The token page of a tracked coin: its sections are shared with the public coin page."""

    def test_page(self):
        self.put(Z.A, Z.troll_like())
        self.refresh()
        app = tekst(self.app(Z.A))
        self.assertEqual(nalazi("/token", app), [])
        for w in ("broji ", "podatak Jupitera", "(RugCheck)", "javna lista", "Izvor "):
            self.assertNotIn(w, app)
        self.assertIn("Status po burzama Osvježava se svaki dan. Burza Status Binance listan OKX nije listan", app)
        self.assertEqual(self.app(Z.A).count("Data by CoinGecko API"), 1)
        slug = self.page_row(Z.A)["slug"]
        javna = tekst(self.pages(slug)["hr"])                                          # there every word stays
        for w in ("Top 10 novčanika (RugCheck)", "Iz javnih lista tržišta samih burzi i CoinGecka", "javna lista burze Binance",
                  "podaci: DexScreener, GeckoTerminal, RugCheck, Jupiter"):
            self.assertIn(w, javna)


class Kod(unittest.TestCase):
    maxDiff = None
    """The words in the code of the pages: every string of a module that builds a page for a basic user or a friend."""
    # not read, and why
    JAVNO = {"apjavno", "blog", "botguides", "calcs", "cijene", "coinseo", "glossary_public", "hackathon", "hkbar", "hkpages",
             "javniapi", "landing", "marketnotes", "longtailpub", "ltcheck", "marketpub", "mcpapi", "mcpdata", "naslovnica", "paketstr", "provjeri",
             "public", "seoindex", "sitenav", "telegrampub", "tokenstranica", "tools", "toolsdata", "loginpage", "metodologija"}
    ADMIN = {"analitika", "apchart", "apgraf", "apjed", "apterm", "asistent", "assistnotes", "autopilot", "criteria", "deploypage",
             "grokauto", "grokpoz", "izvori", "kandidati", "novadmin", "novjasno", "objavestr", "pravitrade", "pumptokeni", "stanje",
             "usage", "userroles", "obavijesti", "jobs", "javniapistr", "copytrade", "league", "nastoken", "quickbuy", "data"}
    ARHIVA = {"corrpage", "corrviz", "exitspage", "izlaziizvori", "koltest", "learnpage", "learnprogress", "learnsources", "paper",
              "paperverdict", "radar", "watch"}                       # ?arhiva=1, admins only (ui/umirovljeno.py)
    # strings a reader never gets as they are: (module, words, why)
    NE_STRANICA = (("glossary", "Helius krediti", "category sustav: admins only (ui/glossarypage.ADMIN_CATS)"),
                   ("glossary", "Plaćeni podaci s blockchaina", "the same entry"),
                   ("glossary", "helius", "its aliases"), ("glossary", "Apify", "category sustav"),
                   ("glossary", "Googleov besplatni", "category sustav"),
                   ("glossary", "Kripto aplikacije koriste RPC", "public glossary; the app prints glossarypage.U_APLIKACIJI"),
                   ("html", "Helius krediti i Apify dolari", "the description of /usage, an admin's page"),
                   ("html", "Koncepti priče i use casea", "Naš token: free and paid ways to advertise, the subject"),
                   ("html", "trošak budžet krediti", "search words of /usage"),
                   ("html", "irdeye", "the link button"),
                   ("pages", "Helius kredita", "an adm-only line; the wallet's own number is left out of its page"),
                   ("bogatije", "GeckoTerminal", "the public coin page; the app's chart passes app=True"),
                   ("makrosit", "", "the public macro page; bez_izvora() cuts it for the app (class Pogledi)"),
                   ("btcminuta", "Izvori: Binance", "the public page's line; the card of the app prints src_app"),
                   ("btcminuta", "Sources: Binance", "the same"),
                   ("makro_likv", "Izvori: Binance", "the public page's line, cut by bez_izvora()"),
                   ("makro_likv", "Sources: Binance", "the same"), ("makro_odb", "Izvori: Binance", "the same"),
                   ("makro_odb", "Sources: Binance", "the same"), ("makro_signali", "Izvor: javni podaci", "the same"),
                   ("makro_signali", "Source: public data", "the same"),
                   ("reportpage", "(?i)besplatn", "the pattern of the lines a reader never gets"),
                   ("labels", "", "names of tables and settings on the admins' pages"),
                   ("i18n", "", "instructions to the translator"),
                   ("tokens", "INSERT", "SQL"))

    def test_strings(self):
        lose = []
        for f in sorted(os.listdir(os.path.join(ROOT, "ui"))):
            ime = f[:-3]
            if not f.endswith(".py") or ime.startswith("blog") or ime in self.JAVNO | self.ADMIN | self.ARHIVA:
                continue
            with open(os.path.join(ROOT, "ui", f), encoding="utf-8") as fh:
                t = ast.parse(fh.read())
            nije = {id(n.value) for n in ast.walk(t) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}   # docstrings
            for n in ast.walk(t):
                if not (isinstance(n, ast.Constant) and isinstance(n.value, str)) or id(n) in nije:
                    continue
                s = re.sub(r"(?s)/\*.*?\*/|//[^\n]*", " ", n.value)          # the comments of a script are no text of a page
                if not re.search(r"[A-Za-zčćšžđ]{2,} [A-Za-zčćšžđ(]{2,}", s) or re.search(r"\bSELECT\b|\bOVER \(|\bCREATE TABLE\b|: \Z", s):
                    continue                                          # a key, a file name, SQL or the start of a log line
                if any(m == ime and w in s for m, w, _z in self.NE_STRANICA):
                    continue
                lose += [f"{n.lineno} {x}" for x in nalazi(f"ui/{f}", s)]
        self.assertEqual(lose, [])


class Tekstovi(unittest.TestCase):
    def test_the_owner_s_sentence_is_gone_everywhere(self):
        from ui import makro_top30
        for lang, rijeci in (("hr", ("besplatn", "Nisu u tablici")), ("en", ("free data", "Not in the table"))):
            for w in rijeci:
                self.assertNotIn(w, repr(makro_top30.TX[lang]))

    def test_stored_reasons_lose_the_service(self):
        from ui.labels import bez_sluzbe
        for a, b in (("RugCheck ga je označio kao rugan", "označen je kao rugan"), ("RugCheck ga vodi kao rugan", "označen je kao rugan"),
                     ("RugCheck upozorava: Low liquidity", "upozorenje: Low liquidity"),
                     ("RugCheck insajderska mreža drži 12%", "insajderska mreža drži 12%"),
                     ("Jupiter nije odgovorio", "trenutno nema podatka"), ("top 10 holdera drži 21%", "top 10 holdera drži 21%"), (None, "")):
            self.assertEqual(bez_sluzbe(a), b)

    def test_api_keeps_its_public_words(self):
        from ui import glossary as G, glossarypage
        self.assertIn("npr. Helius", G.get("api")["long"])                      # /hr/rjecnik prints this one, unchanged
        for full in (True, False):
            self.assertEqual(nalazi("x", tekst(glossarypage.fragment("api", full=full))), [])


if __name__ == "__main__" and sys.argv[1:2] == ["gradi"]:
    gradi(sys.argv[2])
    sys.exit(0)
if __name__ == "__main__":
    unittest.main()
