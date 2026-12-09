"""NOVCANICI-BLOK (8.12., revizija, prijedlog 8, stranični dio): the block "Novčanici koje pratimo" on the token pages
(wallets/potoken.py, ui/tokenstranica.novcanici_html), the one holder count in the app and the wallet list's words.

    * counts only without token_amount (no flow, never SOL); with it the net amount and its value at the record's price
    * no data = no block (the page as before); a fact without data has no tile, never a 0
    * "pri dnu raspona" is point in time: the range live AT the buy, never today's one
    * the period: "7 dana" / "30 dana" only over data we hold, else "od <datum>" (14-day and 30-day fixtures)
    * public pages count up to 24 hours ago (no 24 h tile), the app is fresh; no address, no wallet link in public HTML
    * the insiders table hides rows without a count; the app's "Tržište" prints the block's ONE holder count
    * the words: "Novčanici koje pratimo", "Rani na tokenima koji su kasnije rasli"; never "za kopiranje", "dokazan(i)",
      "provjeren(i)" in the outputs this package owns; no threshold or setting in any text

Offline: temporary databases, no network, no translation call."""
import os
import re
import sqlite3
import sys
import time
import unittest
from html import unescape
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_raspon_stranice_offline as RT  # noqa: E402
import test_tokenstranice_offline as TT  # noqa: E402
from raspon import recenice, store as RS  # noqa: E402
from ui import public, tokenstranica  # noqa: E402
from wallets import potoken  # noqa: E402

D, H, NOW = TT.D, 3600, TT.NOW
A, G, P = TT.A, TT.G, TT.P
# wallet addresses as the webhook stores them (44 characters): none may reach a public page, not even shortened
W = ["Wa%02dxQ7mZkP3vN8rT2yLc5hJ9dF4gB6sXeU1oRwAq" % i for i in range(12)]
FORBIDDEN = re.compile(r"za kopiranje|dokazan|dokazani|provjeren|koga kopirati", re.I)


def hype(path, rows, amount=False, dugo=None, dugo_amount=False):
    """hype.db with chain_trades (as kol/chainwatch makes it; + token_amount when amount) and, when dugo is given, the
    long copy chain_trades_dugo. rows: (wallet, mint, side, ts[, token_amount])."""
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    for tab, rs, has in (("chain_trades", rows, amount), ("chain_trades_dugo", dugo, dugo_amount)):
        if rs is None:
            continue
        con.execute(f"CREATE TABLE {tab} (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL"
                    + (", token_amount REAL" if has else "") + ", PRIMARY KEY (sig, mint))")
        con.execute(f"CREATE INDEX {tab}_ts ON {tab} (ts)")
        for i, r in enumerate(rs):
            w, m, side, ts = r[:4]
            vals = [f"{tab[:3]}{i}", w, m, side, int(ts), 0.5] + ([r[4] if len(r) > 4 else None] if has else [])
            con.execute(f"INSERT INTO {tab} VALUES ({','.join('?' * len(vals))})", vals)
    con.commit()
    con.close()


def week_rows(mint=A):
    """Four wallets bought and one sold in the last week (one buy today), the data start 14 days ago (KEEP_DAYS)."""
    return [(W[0], mint, "buy", NOW - 13 * D), (W[1], mint, "buy", NOW - 5 * D), (W[2], mint, "buy", NOW - 4 * D),
            (W[3], mint, "buy", NOW - 3 * D), (W[1], mint, "sell", NOW - 2 * D), (W[4], mint, "buy", NOW - 2 * H),
            (W[9], P, "buy", NOW - 14 * D + H)]   # another token's row: where the data begin


