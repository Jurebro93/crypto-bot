"""Graduation Survival 2 on the tracker page (LT2 lane B, 9.12.2026): ui/longtailpub.py and ui/ltsvg.py.

Honest survival (each graduation counts from the age at which we first saw it) through the keys the other pages read,
the months and the first 30 minutes as found, the fallback without longtail/lt2 and without delayed entry in
analyze.km, the Graduation Survival 2 block (the data contract, tests/data/lt2_ugovor_stranica.json) under "lt2", a copy
on disk from before the block, the chart functions, and the page in English and Croatian with a full, an empty and no
block: sections in order, every figure with its title, description, table and n, colours only as CSS variables,
addresses only with the owner switch on, no label words, no number without "first 6 hours" next to a rug.
Offline: a synthetic database, no network."""
import copy
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from contextlib import redirect_stdout
from html import unescape
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from longtail import analyze  # noqa: E402
from ui import longtailpub as L  # noqa: E402
from ui import ltsvg as S  # noqa: E402
from test_longtailui_offline import INTERNAL, NOW, SECRET, build_db  # noqa: E402

with open(os.path.join(HERE, "data", "lt2_ugovor_stranica.json"), encoding="utf-8") as _f:
    FIX = json.load(_f)
BASE_KM = analyze.km   # the function as this checkout has it (with or without delayed entry)


def km_plain(items, checkpoints=analyze.CHECKPOINTS):
    """Kaplan-Meier as the tracker had it before 9.12.: every graduation from its start, no `entry` argument."""
    times = sorted({e for e, _ in items if e is not None})
    s, curve = 1.0, []
    for t in times:
        at_risk = sum(1 for e, last in items if (e if e is not None else last) >= t)
        deaths = sum(1 for e, _ in items if e == t)
        if at_risk:
            s *= 1 - deaths / at_risk
        curve.append((t, s))
    res = {}
    for cp in checkpoints:
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        res[cp] = {"survival": round(val, 4),
                   "at_risk": sum(1 for e, last in items if (e if e is not None else last) >= cp)}
    return res, curve


def km_entry(items, checkpoints=analyze.CHECKPOINTS, entry=None):
    """The reference for delayed entry (what longtail/analyze.km does with `entry`): a graduation is at risk at age t
    only when we saw it before t and it lived at least to t; one already dead when we found it never counts."""
    ent = list(entry) if entry is not None else [0.0] * len(items)
    exits = [(e if e is not None else last) for e, last in items]
    times = sorted({e for (e, _l), en in zip(items, ent) if e is not None and en < e})
    s, curve = 1.0, []
    for t in times:
        at_risk = sum(1 for x, en in zip(exits, ent) if en < t <= x)
        deaths = sum(1 for (e, _l), en in zip(items, ent) if e == t and en < t)
        if at_risk:
            s *= 1 - deaths / at_risk
        curve.append((t, s))
    res = {}
    for cp in checkpoints:
        val = 1.0
        for t, sv in curve:
            if t <= cp:
                val = sv
        res[cp] = {"survival": round(val, 4), "at_risk": sum(1 for x, en in zip(exits, ent) if en < cp <= x)}
    return res, curve


def fake_lt2(**fn):
    """A stand-in for longtail/lt2 with just the given functions."""
    m = types.ModuleType("fake_lt2")
    for k, v in fn.items():
        setattr(m, k, v)
    return m


