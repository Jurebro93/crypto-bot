"""28.12.2026.: orders waiting near the price on one exchange, three coins (makrosit/hlknjiga.py, ui/makro_signali.py). No network."""
import json
import os
import re
import sys
import unittest
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, hlknjiga as K, tumac as T  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402
from ui import makro_signali as U, trzisteapp as A  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
CIJENA = {"BTC": 48650.0, "ETH": 1545.0, "SOL": 59.05}


def knjiga(coin, bid=1e6, ask=1e6, zid=None, n=20):
    """A book as the exchange sends it at three digits: every level `bid` / `ask` dollars. zid: (side, level, dollars)."""
    m, s = CIJENA[coin], 10 ** (len(str(int(CIJENA[coin]))) - 3)
    b0 = int(m / s) * s
    out = []
    for i, (p0, znak, usd) in enumerate(((b0, -1, bid), (b0 + s, 1, ask))):
        red = []
        for j in range(n):
            p = p0 + znak * j * s
            u = zid[2] if zid and zid[0] == i and zid[1] == j else usd
            red.append({"px": f"{p:.4f}", "sz": f"{u / p:.6f}", "n": 3})
        out.append(red)
    return {"coin": coin, "time": NOW * 1000, "levels": out}


class Citanje(unittest.TestCase):
    def test_razina_koju_pojas_sijece_broji_se_dijelom(self):
        """ETH's levels are 10 $ wide (0.65 %): whole levels would count 1 % as 0.6 % or as 1.3 %."""
        k = K.procitaj(knjiga("ETH"))
        self.assertEqual(k["s"], 10)
        b, a = K.omjer(k, 1)
        self.assertAlmostEqual(b, 1e6 * .01 * k["mid"] / 10, delta=6e5)
        self.assertAlmostEqual(b, a, delta=6e5)
        for coin in CIJENA:
            k = K.procitaj(knjiga(coin))
            for band in K.BANDS:
                b, a = K.omjer(k, band)
                self.assertAlmostEqual(b / a, 1, delta=.12, msg=(coin, band))

    def test_knjiga_koja_ne_doseze_ne_daje_brojku(self):
        self.assertIsNone(K.omjer(K.procitaj(knjiga("SOL", n=6)), 2))
        self.assertRaises(ValueError, K.procitaj, {"levels": [[], []]})
        self.assertRaises(ValueError, K.procitaj, None)
        x = knjiga("SOL")
        x["levels"][0], x["levels"][1] = x["levels"][1], x["levels"][0]
        self.assertRaises(ValueError, K.procitaj, x)

    def test_jednaka_knjiga_nema_zidova_od_same_podjele(self):
        """Steps are whole numbers of levels, so an even book gives even piles: no pile that is only arithmetic."""
        for coin in CIJENA:
            z = K.zidovi(K.procitaj(knjiga(coin)))
            for ime in ("bid", "ask"):
                u = [w["usd"] for w in z[ime]]
                self.assertLess(max(u) / min(u), 2.01, (coin, ime, u))

    def test_zid_je_gdje_jest(self):
        z = K.zidovi(K.procitaj(knjiga("SOL", zid=(0, 12, 5e7))))
        self.assertAlmostEqual(z["bid"][0]["px"], 57.85, delta=.11)
        self.assertGreater(z["bid"][0]["usd"], 4.9e7)
        self.assertLess(z["bid"][0]["dist"], -.015)


    def test_rub_koji_se_vidi_dijelom_nije_zid(self):
        """The exchange sends 20 levels: the last step is cut by the end of the answer, so whatever stands there is not told as a pile."""
        k = K.procitaj(knjiga("SOL", zid=(0, 19, 9e8)))
        rub = min(p for p, _u in k["bid"])
        self.assertNotIn(True, [abs(w["px"] - rub) < .11 for w in K.zidovi(k, 20)["bid"]])
        self.assertLess(max(w["usd"] for w in K.zidovi(k, 20)["bid"]), 1e7)


class Osnova(TM.Base):
    def baza(self, sati=1, **kw):
        con = C.connect(self.db)
        for k in range(sati - 1, -1, -1):
            C._store(con, "knjiga", NOW - k * H, K.src_knjiga(NOW - k * H, con, lambda b: knjiga(b["coin"], **kw)))
        return con

    @staticmethod
    def tekst(html):
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\1>", " ", html)))).replace("\u00a0", " ")


