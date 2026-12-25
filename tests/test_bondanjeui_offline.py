"""22.12.2026, offline: what happened after bonding, inside the app (ui/bondanjeui, the row of ui/provjeraui).

  - the tile "Bondanje": each state in both languages, a stale reading is told with its date, past 7 days never "now",
    the group sentence only for a token seen alive today, similar tokens that graduated before it, no wallet address,
    no network, nothing written, silent without a database / over the read budget / for any other token;
  - the app page: one Bondanje block, the "Ne pratimo" panel stays and gets one line;
  - /market: the sentences from the tracker's block, unripe values left out, hidden without data or with old data;
  - the wallet row: counts against the base of the same period, never without a base, for a service or under 3 tokens.

    python3 -m unittest tests.test_bondanjeui_offline
"""
import io
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_prijekupnje_app_offline as PA  # noqa: E402
import test_prijekupnje_uzorak as U  # noqa: E402
import test_uskladi_izbornik_offline as UI  # noqa: E402
from longtail import check as C, checkslicni, store  # noqa: E402
from prijekupnje import izracun  # noqa: E402
from ui import bondanjeui as B, i18n, longtailpub as LT, market, provjeraui as PU, redak  # noqa: E402

H, DAY, NOW = U.H, U.DAY, U.NOW
ZIV, MRTAV, PAD, STAR, TJEDAN, PREKID = (U.addr("b-" + x) for x in ("ziv", "mrtav", "pad", "star", "tjedan", "prekid"))
VRACEN, PAD_VRACEN, DAN30, TIHI, BEZ_CIJENE, VELIKAN = (
    U.addr("b-" + x) for x in ("vracen", "pad-vracen", "dan30", "tihi", "bez-cijene", "velikan"))
WHO, SERIJSKI = U.wallet("b-kreator"), U.wallet("b-serijski")
ADDR = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def cp(s, old, ripe=True, at_risk=None):
    return {"s": s, "survival": s, "old": old, "ripe": ripe, "at_risk": old if at_risk is None else at_risk}


def podaci(last=NOW - H, lt2=True, **kw):
    """A summary() copy with one launchpad group: half of those alive after a day last a week."""
    d = {"v": LT.DATA_V, "n": 500, "all": {"last_ts": last}, "similar": {}, "top5_q": None,
         "launchpads": {"pump.fun": {"n": 500, "first_ts": NOW - 90 * DAY, "curve": [(0.5, 0.4), (20, 0.2), (100, 0.1)],
                                     "cp": {"24": cp(0.2, 400), "168": cp(0.1, 300, at_risk=41)}}}}
    if lt2:
        d["lt2"] = {"window": {"last_ts": last},
                    "curve": {"groups": {"all": {"cp": {"24": cp(0.1795, 5500), "168": cp(0.0259, 3836)}}}},
                    "deaths": {"rug_minutes": {"total": 3933, "median_min": 14.3}},
                    "rugs": {"share6h": {"n": 5932, "rug": 3933, "about": True}}}
        d["lt2"].update(kw)
    return d


def jezici(html):
    """The two copies of the text; 25.12.: on /market the numbers are closed under the sentence, the heading has its own pair."""
    m = re.search(r".*<div class=bnd-hr lang=hr translate=no>(.*?)</div><div class=bnd-en lang=en translate=no>(.*)</div>"
                  r"(?:</details>)?</section>", html, re.S)
    return m.groups()


