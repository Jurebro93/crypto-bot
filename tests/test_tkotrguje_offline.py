"""Who trades a token (25.12., kvaliteta/tkotrguje.py, ui/tkotrgujestr.py). Offline, on made-up trades and on a sample of
Jupiter's answers of 25 December 2026 (65 tokens, no wallets)."""
import json
import os
import random
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
import tracemalloc
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dugo import store as dstore  # noqa: E402
from kvaliteta import ocjena as O  # noqa: E402
from kvaliteta import tkotrguje as K  # noqa: E402
from kvaliteta import zdravlje as Z  # noqa: E402
from scripts import seed_ocjena as S  # noqa: E402
from scripts import seed_tkotrguje as ST  # noqa: E402
from tests.test_spoji_tokeni_offline import walk  # noqa: E402
from ui import coins, midcaplist, tkotrgujestr, tokenprovjere, tokens  # noqa: E402
from veliki import midcap, provjera  # noqa: E402

D, H = 86400, 3600
NOW = 1798185600 + 9 * H      # 25 December 2026, 18:00 in Zagreb
M = {k: S.mint(k) for k in S.SVI}
MI = M["VELIKI"]
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
with open(os.path.join(ROOT, "tests", "fixtures", "jup_ljudi_25_12.json"), encoding="utf-8") as _f:
    UZORAK = json.load(_f)["tokeni"]
tiho = lambda *_: None  # noqa: E731


def red(udio=0.05, ts=NOW, vol=400e3, **k):
    return {"ts": ts, "kup": vol, "prod": vol, "okup": udio * vol, "oprod": udio * vol, **k}


