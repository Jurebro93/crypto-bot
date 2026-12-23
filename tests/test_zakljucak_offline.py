"""23.12.: spot or leverage on top of the Bitcoin card, its history by kind (makrosit/btcvrste.py) and the conclusion from
all the data (makrosit/zakljucak.py, ui/zakljucak.py). No network."""
import copy
import json
import os
import random
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from critic import openai_api as A  # noqa: E402
from makrosit import btcminuta as B, btcvrste as V, collect as C, zakljucak as Z  # noqa: E402
from test_btcminuta_offline import CASES, H, HR, NOW, candles, liq, oi, path, rep, words  # noqa: E402
from ui import btcminuta as U, makrosit as MS, pocetna, zakljucak as UZ  # noqa: E402

D = 86400


def text(h):
    return re.sub(r"\s+", " ", re.sub(r"<style>.*?</style>|<[^>]+>", " ", h, flags=re.S)).replace("\u00a0", " ")


class Study(unittest.TestCase):
    def test_open_interest_on_the_hour_never_from_later(self):
        pts = [(k * 300, 100.0) for k in range(1, 40)]
        pts = [p for p in pts if p[0] != 2 * H]                       # one reading on the hour is missing
        pts[pts.index((2 * H - 300, 100.0))] = (2 * H - 300, 101.0)
        got, bad = V.hourly_oi(pts)
        self.assertEqual((got[H], got[2 * H], bad), (100.0, 101.0, 0))
        self.assertEqual(V.hourly_oi([(k * 300, 200.0 if k == 12 else 100.0) for k in range(30)])[1], 1)

    def test_kinds_use_the_live_verdict(self):
        K = candles(1, .62)
        i = V.P.find_events(K, 1)[0]
        for buy, chg, kind in ((.62, 0, "spot"), (.62, .05, "mixed"), (.5, .05, "leverage"), (.5, -.05, "closing"), (.5, 0, "unclear")):
            K = candles(1, buy)
            self.assertEqual(V.kind_of(K, oi(chg), i - 2, i, i, 1)[0], kind)
        self.assertEqual(V.kind_of(candles(1, .5), {}, i - 2, i, i, 1)[0], "nodata")
        # later candles and readings change nothing
        a = V.kind_of(K, oi(.05), i - 2, i, i, 1)
        late = {**oi(.05), K[i][0] + 3 * H: 9e9}
        self.assertEqual(a, V.kind_of(K[:i + 1], late, i - 2, i, i, 1))

    def test_find_matches_the_history(self):
        K = path([(.02, .6)] * 3 + [(0, .5)] * 80 + [(.02, .6)] * 3)
        self.assertEqual(V.find(K, 1), V.P.find_events(K, 1))
        self.assertGreaterEqual(len(V.find(K, 1, .03)), 2)

    def test_statistics(self):
        rnd = random.Random(1)
        self.assertEqual(V.wilson(5, 10), [0.237, 0.763])
        self.assertIsNone(V.wilson(0, 0))
        self.assertLess(V.perm_p(["a"] * 20 + ["b"] * 20, [1] * 20 + [0] * 20, rnd, 300), .01)
        self.assertGreater(V.perm_p(["a", "b"] * 20, [1, 1, 0, 0] * 10, rnd, 300), .5)
        c = V.corr([(k * D, k % 7, 2 * (k % 7)) for k in range(100)], 14 * D, rnd, 50)
        self.assertEqual(c["r"], [1.0, 1.0, 1.0])

    def test_differs_only_when_both_samples_agree(self):
        def full(a, b):
            return {"variants": {n: {"up": {"p": {"up24": p, "up7": .9}}} for n, p in ((V.BIG, a), (V.WIDE, b))}}
        self.assertFalse(V.differs(full(.001, .4), "up"))
        self.assertFalse(V.differs(full(None, .001), "up"))
        self.assertTrue(V.differs(full(.001, .001), "up"))

    def test_committed_counts(self):
        self.assertLess(os.path.getsize(B.VRSTE), 50_000)
        v = B.vrste()
        for s in ("up", "down"):
            for base in ("big", "wide"):
                t = v[s][base]
                self.assertEqual(sum(t[k]["n"] for k in V.KINDS), t["all"]["n"])
                for f in ("up24", "up7"):
                    self.assertEqual(sum(t[k][f] for k in V.KINDS), t["all"][f])
            self.assertFalse(v[s]["differs"])
        self.assertEqual((v["up"]["with"], v["down"]["with"]), ([50, 51], [50, 50]))
        self.assertEqual((v["up"]["big"]["all"]["up24"], v["down"]["big"]["all"]["up24"]), (28, 32))


