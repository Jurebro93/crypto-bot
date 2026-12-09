"""Stranica tokena, revizija 7.12. (paket COIN): brojke na jednoj stranici slažu se međusobno i s izvorom.

coin-1   jedna likvidnost s jednom definicijom (svi poolovi po Jupiteru / jedan pool s DexScreenera), bez presude
         "tanak pool" iz jednog od više poolova
coin-4   loša svijeća (zatvaranje izvan reda veličine, svijeća bez volumena) ne ulazi u raspon, pad od vrha ni betu
coin-5   oznaka "nema cijene" (-1) nije cijena; nepoznata burza nema hrvatski naziv na engleskoj stranici
coin-6   AI mišljenje dobiva gotove rečenice s jedinicama; staro mišljenje pisano iz sirovih polja se ne prikazuje
coin-7   jedan odgovor po ovlasti; kad se izvori ne slažu, piše "izvori se ne slažu", ne prolaz
coin-9   zamrznuta snimka: napomena iznad kartica, graf ne završava prije tri tjedna, bez "sada" i bez mišljenja
coin-10  jedan broj holdera na stranici, s imenom izvora
coin-11  "viši 72 h nakon dana Bitcoina +3 %" s brojevima na kojima je udio izmjeren
Bez mreže."""
import json
import os
import re
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_tokenstranice_offline as TT  # noqa: E402
from tokenstranice import misljenje, podaci, store as TS, tumac  # noqa: E402
from ui import bogatije, coins, public, tokenstranica  # noqa: E402
from veliki import metrics  # noqa: E402

D, NOW, A, P = TT.D, TT.NOW, TT.A, TT.P
DAY0 = NOW // D * D
BAD_TS = DAY0 - 20 * D
VERDICTS = ("a thin pool", "a normal pool for its size", "a deep pool for its size")


def text(html):
    return re.sub(r"<[^>]+>", " ", html)


class Base(TT.Base):
    """The token-page fixtures plus: the top 100 coin PENG also read by the midcap collector (one DexScreener pool of
    $100k next to Jupiter's $3M), a RugCheck row for it that disagrees with Jupiter (mint authority, holders), and a
    listing signal whose later prices are the "never readable" marker and a bad print."""

    def fixtures(self):
        super().fixtures()
        mc = sqlite3.connect(os.environ["MIDCAP_DB"])
        mc.execute("INSERT INTO tokens (mint, id, symbol, mcap, liq, vol24, created_ts, first_ts, last_ts, member, why) "
                   "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (P, 9, "PENG", 500e6, 100e3, 400e3, NOW - 300 * D, NOW - 10 * D, NOW,
                                                      0, None))
        mc.execute("INSERT INTO snap (id, ts, px, mc, liq, v24, c24) VALUES (?,?,?,?,?,?,?)",
                   (9, NOW - 600, 0.03, int(500e6), int(100e3), int(400e3), 2.0))
        mc.execute("INSERT INTO safety VALUES (?,?,?,?,?,?,?,?,?,?)", (P, NOW - 3600, 42.7, 200_000, 99.0, 2.0, 0.5, 1, 0,
                                                                     "[]"))
        mc.commit()
        mc.close()
        hc = sqlite3.connect(os.environ["HOLDERI_DB"])
        hc.execute("INSERT INTO signals (mint, symbol, ts, kind, exchange, score, reasons, px, px_1h, px_24h, px_7d) VALUES "
                   "(?,?,?,?,?,?,?,?,?,?,?)", (A, "MIDA", NOW - 2 * D, "pre_listing", "nepoznata", 60, "[]", 3750.0, -1, -1,
                                               17.9e6))
        hc.commit()
        hc.close()

    def ctx(self, now=NOW):
        c = podaci.Ctx(now=now, paths=self.paths)
        self.addCleanup(c.close)
        return c

    def page_row(self, mint):
        con = TS.ro()
        try:
            return TS.page(con, mint=mint)
        finally:
            con.close()

    def set_page(self, mint, **cols):
        con = sqlite3.connect(os.environ["TOKENSTRANICE_DB"])
        con.execute(f"UPDATE pages SET {', '.join(k + '=?' for k in cols)} WHERE mint=?", (*cols.values(), mint))
        con.commit()
        con.close()
        public._cache.clear()
        TS.reset_cache()

    def opinion(self, mint, basis, en, risks=("High insider share",)):
        con = sqlite3.connect(os.environ["TOKENSTRANICE_DB"])
        con.execute("INSERT OR REPLACE INTO opinions (mint, ts, model, data, cost_usd, basis) VALUES (?,?,?,?,?,?)",
                    (mint, NOW, "gpt-5-mini", json.dumps({"en": {"text": en, "risks": list(risks)},
                                                          "hr": {"text": en, "risks": list(risks)}}), 0.002, basis))
        con.commit()
        con.close()
        public._cache.clear()