def tekst(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<style>.*?</style>", "", html, flags=re.S)))


class Baza(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.db = os.path.join(cls.tmp.name, "survival.db")
        con = store.connect(cls.db)

        def mladi(mint, name, age_h, readings):
            """A young graduation: live readings only [(age in h, price multiple)]."""
            created = NOW - int(age_h * H)
            con.execute("INSERT INTO pools (pool, token, name, dex, created_ts, first_seen_ts, price0, fdv0, liq0, peak, "
                        "launchpad) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (U.addr("p-" + name), mint, name, "pumpswap", created, created + 60, 6e-5, 60000.0, 12000, 6e-5,
                         "pump.fun"))
            for a, x, *vol in readings:          # x None: a reading without a price
                con.execute("INSERT INTO obs (pool, ts, age_h, price, fdv, liq, vol_h24) VALUES (?,?,?,?,?,?,?)",
                            (U.addr("p-" + name), created + int(a * H), a, x and 6e-5 * x, x and 60000.0 * x, 9000,
                             vol[0] if vol else 50000))
        mladi(ZIV, "ziv", 30, [(1, 1.2), (12, 1.5), (29, 0.85)])
        mladi(STAR, "star", 100, [(1, 1.2), (40, 1.1)])
        mladi(MRTAV, "mrtav", 30, [(1, 1.0), (3, 0.05), (29, 0.04)])
        mladi(PAD, "pad", 30, [(1, 0.05), (29, 0.04)])
        mladi(PREKID, "prekid", 20 * 24, [(1, 1.0), (60, 1.1)])
        povratak = [(1, 1.0), (3, 0.05), (20, 3.0), (29.5, 45.0, 9e6)]
        mladi(VRACEN, "vracen", 30, povratak)
        mladi(PAD_VRACEN, "pad-vracen", 30, povratak)
        mladi(BEZ_CIJENE, "bez-cijene", 30, [(2, 1.5), (29.5, None)])
        for n in ("pad", "pad-vracen"):
            con.execute("INSERT INTO crash (pool, n_min, crash, crash_min, pre_x) VALUES (?,?,?,?,?)",
                        (U.addr("p-" + n), 300, 1, 14, 1.4))
        # died on its 2nd day by the hourly candles; the last full day candle before the read shows it trading
        U.add_pool(con, DAN30, U.addr("p-dan30"), NOW - 30 * DAY, 30, name="dan30")
        read = NOW - H
        con.execute("INSERT INTO life (pool, read_ts, status) VALUES (?,?,'ok')", (U.addr("p-dan30"), read))
        con.execute("INSERT INTO daily (pool, ts, c, v) VALUES (?,?,?,?)",
                    (U.addr("p-dan30"), read // DAY * DAY - DAY, 6e-5 * 2, 8000))
        # a pool that went silent: candles for 60 hours, the week was read, later live readings show it dead
        mladi(TIHI, "tihi", 20 * 24, [(120, 0.02, 0), (167, 0.01, 0)])
        t0 = NOW - 20 * DAY
        con.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?)",
                        [(U.addr("p-tihi"), t0 + i * H, *[6e-5] * 4, 3000) for i in range(60)]
                        + [(U.addr("p-tihi"), -1, *[None] * 5)])
        # a creator with 40 tokens
        mladi(VELIKAN, "velikan", 30, [(1, 1.2), (29, 1.1)])
        con.executemany("INSERT INTO creators VALUES (?,?,?,?,?)",
                        [(m, "curve", SERIJSKI, 0, NOW - DAY) for m in [VELIKAN] + [U.addr(f"ser{i}") for i in range(40)]])
        U.add_pool(con, TJEDAN, U.addr("p-tjedan"), NOW - 20 * DAY, name="tjedan")
        for i in range(4):                       # finished before ZIV graduated
            U.add_pool(con, U.addr(f"s{i}"), U.addr(f"ps{i}"), NOW - (40 + i) * DAY, 5 if i else None, name=f"Raniji {i}")
        con.execute("INSERT INTO creators VALUES (?,?,?,?,?)", (ZIV, "curve", WHO, 0, NOW - 29 * H))
        con.commit()
        con.close()

    def setUp(self):
        for p in (mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db}),
                  mock.patch.object(LT, "summary", side_effect=lambda: (self.data, self.state)),
                  mock.patch.object(C, "_urlopen", side_effect=AssertionError("network")),
                  mock.patch("socket.socket.connect", side_effect=AssertionError("network"))):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("SITE_URL", None)
        self.data, self.state = podaci(), "ok"
        B._MEM.clear()
        self.addCleanup(B._MEM.clear)

    def par(self, mint, now=NOW):
        B._MEM.clear()
        html = B.plocica(mint, now)
        self.assertTrue(html, mint)
        return [tekst(x) for x in jezici(html)]


