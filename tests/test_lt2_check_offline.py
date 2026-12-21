"""Graduation Survival 2, lane D (9.12.2026), offline: what the token check and the Hackathon page read from
longtail/lt2.py and from summary()["lt2"], each with its fallback.

The other lanes' work is not in this lane, so the seams are faked exactly as their contract describes them:
`longtail.lt2` (fate_one, creator_history, month_rates, show_wallets, listable, not_shown) is a module object put into
sys.modules, `pumpcurve.curve_creator` and `ui.longtailpub.figure` are patched in, and summary()["lt2"] is the contract
file tests/data/lt2_ugovor_hackathon.json (a verbatim copy of the plan's contract, synthetic values). Forcing
`longtail.lt2` to be unimportable gives the fallback: the check answers as before LT2.

Covered here: one fate rule in the check and in the similar examples (item 1), the creator block (2), the rug line (3),
similar tokens after 30, 60 and 90 days and where they rugged (4), the creator reason (5), the limits and the call
count per check, and the Hackathon page's tiles, figures and tables with full, partly filled and missing data (6-9)."""
import contextlib
import copy
import hashlib
import html as html_lib
import json
import os
import re
import sqlite3
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from longtail import checkslicni as S  # noqa: E402
from longtail import pumpcurve as PC  # noqa: E402
from tests import test_ltcheck_offline as TT  # noqa: E402
from tests.test_ltcheck_offline import NOW, POOL_ACC, Net, curve_acc, mint_acc  # noqa: E402
from ui import hackathon as H  # noqa: E402
from ui import longtailpub as LT  # noqa: E402
from ui import ltcheck as P  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
UGOVOR = os.path.join(HERE, "data", "lt2_ugovor_hackathon.json")
UA = "Mozilla/5.0 (X11; Linux x86_64)"
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
SYSTEM = "11111111111111111111111111111111"


def contract():
    with open(UGOVOR, encoding="utf-8") as f:
        return json.load(f)


def wallet(seed):
    """A synthetic ordinary wallet address: 32 bytes that are a point on ed25519 (not a real account)."""
    i = 0
    while True:
        b = hashlib.sha256(f"lt2-test-wallet-{seed}-{i}".encode()).digest()
        if PC.on_curve(b):
            return PC.b58encode(b)
        i += 1


def short(addr):
    return addr[:4] + "…" + addr[-4:]


def curve_creator(raw):
    """Lane C's contract: (creator base58 | None, is_pda) from the full curve account or the 33-byte slice at 48."""
    raw = bytes(raw or b"")
    b = raw[49:81] if len(raw) >= 81 else (raw[1:33] if len(raw) == 33 else b"")
    if len(b) != 32 or not any(b):
        return None, False
    return PC.b58encode(b), not PC.on_curve(b)


def curve_acc_with(creator_b58, flag=1):
    import base64
    raw = PC.CURVE_DISC + struct.pack("<5Q", 1, 2, 3, 4, 5) + bytes([flag]) + PC.b58decode(creator_b58)
    return {"owner": PC.PUMP_PROGRAM, "lamports": 1, "executable": False, "space": len(raw),
            "data": [base64.b64encode(raw).decode(), "base64"]}


class FakeLt2(types.ModuleType):
    """longtail.lt2 as the contract describes it, over the check's own row of today (so every old key is there)."""

    def __init__(self):
        super().__init__("longtail.lt2")
        self.extra = {}          # pool -> keys laid over today's row (event, last, long, rug, crash_min, creator, ...)
        self.out = set()         # pools lt2 leaves out
        self.hist = {}           # creator -> the creator_history dict
        self.unlistable = set()
        self.hidden = set()      # not_shown.txt
        self.show = True
        self.calls = []          # (name, args)
        self.boom = set()        # function names that raise

    def _call(self, name, *a, **k):
        self.calls.append((name, a, k))
        if name in self.boom:
            raise RuntimeError("lt2 " + name)

    def fate_one(self, con, pool):
        self._call("fate_one", pool)
        if pool in self.out:
            return None
        row = K._pool_fate_today(con, pool)
        if row is None:
            return None
        row = K._public_row(row)
        row.update({"entry_h": 0.0, "chain": False, "ours": True, "rug": None, "cause": None, "crash_min": None,
                    "long": False, "creator": None, "creator_src": None, "prior": None})
        row.update(self.extra.get(pool, {}))
        return row

    def creator_history(self, con, creator, before_ts=None, limit=5, exclude_pool=None, month_rates=None):
        self._call("creator_history", creator, before_ts=before_ts, limit=limit, exclude_pool=exclude_pool,
                   month_rates=month_rates)
        h = copy.deepcopy(self.hist.get(creator) or {"n": 0, "died_24h": 0, "old_24h": 0, "expected_died_24h": None,
                                                     "stands_out": False, "rugs": 0, "rugs_known": 0, "alive_7d": 0,
                                                     "old_7d": 0, "first_ts": None, "last_ts": None, "items": []})
        if month_rates is None:
            h["expected_died_24h"] = None
        return h

    def month_rates(self, d_lt2):
        self._call("month_rates")
        return {m["key"]: 1 - m["cp"]["24"] for m in (d_lt2 or {}).get("months") or [] if (m.get("ripe") or {}).get("24")}

    def show_wallets(self):
        return self.show

    def not_shown(self):
        return set(self.hidden)

    def listable(self, con, w):
        self._call("listable", w)
        return w not in self.unlistable and w not in self.hidden


@contextlib.contextmanager
def lt2_module(fake):
    """`fake` as longtail.lt2 (None: the module cannot be imported, the state before LT2)."""
    import longtail
    had = getattr(longtail, "lt2", None)
    with mock.patch.dict(sys.modules, {"longtail.lt2": fake}):
        try:
            yield fake
        finally:
            if had is None and hasattr(longtail, "lt2"):
                delattr(longtail, "lt2")


@contextlib.contextmanager
def without_attr(obj, name):
    """`obj` without its attribute `name` for the block: the state before another lane's piece is merged. A no-op when
    the attribute is not there."""
    gone = object()
    had = vars(obj).get(name, gone)
    if had is not gone:
        delattr(obj, name)
    try:
        yield
    finally:
        if had is not gone:
            setattr(obj, name, had)


@contextlib.contextmanager
def summary_with(lt2_block, base=None):
    """summary() as computed for the test database, with `lt2_block` as its "lt2" key (None: no such key)."""
    if base is None:
        base, state = LT.summary()
        assert state == "ok", state
    d = copy.deepcopy(base)
    d.pop("lt2", None)
    if lt2_block is not None:
        d["lt2"] = lt2_block
    with mock.patch.object(LT, "summary", return_value=(d, "ok")):
        yield d


class Db(TT.Base):
    """The core tests' synthetic database (valid 32-byte addresses), opened read only."""

    def same_as_tracker(self, mine, ref):
        """The check's own row (the rule used without longtail.lt2) against the tracker's row of the same pool: the
        same pools kept and the same value under every key the check has. The tracker's row may carry more keys (LT2
        adds some); the check's own row never invents one."""
        if ref is None or mine is None:
            self.assertEqual(mine, ref)
            return
        self.assertLessEqual(set(mine), set(ref))
        self.assertEqual(mine, {k: ref[k] for k in mine})
    setUpClass = classmethod(TT.WithDb.setUpClass.__func__)
    tearDownClass = classmethod(TT.WithDb.tearDownClass.__func__)
    _real_addresses = staticmethod(TT.WithDb._real_addresses)
    _valid = TT.WithDb._valid

    def setUp(self):
        super().setUp()
        os.environ["LONGTAIL_DB"] = self.path
        self.con = LT._ro(self.path)
        with lt2_module(None):
            self.rows = LT.pool_fates(self.con)
        self.fake = FakeLt2()

    def tearDown(self):
        self.con.close()
        super().tearDown()

    def net(self, r0, creator=None, cg_ok=False):
        acc = {r0["token"]: mint_acc(), r0["pool"]: POOL_ACC,
               PC.curve_address(r0["token"]): curve_acc_with(creator) if creator else curve_acc(1)}
        return Net(accounts=acc, cg_err=None if cg_ok else AssertionError("no CoinGecko call for a database token"))

    def check(self, r0, net=None, now=NOW, **kw):
        K.reset()
        return K.check(r0["token"], con=self.con, now=now, fetch=net or self.net(r0), **kw)

    def page(self, r0, lang="en", net=None, now=NOW):
        K.reset()
        code, body = P.handle("GET", P.PATHS[lang], {"pool": r0["pool"]}, None, "1.2.3.4", UA, lang, con=self.con,
                              now=now, fetch=net or self.net(r0))
        self.assertEqual(code, 200)
        return body.decode("utf-8")

    def old_alive(self):
        return self._valid(lambda r: r["event"] is None and NOW - r["created_ts"] > 8 * 86400)

    def young_alive(self):
        return self._valid(lambda r: r["event"] is None and NOW - r["created_ts"] < 20 * 3600)


# ---------- item 1: one rule in the check -----------------------------------------------------------------------------

