"""28.12. (vlasnik: "Meme coinovi bih htio da se troši 20% resursa i da to bude korisno i ne treba biti u real time-u"): memecoins ask less, macro
is never refused, and the share is counted. Offline: fake sources, a stopped clock, the real functions.

    python3 -m unittest tests.test_petina_offline
"""
import collections
import fcntl
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bnb import pumpe, run as bnb_run, store as bnb_store  # noqa: E402
import run_kol  # noqa: E402
import run_sched  # noqa: E402
from event_calendar import http  # noqa: E402
from insajderi import events, store as ins_store  # noqa: E402
from kol import minute, store as kol_store, trending  # noqa: E402
from ops import cpuguard, heavy, skupine  # noqa: E402
from raspon import posao as raspon_posao, store as raspon_store  # noqa: E402
from tests import test_kljuc_offline as TK  # noqa: E402
from tokenstranice import podaci  # noqa: E402
from ui import bogatije, tokenstranica  # noqa: E402
from upozorenja import likvidnost  # noqa: E402
from usage import daily, xbudzet  # noqa: E402
from veliki import midcap, rule, store, universe, walk  # noqa: E402
from wallets import cekanje, kopija, kopirljivost  # noqa: E402

H, D = 3600, 86400
REAL_GMTIME = time.gmtime
T0 = 1_797_000_000 // D * D + 420
STEP = {"minute": 900, "hour": H, "day": D}


with open(os.path.join(ROOT, "start.sh"), encoding="utf-8") as _f:
    START = _f.read()


def zadano(ime):
    """The default of a setting in start.sh, in seconds."""
    return int(re.search(r"\$\{" + ime + r":-(\d+)\}", START).group(1))


def px(t):
    """The one price of every fake source: a bar's close says at which second it was read."""
    return 1 + (t % 1_000_003) / 1e7


