"""What accounts on X write about liquidations (28.12., likvidacije/). Offline; every sentence, account and price here is made up.

  citaj     amounts and levels of one post; everything that must be refused (a day told again, a forecast, a denial, a decimal comma ...)
  slozi     one figure a day: the day its hours cover most, firm, one account, contradiction, "at least", what nobody confirms; the price ladder
  tvrdnje   does the price come to the named levels: nothing from the future, a week is one throw, a restless week is no finding
  podaci    the seed beside the database, each fact once; an empty database
  posao     when a pass is due, what it asks and pays, that a failure changes nothing
"""
import datetime as dt
import json
import math
import os
import random
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from likvidacije import citaj as C, podaci as P, posao as J, slozi as S, tvrdnje as V  # noqa: E402
from market import cijene as MC, store as MS  # noqa: E402

H, D = 3600, 86400
NOW = 1798459200            # 28 December 2026, 13:00 in Zagreb


def izn(t):
    """{(millions, side, hours, coin)} of a text."""
    return {(round(x["usd"] / 1e6, 2), x["strana"], round(x["prozor"], 2), x["coin"]) for x in C.citaj(t)["iznosi"]}


def raz(t):
    return {(x["coin"], x["od"], x["do"], x["strana"], x["burza"]) for x in C.citaj(t)["razine"]}


class Iznosi(unittest.TestCase):
    def test_one_sentence(self):
        for t, w in (
                ("Ouch: $61,000,000 of crypto longs were liquidated within 45 minutes tonight.", {(61, "rast", .75, "sve")}),
                ("Quick squeeze at lunch. $73 million in shorts liquidated in one hour!", {(73, "pad", 1, "sve")}),
                ("Traders had $1.27B liquidated across all of crypto in 24 hours", {(1270, "ukupno", 24, "sve")}),
                ("$88M LONGS LIQUIDATED, 24H", {(88, "rast", 24, "sve")}),
                ("Up 3.1% since breakfast, BTC keeps climbing, liquidating $94 million in shorts over 6 hours.", {(94, "pad", 6, "sve")}),
                ("Crypto liquidations crossed $640 million over the past day", {(640, "ukupno", 24, "sve")}),
                ("$212 million of Bitcoin longs liquidated within 24 hours", {(212, "rast", 24, "BTC")}),
                ("24-hour liquidations by side: $71.4M longs, $33.2M shorts", {(71.4, "rast", 24, "sve"), (33.2, "pad", 24, "sve")}),
                ("Shorts were about $58M of the $97M liquidated in 24h", {(58, "pad", 24, "sve"), (97, "ukupno", 24, "sve")}),
                ("Some $310M got liquidated in 24h, $190M of it longs", {(310, "ukupno", 24, "sve"), (190, "rast", 24, "sve")}),
                ("Bears paid: $75M+ of shorts just got liquidated in ~20 minutes", {(75, "pad", .33, "sve")}),
                ("$45 million of bearish crypto bets were liquidated within 4 hours", {(45, "pad", 4, "sve")})):
            self.assertEqual(izn(t), w, t)

    def test_the_fixed_sentence_of_the_common_tool(self):
        """N traders, total M: its period is 24 hours, unless its own sentence names another one."""
        self.assertEqual(izn("Ouch.\n\n81,402 traders liquidated. Total liquidations were $233.18M."), {(233.18, "ukupno", 24, "sve")})
        self.assertEqual(izn("In the past 24 hours, 81,402 traders were liquidated, total liquidations: $233.18 million. The largest one, on Binance, was valued at $9.9M."),
                         {(233.18, "ukupno", 24, "sve")})
        for t in ("In the past 12 hours, 81,402 traders liquidated. Total liquidations were $233.18M.", "Over the past 7 days, 981,402 traders liquidated. Total liquidations were $6.1B.",
                  "This week: 981,402 traders liquidated. Total liquidations were $6.1B.", "In 2031 so far 9,981,402 traders liquidated. Total liquidations were $16B."):
            self.assertEqual(izn(t), set(), t)

    def test_lines_under_a_heading_and_sides_behind_a_total(self):
        self.assertEqual(izn("Last 12 hours:\n\n1. BTC went up 6%.\n2. The crypto market gained $50 Billion.\n3. $144 Million in shorts liquidated."), {(144, "pad", 12, "sve")})
        self.assertEqual(izn("$402,000,000 of crypto bets liquidated within 12 hours.\n\nLongs: $310 million\nShorts: $92 million"),
                         {(402, "ukupno", 12, "sve"), (310, "rast", 12, "sve"), (92, "pad", 12, "sve")})
        self.assertEqual(izn("Crypto liquidations, 24h to 07:10 UTC:\nLongs: $61.0M\nShorts: $22.5M\nTotal: $83.5M"), {(61, "rast", 24, "sve"), (22.5, "pad", 24, "sve"), (83.5, "ukupno", 24, "sve")})
        # the sides must add up to the total, and a new event in the next sentence has no period of its own
        self.assertEqual(izn("$100 million liquidated within 24 hours.\nLongs: $310 million"), {(100, "ukupno", 24, "sve")})
        self.assertEqual(izn("BTC jumped, liquidating $90 million shorts in 2 hours! Then it dumped and liquidated $80 million longs."), {(90, "pad", 2, "sve")})

    def test_a_total_beside_the_two_sides_is_nobody_s(self):
        """28.12.: "$440M in total" behind "$130M in shorts," was given to the shorts, "longs and shorts lost $515M" to the shorts alone: a bar of the wrong side."""
        sve = {(310, "rast", 24, "sve"), (130, "pad", 24, "sve"), (440, "ukupno", 24, "sve")}
        for t in ("$310M in longs and $130M in shorts, $440M in total, were liquidated in the past 24 hours.", "$310M came from longs and $130M from shorts: $440M liquidated in the past 24 hours.",
                  "$440M liquidated in 24 hours: $130M in shorts, $310M in longs.", "$310M longs, $130M shorts, $440M total liquidated in 24 hours"):
            self.assertEqual(izn(t), sve, t)
        for t in ("Longs and shorts lost $515M in liquidations in the past 24 hours.", "$515M in longs and shorts liquidated in the past 24 hours.", "Shorts & longs: $515M liquidated in 24 hours.",
                  "Long and short liquidations hit $515M in 24 hours.", "Bulls and bears lost $515M in liquidations in the past 24 hours."):
            self.assertEqual(izn(t), {(515, "ukupno", 24, "sve")}, t)
        for t in ("Longs and shorts lost $95M and $420M respectively in the past 24 hours of liquidations.", "Long/short liquidations in 24h: $420M / $95M"):      # nobody says which is whose
            self.assertEqual(izn(t), set(), t)
        dvije = {(420, "rast", 24, "sve"), (95, "pad", 24, "sve")}
        for t in ("$420M in longs and shorts lost $95M, all liquidated in 24 hours.", "$420M longs / $95M shorts liquidated in 24 hours", "Longs $420M / Shorts $95M liquidated in 24 hours"):
            self.assertEqual(izn(t), dvije, t)

    def test_bulls_and_bears_are_the_two_sides(self):
        """Not known as sides, their amounts were taken for the total of all."""
        dvije = {(420, "rast", 24, "sve"), (95, "pad", 24, "sve")}
        for t in ("Bulls lost $420M and bears lost $95M in the last 24 hours of liquidations.", "$420M in bulls and $95M in bears liquidated in the past 24 hours.", "24h liquidations:\nBulls: $420M\nBears: $95M",
                  "$420M in crypto bullish bets and $95M in crypto bearish bets liquidated in the past 24 hours", "Ouch. $420M in longs and $95M in shorts gone in 24 hours. Liquidations everywhere."):
            self.assertEqual(izn(t), dvije, t)
        for t in ("A bad day for bulls, $612M liquidated in 24 hours.", "BULLS GOT DESTROYED. $612M LIQUIDATED IN 24H."):                                       # said to them, not of their bets alone
            self.assertEqual(izn(t), {(612, "ukupno", 24, "sve")}, t)

    def test_two_periods_or_two_coins_in_one_sentence(self):
        self.assertEqual(izn("Down $900 within 20 minutes, and $140 million of levered longs were liquidated in under one hour."), {(140, "rast", 1, "sve")})
        self.assertEqual(izn("$500M is liquidated across crypto in 24 hours, $210M of it in $BTC longs"), {(500, "ukupno", 24, "sve"), (210, "rast", 24, "BTC")})
        self.assertEqual(izn("Total crypto liquidations reached $300 million over 24 hours, while Bitcoin liquidations totaled $120 million."),
                         {(300, "ukupno", 24, "sve"), (120, "ukupno", 24, "BTC")})

    def odbijeno(self, *tt):
        for t in tt:
            self.assertEqual(izn(t), set(), t)

    def test_what_is_refused(self):
        self.odbijeno("$95M LEVERAGED SHORTS LIQUIDATED",                                             # no period
                      "A bloody morning: $1.4 Billion of longs liquidated today.", "The market saw $9B liquidated this week.", "Q4 long liquidations hit $11 billion.",
                      "According to the 24h liquidation map, $700M of shorts sit above the price.", "Between $220m and $280m of bets were liquidated in 24 hours",
                      "A whale opened a $60 Million BTC short 2 hours ago. He gets liquidated at $71,000.", "0xab12 was liquidated 5 times within 8 hours, $12M gone.",
                      "$MEOW is flying! $9 Million shorts liquidated in 20 minutes.", "Bears in this stock had $188M of shorts liquidated in 24 hours",
                      "Another 250M new dollars issued in 24 hours. Liquidity is back.", "A $200M loan of theirs meets its collateral liquidation within 24 hours.",
                      "Crypto shorts for $250,000,000,000 liquidated in 24 hours!", "a poor $472 of longs liquidated in 24 hours!", "$110 Billion wiped off crypto within 24 hours.",
                      "The largest single liquidation of the last 24 hours was a $42M position.", "$300M liquidated in the past day and a half.")

    def test_a_decimal_comma_is_not_read_as_thousands(self):
        self.odbijeno("$1,2 billion of crypto bets liquidated in 24 hours.", "$250,5M of crypto longs liquidated in 24 hours.", "$1,23,456,789 of crypto longs liquidated in 24 hours.",
                      "$250.000.000 of longs liquidated in 24 hours.")
        self.assertEqual(izn("$1,250,000,000, that is what crypto had liquidated in 24 hours"), {(1250, "ukupno", 24, "sve")})
        self.assertEqual(izn("$1.25 billion of crypto bets liquidated in 24 hours, $900M of it longs"), {(1250, "ukupno", 24, "sve"), (900, "rast", 24, "sve")})

    def test_a_day_told_again_is_not_today(self):
        self.odbijeno("In 24 hours over $19 billion was liquidated on October 10.", "$900M liquidated in one hour, and that was last Sunday.",
                      "October 10, 2025: $19B liquidated within 24 hours.", "Dec 5: $4.2B liquidated in 24 hours. Dec 9: $2.1B liquidated in 24 hours.",
                      "LOOKING BACK, 2026 IN REVIEW. The market had $4.2 billion liquidated in 24 hours.", "ONE YEAR AGO TODAY: $1.6 billion of crypto bets liquidated in 24 hours.",
                      "Three weeks ago crypto had $4.2 billion liquidated in 24 hours. Now it is back above $49,000.", "Three weeks after $4.2B of crypto bets were liquidated in 24 hours, calm.",
                      "Since the crash that liquidated $4.2 billion in 24 hours, Bitcoin is up 20%.", "Never forget: $19,000,000,000 liquidated in 24 hours.",
                      "Remember when $3.8 billion of crypto bets were liquidated in 24 hours?", "Last time $2B of crypto longs were liquidated in 24 hours, BTC doubled.",
                      "In December alone crypto saw $4 billion liquidated in 24 hours.", "On 10/10 crypto had $19B liquidated in 24 hours.",
                      "During the FTX collapse $1.5B of crypto longs were liquidated in 24 hours.",
                      "3,800,000,000 DOLLARS.\nGONE IN 24 HOURS.\nThe December crash was a nasty one.\nMore than $3.8 BILLION of crypto bets were liquidated.")
        # a date beside a clock time is the end of the 24 hours; a comparison with a year ago says nothing against today's number
        self.assertEqual(izn("What the 24h to 05:10 UTC on 3 May brought: $120M of longs liquidated, $40M of shorts."), {(120, "rast", 24, "sve"), (40, "pad", 24, "sve")})
        self.assertEqual(izn("Bitcoin at its lowest since March 2020, $950M of crypto longs liquidated in 24 hours."), {(950, "rast", 24, "sve")})

    def test_a_forecast_and_a_denial_are_no_amount(self):
        self.odbijeno("$8,000,000,000 of shorts will be liquidated once Bitcoin is back at $90,000.", "Up to $500M could get liquidated in the next 24 hours.",
                      "$900M of longs liquidated in the next 24 hours. Mark my words.", "Expect $900M of crypto longs liquidated in 24 hours.",
                      "$900M of crypto longs get liquidated within 24 hours once we lose $45K.", "The odds of $900M of crypto longs liquidated in 24 hours rise to 60%.",
                      "It is not true that $900M of crypto longs were liquidated in 24 hours.", "FAKE: $900M of crypto longs liquidated in 24 hours.",
                      "There wasn't $900M of longs liquidated in 24 hours.", "No $500 million of longs was liquidated in 24 hours.")
        self.assertEqual(izn("I can't say who sold. 24h liquidations are at $320.5M."), {(320.5, "ukupno", 24, "sve")})          # a "not" about something else

    def test_one_trader_one_exchange_another_coin(self):
        self.odbijeno("One trader lost $25M of longs, liquidated within 24 hours.", "Some Mr. Big got liquidated for $100 million in 24 hours.",
                      "This insider had $40M of longs liquidated within 24 hours.", "Binance: $400M of crypto longs liquidated in 24 hours.",
                      "$400M of crypto longs liquidated on Coinbase in 24 hours.", "Lighter saw $400M of crypto longs liquidated in 24 hours.",
                      "Bitcoin is flat. $45M in XRP longs liquidated in 24 hours.", "$45M in altcoin longs liquidated in 24 hours, Bitcoin sleeps.",
                      "Bitcoin holds while $450M in gold longs are liquidated in 24 hours.", "$450M in S&P 500 longs liquidated in 24 hours, crypto is calm.")

    def test_a_cut_text_and_a_strange_one(self):
        dug = "Everything is falling. " * 12
        self.assertEqual(izn(dug + "And $140,000,000 of leveraged bets liquidated within 30"), set())
        for t in (None, "", "🚨" * 50, "$" * 400, "long " * 3000, "$48,000 " * 1500 + "liquidated", "$500M " + "word " * 4000 + "longs", "largest " * 2000 + "since"):
            t0 = time.monotonic()
            self.assertEqual(C.citaj(t), {"iznosi": [], "razine": []})
            self.assertLess(time.monotonic() - t0, 1)


