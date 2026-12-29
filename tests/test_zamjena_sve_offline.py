"""28.12.2026.: the end state of the replacement: every source we may not show is off everywhere (also not asked), every block reads its new one. No network.

ISPIS=1 prints every place where the name of such a source still stands, with its neighbours."""
import contextlib
import datetime as dt
import json
import math
import os
import re
import sqlite3
import sys
import unittest
from html import unescape
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, izvori as I, likvhl as L, tumac as T  # noqa: E402
from projekti import podaci as P, serija as S  # noqa: E402
from tests import prekidaci, test_cgburze_offline as TB, test_izvori_prekidac_offline as TI, test_likvhl_offline as TL, test_makrosit_offline as TM  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
STARI = ("binance", "okx", "bybit", "kraken", "coinbase", "deribit", "sp500", "bitstamp", "llama")
ADRESE = ("binance", "okx.com", "bybit", "kraken", "coinbase", "deribit", "bitstamp", "yahoo", "stooq", "llama.fi")
NOVO = ("funding", "likvidacije", "knjiga", "signali", "top30", "sati", "pomak", "stabilne", "dionice", "korelacije", "novac", "cijene", "bnb", "burze")
IME = re.compile(r"Binance|OKX|Bybit|Kraken|Coinbase|Deribit|Bitstamp|Yahoo|DefiLlam\w+")
NE = {"dohvat": 0, "javno": 0, "app": 0, "obavijesti": 0, "objave": 0}


class Mreza(TM.Net):
    def __init__(self, smeta=None):
        super().__init__()
        self.zabranjeni, self.smeta = [], smeta

    def __call__(self, url, *a, **kw):
        if any(x in url.split("/")[2] for x in ADRESE):
            self.zabranjeni.append(url)
            raise OSError("ne smije se pitati")
        raw = super().__call__(url, *a, **kw)
        return json.dumps(TI.smeti(json.loads(raw))).encode() if self.smeta == "hyperliquid" and "hyperliquid" in url else raw


def kraj(**jos):
    return prekidaci.samo(novo=NOVO, **{k: NE for k in STARI}, **jos)


