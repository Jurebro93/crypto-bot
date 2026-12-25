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
        r = [red(0.5, NOW - k * D, 10e3) for k in range(1, 4)] + [red(0.02, NOW, 970e3)]
        o = K.obicni(r, NOW)
        self.assertEqual(o["dana"], 4)
        self.assertAlmostEqual(o["udio"], (0.5 * 30 + 0.02 * 970) / 1000)
        self.assertEqual(K.obicni(r[1:], NOW)["dana"], 0)                 # three days: only the last one
        self.assertAlmostEqual(K.obicni(r[1:], NOW)["udio"], 0.02)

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

    def test_labels(self):
        self.assertEqual(K.bot(nov(oznake=["mev"])), "mev")
        self.assertIsNone(K.bot(nov(oznake=["bot", "sniper"])))       # these labels also mean "holds for seconds"

    def test_a_bot_needs_no_history_the_others_do(self):
        self.assertEqual(self.sk(nov(oznake=["mev"], od=None, do=None)), K.BOT)
        for x in (dict(od=None, do=None), dict(od=None), dict(od=DO - 29 * D), dict(do=OD - 31 * D)):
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
        self.assertEqual(self.sk(nov(redci=[kupio(70), prodao(24.0)])), K.DUGOROCNI)
        self.assertEqual(self.sk(nov(redci=[kupio(70), prodao(25.0)])), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[kupio(70)], prijenosi=[(OD - D, MI, -90.0)])), K.POVREMENI)      # sent away
        self.assertEqual(self.sk(nov(redci=[prodao(5.0)], drzi=(OD - 200 * D, 100.0))), K.DUGOROCNI)
        self.assertEqual(self.sk(nov(redci=[prodao(50.0)], drzi=(OD - 200 * D, 100.0))), K.POVREMENI)
        self.assertEqual(self.sk(nov(redci=[prodao(5.0)], prijenosi=[(OD - 70 * D, MI, 100.0)])), K.NE_ZNAMO)  # a gift
        self.assertEqual(self.sk(nov(redci=[prodao(5.0)], drzi=(OD - 200 * D, 100.0), od=None)), K.NE_ZNAMO)


# ---------- B: the coverage -----------------------------------------------------------------------------------------------------

class Pokrivenost(unittest.TestCase):
    W = (0, 4 * H, H)

    def p(self, dio, faktor=1.0, n=400, nov_=50, sv=None):
        sv = sv or {t * H: (1.0, 1.0, 1.0, 1000.0) for t in range(4)}
        return K.pokrivenost([(i * 36 % (4 * H), f"w{i % nov_}", dio * 4000 / n) for i in range(n)], sv, self.W, faktor)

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
        self.assertEqual(self.p(0.9, sv={t * H: (1, 1, 1, 1000.0) for t in (0, 1, 3)})["razlog"], "bez_svijeca")

    def test_whole_bars_only(self):
        self.assertEqual(K.prozor(H + 1, 9 * H + 5), (2 * H, 9 * H, H))
        self.assertEqual(K.prozor(10, 4 * H), (900, 4 * H, 900))
        self.assertIsNone(K.prozor(10, 3 * H))
        t = K.pokrivenost([(5 * H, "a", 9e9), (-1, "b", 9e9), (1, "c", 100.0)], {t * H: (1, 1, 1, 100.0) for t in range(4)}, self.W, 1)
        self.assertEqual((t["n"], t["udio"]), (1, 0.25))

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
        return K.prolaz(NOW, log=self.log.append, **k)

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
            x = iz.novcanici([a], MI)[a]
        finally:
            iz.close()
        self.assertEqual(len(x["redci"]), 12 + 2 + 1)
        self.assertEqual(len({r[1] for r in x["redci"]}), 15)

    def test_a_token_for_token_swap_is_a_trade_and_a_gift_is_not(self):
        self.sve()
        a = ST.adresa("zam")
        self.q("wallets.db", ("INSERT INTO wallet_trades VALUES (?,'z',1,'A',5,0,'transfer_in')", (a,)), ("INSERT INTO wallet_trades VALUES (?,'z',1,'B',-7,0,'transfer_out')", (a,)),
               ("INSERT INTO wallet_trades VALUES (?,'g',2,'C',9,0,'transfer_in')", (a,)))
        iz = K.Izvori(K.putevi(), NOW, 1e18)
        try:
            x = iz.novcanici([a], MI)[a]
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
             "tests/test_tkotrguje_offline.py", "tests/test_znacajke_spoj_offline.py"}
    STRANICE = {"ui/tkotrgujestr.py", "ui/tokens.py", "ui/pages.py", "ui/tokenprovjere.py", "tests/test_tkotrguje_offline.py"}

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
