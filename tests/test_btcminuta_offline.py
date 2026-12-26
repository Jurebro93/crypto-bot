"""23.12.: "Bitcoin in a minute" (makrosit/btcminuta.py, makrosit/btcpovijest.py, ui/btcminuta.py). No network."""
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import btcminuta as B, btcpovijest as P, collect as C  # noqa: E402
from ui import btcminuta as U, makrosit as MS, pocetna  # noqa: E402

H = 3600
NOW = 1_798_010_400 // H * H + 1500      # 25 minutes into an hour
N = 240
T0 = NOW // H * H - (N - 1) * H
MOVE = N - 12                             # the first hour of the move
HR = re.compile(r"[čćšžđČĆŠŽĐ]|\b(je|su|ili|nije|sada|cijena|kupnja|prodaja|skok|pad|dana|sati|nakon|podatak|oklade)\b", re.I)


def candles(sign=0, buy=0.5, after=0.5, hold=0.6, size=0.08):
    """Flat hours, then a 3-hour move of `size` with the takers' buying share `buy`, then `hold` of it kept."""
    out, px = [], 50000.0
    for i in range(N):
        o, b = px, 0.5
        if sign and MOVE <= i < MOVE + 3:
            px, b = 50000 * (1 + sign * size * (i - MOVE + 1) / 3), buy
        elif sign and i == MOVE + 3:
            px, b = 50000 * (1 + sign * size * hold), after
        elif not sign and i >= N - 24:
            b = buy
        out.append((T0 + i * H, o, max(o, px) * 1.0005, min(o, px) * 0.9995, px, 1000.0, 1000.0 * b))
    return out


def oi(chg=0.0, end=NOW):
    return {T0 + i * H: 100000 * (1 + (chg if i > MOVE else 0)) for i in range(N) if T0 + i * H <= end}


def liq(lo=0.0, sh=0.0, ex=("binance", "bybit", "okx"), quiet=None):
    """Every hour 3e5 on each side at each exchange; one hour of the move gets lo / sh at the first of `ex`.
    quiet: the exchanges not heard from the move on."""
    rows = {T0 + i * H: {x: (3e5, 3e5) for x in ex} for i in range(N)}
    seen = {h: set(ex) for h in rows}
    k = next(x for x in ex if x not in (quiet or ()))
    rows[T0 + (MOVE + 1) * H][k] = (lo or 3e5, sh or 3e5)
    for h in rows:
        if quiet and h >= T0 + MOVE * H:
            seen[h] -= set(quiet)
            for x in quiet:
                rows[h].pop(x)
    return {"h": rows, "seen": seen}


def path(steps, wick=.0002):
    """Candles from a flat 50,000 and then the given hourly changes: [(change, takers' buying share)]."""
    out, px = [], 50000.0
    for i in range(N):
        k = i - (N - len(steps))
        o, (c, b) = px, steps[k] if k >= 0 else (0, .5)
        px *= 1 + c
        out.append((T0 + i * H, o, max(o, px) * (1 + wick), min(o, px) * (1 - wick), px, 1000.0, 1000.0 * b))
    return out


def rep(K, **kw):
    a = dict(oi=oi(), liq=liq(), fund=0.0001, ma200=60000.0,
             prem=[(T0 + i * H + 900, -0.001) for i in range(N)])
    a.update(kw)
    return B.build(K, NOW, **a)


def words(d, lang, now=NOW):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", U.card(lang, d, now)))


CASES = {
    "spot": lambda: rep(candles(1, .62)), "leverage": lambda: rep(candles(1, .5), oi=oi(.06)),
    "squeeze": lambda: rep(candles(1, .5), liq=liq(sh=90e6), oi=oi(-.03)),
    "mixed": lambda: rep(candles(1, .62), liq=liq(sh=90e6)), "calm": lambda: rep(candles()),
    "unclear": lambda: rep(candles(1, .5)), "nodata": lambda: rep(candles(1, .62), oi={}, liq={}),
}