class Plocica(Baza):
    def test_alive_today_with_the_group(self):
        hr, en = self.par(ZIV)
        self.assertIn("Bondao na pump.fun prije 30,0 h. Još se trguje, sada 0,85× cijene pri bondanju.", hr)
        self.assertIn("Bonded on pump.fun 30.0 h ago. Still trading, now 0.85x its price at bonding.", en)
        self.assertIn("ovoliko dugo preživjeli, 50 od 100 trgovalo se i nakon tjedan dana (n = 41 ", hr)
        self.assertIn("lasted this long, 50 of 100 were still trading after a week (n = 41 ", en)
        self.assertIn("Podaci do 20. 12. 2026. Povijesno mjerenje, nije financijski savjet.", hr)
        self.assertIn("Data to 20 Dec 2026. Past measurement, not financial advice.", en)
        self.assertIn("Slični raniji tokeni", hr)
        self.assertIn("Raniji 1", hr)
        html = B.plocica(ZIV, NOW)
        self.assertNotIn("<details open", html)
        for lang, path in (("hr", "/hr/provjera-bondanja"), ("en", "/graduation-survival/check")):
            self.assertIn(f'<a href="{path}?token={ZIV}">', html, lang)
        self.assertNotIn(WHO, html)
        known = {ZIV, U.addr("p-tjedan"), U.addr("p-dan30")} | {U.addr(f"ps{i}") for i in range(4)}
        self.assertEqual(set(ADDR.findall(html)) - known, set())          # the token and the examples' pool links only
        for w in ("ruga", "kupi ", "siguran", "10%", "$500", "uđi", "izbjeg"):
            self.assertNotIn(w, tekst(html).lower())

    def test_the_answer_is_the_checks_own(self):
        with mock.patch.object(C, "_live_rpc", side_effect=C._Fail(True)):
            res = C.check(ZIV, now=NOW)
        self.assertEqual(res["fate"]["now_x"], 0.85)
        c = [x for x in res["cond"] if x["to_h"] == 168][0]
        self.assertEqual((round(100 * c["share"]), c["n"]), (50, 41))

    def test_dead_and_crashed(self):
        hr, en = self.par(MRTAV)
        self.assertIn("Bondao na pump.fun 19. 12. 2026. Prestao se trgovati 3,0 h nakon bondanja.", hr)
        self.assertIn("Bonded on pump.fun on 19 Dec 2026. Trading stopped 3.0 h after bonding.", en)
        self.assertNotIn("ovoliko dugo", hr)
        self.assertIn("neki se kasnije vrate", hr)                          # what "stopped trading" means
        hr, en = self.par(PAD)
        self.assertIn("Naglo se srušio 14 min nakon bondanja.", hr)
        self.assertIn("It crashed suddenly 14 min after bonding.", en)
        self.assertNotIn("Prestao se trgovati 1", hr)

    def test_a_token_that_came_back_is_not_told_as_stopped(self):
        hr, en = self.par(VRACEN)
        self.assertIn("Gotovo se prestao trgovati 3,0 h nakon bondanja, a kasnije se opet trgovao: zadnje mjerenje "
                      "20. 12. 2026., 45× cijene pri bondanju.", hr)
        self.assertIn("Trading had almost stopped 3.0 h after bonding, but it traded again later: last measured "
                      "20 Dec 2026, at 45x its price at bonding.", en)
        self.assertNotIn("Trading stopped", en)
        hr, en = self.par(PAD_VRACEN)
        self.assertIn("Naglo se srušio 14 min nakon bondanja. Kasnije se opet trgovao: zadnje mjerenje 20. 12. 2026., 45×",
                      hr)
        self.assertIn("It crashed suddenly 14 min after bonding. It traded again later: last measured 20 Dec 2026", en)
        hr, _en = self.par(DAN30)                                             # known from the day candles only
        self.assertIn("a kasnije se opet trgovao: zadnje mjerenje 20. 12. 2026., 2× cijene", hr)
        with mock.patch.object(C, "PEAK_ODD_X", 10):                          # a price that cannot be: the date alone
            self.assertIn("opet trgovao: zadnje mjerenje 20. 12. 2026. Slični", self.par(VRACEN)[0])

    def test_the_live_pair_of_the_page_shows_a_later_comeback(self):
        def par(**kw):
            return {"priceUsd": "0.012", "fdv": 12e6, "volume": {"h24": 900000}, **kw}
        B._MEM.clear()
        stao = B.plocica(MRTAV, NOW)
        with mock.patch.object(B, "_citaj", side_effect=AssertionError):      # the kept answer serves both
            ziv = B.plocica(MRTAV, NOW, pair=par())
            for p in (None, {}, par(volume={}), par(volume={"h24": 3}), par(priceUsd="0.000001"), par(fdv=5),
                      par(priceUsd="x"), par(priceUsd=None)):
                self.assertEqual(B.plocica(MRTAV, NOW, pair=p), stao, p)
        hr, en = (tekst(x) for x in jezici(ziv))
        self.assertIn("Gotovo se prestao trgovati 3,0 h nakon bondanja, a danas se opet trguje.", hr)
        self.assertIn("Trading had almost stopped 3.0 h after bonding, but it is trading again today.", en)
        ziv = tekst(B.plocica(PAD, NOW, pair=par()))
        self.assertIn("Naglo se srušio 14 min nakon bondanja. Danas se opet trguje.", ziv)
        self.assertIn("It crashed suddenly 14 min after bonding. It is trading again today.", ziv)
        self.assertEqual(B.plocica(ZIV, NOW, pair=par()), B.plocica(ZIV, NOW))

    def test_the_date_is_of_the_last_reading_that_shows_trading(self):
        hr, en = self.par(TIHI)                                               # bonded 30 Nov 12:00, silent after 60 h
        self.assertIn("Trgovanje smo zadnji put vidjeli 3. 12. 2026., a na zadnjem mjerenju 7. 12. 2026. više se gotovo "
                      "nije trgovao.", hr)
        self.assertIn("We last saw it trading on 3 Dec 2026; at the last reading, 7 Dec 2026, there was almost no trading "
                      "left.", en)
        self.assertNotIn("tada se još trgovao", hr)
        con = sqlite3.connect(self.db)
        obs = con.execute("SELECT * FROM obs WHERE pool = ?", (U.addr("p-tihi"),)).fetchall()
        con.execute("UPDATE obs SET price = NULL, fdv = NULL, vol_h24 = NULL WHERE pool = ?", (U.addr("p-tihi"),))
        con.commit()
        try:                                                                  # readings that say nothing: the candles' day
            self.assertIn("Last measured 3 Dec 2026: it was still trading then.", self.par(TIHI)[1])
        finally:
            con.executemany(f"INSERT OR REPLACE INTO obs VALUES ({','.join('?' * len(obs[0]))})", obs)
            con.commit()
            con.close()

    def test_now_needs_a_fresh_price(self):
        hr, en = self.par(BEZ_CIJENE)
        self.assertIn("Bondao na pump.fun prije 30,0 h. Još se trguje.", hr)
        self.assertIn("Still trading.", en)
        self.assertNotIn("1.5x", en)

    def test_a_stale_reading_has_its_date_and_never_now(self):
        for mint, d_hr, d_en in ((STAR, "18. 12. 2026.", "18 Dec 2026"), (PREKID, "3. 12. 2026.", "3 Dec 2026")):
            hr, en = self.par(mint)
            self.assertIn(f"Zadnje mjerenje {d_hr}: tada se još trgovao.", hr)
            self.assertIn(f"Last measured {d_en}: it was still trading then.", en)
            self.assertNotIn(" sada ", hr)
            self.assertNotIn(" now ", en)
            self.assertNotIn("ovoliko dugo", hr)

    def test_after_the_week_the_price_is_the_one_at_seven_days(self):
        hr, en = self.par(TJEDAN)
        self.assertIn("Nakon 7 dana još se trgovao, uz 1× cijene pri bondanju.", hr)
        self.assertIn("After 7 days it was still trading, at 1x its price at bonding.", en)
        self.assertNotIn(" sada ", hr)
        self.assertNotIn("ovoliko dugo", hr)

    def test_an_unripe_group_and_a_small_share(self):
        self.data["launchpads"]["pump.fun"]["cp"]["168"]["old"] = 5
        self.assertNotIn("ovoliko dugo", self.par(ZIV)[0])
        self.data = podaci()
        self.data["launchpads"]["pump.fun"]["curve"][-1] = (100, 0.0004)
        hr, en = self.par(ZIV)
        self.assertIn("manje od 1 od 100", hr)
        self.assertIn("less than 1 of 100", en)

    def test_similar_tokens_never_come_after_it(self):
        with mock.patch.object(checkslicni, "similar_examples", return_value=[]) as m:
            B.plocica(TJEDAN, NOW)
        self.assertEqual(m.call_args.args[4], NOW - 13 * DAY)                # its graduation + 7 days

    def test_silent_cases(self):
        for x in (None, "", "nije-adresa", U.addr("nepoznat-token")):
            self.assertEqual(B.plocica(x, NOW), "")
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": self.db + ".nema"}):
            self.assertEqual(B.plocica(ZIV, NOW), "")
        with mock.patch.object(B, "BONDANJE_APP", False):
            self.assertEqual((B.plocica(ZIV, NOW), B.trziste_html(NOW)), ("", ""))
        out = io.StringIO()
        with mock.patch.object(B, "BUDZET_S", -1.0), redirect_stdout(out):
            self.assertEqual(B.plocica(ZIV, NOW), "")
        self.assertIn("čitanje predugo", out.getvalue())
        B._MEM.clear()
        with mock.patch.object(C, "_db_token", side_effect=RuntimeError("x")), redirect_stdout(out):
            self.assertEqual(B.plocica(ZIV, NOW), "")
        self.assertTrue(B.plocica(ZIV, NOW))

    def test_kept_ten_minutes_but_not_while_computing(self):
        self.data, self.state = None, "computing"
        first = B.plocica(ZIV, NOW)
        self.assertIn("Još se trguje", first)
        self.assertNotIn("ovoliko dugo", first)
        self.assertEqual(B._MEM, {})
        self.data, self.state = podaci(), "ok"
        full = B.plocica(ZIV, NOW)
        self.assertIn("ovoliko dugo", full)
        with mock.patch.object(B, "_citaj", side_effect=AssertionError):
            self.assertEqual(B.plocica(ZIV, NOW), full)

    def test_the_creators_other_tokens_are_not_counted(self):
        from longtail import lt2
        pool = U.addr("p-velikan")
        con = LT._ro()
        self.addCleanup(con.close)
        full = lt2.fate_one(con, pool)
        self.assertEqual(full["prior"], 0)
        self.assertEqual(lt2.fate_one(con, pool, prior=False), {**full, "prior": None})
        with mock.patch.object(lt2, "_creator_pools", side_effect=AssertionError("walk")) as m:
            self.assertIn("1,1× cijene", self.par(VELIKAN)[0])
            self.assertIn("Slični raniji tokeni", self.par(ZIV)[0])
        m.assert_not_called()

    def test_a_cut_answer_is_kept_only_a_minute(self):
        def rok(mint):
            return B._MEM[(LT.db_path(), mint)][0] - time.monotonic()
        with mock.patch.object(B, "BUDZET_S", -1.0), redirect_stdout(io.StringIO()):
            self.assertEqual(B.plocica(ZIV, NOW), "")
        self.assertLessEqual(rok(ZIV), B.TTL_KRATKO_S)
        B._MEM.clear()

        def sporo(*a, **k):
            time.sleep(0.3)
            return []
        with mock.patch.object(B, "BUDZET_S", 0.25), mock.patch.object(checkslicni, "similar_examples", side_effect=sporo):
            self.assertIn("Još se trguje", B.plocica(ZIV, NOW))                # the tile stays, the examples come later
        self.assertLessEqual(rok(ZIV), B.TTL_KRATKO_S)
        B._MEM.clear()
        B.plocica(ZIV, NOW)
        self.assertGreater(rok(ZIV), B.TTL_KRATKO_S)

    def test_a_locked_store_does_not_hold_the_page(self):
        db = os.path.join(self.tmp.name, "zakljucana.db")
        src, dst = sqlite3.connect(self.db), sqlite3.connect(db)
        src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        src.close()
        dst.isolation_level = None
        self.addCleanup(dst.close)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": db}), \
                mock.patch.object(LT, "summary", side_effect=AssertionError("waits for the store")), \
                mock.patch.dict(LT._mem, {"data": self.data, "db": db}):
            dst.execute("BEGIN EXCLUSIVE")
            t = time.monotonic()
            self.assertEqual(B.plocica(ZIV, NOW), "")
            self.assertIn("nakon dana ih se trguje 18", B.trziste_html(NOW))   # from the copy in memory
            self.assertLess(time.monotonic() - t, 2.0)                         # it was 10 s for each of the two
            self.assertLessEqual(B._MEM[(db, ZIV)][0] - time.monotonic(), B.TTL_KRATKO_S)
            LT._mem["db"] = "druga.db"                                         # another store's copy is not ours
            self.assertEqual(B.trziste_html(NOW), "")
            dst.execute("ROLLBACK")
        B._MEM.clear()
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": db}):
            self.assertIn("Još se trguje", B.plocica(ZIV, NOW))

    def test_nothing_is_written_and_no_translation_is_asked(self):
        before = sorted(os.listdir(self.tmp.name))
        html = B.plocica(ZIV, NOW) + B.napomena() + B.trziste_html(NOW)
        self.assertEqual([f for f in sorted(os.listdir(self.tmp.name)) if f not in before
                          and not f.endswith(("-wal", "-shm"))], [])
        i18n._load()
        calls, tok = [], i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_auto", {}), mock.patch.object(i18n, "_queue", lambda k, label=False: None):
                i18n.translate(html, wait=1.0, call=lambda keys: calls.append(keys) or {})
                self.assertEqual(i18n.last_missing(), 0)
        finally:
            i18n.LANG.reset(tok)
        self.assertEqual(calls, [])