class KrajnjeStanje(TM.Base):
    def setUp(self):
        super().setUp()
        self.izgradi()

    def izgradi(self, smeta=None):
        """One whole night of the collector in the end state; smeta: the source whose every answer is disturbed."""
        self.pdb = os.path.join(self.tmp, f"projekti_{smeta}.db")
        self.db = os.path.join(self.tmp, f"makro_{smeta}.db")
        con = sqlite3.connect(self.pdb)
        con.executescript(S.SCHEMA)
        z = NOW // D * D
        for i, id in enumerate(["btc", *(k["id"] for k in P.kartoni())] + ["cg:" + x for x in TM.TOP[1:]]):
            f = (lambda k: TI._f(k)) if smeta == "coingecko" else (lambda k: 1)
            con.executemany("INSERT INTO serija VALUES (?,?,?,?,?)", [(id, dt.datetime.fromtimestamp(z - k * D, dt.timezone.utc).date().isoformat(),
                                                                      100 * (1 + .1 * math.sin(k / 9 + i)) * f(k + i), 1e9, 1e8) for k in range(400, 0, -1)])
        con.commit()
        con.close()
        for p in (mock.patch.object(P, "db_path", return_value=self.pdb), mock.patch("time.time", return_value=NOW + 60), mock.patch.object(C, "DB", self.db)):
            p.start()
            self.addCleanup(p.stop)
        self.mreza = Mreza(smeta)
        cg = self._cg_pravi = getattr(self, "_cg_pravi", C.cg)
        C._get = self.mreza
        from makrosit import oklade
        dolari = [{"id": x, "symbol": s, "name": s, "current_price": 1.0, "market_cap": n, "circulating_supply": n, "total_volume": 1e10}
                  for x, s, n in (("tether", "usdt", 180e9), ("usd-coin", "usdc", 75e9))]
        C.cg = lambda p: TB.odgovor(NOW) if p == oklade.PATH else \
            [{**x, "id": "bitcoin" if x["id"] == "BTC" else x["id"]} for x in cg(p)] + dolari if p.startswith("/coins/markets") else cg(p)
        if smeta == "coingecko":
            mirno = C.cg
            C.cg = lambda p: TI.smeti(mirno(p))
        con = C.connect(self.db)
        self.addCleanup(con.close)
        with kraj():
            self.r = {}
            for t in (NOW - H, NOW):              # the first loads of the candles take two passes
                self.r.update(C.tick(con, now=t, night=True, log=None))
            burza = TL.Burza()
            L.posao(NOW, con, (lambda b: TI.smeti(burza(b))) if smeta == "hyperliquid" else burza, lambda s: None, True, None, TL.ljestvica)
        T._C.clear()

    def stranice(self):
        from ui import btcminuta, makrosit as U, naslovnica, trzisteapp, vijestistr, zakljucak
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch("ui.marketpub.snapshot", return_value=None))
            st.enter_context(mock.patch.object(U, "survival_data", return_value=None))
            out = {"/macro-situation": U.page("en"), "/hr/makro-situacija": U.page("hr"), "/": naslovnica.prvi_trziste(NOW), "?v=makro": trzisteapp.makro(),
                    "?v=top30": trzisteapp.top30(NOW), "?v=vijesti": vijestistr.view(NOW), "/trziste": U.app_block(izmedju=trzisteapp.sada(NOW)),
                    "/pregled": btcminuta.app_html(now=NOW, after=zakljucak.parts(now=NOW))}
            return {k: v if isinstance(v, str) else str(v) for k, v in out.items()}

    def test_nikoga_od_njih_se_ne_pita(self):
        self.assertEqual(self.mreza.zabranjeni, [])
        self.assertNotIn("cg_deriv", self.r)                                                # the old stand-in for two of them does not run every hour in their place
        self.assertLessEqual(len([p for p in self.cg_calls if "volume_chart" not in p and "market_cap_chart" not in p]), 2 + 4)
        self.assertEqual({k: v for k, v in self.r.items() if k in ("cg_perp", "knjiga", "signali_hl", "top30cg", "male") and v != "ok"}, {})

    def test_nove_kartice_su_tu(self):
        with kraj():
            m = T.snapshot(NOW, self.db, self.mdb, "javno")
            c = T.cards(m, "hr")
        self.assertLessEqual({"funding", "oi", "zidovi", "kitovi", "sati", "pomak", "stable", "spx", "dom"}, set(c))
        self.assertEqual({"ls", "cbp", "dvol", "liq"} & set(c), set())
        self.assertIn("hrpe", m)
        self.assertIn("knjiga", m)

    def test_ugasen_novi_izvor_nije_nigdje(self):
        """The rule of the switch for the new blocks: Hyperliquid's or CoinGecko's answers disturbed, the source off, and no page changes by a byte."""
        mjesto = {"/macro-situation": "javno", "/hr/makro-situacija": "javno", "/": "javno"}
        a = {}
        for izvor in ("hyperliquid", "coingecko"):
            with kraj(**{izvor: {"javno": 0, "app": 0}}):
                T._C.clear()
                a[izvor] = self.stranice()
        with kraj():
            T._C.clear()
            cijelo = self.stranice()
        for izvor in ("hyperliquid", "coingecko"):
            self.izgradi(izvor)
            with kraj(**{izvor: {"javno": 0, "app": 0}}):
                T._C.clear()
                b = self.stranice()
            for put in a[izvor]:
                self.assertEqual(a[izvor][put], b[put], f"{izvor} je ugašen, a mijenja {put} ({mjesto.get(put, 'app')})")
            with kraj():
                T._C.clear()
                b = self.stranice()
            self.assertGreaterEqual(len([p for p in b if b[p] != cijelo[p]]), 3, f"smetnja u {izvor} ne mijenja ništa: ne dokazuje ništa")

    def test_dozvola_trazi_zahvalu(self):
        """CoinGecko's licence: every card fed by it says so on the public page; in the app the credit stands once a page (26 Dec)."""
        with kraj():
            s = self.stranice()
        for lang, put in (("en", "/macro-situation"), ("hr", "/hr/makro-situacija")):
            for k in ("funding", "oi", "stable", "dom"):
                a = re.search(rf"<article class='msc[^>]*id={k}>.*?</article>", s[put], re.S)
                self.assertIsNotNone(a, (put, k))
                self.assertIn("CoinGecko", a[0], (put, k))
        self.assertIn("Od 30 coina", s["?v=top30"])
        for put in ("?v=makro", "?v=top30"):
            self.assertEqual(s[put].count("Data by CoinGecko"), len(set(re.findall("ms-app-(hr|en)", s[put]))), put)        # once in each language

    def test_gdje_jos_stoji_ime(self):
        with kraj():
            s = self.stranice()
        nadeno = {}
        for put, html in s.items():
            t = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\1>", " ", html))))
            for x in IME.finditer(t):
                nadeno.setdefault(put, []).append(t[max(0, x.start() - 60):x.end() + 40])
        if os.environ.get("ISPIS"):
            for put, xs in nadeno.items():
                print(put, len(xs), *(f"\n    {x}" for x in xs))
        self.assertEqual({p: xs for p, xs in ((p, [x for x in xs if not DOPUSTENO.search(x)]) for p, xs in nadeno.items()) if xs}, {})
        self.assertNotRegex(" ".join(x for xs in nadeno.values() for x in xs), "Kraken|Deribit|Bitstamp|Yahoo|DefiLlam")