class OneRule(Db):
    def test_pool_fate_is_lt2s_row_with_the_hourly_path_for_the_chart(self):
        r0 = self.old_alive()
        self.fake.extra[r0["pool"]] = {"event": 400.0, "last": 400.0, "long": True, "rug": False}
        with lt2_module(self.fake):
            full = K._pool_fate_full(self.con, r0["pool"])
            pub = K.pool_fate(self.con, r0["pool"])
        today = K._pool_fate_today(self.con, r0["pool"])
        self.assertEqual(pub, self.fake.fate_one(self.con, r0["pool"]))        # lt2's row, nothing private in it
        self.assertEqual((full["event"], full["long"], full["_lt2"]), (400.0, True, True))
        self.assertEqual(full["_pts"], today["_pts"])                         # the chart keeps the hourly 7 days
        self.assertEqual(full["_src"], today["_src"])
        self.assertIsNone(today["event"])

    def test_headline_uses_lt2s_fate_past_seven_days(self):
        r0 = self.old_alive()
        self.fake.extra[r0["pool"]] = {"event": 400.0, "last": 400.0, "long": True}
        with lt2_module(self.fake):
            r = self.check(r0)
        self.assertEqual(r["fate"]["dead"], True)
        self.assertEqual(r["fate"]["dead_after_h"], 400.0)
        en, hr = K.headline(r, "en"), K.headline(r, "hr")
        self.assertIn("counted as dead by the tracker's rule after 16.7 d", en)
        self.assertNotIn("past the tracker's 7-day window", en)     # it was followed past the window
        self.assertIn("računa se mrtvim nakon 16,7 d", hr)
        self.assertLessEqual(max(a for a, _x in r["path"]), 171)      # the chart's path stays at 7 days
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (0, 1))

    def test_alive_after_30_60_90_days_only_from_day_points(self):
        r0 = self.old_alive()
        for last, long, want in ((800.0, True, 30), (1500.0, True, 60), (2170.0, True, 90), (700.0, True, None),
                                 (800.0, False, None)):
            self.fake.extra[r0["pool"]] = {"event": None, "last": last, "long": long}
            with lt2_module(self.fake):
                r = self.check(r0, now=NOW + 100 * 86400)
            self.assertEqual(r["fate"]["alive_d"], want, (last, long))
            en, hr = K.headline(r, "en"), K.headline(r, "hr")
            if want:
                self.assertIn(f"still alive after {want} days by the tracker's rule", en)
                self.assertIn(f"živ je i nakon {want} dana", hr)
            else:
                self.assertIn("it was still alive at 7 days by the tracker's rule", en)
            self.assertEqual("past the tracker's 7-day window" in en, not long)

    def test_a_token_dead_inside_the_window_is_not_called_past_it(self):
        # review N11: dead at 53 minutes, checked 100 days later: the 7-day window is no news next to its death
        r0 = self.old_alive()
        self.fake.extra[r0["pool"]] = {"event": 53 / 60, "last": 53 / 60, "long": False}
        with lt2_module(self.fake):
            r = self.check(r0, now=NOW + 100 * 86400)
        self.assertTrue(r["fate"]["dead"])
        en, hr = K.headline(r, "en"), K.headline(r, "hr")
        self.assertIn("counted as dead", en)
        self.assertNotIn("past the tracker's 7-day window", en)
        self.assertNotIn("izvan je trackerova prozora", hr)

    def test_a_pool_lt2_leaves_out_is_not_in_the_sample(self):
        r0 = self.old_alive()
        self.fake.out.add(r0["pool"])
        with lt2_module(self.fake):
            self.assertIsNone(K.pool_fate(self.con, r0["pool"]))
            self.assertIsNone(K._db_token(self.con, r0["token"]))

    def test_a_failing_lt2_falls_back_to_todays_rule(self):
        r0 = self.old_alive()
        self.fake.boom.add("fate_one")
        with lt2_module(self.fake):
            full = K._pool_fate_full(self.con, r0["pool"])
            r = self.check(r0)
        self.assertEqual(full, K._pool_fate_today(self.con, r0["pool"]))
        self.assertNotIn("alive_d", r["fate"])
        self.assertEqual(r["state"], "graduated")

    def test_without_lt2_every_pool_reads_as_today(self):
        ref = {r["pool"]: r for r in self.rows}
        with lt2_module(None):
            for (p,) in self.con.execute("SELECT pool FROM pools").fetchall():
                self.assertEqual(K._pool_fate_full(self.con, p), K._pool_fate_today(self.con, p))
                self.same_as_tracker(K.pool_fate(self.con, p), ref.get(p))
            r0 = self.old_alive()
            r = self.check(r0)
        self.assertNotIn("alive_d", r["fate"])
        self.assertIn("past the tracker's 7-day window", K.headline(r, "en"))

    def test_a_drained_pool_reads_dead_like_the_tracker(self):
        # hk/q H17: the pool price of a live reading says nothing once the liquidity is pulled; the FDV of the same
        # reading shows the fall. pool_fates reads it through analyze.obs_price, and so must the check (it did not)
        r0 = self.young_alive()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(TT.wait_for_tracker)   # cleanups run last-in first-out: the wait, then the removal
        path = os.path.join(tmp.name, "drained.db")
        import shutil
        shutil.copy(self.path, path)
        con = sqlite3.connect(path)
        ts = [r[0] for r in con.execute("SELECT ts FROM obs WHERE pool=? ORDER BY ts", (r0["pool"],))]
        self.assertGreater(len(ts), 4)
        con.execute("UPDATE obs SET fdv=5.0 WHERE pool=? AND ts>=?", (r0["pool"], ts[len(ts) // 2]))
        con.commit()
        con.close()
        ro = LT._ro(path)
        self.addCleanup(ro.close)
        with lt2_module(None):
            ref = {r["pool"]: r for r in LT.pool_fates(ro)}[r0["pool"]]
            mine = K.pool_fate(ro, r0["pool"])
            one = S._outcome(ro, ro.execute("SELECT * FROM pools WHERE pool=?", (r0["pool"],)).fetchone())
        self.assertIsNotNone(ref["event"])                  # the tracker counts it dead
        self.same_as_tracker(mine, ref)
        self.assertEqual(one["dead_after_h"], round(ref["event"], 2))


class OneRuleExamples(Db):
    def _row(self, pool):
        return self.con.execute("SELECT * FROM pools WHERE pool=?", (pool,)).fetchone()

    def test_outcome_is_lt2s_fate(self):
        r0 = self.old_alive()
        row = self._row(r0["pool"])
        with lt2_module(None):
            before = S._outcome(self.con, row)
        self.assertTrue(before["alive_7d"])
        for extra, want in (({"event": 12.5, "last": 12.5}, (12.5, False)),
                            ({"event": 400.0, "last": 400.0, "long": True}, (None, True)),   # alive at 7 days
                            ({"event": None, "last": 800.0, "long": True}, (None, True))):
            self.fake.extra[r0["pool"]] = extra
            with lt2_module(self.fake):
                o = S._outcome(self.con, row)
            self.assertEqual((o["dead_after_h"], o["alive_7d"]), want, extra)
            self.assertEqual(o["pool"], r0["pool"])
        self.fake.extra[r0["pool"]] = {"event": None, "last": 90.0}       # unknown at 7 days: left out
        with lt2_module(self.fake):
            self.assertIsNone(S._outcome(self.con, row))
        self.fake.out.add(r0["pool"])
        with lt2_module(self.fake):
            self.assertIsNone(S._outcome(self.con, row))

    def test_examples_read_at_most_k_plus_two_pools_through_lt2(self):
        r0 = self.old_alive()
        with lt2_module(self.fake):
            ex = S.similar_examples(self.con, "pump.fun", r0["fdv0"], r0["token"], NOW)
        n = sum(1 for c in self.fake.calls if c[0] == "fate_one")
        self.assertTrue(ex)
        self.assertLessEqual(n, S.K + S.SPARE_READS)
        self.assertGreaterEqual(n, len(ex))

    def test_failing_or_missing_lt2_gives_todays_examples(self):
        r0 = self.old_alive()
        with lt2_module(None):
            want = S.similar_examples(self.con, "pump.fun", r0["fdv0"], r0["token"], NOW)
        self.fake.boom.add("fate_one")
        with lt2_module(self.fake):
            got = S.similar_examples(self.con, "pump.fun", r0["fdv0"], r0["token"], NOW)
        self.assertEqual(got, want)
        self.assertGreaterEqual(len(want), S.MIN_SHOWN)


# ---------- item 2: who launched it ------------------------------------------------------------------------------------

LABELS = ("scammer", "rugger", "serial", "prevarant", "ruger", "twitter.com", "x.com/", "@")


def page_text(html):
    """The result card only (the page's own styles, form and footer are not what is being checked)."""
    a = html.index("<section class=ltc-res")
    return html[a:html.index("</section>", a)]


class Creator(Db):
    def setUp(self):
        super().setUp()
        self.w = wallet("creator")
        self.r0 = self.old_alive()
        others = [r for r in sorted(self.rows, key=lambda r: r["created_ts"])
                  if r["pool"] != self.r0["pool"] and r["created_ts"] < self.r0["created_ts"]][:3]
        if len(others) < 3:
            self.skipTest("the synthetic database has no three earlier graduations")
        self.others = others
        fates = ("rug", "slow", "alive")
        self.hist = {"n": 3, "died_24h": 2, "old_24h": 3, "expected_died_24h": 1.6, "stands_out": False, "rugs": 1,
                     "rugs_known": 3, "alive_7d": 0, "old_7d": 2, "first_ts": others[0]["created_ts"],
                     "last_ts": others[-1]["created_ts"],
                     "items": [{"pool": o["pool"], "name": f"Earlier{i}", "created_ts": o["created_ts"],
                                "fate": fates[i]} for i, o in enumerate(others)]}

    def stored(self, src="gt", hist=True):
        self.fake.extra[self.r0["pool"]] = {"creator": self.w, "creator_src": src}
        if hist:
            self.fake.hist[self.w] = self.hist

    def both(self, lt2_block="contract", **kw):
        block = contract() if lt2_block == "contract" else lt2_block
        with lt2_module(self.fake), summary_with(block):
            return self.page(self.r0, "en", **kw), self.page(self.r0, "hr", **kw)

    def test_gt_wording_link_history_and_base_rate(self):
        self.stored("gt")
        en, hr = self.both()
        link = (f'<a href="https://solscan.io/account/{self.w}" rel="nofollow noopener" target=_blank '
                f'title="{self.w}"><code>{short(self.w)}</code></a>')
        self.assertIn(f"Launched by {link}.", en)
        self.assertIn(f"Lansirao ga je novčanik {link}.", hr)
        self.assertEqual(en.count(self.w), 2)                      # the link and its title, nowhere as plain text
        for want in ("Who launched it", "3 earlier graduations we tracked from this wallet.",
                     "Died within a day: 2 of 3 (all graduations of the same months: about 2 of 3).",
                     "Rug in the first 6 hours: 1 of 3 measured.", "Alive at 7 days: 0 of 2.", "Graduated from ",
                     "rug in its first 6 hours", "alive at 7 days", "Facts only (counts and dates).",
                     f'<a href="{LT.PUB["en"]}#method">How we count</a>'):
            self.assertIn(want, en)
        for want in ("Tko ga je lansirao", "Ranija bondanja ovog novčanika koja smo pratili: 3.",
                     "Umrlo unutar jednog dana: 2 od 3 (sva bondanja istih mjeseci: oko 2 od 3).",
                     "Rug u prvih 6 sati: 1 od 3 izmjerenih.", "Živo nakon 7 dana: 0 od 2.", "rug u prvih 6 sati",
                     "Samo činjenice (brojevi i datumi).", f'<a href="{LT.PUB["hr"]}#method">Kako brojimo</a>'):
            self.assertIn(want, hr)
        for i, o in enumerate(self.others):                        # the earlier graduations, each a check link
            self.assertIn(f'<a href="{P.PATHS["en"]}?pool={o["pool"]}">Earlier{i}</a>', en)
            self.assertIn(f'<a href="{P.PATHS["hr"]}?pool={o["pool"]}">Earlier{i}</a>', hr)
        for html in (en, hr):
            low = page_text(html).lower()
            for bad in LABELS:
                self.assertNotIn(bad, low)
            self.assertNotIn("—", page_text(html))

    def test_history_is_asked_before_this_token_and_without_it(self):
        self.stored("gt")
        with lt2_module(self.fake), summary_with(contract()) as d:
            r = self.check(self.r0)
            want_rates = self.fake.month_rates(d["lt2"])
        call = [c for c in self.fake.calls if c[0] == "creator_history"][0]
        self.assertEqual(call[1], (self.w,))
        self.assertEqual(call[2], {"before_ts": self.r0["created_ts"], "limit": 5, "exclude_pool": self.r0["pool"],
                                   "month_rates": want_rates})
        self.assertTrue(want_rates)
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (0, 1))        # the block costs no call
        self.assertEqual(r["creator"]["wallet"], self.w)

    def test_own_pool_and_later_graduations_never_listed(self):
        self.stored("gt")
        later = dict(self.hist["items"][0], pool=self.others[0]["pool"], name="Later",
                     created_ts=self.r0["created_ts"] + 60)
        own = dict(self.hist["items"][0], pool=self.r0["pool"], name="Itself")
        self.hist["items"] = [own, later] + self.hist["items"]
        en, _hr = self.both()
        self.assertNotIn("Itself", en)
        self.assertNotIn("Later", en)
        self.assertIn("Earlier0", en)

    def test_at_most_five_rows(self):
        self.stored("gt")
        self.hist["items"] = [dict(self.hist["items"][i % 3], name=f"Row{i}") for i in range(9)]
        en, _hr = self.both()
        self.assertEqual(len(re.findall(r">Row\d</a>", en)), 5)

    def test_curve_wording_for_a_stored_token(self):
        self.stored("curve")
        en, hr = self.both()
        self.assertIn("Creator wallet on pump.fun (receives the creator fees): <a href=", en)
        self.assertIn("Novčanik kreatora na pump.funu (prima naknade kreatora): <a href=", hr)
        self.assertNotIn("Launched by", en)

    def test_without_the_months_rates_the_counts_stand_alone(self):
        self.stored("gt")
        en, hr = self.both(lt2_block=None)                          # summary() has no lt2 part yet
        self.assertIn("Died within a day: 2 of 3.", en)
        self.assertNotIn("same months", en)
        self.assertIn("Umrlo unutar jednog dana: 2 od 3.", hr)
        self.assertIsNone([c for c in self.fake.calls if c[0] == "creator_history"][0][2]["month_rates"])

    def test_honest_denominators_when_few_are_old_enough(self):
        self.stored("gt")
        self.hist.update(old_24h=2, died_24h=1, expected_died_24h=1.0, rugs_known=0, old_7d=0)
        en, _hr = self.both()
        self.assertIn("Died within a day: 1 of 2 (all graduations of the same months: about 1 of 2).", en)
        self.assertNotIn("Rug in the first 6 hours:", en)           # none measured: no "0 of 0"
        self.assertNotIn("Alive at 7 days:", en)

    def test_first_graduation_and_unknown_creator(self):
        self.stored("gt", hist=False)
        en, hr = self.both()
        self.assertIn("The first graduation we tracked from this wallet.", en)
        self.assertIn("Prvo bondanje ovog novčanika koje smo pratili.", hr)
        self.assertIn(short(self.w), en)
        self.fake.extra.clear()                                     # no creator in the row, none on the curve
        en, hr = self.both()
        self.assertIn("Creator not known yet.", en)
        self.assertIn("Kreator još nije poznat.", hr)
        self.assertNotIn("solscan.io/account/" + self.w, en)

    def test_switch_off_same_sentences_no_address(self):
        self.stored("gt")
        with lt2_module(None), summary_with(None):
            base = set(B58.findall(self.page(self.r0, "en")))       # the token's own links, as before LT2
        self.fake.show = False
        en, hr = self.both()
        self.assertEqual(set(B58.findall(en)), base)
        self.assertEqual(set(B58.findall(hr)), base)
        self.assertNotIn(short(self.w), en)
        self.assertIn("The creator wallet is known; its address is not shown.", en)
        self.assertIn("Novčanik kreatora je poznat; adresa se ne prikazuje.", hr)
        self.assertIn("Died within a day: 2 of 3 (all graduations of the same months: about 2 of 3).", en)
        self.assertNotIn("Earlier0", en)                            # its other tokens would lead straight to it

    def test_not_listable_or_on_the_owners_list_counts_without_the_address(self):
        self.stored("gt")
        with lt2_module(None), summary_with(None):
            base = set(B58.findall(self.page(self.r0, "en")))
        for how in ("unlistable", "hidden"):
            self.fake.unlistable.clear(), self.fake.hidden.clear()
            getattr(self.fake, how).add(self.w)
            en, _hr = self.both()
            self.assertEqual(set(B58.findall(en)), base, how)
            self.assertIn("3 earlier graduations we tracked from this wallet.", en)
            with lt2_module(self.fake), summary_with(contract()):
                self.assertIsNone(self.check(self.r0)["creator"]["wallet"], how)   # not in the result either

    def test_unread_wallet_shown_only_with_no_history(self):
        """lt2.listable is false for a wallet the wallet check has not read. Such an address is shown only bare (no
        earlier graduation counted against it), never when the check read it as something else, never a PDA."""
        self.fake.unlistable.add(self.w)
        self.stored("gt", hist=False)
        en, _hr = self.both()
        self.assertIn(short(self.w), en)                            # unread, first graduation: the bare address
        with mock.patch.object(K, "SHOW_UNREAD_FIRST", False):
            en, _hr = self.both()
        self.assertNotIn(short(self.w), en)
        # review F1: an unread wallet that launched two tokens we track is not shown, even on its oldest one (service
        # and program wallets launch many)
        rw = sqlite3.connect(self.path)
        rw.execute("CREATE TABLE IF NOT EXISTS creators (token TEXT, src TEXT, creator TEXT, pda INTEGER, "
                   "read_ts INTEGER, PRIMARY KEY (token, src))")   # the collection lane's table (plan, E1)
        rw.executemany("INSERT OR REPLACE INTO creators VALUES (?,?,?,?,?)",
                       [(self.r0["token"], "curve", self.w, 0, NOW), ("OtherTokenOfTheSameWallet", "curve", self.w, 0,
                                                                     NOW)])
        rw.commit()
        en, _hr = self.both()
        self.assertNotIn(short(self.w), en)
        self.assertIn("The creator wallet is known; its address is not shown.", en)
        rw.execute("DELETE FROM creators WHERE token = 'OtherTokenOfTheSameWallet'")   # one token: shown again
        rw.commit()
        rw.close()
        en, _hr = self.both()
        self.assertIn(short(self.w), en)
        # the wallet check read another wallet (a row exists) and lt2 still says no: never shown
        w2 = wallet("read-as-a-program-account")
        rw = sqlite3.connect(self.path)
        rw.execute("CREATE TABLE IF NOT EXISTS wallet_kind(wallet TEXT PRIMARY KEY, owner TEXT, executable INTEGER, "
                   "read_ts INTEGER)")                              # the collection lane's table (plan, E1)
        rw.execute("INSERT OR REPLACE INTO wallet_kind VALUES(?,?,?,?)", (w2, PC.PUMP_PROGRAM, 0, NOW))
        rw.commit()
        rw.close()
        self.fake.unlistable.add(w2)
        self.fake.extra[self.r0["pool"]] = {"creator": w2, "creator_src": "gt"}
        en, _hr = self.both()
        self.assertNotIn(short(w2), en)
        self.assertIn("The creator wallet is known; its address is not shown.", en)

    def test_a_pda_creator_is_never_shown(self):
        pda = PC.find_pda([b"lt2-test"], PC.PUMP_PROGRAM)
        pda = pda[0] if isinstance(pda, tuple) else pda
        self.assertFalse(PC.on_curve(PC.b58decode(pda)))
        self.fake.extra[self.r0["pool"]] = {"creator": pda, "creator_src": "curve"}
        en, _hr = self.both()
        self.assertNotIn(pda, en)
        self.assertNotIn(short(pda), en)

    def test_lt2_failures_leave_the_page_standing(self):
        self.stored("gt")
        with lt2_module(None), summary_with(None):
            before = self.page(self.r0, "en")
        self.assertNotIn("Who launched it", before)
        for name in ("creator_history", "month_rates", "listable"):
            self.fake.boom = {name}
            en, _hr = self.both()
            self.assertIn("ltc-h", en, name)
            self.assertNotIn("Traceback", en)
        self.fake.boom = {"creator_history"}                        # no counts: the address alone, if listable
        en, _hr = self.both()
        self.assertNotIn("we tracked from this wallet", en)
        self.assertIn(short(self.w), en)

    def test_before_lt2_the_page_is_todays(self):
        with lt2_module(None), summary_with(None):
            r = self.check(self.r0)
            en = self.page(self.r0, "en")
        self.assertIsNone(r["creator"])
        self.assertNotIn("ltc-cb", page_text(en))
        self.assertIsNone(K.creator_lines(r, "en"))


class CreatorFromTheCurve(Db):
    """A token that is not in the store: the creator comes from the curve bytes of the check's one Solana request."""

    def live(self, creator, lang="en", fake_fn=curve_creator):
        net = Net(accounts={TT.MINT: mint_acc(), TT.GRAD_POOL: POOL_ACC,
                            PC.curve_address(TT.MINT): curve_acc_with(creator) if creator else curve_acc(1)})
        K.reset()
        ctx = (mock.patch.object(PC, "curve_creator", fake_fn, create=True) if fake_fn
               else without_attr(PC, "curve_creator"))
        with ctx, lt2_module(self.fake), summary_with(contract()):
            code, body = P.handle("GET", P.PATHS[lang], {"token": TT.MINT}, None, "1.2.3.4", UA, lang, con=self.con,
                                  now=TT.CREATED + 14 * 60, fetch=net)
        self.assertEqual(code, 200)
        return body.decode("utf-8"), net

    def test_curve_wording_and_not_one_more_request(self):
        w = wallet("curve-creator")
        en, net = self.live(w)
        self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))            # as before LT2
        self.assertEqual(len(net.last_keys), 3)                               # mint, pool, curve: nothing added
        self.assertIn("Creator wallet on pump.fun (receives the creator fees): <a href=", en)
        self.assertIn(f'href="https://solscan.io/account/{w}" rel="nofollow noopener" target=_blank title="{w}"', en)
        self.assertIn("No earlier graduation we tracked from this wallet.", en)
        self.assertNotIn("Launched by", en)
        hr, _net = self.live(w, "hr")
        self.assertIn("Novčanik kreatora na pump.funu (prima naknade kreatora): <a href=", hr)
        self.assertIn("Nema ranijeg bondanja ovog novčanika koje smo pratili.", hr)

    def test_history_of_a_curve_creator_is_shown_when_listable(self):
        w = wallet("curve-creator-2")
        self.fake.hist[w] = {"n": 2, "died_24h": 2, "old_24h": 2, "expected_died_24h": 1.1, "stands_out": False,
                             "rugs": 0, "rugs_known": 1, "alive_7d": 0, "old_7d": 2, "first_ts": NOW - 40 * 86400,
                             "last_ts": NOW - 20 * 86400, "items": []}
        en, _net = self.live(w)
        self.assertIn("2 earlier graduations we tracked from this wallet.", en)
        self.assertIn("Died within a day: 2 of 2 (all graduations of the same months: about 1 of 2).", en)
        self.assertIn(short(w), en)

    def test_a_pda_on_the_curve_is_no_creator(self):
        pda = PC.find_pda([b"lt2-test-curve"], PC.PUMP_PROGRAM)
        pda = pda[0] if isinstance(pda, tuple) else pda
        en, _net = self.live(pda)
        self.assertNotIn(pda, en)
        self.assertNotIn(short(pda), en)
        self.assertIn("Creator not known yet.", en)

    def test_empty_creator_bytes_or_no_reader_no_creator(self):
        en, _net = self.live(None)                                   # 32 zero bytes
        self.assertIn("Creator not known yet.", en)
        w = wallet("curve-creator-3")
        en, _net = self.live(w, fake_fn=None)                        # as if the collection lane's reader were not there
        self.assertIn("Creator not known yet.", en)
        self.assertNotIn(short(w), en)

        def boom(raw):
            raise ValueError("bad bytes")
        en, _net = self.live(w, fake_fn=boom)
        self.assertIn("Creator not known yet.", en)

    def test_the_creator_is_never_in_the_cache_of_a_pasted_wallet(self):
        w = wallet("pasted")
        K.reset()
        net = Net(accounts={w: TT.WALLET_ACC}, cg_err=TT.http(404))
        with mock.patch.object(PC, "curve_creator", curve_creator, create=True), lt2_module(self.fake):
            r = K.check(w, con=self.con, now=NOW, fetch=net)
        self.assertEqual(r["state"], "not_token")
        self.assertIsNone(r["creator"])
        self.assertNotIn(w, json.dumps(r))


