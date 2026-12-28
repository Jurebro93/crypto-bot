"""The cards, the daily job and the whale sums of the project pages (27.12., projekti/). Offline: the answers are made up here,
in the form the source really sends; the cards in the repository are checked for what a person can get wrong in them."""
import contextlib
import datetime as dt
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
from makrosit import collect as C, kitovi as K  # noqa: E402
from prihodi import podaci as PR  # noqa: E402
from projekti import podaci as P, posao as J  # noqa: E402

D = 86400
NOW = 1798359900            # 27 December 2026, 09:25 in Zagreb
SVI = "hype pump aave sky uni jup ena link aero ldo cake pendle ray lit ondo render near sol eth bnb".split()


def tekstovi(k):
    """[(where, {hr, en})] of everything a reader may see on the page."""
    out = [(f, k[f]) for f in ("sto_radi", *P.TEKST)] + ([("na_trzistu", k["na_trzistu"])] if "na_trzistu" in k else [])
    out += [("rizici", r) for r in k["rizici"]] + [("zakljucak", r) for s in ("za", "rizik") for r in k["zakljucak"][s]]
    out += [("hak", h["opis"]) for h in k["hakovi"]] + [("hak", h["napomena"]) for h in k["hakovi"] if h["napomena"]]
    return out + [("sud", s[p]) for s in k["sud"] for p in ("opis", "stanje")] + [("ulaganja", u["krug"]) for u in k["ulaganja"] if u["krug"]]


