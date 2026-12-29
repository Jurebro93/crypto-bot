"""The whole market or only this coin (28.12., projekti/dan.py and ui/danstr.py): the split of a day, the kinds of a day, the words, the picture and the place on
a project's page. Offline: made-up prices; of real days only the rounded changes of single coins stand here."""
import contextlib
import datetime as dt
import math
import os
import random
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
import unittest
from collections import Counter
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from projekti import dan as D, podaci as P, serija  # noqa: E402
from scripts import seed_projekti as SJ  # noqa: E402
from tests.test_bez_izvora_offline import nalazi  # noqa: E402
from tests.test_boje_teksta_offline import contrast  # noqa: E402
from ui import danstr as S, html as H, projektistr  # noqa: E402

DAY = 86400
NOW = 1798446600                    # 28 December 2026, 09:30 in Zagreb
ZADNJI = dt.date(2026, 12, 27)      # the last finished UTC day
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
KARTE = [k["id"] for k in P.kartoni()]
# id: (how strongly it follows Bitcoin, how much it moves by itself, its change on 3 December, on 4 December), rounded
PROSINAC = {"eth": (1.3, .01, -.019, -.124), "sol": (1.2, .013, -.025, -.163), "near": (1.6, .03, .111, -.155), "zec": (1.3, .04, .226, -.031), "hype": (.9, .03, .017, -.056),
            "xrp": (1.2, .013, -.082, -.136), "bnb": (.9, .008, -.071, -.171), "trx": (.1, .008, -.029, -.061), "gram": (.9, .02, -.069, -.206), "link": (1.1, .013, -.028, -.121)}


def iso(d):
    return (ZADNJI - dt.timedelta(days=d)).isoformat()


def hod(ids=("btc", *KARTE), dana=500, seme=4, zadnje=None, veza=None):
    """{id: [(day, price)]}: every coin follows Bitcoin and adds its own steps. zadnje = {id: [the changes of the last days]}, veza = {id: (link, own step)}."""
    r = random.Random(seme)
    b = [r.gauss(0, .016) for _ in range(dana - 1)]
    out = {}
    for n, i in enumerate(ids):
        k, svoj = (veza or {}).get(i, (1 + .02 * (n % 12), .015 + .001 * (n % 9)))
        koraci = list(b) if i == "btc" else [k * x + r.gauss(0, svoj) for x in b]
        for j, v in enumerate(reversed((zadnje or {}).get(i, ()))):
            koraci[-1 - j] = math.log1p(v)
        px = [1.0]
        for x in koraci:
            px.append(px[-1] * math.exp(x))
        out[i] = [(iso(dana - 1 - j), p) for j, p in enumerate(px)]
    return out


def tekst(h):
    h = re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)).replace("&#x27;", "'").replace("\u00a0", " ").strip()


class Racun(unittest.TestCase):
    def test_against_a_plain_recount(self):
        """Every coin day from the definition alone, in a past with holes."""
        n = hod(("btc", *KARTE[:22]), 460)
        n["btc"] = [x for x in n["btc"] if x[0] not in (iso(200), iso(41))]
        n[KARTE[1]] = [x for x in n[KARTE[1]] if x[0] not in (iso(120), iso(119), iso(118), iso(30))]
        T = D.racun(n)
        cijene = {i: dict(x) for i, x in n.items()}
        r = {i: {d: px[iso(d)] / px[iso(d + 1)] - 1 for d in range(459) if iso(d) in px and iso(d + 1) in px} for i, px in cijene.items()}
        for i in KARTE[:3]:
            s = {}
            for d in range(459):
                p = [(math.log(1 + r["btc"][k]), math.log(1 + r[i][k])) for k in range(d + 1, d + 91) if k in r["btc"] and k in r[i]]
                if len(p) >= 60 and d in r["btc"]:
                    x, y = (statistics.fmean(v) for v in zip(*p))
                    veza = sum((a - x) * (b - y) for a, b in p) / sum((a - x) ** 2 for a, _b in p)
                    s[d] = math.exp(veza * math.log(1 + r["btc"][d])) - 1
                j = T["dani"].index(iso(d))
                self.assertEqual((T["r"][i][j] is None, T["s"][i][j] is None), (d not in r[i], d not in s), (i, d))
                if d in s:
                    self.assertAlmostEqual(T["s"][i][j], s[d], 12)
            for d in (0, 25, 29):
                x, svoje = D.coin(T, i, T["dani"].index(iso(d))), {k: r[i][k] - s[k] for k in s if k in r[i]}
                if d not in svoje:
                    self.assertIsNone(x)
                    continue
                prije, god = [abs(v) for k, v in svoje.items() if d < k <= d + 365], [k for k in svoje if d <= k < d + 365]
                sr = statistics.fmean(r[i][k] for k in god)
                self.assertAlmostEqual(x["udio"], max(0, 1 - sum(svoje[k] ** 2 for k in god) / sum((r[i][k] - sr) ** 2 for k in god)), 10)
                self.assertEqual((x["dana"], x["jos"]), (len(prije), sum(v >= abs(svoje[d]) for v in prije)))
                self.assertAlmostEqual(x["inace"], statistics.median(prije), 12)
                self.assertAlmostEqual(x["svoje"], svoje[d], 12)
                self.assertAlmostEqual(x["srednji"], statistics.median(r[k][d] for k in KARTE[:22] if d in r[k]), 12)
                ostali = [r[k][d] for k in KARTE[:22] if k != i and d in r[k]]
                gore, dolje = sum(v >= .0005 for v in ostali), sum(v <= -.0005 for v in ostali)
                self.assertEqual(x["vecina"], 1 if gore >= .6 * len(ostali) else -1 if dolje >= .6 * len(ostali) else 0)

    def test_later_days_change_nothing(self):
        n, m = hod(seme=8), hod(seme=8)
        for i in m:                                                          # what comes after a day may be anything
            m[i] = [(d, p if d <= iso(40) else p * (3 if j % 2 else .4)) for j, (d, p) in enumerate(m[i])]
        kratko, drugo = D.racun({i: [x for x in v if x[0] <= iso(40)] for i, v in n.items()}), D.racun(m)
        dugo = D.racun(n)
        for d in (40, 41, 77, 200):
            a, b, c = (T["dani"].index(iso(d)) for T in (dugo, kratko, drugo))
            self.assertEqual(D.trziste(dugo, a), D.trziste(kratko, b))
            for i in KARTE:
                x = D.coin(dugo, i, a)
                self.assertTrue(x["dan"] == iso(d) and x == D.coin(kratko, i, b) == D.coin(drugo, i, c), (i, d))

    def test_a_hole_is_not_a_day(self):
        n = hod(("btc", *KARTE[:21]), 300, zadnje={KARTE[0]: [.3, 0, 0]})
        n[KARTE[0]] = [x for x in n[KARTE[0]] if x[0] != iso(1)]               # yesterday against three days ago is not a change of a day
        T = D.racun(n)
        self.assertEqual([T["r"][KARTE[0]][-k] for k in (1, 2)], [None, None])
        self.assertEqual(D.coin(T, KARTE[0])["dan"], iso(2))
        self.assertAlmostEqual(D.coin(T, KARTE[0])["px"], .3)
        self.assertEqual(D.coin(T, KARTE[1])["dan"], iso(0))
        n["btc"] = [x for x in n["btc"] if x[0] != iso(0)]                     # without Bitcoin the day cannot be said of anybody
        T = D.racun(n)
        self.assertEqual((D.trziste(T)["dan"], D.coin(T, KARTE[1])["dan"]), (iso(1), iso(1)))

    def test_too_short_a_past(self):
        n, k = hod(dana=300), KARTE[0]
        for dana, vrsta in ((2, True), (59, True), (121, True), (122, False)):
            x = D.coin(D.racun({**n, k: n[k][-dana:]}), k)
            self.assertEqual((x["vrsta"] == "premalo", x["udio"] is None, x["s"] is None), (vrsta,) * 3, dana)
            self.assertTrue(x["px"] and x["btc"] and x["srednji"] and len(x["svi"]) == 31)      # the day itself is known all the same
        self.assertIsNone(D.coin(D.racun({**n, k: n[k][-1:]}), k))
        self.assertIsNone(D.trziste(D.racun(hod(dana=50)))["vrsta"])
        self.assertEqual([D.trziste(D.racun(hod(("btc", *KARTE[:k])))) is None for k in (19, 20)], [True, False])      # nineteen other coins have no middle one
        for prazno in ({}, {"btc": []}, {k: n[k]}):
            self.assertEqual((D.racun(prazno), D.trziste(D.racun(prazno)), D.coin(D.racun(prazno), k)), ({}, None, None))
        self.assertIsNone(D.coin(D.racun(n), "nema"))

    def test_a_price_that_stands_still_breaks_nothing(self):
        n = {i: [(iso(d), 1.0) for d in range(200)][::-1] for i in ("btc", *KARTE)}
        T = D.racun(n)
        self.assertEqual((D.trziste(T)["vrsta"], D.coin(T, KARTE[0])["vrsta"], D.coin(T, KARTE[0])["udio"]), ("mirno", "premalo", None))

    def test_two_years_of_31_coins_at_once(self):
        n = hod(dana=730)
        t = time.process_time()
        T = D.racun(n)
        svi = [D.coin(T, i) for i in KARTE]
        self.assertLess(time.process_time() - t, 1.5)                          # about 0.03 where it was written
        self.assertEqual(len([x for x in svi if x["vrsta"] != "premalo"]), 30)


