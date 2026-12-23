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


def liq(lo=0.0, sh=0.0):
    rows = {T0 + i * H: (3e5, 3e5) for i in range(N)}
    rows[T0 + (MOVE + 1) * H] = (lo or 3e5, sh or 3e5)
    return {"h": rows, "seen": set(rows)}


def rep(K, **kw):
    a = dict(oi=oi(), liq=liq(), fund=0.0001, ma200=60000.0,
             prem=[(T0 + i * H + 900, -0.001) for i in range(N)])
    a.update(kw)
    return B.build(K, NOW, **a)


def words(d, lang, now=NOW):
    return re.sub(r"<[^>]+>", " ", U.card(lang, d, now))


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
        self.assertIn("prisiljeni prodavati", words(d, "hr"))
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
        self.assertIsNone(rep(candles(1, .62), liq={"h": {}, "seen": set()})["liq"])
        with self.assertRaises(ValueError):
            B.build(candles()[:-6], NOW)

    def test_coinbase_against_its_own_normal(self):
        self.assertEqual(rep(candles(1, .62))["prem"], "same")       # a steady minus is normal
        p = [(T0 + i * H + 900, -0.001 + (0.0006 if i >= MOVE else 0)) for i in range(N)]
        self.assertEqual(rep(candles(1, .62), prem=p)["prem"], "up")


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
        head = U.head_text(d, U.T["hr"])
        self.assertNotIn("kasne", words(d, "hr", NOW + 2 * H))
        late = words(d, "hr", NOW + 4 * H)
        self.assertIn("Podaci kasne", late)
        self.assertIn(head, late)
        old = words(d, "hr", NOW + 13 * H)
        self.assertNotIn(head, old)
        self.assertNotIn("Što bi moglo", old)

    def test_next(self):
        w = words(CASES["calm"](), "hr")
        self.assertIn("smjer ne znamo", w)
        self.assertNotIn("n = ", w)
        d = CASES["spot"]()
        self.assertRegex(words(d, "hr"), r"n = \d+")
        d["hist"]["first"] = {"n": 7, "ext": 5, "start": 2, "none": 0, "both": 0}
        self.assertIn("Premalo slučajeva za postotak (n = 7)", words(d, "hr"))
        slow = rep(candles(1, .62, size=.04))
        self.assertIsNone(slow["hist"])
        self.assertIn("nije bio dovoljno nagao", words(slow, "hr"))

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
                if f.endswith(".py") and top not in ok:
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotIn("btcminuta", fh.read(), f)


if __name__ == "__main__":
    unittest.main()
