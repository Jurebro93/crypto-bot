"""The tokens of the list of 20 the collector does not take (28.12., veliki/dodatni.py): they are read into a file of their own; and the proof that the
list and that file change nothing for the collector, the demo, the wide lists, the public pages and the sitemap. Offline."""
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tests.test_raspon_stranice_offline as RS  # noqa: E402   (its Base: public token pages, the sitemap and a range database)
from kvaliteta import top20  # noqa: E402
from raspon import citaj, posao, store as rstore  # noqa: E402
from tests.test_fokus_midcap_offline import NOW, pair  # noqa: E402
from tests.test_top20_offline import na_popis  # noqa: E402
from veliki import dodatni, live, midcap, store  # noqa: E402

H, D = 3600, 86400
P = {r["simbol"]: r["mint"] for r in top20.pocetak()["tokeni"]}
TRUMP, ACT, WIF, PENGU = P["TRUMP"], P["ACT"], P["WIF"], P["PENGU"]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        j = lambda n: os.path.join(self.tmp.name, n)   # noqa: E731
        env = {"DATA_DIR": self.tmp.name, **{k + "_DB": j(k.lower() + ".db") for k in ("MIDCAP", "VELIKI", "KVALITETA", "TOP20", "RASPON", "DODATNI", "RASPON_DODATNI")}}
        self.pairs = {m: [pair(m, s, liq, mc, vol=vol)] for m, s, liq, mc, vol in (
            (TRUMP, "TRUMP", 9e6, 1.1e9, 60e6), (ACT, "ACT", 900_000, 7e6, 2e6), (WIF, "WIF", 5e6, 108e6, 9e6), (PENGU, "PENGU", 6e6, 190e6, 9e6), ("DRUGI", "DRUGI", 400_000, 30e6, 1e6))}
        self.pitano, self.svijece = [], []

        def dex(mints):
            self.pitano.append(sorted(mints))
            return [p for m in mints for p in self.pairs.get(m, [])]

        def gt(pool, tf, agg, before, limit):
            self.svijece.append((pool, tf))
            step = {"minute": 900, "hour": H, "day": D}[tf]
            return [(NOW // step * step - k * step, 1.0, 1.2, 0.9, 1.0 + 0.1 * (k % 2), 5e5) for k in range(60, -1, -1)] if before > NOW else []
        for p in (mock.patch.dict(os.environ, env), mock.patch.dict(midcap.FETCH, {"dex_tokens": dex, "discover": lambda: {m: {"jup": 1} for m in self.pairs}, "rugcheck": lambda m: None},
                                                                    clear=True),
                  mock.patch.dict(store.FETCH, {"gt": gt}, clear=True), mock.patch.object(midcap, "_archived", lambda: frozenset())):
            p.start()
            self.addCleanup(p.stop)
        midcap._MEM["ts"] = 0.0

    def krug(self, now=NOW, sa=True):
        self.pitano.clear()
        self.svijece.clear()
        self.log = []
        with mock.patch.dict(midcap.FETCH, {"dodatni": 1} if sa else {}):
            return midcap.run_pass(now, log=self.log.append, force=True)

    def otisak(self, path):
        """The whole database but the counters of its own requests."""
        con = sqlite3.connect(path)
        try:
            return {t: con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() if t != "kv"}
        finally:
            con.close()

    def redovi(self, sql, args=()):
        con = sqlite3.connect(dodatni.db_path())
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()


class Odvojeno(Base):
    def test_the_collector_and_the_demo_have_what_they_had(self):
        for k in range(3):
            self.krug(NOW + 90 * k, sa=False)
        prije = self.otisak(midcap.db_path())
        demo, clanovi = live.demo_tokens(NOW + 180, path=midcap.db_path()), midcap.members(midcap.db_path())
        self.assertFalse(os.path.exists(dodatni.db_path()))
        os.remove(midcap.db_path())
        for k in range(3):
            self.krug(NOW + 90 * k)
        self.assertEqual({m for (m,) in self.redovi("SELECT mint FROM tokens WHERE member=1")}, {TRUMP, ACT})
        self.assertEqual(self.otisak(midcap.db_path()), prije)
        self.assertEqual(live.demo_tokens(NOW + 180, path=midcap.db_path()), demo)
        self.assertEqual(midcap.members(midcap.db_path()), clanovi)
        self.assertEqual({x["mint"] for x in clanovi}, {WIF, PENGU, "DRUGI"})
        self.assertFalse({TRUMP, ACT} & set(demo[0]))

    def test_a_reading_that_fails_costs_the_collector_nothing(self):
        self.krug(sa=False)
        with mock.patch.object(dodatni, "prolaz", side_effect=sqlite3.OperationalError("disk")):
            r = self.krug(NOW + 90)
        self.assertEqual(r["snaps"], 3)
        self.assertTrue(any("dodatni: OperationalError" in x for x in self.log))


class SamoEkrani(unittest.TestCase):
    """Who may read the list and its extra databases: the screens of the app, their own jobs, and nothing that trades, scores, learns or is public."""
    POPIS = {"kvaliteta/top20.py", "veliki/dodatni.py", "ui/midcaplist.py", "ui/tokens.py", "ui/pages.py", "ui/search.py", "run_sched.py", "critic/deep.py",
             "ui/danas.py"}      # 28.12.: the new first screen counts how many of the 20 rose yesterday
    LOAD20 = {"ui/midcaplist.py", "ui/tokens.py", "ui/pocetna.py", "ui/pregledsvjeze.py", "makrosit/zakljucak.py", "veliki/dodatni.py"}
    DODATNI = {"veliki/dodatni.py", "veliki/midcap.py", "kvaliteta/top20.py", "ui/midcaplist.py", "ui/tokens.py", "ui/pages.py", "ui/search.py", "ui/tokenstranica.py",
               "raspon/posao.py", "raspon/store.py", "raspon/citaj.py", "upozorenja/raspon.py", "upozorenja/likvidnost.py"}

    def test_the_repository(self):
        tko = {k: set() for k in ("popis", "load20", "dodatni", "put")}
        uzorci = {"popis": r"kvaliteta\.top20|kvaliteta import [^\n]*\btop20\b|\btop20\.db|TOP20_DB|top20_pocetak|kvaliteta/top20", "load20": r"\bload20\b",
                  "dodatni": r"veliki import [^\n]*\bdodatni\b|veliki[./]dodatni|\bdodatni\.db|DODATNI_DB|\bdodatni_path\b", "put": r"citaj\.put\("}
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output", "tests", "audit")]
            for f in fs:
                if f.endswith((".py", ".sh", ".yaml", ".yml", ".json")):
                    p = os.path.join(d, f)
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        s = fh.read()
                    for k, u in uzorci.items():
                        if re.search(u, s):
                            tko[k].add(os.path.relpath(p, ROOT).replace(os.sep, "/"))
        self.assertEqual(tko["popis"], self.POPIS)
        self.assertEqual(tko["load20"], self.LOAD20)
        self.assertEqual(tko["dodatni"], self.DODATNI)
        self.assertEqual(tko["put"], {"ui/pages.py", "ui/upozorenja.py"})

    def test_the_list_never_reads_the_score(self):
        for f in ("kvaliteta/top20.py", "veliki/dodatni.py"):
            with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
                self.assertIsNone(re.search(r"ocjena\.db|OCJENA" + r"_DB|import [^\n]*\bocjena|ocjena" + r"str|kvaliteta\.ocjena", fh.read()), f)


class JavnoIsto(RS.Base):
    """The same databases read twice: before the app has a list of 20, and with one that names other tokens and holds other numbers of the same ones."""

    def slika(self):
        from tokenstranice import podaci
        from ui import midcaplist, naslovnica, public
        public._cache.clear()
        out = {p: self.html(p) for p in ("/solana-meme-coins", "/hr/solana-meme-coini", "/coin/mida", "/hr/coin/mida", "/coin/peng", "/crypto-influencer-calls",
                                         "/hr/pozivi-kripto-influencera", "/sitemap.xml", "/robots.txt")}
        out["naslovnica"] = naslovnica.prvi_ekran(RS.NOW), naslovnica.page_html(lang="hr"), naslovnica.page_html(lang="en")
        ctx = podaci.Ctx(now=RS.NOW)
        try:
            out["javni skup"] = podaci.universe(ctx)
        finally:
            ctx.close()
        out["u rasponu"] = podaci.u_rasponu(RS.NOW)
        out["popis"] = midcaplist.load(RS.NOW)
        out["skupljač"] = midcap.members(os.environ["MIDCAP_DB"])
        out["demo"] = live.demo_tokens(RS.NOW, path=os.environ["MIDCAP_DB"])
        return out

    def test_every_wide_set_every_public_page_and_the_sitemap(self):
        from ui import midcaplist
        self.refresh()
        with mock.patch("time.time", lambda: RS.NOW + 5.0):
            prije = self.slika()
            self.assertEqual({k: v[0] for k, v in prije.items() if k.startswith("/")}, dict.fromkeys((k for k in prije if k.startswith("/")), 200))
            self.assertIn("/coin/mida", prije["/sitemap.xml"][1])
            self.assertIn(RS.A, {r["mint"] for r in prije["u rasponu"]})
            na_popis(self, (RS.G, TRUMP), klupa=(RS.B,), van={RS.A: top20.MALO})
            con = midcap.connect(dodatni.db_path())
            for i, m in enumerate((RS.A, RS.G, TRUMP), 1):
                con.execute("INSERT INTO tokens (mint, id, symbol, mcap, liq, vol24, last_ts, first_ts, member) VALUES (?,?,'KRIVO',7e8,7e7,7e7,?,1,1)", (m, i, RS.NOW))
                con.execute("INSERT INTO snap (id, ts, px, mc, liq, v24, c24) VALUES (?,?,77,7e8,7e7,7e7,77)", (i, RS.NOW))
                con.execute("INSERT INTO c1d VALUES (?,?,77,77,77,77,7e7)", (m, RS.NOW // D * D))
            con.commit()
            con.close()
            RS.build(rstore.dodatni_path(), [RS.live(RS.A, "MIDA", 77.0, 78.0, 0.5), RS.live(TRUMP, "TRUMP", 1.0, 1.4, 0.5)], [])
            poslije = self.slika()
            for k in prije:
                self.assertEqual(poslije[k], prije[k], k)
            # and the app does show another list
            self.assertEqual([t["mint"] for t in midcaplist.load20(RS.NOW)["tokens"]], [RS.G, TRUMP])


class Stranica(Base):
    """What a signed-in user gets for a token only the app follows: its page, its range and his own alerts."""

    def setUp(self):
        super().setUp()
        for k in range(4):
            self.krug(NOW + 90 * k)
        posao.prolaz(NOW + 300, log=lambda s: None)
        posao.dodatni(NOW + 300, log=lambda s: None)

    def test_its_data_come_from_its_own_file(self):
        from ui import tokenstranica
        p, op, d = tokenstranica.private_data(ACT)                       # ACT has no public page either
        self.assertEqual((p, op, d["symbol"], d["now"]["mcap"]), ({}, None, "ACT", 7e6))
        self.assertGreater(len(d["hist"]["px"]), 40)
        self.assertIsNone(tokenstranica.private_data(WIF))                # no page and held by the collector: as before
        h = tokenstranica.private_html(ACT)
        self.assertNotIn("Javna stranica", h)
        self.assertNotIn("Povratne informacije", h)                      # a comment would stand on a public page it does not have

    def test_the_small_volumes_say_what_they_count(self):
        """28.12.: "Dnevni promet 432k $" stood right above "Uobičajen dnevni promet na svim burzama zajedno: 50,7M $"."""
        from ui import tokenchart, tokenstranica
        p, op, d = tokenstranica.private_data(ACT)
        d = dict(d, m=dict(d["m"], vol_day_avg30=1_234_000), now=dict(d["now"], src="jup"))      # a reading of every pool on Solana
        h = tokenstranica.private_html(ACT, view={"pd": (p, op, d)})
        self.assertIn("<td>Prosječan dnevni promet u jednom poolu na Solani (30 d)</td>", h)
        self.assertIn("Na Solani u 24 sata trgovano ", h)
        self.assertIn(" traded on Solana in 24 hours, ", h)                # the sentences in both languages, the page shows one
        self.assertEqual([h.count(f'<ul class="tpi zk-{j}" lang={j} translate=no>') for j in ("hr", "en")], [2, 2])
        self.assertNotRegex(h, "Prosječan dnevni volumen|U 24 sata trgovano")
        g = tokenchart.dnevni_html(ACT, "ACT", d["hist"], NOW + 300)
        self.assertIn("Promet u jednom poolu", g)
        self.assertIn("Volume in one pool", g)
        self.assertNotRegex(g, "Dnevni promet|Daily volume")
        # the public pages keep every word
        for j, x, y in (("hr", "U 24 sata trgovano ", "Prosječan dnevni volumen (30 d)"), ("en", " traded in 24 hours, ", "Average daily volume (30 d)")):
            self.assertIn(x, tokenstranica.interpret_html(d, j))
            self.assertIn(y, tokenstranica.stats_html(d, j))

    def test_the_title_has_its_symbol_before_anything_has_read_it(self):
        from ui import pages
        os.remove(dodatni.db_path())
        self.assertIn('<h1 class="ms-h1" translate=no>TRUMP</h1>', pages.token(TRUMP, {})[1])

    def test_his_own_alerts(self):
        from ui import upozorenja as UP
        from upozorenja import likvidnost, raspon as UR
        now = NOW + 400
        with mock.patch.dict(os.environ, UPOZORENJA="1"):
            self.assertIn("upz-gumb", UP.mjesto(TRUMP, now))
            self.assertEqual(UP.mjesto("Nema" + "1" * 36, now), "")
        con = rstore.connect(rstore.dodatni_path())
        con.execute("UPDATE stanje SET u_rasponu=1, od_ts=1, lo=1, hi=2, cijena=1.5, cijena_ts=? WHERE mint=?", (now, TRUMP))
        con.commit()
        con.close()
        self.assertIn(TRUMP, {r[0] for r in UR._citaj()[0]})
        self.assertEqual(likvidnost.pool_sada(TRUMP), self.pairs[TRUMP][0]["pairAddress"])
        self.assertEqual(likvidnost.pool_sada(WIF), self.pairs[WIF][0]["pairAddress"])
        baze = likvidnost._Baze()
        try:
            self.assertEqual([baze.za(m).execute("SELECT symbol FROM tokens WHERE mint=?", (m,)).fetchone()[0] for m in (TRUMP, WIF)], ["TRUMP", "WIF"])
        finally:
            baze.close()


class Skokovi(Base):
    def test_a_jump_is_found_by_the_rule_of_the_others(self):
        from ui import midcaplist
        gt = store.FETCH["gt"]

        def skok(pool, tf, agg, before, limit):        # ACT more than doubles in five hours, two days ago
            r = gt(pool, tf, agg, before, limit)
            return [(ts, o, h, lo, c * (2.4 if pool == self.pairs[ACT][0]["pairAddress"] and ts >= NOW - 2 * D else 1), v) for ts, o, h, lo, c, v in r] if tf == "hour" else r
        with mock.patch.dict(store.FETCH, {"gt": skok}):
            for k in range(4):
                self.krug(NOW + 90 * k)
        self.assertEqual({t for (t,) in self.redovi("SELECT token FROM i2_events")}, {ACT})
        with mock.patch("insajderi.events.market_events", side_effect=AssertionError("a page never looks for jumps")):
            d = midcaplist.load20(NOW + 400)
        s = [x for x in d["pumps"] if x["token"] == ACT]
        self.assertEqual((len(s), d["pumped7"], s[0]["groups"], s[0]["symbol"]), (1, 1, None, "ACT"))
        self.assertGreater(s[0]["pct"], 100)
        self.assertEqual({t["mint"]: bool(t["pump"]) for t in d["tokens"] if t["mint"] in (ACT, TRUMP)}, {ACT: True, TRUMP: False})


class Citanje(Base):
    def test_one_request_a_pass_and_candles_when_due(self):
        self.krug()
        self.assertEqual(len(self.pitano), 2)                                    # the collector's own tokens, then these
        self.assertIn(TRUMP, self.pitano[1])
        self.assertNotIn(WIF, self.pitano[1])
        for k in range(1, 6):
            self.krug(NOW + 90 * k)
        self.assertEqual({t for (t,) in self.redovi("SELECT DISTINCT tbl FROM fill_ts")}, {"c1h", "c1d"})
        self.assertEqual(self.redovi("SELECT COUNT(*) FROM c15"), [(0,)])
        self.assertEqual(self.svijece, [])                                       # everything read, the next ones in 6 hours
        self.assertEqual(self.redovi("SELECT COUNT(*) FROM snap"), [(12,)])
        self.assertEqual(self.redovi("SELECT symbol, mcap, liq, vol24 FROM tokens WHERE mint=?", (TRUMP,)), [("TRUMP", 1.1e9, 9e6, 60e6)])
        self.assertTrue(dodatni.ima(TRUMP))
        self.assertFalse(dodatni.ima(WIF))

    def test_one_that_jumps_is_asked_sooner_and_still_without_quarter_hours(self):
        self.pairs[ACT][0]["priceChange"].update(h6=60.0, h24=60.0)
        for k in range(6):
            self.krug(NOW + 90 * k)
        self.krug(NOW + 5 * H + 600)
        bazeni = {self.pairs[m][0]["pairAddress"] for m in (TRUMP, ACT)}
        self.assertEqual({(p, tf) for p, tf in self.svijece if p in bazeni}, {(p, "hour") for p in bazeni})      # TRUMP: its first day here
        self.assertEqual(self.redovi("SELECT COUNT(*) FROM c15"), [(0,)])

    def test_no_answer_keeps_the_last_reading(self):
        self.krug()
        self.pairs.pop(TRUMP)
        self.krug(NOW + 90)
        self.assertEqual(self.redovi("SELECT last_ts, member FROM tokens WHERE mint=?", (TRUMP,)), [(NOW, 1)])
        self.assertEqual(self.redovi("SELECT last_ts FROM tokens WHERE mint=?", (ACT,)), [(NOW + 90,)])

    def test_the_collector_takes_one_over(self):
        self.krug()
        self.pairs[TRUMP] = [pair(TRUMP, "TRUMP", 9e6, 150e6, vol=60e6)]          # under the ceiling: an ordinary member
        midcap_disc = {"discover": lambda: {TRUMP: {"jup": 1}}}
        with mock.patch.dict(midcap.FETCH, midcap_disc):
            self.krug(NOW + midcap.config()["discover_every_s"] + 100)                     # the next look at the lists
        self.assertIn(TRUMP, {x["mint"] for x in midcap.members(midcap.db_path())})
        self.assertFalse(dodatni.ima(TRUMP))
        self.assertTrue(dodatni.ima(ACT))
        self.assertGreater(self.redovi("SELECT COUNT(*) FROM c1d WHERE token=?", (TRUMP,))[0][0], 0)       # nothing is deleted

    def test_no_file_when_nobody_needs_it(self):
        with mock.patch.object(top20, "mjesta", return_value={WIF: {"status": top20.U20}}):
            self.krug()
        self.assertFalse(os.path.exists(dodatni.db_path()))
        self.assertFalse(dodatni.ima(TRUMP))

    def test_their_range_is_kept_in_a_file_of_its_own(self):
        for k in range(4):
            self.krug(NOW + 90 * k)
        posao.prolaz(NOW + 300, log=lambda s: None)
        prije = self.redci(rstore.db_path())
        posao.dodatni(NOW + 300, log=lambda s: None)
        self.assertEqual(self.redci(rstore.db_path()), prije)
        self.assertEqual({r[0] for r in prije}, {WIF, PENGU, "DRUGI"})
        self.assertEqual({r[0] for r in self.redci(rstore.dodatni_path())}, {TRUMP, ACT})
        self.assertEqual(citaj.put(TRUMP), rstore.dodatni_path())
        self.assertIsNone(citaj.put(WIF))
        self.assertIsNone(citaj.za_token(TRUMP))                                  # what a public page asks: nothing, as before
        self.assertEqual(citaj.za_token(TRUMP, now=NOW + 300, path=citaj.put(TRUMP))["mint"], TRUMP)

    @staticmethod
    def redci(path):
        con = sqlite3.connect(path)
        try:
            return con.execute("SELECT mint, simbol, clan FROM stanje ORDER BY mint").fetchall()
        finally:
            con.close()

    def test_without_the_file_there_is_no_second_range_pass(self):
        self.assertIsNone(posao.dodatni(NOW, log=lambda s: None))
        self.assertFalse(os.path.exists(rstore.dodatni_path()))


if __name__ == "__main__":
    unittest.main()