class Razine(unittest.TestCase):
    def test_side_and_price(self):
        for t, w in (
                ("$BTC\nLongs liquidated at 33K\nShorts at 38.5K", {("BTC", 33000, 33000, "rast", None), ("BTC", 38500, 38500, "pad", None)}),
                ("Bitcoin has both sides loaded. The largest group of longs is liquidated around $37,100, the largest group of shorts around $40,300. Price now: $38,900.",
                 {("BTC", 37100, 37100, "rast", None), ("BTC", 40300, 40300, "pad", None)}),
                ("A squeeze for bears: $3 Billion of shorts will get liquidated when $ETH pumps to $2,150.", {("ETH", 2150, 2150, "pad", None)}),
                ("High leverage longs will be liquidated once #Bitcoin taps $36.2K", {("BTC", 36200, 36200, "rast", None)}),
                ("Hyperliquid liquidation heatmap, BTC around $34.4K:\nLong Liquidations: $32,100\nShort Liquidations: $36,300",
                 {("BTC", 32100, 32100, "rast", "Hyperliquid"), ("BTC", 36300, 36300, "pad", "Hyperliquid")}),
                ("Two $BTC short liquidation clusters at $75,770 and $74,630.", {("BTC", 75770, 75770, "pad", None), ("BTC", 74630, 74630, "pad", None)})):
            self.assertEqual(raz(t), w, t)

    def test_a_place_on_the_map(self):
        self.assertEqual(raz("$BTC fell, liquidating $60M in 24 hours. The heatmap now: $36,300 - $36,500 right below, $4M of liquidity. And $37,350 - $37,500 above is another cluster."),
                         {("BTC", 36300, 36500, "rast", None), ("BTC", 37350, 37500, "pad", None)})
        self.assertEqual(raz("$BTC liquidation heatmap\nAbove:\n→ $41,000: $6M\nBelow:\n→ $38,000: $16M\n→ $36,000: $14M"),
                         {("BTC", 41000, 41000, "pad", None), ("BTC", 38000, 38000, "rast", None), ("BTC", 36000, 36000, "rast", None)})
        # neither side nor place: left open, the price of that minute tells
        self.assertEqual(raz("Bitcoin | A pile of liquidations at $39.2K, hunters will come within 24h."), {("BTC", 39200, 39200, None, None)})

    def test_what_is_refused(self):
        for t in ("Sellers of Bitcoin at 40K will likely be liquidated soon.",                         # the entry, not the level
                  "A whale opened a BTC long. Liquidation Price: $31,970", "The company's Bitcoin loan faces liquidation at $39,200.",
                  "Even a crash of BTC to $10,000 would not get this Bitcoin holder liquidated.", "$BTC liquidation heatmap: liquidity sits above between $37,000 - $42,000 above.",
                  "Solana liquidations are stacked at $61.", "Thin liquidity between $35,000 and $36,000, few BTC liquidations.",
                  "BTC levels: $40,000 above is the line to reclaim; $30,800 below is the low.",
                  "$BTC whale orders got liquidated. Sell orders sit at $35,000 above.", "BTC went from $32,400 to $35,800 and shorts were liquidated.",
                  # the post itself says the price is already beyond the level
                  "$BTC liquidation heatmap, trading around $37,780. Lower liquidity: $38,000–$38,100",
                  # denied, gone, over, or somebody's own
                  "BTC: no liquidations at $35K, the map is empty there.", "$BTC liquidation levels at $34.5K have been cleared.", "Not a single BTC long will be liquidated at 35K.",
                  "$BTC longs liquidated at 35,000 in the last hour.", "My $BTC long liquidated at $35K. Pain.",
                  # one group of traders is not the market
                  "Traders on a losing streak are long Bitcoin on Hyperliquid.\nMost longs get liquidated at $35,600."):
            self.assertEqual(raz(t), set(), t)

    def test_the_exchange_only_where_the_post_says_the_bets_are_there(self):
        self.assertEqual({x[4] for x in raz("$BTC longs liquidated at 33K. CZ of Binance is rich.")}, {None})
        self.assertEqual({x[4] for x in raz("BTC shorts liquidated at $41K, on Binance, OKX and Bybit alike")}, {None})


def f(racun, sati, usd=None, strana="ukupno", prozor=24, id=None, coin="sve", odgovor=0, od=None, do=None, burza=None):
    """One fact, `sati` hours before NOW."""
    ts = int(NOW - sati * H)
    return {"id": id or f"{racun}{sati}{prozor}", "racun": racun, "ts": ts, "vrsta": "iznos" if usd else "razina", "usd": usd and usd * 1e6, "strana": strana, "prozor": prozor if usd else None,
            "coin": coin, "od": od, "do": do or od, "burza": burza, "odgovor": odgovor}


def g(racun, kada, usd, strana="ukupno", prozor=24, id=None, **vise):
    """One amount posted in December at Zagreb's time: g("a", "27. 23:30", 300)."""
    d, h = kada.split(". ")
    ts = dt.datetime.fromisoformat(f"2026-12-{int(d):02d}T{h:0>5}").replace(tzinfo=S.ZG).timestamp()
    return dict(f(racun, 0, usd, strana, prozor, id=id or f"{racun}{kada}{prozor}{strana}", **vise), ts=int(ts))


