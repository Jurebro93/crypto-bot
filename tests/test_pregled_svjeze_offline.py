"""Svježi prvi ekran /pregled (1.12., vlasnik: "Kad uđeš u MemeSonar prvo je popis novčanika i piše zadnja aktivnost
prije 7 dana. Kako je to relevantno na prvom ekranu? Pokaži nešto svježe, zanimljivo, korisno."): "Upravo sada" (kupnje
praćenih novčanika), svježi pozivi influencera, tokeni koji se sada miču (28.12.: samo popis Top 20), točnost, besplatni plan samo za
osnovnu ulogu; svaki blok sa svježinom i skriven kad nema ničeg svježeg; popis novčanika niže, neaktivni sklopljeni.
Bez mreže; baze su privremene (scripts/seed_pregled.py)."""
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

from scripts import seed_pregled as SEED  # noqa: E402
from ui import admstrip, pauza, pocetna, pregledsvjeze as PS  # noqa: E402
from tests.test_skrivanje_offline import INTERNAL, RECIPE, _text  # noqa: E402
from tests.test_top20_offline import na_popis  # noqa: E402


class Base(unittest.TestCase):
    STALE = False
    SEED = True

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.p = SEED.paths_in(self.d)
        self.now = int(time.time())
        env = mock.patch.dict(os.environ, SEED.env(self.p))
        env.start()
        self.addCleanup(env.stop)
        from kol import store as kstore
        k = mock.patch.object(kstore, "DB", self.p["kol"])
        k.start()
        self.addCleanup(k.stop)
        from ui import kolsummary
        kolsummary._VCACHE.clear()
        self.addCleanup(kolsummary._VCACHE.clear)
        pauza.reset()
        self.addCleanup(pauza.reset)
        self.seed = SEED.seed(self.p, now=self.now, stale=self.STALE) if self.SEED else None
        if self.SEED:      # 28.12.: the screens show the 20 of the list; here the ones that jumped, then the largest
            from ui import midcaplist
            toks = sorted(midcaplist.load(self.now)["tokens"], key=lambda t: (t["pump"] is None, -t["mcap"]))
            self.dvadeset = [t["mint"] for t in toks[:20]]
            na_popis(self, self.dvadeset)

    def paths(self):
        return PS.paths()

    def page(self):
        with mock.patch.object(pocetna, "open_real", return_value=None), \
                mock.patch.object(pocetna, "kol_later_row", return_value=""), \
                mock.patch.object(pocetna, "makro_line", return_value=""), \
                mock.patch.object(pocetna, "data_foot", return_value=""):
            return pocetna.page({}, now=self.now)[1]


