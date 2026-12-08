"""Uspostavljeni raspon (raspon/): jedna definicija i brojke suca revizije na njegovim 4-satnim svijećama, izračun u
koracima jednak izračunu odjednom, prekid podataka, čuvar krive strane poola (i dokaz da je dohvat može spremiti),
posao bez mreže i bez sata, API za čitanje, dvije rečenice bez pragova. Bez mreže."""
import gzip
import itertools
import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from raspon import citaj, jezgra, posao, recenice, store, svijece  # noqa: E402
from veliki import midcap, store as vstore, universe  # noqa: E402

H, D = 14400, 86400
P = jezgra.parametri()
N = int(P["prozor"])
FX = os.path.join(ROOT, "tests", "fixtures", "raspon_sudac_4h.json.gz")
_FX = {}


def fx():
    """{simbol: (mint, [(ts, o, h, l, c)])}: the referee's 4-hour candles, as he read them (holes not filled)."""
    if not _FX:
        with gzip.open(FX, "rt", encoding="utf-8") as f:
            d = json.load(f)
        for t in d["tokeni"]:
            c, prev = [], t["o0"]
            for k, hi, lo, cl in t["s"]:
                c.append((t["t0"] + k * d["korak"], prev, hi, lo, cl))
                prev = cl
            _FX[t["sim"]] = (t["mint"], c)
    return _FX


def kljuc(e):
    return (e["od_ts"], e.get("do_ts"), e.get("kako"), e["hodova"], e["lo"], e["hi"])


