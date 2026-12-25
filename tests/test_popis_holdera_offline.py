"""holderi/popis.py (14.12., val 2, helius-poslovi): the weekly holder count of the deep set, offline.

A fake `post`, an injected clock, temporary databases only. No test opens the default usage.db, holderi.db or
zapis.db, and none needs kvaliteta.dubina (the seam popis._skup is patched).

    python3 -m unittest tests.test_popis_holdera_offline
"""
import calendar
import fcntl
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_holderi  # noqa: E402
from holderi import popis  # noqa: E402
from ops import heavy  # noqa: E402
from usage import heliusnoc, meter  # noqa: E402
from zapis import citaj, pisi  # noqa: E402

NOW = calendar.timegm((2026, 12, 15, 1, 0, 0))     # 02:00 Zagreb: inside the window 01-06
DAN = calendar.timegm((2026, 12, 15, 11, 0, 0))    # 12:00 Zagreb
H = 3600
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")


def mint(name):
    return (name + "1" * 44)[:44]


TROLL, WIF, BONK, NEMA = mint("Tro"), mint("Wif"), mint("Bonk"), mint("Nema")


class Sat:
    def __init__(self, t):
        self.t = float(t)

    def __call__(self):
        return self.t


class Lanac:
    """A fake getTokenAccounts: {mint: pages}, each page a list of owners (None = an entry without owner). Cursor mode
    answers with a cursor until the pages are used up and then with one empty page; page mode answers by page number."""

    def __init__(self, tokens, kursor=True, sat=None, korak=0.5):
        self.tokens, self.kursor, self.sat, self.korak = tokens, kursor, sat, korak
        self.zahtjevi = []
        self.greske = {}     # request index -> "error" or "exception"

    def __call__(self, method, params):
        i = len(self.zahtjevi)
        self.zahtjevi.append((method, json.loads(json.dumps(params))))
        if self.sat is not None:
            self.sat.t += self.korak
        g = self.greske.get(i)
        if g == "exception":
            raise RuntimeError("mreža")
        if g == "error":
            return {"error": {"code": -32000, "message": "x"}}
        pages = self.tokens[params["mint"]]
        if self.kursor:
            k = int(params.get("cursor") or 0)
            accts = pages[k] if k < len(pages) else []
            res = {"token_accounts": [({"owner": o} if o else {"address": "a"}) for o in accts]}
            if k < len(pages):
                res["cursor"] = str(k + 1)
            return {"result": res}
        k = int(params.get("page") or 1) - 1
        accts = pages[k] if k < len(pages) else []
        return {"result": {"token_accounts": [({"owner": o} if o else {"address": "a"}) for o in accts]}}


def stranice(n, od=0):
    """Pages of 1,000 distinct owners for n holders (the last one short)."""
    out, i = [], 0
    while i < n:
        k = min(1000, n - i)
        out.append([f"o{od + i + j}" for j in range(k)])
        i += k
    if n % 1000 == 0:
        out.append([])
    return out