class Fresh(Base):
    def test_blocks_on_top_in_order(self):
        h = self.page()
        # 25.12. (vlasnik odobrio kraći Pregled): three open blocks, the rest in one closed fold, the disclaimer open under it
        i = [h.index(x) for x in ("Upravo sada", "Tokeni koji se sada miču", "Svježi pozivi influencera", "<details class=pg-sve",
                                  "Točnost, zadnjih 30", "Novčanici koji kupuju prije pumpe", "Skočili nedavno", "Podaci, ne financijski savjet")]
        self.assertEqual(i, sorted(i))
        self.assertIn('class=pg-ago data-ts="', h)                    # every block says how fresh it is
        top, fold = h.split("<details class=pg-sve")
        self.assertEqual(top.count("class=pg-fresh "), 3)
        self.assertNotIn("class=pg-none", h)
        self.assertNotIn("open", fold.split(">", 1)[0])

    def test_three_rows_open_and_nothing_lost(self):
        """Pregled was nine phone screens: each open block has at most 3 rows and a link to all, and what it held before
        is all still on the page, behind "Prikaži sve"."""
        h = self.page()
        top, fold = h.split("<details class=pg-sve")
        for sid, href in (("pg-sada", "/wallets"), ("pg-micu", "/tokens"), ("pg-pozivi", "/kol")):
            sec = top[top.index(f'id="{sid}"'):]
            sec = sec[:sec.index("</section>")]
            self.assertTrue(1 <= sec.count("<li>") <= PS.N_OPEN, sid)
            self.assertRegex(sec, rf'<a href="{href}">(Svi \w+|Top 20)</a>')
        from ui import midcaplist
        for x in PS.upravo_sada(self.now, self.paths()) + PS.micu_se(midcaplist.load20(self.now), self.now):
            self.assertIn(f'href="/token/{x["mint"]}"', h)
        self.assertIn("Još tokena koji se miču", fold)
        self.assertNotIn('href="/bnb', h)                              # 28.12.: no jumps of small BNB tokens on the first screen
        for x in ("Točnost, zadnjih 30", "Makro influenceri", "Skočili nedavno", "Besplatn"):
            self.assertNotIn(x, top)
            self.assertIn(x, fold)

    def test_upravo_sada_ranking_and_filters(self):
        b = PS.upravo_sada(self.now, self.paths())
        a, p_, c = self.seed["buys"]
        self.assertEqual([x["mint"] for x in b], [a, p_, c])       # proven groups, then the person, then 2 owners
        self.assertEqual(b[0]["n_groups"], 2)
        self.assertEqual(b[1]["persons"], ["Tihi berač iz žabljeg jezera"])
        self.assertEqual(b[1]["n_owners"], 2)                       # the person's two wallets are one owner
        self.assertTrue(all(x["mcap"] for x in b))
        mints = {x["mint"] for x in b}
        self.assertNotIn(self.seed["stale_mint"], mints)            # 2 days old: never on the first screen
        h = PS.upravo_html(b, self.now)
        self.assertIn("2 skupine koje kupuju prije skoka", h)
        self.assertIn("prije 4 min", h)
        self.assertIn(f'href="/token/{a}"', h)

    def test_calls_move_and_hit_rate(self):
        stats = {"analiticar": {"n24": 12, "plus24": 8, "word": "drži se"}}
        cs = PS.pozivi(self.now, self.paths(), stats=stats)
        self.assertEqual([c["mint"] for c in cs], self.seed["calls"])  # newest first; the 3-day-old call is out
        self.assertAlmostEqual(cs[0]["move"], 0.25, 3)
        self.assertAlmostEqual(cs[1]["move"], -0.2, 3)
        h = PS.pozivi_html(cs, self.now)
        self.assertIn("8 od 12 poziva u plusu dan kasnije", h)
        self.assertIn("još bez izmjerenih poziva", h)
        self.assertIn("@analiticar", h)

    def test_movers_are_of_the_20(self):
        from ui import midcaplist
        d = midcaplist.load20(self.now)
        self.assertEqual([t["mint"] for t in d["tokens"]], self.dvadeset)
        mv = PS.micu_se(d, self.now)
        self.assertTrue(mv)
        self.assertTrue(all(t["mint"] in self.dvadeset and t["snap_ts"] >= self.now - PS.WINDOW_MOVE_S for t in mv))
        self.assertTrue(all(t["why"].startswith("skočio ") or t["why"] == f"{t['mjesto']}. na popisu Top 20" for t in mv))
        c24 = [abs(t["c24"]) for t in mv if t["by"] == "24h"]
        self.assertEqual(c24, sorted(c24, reverse=True))
        self.assertIn("Samo tokeni s popisa Top 20", PS.micu_html(mv, self.now))

    def test_the_ai_view_counts_what_the_screens_show(self):
        from makrosit import zakljucak
        from ui import midcaplist, tokens
        svi = midcaplist.load(self.now)
        skocio = next(m for m, x in svi["by_mint"].items() if m in self.dvadeset and x["t0"] > self.now - 6 * 86400)
        na_popis(self, [m for m in self.dvadeset if m != skocio])        # one that jumped this week is not on the list
        nasi = midcaplist.load20(self.now)
        self.assertGreater(svi["pumped7"], nasi["pumped7"])
        redovi = [{"mint": m, "polozaj": 0.1} for m in (nasi["tokens"][3]["mint"], skocio, nasi["tokens"][5]["mint"])]
        with mock.patch("tokenstranice.podaci.raspon_svjez", return_value=True), \
                mock.patch("raspon.citaj.u_rasponu_sada", side_effect=lambda limit=None, now=None, path=None: [] if path else redovi):
            h = zakljucak.home(self.now)
        self.assertEqual((h["jumped"], h["range"]), (nasi["pumped7"], 2))
        with mock.patch.object(tokens, "_raspon_rows", return_value=None):       # stale: said by nobody
            self.assertNotIn("range", zakljucak.home(self.now))

    def test_stale_midcap_snap_is_not_moving(self):
        from ui import midcaplist
        d = midcaplist.load20(self.now)
        for t in d["tokens"]:
            t["snap_ts"] = self.now - 5 * 3600
        self.assertEqual(PS.micu_se(d, self.now), [])

    def test_tocnost_line(self):
        parts, as_of = PS.tocnost_parts(self.now, self.paths())
        self.assertEqual(parts[0], ("Provjera ruga", 44, 52))
        self.assertNotIn("Hype ocjena", [x[0] for x in parts])      # not enough checked cases
        self.assertIn("Provjera ruga</span> 44 od 52", PS.tocnost_html(parts, as_of, self.now))

    def test_free_line_only_for_basic_role(self):
        h = self.page()
        self.assertIn("plan-free", h)
        stripped = admstrip.strip(h, "plan-free")
        self.assertNotIn("Planovi", stripped)
        self.assertIn("Upravo sada", stripped)
        import run_ui
        code, body = run_ui._no_free(200, h.encode("utf-8"), None)
        self.assertNotIn(b"plan-free", body)

    def test_no_recipe_or_internal_names(self):
        h = self.page()
        top = _text(admstrip.strip(h[h.index("ms-page"):h.index("Novčanici koji kupuju prije pumpe")]))
        self.assertIsNone(INTERNAL.search(top), INTERNAL.search(top))
        self.assertIsNone(RECIPE.search(top))
        for w in ("chain_trades", "Helius", "webhook", "Dex", "Gecko", "Jupiter", "težin", "prag"):
            self.assertNotIn(w, top)

    def test_build_is_cheap(self):
        t = time.time()
        for _ in range(3):
            self.page()
        self.assertLess((time.time() - t) / 3, 1.0)

    def test_english(self):
        from ui import html, i18n
        tok = i18n.LANG.set("en")
        try:
            out = i18n.translate(html.page("Pregled", self.page(), "/pregled"))
        finally:
            i18n.LANG.reset(tok)
        for x in ("Right now", "Fresh influencer calls", "Tokens moving now", "Data, not financial advice.",
                  "watched wallets", "calls in profit a day later"):
            self.assertIn(x, out)