class Baza(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.p = os.path.join(self.d, "tkotrguje.db")


# ---------- A ---------------------------------------------------------------------------------------------------------------

class Jupiter(Baza):
    def test_both_sides(self):
        r = K.iz_jupitera({"stats24h": {"buyVolume": 60e3, "sellVolume": 40e3, "buyOrganicVolume": 1e3, "sellOrganicVolume": 9e3}})
        self.assertAlmostEqual(K.obicni([{"ts": NOW, **r}], NOW)["udio"], 0.10)

    def test_a_missing_field_is_unknown_never_zero(self):
        puno = {"buyVolume": 6e4, "sellVolume": 4e4, "buyOrganicVolume": 1e3, "sellOrganicVolume": 9e3}
        for k in puno:
            r = K.iz_jupitera({"stats24h": {a: b for a, b in puno.items() if a != k}})
            self.assertIn(None, r.values())
            self.assertIsNone(K.obicni([{"ts": NOW, **r}], NOW))
        for t in ({}, {"stats24h": None}, {"stats24h": {"buyVolume": "x"}}):
            self.assertEqual(set(K.iz_jupitera(t).values()), {None})
        self.assertEqual(K.iz_jupitera({"stats24h": {"buyOrganicVolume": 0}})["okup"], 0)

    def test_the_sample_of_today(self):
        u = []
        for t in UZORAK:
            r = K.iz_jupitera(t)
            if (r["kup"] or 0) + (r["prod"] or 0) >= 25e3:
                u.append(K.obicni([{"ts": NOW, **r}], NOW)["udio"])
        self.assertEqual(len(u), 34)
        self.assertAlmostEqual(statistics.median(u), 0.053, 2)

    def test_a_week_is_pooled_and_not_an_average_of_percents(self):
        r = [red(0.5, NOW - k * D, 10e3) for k in range(2, 5)] + [red(0.02, NOW - D, 970e3), red(0.9, NOW)]
        o = K.obicni(r, NOW)
        self.assertEqual(o["dana"], 4)
        self.assertAlmostEqual(o["udio"], (0.5 * 30 + 0.02 * 970) / 1000)
        self.assertEqual(K.obicni(r[1:], NOW)["dana"], 0)                 # three finished days: only the last 24 h
        self.assertAlmostEqual(K.obicni(r[1:], NOW)["udio"], 0.9)
        self.assertEqual(K.obicni([red(ts=NOW - k * D) for k in range(12)], NOW)["dana"], 7)

    def sat_po_sat(self, sad, udio):
        """A reading every 3 h of a sliding 24 h, through the database: the share of each hour is udio(ts)."""
        for ts in range(int(sad - 9 * D) // (3 * H) * 3 * H, int(sad) + 1, 3 * H):
            u = sum(udio(ts - i * H) for i in range(1, 25)) * 100e3
            K.upisi_jupiter([("a", {"kup": 1.2e6, "prod": 1.2e6, "okup": u / 2, "oprod": u / 2, "tx": 1, "trg": 1, "okupci": 1}, True)], ts, self.p)
        return K.citaj(sad, self.p)["red"]["a"]

    def test_no_hour_is_counted_twice(self):
        pon = NOW // D * D
        skok = lambda t: 0.6 if pon - 12 * H <= t < pon else 0.02   # noqa: E731
        dan = [self.sat_po_sat(pon + h * H, skok) for h in (1, 4, 10, 22)]
        self.assertEqual(len({round(o["udio"], 6) for o in dan}), 1)      # the same all day long
        self.assertEqual(dan[0]["dana"], 7)
        # the seven readings end at 21:00: nine of the twelve busy hours are in them
        self.assertAlmostEqual(dan[0]["udio"], (9 * 0.6 + (168 - 9) * 0.02) / 168, 4)

    def test_two_readings_close_together_overlap(self):
        pon = NOW // D * D
        r = [red(0.02, pon - k * D + H) for k in (5, 4, 3)] + [red(0.5, pon - D - 60), red(0.5, pon - D + H), red(0.5)]
        self.assertAlmostEqual(K.obicni(r, NOW)["udio"], (3 * 0.02 + 0.5) / 4, 1)
        self.assertLess(K.obicni(r, NOW)["udio"], 0.16)

    def test_the_fields_are_gone(self):
        jup = {"kup": 5e5, "prod": 5e5, "okup": 5e4, "oprod": 5e4, "tx": 1, "trg": 1, "okupci": 1}
        for k in range(7, -1, -1):
            K.upisi_jupiter([("a", jup, True)], NOW - k * D, self.p)
        self.assertAlmostEqual(K.citaj(NOW, self.p)["red"]["a"]["udio"], 0.1)
        K.upisi_jupiter([("a", dict(jup, okup=None, oprod=None), True)], NOW + 3 * H, self.p)
        self.assertNotIn("a", K.citaj(NOW + 3 * H, self.p)["red"])
        K.upisi_jupiter([("a", jup, True)], NOW + 5 * H, self.p)          # they came back
        self.assertIn("a", K.citaj(NOW + 5 * H, self.p)["red"])
        K.upisi_jupiter([("a", dict(jup, okup=None), True)], NOW + 14 * H, self.p)      # the next day began without them
        self.assertNotIn("a", K.citaj(NOW + 14 * H, self.p)["red"])

    def test_a_page_never_waits_for_a_writer(self):
        ST.jupiter(NOW, {"a": 0.1}, path=self.p)
        c = sqlite3.connect(self.p, isolation_level=None)
        c.execute("BEGIN EXCLUSIVE")
        t = time.monotonic()
        self.assertIn("a", K.citaj(NOW, self.p)["red"])
        self.assertIsNone(K.citaj_skok("a", NOW, self.p))
        self.assertLess(time.monotonic() - t, 0.5)
        c.close()

    def test_old_or_small(self):
        self.assertIsNone(K.obicni([red(ts=NOW - 25 * H)], NOW))
        self.assertIsNone(K.obicni([], NOW))
        self.assertEqual(K.obicni([red(vol=4e3)], NOW), {"udio": None, "dana": 0, "malo": True})

    def test_an_incomplete_reading_does_not_replace_a_complete_one(self):
        jup = {k: 1.0 for k in K.JUP}
        K.upisi_jupiter([("a", dict(jup, kup=5e4), True)], NOW, self.p)
        K.upisi_jupiter([("a", dict(jup, okup=None), True), ("b", dict(jup, okup=None), True)], NOW + 60, self.p)
        con = sqlite3.connect(self.p)
        self.assertEqual(con.execute("SELECT mint, ts, okup FROM jup ORDER BY mint").fetchall(), [("a", NOW, 1.0), ("b", NOW + 60, None)])
        K.upisi_jupiter([("a", dict(jup, kup=7e4), True)], NOW + 120, self.p)
        self.assertEqual(con.execute("SELECT ts, kup FROM jup WHERE mint='a'").fetchall(), [(NOW + 120, 7e4)])
        con.close()

    def test_the_comparison_needs_enough_tokens(self):
        ST.jupiter(NOW, {f"m{i}": 0.01 * i for i in range(1, 15)}, path=self.p)
        self.assertIsNone(K.citaj(NOW, self.p)["granice"])
        ST.jupiter(NOW, {f"m{i}": 0.01 * i for i in range(1, 16)}, path=self.p)
        g = K.citaj(NOW, self.p)
        self.assertAlmostEqual(g["sredina"], 0.08)
        self.assertEqual([K.mjesto(x, g["granice"]) for x in (0.01, 0.08, 0.15, None)], ["manje", "slicno", "vise", None])

    def test_no_or_broken_database(self):
        prazno = {"red": {}, "sredina": None, "granice": None}
        self.assertEqual(K.citaj(NOW, self.p), prazno)
        with open(self.p, "w") as f:
            f.write("nije baza, nego obican tekst" * 50)
        self.assertEqual(K.citaj(NOW, self.p), prazno)
        self.assertIsNone(K.citaj_skok("a", NOW, self.p))


# ---------- B: the groups --------------------------------------------------------------------------------------------------------

OD, DO = NOW // D * D - 5 * D, NOW // D * D - 5 * D + 8 * H


def nov(ts=(), **k):
    x = {"redci": [(int(t), f"s{i}", f"t{i}", "buy", 1.0) for i, t in enumerate(ts)], "prijenosi": [], "stats": {}, "oznake": (),
         "od": OD - 85 * D, "do": DO, "drzi": None}
    x["wt"] = [r[0] for r in x["redci"]]
    x.update(k)
    return x


def kupio(prije_d, kol=100.0):
    return (OD - int(prije_d * D), f"k{prije_d}", MI, "buy", kol)


def prodao(kol, prije_d=0):
    return (OD - prije_d * D + 60, f"p{prije_d}{kol}", MI, "sell", kol)


class Skupine(unittest.TestCase):
    def sk(self, x):
        return K.skupina(x, MI, OD, DO)[0]

    def test_a_hundred_trades_a_day_on_five_days(self):
        def dani(n, d):          # all inside one hour of the day, so the pause rule has no say
            return [OD - (j + 1) * D + 1000 + i * 30 for j in range(d) for i in range(n)]
        self.assertEqual(K.bot(nov(dani(100, 5))), "tempo")
        self.assertIsNone(K.bot(nov(dani(99, 5))))
        self.assertIsNone(K.bot(nov(dani(100, 4))))
        self.assertEqual(K.bot(nov(stats={"trades_per_day": 100, "history_days": 5})), "tempo")
        self.assertIsNone(K.bot(nov(stats={"trades_per_day": 400, "history_days": 1})))      # one page of trades is one day
        jedan = nov([OD - (j + 1) * D + 1000 for j in range(5) for _ in range(100)])
        jedan["redci"] = [(t, f"s{t}", f"m{i}", "buy", 1.0) for i, (t, *_r) in enumerate(jedan["redci"])]
        self.assertIsNone(K.bot(jedan))                                                      # one transaction, many tokens: one trade

    def test_no_pause_for_sleep(self):
        svaki = [OD - 6 * D + i * 2000 for i in range(int(3.1 * D / 2000))]
        self.assertEqual(K.bot(nov(svaki)), "san")
        rupa = [t for t in svaki if not 1.5 * D <= t - svaki[0] < 1.5 * D + 4 * H]
        self.assertIsNone(K.bot(nov(rupa)))
        self.assertIsNone(K.bot(nov([OD - 6 * D + i * 3000 for i in range(int(3.1 * D / 3000))])))   # 28 a day
        self.assertIsNone(K.bot(nov(svaki[:-20])))                                                    # not three days

    def test_a_hole_never_makes_a_no_sleep_bot(self):
        rg = random.Random(4)
        for _ in range(60):
            tr = sorted(rg.uniform(OD - 9 * D, OD) for _ in range(rg.choice((250, 400, 700))))
            manje = [t for t in tr if rg.random() < 0.8]
            for f in (K._bez_sna, K._tempo):
                if f(manje, 1):
                    self.assertTrue(f(tr, 1))

    def krug(self, n, dana=2, pauza=10, razlika=0.0, ostalo=0):
        r = []
        for i in range(n):
            t = OD - (1 + i % dana) * D + i * 600
            r += [(t, f"a{i}", "tok", "buy", 100.0), (t + pauza, f"b{i}", "tok", "sell", 100.0 * (1 - razlika))]
        r += [(OD - 9 * D + i * 9000, f"o{i}", f"x{i}", "buy", 1.0) for i in range(ostalo)]
        return nov(redci=r)

    def test_round_trips_within_seconds(self):
        self.assertEqual(K.bot(self.krug(5)), "krug")
        self.assertEqual(K.bot(self.krug(5, ostalo=10)), "krug")
        for x in (self.krug(1), self.krug(4), self.krug(9, dana=1), self.krug(6, pauza=31), self.krug(6, razlika=0.06), self.krug(5, ostalo=11)):
            self.assertIsNone(K.bot(x))
        obrnuto = nov(redci=[(t, s, m, {"buy": "sell", "sell": "buy"}[v], a) for t, s, m, v, a in self.krug(6)["redci"]])
        self.assertIsNone(K.bot(obrnuto))

    def test_a_hole_does_not_make_a_round_trip_bot(self):
        sve = self.krug(6, ostalo=60)
        self.assertIsNone(K.bot(sve))
        manje = dict(sve, redci=[r for r in sve["redci"] if r[1][0] != "o"])
        self.assertEqual(K.bot(manje), "krug")                            # its whole history says so
        for x in (dict(od=None, do=None), dict(od=OD - 5 * D), dict(wt=[OD - 20 * D + i * 10 for i in range(60)] + [OD - 2 * D + i * 10 for i in range(60)])):
            self.assertIsNone(K.bot(dict(manje, **x)))
        self.assertEqual(K.bot(dict(self.krug(30), od=None, do=None)), "krug")      # so many that nothing unread explains them
        self.assertIsNone(K.bot(dict(self.krug(29), od=None, do=None)))

    def test_labels(self):
        self.assertEqual(K.bot(nov(oznake=["mev"])), "mev")
        self.assertIsNone(K.bot(nov(oznake=["bot", "sniper"])))       # these labels also mean "holds for seconds"

    def test_a_bot_needs_no_history_the_others_do(self):
        self.assertEqual(self.sk(nov(oznake=["mev"], od=None, do=None)), K.BOT)
        for x in (dict(od=None, do=None), dict(od=None), dict(od=OD - 59 * D), dict(do=OD - 60), dict(do=OD - 29 * D)):
            self.assertEqual(self.sk(nov([OD - D], **x)), K.NE_ZNAMO)
        self.assertEqual(self.sk(nov([OD - D])), K.POVREMENI)
        self.assertEqual(self.sk(nov([OD - 20 * D], osoba=False)), K.NIJE_OSOBA)

    def test_a_fast_wallet_with_a_hole_in_its_history(self):
        x = nov([OD - 20 * D + i * 10 for i in range(60)] + [OD - 2 * D + i * 10 for i in range(60)])
        self.assertEqual(K.skupina(x, MI, OD, DO), (K.NE_ZNAMO, "rupa"))

    def test_active_or_occasional(self):
        self.assertEqual(self.sk(nov([OD - 2 * D + i * 1000 for i in range(90)])), K.AKTIVNI)
        self.assertEqual(self.sk(nov([OD - 2 * D + i * 1000 for i in range(89)])), K.POVREMENI)
        self.assertEqual(self.sk(nov([OD - i * D for i in range(1, 16)])), K.AKTIVNI)
        self.assertEqual(self.sk(nov([OD - i * D for i in range(1, 15)])), K.POVREMENI)
        self.assertEqual(self.sk(nov([OD - 50 * D + i * 1000 for i in range(90)])), K.POVREMENI)      # long ago

    def test_a_long_term_holder(self):
        self.assertEqual(self.sk(nov(redci=[kupio(60)])), K.DUGOROCNI)
        self.assertEqual(self.sk(nov(redci=[kupio(59)])), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[kupio(80), prodao(30.0)])), K.DUGOROCNI)          # sells a part in the jump
        self.assertEqual(self.sk(nov(redci=[kupio(70), prodao(49.0)])), K.DUGOROCNI)
        self.assertEqual(self.sk(nov(redci=[kupio(70), prodao(50.0)])), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[kupio(70)], prijenosi=[(OD - D, MI, -90.0)])), K.POVREMENI)      # sent away
        self.assertEqual(self.sk(nov(redci=[prodao(5.0)], drzi=(OD - 200 * D, 100.0, DO))), K.DUGOROCNI)
        self.assertEqual(self.sk(nov(redci=[prodao(100.0)], drzi=(OD - 200 * D, 100.0, DO))), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[prodao(5.0)], prijenosi=[(OD - 70 * D, MI, 100.0)])), K.NE_ZNAMO)  # a gift
        self.assertEqual(self.sk(nov(redci=[prodao(5.0)], drzi=(OD - 200 * D, 100.0, DO), od=None)), K.NE_ZNAMO)

    def test_an_old_crumb_is_not_a_holding(self):
        skok = (OD + 60, "sk", MI, "buy", 1e6)
        self.assertEqual(self.sk(nov(redci=[kupio(70, 1.0), skok])), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[kupio(70), prodao(100.0, 50), (OD + 90, "sk", MI, "buy", 1000.0)])), K.POVREMENI)     # sold it all, came back
        self.assertEqual(self.sk(nov(redci=[kupio(70, 1.0), kupio(30, 1e6), prodao(4e5)])), K.POVREMENI)     # what it sells is the new part
        self.assertEqual(self.sk(nov(redci=[kupio(70, 1.0), kupio(30, 1e6), prodao(0.5)])), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[skok], drzi=(OD - 70 * D, 1.0, OD - D))), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[skok], drzi=(OD - 70 * D, 1.0, DO))), K.NE_ZNAMO)         # does not add up
        self.assertEqual(self.sk(nov(redci=[kupio(70), (OD + 60, "sk", MI, "buy", 50.0)])), K.DUGOROCNI)      # adds a little

    def test_a_sale_without_an_amount_is_not_a_sale_of_nothing(self):
        r = [kupio(70), (OD - 9 * D, "c", MI, "sell", None), (OD + 60, "sk", MI, "buy", 1.0)]
        self.assertEqual(K.skupina(nov(redci=r), MI, OD, DO), (K.NE_ZNAMO, "kolicina"))
        self.assertEqual(self.sk(nov(redci=[r[0], (OD - 9 * D, "c", "drugi", "sell", None), r[2]])), K.DUGOROCNI)      # of another token

    def test_what_we_did_not_read_is_unknown(self):
        prodaja = prodao(1e6)
        self.assertEqual(K.skupina(nov(redci=[prodaja], od=OD - 35 * D), MI, OD, DO), (K.NE_ZNAMO, "povijest"))
        self.assertEqual(K.skupina(nov(redci=[prodaja]), MI, OD, DO), (K.NE_ZNAMO, "manjak"))          # sells what we never saw it get
        x = [kupio(70), (OD + 60, "sk", MI, "buy", 1.0)]
        self.assertEqual(K.skupina(nov(redci=x, do=OD - 29 * D), MI, OD, DO), (K.NE_ZNAMO, "zastarjelo"))
        self.assertEqual(K.skupina(nov(redci=x, do=OD), MI, OD, DO), (K.NE_ZNAMO, "zastarjelo"))       # trades after the reading ended
        self.assertEqual(self.sk(nov(redci=x, do=OD + 60)), K.DUGOROCNI)


