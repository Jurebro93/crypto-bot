"""Projects followed on the blockchain (27.12., lanac/, ui/lanacstr.py). Offline: a made-up node answers in the shapes of the public one
(tests/fixtures/lanac_pump_27_12.json). The repository is public: every recipient, large holder, amount and transaction here is invented."""
import base64
import collections
import copy
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lanac import citac as C  # noqa: E402
from lanac import podaci as L  # noqa: E402
from lanac import posao as P  # noqa: E402
from longtail import pumpcurve as pc  # noqa: E402
from ui import lanacstr as S  # noqa: E402

D, H = 86400, 3600
NOW = 1798362000 + 10 * H      # 27 December 2026, 19:00 UTC
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
with open(os.path.join(ROOT, "tests", "fixtures", "lanac_pump_27_12.json"), encoding="utf-8") as _f:
    UZ = json.load(_f)
TX = UZ["tx"]
CFG = C.config()
POPIS = CFG["projekti"][0]          # what the repository knows
M = POPIS["mint"]


def osoba(ime, grupa, primljeno):
    w = pc.b58encode(hashlib.sha256(f"izmišljeno {ime}".encode()).digest())
    return {"novcanik": w, "racun": C.racun_tokena(w, M, POPIS["program"]), "grupa": grupa, "primljeno": primljeno}


PRIM = [osoba(f"primatelj {i}", "primatelj", 1e8 * (1 + i % 12)) for i in range(142)]
NAP = [osoba(f"napunjen {i}", "napunjen", (60 - 5 * i) * 1e9) for i in range(8)]
KASNIJI = [osoba(f"kasniji {i}", "primio", (20 + i) * 1e9) for i in range(3)]
SPREMISTE = osoba("spremište", "vjerojatno_burza", 9e9)
OTKAZAN, SITAN = osoba("otkazan", "", 0), osoba("sitan", "", 100)
PR = dict(POPIS, novcanici=POPIS["novcanici"] + NAP + KASNIJI + PRIM)      # what the pass has to find on the chain
RIZNICA = next(n for n in PR["novcanici"] if n["grupa"] == "riznica")
ISPLATE = [n for n in PR["novcanici"] if n["grupa"] == "isplate"]
OTKUP = PR["novcanici"][0]["novcanik"]
SOL = lambda ts: 55.0  # noqa: E731
BURZA = next(n["novcanik"] for n in PR["novcanici"] if n["grupa"] == "burza")
VJ = SPREMISTE["novcanik"]


def tx(ts, promjene, sig, burn=False, program=None, sol=None):
    """A transaction that changes the token balances {owner: change}; sol = {wallet: change in SOL}."""
    pre, post = [], []
    for i, (o, k) in enumerate(promjene.items()):
        a = 10 ** 18
        for gdje, x in ((pre, a), (post, a + round(k * 1e6))):
            gdje.append({"accountIndex": i, "mint": M, "owner": o, "uiTokenAmount": {"amount": str(x), "decimals": 6}})
    sol = sol or {}
    return {"blockTime": int(ts), "transaction": {"signatures": [sig], "message": {
        "accountKeys": [{"pubkey": k} for k in sol], "instructions": ([{"programId": C.ATA, "parsed": {"type": "burnChecked", "info": {"mint": M}}}] if burn else [])
        + ([{"programId": program}] if program else [])}},
        "meta": {"err": None, "preBalances": [10 ** 12] * len(sol), "postBalances": [10 ** 12 + round(v * 1e9) for v in sol.values()],
                 "innerInstructions": [], "preTokenBalances": pre, "postTokenBalances": post}}


def ugovor(salje, n, isplaceno, otkazan=0):
    """A payout contract as the chain gives it (the first 209 bytes)."""
    d = bytearray(b"\x01" * C.UG_DULJINA)
    for o, x in ((C.UG_ISPLACENO, round(isplaceno * 1e6)), (C.UG_OTKAZAN, otkazan)):
        d[o:o + 8] = x.to_bytes(8, "little")
    for o, a in ((C.UG_SALJE, salje), (C.UG_PRIMA, n["novcanik"]), (C.UG_RACUN, n["racun"]), (C.UG_TOKEN, M)):
        d[o:o + 32] = pc.b58decode(a)
    return {"pubkey": "x", "account": {"owner": C.RASPORED, "data": [base64.b64encode(bytes(d)).decode(), "base64"]}}


LANS = P.lansiranje(POPIS)


def i_oba(n):
    return n in PRIM[60:100]


