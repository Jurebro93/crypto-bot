"""prijekupnje step 5 (21.12.2026), offline: what happened after a call, on the chart marker (PROVJERA_JAVNO).

A result only for a call marked clean, older than 24 hours, with both values measured; a label is never longer than
40 characters (else the handle alone); three first calls in one candle give a readout cell of at most 130
characters; the unfiltered fallback rows never carry a result; with the switch off the markers, the chart and the
pages are what they were; with it on the chart gets one more note sentence, only when a marker carries a result,
and only on a page that has the block "How this token started" (the page test with the block is in
tests/test_prijekupnje_javno_offline.py).
"""
import html as H
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import test_raspon_stranice_offline as RB  # noqa: E402
from ui import bogatije as B, graf, provjeraui as PU, public, tokenstranica as T  # noqa: E402

D, NOW = 86400, 1_797_768_000


def call(who, age_d, r1h=0.04, r24h=-0.06, clean=1, kind="x", **kw):
    return dict({"kind": kind, "who": who, "ts": NOW - int(age_d * D), "r1h": r1h, "r24h": r24h, "max24": 0.2,
                 "clean": clean, "prvi": 1, "mcap0": 50000}, **kw)


def labels(calls, rezultat=True, delay=D):
    return [m[3] for m in T.oznake_poziva(calls, NOW, delay, rezultat=rezultat)]