# ---------- B: the coverage -----------------------------------------------------------------------------------------------------

class Pokrivenost(unittest.TestCase):
    W = (0, 4 * H, H)

    def p(self, dio, faktor=1.0, n=400, nov_=50, sv=None):
        sv = sv or {t * H: (1.0, 1.0, 1.0, 1.0, 1000.0) for t in range(4)}
        return K.pokrivenost([(i * 36 % (4 * H), f"w{i % nov_}", dio * 4000 / n, dio * 40 / n) for i in range(n)], sv, self.W, faktor)

    def test_the_limit_and_the_other_pools(self):
        self.assertEqual(self.p(0.59)["razlog"], "malo_procitano")
        self.assertIsNone(self.p(0.61)["razlog"])
        self.assertEqual(self.p(0.9, faktor=2)["razlog"], "malo_procitano")
        self.assertAlmostEqual(self.p(0.9, faktor=1.2)["udio"], 0.75)
        self.assertEqual(self.p(1.16)["razlog"], "ne_slaze")
        self.assertEqual(self.p(0.9, faktor=None)["razlog"], "bez_faktora")
        self.assertEqual(self.p(0.9, n=199)["razlog"], "malo_tradeova")
        self.assertEqual(self.p(0.9, nov_=29)["razlog"], "malo_novcanika")

    def test_a_missing_candle_stops_it(self):
        self.assertEqual(self.p(0.9, sv={t * H: (1, 1, 1, 1, 1000.0) for t in (0, 1, 3)})["razlog"], "bez_svijeca")

    def test_whole_bars_only(self):
        self.assertEqual(K.prozor(H + 1, 9 * H + 5), (2 * H, 9 * H, H))
        self.assertEqual(K.prozor(10, 4 * H), (900, 4 * H, 900))
        self.assertIsNone(K.prozor(10, 3 * H))
        t = K.pokrivenost([(5 * H, "a", 9e9, 9e7), (-1, "b", 9e9, 9e7), (1, "c", 100.0, 1.0)], {t * H: (1, 1, 1, 1, 100.0) for t in range(4)}, self.W, 1)
        self.assertEqual((t["n"], t["udio"]), (1, 0.25))

    def test_the_cheap_start_of_a_rising_bar(self):
        """Only the first 30 % of each bar was read. The price inside a bar goes up in a line or ever faster."""
        for puta in (1, 1.3, 2, 3, 5):
            for put in (lambda x: 1 + (puta - 1) * x, lambda x: puta ** x):   # noqa: B023
                sv, tr = {}, []
                for b in range(6):
                    p0 = 1e-3 * puta ** b
                    sv[b * H] = (p0, p0 * puta, p0, p0 * puta, 300 * 10.0)
                    for i in range(90):
                        px = p0 * put(i / 300)
                        tr.append((b * H + i * 12, f"w{i % 60}", 10.0 / px, 10.0 / (150 + b)))      # SOL moves too
                p = K.pokrivenost(tr, sv, (0, 6 * H, H), 1.0)
                self.assertAlmostEqual(p["udio"], 0.30, delta=0.015)
                self.assertEqual(p["razlog"], "malo_procitano")

    def test_shares_are_of_the_whole_volume(self):
        for dio in (0.7, 1.1):
            p = self.p(dio, nov_=4)
            u = K.udjeli(p, {"w0": K.BOT, "w1": K.NE_ZNAMO, "w2": K.NIJE_OSOBA, "w3": K.AKTIVNI})
            self.assertAlmostEqual(sum(u.values()), 1.0, 3)
            self.assertAlmostEqual(u[K.BOT], min(dio, 1) / 4, 2)
            self.assertAlmostEqual(u[K.NE_ZNAMO], min(dio, 1) / 4 + max(0, 1 - dio), 2)