# ---------- coin-1: one liquidity ---------------------------------------------------------------------------------------

class Liquidity(Base):
    def test_page_reads_jupiters_all_pool_figure_while_it_is_fresh(self):
        nw = podaci.liq_view(podaci.now_of(self.ctx(), P))
        self.assertEqual((nw["liq"], nw["liq_kind"], nw["liq_pool"], nw["liq_agree"]), (3e6, "all", 100e3, 0))
        self.assertEqual(nw["vol24"], 2e6)                          # the volume follows the same source
        self.assertEqual(nw["price"], 0.03)                         # the price stays the collector's
        self.assertEqual(podaci.liq_view(nw), nw)                   # reading it twice changes nothing
        old = podaci.liq_view(podaci.now_of(self.ctx(NOW + 3 * D), P))   # the list row is days old: the one pool
        self.assertEqual((old["liq"], old["liq_kind"], old["liq_agree"]), (100e3, "pool", 0))
        a = podaci.liq_view(podaci.now_of(self.ctx(), A))           # a midcap outside the top list: one pool
        self.assertEqual((a["liq"], a["liq_kind"], a["liq_agree"]), (600e3, "pool", 0))

    def test_stored_record_keeps_the_fields_other_readers_use(self):
        """The sitemap rule (ui/seoindex.coin_listable) and pages.vol24 read the stored liq and vol24: they stay the
        collector's one-pool figures, the all-pool reading is stored next to them."""
        nw = podaci.now_of(self.ctx(), P)
        self.assertEqual((nw["liq"], nw["vol24"], nw["src"]), (100e3, 400e3, "dex"))
        self.assertEqual((nw["liq_all"], nw["vol24_all"]), (3e6, 2e6))
        self.assertNotIn("liq_kind", nw)
        self.refresh()
        row = self.page_row(P)
        self.assertEqual((row["data"]["now"]["liq"], row["data"]["now"]["vol24"], row["vol24"]), (100e3, 400e3, 400e3))

    def test_top100_page_has_one_liquidity_and_no_verdict_from_one_pool(self):
        self.refresh()
        for path, lab, sent in (("/coin/peng", "Liquidity (all pools)", "of liquidity across all its pools"),
                                ("/hr/coin/peng", "Likvidnost (svi poolovi)", "likvidnosti u svim poolovima zajedno")):
            html = self.html(path)[1]
            self.assertIn(lab, html, path)
            self.assertIn(sent, html, path)
            self.assertIn("3.0M" if path == "/coin/peng" else "3,0M", html, path)
            for s in ("$100.0k", "100,0k", "thin pool", "tanak pool", "0.0 % of the market cap", "$400.0k"):
                self.assertNotIn(s, html, (path, s))                # the fourth-deepest pool is not on the page any more

    def test_midcap_page_names_its_one_pool_and_gives_no_depth_verdict(self):
        self.refresh()
        en, hr = self.html("/coin/mida")[1], self.html("/hr/coin/mida")[1]
        self.assertIn("Liquidity (one pool)", en)
        self.assertIn("The one pool we read holds $600.0k of liquidity", en)
        self.assertIn("Likvidnost (jedan pool)", hr)
        self.assertIn("Jedan pool koji čitamo drži", hr)
        for s in VERDICTS + ("Liquidity vs market cap", "would move the price"):
            self.assertNotIn(s, en, s)
        self.assertNotIn("Likvidnost naspram market capa", hr)

    def test_verdict_only_when_two_readings_agree(self):
        d = {"now": {"mcap": 12e6, "liq": 300e3, "vol24": 1e6, "liq_kind": "all", "liq_pool": 600e3, "liq_agree": 1}}
        lines = tumac.explain(d, "en")
        self.assertTrue(any("a normal pool for its size" in s for s in lines["lines"]), lines)
        self.assertTrue(any("would move the price" in s for s in lines["risks"]), lines)
        far = tumac.explain({"now": dict(d["now"], liq_pool=20e3, liq_agree=0)}, "en")
        self.assertFalse(any(v in s for v in VERDICTS for s in far["lines"]), far)
        self.assertFalse(any("would move the price" in s for s in far["risks"]), far)
        old = tumac.explain({"now": {"mcap": 225.7e6, "liq": 101.8e3, "vol24": 482.4e3, "src": "dex"}}, "en")
        self.assertFalse(any(v in s for v in VERDICTS for s in old["lines"]), old)   # a snapshot from before liq_kind
        self.assertTrue(podaci.liq_agree(498.7e3, 917e3))           # Jupiter runs at about half for a one-pool token
        self.assertFalse(podaci.liq_agree(12.2e6, 101.8e3))
        self.assertFalse(podaci.liq_agree(3e6, None))