class Dani(unittest.TestCase):
    def dan(self, *cc, d="27"):
        """The figure of 27 December (or another day): what was written from its noon to the noon after speaks of it."""
        return next(x for x in S.dani(list(cc), NOW) if x["dan"] == f"2026-12-{d}")

    def test_a_figure_belongs_to_the_day_its_hours_cover_most(self):
        """What is written at 8 in the morning about the last 24 hours speaks of yesterday (review of 28 Dec: 9 of 25 bars stood on the wrong day)."""
        dd = {x["dan"][-2:]: x["usd"] for x in S.dani([g("a", "26. 8:15", 300), g("a", "26. 14:00", 400)], NOW)}
        self.assertEqual((dd["25"], dd["26"], dd["27"]), (300e6, 400e6, None))
        dd = {x["dan"][-2:]: x["usd"] for x in S.dani([g("a", "25. 1:00", 90, prozor=4), g("a", "25. 3:00", 80, prozor=4)], NOW)}
        self.assertEqual((dd["24"], dd["25"]), (90e6, 80e6))                                  # a short window too: by its middle
        x = self.dan(g("a", "28. 0:00", 300))["izvor"]
        self.assertEqual((x["dan"], x["pokriva"]), ("2026-12-27", 1))
        self.assertAlmostEqual(self.dan(g("a", "28. 8:00", 300))["izvor"]["pokriva"], 2 / 3)
        ts = dt.datetime(2026, 12, 11, 11, 30, tzinfo=dt.timezone.utc).timestamp()             # 12:30 in Zagreb: the day begins and ends there, not in UTC
        self.assertEqual([x["dan"] for x in S.dani([dict(g("a", "1. 1:00", 300), ts=int(ts))], NOW) if x["usd"]], ["2026-12-11"])

    def test_the_best_covering_figure_is_taken_not_the_largest(self):
        d = self.dan(g("a", "27. 13:00", 700), g("b", "28. 1:20", 260))
        self.assertEqual((d["usd"], d["jedan"], d["ne_slazu"]), (260e6, True, False))
        # nearly the same hours: the larger one, so a crash late in the evening is not missed
        d = self.dan(g("a", "27. 21:33", 258), g("a", "28. 3:31", 632), g("a", "28. 7:30", 727))
        self.assertEqual(d["usd"], 632e6)
        # a total before one side; one side only when it covers the day at least as well and is larger than the total
        self.assertEqual(self.dan(g("a", "27. 23:00", 200, "rast"), g("b", "27. 18:00", 300))["usd"], 300e6)
        d = self.dan(g("a", "27. 23:00", 600, "pad"), g("b", "27. 16:00", 400))
        self.assertEqual((d["usd"], d["samo"]), (600e6, "pad"))

    def test_two_accounts_make_a_day_firm(self):
        d = self.dan(g("a", "28. 2:00", 300), g("b", "28. 2:30", 420), g("c", "28. 1:00", 900, prozor=1, coin="BTC"))
        self.assertEqual((d["usd"], d["cvrst"], d["jedan"], d["ne_slazu"], d["racuna"]), (420e6, True, False, False, 2))
        self.assertEqual((d["rast"], d["pad"], d["nije"]), (0, 0, 420e6))

    def test_one_account_and_a_day_without_a_post(self):
        dd = S.dani([g("a", "26. 23:00", 300)], NOW)
        self.assertEqual(len(dd), 30)
        self.assertEqual((dd[-3]["usd"], dd[-3]["cvrst"], dd[-3]["jedan"]), (300e6, False, True))
        self.assertIsNone(dd[-2]["usd"])                       # never 0
        self.assertEqual((dd[-2]["objave"], dd[-2]["popis"], dd[-1]["traje"], dd[-2]["traje"]), ([], [], True, False))

    def test_a_day_nobody_read_is_not_a_day_without_a_post(self):
        def ts(d, h):
            return dt.datetime(2026, 12, d, h, tzinfo=S.ZG).timestamp()
        # read on 8 December in the morning, then again from the 20th on: what is written of a day comes in the night after it
        dd = {x["dan"][-2:]: x["citan"] for x in S.dani([g("a", "13. 13:00", 200)], NOW, citano=[(ts(1, 0), ts(8, 8)), (ts(20, 0), ts(28, 8))]) if x["dan"] > "2026-12"}
        self.assertEqual([k for k, v in dd.items() if not v], ["08", "09", "10", "11", "12", "14", "15", "16", "17", "18", "19", "28"])      # a post is a post (13)
        self.assertFalse(S.dani([], NOW, citano=[(ts(1, 0), NOW)])[0]["citan"])                  # before the history begins

    def test_the_same_account_twice_is_one_voice(self):
        self.assertTrue(self.dan(g("a", "28. 2:00", 300), g("A", "28. 5:00", 310))["jedan"])
        x, y = g("prvi", "28. 2:00", 300), g("prepisivac", "28. 5:00", 300)
        x["glas"] = y["glas"] = "prvi"
        d = self.dan(x, y)
        self.assertEqual((d["jedan"], d["racuna"], len(d["popis"])), (True, 1, 2))

    def test_answers_count_only_without_an_own_post(self):
        self.assertEqual(self.dan(g("a", "28. 2:00", 300), g("a", "28. 1:00", 400, odgovor=1))["usd"], 300e6)
        self.assertEqual(self.dan(g("a", "28. 1:00", 400, odgovor=1))["usd"], 400e6)
        # its own post names one side only, the answer both: the answer says more
        d = self.dan(g("a", "28. 7:48", 94, "rast"), g("a", "28. 7:48", 93, "rast", id="odg", odgovor=1), g("a", "28. 7:48", 40, "pad", id="odg", odgovor=1))
        self.assertEqual((d["usd"], d["rast"], d["pad"]), (133e6, 93e6, 40e6))

    def test_shorter_windows_of_others_can_stand_behind_a_figure(self):
        x = g("a", "28. 2:00", 300)
        self.assertTrue(self.dan(x, g("b", "27. 22:00", 200, prozor=4))["cvrst"])
        self.assertFalse(self.dan(x, g("b", "27. 22:00", 100, prozor=4))["cvrst"])
        self.assertFalse(self.dan(x, g("a", "27. 22:00", 290, prozor=12))["cvrst"])                 # its own do not
        self.assertFalse(self.dan(x, g("b", "27. 22:00", 200, prozor=4), g("b", "27. 14:00", 700))["cvrst"])      # nor of one that gives another 24-hour figure
        oba = [g("a", "28. 2:00", u, st, id="1") for u, st in ((235, "rast"), (488, "pad"))]        # like with like: the 418 are most of the 488
        self.assertTrue(self.dan(*oba, g("b", "27. 23:30", 418, "pad", 4))["cvrst"])

    def test_contradicting_figures(self):
        d = self.dan(g("a", "28. 2:00", 1300), g("b", "28. 2:20", 400), g("c", "28. 2:40", 800))
        self.assertEqual((d["usd"], d["ne_slazu"], d["cvrst"]), (800e6, True, False))
        self.assertEqual(self.dan(g("a", "28. 2:00", 900), g("b", "28. 2:20", 400))["usd"], 400e6)
        d = self.dan(g("a", "28. 2:00", 1200), g("b", "28. 2:20", 400), g("c", "28. 2:40", 420))        # two agree against one
        self.assertEqual((d["usd"], d["ne_slazu"], d["cvrst"]), (420e6, True, True))
        self.assertEqual(len(d["popis"]), 3)                                                    # the tapped day shows them all

    def test_one_side_does_not_contradict_the_total(self):
        d = self.dan(g("a", "28. 2:00", 500), g("b", "28. 2:30", 250, "rast"), g("c", "28. 1:00", 215, "rast"))
        self.assertEqual((d["usd"], d["ne_slazu"], d["jedan"], d["cvrst"]), (500e6, False, True, False))
        self.assertEqual((d["rast"], d["pad"], d["nije"]), (250e6, 0, 250e6))
        d = self.dan(g("a", "28. 1:00", 500, "pad"), g("b", "28. 2:00", 200))                      # a side above the total does
        self.assertEqual((d["usd"], d["ne_slazu"]), (200e6, True))
        a, b = (g("a", "28. 2:00", u, st, id="1") for u, st in ((900, "ukupno"), (800, "rast")))
        self.assertTrue(self.dan(a, b, g("b", "28. 2:20", 300, "rast"))["ne_slazu"])                # the same side told in two ways too

    def test_twenty_four_hours_roll_on(self):
        """A crash late in the evening: the 200 of the afternoon are no contradiction of the 900 after midnight, only one account has them so far."""
        d = self.dan(g("a", "27. 20:00", 200), g("b", "27. 21:00", 210), g("c", "28. 1:30", 590))
        self.assertEqual((d["usd"], d["jedan"], d["ne_slazu"]), (590e6, True, False))
        # the other side that is worked out from a total is nobody's claim: it can confirm, not contradict
        a, b = (g("a", "28. 2:00", u, st, id="1") for u, st in ((500, "ukupno"), (374, "pad")))
        d = self.dan(a, b, g("b", "28. 2:30", 250, "rast"))
        self.assertEqual((d["usd"], d["jedan"], d["ne_slazu"], round(d["rast"] / 1e6), round(d["pad"] / 1e6)), (500e6, True, False, 126, 374))
        self.assertTrue(self.dan(a, b, g("b", "28. 2:30", 120, "rast"))["cvrst"])

    def test_short_windows_say_at_least(self):
        d = self.dan(g("a", "27. 20:00", 200, "pad", 4), g("b", "27. 15:00", 90, "pad", 1))
        self.assertEqual((d["usd"], d["barem"], d["prozor"], d["pad"], d["jedan"]), (200e6, True, 4, 200e6, True))
        # the evening was larger than the 24 hours of the afternoon
        d = self.dan(g("a", "27. 16:00", 150), g("b", "27. 23:30", 600, "pad", 4), g("c", "27. 23:40", 560, "ukupno", 4))
        self.assertEqual((d["usd"], d["barem"], d["cvrst"], d["samo"], d["izvor"]["racun"]), (600e6, True, True, "pad", "b"))

    def test_more_in_a_few_hours_than_in_the_24_around_them(self):
        """One of the two is wrong: the one that stands alone is left out and named."""
        d = self.dan(g("a", "28. 2:39", 230), g("b", "27. 16:30", 391, "pad", 3))
        self.assertEqual((d["usd"], d["barem"], d["jedan"], list(d["izostavljeno"].values())), (230e6, False, True, ["proturjeci"]))
        self.assertEqual([x["racun"] for x in d["popis"]], ["a", "b"])
        d = self.dan(g("a", "28. 2:39", 230), g("b", "27. 16:30", 391, "pad", 3), g("c", "27. 16:40", 380, "pad", 3))       # two against one
        self.assertEqual((d["usd"], d["barem"], d["cvrst"], [x["racun"] for x in d["popis"] if S.kljuc(x) in d["izostavljeno"]]), (391e6, True, True, ["a"]))
        # a third account has the 24 hours that hold them: the wrong figure goes and the choice begins again, the day is not left with "at least"
        d = self.dan(g("a", "28. 1:12", 97), g("b", "27. 21:48", 461, prozor=.5), g("c", "28. 0:28", 1100))
        self.assertEqual((d["usd"], d["barem"], d["jedan"], [x["racun"] for x in d["popis"] if S.kljuc(x) in d["izostavljeno"]]), (1100e6, False, True, ["a"]))

    def test_a_few_hours_that_nearly_fit_the_24_or_name_another_side(self):
        d = self.dan(g("a", "27. 23:45", 410), g("b", "27. 14:42", 483, "pad", 1))                 # nearly the same: they agree, the larger is the least the day had
        self.assertEqual((d["usd"], d["barem"], d["cvrst"], d["izostavljeno"]), (483e6, True, True, {}))
        oba = [g("b", "27. 22:48", u, st, .5, id="1") for u, st in ((151, "ukupno"), (91, "rast"))]
        d = self.dan(g("a", "28. 3:17", 92, "pad"), *oba)                                          # 60 of them on a fall, as a says; the rest is the other side
        self.assertEqual((d["usd"], d["barem"], d["izostavljeno"]), (151e6, True, {}))

    def test_a_short_window_the_others_contradict_is_left_out(self):
        d = self.dan(g("a", "27. 14:42", 483, "pad", 1), g("b", "27. 13:51", 120, "pad", 1), g("c", "27. 15:02", 115, "pad", 1))
        self.assertEqual((d["usd"], list(d["izostavljeno"].values())), (120e6, ["proturjeci"]))
        d = self.dan(g("a", "27. 14:42", 183, "pad", 1), g("b", "27. 13:51", 100, "pad", 1), g("c", "28. 1:00", 300))      # smaller than the day: no word about it
        self.assertEqual((d["usd"], d["izostavljeno"]), (300e6, {}))

    def test_what_nobody_else_comes_near_waits_for_a_second_account(self):
        """A slip of a digit or an old record told again (review of 28 Dec): one account, more than three times what anybody else says and than a usual day."""
        mir = [g(r, f"{d}. 23:00", u) for d, u in zip(range(8, 28), (300, 320, 340, 310) * 5) for r in "ab"]
        tipfeler = g("c", "10. 14:00", 5300)
        d = self.dan(*mir, tipfeler, d="10")
        self.assertEqual((d["usd"], d["cvrst"], list(d["izostavljeno"].values())), (340e6, True, ["neobicno"]))
        self.assertIn("c", [x["racun"] for x in d["popis"]])
        bez = [x for x in mir if not x["id"].startswith(("a10.", "b10."))]
        d = self.dan(*bez, tipfeler, d="10")                                                    # alone on its day: no bar, but it is listed
        self.assertEqual((d["usd"], [x["racun"] for x in d["popis"]]), (None, ["c"]))
        self.assertIsNone(S.pregled(S.dani(bez + [tipfeler], NOW))["naj"] and next((x for x in S.dani(bez + [tipfeler], NOW) if (x["usd"] or 0) > 1e9), None))
        self.assertEqual(self.dan(*bez, tipfeler, g("e", "10. 15:00", 5100), d="10")["usd"], 5300e6)         # a second account: believed
        self.assertEqual(self.dan(*bez, tipfeler, g("e", "10. 13:30", 2000, prozor=1), d="10")["usd"], 5300e6)     # or a crash others write about too
        # two different odd ones do not stand up for each other, and a short window can be odd as well
        d = self.dan(*mir, tipfeler, g("e", "11. 14:00", 19300), d="11")
        self.assertEqual((d["usd"], list(d["izostavljeno"].values())), (310e6, ["neobicno"]))
        self.assertEqual(self.dan(*mir, g("c", "10. 14:00", 5300, prozor=1), d="10")["usd"], 340e6)
        self.assertEqual(self.dan(tipfeler, d="10")["usd"], 5300e6)                                 # nothing to hold it against
        # what is usual is read from the shown month: a wild autumn does not let a slip of today pass
        jesen = [dict(x, id=x["id"] + "j", ts=x["ts"] - 60 * D, usd=9e9) for x in mir] * 3
        self.assertIsNone(self.dan(*bez, *jesen, tipfeler, d="10")["usd"])

    def test_the_sides(self):
        d = self.dan(g("a", "28. 2:00", 500, id="1"), g("a", "28. 2:00", 300, "rast", id="1"), g("b", "28. 2:30", 520))
        self.assertEqual((d["usd"], d["rast"], d["pad"], d["nije"], d["izvor_strana"]["racun"]), (520e6, 300e6, 200e6, 20e6, "a"))      # the total and one side give the other
        d = self.dan(g("a", "28. 2:00", 300, "rast"), g("b", "28. 2:30", 280, "rast"))
        self.assertEqual((d["usd"], d["rast"], d["samo"]), (300e6, 300e6, "rast"))
        d = self.dan(g("a", "28. 2:00", 500), g("b", "27. 13:00", 450, "rast"))                    # the sides of other hours are not those of this figure
        self.assertEqual((d["rast"], d["nije"], d["izvor_strana"]), (0, 500e6, None))
        for x in S.dani([g("a", "28. 2:00", 500), g("b", "28. 3:00", 460, "rast")], NOW):
            if x["usd"]:
                self.assertAlmostEqual(x["rast"] + x["pad"] + x["nije"], x["usd"])

    def test_the_list_of_a_day_begins_with_its_figure(self):
        """The review of 28 Dec: 723 on the bar, 766 of the same account in the list. One statement an account, and it is the one the bar is made of."""
        cc = [g("a", "28. 2:33", 723), g("a", "28. 3:40", 766, odgovor=1), g("a", "28. 7:22", 696), g("b", "27. 23:31", 418, "pad", 4), g("b", "27. 23:00", 100, "pad", 1),
              g("c", "28. 2:50", 480, "pad")]
        d = self.dan(*cc)
        self.assertEqual([(x["racun"], round(x["v"] / 1e6), x["prozor"]) for x in d["popis"]], [("a", 723, 24), ("c", 480, 24), ("b", 418, 4)])
        self.assertEqual((d["izvor"], d["izvor_strana"]), (d["popis"][0], d["popis"][1]))
        self.assertEqual(len(d["objave"]), 6)
        json.dumps(d)                                                                           # plain values only

    def test_what_stands_out(self):
        cc = [g(r, f"{27 - i}. 23:00", u) for i, u in enumerate((300, 310, 320, 900, 330, 340, 350, 360, 370)) for r in "ab"]
        x = S.pregled(S.dani(cc, NOW))
        self.assertEqual((x["naj"]["usd"], x["zadnji"]["usd"], x["obican"]), (900e6, 300e6, 345e6))
        x = S.pregled(S.dani(cc + [g(r, "18. 23:00", 90, "pad") for r in "ab"], NOW))              # "at least" is no figure of a whole day
        self.assertEqual(x["obican"], 345e6)
        self.assertIsNone(S.pregled(S.dani(cc[:6], NOW))["obican"])
        self.assertEqual(S.pregled(S.dani([], NOW)), {"naj": None, "zadnji": None, "obican": None})

    def test_an_hour_of_this_morning_does_not_hide_the_last_24(self):
        jutro = dt.datetime(2026, 12, 28, 8, 15, tzinfo=S.ZG).timestamp()
        def zadnji(*cc):
            return S.pregled(S.dani(list(cc), jutro))["zadnji"]["izvor"]["id"]
        dan, sat = g("a", "28. 7:43", 745, id="dan"), g("b", "28. 2:00", 502, "rast", .3, id="sat")
        self.assertEqual(zadnji(dan, sat), "dan")
        self.assertEqual(zadnji(dan, g("b", "28. 7:50", 2000, "rast", 1, id="slom")), "slom")              # a crash of this morning is the news
        self.assertEqual(zadnji(g("a", "26. 14:00", 745, id="dan"), sat), "sat")                            # two days ago is not


