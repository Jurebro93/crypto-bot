"""Version 2 of the quality score (25.12., kvaliteta/ocjena2.py, vlasnici.py, spominjanja.py, the new way of reading holders
in holderi/popis.py, ui/ocjenastr.py). Offline, on the made-up tokens of scripts/seed_ocjena.py; no socket is ever opened."""
import base64
import contextlib
import json
import os
import random
import re
import shutil
import socket
import sqlite3
import unittest
from unittest import mock

from tests import test_ocjena_offline as T1
from tests import test_popis_holdera_offline as P1

from holderi import popis  # noqa: E402
from kvaliteta import ocjena as O  # noqa: E402
from kvaliteta import ocjena2 as T  # noqa: E402
from kvaliteta import ocjena2_provjera as TP  # noqa: E402
from kvaliteta import prekidaci, spominjanja, vlasnici, vrata  # noqa: E402
from scripts import seed_ocjena as S  # noqa: E402
from tests.test_spoji_tokeni_offline import walk  # noqa: E402
from ui import midcaplist, ocjenastr, tokens  # noqa: E402

D, H, NOW, DAN, M = T1.D, T1.H, T1.NOW, T1.DAN, T1.M


def setUpModule():
    x = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("mreža"))
    x.start()
    unittest.addModuleCleanup(x.stop)