class Vrste(unittest.TestCase):
    """The rule of a kind against real days of 2025 and 2026, rounded, and against its own borders."""

    def test_the_kinds_of_a_coin(self):
        # the change, with Bitcoin, Bitcoin, the middle coin, how far apart the coins were; usual: the change, its own part; the market, the way most of the others
        # went, on what share of the days before its own part was as large
        for opis, vrsta, *x in (
                ("3 December, Ethereum: Bitcoin fell, it did as the others", "drugi", -.019, -.121, -.103, -.028, .013, .013, .007, "bitcoin", -1, .0),
                ("3 December, NEAR", "sam", .111, -.181, -.103, -.028, .013, .026, .021, "bitcoin", -1, .0),
                ("3 December, rose a little, most fell", "sam", .017, -.104, -.103, -.028, .013, .026, .021, "bitcoin", -1, .02),
                ("3 December, XRP: with Bitcoin, less than usual", "oboje", -.082, -.132, -.103, -.028, .013, .015, .009, "bitcoin", -1, .02),
                ("3 December, with Bitcoin as usual", "trziste", -.069, -.093, -.103, -.028, .013, .018, .015, "bitcoin", -1, .34),
                ("4 December, Ethereum", "trziste", -.124, -.132, -.139, -.155, .02, .013, .007, "cijelo", -1, .44),
                ("4 December, BNB: with all of them, more than usual", "oboje", -.171, -.12, -.139, -.155, .02, .011, .006, "cijelo", -1, .01),
                ("4 December, a coin that hardly ever follows Bitcoin fell with all of them", "oboje", -.061, -.014, -.139, -.155, .02, .006, .006, "cijelo", -1, .01),
                ("4 December, Zcash: hardly fell", "sam", -.031, -.108, -.139, -.155, .02, .037, .031, "cijelo", -1, .14),
                ("5 December, Pump.fun: stood still while Bitcoin fell, the others went both ways", "drugi", -.001, -.07, -.053, -.001, .017, .04, .03, "bitcoin", 0, .18),
                ("5 December, XRP: the same, and it had hardly ever been so far from Bitcoin", "drugi", .004, -.058, -.053, -.001, .017, .015, .009, "bitcoin", 0, .01),
                ("15 December, Chainlink: near the others, but it rose and most of them fell", "sam", .006, -.027, -.031, -.01, .011, .018, .01, "bitcoin", -1, .08),
                ("15 December, TRON: the same, and nothing unusual for it", "obican", .003, -.007, -.031, -.01, .011, .006, .006, "bitcoin", -1, .32),
                ("1 May, BNB: stood still, most rose", "obican", .0, .021, .025, .009, .008, .014, .008, "bitcoin", 1, .15),
                ("23 June, Avalanche: rose while all the others fell", "sam", .04, -.024, -.02, -.032, .012, .022, .013, "cijelo", -1, .03),
                ("22 March, Pancake: the same, but it does that often", "obican", .012, -.016, -.015, -.02, .008, .024, .018, "cijelo", -1, .29),
                ("6 November, Pancake: rose as the others did, a quiet day", "drugi", .013, -.003, -.003, .013, .008, .019, .014, "mirno", 1, .44),
                ("11 September, BNB: rose with most of them, more than usual, a quiet day", "oboje", .026, .006, .008, .015, .016, .012, .008, "mirno", 1, .15),
                ("a quiet day on which the others went both ways", "obican", .003, -.002, -.002, .001, .008, .016, .009, "mirno", 0, .8),
                ("with the others, more than it has nearly ever been, although twice its usual move is not reached", "oboje", .059, -.005, -.003, .036, .013, .031, .021, "ostali", 1, .05),
                ("a quiet day", "obican", -.019, -.001, -.001, -.009, .008, .016, .009, "mirno", -1, .23),
                ("7 % of a wild coin on a quiet day", "obican", .07, -.002, -.001, -.009, .008, .04, .03, "mirno", -1, .16),
                ("four times its usual move on a quiet day", "sam", -.052, -.003, -.005, -.011, .007, .012, .011, "mirno", -1, .05),
                ("fell a little while everything rose", "obican", -.012, .06, .025, .015, .021, .035, .025, "cijelo", 1, .13),
                ("a small fall on a day of the whole market", "trziste", -.032, -.069, -.038, -.024, .006, .032, .019, "cijelo", -1, .22),
                ("rose with the others, Bitcoin hardly", "drugi", .041, .014, .009, .035, .017, .031, .023, "ostali", 1, .44),
                ("the same, although Bitcoin gives half of it", "drugi", .038, .019, .008, .036, .012, .035, .026, "ostali", 1, .63),
                ("with the others, more than usual, against Bitcoin", "oboje", .047, -.008, -.005, .026, .012, .019, .013, "ostali", 1, .03),
                ("with Bitcoin, less than usual, the others hardly moved", "oboje", .024, .05, .022, .006, .011, .023, .017, "bitcoin", 0, .35)):
            self.assertEqual(D._vrsta(*x), vrsta, opis)

    def test_what_most_of_the_others_did(self):
        """Twelve of twenty are most of them, eleven are not. Neither Bitcoin nor the coin itself is one of the others, and what reads 0,0 % went nowhere."""
        def vecina(gore, dolje, stoje=0, **jos):
            svi = [.02] * gore + [-.0005] * dolje + [.0004] * stoje
            return D._vecina({"btc": 0.0, "eth": 0.0, **{f"c{n}": v for n, v in enumerate(svi)}, **jos}, "eth")
        self.assertEqual([vecina(12, 8), vecina(11, 9), vecina(9, 11), vecina(8, 12)], [1, 0, 0, -1])
        self.assertEqual([vecina(11, 8), vecina(11, 8, eth=.02), vecina(11, 8, btc=.02), vecina(11, 8, 1), vecina(12, 8)], [0, 0, 0, 0, 1])

    def test_the_kinds_of_the_market(self):
        for opis, vrsta, *x in (("3 December", "bitcoin", -.103, -.028), ("4 December", "cijelo", -.139, -.155), ("5 December", "bitcoin", -.053, -.001), ("24 December", "cijelo", .046, .026),
                                ("27 December", "mirno", -.001, -.009), ("Bitcoin fell a lot, the others far more", "cijelo", -.073, -.205), ("each its own way", "bitcoin", .022, -.018)):
            self.assertEqual(D._vrsta_trzista(*x, .011, .016), vrsta, opis)

    def test_the_borders_of_the_market(self):
        for b, m, vrsta in ((.011, .016, "mirno"), (.02, .0101, "cijelo"), (.02, .0099, "bitcoin"), (-.02, .03, "bitcoin"), (-.02, .001, "bitcoin"), (.02, 0.0, "bitcoin"),
                            (.01, .02, "cijelo"), (.009, .02, "ostali"), (-.005, .02, "ostali"), (0.0, -.02, "ostali"), (0.0, 0.0, "mirno")):
            self.assertEqual(D._vrsta_trzista(b, m, .011, .016), vrsta, (b, m))

    def test_what_is_said_of_a_day_is_true_in_plain_words(self):
        """On made-up days with every mixture of the numbers no kind contradicts what a reader sees."""
        r, broj = random.Random(1), Counter()
        for _ in range(60000):
            px, b, m = (r.choice((.004, .012, .03, .1)) * r.gauss(0, 1) for _ in range(3))
            s, market, sirina = b * r.uniform(-.2, 1.8), D._vrsta_trzista(b, m, .011, .016), r.choice((.008, .013, .022))
            vecina = r.choice((0, math.copysign(1, m))) if abs(m) >= D.NISTA else 0                              # most of them can only go the way of the middle one
            cesto = r.choice((.01, .099, .1, .5))
            v = D._vrsta(px, s, b, m, sirina, .02, .012, market, vecina, cesto)
            broj[v, market] += 1
            x, vodi = (v, market, px, s, b, m, vecina, cesto), {"cijelo": (b, m), "bitcoin": (b,), "ostali": (m,), "mirno": (m,) if vecina else ()}[market]
            if v == "trziste":
                self.assertTrue(all(px * y > 0 for y in vodi) if market == "cijelo" else px * b > 0, x)            # also when the link with Bitcoin is upside down
            if v == "drugi":
                self.assertTrue(market != "cijelo" and abs(px - m) <= min(abs(px - b) / 2, 1.5 * sirina), x)       # near the others, far from Bitcoin
                if vecina:
                    self.assertGreaterEqual(px * vecina, .0005, x)                                                 # it rose, most rose; "hardly moved" is not what most did
                else:
                    self.assertTrue(market == "bitcoin" and m * b < b * b / 2 and px * b < b * b, x)               # Bitcoin alone went that far
            if v == "oboje":
                self.assertTrue(vodi and all(px * y > 0 for y in vodi), x)
            if v == "sam":
                self.assertFalse(vodi and all(.5 < px / y < 2 for y in vodi), x)                                   # nobody who moved like them
            if v == "obican":
                self.assertTrue(max(abs(px), abs(s)) < .04 and cesto >= .1, x)                                     # "not unusual", and so says the number under it
        self.assertEqual({v for v, _m in broj}, {"obican", "trziste", "drugi", "oboje", "sam"})
        self.assertTrue(all(broj["drugi", k] > 50 for k in ("mirno", "bitcoin", "ostali")), broj)

    def test_its_own_way_is_rare(self):
        T = D.racun(hod(dana=600, seme=9))
        broj = Counter(x["vrsta"] for i in KARTE for j in range(300, 600) for x in [D.coin(T, i, j)])
        self.assertLess(broj["sam"] / sum(broj.values()), .15, broj)                                           # these go their own way by design; of the real ones 8 of 100
        self.assertGreater(broj["obican"], broj["trziste"])

    def test_the_two_days_of_december(self):
        """3 December: mostly Bitcoin. 4 December: the whole market. From prices, through everything."""
        ostali = {i: (1.1, .02, -.012 - .0018 * n, -.12 - .0035 * n) for n, i in enumerate(i for i in KARTE if i not in PROSINAC)}       # as far apart as they were
        svi = {**PROSINAC, **ostali}
        T = D.racun(hod(zadnje={"btc": [-.103, -.139], **{i: x[2:] for i, x in svi.items()}}, veza={i: x[:2] for i, x in svi.items()}))
        prije, danas = D.trziste(T, len(T["dani"]) - 2), D.trziste(T)
        self.assertEqual((prije["vrsta"], prije["samo_btc"], danas["vrsta"], danas["samo_btc"]), ("bitcoin", 1, "cijelo", 1))
        self.assertEqual((round(prije["btc"], 3), prije["n"], danas["velikih"], prije["velikih"]), (-.103, 30, prije["velikih"] + 1, prije["velikih"]))
        self.assertTrue(-.035 < prije["srednji"] < -.028, prije["srednji"])
        a, b = ({i: D.coin(T, i, len(T["dani"]) - k)["vrsta"] for i in PROSINAC} for k in (2, 1))
        self.assertEqual(a, {"eth": "drugi", "sol": "drugi", "link": "drugi", "trx": "drugi", "near": "sam", "zec": "sam", "hype": "sam", "xrp": "oboje", "bnb": "oboje", "gram": "trziste"})
        self.assertEqual({k: b[k] for k in ("eth", "bnb", "zec", "trx")}, {"eth": "trziste", "bnb": "oboje", "zec": "sam", "trx": "oboje"})
        e = D.coin(T, "eth", len(T["dani"]) - 2)
        self.assertTrue(.09 < e["svoje"] < .13 and e["jos"] == 0, e["svoje"])                                 # about ten points of its own, as never in the year before
        self.assertLess(D.coin(T, "eth")["s"], -.12)                                                         # that day is in the link of the next one, and it still says about 13 %