class Kartoni(unittest.TestCase):
    def test_all_twenty_and_the_same_ids_everywhere(self):
        ks = P.kartoni()
        self.assertEqual(sorted(k["id"] for k in ks), sorted(SVI))
        for p in ("cg", "simbol", "ime"):
            self.assertEqual(len({k[p] for k in ks}), 20, p)
        po = {p["id"]: p for p in PR.popis()}
        self.assertEqual(sum(k["id"] in po for k in ks), 17)
        for k in ks:
            self.assertEqual(k["simbol"].lower(), k["id"])
            self.assertIn(k["vrsta"], P.VRSTE)
            self.assertIn(k["nacin"], P.NACINI)
            self.assertIn(k["ponuda"], ("ukupno", "najvise", "raste"))
            p = po.get(k["id"])
            if p:       # the two lists do not say two things
                self.assertEqual((k["cg"], k["vrsta"], k["ponuda"], k["zakljucano"]), (p["cg"], p["vrsta"], p["ponuda"], bool(p.get("zakljucano"))), k["id"])
                if k["id"] != "sol":        # there it is the address of wrapped SOL
                    self.assertEqual(k["mint"], p.get("mint"), k["id"])
                if p["drzatelji"] == "nista":
                    self.assertEqual(k["nacin"], "nista")
        self.assertEqual({k["id"] for k in ks if k["karta"]}, {"pump", "jup", "ray"})
        self.assertTrue(all(k["mint"] for k in ks if k["karta"]))

    def test_both_languages_and_plain_words(self):
        # no advice, no names of our sources, no excuses, nothing measured daily ("buys the token" is what a project does)
        los = re.compile(r"(?i)(?<!se )\b(kupi|kupite|prodaj|prodajte|jeftin\w*|skup[aoi]?|isplati se|you should|cheap|expensive)\b|llama|coingecko|blockworks|"
                         r"nije (nađen|pronađen)|not found|kalendari|calendars|zadnjih godinu|past year|lutrij|lottery")
        for k in P.kartoni():
            for gdje, t in tekstovi(k):
                for j in ("hr", "en"):
                    self.assertTrue(t[j].strip(), (k["id"], gdje))
                    self.assertNotRegex(t[j], los, (k["id"], gdje))
                self.assertNotEqual(t["hr"], t["en"], (k["id"], gdje))
            self.assertNotRegex(k["zaraduje"]["hr"] + k["zaraduje"]["en"], r"\d+ dana|\d+ days", k["id"])

    def test_an_amount_carries_its_day(self):
        # "today" beside a number is false as soon as the number moves; such a sentence says when it was read
        los = re.compile(r"(?i)\b(danas|sada|today|now)\b|zadnjih \d+ dana|(last|past) \d+ days")
        for k in P.kartoni():
            for gdje, t in tekstovi(k):
                for j in ("hr", "en"):
                    for r in re.split(r"(?<=[^\d][.;!?])\s+", t[j]):
                        self.assertFalse(re.search(r"\d", r) and los.search(r), (k["id"], gdje, r))

    def test_what_changes_soon_ends_soon(self):
        do = {(i, f): P.karton(i)[f]["do"] for i, f in (("ldo", "vlasnicima"), ("jup", "vlasnicima"))}
        do.update({(i, "rizik"): P.karton(i)["zakljucak"]["rizik"][0]["do"] for i in ("render", "aave")}, render=P.karton("render")["rizici"][0]["do"])
        self.assertEqual(set(do.values()), {"2027-01-31"})
        self.assertIn("OTOY", P.prvi(P.karton("render"), "rizik", "2027-02-01")["hr"])
        self.assertIn("suradnika", P.prvi(P.karton("aave"), "rizik", "2027-02-01")["hr"])

    def test_claims_about_people_say_who_claims(self):
        sky = P.karton("sky")["rizici"][1]
        for x in ("Inca Digital", "sumnjivih", "zaklada Skyja kaže"):
            self.assertIn(x, sky["hr"])
        self.assertIn("Binance kaže", P.karton("bnb")["hakovi"][0]["napomena"]["hr"])
        self.assertEqual(P.karton("near")["sud"], [])                       # a rival's accusation is not a court case

    def test_every_claim_has_a_source_of_its_own(self):
        sve = ""
        for k in P.kartoni():
            with open(os.path.join(P.KARTONI, k["id"] + ".json"), encoding="utf-8") as f:
                sve = f.read()
            self.assertNotRegex(sve, r"(?i)llama", k["id"])                 # not a figure, not a link, not a mention
            self.assertGreater(len(k["izvori"]), 4)
            for x in k["izvori"]:
                self.assertRegex(x["url"], r"^https://")
                self.assertRegex(x["procitano"], r"^20\d\d-\d\d-\d\d$")
            url = {x["url"] for x in k["izvori"]}
            for h in k["hakovi"]:
                self.assertIn(h["izvor"], url)
                self.assertTrue(h["izdavac"])
                self.assertIn(h["vrsta"], P.HAK)
                self.assertIn(h["vraceno"], P.POVRAT)
                self.assertTrue(h["iznos_usd"] is None or h["iznos_usd"] > 0)       # unknown is null, never 0
                self.assertTrue(urlparse(h.get("izvor2", h["izvor"])).netloc)
                for x in h.get("jos_izvori", ()):
                    self.assertIn(x["izvor"], url)
                    self.assertTrue(x["izdavac"])
            for s in k["sud"]:
                self.assertTrue(s["izdavac"] and s["izvor"].startswith("https://"))
                self.assertGreaterEqual(s["stanje_na"][:7], s["datum"][:7])
            for red in (k["hakovi"], k["sud"]):
                self.assertEqual([x["datum"] for x in red], sorted((x["datum"] for x in red), reverse=True))

    def test_no_wallet_addresses(self):
        for k in P.kartoni():
            t = json.dumps({a: b for a, b in k.items() if a != "mint"}, ensure_ascii=False)
            self.assertNotRegex(t, r"0x[0-9a-fA-F]{40}|\b[1-9A-HJ-NP-Za-km-z]{43,44}\b", k["id"])

    def test_every_project_has_both_sides_and_a_risk_that_lasts(self):
        for k in P.kartoni():
            self.assertTrue(P.prvi(k, "za", k["provjereno"]), k["id"])
            god = str(int(k["provjereno"][:4]) + 1) + k["provjereno"][4:]
            # ENA: until March 2028; the rest at least a year or for good
            self.assertTrue(P.prvi(k, "rizik", k["provjereno"]) and any(P.vrijedi(r, "2027-06-30") for r in k["zakljucak"]["rizik"]), k["id"])
            if k["id"] not in ("jup", "sky"):
                self.assertTrue(P.prvi(k, "rizik", god), k["id"])
            self.assertTrue(2 <= len(k["rizici"]) <= 3)
            self.assertGreater(k["sljedeca"], k["provjereno"])
            for t in [k[f] for f in P.TEKST] + k["rizici"] + k["zakljucak"]["za"] + k["zakljucak"]["rizik"]:
                if t["do"] is not None:
                    self.assertGreaterEqual(dt.date.fromisoformat(t["do"]), dt.date.fromisoformat(k["provjereno"]))

    def test_a_text_ends_after_its_last_day(self):
        k = P.karton("ondo")
        self.assertTrue(P.vrijedi(k["novi_tokeni"], "2027-01-17"))
        self.assertFalse(P.vrijedi(k["novi_tokeni"], "2027-01-18"))
        self.assertEqual(len(P.rizici(k, "2027-01-17")) - len(P.rizici(k, "2027-01-18")), 1)
        self.assertIn("18. 1. 2027.", P.prvi(k, "rizik", "2027-01-17")["hr"])
        self.assertIn("ne dobivaju ništa", P.prvi(k, "rizik", "2027-01-18")["hr"])
        self.assertIn("novi_tokeni", P.isteklo(k, "2027-01-18"))
        self.assertEqual(P.isteklo(k, "2026-12-28"), [])
        self.assertIsNone(P.prvi({"zakljucak": {"za": []}}, "za"))

    def test_one_card(self):
        self.assertEqual(P.karton("HYPE")["cg"], "hyperliquid")
        self.assertEqual(P.karton(cg="lido-dao")["id"], "ldo")
        self.assertEqual(P.karton(mint=P.karton("pump")["mint"])["id"], "pump")
        self.assertIsNone(P.karton(mint=P.karton("aave")["mint"]))          # on Solana only a part of it trades
        self.assertIsNone(P.karton("nema"))
        self.assertIsNone(P.karton())

    def test_a_broken_card_leaves_out_only_itself(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as log:
            shutil.copy(os.path.join(P.KARTONI, "eth.json"), d)
            for ime, s in (("a.json", "{"), ("b.json", '{"id": "b"}'), ("c.json", json.dumps(P.karton("sol")))):
                with open(os.path.join(d, ime), "w") as f:
                    f.write(s)
            self.assertEqual([k["id"] for k in P._procitaj(d)], ["eth"])
            self.assertEqual(log.getvalue().count("karton"), 3)
        self.assertEqual(P._procitaj("/nema/ga"), [])


def http_greska(kod):
    return urllib.error.HTTPError("https://x", kod, "x", {}, None)


class Izvor:
    """The source as the client returns it. tvrtke: {CoinGecko id: [(name, amount)] or an exception}."""

    def __init__(self):
        self.pozivi, self.trziste = [], {k["cg"]: {"id": k["cg"], "symbol": k["simbol"].lower(), "current_price": 2.0, "market_cap": 2e9,
                                                   "circulating_supply": 1e9, "total_supply": 2e9, "max_supply": None} for k in P.kartoni()}
        self.tvrtke = {k["cg"]: http_greska(404) for k in P.kartoni()}
        self.tvrtke["hyperliquid"] = [("Mala", 1e6), ("Velika", 3e6)]
        self.cijene_padaju = None

    def __call__(self, url, params=None, ttl=0, timeout=30, retries=None, konacno=()):
        self.pozivi.append(url)
        if url.endswith("/coins/markets"):
            if self.cijene_padaju:
                raise self.cijene_padaju
            return [self.trziste[i] for i in params["ids"].split(",") if i in self.trziste]
        x = self.tvrtke[url.rsplit("/", 1)[1]]
        if isinstance(x, Exception):
            raise x
        if not isinstance(x, list):
            return x
        return {"total_holdings": sum(n for _i, n in x), "total_value_usd": 1.0, "companies": [
            {"name": i, "symbol": "X.US", "country": "US", "total_holdings": n, "total_entry_value_usd": 0.0,
             "total_current_value_usd": 2 * n, "percentage_of_total_supply": 12.5} for i, n in x]}


class Posao(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = os.path.join(d.name, "projekti.db")
        self.i = Izvor()
        p = mock.patch.object(J.http, "cg_get_json", self.i)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(J.http.set_cg_job, None)
        self.log = []

    def prolaz(self, dan=0, **k):
        return J.prolaz(NOW + dan * D, self.db, log=self.log.append, spavaj=lambda s: None, **k)

    def red(self, id, dan=0, tablica="tvrtke"):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            return c.execute(f"SELECT stanje, razlog, ukupno FROM {tablica} WHERE id=? AND dan=?", (id, P.dan_zg(NOW + dan * D))).fetchone()

    def test_a_whole_day(self):
        self.i.tvrtke["near"] = [("Nula", 0.0)]                             # as the source really answers for NEAR
        self.i.tvrtke["solana"] = []
        self.assertTrue(self.prolaz())
        self.assertEqual(len(self.i.pozivi), 21)
        self.assertEqual(J.http.cg_job(), "projekti")
        t = P.tvrtke("sol", NOW, self.db)
        self.assertEqual((t["n"], t["popis"], t["usd"]), (0, [], 0.0))      # followed, nobody holds it
        self.assertEqual(P.tvrtke("near", NOW, self.db)["n"], 0)
        self.assertIsNone(P.tvrtke("aave", NOW, self.db))                   # not followed: we do not know
        h = P.tvrtke("hype", NOW, self.db)
        self.assertEqual((h["n"], h["ukupno"], h["usd"], h["popis"][0]["ime"]), (2, 4e6, 8e6, "Velika"))
        self.assertIsNone(h["popis"][0]["nabavno"])                         # 0 = unknown, never "bought for nothing"
        self.assertIsNone(h["udio"])                                        # its amount on the market is disputed
        self.assertIsNone(h["promjena30"])
        c = P.trziste(NOW, self.db)
        self.assertEqual(len(c), 20)
        self.assertEqual((c["uni"]["ponuda"], c["uni"]["mc"], c["hype"]["ponuda"], c["eth"]["ponuda_raste"], c["aero"]["zakljucano"]),
                         (0.5, 2e9, None, True, True))
        self.i.tvrtke["uniswap"] = [("Jedna", 5e7)]
        self.prolaz(8)
        self.assertEqual(P.tvrtke("uni", NOW + 8 * D, self.db)["udio"], 0.05)      # ours, not the source's 12.5

    def test_a_second_run_asks_for_nothing(self):
        self.prolaz()
        n = len(self.i.pozivi)
        self.assertTrue(self.prolaz())
        self.assertEqual(len(self.i.pozivi), n)

    def test_what_is_not_followed_is_asked_again_after_a_week(self):
        self.prolaz()
        self.i.pozivi.clear()
        self.prolaz(1)
        self.assertEqual(len(self.i.pozivi), 2)                             # the prices and HYPE
        self.i.pozivi.clear()
        self.prolaz(7)
        self.assertEqual(len(self.i.pozivi), 21)

    def test_errors_fail_alone_and_the_last_good_day_stays(self):
        self.prolaz()
        self.i.tvrtke["hyperliquid"] = http_greska(500)
        self.i.tvrtke["solana"] = {"nesto": 1}
        self.i.trziste["uniswap"]["symbol"] = "drugi"
        self.assertTrue(self.prolaz(7))
        self.assertEqual(self.red("hype", 7)[:2], ("odbijeno", "HTTP 500"))
        self.assertEqual(self.red("sol", 7)[:2], ("odbijeno", "čudan oblik"))
        self.assertEqual(self.red("uni", 7, "cijene")[:2], ("odbijeno", "token nije isti"))
        x = P.tvrtke("hype", NOW + 3 * D, self.db)
        self.assertEqual((x["ukupno"], x["staro"], x["dan"]), (4e6, True, "2026-12-27"))
        self.assertIsNone(P.tvrtke("hype", NOW + 7 * D + 1, self.db))       # after a week the sentence is gone
        self.assertNotIn("uni", P.trziste(NOW + 7 * D + 1, self.db))

    def test_the_prices_fail_the_companies_are_read(self):
        self.i.cijene_padaju = http_greska(503)
        self.assertTrue(self.prolaz())
        self.assertEqual(P.trziste(NOW, self.db), {})
        x = P.tvrtke("hype", NOW, self.db)
        self.assertEqual((x["n"], x["usd"]), (2, None))

    def test_three_times_too_many_ends_the_pass(self):
        for k in self.i.tvrtke:
            self.i.tvrtke[k] = http_greska(429)
        self.assertTrue(self.prolaz())
        self.assertEqual(len(self.i.pozivi), 4)
        self.assertIn("ostalo za sutra 17", self.log[-1])
        self.assertIsNone(self.red("uni"))

    def test_coins_that_keep_failing_do_not_stand_in_front_of_the_others(self):
        # the ones without companies answer 429 every day: the followed ones are still read, day after day
        prate = {"ethereum": "eth", "solana": "sol", "hyperliquid": "hype", "binancecoin": "bnb", "chainlink": "link"}
        for cg in self.i.tvrtke:
            self.i.tvrtke[cg] = [("Tvrtka", 5e6)] if cg in prate else http_greska(429)
        for d in range(21):
            self.prolaz(d)
            if d >= 6:
                for i in prate.values():
                    self.assertIsNotNone(P.tvrtke(i, NOW + d * D, self.db), (d, i))

    def test_a_404_of_our_own_access_is_an_answer(self):
        with mock.patch.object(J.http, "cg_get_json") as m:
            J._cg("/x")
        self.assertEqual(m.call_args.kwargs["konacno"], (404,))

    def test_nothing_came_nothing_is_written_and_the_day_has_an_end(self):
        self.i.cijene_padaju = OSError("x")
        for k in self.i.tvrtke:
            self.i.tvrtke[k] = OSError("x")
        for _ in range(J.PROLAZA):
            self.assertFalse(self.prolaz())
        self.assertIsNone(self.red("hype"))
        n = len(self.i.pozivi)
        self.assertEqual(n, J.PROLAZA * J.NAJVISE)
        self.assertTrue(self.prolaz())                                      # no fourth pass, also not by hand
        self.assertTrue(self.prolaz(ponovo=True))
        self.assertEqual(len(self.i.pozivi), n)
        self.assertFalse(self.prolaz(1))

    def test_a_jump_is_believed_on_the_third_day(self):
        self.prolaz()
        for novo in ([("Velika", 9e6)], []):                                # more than twice as much; and nobody at all
            self.i.tvrtke["hyperliquid"] = novo
            od = 1 if novo else 5
            for d in (od, od + 1):
                self.prolaz(d)
                self.assertEqual(self.red("hype", d)[:2], ("odbijeno", "skok"))
                self.assertGreater(P.tvrtke("hype", NOW + d * D, self.db)["ukupno"], 0)
            self.prolaz(od + 2)
            self.assertEqual(self.red("hype", od + 2)[0], "ok")
            self.assertEqual(P.tvrtke("hype", NOW + (od + 2) * D, self.db)["ukupno"], sum(n for _i, n in novo))

    def test_a_value_that_jumps(self):
        self.prolaz()
        self.i.trziste["uniswap"]["market_cap"] = 2e10
        self.prolaz(1)
        self.assertEqual(self.red("uni", 1, "cijene")[:2], ("odbijeno", "skok"))
        self.assertEqual(P.trziste(NOW + D, self.db)["uni"]["mc"], 2e9)

    def test_the_change_in_thirty_days(self):
        self.prolaz()
        for i, d in enumerate((8, 16, 24, 30), 1):
            self.i.tvrtke["hyperliquid"] = [("Velika", 4e6 + i * 1e5)]
            self.assertIsNone(P.tvrtke("hype", NOW + d * D - D, self.db) and P.tvrtke("hype", NOW + d * D - D, self.db)["promjena30"])
            self.prolaz(d)
        self.assertAlmostEqual(P.tvrtke("hype", NOW + 30 * D, self.db)["promjena30"], 0.1)

    def test_strange_answers_are_refused(self):
        dobro = {"name": "A", "total_holdings": 5.0}
        self.assertEqual(J.procitaj_tvrtke({"total_holdings": 5.0, "companies": [dobro]})[0], 5.0)
        for x in (None, [], {}, {"companies": {}}, {"companies": [1]}, {"companies": [{"name": "A", "total_holdings": "5"}]},
                  {"companies": [{"name": "A", "total_holdings": -1}]}, {"companies": [{"name": "A", "total_holdings": float("nan")}]},
                  {"total_holdings": 50.0, "companies": [dobro]}, {"total_holdings": 50.0, "companies": []}):
            self.assertRaises(ValueError, J.procitaj_tvrtke, x)

    def test_without_a_database(self):
        self.assertEqual(P.trziste(NOW, self.db), {})
        self.assertIsNone(P.tvrtke("hype", NOW, self.db))
        self.assertIsNone(P.kitovi(NOW, self.db))
        self.assertFalse(os.path.exists(self.db))
        with open(self.db, "w") as f:
            f.write("nije baza")
        self.assertEqual(P.trziste(NOW, self.db), {})

    def test_the_state_for_the_admin(self):
        self.prolaz()
        with mock.patch.object(C, "DB", self.db):
            J.stanje(NOW + 95 * D, self.db, self.log.append)
        self.assertEqual(sum("PROVJERITI KARTON" in x for x in self.log), 20)


def stanje(*poz):
    return {"assetPositions": [{"position": {"coin": c, "szi": str(1 if v > 0 else -1), "positionValue": str(abs(v)), "entryPx": "1"}} for c, v in poz]}


class Kitovi(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db = os.path.join(d.name, "m.db")
        self.con = C.connect(self.db)
        self.addCleanup(self.con.close)

    def prolaz(self, racuni):
        a = [f"0x{i:040x}" for i in range(len(racuni))]
        self.con.execute("INSERT OR REPLACE INTO kv VALUES ('hl_kitovi_adrese', ?)", (json.dumps({"ts": NOW, "a": a}),))
        with mock.patch.object(C, "_json", side_effect=racuni) as m:
            out = K.src_hl_kitovi(NOW, self.con, sleep=lambda s: None)
        self.assertEqual(m.call_count, len(racuni))                         # one request per account, as before
        return out

    def test_the_sums(self):
        self.prolaz([stanje(("HYPE", 4e5), ("BTC", 5e6), ("LIT", 9e5)), stanje(("HYPE", -3e5), ("DOGE", 1e6)), stanje(("HYPE", 3e5)),
                     stanje(("HYPE", 2e5), ("HYPE", 9e3)), stanje(("HYPE", -1e5), ("LIT", -9e5)), {"greska": 1}])
        v = self.con.execute("SELECT v FROM kv WHERE k='hl_projekti'").fetchone()[0]
        self.assertEqual(json.loads(v), {"ts": NOW, "racuna": 5, "coini": {"HYPE": [900000, 400000, 3, 2], "LIT": [900000, 900000, 1, 1]}})
        self.assertNotIn("0x", v)
        d = P.kitovi(NOW + 3600, self.db)
        self.assertEqual(d, {"ts": NOW, "racuna": 5, "coini": {"hype": {"long": 900000, "short": 400000, "n_long": 3, "n_short": 2}}})     # LIT: two accounts
        self.assertIsNone(P.kitovi(NOW + 25 * 3600, self.db))

    def test_under_a_million_nothing(self):
        self.prolaz([stanje(("UNI", 1e5))] * 6)
        self.assertEqual(P.kitovi(NOW, self.db)["coini"], {})

    def test_what_was_there_before_is_the_same(self):
        r = [stanje(("BTC", 5e6), ("ETH", -2e5), ("HYPE", 4e5), ("SOL", 3e5)), stanje(("SOL", -5e5))]
        out = self.prolaz(r)
        self.assertEqual(set(out["coins"]), {"BTC", "SOL"})
        self.assertEqual((out["n_accounts"], out["n_pos"], out["calls"]), (2, 3, 2))
        v = json.loads(self.con.execute("SELECT v FROM kv WHERE k=?", (K.VELIKE_KV,)).fetchone()[0])
        self.assertEqual(sorted(x[1] for x in v[-1]["poz"]), ["BTC", "ETH", "SOL", "SOL"])

    def test_a_failure_here_does_not_stop_the_whale_table(self):
        with mock.patch.object(K, "spremi_projekte", side_effect=RuntimeError("x")), mock.patch("builtins.print"):
            self.assertEqual(self.prolaz([stanje(("BTC", 5e6))])["n_pos"], 1)

    def test_the_same_coins_on_both_sides(self):
        self.assertEqual({k["simbol"] for k in P.kartoni()} - set(K.PROJEKTI_COINS), {"RAY"})
        self.assertLessEqual(set(K.PROJEKTI_COINS), {k["simbol"] for k in P.kartoni()})
        self.assertEqual(P.KIT_KV, K.PROJEKTI_KV)


class Odvojeno(unittest.TestCase):
    """Nothing that decides about a trade, a follow list or a switch reads the projects."""
    SMIJE = {"run_sched.py", "projekti/podaci.py", "projekti/posao.py", "projekti/zakljucak.py", "projekti/__init__.py", "critic/deep.py", "scripts/seed_projekti.py"}
    STRANICE = re.compile(r"ui/[a-z0-9_]+\.py|tests/test_[a-z0-9_]+\.py|run_ui\.py")
    NIKAD = {"ui/quickbuy.py", "ui/autopilot.py", "ui/predictor.py"}

    def test_the_repository(self):
        citac = re.compile(r"\b(?:from|import) projekti\b|projekti\.db|PROJEKTI_DB|projekti/posao\.py|hl_projekti")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml")):
                    p = os.path.relpath(os.path.join(d, f), ROOT)
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(p)
        self.assertEqual({p for p in tko - self.SMIJE - {"makrosit/kitovi.py"} if not self.STRANICE.fullmatch(p)}, set())
        self.assertFalse(tko & self.NIKAD)

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("projekti.db", deep.DENY_DBS)

    def test_no_network_in_the_reader_and_no_other_source_in_the_job(self):
        with open(os.path.join(ROOT, "projekti", "podaci.py"), encoding="utf-8") as f:
            self.assertNotRegex(f.read(), r"urllib|requests|http\.|INSERT|UPDATE |DELETE ")
        with open(os.path.join(ROOT, "projekti", "posao.py"), encoding="utf-8") as f:
            s = f.read()
        self.assertNotRegex(s, r"llama|import prihodi|from prihodi|urlopen")
        self.assertEqual(re.findall(r"https://[\w.]+", s), ["https://api.coingecko.com"])

    def test_the_schedule(self):
        j = [e for e in run_sched.VAL2 if e[0] == "projekti"]
        self.assertEqual(j, [("projekti", run_sched.daily_local_first, (["projekti/posao.py", "prolaz"], 9, True, 25), "projekti/posao.py")])
        self.assertEqual(P.dan_zg(NOW), "2026-12-27")


if __name__ == "__main__":
    unittest.main()