class Cvor:
    """The node: what it was asked, and answers in the recorded shapes."""

    def __init__(self):
        self.pitano, self.ponuda = [], 814914598852865977
        self.stanje = {n["racun"]: (n["novcanik"], n.get("primljeno") or 5e9) for n in [*PR["novcanici"], SPREMISTE]}
        self.vrh = [n["racun"] for n in PR["novcanici"][:19]] + [SPREMISTE["racun"]]
        self.programi, self.sol, self.tx, self.pada = set(), {}, {}, set()
        a, b = (n["novcanik"] for n in ISPLATE)          # some recipients have contracts of both payout wallets, some two of one
        self.ugovori = {a: [ugovor(a, n, n["primljeno"] / 2) for n in PRIM[:100] for _ in range(1 if i_oba(n) else 2)] + [ugovor(a, OTKAZAN, 0, 5)],
                        b: [ugovor(b, n, n["primljeno"] / 2) for n in PRIM[60:] for _ in range(1 if i_oba(n) else 2)]}
        r = RIZNICA["novcanik"]
        self.riznica = [tx(LANS + 3600 + i, {r: -10, n["novcanik"]: 10}, f"proba{i}") for i, n in enumerate(NAP)]
        self.riznica += [tx(LANS + 13 * H + i, {r: -n["primljeno"] + 10, n["novcanik"]: n["primljeno"] - 10}, f"nap{i}") for i, n in enumerate(NAP)]
        self.riznica += [tx(LANS + 14 * H, {r: -100, SITAN["novcanik"]: 100}, "sitan"), tx(LANS + 15 * H, {r: -80e9, BURZA: 80e9}, "burza")]
        self.riznica += [tx(LANS + 38 * D + i, {r: -n["primljeno"], n["novcanik"]: n["primljeno"]}, f"kas{i}") for i, n in enumerate(KASNIJI)]
        self.riznica += [tx(LANS + 300 * D, {r: -54e9, a: 54e9}, "isplatni")]

    def __call__(self, m, p):
        self.pitano.append((m, p))
        if m in self.pada:
            return {"jsonrpc": "2.0", "id": 1, "error": {"code": 429, "message": "Too many requests"}}
        if m == "getTokenSupply":
            r = copy.deepcopy(UZ["ponuda"]["result"])
            r["value"]["amount"] = str(int(self.ponuda))
        elif m == "getTokenLargestAccounts":
            r = {"value": [{"address": a, "amount": "1", "decimals": 6} for a in self.vrh]}
        elif m == "getMultipleAccounts" and p[1]["encoding"] == "base64":
            r = {"value": [{"owner": C.ATA if a in self.programi else C.SYSTEM, "lamports": self.sol.get(a, 1) * 10 ** 9} for a in p[0]]}
        elif m == "getMultipleAccounts":
            v = []
            for a in p[0]:
                x = None
                if a in self.stanje:
                    x = copy.deepcopy(UZ["racun"])
                    x["data"]["parsed"]["info"].update(owner=self.stanje[a][0])
                    x["data"]["parsed"]["info"]["tokenAmount"]["amount"] = str(round(self.stanje[a][1] * 1e6))
                v.append(x)
            r = {"value": v}
        elif m == "getProgramAccounts":
            tko = {x["memcmp"]["offset"]: x["memcmp"]["bytes"] for x in p[1]["filters"]}
            self.uvjet = p[0], set(tko), tko[C.UG_TOKEN]
            r = self.ugovori[tko[C.UG_SALJE]]
        else:
            assert m == "getTransactionsForAddress", m
            bt = p[1]["filters"]["blockTime"]
            t = self.tx(p[0], bt["gte"], bt.get("lt")) if callable(self.tx) else self.tx.get(p[0], [])
            if p[0] == RIZNICA["racun"]:
                t = sorted(self.riznica + t, key=lambda x: x["blockTime"])
            r = {"data": [x for x in t if bt["gte"] <= x["blockTime"] < bt.get("lt", 9e12)][:p[1]["limit"]]}
        return {"jsonrpc": "2.0", "id": 1, "result": r}


class Baza(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.d, True)
        self.p = os.path.join(self.d, "lanac.db")
        self.cvor, self.log, self.nasi, self.svoje = Cvor(), [], {}, {}
        self.cfg = dict(CFG, projekti=[POPIS])
        for a in (mock.patch.dict(os.environ, {"LANAC_DB": self.p, "USAGE_DB": os.path.join(self.d, "usage.db")}),
                  mock.patch.object(P, "_kocnica", lambda now: 1.0), mock.patch.object(P, "_nasi", lambda m: self.nasi),
                  mock.patch.object(P, "_iz_nasih", lambda m, w, now: dict(self.svoje)),
                  mock.patch("holderi.burze.registry", lambda *a, **k: {VJ: {"status": "nepotvrđeno"}})):
            a.start()
            self.addCleanup(a.stop)

    def prolaz(self, now=NOW, **k):
        self.log = []
        return P.prolaz(now, self.p, dict(self.cfg, **k), self.cvor, SOL, self.log.append)

    def q(self, sql, *a):
        con = sqlite3.connect(self.p)
        try:
            return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def citaj(self, now=NOW):
        return L.stanje(M, now, self.p)


# ---------- recorded transactions ------------------------------------------------------------------------------------------

class Zapisano(unittest.TestCase):
    def test_purchases_and_the_burn(self):
        kup, cij, usd, spalj = P.kupnje([TX["kupnja1"], TX["kupnja2"], TX["spaljivanje"], TX["drugi_token"]], OTKUP, M, SOL)
        self.assertAlmostEqual(kup, 3 * (102131.59 + 71739.38 + 3954.38), delta=0.3)
        self.assertAlmostEqual(cij, 3 * (102131.59 + 71739.38), delta=0.3)       # one was paid with another token: bought, price unknown
        self.assertAlmostEqual(usd, 3 * (5.7053 + 4.126) * 55, delta=0.3)
        self.assertAlmostEqual(spalj, 3 * 894743.88, delta=0.3)

    def test_without_the_price_of_sol_the_cost_is_unknown(self):
        self.assertEqual(P.kupnje([TX["kupnja1"]], OTKUP, M, lambda ts: None)[1:3], (0.0, 0.0))

    def test_a_token_sent_to_the_wallet_is_no_purchase(self):
        t = tx(NOW, {OTKUP: 5e6, PRIM[0]["novcanik"]: -5e6}, "s")
        self.assertEqual(P.kupnje([t], OTKUP, M, SOL), (0.0, 0.0, 0.0, 0.0))

    def test_where_the_tokens_went(self):
        moji = {n["novcanik"] for n in PR["novcanici"]}
        rizn = next(n["novcanik"] for n in PR["novcanici"] if n["grupa"] == "riznica")
        (u, k), = P.odljevi(TX["iz_riznice"], rizn, M)
        self.assertEqual((k, P._vrsta(TX["iz_riznice"], rizn, M, u, moji, {})), (162.6e9, ("interno", "dokazano")))
        prod = UZ["uloge"]["prodavatelj"]
        o = P.odljevi(TX["prodaja"], prod, M)
        self.assertAlmostEqual(sum(k for _u, k in o), 30e6, delta=1)
        self.assertEqual({P._vrsta(TX["prodaja"], prod, M, u, moji, {})[0] for u, _k in o}, {"prodaja"})
        self.assertEqual(P.odljevi(TX["spaljivanje"], OTKUP, M)[0][0], None)
        self.assertEqual(P._vrsta(TX["spaljivanje"], OTKUP, M, None, moji, {})[0], "spaljeno")
        ug = UZ["uloge"]["ugovor"]
        self.assertEqual({P._vrsta(TX["raspored"], ug, M, u, set(), {})[0] for u, _k in P.odljevi(TX["raspored"], ug, M)}, {"raspored"})

    def test_a_deposit_address_is_followed_one_step(self):
        prolazni = UZ["uloge"]["prolazni"]
        kraj = UZ["uloge"]["kraj"]
        cit = mock.Mock(stranica=lambda a, od: ([TX["dalje2"], TX["dalje1"]], False))
        self.assertEqual(P._dalje(cit, M, prolazni, 0, 3 * 625e6, {kraj: "vjerojatno"}), kraj)
        self.assertIsNone(P._dalje(cit, M, prolazni, 0, 3 * 625e6, {BURZA: "dokazano"}))
        self.assertIsNone(P._dalje(cit, M, prolazni, 0, 27e9, {kraj: "vjerojatno"}))       # only a small part went on

    def test_an_account_is_computed_without_a_call(self):
        for n in POPIS["novcanici"]:
            if n["grupa"] != "pool":
                self.assertEqual(C.racun_tokena(n["novcanik"], M, PR["program"]), n["racun"])
        self.assertIsNone(C.racun_tokena("nije adresa", M, PR["program"]))


