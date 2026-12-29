"""23.12.: the conclusion under the Bitcoin card from all the data (makrosit/zakljucak.py, ui/zakljucak.py). No network."""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from critic import openai_api as A  # noqa: E402
from makrosit import btcminuta as B, collect as C, zakljucak as Z  # noqa: E402
from test_btcminuta_offline import CASES, H, HR, NOW, candles, oi, rep, words  # noqa: E402
from ui import btcminuta as U, makrosit as MS, pocetna, zakljucak as UZ  # noqa: E402

D = 86400


def text(h):
    return re.sub(r"\s+", " ", re.sub(r"<style>.*?</style>|<[^>]+>", " ", h, flags=re.S)).replace("\u00a0", " ")


def snap(**kw):
    day = NOW // D * D
    M = {"now": NOW, "status": {k: {"ok_ts": NOW - 2 * H} for k in ("cg_global", "stable", "hl_kitovi")},
         "fng": [(day, 22.0, "Extreme Fear")], "dom": {"mcap_chg24": 2.4},
         "stable": {"total": [[day - k * D, 300e9 - k * 2e8] for k in range(40, -1, -1)]},
         "kitovi": {"ts": NOW - H, "coins": {"BTC": {"long_usd": 420e6, "short_usd": 180e6}}}}
    M.update(kw)
    return M


HOME = {"range": 12, "jumped": 4, "calls": 31, "infl": {"n": 9, "lean": "bear", "ts": NOW - 5 * H}}


def fs(kind="leverage", **kw):
    return Z.facts(snap(**kw), CASES[kind](), HOME)


def good(f):
    up, dn = Z.sides(f)
    return {"lean": "up", "sure": "weak", "up": [x["id"] for x in up[:3]], "down": [x["id"] for x in dn[:3]]}


