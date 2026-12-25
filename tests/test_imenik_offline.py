"""Names and icons of tokens on the wallet pages (imenik/, 25.12.): what is kept of a stranger's name, the copy of a known
coin, what the background step asks and when it stays quiet, the icon store's safety, and that nothing else reads it."""
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from imenik import citaj, posao  # noqa: E402
from tests import test_novcanik_stranica_offline as NS  # noqa: E402
from ui import i18n, novgraf, pages, skokpodaci, tokenicons  # noqa: E402

NOW = NS.NOW
D = 86400
A58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def mint(i):
    return "Mint" + A58[i // 58] + A58[i % 58] + "1" * 34 + "pump"


def png(color=(200, 30, 60)):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (300, 200), color).save(b, "PNG")
    return b.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = os.path.join(self.tmp, "imena.db")
        self.sat = NOW
        for p in (mock.patch.dict(os.environ, {"IMENA_DB": self.db, "ICON_CACHE_DIR": os.path.join(self.tmp, "t")}),
                  mock.patch.dict(tokenicons._size, {"bytes": None, "writes": 0}),
                  mock.patch.object(citaj, "poznati", return_value={"bonk": {"PRAVI"}, "soi": set()}),
                  mock.patch("socket.create_connection", side_effect=AssertionError("network"))):
            p.start()
            self.addCleanup(p.stop)
        self.con = citaj.connect()
        self.addCleanup(self.con.close)

    def red(self, m):
        self.con.row_factory = sqlite3.Row
        r = self.con.execute("SELECT * FROM tokeni WHERE mint=?", (m,)).fetchone()
        self.con.row_factory = None
        return dict(r) if r else None

    def dodaj(self, ms, **kw):
        for i, m in enumerate(ms):
            self.con.execute("INSERT INTO tokeni (mint, prio, vidjeno) VALUES (?,0,?)", (m, NOW - i))
            for k, v in kw.items():
                self.con.execute(f"UPDATE tokeni SET {k}=? WHERE mint=?", (v, m))
        self.con.commit()

    def pitaj(self, dohvat, now=NOW, zdravlje=lambda now: 0):
        self.spavao = []
        with mock.patch.object(posao, "zdravlje_kaze", side_effect=zdravlje):
            return posao.pitaj(self.con, now, dohvat, sat=lambda: self.sat, spavaj=self.spavaj)

    def spavaj(self, s):
        self.spavao.append(s)
        self.sat += s


class Imena(unittest.TestCase):
    def test_ordinary_names_stay(self):
        for x in ("WIF", "Dr. Pepe", "ai16z", "上海", "🐸", "67", "Peanut the Squirrel", "ČIČAK"):
            self.assertEqual(citaj.ocisti(x, 32), x)
        self.assertEqual(citaj.ocisti(" $WIF\n"), "WIF")

    def test_invisible_and_control_signs_go(self):
        self.assertEqual(citaj.ocisti("B\u200bO\u202eN\x00K\ufeff"), "BONK")
        self.assertEqual(citaj.ocisti("Z\u0338\u0322a\u0337lgo"), "Zalgo")
        for x in ("\u3164", "\u2800\u2800", "\u200b", "", None, "\u202e", "...", "!!"):
            self.assertIsNone(citaj.ocisti(x), repr(x))

    def test_length(self):
        s = citaj.ocisti("Ab cd " * 50)
        self.assertLessEqual(len(s), citaj.SIMBOL_MAX)
        self.assertTrue(s.endswith("…"))

    def test_links_amounts_addresses_and_our_words_are_refused(self):
        for x in ("pump.fun", "https://x", "visit free . com", "t.me/abc", "@scam", "www evil", "+12,5 SOL", "-3 %", "100 $",
                  "99zd…pump", "99zd...pump", NS.RICH, "MemeSonar", "Meme S0nar", "МemeSonar", "Verified", "VERIFlED",
                  "Provjereno", "Ostali tokeni", "otvoreno", "Admin", "$ admin", "Rezultat"):
            self.assertIsNone(citaj.ocisti(x, 32), x)

    def test_one_spelling(self):
        self.assertEqual(len({citaj.kljuc(x) for x in ("BONK", "b0nk", "$Bonk", "ВОNК", "B O N K", "ＢＯＮＫ")}), 1)