# ---------- coin-4: bad candles ------------------------------------------------------------------------------------------

class Candles(Base):
    def spoil(self):
        mc = sqlite3.connect(os.environ["MIDCAP_DB"])
        mc.execute("UPDATE c1d SET c=0.2637, h=0.2685 WHERE token=? AND ts=?", (A, BAD_TS))
        mc.execute("UPDATE c1d SET c=0.5, h=0.5, l=0.5, o=0.5, v=0 WHERE token=? AND ts=?", (A, DAY0 - 10 * D))
        self.assertEqual(mc.total_changes, 2)
        mc.commit()
        mc.close()

    def test_bad_print_and_no_volume_candle_do_not_reach_the_numbers(self):
        self.spoil()
        ctx = self.ctx()
        daily = podaci.daily_of(ctx, A, 0.012)
        self.assertNotIn(BAD_TS, [b[0] for b in daily])             # the close 25 times away from its neighbours is gone
        self.assertLess(max(b[2] for b in daily), 0.05)
        flat = next(b for b in daily if b[0] == DAY0 - 10 * D)      # nobody traded: the day keeps the previous close
        prev = next(b for b in daily if b[0] == DAY0 - 11 * D)
        self.assertEqual(flat[1:], (prev[4], prev[4], prev[4], prev[4], 0.0))
        d = podaci.sections(A, ctx, base={"symbol": "MIDA"})
        self.assertLess(d["range"]["hi30"], 0.05)
        self.assertLess(d["range"]["width30"], 500)
        self.assertGreater(d["m"]["dd_ath"], -0.9)
        self.assertEqual(len(d["hist"]["px"]), 59)                  # one day dropped, the no-trade day kept
        self.assertEqual((d["days"], d["enough"]), (60, 1))         # the days we hold: "enough" does not move with it

    def test_page_shows_no_impossible_price(self):
        self.spoil()
        self.refresh()
        for path in ("/coin/mida", "/hr/coin/mida"):
            html = self.html(path)[1]
            for s in ("0.26", "0,26", "0.5000", "0,5000"):
                self.assertNotIn(s, html, (path, s))

    def test_rules_keep_real_moves(self):
        self.assertEqual(podaci.bad_closes([5e-6] * 13 + [0.2637] + [5e-6] * 16), {13})
        self.assertEqual(podaci.bad_closes([1, 1, 1, 10.5, 12, 11]), set())               # a real jump that held
        self.assertEqual(podaci.bad_closes([10, 10, 10, 0.5, 0.4, 0.3], [9] * 6), set())  # a real rug
        self.assertEqual(podaci.bad_closes([1, 1, 1, 50], [9, 9, 9, 0]), {3})             # newest day, no volume
        self.assertEqual(podaci.bad_closes([1, 1, 1, 50], [9, 9, 9, 9]), set())           # newest day, traded
        self.assertEqual(podaci.bad_closes([1, 1, 1, 50], None, 48), set())               # the live price confirms it
        bars = podaci.clean_daily([(i * D, 1.0, 1.1, 0.9, 1.0, 5.0) for i in range(5)] + [(5 * D, 1.0, 900.0, 1e-9, 1.0, 5.0)])
        self.assertEqual(bars[-1][2:4], (podaci.WICK_X, 1 / podaci.WICK_X))               # a wild wick is cut back

    def test_stored_snapshot_with_a_bad_close_is_blanked_not_printed(self):
        px = [[DAY0 - (29 - i) * D, 5e-6] for i in range(30)]
        px[14][1] = 0.2637
        d = {"now": {"price": 5e-6, "mcap": 5e6}, "hist": {"px": px, "mc": [[t, 1] for t, _c in px], "vol": []},
             "range": {"med": 9.0, "p25": 5.0, "p75": 12.0, "n": 30, "lo30": 1.6e-6, "hi30": 0.2685, "pos30": 0.0,
                       "width30": 16205714.0}, "m": {"dd_ath": -1.0, "beta_d": -19036.29, "corr_d": 0.1, "pers30": 1.0},
             "chg": {"7d": 1.0}, "bounces": [{"ts": 1, "up7": 9, "dn7": -9}]}
        s = podaci.sane(d)
        self.assertEqual(len(s["hist"]["px"]), 29)
        self.assertEqual(len(s["hist"]["mc"]), 29)
        self.assertIsNone(s["range"])
        self.assertEqual((s["m"]["dd_ath"], s["m"]["beta_d"], s["m"]["pers30"]), (None, None, 1.0))
        self.assertEqual(d["range"]["width30"], 16205714.0)         # the stored snapshot itself is not touched
        self.assertNotIn("16,205,714", tokenstranica.stats_html(s, "en"))
        self.assertIsNone(podaci.sane({"m": {"beta_d": -20880.0}})["m"]["beta_d"])
        self.assertEqual(podaci.sane({"range": {"pos30": -4.0}})["range"]["pos30"], 0.0)


