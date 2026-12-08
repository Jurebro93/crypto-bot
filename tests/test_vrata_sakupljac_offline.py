"""The quality gate in the midcap collector (8.12., audit liste-2, app-a-1, app-a-4): a token that does not trade or
has a thin pool is hidden at once, leaves the 90-second polling after its grace, is re-checked slowly and returns by
itself; nothing is deleted; the demo's universe is exactly what its own rule gives. No network."""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import vrata  # noqa: E402
from veliki import live, midcap, universe  # noqa: E402
from tests.test_fokus_midcap_offline import NOW, pair  # noqa: E402

H = 3600
QUIET = dict(log=lambda s: None)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mdb = os.path.join(self.tmp.name, "midcap.db")
        env = {"MIDCAP_DB": self.mdb, "VELIKI_DB": os.path.join(self.tmp.name, "v.db"),
               "KVALITETA_DB": os.path.join(self.tmp.name, "kvaliteta.db")}
        self.asked = []
        self.pairs = {}

        def dex(mints):
            self.asked.append(list(mints))
            return [p for m in mints for p in self.pairs.get(m, [])]
        for p in (mock.patch.dict(os.environ, env), mock.patch.dict(midcap.FETCH, {"dex_tokens": dex}, clear=True),
                  mock.patch.object(midcap, "_archived", lambda: frozenset())):
            p.start()
            self.addCleanup(p.stop)
        midcap._MEM["ts"] = 0.0
        vrata._SVJEZA.update(path=None, at=0.0, ts=None)
        self.addCleanup(lambda: vrata._SVJEZA.update(path=None, at=0.0, ts=None))
        self.c = midcap.config()
        self.con = midcap.connect(self.mdb)
        self.addCleanup(self.con.close)

    def put(self, mint, sym, liq, mcap, vol, **kw):
        self.pairs[mint] = [pair(mint, sym, liq, mcap, vol=vol, **kw)]

    def snap(self, now, cand=None):
        self.asked.clear()
        return midcap.snapshot(self.con, self.c, now, {m: {"jup": 1} for m in (cand or [])}, **QUIET)

    def row(self, mint):
        r = self.con.execute("SELECT t.member, t.why, t.out_since, v.kod, v.ts, v.chk, t.mcap, t.liq, t.vol24 FROM tokens t "
                             "LEFT JOIN vrata v ON v.mint = t.mint WHERE t.mint=?", (mint,)).fetchone()
        return dict(zip(("member", "why", "out_since", "vrata", "vrata_ts", "vrata_chk", "mcap", "liq", "vol24"), r)) if r else None

    def flags(self, member):
        return dict(self.con.execute("SELECT t.mint, v.kod FROM tokens t LEFT JOIN vrata v ON v.mint = t.mint "
                                     "WHERE t.member=?", (member,)))

    def members(self):
        return {x["mint"] for x in midcap.members(self.mdb)}

    def asked_mints(self):
        return {m for call in self.asked for m in call}