class Base(unittest.TestCase):
    CFG = {"ukljuceno": True}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.p = {"holderi_db": os.path.join(d, "holderi.db"), "zapis_db": os.path.join(d, "zapis.db"),
                  "usage_db": os.path.join(d, "usage.db"), "config": os.path.join(d, "config.json"),
                  "lock": os.path.join(d, "popis.lock")}
        self.cfg(**self.CFG)
        self.usage(0)
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}, {"mint": WIF, "symbol": "WIF"}]
        self.zapis({TROLL: (2500, "jup"), WIF: (4200, "jup")})
        self.lines = []
        self.sat = Sat(NOW)
        for target, attr, val in ((heavy, "NIGHT", "1-6"), (popis, "_skup", lambda: list(self.skup)),
                                  (popis, "_flush", lambda: None),
                                  (popis, "_v2", lambda: False),      # the old way; the new one: test_ocjena2_offline
                                  (popis, "_zadani_post", mock.Mock(side_effect=AssertionError("mreža"))),
                                  (popis, "_ima_kljuc", lambda: True)):
            m = mock.patch.object(target, attr, val)
            m.start()
            self.addCleanup(m.stop)

    def cfg(self, **k):
        with open(self.p["config"], "w") as f:
            json.dump({"helius_credits_day": 60000, "popis": k}, f)

    def usage(self, helius, account=None):
        if os.path.exists(self.p["usage_db"]):
            os.remove(self.p["usage_db"])
        con = sqlite3.connect(self.p["usage_db"])
        con.executescript(meter.SCHEMA)
        if helius:
            con.execute("INSERT INTO usage VALUES (?,?,?,?,?,?,?)", (NOW, "helius", "x.py", "m", 1, 0, helius))
        if account:
            con.execute("INSERT INTO account VALUES (?,?,?,?,?,?,?)",
                        (NOW - 60, "helius", account, 10_000_000, NOW - 10 * 86400, NOW + 20 * 86400, None))
        con.commit()
        con.close()

    def zapis(self, rows):
        con = pisi.connect(self.p["zapis_db"])
        for m, (n, src) in rows.items():
            con.execute("INSERT OR REPLACE INTO zapis (chain, mint, symbol, holders, holders_src, holders_ts, updated_ts) "
                        "VALUES ('solana', ?, ?, ?, ?, ?, ?)", (m, m[:3].upper(), n, src, NOW - 600, NOW - 600))
        con.commit()
        con.close()

    def lanac(self, tokens=None, **k):
        return Lanac(tokens or {TROLL: stranice(2400), WIF: stranice(4100, 10_000)}, sat=self.sat, **k)

    def go(self, post, **k):
        return popis.prolaz(log=self.lines.append, post=post, paths=self.p, sat=self.sat,
                            spavaj=lambda s: setattr(self.sat, "t", self.sat.t + s), **k)

    def knjiga(self):
        if not os.path.exists(self.p["holderi_db"]):
            return []
        con = sqlite3.connect(self.p["holderi_db"])
        try:
            return con.execute("SELECT mint, n, stranica, kredita, stanje, napomena FROM popis ORDER BY ts, mint").fetchall()
        except sqlite3.Error:
            return []
        finally:
            con.close()

    def census(self):
        con = sqlite3.connect(self.p["zapis_db"])
        try:
            return dict((m, (n, ts)) for m, n, ts in con.execute("SELECT mint, n, ts FROM census"))
        finally:
            con.close()

    def red(self, mint_, ts, stanje, n=2400, kredita=30):
        con = popis.knjiga(self.p["holderi_db"])
        con.execute("INSERT INTO popis VALUES (?,?,?,?,?,?,?)", (mint_, ts, n, kredita // 10, kredita, stanje, "test"))
        con.commit()
        con.close()


class Vrata(Base):
    def test_ships_off_no_call_no_file(self):
        self.cfg()                                  # the block without a true
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        self.cfg(ukljuceno="true", objavi=1)        # only a JSON true turns a switch on
        self.assertEqual(self.go(ch), 0)
        self.assertEqual(ch.zahtjevi, [])
        self.assertFalse(os.path.exists(self.p["holderi_db"]))
        self.assertFalse(os.path.exists(self.p["lock"]))
        self.assertEqual(self.lines, ["popis holdera: isključeno"] * 2)

    def test_day_time(self):
        self.sat.t = DAN
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        self.assertEqual((ch.zahtjevi, self.knjiga()), ([], []))
        self.assertIn("izvan noćnog prozora", self.lines[-1])

    def test_no_deep_set(self):
        self.skup = []
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        self.assertEqual((ch.zahtjevi, self.knjiga()), ([], []))
        self.assertIn("nema dubokog skupa", self.lines[-1])

    def test_no_key(self):
        with mock.patch.object(popis, "_ima_kljuc", lambda: False):
            self.assertEqual(self.go(None), 0)
        self.assertEqual(self.knjiga(), [])
        self.assertIn("nema Helius ključa", self.lines[-1])
        popis._zadani_post.assert_not_called()

    def test_lock_held(self):
        with open(self.p["lock"], "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            ch = self.lanac()
            self.assertEqual(self.go(ch), 0)
        self.assertEqual((ch.zahtjevi, self.knjiga()), ([], []))
        self.assertIn("drugi prolaz još radi", self.lines[-1])

    def test_skup_seam_never_raises(self):
        import kvaliteta
        real = popis.__dict__["_skup"]
        self.assertTrue(callable(real))
        fake = mock.Mock()
        fake.skup.side_effect = RuntimeError("x")
        with mock.patch.dict(sys.modules, {"kvaliteta.dubina": fake}), \
                mock.patch.object(kvaliteta, "dubina", fake, create=True):
            self.assertEqual(SKUP(), [])
            fake.skup.side_effect = None
            fake.skup.return_value = [{"mint": TROLL, "symbol": "TROLL"}, {"symbol": "bez minta"}]
            self.assertEqual(SKUP(), [{"mint": TROLL, "symbol": "TROLL"}])


SKUP = popis._skup   # the real seam (Base patches popis._skup)


class Stranicenje(Base):
    def test_cursor_mode(self):
        # a short page in the middle is not the end; the end is the empty page
        pages = [[f"a{i}" for i in range(1000)], [f"b{i}" for i in range(400)], [f"c{i}" for i in range(1000)]]
        ch = Lanac({TROLL: pages}, kursor=True)
        b = popis.broji(TROLL, ch, Sat(NOW), 50, 10_000)
        self.assertEqual(b, {"n": 2400, "stranica": 4, "kredita": 40, "kraj": "kraj"})
        first = ch.zahtjevi[0][1]
        self.assertEqual(first, {"mint": TROLL, "limit": 1000, "options": {"showZeroBalance": False}})
        self.assertEqual([z[1].get("cursor") for z in ch.zahtjevi], [None, "1", "2", "3"])
        for m, prm in ch.zahtjevi:
            self.assertEqual(m, "getTokenAccounts")
            self.assertIs(prm["options"]["showZeroBalance"], False)
            self.assertNotIn("page", prm)

    def test_cursor_mode_ends_without_cursor(self):
        def post(method, params):
            if params.get("cursor"):
                return {"result": {"token_accounts": [{"owner": "z1"}, {"owner": "z2"}]}}     # no cursor: the end
            return {"result": {"token_accounts": [{"owner": f"a{i}"} for i in range(10)], "cursor": "k"}}
        self.assertEqual(popis.broji(TROLL, post, Sat(NOW), 50, 10_000),
                         {"n": 12, "stranica": 2, "kredita": 20, "kraj": "kraj"})

    def test_page_mode(self):
        ch = Lanac({TROLL: stranice(2300)}, kursor=False)
        b = popis.broji(TROLL, ch, Sat(NOW), 50, 10_000)
        self.assertEqual(b, {"n": 2300, "stranica": 3, "kredita": 30, "kraj": "kraj"})
        self.assertEqual([z[1].get("page") for z in ch.zahtjevi], [None, 2, 3])
        self.assertTrue(all("cursor" not in z[1] for z in ch.zahtjevi))

    def test_owner_rule(self):
        # the same owner twice on one page counts once; an entry without owner is not counted
        ch = Lanac({TROLL: [["a", "a", "b", None, None, "c"]]}, kursor=False)
        self.assertEqual(popis.broji(TROLL, ch, Sat(NOW), 50, 10_000)["n"], 3)

    def test_page_and_credit_caps(self):
        ch = Lanac({TROLL: stranice(9000)}, kursor=True)
        self.assertEqual(popis.broji(TROLL, ch, Sat(NOW), 3, 10_000),
                         {"n": 3000, "stranica": 3, "kredita": 30, "kraj": "strop"})
        ch = Lanac({TROLL: stranice(9000)}, kursor=False)
        self.assertEqual(popis.broji(TROLL, ch, Sat(NOW), 300, 25),
                         {"n": 2000, "stranica": 2, "kredita": 20, "kraj": "strop"})

    def test_error_one_retry_then_greska_and_booked(self):
        naps = []
        ch = Lanac({TROLL: stranice(2300)}, kursor=False)
        ch.greske = {1: "error"}                              # the second request fails once, the retry answers
        b = popis.broji(TROLL, ch, Sat(NOW), 50, 10_000, spavaj=naps.append)
        self.assertEqual((b["n"], b["stranica"], b["kredita"], b["kraj"]), (2300, 3, 40, "kraj"))
        self.assertEqual(naps, [5])
        ch = Lanac({TROLL: stranice(2300)}, kursor=False)
        ch.greske = {1: "error", 2: "exception"}
        b = popis.broji(TROLL, ch, Sat(NOW), 50, 10_000, spavaj=naps.append)
        self.assertEqual(b, {"n": 1000, "stranica": 1, "kredita": 20, "kraj": "greska"})   # the error answer is booked

    def test_a_timed_out_request_is_booked_as_paid(self):
        # 21.12. (val 2, fix C-4): the provider may have answered and billed after we stopped waiting
        import socket
        import urllib.error
        for err in (TimeoutError("timed out"), socket.timeout("timed out"),
                    urllib.error.URLError(TimeoutError("timed out"))):
            zahtjevi = []

            def post(method, params, err=err, zahtjevi=zahtjevi):
                zahtjevi.append(params)
                raise err
            naps = []
            b = popis.broji(TROLL, post, Sat(NOW), 50, 10_000, spavaj=naps.append)
            self.assertEqual(b, {"n": 0, "stranica": 0, "kredita": 20, "kraj": "greska"})   # both tries are booked
            self.assertEqual((len(zahtjevi), naps), (2, [5]))                                # the retry rule is kept
        # with room for one answer only there is no retry: a timed-out request never passes the credit cap
        zahtjevi = []

        def post1(method, params):
            zahtjevi.append(params)
            raise TimeoutError("timed out")
        b = popis.broji(TROLL, post1, Sat(NOW), 50, 10, spavaj=lambda s: None)
        self.assertEqual((b["kredita"], len(zahtjevi)), (10, 1))
        # a failure that is not a timeout (no answer at all) stays unbooked, as before
        def post2(method, params):
            raise RuntimeError("mreža")
        self.assertEqual(popis.broji(TROLL, post2, Sat(NOW), 50, 10_000, spavaj=lambda s: None)["kredita"], 0)

    def test_window_closes_between_pages(self):
        sat = Sat(NOW + 4 * H - 1)                            # one second before 06:00 Zagreb
        ch = Lanac({TROLL: stranice(5000)}, kursor=True, sat=sat, korak=1.0)
        self.assertEqual(popis.broji(TROLL, ch, sat, 50, 10_000),
                         {"n": 1000, "stranica": 1, "kredita": 10, "kraj": "prozor"})


class Ishodi(Base):
    def test_gotov_and_not_published(self):
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        self.assertEqual([(r[0], r[1], r[2], r[3], r[4]) for r in self.knjiga()],
                         [(TROLL, 2400, 4, 40, "gotov"), (WIF, 4100, 6, 60, "gotov")])     # fewest pages first
        self.assertEqual(self.census(), {})                   # objavi is off: the page keeps today's number
        self.assertEqual(citaj.za_token(TROLL, path=self.p["zapis_db"])["holders_src"], "jup")
        izbor = pisi.holder_izbor({"coin": {"holders": 2500, "ts": int(self.sat())}, "census": None}, int(self.sat()))
        self.assertEqual(izbor[:2], (2500, "jup"))
        self.assertIn("noćas 100/12,000 kr., 7 dana 100/24,000 kr.; svi Helius poslovi noćas 0/250,000; "
                      "prebrojano 2, čeka 0", self.lines[-1])
        # the second run of the night has nothing due
        n = len(ch.zahtjevi)
        self.assertEqual(self.go(ch), 0)
        self.assertEqual(len(ch.zahtjevi), n)

    def test_window_closes_mid_token(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.sat.t = NOW + 4 * H - 20                         # enough time to start (4 pages at 2 a second)
        ch = Lanac({TROLL: stranice(2400)}, sat=self.sat, korak=15.0)
        self.assertEqual(self.go(ch), 0)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((st, kredita, stranica), ("prekinut", 20, 2))
        self.assertIn("prekid: prozor", nap)
        self.assertEqual(self.census(), {})

    def test_too_little_time_does_not_start(self):
        self.sat.t = NOW + 4 * H - 2
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        self.assertEqual((ch.zahtjevi, self.knjiga()), ([], []))
        self.assertIn("stao: premalo vremena do kraja prozora", self.lines[-1])

    def test_band_by_source(self):
        c = popis.config(self.p["config"])
        self.assertEqual((c["slaganje_x"], c["slaganje_x_ostalo"]), (1.5, 5.0))
        for src in ("jup", "census"):
            self.assertTrue(popis._slaze_se(1500, 1000, src, c))
            self.assertFalse(popis._slaze_se(1501, 1000, src, c))
            self.assertFalse(popis._slaze_se(666, 1000, src, c))
        for src in ("rc", "day"):
            self.assertTrue(popis._slaze_se(200, 1000, src, c))
            self.assertTrue(popis._slaze_se(5000, 1000, src, c))
            self.assertFalse(popis._slaze_se(199, 1000, src, c))
        self.assertTrue(popis._slaze_se(7, 0, "", c))         # no number: any count above zero
        self.assertFalse(popis._slaze_se(0, 0, "", c))

    def test_sumnjivo_is_never_published_and_waits_a_week(self):
        self.cfg(ukljuceno=True, objavi=True)
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (800, "jup")})                     # the chain says 2,400: 3x Jupiter's
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((st, n), ("sumnjivo", 2400))
        self.assertIn("zapis 800 (jup)", nap)
        self.assertEqual(self.census(), {})
        k = len(ch.zahtjevi)
        self.go(ch)                                           # the next run of the night
        self.sat.t = NOW + 24 * H
        self.go(ch)                                           # the next night
        self.assertEqual(len(ch.zahtjevi), k)
        self.sat.t = NOW + 7 * 24 * H
        self.go(ch)                                           # a week later it is counted again
        self.assertGreater(len(ch.zahtjevi), k)

    def test_greska_waits_for_the_next_night(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        ch = self.lanac()
        ch.greske = {0: "exception", 1: "error"}
        self.assertEqual(self.go(ch), 0)
        self.assertEqual([(r[4], r[3]) for r in self.knjiga()], [("greska", 10)])
        k = len(ch.zahtjevi)
        self.sat.t = NOW + 2 * H
        self.go(ch)                                           # the same night: not due
        self.assertEqual(len(ch.zahtjevi), k)
        self.sat.t = NOW + 24 * H
        self.go(ch)                                           # the next night: due, and it succeeds
        self.assertEqual([r[4] for r in self.knjiga()], ["greska", "gotov"])

    def test_counted_three_days_ago_is_not_due(self):
        self.red(TROLL, NOW - 3 * 86400, "gotov")
        ch = self.lanac()
        self.go(ch)
        self.assertEqual({z[1]["mint"] for z in ch.zahtjevi}, {WIF})

    def test_outside_the_set_or_without_a_record(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}, {"mint": NEMA, "symbol": "NEMA"}]    # NEMA has no record
        ch = self.lanac({TROLL: stranice(2400), WIF: stranice(4100), NEMA: stranice(10)})
        self.go(ch)
        self.assertEqual({z[1]["mint"] for z in ch.zahtjevi}, {TROLL})                         # WIF is not a member
        self.assertIn("bez zapisa 1", self.lines[-1])

    def test_record_without_a_number_reserves_the_page_cap(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (None, None)})
        self.cfg(ukljuceno=True, stranica_token_max=300, kredita_noc=2990)     # 300 pages = 3,000 credits: too many
        ch = self.lanac()
        self.go(ch)
        self.assertEqual(ch.zahtjevi, [])
        self.assertIn("stao: noćni strop brojanja", self.lines[-1])
        self.cfg(ukljuceno=True, stranica_token_max=300, kredita_noc=3000)
        self.go(ch)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((n, st, nap), (2400, "gotov", "zapis bez broja"))

    # 21.12. (review, helius-poslovi): the attempt is booked BEFORE the first request, so this test changed: a ledger
    # that cannot be written now stops the run before any paid call (it used to pay for one token and stop after).
    def test_failed_ledger_write_stops_the_run_before_any_paid_call(self):
        ch = self.lanac()
        with mock.patch.object(popis, "_upisi", mock.Mock(side_effect=sqlite3.OperationalError("database is locked"))):
            for k in range(12):                               # the scheduler: every 20 minutes, 02:01 to 05:41
                self.sat.t = NOW + 60 + k * 1200
                self.assertEqual(self.go(ch), 1)
        self.assertEqual(ch.zahtjevi, [])
        self.assertEqual(self.knjiga(), [])
        self.assertIn("ne brojim, stajem", self.lines[-2])
        self.assertIn("stao: knjiga nije dostupna", self.lines[-1])

    def test_full_disk_trigger_never_passes_the_night_cap(self):
        self.skup = [{"mint": BONK, "symbol": "BONK"}]
        self.zapis({BONK: (269_000, "jup")})
        con = popis.knjiga(self.p["holderi_db"])
        con.execute("CREATE TRIGGER puno BEFORE INSERT ON popis BEGIN SELECT RAISE(ABORT, 'database or disk is full'); END")
        con.commit()
        con.close()
        ch = self.lanac({BONK: stranice(269_500)})
        for k in range(12):
            self.sat.t = NOW + 60 + k * 1200
            self.assertEqual(self.go(ch), 1)
        self.assertLessEqual(len(ch.zahtjevi) * 10, popis.config(self.p["config"])["kredita_noc"])
        self.assertEqual(ch.zahtjevi, [])

    def test_killed_run_leaves_a_booked_row_and_is_not_repeated(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (50_000, "jup")})                  # 52 pages expected: 520 credits reserved
        ch = self.lanac({TROLL: stranice(50_500)})

        def ubijen(method, params):
            if len(ch.zahtjevi) >= 40:
                raise KeyboardInterrupt()                     # the process dies at page 41
            return ch(method, params)
        with self.assertRaises(KeyboardInterrupt):
            self.go(ubijen)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((n, st, kredita), (None, "prekinut", 520))
        self.assertIn("u tijeku", nap)
        self.assertGreaterEqual(kredita, len(ch.zahtjevi) * 10)   # booked at least what was paid
        for k in (1, 2, 3):                                   # the next runs of this night do not count it again
            self.sat.t = NOW + k * 1200
            self.assertEqual(self.go(ch), 0)
        self.assertEqual(len(ch.zahtjevi), 40)
        self.assertIn("noćas 520/12,000", self.lines[-1])
        self.sat.t = NOW + 86400                              # the next night it is due
        self.go(ch)
        self.assertEqual([r[4] for r in self.knjiga()], ["prekinut", "gotov"])

    def test_failed_final_write_keeps_the_reservation(self):
        ch = self.lanac()
        with mock.patch.object(popis, "_dopuni", mock.Mock(side_effect=sqlite3.OperationalError("disk full"))):
            self.assertEqual(self.go(ch), 1)
        self.assertEqual({z[1]["mint"] for z in ch.zahtjevi}, {TROLL})        # WIF was never asked
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((m, st, kredita), (TROLL, "prekinut", 40))
        self.assertGreaterEqual(kredita, len(ch.zahtjevi) * 10)
        self.assertIn("noćas 40/12,000", self.lines[-1])
        k = len(ch.zahtjevi)
        self.sat.t = NOW + 1200
        self.go(ch)                                           # 20 minutes later: TROLL is not counted again
        self.assertNotIn(TROLL, {z[1]["mint"] for z in ch.zahtjevi[k:]})

    def test_reservation_is_raised_before_it_is_passed(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (2500, "rc")})                     # 4 pages reserved, the chain has 10
        ch = self.lanac({TROLL: stranice(9500)})
        booked, real = [], popis._dopuni

        def spy(path, mint_, ts, **polja):
            if "stanje" not in polja:
                booked.append((polja["kredita"], len(ch.zahtjevi) * 10))
            return real(path, mint_, ts, **polja)
        with mock.patch.object(popis, "_dopuni", spy):
            self.assertEqual(self.go(ch), 0)
        self.assertEqual(booked, [(540, 30)])                 # raised before the 4th page (it may cost 20)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((n, stranica, kredita, st), (9500, 11, 110, "gotov"))

    def test_reservation_that_cannot_be_raised_stops_the_count(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (2500, "rc")})
        ch = self.lanac({TROLL: stranice(9500)})
        with mock.patch.object(popis, "_dopuni", mock.Mock(side_effect=sqlite3.OperationalError("disk full"))):
            self.assertEqual(self.go(ch), 1)
        self.assertEqual(len(ch.zahtjevi), 3)                 # never a page that could pass the booked 40
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((kredita, st), (40, "prekinut"))

    def test_rows_are_never_replaced(self):
        popis._upisi(self.p["holderi_db"], TROLL, NOW, 1, 1, 10, "greska", "a")
        popis._upisi(self.p["holderi_db"], TROLL, NOW, 2, 1, 10, "gotov", "b")
        self.assertEqual([r[1] for r in self.knjiga()], [1, 2])


