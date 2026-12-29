"""28.12.2026.: what accounts on X write about lost bets and about the US Bitcoin funds (makroinf/xpise.py, ui/xpisestr.py). Offline;
every post and account here is invented.

    python3 -m unittest tests.test_xpise_offline
"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makroinf import store, xpise as X  # noqa: E402
from ui import xpisestr as S, xsvjeze  # noqa: E402

H, D = 3600, 86400
T0 = 1_798_000_000 // D * D + 6 * H                 # a reading at 06:00 UTC
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "xpise_objave.json"), encoding="utf-8") as _f:
    OBJAVE = json.load(_f)["objave"]
# where the reader differs from the label by hand on the invented posts: it says less, or a rounded amount, never the other side (nor when the numbers of a post are
# swapped: Citanje.test_two_sides_with_their_numbers_swapped)
POZNATO = ("$2.3 to $2.4 billion", "He turned $3K", "One year ago today", "Longs: $88M, shorts: $240M", "We flushed $500M", "Traders betting on a rise",
           "The squeeze is on")


# one side each, everybody in his own words (the same text from two accounts is one voice)
LONGS = ("Longs got wiped out again.", "Rough morning, a lot of longs were just liquidated.", "Late longs flushed. Told you.", "RIP to the longs, liquidated within minutes.", "Bulls got destroyed today.",
         "That dip liquidated plenty of longs once more.", "Over-leveraged longs rekt, as usual.", "Long positions wiped out all across crypto.", "One candle and the longs are being liquidated.",
         "Another cascade, bulls liquidated left and right.", "Those longs got wrecked, then it bounced.", "BTC down, longs smoked.")
SHORTS = ("Shorts got squeezed and liquidated.", "What a rally, shorts were liquidated everywhere.", "Bears got crushed today.", "Short positions wiped out in this pump.", "Funny how fast the shorts were flushed.",
          "Shorts rekt.", "Up only, and all those shorts liquidated on the way.")
# posts that name both sides: {L} for the bets on a rise, {S} on a fall, {T} both. Natural ones, written before the reader was run on them
DVIJE = (
    "{L} in longs and {S} in shorts liquidated in the past 24 hours.", "{S} in shorts and {L} in longs liquidated in the past 24 hours.", "Longs: {L}, shorts: {S} liquidated in the past 24 hours.",
    "Shorts: {S}, longs: {L} liquidated in the past 24 hours.", "{T} WIPED OUT\n\nIn the past 24 hours {T} was liquidated from the crypto market.\n\nLongs: {L}\nShorts: {S}",
    "24H LIQUIDATIONS:\nLongs: {L}\nShorts: {S}\nTotal: {T}", "Leverage is a drug. {T} liquidated in 24 hours, longs {L}, shorts {S}. Stay safe out there.", "Over the past day, short liquidations totaled {S} while long liquidations totaled {L}.",
    "Liquidations over the last 24 hours reached {T}, split between {L} in longs and {S} in shorts.", "In 24 hours: {S} short liquidations and {L} long liquidations.",
    "{T} in leveraged positions were liquidated over the past 24 hours, including {S} in short positions and {L} in long positions.", "Crypto market sees {T} in liquidations in 24 hours — {S} from shorts, {L} from longs",
    "Liquidations in the last 24 hours have crossed {T}, with shorts taking {S} and longs {L}.", "Bulls lost {L} and bears lost {S} in the last 24 hours of liquidations.",
    "{L} in longs and {S} in shorts, {T} in total, were liquidated in the past 24 hours.", "{L} came from longs and {S} from shorts: {T} liquidated in the past 24 hours.",
    # a total and one side: the rest is the other one
    "{T} liquidated in 24h, only {S} of which were shorts.", "{T} liquidated in the past 24 hours, {L} of it longs.", "Of the {T} liquidated in the past 24 hours, {S} came from shorts.", "{T} was liquidated in the past 24 hours. Longs accounted for {L}.")
# the same without a period, or in words it does not know: here it may be silent
DVIJE_TIHO = (
    "Total liquidations hit {T} in the past 24 hours. The long side took {L}, the short side {S}.",
    "24H LIQUIDATIONS\nLongs {L}\nShorts {S}", "{S} worth of shorts liquidated in 24 hours vs. {L} worth of longs",     "{L} longs and {S} shorts liquidated while you slept", "Today's liquidations: longs {L} vs shorts {S}. Which side are you on?", "{T} liquidated today, {L} of it longs.", "{T} liquidated today, {S} of it shorts.", "{T} in liquidations today, longs made up {L}.",
    "Bulls were {L} of the {T} liquidated today.", "Bitcoin just dropped to $46,800 and took {L} of longs with it. Another {S} in shorts was liquidated on the bounce.",
    "Shorts got squeezed for {S} but longs still lost {L}. {T} liquidated in total.", "Longs and shorts lost {L} and {S} respectively in the past 24 hours of liquidations.", "Long/short liquidations in 24h: {L} / {S}",
    "Long liquidations {L}, short liquidations {S}. Wild day.", "Market update: BTC $47.9K, ETH $1,540. 24h liquidations {T}: L/S {L}/{S}", "Total liquidations over the past day stand at {T}: {S} on the short side, {L} on the long side.")


def p(h, text, sati=1.0, i=None, qh=None):
    """A post of account h, `sati` hours before the reading."""
    return {"id": str(i or f"{h}{sati}"), "h": h, "ts": int(T0 - sati * H), "text": text, "qh": qh}


def dan(*posts, **kw):
    return X.dan(list(posts), T0, **kw)


def brojke(text):
    r = X.procitaj(text) or {"brojke": []}
    return sorted({None: "T", "long": "L", "short": "S"}[b["strana"]] + f"{b['usd'] / 1e6:g}" for b in r["brojke"] if b["min"] == X.DAN_MIN)


class Citanje(unittest.TestCase):
    def test_a_hundred_posts(self):
        self.assertGreaterEqual(len(OBJAVE), 100)
        razlike = []
        for text, strana, iznosi, fondovi in OBJAVE:
            r = X.procitaj(text) or {"likv": None, "brojke": [], "fondovi": []}
            self.assertEqual([f["usd"] / 1e6 for f in r["fondovi"] if f["dan"]], fondovi, text)
            if r["likv"] != strana or brojke(text) != sorted(iznosi):
                razlike.append(text)
                if r["likv"] in ("long", "short", "obje"):
                    self.assertEqual(r["likv"], strana, text)                     # it may stay silent, it may not turn a side round
        self.assertEqual([t for t in razlike if not t.startswith(POZNATO)], [])
        self.assertLessEqual(len(razlike), len(POZNATO))

    def test_two_sides_with_their_numbers_swapped(self):
        """The review of 28.12.: "$420M in longs and $95M in shorts liquidated" was read as shorts, because the word stands behind the second amount only. Every two-sided post is
        read with its sizes both ways: the larger side, or silence where the period is missing, never the smaller one."""
        from likvidacije import citaj
        for iznos in ("${:g}M", "${:g} million"):
            for a, b in ((420, 95), (95, 420), (310, 130), (130, 310)):
                hoce = "long" if a > b else "short"
                for x in DVIJE + DVIJE_TIHO:
                    t = x.format(L=iznos.format(a), S=iznos.format(b), T=iznos.format(a + b))
                    s = X.procitaj(t)["likv"]
                    self.assertIn(s, (hoce,) if x in DVIJE else (hoce, "?", "obje", None), t)
                    f = {}                                                                     # and the charts beside it draw the same post with the same larger side
                    for c in citaj.citaj(t)["iznosi"]:
                        f[c["strana"]] = c["usd"] / 1e6
                    self.assertTrue(all(f.get(k, v) == v for k, v in (("rast", a), ("pad", b), ("ukupno", a + b))), (t, f))
        par = [(t, s) for t, s, iznosi, _f in OBJAVE if {x[0] for x in iznosi} >= {"L", "S"}]             # the two-sided ones of the hundred
        self.assertGreaterEqual(len(par), 3)
        for t, s in par:
            m = [m for m in re.finditer(r"\$[\d.,]+M", t)][-2:]
            zamijenjeno = t[:m[0].start()] + m[1].group(0) + t[m[0].end():m[1].start()] + m[0].group(0) + t[m[1].end():]
            self.assertEqual((X.procitaj(t)["likv"], X.procitaj(zamijenjeno)["likv"]), (s, {"long": "short", "short": "long"}.get(s, s)), zamijenjeno)

    def test_a_second_amount_that_is_something_else(self):
        for t, s in (("Total market cap down $140B. $700M in longs liquidated in 24 hours.", "long"), ("ETFs bled $300M and longs got liquidated for $420M in the past 24 hours.", "long"),
                     ("Traders opened $1.2B in new longs while $95M in shorts were liquidated in the past 24 hours.", "short"), ("$95M in shorts liquidated in 24 hours. Meanwhile there is $2B in longs open.", "short"),
                     ("$350M in longs liquidated in 24 hours. $1.4B in shorts would be liquidated at $53K.", "long"), ("Shorts got wiped out: $180M in the past 24 hours. Longs hold $3B in open positions.", "short"),
                     ("$310M in longs liquidated at the US open.", "long"), ("$90M shorts liquidated 1h, $410M 24h, mostly shorts", "short"), ("Longs and shorts lost $515M in liquidations in the past 24 hours.", "obje"),
                     ("$515M liquidated in 24 hours, $280M of it longs.", "obje"),
                     ("BTC longs lost $210M, ETH longs lost $150M to liquidations in 24 hours.", "long")):             # words this reader does not know, the charts' does
            self.assertEqual(X.procitaj(t)["likv"], s, t)

    def test_what_may_happen_is_not_what_happened(self):
        for moze in ("will", "could", "might", "would", "may", "are going to", "are about to", "won't", "should"):
            for t in (f"Shorts {moze} get wiped out above 50k.", f"$500M in longs {moze} be liquidated in the next 24 hours.", f"Late longs {moze} be flushed first."):
                r = X.procitaj(t)
                self.assertNotIn(r["likv"], ("long", "short", "obje"), t)
                self.assertEqual(r["brojke"], [], t)

    def test_the_way_x_writes(self):
        self.assertEqual(brojke("🚨 Over $300M in crypto 𝗹𝗼𝗻𝗴𝘀 liquidated in the past 24h https://t.co/abc123"), ["L300"])
        self.assertEqual(X.procitaj("@friend @other longs got liquidated, I told you")["likv"], "long")
        self.assertEqual(brojke("bitcoin:native falls. Total liquidations: $300M in 24 hours."), ["T300"])
        self.assertEqual(X.recenice_od("0:00 Intro\n2:15 $900M of longs liquidated in 24h"), [])           # the contents of a video

    def test_the_side_of_an_amount(self):
        for text, hoce in (("$270M liquidated in 24 hours. Shorts lost $180M, longs lost $90M.", ["L90", "S180", "T270"]),
                           ("$600M liquidated in 24 hours vs $90M for shorts", ["L600", "S90"]),
                           ("Liquidations (24h): $200M | Longs 70% | Shorts 30%", ["T200"]),
                           ("24h liquidations $160M, mostly shorts", ["T160"]),
                           ("Open interest $20B, liquidations $260M in 24h", ["T260"])):
            self.assertEqual(brojke(text), hoce, text)

    def test_no_slow_text(self):
        t = time.time()
        for s in ("longs ", "$1M ", "liquidated in ", "$5 million of longs were liquidated in 24 hours vs shorts ", "bitcoin etfs net ", "61% of it ", "- "):
            X.procitaj((s * 2000)[:2000])
        self.assertLess(time.time() - t, 3)


class Brojke(unittest.TestCase):
    A = "Over $580M in crypto positions were liquidated in the past 24 hours."
    B = "Crypto update: total liquidations of $600 million in 24h, traders are hurting."

    def iznos(self, *posts, **kw):
        return dan(*posts, **kw)["iznos"]

    def test_two_accounts_make_a_number_one_does_not(self):
        g = self.iznos(p("ana", self.A, 5), p("ivo", self.B, 1))
        self.assertEqual((g["od"], g["do"], g["racuna"], sorted(g["h"]), g["strana"]), (580e6, 600e6, 2, ["ana", "ivo"], None))
        self.assertIsNone(self.iznos(p("ana", self.A, 5)))
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ana", self.B, 1)))

    def test_near_in_time_and_in_size(self):
        self.assertIsNone(self.iznos(p("ana", self.A, 9), p("ivo", self.B, 1)))
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B.replace("600", "700"), 1)))
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B.replace("in 24h", "in 12h"), 1)))          # another period
        self.assertIsNone(self.iznos(p("ana", self.A.replace("crypto", "Bitcoin"), 5), p("ivo", "$BTC liquidations: $600M in 24h", 1)))      # one coin

    def test_copies_are_one_voice(self):
        isti = self.A.replace("Over $580M", "Over $585M")
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", isti, 1)))                                         # the same text
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B + " via @ana", 1)))                         # names the other
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B, 1, qh="ana")))                             # quotes the other
        self.assertIsNone(self.iznos(p("ana", self.A + " (Coinalyze)", 5), p("ivo", self.B + " Coinalyze data.", 1)))  # one data house
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B, 1), skupine={"ana": "x", "ivo": "x"}))    # one group
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("coinglass_com", self.B, 1)))                             # the data site itself
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B, 1), izuzeti=["IVO"]))                      # a paid account
        self.assertIsNone(self.iznos(p("ana", self.A, 5), p("ivo", self.B, 1, i="77"), nestale={"77"}))               # a post that is gone

    def test_as_many_others_with_another_amount(self):
        dva = [p("ana", self.A, 5), p("ivo", self.B, 2)]
        self.assertIsNotNone(self.iznos(*dva, p("eva", "$900M liquidated in 24 hours. Ouch.", 1)))
        self.assertIsNone(self.iznos(*dva, p("eva", "$900M liquidated in 24 hours. Ouch.", 1), p("leo", "Total crypto liquidations at $1.4B in 24h, insane", 1.5)))

    def test_only_the_side_that_leads(self):
        manji = [p("ana", "$130M in crypto shorts liquidated in the past 24 hours", 3), p("ivo", "Shorts too: $135 million of crypto shorts gone, liquidated in 24h", 2)]
        self.assertEqual(self.iznos(*manji)["strana"], "short")
        self.assertIsNone(self.iznos(*manji, *[p(f"r{i}", LONGS[i], 1) for i in range(4)]))      # it would read as the whole


class Fondovi(unittest.TestCase):
    def test_one_day_of_the_bitcoin_funds(self):
        a = p("ana", "US spot Bitcoin ETFs saw $214M in net inflows on December 7.", 20)
        g = dan(a, p("ivo", "Bitcoin ETFs took in $213.9 million yesterday. Finally some buyers.", 3))["fondovi"]
        self.assertEqual((g["plus"], g["racuna"], tuple(g["datum"])), (True, 2, (12, 7)))
        self.assertIsNone(dan(a)["fondovi"])
        self.assertIsNone(dan(a, p("ivo", "Bitcoin ETFs saw $214M in net outflows yesterday.", 3))["fondovi"])       # in and out are not the same
        self.assertIsNone(dan(a, p("ivo", "Bitcoin ETFs took in $240 million yesterday.", 3))["fondovi"])            # one fixed number: must agree closely
        self.assertIsNone(dan(p("ana", "Bitcoin ETFs saw $214M of net inflows", 20), p("ivo", "Bitcoin ETFs took in $214 million, wow", 3))["fondovi"])   # no day named


class Dan(unittest.TestCase):
    def longs(self, n):
        return [p(f"l{i}", LONGS[i], 2) for i in range(n)]

    def shorts(self, n):
        return [p(f"s{i}", SHORTS[i], 2) for i in range(n)]

    OBA = ("Longs and shorts both got liquidated today.", "Both sides wiped out by this chop, everybody liquidated.", "Bulls and bears rekt in the same hour.",
           "Liquidated in both directions, what a mess.", "Longs & shorts liquidated within one hour. Nobody wins.", "Up and down, both sides got liquidated twice over.")

    def oba(self, n):
        return [p(f"o{i}", self.OBA[i], 2) for i in range(n)]

    def test_the_invented_posts_are_everybodys_own_words(self):
        for tt, s in ((LONGS, "long"), (SHORTS, "short"), (self.OBA, "obje")):
            self.assertEqual([X.procitaj(t)["likv"] for t in tt], [s] * len(tt))
            self.assertFalse([(a, b) for a in tt for b in tt if a != b and X.isti_tekst(a, b)])

    def test_five_accounts_and_a_lead_of_three(self):
        for a, b, stanje, vodi in ((4, 1, "vecina", "long"), (1, 4, "vecina", "short"), (4, 0, "premalo", "long"), (3, 2, "podijeljeno", "long"), (3, 3, "podijeljeno", None),
                                   (4, 2, "podijeljeno", "long"), (2, 4, "podijeljeno", "short"), (0, 0, "premalo", None)):
            d = dan(*self.longs(a), *self.shorts(b))
            self.assertEqual((d["long"], d["short"], d["stanje"], d["vodi"]), (a, b, stanje, vodi))

    def test_a_day_on_which_most_say_that_both_failed(self):
        d = dan(*self.longs(1), *self.shorts(1), *self.oba(6))
        self.assertEqual((d["obje"], d["stanje"]), (6, "obje"))
        for a, b, o, stanje in ((2, 1, 8, "obje"), (0, 0, 5, "obje"), (0, 0, 4, "premalo"), (9, 2, 1, "vecina"), (6, 0, 5, "vecina"), (5, 0, 12, "obje"), (5, 1, 5, "podijeljeno"), (4, 0, 2, "podijeljeno"), (3, 0, 3, "podijeljeno")):
            self.assertEqual(X._stanje(a, b, o)[0], stanje, (a, b, o))                                                 # 5 of 17 are not "mostly", however far the third is

    def test_one_misread_post_does_not_turn_the_day(self):
        for a, b in ((4, 1), (5, 2), (8, 5)):
            self.assertGreater(a - 1, b + 1 - 1)                   # one voice from the leader to the other side: still not behind
            self.assertNotEqual(X._stanje(a - 1, b + 1)[1], "short")

    def test_an_account_is_one_voice(self):
        d = dan(p("ana", "Longs got wiped out.", 9), p("ana", "Now shorts got liquidated too.", 1), p("ivo", "Longs got wiped out.", 3), p("eva", "gm", 3),
                skupine={"ivo": "x"})
        self.assertEqual((d["long"], d["short"], d["racuna"], d["objava"]), (1, 1, 3, 4))                             # the newest word of an account counts
        self.assertEqual(dan(p("ana", LONGS[0], 3), p("Ivo", LONGS[1], 2), skupine={"ana": "1", "ivo": "1"})["long"], 1)
        self.assertEqual(dan(p("ana", LONGS[0], 3), p("ANA", LONGS[1], 2))["long"], 1)
        d = dan(p("ana", LONGS[0], 5), p("ana", "$300M liquidated in 24 hours", 1), p("ivo", self.oba(1)[0]["text"], 5), p("ivo", SHORTS[1], 9))
        self.assertEqual((d["long"], d["short"], d["obje"], d["nije"]), (1, 1, 0, 0))                                 # a later post that says less does not take it back

    def test_a_copy_is_no_second_voice(self):
        """The review of 28.12.: five accounts with the same post gave "Tako kažu svi računi koji su o tome pisali, njih 5"."""
        T = "Crypto longs got absolutely destroyed tonight, everything over leveraged was liquidated."
        d = dan(*[p(f"k{i}", T.replace("tonight", "tonight" + "!" * i), 5 - i / 2) for i in range(5)])
        self.assertEqual((d["long"], d["stanje"], d["objave"][0][1], d["racuna"]), (1, "premalo", "k0", 5))           # the oldest stays
        self.assertEqual(dan(p("prvi", T, 6), *[p(f"l{i}", LONGS[i] + " via @prvi", 4) for i in range(4)])["long"], 1)
        self.assertEqual(dan(p("prvi", T, 6), *[p(f"l{i}", LONGS[i], 4, qh="Prvi") for i in range(4)])["long"], 1)
        self.assertEqual(dan(*[p(f"l{i}", LONGS[i] + " (Coinalyze)", 4) for i in range(5)])["long"], 1)                 # all of them one data house
        d = dan(p("prvi", T, 6), p("ivo", LONGS[3], 9), p("ivo", T, 2), p("eva", SHORTS[1], 3, qh="prvi"))
        self.assertEqual((d["long"], d["short"]), (2, 1))                                                             # his own older post counts; to quote somebody and say the other thing is no copy
        self.assertEqual(dan(p("a", "$310M liquidated in the past 24 hours across the whole market", 5), p("b", "$312M liquidated in the past 24 hours across the whole market", 2))["nije"], 1)

    def test_the_stock_sentence_of_news_accounts_is_no_copy(self):
        """"liquidated in the last 24 hours" is how all of them write; only an author's own words make a copy, and those also when somebody adds a few."""
        vijesti = ("JUST IN: $300,000,000 worth of crypto longs liquidated in the past 24 hours.", "Over $300M in long positions liquidated in the past 24 hours.", "$300,000,000 in longs liquidated in the last 24 hours.",
                   "JUST IN: $310 million in longs liquidated in the last 24 hours.", "BREAKING: Over $300 million in crypto longs have been liquidated in the last 24 hours", "Bitcoin drops under $47K, $300M in longs liquidated in the past 24 hours",
                   "$290M of longs liquidated in 24 hours. Stay safe.", "Crypto liquidations top $300M in 24 hours as Bitcoin falls below $47,000, with longs making up 80%.")
        self.assertEqual(dan(*[p(f"v{i}", t, 9 - i) for i, t in enumerate(vijesti)])["long"], len(vijesti))
        self.assertEqual(dan(*[p(f"v{i}", f"${300 + i}M in longs liquidated in the past 24 hours.", 9 - i) for i in range(5)])["long"], 1)       # the same sentence, word for word
        T = "Crypto longs got absolutely destroyed tonight, everything over leveraged was liquidated."
        self.assertEqual(dan(p("prvi", T, 5), p("drugi", T + " What a time to be alive, my friends, see you all tomorrow at the usual place and hour.", 3))["long"], 1)

    def test_accounts_that_do_not_say_whose(self):
        tt = ("$319M liquidated from the crypto market in the past 24 hours.", "Total liquidations: $322M in 24h.", "81,402 traders got liquidated since yesterday.", "So many liquidations today, wow.", "$90M liquidated in one hour as Bitcoin slips.")
        d = dan(*[p(f"n{i}", t, 2) for i, t in enumerate(tt)], *self.longs(2), *[p(f"x{i}", "gm", 3) for i in range(9)])
        self.assertEqual((d["nije"], d["long"], d["stanje"], d["racuna"]), (5, 2, "premalo", 16))
        self.assertEqual(sorted(o[3] for o in d["objave"]), ["?"] * 5 + ["long"] * 2)                                   # each with its link

    def test_who_does_not_count(self):
        posts = [p("ana", LONGS[0], 3, i="1"), p("binance", LONGS[1], 3), p("placeni", LONGS[2], 3), p("ivo", LONGS[3], 25)]
        self.assertEqual(dan(*posts, izuzeti=["Placeni"])["long"], 1)                                                  # an exchange, a paid account, an old post
        self.assertEqual(dan(*posts, izuzeti=["placeni"], nestale={"1"})["long"], 0)


