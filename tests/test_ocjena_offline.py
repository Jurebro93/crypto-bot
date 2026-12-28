"""The quality score of the older and larger tokens (25.12., kvaliteta/ocjena.py, ui/ocjenastr.py). Offline, on the
made-up tokens of scripts/seed_ocjena.py; every test has its own databases."""
import json
import os
import random
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dugo import store as dstore  # noqa: E402
from kvaliteta import ocjena as O  # noqa: E402
from scripts import seed_ocjena as S  # noqa: E402
from tests.test_spoji_tokeni_offline import walk  # noqa: E402
from tests.test_top20_offline import na_popis  # noqa: E402
from ui import coins, dugo, i18n, midcaplist, ocjenastr, tokens  # noqa: E402

D, H = 86400, 3600
NOW = 1798185600 + 9 * H      # 25 December 2026, 18:00 in Zagreb
DAN = "2026-12-25"
M = {k: S.mint(k) for k in S.SVI}
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None


class Base(unittest.TestCase):
    tokeni = None

    @classmethod
    def setUpClass(cls):
        cls.uzorak = tempfile.mkdtemp(dir=TMP)
        cls.addClassCleanup(shutil.rmtree, cls.uzorak, True)
        with cls.okolina(cls.uzorak):
            S.seed(cls.uzorak, NOW, cls.tokeni)

    @staticmethod
    def okolina(d):
        env = S.okolina(d)
        c = mock.patch.dict(os.environ, env)
        a, b = mock.patch.object(dstore, "DB", env["DUGO_DB"]), mock.patch.object(coins, "DB", env["PUBLIC_DB"])

        class K:
            def __enter__(self):
                c.start(), a.start(), b.start()

            def __exit__(self, *x):
                b.stop(), a.stop(), c.stop()
        return K()

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.novo()

    def novo(self):
        """Fresh copies of the seeded databases, no score yet."""
        for f in os.listdir(self.d):
            os.remove(os.path.join(self.d, f))
        for f in os.listdir(self.uzorak):
            shutil.copy(os.path.join(self.uzorak, f), self.d)

    def sql(self, baza, q, args=()):
        con = sqlite3.connect(os.path.join(self.d, baza + ".db"))
        try:
            r = con.execute(q, args).fetchall()
            con.commit()
            return r
        finally:
            con.close()

    def prolaz(self, now=NOW, provjere=False):
        self.log = []
        with self.okolina(self.d):
            if provjere:
                return O.prolaz(now, log=self.log.append)
            with mock.patch.object(O, "provjere"):
                return O.prolaz(now, log=self.log.append)

    def red(self, now=NOW):
        with self.okolina(self.d):
            return O.citaj(now)

    def ocjene(self, promjena=None):
        """{name: row} of a pass on fresh copies changed by promjena()."""
        self.novo()
        if promjena:
            promjena()
        self.assertTrue(self.prolaz(), self.log)
        r = self.red()["red"]
        ime = {v: k for k, v in M.items()}
        return {ime[m]: x for m, x in r.items()}

    def cinj(self, ime, dan=DAN):
        r = self.sql("ocjena", "SELECT cinj FROM dan WHERE mint=? AND dan=? AND verzija=1", (M[ime], dan))
        return json.loads(r[0][0])

    def zdravlje(self, now=NOW):
        """The health rows and the lists as read at a later moment: the sources are fresh again."""
        x = now - NOW
        for q in ("UPDATE tokens SET last_ts=last_ts+?", "UPDATE snap SET ts=ts+?", "UPDATE zdravlje SET jup_ts=jup_ts+?",
                  "UPDATE vrata SET provjereno=provjereno+?"):
            try:
                self.sql("midcap", q, (x,))
            except sqlite3.OperationalError:
                pass
        self.sql("zapis", "UPDATE zapis SET price_ts=price_ts+?1, mcap_ts=mcap_ts+?1, liq_ts=liq_ts+?1, vol24_ts=vol24_ts+?1, "
                          "holders_ts=holders_ts+?1, updated_ts=updated_ts+?1", (x,))


# ---------- 1. who gets a score --------------------------------------------------------------------------------------

class TkoImaOcjenu(Base):
    def test_no_score_and_the_right_reason(self):
        r = self.ocjene()
        self.assertEqual({k: v["bez"] for k, v in r.items() if v["bez"]},
                         {"MLADI": O.MLAD, "SITNI": O.PREMALEN, "NECITAN": O.NEPROVJEREN, "DIONICAx": O.NIJE_MEME,
                          "BEZLIKV": O.NEMA, "BEZSVI": O.NEMA})
        self.assertNotIn("NAMJESTEN", r)     # staged: no row, not even a reason
        self.assertNotIn("VRATA", r)
        for k in S.OBICNI:
            self.assertTrue(0 <= r[k]["ocjena"] <= 100, k)
        bez = [x for (x,) in self.sql("ocjena", "SELECT mint FROM dan WHERE ulaz=1 AND verzija=1")]
        self.assertFalse({M["NAMJESTEN"], M["VRATA"], M["MLADI"], M["DIONICAx"]} & set(bez))

    def test_sixty_days_is_old_enough(self):
        r = self.ocjene(lambda: self.sql("midcap", "UPDATE tokens SET created_ts=created_ts-? WHERE mint=?", (D, M["MLADI"])))
        self.assertNotEqual(r["MLADI"]["bez"], O.MLAD)

    def test_too_few_tokens_no_scores(self):
        """A place among a handful of tokens means nothing: nothing is stored, so the job tries again."""
        ostaju = [M[k] for k in list(S.OBICNI)[:8]]
        self.sql("midcap", f"DELETE FROM tokens WHERE mint NOT IN ({','.join('?' * 8)})", ostaju)
        self.assertFalse(self.prolaz())
        self.assertEqual(self.sql("ocjena", "SELECT (SELECT COUNT(*) FROM sada) + (SELECT COUNT(*) FROM dan WHERE ulaz=1)"), [(0,)])
        self.assertFalse(self.red()["svjeze"])

    def test_no_list_changes_nothing(self):
        self.assertTrue(self.prolaz())
        prije = self.sql("ocjena", "SELECT * FROM sada ORDER BY mint")
        self.sql("midcap", "DROP TABLE tokens")
        self.assertFalse(self.prolaz(NOW + D))
        self.assertEqual(self.sql("ocjena", "SELECT * FROM sada ORDER BY mint"), prije)


# ---------- 2.-3. unknown is unknown ---------------------------------------------------------------------------------

