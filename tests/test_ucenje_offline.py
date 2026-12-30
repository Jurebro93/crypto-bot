"""The tool that learns what moves the market (28.12., ucenje/): it collects without inventing, shares a day out without looking ahead, gives back a split it was not told, finds nothing where
there is nothing, writes every claim down before its outcome, and nothing that trades reads it. Offline: a made-up exchange, the clock is passed in."""
import contextlib
import datetime as dt
import hashlib
import json
import math
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
from makrosit import hlsvijece as S  # noqa: E402
from ucenje import burza as B, dnevnik as N, pitanja as Q, podaci as P, posao as J, smjer as M, uzrok as U  # noqa: E402
from ui import zakljucci as Z  # noqa: E402
from zapisnik import podaci as L, posao as LJ  # noqa: E402

H, D = 3600, 86400
PON = 1798416000                       # Monday, 28 December 2026, 00:00 UTC
NOW = PON + 1200
DAN = PON // D - 1                     # Sunday, the last finished day
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None


# ---------- a made-up market ------------------------------------------------------------------------------------------------

def put(promjene, od, prije=100.0):
    """{hour: closing price} of hourly log changes, with the price before the first of them."""
    out, x = {od - H: prije}, math.log(prije)
    for i, v in enumerate(promjene):
        x += v
        out[od + i * H] = math.exp(x)
    return out


