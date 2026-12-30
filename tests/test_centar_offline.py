"""OBAVIJESTI, the rules (25.12.2026.): upozorenja/izvori.py (what counts as an event) and upozorenja/centar.py (once,
merged, capped, silent first run, per user). Temporary databases, no network."""
import calendar
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import upozorenja  # noqa: E402
from kol import store as kstore  # noqa: E402
from kvaliteta import zdravlje  # noqa: E402
from league import copy as lcopy, roles, store as lstore  # noqa: E402
from makroinf import mood, store as mstore  # noqa: E402
from makrosit import collect, kitovi, zakljucak  # noqa: E402
from tests import prekidaci  # noqa: E402
from ui import novo as novo_ui, xsvjeze  # noqa: E402
from upozorenja import centar as C, izvori as I, store as S  # noqa: E402
from veliki import midcap  # noqa: E402

H, D = 3600, 86400
NOW = calendar.timegm((2026, 12, 28, 11, 0, 0))          # 12:00 in Zagreb
A = "So1" + "a" * 40
B = "So1" + "b" * 40


def ids(rows):
    return [r["hr"] for r in rows]


class Baza(unittest.TestCase):
    """All sources in temporary files; the seeding pass is done unless a test asks for the first run."""
    UPOZ = "off"

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = lambda n: os.path.join(self.tmp, n)  # noqa: E731
        self.novosti = p("novosti.json")
        self.pisi_novosti([])
        for m in (mock.patch.dict(os.environ, {"DATA_DIR": self.tmp, "UPOZORENJA": self.UPOZ, "MIDCAP_DB": p("midcap.db")}),
                  mock.patch.object(lstore, "DB", p("league.db")), mock.patch.object(collect, "DB", p("makro_sit.db")),
                  mock.patch.object(kstore, "DB", p("kol.db")), mock.patch.object(I, "_mi", lambda: p("makroinf.db")),
                  mock.patch.object(novo_ui, "FILE", self.novosti), mock.patch.object(I, "najbolji", lambda: frozenset(self.top)),
                  mock.patch.object(I, "smiju_van", lambda ms: set(ms) - self.losi),
                  mock.patch("ui.ekran.nacin", return_value="nitko")):      # 29.12.: with the new look there is no notice of our conclusion any more (its own test)
            m.start()
            self.addCleanup(m.stop)
        os.environ.pop("OBAVIJESTI_CENTAR", None)
        self.top, self.losi = {"alfa"}, set()
        self.ms = sqlite3.connect(p("makro_sit.db"))
        self.ms.executescript(collect.SCHEMA)
        zakljucak.ensure(self.ms)
        self.mi = sqlite3.connect(p("makroinf.db"))
        self.mi.executescript(mstore.SCHEMA)
        self.kol = kstore.connect(p("kol.db"))
        self.con = lstore.connect(p("league.db"))
        self.con.executescript(lcopy.SCHEMA)
        self.con.commit()
        S.ensure(self.con)
        for c in (self.ms, self.mi, self.kol, self.con):
            self.addCleanup(c.close)
        self.reset()
        self.addCleanup(self.reset)

    def reset(self):
        C._OD["ime"] = I._ROK["t"] = None
        for d in (C._ZIG, C._BROJ, C._LOG, novo_ui._cache):
            d.clear()
        novo_ui._cache.update(mtime=None, items=[])

    def sjeme(self):
        S.kv_put(self.con, C.SJEME, {k: 1 for k in I.IZVORI})
        self.con.commit()

    def prolaz(self, now=NOW, restart=False):
        if restart:
            self.reset()
        plan, cijelo = C.pripremi(self.con, now)
        self.assertTrue(cijelo)
        C.upisi(self.con, plan)
        self.con.commit()
        C._BROJ.clear()
        return plan

    def vidi(self, user="Ana", now=NOW, **kw):
        return C.lista(user, now=now, **kw)["redovi"]

    def pisi_novosti(self, items):
        with open(self.novosti, "w", encoding="utf-8") as f:
            json.dump(items, f)
        t = time.time() + getattr(self, "_t", 0)
        self._t = getattr(self, "_t", 0) + 5
        os.utime(self.novosti, (t, t))

    def snap(self, src, ts, data):
        self.ms.execute("INSERT OR REPLACE INTO snap VALUES (?,?,1,?,NULL)", (src, int(ts), json.dumps(data)))
        self.ms.commit()

    def btc(self, ts, pct, kind="leverage", t1=None, t0=None, kept=1.0, **kw):
        t1 = ts - H if t1 is None else t1
        chg = {"leverage": .05, "closing": -.05, "usual": .015, "flat": .002}.get(kind)
        self.snap("btcminuta", ts, {"_iz": ["hyperliquid"], "kind": kind, "bets": {"kind": kind, "chg": chg, "now": chg, "lim": .02} if chg else None,
                                    "mv": {"sign": 1 if pct > 0 else -1, "pct": pct, "t1": t1, "kept": kept, "t0": t1 - 4 * H if t0 is None else t0}, **kw})

    def zk(self, ts, lean, sure="weak"):
        self.ms.execute("INSERT INTO zk (ts, src, lean, data) VALUES (?,?,?,?)", (int(ts), "ai", lean, json.dumps({"sure": sure, "_iz": ["hyperliquid"]})))
        self.ms.commit()

    def kit(self, ts, poz, acc=("a", "b")):
        kitovi.spremi_velike(self.ms, ts, {x: [(c, u) for y, c, u in poz if y == x] for x in acc})

    def poziv(self, handle, mint, ts, sym="WIF", kind="call", deleted=None):
        self.kol.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind, symbol, deleted_ts) VALUES (?,?,?,?,?,?,?)",
                         (f"{handle}{mint}{ts}", mint, handle, int(ts), kind, sym, deleted))
        self.kol.commit()

    def prati(self, user, handle, od=NOW - 9 * D, kind="kol"):
        self.con.execute("INSERT INTO follows (user, kind, target, created) VALUES (?,?,?,?)", (user, kind, handle, int(od)))
        self.con.commit()

    def raspolozenje(self, promjene, ts=NOW, ep=20, followers=5):
        for p in promjene:
            self.mi.execute("INSERT OR REPLACE INTO scores (handle, data) VALUES (?,?)",
                            (p["h"], json.dumps({"prediktivno": {"n_epizoda": ep}})))
            self.mi.execute("INSERT OR REPLACE INTO accounts (handle, followers) VALUES (?,?)", (p["h"], followers))
        self.mi.execute("INSERT OR REPLACE INTO kv VALUES ('raspolozenje', ?)", (json.dumps({"promjene": promjene}),))
        self.mi.execute("INSERT OR REPLACE INTO mood_d VALUES (?,?,?,'{}')", (ts // D * D, "24h", int(ts)))
        self.mi.commit()

    @staticmethod
    def flip(h, sada="down", asset="BTC", ts=NOW - H, i="1"):
        return {"h": h, "asset": asset, "prije": "up" if sada == "down" else "down", "sada": sada, "sada_ts": int(ts), "sada_id": i}


class PrviProlaz(Baza):
    def test_everything_old_is_recorded_silently_and_only_todays_news_is_shown(self):
        self.btc(NOW, 0.06)
        self.zk(NOW - H, "up", "medium")
        self.kit(NOW - 6 * H, [])
        self.kit(NOW, [("a", "BTC", 30_000_000)])
        for i in range(8):
            self.poziv("alfa", A[:-1] + "abcdefgh"[i], NOW - H - i)
        self.raspolozenje([self.flip("makro")])
        for n in range(3):
            self.snap("korel", NOW - n * D, {"concl": [{"key": "fng|btc_f3", "sign": 1}]})
        self.pisi_novosti([{"datum": "2026-12-28", "naslov": "Druga", "naslov_en": "Second"},
                           {"datum": "2026-12-28", "naslov": "Prva", "naslov_en": "First"}, {"datum": "2026-12-20", "naslov": "Stara"}])
        self.prolaz()
        self.assertEqual(ids(self.vidi()), ["Novo u aplikaciji: Druga i još 1 novost."])
        self.assertGreater(self.con.execute("SELECT COUNT(*) FROM upoz_vijest WHERE istek=0").fetchone()[0], 10)
        self.assertEqual(C.broj("Ana", NOW), 1)
        self.assertEqual(self.prolaz(NOW + 600), [])                         # nothing to write: no lock
        self.assertEqual(self.prolaz(NOW + 1200, restart=True), [])          # a restart repeats nothing

    def test_a_source_that_comes_later_is_seeded_on_its_own(self):
        self.btc(NOW, 0.01)
        self.prolaz()
        self.kit(NOW, [("a", "BTC", 30_000_000)])                            # the first reading: nothing to compare with
        self.prolaz(NOW + 600)
        self.assertEqual(self.vidi(), [])
        self.kit(NOW + 6 * H, [("a", "BTC", 30_000_000), ("b", "ETH", -25_000_000)])
        self.prolaz(NOW + 6 * H)
        self.assertEqual(len(self.vidi(now=NOW + 6 * H)), 1)                 # the second one is news

    def test_an_empty_installation_is_quiet(self):
        self.assertEqual(self.vidi(), [])
        self.prolaz()
        self.assertEqual(self.vidi(), [])


class Trziste(Baza):
    def setUp(self):
        super().setUp()
        self.sjeme()

    def test_sudden_move_with_its_cause_in_both_languages(self):
        self.btc(NOW, 0.052)
        self.prolaz()
        r = self.vidi()[0]
        self.assertEqual(r["hr"], "Bitcoin je naglo porastao 5,2\u00a0% u 5 sati, a s njim su na jednoj velikoj burzi rasle i oklade s posuđenim novcem.")
        self.assertEqual(r["en"], "Bitcoin jumped 5.2% in 5 hours, and bets with borrowed money on one large exchange grew with it.")

    def test_just_under_the_limit_or_too_old_is_nothing(self):
        self.btc(NOW, 0.0399)
        self.prolaz()
        self.btc(NOW + 60, 0.08, t1=NOW - 8 * H)
        self.prolaz(NOW + 60)
        self.assertEqual(self.vidi(), [])

    def test_a_move_that_grows_and_shifts_its_start_stays_one_row(self):
        for i, pct in enumerate((0.045, 0.06, 0.055)):
            t = NOW + i * H
            self.btc(t, -pct, kind=("nodata", "closing", "closing")[i], t0=NOW - (5 - i) * H)
            self.prolaz(t, restart=True)
        rows = self.vidi(now=NOW + 3 * H)
        self.assertEqual(len(rows), 1)
        self.assertIn("pao 6\u00a0%", rows[0]["hr"])
        self.assertIn("dok su se na jednoj velikoj burzi zatvarale oklade s posuđenim novcem", rows[0]["hr"])
        self.assertEqual(rows[0]["ts"], NOW)                                 # no new ring

    def test_conclusion_only_when_the_direction_really_changes(self):
        self.zk(NOW - 9 * H, "up", "medium")
        self.con.execute("INSERT INTO upoz_vijest (ts, vrsta, kljuc, data, istek) VALUES (1,'zak','zak:1','{\"lean\": \"up\"}',0)")
        for k, (lean, sure, n) in enumerate((("up", "medium", 0), ("even", "medium", 0), ("down", "weak", 0), ("down", "weak", 1),
                                             ("even", "weak", 1), ("down", "medium", 1))):
            self.zk(NOW + k * 600, lean, sure)
            self.prolaz(NOW + k * 600)
            self.assertEqual(len(self.vidi(now=NOW + H)), n, k)
        self.assertIn("prema dolje", self.vidi(now=NOW + H)[0]["hr"])

    def znam(self, lean):
        self.con.execute("INSERT INTO upoz_vijest (ts, vrsta, kljuc, data, istek) VALUES (1,'zak','zak:1',?,0)", (json.dumps({"lean": lean}),))

    def test_a_conclusion_that_flips_back_within_a_day_never_leaves_the_opposite_on_the_page(self):
        self.znam("up")
        for h, lean, smjer in ((0, "down", "dolje"), (3, "up", "gore"), (6, "up", "gore"), (9, "down", "dolje")):
            self.zk(NOW + h * H, lean, "medium")
            self.prolaz(NOW + h * H)
            r = self.vidi(now=NOW + h * H)
            self.assertEqual((len(r), smjer in r[0]["hr"]), (1, True), h)
        self.assertEqual(r[0]["hr"], "Naš zaključak za Bitcoin promijenio se više puta unutar jednog dana: sada više znakova pokazuje prema dolje.")
        self.zk(NOW + 34 * H, "up", "medium")
        self.prolaz(NOW + 34 * H)
        self.assertEqual(["gore" in r["hr"] for r in self.vidi(now=NOW + 34 * H)], [True, False])   # a new day, a new row

    def test_a_conclusion_over_the_days_limit_waits_and_the_old_row_goes(self):
        self.znam("up")
        self.zk(NOW, "down", "medium")
        self.prolaz()
        t = NOW + 25 * H
        self.zk(t, "up", "medium")
        with mock.patch.object(C, "STROP_SVI", 0):
            self.prolaz(t)
            self.assertEqual(self.vidi(now=t + 1), [])
            self.assertEqual(self.prolaz(t + 600), [])                       # waiting writes nothing
        self.prolaz(t + 1200)
        self.assertIn("prema gore", self.vidi(now=t + 1200)[0]["hr"])

    def test_the_new_look_says_no_direction_and_takes_off_the_row_that_does(self):
        """29.12.: the first screen shows no direction until our own record has earned it, so no notice may."""
        self.znam("up")
        self.zk(NOW, "down", "medium")
        self.prolaz()
        self.assertIn("prema dolje", self.vidi()[0]["hr"])
        with mock.patch("ui.ekran.nacin", return_value="svi"):
            self.zk(NOW + 6 * H, "up", "medium")
            self.prolaz(NOW + 6 * H)
            self.assertEqual(self.vidi(now=NOW + 6 * H + 1), [])
            self.zk(NOW + 12 * H, "down", "medium")
            self.prolaz(NOW + 12 * H)
            self.assertEqual(self.vidi(now=NOW + 12 * H + 1), [])
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "ekran.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"tko": "svi"})                      # as shipped: whoever takes the word back brings the notice back too

    def test_a_move_given_back_says_so_and_a_slow_one_is_not_sudden(self):
        self.btc(NOW, 0.05)
        self.prolaz()
        self.btc(NOW + H, 0.05, t1=NOW - H, kept=0.1)
        self.prolaz(NOW + H)
        r = self.vidi(now=NOW + H)
        self.assertEqual(ids(r), ["Bitcoin je naglo porastao 5\u00a0% u 5 sati (više od pola već se vratilo), a s njim su na jednoj velikoj burzi rasle i oklade s posuđenim novcem."])
        self.assertEqual(r[0]["en"], "Bitcoin jumped 5% in 5 hours (more than half is already undone), and bets with borrowed money on one large exchange grew with it.")
        self.btc(NOW + 2 * H, -0.05, kind="nodata", t1=NOW + H, t0=NOW - 11 * H)
        k = I.btc(NOW + 2 * H)["kand"][0]
        self.assertEqual((k["hr"], k["en"]), ("Bitcoin je pao 5\u00a0% u 13 sati.", "Bitcoin fell 5% in 13 hours."))

    def test_hardly_changed_is_said_only_when_it_hardly_did(self):
        """28.12. (check): +4 % where 2 % is usual was "the number of bets hardly changed". And it is the bets that are measured, not how many there are."""
        for kind, hr, en in (("flat", "a oklade s posuđenim novcem na jednoj velikoj burzi jedva su se promijenile.", "while bets with borrowed money on one large exchange hardly changed."),
                             ("usual", "a oklade s posuđenim novcem na jednoj velikoj burzi mijenjale su se kao i inače.", "while bets with borrowed money on one large exchange changed as they usually do.")):
            for pct in (.05, -.05):
                self.btc(NOW, pct, kind)
                k = I.btc(NOW)["kand"][0]
                self.assertTrue(k["hr"].endswith(hr) and k["en"].endswith(en), k)
        for x in I.UZROK.values():
            self.assertNotRegex(" ".join(x), r"\bbroj|\bnumber")

    def test_the_report_of_the_code_before_gives_no_cause(self):
        """28.12. (check): until the first pass after the deploy the newest report is the old one. Its "leverage" was read on other exchanges, the card does not take it, and the bell did."""
        prekidaci.staro(self)            # that row says nothing of its sources: with the old exchanges switched off (izvori.json) the bell does not see it at all
        for kind in ("leverage", "closing", "spot"):
            self.snap("btcminuta", NOW, {"kind": kind, "oi": {"move": .06, "now": .06}, "mv": {"sign": 1, "pct": .05, "t0": NOW - 5 * H, "t1": NOW - H, "kept": 1.0}})
            k = I.btc(NOW)["kand"][0]
            self.assertEqual((k["hr"], k["en"]), ("Bitcoin je naglo porastao 5\u00a0% u 5 sati.", "Bitcoin jumped 5% in 5 hours."))

    def test_what_we_no_longer_claim_leaves_the_page(self):
        """28.12. (check): "mostly from real buying" stayed on the list for up to three days after the code that wrote it was gone. The row itself is kept."""
        def stara(x, ts):
            self.con.execute("INSERT INTO upoz_vijest (ts, dan, kat, vrsta, user, kljuc, skupina, n, hr, en, href, data, istek) VALUES (?,?,'trziste','btc','',?,'btc:up',1,"
                             "'Bitcoin je naglo porastao, najviše zbog prave kupnje.','x','/pregled',?,?)", (ts, C.dan(ts), f"btc:up:{ts}:spot:{x}", json.dumps({"x": x}), ts + 3 * D))
            self.con.commit()
        stara(5.0, NOW - D - H)
        self.assertEqual(len(self.vidi()), 1)
        self.prolaz()                                                        # nothing new happened: it goes all the same
        self.assertEqual(self.vidi(), [])
        stara(7.0, NOW - 2 * H)                                              # of today, and larger than the move of now: it would have kept its sentence
        self.btc(NOW, .05)
        self.prolaz()
        self.assertEqual(ids(self.vidi()), ["Bitcoin je naglo porastao 5\u00a0% u 5 sati, a s njim su na jednoj velikoj burzi rasle i oklade s posuđenim novcem."])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM upoz_vijest WHERE vrsta='btc'").fetchone()[0], 3)
        self.assertEqual(self.prolaz(NOW + 600), [])                         # once, and never a row of today's code


class Veliki(Baza):
    def setUp(self):
        super().setUp()
        self.sjeme()

    def dva(self, prije, sada, acc=("a", "b"), acc2=("a", "b")):
        self.kit(NOW - 6 * H, prije, acc)
        self.kit(NOW, sada, acc2)
        self.prolaz()
        return ids(self.vidi())

    def test_opened(self):
        self.assertEqual(self.dva([], [("a", "ETH", 34_700_000)]), [
            "Jedan od najvećih računa na jednoj velikoj burzi otvorio je long na Ethereum od oko 35 milijuna dolara, znači kladi se na rast."])

    def test_turned_around(self):
        self.assertEqual(self.dva([("a", "BTC", -30_000_000)], [("a", "BTC", 21_000_000)]), [
            "Jedan od najvećih računa na jednoj velikoj burzi promijenio je stranu na Bitcoinu: prije se kladio na pad, a sada drži long od oko 21 milijun dolara."])

    def test_closed(self):
        self.assertEqual(self.dva([("a", "SOL", -12_000_000)], []), [
            "Jedan od najvećih računa na jednoj velikoj burzi zatvorio je short na Solanu od oko 12 milijuna dolara, znači više se ne kladi na pad."])

    def test_a_position_that_only_grew_is_not_opened(self):
        self.assertEqual(self.dva([("a", "BTC", 4_900_000)], [("a", "BTC", 21_000_000)]), [
            "Jedan od najvećih računa na jednoj velikoj burzi jako je povećao long na Bitcoin, sada na oko 21 milijun dolara, znači kladi se na rast."])

    def test_opened_and_closed_in_one_day_says_both(self):
        for h, poz in ((-12, []), (-6, [("a", "BTC", 30_000_000)]), (0, [])):
            self.kit(NOW + h * H, poz)
            self.prolaz(NOW + h * H)
        self.assertEqual(ids(self.vidi()), ["Jedan od najvećih računa na jednoj velikoj burzi otvorio je pa unutar jednog dana zatvorio long na "
                                            "Bitcoin od oko 30 milijuna dolara."])

    def test_an_answer_without_positions_data_is_an_account_not_read(self):
        st = {"assetPositions": [{"position": {"coin": "BTC", "szi": "600", "positionValue": "60000000", "entryPx": "1"}}]}
        with mock.patch.object(kitovi, "addresses", return_value=(["0x" + "1" * 40], False)):
            for i, odg in enumerate((st, {}, None, {"assetPositions": None}, st)):
                with mock.patch.object(collect, "_json", return_value=odg):
                    kitovi.src_hl_kitovi(NOW + i * H, self.ms, sleep=lambda s: None)
                self.prolaz(NOW + i * H)
                self.assertEqual(self.vidi(now=NOW + i * H), [], odg)
            with mock.patch.object(collect, "_json", return_value={"assetPositions": []}):
                kitovi.src_hl_kitovi(NOW + 5 * H, self.ms, sleep=lambda s: None)
        self.prolaz(NOW + 5 * H)
        self.assertIn("zatvorio", self.vidi(now=NOW + 5 * H)[0]["hr"])

    def test_not_an_event(self):
        for prije, sada, acc2 in (([("a", "BTC", 30_000_000)], [], ("b",)),                       # not read: not "closed"
                                  ([], [("a", "BTC", 30_000_000)], ("b",)),
                                  ([], [("a", "BTC", 19_900_000)], ("a", "b")),
                                  ([("a", "BTC", 19_000_000)], [("a", "BTC", 21_000_000)], ("a", "b")),   # the price moved
                                  ([("a", "BTC", 30_000_000)], [("a", "BTC", 15_000_000)], ("a", "b"))):
            self.ms.execute("DELETE FROM kv")
            self.assertEqual(self.dva(prije, sada, acc2=acc2), [], (prije, sada))

    def test_an_account_missed_once_is_compared_with_the_reading_before(self):
        self.kit(NOW - 12 * H, [("a", "BTC", 30_000_000)])
        self.kit(NOW - 6 * H, [], acc=("b",))
        self.kit(NOW, [])
        self.prolaz()
        self.assertEqual(len(self.vidi()), 1)
        self.ms.execute("DELETE FROM kv")
        self.kit(NOW - 20 * H, [("b", "BTC", 30_000_000)])                   # too long ago to say when
        self.kit(NOW + 60, [])
        self.prolaz(NOW + 60)
        self.assertEqual(len(self.vidi()), 1)

    def test_one_account_flipping_all_day_is_one_row(self):
        self.kit(NOW - 6 * H, [("a", "BTC", 30_000_000)])
        for i in range(4):
            self.kit(NOW + i * 5 * H, [("a", "BTC", (-1) ** (i + 1) * 30_000_000)])
            self.prolaz(NOW + i * 5 * H)
        rows = self.vidi(now=NOW + 15 * H)
        self.assertEqual(len(rows), 1)
        self.assertIn("više je puta unutar jednog dana mijenjao okladu na Bitcoin, a sada drži long", rows[0]["hr"])

    def test_two_a_day_the_largest_first(self):
        poz = [(x, "BTC", 1_000_000 * m) for x, m in (("a", 21), ("b", 90), ("c", 40))]
        t = self.dva([], poz, ("a", "b", "c"), ("a", "b", "c"))
        self.assertEqual(sorted(re.search(r"oko (\d+)", x).group(1) for x in t), ["40", "90"])

    def test_the_whale_table_does_not_change_and_holds_no_new_field(self):
        st = {"assetPositions": [{"position": {"coin": c, "szi": s, "positionValue": v, "entryPx": "1"}} for c, s, v in
                                 (("BTC", "300", "30000000"), ("ETH", "-9000", "25000000"), ("SOL", "1", "50"))]}
        self.assertEqual(kitovi.velike(st), [("BTC", 30_000_000), ("ETH", -25_000_000)])
        with mock.patch.object(kitovi, "addresses", return_value=(["0x" + "1" * 40], False)), \
                mock.patch.object(collect, "_json", return_value=st):
            out = kitovi.src_hl_kitovi(NOW, self.ms, sleep=lambda s: None)
        want = dict(kitovi.aggregate(kitovi.positions(st, "0x" + "1" * 40), 1), calls=1)
        self.assertEqual(out, want)
        self.assertNotIn("ETH", json.dumps(out))
        kv = self.ms.execute("SELECT v FROM kv WHERE k=?", (kitovi.VELIKE_KV,)).fetchone()[0]
        self.assertNotIn("0x", kv)
        for i in range(5):
            self.kit(NOW + i, [])
        self.assertEqual(len(json.loads(self.ms.execute("SELECT v FROM kv WHERE k=?", (kitovi.VELIKE_KV,)).fetchone()[0])), 3)


class Influenceri(Baza):
    def setUp(self):
        super().setUp()
        self.sjeme()

    def test_a_top_influencer_for_everyone_a_followed_one_for_the_follower(self):
        self.prati("Ana", "Beta")
        self.prati("Iva", "gama,beta", kind="ekipa")
        self.prati("Eva", "beta", od=NOW - 60)                               # started following after the call
        self.poziv("Alfa", A, NOW - H)
        self.poziv("beta", B, NOW - H, sym="$BONK")
        self.poziv("nitko", B, NOW - H)
        self.prolaz()
        self.assertEqual(sorted(ids(self.vidi("ana"))), [
            "@Alfa, jedan od influencera s najboljim izmjerenim pozivima, spomenuo je WIF.",
            "@beta, influencer kojeg pratiš, objavio je poziv za BONK."])
        self.assertEqual([len(self.vidi(u)) for u in ("Iva", "Eva", "Marko")], [2, 1, 1])

    def test_a_followed_top_influencer_is_told_to_the_follower_once_also_over_the_shared_limit(self):
        self.top = {"alfa", "x1", "x2"}
        self.prati("Ana", "alfa")
        self.poziv("alfa", A, NOW - 5 * H)
        self.prolaz()
        moj = ["@alfa, influencer kojeg pratiš, objavio je poziv za WIF."]
        self.assertEqual(ids(self.vidi("ana")), moj)                         # his own row instead of the shared one
        self.assertEqual((C.broj("Ana", NOW), C.broj("Marko", NOW)), (1, 1))
        self.assertIn("najboljim", ids(self.vidi("Marko"))[0])
        self.poziv("x1", A[:-1] + "c", NOW - 4 * H, sym="C")
        self.prolaz(NOW + 60)                                                # the second shared one of the day
        self.poziv("alfa", B, NOW - 3 * H, sym="BONK")
        self.prolaz(NOW + 120)
        self.assertEqual([len(self.vidi(u, now=NOW + 120)) for u in ("Ana", "Marko")], [3, 2])
        self.assertIn("poziv za BONK", ids(self.vidi("Ana", now=NOW + 120))[0])

    def test_never(self):
        self.prati("Ana", "beta")
        self.losi = {B}
        self.poziv("alfa", B, NOW - H)                                       # an unhealthy or unchecked token
        self.poziv("alfa", A, NOW - H, kind="bot")
        self.poziv("beta", A, NOW - H, deleted=NOW)
        self.poziv("alfa", A[:-1] + "c", NOW - H, sym="visit x.com/abc")      # a link instead of a name
        self.poziv("alfa", A[:-1] + "d", NOW - 9 * D)                        # not the first time he names it
        self.poziv("alfa", A[:-1] + "d", NOW - H)
        self.poziv("alfa", A[:-1] + "e", NOW - 30 * H)                       # old
        with mock.patch("kol.shillers.is_shill", side_effect=lambda h: h.lower() == "beta"):
            self.poziv("beta", A[:-1] + "f", NOW - H)                        # paid
            self.prolaz()
        self.assertEqual(self.vidi(), [])

    def test_the_same_token_by_several_is_one_row_also_over_the_limit(self):
        self.top = {"alfa", "beta", "gama", "delta"}
        self.poziv("alfa", A, NOW - 4 * H)
        self.poziv("alfa", B, NOW - 3 * H, sym="BONK")
        self.poziv("alfa", A[:-1] + "c", NOW - 2 * H, sym="TRECI")            # over the day's limit
        self.prolaz()
        self.poziv("beta", A, NOW - H)
        self.poziv("gama", A, NOW - H)
        self.prolaz(NOW + 600)
        self.assertEqual(sorted(ids(self.vidi())), ["3 influencera unutar jednog dana spomenula su WIF.",
                                                    "@alfa, jedan od influencera s najboljim izmjerenim pozivima, spomenuo je BONK."])

    def test_change_of_mind(self):
        self.raspolozenje([self.flip("makro")])
        self.prolaz()
        self.assertEqual(ids(self.vidi()), ["Influencer @makro promijenio je mišljenje o Bitcoinu: prije je očekivao rast, a sada pad."])
        self.raspolozenje([self.flip("makro"), self.flip("drugi", "up", "SOL"), self.flip("treci", i="7")], NOW + H)
        self.prolaz(NOW + H)
        r = self.vidi(now=NOW + H)
        self.assertEqual(ids(r), ["3 influencera promijenila su mišljenje: @makro sada očekuje pad Bitcoina, @drugi rast Solane, "
                                  "a @treci pad Bitcoina."])
        self.assertEqual(r[0]["href"], "/kol#makro")
        # @makro turned back: he leaves the row, the others stay; nobody left = no row
        self.raspolozenje([self.flip("drugi", "up", "SOL"), self.flip("treci", i="8")], NOW + 2 * H)
        self.prolaz(NOW + 2 * H)
        self.assertEqual(self.vidi(now=NOW + 2 * H)[0]["en"], "2 influencers changed their mind: @drugi now expects Solana to rise and "
                                                             "@treci expects Bitcoin to fall.")
        self.raspolozenje([self.flip("novi")], NOW + 3 * H)
        self.prolaz(NOW + 3 * H)
        r = self.vidi(now=NOW + 3 * H)
        self.assertEqual((len(r), "@novi" in r[0]["hr"], r[0]["href"]), (1, True, "/kol-makro/novi"))
        self.raspolozenje([], NOW + 4 * H)
        self.prolaz(NOW + 4 * H)
        self.assertEqual(self.vidi(now=NOW + 4 * H), [])

    def test_one_person_two_coins(self):
        self.raspolozenje([self.flip("makro"), self.flip("makro", "up", "SOL", i="2")])
        self.prolaz()
        r = self.vidi()
        self.assertEqual(ids(r), ["Influencer @makro promijenio je mišljenje: sada očekuje pad Bitcoina i rast Solane."])
        self.assertEqual(r[0]["href"], "/kol-makro/makro")

    def raspolozi(self, objave, t):
        """The real mood.flips() over [(id, direction, ts)] of one account."""
        cs = mood.Calls([dict(id=i, handle="makro", asset="BTC", direction=s, ts=ts) for i, s, ts in objave if ts < t])
        with mock.patch.object(mood, "countable", return_value=True):
            f = mood.flips(cs, t)
        self.raspolozenje(f, t)
        self.prolaz(t)
        return f

    def test_a_change_of_mind_is_told_once_however_often_he_repeats_it(self):
        objave = [(1, "up", NOW - 20 * D), (2, "up", NOW - 4 * D)] + [(10 + d, "down", NOW + d * D - H) for d in range(9)]
        n = lambda: self.con.execute("SELECT COUNT(*) FROM upoz_vijest WHERE istek>0").fetchone()[0]  # noqa: E731
        prije = set()
        for d in range(9):
            for f in self.raspolozi(objave, NOW + d * D):
                prije.add(f["prije_id"])
            self.assertEqual(n(), 1, d)
        self.assertEqual(prije, {"1", "2"})                                  # the earlier post changes too: no key for "once"

    def test_an_old_change_is_not_news_after_the_first_silent_pass(self):
        self.con.execute("DELETE FROM upoz_kv")
        objave = [(1, "up", NOW - 20 * D), (2, "down", NOW - 4 * D), (3, "down", NOW + H), (4, "down", NOW + D)]
        for t in (NOW, NOW + 2 * H, NOW + D + H):
            self.assertTrue(self.raspolozi(objave, t))
            self.assertEqual(self.vidi(now=t), [])

    def test_turned_back_after_two_days_and_a_real_change_later(self):
        objave = [(1, "up", NOW - 20 * D), (2, "down", NOW - H), (3, "up", NOW + 2 * D), (4, "down", NOW + 15 * D)]
        self.raspolozi(objave, NOW)
        self.assertIn("a sada pad", self.vidi()[0]["hr"])
        self.raspolozi(objave, NOW + 2 * D + H)
        self.assertEqual(self.vidi(now=NOW + 2 * D + H), [])                 # it does not go on saying the opposite
        self.raspolozi(objave, NOW + 15 * D + H)
        self.assertEqual(len(self.vidi(now=NOW + 15 * D + H)), 1)

    def citano(self, vrsta, ts):
        """The last good reading of X, as ui/xsvjeze sees it."""
        xsvjeze._CACHE.clear()
        if vrsta == "makro":
            self.mi.execute("INSERT OR REPLACE INTO daily_fetch VALUES ('makro', ?, 1)", (int(ts),))
            self.mi.commit()
        else:
            self.kol.execute("INSERT OR REPLACE INTO searches (target, kind, last_ts, n) VALUES ('tl:alfa', 'timeline', ?, 1)", (int(ts),))
            self.kol.commit()

    def test_reading_x_comes_back_and_only_the_last_day_is_news(self):
        """25.12.: nothing is told while no new posts arrive; when they do, only posts younger than 24 h."""
        self.addCleanup(xsvjeze._CACHE.clear)
        self.prati("Ana", "beta")
        self.citano("influenceri", NOW - 6 * D)
        self.poziv("alfa", A, NOW - 2 * H)                                   # one post from another reader
        self.prolaz()
        self.assertEqual(self.vidi(), [])                                    # the pages say that the posts are old
        self.citano("influenceri", NOW)
        for i, h in enumerate((25, 30, 60, 120)):
            self.poziv("alfa", A[:-1] + "cdef"[i], NOW - h * H, sym="STARI")
            self.poziv("beta", A[:-1] + "cdef"[i], NOW - h * H, sym="STARI")
        self.poziv("beta", B, NOW - 23 * H, sym="BONK")
        self.prolaz()
        self.assertEqual(sorted(ids(self.vidi())), ["@alfa, jedan od influencera s najboljim izmjerenim pozivima, spomenuo je WIF.",
                                                    "@beta, influencer kojeg pratiš, objavio je poziv za BONK."])

    def test_the_first_run_waits_for_the_posts_and_stays_silent(self):
        self.addCleanup(xsvjeze._CACHE.clear)
        self.con.execute("DELETE FROM upoz_kv")
        self.citano("influenceri", NOW - 6 * D)
        self.prolaz()
        self.assertNotIn("pozivi", S.kv_get(self.con, C.SJEME) or {})
        self.citano("influenceri", NOW + H)
        self.poziv("alfa", A, NOW)
        self.prolaz(NOW + H)
        self.assertEqual(self.vidi(now=NOW + H), [])
        self.poziv("alfa", B, NOW + H, sym="BONK")
        self.prolaz(NOW + 2 * H)
        self.assertEqual(len(self.vidi(now=NOW + 2 * H)), 1)

    def test_a_change_of_mind_read_late_is_not_news(self):
        self.addCleanup(xsvjeze._CACHE.clear)
        self.citano("makro", NOW - 3 * D)
        svjez = [(1, "up", NOW - 20 * D), (2, "down", NOW - H)]
        self.raspolozi(svjez, NOW)
        self.assertEqual(self.vidi(), [])
        self.citano("makro", NOW)
        self.raspolozi([(1, "up", NOW - 20 * D), (2, "down", NOW - 30 * H), (3, "down", NOW - H)], NOW)
        self.assertEqual(self.vidi(), [])                                    # he said it 30 hours ago and only repeats it
        self.con.execute("DELETE FROM upoz_vijest")
        self.raspolozi([(1, "up", NOW - 20 * D), (2, "down", NOW - 30 * H), (3, "up", NOW - 20 * H), (4, "down", NOW - H)], NOW)
        self.assertEqual(len(self.vidi()), 1)

    def test_findings_from_old_posts_are_not_news(self):
        self.addCleanup(xsvjeze._CACHE.clear)
        self.citano("makro", NOW - 6 * D)
        for i in range(3):
            self.snap("korel", NOW - i, {"concl": [{"key": k, "sign": 1} for k in ("inf|btc0", "fng|btc0")]})
        self.prolaz()
        self.assertEqual(len(self.vidi()), 1)
        self.assertIn("više pohlepe", self.vidi()[0]["hr"])
        self.citano("influenceri", NOW - 6 * D)
        S.kv_put(self.con, C.NIZ, {"ts": 1, "n": {"Alfa": 2}})
        put = os.path.join(self.tmp, "nalazi.json")
        with open(put, "w") as f:
            json.dump({"influenceri": {"top": [{"handle": "Alfa", "ok": True}]}}, f)
        os.utime(put, (NOW, NOW))
        with mock.patch.object(I, "nalazi_put", return_value=put):
            self.prolaz()
        self.assertEqual(len(self.vidi()), 1)

    def test_change_of_mind_of_a_small_unmeasured_old_or_paid_account_is_nothing(self):
        self.raspolozenje([self.flip("mali")], ep=2)
        self.prolaz()
        self.raspolozenje([self.flip("star", ts=NOW - 3 * D), self.flip("meme", asset="memes")], NOW + 1)
        self.prolaz()
        with mock.patch("kol.shillers.is_shill", return_value=True):
            self.raspolozenje([self.flip("placen")], NOW + 2)
            self.prolaz()
        self.assertEqual(self.vidi(), [])


class Zdravlje(unittest.TestCase):
    def test_a_token_is_named_only_while_the_rule_works_and_clears_it(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        with mock.patch.dict(os.environ, {"MIDCAP_DB": os.path.join(tmp, "midcap.db"), "DATA_DIR": tmp}):
            self.assertEqual(I.smiju_van([A, B]), set())                     # no database: no name
            con = midcap.connect()
            con.executescript(zdravlje.SCHEMA)
            for m, ishod in ((A, zdravlje.ZDRAV), (B, zdravlje.NEZDRAV)):
                con.execute("INSERT INTO zdravlje (mint, ishod, kod, rodjen, clan, jup_ts) VALUES (?,?,?,?,1,?)",
                            (m, ishod, "x", 1, int(time.time())))
                con.execute("INSERT INTO tokens (mint, member, created_ts) VALUES (?,1,1)", (m,))
            con.commit()
            self.assertEqual(I.smiju_van([A, B]), set())                     # the rule has not read everything yet
            con.execute("INSERT INTO zdravlje_kv VALUES ('prvi', 1)")
            con.commit()
            con.close()
            self.assertEqual(I.smiju_van([A, B, "So1" + "c" * 40]), {A})     # healthy yes; unhealthy and unknown no
            brava = sqlite3.connect(midcap.db_path())
            brava.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(sqlite3.OperationalError):                # busy is no answer: not "healthy", asked again later
                I.smiju_van([A, B])
            brava.close()
            with mock.patch.object(zdravlje, "radi", return_value=True), \
                    mock.patch.object(zdravlje, "STUPCI", ("nema_stupca",)), self.assertRaises(sqlite3.Error):
                I.smiju_van([A])
            self.assertEqual(set(zdravlje.skriveni([A, B])), {B})            # the lists' question answers as before


class Nalazi(Baza):
    def setUp(self):
        super().setUp()
        prekidaci.staro(self)                                               # the rows below do not say whose numbers they are, so the switch takes them for old ones
        self.sjeme()

    def noc(self, i, *concl):
        self.snap("korel", NOW + i * D, {"concl": [{"key": k, "sign": s} for k, s in concl], "pairs": {"oi|btc0": {"rho": 0.9, "robust": False}}})
        self.prolaz(NOW + i * D)
        return ids(self.vidi(kat="nalazi", now=NOW + i * D))

    def test_a_link_needs_three_nights_in_a_row_with_one_sign(self):
        x, y = ("fng|btc_f3", 1), ("fng|btc_f3", -1)
        self.assertEqual([len(self.noc(i, *c)) for i, c in enumerate(([x], [x], [y], [x], [], [x], [x]))], [0] * 7)
        self.assertEqual(self.noc(7, x), ["Novi provjereni nalaz: kad je na tržištu više pohlepe nego straha, Bitcoin u iduća 3 dana "
                                          "češće ide jače."])
        self.assertEqual(len(self.noc(8, x)), 1)
        self.assertEqual(self.noc(9), [])                                    # it no longer passes: off the page, no message
        self.assertEqual([len(self.noc(i, x)) for i in (10, 11, 12, 13)], [0] * 4)    # and never twice

    def test_two_findings_on_one_day_the_second_waits_for_tomorrow(self):
        z = [("fng|btc_f3", 1), ("dxy|btc0", -1)]
        self.assertEqual([len(self.noc(i, *z)) for i in range(4)], [0, 0, 1, 2])

    def test_the_bounce_test(self):
        for i in range(3):
            self.assertEqual(self.vidi(), [])
            self.snap("odbijanje", NOW + i, {"coins": {"BTC": {"feats": {"fund": {"robust": True, "rho": -0.2}, "vol": {"robust": False}}}}})
            self.prolaz(NOW + i)
        self.assertEqual(ids(self.vidi()), ["Novi provjereni nalaz: nakon većeg pada Bitcoin se rjeđe odbije prema gore kad je naknada za "
                                            "oklade na rast viša."])

    def test_the_new_look_says_nothing_of_the_days_to_come(self):
        """29.12.: "Bitcoin more often does better over the next 3 days" is a direction like the one of our conclusion. A link with the same day or the days before stays, a row that
        still stands goes."""
        z = [("contra", 1), ("fng|btc_f3", 1), ("exvol|memevol_f3", 1), ("inf|btc_p3", 1)]
        odb = {"coins": {"BTC": {"feats": {"fund": {"robust": True, "rho": -0.2}}}}}
        for i in range(8):
            self.snap("odbijanje", NOW + i * D, odb)
            prije = self.noc(i, *z)
        self.assertEqual(len(prije), 5)
        proslo = "Novi provjereni nalaz: kad su makro influenceri optimističniji, Bitcoin je u 3 dana prije toga češće rastao."
        self.assertIn(proslo, prije)
        with mock.patch("ui.ekran.nacin", return_value="svi"):
            for i in range(8, 12):
                self.snap("odbijanje", NOW + i * D, odb)
                self.assertEqual(self.noc(i, *z), [proslo])
            self.con.execute("DELETE FROM upoz_vijest")                              # and from the start only that one
            for i in range(12, 16):
                self.snap("odbijanje", NOW + i * D, odb)
                self.noc(i, *z)
            self.assertNotRegex(" ".join(self.noc(16, *z)), "iduć|odbije")

    def test_an_influencer_three_runs_in_a_row(self):
        S.kv_put(self.con, C.NIZ, {"ts": 1, "n": {}})
        with mock.patch.object(I, "nalazi_put", return_value=os.path.join(self.tmp, "nalazi.json")):
            for i, (ok, n) in enumerate(((True, 0), (True, 0), (False, 0), (True, 0), (True, 0), (True, 1), (None, 0))):
                with open(os.path.join(self.tmp, "nalazi.json"), "w") as f:
                    json.dump({"influenceri": {"top": [{"handle": "Alfa", "ok": ok}]}}, f)
                os.utime(f.name, (NOW + i * D, NOW + i * D))
                self.prolaz(NOW + i * D)
                self.prolaz(NOW + i * D + 600, restart=True)                 # the same file again is not another run
                self.assertEqual(len(self.vidi(now=NOW + i * D + 601)), n, i)


class Moji(Baza):
    UPOZ = "1"

    def setUp(self):
        super().setUp()
        self.sjeme()

    def raspon(self, mint, ts, vrsta="povratak"):
        self.con.execute("INSERT INTO upoz_raspon (mint, simbol, vrsta, ts) VALUES (?,?,?,?)", (mint, "MIDA", vrsta, int(ts)))

    def test_only_the_follower_only_after_he_followed_and_only_healthy(self):
        S.ukljuci(self.con, "Ana", A, "MIDA", NOW - D)
        S.ukljuci(self.con, "Iva", A, "MIDA", NOW - 60)
        S.ukljuci(self.con, "Ana", B, "LOS", NOW - D)
        self.losi = {B}
        self.raspon(A, NOW - H)
        self.raspon(B, NOW - H)
        self.con.execute("INSERT INTO upoz_likv (mint, simbol, ts, prije_ts) VALUES (?,?,?,?)", (B, "LOS", NOW - H, NOW - 2 * H))
        self.prolaz()
        self.assertEqual(ids(self.vidi("Ana")), ["Cijena tokena MIDA, koji pratiš, vratila se među granice u kojima se obično kreće."])
        self.assertEqual(self.vidi("Iva"), [])
        with mock.patch.object(I, "LIKVIDNOST_I_NEZDRAVIH", True):
            self.prolaz()
        self.assertEqual(len(self.vidi("Ana")), 2)

    def test_the_wallet_list_only_for_those_who_may_see_it(self):
        kup = {"tokeni": [{"token": A, "simbol": "WIF", "kupnje": [("w1", NOW - H), ("w2", NOW - 2 * H)]},
                          {"token": B, "simbol": "BONK", "kupnje": [("w1", NOW - H), ("w1", NOW - 2 * H)]}]}
        with mock.patch("upozorenja.novcanici.nedavne", return_value=kup), mock.patch.dict(I.IZVORI, novcanici=(lambda: 1, I.novcanici)):
            self.prolaz()
        self.assertEqual(ids(self.vidi()), ["Dva ili više novčanika s našeg popisa unutar jednog dana kupila su WIF."])
        with mock.patch.dict(os.environ, {"UPOZORENJA": "off"}):
            self.assertEqual((self.vidi(), C.broj("Ana", NOW)), ([], 0))


class Granice(Baza):
    def setUp(self):
        super().setUp()
        self.sjeme()

    def test_at_most_six_shared_a_day_and_five_own(self):
        kk = lambda v, kat, n, user="": [I.kand(v, kat, f"{v}{i}", None, NOW, "a.", "b.", "/novo", user=user) for i in range(n)]  # noqa: E731
        svi = (kk("btc", "trziste", 4) + kk("kit", "veliki", 4) + kk("poziv", "influenceri", 4) + kk("nalaz", "nalazi", 2)
               + kk("poziv_moj", "influenceri", 6, "Ana") + kk("token", "moji", 6, "Ana"))
        with mock.patch.object(C, "_svi_izvori", return_value=([("x", {"kand": svi}, None)], True)):
            S.kv_put(self.con, C.SJEME, {"x": 1})
            C.upisi(self.con, C.pripremi(self.con, NOW)[0])
            q = "SELECT COUNT(*) FROM upoz_vijest WHERE istek>0 AND user=?"
            self.assertEqual([self.con.execute(q, (u,)).fetchone()[0] for u in ("", "Ana")], [6, 5])
            svi += kk("novo", "novo", 1)
            C.upisi(self.con, C.pripremi(self.con, NOW + 11 * H + 1800)[0])   # 23:30 in Zagreb
            self.assertEqual(self.con.execute(q, ("",)).fetchone()[0], 6)
            svi += [I.kand("btc", "trziste", "novi_dan", None, NOW + 13 * H, "a.", "b.", "/novo")]
            C.upisi(self.con, C.pripremi(self.con, NOW + 12 * H + 60)[0])     # after midnight there
            self.assertGreater(self.con.execute(q, ("",)).fetchone()[0], 6)

    def test_the_day_is_the_zagreb_day_in_winter_and_summer(self):
        self.assertEqual(C.dan(calendar.timegm((2026, 12, 25, 23, 5, 0))), "2026-12-26")
        self.assertEqual(C.dan(calendar.timegm((2026, 7, 1, 22, 5, 0))), "2026-07-02")

    def test_expiry(self):
        self.btc(NOW, 0.05)
        self.prolaz()
        self.assertEqual([len(self.vidi(now=NOW + d * D)) for d in (2, 4)], [1, 0])

    def test_a_broken_source_leaves_the_others(self):
        self.btc(NOW, 0.05)
        with mock.patch.dict(I.IZVORI, zak=(lambda: 1, mock.Mock(side_effect=ValueError))), mock.patch("builtins.print") as pr:
            self.prolaz()
            self.prolaz(NOW + 600)
        self.assertEqual(len(self.vidi()), 1)
        self.assertEqual(sum("izvor zak" in str(c) for c in pr.call_args_list), 1)

    def test_a_slow_source_does_not_keep_the_others_waiting(self):
        spor = mock.Mock(side_effect=lambda now, con: time.sleep(0.5) or {"kand": []})
        self.pisi_novosti([{"datum": "2026-12-28", "naslov": "Nešto", "naslov_en": "Something"}])
        with mock.patch.dict(I.IZVORI, pozivi=(None, spor)):
            prolazi = []
            for _ in range(2):
                plan, cijelo = C.pripremi(self.con, NOW, rok=time.monotonic() + 0.7)
                C.upisi(self.con, plan)
                self.con.commit()
                prolazi.append((cijelo, len(self.vidi())))
        self.assertEqual(prolazi, [(False, 0), (True, 1)])                   # the round ends in the second pass: 10 minutes of rest
        self.assertEqual(spor.call_count, 1)

    def test_a_read_past_the_deadline_is_cut(self):
        self.ms.execute("CREATE TABLE t AS WITH RECURSIVE x(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM x WHERE i<20000) SELECT i FROM x")
        self.ms.commit()
        I._ROK["t"] = time.monotonic() - 1
        with self.assertRaises(sqlite3.OperationalError):
            I._jedan("SELECT SUM(i) FROM t", (), collect.DB)

    def test_a_late_event_is_not_told(self):
        k = I.kand("kit", "veliki", "x", None, NOW - 25 * H, "a.", "b.", "/novo")
        with mock.patch.object(C, "_svi_izvori", return_value=([("kit", {"kand": [k]}, None)], True)):
            self.prolaz()
        self.assertEqual(self.vidi(), [])


class Korisnik(Baza):
    def setUp(self):
        super().setUp()
        for i in range(12):
            self.con.execute("INSERT INTO upoz_vijest (id, ts, kat, vrsta, user, kljuc, hr, en, href, istek) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (i + 1, NOW - (12 - i) * 6 * H, "novo" if i % 2 else "veliki", "x", "Ana" if i == 11 else "", str(i),
                              f"h{i}", f"e{i}", "/novo", NOW + D))
        self.con.commit()

    def test_count_seen_and_read(self):
        self.assertEqual(C.broj("Ana", NOW), 7)                              # never opened: the last two days only
        self.assertEqual(C.broj("Iva", NOW), 6)
        self.assertTrue(C.vidio("ANA", 12, NOW))
        self.assertEqual((C.broj("Ana", NOW), C.broj("ana", NOW)), (0, 0))   # the case of the name does not matter
        self.assertEqual(sum(r["novo"] for r in self.vidi()), 7)             # seen on the bell, still not read
        C.procitaj("Ana", 12)
        C.procitaj("Iva", 12)                                                # Ana's row: Iva cannot mark it
        self.assertEqual(sum(r["novo"] for r in self.vidi()), 6)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM upoz_procitano").fetchone()[0], 1)
        C.procitaj_sve("Ana", 10**12, NOW)                                   # never past the newest row
        self.assertEqual(sum(r["novo"] for r in self.vidi()), 0)
        self.assertEqual(self.con.execute("SELECT procitano_do FROM upoz_vidio WHERE user='Ana'").fetchone()[0], 12)
        self.assertNotIn("h11", ids(self.vidi("Iva")))

    def test_a_category_turned_off(self):
        C.postavi("Ana", "novo", False, NOW)
        self.assertEqual({r["kat"] for r in self.vidi()}, {"veliki"})
        self.assertEqual(len(self.vidi(kat="novo")), 6)                      # its own chip still opens it
        self.assertEqual((C.broj("Ana", NOW), C.broj("Iva", NOW)), (3, 6))
        self.assertFalse(C.postavi("Ana", "nema", False))

    def test_pages(self):
        with mock.patch.object(C, "STR", 5):
            a = C.lista("Ana", now=NOW)
            b = C.lista("Ana", prije=a["jos"], now=NOW)
            c = C.lista("Ana", prije=b["jos"], now=NOW)
        self.assertEqual([r["id"] for x in (a, b, c) for r in x["redovi"]], list(range(12, 0, -1)))
        self.assertIsNone(c["jos"])

    def test_the_count_is_three_small_queries_that_use_an_index(self):
        sql = []
        real = S.ro
        def ro(*a):  # noqa: E306
            con = real(*a)
            con.set_trace_callback(sql.append)
            return con
        with mock.patch.object(S, "ro", ro):
            C._BROJ.clear()
            C.broj("Ana", NOW)
            C.broj("Ana", NOW)                                               # from memory
        sql = [q for q in sql if "sqlite_master" not in q]
        self.assertLessEqual(len(sql), 4)
        for q in sql:
            plan = " ".join(r[3] for r in self.con.execute("EXPLAIN QUERY PLAN " + q))
            self.assertNotIn("SCAN upoz", plan, q)


class Tick(Baza):
    def setUp(self):
        super().setUp()
        self.sjeme()
        self.stara = dict(upozorenja._ZADNJE)
        self.nula()

    def tearDown(self):
        upozorenja._ZADNJE.update(self.stara)

    def nula(self):
        for k in upozorenja._ZADNJE:
            upozorenja._ZADNJE[k] = 0.0

    def test_the_switch(self):
        for v, want in ((None, "1"), ("1", "1"), ("admin", "admin"), ("off", "off"), ("0", "off"), ("da", "off")):
            with mock.patch.dict(os.environ, {"OBAVIJESTI_CENTAR": v} if v else {}):
                self.assertEqual(upozorenja.centar_nacin(), want)
        with mock.patch.dict(os.environ, {"OBAVIJESTI_CENTAR": "off"}):
            self.assertIsNone(upozorenja.tick(self.con, NOW))
        self.btc(NOW, 0.05)
        self.assertEqual(upozorenja.tick(self.con, NOW), {"centar": 1})      # the token alerts are off: only this step runs
        self.assertEqual(upozorenja.tick(self.con, NOW), {})                 # not due

    def test_nothing_new_takes_no_lock_and_a_locked_database_is_a_quiet_retry(self):
        self.prolaz()
        sql = []
        self.con.set_trace_callback(sql.append)
        self.assertEqual(upozorenja.tick(self.con, NOW), {"centar": 0})
        self.assertFalse([q for q in sql if q.startswith(("BEGIN", "INSERT", "UPDATE"))])
        self.con.set_trace_callback(None)
        self.btc(NOW, 0.05)
        self.nula()
        drugi = sqlite3.connect(lstore.DB)
        drugi.execute("BEGIN IMMEDIATE")
        with mock.patch.object(upozorenja, "BUDZET_S", 0.6), mock.patch("builtins.print") as pr:
            self.assertEqual(upozorenja.tick(self.con, NOW), {})
        self.assertFalse(pr.called)
        drugi.rollback()
        drugi.close()
        self.nula()
        self.assertEqual(upozorenja.tick(self.con, NOW), {"centar": 1})

    def test_no_time_left_goes_on_in_the_next_pass(self):
        self.btc(NOW, 0.05)
        plan, cijelo = C.pripremi(self.con, NOW, rok=time.monotonic() - 1)
        self.assertEqual((plan, cijelo), ([], False))


class Tekst(Baza):
    """Every sentence a source or a merge can make."""
    UPOZ = "1"

    def svi(self):
        prekidaci.staro(self)                                               # every sentence, also those of the sources that leave
        out = []
        for kind in ("spot", "leverage", "squeeze", "closing", "mixed", "flat", "usual", "nodata"):
            for pct in (0.05, -0.05):
                self.btc(NOW, pct, kind)
                out += I.btc(NOW)["kand"]
        for lean in ("up", "down"):
            self.zk(NOW + len(out), lean, "medium")
            out += I.zak(NOW)["kand"]
        for b, s in ((0, 30), (0, -30), (30, -30), (-30, 30), (30, 0), (-30, 0)):
            self.ms.execute("DELETE FROM kv")
            for t, u in ((NOW - H, b), (NOW, s)):
                self.kit(t, [("a", c, u * 10**6) for c in I.KIT_USD if u])
            out += I.kit(NOW)["kand"]
        self.prati("Ana", "beta")
        self.poziv("alfa", A, NOW - H)
        self.poziv("beta", A, NOW - H)
        out += I.pozivi(NOW, self.con)["kand"]
        self.raspolozenje([self.flip("m", s, a) for s in ("up", "down") for a in I.MJ])
        out += I.promjene(NOW)["kand"]
        from makrosit import korelacije as K, odbijanje as O
        concl = [{"key": f"{r}|{c}", "sign": s} for r in K.ROWS for c in K.COLS for s in (1, -1)] + [{"key": "contra", "sign": -1}]
        for i in range(3):
            self.snap("korel", NOW + i, {"concl": concl})
            self.snap("odbijanje", NOW + i, {"coins": {c: {"feats": {f: {"robust": True, "rho": 0.1} for f in O.FEATS}} for c in O.COINS}})
        out += I.korel(NOW)["kand"] + I.odbijanje(NOW)["kand"]
        S.ukljuci(self.con, "Ana", A, "MIDA", NOW - D)
        for v in ("povratak", "novi"):
            self.con.execute("INSERT INTO upoz_raspon (mint, simbol, vrsta, ts) VALUES (?,?,?,?)", (A, "MIDA", v, NOW - H))
        self.con.execute("INSERT INTO upoz_likv (mint, simbol, ts, prije_ts) VALUES (?,?,?,?)", (A, "MIDA", NOW - H, NOW - 2 * H))
        out += I.tokeni(NOW, self.con)["kand"]
        with open(os.path.join(self.tmp, "nalazi.json"), "w") as f:
            json.dump({"influenceri": {"top": [{"handle": "alfa", "ok": True}]}}, f)
        out += I.nalaz_inf(NOW, None)["kand"]
        self.pisi_novosti([{"datum": "2026-12-28", "naslov": "Nešto", "naslov_en": "Something"}])
        out += I.novo(NOW)["kand"]
        for v in ("kit", "poziv", "poziv_moj", "promjena", "novo", "zak"):
            k = next(x for x in out if x["vrsta"] == v)
            red = dict(k, n=1)
            for i in range(5):
                k2 = dict(k, data=dict(k["data"], tko=[["abcdefghijklmn" + str(i), "ETH", 1]])) if v == "promjena" else k
                red.update(C._spoji(red, k2))
                out.append(dict(red))
        ks = [x for x in out if x["vrsta"] == "kit" and "sto" in x["data"]]
        for a in ks:
            for b in ks:
                if a["data"]["coin"] == b["data"]["coin"]:
                    out.append({**b, **C._spoji(dict(a, n=1), b)})
        return out

    def test_texts_and_links(self):
        svi = self.svi()
        self.assertEqual({k["vrsta"] for k in svi}, set(C.STROP) - {"nov"})
        self.assertGreater(len(svi), 150)
        for k in svi:
            for t in (k["hr"], k["en"]):
                self.assertTrue(t.endswith(".") and t.count(". ") == 0 and len(t) < 230 and "  " not in t, t)
                self.assertNotRegex(t, r"[1-9A-HJ-NP-Za-km-z]{32,}|0x|None|\{|\}|—|–")
                self.assertNotRegex(t.lower(), r"\bkupi\b|buy now|prodaj\b|\bprag|threshold|težin|weight|formul|funding|open interest")
            self.assertNotRegex(k["en"], "[čćžšđČĆŽŠĐ]")
            self.assertIsNone(roles.deny_get(k["href"].split("#")[0], "osnovni"), k["href"])
            self.assertIn(k["kat"], C.KATEGORIJE)

    def test_one_exchange_is_said_and_never_named(self):
        """28.12.: a sentence that leaves the page has no line under it that says how far the count reaches, so it says it itself; the app names no exchange."""
        svi = self.svi()
        for k in svi:
            self.assertNotRegex(k["hr"] + k["en"], r"(?i)hyperliquid|binance|bybit|okx|coinbase|kraken|deribit")
            if k["vrsta"] == "kit":
                self.assertEqual((k["hr"].count("na jednoj velikoj burzi"), k["en"].count("on one large exchange")), (1, 1), k["hr"])
        for kind in ("leverage", "closing", "flat", "usual"):
            for pct in (0.05, -0.05):
                for scope, n in (("one", 1), (None, 1), ("all", 0)):
                    self.btc(NOW, pct, kind, scope=scope)
                    k = I.btc(NOW)["kand"][0]
                    self.assertEqual((k["hr"].count("na jednoj velikoj burzi"), k["en"].count("on one large exchange")), (n, n), k["hr"])


if __name__ == "__main__":
    unittest.main()
