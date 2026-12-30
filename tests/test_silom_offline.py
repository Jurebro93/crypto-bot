"""Bets closed by force (28.12., silom/): the past, what is said of it, the daily job against a fake archive on this machine, and that nothing which trades reads it."""
import ast
import datetime as dt
import gzip
import http.server
import importlib
import importlib.util
import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
import silom  # noqa: E402
from ops import heavy  # noqa: E402
from silom import podaci as P, posao as J, povijest as V, s3  # noqa: E402

H, D = 3600, 86400
PROSINAC = 1796083200                          # 1 December 2026, 00:00 UTC
KLJUC = ("PROBNIKLJUC", "probna/tajna+1")
OKOLINA = dict(zip(s3.KLJUCEVI, KLJUC))
TIHO = lambda *a: None  # noqa: E731


def dan(d, h=0):
    """A moment of December 2026, UTC."""
    return PROSINAC + (d - 1) * D + h * H


def _cijene():
    """{hour: Bitcoin's price}, made up: the exchange's own prices may not stand in a public repository. Only the moves the page speaks of are the real ones: three hours and
    the three days around them; after them the price goes to 47,032, the one in the picture of the 20th."""
    sat, danu, out, p = {dan(3, 9): .949, dan(4, 22): .957, dan(5, 12): .95}, {3: .897 / .949, 4: .861 / .957, 5: .94 / .95}, {}, 59000.0
    for t in range(dan(3), dan(20), H):
        d = (t - PROSINAC) // D + 1
        p *= sat.get(t) or (danu[d] ** (1 / 23) if d in danu else (47032 / (59000 * .897 * .861 * .94)) ** (1 / 336))
        out[t] = p
    return out


CIJENE = _cijene()


def cijena(t):
    return CIJENE.get(t, 59000.0 if t < dan(3) else 47032.0)