class Base(T1.Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with cls.okolina(cls.uzorak):
            S.seed2(cls.uzorak, NOW)

    def prolaz2(self, now=NOW, ver=2, provjere=False):
        self.log = []
        with self.okolina(self.d), contextlib.nullcontext() if provjere else mock.patch.object(TP, "provjere"):
            return T.prolaz(now, p=self.putevi(), log=self.log.append, ver=ver)

    def putevi(self):
        p = O.putevi()
        j = lambda n: os.path.join(self.d, n)   # noqa: E731
        p.update(wallets=j("wallets.db"), kol_db=j("kol.db"), moc=j("moc.db"))
        return p

    def ocjene2(self, promjena=None):
        self.novo()
        if promjena:
            promjena()
        self.assertTrue(self.prolaz2(), self.log)
        with self.okolina(self.d):
            r = T.citaj(NOW)["red"]
        ime = {v: k for k, v in M.items()}
        return {ime[m]: x for m, x in r.items()}

    def cinj2(self, ime, dan=DAN):
        return json.loads(self.sql("ocjena", "SELECT cinj FROM dan WHERE mint=? AND dan=? AND verzija=2", (M[ime], dan))[0][0])

    def det(self, ime):
        with self.okolina(self.d):
            return T.detalji(M[ime], NOW)

    def svako(self, ime, f):
        """Every full read of one token changed by f(bands) -> bands."""
        for ts, p in self.sql("holderi", "SELECT ts, pojasi FROM vlasnici WHERE mint=?", (M[ime],)):
            self.sql("holderi", "UPDATE vlasnici SET pojasi=? WHERE mint=? AND ts=?", (json.dumps(f(json.loads(p), ts)), M[ime], ts))


# ---------- 1. selling and liquidity --------------------------------------------------------------------------------------

class BezProdaje(Base):
    def test_liquidity_moves_nothing(self):
        baza = self.ocjene2()["MIRNI"]
        for f in (10, 0.5):
            def x(f=f):
                self.sql("zapis", "UPDATE zapis SET liq=liq*? WHERE mint=?", (f, M["MIRNI"]))
                self.sql("public", "UPDATE coin_hist SET liq=liq*? WHERE mint=?", (f, M["MIRNI"]))
            r = self.ocjene2(x)["MIRNI"]
            self.assertAlmostEqual(r["ocjena"], baza["ocjena"], places=6)
            self.assertEqual((r["razlozi"], r["veza"]), (baza["razlozi"], baza["veza"]))

    def test_no_word_about_selling(self):
        for hr, en in [*T.RAZLOG.values(), *T.KRATKO.values()]:
            self.assertNotRegex((hr + en).lower(), "likvid|liquid|proda|sale|sell")
        self.assertNotIn("liq", T.DIO)

    def test_the_life_part_never_fills_the_score(self):
        w = T.tezine({"rasporeno", "trguje", "starost"}, 2)
        self.assertAlmostEqual(w["trguje"] + w["starost"], 1 / 3)
        self.assertEqual(T.tezine({"trguje", "starost"}, 2), {})
        for v in (2, 3):
            self.assertAlmostEqual(sum(T.tezine(set(T.UDIO[v]), v).values()), 1)


# ---------- 2. staged holders ----------------------------------------------------------------------------------------------

class Namjestanje(Base):
    def test_dust_brings_nothing(self):
        baza = self.ocjene2()["SREDNJI"]["ocjena"]

        def prah(p, _ts):
            k = str(vlasnici.pojas(int(0.01 / (17e6 / 1e9) * 1e6)))
            n, s = p.get(k, [0, "0"])
            return dict(p, **{k: [n + 5000, str(int(s) + 5000 * 2 ** int(k))]})
        nova = self.ocjene2(lambda: self.svako("SREDNJI", prah))["SREDNJI"]["ocjena"]
        self.assertLessEqual(nova, baza + 0.01)

    def test_real_holders_that_leave_beat_a_growing_count(self):
        self.ocjene2()
        prije = self.cinj2("NOVINE")["rast"]

        def bjeze(p, ts):
            f = 1.0 if ts < NOW - 20 * D else 0.8
            return {k: [int(n * f), str(int(int(s) * f))] for k, (n, s) in p.items()}
        self.ocjene2(lambda: self.svako("NOVINE", bjeze))
        self.assertGreater(prije, 0)
        self.assertLess(self.cinj2("NOVINE")["rast"], -0.05)

    def test_a_price_jump_makes_no_holders(self):
        self.ocjene2()
        n = self.cinj2("MIRNI")["stvarni_n"]

        def skok():
            self.sql("zapis", "UPDATE zapis SET price=price*3, mcap=mcap*3 WHERE mint=?", (M["MIRNI"],))
            self.sql("midcap", "UPDATE tokens SET mcap=mcap*3 WHERE mint=?", (M["MIRNI"],))
        self.ocjene2(skok)
        self.assertAlmostEqual(self.cinj2("MIRNI")["stvarni_n"], n, delta=1)

    def test_wallets_filled_for_one_read(self):
        """500 new wallets with the same real amount: they do not count before the second read and never help."""
        self.ocjene2()
        n = self.cinj2("TIHI")["stvarni_n"]
        k = str(vlasnici.pojas(int(300 / (4.5e6 / 1e9) * 1e6)))

        def puno(p, ts):
            return dict(p, **{k: [p.get(k, [0])[0] + 500, str(500 * 2 ** int(k))]}) if ts > NOW - 3 * D else p
        self.ocjene2(lambda: self.svako("TIHI", puno))
        self.assertAlmostEqual(self.cinj2("TIHI")["stvarni_n"], n, delta=5)
        self.assertLessEqual(self.cinj2("TIHI")["rast"], 0)
        self.assertIn("rast", self.cinj2("TIHI")["strop"])

    def test_dust_without_full_reads(self):
        """The usual state while only a few tokens have full reads: the raw count alone, doubled in the last six days."""
        puni = [M[k] for k in ("VELIKI", "MIRNI", "DUBOKI", "STARI", "TIHI")]

        def malo(prah=1):
            self.sql("holderi", f"DELETE FROM vlasnici WHERE mint NOT IN ({','.join('?' * 5)})", puni)
            self.sql("public", "UPDATE coin_hist SET holders=holders*? WHERE mint=? AND ts > ?", (prah, M["MALI1"], NOW - 6 * D))
        a = self.ocjene2(malo)["MALI1"]
        b = self.ocjene2(lambda: malo(2))["MALI1"]
        c = self.cinj2("MALI1")
        self.assertGreater(c["rast_sirovi"], 0.5)
        self.assertEqual((c["rast"], c["strop"]), (0.0, ["rast"]))
        self.assertLessEqual(b["ocjena"], a["ocjena"] + 1e-6)
        self.assertFalse({"rast", "rast_pravi"} & {k for k, _n in b["razlozi"]})
        self.assertNotEqual(b["povjerenje"], O.VISOKA)
        with self.okolina(self.d):
            st = T.citaj(NOW)
        t = str(ocjenastr.dijelovi2(st["aktivni"], st["rast_pravih"]))
        self.assertIn("Pada li broj holdera.", t)
        self.assertIn("Sam rast ne donosi bodove", t)
        self.assertNotIn("Raste li", t)

    def test_a_raw_fall_still_counts_without_full_reads(self):
        r = self.ocjene2(lambda: self.sql("holderi", "DELETE FROM vlasnici"))["PADA"]
        self.assertLess(self.cinj2("PADA")["rast"], -0.03)
        self.assertIn("rast_lose", [k for k, _n in r["razlozi"]])

    def puno(self, ime, n, usd, od_dana=3):
        k = str(vlasnici.pojas(int(usd / (S.SVI[ime][1] / 1e9) * 1e6)))

        def f(p, ts):
            return dict(p, **{k: [p.get(k, [0])[0] + n, str(int(p.get(k, [0, "0"])[1]) + n * 2 ** int(k))]}) if ts > NOW - od_dana * D else p
        return f

    def test_found_faking_never_helps(self):
        a = self.ocjene2()["PADA"]
        self.assertIn("rast_lose", [k for k, _n in a["razlozi"]])
        for dana in (3, 10, 17):         # also after the second and the third read of the same wallets
            b = self.ocjene2(lambda dana=dana: self.svako("PADA", self.puno("PADA", 500, 300, dana)))["PADA"]
            self.assertLessEqual(b["ocjena"], a["ocjena"] + 0.5, dana)
            self.assertIn("rast_lose", [k for k, _n in b["razlozi"]], dana)
            self.assertLess(self.cinj2("PADA")["rast"], -0.03)

    def test_one_full_read_says_nothing_about_real_holders(self):
        def jedno():
            self.sql("holderi", "DELETE FROM vlasnici WHERE mint=? AND ts < ?", (M["MALI1"], NOW - 3 * D))
        a = self.ocjene2(jedno)["MALI1"]
        self.assertIsNone(self.cinj2("MALI1")["stvarni"])
        self.assertIn("stvarni", self.cinj2("MALI1")["popunjeno"])

        def napunjeno():
            jedno()
            self.svako("MALI1", self.puno("MALI1", 1500, 300))
        b = self.ocjene2(napunjeno)["MALI1"]
        self.assertAlmostEqual(b["ocjena"], a["ocjena"], delta=1.5)     # only the usual holding (3 of 100) can move
        self.assertFalse({"stvarni", "stvarni_lose"} & {k for k, _n in b["razlozi"]})
        # a read missed for three weeks still confirms

        def propusteno():
            self.sql("holderi", "DELETE FROM vlasnici WHERE mint=? AND ts < ? AND ts > ?", (M["MALI1"], NOW - 3 * D, NOW - 29 * D))
        self.ocjene2(propusteno)
        self.assertIsNotNone(self.cinj2("MALI1")["stvarni"])

    def test_supply_on_exchanges_makes_no_holders(self):
        o = set()
        for b in (0, 20, 67, None):
            def x(b=b):
                self.sql("holderi", "UPDATE profile SET data=? WHERE mint=?", (json.dumps({"top10_ex": 20.0, "shares": {} if b is None else {"exchange": b}}), M["MALI1"]))
            r = self.ocjene2(x)["MALI1"]
            o.add((round(r["ocjena"], 6), str(r["razlozi"])))
            c = self.cinj2("MALI1")
            self.assertEqual(c["stvarni"], c["stvarni_n"])
        self.assertEqual(len(o), 1)

    def test_the_reason_names_the_number_that_moved(self):
        """The raw count rises while the holders of more than crumbs leave."""
        def bjeze(p, ts):
            f = 1.0 if ts < NOW - 20 * D else 0.9
            return {k: [int(n * f), str(int(int(s) * f))] for k, (n, s) in p.items()}
        r = self.ocjene2(lambda: self.svako("NOVINE", bjeze))["NOVINE"]
        kod = [k for k, _n in r["razlozi"]]
        self.assertIn("rast_pravi_lose", kod)
        self.assertNotIn("rast_lose", kod)
        h = ocjenastr.cinjenice(self.det("NOVINE"))
        self.assertRegex(h, r"Promjena onih s više od sitniša</dt><dd><b[^>]*>[-−–]\d")
        self.assertEqual(T.kandidati({"rast": -.05, "rast_sirovi": -.04}, {"rast": 0.0}, {"rast": 1.0}, {"zasto": None})["losi"][0][1], "rast_lose")


# ---------- 3. a fact off for all, one gap -----------------------------------------------------------------------------------

class Praznine(Base):
    def test_switches(self):
        a = T.aktivni(None, {"x": 0.59, "y": 0.6})
        self.assertEqual((a["x"]["on"], a["y"]["on"]), (False, True))
        for i in range(7):
            self.assertFalse(a["x"]["on"], i)
            a = T.aktivni(a, {"x": 0.71, "y": 0.5})
        self.assertTrue(a["x"]["on"])
        self.assertTrue(a["y"]["on"])
        self.assertFalse(T.aktivni(a, {"x": 0.49, "y": 1})["x"]["on"])
        b = T.aktivni(T.aktivni(T.aktivni(None, {"x": 0}), {"x": 0.9}), {"x": 0.6})
        self.assertEqual(b["x"], {"on": False, "niz": 0})          # the days must follow each other

    def test_a_fact_most_lack_is_off_for_everybody(self):
        r = self.ocjene2(lambda: self.sql("holderi", "DELETE FROM vlasnici WHERE mint NOT IN (?,?)", (M["VELIKI"], M["MIRNI"])))
        c = self.cinj2("VELIKI")
        self.assertNotIn("stvarni", c["akt"])
        self.assertIsNotNone(c["stvarni"])
        self.assertFalse({k for x in r.values() for k, _n in x["razlozi"]} & {"stvarni", "stvarni_lose", "ostaju", "ostaju_lose"})
        self.assertNotEqual(r["MALI2"]["povjerenje"], O.NISKA)

    def test_one_gap_is_the_middle_and_marked(self):
        def bez():
            self.sql("holderi", "DELETE FROM vlasnici WHERE mint=?", (M["MIRNI"],))
        r = self.ocjene2(bez)["MIRNI"]
        c = self.cinj2("MIRNI")
        self.assertLessEqual({"stvarni", "tipicno"}, set(c["popunjeno"]))
        self.assertIsNone(c["stvarni"])
        self.assertEqual(r["povjerenje"], O.NISKA)
        self.assertFalse({k for k, _n in r["razlozi"]} & {"stvarni", "stvarni_lose", "ostaju", "tipicno"})
        h = ocjenastr.cinjenice(self.det("MIRNI"))
        self.assertIn("<li>Koliko tko drži</li>", h)
        self.assertNotIn("Drže više od 10", h)

    def test_too_little_is_no_score(self):
        w = T.tezine(set(T.UDIO[2]), 2)
        s = dict.fromkeys(w, 0.5)
        b = dict.fromkeys(w, 0.9)
        self.assertIsNotNone(T.presudi({}, b, w, s)["sirovo"])
        self.assertEqual(T.presudi({}, dict(b, stvarni=None, rasporeno=None), w, s)["bez"], O.NEMA)
        self.assertEqual(T.presudi({}, dict(b, stvarni=None, rast=None, ostaju=None), w, s)["bez"], O.NEMA)

    def test_an_old_bad_top_10_still_limits(self):
        def staro():
            self.sql("dugo", "UPDATE holder_info SET top10=NULL WHERE mint=?", (M["KUPLJEN"],))
        r = self.ocjene2()["KUPLJEN"]
        self.assertLessEqual(r["ocjena"], 35)
        self.assertEqual(r["razlozi"][0][0], "vlasnici_lose")
        w = T.tezine(set(T.UDIO[2]), 2)
        x = T.presudi({"top10": None, "top10_staro": 96}, dict.fromkeys(w, 1.0), w, dict.fromkeys(w, 0.5))
        self.assertEqual((x["granica"], x["zasto"]), (35.0, "vlasnici_lose"))


# ---------- 5. our wallets ----------------------------------------------------------------------------------------------------

class Nasi(Base):
    def test_full_read_and_top_20(self):
        r = self.ocjene2()
        self.assertEqual((self.det("PADA")["nasi"]["n"], self.det("PADA")["nasi"]["potpuno"]), (0, True))
        self.assertFalse([k for x in r.values() for k, _n in x["razlozi"] if k.startswith("nasi") and k.endswith("_lose")])
        self.ocjene2(lambda: self.sql("holderi", "DELETE FROM vlasnici"))
        self.assertIsNone(self.cinj2("PADA")["nasi"])               # nobody among the 20 largest: unknown, not zero
        self.assertNotIn("nasi", self.det("PADA"))

        def medju():
            self.sql("holderi", "DELETE FROM vlasnici")
            self.sql("holderi", "UPDATE snap SET owner='nas1' WHERE mint=? AND owner='PADA-v3'", (M["PADA"],))
        self.ocjene2(medju)
        self.assertEqual((self.det("PADA")["nasi"]["n"], self.det("PADA")["nasi"]["potpuno"]), (1, False))

    def test_a_whale_of_another_token_is_no_good_wallet(self):
        def kit(bez):
            def x():
                self.sql("wallets", "DELETE FROM copy_rank")
                self.sql("wallets", "CREATE TABLE IF NOT EXISTS veliki_holderi (wallet TEXT, mint TEXT, value_usd REAL, held_days REAL)")
                self.sql("wallets", "INSERT INTO veliki_holderi (wallet, mint, value_usd, held_days) VALUES ('PADA-v3', 'drugi', 60000, 31)")
                if bez:
                    self.sql("holderi", "DELETE FROM vlasnici")
                else:
                    self.sql("holderi", "UPDATE vlasnici SET nasi=? WHERE mint=?", (json.dumps({"abc": [vlasnici.STRPLJIV, 10 ** 13]}), M["PADA"]))
            return x
        for bez in (True, False):
            r = self.ocjene2(kit(bez))["PADA"]
            d = self.det("PADA")
            self.assertEqual((d["strpljivi"]["n"], d["strpljivi"]["potpuno"]), (1, not bez))
            self.assertEqual((d.get("nasi") or {"n": 0})["n"], 0)
            self.assertFalse([k for k, _n in r["razlozi"] if k.startswith("nasi")])
            h = ocjenastr.cinjenice(d)
            self.assertIn("Strpljivi veliki holderi", h)
            self.assertIn("Nismo provjerili kako trguju.", h)

    def test_who_counts(self):
        d = lambda n: os.path.join(self.d, n)   # noqa: E731
        w = sqlite3.connect(d("wallets.db"))
        w.executescript("CREATE TABLE IF NOT EXISTS veliki_holderi (wallet TEXT, mint TEXT, value_usd REAL, held_days REAL);"
                        "CREATE TABLE IF NOT EXISTS wallets (wallet TEXT PRIMARY KEY, labels TEXT);")
        k = {r[1] for r in w.execute("PRAGMA table_info(veliki_holderi)")}
        self.assertLessEqual({"wallet", "mint", "value_usd", "held_days"}, k)
        w.executemany("INSERT INTO veliki_holderi (wallet, mint, value_usd, held_days) VALUES (?,?,1e5,90)", [("kit", "A"), ("kit2", "A"), ("kit2", "B")])
        w.execute("INSERT INTO wallets (wallet, labels) VALUES ('nas2', '[\"bot\"]')")
        w.commit()
        w.close()
        c = sqlite3.connect(d("kol.db"))
        st = [r[1] for r in c.execute("PRAGMA table_info(kol_ids)")]
        self.assertIn("source", st)
        c.execute("INSERT INTO kol_ids (wallet, source) VALUES ('nas3', 'fomo')" if "handle" not in st else
                  "INSERT INTO kol_ids (handle, wallet, source) VALUES ('x', 'nas3', 'fomo')")
        c.commit()
        c.close()
        n = vlasnici.nasi_novcanici(d("wallets.db"), d("kol.db"), d("holderi.db"))
        self.assertIn("nas1", n)
        self.assertNotIn("nas2", n)            # a bad label
        self.assertNotIn("nas3", n)            # only the FOMO list knows it
        self.assertNotIn("kit", vlasnici.za_token(n, "A"))
        self.assertIn("kit", vlasnici.za_token(n, "B"))
        self.assertIn("kit2", vlasnici.za_token(n, "A"))

    def test_two_wallets_of_one_person_and_no_address(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE snap (mint, ts, rank, owner, acct, amount, pct, cls)")
        z = vlasnici.Zbirka(con, "m", NOW, {"a": ("osoba", 1, None), "b": ("osoba", 2, None)}, ["burza"], 6)
        z.stranica([("a", 5), ("b", 7), ("c", 9), ("burza", 10 ** 12), (None, 3), ("d", 0)])
        z.spremi(con, "das")
        r = con.execute("SELECT n, izuzeto, nasi FROM vlasnici").fetchone()
        self.assertEqual((r[0], r[1]), (3, str(10 ** 12)))
        self.assertEqual(list(json.loads(r[2]).values()), [[3, 12]])
        self.assertNotIn("osoba", "".join(con.iterdump()))


# ---------- 6. X ---------------------------------------------------------------------------------------------------------------

class Iks(Base):
    def x(self, tokeni=("VELIKI", "NOVINE"), klasa=()):
        with self.okolina(self.d):
            return spominjanja.iz_objava([{"mint": M[t], "symbol": t} for t in tokeni], NOW, os.path.join(self.d, "moc.db"), os.path.join(self.d, "kol.db"), klasa)

    def test_windows_end_with_the_data(self):
        r = self.x()
        v = r[M["VELIKI"]]
        self.assertEqual(v["do"], S.X_KRAJ // D * D - D)                   # the last whole day
        self.assertGreater(v["prozori"]["30"], v["prozori"]["7"])
        self.assertEqual([v["prozori"][k] for k in ("90", "180", "360")], [None] * 3)      # 45 days are not 90
        self.assertEqual(r[M["NOVINE"]], {"stanje": "netrazen"})
        self.sql("moc", "DELETE FROM posts WHERE token=?", (M["VELIKI"],))
        self.assertEqual(self.x()[M["VELIKI"]]["prozori"]["7"], 0)          # searched, nobody wrote
        self.sql("moc", "DELETE FROM posts WHERE ts / 86400 = ?", (S.X_KRAJ // D - 3,))
        r = self.x()[M["VELIKI"]]                                           # a day nobody read is a hole, not silence
        self.assertEqual((r["do"], r["prozori"]["30"]), ((S.X_KRAJ // D - 4) * D, 0))

    def test_a_reader_that_starts_again_small(self):
        a = S.X_KRAJ // D * D
        self.sql("moc", "UPDATE kv SET value=? WHERE key LIKE 's:%'", (str(NOW),))
        for d in range(S.X_KRAJ // D + 1, NOW // D + 1):
            self.sql("moc", "INSERT INTO posts SELECT id || ?, handle, ?, text, likes, retweets, views, followers, token, fetched_ts FROM posts LIMIT 2", (f"n{d}", d * D))
        self.assertLessEqual(self.x()[M["VELIKI"]]["do"], a)                # two posts a day are not a whole day

    def test_paid_accounts_and_shared_names(self):
        a = self.x()[M["VELIKI"]]["prozori"]["30"]
        h = self.sql("moc", "SELECT DISTINCT handle FROM posts WHERE token=? AND ts > ?", (M["VELIKI"], S.X_KRAJ - 20 * D))[0][0]
        with mock.patch("kol.shillers.x_handles", return_value=["@" + h.upper()]):
            r = self.x()[M["VELIKI"]]
        self.assertEqual((r["prozori"]["30"], r["placenih"]), (a - 1, 1))
        self.assertEqual(self.x(klasa=[("drugi", "Veliki")])[M["VELIKI"]], {"stanje": "nejasan"})
        self.assertEqual(spominjanja.nejasni([{"mint": "a", "symbol": "WEN"}, {"mint": "b", "symbol": "$arc"}, {"mint": "c", "symbol": "POPCAT"}]), {"a", "b"})

    def test_the_page_says_it(self):
        self.assertTrue(self.prolaz2())
        h = ocjenastr.cinjenice(self.det("VELIKI"))
        self.assertIn("Do 18.12.2026.", h)
        self.assertIn("Nakon toga nemamo potpune podatke", h)
        d = self.det("VELIKI")
        d["x"]["do"] = __import__("time").time() - D
        self.assertNotIn("Nakon toga", ocjenastr.cinjenice(d))
        self.assertNotIn("90 dana:</div><div><b", h)
        self.assertIn("<li>Spominjanja na X-u</li>", ocjenastr.cinjenice(self.det("NOVINE")))

    def pretraga(self, objave, now=NOW, pages=5):
        """The real veliki/moc.sweep for VELIKI alone over a source that holds `objave` [(ts, account)]."""
        from veliki import moc
        svi = sorted(objave, reverse=True)

        def get(q, cursor):
            k, od = int(cursor or 0), int(q.split("since_time:")[1])
            red = [x for x in svi if od <= x[0] <= now]
            return {"tweets": [{"id": f"p{t}-{h}", "createdAt": t, "text": "$VELIKI", "likeCount": 50, "viewCount": 900,
                                "author": {"userName": h, "followers": 10}} for t, h in red[k * 20:k * 20 + 20]],
                    "has_next_page": len(red) > k * 20 + 20, "next_cursor": str(k + 1)}
        con = moc.connect(os.path.join(self.d, "moc.db"))
        try:
            r = moc.sweep(con, [{"mint": M["VELIKI"], "symbol": "VELIKI"}], {"VELIKI": M["VELIKI"]}, now, get=get, pages=pages)
            self.assertEqual(r["searched"], 1, r)
        finally:
            con.close()

    def test_a_search_that_was_cut_short(self):
        self.sql("moc", "DELETE FROM posts")
        self.sql("moc", "DELETE FROM kv")
        self.pretraga([(NOW - i * 30 * D // 400 - 60, f"r{i}") for i in range(400)])
        v = self.x(("VELIKI",))[M["VELIKI"]]
        self.assertIsNone(v["prozori"]["30"])
        self.assertNotIn("30", v["najmanje"])                       # one search covers 29 whole days: not asked for 30
        self.pretraga([(NOW + 7 * D - i * 37 * D // 480 - 60, f"r{i}") for i in range(480)], NOW + 7 * D)
        with self.okolina(self.d):
            v = spominjanja.iz_objava([{"mint": M["VELIKI"], "symbol": "VELIKI"}], NOW + 7 * D, os.path.join(self.d, "moc.db"), os.path.join(self.d, "kol.db"))[M["VELIKI"]]
        self.assertIsNone(v["prozori"]["30"])
        h = ocjenastr.cinjenice(dict(self.det("VELIKI") or {}, x=dict(v, prozori={**v["prozori"], "30": None}, najmanje={"30": 100}), top10={"v": 15, "ts": NOW}))
        self.assertRegex(h, r"30 dana:</div><div><span>najmanje</span> <b[^>]*>100</b>")
        self.assertIn("nismo mogli pročitati sve objave", h)

    def test_a_token_first_searched_late(self):
        """Other tokens were read for months; this one was asked for once, 30 days back, before searches were written down."""
        self.sql("moc", "DELETE FROM posts")
        self.sql("moc", "DELETE FROM kv")
        dan = NOW // D * D
        red = [(f"d{i}", f"x{i}", dan - i * D // 8, "$DRUGI", "drugi", dan) for i in range(8 * 120)]
        red += [(f"v{i}", f"r{i}", dan - i * D - 60, "$VELIKI", M["VELIKI"], dan) for i in range(15)]
        for r in red:
            self.sql("moc", "INSERT INTO posts (id, handle, ts, text, token, fetched_ts, likes, views, retweets) VALUES (?,?,?,?,?,?,30,9,0)", r)
        self.sql("moc", "INSERT INTO kv VALUES (?,?)", (f"s:{M['VELIKI']}", str(dan)))
        v = self.x(("VELIKI",))[M["VELIKI"]]
        self.assertEqual((v["prozori"]["30"], v["prozori"]["90"], v["najmanje"]), (15, None, {}))
        # the same search with a full first page is not trusted to the end
        for i in range(30):
            self.sql("moc", "INSERT INTO posts (id, handle, ts, text, token, fetched_ts, likes, views, retweets) VALUES (?,?,?,'$VELIKI',?,?,30,9,0)",
                     (f"w{i}", f"w{i}", dan - i * 3600 - 60, M["VELIKI"], dan))
        v = self.x(("VELIKI",))[M["VELIKI"]]
        self.assertEqual((v["prozori"]["7"], v["prozori"]["30"]), (None, None))
        self.assertGreaterEqual(v["najmanje"]["30"], 40)

    def test_unreadable_posts_cost_no_score(self):
        with open(os.path.join(self.d, "moc.db"), "r+b") as f:
            f.write(b"x" * 5000)
        self.assertTrue(self.prolaz2(), self.log)
        self.assertIn("spominjanja se ne mogu pročitati", "\n".join(self.log))
        self.assertNotIn("x", self.det("VELIKI"))
        self.assertIn("<li>Spominjanja na X-u</li>", ocjenastr.cinjenice(self.det("VELIKI")))

    def test_the_loudest_accounts_are_left_out_first_and_the_list_stays(self):
        glasni = [r[0] for r in self.sql("moc", "SELECT handle FROM posts WHERE token=? GROUP BY 1 ORDER BY COUNT(*) DESC, 1 LIMIT 1", (M["VELIKI"],))][0]
        placeni = [f"@aaa{i:03d}" for i in range(120)] + [glasni]
        con = O.connect(os.path.join(self.d, "ocjena.db"))
        self.addCleanup(con.close)
        moc, kol = os.path.join(self.d, "moc.db"), os.path.join(self.d, "kol.db")
        with mock.patch("kol.shillers.x_handles", return_value=placeni), mock.patch("kol.bots.handles", return_value={"robot1"}):
            r = spominjanja.za_izuzeti(con, [{"mint": M["VELIKI"]}], moc, kol)
        self.assertEqual((r[0], len(r)), (glasni.lower(), 122))
        self.assertIn("robot1", r)
        q = spominjanja.upit("VELIKI", M["VELIKI"], r)
        self.assertIn(f"-from:{glasni.lower()}", q)
        self.assertLessEqual(len(q), spominjanja.UPIT_MAX)
        with mock.patch("kol.shillers.x_handles", return_value=[]):
            self.assertEqual(spominjanja.za_izuzeti(con, [], moc, kol), r)

    def test_the_price_in_the_note(self):
        """60 tokens for 100 days: what the owner is asked to approve is what the code spends."""
        import datetime as dt
        import urllib.parse as up

        def get(url, _k):
            q = {a: b[0] for a, b in up.parse_qs(up.urlsplit(url).query).items()}
            a, b = (dt.date.fromisoformat(q[x][:10]) for x in ("start_time", "end_time"))
            return {"data": [{"start": (a + dt.timedelta(days=i)).isoformat() + "T00:00:00Z", "tweet_count": 1} for i in range((b - a).days)]}
        tok = [{"mint": f"{i}" * 8, "symbol": f"TOKEN{i}X", "rodjen": NOW - 1000 * D} for i in range(100, 160)]
        n = []
        with self.okolina(self.d):
            for d in range(70):
                n.append(spominjanja.prolaz(tok, NOW + d * D, os.path.join(self.d, "ocjena.db"), lambda *_: None, get, "x", True, spavaj=lambda _s: None))
        mjesec = sum(n[36:66]) * spominjanja.CIJENA
        self.assertAlmostEqual(mjesec, 3.0, places=2)
        with open(prekidaci.CFG, encoding="utf-8") as f:
            opis = json.load(f)["ocjena"]["_x_brojanje"]
        self.assertIn("about 3.00 $ a month", opis)
        self.assertNotIn("1.30", opis)

    def brojac(self, **k):
        zvano = []

        def get(url, kljuc):
            import datetime as dt
            import urllib.parse as up
            q = {a: b[0] for a, b in up.parse_qs(up.urlsplit(url).query).items()}
            zvano.append(q)
            a, b = (dt.date.fromisoformat(q[x][:10]) for x in ("start_time", "end_time"))
            return {"data": [{"start": (a + dt.timedelta(days=i)).isoformat() + "T00:00:00Z", "tweet_count": 10} for i in range((b - a).days)]}
        with self.okolina(self.d):
            n = spominjanja.prolaz([{"mint": M["VELIKI"], "symbol": "VELIKI", "rodjen": NOW - 1000 * D}], k.pop("now", NOW), os.path.join(self.d, "ocjena.db"),
                                   lambda *_: None, k.pop("get", get), k.pop("kljuc", "x"), spavaj=lambda _s: None, **k)
        return n, zvano

    def test_official_counts(self):
        n, z = self.brojac(ukljuceno=True)
        self.assertEqual(n, 12)                                        # 360 days in pieces of 31
        self.assertTrue(all(len(q["query"]) <= 1024 and "-is:retweet" in q["query"] for q in z))
        con = sqlite3.connect(os.path.join(self.d, "ocjena.db"))
        self.addCleanup(con.close)
        b = spominjanja.brojanja(con, M["VELIKI"], NOW)
        self.assertEqual(b["prozori"], {"7": 70, "30": 300, "90": 900, "180": 1800, "360": 3600})
        self.assertAlmostEqual(b["x_rast"], 0)
        self.assertIsNone(spominjanja.brojanja(con, M["VELIKI"], NOW + 20 * D))
        self.assertEqual(self.brojac(ukljuceno=True)[0], 0)              # read again only after six days
        self.assertEqual(self.brojac(ukljuceno=True, now=NOW + 6 * D)[0], 1)

    def test_the_cap_and_the_booking(self):
        with mock.patch.object(spominjanja, "STROP_USD", 0.03):
            self.assertEqual(self.brojac(ukljuceno=True)[0], 3)

        def pad(*_a):
            raise OSError("x")
        self.sql("ocjena", "DELETE FROM x_trosak")
        self.sql("ocjena", "DELETE FROM spominjanja")
        self.assertEqual(self.brojac(ukljuceno=True, get=pad)[0], 1)
        self.assertEqual(self.sql("ocjena", "SELECT usd, stanje FROM x_trosak"), [(0.01, "greska")])

    def test_off_is_nothing(self):
        def pad(*_a):
            raise AssertionError("poziv")
        self.assertEqual(self.brojac(get=pad)[0], 0)
        with mock.patch.dict(os.environ):
            os.environ.pop(spominjanja.KLJUC, None)
            self.assertEqual(self.brojac(ukljuceno=True, kljuc=None, get=pad)[0], 0)


# ---------- 7, 8. sources and the sample ---------------------------------------------------------------------------------------

class Izvori(Base):
    def test_sources_are_not_joined(self):
        def x():
            self.sql("public", "DELETE FROM coin_hist WHERE mint=? AND ts > ?", (M["MIRNI"], NOW - 20 * D))
            self.sql("kvaliteta", "UPDATE klasa_dan SET holderi=holderi*3 WHERE mint=?", (M["MIRNI"],))
        self.ocjene2(x)
        r = self.cinj2("MIRNI")["rast"]
        self.assertTrue(r is None or abs(r) < 0.2, r)

    def test_a_pool_larger_than_its_liquidity_is_a_holder(self):
        self.ocjene2()
        a = self.cinj2("MIRNI")["top10"]

        def x():
            self.sql("holderi", "INSERT INTO profile (mint, ts, data) VALUES (?,?,?)", (M["MIRNI"], NOW - H, json.dumps({"shares": {"lp": 60, "exchange": 1}, "top10_ex": 19})))
        self.ocjene2(x)
        self.assertGreater(self.cinj2("MIRNI")["top10"], a + 30)

    def test_liquidity_only_says_what_is_a_pool(self):
        def x(lp, f=1.0, zna=True):
            def g():
                self.sql("holderi", "UPDATE profile SET data=? WHERE mint=?", (json.dumps({"shares": {"lp": lp, "exchange": 1}, "top10_ex": 19}), M["MIRNI"]))
                self.sql("zapis", "UPDATE zapis SET liq=? WHERE mint=?", (2.6e6 * f if zna else None, M["MIRNI"]))
                self.sql("public", "UPDATE coins SET liq=? WHERE mint=?", (2.6e6 * f if zna else None, M["MIRNI"]))
                self.sql("public", "UPDATE coin_hist SET liq=? WHERE mint=?", (2.6e6 * f if zna else None, M["MIRNI"]))
                if not zna:
                    self.sql("kvaliteta", "UPDATE klasa SET liq=NULL WHERE mint=?", (M["MIRNI"],))
                    self.sql("midcap", "UPDATE zdravlje SET cinj='{}' WHERE mint=?", (M["MIRNI"],))
                    self.sql("midcap", "UPDATE tokens SET liq=NULL WHERE mint=?", (M["MIRNI"],))
                    self.sql("dugo", "UPDATE tokens SET liquidity=NULL WHERE mint=?", (M["MIRNI"],))
            return g
        o = []
        for f in (1, 0.5, 0.1):
            r = self.ocjene2(x(7, f))["MIRNI"]
            o.append(round(r["ocjena"], 6))
            self.assertEqual(self.det("MIRNI")["top10"]["v"], 19)
        self.assertEqual(len(set(o)), 1)
        lose = self.ocjene2(x(40))["MIRNI"]
        self.assertEqual(self.cinj2("MIRNI")["top10"], 59)
        self.assertLess(lose["ocjena"], o[0])
        # an old profile is compared with the liquidity of its own day, not with today's
        def davno():
            x(40)()
            self.sql("holderi", "DELETE FROM profile WHERE mint=? AND ts > ?", (M["MIRNI"], NOW - 9 * D))
            self.sql("public", "UPDATE coin_hist SET liq=2e7 WHERE mint=? AND ts < ?", (M["MIRNI"], NOW - 8 * D))
        self.ocjene2(davno)
        self.assertEqual(self.cinj2("MIRNI")["top10"], 19)
        ne = self.ocjene2(x(40, zna=False))["MIRNI"]
        self.assertIsNone(self.cinj2("MIRNI")["liq"])
        self.assertIn("rasporeno", self.cinj2("MIRNI")["strop"])
        self.assertLess(ne["ocjena"], o[0])                # not knowing is no better than a proven pool
        self.assertNotIn("rasporeno", [k for k, _n in ne["razlozi"]])
        self.assertNotIn("top10", self.det("MIRNI"))

    def test_the_sample(self):
        rg, u = random.Random(1), []
        for i in range(4000):
            u.append((20, 1, 5 if rg.random() < 0.8 else 3))
        u += [(20, 5, 5)] * 900 + [(2, 1, 5)] * 900                       # newcomers and crumbs are not asked
        self.assertAlmostEqual(vlasnici.ostali(u, 5, 1, 10), 0.8, delta=0.03)
        self.assertIsNone(vlasnici.ostali(u[:20], 5, 1, 10))

    def test_sizes(self):
        rg = random.Random(2)
        x = [int(2 ** rg.gauss(20, 3)) + 1 for _ in range(20000)]
        p = {}
        for a in x:
            q = p.setdefault(vlasnici.pojas(a), [0, 0])
            q[0] += 1
            q[1] += a
        for prag in (2 ** 18, 3 * 2 ** 19):
            v = sorted(a for a in x if a >= prag)
            self.assertAlmostEqual(vlasnici.broj_od(p, prag) / len(v), 1, delta=0.03)
            self.assertAlmostEqual(vlasnici.medijan_od(p, prag) / v[len(v) // 2], 1, delta=0.06)
            self.assertAlmostEqual(vlasnici.prosjek_od(p, prag) / (sum(v) / len(v)), 1, delta=0.06)

    def test_no_address_in_our_database_the_log_or_the_page(self):
        self.assertTrue(self.prolaz2(provjere=True))
        con = sqlite3.connect(os.path.join(self.d, "ocjena.db"))
        self.addCleanup(con.close)
        sve = "\n".join(con.iterdump()) + "\n".join(self.log) + ocjenastr.cinjenice(self.det("VELIKI"))
        for x in ("nas0", "VELIKI-v1", "VELIKI-1", "BURZA"):
            self.assertNotIn(x, sve)


# ---------- 9. the new way of reading holders --------------------------------------------------------------------------------------

class Lanac2:
    """getAccountInfo, getProgramAccountsV2 and the old getTokenAccounts over the same holders."""

    def __init__(self, tokeni, po=100, krug=False, manjka=0):
        self.t, self.po, self.krug, self.manjka, self.zvano = tokeni, po, krug, manjka, []

    def __call__(self, metoda, params):
        self.zvano.append(metoda)
        if metoda == "getTokenAccounts":
            v, k = self.t[params["mint"]], int(params.get("cursor") or (int(params.get("page") or 1) - 1))
            return {"result": {"token_accounts": [{"owner": o, "amount": a} for o, a in v[k * 1000:(k + 1) * 1000]],
                               **({"cursor": str(k + 1)} if k * 1000 < len(v) else {})}}
        if metoda == "getAccountInfo":
            b = bytearray(82)
            b[44] = 6
            return {"result": {"value": {"owner": popis.TOKEN_PROGRAMI[0], "data": [base64.b64encode(bytes(b)).decode(), "base64"]}}}
        o = params[1]
        v = self.t[o["filters"][0]["memcmp"]["bytes"]]
        k = int(o.get("paginationKey") or 0)
        red = v[self.manjka:][k * self.po:(k + 1) * self.po]
        kraj = (k + 1) * self.po >= len(v)
        # empty accounts are in the answer too, and a page may be short
        acc = [{"account": {"data": [base64.b64encode(int(x[1:]).to_bytes(32, "big") + a.to_bytes(8, "little")).decode(), "base64"]}} for x, a in red + [("o0", 0)]]
        return {"result": {"accounts": acc, "paginationKey": "0" if self.krug else None if kraj else str(k + 1)}}


class Citac(P1.Base):
    def drz(self, n):
        return [(f"o{i + 1}", 10 ** 6 * (i + 1)) for i in range(n)]

    def ukljuci(self, on=True):
        x = mock.patch.object(popis, "_v2", lambda: on)
        x.start()
        self.addCleanup(x.stop)

    def broji(self, **k):
        z = Lanac2({P1.WIF: self.drz(950)}, **k)
        return popis.broji_v2(P1.WIF, z, self.sat, 100, 100, lambda s: None), z

    def test_reads_to_the_end(self):
        b, z = self.broji()
        self.assertEqual((b["n"], b["kraj"], b["kredita"]), (950, "kraj", 11))
        self.assertEqual(z.zvano[0], "getAccountInfo")

    def test_a_circle_is_an_error(self):
        b, _z = self.broji(krug=True)
        self.assertEqual(b["kraj"], "greska")

    def test_caps_and_the_book(self):
        z = Lanac2({P1.WIF: self.drz(950)})
        b = popis.broji_v2(P1.WIF, z, self.sat, 100, 5, lambda s: None)
        self.assertEqual((b["kraj"], len(z.zvano)), ("strop", 5))
        z = Lanac2({P1.WIF: self.drz(950)})
        self.assertEqual(popis.broji_v2(P1.WIF, z, self.sat, 100, 100, lambda s: None, lambda k: False)["kraj"], "knjiga")
        self.assertEqual(z.zvano, [])

    def test_off_uses_only_the_old_way(self):
        self.ukljuci(False)
        z = Lanac2({P1.TROLL: self.drz(2400), P1.WIF: self.drz(4100)})
        self.assertEqual(self.go(z), 0)
        self.assertEqual(set(z.zvano), {"getTokenAccounts"})
        con = sqlite3.connect(self.p["holderi_db"])
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT nacin, n FROM vlasnici ORDER BY n").fetchall(), [("das", 2400), ("das", 4100)])

    def test_first_both_then_the_new_way_for_the_whole_list(self):
        self.ukljuci()
        x = mock.patch.object(popis, "_lista", lambda: [{"mint": P1.BONK, "symbol": "BONK"}])
        x.start()
        self.addCleanup(x.stop)
        tok = {P1.TROLL: self.drz(2400), P1.WIF: self.drz(4100), P1.BONK: self.drz(300)}
        z = Lanac2(tok, po=1000)
        self.assertEqual(self.go(z), 0)
        self.assertEqual(z.zvano.count("getAccountInfo"), 1)
        self.assertIn("slažu se", "\n".join(self.lines))
        self.sat.t = NOWP + 7 * D
        self.zapis({P1.TROLL: (2500, "jup"), P1.WIF: (4200, "jup"), P1.BONK: (300, "jup")})
        z = Lanac2(tok, po=1000)
        self.assertEqual(self.go(z), 0)
        self.assertNotIn("getTokenAccounts", z.zvano)
        self.assertEqual(z.zvano.count("getAccountInfo"), 3)

    def test_the_comparison_does_not_wait_for_a_token_to_be_due(self):
        tok = {P1.TROLL: self.drz(5200), P1.WIF: self.drz(6100)}
        self.zapis({P1.TROLL: (5200, "jup"), P1.WIF: (6100, "jup")})
        self.assertEqual(self.go(Lanac2(tok)), 0)
        self.assertEqual(len(self.knjiga()), 2)
        self.ukljuci()
        self.sat.t = NOWP + 3600
        z = Lanac2(tok, po=1000)
        self.go(z)
        self.assertEqual(z.zvano, [])                                         # the same night: nothing is read twice
        self.sat.t = NOWP + D
        self.go(z)
        self.assertEqual(z.zvano.count("getAccountInfo"), 1)
        self.assertEqual([r[0] for r in self.knjiga()].count(P1.TROLL), 2)    # only the smaller one, before its week is over
        self.assertEqual(len(self.knjiga()), 3)
        z.zvano.clear()
        self.sat.t = NOWP + 2 * D
        self.go(z)
        self.assertEqual(z.zvano, [])                                         # compared: back to once a week

    def test_only_the_deep_set_is_published(self):
        """The new way reads the whole list, but no public holder number may change its source because of it."""
        self.ukljuci()
        x = mock.patch.object(popis, "_lista", lambda: [{"mint": P1.BONK, "symbol": "BONK"}])
        x.start()
        self.addCleanup(x.stop)
        popis._v2_upisi(self.p["holderi_db"], {"ok": True, "ts": int(NOWP)})
        dano = []
        with mock.patch.object(popis, "objavi_iz_knjige", side_effect=lambda now, p, log, skup: dano.append({c["mint"] for c in skup})):
            cfg = popis.config
            with mock.patch.object(popis, "config", lambda *a, **k: dict(cfg(*a, **k), objavi=True)):
                self.go(Lanac2({P1.TROLL: self.drz(2400), P1.WIF: self.drz(4100), P1.BONK: self.drz(300)}, po=1000))
        self.assertEqual(len(dano), 2)
        self.assertTrue(all(P1.BONK not in d and P1.TROLL in d for d in dano), dano)

    def test_counts_that_disagree(self):
        self.ukljuci()
        self.go(Lanac2({P1.TROLL: self.drz(2400), P1.WIF: self.drz(4100)}, po=1000, manjka=400))
        self.assertIn("ne slažu se", "\n".join(self.lines))
        self.assertTrue(all(r[4] == popis.GOTOV for r in self.knjiga()))
        self.sat.t += D
        z = Lanac2({P1.TROLL: self.drz(2400), P1.WIF: self.drz(4100)})
        self.go(z)
        self.assertNotIn(popis.V2, z.zvano)


NOWP = P1.NOW


# ---------- 10-12. switches, versions, isolation --------------------------------------------------------------------------------------

class Prekidaci(Base):
    def test_shipped_state(self):
        self.assertEqual(prekidaci.prikaz(), 1)
        self.assertIs(prekidaci.ukljucen("holderi_v2"), True)      # the owner's yes of 25 Dec
        self.assertIs(prekidaci.ukljucen("x_brojanje"), False)
        p = os.path.join(self.d, "c.json")
        for v, ok in ((True, True), ("true", False), (1, False), (None, False)):
            with open(p, "w") as f:
                json.dump({"ocjena": {"holderi_v2": v}}, f)
            self.assertIs(prekidaci.ukljucen("holderi_v2", p), ok)
        self.assertIs(prekidaci.ukljucen("holderi_v2", p + "x"), False)
        with self.okolina(self.d):
            self.assertEqual(T.dohvati_x(NOW), 0)

    def test_versions_do_not_mix(self):
        self.assertTrue(self.prolaz())
        prije = self.sql("ocjena", "SELECT * FROM dan WHERE verzija=1 ORDER BY mint"), self.sql("ocjena", "SELECT * FROM sada ORDER BY mint")
        self.assertTrue(self.prolaz2())
        self.assertEqual((self.sql("ocjena", "SELECT * FROM dan WHERE verzija=1 ORDER BY mint"), self.sql("ocjena", "SELECT * FROM sada ORDER BY mint")), prije)
        cisto = self.sql("ocjena", "SELECT mint, ocjena FROM dan WHERE verzija=2 ORDER BY mint")
        self.sql("ocjena", "UPDATE dan SET dan='2026-12-24', sirovo=0 WHERE verzija=2")
        self.sql("ocjena", "UPDATE dan SET verzija=3 WHERE verzija=2")
        self.assertTrue(self.prolaz2())
        self.assertEqual(self.sql("ocjena", "SELECT mint, ocjena FROM dan WHERE verzija=2 AND dan=? ORDER BY mint", (DAN,)), cisto)
        self.assertTrue(self.prolaz2())                                       # the same day twice
        self.assertIn("već izračunato", self.log[-1])

    def test_which_one_is_shown(self):
        self.assertTrue(self.prolaz() and self.prolaz2())
        with self.okolina(self.d):
            self.assertEqual(ocjenastr.stanje(NOW)["verzija"], 1)
            with mock.patch.object(prekidaci, "prikaz", lambda path=None: 2):
                self.assertEqual(ocjenastr.stanje(NOW)["verzija"], 2)
                self.assertEqual(ocjenastr.stanje(NOW + 9 * D)["svjeze"], False)
                self.assertTrue(T.v1_jos(NOW))
                self.assertTrue(T.v1_jos(NOW + 29 * D))
                self.assertFalse(T.v1_jos(NOW + 31 * D))
                self.sql("ocjena", "DELETE FROM sada2")
                r = ocjenastr.stanje(NOW)                    # never back to the first one
                self.assertEqual((r["verzija"], r["svjeze"], r["red"]), (2, False, {}))

    def test_a_thin_day_never_brings_the_first_version_back(self):
        self.assertTrue(self.prolaz() and self.prolaz2())
        with self.okolina(self.d), mock.patch.object(prekidaci, "prikaz", lambda path=None: 2):
            dobar = ocjenastr.stanje(NOW)
            self.assertTrue(dobar["zadano"])
            with mock.patch.dict(T.PRAG, ocijenjeno_ostaje=1.1), mock.patch.object(TP, "provjere"):
                log = []
                self.assertTrue(T.prolaz(NOW + D, p=self.putevi(), log=log.append, ver=2), log)
            self.assertIn("zadnji dobar dan", "\n".join(log))
            self.assertEqual(ocjenastr.stanje(NOW + D), dobar)                 # the last good day stays
            self.assertFalse(ocjenastr.stanje(NOW + 5 * D)["svjeze"])           # until it is too old
            pok = json.loads(self.sql("ocjena", "SELECT v FROM kv WHERE k='pokrivenost2'")[0][0])
            self.sql("ocjena", "UPDATE kv SET v=? WHERE k='pokrivenost2'", (json.dumps(dict(pok, zadano=False)),))
            r = ocjenastr.stanje(NOW)
            self.assertEqual((r["verzija"], r["svjeze"], r["red"]), (2, False, {}))
            h = tokens.page({"t": "najveci"}, now=NOW, d=midcaplist.load(NOW), raspon=[])[1]
            self.assertNotRegex(h.lower(), "lako se prodaje|teško se prodaje|gubitak pri prodaji")
            self.assertIn(ocjenastr.NEMA_IZRACUNA, h)
            m = ocjenastr.page()[1]
            self.assertIn("Tko ga drži.", m)
            self.assertNotIn("Možeš li ga prodati", m)

    def test_failures_change_nothing(self):
        self.assertTrue(self.prolaz2())
        prije = self.sql("ocjena", "SELECT * FROM sada2 ORDER BY mint")
        os.remove(os.path.join(self.d, "holderi.db"))
        self.sql("ocjena", "UPDATE dan SET dan='2026-12-24'")
        self.assertFalse(self.prolaz2())
        self.assertEqual(self.sql("ocjena", "SELECT * FROM sada2 ORDER BY mint"), prije)

    def test_demo_chooses_the_same(self):
        from dugo import run
        with self.okolina(self.d):
            def bira():
                con = T1.dstore.connect(os.environ["DUGO_DB"])
                try:
                    return run.rank(con, run.config(), NOW)
                finally:
                    con.close()
            prije = bira()
        self.prolaz2()
        with self.okolina(self.d):
            self.assertEqual(bira(), prije)

    def test_version_3(self):
        with self.okolina(self.d):
            con = O.connect()
            con.executescript(spominjanja.SCHEMA)
            dan = [r[0] for r in con.execute("WITH RECURSIVE d(x, i) AS (SELECT date(?, '-1 day'), 0 UNION ALL SELECT date(x, '-1 day'), i+1 FROM d WHERE i < 120) SELECT x FROM d", (DAN,))]
            for i, m in enumerate(M.values()):
                con.executemany("INSERT INTO spominjanja VALUES (?,?,'x',?)", [(m, d, (i + 1) * (3 if k < 28 and i == 0 else 1)) for k, d in enumerate(dan)])
            con.commit()
            con.close()
        self.assertTrue(self.prolaz2(ver=3), self.log)
        with self.okolina(self.d):
            r = T.citaj(NOW)
        self.assertEqual(r["verzija"], 3)
        self.assertLessEqual({"x_rast", "x_kolicina"}, set(r["aktivni"]))
        self.assertIn("Brojimo objave, a ne ljude.", ocjenastr.cinjenice(self.det("VELIKI")))
        self.assertIn("Priča li se o njemu na X-u.", [n for n, _t in ocjenastr.dijelovi2(r["aktivni"])])
        self.assertNotIn("Gdje je X?", [p for p, _o in ocjenastr.pitanja2(r["aktivni"])])

    def test_checks_run_once(self):
        self.assertTrue(self.prolaz2(provjere=True))
        self.assertIn("prvi ispis", "\n".join(self.log))
        self.assertEqual(sorted(r[0] for r in self.sql("ocjena", "SELECT vrsta FROM test WHERE verzija=2")), ["prvi_ispis", "unatrag"])
        self.sql("ocjena", "UPDATE dan SET dan='2026-12-24'")
        self.assertTrue(self.prolaz2(provjere=True))
        self.assertNotIn("prvi ispis", "\n".join(self.log))


class Naprijed(unittest.TestCase):
    def baza(self, veza):
        """The made-up history of version 1's own check, as rows of version 2."""
        import datetime as dt
        d = T1.tempfile.mkdtemp(dir=T1.TMP)
        self.addCleanup(shutil.rmtree, d, True)
        con = O.connect(os.path.join(d, "o.db"))
        self.addCleanup(con.close)
        rg, dan0 = random.Random(3), dt.date(2027, 1, 1)
        for i in range(60):
            snaga, px = i / 59, 1.0
            for t in range(0, 200):
                px *= 1 + (veza * (snaga - 0.5) * 0.02) + rg.gauss(0, 0.03)
                for v, o in ((2, 100 * snaga), (1, 50.0 + rg.random())):
                    con.execute("INSERT INTO dan (mint, dan, verzija, izvor, ulaz, cinj, a, b, d, ocjena, px, mc, liq, vol, holderi) VALUES (?,?,?,'posao',1,?,?,?,?,?,?,?,?,?,?)",
                                (f"m{i}", (dan0 + dt.timedelta(days=t)).isoformat(), v, json.dumps({"akt": ["rast"] if t > 20 else ["rast", "nasi"], "stvarni_n": 100 + i}),
                                 snaga, rg.random(), rg.random(), o, px, 1e7 * (1 + rg.random()), 1e6, 1e5, 9000 + i))
        con.commit()
        return con

    def test_planted_link_beside_the_first_version(self):
        r = TP.naprijed(self.baza(1), 30, "2027-07-15", 2)
        self.assertGreater(r["px"]["usporedba"]["dio_a"], 0.3)
        self.assertLess(abs(r["px"]["usporedba"]["ocjena_1"]), 0.3)
        self.assertIn("stvarni", r)
        self.assertEqual(r["ulaza"], 21)          # weekly from 22 January: the days with another list of facts are left out

    def presude(self, dan_promjene, dani):
        import datetime as dt
        con = self.baza(1)
        put = con.execute("PRAGMA database_list").fetchone()[2]
        dan0 = dt.date(2027, 1, 1)
        con.execute("UPDATE dan SET cinj=json_set(cinj, '$.akt', json(CASE WHEN dan < ? THEN '[\"rast\"]' ELSE '[\"nasi\",\"rast\"]' END))",
                    ((dan0 + dt.timedelta(days=dan_promjene)).isoformat(),))
        for v in ("prvi_ispis", "unatrag"):
            con.execute("INSERT INTO test VALUES (1,?,2,0,'{}')", (v,))
        con.commit()
        out = []
        for d in dani:
            x = dan0 + dt.timedelta(days=d)
            # the days after x are not written yet on that day
            with mock.patch.object(TP, "_popis", lambda c, v, do, x=x, f=TP._popis: f(c, v, min(do, x.isoformat()))):
                TP.provjere(int(dt.datetime(x.year, x.month, x.day, 12, tzinfo=dt.timezone.utc).timestamp()), put, {}, lambda *_: None)
            out.append([json.loads(r) for (r,) in con.execute("SELECT rez FROM test WHERE vrsta='presuda' AND prozor_d=30 ORDER BY ts")])
        return out

    def test_a_changed_list_of_facts_gets_its_own_verdict(self):
        prije, poslije, jos = self.presude(60, (125, 185, 195))
        self.assertEqual(prije, [])                                      # day 120 counts from day 60, not from the first one
        self.assertEqual(len(poslije), 1)
        self.assertGreaterEqual(poslije[0]["px"]["prozora"], 3)
        self.assertTrue(poslije[0]["px"]["prolazi"])
        self.assertEqual(len(jos), 1)                                    # once
        self.assertEqual(len(self.presude(500, (125,))[0]), 1)            # nothing changed: the first version's day

    def test_too_few_days_is_no_verdict(self):
        import datetime as dt
        f = TP.naprijed
        pusto = lambda con, w, danas, *a, **k: dict(f(con, w, danas, *a, **k), px={"prozora": 1}) if danas < "2027-05-20" else f(con, w, danas, *a, **k)   # noqa: E731
        with mock.patch.object(TP, "naprijed", pusto):
            a, b = self.presude(500, (125, (dt.date(2027, 5, 21) - dt.date(2027, 1, 1)).days))
        self.assertEqual((a, len(b)), ([], 1))

    def test_noise(self):
        self.assertFalse(TP.naprijed(self.baza(0), 30, "2027-07-15", 2)["px"].get("prolazi"))


# ---------- 13-15. words ---------------------------------------------------------------------------------------------------------------

class Rijeci(Base):
    def setUp(self):
        super().setUp()
        k = self.okolina(self.d)
        k.__enter__()
        self.addCleanup(k.__exit__)
        with mock.patch.object(TP, "provjere"):
            self.assertTrue(T.prolaz(NOW, log=lambda *_: None))
        self.st = T.citaj(NOW)
        x = mock.patch.object(ocjenastr, "stanje", lambda now=None, path=None: self.st)
        x.start()
        self.addCleanup(x.stop)

    def svi(self):
        akt = set(T.UDIO[3])
        for p, o in ocjenastr.dijelovi2(akt) + ocjenastr.pitanja2(set(), S.X_KRAJ) + ocjenastr.pitanja2(set()):
            yield p
            yield from o
        for a in ({"rast"}, {"rast", "stvarni"}):
            for p, o in ocjenastr.dijelovi2(a, 0.0) + ocjenastr.dijelovi2(a, 1.0):
                yield p
                yield from o

    def test_nothing_promised_and_no_share(self):
        for t in [*self.svi(), *(t for x in (T.RAZLOG, T.KRATKO) for v in x.values() for t in v)]:
            self.assertNotRegex(re.sub(r"\d\d\.\d\d\.\d{4}\.", "", t), r"%|\d")
            self.assertNotRegex(t, "predviđa|predict")
        h = ocjenastr.page()[1]
        self.assertRegex(h, r"Je li dokazano\?</h2><p><span>Nije\.")
        for t in (h, ocjenastr.kartica(M["VELIKI"], None, NOW)):
            for i in [x.start() for x in re.finditer("predviđa", t)]:
                self.assertRegex(t[max(0, i - 4):i], r"\bne $")
        self.assertEqual(h.count("okazano"), 1)

    def test_only_active_facts_are_named(self):
        t = str(ocjenastr.dijelovi2({"rast", "rasporeno", "trguje"}))
        self.assertIn("Raste li", t)
        for x in ("Ostaju li", "sitniša", "koje pratimo", "vrijeme", "X-u"):
            self.assertNotIn(x, t)

    def test_the_parts_stand_in_the_order_of_their_weight(self):
        """What the first weeks look like: full reads for a few tokens only."""
        for akt in ({"rast", "rasporeno", "najveci", "trguje", "starost"}, set(T.UDIO[2]), set(T.UDIO[3]), {"rast", "rasporeno", "trguje"}):
            w, po = T.tezine(akt, 3 if "x_rast" in akt else 2), {}
            for k, x in w.items():
                po[T.DIO[k]] = po.get(T.DIO[k], 0) + x
            ime = {"Tko ga drži.": "b", "Živi li token.": "d", "Priča li se o njemu na X-u.": "c"}
            red = [po[ime.get(n, "a")] for n, _t in ocjenastr.dijelovi2(akt, 0.1)]
            self.assertEqual([round(x, 6) for x in red], sorted((round(x, 6) for x in red), reverse=True))
        d = ocjenastr.dijelovi2({"rast", "rasporeno", "najveci", "trguje", "starost"}, 0.1)
        self.assertEqual(d[0][0], "Tko ga drži.")
        self.assertNotIn("Koliko ga ljudi stvarno drži.", [n for n, _t in d])

    def test_the_token_page_does_not_contradict_the_card(self):
        from ui import pages
        self.assertGreater(self.det("VELIKI")["nasi"]["n"], 0)
        with mock.patch.object(pages.data, "sightings", return_value=[]):
            h = pages._smart_html(M["VELIKI"], {}, NOW)
        self.assertNotIn("Nijedan novčanik", h)
        self.assertIn("nijednu kupnju", h)
        k = ocjenastr.cinjenice(self.det("VELIKI"))
        self.assertIn('href="#pratimo">Zabilježene kupnje', k)

    def test_every_segment_has_english(self):
        d = self.det("VELIKI")
        dd = [d, self.det("BEZTOP"), dict(d, ostaju={"v": None, "od": __import__("time").time() - D}, x={"stanje": "nejasan"}, nasi={"n": 1, "potpuno": False, "ts": NOW, "udio": .1},
                   strpljivi={"n": 2, "potpuno": False, "ts": NOW}, pravi={"v": -.1, "ts": NOW}), dict(d, x={"stanje": "ima", "do": NOW, "prozori": {"7": 3}, "najmanje": {"30": 90}}),
              dict(d, x={"stanje": "brojano", "do": NOW, "prozori": {str(n): n for n in spominjanja.PROZORI}}), {"holderi": d["holderi"]}]
        html = [ocjenastr.page()[1], ocjenastr.kartica(M["VELIKI"], None, NOW), tokens.page({"t": "najveci"}, now=NOW, d=midcaplist.load(NOW), raspon=[])[1]]
        html += [ocjenastr.cinjenice(x) for x in dd] + ["".join(f"<p>{x}</p>" for x in self.svi())]
        html += ["".join(f"<li>{v[0].format(n=3)}</li>" for x in (T.RAZLOG, T.KRATKO) for v in x.values()), "<h2>Tko drži ovaj token</h2><p>ne znamo</p>"]
        fali = set()
        for h in html:
            fali |= set(walk(re.sub(r'<div class="adm-only.*?</div>(?=</div>$)', "", h, flags=re.S))[0])
        self.assertEqual({x for x in fali if not re.fullmatch(r"[A-Z0-9x ]+(coin)?", x)}, set())
        for hr, en in [*T.RAZLOG.values(), *T.KRATKO.values()]:
            self.assertEqual(re.sub(r"<[^>]+>", "", walk(f"<p>{hr.format(n=3)}</p>")[1]), en.format(n=3))

    def test_the_card(self):
        h = ocjenastr.kartica(M["VELIKI"], None, NOW)
        self.assertIn("Što stoji iza ocjene", h)
        self.assertIn("coingecko.com", h)
        self.st = dict(O.citaj(NOW), verzija=1)
        h = ocjenastr.kartica(M["VELIKI"], None, NOW)            # no number of the first version: the facts alone
        self.assertIn("Tko drži ovaj token", h)
        self.assertNotIn("Što stoji iza ocjene", h)
        self.assertEqual(ocjenastr.kartica("nema", None, NOW), "")

    def test_the_line_has_no_bridge_over_a_hole(self):
        d0 = NOW // D
        self.assertEqual(ocjenastr._graf([(d0 - 40 + i, 100 + i) for i in range(20)] + [(d0 - 5 + i, 200) for i in range(5)], True), "")
        h = ocjenastr._graf([(d0 - 60, 5)] + [(d0 - 20 + i, 100 + i) for i in range(20)], True)
        self.assertIn("lang=en", h)
        self.assertNotIn(">5<", h)

    def test_the_owners_block(self):
        h = ocjenastr.page()[1]
        self.assertNotIn("Druga ocjena uz prvu", h)             # version 1 has no pass here: nothing to compare with
        with mock.patch.object(O, "provjere"):
            O.prolaz(NOW, log=lambda *_: None)
        h = ocjenastr.page()[1]
        self.assertIn("Druga ocjena uz prvu", h)
        self.assertGreater(h.index("Druga ocjena uz prvu"), h.index('class="adm-only'))
        from ui import admstrip
        self.assertNotRegex(admstrip.strip(h), "Druga ocjena|kandidata|Mjesto po prvoj")      # cut from every other role's copy

    def test_first_reasons_differ(self):
        rg, svi = random.Random(5), {}
        w = T.tezine(set(T.UDIO[2]), 2)
        for i in range(50):
            c = {"rast": rg.uniform(-.03, .05), "dob": 900, "najveci": rg.uniform(.7, 1.05), "nasi": rg.choice([0, 0, 0, 1]), "bez_trg": 0.0, "sitnis": .8}
            b = {"rast": rg.random(), "stvarni": rg.random(), "ostaju": rg.random(), "tipicno": .5, "rasporeno": rg.random(), "najveci": rg.random(),
                 "nasi": .5 if c["nasi"] else 0, "trguje": .95, "starost": 1.0}
            svi[str(i)] = T.kandidati(c, b, w, {"zasto": None})
        r = T.razlozi(svi)
        prvi = [x[0][0] for x in r.values() if x]
        self.assertLessEqual(max(prvi.count(k) for k in set(prvi)), 25)
        self.assertTrue(all(2 <= len(x) <= 3 for x in r.values()))


class DnevniRed(unittest.TestCase):
    def test_holders_of_the_day(self):
        d = T1.tempfile.mkdtemp(dir=T1.TMP)
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "k.db")
        vrata.spremi_klase([{"id": "A", "mcap": 5e6, "holderCount": 900, "decimals": 6, "stats24h": {"holderChange": 1.5}},
                            {"id": "B", "mcap": 1e5, "holderCount": 9}, {"id": "C", "mcap": 5e6}], NOW, p)
        con = sqlite3.connect(p)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT mint, holderi, promjena FROM klasa_dan").fetchall(), [("A", 900, 1.5)])
        self.assertEqual((vrata.decimale("A", p), vrata.decimale("B", p)), (6, None))


if __name__ == "__main__":
    unittest.main()