class Verdicts(unittest.TestCase):
    def test_rises(self):
        for kind, f in CASES.items():
            self.assertEqual(f()["kind"], kind)

    def test_falls_mirror(self):
        self.assertEqual(rep(candles(-1, .38))["kind"], "spot")
        self.assertEqual(rep(candles(-1, .5), oi=oi(.05))["kind"], "leverage")
        d = rep(candles(-1, .5), liq=liq(lo=90e6))
        self.assertEqual((d["kind"], d["mv"]["sign"]), ("squeeze", -1))
        self.assertIn("morali prodati", words(d, "hr"))
        # shorts closed in a FALL are not what pushed it
        self.assertNotEqual(rep(candles(-1, .5), liq=liq(sh=90e6))["kind"], "squeeze")

    def test_buying_kept(self):
        self.assertAlmostEqual(rep(candles(1, .62))["kept"], 1.0, 2)
        d = rep(candles(1, .62, after=.2))              # 720 bought in the move, 600 sold in the hour after
        self.assertLess(d["kept"], .3)
        self.assertIn("Nestala je", words(d, "hr"))
        self.assertAlmostEqual(d["mv"]["kept"], .6, 1)

    def test_price_rise_alone_is_no_new_bet(self):
        """Stored USD open interest that grew only with the price is flat in BTC."""
        con = C.connect(os.path.join(tempfile.mkdtemp(), "m.db"))
        from makrosit import likvkarta
        likvkarta.ensure(con)
        K = candles(1, .62)
        con.executemany("INSERT INTO lk_h (sym, hour, oi) VALUES ('BTC',?,?)", [(r[0], 100000 * r[1]) for r in K])
        x = B.read_oi(con, K, NOW)
        self.assertTrue(x and all(abs(v - 100000) < 1 for v in x.values()))
        con.close()

    def test_missing_is_said(self):
        d = rep(candles(1, .62), oi={}, ma200=None, prem=[])
        self.assertEqual((d["oi"], d["prem"], d["kind"]), (None, None, "spot"))
        for lang, a, b in (("hr", "Nema podatka", "Dio podataka nedostaje"), ("en", "No data", "Some of the data is missing")):
            w = words(d, lang)
            self.assertEqual(w.count(a), 2)
            self.assertIn(b, w)
        self.assertIsNone(rep(candles(1, .62), oi=oi(end=NOW - 5 * H))["oi"])       # late = missing
        self.assertIsNone(rep(candles(1, .62), liq={"h": {}, "seen": {}})["liq"])
        with self.assertRaises(ValueError):
            B.build(candles()[:-6], NOW)

    def test_coinbase_against_its_own_normal(self):
        d = rep(candles(1, .62))
        self.assertEqual(d["prem"], "same")                          # a steady minus is normal
        self.assertNotIn("Coinbase", words(d, "hr").split("Kako se ovo čita")[0])
        p = [(T0 + i * H + 900, -0.001 + (0.0006 if i >= MOVE else 0)) for i in range(N)]
        d = rep(candles(1, .62), prem=p)
        self.assertEqual(d["prem"], "up")
        self.assertIn("Coinbase", words(d, "hr").split("Kako se ovo čita")[0])