# ---------- coin-5: listing signals ---------------------------------------------------------------------------------------

class ListingSignals(Base):
    def test_no_price_marker_and_bad_print_are_a_dash(self):
        self.assertIsNone(podaci.lsig_ret(3750, -1))
        self.assertIsNone(podaci.lsig_ret(3750, 17.9e6))
        self.assertIsNone(podaci.lsig_ret(3750, None))
        self.assertIsNone(podaci.lsig_ret(-1, 3750))
        self.assertEqual(podaci.lsig_ret(0.01, 0.012), 20.0)
        rows = podaci.lsig_of(self.ctx(), A, NOW, D)["list"]
        unk = next(x for x in rows if x["ts"] == NOW - 2 * D)
        self.assertEqual((unk["ex"], unk["r1h"], unk["r24h"], unk["r7d"]), (None, None, None, None))
        okx = next(x for x in rows if x["ex"] == "OKX")
        self.assertEqual((okx["r24h"], okx["r7d"]), (20.0, -10.0))

    def test_page_prints_a_dash_and_no_croatian_label_in_english(self):
        self.refresh()
        en, hr = self.html("/coin/mida")[1], self.html("/hr/coin/mida")[1]
        for s in ("-100.0 %", "477,2", "nepoznata burza"):
            self.assertNotIn(s, en, s)
        self.assertIn("not identified", en)
        self.assertIn("supply moved to an exchange wallet we could not identify", en)
        self.assertNotIn("-100,0 %", hr)
        self.assertIn("nije prepoznata", hr)

    def test_stored_snapshot_values_are_guarded_on_read(self):
        d = {"lsig": {"list": [{"ts": 1, "kind": "pre_listing", "ex": "nepoznata burza", "r24h": -100.0, "r7d": 477247.5},
                               {"ts": 2, "kind": "pre_listing", "ex": "Bybit", "r24h": 2.1, "r7d": -0.8}], "fresh": 0}}
        rows = podaci.sane(d)["lsig"]["list"]
        self.assertEqual((rows[0]["ex"], rows[0]["r24h"], rows[0]["r7d"]), (None, None, None))
        self.assertEqual((rows[1]["ex"], rows[1]["r24h"], rows[1]["r7d"]), ("Bybit", 2.1, -0.8))


# ---------- coin-6: the AI opinion -----------------------------------------------------------------------------------------

