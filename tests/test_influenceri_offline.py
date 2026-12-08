"""8.12.2026 (audit of 7.12., package INFLUENCERI): the influencer leaderboard, profiles and the home page give one
consistent set of numbers.

- influenceri-1: a token posted 8 times is ONE call (the account's first post on it); a first call that is not clean
  (late) drops the token, a later repeat cannot stand in for it; the 30k $ floor (unknown market cap still counts).
- influenceri-2: no rank (and no score) without kolstats.MIN_CLEAN clean calls; those accounts are listed unranked.
- influenceri-3: "too few calls" only when the window really has few calls; with calls but no minute measurement the
  row says "not measured yet".
- influenceri-4: no 1 h share below the minimum sample.
- influenceri-5, presjek-3: the leaderboard rates (reached +15 %, median 24 h result, rugs, clean calls) are the
  profile's own numbers, no +50 % wick hit rate.
- influenceri-6, -7: the profile reads one sample: no legacy cards, recent calls = clean calls (outcome, one row per
  token, no dust market cap).
- presjek-2: kol_number and the 30-day window come from the same rows (one n per window).
Offline: temp kol.db only.
"""
import json
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kol import store as kstore  # noqa: E402
from ui import javniteret, kolstats as KS, kolsummary, naslovnica as N, public  # noqa: E402

D = 86400
NOW = int(time.time())


def tok(name):
    return (name + "x" * 44)[:44]


def call(con, tid, token, handle, ts, r1=0.1, r24=-0.2, mx=0.3, pre=0.0, src="kol_timeline", mcap=100000,
         bad=None, kind="call", sym=None):
    con.execute("INSERT INTO calls (tweet_id, token, symbol, handle, ts, kind, source, r1h, r24h, max24, pre2h, bad, "
                "mcap0, url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (tid, token, sym or token[:5], handle, ts, kind, src, r1, r24, mx, pre, bad, mcap,
                 f"https://x.com/{handle}/status/{tid}"))


def make_db(path):
    """@shiller: 12 distinct tokens (one each, all lose 50 %) + LUCKY posted 8 times (+1000 % each) + one call under
    the 30k $ floor + one with unknown market cap + LATE (first post late, a later repeat clean) + two unmeasured
    posts. @bigname: 200k followers, one measured call. @mid: 6 clean calls. @steady: 11 clean calls."""
    con = kstore.connect(path)
    for i in range(12):
        call(con, f"s{i}", tok(f"SH{i:02d}"), "shiller", NOW - (3 + i) * D, r1=-0.1, r24=-0.5, mx=0.05)
    for j in range(8):
        call(con, f"lucky{j}", tok("LUCKY"), "shiller", NOW - 20 * D + j * 3600, r1=0.5, r24=10.0, mx=12.0, sym="LUCKY")
    call(con, "dust", tok("DUST"), "shiller", NOW - 4 * D, r24=3.0, mx=4.0, mcap=11300, sym="DUSTY")
    call(con, "nomc", tok("NOMC"), "shiller", NOW - 5 * D, r24=0.4, mx=0.6, mcap=None)
    call(con, "late0", tok("LATE"), "shiller", NOW - 6 * D, pre=1.5, sym="LATEC")
    call(con, "late1", tok("LATE"), "shiller", NOW - 6 * D + 7200, r24=2.0, mx=2.5, sym="LATEC")
    call(con, "un0", tok("UNM"), "shiller", NOW - 2 * D, r1=None, r24=None, mx=None, sym="UNMEAS")
    call(con, "un1", tok("UNM"), "shiller", NOW - 2 * D + 60, r1=None, r24=None, mx=None, sym="UNMEAS")
    call(con, "big0", tok("BIG"), "bigname", NOW - 3 * D, r24=-0.3, mx=0.0)
    for i in range(6):
        call(con, f"m{i}", tok(f"MID{i}"), "mid", NOW - (3 + i) * D, r24=0.2)
    for i in range(11):
        call(con, f"st{i}", tok(f"ST{i:02d}"), "steady", NOW - (3 + i) * D, r1=0.05, r24=0.1 if i % 2 else -0.95,
             mx=0.2)
    rows = [("shiller", 5000, 40, {"measured": 13, "hit_rate": 0.6, "med_max24": 0.9, "rug_rate": 0.0,
                                    "prepump_rate": 0.0}),
            ("bigname", 200000, 50, {"measured": 1, "hit_rate": 0.0, "med_max24": 0.0, "rug_rate": 0.0}),
            ("mid", 3000, 45, {"measured": 6}),
            ("steady", 4000, 30, {"measured": 11, "hit_rate": 0.0, "med_max24": 0.2, "rug_rate": 0.0})]
    con.executemany("INSERT INTO kols (handle, name, followers, score, stats, bot) VALUES (?,?,?,?,?,0)",
                    [(h, h.title(), f, sc, json.dumps(st)) for h, f, sc, st in rows])
    con.commit()
    con.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "kol.db")
        make_db(self.path)
        self._env = mock.patch.dict(os.environ, {"KOL_DB": self.path, "RENDER_EXTERNAL_URL": "https://example.com"})
        self._env.start()
        public._cache.clear()
        KS._BASE.clear()
        kolsummary._VCACHE.clear()
        javniteret.forget()

    def tearDown(self):
        self._env.stop()
        public._cache.clear()
        KS._BASE.clear()
        kolsummary._VCACHE.clear()
        javniteret.forget()

    def con(self):
        import sqlite3
        return sqlite3.connect(self.path)

    def page(self, path):
        code, raw, _ = public.route(path)
        return code, raw.decode()