# ---------- the pass -------------------------------------------------------------------------------------------------------

class Prolaz(Baza):
    def kredita(self, d=None):
        return self.q("SELECT COALESCE(SUM(kredita),0) FROM trosak" + (" WHERE dan=?" if d else ""), *([d] if d else []))[0][0]

    def test_never_over_the_ceiling_and_it_goes_on_tomorrow(self):
        self.cvor.stanje = {a: (o, 0.0) for a, (o, _k) in self.cvor.stanje.items()}        # everyone is due
        self.assertTrue(self.prolaz(kredita_dan=300))
        self.assertLessEqual(self.kredita(), 300)
        n = [r[0] for r in self.q("SELECT od FROM uzorak ORDER BY od")]
        self.assertEqual((len(n), n[0] // D), (26, NOW // D - 4))                # the newest days first, both wallets
        self.assertTrue(self.prolaz(kredita_dan=300))                            # a second start of the same day has nothing left
        self.assertLessEqual(self.kredita(), 300)
        self.prolaz(NOW + D, kredita_dan=300)
        self.assertGreater(self.kredita(), 300)
        self.assertLessEqual(self.kredita(P.dan(NOW + D)), 300)

    def test_the_config_cannot_raise_the_ceiling(self):
        self.assertEqual(C.KREDITA_MAX, 3000)
        p = os.path.join(self.d, "c.json")
        with open(p, "w") as f:
            json.dump({"kredita_dan": 90000, "projekti": []}, f)
        self.assertEqual(C.config(p)["kredita_dan"], 3000)
        self.assertTrue(self.prolaz(kredita_dan=10 ** 6))
        self.assertLessEqual(self.kredita(), 3000)

    def test_the_monthly_brake_stops_it(self):
        with mock.patch.object(P, "_kocnica", lambda now: 0.0):
            self.assertFalse(self.prolaz())
        self.assertEqual(self.cvor.pitano, [])

    def test_booked_before_the_call(self):
        con = P.connect(self.p)
        self.addCleanup(con.close)

        def post(m, p):
            self.assertEqual(self.kredita(), 10)
            raise OSError("https://x/?api-key=TAJNA")
        with self.assertRaises(C.Greska) as e:
            C.Citac(con, "2026-12-27", 100, post).stranica(OTKUP, 0)
        self.assertNotIn("TAJNA", str(e.exception))
        self.assertEqual(self.kredita(), 10)

    def test_not_at_night(self):
        self.assertFalse(self.prolaz(1798362000 - 6 * H))      # 03:00 UTC = 04:00 in Zagreb
        self.assertEqual(self.cvor.pitano, [])

    def test_without_a_key_nothing_is_read(self):
        with mock.patch("wallets.rpc.has_key", lambda: False):
            self.assertFalse(P.prolaz(NOW, self.p, self.cfg, None, SOL, self.log.append))

    def test_a_failed_read_leaves_the_rest(self):
        self.cvor.pada = {"getTokenLargestAccounts"}
        self.assertTrue(self.prolaz())
        self.assertGreater(len(self.q("SELECT 1 FROM stanje")), 160)
        self.assertEqual(self.q("SELECT COUNT(*) FROM stanje WHERE vrh IS NOT NULL"), [(0,)])
        self.cvor.pada = {"getMultipleAccounts"}
        self.assertFalse(self.prolaz(NOW + D))
        self.assertEqual(len(self.q("SELECT 1 FROM ponuda")), 2)

    def test_a_missing_account_is_unknown_not_zero(self):
        r = PRIM[3]["racun"]
        del self.cvor.stanje[r]
        self.prolaz()
        self.assertEqual(self.q("SELECT kolicina FROM stanje WHERE racun=?", r), [(None,)])
        r2 = PRIM[4]["racun"]
        del self.cvor.stanje[r2]
        self.prolaz(NOW + D)
        self.assertEqual(self.q("SELECT kolicina FROM stanje WHERE racun=? ORDER BY dan DESC LIMIT 1", r2), [(0.0,)])     # it had tokens: closed empty

    def test_who_is_read_for_movements(self):
        """Everyone once; then one that holds all it got only after a payout, and one whose balance fell the same day."""
        self.prolaz()
        self.assertEqual(self.q("SELECT COUNT(*) FROM citano"), [(156,)])
        n = PRIM[0]
        self.cvor.stanje[n["racun"]] = (n["novcanik"], n["primljeno"] - 50e6)
        self.cvor.tx = {n["racun"]: [tx(NOW + H, {n["novcanik"]: -50e6, BURZA: 50e6}, "s1")]}
        self.cvor.pitano.clear()
        self.prolaz(NOW + D)
        self.assertEqual([p[0] for m, p in self.cvor.pitano if m == "getTransactionsForAddress" and "lt" not in p[1]["filters"]["blockTime"]], [n["racun"]])
        self.assertEqual(self.q("SELECT grupa, u, kolicina, vrsta, razina FROM kretanja WHERE grupa<>'riznica'"), [("primatelj", BURZA, 50e6, "burza", "dokazano")])

    def test_through_a_deposit_address_is_only_probable(self):
        n, sto = PRIM[0], "D" * 43
        self.cvor.stanje[n["racun"]] = (n["novcanik"], 1.0)
        self.cvor.tx = {n["racun"]: [tx(NOW - 2 * D, {n["novcanik"]: -50e6, sto: 50e6}, "s1"), tx(NOW - D, {n["novcanik"]: -5e6, "E" * 43: 5e6}, "s2")],
                        sto: [tx(NOW - 2 * D, {n["novcanik"]: -50e6, sto: 50e6}, "s1"), tx(NOW - 2 * D + 60, {sto: -50e6, BURZA: 50e6}, "s3")]}
        self.prolaz()
        self.assertEqual(self.q("SELECT u, preko, kolicina, vrsta, razina FROM kretanja WHERE grupa='primatelj' ORDER BY ts"),
                         [(BURZA, sto, 50e6, "burza", "vjerojatno"), ("E" * 43, None, 5e6, "nepoznato", None)])

    def test_one_account_that_fails_does_not_stop_the_others(self):
        riz = ISPLATE[0]
        for vrsta in ("greska", "null", "krivo"):
            with self.subTest(vrsta):
                self.p = os.path.join(self.d, vrsta + ".db")
                cvor = Cvor()

                def f(m, p, cvor=cvor, vrsta=vrsta):
                    a = cvor(m, p)
                    if p[0] != riz["racun"]:
                        return a
                    return {"error": {"code": -32000}} if vrsta == "greska" else {"result": None} if vrsta == "null" else {"result": {"data": [None]}}
                self.cvor = f
                self.assertTrue(self.prolaz())
                self.assertEqual(self.q("SELECT COUNT(*), SUM(racun=?) FROM citano", riz["racun"]), [(155, 0)])
                self.assertEqual(self.q("SELECT n FROM pokusaj"), [(1,)])
                self.prolaz(NOW + D)
                self.assertEqual(self.q("SELECT n FROM pokusaj"), [(2,)])            # tried again
                self.cvor = cvor
                self.prolaz(NOW + 2 * D)
                self.assertEqual(self.q("SELECT COUNT(*) FROM citano"), [(156,)])
                self.assertEqual(self.q("SELECT n FROM pokusaj"), [(0,)])

    def test_many_accounts_that_always_fail_come_last(self):
        cvor, losi = self.cvor, {n["racun"] for n in [*NAP, *PRIM[:2]]}
        self.cvor = lambda m, p: {"error": {"code": 1}} if p[0] in losi else cvor(m, p)
        for i in range(4):
            self.prolaz(NOW + i * D)
        self.assertEqual(self.q("SELECT COUNT(*) FROM citano"), [(146,)])

    def test_a_wallet_of_the_buyback_that_fails_does_not_stop_the_rest(self):
        cvor = self.cvor
        self.cvor = lambda m, p: {"error": {"code": 1}} if p[0] == OTKUP else cvor(m, p)
        self.prolaz()
        self.assertEqual(self.q("SELECT COUNT(DISTINCT novcanik) FROM uzorak"), [(1,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM citano"), [(156,)])

    def test_a_receiver_that_fails_is_followed_later(self):
        n, sto, los = PRIM[0], "D" * 43, "E" * 43
        self.cvor.stanje[n["racun"]] = (n["novcanik"], 1.0)
        self.cvor.tx = {n["racun"]: [tx(NOW - 2 * D, {n["novcanik"]: -90e6, los: 90e6}, "s2"), tx(NOW - 2 * D, {n["novcanik"]: -50e6, sto: 50e6}, "s1")],
                        sto: [tx(NOW - 2 * D + 60, {sto: -50e6, BURZA: 50e6}, "s3")], los: [tx(NOW - 2 * D + 60, {los: -90e6, BURZA: 90e6}, "s4")]}
        cvor = self.cvor
        self.cvor = lambda m, p: {"result": None} if p[0] == los else cvor(m, p)
        self.prolaz()
        upit = "SELECT kolicina, vrsta, preko FROM kretanja WHERE grupa='primatelj' ORDER BY kolicina"
        self.assertEqual(self.q(upit), [(50e6, "burza", sto), (90e6, "nepoznato", None)])
        self.cvor = cvor
        self.prolaz(NOW + D)
        self.assertEqual(self.q(upit), [(50e6, "burza", sto), (90e6, "burza", los)])
        self.prolaz(NOW + 9 * D)                           # read again from the same second: what was found stays, nobody is followed twice
        self.assertEqual(self.q(upit), [(50e6, "burza", sto), (90e6, "burza", los)])
        self.assertEqual(sum(p[0] == sto for m, p in cvor.pitano), 1)

    def test_a_fall_stays_due_until_it_is_read(self):
        self.prolaz()
        n, cvor = next(x for x in PRIM if (x["primljeno"] or 0) > 5e8), self.cvor
        cvor.stanje[n["racun"]] = (n["novcanik"], n["primljeno"] - 2e6)       # less than one in a hundred
        self.cvor = lambda m, p: {"error": {"code": 1}} if m == "getTransactionsForAddress" and p[0] == n["racun"] else cvor(m, p)
        self.prolaz(NOW + D)
        self.cvor = cvor
        cvor.pitano.clear()
        self.prolaz(NOW + 2 * D)
        self.assertIn(n["racun"], [p[0] for m, p in cvor.pitano if m == "getTransactionsForAddress"])

    def test_a_new_instalment_passed_on_between_two_passes(self):
        """The balance never falls and stays full; the read after the payout sees the transfer."""
        self.assertEqual([P.dan(P.zadnja_isplata(PR, t)) for t in (NOW, NOW + 19 * D, NOW + 20 * D)], ["2026-12-16", "2026-12-16", "2027-01-16"])
        self.assertEqual(P.zadnja_isplata({}, NOW), NOW - 30 * D)
        n, isplata = PRIM[0], NOW + 18 * D                 # 14 January
        self.prolaz()
        self.cvor.tx = {n["racun"]: [tx(isplata, {n["novcanik"]: -36e6, BURZA: 36e6}, "s1")]}
        self.prolaz(NOW + 19 * D)
        self.assertEqual(self.q("SELECT COUNT(*) FROM kretanja WHERE grupa<>'riznica'"), [(0,)])
        self.assertEqual(self.citaj(NOW + 19 * D)["burze"]["procitano"], 156)
        self.prolaz(NOW + 20 * D)
        self.assertEqual(self.q("SELECT kolicina, vrsta FROM kretanja WHERE grupa<>'riznica'"), [(36e6, "burza")])
        self.assertEqual(self.citaj(NOW + 20 * D)["burze"]["na_burzu"]["dokazano"], 36e6)
        self.cvor.pitano.clear()
        self.prolaz(NOW + 21 * D)
        self.assertFalse([p for m, p in self.cvor.pitano if m == "getTransactionsForAddress" and p[0] == n["racun"]])      # once is enough

    def test_a_long_history_goes_on_where_it_stopped(self):
        n = ISPLATE[0]
        self.cvor.tx = {n["racun"]: [tx(NOW - 20 * D + i * H, {n["novcanik"]: -1, "E" * 43: 1}, f"s{i}") for i in range(150)]}
        self.prolaz()
        self.assertEqual(self.q("SELECT do FROM citano WHERE racun=?", n["racun"]), [(NOW - 20 * D + 99 * H,)])
        self.prolaz(NOW + D)
        self.assertEqual(self.q("SELECT COUNT(*) FROM kretanja WHERE grupa<>'riznica'"), [(150,)])

    def test_followed_wallets_our_own_stores_first(self):
        a, b, c = (n["novcanik"] for n in PRIM[:3])      # any three real addresses, not the project's for this test
        self.cfg["projekti"] = [dict(POPIS, novcanici=[n for n in POPIS["novcanici"] if n["grupa"] != "isplate"])]
        self.nasi, self.svoje = {a: 1, b: 1, c: 1, BURZA: 1}, {a: 7e6}
        for n in PRIM[1:3]:
            self.cvor.stanje.pop(n["racun"])
        self.cvor.stanje[PRIM[1]["racun"]] = (b, 3e6)
        self.prolaz()
        self.assertEqual(self.q("SELECT ukupno, procitano, drzi, kolicina, nasih FROM praceni"), [(3, 3, 2, 10e6, 1)])
        self.assertFalse(any(PRIM[0]["racun"] in p[0] for m, p in self.cvor.pitano if m == "getMultipleAccounts"))


# ---------- whose accounts: found on the chain ---------------------------------------------------------------------------------

class Nalazi(Baza):
    def uloge(self):
        con = sqlite3.connect(self.p)
        try:
            return {(n["novcanik"], n["racun"], n["grupa"], round(n["primljeno"])) for n in P.s_ulogama(con, POPIS)["novcanici"][len(POPIS["novcanici"]):]}
        finally:
            con.close()

    def poziva(self, m):
        return [p for x, p in self.cvor.pitano if x == m]

    def test_the_repository_holds_only_published_accounts(self):
        """The repository is public: a recipient or a large holder nobody published must never be written into the config."""
        self.assertLessEqual({n["grupa"] for n in POPIS["novcanici"]}, {"otkup", "riznica", "isplate", "burza", "pool"})
        self.assertLess(len(POPIS["novcanici"]), 15)
        self.assertFalse([n for n in POPIS["novcanici"] if "primljeno" in n])

    def test_the_first_pass_finds_everyone(self):
        self.prolaz()
        self.assertEqual(self.uloge(), {(n["novcanik"], n["racun"], n["grupa"], round(n["primljeno"])) for n in NAP + KASNIJI + PRIM})
        self.assertEqual(self.cvor.uvjet, (C.RASPORED, {49, 177}, M))
        self.assertEqual(self.q("SELECT kredita, poziva FROM trosak WHERE metoda='getProgramAccounts'"), [(20, 2)])
        self.assertEqual(self.poziva("getTransactionsForAddress")[0][1]["filters"]["blockTime"]["gte"], LANS - 7 * D)
        self.assertEqual(self.q("SELECT COUNT(*) FROM kretanja WHERE iz=? AND vrsta='nepoznato'", RIZNICA["novcanik"]), [(1,)])      # the small one only

    def test_contracts_once_a_week_and_new_ones_are_found(self):
        self.prolaz()
        novi, a = osoba("novi", "primatelj", 7e8), ISPLATE[0]["novcanik"]
        self.cvor.ugovori[a] = [ugovor(a, novi, 7e8)] + [ugovor(a, PRIM[0], PRIM[0]["primljeno"] * 2)]
        self.cvor.stanje[novi["racun"]] = (novi["novcanik"], 7e8)
        for i in range(1, 7):
            self.prolaz(NOW + i * D)
        self.assertEqual(len(self.poziva("getProgramAccounts")), 2)
        self.prolaz(NOW + 7 * D)
        self.assertEqual(len(self.poziva("getProgramAccounts")), 4)
        u = {x[0]: x[3] for x in self.uloge()}
        self.assertEqual((u[novi["novcanik"]], u[PRIM[0]["novcanik"]], u[PRIM[1]["novcanik"]], len(u)), (7e8, 2e8, 2e8, 154))       # nobody is forgotten
        self.assertEqual(next(g["n"] for g in self.citaj(NOW + 7 * D)["grupe"] if g["grupa"] == "primatelj"), 143)

    def test_until_the_contracts_are_read_nothing_is_said_of_the_recipients(self):
        dobro, a = self.cvor.ugovori, ISPLATE[1]["novcanik"]
        krivi = bytearray(base64.b64decode(dobro[a][0]["account"]["data"][0]))
        krivi[C.UG_SALJE] ^= 1
        for ime, odg in (("prazno", []), ("krivo", [{"account": {"data": [base64.b64encode(krivi).decode(), "base64"]}}]), ("kratko", [{"account": {"data": ["AAAA", "base64"]}}]),
                         ("nista", None)):
            with self.subTest(ime):
                self.p = os.environ["LANAC_DB"] = os.path.join(self.d, ime + ".db")
                self.cvor = Cvor()
                self.cvor.ugovori = dict(dobro, **{a: odg})         # one of the two payout wallets is not enough
                self.assertTrue(self.prolaz())
                s, h = self.citaj(), S.blok(M, NOW)
                self.assertEqual((s["burze"]["zakljuceno"], s["burze"]["primatelji"], s["burze"]["napunjeni"]), (False, False, True))
                self.assertNotIn("primatelj", {g["grupa"] for g in s["grupe"]})
                self.assertIn("Još ne zaključujemo: račune koji primaju isplate projekta još nismo pročitali.</p><h3>", h)
                self.assertIn("we have not read the accounts that receive the project's payouts.", h)
                for x in ("nismo vidjeli slanje", "Primatelji isplata", "Recipients of", "primatelje isplata", "računa.", "pročitali smo 0"):
                    self.assertNotIn(x, h)
                self.cvor.ugovori = dobro
                self.prolaz(NOW + D)                               # tried again the next day
                self.assertEqual(self.citaj(NOW + D)["burze"]["primatelji"], True)
                self.assertIn("Primatelji isplata", S.blok(M, NOW + D))

    def test_without_the_history_of_the_treasury(self):
        cvor = self.cvor
        self.cvor = lambda m, p: {"error": {"code": 1}} if p[0] == RIZNICA["racun"] else cvor(m, p)
        self.prolaz()
        self.assertEqual({x[2] for x in self.uloge()}, {"primatelj"})
        s, h = self.citaj(), S.blok(M, NOW)
        self.assertEqual((s["burze"]["zakljuceno"], s["burze"]["napunjeni"]), (True, False))
        self.assertFalse({"napunjen", "primio"} & {g["grupa"] for g in s["grupe"]})
        self.assertIn("Gledamo riznicu i primatelje isplata po rasporedu", h)
        self.assertIn("We watch the treasury and the recipients of scheduled payouts", h)
        self.assertNotIn("Primio iz riznice", h)
        self.assertEqual(self.q("SELECT 1 FROM citano WHERE racun=?", RIZNICA["racun"]), [])         # not read from the middle

    def test_a_long_history_of_the_treasury_is_read_in_pieces(self):
        r = RIZNICA["novcanik"]
        self.cvor.riznica += [tx(LANS + 5 * D + i, {r: -1, SITAN["novcanik"]: 1}, f"sit{i}") for i in range(450)]
        with mock.patch.object(P, "RIZNICA_STRANICA", 2):
            self.prolaz()
            self.assertEqual({x[2] for x in self.uloge()}, {"primatelj", "napunjen"})       # launch day is behind it, the later ones are not
            self.assertEqual([g["grupa"] for g in self.citaj()["grupe"] if g["grupa"] in ("napunjen", "primio")], ["napunjen"])
            self.prolaz(NOW + D)
            self.prolaz(NOW + 2 * D)
        self.assertEqual(self.uloge(), {(n["novcanik"], n["racun"], n["grupa"], round(n["primljeno"])) for n in NAP + KASNIJI + PRIM})
        self.assertIn("primio", {g["grupa"] for g in self.citaj(NOW + 2 * D)["grupe"]})

    def test_the_search_leaves_credits_for_the_balances(self):
        self.assertTrue(self.prolaz(kredita_dan=50))
        self.assertEqual(self.uloge(), set())
        self.assertGreater(len(self.q("SELECT 1 FROM stanje")), 9)
        self.assertNotIn("Primatelji isplata", S.blok(M, NOW))

    def test_a_storage_with_very_much_sol_is_no_holder(self):
        x = osoba("skrbnik", "", 0)
        self.cvor.stanje[x["racun"]] = (x["novcanik"], 8e9)
        self.cvor.vrh.append(x["racun"])
        self.prolaz()
        n = self.citaj()["vlasnici"]["n"]
        self.p = os.path.join(self.d, "2.db")
        self.cvor.sol = {x["novcanik"]: 400000}
        self.prolaz()
        self.assertEqual(self.citaj()["vlasnici"]["n"], n - 1)
        self.assertEqual(self.q("SELECT burza, COUNT(*) FROM racuni GROUP BY burza ORDER BY burza"), [(2, 1), (3, 1)])

    def test_the_price_of_a_quiet_day_and_of_the_weekly_one(self):
        self.prolaz()
        po = lambda d: collections.Counter(dict(self.q("SELECT metoda, kredita FROM trosak WHERE dan=?", P.dan(d))))  # noqa: E731
        for i in range(1, 11):
            self.prolaz(NOW + i * D)
        self.assertEqual([sum(po(NOW + i * D).values()) for i in (0, 2, 7, 8)], [2995, 84, 84 + 20 + 30, 84])     # weekly: the contracts, the project's own three


# ---------- what the page says ---------------------------------------------------------------------------------------------

class Tekst(Baza):
    def kupovni(self, po_satu=4e6, cijena=0.003):
        """The project's wallet buys every 100 s and burns at once; the supply falls by the same."""
        k = po_satu / 36

        def f(adresa, od, do):
            if adresa != OTKUP:
                return []
            return [x for i in range(0, 100) for t in [od - od % 100 + 100 * i] if t >= od for x in
                    (tx(t, {OTKUP: k, "E" * 43: -k}, f"k{t}", sol={OTKUP: -k * cijena / 55}), tx(t + 1, {OTKUP: -k}, f"b{t}", burn=True))]
        self.cvor.tx = f

    def dani(self, n, po_danu=96e6, od=NOW):
        for i in range(n):
            self.assertTrue(self.prolaz(od + i * D), self.log)
            self.cvor.ponuda -= po_danu * 1e6
        return od + (n - 1) * D

    def test_first_day(self):
        self.kupovni()
        self.prolaz()
        s = self.citaj()
        self.assertTrue(s["otkup"]["zakljuceno"])                    # the first pass read 30 days of purchases
        self.assertAlmostEqual(s["otkup"]["tokena"] / 7, 96e6, delta=4e6)
        self.assertAlmostEqual(s["otkup"]["usd"] / s["otkup"]["tokena"], 0.003, delta=1e-5)
        self.assertEqual((s["vlasnici"]["zakljuceno"], s["vlasnici"]["dana"], s["praceni"]), (False, 0, None))
        h = S.blok(M, NOW)
        self.assertIn("Projekt stvarno kupuje svoj token. <span class=r>Dokazano</span></p><p>U zadnjih 7 dana kupio je oko 6", h)
        self.assertRegex(h, r"PUMP za oko [^<]+\. <span class=r>Vjerojatno</span>")          # no fall of the supply confirms the amount yet
        self.assertIn("do sada 0", h)

    def test_too_few_days_does_not_conclude(self):
        self.kupovni()
        self.prolaz(kredita_dan=300)
        s = self.citaj()
        self.assertFalse(s["otkup"]["zakljuceno"])
        self.assertIsNone(s["otkup"]["tokena"])
        h = S.blok(M, NOW)
        self.assertRegex(h, r"vidjeli smo [1-6] od potrebnih 7 dana")
        self.assertNotIn("stvarno kupuje", h)
        self.assertRegex(h, r"pročitali smo \d+ od 156 računa")

    def test_after_a_week_the_supply_is_the_measure(self):
        self.kupovni()
        z = self.dani(8)
        n, m = PRIM[0], PR["novcanici"]
        s = self.citaj(z)
        self.assertEqual((s["otkup"]["nacin"], s["otkup"]["razina"]), ("ponuda", "dokazano"))
        self.assertAlmostEqual(s["otkup"]["tokena"], 7 * 96e6, delta=1)
        v = s["vlasnici"]
        self.assertTrue(v["zakljuceno"])
        self.assertEqual((v["vise"], v["manje"], v["isto"]), (0, 0, v["n"]))
        self.assertTrue(n and m)
        self.cvor.stanje[next(x["racun"] for x in m if x["grupa"] == "napunjen")] = ("x", 40e9)
        self.prolaz(z + D)
        v = self.citaj(z + D)["vlasnici"]
        self.assertEqual((v["vise"], v["manje"]), (0, 1))
        self.assertIn("a 1 manje", S.blok(M, z + D))

    def test_a_large_holder_who_sold_everything(self):
        self.kupovni()
        z = self.dani(7)
        velik = next(x for x in PR["novcanici"] if x["grupa"] == "napunjen")["racun"]
        novi = "N" * 43
        self.cvor.stanje[velik] = ("x", 0.0)
        self.cvor.stanje[novi] = ("V" * 43, 30e9)
        self.cvor.vrh = [a for a in self.cvor.vrh if a != velik] + [novi]
        self.prolaz(z + D)
        v, h = self.citaj(z + D)["vlasnici"], S.blok(M, z + D)
        self.assertEqual((v["manje"], v["vise"], v["novih"], v["vise"] + v["isto"] + v["manje"]), (1, 0, 1, v["n"]))
        self.assertIn("a 1 manje", h)
        self.assertIn("Za još 1 ne znamo promjenu.", h)
        del self.cvor.stanje[velik]                     # and closed the account
        self.prolaz(z + 2 * D)
        self.assertEqual(self.citaj(z + 2 * D)["vlasnici"]["manje"], 1)

    def test_the_two_measures_disagree(self):
        self.kupovni()
        z = self.dani(8, 500e6)                # somebody else burned a lot
        o = self.citaj(z)["otkup"]
        self.assertEqual((o["nacin"], o["razina"]), ("uzorak", "dokazano"))       # that it buys is seen, how much is not confirmed
        self.assertEqual(o["razina_kol"], "vjerojatno")
        self.assertAlmostEqual(o["tokena"] / 7, 96e6, delta=4e6)
        self.assertIn("Ukupan broj tokena u 7 dana pao je za 3,5", S.blok(M, z))

    def test_no_purchases(self):
        self.prolaz()
        h = S.blok(M, NOW)
        self.assertIn("nismo vidjeli da novčanici koje je projekt objavio kupuju token. <span class=r>Vjerojatno", h)
        self.assertNotIn("nije kupovao", h)

    def test_it_moved_to_another_wallet(self):
        """Our wallets are silent while the supply falls: never "it does not buy", also before a whole week of the supply."""
        for n in (2, 8):
            self.p = os.environ["LANAC_DB"] = os.path.join(self.d, f"{n}.db")
            z = self.dani(n)
            o, h = self.citaj(z)["otkup"], S.blok(M, z)
            self.assertEqual((o["kupuje"], o["razina"], o["pada"]), (None, None, True))
            self.assertIn("Broj tokena i dalje pada, dakle netko ih spaljuje", h)
            self.assertIn("ne znamo. <span class=r>Ne znamo", h)
            self.assertNotIn("nismo vidjeli da novčanici", h)

    def test_both_published_wallets_count(self):
        dva = [n["novcanik"] for n in PR["novcanici"] if n["grupa"] == "otkup"]
        self.assertEqual([n["novcanik"] for n in PR["novcanici"] if n.get("uzorak")], dva)
        self.kupovni()
        f = self.cvor.tx
        self.cvor.tx = lambda a, od, do: f(OTKUP, od, do) if a == OTKUP else [tx(od + 60, {dva[1]: 5e6, "E" * 43: -5e6}, f"d{od}", sol={dva[1]: -1})] if a == dva[1] else []
        self.prolaz()
        self.assertAlmostEqual(self.citaj()["otkup"]["tokena"] / 7, 96e6 + 4 * 5e6, delta=4e6)

    def test_the_week_does_not_vanish_at_midnight(self):
        self.kupovni()
        z = self.dani(9)
        pon = z // D * D + D
        prije = self.citaj(z)["otkup"]["tokena"]
        for t in (pon - 60, pon + H // 2, pon + 8 * H, pon + D + 8 * H, z + 4 * D - H):      # 23:59, 00:30, 08:00, a missed pass, three missed
            o = self.citaj(t)["otkup"]
            self.assertEqual((o["dana"], o["tokena"], o["do"]), (7, prije, None), t)
            self.assertIn("stvarno kupuje", S.blok(M, t))
        f, self.cvor.tx = self.cvor.tx, lambda a, od, do: 1 / 0 if a == OTKUP else []       # balances read, the purchases not
        self.prolaz(z + D)
        o = self.citaj(z + D)["otkup"]
        self.assertEqual((o["dana"], o["do"]), (7, z // D * D - D))
        self.assertIn("U 7 dana do 3.1. kupio je oko", S.blok(M, z + D))
        self.cvor.tx = f
        self.prolaz(z + 2 * D)                                                     # the missed day is read later
        self.assertEqual((self.citaj(z + 2 * D)["otkup"]["dana"], self.citaj(z + 2 * D)["otkup"]["do"]), (7, None))

    def test_an_uneven_day(self):
        """Three busy quarters (100 transactions in under an hour) and a quiet one: each speaks for its own six hours."""
        def f(a, od, do):
            if a != OTKUP:
                return []
            korak = H if od // (D // 4) % 4 == 3 else 36
            return [tx(t, {OTKUP: 1e5, "E" * 43: -1e5}, f"n{t}", sol={OTKUP: -5}) for t in range(od, min(do or od + D, od + 110 * korak), korak)]
        self.cvor.tx = f
        self.prolaz()
        istina = 7 * (3 * 6 * H / 36 + 6) * 1e5
        self.assertAlmostEqual(self.citaj()["otkup"]["tokena"] / istina, 1, delta=0.03)

    def test_a_day_with_a_missing_window_is_not_seen(self):
        self.kupovni()
        self.prolaz()
        con = sqlite3.connect(self.p)
        con.execute("DELETE FROM uzorak WHERE od=?", (NOW // D * D - 7 * D,))
        con.commit()
        con.close()
        o = self.citaj()["otkup"]
        self.assertEqual((o["dana"], o["zakljuceno"], o["tokena"]), (6, False, None))

    def test_exchanges(self):
        n = PRIM[0]
        self.cvor.stanje[n["racun"]] = (n["novcanik"], 1.0)
        self.cvor.tx = {n["racun"]: [tx(NOW - 2 * D, {n["novcanik"]: -50e6, BURZA: 50e6}, "s1"), tx(NOW - 2 * D, {n["novcanik"]: -7e6, "E" * 43: 7e6}, "s2"),
                                     tx(NOW - 40 * D, {n["novcanik"]: -90e6, BURZA: 90e6}, "s0")]}
        self.prolaz()
        b = self.citaj()["burze"]
        self.assertEqual((b["zakljuceno"], b["na_burzu"], b["nepoznato"], b["posiljatelja"], b["procitano"]),
                         (True, {"dokazano": 50e6, "vjerojatno": 0}, 7e6, 1, 156))
        h = S.blok(M, NOW)
        self.assertIn("poslano je 50,0\u00a0mil.\u00a0PUMP na račune burzi. To nije dokaz prodaje.", h)
        self.assertIn("Još 7,0\u00a0mil.\u00a0PUMP otišlo je na račune čijeg vlasnika ne znamo", h)
        self.cvor.tx = {n["racun"]: [tx(NOW - 2 * D, {n["novcanik"]: -50e6, VJ: 50e6}, "s1")]}
        self.p = os.path.join(self.d, "2.db")
        self.prolaz()
        self.assertEqual(self.citaj()["burze"]["na_burzu"], {"dokazano": 0, "vjerojatno": 50e6})

    def test_old_or_missing_says_nothing(self):
        self.assertEqual(S.blok(M, NOW), "")
        self.prolaz()
        self.assertNotEqual(S.blok(M, NOW), "")
        self.assertEqual(S.blok(M, NOW + 5 * D), "")
        self.assertEqual(S.blok("So11111111111111111111111111111111111111112", NOW), "")
        with open(self.p, "wb") as f:
            f.write(b"nije baza" * 500)
        self.assertEqual(S.blok(M, NOW), "")

    def test_the_words(self):
        self.kupovni()
        self.nasi = {OTKAZAN["novcanik"]: 1, "So11111111111111111111111111111111111111112": 1}
        z = self.dani(9)
        h = S.blok(M, z)
        t = re.sub(r"<style>.*?</style>|<[^>]+>", " ", h, flags=re.S)
        self.assertNotRegex(t, r"[1-9A-HJ-NP-Za-km-z]{32,44}")                  # no address is printed
        self.assertNotRegex(t, r"(?i)helius|jupiter|defillama|streamflow|squads|bybit|insider|kredit|None|nan\b|\{")
        self.assertNotRegex(t, r"(?i)\b(kupi|prodaj|buy now|sell now)\b")
        self.assertNotIn(OTKAZAN["novcanik"], h)
        for x in ("Projekt: glavna riznica", "Primio iz riznice na dan lansiranja; namjena nepoznata", "Vjerojatno burza", "Burza: Binance", "Pool: Orca PUMP/SOL"):
            self.assertIn(x, h)
        self.assertEqual(h.count("<h3>"), 6)
        self.assertLess(h.index("stvarno kupuje"), h.index("<h3>"))             # the conclusion is first

    def test_a_recipient_shown_only_in_the_group(self):
        self.prolaz()
        g = [x for x in self.citaj()["grupe"] if x["grupa"] == "primatelj"]
        self.assertEqual((len(g), g[0]["n"], g[0]["novcanik"]), (1, 142, None))
        self.assertEqual([(x["grupa"], x["n"]) for x in self.citaj()["grupe"]], [("otkup", 2), ("riznica", 1), ("isplate", 2), ("napunjen", 8), ("primio", 3),
                         ("primatelj", 142), ("burza", 1), ("vjerojatno_burza", 1), ("pool", 1), ("pool", 1), ("pool", 1)])


class Brojevi(unittest.TestCase):
    def test_amounts(self):
        nb = "\u00a0"
        for x, hr, en in ((1096e6, f"1,1{nb}mlrd{nb}X", f"1.1B{nb}X"), (999.96e6, f"1,0{nb}mlrd{nb}X", f"1.0B{nb}X"), (145.2e6, f"145{nb}mil.{nb}X", f"145M{nb}X"),
                          (640, f"640{nb}X", f"640{nb}X"), (0, f"0{nb}X", f"0{nb}X")):
            self.assertEqual((S.kolicina(x, "X", "hr"), S.kolicina(x, "X", "en")), (hr, en))
        self.assertEqual((S.dolari(3.13e6, "hr"), S.dolari(3.13e6, "en")), (f"3,1{nb}mil.{nb}$", "$3.1M"))


# ---------- nothing that trades reads it --------------------------------------------------------------------------------------

class Odvojeno(unittest.TestCase):
    SMIJE = {"lanac/posao.py", "lanac/podaci.py", "lanac/citac.py", "lanac/__init__.py", "ui/lanacstr.py", "run_sched.py", "critic/deep.py",
             "tests/test_lanac_offline.py", "tests/test_znacajke_spoj_offline.py"}
    STRANICE = {"ui/lanacstr.py", "ui/pages.py", "lanac/__init__.py", "tests/test_lanac_offline.py"}

    def test_the_repository(self):
        citac = re.compile(r"\bfrom lanac\b|\bimport lanac\b|lanac/(posao|podaci|citac|projekti)|\blanac\.(db|posao|podaci|citac)|LANAC_DB")
        tko, stranice = set(), set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                if f.endswith((".py", ".sh", ".yaml", ".yml")):
                    p = os.path.relpath(os.path.join(d, f), ROOT)
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as x:
                        t = x.read()
                    if citac.search(t):
                        tko.add(p)
                    if "lanacstr" in t:
                        stranice.add(p)
        self.assertLessEqual(tko, self.SMIJE)
        self.assertLessEqual(stranice, self.STRANICE)

    def test_the_critic_may_not_open_it(self):
        from critic import deep
        self.assertIn("lanac.db", deep.DENY_DBS)

    def test_the_job(self):
        import run_sched
        e = next(x for x in run_sched.VAL2 if x[0] == "lanac")
        self.assertIs(e[1], run_sched.daily_local_first)
        self.assertEqual(e[2][1:], (10, True, 25))
        self.assertIn("lanac", [j[0] for j in run_sched.JOBS])

    def test_nothing_is_deleted(self):
        for f in ("posao.py", "podaci.py", "citac.py"):
            with open(os.path.join(ROOT, "lanac", f), encoding="utf-8") as x:
                self.assertNotRegex(x.read(), r"\bDELETE\b|\bDROP\b")

    def test_every_group_has_its_words(self):
        self.assertEqual({n["grupa"] for n in PR["novcanici"]} | {"vjerojatno_burza"}, set(PR["grupe"]))
        for o in PR["grupe"].values():
            self.assertTrue(all(o[k] for k in ("hr", "en", "dokaz_hr", "dokaz_en")))
            self.assertIn(o["razina"], ("dokazano", "vjerojatno"))


if __name__ == "__main__":
    unittest.main()