class Trziste(Baza):
    def test_the_sentences_come_from_the_block(self):
        html = B.trziste_html(NOW)
        hr, en = (tekst(x) for x in jezici(html))
        for s in ("Od 100 tokena koji su bondali, nakon dana ih se trguje 18 (n = 5.500), a nakon tjedna oko 3 (n = 3.836).",
                  "Oko 66 od 100 naglo propadne u prvih 6 sati (n = 5.932).", "unutar 14 min od bondanja.",
                  "rijetko preživi tjedan: oko 14 od 100.", "Podaci do 20. 12. 2026. Povijesno"):
            self.assertIn(s, hr)
        for s in ("Of 100 tokens that bonded, 18 still trade after a day (n = 5,500) and about 3 after a week (n = 3,836).",
                  "About 66 of 100 crash suddenly in the first 6 hours (n = 5,932).", "within 14 min of bonding.",
                  "rarely last a week: about 14 of 100.", "Data to 20 Dec 2026."):
            self.assertIn(s, en)
        self.assertIn('href="/hr/prezivljavanje-nakon-bondanja"', html)
        self.assertIn('href="/graduation-survival"', html)
        self.assertEqual(html.count("class=lt-src"), 2)                      # the source credit
        self.assertEqual(ADDR.findall(html), [])

    def test_unripe_values_are_left_out(self):
        self.data = podaci(curve={"groups": {"all": {"cp": {"24": cp(0.18, 5500), "168": cp(None, 3, False)}}}},
                           rugs={"share6h": {"n": 5, "rug": 3}})
        hr = tekst(jezici(B.trziste_html(NOW))[0])
        self.assertIn("nakon dana ih se trguje 18 (n = 5.500).", hr)
        for s in ("tjedna oko", "naglo propadne", "Pola takvih", "rijetko preživi"):
            self.assertNotIn(s, hr)
        self.data = podaci(curve={}, rugs={}, deaths={})
        self.assertEqual(B.trziste_html(NOW), "")

    def test_less_than_one_is_said_without_about(self):
        self.data = podaci(curve={"groups": {"all": {"cp": {"24": cp(0.18, 5500), "168": cp(0.001, 3836)}}}},
                           rugs={"share6h": {"n": 5932, "rug": 3}})
        hr, en = (tekst(x) for x in jezici(B.trziste_html(NOW)))
        self.assertIn("a nakon tjedna manje od 1 (n", hr)
        self.assertIn("Manje od 1 od 100 naglo propadne", hr)
        self.assertIn("Less than 1 of 100 crash", en)
        self.assertNotIn("about less", en)
        top = tekst(B.trziste_html(NOW).split("<details class=zk-b>")[0])      # and so in the sentence above them (ui/zakljucci)
        self.assertIn("nakon dana se trguje još 18, a nakon tjedna manje od 1. Manje od 1 ih naglo propadne", top)
        self.assertNotIn("about less", top)

    def test_hidden_without_the_block_or_with_old_data(self):
        for d in (None, podaci(lt2=False), podaci(last=NOW - 31 * DAY)):
            self.data = d
            self.assertEqual(B.trziste_html(NOW), "")
        self.data = podaci(last=NOW - 12 * DAY)                              # collection stopped: its own day, not today
        self.assertIn("Podaci do 8. 12. 2026.", tekst(B.trziste_html(NOW)))

    def test_the_date_is_of_the_block_the_numbers_come_from(self):
        self.data["lt2"]["window"]["last_ts"] = NOW - 12 * DAY                # an older block kept next to fresh totals
        self.assertIn("Podaci do 8. 12. 2026.", tekst(B.trziste_html(NOW)))
        self.data["lt2"]["window"]["last_ts"] = NOW - 40 * DAY
        self.assertEqual(B.trziste_html(NOW), "")
        self.data["lt2"]["window"] = {}                                       # no date of its own: the totals' day
        self.assertIn("Podaci do 20. 12. 2026.", tekst(B.trziste_html(NOW)))