class Stropovi(Base):
    def test_night_cap(self):
        self.red(BONK, NOW + 60 - H // 2, "prekinut", kredita=11_970)   # 00:31 UTC: tonight; TROLL needs 40
        self.sat.t = NOW + 60
        ch = self.lanac()
        self.go(ch)
        self.assertEqual(ch.zahtjevi, [])
        self.assertIn("noćas 11,970/12,000", self.lines[-1])
        self.assertIn("stao: noćni strop brojanja", self.lines[-1])

    def test_week_cap(self):
        self.red(BONK, NOW - 3 * 86400, "gotov", kredita=23_980)
        ch = self.lanac()
        self.go(ch)
        self.assertEqual(ch.zahtjevi, [])
        self.assertIn("7 dana 23,980/24,000", self.lines[-1])
        self.assertIn("stao: tjedni strop brojanja", self.lines[-1])

    def test_page_cap_per_token(self):
        self.zapis({WIF: (400_000, "jup")})                   # about 402 pages, above 300
        ch = self.lanac()
        self.go(ch)
        self.assertEqual({z[1]["mint"] for z in ch.zahtjevi}, {TROLL})
        self.assertTrue([ln for ln in self.lines if "WIF" in ln and "iznad stropa po tokenu (300)" in ln])
        self.assertIn("čeka 1", self.lines[-1])

    # 21.12. (review): a token cut by the page cap can never finish, so it must not be counted again every night
    def test_page_cap_cut_is_not_repeated_the_next_night(self):
        self.skup = [{"mint": BONK, "symbol": "BONK"}]
        self.zapis({BONK: (4000, "rc")})                     # the record says 6 pages, the chain has 12
        self.cfg(ukljuceno=True, stranica_token_max=8)
        ch = self.lanac({BONK: stranice(11_500)})
        self.go(ch)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((n, stranica, kredita, st), (8000, 8, 80, "velik"))
        self.assertIn("prekid: strop stranica (8)", nap)
        for dana in (1, 2, 8, 29):
            self.sat.t = NOW + dana * 86400
            self.go(ch)
            self.assertEqual(len(ch.zahtjevi), 8, dana)
            self.assertIn("čeka 1", self.lines[-1])
        self.assertTrue([ln for ln in self.lines if "BONK: zadnje brojanje stalo je na stropu stranica (8)" in ln])
        self.assertEqual(len(self.knjiga()), 1)
        self.assertEqual(self.census(), {})
        self.cfg(ukljuceno=True, stranica_token_max=20)       # the owner raises the cap: counted the next run
        self.go(ch)
        self.assertEqual([r[4] for r in self.knjiga()], ["velik", "gotov"])

    def test_page_cap_cut_is_tried_again_after_30_days(self):
        self.skup = [{"mint": BONK, "symbol": "BONK"}]
        self.zapis({BONK: (4000, "jup")})
        self.cfg(ukljuceno=True, stranica_token_max=8)
        self.red(BONK, NOW - 31 * 86400, "velik", n=8000, kredita=80)
        ch = self.lanac({BONK: stranice(11_500)})
        self.go(ch)
        self.assertEqual(len(ch.zahtjevi), 8)

    def test_credit_cap_cut_stays_next_night(self):
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (2500, "rc")})
        self.usage(heliusnoc.STROP_NOC - 60)              # all jobs tonight leave 60 credits
        ch = self.lanac({TROLL: stranice(9500)})
        self.go(ch)
        (m, n, stranica, kredita, st, nap), = self.knjiga()
        self.assertEqual((stranica, kredita, st), (6, 60, "prekinut"))     # the all-jobs guard limits the token too
        self.usage(0)
        self.sat.t = NOW + 86400
        self.go(ch)
        self.assertEqual([r[4] for r in self.knjiga()], ["prekinut", "gotov"])

    def test_retry_never_passes_the_credit_cap(self):
        ch = Lanac({TROLL: stranice(9000)}, kursor=True)
        ch.greske = {2: "error"}                              # the third request answers with an error
        b = popis.broji(TROLL, ch, Sat(NOW), 300, 30, spavaj=lambda s: None)
        self.assertEqual(b, {"n": 2000, "stranica": 2, "kredita": 30, "kraj": "strop"})
        self.assertEqual(len(ch.zahtjevi), 3)                 # no retry: it would be the 4th paid answer
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (2000, "jup")})
        self.red(BONK, NOW - 60, "gotov", kredita=11_960)     # 40 left tonight
        ch = self.lanac({TROLL: stranice(3500)})
        ch.greske = {3: "error"}
        self.go(ch)
        self.assertIn("noćas 12,000/12,000", self.lines[-1])

    def test_brake(self):
        self.usage(0, account=9_000_000)                      # 30 % into the cycle, 90 % used: half
        ch = self.lanac()
        self.go(ch)
        self.assertIn("/6,000 kr., 7 dana", self.lines[-1])
        self.assertIn("/12,000 kr.;", self.lines[-1])
        self.setUp()
        self.usage(0, account=9_600_000)                      # stop
        ch = self.lanac()
        self.go(ch)
        self.assertEqual((ch.zahtjevi, self.knjiga()), ([], []))
        self.assertIn("stao: mjesečna Helius kočnica", self.lines[-1])

    def test_night_guard_of_all_jobs(self):
        self.usage(249_980)                                   # 20 credits left under 250,000; TROLL needs 40
        ch = self.lanac()
        self.go(ch)
        self.assertEqual(ch.zahtjevi, [])
        self.assertIn("svi Helius poslovi noćas 249,980/250,000", self.lines[-1])
        self.assertIn("stao: noćni strop svih Helius poslova", self.lines[-1])

    def test_unreadable_usage_db_means_no_spend(self):
        os.remove(self.p["usage_db"])
        ch = self.lanac()
        self.go(ch)
        self.assertEqual((ch.zahtjevi, self.knjiga()), ([], []))
        self.assertIn("stao: potrošnja noći nije čitljiva", self.lines[-1])
        self.assertFalse(os.path.exists(self.p["usage_db"]))

    def test_config_above_a_ceiling_is_cut(self):
        self.cfg(ukljuceno=True, kredita_noc=999_999, kredita_tjedan=999_999, stranica_token_max=99_999, rps=50)
        c = popis.config(self.p["config"])
        self.assertEqual((c["kredita_noc"], c["kredita_tjedan"], c["stranica_token_max"], c["rps"]),
                         (popis.NOC_MAX, popis.TJEDAN_MAX, popis.STRANICA_MAX, popis.RPS_MAX))
        self.assertEqual((popis.NOC_MAX, popis.TJEDAN_MAX, popis.STRANICA_MAX, popis.RPS_MAX),
                         (12_000, 36_000, 1_200, 2))
        self.cfg(ukljuceno=True, kredita_noc="x", rps=-1, slaganje_x=None)
        c = popis.config(self.p["config"])
        self.assertEqual((c["kredita_noc"], c["rps"], c["slaganje_x"]), (12000, 2.0, 1.5))
        self.assertEqual(popis.config(os.path.join(self.tmp.name, "nema.json"))["ukljuceno"], False)

    def test_default_post_sets_the_pace(self):
        from wallets import rpc
        stari = rpc.LIMIT.rps
        try:
            real = popis.__dict__["_zadani_post"]
            self.assertIsInstance(real, mock.Mock)            # Base patched it: the real one below
            self.assertIs(ZADANI_POST(2.0), rpc.post)
            self.assertEqual(rpc.LIMIT.rps, 2.0)
        finally:
            rpc.LIMIT.set_rps(stari)


