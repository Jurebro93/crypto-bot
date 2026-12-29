"""How far a price may go (28.12., prognoza/ and ui/prognozastr.py): the recipe, the backward measurement, the signs of direction, the ledger with its
automatic stop, and the words. Offline: made-up prices, the clock is passed in."""
import contextlib
import datetime as dt
import json
import math
import os
import random
import re
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
import run_ui  # noqa: E402
from league import roles  # noqa: E402
from prognoza import mjera as M, podaci as P, posao as J, raspon as R  # noqa: E402
from projekti import kretanje as KR, podaci as PP, serija  # noqa: E402
from scripts import seed_prognoza as SG  # noqa: E402
from tests.test_bez_izvora_offline import nalazi  # noqa: E402
from ui import i18n, prognozastr as S, trziste, zakljucci as Z  # noqa: E402

D = 86400
NOW = 1798439400                       # 28 December 2026, 07:30 in Zagreb
DAN = NOW // D - 1                     # the last finished UTC day, 27 December
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
IDS = ["btc", "eth", *(f"c{i}" for i in range(10))]


def nizovi(ids=IDS, dana=420, seme=3, **kw):
    return {i: list(zip(range(DAN - dana + 1, DAN + 1), x)) for i, x in SG.hod(ids, dana, seme, **kw).items()}


def tekst(h):
    h = re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&#x27;", "'").replace("\u00a0", " ").strip()


# ---------- the recipe ------------------------------------------------------------------------------------------------------

class Recept(unittest.TestCase):
    def test_against_a_plain_recount(self):
        """Every day recomputed from the definition alone, with a wild day and a hole of three days in the prices."""
        rnd = random.Random(1)
        niz, px = [], 5.0
        for d in range(520):
            px *= math.exp(rnd.gauss(0, .04) + (1.2 if d == 200 else 0))
            if d not in (300, 301, 302):
                niz.append((d, px))
        S_, L_ = R.velicine(niz)
        x = [abs(math.log(b[1] / a[1])) / math.sqrt(b[0] - a[0]) for a, b in zip(niz, niz[1:])]
        kv = []
        for i, v in enumerate(x):
            prije = x[max(0, i - 90):i]
            kv.append(min(v, 5 * statistics.median(prije)) ** 2 if len(prije) >= 10 else v * v)
        for j in range(len(niz)):
            if j < 60:
                self.assertIsNone(S_[j])
                continue
            w = [.94 ** (j - 1 - i) for i in range(j)]
            self.assertAlmostEqual(S_[j], sum(a * b for a, b in zip(w, kv)) / sum(w), 12)
            self.assertAlmostEqual(L_[j], sum(kv[max(0, j - 365):j]) / min(j, 365), 12)
        self.assertLess(R.velicina(S_[202], L_[202], .5), .1)                  # the jump of 230 % counts as one of five usual days
        self.assertGreater(max(x), 1.1)

    def test_the_range_is_the_same_on_both_sides_and_grows_with_time(self):
        a, b = R.granice(100, .0016, .0009, 7, .5, 1.3)
        self.assertAlmostEqual(a * b, 100 * 100)
        self.assertAlmostEqual(math.log(b / 100), 1.3 * math.sqrt(.00125) * math.sqrt(7))
        self.assertGreater(R.granice(100, .0016, .0009, 30, .5, 1.3)[1], b)

    def test_too_short_and_still_prices(self):
        self.assertEqual(R.velicine([]), ([], []))
        self.assertEqual([x for x in R.velicine([(d, 1.0 + d % 3) for d in range(60)])[0] if x], [])
        S_, L_ = R.velicine([(d, 2.0) for d in range(80)])                     # a price that stands still breaks nothing
        a, b = R.granice(2.0, S_[-1], L_[-1], 7, .5, 1.3)
        self.assertTrue(0 < a < 2.0 < b < 2.001)


# ---------- the measurement -----------------------------------------------------------------------------------------------