class Svijece(unittest.TestCase):
    """The list's hourly candles once a day, the fallen tokens' once a week (veliki/store.fill every_s, veliki/walk.top_up)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = store.connect(os.path.join(self.tmp.name, "veliki.db"))
        self.addCleanup(self.con.close)
        self.now, self.asked, self.busy, self.own = T0, [], False, set()
        for p in (mock.patch.dict(store.FETCH, {"gt": self.gt}, clear=True), mock.patch.object(store, "own_bars", self.own_bars)):
            p.start()
            self.addCleanup(p.stop)

    def gt(self, pool, tf, agg, before, limit):
        """A pool that always trades; the newest bar is still open: it closes at the second of the question."""
        self.asked.append((self.now, pool, tf, limit))
        if self.busy:
            return None
        s = STEP[tf]
        top = min(int(before) - 1, self.now) // s * s
        return [(t, px(t), 9.0, 0.1, px(min(t + s, self.now)), 100.0) for t in range(top - (limit - 1) * s, top + s, s)]

    def own_bars(self, tokens, since, league_db=None):
        """veliki/live's 15-minute bars of the tokens in self.own, whole and without a volume."""
        od = max(int(since), T0 - 3 * D) // 900 * 900
        return {m: [(t, px(t), 9.0, 0.1, px(t + 900)) for t in range(od, self.now // 900 * 900, 900)] for m in tokens if m in self.own}

    def passes(self, live, dead, days, every=900):
        end = self.now + days * D
        while self.now < end:
            walk.top_up(self.con, live, dead, self.now, 300, log=lambda *_a: None)
            self.now += every

    def a_day(self, tf, prefix):
        """{pool: {day: requests}} for the pools whose name starts so."""
        out = collections.defaultdict(collections.Counter)
        for ts, pool, t, _n in self.asked:
            if t == tf and pool.startswith(prefix):
                out[pool][(ts - T0) // D] += 1
        return out

    def test_once_a_day_and_no_hour_stays_without_volume(self):
        live = [{"mint": f"L{i}", "pool": f"pL{i}"} for i in range(4)]
        self.own = {r["mint"] for r in live}
        self.passes(live, [], 1)
        self.asked.clear()
        self.passes(live, [], 5)
        for tf in ("hour", "day"):
            got = self.a_day(tf, "pL")
            self.assertEqual({p: sum(c.values()) for p, c in got.items()}, {r["pool"]: 5 for r in live}, tf)
        self.assertGreater(len({ts for ts, _p, tf, _n in self.asked if tf == "hour"}), 5)      # not all at the same moment of the day
        for r in live:
            c = store.candles(self.con, "c1h", r["mint"])
            self.assertEqual([b[0] - a[0] for a, b in zip(c, c[1:])], [H] * (len(c) - 1))       # no hole
            self.assertEqual(c[-1][0], (self.now - 900) // H * H - H)                            # the newest hour is ours, minutes old
            self.assertEqual([x for x in c if x[4] != px(x[0] + H)], [])                         # and every close is the hour's end
            stare = [x for x in c if x[0] < self.now - D - H]
            self.assertGreater(len(stare), 24 * 39)
            self.assertEqual([x[0] for x in stare if not x[5]], [])

    def test_every_hour_while_bitcoins_bottom_forms(self):
        """Only then does the demo's rule look at an hour's volume. The open hour comes with it, as before; afterwards no hour stays without volume."""
        live = [{"mint": f"L{i}", "pool": f"pL{i}"} for i in range(3)]
        self.own = {r["mint"] for r in live}
        self.passes(live, [], 1)
        pocetak = self.now // H * H
        btc = [(pocetak + k * H, 100 if k < -12 else 93 if k < -9 else 93 + (k + 9) * .1) for k in range(-24 * 9, 7)]      # -7 %, no new low, slowly up
        self.con.executemany("INSERT INTO btc_h VALUES (?,?)", btc)
        self.assertEqual([rule.crash_of(btc).regime(pocetak + k * H)[0] for k in (0, 5, 6)], ["dno_se_potvrduje"] * 3)
        self.asked.clear()
        with mock.patch("market.store.ro", lambda *a, **k: None):
            self.passes(live, [], 6 / 24)
            self.assertEqual(sorted(collections.Counter(p for _ts, p, tf, _n in self.asked if tf == "hour").values()), [6, 6, 6])
            c = store.candles(self.con, "c1h", "L0")
            self.assertEqual((c[-1][0], [x for x in c if not x[5]]), ((self.now - 900) // H * H, []))       # the open hour is there and every one has a volume
            self.con.execute("DELETE FROM btc_h")
            self.asked.clear()
            self.passes(live, [], 2)
        self.assertLessEqual(set(collections.Counter(p for _ts, p, tf, _n in self.asked if tf == "hour").values()), {2, 3})       # once a day again
        stare = store.candles(self.con, "c1h", "L0", 0, self.now - D - H)
        self.assertEqual([x[0] for x in stare if not x[5] or x[4] != px(x[0] + H)], [])

    def test_asked_for_the_whole_span_whatever_our_own_bars_say(self):
        """A coin we have polled for days joins the list, and a coin whose deepest pool changes: the hours that hold only our own bars
        get their volume from the first answer."""
        self.own = {"N"}
        self.now = T0 + 3 * D
        n = lambda: [x for x in store.candles(self.con, "c1h", "N", T0 + H) if not x[5]]      # noqa: E731
        store.merge_own_bars(self.con, self.own_bars(["N"], 0), self.now)
        self.assertGreater(len(n()), 60)
        walk.top_up(self.con, [{"mint": "N", "pool": "pA"}], [], self.now, 9, log=lambda *_a: None)
        self.assertEqual(n(), [])
        self.now += 20 * H
        store.merge_own_bars(self.con, self.own_bars(["N"], 0), self.now)
        self.assertEqual(len(n()), 20)
        walk.top_up(self.con, [{"mint": "N", "pool": "pB"}], [], self.now, 9, log=lambda *_a: None)      # another pool: asked at once
        self.assertEqual(n(), [])

    def test_no_answer_is_not_a_try(self):
        live = [{"mint": "L0", "pool": "pL0"}]
        self.passes(live, [], 1)
        prvi = self.con.execute("SELECT f_tried FROM fill_mem WHERE token='L0' AND tbl='c1h'").fetchone()[0]
        self.busy = True
        self.passes(live, [], 1)
        n = sum(1 for ts, _p, tf, _n in self.asked if tf == "hour" and ts > T0 + D)
        self.assertGreater(n, 1)                                                                   # asked again in the next passes
        self.assertEqual(self.con.execute("SELECT f_tried FROM fill_mem WHERE token='L0' AND tbl='c1h'").fetchone()[0], prvi)
        self.busy = False
        self.asked.clear()
        self.passes(live, [], 1 / 96)
        self.assertEqual([x[2] for x in self.asked if x[2] == "hour"], ["hour"])

    def test_the_list_pass_still_sees_what_was_said_since_the_last_one(self):
        """It copies the opinions of the last hours into veliki.db; with four hours of looking back two thirds would be lost now."""
        rubno = []
        with mock.patch.object(universe, "build", lambda *a, **k: ([{"mint": "L0", "pool": "pL0", "symbol": "L0", "mcap": 1e8, "liq": 1e6}], {})), \
                mock.patch.object(store, "fill_btc", lambda *a: (0, 0)), mock.patch.object(store, "archive_grok", lambda *a, since_s=4 * H: rubno.append(since_s) or 0):
            walk.refresh(self.now, log=lambda *_a: None, path=os.path.join(self.tmp.name, "lista.db"))
        self.assertGreater(rubno[0], 2 * zadano("VELIKI_LIST_EVERY_S"))

    def test_the_fallen_ones_once_a_week_and_spread_over_it(self):
        dead = [{"mint": f"F{i}", "pool": f"pF{i}"} for i in range(140)]
        self.passes([], dead, 1, 2 * H)
        self.asked.clear()
        self.passes([], dead, 14, 2 * H)
        got = self.a_day("day", "pF")
        self.assertEqual({sum(c.values()) for c in got.values()}, {2})
        self.assertEqual(len(got), 140)
        dan = collections.Counter(d for c in got.values() for d in c.elements())
        self.assertLess(max(dan.values()), 40)                                                     # 20 a day, not 140 on one


class Midcap(unittest.TestCase):
    """The collector: prices every 150 s, candles every few days, the same number of requests each day."""

    def setUp(self):
        self.c, self.now, self.n = midcap.config(), T0, collections.Counter()
        self.cijena = lambda pool, t: 1
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.baza = os.path.join(self.tmp.name, "midcap.db")
        self.con = midcap.connect(self.baza)
        self.addCleanup(self.con.close)
        p = mock.patch.dict(store.FETCH, {"gt": self.gt}, clear=True)
        p.start()
        self.addCleanup(p.stop)

    def gt(self, pool, tf, _agg, before, limit):
        self.n[((self.now - T0) // D, pool, tf)] += 1
        s, px = STEP[tf], lambda t: self.cijena(pool, min(t, self.now))
        top = min(int(before) - 1, self.now) // s * s
        return [(t, px(t), max(px(t), px(t + s)), min(px(t), px(t + s)), px(t + s), 1.0) for t in range(top - (limit - 1) * s, top + s, s)]

    def tokeni(self, n, ime="M", puni=True, od=0):
        """n members; with puni every candle was filled within the last six hours, as the old pace leaves them."""
        for i in range(n):
            m = f"{ime}{i}"
            self.con.execute("INSERT INTO tokens (mint, id, symbol, pool, mcap, vol24, first_ts, member) VALUES (?,?,?,?,1e7,?,?,1)", (m, od + i, m, "p" + m, 1000 - i, self.now))
            if puni:
                self.con.execute("INSERT INTO snap (id, ts, px) VALUES (?,?,1)", (od + i, self.now - 2 * D))
            for t, (_tf, _agg, step, _days) in store.TF.items() if puni else ():
                zadnje = self.now - i % 24 * 900
                self.con.execute("INSERT INTO fill_ts VALUES (?,?,?)", (m, t, zadnje))
                self.con.executemany(f"INSERT INTO {t} VALUES (?,?,1,1,1,1,1)", [(m, zadnje // step * step - k * step) for k in (0, 1, 2, 10 ** 4)])
        self.con.commit()

    def snimka(self, pct=lambda pool, t: (0, 0)):
        """The free price of every member, as each pass stores it: with its change in 6 and 24 hours."""
        self.con.executemany("INSERT INTO snap (id, ts, px, c6, c24) VALUES (?,?,?,?,?)",
                             [(i, self.now, self.cijena(p, self.now), *pct(p, self.now)) for i, p in self.con.execute("SELECT id, pool FROM tokens").fetchall()])
        self.con.commit()

    def svijece(self):
        midcap.candles(self.con, self.c, self.now, log=lambda *_a: None)

    def test_the_price_is_never_slower_than_the_alert_about_liquidity_allows(self):
        every = zadano("MIDCAP_EVERY_S")
        self.assertEqual((every, self.c["every_s"]), (150, 150))
        now = T0 + 12 * H

        def pad(razmak, bez=()):      # a steady pool; 70 % of its dollars gone 12 minutes ago; the readings in bez are lost
            c = [(now - k * razmak, 1.0, 400_000 * (0.3 if k * razmak <= 720 else 1), "P") for k in range(12000 // razmak, -1, -1) if k not in bez]
            return likvidnost.ocijeni(c, now)
        self.assertEqual(pad(every)["liq_sada"], 120_000)
        self.assertIsNotNone(pad(every, bez=(2,)))                 # one lost reading is still enough
        self.assertIsNone(pad(240))                                # why 150 is the end of it

    def test_the_files_agree_and_every_question_still_fits_one_answer(self):
        kljucevi = ("every_s", "discover_every_s", "gt_day", "c15_every_h_top", "c15_every_h", "c1h_every_h", "c1d_every_h")
        self.assertEqual([midcap.DEFAULTS[k] for k in kljucevi], [universe.config()[k] for k in kljucevi])
        self.assertLessEqual(max(self.c["c15_every_h"], self.c["c15_every_h_top"]), 240)      # 1,000 bars of 15 minutes are 10 days
        po_tokenu = sum(24 / self.c[k] for k in ("c15_every_h_top", "c1h_every_h", "c1d_every_h"))
        self.assertGreater(self.c["gt_day"], 1.25 * 150 * po_tokenu)                             # enough for 150 coins and for those that jump

    def test_87_coins_a_quiet_day_like_every_other(self):
        """Every coin was filled within the last six hours. Hour by hour for 16 days: no hole, and the page of a coin always has a daily series that is
        fresh enough to speak of the last 30 days (it says nothing when the last bar began more than two days ago)."""
        self.tokeni(87)
        bez = 0
        while self.now < T0 + 16 * D:
            self.svijece()
            if self.now % (6 * H) == 420 + 5 * H:
                ctx = podaci.Ctx(self.now, {"midcap": self.baza})
                with mock.patch.object(bogatije.time, "time", lambda: self.now):
                    for m in range(87):
                        px = [(b[0], b[4]) for b in podaci.daily_of(ctx, f"M{m}")]
                        bez += not bogatije.coin_summary("X", px, [], {}, None, "hr").startswith("U zadnjih") or tokenstranica.promjena(px, 2, self.now) is None
                ctx.close()
            self.now += 900
        self.assertEqual(bez, 0)
        rupa = 0
        for t, (_tf, _agg, step, _days) in store.TF.items():
            for m in range(87):
                n, prva, zadnja = self.con.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {t} WHERE token=? AND ts>?", (f"M{m}", T0 - D)).fetchone()
                rupa += (zadnja - prva) // step + 1 - n
        dan = [sum(v for (x, _p, _tf), v in self.n.items() if x == k) for k in range(16)]
        self.assertEqual(rupa, 0)
        self.assertLess(max(dan), 215)
        self.assertLess(sum(dan[4:]) / 12, 175)                                                 # 87 x (24/96 + 24/36 + 24/24) = 167
        self.assertLess(max(dan[4:]) / min(dan[4:]), 1.6)

    def test_a_new_coins_range_starts_with_its_history(self):
        """raspon/posao.py takes the 41 days only when three of their hours also have our own price, and after one day without them it starts
        without that history for good. The first coin was known for weeks before it joined."""
        self.now = T0 + 12 * H
        self.tokeni(10, "N", puni=False)
        self.con.execute("UPDATE tokens SET first_ts=first_ts-20*86400 WHERE mint='N0'")
        pocetak, dana, baza = self.now, {}, os.path.join(self.tmp.name, "raspon.db")
        while self.now < pocetak + 26 * H:
            self.snimka()
            self.svijece()
            if (self.now - pocetak) % H == 0:
                raspon_posao.prolaz(self.now, log=lambda *_a: None, mid_path=self.baza, path=baza)
                con = raspon_store.connect(baza)
                for m, prva in con.execute("SELECT mint, prva_ts FROM stanje WHERE svijeca_n > 0"):
                    dana.setdefault(m, ((self.now - pocetak) / H, (self.now - prva) / D))
                con.close()
            self.now += 900
        self.assertEqual(len(dana), 10)
        self.assertGreater(min(d for _h, d in dana.values()), 40)
        self.assertLessEqual(max(h for h, _d in dana.values()), 7)
        self.assertLess(sum(v for (_d, _p, tf), v in self.n.items() if tf == "hour") / 10, 8)          # two to fill it, then every 5 hours for a day

    def test_a_jump_is_found_within_hours_and_the_quiet_coins_are_asked_as_always(self):
        """The jumps are read out of the hourly candles; who traded in a short one also needs the 15-minute ones by the next morning. Every other coin had
        lost half of its price just before, so its change in 24 hours says nothing."""
        self.tokeni(8, "S")
        self.tokeni(8, "M", od=8)
        skok = T0 // D * D + 2 * D + 9 * H                                                      # up 120 % in three hours, then slowly down again
        dio = lambda t, od, sati: min(1, max(0, (t - skok - od * H) / (sati * H)))              # noqa: E731

        def cijena(pool, t):
            if pool[1] == "M":
                return 1
            return (1 - .5 * dio(t, -14, 10) * (int(pool[2:]) % 2)) * (1 + 1.2 * dio(t, 0, 3) - dio(t, 9, 30))
        self.cijena = cijena
        pct = lambda pool, t: tuple((self.cijena(pool, t) / self.cijena(pool, t - h * H) - 1) * 100 for h in (6, 24))      # noqa: E731
        vidjen, jutro = {}, 0
        while self.now < T0 + 6 * D:
            self.snimka(pct)
            self.svijece()
            if (self.now - T0) % (3 * H) == 0:
                for e in events.market_events({"midcap_db": self.baza}, ins_store.config(), self.now):
                    vidjen.setdefault(e["token"], (self.now, e))
            if self.now // 900 == (skok // D * D + D + 5 * H + 2700) // 900:                      # 06:45 in Zagreb
                for m, (_ts, e) in vidjen.items():
                    ima = {t for (t,) in self.con.execute("SELECT ts FROM c15 WHERE token=?", (m,))}
                    jutro += ima.issuperset(range(e["t0"], e["win_end"], 900))
            self.now += 900
        self.assertEqual(sorted(vidjen), [f"S{i}" for i in range(8)])
        self.assertLess(max(ts for ts, _e in vidjen.values()) - skok - 3 * H, 6 * H)
        self.assertEqual(jutro, 8)
        po = collections.Counter()
        for (_d, p, _tf), v in self.n.items():
            po[p[1]] += v
        self.assertLessEqual(po["M"] / 8, 6 * (24 / 96 + 24 / 36 + 1) + 3)
        self.assertLess(po["S"] / 8, po["M"] / 8 + 14)                                          # a day and a half at both, every 5 hours

    def test_a_day_when_everything_jumps_leaves_the_others_their_turn(self):
        self.tokeni(60)
        while self.now < T0 + 3 * D:
            self.snimka(lambda pool, t: (0, 90))
            self.svijece()
            self.now += 900
        dan = [sum(v for (x, _p, _tf), v in self.n.items() if x == k) for k in range(3)]
        self.assertGreater(min(dan), 0.9 * self.c["gt_day"])                                    # all that is allowed is used
        self.assertLessEqual(max(dan), self.c["gt_day"])
        star = [self.now - ts for (ts,) in self.con.execute("SELECT ts FROM fill_ts WHERE tbl='c1d'")]
        self.assertLess(max(star), 26 * H)                                                       # and still every coin has its day

    def test_the_day_of_the_change_is_not_a_day_without_candles(self):
        """By noon the old pace has asked more often than the new budget allows for the whole day. That is the old budget's account."""
        self.now = T0 // D * D + 12 * H
        self.tokeni(87)
        midcap.kv_put(self.con, "gt:" + midcap._day(self.now), 650)                              # as the code before 28.12. left it
        while self.now % D:
            self.svijece()
            self.now += 900
        self.assertGreater(sum(self.n.values()), 40)                                             # hours and quarter hours of half a day; days are asked after midnight

    def test_our_own_prices_answer_the_copy_question_as_often_as_before(self):
        """A wallet we know only from the webhook: its coins have no price but our own rows. Slower rows with the old tolerance would leave most of its
        buys without a price, and a good wallet would leave the demo's list as "too little data"."""
        korak, po, bez = zadano("MIDCAP_EVERY_S"), {}, 0
        for kasni in kopirljivost.DELAYS:
            tr = []
            for i in range(60):
                t0 = T0 + i * D
                red = [(t, 1 + .3 * min(1, max(0, (t - t0 - 300) / H)), kopija.S_SNAP) for t in range(t0 - 3 * korak + i * korak // 60, t0 + 3 * H, korak)]
                tok = {"sol": kopija.Series(()), "usd": kopija.Series(red), "liq": [(t0, 4e5)], "supply": 1e9}
                ep = kopirljivost._ep(f"T{i}", t0, t0 + 2 * H)
                tr.append(kopirljivost.wallet_trade("W", ep, kasni, tok, 150.0, T0 + 90 * D, fee=0.0125))
                bez += kopija.copy_trade("W", ep, kasni, kopija.PRIMARY[2], tok, 150.0, 0.0125, hi=T0 + 90 * D) is None
            po[kasni] = (kopirljivost.stats(tr)["verdict"], sum(bool(t.get("missed")) for t in tr))
        self.assertEqual({v for v, _n in po.values()}, {"kopirljivo"}, po)
        self.assertLessEqual(max(n for _v, n in po.values()), 21)                                # 20 of 60 while the rows came every 90 s
        self.assertEqual(bez, 0)                                                                  # the replay that picks the demo's exit misses none, as before
        self.assertEqual(cekanje.TOL_S, 60)                                                       # that measurement keeps the rules it was announced with


class Bnb(unittest.TestCase):
    """The pass stays at every 3 hours for its free sources; the paid candles go to the coins that moved."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = bnb_store.connect(os.path.join(self.tmp.name, "bnb.db"))
        self.addCleanup(self.con.close)
        self.c, self.now, self.asked, self.chg = bnb_store.config(), T0, [], {}
        p = mock.patch.object(pumpe.izvor, "ohlcv", self.ohlcv)
        p.start()
        self.addCleanup(p.stop)

    def coin(self, t, read=None):
        self.con.execute("INSERT INTO bnb_tokens (chain, token, symbol, pool, dex, quote, mcap, liq, vol24, seen_ts, candles_ts, meme) "
                         "VALUES (?,?,?,?,'d','q',5e6,1e5,1e5,?,?,1)", (bnb_store.CHAIN, t, t, "p" + t, T0, read))

    def ohlcv(self, pool, tok, res, limit=0, before=None):
        """Every day doubles inside the day, so the hourly candles are always wanted."""
        self.asked.append((self.now, tok, res, bool(before)))
        s, top = STEP[res], min(before or 10 ** 11, self.now) // STEP[res] * STEP[res]
        return [(t, 1.0, 2.0, 1.0, 1.0, 1e6) for t in range(top - (limit - 1) * s, top + s, s)]

    def passes(self, days):
        end = self.now + days * D
        while self.now < end:
            if self.chg is not None:
                pumpe.spremi_stanje(self.con, {t: {"chg24": v} for t, v in self.chg.items()}, self.now)
            pumpe.build(self.con, self.c, self.now, gt_budget=120)
            self.now += 3 * H

    def n(self, tok, res="day"):
        return [ts for ts, t, r, _b in self.asked if t == tok and r == res]

    def test_a_coin_that_moved_is_read_at_once_a_quiet_one_every_three_days(self):
        for i in range(12):
            self.coin(f"q{i}", T0 - i * H)
        self.coin("novi")
        self.passes(3)
        self.assertEqual({len(self.n(f"q{i}")) for i in range(12)}, {1})
        self.assertGreater(len({self.n(f"q{i}")[0] for i in range(12)}), 6)
        self.assertEqual(self.n("novi")[0], T0)
        self.asked.clear()
        self.chg, od = {"q0": -31.0, "q1": 60.0, "q2": 24.0}, self.now
        self.passes(3)
        self.assertEqual([len(self.n(t)) for t in ("q0", "q1", "q2")], [4, 4, 1])      # every 21 h while it moves, not every pass
        self.assertLessEqual(self.n("q1")[0], od + 21 * H)
        self.chg = None                                                                 # the free source is silent: an old reading is no move
        self.now += D
        self.asked.clear()
        self.passes(3)
        self.assertEqual(len(self.n("q1")), 1)

    def test_the_hours_we_already_hold_are_not_asked_again(self):
        self.coin("a")
        self.passes(6)
        drugi = [ts for ts, _t, r, before in self.asked if r == "hour" and before]
        self.assertEqual(drugi, [T0])
        ts = [x[0] for x in self.con.execute("SELECT ts FROM bnb_candles WHERE res='1h' ORDER BY ts")]
        self.assertEqual({b - a for a, b in zip(ts, ts[1:])}, {H})
        self.assertLessEqual(ts[0], T0 - 45 * D + H)

    def test_the_lists_every_forty_hours_the_free_values_every_pass(self):
        lista, slobodno = [], []
        with mock.patch.multiple(pumpe, discover=lambda *a, **k: lista.append(a[2]) or (0, 0), osvjezi=lambda *a, **k: slobodno.append(a[2]) or (0, 0)), \
                mock.patch.object(bnb_run.chain, "fill_prices", lambda *a: 0), mock.patch.object(bnb_run.klasa, "run", lambda *a: ({}, {})), \
                mock.patch.object(bnb_run.klasa, "funnel_line", lambda f: ""):
            while self.now < T0 + 7 * D:
                bnb_run.fill(self.con, self.c, self.now, bnb_store.Clock(None), log=lambda *a: None, kind="pass", gt_budget=120)
                self.now += 3 * H
        self.assertEqual((len(lista), len(slobodno)), (4, 52))
        self.assertEqual(zadano("BNB_EVERY_S"), 3 * H)      # slower loses the followed wallets' buys: bnb/prati.py catches up 3 hours


class Influenceri(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.con = kol_store.connect(os.path.join(self.tmp.name, "kol.db"))
        self.addCleanup(self.con.close)
        self.now, self.asked, self.busy, self.tiho, self.boosts = T0, [], None, False, 0
        for p in (mock.patch.object(http, "get_json", self.get_json), mock.patch.object(trending, "fetch_boosts", self.boost),
                  mock.patch.object(run_kol.time, "gmtime", lambda t=None: REAL_GMTIME(self.now if t is None else t))):
            p.start()
            self.addCleanup(p.stop)

    def boost(self):
        self.boosts += 1
        return []

    def get_json(self, url, params=None, **_k):
        self.asked.append((self.now, url.rsplit("/", 1)[1], params["page"]))
        if self.busy and self.busy(params["page"]):
            if self.tiho:
                return None
            raise OSError("429")
        return {"data": [{"attributes": {"name": "A / SOL", "fdv_usd": "50000", "address": "p", "volume_usd": {"h24": "9"}},
                          "relationships": {"base_token": {"data": {"id": f"solana_{url[-9:]}{params['page']}{self.now}"}}}}]}

    def rounds(self, n):
        """The first two steps of run_kol.cmd_search, as it calls them."""
        cfg = run_kol.config()
        for _ in range(n):
            with mock.patch("hype.apify.enabled", lambda: True), mock.patch.object(run_kol, "print", lambda *a, **k: None, create=True), \
                    mock.patch("kol.novcanici_x.search", side_effect=KeyboardInterrupt):      # the paid steps after them are not run
                try:
                    run_kol.cmd_search(None, self.con, cfg)
                except KeyboardInterrupt:
                    pass
            self.now += 2400

    def test_the_two_lists_once_a_utc_day_the_free_one_every_round(self):
        self.rounds(36 * 3)                                      # three days, a round every 40 minutes
        dani = collections.Counter(ts // D for ts, _u, _p in self.asked)
        self.assertEqual(sorted(dani.values()), [13, 13, 13])
        self.assertEqual(self.boosts, 36 * 3)
        self.assertEqual([self.con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("trending", "graduates")], [9, 15])     # one new coin a page

    def test_half_an_answer_is_kept_and_asked_for_again(self):
        """A refusal is an error; while another job holds the shared address http.get_json answers None without one."""
        redaka = lambda: self.con.execute("SELECT COUNT(DISTINCT token) FROM trending").fetchone()[0]      # noqa: E731
        for dan, self.tiho in enumerate((False, True)):
            self.now, self.busy, prije = T0 + dan * D, lambda page: page == 2, redaka() if dan else 0
            self.rounds(2)
            self.assertEqual(redaka() - prije, 4 if self.tiho else 2)      # of both rounds: the first page, and after a silent one the third too
            self.busy, prije = None, redaka()
            self.rounds(1)
            self.assertEqual(redaka() - prije, 3)
            self.asked.clear()
            self.rounds(1)
            self.assertEqual(self.asked, [])

    def test_the_minute_check_rests_half_an_hour_when_nothing_waits(self):
        cfg = {"minute": run_kol.config()["minute"]}
        spava = []

        def sleep(s):
            spava.append(s)
            if len(spava) > 1:
                raise KeyboardInterrupt
        prazan = {"x": [], "tg": [], "wallets": []}
        with mock.patch.dict(os.environ, {"MINUTE_DB": os.path.join(self.tmp.name, "minute.db")}), mock.patch.object(kol_store, "ro", side_effect=[None, mock.Mock()]), \
                mock.patch.multiple(minute, _social=lambda *a: False, hot=lambda *a: prazan), mock.patch("kol.preskoceni.maybe_run", lambda *a, **k: None):
            with self.assertRaises(KeyboardInterrupt):
                minute.loop(cfg, log=lambda *a, **k: None, sleep=sleep, fetch=lambda *a: None)
        self.assertEqual(spava, [120, 1800])                     # without kol.db it looks again soon


MEME = ("veliki", "minute", "bondanja", "midcap", "bnb", "kol", "dugo", "valovi", "velikipovijest", "nov_posao")


class Udio(unittest.TestCase):
    """The memecoins' part of the CoinGecko key: all of them together, the tracker included, and macro never refused."""
    D0 = TK.utc(2026, 12, 29)

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for k in TK.ENV + ("CG_MEME_UDIO", "CG_BACKFILL_RESERVE"):
            os.environ.pop(k, None)

    def ask(self, st, job, now, cap, najvise=10 ** 6):
        """As many calls as the rule lets this job make now."""
        n = 0
        while n < najvise and (http._tracker_asks(st, now, cap) if job == "bondanja" else http.cg_allow(st, job, now, cap))[0]:
            st["n"] += 1
            st["jobs"][job] = st["jobs"].get(job, 0) + 1
            n += 1
        return n

    def test_greedy_memecoins_all_day_and_macro_is_never_refused(self):
        for cap in (1306, 3064):
            for bondanja in (False, True):
                st, dobio = http._cg_blank("x"), 0
                st["hold"] = self.D0 if bondanja else 0
                for m in range(0, 1440, 10):
                    now = self.D0 + m * 60
                    for job in MEME[bondanja and 2:]:                         # while the tracker runs its own live jobs ask for little
                        if job != "bondanja" or bondanja:
                            self.ask(st, job, now, cap)
                    self.assertLessEqual(http.meme_n(st), 0.5 * http.allowance(cap, now) + 1, m)
                    if m % 60 == 50:                                          # at the end of each hour, when the others have had their turn
                        zeli = int(cap / 48) - 1                              # nearly all that is left of this hour
                        dobio += self.ask(st, ("makro", "projekti", "likvidacije")[m // 60 % 3], now, cap, zeli)
                        self.assertEqual(dobio, (m // 60 + 1) * zeli, (cap, m))
                self.assertGreater(http.meme_n(st), 0.45 * cap)               # their part is theirs, almost all of it
                if bondanja:
                    self.assertGreater(st["jobs"]["bondanja"], 0.97 * http.cg_tracker_cap(cap))
                self.assertLessEqual(st["n"], cap)

    def test_macro_has_the_whole_day_and_the_others_what_it_leaves(self):
        now, cap = self.D0 + 23 * H + 1800, 3000
        st = http._cg_blank("x")
        self.assertEqual(self.ask(st, "makro", now, cap), 3000)
        self.assertEqual([self.ask(st, j, now, cap) for j in MEME], [0] * len(MEME))
        st = http._cg_blank("x")
        self.ask(st, "makro", now, cap, 2000)
        self.assertEqual(self.ask(st, "veliki", now, cap), 1000)

    def test_the_order_inside_their_part_is_that_of_a_key_half_as_big(self):
        """Noon of a day of 3,000 calls: the memecoins have 1,500, and 750 of them belong to the minutes gone. What macro has spent changes nothing."""
        cap, now = 3000, self.D0 + 12 * H

        def st(**jobs):
            return {**http._cg_blank("x"), "n": sum(jobs.values()), "jobs": jobs, "hold": now, "late": now, "prev": {"prio": 400}}
        for makro in (0, 300):
            tracker = [http.cg_tracker_allow(st(makro=makro, veliki=v, bondanja=400), now, cap) for v in (349, 350)]
            self.assertEqual(tracker, [(True, ""), (False, http.TRACKER_WAITS)])                 # 750 by now, the live jobs first
            ostali = [http.cg_allow(st(makro=makro, veliki=v, bondanja=400), "midcap", now, cap)[0] for v in (166, 167)]
            self.assertEqual(ostali, [True, False])                                               # 183 fewer: the tracker is that far behind its own line (583)
            self.assertEqual(http.cg_tracker_part(st(makro=makro, veliki=600, bondanja=100), cap, now), 700)      # 1,500 less 600 so far and half of yesterday's 400

    @mock.patch("longtail.kljuc.uzorak", lambda: 0.1)       # while the tracker follows every graduation a lower part is refused (tests/test_uzorak_offline.py)
    def test_the_setting_only_lowers_it_and_one_switches_it_off(self):
        for x, y in (("0.2", .2), ("0", 0), ("0.5", .5), ("0.7", .5), ("1", 1), ("2", .5), ("-1", .5), ("abc", .5), ("", .5), ("nan", .5)):
            os.environ["CG_MEME_UDIO"] = x
            self.assertEqual(http.cg_udio(), y, x)
        os.environ["CG_MEME_UDIO"] = "0"
        self.assertEqual(self.ask(http._cg_blank("x"), "veliki", self.D0 + 12 * H, 3000), 0)

    def test_a_refused_memecoin_call_goes_to_the_free_address_and_is_counted_there(self):
        gt = http.GT_BASE + "/networks/solana/pools/P1/ohlcv/hour"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(http, "GATE_DIR", d), mock.patch.object(http, "_now", lambda: self.D0 + 12 * H):
            os.environ.update(DATA_DIR=d, COINGECKO_API_KEY="test", CG_DAILY_CALLS="24")
            put = collections.Counter()
            for job in ("veliki", "makro"):
                with http.cg_job_as(job):
                    for _ in range(12):
                        put[job, http._cg_route(gt, None)[0].startswith("https://pro-api.")] += 1
            self.assertEqual(put, {("veliki", True): 7, ("veliki", False): 5, ("makro", True): 6, ("makro", False): 6})     # 13 by now: 6.5 and the rest
            st = http._cg_read()
            self.assertEqual((st["jobs"], st["free"]), ({"veliki": 7, "makro": 6}, {"veliki": 5, "makro": 6}))
            self.assertIn("memecoini 7 od 6", http.cg_hour_line())


class DanPromjene(TK.Base):
    """31 December 23:00 UTC: the tracker moves to this key in the last hour of a month that is nearly used up. The clock is stopped and moved
    by the minute; the day file, the plan's reading and the tracker are the real ones."""
    NOW = TK.CUT

    def test_the_last_hour_of_the_year_and_the_first_ones_of_the_next(self):
        os.environ.pop("CG_MEME_UDIO", None)
        http._cg_account_save({"ts": self.t, "tried": self.t, "credit": 100_000, "used": 94_600, "remaining": 5_400, "day": "2026-12-31", "n_at": 906})
        self.assertEqual(http.cg_cap(), 1306)                                     # 5,400 + 906 less the reserve, one day left
        self.day(midcap=170, veliki=60, velikipovijest=43, bnb=60, kol=13, dugo=279, makro=280)         # the memecoins have used all of their part
        self.assertEqual(http.meme_n(http._cg_read()), 625)
        own, po_satu, odbijen = self.own(), {}, 0
        for i in range(60):                                                       # 20 graduations an hour, as many as in December
            self.node.add(f"s{i}", self.t + 60 + i * 180, f"P{i}")
        kraj = self.t + 11 * H                                                    # a price that came late is read from the candles of its first six hours
        while self.t < kraj:
            for job, svakih in (("midcap", 8), ("velikipovijest", 30), ("bnb", 20), ("veliki", 25), ("minute", 60), ("dugo", 40)):
                if self.t // 60 % svakih == 0:
                    http._cg_take(job=job)
            if self.t // 60 % 60 == 7:                                            # a macro pass asks for all its series at once
                odbijen += sum(not http._cg_take(job=j) for j in ("makro",) * 6 + ("projekti",) * 15 + ("likvidacije",) * 2)
            own.step(self.t)
            st, cap = http._cg_read(), http.cg_cap()
            self.assertLessEqual(http.meme_n(st), 0.5 * http.allowance(cap, self.t) + 1, time.gmtime(self.t))
            po_satu[self.t // H] = (cap, st["jobs"].get("bondanja", 0))
            self.t += 60
        self.assertEqual(odbijen, 0)
        sati = [po_satu[k] for k in sorted(po_satu)]
        self.assertEqual([c for c, _n in sati], [1306] + [3000] * 10)             # January: no reading of its own month yet
        self.assertGreater(sati[0][1], 5)                                         # it reads in the very first hour, though the part was used up to it
        self.assertGreater(sati[3][1], 30)
        g = self.q("SELECT COUNT(*), SUM(price0 IS NULL) FROM pools WHERE pool LIKE 'P%'")[0]
        self.assertEqual((g[0], g[1]), (60, 0))                                   # every graduation of these hours has its price


def izvor(uvjet=lambda p: True):
    """{path: text} of our own .py files, without the tests."""
    out = {}
    for d, mape, imena in os.walk(ROOT):
        mape[:] = [m for m in mape if m[0] != "." and m not in ("node_modules", "__pycache__", "output", "tests")]
        for i in imena:
            p = os.path.relpath(os.path.join(d, i), ROOT)
            if i.endswith(".py") and uvjet(p):
                with open(os.path.join(d, i), encoding="utf-8", errors="ignore") as f:
                    out[p] = f.read()
    return out


class Skupine(unittest.TestCase):
    """One table: whose is a job. A new job without a group fails here."""

    def test_every_job_that_is_started_is_in_exactly_one_group(self):
        kod = "\n".join(re.sub(r"\s#\s.*", "", r) for r in START.splitlines() if not r.lstrip().startswith("#"))
        naredbe = [["python3"] + m.split() for m in re.findall(r"python3 ([^;|&>()\"']*)", kod) if m.strip()]
        self.assertGreater(len(naredbe), 60)
        naredbe += [j[2][0] for j in run_sched.JOBS + run_sched.VAL2] + list(run_sched.RETIRED.values())
        naredbe += [s.split() + list(w[:1]) for _n, s, w, _r, _z in cpuguard.PROCESSES if s != "posao.py"]       # posao.py: its folder says whose it is
        self.assertEqual({" ".join(n) for n in naredbe if skupine.ime(n) not in skupine.GRUPA}, set())
        imena = [n for popis in skupine.GRUPE.values() for n in popis.split()]
        self.assertEqual([n for n, k in collections.Counter(imena).items() if k > 1], [])

    def test_the_names_of_both_budgets_are_in_it_and_macro_means_the_same(self):
        kod = "\n".join(izvor().values())
        kljuc = set(re.findall(r"""(?:set_cg_job|cg_job_as|cg_take_strict)\(["'](\w+)["']\)""", kod)) | set(http.CG_PRIORITY + http.CG_BACKFILL + http.CG_NEVER) | {http.CG_TRACKER, "racun"}
        self.assertLess({"projekti", "midcap", "provjera", "makro"}, kljuc)
        x = set(re.findall(r"""cat=["']\w+["'],\s*job=["'](\w+)["']""", kod)) | set(xbudzet.APIFY_X) | {"kol", "ekipa", "insajderi", "makroinf"}
        self.assertLess({"moc", "x_makro"}, x)
        self.assertEqual({n for n in kljuc | x if n not in skupine.GRUPA}, set())
        self.assertEqual({n for n in kljuc if skupine.grupa(n) == "makro"}, set(http.MAKRO_POSLOVI))
        self.assertEqual(skupine.grupa("nesto_novo"), "meme")

    def test_the_name_of_a_command_and_of_a_label(self):
        for w, n in ((["/usr/bin/python3", "/app/raspon/posao.py", "prolaz"], "raspon"), (["python3", "prognoza/posao.py", "prolaz"], "prognoza"),
                     (["python3", "run_kol.py", "minute-loop"], "minute"), (["python3", "run_kol.py", "loop", "--every", "20"], "kol"),
                     (["python3", "-m", "ops.heavy", "--prio", "--night", "run_makroinf.py", "noc"], "makroinf"), (["python3", "-m", "ops.heavy"], "heavy"),
                     (["python3", "-m", "bondmodel.posao", "run"], "bondmodel"), (["python3", "-c", "import x"], "python"), ("gradnja stranice".split(), "gradnja"),
                     ("arhiva (VACUUM hype.db)".split(), "arhiva"), (["apify_x_makro"], "x_makro"), ([], "python")):
            self.assertEqual(skupine.ime(w), n, w)

    def test_nothing_but_the_counting_and_the_cost_line_knows_of_it(self):
        """The demo, the shadow book, the copying, the scores and the notices choose by nothing of this, and no page shows it."""
        rx = re.compile(r"ops[./]skupine|from ops import [^\n]*\bskupine\b|udio_h|daily\.udjeli|cg_udio|CG_MEME_UDIO")
        self.assertEqual({p for p, t in izvor().items() if rx.search(t)},
                         {"ops/skupine.py", "ops/heavy.py", "ops/cpuguard.py", "usage/daily.py", "event_calendar/http.py"})


class Mjerenje(unittest.TestCase):
    """Seconds under the lock and of the processor, by job, and the day's shares in the cost line."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.baza = os.path.join(self.tmp.name, "usage.db")
        env = mock.patch.dict(os.environ, {"USAGE_DB": self.baza})
        env.start()
        self.addCleanup(env.stop)
        for k in ("XBUDZET_DB", "DATA_DIR", "CG_MEME_UDIO"):
            os.environ.pop(k, None)

    def redci(self, resurs):
        con = sqlite3.connect(self.baza)
        try:
            return {(s, p): round(k, 3) for s, r, p, k in con.execute("SELECT * FROM udio_h") if r == resurs}
        finally:
            con.close()

    def test_the_lock_is_cut_at_the_full_hours_and_added_up(self):
        h0 = T0 // H * H
        self.assertTrue(skupine.brava("run_veliki.py nauceno", h0 + 3000, h0 + 2 * H + 60))
        self.assertTrue(skupine.brava("run_veliki.py night", h0 + 100, h0 + 160))
        self.assertEqual(self.redci("brava"), {(h0, "veliki"): 660, (h0 + H, "veliki"): 3600, (h0 + 2 * H, "veliki"): 60})

    def test_every_locked_job_is_written_after_it_let_go(self):
        with mock.patch.object(heavy, "LOCK", os.path.join(self.tmp.name, "brava")):
            zapis = []

            def brava(oznaka, od, do=None):
                with open(heavy.LOCK, "a") as f:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)                                # raises if the job still held the lock
                zapis.append(oznaka)
            with mock.patch.object(skupine, "brava", brava):
                heavy.run([sys.executable, "-c", "pass", os.path.join(ROOT, "raspon", "posao.py"), "prolaz"])
            self.assertEqual(zapis, ["-c pass raspon/posao.py prolaz"])
            with mock.patch.object(skupine, "brava", side_effect=ValueError), heavy.slot(label="x"):      # it never stops a job
                pass
            baza = sqlite3.connect(self.baza)
            baza.execute("BEGIN EXCLUSIVE")                                                     # somebody else is writing
            t = time.monotonic()
            with heavy.slot(wait=0, label="gradnja stranice") as got:
                self.assertTrue(got)
            self.assertLess(time.monotonic() - t, 0.5)                                          # a page does not wait for the account
            baza.close()
            for x in threading.enumerate():
                if x is not threading.current_thread():
                    x.join(5)
            self.assertEqual([p for _s, p in self.redci("brava")], ["gradnja"])

    def test_no_disk_or_a_busy_one_costs_nothing(self):
        red = [(T0, "brava", "x", 1.0)]
        con = sqlite3.connect(self.baza)
        self.addCleanup(con.close)
        con.execute(skupine.SCHEMA)
        con.execute("BEGIN IMMEDIATE")
        with mock.patch.object(skupine, "CEKAJ_S", 0.05):
            self.assertFalse(skupine.upisi(red))
        con.rollback()
        self.assertTrue(skupine.upisi(red))
        os.environ.pop("USAGE_DB")
        self.assertFalse(skupine.upisi(red))

    def proces(self, pid, naredba, otkucaja, start=7):
        d = os.path.join(self.tmp.name, "proc", str(pid))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "stat"), "w") as f:
            f.write(f"{pid} (python3) S " + " ".join(["0"] * 10 + [str(otkucaja), "0"] + ["0"] * 6 + [str(start)] + ["0"] * 5))
        with open(os.path.join(d, "cmdline"), "wb") as f:
            f.write(b"\0".join(x.encode() for x in naredba) + b"\0")

    def test_the_guard_adds_up_the_seconds_of_each_job(self):
        k = cpuguard.CLK_TCK
        procs = cpuguard.Procs(proc=os.path.join(self.tmp.name, "proc"))
        self.proces(11, ["python3", "/app/run_ui.py"], 5000 * k)                      # it was here before the guard: only what comes now counts
        self.proces(12, ["python3", "/app/raspon/posao.py", "prolaz"], 3 * k)
        procs.scan()
        self.assertEqual(dict(procs.cpu), {})
        self.proces(11, ["python3", "/app/run_ui.py"], 5002 * k)
        self.proces(13, ["python3", "/app/prognoza/posao.py", "prolaz"], 4 * k)      # new since the last look: all of it is new
        self.proces(12, ["python3", "/app/run_dugo.py", "once"], 1 * k, start=9)      # the number of a process that ended goes to another
        procs.scan()
        self.proces(13, ["python3", "/app/prognoza/posao.py", "prolaz"], 5 * k)
        procs.scan()
        self.assertEqual({n: round(s, 3) for n, s in procs.cpu.items()}, {"ui": 2, "prognoza": 5, "dugo": 1})
        g = cpuguard.Guard(procs=procs, log=lambda s: None)
        with mock.patch.object(skupine, "upisi", return_value=False):                 # the database is busy: the seconds wait for the next time
            g._udio()
        self.assertEqual(len(procs.cpu), 3)
        g._udio()
        self.assertEqual(({p: s for (_h, p), s in self.redci("procesor").items()}, dict(procs.cpu)), ({"ui": 2, "prognoza": 5, "dugo": 1}, {}))

    def test_the_guard_writes_every_ten_minutes_and_at_the_end(self):
        sat, upisi = [0.0], []
        procs = mock.Mock(cpu=collections.Counter(dugo=1), proc=self.tmp.name, scan=lambda: [])
        g = cpuguard.Guard(meter=mock.Mock(read=lambda: 5.0, throttled=0, cpus=1, source="x"), procs=procs, clock=lambda: sat[0],
                           sleep=lambda s: sat.__setitem__(0, sat[0] + s), log=lambda s: None)
        with mock.patch.object(skupine, "upisi", lambda r, **k: upisi.append(sat[0]) or False):
            g.run(ticks=1300)
        self.assertEqual([round(x) for x in upisi], [600, 1200, 1300])

    def test_the_days_shares_in_the_cost_line(self):
        od = T0 // D * D                                                              # winter: 01-06 in Zagreb are 00-05 UTC
        redci = [(od + H, "brava", "insajderi", 3600), (od + 2 * H, "brava", "makroinf", 1800), (od + 3 * H, "brava", "health", 600), (od + 12 * H, "brava", "veliki", 9000),
                 (od, "procesor", "midcap", 400), (od + 9 * H, "procesor", "ui", 350), (od + 9 * H, "procesor", "makro", 200), (od + 9 * H, "procesor", "posve_novo", 50),
                 (od - H, "procesor", "midcap", 99999), (od + D, "procesor", "midcap", 99999)]
        self.assertTrue(skupine.upisi(redci))
        d = {"day": "x", "ts": od + 23 * H + 3540, "coingecko": {"kljuc_postavljen": True, "strop": 3000, "po_poslu": {"midcap": 400, "bondanja": 500, "makro": 60, "racun": 4},
                                                                 "besplatno": {"midcap": 70, "makro": 2, "projekti": 1}},
             "xbudzet": {"persist": True, "L": 1.0, "poslovi": {"ostatak": {"apify_x_makro": 0.3, "makroinf": 0.1}, "otkrivanje": {"apify_x_influenceri": 0.12, "discover": 0.06}}}}
        u = daily.udjeli(d)
        self.assertEqual(u, {"poziva": {"meme": 900, "od": 3000}, "makro_bez_kljuca": 3, "x": {"meme": 0.18, "od": 1.0}, "noc": {"meme": 60.0, "od": 100.0, "zajednicko": 10.0},
                             "procesor": {"meme": 450.0, "od": 1000.0, "zajednicko": 350.0}, "bez_grupe": ["posve_novo"]})
        self.assertIn(" | memecoini: poziva 30 od 100 dopuštenih (900 od 3.000), noći 60 od 100 minuta brave, X 0,18 od 1,00 $, procesora 45 od 100 (zajedničko 35); "
                      "makro bez ključa 3 poziva; bez grupe (ops/skupine.py): posve_novo", daily.line({**d, "udjeli": u}))
        os.environ["USAGE_DB"] = os.path.join(self.tmp.name, "nema.db")               # nothing counted: what is not known is not said
        u = daily.udjeli({**d, "coingecko": {}, "xbudzet": {"greska": "x"}})
        self.assertEqual((u, daily.udjeli_dio(u)), ({"bez_grupe": []}, ""))

    def test_macro_asks_for_the_lock_first_at_night(self):
        prvi = re.findall(r"ops\.heavy ((?:--\w+ )*--night )(\S+ \S+)", "\n".join(r for r in START.splitlines() if not r.startswith("#")))
        self.assertGreater(len(prvi), 8)
        self.assertEqual([c for z, c in prvi if "--prio" in z], ["run_makroinf.py noc"])


if __name__ == "__main__":
    unittest.main()