LOSE = re.compile(r"\b(?i:kupi|prodaj|čekaj|buy|sell|zbog|because|će|will|leverage|korelacij\w*|medijan|median|prag|threshold|beta|regresij\w*)\b|\bNone\b|\bnan\b|[{}]|\.\.|  ")


def dan(vrsta="trziste", **kw):
    """What projekti/dan.coin gives, made up."""
    return {"dan": "2026-12-27", "btc": -.103, "srednji": -.028, "n": 30, "svi": {"btc": -.103, "eth": -.019, "near": .111, "sol": -.025}, "vecina": -1, "market": "bitcoin", "vrsta": vrsta,
            "px": -.124, "s": -.132, "svoje": .008, "inace": .007, "jos": 161, "dana": 365, "udio": .81, **kw}


class Rijeci(unittest.TestCase):
    def reci(self, x, j="hr", now=NOW):
        return S.recenica(x, now, "2026-10-22", j).replace(S.N, " ")

    def test_every_kind_in_both_languages(self):
        for x, hr, en in (
                (dan(market="cijelo"), "Cijena je jučer pala 12,4 %, zajedno s cijelim tržištem. Da je išla za Bitcoinom kao zadnjih mjeseci, pala bi oko 13,2 %.",
                 "Yesterday the price fell 12.4%, together with the whole market. Had it followed Bitcoin as in recent months, it would have fallen about 13.2%."),
                (dan(market="ostali", px=.02, btc=.004, s=.018), "Cijena je jučer porasla 2,0 %, zajedno s Bitcoinom. Da je išla za Bitcoinom kao zadnjih mjeseci, porasla bi oko 1,8 %.",
                 "Yesterday the price rose 2.0%, together with Bitcoin. Had it followed Bitcoin as in recent months, it would have risen about 1.8%."),
                (dan("drugi", px=-.019, s=-.121), "Cijena je jučer pala 1,9 %, slično kao i većina velikih coina. Bitcoin je istog dana pao 10,3 %.",
                 "Yesterday the price fell 1.9%, much like most of the big coins. Bitcoin fell 10.3% that day."),
                (dan("drugi", px=.0301, btc=.0001, market="ostali", vecina=1), "Cijena je jučer porasla 3,0 %, slično kao i većina velikih coina. Bitcoin se istog dana gotovo nije pomaknuo.",
                 "Yesterday the price rose 3.0%, much like most of the big coins. Bitcoin hardly moved that day."),
                (dan("drugi", px=.004, btc=-.053, vecina=0), "Cijena je jučer porasla 0,4 %, a Bitcoin je pao 5,3 %. Ni većina velikih coina nije pala toliko.",
                 "Yesterday the price rose 0.4% and Bitcoin fell 5.3%. Most of the big coins did not fall that much either."),
                (dan("drugi", px=.011, btc=.024, vecina=0), "Cijena je jučer porasla 1,1 %, a Bitcoin 2,4 %. Ni većina velikih coina nije porasla toliko.",
                 "Yesterday the price rose 1.1% and Bitcoin rose 2.4%. Most of the big coins did not rise that much either."),
                (dan("oboje", px=-.081, s=-.163), "Cijena je jučer pala 8,1 %, zajedno s Bitcoinom, ali slabije nego inače. Da je išla za Bitcoinom kao zadnjih mjeseci, pala bi oko 16,3 %.",
                 "Yesterday the price fell 8.1%, together with Bitcoin but less than usual. Had it followed Bitcoin as in recent months, it would have fallen about 16.3%."),
                (dan("oboje", px=-.061, s=.0002, market="ostali"),
                 "Cijena je jučer pala 6,1 %, zajedno s većinom velikih coina, ali jače nego inače. Da je išla za Bitcoinom kao zadnjih mjeseci, gotovo se ne bi pomaknula.",
                 "Yesterday the price fell 6.1%, together with most of the big coins but more than usual. Had it followed Bitcoin as in recent months, it would hardly have moved."),
                (dan("oboje", px=.026, btc=.008, s=.006, market="mirno", vecina=1),
                 "Cijena je jučer porasla 2,6 %, zajedno s većinom velikih coina, ali jače nego inače. Da je išla za Bitcoinom kao zadnjih mjeseci, porasla bi oko 0,6 %.",
                 "Yesterday the price rose 2.6%, together with most of the big coins but more than usual. Had it followed Bitcoin as in recent months, it would have risen about 0.6%."),
                (dan("sam", px=.111, jos=0),
                 "Cijena je jučer išla svojim putem: porasla je 11,1 %, a Bitcoin je pao 10,3 %. Većina velikih coina istog je dana pala. "
                 "Kroz zadnju godinu cijena se nijednom nije toliko odvojila od Bitcoina.",
                 "Yesterday the price went its own way: it rose 11.1% while Bitcoin fell 10.3%. Most of the big coins fell that day. "
                 "Over the last year the price never moved this far away from Bitcoin."),
                (dan("sam", px=-.031, jos=1),
                 "Cijena je jučer išla svojim putem: pala je samo 3,1 %, a Bitcoin 10,3 %. Većina velikih coina istog je dana pala. "
                 "Kroz zadnju godinu cijena se toliko odvojila od Bitcoina još 1 put.",
                 "Yesterday the price went its own way: it fell only 3.1% while Bitcoin fell 10.3%. Most of the big coins fell that day. "
                 "Over the last year the price moved this far away from Bitcoin on 1 other day."),
                (dan("sam", px=.135, btc=.046, jos=23, dana=300, vecina=1),
                 "Cijena je jučer išla svojim putem: porasla je 13,5 %, a Bitcoin samo 4,6 %. Većina velikih coina istog je dana porasla. "
                 "Kroz zadnjih 10 mjeseci cijena se toliko odvojila od Bitcoina još 23 puta.",
                 "Yesterday the price went its own way: it rose 13.5% while Bitcoin rose only 4.6%. Most of the big coins rose that day. "
                 "Over the last 10 months the price moved this far away from Bitcoin on 23 other days."),
                (dan("sam", px=.0001, jos=2, vecina=0),
                 "Cijena je jučer išla svojim putem: gotovo se nije pomaknula, a Bitcoin je pao 10,3 %. Ostali veliki coini istog su dana bili podijeljeni: neki su porasli, "
                 "neki pali. Kroz zadnju godinu cijena se toliko odvojila od Bitcoina još 2 puta.",
                 "Yesterday the price went its own way: it hardly moved while Bitcoin fell 10.3%. The other big coins were split that day: some rose, some fell. "
                 "Over the last year the price moved this far away from Bitcoin on 2 other days."),
                (dan("obican", px=-.003, btc=-.001), "Cijena je jučer pala 0,3 %, a Bitcoin 0,1 %. Većina velikih coina istog je dana pala. Za ovaj coin takav dan nije neobičan.",
                 "Yesterday the price fell 0.3% and Bitcoin fell 0.1%. Most of the big coins fell that day. Such a day is not unusual for this coin."),
                (dan("obican", px=.013, btc=-.02), "Cijena je jučer porasla 1,3 %, a Bitcoin je pao 2,0 %. Većina velikih coina istog je dana pala. Za ovaj coin takav dan nije neobičan.",
                 "Yesterday the price rose 1.3% and Bitcoin fell 2.0%. Most of the big coins fell that day. Such a day is not unusual for this coin."),
                (dan("obican", px=-.0004, btc=.013, vecina=0),
                 "Cijena se jučer gotovo nije pomaknula, a Bitcoin je porastao 1,3 %. Ostali veliki coini istog su dana bili podijeljeni: neki su porasli, neki pali. "
                 "Za ovaj coin takav dan nije neobičan.",
                 "Yesterday the price hardly moved and Bitcoin rose 1.3%. The other big coins were split that day: some rose, some fell. Such a day is not unusual for this coin."),
                (dan("premalo", px=.012, **dict.fromkeys(("s", "svoje", "inace", "jos", "dana", "udio"))),
                 "Cijena je jučer porasla 1,2 %, a Bitcoin je pao 10,3 %. Većina velikih coina istog je dana pala. "
                 "Ovu cijenu pratimo tek od 22.10.2026., a to je premalo dana da bismo rekli ide li inače za Bitcoinom.",
                 "Yesterday the price rose 1.2% and Bitcoin fell 10.3%. Most of the big coins fell that day. "
                 "We have followed this price only since 22 Oct 2026: too few days to say whether it usually follows Bitcoin.")):
            self.assertEqual([self.reci(x, j) for j in ("hr", "en")], [hr, en])
            for s in (hr, en):
                self.assertNotRegex(s, LOSE)

    def test_both_languages_have_every_sentence_with_the_same_numbers(self):
        def polja(x):
            if isinstance(x, dict):
                return {k: polja(v) for k, v in x.items()}
            return tuple(map(polja, x)) if isinstance(x, tuple) else sorted({m.lower() for m in re.findall(r"{(\w+)}", x)})
        self.assertEqual(polja(S.TX["hr"]), polja(S.TX["en"]))

    def test_too_few_days_only_when_they_are_few(self):
        """A coin of many years whose last months have holes is not "followed only since" its first day."""
        x = dan("premalo", px=.012, **dict.fromkeys(("s", "svoje", "inace", "jos", "dana", "udio")))
        for od, kratko in (("2026-08-29", True), ("2026-08-28", False), ("2023-12-24", False)):              # with a price of the 28th there are 122 of them, enough
            hr, en = (S.recenica(x, NOW, od, j).replace(S.N, " ") for j in ("hr", "en"))
            self.assertEqual(("pratimo tek od" in hr, "only since" in en), (kratko, kratko), od)
            self.assertEqual((hr.endswith(" Većina velikih coina istog je dana pala. Zasad ne možemo reći ide li ova cijena inače za Bitcoinom."),
                              en.endswith(" Most of the big coins fell that day. For now we cannot say whether this price usually follows Bitcoin.")), (not kratko,) * 2)

    def test_yesterday_only_while_it_is(self):
        """A day ends at 1 in the morning in Zagreb and its prices come at 6."""
        ponoc = NOW - 9.5 * 3600                                                                              # 28 December, 00:00 in Zagreb
        for sati, hr, en in ((.5, "je jučer pala", "Yesterday the"), (23.9, "je jučer pala", "Yesterday the"), (24.1, "je 27.12.2026. pala", "On 27 Dec 2026 the"),
                             (100, "je 27.12.2026. pala", "On 27 Dec 2026 the")):
            self.assertIn(hr, self.reci(dan(), "hr", ponoc + sati * 3600))
            self.assertTrue(self.reci(dan(), "en", ponoc + sati * 3600).startswith(en))

    def test_how_much_goes_with_bitcoin(self):
        for udio, hr, en in ((.81, "Inače uglavnom ide za Bitcoinom. Od 100 dijelova njezina kretanja kroz zadnju godinu 81 ide zajedno s Bitcoinom.",
                              "It usually follows Bitcoin. Of 100 parts of its movement over the last year, 81 go together with Bitcoin."),
                             (.44, "Inače samo dijelom ide za Bitcoinom. Od 100 dijelova njezina kretanja kroz zadnju godinu 44 idu zajedno s Bitcoinom.",
                              "It usually follows Bitcoin only in part. Of 100 parts of its movement over the last year, 44 go together with Bitcoin."),
                             (.0001, "Inače slabo ide za Bitcoinom. Od 100 dijelova njezina kretanja kroz zadnju godinu 1 ide zajedno s Bitcoinom.",
                              "It usually follows Bitcoin only loosely. Of 100 parts of its movement over the last year, 1 goes together with Bitcoin.")):
            self.assertEqual([S._godina(dan(udio=udio), j) for j in ("hr", "en")], [hr, en])
        self.assertEqual(S._godina(dan(udio=None), "hr"), "")
        for t in S.TX.values():                                                                              # "its own way" is said of one day, never of a coin: most days it goes with the others
            self.assertNotRegex(" ".join(t["inace"]), "svojim putem|own way")

    def test_the_numbers_add_up_as_they_are_shown(self):
        r = random.Random(3)
        for _ in range(300):
            px, s = r.gauss(0, .05), r.gauss(0, .05)
            h = S._brojke(dan(px=px, s=s, svoje=px - s), "eth", "en")
            a, b, c = (float(x.replace("−", "-").rstrip("%")) for x in re.findall(r"</span><span>([+−]?[\d.]+%)", h)[:3])
            self.assertAlmostEqual(a - b, c, 6)

    def test_every_number_stands_beside_its_own_words(self):
        for j, red in (("hr", [("Ethereum", "−12,4 %"), ("Da je išla za Bitcoinom kao zadnjih mjeseci", "−13,1 %"), ("Razlika: samo Ethereum", "+0,7 % inače oko 0,9 %"),
                               ("Dana s barem tolikom razlikom", "161 od 365"), ("Bitcoin", "−10,3 %"), ("Srednji od 30 velikih coina", "−2,8 % pola bolje, pola lošije")]),
                       ("en", [("Ethereum", "−12.4%"), ("Had it followed Bitcoin as in recent months", "−13.1%"), ("The difference: Ethereum alone", "+0.7% usually about 0.9%"),
                               ("Days with at least such a difference", "161 of 365"), ("Bitcoin", "−10.3%"), ("The middle one of 30 big coins", "−2.8% half better, half worse")])):
            h = S._brojke(dan(s=-.131, svoje=.007, inace=.009), "eth", j)
            self.assertEqual([tuple(tekst(x) for x in li) for li in re.findall(r"<li class=dv><span>(.*?)</span>(.*?)</li>", h)], red)

    def test_the_middle_of_so_many_coins(self):
        self.assertEqual([S._srednji({"n": n}, "hr") for n in (12, 21, 22, 30)],
                         ["Srednji od 12 velikih coina", "Srednji od 21 velikog coina", "Srednji od 22 velika coina", "Srednji od 30 velikih coina"])