ZADANI_POST = popis._zadani_post


class Objava(Base):
    CFG = {"ukljuceno": True, "objavi": True}

    def test_published_and_the_record_takes_our_count(self):
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)
        cen = self.census()
        self.assertEqual({m: v[0] for m, v in cen.items()}, {TROLL: 2400, WIF: 4100})
        con = sqlite3.connect(self.p["zapis_db"])
        facts = pisi.census_za(con)
        con.close()
        now = int(self.sat())
        izbor = pisi.holder_izbor({"coin": {"holders": 2500, "ts": now}, "census": facts[TROLL]}, now)
        self.assertEqual(izbor[:2], (2400, "census"))
        self.assertEqual(citaj.IZVOR["hr"]["census"], "naše brojanje na lancu")
        self.assertEqual(citaj.IZVOR["en"]["census"], "our on-chain count")
        # 8 days later the page falls back by itself
        self.assertEqual(pisi.holder_izbor({"coin": {"holders": 2500, "ts": now + 9 * 86400}, "census": facts[TROLL]},
                                           now + 9 * 86400)[:2], (2500, "jup"))

    def test_earlier_count_is_published_without_any_call(self):
        self.cfg(ukljuceno=True)                              # measured first, objavi off
        ch = self.lanac()
        self.go(ch)
        self.assertEqual(self.census(), {})
        k = len(ch.zahtjevi)
        self.cfg(objavi=True)                                 # later: publication on (the count itself may be off)
        self.sat.t = DAN                                      # day time: no count can start
        self.assertEqual(self.go(ch), 0)
        self.assertEqual(len(ch.zahtjevi), k)
        self.assertEqual({m: v[0] for m, v in self.census().items()}, {TROLL: 2400, WIF: 4100})
        self.assertEqual(popis.objavi_iz_knjige(DAN, self.p, self.lines.append, self.skup), 0)    # nothing newer

    # 21.12. (review): the publication at the START of a run is behind the switch too
    def test_switch_off_keeps_earlier_counts_unpublished(self):
        self.cfg(ukljuceno=True, objavi=False)
        self.red(TROLL, NOW - 3600, "gotov")
        self.red(WIF, NOW - 3600, "gotov", n=4100)
        ch = self.lanac()
        self.assertEqual(self.go(ch), 0)                      # nothing is due
        self.assertEqual(ch.zahtjevi, [])
        self.assertEqual(self.census(), {})

    def test_old_row_and_left_token_are_not_published(self):
        self.red(TROLL, DAN - 8 * 86400, "gotov", n=2400)     # older than 7 days
        self.red(BONK, DAN - 86400, "gotov", n=900_000)       # not a member of the deep set
        self.red(WIF, DAN - 86400, "sumnjivo", n=99)
        self.red(WIF, DAN - 2 * 86400, "gotov", n=4100)
        self.assertEqual(popis.objavi_iz_knjige(DAN, self.p, self.lines.append, self.skup), 1)
        self.assertEqual(self.census(), {WIF: (4100, DAN - 2 * 86400)})

    def test_newer_census_row_is_kept(self):
        self.red(WIF, DAN - 2 * 86400, "gotov", n=4100)
        con = pisi.connect(self.p["zapis_db"])
        con.execute("INSERT INTO census VALUES ('solana', ?, ?, ?)", (WIF, 4000, DAN - 86400))
        con.commit()
        con.close()
        self.assertEqual(popis.objavi_iz_knjige(DAN, self.p, self.lines.append, self.skup), 0)
        self.assertEqual(self.census(), {WIF: (4000, DAN - 86400)})

    def test_locked_zapis_is_retried(self):
        self.red(WIF, DAN - 86400, "gotov", n=4100)
        real = popis._zapis_con
        with mock.patch.object(popis, "_zapis_con", mock.Mock(side_effect=sqlite3.OperationalError("locked"))):
            self.assertEqual(popis.objavi_iz_knjige(DAN, self.p, self.lines.append, self.skup), 0)
        self.assertIn("sljedeći prolaz pokušava ponovno", self.lines[-1])
        self.assertEqual(self.census(), {})
        self.assertIs(popis._zapis_con, real)
        self.assertEqual(popis.objavi_iz_knjige(DAN, self.p, self.lines.append, self.skup), 1)
        self.assertEqual(self.census(), {WIF: (4100, DAN - 86400)})


