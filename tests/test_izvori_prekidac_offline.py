"""28.12.2026.: a source switched off for a place is nowhere on that place (makrosit/izvori), also not in anything calculated from it.

How it is proved, without a list of blocks that somebody could forget to keep: the whole collector runs twice on the same fake network, once as it
is and once with every number of ONE source disturbed. Where that source is switched off, everything a reader can get (pages, app views, notifications,
drafts) must come out byte for byte the same; where it is on, at least one place must differ, or the disturbance would prove nothing."""
import contextlib
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import btcminuta as B, collect as C, izvori as I, tumac as T, zakljucak as Z  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
# where each source answers in the fake network
KUCE = {"binance": ("binance.com", "binance.vision"), "okx": ("okx.com",), "bybit": ("bybit.com",), "coinbase": ("coinbase.com",), "kraken": ("kraken.com",),
        "deribit": ("deribit.com",), "llama": ("llama.fi",), "bitstamp": ("bitstamp.net",), "sp500": ("id=SP500", "/SP500.txt", "GSPC", "stooq"),
        "hyperliquid": ("hyperliquid.xyz",)}
VRIJEME = (1.3e9, 2.2e9)


def _f(k):
    return 1 + 0.012 * math.sin(1.7 * k + 0.4)


def smeti(x, k=1):
    """Every number of a JSON answer moved a little, one factor a row so that a candle stays a candle; times and codes stay."""
    if isinstance(x, list):
        return [smeti(v, i if isinstance(v, (list, dict)) else k) for i, v in enumerate(x)]
    if isinstance(x, dict):
        return {a: smeti(v, k) for a, v in x.items()}
    try:
        v = float(x)
    except (TypeError, ValueError):
        return x
    if isinstance(x, bool) or v == 0 or any(VRIJEME[0] <= abs(v) / d <= VRIJEME[1] for d in (1, 1000)):
        return x
    v *= _f(k)
    return str(v) if isinstance(x, str) else v


class Mreza(TM.Net):
    """The fake network of the macro tests with a real jump of Bitcoin in its last hours; smeta = the source whose numbers are disturbed."""

    def __init__(self, smeta=None):
        super().__init__()
        self.smeta = smeta

    def __call__(self, url, body=None, headers=None, timeout=10):
        raw = super().__call__(url, body, headers, timeout)
        if "interval=1h&limit=1000" in url and "BTCUSDT" in url:
            raw = json.dumps(skok()).encode()
        if self.smeta and any(h in url for h in KUCE[self.smeta]):
            if self.smeta == "bitstamp":             # the page says only how many months were compared and what came out: fewer months
                d = json.loads(raw)
                for r in d["data"]["ohlc"]:
                    r["close"] = r["close"] if int(r["timestamp"]) > 1.45e9 else "0"
                return json.dumps(d).encode()
            if raw[:1] in (b"{", b"["):
                return json.dumps(smeti(json.loads(raw))).encode()
            red = [r.split(",") for r in raw.decode().splitlines()]
            return "\n".join(",".join([r[0]] + [str(smeti(v, i)) for v in r[1:]]) for i, r in enumerate(red)).encode()
        return raw


def skok():
    """Ten quiet days, then 5 % up in three hours with strong buying."""
    kraj, out, px = NOW // H * H, [], 50000.0
    for i in range(240):
        up = i in (234, 235, 236)
        o, px = px, px * (1.017 if up else 1 + 0.0004 * math.sin(i))
        out.append([(kraj - (239 - i) * H) * 1000, f"{o:.1f}", f"{max(o, px) * 1.0005:.1f}", f"{min(o, px) * 0.9995:.1f}", f"{px:.1f}",
                    "900" if up else "100", 0, "1", 1, "700" if up else "50", "1", "0"])
    return out