class Slika(unittest.TestCase):
    def test_every_coin_once_and_none_over_another(self):
        r = random.Random(6)
        for _ in range(150):
            sirina = r.choice((.002, .02, .15))
            svi = {i: r.gauss(r.choice((-.1, 0, .05)), sirina) for i in ("btc", *KARTE)}
            id = r.choice((None, *KARTE))
            h = S.slika(dan(svi=svi, btc=svi["btc"]), r.choice(("hr", "en")), id)
            t = [(float(x), float(y)) for x, y in re.findall(r'<circle cx="([\d.]+)%" cy="([\d.]+)"', h)]
            self.assertEqual((len(t), h.count("<title>")), (31, 31))
            visina = int(re.search(r'height="(\d+)"', h)[1])
            for n, (x, y) in enumerate(t):
                self.assertTrue(3 < x < 97 and 5 < y < visina - 46, (x, y, visina))
                for a, b in t[n + 1:]:
                    self.assertGreater(math.hypot((x - a) * S.PLOT / 100, y - b), S.RAZMAK - .5)            # on the narrowest phone
            self.assertEqual(h.count("font-weight=600"), 1 + bool(id))                                       # two names at most, the rest are dots
            self.assertNotRegex(h, r'(?i)<style|<script|\sid=|class=|None|nan')
        t = D.trziste(D.racun(hod()))                                                                        # the picture of the market alone, for the first screen
        self.assertEqual(S.slika(t, "hr").count("<circle"), 31)

    def test_no_name_lies_on_a_dot_or_leaves_the_picture(self):
        """In the browser no name of the 30 is wider than 130 px, a short one has at most 8.7 px a letter; the page leaves 16 px beside the picture."""
        r = random.Random(7)
        for n in range(400):
            sirina, id = r.choice((.004, .02, .06)), KARTE[n % 30]
            svi = {i: r.gauss(r.choice((-.05, 0, .03)), sirina) for i in ("btc", *KARTE)}
            svi[id] = r.choice((min(svi.values()) - .02, max(svi.values()) + .02, r.gauss(0, .03)))
            h = S.slika(dan(svi=svi, btc=svi["btc"]), ("hr", "en")[n % 2], id)
            tocke = [(float(x), float(y), float(q)) for x, y, q in re.findall(r'<circle cx="([\d.]+)%" cy="([\d.]+)" r=([\d.]+)', h)]
            imena = re.findall(r'<text x="([\d.]+)%" y="(-?\d+)" text-anchor=(\w+) font-size=14[^>]*>([^<]+)<', h)
            self.assertEqual((len(tocke), len(imena)), (31, 2))
            for w in (S.PLOT, 358):
                for x, y, sidro, ime in imena:
                    x, y, dug = float(x) * w / 100, float(y), min(130, 8.7 * len(ime))
                    lijevo = x - {"start": 0, "middle": .5, "end": 1}[sidro] * dug
                    self.assertTrue(-15 < lijevo and lijevo + dug < w + 15, (ime, sidro, x, w))
                    for a, b, q in tocke:
                        a = a * w / 100
                        self.assertFalse(lijevo - q < a < lijevo + dug + q and y - 11 - q < b < y + 3 + q, (ime, x, y, a, b))

    def test_the_dots_are_seen(self):
        """How many fell and how many rose is what the picture is for: a dot needs 3 to 1 against the page."""
        boje = dict(re.findall(r"--(mut|bg):(#(?:[0-9a-f]{6}|[0-9a-f]{3}))\b", H.CSS[H.CSS.index(":root{"):].split("}", 1)[0]))
        rgb = {k: [int(x, 16) for x in re.findall("..", v[1:] if len(v) == 7 else "".join(2 * z for z in v[1:]))] for k, v in boje.items()}
        o = float(re.search(r'<g fill="var\(--mut\)" fill-opacity=([\d.]+)>', S.slika(dan(), "hr", "eth"))[1])
        tocka = "#" + "".join(f"{round(o * a + (1 - o) * b):02x}" for a, b in zip(rgb["mut"], rgb["bg"]))
        self.assertGreaterEqual(contrast(tocka, "#" + "".join(f"{b:02x}" for b in rgb["bg"])), 3)

    def test_what_it_says_without_eyes(self):
        h = S.slika(dan(btc=-.103), "hr", "near").replace(S.N, " ")
        self.assertIn('role=img aria-label="Bitcoin −10,3 %; Srednji od 30 velikih coina −2,8 %; NEAR +11,1 %"', h)
        self.assertEqual([x for x in re.findall(r">([^<>]+)</text>", h)], ["−5 %", "0", "+5 %", "+10 %", "Bitcoin −10,3 %", "NEAR +11,1 %"])       # −10 would touch Bitcoin's line

    def test_a_quiet_day_looks_quiet(self):
        x = {i: .0005 * n for n, i in enumerate(("btc", *KARTE[:12]))}
        t = [float(v) for v in re.findall(r'<circle cx="([\d.]+)%"', S.slika(dan(svi=x, btc=0.0), "en", KARTE[0]))]
        self.assertLess(max(t) - min(t), 12)