class Plumbing(unittest.TestCase):
    """Item 1: pool_fates, _group, _lite, compute and summary."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        # young pools are seen 60 s after creation (the live collector), old ones 8 days after (the night history)
        build_db(cls.path, counts={"pump.fun": 400, "letsbonk": 60, "bags": 30}, sniper_share=0.9, late_h=192)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        self.no_lt2 = mock.patch.object(L, "_lt2", return_value=None)   # longtail/lt2 is another lane's module
        self.no_lt2.start()
        L.drop_cache()

    def tearDown(self):
        self.no_lt2.stop()
        self.env.stop()
        L.drop_cache()

    def rows(self):
        con = L._ro(self.path)
        try:
            return L.pool_fates(con)
        finally:
            con.close()

    def compute(self, **kw):
        con = L._ro(self.path)
        try:
            return L.compute(con, now=NOW, **kw)
        finally:
            con.close()

    def test_fallback_rows_carry_the_age_we_first_saw_them(self):
        rows = self.rows()
        self.assertTrue(rows)
        live = [r for r in rows if r["entry_h"] < 1]
        hist = [r for r in rows if r["entry_h"] >= 1]
        self.assertTrue(live and hist)
        for r in live:
            self.assertAlmostEqual(r["entry_h"], 60 / 3600, places=3)
        for r in hist:
            self.assertAlmostEqual(r["entry_h"], 8 * 24, places=3)
        for k in ("pool", "launchpad", "created_ts", "event", "last", "peak_x", "fdv0", "fdv_now", "last_ts", "name"):
            self.assertIn(k, rows[0], k)   # every key the page read before is still there

    def test_a_missing_first_sight_counts_from_the_start(self):
        self.assertEqual(L._entry_h({"created_ts": 1000, "first_seen_ts": None}), 0)
        self.assertEqual(L._entry_h({"created_ts": None, "first_seen_ts": 5000}), 0)
        self.assertEqual(L._entry_h({"created_ts": 5000, "first_seen_ts": 1000}), 0)   # never negative
        self.assertAlmostEqual(L._entry_h({"created_ts": 1000, "first_seen_ts": 8200}), 2.0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "survival.db")
            build_db(path, counts={"pump.fun": 30, "letsbonk": 5, "bags": 5}, calls_days=1)
            con = sqlite3.connect(path)
            pool = con.execute("SELECT pool FROM pools ORDER BY created_ts LIMIT 1").fetchone()[0]
            con.execute("UPDATE pools SET first_seen_ts = NULL WHERE pool = ?", (pool,))
            con.commit()
            con.close()
            ro = L._ro(path)
            try:
                row = next(r for r in L.pool_fates(ro) if r["pool"] == pool)
            finally:
                ro.close()
            self.assertEqual(row["entry_h"], 0)

    def test_without_delayed_entry_in_analyze_the_numbers_are_as_before(self):
        with mock.patch.object(analyze, "km", km_plain):
            self.assertFalse(L._km_takes_entry())
            d, rows = self.compute(), self.rows()
        ref, _curve = km_plain([(r["event"], r["last"]) for r in rows])
        old = analyze.old_enough([r["created_ts"] for r in rows], NOW)
        for cp in analyze.CHECKPOINTS:
            c = d["all"]["cp"][str(cp)]
            self.assertEqual((c["survival"], c["at_risk"], c["old"]), (ref[cp]["survival"], ref[cp]["at_risk"], old[cp]))
            self.assertEqual(c["ripe"], L._ripe(old[cp]))

    def test_with_delayed_entry_the_early_ages_come_from_the_rows_we_saw_live(self):
        with mock.patch.object(analyze, "km", km_entry):
            self.assertTrue(L._km_takes_entry())
            d, rows = self.compute(), self.rows()
        live = [r for r in rows if r["entry_h"] < 1]
        ref_live, _c = km_plain([(r["event"], r["last"]) for r in live])
        pooled, _c = km_plain([(r["event"], r["last"]) for r in rows])
        for cp in (1, 6, 24, 72):
            c = d["all"]["cp"][str(cp)]
            self.assertEqual(c["survival"], ref_live[cp]["survival"], cp)       # the live rows' value ...
            self.assertEqual(c["at_risk"], ref_live[cp]["at_risk"], cp)
        self.assertNotEqual(d["all"]["cp"]["24"]["survival"], pooled[24]["survival"])   # ... not the pooled one
        # old: only rows seen before the checkpoint that are at least that old; ripe from it
        for cp in analyze.CHECKPOINTS:
            want = sum(1 for r in rows if r["entry_h"] < cp and NOW - r["created_ts"] >= cp * 3600)
            self.assertEqual(d["all"]["cp"][str(cp)]["old"], want, cp)
            self.assertEqual(d["all"]["cp"][str(cp)]["ripe"], L._ripe(want), cp)
        self.assertLess(d["all"]["cp"]["24"]["old"], len(rows))   # the history rows are not "old enough at 24 h"
        # the same honest numbers through the keys the check page, the token card and /hackathon read
        lp = [r for r in live if r["launchpad"] == "pump.fun"]
        self.assertEqual(d["launchpads"]["pump.fun"]["cp"]["24"]["survival"],
                         km_plain([(r["event"], r["last"]) for r in lp])[0][24]["survival"])
        for key, g in d["similar"].items():
            name, band = key.split("|")
            items = [r for r in rows if r["launchpad"] == name and L._bucket_fdv(r["fdv0"]) == band]
            want = km_entry([(r["event"], r["last"]) for r in items], (24, 168), entry=[r["entry_h"] for r in items])[0]
            self.assertEqual((g["s24"], g["s168"]), (want[24]["survival"], want[168]["survival"]), key)
            self.assertEqual(g["old24"], sum(1 for r in items if r["entry_h"] < 24 and NOW - r["created_ts"] >= 86400))
        for band, g in d["fdv"].items():
            items = [r for r in rows if L._bucket_fdv(r["fdv0"]) == band]
            want = km_entry([(r["event"], r["last"]) for r in items], entry=[r["entry_h"] for r in items])[0]
            self.assertEqual(g["cp"]["24"]["survival"], want[24]["survival"], band)

    def test_months_and_the_first_30_minutes_stay_as_found(self):
        with mock.patch.object(analyze, "km", km_entry):
            d, rows = self.compute(), self.rows()
        seen = 0
        for m, by in d["months"].items():
            for lp, g in by.items():
                items = [r for r in rows if L._month(r["created_ts"]) == m and r["launchpad"] == lp]
                want = km_plain([(r["event"], r["last"]) for r in items], (24, 168))[0]
                self.assertEqual((g["n"], g["s24"], g["s168"]), (len(items), want[24]["survival"], want[168]["survival"]))
                self.assertEqual(g["old24"], sum(1 for r in items if NOW - r["created_ts"] >= 86400))
                seen += 1
        self.assertGreater(seen, 2)
        a, b = d["first30_win"]
        items = [r for r in rows if a <= r["created_ts"] <= b]
        want = km_plain([(r["event"], r["last"]) for r in items], (24, 168))[0]
        self.assertEqual((d["first30_all"]["n"], d["first30_all"]["s24"]), (len(items), want[24]["survival"]))
        self.assertTrue(any(r["entry_h"] >= 1 for r in items))   # history rows are in that comparison row
        self.assertTrue(d["first30"])

    def test_every_key_the_other_readers_use_is_still_there(self):
        d = self.compute()
        self.assertEqual(d["v"], L.DATA_V)
        self.assertEqual(L.DATA_V, 4)
        for k in ("v", "computed", "n", "launchpads", "all", "fdv", "snipers", "n_snipers", "first30", "first30_win",
                  "first30_all", "top5_q", "months", "similar", "totals", "latest"):
            self.assertIn(k, d, k)
        self.assertNotIn("lt2", d)   # no longtail/lt2 here
        g = d["launchpads"]["pump.fun"]
        for k in ("n", "cp", "curve", "half_dead_h", "median_death_h", "share_2x", "first_ts", "last_ts"):
            self.assertIn(k, g, k)
        for cp in ("1", "6", "24", "72", "168"):
            self.assertEqual(set(g["cp"][cp]) >= {"survival", "at_risk", "old", "ripe"}, True, cp)
        s = next(iter(d["similar"].values()))
        for k in ("n", "s24", "s168", "at24", "at168", "old24", "old168", "half_dead_h"):
            self.assertIn(k, s, k)
        self.assertEqual(set(d["latest"][0]), {"launchpad", "name", "pool", "created_ts", "event", "peak_x", "fdv0",
                                               "fdv_now", "last_ts"})
        json.dumps(d)   # still plain data for the copy on disk

    def test_the_block_comes_from_the_collector_copy_or_is_computed(self):
        blk = {"v": 1, "computed": NOW, "n": 5}
        calls = []

        def compute(con, now, rows):
            calls.append((now, len(rows)))
            return dict(blk, src="computed")

        # the collector's copy when it is there (at most two hours old)
        ages = []
        with mock.patch.object(L, "_lt2", return_value=fake_lt2(read_cache=lambda age: ages.append(age) or dict(blk),
                                                                compute=compute)):
            d = self.compute()
        self.assertEqual(d["lt2"], blk)
        self.assertEqual((ages, calls), ([7200], []))
        # no copy: computed from the rows compute() already holds
        with mock.patch.object(L, "_lt2", return_value=fake_lt2(read_cache=lambda age: None, compute=compute)):
            d = self.compute()
        self.assertEqual(d["lt2"]["src"], "computed")
        self.assertEqual(calls, [(NOW, d["n"])])
        # an unreadable copy: computed
        def boom(*a):
            raise ValueError("broken copy")
        out = io.StringIO()
        with mock.patch.object(L, "_lt2", return_value=fake_lt2(read_cache=boom, compute=compute)), redirect_stdout(out):
            d = self.compute()
        self.assertEqual(d["lt2"]["src"], "computed")
        # compute raising, a module without the functions, an answer that is no dict: no key, one line in the log,
        # and every other key is there
        for mod in (fake_lt2(compute=boom), fake_lt2(), fake_lt2(compute=lambda con, now, rows: [1, 2])):
            out = io.StringIO()
            with mock.patch.object(L, "_lt2", return_value=mod), redirect_stdout(out):
                d = self.compute()
            self.assertNotIn("lt2", d)
            self.assertIn("all", d)
            self.assertLessEqual(out.getvalue().count("\n"), 1)

    def test_pool_fates_uses_lt2_when_it_is_there_and_falls_back_when_it_fails(self):
        mine = [{"pool": "p", "launchpad": "pump.fun", "created_ts": NOW - 3600, "event": None, "last": 1.0}]
        with mock.patch.object(L, "_lt2", return_value=fake_lt2(fates=lambda con: [dict(r) for r in mine])):
            rows = self.rows()
        self.assertEqual([r["pool"] for r in rows], ["p"])
        self.assertEqual(rows[0]["entry_h"], 0.0)   # a row without the key counts from its start

        def boom(con):
            raise RuntimeError("no such table")
        out = io.StringIO()
        with mock.patch.object(L, "_lt2", return_value=fake_lt2(fates=boom)), redirect_stdout(out):
            rows = self.rows()
        self.assertGreater(len(rows), 100)
        self.assertIn("entry_h", rows[0])
        self.assertEqual(out.getvalue(), "longtailpub: lt2.fates: RuntimeError: no such table\n")   # one line in the log

    def test_a_copy_from_before_the_block_is_shown_not_recomputed(self):
        """M10: after the deploy the copy on disk has v = 3 and no block: the page shows it (today's sections and the
        "collecting" line), it never says "computing" because of the new version."""
        with mock.patch.object(analyze, "km", km_plain):
            old = json.loads(json.dumps(self.compute()))
        old["v"] = 3
        self.assertNotIn("lt2", old)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "survival.db")
            build_db(path, counts={"pump.fun": 30, "letsbonk": 5, "bags": 5}, calls_days=1)
            with open(L._cache_file(path), "w", encoding="utf-8") as f:
                json.dump(old, f)
            with mock.patch.dict(os.environ, {"LONGTAIL_DB": path}), mock.patch.object(L, "SYNC_MAX_POOLS", 0), \
                    mock.patch.object(L.threading, "Thread") as thread:
                L.drop_cache()
                data, state = L.summary()
                self.assertEqual((state, data["v"], data["n"]), ("ok", 3, old["n"]))
                self.assertTrue(thread.called)   # the new numbers are computed in the background
                for lang, wait, old_h in (("en", "collecting since 9 Dec 2026", "Survival by graduation month"),
                                          ("hr", "skupljamo od 9. 12. 2026.", "Preživljavanje po mjesecu bondanja")):
                    html = L.survival_page(lang, now=NOW)
                    self.assertIn(wait, html, lang)
                    self.assertIn(old_h, html, lang)
                    self.assertIn("id=curve", html)
                    self.assertNotIn(L.T[lang]["computing"], html)
                    self.assertIn('<meta name=robots content="noindex,follow">', html.split("</head>", 1)[0])
                # a copy without a version (older still) is not shown
                bad = dict(old)
                bad.pop("v")
                with open(L._cache_file(path), "w", encoding="utf-8") as f:
                    json.dump(bad, f)
                L.drop_cache()
                self.assertEqual(L.summary(), (None, "computing"))
            L.drop_cache()

    def test_a_stored_summary_drops_the_cached_tracker_pages(self):
        """Review UX-F1 / POGON-1: ui/public keeps a rendered page for 900 s. The tracker page built from the copy of
        the previous version must not outlive the refresh: once _refresh stores the new summary, the next request of
        either language is built again (other public pages keep their copies)."""
        from ui import public as P
        with P._lock:
            saved = dict(P._cache)
            P._cache.clear()
            for p in list(L.PUB.values()) + list(L.API.values()) + ["/glossary"]:
                P._cache[p] = (time.time(), 200, b"old copy")
        try:
            data = L._refresh(self.path)
            self.assertTrue(data and data.get("n"))
            with P._lock:
                left = set(P._cache)
            self.assertEqual(left, {"/glossary"})
            # a failed refresh (no data) leaves the copies alone
            with P._lock:
                P._cache[L.PUB["en"]] = (time.time(), 200, b"old copy")
            with mock.patch.object(L, "compute", side_effect=RuntimeError("x")), redirect_stdout(io.StringIO()):
                self.assertIsNone(L._refresh(self.path))
            with P._lock:
                self.assertIn(L.PUB["en"], P._cache)
        finally:
            with P._lock:
                P._cache.clear()
                P._cache.update(saved)
            L.drop_cache()

    def test_a_locked_store_keeps_the_copy_shown(self):
        """Review POGON-2 / UX-F2 / POGON-4: the collector holds the store longer than the reader waits. The refresh
        then stores nothing (never "0 graduations", never a summary without its block): the copy shown stays in memory
        and on disk, summary() keeps answering it, and it is computed again after RETRY_S, not after TTL_S."""
        real = L._ro

        def ro(path=None):
            c = real(path)
            if c is not None:
                c.execute("PRAGMA busy_timeout = 50")
            return c
        for with_lt2 in (False, True):
            with self.subTest(lt2=with_lt2):
                L.drop_cache()
                lt2_mod = __import__("longtail.lt2", fromlist=["fates"]) if with_lt2 else None
                with mock.patch.object(L, "_lt2", return_value=lt2_mod), redirect_stdout(io.StringIO()):
                    first = L._refresh(self.path)
                    self.assertTrue(first and first["n"])
                    with open(L._cache_file(self.path), "rb") as f:
                        disk = f.read()
                    w = sqlite3.connect(self.path)
                    try:
                        w.execute("BEGIN EXCLUSIVE")
                        with mock.patch.object(L, "_ro", ro):
                            t0 = time.time()
                            self.assertIsNone(L._refresh(self.path))
                            with L._lock:
                                L._mem["t"] = min(L._mem["t"], t0 - L.TTL_S + L.RETRY_S)
                                self.assertIs(L._mem["data"], first)
                            data, state = L.summary()
                            self.assertIs(data, first)
                            self.assertEqual(state, "ok")
                    finally:
                        w.rollback()
                        w.close()
                    with open(L._cache_file(self.path), "rb") as f:
                        self.assertEqual(f.read(), disk)
                    with L._lock:
                        self.assertLess(time.time() - L._mem["t"], L.TTL_S)        # shown, not stale
                        self.assertGreaterEqual(time.time() - L._mem["t"], L.TTL_S - L.RETRY_S - 5)   # retried soon
        L.drop_cache()

    def test_a_failed_block_keeps_the_previous_block(self):
        """Review UX-F2: lt2.compute fails once (any error but a locked store). The summary keeps the previous block,
        so the pages do not fall back to the old layout and its "collecting since" line, and the block is computed
        again after RETRY_S."""
        blk = {"computed": NOW - 60, "curve": {}}
        m = fake_lt2()
        with mock.patch.object(L, "_lt2", return_value=m), redirect_stdout(io.StringIO()):
            with mock.patch.object(L, "_lt2_block", return_value=blk):
                first = L._refresh(self.path)
            self.assertEqual(first["lt2"], blk)
            with mock.patch.object(L, "_lt2_block", return_value=None):
                again = L._refresh(self.path)
        self.assertEqual(again["lt2"], blk)
        with open(L._cache_file(self.path), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["lt2"], blk)
        with L._lock:
            self.assertGreaterEqual(time.time() - L._mem["t"], L.TTL_S - L.RETRY_S - 5)
        L.drop_cache()


# ---------- the page with the block ------------------------------------------------------------------------------------

PNOW = FIX["computed"] + 600
ADDR = FIX["creators"]["top"][0]["wallet"]
SELLER = FIX["sellers"]["top"][0]["wallet"]
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
SECTIONS = ("alive", "when", "where", "rugs", "creators", "sellers", "first30", "months", "latest", "method")
FIGS = ("alive", "when", "rugmin", "where", "rugs", "creators", "months")
# On a 360 px phone a chart is about 306 px for its 640 units and the phone rule makes its text 24 units high: a
# character of a short label (digits, a few letters) is then at most about 15 units wide (measured in a browser:
# "pump.fun" in bold 113 units, "100 %" 70 units, "12/26" in bold 65 units).
PHONE_CH = 15
PALETTE = {"--card": "#fff", "--lt-c1": "#257de0", "--lt-c2": "#f47230", "--lt-c3": "#00b894", "--lt-rug": "#6a4ce2",
           "--lt-slow": "#f2a600", "--lt-alive": "#008a17", "--lt-o1": "#84b9f3", "--lt-o2": "#257de0",
           "--lt-o3": "#0f4a96", "--lt-q1": "#cce3fd", "--lt-q2": "#9dc8f7", "--lt-q3": "#6aabf1", "--lt-q4": "#338ced",
           "--lt-q5": "#2370cd", "--lt-q6": "#1757ac", "--lt-q7": "#0e3d7e", "--lt-on": "#ffffff"}


def text(html):
    import html as H
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", "", html))))


def nodes(html):
    """The text nodes of a page part (tooltips and table cells included), unescaped."""
    import html as H
    html = re.sub(r"(?s)<(script|style).*?</\1>", "", html)
    return [H.unescape(x).strip() for x in re.split(r"<[^>]+>", html) if x.strip()]


def main(html, lang):
    """The page between its head section and the footer of the site (no navigation, no site footer)."""
    return html[html.index("<section class=ph1>"):html.index(L.T[lang]["hack"])]


def fig(html, key):
    m = re.search(rf'(?s)<figure class="lt-fig" id="fig-{key}">.*?</figure>', html)
    return m.group(0) if m else ""


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from strings(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from strings(v)


class Page(unittest.TestCase):
    """Items 3-12: the tiles and the eleven sections, from the contract fixture."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path, now=PNOW, sniper_share=0.9)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": cls.path}), mock.patch.object(L, "_lt2", return_value=None):
            con = L._ro(cls.path)
            cls.d0 = json.loads(json.dumps(L.compute(con, now=PNOW)))   # as the copy on disk holds it
            con.close()
        rows = cls.d0["latest"][:25]                          # the rows the page shows, newest first
        assert len(rows) > 8 and all(PNOW - p["created_ts"] > 7 * 3600 for p in rows[3:]), "rows older than 6 hours"
        rows[0]["created_ts"] = int(PNOW - 2 * 3600)          # one graduation of two hours ago: "too early"
        pools = [p["pool"] for p in rows]
        cls.latest = {pools[-1]: {"rug": True, "crash_min": 14, "prior": 3},
                      pools[-2]: {"rug": False, "crash_min": None, "prior": 0},
                      pools[-3]: {"rug": True, "crash_min": None, "prior": None}}
        cls.pools, cls.young = pools, [pools[0]]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path})
        self.env.start()
        L.drop_cache()

    def tearDown(self):
        self.env.stop()
        L.drop_cache()

    def block(self, **over):
        blk = copy.deepcopy(FIX)
        blk["latest"] = copy.deepcopy(self.latest)
        blk.update(over)
        return blk

    def data(self, blk="full"):
        d = copy.deepcopy(self.d0)
        if blk == "full":
            blk = self.block()
        if blk is not None:
            d["lt2"] = blk
        return d

    def page(self, lang="en", blk="full"):
        with mock.patch.object(L, "summary", return_value=(self.data(blk), "ok")):
            return L.survival_page(lang, now=PNOW)

    # --- layout

    def test_below_the_graduation_price_in_the_alive_section(self):
        # 9.12. (HK5): one small figure, inside the alive section under the curve (no new section), every count with
        # its n; the method names the one group; the reading's three parts add up to 100
        for lang in ("en", "hr"):
            html = self.page(lang)
            t2 = L.T2[lang]
            alive = html[html.index("<h2 id=alive class=s>"):html.index("<h2 id=when class=s>")]
            self.assertIn(f"<h3 id=below>{t2['bl_h']}</h3>", alive)
            self.assertLess(alive.index('id="fig-alive"'), alive.index('id="fig-below"'))
            f = fig(alive, "below")
            self.assertTrue(f, lang)
            self.assertIn("<svg", f)
            self.assertIn(t2["bl_note"], text(f))
            for key in ("k_above", "k_below", "k_dead"):
                self.assertIn(t2[key], text(f))
        f = text(fig(self.page("en"), "below"))
        self.assertIn("At 7 days (n = 640): 3 of 100 trade at or above the graduation price, 8 are alive below it, "
                      "89 are dead.", f)
        for cells in ("1 day 1,240 210 (17%) 330 (27%) 700 (56%)", "3 days 980 95 (9.7%) 185 (19%) 700 (71%)",
                      "7 days 640 22 (3.4%) 48 (7.5%) 570 (89%)"):
            self.assertIn(cells, f)
        self.assertIn("opening price of the token's first hourly candle on CoinGecko, the same for every token", f)
        hr = text(fig(self.page("hr"), "below"))
        self.assertIn("Nakon 7 dana (n = 640): 3 od 100 trguje se na cijeni pri bondanju ili iznad nje, 8 živi ispod "
                      "nje, 89 mrtvo.", hr)
        self.assertIn("1 dan 1.240 210 (17 %)", hr)

    def test_the_method_names_the_one_group_of_the_graduation_price(self):
        for lang in ("en", "hr"):
            meth = text(self.page(lang).split("<h2 id=method class=s>", 1)[1])
            head, body = L.T2[lang]["m_below"]
            self.assertIn(f"{head} {body}", meth)
        self.assertIn("counts only graduations we saw from the start", L.T2["en"]["m_below"][1])
        self.assertIn("first hourly candle on CoinGecko", L.T2["en"]["m_below"][1])
        meth = text(self.page("en", self.block(below=None)).split("<h2 id=method class=s>", 1)[1])
        self.assertNotIn(L.T2["en"]["m_below"][1], meth)                  # no chart, no line about it

    def test_below_figure_only_with_readable_ripe_counts(self):
        cps = copy.deepcopy(FIX["below"]["cps"])
        for blk in (self.block(below=None), self.block(below={}), self.block(below={"cps": "x"}),
                    self.block(below={"cps": [dict(c, ripe=False) for c in cps]}),
                    self.block(below={"cps": [dict(c, dead=c["dead"] + 1) for c in cps]})):   # does not add up
            html = self.page("en", blk)
            self.assertNotIn('id="fig-below"', html)
            self.assertNotIn("<h3 id=below>", html)
            self.assertIn('id="fig-alive"', html)                       # the rest of the section stays
        blk = self.block(below={"cps": [dict(cps[0], ripe=False)] + cps[1:]})
        f = text(fig(self.page("en", blk), "below"))
        self.assertIn("too few (n = 1,240)", f)                          # an unripe age: words, no bar
        self.assertIn("At 7 days (n = 640)", f)

    def test_an_unripe_age_in_the_table_has_counts_but_no_shares(self):
        # review 9.12. (HK5): a share is never computed from a group below the smallest one (as in the rugs table)
        cps = copy.deepcopy(FIX["below"]["cps"])
        small = dict(cps[1], n=6, above=1, below=1, dead=4, ripe=False)
        for lang, unripe, ripe in (("en", "3 days", "7 days"), ("hr", "3 dana", "7 dana")):
            f = fig(self.page(lang, self.block(below={"cps": [cps[0], small, cps[2]]})), "below")
            rows = {re.sub(r"<[^>]+>", "", r[0]): [re.sub(r"<[^>]+>", "", c) for c in r[1:]]
                    for r in (re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr) for tr in re.findall(r"(?s)<tr>(.*?)</tr>", f))
                    if r}
            self.assertEqual(rows[unripe], ["6", "1", "1", "4"], lang)    # counts only, no "(17%)"
            self.assertTrue(all("%" in c for c in rows[ripe][1:]), (lang, rows[ripe]))
            self.assertNotIn("17", "".join(rows[unripe]), lang)

    def test_of_100_parts_add_up(self):
        self.assertEqual(L._of100_parts([255, 345, 40], "en"), ["40", "54", "6"])
        self.assertEqual(L._of100_parts([1, 1, 1], "en"), ["34", "33", "33"])
        self.assertEqual(L._of100_parts([1, 999, 0], "hr"), ["manje od 1", "100", "0"])
        self.assertEqual(L._of100_parts([0, 0], "en"), ["0", "0"])
        import random
        rng = random.Random(5)
        for _ in range(200):
            v = [rng.randint(0, 500) for _ in range(3)]
            if sum(v):
                self.assertEqual(sum(int(x) for x in L._of100_parts(v, "en") if x.isdigit()),
                                 100 if all(x.isdigit() for x in L._of100_parts(v, "en")) else
                                 sum(int(x) for x in L._of100_parts(v, "en") if x.isdigit()))

    def test_sections_in_order_in_both_languages(self):
        for lang in ("en", "hr"):
            html = self.page(lang)
            t2 = L.T2[lang]
            self.assertIn('<meta name=robots content="noindex,follow">', html.split("</head>", 1)[0])
            pos = [html.index(f"<h2 id={s} class=s>") for s in SECTIONS]
            self.assertEqual(pos, sorted(pos), lang)
            for s, key in (("alive", "alive_h"), ("when", "when_h"), ("where", "where_h"), ("rugs", "rugs_h"),
                           ("creators", "cr_h"), ("sellers", "se_h"), ("months", "mo_h"), ("method", "m_h")):
                self.assertIn(f"<h2 id={s} class=s>{t2[key]}</h2>", html, (lang, s))
            self.assertIn(f"<h2 id=first30 class=s>{t2['f30_h']}</h2>", html)
            self.assertEqual(len(re.findall(r"<h2 id=\w+ class=s>", html)), len(SECTIONS))
            for old in ("id=curve", "id=table", "id=fdv", "id=snipers", "id=lt2-wait"):
                self.assertNotIn(old, html, (lang, old))       # the old sections are replaced
            self.assertLess(html.index("<form class=lt-ck "), html.index("class='lt-hl lt-tot'"))
            self.assertLess(html.index("class='lt-hl lt-tot'"), pos[0])
            self.assertEqual(html.count("<form class=lt-ck "), 1)
            # the source credit next to the data: under the tiles, under the curve, under the latest rows and
            # (14.12., judge check: six sections of numbers had none) under every section in between
            cg = [m.start() for m in re.finditer(re.escape('href="https://www.coingecko.com/en/api/"'), html)]
            self.assertEqual(len(cg), 10, lang)
            self.assertTrue(html.index("class='lt-hl lt-tot'") < cg[0] < pos[0] < cg[1] < pos[1], lang)
            for i in range(1, 9):                              # when, where, rugs, creators, sellers, first30, months,
                self.assertTrue(pos[i] < cg[i + 1] < pos[i + 1], (lang, SECTIONS[i]))   # latest: one credit each
            self.assertLess(cg[-1], pos[9], lang)              # none in "Method and data"
        # a section that has no numbers yet (only "collecting since") carries no credit
        blk = self.block(where={}, rugs={})
        html = self.page("en", blk)
        for s, nxt in (("where", "rugs"), ("rugs", "creators")):
            sec = html[html.index(f"<h2 id={s} class=s>"):html.index(f"<h2 id={nxt} class=s>")]
            self.assertNotIn("coingecko.com", sec, s)
        lead = text(self.page("en"))
        n = L._num(self.d0["launchpads"]["pump.fun"]["n"], "en")
        self.assertIn(f"Every pump.fun graduation we saw since 15 Sep 2025 ({n}; letsbonk and bags: only a few found "
                      f"so far): how long they live, how they die and who launches them again.", lead)
        self.assertIn("Svako pump.fun bondanje koje smo vidjeli od 15. 9. 2025. (", text(self.page("hr")))

    def test_every_figure_has_a_title_a_description_a_table_and_its_n(self):
        for lang in ("en", "hr"):
            html = self.page(lang)
            for key in FIGS:
                f = fig(html, key)
                self.assertTrue(f, (lang, key))
                svgs = re.findall(r"<svg [^>]*>", f)
                self.assertTrue(svgs, key)
                for tag in svgs:
                    m = re.search(r'role="img" aria-labelledby="(\S+) (\S+)"', tag)
                    self.assertTrue(m, (key, tag))
                    self.assertRegex(f, rf'<title id="{m.group(1)}">[^<]+</title><desc id="{m.group(2)}">[^<]+</desc>')
                    self.assertIn('viewBox="0 0 640 ', tag)
                self.assertRegex(f, r'(?s)<details class="lt-det"><summary>[^<]+</summary><div class="lt-scroll">'
                                    r'<table class="lt">.*?</table></div></details>', (lang, key))
                self.assertNotIn("<script", f)
                self.assertNotIn(" open", re.search(r"<details[^>]*>", f).group(0))   # the table is closed at first
                self.assertRegex(text(f), r"n = \d" if key != "months" else r" n ", (lang, key))
        self.assertNotIn("<script", main(self.page("en"), "en"))   # no JavaScript in the page's own part

    def test_colours_come_only_from_the_css_variables(self):
        for name, value in PALETTE.items():
            self.assertIn(f"{name}:{value}", L.CSS, name)
            self.assertIn(f"{name}:{value}", L.FIG_CSS, name)
        self.assertNotIn("prefers-color-scheme", L.CSS)
        self.assertIn(".lt-fig{border:1px solid var(--line);border-radius:18px;background:var(--card)", L.CSS)
        self.assertIn(".lt-fig text{font:12px Inter,system-ui,sans-serif;fill:var(--mut)}", L.CSS)
        for lang in ("en", "hr"):
            body = main(self.page(lang), lang)
            svgs = re.findall(r"(?s)<svg .*?</svg>", body)
            self.assertGreaterEqual(len(svgs), len(FIGS))
            for svg in svgs:
                self.assertIn('class="lt2"', svg[:200])
                self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", svg), svg[:300])
                for m in re.finditer(r"(?:fill|stroke|background):([^;\"]+)", svg):
                    self.assertRegex(m.group(1), r"^(var\(--[a-z0-9-]+\)|none)$", m.group(0))
                self.assertNotRegex(svg, r'(?:fill|stroke)="')      # no colour as an attribute
                for cls_ in set(re.findall(r'<text class="([^"]+)"', svg)):
                    # text: fg, light or muted; "s2" only moves a label on a phone
                    self.assertLessEqual(set(cls_.split()), {"lb", "on", "hd", "ph", "s2"})
            # every colour variable a chart uses is defined
            used = set(re.findall(r"var\((--[a-z0-9-]+)\)", "".join(svgs)))
            self.assertLessEqual(used, set(PALETTE) | {"--fg", "--mut", "--line"})

    # --- tiles

    def tiles(self, html):
        return html[html.index("<div class=lt-t5>"):html.index("<h2 id=alive")]

    def test_five_tiles_with_n_and_window_and_no_as_found_value(self):
        blk = self.block()
        blk["curve"]["as_found"]["cp"] = {"1": 0.913, "6": 0.813, "24": 0.713, "72": 0.613, "168": 0.513, "720": 0.413,
                                          "1440": 0.313, "2160": None}
        en = self.tiles(self.page("en", blk))
        self.assertEqual(en.count("<span>"), 5)
        for want in ("<b>21%</b><span>alive after 1 day</span><small>n = 1,950 · seen live since 1 Dec 2025</small>",
                     "<b>6.2%</b><span>alive after 7 days</span><small>n = 650 · seen live since 1 Dec 2025</small>",
                     "<b><i>about</i>2.4%</b><span>alive after 30 days</span><small>range 1.7-3.3% · n = 1,500 · found "
                     "later, counted from that day</small>",
                     "<b>39%</b><span>rug in the first 6 hours</span><small>n = 2,085 · seen live since 1 Dec 2025</small>",
                     "<b>14%</b><span>from a creator who came back</span><small>300 of 2,150 seen live with a known "
                     "creator</small>"):
            self.assertIn(want, en)
        for pooled in ("91%", "81%", "71%", "61%", "51%", "41%", "31%"):
            self.assertNotIn(pooled, en)
        hr = self.tiles(self.page("hr", blk))
        for want in ("<b>21 %</b><span>živo nakon 1 dana</span><small>n = 1.950 · viđeno uživo od 1. 12. 2025.</small>",
                     "<b>6,2 %</b>", "<b><i>oko</i>2,4 %</b>", "raspon 1,7-3,3 % · n = 1.500",
                     "<span>rug u prvih 6 sati</span>", "300 od 2.150"):
            self.assertIn(want, hr)

    def test_a_tile_without_a_ripe_value_says_being_filled(self):
        blk = self.block()
        for cp in ("720", "1440"):
            blk["curve"]["groups"]["all"]["cp"][cp].update(ripe=False)
        blk["curve"]["eta_ts"]["720"] = 1766275200
        blk["rugs"]["share6h"] = {"n": 12, "rug": 5, "about": False}
        blk["creators"]["groups"]["first"]["n"] = 3
        blk["creators"]["groups"]["1to2"]["n"] = 2
        blk["creators"]["groups"]["3plus"]["n"] = 1
        en = self.tiles(self.page("en", blk))
        self.assertIn("<b><em>being filled</em></b><span>alive after 30 days</span><small>first value about 21 Dec 2025"
                      "</small>", en)
        self.assertIn("<b><em>being filled</em></b><span>rug in the first 6 hours</span><small>collecting since", en)
        self.assertIn("<b><em>being filled</em></b><span>from a creator who came back</span>", en)
        self.assertNotIn("2.4%", en)
        self.assertNotIn("42%", en)     # 5 of 12 is never shown as a share
        blk = self.block()
        blk["rugs"]["share6h"]["about"] = True
        self.assertIn("<b><i>about</i>39%</b><span>rug in the first 6 hours</span>", self.tiles(self.page("en", blk)))
        # a part of the block that cannot be read: its tile says "being filled", the others keep their values
        blk = self.block(rugs="broken", creators=None)
        out = io.StringIO()
        with redirect_stdout(out):
            en = self.tiles(self.page("en", blk))
        self.assertEqual(en.count("<span>"), 5)
        self.assertIn("<b>21%</b>", en)
        self.assertEqual(en.count("being filled"), 2)

    # --- the survival curve

    def test_the_curve_is_solid_to_7_days_dashed_after_and_stops_at_the_last_ripe_age(self):
        f = fig(self.page("en"), "alive")
        x = lambda t: f"{S.log_x(t, 86, 640 - 46, 2160.0):.1f}"  # noqa: E731
        lines = re.findall(r'<polyline class="ln" points="([^"]+)"( stroke-dasharray="4 3")?', f)
        self.assertEqual([bool(d) for _p, d in lines], [False, True])
        solid, dashed = (p.split(" ") for p, _d in lines)
        self.assertEqual(solid[-1].split(",")[0], x(168))            # the solid part ends at 7 d ...
        self.assertEqual(dashed[0], solid[-1])                       # ... where the dashed part starts
        self.assertEqual(dashed[-1].split(",")[0], x(1440))          # the line stops at the last ripe age (60 d)
        marks = re.findall(r'<circle class="mk" cx="([\d.]+)"', f)
        self.assertEqual(marks, [x(t) for t in (1, 6, 24, 72, 168, 720, 1440)])   # no marker at 90 d
        self.assertIn('r="4"', f)
        self.assertRegex(f, r'<polygon points="[^"]+" style="fill:var\(--lt-c1\);fill-opacity:.15;stroke:none"/>')
        self.assertRegex(f, r'<polyline class="rf" points="[^"]+" style="stroke:var\(--mut\)"><title>as found \(too high\)')
        self.assertIn("<title>30 days: 2.4% alive (1.7-3.3%) · n = 160 at risk</title>", f)
        self.assertIn("<title>1 day: 21% alive · n = 400 at risk</title>", f)
        self.assertNotIn("90 days: 0", f)
        txt = text(f)
        # review UX-F11: the unripe 90 days shows a dash in the at-risk row, not its count (read as "none survive")
        for want in ("at risk 1,240 690 400 160 41 160 60 –",
                     "after 7 days: graduations we found later, counted from the day we found them",
                     "likely range", "as found (too high)",
                     "After a day about 21 of 100 still trade (n = 1,950); after 7 days about 6 (n = 650).",
                     "So about 79 of 100 are dead within a day and about 94 of 100 within 7 days.",
                     "After 30 days about 2.4% (1.7-3.3%), from graduations we found later, counted from the day we "
                     "found them.",
                     "Of those still trading after 7 days (n = 41), about 39 of 100 still trade after 30 days and about "
                     "24 of 100 still trade after 60 days.",
                     "The grey line counts every graduation as we found it; it is too high because many dead ones were "
                     "gone before we found them.",
                     "90 days: being filled. Day candles read for 1,340 of 1,400 tokens (collecting since 9 Dec 2025). "
                     "90 days: first value about 21 Dec 2025.",
                     "letsbonk – too few so far (n = 9)", "bags – too few so far (n = 43)",
                     "all graduations 90 d – – – 600"):
            self.assertIn(want, txt)
        self.assertNotIn("42%", txt)   # the "as found" value is a line and a tooltip, never a number of the reading
        hr = text(fig(self.page("hr"), "alive"))
        self.assertIn("Nakon dana još se trguje oko 21 od 100 (n = 1.950); nakon 7 dana oko 6 (n = 650).", hr)
        self.assertIn("90 dana: prva vrijednost oko 21. 12. 2025.", hr)
        self.assertNotIn("..", hr)

    def test_an_age_that_is_not_ripe_is_not_drawn(self):
        blk = self.block()
        for cp in ("720", "1440"):
            blk["curve"]["groups"]["all"]["cp"][cp].update(ripe=False)
        f = fig(self.page("en", blk), "alive")
        x = lambda t: f"{S.log_x(t, 86, 640 - 46, 2160.0):.1f}"  # noqa: E731
        lines = re.findall(r'<polyline class="ln" points="([^"]+)"( stroke-dasharray="4 3")?', f)
        self.assertEqual(len(lines), 1)                      # no dashed part
        self.assertEqual(lines[0][0].split(" ")[-1].split(",")[0], x(168))
        self.assertEqual(len(re.findall(r'<circle class="mk"', f)), 5)
        self.assertNotIn("<polygon", f)
        self.assertNotIn("After 30 days", text(f))
        self.assertIn("30 days, 60 days and 90 days: being filled.", text(f))
        self.assertIn("all graduations 30 d – – – 1,500", text(f))       # review UX-F11: no at-risk count when unripe
        # nothing ripe at all: no chart, a line of words; the page stays whole
        for c in blk["curve"]["groups"]["all"]["cp"].values():
            c.update(ripe=False)
        html = self.page("en", blk)
        self.assertEqual(fig(html, "alive"), "")
        self.assertIn("Being filled: too few graduations are old enough yet.", html)
        self.assertIn("<h2 id=when class=s>", html)

    # --- rugs, where, when, months

    def test_every_rug_number_says_in_the_first_6_hours(self):
        for lang, word, must in (("en", r"\brug(?:s|ged)?\b", "first 6 hours"),
                                 ("hr", r"\brug(?:a|u|om|ovi|ova|ove|ovima)?\b", "prvih 6 sati")):
            seen = 0
            for node in nodes(main(self.page(lang), lang)):
                if re.search(word, node, re.I) and re.search(r"\d", node):
                    self.assertIn(must, node, (lang, node))
                    seen += 1
            self.assertGreater(seen, 15, lang)

    def test_rug_or_slow_death(self):
        f = fig(self.page("en"), "rugs")
        txt = text(f)
        for want in ("Seen live, at least 7 days old", "letsbonk too few (n = 1)", "bags too few (n = 1)",
                     "By month of graduation", "Older months, as found",
                     "Of graduations we saw live, 39 of 100 were rugs in their first 6 hours (n = 2,085).",
                     "Of those at least 7 days old (n = 640): 40 of 100 a rug in the first 6 hours, 54 died slowly by 7 "
                     "days, 6 alive at 7 days.",
                     "All 640 255 (40%) 345 (54%) 40 (6.2%)", "letsbonk 1 0 1 0",
                     "11/2026 (as found) 3,300 1,100 (33%) 1,750 (53%) 450 (14%)"):
            self.assertIn(want, txt)
        # one stacked bar per drawn row (All, pump.fun, three months), three segments, each 18 high
        rects = re.findall(r'<rect x="[\d.]+" y="\d+" width="[\d.]+" height="(\d+)" rx="2" style="fill:(var\(--lt-\w+\))', f)
        self.assertEqual(len(rects), 15)
        self.assertEqual({h for h, _c in rects}, {"18"})
        self.assertEqual([c for _h, c in rects[:3]], ["var(--lt-rug)", "var(--lt-slow)", "var(--lt-alive)"])
        self.assertIn("<title>All · rug in the first 6 hours: 40% (255 of 640)</title>", f)
        self.assertIn("<title>11/2026 (as found) · alive at 7 days: 14% (450 of 3,300)</title>", f)
        # a share is written inside a segment of 8 % or more only: 6 % alive has a tooltip, no label
        self.assertNotRegex(f, r'<text class="ph (?:on|lb)"[^>]*>6%</text>')
        self.assertRegex(f, r'<text class="ph on"[^>]*>40%</text>')
        blk = self.block()
        blk["rugs"]["share6h"]["about"] = True
        self.assertIn("Of graduations we saw live, about 39 of 100 were rugs", text(fig(self.page("en", blk), "rugs")))
        html = self.page("en")
        self.assertEqual(html.count("Rugs in the first 6 hours: measured for 2,085 of 2,100 graduations we saw live "
                                    "(collecting since 9 Dec 2025)."), 2)   # under #where and under #rugs

    def test_the_rug_section_says_why_the_alive_counts_differ(self):
        # 14.12. (second round): the tracker shows 3 of 100 alive at 7 days here, 33 of 1,473 under the curve and
        # 2.3 % on the curve with no word on why; the same explanation as on /hackathon, once, under this split
        want = {"en": ("The counts of alive at 7 days differ a little between the blocks of this page", "read in minutes",
                       "no price at exactly that age", "from when we first saw it"),
                "hr": ("Broj živih nakon 7 dana malo se razlikuje među dijelovima ove stranice",
                       "pročitano u minutama", "nema cijenu točno u toj dobi", "prvi put vidjeli")}
        for lang in ("en", "hr"):
            html = self.page(lang)
            sec = html[html.index("<h2 id=rugs"):html.index("<h2 id=creators")]
            self.assertEqual(html.count(want[lang][0]), 1, lang)
            self.assertIn(want[lang][0], sec)
            self.assertLess(sec.index('id="fig-rugs"'), sec.index(want[lang][0]))
            self.assertIn("<p class=lt-note id=why7>", sec)
            note = sec.split("<p class=lt-note id=why7>", 1)[1].split("</p>", 1)[0]
            for part in want[lang]:
                self.assertIn(part, note)
            self.assertNotIn("\u2014", note)
        blk = self.block()
        next(r for r in blk["rugs"]["rows"] if r["key"] == "all")["n"] = L.MIN_GROUP - 1   # no 7-day split shown
        self.assertNotIn("id=why7", self.page("en", blk))

    def test_where_they_die(self):
        f = fig(self.page("en"), "where")
        txt = text(f)
        for want in ("rugs in the first 6 hours: market cap just before the crash (n = 820)",
                     "slow deaths: highest market cap reached (n = 1,045)",
                     "Rugs in the first 6 hours most often start from $30-50k: 46 of 100 (n = 820).",
                     "For tokens that died slowly the highest market cap was most often <$30k: 58 of 100 (n = 1,045).",
                     "Graduations we saw live n = 820 n = 1,045", "$30-50k 380 (46%) 260 (25%)",
                     "Older months, as found (we found them later; they keep mostly survivors) n = 4,100 n = 4,800",
                     "<$30k 520 (13%) 2,900 (60%)"):
            self.assertIn(want, txt)
        self.assertEqual(len(re.findall(r"<rect ", f)), 12)       # 6 bands x 2 series
        self.assertIn("<title>$30-50k · rugs in the first 6 hours: 46% (380 of 820)</title>", f)
        blk = self.block()
        blk["where"].update(n_rug=12, rug=[2, 4, 3, 2, 1, 0])
        f = fig(self.page("en", blk), "where")
        self.assertEqual(len(re.findall(r"<rect ", f)), 6)        # under 20 deaths: the series is not drawn
        self.assertIn("rugs in the first 6 hours: market cap just before the crash (n = 12): too few so far", text(f))
        self.assertNotIn("var(--lt-rug)", f)
        blk["where"].update(n_slow=3)
        self.assertEqual(fig(self.page("en", blk), "where"), "")

    def test_when_they_die(self):
        html = self.page("en")
        f = fig(html, "when")
        txt = text(f)
        for want in ("Half are dead after 2.4 h; about 42 of 100 die in the first hour (n = 2,150).",
                     "at risk", "being filled", "<1h 42% 900 2,150", "30-90d being filled 30 160"):
            self.assertIn(want, txt)
        bars = re.findall(r'<rect x="[\d.]+" y="[\d.]+" width="([\d.]+)" height="[\d.]+" rx="2" style="fill:var\(--lt-c1\)"', f)
        self.assertEqual(len(bars), 6)
        self.assertTrue(all(float(w) <= 18 for w in bars))
        self.assertEqual(len(re.findall(r'<rect class="em"', f)), 1)     # the window that is not ripe: an empty slot
        self.assertIn("<title>30-90d: being filled</title>", f)
        self.assertIn("<title><1h: 42% of all graduations die in this window · n = 2,150 at risk at its start</title>"
                      .replace("<1h", "&lt;1h"), f)
        m = fig(html, "rugmin")
        self.assertIn("Half of the rugs in the first 6 hours came within 21 minutes of graduation (n = 820).", text(m))
        self.assertEqual(len(re.findall(r'style="fill:var\(--lt-rug\)"', m)), 6)
        self.assertLess(html.index('id="fig-when"'), html.index('id="fig-rugmin"'))
        self.assertLess(html.index('id="fig-rugmin"'), html.index("<h2 id=where"))
        blk = self.block()
        blk["deaths"]["rug_minutes"]["total"] = 7
        self.assertEqual(fig(self.page("en", blk), "rugmin"), "")

    def test_months_heatmap(self):
        # review N13: the star says what it measures; "incomplete month" clashed with the rug table's complete months
        for lang, inc, unripe in (("en", "we found under half of pump.fun&#x27;s migrations that month",
                                   "not enough tokens old enough yet"),
                                  ("hr", "taj smo mjesec našli manje od polovice pump.fun migracija",
                                   "još nema dovoljno tokena te starosti")):
            html = self.page(lang)
            f = fig(html, "months")
            self.assertLess(f.index("12/26"), f.index("10/26"))                 # newest first
            self.assertEqual(len(re.findall(r'style="fill:var\(--lt-q\d\)"', f)), 5 + 6)   # the ripe cells
            self.assertIn(unripe, f)
            self.assertIn("·</text>", f)
            self.assertIn(inc, f)
            self.assertRegex(text(f), r"31 ?%\*")                                # coverage under half
            self.assertIn(L.T2[lang]["mo_r"], text(f))
            self.assertIn('<div class="lt-leg lt-ramp">', f)
            self.assertNotIn("pattern", f)
            sec = html[html.index("<h2 id=months"):html.index("<h2 id=latest")]
            self.assertNotIn("trend", text(sec).lower())
            self.assertNotIn(L.T[lang]["mo_part"], html)
        f = fig(self.page("en"), "months")
        self.assertIn("<title>12/26 · 1 day: 21% alive, as found (n = 2,150)</title>", f)
        self.assertIn("12/2026 2,150 58% 33% 21% 11% 6.2% · · · 223.3 97%", text(f))
        blk = self.block(months=[])
        self.assertNotIn("<h2 id=months", self.page("en", blk))

    # --- creators and addresses

    def test_the_creator_groups_say_why_they_do_not_add_up_to_all(self):
        """14.12. (judge check): 10%, 16% and 12% alive in the three groups stood next to 15% for "all graduations we
        saw live": the groups hold only the graduations with a known creator wallet, and nothing said so."""
        gap = {"en": "The three groups hold only graduations with a creator wallet in our data; “all graduations we "
                     "saw live” also counts the 750 without one, so the groups do not add up to it.",
               "hr": "Tri skupine sadrže samo bondanja kojima u našim podacima znamo novčanik kreatora; „sva bondanja "
                     "koja smo vidjeli uživo” broje i 750 bondanja bez njega, pa zbroj skupina nije jednak tom retku."}
        blk = self.block()
        self.assertEqual(sum(g["n"] for g in blk["creators"]["groups"].values()), blk["creators"]["base"]["n"])
        for lang in ("en", "hr"):                                     # the groups add up: nothing to explain
            self.assertNotIn(gap[lang][:40], text(fig(self.page(lang, blk), "creators")))
        blk["creators"]["base"]["n"] += 750
        for lang in ("en", "hr"):
            self.assertIn(gap[lang], text(fig(self.page(lang, blk), "creators")))
        blk["creators"]["groups"]["1to2"]["n"] = None                 # a count that is missing: no made-up difference
        self.assertNotIn("do not add up", text(fig(self.page("en", blk), "creators")))

    def test_a_month_without_a_coverage_count_says_why_it_is_a_dash(self):
        """14.12. (judge check): the coverage column was a dash in every row with no word on why."""
        why = {"en": "Coverage is a dash where that month's pump.fun migrations have not been counted on Solana yet.",
               "hr": "Pokrivenost je crtica gdje pump.fun migracije tog mjeseca još nisu prebrojane na Solani."}
        for lang in ("en", "hr"):                                     # every month counted: no such sentence
            self.assertNotIn(why[lang], text(fig(self.page(lang), "months")))
        blk = self.block()
        blk["months"][0].update(coverage=None, coverage_src=None)
        for lang in ("en", "hr"):
            f = text(fig(self.page(lang, blk), "months"))
            self.assertEqual(f.count(why[lang]), 1, lang)

    def test_creators_who_come_back(self):
        html = self.page("en")
        f = fig(html, "creators")
        self.assertEqual(len(re.findall(r'<polyline class="ln"', f)), 3)
        self.assertEqual(re.findall(r'<polyline class="ln" points="[^"]+" style="stroke:(var\(--lt-o\d\))"', f),
                         ["var(--lt-o1)", "var(--lt-o2)", "var(--lt-o3)"])
        self.assertEqual(len(re.findall(r'<polyline class="rf"', f)), 1)        # all graduations we saw live
        txt = text(f)
        for want in ("first graduation from its wallet (n = 1,850)", "3 or more earlier graduations (n = 100)",
                     "all graduations we saw live (n = 2,150)",
                     "Still trading after a day: first graduation from its wallet: about 22 of 100 (n = 1,850); 1-2 "
                     "earlier graduations: about 17 of 100 (n = 200); 3 or more earlier graduations: about 12 of 100 "
                     "(n = 100); all graduations we saw live: 21 of 100 (n = 2,150).",
                     "140 wallets launched 3 or more graduations we tracked; together they launched 5.0% of the "
                     "graduations whose creator we know (n = 11,320).",
                     "3 or more earlier graduations 100 12% –"):
            self.assertIn(want, txt)
        self.assertEqual(len(re.findall(r'<circle class="mk"', f)), 5)   # no 7-day marker for the group that is not ripe
        sec = text(html[html.index("<h2 id=creators"):html.index("<h2 id=sellers")])
        self.assertIn("In 140 of 600 rugs in the first 6 hours whose early trades we stored, the token's own creator "
                      "wallet sold in the first 30 minutes.", sec)
        self.assertIn("Creators read for 11,320 of 11,398 graduations (collecting since 9 Dec 2025).", sec)
        blk = self.block()
        del blk["creators"]["rug_dev_sold"]
        blk["creators"]["groups"]["3plus"]["n"] = 7
        html = self.page("en", blk)
        self.assertNotIn("creator wallet sold in the first 30 minutes", html)
        self.assertEqual(len(re.findall(r'<polyline class="ln"', fig(html, "creators"))), 2)   # a small group: no line

    def test_head_does_not_claim_every_trade_of_the_first_30_minutes(self):
        # review N17: some trade reads stopped at the page cap, so the head says "read", not "every trade"
        en, hr = text(self.page("en")), text(self.page("hr"))
        self.assertIn("with the first 30 min of trades read", en)
        self.assertNotIn("with every trade of the first 30 min", en)
        self.assertIn("s pročitanim tradeovima prvih 30 min", hr)
        self.assertNotIn("sa svim tradeovima prvih 30 min", hr)

    def test_addresses_are_shown_with_the_switch_on(self):
        for lang, ck, src, exp in (("en", "/graduation-survival/check", "launched by",
                                    "all graduations of the same months: about 8"),
                                   ("hr", "/hr/provjera-bondanja", "lansirao", "sva bondanja istih mjeseci: oko 8")):
            html = self.page(lang)
            sec = html[html.index("<h2 id=creators"):html.index("<h2 id=sellers")]
            self.assertIn(f'<a class=lt-w href="https://solscan.io/account/{ADDR}" title="{ADDR}" '
                          f'rel="nofollow noopener" target=_blank>{ADDR[:4]}…{ADDR[-4:]}</a>'
                          f'<small class=lt-b>{src}</small>', sec)
            self.assertEqual(html.count(ADDR), 2)                      # the link and its title, nowhere else
            self.assertIn(exp, sec)
            self.assertIn(L.T2[lang]["note_w"], text(sec))
            self.assertIn(f"<a href=#method>{L.T2[lang]['how']}</a>", sec)
            self.assertIn(L.T2[lang]["note_ws"], text(html[html.index("<h2 id=method"):]))
            pool = FIX["creators"]["top"][0]["recent"][0]["pool"]
            self.assertIn(f'<a class=lt-ckw href="{ck}?pool={pool}" rel=nofollow>', sec)
            self.assertIn('<div class=\'tw lt-scroll\'><table class="lt">', sec)
            self.assertNotIn(SELLER, html)                             # the sellers' table is not built
        txt = text(self.page("en"))
        # review N4: died within a day of the graduations at least a day old (old_24h 11), not of all 12
        self.assertIn("12 11 of 11 all graduations of the same months: about 8 7 of 10 0 of 12", txt)
        blk = self.block()
        blk["creators"]["top"][0]["src"] = "curve"
        self.assertIn("<small class=lt-b>creator wallet on pump.fun</small>", self.page("en", blk))

    def test_the_switch_and_the_not_shown_list_count_as_they_are_now(self):
        """Review F2 / SEAM-A-B-1: a block computed with the switch on is rendered without any address once the
        switch is off, and an address added to not_shown.txt since is not shown, nor its tokens."""
        from longtail import lt2
        pool = FIX["creators"]["top"][0]["recent"][0]["pool"]
        self.assertIn(ADDR, self.page("en"))
        for name, ctx in (("off", mock.patch.dict(os.environ, {"LONGTAIL_SHOW_WALLETS": "0"})),
                          ("hidden", mock.patch.object(lt2, "not_shown", return_value={ADDR}))):
            with ctx:
                for lang in ("en", "hr"):
                    html = self.page(lang)
                    self.assertNotIn(ADDR, html, name)
                    self.assertNotIn("solscan.io/account/", html, name)
                    self.assertNotIn(f"?pool={pool}", html, name)

    def test_no_address_without_the_switch_or_without_a_wallet(self):
        cases = {"off": self.block(show_wallets=False), "missing": self.block(), "null": self.block(),
                 "not one": self.block(), "truthy text": self.block(show_wallets="yes")}
        del cases["missing"]["show_wallets"]
        cases["null"]["creators"]["top"][0]["wallet"] = None
        cases["not one"]["creators"]["top"][0]["wallet"] = '"><script>alert(1)</script>'
        for name, blk in cases.items():
            for lang, row in (("en", "wallet 1"), ("hr", "novčanik 1")):
                html = self.page(lang, blk)
                body = main(html, lang)
                self.assertNotIn("solscan.io", html, name)
                self.assertNotIn("<script>alert", html, name)
                if name not in ("null", "not one"):
                    self.assertNotIn(ADDR, html, name)
                sec = body[body.index("<h2 id=creators"):body.index("<h2 id=sellers")]
                self.assertIn(row, text(sec), name)
                self.assertIsNone(B58.search(re.sub(r'\?pool=[^"]+', "", text(sec) + sec)), name)
                self.assertIn(L.T2[lang]["of"].format(a=11, b=11), text(sec))          # the same facts
                self.assertNotIn(L.T2[lang]["note_w"], text(body), name)               # no note about addresses
                self.assertNotIn(L.T2[lang]["note_ws"], text(body), name)
        # an address is only ever one the block gave: nothing else on the page looks like a wallet link
        html = self.page("en")
        self.assertEqual(re.findall(r"solscan\.io/account/([A-Za-z0-9]+)", html), [ADDR])

    def test_no_labels_no_person_no_link_to_x(self):
        for lang in ("en", "hr"):
            for blk in ("full", None):
                body = main(self.page(lang, blk), lang)
                low = text(body).lower()
                for word in ("scammer", "rugger", "serial", "bad actor", "prevarant", "ruger", "kriminal", "fraud"):
                    self.assertNotIn(word, low, (lang, word))
                for host in ("x.com", "twitter.com", "t.me"):
                    self.assertNotIn(host, body, (lang, host))
        # no file name, path, env name, header name or key in what a visitor reads
        for lang in ("en", "hr"):
            for blk in ("full", {"v": 1}):
                html = self.page(lang, blk)
                self.assertIsNone(INTERNAL.search(text(main(html, lang))), (lang, INTERNAL.search(text(main(html, lang)))))
                self.assertNotIn(SECRET, html)
                self.assertNotIn("\u2014", text(main(html, lang)))
        for s in strings([L.T2, L.JOBS]):
            self.assertNotIn("\u2014", s)                      # no em dash in any new text
            self.assertNotRegex(s.lower(), r"scammer|rugger|serial|bad actor|prevarant|ruger")
        for s in strings(L.T):
            self.assertNotIn("\u2014", s)
        self.assertEqual(set(L.T2["en"]), set(L.T2["hr"]))     # the two languages in step
        for k, v in L.T2["en"].items():
            self.assertEqual(type(v), type(L.T2["hr"][k]), k)
            if isinstance(v, str):
                self.assertEqual(sorted(re.findall(r"\{(\w+)\}", v)), sorted(re.findall(r"\{(\w+)\}", L.T2["hr"][k])), k)

    # --- sellers, first 30 minutes, latest, method

    def test_sellers_counts_and_the_first_30_minutes(self):
        html = self.page("en")
        sec = text(html[html.index("<h2 id=sellers"):html.index("<h2 id=first30")])
        self.assertIn("From every trade of the first 30 minutes, stored for 2,710 tokens that graduated 8 Nov 2025 to "
                      "8 Dec 2025.", sec)
        self.assertIn("Collecting: the wallets are counted in a night pass over these trades.", sec)
        self.assertNotIn("600 of them", sec)
        blk = self.block()
        blk["coverage"]["sellers"]["ready"] = True
        sec = text(self.page("en", blk))
        self.assertIn("600 of them were rugs in the first 6 hours with the crash inside those 30 minutes.", sec)
        self.assertNotIn("Collecting: the wallets", sec)
        hr = self.page("hr")
        self.assertIn("spremljenih za 2.710 tokena bondanih od 8. 11. 2025. do 8. 12. 2025. U 140", text(hr))
        f30 = html[html.index("<h2 id=first30"):html.index("<h2 id=months")]
        self.assertIn("<div class=lt-sn>", f30)
        self.assertIn("Graduations of the same days, as found.", text(f30))
        self.assertIn(L.T["en"]["f30_all"], text(f30))
        # review UX-F8 / BR-4: before the first night pass the night pass has counted no token yet, but the trades
        # are stored: the section and the method say what is being collected
        blk = self.block()
        blk["sellers"].update(pools=0, rugs=0, first_ts=None, last_ts=None, top=[])
        blk["coverage"]["sellers"].update(pools=2799, ready=False)
        for lang, want in (("en", "stored for 2,799 tokens"), ("hr", "spremljenih za 2.799 tokena")):
            html = self.page(lang, blk)
            sec = text(html[html.index("<h2 id=sellers"):html.index("<h2 id=first30")])
            self.assertIn(want, sec)
            self.assertIn(L.T2[lang]["se_wait"][:30], sec)
            self.assertIn(want, text(html[html.index("<h2 id=method"):]))
        blk = self.block(sellers=None)
        blk["coverage"]["sellers"] = None
        self.assertNotIn("<h2 id=sellers", self.page("en", blk))

    def test_latest_rows_say_rug_and_the_creators_earlier_graduations(self):
        for lang, ck, yes, no, early, first in (
                ("en", "/graduation-survival/check", "yes, at minute 14", "no", "too early", "first"),
                ("hr", "/hr/provjera-bondanja", "da, u 14. minuti", "ne", "prerano", "prvo")):
            html = self.page(lang)
            sec = html[html.index("<h2 id=latest"):html.index("<h2 id=method")]
            table = sec[:sec.index("</table>")]
            rows = re.findall(r"<tr><td class=lt-tok>.*?</tr>", table)
            self.assertEqual(len(rows), min(25, len(self.d0["latest"])))
            self.assertIn(f"<th>{L.esc(L.T2[lang]['lv_rug'])}</th><th class=n>{L.esc(L.T2[lang]['lv_prior'])}</th></tr>",
                          table)
            by = {p: next(r for r in rows if f"?pool={p}" in r) for p in self.pools}
            self.assertTrue(by[self.pools[-1]].endswith(f"<td>{yes}</td><td class=n>3</td></tr>"))
            self.assertTrue(by[self.pools[-2]].endswith(f"<td>{no}</td><td class=n>{first}</td></tr>"))
            self.assertTrue(by[self.pools[-3]].endswith(f"<td>{L.T2[lang]['lv_yes0']}</td><td class=n>–</td></tr>"))
            self.assertTrue(by[self.young[0]].endswith(f"<td>{early}</td><td class=n>–</td></tr>"))
            old = next(p for p in self.pools[3:] if p not in self.latest)     # older than 6 hours, not measured
            self.assertTrue(by[old].endswith("<td>–</td><td class=n>–</td></tr>"))
            for r in rows:                                   # hk/ulazi's link, once per row
                self.assertEqual(r.count("<a class=lt-ckl "), 1)
                self.assertIn(f'href="{ck}?pool=', r)
            self.assertEqual(html.count("<a class=lt-ckl "), len(rows))
            self.assertNotIn("?token=", html)
        # a block whose "latest" is missing or of another shape: the table stays, with dashes
        html = self.page("en", self.block(latest=["x"]))
        self.assertIn("<h2 id=latest class=s>", html)
        self.assertIn(f"<th>{L.T2['en']['lv_rug']}</th>", html)

    def test_method_and_data(self):
        with mock.patch.object(L, "_lt2", return_value=None):
            html = self.page("en")
        sec = html[html.index("<h2 id=method"):html.index(L.T["en"]["disc"])]
        txt = text(sec)
        heads = re.findall(r"<div><b>([^<]+)</b><span>", sec)
        self.assertEqual(heads, ["Graduation", "Dead", "How we count", "As found", "Rug",
                                 "Graduation price",   # 9.12. (HK5): the group the "below" chart counts
                                 "Creator", "Sellers", "Coverage", "Every number shows its n", "Data window", "Source"])
        for want in ("Since 1 Dec 2025 we see graduations within minutes",
                     "Of our graduations still trading at 7 days, 99% (594 of 600) were still in the list when we read "
                     "it again a week after graduation; of those already dead, 58% (522 of 900).",
                     "For 12 days of August to November we read every pump.fun migration from Solana and followed each "
                     "one, so those days have no gap.",
                     "In its first 6 hours the price fell 80% or more within 5 minutes",
                     "stored for 2,710 tokens that graduated 8 Nov 2025 to 8 Dec 2025.",
                     "On the days counted in December 2026 we found 223 pump.fun graduations a day; pump.fun had 230 "
                     "migrations a day on Solana.",
                     "Graduations from ", "CoinGecko on-chain API (GeckoTerminal)"):
            self.assertIn(want, txt)
        self.assertIn(f'<a href="{L.SAMPLE["en"]}" rel=nofollow>', sec)
        self.assertNotIn("data.json", sec)     # the two data routes belong to longtail/lt2: linked when it has them
        self.assertNotIn("survival.csv", sec)
        self.assertNotIn("behind the JSON and CSV", sec)   # their source note goes with them
        lt2 = fake_lt2(public_json=lambda *a: "{}", survival_csv=lambda *a: "")
        with mock.patch.object(L, "_lt2", return_value=lt2):
            sec = self.page("en")
        for url in ("/graduation-survival/data.json", "/graduation-survival/survival.csv",
                    "/graduation-survival/sample.tsv"):
            self.assertIn(f'<a href="{url}" rel=nofollow>', sec)
        # 9.12. (review F7): the CSV starts with its header, so the source of both files is named next to their links
        self.assertIn("rel=nofollow>Sample list (TSV)</a> · The prices and market caps behind the JSON and CSV: "
                      "CoinGecko on-chain API (GeckoTerminal).</p>", sec)
        with mock.patch.object(L, "_lt2", return_value=lt2):
            hr = self.page("hr")
        self.assertIn("Cijene i tržišne kapitalizacije iza JSON-a i CSV-a: CoinGecko on-chain API (GeckoTerminal).", hr)
        foot = self.page("en")[html.index("<h2 id=method"):]
        for link in ("<a href=/graduation-survival/check>Check a bonded token →</a>", "<a href=/hackathon>Hackathon →</a>",
                     f"<a href={L.API['en']}>"):
            self.assertIn(link, foot)
        blk = self.block()
        del blk["capture"]
        blk["cohort"]["chain_days"] = 0
        for m in blk["months"]:
            m["coverage"] = None
        with mock.patch.object(L, "_lt2", return_value=None):
            txt = text(self.page("en", blk))
        self.assertNotIn("were still in the list", txt)
        self.assertNotIn("being measured", txt)
        self.assertNotIn("so those days have no gap", txt)
        self.assertNotIn("migrations a day on Solana", txt)
        hr = text(self.page("hr"))
        self.assertIn("U prosincu 2026., u prebrojanim danima, našli smo 223 pump.fun bondanja dnevno; pump.fun je na "
                      "Solani imao 230 migracija dnevno.", hr)
        # review N7: both numbers are the ones counted over the same days, never per_day / coverage
        blk = self.block()
        dec = next(m for m in blk["months"] if m["key"] == "2026-12")
        dec.update(per_day=208.2, coverage=0.4705, migr_per_day=470.2, ours_per_day=221.2)
        with mock.patch.object(L, "_lt2", return_value=None):
            en, hr = text(self.page("en", blk)), text(self.page("hr", blk))
        self.assertIn("we found 221 pump.fun graduations a day; pump.fun had 470 migrations a day on Solana.", en)
        self.assertIn("našli smo 221 pump.fun bondanje dnevno; pump.fun je na Solani imao 470 migracija dnevno.", hr)
        dec.update(migr_per_day=443.0)
        with mock.patch.object(L, "_lt2", return_value=None):
            self.assertIn("imao 443 migracije dnevno.", text(self.page("hr", blk)))
        for m in blk["months"]:
            m.pop("migr_per_day", None)    # an older block without the counted values: no derived number
        with mock.patch.object(L, "_lt2", return_value=None):
            self.assertNotIn("migrations a day on Solana", text(self.page("en", blk)))
        self.assertIn("99 % (594 od 600) još je bilo na popisu kad smo ga ponovno pročitali tjedan dana nakon bondanja; "
                      "od onih već mrtvih, 58 % (522 od 900).", hr)
        # review N8 / BR-1: 13 of 15 is not a share to publish; without the counts (an older block) neither
        for cap in ({"alive7": 15, "alive7_found": 13}, {"dead7": 12}, {"alive7": None}):
            blk = self.block()
            blk["capture"].update(cap)
            for lang in ("en", "hr"):
                txt = text(self.page(lang, blk))
                self.assertIn(L.T2[lang]["m_capture_wait"].strip(), txt)
                self.assertNotIn("99", txt.split(L.T2[lang]["m_capture_wait"].strip())[0][-300:])
                self.assertNotIn("13 of 15", txt)

    # --- states of the data

    def test_an_empty_and_a_partly_filled_block_render_whole(self):
        for lang in ("en", "hr"):
            out = io.StringIO()
            with redirect_stdout(out):
                html = self.page(lang, {"v": 1, "computed": PNOW})
            self.assertEqual(out.getvalue(), "")
            t2 = L.T2[lang]
            self.assertEqual(self.tiles(html).count(f"<em>{t2['filling']}</em>"), 5)
            # a section whose numbers are not in yet keeps its heading and says since when we collect; one that has
            # nothing to say (when, sellers, months) is left out
            self.assertEqual(re.findall(r"<h2 id=(\w+) class=s>", html),
                             ["alive", "where", "rugs", "creators", "first30", "latest", "method"])
            self.assertIn(t2["alive_none"], html)
            self.assertNotIn("<figure", main(html, lang))
            wait = L._tidy(t2["wait_s"].format(d=L._date(1796774400, lang)))          # 9 Dec 2026, one full stop
            for a, b in (("where", "rugs"), ("rugs", "creators"), ("creators", "first30")):
                sec = html[html.index(f"<h2 id={a} class=s>"):html.index(f"<h2 id={b} class=s>")]
                self.assertTrue(text(sec).strip().endswith(wait), (lang, a, text(sec)))
            self.assertIn(t2["f30_h"], html)
            self.assertIn('<meta name=robots content="noindex,follow">', html.split("</head>", 1)[0])
        # every key missing or null, one at a time: the page renders and the other sections stay
        for key in [k for k in FIX if not k.startswith("_")]:
            for bad in ("drop", None):
                blk = self.block()
                if bad == "drop":
                    del blk[key]
                else:
                    blk[key] = None
                html = self.page("en", blk)
                self.assertIn("<h2 id=method class=s>", html, key)
                self.assertIn("<h2 id=latest class=s>", html, key)
                self.assertEqual(self.tiles(html).count("<span>"), 5, key)
        # a part of another shape: that section is left out (a line in the log when it could not be read at all);
        # nothing else moves
        for key, sid in (("rugs", "rugs"), ("where", "where"), ("deaths", "when"), ("months", "months")):
            out = io.StringIO()
            with redirect_stdout(out):
                html = self.page("en", self.block(**{key: "broken"}))
            self.assertNotIn(f"<h2 id={sid} class=s>", html, key)
            self.assertEqual(len(re.findall(r"<h2 id=\w+ class=s>", html)), len(SECTIONS) - 1, key)
            self.assertEqual(self.tiles(html).count("<span>"), 5, key)
            if key != "months":
                self.assertIn("longtailpub:", out.getvalue(), key)
            self.assertLessEqual(out.getvalue().count("\n"), 3, key)
        # partly filled: only the first day is ripe, rugs measured for a few
        blk = self.block()
        for cp, c in blk["curve"]["groups"]["all"]["cp"].items():
            c.update(ripe=int(cp) <= 24)
        blk["rugs"] = {"share6h": {"n": 8, "rug": 3, "about": False}, "rows": [], "months": []}
        blk["where"].update(n_rug=8, n_slow=4)
        blk["coverage"]["rug"] = {"due": 300, "done": 8, "since_ts": 1765303200}
        html = self.page("en", blk)
        f = fig(html, "alive")
        self.assertEqual(len(re.findall(r'<circle class="mk"', f)), 3)
        self.assertIn("After a day about 21 of 100 still trade (n = 1,950). 7 days: being filled.", text(f))
        self.assertIn("<b><em>being filled</em></b><span>alive after 7 days</span><small>n = 650 · seen live since", html)
        self.assertNotIn("6.2%", self.tiles(html))
        self.assertEqual(fig(html, "rugs"), "")                 # 8 measured: no chart yet, the line says how far we are
        sec = text(html[html.index("<h2 id=rugs"):html.index("<h2 id=creators")])
        self.assertIn("Rugs in the first 6 hours: measured for 8 of 300 graduations we saw live (collecting since", sec)
        self.assertNotRegex(sec, r"\d ?%")

    def test_without_the_block_todays_sections_and_one_collecting_line(self):
        for lang, wait in (("en", "Rugs in the first 6 hours, creators who come back and survival to 90 days: collecting "
                                  "since 9 Dec 2026. These sections appear here as soon as the first numbers are in."),
                           ("hr", "Rugovi u prvih 6 sati, kreatori koji se vraćaju i preživljavanje do 90 dana: skupljamo "
                                  "od 9. 12. 2026. Ti se odjeljci pojavljuju ovdje čim stignu prvi brojevi.")):
            html = self.page(lang, None)
            self.assertIn(f"<p class=lt-note id=lt2-wait style='margin-bottom:10px'>{wait}</p>", html)
            self.assertEqual(re.findall(r"<h2 id=(\w+) class=s>", html),
                             ["curve", "table", "fdv", "snipers", "months", "latest", "method"])
            self.assertIn(L.T[lang]["lead"], html)
            self.assertLess(html.index("class='lt-hl lt-tot'"), html.index("id=lt2-wait"))
            self.assertLess(html.index("id=lt2-wait"), html.index("<h2 id=curve"))
            self.assertNotIn(L.T2[lang]["lv_rug"], html[html.index("<h2 id=latest"):])
            self.assertNotIn("<div class=lt-t5>", html)
        # a block that is no dict is no block
        self.assertIn("id=lt2-wait", self.page("en", "nope"))

    def test_phone_rules_decimal_comma_and_size(self):
        css = L.CSS
        self.assertIn(".lt-scroll{overflow-x:auto", css)
        phone = css[css.index("@media(max-width:520px){.lt-fig{"):]
        m = re.search(r"\.lt-fig svg\.lt2 text\{font-size:(\d+)px\}", phone)
        # a chart is 640 units wide and about 306 px on a 360 px phone: the text is at least 11 CSS px
        self.assertGreaterEqual(int(m.group(1)) * 306 / 640, 11)
        self.assertIn(".lt-fig svg.lt2 .ph{display:none}", phone)
        self.assertIn("@media(max-width:860px){.lt-hl,.lt-t5 .lt-hl{grid-template-columns:1fr 1fr}", css)
        self.assertIn(".lt-t5 .lt-hl{grid-template-columns:repeat(5,1fr)}", css)
        self.assertIn(".lt-fig svg{display:block;width:100%;height:auto}", css)
        self.assertRegex(css, r"\.lt-fig svg\.lt2 \.ln\{[^}]*stroke-width:2;[^}]*vector-effect:non-scaling-stroke")
        self.assertRegex(css, r"\.lt-fig svg\.lt2 \.rf\{[^}]*stroke-width:1;stroke-dasharray:1 3")
        self.assertRegex(css, r"\.lt-ck input\{[^}]*font-size:16px")     # hk/ulazi's form rule is still there
        for lang in ("en", "hr"):
            html = self.page(lang)
            self.assertLessEqual(len(html.encode("utf-8")), 300_000, lang)
            for f in re.findall(r'(?s)<details class="lt-det">.*?</details>', html):
                self.assertIn('<div class="lt-scroll"><table', f)
        hr = text(main(self.page("hr"), "hr"))
        for want in ("6,2 %", "2,4 %", "n = 1.950", "223,3", "1,7-3,3 %"):
            self.assertIn(want, hr)
        self.assertNotRegex(hr, r"\d\.\d %")           # no decimal point in a Croatian percentage
        self.assertNotRegex(hr, r"\d,\d{3}\b(?! %)")    # no English thousands separator

    # --- found in review (9.12.)

    def test_window_labels_under_the_bars_do_not_touch_on_a_phone(self):
        """Seven windows ("7-30d", "30-90d") share a phone's width: every second label under the bars carries a class
        the phone rule moves one line down, in the full and the compact form, and the chart keeps room for it."""
        css = L.FIG_CSS
        wide, phone = css.split("@media(max-width:520px)")
        m = re.search(r"\.lt-fig svg\.lt2 text\.s2\{transform:translateY\((\d+)px\)\}", phone)
        self.assertIsNotNone(m)
        drop = int(m.group(1))
        self.assertGreaterEqual(drop, int(re.search(r"\.lt-fig svg\.lt2 text\{font-size:(\d+)px\}", phone).group(1)))
        self.assertNotIn("s2", wide)                                  # one row of labels on a wide screen
        self.assertIn("text.s2{transform:translateY(", L.CSS)         # the tracker's own style block has it too
        html = self.page("en")
        compact = L.figure("deaths", self.data(), "en", True)
        for name, f, n in (("when", fig(html, "when"), 7), ("rugmin", fig(html, "rugmin"), 6),
                           ("compact", fig(compact, "when"), 7)):
            labels = re.findall(r'<text( class="s2")? x="([\d.]+)" y="(\d+)" text-anchor="middle">([^<]+)</text>', f)
            self.assertEqual(len(labels), n, name)
            self.assertEqual([bool(c) for c, _x, _y, _t in labels], [i % 2 == 1 for i in range(n)], name)
            ys = {int(y) for _c, _x, y, _t in labels}
            self.assertEqual(len(ys), 1, name)
            height = int(re.search(r'viewBox="0 0 640 (\d+)"', f).group(1))
            self.assertLessEqual(ys.pop() + drop + 8, height, name)   # the moved label, with its descenders, fits
            # labels of one row are two slots apart: more than the longest label at phone size
            xs = [float(x) for _c, x, _y, _t in labels]
            longest = max(len(unescape(t)) for _c, _x, _y, t in labels)
            self.assertGreater(xs[2] - xs[0], longest * PHONE_CH, name)
            self.assertLessEqual(xs[1] - xs[0], longest * PHONE_CH, name)   # one slot apart they would touch

    def test_labels_at_the_left_edge_have_room_at_phone_size(self):
        """A label that ends at the left edge of the plot (an axis value, a row name) starts inside the chart also
        in a phone's larger text: "100 %" in Croatian, "pump.fun", "12/26"."""
        for lang in ("en", "hr"):
            html = self.page(lang)
            for key in FIGS:
                f = fig(html, key)
                ends = re.findall(r'<text(?: class="([^"]*)")? x="([\d.]+)" y="[\d.]+" text-anchor="end">([^<]*)</text>',
                                  f)
                self.assertTrue(ends, (lang, key))
                for cls_, x, t in ends:
                    if "ph" in cls_.split():
                        continue                                      # not shown on a phone
                    self.assertGreaterEqual(float(x), len(unescape(t)) * PHONE_CH, (lang, key, unescape(t)))
        self.assertIn(">100 %</text>", fig(self.page("hr"), "alive"))
        self.assertIn(">pump.fun</text>", fig(self.page("en"), "rugs"))

    def test_the_minimum_group_size_is_never_printed(self):
        """How many tokens a group needs before it is shown is an internal rule: no text says the number, on the new
        page, on the sections shown while the block is missing, or in a figure for another page."""
        k = L.MIN_GROUP
        said = re.compile(rf"\b{k} (or more|ili više)\b|\bat least {k}\b|\b(najmanje|barem) {k}\b")
        for lang in ("en", "hr"):
            for blk in ("full", {}, None):
                self.assertNotRegex(text(main(self.page(lang, blk), lang)), said, (lang, blk))
            old = self.page(lang, None)
            self.assertIn("<h2 id=snipers class=s>", old)             # the old first-30-minutes section was checked
            self.assertIn("<h2 id=months class=s>", old)              # ... and the old months section
            self.assertNotRegex(text(L.first30_html(self.data(), lang)), said)
            for key in Figure.KEYS:
                self.assertNotRegex(text(L.figure(key, self.data(), lang, True)), said, (lang, key))
            for s_ in strings([L.T[lang], L.T2[lang]]):
                self.assertNotRegex(s_, r"\{k\} (or more|ili više)")
        # the heading of the section on the new page is the brief's
        self.assertIn("<h2 id=first30 class=s>The first 30 minutes</h2>", self.page("en"))
        self.assertIn("<h2 id=first30 class=s>Prvih 30 minuta</h2>", self.page("hr"))
        self.assertIn("<h2 id=snipers class=s>First 30 minutes</h2>", self.page("en", None))

    def test_a_croatian_date_closes_a_sentence_with_one_full_stop(self):
        for blk in ("full", {}, None):
            hr = text(main(self.page("hr", blk), "hr"))
            self.assertNotRegex(hr, r"\.\.(?!\.)", blk)
        hr = self.page("hr")
        method = text(hr[hr.index("<h2 id=method"):])
        self.assertIn("bondanih od 8. 11. 2025. do 8. 12. 2025. Novčanik", method)
        empty = self.page("hr", {})
        for a, b in (("where", "rugs"), ("rugs", "creators"), ("creators", "first30")):
            sec = text(empty[empty.index(f"<h2 id={a} class=s>"):empty.index(f"<h2 id={b} class=s>")])
            self.assertTrue(sec.strip().endswith("Skupljamo od 9. 12. 2026."), (a, sec))
            self.assertFalse(sec.strip().endswith(".."), (a, sec))