def put(*tocke):
    """Hourly closes: [(hours before NOW, price)] joined by straight lines."""
    out, t = [], sorted(tocke, reverse=True)
    for (h1, p1), (h2, p2) in zip(t, t[1:]):
        out += [(int(NOW - (h1 - i) * H), p1 + (p2 - p1) * i / (h1 - h2)) for i in range(int(h1 - h2))]
    return out + [(int(NOW - t[-1][0] * H), t[-1][1])]


class Ljestvica(unittest.TestCase):
    MIR = put((200, 48000), (0, 48000))

    def test_reached_levels_fall_off(self):
        cij = put((200, 48000), (50, 48000), (40, 51000), (30, 48000), (0, 48000))
        cc = [f("a", 100, od=50000, strana="pad", coin="BTC"), f("b", 35, od=50900, strana="pad", coin="BTC"), f("c", 100, od=46000, strana="rast", coin="BTC")]
        x = S.ljestvica(cc, cij, NOW)
        # a's level was reached after its post; b wrote after that and still waits
        self.assertEqual([(z["cijena"], z["strana"], z["racuni"]) for z in x["znakovi"]], [(50900, "pad", ["b"]), (46000, "rast", ["c"])])
        self.assertEqual([(z["cijena"], z["racuni"]) for z in x["dosegnuti"]], [(50000, ["a"])])
        self.assertTrue(NOW - 45 * H < x["dosegnuti"][0]["kada"] < NOW - 40 * H)

    def test_levels_within_one_percent_are_one_mark(self):
        cc = [f("a", 20, od=51000, strana="pad", coin="BTC"), f("b", 10, od=51400, strana="pad", coin="BTC", burza="Hyperliquid"), f("a", 20, od=51100, strana="pad", coin="BTC", do=51200),
              f("c", 5, od=52000, strana="pad", coin="BTC")]
        z = S.ljestvica(cc, self.MIR, NOW)
        self.assertEqual([(x["od"], x["do"], x["racuna"], x["burza"]) for x in z["znakovi"]], [(52000, 52000, 1, None), (51000, 51400, 2, None)])
        self.assertEqual(z["racuna"], 3)                                                         # eleven marks are not eleven accounts

    def test_a_newer_map_of_an_account_replaces_its_older_one(self):
        cc = [f("a", 90, od=44700, strana="rast", coin="BTC"), f("a", 90, od=50000, strana="pad", coin="BTC", id="a90"), f("a", 20, od=47000, strana="rast", coin="BTC", id="a20"),
              f("a", 20, od=46000, strana="rast", coin="BTC", id="a20"), f("a", 60, od=39000, strana="rast", coin="BTC", burza="Hyperliquid", id="hl"), f("b", 90, od=44700, strana="rast", coin="BTC")]
        z = S.ljestvica(cc, self.MIR, NOW)["znakovi"]
        # the two levels of the newest post stay, the older 44,700 of the same account does not (b still names it); another side and another map are other things
        self.assertEqual([(x["cijena"], x["racuni"]) for x in z], [(50000, ["a"]), (47000, ["a"]), (46000, ["a"]), (44700, ["b"]), (39000, ["a"])])
        cij = put((200, 48000), (15, 48000), (10, 46900), (0, 48000))                             # its newest level was reached: the one before does not come back
        self.assertEqual([x["cijena"] for x in S.ljestvica(cc[:1] + [cc[2]], cij, NOW)["znakovi"]], [])

    def test_a_reached_price_that_is_named_again_waits(self):
        cij = put((200, 48000), (50, 48000), (40, 51000), (30, 48000), (0, 48000))
        cc = [f("a", 100, od=50000, strana="pad", coin="BTC"), f("b", 20, od=50200, strana="pad", coin="BTC"), f("c", 100, od=49000, strana="pad", coin="BTC")]
        x = S.ljestvica(cc, cij, NOW)
        self.assertEqual(([z["cijena"] for z in x["znakovi"]], [z["cijena"] for z in x["dosegnuti"]]), ([50200], [49000]))       # not "reached" and "ahead" at once
        cc = [f("a", 100, od=49000, strana="pad", coin="BTC"), f("a", 100, od=50000, strana="pad", coin="BTC", id="2"), f("a", 20, od=47000, strana="rast", coin="BTC", id="3")]
        x = S.ljestvica(cc, put((200, 46000), (50, 46000), (40, 47500), (39, 50100), (30, 48000), (0, 48000)), NOW)
        self.assertEqual({z["cijena"] for z in x["dosegnuti"]}, {50000, 49000})
        cc.append(f("a", 90, od=47000, strana="pad", coin="BTC", id="4"))                         # the same price for the other side: the page prints no side there
        x = S.ljestvica(cc, put((200, 46000), (50, 46000), (40, 47500), (30, 48000), (0, 48000)), NOW)
        self.assertEqual(([z["cijena"] for z in x["znakovi"]], x["dosegnuti"]), ([47000], []))

    def test_a_side_nobody_named_comes_from_the_price(self):
        cc = [f("a", 20, od=49000, strana=None, coin="BTC"), f("a", 20, od=47000, strana=None, coin="BTC", id="2"), f("a", 20, od=48010, strana=None, coin="BTC", id="3")]
        self.assertEqual([(z["cijena"], z["strana"]) for z in S.ljestvica(cc, self.MIR, NOW)["znakovi"]], [(49000, "pad"), (47000, "rast")])

    def test_a_level_on_the_wrong_side_of_the_price_is_no_level(self):
        cc = [f("a", 20, od=47000, strana="pad", coin="BTC"), f("a", 20, od=49000, strana="rast", coin="BTC", id="2")]
        self.assertEqual(S.ljestvica(cc, self.MIR, NOW)["znakovi"], [])

    def test_old_far_and_foreign_levels(self):
        cc = [f("a", 24 * 8, od=49000, strana="pad", coin="BTC"), f("a", 20, od=84000, strana="pad", coin="BTC", id="2"), f("a", 20, od=1700, strana="pad", coin="ETH", id="3")]
        x = S.ljestvica(cc, self.MIR, NOW)
        self.assertEqual((x["znakovi"], [z["cijena"] for z in x["daleko"]]), ([], [84000]))

    def test_an_old_price_draws_nothing(self):
        for cij in ([], [(NOW - 40 * H, 48000.0)]):
            x = S.ljestvica([f("a", 20, od=49000, strana="pad", coin="BTC")], cij, NOW)
            self.assertEqual((x["stara"], x["znakovi"], x["dosegnuti"]), (True, [], []))