class Baza(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, d, True)
        self.db = os.path.join(d, "projekti.db")
        for p in (mock.patch.dict(os.environ, {"PROJEKTI_DB": self.db, "PROGNOZA_DB": os.path.join(d, "prognoza.db")}), mock.patch.dict(S._K, v=(None, None))):
            p.start()
            self.addCleanup(p.stop)

    def upisi(self, n):
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            c.executescript(P.SCHEMA + serija.SCHEMA)
            c.executemany("INSERT OR REPLACE INTO serija VALUES (?,?,?,1e9,1e6)", [(i, d, p) for i, x in n.items() for d, p in x])

    def sql(self, q, *a):
        with contextlib.closing(sqlite3.connect(self.db)) as c, c:
            return c.execute(q, a).fetchall()


class Stranica(Baza):
    def str(self, id="eth", j="hr", now=NOW):
        with mock.patch("builtins.print") as log:
            h = projektistr.stranica(id, now)[1]
        log.assert_not_called()                                                                              # no block failed
        return run_ui._dio(200, h.encode(), None, True, j)[1].decode()

    def blok(self, id="eth", j="hr", now=NOW):
        m = re.search(rf'(?s)<section><h2 data-sec="">{re.escape(S.TX[j]["naslov"])}</h2>.*?</section>', self.str(id, j, now))
        return m and m[0]

    def test_the_block_on_every_page(self):
        SJ.seed(self.db, NOW)
        SJ.serija(self.db, NOW)
        for id in KARTE:
            for j in ("hr", "en"):
                h = self.blok(id, j)
                t = tekst(h)
                self.assertNotRegex(t.replace(" Ai ", " "), LOSE, id)
                self.assertEqual(nalazi("/projekti", t), [])
                self.assertEqual((h.count("<svg"), h.count("<circle"), h.count("<details>"), h.count("<li class=dv>")), (1, 31, 1, 6 if id != "aero" else 3), id)
                self.assertTrue(h.index("<p>") < h.index("<svg") < h.index("<details>") < h.index("<li class"))      # the conclusion, the picture, the numbers closed
                self.assertNotRegex(h, r"\d [%$]|<h2[^>]*>[^<]*</h2>.*<h2|CoinGecko|<style|<section.*<section")
                self.assertIn(S.TX[j]["dan"].split(". ")[-1], t.replace("&#x27;", "'"))                       # what happened, not where the price goes
            self.assertEqual(self.str(id).count("Data by CoinGecko API"), 1)
        self.assertIn("Ovu cijenu pratimo tek od 22.10.2026., a to je premalo dana", tekst(self.blok("aero")))        # 67 days: the day, no verdict
        self.assertNotIn("Od 100 dijelova", tekst(self.blok("aero")))

    def test_the_words_of_the_block_are_those_of_the_day(self):
        self.upisi(hod(zadnje={"btc": [-.05], "near": [.12], "eth": [-.055], **{i: [-.05] for i in KARTE if i not in ("near", "eth")}}, veza={"eth": (1.1, .006), "near": (1.5, .02)}))
        self.assertIn("Cijena je jučer pala 5,5 %, zajedno s cijelim tržištem.", tekst(self.blok("eth")))
        self.assertIn("went its own way: it rose 12.0% while Bitcoin fell 5.0%", tekst(self.blok("near", "en")))
        h = self.blok("near")
        self.assertEqual(re.findall(r"font-weight=600[^>]*>([^<]*)<", h), ["Bitcoin −5,0\u00a0%", "NEAR +12,0\u00a0%"])
        self.assertRegex(tekst(h), r"Svi coini, od najboljeg: NEAR \+12,0 %, .*, Ethereum −5,5 %\.")

    def test_whether_it_moved_alone_or_with_most(self):
        """The question of the block, answered from the prices on: with most, against most, or Bitcoin alone. Every sentence agrees with the dots and with the count under it."""
        def dani(b, svi, **moj):
            return {"btc": [b], **{i: [svi(n)] for n, i in enumerate(KARTE)}, **{k: [v] for k, v in moj.items()}}
        pali, pola, digli = (lambda n: -.03 - .0004 * n), (lambda n: (.008 + .0005 * n) * (-1) ** n), (lambda n: .011 + .0002 * n)
        for zadnje, id, hr, puta in (
                (dani(-.02, pali, avax=.04), "avax", "Cijena je jučer išla svojim putem: porasla je 4,0 %, a Bitcoin je pao 2,0 %. Većina velikih coina istog je dana pala. Kroz ", False),
                (dani(-.02, pali, zec=.04), "zec", "Cijena je jučer porasla 4,0 %, a Bitcoin je pao 2,0 %. Većina velikih coina istog je dana pala. Za ovaj coin takav dan nije neobičan.", True),
                (dani(-.031, lambda n: -.008 - .0002 * n, link=.006), "link", "Cijena je jučer išla svojim putem: porasla je 0,6 %, a Bitcoin je pao 3,1 %. Većina velikih coina istog je dana pala. Kroz ", False),
                (dani(-.053, pola, xrp=.004), "xrp", "Cijena je jučer porasla 0,4 %, a Bitcoin je pao 5,3 %. Ni većina velikih coina nije pala toliko.", False),
                (dani(-.003, digli, cake=.013), "cake", "Cijena je jučer porasla 1,3 %, slično kao i većina velikih coina. Bitcoin je istog dana pao 0,3 %.", True)):
            self.upisi(hod(zadnje=zadnje, veza={**{i: (1.1, .012) for i in KARTE}, "zec": (1.1, .045), "cake": (1.1, .02)}))
            t = tekst(self.blok(id))
            self.assertRegex(t.split(" Bitcoin −")[0], f"^Cijelo tržište ili samo ovaj coin\\? {hr}")
            k, n = map(int, re.search(r"Dana s barem tolikom razlikom (\d+) od (\d+)", t).groups())
            self.assertEqual((k >= .1 * n, n), (puta, 365), id)

    def test_a_hole_in_a_long_past(self):
        n = hod(dana=600)
        n["eth"] = [x for x in n["eth"] if not iso(44) <= x[0] <= iso(10)]
        self.upisi(n)
        t = tekst(self.blok())
        self.assertIn("Zasad ne možemo reći ide li ova cijena inače za Bitcoinom.", t)
        self.assertNotIn("tek od", t)

    def test_a_day_that_is_not_over_is_not_read(self):
        n = hod(dana=200)
        self.upisi(n)
        prije = self.blok()
        self.upisi({i: [(iso(-1), 2 * x[-1][1])] for i, x in n.items()})                                       # the 28th, at half past eight in the morning
        self.assertEqual({x[-1][0] for x in serija.cijene(NOW).values()}, {iso(0)})
        S._K["v"] = (None, None)
        self.assertEqual(self.blok(), prije)

    def test_a_morning_when_the_prices_come_in_parts(self):
        """Yesterday is said of a coin only when enough of the others have it too; until then the day before, with its date."""
        n = hod(dana=200)
        cekaju = KARTE[19:]
        self.upisi({i: x if i not in cekaju else x[:-1] for i, x in n.items()})
        self.assertIn("26.12.2026.", tekst(self.blok(KARTE[0])).split("Prikaži brojke")[0])
        self.upisi({KARTE[19]: n[KARTE[19]][-1:]})
        self.assertIn("jučer", tekst(self.blok(KARTE[0])).split("Prikaži brojke")[0])
        self.assertIn("Srednji od 20 velikih coina", tekst(self.blok(KARTE[0])))
        self.assertIn("26.12.2026.", tekst(self.blok(KARTE[25])).split("Prikaži brojke")[0])                 # its own price of yesterday is still missing
        self.assertEqual(len(S.rijeci_top30(NOW)), 20)

    def test_the_ledger_waits_for_the_last_coin(self):
        """What is written there stays, so not a word from half of the prices of a morning; after the last try of the day it takes those that came."""
        n = hod(dana=200)
        self.upisi({i: x if i not in KARTE[25:] else x[:-1] for i, x in n.items()})
        self.assertEqual([len(S.opisi(NOW + h * 3600)) for h in (0, 12, 13)], [0, 0, 25])                    # 08:30, 20:30 and 21:30 UTC
        self.upisi({i: n[i][-1:] for i in KARTE[25:]})
        self.assertEqual(len(S.opisi(NOW)), 30)
        self.sql("DELETE FROM serija WHERE id=? AND dan>?", KARTE[5], iso(2))                                # one that has been silent for days is not waited for
        self.assertEqual(len(S.opisi(NOW)), 29)

    def test_the_coins_of_the_macro_page_are_none_of_them(self):
        """The same job stores the prices of the 30 largest coins that have no card of ours, under "cg:<id>" (serija.dodatni). They have no name and no page here: not a
        dot, not a word and not a number of a project's page comes from them, and the ledger does not wait for them."""
        n = hod(dana=200)
        self.upisi(n)
        prije, zapis = {(i, j): self.str(i, j) for i in ("eth", "zec") for j in ("hr", "en")}, S.opisi(NOW)
        for i, zadnje in (("cg:monero", .092), ("cg:dogecoin", -.31)):
            self.upisi({i: [(d, p * (1 + zadnje * (d == iso(0)))) for d, p in n["sol"]]})
        self.upisi({"cg:litecoin": n["sol"][:-1]})                                                           # and one that still waits for the price of yesterday
        self.assertEqual(len(self.sql("SELECT DISTINCT id FROM serija")), 34)
        S._K["v"] = (None, None)
        self.assertEqual(set(serija.cijene(NOW)), {"btc", *KARTE})
        self.assertEqual({k: self.str(*k) for k in prije}, prije)
        self.assertIn("Srednji od 30 velikih coina", tekst(prije["eth", "hr"]))
        self.assertEqual((S.opisi(NOW), len(zapis)), (zapis, 30))

    def test_no_day_no_block(self):
        self.assertIsNone(self.blok())                                                                       # no prices at all: the page stands without it
        self.upisi(hod(dana=200))
        self.assertIsNotNone(self.blok())
        self.assertIn("Cijena je 27.12.2026. ", tekst(self.blok(now=NOW + 5 * DAY)).replace("Cijena se", "Cijena je"))
        self.assertIsNone(self.blok(now=NOW + 8 * DAY))                                                      # it goes with the price above it
        self.sql("DELETE FROM serija WHERE id='btc' AND dan>?", iso(12))
        self.assertIsNone(self.blok())                                                                       # the last day beside Bitcoin is too long ago
        self.sql("DELETE FROM serija WHERE id='btc'")
        self.assertIsNone(self.blok())

    def test_a_failure_takes_only_this_block(self):
        self.upisi(hod(dana=200))
        with mock.patch.object(D, "coin", side_effect=ZeroDivisionError("x")), mock.patch("builtins.print") as log:
            h = projektistr.stranica("eth", NOW)[1]
        self.assertIn("projekti: blok: ZeroDivisionError", log.call_args_list[0].args[0])
        self.assertTrue(S.TX["hr"]["naslov"] not in h and "<h2 data-sec=\"\">Cijena</h2>" in h and "Rizici" in h)

    def test_counted_once_until_the_prices_change(self):
        self.upisi(hod(dana=200))
        with mock.patch.object(D, "racun", wraps=D.racun) as m:
            for id in ("eth", "sol", "eth"):
                self.blok(id)
            S.redak_danas("hr", NOW)
            self.assertEqual(m.call_count, 1)
            prije = tekst(self.blok())
            self.sql("UPDATE serija SET px=px*1.5 WHERE id='eth' AND dan=?", iso(0))
            self.assertNotEqual(tekst(self.blok()), prije)
            self.assertEqual(m.call_count, 2)
            self.blok(now=NOW + DAY)                                                                         # another day: what counts as over may have changed
            self.assertEqual(m.call_count, 3)
        with mock.patch.object(P, "_redci", return_value=[]), mock.patch.dict(S._K, v=(None, None)):         # the file is locked for a moment
            self.assertEqual(S._racun(NOW), {})
            self.assertEqual(S._K["v"], (None, None))                                                        # not kept
        self.assertIsNotNone(self.blok())

    def test_a_page_is_not_slower(self):
        SJ.seed(self.db, NOW)
        SJ.serija(self.db, NOW)
        self.str()                                                                                           # the first page counts the table for all
        c = {"k": P.karton("eth"), "now": NOW, "s": {"od": "2024-12-28"}}
        t = time.process_time()
        for _ in range(20):
            self.assertTrue(S.blok(c, projektistr.TX["hr"], "hr"))
        self.assertLess((time.process_time() - t) / 20, .03)                                                 # about 0.001 where it was written