class Oznake(unittest.TestCase):
    def test_default_is_the_handle_alone(self):
        calls = [call("goodcaller", 3), call("alphachan", 4, kind="tg")]
        self.assertEqual(T.oznake_poziva(calls, NOW, D), [(NOW - 4 * D, "call", 1, "Telegram: alphachan"),
                                                          (NOW - 3 * D, "call", 1, "@goodcaller")])
        self.assertEqual(T.oznake_poziva(calls, NOW, D, rezultat=False), T.oznake_poziva(calls, NOW, D))
        self.assertEqual(T.oznake_poziva(calls), T.oznake_poziva(calls, rezultat=False))

    def test_result_on_a_clean_measured_call_older_than_a_day(self):
        self.assertEqual(labels([call("goodcaller", 3)]), ["@goodcaller: 1 h +4 %, 24 h −6 %"])
        self.assertEqual(labels([call("a", 3, r1h=0.0, r24h=12.345)]), ["@a: 1 h 0 %, 24 h +1234 %"])
        self.assertEqual(labels([call("a", 3, r1h=-0.004, r24h=-0.995)]), ["@a: 1 h 0 %, 24 h −100 %"])
        self.assertEqual(labels([call("chan", 3, kind="tg")]), ["Telegram: chan: 1 h +4 %, 24 h −6 %"])
        # the marker is the FIRST clean call of the account: its result, not a later call's
        self.assertEqual(labels([call("a", 9, r1h=0.5, r24h=0.5), call("a", 3, r1h=-0.5, r24h=-0.5)]),
                         ["@a: 1 h +50 %, 24 h +50 %"])

    def test_no_result_without_both_values_or_younger_than_a_day(self):
        self.assertEqual(labels([call("a", 3, r1h=None)]), ["@a"])
        self.assertEqual(labels([call("a", 3, r24h=None)]), ["@a"])
        self.assertEqual(labels([call("a", 0.9)], delay=0), ["@a"])               # 22 hours old: 24 h is not over
        self.assertEqual(labels([call("a", 1.0)], delay=0), ["@a: 1 h +4 %, 24 h −6 %"])
        self.assertEqual(labels([call("a", 0.5)]), [])                           # a public page does not mark it at all
        self.assertEqual(labels([call("a", 3, r1h="x")]), ["@a"])

    def test_rows_without_a_clean_mark_never_carry_a_result(self):
        fallback = {"ts": NOW - 3 * D, "who": "a", "kind": "x", "r1h": 0.5, "r24h": 0.5}   # as ui/public builds them
        self.assertEqual(labels([fallback]), ["@a"])
        self.assertEqual(labels([call("a", 3, clean=0)], delay=0), [])            # not clean: no marker, as before

    def test_result_only_for_the_calls_the_influencer_card_counts(self):
        self.assertEqual(labels([call("a", 3, mcap0=29999)]), ["@a"])             # under the market cap floor
        self.assertEqual(labels([call("a", 3, mcap0=30000)]), ["@a: 1 h +4 %, 24 h −6 %"])
        self.assertEqual(labels([call("a", 3, mcap0=None)]), ["@a: 1 h +4 %, 24 h −6 %"])     # not known: counted
        self.assertEqual(labels([call("a", 3, prvi=0)]), ["@a"])                  # not the account's first call
        old = call("a", 3)
        del old["prvi"]                                                          # a snapshot from before the field
        self.assertEqual(labels([old]), ["@a"])

    def test_percent_is_written_as_the_page_language_writes_it(self):
        def lab(lang, **kw):
            return T.oznake_poziva([call("a", 3, **kw)], NOW, D, rezultat=True, lang=lang)[0][3]
        self.assertEqual(lab("en"), "@a: 1 h +4%, 24 h −6%")
        self.assertEqual(lab("en", r1h=0), "@a: 1 h 0%, 24 h −6%")
        self.assertEqual(lab("hr"), "@a: 1 h +4 %, 24 h −6 %")

    def test_label_never_longer_than_40(self):
        self.assertEqual(T.OZNAKA_MAX, graf.LABEL_MAX)
        for n in range(1, 31):
            for r in (0.04, -0.06, 12.345, -0.995, 99.0):
                lab = labels([call("x" * n, 3, r1h=r, r24h=r)])[0]
                self.assertLessEqual(len(lab), 40, lab)
                self.assertEqual(graf.clean(lab, graf.LABEL_MAX), lab)           # the chart prints it whole
                self.assertTrue(lab == "@" + "x" * n or re.fullmatch(r"@x+: 1 h [+−]?\d+ %, 24 h [+−]?\d+ %", lab), lab)
        long = labels([call("a_very_long_handle_x", 3, r1h=1.5, r24h=-0.25)])[0]
        self.assertEqual(long, "@a_very_long_handle_x")                           # 43 characters with the result
        self.assertEqual(labels([call("kanal s dugim imenom", 3, kind="tg")]), ["Telegram: kanal s dugim imenom"])

    def test_three_first_calls_in_one_candle_fit_the_readout(self):
        calls = [call(f"caller_number_{i}", 3 + i / 100, r1h=-0.12, r24h=1.23) for i in range(3)]
        marks = T.oznake_poziva(calls, NOW, D, rezultat=True)
        self.assertTrue(all(len(m[3]) == 40 for m in marks), marks)               # the longest labels there are
        px = [((NOW // D - k) * D, 1.0 + 0.01 * k) for k in range(40, -1, -1)]
        html = B.chart("t", "TEST", {"px": px, "marks": marks}, "en")
        cells = set(re.findall(r"3 · @caller[^<\"]*", html))
        self.assertTrue(cells)
        for c in cells:
            self.assertLessEqual(len(c), 130, c)
            self.assertEqual(c.count("1 h −12 %, 24 h +123 %"), 3)

    def test_note_sentence_only_with_a_result(self):
        with_r = T.oznake_poziva([call("a", 3)], NOW, D, rezultat=True)
        without = T.oznake_poziva([call("a", 3)], NOW, D)
        self.assertEqual(T.nota_poziva(with_r, "en"), PU.T["en"]["note_calls"])
        self.assertEqual(T.nota_poziva(with_r, "hr"), PU.T["hr"]["note_calls"])
        self.assertEqual(T.nota_poziva(without, "en"), "")
        self.assertEqual(T.nota_poziva([(NOW, "buy", 2, "")], "en"), "")
        self.assertEqual(T.nota_poziva(None, "en"), "")

    def test_chart_note_is_a_second_paragraph_and_absent_by_default(self):
        px = [((NOW // D - k) * D, 1.0 + 0.01 * k) for k in range(40, -1, -1)]
        vol = [(t, 1000.0) for t, _p in px]
        for lang in ("en", "hr"):
            for gt in (False, True):
                ser = {"px": px, "vol": vol, "marks": T.oznake_poziva([call("a", 3)], NOW, D, rezultat=True), "gt": gt}
                plain = B.chart("t", "TEST", ser, lang)
                self.assertEqual(B.chart("t", "TEST", dict(ser, note_calls=""), lang), plain)
                self.assertEqual(B.chart("t", "TEST", dict(ser, note_calls=None), lang), plain)
                noted = B.chart("t", "TEST", dict(ser, note_calls=PU.nota_poziva(lang)), lang)
                extra = '<p class="gf-note">%s</p>' % PU.T[lang]["note_calls"]
                self.assertEqual(noted.count(extra), 1)
                self.assertEqual(noted.replace(extra, ""), plain)
                first = noted.index('<p class="gf-note">')
                self.assertEqual(noted.index(extra), noted.index("</p>", first) + 4)     # right under the chart's note
                self.assertLess(noted.index(extra), noted.index('<div class="gf-vs">'))
                self.assertIn(H.escape(B.T[lang]["ch_tap"].strip()).replace("&#x27;", "&#39;"), noted)                        # the own note is whole
        self.assertEqual(B._druga_nota("<figure></figure>", "x"), "<figure></figure>")
        self.assertIn("&lt;b&gt;", B._druga_nota('<p class="gf-note">a</p>', "<b>"))


class Stranice(RB.Base):
    """Both coin page templates, pages without the block: no result on a marker, switch on or off."""

    def setUp(self):
        keep = mock.patch.dict(os.environ)
        keep.start()
        self.addCleanup(keep.stop)
        super().setUp()
        os.environ.pop(PU.SWITCH, None)
        os.environ["PRIJEKUPNJE_DB"] = os.path.join(self.d, "prijekupnje.db")
        self.refresh()

    def get(self, path, on):
        public._cache.clear()
        with mock.patch.dict(os.environ, {PU.SWITCH: "1"} if on else {}):
            return self.html(path)[1]

    def test_page_without_the_block_is_identical_on_and_off(self):
        # 21.12. (review 1-PON-1): the results follow the block "How this token started", not the switch alone, so
        # the switch changes only the pages of the owner's list. This page has clean measured calls and a snapshot
        # but is no tracked graduation (no block). With the block: tests/test_prijekupnje_javno_offline.py.
        for path in ("/coin/mida", "/hr/coin/mida"):
            off, on = self.get(path, False), self.get(path, True)
            self.assertIn("@goodcaller", off)
            self.assertNotIn("1 h +", on)
            self.assertEqual(on, off, path)

    def test_top_100_page_without_a_snapshot_never_shows_a_result(self):
        import sqlite3
        from tokenstranice import store as TS
        con = sqlite3.connect(TS.db_path())
        con.execute("UPDATE pages SET data = NULL WHERE mint = ?", (RB.P,))        # this test's fixture only
        con.commit()
        con.close()
        TS.reset_cache()
        calls = [{"ts": NOW - 3 * D, "handle": "goodcaller", "mcap0": 1e6, "r1h": 0.12, "r24h": 0.3, "max24": 0.5,
                  "url": None}]
        from ui import coins
        orig = coins.ours
        with mock.patch.object(coins, "ours", side_effect=lambda m, d: dict(orig(m, d), calls=calls)):
            off, on = self.get("/coin/peng", False), self.get("/coin/peng", True)
        self.assertEqual(on, off)
        self.assertNotIn("1 h +12", on)
        self.assertNotIn(PU.T["en"]["note_calls"], on)


if __name__ == "__main__":
    unittest.main()