# ---------- the job and the pages, on the seeded databases --------------------------------------------------------------------------

class SaBazama(Baza):
    @classmethod
    def setUpClass(cls):
        cls.uzorak = tempfile.mkdtemp(dir=TMP)
        cls.addClassCleanup(shutil.rmtree, cls.uzorak, True)
        env = {**S.okolina(cls.uzorak), **ST.okolina(cls.uzorak)}
        with mock.patch.dict(os.environ, env), mock.patch.object(dstore, "DB", env["DUGO_DB"]), mock.patch.object(coins, "DB", env["PUBLIC_DB"]):
            S.seed(cls.uzorak, NOW)
            with mock.patch.object(O, "provjere"):
                O.prolaz(NOW, log=tiho)

    def setUp(self):
        super().setUp()
        for f in os.listdir(self.uzorak):
            shutil.copy(os.path.join(self.uzorak, f), self.d)
        env = {**S.okolina(self.d), **ST.okolina(self.d)}
        for x in (mock.patch.dict(os.environ, env), mock.patch.object(dstore, "DB", env["DUGO_DB"]), mock.patch.object(coins, "DB", env["PUBLIC_DB"])):
            x.start()
            self.addCleanup(x.stop)
        self.log = []

    def sve(self, udio=0.034, **k):
        ST.jupiter(NOW, {m: 0.02 + 0.01 * i for i, m in enumerate(M.values())} | {MI: udio})
        return ST.skok(self.d, MI, NOW, **k)

    def prolaz(self, **k):
        return self.prolaz_u(NOW, **k)

    def prolaz_u(self, now, **k):
        return K.prolaz(now, log=self.log.append, **k)

    def skokovi(self):
        con = sqlite3.connect(self.p)
        try:
            return con.execute("SELECT eid, pokrivenost, faktor, razlog, udjeli FROM skok").fetchall()
        finally:
            con.close()

    def q(self, baza, *sql):
        con = sqlite3.connect(os.path.join(self.d, baza))
        for s in sql:
            con.execute(*s) if isinstance(s, tuple) else con.execute(s)
        con.commit()
        con.close()