class FirstCallPerToken(Base):
    def test_repeats_count_once_and_the_lucky_token_no_longer_carries_the_account(self):
        c = self.con()
        calls = KS.clean_calls(c, "shiller")
        toks = [x["token"] for x in calls]
        self.assertEqual(len(toks), len(set(toks)))                       # one row per token
        self.assertEqual(toks.count(tok("LUCKY")), 1)
        lucky = next(x for x in calls if x["token"] == tok("LUCKY"))
        self.assertEqual(lucky["ts"], NOW - 20 * D)                       # the FIRST post, not a later one
        self.assertNotIn(tok("DUST"), toks)                               # 11.3k $: under the 30k $ floor
        self.assertIn(tok("NOMC"), toks)                                  # unknown market cap still counts
        self.assertNotIn(tok("LATE"), toks)                               # first post late: the repeat cannot replace it
        self.assertNotIn(tok("UNM"), toks)
        self.assertEqual(len(calls), 14)                                  # 12 + LUCKY + NOMC (was 23 with every post)
        s = KS.stats(calls)
        self.assertEqual(s["n"], 14)
        self.assertLess(s["med24"], 0)                                    # the 8 lucky posts no longer flip it
        self.assertEqual(KS.FLOOR, __import__("kol.minute", fromlist=["MIN_MCAP"]).MIN_MCAP)

    def test_counts_baseline_and_board_use_the_same_rows(self):
        c = self.con()
        counts = KS.clean_counts(c, prefix="")
        self.assertEqual(counts["shiller"], len(KS.clean_calls(c, "shiller")))
        self.assertEqual(counts["steady"], 11)
        b = KS.board(c)
        for h in ("shiller", "steady", "mid", "bigname"):
            s = KS.stats(KS.clean_calls(c, h))
            self.assertEqual((b[h]["n"], b[h]["hit15"], b[h]["med24"], b[h]["rug"], b[h]["up1h"]),
                             (s["n"], s["hit15"], s["med24"], s["rug"], s["up1h"]), h)
        base = KS._baseline(c, time.time(), KS.MIN_CLEAN, {})
        self.assertEqual(base["accounts"], 2)                             # shiller (14) and steady (11)

    def test_no_kol_db_tables_gives_empty_answers(self):
        import sqlite3
        empty = sqlite3.connect(":memory:")
        self.assertEqual(KS.clean_calls(empty, "x"), [])
        self.assertEqual(KS.board(empty), {})
        self.assertEqual(KS.clean_counts(empty), {})


