"""The cards, the funds, the two daily readings and the whale sums of the project pages (27.12., projekti/). Offline: the answers are made
up here, in the form the source really sends; what a person writes by hand is checked for what he can get wrong in it."""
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
from ops import cpuguard  # noqa: E402
from prihodi import podaci as PR  # noqa: E402
from projekti import kretanje as KR, podaci as P, posao as J, serija as S  # noqa: E402

D = 86400
NOW = 1798359900            # 27 December 2026, 09:25 in Zagreb
SVI = ("hype pump aave sky uni jup ena link aero ldo cake pendle ray lit ondo render near sol eth bnb "
       "xrp trx zec ada xlm avax sui tao gram hbar").split()


def tekstovi(k):
    """[(where, {hr, en})] of everything a reader may see on the page."""
    out = [(f, k[f]) for f in ("sto_radi", *P.TEKST)] + [(f, k[f]) for f in ("na_trzistu", "drzi", "redovito") if f in k]
    out += [("rizici", r) for r in k["rizici"]] + [("zakljucak", r) for s in ("za", "rizik") for r in k["zakljucak"][s]]
    out += [("hak", h["opis"]) for h in k["hakovi"]] + [("hak", h["napomena"]) for h in k["hakovi"] if h["napomena"]]
    out += [("dogadaj", x) for e in k["dogadaji"] for x in (e, e["kratko"])] + [("kratko", x["kratko"]) for x in k["hakovi"] + k["sud"] if "kratko" in x]
    return out + [("sud", s[p]) for s in k["sud"] for p in ("opis", "stanje")] + [("ulaganja", u["krug"]) for u in k["ulaganja"] if u["krug"]]