class Dokaz(unittest.TestCase):
    def test_no_post_no_number(self):
        posts = [p("ana", Brojke.A, 5, i="1"), p("ivo", Brojke.B, 1, i="2")]
        g = dan(*posts)["iznos"]
        self.assertTrue(X.dokaz(g, posts))
        self.assertFalse(X.dokaz(g, posts[:1]))
        self.assertFalse(X.dokaz(g, [posts[0], {**posts[1], "text": "gm"}]))
        self.assertFalse(X.dokaz({**g, "ids": ["1", "3"]}, posts))
        self.assertFalse(X.dokaz({**g, "od": 700e6, "do": 800e6}, posts))
        self.assertFalse(X.dokaz(None, posts))


class SBazom(unittest.TestCase):
    """An empty makroinf.db and a likvidacije/ whose database does not exist yet."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.velika = os.path.join(d.name, "likvidacije.db")                                  # the charts' own database (likvidacije/podaci.db_path)
        env = mock.patch.dict(os.environ, {"MAKROINF_DB": os.path.join(d.name, "makroinf.db"), "LIKVIDACIJE_DB": self.velika})
        env.start()
        self.addCleanup(env.stop)
        self.con = store.connect()
        self.addCleanup(self.con.close)
        self.n = 0

    def objava(self, h, text, sati=2.0, t=T0):
        self.n += 1
        self.con.execute("INSERT OR IGNORE INTO accounts (handle, status) VALUES (?, 'aktivan')", (h,))
        self.con.execute("INSERT INTO tweets (id, handle, ts, text) VALUES (?,?,?,?)", (str(self.n), h, int(t - sati * H), text))
        self.con.commit()
        return str(self.n)

    def citano(self, t=T0, h="ana"):
        self.con.execute("INSERT OR REPLACE INTO daily_fetch VALUES (?,?,?)", (h, t, 1))
        self.con.commit()

    def dan_na_rast(self, t=T0):
        ids = [self.objava(f"r{i}", LONGS[i], t=t) for i in range(6)]
        self.objava("ana", Brojke.A, 5, t)
        self.objava("ivo", Brojke.B, 1, t)
        self.citano(t)
        return ids


class Baza(SBazom):
    def test_a_row_for_a_reading(self):
        self.dan_na_rast()
        log = []
        d = X.run(self.con, T0 + 600, log=log.append)
        self.assertEqual((d["t"], d["long"], d["stanje"], d["racuna"]), (T0, 6, "vecina", 8))
        self.assertIn("8 računa, oklade na rast 6, na pad 0, i jedne i druge 0, nejasno 2 (vecina), iznos da", log[0])     # two wrote only how much; all that decides whether a day is clear can be followed
        self.assertIsNone(X.run(self.con, T0 + 1200, log=lambda *_: None))                                            # nothing new was read
        x = X.load(T0 + 2 * H, self.con)
        self.assertEqual((x["long"], x["iznos"]["racuna"], x["staro"], x["prije"]), (6, 2, False, None))
        self.assertTrue(X.load(T0 + 31 * H, self.con)["staro"])

    def test_half_a_reading_waits(self):
        self.dan_na_rast()
        self.assertIsNone(X.run(self.con, T0 + 600, ostalo=80, log=lambda *_: None))
        self.assertIsNotNone(X.run(self.con, T0 + 4 * H, ostalo=80, log=lambda *_: None))                             # the rest does not come: with what is here

    def test_nothing_from_an_old_or_no_reading(self):
        self.assertIsNone(X.run(self.con, T0, log=lambda *_: None))
        self.assertIsNone(X.load(T0, self.con))
        self.citano(T0 - 40 * H)
        self.assertIsNone(X.run(self.con, T0, log=lambda *_: None))

    def test_a_post_that_is_gone_leaves_the_page(self):
        ids = self.dan_na_rast()
        X.run(self.con, T0 + 600, log=lambda *_: None)
        for i in ids[:4] + ["7"]:
            self.con.execute("INSERT INTO deletions (id, handle, state) VALUES (?, 'x', 'confirmed_deleted')", (i,))
        x = X.load(T0 + H, self.con)
        self.assertEqual((x["long"], x["nije"], x["stanje"], x["iznos"], len(x["objave"])), (2, 1, "premalo", None, 3))

    def test_the_big_accounts_of_the_charts_count_too(self):
        self.dan_na_rast()
        self.assertEqual(X.run(self.con, T0 + 600, log=lambda *_: None)["long"], 6)
        with sqlite3.connect(self.velika) as c:
            c.execute("CREATE TABLE objave (id TEXT PRIMARY KEY, racun TEXT, ts INTEGER, odgovor INTEGER, tekst TEXT, procitano INTEGER)")
            c.execute("CREATE TABLE prolazi (ts INTEGER PRIMARY KEY, dan TEXT, ok INTEGER, objava INTEGER, novih INTEGER, usd REAL, greska TEXT)")
            c.execute("INSERT INTO objave VALUES ('v1', 'veliki', ?, 0, 'Longs got wiped out.', 1)", (T0 - H,))
            c.execute("INSERT INTO objave VALUES ('1', 'R0', ?, 0, 'Longs got wiped out again.', 1)", (T0 - 2 * H,))    # the same post in both: once
            c.execute("INSERT INTO prolazi VALUES (?, 'd', 1, 2, 2, 0.02, NULL)", (T0 + 2 * H,))
        c.close()
        self.assertEqual(X.run(self.con, T0 + 3 * H, log=lambda *_: None)["long"], 7)                                  # counted again after they were asked
        self.assertIsNone(X.run(self.con, T0 + 4 * H, log=lambda *_: None))
        self.assertEqual(X.load(T0 + 4 * H, self.con)["long"], 7)

    def test_whose_voice_an_account_is(self):
        """The groups makroinf found by itself, and the two accounts the charts count as one: in any spelling, and joined when they share an account."""
        store.kv(self.con, "klasteri", {"Ana": 7, "ivo": 7, "eva": 3})
        self.con.commit()
        s = X._skupine(self.con)
        self.assertEqual((s["ana"] == s["ivo"], s["ana"] == s["eva"], s["cryptoreviewing"] == s["sarmad_crypto"], s["eva"] == s["cryptoreviewing"]), (True, False, True, False))
        store.kv(self.con, "klasteri", {"Sarmad_Crypto": 7, "ivo": 7})
        s = X._skupine(self.con)
        self.assertEqual(len({s[h] for h in ("ivo", "sarmad_crypto", "cryptoreviewing")}), 1)
        for i, h in enumerate(("CryptoReviewing", "Sarmad_Crypto", "IVO", "eva")):
            self.objava(h, LONGS[i])
        self.citano()
        d = X.run(self.con, T0 + 600, log=lambda *_: None)
        self.assertEqual((d["long"], d["racuna"]), (2, 4))

    def test_a_day_of_both_sides_stays_one_when_it_is_read_again(self):
        for i, t in enumerate(Dan.OBA):
            self.objava(f"o{i}", t)
        self.objava("ana", LONGS[0])
        self.citano()
        self.assertEqual(X.run(self.con, T0 + 600, log=lambda *_: None)["stanje"], "obje")
        x = X.load(T0 + H, self.con)
        self.assertEqual((x["stanje"], x["obje"], x["long"]), ("obje", 6, 1))

    def test_the_unclear_ones_are_counted_again_too(self):
        ids = [self.objava(f"n{i}", t) for i, t in enumerate(("$319M liquidated from the crypto market in the past 24 hours.", "So many liquidations today, wow."))]
        self.citano()
        self.assertEqual(X.run(self.con, T0 + 600, log=lambda *_: None)["nije"], 2)
        self.con.execute("INSERT INTO deletions (id, handle, state) VALUES (?, 'x', 'confirmed_deleted')", (ids[0],))
        x = X.load(T0 + H, self.con)
        self.assertEqual((x["nije"], len(x["objave"])), (1, 1))

    def test_rows_stay_and_the_last_clear_day_is_known(self):
        self.dan_na_rast()
        X.run(self.con, T0 + 600, log=lambda *_: None)
        self.objava("ana", "gm", 1, T0 + D)
        self.citano(T0 + D)
        X.run(self.con, T0 + D + 600, log=lambda *_: None)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM xpise_d").fetchone()[0], 2)
        x = X.load(T0 + D + H, self.con)
        self.assertEqual((x["stanje"], x["prije"]), ("premalo", [T0, "long"]))

    def test_the_history_is_made_once_and_only_from_full_days(self):
        t = X.calendar.timegm((*X.POVIJEST_OD, 0, 0, 0)) + D
        for i in range(X.PUN_DAN):
            self.objava(f"h{i}", LONGS[i] if i < 6 else "gm", 3, t)
        self.objava("ana", "gm", 3, t + D)
        self.assertEqual(X.povijest(self.con, T0, log=lambda *_: None), 1)
        self.assertEqual(X.povijest(self.con, T0, log=lambda *_: None), 0)


class Stranica(unittest.TestCase):
    def d(self, a=0, b=0, obje=0, N=64, iznos=False, fond=None, nije=0, **kw):
        ps = [[f"{i}", f"racun{i}", T0 - H, s] for i, s in enumerate(["long"] * a + ["short"] * b + ["obje"] * obje + ["?"] * nije)]
        st, vodi = X._stanje(a, b, obje)
        g = {"od": 2.81e9, "do": 3e9, "sredina": 2.9e9, "plus": True, "racuna": 2, "h": ["ana", "ivo"], "ids": ["901", "902"], "tss": [T0 - 3 * H, T0 - H],
             "ts0": T0 - 3 * H, "ts1": T0 - H}
        return {"t": T0, "racuna": N, "objava": 300, "long": a, "short": b, "obje": obje, "nije": nije, "stanje": st, "vodi": vodi, "objave": ps, "prije": None, "staro": False,
                "iznos": {**g, "strana": None, "drugi": 0} if iznos else None,
                "fondovi": {**g, "od": 281.7e6, "do": 282e6, "sredina": 281.9e6, "plus": fond > 0, "datum": [12, 24]} if fond else None, **kw}

    def test_the_sentences(self):
        for d, hr, en in ((self.d(9, 2, 1), "Računi na X-u pišu da su najviše propadale oklade na rast. Tako kaže 9 od 12 računa koji su o tome pisali.",
                           "Accounts on X write that mostly bets on a rise failed. 9 of the 12 accounts that wrote about it say so."),
                          (self.d(0, 5), "Računi na X-u pišu da su propadale oklade na pad. Tako kažu svi računi koji su o tome pisali, njih 5.",
                           "Accounts on X write that bets on a fall failed. All 5 accounts that wrote about it say so."),
                          (self.d(3, 2), "Računi na X-u ne slažu se čije su oklade propale: 3 kažu na rast, a 2 na pad.",
                           "Accounts on X do not agree on whose bets failed: 3 say bets on a rise and 2 say bets on a fall."),
                          (self.d(4, 1, 5), "Računi na X-u ne slažu se čije su oklade propale: 4 kažu na rast, 1 na pad, a 5 i jedne i druge.",
                           "Accounts on X do not agree on whose bets failed: 4 say bets on a rise, 1 says bets on a fall and 5 say both."),
                          (self.d(0, 3, 3), "Računi na X-u ne slažu se čije su oklade propale: 3 kažu na pad, a 3 i jedne i druge.", "Accounts on X do not agree on whose bets failed: 3 say bets on a fall and 3 say both."),
                          (self.d(2, 1, 8), "Računi na X-u pišu da su propadale i oklade na rast i oklade na pad. Tako kaže 8 od 11 računa koji su o tome pisali.",
                           "Accounts on X write that both bets on a rise and bets on a fall failed. 8 of the 11 accounts that wrote about it say so."),
                          (self.d(0, 0, 6), "Računi na X-u pišu da su propadale i oklade na rast i oklade na pad. Tako kažu svi računi koji su o tome pisali, njih 6.",
                           "Accounts on X write that both bets on a rise and bets on a fall failed. All 6 accounts that wrote about it say so."),
                          (self.d(1), "Premalo podataka: čije su oklade propale piše samo 1 od 64 računa.", "Too little data: only 1 of 64 accounts writes whose bets failed."),
                          (self.d(2, 1), "Premalo podataka: čije su oklade propale pišu samo 3 od 64 računa.", "Too little data: only 3 of 64 accounts write whose bets failed."),
                          (self.d(2, 1, nije=4), "Premalo podataka: čije su oklade propale pišu samo 3 od 64 računa.", "Too little data: only 3 of 64 accounts write whose bets failed."),
                          (self.d(nije=5, N=65), "O propalim okladama piše 5 od 65 računa, ali iz objava nije jasno čije su bile.",
                           "5 of 65 accounts write about failed bets, but the posts do not make clear whose they were."),
                          (self.d(nije=2), "O propalim okladama pišu 2 od 64 računa, ali iz objava nije jasno čije su bile.", "2 of 64 accounts write about failed bets, but the posts do not make clear whose they were."),
                          (self.d(), "Mirno na X-u: u objavama 64 računa nismo našli da netko piše o propalim okladama s posuđenim novcem.",
                           "Quiet on X: in the posts of 64 accounts we found nobody writing about failed bets with borrowed money."),
                          (self.d(N=12), "Podaci se još skupljaju.", "Data is still being collected.")):
            self.assertEqual((S.recenice(d, "hr")["glavna"], S.recenice(d, "en")["glavna"]), (hr, en))

    def test_quiet_only_when_nobody_wrote(self):
        """The review of 28.12.: five accounts wrote how much failed, the page said "Mirno na X-u: ... nismo našli da netko piše"."""
        for nije in range(4):
            for lang, mirno in (("hr", "Mirno na X-u"), ("en", "Quiet on X")):
                b = S.blok(lang, self.d(nije=nije), iznos=False, fondovi=False)
                self.assertEqual(mirno in b, not nije)
                self.assertEqual(b.count("<a "), nije)
                self.assertEqual(S.T[lang]["nije"] in b, bool(nije))

    def test_amounts_are_what_they_write(self):
        s = S.recenice(self.d(9, 2, iznos=True, fond=-1), "hr")
        self.assertEqual(s["iznos"].replace("\u00a0", " "), "Najmanje 2 računa pišu da su u 24 sata propale oklade s posuđenim novcem vrijedne od 2,8 do 3 mlrd. $.")
        self.assertEqual(s["fond"].replace("\u00a0", " "), "Računi na X-u pišu da se preko američkih fondova za Bitcoin 24.12. više prodavalo nego kupovalo. "
                                                           "Najmanje 2 računa pišu da je izašlo oko 282 mil. $ više nego što je ušlo.")
        self.assertEqual(S.recenice(self.d(fond=1), "en")["fond"], "Accounts on X write that on 24 December more was bought than sold through the US Bitcoin funds. At least 2 accounts write that about $282M more came in than went out.")
        for lang, tko in (("hr", "Računi na X-u pišu"), ("en", "Accounts on X write")):                                     # the line of the row: never as our own fact
            for f in (1, -1):
                self.assertTrue(S.fond_red(lang, self.d(fond=f)).startswith(tko))
                self.assertIn("24", S.fond_red(lang, self.d(fond=f)))                                      # and never without its day
        self.assertEqual([S._novac(x, "en") for x in (7.9e6, 58e6, 515e6, 996e6, 1.05e9, 12.3e9)], ["$7.9M", "$58M", "$520M", "$1B", "$1.1B", "$12B"])

    def test_the_block(self):
        for lang in ("hr", "en"):
            b = S.blok(lang, self.d(9, 2, iznos=True, fond=1))
            for href in re.findall(r'href="([^"]+)"', b):
                self.assertRegex(href, r"^https://x\.com/\w+/status/\d+$")
            self.assertEqual(b.count("<a "), b.count('rel="nofollow noopener"'))
            self.assertIn(S.T[lang]["nismo"], b)
            self.assertLess(b.index("<p class=xp-g>"), b.index("<details"))                                          # the conclusion before the numbers
            self.assertNotIn("racun0", re.sub(r"(?s)<details.*", "", b))                                              # names only in the closed part
            self.assertNotRegex(b, r"(?i)coinglass|binance|farside|sosovalue|apify|\{|\bNone\b")
        self.assertEqual((S.blok("hr", {}), S.redak("hr", {})), ("", ("", "")))

    def test_in_a_row_with_other_blocks_it_has_its_own_heading(self):
        for lang, w in (("hr", "Čije su oklade propale"), ("en", "Whose bets failed")):
            d = self.d(9, 2)
            for b in (S.blok(lang, d, iznos=False, fondovi=False, naslov=True), S.javno(lang, d)):
                self.assertTrue(b.startswith(f"<section class='msc xp-d' id=g-cije><h3 class=xp-h>{w}</h3><p class=xp-g>"), b[:90])
                self.assertTrue(b.endswith("</section>"))
            b = S.blok(lang, d, iznos=False, fondovi=False, naslov=True)
            self.assertNotIn(S.T[lang]["sto_je"], b)                                                                  # the row has said above what a failed bet is
            self.assertIn(S.T[lang]["sto_je"], S.blok(lang, d))
            self.assertEqual(S.blok(lang, {}, naslov=True), "")                                                       # nothing was read: no heading over nothing

    def test_each_reader_has_his_own_clock(self):
        d = self.d(9, 2, t=X.calendar.timegm((2026, 12, 28, 23, 30, 0)))
        self.assertIn("u 24 sata do 29.12. 00:30.", S.blok("hr", d))                                                  # Zagreb
        self.assertIn("in the 24 hours to 28 Dec 23:30 UTC.", S.blok("en", d))

    def test_what_stands_under_the_sentence(self):
        """What is counted, whose words it is, and that agreement proves nothing: that only on a day when they agree, and of a number only where one stands above."""
        for lang in ("hr", "en"):
            t = S.T[lang]
            for d, slazu in ((self.d(9, 2, 1), True), (self.d(0, 0, 6), True), (self.d(4, 3), False), (self.d(1), False), (self.d(nije=3), False)):
                for b in (S.blok(lang, d, iznos=False, fondovi=False, naslov=True), S.javno(lang, d)):
                    if b:
                        b = b.partition("<details")[0]
                        self.assertEqual([t[k] in b for k in ("kopije", "nismo", "kamo", "slazu", "ista")], [True, True, True, slazu, False])
            for b in (S.fond_blok(lang, self.d(fond=1)), S.blok(lang, self.d(1, iznos=True)), S.blok(lang, self.d(4, 3, fond=1))):
                self.assertEqual([t[k] in b for k in ("nismo", "ista", "slazu")], [True, True, False])
        self.assertIn("mi to nismo provjerili. To ne govori kamo ide cijena.", S.blok("hr", self.d(4, 3)))              # a whole sentence, also where nothing about agreement stands before it
        self.assertNotRegex(S.T["hr"]["slazu"], "istu brojku")                                                      # no "the same number" where none stands

    def test_on_a_quiet_day_there_is_nothing_that_we_did_not_check(self):
        for lang in ("hr", "en"):
            self.assertNotIn(S.T[lang]["nismo"], S.blok(lang, self.d()))
            self.assertNotIn(S.T[lang]["kopije"], S.blok(lang, self.d()))
            self.assertIn(S.T[lang]["nismo"], S.blok(lang, self.d(1)))
            self.assertIn(S.T[lang]["nismo"], S.blok(lang, self.d(fond=1)))

    def test_beside_the_charts_and_the_funds_in_their_row(self):
        d = self.d(9, 2, iznos=True, fond=1)
        for lang in ("hr", "en"):
            b, f = S.blok(lang, d, iznos=False, fondovi=False), S.fond_blok(lang, d)
            self.assertNotIn("$", b)
            self.assertNotIn("anaizm", b)
            self.assertEqual(b.count("<a "), 11)
            self.assertIn("282", f)
            self.assertEqual(f.count("<a "), 2)
            self.assertIn(S.T[lang]["nismo"], f)
            self.assertEqual(S.fond_blok(lang, self.d(9, 2)), "")
            self.assertEqual(S.fond_blok(lang, {}), "")
            self.assertNotRegex(S.recenice(d, lang, iznos=False)["glavna"] + S.recenice(d, lang, iznos=False)["iznos"], r"\$")
        self.assertIn("282", S.kol(d, iznos=False))                                                                   # /kol beside the charts: funds yes, amount no
        self.assertNotIn("mlrd.", S.kol(d, iznos=False))

    def test_the_row_and_its_block_do_not_say_it_twice(self):
        for lang in ("hr", "en"):
            for d in (self.d(9, 2, 1), self.d(0, 5), self.d(3, 2), self.d(1), self.d()):
                red, b = S.redak(lang, d)
                self.assertTrue(red.endswith("."), red)
                self.assertNotIn(red, b)
                self.assertIn(red, S.recenice(d, lang)["glavna"])

    def test_a_long_list_is_cut_and_says_so(self):
        b = S.blok("hr", self.d(20))
        self.assertEqual(b.count("<a "), S.NAJVISE_OBJAVA)
        self.assertIn("oklade na rast · 20<", b)
        self.assertIn("i još 8", b)

    def test_an_old_reading_says_nothing_about_today(self):
        d = self.d(9, 2, iznos=True, fond=1, staro=True)
        with mock.patch.object(xsvjeze, "napomena", lambda *a, **k: "Zadnje objave s X-a: 19.12."):
            self.assertEqual(re.sub("<[^>]+>", "", S.blok("hr", d)), "Zadnje objave s X-a: 19.12.")
            self.assertEqual(S.redak("hr", d)[0], "Zadnje objave s X-a: 19.12.")
        self.assertEqual((S.sada("hr", d), S.javno("en", d), S.fond("hr", d)), ("", "", ""))
        with mock.patch.object(xsvjeze, "napomena", lambda *a, **k: ""):                                              # posts arrive, only the counting stands still
            self.assertEqual(S.redak("hr", d)[0], f"Objave smo zadnji put brojili {xsvjeze.dan(T0)}")
            self.assertEqual(S.redak("en", d)[0], f"We last counted the posts on {xsvjeze.dan(T0, 'en')}.")

    def test_the_last_clear_day(self):
        ponoc = X.calendar.timegm((2026, 12, 18, 0, 0, 0))                                                            # the 24 hours of 17 December (UTC)
        d = self.d(1, t=X.calendar.timegm((2026, 12, 28, 5, 0, 0)), prije=[ponoc, "short"])
        self.assertEqual(S.recenice(d, "hr")["prije"], "Zadnji jasan dan bio je 17.12.: većina onih koji su o tome pisali rekla je da propadaju oklade na pad.")
        self.assertEqual(S.recenice(d, "en")["prije"], "The last clear day was 17 Dec: most of those who wrote about it said that bets on a fall were failing.")
        self.assertIn("Zadnji jasan dan bio je", S.blok("hr", self.d(1, prije=[T0 - 9 * D, "short"])))
        self.assertNotIn("Zadnji jasan dan", S.blok("hr", self.d(1, prije=[T0 - 60 * D, "short"])))
        self.assertNotIn("Zadnji jasan dan", S.blok("hr", self.d(9, prije=[T0 - 9 * D, "short"])))

    def test_the_public_sentence(self):
        for lang in ("hr", "en"):
            j = S.javno(lang, self.d(9, 2, iznos=True, fond=1))
            self.assertIn(S.T[lang]["nismo"], j)
            self.assertIn(S.T[lang]["kopije"], j)
            self.assertNotRegex(j, r"\$|@|https?:|racun0|<a ")                                                        # no amount, no account, no post
            self.assertEqual((S.javno(lang, self.d(1)), S.javno(lang, self.d(nije=9))), ("", ""))
        self.assertNotIn("..", S.javno("hr", self.d(9, 2)))

    def test_only_a_clear_day_is_news(self):
        self.assertTrue(S.sada("hr", self.d(9, 2)))
        for d in (self.d(), self.d(1), self.d(3, 3), self.d(1, 1, 8), self.d(nije=9)):
            self.assertEqual(S.sada("hr", d), "")

    def test_on_the_first_screen_the_sentence_stands_alone(self):
        """The review of 28.12.: under "Sada" it named no day, although a reading can be thirty hours old, and not that these are bets with borrowed money."""
        t = X.calendar.timegm((2026, 12, 27, 5, 0, 0))
        for d, hr, en in ((self.d(9, 2, 1, t=t), "Računi na X-u pišu da su propadale oklade s posuđenim novcem, najviše one na rast. Tako kaže 9 od 12 računa koji su o tome pisali (objave do 27.12.).",
                           "Accounts on X write that bets with borrowed money failed, mostly those on a rise. 9 of the 12 accounts that wrote about it say so (posts up to 27 Dec)."),
                          (self.d(0, 5, t=t), "Računi na X-u pišu da su propadale oklade na pad s posuđenim novcem. Tako kažu svi računi koji su o tome pisali, njih 5 (objave do 27.12.).",
                           "Accounts on X write that bets on a fall with borrowed money failed. All 5 accounts that wrote about it say so (posts up to 27 Dec).")):
            self.assertEqual((S.sada("hr", d), S.sada("en", d)), (hr, en))

    def test_both_languages_on_the_influencer_page(self):
        h = S.kol(self.d(9, 2))
        self.assertIn('<div class="zk-hr" lang=hr translate=no>', h)
        self.assertIn('<div class="zk-en" lang=en translate=no>', h)
        self.assertEqual(S.kol({}), "")
        hr, en = h.split('<div class="zk-en"')
        self.assertIn(S.T["hr"]["kol"], hr)                                                                           # the heading too: nobody translates it later
        self.assertIn(S.T["en"]["kol"], en)
        self.assertNotRegex(re.sub("<[^>]+>|<style.*", " ", en), "[čćžšđ]")

    def test_switched_off_it_is_nowhere_on_that_place(self):
        """makrosit/izvori.json: a 0 for x. The app and the public page are asked for separately."""
        from tests import prekidaci
        with mock.patch.object(X, "load", lambda *a, **k: self.d(9, 2, iznos=True, fond=1)):
            app = lambda: [S.blok("hr"), S.blok("hr", naslov=True), S.redak("hr")[0], S.sada("hr"), S.kol(), S.fond("hr"), S.fond_red("hr"), S.fond_blok("hr")]      # noqa: E731
            for a, j in ((1, 1), (0, 1), (1, 0), (0, 0)):
                with prekidaci.samo(x={"app": a, "javno": j}):
                    self.assertEqual([bool(x) for x in app()], [bool(a)] * 8)
                    self.assertEqual(bool(S.javno("hr")), bool(j))


class Spojeno(SBazom):
    """From the stored posts to the four places, through the modules that draw them."""

    def setUp(self):
        super().setUp()
        xsvjeze._CACHE.clear()
        self.addCleanup(xsvjeze._CACHE.clear)
        self.sada = int(time.time()) - H

    def test_the_round_counts_after_the_reading(self):
        from makroinf import fetch, run
        store.kv(self.con, "pilot_twapi_done", "1")
        self.con.commit()
        with mock.patch.object(fetch, "incremental", return_value={"left": 7}), mock.patch.object(X, "run", side_effect=RuntimeError("x")) as r:
            out = run.krug(self.sada, lambda *_: None, budget_s=30, refresh_prices=False)                             # and its failure costs nothing
        self.assertEqual(r.call_args.args[1:3], (self.sada, 7))
        self.assertEqual(out["dnevno"], {"left": 7})

    def test_the_four_places(self):
        from makroinf import appviews
        from ui import makrosit, trzisteapp
        self.dan_na_rast(self.sada)
        X.run(self.con, self.sada + 60, log=lambda *_: None)
        hr, en = "Računi na X-u pišu da su propadale oklade na rast.", "Accounts on X write that bets on a rise failed."
        prazno = {"M": {"now": self.sada}, "hr": ({}, None), "en": ({}, None)}
        makro = trzisteapp.makro(prazno)
        red = makro[makro.index("id=g-likv"):makro.index("id=g-lev")]                                                            # with the charts of the lost bets, between the two
        self.assertEqual([re.search(r"class='msc (?:lq|xp-d)'", x)[0][11:-1] for x in red.split("<section ")[1:4]], ["lq", "xp-d", "lq"])
        self.assertIn(hr, red[red.index("id=g-cije"):])
        self.assertIn(en, makro)
        self.assertNotIn("g-pise", makro)
        self.assertIn(".xp-g{", makro)
        sada = trzisteapp.sada()
        self.assertIn('href="/trziste?v=makro#g-cije"', sada["en"][0])                                                          # to the block itself, not to the row that holds it
        self.assertIn("propadale oklade na rast s posuđenim novcem", sada["hr"][0])
        kol = appviews.overview_html()
        self.assertIn("id=\"makro-pise\"", kol)
        self.assertIn(hr, kol)
        for lang, recenica in (("hr", hr), ("en", en)):
            javna = makrosit.page(lang, prazno)
            self.assertIn(recenica, javna)
            dio = javna[javna.index("<section class='msc xp-d' id=g-cije>"):]
            dio = dio[:dio.index("</section>")]
            self.assertIn(recenica, dio)
            self.assertNotRegex(dio, "580|x.com")                                                                  # the public page: counts only

    def test_the_same_posts_say_the_same_in_both_blocks(self):
        """The review of 28.12.: six posts with an amount for each side. The count said "oklade na pad", the first chart, made of the same posts, "uglavnom oklada na rast"."""
        from likvidacije import podaci as P, posao as J
        from ui import trzisteapp
        tekstovi = [DVIJE[i] for i in (0, 4, 8, 11, 14, 15)]
        self.assertFalse([1 for i, a in enumerate(tekstovi) for b in tekstovi[i + 1:] if X.isti_tekst(a, b)])
        for krug, (a, b, sto) in enumerate((("$430M", "$98M", "rast"), ("$98M", "$430M", "pad"))):
            con = P.spoji()
            popis = [{"id": str(2100000000000000000 + 10 * krug + i), "racun": h, "ts": int(self.sada - (i + 2) * 1500), "odgovor": 0, "tekst": t.format(L=a, S=b, T="$528M")}
                     for i, (h, t) in enumerate(zip(P.postavke()["racuni"][1:7], tekstovi))]
            with con:
                con.execute("DELETE FROM objave")
                con.execute("DELETE FROM cinjenice")
                self.assertEqual(J.spremi(con, popis, self.sada)[0], 6)
                con.execute("INSERT OR REPLACE INTO prolazi VALUES (?,'x',1,6,6,0.02,NULL,?)", (self.sada, self.sada - 2 * D))
            con.close()
            self.citano(self.sada + krug)
            X.run(self.con, self.sada + 60, log=lambda *_: None)
            P._K.update(kljuc=None, v=None)
            self.addCleanup(P._K.update, kljuc=None, v=None)
            with mock.patch.object(P, "pocetak", return_value=[]), mock.patch.object(P, "kupljene", return_value={}):
                html = trzisteapp.makro({"M": {"now": self.sada}, "hr": ({}, None), "en": ({}, None)})
            red = re.sub(r"<[^>]+>|\s+", " ", html[html.index("id=g-likv"):html.index("id=g-lev")]).replace("  ", " ")
            self.assertIn(f"Računi na X-u pišu da su propadale oklade na {sto}. Tako kažu svi računi koji su o tome pisali, njih 6.", red)
            self.assertIn(f"528\u00a0milijuna dolara, uglavnom oklada na {sto}", red.replace("528 milijuna", "528\u00a0milijuna"))

    def test_a_quiet_or_unread_day(self):
        from ui import makrosit, trzisteapp
        prazno = {"M": {"now": self.sada}, "hr": ({}, None), "en": ({}, None)}
        self.assertNotIn("Računi na X-u pišu da su", makrosit.page("hr", prazno))
        for i in range(X.MIN_CITANO):
            self.objava(f"m{i}", "gm", t=self.sada)
        self.citano(self.sada)
        X.run(self.con, self.sada + 60, log=lambda *_: None)
        self.assertIn(f"Mirno na X-u: u objavama {X.MIN_CITANO} računa nismo našli", trzisteapp.makro(prazno))
        self.assertNotIn("Mirno na X-u", makrosit.page("hr", prazno))
        self.assertNotIn(S.T["hr"]["naslov"], trzisteapp.sada()["hr"][0])

    def test_the_audit_that_may_propose_does_not_see_it(self):
        from critic import deep
        self.assertTrue(deep.denied_table("xpise_d"))


class Odvojeno(unittest.TestCase):
    def test_only_pages_and_the_macro_round_read_it(self):
        smije = {"makroinf/run.py", "makroinf/appviews.py", "ui/xpisestr.py", "ui/trzisteapp.py", "ui/makrosit.py", "critic/deep.py"}
        for dir_, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in (".git", "tests", "node_modules", "__pycache__")]
            for f in files:
                put = os.path.relpath(os.path.join(dir_, f), ROOT)
                if f.endswith(".py") and put not in smije and put != "makroinf/xpise.py":
                    with open(os.path.join(dir_, f), encoding="utf-8", errors="replace") as fh:
                        self.assertNotRegex(fh.read(), r"\bxpise(?:str)?\b", put)

    def test_no_network_no_ai_no_exchange_table(self):
        with open(X.__file__, encoding="utf-8") as f:
            kod = f.read()
        self.assertNotRegex(kod, r"(?m)^\s*(?:import|from)\s+(?:urllib|requests|http|socket|openai|anthropic|makrosit|market)\b")
        self.assertNotRegex(kod, r"\bliq_h\b|\bliq_x\b|makrosit|likvkarta")


if __name__ == "__main__":
    unittest.main()