# ---------- item 3: rug in the first 6 hours ------------------------------------------------------------------------------

class Rug(Db):
    def pages(self, r0, lt2_block="contract", now=NOW):
        block = contract() if lt2_block == "contract" else lt2_block
        with lt2_module(self.fake), summary_with(block):
            return self.page(r0, "en", now=now), self.page(r0, "hr", now=now)

    def line(self, html):
        m = re.search(r'<p class=ltc-rug data-rug="(\w+)">([^<]*)</p>', html)
        return (m.group(1), html_lib.unescape(m.group(2))) if m else None

    def test_rug_at_minute_with_creator_and_no_coingecko_call(self):
        """The brief's whole case: a stored rugged token shows the rug line, the creator link and its earlier
        graduations next to the months' rate, and no CoinGecko call is made or counted."""
        r0, w = self.old_alive(), wallet("rug-creator")
        self.fake.extra[r0["pool"]] = {"event": 0.4, "last": 0.4, "rug": True, "crash_min": 14, "cause": "rug",
                                       "creator": w, "creator_src": "gt"}
        self.fake.hist[w] = {"n": 4, "died_24h": 4, "old_24h": 4, "expected_died_24h": 2.9, "stands_out": True,
                             "rugs": 3, "rugs_known": 4, "alive_7d": 0, "old_7d": 4, "first_ts": NOW - 30 * 86400,
                             "last_ts": NOW - 9 * 86400, "items": []}
        en, hr = self.pages(r0)
        self.assertEqual(self.line(en), ("rug", "Rug at minute 14: in its first 6 hours it fell 80% or more within 5 "
                                                "minutes and never came back to half."))
        self.assertEqual(self.line(hr), ("rug", "Rug u 14. minuti: u prvih 6 sati pao je 80 % ili više unutar 5 "
                                                "minuta i nije se vratio na polovicu."))
        self.assertIn(f'href="https://solscan.io/account/{w}"', en)
        self.assertIn("Died within a day: 4 of 4 (all graduations of the same months: about 3 of 4).", en)
        self.assertIn("Rug in the first 6 hours: 3 of 4 measured.", en)
        with lt2_module(self.fake), summary_with(contract()):
            r = self.check(r0)                 # the fake network raises on any CoinGecko request
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (0, 1))
        self.assertEqual(r["rug"], {"state": "rug", "minute": 14, "later": None})

    def test_rug_without_a_minute_no_rug_and_not_measured(self):
        r0 = self.old_alive()
        for extra, want_en, want_hr, state in (
                ({"rug": True, "crash_min": None}, "Rug: in its first 6 hours it fell 80% or more within 5 minutes "
                 "and never came back to half.", "Rug: u prvih 6 sati pao je 80 % ili više unutar 5 minuta i nije se "
                 "vratio na polovicu.", "rug"),
                ({"rug": False}, "No rug in its first 6 hours.", "Bez ruga u prvih 6 sati.", "none"),
                ({"rug": None}, "Rug in its first 6 hours: not measured.", "Rug u prvih 6 sati: nije izmjereno.",
                 "unknown")):
            self.fake.extra[r0["pool"]] = extra
            en, hr = self.pages(r0)
            self.assertEqual(self.line(en), (state, want_en))
            self.assertEqual(self.line(hr), (state, want_hr))

    def test_younger_than_six_hours_says_how_many_rugs_came_later(self):
        r0 = self.old_alive()
        now = r0["created_ts"] + 2 * 3600
        for flag in (None, False):
            self.fake.extra[r0["pool"]] = {"rug": flag}
            en, hr = self.pages(r0, now=now)
            self.assertEqual(self.line(en), ("young", "Too early: younger than 6 hours. About 5 of 100 rugs we "
                                                      "measured came later than this token's age."))
            self.assertEqual(self.line(hr), ("young", "Prerano: mlađi je od 6 sati. Oko 5 od 100 izmjerenih rugova "
                                                      "dogodilo se kasnije od sadašnje dobi ovog tokena."))
        en, _hr = self.pages(r0, lt2_block=None, now=now)             # the rug minutes are not computed yet
        self.assertEqual(self.line(en), ("young", "Too early: younger than 6 hours."))
        self.fake.extra[r0["pool"]] = {"rug": True, "crash_min": 3}  # a rug is a rug at any age
        en, _hr = self.pages(r0, now=now)
        self.assertEqual(self.line(en)[0], "rug")

    def test_rugs_later_from_the_21_quantiles(self):
        d = contract()
        q = d["deaths"]["rug_minutes"]["q"]
        self.assertEqual(len(q), 21)
        self.assertEqual(K._rugs_later(d, q[10]), 50)                 # the median minute: half came later
        self.assertEqual(K._rugs_later(d, q[19]), 5)
        self.assertEqual(K._rugs_later(d, (q[7] + q[8]) / 2), 62)     # halfway between two quantiles
        self.assertEqual(K._rugs_later(d, q[20]), 0)
        self.assertEqual(K._rugs_later(d, q[20] + 100), 0)
        self.assertEqual(K._rugs_later(d, -1), 100)
        few = copy.deepcopy(d)
        few["deaths"]["rug_minutes"]["total"] = 19                    # too few rugs measured: no sentence
        self.assertIsNone(K._rugs_later(few, 30))
        for bad in ([], q[:20], q[::-1], [None] * 21, "x"):
            broken = copy.deepcopy(d)
            broken["deaths"]["rug_minutes"]["q"] = bad
            self.assertIsNone(K._rugs_later(broken, 30), bad)
        self.assertIsNone(K._rugs_later(None, 30))
        self.assertIsNone(K._rugs_later({}, 30))

    def test_a_token_outside_the_store_is_too_early_or_not_measured(self):
        for age_s, state in ((14 * 60, "young"), (7 * 3600, "unknown")):
            net = Net(accounts={TT.MINT: mint_acc(), TT.GRAD_POOL: POOL_ACC, PC.curve_address(TT.MINT): curve_acc(1)})
            K.reset()
            with lt2_module(self.fake), summary_with(contract()):
                r = K.check(TT.MINT, con=self.con, now=TT.CREATED + age_s, fetch=net)
            self.assertEqual(r["state"], "graduated")
            self.assertEqual(r["rug"]["state"], state)
            self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))
        self.assertEqual(K.rug_line(r, "en"), "Rug in its first 6 hours: not measured.")

    def test_every_rug_sentence_names_the_first_six_hours(self):
        for key in ("rug_at", "rug_yes", "rug_no", "rug_unknown", "sl_rug", "sl_where", "cr_rugs", "cr_f_rug"):
            self.assertIn("first 6 hours", K.T["en"][key], key)
            self.assertIn("prvih 6 sati", K.T["hr"][key], key)

    def test_before_lt2_no_rug_line(self):
        r0 = self.old_alive()
        with lt2_module(None), summary_with(contract()):
            r, en = self.check(r0), self.page(r0, "en")
        self.assertIsNone(r["rug"])
        self.assertIsNone(self.line(en))
        self.assertIsNone(K.rug_line(r, "en"))


