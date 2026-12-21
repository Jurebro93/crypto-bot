"""Duboki skup (kvaliteta/dubina.py): the deep profile, the daily reading of the class store, the weekly decision, the
one read function, "nothing is ever removed" and the isolation from the demo. Synthetic class rows written with
vrata.spremi_klase, fixed clocks, temp folders. No network."""
import datetime as dt
import glob
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import dubina, vrata  # noqa: E402

ZG = ZoneInfo("Europe/Zagreb")
PON = dt.date(2026, 12, 14)          # a Monday, ISO 2026-W51
P = dubina.PRAG_DUBOKI
BEZ_BROJKE = re.compile(r"\d|%|\$")
GATE_CODES = ("bez_trgovanja", "tanka_likvidnost", "nije_meme", "nema_podataka")   # kvaliteta/vrata.KODOVI on main


def kad(dan, h=0, m=40):
    """Unix time of a Zagreb wall-clock moment (the job runs at 00:40)."""
    return int(dt.datetime(dan.year, dan.month, dan.day, h, m, tzinfo=ZG).timestamp())


def dan(n):
    return PON + dt.timedelta(days=n)


def mint(i, kraj="pump"):
    """A 44-character mint; the pump suffix is the gate's own meme evidence."""
    return ("Dub%04d" % i).ljust(40, "A") + kraj


def obican(i):
    """A mint with no meme evidence either way."""
    return ("Obi%04d" % i).ljust(44, "B")


def jup(m, sim, vol=400_000.0, liq=500_000.0, mcap=20e6, tr=900, tags=(), fdv=None):
    """One token as Jupiter's token API answers (what ui/coins.refresh() hands to vrata.spremi_klase)."""
    return {"id": m, "symbol": sim, "name": sim.title() + " Coin", "tags": list(tags), "launchpad": None,
            "liquidity": liq, "mcap": mcap, "fdv": mcap if fdv is None else fdv,
            "stats24h": {"buyVolume": vol / 2, "sellVolume": vol / 2, "numTraders": tr}}


def zdrav(i, **kw):
    return jup(mint(i), "ZDR%02d" % i, **kw)


def punilo(n=25, tr=500):
    """Rows above the pre-filter with no meme evidence: the source check needs them, the set never keeps them."""
    return [jup(obican(i), "FIL%02d" % i, tr=tr) for i in range(n)]


def facts(**kw):
    c = {"mint": mint(1), "symbol": "DOGGO", "name": "Doggo", "mcap": 20e6, "liq": 500_000, "vol24": 400_000,
         "traders24": 900}
    c.update(kw)
    return c


class Presuda(unittest.TestCase):
    """15.1, 15.2: the deep profile lives in dubina.py and asks the gate first."""

    def test_healthy_meme_passes(self):
        p = dubina.presudi_duboko(facts())
        self.assertEqual(p, vrata.Presuda(True, None, "", "", True, ()))

    def test_each_floor_fails_with_its_code(self):
        for kw, kod in (({"vol24": P["vol24"] * 0.9}, vrata.BEZ_TRGOVANJA),
                        ({"liq": P["likv"] * 0.9, "mcap": 5e6}, vrata.TANKA_LIKVIDNOST),          # the amount
                        ({"liq": 100e6 * P["udio_likv"] * 0.9, "mcap": 100e6}, vrata.TANKA_LIKVIDNOST),   # the share
                        ({"traders24": P["trgovaca"] - 1}, dubina.MALO_TRGOVACA),
                        ({"mcap": P["vrijednost"] * 0.95}, dubina.PREMALI)):
            p = dubina.presudi_duboko(facts(**kw))
            self.assertFalse(p.ok, kw)
            self.assertEqual((p.kod, p.svi), (kod, (kod,)), kw)
            self.assertEqual((p.hr, p.en), (dubina.razlog(kod, "hr"), dubina.razlog(kod, "en")))
            self.assertIs(p.meme, True)

    def test_the_share_floor_is_the_deep_one_not_the_gates(self):
        c = facts(mcap=100e6, liq=100e6 * 0.004)   # above the gate's share, under the deep one
        self.assertTrue(vrata.presudi(c).ok)
        self.assertEqual(dubina.presudi_duboko(c).kod, vrata.TANKA_LIKVIDNOST)

    def test_exactly_on_a_floor_passes(self):
        self.assertTrue(dubina.presudi_duboko(facts(vol24=P["vol24"], liq=P["likv"], mcap=P["vrijednost"],
                                                    traders24=P["trgovaca"])).ok)

    def test_missing_trader_count_is_unknown(self):
        p = dubina.presudi_duboko(facts(traders24=None))
        self.assertEqual((p.ok, p.kod), (False, vrata.NEMA_PODATAKA))
        self.assertEqual(dubina.presudi_duboko(facts(traders24="?")).kod, vrata.NEMA_PODATAKA)

    def test_no_meme_evidence_says_no_confirmation(self):
        p = dubina.presudi_duboko(facts(mint=obican(1)))
        self.assertEqual((p.ok, p.kod, p.meme), (False, vrata.NIJE_MEME, None))
        self.assertEqual((p.hr, p.en), vrata.BEZ_POTVRDE)
        q = dubina.presudi_duboko(facts(tags=["stable"]))       # evidence against: the gate's own words
        self.assertEqual((q.kod, q.meme, q.hr), (vrata.NIJE_MEME, False, vrata.RAZLOG[vrata.NIJE_MEME][0]))
        self.assertTrue(dubina.presudi_duboko(facts(mint=obican(1), meme=True)).ok)   # the caller's own proof

    def test_every_failing_code_in_the_order_a_person_cares_about(self):
        p = dubina.presudi_duboko(facts(mint=obican(1), vol24=1_000, liq=20_000, mcap=1e6, traders24=5))
        self.assertEqual(p.svi, (vrata.BEZ_TRGOVANJA, vrata.TANKA_LIKVIDNOST, dubina.MALO_TRGOVACA, dubina.PREMALI,
                                 vrata.NIJE_MEME))
        self.assertEqual(p.kod, vrata.BEZ_TRGOVANJA)

    def test_value_floor_uses_fdv_without_a_market_cap(self):
        self.assertEqual(dubina.presudi_duboko(facts(mcap=None, fdv=P["vrijednost"] * 0.9)).kod, dubina.PREMALI)
        self.assertTrue(dubina.presudi_duboko(facts(mcap=None, fdv=20e6)).ok)

    def test_member_band(self):
        """A member passes at 0.8 of every floor and fails at 0.7; a token outside needs the full floor."""
        na = {"vol24": lambda k: {"vol24": P["vol24"] * k},
              "likv": lambda k: {"liq": P["likv"] * k, "mcap": 5e6},
              "udio_likv": lambda k: {"liq": 100e6 * P["udio_likv"] * k, "mcap": 100e6},
              "trgovaca": lambda k: {"traders24": P["trgovaca"] * k},
              "vrijednost": lambda k: {"mcap": P["vrijednost"] * k}}
        self.assertEqual(sorted(na), sorted(k for k in P if k != "izlaz"))   # a new floor needs its line here
        for ime, f in na.items():
            self.assertTrue(dubina.presudi_duboko(facts(**f(0.8)), u_skupu=True).ok, ime)
            self.assertFalse(dubina.presudi_duboko(facts(**f(0.8))).ok, ime)
            self.assertFalse(dubina.presudi_duboko(facts(**f(0.7)), u_skupu=True).ok, ime)

    def test_never_raises_on_missing_or_odd_facts(self):
        p = dubina.presudi_duboko({})
        self.assertEqual((p.ok, p.kod, p.svi), (False, vrata.NIJE_MEME, (vrata.NIJE_MEME, vrata.NEMA_PODATAKA)))
        self.assertFalse(dubina.presudi_duboko({"mint": None, "vol24": "x", "liq": [], "traders24": {}}).ok)

    def test_reasons_are_words_in_both_languages(self):
        kodovi = list(dubina.RAZLOG) + list(vrata.KODOVI)
        self.assertEqual(sorted(dubina.RAZLOG), sorted((dubina.MALO_TRGOVACA, dubina.PREMALI, dubina.SKUP_PUN,
                                                       dubina.ISKLJUCEN, dubina.NIJE_VIDEN)))
        for kod in kodovi:
            hr, en = dubina.razlog(kod, "hr"), dubina.razlog(kod, "en")
            self.assertTrue(hr and en and hr != en, kod)
            for tekst in (hr, en):
                self.assertIsNone(BEZ_BROJKE.search(tekst), tekst)
                self.assertNotIn("—", tekst)
        self.assertEqual(dubina.razlog("nepoznato"), "")
        self.assertEqual(dubina.razlog(None, "en"), "")
        for c in (facts(vol24=1), facts(liq=1), facts(traders24=1), facts(mcap=1e6), facts(mint=obican(2)), {}):
            p = dubina.presudi_duboko(c)
            self.assertIsNone(BEZ_BROJKE.search(p.hr + p.en), (p.hr, p.en))

    def test_the_gate_itself_is_untouched(self):
        """15.1: no code in kvaliteta/vrata.py; the deep codes and floors are this module's own."""
        self.assertEqual(vrata.KODOVI, GATE_CODES)
        self.assertEqual(sorted(vrata.RAZLOG), sorted(vrata.KODOVI))
        for ime in ("PRAG_DUBOKI", "presudi_duboko", "MALO_TRGOVACA", "PREMALI", "SKUP_PUN"):
            self.assertFalse(hasattr(vrata, ime), ime)
        for kod in dubina.RAZLOG:
            self.assertEqual(vrata.razlog(kod), "")
            self.assertIsNone(vrata.kod_iz_why(vrata.why_text(kod)))
        self.assertNotIn("dubina", "".join(n for n in dir(vrata)))