class Nepoznato(Base):
    def test_unknown_holders_limit_and_mark(self):
        r = self.ocjene()
        self.assertLessEqual(r["BEZTOP"]["ocjena"], O.GRANICA["bez_d"])
        self.assertEqual(r["BEZTOP"]["povjerenje"], O.NISKA)
        self.assertEqual(r["BEZTOP"]["razlozi"][0][0], "bez_d")

    def test_hiding_a_bad_top_10_never_pays(self):
        ref = O.mjesta([{"starost": i, "dno": i, "mir": i, "omjer": i} for i in range(20)])
        c = {"starost": 17, "dno": 17, "mir": 17, "omjer": 17, "trosak": 0.004, "c": 1.0, "dana": 90, "trend": 0.0, "print": False}
        for top in (5, 20, 30, 45, 60, 80, 96):
            zna = O.presudi(dict(c, top10=top), ref)
            skriva = O.presudi(dict(c, top10=None, top10_staro=top), ref)
            nikad = O.presudi(dict(c, top10=None), ref)
            vidi = min(zna["sirovo"], zna["granica"])
            self.assertLessEqual(min(skriva["sirovo"], skriva["granica"]), vidi + 1e-6, top)
            self.assertLessEqual(min(nikad["sirovo"], nikad["granica"]), O.GRANICA["bez_d"])

    def test_silent_reading_keeps_limiting(self):
        """KUPLJEN: 96 % in a few wallets. Its newest reading is ten days old: not a fact any more, still a limit."""
        def tiho():
            self.sql("holderi", "DELETE FROM profile WHERE mint=? AND ts > ?", (M["KUPLJEN"], NOW - 9 * D))
        r = self.ocjene(tiho)["KUPLJEN"]
        self.assertIsNone(self.cinj("KUPLJEN")["top10"])
        self.assertLessEqual(r["ocjena"], O.GRANICA["u_rukama"])

    def test_one_pool_is_not_all_pools(self):
        self.assertIsNone(self.ocjene() and self.cinj("BEZLIKV")["liq"])

    def test_no_liquidity_never_reaches_the_default_of_the_cost(self):
        from trade import cost
        with mock.patch.object(cost, "impact", side_effect=AssertionError):
            for x in (None, 0, -1, "x"):
                self.assertIsNone(O.trosak(x))

    def test_zero_of_jupiter_is_unknown(self):
        def nula():
            self.sql("zapis", "UPDATE zapis SET liq=0 WHERE mint=?", (M["VELIKI"],))
            self.sql("kvaliteta", "UPDATE klasa SET liq=0 WHERE mint=?", (M["VELIKI"],))
            self.sql("public", "UPDATE coins SET liq=0 WHERE mint=?", (M["VELIKI"],))
            self.sql("midcap", "UPDATE zdravlje SET cinj='{\"liq\": 0}' WHERE mint=?", (M["VELIKI"],))
        self.assertEqual(self.ocjene(nula)["VELIKI"]["bez"], O.NEMA)


# ---------- 4.-6. what can be faked ----------------------------------------------------------------------------------

