"""Income of projects with a token (27.12., prihodi/). Offline: the source's answers are made up here; the real list
prihodi/projekti.json is checked for what a person can get wrong in it."""
import datetime as dt
import json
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

import run_sched  # noqa: E402
from prihodi import podaci as P, posao as J  # noqa: E402

D = 86400
NOW = 1798359000            # 27 December 2026, 09:10 in Zagreb
DANAS = NOW // D            # UTC day number
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None


def setUpModule():
    """These tests are about the switched-on state; the shipped one is off (tests/test_prihodi_prekidac_offline.py)."""
    global _ON
    _ON = tempfile.TemporaryDirectory()
    p = os.path.join(_ON.name, "config.json")
    with open(p, "w") as f:
        f.write('{"ukljuceno": true}')
    os.environ["PRIHODI_CONFIG"] = p


def tearDownModule():
    os.environ.pop("PRIHODI_CONFIG", None)
    _ON.cleanup()


def projekt(id, dijelovi, drzatelji="mjereno", **k):
    return {"id": id, "simbol": id.upper(), "ime": id.title(), "cg": "cg-" + id, "vrsta": "burza", "dijelovi": dijelovi,
            "drzatelji": drzatelji, "ponuda": "ukupno", "zaradjuje": ["Naknade.", "Fees."], **k}