class WalletCard(Base):
    def test_inactive_folded_and_sorted_by_activity(self):
        con = sqlite3.connect(self.p["insajderi"])
        owners = [r[0] for r in con.execute("SELECT owner FROM i2_pp WHERE cls='prije_pumpe' AND confirmed_ts IS NOT NULL "
                                            "ORDER BY owner")]
        con.execute("UPDATE i2_pp SET last_seen=? WHERE owner=?", (self.now - 10 * 86400, owners[-1]))
        con.execute("UPDATE i2_pp SET last_seen=? WHERE owner=?", (self.now - 2 * 86400, owners[0]))
        con.commit()
        con.close()
        from ui import novkartice
        h = novkartice.card_html(active_s=novkartice.INACTIVE_S, now=self.now)
        self.assertIn("Prikaži neaktivne (1)", h)
        head, fold = h.split("<details class=nk-old>", 1)
        fold = fold.split("</details><details class=nk-old>")[0]
        ages = re.findall(r"<b>([^<]+)</b><i>zadnja kupnja</i>", head)
        self.assertTrue(ages)
        self.assertNotIn("prije 10 d", " ".join(ages))
        self.assertIn(f'data-owner="{owners[-1]}"', fold)          # the inactive one only behind the fold
        self.assertIn("prije 10 d", fold)
        self.assertIn(f'data-owner="{owners[0]}"', head)           # 2 days ago is still active (5.12.: ranked, not by age)
        # a fresh buy seen on the first screen moves the group forward
        h2 = novkartice.card_html(active_s=novkartice.INACTIVE_S, activity={owners[-1]: self.now - 60}, now=self.now)
        self.assertNotIn("Prikaži neaktivne", h2)
        # /wallets keeps the old card (no fold)
        self.assertNotIn("<details class=nk-old>", novkartice.card_html())

    def test_page_passes_activity(self):
        h = self.page()
        self.assertIn("Novčanici koji rano kupuju", h)
        self.assertLess(h.index("Upravo sada"), h.index("Novčanici koji rano kupuju"))


class Stale(Base):
    STALE = True

    def test_stale_blocks_hidden(self):
        h = self.page()
        for gone in ("Upravo sada", "Svježi pozivi influencera", "Točnost, zadnjih 30"):
            self.assertNotIn(gone, h)
        self.assertEqual(PS.upravo_sada(self.now, self.paths()), [])
        self.assertEqual(PS.pozivi(self.now, self.paths(), stats={}), [])
        self.assertEqual(PS.tocnost_parts(self.now, self.paths()), ([], None))
        self.assertIn("Novčanici koji kupuju prije pumpe", h)


class Empty(Base):
    SEED = False

    def test_empty_databases_render(self):
        h = self.page()
        self.assertIn("class=pg-none", h)
        self.assertIn("Novčanici koji kupuju prije pumpe", h)
        self.assertNotIn("Upravo sada", h)
        self.assertEqual(PS.upravo_sada(self.now, self.paths()), [])
        self.assertEqual(PS.micu_se({}, self.now), [])

    def test_hype_without_chain_trades(self):
        sqlite3.connect(self.p["hype"]).execute("CREATE TABLE x (a)").connection.commit()
        self.assertEqual(PS.upravo_sada(self.now, self.paths()), [])


if __name__ == "__main__":
    unittest.main()