class Kartoni(unittest.TestCase):
    def test_all_thirty_and_the_same_ids_everywhere(self):
        ks = P.kartoni()
        self.assertEqual(sorted(k["id"] for k in ks), sorted(SVI))
        for p in ("cg", "simbol", "ime"):
            self.assertEqual(len({k[p] for k in ks}), 30, p)
        po = {p["id"]: p for p in PR.popis()}
        self.assertEqual(sum(k["id"] in po for k in ks), 19)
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

    def test_the_way_income_reaches_holders_is_the_one_the_card_tells(self):
        # the sentence of the way (ui/projektistr.TX) stands above the text; each of the 30 was read against it on 28.12.
        rijec = {"otkup_unistenje": r"kup(uje|i)[^?]*unište?", "unistenje": "uništ", "otkup_drzi": "ne uništavaju|kao pričuvu|stoje u posebnom",
                 "kupovao": "ručno kupila.*ne uništavaju", "zakljucani": "zaključaju", "nista": "(?i)ništa|ne dobivaju isplatu", "mreza": "uništava.*zaključa",
                 "mreza_sve": "Sve naknade.*uništavaju.*zaključa", "prijavljeni": "prijavi za staking.*ostaju slobodni",
                 "staking": "staking.*nagrad.*(novih|odvojenih).*(ne dobiva|ne prima) ništa"}
        self.assertEqual(set(rijec), set(P.NACINI))
        for k in P.kartoni():
            self.assertRegex(k["vlasnicima"]["hr"], rijec[k["nacin"]], k["id"])
        self.assertEqual({i: P.karton(i)["nacin"] for i in ("hbar", "ada", "sui", "avax")},
                         {"hbar": "prijavljeni", "ada": "staking", "sui": "staking", "avax": "mreza_sve"})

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
        do = {(i, f): P.karton(i)[f]["do"] for i, f in (("ldo", "vlasnicima"), ("lit", "novi_tokeni"), ("aave", "vlasnicima"))}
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
            for x in [j for s in k["sud"] for j in s.get("jos_izvori", ())]:
                self.assertIn(x["izvor"], url)
                self.assertTrue(x["izdavac"])
            self.assertNotIn("forum.skyeco.com", sve)                      # asks programs to stay away
            for red in (k["hakovi"], k["sud"]):
                self.assertEqual([x["datum"] for x in red], sorted((x["datum"] for x in red), reverse=True))

    def test_what_is_coming(self):
        for k in P.kartoni():
            self.assertLessEqual(len(P.dogadaji(k, k["provjereno"])), 5, k["id"])
            for e in k["dogadaji"]:
                gdje = (k["id"], e["datum"])
                self.assertRegex(e["datum"], r"^20\d\d-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?$", gdje)
                self.assertLessEqual(e["datum"], P.DOGADAJI_DO)
                self.assertIn(e["vrsta"], P.DOGADAJ, gdje)
                self.assertIsInstance(e["tocno"], bool, gdje)
                if "do" in e:                                               # "in the middle of January": a day of that month
                    self.assertEqual((len(e["datum"]), e["do"][:7], len(e["do"])), (7, e["datum"], 10), gdje)
                for x in (e, *e.get("jos_izvori", ())):
                    self.assertTrue(x["izvor"].startswith("https://") and x["izdavac"], gdje)
                if e["vrsta"] == "otkljucavanje":                           # how many, and what part of what is on the market
                    self.assertRegex(e["hr"], r"\d.*(\d\u00a0?\s?% (količine|dosad)|na svakih 100)", gdje)
            sljedeci = [P._red(e)[0] for e in P.dogadaji(k, k["provjereno"])]
            if sljedeci:                                                    # a person looks again at the latest the day after the next date
                y, m, d = map(int, sljedeci[0].split("-"))
                self.assertLessEqual(k["sljedeca"], (dt.date(y, m, 1) + dt.timedelta(min(d, 31))).isoformat(), k["id"])
        self.assertEqual([k["id"] for k in P.kartoni() if not k["dogadaji"]], ["aero", "pendle", "ray"])

    def test_a_release_that_repeats(self):
        # without it the page of HYPE said from 7 January that it knows of no date, above a text about payments every month
        self.assertEqual([k["id"] for k in P.kartoni() if "redovito" in k], ["avax", "ena", "gram", "hype", "link", "lit", "pump", "sol", "sui", "uni", "xrp"])
        for k in P.kartoni():
            r = k.get("redovito")
            if r:
                self.assertTrue(r["izvor"].startswith("https://") and r["izdavac"], k["id"])
                self.assertRegex(r["hr"], r"(?i)svak|u mjesecu|godišnje", k["id"])
                self.assertGreaterEqual(r["do"] or "9", P.DOGADAJI_DO, k["id"])

    def test_the_largest_holder(self):
        # those whose own page knows of one that is neither a listed company nor a fund; about people always who says so
        self.assertEqual([k["id"] for k in P.kartoni() if "drzi" in k], ["aero", "bnb", "hbar", "trx", "xlm", "xrp"])
        for i, tko in (("bnb", "Forbes"), ("trx", "Bloomberg")):
            for j in ("hr", "en"):
                self.assertIn(tko, P.karton(i)["drzi"][j])

    def test_one_line_for_the_calendar_and_the_chart(self):
        # a phone shows a line, not a paragraph: every date ahead, and every hack and case of the year the chart shows
        for k in P.kartoni():
            od = str(int(k["provjereno"][:4]) - 1) + k["provjereno"][4:]
            zadnji = [x for x in k["hakovi"] + k["sud"] if len(x["datum"]) == 10 and x["datum"] >= od]
            for x in k["dogadaji"] + zadnji:
                for j in ("hr", "en"):
                    self.assertTrue(5 < len(x["kratko"][j]) <= P.KRATKO and not x["kratko"][j].endswith("."), (k["id"], x["datum"], j))
            for e in k["dogadaji"]:
                if "graf" in e:                     # a mark by itself only for an unlock with its day
                    self.assertEqual((e["graf"], e["vrsta"], len(e["datum"])), (True, "otkljucavanje", 10), k["id"])
        self.assertEqual([(k["id"], e["datum"]) for k in P.kartoni() for e in k["dogadaji"] if e.get("graf")],
                         [("ena", "2026-10-05"), ("ldo", "2027-01-01"), ("lit", "2026-12-30"), ("ondo", "2026-01-18"), ("ondo", "2027-01-18"), ("pump", "2026-07-15")])

    def test_what_the_chart_marks(self):
        o = lambda i, od="2025-12-28", do="2026-12-27": [(d, v) for d, v, _e in P.oznake(P.karton(i), od, do)]     # noqa: E731
        self.assertEqual(o("ondo"), [("2026-01-18", "otkljucavanje"), ("2026-04-10", "fond"), ("2026-12-18", "sud")])
        self.assertEqual(o("ondo", do="2026-12-17"), o("ondo")[:2])
        self.assertEqual(o("hype", "2026-02-25"), [("2026-05-12", "fond"), ("2026-05-15", "sud"), ("2026-09-29", "sud")])
        self.assertEqual((o("lit")[-1][1], o("lit", do="2026-12-30")[-1]), ("hak", ("2026-12-30", "otkljucavanje")))      # once its day has come
        self.assertEqual(o("hbar", "2026-12-16", "2027-02-01"), [])         # an announced release nobody is sure of never becomes a mark
        self.assertEqual(o("xlm", "2017-01-01", "2018-01-01"), [])          # "April 2017" has no day
        self.assertEqual([(d, g, [x["oznaka"] for x in f]) for d, g, f in P.prvi_fond("sui")], [("2026-02-18", "sad", ["GSUI", "SUIS"]), ("2026-01-28", "eu", ["VRTU"])])
        self.assertEqual([x[:2] for x in P.prvi_fond("hbar")], [("2025-10-28", "sad")])      # Frankfurt came later
        self.assertEqual([x[:2] for x in P.prvi_fond("ada")], [("2021-09-23", "eu")])        # contracts on the price are not the coin
        self.assertEqual(P.prvi_fond("ray") + P.prvi_fond("nema"), [])

    def test_a_past_date_is_not_coming(self):
        k = P.karton("lit")
        self.assertEqual([[e["datum"] for e in P.dogadaji(k, d)] for d in ("2026-12-30", "2026-12-31", "2027-01-29")],
                         [["2026-12-30", "2027-01-28"], ["2027-01-28"], []])
        self.assertEqual(len(k["dogadaji"]), 2)                             # the card keeps them
        k = P.karton("jup")                                                 # only the month is known: until it is over
        self.assertEqual([[e["datum"] for e in P.dogadaji(k, d)] for d in ("2027-01-31", "2027-02-01")],
                         [["2027-01", "2027-03", "2027-04"], ["2027-03", "2027-04"]])
        self.assertEqual([e["datum"] for e in P.dogadaji(P.karton("ondo"), "2026-12-28")], ["2027-01-18", "2027-01"])     # the day before the month

    def test_the_calendar_of_all(self):
        x = [(k["id"], e["datum"]) for k, e in P.kalendar("2026-12-28")]
        self.assertEqual(len(x), sum(e["datum"] >= "2026-12" for k in P.kartoni() for e in k["dogadaji"]))
        self.assertEqual(x[:5], [("lit", "2026-12-30"), ("bnb", "2026-12-31"), ("hbar", "2026-12-31"), ("ldo", "2027-01-01"), ("uni", "2027-01-01")])
        dani = [d for _i, d in x]
        red = [P._red(e)[0] for _k, e in P.kalendar("2026-12-28")]
        self.assertEqual(red, sorted(red))
        for do, n in (("2027-01-20", 3), ("2027-01-21", 1)):                # "around the middle of January" is not ahead of us on the 21st
            self.assertEqual(sum(e["datum"] == "2027-01" for k, e in P.kalendar(do) if k["id"] == "bnb"), n)
        self.assertLess(dani.index("2027-01-31"), len(dani) - dani[::-1].index("2027-01") - 1)      # a day of January before "some day in January"
        self.assertEqual(P.kalendar("2027-07-01"), [])

    def test_funds(self):
        f = P.fondovi()
        self.assertLess(f["provjereno"], f["sljedeca"])
        self.assertEqual(sorted(f["projekti"]), sorted(SVI))
        for i, p in f["projekti"].items():
            self.assertEqual(set(p), {"sad", "eu"})
            for g in p.values():
                self.assertEqual([x["od"] or "9" for x in g], sorted(x["od"] or "9" for x in g), i)
                self.assertEqual(len({x["oznaka"] for x in g}), len(g), i)
                for x in g:
                    self.assertLessEqual(set(x), {"oznaka", "ime", "od", "izvor", "ugovori", "isin"})
                    self.assertTrue(x["oznaka"] and x["ime"] and (x["od"] is None or x["izvor"].startswith("https://")), (i, x))
        self.assertEqual(sum(bool(p["sad"] or p["eu"]) for p in f["projekti"].values()), 19)
        self.assertEqual({i for i, p in f["projekti"].items() for x in p["sad"] if x.get("ugovori")}, {"link", "ada", "xlm", "eth", "sol", "xrp"})
        isin = [x["isin"] for p in f["projekti"].values() for x in p["eu"]]     # Frankfurt goes by it: the exchange's file is read by ISIN
        self.assertEqual(len(set(isin)), len(isin))
        for x in isin:
            z = "".join(str(int(c, 36)) for c in x)                             # its check digit: no mistyped one
            self.assertTrue(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", x) and sum(int(c) if n % 2 == 0 else sum(map(int, str(2 * int(c)))) for n, c in enumerate(reversed(z))) % 10 == 0, x)
        self.assertEqual((len(P.fondovi("hype")["sad"]), P.fondovi("hype")["sad"][0]["od"], P.fondovi("ray")), (3, "2026-05-12", {"sad": [], "eu": []}))
        self.assertIsNone(P.fondovi("nema"))
        with mock.patch.object(P, "FONDOVI", "/nema/ga"), mock.patch.dict(P._K, f=None), redirect_stdout(io.StringIO()):
            self.assertEqual((P.fondovi(), P.fondovi("hype")), ({}, None))

    def test_no_wallet_addresses(self):
        for k in P.kartoni():
            t = json.dumps({a: b for a, b in k.items() if a != "mint"}, ensure_ascii=False)
            self.assertNotRegex(t, r"0x[0-9a-fA-F]{40}|\b[1-9A-HJ-NP-Za-km-z]{43,44}\b", k["id"])

    def test_every_project_has_both_sides_and_a_risk_that_lasts(self):
        for k in P.kartoni():
            self.assertTrue(P.prvi(k, "za", k["provjereno"]), k["id"])
            god = str(int(k["provjereno"][:4]) + 1) + k["provjereno"][4:]
            # ENA: until March 2028; the rest at least a year or for good (XRP's first ends with the half-year, the next one stays)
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
        self.assertEqual(P.karton(cg="the-open-network")["simbol"], "GRAM")
        self.assertEqual(P.karton(mint=P.karton("pump")["mint"])["id"], "pump")
        self.assertIsNone(P.karton(mint=P.karton("aave")["mint"]))          # on Solana only a part of it trades
        self.assertIsNone(P.karton("nema"))
        self.assertIsNone(P.karton())

    def test_a_broken_card_leaves_out_only_itself(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as log:
            shutil.copy(os.path.join(P.KARTONI, "eth.json"), d)
            bez = {a: b for a, b in P.karton("uni").items() if a != "dogadaji"}
            for ime, s in (("a.json", "{"), ("b.json", '{"id": "b"}'), ("c.json", json.dumps(P.karton("sol"))), ("uni.json", json.dumps(bez))):
                with open(os.path.join(d, ime), "w") as f:
                    f.write(s)
            self.assertEqual([k["id"] for k in P._procitaj(d)], ["eth"])
            self.assertEqual(log.getvalue().count("karton"), 4)
            self.assertIn("karton uni.json: ValueError: fali dogadaji", log.getvalue())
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
        self.assertEqual(len(self.i.pozivi), 31)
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
        self.assertEqual(len(c), 30)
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
        self.assertEqual(len(self.i.pozivi), 31)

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
        self.assertIn("ostalo za sutra 27", self.log[-1])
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

    def test_the_companies_are_not_asked_for_after_20_january(self):
        """28.12.: from 20 January 2027, 02:00 UTC the source gives them only with a higher plan. One call a day is left, the sentence goes after a week by itself, the rows stay."""
        dana = (J.TVRTKE_DO - NOW) / D
        self.assertEqual(J.TVRTKE_DO, dt.datetime(2027, 1, 20, 2, tzinfo=dt.timezone.utc).timestamp())
        self.prolaz(dana - 1 / D)                                           # the last second before it
        self.assertGreater(len(self.i.pozivi), 20)
        redaka = self.svi("SELECT COUNT(*) FROM tvrtke")
        self.i.pozivi.clear()
        for k in range(1, 9):
            self.assertTrue(self.prolaz(dana - 1 / D + k))
            self.assertEqual(self.i.pozivi, [f"{J.CG}/coins/markets"])
            self.i.pozivi.clear()
            x, sad = P.tvrtke("hype", J.TVRTKE_DO - 1 + k * D, self.db), P.trziste(J.TVRTKE_DO - 1 + k * D, self.db)
            self.assertEqual((x is None, len(sad)), (k >= 7, 30), k)
            self.assertTrue(x is None or x["staro"] == (k > P.STARO_D))
        self.assertIn("vrijednost 30 od 30, tvrtke se od 20.1.2027. ne čitaju, poziva 1", self.log[-1])
        self.assertEqual(self.svi("SELECT COUNT(*) FROM tvrtke"), redaka)
        self.i.cijene_padaju = http_greska(503)
        self.assertFalse(self.prolaz(dana + 9))                              # nothing at all came: the scheduler tries again

    def svi(self, sql):
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            return c.execute(sql).fetchall()

    def test_the_change_in_thirty_days(self):
        p = mock.patch.object(J, "TVRTKE_DO", NOW + 99 * D)                  # 28.12.: the thirty days of this test go past 20 January
        p.start()
        self.addCleanup(p.stop)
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
        self.assertEqual(sum("PROVJERITI KARTON" in x for x in self.log), 30)
        self.assertIn("dnevne cijene: - | fondovi na burzi: PROVJERITI 2027-01-28", self.log)


def graf(do, dana, px=2.0, mc=2e9, vol=1e8):
    """One /coins/{id}/market_chart answer: a point at 00:00 UTC for each of the `dana` days that ended by `do`, and the one of this moment."""
    ms = [int(dt.datetime.fromisoformat(do + "T00:00:00+00:00").timestamp() + (1 - i) * D) * 1000 for i in reversed(range(dana))]
    red = lambda v: [[t, v] for t in ms] + [[ms[-1] + 30_123_456, 9 * v]]
    return {"prices": red(px), "market_caps": red(mc), "total_volumes": red(vol)}


class Cijene(unittest.TestCase):
    """posao.serija and the table projekti/serija.py. NOW is 08:25 UTC on 27 December: the last whole day is the 26th."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db, self.log, self.pozivi, self.kvar = os.path.join(d.name, "projekti.db"), [], [], {}
        self.najdulje, self.kasni = 730, 0
        p = mock.patch.object(J.http, "cg_get_json", self.odgovor)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(J.http.set_cg_job, None)

    def odgovor(self, url, params=None, ttl=0, timeout=30, retries=None, konacno=()):
        cg = url.split("/")[-2]
        self.assertEqual((url, params["vs_currency"], params["interval"]), (f"{J.CG}/coins/{cg}/market_chart", "usd", "daily"))
        self.pozivi.append((cg, params["days"]))
        x = self.kvar.get(cg)
        if isinstance(x, Exception):
            raise x
        if params["days"] > self.najdulje:
            self.assertIn(401, konacno)                  # a refusal of our own access is not asked again in public
            raise http_greska(401)
        return x if x is not None else graf(S._dan(self.sad - (1 + self.kasni) * D), params["days"])

    def prolaz(self, sati=0):
        self.sad = NOW + sati * 3600
        self.pozivi.clear()
        return J.serija(self.sad, self.db, log=self.log.append, spavaj=lambda s: None)

    def dana(self, id):
        return [r[0] for r in S.niz(id, self.sad, self.db)]

    def test_the_first_pass_reads_two_years_and_the_second_nothing(self):
        self.assertTrue(self.prolaz())
        self.assertEqual(sorted(self.pozivi), sorted([(k["cg"], 730) for k in P.kartoni()] + [("bitcoin", 730)]))
        self.assertEqual(self.pozivi[0][0], "bitcoin")
        n = S.niz("hype", self.sad, self.db)
        self.assertEqual((len(n), n[0][0], n[-1]), (730, "2024-12-27", ("2026-12-26", 2.0, 2e9, 1e8)))      # not the point of this moment
        self.assertTrue(S.svjez("btc", self.sad, self.db))
        self.assertTrue(self.prolaz(3))
        self.assertEqual(self.pozivi, [])
        self.assertTrue(self.prolaz(24))
        self.assertEqual((len(self.pozivi), self.dana("btc")[-1], len(self.dana("btc"))), (31, "2026-12-27", 731))
        with redirect_stdout(io.StringIO()):
            J.stanje(self.sad, self.db, self.log.append)
        self.assertIn("dnevne cijene: 31 coina, svi do 2026-12-27, najkraće ", self.log[-1])

    def test_a_corrected_day_is_replaced_and_an_older_one_stays(self):
        self.prolaz()
        self.najdulje = 365
        self.kvar["uniswap"] = graf("2026-12-27", 365, px=2.5)
        self.assertTrue(self.prolaz(24))
        n = S.niz("uni", self.sad, self.db)
        self.assertEqual(([r[1] for r in n[-366:-364]], len(n)), ([2.0, 2.5], 731))

    def test_a_plan_that_gives_one_year(self):
        self.najdulje = 365
        self.assertTrue(self.prolaz())
        self.assertEqual((self.pozivi[:3], len(self.pozivi)), ([("bitcoin", 730), ("bitcoin", 365), ("aave", 365)], 32))      # refused once, then remembered
        self.assertEqual(len(self.dana("btc")), 365)
        self.najdulje = 730                                                 # another day asks for the whole past again
        self.prolaz(24)
        self.assertEqual((set(d for _c, d in self.pozivi), len(self.dana("btc"))), ({730}, 730))

    def test_a_refusal_leaves_the_rest_for_the_next_pass(self):
        for x in (http_greska(429), http_greska(403)):
            self.kvar["aero"] = x
            self.najdulje = 365 if x.code == 403 else 730                   # a refused key also refuses the shorter past
            sati = 24 if x.code == 403 else 0
            self.assertFalse(self.prolaz(sati))
            prije = len(self.pozivi)
            self.assertEqual(self.pozivi[-1][0], "aero")
            self.assertLess(prije, 10)
            self.assertIn("izvor ne odgovara", self.log[-1])
            self.kvar.clear()
            self.assertTrue(self.prolaz(sati + 3))                          # goes on where it stopped, nobody is asked twice
            self.assertEqual((self.pozivi[0][0], len({c for c, _d in self.pozivi})), ("aero", 31 - len({"bitcoin", "aave", "ada"})))

    def test_the_part_of_the_day_is_used_up(self):
        with mock.patch.object(J.http, "cg_configured", return_value=True), mock.patch.object(J.http, "cg_key", side_effect=["k"] * 4 + [""]):
            self.assertFalse(self.prolaz())
            self.assertEqual(len(self.pozivi), 4)
            self.assertIn("fali 27 od 31; dnevni dio poziva je potrošen", self.log[-1])
        with mock.patch.object(J.http, "cg_configured", return_value=True), mock.patch.object(J.http, "cg_key", return_value="k"):
            self.assertTrue(self.prolaz(3))
        self.assertEqual(len(self.pozivi), 27)

    def test_one_bad_coin_stops_nobody_else(self):
        self.prolaz()
        self.kvar.update({"aave": http_greska(404), "uniswap": {"prices": "x"}, "aero": graf("2026-12-27", 3), "chainlink": graf("2026-12-27", 300, px=9.0)})
        self.assertFalse(self.prolaz(24))
        self.assertEqual(len(self.pozivi), 31)
        for x in ("AAVE (404)", "UNI (čudan oblik)", "AERO (premalo dana)", "LINK (nije isti token)", "fali 4 od 31"):
            self.assertIn(x, self.log[-1])
        self.assertEqual(self.dana("link")[-1], "2026-12-26")               # what was stored stays as it was
        self.assertFalse(self.prolaz(27))
        self.assertEqual({c for c, _d in self.pozivi}, set(self.kvar))
        self.kvar.clear()
        self.assertTrue(self.prolaz(30))

    def test_a_card_just_added_has_its_value_before_the_next_reading(self):
        self.prolaz()
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO cijene VALUES ('hype','2026-12-27',?,'ok',NULL,3.0,3e9,1e9,2e9,NULL)", (int(NOW),))
        t = P.trziste(NOW, self.db)
        self.assertEqual((len(t), t["hype"]["mc"], t["hype"]["dan"]), (30, 3e9, "2026-12-27"))
        x = t["xrp"]
        self.assertEqual((x["mc"], x["px"], x["dan"], x["ponuda"], x["u_optjecaju"], x["staro"]), (2e9, 2.0, "2026-12-26", None, None, False))
        self.assertTrue(P.trziste(NOW + 3 * D, self.db)["xrp"]["staro"])
        self.assertEqual(set(P.trziste(NOW + 6 * D, self.db)), set(SVI))
        self.assertEqual(P.trziste(NOW + 8 * D, self.db), {})               # after a week nothing, as with every reading

    def test_a_dead_network_ends_the_pass(self):
        self.kvar = {k["cg"]: OSError("x") for k in P.kartoni()}
        self.assertFalse(self.prolaz())
        self.assertEqual(len(self.pozivi), 4)                               # Bitcoin came, then three in a row did not
        self.assertEqual(len(self.dana("btc")), 730)

    def test_right_after_midnight_the_day_is_not_whole_yet(self):
        self.prolaz()
        self.assertFalse(self.prolaz(15))                                   # 00:25 in Zagreb: yesterday has not ended in UTC
        self.assertEqual(self.pozivi, [])
        self.assertFalse(self.prolaz(16))                                   # 01:25, 00:25 UTC: the source is not ready
        self.assertEqual(self.pozivi, [])
        self.assertTrue(self.prolaz(17))
        self.assertEqual(len(self.pozivi), 31)

    def test_a_late_source_costs_two_passes_a_day_at_most(self):
        self.kasni = 1
        for i in range(6):
            self.assertFalse(self.prolaz(3 * i))
            self.assertEqual(len(self.pozivi), 31 if i < 2 else 0)
        self.kasni = 0
        self.assertTrue(self.prolaz(24))                                    # a new day, a new count
        self.assertGreaterEqual(J.SERIJA_NAJVISE, 2 * (len(P.kartoni()) + 1 + S.DODATNIH))      # 28.12.: room for two passes also with the coins of the macro page

    def test_strange_answers_are_refused(self):
        dobro = graf("2026-12-26", 30)
        self.assertEqual(len(S.procitaj(dobro)), 30)
        self.assertEqual(S.procitaj(dict(dobro, market_caps=[], total_volumes=None))[-1], ("2026-12-26", 2.0, None, None))
        for x in (None, [], {}, {"prices": {}}, {"prices": [1]}, {"prices": [[1, 2, 3]]}, {"prices": [["a", 1.0]]}, graf("2026-12-26", 6), graf("2026-12-26", 30, px=0),
                  graf("2026-12-26", 30, px=float("nan"))):
            self.assertRaises(ValueError, S.procitaj, x)
        with contextlib.closing(sqlite3.connect(self.db)) as c:
            c.executescript(S.SCHEMA)
            self.assertEqual(S.upisi(c, "uni", S.procitaj(dobro)), 30)
            for x in (graf("2026-12-25", 30), graf("2026-12-26", 30, px=4.5), graf("2026-12-26", 30, px=.9)):      # it ends earlier; another coin
                self.assertRaises(ValueError, S.upisi, c, "uni", S.procitaj(x))
            self.assertEqual(c.execute("SELECT COUNT(*), MIN(px), MAX(px) FROM serija").fetchone(), (30, 2.0, 2.0))

    def test_an_answer_with_few_days_removes_nothing(self):
        """The first and the last day are there, most of those between are not, and no value: what is stored for them stays."""
        self.prolaz()
        x = graf("2026-12-27", 730, px=2.5)
        self.kvar["uniswap"] = {"prices": x["prices"][:-1:60] + x["prices"][-3:], "market_caps": [], "total_volumes": None}
        self.assertTrue(self.prolaz(24))
        n = S.niz("uni", self.sad, self.db)
        self.assertEqual((len(n), sum(r[1] == 2.5 for r in n), sum(r[2] is None for r in n)), (731, 15, 1))

    def test_without_a_database(self):
        self.assertEqual((S.niz("btc", NOW, self.db), S.svjez("btc", NOW, self.db)), ([], False))
        self.assertFalse(os.path.exists(self.db))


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

    def test_one_row_a_day_stays(self):
        dani = lambda: {d: json.loads(v) for d, v in self.con.execute("SELECT dan, v FROM hl_projekti_dan")}
        self.prolaz([stanje(("HYPE", 4e5))])
        self.prolaz([stanje(("XRP", -2e5), ("GRAM", 3e5))])                # the same day: the later reading
        self.assertEqual(dani(), {"2026-12-27": {"ts": NOW, "racuna": 1, "coini": {"XRP": [0, 200000, 0, 1], "GRAM": [300000, 0, 1, 0]}}})
        K.spremi_projekte(self.con, NOW + D, K.projekti(stanje(("HYPE", 5e5))), 1)
        self.assertEqual({d: list(v["coini"]) for d, v in dani().items()}, {"2026-12-27": ["XRP", "GRAM"], "2026-12-28": ["HYPE"]})
        self.assertEqual(P.kitovi(NOW + D, self.db), {"ts": NOW + D, "racuna": 1, "coini": {}})                     # the pages read the last one, as before
        with mock.patch.object(C, "_get", side_effect=AssertionError("network")):
            C.tick(self.con, now=NOW + 400 * D, night=False, only=["nijedan"], log=None)
        self.assertEqual(len(dani()), 2)                                    # the collector's cleaning does not touch them

    def test_under_a_million_nothing(self):
        self.prolaz([stanje(("UNI", 1e5))] * 6)
        self.assertEqual(P.kitovi(NOW, self.db)["coini"], {})

    def test_what_was_there_before_is_the_same(self):
        r = [stanje(("BTC", 5e6), ("ETH", -2e5), ("HYPE", 4e5), ("SOL", 3e5), ("XRP", 6e5)), stanje(("SOL", -5e5))]        # XRP is only for the projects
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


class Kretanje(unittest.TestCase):
    """Where the price stands, from made-up days: DANAS is the last one, red(...) gives its price n days earlier."""
    DANAS = dt.date(2026, 12, 27)

    def red(self, n, px=lambda d: 100.0, kol=lambda d: 1e6, bez=()):
        return [((self.DANAS - dt.timedelta(days=d)).isoformat(), px(d), None if kol(d) is None else px(d) * kol(d), 1.0) for d in range(n - 1, -1, -1) if d not in bez]

    def k(self, red, btc=(), now=NOW + 1.9 * D):        # the morning of 29 December: the last whole day is the 28th
        return KR.kretanje(red, btc, now)

    def test_changes_the_top_and_bitcoin(self):
        px = lambda d: {0: 80.0, 30: 100.0, 90: 160.0, 365: 40.0, 200: 200.0, 500: 900.0}.get(d, 90.0)     # noqa: E731 - the 900 is older than a year
        k = self.k(self.red(730, px), self.red(730, lambda d: 50.0 if d < 90 else 100.0))
        self.assertEqual({n: round(x, 3) for n, x in k["p"].items()}, {30: -.2, 90: -.5, 365: 1.0})
        self.assertEqual(({n: round(x, 3) for n, x in k["btc"].items()}, k["jace"]), ({30: 0, 90: -.5, 365: -.5}, 0))
        self.assertEqual((k["vrh"], round(k["ispod"], 3), k["px"], k["dan"], k["cijela"], len(k["godina"])), (("2026-06-10", 200.0), .6, 80.0, "2026-12-27", True, 366))
        for b, jace in ((46.0, 1), (48.0, 0), (52.0, 0), (54.0, -1)):       # only more than a small step is better or worse, of the value itself
            self.assertEqual(self.k(self.red(730, px), self.red(730, lambda d: b if d < 90 else 100.0))["jace"], jace, b)
        self.assertIsNone(self.k(self.red(730, px), self.red(730)[:-1])["jace"])                # Bitcoin's last day is missing: not the same days
        self.assertIsNone(self.k(self.red(730, px))["jace"])

    def test_a_hole_takes_the_nearest_day_and_a_short_past_nothing(self):
        px = lambda d: 100.0 + d     # noqa: E731
        self.assertAlmostEqual(self.k(self.red(400, px, bez=(30, 31)))["p"][30], 100 / 129 - 1)
        self.assertIsNone(self.k(self.red(400, px, bez=range(26, 36)))["p"][30])
        self.assertAlmostEqual(self.k(self.red(365, px))["p"][365], 100 / 464 - 1)              # the plan gives 365 days in all: the first of them
        k = self.k(self.red(67, px))
        self.assertEqual((k["p"][90], k["p"][365], k["cijela"], k["od"], k["tokeni"]), (None, None, False, "2026-10-22", None))
        self.assertIsNotNone(self.k(self.red(1))["px"])
        self.assertIsNone(self.k([]))

    def test_an_old_price_says_so_and_then_goes(self):
        r = self.red(400)
        for dana, staro in ((1, False), (2, False), (3, True), (8, True)):
            self.assertEqual(self.k(r, now=dt.datetime(2026, 12, 27, 7, tzinfo=dt.timezone.utc).timestamp() + dana * D)["staro"], staro, dana)
        self.assertIsNone(self.k(r, now=dt.datetime(2026, 12, 27, 7, tzinfo=dt.timezone.utc).timestamp() + 9 * D))

    def test_growth_of_the_number_of_tokens(self):
        rast = lambda kol, n=730: self.k(self.red(n, lambda d: 100.0 + d % 5, kol))["tokeni"]     # noqa: E731 - the price does not matter
        self.assertAlmostEqual(rast(lambda d: 1.5e6 if d < 100 else 1e6), .5)
        self.assertAlmostEqual(rast(lambda d: .9e6 if d < 200 else 1e6, 365), -.1)
        self.assertIsNone(rast(lambda d: 1e6, 340))                                             # under a year
        self.assertAlmostEqual(rast(lambda d: 9e6 if d == 3 else 1e6), 0)                       # one strange day changes nothing
        self.assertIsNone(rast(lambda d: 1.1e6 if d in (0, 2, 5) else 1e6))                     # the source flips between two counts
        self.assertIsNone(rast(lambda d: None if d > 300 else 1e6))                             # no value a year ago

    def test_the_other_projects_get_the_same_number(self):
        with tempfile.TemporaryDirectory() as d:
            db, now = os.path.join(d, "p.db"), NOW + 1.9 * D
            with contextlib.closing(sqlite3.connect(db)) as c, c:
                c.executescript(S.SCHEMA)
                for i, r in (("eth", self.red(500, lambda d: 100.0 + d)), ("lit", self.red(364, lambda d: 100.0 + d)), ("sol", self.red(200)), ("sui", self.red(500, bez=range(9)))):
                    c.executemany("INSERT INTO serija VALUES (?,?,?,?,?)", [(i, *x) for x in r])
            g = KR.godina(["eth", "lit", "sol", "sui", "nema"], now, db)
            self.assertEqual(set(g), {"eth", "lit"})                                            # too short, too old and unknown are left out
            for i in g:
                self.assertEqual(g[i], KR.kretanje(S.niz(i, now, db), (), now)["p"][365])
            self.assertEqual((KR.godina([], now, db), KR.godina(["eth"], now, "/nema/ga.db")), ({}, {}))


class Odvojeno(unittest.TestCase):
    """Nothing that decides about a trade, a follow list or a switch reads the projects."""
    SMIJE = {"run_sched.py", "projekti/podaci.py", "projekti/posao.py", "projekti/serija.py", "projekti/zakljucak.py", "projekti/__init__.py", "projekti/kretanje.py", "critic/deep.py",
             "scripts/seed_projekti.py", "prognoza/posao.py", "scripts/seed_prognoza.py",      # 28.12.: the ranges are computed from the daily prices; their own test keeps traders out
             "makrosit/top30cg.py", "market/cijene.py", "zapisnik/posao.py",      # 28.12.: they read the daily closes (serija.niz), nothing of the projects themselves; the ledger judges claims by them
             "makrosit/stanje.py"}      # 28.12.: the one sentence of the new first screen; tests/test_ekran_offline.py keeps everybody else out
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
        j = [e for e in run_sched.VAL2 if e[0].startswith("projekti")]
        self.assertEqual(j, [("projekti", run_sched.daily_local_first, (["projekti/posao.py", "prolaz"], 9, True, 25), "projekti/posao.py"),
                             ("projekti_serija", run_sched.daily_local_first, (["projekti/posao.py", "serija"], 6, True, 20, 3 * 3600, 6), "projekti/serija.py")])
        self.assertEqual(P.dan_zg(NOW), "2026-12-27")
        self.assertEqual(cpuguard.classify([sys.executable, "projekti/posao.py", "serija"])[0], "projekti-serija")

    def test_a_pass_with_something_missing_is_repeated_every_three_hours(self):
        def dan(kodovi):
            """The exit codes of the passes -> (passes, pauses, the day that is noted as done)."""
            prolazi, pauze, gotovo = [], [], []
            def sleep(s):
                pauze.append(s)
                if len(pauze) > 12:
                    raise KeyboardInterrupt
            run = lambda name, args, light=False: prolazi.append(args) or (kodovi.pop(0) if kodovi else 1)
            with mock.patch.object(run_sched, "run", side_effect=run), mock.patch.object(run_sched.time, "sleep", side_effect=sleep), \
                    mock.patch.object(run_sched, "_last_day", side_effect=lambda n: gotovo[-1] if gotovo else None), \
                    mock.patch.object(run_sched, "_set_last_day", side_effect=lambda n, d: gotovo.append(d)), redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(run_sched, "local_due", side_effect=lambda h, last, minute=0: None if last == "danas" else "danas"):
                self.assertRaises(KeyboardInterrupt, run_sched.daily_local_first, "projekti_serija", *j[2])
            return len(prolazi), pauze.count(3 * 3600), gotovo
        j = next(e for e in run_sched.VAL2 if e[0] == "projekti_serija")
        self.assertEqual(dan([0]), (1, 0, ["danas"]))                       # at once after the start; whole, so nothing more today
        self.assertEqual(dan([1, 1, 1, 0]), (4, 2, ["danas"]))
        self.assertEqual(dan([]), (7, 5, ["danas"]))                        # the start and six passes, then tomorrow


if __name__ == "__main__":
    unittest.main()