class Spremno(Baza):
    """What waits for the owner or for another part of the app: it works, and no page calls it."""

    def dan(self, b, m, **kw):
        self.upisi(hod(zadnje={"btc": [b], **{i: [m] for i in KARTE}}, **kw))

    def test_the_line_of_the_first_screen(self):
        for b, m, hr, en in (
                (-.139, -.155, "Jučer je palo cijelo tržište: Bitcoin 13,9 %, a srednji od 30 velikih coina 15,5 %.", "Yesterday the whole market fell: Bitcoin 13.9%, the middle one of 30 big coins 15.5%."),
                (.046, .026, "Jučer je poraslo cijelo tržište: Bitcoin 4,6 %, a srednji od 30 velikih coina 2,6 %.", "Yesterday the whole market rose: Bitcoin 4.6%, the middle one of 30 big coins 2.6%."),
                (-.001, -.002, "Jučer je tržište bilo mirno: Bitcoin −0,1 %, a srednji od 30 velikih coina −0,2 %.", "Yesterday the market was quiet: Bitcoin −0.1%, the middle one of 30 big coins −0.2%."),
                (.035, .004, "Jučer je rastao uglavnom Bitcoin (+3,5 %), a srednji od 30 velikih coina samo +0,4 %.", "Yesterday it was mostly Bitcoin that rose (+3.5%), the middle one of 30 big coins only +0.4%."),
                (-.04, .012, "Jučer je Bitcoin pao 4,0 %, a srednji od 30 velikih coina porastao je 1,2 %.", "Yesterday Bitcoin fell 4.0% while the middle one of 30 big coins rose 1.2%."),
                (.002, -.06, "Jučer su pali uglavnom drugi coini: srednji od 30 velikih coina −6,0 %, a Bitcoin +0,2 %.",
                 "Yesterday it was mostly the other coins that fell: the middle one of 30 big coins −6.0%, Bitcoin +0.2%.")):
            self.dan(b, m)
            self.assertEqual([S.redak_danas(j, NOW).replace(S.N, " ") for j in ("hr", "en")], [hr, en])
            for s in (hr, en):
                self.assertNotRegex(s, LOSE)
                self.assertEqual(nalazi("/pregled", s), [])

    def test_how_often_the_others_did_not_follow(self):
        n = hod(zadnje={"btc": [-.06, .07, -.08, -.103], **{i: [-.001, .06, -.07, -.028] for i in KARTE}})
        self.upisi(n)
        with mock.patch.object(D, "VELIK", .055):                                                            # no such day in the made-up past before these four
            hr, en = (S.redak_danas(j, NOW).replace(S.N, " ") for j in ("hr", "en"))
        self.assertTrue(hr.endswith("samo −2,8 %. To se od 16.8.2025. dogodilo 2 od 3 puta kad je Bitcoin pao 5 % ili više."), hr)
        self.assertTrue(en.endswith("only −2.8%. Since 16 Aug 2025 that happened 2 of the 3 times Bitcoin fell 5% or more."), en)

    def test_an_old_day_says_its_date_and_then_nothing(self):
        self.dan(-.139, -.155)
        self.assertTrue(S.redak_danas("hr", NOW + DAY).startswith("27.12.2026. je palo cijelo tržište"))
        self.assertTrue(S.redak_danas("en", NOW + DAY).startswith("On 27 Dec 2026 the whole market fell"))
        self.assertEqual((S.redak_danas("hr", NOW + 2 * DAY), S.rijeci_top30(NOW + 2 * DAY), S.opisi(NOW + 2 * DAY)), ("", {}, []))
        os.remove(self.db)
        self.assertEqual((S.redak_danas("en", NOW), S.rijeci_top30(NOW), S.opisi(NOW)), ("", {}, []))

    def test_a_few_words_for_a_row(self):
        svi = {i: [-.1 - .002 * (n % 5)] for n, i in enumerate(KARTE)}
        self.upisi(hod(zadnje={"btc": [-.1], **svi, "near": [.12], "trx": [-.05]}, veza={"trx": (.05, .004), "eth": (1, .006)}))
        r = S.rijeci_top30(NOW)
        self.assertEqual(set(r), {k["cg"] for k in P.kartoni()})
        self.assertEqual([r[x] for x in ("ethereum", "near", "tron")], [{"hr": "s tržištem", "en": "with the market"}, {"hr": "svojim putem", "en": "its own way"},
                                                                       {"hr": "s tržištem, jače", "en": "with the market, more"}])
        self.assertTrue(all(len(x) < 24 for v in r.values() for x in v.values()))
        self.assertEqual({v: S.TX["hr"]["rijec"][v].format(**S._s_kim(dan(v, market="ostali"), S.TX["hr"], "rijec_s")) for v in S.TX["hr"]["rijec"]},
                         {"obican": "običan dan", "trziste": "s Bitcoinom", "oboje": "s drugima, slabije", "drugi": "kao i drugi", "podijeljeni": "drukčije od Bitcoina", "sam": "svojim putem"})

    def test_the_rows_for_the_ledger(self):
        """A sentence is asked for again and again; the ledger keeps the first (its own tests), and until the source corrects something it is the same one."""
        n = hod(zadnje={"btc": [-.139], **{i: [-.155] for i in KARTE}})
        self.upisi(n)
        a, b = S.opisi(NOW), S.opisi(NOW + 1.2 * DAY)                                                        # a day later, before new prices came
        self.assertEqual((a, len(a)), (b, 30))
        self.assertEqual({(x["vrsta"], x["kad"], x["v"], x["vidljivo"]) for x in a}, {("opis", int(NOW - 8.5 * 3600), "1", 1)})             # the moment that day ended
        e = next(x for x in a if x["coin"] == "eth")
        self.assertTrue(e["hr"].startswith("Cijena je jučer pala 15,5") and e["en"].startswith("Yesterday the price fell 15.5%"))
        self.assertIn(tekst(e["hr"]), tekst(projektistr.stranica("eth", NOW)[1]))                            # what a reader saw
        self.sql("UPDATE serija SET px=px*.99 WHERE id='eth' AND dan=?", iso(0))
        c = next(x for x in S.opisi(NOW) if x["coin"] == "eth")
        self.assertEqual({k: e[k] == c[k] for k in e}, {"vrsta": True, "coin": True, "kad": True, "v": True, "vidljivo": True, "hr": False, "en": False})       # one row, so the first stays