class Baza(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.kp, self.dp = os.path.join(self.dir, "kvaliteta.db"), os.path.join(self.dir, "dubina.db")
        env = mock.patch.dict(os.environ, {"KVALITETA_DB": self.kp, "DUBINA_DB": self.dp,
                                           "PUMP_TOKENI_DB": os.path.join(self.dir, "pump_tokeni.db")})
        env.start()
        self.addCleanup(env.stop)
        dubina._CACHE.clear()
        self.addCleanup(dubina._CACHE.clear)
        self.linije = []

    # --- helpers ---
    def snimka(self, now, tokeni, starost_s=600, s_punilom=True):
        vrata.spremi_klase(list(tokeni) + (punilo() if s_punilom else []), now=now - starost_s, path=self.kp)

    def citanje(self, now, tokeni, **kw):
        self.snimka(now, tokeni, **kw)
        return dubina.zabiljezi(now=now, path=self.dp, klase_path=self.kp, log=self.linije.append)

    def odluka(self, now):
        return dubina.odluci(now=now, path=self.dp, log=self.linije.append)

    def prolaz(self, now, tokeni):
        self.citanje(now, tokeni)
        return self.odluka(now)

    def sql(self, q, a=()):
        con = sqlite3.connect(f"file:{self.dp}?mode=ro", uri=True)
        try:
            return con.execute(q, a).fetchall()
        finally:
            con.close()

    def red(self, m):
        r = self.sql("SELECT status, kod, od_ts, do_ts, puta, dana_ok, dana, odluka_ts FROM skup WHERE mint=?", (m,))
        return dict(zip(("status", "kod", "od_ts", "do_ts", "puta", "dana_ok", "dana", "odluka_ts"), r[0])) if r else None

    def stanje(self):
        """Everything the decision may change, for "byte for byte as before"."""
        return (self.sql("SELECT * FROM skup ORDER BY mint"), self.sql("SELECT * FROM kv ORDER BY k"),
                self.sql("SELECT * FROM dan ORDER BY mint, dan"))

    def clanovi(self):
        return {r[0] for r in self.sql("SELECT mint FROM skup WHERE status='u_skupu'")}

    def skup(self, **kw):
        return dubina.skup(path=self.dp, max_age_s=0, **kw)


class Citanje(Baza):
    def test_rows_only_for_meme_candidates(self):
        now = kad(PON)
        out = self.citanje(now, [zdrav(1), zdrav(2, tr=100), jup(obican(900), "PLAIN")])
        self.assertEqual(out, {"dan": "2026-12-14", "kandidata": 2, "prolazi": 1})
        self.assertEqual(self.linije, ["dubina: dan 2026-12-14: 2 kandidata, 1 prolazi"])
        self.assertEqual(self.sql("SELECT mint, dan, ok, kod, ts FROM dan ORDER BY mint"),
                         [(mint(1), "2026-12-14", 1, None, now), (mint(2), "2026-12-14", 0, "malo_trgovaca", now)])
        self.assertEqual(self.sql("SELECT mint, simbol, ime, status, kod, prvi_ts, od_ts, puta, vol24, liq, mcap, "
                                  "traders24, broj_ts FROM skup ORDER BY mint"),
                         [(mint(1), "ZDR01", "Zdr01 Coin", "kandidat", None, now, None, 0, 400_000.0, 500_000.0, 20e6,
                           900, now - 600),
                          (mint(2), "ZDR02", "Zdr02 Coin", "kandidat", None, now, None, 0, 400_000.0, 500_000.0, 20e6,
                           100, now - 600)])
        self.assertEqual(dict(self.sql("SELECT k, v FROM kv")),
                         {"klasa_ts_zadnji": str(now - 600), "zabiljezeno_ts": str(now)})

    def test_the_day_is_the_zagreb_date(self):
        now = int(dt.datetime(2026, 12, 14, 23, 30, tzinfo=dt.timezone.utc).timestamp())   # 00:30 on the 15th in Zagreb
        self.assertEqual(self.citanje(now, [zdrav(1)])["dan"], "2026-12-15")

    def test_a_candidate_under_the_prefilter_gets_no_row_and_a_known_one_keeps_its_days(self):
        self.citanje(kad(PON), [zdrav(1), zdrav(2)])
        self.citanje(kad(dan(1)), [zdrav(1), zdrav(2, vol=P["vol24"] * 0.4)])
        self.assertEqual(self.sql("SELECT dan FROM dan WHERE mint=? ORDER BY dan", (mint(2),)), [("2026-12-14",)])
        # known and above the pre-filter but no longer a meme by the gate: it still gets its row (and the reason)
        self.citanje(kad(dan(2)), [zdrav(1), zdrav(2, tags=["stable"])])
        self.assertEqual(self.sql("SELECT ok, kod FROM dan WHERE mint=? AND dan='2026-12-16'", (mint(2),)),
                         [(0, "nije_meme")])

    def test_a_member_under_the_prefilter_or_off_the_list_still_gets_a_row(self):
        zdravi = [zdrav(i) for i in range(12)]
        self.assertEqual(self.prolaz(kad(PON), zdravi)["u_skupu"], 12)
        prije = self.sql("SELECT vol24, liq, mcap, traders24, broj_ts FROM skup WHERE mint=?", (mint(1),))
        now = kad(dan(1))
        self.citanje(now, [zdrav(0, vol=P["vol24"] * 0.1)] + zdravi[2:])    # 0 under the pre-filter, 1 gone
        self.assertEqual(self.sql("SELECT ok, kod FROM dan WHERE mint=? AND dan='2026-12-15'", (mint(0),)),
                         [(0, "bez_trgovanja")])
        self.assertEqual(self.sql("SELECT vol24 FROM skup WHERE mint=?", (mint(0),)), [(P["vol24"] * 0.1,)])
        self.assertEqual(self.sql("SELECT ok, kod FROM dan WHERE mint=? AND dan='2026-12-15'", (mint(1),)),
                         [(0, "nema_podataka")])
        self.assertEqual(self.sql("SELECT vol24, liq, mcap, traders24, broj_ts FROM skup WHERE mint=?", (mint(1),)), prije)

    def test_a_member_is_judged_by_the_band(self):
        zdravi = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), zdravi + [zdrav(50, tr=int(P["trgovaca"] * 0.8))])
        self.citanje(kad(dan(1)), [zdrav(0, tr=int(P["trgovaca"] * 0.8))] + zdravi[1:]
                     + [zdrav(50, tr=int(P["trgovaca"] * 0.8))])
        self.assertEqual(self.sql("SELECT mint, ok FROM dan WHERE dan='2026-12-15' AND mint IN (?, ?) ORDER BY mint",
                                  (mint(0), mint(50))), [(mint(0), 1), (mint(50), 0)])

    def test_a_reading_keeps_status_entry_time_and_count_of_a_member(self):
        """15.6: the numbers only; never a statement that would wipe status, od_ts or puta."""
        self.prolaz(kad(PON), [zdrav(i) for i in range(12)])
        prije = self.red(mint(3))
        self.assertEqual((prije["status"], prije["od_ts"], prije["puta"]), ("u_skupu", kad(PON), 1))
        self.citanje(kad(dan(1)), [zdrav(i, vol=777_000.0, tr=1234) for i in range(12)])
        self.assertEqual(self.red(mint(3)), prije)
        self.assertEqual(self.sql("SELECT vol24, traders24, prvi_ts FROM skup WHERE mint=?", (mint(3),)),
                         [(777_000.0, 1234, kad(PON))])

    def assert_nista(self, radi, razlog, zadnje="zadnje čitanje danas"):
        prije = self.stanje() if os.path.exists(self.dp) else None
        self.linije.clear()
        self.assertIsNone(radi())
        self.assertEqual(self.linije, [f"dubina: dan nije zabilježen ({razlog}); {zadnje}"])
        if prije is not None:
            self.assertEqual(self.stanje(), prije)

    def test_stale_store_writes_nothing(self):
        self.citanje(kad(PON), [zdrav(1)])
        now = kad(dan(3))
        self.assert_nista(lambda: self.citanje(now, [zdrav(1), zdrav(2)], starost_s=27 * 3600),
                          "spremište klasa je staro 27 h", "zadnje čitanje prije 3 d")
        self.linije.clear()
        self.assertIsNotNone(self.citanje(now, [zdrav(1), zdrav(2)], starost_s=25 * 3600))   # inside the gate's own limit

    def test_same_snapshot_twice_writes_nothing(self):
        now = kad(PON)
        self.citanje(now, [zdrav(1)])
        self.assert_nista(lambda: dubina.zabiljezi(now=now + 86400, path=self.dp, klase_path=self.kp,
                                                   log=self.linije.append),
                          "ista snimka klasa je već zabilježena", "zadnje čitanje prije 1 d")

    def test_source_without_trader_counts_writes_nothing(self):
        self.citanje(kad(PON), [zdrav(1)])
        now = kad(dan(1))
        self.snimka(now, [zdrav(1)] + punilo(25, tr=None), s_punilom=False)
        self.assert_nista(lambda: dubina.zabiljezi(now=now, path=self.dp, klase_path=self.kp, log=self.linije.append),
                          "izvor bez broja trgovaca", "zadnje čitanje prije 1 d")

    def test_source_with_too_few_rows_writes_nothing(self):
        self.assert_nista(lambda: self.citanje(kad(PON), [zdrav(i) for i in range(5)], s_punilom=False),
                          "izvor ima premalo tokena", "još nema nijednog čitanja")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM skup") + self.sql("SELECT COUNT(*) FROM kv"), [(0,), (0,)])

    def test_no_class_store_writes_nothing_and_creates_none(self):
        self.assert_nista(lambda: dubina.zabiljezi(now=kad(PON), path=self.dp, klase_path=self.kp,
                                                   log=self.linije.append),
                          "nema spremišta klasa", "još nema nijednog čitanja")
        self.assertEqual(sorted(os.listdir(self.dir)), ["dubina.db"])
        with open(self.kp, "wb") as f:
            f.write(b"this is not a database, it only looks like a file" * 50)
        self.assert_nista(lambda: dubina.zabiljezi(now=kad(PON), path=self.dp, klase_path=self.kp,
                                                   log=self.linije.append),
                          "spremište klasa se ne može pročitati", "još nema nijednog čitanja")

    def test_the_class_store_is_only_read(self):
        self.snimka(kad(PON), [zdrav(i) for i in range(12)])
        with open(self.kp, "rb") as f:
            prije = hashlib.sha256(f.read()).hexdigest()
        dubina.prolaz(now=kad(PON), path=self.dp, klase_path=self.kp, log=self.linije.append)
        with open(self.kp, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), prije)

    def test_own_launch_excluded_mint_and_skip_symbol_are_skipped(self):
        from veliki import universe
        self.assertIn("GOODGUY", universe.SKIP_SYMBOLS)
        tokeni = [zdrav(1), zdrav(2), zdrav(3), jup(mint(4), " goodguy "), zdrav(5)]
        with mock.patch("pumptokeni.own.mints", return_value=frozenset({mint(2)})), \
                mock.patch.object(dubina, "ISKLJUCI", frozenset({mint(3)})):
            out = self.citanje(kad(PON), tokeni)
        self.assertEqual(out["kandidata"], 2)
        self.assertEqual(self.sql("SELECT mint FROM skup ORDER BY mint"), [(mint(1),), (mint(5),)])
        self.assertEqual(self.sql("SELECT mint FROM dan ORDER BY mint"), [(mint(1),), (mint(5),)])

    def test_an_unreadable_own_or_skip_list_skips_nothing(self):
        with mock.patch("pumptokeni.own.mints", side_effect=RuntimeError("x")):
            self.assertEqual(self.citanje(kad(PON), [zdrav(1)])["kandidata"], 1)

    def test_owner_confirmed_meme_becomes_a_candidate(self):
        t = jup(obican(7), "SUPER")
        self.assertEqual(self.citanje(kad(PON), [zdrav(1), t])["kandidata"], 1)
        with mock.patch.object(dubina, "MEME_POTVRDA", frozenset({obican(7)})):
            out = self.citanje(kad(dan(1)), [zdrav(1), t])
        self.assertEqual((out["kandidata"], out["prolazi"]), (2, 2))
        self.assertEqual(self.sql("SELECT ok FROM dan WHERE mint=?", (obican(7),)), [(1,)])

    def test_owner_lists_ship_empty(self):
        """Integrator's decisions 2 and 5 (14.12.): the owner decides both lists later."""
        self.assertEqual((dubina.MEME_POTVRDA, dubina.ISKLJUCI), (frozenset(), frozenset()))