class Izvor:
    """A made-up source: income per day of every part, the overview computed from it like the real one."""

    def __init__(self):
        self.now, self.p, self.d, self.cg, self.pao, self.poziva = NOW, {}, {}, {}, False, []
        self.nema, self.rod = set(), {}
        self.kvar = {}               # {(kind, part, field): what the overview says instead}

    def dio(self, s, dnevno, vlasnicima=0.0, dana=400, roditelj=""):
        self.p[s] = lambda i, do=DANAS: 0.0 if i < do - dana else dnevno(i) if callable(dnevno) else dnevno
        if vlasnicima is not None:
            self.d[s] = lambda i: self.p[s](i) * vlasnicima
        self.rod[s] = roditelj

    def coin(self, id, mc, u=100.0, ukupno=200.0, najvise=None, simbol=None):
        self.cg["cg-" + id] = {"id": "cg-" + id, "symbol": simbol or id, "current_price": mc / u, "market_cap": mc,
                               "circulating_supply": u, "total_supply": ukupno, "max_supply": najvise}

    def pregled(self, v):
        self.poziva.append(("pregled", v))
        if self.pao:
            raise OSError("down")
        k, out = int(self.now) // D - 1, {}
        for s, f in (self.p if v == "p" else self.d).items():
            z = [f(i) for i in range(k - 59, k + 1)]
            n = s in self.nema
            out[s] = {"t30": None if n else sum(z[30:]), "t60": None if n else sum(z[:30]), "t7": None if n else sum(z[-7:]), "roditelj": self.rod[s]}
            out[s].update({k: x for (a, b, k), x in self.kvar.items() if (a, b) == (v, s)})
        return out

    def dani(self, s, v):
        self.poziva.append((s, v))
        if self.pao:
            raise OSError("down")
        f = (self.p if v == "p" else self.d)[s]
        return [(i, f(i)) for i in range(int(self.now) // D - 500, int(self.now) // D + 1)]

    def cijene(self, popis):
        self.poziva.append(("cg",))
        if self.pao:
            raise OSError("down")
        return self.cg


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.db = os.path.join(self.dir, "prihodi.db")
        self.z = Izvor()
        self.lista = [projekt("a", ["a1", "a2"]), projekt("b", ["b1"], "nista"), projekt("c", ["c1"], "nepoznato"), projekt("l", ["l1"], vrsta="lanac")]
        self.z.dio("a1", 900.0, 0.5), self.z.dio("a2", 100.0, None)
        self.z.dio("b1", 1000.0), self.z.dio("c1", 1000.0), self.z.dio("l1", 1000.0, 1.0)
        self.z.coin("a", 3_650_000.0), self.z.coin("b", 365_000.0), self.z.coin("c", 7_300_000.0), self.z.coin("l", 36_500_000.0)
        for x in (mock.patch.object(J, "pregled", self.z.pregled), mock.patch.object(J, "_dani", self.z.dani),
                  mock.patch.object(J, "cijene", self.z.cijene), mock.patch.object(J, "RAZMAK_S", 0), mock.patch.object(P, "popis", lambda: self.lista)):
            x.start()
            self.addCleanup(x.stop)

    def prolaz(self, dana=0, **k):
        self.z.now = NOW + dana * D
        self.log = []
        return J.prolaz(self.z.now, self.db, log=self.log.append, **k)

    def red(self, dana=0):
        d = P.citaj(NOW + dana * D, self.db)
        return {r["id"]: r for r in d["projekti"] + d["lanci"]}

    def sql(self, q, a=()):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(q, a).fetchall()
        finally:
            con.close()


class Racun(Base):
    def test_the_number_the_places_and_the_facts(self):
        self.assertTrue(self.prolaz(), self.log)
        r = self.red()
        self.assertAlmostEqual(r["a"]["x"], 10.0)            # 1,000 $ a day against 3.65 M$
        self.assertAlmostEqual(r["b"]["x"], 1.0)
        self.assertEqual([(r[k]["mjesto"], r[k]["od"]) for k in "bacl"], [(1, 3), (2, 3), (3, 3), (1, 1)])   # networks apart
        a = r["a"]
        self.assertEqual((a["razdoblje"], a["prihod30"], a["smjer"], a["ponuda"], a["naglo"], a["skok"]), (90, 30000.0, "isto", 0.5, False, False))
        self.assertAlmostEqual(a["x_svi"], 20.0)
        self.assertAlmostEqual(a["drzatelji"], 0.45)         # the part without a figure for holders is not a zero of its own
        self.assertEqual([r[k]["drzatelji_stanje"] for k in "abc"], ["dio", "nista", "nepoznato"])
        self.assertEqual((r["b"]["drzatelji"], r["c"]["drzatelji"], r["c"]["drzatelji_usd"]), (0.0, None, None))

    def test_more_than_everything_for_holders_is_said_as_such(self):
        self.z.dio("a1", 900.0, 2.0)
        self.prolaz()
        self.assertEqual(self.red()["a"]["drzatelji_stanje"], "vise")
        self.assertAlmostEqual(self.red()["a"]["drzatelji"], 1.8)

    def test_young_projects(self):
        self.z.dio("b1", 1000.0, dana=45)
        self.z.dio("c1", 1000.0, dana=20)
        self.assertTrue(self.prolaz())
        r = self.red()
        self.assertEqual(r["b"]["razdoblje"], 30)
        self.assertAlmostEqual(r["b"]["x"], 1.0)             # the empty days before it existed are not counted
        self.assertNotIn("c", r)

    def test_supply_still_being_made(self):
        self.lista[0]["ponuda"] = "najvise"
        self.z.coin("a", 3_650_000.0, 100.0, 100.0, 400.0)
        self.prolaz()
        self.assertEqual(self.red()["a"]["ponuda"], 0.25)
        self.z.coin("a", 3_650_000.0, 100.0, None, None)
        self.prolaz(ponovo=True)
        self.assertIsNone(self.red()["a"]["ponuda"])         # unknown, not 0

    def test_a_closed_part_lives_on_in_its_days(self):
        self.lista[0]["zavrseno"] = ["a2"]
        self.z.nema = {"a2"}
        self.z.dio("a2", lambda i: 100.0 if i < DANAS - 70 else 0.0, 0.5)
        self.assertTrue(self.prolaz())
        r = self.sql("SELECT p30, p90, d90 FROM dan WHERE id='a'")[0]
        self.assertEqual(r, (27000.0, 81000.0 + 2000.0, 40500.0 + 1000.0))

    def test_income_that_comes_once_a_month_is_not_a_silence(self):
        self.z.dio("b1", lambda i: 30000.0 if (DANAS - i) % 30 == 12 else 0.1)
        self.assertTrue(self.prolaz())
        self.assertAlmostEqual(self.red()["b"]["x"], 1.0, 3)

    def test_growth_from_a_few_days(self):
        self.z.dio("b1", lambda i: 40000.0 if i == DANAS - 5 else 1000.0)
        self.prolaz()
        r = self.red()["b"]
        self.assertEqual((r["smjer"], r["skok"]), ("raste", True))

    def test_the_conclusion_needs_enough_projects(self):
        self.prolaz()
        self.assertIsNone(P.sazetak(P.citaj(NOW, self.db)))
        self.lista[:] = [projekt(f"p{i}", [f"d{i}"]) for i in range(16)]
        for i in range(16):
            self.z.dio(f"d{i}", (lambda k: 500.0 if k >= DANAS - 30 else 1000.0) if i < 4 else 1000.0, 1.0)
            self.z.coin(f"p{i}", 1000.0 * (i + 1))
        self.prolaz(ponovo=True)
        s = P.sazetak(P.citaj(NOW, self.db))
        self.assertEqual((s["n"], s["niski"], s["ostali"]), (16, {"pada": 4, "od": 4}, {"pada": 0, "od": 12}))
        self.assertEqual(s["drzatelji"], {"nista": 0, "pola": 16, "od": 16, "nepoznato": 0})


class LosDan(Base):
    """A broken day at the source never reaches the pages, and nothing stored is lost."""

    def setUp(self):
        super().setUp()
        self.assertTrue(self.prolaz())
        self.prije = self.red()

    def test_the_source_is_down(self):
        self.z.pao = True
        self.assertFalse(self.prolaz(1))
        r = self.red(1)
        self.assertEqual({k: (v["x"], v["mjesto"], v["staro"]) for k, v in r.items()}, {k: (v["x"], v["mjesto"], False) for k, v in self.prije.items()})
        r = self.red(5)                                      # days later: still there, marked, no place
        self.assertEqual({(v["mjesto"], v["staro"], v["x"] is None) for v in r.values()}, {(None, True, False)})

    def test_a_missing_part(self):
        self.z.nema = {"a1"}
        self.assertTrue(self.prolaz(1))
        self.assertEqual(self.red(1)["a"]["x"], self.prije["a"]["x"])
        self.assertEqual(self.red(1)["a"]["dan"], "2026-12-27")
        self.assertEqual(self.red(1)["b"]["dan"], "2026-12-28")
        self.assertEqual(self.sql("SELECT stanje, p30, mc FROM dan WHERE id='a' ORDER BY dan"), [("ok", 30000.0, 3_650_000.0), ("odbijeno", None, None)])

    def test_a_jump_by_a_factor_is_believed_on_the_third_day(self):
        self.z.dio("b1", 5000.0)
        for i, x in ((1, 1.0), (2, 1.0), (3, 0.2)):
            self.assertTrue(self.prolaz(i))
            self.assertAlmostEqual(self.red(i)["b"]["x"], x, msg=i)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM dan WHERE id='b'"), [(4,)])

    def test_a_jump_that_goes_away_is_never_shown(self):
        for i, usd in ((1, 5000.0), (2, 50000.0), (3, 5000.0), (4, 1000.0)):
            self.z.dio("b1", usd)
            self.prolaz(i)
            self.assertAlmostEqual(self.red(i)["b"]["x"], 1.0)

    def test_a_value_that_jumped(self):
        self.z.coin("b", 3_650_000.0)
        self.prolaz(1)
        self.assertAlmostEqual(self.red(1)["b"]["x"], 1.0)
        self.assertIn("skok: mc", self.log[-1])

    def test_income_that_stops_at_once_is_silence_not_zero(self):
        self.z.dio("b1", lambda i: 1000.0 if i < DANAS else 0.0)
        for i in range(1, 13):
            self.prolaz(i)
        self.assertEqual(self.sql("SELECT razlog FROM dan WHERE id='b' ORDER BY dan DESC LIMIT 1"), [("prihod je stao",)])
        self.assertTrue(self.red(12)["b"]["staro"])

    def test_another_token_under_the_same_id(self):
        self.z.coin("b", 365_000.0, simbol="x")
        self.prolaz(1)
        self.assertEqual(self.red(1)["b"]["dan"], "2026-12-27")

    def test_half_the_list_broken_writes_nothing(self):
        self.z.nema = {"a1", "b1", "c1"}
        self.assertFalse(self.prolaz(1))
        self.assertEqual(self.sql("SELECT COUNT(DISTINCT dan) FROM dan"), [(1,)])

    def test_a_second_run_asks_nothing_and_days_are_read_weekly(self):
        self.z.poziva.clear()
        self.assertTrue(self.prolaz())
        self.assertEqual(self.z.poziva, [])
        self.prolaz(1)
        self.assertEqual(self.z.poziva, [("pregled", "p"), ("pregled", "d"), ("cg",)])
        self.prolaz(7)
        self.assertIn(("a1", "p"), self.z.poziva)

    def test_a_new_part_is_reported(self):
        self.lista[0]["roditelj"] = "grupa"
        self.z.dio("a3", 500.0, roditelj="grupa")
        self.prolaz(1)
        self.assertIn("A: a3", self.log[-1])

    def test_history(self):
        self.prolaz(1)
        self.assertEqual([x["dan"] for x in P.povijest("a", path=self.db)], ["2026-12-27", "2026-12-28"])


class LosiDrzatelji(Base):
    """A broken figure for holders or for the 30 days before does not reach the pages either (27.12., the review)."""

    def setUp(self):
        super().setUp()
        self.z.dio("a2", 100.0, 0.5)                         # a1 and a2 give half of their income: 0.5
        self.assertTrue(self.prolaz())

    def udio(self, dana):
        return self.red(dana)["a"]["drzatelji"]

    def test_a_part_that_loses_its_figure(self):
        """The big one: unknown on the third day. The small one: the sum without it is believed then."""
        for prvi, dio, poslije in ((0, "a1", None), (10, "a2", 0.45)):
            self.z.kvar = {}
            self.assertTrue(self.prolaz(prvi, ponovo=True))
            self.z.kvar = {("d", dio, k): None for k in ("t30", "t60")}
            for i, x in ((1, 0.5), (2, 0.5), (3, poslije), (4, poslije)):
                with self.subTest(dio, dan=i):
                    self.assertTrue(self.prolaz(prvi + i))
                    a = self.red(prvi + i)["a"]
                    self.assertEqual(a["ts"], NOW + (prvi + i) * D)                          # the rest of the row is today's
                    self.assertEqual(a["drzatelji"] and round(a["drzatelji"], 6), x)
        self.assertIn("držatelji pod provjerom: A (fali a2)", self.log[-1])

    def test_a_part_missing_for_one_day_is_never_seen(self):
        self.z.kvar = {("d", "a1", "t30"): None}
        self.prolaz(1)
        self.assertAlmostEqual(self.udio(1), 0.5)
        self.z.kvar = {}
        self.prolaz(2)
        self.assertAlmostEqual(self.udio(2), 0.5)
        self.assertEqual(self.sql("SELECT sirovo FROM dan WHERE id='a' ORDER BY dan DESC LIMIT 1"), [(None,)])

    def test_a_multiplied_figure(self):
        self.z.kvar = {("d", "a1", "t30"): 135000.0}         # ten times too high
        self.prolaz(1)
        self.assertAlmostEqual(self.udio(1), 0.5)
        self.assertIn("A (skok d30, d90)", self.log[-1])
        self.prolaz(2), self.prolaz(3)
        self.assertEqual(self.red(3)["a"]["drzatelji_stanje"], "vise")     # the same on the third day is believed

    def test_income_and_holders_that_jump_together_are_believed_together(self):
        self.z.dio("a1", 9000.0, 0.5), self.z.dio("a2", 1000.0, 0.5)
        for i in (1, 2, 3):
            self.prolaz(i)
            self.assertAlmostEqual(self.udio(i), 0.5, msg=i)
        self.assertEqual(self.red(3)["a"]["prihod30"], 300000.0)

    def test_the_30_days_before_that_are_missing_come_from_the_stored_days(self):
        self.z.kvar = {("p", "a1", "t60"): None, ("d", "a1", "t60"): None}
        self.prolaz(1)
        a = self.red(1)["a"]
        self.assertEqual((a["dan"], a["smjer"], a["prihod30_prije"]), ("2026-12-28", "isto", 30000.0))
        self.assertAlmostEqual(a["x"], 10.0)
        self.assertAlmostEqual(a["drzatelji"], 0.5)

    def test_without_stored_days_there_is_no_number(self):
        con = sqlite3.connect(self.db)
        with con:
            con.execute("UPDATE dohvat SET zadnji=zadnji-60, ts=? WHERE dio='a1'", (NOW + D,))
        con.close()
        self.z.kvar = {("p", "a1", "t60"): None}
        self.prolaz(1)
        self.assertEqual(self.sql("SELECT razlog FROM dan WHERE id='a' ORDER BY dan DESC LIMIT 1"), [("nema starijih dana",)])

    def test_the_30_days_before_that_jumped(self):
        for x in (270000.0, 0.0):
            self.z.kvar = {("p", "a1", "t60"): x}
            self.prolaz(1, ponovo=True)
            self.assertEqual(self.sql("SELECT razlog FROM dan WHERE id='a' ORDER BY dan DESC LIMIT 1"), [("skok: p30_prije",)])
            self.assertAlmostEqual(self.red(1)["a"]["x"], 10.0)


class BezBrojkeZaDrzatelje(Base):
    """A project whose income moved to a part without a figure for holders: unknown, not a small share (EDGE)."""

    def test_unknown_when_much_of_the_income_has_no_figure(self):
        self.z.dio("a1", 700.0, 0.5), self.z.dio("a2", 300.0, None)
        self.prolaz()
        a = self.red()["a"]
        self.assertEqual((a["drzatelji"], a["drzatelji_stanje"], a["drzatelji_usd"]), (None, "nepoznato", None))

    def test_known_when_the_list_says_where_it_is_booked(self):
        self.lista[0]["drz_drugdje"] = {"a2": "a1"}
        self.z.dio("a1", 300.0, 2.0), self.z.dio("a2", 700.0, None)
        self.prolaz()
        self.assertAlmostEqual(self.red()["a"]["drzatelji"], 0.6)

    def test_a_young_project_has_no_growth(self):
        self.z.dio("b1", 1000.0, dana=45)                    # 30 days against 15: that is not growth
        self.prolaz()
        self.assertEqual((self.red()["b"]["promjena"], self.red()["b"]["smjer"]), (None, None))


class Citanje(Base):
    def test_no_database(self):
        self.assertEqual(P.citaj(NOW, self.db), {"dan": None, "ts": None, "staro": True, "projekti": [], "lanci": []})
        self.assertIsNone(P.jedan(cg="cg-a", now=NOW, path=self.db))
        self.assertEqual(P.povijest("a", path=self.db), [])
        self.assertIsNone(P.sazetak(P.citaj(NOW, self.db)))

    def test_one_token(self):
        self.lista[0]["mint"] = "Mint1"
        self.prolaz()
        self.assertEqual(P.jedan(mint="Mint1", now=NOW, path=self.db)["id"], "a")
        self.assertEqual(P.jedan(cg="cg-b", now=NOW, path=self.db)["mjesto"], 1)
        self.assertIsNone(P.jedan(mint="A", now=NOW, path=self.db))         # a symbol is not an address
        self.assertIsNone(P.jedan(now=NOW, path=self.db))

    def test_orders_keep_unknown_last(self):
        self.prolaz()
        r = P.citaj(NOW, self.db)["projekti"]
        self.assertEqual([x["id"] for x in P.poredaj(r)], ["b", "a", "c"])
        self.assertEqual([x["id"] for x in P.poredaj(r, "drzatelji")], ["a", "b", "c"])


class Popis(unittest.TestCase):
    """The hand-made list."""

    def test_shape_and_no_double_counting(self):
        p = P.popis()
        self.assertTrue(40 <= len(p) <= 65)
        for k in ("id", "simbol", "cg"):
            self.assertEqual(len({x[k] for x in p}), len(p), k)
        dijelovi = [s for x in p for s in x["dijelovi"]]
        self.assertEqual(len(dijelovi), len(set(dijelovi)))                  # one income belongs to one token
        mint = [x["mint"] for x in p if "mint" in x]
        self.assertEqual(len(mint), len(set(mint)))
        for x in p:
            self.assertIn(x["vrsta"], P.VRSTE)
            self.assertIn(x["drzatelji"], P.DRZATELJI)
            self.assertIn(x["ponuda"], P.PONUDA)
            self.assertFalse(set(x["dijelovi"]) & set(x.get("izvan", ())), x["id"])
            self.assertLessEqual(set(x.get("zavrseno", ())), set(x["dijelovi"]))
            dr = x.get("drz_drugdje", {})
            self.assertLessEqual(set(dr) | set(dr.values()), set(x["dijelovi"]))
            if "mint" in x:
                self.assertRegex(x["mint"], r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
        self.assertIn("gmx-solana", next(x for x in p if x["id"] == "gmx")["izvan"])     # that income buys another token

    def test_holders_are_unknown_where_the_source_leaves_something_out(self):
        self.assertEqual({x["id"]: x["drzatelji"] for x in P.popis() if x["id"] in ("edge", "ethfi")}, {"edge": "nepoznato", "ethfi": "nepoznato"})

    def test_the_words(self):
        for x in P.popis():
            hr, en = x["zaradjuje"]
            for t in (hr, en):
                self.assertTrue(t.endswith(".") and len(t) < 130, t)
                self.assertNotRegex(t, r"(?i)jeftin|skup[aoi]?\b|cheap|expensive|llama|coingecko|\bbuy\b|\bsell\b|kupi\b|prodaj\b")


class Odvojeno(unittest.TestCase):
    """Nothing that decides about a trade, a follow list or a switch reads the income of projects."""
    SMIJE = {"run_sched.py", "prihodi/podaci.py", "prihodi/posao.py", "prihodi/__init__.py", "scripts/seed_prihodi.py",
             "critic/deep.py"}     # only to refuse it: the next test
    STRANICE = re.compile(r"ui/[a-z0-9_]+\.py|tests/test_[a-z0-9_]+\.py|run_ui\.py")
    # pages that also start trades or hold the switches do not read it
    NIKAD = {"ui/quickbuy.py", "ui/autopilot.py", "ui/predictor.py"}

    def test_the_repository(self):
        citac = re.compile(r"\b(?:from|import) prihodi\b|prihodi\.db|PRIHODI_DB|prihodi/posao\.py")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml")):
                    p = os.path.relpath(os.path.join(d, f), ROOT)
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(p)
        self.assertEqual({p for p in tko - self.SMIJE if not self.STRANICE.fullmatch(p)}, set())
        self.assertFalse(tko & self.NIKAD)

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("prihodi.db", deep.DENY_DBS)

    def test_the_reader_has_no_network(self):
        with open(os.path.join(ROOT, "prihodi", "podaci.py"), encoding="utf-8") as f:
            self.assertNotRegex(f.read(), r"urllib|requests|http\.|INSERT|UPDATE |DELETE ")

    def test_the_schedule(self):
        j = [e for e in run_sched.VAL2 if e[0] == "prihodi"]
        self.assertEqual(j, [("prihodi", run_sched.daily_local_first, (["prihodi/posao.py", "prolaz"], 9, True, 10), "prihodi/posao.py")])


class Izvori(unittest.TestCase):
    def test_a_short_overview_is_refused(self):
        with mock.patch.object(J, "_json", return_value={"protocols": [{"slug": "x", "total30d": 1}]}):
            self.assertRaises(ValueError, J.pregled, "p")

    def test_one_price_call_through_the_apps_client(self):
        p = P.popis()
        with mock.patch.object(J.http, "cg_get_json", return_value=[{"id": x["cg"]} for x in p]) as m, mock.patch.object(J.http, "set_cg_job") as job:
            self.assertEqual(len(J.cijene(p)), len(p))
        self.assertEqual(m.call_count, 1)
        job.assert_called_once_with("prihodi")

    def test_the_day_is_zagrebs(self):
        self.assertEqual(dt.datetime.fromtimestamp(NOW, dt.timezone.utc).isoformat(), "2026-12-27T08:10:00+00:00")
        self.assertEqual(json.loads(json.dumps(P.popis()[0]))["id"], "hype")


if __name__ == "__main__":
    unittest.main()