class Posao(SaBazama):
    def test_the_groups_of_one_jump(self):
        eid = self.sve()
        self.assertTrue(self.prolaz())
        (e, pok, f, razlog, u), = self.skokovi()
        self.assertEqual((e, razlog, f), (eid, None, 1.0))
        self.assertAlmostEqual(pok, 0.75, 2)
        u = json.loads(u)
        self.assertAlmostEqual(sum(u.values()), 1, 3)
        self.assertGreater(u["bot"], u["aktivni"])
        for k in (*K.SKUPINE, K.NE_ZNAMO):
            self.assertGreater(u[k], 0)
        self.assertIn("bot 2 (tempo 0, san 0, krug 2, mev 0), aktivni 40, povremeni 40, dugoročni 10, ne znamo 40", " ".join(self.log))
        self.log.clear()
        with mock.patch.object(K.Izvori, "trgovine", side_effect=AssertionError):      # one jump is worked out once
            self.assertTrue(self.prolaz())

    def test_no_address_is_kept(self):
        self.sve()
        self.prolaz()
        con = sqlite3.connect(self.p)
        t = "\n".join(con.iterdump()) + " ".join(self.log)
        con.close()
        for a in ("bot1", "akt0", "drz0", "nez0"):
            self.assertNotIn(ST.adresa(a), t)

    def test_too_little_read_shows_nothing(self):
        self.sve(procitano=0.4)
        self.prolaz()
        self.assertEqual(self.skokovi()[0][3], "malo_procitano")
        self.assertIsNone(K.citaj_skok(MI, NOW))

    def test_the_other_pools_count(self):
        eid = self.sve()
        self.q("tkotrguje.db", "UPDATE jup SET kup=kup*3, prod=prod*3")
        self.prolaz()
        (e, pok, f, razlog, _u), = self.skokovi()
        self.assertEqual((e, razlog), (eid, "malo_procitano"))
        self.assertAlmostEqual(f, 3, 1)

    def test_a_missing_source_is_tried_again(self):
        self.sve()
        self.q("midcap.db", ("DELETE FROM c1h WHERE token=? AND ts > ?", (MI, NOW - 25 * H)))
        self.prolaz()
        self.assertEqual(self.skokovi()[0][3], "bez_faktora")
        ST.skok_svijece(self.d, MI, NOW)
        self.prolaz()
        self.assertIsNone(self.skokovi()[0][3])

    def test_the_other_pools_are_known_whatever_the_age_of_the_candles(self):
        """28.12.: the hourly candles come once in 36 hours. The morning job compares them with Jupiter's reading of the same 24 hours, not with the newest."""
        jutro = NOW // D * D + 5 * H + 2700                                                      # 06:45 in Zagreb
        sat = lambda t: 1e5 * (1 + t // D % 3) / 24                                               # noqa: E731    every day trades differently
        for ts in range(jutro - 5 * D, jutro, 3 * H):                                             # read every 3 hours; the last one of each day is kept
            svi = (3 if ts < jutro - 12 * H else 2) * sum(sat(ts - k * H) for k in range(1, 25))  # this pool has a third of the trading, since last evening a half
            K.upisi_jupiter([(MI, {**dict.fromkeys(K.JUP, 1), "kup": svi, "prod": 0.0}, True)], ts, self.p)
        con, dobio = midcap.connect(os.path.join(self.d, "midcap.db")), []
        self.addCleanup(con.close)
        with mock.patch.object(K.Izvori, "dogadjaji", return_value={MI: ("e", (0, 4 * H, H))}), \
                mock.patch.object(K, "pokrivenost", side_effect=lambda _t, _s, _w, f: dobio.append(f) or {"udio": None, "usd": {}, "n": 0, "razlog": "bez_faktora"}):
            for zadnja in range(jutro // H * H, jutro - 38 * H, -H):
                con.execute("DELETE FROM c1h WHERE token=?", (MI,))
                con.executemany("INSERT INTO c1h VALUES (?,?,1,1,1,1,?)", [(MI, t, sat(t)) for t in range(zadnja, zadnja - 80 * H, -H)])
                con.commit()
                self.assertTrue(self.prolaz_u(jutro))
            self.assertEqual(len(dobio), 38)
            self.assertNotIn(None, dobio)
            self.assertAlmostEqual(dobio[0], 2, delta=0.1)                                         # fresh candles: the newest reading
            self.assertLess(max(min(abs(f / x - 1) for x in (2, 3)) for f in dobio), 0.25)
            con.execute("DELETE FROM c1h WHERE token=? AND ts > ?", (MI, jutro - 70 * H))          # nothing for three days: not known
            con.commit()
            self.assertTrue(self.prolaz_u(jutro))
            self.assertIsNone(dobio[-1])

    def test_an_exchange_and_a_relayer_are_not_people(self):
        self.sve()
        self.q("holderi.db", ("INSERT INTO snap VALUES (?,?,1,?,'x',1,1,'exchange','')", (MI, NOW, ST.adresa("akt0"))))
        self.q("insajderi.db", *[("UPDATE i2_trades SET payer=? WHERE wallet=?", (ST.adresa("akt1"), ST.adresa(f"nez{i}"))) for i in range(5)])
        self.prolaz()
        self.assertIn("aktivni 38,", " ".join(self.log))
        self.assertIn("nije osoba 2", " ".join(self.log))

    def test_one_transaction_from_two_sources_is_one_trade(self):
        self.sve()
        a = ST.adresa("pov0")
        con = sqlite3.connect(os.path.join(self.d, "insajderi.db"))
        r = con.execute("SELECT sig, wallet, mint, side, ts, sol FROM i2_trades WHERE wallet=?", (a,)).fetchall()
        con.close()
        self.q("hype.db", "CREATE TABLE chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL, PRIMARY KEY (sig, mint))",
               *[("INSERT INTO chain_trades VALUES (?,?,?,?,?,?)", x) for x in r], ("INSERT INTO chain_trades VALUES ('novi',?,'m','buy',?,1)", (a, NOW)))
        self.q("wallets.db", *[("INSERT INTO wallet_trades VALUES (?,?,?,?,?,?,?)", (a, s, ts, m, 1.0, -sol, "buy")) for s, _w, m, _v, ts, sol in r])
        iz = K.Izvori(K.putevi(), NOW, 1e18)
        try:
            iz.ucitaj_pracene([(MI, *iz.dogadjaji({MI})[MI])])
            x = dict(iz.novcanici([a], MI))[a]
        finally:
            iz.close()
        self.assertEqual(len(x["redci"]), 12 + 2 + 1)
        self.assertEqual([r[4] for r in x["redci"] if r[1] == "novi"], [None])      # no amount there: unknown, not 0
        self.assertEqual(len({r[1] for r in x["redci"]}), 15)

    def test_a_token_for_token_swap_is_a_trade_and_a_gift_is_not(self):
        self.sve()
        a = ST.adresa("zam")
        self.q("wallets.db", ("INSERT INTO wallet_trades VALUES (?,'z',1,'A',5,0,'transfer_in')", (a,)), ("INSERT INTO wallet_trades VALUES (?,'z',1,'B',-7,0,'transfer_out')", (a,)),
               ("INSERT INTO wallet_trades VALUES (?,'g',2,'C',9,0,'transfer_in')", (a,)))
        iz = K.Izvori(K.putevi(), NOW, 1e18)
        try:
            x = dict(iz.novcanici([a], MI))[a]
        finally:
            iz.close()
        self.assertEqual(sorted(r[2:] for r in x["redci"]), [("A", "buy", 5), ("B", "sell", 7)])
        self.assertEqual(x["prijenosi"], [(2, "C", 9)])

    def test_a_locked_source_changes_nothing(self):
        self.sve()
        prava = K._q

        def zakljucano(con, sql, args=()):
            if "wallet_trades" in sql:
                raise sqlite3.OperationalError("database is locked")
            return prava(con, sql, args)
        with mock.patch.object(K, "_q", zakljucano):
            self.assertFalse(self.prolaz())
        self.assertEqual(self.skokovi(), [])

    def test_the_time_limit(self):
        self.sve()
        self.assertTrue(self.prolaz(rok_s=-1))
        self.assertEqual(self.skokovi(), [])
        self.assertIn("ostalo sutra", " ".join(self.log))

    def praceni(self, n, *jos):
        self.q("hype.db", "CREATE TABLE chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL, PRIMARY KEY (sig, mint))",
               ("WITH RECURSIVE r(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM r WHERE i < ?) INSERT INTO chain_trades "
                "SELECT printf('%088d', i), printf('%044d', i % 500), 'm', 'buy', ? - i, 1 FROM r", (n, NOW)),
               *[("INSERT INTO chain_trades VALUES (?,?,?,?,?,1)", x) for x in jos])

    def test_the_followed_wallets_are_not_loaded_whole(self):
        self.sve()
        a = ST.adresa("drz0")
        self.praceni(60_000, ("prodaja", a, MI, "sell", NOW - 110 * H))
        self.assertTrue(self.prolaz())      # imports and caches are paid before the measurement
        self.assertIn("dugoročni 9, ne znamo 41 (povijest 40, zastarjelo 0, rupa 0, količina 1", " ".join(self.log))
        os.remove(self.p)
        ST.jupiter(NOW, {MI: 0.03})
        tracemalloc.start()
        try:
            self.prolaz()
            self.assertLess(tracemalloc.get_traced_memory()[1], 12e6)      # the whole table is over 20 MB
        finally:
            tracemalloc.stop()
        self.assertRegex(" ".join(self.log), r"najviše memorije \d+ MB")

    def test_histories_are_read_and_dropped_in_parts(self):
        self.sve()
        iz = K.Izvori(K.putevi(), NOW, 1e18)
        try:
            with mock.patch.dict(K.PRAG, {"skup": 10}), mock.patch.object(iz, "_skup", wraps=iz._skup) as f:
                g = iz.novcanici([ST.adresa(f"akt{i}") for i in range(40)], MI)
                next(g)
                self.assertEqual(f.call_count, 1)
                self.assertEqual(len(list(g)), 39)
                self.assertEqual(f.call_count, 4)
        finally:
            iz.close()

    def test_a_slow_scan_of_the_followed_wallets_does_not_stop_the_rest(self):
        self.sve()
        self.praceni(10)
        prava = K._q

        def sporo(con, sql, args=()):
            if "FROM chain_trades" in sql:
                time.sleep(1.2)
                raise K.Rok
            return prava(con, sql, args)
        with mock.patch.object(K, "_q", sporo):
            self.assertTrue(self.prolaz(rok_s=1.0))
        self.assertIsNone(self.skokovi()[0][3])
        self.assertIn("nisu pročitani na vrijeme", " ".join(self.log))

    def test_a_long_query_is_cut_at_the_limit(self):
        self.sve()
        iz = K.Izvori(K.putevi(), NOW, time.monotonic() + 0.2)
        t = time.monotonic()
        try:
            with self.assertRaises(K.Rok):
                K._q(iz.con["insajderi"], "WITH RECURSIVE r(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM r) SELECT COUNT(*) FROM r")
        finally:
            iz.close()
        self.assertLess(time.monotonic() - t, 2)

    def test_a_heavy_jump_lets_the_others_go_first(self):
        tezak = self.sve()
        laksi = ST.skok(self.d, M["STARI"], NOW, t0=(NOW // H - 200) * H)
        prava, redom = K.Izvori.trgovine, []

        def trgovine(iz, m, w):
            redom.append(m)
            if m == MI:
                raise K.Rok
            return prava(iz, m, w)
        with mock.patch.object(K.Izvori, "trgovine", trgovine):
            for _ in range(2):
                self.assertTrue(self.prolaz())
        self.assertEqual(redom, [MI, M["STARI"], MI])      # the second pass starts with the other one
        self.assertEqual({r[0]: r[3] for r in self.skokovi()}[tezak], K.VRIJEME)
        self.assertNotEqual({r[0]: r[3] for r in self.skokovi()}[laksi], K.VRIJEME)
        self.assertIsNone(K.citaj_skok(MI, NOW))
        self.prolaz()
        self.assertIsNotNone(K.citaj_skok(MI, NOW))

    def test_histories_read_later_are_used(self):
        self.sve()
        self.q("wallets.db", "UPDATE wallets SET last_tx_ts = last_tx_ts - 86400 * 9")
        with mock.patch.dict(K.PRAG, {"razvrstano": 0.5}):      # the two bots alone are over a third
            self.prolaz()
        self.assertEqual(self.skokovi()[0][3], "malo_razvrstano")
        self.q("wallets.db", "UPDATE wallets SET last_tx_ts = last_tx_ts + 86400 * 9")
        self.prolaz()
        self.assertIsNone(self.skokovi()[0][3])

    def test_it_writes_only_its_own_database(self):
        def otisak():
            out = {}
            for f in sorted(os.listdir(self.d)):
                if f.endswith(".db") and f != "tkotrguje.db":
                    con = sqlite3.connect(os.path.join(self.d, f))
                    out[f] = hash("\n".join(con.iterdump()))
                    con.close()
            return out
        self.sve()
        prije = otisak()
        self.prolaz()
        self.assertEqual(otisak(), prije)


# ---------- the collector -----------------------------------------------------------------------------------------------------------

class Kolektor(Baza):
    def krug(self, smetnja=None):
        d = tempfile.mkdtemp(dir=self.d)
        put, zahtjevi = os.path.join(d, "t.db"), []
        con = midcap.connect(os.path.join(d, "midcap.db"))
        for i, t in enumerate(UZORAK):
            con.execute("INSERT INTO tokens (mint, id, symbol, pool, dex, mcap, liq, vol24, created_ts, first_ts, last_ts, src, member) "
                        "VALUES (?,?,?,?,'raydium',?,1e6,1e6,?,?,?,'t',1)", (t["id"], i, t["symbol"], "P", t["mcap"], NOW - 900 * D, NOW, NOW))
        con.commit()

        def dohvat(mints):
            zahtjevi.append(tuple(mints))
            return [t for t in UZORAK if t["id"] in mints]
        with mock.patch.dict(os.environ, {"TKOTRGUJE_DB": put}):
            if smetnja:
                smetnja(put)
            log = []
            provjera.prolaz(con, NOW, log=log.append, dohvat=dohvat, popis=[])
        r = con.execute("SELECT * FROM zdravlje ORDER BY mint").fetchall()
        con.close()
        return zahtjevi, r, put, log

    def test_no_extra_request_and_the_same_verdicts(self):
        with mock.patch.object(K, "upisi_jupiter"):
            bez = self.krug()
        s = self.krug()
        self.assertEqual(s[:2], bez[:2])
        self.assertGreater(len(s[1]), 60)
        con = sqlite3.connect(s[2])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM jup").fetchone()[0], len(UZORAK))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM jup WHERE okup IS NULL OR oprod IS NULL OR kup IS NULL OR prod IS NULL").fetchone()[0],
                         sum(not all(k in t["stats24h"] for k in ("buyVolume", "sellVolume", "buyOrganicVolume", "sellOrganicVolume")) for t in UZORAK))
        zdravi = {r[0] for r in s[1] if Z.ZDRAV in r}
        self.assertLessEqual({m for (m,) in con.execute("SELECT mint FROM jup WHERE popis=1")}, zdravi)
        con.close()

    def test_a_locked_database_does_not_stop_the_collector(self):
        drzi = []

        def zakljucaj(put):
            K.connect(put).close()
            c = sqlite3.connect(put, isolation_level=None)
            c.execute("BEGIN EXCLUSIVE")
            drzi.append(c)
        _z, r, _p, log = self.krug(zakljucaj)
        drzi[0].close()
        self.assertGreater(len(r), 60)
        self.assertEqual(sum("Jupiterov udio nije zapisan" in x for x in log), 1)


# ---------- the pages -----------------------------------------------------------------------------------------------------------------

class Stranice(SaBazama):
    def popis(self):
        with mock.patch.object(tokens.time, "time", lambda: NOW):
            return tokens.page({"t": "najveci"}, now=NOW, d=midcaplist.load(NOW), raspon=[], ocj=O.citaj(NOW))[1]

    def test_two_bars_never_added(self):
        self.sve()
        self.prolaz()
        h, ima = tkotrgujestr.blok(MI, NOW)
        self.assertTrue(ima)
        for x in ("Obični ljudi: oko 3\u00a0% prometa (procjena)", "Ordinary people: about 3% of trading (estimate)", "manje nego kod većine",
                  "less than most tokens", "zadnjih 7 dana", "Izgleda kao bot", "Long-term holder", "ne zbraja se s gornjim", "Pročitali smo oko 75\u00a0%", "We read about 75%"):
            self.assertIn(x, h)
        self.assertEqual(h.count("class=tko-b"), 4)      # two bars, two languages
        bez, _ = tkotrgujestr.blok(MI, NOW, usporedba=False)      # 27.12.: the score's card already says its place
        self.assertNotRegex(bez, "nego kod većine|than most tokens")
        self.assertIn("Obični ljudi: oko 3", bez)
        hr = re.sub(r"<style.*?</style>", "", h, flags=re.S)
        for x in ("lažn", "prevar", "fake", "scam", "prag", "krediti", ST.adresa("bot1"), MI):
            self.assertNotIn(x, hr.lower() if x.islower() else hr)

    def test_only_the_first_part_or_nothing(self):
        self.sve(procitano=0.3)
        self.prolaz()
        h, _ = tkotrgujestr.blok(MI, NOW)
        self.assertIn("Koji su novčanici botovi, za ovaj token ne znamo.", h)
        self.assertNotIn("Kako prepoznajemo", h)
        h, ima = tkotrgujestr.blok("nepoznat", NOW)
        self.assertFalse(ima)
        self.assertIn("Ne znamo tko trguje ovim tokenom.", h)
        self.assertNotIn("%", re.sub(r"<style.*?</style>", "", h, flags=re.S))
        os.remove(self.p)
        self.assertEqual(tkotrgujestr.blok(MI, NOW), ("", False))

    def test_the_days_that_were_read_are_printed(self):
        for dana, hr, en in ((8, "Mjereno: zadnjih 7 dana.", "Measured: last 7 days."), (5, "Mjereno: 4 od zadnjih 7 dana.", "Measured: 4 of the last 7 days."),
                             (4, "Mjereno: zadnja 24 h.", "Measured: last 24 h.")):
            if os.path.exists(self.p):
                os.remove(self.p)
            ST.jupiter(NOW, {MI: 0.05}, dana=dana)
            h, _ = tkotrgujestr.blok(MI, NOW)
            self.assertIn(hr, h)
            self.assertIn(en, h)

    def test_words_of_a_share(self):
        self.assertEqual([tkotrgujestr.posto(x, "en") for x in (0.0, 0.0099, 0.01, 0.157)], ["less than 1%", "less than 1%", "about 1%", "about 16%"])

    def test_looks_real_is_not_printed_beside_it(self):
        from topcheck import promet
        par = {"pairCreatedAt": (NOW - 900 * D) * 1000}
        with mock.patch.object(promet, "zabiljezi") as z, mock.patch.object(Z, "smije_stvaran", return_value=True):
            for o, tekst in (({"ocjena": "stvaran", "n24": 900}, ""), ({"ocjena": "umjetan", "vrsta": "sat", "puta": 9, "prosjek": 5}, "Promet se vrti u krug.")):
                with mock.patch.object(promet, "ocijeni", return_value=o):
                    h = tokenprovjere.promet_html(MI, par, now=NOW, udio=True)
                    self.assertIn(tekst, h) if tekst else self.assertEqual(h, "")
                    self.assertTrue(tokenprovjere.promet_html(MI, par, now=NOW))
            self.assertEqual(z.call_count, 4)      # the measurement goes on

    def test_the_list(self):
        prije = self.popis()
        self.assertNotIn("data-lj", re.sub(r"<style.*?</style>", "", prije, flags=re.S))
        self.assertNotIn('data-k="lj"', prije)
        ST.jupiter(NOW, {m: 0.02 + 0.01 * i for i, m in enumerate(M.values())} | {MI: 0.034, M["STARI"]: None, M["MIRNI"]: 0.004})
        h = self.popis()
        self.assertIn('data-k="lj"', h)
        self.assertEqual(re.findall(r'data-oc="(\d+)"', h), re.findall(r'data-oc="(\d+)"', prije))      # the order stays the score's
        r = {m: x for m, x in re.findall(r'<a class="mc-r[^>]*href="/token/([^"]+)"(.*?)</a>', h)}
        self.assertIn('data-lj="3.4"', r[MI])
        self.assertIn("ljudi oko 3\u00a0%", r[MI])
        self.assertNotIn("data-lj", r[M["STARI"]])
        self.assertIn(">ne znamo<", r[M["STARI"]])
        self.assertNotIn("ljudi", r[M["STARI"]])
        self.assertIn("je procjena", h)
        fali, en = walk(h)
        self.assertEqual([x for x in fali if "ljud" in x.lower()], [])
        self.assertIn("people about 3%", en)
        for x in (">about 3%<", ">less than 1%<", ">unknown<", "is an estimate"):
            self.assertIn(x, en)
        self.assertNotRegex(en, ">(oko|manje od|ne znamo)")


# ---------- nothing that trades reads it --------------------------------------------------------------------------------------------------

class Odvojeno(unittest.TestCase):
    SMIJE = {"kvaliteta/tkotrguje.py", "ui/tkotrgujestr.py", "veliki/provjera.py", "run_sched.py", "critic/deep.py", "scripts/seed_tkotrguje.py",
             "tests/test_tkotrguje_offline.py", "tests/test_znacajke_spoj_offline.py",
             "ops/skupine.py"}      # 28.12.: it only names the job, for the day's shares
    STRANICE = {"ui/tkotrgujestr.py", "ui/tokens.py", "ui/pages.py", "ui/tokenprovjere.py", "tests/test_tkotrguje_offline.py",
                "tests/test_prihodi_stranice_offline.py"}

    def test_the_repository(self):
        tko, stranice = set(), set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                if f.endswith((".py", ".sh", ".yaml", ".yml")):
                    p = os.path.relpath(os.path.join(d, f), ROOT)
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        t = x.read()
                    if re.search(r"\btkotrguje\b|TKOTRGUJE_DB", t):
                        tko.add(p)
                    if "tkotrgujestr" in t:
                        stranice.add(p)
        self.assertLessEqual(tko - self.STRANICE, self.SMIJE)
        self.assertLessEqual(stranice, self.STRANICE | self.SMIJE)

    def test_the_collector_only_writes_it(self):
        with open(os.path.join(ROOT, "veliki", "provjera.py"), encoding="utf-8") as f:
            self.assertEqual(set(re.findall(r"tkotrguje\.(\w+)\(", f.read())), {"iz_jupitera", "upisi_jupiter"})

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("tkotrguje.db", deep.DENY_DBS)

    def test_the_job_is_scheduled(self):
        import run_sched
        self.assertIn("tkotrguje", [j[0] for j in run_sched.JOBS])


if __name__ == "__main__":
    unittest.main()