class Facts(unittest.TestCase):
    def test_everything_fresh_is_there(self):
        f = {x["id"]: x for x in fs()}
        self.assertLessEqual({"move", "kind", "history", "coins", "trend", "funding", "bets", "fear", "market", "stable", "influencers",
                              "whales", "range", "jumped", "calls"}, set(f))
        self.assertEqual({k: f[k]["reading"] for k in ("kind", "coins", "history", "trend", "fear", "market", "stable", "influencers", "whales")},
                         {"kind": None, "coins": None, "history": None, "trend": -1, "fear": 1, "market": None, "stable": 1, "influencers": -1, "whales": 1})
        self.assertIsNone(f["move"]["reading"])
        self.assertIn("2,4 %", f["market"]["hr"])                      # the source's percent, not a fraction
        for x in f.values():
            self.assertIsNotNone(x["age_h"], x["id"])
            self.assertIsNone(HR.search(x["en"]), x["en"])
            self.assertNotRegex(x["hr"] + x["en"], r"None|nan|[{}]")
            if x["reading"]:
                self.assertTrue(x["c_hr"] and x["c_en"])

    def test_missing_is_left_out(self):
        d = CASES["nodata"]()
        d.update(fund=None, ma200=None)
        f = {x["id"] for x in Z.facts({"now": NOW, "status": {}, "fng": []}, d, {})}
        self.assertEqual(f, {"move", "history", "coins"})
        self.assertNotIn("influencers", {x["id"] for x in Z.facts(snap(), CASES["calm"](), {"infl": {"n": 2, "lean": "bull", "ts": NOW}})})

    def test_m2(self):
        import calendar
        months = [calendar.timegm((2025 + (k // 12), k % 12 + 1, 1, 0, 0, 0)) for k in range(23)]          # to Nov 2026
        f = {x["id"]: x for x in fs(novac={"m2": [[t, 100 + k] for k, t in enumerate(months)], "test": {}})}
        self.assertEqual(f["money"]["reading"], 1)
        self.assertNotIn("money", {x["id"] for x in fs(novac={"m2": [[t, 100 + k] for k, t in enumerate(months[:16])], "test": {}})})

    def test_what_history_does_not_confirm_is_background(self):
        for c in (6.0, 1.5, -1.5, -6.0):                               # a day up is no reason for up, a day down none for down
            f = {x["id"]: x for x in fs(dom={"mcap_chg24": c})}["market"]
            self.assertEqual([f[k] for k in ("reading", "c_hr", "c_en")], [None] * 3)
            self.assertNotIn("kripto tržište", Z.rules(fs(dom={"mcap_chg24": c}))["conclusion_hr"])
        d = CASES["leverage"]()
        n = d["hist"]["n"]
        for up7 in (0, n):                                             # even far from usual: one look of 16
            f = {x["id"]: x for x in Z.facts(snap(), {**d, "hist": {**d["hist"], "up7": up7}}, HOME)}["history"]
            self.assertEqual([f[k] for k in ("reading", "c_hr", "c_en")], [None] * 3)

    def test_the_move_and_the_bets_are_background(self):
        for d in (CASES["leverage"](), rep(candles(-1), pts=oi(.08)), rep(candles(1), pts=oi(-.08))):
            f = {x["id"]: x for x in Z.facts(snap(), d, HOME)}
            self.assertEqual([f[k]["reading"] for k in ("move", "kind", "bets")], [None] * 3)
            self.assertNotIn("naglo pasti", f["bets"]["hr"])
        f = {x["id"]: x for x in fs("flat")}
        self.assertIn("otprilike jednako kao prije skoka", f["bets"]["hr"])
        self.assertIn("about as many open bets on Bitcoin on one large exchange as before the jump", f["bets"]["en"])
        self.assertEqual({x["id"]: x for x in fs("calm")}["kind"]["hr"],
                         "U zadnja 24 sata na jednoj velikoj burzi oklade s posuđenim novcem jedva su se promijenile. Je li to važno za dalje, još ne znamo.")
        self.assertIn("Za vrijeme zadnjeg pokreta na jednoj velikoj burzi stizale su nove oklade", {x["id"]: x for x in fs("leverage")}["kind"]["hr"])
        sve = {x["id"]: x for x in Z.facts(snap(), {**CASES["leverage"](), "scope": "all"}, HOME)}
        for k in ("kind", "bets"):                                                 # the exchanges together need no such words
            self.assertNotIn("jednoj velikoj burzi", sve[k]["hr"])
        self.assertNotIn("kind", {x["id"] for x in fs("nodata")})                 # nothing counted, nothing said
        f = {x["id"]: x for x in fs("usual")}["kind"]                               # more than hardly anything, and still nothing unusual
        self.assertIn("na jednoj velikoj burzi oklade s posuđenim novcem mijenjale su se kao i inače.", f["hr"])
        self.assertIn("bets with borrowed money changed as they usually do on one large exchange.", f["en"])

    def test_the_big_players_are_the_ones_of_the_block(self):
        """28.12.: 120 rich accounts held twice as much on a fall as on a rise, the accounts with the largest bets as much on both sides: one page, one answer."""
        f = {x["id"]: x for x in fs()}
        self.assertEqual(f["whales"]["reading"], 1)
        x = {"l_usd": 685e6, "s_usd": 733e6, "dolje": {"10": [124e6, 11]}, "gore": {"10": [49e6, 7]}}
        f = {x["id"]: x for x in fs(hrpe={"ts": NOW, "coini": {"BTC": x}}, likv={})}
        self.assertIsNone(f["whales"]["reading"])
        self.assertIn("685", f["whales"]["hr"])
        self.assertIsNone(f["pool"]["reading"])

    def test_what_one_exchange_shows_says_so_also_as_a_reason(self):
        """28.12.: the fee and the big players are read on one exchange whatever the open bets are read on; as a reason the clause stands on the first screen without the card's line."""
        gdje = ("na jednoj velikoj burzi", "on one large exchange")
        for scope in ("one", "all"):
            for fund, lo, sh in ((.001, 420e6, 180e6), (-.001, 180e6, 420e6), (.0001, 300e6, 300e6)):
                d = {**CASES["leverage"](), "scope": scope, "fund": fund}
                f = {x["id"]: x for x in Z.facts(snap(kitovi={"ts": NOW - H, "coins": {"BTC": {"long_usd": lo, "short_usd": sh}}}), d, HOME)}
                for k in ("funding", "whales"):
                    self.assertEqual(f[k]["reading"] is None, fund == .0001)
                    for lang, w in zip(("hr", "en"), gdje):
                        self.assertEqual(f[k][lang].count(w), 1, f[k][lang])
                        if f[k]["reading"]:
                            self.assertEqual(f[k]["c_" + lang].count(w), 1, f[k]["c_" + lang])

    def test_clauses_have_no_numbers_but_the_periods(self):
        for kw in ({}, dict(fng=[(NOW, 80.0, "x")], dom={"mcap_chg24": -3.0})):
            for x in fs(**kw):
                for c in (x["c_hr"], x["c_en"]) if x["reading"] else ():
                    self.assertLess(len(c), 125)
                    self.assertLessEqual(set(re.findall(r"\d+", c)), {"200"}, c)


def F(up, dn):
    return [{"id": f"{s}{i}", "hr": f"Podatak {s}{i}.", "en": f"Fact {s}{i}.", "reading": r, "age_h": 1, "c_hr": f"je {s}{i}", "c_en": f"it is {s}{i}"}
            for s, n, r in (("u", up, 1), ("d", dn, -1)) for i in range(n)]


class Text(unittest.TestCase):
    def test_every_case_names_its_reasons(self):
        for up, dn, lean, sure, hr, en in (
                (5, 1, "up", "medium", "Tržište bi moglo gore jer je u0. Uz to je u1.", "The market could go up because it is u0. Also, it is u1."),
                (1, 3, "down", "weak", "Tržište bi moglo dolje jer je d0. Uz to je d1.", "The market could go down because it is d0. Also, it is d1."),
                (2, 1, "even", "weak", "Tržište bi moglo gore jer je u0. Ali moglo bi i dolje jer je d0.", "The market could go up because it is u0. But it could also go down because it is d0."),
                (0, 1, "even", "weak", "Tržište bi moglo dolje jer je d0, ali to je premalo za jasan smjer.",
                 "The market could go down because it is d0, but that is too little for a clear direction."),
                (0, 0, "even", "weak", "Tržište bi moglo i gore i dolje jer se nijedan znak ne ističe.", "The market could go either way because no sign stands out.")):
            a = Z.rules(F(up, dn))
            self.assertEqual([a[k] for k in ("lean", "sure", "conclusion_hr", "conclusion_en")], [lean, sure, hr, en])


class Validator(unittest.TestCase):
    def setUp(self):
        self.f = F(4, 3)
        self.a = {"lean": "up", "sure": "weak", "up": ["u2", "u0"], "down": ["d1", "d0", "d2"]}

    def bad(self, **kw):
        self.assertIsNone(Z.check({**self.a, **kw}, self.f)[0], kw)

    def test_good_keeps_the_order(self):
        out, why = Z.check(self.a, self.f)
        self.assertIsNone(why)
        self.assertEqual(out["conclusion_hr"], "Tržište bi moglo gore jer je u2. Uz to je u0.")
        self.assertEqual([r["fact"] for r in out["down"]], ["d1", "d0", "d2"])

    def test_no_words_of_the_ai_reach_the_page(self):
        """What the reviewer got through the old text validator: advice, invented numbers and events, facts turned around."""
        base = Z.check(self.a, self.f)[0]
        for w in ("je dobar trenutak za kupnju Bitcoina", "sada je prilika za ulazak na tržište", "je pametno prodati prije pada",
                  "now is a good moment for buying Bitcoin", "it is smart to sell before the fall", "it is going to rise, that is a safe bet",
                  "tržište naraslo 24 % u jednom danu", "Bitcoin pao 200 % ispod prosjeka", "Bitcoin narastao 9 % danas", "postoji 22 % izgleda za rast",
                  "se 7. siječnja očekuje velika odluka banke", "vjerojatnost rasta osamdeset posto, a cijena ide na sto tisuća dolara",
                  "Amerika danas odobrila novi fond i kamate su pale", "Cijena je viša od prosjeka zadnjih 200 dana", "Velike banke danas ulaze u kripto"):
            self.assertEqual(Z.check({**self.a, "conclusion_hr": w, "conclusion_en": w, "change_hr": w, "change_en": w}, self.f)[0], base)
            self.bad(up=[w, "u0"])
            self.bad(up=[{"fact": "u0", "hr": w, "en": w}, "u1"])
            self.bad(lean=w)
            self.bad(sure=w)
        self.assertEqual({v["type"] if "type" in v else None for v in Z.SCHEMA["properties"].values()}, {"string", "array"})
        self.assertTrue(all("enum" in v or v["type"] == "array" for v in Z.SCHEMA["properties"].values()))

    def test_rejects(self):
        for kw in ({"up": ["d0", "d1"]}, {"up": ["u0", "u0"]}, {"up": ["u0", "x"]}, {"up": ["u0"]}, {"up": []}, {"up": None},
                   {"up": ["u0", "u1", "u2", "u3"]}, {"up": "u0"}, {"up": [["u0"], "u1"]}, {"lean": "sideways"}, {"sure": "strong"}):
            self.bad(**kw)
        for a in (None, [], "up", {}):
            self.assertIsNone(Z.check(a, self.f)[0])
        self.assertIsNone(Z.check({"lean": "up", "sure": "weak", "up": [], "down": ["d0", "d1"]}, F(0, 2))[0])
        f = [{**self.f[0], "id": "bg", "reading": None}, *self.f]
        self.assertIsNone(Z.check({**self.a, "up": ["bg", "u0"]}, f)[0])

    def test_the_direction_is_held_against_the_facts(self):
        def ask(up, dn, lean, sure="medium"):
            a, _why = Z.check({"lean": lean, "sure": sure, "up": [f"u{i}" for i in range(min(up, 2))], "down": [f"d{i}" for i in range(min(dn, 2))]}, F(up, dn))
            return a and a["sure"]
        self.assertIsNone(ask(6, 2, "down"))                           # the reviewer's case
        self.assertEqual(ask(5, 2, "down"), "weak")
        self.assertEqual(ask(5, 2, "up"), "weak")
        self.assertEqual(ask(6, 2, "up"), "medium")
        self.assertEqual(ask(6, 2, "up", "weak"), "weak")
        self.assertIsNone(ask(6, 2, "even"))
        self.assertIsNone(ask(5, 0, "even"))                           # five signs for up are not "too little"
        self.assertIsNone(ask(0, 4, "even"))
        self.assertEqual(ask(5, 2, "even"), "weak")

    def test_a_choice_by_rules_reads_the_same(self):
        for kind in CASES:
            f = fs(kind)
            up, dn = Z.sides(f)
            r = Z.rules(f)
            r = {**r, "up": r["up"][:3], "down": r["down"][:3]}        # the rules list every reason, the AI its strongest
            self.assertEqual(Z.check({"lean": r["lean"], "sure": r["sure"], "up": [x["id"] for x in up[:3]], "down": [x["id"] for x in dn[:3]]}, f), (r, None))


class Base(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "m.db")
        self.con = C.connect(self.path)
        self.addCleanup(self.con.close)
        Z.ensure(self.con)
        self.f, self.calls = fs(), []
        for k, v in (("METER", False), ("CALL", self.call)):
            p = mock.patch.object(Z, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.answer = lambda model: {"data": good(self.f), "usage": {"in": 3000, "out": 700}, "model": model, "cost_usd": .001}

    def call(self, model, instr, user, schema, name, most, effort, timeout=None, retries=None):
        self.calls.append((model, effort))
        self.assertEqual(retries, 0)
        self.user = user
        return self.answer(model)


class Asking(Base):
    def test_prices_are_known(self):
        for m in (Z.MODEL, Z.MODEL2):
            self.assertTrue(A.known(m))
        self.assertLess(A.max_cost(Z.MODEL, 9000, Z.MAX_OUT) * Z.MAX_CALLS, Z.DAY_CAP)
        self.assertLess(A.max_cost(Z.MODEL2, 9000, Z.MAX_OUT) * 2, Z.DAY_CAP)

    def test_answer_and_ledger(self):
        a, model, why = Z.ask(self.con, self.f, NOW)
        self.assertEqual((a["lean"], model, why, self.calls), ("up", Z.MODEL, None, [(Z.MODEL, "low")]))
        self.assertEqual(Z.spent(self.con, NOW), (.001, 1))
        self.assertEqual({x["speaks_for"] for x in json.loads(self.user)}, {"up", "down", "background"})

    def test_fallback_once_on_404(self):
        def first_gone(model):
            if model == Z.MODEL:
                raise A.ApiError("HTTP 404: no model", status=404, model=model)
            return {"data": good(self.f), "usage": {}, "model": model, "cost_usd": .006}
        self.answer = first_gone
        self.assertEqual(Z.ask(self.con, self.f, NOW)[1], Z.MODEL2)
        self.assertEqual(self.calls, [(Z.MODEL, "low"), (Z.MODEL2, "none")])
        Z.ask(self.con, self.f, NOW + 60)
        self.assertEqual(len(self.calls), 3)                           # the missing one is not asked again that day

        def both_gone(model):
            raise A.ApiError("HTTP 404", status=404, model=model)
        self.answer = both_gone
        n = len(self.calls)
        self.assertIsNone(Z.ask(self.con, self.f, NOW + D)[0])
        self.assertEqual(len(self.calls) - n, 2)

    def test_other_errors_go_to_rules_and_are_booked(self):
        def broke(model):
            raise A.ApiError("mreža", model=model)
        self.answer = broke
        self.assertEqual(Z.ask(self.con, self.f, NOW)[0], None)
        self.assertEqual(len(self.calls), 1)
        self.assertGreater(Z.spent(self.con, NOW)[0], 0)               # it may have been billed

        def rejected(model):
            return {"data": {**good(self.f), "up": ["news"]}, "usage": {}, "model": model, "cost_usd": .002}
        self.answer = rejected
        a, _m, why = Z.ask(self.con, self.f, NOW)
        self.assertIsNone(a)
        self.assertIn("odbijen", why)

    def test_any_broken_call_is_booked_once(self):
        import http.client
        import ssl
        for i, e in enumerate((http.client.IncompleteRead(b"x"), ssl.SSLError("x"), OSError("x"), http.client.BadStatusLine("x"), KeyError("data"))):
            def broke(model, e=e):
                raise e
            self.answer, n = broke, len(self.calls)
            self.assertEqual(Z.ask(self.con, self.f, NOW + i * D)[2], "AI nije odgovorio")
            usd, k = Z.spent(self.con, NOW + i * D)
            self.assertEqual((k, len(self.calls) - n), (1, 1))
            self.assertGreater(usd, 0)
        self.answer = lambda model: {"data": good(self.f), "usage": {}, "model": model, "cost_usd": .002}
        with mock.patch.object(Z, "check", side_effect=TypeError):
            self.assertIn("odbijen", Z.ask(self.con, self.f, NOW + 9 * D)[2])
        self.assertEqual(Z.spent(self.con, NOW + 9 * D), (.002, 1))

    def test_booked_before_it_is_sent(self):
        seen = []

        def look(model):
            other = C.connect(self.path)                               # what a pass after a killed process would see
            seen.append(Z.spent(other, NOW))
            other.close()
            raise KeyboardInterrupt
        self.answer = look
        with self.assertRaises(KeyboardInterrupt):
            Z.ask(self.con, self.f, NOW)
        self.assertEqual(seen[0][1], 1)
        self.assertGreater(seen[0][0], 0)
        self.assertEqual(Z.spent(self.con, NOW), seen[0])

    def test_one_ledger_row_for_every_request_sent(self):
        import socket
        import urllib.error
        sent = []

        def net(req, timeout):
            m = json.loads(req.data)["model"]
            sent.append(m)
            if m == Z.MODEL:
                raise urllib.error.HTTPError(A.URL, 404, "x", {}, None)
            raise socket.timeout("x")
        with mock.patch.object(Z, "CALL", None), mock.patch.object(A, "_urlopen", net), mock.patch.object(A, "key", return_value="k"), \
                mock.patch.object(A.time, "sleep"):
            for _ in range(8):
                self.assertIsNone(Z.ask(self.con, self.f, NOW)[0])
        usd, n = Z.spent(self.con, NOW)
        self.assertEqual(n, len(sent))
        self.assertLessEqual(usd, Z.DAY_CAP)
        self.assertGreaterEqual(usd + 1e-9, sum(m == Z.MODEL2 for m in sent) * A.max_cost(Z.MODEL2, len(Z.INSTR) + len(json.dumps(Z.SCHEMA)), Z.MAX_OUT))

    def test_caps(self):
        self.con.execute("INSERT INTO zk_ai (ts, usd) VALUES (?, .0495)", (NOW,))
        self.assertEqual(Z.ask(self.con, self.f, NOW)[2], "dnevni strop")
        self.assertEqual(self.calls, [])
        self.assertIsNotNone(Z.ask(self.con, self.f, NOW + D)[0])
        self.con.execute("DELETE FROM zk_ai")
        self.con.executemany("INSERT INTO zk_ai (ts, usd) VALUES (?, 0)", [(NOW,)] * Z.MAX_CALLS)
        self.assertEqual(Z.ask(self.con, self.f, NOW)[2], "dnevni strop")
        for v, cap in (("5", Z.DAY_CAP), ("0.01", .01), ("0", 0), ("x", Z.DAY_CAP)):
            with mock.patch.dict(os.environ, {"ZAKLJUCAK_AI_USD_DAY": v}):
                self.assertEqual(Z.day_usd(), cap)
        with mock.patch.dict(os.environ, {"ZAKLJUCAK_AI_USD_DAY": "0"}):
            self.assertEqual(Z.ask(self.con, self.f, NOW + 2 * D)[2], "isključeno")

    def test_a_locked_database_sends_nothing(self):
        import sqlite3
        other = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(other.close)
        self.con.execute("PRAGMA busy_timeout = 20")
        other.execute("BEGIN IMMEDIATE")
        self.assertEqual(Z.ask(self.con, self.f, NOW), (None, None, "baza zauzeta"))
        other.execute("ROLLBACK")
        self.assertEqual((self.calls, Z.spent(self.con, NOW)), ([], (0.0, 0)))
        self.assertIsNotNone(Z.ask(self.con, self.f, NOW)[0])

    def test_no_key(self):
        with mock.patch.object(Z, "CALL", None), mock.patch.object(A, "has_key", return_value=False):
            self.assertEqual(Z.ask(self.con, self.f, NOW)[2], "nema ključa")


class Pass(Base):
    def tick(self, now, d=None):
        d = {**(d or CASES["leverage"]()), "ts": now}
        C._store(self.con, "btcminuta", now, d)
        with mock.patch.object(Z, "home", return_value=HOME), mock.patch.object(Z, "facts", return_value=self.f):
            return C.tick(self.con, now, only=["zakljucak"], log=None)

    def rows(self):
        return self.con.execute("SELECT ts, src, key FROM zk ORDER BY ts").fetchall()

    def test_when(self):
        for h in range(7):
            self.assertEqual(self.tick(NOW + h * H), {"zakljucak": "ok"})
        self.assertEqual([r[0] for r in self.rows()], [NOW, NOW + 6 * H])
        self.tick(NOW + 7 * H, CASES["closing"]())                     # the kind changed
        self.assertEqual(self.rows()[-1][::2], (NOW + 7 * H, "closing:1|below"))
        self.tick(NOW + 8 * H, rep(candles(-1), pts=oi(-.05)))         # the direction changed
        self.assertEqual(len(self.rows()), 4)
        self.tick(NOW + 9 * H, rep(candles(-1), pts=oi(-.05)))
        self.assertEqual(len(self.rows()), 4)

    def test_key_follows_what_the_card_says(self):
        d = {**CASES["leverage"](), "ma200": None}
        gone = {**d, "mv": {**d["mv"], "kept": .05}}
        self.assertEqual((Z.key_of(d), Z.key_of(gone)), ("leverage:1", "leverage:1:gone"))
        self.assertEqual({Z.key_of({**rep(candles(), pts=oi(x)), "ma200": None}) for x in (.05, -.05, 0)}, {"calm:leverage", "calm:closing", "calm:flat"})
        self.assertEqual({Z.key_of({**CASES[k](), "ma200": None}) for k in ("flat", "usual")}, {"flat:1"})          # between these two no new text is paid for

    def test_a_change_that_rounds_to_zero_is_called_the_same(self):
        f = {x["id"]: x for x in Z.facts({**snap(), "dom": {"mcap_chg24": .01}}, CASES["leverage"](), HOME)}
        self.assertIn("otprilike jednako", f["market"]["hr"])
        self.assertIn("about the same", f["market"]["en"])

    def test_crossing_the_200_day_average_rewrites_it(self):
        d = CASES["leverage"]()
        below, above = {**d, "ma200": d["price"] * 1.01}, {**d, "ma200": d["price"] * .99}
        self.assertEqual((Z.key_of(below), Z.key_of(above)), ("leverage:1|below", "leverage:1|above"))
        self.tick(NOW, below)
        self.tick(NOW + H, below)
        self.assertEqual(len(self.rows()), 1)
        self.tick(NOW + 2 * H, above)
        self.assertEqual([k for _t, _s, k in self.rows()], ["leverage:1|below", "leverage:1|above"])

    def test_a_broken_connection_still_leaves_a_text(self):
        def broke(model):
            raise OSError("x")
        self.answer = broke
        for h in range(4):
            self.assertEqual(self.tick(NOW + h * H), {"zakljucak": "ok"})
        self.assertEqual((len(self.calls), Z.load(self.path)["src"]), (1, "rules"))

    def test_a_reason_from_the_old_map_is_not_shown_and_is_replaced_at_once(self):
        """28.12.: the map of estimated liquidations is gone; what was concluded from it is not shown for its last six hours."""
        self.tick(NOW)
        a = json.loads(self.con.execute("SELECT data FROM zk").fetchone()[0])
        a["up"] = [{"fact": "pool", "hr": "Najveća hrpa oklada je iznad cijene.", "en": "The largest pile of bets is above the price."}]
        self.con.execute("UPDATE zk SET data = ?", (json.dumps(a, ensure_ascii=False),))
        self.con.commit()
        self.assertIsNone(Z.load(self.path))
        self.assertEqual(self.tick(NOW + H), {"zakljucak": "ok"})
        self.assertEqual(len(self.rows()), 2)
        self.assertNotIn("hrpa", json.dumps(Z.load(self.path), ensure_ascii=False))

    def test_no_fresh_report_no_conclusion(self):
        C._store(self.con, "btcminuta", NOW - 5 * H, {**CASES["leverage"](), "ts": NOW - 5 * H})
        self.assertIn("nema svježeg", C.tick(self.con, NOW, only=["zakljucak"], log=None)["zakljucak"])
        self.assertEqual(self.calls, [])
        self.assertIsNone(Z.load(self.path))

    def test_after_its_sources(self):
        k = list(C.SOURCES)
        for s in ("btcminuta", "novac", "stable", "hl_kitovi", "cg_global"):
            self.assertLess(k.index(s), k.index("zakljucak"))

    def test_rules_are_labelled_and_never_ai(self):
        def broke(model):
            raise A.ApiError("HTTP 500", status=500)
        self.answer = broke
        self.tick(NOW)
        z = Z.load(self.path)
        self.assertEqual(z["src"], "rules")
        w = text(UZ.card("hr", z, NOW))
        self.assertIn("Izbrojeno po pravilima", w)
        self.assertNotIn("odabrao je AI", w)
        self.assertNotIn("chosen by AI from", text(UZ.card("en", z, NOW)))

    def test_reads_what_the_pass_stored(self):
        C._store(self.con, "btcminuta", NOW, {**CASES["leverage"](), "ts": NOW})
        C._store(self.con, "cg_global", NOW - H, {"btc_dom": 58.0, "mcap": 3e12, "mcap_chg24": -2.5})
        C._store(self.con, "stable", NOW - 3 * D, {"total": [[NOW - 40 * D, 1e11], [NOW - 3 * D, 2e11]]})      # late
        with mock.patch.object(Z, "home", return_value={}):
            self.assertEqual(C.tick(self.con, NOW, only=["zakljucak"], log=None), {"zakljucak": "ok"})
        f = {x["id"]: x for x in json.loads(self.con.execute("SELECT facts FROM zk").fetchone()[0])}
        self.assertEqual((f["market"]["reading"], f["market"]["age_h"]), (None, 1))
        self.assertNotIn("stable", f)

    def test_scoring(self):
        up = {**CASES["leverage"](), "price": 50000.0}
        self.tick(NOW, up)
        C._store(self.con, "btcminuta", NOW + D, {**up, "ts": NOW + D, "price": 51000.0})
        Z.settle(self.con, NOW + D - 60)
        self.assertEqual(Z.score(self.con)["n"], 0)
        Z.settle(self.con, NOW + D + 60)
        self.assertEqual(Z.score(self.con), {"n": 1, "k": 1, "n7": 0, "k7": 0})
        C._store(self.con, "btcminuta", NOW + 7 * D, {**up, "ts": NOW + 7 * D, "price": 49000.0})
        Z.settle(self.con, NOW + 7 * D)
        self.assertEqual(Z.score(self.con), {"n": 1, "k": 1, "n7": 1, "k7": 0})

    def test_a_late_price_is_not_scored(self):
        d = {**CASES["leverage"](), "price": 50000.0, "ts": NOW - 2.9 * H}
        C._store(self.con, "btcminuta", int(NOW - 2.9 * H), d)
        with mock.patch.object(Z, "home", return_value=HOME):
            C.tick(self.con, NOW, only=["zakljucak"], log=None)
        C._store(self.con, "btcminuta", NOW + D, {**d, "ts": NOW + D, "price": 51000.0})
        Z.settle(self.con, NOW + D + 60)
        self.assertEqual((len(self.rows()), Z.score(self.con)["n"]), (1, 0))

    def test_its_row_is_not_fresh_market_data(self):
        from makrosit import tumac
        t = NOW + int(1.5 * H)
        C._store(self.con, "btcminuta", NOW, {**CASES["leverage"](), "ts": NOW})
        with mock.patch.object(Z, "home", return_value=HOME):
            C.tick(self.con, t, only=["zakljucak"], log=None)
        self.assertEqual(tumac.snapshot(t, self.path)["updated"], NOW)

    def test_score_counts_ai_with_a_direction_once_a_day(self):
        def row(ts, src, lean, b):
            self.con.execute("INSERT INTO zk (ts, src, lean, price, data, p24) VALUES (?,?,?,100,?,?)", (ts, src, lean, "{}", b))
        for i in range(8):
            row(NOW + i * 6 * H, "ai", "down", 90)
        row(NOW + 30 * D, "ai", "even", 90)
        row(NOW + 31 * D, "rules", "up", 110)
        row(NOW + 32 * D, "ai", "up", None)
        self.assertEqual({k: Z.score(self.con)[k] for k in ("n", "k")}, {"n": 2, "k": 2})


class Page(unittest.TestCase):
    def z(self, f=None, **kw):
        f = f or fs()
        return {"ts": NOW, "src": "ai", "score": {"n": 0, "k": 0}, **Z.check(good(f), f)[0], **kw}

    def test_both_languages(self):
        self.assertEqual(set(UZ.T["hr"]), set(UZ.T["en"]))
        for kind in CASES:
            z = {"ts": NOW, "src": "rules", "score": {}, **Z.rules(fs(kind))}
            en, hr = text(UZ.card("en", z, NOW)), text(UZ.card("hr", z, NOW))
            self.assertIsNone(HR.search(en), en)
            self.assertIn("not financial advice", en)
            self.assertIn("financijski savjet", hr)
            self.assertIn("Tržište bi moglo", hr)
            self.assertIn(U.when(NOW, "hr"), hr)

    def test_open_part_is_short(self):
        h = UZ.card("hr", self.z(), NOW)
        shown, fold = h.split("<details>")
        self.assertLess(len(text(shown)), 480)
        self.assertIn("financijski savjet", shown)
        self.assertIn("Zašto gore", fold)
        self.assertIn("Zašto dolje", fold)

    def test_a_word_is_not_broken_after_its_hyphen(self):
        h = UZ.card("hr", self.z(conclusion_hr="Tržište bi moglo gore jer novca u SAD-u ima više nego prije godinu dana.", up=[{"fact": "money", "hr": "Novca u SAD-u je 6 % više.", "en": "x"}]), NOW)
        self.assertEqual((h.count("SAD\u2011u"), h.count("SAD-u")), (2, 0))

    def test_the_fold_says_how_many_signs(self):
        f = F(5, 2)
        a = UZ.card("hr", {"ts": NOW, "src": "ai", **Z.check(good(f), f)[0]}, NOW)
        self.assertIn("Najvažniji razlozi (znakova za gore:\u00a05, za\u00a0dolje:\u00a02)", a)          # a number never stands alone on the next line
        self.assertEqual(a.count("<li>"), 5)
        r = {"ts": NOW, "src": "rules", **Z.rules(f)}
        self.assertIn("Svi razlozi (znakova za gore:\u00a05, za\u00a0dolje:\u00a02)", UZ.card("hr", r, NOW))
        self.assertIn("All the reasons (signs for up:\u00a05, for\u00a0down:\u00a02)", UZ.card("en", r, NOW))
        self.assertEqual(UZ.card("hr", r, NOW).count("<li>"), 7)

    def test_it_does_not_point_to_this_screen(self):               # most reasons are not shown on it
        for src in ("ai", "rules"):
            self.assertIn("iz svih naših podataka o tržištu", text(UZ.card("hr", self.z(src=src), NOW)))
            self.assertIn("from all our market data", text(UZ.card("en", self.z(src=src), NOW)))

    def test_the_marks_promise_nothing(self):
        self.assertIn("To nije dokazan znak za dalje", words(CASES["leverage"](), "hr"))
        self.assertIn("Not a proven signal for what comes next", words(CASES["leverage"](), "en"))

    def test_old_text_is_hidden(self):
        self.assertTrue(UZ.parts(self.z(), NOW + 12 * H)["hr"])
        self.assertEqual(UZ.parts(self.z(), NOW + 12 * H + 1), {})
        self.assertEqual(UZ.parts({}, NOW), {})

    def test_never_without_the_verdict_of_the_card(self):
        d = CASES["leverage"]()
        z = UZ.parts(self.z(ts=NOW + 2 * H), NOW + 13 * H)
        self.assertTrue(z["hr"])
        for lang in ("hr", "en"):
            self.assertIn("zk-l", U.card(lang, d, NOW, after=z[lang]))
            self.assertNotIn("zk-l", U.card(lang, d, NOW + 13 * H, after=z[lang]))
            h = U.card(lang, d, NOW + 4 * H, after=z[lang])            # late: said above it
            self.assertLess(h.index("bm-late"), h.index("zk-l"))
        self.assertEqual(U.app_html({}, NOW, z), "")

    def test_share_of_right_calls_only_from_twenty(self):
        w = text(UZ.card("hr", self.z(score={"n": 19, "k": 15}), NOW))
        self.assertIn("Još mjerimo koliko često pogađa", w)
        self.assertNotIn("15", w)
        self.assertIn("AI je dosad pogodio 12 od 20", text(UZ.card("hr", self.z(score={"n": 20, "k": 12}), NOW)))

    def test_nothing_technical(self):
        for z in (self.z(), self.z(src="rules")):
            self.assertNotRegex("".join(UZ.parts(z, NOW).values()), r"(?i)gpt|openai|luna|terra|USD_DAY")

    def test_only_in_the_app_right_under_the_card(self):
        with mock.patch.object(B, "load", return_value=CASES["leverage"]()), mock.patch.object(Z, "load", return_value=self.z()):
            h = pocetna.page({}, now=NOW)[1]
            at = [h.index(x) for x in ("bm bm-hr", "<div class='bm-q", "<div class=zk lang=hr", "<p class=bm-v>", "bm bm-en", "<div class=zk lang=en",
                                       "Novčanici koji kupuju prije pumpe")]
            self.assertEqual(at, sorted(at))
            with mock.patch.object(Z, "load", side_effect=OSError):    # a broken conclusion never takes the card down
                self.assertIn("bm bm-hr", pocetna.page({}, now=NOW)[1])
            with mock.patch("time.time", return_value=NOW):
                for lang in ("en", "hr"):
                    self.assertNotIn("zk-l", MS.body_html(lang, {}, {}, None))
        self.assertEqual(MS._late({"status": {"zakljucak": {"stale": True}}, "fng": [1]}, {}, "hr"), [])

    def test_its_cap_is_in_the_sum_on_the_cost_page(self):
        from usage import troskovi
        with mock.patch.object(Z, "day_usd", return_value=0.0):
            a = troskovi._openai_day_cap()
        self.assertAlmostEqual(troskovi._openai_day_cap() - a, Z.DAY_CAP)

    def test_nothing_that_trades_reads_it(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for dp, dn, fn in os.walk(root):
            dn[:] = [x for x in dn if not x.startswith(".") and x != "node_modules"]
            if os.path.relpath(dp, root).split(os.sep)[0] in ("makrosit", "ui", "tests", "usage"):      # usage: the cost page reads its cap
                continue
            for f in fn:
                if f.endswith(".py"):
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotRegex(fh.read(), r"makrosit[. ]+(import )?(zakljucak|btcvrste)", f)


if __name__ == "__main__":
    unittest.main()