class Namjestanje(Base):
    def razlika(self, ime, promjena):
        return self.ocjene(promjena)[ime]["ocjena"] - self.ocjene()[ime]["ocjena"]

    def test_one_huge_day_of_volume_brings_almost_nothing(self):
        def x():
            for b, t, k, m in (("midcap", "c1d", "ts", "token"), ("dugo", "candles", "day", "mint")):
                self.sql(b, f"UPDATE {t} SET v=v*100 WHERE {m}=? AND {k}=?", (M["TIHI"], (NOW // D - 4) * D))
        self.assertLess(abs(self.razlika("TIHI", x)), 1)

    def test_a_holder_count_alone_brings_nothing(self):
        def x():
            self.sql("public", "UPDATE coin_hist SET holders=holders*50 WHERE mint=?", (M["TIHI"],))
            self.sql("public", "UPDATE coins SET holders=holders*50 WHERE mint=?", (M["TIHI"],))
            self.sql("zapis", "UPDATE zapis SET holders=holders*50 WHERE mint=?", (M["TIHI"],))
        self.assertAlmostEqual(self.razlika("TIHI", x), 0, places=2)

    def test_liquidity_for_one_day_brings_nothing(self):
        def x():
            self.sql("zapis", "UPDATE zapis SET liq=liq*5 WHERE mint=?", (M["TIHI"],))
        self.assertAlmostEqual(self.razlika("TIHI", x), 0, places=6)

    def test_liquidity_that_left_counts_at_once(self):
        def x():
            self.sql("zapis", "UPDATE zapis SET liq=liq/5 WHERE mint=?", (M["VELIKI"],))
        self.assertLess(self.razlika("VELIKI", x), -3)

    def test_a_dead_pool_is_not_calm(self):
        r = self.ocjene()
        c = self.cinj("MRTVI")
        self.assertGreater(c["mir"], self.cinj("VELIKI")["mir"])          # the flattest line of all
        self.assertEqual(c["c"], 0)
        self.assertLess(r["MRTVI"]["ocjena"], 40)
        self.assertNotIn("mir", [k for k, _n in r["MRTVI"]["razlozi"]])

    def test_one_broken_candle(self):
        def x():
            for b, t, k, m in (("midcap", "c1d", "ts", "token"), ("dugo", "candles", "day", "mint")):
                self.sql(b, f"UPDATE {t} SET c=c/1000, l=l/1000 WHERE {m}=? AND {k}=?", (M["MIRNI"], (NOW // D - 30) * D))
        self.ocjene()
        prije = self.cinj("MIRNI")["dno"]
        self.ocjene(x)
        self.assertAlmostEqual(self.cinj("MIRNI")["dno"] / prije, 1, delta=0.05)

    def test_missing_days_are_days_without_trading(self):
        f = O.iz_svijeca([(d * D, 1.0, 1e6) for d in range(1, 91) if d % 2], 90, 1e6)
        self.assertAlmostEqual(f["c"], 0.5, delta=0.02)
        self.assertIsNone(O.iz_svijeca([(d * D, 1.0, 1e6) for d in range(40, 91)], 90, 1e6))

    def test_trend_never_mixes_sources(self):
        jup, gt = [(NOW - H, 10000)], [(NOW - 31 * D, 5000)] + [(NOW - k * D - H, 5100) for k in range(3)]
        x, izvor = O.trend([("jup", jup), ("gt", gt)], NOW)
        self.assertEqual(izvor, "gt")
        self.assertAlmostEqual(x, 0.02, delta=0.002)
        self.assertEqual(O.trend([("jup", jup), ("gt", gt[:1])], NOW), (None, None))
        self.assertEqual(O.trend([("jup", [(NOW - 50 * D, 5), (NOW - 20 * D, 9)])], NOW), (None, None))      # old

    def test_the_creator_who_can_make_more(self):
        self.assertLessEqual(self.ocjene()["PRINT"]["ocjena"], O.GRANICA["print"])
        # one source alone is not enough
        r = self.ocjene(lambda: self.sql("public", "UPDATE coins SET audit='{}' WHERE mint=?", (M["PRINT"],)))
        self.assertGreater(r["PRINT"]["ocjena"], O.GRANICA["print"])

    def test_age_that_is_only_at_least(self):
        self.sql("public", "UPDATE coins SET created_floor=1 WHERE mint=?", (M["DUBOKI"],))
        self.sql("midcap", "UPDATE tokens SET created_ts=NULL WHERE mint=?", (M["DUBOKI"],))
        self.assertTrue(self.prolaz())
        self.assertTrue(self.cinj("DUBOKI")["barem"])

    def test_a_limit_has_no_jump(self):
        self.assertEqual(O._rampa(80, 70, 60, 35), 35)
        self.assertEqual(O._rampa(50, 70, 60, 35), 100)
        self.assertAlmostEqual(O._rampa(65, 70, 60, 35), 67.5)


# ---------- 7.-8. the frozen days ------------------------------------------------------------------------------------

class Dani(Base):
    def test_same_day_twice(self):
        self.prolaz()
        prije = self.sql("ocjena", "SELECT * FROM dan ORDER BY mint, dan, verzija")
        self.sql("zapis", "UPDATE zapis SET liq=liq/3")
        self.assertTrue(self.prolaz(NOW + H))
        self.assertIn("danas već izračunato", self.log[0])
        self.assertEqual(self.sql("ocjena", "SELECT * FROM dan ORDER BY mint, dan, verzija"), prije)

    def test_a_new_version_is_not_averaged_with_the_old(self):
        self.prolaz()
        self.sql("ocjena", "UPDATE dan SET dan='2026-12-24', sirovo=0 WHERE verzija=1")
        with mock.patch.object(O, "VERZIJA", 2):
            self.prolaz()
            nova = self.red()["red"][M["VELIKI"]]["ocjena"]
        self.prolaz()
        self.assertGreater(nova, self.red()["red"][M["VELIKI"]]["ocjena"] + 20)   # version 1 averages with its own zero

    def test_a_token_that_left_keeps_its_price_rows(self):
        self.prolaz()
        self.sql("midcap", "UPDATE zdravlje SET ishod='nezdrav' WHERE mint=?", (M["PADA"],))
        self.zdravlje(NOW + D)
        self.assertTrue(self.prolaz(NOW + D), self.log)
        r = self.sql("ocjena", "SELECT ulaz, bez, px, ocjena FROM dan WHERE mint=? AND dan='2026-12-26'", (M["PADA"],))
        self.assertEqual([(a, b, d) for a, b, _p, d in r], [(0, "nezdrav", None)])
        self.assertTrue(r[0][2])
        self.assertNotIn(M["PADA"], self.red(NOW + D)["red"])
        self.sql("ocjena", "UPDATE dan SET dan='2026-01-01' WHERE mint=? AND ulaz=1", (M["PADA"],))
        self.sql("ocjena", "DELETE FROM dan WHERE dan='2026-12-26'")
        self.prolaz(NOW + D)
        self.assertEqual(self.sql("ocjena", "SELECT COUNT(*) FROM dan WHERE mint=? AND dan='2026-12-26'", (M["PADA"],)), [(0,)])

    def test_a_fifth_of_the_list_missing_for_a_day(self):
        self.prolaz()
        for i in range(1, 7):      # six earlier days with the same facts
            self.sql("ocjena", f"INSERT INTO dan SELECT mint, '{O._prije(DAN, i)}', verzija, izvor, ulaz, cinj, a, b, c, d, sirovo, granica, "
                               f"ocjena, povjerenje, bez, px, mc, liq, vol, holderi FROM dan WHERE dan='{DAN}' AND verzija=1")
        a = {m: x["ocjena"] for m, x in self.red()["red"].items() if x["ocjena"] is not None}
        fali = [M[k] for k in ("VELIKI", "SREDNJI", "MALI1", "TIHI")]
        self.sql("ocjena", "DELETE FROM dan WHERE dan=? AND verzija=1", (DAN,))
        self.sql("midcap", f"DELETE FROM tokens WHERE mint IN ({','.join('?' * len(fali))})", fali)
        self.assertTrue(self.prolaz())
        b = {m: x["ocjena"] for m, x in self.red()["red"].items() if x["ocjena"] is not None}
        self.assertEqual(set(a) - set(b), set(fali))
        self.assertLess(max(abs(a[m] - b[m]) for m in b), 1)

    def test_old_holder_readings_are_kept_once(self):
        self.prolaz()
        n = self.sql("ocjena", "SELECT COUNT(*) FROM dan WHERE verzija=0")[0][0]
        self.assertGreater(n, 50)
        c = json.loads(self.sql("ocjena", "SELECT cinj FROM dan WHERE verzija=0 AND mint=? ORDER BY dan LIMIT 1", (M["VELIKI"],))[0][0])
        self.assertEqual((c["top10"], c["burze"]), (15.0, 20))
        self.sql("holderi", "DELETE FROM profile")
        self.zdravlje(NOW + D)
        self.prolaz(NOW + D)
        self.assertEqual(self.sql("ocjena", "SELECT COUNT(*) FROM dan WHERE verzija=0"), [(n,)])


# ---------- 9., 11., 13. the pages -----------------------------------------------------------------------------------

class SaStranicom(Base):
    def setUp(self):
        super().setUp()
        self.k = self.okolina(self.d)
        self.k.__enter__()
        self.addCleanup(self.k.__exit__)
        with mock.patch.object(O, "provjere"):
            O.prolaz(NOW, log=lambda *_: None)
        x = mock.patch.object(ocjenastr, "stanje", lambda now=None, path=None: O.citaj(now or NOW, path))   # the page asks "now"
        x.start()
        self.addCleanup(x.stop)
        na_popis(self, sorted(m for x, m in M.items() if x != "DIONICAx"))        # 28.12.: the screens show the tokens of the list, in its order

    def popis(self):
        return tokens.page({"t": "najveci"}, now=NOW, d=midcaplist.load20(NOW))[1]


class Stranice(SaStranicom):
    @staticmethod
    def redovi(h):
        """[(mint, the number in the attribute the button "Ocjena" sorts by, "" without one)]."""
        return [(re.search(r'href="/token/([^"]+)"', a).group(1), (re.search(r' data-oc="(\d+)"', a) or [0, ""])[1]) for a in re.findall(r'<a class="mc-r[^>]*>', h)]

    def test_the_score_is_a_column_and_an_order_the_reader_can_choose(self):
        """28.12.: the list opens in its own order (kvaliteta/top20.py); until then it was sorted by the score."""
        h = self.popis()
        r = self.redovi(h)
        self.assertEqual([m for m, _n in r], [t["mint"] for t in midcaplist.load20(NOW)["tokens"]])
        n = [int(x) for _m, x in r if x]
        self.assertGreater(len(n), 15)
        self.assertNotEqual(n, sorted(n, reverse=True))
        self.assertEqual([int(x) for x in re.findall(r'od 100"><b>(\d+)</b>', h)], n)
        self.assertFalse(dict(r)[M["MLADI"]])
        for x in ("Premlad za ocjenu", "Nema dovoljno podataka", "Nije provjeren", "nepotpuno", 'href="/ocjena-kvalitete"', "Ocjena"):
            self.assertIn(x, h)
        self.assertNotIn(M["NAMJESTEN"], h)
        gumbi = re.findall(r'data-k="(\w+)" aria-pressed="(\w+)"', h)
        self.assertEqual(gumbi, [("mj", "true"), ("oc", "false"), ("mc", "false"), ("vo", "false"), ("lq", "false"), ("ch", "false")])

    def test_no_or_old_scores_leave_the_list_without_them(self):
        s_ocjenom = [m for m, _n in self.redovi(self.popis())]
        os.remove(os.environ["OCJENA_DB"])
        h = self.popis()
        self.assertIn("Ocjene se trenutno ne računaju.", h)
        for x in ("data-oc", 'data-k="oc"', "ne predviđa cijenu"):
            self.assertNotIn(x, h)
        self.assertEqual([m for m, _n in self.redovi(h)], s_ocjenom)
        self.assertFalse(O.citaj(NOW)["svjeze"])
        with open(os.environ["OCJENA_DB"], "w") as f:
            f.write("nije baza")
        self.assertFalse(O.citaj(NOW)["svjeze"])

    def test_a_pass_of_last_week_is_not_shown(self):
        self.assertTrue(O.citaj(NOW + 2 * D)["svjeze"])
        self.assertFalse(O.citaj(NOW + 4 * D)["svjeze"])

    def test_thin_coverage_does_not_change_the_order(self):
        prije = [m for m, _n in self.redovi(self.popis())]
        self.sql("ocjena", "UPDATE kv SET v='{\"zadano\": false}' WHERE k='pokrivenost'")
        h = self.popis()
        self.assertEqual([m for m, _n in self.redovi(h)], prije)
        self.assertNotIn("Poredano po našoj ocjeni", h)

    def test_unhealthy_after_the_run_and_liquidity_that_fell(self):
        self.sql("midcap", "UPDATE zdravlje SET ishod='nezdrav' WHERE mint=?", (M["VELIKI"],))
        self.sql("zapis", "UPDATE zapis SET liq=liq*0.4 WHERE mint=?", (M["MIRNI"],))
        h = self.popis()
        self.assertNotIn(M["VELIKI"], h)
        st = O.citaj(NOW)
        o = ocjenastr.za_redak({"mint": M["MIRNI"], "liq": 1.0, "liq_kind": "all"}, st, NOW)
        self.assertEqual((o["n"], o["bez"], o["red"]), (None, "Provjeravamo", 1))
        o = ocjenastr.za_redak({"mint": M["MIRNI"], "liq": 1.0, "liq_kind": "pool"}, st, NOW)
        self.assertIsNotNone(o["n"])                      # one pool against all of them is no fall
        self.assertIn("Provjeravamo", h)

    def test_a_low_score_says_first_why(self):
        st = O.citaj(NOW)
        o = ocjenastr.za_redak({"mint": M["MRTVI"]}, st, NOW)
        self.assertLess(o["n"], 50)
        self.assertEqual(ocjenastr.dva(o)[0], O.KRATKO["volumen_lose"][0])
        o = ocjenastr.za_redak({"mint": M["KUPLJEN"]}, st, NOW)          # the limit stays first
        self.assertEqual(ocjenastr.dva(o)[0], O.KRATKO["vlasnici_lose"][0])
        o = ocjenastr.za_redak({"mint": M["VELIKI"]}, st, NOW)
        self.assertEqual(ocjenastr.dva(o)[0], o["kratko"][0])

    def test_the_card(self):
        h = ocjenastr.kartica(M["VELIKI"], 4.2e6, NOW)
        self.assertIn("Ocjena kvalitete", h)
        self.assertIn("Pouzdanost ocjene: visoka", h)
        self.assertIn("ne predviđa cijenu", h)
        self.assertEqual(ocjenastr.kartica(M["NAMJESTEN"], None, NOW), "")
        self.assertEqual(ocjenastr.kartica(M["MLADI"], None, NOW), "")

    def test_long_term_page_has_one_score(self):
        h = dugo.page({})[1]
        r = [m for m in re.findall(r'/token/([1-9A-HJ-NP-Za-km-z]{30,50})', h.split("<h2", 2)[1])]
        self.assertTrue(r)
        for x in ("sličnost", "Sličnost", "Težin", "težin", "Preživljavanje", "stari razlog", "prag "):
            self.assertNotIn(x, h)
        self.assertIn("Ocjena kvalitete", h)
        n = self.red_dugo(h)
        self.assertEqual(n, sorted(n, reverse=True))
        self.assertGreater(len(n), 3)

    @staticmethod
    def red_dugo(h):
        prvi = re.search(r"<tbody.*?</table>|<table.*?</table>", h, re.S).group(0)
        return [int(x) for x in re.findall(r'<b>(\d{1,3})</b>', prvi)]

    def test_a_high_score_outside_the_old_first_forty_is_seen(self):
        con = dstore.connect(os.environ["DUGO_DB"])
        dan = NOW // D * D
        for i in range(60):
            con.execute("INSERT OR REPLACE INTO snap VALUES (?,?,?,?,?,?,?,?,?,?)", (dan, "Novi" + "x" * 30 + f"{i:02d}".replace("0", "z"), "dugorocni", 99, i, 1.0, 3e5, 1e6, "{}", ""))
        con.execute("UPDATE snap SET rank=99, score=1 WHERE mint=?", (M["STARI"],))
        con.commit()
        con.close()
        self.assertIn(M["STARI"], dugo.page({})[1])


# ---------- 10. nothing that trades reads it -------------------------------------------------------------------------

class Odvojeno(Base):
    SMIJE = {"kvaliteta/ocjena.py", "kvaliteta/ocjena2.py", "kvaliteta/ocjena2_provjera.py", "kvaliteta/spominjanja.py",
             "ui/ocjenastr.py", "run_sched.py", "critic/deep.py", "scripts/seed_ocjena.py",
             "tests/test_ocjena_offline.py", "tests/test_ocjena2_offline.py", "tests/test_tkotrguje_offline.py",
             # 25.12.: the post drafts for the owner ask which tokens have a score; nothing that trades reads them
             "objave/cinjenice.py", "scripts/seed_objave.py", "tests/test_objave_offline.py",
             # 26.12.: fills a database of its own to read the words on the pages
             "tests/test_bez_izvora_offline.py",
             "tests/test_prihodi_stranice_offline.py"}
    STRANICE = {"ui/ocjenastr.py", "ui/tokens.py", "ui/dugo.py", "ui/pages.py", "run_ui.py", "tests/test_ocjena_offline.py",
                "tests/test_ocjena2_offline.py", "tests/test_prihodi_stranice_offline.py"}

    def test_the_repository(self):
        citac = re.compile(r"kvaliteta\.(ocjena|spominjanja)|kvaliteta import [^\n]*\b(ocjena2?|ocjena2_provjera|spominjanja)\b|\bocjena\.db|OCJENA_DB|"
                           r"kvaliteta/ocjena2?\.py prolaz|\bsada2\b")
        tko, stranice = set(), set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                if not f.endswith((".py", ".json", ".sh", ".yaml", ".yml")):
                    continue
                p = os.path.relpath(os.path.join(d, f), ROOT)
                with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                    t = x.read()
                if citac.search(t):
                    tko.add(p)
                if "ocjenastr" in t and f.endswith(".py"):
                    stranice.add(p)
        self.assertLessEqual(tko, self.SMIJE)
        self.assertLessEqual(stranice, self.STRANICE)

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("ocjena.db", deep.DENY_DBS)

    def test_the_pass_writes_only_its_own_database(self):
        def otisak():
            out = {}
            for f in sorted(os.listdir(self.d)):
                if f.endswith(".db") and f != "ocjena.db":
                    con = sqlite3.connect(os.path.join(self.d, f))
                    out[f] = hash("\n".join(con.iterdump()))
                    con.close()
            return out
        prije = otisak()
        self.assertTrue(self.prolaz(provjere=True))
        self.assertEqual(otisak(), prije)

    def test_the_demo_book_chooses_the_same(self):
        from dugo import run
        with self.okolina(self.d):
            def bira():
                con = dstore.connect(os.environ["DUGO_DB"])
                try:
                    return run.rank(con, run.config(), NOW)
                finally:
                    con.close()
            prije = bira()
            self.prolaz()
            self.assertEqual(bira(), prije)


# ---------- 12. the texts --------------------------------------------------------------------------------------------

class Tekstovi(SaStranicom):
    def test_no_share_no_limit_no_promise(self):
        svi = [t for x in (O.BEZ, O.RAZLOG, O.KRATKO) for v in x.values() for t in v]
        svi += [t for x in ocjenastr.DIJELOVI + ocjenastr.PITANJA for t in x] + list(ocjenastr.UVOD)
        for t in svi:
            self.assertNotRegex(t, r"%|\d{2,}|bod(a|ova)? od")
        h = ocjenastr.page()[1]
        self.assertNotIn("bit će objavljen", h)
        for t in (h, self.popis(), dugo.page({})[1], ocjenastr.kartica(M["VELIKI"], None, NOW)):
            for i in [x.start() for x in re.finditer("predviđa", t)]:
                self.assertRegex(t[max(0, i - 4):i], r"\bne $")
        brojevi = set(re.findall(r"\d+", re.sub(r"<style.*?</style>|<div class=\"adm-only.*?</div>|<[^>]+>", " ", h, flags=re.S)))
        self.assertEqual(brojevi, {"0", "100"})

    def test_every_segment_has_english(self):
        fali = set()
        for h in (self.popis(), ocjenastr.page()[1], ocjenastr.kartica(M["VELIKI"], None, NOW)):
            h = re.sub(r'<div class="adm-only.*?</div>', "", h, flags=re.S)
            fali |= set(walk(h)[0])
        for h in (self.popis(), dugo.page({})[1]):       # one word alone is never reported missing by the walk
            self.assertIn("nepotpuno", h)
            self.assertNotIn("nepotpuno", walk(h)[1])
        svi = "".join(f"<li>{x}</li>" for v in [*O.RAZLOG.values(), *O.KRATKO.values()] for x in [v[0].format(n=3)])
        svi += "".join(f"<p>{v[0]}</p>" for v in O.BEZ.values()) + "".join(
            f"<p>Pouzdanost ocjene: {x}</p>" for x in (O.VISOKA, O.SREDNJA, O.NISKA))
        svi += "<p>Ocjene se trenutno ne računaju.</p><p>Provjeravamo</p><p>Čeka ocjenu</p><p>" + ocjenastr.PALO + "</p>"
        fali |= set(walk(svi)[0])
        fali |= {x for x in walk(dugo.page({})[1])[0] if "cjen" in x or "poret" in x or x in ("Razlozi", "nepotpuno")}
        self.assertEqual({x for x in fali if not re.fullmatch(r"[A-Z0-9x ]+(coin)?", x)}, set())

    def test_the_reasons_in_english_are_the_ones_of_the_module(self):
        for hr, en in [*O.RAZLOG.values(), *O.BEZ.values(), *O.KRATKO.values()]:
            self.assertEqual(re.sub(r"<[^>]+>", "", walk(f"<p>{hr.format(n=3)}</p>")[1]), en.format(n=3))


# ---------- 14. app only ---------------------------------------------------------------------------------------------

class SamoAplikacija(unittest.TestCase):
    def test_not_public(self):
        """The public site, the sitemap and robots do not know the page or the score; the app serves it."""
        import run_ui
        for d in ("web", "public", "site"):
            for a, _b, fs in os.walk(os.path.join(ROOT, d)):
                for f in fs:
                    if f.endswith(".py"):
                        with open(os.path.join(a, f), encoding="utf-8") as x:
                            t = x.read()
                        self.assertNotIn("ocjena-kvalitete", t, f)
                        self.assertNotIn("ocjenastr", t, f)
        with open(os.path.join(ROOT, "run_web.py"), encoding="utf-8") as x:
            self.assertNotIn("ocjena-kvalitete", x.read())
        self.assertEqual(run_ui.route("/ocjena-kvalitete", {})[0], "Kako nastaje ocjena")


# ---------- 16. the later check --------------------------------------------------------------------------------------

class Naprijed(unittest.TestCase):
    def baza(self, veza, n=60, dana=150, tihi=0):
        """Frozen days with a planted link (veza) between the score and the later price."""
        rg = random.Random(5)
        con = sqlite3.connect(":memory:")
        con.executescript(O.SCHEMA)
        for i in range(n):
            o, mc = rg.uniform(10, 90), rg.uniform(3e6, 9e7)
            smjer = veza * (o - 50) / 50 * 0.004
            p = 1.0
            for k in range(dana):
                p *= 1 + smjer + rg.gauss(0, 0.02)
                dan = O._prije("2026-12-25", -k)
                if i < tihi and k > 0:
                    con.execute("INSERT INTO dan (mint, dan, verzija, ulaz, bez) VALUES (?,?,1,0,'izvan')", (f"m{i}", dan))
                    continue
                con.execute("INSERT INTO dan (mint, dan, verzija, ulaz, cinj, ocjena, px, mc, liq, vol) VALUES (?,?,1,1,'{\"starost\": 5}',?,?,?,1e5,1e5)",
                            (f"m{i}", dan, o, p, mc))
        return con

    KRAJ = O._prije("2026-12-25", -149)

    def test_finds_a_planted_link(self):
        r = O.naprijed(self.baza(1.0), 30, self.KRAJ)["px"]
        self.assertGreater(r["ocjena"], 0.4)
        self.assertGreater(r["interval"][0], 0)
        self.assertTrue(r["prolazi"])
        self.assertGreater(r["gornja_trecina"], r["donja_trecina"])

    def test_noise_does_not_pass(self):
        self.assertFalse(O.naprijed(self.baza(0.0), 30, self.KRAJ)["px"]["prolazi"])

    def test_too_few_windows_do_not_pass(self):
        self.assertFalse(O.naprijed(self.baza(1.0), 90, self.KRAJ)["px"]["prolazi"])

    def test_dead_is_lost_and_unread_is_unknown(self):
        con = self.baza(1.0, tihi=15)
        r = O.naprijed(con, 30, O._prije("2026-12-25", -32))["px"]
        self.assertEqual((r["izgubljeno"], r["nepoznato"]), (0, 0.25))
        self.assertFalse(r["prolazi"])
        con.execute("UPDATE dan SET bez='nezdrav' WHERE ulaz=0")
        r = O.naprijed(con, 30, O._prije("2026-12-25", -32))["px"]
        self.assertEqual((r["izgubljeno"], r["nepoznato"]), (15, 0))

    def test_nothing_yet(self):
        self.assertEqual(O.naprijed(self.baza(1.0, dana=5), 30, "2026-12-29"), {"prozor_d": 30, "ulaza": 0})


# ---------- 17. the review of 25.12.: every finding once ------------------------------------------------------------

SVIJECE = (("midcap", "c1d", "ts", "token"), ("dugo", "candles", "day", "mint"))


class Pregled(Base):
    def pad(self, ime, f, dana=1):
        """The price is f times lower or higher for so many days, liquidity by its root."""
        def x():
            for b, t, k, m in SVIJECE:
                self.sql(b, f"UPDATE {t} SET c=c*? WHERE {m}=? AND {k}>=?", (f, M[ime], (NOW // D - dana) * D))
            self.sql("zapis", "UPDATE zapis SET price=price*?1, mcap=mcap*?1, liq=liq*?2 WHERE mint=?3", (f, f ** 0.5, M[ime]))
            self.sql("midcap", "UPDATE tokens SET mcap=mcap*? WHERE mint=?", (f, M[ime]))
        return x

    def test_a_crash_is_seen_at_once_and_for_weeks(self):
        dobro = self.ocjene()["VELIKI"]["ocjena"]
        self.assertGreater(dobro, 80)
        for dana in (0, 1, 3, 7, 14, 30):
            r = self.ocjene(self.pad("VELIKI", 0.1, dana))["VELIKI"]
            self.assertLessEqual(r["ocjena"], 50, dana)
            self.assertEqual(r["razlozi"][0][0], "pad_lose", dana)
            self.assertNotIn("dno", [k for k, _n in r["razlozi"]])
        self.assertLess(self.ocjene(self.pad("VELIKI", 0.4))["VELIKI"]["ocjena"], dobro - 15)
        self.assertGreater(self.ocjene(self.pad("VELIKI", 0.75))["VELIKI"]["ocjena"], dobro - 10)    # an ordinary bad week

    def test_a_crash_never_raises_a_part(self):
        self.ocjene()
        q = "SELECT a, b, sirovo FROM dan WHERE mint=? AND ulaz=1 AND verzija=1"
        prije = self.sql("ocjena", q, (M["VELIKI"],))[0]
        self.ocjene(self.pad("VELIKI", 0.1))
        for x, y in zip(self.sql("ocjena", q, (M["VELIKI"],))[0], prije):
            self.assertLess(x, y)

    def test_the_earlier_good_days_do_not_smooth_a_crash(self):
        self.prolaz()
        for i in range(1, 7):
            self.sql("ocjena", f"INSERT INTO dan SELECT mint, '{O._prije(DAN, i)}', verzija, izvor, ulaz, cinj, a, b, c, d, sirovo, granica, "
                               f"ocjena, povjerenje, bez, px, mc, liq, vol, holderi FROM dan WHERE dan='{DAN}' AND verzija=1")
        self.sql("ocjena", "DELETE FROM dan WHERE dan=? AND verzija=1", (DAN,))
        self.pad("VELIKI", 0.1, 3)()
        self.assertTrue(self.prolaz(), self.log)
        self.assertLess(self.red()["red"][M["VELIKI"]]["ocjena"], 40)

    def test_a_crash_after_the_run_hides_the_number(self):
        self.prolaz()
        t = {"mint": M["VELIKI"], "mcap": 30e6}
        self.assertEqual(ocjenastr.za_redak(t, self.red(), NOW)["bez"], ocjenastr.PROVJERAVAMO)
        self.assertIsNotNone(ocjenastr.za_redak(dict(t, mcap=80e6), self.red(), NOW)["n"])
        self.assertIsNotNone(ocjenastr.za_redak(dict(t, fdv_only=True), self.red(), NOW)["n"])
        self.assertIn(ocjenastr.PALO, ocjenastr.kartica(M["VELIKI"], None, NOW, self.red(), mcap=30e6))

    def test_a_locked_or_damaged_source_is_a_failure(self):
        for baza in ("holderi", "public", "kvaliteta", "dugo", "zapis", "midcap"):
            self.novo()
            put = os.path.join(self.d, baza + ".db")
            for f in ("-wal", "-shm"):
                self.assertFalse(os.path.exists(put + f) and os.path.getsize(put + f))
            k = sqlite3.connect(put, isolation_level=None)
            k.execute("PRAGMA journal_mode=DELETE")
            k.execute("BEGIN EXCLUSIVE")
            pravi = sqlite3.connect
            try:      # the job waits five seconds for a lock; the test does not
                with mock.patch.object(sqlite3, "connect", lambda *a, **kw: pravi(*a, **dict(kw, timeout=0.05))):
                    self.assertFalse(self.prolaz(), baza)
            finally:
                k.execute("ROLLBACK")
                k.close()
            self.assertEqual(self.sql("ocjena", "SELECT COUNT(*) FROM dan WHERE ulaz=1"), [(0,)], baza)
            self.assertTrue(self.prolaz(NOW + H), baza)      # the lock is gone: the same day is repaired
            self.assertGreater(self.red()["red"][M["VELIKI"]]["ocjena"], 80, baza)
        self.novo()
        with open(os.path.join(self.d, "holderi.db"), "wb") as f:
            f.write(b"x" * 8192)
        self.assertFalse(self.prolaz())

    def test_a_source_that_disappeared(self):
        self.prolaz()
        prije = self.sql("ocjena", "SELECT * FROM sada ORDER BY mint")
        self.zdravlje(NOW + D)
        os.remove(os.path.join(self.d, "holderi.db"))
        self.assertFalse(self.prolaz(NOW + D))
        self.assertIn("holderi", self.log[-1])
        self.assertEqual(self.sql("ocjena", "SELECT * FROM sada ORDER BY mint"), prije)

    def rupa(self, baza, od, do):
        b, t, k, m = SVIJECE[baza]
        self.sql(b, f"DELETE FROM {t} WHERE {m}=? AND {k}>? AND {k}<?", (M["VELIKI"], NOW - od * D, NOW - do * D))

    def test_a_hole_in_one_series_uses_the_other(self):
        dobro = self.ocjene()["VELIKI"]["ocjena"]
        r = self.ocjene(lambda: self.rupa(0, 70, 4))["VELIKI"]
        self.assertEqual((self.cinj("VELIKI")["svijece"], self.cinj("VELIKI")["c"]), ("dugo", 1))
        self.assertAlmostEqual(r["ocjena"], dobro, delta=0.5)

    def test_a_hole_in_both_is_unknown_not_zero(self):
        self.ocjene(lambda: (self.rupa(0, 30, 15), self.rupa(1, 30, 15)))
        c = self.cinj("VELIKI")
        self.assertEqual((c["c"], c["bez_trg"]), (1, 0))
        self.assertLess(c["dana"], 90)
        self.assertEqual(self.red()["red"][M["VELIKI"]]["povjerenje"], O.SREDNJA)
        r = self.ocjene(lambda: (self.rupa(0, 70, 4), self.rupa(1, 70, 4)))["VELIKI"]
        self.assertEqual(r["bez"], O.NEMA)

    def test_candles_that_ended_while_it_trades(self):
        self.assertEqual(self.ocjene(lambda: (self.rupa(0, 30, -1), self.rupa(1, 30, -1)))["VELIKI"]["bez"], O.NEMA)

        def mrtav():
            self.rupa(0, 25, -1), self.rupa(1, 25, -1)
            self.sql("zapis", "UPDATE zapis SET vol24=300 WHERE mint=?", (M["VELIKI"],))
        self.ocjene(mrtav)                                   # nobody trades: those days really are zeros
        self.assertLess(self.cinj("VELIKI")["c"], 0.8)

    def test_quiet_days_of_a_weak_token_are_still_zeros(self):
        red = [(d * D, 1.0, 12e3) for d in range(1, 91) if not 40 <= d < 50]
        self.assertAlmostEqual(O.iz_svijeca(red, 90, 1e6)["bez_trg"], 10 / 90)
        self.assertEqual(O.iz_svijeca([(d, c, 9e5) for d, c, _v in red], 90, 1e6)["dana"], 80)

    def test_an_old_bad_reading_is_never_forgotten(self):
        def x(d):
            return lambda: self.sql("holderi", "DELETE FROM profile WHERE mint=? AND ts > ?", (M["KUPLJEN"], NOW - d * D))
        r = self.ocjene(x(31))["KUPLJEN"]
        self.assertLessEqual(r["ocjena"], O.GRANICA["u_rukama"])
        self.assertEqual(r["razlozi"][0][0], "vlasnici_lose")
        # holderi.db drops it after six weeks: our own rows still have it
        self.sql("holderi", "DELETE FROM profile WHERE mint=?", (M["KUPLJEN"],))
        self.zdravlje(NOW + D)
        self.assertTrue(self.prolaz(NOW + D), self.log)
        self.assertLessEqual(self.red(NOW + D)["red"][M["KUPLJEN"]]["ocjena"], O.GRANICA["u_rukama"])
        self.assertEqual(self.cinj("KUPLJEN", "2026-12-26")["top10_staro"], 96)

    def test_a_violent_day_keeps_its_candles(self):
        def ziva(f):
            return lambda: self.sql("zapis", "UPDATE zapis SET price=price*?1, mcap=mcap*?1 WHERE mint=?2", (f, M["VELIKI"]))
        r = self.ocjene(ziva(0.3))["VELIKI"]
        self.assertEqual(r["razlozi"][0][0], "pad_lose")
        self.assertLess(r["ocjena"], 60)
        self.assertGreater(self.ocjene(ziva(3.2))["VELIKI"]["ocjena"], 70)

    def test_candles_of_another_pool_are_still_refused(self):
        def x():
            for b, t, _k, m in SVIJECE:
                self.sql(b, f"UPDATE {t} SET c=c*20 WHERE {m}=?", (M["VELIKI"],))
        self.assertEqual(self.ocjene(x)["VELIKI"]["bez"], O.NEMA)

    def fdv(self, coins_mc):
        def x():
            m = M["POLAKO"]
            self.sql("zapis", "UPDATE zapis SET mcap=NULL, mcap_ts=NULL, mcap_kind='fdv', fdv=45e6 WHERE mint=?", (m,))
            self.sql("midcap", "UPDATE vrata SET fdv_only=1 WHERE mint=?", (m,))
            self.sql("midcap", "UPDATE snap SET mc=45000000 WHERE id=(SELECT id FROM tokens WHERE mint=?)", (m,))
            self.sql("midcap", "UPDATE tokens SET mcap=45e6 WHERE mint=?", (m,))
            self.sql("public", "UPDATE coins SET mcap=? WHERE mint=?", (coins_mc, m))
        return x

    def test_a_fully_diluted_value_is_not_the_value(self):
        self.assertEqual(self.ocjene(self.fdv(None))["POLAKO"]["bez"], O.NEMA)
        dobro = self.ocjene()["POLAKO"]["ocjena"]
        self.assertAlmostEqual(self.ocjene(self.fdv(9e6))["POLAKO"]["ocjena"], dobro, delta=0.5)      # another source knows it
        self.assertTrue(self.cinj("POLAKO")["fdv"])

    def test_holders_bought_in_the_last_days(self):
        for k in ("TIHI", "DUBOKI"):
            dobro = self.ocjene()[k]
            for dana in (2, 4):
                r = self.ocjene(lambda: self.sql("public", "UPDATE coin_hist SET holders=holders*1.06 WHERE mint=? AND ts>?",
                                                 (M[k], NOW - dana * D)))[k]
                self.assertLess(r["ocjena"] - dobro["ocjena"], 0.5)
                self.assertNotIn("trend", [x for x, _n in r["razlozi"]])
        niz = [(NOW - k * D - H, 1000) for k in range(1, 45)]
        self.assertAlmostEqual(O.trend([("jup", [(NOW - H, 1500)] + niz)], NOW)[0], 0)
        self.assertEqual(O.trend([("rc", [(NOW - 31 * D, 1000), (NOW - H, 1500)])], NOW), (None, None))    # one reading: no rise
        self.assertLess(O.trend([("rc", [(NOW - 31 * D, 1000), (NOW - H, 700)])], NOW)[0], -0.2)            # a fall counts

    def test_the_edge_of_the_list(self):
        for i, mc in enumerate((2.05e6, 1.95e6, 2.05e6, 1.3e6, 1.1e6)):
            t = NOW + i * D
            if i:
                self.zdravlje(NOW + D)
            self.sql("zapis", "UPDATE zapis SET mcap=?, price=? WHERE mint=?", (mc, mc / 1e9, M["MALI4"]))
            self.sql("midcap", "UPDATE fill_ts SET ts=?", (t - H,))
            self.sql("dugo", "UPDATE tokens SET candles_ts=?", (t - H,))
            self.sql("public", "UPDATE coins SET updated=?", (t - H,))
            self.assertTrue(self.prolaz(t), self.log)
            x = self.red(t)["red"][M["MALI4"]]
            self.assertEqual(x["bez"], O.PREMALEN if mc < 1.2e6 else None, mc)

    def test_trading_in_other_pools_is_unknown(self):
        def x(svi):
            def f():
                for b, t, _k, m in SVIJECE:
                    self.sql(b, f"UPDATE {t} SET v=9000 WHERE {m}=?", (M["VELIKI"],))
                self.sql("zapis", "UPDATE zapis SET vol24=? WHERE mint=?", (svi, M["VELIKI"]))
            return f
        self.assertEqual(self.ocjene(x(900e3))["VELIKI"]["bez"], O.NEMA)
        self.assertTrue(self.cinj("VELIKI")["drugdje"])
        r = self.ocjene(x(9500))["VELIKI"]                    # the pool is all there is: it really does not trade
        self.assertEqual(r["razlozi"][0][0], "volumen_lose")
        self.assertLessEqual(r["ocjena"], 50)

    def test_no_candidates_leave_the_last_scores(self):
        self.prolaz()
        t = NOW + 2 * D
        self.zdravlje(t)
        self.sql("midcap", "UPDATE zdravlje SET jup_ts=?", (t - 49 * H,))
        self.assertFalse(self.prolaz(t))
        self.assertTrue(self.red(t)["svjeze"])
        self.assertEqual(self.red(t)["dan"], DAN)
        self.novo()
        self.sql("midcap", "DELETE FROM zdravlje")
        self.assertFalse(self.prolaz())

    def test_half_the_list_gone_is_a_failure(self):
        self.prolaz()
        self.zdravlje(NOW + D)
        with mock.patch.dict(O.PRAG, min_skup=5):
            ostaju = [M[k] for k in list(S.OBICNI)[:8]]
            self.sql("midcap", f"DELETE FROM tokens WHERE mint NOT IN ({','.join('?' * 8)})", ostaju)
            self.assertFalse(self.prolaz(NOW + D))
        self.assertTrue(self.red(NOW + D)["svjeze"])

    def test_the_look_back_is_repeated_until_it_has_data(self):
        self.novo()
        prazno = {"prozor_d": 30, "slika": 0, "tokena": 0}
        with mock.patch.object(O, "unatrag", side_effect=lambda iz, w: dict(prazno, prozor_d=w)):
            self.assertTrue(self.prolaz(provjere=True))
        self.assertEqual(self.sql("ocjena", "SELECT COUNT(*) FROM test"), [(0,)])
        with self.okolina(self.d):
            O.provjere(NOW + H, log=lambda *_: None)
            n = self.sql("ocjena", "SELECT COUNT(*) FROM test WHERE vrsta='unatrag'")[0][0]
            self.assertGreater(n, 0)
            O.provjere(NOW + 2 * H, log=lambda *_: None)
        self.assertEqual(self.sql("ocjena", "SELECT COUNT(*) FROM test WHERE vrsta='unatrag'"), [(n,)])


class Dob(Base):
    tokeni = dict(S.SVI, STAR5G=(5 * 365 + 30, 50e6, 3e6, 4e5, 0.03, 18, 0.0), MLAD65=(65, 60e6, 4e6, 5e5, 0.02, 18, 0.0))

    def razlozi(self, ime):
        with mock.patch.dict(M, {k: S.mint(k) for k in self.tokeni}):
            r = self.ocjene()[ime]
            return r, self.cinj(ime)

    def test_the_real_age_is_printed(self):
        r, c = self.razlozi("STAR5G")
        self.assertEqual((c["starost"], int(c["dob"])), (O.PRAG["starost_max_d"], 1855))
        self.assertIn("Postoji već 5 g.", O.rijeci(O.razlozi(dict(c, drzi=False), dict(a=1, b=1, c=1, d=1, zasto=None), O.mjesta([c]))))
        self.assertNotIn(["starost_g", 3], r["razlozi"])

    def test_three_months_are_said_only_after_three_months(self):
        r, c = self.razlozi("MLAD65")
        self.assertFalse(c["drzi"])
        self.assertNotIn("dno", [k for k, _n in r["razlozi"]])
        self.assertIn("mlad", [k for k, _n in r["razlozi"]])


class Presuda(unittest.TestCase):
    """The verdict of the later check falls once, on its day."""

    def test_one_verdict_and_no_early_pass(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        put = os.path.join(d, "ocjena.db")
        izvor = Naprijed.baza(self, 1.0)
        izvor.commit()
        con = sqlite3.connect(put)
        izvor.backup(con)
        con.execute("INSERT INTO test VALUES (0, 'unatrag', 1, 30, '{\"slika\": 1}'), (0, 'unatrag', 1, 90, '{\"slika\": 1}')")
        con.commit()
        con.close()
        izvor.close()
        log = []
        for dana in (100, 110, 121, 128, 135):
            O.provjere(NOW + dana * D, path=put, log=log.append)
            self.assertEqual(sum("PRESUDA" in x for x in log), int(dana >= 121))
        self.assertFalse([x for x in log if "PROVJERA PROLAZI" in x])
        r = [x for x in O.za_admina(put)["test"] if x[1] == "presuda"]
        self.assertEqual(len(r), 1)
        self.assertEqual((r[0][2], r[0][3]["dan"], r[0][3]["px"]["prolazi"]), (30, O._prije(DAN, -120), True))

    def test_the_verdict_asks_for_more_than_the_weekly_look(self):
        con = Naprijed.baza(self, 0.3)
        self.addCleanup(con.close)
        a, b = (O.naprijed(con, 30, Naprijed.KRAJ, rep=x)["px"]["interval"] for x in (O.REP, O.REP_PRESUDA))
        self.assertLess(b[0], a[0])
        self.assertGreater(b[1], a[1])


class Popis(SaStranicom):
    def test_the_line_of_a_phone(self):
        for hr, en in O.KRATKO.values():
            self.assertLessEqual(max(len(hr), len(en)), 24)
        h = self.popis()
        self.assertIn(O.KRATKO["dno"][0], h)
        self.assertNotIn(O.RAZLOG["dno"][0], h)
        self.assertIn(".mc-20 .mc-r2{display:none}", h.replace(".mc-dot,", ""))              # 28.12.: a phone shows the volume there, a wide screen the reasons

    def test_the_sorted_number_is_named_on_a_phone(self):
        h = self.popis()
        for x in ('class="r p p-oc">Vrijednost · ocjena<', 'class="r p p-lq">Vrijednost · likvidnost<', "dataset.red=", "[data-red=oc] .mc-20 .mc-o"):
            self.assertIn(x, h)


if __name__ == "__main__":
    unittest.main()