class Kind(unittest.TestCase):
    def test_past_of_the_same_kind(self):
        d = CASES["leverage"]()
        p = d["past"]
        self.assertEqual((p["kind"], p["base"], p["n"]), ("leverage", "wide", B.vrste()["up"]["wide"]["leverage"]["n"]))
        w = words(d, "hr")
        self.assertIn("Skokovi s posuđenim novcem (leverage) od 2020.", w)
        self.assertIn("Dosad se nije pokazalo da je važno", w)
        self.assertIn("Ovdje brojimo i manje", w)
        self.assertEqual(CASES["squeeze"]()["past"]["kind"], "closing")
        self.assertIn("za prošlost ne znamo", words(CASES["squeeze"](), "hr"))
        self.assertIsNone(CASES["calm"]()["past"])

    def test_too_few_falls_back_and_says_so(self):
        d = rep(candles(-1, .38), oi=oi(.06))                          # falls with both: under 20 cases
        p = d["past"]
        self.assertEqual((d["kind"], p["base"], p["n"]), ("mixed", "all", 50))
        self.assertLess(p["few"], B.HIST_MIN)
        self.assertIn(f"Takvih padova bilo je premalo ({p['few']})", words(d, "hr"))
        self.assertIn("There were too few such falls", words(d, "en"))
        p = CASES["mixed"]()["past"]                                   # forced closings have no recorded past
        self.assertEqual((p["kind"], p["base"], p["few"]), (None, "all", None))
        self.assertEqual(CASES["nodata"]()["past"]["base"], "all")

    def test_big_sample_first_and_a_difference_is_said(self):
        d = CASES["spot"]()
        v = copy.deepcopy(B.vrste())
        v["up"]["big"]["spot"]["n"], v["up"]["differs"] = 20, True
        d["past"] = B.past(d, v)
        self.assertEqual((d["past"]["base"], d["past"]["n"]), ("big", 20))
        self.assertIn("ali to nije pravilo", words(d, "hr"))
        self.assertIsNone(B.past(d, {}))

    def test_label(self):
        want = {"spot": (5, "Spot: prava kupnja", "Spot: real buying"), "leverage": (1, "Leverage: posuđeni novac", "Leverage: borrowed money"),
                "mixed": (3, "Oboje", "Both"), "squeeze": (2, "Prisilna kupnja", "Forced buying"), "calm": (None, "Miran dan", "A calm day"),
                "unclear": (None, "Nije jasno", "Not clear"), "nodata": (None, "Nije jasno", "Not clear")}
        for k, (step, hr, en) in want.items():
            d = CASES[k]()
            self.assertEqual(B.scale(d)[0], step, k)
            for lang, w in (("hr", hr), ("en", en)):
                h = U.card(lang, d, NOW)
                q = h[h.index("<div class='bm-q"):h.index("<p class=bm-v>")]       # before the sentence
                self.assertIn(w, q)
                self.assertEqual(q.count("class=on"), 1 if step else 0)
                self.assertIn("<b>Leverage</b>", q)
                self.assertIn("<b>Spot</b>", q)
                self.assertIn("<svg", q)                                          # never colour alone
                self.assertIn(("step " if lang == "en" else "na ") + str(step) if step else ("no marker" if lang == "en" else "bez oznake"), q)
                self.assertNotIn("%", q)
        f = text(U.label_html(rep(candles(-1, .38)), U.T["hr"]))
        self.assertIn("Spot: prava prodaja", f)
        self.assertIn("ovaj pad", f)
        self.assertIn("Prisilna prodaja", text(U.label_html(rep(candles(-1, .5), liq=liq(lo=9e7)), U.T["hr"])))

    def test_calm_day_says_what_carried_it(self):
        for buy, chg, step, w in ((.56, 0, 5, "prave kupnje (spot)"), (.53, 0, 4, "prave kupnje (spot)"), (.47, 0, 4, "prave prodaje (spot)"),
                                  (.5, .03, 2, "novih oklada (leverage)"), (.53, .03, 3, "i spot i leverage")):
            o = {t: 100000 * (1 + (chg if t > NOW - 3 * H else 0)) for t in oi()}
            d = rep(candles(0, buy), oi=o)
            self.assertEqual((d["kind"], B.scale(d)[0]), ("calm", step))
            self.assertIn(w, words(d, "hr"))
        self.assertIn("neither spot nor leverage", words(CASES["calm"](), "en"))

    def test_whole_market(self):
        self.assertIn("u 50 od 51 naglog skoka", words(CASES["spot"](), "hr"))
        self.assertIn("in 50 of 50 sudden falls", words(rep(candles(-1, .38)), "en"))
        self.assertIn("100 of 101 times", words(CASES["calm"](), "en"))

    def test_a_report_stored_before_this_change(self):
        d = CASES["spot"]()
        del d["past"]
        self.assertIn("Spot: prava kupnja", words(d, "hr"))