class Kopije(Base):
    def test_a_known_symbol_on_another_address_stays_an_address(self):
        self.dodaj(["PRAVI", "LAZNI", "CIRILICA"], stanje="ima", simbol="BONK")
        self.con.execute("UPDATE tokeni SET simbol='ВОNК' WHERE mint='CIRILICA'")
        self.con.execute("UPDATE tokeni SET potvrden=1 WHERE mint='LAZNI'")     # verified or not: it is not that coin
        self.dodaj(["SOL1"], stanje="ima", simbol="SOL")
        self.dodaj(["SOL2"], stanje="ima", simbol="SOL", potvrden=1)
        self.dodaj(["NOVI"], stanje="ima", simbol="FWOG")
        self.assertEqual(citaj.simboli(["PRAVI", "LAZNI", "CIRILICA", "SOL1", "SOL2", "NOVI", "NEMA"]),
                         {"PRAVI": "BONK", "SOL2": "SOL", "NOVI": "FWOG"})

    def test_known_coins_come_from_our_lists(self):
        from ui import coins, midcaplist
        pub, mid = os.path.join(self.tmp, "p.db"), os.path.join(self.tmp, "m.db")
        for path, t, extra in ((pub, "coins", ""), (mid, "tokens", ", member INTEGER")):
            c = sqlite3.connect(path)
            c.execute(f"CREATE TABLE {t} (mint TEXT, symbol TEXT{extra})")
            c.execute(f"INSERT INTO {t} VALUES ('{t}1', '$Pop'{', 1' if extra else ''})")
            c.commit()
            c.close()
        with mock.patch.object(coins, "DB", pub), mock.patch.object(midcaplist, "paths", return_value={"midcap": mid}):
            z = citaj._procitaj_poznate()
        self.assertEqual(z["pop"], {"coins1", "tokens1"})
        self.assertEqual(z[citaj.kljuc("USDC")], set())

    def test_a_missing_or_broken_file_is_no_name(self):
        self.assertEqual(citaj.simboli(["x"], path=os.path.join(self.tmp, "none.db")), {})
        with open(os.path.join(self.tmp, "bad.db"), "w") as f:
            f.write("not a database " * 100)
        self.assertEqual(citaj.simboli(["x"], path=os.path.join(self.tmp, "bad.db")), {})
        self.assertEqual(citaj.simboli([]), {})


class Popisi(Base):
    def test_the_lists_name_a_token_only_when_they_have_no_name_of_their_own(self):
        from ui import novkartice, pregledsvjeze
        a, b = mint(1), mint(2)
        self.dodaj([a, b], stanje="ima", simbol="FWOG<")
        zivo = lambda m, s: {"mint": m, "symbol": s, "last_ts": NOW, "mcap": 3e6}  # noqa: E731
        with mock.patch.object(pregledsvjeze, "_buy_reason", return_value="x"), \
                mock.patch.object(pregledsvjeze, "_mcap_cell", return_value="x"):
            html = pregledsvjeze.upravo_html([zivo(a, None), zivo(b, "SVOJE")], NOW)
        self.assertIn(">FWOG&lt;</span>", html)
        self.assertIn(">SVOJE</span>", html)
        self.assertEqual(html.count("FWOG"), 2)                                 # the text and its description
        opis, ime = novkartice._ime(a, "FWOG<")
        self.assertEqual(ime, "FWOG&lt;")
        self.assertIn("data-ime title=\"FWOG&lt; · Mint…pump\"", opis)