# ---------- item 4: similar tokens after 30, 60 and 90 days, and where they rugged ---------------------------------------

class SimilarLater(Db):
    def setUp(self):
        super().setUp()
        self.r0 = self.old_alive()
        self.key = f"pump.fun|{LT._bucket_fdv(self.r0['fdv0'])}"
        self.block = contract()
        self.g = self.block["similar"].pop("pump.fun|<$50k")
        self.block["similar"] = {self.key: self.g}

    def pages(self, block="own"):
        with lt2_module(self.fake), summary_with(self.block if block == "own" else block):
            return self.page(self.r0, "en"), self.page(self.r0, "hr")

    def part(self, html):
        if "<div class=ltc-sl>" not in html:
            return None
        a = html.index("<div class=ltc-sl>")
        return html[a:html.index("</div></section>", a) if "</table></div></div>" not in html[a:]
                    else html.index("</table></div></div>", a) + 20]

    def test_ripe_points_with_their_band_and_n(self):
        en, hr = self.pages()
        pe, ph = self.part(en), self.part(hr)
        self.assertIn("<h2>Similar tokens later</h2>", pe)
        self.assertIn("still alive: after 30 days about 2.0% (1.3-3.0%), after 60 days about 1.2% (0.6-2.2%); "
                      "n = 9,020 graduations.", pe)
        self.assertNotIn("90 days", pe)                                # not ripe in the contract: no value, no row
        self.assertIn("After 7 days: graduations we found later, counted from the day we found them.", pe)
        self.assertIn("nakon 30 dana oko 2,0 % (1,3-3,0 %), nakon 60 dana oko 1,2 % (0,6-2,2 %); n = 9.020 "
                      "bondanja.", ph)
        self.assertIn("Nakon 7 dana: bondanja koja smo pronašli kasnije, brojana od dana kad smo ih pronašli.", ph)
        self.assertNotIn("90 dana", ph)

    def test_rug_share_and_where_similar_tokens_rugged(self):
        en, hr = self.pages()
        pe, ph = self.part(en), self.part(hr)
        # review N15: the n is the similar graduations seen live (complete cohort), not all that were measured
        self.assertIn("41% of them were rugs in their first 6 hours (n = 1,700 seen live, first 6 hours measured).", pe)
        self.assertIn("41 % ih je doživjelo rug u prvih 6 sati (n = 1.700 viđenih uživo, s izmjerenih prvih 6 sati).", ph)
        self.assertIn("Where similar tokens rugged: most often at a market value of $30k to $50k just before the "
                      "crash (330 of 684 rugs in their first 6 hours).", pe)
        self.assertIn("Gdje su slični tokeni doživjeli rug: najčešće pri tržišnoj vrijednosti 30k do 50k $ "
                      "neposredno prije pada (330 od 684 rugova u prvih 6 sati).", ph)
        self.assertEqual(pe.count("<tr><td>"), 6)                      # one row per band
        self.assertEqual(ph.count("<tr><td>"), 6)
        self.assertIn("<tr><td>$30k to $50k</td><td class=num>330</td><td class=num>48%</td></tr>", pe)
        self.assertIn("<tr><td>ispod 30k $</td><td class=num>110</td><td class=num>16 %</td></tr>", ph)
        self.assertNotRegex(en, r"\(n = [\d.,]+\)")                   # an n always says what it counts

    def test_unripe_points_are_never_values(self):
        self.g["ripe"] = {"720": False, "1440": False, "2160": False}
        self.g["cp"] = {"720": 0.5, "1440": 0.4, "2160": 0.3}          # values are there but not ripe
        en, hr = self.pages()
        pe, ph = self.part(en), self.part(hr)
        self.assertIn("after 30, 60 and 90 days: being filled.", pe)
        self.assertIn("nakon 30, 60 i 90 dana: podaci se pune.", ph)
        for bad in ("about 50", "about 40", "about 30", "counted from the day we found them"):
            self.assertNotIn(bad, pe)
        self.g["ripe"]["2160"] = True                                  # ripe but without a number: still no value
        self.g["cp"]["2160"] = None
        self.assertIn("being filled", self.part(self.pages()[0]))

    def test_all_three_when_ripe(self):
        self.g["ripe"]["2160"] = True
        self.g["cp"]["2160"], self.g["lo"]["2160"], self.g["hi"]["2160"] = 0.008, 0.003, 0.019
        pe = self.part(self.pages()[0])
        self.assertIn("after 90 days about 0.8% (0.3-1.9%)", pe)

    def test_small_or_broken_groups_show_nothing_of_that_kind(self):
        self.g["where_rug"] = [3, 4, 2, 1, 0, 0]                       # too few rugs: no sentence, no table
        self.g["n_rug_known"] = 12
        pe = self.part(self.pages()[0])
        self.assertNotIn("Where similar tokens rugged", pe)
        self.assertNotIn("<table", pe)
        self.assertNotIn("were rugs", pe)
        self.assertIn("after 30 days about", pe)
        self.g["lo"]["720"] = 0.9                                      # a band that does not hold its value
        self.assertNotIn("after 30 days", self.part(self.pages()[0]))
        self.g["n"] = 19                                               # a group too small for any number
        self.assertIsNone(self.part(self.pages()[0]))

    def test_nothing_without_the_group_the_block_or_lt2(self):
        self.block["similar"] = {"pump.fun|no-such-band": self.g}
        self.assertIsNone(self.part(self.pages()[0]))
        self.assertIsNone(self.part(self.pages(block=None)[0]))
        self.block["similar"] = {self.key: self.g}
        with lt2_module(None), summary_with(self.block):
            self.assertIsNone(self.part(self.page(self.r0, "en")))
            self.assertIsNone(self.check(self.r0)["similar_long"])


# ---------- item 5: the creator's record as a reason, only when it stands out ----------------------------------------------