class Odluka(Baza):
    def test_first_pass_decides_from_one_day(self):
        now = kad(PON)
        ishod = self.prolaz(now, [zdrav(i, tr=1000 + i) for i in range(12)] + [zdrav(50, tr=100)])
        self.assertEqual((ishod["u_skupu"], len(ishod["uslo"]), ishod["izaslo"], ishod["ceka"]), (12, 12, [], 0))
        self.assertEqual(self.clanovi(), {mint(i) for i in range(12)})
        self.assertEqual(self.red(mint(4)), {"status": "u_skupu", "kod": None, "od_ts": now, "do_ts": None, "puta": 1,
                                            "dana_ok": 1, "dana": 1, "odluka_ts": now})
        self.assertEqual(self.red(mint(50)), {"status": "kandidat", "kod": "malo_trgovaca", "od_ts": None,
                                             "do_ts": None, "puta": 0, "dana_ok": 0, "dana": 1, "odluka_ts": now})
        self.assertEqual(dict(self.sql("SELECT k, v FROM kv"))["odluka_ts"], str(now))
        self.assertEqual(self.linije[-1], "dubina: tjedna odluka: 12 u skupu (ušlo 12: " + ", ".join(
            "ZDR%02d" % i for i in range(11, -1, -1)) + "; izašlo 0); čeka 0")

    def test_zero_days_never_decides(self):
        """15.3: a refused first reading must not stamp an empty set for the week."""
        self.assertIsNone(self.odluka(kad(PON)))                         # no reading at all
        self.citanje(kad(PON), [zdrav(i) for i in range(12)], starost_s=30 * 3600)   # refused: stale
        self.linije.clear()
        self.assertIsNone(self.odluka(kad(PON)))
        self.assertEqual(self.linije, [])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM kv") + self.sql("SELECT COUNT(*) FROM skup"), [(0,), (0,)])
        self.assertEqual(self.skup(), [])
        # later, with a set: readings stopped for more than the window, a due week changes and stamps nothing
        self.prolaz(kad(dan(1)), [zdrav(i) for i in range(12)])
        prije = self.stanje()
        self.linije.clear()
        self.assertIsNone(self.odluka(kad(dan(21))))
        self.assertEqual((self.stanje(), self.linije), (prije, []))
        self.assertEqual(len(self.skup()), 12)                            # the last decided set, however old

    def test_first_set_under_the_minimum_is_not_applied(self):
        """15.4: nine passers are not handed to the consumers; the next day's pass with ten decides."""
        devet = [zdrav(i) for i in range(9)]
        self.assertIsNone(self.prolaz(kad(PON), devet))
        self.assertEqual(self.linije[-1],
                         "dubina: odluka nije primijenjena (u skupu bi bilo 9, najmanje je 10), skup ostaje")
        self.assertEqual(self.clanovi(), set())
        self.assertNotIn("odluka_ts", dict(self.sql("SELECT k, v FROM kv")))
        self.assertEqual(self.sql("SELECT COUNT(*) FROM skup WHERE odluka_ts IS NOT NULL OR dana IS NOT NULL"), [(0,)])
        self.assertEqual(self.skup(svi=True), [])
        ishod = self.prolaz(kad(dan(1)), devet + [zdrav(9)])
        self.assertEqual(ishod["u_skupu"], 10)
        self.assertEqual(self.clanovi(), {mint(i) for i in range(10)})
        self.assertEqual((self.red(mint(9))["dana_ok"], self.red(mint(9))["dana"]), (1, 2))

    def test_later_week_with_two_days_is_postponed(self):
        zdravi = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), zdravi)
        for n in (6, 7):                                                  # Sunday and the next Monday only
            self.citanje(kad(dan(n)), zdravi[:10])
        prije = self.stanje()
        self.linije.clear()
        self.assertIsNone(self.odluka(kad(dan(7))))
        self.assertEqual(self.linije, ["dubina: odluka odgođena (zabilježeno 2 od 3 dana), skup ostaje"])
        self.assertEqual(self.stanje(), prije)
        ishod = self.prolaz(kad(dan(8)), zdravi[:10])                     # Tuesday: the third day, still due
        self.assertEqual((ishod["u_skupu"], sorted(ishod["izaslo"])), (10, [mint(10), mint(11)]))
        self.assertEqual(self.red(mint(10))["kod"], "nema_podataka")

    def tjedan(self, prvi_dan, tokeni_za_dan):
        """Seven daily readings prvi_dan .. prvi_dan + 6 and the decision on the last one."""
        for j in range(7):
            self.citanje(kad(dan(prvi_dan + j)), tokeni_za_dan(j))
        return self.odluka(kad(dan(prvi_dan + 6)))

    def test_stays_leaves_enters_and_comes_back(self):
        baza = [zdrav(i) for i in range(12)]
        m4, m3, c4, c3 = 20, 21, 30, 31
        slab, bez_prometa = {"tr": 100}, {"vol": 30_000.0}
        self.prolaz(kad(PON), baza + [zdrav(m4), zdrav(m3), zdrav(c4, **slab), zdrav(c3, **slab)])
        self.assertEqual(self.clanovi(), {mint(i) for i in list(range(12)) + [m4, m3]})

        def drugi_tjedan(j):
            return baza + [zdrav(m4, **({} if j < 4 else slab)),
                           zdrav(m3, **({} if j < 3 else (bez_prometa if j == 3 else slab))),
                           zdrav(c4, **({} if j >= 3 else slab)), zdrav(c3, **({} if j >= 4 else slab))]
        now = kad(dan(7))
        ishod = self.tjedan(1, drugi_tjedan)                              # Tue 15.12. .. Mon 21.12.
        self.assertEqual((ishod["u_skupu"], ishod["uslo"], ishod["izaslo"], ishod["ceka"]),
                         (14, [mint(c4)], [mint(m3)], 1))
        self.assertEqual(self.linije[-1], "dubina: tjedna odluka: 14 u skupu (ušlo 1: ZDR30; izašlo 1: ZDR21 "
                                          "(Tokenom trguje premalo različitih novčanika)); čeka 1")
        self.assertEqual(self.red(mint(m4)), {"status": "u_skupu", "kod": None, "od_ts": kad(PON), "do_ts": None,
                                             "puta": 1, "dana_ok": 4, "dana": 7, "odluka_ts": now})      # 4 of 7 stays
        self.assertEqual(self.red(mint(m3)), {"status": "izvan", "kod": "malo_trgovaca", "od_ts": kad(PON),
                                             "do_ts": now, "puta": 1, "dana_ok": 3, "dana": 7, "odluka_ts": now})
        self.assertEqual(self.red(mint(c4)), {"status": "u_skupu", "kod": None, "od_ts": now, "do_ts": None,
                                             "puta": 1, "dana_ok": 4, "dana": 7, "odluka_ts": now})      # 4 of 7 enters
        self.assertEqual(self.red(mint(c3)), {"status": "kandidat", "kod": "malo_trgovaca", "od_ts": None,
                                             "do_ts": None, "puta": 0, "dana_ok": 3, "dana": 7, "odluka_ts": now})
        # 15.5: one decision time on EVERY row, the members that stayed included
        self.assertEqual(self.sql("SELECT DISTINCT odluka_ts FROM skup"), [(now,)])
        self.assertEqual({r["odluka_ts"] for r in self.skup()}, {now})
        vani = {r["mint"]: r for r in self.skup(svi=True)}[mint(m3)]
        self.assertEqual((vani["status"], vani["hr"], vani["en"]),
                         ("izvan", "Tokenom trguje premalo različitih novčanika.",
                          "Too few different wallets trade the token."))
        # the third week: the token that left passes again and comes back by itself, with its history kept
        now3 = kad(dan(14))
        ishod = self.tjedan(8, lambda j: baza + [zdrav(m4), zdrav(m3), zdrav(c4), zdrav(c3, **slab)])
        self.assertEqual((ishod["uslo"], ishod["izaslo"]), ([mint(m3)], []))
        self.assertEqual(self.red(mint(m3)), {"status": "u_skupu", "kod": None, "od_ts": now3, "do_ts": None,
                                             "puta": 2, "dana_ok": 7, "dana": 7, "odluka_ts": now3})
        self.assertEqual(self.sql("SELECT COUNT(*), MIN(dan), MAX(dan) FROM dan WHERE mint=?", (mint(m3),)),
                         [(15, "2026-12-14", "2026-12-28")])
        self.assertEqual(self.red(mint(c3))["kod"], "malo_trgovaca")

    def test_exactly_half_of_the_days_keeps_a_member_and_does_not_admit_a_candidate(self):
        baza = [zdrav(i) for i in range(12)]
        slab = {"tr": 100}
        self.prolaz(kad(PON), baza + [zdrav(20), zdrav(30, **slab), zdrav(31, **slab)])
        for j in range(6):                                                # Wed 16.12. .. Mon 21.12.: six noted days
            self.citanje(kad(dan(2 + j)), baza + [zdrav(20, **({} if j < 3 else slab)),
                                                  zdrav(30, **({} if j < 3 else slab)),
                                                  zdrav(31, **({} if j < 4 else slab))])
        ishod = self.odluka(kad(dan(7)))
        self.assertEqual((ishod["uslo"], ishod["izaslo"], ishod["ceka"]), ([mint(31)], [], 1))
        self.assertEqual((self.red(mint(20))["status"], self.red(mint(20))["dana_ok"], self.red(mint(20))["dana"]),
                         ("u_skupu", 3, 6))
        self.assertEqual((self.red(mint(30))["status"], self.red(mint(30))["dana_ok"]), ("kandidat", 3))

    def test_most_frequent_reason_and_the_tie(self):
        baza = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), baza + [zdrav(20), zdrav(21)])
        slab, bez_prometa = {"tr": 100}, {"vol": 30_000.0}

        def t(j):   # 20: two days of each reason (a tie); 21: three thin-trader days against two without trading
            return baza + [zdrav(20, **(slab if j in (0, 1) else bez_prometa if j in (2, 3) else {})),
                           zdrav(21, **(bez_prometa if j in (0, 1) else slab if j in (2, 3, 4) else {}))]
        self.tjedan(1, t)
        self.assertEqual((self.red(mint(20))["status"], self.red(mint(20))["kod"]), ("izvan", "bez_trgovanja"))
        self.assertEqual((self.red(mint(21))["status"], self.red(mint(21))["kod"]), ("izvan", "malo_trgovaca"))

    def test_a_token_that_left_keeps_its_reason_while_it_is_not_seen(self):
        baza = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), baza + [zdrav(20)])
        self.tjedan(1, lambda j: baza + [zdrav(20, tr=100)])
        self.assertEqual(self.red(mint(20))["kod"], "malo_trgovaca")
        self.tjedan(8, lambda j: baza)                                    # gone from the list: no row, no new reason
        r = self.red(mint(20))
        self.assertEqual((r["status"], r["kod"], r["dana_ok"], r["do_ts"]), ("izvan", "malo_trgovaca", 0, kad(dan(7))))

    def test_a_candidate_not_seen_in_the_window_never_reads_as_passing(self):
        """Fix round 1 (0-dubina-r1, 1-DUB-R1): under the pre-filter a candidate gets no row; the decision must not
        leave it with kod NULL ("passing and waiting") and 0 days."""
        baza = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), baza + [zdrav(30, tr=100)])
        self.assertEqual(self.red(mint(30))["kod"], "malo_trgovaca")
        ishod = self.tjedan(1, lambda j: baza + [zdrav(30, tr=100, vol=1_000.0)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM dan WHERE mint=? AND dan > ?", (mint(30), PON.isoformat())),
                         [(0,)])
        r = self.red(mint(30))
        self.assertEqual((r["status"], r["kod"], r["dana_ok"], r["dana"]), ("kandidat", "malo_trgovaca", 0, 7))
        self.assertEqual((ishod["ceka"], self.clanovi()), (0, {mint(i) for i in range(12)}))
        linije = []
        dubina.status(self.dp, linije.append)
        self.assertIn("dubina:   kandidat ZDR30: Tokenom trguje premalo različitih novčanika. 0/7 dana.", linije)
        self.assertNotIn("Prolazi", "\n".join(linije))
        svi = {x["mint"]: x for x in self.skup(svi=True)}
        self.assertEqual(svi[mint(30)]["en"], "Too few different wallets trade the token.")

    def test_a_full_set_is_not_kept_as_the_reason_of_a_candidate_that_is_gone(self):
        with mock.patch.dict(dubina.CFG, {"max_tokena": 12}):
            baza = [zdrav(i) for i in range(12)]
            self.prolaz(kad(PON), baza)
            self.tjedan(1, lambda j: baza + [zdrav(30)])
            self.assertEqual(self.red(mint(30))["kod"], "skup_pun")
            self.tjedan(8, lambda j: baza + [zdrav(30, vol=1_000.0)])     # under the pre-filter all week
            r = self.red(mint(30))
            self.assertEqual((r["status"], r["kod"], r["dana_ok"]), ("kandidat", "nije_viden", 0))
            linije = []
            dubina.status(self.dp, linije.append)
            self.assertIn("dubina:   kandidat ZDR30: Nije viđen u zadnjem tjednu. 0/7 dana.", linije)
            self.tjedan(15, lambda j: baza + [zdrav(30)] if j < 3 else baza)   # back for three of seven days
            r = self.red(mint(30))
            self.assertEqual((r["kod"], r["dana_ok"]), (None, 3))
            linije = []
            dubina.status(self.dp, linije.append)
            self.assertIn("dubina:   kandidat ZDR30: Prolazi, čeka dovoljno dana. 3/7 dana.", linije)

    def test_cap_leaves_the_weakest_waiting_and_never_removes_a_member(self):
        cetrnaest = [zdrav(i, tr=1000 + i) for i in range(14)]
        with mock.patch.dict(dubina.CFG, {"max_tokena": 12}):
            ishod = self.prolaz(kad(PON), cetrnaest)
        self.assertEqual((ishod["u_skupu"], ishod["ceka"]), (12, 2))
        self.assertEqual(self.clanovi(), {mint(i) for i in range(2, 14)})   # by days passed, then by traders
        for i in (0, 1):
            r = self.red(mint(i))
            self.assertEqual((r["status"], r["kod"], r["puta"], r["od_ts"]), ("kandidat", "skup_pun", 0, None))
        puni = {r["mint"]: r for r in self.skup(svi=True)}[mint(0)]
        self.assertEqual((puni["hr"], puni["en"]), ("Skup je trenutačno pun.", "The set is full for now."))
        with mock.patch.dict(dubina.CFG, {"max_tokena": 11}):                # a smaller cap later: nobody is pushed out
            ishod = self.tjedan(1, lambda j: cetrnaest)
        self.assertEqual((ishod["u_skupu"], ishod["uslo"], ishod["izaslo"], ishod["ceka"]), (12, [], [], 2))
        self.assertEqual(self.clanovi(), {mint(i) for i in range(2, 14)})
        ishod = self.tjedan(8, lambda j: cetrnaest)                          # the real cap again: the two enter
        self.assertEqual(sorted(ishod["uslo"]), [mint(0), mint(1)])
        self.assertEqual(self.red(mint(0))["kod"], None)

    def test_the_real_cap_is_forty(self):
        self.assertEqual((dubina.CFG["max_tokena"], dubina.CFG["min_clanova"], dubina.CFG["prozor_dana"],
                          dubina.CFG["min_dana"]), (40, 10, 7, 3))
        ishod = self.prolaz(kad(PON), [zdrav(i, tr=1000 + i) for i in range(45)])
        self.assertEqual((ishod["u_skupu"], ishod["ceka"], len(self.skup())), (40, 5, 40))

    def test_second_call_in_the_same_week_does_nothing(self):
        zdravi = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), zdravi)
        for n in range(1, 7):                                             # Tuesday .. Sunday of the same ISO week
            self.citanje(kad(dan(n)), zdravi[:10] + [zdrav(40)])
            prije = self.stanje()
            self.linije.clear()
            self.assertIsNone(self.odluka(kad(dan(n))))
            self.assertEqual((self.stanje(), self.linije), (prije, []))
        self.assertEqual(self.prolaz(kad(dan(7)), zdravi[:10] + [zdrav(40)])["u_skupu"], 11)   # Monday: due again

    def test_an_error_mid_decision_leaves_the_set_as_it_was(self):
        baza = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), baza + [zdrav(20), zdrav(30, tr=100)])
        for j in range(7):
            self.citanje(kad(dan(1 + j)), baza + [zdrav(20, tr=100), zdrav(30)])
        prije = self.stanje()
        with mock.patch.object(dubina, "_kv_put", side_effect=RuntimeError("disk")):   # the last write of the decision
            with self.assertRaises(RuntimeError):
                self.odluka(kad(dan(7)))
        self.assertEqual(self.stanje(), prije)
        self.assertEqual(self.clanovi(), {mint(i) for i in list(range(12)) + [20]})
        self.linije.clear()
        with mock.patch.object(dubina, "_odluka", side_effect=sqlite3.OperationalError("locked")):
            self.assertFalse(dubina.prolaz(now=kad(dan(7)), path=self.dp, klase_path=self.kp, log=self.linije.append))
        self.assertEqual(self.linije[-1], "dubina: odluka nije uspjelo (OperationalError: locked)")
        self.assertEqual(self.stanje(), prije)
        ishod = self.odluka(kad(dan(7)))                                  # the retry decides
        self.assertEqual((ishod["uslo"], ishod["izaslo"]), ([mint(30)], [mint(20)]))

    def test_a_decision_that_would_leave_nine_is_not_applied(self):
        deset = [zdrav(i) for i in range(10)]
        self.prolaz(kad(PON), deset)
        for j in range(7):
            self.citanje(kad(dan(1 + j)), deset[:9] + [zdrav(9, tr=100)])
        prije = self.stanje()
        self.linije.clear()
        self.assertIsNone(self.odluka(kad(dan(7))))
        self.assertEqual(self.linije,
                         ["dubina: odluka nije primijenjena (u skupu bi bilo 9, najmanje je 10), skup ostaje"])
        self.assertEqual(self.stanje(), prije)
        self.assertEqual(len(self.skup()), 10)
        self.linije.clear()
        self.assertIsNone(self.odluka(kad(dan(8))))                       # not stamped: the next day says it again
        self.assertEqual(len(self.linije), 1)

    def test_due_is_the_iso_year_and_week(self):
        """15.5: 2026 has a week 53; 28.12.2026 is 2026-W53 and 4.1.2027 is 2027-W01."""
        zdravi = [zdrav(i) for i in range(12)]
        d28, d4 = dt.date(2026, 12, 28), dt.date(2027, 1, 4)
        self.assertEqual((d28.isocalendar()[:2], d4.isocalendar()[:2]), ((2026, 53), (2027, 1)))
        self.assertEqual(self.prolaz(kad(d28), zdravi)["u_skupu"], 12)
        for d in (dt.date(2027, 1, 1), dt.date(2027, 1, 2), dt.date(2027, 1, 3)):   # still 2026-W53
            self.citanje(kad(d), zdravi[:11])
            self.assertIsNone(self.odluka(kad(d)))
        self.assertEqual(self.prolaz(kad(d4), zdravi[:11])["izaslo"], [mint(11)])
        self.assertEqual(self.red(mint(0))["odluka_ts"], kad(d4))

    def test_same_week_number_of_another_year_is_due(self):
        zdravi = [zdrav(i) for i in range(12)]
        self.prolaz(kad(dt.date(2026, 1, 1)), zdravi)                     # 2026-W01
        for d in (dt.date(2027, 1, 4), dt.date(2027, 1, 5), dt.date(2027, 1, 6)):   # 2027-W01
            self.citanje(kad(d), zdravi)
        self.assertEqual(self.odluka(kad(dt.date(2027, 1, 6)))["u_skupu"], 12)

    def test_excluded_mint_never_enters_and_a_member_leaves(self):
        baza = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), baza + [zdrav(20, vol=9e6), zdrav(30, tr=100)])
        for j in range(4):                                                # 30 passes four days, then the owner adds it
            self.citanje(kad(dan(1 + j)), baza + [zdrav(20, vol=9e6), zdrav(30)])
        with mock.patch.object(dubina, "ISKLJUCI", frozenset({mint(20), mint(30)})):
            self.assertNotIn(mint(20), dubina.mintovi(path=self.dp))      # out of both reads at once
            self.assertEqual(len(self.skup()), 12)
            svi = self.skup(svi=True)
            self.assertEqual([r["status"] for r in svi], ["u_skupu"] * 12 + ["izvan"] + ["kandidat"])
            self.assertEqual((svi[12]["mint"], svi[12]["kod"], svi[12]["hr"], svi[12]["en"]),
                             (mint(20), "iskljucen", "Token je isključen iz skupa.", "The token is excluded from the set."))
            self.assertEqual(self.red(mint(20))["status"], "u_skupu")     # the stored row waits for the decision
            for j in range(4, 7):
                self.citanje(kad(dan(1 + j)), baza + [zdrav(20, vol=9e6), zdrav(30)])
            ishod = self.odluka(kad(dan(7)))
            self.assertEqual((ishod["uslo"], ishod["izaslo"]), ([], [mint(20)]))
            self.assertEqual((self.red(mint(20))["status"], self.red(mint(20))["kod"]), ("izvan", "iskljucen"))
            self.assertEqual((self.red(mint(30))["status"], self.red(mint(30))["kod"]), ("kandidat", "iskljucen"))
            self.assertIn("ZDR20 (Token je isključen iz skupa)", self.linije[-1])