class Jupiter(Base):
    def test_batches_names_and_the_unknown(self):
        ms = [mint(i) for i in range(150)]
        self.dodaj(ms)
        upiti = []

        def dohvat(skup):
            upiti.append(skup)
            return [{"id": m, "symbol": "T" + str(ms.index(m)) + "x", "name": "<b>Name</b>", "icon": "http://img.example/a.png"}
                    for m in skup if ms.index(m) % 2] + [{"id": "tuđi", "symbol": "X"}, "smeće"], 3
        r = self.pitaj(dohvat)
        self.assertEqual([len(u) for u in upiti], [100, 50])
        self.assertEqual(upiti[0][0], ms[0])                                   # the newest trade first
        self.assertEqual((r["zahtjeva"], r["ima"], r["nema"], r["stao"]), (2, 75, 75, None))
        self.assertEqual(self.spavao, [posao.RAZMAK_S])
        x = self.red(ms[1])
        self.assertEqual((x["stanje"], x["simbol"], x["ime"], x["ikona"], x["ts"]),
                         ("ima", "T1x", "<b>Name</b>", "https://img.example/a.png", NOW))
        self.assertIsNone(self.red("tuđi"))
        # the unknown are remembered and asked again ever more rarely
        self.assertEqual(self.pitaj(dohvat, NOW + 3600)["zahtjeva"], 0)
        x = self.red(ms[0])
        self.assertEqual((x["stanje"], x["sljedece"]), ("nema", NOW + D))
        self.assertEqual(self.pitaj(lambda s: ([], 4), NOW + D)["nema"], 75)
        self.assertEqual(self.red(ms[0])["sljedece"], NOW + 8 * D)

    def test_a_refused_symbol_falls_back_to_the_name_or_to_nothing(self):
        self.dodaj([mint(1), mint(2)])
        self.pitaj(lambda s: ([{"id": mint(1), "symbol": "evil.com", "name": "Frog"},
                               {"id": mint(2), "symbol": "Verified", "name": "MemeSonar", "icon": "javascript:alert(1)"}], 4))
        self.assertEqual(citaj.simboli([mint(1), mint(2)]), {mint(1): "Frog"})
        self.assertIsNone(self.red(mint(2))["ikona"])

    def test_429_pauses_and_the_pause_doubles(self):
        self.dodaj([mint(1)])

        def odbij(_s):
            raise posao.Stani("429", posao.PAUZA_S)
        self.assertEqual(self.pitaj(odbij)["zahtjeva"], 1)
        nikad = mock.Mock(side_effect=AssertionError("asked during the pause"))
        self.assertEqual(self.pitaj(nikad, NOW + posao.PAUZA_S - 1)["zahtjeva"], 0)
        t = NOW + posao.PAUZA_S
        self.pitaj(odbij, t)
        self.assertEqual(self.pitaj(nikad, t + 2 * posao.PAUZA_S - 1)["zahtjeva"], 0)
        self.assertEqual(self.pitaj(lambda s: ([], 4), t + 2 * posao.PAUZA_S)["zahtjeva"], 1)
        self.assertEqual(posao._kv(self.con, "pauza_n"), 0)
        self.assertEqual(self.red(mint(1))["stanje"], "nema")

    def test_the_real_request_turns_429_into_a_pause(self):
        def e(code, h):
            return urllib.error.HTTPError("u", code, "x", h, None)
        with mock.patch("urllib.request.urlopen", side_effect=e(429, {"Retry-After": "7200"})):
            with self.assertRaises(posao.Stani) as c:
                posao._jupiter(["a"])
        self.assertEqual(c.exception.pauza, 7200)
        with mock.patch("urllib.request.urlopen", side_effect=e(503, {})), self.assertRaises(posao.Stani) as c:
            posao._jupiter(["a"])
        self.assertEqual(c.exception.pauza, 0)

    def test_an_unanswered_request_changes_no_row(self):
        self.dodaj([mint(1)])

        def pao(_s):
            raise posao.Stani("down")
        self.assertEqual(self.pitaj(pao)["stao"], "down")
        self.assertEqual(self.red(mint(1))["stanje"], "ceka")

    def test_caps_a_pass_a_day_and_near_the_limit(self):
        self.dodaj([mint(i) for i in range(900)])
        prazno = lambda s: ([], 4)  # noqa: E731
        self.assertEqual(self.pitaj(prazno)["zahtjeva"], posao.ZAHTJEVA)
        self.assertEqual(self.pitaj(lambda s: ([], 1))["zahtjeva"], 1)
        with mock.patch.object(posao, "ZAHTJEVA_DAN", posao.ZAHTJEVA + 2):
            self.assertEqual(self.pitaj(prazno)["zahtjeva"], 1)
            self.assertEqual(self.pitaj(prazno)["zahtjeva"], 0)
            self.assertGreater(self.pitaj(prazno, NOW + D)["zahtjeva"], 0)     # the next day

    def test_the_health_check_goes_first(self):
        path = os.path.join(self.tmp, "midcap.db")
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE zdravlje_kv (k TEXT PRIMARY KEY, v INTEGER)")

        def kaze(krug, jup):
            c.execute("INSERT OR REPLACE INTO zdravlje_kv VALUES ('krug', ?)", (NOW - krug,))
            c.execute("INSERT OR REPLACE INTO zdravlje_kv VALUES ('jupiter', ?)", (NOW - jup,))
            c.commit()
            return posao.zdravlje_kaze(NOW, path)
        self.assertEqual(kaze(200, 200), 0)                                     # answered, the next one is far
        self.assertGreater(kaze(5, 5), 0)                                       # running now
        self.assertGreater(kaze(40, 640), 0)
        self.assertIsNone(kaze(200, 800))                                       # its last round went unanswered
        self.assertGreater(kaze(580, 580), 0)                                   # due any moment
        self.assertEqual(kaze(9000, 9600), 0)                                   # the collector is not running
        c.close()
        self.assertEqual(posao.zdravlje_kaze(NOW, os.path.join(self.tmp, "none.db")), 0)
        self.dodaj([mint(1)])
        nikad = mock.Mock(side_effect=AssertionError("asked"))
        self.assertEqual(self.pitaj(nikad, zdravlje=lambda now: None)["zahtjeva"], 0)
        self.assertEqual(self.pitaj(nikad, zdravlje=lambda now: 15)["zahtjeva"], 0)      # waited, then gave way
        self.assertLessEqual(sum(self.spavao), 200)
        kaz = iter((15, 15, 0))
        self.assertEqual(self.pitaj(lambda s: ([], 4), zdravlje=lambda now: next(kaz))["zahtjeva"], 1)

    def test_the_health_check_writes_the_keys_we_read(self):
        with open(os.path.join(ROOT, "veliki", "provjera.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('_kv(con, "krug", now)', src)
        self.assertIn('_kv(con, "jupiter", now)', src)
        from veliki import provjera
        self.assertEqual(posao.KRUG_S, provjera.KRUG_S)


class Ikone(Base):
    def ikone(self, now=NOW):
        with mock.patch.object(posao, "_slobodno", return_value=self.slobodno):
            return posao.ikone(self.con, now, spavaj=lambda s: None)

    slobodno = 7e9

    def test_stores_a_webp_and_remembers_a_dead_link(self):
        self.dodaj([mint(1), mint(2)], stanje="ima", simbol="FWOG", ikona="https://img.example/a.png")
        with mock.patch.object(tokenicons, "_get", side_effect=[png(), b"<svg xmlns='http://www.w3.org/2000/svg'/>"]):
            self.assertEqual(self.ikone(), 1)
        self.assertTrue(tokenicons.na_disku(mint(1)))
        self.assertFalse(tokenicons.na_disku(mint(2)))
        body = tokenicons.cached(mint(1))[2]
        self.assertEqual((body[:4], body[8:12]), (b"RIFF", b"WEBP"))
        self.assertEqual(self.red(mint(1))["ikona_b"], len(body))
        with mock.patch.object(tokenicons, "_get", side_effect=AssertionError("asked again")):
            self.assertEqual(self.ikone(NOW + 3600), 0)
        self.assertEqual(self.red(mint(2))["ikona_sljedece"], NOW + D)

    def test_no_picture_for_a_copy_or_a_refused_name(self):
        self.dodaj([mint(1)], stanje="ima", simbol="B0NK", ikona="https://img.example/a.png")
        self.dodaj([mint(2)], stanje="ima", ikona="https://img.example/a.png")
        with mock.patch.object(tokenicons, "_get", side_effect=AssertionError("fetched")):
            self.assertEqual(self.ikone(), 0)

    def test_caps(self):
        ms = [mint(i) for i in range(60)]
        self.dodaj(ms, stanje="ima", simbol="FWOG", ikona="https://img.example/a.png")
        with mock.patch.object(tokenicons, "_get", return_value=png()):
            self.assertEqual(self.ikone(), posao.IKONA_PROLAZ)
            with mock.patch.object(posao, "IKONA_DAN", posao.IKONA_PROLAZ + 3):
                self.assertEqual(self.ikone(), 3)
                self.assertEqual(self.ikone(), 0)
            self.slobodno = 1e9                                                 # the server's disk is short
            self.assertEqual(self.ikone(NOW + D), 0)

    def test_the_store_keeps_our_share_small_and_other_icons_whole(self):
        ms = [mint(i) for i in range(12)]
        self.dodaj(ms, stanje="ima", simbol="FWOG", ikona="https://img.example/a.png")
        tokenicons.spremi(mint(50), tokenicons.to_webp(png()))                    # a public coin's icon, not ours
        tokenicons.spremi(ms[3], tokenicons.to_webp(png()))                       # already there: noted, not ours
        jedna = os.path.getsize(tokenicons._files(mint(50))[0])
        with mock.patch.object(tokenicons, "_get", return_value=png()), \
                mock.patch.object(posao, "IKONE_MB", (5 * jedna + 1) / 1e6):
            self.assertEqual(self.ikone(), 11)
        n = [m for m in ms if tokenicons.na_disku(m)]
        self.assertEqual(len(n), 6)
        self.assertIn(ms[3], n)
        self.assertTrue(tokenicons.na_disku(mint(50)))


class Sigurnost(Base):
    def test_the_connection_itself_must_be_public(self):
        """A name may answer with a public address when checked and with a private one a moment later."""
        class S:
            zatvoren = False

            def __init__(self, ip):
                self.ip = ip

            def getpeername(self):
                return (self.ip, 443)

            def close(self):
                self.zatvoren = True
        for ip in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.1", "fe80::1%eth0", "100.64.0.1"):
            s = S(ip)
            with mock.patch("socket.create_connection", return_value=s), self.assertRaises(OSError):
                tokenicons._spoji(("rebind.example", 443))
            self.assertTrue(s.zatvoren)
        with mock.patch("socket.create_connection", return_value=S("93.184.216.34")):
            self.assertIsNotNone(tokenicons._spoji(("ok.example", 443)))
        v = tokenicons._Veza("ok.example")
        with mock.patch("socket.create_connection", return_value=S("10.0.0.5")), self.assertRaises(OSError):
            v.connect()

    def test_redirects_to_private_hosts_are_refused(self):
        h = tokenicons._CheckRedirects()
        with self.assertRaises(urllib.error.HTTPError):
            h.redirect_request(mock.Mock(), None, 302, "x", {}, "https://127.0.0.1/x")
        with self.assertRaises(urllib.error.HTTPError):
            h.redirect_request(mock.Mock(), None, 302, "x", {}, "http://img.example/x")

    def odgovor(self, dijelovi):
        r = mock.MagicMock()
        r.__enter__.return_value = r
        r.status = 200
        r.read1.side_effect = list(dijelovi) + [b""]
        return mock.patch.object(tokenicons._opener, "open", return_value=r)

    def test_size_and_time_limits(self):
        with mock.patch.object(tokenicons, "_safe", return_value=True):
            with self.odgovor([b"ab", b"cd"]):
                self.assertEqual(tokenicons._get("https://x/"), b"abcd")
            with self.odgovor([b"x" * 60, b"x" * 60]):
                self.assertIsNone(tokenicons._get("https://x/", cap=100))
            with self.odgovor([b"x"] * 50), mock.patch.object(tokenicons.time, "monotonic", side_effect=range(0, 5000, 5)):
                self.assertIsNone(tokenicons._get("https://x/"))                 # a slow drip

    def test_only_picture_formats_are_decoded(self):
        from PIL import Image
        for fmt in ("EPS", "PPM", "TIFF"):
            b = io.BytesIO()
            Image.new("RGB", (8, 8)).save(b, fmt)
            self.assertIsNone(tokenicons.to_webp(b.getvalue()), fmt)
        self.assertFalse(tokenicons.spremi("../../x", b"y"))


class Stranica(NS.Base):
    """The wallet page with imena.db: names and addresses, nothing for the translator, no network."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        for p in (mock.patch.dict(os.environ, {"IMENA_DB": os.path.join(self.dir, "imena.db"),
                                               "ICON_CACHE_DIR": os.path.join(self.dir, "t")}),
                  mock.patch.object(citaj, "poznati", return_value={"bonk": {"PRAVI"}})):
            p.start()
            self.addCleanup(p.stop)
        self.ms = [f"RMint111111111111111111111111111111111{i + 111}" for i in range(42)]
        self.bez = [m for m in self.ms if m.endswith("7")]

    def upisi(self, simbol):
        con = citaj.connect()
        for m in self.bez:
            con.execute("INSERT OR REPLACE INTO tokeni (mint, simbol, stanje) VALUES (?,?,'ima')", (m, simbol))
        con.commit()
        con.close()

    def test_collects_what_the_page_shows_and_the_page_then_names_it(self):
        from ui.html import short
        html = self.render(NS.RICH) + self.render(NS.RICH, {"v": "pozicije"})
        nema = {m for m in self.bez if f"<span class=nm translate=no>{short(m)}</span>" in html}
        self.assertTrue(nema)
        from ui import data
        con = citaj.connect()
        self.addCleanup(con.close)
        none = [os.path.join(self.tmp, "none.db")]
        with mock.patch.dict(data.GROUPS, {"hype": none, "rug": none, "paper": none, "wallets": [self.path]}), \
                mock.patch.object(data, "WALLET_DB", self.path), mock.patch.dict(os.environ, {"INSAJDERI_DB": self.jumps}), \
                mock.patch.object(posao, "novcanici", return_value=[(0, NS.RICH)]), \
                mock.patch("socket.create_connection", side_effect=AssertionError("network")):
            self.assertEqual(posao.skupi(con, NOW)[0], 1)
            self.assertEqual(posao.skupi(con, NOW + 60)[0], 0)                  # not again right away
        red = {m: p for m, p in con.execute("SELECT mint, prio FROM tokeni")}
        self.assertLessEqual(nema, set(red))
        self.assertTrue(all(red[m] % 2 == 0 for m in nema))                    # without a name: before the ones without a picture
        self.assertIn(0, {red[m] for m in nema})
        self.upisi("FWOG")
        html = self.render(NS.RICH) + self.render(NS.RICH, {"v": "pozicije"})
        for m in nema:
            self.assertNotIn(f"<span class=nm translate=no>{short(m)}</span>", html)
            self.assertIn(f'title="FWOG · {short(m)}"', html)
            self.assertIn(f"<span class=ad>{short(m)}</span>", html)
        self.assertNotIn("/img/t/", html)                                       # no icon on the disk: the browser asks for none

    def test_staged_tokens_are_not_collected(self):
        with mock.patch.object(posao, "tokeni_novcanika", wraps=posao.tokeni_novcanika) as f, \
                mock.patch.object(pages, "_namjesteni", return_value={self.bez[0]}), \
                mock.patch.object(posao, "novcanici", return_value=[(0, NS.RICH)]), \
                mock.patch.object(skokpodaci, "imena", return_value={}), \
                mock.patch.dict("ui.data.GROUPS", {"wallets": [self.path]}), \
                mock.patch("ui.data.WALLET_DB", self.path), mock.patch.dict(os.environ, {"INSAJDERI_DB": self.jumps}):
            con = citaj.connect()
            posao.skupi(con, NOW)
            ms = {m for (m,) in con.execute("SELECT mint FROM tokeni")}
            con.close()
        self.assertTrue(f.called)
        self.assertTrue(ms)
        self.assertNotIn(self.bez[0], ms)

    def test_a_hostile_name_is_text_and_a_copy_stays_an_address(self):
        self.upisi('<img src=x onerror=alert(1)>"')
        html = self.render(NS.RICH) + self.render(NS.RICH, {"v": "pozicije"})
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;img src=x onerror", html)
        self.assertNotRegex(html, r'title="[^"]*onerror=alert\(1\)>')
        self.upisi("BONK")
        html = self.render(NS.RICH) + self.render(NS.RICH, {"v": "pozicije"})
        self.assertNotIn("BONK", html)

    def test_names_never_reach_the_translator(self):
        ime = "Zločesti token čita"
        self.upisi(ime)
        html = self.render(NS.RICH) + self.render(NS.RICH, {"v": "pozicije"})
        self.assertIn(ime, html)
        t = i18n.LANG.set("en")
        self.addCleanup(i18n.LANG.reset, t)
        with mock.patch.object(i18n, "_start_worker", lambda: None), mock.patch.dict(i18n._pending, clear=True):
            en = i18n.translate(html)
            self.assertFalse([k for k in i18n._pending if "Zločesti" in k or "token čita" in k])
        self.assertIn(ime, en)

    def test_the_wallet_list_and_the_registry_send_no_name(self):
        t = i18n.LANG.set("en")
        self.addCleanup(i18n.LANG.reset, t)
        o = novgraf.opis(self.bez[0], "Tuđe ime ovdje")
        with mock.patch.object(i18n, "_start_worker", lambda: None), mock.patch.dict(i18n._pending, clear=True):
            for kad, en in (("prije 3 h, još drži", "3 h ago, still holding"), ("upravo sada, još drži", "just now, still holding"),
                            ("prije 3 h, prodao prije 2 min", "3 h ago, sold 2 min ago")):
                self.assertIn(en, i18n.translate(f"<div><span>Zadnja kupnja: <span translate=no{o}><b>Tuđe ime ovdje</b></span> {kad}</span></div>"))
            self.assertIn("found through:", i18n.translate("<div>pronađen preko: <span translate=no>Tuđe ime ovdje, B</span></div>"))
            self.assertEqual(dict(i18n._pending), {})


class Mjesto(unittest.TestCase):
    def test_only_these_files_read_it(self):
        """Nothing public and nothing that trades: the app's own pages and the hourly job."""
        smiju = {"run_market.py", "ui/skokpodaci.py", "ui/novkartice.py", "ui/pregledsvjeze.py", "imenik/posao.py"}
        nadjeno = set()
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("tests", "node_modules", "output", "__pycache__")]
            for f in files:
                if f.endswith(".py"):
                    p = os.path.join(d, f)
                    with open(p, encoding="utf-8") as h:
                        src = h.read()
                    rel = os.path.relpath(p, ROOT)
                    if re.search(r"^\s*(from|import) imenik\b", src, re.M):
                        nadjeno.add(rel)
                    if re.search(r"\bimena\.db\b", src) and rel not in ("imenik/citaj.py",):
                        self.assertEqual(rel, "critic/deep.py")
        self.assertEqual(nadjeno, smiju)
        from critic import deep
        self.assertIn("imena.db", deep.DENY_DBS)

    def test_start_sh_and_the_job(self):
        with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as f:
            self.assertIn('touch "$DATA_DIR/imena.db"; ln -sfn "$DATA_DIR/imena.db" imena.db\n', f.read())
        import run_market
        with mock.patch.object(posao, "prolaz") as p:
            with mock.patch.object(run_market, "cmd_collect", side_effect=OSError("DefiLlama")), self.assertRaises(OSError):
                run_market.main(["collect"])
            self.assertEqual(p.call_count, 1)                                   # the names do not depend on the market's sources
            with mock.patch.object(run_market, "cmd_report"):
                run_market.main(["report"])
            self.assertEqual(p.call_count, 1)

    def test_a_pass_never_raises(self):
        with mock.patch.object(citaj, "connect", side_effect=sqlite3.OperationalError("locked")):
            red = []
            self.assertIsNone(posao.prolaz(NOW, log=red.append))
        self.assertIn("nije uspio", red[0])

    def test_empty_file_from_start_sh(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"IMENA_DB": os.path.join(d, "imena.db")}):
            open(os.environ["IMENA_DB"], "w").close()
            self.assertEqual(citaj.simboli(["x"]), {})
            citaj.connect().close()
            self.assertEqual(citaj.simboli(["x"]), {})

    def test_news_entry(self):
        with open(os.path.join(ROOT, "share", "novosti.json"), encoding="utf-8") as f:
            x = next(n for n in json.load(f) if n["naslov"].startswith("Novčanici: imena i ikone"))
        self.assertTrue(x["naslov_en"] and x["tekst_en"])


if __name__ == "__main__":
    unittest.main()