def burza(body):
    """The exchange, asked for hourly candles."""
    r = body["req"]
    return [{"t": t * 1000, **dict.fromkeys("ohlc", cijena(t)), "v": 1} for t in range(r["startTime"] // 1000, r["endTime"] // 1000 + 1, H)] if r["coin"] == "BTC" else []


class Baza(unittest.TestCase):
    """The switch on, an empty folder, no keys and no network."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d, self.db = t.name, os.path.join(t.name, "silom.db")
        self.prekidac = os.path.join(self.d, "config.json")
        with open(self.prekidac, "w") as f:
            f.write('{"prikaz": true}')
        os.mkdir(os.path.join(self.d, "tmp"))
        for p in (mock.patch.dict(os.environ, {"SILOM_DB": self.db, "SILOM_CONFIG": self.prekidac}), mock.patch.object(heavy, "LOCK", os.path.join(self.d, "brava")),
                  mock.patch("makrosit.collect._json", side_effect=AssertionError("network")), mock.patch("ui.ekran.nacin", return_value="nitko"),
                  mock.patch.object(tempfile, "tempdir", os.path.join(self.d, "tmp"))):      # what the job downloads lands here, and must be gone afterwards
            p.start()
            self.addCleanup(p.stop)
        for k in s3.KLJUCEVI:
            os.environ.pop(k, None)

    def q(self, sql, *a):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()


# ---------- the past ------------------------------------------------------------------------------------------------------

class Povijest(unittest.TestCase):
    """pocetak.json.gz against numbers counted by others: the coordinator's recount, the archive's own card, the plan."""

    @classmethod
    def setUpClass(cls):
        cls.con = sqlite3.connect(":memory:")
        cls.addClassCleanup(cls.con.close)
        cls.con.executescript(P.SCHEMA)
        sati, puca = P.pocetak()
        cls.con.executemany("INSERT INTO sila_h VALUES (?,?,?,?,?,?,?,?)", sati)
        cls.con.executemany("INSERT INTO puca_d VALUES (?,?,?,?,?,?,?,?,?)", puca)
        cls.con.row_factory = sqlite3.Row

    def q(self, sql, *a):
        return self.con.execute(sql, a).fetchall()

    def zbroj(self, coin, od):
        r = self.q("SELECT SUM(rast) r, SUM(pad) p FROM sila_h WHERE coin=? AND sat>=? AND sat<?", coin, od, od + D)[0]
        return round(r["r"] / 1e6), round(r["p"] / 1e6)

    def test_the_days(self):
        self.assertEqual({d: self.zbroj("BTC", dan(d)) for d in (1, 3, 4, 5)}, {1: (9, 31), 3: (491, 89), 4: (570, 65), 5: (173, 94)})
        # without the exchange's other venues, which trade shares, gold and oil (with them: 13, 604, 877 and 257 on a rise)
        self.assertEqual([self.zbroj(P.SVE, dan(d))[0] for d in (1, 3, 4, 5)], [11, 598, 854, 251])
        self.assertAlmostEqual(sum(self.zbroj(P.SVE, dan(1) - 417 * D)) / 1000, 7.16, 1)         # 10 October 2025, as the archive's own page counts it

    def test_the_hours(self):
        x = {}
        for d, h in ((3, 9), (4, 22), (5, 12)):
            r = self.q("SELECT * FROM sila_h WHERE coin='BTC' AND sat=?", dan(d, h))[0]
            x[d] = round((r["rast"] + r["pad"]) / 1e6), round(P.udio(r), 1)
        self.assertEqual(x, {3: (262, 14.4), 4: (213, 12.8), 5: (23, 3.6)})
        sati = self.q("SELECT * FROM sila_h WHERE coin='BTC' AND sat>=? AND sat<?", dan(1), dan(21))
        self.assertEqual((len(sati), round(statistics.median(P.udio(r) for r in sati), 1)), (480, .4))

    def test_the_break_prices(self):
        red = [dict(r) for r in self.q("SELECT * FROM puca_d WHERE coin='BTC' AND dan='2026-12-20' ORDER BY korak")]
        self.assertEqual({round(r["px"]) for r in red}, {47032})
        self.assertEqual([round(P.do({"koraci": red}, k)[0] / 1e6) for k in (-5, 5, -10, 10)], [58, 69, 99, 118])
        self.assertEqual(len(self.q("SELECT DISTINCT dan FROM puca_d")), 16)

    def test_it_is_whole_and_holds_no_account(self):
        self.assertEqual([r[0] for r in self.q("SELECT COUNT(DISTINCT sat / 86400) FROM sila_h WHERE coin='sve'")], [(PROSINAC + 20 * D) // D - 1753660800 // D])   # every day since 28 July 2025
        coini = {r[0] for r in self.q("SELECT DISTINCT coin FROM sila_h")}
        self.assertEqual((len(coini), {"BTC", "ETH", "SOL", "HYPE", P.SVE} - coini, [c for c in coini if ":" in c]), (31, set(), []))          # Bitcoin, the 29 projects of 28 December and all together
        self.assertEqual(self.q("SELECT 1 FROM sila_h WHERE rast < 0 OR pad < 0 OR rast + pad > promet"), [])
        self.assertEqual(self.q("SELECT 1 FROM puca_d WHERE korak NOT BETWEEN -15 AND 14 OR (korak < 0 AND pad > 0) OR (korak >= 0 AND rast > 0) OR naj > rast + pad"), [])
        with gzip.open(P.POCETAK, "rt", encoding="utf-8") as f:
            t = f.read()
        self.assertNotRegex(t, r"0x|[0-9a-fA-F]{32}")
        self.assertLess(os.path.getsize(P.POCETAK), 1.5e6)
        self.assertEqual({k for x in json.loads(t)["sati"].values() for k in x}, {"od", "rast", "pad", "zatv", "racuna", "promet"})       # the repository is public: no price of the exchange in it
        self.assertEqual(self.q("SELECT 1 FROM sila_h WHERE px IS NOT NULL"), [])
        for x in ("Data: Hydromancer Reservoir (reservoir.hydromancer.xyz), CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"):       # what the licence asks of a copy: who, which licence, what we changed
            self.assertIn(x, json.loads(t)["opis"])

    def test_what_stands_out_is_the_drawing_the_owner_saw(self):
        sati = [dict(r, px=cijena(r["sat"])) for r in self.q("SELECT * FROM sila_h WHERE coin='BTC' AND sat>=? AND sat<? ORDER BY sat", dan(-9), dan(21))]
        v = P.slozi(sati)
        for ispred in (0, H):                      # the reader's clock moves the window, not the story
            w = P.prozor(v, ispred)
            self.assertEqual((w["sati"][0]["sat"], len(w["sati"])), (dan(3) - ispred, 72))
            self.assertEqual((w["vrh"]["sat"], [r["sat"] for r in w["par"]]), (dan(3, 9), [dan(3, 9), dan(5, 12)]))
        self.assertEqual((len(v["dani"]), v["dani"][-1]["dan"], round(v["obican"], 1), round(v["obican_dan"] / 1e6)), (30, "2026-12-20", .2, 60))
        self.assertEqual({x["dan"][8:]: round(100 * x["pomak"], 1) for x in v["dani"] if x["dan"] in ("2026-12-03", "2026-12-04")}, {"03": -10.3, "04": -13.9})     # close to close, UTC


class Izrada(Baza):
    """povijest.py, which made that file: here from a made-up copy, without the network."""

    def napravi(self, od, do, svijece, zatv, slika):
        """What the new file holds (sadrzaj) and which files were asked for."""
        trazeno, out = [], os.path.join(self.d, "novi.json.gz")

        class Kopija:
            def popis(self, mapa):
                return {"liquidations": [f"liquidations/liquidations_2026-{m}.parquet" for m in (10, 11, 12)],
                        "snapshots": ["snapshots/account_values_2026-12-20.parquet", "snapshots/positions_2026-12-20.parquet", "snapshots/positions_2026-01-01.parquet"]}[mapa]

            def skini(self, ime, kamo):
                trazeno.append(ime)
                return 1
        V.napravi(od, do, out, Kopija(), lambda b: svijece, lambda vrsta, put: zatv if vrsta == "zatvoreno" else slika, lambda s: None, TIHO)
        return self.sadrzaj(out), trazeno

    def sadrzaj(self, f):
        """{(coin, hour): numbers}, {day: steps}."""
        (sati, puca), slike = P.pocetak(f), {}
        for d, *r in puca:
            slike.setdefault(d, []).append(tuple(r))
        return {(c, t): x for t, c, *x in sati}, slike

    def test_a_month_read_again_replaces_that_month_only(self):
        svijece = [{"t": dan(2, 9) * 1000, "o": 100, "h": 120, "l": 80, "c": 110.1234567, "v": 2}]
        (sati, slike), trazeno = self.napravi("2026-12", "2026-12", svijece, [[dan(d, 9), c, 1e6 * d, 2e6, 3, 2] for d in (1, 2) for c in ("BTC", P.SVE)], [["BTC", 47032.123456, -1, 58.4, 0.0, 2, 0, 40.0]])
        self.assertEqual(trazeno, ["liquidations/liquidations_2026-12.parquet", "snapshots/positions_2026-12-20.parquet"])
        self.assertEqual(sati["BTC", dan(2, 9)], [2000000, 2000000, 3, 2, 205.1, None])         # nobody's prices go into a public repository
        self.assertEqual(sati["ETH", dan(2, 9)], [0, 0, 0, 0, 205.1, None])
        self.assertEqual(slike.pop("2026-12-20"), [("BTC", 47032.12, -1, 58, 0, 2, 0, 40)])
        stari, stare_slike = self.sadrzaj(P.POCETAK)
        self.assertGreater(stari["BTC", dan(3, 9)][0], 0)
        self.assertEqual(sati["BTC", dan(3, 9)], [0, 0, 0, 0] + stari["BTC", dan(3, 9)][4:])    # not in the new month; an hour whose candle the exchange no longer gives keeps it
        self.assertEqual({k: x for k, x in sati.items() if k[1] < PROSINAC}, {k: x for k, x in stari.items() if k[1] < PROSINAC})
        self.assertEqual(slike, {d: x for d, x in stare_slike.items() if d != "2026-12-20"})

    def test_nothing_new_gives_the_same_file(self):
        self.napravi("2027-01", "2027-02", [{"t": (PROSINAC + 40 * D) * 1000, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}], [], [])
        with gzip.open(P.POCETAK) as a, gzip.open(os.path.join(self.d, "novi.json.gz")) as b:
            self.assertTrue(a.read() == b.read())


class Prica(unittest.TestCase):
    """What is said, on small made-up hours."""

    def sati(self, promjene, n=96):
        """n quiet hours at 100 $ with 1,000 $ traded; promjene: {hour: (move, $ closed on a rise)}."""
        px, out = 100.0, []
        for i in range(n):
            m, f = promjene.get(i, (0, 0))
            px *= 1 + m
            out.append({"sat": PROSINAC + i * H, "rast": f, "pad": 0, "racuna": 1, "zatv": 1, "promet": 1000.0, "px": px})
        return out

    def test_two_equal_falls_only_when_they_are(self):
        def par(p):
            x = P.prozor(P.slozi(self.sati(p)))["par"]
            return x and [(r["sat"] - PROSINAC) // H for r in x]
        self.assertEqual(par({30: (-.05, 150), 50: (-.048, 30)}), [30, 50])
        self.assertEqual(par({30: (-.05, 0), 50: (-.048, 150)}), [30, 50])                     # always in the order of time
        self.assertEqual(par({30: (-.03, 150), 40: (-.03, 20), 50: (-.05, 20), 60: (-.052, 100)}), [50, 60])      # the larger falls speak
        for ne in ({30: (-.05, 150), 50: (-.03, 30)}, {30: (-.05, 60), 50: (-.05, 30)}, {30: (-.015, 150), 50: (-.015, 30)}, {30: (.05, 150), 50: (.05, 30)}, {30: (-.05, 40), 50: (-.05, 0)}):
            self.assertIsNone(par(ne), ne)

    def test_hours_whose_trading_nobody_knows(self):
        s = self.sati({30: (-.05, 150)})
        for r in s:
            r["promet"] = r["px"] = None
        self.assertEqual(P.slozi(s), {})
        s = self.sati({30: (-.05, 150), 40: (0, 200)})
        s[40]["promet"] = None
        v = P.slozi(s)
        self.assertEqual((P.prozor(v)["vrh"]["sat"], P.slozi([])), (PROSINAC + 30 * H, {}))     # a share is never made up
        self.assertEqual((v["dani"][1]["rast"], round(v["dani"][1]["udio"], 6), v["dani"][0]["udio"]), (350, round(100 * 150 / 23000, 6), 0))         # nor a day's

    def test_three_days_in_a_row_are_three_whole_days(self):
        s = self.sati({30: (0, 500), 80: (0, 900), 150: (0, 300)}, 192)                        # eight days, the largest hour on the fourth
        self.assertEqual(P.slozi(s)["prvi"], PROSINAC // D + 1)
        v = P.slozi([r for r in s if not 48 <= (r["sat"] - PROSINAC) // H < 72])               # the third day never came
        self.assertEqual((v["prvi"], len(P.prozor(v)["sati"])), (PROSINAC // D + 3, 72))
        self.assertEqual(len(P.prozor(P.slozi(s[:30]))["sati"]), 30)                           # the very beginning

    def test_a_move_over_a_hole_is_not_the_move_of_one_hour_or_day(self):
        s = self.sati({30: (-.05, 150), 50: (-.05, 30), 100: (-.03, 0)}, 120)
        s[49]["px"] = s[49]["promet"] = None                                                   # an hour without a candle: nobody knows how much of the fall was the next hour's
        v = P.slozi([r for r in s if (r["sat"] - PROSINAC) // H // 24 != 3], 100.0)             # and the fourth day is missing
        self.assertEqual([(r["sat"] - PROSINAC) // H for r in v["sati"] if r["pomak"] is None], [49, 50, 96])
        self.assertEqual([x["pomak"] and round(x["pomak"], 3) for x in v["dani"]], [0, -.05, -.05, None])
        self.assertIsNone(P.prozor(v)["par"])

    def test_the_first_move_knows_the_price_before(self):
        s = self.sati({})
        self.assertIsNone(P.slozi(s)["sati"][0]["pomak"])
        v = P.slozi(s, 80.0)
        self.assertAlmostEqual(v["sati"][0]["pomak"], .25)
        self.assertAlmostEqual(v["dani"][0]["pomak"], .25)


# ---------- the reader ------------------------------------------------------------------------------------------------------

class Citanje(Baza):
    def test_it_never_raises(self):
        self.assertEqual(P.citaj(), {})                                            # no file
        for sadrzaj in (b"", b"this is not a database at all" * 99):
            with open(self.db, "wb") as f:
                f.write(sadrzaj)
            self.assertEqual(P.citaj(), {})
        os.remove(self.db)
        con = sqlite3.connect(self.db)
        con.executescript(P.SCHEMA)
        con.close()
        self.assertEqual(P.citaj(), {})                                            # tables without a row

    def test_one_read_until_the_file_changes_and_nothing_while_it_is_off(self):
        J.prolaz(dan(28, 9), log=TIHO, pitaj=burza, spavaj=TIHO)
        n, pravi = [], sqlite3.connect
        with mock.patch.object(P.sqlite3, "connect", side_effect=lambda *a, **k: n.append(a[0]) or pravi(*a, **k)):
            v = P.citaj()
            self.assertIs(P.citaj(), v)
        self.assertEqual([x.endswith("?mode=ro") for x in n], [True])
        self.assertEqual((len(v["sati"]), v["slika"]["dan"], len(v["slika"]["koraci"])), (720, "2026-12-20", 30))
        con = sqlite3.connect(self.db)
        con.execute("UPDATE sila_h SET rast=rast+1 WHERE coin='BTC'")
        con.commit()
        con.close()
        with mock.patch.object(P.sqlite3, "connect", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(P.citaj(), {})
        self.assertGreater(P.citaj()["dani"][0]["rast"], v["dani"][0]["rast"])      # the failed read was not kept
        with open(self.prekidac, "w") as f:
            f.write('{"prikaz": false}')
        self.assertEqual(P.citaj(), {})

    def test_only_a_real_true_turns_it_on(self):
        for s, da in (('{"prikaz": true}', True), ('{"prikaz": "true"}', False), ('{"prikaz": 1}', False), ("{}", False), ("[]", False), ("{", False)):
            with open(self.prekidac, "w") as f:
                f.write(s)
            self.assertIs(silom.prikaz(), da, s)
        os.remove(self.prekidac)
        self.assertFalse(silom.prikaz())
        with mock.patch.dict(os.environ):
            del os.environ["SILOM_CONFIG"]
            self.assertTrue(silom.prikaz())                                        # as shipped since 29.12. (vlasnik: "Pokaži")


# ---------- the archive -------------------------------------------------------------------------------------------------------

class Arhiva:
    """A folder of files behind the archive's address: {name: bytes}. It answers only a signed request that says who pays."""

    def __init__(self):
        self.datoteke, self.zahtjevi, self.reze, vanjska = {}, [], set(), self

        class P_(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                u, z = urllib.parse.urlsplit(self.path), {k.lower(): v for k, v in self.headers.items()}
                vanjska.zahtjevi.append(urllib.parse.unquote(self.path))
                kada = dt.datetime.strptime(z.get("x-amz-date", "20000101T000000Z"), "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc)
                treba = s3.potpis(f"http://{z['host']}{self.path}", {"x-amz-request-payer": "requester"}, KLJUC, kada)
                q, ime, kod, t = urllib.parse.parse_qs(u.query), urllib.parse.unquote(u.path)[1:], 200, b""
                if z.get("x-amz-request-payer") != "requester" or z.get("authorization") != treba["authorization"]:
                    kod = 403
                elif q:
                    t = ("<ListBucketResult>" + "".join(f"<Contents><Key>{x}</Key><Size>1</Size></Contents>" for x in vanjska.datoteke if x.startswith(q["prefix"][0])) + "</ListBucketResult>").encode()
                elif ime in vanjska.datoteke:
                    t = vanjska.datoteke[ime]
                else:
                    kod = 404
                self.send_response(kod)
                self.send_header("Content-Length", str(len(t) + 100 * (ime in vanjska.reze)))
                self.end_headers()
                try:
                    self.wfile.write(t)
                except OSError:                    # the reader left when it saw the size
                    pass

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), P_)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.citac = s3.Citac(KLJUC, f"http://127.0.0.1:{self.srv.server_port}")

    def kraj(self):
        self.srv.shutdown()
        self.srv.server_close()


class Potpis(Baza):
    def test_amazon_s_own_examples(self):
        """The three signed GET requests its documentation prints with their signatures (Signature Version 4, examples for S3)."""
        k, t, b = ("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"), dt.datetime(2013, 5, 24, tzinfo=dt.timezone.utc), "https://examplebucket.s3.amazonaws.com"
        for url, z, s in ((f"{b}/test.txt", {"Range": "bytes=0-9"}, "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"),
                          (f"{b}/?lifecycle", {}, "fea454ca298b7da1c68078a5d1bdbfbbe0d65c699e0f91ac7a200a0136783543"),
                          (f"{b}/?max-keys=2&prefix=J", {}, "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7")):
            self.assertTrue(s3.potpis(url, z, k, t, "us-east-1")["authorization"].endswith("Signature=" + s), url)

    def test_both_keys_or_none(self):
        self.assertIsNone(s3.kljucevi())
        for o, ima in (({s3.KLJUCEVI[0]: "a"}, None), ({s3.KLJUCEVI[0]: "a", s3.KLJUCEVI[1]: " "}, None), ({s3.KLJUCEVI[0]: "a\nb", s3.KLJUCEVI[1]: "c"}, None), (OKOLINA, KLJUC)):
            with mock.patch.dict(os.environ, o):
                self.assertEqual(s3.kljucevi(), ima)

    def test_whole_files_only(self):
        a = Arhiva()
        self.addCleanup(a.kraj)
        a.datoteke = {"x/date=2026-12-21/fills.parquet": b"p" * 3000000}
        put = os.path.join(self.d, "f")
        self.assertEqual((a.citac.skini("x/date=2026-12-21/fills.parquet", put), os.path.getsize(put)), (3000000, 3000000))
        self.assertEqual((a.citac.popis("x/date=2026-12-21/"), a.citac.popis("y/")), (["x/date=2026-12-21/fills.parquet"], []))
        with self.assertRaises(urllib.error.HTTPError) as e:
            a.citac.skini("nema", put)
        self.assertEqual(e.exception.code, 404)
        a.reze.add("x/date=2026-12-21/fills.parquet")
        self.assertRaises((OSError, ValueError), a.citac.skini, "x/date=2026-12-21/fills.parquet", put)
        a.reze.clear()
        with mock.patch.object(s3, "NAJVISE", 1000):
            self.assertRaises(ValueError, a.citac.skini, "x/date=2026-12-21/fills.parquet", put)            # the reader pays: nothing far larger than expected
        with self.assertRaises(urllib.error.HTTPError) as e:
            s3.Citac(("PROBNIKLJUC", "kriva"), a.citac.adresa).popis("x/")
        self.assertEqual(e.exception.code, 403)


# ---------- the job ------------------------------------------------------------------------------------------------------------

def zatvaranja(d, h=24):
    """What citaj.py gives for a day: Bitcoin at 9 o'clock, all coins in every hour."""
    return [[dan(d, i), P.SVE, 1000.0, 500.0, 4, 3] for i in range(h)] + [[dan(d, 9), "BTC", 700.0, 0.0, 2, 2]]


class Posao(Baza):
    """The whole look: the archive answers over the network of this machine, its files hold the rows as JSON in place of Parquet."""

    def setUp(self):
        super().setUp()
        self.a = Arhiva()
        self.addCleanup(self.a.kraj)
        self.pitano, self.odmor, self.red = [], [], []
        self.sada = dan(22, 13)
        J.prolaz(dan(21, 9), log=TIHO, pitaj=burza, spavaj=TIHO)                          # the past and its prices are in

    def ima(self, d, h=24, slika=True):
        f = f"{J.MAPA}fills/perp/liquidations/date={P.dan_od(dan(d))}/fills.parquet"
        self.a.datoteke[f] = json.dumps(zatvaranja(d, h)).encode()
        if slika:
            self.a.datoteke[f"{J.MAPA}snapshots/perp/date={P.dan_od(dan(d))}/923_{dan(d)}123.parquet"] = json.dumps([["BTC", 45000.0, -1, 10.0, 0.0, 2, 0, 9.0], ["BTC", 45000.0, 0, 0.0, 5.0, 0, 1, 5.0]]).encode()
        return f

    def pitaj(self, body):
        r = body["req"]
        self.pitano.append((r["coin"], r["startTime"] // 1000))
        return [{"t": t * 1000, "o": "100", "h": "120", "l": "80", "c": "110", "v": "2"} for t in range(r["startTime"] // 1000, r["endTime"] // 1000 + 1, H)]

    def look(self, now=None, **k):
        def zbroji(vrsta, put):
            with open(put, encoding="utf-8") as f:
                return json.load(f)
        with mock.patch.dict(os.environ, OKOLINA):
            return J.prolaz(now or self.sada, log=self.red.append, **{"arhiva": self.a.citac, "pitaj": self.pitaj, "spavaj": self.odmor.append, "zbroji": zbroji, **k})

    def dana(self):
        return [r[0] for r in self.q("SELECT DISTINCT date(sat, 'unixepoch') FROM sila_h WHERE coin='sve' AND sat>=? ORDER BY 1", dan(21))]

    def test_a_day(self):
        self.ima(21)
        self.a.datoteke[f"{J.MAPA}snapshots/perp/date=2026-12-21/922_{dan(21) - 60}123.parquet"] = json.dumps([["BTC", 44000.0, -1, 99.0, 0.0, 9, 0, 99.0]]).encode()        # two pictures of one day: the later one counts
        self.assertTrue(self.look())
        self.assertEqual(self.q("SELECT rast, pad, zatv, racuna, promet, px FROM sila_h WHERE coin='BTC' AND sat IN (?,?) ORDER BY sat", dan(21, 8), dan(21, 9)),
                         [(0, 0, 0, 0, 205, 110), (700, 0, 2, 2, 205, 110)])               # an hour without a closing is a zero, not a hole
        self.assertEqual(self.q("SELECT COUNT(*), SUM(rast), COUNT(promet) FROM sila_h WHERE coin='sve' AND sat>=?", dan(21)), [(24, 24000, 0)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM sila_h WHERE sat>=?", dan(21)), [(24 * (len(P.COINI) + 1),)])
        self.assertEqual(self.q("SELECT korak, rast, pad, n_rast, n_pad, naj FROM puca_d WHERE dan='2026-12-21' ORDER BY korak"), [(-1, 10, 0, 2, 0, 9), (0, 0, 5, 0, 1, 5)])
        self.assertEqual([c for c, _t in self.pitano], list(P.COINI))
        self.assertEqual((set(self.odmor), len(self.odmor)), ({J.PACE_S}, len(P.COINI) - 1))
        self.assertLess(60 / J.PACE_S * 21, 300)                                          # weight a minute (20 a request and one per 60 candles) of the 1,200 allowed
        self.assertEqual(os.listdir(os.path.join(self.d, "tmp")), [])                      # the files with the accounts are gone
        self.assertEqual(P.citaj()["slika"]["dan"], "2026-12-21")
        self.assertEqual(self.q("SELECT bajtova > 0, greska FROM prolaz WHERE dan='2026-12-21'"), [(1, None)])
        self.assertNotRegex(" ".join(self.red), "|".join(re.escape(x) for x in KLJUC))
        n = len(self.a.zahtjevi)
        self.look(self.sada + 3 * H)
        self.assertEqual([z for z in self.a.zahtjevi[n:] if "2026-12-21" in z], [])        # a day that is in is not asked for again
        self.assertEqual(len(self.pitano), len(P.COINI))

    def test_when_nothing_is_asked(self):
        self.ima(21)
        self.assertTrue(self.look(dan(22, 11)))                                           # before noon UTC the day is not there yet
        self.assertTrue(J.prolaz(self.sada, log=self.red.append, pitaj=self.pitaj))       # without the keys, and it says so
        self.assertIn("bez ključeva", self.red[-1])
        with open(self.prekidac, "w") as f:
            f.write('{"prikaz": false}')
        os.remove(self.db)
        self.assertTrue(self.look())                                                      # off, also when started by hand
        self.assertEqual((self.a.zahtjevi, self.pitano, os.path.exists(self.db)), ([], [], False))

    def test_a_day_that_is_not_there_yet_comes_later(self):
        self.assertTrue(self.look())                                                      # not a failure
        self.assertEqual((self.dana(), self.pitano), ([], []))
        self.assertEqual(self.q("SELECT greska FROM prolaz WHERE dan='2026-12-21'"), [("HTTP 404",)])
        self.ima(21)
        self.assertTrue(self.look(self.sada + 3 * H))
        self.assertEqual((self.dana(), self.q("SELECT greska FROM prolaz WHERE dan='2026-12-21'")), (["2026-12-21"], [(None,)]))

    def test_half_an_answer_changes_nothing(self):
        f = self.ima(21)

        def nema(body):
            raise urllib.error.URLError("down")

        def bez(*sati):          # the exchange without these hours of the 21st
            return dict(pitaj=lambda b: [x for x in self.pitaj(b) if (x["t"] // 1000 - dan(21)) // H not in sati])
        krivo = json.dumps(zatvaranja(20)).encode()
        for ime, uredi in (("the exchange is silent", dict(pitaj=nema)), ("it answers nothing", dict(pitaj=lambda b: [])), ("it answers for half of the day", bez(*range(12, 48))),
                           ("it stops an hour before midnight", bez(*range(23, 48))), ("it has five holes", bez(4, 5, 6, 7, 8)),
                           ("the file is cut", dict(rez=True)), ("the file is of another day", dict(tijelo=krivo)),
                           ("the file is empty", dict(tijelo=b"[]")), ("a day of five hours", dict(tijelo=json.dumps(zatvaranja(21, 5)).encode())), ("it cannot be read", dict(tijelo=b"{")),
                           ("it ends at noon", dict(tijelo=json.dumps(zatvaranja(21, 12)).encode())), ("it ends at 18 h", dict(tijelo=json.dumps(zatvaranja(21, 18)).encode()))):
            with self.subTest(ime):
                self.ima(21)
                self.pitano.clear()
                losa = "pitaj" not in uredi
                self.a.datoteke[f] = uredi.pop("tijelo", self.a.datoteke[f])
                self.a.reze = {f} if uredi.pop("rez", None) else set()
                self.assertFalse(self.look(**uredi))
                if losa:
                    self.assertEqual(self.pitano, [])                                     # the exchange is not asked for a day whose file is no good
                self.assertEqual((self.dana(), os.listdir(os.path.join(self.d, "tmp"))), ([], []))
                self.assertTrue(self.q("SELECT greska FROM prolaz WHERE dan='2026-12-21'")[0][0])
                self.assertEqual(P.citaj()["dani"][-1]["dan"], "2026-12-20")              # the page goes on with what it has
        self.a.reze = set()
        self.ima(21)
        self.assertTrue(self.look(**bez(4)))                                              # an hour the exchange itself has no candle for is a hole, not a cut answer
        self.assertEqual((self.dana(), self.q("SELECT COUNT(*) FROM sila_h WHERE coin='BTC' AND sat>=?", dan(21))), (["2026-12-21"], [(23,)]))

    def test_a_busy_exchange_and_a_coin_it_does_not_know(self):
        self.ima(21)
        puta = {}

        def pitaj(b):
            c = b["req"]["coin"]
            puta[c] = puta.get(c, 0) + 1
            if c == "HYPE" and puta[c] < 3:
                raise urllib.error.HTTPError("x", 429, "", {}, None)
            if c == "PUMP":
                raise urllib.error.HTTPError("x", 500, "", {}, None)
            return self.pitaj(b)
        self.assertTrue(self.look(pitaj=pitaj))
        self.assertEqual((puta["HYPE"], puta["PUMP"], self.odmor.count(J.ODMOR_S)), (3, 4, 2 + 3))
        self.assertEqual(self.q("SELECT coin, COUNT(promet) FROM sila_h WHERE sat>=? AND coin IN ('BTC','HYPE','PUMP') GROUP BY 1", dan(21)), [("BTC", 24), ("HYPE", 24)])
        self.a.datoteke.clear()
        self.ima(22)

        def nikad(b):
            raise urllib.error.HTTPError("x", 429, "", {}, None)
        self.assertFalse(self.look(dan(23, 13), pitaj=nikad))
        self.assertEqual(self.dana(), ["2026-12-21"])

    def test_every_day_of_the_past_would_be_taken_as_whole(self):
        """The rule that refuses half a day, tried on the 511 days we have: the quietest of them had closings in 15 hours."""
        dani, sv = {}, {(P.COIN, t): (1, 1) for t in range(dan(-512), dan(21), H)}
        for t, c, *x in self.q("SELECT sat, coin, rast, pad, zatv, racuna FROM sila_h WHERE coin='sve' AND zatv>0 AND sat<?", dan(21)):
            dani.setdefault(t // D, []).append([t, c, *x])
        for d, zatv in dani.items():
            J.cijeli(d, zatv)                                                             # raises for half a day
            self.assertEqual(len(J.sati_dana(d, zatv, sv)), 48)
        self.assertEqual(len(dani), 511)

    def test_a_picture_that_never_comes(self):
        self.ima(21, slika=False)
        self.assertTrue(self.look())
        self.assertEqual((self.dana(), self.q("SELECT greska FROM prolaz WHERE dan='2026-12-21'")), (["2026-12-21"], [("nema slike otvorenih oklada",)]))
        self.assertEqual(P.citaj()["slika"]["dan"], "2026-12-20")
        trazi = f"/?list-type=2&prefix={J.MAPA}snapshots/perp/date=2026-12-21/"
        n = len([z for z in self.a.zahtjevi if z == trazi])
        for d in range(23, 28):
            self.ima(d - 1)
            self.look(dan(d, 13))
        self.assertEqual(len([z for z in self.a.zahtjevi if z == trazi]) - n, J.SLIKA_D - 1)       # asked again for a few days, then let go
        self.assertEqual(self.dana()[-1], "2026-12-26")

    def test_a_gap_fills_from_the_newest_day(self):
        for d in range(21, 30):
            self.ima(d)
        self.assertTrue(self.look(dan(30, 13)))
        self.assertEqual(self.dana(), [f"2026-12-{d}" for d in range(25, 30)])
        self.assertEqual({t for _c, t in self.pitano}, {dan(25)})                          # one request a coin for all of them
        self.look(dan(30, 16))
        self.assertEqual(self.dana(), [f"2026-12-{d}" for d in range(21, 30)])
        sada = dan(30, 13) + 400 * D
        con = sqlite3.connect(self.db)
        with mock.patch.object(J, "NAJVISE_DANA", 999):
            red = J.na_redu(con, sada)
        con.close()
        self.assertEqual((red[0], len(red)), (sada // D - 1, 207))                         # no further back than the exchange's candles
        self.assertTrue(red[-1] * D >= sada - J.SVIJECA * H > red[-1] * D - D)

    def test_two_errors_end_the_look(self):
        for d in range(21, 30):
            self.a.reze.add(self.ima(d))
        self.assertFalse(self.look(dan(30, 13)))
        self.assertEqual(len(self.a.zahtjevi), 2)
        self.a.zahtjevi.clear()
        self.assertFalse(self.look(dan(30, 16), arhiva=s3.Citac(("x", "y"), self.a.citac.adresa)))         # keys that do not open it
        self.assertEqual(self.q("SELECT greska FROM prolaz WHERE dan='2026-12-29'"), [("HTTP 403",)])

    def test_the_past_is_poured_in_once_and_replaces_nothing(self):
        os.remove(self.db)
        con = sqlite3.connect(self.db)
        con.executescript(P.SCHEMA)
        con.execute("INSERT INTO sila_h VALUES (?, 'BTC', 1, 1, 1, 1, 1, 1)", (dan(3, 9),))
        con.commit()
        J.pocni(con, TIHO)
        self.assertEqual(con.execute("SELECT rast FROM sila_h WHERE coin='BTC' AND sat=?", (dan(3, 9),)).fetchone(), (1,))
        with mock.patch.object(P, "pocetak", side_effect=AssertionError("again")):
            J.pocni(con, TIHO)
        con.close()

    def test_the_price_of_the_past_is_asked_for_once(self):
        """The file in the repository has none: the first look asks the exchange, without a key; one that is silent is asked again at the next look."""
        os.remove(self.db)
        trazeno, x = [], dan(20, 23)

        def pitaj(b):
            trazeno.append((b["req"]["coin"], b["req"]["startTime"] // 1000))
            return burza(b)

        def uredi(*sql):
            con = sqlite3.connect(self.db)
            with con:
                con.execute(*sql)
            con.close()
        self.assertTrue(J.prolaz(dan(21, 9), log=self.red.append, spavaj=self.odmor.append, pitaj=lambda b: []))
        self.assertIn("cijena Bitcoina još ne: burza nema svijeća", self.red[1])
        self.assertEqual(self.q("SELECT COUNT(px), COUNT(promet) > 4000 FROM sila_h WHERE coin='BTC'"), [(0, 1)])
        self.assertTrue(J.prolaz(dan(21, 10), log=self.red.append, spavaj=self.odmor.append, pitaj=pitaj))
        prvi, = self.q("SELECT MIN(sat) FROM sila_h WHERE coin='BTC' AND promet IS NOT NULL")[0]
        self.assertEqual((trazeno, self.odmor), ([("BTC", prvi)], []))                    # one request, of one coin
        self.assertEqual(self.q("SELECT px FROM sila_h WHERE coin='BTC' AND sat IN (?,?) ORDER BY sat", dan(3, 9), x), [(cijena(dan(3, 9)),), (cijena(x),)])
        self.assertEqual(self.q("SELECT coin FROM sila_h WHERE (px IS NULL) <> (coin<>'BTC' OR promet IS NULL)"), [])
        J.prolaz(dan(21, 11), log=TIHO, pitaj=pitaj)
        self.assertEqual(len(trazeno), 1)
        uredi("UPDATE sila_h SET px=1 WHERE coin='BTC' AND sat=?", (x,))
        uredi("UPDATE sila_h SET px=NULL WHERE coin='BTC' AND sat=?", (dan(3, 9),))
        J.prolaz(x + (J.SVIJECA + 1) * H, log=TIHO, pitaj=pitaj)
        self.assertEqual(len(trazeno), 1)                                                 # an hour the candles no longer reach is let go
        J.prolaz(dan(21, 11), log=TIHO, pitaj=pitaj)
        self.assertEqual(trazeno[1:], [("BTC", dan(3, 9))])
        self.assertEqual(self.q("SELECT px FROM sila_h WHERE coin='BTC' AND sat IN (?,?) ORDER BY sat", dan(3, 9), x), [(cijena(dan(3, 9)),), (1,)])       # what is stored stays

    def test_the_night_is_left_to_the_heavy_jobs(self):
        for noc, puta in ((True, 0), (False, 1)):
            with mock.patch.object(heavy, "night_now", return_value=noc), mock.patch.object(J, "prolaz", return_value=True) as m, mock.patch.object(os, "nice"):
                self.assertEqual(J.main(["prolaz"]), 0)
            self.assertEqual(m.call_count, puta)

    def test_the_child_never_sees_the_keys(self):
        ok = subprocess.CompletedProcess([], 0, stdout="[[1]]", stderr="")
        with mock.patch.dict(os.environ, OKOLINA), mock.patch.object(heavy, "run", return_value=ok) as m:
            self.assertEqual(J.zbroji("zatvoreno", "/x"), [[1]])
        self.assertFalse(set(s3.KLJUCEVI) & set(m.call_args.kwargs["env"]))
        self.assertIn("PATH", m.call_args.kwargs["env"])
        with mock.patch.object(heavy, "run", return_value=None):
            self.assertRaises(ValueError, J.zbroji, "zatvoreno", "/x")                    # the lock stayed busy
        with self.assertRaises(ValueError) as e:                                          # the real child, a file that is no Parquet (or no reader at all)
            J.zbroji("zatvoreno", self.prekidac)
        self.assertRegex(str(e.exception), r"čitanje nije uspjelo: \w+: .")


class Citac(unittest.TestCase):
    def test_what_the_child_may_use(self):
        """Memory, threads, no temporary file and no download; a made-up duckdb, so this runs without the real one."""
        citaj = importlib.import_module("silom.citaj")
        for dvaput in (False, True):
            con = mock.Mock()
            con.execute.return_value.fetchone.return_value, con.execute.return_value.fetchall.return_value = (dvaput,), [(1, "BTC")]
            duckdb = mock.Mock(connect=mock.Mock(return_value=con))
            with mock.patch.dict(sys.modules, {"duckdb": duckdb}):
                if dvaput:
                    self.assertRaisesRegex(ValueError, "dvaput", citaj.zbroji, "zatvoreno", "/x")
                else:
                    self.assertEqual(citaj.zbroji("zatvoreno", "/x"), [[1, "BTC"]])
            self.assertEqual(duckdb.connect.call_args.kwargs["config"], {"threads": 1, "memory_limit": "300MB", "temp_directory": "", "autoinstall_known_extensions": "false", "autoload_known_extensions": "false"})
            con.close.assert_called_once_with()


@unittest.skipUnless(importlib.util.find_spec("duckdb"), "duckdb is not installed here (PYTHONPATH to a folder with it runs these)")
class Parquet(Baza):
    """The two questions of citaj.py on small files made here, through the real child process."""
    A, B = "0x" + "a" * 40, "0x" + "b" * 40

    def datoteka(self, sql):
        import duckdb
        put = os.path.join(self.d, "x.parquet")
        duckdb.connect().execute(f"COPY ({sql}) TO '{put}' (FORMAT parquet)")
        return put

    def test_closings(self):
        t = "TIMESTAMPTZ '2026-12-21 09:10:00+00'"
        r = [("BTC", "hyperliquid", 100, 2, t, "Close Long", self.A, "t1", True), ("BTC", "hyperliquid", 100, 3, t, "Close Long", self.A, "t1", True),      # two pieces of one closing
             ("BTC", "hyperliquid", 100, 1, t, "Liquidated Cross Short", self.B, "t1", True), ("DOGE", "hyperliquid", 1, 40, t, "Close Short", self.B, "t2", True),
             ("BTC", "hyperliquid", 100, 9, t, "Close Long", self.B, "t3", False), ("xyz:GOLD", "xyz", 100, 7, t, "Close Long", self.A, "t4", True)]

        def sql(redci):
            return ("SELECT coin, dex, price::DECIMAL(20,10) price, size::DECIMAL(20,10) size, timestamp, direction, address, tx_hash, trade_id::UBIGINT trade_id, is_liquidation FROM (VALUES "
                    + ", ".join(f"('{c}', '{x}', {p}, {s}, {ts}, '{d}', '{a}', '{h}', {i}, {liq})" for i, (c, x, p, s, ts, d, a, h, liq) in redci)
                    + ") v(coin, dex, price, size, timestamp, direction, address, tx_hash, trade_id, is_liquidation)")
        self.assertEqual(J.zbroji("zatvoreno", self.datoteka(sql(enumerate(r)))), [[dan(21, 9), "BTC", 500.0, 100.0, 2, 2], [dan(21, 9), "sve", 500.0, 140.0, 3, 2]])
        self.assertRaisesRegex(ValueError, "dvaput", J.zbroji, "zatvoreno", self.datoteka(sql([*enumerate(r), (0, r[0])])))        # the same piece of the same account again

    def test_open_bets(self):
        r = [(self.A, "BTC", 2, 99.5), (self.B, "BTC", 1, 95.1), (self.A, "BTC", 1, 94.9), (self.B, "BTC", -3, 100.5), (self.A, "BTC", -1, 104.0), (self.B, "BTC", 1, "NULL"),
             (self.B, "BTC", 1, 101), (self.A, "BTC", 5, 50), (self.A, "BTC", -2, 2e11), (self.A, "xyz:GOLD", 1, 99), (self.A, "DOGE", 1, 99)]

        def sql(redci):          # an account has one row a coin: every row here is one of its own
            return ("SELECT u AS \"user\", m AS market, s::DOUBLE size, abs(s) * 100.0::DOUBLE notional, l::DOUBLE liquidation_price FROM (VALUES "
                    + ", ".join(f"('{u}{i}', '{m}', {s}, {liq})" for i, (u, m, s, liq) in redci) + ") v(u, m, s, l)")
        self.assertEqual(J.zbroji("polozaji", self.datoteka(sql(enumerate(r)))), [["BTC", 100.0, -6, 100.0, 0.0, 1, 0, 100.0], ["BTC", 100.0, -5, 100.0, 0.0, 1, 0, 100.0], ["BTC", 100.0, -1, 200.0, 0.0, 1, 0, 200.0],
                                                                                  ["BTC", 100.0, 0, 0.0, 300.0, 0, 1, 300.0], ["BTC", 100.0, 4, 0.0, 100.0, 0, 1, 100.0]])
        self.assertRaisesRegex(ValueError, "dvaput", J.zbroji, "polozaji", self.datoteka(sql([*enumerate(r), (0, (self.A, "BTC", 2, 99.6))])))      # two pictures in one file, as on 24 March 2026


# ---------- apart from everything that trades ---------------------------------------------------------------------------------

class Odvojeno(unittest.TestCase):
    SMIJE = {"run_sched.py", "critic/deep.py", "ui/silomstr.py", "ui/trzisteapp.py",
             "ui/danas.py",           # 29.12.: the first screen of the new look, through ui/silomstr.py
             "ui/pagecache.py",       # 29.12.: the switch alone, for the name of the folder of stored pages
             "ucenje/posao.py"}      # 28.12.: the learning tool puts a day's share of forced closings beside its own numbers; nobody sees it and nothing that trades reads it (its own test)

    def test_the_repository(self):
        citac = re.compile(r"\b(?:from|import) silom\b|silom\.db|SILOM_DB|silom/posao\.py|\bsilomstr\b")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                p = os.path.relpath(os.path.join(d, f), ROOT)
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml")) and not p.startswith(("silom/", "tests/")):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(p)
        self.assertEqual(tko - self.SMIJE, set())
        with open(os.path.join(ROOT, "ui", "pagecache.py"), encoding="utf-8") as x:
            self.assertEqual(set(re.findall(r"\bsilom\.\w+", x.read())), {"silom.prikaz"})

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("silom.db", deep.DENY_DBS)

    def test_one_writer_one_network_one_place_for_duckdb(self):
        for f in sorted(x for x in os.listdir(os.path.join(ROOT, "silom")) if x.endswith(".py")):
            with open(os.path.join(ROOT, "silom", f), encoding="utf-8") as x:
                s = x.read()
            t = ast.parse(s)
            uvozi, odmah = ({n.name.partition(".")[0] for c in cvorovi if isinstance(c, ast.Import) for n in c.names} for cvorovi in (ast.walk(t), t.body))
            self.assertEqual("duckdb" in uvozi, f == "citaj.py", f)
            self.assertNotIn("duckdb", odmah, f)                                          # 67 MB are loaded only where a file is read, in the child process
            self.assertNotRegex(s, r"\b(?:DELETE|DROP)\b", f)                             # what is stored is never taken back
            if f != "posao.py":
                self.assertNotRegex(s, r"\b(?:INSERT|UPDATE)\b", f)
            if f not in ("posao.py", "s3.py", "povijest.py"):
                self.assertFalse(uvozi & {"urllib", "requests", "http"}, f)

    def test_the_schedule_and_the_switch(self):
        self.assertEqual([e for e in run_sched.VAL2 if e[0] == "silom"], [("silom", run_sched.every, (["silom/posao.py", "prolaz"], 180.0, True), "silom/posao.py")])
        for da in (False, True):
            with mock.patch.object(silom, "prikaz", return_value=da):
                self.assertEqual("silom" in [j[0] for j in run_sched.val2_jobs()], da)
        with open(os.path.join(ROOT, "silom", "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"prikaz": True})                               # 29.12. (vlasnik: "Pokaži"): for everybody, with the credit at the foot
        self.assertIn("silom", [j[0] for j in run_sched.JOBS])


if __name__ == "__main__":
    unittest.main()