class Launchpadi(UI.Launchpadi):
    """The /market page of the menu tests, with and without the section."""

    def test_the_section_follows_the_table_and_is_absent_without_data(self):
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.d, "nema.db")}):
            _t, base = self.page()
        self.assertNotIn("nakon-bondanja><", base)
        now = UI.LAST + UI.D + 12 * 3600
        with mock.patch.object(LT, "summary", return_value=(podaci(last=now - H), "ok")):
            _t, body = self.page()
            sec = B.trziste_html(now)
        self.assertTrue(sec)
        self.assertEqual(body.replace(sec, ""), base)
        self.assertLess(body.index(market.esc(market.TABLE_HINT)), body.index(sec))
        self.assertLess(body.index(sec), body.index("<h2>Trend"))
        with mock.patch.object(B, "trziste_html", side_effect=RuntimeError("x")), redirect_stdout(io.StringIO()):
            self.assertEqual(self.page()[1], base)


class Stranica(PA.AppBase):
    """The app's token page (the fixture of the tile "Kako je token počeo", whose token is a tracked graduation)."""

    def setUp(self):
        super().setUp()
        B._MEM.clear()
        self.addCleanup(B._MEM.clear)
        LT.drop_cache()
        self.addCleanup(LT.drop_cache)

    def test_one_bondanje_block_before_how_it_started(self):
        html = self.render()
        self.assertEqual(len(re.findall(r"id=bondanje\b", html)), 1)
        self.assertLess(html.index('id="provjera-ruga"'), html.index("id=bondanje"))
        self.assertLess(html.index("id=bondanje"), html.index("id=pocetak>"))
        self.assertNotIn("Izašao s bonding krivulje", html)                  # the old card gave way to the tile
        first = self.render(plocica_prva=True)
        self.assertLess(first.index("id=bondanje"), first.index("id=pocetak>"))
        self.assertLess(first.index("id=pocetak>"), first.index("id=raspon"))
        with mock.patch.object(B, "BONDANJE_APP", False):                    # switched off: the old card is back
            off = self.render()
        self.assertEqual(len(re.findall(r"id=bondanje\b", off)), 1)
        self.assertIn("Izašao s bonding krivulje", off)

    def test_the_small_untracked_token_keeps_its_panel(self):
        from ui import evidence
        mint = U.addr("mali")
        con = sqlite3.connect(self.p["lt"])
        U.add_pool(con, mint, U.addr("p-mali"), U.G, 3, name="mali")
        con.commit()
        con.close()
        LT.drop_cache()
        pair = {"url": "https://dexscreener.com/solana/p", "baseToken": {"name": "Mali", "symbol": "MALI"},
                "priceUsd": "0.000004", "marketCap": 4000, "fdv": 4000, "liquidity": {"usd": 900}}
        from ui import data, pages
        patches = [mock.patch.object(data, n, return_value=v) for n, v in (
            ("event_tokens", []), ("hype_signals", []), ("rug_reports", []), ("paper_candidates", []), ("sightings", []),
            ("token_pulse", []), ("hype_snapshots", []), ("token_tier", None), ("q", []))]
        patches += [mock.patch.object(evidence, "live_pair", return_value=pair),
                    mock.patch.object(evidence, "details", return_value=(0, {})),
                    mock.patch.object(evidence, "tweets", return_value=(0, [])),
                    mock.patch("ui.kol.token_section", return_value=""),
                    mock.patch("ui.quickbuy.dugo_info", return_value=(None, None)),
                    mock.patch("ui.tokenchart.chart_html", return_value="")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        _t, html = pages.token(mint, {})
        self.assertIn("Ne pratimo", html)
        self.assertIn("Mjerili smo samo što je bilo nakon bondanja.", html)
        self.assertIn("We only measured what happened after it bonded.", html)
        self.assertIn("Prestao se trgovati 3,5 h nakon bondanja.", html)
        self.assertNotIn(">Kupi<", html)
        pair.update(priceUsd="0.00002", marketCap=20000, fdv=20000, volume={"h24": 5000})
        self.assertIn("Gotovo se prestao trgovati 3,5 h nakon bondanja, a danas se opet trguje.", pages.token(mint, {})[1])
        B._MEM.clear()
        with mock.patch.object(B, "BONDANJE_APP", False):
            self.assertNotIn("Mjerili smo samo", pages.token(mint, {})[1])


class Novcanik(U.World):
    def redak(self, w):
        return "".join(str(redak.row(**x)) for x in PU.novcanik_redak(w))

    def add(self, w, rows):
        f = sqlite3.connect(self.p["fb"])
        f.executemany("INSERT OR REPLACE INTO rec VALUES (?,?,?,?,?)", [(w, *r) for r in rows])
        f.commit()
        f.close()

    def test_counts_next_to_the_base_of_the_same_period(self):
        w = U.wallet("novcanik-a")
        fins = [U.G - 20 * DAY, U.G - 12 * DAY, U.G - 6 * DAY]
        self.add(w, [(fins[0], U.addr("na"), 1, 0), (fins[1], U.addr("nb"), 0, 1), (fins[2], U.addr("nc"), 0, 1)])
        self.assertEqual(self.redak(w), "")                                  # no base yet: nothing
        self.cons()
        got = izracun.novcanik(w)
        self.assertIsNone(got)                                               # too few measured tokens in the period
        with mock.patch.object(izracun, "BAZA_MIN", 50):
            r = izracun.novcanik(w)
            html = self.redak(w)
        n, dead, x2 = U.expected_base(fins[0], fins[2] + DAY)
        self.assertEqual((r["n"], r["x2"], r["dead"]), (3, 1, 2))
        self.assertEqual((r["base_n"], r["base_dead"], r["base_x2"]), (n + 3, dead + 2, x2 + 1))
        self.assertEqual((r["d1"], r["d2"]), (fins[0] - 7 * DAY, fins[2] - 7 * DAY))    # the graduations
        t = tekst(html)
        self.assertIn("Među prvim kupcima nakon bondanja", t)
        self.assertIn("u 3 tokena (od 13. 11. 2026. do 27. 11. 2026.): u prvom tjednu 1 ih se barem udvostručilo, a 2 ih "
                      "je umrlo.", t)
        self.assertIn("in 3 tokens (13 Nov 2026 to 27 Nov 2026): in their first week 1 at least doubled and 2 died.", t)
        self.assertIn("To su ishodi tokena, ne zarada novčanika.", t)
        self.assertIn("These are token outcomes, not the wallet's profit.", t)
        self.assertEqual(ADDR.findall(html), [])
        with mock.patch.object(izracun, "WEB_BUDZET_S", -1.0), mock.patch.object(izracun, "BAZA_MIN", 50), \
                redirect_stdout(io.StringIO()):
            self.redak(w)                                                    # never raises

    def test_tokens_newer_than_the_base_are_not_counted(self):
        w, x = U.wallet("novcanik-b"), U.wallet("novcanik-c")
        stari = [(U.G - d * DAY, U.addr(f"st{d}"), 0, 1) for d in (20, 12, 6)]
        self.add(w, stari)
        self.cons()                                                          # the base is built here
        novi = [(U.G + d * DAY, U.addr(f"no{d}"), 1, 0) for d in (8, 9, 10)]
        self.add(w, novi)
        self.add(x, novi)
        with mock.patch.object(izracun, "BAZA_MIN", 50):
            r = izracun.novcanik(w)
            self.assertEqual((r["n"], r["x2"], r["dead"], r["d2"]), (3, 0, 3, stari[2][0] - 7 * DAY))
            self.assertIsNone(izracun.novcanik(x))                           # nothing of it is in the base yet

    def test_service_program_and_rare_wallets_have_no_row(self):
        self.cons()
        with mock.patch.object(izracun, "BAZA_MIN", 1), mock.patch.object(izracun, "NOVCANIK_MIN", 1):
            self.assertIsNotNone(izracun.novcanik(U.W[0]))
            for w in (U.SERVIS, U.PDA_W, "PROVEN", None, U.wallet("nikad-viden")):
                self.assertIsNone(izracun.novcanik(w), w)
        self.assertIsNone(izracun.novcanik(U.W[0]))                          # two tokens only
        with mock.patch.object(izracun, "otvori", side_effect=RuntimeError("x")), redirect_stdout(io.StringIO()):
            self.assertEqual(PU.novcanik_redak(U.W[0]), [])

    def test_the_registry_view_prints_the_row_once(self):
        import test_novcanici_offline as TN
        base = next(c for c in vars(TN).values() if isinstance(c, type) and hasattr(c, "test_subpages"))
        case = base("test_subpages")
        case.setUp()
        self.addCleanup(case.doCleanups)
        self.addCleanup(case.tearDown)
        row = {"name": "Među prvim kupcima nakon bondanja", "reason": "u 3 tokena", "value": "3"}
        with mock.patch.object(PU, "novcanik_redak", return_value=[row]) as m:
            _t, html = case.render("PROVEN", {"v": "registar"})
            self.assertEqual(html.count("Među prvim kupcima nakon bondanja"), 1)
            m.assert_called_once_with("PROVEN")
            case.render("PROVEN")
            m.assert_called_once()                                           # not on the wallet's first screen
        self.assertFalse(PU.javno_on())                                      # the public block stays off


if __name__ == "__main__":
    unittest.main()
