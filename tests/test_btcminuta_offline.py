"""23.12.: "Bitcoin in a minute" (makrosit/btcminuta.py, ui/btcminuta.py). 28.12.: from one exchange that lets us show it; the card says what the
bets with borrowed money did, no longer whether ordinary buying carried the move. No network."""
import json
import os
import random
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import btcminuta as B, collect as C, hltok, oklade as O  # noqa: E402
from ui import btcminuta as U, makrosit as MS, pocetna  # noqa: E402

H, D = 3600, 86400
NOW = 1_798_010_400 // H * H + 1500      # 25 minutes into an hour
N = 240
T0 = NOW // H * H - (N - 1) * H
MOVE = N - 12                             # the first hour of the move
HR = re.compile(r"[čćšžđČĆŠŽĐ]|\b(je|su|ili|nije|sada|cijena|kupnja|prodaja|skok|pad|dana|sati|nakon|podatak|oklade)\b", re.I)


def candles(sign=0, hold=0.6, size=0.08):
    """Flat hours, then a 3-hour move of `size`, then `hold` of it kept."""
    out, px = [], 50000.0
    for i in range(N):
        o = px
        if sign and MOVE <= i < MOVE + 3:
            px = 50000 * (1 + sign * size * (i - MOVE + 1) / 3)
        elif sign and i == MOVE + 3:
            px = 50000 * (1 + sign * size * hold)
        out.append((T0 + i * H, o, max(o, px) * 1.0005, min(o, px) * 0.9995, px, 1000.0))
    return out


def path(steps, wick=.0002):
    """Candles from a flat 50,000 and then the given hourly changes."""
    out, px = [], 50000.0
    for i in range(N):
        k = i - (N - len(steps))
        o = px
        px *= 1 + (steps[k] if k >= 0 else 0)
        out.append((T0 + i * H, o, max(o, px) * (1 + wick), min(o, px) * (1 - wick), px, 1000.0))
    return out


def oi(chg=0.0, end=NOW, days=31, after=None, wild=0.0):
    """A month of hourly readings, 25 minutes past the hour: flat (wild: up and down by at most this much), then `chg` over the three hours of the move (after: from then on)."""
    out, r = {}, random.Random(7)
    for t in range(NOW - days * D, end + 1, H):
        k = (t - (T0 + MOVE * H)) / (3 * H)
        out[t] = 50000 * (1 + (after if after is not None and k > 1.2 else chg * max(0, min(1, k))) + (r.uniform(-wild, wild) if k < -.5 else 0))
    return out


def rep(K, **kw):
    a = dict(pts=oi(), fund=0.0001, ma200=60000.0, since=NOW - 24 * D)
    a.update(kw)
    return {**B.build(K, NOW, **a), "_iz": ["hyperliquid"]}          # as src_btcminuta stores it: without it the switch takes the row for an old one of Binance


def words(d, lang, now=NOW):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", U.card(lang, d, now)))


CASES = {
    "leverage": lambda: rep(candles(1), pts=oi(.03)), "closing": lambda: rep(candles(1), pts=oi(-.04)),
    "flat": lambda: rep(candles(1)), "usual": lambda: rep(candles(1), pts=oi(.03, wild=.03)), "calm": lambda: rep(candles()), "nodata": lambda: rep(candles(1), pts={}),
}