class Odvojeno(unittest.TestCase):
    def test_who_reads_it(self):
        """The page of a project and the new look (ui/danas.py, ui/coini.py, their sentence makrosit/stanje.py). Nothing that trades, scores or notifies, no public page."""
        citac = re.compile(r"(?m)^\s*(?:from|import)\b[^\n]*\bdanstr\b|\bdanstr\.(?!py\b)\w|^\s*from projekti import [^\n]*\bdan\b|^\s*(?:from|import) projekti\.dan\b")
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output", "tests")]
            for f in fs:
                if f.endswith((".py", ".json", ".sh", ".yaml", ".yml")):
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        if citac.search(x.read()):
                            tko.add(os.path.relpath(os.path.join(d, f), ROOT))
        self.assertEqual(tko, {"ui/danstr.py", "ui/projektistr.py", "ui/danas.py", "ui/coini.py", "makrosit/stanje.py"})
        with open(os.path.join(ROOT, "ui", "projektistr.py"), encoding="utf-8") as f:
            self.assertEqual(re.findall(r"danstr[.\w]*", f.read()), ["danstr", "danstr.blok"])

    def test_no_clock_no_database_no_network(self):
        with open(os.path.join(ROOT, "projekti", "dan.py"), encoding="utf-8") as f:
            self.assertEqual(re.findall(r"(?m)^\s*(?:from|import) (\w+)", f.read()), ["datetime", "math", "statistics"])
        with open(os.path.join(ROOT, "ui", "danstr.py"), encoding="utf-8") as f:
            self.assertNotRegex(f.read(), r"(?i)sqlite|\bselect\b|urllib|requests|https?:|binance")


if __name__ == "__main__":
    unittest.main()