class Opinion(Base):
    def test_basis_is_finished_sentences_with_units(self):
        self.refresh()
        b = podaci.basis(self.page_row(A)["data"])
        dump = json.dumps(b, ensure_ascii=False)
        self.assertTrue(dump.startswith(podaci.BASIS_MARK), dump[:40])
        self.assertEqual(set(b), {"v", "note", "token", "facts"})
        self.assertFalse(tokenstranica.RAW_KEY.search(" ".join(b["facts"])), b["facts"])   # no field name to quote
        facts = "\n".join(b["facts"])
        self.assertRegex(facts, r"Days with more than \$50k traded, last 30 days: \d+ of 30\.")
        self.assertIn("Liquidity of the one pool we read: $600.0k.", facts)
        self.assertIn("Holders: 4,000 (our daily count).", facts)
        self.assertIn("Mint authority: revoked.", facts)
        self.assertNotIn(A, dump)
        self.assertNotRegex(dump, r"\bATH\b")
        self.assertIn("our two sources disagree", "\n".join(podaci.basis(self.page_row(P)["data"])["facts"]))

    def test_the_batch_stores_the_new_basis_and_the_page_shows_that_opinion(self):
        self.refresh()
        seen = []

        def call(model, instr, user, schema, name, max_out, effort):
            seen.append(user)
            return {"data": {"opinion_en": "Volume was above $50k on 30 of 30 days and insiders hold 35.5 %.",
                             "opinion_hr": "Volumen je bio iznad 50k $ u 30 od 30 dana, a insajderi drže 35,5 %.",
                             "risks_en": ["High insider share"], "risks_hr": ["Visok udio insajdera"]},
                    "usage": {"in": 900, "out": 700}, "model": model, "cost_usd": 0.002}
        misljenje.CALL, misljenje.DAY_USD = call, 1.0
        con = TS.connect()
        misljenje.run_batch(con, NOW, batch=50)
        stored = con.execute("SELECT basis FROM opinions WHERE mint=?", (A,)).fetchone()[0]
        con.close()
        self.assertTrue(stored.startswith(podaci.BASIS_MARK))
        self.assertTrue(all(u.startswith(podaci.BASIS_MARK) for u in seen))
        public._cache.clear()
        en, hr = self.html("/coin/mida")[1], self.html("/hr/coin/mida")[1]
        self.assertIn("30 of 30 days", en)
        self.assertIn("from that day's numbers", en)
        self.assertNotIn("from the numbers on this page", en)
        self.assertIn("iz brojki tog dana", hr)

    def test_opinion_written_from_raw_fields_is_not_shown(self):
        self.refresh()
        raw = json.dumps({"symbol": "MIDA", "market_cap_usd": 12000000, "days_with_volume_over_50k_share_30d": 1.0})
        self.opinion(A, raw, "24-hour volume is 525,711 USD while days_with_volume_over_50k_share_30d is only 1.")
        en = self.html("/coin/mida")[1]
        self.assertNotIn("days_with_volume", en)
        self.assertNotIn("AI opinion, not financial advice", en)
        self.assertIn("No AI opinion yet", en)
        good = json.dumps(podaci.basis(self.page_row(A)["data"]))
        self.opinion(A, good, "Liquidity_usd is 433770 and mint_authority_active true.")   # a field name slipped through
        en = self.html("/coin/mida")[1]
        self.assertNotIn("433770", en)
        self.assertIn("No AI opinion yet", en)
        self.opinion(A, good, "Volume was above $50k on 30 of 30 days.")
        self.assertIn("Volume was above $50k on 30 of 30 days.", self.html("/coin/mida")[1])


# ---------- coin-7: one authority answer -----------------------------------------------------------------------------------