class Spremanje(Osnova):
    def test_tri_zahtjeva_i_nista_se_ne_brise(self):
        n = []
        con = C.connect(self.db)
        self.addCleanup(con.close)
        K.src_knjiga(NOW, con, lambda b: n.append(b) or knjiga(b["coin"]))
        self.assertEqual([x["coin"] for x in n], ["BTC", "ETH", "SOL"])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM knj_h").fetchone()[0], 6)

    def test_stari_redci_ove_burze_se_preuzmu_jednom(self):
        con = C.connect(self.db)
        self.addCleanup(con.close)
        from makrosit import signali
        con.executescript(signali.SCHEMA)
        con.execute("INSERT INTO si_ob VALUES (?,?,?,?,?,?)", (NOW - D, "hyperliquid", 1, 2e6, 1e6, 60))
        con.execute("INSERT INTO si_ob VALUES (?,?,?,?,?,?)", (NOW - D, "binance", 1, 2e6, 1e6, 60))
        K.src_knjiga(NOW, con, lambda b: knjiga(b["coin"]))
        self.assertEqual(con.execute("SELECT coin, band, bid FROM knj_h WHERE ts=?", (NOW - D,)).fetchall(), [("SOL", 1, 2e6)])

    def test_jedan_coin_bez_odgovora_ne_rusi_ostale(self):
        con = C.connect(self.db)
        self.addCleanup(con.close)

        def net(b):
            if b["coin"] == "ETH":
                raise OSError("ne odgovara")
            return knjiga(b["coin"])
        d = K.src_knjiga(NOW, con, net)
        self.assertEqual(set(d["coini"]), {"BTC", "SOL"})
        self.assertIn("ETH", d["_errs"][0])


class Stranica(Osnova):
    def M(self, now=NOW, **kw):
        with prekidaci.samo(novo=("knjiga",), **kw):
            return T.snapshot(now, self.db, self.mdb, "app")

    def test_prije_14_dana_ne_kaze_neobicno(self):
        self.baza(48, bid=1.3e6).close()
        m = self.M()
        t = self.tekst(U.flow_html("hr", m, {}))
        self.assertIn("Za kupnju Bitcoina čeka više naloga (", t)
        self.assertIn("moći ćemo reći nakon 14 dana", t)
        self.assertNotIn("nego inače", t)
        self.assertLess(t.index("Za kupnju Bitcoina"), t.index("mil. $ kupnja"))              # the conclusion before the numbers
        self.assertEqual(A._gura("hr", m, {})[0], U.knjiga_txt("hr", m["knjiga"]))             # the row of the list and the block say the same

    def test_nakon_14_dana_usporeduje_sa_svojim(self):
        con = self.baza(15 * 24)
        for ts in range(NOW - 15 * D, NOW, H):
            con.execute("UPDATE knj_h SET bid=?, ask=? WHERE ts=? AND coin='BTC'", (1e6 + (ts // H) % 7, 1.1e6, ts))
        con.commit()
        con.close()
        m = self.M()
        self.assertIn("Među nalozima koji čekaju kupnja Bitcoina ima veći udio nego inače.", self.tekst(U.flow_html("hr", m, {})))       # the lean is compared, not the amount
        self.assertIn("Among the waiting orders, buying Bitcoin has a larger share than usual.", self.tekst(U.flow_html("en", m, {})))
        self.assertNotIn("nakon 14 dana", self.tekst(U.flow_html("hr", m, {})))

    def test_kartica_sol_zidova(self):
        self.baza(zid=(1, 8, 4e7)).close()
        m = self.M()
        c = T.cards(m, "hr")["zidovi"]
        self.assertIn("na jednoj velikoj burzi", c["what"])
        self.assertIn("Samo jedna velika burza", c["note"])
        self.assertNotRegex(json.dumps(c, ensure_ascii=False), "Binance|OKX|Kraken|Coinbase|nekoliko velikih")
        self.assertRegex(c["line"], r"najveći zid prodaje na 59,9")

    def test_novo_ugasi_staro_i_kad_novog_nema(self):
        con = C.connect(self.db)
        C._store(con, "zidovi", NOW, {"mid": 70, "bid": [{"px": 69, "usd": 9e6, "dist": -.01, "top_ex": "binance"}], "ask": [{"px": 71, "usd": 9e6, "dist": .01, "top_ex": "okx"}], "ex": ["okx"]})
        con.close()
        self.assertNotIn("zidovi", self.M())
        self.baza().close()
        self.assertNotIn("knjiga", self.M(NOW + 4 * H))                                      # late: nothing instead of an old number
        self.assertNotIn("knjiga", self.M(hyperliquid={"app": 0}))


if __name__ == "__main__":
    unittest.main()