class Choice(unittest.TestCase):
    """23.12. review: which move is told, and over which hours it is judged."""

    def test_jump_then_slow_slide(self):
        d = rep(path([(.02, .62)] * 3 + [(-.005, .42)] * 31))
        self.assertEqual(d["mv"]["sign"], -1)
        self.assertLess(d["mv"]["pct"], -.10)                 # told from where the slide began
        self.assertIn("Bitcoin pao", words(d, "hr"))

    def test_crash_after_fall_and_rise(self):
        d = rep(path([(-.02, .4)] * 3 + [(0, .5)] * 27 + [(.02, .62)] * 3 + [(0, .5)] * 24 + [(-.027, .35)] * 3 + [(0, .5)] * 2))
        self.assertEqual((d["mv"]["sign"], d["mv"]["t0"]), (-1, T0 + (N - 5) * H))
        self.assertEqual((d["hist"], d["why"]), (None, "soon"))        # within 72 h of the first fall
        self.assertIn("drugi nagli pokret", words(d, "hr"))

    def test_small_step_back_does_not_hide_the_jump(self):
        d = rep(path([(.03, .62)] * 3 + [(0, .5)] * 10 + [(-.01, .45)] * 3 + [(0, .5)] * 3))
        self.assertEqual((d["mv"]["sign"], d["kind"]), (1, "spot"))

    def test_the_rest_of_an_old_move_is_no_new_move(self):
        ks = [rep(path([(.02, .62)] * 3 + [(0, .5)] * k))["kind"] for k in range(30, 45)]
        self.assertEqual(ks, sorted(ks, reverse=True))        # spot ... spot, calm ... calm

    def test_new_high_much_later_keeps_the_verdict(self):
        jump = [(.02, .62)] * 3
        a = rep(path(jump + [(0, .5)] * 6), liq=liq())
        q = liq()
        q["h"][T0 + (N - 21) * H]["binance"] = (3e5, 60e6)
        b = rep(path(jump + [(0, .5)] * 18 + [(.003, .5)]), liq=q)
        self.assertEqual((a["kind"], b["kind"]), ("spot", "mixed"))
        self.assertAlmostEqual(a["spot"]["btc"], b["spot"]["btc"], 3)
        self.assertEqual(b["mv"]["t1"], T0 + (N - 1) * H)     # the price line does tell the new high
        self.assertGreater(b["liq"]["times_short"], 10)
        self.assertAlmostEqual(b["kept"], 1.0, 2)
        self.assertIn("Je li kupnja ostala?", words(b, "hr"))

    def test_yesterdays_jump_leaves_the_card_after_a_day(self):
        """24.12. (vlasnik): the card must not hold the jump of the day before yesterday."""
        K = path([(.03, .62)] * 3 + [(0, .5)] * 27)
        d = rep(K)
        self.assertEqual((d["mv"], d["kind"], d["day"]["sign"]), (None, "calm", 0))
        self.assertNotIn("skočio jer", words(d, "hr"))
        jumped = [r for r in d["days"] if r["sign"]]
        self.assertEqual([(r["sign"], r["kind"]) for r in jumped], [(1, "spot")])    # it stays in the list of days
        self.assertIn("prava kupnja (spot)", words(d, "hr"))

    def test_a_slow_day_has_a_direction_and_a_reason(self):
        def day(c, b, **kw):
            return rep(path([(c / 26, b)] * 26), **kw)
        flat = {T0 + i * H: 100000 for i in range(N)}
        for c, b, kw, kind, say in (
                (.02, .56, {"oi": flat}, "spot", "porastao 1,9 % jer su ga ljudi stvarno kupovali"),
                (-.02, .44, {"oi": flat}, "spot", "pao 1,9 % jer su ga ljudi stvarno prodavali"),
                (.02, .5, {"oi": {t: 100000 * (1 + .04 * max(0, i - N + 26) / 26) for i, t in enumerate(flat)}}, "leverage", "novih oklada"),
                (-.02, .5, {"oi": {t: 100000 * (1 - .04 * max(0, i - N + 26) / 26) for i, t in enumerate(flat)}}, "closing", "zatvarale"),
                (.02, .5, {"oi": flat}, "unclear", "nijedan razlog se ne ističe"),
                (.02, .5, {"oi": {}, "liq": {}}, "nodata", "nemamo dovoljno podataka")):
            d = day(c, b, **kw)
            self.assertEqual((d["mv"], d["kind"], d["day"]["sign"]), (None, kind, 1 if c > 0 else -1), say)
            self.assertIn(say, words(d, "hr"))
            self.assertIn("last 24 hours Bitcoin " + ("rose" if c > 0 else "fell"), words(d, "en"))

    def test_forced_selling_of_a_whole_day(self):
        q = liq()
        for h in range(N - 20, N - 4):
            q["h"][T0 + h * H]["binance"] = (6e6, 3e5)
        d = rep(path([(-.02 / 26, .5)] * 26), liq=q, oi={T0 + i * H: 100000 for i in range(N)})
        self.assertEqual(d["kind"], "squeeze")
        self.assertIn("morali prodati", words(d, "hr"))
        self.assertIn("Prisilne prodaje", words(d, "hr"))

    def test_day_by_day(self):
        d = rep(candles(1, .62))
        self.assertEqual([r["part"] for r in d["days"]], [True] + [False] * B.DAYS)
        self.assertEqual([r["t"] for r in d["days"]], [NOW // B.D * B.D - k * B.D for k in range(B.DAYS + 1)])
        self.assertIn("Danas dosad", words(d, "hr"))
        self.assertIn("U zadnja 24 sata ukupno: +4,8 %", words(d, "hr"))
        self.assertNotIn("Danas dosad", words(d, "hr", NOW + 18 * H if (NOW + 18 * H) // B.D != NOW // B.D else NOW + B.D))
        up = [(0, .5)] * (24 + NOW // H % 24 + 1)              # yesterday: up 4 % and all the way back
        up[2], up[9] = (.04, .5), (1 / 1.04 - 1, .5)
        r = rep(path(up))["days"][1]
        self.assertEqual((r["sign"], r["kind"], r["turn"]), (0, "calm", 1))
        old = {k: v for k, v in d.items() if k != "days"}      # a report stored before 24.12.
        self.assertNotIn("Dan po dan", words(old, "hr"))

    def test_why_no_history(self):
        self.assertEqual(rep(path([(.03, .62)] * 2))["why"], "forming")
        self.assertIn("Pokret još traje", words(rep(path([(.03, .62)] * 2)), "hr"))
        self.assertEqual(rep(path([(.008, .6)] * 6))["why"], "slow")

    def test_open_bets_wait_for_the_reading_after_the_top(self):
        K = path([(.02, .62)] * 3)                             # the top is in the hour that still runs
        d = rep(K, oi={T0 + i * H: 100000 * (1.03 if i > N - 3 else 1) for i in range(N)}, liq={})
        self.assertIsNone(d["oi"]["move"])
        self.assertEqual(d["kind"], "spot")
        self.assertEqual(rep(path([(.02, .5)] * 3), liq={})["kind"], "nodata")


class Forced(unittest.TestCase):
    def test_much_on_both_sides_is_not_little(self):
        d = rep(candles(1, .5), liq=liq(lo=45e6, sh=80e6))
        self.assertEqual((d["liq"]["size"], d["liq"]["forced"], d["kind"]), ("much", False, "unclear"))
        self.assertIn("Puno, na obje strane", words(d, "hr"))
        self.assertNotIn("Malo je igrača", words(d, "hr"))

    def test_calm_day_judges_the_total(self):
        d = rep(candles(), liq=liq(lo=90e6, sh=90e6))
        self.assertEqual((d["kind"], d["liq"]["size"]), ("calm", "much"))
        self.assertIn("neobično mnogo oklada (barem", words(d, "hr"))
        self.assertIn("silom zatvorile malo", words(rep(candles(), liq=liq(ex=("binance",))), "hr").replace(
            "dio oklada (barem 15 mil. $), ne neobično mnogo", "malo"))

    def test_only_the_small_exchange_heard(self):
        off = ("binance", "bybit")
        d = rep(candles(1, .62), liq=liq(sh=2e6, quiet=off))
        self.assertIsNone(d["liq"])                             # a small sum there proves nothing
        self.assertIn("Dio podataka nedostaje", words(d, "hr"))
        d = rep(candles(1, .62), liq=liq(sh=40e6, quiet=off))
        self.assertTrue(d["liq"]["forced"] and d["liq"]["partial"])
        self.assertIn("Dio podataka nedostaje", words(d, "hr"))
        # compared only with what the same exchange usually shows: (40 + 0.6 M$) / 3 h against 0.3 M$ an hour
        self.assertAlmostEqual(d["liq"]["times_short"], 40.6e6 / 3 / 3e5, delta=12)
        self.assertFalse(rep(candles(1, .62), liq=liq(sh=40e6, quiet=("bybit",)))["liq"]["partial"])

    def test_read_from_the_database(self):
        con = C.connect(os.path.join(tempfile.mkdtemp(), "m.db"))
        self.addCleanup(con.close)
        h = NOW // H * H - 5 * H
        con.execute("INSERT INTO liq_h (hour, inst, long_usd, short_usd, n) VALUES (?,'BTC-USDT',1,2,1)", (h,))
        con.execute("INSERT INTO liq_x VALUES (?,'binance','BTC',3,4,1,1,'long')", (h,))
        con.execute("INSERT INTO liq_cov VALUES (?,'binance',3600)", (h,))
        con.execute("INSERT INTO liq_cov VALUES (?,'bybit',60)", (h,))
        C._store(con, "okx_liq", h + 60, {})
        x = B.read_liq(con, NOW)
        self.assertEqual(x["h"][h], {"okx": (1, 2), "binance": (3, 4)})
        self.assertEqual(x["seen"][h], {"okx", "binance"})


class LookAhead(unittest.TestCase):
    def test_future_rows_never_read(self):
        K = candles(1, .62)
        fut = [(K[-1][0] + (i + 1) * H, 1e6, 2e6, 1e3, 1e6, 1e6, 0.0) for i in range(5)]
        a = rep(K)
        b = rep(K + fut, oi={**oi(), NOW + H: 9e9}, prem=[(T0 + i * H + 900, -0.001) for i in range(N)] + [(NOW + 60, 5.0)])
        self.assertEqual(json.dumps(a), json.dumps(b))

    def test_event_known_only_from_the_hours_end(self):
        K = candles(1, .62)
        ev = P.find_events(K, 1)
        self.assertEqual(len(ev), 1)
        i = ev[0]
        self.assertEqual(P.find_events(K[:i], 1), [])
        self.assertEqual(P.find_events(K[:i + 1], 1), [i])
        mv = B.find_move(K[:i + 1], K[i][0] + 600)      # inside that hour: not yet an event
        self.assertIsNone(mv and mv["ev"])

    def test_history_uses_only_its_age(self):
        K = candles(1, .62) + [(T0 + (N + k) * H, 50000.0, 50001.0, 49999.0, 50000.0, 1.0, .5) for k in range(200)]
        i = P.find_events(K, 1)[0]
        x = P.after(K, i, 1, 0)
        K2 = [r if n <= i else (r[0], r[1], r[2] * 3, r[3], r[4], r[5], r[6]) for n, r in enumerate(K)]
        self.assertEqual(x["kept"], P.after(K2, i, 1, 0)["kept"])
        self.assertIsNone(P.after(K, len(K) - 100, 1, 0))         # its week is not over
        self.assertEqual([P.age_key(a) for a in (0, 2, 3, 10, 40)], [0, 0, 3, 9, 36])

    def test_committed_result(self):
        with open(P.OUT) as f:
            d = json.load(f)
        for k in ("made", "from", "definition", "usual"):
            self.assertTrue(d[k])
        for side in ("up", "down"):
            for x in d[side]["ages"].values():
                self.assertGreater(x["n"], 90)
                for t in x["thirds"]:
                    self.assertEqual(t["n"], t["ext"] + t["start"] + t["none"] + t["both"])


class Card(unittest.TestCase):
    def test_languages(self):
        for lang in ("en", "hr"):
            self.assertEqual(set(U.T["hr"]), set(U.T[lang]))
        ds = [f() for f in CASES.values()] + [
            rep(candles(-1, b), oi=o, liq=q, fund=f, ma200=m, prem=[]) for b, o, q, f, m in (
                (.38, oi(.06), liq(lo=9e7), .001, 1.0), (.46, oi(-.05), liq(), -.001, 9e9), (.6, {}, {}, None, None))]
        for d in ds:
            for now in (NOW, NOW + 4 * H, NOW + 13 * H):
                en, hr = words(d, "en", now), words(d, "hr", now)
                self.assertIsNone(HR.search(en), en)
                self.assertIn("Not financial advice", en)
                self.assertIn("Nije financijski savjet", hr)
                for w in (en, hr):
                    self.assertNotRegex(w, r"[{}]|None|\bnan\b")

    def test_stale(self):
        d = CASES["mixed"]()
        head = U.head_text(d, U.T["hr"], "hr", NOW)
        self.assertNotIn("kasne", words(d, "hr", NOW + 2 * H))
        late = words(d, "hr", NOW + 4 * H)
        self.assertIn("Podaci kasne", late)
        self.assertIn(head, late)
        old = words(d, "hr", NOW + 13 * H)
        self.assertNotIn(head, old)
        self.assertNotIn("Što bi moglo", old)

    def test_next(self):
        w = words(CASES["calm"](), "hr")
        self.assertIn("Smjer za običan dan ne znamo", w)
        self.assertNotIn("slučajeva", w)
        d = CASES["spot"]()
        self.assertRegex(words(d, "hr"), r"Nakon \d+ sličn\w+ skok\w+ .* u \d+ % slučajeva")
        d["hist"]["first"] = {"n": 7, "ext": 5, "start": 2, "none": 0, "both": 0}
        self.assertIn("Premalo sličnih slučajeva za postotak (samo 7)", words(d, "hr"))
        slow = rep(candles(1, .62, size=.04))
        self.assertIsNone(slow["hist"])
        self.assertIn("nije bio dovoljno nagao", words(slow, "hr"))

    def test_borrowed_bets_never_contradict_the_headline(self):
        o = {T0 + i * H: 100000 * (1 if i <= MOVE else 1.04 if i <= MOVE + 3 else .97) for i in range(N)}
        d = rep(candles(1, .5), oi=o)
        self.assertEqual(d["kind"], "leverage")
        w = words(d, "hr")
        self.assertIn("narasle su 4,0 %. Sada ih je 3,0 % manje nego prije skoka", w)
        self.assertEqual(U.signs(d, U.T["hr"], "hr")[1][0], "y")
        o = {T0 + i * H: 100000 * (1 if i <= MOVE + 3 else 1.06) for i in range(N)}
        d = rep(candles(1, .62), oi=o)
        self.assertEqual(d["kind"], "spot")
        self.assertIn("većina je došla nakon njega", words(d, "hr"))

    def test_even_and_opposite_buying(self):
        for sign, b, w in ((1, .515, "podjednake"), (-1, .485, "podjednake"), (1, .42, "više prodavali nego kupovali"),
                           (-1, .58, "više kupovali nego prodavali")):
            self.assertIn(w, words(rep(candles(sign, b)), "hr"))
        self.assertNotIn("nisu kupovali", words(rep(candles(1, .515)), "hr"))

    def test_late_never_says_now(self):
        for kind, f in CASES.items():
            for lang, bad in (("hr", r"\b[Ss]ada\b"), ("en", r"\b[Nn]ow\b")):
                h = U.card(lang, f(), NOW + 4 * H).split("<summary>" + U.T[lang]["how"])[0]
                self.assertNotRegex(re.sub(r"<[^>]+>", " ", h), bad, kind)
                self.assertRegex(words(f(), lang), bad)

    def test_headline_says_when_and_when_it_is_gone(self):
        d = CASES["spot"]()
        self.assertIn("navečer je Bitcoin skočio" if U._local(d["mv"]["t0"], "hr").hour >= 18 else "je Bitcoin skočio", words(d, "hr"))
        t = 1_798_056_000                                        # 2026-12-23 20:00 UTC = 21:00 in Zagreb
        self.assertEqual(U.daypart(t - 86400, t, U.T["hr"], "hr"), "Jučer navečer")
        self.assertEqual(U.daypart(t, t, U.T["en"], "en"), "This evening")
        self.assertEqual(U.daypart(t + 3 * H, t + 10 * H, U.T["en"], "en"), "Yesterday evening")
        self.assertEqual(U.daypart(t + 3 * H, t + 10 * H, U.T["hr"], "hr"), "Danas rano ujutro")
        self.assertIn("pa sve vratio", words(rep(candles(1, .62, hold=.01)), "hr"))
        self.assertIn("pa gotovo sve vratio", words(rep(candles(1, .62, hold=.1)), "hr"))
        self.assertIn("made it all back", words(rep(candles(-1, .38, hold=.01)), "en"))

    def test_end_of_the_move_is_never_ahead_of_the_data(self):
        d = rep(path([(.02, .62)] * 3))
        self.assertIn("do " + U.when(NOW, "hr", day=False), words(d, "hr").replace("  ", " "))
        d["mv"]["t0"], d["mv"]["t1"], d["ts"] = 1_798_066_800, 1_798_070_400, 1_798_080_000     # 23:00 UTC to 01:00
        self.assertRegex(words(d, "en"), r"From Dec 23, 23:00 UTC to Dec 24, 01:00 UTC")
        self.assertRegex(words(d, "hr"), r"Od 24\.12\. u 00:00 do 02:00")

    def test_folded_and_whole_dollars(self):
        h = U.card("hr", CASES["mixed"](), NOW)
        self.assertEqual(h.count("<li><details><summary>"), 5)
        self.assertNotIn("<details open", h)
        self.assertRegex(words(CASES["calm"](), "hr"), r"to je oko [\d.]+ \$")
        self.assertNotRegex(words(CASES["calm"](), "hr"), r"\d,00 \$")
        self.assertEqual([U.plural(n, "abc", "hr") for n in (1, 21, 11, 2, 34, 12, 105)], list("aacbbcc"))

    def test_calm_day_looks_calm(self):
        ys = [float(y) for y in re.findall(r"[\d.]+,([\d.]+)", re.search(r"points='([^']+)'", U.card(
            "hr", rep(path([(.004, .5), (-.004, .5)] * 12)), NOW))[1])]
        self.assertLess(max(ys) - min(ys), 10)

    def test_app_card_is_short_and_keeps_everything(self):
        """25.12.: in the app open are "spot or leverage?", the conclusion, one sentence and the chart; the rest of the card is
        behind "Više". The public card stays whole."""
        d = CASES["mixed"]()
        h = U.app_html(d, NOW, {"hr": "<i id=zk></i>", "en": "<i id=zk></i>"})
        for lang, more in (("hr", "Više"), ("en", "More")):
            part = h.split(f'<section class="bm bm-{lang}"')[1].split("</section>")[0]
            top, fold = part.split(f"<details class=bm-vise><summary>{more}</summary>")
            whole = U.card(lang, d, NOW)
            for x in ("<div class='bm-q", "<i id=zk>", "<p class=bm-v>", "bm-c"):
                self.assertIn(x, top)
            for x in ("<ul class=bm-s>", "<div class=bm-f>", f"<h3>{U.T[lang]['next']}</h3>", f"<p class=bm-mk>") + (
                    ("<ul class=bm-d>",) if d.get("days") else ()):
                self.assertNotIn(x, top)
                self.assertEqual(fold.count(x), whole.count(x), x)
            src, app = (U.esc(U.T[lang][k]).replace(" %", "\u00a0%") for k in ("src", "src_app"))
            self.assertIn(src, whole)
            self.assertNotIn(src, part)                                          # 26.12.: the app does not name the exchanges read
            self.assertTrue(src.endswith(app))
            self.assertEqual(sorted(re.findall(r"[^<>]+(?=<)", U.card(lang, d, NOW, kratko=True).replace(more, "", 1))),
                             sorted(re.findall(r"[^<>]+(?=<)", whole.replace(src, app))))   # else the same words, none lost
            self.assertNotIn("bm-vise", whole)
            self.assertNotIn("bm-vise", U.public_html(lang, d, NOW).split("<style>")[0])

    def test_nothing_without_a_report(self):
        self.assertEqual(U.card("hr", None), "")
        self.assertEqual(U.app_html({}), "")

    def test_on_pregled_first_and_on_macro(self):
        d = CASES["mixed"]()
        with mock.patch.object(B, "load", return_value=d):
            h = pocetna.page({}, now=NOW)[1]
            self.assertIn("bm bm-en", h)
            self.assertLess(h.index("bm bm-hr"), h.index("Novčanici koji kupuju prije pumpe"))
            for x in ("ms-cetiri", "pg-trio"):
                if x in h.split("</style>")[-1]:
                    self.assertLess(h.index("bm bm-hr"), h.rindex(x))
            with mock.patch("time.time", return_value=NOW):
                for lang, name in (("en", "Bitcoin in a minute"), ("hr", "Bitcoin u minuti")):
                    p = MS.body_html(lang, {}, {}, None)
                    self.assertIn("<section class=bm>", p)
                    self.assertIn("<h2 id=g-btc>" + name, p)      # ui/secnav makes its chip from the h2
                    self.assertIn(name, p)


class Collect(unittest.TestCase):
    def test_source_requests_and_storage(self):
        path = os.path.join(tempfile.mkdtemp(), "m.db")
        con = C.connect(path)
        self.addCleanup(con.close)
        urls = []

        def js(u, *a, **k):
            urls.append(u)
            if "interval=1d" in u:
                day = NOW // 86400
                return [[(day - 200 + i) * 86400000, 0, 0, 0, "100"] for i in range(201)]
            return [[r[0] * 1000, *map(str, r[1:6]), 0, 0, 0, str(r[6]), 0] for r in candles(1, .62)]
        with mock.patch.object(C, "_json", js):
            self.assertEqual(C.tick(con, NOW, only=["btcminuta"], log=None), {"btcminuta": "ok"})
            self.assertEqual(len(urls), 2)
            C.tick(con, NOW + 60, only=["btcminuta"], log=None)
        self.assertEqual(len(urls), 3)                     # the daily candles once a day
        d = B.load(path)
        self.assertEqual((d["ma200"], d["kind"], d["oi"], d["liq"]), (100.0, "nodata", None, None))
        with mock.patch.object(C, "_json", side_effect=OSError("x")):
            C.tick(con, NOW + H, only=["btcminuta"], log=None)
        self.assertEqual(B.load(path)["ts"], NOW + 60)     # a failed hour keeps the last report

    def test_nothing_that_trades_reads_it(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ok = {"makrosit", "ui", "tests"}
        for dp, dn, fn in os.walk(root):
            dn[:] = [x for x in dn if not x.startswith(".") and x != "node_modules"]
            top = os.path.relpath(dp, root).split(os.sep)[0]
            for f in fn:
                # 25.12.: the notification of a sudden move and the post drafts (with their fixture); they only read, never trade
                if (top, f) in {("upozorenja", "izvori.py"), ("objave", "cinjenice.py"), ("scripts", "seed_objave.py")}:
                    continue
                if f.endswith(".py") and top not in ok:
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotIn("btcminuta", fh.read(), f)


if __name__ == "__main__":
    unittest.main()