class Verdicts(unittest.TestCase):
    def test_what_the_bets_did(self):
        for kind, f in CASES.items():
            self.assertEqual(f()["kind"], kind)
        for sign in (1, -1):
            for chg, kind in ((.03, "leverage"), (-.04, "closing"), (.002, "flat")):
                d = rep(candles(sign), pts=oi(chg))
                self.assertEqual((d["kind"], d["mv"]["sign"]), (kind, sign))
                self.assertAlmostEqual(d["bets"]["chg"], chg, 3)

    def test_only_a_move_of_the_counted_kind_is_compared_with_the_past(self):
        """28.12. (check): the card tells a move from extreme to extreme, the past was counted on closes of 4 h candles. "After 67 similar jumps" stood in half of the hours beside a
        move that was none of them, also beside one that was already gone."""
        d = rep(candles(1))
        self.assertIsNone(d["why"])
        self.assertIn("sličnih skokova", words(d, "hr"))
        d = rep(path([.013] * 3 + [-.011] * 3 + [0] * 8))                                 # up 3.9 % and nearly all of it back within six hours
        self.assertEqual((d["mv"]["sign"], d["why"], d["hist"]), (1, "small", None))
        self.assertIsNone(B.past(d))                                                      # nor in a draft for X (objave/cinjenice.py)
        for lang, da, ne in (("hr", "Ovaj skok ne uspoređujemo s prijašnjima", "sličnih"), ("en", "We do not compare this jump with past ones", "similar jumps")):
            t = words(d, lang).split(U.T[lang]["how"])[0]
            self.assertIn(da, t)
            self.assertNotIn(ne, t)
        self.assertEqual(rep(path([.0175, .0175]))["why"], "forming")                     # still going on, its 4 h candle is not over
        self.assertEqual(rep(path([.013] * 3 + [0] * 30 + [.013] * 3 + [0] * 6))["why"], "soon")       # the second one within three days was not counted either
        for w in ("forming", "soon", "small"):
            for lang in ("hr", "en"):
                for i, s in enumerate((1, -1)):
                    self.assertIn(U.T[lang]["why"][w][i], words({**d, "why": w, "hist": None, "mv": {**d["mv"], "sign": s}}, lang).replace("\u00a0", " "))

    def test_a_large_move_that_held_is_never_called_small(self):
        """28.12.: in 161 of 637 hours with the reason "small" the move still stood 3 % or more from its start: it took longer than half a day or only made up for a fall. "It was
        smaller or came back" stood there beside "+9.9 %, about 90 % of it is still there"."""
        slow = rep(path([-.0075] * 2 + [.0035] * 10 + [0] * 4))
        self.assertEqual((slow["mv"]["sign"], slow["why"]), (1, "small"))
        self.assertGreater(slow["mv"]["pct"] * slow["mv"]["kept"], .03)
        for lang, da, ne in (("hr", "barem 3 % viša nego pola dana prije, a ovaj po tome nije među njima", r"bio je manji|do toga nije došao|prebrzo"),
                             ("en", "at least 3% higher than half a day before, and by that measure this one is not among them", r"smaller|did not get there|too soon")):
            t = words(slow, lang).replace("\u00a0", " ")
            self.assertIn(da, t)
            self.assertNotRegex(t, ne)                                                    # in 22 of the 637 hours the price did stand 3 % from that of twelve hours before

    def test_a_rise_that_went_on_after_half_a_day_is_judged_to_its_top(self):
        """A crash, a first bounce, and the real rise ten hours later: the card tells it as one move, so the candle that makes it one of the counted ones may be the later one."""
        K = path([-.0305] * 2 + [.03, .01] + [-.004] * 3 + [0] * 7 + [.025] * 2 + [0] * 4)
        mv = {"sign": 1, "s": N - 18, "w": N - 17, "e": N - 5}
        self.assertIsNone(B.counted(K, NOW, mv, K[-1][4]))
        self.assertEqual(B.counted(K, NOW, {**mv, "e": mv["w"]}, K[-1][4]), "small")

    def test_the_bets_are_counted_over_the_whole_move_that_is_told(self):
        """28.12.: the price line told a rise of twenty hours, and the bets beside it were counted over its first two."""
        d = rep(path([.02, .012] + [-.001, .0012] * 8 + [.004, .0]), pts=(q := oi()))
        t0, t1 = d["mv"]["t0"], d["mv"]["t1"] + H
        self.assertGreater(t1 - t0, 12 * H)                                               # its top came after the first half day
        end = max(q)
        grow = {t: v * (1 + .05 * max(0, min(1, (t - t0) / (end - t0)))) for t, v in q.items()}
        d = rep(path([.02, .012] + [-.001, .0012] * 8 + [.004, .0]), pts=grow)
        self.assertEqual(d["kind"], "leverage")
        self.assertGreater(d["bets"]["chg"], .04)
        asked = []
        rep(path([.02, .012] + [-.001, .0012] * 8 + [.004, .0]), who=lambda a, b: asked.append((a, b)))
        self.assertEqual(asked, [(t0, min(t1, NOW) // H * H)])

    def test_a_number_nobody_confirms_waits_unless_the_price_ran(self):
        """28.12. (check): the newest reading halved for an hour. While the price stands that is a broken number; in the hour of a crash it is the news."""
        q = oi()
        half = {**q, NOW: q[NOW] * .5}
        d = rep(path([.02 / 26] * 26), pts=half)
        self.assertEqual((d["kind"], d["bets"]["now"], d["days"][0]["kind"]), ("flat", 0, "flat" if d["days"][0]["sign"] else "calm"))
        d = rep(path([0] * 20 + [-.05]), pts=half)
        self.assertEqual((d["mv"]["sign"], d["kind"], round(d["bets"]["chg"], 2)), (-1, "closing", -.5))
        d = rep(path([.02 / 26] * 26), pts={**half, NOW - H: q[NOW] * .5})               # the reading before it says the same: then the bets are gone
        self.assertEqual(d["kind"], "closing")

    def test_ordinary_buying_is_never_claimed(self):
        """28.12.: what one exchange offers for it named a side as often on calm days as in real moves."""
        for f in (*CASES.values(), lambda: rep(candles(-1), pts=oi(.03)), lambda: rep(path([.02 / 26] * 26))):
            for lang, bad in (("hr", r"stvarno kup|stvarno prod|prava kupnja \(|vukla ga je obična|guran?la ga je"), ("en", r"really bought|really sold|real buying \(spot\)|pulled by")):
                h = U.card(lang, f(), NOW).split("<summary>" + U.T[lang]["how"])[0]
                self.assertNotRegex(re.sub(r"<[^>]+>", " ", h), bad)
        self.assertIn("obična kupnja ili prodaja (spot), iz toga se ne vidi", words(CASES["flat"](), "hr"))
        self.assertIn("ordinary buying or selling (spot) pushed the price does not show", words(CASES["leverage"](), "en"))

    def test_how_far_the_reading_reaches_is_said(self):
        self.assertIn("na jednoj velikoj burzi, ne na cijelom tržištu", words(CASES["leverage"](), "hr"))
        d = rep(candles(1), pts=oi(.03), scope="all")
        self.assertIn("na svim velikim burzama zajedno", words(d, "hr"))
        self.assertIn("CoinGecko", words(d, "hr"))
        self.assertNotIn("CoinGecko", words(CASES["leverage"](), "hr"))
        self.assertNotIn("jednoj velikoj burzi", words(CASES["nodata"](), "hr"))

    def test_the_licence_credit_stands_once_and_only_when_it_is_due(self):
        for scope, n in (("one", 0), ("all", 1)):
            d = rep(candles(1), pts=oi(.03), scope=scope)
            self.assertEqual(U.app_html(d, NOW).count("Data by CoinGecko API"), n)
            for lang in ("hr", "en"):
                self.assertEqual(U.public_html(lang, d, NOW).count("Data by CoinGecko API"), n)
                self.assertEqual(U.spot_html(lang, d, NOW).count("Data by CoinGecko API"), n)          # /trziste, where no other block has to bring one
            for other in (0, 1):                                                                       # and where another one does: once in each language
                out = {lang: MS.cg_credit(lang) * other + U.spot_html(lang, d, NOW) for lang in ("hr", "en")}
                self.assertEqual(MS.app_frame(out).count("Data by CoinGecko API"), 2 * max(n, other))

    def test_missing_is_said_and_nothing_is_guessed(self):
        d = rep(candles(1), pts={}, ma200=None, fund=None)
        self.assertEqual((d["bets"], d["who"], d["kind"]), (None, None, "nodata"))
        for lang, a, b in (("hr", "Nema podatka", "Ne znamo"), ("en", "No data", "We do not know")):
            w = words(d, lang)
            self.assertEqual(w.count(a), 2)
            self.assertIn(b, w)
        self.assertIsNone(rep(candles(1), pts=oi(end=NOW - 5 * H))["bets"])       # late = missing
        d = rep(candles(1), pts={NOW - 600: 1e9})                                 # the only reading is a new one: nothing from before the move, so "no fresh data" would be untrue
        self.assertIsNone(d["bets"])
        self.assertIn("Ne znamo nema podatka o okladama", words(d, "hr").replace("\u00a0", " "))
        self.assertIn("We do not know there is no data on the bets", words(d, "en").replace("\u00a0", " "))
        with self.assertRaises(ValueError):
            B.build(candles()[:-6], NOW)

    def test_under_two_weeks_of_readings_there_is_no_word_yet(self):
        d = rep(candles(1), pts=oi(.03, days=12))
        self.assertEqual((d["kind"], B.scale(d)), ("nodata", (None, "nodata")))
        self.assertIn("Još brojimo Sada ih je 3,0 % više nego prije skoka", words(d, "hr").replace("\u00a0", " "))       # the count itself is true from the first day


class Choice(unittest.TestCase):
    """23.12. review: which move is told, and over which hours it is judged."""

    def test_jump_then_slow_slide(self):
        d = rep(path([.02] * 3 + [-.005] * 31))
        self.assertEqual(d["mv"]["sign"], -1)
        self.assertLess(d["mv"]["pct"], -.10)                 # told from where the slide began
        self.assertIn("Bitcoin pao", words(d, "hr"))

    def test_crash_after_fall_and_rise(self):
        d = rep(path([-.02] * 3 + [0] * 27 + [.02] * 3 + [0] * 24 + [-.027] * 3 + [0] * 2))
        self.assertEqual((d["mv"]["sign"], d["mv"]["t0"]), (-1, T0 + (N - 5) * H))

    def test_small_step_back_does_not_hide_the_jump(self):
        self.assertEqual(rep(path([.03] * 3 + [0] * 10 + [-.01] * 3 + [0] * 3))["mv"]["sign"], 1)

    def test_the_rest_of_an_old_move_is_no_new_move(self):
        ks = [rep(path([.02] * 3 + [0] * k))["mv"] is None for k in range(30, 45)]
        self.assertEqual(ks, sorted(ks))                      # a move ... a move, none ... none

    def test_yesterdays_jump_leaves_the_card_after_a_day(self):
        """24.12. (vlasnik): the card must not hold the jump of the day before yesterday."""
        d = rep(path([.03] * 3 + [0] * 27))
        self.assertEqual((d["mv"], d["kind"], d["day"]["sign"]), (None, "calm", 0))
        self.assertNotIn("skočio", U.head_text(d, U.T["hr"], "hr", NOW))
        self.assertEqual([r["sign"] for r in d["days"] if r["sign"]], [1])    # it stays in the list of days

    def test_a_slow_day_has_a_direction_and_its_bets(self):
        def grow(by):
            return {t: v * (1 + by * max(0, (t - (NOW - 26 * H)) / (26 * H))) for t, v in oi().items()}
        for c, by, kind, say in ((.02, .04, "leverage", "porastao 1,9 %, a s njim i oklade"), (-.02, .04, "leverage", "pao 1,9 %, a oklada s posuđenim novcem bilo je sve više"),
                                 (.02, -.04, "closing", "porastao 1,9 %, a oklade s posuđenim novcem su se zatvarale"), (.02, 0, "flat", "porastao 1,9 %, a oklade s posuđenim novcem jedva su se promijenile")):
            d = rep(path([c / 26] * 26), pts=grow(by))
            self.assertEqual((d["mv"], d["kind"], d["day"]["sign"]), (None, kind, 1 if c > 0 else -1), say)
            self.assertIn(say, words(d, "hr").replace("\u00a0", " "))

    def test_day_by_day(self):
        d = rep(candles(1), pts=oi(.03))
        self.assertEqual([r["part"] for r in d["days"]], [True] + [False] * B.DAYS)
        self.assertEqual([r["t"] for r in d["days"]], [NOW // D * D - k * D for k in range(B.DAYS + 1)])
        self.assertIn("Danas dosad", words(d, "hr"))
        self.assertIn("+4,8 % nove oklade", words(d, "hr").replace("\u00a0", " "))
        self.assertIn("U zadnja 24 sata ukupno: +4,8 %", words(d, "hr").replace("\u00a0", " "))
        up = [0] * (24 + NOW // H % 24 + 1)              # yesterday: up 4 % and all the way back
        up[2], up[9] = .04, 1 / 1.04 - 1
        r = rep(path(up))["days"][1]
        self.assertEqual((r["sign"], r["kind"], r["turn"]), (0, "calm", 1))

    def test_both_ends_of_the_last_24_hours(self):
        """29.12. (ui/danas.py): the lowest and the highest price of the hours the change is counted over, each with its hour. The closes miss the bottom of a crash: on 5
        December the lowest close of an hour was 43.392 $ and the lowest price 41.717 $. The card itself says nothing new."""
        K = path([-.004] * 6 + [.003] * 6)
        for i, dno, vrh in ((N - 30, 40000, 60000), (N - 9, 46000, None), (N - 21, None, 52500)):              # the first one is older than a day
            t, o, h, l, c, v = K[i]
            K[i] = (t, o, vrh or h, dno or l, c, v)
        d = rep(K)
        self.assertEqual((d["lo24"], d["hi24"]), ([K[N - 9][0], 46000], [K[N - 21][0], 52500]))
        self.assertLess(d["lo24"][1], min(p for _t, p in d["pts"]))
        prvi = {**dict(enumerate(K)), N - 25: (*K[N - 25][:3], 45000, *K[N - 25][4:])}                         # the first hour of the 24, 25 minutes in: chg24 begins with its open
        self.assertEqual(rep(list(prvi.values()))["lo24"], [K[N - 25][0], 45000])
        kasnije = B.build(list(prvi.values()), NOW + 20 * 60)                                                  # 45 minutes in: that hour is no longer among them
        self.assertEqual((kasnije["lo24"], kasnije["chg24"]), ([K[N - 9][0], 46000], K[-1][4] / K[N - 24][1] - 1))
        for lang in ("hr", "en"):
            self.assertEqual(U.card(lang, d, NOW), U.card(lang, {k: v for k, v in d.items() if k not in ("lo24", "hi24")}, NOW))

    def test_a_finished_day_never_reads_the_next_one(self):
        t = NOW // D * D
        q = {x: v * (1.2 if x > t + H else 1) for x, v in oi().items()}          # bets jump today
        K = path([.03 / 24] * (24 + NOW // H % 24 + 1))
        self.assertEqual(rep(K, pts=q)["days"][1]["kind"], "flat")


class LookAhead(unittest.TestCase):
    def test_future_rows_never_read(self):
        K = candles(1)
        fut = [(K[-1][0] + (i + 1) * H, 1e6, 2e6, 1e3, 1e6, 1e6) for i in range(5)]
        self.assertEqual(json.dumps(rep(K)), json.dumps(rep(K + fut, pts={**oi(), NOW + H: 9e9})))

    def test_who_is_asked_only_for_finished_hours_of_the_move(self):
        asked = []
        rep(candles(1), who=lambda a, b: asked.append((a, b)))
        (a, b), = asked
        self.assertEqual((a, b % H), (T0 + MOVE * H, 0))
        self.assertLessEqual(b, NOW)


class Card(unittest.TestCase):
    def test_languages(self):
        self.assertEqual(set(U.T["hr"]), set(U.T["en"]))
        for lang in ("hr", "en"):
            for k in ("head", "dhead", "bd", "dw", "debt_w"):
                self.assertLessEqual({"leverage", "closing", "flat", "usual", "nodata"}, set(U.T[lang][k]))
        self.assertEqual({k: set(v) for k, v in U.T["hr"].items() if isinstance(v, dict)}, {k: set(v) for k, v in U.T["en"].items() if isinstance(v, dict)})
        who = {"buyers": .56, "usd": 1e9, "side": 1}
        ds = [f() for f in CASES.values()] + [rep(candles(-1), pts=q, fund=f, ma200=m, who=w, scope=s) for q, f, m, w, s in (
            (oi(.12), .001, 1.0, lambda a, b: who, "all"), (oi(-.05), -.001, 9e9, lambda a, b: {**who, "side": -1}, "one"), ({}, None, None, None, "one"))]
        for d in ds:
            for now in (NOW, NOW + 4 * H, NOW + 13 * H):
                en, hr = words(d, "en", now), words(d, "hr", now)
                self.assertIsNone(HR.search(en), en)
                self.assertIn("Not financial advice", en)
                self.assertIn("Nije financijski savjet", hr)
                for w in (en, hr):
                    self.assertNotRegex(w, r"[{}]|None|\bnan\b")

    def test_label(self):
        want = {"leverage": (5, "Da, stizale su nove 3,0 % više oklada nego prije skoka", "Yes, new ones came 3.0% more bets than before the jump"),
                "closing": (1, "Ne, oklade su se zatvarale 4,0 % manje oklada nego prije skoka", "No, bets were being closed 4.0% fewer bets than before the jump"),
                "flat": (3, "Ne, jedva se promijenilo promjena je +0,0 % Zatvarale", "No, they hardly changed a change of +0.0% Being"), "nodata": (None, "Ne znamo", "We do not know"),
                "usual": (3, "Ništa neobično 3,0 % više oklada nego prije skoka", "Nothing unusual 3.0% more bets than before the jump")}
        for k, (step, hr, en) in want.items():
            d = CASES[k]()
            self.assertEqual(B.scale(d)[0], step, k)
            for lang, w in (("hr", hr), ("en", en)):
                h = U.card(lang, d, NOW)
                q = h[h.index("<div class='bm-q"):h.index("<p class=bm-v>")]       # before the sentence
                self.assertIn(w, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", q)).replace("\u00a0", " "))
                self.assertEqual(q.count("class=on"), 1 if step else 0)
                self.assertIn("<svg", q)                                          # never colour alone
                self.assertIn(("step " if lang == "en" else "na ") + str(step) if step else ("no marker" if lang == "en" else "bez oznake"), q)
        d = rep(candles(1), pts=oi(.03, days=9))
        self.assertIn("Još ne znamo zasad ih je 3,0 % više nego prije skoka", words(d, "hr").replace("\u00a0", " "))
        self.assertIn("We do not know yet so far 3.0% more than before the jump", words(d, "en").replace("\u00a0", " "))
        for x in (0, .004, -.004):                                                 # "so far 0.0 % more" is no answer
            same = rep(candles(1), pts=oi(x, days=9))
            self.assertIn("Još ne znamo zasad ih je otprilike jednako kao prije skoka", words(same, "hr"))
            self.assertIn("We do not know yet so far about as many as before the jump", words(same, "en"))
        for lang, w, no in (("hr", "na jednoj velikoj burzi, ne na cijelom tržištu", "iz toga se ne vidi"), ("en", "on one large exchange, not on the whole market", "does not show from this")):
            self.assertIn(w, U.spot_html(lang, d, NOW))                            # a count without a word yet is still the count of one exchange
            x = U.spot_html(lang, CASES["nodata"](), NOW)
            self.assertNotIn(w, x)                                                 # nothing counted: nothing the line could speak about
            self.assertNotIn(no, x)
        self.assertIn('details[open] summary::after{content:"";', U.CSS)           # the public page puts its own minus on every open row, over our arrow
        self.assertEqual(B.scale(rep(candles(1), pts=oi(.012)))[0], 4)
        self.assertEqual(B.scale(rep(candles(1), pts=oi(-.012)))[0], 2)

    def test_the_row_of_the_bets_tells_what_happened_since(self):
        d = rep(candles(1), pts=oi(.04, after=-.03))
        self.assertEqual(d["kind"], "leverage")
        w = words(d, "hr").replace("\u00a0", " ")
        self.assertIn("Za vrijeme skoka promjena je bila +4,0 %. Sada ih je 3,0 % manje nego prije skoka", w)
        self.assertNotIn("Za vrijeme skoka promjena", words(CASES["leverage"](), "hr"))

    def test_the_word_of_the_row_never_contradicts_its_sentence(self):
        """28.12. (check): "Many new" in bold, and under it "now there are 3.0 % fewer than before the jump". The box above says the number of the move, so it says of when it is."""
        for chg, after, hr, en, box in ((.04, -.03, "Stizale, pa se zatvarale", "Came, then were closed", "4,0 % više oklada za vrijeme skoka"),
                                        (.04, .002, "Stizale, pa se zatvarale", "Came, then were closed", "4,0 % više oklada za vrijeme skoka"),
                                        (-.04, .03, "Zatvarale se, pa stizale", "Closed, then new ones came", "4,0 % manje oklada za vrijeme skoka"),
                                        (.04, .02, "Puno novih", "Many new", "4,0 % više oklada za vrijeme skoka"),
                                        (.012, .004, "Stizale, pa se zatvarale", "Came, then were closed", "1,2 % više oklada za vrijeme skoka"),
                                        (.04, None, "Puno novih", "Many new", "4,0 % više oklada nego prije skoka"),
                                        (-.04, None, "Zatvaraju se", "Being closed", "4,0 % manje oklada nego prije skoka")):
            d = rep(candles(1), pts=oi(chg, after=after))
            self.assertEqual([U.signs(d, U.T[lang], lang)[0][2] for lang in ("hr", "en")], [hr, en], (chg, after))
            self.assertIn(box, U.spot_html("hr", d, NOW).replace("\u00a0", " "))
        fall = rep(candles(-1), pts=oi(.04, after=-.03))
        self.assertIn("4.0% more bets during the fall", U.spot_html("en", fall, NOW))
        self.assertEqual(U.signs(rep(candles(1), pts=oi(.04, after=-.03), fund=.001), U.T["hr"], "hr")[0][2], "Skupe")          # the fee is still the loudest thing about them

    def test_what_is_usual_is_not_called_hardly_anything(self):
        """28.12. (check): +3 % where 2 % is usual was "No, little changed", "Calm" and "bets as before"."""
        d = CASES["usual"]()
        self.assertGreater(d["bets"]["lim"], .03)
        d["days"][0].update(kind="usual", sign=1, chg=.02)
        for lang, yes, no in (("hr", ("Ništa neobično 3,0 % više oklada nego prije skoka", "a oklade s posuđenim novcem mijenjale su se kao i inače", "Oklade s posuđenim novcem Kao i inače", "oklade kao i inače"),
                               r"jedva|novcem Mirno|gotovo iste"),
                              ("en", ("Nothing unusual 3.0% more bets than before the jump", "while bets with borrowed money changed as they usually do", "Bets with borrowed money As usual", "bets as usual"),
                               r"hardly|little changed|money Calm|as before")):
            w = words(d, lang).replace("\u00a0", " ").split(U.T[lang]["how"])[0]
            for x in yes:
                self.assertIn(x, w)
            self.assertNotRegex(w, no)

    def test_the_amount_is_counted_and_not_how_many_people_bet(self):
        """28.12. (check): one large bet moves the number alone, so nowhere stands "the number of bets", and the explanation says what is counted."""
        for f in CASES.values():
            for lang, no, yes in (("hr", r"\bbroj\w* oklada", "Brojimo koliko je Bitcoina u svim otvorenim okladama zajedno, ne koliko se ljudi kladi."),
                                  ("en", r"\bnumber of (open )?bets", "We count how much Bitcoin is in all the open bets together, not how many people bet.")):
                w = words(f(), lang)
                self.assertNotRegex(w, no)
                self.assertIn(yes, w)

    def test_who_starts_the_trading(self):
        x = {"buyers": .562, "usd": 1e9, "side": 1}
        d = rep(candles(1), who=lambda a, b: x)
        self.assertIn("Na jednoj velikoj burzi kupci su u to vrijeme pokrenuli 56 % trgovanja s okladama, a prodavači 44 %", words(d, "hr").replace("\u00a0", " "))
        self.assertIn("On one large exchange buyers started 56% of the trading in these bets in that time, and sellers 44%", words(d, "en"))
        self.assertNotIn("Tko pokreće trgovanje Nema podatka", words(rep(candles(1)), "hr"))       # not begun yet: no row, no excuse
        self.assertEqual(U.card("hr", rep(candles(1)), NOW).count("<li><details><summary>"), 2)

    def test_what_is_read_on_one_exchange_says_so_also_when_all_speak(self):
        d = rep(candles(1), pts=oi(.03), scope="all", who=lambda a, b: {"buyers": .5, "usd": 1e9, "side": 0})
        for lang, bets, fee, who in (("hr", "na svim velikim burzama zajedno", "Naknada za njih na jednoj velikoj burzi je obična", "Na jednoj velikoj burzi kupci"),
                                     ("en", "on all the large exchanges together", "On one large exchange the fee for holding them is normal", "On one large exchange buyers")):
            w = words(d, lang)
            for x in (bets, fee, who):
                self.assertIn(x, w)

    def test_now_on_the_chart_is_the_price_now(self):
        """28.12.: with the top in the hour that still runs, the chart wrote the top's price under "now" too, beside a text with the right one."""
        d = rep([*candles()[:-1], (NOW // H * H, 50000.0, 52500.0, 49990.0, 51900.0, 1000.0)])
        self.assertEqual((d["mv"]["t1"], d["price"]), (NOW // H * H, 51900.0))
        lab = re.findall(r"<small>([^<]*)</small>([^<]*)</span>", U.chart(d, U.T["hr"], "hr"))
        self.assertEqual(lab, [("početak", "50.000 $"), ("vrh", "52.500 $"), ("sada", "51.900 $")])
        for ts in (NOW // H * H + 60, NOW, NOW // H * H + 3599):                             # the pass can run at any minute
            h = U.chart({**d, "ts": ts}, U.T["hr"], "hr")
            line = [tuple(map(float, q.split(","))) for q in re.search(r"points='([^']+)'", h)[1].split()]
            self.assertEqual((h.count("%;top:"), len(line)), (3, 26))                        # 24 closes, the start and the top
            self.assertEqual(min(line, key=lambda q: q[1]), line[-2])                        # the line goes over the top and comes down to "now"
            self.assertIn("51.900", h)
        self.assertIn("51.900", U.chart({**d, "ts": NOW // H * H}, U.T["hr"], "hr"))

    def test_the_start_of_a_fresh_move_leaves_the_corner_to_now(self):
        """A fall of the last two hours, half made up: both labels stood at the right edge at the same height."""
        for k in (1, 2, 3):
            h = U.chart(rep(path([-.032] + [.004] * k)), U.T["hr"], "hr")
            start, now = (re.search(rf"<span style='([^']*)'><small>{w}<", h)[1] for w in ("početak", "sada"))
            self.assertIn("right:0.0%", now)
            self.assertGreaterEqual(float(re.search(r"right:([\d.]+)%", start)[1]), 24)

    def test_stale(self):
        d = CASES["leverage"]()
        head = U.head_text(d, U.T["hr"], "hr", NOW)
        self.assertNotIn("kasne", words(d, "hr", NOW + 2 * H))
        late = words(d, "hr", NOW + 4 * H)
        self.assertIn("Podaci kasne", late)
        self.assertIn(head, late)
        old = words(d, "hr", NOW + 13 * H)
        self.assertNotIn(head, old)
        self.assertNotIn("Što bi moglo", old)
        self.assertIn("Tada ih je bilo 3,0 % više nego prije skoka", late.replace("\u00a0", " "))
        for lang, w in (("hr", "Podaci kasne"), ("en", "The data is late")):                  # and the box alone, on /trziste: the same two steps
            self.assertNotIn(w, U.spot_html(lang, d, NOW + 2 * H))
            self.assertIn(w, U.spot_html(lang, d, NOW + 4 * H))
            self.assertEqual(U.spot_html(lang, d, NOW + 13 * H), "")

    def test_next(self):
        w = words(CASES["calm"](), "hr")
        self.assertIn("Smjer za običan dan ne znamo", w)
        self.assertNotIn("slučajeva", w)
        d = CASES["leverage"]()
        self.assertRegex(words(d, "hr"), r"Iz prijašnjih skokova ne vidi se kamo dalje: nakon \d+ sličn\w+ skok\w+ .* u \d+.% slučajeva")      # the conclusion before the numbers
        self.assertIn("Govore li nove oklade išta o onome što dolazi poslije, još ne znamo. Brojimo ih od 29.11. ", words(d, "hr"))
        for k, hr, en in ((.9, "bila viša nešto češće nego inače, ali to nije sigurno: u 90 % od", "somewhat more often than usual, but that is not certain: in 90% of"),
                          (.1, "bila viša rjeđe nego inače, ali to nije sigurno: u 10 % od", "less often than usual, but that is not certain: in 10% of")):
            x = {**d, "hist": {**d["hist"], "n": 60, "up7": round(60 * k)}}
            self.assertIn(hr, words(x, "hr").replace("\u00a0", " "))
            self.assertIn(en, words(x, "en"))
        x = {**d, "hist": None}                                                              # the measured file cannot be read
        self.assertIn("Usporedba s prijašnjima nije dostupna", words(x, "hr"))
        self.assertNotIn("samo 0", words(x, "hr"))
        self.assertIn("We have counted them since Nov 29.", words(d, "en"))
        d["hist"] = {**d["hist"], "n": 7, "up24": 3, "up7": 3}
        self.assertIn("Premalo sličnih slučajeva za postotak (samo 7)", words(d, "hr"))

    def test_late_never_says_now(self):
        for kind, f in CASES.items():
            for lang, bad in (("hr", r"\b[Ss]ada\b"), ("en", r"\b[Nn]ow\b")):
                h = U.card(lang, f(), NOW + 4 * H).split("<summary>" + U.T[lang]["how"])[0]
                self.assertNotRegex(re.sub(r"<[^>]+>", " ", h), bad, kind)
                self.assertRegex(words(f(), lang), bad)

    def test_headline_says_when_and_when_it_is_gone(self):
        d = CASES["leverage"]()
        self.assertIn("navečer je Bitcoin skočio" if U._local(d["mv"]["t0"], "hr").hour >= 18 else "je Bitcoin skočio", words(d, "hr"))
        t = 1_798_056_000                                        # 2026-12-23 20:00 UTC = 21:00 in Zagreb
        self.assertEqual(U.daypart(t - 86400, t, U.T["hr"], "hr"), "Jučer navečer")
        self.assertEqual(U.daypart(t, t, U.T["en"], "en"), "This evening")
        self.assertEqual(U.daypart(t + 3 * H, t + 10 * H, U.T["hr"], "hr"), "Danas rano ujutro")
        self.assertIn("pa sve vratio", words(rep(candles(1, hold=.01)), "hr"))
        self.assertIn("pa gotovo sve vratio", words(rep(candles(1, hold=.1)), "hr"))
        self.assertIn("made it all back", words(rep(candles(-1, hold=.01)), "en"))

    def test_end_of_the_move_is_never_ahead_of_the_data(self):
        d = rep(path([.02] * 3))
        self.assertIn("do " + U.when(NOW, "hr", day=False), words(d, "hr").replace("  ", " "))
        d["mv"]["t0"], d["mv"]["t1"], d["ts"] = 1_798_066_800, 1_798_070_400, 1_798_080_000     # 23:00 UTC to 01:00
        self.assertRegex(words(d, "en"), r"From Dec 23, 23:00 UTC to Dec 24, 01:00 UTC")
        self.assertRegex(words(d, "hr"), r"Od 24\.12\. u 00:00 do 02:00")

    def test_folded_and_whole_dollars(self):
        h = U.card("hr", CASES["leverage"](), NOW)
        self.assertNotIn("<details open", h)
        self.assertRegex(words(CASES["calm"](), "hr"), r"to je oko [\d.]+.\$")
        self.assertNotRegex(words(CASES["calm"](), "hr"), r"\d,00.\$")
        self.assertEqual([U.plural(n, "abc", "hr") for n in (1, 21, 11, 2, 34, 12, 105)], list("aacbbcc"))

    def test_calm_day_looks_calm(self):
        ys = [float(y) for y in re.findall(r"[\d.]+,([\d.]+)", re.search(r"points='([^']+)'", U.card(
            "hr", rep(path([.004, -.004] * 12)), NOW))[1])]
        self.assertLess(max(ys) - min(ys), 10)

    def test_app_card_is_short_and_keeps_everything(self):
        """25.12.: in the app open are the answer, the conclusion, one sentence and the chart; the rest of the card is behind "Više". The
        public card stays whole and is the only one that names where the numbers come from."""
        d = CASES["leverage"]()
        h = U.app_html(d, NOW, {"hr": "<i id=zk></i>", "en": "<i id=zk></i>"})
        for lang, more in (("hr", "Više"), ("en", "More")):
            part = h.split(f'<section class="bm bm-{lang}"')[1].split("</section>")[0]
            top, fold = part.split(f"<details class=bm-vise><summary>{more}</summary>")
            whole = U.card(lang, d, NOW)
            for x in ("<div class='bm-q", "<i id=zk>", "<p class=bm-v>", "bm-c"):
                self.assertIn(x, top)
            for x in ("<ul class=bm-s>", "<div class=bm-f>", f"<h3>{U.T[lang]['next']}</h3>", "<p class=bm-mk>", "<ul class=bm-d>"):
                self.assertNotIn(x, top)
                self.assertEqual(fold.count(x), whole.count(x), x)
            src = U.esc(U.T[lang]["src"]["one"])
            self.assertIn(src, whole)
            self.assertNotIn("Hyperliquid", part)
            self.assertEqual(sorted(re.findall(r"[^<>]+(?=<)", U.card(lang, d, NOW, kratko=True).replace(more, "", 1))),
                             sorted(re.findall(r"[^<>]+(?=<)", whole.replace(src, ""))))   # else the same words, none lost

    def test_nothing_without_a_report(self):
        self.assertEqual(U.card("hr", None), "")
        self.assertEqual(U.app_html({}), "")

    def test_a_report_stored_before_this_change_takes_no_page_down(self):
        """The newest row in the database is from the old code until the first pass after the deploy."""
        old = {"ts": NOW, "price": 48000.0, "ma200": 60000.0, "fund": .0001, "pts": [[NOW - 3600 * k, 48000.0] for k in range(24, -1, -1)], "chg24": .001,
               "days": [{"t": NOW // D * D, "chg": .02, "sign": 1, "kind": "spot", "sq": False, "turn": 0, "part": True}], "range": .03, "range_n": 30,
               "spot": {"btc": 1.0, "usd": 1.0, "share": .1, "size": "strong"}, "oi": {"move": .01, "now": .01}, "prem": None, "liq": None, "kind": "spot",
               "mv": {"sign": 1, "t0": NOW - 5 * H, "p0": 46000.0, "t1": NOW - 2 * H, "p1": 48500.0, "pct": .05, "kept": .8}, "kept": None, "hist": None, "why": "slow", "past": None}
        for lang, w in (("hr", "Ne znamo"), ("en", "We do not know")):
            self.assertIn(w, words(old, lang))
            self.assertIn(w, U.spot_html(lang, old, NOW))
        for k in ("leverage", "closing"):                                          # names both codes use: "we do not know" above a sentence that knows it would be two answers
            x = {**old, "kind": k, "days": [{**old["days"][0], "kind": k}]}
            self.assertNotRegex(words(x, "hr").split("Kako ljudi")[0], "s njim su rasle|su se zatvarale|oklade se zatvarale")
            self.assertIn("oklade: ne znamo", words(x, "hr"))

    def test_on_pregled_first_and_on_macro(self):
        d = CASES["leverage"]()
        with mock.patch.object(B, "load", return_value=d):
            h = pocetna.page({}, now=NOW)[1]
            self.assertIn("bm bm-en", h)
            self.assertLess(h.index("bm bm-hr"), h.index("Novčanici koji kupuju prije pumpe"))
            with mock.patch("time.time", return_value=NOW):
                for lang, name in (("en", "Bitcoin in a minute"), ("hr", "Bitcoin u minuti")):
                    p = MS.body_html(lang, {}, {}, None)
                    self.assertIn("<section class=bm>", p)
                    self.assertIn("<h2 id=g-btc>" + name, p)      # ui/secnav makes its chip from the h2


class NoviIzgled(unittest.TestCase):
    """29.12. (three reviews; ui/ekran.py): the card under the sentence of the day. On 4 December the sentence said "Jučer je padao uglavnom Bitcoin", and the card under it asked "Jesu li s
    ovim skokom stigle nove oklade". Of 4,208 real hours the two spoke of opposite moves in 157, on 37 days."""
    @staticmethod
    def rijeci(html):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()

    def test_the_question_names_the_move_it_is_about(self):
        for znak, hr, en in ((1, "Bitcoin je skočio 8,1 %. Jesu li s tim skokom stigle nove oklade s posuđenim novcem?", "Bitcoin jumped 8.1%. Did new bets with borrowed money come with that jump?"),
                             (-1, "Bitcoin je pao 8,0 %. Jesu li s tim padom stigle nove oklade s posuđenim novcem?", "Bitcoin fell 8.0%. Did new bets with borrowed money come with that fall?")):
            d = rep(candles(znak), pts=oi(.03))
            a, b = d["mv"]["t0"], d["mv"]["t1"] + H
            self.assertEqual((U._local(a, "hr").day, U._local(b, "hr").day, U._local(b, "en").day), (22, 23, 22))      # over midnight in Zagreb the end has its date too
            for lang, s, sati in (("hr", hr, f"Od {U.when(a, 'hr')} do {U.when(b, 'hr')} "), ("en", en, f"From {U.when(a, 'en').removesuffix(' UTC')} to {U.when(b, 'en', day=False)} ")):
                for h in (U.spot_html(lang, d, NOW, True), U.card(lang, d, NOW, kratko=True, novi=True)):
                    self.assertIn(sati + s, self.rijeci(h).replace("\u00a0", " "))
                stara = self.rijeci(U.spot_html(lang, d, NOW))
                self.assertIn(U.T[lang]["q"][znak < 0], stara)
                self.assertNotIn(sati, stara)
        self.assertIn("Jesu li u zadnja 24 sata stigle", U.spot_html("hr", rep(candles(), pts=oi()), NOW, True))     # without a move there is nothing to name

    def test_a_move_the_other_way_than_the_day(self):
        d = {**rep(candles(1, hold=.01), pts=oi()), "chg24": -.101}
        self.assertEqual((d["mv"]["sign"], d["mv"]["kept"] <= .02), (1, True))
        x = U.pct(-d["chg24"], "hr", 1, signed=False).replace(" ", "\u00a0")
        kada = U.daypart(d["mv"]["t0"], NOW, U.T["hr"], "hr")
        h = U.card("hr", d, NOW, kratko=True, novi=True)
        self.assertIn(f"<p class=bm-v>{kada} je Bitcoin skočio, pa sve vratio.</p><p class=bm-v2>U zadnja 24 sata pao je {x}.</p>", h)      # in sight, not under "Više"
        self.assertRegex(U.card("en", d, NOW, kratko=True, novi=True), r"<p class=bm-v>[A-Z][a-z ,]+ Bitcoin jumped, then gave it all back\.</p><p class=bm-v2>Over the last 24 hours it fell \d+\.\d%\.</p>")
        self.assertIn("<p class=bm-v>Bitcoin je skočio, pa sve vratio.</p><div", U.card("hr", d, NOW, kratko=True))
        self.assertNotIn("zadnja 24 sata pao", U.card("hr", {**d, "chg24": .001}, NOW, kratko=True, novi=True))
        for lang, w in (("hr", "U zadnja 24 sata porastao je 2,0"), ("en", "Over the last 24 hours it rose 2.0")):      # a fall that held, on a day that is still higher
            self.assertIn(w, self.rijeci(U.card(lang, {**rep(candles(-1), pts=oi(.03)), "chg24": .02}, NOW, kratko=True, novi=True)))

    def test_what_is_not_known_is_not_there(self):
        """No grey box with a question mark, no "Ovaj podatak nemamo, pa ga ne pogađamo", no "oklade: ne znamo" beside every day."""
        d = {**CASES["nodata"](), "ma200": None}
        for lang in ("hr", "en"):
            t = U.T[lang]
            self.assertIn(U.esc(t["bd"]["nodata"][0]), U.spot_html(lang, d, NOW))
            self.assertEqual(U.spot_html(lang, d, NOW, True), "")
            stara, nova = (U.card(lang, d, NOW, kratko=True, novi=n) for n in (False, True))
            for x in (t["bd"]["nodata"][1], t["miss"], t["miss_d"], t["dw"]["nodata"][0]):
                self.assertEqual((U.esc(x) in stara, U.esc(x) in nova), (True, False), x)
            self.assertIn("<ul class=bm-d>", nova)
        self.assertEqual(len(U.signs(d, U.T["hr"], "hr")), len(U.signs(d, U.T["hr"], "hr", novi=True)) + 2)

    def test_a_finished_page_gets_the_card_of_its_reader(self):
        """The stored page holds the card of the old look in both languages, made an hour ago; the reader gets one, from the newest report. A page without the card stays as it is."""
        d, stari = rep(candles(1), pts=oi(.03)), rep(candles(-1), pts=oi(-.04))
        with mock.patch.object(B, "load", return_value=d):
            pregled = f"<main><p>prije</p>{U.app_html(stari, NOW, {})}<p>poslije</p></main>"
            sada = f"<main><section class='bm sd-s'>{U.spot_html('hr', stari, NOW)}</section><a>red</a></main>"
            for lang, s in (("hr", "skočio 8,1"), ("en", "jumped 8.1")):
                h = U.novi_html(pregled, lang, NOW)
                self.assertEqual((h.count("<section class="), h.count(f'<section class="bm bm-{lang}" lang={lang} translate=no>'), s in h), (1, 1, True))
                self.assertTrue(h.startswith("<main><p>prije</p><section") and h.endswith("<p>poslije</p></main>"))
                h = U.novi_html(sada, lang, NOW)
                self.assertEqual((h.count("<section class='bm sd-s'>"), s in h, h.endswith("</section><a>red</a></main>")), (1, True, True))
            self.assertEqual(U.novi_html("<main><section class=x>nešto</section></main>", "hr", NOW), "<main><section class=x>nešto</section></main>")
        with mock.patch.object(B, "load", return_value={**d, "scope": "all"}):                          # the licence credit once on a page
            cg = MS.cg_credit("hr")
            self.assertEqual([U.novi_html(sada + x, "hr", NOW).count(cg) for x in ("", cg)], [1, 1])
        with mock.patch.object(B, "load", return_value=CASES["nodata"]()):
            self.assertEqual(U.novi_html(sada, "hr", NOW), "<main><a>red</a></main>")
        with mock.patch.object(B, "load", return_value=None):
            self.assertEqual(U.novi_html(pregled, "hr", NOW).count("<section"), 0)

    def test_the_words_of_the_old_look_are_the_old_ones(self):
        """Without `novi` nothing of it shows, on the public page above all."""
        for ime, f in CASES.items():
            for lang in ("hr", "en"):
                h = U.public_html(lang, f(), NOW) + U.app_html(f(), NOW) + U.spot_html(lang, f(), NOW)
                for x in ("s tim skokom", "with that jump", "s tim padom", "with that fall"):
                    self.assertNotIn(x, h, ime)


class Collect(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "m.db")
        self.con = C.connect(self.path)
        self.addCleanup(self.con.close)
        for t, v in oi(.03).items():
            C._store(self.con, "hyperliquid", t, {"BTC": {"funding_h": .0000125, "oi_usd": v * 50000, "mark": 50000.0, "vol24": 3e9}})

    def hl(self, asked):
        def js(url, body=None, **k):
            self.assertEqual(url, C.HL)
            asked.append(body["type"] + ":" + body["req"]["interval"])
            if body["req"]["interval"] == "1d":
                day = NOW // D
                return [{"t": (day - 200 + i) * D * 1000, **{x: "100" for x in "ohlcv"}} for i in range(201)]
            return [{"t": r[0] * 1000, **{k: str(v) for k, v in zip("ohlcv", r[1:])}} for r in candles(1)]
        return js

    def test_source_requests_and_storage(self):
        asked = []
        with mock.patch.object(C, "_json", self.hl(asked)):
            self.assertEqual(C.tick(self.con, NOW, only=["btcminuta"], log=None), {"btcminuta": "ok"})
            self.assertEqual(asked, ["candleSnapshot:1h", "candleSnapshot:1d"])
            C.tick(self.con, NOW + 60, only=["btcminuta"], log=None)
        self.assertEqual(len(asked), 3)                          # the daily candles once a day
        d = B.load(self.path)
        self.assertEqual((d["ma200"], d["kind"], d["scope"], round(d["fund"], 6)), (100.0, "leverage", "one", .0001))
        self.assertEqual(d["since"], min(oi()))
        with mock.patch.object(C, "_json", side_effect=OSError("x")):
            C.tick(self.con, NOW + H, only=["btcminuta"], log=None)
        self.assertEqual(B.load(self.path)["ts"], NOW + 60)     # a failed hour keeps the last report

    def test_a_refusal_is_asked_once_more_and_nothing_else_is(self):
        """28.12.: one real pass came back without the long average: the exchange refuses when all our readers together ask too much in a minute."""
        import urllib.error

        def refuse(times, code):
            asked, good, left = [], self.hl([]), dict.fromkeys(("1h", "1d"), times)

            def js(url, body=None, **k):
                i = body["req"]["interval"]
                asked.append(i)
                if left[i]:
                    left[i] -= 1
                    raise urllib.error.HTTPError(url, code, "x", {}, None)
                return good(url, body=body, **k)
            return js, asked
        for times, code, want, n in ((1, 429, "ok", ["1h", "1h", "1d", "1d"]), (2, 429, "HTTPError 429", ["1h", "1h"]), (1, 500, "HTTPError 500", ["1h"])):
            self.con.execute("DELETE FROM snap WHERE src='btcminuta'")
            self.con.execute("DELETE FROM kv WHERE k='btc_ma200_hl'")
            js, asked = refuse(times, code)
            with mock.patch.object(C, "_json", js), mock.patch.object(B.time, "sleep") as rest:
                self.assertEqual(C.tick(self.con, NOW, only=["btcminuta"], log=None), {"btcminuta": want})
            self.assertEqual(asked, n)
            self.assertEqual([c.args for c in rest.call_args_list], [(B.REST_S,)] * (len(n) - len(set(n))))
        with mock.patch.object(C, "_json", refuse(1, 429)[0]), mock.patch.object(B.time, "sleep"):
            C.tick(self.con, NOW, only=["btcminuta"], log=None)
        self.assertEqual(B.load(self.path)["ma200"], 100.0)

    def test_the_card_stays_when_the_second_source_is_switched_off(self):
        """All exchanges come from another source than the rest. Off in one place, it would have taken the whole card with it there: then one exchange speaks again."""
        from tests import prekidaci
        self.con.execute(O.SCHEMA)
        for k in range(30 * 24, -1, -1):
            self.con.execute("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", (NOW - k * H, "BTC", "x", 1e5, None, None, None))
        for izvori, scope in (({}, "all"), ({"coingecko": {"app": 0}}, "one")):
            with prekidaci.samo(**izvori), mock.patch.object(C, "_json", self.hl([])):
                C.tick(self.con, NOW, only=["btcminuta"], log=None)
                self.assertEqual(B.load(self.path, "app")["scope"], scope)

    def test_a_refused_list_does_not_take_the_answer_away(self):
        """28.12. (check): once all exchanges speak (from about 24 January), one refused call left "we do not know yet", although their last list was an hour old and the exchange
        we read ourselves had answered."""
        self.con.execute("DELETE FROM snap WHERE src='hyperliquid'")
        self.con.execute(O.SCHEMA)
        grow = {t: v * (1 + .04 * max(0, (t - (NOW - 26 * H)) / (26 * H))) for t, v in oi().items()}
        for t, v in grow.items():
            for ex, k in (("hl", 1), ("x", 2), ("y", 3)):
                self.con.execute("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", (t, "BTC", ex, v * k, .0001, None, None))

        def js(url, body=None, **k):
            return [{"t": r[0] * 1000, **{k: str(v) for k, v in zip("ohlcv", r[1:])}} for r in path([.02 / 26] * 26)] if body["req"]["interval"] == "1h" else []

        def report():
            with mock.patch.object(C, "_json", js):
                self.assertEqual(C.tick(self.con, NOW, only=["btcminuta"], log=None), {"btcminuta": "ok"})
            d = B.load(self.path, "app")
            return d["scope"], d["kind"], d["_iz"], U.app_html(d, NOW).count("Data by CoinGecko API")
        all_, one = ("all", "leverage", ["hyperliquid", "coingecko"], 1), ("one", "leverage", ["hyperliquid"], 0)
        self.assertEqual(report(), all_)
        self.con.execute("DELETE FROM okl WHERE ex != 'hl' AND ts = ?", (NOW,))
        self.assertEqual(report(), all_)                                                   # an hour old: still their answer
        self.con.execute("DELETE FROM okl WHERE ex != 'hl' AND ts >= ?", (NOW - H,))
        self.assertEqual(report(), one)                                                    # two hours: the one exchange says it, and says that it is one
        self.con.execute("DELETE FROM okl WHERE ts >= ?", (NOW - H,))
        self.assertEqual(report()[:2], ("all", "nodata"))                                  # nobody knows

    def test_open_bets_are_kept_even_when_the_candles_fail(self):
        with mock.patch.object(C, "_json", side_effect=OSError("x")):
            C.tick(self.con, NOW, only=["btcminuta"], log=None)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM okl").fetchone()[0], len(oi()))

    def test_who_comes_from_the_listener(self):
        self.con.executescript(hltok.SCHEMA)
        h0 = NOW // H * H
        hltok.flush(self.con, {(h0 - k * H, "BTC"): (6e6, 4e6, 1, 1, 300, .05) for k in range(1, 30)}, {h0 - k * H: 3600 for k in range(1, 30)})
        with mock.patch.object(C, "_json", self.hl([])):
            C.tick(self.con, NOW, only=["btcminuta"], log=None)
        self.assertEqual(B.load(self.path)["who"]["side"], 1)

    def test_after_the_readings_it_needs(self):
        k = list(C.SOURCES)
        self.assertLess(k.index("hyperliquid"), k.index("btcminuta"))
        self.assertLess(k.index("cg_perp"), k.index("btcminuta"))

    def test_committed_past(self):
        v = B.history()
        self.assertIn("Hyperliquid", v["source"])
        for s in ("up", "down"):
            x = v[s]
            self.assertGreaterEqual(x["n"], B.HIST_MIN)
            self.assertLessEqual(max(x["up24"], x["up7"]), x["n"])
            self.assertLessEqual(x["with"][0], x["with"][1])
        self.assertTrue(.3 < v["usual"]["up7"] < .7)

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
                        text = fh.read()
                    self.assertNotIn("btcminuta", text, f)
                    self.assertNotIn("makrosit.oklade", text, f)

    def test_the_past_is_counted_from_the_end_of_the_candle(self):
        from makrosit import hlpovijest as P
        rows = [(k * 4 * H, 100.0, 100.0, 100.0, 100.0, 1.0) for k in range(200)]
        rows[50] = (50 * 4 * H, 100.0, 104.0, 100.0, 104.0, 1.0)
        rows[51:] = [(k * 4 * H, 104.0 if k < 60 else 90.0, 104.0, 90.0, 104.0 if k < 60 else 90.0, 1.0) for k in range(51, 200)]
        self.assertEqual(P.events(rows, 1), [50])
        self.assertEqual(P.events(rows[:50], 1), [])
        m = P.measure(rows, {c: rows for c in "abcdef"})
        self.assertEqual((m["up"]["n"], m["up"]["up24"], m["up"]["up7"], m["up"]["with"]), (1, 0, 0, [1, 1]))


if __name__ == "__main__":
    unittest.main()