def snap(**kw):
    day = NOW // D * D
    M = {"now": NOW, "status": {k: {"ok_ts": NOW - 2 * H} for k in ("likv", "cg_global", "stable", "hl_kitovi")},
         "fng": [(day, 22.0, "Extreme Fear")], "dom": {"mcap_chg24": 2.4},
         "stable": {"total": [[day - k * D, 300e9 - k * 2e8] for k in range(40, -1, -1)]},
         "likv": {"coins": {"BTC": {"win": {"7d": {"up": [[56012, 9e8, .04]], "dn": [[51000, 3e8, -.04]]}}}}},
         "kitovi": {"ts": NOW - H, "coins": {"BTC": {"long_usd": 420e6, "short_usd": 180e6}}}}
    M.update(kw)
    return M


HOME = {"range": 12, "jumped": 4, "calls": 31, "infl": {"n": 9, "lean": "bear", "ts": NOW - 5 * H}}


def fs(kind="spot", **kw):
    return Z.facts(snap(**kw), CASES[kind](), HOME)


def good(f):
    up, dn = Z.sides(f)
    return {"lean": "up", "sure": "weak", "conclusion_hr": Z.OPEN["up"][0] + "na tržište dolazi novi novac.",
            "conclusion_en": Z.OPEN["up"][1] + "new money is coming in.",
            "up": [{"fact": x["id"], "hr": x["hr"], "en": x["en"]} for x in up[:3]],
            "down": [{"fact": x["id"], "hr": x["hr"], "en": x["en"]} for x in dn[:3]],
            "change_hr": "Mišljenje bi promijenio novi nagli pad Bitcoina.", "change_en": "A new sudden fall of Bitcoin would change this view."}