class Provjera(unittest.TestCase):
    def cijene(self, dana=90, seme=3):
        r, p, out = random.Random(seme), 50000.0, []
        for i in range(dana * 24):
            p *= 1 + r.gauss(0, .006)
            out.append((NOW - (dana * 24 - 1 - i) * H, p))
        return out

    def test_the_usual_share_is_counted_over_every_hour(self):
        p = self.cijene(40)
        k = V.kolebljivost(p)
        gore, dolje = V._naprijed(p, k)
        spori_g, spori_d = [], []
        for i, (t, x) in enumerate(p):
            if i >= 168:
                self.assertAlmostEqual(k[i], math.sqrt(sum(math.log(p[j][1] / p[j - 1][1]) ** 2 for j in range(i - 167, i + 1)) / 168))
            if i >= 168 and t + 7 * D <= p[-1][0]:
                y = [b for a, b in p[i + 1:] if a <= t + 7 * D]
                spori_g.append(math.log(max(y) / x) / k[i])
                spori_d.append(math.log(min(y) / x) / k[i])
        self.assertEqual([round(v, 9) for v in gore], [round(v, 9) for v in sorted(spori_g)])
        self.assertEqual([round(v, 9) for v in dolje], [round(v, 9) for v in sorted(spori_d)])

    def test_the_restlessness_of_an_hour_knows_nothing_of_later(self):
        p = self.cijene(30)
        self.assertEqual(V.kolebljivost(p)[:400], V.kolebljivost(p[:400]))
        self.assertEqual((V.kolebljivost(p)[:168], V.kolebljivost(p[:50])), ([None] * 168, [None] * 50))
        self.assertEqual(set(V.kolebljivost([(t, 48000.0) for t, _x in p])[168:]), {V.KOLEB_MIN})       # a price that stands still

    def test_a_restless_week_is_no_finding(self):
        """Accounts write about levels when the price jumps, and then it reaches everything more often (review of 28 Dec: pure chance was called a finding in 34 of
        100 rounds). Random levels, thrown mostly into restless weeks: no difference, and nothing is claimed."""
        from ui import zakljucci
        razlike, tvrdi = [], 0
        for seme in range(24):
            r, tj = random.Random(seme), 40
            n, nemiran, p, cc = 168 * (tj + 2), [r.random() < .35 for _ in range(tj + 3)], [50000.0], []
            for i in range(n):
                p.append(p[-1] * math.exp(r.gauss(0, .008 if nemiran[i // 168] else .004)))
            px = [(NOW - (n - i) * H, z) for i, z in enumerate(p)]
            for k in range(8, 7 * (tj + 1)):
                i = n - k * 24 - r.randrange(24)
                for a in range(0 if i < 1 else 3 if nemiran[i // 168] else r.random() < .4):
                    st = r.choice(("pad", "rast"))
                    cc.append(dict(f(f"r{a}", 0, od=p[i] * (1 + (1 if st == "pad" else -1) * r.uniform(.005, .06)), strana=st, coin="BTC", id=f"{k}{a}"), ts=px[i][0] + 60))
            x = V.provjera(V.slucajevi(cc, {"BTC": px}))
            self.assertGreater(x["tjedana"], 30)
            razlike.append(x["pogodak"] - x["obicno"])
            tvrdi += zakljucci.level(x["p"]) in ("naznaka", "potvrdeno")
        self.assertLess(abs(sum(razlike) / len(razlike)), .03)
        self.assertLessEqual(tvrdi, 3)

    def test_nothing_from_the_future_and_no_quick_hits_first(self):
        # the price passes 52,000 before the post and long after it: neither is a hit
        cij = put((60 * 24, 50000), (31 * 24, 52500), (30 * 24, 50000), (12 * 24, 50000), (11 * 24, 53000), (0, 50000))
        x = V.slucajevi([f("a", 28 * 24, od=52000, strana="pad", coin="BTC")], {"BTC": cij})
        self.assertEqual([(c["pogodak"], c["n"]) for c in x], [(0, 1)])
        self.assertEqual(V.slucajevi([f("a", 14 * 24, od=52000, strana="pad", coin="BTC")], {"BTC": cij})[0]["pogodak"], 1)
        # younger than seven days: not counted, although it was reached already
        cij = put((60 * 24, 50000), (3 * 24, 50000), (2 * 24, 53000), (0, 50000))
        self.assertEqual(V.slucajevi([f("a", 4 * 24, od=52000, strana="pad", coin="BTC")], {"BTC": cij}), [])

    def test_one_account_one_coin_one_day_one_side_is_one_case(self):
        cij = {"BTC": put((60 * 24, 50000), (20 * 24, 50000), (15 * 24, 53000), (0, 50000))}
        cc = [f("a", 20 * 24, od=52000, strana="pad", coin="BTC", id="1"), f("a", 20 * 24, od=58000, strana="pad", coin="BTC", id="2"), f("a", 20 * 24, od=48000, strana="rast", coin="BTC", id="3")]
        x = V.slucajevi(cc, cij)
        self.assertEqual([(c["strana"], c["n"], c["pogodak"]) for c in x], [("pad", 2, .5), ("rast", 1, 0)])

    def test_weeks_are_the_unit_and_few_of_them_say_nothing(self):
        from ui import zakljucci
        cij = {"BTC": self.cijene(110)}
        r, cc = random.Random(1), []
        for d in range(12, 100):
            t = NOW - d * D
            p = S.poznata(cij["BTC"], t)[1]
            for k in range(3):
                st = r.choice(("pad", "rast"))
                x = round(p * (1 + (1 if st == "pad" else -1) * r.uniform(.01, .08)))
                cc.append(dict(f(f"r{k}", 0, od=x, strana=st, coin="BTC", id=f"{d}{k}"), ts=t))
        x = V.provjera(V.slucajevi(cc, cij))
        self.assertGreater(x["n"], 200)
        self.assertLess(x["tjedana"], 20)
        self.assertEqual(zakljucci.level(x["p"]), "premalo")                  # hundreds of cases, but too few separate weeks
        self.assertAlmostEqual(x["pogodak"], x["obicno"], delta=.12)           # random levels do as well as any point at that distance
        self.assertEqual({a["racun"] for a in x["racuni"]}, {"r0", "r1", "r2"})
        self.assertEqual(V.provjera([])["n"], 0)
        self.assertEqual(zakljucci.level(V.provjera([])["p"]), "premalo")


class Baza(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"DATA_DIR": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for k in ("LIKVIDACIJE_DB", "MAKROINF_DB", "APIFY_TOKEN", "X_CITAC"):
            os.environ.pop(k, None)
        P._K.update(kljuc=None, v=None)
        self.addCleanup(P._K.update, kljuc=None, v=None)
        self.cfg = P.postavke()
        self.market = os.path.join(self.tmp.name, "market.db")          # the hours the app buys (market/cijene.py); no such file yet
        m = mock.patch.object(MS, "DB", self.market)
        m.start()
        self.addCleanup(m.stop)

    def kupi(self, sati, **cijene):
        """That job's own table and its own writing: kupi([hours before NOW], btc=48000.0): read 37 minutes into the hour, a dollar more an hour back."""
        con = MS.connect(self.market)
        MC.ensure(con)
        for c, p in cijene.items():
            MC.upisi(con, c, "cg", [(NOW - i * H + 37 * 60, p + i) for i in sati])
        con.commit()
        con.close()


class Podaci(Baza):
    def test_the_seed_is_facts_only(self):
        with open(os.path.join(P.OVDJE, "pocetak.json"), encoding="utf-8") as x:
            d = json.load(x)
        self.assertEqual(tuple(d["stupci"]), P.STUPCI)
        popis = {h.lower() for h in self.cfg["racuni"] + self.cfg["ne_broji"]}            # an account that is not counted may stand in the file
        for r in P.pocetak():
            self.assertIn(r["racun"].lower(), popis)
            self.assertRegex(r["id"], r"^\d{15,20}$")
            self.assertEqual(slozi_dan(r["ts"])[:7], "2026-12")
            self.assertTrue(all(not isinstance(v, str) or len(v) < 25 for v in r.values()), r)      # no sentence of anybody
            if r["vrsta"] == "iznos":
                self.assertTrue(C.MIN_USD <= r["usd"] <= C.MAX_USD and C.MIN_PROZOR - .001 <= r["prozor"] <= 24)
                self.assertIn(r["strana"], ("rast", "pad", "ukupno"))
            else:
                self.assertTrue(r["od"] <= r["do"] <= r["od"] * (1 + C.POJAS))
                self.assertIn(r["coin"], ("BTC", "ETH"))

    def test_an_empty_database_shows_the_seed(self):
        v = P.ucitaj(NOW)
        self.assertEqual(sum(1 for d in v["dani"] if d["usd"]), 25)
        self.assertNotIn("News_crypto", json.dumps(v, default=str))                                    # its counts are another app's own data
        self.assertTrue(v["ljestvice"]["BTC"]["stara"])                       # no price database: no ladder, the days are there all the same
        with mock.patch.object(P, "pocetak", return_value=[]):
            P._K.update(v=None)
            v = P.ucitaj(NOW)
        self.assertEqual((v["zadnja"], v["pregled"]["naj"], v["staro"]), (None, None, False))

    def test_a_fact_that_is_in_both_counts_once(self):
        con = P.spoji()
        r = P.pocetak()[0]
        con.execute("INSERT INTO cinjenice VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", tuple(r[k] or (0 if k in ("prozor", "od") else "" if k == "strana" else None) for k in P.STUPCI))
        con.commit()
        con.close()
        self.assertEqual(len(P.cinjenice()), sum(x["racun"] not in self.cfg["ne_broji"] for x in P.pocetak()))

    def test_what_was_read(self):
        kraj = max(r["ts"] for r in P.pocetak())
        self.assertEqual(P.citano([])[0][1], kraj)
        self.assertEqual(P.citano([(kraj + 9, kraj + 20), (kraj, kraj + 10)])[1:], [(kraj, kraj + 10), (kraj + 9, kraj + 20)])
        v = P.ucitaj(NOW + 6 * D)
        self.assertEqual([d["citan"] for d in v["dani"][-7:]], [True] + [False] * 6)

    def test_old_data_is_told(self):
        """As soon as a whole day passed that nobody read, not only when the last post is two days old."""
        self.assertFalse(P.ucitaj(NOW)["staro"])
        self.assertFalse(P.ucitaj(NOW + D - 3 * H)["staro"])                    # the next morning before the pass: nothing is missing yet
        self.assertTrue(P.ucitaj(NOW + 2 * D - 3 * H)["staro"])                 # the 29th was never read
        self.assertTrue(P.ucitaj(NOW + 4 * D)["staro"])
        cinj, cita = P.cinjenice(), [(NOW - 27 * D, NOW), (NOW, NOW + 2 * D - 4 * H)]
        self.assertFalse(P.slozi_sve(cinj, {}, NOW + 2 * D - 3 * H, cita)["staro"])     # read, and nobody wrote: not old

    def test_the_check_can_come_to_an_answer(self):
        """The rule wants 20 separate weeks; with 120 days of prices there were never more than 17 (review of 28 Dec)."""
        import sqlite3
        from ui import zakljucci
        r, p = random.Random(3), [50000.0]
        n = 24 * 420
        for _ in range(n):
            p.append(p[-1] * math.exp(r.gauss(0, .006)))
        px = [(NOW - (n - i) * H, z) for i, z in enumerate(p)]
        con = sqlite3.connect(os.path.join(self.tmp.name, "makroinf.db"))
        con.execute("CREATE TABLE px (asset TEXT, res TEXT, ts INTEGER, close REAL, PRIMARY KEY (asset, res, ts))")
        con.executemany("INSERT INTO px VALUES ('bitcoin','h',?,?)", px)
        con.commit()
        con.close()
        cc = []
        for k in range(8, 380):
            i = n - k * 24
            vrh = max(p[i + 1:i + 169]) * .999                                    # levels that come true far more often than chance
            cc += [dict(f(a, 0, od=vrh if vrh > p[i] else p[i] * 1.02, strana="pad", coin="BTC", id=f"{k}{a}"), ts=px[i][0] + 60) for a in "ab"]
        x = V.provjera(V.slucajevi(cc, P.cijene(NOW)))
        self.assertGreater(x["tjedana"], 45)
        self.assertEqual(zakljucci.level(x["p"]), "potvrdeno")

    def test_the_price_comes_from_the_app_s_own_hourly_closes(self):
        import sqlite3
        con = sqlite3.connect(os.path.join(self.tmp.name, "makroinf.db"))
        con.execute("CREATE TABLE px (asset TEXT, res TEXT, ts INTEGER, close REAL, PRIMARY KEY (asset, res, ts))")
        con.executemany("INSERT INTO px VALUES (?,?,?,?)", [("bitcoin", "h", NOW - i * H, 48000 + i) for i in range(300)] + [("bitcoin", "d", NOW, 1.0), ("solana", "h", NOW, 60.0)])
        con.commit()
        con.close()
        v = P.ucitaj(NOW)
        self.assertEqual((v["ljestvice"]["BTC"]["cijena"], v["ljestvice"]["BTC"]["cijena_ts"], v["ljestvice"]["ETH"]["stara"]), (48000, NOW, True))
        with open(os.path.join(P.OVDJE, "podaci.py"), encoding="utf-8") as x:
            self.assertNotRegex(x.read(), r"(?i)binance|llama")


def slozi_dan(ts):
    return S.dan(ts)


def red(racun, sati, tekst, id=None, **vise):
    """One row as the tool sends it."""
    return {"id": id or f"21{abs(hash((racun, sati, tekst))) % 10 ** 14:014d}", "fullText": tekst, "createdAt": dt.datetime.fromtimestamp(NOW - sati * H, dt.timezone.utc).strftime("%a %b %d %H:%M:%S +0000 %Y"),
            "isReply": False, "isRetweet": False, "author": {"userName": racun, "followers": 1000}, **vise}


OBJAVA = "Ouch: $61,000,000 of crypto longs were liquidated within 60 minutes."
MIRNO = [red("coinbureau", 4, "gm")]          # the second search: its accounts are in the seed with posts of these hours, so an honest answer is not empty


class Posao(Baza):
    def prolaz(self, odgovori, now=NOW, **k):
        """One pass whose searches are answered in turn: rows, or an exception."""
        self.trazeno, r = [], iter(odgovori)

        def trazi(u, n):
            self.trazeno.append((u, n))
            x = next(r)
            if isinstance(x, Exception):
                raise x
            return x, .01
        self.log = []
        return J.prolaz(now, log=self.log.append, trazi=trazi, pom=k.pop("pom", lambda _n: 0.0), **k)

    def test_a_pass_stores_new_facts_once(self):
        a = red("WatcherGuru", 3, OBJAVA)
        self.assertTrue(self.prolaz([[a], MIRNO, []]))
        self.assertEqual(len(self.trazeno), 3)
        self.assertTrue(all(len(u) <= 300 and "since:2026-12-" in u and "_UTC" in u and n == 60 for u, n in self.trazeno))
        self.assertEqual(sum(u.count("from:") for u, _n in self.trazeno), 27)
        con = P.spoji()
        self.assertEqual(con.execute("SELECT racun, usd, strana, prozor FROM cinjenice").fetchall(), [("WatcherGuru", 61e6, "rast", 1.0)])
        self.assertEqual(con.execute("SELECT ok, objava, novih, usd, greska FROM prolazi").fetchall(), [(1, 2, 2, .03, None)])
        con.close()
        b = red("seth_fin", 1, "70,500 traders liquidated. Total liquidations were $180.5M.")
        self.prolaz([[a, b], MIRNO, []], NOW + D)                                   # the overlap brings a again
        con = P.spoji()
        self.assertEqual(con.execute("SELECT objava, novih FROM prolazi ORDER BY ts").fetchall(), [(2, 2), (3, 1)])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM cinjenice").fetchone()[0], 2)
        con.close()
        self.assertTrue(any(x["usd"] == 180.5e6 for x in P.cinjenice()))

    def test_from_when_on_the_posts_were_read(self):
        t = OBJAVA
        self.prolaz([[red("WatcherGuru", 3, t)], MIRNO, []])
        od = max(r["ts"] for r in P.pocetak()) - 24 * H
        con = P.spoji()
        self.assertEqual(con.execute("SELECT od FROM prolazi").fetchall(), [(od,)])
        # after a long pause the search is cut off at the newest posts: the days before the oldest of them stay unread
        puno = [red("WatcherGuru", -24 * 9 + k, t, id=f"22{k:015d}") for k in range(60)]
        self.prolaz([puno, [red("coinbureau", -8 * 24, "gm")], []], NOW + 9 * D)
        self.assertEqual(con.execute("SELECT od FROM prolazi ORDER BY ts").fetchall()[1], (NOW + 9 * D - 59 * H,))
        con.close()
        P._K.update(v=None)
        po = {d["dan"]: d["citan"] for d in P.ucitaj(NOW + 9 * D)["dani"]}
        # the 28th has posts; of the 4th only the evening was read, the 5th was read over its night, today is not over
        self.assertEqual([po[S.dan(NOW + k * D)] for k in (0, 1, 5, 7, 8)], [True, False, False, True, True])

    def test_stored_posts_are_read_again_without_paying(self):
        self.prolaz([[red("WatcherGuru", 3, OBJAVA), red("AshCrypto", 2, "gm")], MIRNO, []])
        with mock.patch.object(J.citaj, "citaj", return_value={"iznosi": [{"usd": 7e7, "strana": "pad", "prozor": 2.0, "coin": "sve"}], "razine": []}):
            log = []
            J.nanovo(log=log.append)
        self.assertEqual(log, ["likvidacije: ponovo pročitano 3 objava, činjenica 3"])
        con = P.spoji()
        self.assertEqual(con.execute("SELECT usd, strana FROM cinjenice").fetchall(), [(7e7, "pad")] * 3)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM objave").fetchone()[0], 3)
        con.close()

    def test_reposts_strangers_and_broken_rows_are_left_out(self):
        t = OBJAVA
        self.prolaz([[red("WatcherGuru", 3, t, isRetweet=True), red("nepoznat", 3, t), red("WatcherGuru", 24 * 9, t), {"noResults": True}, {"id": "1"}, 7], [], [red("AshCrypto", 2, "gm")]])
        con = P.spoji()
        self.assertEqual(con.execute("SELECT racun FROM objave").fetchall(), [("AshCrypto",)])
        con.close()

    def test_a_silent_search_is_not_believed_when_we_know_better(self):
        """0 rows for accounts whose posts of those hours we already hold is a source that does not work, not a quiet day (review of 28 Dec: two such days lost
        their posts for good and the bar stayed too low)."""
        a = red("WatcherGuru", 3, OBJAVA)
        self.prolaz([[a], MIRNO, []])
        b = red("Cointelegraph", -20, "Ouch: $90,000,000 of crypto shorts were liquidated within 2 hours.")
        self.assertTrue(self.prolaz([[], [red("coinbureau", -2, "gm")], []], NOW + D))               # the other two are kept
        con = P.spoji()
        self.addCleanup(con.close)
        ok, greska = con.execute("SELECT ok, greska FROM prolazi ORDER BY ts").fetchall()[1]
        self.assertEqual(ok, 0)
        self.assertIn("prazan odgovor za CryptoReviewing", greska)
        self.assertEqual(J.treba(con, NOW + D + 2 * H, self.cfg), "dnevni")
        self.assertTrue(self.prolaz([[a, b]], NOW + D + 2 * H))                                    # asked again: only that search, from the same hour on
        self.assertEqual(len(self.trazeno), 1)
        self.assertIn("from:CryptoReviewing", self.trazeno[0][0])
        self.assertEqual([x for x, in con.execute("SELECT ok FROM prolazi ORDER BY ts")], [1, 0, 1])
        self.assertTrue(any(x["usd"] == 90e6 for x in P.cinjenice()))

    def test_quiet_accounts_may_be_quiet(self):
        """Without a post of theirs from those hours an empty answer is believed; the seed counts as known, rows of strangers do not count as an answer."""
        self.assertTrue(self.prolaz([[red("WatcherGuru", 3, OBJAVA)], MIRNO, []]))
        self.assertEqual((J.poznate(P.spoji(), ["realNayem", "joao_wedson"], NOW - 5 * D), len(J.poznate(P.spoji(), ["coinbureau"], NOW - D))), (set(), 2))
        for x in os.listdir(self.tmp.name):
            os.remove(os.path.join(self.tmp.name, x))
        self.prolaz([[red("nepoznat", 3, OBJAVA)], MIRNO, []])
        con = P.spoji()
        self.assertEqual(con.execute("SELECT ok FROM prolazi").fetchall(), [(0,)])
        con.close()

    def test_the_owner_s_switch_for_reading_x_stops_it(self):
        from hype import apify
        zvano = []

        def run(*_a, **k):
            zvano.append(1)
            k["info"].update(usd=0)
            return [red("WatcherGuru", 3, OBJAVA), red("coinbureau", 3, "gm")]
        with mock.patch.dict(os.environ, {"APIFY_TOKEN": "x", "X_CITAC": "off"}), mock.patch.object(apify, "run", run), mock.patch.object(apify, "doknjizi"):
            log = []
            self.assertTrue(J.prolaz(NOW, log=log.append))
            self.assertEqual((len(zvano), len(log)), (0, 1))
            self.assertIn("X_CITAC", log[0])
            con = P.spoji()
            self.assertEqual(con.execute("SELECT COUNT(*) FROM prolazi").fetchone()[0], 0)          # nothing failed either: it is simply off
            con.close()
            os.environ["X_CITAC"] = "xquik,apidojo"
            with mock.patch("kol.xprekid.STATE", os.path.join(self.tmp.name, "p.json")):
                J.prolaz(NOW, log=log.append, pom=lambda _n: 0.0)
            self.assertEqual(len(zvano), 3)

    def test_no_money_an_error_or_an_empty_answer_change_nothing(self):
        from hype import apify
        prije = json.dumps(P.ucitaj(NOW), default=str)
        for odg, pretraga in (([apify.BudgetExceeded("puno")], 1), ([RuntimeError("ne odgovara")] * 3, 3), ([[], [], []], 3)):
            for x in os.listdir(self.tmp.name):
                os.remove(os.path.join(self.tmp.name, x))
            self.assertFalse(self.prolaz(odg))
            self.assertEqual(len(self.trazeno), pretraga)
            con = P.spoji()
            self.assertEqual(con.execute("SELECT ok FROM prolazi").fetchall(), [(0,)])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM cinjenice").fetchone()[0], 0)
            con.close()
            P._K.update(v=None)
            self.assertEqual(json.dumps(P.ucitaj(NOW), default=str), prije)

    def test_a_part_of_an_answer_is_kept_and_the_day_is_tried_again(self):
        a = red("WatcherGuru", 3, OBJAVA)
        self.prolaz([[a], RuntimeError("x"), []])
        con = P.spoji()
        self.assertEqual((con.execute("SELECT ok FROM prolazi").fetchall(), con.execute("SELECT COUNT(*) FROM objave").fetchone()[0]), ([(0,)], 1))
        self.assertIsNone(J.treba(con, NOW + H, self.cfg))
        self.assertEqual(J.treba(con, NOW + 2 * H, self.cfg), "dnevni")
        con.close()

    def test_a_repeated_pass_asks_only_what_failed(self):
        a = red("WatcherGuru", 3, OBJAVA)
        self.prolaz([[a], RuntimeError("x"), [red("AshCrypto", 2, "gm")]])
        prvi = [u for u, _n in self.trazeno]
        self.assertTrue(self.prolaz([MIRNO], NOW + 2 * H))
        self.assertEqual([u.split(" since:")[0] for u, _n in self.trazeno], [prvi[1].split(" since:")[0]])
        con = P.spoji()
        self.assertEqual(con.execute("SELECT ok, greska FROM prolazi ORDER BY ts").fetchall(), [(0, "RuntimeError: x"), (1, None)])
        self.assertIsNone(J.treba(con, NOW + 4 * H, self.cfg, lambda _n: 0.0))
        self.assertEqual(len(J.za_pitati(con, NOW + D, self.cfg)), 27)           # tomorrow all of them again
        con.close()

    def test_when_a_pass_is_due(self):
        con = P.spoji()
        self.addCleanup(con.close)
        jutro = NOW - 6 * H                                  # 07:00 in Zagreb
        self.assertIsNone(J.treba(con, jutro, self.cfg))
        self.assertEqual(J.treba(con, jutro + H, self.cfg), "dnevni")
        con.execute("INSERT INTO prolazi VALUES (?,?,1,5,5,0.01,NULL,0)", (jutro + H, S.dan(jutro)))
        velik, mali = (lambda _n: .05), (lambda _n: .03)
        self.assertIsNone(J.treba(con, jutro + 8 * H, self.cfg, mali))
        self.assertIsNone(J.treba(con, jutro + 3 * H, self.cfg, velik))        # too soon after the first
        self.assertIsNone(J.treba(con, jutro + 8 * H, self.cfg, lambda _n: None))
        self.assertEqual(J.treba(con, jutro + 8 * H, self.cfg, velik), "drugi")
        con.execute("INSERT INTO prolazi VALUES (?,?,1,5,5,0.01,NULL,0)", (jutro + 8 * H, S.dan(jutro)))
        self.assertIsNone(J.treba(con, jutro + 14 * H, self.cfg, velik))       # never a third
        self.assertEqual(J.treba(con, jutro + 25 * H, self.cfg), "dnevni")
        con.executemany("INSERT INTO prolazi VALUES (?,?,0,0,0,0,'x',0)", [(jutro + (25 + 2 * i) * H, S.dan(jutro + 25 * H)) for i in range(3)])
        self.assertIsNone(J.treba(con, jutro + 34 * H, self.cfg))              # three failures: tomorrow

    def test_silent_accounts_are_asked_once_a_week(self):
        con = P.spoji()
        self.addCleanup(con.close)
        t = NOW + 10 * D
        self.assertEqual(len(J.za_pitati(con, NOW, self.cfg)), 27)
        con.executemany("INSERT INTO racuni VALUES (?,?,?)", [(h, NOW, t - D) for h in self.cfg["racuni"]])
        # the count starts with the list (1 December): after a month without a usable post four of them rest
        tihi = {"realNayem", "joao_wedson", "WhaleNewsDaily", "DrProfitCrypto"}
        self.assertEqual(set(self.cfg["racuni"]) - set(J.za_pitati(con, NOW + 2 * D, self.cfg)), set())
        con.execute("UPDATE racuni SET prvi = ?", (NOW - 40 * D,))
        self.assertTrue(tihi <= set(self.cfg["racuni"]) - set(J.za_pitati(con, t, self.cfg)))
        self.assertIn("WatcherGuru", J.za_pitati(con, t, self.cfg))
        self.assertIn("joao_wedson", J.za_pitati(con, t + 6 * D, self.cfg))

    def test_the_paid_search_goes_through_the_budget_and_the_shared_pause(self):
        from hype import apify
        from kol import xprekid
        zvano = []

        def run(izvor, alat, ulaz, **k):
            zvano.append((izvor, alat, ulaz, k))
            k["info"].update(status="SUCCEEDED", usd=.0012)
            return [1]
        with mock.patch.dict(os.environ, {"APIFY_TOKEN": "x"}), mock.patch.object(apify, "run", run), mock.patch.object(xprekid, "STATE", os.path.join(self.tmp.name, "p.json")):
            self.assertEqual(J.pretrazi("(from:a) x", 60), ([1], .0012))
        izvor, alat, ulaz, k = zvano[0]
        self.assertEqual((izvor, ulaz), ("likvidacije", {"searchTerms": ["(from:a) x"], "sort": "Latest", "maxItems": 60}))
        self.assertEqual((k["max_usd"], k["cache"], k["rok"]), (.0244, False, 170))
        with self.assertRaises(RuntimeError):                                  # no key: not even tried
            J.pretrazi("x", 60)
        self.assertEqual(len(zvano), 1)

    def test_its_own_small_amount_in_the_x_budget(self):
        from hype import apify
        from usage import xbudzet as X
        cfg = apify.config()
        najvise = 3 * 61 * J.CIJENA
        self.assertGreaterEqual(cfg["daily_usd"]["likvidacije"], 2 * najvise)
        self.assertIn("likvidacije", cfg["bez_kocnice"])
        self.assertEqual((X.APIFY_X["likvidacije"], X.cat_of("likvidacije"), X.cat_of("nesto")), ("likvidacije", "likvidacije", "ostatak"))
        with mock.patch.dict(os.environ, {"XBUDZET_DB": os.path.join(self.tmp.name, "u.db")}):
            jutro = NOW // D * D + 60
            self.assertAlmostEqual(X.left("likvidacije", jutro), .15)
            self.assertAlmostEqual(X.left("pozivi", jutro), 2.5)               # the shares of the others stay as they were
            X.book("likvidacije", .1, jutro, "apify_likvidacije")
            self.assertFalse(X.room("likvidacije", .06, jutro))
            self.assertIn("likvidacije 0,10/0,15 $ (apify_likvidacije 0,10)", X.line(jutro))
            for k, usd in (("pozivi", 2.5), ("otkrivanje", 1.5), ("ostatak", .9)):
                X.book(k, usd, jutro, "x")
            self.assertEqual(X.left("likvidacije", jutro), 0)                  # the limit of the day holds for it too
            self.assertEqual(X.left("ostatak", jutro), 0)

    def test_the_night_and_the_neighbours(self):
        from critic import deep
        from ops import heavy
        import run_sched
        self.assertIn("likvidacije.db", deep.DENY_DBS)
        self.assertIn("likvidacije", [j[0] for j in run_sched.JOBS])
        with mock.patch.object(heavy, "night_now", return_value=True), mock.patch.object(heavy, "night_hours", return_value=(1, 6)), mock.patch.object(J, "prolaz") as p:
            self.assertEqual(J.main(["prolaz"]), 0)
            p.assert_not_called()

    def test_the_move_of_a_day_comes_from_stored_prices(self):
        cij = {"BTC": put((40, 50000), (0, 48000))}
        self.assertAlmostEqual(J.pomak(NOW, cij), 1 - 48000 / (50000 - 2000 * 16 / 40), places=6)
        self.assertIsNone(J.pomak(NOW, {"BTC": put((40, 50000), (9, 48000))}))     # an old price says nothing of today

    def test_the_two_prices_are_kept_fresh(self):
        from event_calendar import http
        zvano, log = [], []

        def cg(url, params, **k):
            zvano.append((url.rsplit("/", 2)[1], params["days"], http.cg_job()))
            return {"prices": [[(NOW - i * H) * 1000, 48000.0 + i] for i in range(48)]}
        with mock.patch.object(http, "cg_get_json", cg):
            J.osvjezi_cijene(NOW, self.cfg, log.append)
            self.assertEqual(zvano, [("bitcoin", 90, "likvidacije"), ("ethereum", 90, "likvidacije")])      # nothing stored: the longest hourly history
            self.assertEqual(P.cijene(NOW)["BTC"][-1], (NOW, 48000.0))
            J.osvjezi_cijene(NOW + H, self.cfg, log.append)                      # still fresh: not asked
            self.assertEqual(len(zvano), 2)
            J.osvjezi_cijene(NOW + 2 * H, self.cfg, log.append)
            self.assertEqual([z[1] for z in zvano[2:]], [2, 2])
            self.kupi([-4, -5], btc=48505.0, eth=1505.0)                          # 28.12.: bought by the app in this hour already: nothing is asked
            J.osvjezi_cijene(NOW + 5 * H + 2300, self.cfg, log.append)
            self.assertEqual(len(zvano), 4)
            self.assertEqual(P.cijene(NOW + 6 * H)["BTC"][-1], (NOW + 5 * H, 48500.0))
            J.osvjezi_cijene(NOW + 7 * H - 60, self.cfg, log.append)                 # the reading of this hour has not come yet: that of the hour before is good
            self.assertEqual(len(zvano), 4)
            J.osvjezi_cijene(NOW + 8 * H, self.cfg, log.append)                      # that job stands still: asked as before
            self.assertEqual(len(zvano), 6)
            self.kupi([-10], btc=48500.0)                                        # only one of the two coins
            J.osvjezi_cijene(NOW + 10 * H + 2300, self.cfg, log.append)
            self.assertEqual(len(zvano), 8)
        with mock.patch.object(http, "cg_get_json", side_effect=OSError("x")):
            J.osvjezi_cijene(NOW + 11 * H, self.cfg, log.append)
        self.assertIn("nisu osvježene", log[-1])
        self.assertEqual(P.cijene(NOW + 12 * H)["BTC"][-1], (NOW + 10 * H, 48490.0))

    def con_px(self, sql, *a):
        con = sqlite3.connect(P.cijene_path())
        try:
            with con:
                return con.execute(sql, a).fetchall()
        finally:
            con.close()

    def test_the_bought_prices_come_from_the_market_database(self):
        """The real table of market/cijene.py, not a stand-in: one call an hour of that job is enough for the charts too."""
        from event_calendar import http
        self.assertEqual(P.kupljene(0), {})                                          # no such database
        MS.connect(self.market).close()
        self.assertEqual(P.kupljene(0), {})                                          # that job has never run
        self.kupi(range(1, 100), btc=48000.0, eth=1500.0, sol=60.0)
        con = MS.connect(self.market)
        MC.upisi(con, "btc", "llama", [(NOW, 1.0)])                                  # another source's price is never taken
        con.commit()
        con.close()
        x = P.kupljene(NOW - 3 * D)
        self.assertEqual((sorted(x), x["bitcoin"][-1], x["ethereum"][-1]), (["bitcoin", "ethereum"], (NOW - H, 48001.0), (NOW - H, 1501.0)))
        self.assertGreaterEqual(x["bitcoin"][0][0], NOW - 3 * D)
        self.con_px("CREATE TABLE IF NOT EXISTS px (asset TEXT, res TEXT, ts INTEGER, close REAL, PRIMARY KEY (asset, res, ts))")
        for a, p in (("bitcoin", 47000.0), ("ethereum", 1400.0)):
            self.con_px("INSERT INTO px VALUES (?,'h',?,?)", a, NOW - 5 * H + 41, p)
        with mock.patch.object(http, "cg_get_json", side_effect=AssertionError("asked")):
            J.osvjezi_cijene(NOW + 1200, self.cfg, self.fail)
        btc = P.cijene(NOW + 1200)["BTC"]
        self.assertEqual((btc[-1], len(btc)), ((NOW - H, 48001.0), 99))
        self.assertIn((NOW - 5 * H + 41, 47000.0), btc)                              # the exact point of an hour stays
        self.assertEqual(P.cijene(NOW - 10 * H)["BTC"][-1][0], NOW - 10 * H)         # nothing from later than "now"

    def test_the_measuring_of_the_calls_never_sees_a_bought_price(self):
        """The review of 28.12.: written into px, the price of 18:40 stood there as that of 18:00, and a call of 18:00 got it as its entry price."""
        from event_calendar import http
        from makroinf import prices, store
        con = store.connect()
        con.executemany("INSERT INTO px VALUES ('ethereum','h',?,?)", [(NOW - i * H + 5, 1300.0 + i) for i in range(48)])
        con.commit()
        con.close()
        prije = self.con_px("SELECT * FROM px ORDER BY ts")
        self.kupi(range(-3, 40), btc=48000.0, eth=1200.0)
        with mock.patch.object(http, "cg_get_json", side_effect=AssertionError("asked")):
            J.osvjezi_cijene(NOW + 3 * H + 2400, self.cfg, self.fail)
        self.assertEqual(self.con_px("SELECT * FROM px ORDER BY ts"), prije)
        self.assertEqual(prices.load().fine("ETH", NOW - 6 * H, NOW).first_at(NOW - 6 * H), (NOW - 6 * H + 5, 1306.0))
        self.assertEqual(P.cijene(NOW + 3 * H + 2400)["ETH"][-1], (NOW + 3 * H, 1197.0))      # the charts do have the newest one

    def test_the_first_price_from_a_moment_on_is_never_one_from_before_it(self):
        """Whoever measures from a moment takes the first price from it on. A bought one may come late, never early: it is stamped with the start of its hour and read in it."""
        con = MS.connect(self.market)
        MC.ensure(con)
        MC.upisi(con, "btc", "cg", [(t, t) for t in range(NOW - 60 * H + 2400, NOW, H)])                # a made-up price that says when it was read, at minute 40
        con.commit()
        con.close()
        self.con_px("CREATE TABLE IF NOT EXISTS px (asset TEXT, res TEXT, ts INTEGER, close REAL, PRIMARY KEY (asset, res, ts))")
        for t in range(NOW - 60 * H + 5, NOW - 30 * H, H):                                               # exact points, up to thirty hours ago
            self.con_px("INSERT INTO px VALUES ('bitcoin','h',?,?)", t, t)
        red = P.cijene(NOW)["BTC"]
        for od in range(NOW - 59 * H, NOW - 2 * H, 700):
            procitano = next(p for ts, p in red if ts >= od)
            self.assertTrue(od <= procitano < od + 2 * H, (od, procitano))

    def test_one_price_an_hour(self):
        """28.12.: tvrdnje.py counts rows as hours. CoinGecko's own points and the moments of calls stand in one table, the bought hours in another."""
        self.con_px("CREATE TABLE IF NOT EXISTS px (asset TEXT, res TEXT, ts INTEGER, close REAL, PRIMARY KEY (asset, res, ts))")
        r = random.Random(3)
        cijena, tocno = 50000.0, []
        for i in range(60 * 24, 0, -1):
            cijena *= 1 + r.gauss(0, .005)
            tocno.append((NOW - i * H + 41, round(cijena, 2)))
        for t, p in tocno:
            self.con_px("INSERT INTO px VALUES ('bitcoin','h',?,?)", t, p)
        jedna = P.cijene(NOW)["BTC"]
        self.assertEqual(jedna, tocno)
        self.kupi(range(1, 20 * 24), btc=60000.0)                                    # from some day on the bought price of every hour, and now and then the moment of a call
        for t, p in tocno[-20 * 24::2]:
            self.con_px("INSERT INTO px VALUES ('bitcoin','h',?,?)", t + 1500, p * 1.001)
        dvije = P.cijene(NOW)["BTC"]
        self.assertEqual(dvije, tocno)
        self.con_px("INSERT INTO px VALUES ('bitcoin','h',?,?)", tocno[-1][0] + 1500, 51234.0)
        self.assertEqual(P.cijene(NOW)["BTC"], tocno + [(tocno[-1][0] + 1500, 51234.0)])      # the present price is the newest one
        self.con_px("DELETE FROM px")                                                # only bought ones: they are taken
        self.assertEqual([t % H for t, _p in P.cijene(NOW)["BTC"]], [0] * (20 * 24 - 1))
        self.assertEqual((P._po_satu([]), P._po_satu([], [(NOW, 1.0)])), ([], [(NOW, 1.0)]))
        cc = [f(f"r{k}", 24 * r.randint(8, 19) + r.random(), od=round(cijena * (1 + s * r.uniform(.01, .1)), 2), strana="pad" if s > 0 else "rast", coin="BTC", id=str(k))
              for k in range(40) for s in (1, -1)]
        self.assertEqual(V.slucajevi(cc, {"BTC": jedna}), V.slucajevi(cc, {"BTC": dvije}))


if __name__ == "__main__":
    unittest.main()