class CreatorWithoutBase(unittest.TestCase):
    """Review F5: right after a restart the summary has no rate of all graduations of the same months yet. A wallet's
    deaths are then never shown next to its address."""

    def res(self, expected):
        w = "8MGWPAdhZPrKPW32YF3kFFH1fuBZCjErDNrNPp1s7nFn"
        h = {"n": 27, "died_24h": 25, "old_24h": 25, "expected_died_24h": expected, "rugs": 6, "rugs_known": 17,
             "alive_7d": 0, "old_7d": 20, "first_ts": NOW - 40 * 86400, "last_ts": NOW - 2 * 86400,
             "items": [{"pool": "P" * 43, "name": "X / SOL", "created_ts": NOW - 2 * 86400, "fate": "slow"}]}
        return {"state": "graduated", "in_sample": True,
                "creator": {"known": True, "wallet": w, "src": "curve", "hist": h}}

    def test_no_address_without_the_base_rate(self):
        for lang in ("en", "hr"):
            c = K.creator_lines(self.res(None), lang)
            self.assertIsNone(c["wallet"])
            self.assertEqual(c["who"], K.T[lang]["cr_hidden"])
            self.assertEqual(c["rows"], [])
            self.assertFalse(c["note"])
            c = K.creator_lines(self.res(19.4), lang)
            self.assertIsNotNone(c["wallet"])
            self.assertTrue(any(K.T[lang]["cr_base"].split("{")[0] in f for f in c["facts"]))


class CreatorReason(Db):
    def setUp(self):
        super().setUp()
        self.r0, self.w = self.old_alive(), wallet("reason")
        self.fake.extra[self.r0["pool"]] = {"creator": self.w, "creator_src": "curve"}
        self.h = {"n": 12, "died_24h": 11, "old_24h": 12, "expected_died_24h": 8.2, "stands_out": True, "rugs": 7,
                  "rugs_known": 12, "alive_7d": 0, "old_7d": 12, "first_ts": NOW - 36 * 86400,
                  "last_ts": NOW - 10 * 86400, "items": []}
        self.fake.hist[self.w] = self.h

    def res(self, block="contract"):
        with lt2_module(self.fake), summary_with(contract() if block == "contract" else block):
            return self.check(self.r0)

    def test_only_when_lt2_says_it_stands_out(self):
        r = self.res()
        en, hr = K.reasons(r, "en"), K.reasons(r, "hr")
        want = ("Earlier graduations we tracked from the same wallet: 12. Died within a day: 11 of 12 (all "
                "graduations of the same months: about 8 of 12).")
        self.assertIn(want, en)
        self.assertIn("Ranija bondanja istog novčanika koja smo pratili: 12. Umrlo unutar jednog dana: 11 od 12 "
                      "(sva bondanja istih mjeseci: oko 8 od 12).", hr)
        self.assertLessEqual(len(en), 3)
        self.assertEqual(len(en), len(hr))
        self.assertFalse(B58.search(" ".join(en + hr)))                # a reason never carries the address
        self.h["stands_out"] = False
        self.assertNotIn("same wallet", " ".join(K.reasons(self.res(), "en")))
        self.h["stands_out"] = 1                                       # only the boolean counts
        self.assertNotIn("same wallet", " ".join(K.reasons(self.res(), "en")))

    def test_hr_dates_keep_their_dot(self):
        # review UX-F12 / BR-9: a Croatian date ends with a dot ("27. 3. 2026."), also inside a sentence
        r = self.res()
        span = [f for f in K.creator_lines(r, "hr")["facts"] if f.startswith("Bondala su od")]
        self.assertEqual(len(span), 1)
        self.assertRegex(span[0], r"^Bondala su od \d{1,2}\. \d{1,2}\. \d{4}\. do \d{1,2}\. \d{1,2}\. \d{4}\.$")
        en = [f for f in K.creator_lines(r, "en")["facts"] if f.startswith("Graduated from")]
        self.assertRegex(en[0], r"^Graduated from \d{1,2} \w{3} \d{4} to \d{1,2} \w{3} \d{4}\.$")
        txt = " ".join(K.reasons(r, "hr"))
        self.assertNotIn("..", txt)
        self.assertIn("praćena od ", txt)                               # the similar-start sample, in brackets
        for m in re.finditer(r"praćena od (\d{1,2}\. \d{1,2}\. \d{4})(.)", txt):
            self.assertEqual(m.group(2), ".")

    def test_never_without_the_months_rate_next_to_it(self):
        r = self.res(block=None)                                       # no month rates: nothing to compare with
        self.assertNotIn("same wallet", " ".join(K.reasons(r, "en")))
        self.assertTrue(r["creator"]["hist"]["stands_out"])

    def test_a_risky_solana_reading_stays_first_and_three_is_the_most(self):
        net = self.net(self.r0)
        net.accounts[self.r0["token"]] = mint_acc(mint_auth=TT.AUTH)
        with lt2_module(self.fake), summary_with(contract()):
            r = self.check(self.r0, net=net)
        en = K.reasons(r, "en")
        self.assertIn("mint authority still set", en[0])
        self.assertIn("same wallet", en[1])
        self.assertLessEqual(len(en), 3)
        for bad in ("probab", "predict", "weight", "threshold", "scammer", "rugger", "serial"):
            self.assertNotIn(bad, " ".join(en).lower())

    def test_hidden_address_still_gives_the_reason_without_it(self):
        self.fake.show = False
        r = self.res()
        self.assertIsNone(r["creator"]["wallet"])
        self.assertIn("same wallet", " ".join(K.reasons(r, "en")))
        self.assertNotIn(self.w, json.dumps(r))


# ---------- limits and the calls of one check -----------------------------------------------------------------------------

class Limits(Db):
    def test_constants_unchanged(self):
        self.assertEqual((K.DAY_CAP, K.CONCURRENT, K.VISITOR_HOUR, K.CACHE_S, K.RPC_CACHE_S, K.WINDOW_H),
                         (400, 2, 30, 300, 60, 168))

    def test_one_live_check_is_two_coingecko_requests_and_one_solana_request(self):
        w = wallet("limits")
        self.fake.hist[w] = {"n": 2, "died_24h": 1, "old_24h": 2, "expected_died_24h": 1.3, "stands_out": True,
                             "rugs": 1, "rugs_known": 2, "alive_7d": 1, "old_7d": 2, "first_ts": NOW - 40 * 86400,
                             "last_ts": NOW - 20 * 86400, "items": []}
        net = Net(accounts={TT.MINT: mint_acc(), TT.GRAD_POOL: POOL_ACC,
                            PC.curve_address(TT.MINT): curve_acc_with(w)})
        K.reset()
        with mock.patch.object(PC, "curve_creator", curve_creator, create=True), lt2_module(self.fake), \
                summary_with(contract()):
            r = K.check(TT.MINT, con=self.con, now=TT.CREATED + 14 * 60, fetch=net)
        self.assertEqual(r["calls"], {"cg": 2, "rpc": 1, "cached": False})
        self.assertEqual((len(net.cg()), len(net.rpc())), (2, 1))
        body = json.loads(net.rpc()[0]["data"])
        self.assertEqual(body["method"], "getMultipleAccounts")
        self.assertEqual(len(body["params"][0]), 3)
        self.assertTrue(r["creator"]["known"] and r["rug"])

    def test_a_stored_token_makes_no_coingecko_request(self):
        r0 = self.old_alive()
        self.fake.extra[r0["pool"]] = {"creator": wallet("limits-2"), "creator_src": "gt", "rug": False}
        with lt2_module(self.fake), summary_with(contract()):
            r = self.check(r0)
        self.assertEqual((r["calls"]["cg"], r["calls"]["rpc"]), (0, 1))

    def test_en_and_hr_texts_in_step(self):
        self.assertEqual(set(K.T["en"]), set(K.T["hr"]))
        fields = re.compile(r"\{(\w*)\}")
        for k in K.T["en"]:
            self.assertEqual(sorted(fields.findall(K.T["en"][k])), sorted(fields.findall(K.T["hr"][k])), k)
            self.assertNotIn("—", K.T["en"][k] + K.T["hr"][k], k)


# ---------- items 6 and 7: the Hackathon page ------------------------------------------------------------------------------

HK_BAD = ("USD", "credit", "kredit", "cost", "trošak", "Analyst", "500,000", "500.000", "threshold", "prag", "weight",
          "težin", "formula", "Kaplan", "HACKATHON_", "LONGTAIL_", "COINGECKO_", "SOLANA_RPC", "api_key", "x-cg-",
          ".py", ".db", "/tmp/", "/home/", "—")
FIG_KEYS = ["curve", "rugs"]   # 9.12. (HK-STRANICE): the two key charts on the overview (the rest on the tracker)


def hk_main(html):
    body = html.split("<main", 1)[1].split("</main>", 1)[0]
    return re.sub(r"(?s)<style>.*?</style>", "", body)


def hk_text(html):
    return html_lib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", hk_main(html))))


def own_text(body):
    """The page's HTML without the tracker's charts (the blocks ui.longtailpub.figure fills)."""
    return re.sub(r"(?s)<div class=hk-fig>.*?</figure>\s*</div>", "", body)


def hk_part(html, a, b):
    """The page between the headings with ids `a` and `b`."""
    body = hk_main(html)
    i = body.index(f"<h2 id={a} class=s>")
    return body[i:body.index(f"<h2 id={b} class=s>", i)]


class HkBase(Db):
    """The Hackathon page over the synthetic store with the contract as summary()["lt2"] and a stand-in figure()."""

    def setUp(self):
        super().setUp()
        self.block = contract()
        self.fig_calls = []
        H._sol.update(t=0.0, db=None, data=None)

    def tearDown(self):
        H._sol.update(t=0.0, db=None, data=None)
        super().tearDown()

    def figure(self, key, d, lang, compact=False):
        self.fig_calls.append((key, lang, compact))
        return (f'<figure class=lt-fig data-key="{key}"><svg viewBox="0 0 10 10"><title>{key}</title></svg>'
                f"<figcaption>reading {key} {lang}</figcaption></figure>")

    def page(self, lang="en", block="own", figure="own", now=NOW):
        fig = self.figure if figure == "own" else figure
        ctx = mock.patch.object(LT, "figure", fig, create=True) if fig else without_attr(LT, "figure")
        with ctx, summary_with(self.block if block == "own" else block):
            return H.page(lang, now=now)

    def tiles(self, html):
        lead = hk_part(html, "answers", "numbers")
        return [tuple(html_lib.unescape(x) for x in m) for m in re.findall(
            # 9.12. (HK5): a tile ends with its source line (tests/test_hk5_offline.py reads that line)
            r"<div><b(?: class=f)?>([^<]*)</b><span>([^<]*)</span><small>([^<]*)</small>"
            r"(?:<em class=hk-src>[^<]*</em>)?</div>", lead)]