class Mjerenje(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n = nizovi()
        cls.m, cls.red = M.mjeri(cls.n, {i: 100 - j for j, i in enumerate(cls.n)})

    def test_the_rows_say_what_the_prices_say(self):
        px = {i: dict(x) for i, x in self.n.items()}
        po = {h: [] for h in R.H}
        for d, i, h, p, lo, hi, kraj, unutar, putem in self.red:
            self.assertEqual((p, kraj), (px[i][d], px[i][d + h]))
            self.assertEqual(unutar, lo <= kraj <= hi)
            self.assertEqual(putem, any(not lo <= px[i][x] <= hi for x in range(d + 1, d + h + 1)))
            self.assertTrue(DAN - 182 < d + h <= DAN)
            po[h].append(unutar)
        for h in R.H:
            self.assertEqual(len(po[h]), len(self.n) * 182)
            self.assertAlmostEqual(self.m["raspon"][h]["zadnjih"], 100 * sum(po[h]) / len(po[h]), 1)

    def test_a_judged_range_knows_nothing_of_what_came_later(self):
        """Without the last 70 days every range that is still judged is the same to the last digit, and so are the numbers of that day."""
        kraj = DAN - 70
        kratko = {i: [x for x in niz if x[0] <= kraj] for i, niz in self.n.items()}
        for h in R.H:
            dugi, _b = M._hodaj(M._parovi(self.n, {i: R.velicine(x) for i, x in self.n.items()}, h), h, DAN)
            kratki, broj = M._hodaj(M._parovi(kratko, {i: R.velicine(x) for i, x in kratko.items()}, h), h, kraj)
            a, b = ({(p[0], p[1]): w for p, w in x} for x in (dugi, kratki))
            self.assertEqual(b, {k: w for k, w in a.items() if k[0] + h <= kraj})
            self.assertGreater(len(b), 1000)
            d, i, _y, _m, S_, L_ = next(p for p, _w in dugi if p[0] == kraj)[:6]       # the next range uses exactly the numbers known on that day
            self.assertEqual(a[d, i], broj[1] * R.velicina(S_, L_, broj[0]))

    def test_the_share_on_prices_we_made(self):
        self.assertTrue(72 <= self.m["raspon"][7]["unutar"] <= 88, self.m["raspon"][7])
        self.assertEqual(set(self.m["brojevi"]), {7, 30})
        r = self.m["raspon"][7]
        self.assertEqual((r["razdoblja"], r["do"]), ((r["do"] - r["od"]) // 7 + 1, DAN - 7))
        self.assertEqual(r["od"], DAN - (DAN - (DAN - 419 + 60) - 0) // 7 * 7 + 70)      # 60 days to see how it moves, then results of 60 days, on a day of learning

    def test_the_numbers_are_fitted_as_written(self):
        # ten results of one size: q is the eighth; k with the smaller loss wins, the loss is width and ten times what stuck out
        liste = {k: [sorted((y / v, y, v) for y in range(1, 11)), 10 * v] for k, v in ((0, 1.0), (.5, 2.0))}
        self.assertEqual(M._uklopi(liste), (0, 8.0))                                       # the same ranges: the first of the grid stays
        a = [(1.0, 1.0, 1.0)] * 8 + [(3.0, 3.0, 1.0)] * 2                                 # loss 2*1*10 + 10*(2+2) = 60
        b = [(1.0, 1.0, 1.0)] * 8 + [(2.0, 2.0, 1.0)] * 2                                 # loss 2*1*10 + 10*(1+1) = 40
        self.assertEqual(M._uklopi({0: [a, 10.0], .25: [b, 10.0]}), (.25, 1.0))

    def test_halves_groups_and_the_way(self):
        par = lambda d, i, y, m: ((d, i, y, m, 0, 0, 1.0, 1.0), 1.0)   # noqa: E731
        sud = [par(100, "btc", .5, 2), par(100, "eth", 2, 2), par(107, "btc", .5, .6), par(120, "x", .5, .5)]
        s = M._sazetak(sud, 7, 400, {"btc", "eth"})
        self.assertEqual((s["n"], s["razdoblja"], s["unutar"], s["putem"], s["polovice"]), (4, 3, 75.0, 50.0, [66.7, 100.0]))
        self.assertEqual([s["skupine"][k]["unutar"] for k in ("btc", "eth", "najveci", "ostali")], [100.0, 0.0, 66.7, 100.0])
        self.assertEqual(s["coini"], {})                                                  # a share from two ranges would say nothing about a coin
        self.assertAlmostEqual(s["skupine"]["btc"]["sirina"], math.sqrt(7), 4)
        self.assertIsNone(s["zadnjih"])                                                   # nothing ended in the last half-year

    def test_young_coins_join_and_too_little_is_nothing(self):
        n = {**self.n, "mlad": self.n["c3"][-68:]}
        m, red = M.mjeri(n)
        self.assertEqual({d for d, i, h, *_ in red if i == "mlad" and h == 7}, set(range(DAN - 7, DAN - 6)))
        self.assertNotIn("mlad", m["raspon"][7]["coini"])                                 # one week alone is no share
        self.assertEqual(set(m["raspon"][7]["coini"]), set(self.n))
        self.assertEqual(M.mjeri({i: x[-100:] for i, x in self.n.items()}), (None, []))

    def test_two_years_of_31_coins_in_seconds(self):
        n = nizovi([f"c{i}" for i in range(30)] + ["btc"], 730)
        t = time.process_time()
        m, _r = M.mjeri(n)
        self.assertLess(time.process_time() - t, 20)                                       # about 1.5 on the machine it was written on
        self.assertGreater(m["raspon"][7]["razdoblja"], 80)
        self.assertLess(len(json.dumps(m)), 9000)


# ---------- the direction --------------------------------------------------------------------------------------------------

class Smjer(unittest.TestCase):
    def test_the_closed_list(self):
        """Written down before the first price was read; a sign added because of a result would make every other one worthless."""
        self.assertEqual(M.ZNAKOVI, ("prosjek50", "prosjek200", "btc30", "btc90", "tjedan", "vrh", "pola", "mirni"))
        self.assertEqual((M.PROVJERA, R.H, M.NAJMANJA_RAZLIKA), (16, (7, 30), .05))
        n, vidio = nizovi(dana=300), []
        with mock.patch.object(Z, "level", side_effect=lambda p, m: vidio.append((p["min"], m)) or "nema"):
            out = M.smjer(n, {i: R.velicine(x) for i, x in n.items()})
        self.assertEqual(vidio, [(.05, 16)] * 16)
        self.assertEqual({(z["znak"], z["h"]) for z in out}, {(z, h) for z in M.ZNAKOVI for h in R.H})

    def test_each_sign_from_its_definition(self):
        n = nizovi(dana=460, seme=11)
        vel = {i: R.velicine(x) for i, x in n.items()}
        st, px = M._strane(n, vel), {i: [p for _d, p in x] for i, x in n.items()}
        rnd, prvi = random.Random(5), DAN - 459
        for _ in range(60):
            j = rnd.randrange(210, 460)
            c = {i: x[:j + 1] for i, x in px.items()}
            sr = lambda x, k: sum(x[-k:]) / k   # noqa: E731
            ocekivano = {"prosjek50": {i: sr(x, 50) > sr(x, 200) for i, x in c.items()}, "prosjek200": {i: x[-1] > sr(x, 200) for i, x in c.items()},
                         "pola": {i: x[-1] >= .5 * max(x[-365:]) for i, x in c.items()}}
            for k in (30, 90):
                ocekivano[f"btc{k}"] = {i: x[-1] / x[-1 - k] > c["btc"][-1] / c["btc"][-1 - k] for i, x in c.items() if i != "btc"}
            for z, v in (("tjedan", {i: x[-1] / x[-8] for i, x in c.items()}), ("vrh", {i: x[-1] / max(x[-365:]) for i, x in c.items()}),
                         ("mirni", {i: -vel[i][0][j] for i in c})):
                red = sorted(v, key=v.get)
                ocekivano[z] = {**{i: False for i in red[:4]}, **{i: True for i in red[-4:]}}            # thirds of twelve coins
            for z, v in ocekivano.items():
                self.assertEqual(st[z][prvi + j], v, (z, j))

    def test_thirds_need_nine_coins(self):
        n = nizovi(IDS[:8], 300)
        st = M._strane(n, {i: R.velicine(x) for i, x in n.items()})
        self.assertEqual([x for z in M.TRECINE for x in st[z].values() if x], [])
        self.assertTrue(st["prosjek200"][DAN])

    def test_noise_is_not_a_sign(self):
        razine = []
        for seme in range(20, 26):
            n = nizovi(dana=700, seme=seme)
            razine += [z["razina"] for z in M.smjer(n, {i: R.velicine(x) for i, x in n.items()})]
        self.assertNotIn("potvrdeno", razine)
        self.assertLess(razine.count("naznaka"), 8)                                       # of 96

    def test_a_real_sign_is_found_with_its_shares(self):
        """Coins that keep going the way of their last weeks: stronger than Bitcoin must come out."""
        rnd, n = random.Random(2), {}
        for i in [f"c{k}" for k in range(14)] + ["btc"]:
            x, smjer_ = [1.0], 0
            for d in range(700):
                if d % 60 == 0:
                    smjer_ = 0 if i == "btc" else rnd.choice((-1, 1))
                x.append(x[-1] * math.exp(.012 * smjer_ + rnd.gauss(0, .02)))
            n[i] = list(zip(range(DAN - 700, DAN + 1), x))
        out = {(z["znak"], z["h"]): z for z in M.smjer(n, {i: R.velicine(x) for i, x in n.items()})}
        z = out["btc30", 7]
        self.assertEqual(z["razina"], "potvrdeno")
        self.assertGreater(z["poslije"][0], z["poslije"][1] + 15)
        self.assertGreater(z["razdoblja"], 80)

    def test_the_same_coin_three_times_is_not_more_proof(self):
        n = nizovi(dana=400, seme=8)
        def z(x):
            return {(a["znak"], a["h"]): a["z"] for a in M.smjer(x, {i: R.velicine(v) for i, v in x.items()}) if a["znak"] in ("prosjek200", "btc30")}
        trojke = {**n, **{f"{i}_{k}": x for i, x in n.items() if i != "btc" for k in (1, 2)}}
        a, b = z({i: x for i, x in n.items()}), z(trojke)
        self.assertAlmostEqual(a["btc30", 7], b["btc30", 7], 2)
        self.assertLess(abs(b["prosjek200", 7]), abs(a["prosjek200", 7]) + .5)            # here Bitcoin itself has a sign too

    def test_every_other_day_of_a_week_is_the_same_week(self):
        dan = {d: [1, d // 7 % 2, 1, 1 - d // 7 % 2] for d in range(0, 420)}              # seven equal days in a row
        svi, jedan = M._dio(dan, 7), M._dio({d: v for d, v in dan.items() if d % 7 == 0}, 7)
        self.assertEqual((svi["n"], svi["n_odv"], round(svi["r"], 6)), (jedan["n"], jedan["n_odv"], round(jedan["r"], 6)))
        self.assertIsNone(M._razlika([(1, 1, 0, 0), (1, 0, 0, 0)]))


# ---------- the ledger ------------------------------------------------------------------------------------------------------

class Baza(unittest.TestCase):
    DANA = 330

    def setUp(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        self.pdb, self.db, self.log = os.path.join(d, "projekti.db"), os.path.join(d, "prognoza.db"), []
        p = mock.patch.dict(os.environ, {"PROJEKTI_DB": self.pdb, "PROGNOZA_DB": self.db})
        p.start()
        self.addCleanup(p.stop)

    def cijene(self, **kw):
        SG.cijene(self.pdb, NOW, **{"dana": self.DANA, **kw})

    def prolaz(self, dan=0, sat=0, **kw):
        return J.prolaz(NOW + dan * D + sat * 3600, log=self.log.append, **kw)

    def sql(self, q, *a, db=None):
        with contextlib.closing(sqlite3.connect(db or self.db)) as c, c:
            return c.execute(q, a).fetchall()

    def dan(self, n, px=None, bez=()):
        """The prices of the n-th day after the first morning's: as before, or px = {id: price}."""
        d = [dt.date.fromtimestamp((DAN + n) * D).isoformat(), dt.date.fromtimestamp((DAN + n - 1) * D).isoformat()]
        for i, p in self.sql("SELECT id, px FROM serija WHERE dan=?", d[1], db=self.pdb):
            if i not in bez:
                self.sql("INSERT OR REPLACE INTO serija VALUES (?,?,?,1,1)", i, d[0], (px or {}).get(i, p), db=self.pdb)


class Knjiga(Baza):
    def test_the_first_morning(self):
        self.cijene(kratki={"lit": 50, "ray": 68})
        self.assertTrue(self.prolaz())
        red = self.sql("SELECT id, h, px, lo, hi, verzija, prikazano, ishod FROM zapis WHERE dan=?", DAN)
        self.assertEqual({(r[0], r[1]) for r in red}, {(i, h) for i in ("btc", *(k["id"] for k in PP.kartoni())) if i != "lit" for h in R.H})     # 50 days are too few, 68 enough
        m = P.citaj(NOW)["mjera"]
        for i, h, px, lo, hi, v, _p, ishod in red:
            S_, L_ = R.velicine([(j, x[1]) for j, x in enumerate(serija.niz(i, NOW))])
            self.assertEqual((px, (lo, hi)), (serija.niz(i, NOW)[-1][1], R.granice(px, S_[-1], L_[-1], h, *m["brojevi"][h])))
            self.assertEqual((v, ishod), ("1/2026-12-27", None))
        self.assertEqual(self.sql("SELECT DISTINCT prikazano, MAX(dan)<?, COUNT(ishod)=COUNT(*) FROM zapis WHERE verzija=?", DAN, P.UNATRAG), [(0, 1, 1)])
        self.assertIn("mjerenje: 7 dana", self.log[-1])

    def test_a_morning_is_written_once_and_late_prices_join_it(self):
        self.cijene()
        self.sql("DELETE FROM serija WHERE id='uni' AND dan='2026-12-27'", db=self.pdb)
        self.prolaz()
        prvo = self.sql("SELECT * FROM zapis ORDER BY dan, id, h")
        self.assertFalse([r for r in prvo if r[0] == DAN and r[1] == "uni"])
        n = len(self.log)
        self.prolaz(sat=1)
        self.assertEqual(self.sql("SELECT * FROM zapis ORDER BY dan, id, h"), prvo)
        self.assertEqual(len(self.log), n)                                       # nothing to do, nothing to say
        self.sql("INSERT INTO serija SELECT id, '2026-12-27', px, mc, vol FROM serija WHERE id='uni' AND dan='2026-12-26'", db=self.pdb)
        self.prolaz(sat=2)
        novo = self.sql("SELECT * FROM zapis ORDER BY dan, id, h")
        self.assertEqual([r for r in novo if r[1] != "uni" or r[0] != DAN], prvo)
        self.assertEqual(len([r for r in novo if r[0] == DAN and r[1] == "uni"]), 2)

    def test_a_missed_morning_stays_empty(self):
        self.cijene()
        self.prolaz()
        for n in (1, 2, 3):
            self.dan(n)
        self.prolaz(3)
        self.assertEqual([d for d, in self.sql("SELECT DISTINCT dan FROM zapis WHERE verzija<>? ORDER BY dan", P.UNATRAG)], [DAN, DAN + 3])
        self.prolaz(5)                                                           # no price of yesterday: nothing is written from an older one
        self.assertEqual(self.sql("SELECT MAX(dan) FROM zapis"), [(DAN + 3,)])

    def test_a_result_is_filled_once_when_its_day_has_come(self):
        self.cijene()
        self.prolaz()
        px, lo, hi = self.sql("SELECT px, lo, hi FROM zapis WHERE dan=? AND id='eth' AND h=7", DAN)[0]
        for n in range(1, 7):
            self.dan(n, {"eth": hi * 1.01 if n == 3 else px})                    # on the way it was outside
        self.prolaz(6)
        self.assertEqual(self.sql("SELECT ishod, unutar, putem FROM zapis WHERE dan=? AND id='eth' AND h=7", DAN), [(None, None, None)])
        self.dan(7, {"eth": px * 1.01, "btc": 1.0})
        self.prolaz(7)
        kraj = self.sql("SELECT ishod, unutar, putem, px, lo, hi FROM zapis WHERE dan=? AND id='eth' AND h=7", DAN)
        self.assertEqual(kraj, [(px * 1.01, 1, 1, px, lo, hi)])
        self.assertEqual(self.sql("SELECT ishod, unutar FROM zapis WHERE dan=? AND id='btc' AND h=7", DAN), [(1.0, 0)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM zapis WHERE dan=? AND h=30 AND ishod IS NOT NULL", DAN), [(0,)])
        self.sql("UPDATE serija SET px=px*3 WHERE id='eth'", db=self.pdb)        # the source corrects its past: what was written stays
        self.dan(8)
        self.prolaz(8)
        self.assertEqual(self.sql("SELECT ishod, unutar, putem, px, lo, hi FROM zapis WHERE dan=? AND id='eth' AND h=7", DAN), kraj)

    def test_a_coin_that_stops_counts_and_a_late_source_waits(self):
        self.cijene()
        self.prolaz()
        zadnja = self.sql("SELECT px FROM serija WHERE id='ldo' ORDER BY dan DESC LIMIT 1", db=self.pdb)[0][0]
        for n in range(1, 11):
            self.dan(n, bez=("ldo",) if n > 2 else ())
        self.prolaz(9)
        q = "SELECT ishod, unutar FROM zapis WHERE dan=? AND id='ldo' AND h=7"
        self.assertEqual(self.sql(q, DAN), [(None, None)])                       # seven days without a price: perhaps only late
        self.prolaz(10)
        self.assertEqual(self.sql(q, DAN), [(zadnja, 1)])                        # it stopped: its last price counts, it is not left out
        self.prolaz(25)                                                          # nobody has a price: the others wait too
        self.assertEqual(self.sql("SELECT COUNT(*) FROM zapis WHERE verzija<>? AND ishod IS NOT NULL AND dan>?", P.UNATRAG, DAN + 3), [(0,)])

    def test_a_project_that_left_the_list_still_gets_its_result(self):
        self.cijene()
        self.prolaz()
        for n in range(1, 8):
            self.dan(n)
        ostali = [k for k in PP.kartoni() if k["id"] != "ldo"]
        with mock.patch.object(PP, "kartoni", return_value=ostali):
            self.prolaz(7)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM zapis WHERE dan=? AND h=7 AND ishod IS NULL", DAN), [(0,)])

    def test_measured_once_a_week_or_after_a_change_of_the_recipe(self):
        self.cijene()
        with mock.patch.object(M, "mjeri", wraps=M.mjeri) as m:
            self.prolaz()
            for n in range(1, 8):
                self.dan(n)
                self.prolaz(n)
            self.assertEqual(m.call_count, 2)
            self.prolaz(7, mjeri=True)
            self.assertEqual(m.call_count, 3)
            self.dan(8)
            with mock.patch.object(R, "RECEPT", 2):
                self.prolaz(8)
            self.assertEqual(m.call_count, 4)
        self.assertEqual([d for d, in self.sql("SELECT dan FROM mjerenja ORDER BY dan")], [DAN, DAN + 7, DAN + 8])
        self.assertEqual(self.sql("SELECT DISTINCT verzija FROM zapis WHERE dan=?", DAN + 8), [("2/2027-01-04",)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM zapis WHERE verzija=? AND dan>=?", P.UNATRAG, DAN), [(0,)])        # filled only before the first morning

    def test_a_horizon_measured_later_gets_its_past_then(self):
        """172 days are enough to judge 7 days but not 30: what can be judged by the next weekly measurement goes into its window at once."""
        self.cijene(dana=172)
        self.prolaz()
        self.assertEqual(self.sql("SELECT DISTINCT h FROM zapis"), [(7,)])
        self.sql("INSERT INTO stanja VALUES (?, 7, 1, 11)", DAN - 1)             # what the page reads is the last day's, also while there is only one horizon
        self.assertEqual(set(P.citaj(NOW)["stanje"]), {7})
        self.assertNotEqual(P.citaj(NOW)["stanje"][7]["udio"], 11)
        self.sql("DELETE FROM stanja WHERE dan=?", DAN - 1)
        for n in range(1, 15):
            self.dan(n)
            self.prolaz(n)
        (dana, zadnji), = self.sql("SELECT COUNT(DISTINCT dan), MAX(dan) FROM zapis WHERE verzija=? AND h=30", P.UNATRAG)
        self.assertGreater(dana, 0)
        self.assertLessEqual(zadnji, DAN + 14 - 30)
        self.assertGreater(self.sql("SELECT COUNT(*) FROM zapis WHERE verzija<>? AND h=30", P.UNATRAG)[0][0], 0)

    def test_a_measurement_that_fails_costs_no_morning(self):
        self.cijene()
        self.prolaz()
        for n in range(1, 8):
            self.dan(n)
        with mock.patch.object(M, "mjeri", side_effect=ZeroDivisionError("x")):
            self.assertTrue(self.prolaz(7))
        self.assertIn("mjerenje nije uspjelo: ZeroDivisionError", "".join(self.log))
        self.assertEqual(self.sql("SELECT COUNT(*), MIN(verzija) FROM zapis WHERE dan=?", DAN + 7), [(2 * len(PP.kartoni()) + 2, "1/2026-12-27")])
        self.prolaz(7, 1)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM mjerenja"), [(2,)])      # measured at the next look

    def test_with_few_prices_it_waits_for_the_rest(self):
        self.cijene(ids=["btc", "eth", "sol"])
        self.assertTrue(self.prolaz())
        self.assertEqual((self.sql("SELECT COUNT(*) FROM zapis"), P.citaj(NOW)), ([(0,)], {}))

    def test_without_any_price(self):
        self.assertTrue(self.prolaz())
        self.assertEqual(P.citaj(NOW), {})

    def test_the_command_of_the_schedule(self):
        e = [x for x in run_sched.VAL2 if x[0] == "prognoza"]
        self.assertEqual(e, [("prognoza", run_sched.every, (["prognoza/posao.py", "prolaz"], 60.0, True), "prognoza/posao.py")])
        self.assertIn("\n  prognoza prognoza/posao.py prolaz  every 60 min", run_sched.__doc__)
        env = {**os.environ, "DATA_DIR": os.path.dirname(self.db), "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, os.path.join(ROOT, "prognoza", "posao.py"), "prolaz"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class Stop(unittest.TestCase):
    """What may be shown: made-up rows, 10 coins a day."""

    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.executescript(P.SCHEMA)

    def redovi(self, od, do, unutar, h=7, prikazano=1, verzija="1/x"):
        self.con.executemany("INSERT INTO zapis VALUES (?,?,?,1,1,1,?,?,0,1,?,0)",
                             [(d, str(i), h, verzija, prikazano, int(i < unutar)) for d in range(od, do) for i in range(10)])

    def test_only_a_share_near_the_goal_is_shown(self):
        for unutar, da in ((7, 0), (8, 1), (9, 1), (10, 0)):                     # 70, 80, 90 and 100 of 100
            self.con.execute("DELETE FROM zapis")
            self.redovi(0, 200, unutar)
            self.assertEqual(J.odluci(self.con, 7, 206, 40), (da, 10.0 * unutar))
        self.assertEqual(J.odluci(self.con, 30, 206, 40), (0, None))             # not measured at all
        self.con.execute("DELETE FROM zapis")
        self.redovi(0, 200, 8)
        self.assertEqual(J.odluci(self.con, 7, 206, 19)[0], 0)                   # too few separate periods, whatever the share

    def test_it_goes_away_by_itself_and_comes_back_a_little_inside(self):
        self.redovi(0, 300, 8)
        self.redovi(300, 340, 2)
        self.redovi(340, 700, 8)
        kad, zadnje = [], None
        for dan in range(250, 700):
            da, udio = J.odluci(self.con, 7, dan, 40)
            self.con.execute("INSERT INTO stanja VALUES (?,7,?,?)", (dan, da, udio))
            if da != zadnje:
                kad.append((dan, da, round(udio)))
                zadnje = da
        self.assertEqual([x[1] for x in kad], [1, 0, 1])
        self.assertLess(kad[1][0], 306 + 18)                                     # in the third week of bad results, long before the half-year shows it
        self.assertLess(kad[1][2], 50)
        self.assertGreaterEqual(kad[2][2], 75)

    def test_a_share_that_only_waits_for_time_needs_no_second_chance(self):
        self.redovi(0, 200, 8)
        self.con.execute("DELETE FROM zapis WHERE id='0' AND dan%2=0")           # 78 of 100
        self.con.execute("UPDATE zapis SET unutar=0 WHERE id='1' AND dan%2=0")   # 74 of 100
        for dan, n in ((205, 19), (206, 20)):
            da, udio = J.odluci(self.con, 7, dan, n)
            self.con.execute("INSERT INTO stanja VALUES (?,7,?,?)", (dan, da, udio))
        self.assertEqual(self.con.execute("SELECT prikazano FROM stanja ORDER BY dan").fetchall(), [(0,), (1,)])
        self.assertTrue(72 <= udio < 75)

    def test_what_the_page_counts(self):
        self.redovi(0, 100, 0, prikazano=0, verzija=P.UNATRAG)                   # never shown, never counted
        self.con.execute("INSERT INTO stanja VALUES (100, 7, 1, 80)")            # the first morning
        self.redovi(100, 100 + 19 * 7, 8)
        self.assertIsNone(P.pogodci(self.con, 7))                                # nineteen separate weeks
        self.redovi(100 + 19 * 7, 101 + 19 * 7, 7)
        self.assertEqual(P.pogodci(self.con, 7), (8 * 19 + 7, 200, 20))          # every seventh morning, not every day
        self.con.execute("UPDATE zapis SET prikazano=0 WHERE dan>=100 AND dan<114")
        self.assertIsNone(P.pogodci(self.con, 7))                                # what was hidden is not claimed later


# ---------- the pages -------------------------------------------------------------------------------------------------------

LOSE = re.compile(r"\b(?i:kupi|prodaj|čekaj|buy|sell|zbog|because|će rasti|will rise|korelacij\w*|medijan|median|interval)\b|\bNone\b|\bnan\b|[{}]|\.\.")


class Stranice(Baza):
    DANA = 420

    def setUp(self):
        super().setUp()
        self.cijene()
        self.prolaz()

    def sve(self, now=NOW):
        """{lang: text} of the view and of one project."""
        out = {}
        for j in ("hr", "en"):
            v = run_ui._dio(200, S.pregled(now).encode(), None, False, j)[1].decode()
            out[j] = (tekst(v), tekst(S.blok("eth", now, j)))
        return out

    def stanje(self, h, da, udio=None):
        self.sql("UPDATE stanja SET prikazano=?, udio=COALESCE(?, udio) WHERE h=?", da, udio, h)

    def mjera(self, fn):
        (v,), = self.sql("SELECT v FROM mjerenja")
        m = json.loads(v)
        fn(m)
        self.sql("UPDATE mjerenja SET v=?", json.dumps(m))

    def provjeri(self, now=NOW):
        x = self.sve(now)
        for j, (pregled, blok) in x.items():
            for t in (pregled, blok):
                self.assertNotRegex(t, LOSE)
                self.assertEqual(nalazi("/trziste", t), [])
        self.assertNotEqual(x["hr"], x["en"])
        return x

    def test_the_conclusion_first_then_every_coin_the_calmest_first(self):
        self.stanje(7, 1)
        for j, (t, _b) in self.provjeri().items():
            r = P.citaj(NOW)["rasponi"]["btc"][7]
            a, b = S.cijena(r["lo"], j).replace("\u00a0", " "), S.cijena(r["hi"], j).replace("\u00a0", " ")
            self.assertTrue(t.startswith((f"Za 7 dana (4.1.) Bitcoin bi mogao biti između {a} i {b}: od oko" if j == "hr" else
                                          f"In 7 days (4 Jan) Bitcoin could be between {a} and {b}: from about")), t[:120])
            self.assertLess(t.index("ne znamo: provjerili smo" if j == "hr" else "we do not know: we checked"), t.index("Ethereum"))
        h = run_ui._dio(200, S.pregled(NOW).encode(), None, False, "hr")[1].decode()
        self.assertEqual(set(re.findall(r'<a href="/projekti/(\w+)" aria-label', h)), {k["id"] for k in PP.kartoni()})
        sirine = [float(x) for x in re.findall(r"<i style=\"left:[\d.]+%;width:([\d.]+)%", h)]
        self.assertEqual((len(sirine), sirine[1:]), (len(PP.kartoni()) + 1, sorted(sirine[1:])))
        red = re.findall(r"<(div|a)([^>]*)><b>([^<]+)</b><small>([^<]+)</small><span><i ", h)
        self.assertEqual([x[2] for x in red if x[0] == "div"], ["Bitcoin"])       # for comparison, on top: it has no page to open
        self.assertEqual(red[0][2], "Bitcoin")
        svi, ime = P.citaj(NOW)["rasponi"], {re.sub(r"\s*\(.*\)", "", k["ime"]): k["id"] for k in PP.kartoni()} | {"Bitcoin": "btc"}
        for _tag, _a, n, par in red:                                              # its two numbers stand in the row, for a finger too
            r = svi[ime[n]][7]
            self.assertEqual(par.replace("\u00a0", " "), f"{S.posto(r['lo'] / r['px'] - 1, 'hr')[:-2]} / {S.posto(r['hi'] / r['px'] - 1, 'hr')}".replace("\u00a0", " "))
        natpisi = [float(x) for x in re.findall(r'<small style="left:([\d.]+)%">', h.split("</h3>")[0])]
        self.assertEqual([float(x) for x in re.findall(r"([\d.]+)% 0/1px", re.search('--crte:([^"]+)', h).group(1))], [x for x in natpisi if x != 50])     # no line without its number
        self.assertTrue(all(0 <= float(a) and float(a) + float(b) <= 100 for a, b in re.findall(r"left:([\d.]+)%;width:([\d.]+)%", h)))
        self.assertEqual((h.count("Data by CoinGecko API"), h.count("<details"), h.count("<details open")), (1, 3, 0))      # every number is closed
        self.assertEqual(h.count("<table"), h.count("<table class='nocols nomob nostk nopage'>"))      # the app's scripts neither page nor fold these short lists
        ids = re.findall(r'\sid="?([\w-]+)', h)
        self.assertEqual(ids, [])

    def test_the_block_of_a_project(self):
        self.stanje(7, 1)
        m = P.citaj(NOW)["mjera"]["raspon"][7]
        for j, (_t, b) in self.sve().items():
            od100 = (f"U provjeri unatrag ({m['razdoblja']} {Z.mnozina(m['razdoblja'], 'tjedan', 'tjedna', 'tjedana')}, svi projekti zajedno) cijena je nakon 7 dana bila unutar takvog raspona u {round(m['unutar'])} od 100 slučajeva" if j == "hr" else
                     f"In our check of the past ({m['razdoblja']} weeks, all projects together) the price was inside such a range after 7 days in {round(m['unutar'])} of 100 cases")
            for x in (S.TX[j]["naslov"], od100, S.TX[j]["smjer"], "28.12. u 1 h: " if j == "hr" else "28 Dec at 1:00 in Zagreb: ", S.TX[j]["caveat"], "Data by CoinGecko API"):
                self.assertIn(x, b)
            self.assertNotIn(S.TX[j]["raspon"].split("{")[0] + "30", b)           # 30 days: too few separate months, so not a word of it
            self.assertNotRegex(S.blok("eth", NOW, j), r"\sid=")
            self.assertEqual(tekst(S.blok("btc", NOW, j)).count("Bitcoin"), 0)
        svi = P.citaj(NOW)["rasponi"]                                             # one scale for every project: a calm one has a short bar
        kraj = S._kraj(x[7] for x in svi.values())
        for i in ("btc", "eth", "sol"):
            h, c = S.blok(i, NOW, "hr"), svi[i][7]
            a, w = map(float, re.search(r'<i style="left:([\d.]+)%;width:([\d.]+)%"></i></div>', h).groups())
            self.assertAlmostEqual(a, 50 + 50 * (c["lo"] / c["px"] - 1) / kraj, 1)
            self.assertAlmostEqual(w, 50 * (c["hi"] - c["lo"]) / c["px"] / kraj, delta=.11)
            self.assertIn(f"<small>{S.posto(-kraj, 'hr')}</small>", h)

    def test_the_scale(self):
        for x, kraj, crte in ((.07, .1, [-5, 0, 5]), (.12, .15, [-10, -5, 0, 5, 10]), (.23, .25, [-20, -10, 0, 10, 20]), (.31, .35, [-20, 0, 20]), (.47, .5, [-40, -20, 0, 20, 40]),
                              (1.3, 1.5, [-100, -50, 0, 50, 100]), (9, 9, None)):
            r = {"px": 1.0, "lo": 1 - min(x, .9), "hi": 1 + x}
            self.assertAlmostEqual(S._kraj([r, {"px": 1.0, "lo": .99, "hi": 1.01}]), kraj)
            if crte:
                self.assertEqual([round(100 * y) for y in S._crte(kraj)], crte)

    def test_both_horizons_stand_on_one_scale(self):
        self.stanje(7, 1)
        self.stanje(30, 1)
        self.mjera(lambda m: m["raspon"]["30"].update(razdoblja=24))
        self.provjeri()
        h = S.blok("sol", NOW, "hr")
        traka = [(float(a), float(b)) for a, b in re.findall(r'<i style="left:([\d.]+)%;width:([\d.]+)%"></i></div>', h)]
        self.assertEqual(len(traka), 2)
        self.assertTrue(0 <= traka[1][0] < traka[0][0] < 50 < sum(traka[0]) < sum(traka[1]) <= 100)      # 30 days reach further than 7
        self.assertEqual(S.pregled(NOW).count("<nav class=rp-l"), 4)              # two charts, two languages

    def test_a_range_that_does_not_hold_is_not_shown_and_the_page_says_so(self):
        self.stanje(7, 0, 61.4)
        for j, (t, b) in self.provjeri().items():
            for x in (t, b):
                self.assertIn("u 61 od 100 slučajeva, a trebala bi u oko 80" if j == "hr" else "in 61 of 100 cases, and it should be in about 80", x)
                self.assertNotRegex(x, "Bitcoin bi mogao|Bitcoin could|bi mogla biti između|could be between")
            self.assertIn(S.TX[j]["smjer"].split(",")[0][:12], b)
            self.proslost(t, b, j)

    def proslost(self, t, b, j):
        """In place of a range: between which prices each coin was in the last month, as the past."""
        x = KR.mjesec([k["id"] for k in PP.kartoni()] + ["btc"], NOW)
        redovi = dict(self.sql("SELECT dan, px FROM serija WHERE id='eth' AND dan>? ORDER BY dan", (dt.date(2026, 12, 27) - dt.timedelta(30)).isoformat(), db=self.pdb))
        self.assertEqual((x["eth"]["lo"], x["eth"]["hi"], x["eth"]["px"]), (min(redovi.values()), max(redovi.values()), redovi["2026-12-27"]))
        self.assertIn(S.TX[j]["h2_p"].format(n=30), t)
        self.assertIn("To je prošlost i ne govori što dolazi" if j == "hr" else "It is the past and does not say what comes", t)
        self.assertIn(S.TX[j]["proslo"].format(n=30, a=S.cijena(x["eth"]["lo"], j), b=S.cijena(x["eth"]["hi"], j)).replace("\u00a0", " "), b)
        self.assertTrue(b.startswith(S.TX[j]["naslov_p"]))
        for y in (t, b):
            self.assertNotRegex(y, "mogla pomaknuti|bi mogla biti|bi mogao biti|could move|could be between")

    def test_too_short_a_past_says_how_long_it_is(self):
        self.stanje(7, 0, 80)
        self.mjera(lambda m: m["raspon"]["7"].update(razdoblja=12))
        t = self.provjeri()
        self.assertIn("provjerili kroz samo 12 tjedana", t["hr"][0])
        self.assertIn("over only 12 weeks", t["en"][1])

    def test_before_the_first_range_and_for_a_young_project(self):
        os.remove(self.db)
        for j, (t, b) in self.provjeri().items():
            self.assertTrue(t.startswith(S.TX[j]["ceka"]))
            self.assertIn(S.TX[j]["ceka"], b)
            self.proslost(t, b, j)
        with mock.patch.object(KR, "mjesec", return_value={}):                    # no prices either
            for j, (t, b) in self.provjeri().items():
                self.assertEqual((t, b), (S.TX[j]["ceka"], f"{S.TX[j]['naslov']} {S.TX[j]['ceka']}"))
        self.sql("DELETE FROM serija WHERE id='eth' AND dan<'2026-11-20'", db=self.pdb)      # 38 days
        self.prolaz()
        self.stanje(7, 1)
        for j, (t, b) in self.provjeri().items():
            self.assertIn(S.TX[j]["mlad"], b)

    def test_an_old_range_is_not_shown(self):
        self.stanje(7, 1)
        self.assertIn("(4.1.)", self.sve(NOW + D)["hr"][1])                       # yesterday's, with its own day
        self.assertIn("28.12. u 1 h", self.sve(NOW + D)["hr"][1])                 # the moment of its price, never "today"
        self.assertNotRegex("".join(self.sve(NOW + D)["hr"]), r"\bdanas\b(?!\. Oni)")
        for j, (t, b) in self.provjeri(NOW + 3 * D).items():
            self.assertIn(S.TX[j]["ceka_novo"], t)
            self.assertIn(S.TX[j]["ceka_novo"], b)

    def test_the_ledger_speaks_once_it_is_long_enough(self):
        self.stanje(7, 1)
        with mock.patch.object(P, "pogodci", side_effect=lambda c, h: (1202, 1500, 51) if h == 7 else None):
            x = self.provjeri()
        self.assertIn("Kroz 51 tjedan pokazali smo 1.500 takvih raspona, a cijena je nakon 7 dana bila unutar njih 1.202 puta.", x["hr"][0])
        self.assertIn("Over 51 weeks we have shown 1,500 such ranges, and after 7 days the price was inside them 1,202 times.", x["en"][1])
        self.assertNotIn("U provjeri unatrag (", x["hr"][0])

    def test_a_sign_that_passed_stands_with_its_counts(self):
        self.stanje(7, 1)

        def fn(m):
            for z in m["smjer"]:
                z["razina"] = "nema"
            m["smjer"][2].update(razina="potvrdeno", poslije=[56.2, 43.9], n=1816, razdoblja=62)
        self.mjera(fn)
        x = self.provjeri()
        self.assertIn("uglavnom ne znamo: provjerili smo 8 poznatih znakova kroz zadnju godinu, a zasad vrijedi 1. Kad je projekt zadnjih 30 dana jači od Bitcoina, "
                      "cijena je nakon 7 dana bila viša u 56 od 100 slučajeva, a u suprotnom slučaju u 44. Slučajeva: 1.816, kroz 62 tjedna. Može prestati.", x["hr"][0])
        self.assertIn("so far 1 holds. When the project did better than Bitcoin over the last 30 days, the price was higher after 7 days in 56 of 100 cases, and in 44 "
                      "in the opposite case. Cases: 1,816, over 62 weeks. It can stop.", x["en"][0])
        self.assertIn(S.TX["hr"]["smjer_da"], x["hr"][1])
        self.assertIn("potvrđeno", x["hr"][0])
        for z in M.ZNAKOVI:                                                       # every sign has its words in both languages
            for j in ("hr", "en"):
                self.assertEqual(len(S.TX[j]["z"][z]), 2)

    def test_a_lone_hint_is_called_chance(self):
        self.stanje(7, 1)

        def fn(k):
            return lambda m: [z.update(razina="naznaka" if n < k else "nema", n=700) for n, z in enumerate(m["smjer"])]
        self.mjera(fn(1))
        x = self.provjeri()
        self.assertIn("naznaka (700)", x["hr"][0])
        self.assertIn("Slabih naznaka: 1 od 16 provjera. Toliko ih da i slučajnost.", x["hr"][0])
        self.assertIn("nijedan to nije pouzdano rekao", x["hr"][0])
        self.mjera(fn(3))
        self.assertIn("Naznaka: još nije potvrđeno", self.provjeri()["hr"][0])

    def test_when_nothing_could_be_checked_no_check_is_claimed(self):
        self.stanje(7, 1)
        self.mjera(lambda m: [z.update(razina="premalo") for z in m["smjer"]])
        t = self.provjeri()["hr"][0]
        self.assertEqual(t.split("Znakovi za smjer")[1].count("premalo podataka"), 16)
        self.assertNotRegex(t.split("Znakovi za smjer")[1], r"\d / \d")            # a share from too few cases would be read as a result
        self.assertIn(S.TX["hr"]["smjer"], t)
        self.assertNotIn("provjerili smo", t.split("Koliko bi se")[0])

    def test_a_database_that_cannot_be_read_takes_no_page_down(self):
        for s in (b"", b"nije baza", None):
            if s is None:
                os.remove(self.db)
                sqlite3.connect(self.db).close()                                  # a file without tables
            else:
                with open(self.db, "wb") as f:
                    f.write(s)
            self.assertEqual(P.citaj(NOW), {})
            self.assertIn(S.TX["hr"]["ceka"], self.sve()["hr"][0])

    def test_one_read_serves_every_page_until_the_file_changes(self):
        self.stanje(7, 1)
        pravi, n = sqlite3.connect, []
        with mock.patch.object(P.sqlite3, "connect", side_effect=lambda *a, **k: n.append(1) or pravi(*a, **k)):
            for _ in range(3):
                S.blok("eth", NOW, "hr")
                S.pregled(NOW)
            self.assertEqual(len(n), 1)
        self.stanje(7, 0, 55)
        with mock.patch.object(P.sqlite3, "connect", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(P.citaj(NOW), {})
        self.assertIn("u 55 od 100", self.sve()["hr"][0])                         # the failed read was not kept

    def test_the_words_for_numbers(self):
        for x, hr, en in ((78449, "78.400 $", "$78,400"), (999.6, "1.000 $", "$1,000"), (9.996, "10,0 $", "$10.0"), (1.5, "1,50 $", "$1.50"), (.012345, "0,0123 $", "$0.0123")):
            self.assertEqual((S.cijena(x, "hr").replace("\u00a0", " "), S.cijena(x, "en")), (hr, en))
        self.assertEqual([S.posto(x, "en") for x in (-.093, .101)] + [S.posto(-.093, "hr", False)], ["−9%", "+10%", "9\u00a0%"])
        for d, hr, en in ((130, "zadnja 4 mjeseca", "the last 4 months"), (300, "zadnjih 10 mjeseci", "the last 10 months"), (364, "zadnju godinu", "the last year"),
                          (729, "zadnje dvije godine", "the last two years"), (1900, "zadnjih 5 godina", "the last 5 years")):
            self.assertEqual((S._povijest(d, "hr"), S._povijest(d, "en")), (hr, en))
        ljeto = dt.date(2026, 7, 1).toordinal() - J.NULTI
        self.assertEqual([S.trenutak(d, j, True) for d in (DAN, ljeto) for j in ("hr", "en")], ["28.12. u 1 h", "28 Dec at 1:00 in Zagreb", "2.7. u 2 h", "2 Jul at 2:00 in Zagreb"])
        self.assertEqual([S.posto(x, "hr") for x in (0, .004, -.004)], ["0\u00a0%"] * 3)      # what rounds to nothing has no direction


class Pogled(Baza):
    """The view inside the app."""

    def test_the_address_opens_for_every_role(self):
        self.cijene()
        self.prolaz()
        code, raw = run_ui.build("/trziste", {"v": "prognoza"})
        self.assertEqual(code, 200)
        self.assertIn("<h1>Prognoza</h1>", raw.decode())
        self.assertEqual((run_ui.canon("/trziste", "v=prognoza&d=30&utm_source=x"), trziste.kanon({"v": "prognoza"})), ("v=prognoza", [("v", "prognoza")]))
        for uloga in ("osnovni", "prijatelj", "admin"):
            self.assertIsNone(roles.deny_get("/trziste", uloga))
        self.assertIn(("/trziste", "v=prognoza"), run_ui.MAIN_VIEWS)
        self.assertIn("/trziste?v=prognoza", run_ui.SVJEZE)                       # a morning's range is not answered from yesterday's copy
        self.assertNotIn("/trziste?v=prognoza", run_ui.WARM)

    def test_nothing_goes_to_the_translator(self):
        self.cijene()
        self.prolaz()
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_queue") as q:
                en = i18n.translate("<html lang=hr><head><title>Prognoza · MemeSonar</title></head><body>" + "".join(trziste.page({"v": "prognoza"}, NOW)[1:]) + "</body></html>")
            q.assert_not_called()
        finally:
            i18n.LANG.reset(tok)
        self.assertIn("<h1>Forecast</h1>", en)


class Odvojeno(unittest.TestCase):
    """Nothing that trades, scores or notifies reads any of this."""
    SMIJE = {"run_sched.py", "critic/deep.py", "scripts/seed_prognoza.py", "ui/prognozastr.py", "ui/trziste.py", "ui/projektistr.py",
             "ui/danstr.py",      # 28.12.: the block beside it on the same page takes names and words from there, no range
             "ui/danas.py",       # 28.12.: the new first screen shows Bitcoin's range of seven days as this page does
             "ui/nauceno.py",     # 29.12.: our record in the new look, in which weeks the price ended inside that range
             "ui/coini.py",       # 29.12.: the new page of a coin shows the coin's own
             "zapisnik/posao.py"}      # 28.12.: the ledger copies the ranges that were shown; nothing that trades reads the ledger either (its own test)

    def test_the_repository(self):
        citac = re.compile(r"\b(?:from|import) prognoza\b|prognoza\.db|PROGNOZA_DB|prognoza/posao\.py|\bprognozastr\b")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                p = os.path.relpath(os.path.join(d, f), ROOT)
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml")) and not p.startswith(("prognoza/", "tests/")):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(p)
        self.assertEqual(tko - self.SMIJE, set())

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("prognoza.db", deep.DENY_DBS)

    def test_no_network_no_other_prices_and_one_writer(self):
        for f in sorted(os.listdir(os.path.join(ROOT, "prognoza"))):
            if not f.endswith(".py"):
                continue
            with open(os.path.join(ROOT, "prognoza", f), encoding="utf-8") as x:
                s = x.read()
            self.assertNotRegex(s, r"(?i)urllib|requests|https?:|binance|llama|makro_sit|\bsi_k\b|import numpy", f)
            if f != "posao.py":
                self.assertNotRegex(s, r"\b(?:INSERT|UPDATE|DELETE|DROP)\b", f)
            else:
                self.assertNotRegex(s, r"\b(?:DELETE|DROP)\b")                    # nothing written is ever taken back
                self.assertEqual(re.findall(r"UPDATE (\w+) SET ([^\"]*?) WHERE", s), [("zapis", "ishod=?, unutar=?, putem=?")])
        with open(os.path.join(ROOT, "ui", "prognozastr.py"), encoding="utf-8") as x:
            self.assertNotRegex(x.read(), r"(?i)urllib|requests\.|binance|sqlite3")


if __name__ == "__main__":
    unittest.main()