def trziste(dana, sjeme, svijet=(.8, .3), posudeno=.05, objava=6, od=20500 * D):
    """Hours of one coin whose split is known: (its prices, {"tehno", "zlato": prices}, [(hour, premium)], hours of releases, {day: the true split})."""
    rnd, n, objave = random.Random(sjeme), dana * 24, set()
    T = [od + i * H for i in range(n)]
    x = {"tehno": [rnd.gauss(0, .003) for _ in T], "zlato": [rnd.gauss(0, .002) for _ in T]}
    for _ in range(objava):
        t = rnd.choice(T[24 * 35:]) // D * D + 13 * H
        objave |= {t, t + H}
    premije, y, pravo = [(od - (130 * 24 - i) * H, rnd.gauss(0, 1e-4)) for i in range(130 * 24)], [], {}
    for i, t in enumerate(T):
        w, e, p, dio = svijet[0] * x["tehno"][i] + svijet[1] * x["zlato"][i], rnd.gauss(0, .003), rnd.gauss(0, 1e-4), "neobjasnjeno"
        if t in objave:
            e, dio = e + rnd.gauss(0, .015), "objava"
        elif rnd.random() < posudeno:                        # bets pull: the premium jumps the way the price goes
            s = rnd.choice((-1, 1))
            e, p, dio = s * abs(rnd.gauss(0, .009)), s * 1e-3 * (1 + rnd.random()), "posudeno"
        z = pravo.setdefault(t // D, {**dict.fromkeys(U.DIJELOVI, 0.0), "pomak": 0.0})
        z["svijet"] += w
        z[dio] += e
        z["pomak"] += w + e
        y.append(w + e)
        premije.append((t, p))
    return put(y, od), {k: put(v, od) for k, v in x.items()}, premije, objave, pravo


def podijeli(px, uz, premije, objave):
    R, V = U.racun(px, [("svijet", [uz["tehno"], uz["zlato"]])]), U.visine(premije)
    return R, V, U.podijeli(R, V, objave)


def udjeli(dani):
    """{part: its share of all movement} of rows by day."""
    s = sum(x["pomak"] ** 2 for x in dani)
    return {k: 100 * sum(x[k] * x["pomak"] for x in dani) / s for k in U.DIJELOVI}


# ---------- why did it move ----------------------------------------------------------------------------------------------------

class Stroj(unittest.TestCase):
    def test_a_known_split_comes_back(self):
        for sjeme, ulaz in ((1, {}), (2, {}), (3, {"svijet": (0, 0)}), (4, {"posudeno": .08})):          # the machine calls at most 5 of 100 hours a way extreme
            px, uz, premije, objave, pravo = trziste(208, sjeme, **ulaz)
            _R, _V, dani = podijeli(px, uz, premije, objave)
            self.assertEqual(len(dani), 208 - 30)                                 # thirty days are learned from before the first one is shared out
            trebalo, dobio = udjeli([pravo[d] for d in dani]), udjeli(list(dani.values()))
            for k in U.DIJELOVI:
                self.assertAlmostEqual(dobio[k], trebalo[k], delta=4, msg=f"{sjeme} {k}: {dobio} {trebalo}")

    def test_the_parts_add_up_and_a_part_may_pull_the_other_way(self):
        px, uz, premije, objave, _pravo = trziste(120, 5)
        _R, _V, dani = podijeli(px, uz, premije, objave)
        suprotno = 0
        for d, x in dani.items():
            self.assertAlmostEqual(sum(x[k] for k in U.DIJELOVI), x["pomak"], 12)
            self.assertAlmostEqual(x["pomak"], math.log(px[(d + 1) * D - H] / px[d * D - H]), 9)      # the close of the day against the close before it
            suprotno += x["svijet"] * x["pomak"] < 0
        self.assertGreater(suprotno, 5)
        self.assertEqual({x["bitcoin"] for x in dani.values()}, {0.0})

    def test_nothing_after_a_day_changes_it(self):
        """The future is torn up: other prices, other premiums, in another order. What was written stays."""
        px, uz, premije, objave, _pravo = trziste(120, 6)
        R, V, dani = podijeli(px, uz, premije, objave)
        rnd = random.Random(1)
        for d in rnd.sample(sorted(dani), 4):
            kraj = (d + 1) * D

            def potrgaj(x):
                poslije = [v for t, v in x.items() if t >= kraj]
                rnd.shuffle(poslije)
                it = iter(poslije)
                return {t: v if t < kraj else 3 * next(it) for t, v in x.items()}
            _R, _V, novo = podijeli(potrgaj(px), {k: potrgaj(v) for k, v in uz.items()}, list(potrgaj(dict(premije)).items()), {t for t in objave if t < kraj} | {kraj + 5 * H})
            self.assertEqual({k: v for k, v in novo.items() if k <= d}, {k: v for k, v in dani.items() if k <= d})
            self.assertNotEqual(novo[d + 1], dani[d + 1])
        # and the day itself does not teach how strongly the coin follows: its own hours, five times as large, give five times its parts
        d = sorted(dani)[40]
        r = {t: math.log(px[t] / px[t - H]) * (5 if t // D == d else 1) for t in sorted(px) if t - H in px}
        x = podijeli(put(r.values(), min(r)), uz, premije, objave)[2][d]
        self.assertAlmostEqual(x["svijet"], dani[d]["svijet"], 12)
        self.assertAlmostEqual(x["pomak"], 5 * dani[d]["pomak"], 9)

    def test_a_day_with_a_hole_is_not_shared_out(self):
        px, uz, premije, objave, _pravo = trziste(100, 7)
        dani = podijeli(px, uz, premije, objave)[2]
        d = sorted(dani)[20]
        for sto in ("cijena", "dionice", "premija"):
            a, b, c = dict(px), {k: dict(v) for k, v in uz.items()}, dict(premije)
            {"cijena": a, "dionice": b["tehno"], "premija": c}[sto].pop(d * D + 9 * H)
            novo = podijeli(a, b, list(c.items()), objave)[2]
            self.assertEqual(set(dani) - set(novo), {d}, sto)                    # that day and no other
        self.assertEqual(podijeli(px, uz, premije[24 * 80:], objave)[2].keys(), {k for k in dani if k >= 20500 + 40})      # and not before 90 days of premiums

    def test_a_market_that_goes_its_own_way(self):
        """Twenty coins that have nothing to do with shares, gold, releases or bets: a part counts about as often as one in twenty."""
        broji = {k: 0 for k in ("svijet", "objava", "posudeno")}
        for sjeme in range(20):
            px, uz, premije, objave, _pravo = trziste(150, 100 + sjeme, svijet=(0, 0), posudeno=0, objava=0)
            objave = {(20500 + 40 + i * 17) * D + h * H for i in range(6) for h in (13, 14)}
            R, V, dani = podijeli(px, uz, premije, objave)
            for k, (x, krivo) in U.kontrole(R, V, objave, set(dani)).items():
                broji[k] += U.stvaran(x, krivo)
        for k, n in broji.items():
            self.assertLessEqual(n, 4, broji)                                     # more than 4 of 20 would come once in 40 tries

    def test_the_controls_see_a_real_part(self):
        px, uz, premije, objave, _pravo = trziste(208, 8)
        R, V, dani = podijeli(px, uz, premije, objave)
        svi = U.kontrole(R, V, objave, set(dani))
        u = U.udjeli([dani[d] for d in sorted(dani)], 14)
        for k, (x, krivo) in svi.items():
            self.assertAlmostEqual(x, u[k][0], 6)                                 # one share, whoever counts it
            self.assertLess(u[k][1], u[k][0])
            self.assertGreater(u[k][2], u[k][0])
        self.assertEqual({k: len(v[1]) for k, v in svi.items()}, {"svijet": 20, "objava": 20, "posudeno": 61})
        self.assertTrue(U.stvaran(*svi["svijet"]) and U.stvaran(*svi["posudeno"]))

    def test_a_wrong_day_that_is_not_known_is_no_control(self):
        """With 100 days of premium before the first day only some of the earlier days can be tried; the others would find nothing and make the real one look strong."""
        px, uz, premije, objave, _pravo = trziste(120, 8)
        R, V, dani = podijeli(px, uz, premije[24 * 40:], objave)
        izbor = {d for d in dani if d >= 20500 + 50}                              # premiums are ranked from day 20500 on
        self.assertEqual(len(U.kontrole(R, V, objave, izbor)["posudeno"][1]), 50 - 3 + 1)
        self.assertEqual(len(U.kontrole(R, V, objave, set(dani))["posudeno"][1]), 30 - 3 + 1)

    def test_when_a_part_counts(self):
        self.assertEqual([U.stvaran(5, [9] * k + [0] * (61 - k)) for k in (0, 2, 3)], [True, True, False])       # at most one in twenty of the wrong versions gives as much
        self.assertEqual([U.stvaran(5, [9] * k + [0] * (20 - k)) for k in (0, 1)], [True, False])
        self.assertFalse(U.stvaran(5, [0] * 18))                                  # too few wrong versions prove nothing
        self.assertFalse(U.stvaran(0, [-1] * 100))

    def test_another_coin_goes_first_with_bitcoin(self):
        btc, uz, premije, objave, _pravo = trziste(208, 9)
        rnd = random.Random(2)
        r = {t: 1.4 * math.log(btc[t] / btc[t - H]) + rnd.gauss(0, .002) for t in sorted(btc) if t - H in btc}
        px = put(r.values(), min(r))
        R = U.racun(px, [("bitcoin", [btc]), ("svijet", [uz["tehno"], uz["zlato"]])])
        dani = U.podijeli(R, U.visine(premije), objave)
        self.assertEqual(len(dani), 208 - 60)
        u = udjeli(list(dani.values()))
        self.assertGreater(u["bitcoin"], 85)
        self.assertLess(abs(u["svijet"]), 3)                                      # what Bitcoin took with it is not counted twice
        self.assertAlmostEqual(sum(u.values()), 100, 9)

    def test_the_hours_with_an_unusual_gap_are_counted_to_both_sides(self):
        """An hour goes to the bets only when the gap was unusual the way the price went; in how many hours it was unusual is counted whichever way."""
        px, uz, _premije, _objave, _pravo = trziste(100, 11, posudeno=0, objava=0)
        d = 20500 + 60
        rnd = random.Random(1)
        premije = {20500 * D - (130 * 24 - i) * H: rnd.gauss(0, 1e-4) for i in range((130 + 100) * 24)}
        premije.update({t: 0.0 for t in premije if t // D == d})                                        # a day with nothing unusual, but for three hours
        R = U.racun(px, [("svijet", [uz["tehno"], uz["zlato"]])])
        sati = [t for t in range(d * D, (d + 1) * D, H)]
        e = {t: R["ostatak"][R["T"].index(t)] for t in sati}
        gore, dolje = max(sati, key=e.get), min(sati, key=e.get)                                        # the largest rise and the largest fall of what is left
        krivo = min((t for t in sati if e[t] < 0 and t != dolje), key=lambda t: t)
        premije.update({gore: 1e-2, dolje: -1e-2, krivo: 1e-2})                                         # with the rise a high gap, with the fall a low one, and a high one in an hour that fell
        x = U.podijeli(R, U.visine(sorted(premije.items())), set())[d]
        self.assertEqual(x["razmak_h"], 3)
        self.assertAlmostEqual(x["posudeno"], e[gore] + e[dolje], 12)

    def test_a_range_is_given_only_where_there_is_something_to_draw_from(self):
        """Blocks of five days out of five leave one draw: seen in the first days of a month, a share of 460 with a range from 460 to 460."""
        px, uz, premije, objave, _pravo = trziste(120, 12)
        dani = list(podijeli(px, uz, premije, objave)[2].values())
        for n in (1, 5, 8, 14):
            x = U.udjeli(dani[:n], 5)
            self.assertEqual({v[1:] for v in x.values()}, {(None, None)}, n)
            self.assertAlmostEqual(sum(v[0] for v in x.values()), 100, 9)
        for n in (15, 31):
            for k, (udio, lo, hi) in U.udjeli(dani[:n], 5).items():
                self.assertTrue(lo <= udio <= hi and (lo < hi or k == "bitcoin"), (n, k, lo, udio, hi))

    def test_how_much_is_left_is_no_share(self):
        """Two days on which what is left pulls first one way and then the other: its share is nothing, though it is twice as large as the movement."""
        dan = lambda bitcoin, ostalo, posudeno=0.0: {**dict.fromkeys(U.DIJELOVI, 0.0), "bitcoin": bitcoin, "neobjasnjeno": ostalo, "posudeno": posudeno, "pomak": bitcoin + ostalo + posudeno}  # noqa: E731
        dani = [dan(-1.0, 2.0), dan(3.0, -2.0)]
        self.assertEqual((U.udjeli(dani, 1)["neobjasnjeno"][0], U.velicina(dani)), (0.0, 400.0))
        self.assertEqual(U.velicina([dan(1.0, -5.0, 5.0), dan(1.0, 0.0)]), 0.0)                          # the hours of the bets took the rises and left the falls: together nothing is left

    def test_equations(self):
        self.assertEqual([round(x, 9) for x in U.rijesi([[0, 2], [3, 1]], [4, 5])], [1, 2])
        self.assertEqual(U.rijesi([[0.0, 0.0], [0.0, 2.0]], [0.0, 4.0]), [0.0, 2.0])      # a market that never moves explains nothing
        self.assertEqual(U.udjeli([dict.fromkeys(("pomak", *U.DIJELOVI), 0.0)] * 3, 5), {})

    def test_the_height_of_a_premium(self):
        v = U.visine([(i * H, float(i % 10)) for i in range(U.PREMIJA + 2)])
        self.assertEqual(sorted(v), [U.PREMIJA * H, (U.PREMIJA + 1) * H])
        self.assertEqual(v[U.PREMIJA * H], (0.0, .9))                             # its own height among those before it: none lower, nine of ten higher
        self.assertAlmostEqual(v[(U.PREMIJA + 1) * H][0], .1, 2)


# ---------- the job, on a made-up exchange -------------------------------------------------------------------------------------------

class Burza:
    """Answers as the exchange does, from dictionaries. pitano: every request; kvar(body): an error to raise, another answer, or None; sporo: so many seconds pass until every answer (Sat);
    cijena: prices of this moment that are not 123.5."""
    sporo, cijena = 0, {}

    def __init__(self, dana=80, premija_dana=175, zatvaranja=500, sjeme=1):
        rnd, self.pitano, self.kvar, self.gate = random.Random(sjeme), [], lambda body: None, self
        self.sat, self.premija, self.dan, od = {}, {}, {}, PON + 3 * D - dana * D
        n = (dana + 5) * 24
        uz = {k: [rnd.gauss(0, s) for _ in range(n)] for k, s in (("tehno", .003), ("zlato", .002), ("dionice", .003), ("euro", .001), ("nafta", .004))}
        btc = [.8 * a + .3 * b + rnd.gauss(0, .004) for a, b in zip(uz["tehno"], uz["zlato"])]
        for c in J.SVA:
            r = uz.get(c) or (btc if c == "BTC" else [1.1 * x + rnd.gauss(0, .004) for x in btc])
            self.sat[B.NJIHOVO[c]] = px = put(r, od)
            d, x = {}, px.pop(od - H)
            for k in range(od // D - 1, od // D - 1 - zatvaranja, -1):
                d[k], x = x, x * math.exp(rnd.gauss(0, .025))
            self.dan[B.NJIHOVO[c]] = {**d, **{t // D: v for t, v in px.items() if t % D == D - H}}
            if c in B.COINI:
                self.premija[c] = {PON + 3 * D - premija_dana * D + i * H: (rnd.gauss(0, 1e-4), 1.25e-5) for i in range((premija_dana + 5) * 24)}
        self.pitanja, self.knjige, self.spot = {"outcomes": [], "questions": []}, {}, []

    def settle(self, w):
        pass

    def ask(self, body, w):
        self.pitano.append(body)
        Sat.sada += self.sporo
        x = self.kvar(body)
        if isinstance(x, Exception):
            raise x
        return getattr(self, body["type"])(body) if x is None else x

    def broj(self, vrsta):
        return sum(b["type"] == vrsta for b in self.pitano)

    def metaAndAssetCtxs(self, b):
        svi = [c for c in self.sat if c.startswith("xyz:") == ("dex" in b)] + ["NEŠTO"]
        return [{"universe": [{"name": c} for c in svi]}, [{"markPx": str(self.cijena.get(c, 123.5)), "premium": "0.0009", "funding": "0.0000125", "openInterest": "1000.5"} for c in svi]]

    def candleSnapshot(self, b):
        q = b["req"]
        od, do = q["startTime"] // 1000, q["endTime"] // 1000
        red = [(t, p) for t, p in self.sat[q["coin"]].items() if od <= t <= do] if q["interval"] == "1h" else [(d * D, p) for d, p in self.dan[q["coin"]].items() if od <= d * D <= do]
        return [{"t": t * 1000, **dict.fromkeys("ohlc", repr(p)), "v": "10", "n": 5} for t, p in sorted(red)][-S.BACK:]

    def fundingHistory(self, b):
        od, do = b["startTime"], b["endTime"]
        red = [(t, *x) for t, x in sorted(self.premija[b["coin"]].items()) if od <= (t + H) * 1000 + 7 <= do]
        return [{"coin": b["coin"], "time": (t + H) * 1000 + 7, "premium": f"{p:.10f}", "fundingRate": str(f)} for t, p, f in red[:500]]

    def outcomeMeta(self, _b):
        return self.pitanja

    def spotMetaAndAssetCtxs(self, _b):
        return [{}, self.spot]

    def l2Book(self, b):
        return {"levels": [[{"px": str(x), "sz": "1", "n": 1}] if x is not None else [] for x in self.knjige.get(b["coin"], (None, None))]}


class Sat:
    """The clock of the machine while a test needs to move it."""
    sada = 0.0


class Baza(unittest.TestCase):
    """An empty folder, no network."""

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.db, self.ldb = os.path.join(self.d, "ucenje.db"), os.path.join(self.d, "zapisnik.db")
        for p in (mock.patch.dict(os.environ, {"UCENJE_DB": self.db, "ZAPISNIK_DB": self.ldb, "SILOM_DB": os.path.join(self.d, "silom.db")}),
                  mock.patch("makrosit.collect._get", side_effect=OSError("network")), mock.patch.object(S, "_post", side_effect=AssertionError("network"))):
            p.start()
            self.addCleanup(p.stop)
        self.log = []

    def q(self, sql, *a, db=None):
        with contextlib.closing(sqlite3.connect(db or self.db)) as c, c:
            return c.execute(sql, a).fetchall()

    def prolaz(self, now=NOW, uredno=True, r=None):
        self.assertEqual(J.prolaz(now, r=r or self.r, log=self.log.append), uredno, self.log)

    def sve(self):
        """Everything that is stored, but not when a market was last asked."""
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE trziste SET pitano=0")
            return "\n".join(c.iterdump())


class Sati(Baza):
    """What is read in time, and what it becomes when the day is over."""

    def setUp(self):
        super().setUp()
        self.r = Burza(dana=5, premija_dana=5, zatvaranja=3)
        self.con = J.otvori()
        self.addCleanup(self.con.close)

    def red(self, sat, coin="BTC"):
        return self.con.execute("SELECT px, promet, premija, funding, oi, cijeli, natrag FROM sat WHERE sat=? AND coin=?", (sat, coin)).fetchone()

    def test_every_hour_one_row_a_market_from_two_requests(self):
        for minuta in (3, 33, 59):
            self.assertEqual(J.ocitaj(self.con, PON + minuta * 60, self.r), "")
        self.assertEqual(len(self.r.pitano), 2)
        self.assertEqual(self.con.execute("SELECT COUNT(*), COUNT(DISTINCT coin), MIN(sat), MAX(sat) FROM sat").fetchone(), (35, 35, PON, PON))
        self.assertEqual({c for c, in self.con.execute("SELECT coin FROM sat")}, {"BTC", *B.PROJEKTI_COINS, "tehno", "dionice", "zlato", "euro", "nafta"})
        self.assertEqual(self.red(PON), (123.5, None, .0009, .0000125, 1000.5, 0, 0))
        J.ocitaj(self.con, PON + H, self.r)
        self.assertEqual(len(self.r.pitano), 4)

    def test_every_reading_carries_its_own_second(self):
        """A look on a busy exchange takes minutes, and nobody can say later when the open bets were read. One that began before midnight and got its answer after it belongs to the new hour; the
        hour before stays a hole."""
        self.r.sporo = 70
        with mock.patch.object(J.time, "monotonic", lambda: Sat.sada):
            self.assertEqual(J.ocitaj(self.con, PON + 5 * H + 100, self.r), "")
            self.assertEqual(self.con.execute("SELECT DISTINCT coin IN ('tehno', 'zlato', 'dionice', 'euro', 'nafta'), sat, kad FROM sat ORDER BY 3").fetchall(),
                             [(0, PON + 5 * H, PON + 5 * H + 170), (1, PON + 5 * H, PON + 5 * H + 240)])
            J.ocitaj(self.con, PON + 7 * H - 100, self.r)
            self.assertEqual(self.con.execute("SELECT DISTINCT coin='BTC', sat, kad FROM sat WHERE sat>? AND coin IN ('BTC', 'zlato') ORDER BY 3", (PON + 5 * H,)).fetchall(),
                             [(1, PON + 6 * H, PON + 7 * H - 30), (0, PON + 7 * H, PON + 7 * H + 40)])
            self.r.pitano.clear()
            J.ocitaj(self.con, PON + 7 * H + 1800, self.r)
            self.assertEqual(self.r.pitano, [{"type": "metaAndAssetCtxs"}])                         # the markets of this hour are read already
        J.zatvori(self.con, PON + D + 180, self.r)
        self.assertEqual(self.con.execute("SELECT kad, oi, cijeli FROM sat WHERE coin='BTC' AND sat IN (?, ?) ORDER BY sat", (PON + 5 * H, PON + 8 * H)).fetchall(),
                         [(PON + 5 * H + 170, 1000.5, 3), (None, None, 3)])                         # the night's record of the hour leaves it, and an hour nobody read has none

    def test_every_step_of_a_look_has_its_own_time(self):
        """A look that begins two minutes before midnight and reaches the closing of the day four minutes after it closes the day that is over."""
        self.r.sporo = 90
        with mock.patch.object(J.time, "monotonic", lambda: Sat.sada):
            J.prolaz(PON + D - 120, r=self.r, log=self.log.append)
        self.assertEqual(self.con.execute("SELECT MAX(dan)-? FROM dan WHERE coin='BTC'", (DAN,)).fetchone(), (1,), self.log)

    def test_a_failed_or_half_answer_is_no_number(self):
        cijeli = self.r.metaAndAssetCtxs({})
        self.assertEqual(J.ocitaj(self.con, PON - H, self.r), "")
        self.con.execute("DELETE FROM sat")
        for odgovor in (urllib.error.HTTPError("https://x", 429, "", {}, None), OSError(), [cijeli[0], cijeli[1][:-1]], [{"universe": []}, []], [cijeli[0], [{}] * len(cijeli[1])],
                        [cijeli[0], [{**x, "markPx": "NaN"} for x in cijeli[1]]], {}, [[], []]):
            self.r.kvar = lambda b, o=odgovor: None if "dex" in b else o
            self.assertRegex(J.ocitaj(self.con, PON, self.r), "sat nije pročitan, coini: ")
            self.assertEqual({c for c, in self.con.execute("SELECT coin FROM sat")}, set(B.SVIJET), odgovor)        # the other answer was whole
        self.r.kvar = lambda b: None
        self.assertEqual(J.ocitaj(self.con, PON + 1800, self.r), "")                                # the next look of the same hour
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat").fetchone(), (35,))
        self.r.kvar = lambda b: OSError() if "dex" in b else None                                    # the other way round: the second try asks only for what is missing
        self.assertRegex(J.ocitaj(self.con, PON + H, self.r), "tržišta: OSError$")
        self.r.kvar = lambda b: None
        self.r.pitano.clear()
        J.ocitaj(self.con, PON + H + 1800, self.r)
        self.assertEqual((self.r.pitano, self.con.execute("SELECT COUNT(*) FROM sat").fetchone()), ([{"type": "metaAndAssetCtxs", "dex": "xyz"}], (70,)))

    def test_a_single_market_that_cannot_be_read_is_left_out(self):
        x = self.r.metaAndAssetCtxs({})
        i = [u["name"] for u in x[0]["universe"]].index("SOL")
        for polje, v in (("markPx", None), ("markPx", "0"), ("openInterest", "-1"), ("openInterest", None)):
            y = json.loads(json.dumps(x))
            y[1][i][polje] = v
            self.assertNotIn("SOL", B.ocitaj(mock.Mock(ask=lambda b, w, y=y: y)))
        y[0]["universe"][i] = {"name": "SOL", "isDelisted": True}
        self.assertEqual(len(B.ocitaj(mock.Mock(ask=lambda b, w: y))), 29)

    def test_the_day_is_closed_with_the_exchanges_own_record(self):
        sat = PON + 5 * H
        J.ocitaj(self.con, sat + 60, self.r)
        self.assertIn("sati zatvoreni, upita 65", J.zatvori(self.con, PON + D + 180, self.r))        # 35 markets, 30 premiums
        px, (premija, funding) = self.r.sat["BTC"][sat], self.r.premija["BTC"][sat]
        a = self.red(sat)
        self.assertAlmostEqual(a[0], px, 9)
        self.assertEqual(a[1], 10 * float(repr(px)))                                                # ten coins were traded that hour
        self.assertAlmostEqual(a[2], premija, 9)
        self.assertEqual(a[3:], (funding, 1000.5, 3, 0))                                            # the open bets stay as they were read
        self.assertEqual(self.red(PON + 6 * H)[4:], (None, 3, 0))                                   # an hour nobody read: everything but the open bets
        self.assertEqual(self.red(sat, "zlato")[2:], (.0009, .0000125, 1000.5, 1, 0))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat WHERE coin='BTC'").fetchone(), (24,))
        self.assertAlmostEqual(self.con.execute("SELECT px FROM dan WHERE coin='BTC' AND dan=?", (PON // D,)).fetchone()[0], self.r.sat["BTC"][PON + 23 * H], 9)
        self.r.pitano.clear()
        self.assertEqual((J.zatvori(self.con, PON + D + 1860, self.r), self.r.pitano), ("", []))    # closed is closed

    def test_a_closed_hour_never_changes(self):
        self.assertEqual((J.zatvori(self.con, PON + D + 60, self.r), self.r.pitano), ("", []))       # the first two minutes after midnight belong to the exchange
        J.zatvori(self.con, PON + D + 180, self.r)
        prije = self.red(PON + 5 * H)
        J._svijece(self.con, "BTC", [(PON + 5 * H, 1.0, 1.0)], PON + D)
        J._premije(self.con, "BTC", [(PON + 5 * H, 1.0, 1.0)], PON + D)
        self.assertEqual(self.red(PON + 5 * H), prije)
        self.con.execute("INSERT OR IGNORE INTO dan VALUES ('BTC', ?, 1.0, 0)", (PON // D,))
        self.assertGreater(self.con.execute("SELECT px FROM dan WHERE coin='BTC' AND dan=?", (PON // D,)).fetchone()[0], 2)

    def test_a_market_that_gives_only_a_part_is_asked_again(self):
        cijeli = self.r.sat["ETH"]
        self.r.sat["ETH"] = {t: p for t, p in cijeli.items() if t < PON + 20 * H}
        J.zatvori(self.con, PON + D + 180, self.r)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat WHERE coin='ETH' AND cijeli&1").fetchone(), (20,))
        self.r.sat["ETH"] = cijeli
        self.r.pitano.clear()
        J.zatvori(self.con, PON + D + H, self.r)
        self.assertEqual(self.r.pitano, [])                                                         # not every half an hour
        J.zatvori(self.con, PON + D + 4 * H, self.r)
        self.assertEqual([b["req"]["startTime"] for b in self.r.pitano], [(PON + 20 * H) * 1000])   # only what is missing
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat WHERE coin='ETH' AND cijeli=3").fetchone(), (24,))

    def test_an_error_stops_one_market_and_is_tried_at_the_next_look(self):
        self.r.kvar = lambda b: urllib.error.HTTPError("https://x", 500, "", {}, None) if b.get("req", {}).get("coin") == "SOL" else None
        self.assertRegex(J.zatvori(self.con, PON + D + 180, self.r), "upita 64; bez odgovora: SOL HTTP 500$")
        self.r.kvar = lambda b: None
        self.r.pitano.clear()
        self.assertIn("upita 1", J.zatvori(self.con, PON + D + 1860, self.r))

    def test_a_busy_exchange_does_not_hold_the_look(self):
        """Every try waits a minute; with 65 requests that would cost hours which nobody gives later."""
        self.r.kvar = lambda b: urllib.error.HTTPError("https://x", 429, "", {}, None)
        self.assertEqual(J.zatvori(self.con, PON + D + 600, self.r), "bez odgovora: BTC HTTP 429, ETH HTTP 429")
        self.assertEqual(len(self.r.pitano), 2)
        self.assertEqual(J.POKUSAJA, 2)

    def test_a_slow_exchange_does_not_hold_it_either(self):
        """Seen on 28.12.: every answer came, but only after a minute."""
        with mock.patch.object(J, "NAJDULJE_S", -1), mock.patch.object(J, "PROSLOST_S", -1):
            for i in range(1, 4):
                self.assertEqual((J.zatvori(self.con, PON + D + 600, self.r), J.proslost(self.con, PON + D + 600, self.r)), ("sati zatvoreni, upita 1", "prošlost, upita 1"))
                self.assertEqual(len(self.r.pitano), 2 * i)                                         # one request each, from where it stopped
        self.assertEqual(self.con.execute("SELECT SUM(svijeca IS NOT NULL), SUM(dani) FROM trziste").fetchone(), (3, 3))
        self.assertIn("upita 62", J.zatvori(self.con, PON + D + 1200, self.r))
        zatvoreno = [(b["type"], b.get("coin") or b["req"]["coin"]) for b in self.r.pitano if (b.get("req") or b).get("startTime", 0) >= PON * 1000 and b.get("req", {}).get("interval") != "1d"]
        self.assertEqual({c for _t, c in zatvoreno[:9]}, {"BTC", "ETH", *B.SVIJET.values()})        # after nine requests a day of Bitcoin and Ether has all it needs
        self.assertEqual(zatvoreno[7:9], [("fundingHistory", "BTC"), ("fundingHistory", "ETH")])

    def test_days_without_the_server_are_filled_in_and_marked(self):
        J.zatvori(self.con, PON + 180, self.r)                                                      # Sunday is closed, then three days of silence
        J.zatvori(self.con, PON + 3 * D + 180, self.r)
        self.assertEqual(self.con.execute("SELECT natrag, COUNT(*) FROM sat WHERE coin='BTC' AND cijeli=3 GROUP BY natrag").fetchall(), [(0, 72), (1, 24)])
        self.assertEqual(self.con.execute("SELECT dan-?, natrag FROM dan WHERE coin='BTC' ORDER BY dan", (DAN,)).fetchall(), [(0, 0), (1, 1), (2, 0), (3, 0)])

    def test_holes_are_counted(self):
        self.assertEqual(P.sazetak(PON)["sati"], {"od": None, "ima": 0, "rupa": 0})
        for h in (0, 1, 2, 5, 6, 9):
            J.ocitaj(self.con, PON + h * H + 100, self.r)
        self.assertEqual(P.sazetak(PON + 9 * H + 200)["sati"], {"od": PON, "ima": 6, "rupa": 4})
        self.assertEqual(P.sazetak(PON + 10 * H + 200)["sati"], {"od": PON, "ima": 6, "rupa": 4})   # the hour that runs may still be read
        self.assertEqual(P.sazetak(PON + 11 * H + 200)["sati"]["rupa"], 5)


class Proslost(Baza):
    """What the exchange still gives of the time before."""

    def setUp(self):
        super().setUp()
        self.r = Burza(dana=80, premija_dana=100, zatvaranja=60)
        self.con = J.otvori()
        self.addCleanup(self.con.close)

    def test_whole_marked_and_without_a_seam(self):
        self.assertIn("prošlost, upita ", J.proslost(self.con, NOW, self.r, None))
        self.assertEqual(J.proslost(self.con, NOW, self.r, None), "")                               # once
        for coin in ("BTC", "SOL"):
            self.assertEqual(self.con.execute("SELECT COUNT(*), MIN(sat), MAX(sat), MIN(natrag) FROM sat WHERE coin=? AND cijeli&2 AND sat<?", (coin, PON - 2 * D)).fetchone(),
                             (95 * 24, PON - 97 * D, PON - 2 * D - H, 1))
            self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat WHERE coin=? AND cijeli&1", (coin,)).fetchone(), (77 * 24,))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat WHERE natrag=0 AND sat<?", (PON - 2 * D - H,)).fetchone(), (0,))
        self.assertEqual(self.con.execute("SELECT DISTINCT dani, sati, kraj FROM trziste WHERE coin IN ('BTC', 'HBAR')").fetchall(), [(1, 1, 1)])
        self.assertTrue(P.sazetak(NOW)["proslost"])
        for (c, sat), (premija, _f) in ((("ETH", t), x) for t, x in list(self.r.premija["ETH"].items())[::97] if t < PON):
            self.assertAlmostEqual(self.con.execute("SELECT premija FROM sat WHERE coin=? AND sat=?", (c, sat)).fetchone()[0], premija, 9)

    def test_bitcoin_and_ether_first_and_it_goes_on_where_it_stopped(self):
        for i in range(200):
            if not J.proslost(self.con, NOW, self.r, 7):
                break
        self.assertGreater(i, 20)
        coini = [b["coin"] for b in self.r.pitano if b["type"] == "fundingHistory"]
        self.assertEqual(set(coini[:coini.index("HYPE")]), {"BTC", "ETH"})
        jednom = Burza(dana=80, premija_dana=100, zatvaranja=60)
        con = J.otvori(os.path.join(self.d, "drugi.db"))
        self.addCleanup(con.close)
        J.proslost(con, NOW, jednom, None)
        self.assertEqual([con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in ("sat", "dan")], [self.con.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in ("sat", "dan")])
        self.assertEqual(len(jednom.pitano), len(self.r.pitano))                                    # nothing was asked for twice

    def test_an_empty_answer_is_no_beginning_while_the_coin_traded(self):
        self.r.kvar = lambda b: [] if b.get("coin") == "ETH" and b["type"] == "fundingHistory" and b["startTime"] > (PON - 40 * D) * 1000 else None
        J.proslost(self.con, NOW, self.r, None)
        self.assertEqual(self.con.execute("SELECT kraj, premija_od FROM trziste WHERE coin='ETH'").fetchone(), (0, None))
        self.assertEqual(self.con.execute("SELECT SUM(kraj) FROM trziste").fetchone(), (34,))        # the others did not wait for it
        self.assertFalse(P.sazetak(NOW)["proslost"])
        self.r.kvar = lambda b: None
        J.proslost(self.con, NOW, self.r, None)
        self.assertEqual(self.con.execute("SELECT kraj, premija_od FROM trziste WHERE coin='ETH'").fetchone(), (1, PON - 97 * D))

    def test_an_empty_past_is_no_answer(self):
        """Every one of these markets is traded, so [] cannot be all there is: taken for that, the first split would have waited a month and nobody would have asked again."""
        for prazno in ("1d", "1h"):
            self.r.kvar = lambda b, tf=prazno: [] if b.get("req", {}).get("interval") == tf and b["req"]["coin"] in ("BTC", "xyz:GOLD") else None
            self.assertRegex(J.proslost(self.con, NOW, self.r, None), "bez odgovora: BTC, zlato$")
            self.assertEqual(self.con.execute("SELECT coin, dani, sati FROM trziste WHERE NOT (dani AND sati) ORDER BY 1").fetchall(), [(c, int(prazno == "1h"), 0) for c in ("BTC", "zlato")])
            self.assertFalse(P.sazetak(NOW)["proslost"])
        self.r.kvar = lambda b: None
        self.assertRegex(J.proslost(self.con, NOW, self.r, None), "upita [0-9]+$")
        self.assertTrue(P.sazetak(NOW)["proslost"])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM sat WHERE coin='BTC' AND cijeli&1").fetchone(), (77 * 24,))

    def test_the_past_ends_at_a_midnight_the_exchange_has_finished_with(self):
        J.proslost(self.con, PON + 60, self.r, 36)                                # days of 35 markets and the first hours, one minute after midnight
        self.assertEqual({b["req"]["endTime"] + 1 for b in self.r.pitano}, {(PON - D) * 1000})

    def test_a_market_that_always_fails_does_not_hold_the_others(self):
        self.r.kvar = lambda b: urllib.error.HTTPError("https://x", 500, "", {}, None) if "ETH" in (b.get("coin"), b.get("req", {}).get("coin")) else None
        self.assertRegex(J.proslost(self.con, NOW, self.r, None), "^prošlost, upita [0-9]+, bez odgovora: ETH$")
        self.assertEqual(self.con.execute("SELECT coin FROM trziste WHERE NOT (dani AND sati AND kraj)").fetchall(), [("ETH",)])
        self.r.kvar = lambda b: None
        self.assertNotIn("bez odgovora", J.proslost(self.con, NOW, self.r, None))
        self.assertTrue(P.sazetak(NOW)["proslost"])

    def test_a_coin_waits_until_its_premium_reaches_as_far_as_its_prices(self):
        """Its first control, and the first diary, would rest on a part of the days and stay so."""
        r = Burza(dana=80, premija_dana=175, zatvaranja=60)
        J.proslost(self.con, NOW, r, 35 + 35 + 12)                                # the premium of Bitcoin and Ether reaches 124 days back: enough for 34 days, the prices give 46
        self.assertEqual((J.uzroci(self.con, NOW), J.tjedan(self.con, NOW)), ("", ""))
        with contextlib.closing(sqlite3.connect(":memory:")) as con, mock.patch.object(J, "PROSLOST", 0):
            self.con.backup(con)
            self.assertEqual(J.uzroci(con, NOW), "dana podijeljeno 68")           # where nobody fills the past, with what is here
        J.proslost(self.con, NOW, r, 2)
        self.assertEqual(J.uzroci(self.con, NOW), "dana podijeljeno 92")
        self.assertEqual(self.con.execute("SELECT DISTINCT coin, dana FROM kontrola").fetchall(), [("BTC", 46), ("ETH", 46)])

    def test_a_busy_exchange_costs_only_the_rest_of_the_look(self):
        self.r.kvar = lambda b: urllib.error.HTTPError("https://x", 429, "", {}, None) if len(self.r.pitano) > 80 else None
        self.prolaz(uredno=False)
        self.assertIn("učenje, proslost: HTTP 429", self.log)
        self.assertGreater(self.con.execute("SELECT SUM(dani) FROM trziste").fetchone()[0], 0)

    def test_only_the_exchanges_own_trades(self):
        """Before a coin's first trade on it the exchange shows prices from somewhere else."""
        pravi = self.r.candleSnapshot
        self.r.candleSnapshot = lambda b: [{**x, "n": 0} if x["t"] < (PON - 30 * D) * 1000 else x for x in pravi(b)]
        J.proslost(self.con, NOW, self.r, 70)
        self.assertEqual(self.con.execute("SELECT MIN(dan) FROM dan").fetchone()[0], PON // D - 30)


def ishod(broj, ime, opis, venue="fox"):
    return {"outcome": broj, "name": ime, "description": opis, **({"venue": venue} if venue else {})}


class Izgledi(Baza):
    """The market's own odds."""
    PX = {"BTC": 48600.0, "ETH": 1550.0}

    def setUp(self):
        super().setUp()
        self.r = r = Burza(dana=2, premija_dana=2, zatvaranja=2)
        r.cijena = self.PX
        k1, k7 = (dt.datetime.fromtimestamp(NOW + x, dt.timezone.utc).strftime("%Y%m%d-%H%M") for x in (22 * H, 6.4 * D))
        fed = "decisionDeadline:20270317-1900|institution:Federal Open Market Committee |policyMeasure:the upper bound of the target range for the federal funds rate|scheduledDecision:"
        r.pitanja["questions"] = [
            {"question": 1, "name": "template:policyRateDecision", "description": fed + "20270317-1800", "namedOutcomes": [21, 22, 23]},
            {"question": 2, "name": "template:policyRateDecision", "description": fed + "20270127-1900", "namedOutcomes": [11, 12, 13]},
            {"question": 3, "name": "template:policyRateDecision", "description": fed + "20261209-1900", "namedOutcomes": [31, 32, 33]},
            {"question": 4, "name": "template:policyRateDecision", "description": "institution:ECB|policyMeasure:the deposit rate|scheduledDecision:20270115-1300", "namedOutcomes": [41]},
            {"question": 5, "name": "template:sportsTournamentWinner", "description": "season:2026/2027", "namedOutcomes": [51]}]
        r.pitanja["outcomes"] = [ishod(d * 10 + i, f"template:policyRate{v}", "", "out") for d in (1, 2, 3) for i, v in ((1, "NoChange"), (2, "Decrease"), (3, "Increase"))]
        r.pitanja["outcomes"] += [ishod(100 + i, "template:binaryPrice", f"perp:BTC|priceDescription:x https://y/?a|seconds:60|threshold:{k}|time:{k1}") for i, k in enumerate((47000, 48500, 49000, 50000))]
        r.pitanja["outcomes"] += [ishod(110 + i, "template:binaryPrice", f"perp:BTC|threshold:{k}|time:{k7}", "skew") for i, k in enumerate((48000, 49000))]
        r.pitanja["outcomes"] += [ishod(120 + i, "template:binaryPrice", f"perp:ETH|threshold:{k}|time:{k1}") for i, k in enumerate((1500, 1600))]
        r.pitanja["outcomes"] += [ishod(130, "Recurring", f"class:priceBinary|underlying:BTC|expiry:{k1[:9]}0600|targetPrice:48392|period:1d", None),
                                  ishod(131, "template:priceTouch", f"perp:BTC|target:45000|time:{k1}"), ishod(132, "template:binaryPrice", "perp:BTC|threshold:48600|time:kad"),
                                  ishod(133, "Recurring", "class:priceBucket|underlying:BTC|expiry:20261229-0600|priceThresholds:1,2", None)]
        r.knjige = {"#110": (.09983, .10987), "#120": (.00336, .00816), "#130": (.8847, .88759), "#1010": (.51, .53), "#1020": (.35, .37), "#1100": (.533, .644), "#1110": (.398, .509),
                    "#1200": (.80, .82), "#1210": (.0002, .9998), "#1300": (.66, .68)}
        r.spot = [{"coin": f"#{x['outcome']}{i}", "midPx": repr(1 - x["outcome"] / 1000), "dayNtlVlm": "10000"} for x in r.pitanja["outcomes"] for i in (0, 1)]
        for x in r.spot:                                                          # most of the trading of the next decision is on one of its answers
            if x["coin"] in ("#130", "#131"):
                x["dayNtlVlm"] = "46000.5"

    def test_what_is_asked_and_what_comes_out(self):
        red = {x[0]: x[1:] for x in B.izgledi(self.r, NOW, self.PX)}
        k1, k7 = (dt.datetime.fromtimestamp((NOW + x) // 60 * 60, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M") for x in (22 * H, 6.4 * D))
        self.assertEqual(set(red), {"fed|2027-01-27|isto", "fed|2027-01-27|pad", "fed|2027-01-27|rast", f"BTC|{k1}|48500|fox", f"BTC|{k1}|49000|fox", f"BTC|{k7}|48000|skew", f"BTC|{k7}|49000|skew",
                                    f"ETH|{k1}|1500|fox", f"BTC|{k1[:11]}06:00|48392|burza", "BTC|1", "BTC|7"})        # the nearest decision, the two questions around the price, the exchange's own
        p, a, b, promet = red["fed|2027-01-27|rast"]
        self.assertEqual((round(p, 6), a, b, promet), (.886145, .8847, .88759, 92001.0))
        self.assertEqual([round(x, 4) for x in red["BTC|1"]], [.488, .478, .498, 40000.0])           # a fifth of the way from 48,500 to 49,000
        self.assertEqual(round(red["BTC|7"][0], 4), .5075)
        self.assertLessEqual(len(self.r.pitano), 16)
        self.assertNotIn("ETH|1", red)                                                              # nobody offers for one of its neighbours: 0.0002 and 0.9998 are no offer

    def test_the_next_pair_when_nobody_offers_for_the_best_one(self):
        """Two venues ask about the same hour (seen on 28.12.): the one with more trading had no offer for one of its prices."""
        kad = self.r.pitanja["outcomes"][9]["description"].split("time:")[1]
        self.r.pitanja["outcomes"] += [ishod(140 + i, "template:binaryPrice", f"perp:BTC|threshold:{k}|time:{kad}", "out") for i, k in enumerate((48500, 49000))]
        self.r.spot += [{"coin": f"#14{i}0", "midPx": m, "dayNtlVlm": "90000"} for i, m in ((0, "0.53"), (1, "0.5"))]
        self.r.knjige["#1400"] = (.52, .54)
        red = {x[0]: x[1:] for x in B.izgledi(self.r, NOW, self.PX)}
        self.assertEqual([round(x, 4) for x in red["BTC|1"]], [.488, .478, .498, 40000.0])
        self.r.knjige["#1010"] = (.3, .9)                                         # and when the nearest price itself is offered too loosely, the next one below it is taken
        self.r.knjige["#1000"] = (.89, .91)
        red = {x[0]: x[1:] for x in B.izgledi(self.r, NOW, self.PX)}
        self.assertAlmostEqual(red["BTC|1"][0], .9 + (.36 - .9) * 1600 / 2000, 9)
        self.assertEqual(len([b for b in self.r.pitano if b.get("coin") == "#1020"]), 2)            # once a look, though two pairs use it
        self.r.spot[-1]["midPx"] = "0.6"                                          # 49,000 more likely than 48,500: no offer is even asked for
        self.r.pitano.clear()
        B.izgledi(self.r, NOW, self.PX)
        self.assertNotIn("#1400", [b.get("coin") for b in self.r.pitano])

    def test_a_slow_exchange_gives_what_came_in_by_then(self):
        """An hour of odds may not cost the next hour's reading."""
        sat = iter(range(0, 9000, 100))                                           # every offer takes 100 seconds
        with mock.patch.object(B.time, "monotonic", lambda: next(sat)):
            red = [x[0] for x in B.izgledi(self.r, NOW, self.PX)]
        self.assertEqual((sorted(red), len(self.r.pitano)), (["fed|2027-01-27|isto", "fed|2027-01-27|pad"], 4))          # the two lists and the first two offers

    def test_what_came_in_before_an_error_stays(self):
        """Seen on 28.12.: one of 16 small requests failed twice and the hour lost all its odds, the decision of the bank among them."""
        sve = {x[0] for x in B.izgledi(self.r, NOW, self.PX)}
        knjige = [b["coin"] for b in self.r.pitano if b["type"] == "l2Book"]
        self.assertGreater(len(knjige), 7)
        for n, coin in enumerate(knjige):
            self.r.kvar = lambda b, c=coin: urllib.error.HTTPError("https://x", 429, "", {}, None) if b.get("coin") == c else None
            self.r.pitano.clear()
            with contextlib.closing(J.otvori(":memory:")) as con:
                if n < 3:                                                         # the three answers of the decision belong together: without one of them there is none, and the next look asks again
                    with self.assertRaises(urllib.error.HTTPError):
                        J.kazu(con, NOW, self.r)
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM izgledi").fetchone(), (0,))
                    continue
                log, red = J.kazu(con, NOW, self.r), {k for k, in con.execute("SELECT pitanje FROM izgledi")}
            self.assertEqual(log, f"izgledi stali poslije {len(red)}: HTTP 429")
            self.assertEqual(len([b for b in self.r.pitano if b["type"] == "l2Book"]), n + 1)      # no more were sent
            self.assertTrue({k for k in sve if k.startswith("fed|")} <= red <= sve, red)

    def test_the_odds_carry_the_time_when_the_last_of_them_came(self):
        """Begun before midnight and read until after it: they are not from before the day, and the direction takes those of the hour before."""
        con = J.otvori()
        self.addCleanup(con.close)
        self.assertEqual(J.kazu(con, PON - H - 600, self.r), "")
        prije = P.trziste_kaze("BTC", DAN, .1)[1]
        self.r.pitano.clear()
        self.r.sporo, self.r.knjige["#1010"] = 10, (.61, .63)
        with mock.patch.object(J.time, "monotonic", lambda: Sat.sada):
            self.assertEqual(J.kazu(con, PON - 60, self.r), "")
        self.assertEqual(con.execute("SELECT DISTINCT ts FROM izgledi ORDER BY 1").fetchall(), [(PON - H - 600,), (PON - 60 + 10 * len(self.r.pitano),)])
        self.assertGreater(len(self.r.pitano), 6)
        self.assertEqual((P.trziste_kaze("BTC", DAN, .1)[1], P.trziste_kaze("BTC", DAN + 1, .1)), (prije, {}))

    def test_the_answer_for_a_question_nobody_trades_is_no_number(self):
        self.r.knjige = {}
        self.assertEqual(B.izgledi(self.r, NOW, self.PX), [])
        for x in self.r.spot:
            x["midPx"] = None
        self.r.pitano.clear()
        B.izgledi(self.r, NOW, self.PX)
        self.assertEqual(len(self.r.pitano), 5)                                                     # of the prices no book is asked for that has none
        self.r.pitanja = {"outcomes": [], "questions": []}
        self.assertEqual(B.izgledi(self.r, NOW, self.PX), [])

    def test_once_an_hour(self):
        con = J.otvori()
        self.addCleanup(con.close)
        J.ocitaj(con, NOW, self.r)
        self.assertEqual(J.kazu(con, NOW, self.r), "")
        n = len(self.r.pitano)
        self.assertLessEqual(n, 2 + 28)
        self.assertEqual(J.kazu(con, NOW + 1800, self.r), "")
        self.assertEqual(len(self.r.pitano), n)
        self.assertEqual(con.execute("SELECT COUNT(DISTINCT ts) FROM izgledi").fetchone(), (1,))
        self.r.kvar = lambda b: {} if b["type"] == "outcomeMeta" else None
        with self.assertRaises(KeyError):
            J.kazu(con, NOW + H, self.r)
        self.assertEqual(con.execute("SELECT COUNT(DISTINCT ts) FROM izgledi").fetchone(), (1,))

    def pisi(self, ts, rast=(.8847, .88759, 92000), isto=(.0998, .1099, 300), pad=(.0034, .0082, 10), dan="2027-01-27"):
        with contextlib.closing(J.otvori()) as c, c:
            for i, x in (("rast", rast), ("isto", isto), ("pad", pad)):
                if x:
                    c.execute("INSERT INTO izgledi VALUES (?,?,?,?,?,?)", (f"fed|{dan}|{i}", ts, (x[0] + x[1]) / 2, *x))

    def test_the_odds_of_the_next_decision_only_when_they_are_firm(self):
        self.assertEqual(P.sljedeca_odluka(NOW), (None, ("nema podataka", "no data")))              # no database
        self.pisi(NOW - 4 * H)
        self.assertEqual(P.sljedeca_odluka(NOW), (None, P.ZASTO_NE["staro"]))
        self.pisi(NOW - 600)
        x, zasto = P.sljedeca_odluka(NOW)
        self.assertEqual((x["dan"], round(x["rast"], 3), round(x["isto"], 3), round(x["pad"], 4), round(x["jaz"], 4), x["promet"], x["ts"], zasto),
                         ("2027-01-27", .886, .105, .0058, .0101, 92310, NOW - 600, None))
        for ts, kako, razlog in ((-500, {"rast": (.87, .901, 92000)}, "raspon"), (-400, {"rast": (.87, .90, 92000)}, None),
                                 (-300, {"rast": (.88, .89, 49000)}, "promet"), (-200, {"rast": (.88, .89, 49690)}, None), (-100, {"pad": None}, "ponuda")):
            self.pisi(NOW + ts, **kako)
            self.assertEqual(P.sljedeca_odluka(NOW)[1], P.ZASTO_NE.get(razlog), kako)
        self.assertEqual(P.sljedeca_odluka(NOW + 40 * D)[1], P.ZASTO_NE["staro"])
        self.pisi(NOW + 30 * D - 60)
        self.pisi(NOW + 30 * D, dan="2027-03-17", rast=(.2, .21, 90000))                              # the hour of the decision has passed: the next one speaks, not the last word of the old one
        self.assertEqual(P.sljedeca_odluka(NOW + 30 * D + 60)[0]["dan"], "2027-03-17")

    def test_the_odds_the_direction_reads_are_those_before_midnight(self):
        with contextlib.closing(J.otvori()) as c, c:
            for ts, p, jaz in ((PON - 3 * H, .1, .01), (PON - H, .2, .01), (PON - 300, .3, .01), (PON + 300, .9, .01)):
                c.execute("INSERT INTO izgledi VALUES ('BTC|1',?,?,?,?,1)", (ts, p, p, p + jaz))
            c.execute("INSERT INTO izgledi VALUES ('BTC|7',?,.5,.45,.52,1)", (PON - 300,))
        self.assertEqual(P.trziste_kaze("BTC", DAN, M.JAZ), {1: .3})
        self.assertEqual(P.trziste_kaze("BTC", DAN, .1), {1: .3, 7: .5})
        self.assertEqual(P.trziste_kaze("BTC", DAN + 1, .1), {})


class Dani(Baza):
    """The job from the first look on: the past is filled, the days are shared out, Monday comes."""

    @classmethod
    def setUpClass(cls):
        cls.mapa = tempfile.mkdtemp(dir=TMP)
        cls.addClassCleanup(shutil.rmtree, cls.mapa, True)
        cls.burza, cls.gotova, cls.dnevnik = Burza(dana=80, premija_dana=175), os.path.join(cls.mapa, "ucenje.db"), []
        with mock.patch.dict(os.environ, {"UCENJE_DB": cls.gotova, "ZAPISNIK_DB": os.path.join(cls.mapa, "zapisnik.db"), "SILOM_DB": os.path.join(cls.mapa, "silom.db")}), \
                mock.patch("makrosit.collect._get", side_effect=lambda url, **k: cls.dolar()), mock.patch.object(S, "_post", side_effect=AssertionError("network")):
            with contextlib.closing(J.otvori()) as con:
                J.proslost(con, NOW, cls.burza, None)                             # by hand, all at once
            cls.uredno = J.prolaz(NOW, r=cls.burza, log=cls.dnevnik.append)

    @staticmethod
    def dolar():
        rnd, x, red = random.Random(3), 125.0, ['"Series Description","Broad"', '"Unit:","x"', '"Multiplier:","1"', '"Currency:","NA"', '"Unique Identifier: ","x"', '"Time Period","OTHER","JRXWTFB_N.B"']
        for d in range(DAN - 400, DAN - 8):
            x *= math.exp(rnd.gauss(0, .003))
            if Q.radni(d):
                red.append(f"{P.iso(d)},9,{'ND' if d % 50 == 0 else round(x, 4)}")
        return "\n".join(red).encode()

    def setUp(self):
        super().setUp()
        shutil.copy(self.gotova, self.db)
        self.r = self.burza
        self.r.kvar = lambda body: None
        self.r.pitano.clear()

    def test_the_first_look_does_everything(self):
        self.assertTrue(self.uredno, self.dnevnik)
        self.assertEqual(self.q("SELECT COUNT(*), MIN(dan)-?, MAX(dan)-?, SUM(pomak IS NULL) FROM uzrok WHERE coin='BTC'", DAN, DAN), [(46, -45, 0, 0)])      # 77 days of hours, 30 to learn from
        self.assertEqual(self.q("SELECT COUNT(*), MAX(dan)-? FROM uzrok WHERE coin='SOL'", DAN), [(16, 0)])                                                # and 30 more behind Bitcoin
        self.assertEqual(self.q("SELECT COUNT(DISTINCT coin) FROM uzrok"), [(30,)])
        self.assertEqual(self.q("SELECT natrag, COUNT(*) FROM uzrok WHERE coin='BTC' GROUP BY natrag"), [(0, 2), (1, 44)])                                 # what nobody could have known then is marked
        for r in self.q("SELECT pomak, COALESCE(bitcoin, 0) + svijet + objava + posudeno + neobjasnjeno, coin, bitcoin FROM uzrok"):
            self.assertAlmostEqual(r[0], r[1], 12)
            self.assertEqual(r[3] is None, r[2] in ("BTC", "ETH"))
        x = P.dan("BTC", P.iso(DAN))
        self.assertAlmostEqual(x["pomak"], 100 * (self.r.sat["BTC"][PON - H] / self.r.sat["BTC"][PON - D - H] - 1), 9)
        self.assertAlmostEqual(sum(v for _k, v in x["dijelovi"]), x["pomak"], 9)
        self.assertEqual((x["dijelovi"][-1][0], x["natrag"]), ("neobjasnjeno", False))
        self.assertAlmostEqual(sum(x["izmjereno"].values()), x["pomak"], 9)
        self.assertEqual([(m["mjesec"], m["dana"], list(m["dijelovi"])) for m in P.mjeseci("BTC")], [("2026-11", 19, ["neobjasnjeno"]), ("2026-12", 27, ["neobjasnjeno"])])
        self.assertEqual(self.q("SELECT DISTINCT stvaran, stoji FROM kontrola"), [(0, 0)])                                                                          # 46 days are too few to say that a part counts
        self.assertEqual(x["dijelovi"], [("neobjasnjeno", x["pomak"])])

    def test_a_second_look_adds_nothing(self):
        self.prolaz(NOW + 60)
        prije = self.sve()
        self.r.pitano.clear()
        for t in (60, 900, 2300):
            self.prolaz(NOW + t)
        self.assertTrue(self.sve() == prije)
        self.assertEqual({b["type"] for b in self.r.pitano}, {"metaAndAssetCtxs", "outcomeMeta", "spotMetaAndAssetCtxs"})      # the made-up exchange has no odds, so they are asked for again

    def test_the_next_night_adds_one_day(self):
        prije = self.q("SELECT * FROM uzrok ORDER BY coin, dan")
        self.prolaz(NOW + D)
        poslije = self.q("SELECT * FROM uzrok ORDER BY coin, dan")
        self.assertEqual(set(prije) - set(poslije), set())
        self.assertEqual({(x[0], x[1] - DAN, x[-2]) for x in set(poslije) - set(prije)}, {(c, 1, 0) for c in B.COINI})
        self.assertEqual(self.r.broj("fundingHistory") + self.r.broj("candleSnapshot"), 65)
        self.assertRegex(self.log[-1], "^učenje: nema izgleda; sati zatvoreni, upita 65; dana podijeljeno 30$")
        self.assertEqual(self.q("SELECT coin, COUNT(DISTINCT dan) FROM kontrola WHERE coin IN ('BTC', 'SOL') GROUP BY coin"), [("BTC", 2), ("SOL", 1)])      # the others once a week

    def test_a_day_counts_the_same_whenever_it_is_shared_out(self):
        """Alone in its night, or with the whole past at once."""
        sto = "SELECT coin, dan, pomak, bitcoin, svijet, objava, posudeno, neobjasnjeno, razmak_h FROM uzrok WHERE coin IN ('BTC', 'SOL') ORDER BY coin, dan"
        jednom = self.q(sto)
        self.q("DELETE FROM uzrok")
        with mock.patch.object(B, "COINI", ("BTC", "SOL")), contextlib.closing(J.otvori()) as con:
            for d in (-50, -40, -39, -38, -20, -15, -14, -1, 0):
                J.uzroci(con, NOW + d * D)
        self.assertEqual(self.q(sto), jednom)

    def test_a_day_that_misses_an_hour_waits_and_then_stays_a_hole(self):
        self.q("DELETE FROM uzrok WHERE dan>=?", DAN - 9)
        self.q("UPDATE sat SET cijeli=2, px=NULL WHERE coin='BTC' AND sat IN (?, ?)", (DAN - 9) * D + 5 * H, (DAN - 2) * D + 5 * H)
        with contextlib.closing(J.otvori()) as con:
            self.assertRegex(J.uzroci(con, NOW), "rupa 29")                                          # Bitcoin and those that go behind it; Ether has a day of its own
        self.assertEqual(self.q("SELECT dan-?, pomak IS NULL FROM uzrok WHERE coin='BTC' AND dan>=? ORDER BY dan", DAN, DAN - 9), [(-9, 1), *((k, 0) for k in range(-8, -2)), (-1, 0), (0, 0)])
        self.assertIsNone(P.dan("BTC", P.iso(DAN - 9)))
        self.assertEqual(P.sazetak(NOW)["coini"]["BTC"]["rupa"], 1)
        self.q("UPDATE sat SET cijeli=3, px=100 WHERE coin='BTC' AND px IS NULL")                    # the hour comes after all
        with contextlib.closing(J.otvori()) as con:
            J.uzroci(con, NOW)
        self.assertEqual(self.q("SELECT dan-? FROM uzrok WHERE coin='BTC' AND dan>=? AND pomak IS NULL", DAN, DAN - 9), [(-9,)])

    def test_the_control_is_made_again_when_more_of_the_past_comes_in(self):
        """The premium comes back from today: a first look at five days must not stand for a week."""
        self.q("DELETE FROM uzrok")
        self.q("DELETE FROM kontrola")
        cijela, = self.q("SELECT premija_od FROM trziste WHERE coin='SOL'")
        broj = []
        for dana in (5, 12, 60):
            self.q("UPDATE trziste SET premija_od=? WHERE coin='SOL'", max(cijela[0], PON - (dana + 90) * D))
            with mock.patch.object(B, "COINI", ("SOL",)), contextlib.closing(J.otvori()) as con:
                J.uzroci(con, NOW)
            broj.append(self.q("SELECT DISTINCT dana FROM kontrola WHERE coin='SOL'"))
        self.assertEqual(broj, [[(5,)], [(12,)], [(16,)]])

    def test_what_was_closed_by_force_stands_beside_it(self):
        """From the past that silom/ keeps in the repository while it has no database, and from its database when there is one: a number of its own."""
        from silom import podaci as F
        self.assertEqual(self.q("SELECT COUNT(*) FROM uzrok WHERE prisilno IS NOT NULL AND dan>?", dt.date(2026, 12, 20).toordinal() - P.NULTI), [(0,)])
        rast, pad, promet = (sum(r[i] or 0 for r in F.pocetak()[0] if r[1] == "BTC" and time_day(r[0]) == "2026-12-04") for i in (2, 3, 6))
        (x,), = self.q("SELECT prisilno FROM uzrok WHERE coin='BTC' AND dan=?", dt.date(2026, 12, 4).toordinal() - P.NULTI)
        self.assertAlmostEqual(x, 100 * (rast + pad) / promet, 2)
        with contextlib.closing(sqlite3.connect(os.environ["SILOM_DB"])) as c, c:
            c.executescript(F.SCHEMA)
            c.executemany("INSERT INTO sila_h VALUES (?,?,?,?,1,1,?,?)", [((DAN - 1) * D + h * H, "BTC", 3.0, 1.0, 100.0 if h else None, 1.0) for h in range(24)])
        prije = self.q("SELECT * FROM uzrok WHERE dan<>? ORDER BY coin, dan", DAN - 1)
        with contextlib.closing(J.otvori()) as con:
            J.prisilno(con, NOW + 13 * H)
        self.assertEqual(P.dan("BTC", P.iso(DAN - 1))["prisilno"], 4.0)
        self.assertEqual(self.q("SELECT * FROM uzrok WHERE dan<>? ORDER BY coin, dan", DAN - 1), prije)

    def ispocetka(self, noci=(None,)):
        """The days shared out anew, a look a night, the first of them tonight; noci: does every part beat its control that night, None: only a large one does. The made-up market has too few weeks
        for a real verdict."""
        for t in ("uzrok", "kontrola", "mjesec"):
            self.q(f"DELETE FROM {t}")
        price = []
        for i, da in enumerate(noci):
            with mock.patch.object(J, "NAJMANJE_DANA", 30), mock.patch.object(U, "stvaran", side_effect=lambda x, krivo, da=da: x > 15 if da is None else da), contextlib.closing(J.otvori()) as con:
                J.zatvori(con, NOW + i * D, self.r)
                J.uzroci(con, NOW + i * D)
            price.append({d: P.dan("BTC", P.iso(d)) for d in range(DAN - 45, DAN + i + 1)})
        return price

    def test_a_part_that_does_not_count_goes_to_the_rest(self):
        self.assertEqual([k for k, _v in P.dan("BTC", P.iso(DAN - 3))["dijelovi"]], ["neobjasnjeno"])                                                  # 46 days: too few to say that a part counts
        (price,) = self.ispocetka()
        x = price[DAN - 3]
        self.assertEqual([k for k, _v in x["dijelovi"]], ["svijet", "neobjasnjeno"])                                                                    # the made-up market goes with shares and gold
        self.assertAlmostEqual(x["dijelovi"][0][1], x["izmjereno"]["svijet"], 9)
        self.assertAlmostEqual(sum(v for _k, v in x["dijelovi"]), x["pomak"], 9)
        self.assertNotAlmostEqual(x["izmjereno"]["neobjasnjeno"], x["dijelovi"][-1][1], 9)
        self.assertEqual(P.sazetak(NOW)["coini"]["BTC"]["broji"], ["svijet"])

    def test_the_story_of_a_day_never_changes_and_one_night_does_not_change_a_verdict(self):
        """Seen on 3 December 2026: the bets of Bitcoin counted that night, not the next, and again three weeks later, and each time the same day was told anew."""
        price = self.ispocetka([True, False, True, False, False, False, True])
        for prije, poslije in zip(price, price[1:]):
            self.assertEqual(prije, {d: poslije[d] for d in prije})                                                                                     # no day that was told is told again otherwise
        broji = [r[0] != "" for r in self.q("SELECT broji FROM uzrok WHERE coin='BTC' AND dan>=? ORDER BY dan", DAN)]
        self.assertEqual(broji, [True] * 6 + [False])            # the first verdict stands for the past; one night and two nights against it change nothing, three do, from the next day on
        self.assertEqual(self.q("SELECT DISTINCT broji FROM uzrok WHERE coin='BTC' AND dan<=?", DAN), [("objava posudeno svijet",)])
        self.assertEqual([r[0] for r in self.q("SELECT stoji FROM kontrola WHERE coin='BTC' AND dio='svijet' ORDER BY dan")], [1, 1, 1, 1, 1, 0, 0])

    def test_the_first_verdict_has_to_hold_on_three_nights(self):
        """The whole past is told by it for good. Had the first look come on 3 December 2026, one lucky night would have done it."""
        for zadnjih, broji in ((1, ""), (2, ""), (3, "objava posudeno svijet")):                                                                       # on so many of the last nights the real share beat all wrong ones
            for t in ("uzrok", "kontrola"):
                self.q(f"DELETE FROM {t}")
            with mock.patch.object(J, "NAJMANJE_DANA", 30), contextlib.closing(J.otvori()) as con, \
                    mock.patch.object(U, "kontrole", side_effect=lambda R, V, s, izbor, n=zadnjih: {k: (30, [40 if max(izbor) <= DAN - n else 0] * 61) for k in ("svijet", "objava", "posudeno")}):
                J.uzroci(con, NOW)
            self.assertEqual(self.q("SELECT DISTINCT broji FROM uzrok WHERE coin='BTC'"), [(broji,)], zadnjih)
            self.assertEqual(self.q("SELECT DISTINCT stvaran, stoji FROM kontrola WHERE coin='BTC'"), [(1, int(zadnjih == 3))])

    def test_a_day_is_told_by_the_controls_before_it(self):
        """However late it is written: a day that waited for an hour does not get the verdict of later nights."""
        self.ispocetka([True, True, True])
        self.q("DELETE FROM uzrok WHERE coin='BTC' AND dan=?", DAN + 1)
        self.q("UPDATE kontrola SET stoji=0 WHERE coin='BTC' AND dan>=?", DAN + 1)
        with contextlib.closing(J.otvori()) as con:
            J.uzroci(con, NOW + 3 * D)
        self.assertEqual(self.q("SELECT broji<>'' FROM uzrok WHERE coin='BTC' AND dan=?", DAN + 1), [(1,)])

    def test_a_month_is_its_days_added_up(self):
        """Two readers, one story: what counts in dan() counts in mjeseci(), the rest is everything else, and the shares come back from the days."""
        (price,) = self.ispocetka()
        for m in P.mjeseci("BTC"):
            dani = [x for d, x in price.items() if P.iso(d).startswith(m["mjesec"])]
            self.assertEqual(([k for k, _v in dani[-1]["dijelovi"]], len(dani)), (list(m["dijelovi"]), m["dana"]))                                      # what is left stands last in both
            logovi = [{k: v * math.log1p(x["pomak"] / 100) / x["pomak"] for k, v in [*x["dijelovi"], ("pomak", x["pomak"])]} for x in dani]              # from a reader's points back to logarithms
            sve = sum(x["pomak"] ** 2 for x in logovi)
            for k, v in m["dijelovi"].items():
                self.assertAlmostEqual(v["udio"], 100 * sum(x[k] * x["pomak"] for x in logovi) / sve, 1)
                self.assertLess(v["lo"], v["hi"])
            self.assertAlmostEqual(sum(v["udio"] for v in m["dijelovi"].values()), 100, 1)
            self.assertAlmostEqual(m["dijelovi"]["neobjasnjeno"]["velicina"], 100 * sum(x["neobjasnjeno"] ** 2 for x in logovi) / sve, 1)
            self.assertEqual(set(m["izmjereno"]), {"svijet", "objava", "posudeno"})                                                                      # also those that do not count, but no share of what is left
        self.assertEqual((P.mjeseci("SOL"), self.q("SELECT DISTINCT coin FROM mjesec ORDER BY 1")), ([], [("BTC",), ("ETH",)]))

    def test_a_month_goes_by_what_counted_on_its_last_day(self):
        """A part that began to count on the 25th would otherwise read as 3 of 100 where 50 were measured (Bitcoin, November 2026, replayed)."""
        self.ispocetka()
        with contextlib.closing(J.otvori()) as con, con:
            for od, broji in ((DAN - 30, ""), (DAN - 2, "svijet")):
                con.execute("UPDATE uzrok SET broji=? WHERE coin='BTC' AND dan>=?", (broji, od))
            J._mjesec(con, "BTC", "2026-12")
        m = P.mjeseci("BTC")[-1]
        self.assertAlmostEqual(m["dijelovi"]["svijet"]["udio"], m["izmjereno"]["svijet"], 2)
        self.q("UPDATE uzrok SET broji='' WHERE coin='BTC' AND dan=?", DAN)
        with contextlib.closing(J.otvori()) as con, con:
            J._mjesec(con, "BTC", "2026-12")
        self.assertEqual({k: v["udio"] for k, v in P.mjeseci("BTC")[-1]["dijelovi"].items()}, {"neobjasnjeno": 100})

    def test_a_young_month_says_that_it_has_too_few_days(self):
        prvi = dt.date(2026, 12, 1).toordinal() - P.NULTI
        for n in (15, 14, 8, 5, 1):
            self.q("DELETE FROM uzrok WHERE coin='BTC' AND dan>=?", prvi + n)
            with contextlib.closing(J.otvori()) as con, con:
                J._mjesec(con, "BTC", "2026-12")
            m = P.mjeseci("BTC")[-1]
            self.assertEqual((m["mjesec"], m["dana"], bool(m["dijelovi"]), bool(m["izmjereno"])), ("2026-12", n, n == 15, n == 15))

    def test_monday(self):
        (tjedan, b), = self.q("SELECT tjedan, brojke FROM dnevnik")
        b = json.loads(b)
        self.assertEqual((tjedan, b["dana"], b["prvi"], b["novo"]), ("2026-W52", 7, True, []))                                      # in the first diary nothing is new: there is none before it
        self.assertAlmostEqual(b["pomak"], 100 * (self.r.sat["BTC"][PON - H] / self.r.sat["BTC"][PON - 7 * D - H] - 1), 6)        # from Sunday's close to Sunday's close
        self.assertEqual(self.q("SELECT niz, sutra FROM veza ORDER BY niz, sutra"), [(n, i) for n in sorted(J.NIZOVI) for i in (0, 1)])
        self.assertEqual([x[0] for x in self.q("SELECT kljuc FROM odgovor ORDER BY kljuc")], ["posudeno_dalje", "posudeno_proslost", "sutra_tehno", "sutra_zlato"])
        self.assertEqual(self.q("SELECT DISTINCT razina FROM odgovor WHERE kljuc<>'posudeno_proslost'"), [("premalo",)])        # no day after the entry is over yet
        self.assertEqual(b["obicno_h"], None)                                     # five weeks before it are too few to say what is usual
        for t in (1, 2, 6):
            self.prolaz(NOW + t * D)
        self.assertEqual(self.q("SELECT COUNT(*) FROM dnevnik"), [(1,)])
        v = P.veze()
        self.assertEqual({x["niz"]: (x["razina"], x["r"] > .4) for x in v if not x["sutra"] and x["niz"] in ("euro", "nafta")}, {"euro": ("nema", False)})
        self.assertEqual(P.sazetak(NOW)["dnevnika"], 1)

    def test_monday_waits_for_the_dollar_until_noon(self):
        self.q("DELETE FROM dan WHERE coin='dolar'")
        prazno, cijelo = mock.Mock(side_effect=[b"", b""]), mock.Mock(side_effect=[b"", self.dolar()])
        with contextlib.closing(J.otvori()) as con:
            self.bez_dnevnika()
            with mock.patch("makrosit.collect._get", prazno):
                self.assertEqual(J.tjedan(con, NOW + 3 * H), "dolar nije pročitan: indeks dolara: nije ta datoteka")
            self.assertEqual((prazno.call_count, self.q("SELECT COUNT(*) FROM dnevnik")), (2, [(0,)]))
            with mock.patch("makrosit.collect._get", side_effect=OSError()):
                self.assertRegex(J.tjedan(con, PON + 12 * H), "^dolar nije pročitan: OSError; dnevnik 2026-W52")        # then the week is written without it
            self.bez_dnevnika()
            with mock.patch("makrosit.collect._get", cijelo):
                self.assertRegex(J.tjedan(con, NOW + 4 * H), "^dnevnik 2026-W52")                                       # an empty answer first, as on 28 December
        self.assertGreater(self.q("SELECT COUNT(*) FROM dan WHERE coin='dolar'")[0][0], 250)

    def test_in_the_first_diary_nothing_is_new(self):
        """The first result of every link stands at once: the first diary named five links as new this week, one of them followed since 2023."""
        stanja = {"tehno|0": {"stanje": "potvrdeno+", "od": PON, "prije": None, "prije_od": None}, "zlato|0": {"stanje": "potvrdeno+", "od": PON, "prije": "nema", "prije_od": PON - 21 * D},
                  "euro|0": {"stanje": "potvrdeno+", "od": PON, "prije": "naznaka+", "prije_od": PON - 21 * D}, "dolar|0": {"stanje": "potvrdeno-", "od": PON - 7 * D, "prije": "nema", "prije_od": 0}}
        with contextlib.closing(J.otvori()) as con:
            self.receno(con, "euro|0", "dolar|0")
            b = N.skupi(con, NOW, DAN, stanja)
            self.assertEqual((b["prvi"], b["novo"]), (False, ["tehno|0", "zlato|0"]))      # a series looked at for the first time and a link that was not there before; not one that only got firmer
            con.execute("DROP TRIGGER dnevnik_brisanje")
            con.execute("DELETE FROM dnevnik")
            b = N.skupi(con, NOW, DAN, stanja)
            self.assertEqual((b["prvi"], b["novo"], len(b["vrijedi"])), (True, [], 4))

    def receno(self, con, *kljucevi):
        """The last diary told these links."""
        con.execute("DROP TRIGGER IF EXISTS dnevnik_stalno")
        con.execute("UPDATE dnevnik SET brojke=json_set(brojke, '$.vrijedi', json(?))", (json.dumps(kljucevi),))

    def test_new_and_gone_are_held_against_what_the_last_diary_told(self):
        """A lone hint is told in no diary, so it cannot be gone; when a second one joins it, both are new to the reader, however long the first has stood."""
        x = lambda s, od=PON - 40 * D, prije=None, prije_od=None: {"stanje": s, "od": od, "prije": prije, "prije_od": prije_od}   # noqa: E731
        nema = {f"{n}|{i}": x("nema") for n in J.NIZOVI for i in (0, 1)}
        with contextlib.closing(J.otvori()) as con:
            for receno, stanja, vrijedi, novo, nestalo in (
                    ([], {"zlato|0": x("naznaka+", PON)}, [], [], []),                                                               # alone it is no more than chance gives
                    ([], {"zlato|0": x("nema", PON, "naznaka+", PON - 21 * D)}, [], [], []),                                         # and it goes without a word
                    ([], {"zlato|0": x("naznaka+"), "euro|1": x("naznaka+", PON, "nema", 0)}, ["zlato|0", "euro|1"], ["zlato|0", "euro|1"], []),
                    ([], {"zlato|0": x("potvrdeno+", PON, "naznaka+", PON - 21 * D)}, ["zlato|0"], ["zlato|0"], []),                 # confirmed: now it is told
                    (["zlato|0", "euro|1"], {"zlato|0": x("naznaka+"), "euro|1": x("nema", PON, "naznaka+", PON - 21 * D)}, [], [], [["zlato|0", PON - 40 * D], ["euro|1", PON - 21 * D]]),
                    (["tehno|0"], {"tehno|0": x("potvrdeno+")}, ["tehno|0"], [], [])):
                self.receno(con, *receno)
                b = N.skupi(con, NOW, DAN, {**nema, **stanja})
                self.assertEqual((sorted(b["vrijedi"]), sorted(b["novo"]), sorted(b["nestalo"])), (sorted(vrijedi), sorted(novo), sorted(nestalo)), (receno, stanja))

    def test_the_week_waits_for_a_ledger_that_cannot_be_read(self):
        """"No result yet" would be written for good, though there is one."""
        self.bez_dnevnika()
        with open(self.ldb, "wb") as f:
            f.write(b"nije baza" * 500)
        with mock.patch("makrosit.collect._get", side_effect=OSError()), contextlib.closing(J.otvori()) as con:
            for _ in range(2):
                with self.assertRaises(sqlite3.DatabaseError):
                    J.tjedan(con, PON + 13 * H)
                con.rollback()
            self.assertEqual(self.q("SELECT COUNT(*) FROM dnevnik"), [(0,)])
            os.remove(self.ldb)
            self.assertRegex(J.tjedan(con, PON + 13 * H), "dnevnik 2026-W52")

    def bez_dnevnika(self):
        self.q("DROP TRIGGER IF EXISTS dnevnik_brisanje")
        self.q("DELETE FROM dnevnik")

    def test_a_sunday_with_a_hole_costs_one_day_and_not_the_week(self):
        """One missing hour of gold on a Sunday, and that week had no diary, links or answers on any later day, without a word in the log."""
        self.bez_dnevnika()
        self.q("DELETE FROM veza")
        self.q("DELETE FROM uzrok WHERE dan=?", DAN)
        self.q("DELETE FROM sat WHERE coin='zlato' AND sat=?", DAN * D + 5 * H)
        with contextlib.closing(J.otvori()) as con:
            self.assertEqual((J.uzroci(con, NOW), J.tjedan(con, NOW + 13 * H)), ("", ""))                                           # Monday: the hour may still come
            J.zatvori(con, NOW + D, self.r)
            J.uzroci(con, NOW + D)
            self.assertRegex(J.tjedan(con, NOW + D), "; nedjelja ima rupu; dnevnik 2026-W52: redaka [0-9]+, sha256 ")
        (b, hr), = self.q("SELECT brojke, hr FROM dnevnik")
        self.assertEqual(json.loads(b)["dana"], 6)
        self.assertRegex(json.loads(hr)[0], "Za razlaganje imamo samo 6 od 7 dana, pa ovaj put ne kažemo što je išlo zajedno s cijenom.$")
        self.assertEqual(self.q("SELECT DISTINCT dan-? FROM veza", DAN), [(0,)])                                                    # the links end with their Sunday

    def test_the_fingerprint_of_a_week_can_be_worked_out_later(self):
        """More rows of the same week come in after it (a coin whose premium was still being read), and more signs in January: the fingerprint covers what stood here then."""
        self.bez_dnevnika()
        kasnije = self.q("SELECT * FROM uzrok WHERE coin='SOL'")
        self.q("DELETE FROM uzrok WHERE coin='SOL'")
        with contextlib.closing(J.otvori()) as con:
            log = J.tjedan(con, PON + 13 * H)
            ((kad, redaka, sha),) = con.execute("SELECT kad, redaka, otisak FROM dnevnik").fetchall()
            self.assertIn(f"redaka {redaka}, sha256 {sha}", log)
            self.assertEqual(redaka, 29 * 7 + 10 + 4 + 4)                                                                            # 29 coins, the links both ways, the answers, the signs
            con.executemany(f"INSERT INTO uzrok VALUES ({','.join('?' * 14)})", [(*x[:-1], PON + 20 * H) for x in kasnije])
            J.upisnik(con, PON + 5 * D)
            con.commit()
            self.assertEqual(N.otisak(con, DAN - 7, DAN, kad), (redaka, sha))
            self.assertEqual(N.otisak(con, DAN - 7, DAN, PON + 6 * D)[0], redaka + 7 + 3)
            con.execute("UPDATE uzrok SET broji='svijet' WHERE coin='BTC' AND dan=?", (DAN,))
            self.assertNotEqual(N.otisak(con, DAN - 7, DAN, kad)[1], sha)

    def test_a_week_that_was_missed_stays_empty(self):
        with mock.patch("makrosit.collect._get", side_effect=OSError()):
            self.prolaz(NOW + 5 * D)                                              # the made-up exchange ends on the 31st
        self.q("INSERT INTO uzrok (coin, dan, v, broji, natrag, ts) VALUES ('BTC', ?, ?, '', 0, 0)", DAN + 14, U.RECEPT)
        with mock.patch("makrosit.collect._get", side_effect=OSError()), contextlib.closing(J.otvori()) as con:
            self.assertRegex(J.tjedan(con, NOW + 14 * D + 13 * H), "^dolar nije pročitan: OSError; dnevnik 2027-W01: redaka [0-9]+, sha256 [0-9a-f]{64}$")
        self.assertEqual(self.q("SELECT tjedan FROM dnevnik ORDER BY 1"), [("2026-W52",), ("2027-W01",)])


# ---------- the links and the register of signs ------------------------------------------------------------------------------------------

def zatvaranja(promjene, od):
    """{day: close} of daily log changes from the day `od` on."""
    out, x = {od - 1: 100.0}, math.log(100)
    for i, v in enumerate(promjene):
        x += v
        out[od + i] = math.exp(x)
    return out


def par(n, sjeme, isti=0.0, sutra=0.0, od=20000):
    """Two series of closes: the second goes with the first the same day (isti) and the day after (sutra), working days and weekends alike."""
    rnd = random.Random(sjeme)
    x = [rnd.gauss(0, .01) for _ in range(n)]
    return zatvaranja(x, od), zatvaranja([isti * x[i] + sutra * (x[i - 1] if i else 0) + rnd.gauss(0, .01) for i in range(n)], od)


class Veze(unittest.TestCase):
    def razina(self, a, b, sutra, m=1):
        return Z.level(Q.veza(*Q.parovi(Q.promjena(a), Q.promjena(b), sutra)), m)

    def test_a_link_is_found_where_it_is_and_only_there(self):
        self.assertEqual([self.razina(*par(400, 1, isti=.8), s, 212) for s in (False, True)], ["potvrdeno", "nema"])
        self.assertEqual([self.razina(*par(400, 2, sutra=.9), s, 212) for s in (False, True)], ["nema", "potvrdeno"])

    def test_where_there_is_no_link_the_answer_is_no_link(self):
        """A hundred pairs that have nothing to do with each other: a hint comes about as often as chance allows (5 of 100 at most, halves that agree make it fewer), a confirmation never."""
        x = [self.razina(*par(200, 1000 + i), i % 2 == 1, 212) for i in range(100)]
        self.assertGreaterEqual(x.count("nema"), 90)
        self.assertEqual(x.count("potvrdeno"), 0)

    def test_working_days(self):
        pon = dt.date(2026, 12, 28).toordinal() - P.NULTI
        self.assertEqual([Q.radni(pon + i) for i in range(-3, 7)], [True, False, False, True, True, True, True, True, False, False])
        px = {pon + i: math.exp(i) for i in range(-3, 5)}
        self.assertEqual({d - pon: round(v, 9) for d, v in Q.promjena(px).items()}, {0: 1, 1: 1, 2: 1, 3: 1, 4: 1})                                          # Friday has no day before it, Monday has Sunday
        sluzbeno = {d: v for d, v in px.items() if Q.radni(d) and d != pon + 1}                                                                          # a holiday on Tuesday
        self.assertEqual({d - pon: round(v, 9) for d, v in Q.promjena(sluzbeno, True).items()}, {0: 3, 2: 2, 3: 1, 4: 1})
        self.assertEqual(Q.promjena({pon: 1.0, pon + 7: 2.0}, True), {})                                                                                 # a hole of a week is no change of a day
        x, y = Q.promjena(sluzbeno, True), Q.promjena(px)
        self.assertEqual(Q.parovi(x, y)[0], [x[pon + i] for i in (0, 2, 3, 4)])
        self.assertEqual([[round(v, 9) for v in z] for z in Q.parovi(x, {d: d - pon for d in y}, True)], [[3, 2, 1], [2, 3, 4]])
        self.assertEqual(Q.parovi(x, {d: d - pon for d in y}, True, od=pon + 3)[1], [4])


class Upisnik(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.con.close)
        self.con.executescript(P.SCHEMA)

    def test_at_most_four_a_month_in_their_order_and_the_count_never_goes_back(self):
        svi = [q["kljuc"] for q in Q.PITANJA]
        self.assertEqual((svi, Q.upisi(self.con, NOW)), (["posudeno_dalje", "posudeno_proslost", "sutra_tehno", "sutra_zlato", "sutra_dolar", "sutra_dionice", "sutra_euro"], svi[:4]))
        self.assertEqual((Q.upisi(self.con, NOW + H), Q.svih(self.con)), ([], Q.PRIJE + 4))
        nova = PON + 4 * D                                                        # 1 January 2027
        self.assertEqual(Q.upisi(self.con, nova - 1), [])
        self.assertEqual(Q.upisi(self.con, nova), svi[4:])
        self.assertEqual(Q.upisi(self.con, nova + 40 * D), [])
        self.assertEqual(self.con.execute("SELECT kljuc, redni, od FROM pitanje ORDER BY redni").fetchall(),
                         [(k, Q.PRIJE + 1 + i, (NOW if i < 4 else nova) // D + 1) for i, k in enumerate(svi)])       # a day counts only from the day after it was written
        self.assertGreaterEqual(Q.PRIJE, 54 + 32)

    def test_a_sign_cannot_be_changed_deleted_or_replaced(self):
        Q.upisi(self.con, NOW)
        prije = self.con.execute("SELECT * FROM pitanje").fetchall()
        for q in ("UPDATE pitanje SET najmanje=0", "UPDATE OR REPLACE pitanje SET kljuc='x' WHERE kljuc='sutra_tehno'", "DELETE FROM pitanje"):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "zapis se ne", msg=q):
                self.con.execute(q)
        self.con.execute("INSERT OR REPLACE INTO pitanje SELECT kljuc, 1, 1, 'x', 'x', 'x', 1, 1, 1, 'x', 7, 1 FROM pitanje")
        self.assertEqual(self.con.execute("SELECT * FROM pitanje").fetchall(), prije)

    def test_the_text_stays_what_it_was_when_it_was_written(self):
        """An old sign is never edited: whoever wants another condition adds another sign, and it starts from nothing."""
        self.assertEqual({q["kljuc"]: Q.otisak(q)[:8] for q in Q.PITANJA}, OTISCI)
        for q in Q.PITANJA:
            k = Q.pomak(Q.otisak(q))
            self.assertEqual((k % 7, 35 <= k <= 182), (0, True))                  # a Monday stays a Monday, and nobody chose by how much
        self.assertNotEqual(Q.otisak(Q.PITANJA[0]), Q.otisak({**Q.PITANJA[0], "najmanje": .04}))
        self.assertGreater(len({Q.pomak(Q.otisak(q)) for q in Q.PITANJA}), 3)

    def odgovor(self, zatv, dan, vrhovi=None, cijela=False):
        return {x[0]: x[1:] for x in Q.odgovori(self.con, dan, zatv, lambda: vrhovi or {}, cijela)}

    def test_only_days_after_the_writing_count(self):
        """A link that was perfect until the sign was written and is gone since then has never been there, and the other way round."""
        Q.upisi(self.con, NOW)
        od = NOW // D + 1
        a, b = par(700, 5, sutra=3.0, od=od - 700)
        c, d = par(500, 6, od=od)
        spoji = lambda x, y: {**x, **{k: v * x[od - 1] / y[od - 1] for k, v in y.items()}}  # noqa: E731
        x = self.odgovor({"tehno": spoji(a, c), "BTC": spoji(b, d)}, od + 499)["sutra_tehno"]
        self.assertEqual((x[0], x[4]), (od + 499, "nema"))
        self.assertLessEqual(x[1], 500 * 5 // 7 + 2)
        c, d = par(500, 7, sutra=3.0, od=od)
        x = self.odgovor({"tehno": spoji(a, c), "BTC": spoji(b, d)}, od + 499)["sutra_tehno"]
        self.assertEqual((x[4], x[7]), ("potvrdeno", "nema"))                     # and its twin, the same series some weeks earlier, finds nothing
        self.assertEqual(x[8], Q.PRIJE + 4)
        self.assertEqual(self.odgovor({"tehno": a, "BTC": b}, od - 1)["sutra_tehno"][4], "premalo")

    @staticmethod
    def coin(n, sjeme, dana=(), vrh=4e-3, poslije=0.0, od=20000):
        """({day: close}, {day: highest premium}) with a large rise on `dana` while the bets pull, after which the price goes on for a week."""
        rnd = random.Random(sjeme)
        r, v = [max(-.012, min(.012, rnd.gauss(0, .01))) for _ in range(n)], {od + i: abs(rnd.gauss(1e-3, 2e-4)) for i in range(n)}
        for i in dana:
            r[i], v[od + i] = .08, vrh
            for k in range(1, 8):
                if i + k < n:
                    r[i + k] += poslije / 7
        return zatvaranja(r, od), v

    @staticmethod
    def dani(n, sjeme, od=100):
        """One day in thirty, whatever happened before it."""
        rnd = random.Random(sjeme)
        return [i for i in range(od, n) if rnd.random() < 1 / 30]

    def test_a_large_rise_that_borrowed_money_pulled(self):
        px, v = self.coin(300, 1, dana=(150, 200, 250))
        self.assertEqual([d - 20000 for d, s in Q._posudeno(px, v).items() if s], [150, 200, 250])
        px, v = self.coin(300, 1, dana=(150, 200), vrh=9e-4)                      # as large, but without the premium
        self.assertEqual([d for d, s in Q._posudeno(px, v).items() if s], [])
        px, v = self.coin(300, 1, dana=(150,))
        del v[20000 + 150]                                                       # a day with too few hours says nothing, neither yes nor no
        self.assertNotIn(20150, Q._posudeno(px, v))
        self.assertEqual(min(Q._posudeno(px, v)), 20000 + 80)                    # eighty changes before it
        a, b = self.coin(300, 1, dana=(150, 200))
        kasnije = {d: x * (1 if d <= 20150 else 7 * (d % 3 + 1)) for d, x in a.items()}
        self.assertEqual({d: s for d, s in Q._posudeno(a, b).items() if d <= 20150}, {d: s for d, s in Q._posudeno(kasnije, b).items() if d <= 20150})        # it knows nothing of later days

    def test_a_sign_that_works_is_found_and_one_that_does_not_is_not(self):
        Q.upisi(self.con, NOW)
        od, n = NOW // D + 1, 900
        for poslije, ocekuj in ((.12, "potvrdeno"), (0.0, "nema")):
            zatv, vrhovi = {}, {}
            for j in range(6):
                zatv[f"C{j}"], vrhovi[f"C{j}"] = self.coin(n, 50 + j, dana=self.dani(n, j), poslije=poslije, od=od - 95)
            x = self.odgovor(zatv, od - 95 + n - 1, vrhovi)["posudeno_dalje"]
            self.assertEqual(x[4], ocekuj, x)
            self.assertNotEqual(x[7], "potvrdeno")
            self.assertGreater(x[1], 100)

    def test_a_sign_that_works_the_other_way_round_is_no_proof_of_it(self):
        """After such a rise the price mostly FALLS: clear, but the opposite of what was written. The summary may not list it among the signs that hold."""
        Q.upisi(self.con, NOW)
        od, n, zatv, vrhovi = NOW // D + 1, 900, {}, {}
        for j in range(6):
            zatv[f"C{j}"], vrhovi[f"C{j}"] = self.coin(n, 50 + j, dana=self.dani(n, j), poslije=-.12, od=od - 95)
        x = self.odgovor(zatv, od - 95 + n - 1, vrhovi)["posudeno_dalje"]
        self.assertLess(x[2], -.3)
        self.assertLess(x[3], -5)
        self.assertEqual(x[4], "suprotno")
        # nothing is expected of the shares, gold and the dollar, and their texts name no way: a link either way is one
        a, b = par(500, 7, sutra=-3.0, od=od)
        x = self.odgovor({"tehno": a, "BTC": b}, od + 499)["sutra_tehno"]
        self.assertEqual((x[2] < -.5, x[4]), (True, "potvrdeno"))
        self.assertEqual({q["kljuc"]: q["smjer"] for q in Q.PITANJA}, {q["kljuc"]: int(q["kljuc"].startswith("posudeno")) for q in Q.PITANJA})
        for q in Q.PITANJA:
            if not q["smjer"]:
                self.assertNotRegex(q["hr"] + q["en"], r"(?i)smjer|gore|dolje|raste|pada|\bway\b|rise|fall|higher|lower")

    def test_the_summary_says_which_signs_hold_and_which_go_the_other_way(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        with mock.patch.dict(os.environ, {"UCENJE_DB": os.path.join(d, "u.db"), "ZAPISNIK_DB": os.path.join(d, "z.db")}):
            with contextlib.closing(J.otvori()) as con, con:
                Q.upisi(con, NOW)
                for k, r, z, razina in (("posudeno_dalje", -.35, -13.5, "suprotno"), ("sutra_tehno", .3, 5.0, "potvrdeno"), ("sutra_zlato", .2, 2.1, "naznaka")):
                    con.execute("INSERT INTO odgovor VALUES (?,1,200,?,?,?,.1,2.5,'nema',248)", (k, r, z, razina))
                con.execute("INSERT INTO odgovor VALUES ('posudeno_proslost',1,4,NULL,NULL,'premalo',NULL,NULL,'premalo',248)")
            x = P.sazetak(NOW)["pitanja"]
        self.assertEqual((x["znakova"], x["suprotno"]), (["sutra_tehno"], ["posudeno_dalje"]))      # gold does no better than the best twin
        # of up and down asked 168 of the pilot's 244 (the others of large falls, of size, of the same day, of turning points) and every sign of the register, once it has its cases
        self.assertEqual((x["svih"], x["smjer"], x["upisano"], x["ceka"], Q.PRIJE - Q.PRIJE_SMJER), (Q.PRIJE + 4, 168 + 3, 4, 1, 36 + 16 + 20 + 4))

    def test_a_week_written_late_knows_nothing_of_the_days_after_it(self):
        """The server stood still from Monday to Thursday: the answer of the Sunday is the one Monday would have given."""
        Q.upisi(self.con, NOW)
        od = NOW // D + 1
        a, b = par(300, 8, sutra=1.0, od=od - 100)
        zatv, vrhovi = {"tehno": a, "zlato": b, "BTC": par(300, 9, od=od - 100)[0]}, {}
        for j in range(3):
            zatv[f"C{j}"], vrhovi[f"C{j}"] = self.coin(300, 50 + j, dana=self.dani(300, j), poslije=.12, od=od - 100)
        ned = od + 100
        self.assertEqual(self.odgovor(zatv, ned, vrhovi), self.odgovor({k: {d: p for d, p in x.items() if d <= ned} for k, x in zatv.items()}, ned, vrhovi))
        self.assertNotEqual(self.odgovor(zatv, ned, vrhovi)["sutra_tehno"][2:4], self.odgovor(zatv, ned + 4, vrhovi)["sutra_tehno"][2:4])

    def test_what_the_sign_did_before_it_was_written_does_not_count(self):
        Q.upisi(self.con, NOW)
        od, n = NOW // D + 1, 900
        zatv, vrhovi = {}, {}
        for j in range(6):                                                       # it always worked, and from the day of writing on there is no such day any more but three
            zatv[f"C{j}"], vrhovi[f"C{j}"] = self.coin(n, 70 + j, dana=[*self.dani(n - 200, j), n - 100 + 10 * j], poslije=.12, od=od - n + 200)
        x = self.odgovor(zatv, od + 199, vrhovi)["posudeno_dalje"]
        znak = [d for c in zatv for d, s in Q._posudeno(zatv[c], vrhovi[c]).items() if s and od <= d <= od + 192]
        self.assertEqual((x[1], x[4]), (len(znak), "premalo"))
        self.assertLess(x[1], 12)

    def test_noise_gives_no_hint_more_often_than_chance(self):
        rnd, k = random.Random(9), 0
        for i in range(60):
            red = [(int(rnd.random() < .08), 0, 8, sum(rnd.random() < .5 for _ in range(8))) for _ in range(500)]
            red = [(a, a and int(rnd.random() < .5), b, yb) for a, _ya, b, yb in red]
            k += Z.level(Q.razlika(red, 7, .05), 212) in ("naznaka", "potvrdeno")
        self.assertLessEqual(k, 6)

    def test_the_past_of_the_other_coins_is_judged_once_and_only_when_it_is_whole(self):
        Q.upisi(self.con, NOW)
        od = NOW // D + 1
        zatv, vrhovi = {}, {}
        for j, c in enumerate(("BTC", "ETH", "A", "B", "C")):
            zatv[c], vrhovi[c] = self.coin(1300, 80 + j, dana=() if j < 2 else self.dani(1300, j), poslije=.12, od=od - 1300)
        self.assertNotIn("posudeno_proslost", self.odgovor(zatv, od, vrhovi))
        x = self.odgovor(zatv, od, vrhovi, cijela=True)["posudeno_proslost"]

        def znak(c):
            return [d for d, s in Q._posudeno(zatv[c], vrhovi[c]).items() if s and d + 7 < od]
        self.assertEqual((x[1], x[4]), (sum(len(znak(c)) for c in "ABC"), "potvrdeno"))
        zatv["ETH"], vrhovi["ETH"] = self.coin(1300, 81, dana=self.dani(1300, 3), od=od - 1300)          # where Ether had it too within a week nothing counts: those days were looked at
        ostaje = sum(all(abs(a - b) > 7 for b in znak("ETH")) for c in "ABC" for a in znak(c))
        self.assertLess(ostaje, x[1] - len(znak("ETH")))
        self.assertEqual(self.odgovor(zatv, od, vrhovi, cijela=True)["posudeno_proslost"][1], ostaje)
        self.con.execute("INSERT INTO odgovor (kljuc, dan) VALUES ('posudeno_proslost', 1)")
        self.assertNotIn("posudeno_proslost", self.odgovor(zatv, od, vrhovi, cijela=True))


# ---------- up or down, only written down ------------------------------------------------------------------------------------------------

def hod(n, sjeme, od=DAN + 1, trend=0.0):
    """{day: close} of n days that end with the day `od` - 1."""
    rnd = random.Random(sjeme)
    return zatvaranja([rnd.gauss(trend, .025) for _ in range(n - 1)], od - n + 1)


class Smjer(Baza):
    def test_the_seven_facts(self):
        g, px = .01, [math.exp(.01 * i) for i in range(400)]                      # up one part in a hundred every day
        x = M.cinjenice(px)
        for a, b in zip(x[:4], (1, 7, 30, 90)):
            self.assertAlmostEqual(a, math.sqrt(b), 9)
        self.assertAlmostEqual(x[4], -math.log(sum(math.exp(-g * i) for i in range(200)) / 200), 9)
        self.assertEqual((round(x[5], 12), round(x[6], 12)), (0, 0))
        self.assertAlmostEqual(M.cinjenice([*px[:-1], px[-2] * .5])[5], math.log(.5), 9)
        self.assertEqual((M.cinjenice(px[:365]), M.cinjenice([1.0] * 400)), (None, None))
        self.assertEqual(M.cinjenice(px[-366:]), x)

    def test_the_frozen_version_stays_frozen(self):
        """Another recipe or other numbers are another version: a new file, a new name in the ledger, a new trial. Whoever sees this fail must not paste new numbers here."""
        brojevi, sha = M.model()
        self.assertEqual(sha[:8], "a133d599")
        x = M.cinjenice([hod(400, 11)[d] for d in sorted(hod(400, 11))])
        self.assertEqual([round(M.sansa(x, brojevi[h]), 6) for h in (1, 7)], ZAMRZNUTO)
        self.assertEqual({k: v[0] for k, v in M.verzije().items()}, {f"ucenje{h}_{n}": v for h in (1, 7) for n, v in
                                                                      (("udio", "udio/1"), ("prosjek200", "prosjek200/1"), ("cijene7", "cijene7/a133d599"), ("sredina", "sredina/a133d599"), ("trziste", "trziste/1"))})
        self.assertEqual(M.SLUCAJEVA, {1: 150, 7: 70})
        self.assertEqual(hashlib.sha256(M.PRAVILO.encode()).hexdigest()[:8], PRAVILO)

    def test_what_each_way_says(self):
        dani = hod(420, 12, trend=.004)
        u = {h: L.udio_rasta(dani, DAN, h) for h in (1, 7)}
        x = {(v.split("/")[0], h): k for _vrsta, v, h, k in M.izjave(dani, DAN, {1: .47})}
        self.assertEqual(set(x), {(n, h) for n in M.NACINI for h in (1, 7)} - {("trziste", 7)})                                                          # odds only where there are any
        for h in (1, 7):
            self.assertEqual(x["udio", h], {"p": u[h], "lo": dani[DAN], "osnova": u[h]})
            self.assertEqual(x["prosjek200", h], {"lo": dani[DAN], "osnova": u[h]})                                                                       # above its average: up, without a chance
            self.assertAlmostEqual(x["sredina", h]["p"], (u[h] + x["cijene7", h]["p"]) / 2, 3)
            self.assertTrue(.2 < x["cijene7", h]["p"] < .8)
        self.assertEqual(x["trziste", 1]["p"], .47)
        dolje = {v.split("/")[0]: k for _vrsta, v, h, k in M.izjave(hod(420, 12, trend=-.004), DAN) if h == 1}["prosjek200"]
        self.assertEqual((set(dolje), dolje["osnova"]), ({"hi", "osnova"}, round(1 - L.udio_rasta(hod(420, 12, trend=-.004), DAN, 1), 4)))
        self.assertEqual({v.split("/")[0] for _k, v, _h, _x in M.izjave({d: p for d, p in dani.items() if d > DAN - 300}, DAN)}, {"udio", "prosjek200"})  # under a year: no seven facts
        self.assertEqual(M.izjave({d: p for d, p in dani.items() if d > DAN - 150}, DAN), [])
        self.assertEqual(M.izjave({d: p for d, p in dani.items() if d != DAN}, DAN), [])                                                                  # without yesterday's close nothing

    def test_it_knows_nothing_of_later_days(self):
        dani = hod(420, 13)
        prvo = M.izjave(dani, DAN)
        rnd = random.Random(1)
        self.assertEqual(M.izjave({**dani, **{DAN + i: rnd.uniform(1, 1000) for i in range(1, 60)}}, DAN), prvo)

    # the mornings, with the real ledger
    def jutro(self, now, zatv=None, do=None):
        with contextlib.closing(J.otvori()) as c, c:
            for coin, x in (zatv or self.zatv).items():
                c.executemany("INSERT OR IGNORE INTO dan VALUES (?,?,?,0)", [(coin, d, p) for d, p in x.items() if (d + 1) * D <= (now if do is None else do)])
        with contextlib.closing(sqlite3.connect(self.ldb)) as c, c:
            c.executescript(L.SCHEMA)
            n = M.zapisi(c, now)
            LJ.ocijeni(c, now, [], {})
        return n

    def test_every_morning_once_unseen_and_judged_by_the_same_closes(self):
        self.zatv = {"BTC": hod(500, 14, DAN + 30), "ETH": hod(500, 15, DAN + 30)}
        with contextlib.closing(J.otvori()) as c, c:
            c.execute("INSERT INTO izgledi VALUES ('ETH|1',?,.44,.43,.45,900)", (PON - 600,))
        self.assertEqual(self.jutro(NOW), 2 * 8 + 1)
        self.assertEqual(self.jutro(NOW + 1800), 0)
        red = self.q("SELECT vrsta, coin, kad, rok, p, lo, hi, osnova, v, vidljivo, izvor_id FROM tvrdnja ORDER BY id", db=self.ldb)
        self.assertEqual({(r[2], r[9]) for r in red}, {(NOW, 0)})                 # nobody saw any of it
        self.assertEqual({r[3] for r in red if r[0].startswith("ucenje1")}, {PON + D})
        self.assertEqual({r[3] for r in red if r[0].startswith("ucenje7")}, {PON + 7 * D})
        self.assertEqual([r[1:5] for r in red if r[0] == "ucenje1_trziste"], [("eth", NOW, PON + D, .44)])
        self.assertEqual({r[5] or r[6] for r in red if r[1] == "btc"}, {self.zatv["BTC"][DAN]})
        for i in range(1, 22):
            if i != 5:                                                           # one morning is missed, and it stays empty
                self.jutro(NOW + i * D)
        self.assertEqual(self.q("SELECT COUNT(*) FROM tvrdnja WHERE rok=? AND vrsta='ucenje1_udio'", PON + 6 * D, db=self.ldb), [(0,)])
        for coin, rok, lo, hi, ishod, tocno in self.q("SELECT coin, rok, lo, hi, ishod, tocno FROM tvrdnja WHERE ocijenjeno IS NOT NULL", db=self.ldb):
            self.assertEqual(ishod, self.zatv[coin.upper()][rok // D - 1])
            self.assertEqual(tocno, int(ishod > lo if lo is not None else ishod < hi))
        s = L.sazetak()
        self.assertEqual([(s[f"ucenje{h}_udio", "", 0]["n"], s[f"ucenje{h}_udio", "", 0]["razdoblja"]) for h in (1, 7)], [(40, 20), (6, 3)])               # two coins, one morning a case
        with contextlib.closing(J.otvori()) as c:
            J.upisnik(c, NOW)
        x = {y["vrsta"]: (y["jutara"], y["treba"], y["jos_dana"], y["do"]) for y in P.sazetak(NOW)["sudovi"]}
        zadnji = P.iso(DAN + 21)                                                  # the day whose close was the last result, of one day and of seven
        self.assertEqual((x["ucenje1_cijene7"], x["ucenje7_cijene7"], P.sazetak(NOW)["prvi_sud_dana"]), ((20, 150, 130, zadnji), (3, 70, 7 * 67, zadnji), 130))
        self.assertNotIn("ucenje1_udio", x)                                       # the champion is not on trial

    def test_a_missed_morning_does_not_make_two_cases_of_one_week(self):
        """Seven days are said every morning and counted every seventh. A coin that missed one morning went on weeks of its own, and the overlapping weeks of the two passed for twice as many."""
        self.zatv = {"BTC": hod(500, 14, DAN + 40), "ETH": hod(500, 15, DAN + 40)}
        for fali in (0, 7, 3):                                                   # the first morning, one that would have been counted, one between them
            for f in (self.db, self.ldb):
                if os.path.exists(f):
                    os.remove(f)
            with contextlib.closing(J.otvori()) as c:
                J.upisnik(c, NOW)
            for i in range(29):
                pravi = P.zatvaranja
                with mock.patch.object(P, "zatvaranja", side_effect=lambda coin, do, i=i: {} if (coin, i) == ("ETH", fali) else pravi(coin, do)):
                    self.assertEqual(self.jutro(NOW + i * D), 8 if i == fali else 16)
            self.jutro(PON + 28 * D + 13 * H)
            sudovi = {x["vrsta"]: x["jutara"] for x in P.sazetak(NOW)["sudovi"]}
            self.assertEqual((sudovi["ucenje7_cijene7"], sudovi["ucenje1_cijene7"]), (4, 28), fali)            # four weeks are four cases, also when Ether is not in one of them
            s = L.sazetak()["ucenje7_cijene7", "", 0]
            self.assertEqual((s["razdoblja"], s["n"]), (4, 8 - (fali != 3)))
            self.assertEqual(M.presudi(P.tvrdnje("ucenje7_cijene7", M.verzije()["ucenje7_cijene7"][0]), 5), None)

    def test_odds_that_are_there_only_on_some_mornings(self):
        """A usable quote on six of ten mornings, each coin on its own: 35 weeks gave 63 "separate" ones."""
        rnd, red = random.Random(8), []
        for i in range(245):
            red += [{"kad": PON + i * D + H, "rok": PON + (i + 7) * D, "coin": c} for c in ("btc", "eth") if rnd.random() < .6]
        rokovi = sorted({r["rok"] for r in L.odvojene(red)})
        self.assertTrue(all(b - a >= 7 * D for a, b in zip(rokovi, rokovi[1:])))
        self.assertTrue(30 <= len(rokovi) <= 35, len(rokovi))

    def test_no_claim_after_noon_and_none_without_yesterday(self):
        self.zatv = {"BTC": hod(500, 14), "ETH": hod(500, 15)}
        self.assertEqual(self.jutro(PON + 12 * H + 60), 0)
        self.assertEqual(self.jutro(PON + D + 600, do=PON), 0)                    # the closes of yesterday did not come
        self.assertEqual(self.jutro(PON + 11 * H), 16)

    def test_the_step_of_the_ledger(self):
        self.zatv = {"BTC": hod(500, 14), "ETH": hod(500, 15)}
        with contextlib.closing(J.otvori()) as c, c:
            for coin, x in self.zatv.items():
                c.executemany("INSERT INTO dan VALUES (?,?,?,0)", [(coin, d, p) for d, p in x.items()])
        env = {k: os.path.join(self.d, k) for k in ("PROJEKTI_DB", "PROGNOZA_DB", "MAKROINF_DB")}
        from makrosit import collect as C
        with mock.patch.dict(os.environ, env), mock.patch.object(C, "DB", os.path.join(self.d, "makro_sit.db")):
            self.assertTrue(LJ.prolaz(NOW, log=self.log.append))
            self.assertIn("ucenje 16", self.log[-1])
            os.remove(self.db)                                                    # without the learning tool the ledger goes on
            self.assertTrue(LJ.prolaz(NOW + D, log=self.log.append), self.log)

    # the trial
    @staticmethod
    def jutra(n, znanje, sjeme, h=1, bez_sanse=False):
        """n mornings of two coins whose price really rises with a chance that somebody who knows `znanje` of it can tell."""
        rnd, out = random.Random(sjeme), []
        for i in range(n):
            q = rnd.uniform(.2, .8)
            for c in ("btc", "eth"):
                raste, p = rnd.random() < q, .5 + znanje * (q - .5)
                gore = not bez_sanse or rnd.random() < p
                out.append({"kad": PON + i * h * D + 60, "rok": PON + (i + 1) * h * D, "coin": c, "p": None if bez_sanse else p, "lo": 1.0 if gore else None, "osnova": .5,
                            "tocno": int(raste) if gore else int(not raste)})
        return out

    def test_the_trial_lets_knowledge_through_and_luck_not(self):
        self.assertIsNone(M.presudi(self.jutra(149, 1, 1), 150))
        x = M.presudi(self.jutra(150, 1, 1), 150)
        self.assertEqual((x["prolazi"], x["jutara"], len(x["skupine"])), (True, 150, 5))
        self.assertTrue(x["donja"] > 0 and x["dobitak"] > x["suparnik"])
        prolazi = 0
        for i in range(20):                                                      # chances that have nothing to do with what came
            red = self.jutra(150, 1, 100 + i)
            drugi = self.jutra(150, 1, 200 + i)
            prolazi += M.presudi([{**a, "p": b["p"]} for a, b in zip(red, drugi)], 150)["prolazi"]
        self.assertLessEqual(prolazi, 1)
        self.assertFalse(M.presudi([{**r, "p": .5} for r in self.jutra(150, 1, 3)], 150)["prolazi"])        # the usual share does not beat itself
        self.assertTrue(M.presudi(self.jutra(400, 1, 5, bez_sanse=True), 400)["prolazi"])
        self.assertFalse(M.presudi(self.jutra(150, 0, 5, bez_sanse=True), 150)["prolazi"])
        self.assertEqual(M.presudi(self.jutra(150, 1, 1) + self.jutra(300, 1, 9)[300:], 150), x)            # the first 150, whatever comes later

    def test_a_version_is_judged_once(self):
        with contextlib.closing(J.otvori()) as c, contextlib.closing(sqlite3.connect(self.ldb)) as z:
            J.upisnik(c, NOW)
            z.executescript(L.SCHEMA)
            for r in self.jutra(150, 1, 1):
                L.upisi(z, "ucenje1_cijene7", r["coin"], r["kad"], "cijene7/a133d599", 0, rok=r["rok"], p=r["p"], lo=1.0, osnova=.5)
                z.execute("UPDATE tvrdnja SET ishod=?, tocno=?, ocijenjeno=rok WHERE id=last_insert_rowid()", (2.0 if r["tocno"] else .5, r["tocno"]))
            z.commit()
            self.assertEqual(J.presude(c, NOW + 151 * D), ["ucenje1_cijene7 prolazi"])
            c.commit()
            self.assertEqual(J.presude(c, NOW + 152 * D), [])
            x = [y for y in P.sazetak(NOW)["sudovi"] if y["vrsta"] == "ucenje1_cijene7"][0]
            self.assertTrue(x["presuda"]["prolazi"])
            for q in ("UPDATE verzija SET presuda='x' WHERE vrsta='ucenje1_cijene7'", "UPDATE verzija SET slucajeva=1", "UPDATE verzija SET pravilo='x'", "DELETE FROM verzija"):
                with self.assertRaises(sqlite3.IntegrityError, msg=q):
                    c.execute(q)
            n = c.execute("SELECT * FROM verzija").fetchall()
            J.upisnik(c, NOW + 200 * D)
            self.assertEqual(c.execute("SELECT * FROM verzija").fetchall(), n)
            self.assertEqual(len(n), 8)
            self.assertIn("The first 150 that have", n[0][4])
            # another version starts from nothing, however many mornings the old one has
            c.execute("INSERT INTO verzija (vrsta, v, kad, slucajeva, pravilo, otisak) VALUES ('ucenje1_cijene7', 'cijene7/novi', 1, 150, 'x', 'x')")
            c.commit()
            self.assertEqual({y["v"]: y["jutara"] for y in P.sazetak(NOW)["sudovi"] if y["vrsta"] == "ucenje1_cijene7"}, {"cijene7/a133d599": 150, "cijene7/novi": 0})

    def test_a_new_version_learns_what_is_there(self):
        """A market in which a day is mostly followed by one the same way."""
        rnd, niz = random.Random(4), []
        for _ in range(2):
            r = [.01]
            for _i in range(1100):
                r.append((1 if r[-1] > 0 else -1) * (1 if rnd.random() < .8 else -1) * abs(rnd.gauss(0, .02)))
            niz.append(zatvaranja(r, 20000))
        m = M.nauci(niz)[1]
        self.assertGreater(m["b"][1], .5)
        dani = niz[0]
        pogodak = [(M.sansa(M.cinjenice([dani[d] for d in range(k - 365, k + 1)]), m) > .5) == (dani[k + 1] > dani[k]) for k in range(20400, 21000)]
        self.assertGreater(sum(pogodak) / len(pogodak), .7)


ZAMRZNUTO, PRAVILO = [0.528272, 0.516513], "4869d7c8"


# ---------- the diary -------------------------------------------------------------------------------------------------------------------------

class Dnevnik(unittest.TestCase):
    ZABRANJENO = re.compile(r"(?i)zbog|jer |uzrok|razlog|kupi|kupuj|prodaj|uloži|savjet|predviđ|će (?:rasti|pasti|porasti|biti)|moglo bi|gore|dolje|leverage|binance|hyperliquid|s&p|nasdaq"
                            r"|because|due to|caused|reason|\bbuy|\bsell|invest|advice|should|will (?:rise|fall|be)|could (?:rise|fall)|might|\bup\b|\bdown\b")

    @staticmethod
    def stanja(**k):
        """What all ten links stand at: three confirmed on the same day; k: the levels (the same day, the day after) of single series."""
        razine = {"tehno": ("potvrdeno+", "nema"), "dionice": ("nema", "nema"), "zlato": ("potvrdeno+", "nema"), "euro": ("nema", "nema"), "dolar": ("potvrdeno-", "nema"), **k}
        return {f"{n}|{i}": {"stanje": v, "od": PON - 60 * D, "prije": None, "prije_od": None} for n, x in razine.items() for i, v in enumerate(x)}

    @classmethod
    def brojke(cls, **k):
        return {"dana": 7, "pomak": -3.14, "udjeli": {"bitcoin": 0.0, "svijet": 22.3, "objava": 2.0, "posudeno": 19.3, "neobjasnjeno": 56.4}, "broji": ["posudeno", "svijet"], "razmak_h": 12, "obicno_h": 10, "prvi": False,
                "prisilno": [None] * 7, "stanja": cls.stanja(), "novo": [], "vrijedi": ["tehno|0", "zlato|0", "dolar|0"], "nestalo": [], "rasponi": [79, 93], "jutara": 21, "presude": [0, 0],
                "sudovi": {"1": [21, 150], "7": [3, 70]}, "pitanja": [4, 212], **k}

    def test_a_week(self):
        hr, en = N.recenice(self.brojke())
        self.assertEqual((len(hr), len(en)), (5, 5))
        self.assertEqual(hr[0], "Bitcoin je u tjednu pao 3,1\u00a0%. Od 100 dijelova kretanja 22 su išla zajedno s američkim dionicama i zlatom. Dio kretanja dogodio se u satima u kojima je razmak između "
                                "cijene oklada s posuđenim novcem i obične cijene bio neobičan. Takvih je sati bilo 12 od 168; u običnom tjednu takvih je oko 10. Zašto se cijena micala, naša mjerila ne kažu.")
        self.assertEqual(en[0], "Over the week Bitcoin fell 3.1%. Of 100 parts of the movement 22 went together with US shares and gold. A part of the movement came in hours in which the gap between the "
                                "price of the bets with borrowed money and the plain price was unusual. There were 12 such hours of 168; a usual week has about 10. Why the price moved, our measures do not say.")
        self.assertNotIn("19", hr[0] + en[0])                                     # the share of borrowed money is never told
        self.assertEqual(hr[1], "Inače istog dana zajedno s Bitcoinom idu tehnološke dionice, zlato i dolar (u suprotnom smjeru). Dan poslije te veze više nema. Ovaj tjedan ništa novo.")
        self.assertEqual(N.recenice(self.brojke(novo=["zlato|0", "euro|1"], stanja=self.stanja(tehno=("nema", "nema"), dolar=("nema", "nema"), euro=("nema", "potvrdeno+"))))[0][1],
                         "Inače istog dana zajedno s Bitcoinom ide zlato. Dan poslije veza se vidi za: euro. Novo ovaj tjedan: zlato i euro dan poslije.")
        self.assertEqual([x[1].split("gone. ")[-1].split("nema. ")[-1] for x in N.recenice(self.brojke(prvi=True, novo=["zlato|0"]))],                        # nothing can be new where there is nothing before
                         ["Ovo je prvi dnevnik, pa ga nemamo s čime usporediti.", "This is the first diary, so there is nothing to compare it with yet."])
        self.assertEqual((hr[2], en[2]), ("Ovaj tjedan ništa.", "Nothing this week."))
        self.assertEqual(en[3], "Of 93 ranges for seven days the price ended inside 79. The estimate of the next day, which nobody sees, has a result for 21 mornings. Whether it is better than guessing "
                                "we will say only after 150.")
        self.assertIn("treba 150 jutara, nedostaje ih još 129. Za sedam dana treba 70 tjedana, nedostaje ih još 67.", hr[4])
        self.assertTrue(hr[4].endswith("ih još 67.") and en[4].endswith("67 are missing."), hr[4])      # 29.12.: "4 signs, 212 ever looked at" stood under the page's own count of the other ones, 168

    def test_a_week_beside_the_links_of_the_same_page(self):
        """29.12. (a review): "it did not go together with US shares and gold" stood under "on the same day all 5 go together with Bitcoin". A week without them is the exception, where the
        links say so; where they do not, nothing is said of what is usual."""
        bez = {"bitcoin": 0.0, "svijet": .4, "objava": 0.0, "posudeno": 0.0, "neobjasnjeno": 99.6}
        for k, ipak in (({}, True), ({"tehno": ("nema", "nema"), "dionice": ("potvrdeno+", "nema")}, True), ({"zlato": ("nema", "nema")}, False), ({"tehno": ("nema", "nema")}, False),
                        ({"tehno": ("naznaka+", "nema")}, False)):
            hr, en = N.recenice(self.brojke(udjeli=bez, broji=["svijet"], stanja=self.stanja(**k)))
            self.assertIn(f"Taj tjedan nije išao zajedno s američkim dionicama i zlatom{', iako inače ide' * ipak}. ", hr[0])
            self.assertIn(f"That week it did not go together with US shares and gold{', although it usually does' * ipak}. ", en[0])

    def test_the_unseen_estimate_is_compared_with_guessing_only_by_its_verdict(self):
        """"3 od 3 načina zasad su bolja od uobičajenog udjela" stood in four real diaries in a row, the first after six mornings, and with a coin in place of the market in 21 of 100."""
        for j in (1, 2, 6, 27, 149):
            hr, en = N.recenice(self.brojke(jutara=j))
            self.assertRegex(hr[3], rf"ima ishod za {j} jut(?:ro|ra|ara)\. Je li bolja od pogađanja, reći ćemo tek nakon 150\.$")
            self.assertRegex(en[3], rf"has a result for {j} mornings?\. Whether it is better than guessing we will say only after 150\.$")
            self.assertNotRegex(hr[3] + en[3], "(?i)bolj[ie] od uobičajen|su bolja|zasad|did better|so far")
        for (prosli, svi), hr, en in (((0, 3), "presuđeno 3, prošlo 0", "3 judged, 0 passed"), ((1, 4), "presuđeno 4, prošlo 1", "4 judged, 1 passed")):
            x = N.recenice(self.brojke(jutara=153, presude=[prosli, svi]))
            self.assertTrue(x[0][3].endswith(f"ima ishod za 153 jutra. Načini procjene: {hr}.") and x[1][3].endswith(f"a result for 153 mornings. Ways of guessing: {en}."), x)

    def test_a_hint_is_told_as_a_hint_and_a_lone_one_not_at_all(self):
        """Five hints once gave the sentence of five confirmed links, and one hint of ten checks was told as a link with the next day; what a diary says cannot be taken back."""
        nista = dict.fromkeys(("tehno", "dionice", "zlato", "euro", "dolar"), ("nema", "nema"))
        for k, hr, en in (
                (dict.fromkeys(nista, ("naznaka+", "nema")), "Zasad nijedna veza nije potvrđena. Samo naznaka, od 10 provjerenih veza: tehnološke dionice, velike američke dionice, zlato, euro i dolar. Ovaj",
                 "So far no link is confirmed. Only a hint, of 10 links checked: technology shares, large US shares, gold, the euro and the dollar. Nothing"),
                ({"euro": ("naznaka+", "naznaka-")}, "Inače istog dana zajedno s Bitcoinom idu tehnološke dionice, zlato i dolar (u suprotnom smjeru). Dan poslije nijedna veza nije potvrđena. Samo naznaka, od 10 provjerenih "
                 "veza: euro i euro (u suprotnom smjeru) dan poslije. Ovaj", "The day after, no link is confirmed. Only a hint, of 10 links checked: the euro and the euro (the opposite way) the day after. Nothing"),
                ({"euro": ("nema", "naznaka+")}, "zlato i dolar (u suprotnom smjeru). Dan poslije te veze više nema. Ovaj", "gold and the dollar (the opposite way) move together with Bitcoin on the same day. The day after, that link is gone. "
                 "Nothing"), ({**nista, "zlato": ("naznaka+", "nema")}, "Zasad nijedna veza nije dovoljno čvrsta da bismo je spomenuli.", "So far no link is firm enough to mention.")):
            x = N.recenice(self.brojke(stanja=self.stanja(**k)))
            self.assertIn(hr, x[0][1])
            self.assertIn(en, x[1][1])

    def test_a_day_after_that_is_not_known_is_not_called_empty(self):
        for k, hr, en in ((5, "Za dan poslije još nemamo dovoljno podataka.", "For the day after we do not have enough data yet."),
                          (2, "Dan poslije te veze nema kod 3 od 5, za ostale još nemamo dovoljno podataka.", "The day after, that link is gone for 3 of 5, for the others we do not have enough data yet."),
                          (0, "Dan poslije te veze više nema.", "The day after, that link is gone.")):
            st = self.stanja()
            for n in ("tehno", "dionice", "zlato", "euro", "dolar")[:k]:
                st[f"{n}|1"]["stanje"] = "premalo"
            x = N.recenice(self.brojke(stanja=st))
            self.assertTrue(hr + " Ovaj" in x[0][1] and en + " Nothing" in x[1][1] and ("više nema" in x[0][1]) is (not k), x)

    def test_every_week_the_same_five_parts_and_never_a_cause_a_direction_or_advice(self):
        n, nista = 0, ("nema", "nema")
        for pomak in (-13.9, -.01, None, .04, 5):
            for svijet in (None, -8, .3, 1, 2, 21, 97, 130):
                for objava in (None, 0, 1, 2, 5, 21):
                    for k in ({}, {"stanja": self.stanja(tehno=nista, zlato=nista, dolar=nista)}, {"novo": ["zlato|0"]}, {"nestalo": [["euro|1", PON - 30 * D]]},
                              {"stanja": self.stanja(zlato=nista, euro=("nema", "potvrdeno+")), "rasponi": [0, 0], "jutara": 0},
                              {"stanja": self.stanja(zlato=("naznaka+", "premalo"), euro=("nema", "naznaka-")), "rasponi": [1, 1], "jutara": 1, "pitanja": [1, 209]},
                              {"stanja": self.stanja(zlato=("premalo", "premalo")), "sudovi": {"1": [150, 150], "7": [71, 70]}, "presude": [1, 3], "pitanja": [7, 215]},
                              {"oklade": 29, "prvi": True}, {"oklade": -3, "obicno_h": None}, {"dana": 3}):
                        k = dict(k)
                        oklade = k.pop("oklade", None)
                        b = self.brojke(pomak=pomak, udjeli={"svijet": svijet or 0, "objava": objava or 0, "posudeno": oklade or 0},
                                        broji=[x for x, v in (("svijet", svijet), ("objava", objava), ("posudeno", oklade)) if v is not None], **k)
                        for x in N.recenice(b):
                            self.assertEqual(len(x), 5)
                            for r in x:
                                self.assertTrue(r.endswith(".") and r[0].isupper() and "  " not in r and "None" not in r and "{" not in r, r)
                                self.assertNotRegex(r, self.ZABRANJENO)
                                n += 1
        self.assertGreater(n, 10_000)

    def test_a_part_that_does_not_count_is_not_told(self):
        hr, en = N.recenice(self.brojke(broji=[]))
        self.assertEqual(hr[0], "Bitcoin je u tjednu pao 3,1\u00a0%. Naša mjerila to ne objašnjavaju. Razmak između cijene oklada s posuđenim novcem i obične cijene bio je neobičan u 12 od 168 sati; "
                                "u običnom tjednu takvih je oko 10.")
        self.assertEqual(en[0], "Over the week Bitcoin fell 3.1%. Our measures do not explain it. The gap between the price of the bets with borrowed money and the plain price was unusual in 12 of 168 "
                                "hours; a usual week has about 10.")
        self.assertIn("Udio sati oko velikih američkih objava: 2 od 100.", N.recenice(self.brojke(broji=["objava"]))[0][0])

    def test_when_the_bets_count_the_week_is_not_called_unexplained(self):
        """The week to 27 December 2026: "our measures do not explain it", while the bets, which counted, held 29 of 100 of it. Nor is it called explained: "the rest" would say that of those 29."""
        b = {"udjeli": {"svijet": -12.5, "objava": 0.0, "posudeno": 29.0, "neobjasnjeno": 83.5}, "broji": ["posudeno", "svijet"], "razmak_h": 3}
        hr, en = N.recenice(self.brojke(**b))
        self.assertNotIn("Naša mjerila to ne", hr[0])
        self.assertTrue("Dio kretanja dogodio se u satima" in hr[0] and hr[0].endswith("bilo 3 od 168; u običnom tjednu takvih je oko 10. Zašto se cijena micala, naša mjerila ne kažu."), hr[0])
        for svijet in (-12.5, 41, 97):                                           # also when shares and gold hold a part of it, or nearly all
            self.assertNotRegex(" ".join(x[0] for x in N.recenice(self.brojke(broji=["svijet"], udjeli={"svijet": svijet}))), "(?i)ostal|the rest|rest of")
        self.assertNotRegex(hr[0] + en[0], "29|dalje|farther|ispred|ahead|(?i:ostal|the rest)")       # no share, and an unusual gap can be a small one: in the week to 12 July the two prices were nearer than usual
        b["udjeli"]["posudeno"] = -4.0                                           # they pulled against the week: nothing of it came in their hours
        self.assertIn("Naša mjerila to ne objašnjavaju. Razmak", N.recenice(self.brojke(**b))[0][0])

    def test_a_usual_week_is_said_only_when_it_is_known(self):
        for x, i in ((N.recenice(self.brojke(obicno_h=None, **k))[i][0], i) for k in ({}, {"broji": []}) for i in (0, 1)):
            self.assertNotIn(("običnom tjednu", "usual week")[i], x)
            self.assertRegex(x, r"12 (?:od|such hours of|of) 168")

    def test_a_week_that_is_not_whole_says_so_and_gives_no_share(self):
        """From two of seven days it once said: "did not go together with shares and gold"."""
        for n in (0, 2, 6):
            hr, en = N.recenice(self.brojke(dana=n))
            self.assertEqual(hr[0], f"Bitcoin je u tjednu pao 3,1\u00a0%. Za razlaganje imamo samo {n} od 7 dana, pa ovaj put ne kažemo što je išlo zajedno s cijenom.")
            self.assertEqual(en[0], f"Over the week Bitcoin fell 3.1%. Only {n} of 7 days can be taken apart, so this time we do not say what went together with the price.")

    def test_a_link_that_is_gone_is_said_with_its_first_day(self):
        hr, en = N.recenice(self.brojke(nestalo=[["euro|1", PON - 30 * D]]))
        self.assertEqual((hr[2], en[2]), ("Naznaka od 28.11. više se ne vidi: euro i Bitcoin.", "The hint from 28 Nov is no longer there: the euro and Bitcoin."))


# ---------- what a page will read, and who may read it ----------------------------------------------------------------------------------------

class Citanje(Baza):
    def svi(self):
        return P.dan("BTC", "2026-12-04"), P.mjeseci("BTC"), P.veze(), P.sljedeca_odluka(NOW)[0], P.sazetak(NOW), P.zatvaranja("BTC", DAN), P.trziste_kaze("BTC", DAN, 1)

    def test_nothing_is_there_yet_or_something_is_broken(self):
        prazno = (None, [], [], None, {}, {}, {})
        self.assertEqual(self.svi(), prazno)
        self.assertFalse(os.path.exists(self.db))                                 # a reader never makes a file
        with open(self.db, "wb") as f:
            f.write(b"nije baza" * 500)
        self.assertEqual(self.svi(), prazno)
        os.remove(self.db)
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE sat (x)")
        self.assertEqual(self.svi(), prazno)
        with mock.patch.object(P.sqlite3, "connect", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(self.svi(), prazno)

    def test_an_empty_database_says_what_is_missing(self):
        J.otvori().close()
        self.assertEqual(self.svi()[:4], (None, [], [], None))
        s = P.sazetak(NOW)
        self.assertEqual((s["sati"], s["coini"], s["pitanja"], s["sudovi"], s["prvi_sud_dana"], s["dnevnika"]),
                         ({"od": None, "ima": 0, "rupa": 0}, {}, {"upisano": 0, "svih": None, "smjer": None, "ceka": 0, "znakova": [], "suprotno": []}, [], None, 0))
        self.assertFalse(s["proslost"])
        for d in ("2026-13-44", "", None, 5):
            self.assertIsNone(P.dan("BTC", d))

    def test_a_ledger_that_is_being_written_is_not_an_empty_one(self):
        """A visitor waits for it once and not for each of eight ways (it was up to 30 seconds each), and then "0 of 150" is not said."""
        with contextlib.closing(J.otvori()) as c:
            J.upisnik(c, NOW)
        x = P.sazetak(NOW)["sudovi"]
        self.assertEqual({(y["jutara"], y["do"]) for y in x}, {(0, P.iso(PON // D))})                # no ledger: no result yet, and it stands so since the ways were written down
        with contextlib.closing(sqlite3.connect(self.ldb, isolation_level=None)) as z:
            z.executescript(L.SCHEMA)
            self.assertEqual(P.sazetak(NOW)["sudovi"], x)
            z.execute("BEGIN EXCLUSIVE")
            with mock.patch.object(P, "CEKAJ_S", .3):
                t = time.monotonic()
                s = P.sazetak(NOW)
                self.assertLess(time.monotonic() - t, 1.5)
            self.assertEqual((s["sudovi"], s["prvi_sud_dana"], s["pitanja"]["upisano"]), (None, None, 4))           # all else is said
            with self.assertRaises(sqlite3.OperationalError):
                P.tvrdnje("ucenje1_cijene7", "x", .1)
            z.execute("ROLLBACK")
        self.assertLessEqual(P.CEKAJ_S, 2)
        with contextlib.closing(sqlite3.connect(self.db, isolation_level=None)) as c:
            self.assertFalse(P.necitljivo())
            c.execute("BEGIN EXCLUSIVE")
            with mock.patch.object(P, "CEKAJ_S", .3):
                self.assertTrue(P.necitljivo())
            c.execute("ROLLBACK")

    def test_the_points_are_those_of_the_day_a_reader_knows(self):
        """4 December 2026: 13.9 per cent, not the 15 of the logarithm."""
        with contextlib.closing(J.otvori()) as c, c:
            d, k = dt.date(2026, 12, 4).toordinal() - P.NULTI, math.log(1 - .139)
            c.execute("INSERT INTO uzrok VALUES ('BTC',?,1,?,NULL,?,?,?,?,3,12.5,'svijet',1,0)", (d, k, .2 * k, .06 * k, -.01 * k, .75 * k))
        x = P.dan("BTC", "2026-12-04")
        self.assertAlmostEqual(x["pomak"], -13.9, 9)
        self.assertEqual([(a, round(b, 2)) for a, b in x["dijelovi"]], [("svijet", -2.78), ("neobjasnjeno", -11.12)])
        self.assertAlmostEqual(x["izmjereno"]["posudeno"], .139, 9)               # it pulled the other way, and stays as it was measured
        self.assertEqual((x["prisilno"], x["razmak_h"], x["natrag"]), (12.5, 3, True))


class Odvojeno(unittest.TestCase):
    """Nothing that trades, scores tokens or notifies reads any of this; of the pages two: "Naučeno", and the first screen, which reads a single function."""

    def test_the_repository(self):
        citac = re.compile(r"\b(?:from|import) ucenje\b|ucenje\.db|UCENJE_DB|ucenje/posao\.py|\bucenje\.(?:podaci|posao|burza|uzrok|smjer|pitanja|dnevnik)\b")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                p = os.path.relpath(os.path.join(d, f), ROOT)
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml", ".js")) and not p.startswith(("ucenje/", "tests/")):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(p)
        # the schedule, the list of what the critic may not open, the ledger (who reads that is in its own test); 29.12.: the first screen of the new look, which the owner alone sees, and "Naučeno" of it (only run_ui.py reads that page)
        self.assertEqual(tko, {"run_sched.py", "critic/deep.py", "zapisnik/posao.py", "ui/danas.py", "ui/nauceno.py"})
        with open(os.path.join(ROOT, "ui", "danas.py"), encoding="utf-8") as f:                                 # the market's own odds, no claim of ours: nothing of what is being learned
            self.assertEqual([x.strip() for x in f if re.search(r"\b(?:import|from) ucenje|ucenje\.db|UCENJE_DB", x)], ["from ucenje.podaci import sljedeca_odluka"])

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("ucenje.db", deep.DENY_DBS)

    def test_one_network_one_writer_nothing_taken_back(self):
        for f in sorted(x for x in os.listdir(os.path.join(ROOT, "ucenje")) if x.endswith(".py")):
            with open(os.path.join(ROOT, "ucenje", f), encoding="utf-8") as x:
                s = x.read()
            self.assertNotRegex(s, r"(?i)import (?:urllib|requests|http|numpy)|binance|bybit|\bokx\b|deribit|coinbase|kraken|llama|coingecko|openai|anthropic|s&p|nasdaq", f)
            self.assertNotRegex(s, r"\bDELETE FROM\b|\bDROP\b", f)
            if f != "burza.py":
                self.assertNotRegex(s, r"https?://|\.ask\(", f)
            if f not in ("posao.py", "pitanja.py", "dnevnik.py", "podaci.py"):
                self.assertNotRegex(s, r"\b(?:INSERT|UPDATE)\b", f)
            if f == "posao.py":                                                   # what is replaced is worked out again from what stays; a claim, a sign and a verdict are not
                self.assertEqual(set(re.findall(r"REPLACE INTO (\w+)", s)), {"mjesec", "kontrola", "veza"})
                self.assertEqual(re.findall(r"UPDATE (uzrok|verzija|sat|dan|izgledi|pitanje|odgovor|dnevnik) SET (\w+)", s), [("uzrok", "prisilno"), ("verzija", "presuda")])

    def test_the_schedule(self):
        self.assertEqual([e for e in run_sched.VAL2 if e[0] == "ucenje"], [("ucenje", run_sched.every, (["ucenje/posao.py", "prolaz"], 30.0, True), "ucenje/posao.py")])
        self.assertIn("\n  ucenje  ucenje/posao.py prolaz     every 30 min", run_sched.__doc__)
        from ops import skupine
        self.assertEqual(skupine.grupa(skupine.ime(["python3", "ucenje/posao.py", "prolaz"])), "makro")

    def test_the_command(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        env = {**{k: v for k, v in os.environ.items() if not k.endswith("_DB")}, "DATA_DIR": d, "PYTHONDONTWRITEBYTECODE": "1", "IZVORI_UGASI": "hyperliquid"}
        for cmd in ("prolaz", "stanje"):
            r = subprocess.run([sys.executable, os.path.join(ROOT, "ucenje", "posao.py"), cmd], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual((r.stdout, os.listdir(d)), ("{}\n", []))                 # the exchange is switched off for the whole app: no request, no file

    def test_the_dates_of_the_releases(self):
        with open(J.OBJAVE, encoding="utf-8") as f:
            o = json.load(f)
        with open(os.path.join(ROOT, "makrosit", "kalendar.json"), encoding="utf-8") as f:
            k = json.load(f)
        self.assertEqual({(x["vrsta"], x["dan"], x["sat"], x["zona"]) for x in k["datumi"]} - {(v, d, o["sat"][v], o["zona"]) for v, dani in o["datumi"].items() for d in dani}, set(),
                         "whoever adds dates to makrosit/kalendar.json adds them to ucenje/objave.json too")
        for v, dani in o["datumi"].items():
            self.assertEqual(dani, sorted(set(dani)), v)
            self.assertTrue(all(Q.radni(dt.date.fromisoformat(d).toordinal() - P.NULTI) for d in dani), v)
            self.assertGreaterEqual(max(dani), "2027-11", v)
        sati = J.objave()
        for t in ("2026-07-14T12", "2026-07-14T13", "2026-12-04T13", "2026-12-04T14", "2027-01-27T19", "2027-01-27T20", "2026-07-29T18"):      # 8:30 and 14:00 in New York, summer and winter
            self.assertIn(int(dt.datetime.fromisoformat(t + ":00:00+00:00").timestamp()), sati, t)
        self.assertNotIn(int(dt.datetime(2026, 12, 4, 12, tzinfo=dt.timezone.utc).timestamp()), sati)

    def test_the_dollar(self):
        with self.assertRaisesRegex(ValueError, "nije ta datoteka"):
            B.dolar(lambda url: b"")                                              # seen on 28.12.: the first answer was empty
        x = B.dolar(lambda url: Dani.dolar())
        self.assertTrue(all(Q.radni(d) and v > 0 for d, v in x.items()))
        self.assertGreater(len(x), 250)


# the signs as they stood on 29.12.2026., before the first look of the server entered them
OTISCI = {"posudeno_dalje": "b0726d8e", "posudeno_proslost": "9d7f957c", "sutra_tehno": "5df0e50c", "sutra_zlato": "55c58b5f", "sutra_dolar": "2e1b5960", "sutra_dionice": "d5dc1e19",
          "sutra_euro": "922ded9e"}


def time_day(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()


if __name__ == "__main__":
    unittest.main()