class Authority(Base):
    def test_one_answer_per_authority(self):
        au = podaci.authority
        self.assertEqual(au({"rc": {"mint_auth": 1, "freeze_auth": 0}, "jup": {"mint_off": True, "freeze_off": True}}),
                         {"mint": "conflict", "freeze": "off"})
        self.assertEqual(au({"rc": {"mint_auth": 0, "freeze_auth": 0}}), {"mint": "off", "freeze": "off"})
        self.assertEqual(au({"jup": {"mint_off": False, "freeze_off": True}}), {"mint": "on", "freeze": "off"})
        self.assertEqual(au({}), {"mint": None, "freeze": None})
        self.assertEqual(au({"rc": {"mint_auth": 0, "freeze_auth": 0}}, jup={"mint_off": False}),
                         {"mint": "conflict", "freeze": "off"})

    def test_rug_check_never_counts_a_disagreement_as_a_pass(self):
        r = {"a": {"mintAuthorityDisabled": True, "freezeAuthorityDisabled": True}, "liq": 3e6, "mcap": 5e8,
             "holders": 50_000}
        base = bogatije.rug_checks(r, "en")
        rows = bogatije.rug_checks(r, "en", auth={"mint": "conflict", "freeze": "off"})
        self.assertEqual(rows[0], ("Mint authority", "sources disagree", "warn"))
        self.assertEqual(sum(1 for x in rows if x[2] == "ok"), sum(1 for x in base if x[2] == "ok") - 1)
        self.assertEqual(len(rows), len(base))
        self.assertEqual(bogatije.rug_checks(r, "hr", auth={"mint": "conflict"})[0][1:], ("izvori se ne slažu", "warn"))
        self.assertEqual(bogatije.rug_checks(r, "en", auth={"mint": "on", "freeze": "off"})[0][2], "bad")
        self.assertNotIn("Liquidity vs market cap", [x[0] for x in bogatije.rug_checks(r, "en", skip=("ratio",))])

    def test_page_says_sources_disagree_everywhere(self):
        self.refresh()                                              # PENG: Jupiter says revoked, RugCheck says active
        en, hr = self.html("/coin/peng")[1], self.html("/hr/coin/peng")[1]
        self.assertIn("Mint authority: <b>sources disagree</b>", en)
        self.assertIn("sources disagree ⚠", en)
        self.assertIn("Our two sources disagree on whether the mint or freeze authority is revoked", en)
        self.assertNotIn("Mint and freeze authority are revoked", en)
        self.assertNotIn("Mint or freeze authority is still active", en)
        self.assertNotRegex(en, r"Mint authority</td><td class=n><b>(revoked|active)")
        self.assertIn("izvori se ne slažu", hr)
        self.assertNotIn("Mint i freeze ovlast su ukinute", hr)
        ok, n = map(int, re.search(r"(\d+) of (\d+) checks pass", en).groups())
        self.assertLess(ok, n)


    def test_half_a_reading_is_never_a_pass_or_a_claim_about_both(self):
        """Mint revoked per Jupiter, freeze not reported, no RugCheck row: the FAQ neither says both are revoked nor
        that it has no reading of either (review, 8.12.)."""
        mc = sqlite3.connect(os.environ["MIDCAP_DB"])
        mc.execute("DELETE FROM safety WHERE mint=?", (P,))          # the test fixture only
        mc.commit()
        mc.close()
        pc = sqlite3.connect(coins.DB)
        pc.execute("UPDATE coins SET audit=? WHERE mint=?", (json.dumps({"mintAuthorityDisabled": True}), P))
        pc.commit()
        pc.close()
        self.refresh()
        public._cache.clear()
        en, hr = text(self.html("/coin/peng")[1]), text(self.html("/hr/coin/peng")[1])
        self.assertIn("We do not have a reading of both the mint and the freeze authority", en)
        self.assertNotIn("Mint and freeze authority are revoked", en)
        self.assertIn("nemamo očitanje obiju ovlasti", hr)
        self.assertNotIn("Mint i freeze ovlast su ukinute", hr)

# ---------- coin-9: a token we no longer track ------------------------------------------------------------------------------