class Usporedba(TM.Base):
    """Both sides collected, nothing switched: the report compares what the page would show with and without the words, and changes nothing."""

    def test_oba_u_istoj_bazi(self):
        from makrosit import usporedba as U
        C._get, cg = TM.Net(), C.cg
        from makrosit import oklade
        C.cg = lambda p: TB.odgovor(NOW) if p == oklade.PATH else cg(p)
        con = C.connect(self.db)
        with prekidaci.sve():
            C.tick(con, now=NOW, night=True, log=None)
            con.close()
            red, out = U.redci(NOW, self.db, self.mdb), []
            U.ispisi(NOW, out.append, path=self.db, market_path=self.mdb)
            self.assertFalse(I.novo("funding"))
        nadi = {(x["blok"], x["sto"]): x for x in red}
        self.assertIn(("funding", "BTC binance"), nadi)
        self.assertIsNotNone(nadi["funding", "BTC binance"]["staro"])
        self.assertIsNotNone(nadi["funding", "BTC binance"]["novo"])
        self.assertIsNone(nadi["likvidacije", "najveće oklade"]["blizu"])                 # that job has not run here: said, not hidden
        self.assertIn("nema obje strane", "\n".join(out))
        self.assertIn("prije promjene riječi", out[-1])

    def test_rijeci_su_sve(self):
        """Every word the code asks for is known, so the report and the end state leave none out."""
        u = set()
        for d, _x, fs in os.walk(ROOT):
            if not any(x in d for x in ("/tests", "/.git", "node_modules", "__pycache__")):
                for f in fs:
                    if f.endswith(".py"):
                        with open(os.path.join(d, f), encoding="utf-8", errors="replace") as h:
                            u |= set(re.findall(r'\bnovo\("([a-z0-9_]+)"\)', h.read()))
        self.assertEqual(u, set(I.RIJECI))
        self.assertEqual(set(NOVO), set(I.RIJECI))


# where such a name may stay: the exchange is what the number is about, and the number comes from CoinGecko's plan: funding and open bets by exchange, spot volume by exchange
DOPUSTENO = re.compile(r"· (BTC|SOL) \+?-?\d|po burzi|per exchange|mlrd\. \$|\$\d+\.\d+B|dnevni spot volumen|spot volume of")


if __name__ == "__main__":
    unittest.main()