# ---------- figure(): what the Hackathon page embeds --------------------------------------------------------------------

class Figure(unittest.TestCase):
    """Item 9: one public function, the same figures as on the tracker, a compact form without table or address."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "survival.db")
        build_db(cls.path, now=PNOW, sniper_share=0.9)
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": cls.path}), mock.patch.object(L, "_lt2", return_value=None):
            con = L._ro(cls.path)
            cls.d0 = json.loads(json.dumps(L.compute(con, now=PNOW)))
            con.close()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def data(self, **over):
        d = copy.deepcopy(self.d0)
        d["lt2"] = copy.deepcopy(FIX)
        d["lt2"].update(over)
        return d

    KEYS = ("curve", "deaths", "where", "rugs", "creators", "sellers", "first30", "months", "latest")

    def test_every_key_in_both_forms_and_languages(self):
        d = self.data()
        for lang in ("en", "hr"):
            for key in self.KEYS:
                full, compact = L.figure(key, d, lang), L.figure(key, d, lang, compact=True)
                self.assertTrue(full, (lang, key))
                self.assertTrue(compact, (lang, key))
                self.assertNotIn("<style", full, key)                # on the tracker the page brings the CSS
                self.assertTrue(compact.startswith("<style>"), key)  # elsewhere the figure brings its own
                self.assertEqual(compact.count("<style"), 1)
                self.assertNotIn("<details", compact, (lang, key))
                self.assertNotIn("<script", full + compact)
                self.assertNotIn("<h2", full + compact)              # the caller writes its own heading
                bare = L.figure(key, d, lang, compact=True, css=False)
                self.assertNotIn("<style", bare)
                self.assertEqual(compact[compact.index("</style>") + 8:], bare)
                self.assertTrue(L.figure(key, d, lang, css=True).startswith("<style>"))
                for out in (full, compact):                          # never an address through this door
                    self.assertNotIn(ADDR, out, key)
                    self.assertNotIn(SELLER, out, key)
                    self.assertNotIn("solscan.io", out, key)
                    # (the full "latest" table links each row to its pool, as on the tracker: a pool, not a wallet)
                    body = re.sub(r'(\?pool=|geckoterminal\.com/solana/pools/)[^"]+', "", out.split("</style>")[-1])
                    self.assertIsNone(B58.search(body), (lang, key))
        self.assertEqual(L.figure("curve", d, "de"), L.figure("curve", d, "hr"))   # any other language: Croatian

    def test_the_full_form_is_the_figure_of_the_tracker(self):
        d = self.data()
        with mock.patch.object(L, "summary", return_value=(d, "ok")), \
                mock.patch.dict(os.environ, {"LONGTAIL_DB": self.path}):
            html = L.survival_page("en", now=PNOW)
        for key, fid in (("curve", "alive"), ("where", "where"), ("rugs", "rugs"), ("creators", "creators"),
                         ("months", "months")):
            self.assertIn(L.figure(key, d, "en"), html, key)
            self.assertIn(f'<figure class="lt-fig" id="fig-{fid}">', L.figure(key, d, "en"))
        self.assertIn(L.figure("first30", d, "en"), html)

    def test_compact_drops_the_table_the_at_risk_row_the_months_and_the_as_found_rows(self):
        d = self.data()
        full, compact = L.figure("curve", d, "en"), L.figure("curve", d, "en", compact=True, css=False)
        self.assertIn(">at risk</text>", full)
        self.assertNotIn("at risk</text>", compact)
        self.assertIn("After a day about 21 of 100 still trade (n = 1,950)", text(compact))   # the n stays
        self.assertEqual(len(re.findall(r'<circle class="mk"', compact)), 7)
        full, compact = L.figure("rugs", d, "en"), L.figure("rugs", d, "en", compact=True, css=False)
        self.assertIn("By month of graduation", full)
        self.assertNotIn("By month of graduation", compact)
        self.assertNotIn("11/2026", compact)
        self.assertIn("(n = 640)", text(compact))
        full, compact = L.figure("where", d, "en"), L.figure("where", d, "en", compact=True, css=False)
        self.assertIn("Older months, as found", text(full))
        self.assertNotIn("as found", text(compact))
        self.assertIn("(n = 820)", text(compact))
        compact = L.figure("creators", d, "en", compact=True, css=False)
        self.assertEqual(len(re.findall(r'<polyline class="ln"', compact)), 3)
        self.assertIn("(n = 1,850)", text(compact))
        self.assertNotIn("wallet 1", compact)                 # the table of wallets is the tracker's, not a figure
        sellers = text(L.figure("sellers", d, "en", compact=True, css=False))
        self.assertIn("stored for 2,710 tokens", sellers)
        self.assertNotIn(SELLER[:8], sellers)
        latest = L.figure("latest", d, "en", compact=True, css=False)
        self.assertEqual(len(re.findall(r"<tr><td class=lt-tok>", latest)), 5)
        self.assertNotIn("<a ", latest)                       # five rows, no links, no heading
        self.assertEqual(len(re.findall(r"<tr><td class=lt-tok>", L.figure("latest", d, "en"))),
                         min(25, len(self.d0["latest"])))

    def test_nothing_when_there_is_no_data_and_never_an_exception(self):
        d = self.data()
        none = copy.deepcopy(self.d0)                       # no block
        for key in ("curve", "deaths", "where", "rugs", "creators", "sellers", "months"):
            for compact in (False, True):
                self.assertEqual(L.figure(key, none, "en", compact), "", key)
                self.assertEqual(L.figure(key, None, "en", compact), "", key)
                self.assertEqual(L.figure(key, {"lt2": {"v": 1}}, "en", compact), "", key)
                self.assertEqual(L.figure(key, {"lt2": "x"}, "en", compact), "", key)
        self.assertTrue(L.figure("first30", none, "en", True))      # these two read today's keys
        self.assertTrue(L.figure("latest", none, "en", True))
        for key in ("first30", "latest"):
            self.assertEqual(L.figure(key, None, "en"), "", key)
            self.assertEqual(L.figure(key, {}, "en", True), "", key)
        for key in ("nope", "", None, "CURVE"):
            self.assertEqual(L.figure(key, d, "en"), "")
            self.assertEqual(L.figure(key, d, "en", compact=True), "")
        # a block of another shape: "" and one line in the log, never an exception
        for key, part in (("curve", "curve"), ("deaths", "deaths"), ("where", "where"), ("rugs", "rugs"),
                          ("creators", "creators"), ("months", "months"), ("sellers", "coverage")):
            for bad in ("broken", 7, ["x"], {"groups": 3, "cps": "x", "bins": 1, "rows": "y", "sellers": 4}):
                out = io.StringIO()
                with redirect_stdout(out):
                    got = L.figure(key, self.data(**{part: bad}), "en", compact=True)
                self.assertIsInstance(got, str, (key, bad))
                self.assertLessEqual(out.getvalue().count("\n"), 1)
        with mock.patch.dict(L.FIGS, {"curve": mock.Mock(side_effect=RuntimeError("boom"))}):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(L.figure("curve", d, "en"), "")
            self.assertIn("longtailpub: figure curve: RuntimeError", out.getvalue())

    def test_the_figure_css_alone_carries_every_chart_rule(self):
        css = L.FIG_CSS
        self.assertTrue(css.startswith("<style>") and css.endswith("</style>"))
        self.assertLess(len(css), 4000)
        for rule in (".lt-fig svg{display:block;width:100%;height:auto}", ".lt-scroll{overflow-x:auto",
                     "@media(max-width:520px)", ".lt-leg", ".lt-read", ".lt-det"):
            self.assertIn(rule, css)
        d = self.data()
        used = set()
        for key in ("curve", "deaths", "where", "rugs", "creators", "months"):
            used |= set(re.findall(r"var\((--[a-z0-9-]+)\)", L.figure(key, d, "en", compact=True, css=False)))
        for name in used - {"--fg", "--mut", "--line"}:      # those three are the site's own
            self.assertIn(name + ":", css, name)


# ---------- the chart functions ----------------------------------------------------------------------------------------

class Charts(unittest.TestCase):
    """Item 2: ui/ltsvg.py, pure string functions."""
    def test_step_line_and_its_cut(self):
        self.assertEqual(S.step_points([(1, .5), (3, .2)]), [(1, .5), (3, .5), (3, .2)])
        self.assertEqual(S.step_points([(1, .5), (3, .2)], end=10), [(1, .5), (3, .5), (3, .2), (10, .2)])
        self.assertEqual(S.step_points([(1, .5), (3, .2), (9, .1)], end=5), [(1, .5), (3, .5), (3, .2), (5, .2)])
        self.assertEqual(S.step_points([(1, None), (2, .4)]), [(2, .4)])
        self.assertEqual(S.step_points([]), [])
        a, b = S._split([(0, 1.0), (4, 1.0), (4, .5), (10, .5)], 7)
        self.assertEqual(a, [(0, 1.0), (4, 1.0), (4, .5), (7, .5)])    # a flat run is cut at the border ...
        self.assertEqual(b, [(7, .5), (10, .5)])                       # ... and both parts share the point
        self.assertEqual(S._split([(0, 1.0), (4, .5)], None), ([(0, 1.0), (4, .5)], []))
        self.assertEqual(S._split([(0, 1.0), (4, .5)], 9), ([(0, 1.0), (4, .5)], []))

    def test_axis_helpers(self):
        self.assertEqual(S.log_x(0, 10, 110, 168), 10)
        self.assertEqual(S.log_x(168, 10, 110, 168), 110)
        self.assertEqual(S.log_x(9999, 10, 110, 168), 110)
        self.assertLess(S.log_x(1, 10, 110, 168), S.log_x(6, 10, 110, 168))
        self.assertGreater(S.log_x(1, 10, 110, 168) - 10, (110 - 10) / 168 * 5)   # the first hour gets room
        for mx, want in ((0.42, 0.6), (0.9, 1.0), (900, 1000), (37, 40), (0.11, 0.12), (5, 6)):
            self.assertAlmostEqual(S.nice(mx), want)
        for mx in (0.013, 0.2, 3, 77, 1234):
            self.assertGreaterEqual(S.nice(mx), mx)
            self.assertLessEqual(S.nice(mx), mx * 1.6)
        self.assertEqual([S.heat_class(v) for v in (0, .1, .2, .5, .99, 1, 1.4, -1)], [0, 0, 1, 3, 6, 6, 6, 0])
        self.assertEqual(len(S.HEAT), 7)

    def test_line_chart_marks(self):
        svg = S.line_chart([{"color": S.C1, "pts": [(1, .6), (24, .2), (400, .1)], "end": 720, "step": True,
                             "marks": [(1, .6, "1 h: 60%"), (24, .2, "a <b> tip")]}],
                           [(1, "1 h", False), (24, "24 h", False), (720, "30 d", False)], 720.0, dash_after=168,
                           band={"color": S.C1, "pts": [(168, .1, .3), (720, .05, .2)]},
                           refs=[{"pts": [(1, .8), (720, .4)], "tip": "reference", "step": False}],
                           risk=("at risk", [(1, "10"), (24, "5")]))
        self.assertTrue(svg.startswith('<svg class="lt2" viewBox="0 0 640 300">'))
        self.assertEqual(len(re.findall(r'<polyline class="ln"', svg)), 2)
        self.assertEqual(svg.count('stroke-dasharray="4 3"'), 1)
        self.assertEqual(re.findall(r'<circle class="mk" cx="[\d.]+" cy="[\d.]+" r="(\d+)"', svg), ["4", "4"])
        self.assertIn("<title>a &lt;b&gt; tip</title>", svg)             # text is escaped
        self.assertIn("fill-opacity:.15", svg)
        self.assertIn('<polyline class="rf"', svg)
        self.assertIn(">at risk</text>", svg)
        self.assertNotRegex(svg, r"#[0-9a-fA-F]{3,6}\b")
        no_risk = S.line_chart([{"color": S.C1, "pts": [(1, .6)], "marks": []}], [(1, "1 h", False)], 168.0)
        self.assertNotIn("at risk", no_risk)

    def test_bars_are_at_most_18_thick(self):
        self.assertEqual(S.BAR_H, 18)
        rows = [{"label": "All", "values": [.4, .5, .1], "tips": ["a", "b", "c"], "texts": ["40%", "50%", "10%"]},
                {"label": "x < y", "values": [.2, .7, .1], "tips": ["a", "b", "c"], "texts": ["20%", "70%", "10%"]}]
        series = [{"color": S.RUG, "on": True}, {"color": S.SLOW}, {"color": S.ALIVE, "on": True}]
        svg = S.hbars(rows, series, stacked=True)
        hs = re.findall(r'<rect [^>]*height="([\d.]+)"', svg)
        self.assertEqual(len(hs), 6)
        self.assertTrue(all(float(h) <= 18 for h in hs))
        self.assertIn("x &lt; y", svg)
        self.assertIn('viewBox="0 0 640 ', svg)
        self.assertEqual(svg.count('<text class="ph on"'), 4)           # 10 % has room for its share, light on dark
        self.assertEqual(svg.count('<text class="ph lb"'), 2)
        svg = S.hbars(rows, series)
        self.assertTrue(all(float(h) <= 18 for h in re.findall(r'<rect [^>]*height="([\d.]+)"', svg)))
        svg = S.vbars([{"label": "<1h", "value": .4, "text": "40%", "tip": "t", "sub": "10"},
                       {"label": "1-6h", "value": None, "text": "being filled", "tip": "t2", "sub": "4"}], S.C1,
                      sub_label="at risk")
        ws = re.findall(r'<rect x="[\d.]+" y="[\d.]+" width="([\d.]+)" height="[\d.]+" rx="2" style="fill:', svg)
        self.assertEqual(len(ws), 1)
        self.assertLessEqual(float(ws[0]), 18)
        self.assertEqual(svg.count('<rect class="em"'), 1)               # a bin without a value: an empty slot
        self.assertIn("&lt;1h", svg)

    def test_every_second_bar_label_can_be_marked_for_a_phone(self):
        bins = [{"label": f"{i}-{i + 1}d", "value": i / 10, "text": f"{i}0%", "tip": "t"} for i in range(1, 6)]
        plain, marked = S.vbars(bins, S.C1, h=200), S.vbars(bins, S.C1, h=200, stagger=True)
        self.assertNotIn("s2", plain)
        self.assertEqual(re.findall(r'<text class="s2" x="[\d.]+" y="\d+" text-anchor="middle">([^<]+)<', marked),
                         ["2-3d", "4-5d"])
        first = r'<text(?: class="s2")? x="[\d.]+" y="(\d+)" text-anchor="middle">1-2d<'
        y = lambda svg: int(re.search(first, svg).group(1))  # noqa: E731
        self.assertEqual(y(plain), 200 - 14)            # without it the labels sit at the bottom edge
        self.assertLessEqual(y(marked) + 24 + 8, 200)   # with it there is a free line under them
        self.assertEqual(S.vbars(bins, S.C1, h=200, sub_label="at risk", stagger=True).count('class="s2"'), 2)

    def test_heatmap_legend_table_and_figure(self):
        svg = S.heatmap(["1h", "24h"], [{"label": "12/26", "cells": [(.9, "90%", "tip a"), (None, "", "not yet")],
                                         "extra": [("1,200", None)]}], extra=["n"])
        self.assertIn(f'style="fill:{S.HEAT[6]}"', svg)
        self.assertIn('<text class="on"', svg)                   # light text on a dark cell
        self.assertIn("<title>not yet</title>", svg)
        self.assertIn(">·</text>", svg)
        self.assertIn('<text class="ph lb"', svg)                # the extra columns go away on a phone
        light = S.heatmap(["1h"], [{"label": "a", "cells": [(.1, "10%", "t")]}])
        self.assertIn('<text class="lb"', light)                 # dark text on a light cell
        leg = S.legend([(S.C1, "box", "a"), (S.C1, "band", "b"), (S.C1, "line", "c"), (S.C1, "dash", "d"),
                        (S.MUT, "dot", "e <i>"), (S.MUT, "empty", "f")])
        self.assertEqual(leg.count("<span>"), 6)
        for part in ('<i class="bd"', "border-top-style:solid", "border-top-style:dashed", "border-top-style:dotted",
                     '<i class="em"', "e &lt;i&gt;"):
            self.assertIn(part, leg)
        self.assertEqual(S.legend([]), "")
        self.assertEqual(S.ramp_legend("0%", "100%").count("<i style="), 7)
        self.assertEqual(S.table_html(["a", "b"], [["x", "1"]], num=(1,)),
                         '<table class="lt"><tr><th>a</th><th class="n">b</th></tr><tr><td>x</td><td class="n">1</td>'
                         '</tr></table>')
        two = S._svg(10, ["<g/>"]) + S._svg(20, [])
        f = S.figure_html("x", "A <title>", "A desc", two, reading="Read & see", table="<table></table>",
                          legend_html="<div class=\"lt-leg\"></div>", note="<b>n</b>", summary="Show the numbers")
        self.assertTrue(f.startswith('<figure class="lt-fig" id="fig-x">'))
        self.assertEqual(re.findall(r'aria-labelledby="(\S+) (\S+)"', f), [("x-1-t", "x-1-d"), ("x-2-t", "x-2-d")])
        self.assertEqual(f.count('<title id="x-1-t">A &lt;title&gt;</title><desc id="x-1-d">A desc</desc>'), 1)
        self.assertEqual(f.count('role="img"'), 2)
        self.assertIn('<figcaption class="lt-read">Read &amp; see</figcaption>', f)
        self.assertIn('<details class="lt-det"><summary>Show the numbers</summary><div class="lt-scroll"><table></table>'
                      '</div></details>', f)
        self.assertNotIn("<details", S.figure_html("x", "t", "d", two))
        words = S.figure_html("w", "t", "d", "", reading="Only words")
        self.assertNotIn("<svg", words)
        self.assertIn("Only words", words)

    def test_the_module_has_no_colour_literal_and_no_io(self):
        with open(S.__file__, encoding="utf-8") as f:
            src = f.read()
        code = src.split('"""', 2)[2]                          # after the module docstring
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", code))
        self.assertIsNone(re.search(r"rgba?\(", code))
        self.assertEqual(sorted(set(re.findall(r"^(?:import|from) (\w+)", src, re.M))), ["html", "math"])
        self.assertNotIn("<script", src)


if __name__ == "__main__":
    unittest.main()