def visible(html):
    html = re.sub(r"<style\b.*?</style>|<script\b.*?</script>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))


def block(html):
    m = re.search(r"<section class=nvb id=novcanici>.*?</section>", html, re.S)
    return m.group(0) if m else ""


class Base(RT.Base):
    def setUp(self):
        super().setUp()
        self.old_hype = os.environ.get("HYPE_DB")
        self.hdb = os.path.join(self.d, "hype.db")
        os.environ["HYPE_DB"] = self.hdb
        potoken.reset_cache()

    def tearDown(self):
        if self.old_hype is None:
            os.environ.pop("HYPE_DB", None)
        else:
            os.environ["HYPE_DB"] = self.old_hype
        potoken.reset_cache()
        super().tearDown()

    def data(self, mint=A, delay=0, now=NOW):
        potoken.reset_cache()
        return potoken.za_token(mint, now=now, delay_s=delay)

    def moves(self, rows):
        con = sqlite3.connect(os.environ["HOLDERI_DB"])
        con.executemany("INSERT INTO moves (mint, ts, sender, sender_cls, dest, dest_cls, exchange, pct, kind) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", rows)
        con.commit()
        con.close()


# ---------- the aggregator -------------------------------------------------------------------------------------------

class Aggregator(Base):
    def test_counts_only_without_token_amount(self):
        hype(self.hdb, week_rows())
        a = self.data()
        self.assertEqual((a["d7"]["kupilo"], a["d7"]["prodalo"]), (4, 1))      # distinct wallets
        self.assertEqual((a["h24"]["kupilo"], a["h24"]["prodalo"]), (1, 0))
        self.assertEqual(a["dugo"]["novcanika"], 5)
        self.assertIsNone(a["tok"])                                            # no column: no flow
        for lang in ("en", "hr"):
            b = tokenstranica.novcanici_html(A, lang, sym="MIDA", data=a)
            self.assertIn("id=novcanici", b)
            self.assertNotIn("SOL", visible(b))                                # never a flow in SOL
            self.assertNotIn("Net", visible(b))
            self.assertNotIn("Neto", visible(b))

    def test_flow_with_token_amount(self):
        rows = [(W[0], A, "buy", NOW - 6 * D, 1_000_000), (W[1], A, "buy", NOW - 5 * D, 400_000),
                (W[2], A, "buy", NOW - 4 * D, 300_000), (W[1], A, "sell", NOW - 2 * D, 200_000),
                (W[3], A, "buy", NOW - 1 * D, 100_000), (W[9], P, "buy", NOW - 14 * D + H, 5)]
        hype(self.hdb, rows, amount=True)
        with mock.patch.object(potoken, "_cijena_zapis", return_value=0.012):
            a = self.data()
        self.assertAlmostEqual(a["tok"]["kolicina"], 1_600_000)
        self.assertAlmostEqual(a["tok"]["usd"], 19_200)
        self.assertTrue(a["tok"]["puni"])
        en = visible(tokenstranica.novcanici_html(A, "en", sym="MIDA", data=a))
        hr = visible(tokenstranica.novcanici_html(A, "hr", sym="MIDA", data=a))
        self.assertIn("1.6M MIDA Net bought, 7 days ≈ $19.2k", en)
        self.assertIn("1,6 M MIDA Neto kupili, 7 dana ≈ $19,2k", hr)
        # a net sale is said as one, without a minus sign in front of "bought"
        neg = dict(a, tok=dict(a["tok"], kolicina=-250_000.0, usd=-3000.0))
        self.assertIn("250k MIDA Net sold, 7 days ≈ $3.0k", visible(tokenstranica.novcanici_html(A, "en", sym="MIDA", data=neg)))
        # one swap in the window without its amount: no flow (a partial sum would be wrong)
        hype(self.hdb, rows[:2] + [(W[2], A, "buy", NOW - 4 * D, None)] + rows[3:], amount=True)
        with mock.patch.object(potoken, "_cijena_zapis", return_value=0.012):
            self.assertIsNone(self.data()["tok"])
        # too few swaps or wallets: no flow
        hype(self.hdb, rows[:2] + rows[-1:], amount=True)
        self.assertIsNone(self.data()["tok"])

    def test_flow_from_the_first_filled_row_says_since(self):
        """The column is filled from the webhook's deploy on: the flow covers only that and says "od <datum>"."""
        rows = [(W[5], A, "buy", NOW - 6 * D, None), (W[0], A, "buy", NOW - 3 * D, 10.0), (W[1], A, "buy", NOW - 2 * D, 10.0),
                (W[2], A, "buy", NOW - 2 * D + 60, 10.0), (W[3], A, "sell", NOW - D, 5.0), (W[4], A, "buy", NOW - H, 1.0),
                (W[9], P, "buy", NOW - 14 * D + H, None)]
        hype(self.hdb, rows, amount=True)
        with mock.patch.object(potoken, "_cijena_zapis", return_value=None):
            a = self.data()
        self.assertEqual(a["tok"]["od_ts"], NOW - 3 * D)
        self.assertFalse(a["tok"]["puni"])
        self.assertIsNone(a["tok"]["usd"])                                     # no fresh price: no dollar line
        b = visible(tokenstranica.novcanici_html(A, "hr", sym="MIDA", data=a))
        self.assertIn(f"Neto kupili, od {recenice.datum(NOW - 3 * D, 'hr')}", b)
        self.assertNotIn("≈", b)

    def test_empty_data_no_block(self):
        self.assertIsNone(self.data())                                         # no hype.db at all
        hype(self.hdb, [])
        self.assertIsNone(self.data())                                         # the table, no rows
        hype(self.hdb, [(W[0], P, "buy", NOW - D)])
        self.assertIsNone(self.data())                                         # rows of another token only
        self.assertEqual(tokenstranica.novcanici_html(A, "en"), "")
        self.assertEqual(tokenstranica.novcanici_html(A, "hr", app=True), "")
        self.assertEqual(tokenstranica.novcanici_html(A, "en", data={"d7": None, "dugo": {"novcanika": 0}}), "")

    def test_buys_near_the_low_use_the_range_live_at_the_buy(self):
        """MIDA's ranges (test_raspon_stranice): 0.018-0.026 from -14 to -7 days, today's 0.010-0.014 from -6 days.
        A buy at 0.019 ten days ago is near the low of ITS range (above today's top); a buy at 0.0105 twelve days ago
        is near today's low but under the low of the range live then: it does not count."""
        rows = [(W[0], A, "buy", NOW - 10 * D), (W[1], A, "buy", NOW - 9 * D), (W[2], A, "buy", NOW - 3 * D),
                (W[3], A, "buy", NOW - 12 * D), (W[4], A, "buy", NOW - 20 * D), (W[5], A, "sell", NOW - 3 * D + 60)]
        hype(self.hdb, [], dugo=rows)
        mc = sqlite3.connect(os.environ["MIDCAP_DB"])
        mc.executemany("INSERT INTO snap (id, ts, px, mc, liq, v24, c24) VALUES (1,?,?,0,0,0,0)",
                       [(NOW - 10 * D - 300, 0.019), (NOW - 3 * D - 600, 0.0105), (NOW - 12 * D - 100, 0.0105),
                        (NOW - 20 * D - 60, 0.0101)])
        mc.commit()
        mc.close()
        con = RS.connect(self.rdb)
        tid = con.execute("SELECT tid FROM tokeni WHERE mint=?", (A,)).fetchone()[0]
        c9 = (NOW - 9 * D) // (4 * H) * (4 * H)
        con.execute("INSERT INTO svijece (tid, ts, o, h, l, c, izvor) VALUES (?,?,?,?,?,?,1)", (tid, c9, 0.025, 0.026, 0.024, 0.025))
        con.commit()
        con.close()
        a = self.data()
        self.assertEqual(a["dno"]["kupnji"], 2)          # -10 d (its own range) and -3 d (today's): not -9, -12, -20
        self.assertEqual(a["dno"]["novcanika"], 2)
        # today's range alone would have counted the -12 d buy and not the -10 d one: the same total, other buys
        today = [e for e in potoken._rasponi(A, self.rdb) if e["do_ts"] is None]
        self.assertEqual(sorted(t for t, p in ((NOW - 10 * D, 0.019), (NOW - 12 * D, 0.0105))
                                if 0 <= (p - today[0]["dno"]) / (today[0]["vrh"] - today[0]["dno"]) < 1 / 3), [NOW - 12 * D])
        en = visible(tokenstranica.novcanici_html(A, "en", data=a))
        self.assertIn("2 Buys near the range low", en)
        self.assertIn("2 wallets", en)

    def test_period_14_days_says_since_and_30_days_says_30(self):
        hype(self.hdb, week_rows())                                            # live table only: 14 days
        a = self.data()
        start = recenice.datum(NOW - 14 * D + H, "hr"), recenice.datum(NOW - 14 * D + H, "en")
        hr = visible(tokenstranica.novcanici_html(A, "hr", app=True, data=a))
        self.assertIn(f"Trgovali tokenom (novčanika), od {start[0]}", hr)
        self.assertIn("Kupili (novčanika), 7 dana", hr)
        self.assertNotIn("30 dana", hr)
        self.assertNotIn("30 days", hr)
        self.assertIn(f"Traded it (wallets), since {start[1]}", hr)            # (the English half of the app block)
        # the long copy reaches 35 days back for this token: the 30-day window is full
        hype(self.hdb, week_rows(), dugo=[(W[6], A, "buy", NOW - 35 * D), (W[7], A, "sell", NOW - 20 * D)])
        a = self.data()
        self.assertTrue(a["dugo"]["puni"])
        self.assertEqual(a["dugo"]["novcanika"], 6)                            # (the -35 d row is outside 30 days)
        hr = visible(tokenstranica.novcanici_html(A, "hr", data=a))
        en = visible(tokenstranica.novcanici_html(A, "en", data=a))
        self.assertIn("Trgovali tokenom (novčanika), 30 dana", hr)
        self.assertIn("Traded it (wallets), 30 days", en)
        self.assertNotIn(", od ", hr)
        self.assertNotIn(", since ", en)

    def test_exchange_sends_traced_only_with_delay(self):
        hype(self.hdb, week_rows())
        self.moves([(A, NOW - 3 * D, W[10], "whale", "ExchDest1", "exchange", "binance", 1.2, "to_exchange"),
                    (A, NOW - 2 * D, W[11], "team", "ExchDest2", "exchange", "nepoznata", 0.4, "deposit_sweep"),
                    (A, NOW - 2 * H, W[10], "whale", "ExchDest1", "exchange", "binance", 0.3, "to_exchange"),
                    (A, NOW - 4 * D, None, "untraced", "ExchDest3", "exchange", "mexc", 0.9, "balance_jump"),
                    (A, NOW - 9 * D, W[11], "team", "ExchDest2", "exchange", "mexc", 0.5, "to_exchange")])
        app = self.data()
        pub = self.data(delay=public.PUBLIC_DELAY_S)
        self.assertEqual((app["burze"]["slanja"], app["burze"]["posiljatelja"]), (3, 2))
        self.assertEqual((pub["burze"]["slanja"], pub["burze"]["posiljatelja"]), (2, 2))   # the last day is members'
        b = visible(tokenstranica.novcanici_html(A, "en", data=pub))
        self.assertIn("Large holders sent part of the supply to an exchange", b)
        self.assertIn("2 Large holders' sends to an exchange", b)
        self.assertNotIn("mexc", b.lower())                                    # balance jumps and old sends are not sends
        # no traced send is never said as "nobody sent"
        con = sqlite3.connect(os.environ["HOLDERI_DB"])
        con.execute("DELETE FROM moves")
        con.commit()
        con.close()
        self.assertIsNone(self.data()["burze"])


# ---------- the pages ------------------------------------------------------------------------------------------------

class Pages(Base):
    def test_public_pages_block_after_the_charts_delayed_without_addresses(self):
        hype(self.hdb, week_rows() + [(W[5], G, "buy", NOW - 3 * D), (W[6], P, "buy", NOW - 3 * D),
                                      (W[7], P, "sell", NOW - 2 * D)])
        self.refresh()
        for slug, sym in (("mida", "MIDA"), ("peng", "PENG")):
            pg = self.pages(slug)
            en, hr = block(pg["en"]), block(pg["hr"])
            self.assertTrue(en and hr, slug)
            self.assertIn("<h2 class=s>Wallets we track</h2>", en)
            self.assertIn("<h2 class=s>Novčanici koje pratimo</h2>", hr)
            self.assertIn("Shown here with a 24-hour delay.", en)
            self.assertIn("Ovdje s odgodom od 24 sata.", hr)
            for html in pg.values():
                self.assertGreater(html.index("id=novcanici"), html.index("<div class=cards>"))
                for w in W:
                    self.assertNotIn(w, html)
                    self.assertNotIn(w[:4] + "…", html)
                    self.assertNotIn(w[:6], html)
                self.assertNotIn("/wallet/", block(html))
        en = visible(block(self.pages("mida")["en"]))
        self.assertNotIn("24 h", en)                                         # no fresh tile on a public page
        self.assertIn("3 Bought (wallets), 7 days", en)                      # the buy 2 hours ago is not counted
        self.assertIn("1 Sold (wallets), 7 days", en)

    def test_no_data_page_as_before(self):
        self.refresh()
        for slug in ("mida", "peng"):
            for html in self.pages(slug).values():
                self.assertNotIn("id=novcanici", html)
                self.assertNotIn("class=nvb", html)

    def test_app_block_fresh_both_languages_no_dictionary_needed(self):
        hype(self.hdb, week_rows())
        self.refresh()
        html = self.app(A)
        i = html.index("id=novcanici")
        self.assertIn("Novčanici koje pratimo</span>", html)
        self.assertNotIn(">Smart walleti<", html)
        self.assertLess(html.index("Novčanici koje pratimo</span>"), i)
        b = html[i:html.index("nvb-m", html.index("nvb-en", i))]
        self.assertIn("Kupili (novčanika), 24 h", b)
        self.assertIn("Bought (wallets), 24 h", b)
        self.assertIn("lang=hr translate=no", b)
        self.assertIn("lang=en translate=no", b)
        missing, _ = RT.walk_en(tokenstranica.novcanici_html(A, "hr", app=True))
        self.assertEqual(missing, [])
        css = tokenstranica.NOV_CSS
        self.assertIn("html[lang=en] .nvb-app .nvb-en{display:block}", css)
        self.assertIn("html[lang=en] .nvb-app .nvb-hr{display:none}", css)
        from ui import data, pages
        with mock.patch.object(data, "sightings", return_value=[]):
            self.assertNotIn("Nijedan novčanik", pages._smart_html(A, {}, NOW))   # no hint against the block's counts

    def test_app_wallet_rows_say_what_the_marks_measure(self):
        from ui import data, pages
        sg = [{"wallet": W[0], "role": "smart", "sol_in": 2.0, "ts": NOW - H}, {"wallet": W[1], "role": "smart", "sol_in": 1.0,
                                                                                  "ts": NOW - 2 * H}]
        with mock.patch.object(data, "sightings", return_value=sg), mock.patch.object(data, "q", return_value=[]), \
                mock.patch.object(data, "copy_rank", return_value={W[1]: {"score": 64.0}}), \
                mock.patch("wallets.dokazani.latest", return_value=[{"wallet": W[0]}]):
            html = pages._smart_html(A, {}, NOW, "MIDA")
        seen = visible(html)
        self.assertIn("Novčanici koje pratimo", seen)
        self.assertIn("u plusu i na novijima", seen)
        self.assertIn("ocjena 64", seen)
        self.assertIsNone(FORBIDDEN.search(seen), seen)
        self.assertIn(f"/wallet/{W[0]}", html)                                # the app keeps its wallet links

    def test_insiders_rows_without_a_count_are_left_out(self):
        d = {"ins": {"events": 3, "wallets": 0, "before": None, "sold_into": 0, "groups": 0, "smart_sig": 2}}
        for lang in ("en", "hr"):
            h = tokenstranica.insiders_html(d, lang)
            self.assertEqual(h.count("<tr>"), 2)
            self.assertNotIn("<b>0</b>", h)
        none = tokenstranica.insiders_html({"ins": {"events": 0, "smart_sig": 0, "wallets": 0}}, "en")
        self.assertNotIn("<b>0</b>", none)
        self.assertIn(tokenstranica.L["en"]["ins_none"], none)

    def test_app_market_prints_the_one_holder_count(self):
        """Without a stored record the app's "Tržište" printed RugCheck's count (1,000 in the stub) while the token-page
        block further down printed podaci.holder_info's: now both print the block's."""
        self.refresh()
        view = tokenstranica.app_view(A)
        self.assertIsNone(view["nw"])
        hi = view["hi"]
        self.assertTrue(hi and hi.get("n"))
        html = self.app(A)
        lab = tokenstranica.L["hr"]["hold_kind"][hi["kind"]]
        market = html[html.index("Tržište"):html.index("Tko ga je zvao")]
        self.assertIn(f"<span>{lab}</span>", market)
        from ui import redak as R
        self.assertIn(f"<b>{R.num(hi['n'])}</b>", market)
        if hi["n"] != 1000:
            self.assertNotIn("<b>1.000</b>", market)


# ---------- words ----------------------------------------------------------------------------------------------------

class Words(Base):
    FULL = {"h24": {"kupilo": 2, "prodalo": 1}, "d7": {"kupilo": 5, "prodalo": 2, "od_ts": NOW - 7 * D, "puni": True},
            "dugo": {"novcanika": 9, "od_ts": NOW - 14 * D, "puni": False},
            "tok": {"kolicina": 1.2e6, "usd": 14800.0, "od_ts": NOW - 7 * D, "puni": True, "novcanika": 4},
            "dno": {"kupnji": 3, "novcanika": 2, "od_ts": NOW - 14 * D, "puni": False},
            "burze": {"slanja": 2, "posiljatelja": 1, "burze": ["Binance"], "zadnje_ts": NOW - 2 * D,
                      "od_ts": NOW - 7 * D, "puni": True}, "kraj": NOW}

    def test_block_words_and_no_thresholds(self):
        params = [k for k in potoken.CFG] + ["1/3", "trećin", "third", "33", "%", "prag", "threshold", "dno_dio",
                                             "px_max", "minimum", "najmanje"]
        for app in (False, True):
            for lang in ("en", "hr"):
                b = visible(tokenstranica.novcanici_html(A, lang, app=app, sym="MIDA", data=self.FULL))
                self.assertIsNone(FORBIDDEN.search(b), b)
                for p in params:
                    self.assertNotIn(p, b, (lang, app, p))
        self.assertIn("Wallets we track", tokenstranica.novcanici_html(A, "en", data=self.FULL))
        self.assertIn("Novčanici koje pratimo", tokenstranica.novcanici_html(A, "hr", data=self.FULL))

    def test_wallet_list_words(self):
        """The parts of /wallets this package owns (ui/pages: hero, count line, tabs, rows, sort menu, foot, hint,
        the table's marks and legend); the ranking table itself (ui/rangtable) is on the handover list."""
        from ui import pages
        from tests import test_novcanici_offline as NO
        t = NO.ListPage("test_hero_rows_and_columns")
        t.setUp()
        try:
            _, html = t.render({})
            self.assertIn("Rani na tokenima koji su kasnije rasli</a>", html)
            own = html[:html.index("data-rt")]                                  # hero, count line, tabs, search
            self.assertIsNone(FORBIDDEN.search(visible(own)), visible(own))
            self.assertIn("Na vrhu liste", own)
            self.assertIn("u plusu i na novijim tradeovima", own)
            for qs in ({"v": "svi"}, {"v": "svi", "s": "dokaz"}):
                _, html = t.render(qs)
                self.assertIsNone(FORBIDDEN.search(visible(html)), (qs, FORBIDDEN.search(visible(html))))
            self.assertIn("u plusu i na novijima", visible(html))
            self.assertIsNone(FORBIDDEN.search(" ".join(lab for _k, a, b in pages.SORTS for lab in (a, b))))
            self.assertIsNone(FORBIDDEN.search(" ".join(h for h, _ in pages.MARK_HEAD)))
            self.assertIsNone(FORBIDDEN.search(visible(pages._wallets_hint())))
            with mock.patch("ui.data.wallets", return_value=t.ws), \
                    mock.patch.object(pages, "autopilot_marks", return_value=t.marks):
                _, tbl = pages._wallets_table({})
            # the table's own words: its column heads and legend (a row's "why" comes from ui/explain: handover)
            heads = " ".join(re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S))
            legend = re.search(r'<p class=mut style="font-size:13px">.*?</p>', tbl, re.S).group(0)
            self.assertIn("U plusu i na novijima", visible(heads + legend))
            self.assertIsNone(FORBIDDEN.search(visible(heads + " " + legend)), visible(heads + " " + legend))
        finally:
            t.tearDown()

    def test_wallet_card_sentences(self):
        from ui import novkartice
        txt = novkartice._wallet_sentence({"scored": 1, "closed": 12, "win_rate": 0.6, "realized": 1.2, "proven": 1})
        self.assertIn("u plusu i na starijim i na novijim danima", txt)
        self.assertIsNone(FORBIDDEN.search(txt))
        self.assertIsNone(FORBIDDEN.search(novkartice._summary_line({})))

    def test_app_strings_have_english(self):
        from ui import pages
        snippets = [f"<p>{lab}</p>" for _k, a, b in pages.SORTS[:2] for lab in (a, b)] + [
            "<p>Trenutno nema novčanika na ovoj listi: nijedan nema dovoljno zatvorenih tradeova u 30 dana. Rang se "
            "računa iz ocjena novčanika.</p>", "<p>12 ocijenjenih · 3 u plusu i na novijima</p>"]
        snippets += [f"<p>{h}</p>" for h, _ in pages.MARK_HEAD[:1]]
        snippets += ["<p>Novčanici koje pratimo</p>", "<p>Rani na tokenima koji su kasnije rasli</p>",
                     "<p>Na vrhu liste</p>", "<p>u plusu i na novijima</p>", "<p>Novije u plusu</p>",
                     "<p>Nijedan novčanik iz registra nije zabilježen na ovom tokenu.</p>",
                     "<p>Još nisu na listi (premalo zatvorenih) · 4</p>"]
        for s in snippets:
            missing, _ = RT.walk_en(s)
            self.assertEqual(missing, [], s)
        # the hint: only its first words changed; its other sentences are the ones the app had (not in this package)
        missing, _ = RT.walk_en(str(pages._wallets_hint()))
        self.assertTrue(missing)                                               # (the old sentences: the app's cache)
        self.assertFalse([k for k in missing if "novijima:" in k or "plusu i na" in k.lower()], missing)


if __name__ == "__main__":
    unittest.main()