class Frozen(Base):
    OLD0 = DAY0 - 50 * D

    def freeze_peng(self):
        """PENG's snapshot as production had OTC's: frozen three weeks ago with a chart that ends there at three times
        today's price, while the coin list still refreshes the price."""
        self.refresh()
        d = self.page_row(P)["data"]
        d["hist"]["px"] = [[self.OLD0 + i * D, 0.09] for i in range(30)]
        d["range"] = {"n": 30, "med": 8.0, "p25": 5.0, "p75": 11.0, "lo30": 0.08, "hi30": 0.1, "pos30": -4.0,
                      "width30": 25.0}
        self.set_page(P, active=0, out_ts=self.OLD0 + 29 * D, out_why="mc_low", data=json.dumps(d))

    def test_frozen_top100_page_is_clearly_frozen(self):
        self.freeze_peng()
        for path, note, stats in (("/coin/peng", "We stopped tracking this token in detail on", "Statistics as of"),
                                  ("/hr/coin/peng", "Ovaj token smo prestali detaljno pratiti", "Statistika na dan")):
            html = self.html(path)[1]
            self.assertIn(note, html, path)
            self.assertLess(html.index(note), html.index("<div class=cards>"), path)      # above the cards and chart
            self.assertIn(stats, html, path)
            self.assertNotIn(str(self.OLD0 + 29 * D), html, path)   # the chart that ended three weeks ago is not drawn
            for s in ("What the numbers say", "Što kažu brojke", "Right now", "Sada stoji", "fell under $2M",
                      "-4 %", "−4 %"):
                self.assertNotIn(s, html, (path, s))

    def test_frozen_page_draws_the_current_series_when_we_have_one(self):
        self.freeze_peng()
        con = sqlite3.connect(coins.DB)
        for k in range(1, 6):
            con.execute("INSERT OR REPLACE INTO coin_hist VALUES (?,?,?,?,?,?)", (P, DAY0 - k * D + 60, 0.03 + 0.001 * k,
                                                                                 500e6, 50_000 - 10 * k, 3e6))
        con.commit()
        con.close()
        public._cache.clear()
        html = self.html("/coin/peng")[1]
        # 9.12. (proposal 6): the chart is graf's; its table names each day instead of carrying raw timestamps
        from ui import graf
        chart = re.search(r'<figure class="gf" id="gf-c">.*?</figure>', html, re.S).group(0)
        self.assertIn(">%s<" % graf._when(DAY0 - 5 * D, "day", "en"), chart)    # the list's own prices by day
        self.assertIn(">%s<" % graf._when(DAY0 - D, "day", "en"), chart)
        self.assertNotIn(graf._when(self.OLD0 + 29 * D, "day", "en"), chart)  # not the candles that ended weeks ago
        self.assertNotIn(str(self.OLD0 + 29 * D), html)

    def test_frozen_page_never_falls_back_to_candles_that_ended_weeks_ago(self):
        """Nothing current at all: the small chart must not draw our daily candles that ended with the snapshot."""
        self.freeze_peng()
        from dugo import store as dstore
        dc = dstore.connect(os.environ["DUGO_DB"])
        dc.executemany("INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?,?)",
                       [(P, self.OLD0 + i * D, 0.09, 0.09, 0.09, 0.09, 5e5) for i in range(30)])
        dc.commit()
        dc.close()
        public._cache.clear()
        for path, src, px in (("/coin/peng", "daily, last 30 days", "$0.0900"),
                              ("/hr/coin/peng", "dnevno, zadnjih 30 dana", "$0,0900")):
            html = self.html(path)[1]
            self.assertNotIn(src, html, path)
            self.assertNotIn(px, html, path)                        # three times today's price, from three weeks ago
            self.assertNotIn(str(self.OLD0 + 29 * D), html, path)

    def test_active_page_keeps_reading_and_opinion_slot(self):
        self.refresh()
        html = self.html("/coin/peng")[1]
        self.assertIn("What the numbers say", html)
        self.assertNotIn("We stopped tracking this token in detail", html)

    def test_frozen_midcap_page_has_dated_statistics_and_no_present_tense(self):
        self.refresh()
        self.set_page(A, active=0, out_ts=NOW - 5 * D, out_why="out")
        en, hr = self.html("/coin/mida")[1], self.html("/hr/coin/mida")[1]
        self.assertIn("We no longer track this token", en)
        self.assertIn("Statistics as of", en)
        self.assertIn("Statistika na dan", hr)
        for s in ("What the numbers say", "Right now", "AI opinion, not financial advice", "No AI opinion yet"):
            self.assertNotIn(s, en, s)

    def test_position_in_the_range_is_always_inside_it(self):
        days = [(DAY0 - (30 - i) * D, 1.0, 1.2, 0.9, 1.0, 9.0) for i in range(30)]
        low = podaci.range_of(days + [(DAY0, 0.9, 0.9, 0.4, 0.5, 9.0)], NOW)       # today under the 30-day low
        self.assertEqual((low["pos30"] >= 0, low["lo30"]), (True, 0.4))
        high = podaci.range_of(days + [(DAY0, 1.2, 3.0, 1.2, 3.0, 9.0)], NOW)      # today above the 30-day high
        self.assertEqual((high["pos30"], high["hi30"]), (100.0, 3.0))


# ---------- coin-10: one holder count ---------------------------------------------------------------------------------------