class Clanstvo(Base):
    def test_owner_example_leaves_tracking_and_returns_by_itself(self):
        self.put("OKAY", "OKAY", 400_000, 30e6, 1e6)
        self.put("DEAD", "DEAD", 400_000, 118e6, 1e6)                    # healthy at first: an ordinary member
        r = self.snap(NOW, ["OKAY", "DEAD"])
        self.assertEqual((r["members"], r["joined"]), (2, 2))
        self.assertIsNone(self.row("DEAD")["vrata"])
        # "likvidnost 30.000, market cap 118 milijuna i 0 voljoma"
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        self.snap(NOW + 90)
        d = self.row("DEAD")
        self.assertEqual((d["member"], d["vrata"]), (1, vrata.BEZ_TRGOVANJA))   # hidden at once, polled in its grace
        self.assertEqual(d["why"], "izvan praćenja: bez_trgovanja")
        self.assertEqual((d["liq"], d["vol24"]), (30_000, 0))                    # the row shows the token as it is
        n_snap = self.con.execute("SELECT COUNT(*) FROM snap").fetchone()[0]
        self.snap(NOW + 5 * H)
        self.assertEqual(self.row("DEAD")["member"], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM snap").fetchone()[0], n_snap + 2)
        r = self.snap(NOW + 90 + 6 * H)
        d = self.row("DEAD")
        self.assertEqual((d["member"], d["vrata"], r["left"], r["vrata_out"]), (0, vrata.BEZ_TRGOVANJA, 1, 1))
        self.assertEqual(d["vrata_ts"], NOW + 90)                                # since when
        self.assertEqual(self.members(), {"OKAY"})
        # no longer polled every pass
        self.snap(NOW + 6 * H + 180)
        self.assertEqual(self.asked_mints(), {"OKAY"})
        # nothing was deleted: its snap rows and its token row are still there
        tid = self.con.execute("SELECT id FROM tokens WHERE mint='DEAD'").fetchone()[0]
        self.assertGreater(self.con.execute("SELECT COUNT(*) FROM snap WHERE id=?", (tid,)).fetchone()[0], 2)
        # the slow re-check asks for it again; still dead: it stays out
        r = self.snap(NOW + 7 * H)
        self.assertIn("DEAD", self.asked_mints())
        self.assertEqual(r["vrata_checked"], 1)
        self.assertEqual(self.row("DEAD")["member"], 0)
        self.snap(NOW + 7 * H + 90)
        self.assertNotIn("DEAD", self.asked_mints())                             # not before the next slow re-check
        # it trades again: back by itself at the next slow re-check, with no flag
        self.put("DEAD", "DEAD", 400_000, 118e6, 1e6)
        r = self.snap(NOW + 7 * H + 1800)
        d = self.row("DEAD")
        self.assertEqual((d["member"], d["vrata"], d["why"], d["out_since"], r["joined"]), (1, None, None, None, 1))
        self.assertEqual(self.members(), {"OKAY", "DEAD"})

    def test_new_dead_candidate_is_known_but_never_polled_every_pass(self):
        self.put("OKAY", "OKAY", 400_000, 30e6, 1e6)
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        r = self.snap(NOW, ["OKAY", "DEAD"])
        self.assertEqual(r["members"], 1)
        d = self.row("DEAD")
        self.assertEqual((d["member"], d["vrata"]), (0, vrata.BEZ_TRGOVANJA))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM snap").fetchone()[0], 1)
        self.snap(NOW + 90)
        self.assertEqual(self.asked_mints(), {"OKAY"})
        self.snap(NOW + 1800)
        self.assertEqual(self.asked_mints(), {"OKAY", "DEAD"})
        s = vrata.stanje("DEAD", path=self.mdb)
        self.assertEqual((s["poznat"], s["pracen"], s["prikaz"], s["kod"]), (True, False, False, vrata.BEZ_TRGOVANJA))
        self.assertEqual((s["hr"], s["en"]), vrata.RAZLOG[vrata.BEZ_TRGOVANJA])
        self.assertEqual(s["provjera"], NOW + 1800)
        ok = vrata.stanje("OKAY", path=self.mdb)
        self.assertEqual((ok["pracen"], ok["prikaz"], ok["kod"], ok["hr"]), (True, True, None, ""))

    def test_edge_token_does_not_flap(self):
        self.put("EDGE", "EDGE", 400_000, 30e6, 1e6)
        self.snap(NOW, ["EDGE"])
        self.put("EDGE", "EDGE", 400_000, 30e6, vrata.VOL24 * 0.9)       # just under the floor: inside the band
        for k in range(1, 4):
            self.snap(NOW + 90 * k)
            self.assertIsNone(self.row("EDGE")["vrata"])
        self.put("NOVI", "NOVI", 400_000, 30e6, vrata.VOL24 * 0.9)       # the same numbers do not let a new one in
        self.snap(NOW + 900, ["NOVI"])
        self.assertEqual(self.row("NOVI")["member"], 0)
        self.put("EDGE", "EDGE", 400_000, 30e6, vrata.VOL24 * 0.5)       # clearly under: flagged
        self.snap(NOW + 990)
        self.assertEqual(self.row("EDGE")["vrata"], vrata.BEZ_TRGOVANJA)
        self.put("EDGE", "EDGE", 400_000, 30e6, vrata.VOL24 * 0.9)       # flagged: it needs the full floor to clear
        self.snap(NOW + 1080)
        self.assertEqual(self.row("EDGE")["vrata"], vrata.BEZ_TRGOVANJA)
        self.put("EDGE", "EDGE", 400_000, 30e6, vrata.VOL24 * 1.1)
        self.snap(NOW + 1170)
        e = self.row("EDGE")
        self.assertEqual((e["vrata"], e["out_since"], e["member"]), (None, None, 1))

    def test_one_bad_reading_never_drops_a_token(self):
        self.put("TOK", "TOK", 400_000, 30e6, 1e6)
        self.snap(NOW, ["TOK"])
        self.put("TOK", "TOK", 400_000, 30e6, 12)                        # one shallow pool answered
        self.snap(NOW + 90)
        self.assertEqual(self.row("TOK")["member"], 1)
        self.put("TOK", "TOK", 400_000, 30e6, 1e6)
        self.snap(NOW + 180)
        t = self.row("TOK")
        self.assertEqual((t["member"], t["vrata"], t["out_since"]), (1, None, None))
        self.snap(NOW + 7 * H)                                           # the earlier failure does not count later
        self.assertEqual(self.row("TOK")["member"], 1)

    def test_hard_rule_after_the_gate_makes_it_an_ordinary_left_token(self):
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        self.snap(NOW, ["DEAD"])
        self.put("DEAD", "DEAD", 30_000, 1e6, 0)                         # under the range now
        self.snap(NOW + 1800)
        d = self.row("DEAD")
        self.assertEqual((d["member"], d["vrata"]), (0, None))
        self.assertTrue(d["why"].startswith("MC"))
        self.snap(NOW + 3600)
        self.assertEqual(self.asked_mints(), set())                      # no slow re-check for it any more

    def test_no_answer_keeps_the_token_waiting(self):
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        self.snap(NOW, ["DEAD"])
        self.pairs.pop("DEAD")
        self.snap(NOW + 1800)
        d = self.row("DEAD")
        self.assertEqual((d["member"], d["vrata"], d["vrata_chk"]), (0, vrata.BEZ_TRGOVANJA, NOW + 1800))

    def test_dexscreener_down_keeps_the_recheck_due(self):
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        self.snap(NOW, ["DEAD"])
        with mock.patch.dict(midcap.FETCH, {"dex_tokens": lambda m: (_ for _ in ()).throw(OSError("x"))}):
            midcap.snapshot(self.con, self.c, NOW + 1800, None, **QUIET)
        self.snap(NOW + 1890)
        self.assertEqual(self.asked_mints(), {"DEAD"})

    def test_gate_unreadable_is_fail_safe(self):
        self.put("DEAD", "DEAD", 30_000, 118e6, 0)
        with mock.patch.object(vrata, "ocijeni", side_effect=RuntimeError("x")):
            r = self.snap(NOW, ["DEAD"])
        self.assertEqual(r["members"], 1)                                # as before the gate
        self.assertIsNone(self.row("DEAD")["vrata"])

    def test_request_arithmetic(self):
        for i in range(60):
            self.put(f"OK{i}", f"OK{i}", 400_000, 30e6, 1e6)
        for i in range(31):
            self.put(f"DD{i}", f"DD{i}", 30_000, 118e6, 0)
        before = self.snap(NOW, list(self.pairs))["requests"]
        self.assertEqual(before, 4)                                      # ceil(91 / 30): what every pass used to cost
        self.assertEqual(self.snap(NOW + 90)["requests"], 2)             # ceil(60 / 30)
        self.assertEqual(self.snap(NOW + 1800)["requests"], 4)           # the slow re-check: 60 + 31 once in 30 min

    def test_fdv_only_is_marked(self):
        p = pair("FDV", "FDV", 400_000, 30e6, vol=1e6)
        p["marketCap"] = None
        self.pairs["FDV"] = [p]
        self.put("MC", "MC", 400_000, 30e6, 1e6)
        self.snap(NOW, ["FDV", "MC"])
        got = dict(self.con.execute("SELECT t.mint, COALESCE(v.fdv_only, 0) FROM tokens t LEFT JOIN vrata v "
                                    "ON v.mint = t.mint"))
        self.assertEqual(got, {"FDV": 1, "MC": 0})
        g = universe.group(self.pairs["FDV"])["FDV"]
        f = universe.gate_facts(g)
        self.assertEqual((f["mcap"], f["fdv"]), (None, 30e6))
        self.put("FDV", "FDV", 400_000, 30e6, 1e6)                       # the pool gives a market cap again
        self.snap(NOW + 90)
        self.assertEqual(self.con.execute("SELECT fdv_only FROM vrata WHERE mint='FDV'").fetchone(), (0,))


class DemoIsti(Base):
    """The demo, the researcher and the shadow book take their tokens from live.demo_tokens(): the collector's
    members inside the demo's own floors. The gate must not take one of them away."""

    FIX = [  # mint, symbol, liquidity, market cap, 24 h volume
        ("OKAY", "OKAY", 400_000, 30e6, 1e6),          # passes the gate
        ("THIN", "THIN", 109_400, 117.1e6, 1.9e6),     # thin against its value, but inside the demo's floors
        ("GOLD", "XAUt0", 436_500, 102.4e6, 59_800),   # not a meme, inside the demo's floors
        ("NOEV", "NOEV", 200_000, 20e6, 300_000),      # no meme evidence (fresh class store), inside the floors
        ("DEAD", "DEAD", 30_000, 118e6, 0),            # the owner's example: the demo never took it
        ("LOWV", "LOWV", 300_000, 10e6, 20_000),       # trades a little: under the demo's volume floor
        ("SLOW", "SLOW", 300_000, 10e6, 5_000),        # does not trade
        ("USDX", "USDC", 900_000, 50e6, 5e6),          # a stable: refused by the hard rule, as before
        ("TINY", "TINY", 60_000, 900_000, 1e6),        # under the range, as before
    ]

    def expected(self):
        """What the demo's own rule takes from tokens that pass the collector's hard rules: nothing about the gate."""
        out = set()
        for mint, sym, liq, mc, vol in self.FIX:
            g = universe.group(self.pairs[mint])[mint]
            if universe.data_judge(g, frozenset(), midcap._curve(), self.c["min_mcap"], self.c["max_mcap"],
                                   self.c["min_liq"]) is not None:
                continue
            if liq >= live.DEMO_MIN_LIQ and vol >= live.DEMO_MIN_VOL and not universe.non_meme(sym):
                out.add(mint)
        return out

    def demo(self, now):
        return set(live.demo_tokens(now, path=self.mdb)[0])

    def test_demo_universe_is_exactly_its_own_rule(self):
        for mint, sym, liq, mc, vol in self.FIX:
            self.put(mint, sym, liq, mc, vol)
        # the class store is fresh: "no meme evidence" may fail (the strict mode production runs in)
        vrata.spremi_klase([{"id": "OKAY", "symbol": "OKAY", "tags": ["verified", "meme"]},
                            {"id": "THIN", "symbol": "THIN", "tags": ["verified", "meme"]},
                            {"id": "GOLD", "symbol": "XAUt0", "name": "Tether Gold", "tags": ["verified", "rwa"]},
                            {"id": "NOEV", "symbol": "NOEV", "tags": ["verified"]},
                            {"id": "DEAD", "symbol": "DEAD", "tags": ["verified", "meme"]},
                            {"id": "LOWV", "symbol": "LOWV", "tags": ["verified", "meme"]},
                            {"id": "SLOW", "symbol": "SLOW", "tags": ["verified", "meme"]}], now=NOW)
        want = self.expected()
        self.assertEqual(want, {"OKAY", "THIN", "GOLD", "NOEV"})
        mints = [f[0] for f in self.FIX]
        for now in (NOW, NOW + 90, NOW + 5 * H, NOW + 7 * H, NOW + 30 * H):
            self.snap(now, mints if now == NOW else None)
            self.assertEqual(self.demo(now), want, now - NOW)
        flags = self.flags(1)
        # LOWV trades enough for the gate and too little for the demo: a shown member the demo never took
        self.assertEqual(flags, {"OKAY": None, "LOWV": None, "THIN": vrata.TANKA_LIKVIDNOST, "GOLD": vrata.NIJE_MEME,
                                 "NOEV": vrata.NIJE_MEME})
        out = self.flags(0)
        self.assertEqual(out, {"DEAD": vrata.BEZ_TRGOVANJA, "SLOW": vrata.BEZ_TRGOVANJA})
        self.assertEqual(vrata.stanje("THIN", path=self.mdb)["prikaz"], False)
        self.assertEqual(vrata.stanje("THIN", path=self.mdb)["pracen"], True)

    def test_a_token_that_reaches_the_demo_floors_comes_back(self):
        self.put("THIN", "THIN", 40_000, 117.1e6, 1.9e6)               # thin and under the demo's liquidity floor
        self.snap(NOW, ["THIN"])
        self.assertEqual(self.demo(NOW), set())
        self.put("THIN", "THIN", 109_400, 117.1e6, 1.9e6)              # now inside the demo's floors, still thin
        self.snap(NOW + 90)
        self.assertEqual(self.demo(NOW + 90), set())                   # the one edge: not before the slow re-check
        self.snap(NOW + 1800)
        self.assertEqual(self.demo(NOW + 1800), {"THIN"})
        t = self.row("THIN")
        self.assertEqual((t["member"], t["vrata"]), (1, vrata.TANKA_LIKVIDNOST))   # learned from, still not shown

    def test_demo_floors_are_the_live_module_values(self):
        ctx = midcap._gate_ctx([], NOW)
        self.assertEqual(ctx["demo"], (live.DEMO_MIN_LIQ, live.DEMO_MIN_VOL))
        self.assertTrue(midcap.in_demo_reach("X", 1, 1, None))         # floors unreadable: nothing is dropped
        self.assertFalse(midcap.in_demo_reach("USDC", 1e9, 1e9, ctx["demo"]))


class Cuvanje(Base):
    def test_prune_keeps_candles_of_tokens_the_gate_moved_out(self):
        old = NOW - 40 * 86400
        self.con.execute("INSERT INTO tokens (mint, id, member, out_since, why) VALUES "
                         "('VRATA', 1, 0, ?, 'izvan praćenja: bez_trgovanja')", (old,))
        self.con.execute("INSERT INTO vrata (mint, kod, ts, chk) VALUES ('VRATA', 'bez_trgovanja', ?, ?)", (old, old))
        self.con.execute("INSERT INTO tokens (mint, id, member, out_since, why) VALUES ('STARI', 2, 0, ?, 'MC ispod')", (old,))
        for m in ("VRATA", "STARI"):
            for t in ("c15", "c1h", "c1d"):
                self.con.execute(f"INSERT INTO {t} VALUES (?,?,1,1,1,1,1)", (m, NOW - 3600))
        self.con.commit()
        midcap.prune(self.con, self.c, NOW)
        left = {m: self.con.execute("SELECT COUNT(*) FROM c1h WHERE token=?", (m,)).fetchone()[0] for m in ("VRATA", "STARI")}
        self.assertEqual(left, {"VRATA": 1, "STARI": 0})               # the older rule for range leavers is unchanged

    def test_old_database_gets_its_own_table_and_tokens_stays_as_it_was(self):
        path = os.path.join(self.tmp.name, "staro.db")
        con = sqlite3.connect(path)
        con.executescript("""CREATE TABLE tokens (mint TEXT PRIMARY KEY, id INTEGER UNIQUE, symbol TEXT, pool TEXT, dex TEXT,
            mcap REAL, liq REAL, vol24 REAL, created_ts INTEGER, first_ts INTEGER, last_ts INTEGER, out_since INTEGER,
            src TEXT, trend INTEGER, member INTEGER DEFAULT 0, why TEXT);
            INSERT INTO tokens (mint, id, symbol, member) VALUES ('STARI', 1, 'STARI', 1);""")
        con.commit()
        con.close()
        s = vrata.stanje("STARI", path=path)                           # read before the collector's first pass
        self.assertEqual((s["poznat"], s["pracen"], s["prikaz"]), (True, True, True))
        con = midcap.connect(path)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM vrata").fetchone()[0], 0)
        # the tokens table is not altered: every writer that fills it by position keeps working
        self.assertEqual(len(con.execute("PRAGMA table_info(tokens)").fetchall()), 16)
        con.execute("INSERT INTO tokens VALUES (" + ",".join("?" * 16) + ")",
                    ("NOVI", 2, "NOVI", None, None, 1, 1, 1, None, None, None, None, None, None, 1, None))
        con.close()
        midcap.connect(path).close()                                   # twice: no error
        s = vrata.stanje("STARI", path=path)
        self.assertEqual((s["poznat"], s["pracen"], s["prikaz"], s["kod"]), (True, True, True, None))

    def test_defaults(self):
        self.assertEqual((self.c["vrata_leave_h"], self.c["vrata_every_s"], self.c["vrata_pass"]), (6, 1800, 300))


if __name__ == "__main__":
    unittest.main()
