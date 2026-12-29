"""28.12.2026.: the signs on the chart and the volume by price on Hyperliquid's candles (makrosit/hlsignali.py), next to the old ones. No network."""
import io
import json
import math
import os
import re
import sys
import unittest
import urllib.error
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import collect as C, hlsignali as HL, signali as S, tumac as T, znacajke as Z  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402
from ui import makro_signali as U  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400


def cijena(coin, t):
    """A wave long enough for a cross of the averages in every frame, other for each coin."""
    return (2 + sum(map(ord, coin)) % 5) * (1 + .2 * math.sin(t / (90 * D)) + .06 * math.sin(t / (9 * D)) + .02 * math.sin(t / (11 * H)))


class Burza:
    def __init__(self, pad=None, od=0):
        self.pitanja, self.pad, self.od = [], pad, od

    def __call__(self, b):
        self.pitanja.append(b)
        if b["type"] == "meta":
            return {"universe": [{"name": x} for x in ("BTC", "SOL", "WIF", "kBONK", "PENGU", "TRUMP")]}
        if self.pad:
            raise self.pad
        r = b["req"]
        step = S.FRAMES[r["interval"]]
        t, out = -(-r["startTime"] // 1000 // step) * step, []
        while t * 1000 <= r["endTime"]:
            o, c = cijena(r["coin"], t), cijena(r["coin"], t + step)
            svoj = t >= self.od
            out.append({"t": t * 1000, "T": (t + step) * 1000 - 1, "s": r["coin"], "i": r["interval"], "o": str(o), "c": str(c), "h": str(max(o, c) * 1.004), "l": str(min(o, c) * .996),
                        "v": "1000" if svoj else "0", "n": 7 if svoj else 0})
            t += step
        return out


def novih(a, b):
    """In how many frames a candle closed between the two moments."""
    return sum(b // x > a // x for x in S.FRAMES.values())


class Osnova(TM.Base):
    def prolaz(self, con, burza, now=NOW, puta=1):
        for _ in range(puta):
            r = HL.src_signali_hl(now, con, burza)
        C._store(con, "signali_hl", now, r)
        return r

    @staticmethod
    def tekst(html):
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\1>", " ", html)))).replace("\u00a0", " ")


class Skupljanje(Osnova):
    def test_prva_dva_prolaza_pa_sest_na_sat(self):
        con, b = C.connect(self.db), Burza()
        self.addCleanup(con.close)
        self.assertEqual(self.prolaz(con, b)["req"], HL.FIRST_MAX)
        self.assertEqual(self.prolaz(con, b)["req"], 6)
        self.assertEqual(sum(x["type"] == "meta" for x in b.pitanja), 1)
        self.assertEqual(self.prolaz(con, b, NOW + H)["req"], 6 * novih(NOW, NOW + H))         # a new candle of one hour for each of the six (and of four, at its time)
        self.assertEqual(self.prolaz(con, b, NOW + H)["req"], 0)
        self.assertEqual({x["req"]["coin"] for x in b.pitanja if x["type"] != "meta"}, {"BTC", "SOL", "WIF", "kBONK", "PENGU", "TRUMP"})
        self.assertEqual({r[0] for r in con.execute("SELECT DISTINCT sym FROM hl_k")}, {"BTC", "SOL", "WIF", "BONK", "PENGU", "TRUMP"})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM si_k").fetchone()[0] if con.execute("SELECT 1 FROM sqlite_master WHERE name='si_k'").fetchone() else 0, 0)

    def test_znakovi_su_isti_kod_na_drugim_svijecama(self):
        con, b = C.connect(self.db), Burza()
        self.addCleanup(con.close)
        self.prolaz(con, b, puta=2)
        rows = S._candles(con, "BTC", "4h", t=S.HL)
        self.assertEqual(len(rows), 999)
        self.assertAlmostEqual(con.execute("SELECT c FROM hl_k WHERE sym='BONK' AND tf='1h' ORDER BY ts DESC").fetchone()[0], cijena("kBONK", NOW // H * H) / 1000)
        zeli = {(k, t) for k, t, _p in Z.signals(rows, 4 * H)}
        self.assertTrue(zeli)
        self.assertEqual({(k, t) for k, t in con.execute("SELECT kind, ts FROM hl_s WHERE sym='BTC' AND tf='4h'")}, zeli)

    def test_svijece_prije_prve_vlastite_trgovine_ne_ulaze(self):
        con, b = C.connect(self.db), Burza(od=NOW - 100 * D)
        self.addCleanup(con.close)
        self.prolaz(con, b, puta=2)
        self.assertGreaterEqual(con.execute("SELECT MIN(ts) FROM hl_k").fetchone()[0], NOW - 101 * D)

    def test_429_ne_navaljuje(self):
        con = C.connect(self.db)
        self.addCleanup(con.close)
        b = Burza()
        self.prolaz(con, b, puta=2)
        zauzeta = Burza(pad=urllib.error.HTTPError("x", 429, "Too Many Requests", {}, io.BytesIO()))
        self.assertRaises(ValueError, HL.src_signali_hl, NOW + H, con, zauzeta)
        self.assertEqual(len(zauzeta.pitanja), 1)
        self.assertEqual(self.prolaz(con, Burza(), NOW + 3 * H)["req"], 6 * novih(NOW, NOW + 3 * H))      # the hole is filled from the last stored candle
        n = [r[0] for r in con.execute("SELECT ts FROM hl_k WHERE sym='BTC' AND tf='1h' ORDER BY ts DESC LIMIT 5")]
        self.assertEqual([a - b for a, b in zip(n, n[1:])], [H] * 4)


class Stranica(Osnova):
    def M(self, now=NOW, **kw):
        with prekidaci.samo(novo=("signali",), **kw):
            return T.snapshot(now, self.db, self.mdb, "app")

    def test_promet_po_cijeni_bez_kupaca(self):
        con = C.connect(self.db)
        self.prolaz(con, Burza(), puta=2)
        con.close()
        m = self.M()
        self.assertEqual(set(m["signali"]["prof"]), {"SOL", "WIF", "BONK", "PENGU", "TRUMP"})
        for lang, ima, nema in (("hr", "na jednoj velikoj burzi u zadnjih 7 dana", ("Kupci su pokrenuli", "kupci pokrenuli", "više kupnje", "Binance", "Tko pokreće")),
                                ("en", "on one large exchange in the last 7 days", ("Buyers started", "buyers started", "more buying", "Binance", "Who started"))):
            h = U.flow_html(lang, m, {"flow": {"x": {"v": "no"}}})
            self.assertIn(ima, self.tekst(h))
            self.assertIn("nije pouzdano najavila" if lang == "hr" else "did not reliably come before", self.tekst(h))
            for x in nema:
                self.assertNotIn(x, h.replace("Izvor: javni podaci s Binancea", "").replace("Source: public data of Binance", ""))

    def test_proslost_samo_s_istih_svijeca(self):
        """A sign found on one exchange is never explained by a past measured on another."""
        from unittest import mock
        stara, nova = {"cells": {"BTC|1h|up": {"n": 1}}}, {"cells": {"BTC|1h|up": {"n": 2}}, "_iz": ["hyperliquid"]}
        for novo, datoteka, ima in (((), stara, True), ((), nova, False), (("signali",), stara, False), (("signali",), nova, True)):
            with prekidaci.samo(novo=novo), mock.patch.dict(S._HIST, {"v": datoteka}):
                self.assertEqual(bool(S.history("app")), ima, (novo, datoteka))
                self.assertEqual(bool(S.history("app").get("cells")), ima)

    def test_stari_ostaju_dok_se_ne_prebaci(self):
        con = C.connect(self.db)
        self.prolaz(con, Burza(), puta=2)
        con.close()
        with prekidaci.sve():
            self.assertNotIn("signali", T.snapshot(NOW, self.db, self.mdb, "app"))            # nothing of the old source here, so nothing: never the other one quietly
        self.assertNotIn("signali", self.M(hyperliquid={"app": 0}))
        self.assertNotIn("signali", self.M(NOW + 5 * H))


if __name__ == "__main__":
    unittest.main()