class Holders(Base):
    def test_one_count_named_by_whose_it_is(self):
        hc = podaci.holder_count
        both = {"rc": {"holders": 2_010_853}, "n_holders_jup": 562_312, "jup_fresh": 1, "hist": [[1, 570_000]]}
        self.assertEqual(hc(both), (562_312, "jup"))
        self.assertEqual(hc(dict(both, jup_fresh=0)), (570_000, "day"))
        self.assertEqual(hc({"rc": {"holders": 2_010_853}}), (2_010_853, "rc"))
        self.assertEqual(hc(both, live=600_000), (600_000, "jup"))
        self.assertEqual(hc({"n_holders_jup": 5}, top=True), (5, "jup"))            # a snapshot from before jup_fresh
        self.assertEqual(hc({}), (None, None))

    def test_top100_page_prints_jupiters_count_only(self):
        self.refresh()
        for path, n, other in (("/coin/peng", "50,000", "200,000"), ("/hr/coin/peng", "50.000", "200.000")):
            html = self.html(path)[1]
            self.assertIn(n, html, path)
            self.assertNotIn(other, html, path)                     # RugCheck's four times larger count
            self.assertNotIn("RugCheck)", html, path)               # nor a second top-10 share
            self.assertNotIn("42.7", html.replace(",", "."), path)

    def test_midcap_page_prints_one_count_with_its_source(self):
        self.refresh()
        en, hr = self.html("/coin/mida")[1], self.html("/hr/coin/mida")[1]
        self.assertIn("Holders (our daily count)", en)
        self.assertIn("4,000", en)                                  # the table, the rug check and the chart's last day
        self.assertNotIn("4,321", en)                               # RugCheck's count is not a second number
        self.assertIn("Holderi (naše dnevno brojanje)", hr)
        self.assertNotIn("4.321", hr)


# ---------- coin-11 and the page's language tables ---------------------------------------------------------------------------

class Rest(unittest.TestCase):
    def test_bitcoin_row_carries_the_counts_of_its_share(self):
        d0 = 1_700_000_000 // D * D
        btc = [(d0 + i * D, 100.0 * (1.04 if i % 3 == 0 else 1.0) ** 1 * (1 + 0.001 * i)) for i in range(40)]
        daily = [(d0 + i * D, 1.0, 1.1, 0.9, 1.0 + 0.01 * ((i * 7) % 5), 9e4) for i in range(38)]
        m = metrics.compute(daily, [], btc, [], None, d0 + 40 * D)
        self.assertGreater(m["btc_up_n"], m["btc_up72_n"])          # fewer days can be measured at 72 h than at 24 h
        self.assertEqual(m["btc_up_hit"], round(m["btc_up72_k"] / m["btc_up72_n"], 3))
        html = tokenstranica.stats_html({"m": m}, "en")
        self.assertIn(f"({m['btc_up72_k']} of {m['btc_up72_n']})", html)
        self.assertNotIn(f"of {m['btc_up_n']})", html)
        line = next(s for s in tumac.explain({"m": m}, "en")["lines"] if "Bitcoin rose" in s)
        self.assertIn(f"After {m['btc_up72_n']} days", line)

    def test_english_and_croatian_tables_stay_in_step(self):
        for tab in (tokenstranica.L, tumac.T, public.C, bogatije.T):
            self.assertEqual(set(tab["en"]), set(tab["hr"]))
        for k in ("card_liq", "card_vol", "hold_kind", "lsig_kind"):
            self.assertEqual(set(tokenstranica.L["en"][k]), set(tokenstranica.L["hr"][k]), k)
        new = " ".join(str(tab[lang][k]) for tab, keys in (
            (tokenstranica.L, ("card_liq", "card_vol", "frozen_top", "stats_h_frozen", "hold_kind", "auth_conf",
                               "ex_unknown", "op_date")),
            (tumac.T, ("size_all", "size_pool", "turn_pool", "r_auth_conf")),
            (public.C, ("auth_conf", "safe_conf", "safe_unk")), (bogatije.T, ("auth_conf",)))
            for lang in ("en", "hr") for k in keys)
        self.assertNotIn("—", new)                                  # no em dash in user-visible text
        self.assertNotRegex(new, r"[A-Z]{3,}_[A-Z_]+")              # no env-variable style name


if __name__ == "__main__":
    unittest.main()