class Hackathon(HkBase):

    def test_five_tiles_with_n_and_window(self):
        en = self.tiles(self.page("en"))
        since = H._date(self.block["cohort"]["since_ts"], "en")
        self.assertEqual(en, [
            ("21%", "alive after 1 day", f"n = 1,950 · graduations since {since}"),
            ("6.2%", "alive after 7 days", f"n = 650 · graduations since {since}"),
            ("about 2.4%", "alive after 30 days",
             "(1.7-3.3%) · n = 1,500 · found later, counted from the day we found them"),
            ("39%", "rugged in their first 6 hours",
             f"820 of 2,085 measured graduations at least 6 hours old · graduations since {since}"),
            ("14%", "from a wallet that graduated a token before",
             f"300 of 2,150 graduations with a known creator · graduations since {since}")])
        hr = self.tiles(self.page("hr"))
        od = H._date(self.block["cohort"]["since_ts"], "hr")
        self.assertEqual(hr, [
            ("21 %", "živo nakon 1 dana", f"n = 1.950 · bondanja od {od}"),
            ("6,2 %", "živo nakon 7 dana", f"n = 650 · bondanja od {od}"),
            ("oko 2,4 %", "živo nakon 30 dana",
             "(1,7-3,3 %) · n = 1.500 · pronađena kasnije, brojana od dana kad smo ih pronašli"),
            ("39 %", "doživjelo rug u prvih 6 sati",
             f"820 od 2.085 izmjerenih bondanja starih barem 6 sati · bondanja od {od}"),
            ("14 %", "od novčanika koji je već imao bondanje",
             f"300 od 2.150 bondanja s poznatim kreatorom · bondanja od {od}")])

    def test_the_intro_and_the_api_table_say_what_the_tracker_measures_now(self):
        """Review N9 / N19 / BR-8: no "followed to day 7" and no "no survivorship bias" (the method says as-found
        months are too high); the intro names 30, 60 and 90 days."""
        en, hr = hk_text(self.page("en")), hk_text(self.page("hr"))
        for bad in ("followed to day 7", "survivorship", "3 days and 1 week", "7-day path"):
            self.assertNotIn(bad, en)
        for bad in ("pratimo do 7. dana", "pristranosti preživjelih", "1 tjedna", "putem do 7. dana"):
            self.assertNotIn(bad, hr)
        self.assertIn("30, 60 and 90 days", en)
        self.assertIn("dnevnim svijećama do 90. dana", hr)

    def test_the_creator_tile_counts_only_graduations_with_a_known_creator(self):
        """Review N1: the share is of the graduations seen live whose creator is known (the tracker's denominator),
        not of every graduation seen live (creators.base.n)."""
        self.block["creators"]["base"]["n"] = 9999
        en = self.tiles(self.page("en"))
        self.assertIn("300 of 2,150 graduations with a known creator", en[4][2])
        self.assertNotIn("9,999", en[4][2])

    def test_the_line_under_the_tiles_names_what_is_counted(self):
        first = H._date(self.block["window"]["first_ts"], "en")
        text = hk_text(self.page("en"))
        self.assertIn(f"pump.fun graduations since {first} (11,346; letsbonk and bags: only a few found so far). "
                      "Each graduation counts from the moment we first saw it.", text)
        self.assertIn("letsbonk i bags: zasad ih je pronađeno samo nekoliko", hk_text(self.page("hr")))
        self.block["curve"]["groups"]["bags"]["n"] = 400            # no longer "a few": the sentence does not say so
        text = hk_text(self.page("en"))
        self.assertNotIn("only a few found so far", text)
        self.assertIn(f"Graduations since {first} (11,398).", text)

    def test_no_as_found_number_anywhere_on_the_page(self):
        want = hk_main(self.page("en"))
        self.block["curve"]["as_found"]["cp"] = {k: 0.987 for k in self.block["curve"]["as_found"]["cp"]}
        self.block["where"]["as_found"] = {"rug": [987654] * 6, "slow": [987654] * 6, "n_rug": 987654,
                                           "n_slow": 987654}
        got = hk_main(self.page("en"))
        self.assertEqual(got, want)                                  # the "as found" values are not read at all
        self.assertNotIn("99%", got)
        self.assertNotIn("987", got)
        del self.block["curve"]["as_found"], self.block["where"]["as_found"]
        self.assertEqual(hk_main(self.page("en")), want)

    def test_four_compact_figures_each_with_its_link(self):
        for lang in ("en", "hr"):
            self.fig_calls.clear()
            html = self.page(lang)
            lead = hk_part(html, "answers", "numbers")
            self.assertEqual(self.fig_calls, [(k, lang, True) for k in FIG_KEYS])
            self.assertEqual(re.findall(r'data-key="(\w+)"', lead), FIG_KEYS)
            for anchor in ("alive", "rugs"):
                self.assertEqual(lead.count(f'href="{H.TRACKER[lang]}#{anchor}"'), 1)
            self.assertEqual(lead.count("<h3>"), 2)                   # two charts (the check form is above, 9.12.)
            self.assertLess(lead.index("hk-hl5"), lead.index("<figure"))
        self.assertIn("Full chart and table →", hk_text(html.replace("Cijeli graf i tablica", "Full chart and table")))

    def test_a_chart_label_wider_than_its_column_is_not_cut(self):
        # 9.12., seen at 360 px on a trial merge: the row label "pump.fun" of the rug chart lost its first letter at
        # the chart's left edge. The page's wrapper lets a chart draw into the card's padding instead.
        css = re.search(r"\.hk-fig svg\{([^}]*)\}", self.page("en"))
        self.assertIsNotNone(css)
        self.assertIn("overflow:visible", css.group(1).replace(" ", ""))
        self.assertIn("max-width:100%", css.group(1).replace(" ", ""))   # still never wider than the screen

    def test_the_check_form_posts_to_the_check_page(self):
        for lang in ("en", "hr"):
            html = self.page(lang)
            lead = hk_main(html).split("<div id=hk-try>", 1)[1].split("<h2 ", 1)[0]   # 9.12.: block 2 of the page
            self.assertIn(f'<form class=hk-form method=post action="{P.PATHS[lang]}">', lead)
            self.assertIn("name=token", lead)
            self.assertEqual(html.count(f'href="{P.PATHS[lang]}"'), 3)   # the two lines the page already had + the bar
            self.assertNotIn("?pool=", html)
            self.assertNotIn("value=", lead)                          # the field is always empty

    def test_without_figure_the_tiles_stay(self):
        html = self.page("en", figure=None)                          # as if the tracker page had no figure()
        self.assertEqual(len(self.tiles(html)), 5)
        self.assertNotIn("<figure", hk_main(html))
        self.assertNotIn("Full chart and table", html)
        self.assertIn("Survival at each age", html)

    def test_a_failing_empty_or_address_holding_figure_is_left_out(self):
        addr = wallet("in-a-figure")

        def fig(key, d, lang, compact=False):
            if key == "curve":
                raise RuntimeError("no chart")
            if key == "rugs":
                return ""
            if key == "creators":
                return f"<figure data-key=creators><a href=\"https://solscan.io/account/{addr}\">x</a></figure>"
            return self.figure(key, d, lang, compact)
        html = self.page("en", figure=fig)
        body = hk_main(html)
        self.assertEqual(re.findall(r'data-key="?(\w+)"?', body), [])   # 9.12.: where/creators are not asked for
        with mock.patch.object(H, "FIGS", (("curve", "alive"), ("rugs", "rugs"), ("where", "where"),
                                            ("creators", "creators"))):
            html = self.page("en", figure=fig)
            self.assertEqual(re.findall(r'data-key="?(\w+)"?', hk_main(html)), ["where"])
        self.assertNotIn(addr, html)
        self.assertNotIn("How many are still alive", hk_part(html, "answers", "numbers"))   # no empty heading
        self.assertEqual(len(self.tiles(html)), 5)
        with summary_with(self.block), mock.patch.object(LT, "figure", lambda *a, **k: 7, create=True):
            self.assertNotIn("<div class=hk-fig>", H.page("en", now=NOW))                       # not a string

    def test_without_the_lt2_part_the_page_is_the_one_before(self):
        for lang in ("en", "hr"):
            html = self.page(lang, block=None)
            body = hk_main(html)
            self.assertNotIn("<h2 id=answers", body)
            self.assertNotIn("<figure", body)
            self.assertIn("hk-c", body)            # 9.12. (HK-STRANICE): the form is block 2 of the page, tiles or not
            self.assertEqual(self.fig_calls, [])
            self.assertIn("hk-hl", body)
            self.assertNotIn("hk-hl5", body)
            self.assertNotIn("30 d", hk_part(html, "numbers", "coingecko"))
        d, _state = LT.summary()
        text = hk_text(self.page("en", block=None))
        self.assertIn(f"{d['all']['n']:,}", text)
        self.assertIn("graduations tracked", text)
        self.assertIn(f"n = {d['all']['cp']['24']['at_risk']:,}", text)

    def test_an_empty_or_odd_lt2_part_never_breaks_the_page(self):
        for block in ({}, {"v": 3}, {"curve": None, "rugs": [], "creators": "x", "coverage": 5, "window": None},
                      {"curve": {"groups": {"all": {"cp": {"24": None, "168": 3, "720": []}}}}}):
            html = self.page("en", block=block)
            self.assertIn("<h2 id=numbers class=s>", html)
            self.assertIn("<h2 id=judges class=s>", html)
            self.assertNotIn("Traceback", html)
        html = self.page("en", block={"v": 3})
        self.assertEqual([t[0] for t in self.tiles(html)], ["being filled"] * 5)

    def test_partly_filled_tiles_say_being_filled(self):
        cp = self.block["curve"]["groups"]["all"]["cp"]
        cp["24"].update(ripe=False, s=0.5)                           # a number is there, but it is not ripe
        cp["720"].update(ripe=False, s=0.3)
        self.block["curve"]["eta_ts"]["720"] = NOW + 5 * 86400
        self.block["rugs"]["share6h"] = None
        self.block["creators"]["repeat_share"] = None
        html = self.page("en")
        t = self.tiles(html)
        self.assertEqual(t[0], ("being filled", "alive after 1 day", "not enough tokens old enough yet"))
        self.assertEqual(t[1][0], "6.2%")
        self.assertEqual(t[2], ("being filled", "alive after 30 days",
                                f"first value about {H._date(NOW + 5 * 86400, 'en')}"))
        self.assertEqual(t[3], ("being filled", "rugged in their first 6 hours", "known for 2,085 of 2,100"))
        self.assertEqual(t[4], ("being filled", "from a wallet that graduated a token before",
                                "creator read for 11,320 of 11,398"))   # 14.12.: read, not "known" (see below)
        lead = hk_part(html, "answers", "numbers")
        self.assertNotIn("50%", lead)
        self.assertNotIn("30%", lead)
        hr = self.tiles(self.page("hr"))
        self.assertEqual(hr[0][0], "podaci se pune")
        self.assertEqual(hr[3][2], "poznato za 2.085 od 2.100")
        self.block["curve"]["eta_ts"]["720"] = None                  # no date known: no date invented
        self.assertEqual(self.tiles(self.page("en"))[2][2], "not enough tokens old enough yet")
        self.block["curve"]["eta_ts"]["720"] = NOW - 86400           # a date in the past is not a promise
        self.assertEqual(self.tiles(self.page("en"))[2][2], "not enough tokens old enough yet")
        self.block["curve"]["eta_ts"]["720"] = NOW + 400 * 86400     # nor is one more than four months away
        self.assertEqual(self.tiles(self.page("en"))[2][2], "not enough tokens old enough yet")
        self.block["curve"]["eta_ts"]["720"] = NOW + H.ETA_MAX_S
        self.assertIn("first value about ", self.tiles(self.page("en"))[2][2])

    def test_about_flag_and_small_groups(self):
        self.block["rugs"]["share6h"] = {"n": 2085, "rug": 820, "about": True}
        self.assertEqual(self.tiles(self.page("en"))[3][0], "about 39%")
        self.block["rugs"]["share6h"] = {"n": 12, "rug": 6, "about": False}      # too few to be a share
        self.assertEqual(self.tiles(self.page("en"))[3][0], "being filled")
        self.block["rugs"]["share6h"] = {"n": 100, "rug": 140, "about": False}   # more rugs than tokens: not shown
        self.assertEqual(self.tiles(self.page("en"))[3][0], "being filled")
        cp = self.block["curve"]["groups"]["all"]["cp"]["720"]
        cp.update(lo=0.5, hi=0.6)                                    # a range that does not hold its value
        self.assertEqual(self.tiles(self.page("en"))[2][0], "being filled")

    def survival_rows(self, html):
        part = hk_part(html, "numbers", "coingecko")
        table = part[part.index("<h3>"):]
        table = table[:table.index("</table>")]
        return [[html_lib.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", r)]
                for r in re.findall(r"<tr>(<td.*?)</tr>", table)]

    def test_survival_table_is_the_tiles_numbers_with_30_60_90_days(self):
        rows = self.survival_rows(self.page("en"))
        # review N2 / BR-3: n is how many are old enough (`old`, the tracker's count), never `known`; the range of a
        # ripe short age is filled as on the tracker
        self.assertEqual(rows, [["1 h", "58%", "56-60%", "2,140"], ["6 h", "33%", "31-35%", "2,100"],
                                ["24 h", "21%", "19-23%", "1,950"], ["3 d", "11%", "9.6-12%", "1,500"],
                                ["7 d", "6.2%", "5.0-7.6%", "650"],
                                ["30 d", "about 2.4%", "1.7-3.3%", "1,500"], ["60 d", "about 1.5%", "0.9-2.4%", "900"],
                                ["90 d", "being filled", "", "600"]])
        hr = self.survival_rows(self.page("hr"))
        self.assertEqual(hr[5], ["30 d", "oko 2,4 %", "1,7-3,3 %", "1.500"])
        self.assertEqual(hr[7], ["90 d", "podaci se pune", "", "600"])
        text = hk_text(self.page("en"))
        self.assertIn("After 7 days: graduations we found later, counted from the day we found them.", text)
        self.assertNotIn("graduations tracked", text)                 # the three old tiles gave way to the five

    def test_an_unripe_checkpoint_is_never_a_value_in_the_table(self):
        cp = self.block["curve"]["groups"]["all"]["cp"]
        cp["72"].update(ripe=False, s=0.44)
        cp["2160"].update(ripe=True, s=None)                         # ripe without a number
        rows = self.survival_rows(self.page("en"))
        self.assertEqual(rows[3][:2], ["3 d", "being filled"])
        self.assertEqual(rows[7][:2], ["90 d", "being filled"])
        self.assertNotIn("44%", hk_text(self.page("en")))

    def test_ripeness_rule_without_the_lt2_part(self):
        base, _state = LT.summary()
        d = copy.deepcopy(base)
        c = d["all"]["cp"]["168"]
        shown = LT._pct(c["survival"], "en")
        c["survival"], c["old"] = 0.4321, LT.MIN_GROUP - 1          # too few old enough, and no `ripe` key
        c.pop("ripe", None)
        with summary_with(None, base=d):
            html = H.page("en", now=NOW)
        rows = self.survival_rows(html)
        self.assertEqual(rows[-1][:2], ["7 d", "being filled"])
        self.assertNotIn("43%", hk_text(html))
        self.assertIn("being filled", hk_part(html, "numbers", "coingecko").split("<h3>")[0])   # the old tile too
        c["ripe"] = True                                             # the key decides where it is present
        with summary_with(None, base=d):
            self.assertEqual(self.survival_rows(H.page("en", now=NOW))[-1][1], "43%")
        c.update(ripe=False, old=10 ** 6)
        with summary_with(None, base=d):
            self.assertEqual(self.survival_rows(H.page("en", now=NOW))[-1][1], "being filled")
        self.assertTrue(shown)

    def test_launchpad_rows_show_too_few_instead_of_an_unripe_value(self):
        text = hk_text(self.page("en"))
        part = text[text.index("By launchpad"):text.index("Freshest graduations")]
        self.assertIn("pump.fun 11,346", part)
        self.assertIn("bags small sample 43", part)
        # review UX-F3: the share carries the n it comes from, under a header that does not claim to be its n
        self.assertIn("6.2% · n = 648", part)
        self.assertIn("Graduations found", part)
        self.assertNotIn("Graduations (n)", part)
        self.assertIn("6,2 % · n = 648", hk_text(self.page("hr")))
        g = self.block["curve"]["groups"]["bags"]["cp"]
        if g["24"].get("ripe"):
            g["24"].update(ripe=False, s=0.77)
            text = hk_text(self.page("en"))
            part = text[text.index("By launchpad"):text.index("Freshest graduations")]
        self.assertIn("too few so far", part)
        self.assertNotIn("77%", part)
        self.assertIn("zasad premalo", hk_text(self.page("hr")))

    def test_no_address_no_forbidden_word_and_noindex_in_every_state(self):
        for block in ("own", None, {"v": 3}):
            for lang in ("en", "hr"):
                html = self.page(lang, block=block)
                body = hk_main(html)
                self.assertIsNone(re.search(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b", body), (lang, block))
                for bad in HK_BAD + ("$",):
                    self.assertNotIn(bad, body, (lang, bad))
                self.assertRegex(html, r'<meta name="?robots"? content="noindex')
                # the judges' part explains the words, and a chart of the tracker may draw its grey line; no tile,
                # table or sentence of this page's own carries such a number
                above = own_text(body[:body.index("<h2 id=judges class=s>")]).lower()
                self.assertNotIn("as found", above)
                self.assertNotIn("kako je nađeno", above)

    def test_every_rug_text_names_the_first_six_hours(self):
        for key, v in H.T["en"].items():
            if isinstance(v, str) and re.search(r"\brug", v.lower()) and not key.startswith("fg_"):
                self.assertIn("first 6 hours", v, key)
                self.assertIn("prvih 6 sati", H.T["hr"][key], key)
        self.assertIn("first 6 hours", H.T["en"]["ld_rug"])

    def test_en_and_hr_texts_in_step(self):
        self.assertEqual(set(H.T["en"]), set(H.T["hr"]))
        fields = re.compile(r"\{(\w*)\}")
        for k, v in H.T["en"].items():
            if isinstance(v, str):
                self.assertEqual(sorted(fields.findall(v)), sorted(fields.findall(H.T["hr"][k])), k)
        self.assertEqual(len(self.tiles(self.page("en"))), len(self.tiles(self.page("hr"))))


# ---------- item 8: how CoinGecko and Solana are used -----------------------------------------------------------------------

class HackathonJobs(HkBase):
    MARK = {"life": "Day candles after the first week", "crash": "to find rugs", "creator": "Token info: the wallet",
            "capture": "read again days later", "cohort": "12 sample days found on Solana",
            "dumpers": "Trades around a rug"}

    def cg(self, lang="en", direct=None, usage="real", block="own"):
        ctx = [mock.patch.object(H, "_job_calls", return_value=direct or {})]
        if usage != "real":
            ctx.append(mock.patch.object(H, "_usage", return_value=usage))
        with contextlib.ExitStack() as st:
            for c in ctx:
                st.enter_context(c)
            html = self.page(lang, block=block)
        return hk_part(html, "coingecko", "solana")

    def test_job_names_as_the_collection_counts_them(self):
        self.assertEqual(H.LT2_JOBS, ("life", "crash", "creator", "capture", "cohort", "dumpers"))
        for lang in ("en", "hr"):
            names = [r[0] for r in H.JOB_ROWS[lang]]
            self.assertEqual(len(names), len(set(names)))
            for job in H.LT2_JOBS + ("live", "hist", "deep_hist", "check", "meta"):
                self.assertIn(job, names, (lang, job))
        self.assertEqual([r[0] for r in H.JOB_ROWS["en"]], [r[0] for r in H.JOB_ROWS["hr"]])
        self.assertEqual([r[1].split(" (")[0] for r in H.JOB_ROWS["en"]],
                         [r[1].split(" (")[0] for r in H.JOB_ROWS["hr"]])   # the same endpoints in both languages

    def test_a_row_only_for_a_job_that_made_calls(self):
        part = self.cg()                                              # the test store has no LT2 job yet
        for mark in self.MARK.values():
            self.assertNotIn(mark, part)
        part = self.cg(direct={"cohort": 3210, "crash": 55, "life": 0})
        text = re.sub(r"<[^>]+>", " ", part)
        self.assertIn(self.MARK["cohort"], text)
        self.assertIn("3,210", text)
        self.assertIn(self.MARK["crash"], text)
        self.assertIn("in their first 6 hours", text)
        for job in ("life", "creator", "capture", "dumpers"):
            self.assertNotIn(self.MARK[job], text, job)
        self.assertIn("/pools/{pool}/ohlcv/hour", text)
        hr = re.sub(r"<[^>]+>", " ", self.cg("hr", direct={"cohort": 3210, "life": 7}))
        self.assertIn("3.210", hr)
        self.assertIn("iz 12 uzorkovanih dana pronađenog na Solani", hr)
        self.assertIn("Dnevne svijeće nakon prvog tjedna", hr)

    def test_every_new_row_when_all_have_calls_and_no_double_count(self):
        direct = {j: 100 + i for i, j in enumerate(H.LT2_JOBS)}
        text = re.sub(r"<[^>]+>", " ", self.cg(direct=direct))
        for job, mark in self.MARK.items():
            self.assertIn(mark, text, job)
        # once usage() knows a job by name, its number is the one shown (the same table, not added twice)
        u = dict(LT.usage())
        u["jobs"] = dict(u["jobs"], life=4321)
        text = re.sub(r"<[^>]+>", " ", self.cg(direct={"life": 4321}, usage=u))
        self.assertEqual(text.count("4,321"), 1)

    def test_job_calls_reads_the_calls_table(self):
        got = H._job_calls()
        want = {j: int(n) for j, n in self.con.execute("SELECT job, SUM(n) FROM calls GROUP BY job")}
        self.assertEqual(got, want)
        self.assertTrue(got.get("live"))
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.tmp.name, "nema.db")}):
            self.assertEqual(H._job_calls(), {})                     # no store: nothing, and no file is created
            self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "nema.db")))

    def test_solana_lines_only_when_the_data_is_there(self):
        en = hk_text(self.page("en"))
        sol = en[en.index("How Solana is used"):en.index("For the judges")]
        # 14.12. (judge check): "known for 13,826 graduations" stood next to the tracker's "whose creator we know
        # (n = 12,471)": the first is how many were read, the second the tracker's own count of known creators
        self.block["creators"]["n_known"] = 10100
        en = hk_text(self.page("en"))
        sol = en[en.index("How Solana is used"):en.index("For the judges")]
        self.assertIn("The creator wallet of a pump.fun token is read from its bonding-curve account, 100 tokens per "
                      "call. A wallet is checked to be an ordinary wallet before it is listed. The creator was read "
                      "for 11,320 graduations so far. A creator wallet is known for 10,100 of them.", sol)
        self.assertNotIn("The creator is known for", sol)
        self.assertIn("pump.fun migrations per day are counted on Solana; for the sample days (12) every migration "
                      "was read (2,900) to check how many graduations we found.", sol)
        hr = hk_text(self.page("hr"))
        self.assertIn("Kreator je dosad pročitan za 11.320 bondanja. Novčanik kreatora poznat je za 10.100 od njih.",
                      hr)
        for known in (None, 0, 11321, "x"):                           # no count, or one that cannot be right
            self.block["creators"]["n_known"] = known
            sol = hk_text(self.page("en"))
            self.assertIn("The creator was read for 11,320 graduations so far. pump.fun migrations", sol)
            self.assertNotIn("A creator wallet is known for", sol)
        self.assertIn("za uzorkovane dane (12) pročitana je svaka migracija (2.900)", hr)
        self.block["cohort"].update(chain_days=0, chain_n=0)          # no sample day read yet: the short sentence
        en = hk_text(self.page("en"))
        self.assertIn("pump.fun migrations per day are counted on Solana to check how many graduations we found.", en)
        self.assertNotIn("sample days (", en)
        for m in self.block["months"]:
            m["coverage_src"], m["coverage"] = None, None
        self.block["coverage"]["creator"]["done"] = 0
        en = hk_text(self.page("en"))
        self.assertNotIn("migrations per day", en)
        self.assertNotIn("bonding-curve account, 100 tokens", en)
        en = hk_text(self.page("en", block=None))
        self.assertNotIn("migrations per day", en)
        self.assertNotIn("100 tokens per call", en)