class Facts(unittest.TestCase):
    def test_everything_fresh_is_there(self):
        f = {x["id"]: x for x in fs()}
        self.assertLessEqual({"move", "kind", "history", "coins", "trend", "funding", "bets", "pool", "fear", "market", "stable", "influencers",
                              "whales", "range", "jumped", "calls"}, set(f))
        self.assertEqual({k: f[k]["reading"] for k in ("kind", "coins", "trend", "fear", "market", "stable", "influencers", "whales", "pool")},
                         {"kind": None, "coins": None, "trend": -1, "fear": 1, "market": 1, "stable": 1, "influencers": -1, "whales": 1, "pool": 1})
        self.assertIn("2,4 %", f["market"]["hr"])                      # the source's percent, not a fraction
        self.assertIn("56.000 $", f["pool"]["hr"])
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
        self.assertEqual(f, {"move", "kind", "history", "coins"})
        self.assertNotIn("influencers", {x["id"] for x in Z.facts(snap(), CASES["calm"](), {"infl": {"n": 2, "lean": "bull", "ts": NOW}})})

    def test_m2(self):
        import calendar
        months = [calendar.timegm((2025 + (k // 12), k % 12 + 1, 1, 0, 0, 0)) for k in range(23)]          # to Nov 2026
        f = {x["id"]: x for x in fs(novac={"m2": [[t, 100 + k] for k, t in enumerate(months)], "test": {}})}
        self.assertEqual(f["money"]["reading"], 1)
        self.assertNotIn("money", {x["id"] for x in fs(novac={"m2": [[t, 100 + k] for k, t in enumerate(months[:16])], "test": {}})})

    def test_rules_text_passes_its_own_validator(self):
        for kind in CASES:
            for f in (fs(kind), fs(kind, fng=[(NOW, 80.0, "x")], dom={"mcap_chg24": -3.0}), Z.facts({"now": NOW, "status": {}, "fng": []}, CASES[kind](), {})):
                a = Z.rules(f)
                self.assertEqual(Z.check(a, f)[1], None, a)
        up = [x for x in fs() if x["reading"] == 1]
        self.assertEqual((Z.rules(up)["lean"], Z.rules([])["lean"]), ("up", "even"))


class Validator(unittest.TestCase):
    def setUp(self):
        self.f = fs()

    def bad(self, **kw):
        a = {**good(self.f), **kw}
        self.assertIsNone(Z.check(a, self.f)[0], kw)

    def test_good(self):
        out, why = Z.check(good(self.f), self.f)
        self.assertIsNone(why)
        self.assertEqual(out["lean"], "up")

    def test_rejects(self):
        hr, en = Z.OPEN["up"]
        for tail in ("sada kupi Bitcoin.", "vrijeme je za kupnju Bitcoina.", "cijena će rasti.", "to je zajamčeno.", "više na www.nesto.com stranici.",
                     "je ovo dokazan znak rasta.", "ga nosi prava kupnja (spot).", "je cijena 99.999 $ blizu.", "to kaže GPT iz podataka.",
                     "adresa 7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU kupuje.", "raste \U0001F680 cijena."):
            self.bad(conclusion_hr=hr + tail)
        for tail in ("you should buy Bitcoin.", "buy now is the idea.", "it will rise soon.", "this is guaranteed to work.", "real buying carried it.",
                     "a proven signal appeared.", "see https://a.b for more.", "the price is near $12,345 now.", "novac dolazi na tržište."):
            self.bad(conclusion_en=en + tail)
        self.bad(conclusion_hr="Cijena bi mogla gore jer dolazi novac.")
        self.bad(lean="down")                                          # the sentence says up
        self.bad(lean="sideways")
        self.bad(sure="strong")
        self.bad(up=[])
        self.bad(change_en="")

    def test_reasons_stand_on_their_fact(self):
        g = good(self.f)
        self.bad(up=g["down"], down=g["up"])
        self.bad(up=[g["up"][0]] * 2)
        self.bad(up=[{**g["up"][0], "fact": "kind"}, g["up"][1]])
        self.bad(up=[{**r, "hr": "Tržište vrijedi 7,7 % više."} for r in g["up"]])
        fear = next(r for r in g["up"] if r["fact"] == "fear")
        self.bad(up=[{**fear, "hr": "Indeks straha je 56.000 od 100."}, *(r for r in g["up"] if r is not fear)])     # another fact's number

    def test_numbers(self):
        allowed = {87432.0, 6.24, 22.0}
        for ok in ("87.432 $", "$87,432", "oko 87.000 $", "6,2 %", "6.2%", "6 %", "22 od", "bez broja"):
            self.assertTrue(Z._known(ok, allowed), ok)
        for no in ("88.000", "6,3 %", "23", "87 $", "80.000"):
            self.assertFalse(Z._known(no, allowed), no)
        self.assertEqual(Z._of({"hr": "87.432 $", "en": "$87,432"}), {24.0, 87432.0})

    def test_sure_is_cut_when_the_facts_are_balanced(self):
        f = [x for x in self.f if x["reading"] != 1][:] + [x for x in self.f if x["reading"] == 1][:3]
        a = {**good(f), "sure": "medium"}
        self.assertEqual(Z.check(a, f)[0]["sure"], "weak")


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

    def call(self, model, instr, user, schema, name, most, effort, timeout=None):
        self.calls.append((model, effort))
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
            return {"data": {**good(self.f), "conclusion_en": Z.OPEN["up"][1] + "it will rise."}, "usage": {}, "model": model, "cost_usd": .002}
        self.answer = rejected
        a, _m, why = Z.ask(self.con, self.f, NOW)
        self.assertIsNone(a)
        self.assertIn("odbijen", why)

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

    def test_no_key(self):
        with mock.patch.object(Z, "CALL", None), mock.patch.object(A, "has_key", return_value=False):
            self.assertEqual(Z.ask(self.con, self.f, NOW)[2], "nema ključa")


class Pass(Base):
    def tick(self, now, d=None):
        d = {**(d or CASES["spot"]()), "ts": now}
        C._store(self.con, "btcminuta", now, d)
        with mock.patch.object(Z, "home", return_value=HOME), mock.patch.object(Z, "facts", return_value=self.f):
            return C.tick(self.con, now, only=["zakljucak"], log=None)

    def rows(self):
        return self.con.execute("SELECT ts, src, key FROM zk ORDER BY ts").fetchall()

    def test_when(self):
        for h in range(7):
            self.assertEqual(self.tick(NOW + h * H), {"zakljucak": "ok"})
        self.assertEqual([r[0] for r in self.rows()], [NOW, NOW + 6 * H])
        self.tick(NOW + 7 * H, CASES["leverage"]())                    # the kind changed
        self.assertEqual(self.rows()[-1][::2], (NOW + 7 * H, "leverage:1"))
        self.tick(NOW + 8 * H, rep(candles(-1, .5), oi=oi(.05)))       # the direction changed
        self.assertEqual(len(self.rows()), 4)
        self.tick(NOW + 9 * H, rep(candles(-1, .5), oi=oi(.05)))
        self.assertEqual(len(self.rows()), 4)

    def test_no_fresh_report_no_conclusion(self):
        C._store(self.con, "btcminuta", NOW - 5 * H, {**CASES["spot"](), "ts": NOW - 5 * H})
        self.assertIn("nema svježeg", C.tick(self.con, NOW, only=["zakljucak"], log=None)["zakljucak"])
        self.assertEqual(self.calls, [])
        self.assertIsNone(Z.load(self.path))

    def test_after_its_sources(self):
        k = list(C.SOURCES)
        for s in ("btcminuta", "likv", "novac", "stable", "hl_kitovi", "cg_global"):
            self.assertLess(k.index(s), k.index("zakljucak"))

    def test_rules_are_labelled_and_never_ai(self):
        def broke(model):
            raise A.ApiError("HTTP 500", status=500)
        self.answer = broke
        self.tick(NOW)
        z = Z.load(self.path)
        self.assertEqual(z["src"], "rules")
        self.assertIn("Dosad to nije govorilo što dolazi poslije", text(UZ.card("hr", z, NOW)))
        w = text(UZ.card("hr", z, NOW))
        self.assertIn("Izbrojeno po pravilima", w)
        self.assertNotIn("Napisao AI", w)
        self.assertNotIn("written by AI from", text(UZ.card("en", z, NOW)))

    def test_reads_what_the_pass_stored(self):
        C._store(self.con, "btcminuta", NOW, {**CASES["spot"](), "ts": NOW})
        C._store(self.con, "cg_global", NOW - H, {"btc_dom": 58.0, "mcap": 3e12, "mcap_chg24": -2.5})
        C._store(self.con, "stable", NOW - 3 * D, {"total": [[NOW - 40 * D, 1e11], [NOW - 3 * D, 2e11]]})      # late
        with mock.patch.object(Z, "home", return_value={}):
            self.assertEqual(C.tick(self.con, NOW, only=["zakljucak"], log=None), {"zakljucak": "ok"})
        f = {x["id"]: x for x in json.loads(self.con.execute("SELECT facts FROM zk").fetchone()[0])}
        self.assertEqual((f["market"]["reading"], f["market"]["age_h"]), (-1, 1))
        self.assertNotIn("stable", f)

    def test_scoring(self):
        up = {**CASES["spot"](), "price": 50000.0}
        self.tick(NOW, up)
        C._store(self.con, "btcminuta", NOW + D, {**up, "ts": NOW + D, "price": 51000.0})
        Z.settle(self.con, NOW + D - 60)
        self.assertEqual(Z.score(self.con)["n"], 0)
        Z.settle(self.con, NOW + D + 60)
        self.assertEqual(Z.score(self.con), {"n": 1, "k": 1, "n7": 0, "k7": 0})
        C._store(self.con, "btcminuta", NOW + 7 * D, {**up, "ts": NOW + 7 * D, "price": 49000.0})
        Z.settle(self.con, NOW + 7 * D)
        self.assertEqual(Z.score(self.con), {"n": 1, "k": 1, "n7": 1, "k7": 0})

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
        for lang in ("hr", "en"):
            self.assertEqual(set(UZ.T["hr"]), set(UZ.T[lang]))
        for kind in CASES:
            z = {"ts": NOW, "src": "rules", "score": {}, **Z.rules(fs(kind))}
            en, hr = text(UZ.card("en", z, NOW)), text(UZ.card("hr", z, NOW))
            self.assertIsNone(HR.search(en), en)
            self.assertIn("not financial advice", en)
            self.assertIn("financijski savjet", hr)
            self.assertIn("Tržište bi moglo", hr)
            self.assertIn(U.when(NOW, "hr"), hr)

    def test_old_text_is_hidden(self):
        self.assertNotEqual(UZ.app_html(self.z(), NOW + 12 * H), "")
        self.assertEqual(UZ.app_html(self.z(), NOW + 12 * H + 1), "")
        self.assertEqual(UZ.app_html({}, NOW), "")

    def test_share_of_right_calls_only_from_twenty(self):
        w = text(UZ.card("hr", self.z(score={"n": 19, "k": 15}), NOW))
        self.assertIn("Još mjerimo koliko često pogađa", w)
        self.assertNotIn("15", w)
        self.assertIn("AI je dosad pogodio 12 od 20", text(UZ.card("hr", self.z(score={"n": 20, "k": 12}), NOW)))

    def test_nothing_technical(self):
        for z in (self.z(), self.z(src="rules")):
            self.assertNotRegex(UZ.app_html(z, NOW), r"(?i)gpt|openai|luna|terra|USD_DAY")

    def test_only_in_the_app_right_under_the_card(self):
        with mock.patch.object(B, "load", return_value=CASES["mixed"]()), mock.patch.object(Z, "load", return_value=self.z()):
            h = pocetna.page({}, now=NOW)[1]
            self.assertLess(h.index("bm bm-hr"), h.index("zk zk-hr"))
            self.assertLess(h.index("zk zk-hr"), h.index("Novčanici koji kupuju prije pumpe"))
            with mock.patch("time.time", return_value=NOW):
                for lang in ("en", "hr"):
                    self.assertNotIn("zk-l", MS.body_html(lang, {}, {}, None))
        self.assertEqual(MS._late({"status": {"zakljucak": {"stale": True}}, "fng": [1]}, {}, "hr"), [])

    def test_nothing_that_trades_reads_it(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for dp, dn, fn in os.walk(root):
            dn[:] = [x for x in dn if not x.startswith(".") and x != "node_modules"]
            if os.path.relpath(dp, root).split(os.sep)[0] in ("makrosit", "ui", "tests"):
                continue
            for f in fn:
                if f.endswith(".py"):
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotRegex(fh.read(), r"makrosit[. ]+(import )?(zakljucak|btcvrste)", f)


if __name__ == "__main__":
    unittest.main()
