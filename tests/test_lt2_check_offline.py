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
                self.assertEqual(K.pool_fate(self.con, p), ref.get(p))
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
        self.assertEqual(mine, ref)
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
                     "Died within a day: 2 of 3 (all graduations of the same months: about 1.6 of 3).",
                     "Rug in the first 6 hours: 1 of 3 measured.", "Alive at 7 days: 0 of 2.", "Graduated from ",
                     "rug in its first 6 hours", "alive at 7 days", "Facts only (counts and dates).",
                     f'<a href="{LT.PUB["en"]}#method">How we count</a>'):
            self.assertIn(want, en)
        for want in ("Tko ga je lansirao", "Ranija bondanja ovog novčanika koja smo pratili: 3.",
                     "Umrlo unutar jednog dana: 2 od 3 (sva bondanja istih mjeseci: oko 1,6 od 3).",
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
        self.assertIn("Died within a day: 2 of 3 (all graduations of the same months: about 1.6 of 3).", en)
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
        # the wallet check read it (a row exists) and lt2 still says no: never shown
        rw = sqlite3.connect(self.path)
        rw.execute("CREATE TABLE IF NOT EXISTS wallet_kind(wallet TEXT PRIMARY KEY, kind TEXT, checked_ts INTEGER)")
        rw.execute("INSERT OR REPLACE INTO wallet_kind VALUES(?,?,?)", (self.w, "program", NOW))
        rw.commit()
        try:
            en, _hr = self.both()
            self.assertNotIn(short(self.w), en)
        finally:
            rw.execute("DROP TABLE wallet_kind")                    # the test's own table in its temporary database
            rw.commit()
            rw.close()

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
        ctx = mock.patch.object(PC, "curve_creator", fake_fn, create=True) if fake_fn else contextlib.nullcontext()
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
        self.assertIn("Died within a day: 2 of 2 (all graduations of the same months: about 1.1 of 2).", en)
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
        en, _net = self.live(w, fake_fn=None)                        # the collection lane's reader is not there yet
        self.assertFalse(hasattr(PC, "curve_creator"), "this test covers the state before the reader is merged")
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