class Leaderboard(Base):
    def test_rank_only_with_enough_clean_calls(self):
        code, html = self.page("/influencers")
        self.assertEqual(code, 200)
        table = "".join(x.split("</tbody>")[0] for x in html.split("<tbody>")[1:])
        self.assertIn("/influencer/shiller", table)
        self.assertIn("/influencer/steady", table)
        self.assertNotIn("/influencer/bigname", table)                    # one measured call: no rank, no score
        self.assertNotIn("/influencer/mid", table)
        # 8.12. (revizija, prijedlog 9): the unranked group is named "too few measured calls" (was "Still collecting
        # calls"), and the description names the order by the measured result (was "Scores for N")
        self.assertIn("Too few measured calls", html)
        self.assertNotIn("Still collecting calls", html)
        self.assertIn('href="/influencer/bigname">@bigname</a>', html)   # still linked, unranked
        hr = self.page("/hr/influenceri")[1]
        self.assertIn("Premalo izmjerenih poziva", hr)
        # review 8.12.: the meta description counts the accounts that have a result (shiller, steady), not all four
        self.assertIn('content="2 crypto influencers on X, ordered by the measured result', html)
        self.assertIn('content="2 crypto influencera na X-u, poredano po izmjerenom rezultatu', hr)

    def test_the_rates_are_the_profiles_numbers(self):
        """8.12. (revizija, prijedlog 9): the columns changed (result, measured calls, share in plus with its range,
        verdict word; the +15 %, median, rug and clean-call columns moved to the profile), the rule this test keeps did
        not: the leaderboard row and the profile show the same numbers of the same calls."""
        from ui import kolprati as KP
        html = self.page("/influencers")[1]
        main = html.split("<main")[1]                                    # the shared menu is another package's text
        self.assertNotIn("Hit rate", main)
        self.assertNotIn("at least 50%", main)
        self.assertNotIn("Median 24h peak", main)
        self.assertNotIn("+15", main)                                    # no threshold left on the leaderboard
        row = re.search(r'<tr><td class=mut>\d+</td><td class=lbr><a href="/influencer/steady">.*?</tr>', html).group(0)
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row)
        f = KP.board(self.con())["steady"]
        self.assertEqual((f["n"], f["plus"], f["enough"]), (11, 5, True))
        # Result, Measured calls, Up a day later (with its range), Verdict
        self.assertEqual(cells[2], f"<b>{KP.fmt_pct(f['result'], 'en', True)}</b>")
        self.assertEqual(cells[3], "11")
        self.assertTrue(cells[4].startswith("<span>" + KP.fmt_pct(f["share"], "en") + "<small>"), cells[4])
        self.assertIn(f"roughly {KP.fmt_range(f['lo'], f['hi'], 'en')}", cells[4])
        self.assertIn("not worth following", cells[5])
        prof = self.page("/influencer/steady")[1]
        tiles = re.findall(r"<div><b>([^<]+)</b><span>([^<]+)</span></div>", prof.split("<div class=fp-3>")[1].split("<p class=fp-")[0])
        self.assertEqual(tiles, [("11", "Called"), ("11", "Measured"), ("5", "Up")])
        s = KS.stats(KS.clean_calls(self.con(), "steady"))
        self.assertIn(f"<b>{KS.pct(s['rug'])}</b><span>Rugged", prof)    # presjek-3: still on the profile, under "More"
        self.assertIn(f"<b>{s['n']}</b><span>Clean calls", prof)

    def test_without_kol_db_the_board_ranks_nobody(self):
        with mock.patch.object(public, "_con", return_value=None):
            self.assertEqual(public._clean_board(), {})
        self.assertFalse(public.is_ranked(None))
        self.assertFalse(public.is_ranked({"n": KS.MIN_CLEAN - 1}))
        self.assertTrue(public.is_ranked({"n": KS.MIN_CLEAN}))