def cik_cak(n, dno=1.0, vrh=1.3, pola=6, t0=1_790_000_000 // H * H):
    """n candles of a price that walks from dno to vrh and back, `pola` candles each way."""
    def v(i):
        k = i % (2 * pola)
        return dno + (vrh - dno) * (k if k <= pola else 2 * pola - k) / pola
    return [(t0 + i * H, v(i), max(v(i), v(i + 1)), min(v(i), v(i + 1)), v(i + 1)) for i in range(n)]


def ravna(c, n, cijena):
    """n flat candles at `cijena` after the candles c."""
    return [(c[-1][0] + (k + 1) * H, cijena, cijena, cijena, cijena) for k in range(n)]


def proglasen(n_poslije=0):
    """The zigzag up to its declaration plus n_poslije more of its candles: (candles, the live range)."""
    c = cik_cak(120)
    prvi = next(i for i in range(N, len(c)) if jezgra.test_raspona(c, i + 1, P))
    c = c[:prvi + 1 + n_poslije]
    _g, ep = jezgra.epizode(c, P)
    return c, ep


class Sudac(unittest.TestCase):
    """The audit referee's figures (7.12.2026.) on the same 4-hour candles: the definition here IS his."""

    @classmethod
    def setUpClass(cls):
        cls.gotove, cls.otvoreno, cls.po = [], 0, {}
        for sim, (_mint, c) in fx().items():
            g, ep = jezgra.epizode(c, P)
            cls.po[sim] = (g, ep)
            cls.gotove += g
            cls.otvoreno += ep is not None

    def test_parametri_su_sucevi(self):
        self.assertEqual({k: P[k] for k in ("svijeca_s", "prozor", "sirina_min", "sirina_max", "pomak_dio", "zona_dio",
                                            "dodira_min", "proboj", "blijedi_svijeca")},
                         {"svijeca_s": 14400, "prozor": 42, "sirina_min": 0.2, "sirina_max": 0.8, "pomak_dio": 3,
                          "zona_dio": 3, "dodira_min": 2, "proboj": 0.07, "blijedi_svijeca": 60})
        self.assertFalse([k for k in P if k.startswith("_")])

    def test_brojke_suca(self):
        u = jezgra.ucinak(self.gotove)
        z = u["zavrseno"]
        self.assertEqual(len(fx()), 69)
        self.assertEqual((len(self.gotove) + self.otvoreno, len(self.gotove), self.otvoreno), (331, 313, 18))
        self.assertEqual(z, 313)
        self.assertEqual([round(u[k] / D, 1) for k in ("med_zivot_s", "q1_zivot_s", "q3_zivot_s")], [10.0, 5.0, 18.2])
        self.assertEqual((u["dolje"], u["gore"], u["izblijedio"], u["rupa"]), (218, 94, 1, 0))
        self.assertEqual([round(100 * u[k] / z) for k in ("dolje", "gore")], [70, 30])
        self.assertEqual((u["bez_hoda"], u["jedan_hod"], u["dva_plus"]), (157, 83, 73))
        self.assertEqual([round(100 * u[k] / z) for k in ("bez_hoda", "jedan_hod", "dva_plus")], [50, 27, 23])
        self.assertEqual(round(sum(e["hodova"] for e in self.gotove) / z, 2), 1.02)

    def test_troll_devet_raspona(self):
        g, ep = self.po["TROLL"]
        self.assertEqual([(f"{e['lo']:.4f}", f"{e['hi']:.4f}", e.get("kako"), e["hodova"]) for e in g + [ep]],
                         [("0.0465", "0.0595", "gore", 0), ("0.0492", "0.0740", "dolje", 0),
                          ("0.0384", "0.0529", "gore", 4), ("0.0404", "0.0654", "gore", 2),
                          ("0.0440", "0.0589", "dolje", 2), ("0.0320", "0.0448", "dolje", 0),
                          ("0.0285", "0.0388", "dolje", 0), ("0.0259", "0.0319", "dolje", 0),
                          ("0.0169", "0.0258", None, 5)])
        for a, b in zip(g, g[1:] + [ep]):   # the search for the next one starts after the end: never two at once
            self.assertGreater(b["od_ts"], a["do_ts"])

    def test_bez_zakljucavanja_raspon_treperi(self):
        """Why the range is latched: the bare test, asked again at every candle, gives 1,253 episodes and most last
        hours (the referee's figure), which is useless to show or to trade."""
        ep = []
        for _mint, c in fx().values():
            c, traje = jezgra.popuni(c, H), 0
            for i in range(N, len(c)):
                if jezgra.test_raspona(c, i, P):
                    traje += 1
                elif traje:
                    ep.append(traje)
                    traje = 0
        self.assertEqual(len(ep), 1253)
        self.assertEqual(statistics.median(ep) * 4, 12)
        self.assertEqual(round(100 * sum(1 for v in ep if v < 6) / len(ep)), 72)


class Definicija(unittest.TestCase):
    def test_test_raspona(self):
        c = cik_cak(60)
        self.assertEqual(jezgra.test_raspona(c, 45, P), (1.0, 1.3))
        self.assertIsNone(jezgra.test_raspona(c, N - 1, P), "manje svijeća od prozora")
        self.assertIsNone(jezgra.test_raspona(c, N, P), "isti pojas, ali cijena je na kraju daleko od početka")
        self.assertIsNone(jezgra.test_raspona(cik_cak(60, vrh=1.1), 45, P), "preuzak pojas")
        self.assertIsNone(jezgra.test_raspona(cik_cak(60, vrh=2.0), 45, P), "preširok pojas nije raspon")
        rast = [(i * H, 1 + 0.007 * i, 1 + 0.007 * (i + 1), 1 + 0.007 * i, 1 + 0.007 * (i + 1)) for i in range(N)]
        self.assertIsNone(jezgra.test_raspona(rast, N, P), "trend nije raspon")
        jednom = cik_cak(N, pola=21)   # down at the start, up once, down at the end: the top is visited only once
        self.assertIsNone(jezgra.test_raspona(jednom, N, P), "jedan dolazak na vrh nije dovoljan")

    def test_proglasen_jednom_granice_se_ne_micu(self):
        c, ep = proglasen()
        self.assertEqual((ep["lo"], ep["hi"], ep["hodova"]), (1.0, 1.3, 0))
        self.assertEqual(ep["od_ts"], c[-1][0] + H)
        self.assertEqual(len(c) - 1, next(i for i in range(N, 120) if jezgra.test_raspona(cik_cak(120), i + 1, P)))
        t = c[-1][0]
        # wicks far outside and closes inside 7 % of the bounds: still the same range with the same bounds
        jos = [(t + H, 1.15, 1.45, 1.15, 1.2), (t + 2 * H, 1.2, 1.2, 0.8, 1.1), (t + 3 * H, 1.1, 1.39, 1.1, 1.39),
               (t + 4 * H, 1.39, 1.39, 0.931, 0.931)]
        g, ep2 = jezgra.epizode(c + jos, P)
        self.assertEqual(g, [])
        self.assertEqual((ep2["od_ts"], ep2["lo"], ep2["hi"]), (ep["od_ts"], 1.0, 1.3))

    def test_kraj_zatvaranjem_izvan_granica(self):
        c, ep = proglasen()
        t = c[-1][0]
        for cijena, kako in ((0.92, jezgra.DOLJE), (1.40, jezgra.GORE)):
            g, zivi = jezgra.epizode(c + [(t + H, 1.15, max(1.15, cijena), min(1.15, cijena), cijena)], P)
            self.assertIsNone(zivi)
            self.assertEqual([(e["kako"], e["od_ts"], e["do_ts"], e["lo"], e["hi"]) for e in g],
                             [(kako, ep["od_ts"], t + 2 * H, 1.0, 1.3)])

    def test_izblijedio(self):
        c, ep = proglasen()
        n = int(P["blijedi_svijeca"])
        g, zivi = jezgra.epizode(c + ravna(c, n - 1, 1.15), P)
        self.assertEqual(g, [])
        self.assertIsNotNone(zivi, "jedna svijeća prije isteka raspon je još živ")
        g, zivi = jezgra.epizode(c + ravna(c, n, 1.15), P)
        self.assertEqual([(e["kako"], e["do_ts"]) for e in g], [(jezgra.IZBLIJEDIO, c[-1][0] + (n + 1) * H)])
        self.assertIsNone(zivi)

    def test_hodovi_od_dna_do_vrha(self):
        c, _ep = proglasen()
        t = c[-1][0]
        dno, vrh, sredina = (1.15, 1.15, 1.02, 1.05), (1.15, 1.28, 1.15, 1.25), (1.15, 1.16, 1.14, 1.15)
        niz = [vrh, dno, sredina, vrh, vrh, sredina, dno, dno, vrh]
        _g, ep = jezgra.epizode(c + [(t + (k + 1) * H, *x) for k, x in enumerate(niz)], P)
        self.assertEqual(ep["hodova"], 2, "vrh bez prethodnog dna nije hod; dno pa vrh jest, i to jednom")

    def test_dvostruki_dodir(self):
        """One candle that reaches BOTH outer zones counts as a full move, whichever way it went: the referee's code
        reads the lower zone first. A red candle (top to bottom) is therefore counted as a move up that did not
        happen in that order, and the walk up after it is counted again.
        Measured on the referee's candles: 110 such candles inside live ranges, 40 of them red; 320 moves by this
        rule, 296 if the candle's direction decided. Kept as is, because the published figures are these."""
        c, _ep = proglasen()
        t = c[-1][0]
        zelena, crvena = (1.03, 1.28, 1.02, 1.27), (1.27, 1.28, 1.02, 1.03)
        for svijeca in (zelena, crvena):
            _g, ep = jezgra.epizode(c + [(t + H, *svijeca)], P)
            self.assertEqual((ep["hodova"], ep["faza"]), (1, "G"))
        gore = (1.03, 1.28, 1.03, 1.27)
        _g, ep = jezgra.epizode(c + [(t + H, *crvena), (t + 2 * H, *gore)], P)
        self.assertEqual(ep["hodova"], 2, "crvena svijeća i hod prema gore nakon nje: oba se broje")

    def test_rupe_do_jednog_prozora_pune_se_ravno(self):
        c = [(0, 1.0, 1.1, 0.9, 1.05), (5 * H, 1.05, 1.2, 1.0, 1.1)]
        p = jezgra.popuni(c, H)
        self.assertEqual([r[0] for r in p], [k * H for k in range(6)])
        self.assertEqual(p[1:5], [(k * H, 1.05, 1.05, 1.05, 1.05) for k in range(1, 5)])

    def test_prekid_podataka_zavrsava_raspon_kao_rupa(self):
        c, ep = proglasen(n_poslije=3)
        rupa = int(P["rupa_svijeca"])
        dalje = cik_cak(120, t0=c[-1][0] + (rupa + 2) * H)   # rupa + 1 candles are missing
        g, zivi = jezgra.epizode(c + dalje, P)
        self.assertEqual((g[0]["kako"], g[0]["do_ts"], g[0]["od_ts"]), (jezgra.RUPA, c[-1][0] + H, ep["od_ts"]))
        u = jezgra.ucinak(g)
        self.assertEqual((u["rupa"], u["zavrseno"], u["dolje"], u["gore"]), (1, len(g) - 1, 0, 0),
                         "prekid nije ishod: ne broji se ni kao pad ni kao proboj")
        kasnije = [e for e in g[1:]] + ([zivi] if zivi else [])
        self.assertTrue(kasnije)
        self.assertGreaterEqual(kasnije[0]["od_ts"], dalje[0][0] + (N + 1) * H,
                                "nakon prekida treba cijeli prozor novih svijeća")
        # one candle fewer is missing: filled flat, the range lives on
        g2, zivi2 = jezgra.epizode(c + cik_cak(10, t0=c[-1][0] + (rupa + 1) * H), P)
        self.assertEqual((g2, zivi2["od_ts"]), ([], ep["od_ts"]))

    def test_ucinak_prazan(self):
        u = jezgra.ucinak([])
        self.assertEqual((u["zavrseno"], u["med_zivot_s"]), (0, None))


class UKoracima(unittest.TestCase):
    """The job reads a few new candles a pass and keeps a small state: that must give exactly what one read of the
    whole history gives, whatever the split, with the state stored as plain values in between."""

    def _koraci(self, c, rez):
        rupa = int(P["rupa_svijeca"])
        st, gotove, k = None, [], 0
        for korak in itertools.cycle(rez):
            if k >= len(c):
                break
            nove = c[k:k + korak]
            rep = []
            if st is not None:
                od = nove[0][0] - (N + rupa + 1) * H
                rep = [r for r in c[:k] if od <= r[0] <= st["obradeno_ts"]]
            g, st = jezgra.obradi(rep + nove, st, P)
            st = json.loads(json.dumps(st))   # the state survives being stored
            gotove += g
            k += korak
        return gotove, st["ep"]

    def test_isto_kao_odjednom(self):
        for sim in ("TROLL", "CRIME", "PEPECAT", "KLED", "WEN", "MELANIA"):
            c = fx()[sim][1]
            g0, ep0 = jezgra.epizode(c, P)
            for rez in ((1,), (7, 1, 30), (200, 3)):
                g, ep = self._koraci(c, rez)
                self.assertEqual([kljuc(e) for e in g], [kljuc(e) for e in g0], (sim, rez))
                self.assertEqual(ep, ep0, (sim, rez))

    def test_prekid_izmedu_dva_citanja(self):
        c, ep = proglasen(n_poslije=3)
        _g, st = jezgra.obradi(c, None, P)
        dalje = cik_cak(120, t0=c[-1][0] + (int(P["rupa_svijeca"]) + 2) * H)
        g, st = jezgra.obradi(dalje, st, P)   # nothing connects the new candles to the old: no tail is needed
        g0, ep0 = jezgra.epizode(c + dalje, P)
        self.assertEqual([kljuc(e) for e in g], [kljuc(e) for e in g0])
        self.assertEqual(g[0]["kako"], jezgra.RUPA)
        self.assertEqual(st["ep"], ep0)

    def test_bez_repa_ne_racuna_naslijepo(self):
        c, _ep = proglasen()
        _g, st = jezgra.obradi(c, None, P)
        with self.assertRaises(ValueError):
            jezgra.obradi([(c[-1][0] + 2 * H, 1.1, 1.2, 1.0, 1.1)], st, P)

    def test_vec_procitano_se_ne_cita_dvaput(self):
        c, ep = proglasen(n_poslije=5)
        _g, st = jezgra.obradi(c, None, P)
        prije = json.dumps(st, sort_keys=True)
        g, st = jezgra.obradi(c[-60:], st, P)
        self.assertEqual((g, json.dumps(st, sort_keys=True)), ([], prije))


ZEC_MINT = "ZecAaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa1"
ZCAT_MINT = "ZcatBbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb2"
ZEC_PX, ZCAT_PX = 736.9, 0.0162


class StranaPoola(unittest.TestCase):
    """The pool-side trap: a pool "ZEC / ZCAT" asked for candles by its address alone answers with ZEC's price."""

    def _sat(self, n, cijena, t0=1_790_000_000 // 3600 * 3600):
        return [(t0 + k * 3600, cijena, cijena * 1.01, cijena * 0.99, cijena) for k in range(n)]

    def _snimke(self, sat, cijena):
        return [(ts + 1800, cijena) for ts, *_ in sat]

    def test_cuvar_odbija_cijenu_drugog_tokena(self):
        sat = self._sat(60, ZEC_PX)
        v = svijece.strana(sat, self._snimke(sat, ZCAT_PX), P)
        self.assertIs(v["ok"], False)
        self.assertGreater(v["omjer"], 10_000)
        self.assertEqual(len(v["lose"]), 60)

    def test_cuvar_propusta_vlastitu_cijenu(self):
        sat = self._sat(60, ZCAT_PX)
        v = svijece.strana(sat, self._snimke(sat, ZCAT_PX * 1.03), P)
        self.assertIs(v["ok"], True)
        self.assertEqual((v["lose"], v["n"]), (set(), int(P["omjer_sati"])))

    def test_bez_zajednickih_sati_nema_presude(self):
        sat = self._sat(60, ZCAT_PX)
        self.assertIsNone(svijece.strana(sat, [], P)["ok"])
        self.assertIsNone(svijece.strana(sat, self._snimke(sat[:2], ZCAT_PX), P)["ok"])

    def test_jedan_los_sat(self):
        sat = self._sat(30, ZCAT_PX)
        sat[10] = (sat[10][0], ZEC_PX, ZEC_PX, ZEC_PX, ZEC_PX)
        v = svijece.strana(sat, self._snimke(sat, ZCAT_PX), P)
        self.assertIs(v["ok"], True)
        self.assertEqual(v["lose"], {sat[10][0]})
        t0 = sat[8][0] // H * H
        s4 = svijece.slozi(sat, [], t0, t0 + 2 * H, P, lose=v["lose"])
        self.assertLess(max(r[2] for r in s4), 1.0, "odbijeni sat ne ulazi u 4-satnu svijeću")

    def test_sati_bez_snimke_vrijede_samo_dok_nema_skoka(self):
        """Hours no snapshot can check: a change of the pool's side is a jump of orders of magnitude."""
        t0 = 1_790_000_000 // 3600 * 3600
        tudi, nasi = self._sat(30, ZEC_PX, t0), self._sat(30, ZCAT_PX, t0 + 30 * 3600)
        self.assertEqual(svijece.bez_skoka(tudi + nasi, P), nasi, "prvi prolaz: ostaje dio spojen s provjerenim krajem")
        self.assertEqual(svijece.bez_skoka(nasi, P), nasi)
        self.assertEqual(svijece.bez_skoka([], P), [])
        kasnije = self._sat(5, ZCAT_PX * 1.5, t0) + self._sat(5, ZEC_PX, t0 + 5 * 3600)
        self.assertEqual(svijece.bez_skoka(kasnije, P, poznata=ZCAT_PX), kasnije[:5],
                         "kasniji prolaz: ostaje dio spojen sa zadnjom spremljenom cijenom")
        self.assertEqual(svijece.bez_skoka(kasnije[5:], P, poznata=ZCAT_PX), [])
        pad = self._sat(3, ZCAT_PX, t0) + self._sat(3, ZCAT_PX / 8, t0 + 3 * 3600)   # a crash is not a change of side
        self.assertEqual(svijece.bez_skoka(pad, P), pad)
        self.assertEqual(svijece.bez_skoka(pad, P, poznata=ZCAT_PX * 2), pad)
        # one bad print (a wick 50 times the price, or a whole candle somewhere else) is skipped, the rest stays
        los = list(nasi)
        los[10] = (los[10][0], ZCAT_PX, ZCAT_PX * 50, ZCAT_PX, ZCAT_PX)
        los[20] = (los[20][0], ZEC_PX, ZEC_PX, ZEC_PX, ZEC_PX)
        dobri = [r for k, r in enumerate(los) if k not in (10, 20)]
        self.assertEqual(svijece.bez_skoka(los, P), dobri)
        self.assertEqual(svijece.bez_skoka(los, P, poznata=ZCAT_PX), dobri)

    def test_dohvat_po_adresi_poola_sprema_cijenu_prvog_tokena(self):
        """The whole path, with GeckoTerminal answering as the real one does (checked 8.12.2026. on the pool
        ZEC / ZCAT): DexScreener lists the pair with ZCAT as its base token, so veliki/universe.group files the pool
        under ZCAT; veliki/store.fill then asks for candles by the pool's address, and a request that does not name
        the token is answered with the price of GeckoTerminal's first token, ZEC.
        Today the request does not name the token, so ZEC's candles are stored under ZCAT and the guard rejects them.
        When the fetcher is fixed to name the token (handover: veliki/store.py gt_ohlcv), the other branch holds:
        the stored candles are ZCAT's and the guard lets them through. Either way the price that reaches the range
        calculation is the token's own."""
        from event_calendar import http
        from kol import measure
        now = 1_790_000_000 // 3600 * 3600
        par = {"chainId": "solana", "pairAddress": "PoolZecZcat", "baseToken": {"address": ZCAT_MINT, "symbol": "ZCAT"},
               "quoteToken": {"address": ZEC_MINT, "symbol": "ZEC"}, "priceUsd": str(ZCAT_PX),
               "liquidity": {"usd": 511_000}, "marketCap": 16_800_000, "volume": {"h24": 900_000}}
        g = universe.group([par])
        self.assertEqual(list(g), [ZCAT_MINT])
        pool = g[ZCAT_MINT]["deep"]["pairAddress"]
        zahtjevi = []

        def get_json(url, params=None, **kw):
            params = dict(params or {})
            zahtjevi.append((url, params))
            cijena = ZCAT_PX if params.get("token") in (ZCAT_MINT, "quote") else ZEC_PX
            kraj = int(params["before_timestamp"]) // 3600 * 3600
            rows = [[kraj - k * 3600, cijena, cijena * 1.01, cijena * 0.99, cijena, 1000.0]
                    for k in range(1, min(int(params["limit"]), 100) + 1)]
            return {"data": {"attributes": {"ohlcv_list": rows}},
                    "meta": {"base": {"address": ZEC_MINT}, "quote": {"address": ZCAT_MINT}}}
        with tempfile.TemporaryDirectory() as d:
            con = midcap.connect(os.path.join(d, "midcap.db"))
            with mock.patch.object(http, "get_json", get_json), mock.patch.dict(vstore.FETCH, {}, clear=True), \
                    mock.patch.object(measure._GT, "wait", lambda: None):
                vstore.fill(con, ZCAT_MINT, pool, now, 1, tables=("c1h",))
            sat = svijece.satne(con, ZCAT_MINT, 0)
            con.close()
        self.assertTrue(zahtjevi and all(pool in u for u, _p in zahtjevi))
        self.assertTrue(sat)
        v = svijece.strana(sat, self._snimke(sat, ZCAT_PX), P)
        imenuje_token = all(p.get("token") for _u, p in zahtjevi)
        if imenuje_token:
            self.assertAlmostEqual(sat[-1][4], ZCAT_PX)
            self.assertIs(v["ok"], True)
        else:
            self.assertAlmostEqual(sat[-1][4], ZEC_PX, msg="pod mintom ZCAT spremljena je cijena ZEC-a")
            self.assertGreater(sat[-1][4] / ZCAT_PX, 10_000)
            self.assertIs(v["ok"], False)


class Slaganje(unittest.TestCase):
    T = 1_790_000_000 // H * H

    def test_samo_satne(self):
        t = self.T
        sat = [(t, 1.0, 1.2, 0.95, 1.1), (t + 3600, 1.1, 1.3, 1.05, 1.25), (t + 7200, 1.25, 1.26, 0.9, 0.92),
               (t + 10800, 0.92, 1.0, 0.91, 0.99), (t + H, 0.99, 1.5, 0.99, 1.4)]
        self.assertEqual(svijece.slozi(sat, [], t, t, P),
                         [(t, 1.0, 1.3, 0.9, 0.99, svijece.SATNE)])   # the candle of the next step is not this one's

    def test_samo_snimke(self):
        t = self.T
        snap = [(t + 90, 2.0), (t + 5000, 2.4), (t + 9000, 1.9), (t + 14000, 2.1)]
        self.assertEqual(svijece.slozi([], snap, t, t, P), [(t, 2.0, 2.4, 1.9, 2.1, svijece.SNIMKE)])

    def test_oboje_i_svijeca_koja_se_jos_stvarala(self):
        t = self.T
        sat = [(t, 1.0, 1.2, 0.95, 1.1), (t + 3600, 1.1, 1.15, 1.05, 1.12)]
        snap = [(t + 3600 + 3000, 1.3), (t + 7200 + 100, 1.28)]
        # complete hourly candles: the hour's close comes after a snapshot inside that hour
        s = svijece.slozi(sat, snap[:1], t, t, P)
        self.assertEqual(s, [(t, 1.0, 1.3, 0.95, 1.12, svijece.OBOJE)])
        # the newest stored hourly candle may have been fetched half-way: a later snapshot is the newer price
        s = svijece.slozi(sat, snap[:1], t, t, P, zadnja_c1h=t + 3600)
        self.assertEqual(s, [(t, 1.0, 1.3, 0.95, 1.3, svijece.OBOJE)])
        s = svijece.slozi(sat, snap, t, t, P, zadnja_c1h=t + 3600)
        self.assertEqual(s[0][4], 1.28)

    def test_samo_trazeni_koraci_i_bez_praznih(self):
        t = self.T
        snap = [(t - 10, 1.0), (t + 10, 1.1), (t + 2 * H + 10, 1.2), (t + 3 * H + 10, 1.3)]
        s = svijece.slozi([], snap, t, t + 2 * H, P)
        self.assertEqual([r[0] for r in s], [t, t + 2 * H])   # the empty step gives no candle (it is filled flat later)

    def test_neispravne_satne_se_ne_citaju(self):
        con = sqlite3.connect(":memory:")
        con.executescript(midcap.SCHEMA)
        con.executemany("INSERT INTO c1h VALUES ('M',?,?,?,?,?,0)",
                        [(0, 1, 2, 0.5, 1.5), (3600, 0, 2, 0.5, 1.5), (7200, 1, 0.4, 0.5, 1.5), (10800, 1, None, 1, 1),
                         (14400, 1.0, 1.1, 1.05, 1.2)])
        self.assertEqual(svijece.satne(con, "M", 0), [(0, 1.0, 2.0, 0.5, 1.5), (14400, 1.0, 1.2, 1.0, 1.2)])
        self.assertEqual(svijece.zadnja_satna(con, "M"), 14400)
        self.assertEqual(svijece.cijena_sada(con, 1), (None, None))
        con.close()


class Sakupljac:
    """A stand-in midcap.db with the collector's real schema: hourly candles and 90-second price snapshots that add
    up EXACTLY to the given 4-hour candles, written only when their time has come (as the collector fills them)."""

    def __init__(self, path):
        self.path = path
        self.con = midcap.connect(path)
        self.red, self.i, self.n = [], 0, 0

    def token(self, mint, simbol, svijece4, vol24=1e6, c1h_puta=1.0, c1h=True, snimke=True):
        self.n += 1
        self.con.execute("INSERT INTO tokens (mint, id, symbol, pool, member, vol24) VALUES (?,?,?,?,1,?)",
                         (mint, self.n, simbol, "Pool" + simbol, vol24))
        for ts, o, h, lo, c in svijece4:
            for k, (so, sh, sl, sc) in enumerate(((o, h, o, h), (h, h, lo, lo), (lo, c, lo, c), (c, c, c, c))):
                t = ts + k * 3600
                if c1h:
                    f = c1h_puta
                    self.red.append((t + 3600, "c1h", (mint, t, so * f, sh * f, sl * f, sc * f, 0.0)))
                if snimke:
                    self.red.append((t + 3500, "snap", (self.n, t + 3500, sc)))
        self.red.sort(key=lambda r: r[0])
        self.con.commit()
        return self.n

    def do(self, now):
        while self.i < len(self.red) and self.red[self.i][0] <= now:
            _ts, tablica, r = self.red[self.i]
            if tablica == "c1h":
                self.con.execute("INSERT OR REPLACE INTO c1h VALUES (?,?,?,?,?,?,?)", r)
            else:
                self.con.execute("INSERT OR REPLACE INTO snap (id, ts, px) VALUES (?,?,?)", r)
            self.i += 1
        self.con.commit()

    def zaboravi(self, prije_ts):
        """The collector's retention: rows older than this are gone from ITS tables (this stand-in database only)."""
        self.con.execute("DELETE FROM c1h WHERE ts < ?", (prije_ts,))
        self.con.execute("DELETE FROM snap WHERE ts < ?", (prije_ts,))
        self.con.commit()

    def zaboravi_snimke(self, prije_ts):
        self.con.execute("DELETE FROM snap WHERE ts < ?", (prije_ts,))
        self.con.commit()

    def clan(self, mint, da):
        self.con.execute("UPDATE tokens SET member=? WHERE mint=?", (1 if da else 0, mint))
        self.con.commit()


SIMBOLI = ("TROLL", "VINE", "KLED", "CRIME")
KRAJ = 1796673600 + H + 60            # one minute after the referee's last candle closed
PRVI = 1782288000 + 50 * D + 600      # the first pass: the collector has 50 days of hourly candles by then
KORACI = (H, H, 2 * H, 3 * H, D, 2 * D, 5 * 3600, 3 * D, 7 * 3600)


def odvrti(mapa, simboli=SIMBOLI, kraj=KRAJ, zaboravlja=True, p=None):
    """Passes of the job from PRVI to `kraj` over a growing stand-in collector database.
    Returns (raspon.db path, midcap.db path, lines, [counters of every pass])."""
    mpath, rpath = os.path.join(mapa, "midcap.db"), os.path.join(mapa, "raspon.db")
    sak = Sakupljac(mpath)
    for k, sim in enumerate(simboli):
        mint, c = fx()[sim]
        sak.token(mint, sim, c, vol24=1e6 - k)
    linije, brojaci = [], []
    now = PRVI
    for korak in itertools.cycle(KORACI):
        sak.do(now)
        with mock.patch.object(posao.time, "time", side_effect=AssertionError("posao ne smije čitati sat")):
            brojaci.append(posao.prolaz(now=now, log=linije.append, mid_path=mpath, path=rpath, p=p))
        if zaboravlja:
            sak.zaboravi(now - 3 * D)
        if now >= kraj:
            break
        now = min(kraj, now + korak)
    sak.con.close()
    return rpath, mpath, linije, brojaci


def sve_tablice(path):
    con = sqlite3.connect(path)
    try:
        return {t: con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()
                for t in ("tokeni", "svijece", "epizode", "stanje", "kv")}
    finally:
        con.close()


class Posao(unittest.TestCase):
    """The job end to end, with a fixed clock: 4 of the referee's tokens through a collector database that forgets
    everything older than 3 days (the real one keeps hourly candles 55 days and snapshots 14)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rpath, cls.mpath, cls.linije, cls.brojaci = odvrti(cls.tmp.name)
        cls.od_b = od_b = (PRVI - int(P["povijest_dana"]) * D) // H * H
        do_b = KRAJ // H * H - H
        cls.ocekivano = {}
        for sim in SIMBOLI:
            mint, c = fx()[sim]
            cls.ocekivano[sim] = jezgra.epizode([r for r in c if od_b <= r[0] <= do_b], P)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _tid(self, con, sim):
        return con.execute("SELECT tid FROM tokeni WHERE mint=?", (fx()[sim][0],)).fetchone()[0]

    def test_rasponi_jednaki_izracunu_odjednom(self):
        con = store.ro(self.rpath)
        try:
            for sim in SIMBOLI:
                g, ep = self.ocekivano[sim]
                red = store.epizode(con, self._tid(con, sim))
                self.assertEqual([kljuc(e) for e in red], [kljuc(e) for e in g] + ([kljuc(ep)] if ep else []), sim)
        finally:
            con.close()
        self.assertGreater(len(self.brojaci), 100)
        self.assertTrue(all(b["ok"] and not b["greske"] and not b["preskoceno"] for b in self.brojaci))
        ukupno = sum(len(g) + (ep is not None) for g, ep in self.ocekivano.values())
        self.assertEqual(sum(b["proglaseno"] for b in self.brojaci), ukupno)
        self.assertEqual(sum(b["dolje"] + b["gore"] + b["izblijedio"] + b["rupa"] for b in self.brojaci),
                         sum(len(g) for g, _ep in self.ocekivano.values()))

    def test_troll_cijela_povijest(self):
        g, ep = self.ocekivano["TROLL"]
        self.assertEqual((len(g), f"{ep['lo']:.4f}", f"{ep['hi']:.4f}", ep["hodova"]), (8, "0.0169", "0.0258", 5))
        r = citaj.za_token(fx()["TROLL"][0], now=KRAJ, path=self.rpath)
        self.assertEqual((r["status"], r["u_rasponu"], r["simbol"]), ("raspon", True, "TROLL"))
        self.assertEqual((r["dno"], r["vrh"], r["od_ts"], r["hodova"]), (ep["lo"], ep["hi"], ep["od_ts"], 5))
        self.assertAlmostEqual(r["sirina"], ep["hi"] / ep["lo"] - 1)
        self.assertEqual(r["traje_s"], KRAJ // H * H - ep["od_ts"])
        zadnja = fx()["TROLL"][1][-1][4]
        self.assertEqual(r["cijena"], zadnja)
        self.assertAlmostEqual(r["polozaj"], (zadnja - ep["lo"]) / (ep["hi"] - ep["lo"]))
        self.assertEqual(r["povijest"], {"zavrseno": 8, "dolje": 5, "gore": 3, "izblijedio": 0, "prekinuto": 0,
                                         "med_zivot_s": statistics.median(e["do_ts"] - e["od_ts"] for e in g)})
        self.assertEqual((r["zadnji"]["kako"], r["zadnji"]["do_ts"]), (g[-1]["kako"], g[-1]["do_ts"]))
        self.assertEqual((r["pokriveno"]["svijeca"], r["pokriveno"]["dana"]), (1000, round(1000 * H / D, 1)))
        pov = citaj.povijest(fx()["TROLL"][0], path=self.rpath)
        self.assertEqual(len(pov), 9)
        self.assertIsNone(pov[0]["do_ts"])
        self.assertEqual([(x["dno"], x["vrh"], x["kako"], x["hodova"]) for x in reversed(pov[1:])],
                         [(e["lo"], e["hi"], e["kako"], e["hodova"]) for e in g])

    def test_svijece_spremljene_jednom_i_tocno(self):
        con = store.ro(self.rpath)
        try:
            for sim in ("TROLL", "KLED"):   # KLED's first days are older than the first pass reads
                red = store.rep(con, self._tid(con, sim), 0, 10 ** 11)
                self.assertEqual(red, [r for r in fx()[sim][1] if r[0] >= self.od_b], sim)
            self.assertEqual(len(store.rep(con, self._tid(con, "TROLL"), 0, 10 ** 11)), 1000)
            # the first pass reads snapshots only for the newest hours (for the check); later candles have both
            izvori = {r[0] for r in con.execute("SELECT DISTINCT izvor FROM svijece")}
            self.assertEqual(izvori, {svijece.SATNE, svijece.OBOJE})
        finally:
            con.close()

    def test_u_rasponu_sada_najblizi_dnu_prvi(self):
        lista = citaj.u_rasponu_sada(now=KRAJ, path=self.rpath)
        self.assertEqual([r["simbol"] for r in lista], ["VINE", "TROLL", "KLED"])
        self.assertEqual([round(r["polozaj"], 2) for r in lista], [0.01, 0.30, 0.85])
        self.assertTrue(all(r["u_rasponu"] and r["status"] == "raspon" for r in lista))
        self.assertEqual([r["simbol"] for r in citaj.u_rasponu_sada(limit=1, now=KRAJ, path=self.rpath)], ["VINE"])
        crime = citaj.za_token(fx()["CRIME"][0], now=KRAJ, path=self.rpath)
        self.assertEqual((crime["status"], crime["u_rasponu"], crime["dno"], crime["polozaj"]),
                         ("nema", False, None, None))
        self.assertIsNone(citaj.za_token("NepoznatMint", now=KRAJ, path=self.rpath))

    def test_ucinak_svih_i_pokrivenost_su_izracunati(self):
        gotove = [e for g, _ep in self.ocekivano.values() for e in g]
        u = citaj.ucinak(path=self.rpath)
        for k, v in jezgra.ucinak(gotove).items():
            self.assertEqual(u[k], v, k)
        self.assertEqual((u["proglaseno"], u["otvoreno"], u["tokena"], u["tokena_s_rasponom"], u["ts"]),
                         (len(gotove) + 3, 3, 4, 4, KRAJ))
        pk = citaj.pokrivenost(path=self.rpath)
        self.assertEqual((pk["tokena"], pk["kriva_strana"], pk["po_statusu"]), (4, 0, {"raspon": 3, "nema": 1}))
        prva = min(r[0] for sim in SIMBOLI for r in fx()[sim][1] if r[0] >= self.od_b)
        self.assertEqual((pk["dana_max"], pk["dana_min"]), (round((KRAJ // H * H - prva) / D, 1), 166.7))

    def test_stari_izracun_se_cita_kao_zastario(self):
        kasnije = KRAJ + int(float(P["citanje_max_h"]) * 3600) + 60
        r = citaj.za_token(fx()["TROLL"][0], now=kasnije, path=self.rpath)
        self.assertEqual((r["status"], r["u_rasponu"], r["dno"], r["polozaj"]), ("zastarjelo", False, None, None))
        self.assertEqual(citaj.u_rasponu_sada(now=kasnije, path=self.rpath), [])
        self.assertIn("Nemamo svježu cijenu", r["recenice"]["hr"][0])

    def test_citanje_bez_sata_i_bez_baze(self):
        with mock.patch.object(citaj.time, "time", side_effect=AssertionError("sat")):
            self.assertTrue(citaj.u_rasponu_sada(now=KRAJ, path=self.rpath))
        nema = os.path.join(self.tmp.name, "nema.db")
        self.assertIsNone(citaj.za_token("x", path=nema))
        self.assertEqual(citaj.u_rasponu_sada(path=nema), [])
        self.assertEqual(citaj.povijest("x", path=nema), [])
        self.assertIsNone(citaj.ucinak(path=nema))
        self.assertIsNone(citaj.pokrivenost(path=nema))

    def test_isti_ulaz_isti_redci(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            kraj = PRVI + 12 * D
            ra = odvrti(a, ("TROLL", "CRIME"), kraj)[0]
            rb = odvrti(b, ("TROLL", "CRIME"), kraj)[0]
            ta, tb = sve_tablice(ra), sve_tablice(rb)
            for t in ("tokeni", "svijece", "epizode", "stanje"):
                self.assertEqual(ta[t], tb[t], t)
            ka, kb = (json.loads(dict(x["kv"])["zadnji"]) for x in (ta, tb))
            for k in ("s", "line"):   # the pass's own duration is the only thing that may differ
                ka.pop(k), kb.pop(k)
            self.assertEqual(ka, kb)

    def test_red_u_logu_i_status_s_komandne_linije(self):
        zadnja = self.linije[-1]
        self.assertTrue(zadnja.startswith("raspon: 4 tokena, 3 u rasponu sada; "), zadnja)
        self.assertEqual(len(self.linije), len(self.brojaci))
        env = {k: v for k, v in os.environ.items() if k not in ("SENTRY_DSN", "DATA_DIR")}
        env["RASPON_DB"] = self.rpath
        out = subprocess.run([sys.executable, os.path.join(ROOT, "raspon", "posao.py"), "status", "--tokeni"],
                             env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines()[0], zadnja)
        self.assertIn("pokriveno 4 tokena", out.stdout)
        self.assertRegex(out.stdout, r"TROLL\s+166\.7 d\s+1000 svijeća\s+raspon")


class PosaoRubovi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mpath, self.rpath = os.path.join(self.tmp.name, "midcap.db"), os.path.join(self.tmp.name, "raspon.db")
        self.linije = []

    def _prolaz(self, now, **kw):
        return posao.prolaz(now=now, log=self.linije.append, mid_path=self.mpath, path=self.rpath, **kw)

    def _stanje(self, mint):
        con = store.ro(self.rpath)
        try:
            return store.stanja(con).get(mint)
        finally:
            con.close()

    def test_bez_baze_sakupljaca_nista_se_ne_mijenja(self):
        s = self._prolaz(PRVI)
        self.assertEqual(s, {"ok": False})
        self.assertEqual(self.linije, ["raspon: baza sakupljača midcapova nije dostupna, ništa nije mijenjano"])
        self.assertFalse(os.path.exists(self.rpath))
        env = {k: v for k, v in os.environ.items() if k not in ("SENTRY_DSN", "DATA_DIR")}
        env.update(RASPON_DB=self.rpath, MIDCAP_DB=self.mpath)
        out = subprocess.run([sys.executable, os.path.join(ROOT, "raspon", "posao.py"), "prolaz"],
                             env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, self.linije[0]), out.stderr)
        self.assertFalse(os.path.exists(self.rpath))

    def test_kriva_strana_poola_racuna_se_samo_iz_snimki(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c, c1h_puta=ZEC_PX / ZCAT_PX)   # the hourly candles are the other token's price
        sak.do(PRVI)
        s = self._prolaz(PRVI)
        self.assertEqual((s["tokena"], s["kriva_strana"]), (1, 1))
        self.assertIn("satne svijeće krive strane poola kod 1 tokena", self.linije[-1])
        red = self._stanje(mint)
        self.assertEqual(red["strana"], "kriva")
        con = store.ro(self.rpath)
        try:
            sv = con.execute("SELECT ts, o, h, l, c, izvor FROM svijece ORDER BY ts").fetchall()
        finally:
            con.close()
        do_b = PRVI // H * H - H
        ocekivano = [r for r in c if r[0] <= do_b]
        self.assertEqual({r[5] for r in sv}, {svijece.SNIMKE})
        self.assertEqual([(r[0], r[4]) for r in sv], [(r[0], r[4]) for r in ocekivano], "zatvaranja su tokenova")
        self.assertLess(max(r[2] for r in sv), 1.0)
        self.assertEqual(citaj.pokrivenost(path=self.rpath)["kriva_strana"], 1)
        # the collector's candles get fixed later: from then on they are used again
        sak.red = [(a, t, (r[0], r[1], *(x * ZCAT_PX / ZEC_PX for x in r[2:6]), r[6]) if t == "c1h" else r)
                   for a, t, r in sak.red]
        sak.do(PRVI + 2 * D)
        self._prolaz(PRVI + 2 * D)
        self.assertEqual(self._stanje(mint)["strana"], "ok")
        sak.con.close()

    def test_starija_povijest_s_krive_strane_se_ne_cita(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c)
        prijelom = (PRVI - 20 * D) // H * H    # hourly candles older than this are the other token's price
        sak.red = [(a, t, (r[0], r[1], *(x * ZEC_PX / ZCAT_PX for x in r[2:6]), r[6])
                    if t == "c1h" and r[1] < prijelom else r) for a, t, r in sak.red]
        sak.do(PRVI)
        sak.zaboravi_snimke(PRVI - 14 * D)     # as in production: snapshots reach 14 days back
        self._prolaz(PRVI)
        red = self._stanje(mint)
        self.assertEqual(red["strana"], "ok")
        con = store.ro(self.rpath)
        try:
            sv = con.execute("SELECT ts, h, izvor FROM svijece ORDER BY ts").fetchall()
        finally:
            con.close()
        self.assertLess(max(r[1] for r in sv), 1.0, "nijedna svijeća nema cijenu drugog tokena")
        self.assertEqual(sv[0][0], prijelom, "povijest počinje gdje počinju provjerljive satne svijeće")
        self.assertEqual({r[2] for r in sv}, {svijece.SATNE, svijece.OBOJE})
        sak.con.close()

    def test_krivu_stranu_u_sredini_povijesti_pokrivaju_snimke(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c)
        prijelom = (PRVI - 5 * D) // H * H
        sak.red = [(a, t, (r[0], r[1], *(x * ZEC_PX / ZCAT_PX for x in r[2:6]), r[6])
                    if t == "c1h" and r[1] < prijelom else r) for a, t, r in sak.red]
        sak.do(PRVI)
        sak.zaboravi_snimke(PRVI - 14 * D)
        self._prolaz(PRVI)
        con = store.ro(self.rpath)
        try:
            sv = con.execute("SELECT ts, h, izvor FROM svijece ORDER BY ts").fetchall()
        finally:
            con.close()
        self.assertLess(max(r[1] for r in sv), 1.0)
        self.assertEqual(sv[0][0], (PRVI - 14 * D) // H * H, "prije prijeloma vrijede samo snimke, a one sežu 14 dana")
        self.assertEqual({r[2] for r in sv if r[0] < prijelom}, {svijece.SNIMKE})
        sak.con.close()

    def test_ceka_satne_svijece_pa_krece_iz_snimki(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c, c1h=False)
        sak.do(PRVI)
        s = self._prolaz(PRVI)
        self.assertEqual((s["novih"], self._stanje(mint)["status"]), (0, "ceka"))
        r = citaj.za_token(mint, now=PRVI, path=self.rpath)
        self.assertEqual((r["status"], r["u_rasponu"]), ("ceka", False))
        self.assertIn("Još nemamo dovoljno povijesti", r["recenice"]["hr"][0])
        kasnije = PRVI + int(float(P["cekaj_c1h_h"]) * 3600) + H
        sak.do(kasnije)
        s = self._prolaz(kasnije)
        self.assertGreater(s["novih"], 0)
        self.assertNotEqual(self._stanje(mint)["status"], "ceka")
        sak.con.close()

    def test_satne_bez_provjere_se_ne_koriste(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c, snimke=False)   # hourly candles that nothing can be checked against
        sak.do(PRVI)
        self._prolaz(PRVI)
        self.assertEqual(self._stanje(mint)["status"], "ceka")
        kasnije = PRVI + int(float(P["cekaj_c1h_h"]) * 3600) + H
        sak.do(kasnije)
        s = self._prolaz(kasnije)
        red = self._stanje(mint)
        self.assertEqual((s["novih"], red["status"], red["svijeca_n"], red["strana"]), (0, "malo", 0, None))
        sak.con.close()

    def test_token_izvan_pracenja_ostaje_zapisan_i_nastavlja(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c)
        k1 = KRAJ - 3 * D
        sak.do(k1)
        self._prolaz(k1)
        self.assertEqual(self._stanje(mint)["status"], "raspon")
        prije = sve_tablice(self.rpath)
        sak.clan(mint, False)
        s = self._prolaz(k1 + H)
        red = self._stanje(mint)
        self.assertEqual((s["izvan"], red["status"], red["u_rasponu"], red["clan"]), (1, "izvan", 0, 0))
        poslije = sve_tablice(self.rpath)
        for t in ("tokeni", "svijece", "epizode"):
            self.assertEqual(prije[t], poslije[t], t)   # leaving is a status: nothing is deleted
        r = citaj.za_token(mint, now=k1 + H, path=self.rpath)
        self.assertEqual((r["status"], r["u_rasponu"]), ("izvan", False))
        self.assertEqual(citaj.u_rasponu_sada(now=k1 + H, path=self.rpath), [])
        sak.clan(mint, True)
        sak.do(KRAJ)
        self._prolaz(KRAJ)
        con = store.ro(self.rpath)
        try:
            red = store.epizode(con, 1)
        finally:
            con.close()
        od_b = (k1 - int(P["povijest_dana"]) * D) // H * H
        g, ep = jezgra.epizode([r for r in c if r[0] >= od_b], P)
        self.assertEqual([kljuc(e) for e in red], [kljuc(e) for e in g] + [kljuc(ep)])
        self.assertEqual(self._stanje(mint)["status"], "raspon")
        sak.con.close()

    def test_bez_svjeze_cijene_nije_u_rasponu_sada(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c)
        sak.do(KRAJ)
        self._prolaz(KRAJ)
        self.assertEqual(self._stanje(mint)["status"], "raspon")
        kasnije = KRAJ + int(float(P["svjeze_h"]) * 3600) + H   # the collector stopped: no newer price, no candle
        self._prolaz(kasnije)
        red = self._stanje(mint)
        self.assertEqual((red["status"], red["u_rasponu"], red["polozaj"]), ("zastarjelo", 0, None))
        self.assertIsNotNone(red["od_ts"], "raspon nije izgubljen, samo se ne prikazuje kao sadašnji")
        self.assertEqual(citaj.u_rasponu_sada(now=kasnije, path=self.rpath), [])
        sak.con.close()

    def test_greska_jednog_tokena_ne_rusi_prolaz(self):
        sak = Sakupljac(self.mpath)
        for k, sim in enumerate(("TROLL", "VINE")):
            sak.token(fx()[sim][0], sim, fx()[sim][1], vol24=1e6 - k)
        sak.do(PRVI)
        pravi = posao.jedan

        def jedan(con, mcon, tok, red, now, p):
            if tok[2] == "TROLL":
                con.execute("INSERT INTO tokeni (mint, simbol, prvi_ts) VALUES ('napola', 'X', 0)")
                raise RuntimeError("pokvaren red")
            return pravi(con, mcon, tok, red, now, p)
        with mock.patch.object(posao, "jedan", jedan):
            s = self._prolaz(PRVI)
        self.assertEqual((s["ok"], s["tokena"], s["greske"]), (True, 1, 1))
        self.assertIn("RuntimeError", self.linije[0])
        self.assertNotIn("pokvaren red", "".join(self.linije))
        t = sve_tablice(self.rpath)
        self.assertEqual([r[1] for r in t["tokeni"]], [fx()["VINE"][0]], "poluzapis pokvarenog tokena je vraćen")
        s = self._prolaz(PRVI + 60)
        self.assertEqual((s["tokena"], s["greske"]), (2, 0))
        sak.con.close()

    def test_prolaz_koji_ne_stigne_ostavlja_ostatak(self):
        sak = Sakupljac(self.mpath)
        for k, sim in enumerate(("TROLL", "VINE")):
            sak.token(fx()[sim][0], sim, fx()[sim][1], vol24=1e6 - k)
        sak.do(PRVI)
        s = self._prolaz(PRVI, p={**P, "prolaz_max_s": -1})
        self.assertEqual((s["tokena"], s["preskoceno"]), (0, 2))
        s = self._prolaz(PRVI + 60)
        self.assertEqual((s["tokena"], s["preskoceno"]), (2, 0))
        sak.con.close()

    def test_korak_koji_jos_traje_se_ne_cita(self):
        mint, c = fx()["TROLL"]
        sak = Sakupljac(self.mpath)
        sak.token(mint, "TROLL", c)
        now = PRVI // H * H + 2 * 3600        # two hours into a 4-hour step
        sak.do(now)
        self._prolaz(now)
        red = self._stanje(mint)
        self.assertEqual(red["obradeno_ts"], now // H * H - H)
        self._prolaz(now + 3600)              # the same step is still running: nothing new is read
        self.assertEqual(self._stanje(mint)["svijeca_n"], red["svijeca_n"])
        sak.con.close()


class Recenice(unittest.TestCase):
    SVI = {"zavrseno": 313, "dolje": 218, "gore": 94, "izblijedio": 1}

    def _red(self, **kw):
        r = {"status": "raspon", "dno": 0.0169123, "vrh": 0.0257654, "traje_s": 16 * D, "polozaj": 0.296,
             "povijest": {"zavrseno": 8, "dolje": 5, "gore": 3, "izblijedio": 0, "med_zivot_s": 10 * D},
             "zadnji": {"dno": 0.0259, "vrh": 0.0319, "do_ts": 1794000000, "kako": "dolje"}}
        r.update(kw)
        return r

    def test_dvije_recenice_hr_i_en(self):
        s = recenice.recenice(self._red(), self.SVI)
        self.assertEqual(s["hr"], [
            "Raspon od $0,01691 do $0,02577 traje 16 dana; cijena je sada pri dnu, na 30 % visine raspona.",
            "Ovaj token je prije imao 8 raspona: 5 je završilo padom ispod dna, 3 probojem iznad vrha; obično su "
            "trajali oko 10 dana."])
        self.assertEqual(s["en"], [
            "The range from $0.01691 to $0.02577 has lasted 16 days; the price is now near the low, 30% of the way "
            "from the low to the high.",
            "This token has had 8 earlier ranges: 5 ended with a drop below the low, 3 with a break above the high; "
            "they usually lasted about 10 days."])

    def test_kratka_povijest_dobiva_ucinak_svih(self):
        r = self._red(povijest={"zavrseno": 2, "dolje": 2, "gore": 0, "izblijedio": 0, "med_zivot_s": 6 * D})
        s = recenice.recenice(r, self.SVI)
        self.assertEqual(s["hr"][1], "Ovaj token je prije imao 2 raspona: 2 su završila padom ispod dna, nijedan "
                                     "probojem iznad vrha; kod svih praćenih tokena padom ispod dna završilo je "
                                     "70 % raspona (218 od 313).")
        self.assertEqual(s["en"][1], "This token has had 2 earlier ranges: 2 ended with a drop below the low, none "
                                     "with a break above the high; across all tracked tokens 70% of ranges ended "
                                     "with a drop below the low (218 of 313).")
        self.assertEqual(recenice.recenice(r, None)["hr"][1],
                         "Ovaj token je prije imao 2 raspona: 2 su završila padom ispod dna, nijedan probojem iznad "
                         "vrha; obično su trajali oko 6 dana.")
        r = self._red(povijest={"zavrseno": 0, "dolje": 0, "gore": 0, "izblijedio": 0, "med_zivot_s": None})
        s = recenice.recenice(r, self.SVI)
        self.assertEqual(s["hr"][1], "Ovom tokenu još nismo vidjeli kraj nijednog raspona; kod svih praćenih tokena "
                                     "padom ispod dna završilo je 70 % raspona (218 od 313).")
        self.assertIn("ne znamo kako obično završavaju", recenice.recenice(r, None)["hr"][1])
        r = self._red(povijest={"zavrseno": 1, "dolje": 1, "gore": 0, "izblijedio": 0, "med_zivot_s": 3 * D})
        self.assertTrue(recenice.recenice(r, self.SVI)["hr"][1].startswith(
            "Ovaj token je prije imao 1 raspon i on je završio padom ispod dna; kod svih"))
        self.assertEqual(recenice.recenice(r, None)["en"][1],
                         "This token has had 1 earlier range and it ended with a drop below its low.")
        r = self._red(povijest={"zavrseno": 7, "dolje": 0, "gore": 6, "izblijedio": 1, "med_zivot_s": 4 * D})
        s = recenice.recenice(r, self.SVI)
        self.assertEqual(s["hr"][1], "Ovaj token je prije imao 7 raspona: nijedan nije završio padom ispod dna, 6 "
                                     "probojem iznad vrha, 1 bez proboja; obično su trajali oko 4 dana.")
        self.assertEqual(s["en"][1], "This token has had 7 earlier ranges: none ended with a drop below the low, 6 "
                                     "with a break above the high, 1 without a break; they usually lasted about 4 "
                                     "days.")

    def test_svaki_status_ima_recenicu_bez_pragova(self):
        redovi = [self._red(), self._red(polozaj=-0.2), self._red(polozaj=1.4), self._red(polozaj=0.5),
                  self._red(polozaj=0.9), self._red(status="nema"), self._red(status="nema", zadnji=None),
                  self._red(status="malo"), self._red(status="ceka"), self._red(status="zastarjelo"),
                  self._red(status="izvan"),
                  self._red(status="nema", zadnji={"dno": 1.5, "vrh": 2400.5, "do_ts": 1794000000, "kako": "rupa"}),
                  self._red(povijest={"zavrseno": 6, "dolje": 0, "gore": 5, "izblijedio": 1, "med_zivot_s": D // 3})]
        zabranjeno = re.compile(r"prag|threshold|formul|svijeć|candle|prozor|window|trećin|third|zatvaranj|"
                                r"7 ?%|\bclose\b|—", re.I)
        for r in redovi:
            for svi in (self.SVI, None):
                s = recenice.recenice(r, svi)
                for jezik in ("hr", "en"):
                    self.assertEqual(len(s[jezik]), 2)
                    for x in s[jezik]:
                        self.assertTrue(x and x[0].isupper() and x.endswith("."), x)
                        self.assertIsNone(re.search(r"[.!?] +[A-ZČĆŠŽĐ]", x), "jedna rečenica: " + x)
                        self.assertIsNone(zabranjeno.search(x), x)
                        self.assertNotIn("None", x)
                for x in s["hr"]:   # Croatian: decimal comma, a space before the percent sign
                    for iznos in re.findall(r"\$[\d.,]*\d", x):
                        self.assertRegex(iznos, r"^\$(\d{1,3}(\.\d{3})*,\d{2}|0,\d+)$", x)
                    self.assertIsNone(re.search(r"\d%", x), x)
                for x in s["en"]:
                    for iznos in re.findall(r"\$[\d.,]*\d", x):
                        self.assertRegex(iznos, r"^\$(\d{1,3}(,\d{3})*\.\d{2}|0\.\d+)$", x)
        self.assertEqual(recenice.cijena(2400.5, "hr"), "$2.400,50")
        self.assertEqual(recenice.cijena(2400.5, "en"), "$2,400.50")
        self.assertEqual(recenice.cijena(0.00001234, "hr"), "$0,00001234")
        self.assertIn("ispod njegova dna", recenice.recenice(redovi[1])["hr"][0])
        self.assertEqual(recenice.recenice(self._red(status="izvan"))["hr"][0],
                         "Ovaj token trenutačno ne pratimo, pa ne možemo reći je li sada u rasponu.")
        self.assertIn("above its high", recenice.recenice(redovi[2])["en"][0])

    def test_odgovor_api_ja_ne_nosi_parametre(self):
        with tempfile.TemporaryDirectory() as d:
            rpath = odvrti(d, ("TROLL",), PRVI + 2 * D)[0]
            r = citaj.za_token(fx()["TROLL"][0], now=PRVI + 2 * D, path=rpath)

        def kljucevi(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield k
                    yield from kljucevi(v)
        self.assertFalse(set(kljucevi(r)) & set(P), "parametri izračuna nisu dio odgovora")
        self.assertEqual(set(r["recenice"]), {"hr", "en"})


class Granice(unittest.TestCase):
    """What this package must not do."""

    def _izvor(self, mapa):
        for ime in sorted(os.listdir(os.path.join(ROOT, mapa))):
            if ime.endswith(".py"):
                with open(os.path.join(ROOT, mapa, ime), encoding="utf-8") as f:
                    yield f"{mapa}/{ime}", f.read()

    def test_bez_mreze_brisanja_i_kljuceva(self):
        for ime, kod in self._izvor("raspon"):
            self.assertIsNone(re.search(r"\b(urllib|requests|http\.client|socket|get_json)\b", kod), ime)
            self.assertIsNone(re.search(r"\b(DROP|DELETE|TRUNCATE)\b", kod), ime)
            self.assertIsNone(re.search(r"API_KEY|PRIVATE_KEY|TOKEN=", kod), ime)

    def test_baza_sakupljaca_se_samo_cita(self):
        with tempfile.TemporaryDirectory() as d:
            _rpath, mpath, _l, _b = odvrti(d, ("TROLL",), PRVI, zaboravlja=False)
            prije = os.path.getmtime(mpath), os.path.getsize(mpath)
            posao.prolaz(now=PRVI + D, log=lambda s: None, mid_path=mpath, path=os.path.join(d, "raspon.db"))
            self.assertEqual((os.path.getmtime(mpath), os.path.getsize(mpath)), prije)

    def test_nista_sto_trguje_ne_cita_novi_izracun(self):
        """The older range calculations (rangedca, veliki/rule, veliki/intra, oscilator) and everything that enters
        trades with them stay as they were: rerouting any of them to this package is the owner's later decision."""
        for mapa in ("veliki", "rangedca", "oscilator", "trade", "zonewatch"):
            for ime, kod in self._izvor(mapa):
                self.assertIsNone(re.search(r"^\s*(from|import)\s+raspon\b", kod, re.M), ime)

    def test_shema_je_samo_dodavanje(self):
        naredbe = [n.strip() for n in store.SCHEMA.split(";") if n.strip()]
        self.assertTrue(naredbe)
        for n in naredbe:
            self.assertRegex(n, r"^CREATE (TABLE|INDEX) IF NOT EXISTS ")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "raspon.db")
            store.connect(p).close()
            store.connect(p).close()   # safe to run at every start


if __name__ == "__main__":
    unittest.main()