class BezAdresa(Base):
    CFG = {"ukljuceno": True, "objavi": True}

    def test_no_owner_address_in_lines_or_tables(self):
        vl = [mint("Kupac" + "".join("abcdefghij"[int(z)] for z in f"{i:04d}")) for i in range(1500)]
        self.assertEqual(len(set(vl)), 1500)
        self.assertTrue(all(B58.fullmatch(v) for v in vl))
        self.skup = [{"mint": TROLL, "symbol": "TROLL"}]
        self.zapis({TROLL: (1500, "jup")})
        ch = Lanac({TROLL: [vl[:1000], vl[1000:]]}, sat=self.sat)
        self.assertEqual(self.go(ch), 0)
        self.assertEqual(self.knjiga()[0][1], 1500)
        popis.stanje(now=int(self.sat()), paths=self.p, log=self.lines.append)
        for ln in self.lines:
            self.assertEqual(B58.findall(ln), [], ln)
        for path in (self.p["holderi_db"], self.p["zapis_db"]):
            con = sqlite3.connect(path)
            for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                for row in con.execute(f"SELECT * FROM {t}"):
                    for v in row:
                        for hit in B58.findall(str(v)):
                            self.assertIn(hit, (TROLL, WIF))      # mints only
            con.close()


class Stanje(Base):
    def test_prints_the_ledger_without_network(self):
        ch = self.lanac()
        self.go(ch)
        k = len(ch.zahtjevi)
        out = []
        self.assertEqual(popis.stanje(now=int(self.sat()), paths=self.p, log=out.append), 0)
        self.assertEqual(len(ch.zahtjevi), k)
        self.assertIn("brojanje uključeno, objava isključena", out[0])
        troll = [ln for ln in out if "TROLL" in ln][0]
        self.assertIn("naše 2400, zapis 2500 (jup), omjer 0.96x, gotov, 4 str., 40 kr.", troll)
        self.assertIn("noćas 100 kr., 7 dana 100 kr., pokušaja ukupno 2", out[-1])

    def test_empty_ledger(self):
        out = []
        self.assertEqual(popis.stanje(now=NOW, paths=self.p, log=out.append), 0)
        self.assertIn("knjiga je prazna", out[-1])
        self.assertFalse(os.path.exists(self.p["holderi_db"]))