# ---------- item 9: "For the judges" ------------------------------------------------------------------------------------

def offering(*names):
    """A stand-in longtail.lt2 that offers exactly these functions."""
    m = types.ModuleType("longtail.lt2")
    for n in names:
        setattr(m, n, lambda *a, **k: None)
    return m


class HackathonJudges(HkBase):
    ALL = ("counts", "main", "public_json", "survival_csv")
    METHOD = ("jm_dead", "jm_rug", "jm_creator", "jm_entry", "jm_found")

    def judges(self, lang="en", block="own", mod="all"):
        with lt2_module(offering(*self.ALL) if mod == "all" else mod):
            html = self.page(lang, block=block)
        return hk_part(html, "judges", "readme"), html

    def test_share_of_pump_fun_and_the_method_with_the_lt2_part(self):
        part, html = self.judges("en")
        text = html_lib.unescape(re.sub(r"<[^>]+>", " ", part))
        self.assertIn("pump.fun is 99.5% of the sample (11,346 of 11,398 graduations). letsbonk and bags: only a few "
                      "found so far. That is a gap in our discovery, not a finding about those launchpads.", text)
        self.assertIn("<h3>The method in plain words</h3><ul>", part)
        self.assertEqual(part.count("<li>"), len(self.METHOD))
        for key in self.METHOD:
            self.assertIn(H.T["en"][key], text, key)
        for must in ("at or below a tenth of the graduation price", "Dead is final", "Rug in the first 6 hours",
                     "80% or more within 5 minutes", "half of the level before the fall",
                     "the creator wallet written in the token's pump.fun curve account",
                     "Each graduation counts from when we first saw it", "“as found” are too high",
                     "No tile or table on this page uses them"):
            self.assertIn(must, text)
        self.assertIn('<a href="/graduation-survival#method">Method and data on the tracker →</a>', part)
        part, _html = self.judges("hr")
        text = html_lib.unescape(re.sub(r"<[^>]+>", " ", part))
        self.assertIn("pump.fun čini 99,5 % uzorka (11.346 od 11.398 bondanja). letsbonk i bags: zasad ih je "
                      "pronađeno samo nekoliko. To je rupa u našem pronalaženju, a ne nalaz o tim launchpadima.", text)
        for key in self.METHOD:
            self.assertIn(H.T["hr"][key], text, key)
        self.assertIn("Rug u prvih 6 sati", text)
        self.assertIn('<a href="/hr/prezivljavanje-nakon-bondanja#method">', part)

    def test_the_share_is_computed_and_the_gap_sentence_only_while_the_others_are_few(self):
        g = self.block["curve"]["groups"]
        g["letsbonk"]["n"], g["bags"]["n"] = 2000, 1654                # 11,346 of 15,000 = 75.64 %
        text = html_lib.unescape(re.sub(r"<[^>]+>", " ", self.judges("en")[0]))
        self.assertIn("pump.fun is 75.6% of the sample (11,346 of 15,000 graduations).", text)
        self.assertNotIn("a gap in our discovery", text)
        g["letsbonk"]["n"], g["bags"]["n"] = 0, None                   # nothing else found at all
        text = html_lib.unescape(re.sub(r"<[^>]+>", " ", self.judges("en")[0]))
        self.assertIn("pump.fun is 100% of the sample (11,346 of 11,346 graduations). letsbonk and bags: only a few",
                      text)
        del g["pump.fun"]                                             # cannot be read: no sentence, the rest stays
        part = self.judges("en")[0]
        self.assertNotIn("pump.fun is", part)
        self.assertIn("The method in plain words", part)

    def test_one_decimal_rounded_down(self):
        self.assertEqual(H._pct1(0.995438, "en"), "99.5%")
        self.assertEqual(H._pct1(0.995438, "hr"), "99,5 %")
        self.assertEqual(H._pct1(0.99996, "en"), "99.9%")             # never "100%" while something else was found
        self.assertEqual(H._pct1(1.0, "en"), "100%")
        self.assertEqual(H._pct1(0.5, "hr"), "50,0 %")

    def test_data_files_and_counts_command_only_when_lt2_offers_them(self):
        cmd = "<code>python3 -m longtail.lt2 --counts</code>"
        links = ('<a href="/graduation-survival/data.json" rel=nofollow>data.json</a> · '
                 '<a href="/graduation-survival/survival.csv" rel=nofollow>survival.csv</a>')
        for lang in ("en", "hr"):
            part, _html = self.judges(lang)
            self.assertIn(cmd, part, lang)
            self.assertIn(links, part, lang)
            self.assertIn(H.esc(H.T[lang]["jd_repro"]), part, lang)
            self.assertIn(H.esc(H.T[lang]["jd_data"]), part, lang)
            self.assertIn(f"{links}. {H.esc(H.T[lang]['jd_src'])}</p>", part, lang)   # 9.12. (F7): the files' source
            self.assertIn("CoinGecko on-chain API (GeckoTerminal)", H.T[lang]["jd_src"])
        for mod in (None, offering(), offering("counts"), offering("public_json")):   # absent or half there
            part, _html = self.judges("en", mod=mod)
            self.assertNotIn("longtail.lt2", part)
            self.assertNotIn("data.json", part)
            self.assertNotIn("survival.csv", part)
            self.assertIn("The method in plain words", part)          # the method and the share need no module
            self.assertIn("pump.fun is 99.5% of the sample", part)
        part, _html = self.judges("en", mod=offering("counts", "main"))
        self.assertIn(cmd, part)
        self.assertNotIn("data.json", part)
        part, _html = self.judges("en", mod=offering("public_json", "survival_csv"))
        self.assertNotIn("longtail.lt2", part)
        self.assertIn(links, part)

    def test_without_the_lt2_part_the_section_is_the_one_from_before(self):
        for lang in ("en", "hr"):
            for block in (None, "not a dict"):
                part, html = self.judges(lang, block=block)
                with summary_with(None) as d:
                    self.assertEqual(part, H._judges(lang))
                    self.assertEqual(part, H._judges(lang, d))
                for key in self.METHOD + ("jm_h", "jd_data", "jd_repro", "jd_gap"):
                    self.assertNotIn(H.esc(H.T[lang][key])[:40], part, (lang, key))
                self.assertNotIn("longtail.lt2", html)
                self.assertNotIn("data.json", html)

    def test_the_lines_of_before_are_kept_and_the_check_link_count_stays(self):
        for lang in ("en", "hr"):
            part, html = self.judges(lang)
            self.assertIn("python3 -m unittest tests.test_longtail_offline tests.test_longtailui_offline", part)
            self.assertIn(f'<a href="{P.PATHS[lang]}">{P.T[lang]["title"]}</a>', part)
            self.assertIn("<code>python3 -m longtail.check &lt;mint&gt;</code>", part)
            self.assertEqual(html.count(f'href="{P.PATHS[lang]}"'), 3)   # the shared test's count + the cluster bar
            self.assertLess(part.index("python3 -m longtail.check"), part.index("python3 -m longtail.lt2"))

    def test_a_failure_in_the_new_part_keeps_the_lines_of_before(self):
        with mock.patch.object(H, "_pump_share", side_effect=RuntimeError("no groups")), \
                mock.patch("builtins.print"):
            part, html = self.judges("en")
        self.assertIn("python3 -m unittest tests.test_longtail_offline", part)
        self.assertIn("python3 -m longtail.check", part)
        self.assertNotIn("The method in plain words", part)
        self.assertIn("<h2 id=readme class=s>", html)

    def test_no_forbidden_word_no_address_and_both_languages_in_step(self):
        for lang in ("en", "hr"):
            part, _html = self.judges(lang)
            for bad in HK_BAD + ("$", "scammer", "rugger", "serial", "prevarant", "ruger"):
                self.assertNotIn(bad, part, (lang, bad))
            self.assertIsNone(re.search(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b", part), lang)
        en, hr = self.judges("en")[0], self.judges("hr")[0]
        for tag in ("<p", "<li>", "<a ", "<code>", "<h3>"):
            self.assertEqual(en.count(tag), hr.count(tag), tag)


class RealPieces(HkBase):
    """The real pieces of the other lanes of Graduation Survival 2. Each test is skipped while its piece is not in this
    tree; once the lanes are merged none of them may be skipped (the handover says so)."""

    def test_the_real_figure_fills_the_slots_it_has_a_chart_for(self):
        real = vars(LT).get("figure")
        if not callable(real):
            self.skipTest("ui.longtailpub.figure is not merged into this tree yet")
        addr = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")
        for lang in ("en", "hr"):
            with summary_with(self.block) as d:
                shown = 0
                for key in FIG_KEYS:
                    out = real(key, d, lang, compact=True)             # the call the page makes: it must not raise
                    self.assertIsInstance(out, str, key)
                    shown += bool(out.strip()) and not addr.search(out)
                html = H.page(lang, now=NOW)
            lead = hk_part(html, "answers", "numbers")
            self.assertEqual(lead.count("<div class=hk-fig>"), shown, lang)
            self.assertGreater(shown, 0, "no chart at all for the contract's data")
            self.assertEqual(len(self.tiles(html)), 5)
            self.assertIsNone(addr.search(hk_main(html)), lang)
            body = hk_main(html)
            own = own_text(body[:body.index("<h2 id=judges class=s>")]).lower()
            self.assertNotIn("as found", own)                          # outside the charts: no such number or word
            self.assertNotIn("kako je nađeno", own)
            self.assertNotIn("$", own_text(body))

    def test_the_real_lt2_takes_the_calls_the_check_and_the_page_make(self):
        try:
            from longtail import lt2
        except ImportError:
            self.skipTest("longtail/lt2.py is not merged into this tree yet")
        import inspect
        w, pool = wallet("real-lt2"), "pool"
        inspect.signature(lt2.fate_one).bind(self.con, pool)
        inspect.signature(lt2.creator_history).bind(self.con, w, before_ts=NOW, limit=K.CREATOR_ROWS,
                                                    exclude_pool=pool, month_rates=None)
        inspect.signature(lt2.month_rates).bind(self.block)
        inspect.signature(lt2.listable).bind(self.con, w)
        self.assertIsInstance(lt2.show_wallets(), bool)
        self.assertFalse(isinstance(lt2.not_shown(), (str, bytes)))
        w in lt2.not_shown()                                           # a container of addresses
        self.assertTrue(H._offers(lt2, "counts", "main"), "the counts command of the judges' section")
        self.assertTrue(H._offers(lt2, "public_json", "survival_csv"), "the two data files of the judges' section")
        with summary_with(self.block):
            part = hk_part(H.page("en", now=NOW), "judges", "readme")
        self.assertIn("python3 -m longtail.lt2 --counts", part)
        self.assertIn("/graduation-survival/data.json", part)

    def test_the_real_curve_reader_reads_the_account_the_check_fetches(self):
        real = vars(PC).get("curve_creator")
        if not callable(real):
            self.skipTest("pumpcurve.curve_creator is not merged into this tree yet")
        import base64
        w = wallet("real-reader")
        raw = base64.b64decode(curve_acc_with(w)["data"][0])
        self.assertEqual(tuple(real(raw)), (w, False))
        self.assertEqual(K._curve_creator(raw), {"wallet": w, "pda": False})
        self.assertIsNone(K._curve_creator(base64.b64decode(curve_acc(1)["data"][0])))   # no creator in the bytes


class ChartMarker(unittest.TestCase):
    def test_a_death_after_the_charts_seven_days_draws_no_marker(self):
        res = {"state": "graduated", "path": [(0.0, 1.0), (24.0, 1.4), (168.0, 0.8)], "path_src": "candles",
               "fate": {"dead": True, "dead_after_h": 400.0}}
        self.assertNotIn('class="d"', P._spark(res, "en"))
        res["fate"]["dead_after_h"] = 100.0
        self.assertIn('class="d"', P._spark(res, "en"))
        res["fate"]["dead_after_h"] = 170.5      # the last hourly candle of the tracker's window: as before
        self.assertIn('class="d"', P._spark(res, "en"))


if __name__ == "__main__":
    unittest.main()