class MenuText(unittest.TestCase):
    def test_menu_names_the_columns_the_leaderboard_shows(self):
        """8.12. (integration, influenceri handover): the menu line under "Influencer ranking" named hit rate and late
        calls, two columns the leaderboard no longer has. 8.12. evening (revizija, prijedlog 9): the leaderboard's
        columns are now result, measured calls, share in plus and verdict, so the line names those (it named
        "Reached +15 %, rugs and clean calls", columns that moved to the profile)."""
        from ui import sitenav
        for lang, line, gone in (("en", "Result, measured calls and verdict", ("late calls", "+15", "rugs")),
                                 ("hr", "Rezultat, izmjereni pozivi i presuda", ("kasni pozivi", "+15", "rugovi"))):
            item = next(i for i in sitenav.ITEMS[lang] if i[1] in ("/influencers", "/hr/influenceri"))
            self.assertEqual(item[3], line)
            for g in gone:
                self.assertNotIn(g, item[3].lower())
            for col in line.replace(" i ", ", ").replace(" and ", ", ").split(", ")[::2]:
                self.assertIn(col.capitalize(), public.L[lang]["cols"])   # first and last name a real column


class VerdictCells(unittest.TestCase):
    def test_no_1h_share_below_the_minimum(self):
        v = {"key": "premalo", "n": 3, "n1": 2, "h1": 1.0, "n24": 0, "plus24": 0, "word": "premalo poziva",
             "few": "poziva"}
        cells = public._verdict_cells(v, "en")
        self.assertNotIn("100%", cells)
        self.assertIn("too few calls", cells)
        v.update(n1=5, h1=0.8, key="samo_brzo", word="samo brzo", few=None)
        self.assertIn("80%", public._verdict_cells(v, "en"))

    def test_enough_calls_but_not_measured_says_so(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "kol.db")
        con = kstore.connect(path)
        for i in range(8):
            call(con, f"v{i}", tok(f"V{i}"), "vantan", NOW - (2 + i) * D, r24=0.2)
        for i in range(2):
            call(con, f"w{i}", tok(f"W{i}"), "rare", NOW - (2 + i) * D, r24=0.2)
        con.commit()
        con.close()
        kolsummary._VCACHE.clear()
        st = kolsummary.verdict_stats(14, now=NOW, kol_db=path, minute_db=os.path.join(d, "none.db"))
        v, r = st["vantan"], st["rare"]
        self.assertEqual((v["key"], v["n"], v["few"], v["word"]), ("premalo", 8, "mjerenja", "još nije izmjereno"))
        self.assertIn("8 poziva", v["sentence"])
        self.assertEqual((r["key"], r["few"], r["word"]), ("premalo", "poziva", "premalo poziva"))
        self.assertIn("not measured yet", public._verdict_cells(v, "en"))
        self.assertIn("još nije izmjereno", public._verdict_cells(v, "hr"))
        self.assertIn("too few calls", public._verdict_cells(r, "en"))
        for row in (v, r):                                                # no threshold in the sentence (rule 27.11.)
            self.assertNotIn(str(kolsummary.VERDICT_MIN_N), row["sentence"].replace("8 poziva", ""))

    def test_minute_calls_without_a_1h_share_say_not_measured_in_both_languages(self):
        # review 8.12.: n1 >= the minimum but no 1 h share (hit10 None): HR said "premalo podataka", EN "too few calls"
        d = tempfile.mkdtemp()
        path = os.path.join(d, "kol.db")
        con = kstore.connect(path)
        for i in range(6):
            call(con, f"h{i}", tok(f"H{i}"), "hollow", NOW - (2 + i) * D, r24=0.2)
        con.commit()
        con.close()
        kolsummary._VCACHE.clear()
        with mock.patch.object(kolsummary, "_hour1", return_value={"hollow": {"n": 6, "hit10": None}}):
            st = kolsummary.verdict_stats(14, now=NOW, kol_db=path, minute_db=os.path.join(d, "none.db"))
        v = st["hollow"]
        self.assertEqual((v["key"], v["few"]), ("premalo", "mjerenja"))
        self.assertIn("not measured yet", public._verdict_cells(v, "en"))
        self.assertIn("još nije izmjereno", public._verdict_cells(v, "hr"))
        self.assertNotIn("too few calls", public._verdict_cells(v, "en"))