class Pokretanje(unittest.TestCase):
    def test_subcommands(self):
        with mock.patch.object(popis, "prolaz", mock.Mock(return_value=7)) as pr:
            self.assertEqual(run_holderi.main(["popis"]), 7)
        self.assertEqual(pr.call_count, 1)
        self.assertEqual(set(pr.call_args.kwargs), {"log"})
        with mock.patch.object(popis, "stanje", mock.Mock(return_value=0)) as st:
            self.assertEqual(run_holderi.main(["popis-stanje"]), 0)
        self.assertEqual(st.call_count, 1)

    def test_module_only(self):
        with open(os.path.join(ROOT, "holderi", "popis.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("if __name__", src)
        self.assertNotIn("sys.path", src)

    def test_config_files_parse_and_keep_values(self):
        with open(os.path.join(ROOT, "holderi", "config.json"), encoding="utf-8") as f:
            c = json.load(f)
        self.assertEqual(c["helius_credits_day"], 60000)
        self.assertIs(c["listing_real"], False)
        # 21.12. (owner: "Ukljuci"): the count is on (measured only, under its night and week caps); publication
        # stays OFF, so no page changes
        self.assertIs(c["popis"]["ukljuceno"], True)
        self.assertIs(c["popis"]["objavi"], True)   # 22.12.: the owner saw both numbers and approved
        self.assertEqual((c["popis"]["slaganje_x"], c["popis"]["slaganje_x_ostalo"]), (1.5, 5.0))
        got = popis.config()
        self.assertEqual((got["ukljuceno"], got["objavi"], got["kredita_noc"], got["kredita_tjedan"],
                          got["stranica_token_max"], got["rps"]), (True, True, 12000, 24000, 300, 2.0))
        from holderi import run as hrun
        self.assertEqual(hrun.config()["helius_credits_day"], 60000)       # the 10-minute pass reads the file as before
        with open(os.path.join(ROOT, "insajderi", "config.json"), encoding="utf-8") as f:
            i = json.load(f)
        self.assertEqual((i["helius_day"], i["helius_samo_noc"]), (16000, True))


if __name__ == "__main__":
    unittest.main()