class Prekidac(TM.Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.baze, cls.mapa = {}, tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.mapa, True)

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(C, "KEEP_D", 400), mock.patch("time.time", return_value=NOW + 60), mock.patch.object(Z, "METER", False)):
            p.start()
            self.addCleanup(p.stop)

    def trziste(self, smeta):
        """market.db: the index of alternative.me, and the prices and volumes that come from DefiLlama today."""
        from market import store, trziste
        put = os.path.join(self.mapa, f"market_{smeta}.db")
        con = store.connect(put)
        trziste.ensure(con)
        dan, g = NOW // D * D, (lambda i: _f(i) if smeta == "llama" else 1)
        for i in range(150):
            d = dan - (150 - i) * D
            con.execute("INSERT INTO fng VALUES (?,?,?,?,?)", (d + D, 20 + i % 9, "Fear", d, NOW))
            con.execute("INSERT INTO trziste_btc VALUES (?,?)", (d, 50000 * (1 + 0.1 * math.sin(i / 5)) * g(i)))
            con.execute("INSERT INTO price VALUES (?,?)", (d, 60 * (1 + 0.1 * math.sin(i / 4)) * g(i)))
            con.execute("INSERT OR REPLACE INTO btc VALUES (?,?)", (d + D, 50000 * (1 + 0.1 * math.sin(i / 5)) * g(i)))
            for s in trziste.MEME_SLUGS:
                con.execute("INSERT INTO daily VALUES (?,?,?)", (d, s, 1e8 * (1 + 0.3 * math.sin(i / 3)) * g(i)))
        con.commit()
        con.close()
        return put

    def baza(self, smeta=None):
        """(makro_sit.db, market.db) after one whole pass of the collector, built once a source."""
        if smeta not in self.baze:
            self.mdb = self.trziste(smeta)
            put = os.path.join(self.mapa, f"makro_{smeta}.db")
            C._get = Mreza(smeta)
            con = C.connect(put)
            g = _f if smeta in ("binance", "bybit") else (lambda k: 1)            # the live liquidation feed writes straight into its tables
            for i in range(-1, 200):
                for ex in ("binance", "bybit"):
                    f = g(i) if ex == smeta else 1
                    con.execute("INSERT OR REPLACE INTO liq_x VALUES (?,?,?,?,?,?,?,?)", (NOW // H * H - i * H, ex, "BTC", 2e6 * f, 1e6 * f, 5, 9e5 * f, "long"))
                    con.execute("INSERT OR REPLACE INTO liq_cov VALUES (?,?,?)", (NOW // H * H - i * H, ex, 3600))
            con.commit()
            with prekidaci.sve():
                for t in (NOW - H, NOW):
                    C.tick(con, now=t, night=True, log=None)
            con.commit()
            con.close()
            self.baze[smeta] = (put, self.mdb)
        return self.baze[smeta]

    def prikaz(self, mjesto, smeta=None):
        """{what a reader of this place can get: its text}."""
        from market import store
        from objave import cinjenice
        from makrosit import signali as S, top30 as T3, vijesti as V
        from ui import btcminuta, makrosit as U, naslovnica, trzisteapp, vijestistr, zakljucak
        from upozorenja import izvori as UI
        makro, market = self.baza(smeta)
        T._C.clear()
        mkt = {"day": NOW // D * D - D, "regime": [(NOW // D * D - D, 40.0 * (_f(3) if smeta == "llama" else 1))], "plats": {},
               "ser": {"dex": {NOW // D * D - i * D: 1e9 * (_f(i) if smeta == "llama" else 1) for i in range(1, 60)}, "launchpad": {}}, "hours": None}
        # the measured files of the repository are numbers of a source too: each says itself, or in I.OD, whose
        def mjereno(put):
            d = json.load(open(put, encoding="utf-8"))
            return smeti(d) if smeta in I.od(os.path.basename(put), d) else d
        with contextlib.ExitStack() as st:
            for gdje, put in [(S._HIST, S.OUT), (T3._HIST, T3.OUT), (B._VRSTE, B.VRSTE) if hasattr(B, "VRSTE") else (B._HIST, B.OUT)]:
                st.enter_context(mock.patch.dict(gdje, {"v": mjereno(put)}))
            pravi = V._file
            st.enter_context(mock.patch.object(V, "_file", lambda put: pravi(put) if put != V.POVIJEST else mjereno(put)))
            for p in (mock.patch.object(C, "DB", makro), mock.patch.object(store, "DB", market), mock.patch("ui.marketpub.snapshot", return_value=mkt),
                      mock.patch.object(U, "survival_data", return_value=None)):
                st.enter_context(p)
            if mjesto == "javno":
                return {"/macro-situation": U.page("en"), "/hr/makro-situacija": U.page("hr"), "/": naslovnica.prvi_trziste(NOW)}
            if mjesto == "app":
                return {"/trziste": U.app_block(izmedju=trzisteapp.sada(NOW)), "?v=makro": trzisteapp.makro(), "?v=top30": trzisteapp.top30(NOW),
                        "?v=vijesti": vijestistr.view(NOW), "/pregled": btcminuta.app_html(now=NOW, after=zakljucak.parts(now=NOW)),
                        "/pregled trziste": naslovnica.prvi_trziste(NOW, "app")}
            if mjesto == "obavijesti":
                return {f.__name__: f(NOW) for f in (UI.btc, UI.zak, UI.kit, UI.korel, UI.odbijanje)}
            return {f.__name__: f(NOW) for f in (cinjenice.bitcoin, cinjenice.raspolozenje)}

    def test_ugasen_izvor_nije_nigdje(self):
        vidi_se = {}
        with prekidaci.sve():
            cijelo = {m: self.prikaz(m) for m in I.MJESTA}
        for izvor in KUCE:
            for mjesto in I.MJESTA:
                with prekidaci.samo(**{izvor: {mjesto: 0}}):
                    a, b = self.prikaz(mjesto), self.prikaz(mjesto, izvor)
                    for ime in a:
                        self.assertEqual(a[ime], b[ime], f"{izvor} je ugašen za {mjesto}, a ipak mijenja {ime}")
                with prekidaci.sve():
                    b = self.prikaz(mjesto, izvor)
                    vidi_se[izvor, mjesto] = [ime for ime, x in cijelo[mjesto].items() if x != b[ime]]
        for izvor in KUCE:
            self.assertTrue(any(vidi_se[izvor, m] for m in I.MJESTA), f"smetnja u {izvor} ne mijenja ništa: ovaj test za njega ne dokazuje ništa")
        # the draft and the notification about Bitcoin really stand on one of them; the card of lane "spot" (without VRSTE) needs 14 days of open bets for them, so its own tests do that
        for mjesto, ime in (("objave", "bitcoin"), ("obavijesti", "btc")) if hasattr(B, "VRSTE") else ():
            self.assertTrue(any(ime in vidi_se[izvor, mjesto] for izvor in KUCE), (mjesto, ime))
        if os.environ.get("ISPIS"):
            for k, v in vidi_se.items():
                print(k, v)

    def test_svaka_pocetna_pita_za_svoje_mjesto(self):
        """The two home pages show only the state in words, which a small disturbance does not change: here only who asks for which place."""
        from ui import naslovnica, pocetna
        for fn, mjesto in ((lambda: naslovnica.prvi_trziste(NOW), "javno"), (lambda: pocetna.trziste_blok(NOW), "app")):
            with mock.patch.object(T, "load", return_value={}) as m:
                fn()
            m.assert_called_with(NOW, mjesto)

    def test_ime_ugasene_burze_ne_pise_na_javnoj_stranici(self):
        """Neither as a source at the foot nor as "late"."""
        with prekidaci.samo(**{x: {"javno": 0} for x in ("binance", "okx", "bybit", "kraken", "coinbase", "deribit", "sp500", "bitstamp", "llama")}):
            for put, html in self.prikaz("javno").items():
                if put == "/":
                    continue
                kraj = re.search(r"(?:Sources|Izvori): [^<]*", html)[0]
                kasne = " ".join(re.findall(r"<p class=ms-late>([^<]*)", html))
                for ime in ("Binance", "OKX", "Bybit", "Kraken", "Coinbase", "Deribit", "Bitstamp", "DefiLlama", "Yahoo"):
                    self.assertNotIn(ime, kraj + kasne, put)

    def test_tko_se_ne_smije_pitati_ne_pita_se(self):
        for izvor, kuce in KUCE.items():
            if izvor == "llama":
                continue            # its other readers (market/, veliki/) have their own test with the prices
            mreza = Mreza()
            C._get = mreza
            con = C.connect(os.path.join(self.tmp, f"dohvat_{izvor}.db"))
            with prekidaci.samo(**{izvor: {"dohvat": 0}}):
                C.tick(con, now=NOW, night=True, log=None)
            con.close()
            self.assertEqual([u for u in mreza.seen if any(h in u for h in kuce)], [], izvor)


class Pravila(unittest.TestCase):
    def test_svaki_redak_zna_svoje_izvore(self):
        for ime in list(C.SOURCES) + list(C.FALLBACK):
            self.assertIn(ime, I.OD, f"{ime}: u makrosit/izvori.OD ne piše od čega je napravljen")
        for f in os.listdir(os.path.join(ROOT, "makrosit")):
            if f.endswith("_povijest.json") or f == "btc_vrste.json":
                self.assertIn(f, I.OD, f)

    def test_svaki_posao_zna_koga_pita(self):
        """A job of the collector is either in PITA, so that dohvat 0 stops it, or asks dohvat() itself before every request: these do (or ask only official sources)."""
        self.assertEqual(set(C.SOURCES) - set(I.PITA), {"fred", "novac", "vijesti", "zidovi", "povijest", "korel", "male", "likv_test", "zakljucak"})
        self.assertLessEqual({x for v in I.PITA.values() for x in v}, set(json.load(open(I.FILE, encoding="utf-8"))["izvori"]))

    def test_nepoznato_znaci_ne(self):
        with prekidaci.sve():
            self.assertFalse(I.smije(I.od("novi_izvor_bez_upisa"), "app"))
            self.assertFalse(I.smije((), "app"))
            self.assertIsNone(I.procisti("signali", {"_iz": ["binance", "nesto"]}, "app"))
            self.assertRaises(ValueError, I.smije, ("binance",), "negdje")
        with mock.patch.object(I, "FILE", "/nema/ga.json"), mock.patch("builtins.print"):
            self.assertFalse(I.smije(("binance",), "app"))
            self.assertTrue(I.smije(("hyperliquid",), "app"))

    def test_okolina_samo_gasi(self):
        with prekidaci.samo(okx={"app": 0}), mock.patch.dict(os.environ, {"IZVORI_UGASI": "binance:javno, bybit,okx:nesto,nema"}):
            self.assertEqual([I.smije(("binance",), m) for m in I.MJESTA], [False, True, True, True])
            self.assertFalse(I.smije(("bybit",), "app") or I.dohvat(("bybit",)))
            self.assertFalse(I.smije(("okx",), "app"))

    def test_popis_izvora_ne_navodi_onoga_cijeg_bloka_vise_nema(self):
        """28.12. (check): with the words of the first step the line "Sources:" of the public page still named Deribit, Kraken and Yahoo, and no number of theirs was on it."""
        prvi = ("signali", "likvidacije", "knjiga", "pomak", "dionice")
        with prekidaci.sve():
            staro = I.popis("hr")
        with prekidaci.sve(novo=prvi):
            hr, en = I.popis("hr"), I.popis("en")
        for ime in ("Deribit", "Kraken", "Yahoo"):
            self.assertIn(ime, staro)
            self.assertNotIn(ime, hr + en)
        for ime in ("Binance", "Bybit", "OKX", "Hyperliquid", "Coinbase", "DefiLlama", "CoinGecko", "alternative.me", "Bitstamp"):       # their blocks are still there
            self.assertIn(ime, hr)
        with prekidaci.sve(novo=(*prvi, "novac")):
            self.assertNotIn("Bitstamp", I.popis("hr"))
        self.assertLessEqual(set(I.SAMO_U.values()), set(I.RIJECI))
        self.assertLessEqual(set(I.SAMO_U), set(I.NAZIV))
        blokovi = {k: {ime for ime, iz in {**I.OD, **{f"fred.{a}": b for a, b in I.FRED.items()}, **{f"novac.{a}": b for a, b in I.NOVAC.items()}, **{f"korel.{a}": b for a, b in I.KOREL.items()}}.items()
                           if k in iz and ime != "zakljucak"} for k in I.SAMO_U}
        self.assertEqual(blokovi, {"kraken": {"zidovi"}, "deribit": {"deribit"}, "sp500": {"fred.SP500"}, "bitstamp": {"novac.btc", "novac.test"}})      # and nothing else is made of them

    def test_otisak_se_mijenja(self):
        with prekidaci.sve():
            a = I.otisak()
        with prekidaci.samo(okx={"app": 0}):
            self.assertNotEqual(a, I.otisak())

    def test_stara_obavijest_nestaje_s_popisa(self):
        """A notification written before the source was switched off leaves the list, the row stays in the database."""
        from upozorenja import centar, store
        con = sqlite3.connect(":memory:")
        con.executescript(store.SCHEMA)
        red = ("INSERT INTO upoz_vijest (ts, dan, kat, vrsta, user, kljuc, skupina, n, hr, en, href, data, istek) VALUES (?,?,?,?,'',?,?,1,'x','x','/',?,?)")
        for v, k, d in (("btc", "btc:up:1", {}), ("btc", "btc:up:2", {"iz": ["hyperliquid"]}), ("nalaz", "nal:odb:BTC:fund:1", {}), ("kit", "kit:a:BTC:1", {})):
            con.execute(red, (NOW, "2026-12-04", "trziste", v, k, k, json.dumps(d), NOW + D))
        with prekidaci.samo(binance={"obavijesti": 0}):
            self.assertEqual([x[1] for x in centar._ugaseni(con, NOW)], [1, 3])
        with prekidaci.sve():
            self.assertEqual(centar._ugaseni(con, NOW), [])


if __name__ == "__main__":
    unittest.main()