class Profile(Base):
    def test_one_sample_on_the_whole_page(self):
        code, html = self.page("/influencer/shiller")
        self.assertEqual(code, 200)
        main = html.split("<main")[1]
        self.assertNotIn("Calls measured", main)                          # legacy kols.stats cards gone
        self.assertNotIn("Hit rate", main)
        self.assertNotIn("Median 24h peak", main)
        self.assertIn("<b>14</b><span>Clean calls", html)
        self.assertIn("On 14 clean measured calls", html)
        recent = html.split("Recent calls")[1].split("</table>")[0]
        self.assertEqual(recent.count("LUCKY"), 1)                        # one row per token
        self.assertNotIn("DUSTY", recent)                                 # under the floor
        self.assertNotIn("UNMEAS", recent)                                # no outcome, no row
        self.assertNotIn("LATEC", recent)
        self.assertIn("The first call on each token", html)
        listen = html.split("Does the market listen?")[1].split("</table>")[0]
        s = KS.stats(KS.clean_calls(self.con(), "shiller"))
        self.assertIn(f"<b>{KS.pct(s['up1h'])}</b>", listen)              # the same 1 h share as the card above

    def test_few_calls_no_percentages_no_threshold(self):
        code, html = self.page("/influencer/mid")
        self.assertEqual(code, 200)
        self.assertIn('content="noindex', html)
        listen = html.split("Does the market listen?")[1].split("</table>")[0]
        self.assertNotIn("%", listen)
        # review 8.12.: the clean-call cards show the count only, no share of 6 calls
        cards = html.split("class='cards c5'>")[1].split("</div></div>")[0]
        self.assertIn("<b>6</b>", cards)
        self.assertNotRegex(cards, r"<b>[+-]?\d+%</b>")
        self.assertIn("too few to say anything", html)
        self.assertNotIn("we need", html)
        self.assertNotIn("Fewer than 10", html)

    def test_similar_chips_show_a_score_only_for_ranked_accounts(self):
        html = self.page("/influencer/shiller")[1]
        chips = html.split("Similar influencers")[1].split("</div>")[0]
        self.assertIn("@steady · 30", chips)
        self.assertRegex(chips, r"@bigname</a>")
        self.assertNotIn("@bigname ·", chips)


class HomeNumbers(unittest.TestCase):
    def test_one_n_per_window(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "kol.db")
        con = kstore.connect(path)
        for i in range(130):
            h = f"acc{i % 13}"
            call(con, f"c{i}", tok(f"C{i:03d}"), h, NOW - (2 + i % 25) * D, r24=0.3 if i % 4 == 0 else -0.4)
            call(con, f"r{i}", tok(f"C{i:03d}"), h, NOW - (2 + i % 25) * D + 600, r24=0.3)   # a repeat post
        for i in range(20):   # measured 24 h result but no peak (max24 NULL): not clean anywhere
            call(con, f"n{i}", tok(f"N{i:03d}"), "acc0", NOW - 3 * D, r24=0.5, mx=None)
        con.commit()
        con.close()
        k = N.kol_number(now=NOW, path=path)
        w = {x["days"]: x for x in N.window_numbers(now=NOW, path=path)}
        self.assertEqual(k["n"], 130)                                    # repeats and max24-NULL rows out
        self.assertEqual(w[30]["n"], k["n"])
        self.assertAlmostEqual(w[30]["up"], k["share"])


class CheckInfluencer(Base):
    def test_no_shares_below_the_minimum_sample(self):
        # review 8.12.: the check-influencer result showed "100 %" shares for an account with one clean call
        from ui import provjeri
        for lang in ("en", "hr"):
            code, d = provjeri.result("bigname")
            self.assertEqual((code, d["measured_calls"], d["enough_data"]), (200, 1, False))
            cards = provjeri.result_html(lang, d).split("class=pv-cards>")[1].split("</div><p")[0]
            self.assertNotRegex(cards, r"<b>[^<]*\d ?%</b>")
            code, d = provjeri.result("steady")
            self.assertTrue(d["enough_data"])
            self.assertRegex(provjeri.result_html(lang, d), r"<b>[^<]*\d ?%</b>")


if __name__ == "__main__":
    unittest.main()