class Citaj(Baza):
    KLJUCEVI = ("mint", "symbol", "name", "status", "kod", "hr", "en", "od_ts", "do_ts", "puta", "dana_ok", "dana",
                "mcap", "liq", "vol24", "traders24", "broj_ts", "odluka_ts")

    def test_empty_without_file_with_a_corrupt_file_and_before_the_first_decision(self):
        for svi in (False, True):
            self.assertEqual(dubina.skup(svi=svi, path=self.dp, max_age_s=0), [])
        self.assertEqual(dubina.mintovi(path=self.dp), frozenset())
        with open(self.dp, "wb") as f:
            f.write(b"SQLite format 3\x00" + b"garbage" * 400)
        for svi in (False, True):
            self.assertEqual(dubina.skup(svi=svi, path=self.dp, max_age_s=0), [])
        os.remove(self.dp)
        self.citanje(kad(PON), [zdrav(i) for i in range(12)])            # a reading, no decision yet
        for svi in (False, True):
            self.assertEqual(dubina.skup(svi=svi, path=self.dp, max_age_s=0), [])
        self.odluka(kad(PON))
        self.assertEqual((len(self.skup()), len(self.skup(svi=True))), (12, 12))

    def test_never_raises(self):
        self.assertEqual(dubina.skup(path=self.dir, max_age_s=0), [])                       # a folder
        self.assertEqual(dubina.skup(path=os.path.join(self.dir, "nema", "x.db")), [])
        self.assertEqual(dubina.skup(path=12345), [])
        with mock.patch.object(dubina, "_citaj_skup", side_effect=RuntimeError("x")):
            self.assertEqual(dubina.skup(path=self.dp, max_age_s=0), [])
            self.assertEqual(dubina.mintovi(path=self.dp), frozenset())
        self.assertEqual(dubina.skup(), [])                               # the default path (DUBINA_DB of this test)

    def test_keys_order_and_words(self):
        now = kad(PON)
        self.prolaz(now, [zdrav(i, vol=100_000.0 * (i + 1)) for i in range(12)] + [zdrav(50, tr=100, vol=9e6)])
        rows = self.skup()
        self.assertEqual([tuple(r) for r in rows], [self.KLJUCEVI] * 12)
        self.assertEqual([r["symbol"] for r in rows], ["ZDR%02d" % i for i in range(11, -1, -1)])   # volume, largest first
        self.assertEqual(rows[0], {"mint": mint(11), "symbol": "ZDR11", "name": "Zdr11 Coin", "status": "u_skupu",
                                   "kod": None, "hr": "", "en": "", "od_ts": now, "do_ts": None, "puta": 1,
                                   "dana_ok": 1, "dana": 1, "mcap": 20e6, "liq": 500_000.0, "vol24": 1_200_000.0,
                                   "traders24": 900, "broj_ts": now - 600, "odluka_ts": now})
        self.assertEqual(dubina.mintovi(path=self.dp), frozenset(mint(i) for i in range(12)))
        svi = self.skup(svi=True)
        self.assertEqual([tuple(r) for r in svi], [self.KLJUCEVI] * 13)
        self.assertEqual([r["mint"] for r in svi[:12]], [r["mint"] for r in rows])   # members first
        self.assertEqual((svi[12]["status"], svi[12]["kod"], svi[12]["hr"], svi[12]["en"]),
                         ("kandidat", "malo_trgovaca", "Tokenom trguje premalo različitih novčanika.",
                          "Too few different wallets trade the token."))
        for r in svi:
            self.assertIsNone(BEZ_BROJKE.search(r["hr"] + r["en"]))

    def test_environment_path_and_cache(self):
        self.prolaz(kad(PON), [zdrav(i) for i in range(12)])
        self.assertEqual(dubina.db_path(), self.dp)
        prvi = dubina.skup()
        self.assertEqual(len(prvi), 12)
        prvi[0]["symbol"] = "PROMIJENJEN"                                 # a caller's change never reaches the cache
        prvi.pop()
        self.assertEqual([r["symbol"] for r in dubina.skup()].count("PROMIJENJEN"), 0)
        self.assertEqual(len(dubina.skup()), 12)
        con = sqlite3.connect(self.dp)                                    # a change behind the cache's back
        con.execute("UPDATE skup SET status='izvan' WHERE mint=?", (mint(0),))
        con.commit()
        con.close()
        self.assertEqual(len(dubina.skup()), 12)                          # cached
        self.assertEqual(len(dubina.skup(max_age_s=0)), 11)               # re-read on request
        with mock.patch.object(dubina.time, "monotonic", return_value=dubina.time.monotonic() + dubina.CFG["cache_s"] + 1):
            self.assertEqual(len(dubina.skup(svi=True)), 12)
        with mock.patch.dict(os.environ, {"DUBINA_DB": "", "DATA_DIR": self.dir}):
            self.assertEqual(dubina.db_path(), os.path.join(self.dir, "dubina.db"))
        with mock.patch.dict(os.environ, {"DUBINA_DB": "", "DATA_DIR": ""}):
            self.assertEqual(dubina.db_path(), os.path.join(ROOT, "dubina.db"))

    def test_the_job_refreshes_its_own_cache(self):
        zdravi = [zdrav(i) for i in range(12)]
        self.prolaz(kad(PON), zdravi)
        self.assertEqual(len(dubina.skup(path=self.dp)), 12)
        for j in range(7):
            self.citanje(kad(dan(1 + j)), [zdrav(i, vol=50_000.0 * (20 - i) + 1000 * j) for i in range(10)])
        self.assertEqual(dubina.skup(path=self.dp)[0]["vol24"], 50_000.0 * 20 + 6000)   # the reading's new numbers
        self.assertEqual(len(dubina.skup(path=self.dp)), 12)
        self.odluka(kad(dan(7)))
        self.assertEqual(len(dubina.skup(path=self.dp)), 10)              # and the decision, without waiting


