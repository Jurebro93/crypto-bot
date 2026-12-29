"""28.12.2026.: four small cards of the macro page from sources that allow it (makrosit/male.py). No network."""
import datetime as dt
import json
import math
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, dodaci, hlsignali, male as M, top30cg, tumac as T  # noqa: E402
from tests import prekidaci, test_hlsignali_offline as TH, test_makrosit_offline as TM  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
UTC = dt.timezone.utc


class Osnova(TM.Base):
    def setUp(self):
        super().setUp()
        self.con = C.connect(self.db)
        self.con.executescript(hlsignali.SCHEMA)
        self.addCleanup(self.con.close)

    def svijece(self, tf, n, f, sym="BTC", do=NOW):
        step = {"1h": H, "1d": D}[tf]
        z = do // step * step
        self.con.executemany("INSERT OR REPLACE INTO hl_k VALUES (?,?,?,1,1,1,?,1)", [(sym, tf, z - k * step, f(z - k * step)) for k in range(n, 0, -1)])
        self.con.commit()

    def slika(self, *novo, now=NOW, **kw):
        with prekidaci.samo(novo=novo, **kw):
            m = T.snapshot(now, self.db, self.mdb, "app")
            return m, T.cards(m, "hr"), T.cards(m, "en")


class Sati(Osnova):
    def test_americki_sat_prati_ljetno_racunanje(self):
        sat = lambda *a: int(dt.datetime(*a, tzinfo=UTC).timestamp())  # noqa: E731
        self.assertEqual([M.americki(sat(2026, 12, 28, h)) for h in (13, 14, 20, 21)], [False, True, True, False])       # winter: 14 to 21 UTC
        self.assertEqual([M.americki(sat(2026, 7, 1, h)) for h in (12, 13, 19, 20)], [False, True, True, False])         # summer: an hour earlier
        self.assertFalse(M.americki(sat(2026, 12, 27, 16)))                                                              # Sunday

    def test_dva_dijela_daju_cijeli_pomak(self):
        """Up only in the US hours, down only outside of them: the two parts are found and multiply to the whole."""
        p = [100.0]
        px = {}
        for k in range(33 * 24, 0, -1):
            t = NOW // H * H - k * H
            p.append(p[-1] * (1.001 if M.americki(t) else .9999))
            px[t] = p[-1]
        self.svijece("1h", 33 * 24, px.get)
        s = M.sati(self.con, NOW)
        n = sum(M.americki(NOW // H * H - k * H) for k in range(1, 30 * 24 + 1))
        self.assertAlmostEqual(s["us"], 1.001 ** n - 1, places=6)
        self.assertAlmostEqual((1 + s["us"]) * (1 + s["ostalo"]), px[NOW // H * H - H] / px[NOW // H * H - 721 * H], places=6)
        _m, hr, en = self.slika("sati")
        self.assertIn("Dok su radile američke burze Bitcoin je ukupno narastao", hr["sati"]["line"])
        self.assertIn("a u svim ostalim satima pao", hr["sati"]["line"])
        self.assertIn("While US exchanges were open Bitcoin rose", en["sati"]["line"])
        self.assertIn("ne kaže tko je kupovao", hr["sati"]["means"])

    def test_bez_svjezih_svijeca_nema_kartice(self):
        self.svijece("1h", 33 * 24, lambda t: 100, do=NOW - 5 * H)
        self.assertIsNone(M.sati(self.con, NOW))
        self.assertNotIn("sati", self.slika("sati")[1])


class Pomak(Osnova):
    def test_mjesec_prema_godini(self):
        kraj = NOW // D * D - 30 * D
        z = NOW // D * D
        self.con.executemany("INSERT INTO hl_k VALUES ('BTC','1d',?,100,?,100,100,1)", [(z - k * D, 100 * (1 + (.05 if z - k * D >= kraj else .02) + (.4 if k == 9 else 0))) for k in range(366, 0, -1)])
        self.con.commit()
        s = M.pomak(self.con, NOW)
        self.assertAlmostEqual(s["sad"], .05)                                            # the middle day: one wild day (45 %) does not move it
        self.assertAlmostEqual(s["godina"], .02)
        _m, hr, en = self.slika("pomak")
        self.assertIn("osjetno više nego inače", hr["pomak"]["now"])
        self.assertEqual(hr["pomak"]["level"], "high")
        self.assertNotRegex(json.dumps([hr["pomak"], hr["pomak"]["title"]], ensure_ascii=False).lower(), "očekuj|opcij")       # what happened, not what somebody expects
        self.assertIn("najčešće kretala unutar 5 %, a kroz zadnju godinu unutar 2 %", hr["pomak"]["line"].replace("\u00a0", " "))        # the words and the measure of the Bitcoin card
        self.assertIn("typically moved within", en["pomak"]["line"])

    def test_dva_ista_broja_nisu_osjetno_vise(self):
        """28.12. (check): 4.49 % and 3.55 % read "within 4 %, over the last year within 4 %. That is clearly more than usual." With a decimal only then: whole percents agree with the Bitcoin card."""
        for sad, godina, hr, en, lv in ((.0449, .0355, "unutar 4,5 %, a kroz zadnju godinu unutar 3,5 %", "within 4.5% in a day, over the last year within 3.5%", "high"),
                                        (.0253, .0328, "unutar 2,5 %, a kroz zadnju godinu unutar 3,3 %", "within 2.5% in a day, over the last year within 3.3%", "low"),
                                        (.042, .038, "unutar 4 %, a kroz zadnju godinu unutar 4 %", "within 4% in a day, over the last year within 4%", "normal"),
                                        (.05, .02, "unutar 5 %, a kroz zadnju godinu unutar 2 %", "within 5% in a day, over the last year within 2%", "high")):
            for lang, w in (("hr", hr), ("en", en)):
                c = dodaci.card_pomak({"pomak": {"sad": sad, "godina": godina, "dani": [(NOW, sad)]}}, lang)
                self.assertIn(w, c["line"].replace("\u00a0", " "))
                self.assertEqual(c["level"], lv)
                self.assertIn(c["value"], c["line"])

    def test_premalo_dana(self):
        self.svijece("1d", 150, lambda t: 100 + t // D % 3)
        self.assertIsNone(M.pomak(self.con, NOW))


class Dionice(Osnova):
    def net(self, zadnja=NOW):
        def f(b):
            self.pitanja.append(b)
            r, out = b["req"], []
            t = -(-r["startTime"] // 1000 // D) * D
            while t * 1000 <= r["endTime"] and t < zadnja:
                out.append({"t": t * 1000, "o": "7000", "h": "7100", "l": "6900", "c": str(7000 + (t // D) % 40), "v": "5", "n": 9})
                t += D
            return out
        self.pitanja = []
        return f

    def test_jednom_na_dan_i_nestane_kad_ugovor_nestane(self):
        with mock.patch.object(M, "_povijest"), mock.patch.object(M, "_na_solani"):
            net = self.net()
            for k in range(5):
                M.src_male(NOW + k * H, self.con, net)
            self.assertEqual(len(self.pitanja), 1)
            _m, hr, en = self.slika("dionice")
            self.assertEqual((hr["spx"]["title"], en["spx"]["title"]), ("Američke dionice", "US stocks"))
            self.assertIn("Cijena ugovora koji prati", hr["spx"]["what"])
            ugasen = self.net(zadnja=NOW)
            for k in range(1, 6 * 24):
                M.src_male(NOW + k * H, self.con, ugasen)
            self.assertLessEqual(len(self.pitanja), 7)                                       # asked once a day, not once an hour
            self.assertNotIn("spx", self.slika("dionice", now=NOW + 5 * D)[1])


class Stabilne(Osnova):
    def napuni(self, dana=40, rast=1.001):
        self.con.executescript(M.SCHEMA)
        for k in range(dana, -1, -1):
            for s, v in (("USDT", 180e9), ("USDC", 75e9)):
                self.con.execute("INSERT OR REPLACE INTO stab_d VALUES (?,?,'sve',?)", (NOW // D * D - k * D, s, v * rast ** (dana - k)))
        self.con.commit()

    def test_iz_popisa_koji_se_ionako_cita(self):
        rows = [{"id": "tether", "symbol": "usdt", "current_price": 1.0, "circulating_supply": 180e9}, {"id": "usd-coin", "symbol": "usdc", "current_price": .9999, "circulating_supply": 75e9},
                {"id": "dai", "symbol": "dai", "current_price": 1.0, "circulating_supply": 5e9}]
        M.spremi_stabilne(self.con, NOW, rows)
        self.assertAlmostEqual(M.stabilne(self.con, NOW)["total"][-1][1], 180e9 + 75e9 * .9999)
        M.spremi_stabilne(self.con, NOW + D, rows[:1])                                      # one of the two missing: no smaller sum that would look like money leaving
        self.assertEqual(M.stabilne(self.con, NOW + D)["total"][-1][0], NOW // D * D)
        self.assertIsNone(M.stabilne(self.con, NOW + 5 * D))

    def test_kartica(self):
        self.napuni()
        self.con.execute("INSERT INTO stab_d VALUES (?,'USDC','solana',9e9)", (NOW // D * D,))
        self.con.execute("INSERT INTO stab_d VALUES (?,'USDT','solana',3e9)", (NOW // D * D,))
        self.con.commit()
        _m, hr, en = self.slika("stabilne")
        self.assertEqual(hr["stable"]["title"], "Ponuda dva najveća digitalna dolara")
        self.assertIn("USDT i USDC", hr["stable"]["what"])
        self.assertIn("na Solani 12,0 mlrd. $", hr["stable"]["sub"].replace("\u00a0", " "))
        self.assertNotIn("(–)", hr["stable"]["sub"])                                        # a month of our own reading of the chain is not here yet
        self.assertEqual(hr["stable"]["level"], "high")
        self.assertNotIn("and others", en["stable"]["what"])
        self.assertNotIn("stable", self.slika("stabilne", coingecko={"app": 0})[1])

    def test_dva_poziva_jednom_i_dva_zahtjeva_na_dan(self):
        self.con.executescript(M.SCHEMA)
        put, rpc = [], []

        def cg(p):
            put.append(p)
            return {"market_caps": [[(NOW // D - k) * D * 1000, 1e11] for k in range(365, -1, -1)]}

        def r(metoda, par):
            rpc.append((metoda, par[0]))
            return {"result": {"value": {"uiAmountString": "5000000000.12"}}}
        with mock.patch.object(C, "cg", side_effect=cg):
            for k in range(4):
                M.src_male(NOW + k * H, self.con, lambda b: [], r)
        self.assertEqual(len(put), 2)
        self.assertEqual(sorted(rpc), sorted(("getTokenSupply", m) for m in M.SOLANA.values()))
        self.assertAlmostEqual(M.stabilne(self.con, NOW)["solana"][-1][1], 2 * 5000000000.12, places=1)


class Sve(Osnova):
    def test_stare_kartice_odlaze_kad_dodu_nove(self):
        C._store(self.con, "coinbase", NOW, {"premium": .001, "hist": []})
        C._store(self.con, "deribit", NOW, {"dvol": [[NOW - k * D, 50] for k in range(20, -1, -1)], "putcall": .5, "maxpain": {}})
        C._store(self.con, "stable", NOW, {"total": [[NOW - k * D, 3e11] for k in range(40, -1, -1)], "solana": []})
        with prekidaci.sve():
            c = T.cards(T.snapshot(NOW, self.db, self.mdb, "app"), "hr")
        self.assertLessEqual({"cbp", "dvol", "stable"}, set(c))
        c = self.slika("sati", "pomak", "stabilne", "dionice")[1]
        self.assertEqual({"cbp", "dvol", "stable", "spx"} & set(c), set())                   # the new ones have no data here: nothing, never the old number

    def test_rijeci(self):
        for k in ("sati", "pomak"):
            en, hr = json.dumps(T.TX["en"][k], ensure_ascii=False), json.dumps(T.TX["hr"][k], ensure_ascii=False)
            self.assertNotRegex(en, "[čćžšđ]")
            self.assertNotRegex((en + hr).lower(), r"\bkupi\b|\bprodaj\b|\bbuy now|zbog|because")
            self.assertEqual(set(T.TX["en"][k]), set(T.TX["hr"][k]))


if __name__ == "__main__":
    unittest.main()
