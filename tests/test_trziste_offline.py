"""market/trziste.py (20.11.): the BTC day colour (point in time), Fear & Greed classes, the tagging of jumps and drops,
the per-state tables, the out-of-sample split, the page on an empty and a synthetic database, the one-time council
proposal and the MCP tool. No network, no wall clock (NOW is injected)."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from market import store, trziste as T  # noqa: E402
from tests import trziste_fixture as F  # noqa: E402

D = 86400


def _closes(vals, start=1_700_000_000 // D * D):
    return {start + i * D: v for i, v in enumerate(vals)}


class DayColour(unittest.TestCase):
    def test_rule(self):
        self.assertEqual(T.colour_rule(0.03, 101, 100), "zeleno")
        self.assertEqual(T.colour_rule(0.05, 99, 100), "zuto")        # up, but under its average
        self.assertEqual(T.colour_rule(-0.03, 99, 100), "crveno")
        self.assertEqual(T.colour_rule(-0.05, 101, 100), "zuto")      # down, but above its average
        self.assertEqual(T.colour_rule(0.01, 99, 100), "zuto")
        self.assertIsNone(T.colour_rule(None, 99, 100))

    def test_rising_flat_falling(self):
        up = T.colours(_closes([100 * 1.01 ** i for i in range(20)]))
        self.assertEqual(up[max(up)]["boja"], "zeleno")
        flat = T.colours(_closes([100] * 20))
        self.assertEqual(flat[max(flat)]["boja"], "zuto")
        down = T.colours(_closes([100 * 0.99 ** i for i in range(20)]))
        self.assertEqual(down[max(down)]["boja"], "crveno")
        self.assertIsNone(up[min(up)]["boja"])                       # no 10-day average yet

    def test_point_in_time_no_look_ahead(self):
        base = [100 * (1 + 0.02 * ((i % 9) - 4)) for i in range(60)]
        a = T.colours(_closes(base))
        changed = base[:40] + [v * 3 for v in base[40:]]               # the future changes wildly
        b = T.colours(_closes(changed))
        days = sorted(a)
        for d in days[:40]:
            self.assertEqual(a[d], b[d])
        self.assertNotEqual([a[d]["boja"] for d in days[40:]], [b[d]["boja"] for d in days[40:]])

    def test_state_at_uses_the_day_before(self):
        days = {0: {"boja": "crveno", "vol_trend": "pada", "fng": 20}, D: {"boja": "zeleno", "vol_trend": "raste",
                                                                          "fng": 60},
                2 * D: {"boja": "crveno", "vol_trend": "pada", "fng": 70}}
        s = T.state_at(days, 2 * D + 3600)                            # an entry early on day 2
        self.assertEqual(s["boja"], "zeleno")                          # day 1's colour: day 2 is not closed yet
        self.assertEqual(s["boja_prije"], "crveno")
        self.assertEqual(s["vol_trend"], "raste")
        self.assertEqual(s["fng"], 70)                                 # published at 00:00 of day 2
        self.assertEqual(s["fng_klasa"], "pohlepa")
        self.assertEqual(T.zajedno(s), "zeleno/bez_straha")


class FearGreed(unittest.TestCase):
    def test_classes_match_the_api(self):
        for v, lab in ((0, "Extreme Fear"), (25, "Extreme Fear"), (26, "Fear"), (46, "Fear"), (47, "Neutral"),
                       (54, "Neutral"), (55, "Greed"), (75, "Greed"), (76, "Extreme Greed"), (100, "Extreme Greed")):
            self.assertEqual(T.fng_class(v), T.FNG_API[lab], v)
        self.assertIsNone(T.fng_class(None))

    def test_vol_trend(self):
        vol = {i * D: (100 if i < 7 else 120) for i in range(14)}
        self.assertEqual(T.vol_trends(vol)[13 * D][1], "raste")
        vol = {i * D: (100 if i < 7 else 95) for i in range(14)}
        self.assertEqual(T.vol_trends(vol)[13 * D][1], "ravno")
        self.assertNotIn(12 * D, T.vol_trends(vol))                    # needs 14 days


class Tables(unittest.TestCase):
    def test_stats_cluster_by_token_day(self):
        rows = [{"token": "a", "ts": 5, "ret": 0.1}, {"token": "a", "ts": 50, "ret": 0.3},
                {"token": "b", "ts": 5, "ret": -0.1}, {"token": "a", "ts": D + 5, "ret": 0.0}]
        s = T.stats(rows)
        self.assertEqual((s["n"], s["k"]), (4, 3))
        # 25.12.: the mean is of the token-days (0.2, -0.1, 0.0), as the interval; it was per entry (0.075)
        self.assertAlmostEqual(s["mean"], 0.03333)
        self.assertEqual(s["dana"], 2)
        self.assertFalse(s["dovoljno"])
        self.assertEqual(T.stats([])["n"], 0)

    def test_mean_lies_in_its_own_interval(self):
        """25.12., the owner's screenshot: +0,8 % with an interval of -11,5 % to -2,3 %. One token bought many times on
        its best day must not pull the mean away from the token-days the interval is made of."""
        rows = [{"token": f"t{i}", "ts": i * D, "ret": -0.05 - 0.001 * (i % 3)} for i in range(40)]
        rows += [{"token": "hot", "ts": 5 * D + i, "ret": 0.5} for i in range(200)]
        s = T.stats(rows)
        self.assertTrue(s["lo"] <= s["mean"] <= s["hi"], s)
        self.assertLess(s["mean"], 0)
        self.assertEqual((s["n"], s["k"], s["dana"]), (240, 41, 40))

    def test_a_broken_price_does_not_make_the_result(self):
        good = [{"token": f"t{i}", "ts": (i % 50) * D, "ret": -0.05 if i % 3 else 0.04} for i in range(300)]
        bad = [dict(r) for r in good]
        bad[7]["ret"] = 9000.0                                         # one entry of +900 000 %
        a, b = T.stats(good), T.stats(bad)
        self.assertLess(abs(b["mean"] - a["mean"]), 0.011)
        self.assertLess(b["hi"], 0.02)
        self.assertEqual((a["odrezano"], b["odrezano"]), (0, 1))
        self.assertEqual((a["n"], a["k"]), (b["n"], b["k"]))           # nothing is dropped: what ready() counts stays
        self.assertEqual((T.ret_capped(-5), T.ret_capped(0.7), T.ret_capped(float("inf"))), (-1.0, 0.7, T.RET_CAP))

    def test_interval_knows_that_a_day_is_one_state(self):
        """40 tokens that rose together on 2 days are 2 observations of the market, not 80."""
        rows = [{"token": f"t{i}", "ts": d * D, "ret": 0.10 if d else -0.06} for i in range(40) for d in (0, 1)]
        s = T.stats(rows)
        self.assertLess(s["lo"], 0)
        self.assertGreater(s["hi"], 0.10)
        one = T.stats([r for r in rows if r["ts"]])
        self.assertEqual((one["lo"], one["hi"]), (None, None))         # one day has no interval

    def test_interval_knows_that_neighbouring_days_are_related(self):
        """Entries held for 5 days share Bitcoin's move with the days around them: the 90 % interval must hold the true
        average in most runs (with days taken as independent it did in about 55 %)."""
        import random
        rnd = random.Random(7)
        inside = 0
        for _ in range(300):
            btc = [rnd.gauss(0, 0.03) for _ in range(65)]
            s = T.stats([{"token": f"t{k}", "ts": d * D, "ret": 1.5 * sum(btc[d:d + 5]) + rnd.gauss(0, 0.08)}
                         for d in range(60) for k in range(5)])
            inside += s["lo"] <= 0 <= s["hi"]
        self.assertGreater(inside / 300, 0.78)

    def test_share_in_plus_is_of_token_days(self):
        rows = [{"token": f"t{i}", "ts": i * D, "ret": -0.05} for i in range(40)]
        rows += [{"token": "hot", "ts": 5 * D + i, "ret": 0.5} for i in range(200)]
        self.assertAlmostEqual(T.stats(rows)["hit"], 1 / 41, places=4)

    def test_proposal_agrees_with_the_sentences(self):
        """The conclusion comes from the same verdicts as the two sentences quoted before it."""
        base = T.oos(self._oos_rows(0.05, -0.05))
        res = {"ts": 0, "stat_v": T.STAT_V, "pravilo": {}}
        for verdict, word in (("isplati", "zasad podržano"), ("manji_gubitak", "nije podržano"), ("bolje", "nema dovoljno")):
            o = dict(base, filtri={f: dict(x, presuda=verdict) for f, x in base["filtri"].items()})
            res["pravilo"] = {k: {"svi": base["base"], "po_stanju": {"boja": {}, "fng_klasa": {}}, "oos": o}
                              for k in ("replay", "demo")}
            _t, interp, improve, ev = T.proposal(res, 0)
            self.assertTrue(ev["zakljucak"].startswith(word), ev["zakljucak"])
            self.assertIn(T.odgovor(res, "samo_zeleno"), interp)
            self.assertIn(ev["zakljucak"], interp)
            self.assertNotIn("po ulazu viši", improve)
            self.assertEqual(ev["statistika"], T.STAT_HR)

    def _oos_rows(self, green, other, late_green=None, days=90):
        """Three tokens a day, every second day green; late_green: the green return on the last third."""
        out = []
        for i in range(days):
            g = i % 2 == 0
            r = (late_green if late_green is not None and i >= days * 2 // 3 else green) if g else other
            out += [{"token": f"t{k}", "ts": i * D + 10, "ret": r + 0.002 * (k - 1),
                     "s": {"boja": "zeleno" if g else "crveno", "boja_prije": "zuto", "fng": 60}} for k in range(3)]
        return out

    def test_verdicts_and_sentences(self):
        v = lambda *a, **k: T.oos(self._oos_rows(*a, **k))["filtri"]["samo_zeleno"]["presuda"]  # noqa: E731
        self.assertEqual(v(0.05, -0.05), "isplati")
        self.assertEqual(v(-0.02, -0.05), "manji_gubitak")             # a smaller loss is still a loss
        self.assertEqual(v(0.0, -0.05), "bolje")                       # better, plus or loss not clear
        self.assertEqual(v(-0.08, -0.05), "losije")
        self.assertEqual(v(-0.05, -0.05), "nejasno")
        self.assertEqual(v(0.05, -0.05, days=45), "premalo")           # under 10 green days in the later part
        self.assertEqual(v(-0.08, -0.05, late_green=0.05), "nejasno")  # good only on the later days: not confirmed
        self.assertEqual(v(0.05, -0.05, late_green=-0.08), "losije")   # good only on the earlier days

        def ans(*verdicts):
            return T.odgovor({"stat_v": T.STAT_V, "pravilo": {str(i): {"oos": {"filtri": {"x": {"presuda": p}}}}
                                                              for i, p in enumerate(verdicts)}}, "x")
        for got, start in ((ans(), "Još ne znamo"), (ans("premalo", "premalo"), "Još ne znamo"),
                           (ans("isplati", "isplati", "nejasno"), "Dosad da"), (ans("isplati", "nejasno"), "Možda"),
                           (ans("bolje", "bolje"), "Možda"),
                           (ans(*["manji_gubitak"] * 4), "Ne: takve su kupnje gubile manje"),
                           (ans("isplati", "isplati", "manji_gubitak"), "Možda"), (ans("manji_gubitak", "losije"), "Nema jasnog"),
                           (ans("isplati", "isplati", "losije"), "Nema jasnog"),
                           (ans("losije", "premalo"), "Ne:"), (ans("nejasno"), "Ne vidimo razliku")):
            self.assertTrue(got.startswith(start), (got, start))

    def test_choice_reads_only_the_earlier_days(self):
        rows = self._oos_rows(0.05, -0.05)
        cut = T.split(rows)[2]
        a = T.oos(rows)
        b = T.oos([r if r["ts"] < cut else dict(r, ret=-r["ret"] * 50) for r in rows])   # the later days turn over
        self.assertEqual(a["odabran"], b["odabran"])
        for name in T.FILTERS:
            self.assertEqual(a["filtri"][name]["train"], b["filtri"][name]["train"])
        self.assertNotEqual(a["odabran_test"], b["odabran_test"])

    def test_tagging_and_rates(self):
        days = {0: {"boja": "zeleno", "fng_klasa": "pohlepa", "vol_trend": "raste"},
                D: {"boja": "crveno", "fng_klasa": "strah", "vol_trend": "pada"}}
        ev = T.tag([{"token": "a", "t0": D + 100, "kind": "skok", "size": 0.8, "tier": "2-15M"},
                    {"token": "b", "t0": 50, "kind": "pad", "size": 0.4, "tier": "15-200M"}], days)
        self.assertEqual((ev[0]["boja"], ev[0]["boja_prije"]), ("crveno", "zeleno"))
        self.assertEqual(ev[1]["day"], 0)
        tokens = {"a": {"mcap": 5e6, "closes": [(0, 1.0), (D, 1.0)]}, "b": {"mcap": 20e6, "closes": [(0, 1.0), (D, 1.0)]}}
        td = T.token_days(tokens, days, now=2 * D)
        self.assertEqual(td[("boja", "zeleno", "svi")], 2)
        self.assertEqual(td[("boja", "crveno", "2-15M")], 1)
        tab = {(r["stanje"], r["tier"]): r for r in T.event_tables(ev, td)["boja"]}
        self.assertEqual(tab[("crveno", "svi")]["skokova"], 1)
        self.assertEqual(tab[("crveno", "svi")]["skok_na_100"], 50.0)
        self.assertEqual(tab[("zeleno", "15-200M")]["padova"], 1)
        self.assertEqual(tab[("zeleno", "15-200M")]["pad_med"], 0.4)

    def test_drops_mirror_rule(self):
        cl = [(i * D, 1.0) for i in range(10)] + [(10 * D, 0.6)] + [(i * D, 0.6) for i in range(11, 15)]
        ev = T.derive({"m": {"symbol": "M", "mcap": 10e6, "closes": cl}}, now=15 * D, drops=True)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["kind"], "pad")
        self.assertAlmostEqual(ev[0]["size"], 0.4, places=3)
        self.assertEqual(ev[0]["tier"], "15-200M")                     # 10M now x 1.0 / 0.6 at the start
        small = T.derive({"m": {"symbol": "M", "mcap": 10_000, "closes": cl}}, now=15 * D, drops=True)
        self.assertEqual(small, [])                                    # under 30k: not analysed

    def test_out_of_sample_split(self):
        rows = []
        for i in range(30):
            good = i % 2 == 0
            for k in range(3):
                rows.append({"token": f"t{k}", "ts": i * D + 10, "ret": 0.05 if good else -0.05,
                             "s": {"boja": "zeleno" if good else "crveno", "boja_prije": "zuto", "fng": 60}})
        tr, te, cut = T.split(rows)
        self.assertEqual(cut, 20 * D)
        self.assertTrue(all(r["ts"] < cut for r in tr) and all(r["ts"] >= cut for r in te))
        o = T.oos(rows)
        self.assertEqual(o["odabran"], "samo_zeleno")                  # chosen on the train days
        self.assertEqual(o["filtri"]["samo_zeleno"]["maknuto"], 15)    # the 5 red test days x 3 tokens
        self.assertAlmostEqual(o["odabran_test"]["mean"], 0.05)
        self.assertGreater(o["razlika"], 0)
        # a filter that only looks good on the test days is never picked
        rows2 = [dict(r, ret=(-0.05 if r["s"]["boja"] == "zeleno" else 0.05) if r["ts"] < cut else r["ret"]) for r in rows]
        self.assertNotEqual(T.oos(rows2)["odabran"], "samo_zeleno")


class Run(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.p, self.btc = F.build(self.dir)
        self.logs = []

    def run_once(self, **kw):
        return T.run(F.NOW, self.p, F.fetch_for(self.btc), log=self.logs.append, council=False, **kw)

    def test_full_pass_and_backfill_once(self):
        calls = []
        f = F.fetch_for(self.btc)
        f["btc"] = lambda days, g=f["btc"]: calls.append(days) or g(days)
        res = T.run(F.NOW, self.p, f, log=self.logs.append, council=False)
        self.assertEqual(calls, [T.KEEP_D])                            # the backfill: 400 days of closes
        self.assertGreaterEqual(res["dani"], 200)
        self.assertEqual(res["tokena_sa_svijecama"], 30)
        self.assertEqual(res["preskoceno"]["ispod_30k"], 1)
        self.assertEqual(res["preskoceno"]["bez_svijeca"], 1)
        self.assertEqual(res["skokova"], 90)                           # every stored tiered jump
        self.assertGreaterEqual(res["padova"], 1)
        self.assertTrue(res["slijede"]["dovoljno"])
        self.assertGreater(res["slijede"]["protiv"], 0)                # the tokens that move on their own
        self.assertEqual(res["pravilo"]["demo"]["svi"]["n"], 24)       # the nauceno rows are not the day rule
        self.assertEqual(res["pravilo"]["novcanici"]["svi"]["n"], 29)  # the 20k entry is not analysed
        self.assertEqual(res["pravilo"]["sjena"]["svi"]["n"], 150)     # profile "pravilo" only
        self.assertEqual(res["pravilo"]["replay"]["oos"]["odabran"], "samo_zeleno")
        line = [x for x in self.logs if x.startswith(T.PREFIX)]
        self.assertEqual(len(line), 1)
        self.assertIn("mrežnih poziva 1", line[0])
        con = sqlite3.connect(self.p["market"])
        self.assertGreater(con.execute("SELECT COUNT(*) FROM trziste_4h").fetchone()[0], 100)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM trziste_tok").fetchone()[0], 30)
        self.assertIsNotNone(T.kv_get(con, "backfill"))
        con.close()
        calls.clear()
        T.run(F.NOW + 6 * 3600, self.p, f, log=self.logs.append, council=False)
        self.assertEqual(calls, [15])                                  # a normal run: the last 15 closes only

    def test_empty_databases_never_raise(self):
        d = tempfile.mkdtemp()
        p = {k: os.path.join(d, f"{k}.db") for k in ("market", "midcap", "veliki", "insajderi", "league")}
        res = T.run(F.NOW, p, {"btc": lambda days: [], "fng": lambda n: [], "slug": lambda s: []},
                    log=self.logs.append, council=False)
        self.assertEqual(res["tokena_sa_svijecama"], 0)
        self.assertFalse(T.ready(res))
        a = T.answers(res)
        self.assertEqual(a["slijede"].split(" (")[0], "Nedovoljno podataka")
        self.assertEqual(a["pravilo"], "Nedovoljno podataka.")

    def test_page_empty_and_synthetic(self):
        # 14.12. (val 2, spoji-trziste): the analysis is U.analiza (it was U.page); U.page is the page "Tržište" with
        # the market's state first and the analysis as its closed last block (U.blok)
        from ui import trziste as U
        with mock.patch.object(store, "DB", os.path.join(self.dir, "nema.db")):
            t, body = U.analiza({}, now=F.NOW)
        self.assertEqual(t, "Tržište i tokeni")
        self.assertIn("Još nema izračuna", body)
        self.run_once()
        with mock.patch.object(store, "DB", self.p["market"]), mock.patch.object(T, "paths", lambda: self.p):
            for d in ("30", "90", "180", "nešto"):
                t, body = U.analiza({"d": d}, now=F.NOW)
                for s in ("Prate li tokeni tržište?", "Kad se događaju skokovi, a kad padovi?",
                          # 25.12. (vlasnik: "jako nejasno"): was "Bi li mirovanje u strahu i kupnja kad BTC krene gore ..."
                          "Isplati li se čekati bolji trenutak?", "tz-fig",
                          "Izvor: alternative.me", "<details class=zk-b>", "<p class=zk1>"):
                    self.assertIn(s, body, (d, s))
                # 25.12. (vlasnik: zaključak prvo): "umjetno održavana cijena" was never measured, so the page does not say it
                for s in ("umjetno održavana", "manipulacija", "orelacij", "medijan", "beta"):
                    self.assertNotIn(s, body, (d, s))
                self.assertNotIn("—", body)                                  # no em dashes
            self.assertIn("korak: 4 sata", U.analiza({"d": "30"}, now=F.NOW)[1])
            self.assertIn("korak: 1 dan", U.analiza({"d": "180"}, now=F.NOW)[1])
            tok = U.token_html("Tok03" + "x" * 38, now=F.NOW)
            self.assertIn("Tržište i ovaj token", tok)
            self.assertIn("cijena tokena", tok)
            # opens the analysis; 25.12.: a basic user cannot open it, so he is not shown the link
            self.assertIn('<p class="mut r-pri"><a href="/trziste?d=90#trziste-tokeni">Tržište i tokeni</a>', tok)
            self.assertEqual(U.token_html("nepoznat", now=F.NOW), "")

    def test_rule_block_is_plain(self):
        """25.12.: two questions with a sentence each, at most four columns, the rest closed; English without a call."""
        import contextvars
        import re
        from ui import i18n, trziste as U
        h = U._rule_html(self.run_once(), F.NOW)
        open_, closed = h.split("<details class=zk-b>", 1)
        for q, _da, _ne in U.PITANJA_HR.values():
            self.assertIn(f"<h3>{q}</h3>", open_)
        for word in ("Token-dan", "Interval", "BTC", "n=", "F&amp;G", "nepoznato"):
            self.assertNotIn(word, h)
        self.assertNotIn("<table", open_)                              # 25.12. (vlasnik): the sentence, every number closed
        self.assertNotRegex(closed, r">\+\d+ %</td></tr>")             # a share is not a gain: no plus sign
        self.assertEqual(h.count("<details"), h.count("</details>"))
        missing = []

        def english():
            i18n.LANG.set("en")
            with mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
                return i18n.translate(h)
        en = contextvars.copy_context().run(english)
        self.assertEqual(missing, [])
        self.assertIn("Is it worth buying only when Bitcoin rises?", en)
        text = i18n.figures(en)
        self.assertRegex(text, r"\d\.\d% to ")
        self.assertNotRegex(text, r"\d,\d+[\u00a0 ]?%")                # no Croatian decimal comma left
        for code, hr in T.ISHOD_HR.items():                            # every sentence and verdict has its English
            self.assertIsNotNone(i18n._find(hr.format(k=2, n=4))[2], code)
        for hr in U.PRESUDA_HR.values():
            self.assertIsNotNone(i18n._find(hr)[2], hr)

    def test_a_result_of_the_old_statistic_is_not_shown(self):
        from ui import trziste as U
        res = dict(self.run_once())
        del res["stat_v"]
        h = U._rule_html(res, F.NOW)
        self.assertIn(U.RULE_STARO, h)
        self.assertNotIn("%", h)
        self.assertEqual(T.pravilo(res), {})
        with mock.patch.object(T, "latest", lambda path=None: res):
            self.assertEqual(T.critic_summary()["filtri_oos"], {})
            self.assertEqual(T.mcp({}, self.p["market"])["ulazi"], {})

    def test_nothing_that_trades_reads_it(self):
        """Every module that names market/trziste.py: pages, the read-only tool, the critic's data, the job itself and
        the correlations' volume history. A new reader (a trade, a demo, a switch) must be looked at first."""
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        rx = re.compile(r"from market import [^\n]*\btrziste\b|import market\.trziste|market\.trziste import|trziste_kv")
        found = set()
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("tests", "node_modules")]
            for f in files:
                if f.endswith(".py"):
                    with open(os.path.join(d, f), encoding="utf-8") as fh:
                        if rx.search(fh.read()):
                            found.add(os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/"))
        self.assertEqual(found, {"market/trziste.py", "ui/trziste.py", "ui/mcpapi.py", "critic/data.py", "run_market.py",
                                 "makrosit/korelacije.py"})

    def test_analysis_view_and_page(self):
        """14.12.: /trziste = the state card, then the friends' analysis as a closed last block. 25.12. (navigacija): the
        analysis is the view ?v=analiza, one element with class pri-only (run_ui cuts it out by its class for lower
        roles), and Sada ends with one pri-only line to it."""
        from ui import makrosit, trziste as U, trzisteapp, vijestistr
        self.run_once()
        opening = '<section class="pri-only r-pri" id="trziste-tokeni">'
        with mock.patch.object(store, "DB", self.p["market"]), mock.patch.object(T, "paths", lambda: self.p):
            t, page = U.page({"v": "analiza"}, now=F.NOW)
            self.assertEqual(t, "Tržište i tokeni")
            self.assertEqual(page, opening + U.analiza({}, now=F.NOW)[1] + "</section>")   # the analysis, whole and alone
            self.assertEqual(page.count("<section"), page.count("</section>"))              # balanced: the strip needs it
            self.assertEqual(page.count("<h1"), 1)
            self.assertEqual(U.page({"d": "90"}, now=F.NOW)[1], page)                      # the old address
            opened = U.page({"d": "30"}, now=F.NOW)[1]
            for r in U.RANGES:
                self.assertIn(f'<a href="/trziste?d={r}#crta"', opened)       # 25.12.: the chart is under the sentences
            self.assertIn('<a href="/trziste?d=30#crta" class=on>30 dana</a>', opened)
            with mock.patch.object(makrosit, "app_block", lambda izmedju=None: "<div class=ms>KARTICA</div>"):
                t, sada = U.page({}, now=F.NOW)
                # 25.12. (vlasnik): the page is "Kripto tržište" with one sentence under the title (ui/vijestistr.py)
                self.assertEqual(t, "Kripto tržište")
                self.assertEqual(sada, "<h1>Kripto tržište</h1>" + vijestistr.lead_html() + "<div class=ms>KARTICA</div>"
                                 + trzisteapp.css_sada() + U.NA_ANALIZU)
            note = "<h1>Kripto tržište</h1><div class=empty>Podaci o tržištu se još skupljaju.</div>" + U.NA_ANALIZU
            with mock.patch.object(makrosit, "app_block", lambda izmedju=None: ""):
                self.assertEqual(U.page({}, now=F.NOW)[1], note)
            with mock.patch.object(makrosit, "app_block", side_effect=RuntimeError("x")), \
                    mock.patch("builtins.print") as log:
                self.assertEqual(U.page({}, now=F.NOW)[1], note)              # the card never takes the page down
                self.assertEqual(log.call_count, 1)
            with mock.patch.object(U, "analiza", side_effect=RuntimeError("x")), mock.patch("builtins.print") as log:
                self.assertEqual(U.page({"v": "analiza"}, now=F.NOW)[1], "<div class=empty>Podaci o tržištu se još skupljaju.</div>")
                self.assertEqual(log.call_count, 1)
        # the rule text with its percentages stays inside the analysis (15.16)
        self.assertEqual(page.count(T.RULE_HR[:40]), 1)
        self.assertNotIn(T.RULE_HR[:40], sada)

    def test_route_menu_and_help(self):
        import run_ui
        from ui import glossary, html
        with mock.patch.object(store, "DB", os.path.join(self.dir, "nema.db")):
            t, body = run_ui.route("/trziste", {})
        self.assertEqual(t, "Kripto tržište")          # 14.12. (val 2, spoji-trziste): it was "Tržište i tokeni"
        self.assertTrue(body.startswith("<h1>Kripto tržište</h1>"))
        self.assertIn("Tržište i tokeni", body)
        self.assertIn("/trziste", {p["href"] for _s, items in html.SECTIONS for p in items})
        self.assertIn("/trziste", html.INTRO)
        self.assertIsNotNone(glossary.page_key("/trziste"))
        from ui import tokens
        # 21.12. (val 2, integration): the link under the token list opens the block, as the token page's link does
        self.assertIn('href="/trziste?d=90#trziste-tokeni"', tokens.TRZISTE_LINK)

    def test_mcp_tool(self):
        from ui import mcpapi
        tools = {t["name"]: t for t in mcpapi.TOOLS}
        self.assertTrue(tools["get_market_regime"]["annotations"]["readOnlyHint"])
        with mock.patch.object(store, "DB", os.path.join(self.dir, "nema.db")):
            d, err = mcpapi._tool("get_market_regime", {})
        self.assertTrue(err)
        self.run_once()
        with mock.patch.object(store, "DB", self.p["market"]):
            d, err = mcpapi._tool("get_market_regime", {"token": "Tok00" + "x" * 38})
        self.assertFalse(err)
        self.assertIn("zelen", d["pravilo_boje"])
        self.assertEqual(d["token"]["token"], "Tok00" + "x" * 38)
        self.assertIn("boja", d["dogadaji"])
        self.assertIn("replay", d["ulazi"])
        self.assertIn("ne tvrdnja", d["napomena"])
        with mock.patch.object(store, "DB", self.p["market"]):
            c = T.critic_summary()
        self.assertIn("filtri_oos", c)
        json.dumps(d, ensure_ascii=False)

    def test_council_once(self):
        from trade import settings
        from vijece import store as vstore
        con = vstore.connect(os.path.join(self.dir, "trade.db"))
        sub = []

        def fake_submit(con_, kid, title, interp, improve, ev, pc):
            sub.append((kid, title, interp, improve, ev, pc))
            return {"id": len(sub)}
        with mock.patch("ui.assistnotes.submit_suggestion", fake_submit):
            empty = {"ts": F.NOW, "skokova": 0, "pravilo": {}}
            self.assertIsNone(T.council_once(empty, F.NOW, con, log=self.logs.append))   # nothing to say yet
            self.assertEqual(sub, [])
            self.assertIsNone(settings.raw(con).get(T.ONCE_KEY))
            res = self.run_once()
            self.assertTrue(T.ready(res))
            self.assertEqual(T.council_once(res, F.NOW, con, log=self.logs.append), 1)
            self.assertIsNone(T.council_once(res, F.NOW + D, con, log=self.logs.append))  # once
        self.assertEqual(len(sub), 1)
        kid, title, interp, improve, ev, pc = sub[0]
        self.assertEqual(kid, vstore.CLAUDE_KID)
        self.assertIn("Režim tržišta", title)
        self.assertIsNone(pc)                                         # no setting is changed: a shadow first
        self.assertIn("SAMO sjena", improve)
        self.assertEqual(ev["predlozena_promjena"]["vrsta"], "samo_sjena")
        self.assertIn("replay", ev["skupovi"])
        self.assertTrue(settings.raw(con).get(T.ONCE_KEY))
        con.close()

    def test_council_real_submit_stores_one_note(self):
        from vijece import store as vstore
        con = vstore.connect(os.path.join(self.dir, "trade2.db"))
        res = self.run_once()
        nid = T.council_once(res, F.NOW, con, log=self.logs.append)
        self.assertIsNotNone(nid)
        n = con.execute("SELECT COUNT(*) FROM assistant_notes WHERE kind='suggestion'").fetchone()[0]
        self.assertEqual(n, 1)
        con.close()


class ReplayTrades(unittest.TestCase):
    def test_run_keeps_the_base_trades_apart(self):
        from veliki import midcap, replay
        d = tempfile.mkdtemp()
        path = os.path.join(d, "midcap.db")
        con = midcap.connect(path)
        con.close()
        res = {"tokens": 3, "_trades": [["m", 100, 0.01]]}
        with mock.patch.object(replay, "compute", lambda *a, **k: dict(res)), \
                mock.patch.object(replay, "line", lambda r: "x"):
            out = replay.run(now=F.NOW, log=lambda s: None, path=path, btc=[])
        self.assertNotIn("_trades", out)
        con = midcap.ro(path)
        self.assertEqual(midcap.kv_get(con, replay.KV_TRADES)["trades"], [["m", 100, 0.01]])
        self.assertNotIn("_trades", midcap.kv_get(con, replay.KV))
        con.close()


if __name__ == "__main__":
    unittest.main()