class NistaSeNeBrise(Baza):
    def test_counts_never_fall_across_ten_passes(self):
        svi = [zdrav(i) for i in range(16)]
        zadnje = (0, 0)
        for n in range(10):
            tokeni = [t for i, t in enumerate(svi) if (i + n) % 5]         # every day other tokens drop off the list
            dubina.prolaz(now=kad(dan(n)), path=self.dp, klase_path=self.kp, log=self.linije.append)
            self.snimka(kad(dan(n)) + 3600, tokeni, starost_s=0)
            self.assertTrue(dubina.prolaz(now=kad(dan(n)) + 7200, path=self.dp, klase_path=self.kp,
                                          log=self.linije.append))
            sada = (self.sql("SELECT COUNT(*) FROM dan")[0][0], self.sql("SELECT COUNT(*) FROM skup")[0][0])
            self.assertGreaterEqual(sada[0], zadnje[0])
            self.assertGreaterEqual(sada[1], zadnje[1])
            zadnje = sada
        self.assertEqual(zadnje[1], 16)
        self.assertGreater(zadnje[0], 100)
        self.assertTrue(all(x.startswith("dubina: ") for x in self.linije))

    def test_source_has_no_removing_statement(self):
        with open(os.path.join(ROOT, "kvaliteta", "dubina.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertEqual(re.findall(r"\bDELETE\b|\bDROP\b", src), [])
        self.assertNotIn("INSERT OR REPLACE INTO skup", src)             # 15.6: it would wipe status, od_ts, puta
        self.assertNotIn("os.remove", src)
        self.assertNotIn("unlink", src)


class Izolacija(unittest.TestCase):
    def test_demo_researcher_and_shadow_book_cannot_see_the_set(self):
        """15.7: no trading or demo package reads the deep set. veliki/moc.py is the one allowed reader (the order of
        X searches in wp-x-dubina; it feeds no demo). veliki/replay.py uses the word "dubina" for something else."""
        rx = re.compile(r"kvaliteta\.dubina|from\s+kvaliteta\s+import[^\n]*\bdubina\b")
        gledano = 0
        for paket in ("veliki", "trade", "paper", "league"):
            for f in glob.glob(os.path.join(ROOT, paket, "**", "*.py"), recursive=True):
                if os.path.relpath(f, ROOT) == os.path.join("veliki", "moc.py"):
                    continue
                gledano += 1
                with open(f, encoding="utf-8") as h:
                    self.assertIsNone(rx.search(h.read()), os.path.relpath(f, ROOT))
        self.assertGreater(gledano, 20)

    def test_the_gate_does_not_know_the_set(self):
        with open(os.path.join(ROOT, "kvaliteta", "vrata.py"), encoding="utf-8") as f:
            src = f.read()
        kod = src.split('"""', 2)[2]                                      # everything after the module docstring
        self.assertNotIn("dubina", kod)
        self.assertNotIn("duboki", kod.lower())

    def test_no_network_and_no_key_in_the_module(self):
        with open(os.path.join(ROOT, "kvaliteta", "dubina.py"), encoding="utf-8") as f:
            src = f.read()
        for rijec in ("urllib", "requests", "http.client", "socket", "getenv(\"HELIUS", "API_KEY"):
            self.assertNotIn(rijec, src)


class Cli(Baza):
    def pokreni(self, *args, env=None):
        e = dict(os.environ)
        e.update(env or {})
        e.pop("DATA_DIR", None)
        return subprocess.run([sys.executable, os.path.join("kvaliteta", "dubina.py"), *args], cwd=ROOT, env=e,
                              capture_output=True, text=True, timeout=120)

    def test_prolaz_without_databases(self):
        r = self.pokreni("prolaz")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(r.stdout, "dubina: dan nije zabilježen (nema spremišta klasa); još nema nijednog čitanja\n")
        self.assertEqual(sorted(os.listdir(self.dir)), ["dubina.db"])
        for t in ("skup", "dan", "kv"):
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM {t}"), [(0,)])
        r = self.pokreni("status")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "dubina: zadnja odluka nikad, zadnje čitanje nikad; 0 u skupu, 0 izvan, 0 kandidata\n")

    def test_prolaz_and_status_with_a_class_store(self):
        import time
        now = int(time.time())
        vrata.spremi_klase([zdrav(i) for i in range(12)] + [zdrav(50, tr=100)] + punilo(), now=now - 300, path=self.kp)
        r = self.pokreni("prolaz")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        linije = r.stdout.splitlines()
        self.assertEqual(len(linije), 2)
        self.assertRegex(linije[0], r"^dubina: dan \d{4}-\d\d-\d\d: 13 kandidata, 12 prolazi$")
        self.assertTrue(linije[1].startswith("dubina: tjedna odluka: 12 u skupu (ušlo 12: "), linije[1])
        r = self.pokreni("prolaz")                                        # the same snapshot: nothing to note, exit 0
        self.assertEqual(r.returncode, 0)                                 # (this test runs on the real clock, so it
        self.assertRegex(r.stdout.splitlines()[0],                        # does not count on the day or the week)
                         r"^dubina: dan nije zabilježen \(ista snimka klasa je već zabilježena\); zadnje čitanje ")
        r = self.pokreni("status")
        self.assertEqual(r.returncode, 0)
        linije = r.stdout.splitlines()
        self.assertTrue(all(x.startswith("dubina: ") for x in linije))
        self.assertIn("12 u skupu, 0 izvan, 1 kandidata", linije[0])
        self.assertEqual(len([x for x in linije if "u skupu  ZDR" in x]), 12)
        self.assertIn("dubina:   kandidat ZDR50: Tokenom trguje premalo različitih novčanika.", r.stdout)
        self.assertEqual(sorted(f for f in os.listdir(self.dir) if not f.endswith(("-wal", "-shm"))),
                         ["dubina.db", "kvaliteta.db"])

    def test_exit_one_only_when_a_step_raised(self):
        r = self.pokreni("prolaz", env={"DUBINA_DB": os.path.join(self.dir, "nema_mape", "dubina.db")})
        self.assertEqual(r.returncode, 1)
        linije = r.stdout.splitlines()
        self.assertEqual(len(linije), 2)                                  # both steps tried, one line each
        self.assertTrue(linije[0].startswith("dubina: čitanje nije uspjelo (OperationalError"), linije)
        self.assertTrue(linije[1].startswith("dubina: odluka nije uspjelo (OperationalError"), linije)
        r = self.pokreni("status", env={"DUBINA_DB": os.path.join(self.dir, "nema_mape", "dubina.db")})
        self.assertEqual((r.returncode, r.stdout), (0, "dubina: baze još nema (posao još nije prošao)\n"))

    def test_one_step_failing_does_not_stop_the_other(self):
        self.snimka(kad(PON), [zdrav(i) for i in range(12)])
        with mock.patch.object(dubina, "zabiljezi", side_effect=ValueError("x")), \
                mock.patch.object(dubina, "odluci") as odl:
            self.assertFalse(dubina.prolaz(now=kad(PON), path=self.dp, klase_path=self.kp, log=self.linije.append))
        odl.assert_called_once()
        self.assertEqual(self.linije, ["dubina: čitanje nije uspjelo (ValueError: x)"])

    def test_default_log_prints_one_flushed_line_with_the_prefix(self):
        with mock.patch("builtins.print") as pr:
            dubina.zabiljezi(now=kad(PON), path=self.dp, klase_path=self.kp)
        pr.assert_called_once_with("dubina: dan nije zabilježen (nema spremišta klasa); još nema nijednog čitanja",
                                   flush=True)


if __name__ == "__main__":
    unittest.main()
