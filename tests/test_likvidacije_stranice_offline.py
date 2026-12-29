"""The two charts of liquidations on the pages (28.12., ui/likvidacije.py; the numbers: tests/test_likvidacije_offline.py). Offline; the accounts, posts and
prices here are made up.

  Recenice    what the first sentence says, in both languages; the newest figure with its own hours
  Graf        the bars: heights, sides, lighter and "at least" marks, labels that do not touch, days without a post, the words of every day
  Slaganje    the words of a day never say something else than the posts listed under them
  Ljestvica   the ladder: the order, room between the lines, no text wider than a phone, who says it, reached and far levels
  Provjera    the words of our own check follow the one rule of the app
  Stranice    the public page and the app: place, words, links, colours, no network, empty / seed only / old data
  Redak       the row of the app with all it holds: the order, the headings, whose line stands in it, a source that is switched off
"""
import calendar
import datetime as dt
import os
import random
import re
import sys
import tempfile
import time
import unittest
from html import unescape
from html.parser import HTMLParser
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from likvidacije import podaci as P, slozi as S  # noqa: E402
from makroinf import xpise  # noqa: E402
from tests import prekidaci  # noqa: E402
from tests.test_likvidacije_offline import f, g, put  # noqa: E402
from ui import likvidacije as U, makro_hrpe, makrosit, trzisteapp, xpisestr  # noqa: E402

H, D = 3600, 86400
NOW = 1798459200                                       # 28 December 2026, 13:00 in Zagreb
HR = re.compile("[čćžšđČĆŽŠĐ]")
MIR = {"BTC": put((40 * 24, 50000), (30 * 24, 48000), (0, 48000)), "ETH": []}


def slozi(cinj, cij=None, citano=None, now=NOW):
    return P.slozi_sve(cinj, cij or MIR, now, citano)


def dani(*usd, strana="ukupno"):
    """Two accounts a day with the same amount in millions; usd[0] is today."""
    return [f(r, 24 * i + 1, u, strana) for i, u in enumerate(usd) if u for r in "ab"]


def tekst(html):
    html = re.sub(r"(?s)<(style|script|noscript)\b.*?</\1>", " ", html)
    return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))).replace("\u00a0", " ")


class Uravnotezen(HTMLParser):
    """Every opened element is closed, in order."""
    PRAZNI = {"br", "img", "input", "meta", "link", "line", "path", "circle", "rect", "hr"}

    def __init__(self, html):
        super().__init__()
        self.red, self.lose, self.id = [], [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.id += [v for k, v in attrs if k == "id"]
        if tag not in self.PRAZNI:
            self.red.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if tag in self.PRAZNI:
            return
        if not self.red or self.red.pop() != tag:
            self.lose.append((tag, self.getpos()))


class Recenice(unittest.TestCase):
    def kaze(self, cinj, lang="hr", **k):
        return U.recenica_dani(lang, slozi(cinj, **k)).replace("\u00a0", " ")

    def test_the_largest_day_and_the_newest_figure_against_a_usual_one(self):
        cc = dani(300, 310, 320, 330, 340, 350, 360, 370) + dani(*([None] * 9), 4400, strana="rast")
        self.assertEqual(self.kaze(cc), "Po objavama na X-u najviše ih je propalo 19. prosinca: barem 4,4 milijarde dolara, uglavnom oklada na rast. "
                                        "U 24 sata do danas u 12 h propalo je oko 300 milijuna dolara, otprilike kao i inače.")
        self.assertEqual(self.kaze(cc, "en"), "According to posts on X, the biggest day was December 19: at least $4.4 billion, mostly bets on a rise. "
                                              "In the 24 hours to today, 11:00 UTC, bets worth about $300 million failed, about as much as on a usual day.")

    def test_the_newest_figure_is_told_with_its_own_hours(self):
        """Never "today so far": what is read in the morning speaks mostly of yesterday (review of 28 Dec)."""
        usual = [g(r, f"{d}. 23:00", 330) for d in range(10, 27) for r in "ab"]
        jutro = dt.datetime(2026, 12, 28, 8, 15, tzinfo=S.ZG).timestamp()
        for x, hr, en in ((g("c", "28. 2:33", 723), "U 24 sata do danas u 2:33 propalo je oko 723 milijuna dolara, više nego običnog dana.", "In the 24 hours to today, 01:33 UTC, bets worth about $723 million failed, more than on a usual day."),
                          (g("c", "27. 23:31", 400, "pad", 4), "U 4 sata do jučer u 23:31 propalo je barem 400 milijuna dolara.", "In the 4 hours to yesterday, 22:31 UTC, bets worth at least $400 million failed."),
                          (g("c", "27. 23:00", 340, prozor=1), "U 1 sat do jučer u 23 h propalo je barem 340 milijuna dolara.", "In the hour to yesterday, 22:00 UTC, bets worth at least $340 million failed."),
                          (g("c", "28. 1:00", 100), "U 24 sata do danas u 1 h propalo je oko 100 milijuna dolara, manje nego običnog dana.", "In the 24 hours to today, 00:00 UTC, bets worth about $100 million failed, less than on a usual day.")):
            rekord = [g(r, "5. 23:00", 900) for r in "ab"]
            for lang, w in (("hr", hr), ("en", en)):
                t = self.kaze(usual + rekord + [x], lang, now=jutro)
                self.assertTrue(t.endswith(w), t)
        v = slozi(usual + [g("c", "28. 2:33", 723)], now=jutro)                                    # no bar for today in the morning: the figure is yesterday's
        self.assertEqual([d["usd"] for d in v["dani"][-2:]], [723e6, None])
        self.assertIn("28. prosinca još nema podatka Računi pišu o zadnja 24 sata, pa broj za danas obično stigne sutra ujutro.", tekst(U._dan("hr", v["dani"][-1], False)).replace("  ", " "))

    def test_the_newest_is_the_largest(self):
        self.assertEqual(self.kaze(dani(2000, 300, 310, 320, 330, 340, 350, 360), "hr"),
                         "Po objavama na X-u najviše ih je propalo u 24 sata do danas u 12 h, oko 2 milijarde dolara. Običan dan je oko 330 milijuna dolara.")
        self.assertEqual(self.kaze(dani(None, 2000), "en"), "According to posts on X, the biggest were the 24 hours to yesterday, 11:00 UTC: about $2 billion.")

    def test_beside_our_own_count_only_the_newest_figure(self):
        """29.12.: where silom/ stands beside it the row does not name the largest day of the posts; whose words they are and which hours stays, also when the newest is the largest or old."""
        for cinj, k, hr, en in (
                (dani(300, 310, 320, 330, 340, 350, 360, 370) + dani(*([None] * 9), 4400, strana="rast"), {}, "u 24 sata do danas u 12 h propale su oklade vrijedne oko 300 milijuna dolara, otprilike kao i inače.",
                 "bets worth about $300 million failed in the 24 hours to today, 11:00 UTC, about as much as on a usual day."),
                (dani(2000, 300, 310, 320, 330, 340, 350, 360), {}, "u 24 sata do danas u 12 h propale su oklade vrijedne oko 2 milijarde dolara, više nego običnog dana.",
                 "bets worth about $2 billion failed in the 24 hours to today, 11:00 UTC, more than on a usual day."),
                (dani(300, 400), {"now": NOW + 4 * D}, "u 24 sata do 28. prosinca u 12 h propale su oklade vrijedne oko 300 milijuna dolara. Zadnje objave su od 28. prosinca.",
                 "bets worth about $300 million failed in the 24 hours to December 28, 11:00 UTC. The last posts are from December 28.")):
            v = slozi(cinj, {"BTC": [], "ETH": []}, **k)
            for lang, pocetak, w in (("hr", "Po objavama na X-u ", hr), ("en", "According to posts on X, ", en)):
                self.assertEqual(U.red(lang, v, najveci=False).replace("\u00a0", " "), pocetak + w)
        self.assertEqual(U.recenica_dani("hr", slozi([]), najveci=False), U.TX["hr"]["nista"])

    def test_a_record_of_one_account_is_told_as_such(self):
        self.assertIn("oko 900 milijuna dolara (to piše samo jedan račun).", self.kaze(dani(300, 310) + [f("c", 24 * 5, 900)]))
        self.assertIn("about $900 million (only one account says so).", self.kaze(dani(300, 310) + [f("c", 24 * 5, 900)], "en"))

    def test_too_few_days_say_nothing_of_a_usual_one(self):
        self.assertEqual(self.kaze(dani(300, 400)), "Po objavama na X-u najviše ih je propalo jučer: oko 400 milijuna dolara. U 24 sata do danas u 12 h propalo je oko 300 milijuna dolara.")

    def test_no_amount_at_all(self):
        for lang in ("hr", "en"):
            v = slozi([])
            self.assertIn("30", U.recenica_dani(lang, v))
            self.assertEqual(U.graf_dana(lang, v), "")

    def test_numbers_in_words(self):
        for x, hr, en in ((1e9, "1 milijarda dolara", "$1 billion"), (2e9, "2 milijarde dolara", "$2 billion"), (5e9, "5 milijardi dolara", "$5 billion"),
                          (1.26e9, "1,3 milijarde dolara", "$1.3 billion"), (321e6, "321 milijun dolara", "$321 million"), (999.6e6, "1 milijarda dolara", "$1 billion"),
                          (412.4e6, "412 milijuna dolara", "$412 million")):
            self.assertEqual((U.rijecima(x, "hr"), U.rijecima(x, "en")), (hr.replace(" ", "\u00a0", 1), en.replace(" ", "\u00a0")))      # no line ends inside an amount
        self.assertEqual([U.iznos(x, "hr").replace("\u00a0", " ") for x in (4.36e9, 3e9, 319e6, 5.5e6)], ["4,4 mlrd. $", "3 mlrd. $", "319 mil. $", "5,5 mil. $"])
        self.assertEqual([U.iznos(x, "en") for x in (4.36e9, 3e9, 319e6, 5.5e6)], ["$4.4B", "$3B", "$319M", "$5.5M"])
        self.assertEqual((U._sati("hr", 1), U._sati("hr", 4), U._sati("hr", 12), U._sati("hr", .5), U._sati("en", 1)),
                         ("1\u00a0sat", "4\u00a0sata", "12\u00a0sati", "30 minuta", "1\u00a0hour"))


class Graf(unittest.TestCase):
    CC = (dani(300, 310, 320, 330, 340, 350, 360, 370) + dani(*([None] * 9), 2000, strana="rast") + [f("c", 24 * 12 + 1, 500), f("c", 24 * 14 + 1, 200, "pad", 4)]
          + [f("d", 24 * 16 + 1, 1100, id="x1"), f("e", 24 * 16 + 1, 400, id="x2"), f("g", 24 * 16 + 1, 700, id="x3")])

    def setUp(self):
        self.v = slozi(self.CC, citano=[(NOW - 25 * D, NOW)])
        self.html = {lang: U.graf_dana(lang, self.v) for lang in ("hr", "en")}

    def stupci(self, html):
        """[(x in %, top, bottom, sides, lighter)] of the bars."""
        out = []
        for lak, g in re.findall(r"<g( class=j)?>(.*?)</g>", html, re.S):
            dij = [(float(a), float(b), float(c)) for a, b, c in re.findall(r'(?:<svg|<rect class=\w+) x="([\d.]+)%" y="([\d.]+)" width="[\d.]+%" height="([\d.]+)"', g)]
            out.append((dij[0][0], min(y for _x, y, _h in dij), max(y + h for _x, y, h in dij), re.findall(r"class=(rast|pad|nije)", g), bool(lak)))
        return out

    def test_a_bar_for_every_day_with_an_amount_and_none_for_the_others(self):
        for html in self.html.values():
            ss = self.stupci(html)
            ima = [d for d in self.v["dani"] if d["usd"]]
            self.assertEqual(len(ss), len(ima))
            naj = max(d["usd"] for d in ima)
            for (x, y0, y1, strane, lak), d in zip(ss, ima):
                i = self.v["dani"].index(d)
                self.assertAlmostEqual(x, (i + .11) * 100 / 30, places=1)
                self.assertAlmostEqual(y1, U.VRH + U.PLOHA, delta=.2)                            # every bar stands on the ground
                self.assertAlmostEqual((y1 - y0) / U.PLOHA, d["usd"] / naj, delta=.02)           # and is as high as its amount
                self.assertEqual(lak, d["jedan"])
                self.assertEqual([k for k in ("rast", "pad", "nije") if d[k]] if len(strane) > 1 else strane, strane)
            self.assertEqual(html.count("<svg class=lq-v"), sum(1 for d in ima if d["barem"] or d["samo"]))
            self.assertNotIn("NaN", html)

    def test_few_labels_that_do_not_touch(self):
        """Measured on the narrowest phone, whatever the two days are (review of 28 Dec: "760 mil. $" lay under "723 mil. $" when the second peak was yesterday)."""
        def okviri(lang, dd):
            out = []
            for i, sidro, x in U._natpisi(lang, dd, 300e6):
                w, x = 7.2 * len(U.iznos(dd[i]["usd"], lang)), x * U.NAJUZI / 100
                od = x if sidro == "start" else x - w if sidro == "end" else x - w / 2
                self.assertTrue(-.1 <= od and od + w <= U.NAJUZI + .1, (lang, i))
                self.assertTrue(od - 1 <= (i + .5) * U.NAJUZI / 30 <= od + w + 1)                 # it stands over its bar
                out.append((od, od + w))
            return sorted(out)
        dva = 0
        for lang in ("hr", "en"):
            for i in range(30):
                for j in range(i):
                    dd = [{"usd": 760e6 if k == j else 723e6 if k == i else 320e6 if k % 3 else None, "barem": k % 5 == 0, "samo": None} for k in range(30)]
                    o = okviri(lang, dd)
                    self.assertTrue(all(b + 5 <= c for (_a, b), (c, _d) in zip(o, o[1:])), (lang, i, j, o))
                    dva += len(o) == 2
        self.assertGreater(dva, 300)                                                                # and two far peaks both get theirs
        i = [x[0] for x in U._natpisi("hr", self.v["dani"], self.v["pregled"]["obican"])]
        self.assertEqual(self.v["dani"][i[0]], self.v["pregled"]["naj"])
        self.assertLessEqual(len(i), 4)

    def test_the_words_of_every_day(self):
        for lang, html in self.html.items():
            dd = re.findall(r"(?s)<div class=lq-d( hidden)?>(.*?)</div>", html)
            self.assertEqual(len(dd), 30)
            self.assertEqual([i for i, (h, _t) in enumerate(dd) if not h], [29])                 # today is open
            t = [tekst(x) for _h, x in dd]
            po = dict(zip([d["dan"] for d in self.v["dani"]], t))
            T = U.TX[lang]
            self.assertIn(T["nema"], po[S.dan(NOW - 11 * D)])                                    # read, no post: never 0
            self.assertIn(T["nepoznat"], po[S.dan(NOW - 27 * D)])                                # nobody read it
            self.assertNotIn(" 0 ", po[S.dan(NOW - 11 * D)])
            self.assertIn(T["d_jedan"], po[S.dan(NOW - 12 * D - H)])
            self.assertIn(T["d_barem"].split("{")[0], po[S.dan(NOW - 14 * D - H)])
            spor = po[S.dan(NOW - 16 * D - H)]                                                   # they disagree: the middle one, and all are shown
            for x in ("@d 1,1 mlrd. $", "@g 700 mil. $", "@e 400 mil. $") if lang == "hr" else ("@d $1.1B", "@g $700M", "@e $400M"):
                self.assertIn(x, spor)
            self.assertIn("oko 700 mil. $" if lang == "hr" else "about $700M", spor)
            self.assertIn(T["d_srednji"].split("{")[0], spor)

    def test_the_numbers_behind(self):
        for lang, html in self.html.items():
            tab = html[html.index("<table"):html.index("</table>")]
            self.assertEqual(tab.count("<tr>"), 31)
            self.assertIn(U.TX[lang]["nema"], tab)
            self.assertLess(tab.index(U.datum(S.dan(NOW), lang, True)), tab.index(U.datum(S.dan(NOW - D), lang, True)))       # the newest first
            self.assertNotRegex(tab, r">0<")
            self.assertIn("<details class=lq-b><summary>" + U.TX[lang]["brojke"], html)

    def test_colour_never_stands_alone(self):
        html = self.html["hr"]
        for w in ("oklade na rast", "oklade na pad", "strana nije navedena", "Svjetliji stupac: piše samo jedan račun.", "moglo je i više."):
            self.assertIn(w, tekst(html))
        for g in re.findall(r"<g(?: class=j)?>(.*?)</g>", html, re.S):                            # a rise is always under a fall, the rest on top
            red = re.findall(r"class=(rast|pad|nije)", g)
            self.assertEqual(red, sorted(red, key=("rast", "pad", "nije").index))

    def test_one_statement_an_account_and_a_cap(self):
        cc = [f(f"r{k}", 2, 300 + k, id=f"9{k:06d}") for k in range(11)] + [f("r0", 3, 50, prozor=1, id="9999999")]
        html = "".join(U._dan("hr", d, False) for d in slozi(cc)["dani"] if len(d["popis"]) > 1)
        self.assertIn("Objave (5 od 11)", html)
        self.assertEqual(html.count("https://x.com/"), 5)

    def test_a_link_only_from_a_real_name_and_number(self):
        r = {"racun": "News_crypto", "id": "2127692932593627519"}
        self.assertEqual(U._objava("hr", r, "a & b"), '<li><a href="https://x.com/News_crypto/status/2127692932593627519" rel="nofollow noopener" target=_blank>'
                                                      "<b>@News_crypto</b> a &amp; b</a></li>")
        for lose in ({"racun": 'x"><b', "id": "2127692932593627519"}, {"racun": "ime", "id": "1/../x"}, {"racun": "predugo_ime_racuna", "id": "2127692932593627519"}):
            self.assertEqual(U._objava("hr", lose, "x"), "")

    def test_the_grid_is_round(self):
        for vrh, kor in ((4.36e9, 2e9), (2.4e9, 1e9), (760e6, 2.5e8), (319e6, 1e8), (95e6, 5e7)):
            self.assertEqual(U._koraci(vrh), kor)
            self.assertLessEqual(vrh / U._koraci(vrh), 3.6)


class Slaganje(unittest.TestCase):
    """The words of a day against the posts under it (review of 28 Dec: 723 on the bar and 766 of the same account in the list; "no number for bets on a rise"
    above a post that has one; a part larger than the whole)."""

    def provjeri(self, v, gdje):
        n = 0
        for lang in ("hr", "en"):
            T = U.TX[lang]
            for d in v["dani"]:
                html = U._dan(lang, d, False)
                t, glava = tekst(html), re.search(r"<b>[^<]*</b>(.*?)</p>", html)[1]
                redci = [tekst(x) for x in re.findall(r"<li>(.*?)</li>", html)]
                popis, van = U._objave_dana(d)
                oko = f"{gdje} {d['dan']} {lang}: {t}"
                self.assertEqual(len(redci), len(popis), oko)
                viska = len(popis) - len(van) - len({x["racun"].lower() for x in popis if x not in van})         # one statement an account; a second one only
                self.assertLessEqual(viska, int(bool(d["izvor"]) and d["izvor_strana"] not in (None, d["izvor"])), oko)      # beside the post that names the sides
                for x, r in zip(popis, redci):                         # a line holds only what its author wrote
                    for k in ("rast", "pad"):
                        if k not in x["receno"] and x["uk"] is not None and x[k]:
                            self.assertNotIn(T[f"d_{k}"].format(v="").strip(), r, oko)
                if not d["usd"]:
                    self.assertTrue(not redci or T["nesigurno"] in t, oko)
                    continue
                n += 1
                svi, x = " | ".join(redci), d["izvor"]
                self.assertIs(popis[0], x)
                self.assertIn(U.iznos(d["usd"], lang).replace("\u00a0", " "), glava.replace("\u00a0", " "), oko)
                self.assertIn(U.iznos(d["usd"], lang).replace("\u00a0", " "), redci[0], oko)                        # the figure of the day is the first in the list
                for strana, druga in (("rast", "pad"), ("pad", "rast")):
                    if T["d_samo"][strana] in t:
                        self.assertFalse(any(druga in y["receno"] for y in popis if y not in van), oko)
                slican = any(S.slazu_se(x, y) and y["glas"] != x["glas"] for y in popis if y not in van)                # who says the same stands among the few listed
                if not d["ne_slazu"]:
                    self.assertEqual(T["d_vise"] in t, slican, oko)
                if not d["barem"]:
                    self.assertTrue(slican or not d["cvrst"], oko)                                              # and a full bar has such an account
                if T["d_jedan"] in t:
                    self.assertEqual(len({y["glas"] for y in popis if y not in van}), 1, oko)
                if T["d_jedan_dio"] in t:                                                                         # "the others only a part": theirs is smaller
                    self.assertTrue(all(y["v"] <= d["usd"] for y in popis if y not in van and y["glas"] != x["glas"]), oko)
                if any(y["v"] > 1.05 * d["usd"] for y in popis):                                                 # a larger number below is always explained
                    self.assertTrue(van or T["d_susjed"] in t or d["ne_slazu"], oko)
                for y in van:
                    self.assertIn("@" + y["racun"], t[:t.index(T["objave"].split(" ")[0] + " (")], oko)
                    self.assertIn(U.iznos(y["v"], lang).replace("\u00a0", " "), svi, oko)
                self.assertRegex(t, r"sat\w* do \d|minut\w* do \d|(hours?|minutes) to (\d|\w{3} \d)", oko)          # whose hours
        return n

    def test_december_at_every_hour(self):
        cc, n = P.cinjenice(path="/nema"), 0
        for d in range(2, 29):
            for h in (8, 14, 21):
                now = dt.datetime(2026, 12, d, h, 5, tzinfo=S.ZG).timestamp()
                if now <= NOW + 2 * H:
                    n += self.provjeri(slozi([r for r in cc if r["ts"] <= now], now=now), f"{d}. u {h}")
        self.assertGreater(n, 1500)

    def test_made_up_days(self):
        r = random.Random(7)
        for krug in range(60):
            cc = []
            for k in range(40):
                d, w = r.randint(10, 27), r.choice((24, 24, 24, 24, 12, 4, 1, .5))
                usd, kada = round(r.choice((90, 150, 300, 420, 700, 1500, 6000)) * r.uniform(.9, 1.1)), f"{d}. {r.randint(0, 23)}:{r.randint(0, 59):02d}"
                racun, st = r.choice("abcdefg"), r.choice(("ukupno", "ukupno", "rast", "pad", "oba", "dio"))
                strane = [("rast", round(usd * .7)), ("pad", usd - round(usd * .7))] if st == "oba" else [("ukupno", usd), ("rast", round(usd * .6))] if st == "dio" else [(st, usd)]
                odgovor = int(r.random() < .3)
                cc += [g(racun, kada, u, x, w, id=f"{krug}{k}00000", odgovor=odgovor) for x, u in strane]
            self.provjeri(slozi(cc), f"krug {krug}")


class Ljestvica(unittest.TestCase):
    CC = [f("a", 20, od=50800, strana="pad", coin="BTC"), f("b", 20, od=51000, strana="pad", coin="BTC"), f("c", 20, od=51200, strana="pad", coin="BTC"),
          f("a", 20, od=57000, strana="pad", coin="BTC", burza="Hyperliquid", id="2"), f("a", 20, od=47600, strana="rast", coin="BTC", id="3"),
          f("a", 20, od=47000, strana="rast", coin="BTC", id="4"), f("a", 20, od=46400, do=46500, strana="rast", coin="BTC", id="5"),
          f("a", 20, od=90000, strana="pad", coin="BTC", id="6")]

    def lj(self, cc=None, cij=None):
        return slozi(self.CC if cc is None else cc, cij)["ljestvice"]["BTC"]

    def test_the_picture(self):
        for lang in ("hr", "en"):
            svg = U.ljestvica(lang, self.lj())
            H_ = float(re.search(r'height="(\d+)"', svg)[1])
            sad = float(re.search(r'<line class=sad x1="0" x2="100%" y1="([\d.]+)"', svg)[1])
            red = [(float(y), t) for y, t in re.findall(r'<text x="56" y="([\d.]+)"><tspan class=vr>(.*?)</tspan>', svg)]
            self.assertEqual([re.sub(r"[^\d–]", "", t) for _y, t in red], ["57000", "50800–51200", "47600", "47000", "46400–46500"])         # from the highest price down
            yy = [y - 5 for y, _t in red]
            self.assertTrue(all(b - a >= U.RED - .2 for a, b in zip(yy, yy[1:])), yy)                    # no two lines of text touch
            self.assertGreaterEqual(yy[1] - yy[0], U.RED + U.RED2 - .2)                                  # the level of one exchange has a second line
            self.assertTrue(all(y <= sad - 30 for y in yy[:2]) and all(y >= sad + 15 for y in yy[2:]))   # each side stays on its side, with room for the price
            self.assertTrue(8 <= min(yy) and max(yy) <= H_ - 8)
            krug = sorted(((k, float(y), int(r)) for k, y, r in re.findall(r'<circle class=(\w+) cx="18" cy="([\d.]+)" r="(\d+)"', svg)), key=lambda x: x[1])
            self.assertEqual([k for k, _y, _r in krug], ["pad", "pad", "rast", "rast", "rast"])
            self.assertEqual([r for _k, _y, r in krug], [6, 12, 6, 6, 6])                                # three accounts: a larger mark
            self.assertEqual([int(r) for r in re.findall(r'<circle .*? r="(\d+)"', svg)][0], 12)          # drawn first: it hides no small one
            y = [y for _k, y, _r in krug]
            self.assertAlmostEqual((sad - y[0]) / (y[4] - sad), (57000 - 48000) / (48000 - 46500), delta=.1)       # one scale up and down
            t = tekst(svg)
            for w in (("Bitcoin 48.000 $", "piše 1 račun", "pišu 3 računa", "samo o jednoj burzi") if lang == "hr" else ("Bitcoin $48,000", "1 account says", "3 accounts say", "only about one exchange")):
                self.assertIn(w, t)
            self.assertIn(U.TX[lang]["gore"], t)
            self.assertIn(U.TX[lang]["dolje"], t)

    def test_no_line_is_wider_than_a_phone(self):
        """Letters measured in the browser: a digit of a price 9.7 px, its points and spaces 4.1; 7.15 beside it, 6.2 under it. A phone of 360 px leaves 286 for
        the picture (review of 28 Dec: at night the price line was cut, because the day stood in it)."""
        def cijena(t):
            return sum(4.1 if z in ".,\u00a0 " else 7.5 if z == "–" else 9.7 if z.isdigit() else 9.9 for z in t)
        cij = {"BTC": put((40 * 24, 100000), (0, 102000)), "ETH": []}
        for od, do, burza, racuni in ((106700, 107020, None, 12), (106700, 107020, "Hyperliquid", 1), (90000, 90000, "Hyperliquid", 3), (99000, 99400, "Binance", 9)):
            st = "pad" if od > 102000 else "rast"
            cc = [f(f"r{k}", 20, od=od, do=do, strana=st, coin="BTC", burza=burza) for k in range(racuni)] + [f("x", 20, od=140000, strana="pad", coin="BTC"), f("y", 20, od=80000, strana="rast", coin="BTC")]
            for now in (NOW, NOW + 20 * H):                                                              # the price of yesterday too
                for lang in ("hr", "en"):
                    svg = U.ljestvica(lang, slozi(cc, cij, now=now)["ljestvice"]["BTC"])
                    redci = re.findall(r'<text(?: class=(\w+))? x="([^"]+)" y="[\d.]+"(?: text-anchor=end)?>(.*?)</text>', svg)
                    self.assertEqual(len(redci), svg.count("<text"))
                    for cls, x, t in redci:
                        prvi, drugi = re.fullmatch(r"(?:<tspan class=vr>(.*?)</tspan>)?(.*)", t).groups()
                        drugi_t = tekst(drugi).strip()
                        sirina = cijena(unescape(prvi or "")) + (7 if "<tspan" in drugi else 0) + (cijena(drugi_t) if cls == "vr" else (6.2 if cls == "bu" else 7.15) * len(drugi_t))
                        self.assertLessEqual(sirina, 286 - (0 if x == "100%" else 56), (lang, t))
                    self.assertNotRegex(tekst(svg), r"UTC| h\b|prosinca|December")

    def test_the_sentence_names_who_says_it(self):
        """Two prices of one account are the claim of one account, not of "big accounts" (review of 28 Dec: it has ten thousand followers)."""
        def kaze(cc, lang="hr", **k):
            return U.recenica_razine(lang, self.lj(cc, **k)).replace("\u00a0", " ")
        self.assertEqual(kaze(self.CC), "Računi na X-u pišu da bi na 47.600 $ propalo mnogo oklada na rast, a na 50.800–51.200 $ mnogo oklada na pad. Najviše računa spominje 50.800–51.200 $.")
        self.assertIn("Accounts on X write that many bets on a rise would fail at $47,600", kaze(self.CC, "en"))
        self.assertIn("More accounts name $50,800–51,200 than any other price.", kaze(self.CC, "en"))      # the most, not "most of them"
        jedan = [f("News", 20, od=47600, strana="rast", coin="BTC"), f("News", 20, od=50800, strana="pad", coin="BTC", id="2")]
        self.assertEqual(kaze(jedan), "@News piše da bi na 47.600 $ propalo mnogo oklada na rast, a na 50.800 $ mnogo oklada na pad.")
        self.assertEqual(kaze(jedan, "en"), "@News writes that many bets on a rise would fail at $47,600, and many bets on a fall at $50,800.")
        burza = [jedan[0], f("b", 20, od=50800, strana="pad", coin="BTC", burza="Hyperliquid")]
        self.assertIn("a na 50.800 $ (samo jedna burza) mnogo oklada na pad", kaze(burza))
        self.assertIn("at $50,800 (one exchange only).", kaze(burza, "en"))
        self.assertEqual(kaze(self.CC[:1]), "Zasad se spominje samo 50.800 $: ondje bi propale oklade na pad.")
        self.assertEqual(kaze(self.CC[:1] + [f("d", 20, od=90000, strana="pad", coin="BTC")]), "Blizu sadašnje cijene spominje se samo 50.800 $: ondje bi propale oklade na pad.")
        self.assertEqual(kaze([]), U.TX["hr"]["lj_malo"])
        for cc in (self.CC[:1], []):
            self.assertEqual(U.ljestvica("hr", self.lj(cc)), "")                                             # never an empty chart

    def test_no_exchange_is_named(self):
        """28.12.: the name of an exchange stands only among the public page's sources; here a price only says that it holds for one of them."""
        for ime in ("Hyperliquid", "Binance"):
            cc = [dict(x, burza=ime) for x in self.CC]
            for lang, w in (("hr", "samo jedna burza"), ("en", "one exchange only")):
                html = U.html(lang, slozi(cc))
                self.assertNotIn(ime, html)
                self.assertGreaterEqual(html.count(w), 6)                                       # in the sentence, the table and the list of posts

    def test_how_many_prices_of_how_many_accounts(self):
        t = tekst(U.html("hr", slozi(self.CC)))
        self.assertIn("Veći krug: više računa. 5 cijena koje su navela 3 računa u zadnjih 7 dana; novija objava istog računa zamjenjuje stariju.", t)
        t = tekst(U.html("hr", slozi(self.CC[3:5])))                                                      # no larger circle: no word about one
        self.assertNotIn("Veći krug", t)
        self.assertIn("2 cijene koje je naveo 1 račun u zadnjih 7 dana", t)
        self.assertIn("5 prices named by 3 accounts in the last 7 days", tekst(U.html("en", slozi(self.CC))))

    def test_an_old_price_draws_no_ladder(self):
        stara = {"BTC": put((40 * 24, 50000), (40, 48000)), "ETH": []}
        v = slozi(self.CC, stara)
        self.assertEqual(U.ljestvica("hr", v["ljestvice"]["BTC"]), "")
        html = U.html("hr", v)
        self.assertIn("Cijena trenutačno nije dostupna, pa ljestvice nema.", html)
        self.assertNotIn("48.000", html)
        self.assertNotIn("CoinGecko", html)                                                              # no number of theirs, no credit

    def test_from_when_the_price_is_stands_under_the_picture(self):
        self.assertIn("Cijena Bitcoina je od danas u 13 h.", tekst(U.html("hr", slozi(self.CC))))
        self.assertIn("The price of Bitcoin is from today, 12:00 UTC.", tekst(U.html("en", slozi(self.CC))))
        cij = {"BTC": put((40 * 24, 50000), (20, 48000)), "ETH": []}
        t = tekst(U.html("hr", slozi([dict(x, ts=x["ts"] - D) for x in self.CC], cij)))
        self.assertIn("Bitcoin 48.000 $", t)
        self.assertIn("Cijena Bitcoina je od jučer u 17 h.", t)

    def test_reached_and_far(self):
        cij = {"BTC": put((40 * 24, 48000), (30, 48000), (20, 51000), (10, 48000), (0, 48000)), "ETH": []}
        cc = [f("a", 40, od=50000, strana="pad", coin="BTC", id="1"), f("a", 5, od=49500, strana="pad", coin="BTC", id="2"),
              f("a", 5, od=47000, strana="rast", coin="BTC", id="3"), f("a", 5, od=90000, strana="pad", coin="BTC", id="4")]
        t = tekst(U.html("hr", slozi(cc, cij)))
        self.assertIn("Već dosegnuto: 50.000 $ (oklade na pad, 27. 12.).", t)
        self.assertIn("Daleko od cijene: 90.000 $ (1 račun).", t)

    def test_a_price_is_reached_or_ahead_never_both(self):
        """28.12., seen on the real page: 47,000 stood among the reached ones and on the ladder, each time for another side. Now it stands on the ladder alone, and every reached
        price says for which side it was."""
        cij = {"BTC": put((40 * 24, 46000), (30, 46000), (20, 48000), (0, 48000)), "ETH": []}
        cc = [f("a", 40, od=47000, strana="pad", coin="BTC", id="1"), f("b", 5, od=47000, strana="rast", coin="BTC", id="2"), f("b", 5, od=51000, strana="pad", coin="BTC", id="3"),
              f("c", 40, od=47800, strana="pad", coin="BTC", id="4")]
        for lang, w in (("hr", "Već dosegnuto: 47.800 $ (oklade na pad, 27. 12.)."), ("en", "Already reached: $47,800 (bets on a fall, Dec 27).")):
            t = tekst(U.html(lang, slozi(cc, cij)))
            self.assertIn(w, t)
            self.assertIn("47.000 $ piše 1 račun" if lang == "hr" else "$47,000 1 account says", t)

    def test_ether_only_with_enough_levels(self):
        cij = {"BTC": MIR["BTC"], "ETH": put((40 * 24, 1500), (0, 1500))}
        eth = [f("a", 5, od=1600, strana="pad", coin="ETH", id="e1"), f("a", 5, od=1400, strana="rast", coin="ETH", id="e2")]
        self.assertIn("<summary>Ethereum</summary>", U.html("hr", slozi(self.CC + eth, cij)))
        self.assertNotIn("<summary>Ethereum</summary>", U.html("hr", slozi(self.CC + eth[:1], cij)))

    def test_lines_are_moved_apart_as_little_as_needed(self):
        def r(yy, visine=25):
            return U._razmakni(yy, [visine] * len(yy) if isinstance(visine, int) else visine, 0, 225)      # the last line ends at 225
        self.assertEqual(r([10, 50, 100]), [10, 50, 100])
        self.assertEqual(r([50, 52]), [38.5, 63.5])
        self.assertEqual(r([2, 4, 6]), [0, 25, 50])
        self.assertEqual(r([190, 199]), [175, 200])
        self.assertEqual(r([]), [])
        self.assertEqual(r([50, 52, 120], [40, 25, 25]), [31, 71, 120])                                    # a line with a second one under it needs more room
        self.assertEqual(r([190, 199], [25, 40]), [160, 185])


class Provjera(unittest.TestCase):
    def x(self, r, z=None, n=0, tj=0):
        dio = {"r": r, "z": z, "n": n // 2}
        return {"n": n, "tjedana": tj, "pogodak": .7, "obicno": .7 - (r or 0), "racuni": [],
                "p": {"r": r, "z": z, "n": n, "n_odv": tj, "min": .05, "stariji": dio, "noviji": dio}}

    def test_the_words_follow_the_rule(self):
        s, red, brojke = U.provjera("hr", self.x(.1, .8, 30, 4))
        self.assertEqual((s, red), ("Dolazi li cijena stvarno do tih razina? Još premalo podataka: zasad 30 slučajeva u 4 tjedna.", ""))
        self.assertIn("70 od 100", brojke)
        self.assertEqual(U.provjera("en", self.x(.1, .8, 1, 1))[0], "Does the price really come to these levels? Not enough data yet: 1 case in 1 week so far.")
        self.assertEqual(U.provjera("hr", {**self.x(None), "pogodak": None, "obicno": None})[0::2], ("Dolazi li cijena stvarno do tih razina? Još premalo podataka.", ""))
        self.assertIn("ne dolazi češće", U.provjera("hr", self.x(.01, .3, 300, 30))[0])
        s, red, _b = U.provjera("hr", self.x(.2, 2.1, 300, 30))
        self.assertIn("došla češće", s)
        self.assertIn("70 od 100 prema 50 od 100", s)
        self.assertTrue(red.startswith("Potvrđeno: "))
        s, red, _b = U.provjera("en", self.x(-.2, -2.1, 300, 30))
        self.assertIn("less often", s)
        self.assertTrue(red.startswith("Confirmed: "))

    def test_accounts_only_from_twenty_cases(self):
        x = {**self.x(.1, .8, 30, 4), "racuni": [{"racun": "tocan", "n": 24, "pogodak": .8, "obicno": .5}]}
        self.assertIn("Tko najčešće pogodi: @tocan", U.provjera("hr", x)[2])
        self.assertIn("80 od 100 (n = 24)", U.provjera("hr", x)[2])


class Stranice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"DATA_DIR": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        for k in ("LIKVIDACIJE_DB", "MAKROINF_DB"):
            os.environ.pop(k, None)
        P._K.update(kljuc=None, v=None)
        self.addCleanup(P._K.update, kljuc=None, v=None)
        bez = mock.patch.object(P, "kupljene", return_value={})
        bez.start()
        self.addCleanup(bez.stop)
        self.v = slozi(P.cinjenice(path="/nema"), {"BTC": MIR["BTC"], "ETH": put((40 * 24, 1600), (0, 1551))}, P.citano([]))

    def javna(self, lang, v):
        M = {"now": NOW, "status": {}, "fng": [], "updated": NOW, "likvidacije": v}
        return makrosit.body_html(lang, M, {}, None)

    def aplikacija(self, v):
        return trzisteapp.makro({"M": {"now": NOW, "status": {}, "fng": [], "likvidacije": v}, "hr": ({}, None), "en": ({}, None)})

    def test_both_charts_on_the_public_page(self):
        for lang in ("hr", "en"):
            html = self.javna(lang, self.v)
            T = U.TX[lang]
            self.assertEqual(html.count("id=g-likv>"), 1)
            self.assertEqual(html.count("<section class='msc lq'>"), 2)
            t = tekst(html)
            for k in ("h2", "sto_je", "otkud", "h_a", "h_b", "tvrdnje"):
                self.assertIn(T[k], t)
            self.assertEqual(html.count("Data by CoinGecko API"), 1)                    # beside the price it brings
            for staro in ("Toplinska karta", "heat map", "gomile likvidacija", "Najveća gomila", "liquidation pool", "lkv", "elikih računa", "eliki računi", "ig accounts", "anas zasad", "oday so far"):
                self.assertNotIn(staro, html)
            self.assertIn("X" if lang == "en" else "na X-u", t[t.index("Sources: " if lang == "en" else "Izvori: "):])

    def test_words(self):
        for v in (self.v, slozi([]), slozi(P.cinjenice(path="/nema"), {"BTC": [], "ETH": []})):
            for lang in ("hr", "en"):
                html = U.html(lang, v)
                x = Uravnotezen(html)
                self.assertEqual((x.red, x.lose), ([], []))
                self.assertEqual(x.id, ["g-likv"])                                      # two copies in the app: no other id
                t = tekst(html)
                self.assertNotRegex(t, r"\bNone\b|\bnan\b|[{}]|undefined")
                self.assertNotRegex(t, r"(?i)zbog|because of|\bkupi\b|\bbuy\b")
                if lang == "en":
                    self.assertIsNone(HR.search(t), HR.search(t) and t[max(0, HR.search(t).start() - 40):][:80])
                for a in re.findall(r"<a [^>]*>", re.sub(r"<p class=lt-src.*?</p>", "", html)):
                    self.assertRegex(a, r'^<a href="https://x\.com/\w{1,15}/status/\d+" rel="nofollow noopener" target=_blank>$')

    def test_no_words_of_the_posts(self):
        """The amounts are told in our words; no sentence of anybody stands in the repository or on a page."""
        t = tekst(U.html("en", self.v))
        for w in ("BREAKING", "REKT", "wiped out", "liquidated", "🚨"):
            self.assertNotIn(w, t)

    def test_the_row_of_the_app(self):
        html = self.aplikacija(self.v)
        for lang in ("hr", "en"):
            i = html.index(f'<div class="ms ms-app-{lang}"')
            d = html[i:]
            red = d[d.index("<details class=mk-z id=g-likv>"):]
            red = red[:red.index("</summary>")]
            self.assertIn(trzisteapp.T[lang]["rows"]["likv"], red)
            self.assertEqual(tekst(red[red.index("<small>"):]).strip(), U.red(lang, self.v).replace("\u00a0", " "))
        self.assertEqual(html.count("<section class='msc lq'>"), 4)                     # two charts in two languages
        self.assertNotIn(U.TX["hr"]["h2"], html)                                       # the row is the heading
        self.assertNotRegex(tekst(html), r"Izvor|Source|besplatn|\bfree\b|Binance|CoinGlass")

    def test_the_row_falls_back_to_the_first_chart(self):
        for v in (slozi(P.cinjenice(path="/nema"), {"BTC": [], "ETH": []}), slozi(dani(300, 400))):
            self.assertEqual(U.red("hr", v), U.recenica_dani("hr", v))
        self.assertEqual((U.red("hr", None), U.html("hr", None)), ("", ""))
        self.assertIn("Podaci se još skupljaju.", self.aplikacija(None))

    def test_seed_only_and_three_days_later(self):
        P._K.update(v=None)
        v = P.ucitaj(NOW + 3 * D)                                                      # no database at all
        for lang, w in (("hr", "Zadnje objave su od 28. prosinca."), ("en", "The last posts are from December 28.")):
            t = tekst(U.html(lang, v))
            self.assertEqual(t.count(w), 2)                                            # beside both charts, and in the row of the app
            self.assertTrue(U.red(lang, v).replace("\u00a0", " ").endswith(w))
            self.assertIn(U.TX[lang]["nepoznat"], t)                                   # the days since are unknown, not empty
            self.assertIn(U.TX[lang]["nepoznat_t"], t)
            self.assertNotIn(U.TX[lang]["zad"].split("{")[0].strip() + " 24", U.recenica_dani(lang, v))      # said once
        P._K.update(v=None)
        v = P.ucitaj(NOW + 60 * D)                                                     # the seed left the thirty days
        t = tekst(U.html("hr", v))
        self.assertIn(U.TX["hr"]["nista"], t)
        self.assertNotIn("<svg width=", U.html("hr", v))

    def test_a_page_asks_nobody_and_is_quick(self):
        import urllib.request
        with mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("network")):
            t0 = time.perf_counter()
            v = P.ucitaj(NOW)
            prvi = time.perf_counter() - t0
            self.assertIs(P.ucitaj(NOW), v)                                            # kept in memory
            t0 = time.perf_counter()
            for lang in ("hr", "en"):
                U.html(lang, v)
            self.assertLess(time.perf_counter() - t0, .5)
        self.assertLess(prvi, 1.5)

    def test_indexing_and_the_head_are_unchanged(self):
        self.assertEqual(makrosit.T["hr"]["title"], "Makro situacija danas: funding, poluga, dolar, objašnjeno | MemeSonar")
        self.assertEqual(makrosit.T["en"]["title"], "Macro situation today: funding, leverage, dollar, explained | MemeSonar")
        self.assertEqual(makrosit.PAGE, {"en": "/macro-situation", "hr": "/hr/makro-situacija"})
        self.assertEqual((makrosit.robots_lines(), makrosit.urls()), ("", []))
        with open(os.path.join(ROOT, "likvidacije", "racuni.json"), encoding="utf-8") as x:
            self.assertNotIn("http", x.read())

    def test_a_side_has_one_colour_on_the_whole_page(self):
        """Bets on a rise are longs: they wear the colour the page already gives them (review of 28 Dec: the two were swapped here)."""
        self.assertIn("--lq-r:var(--ms-long,", U.CSS)
        self.assertIn("--lq-p:var(--ms-short,", U.CSS)
        self.assertIn(".ms{--ms-long:", makrosit.CSS)
        for k, b in (("rast", "r"), ("pad", "p")):
            self.assertIn(f".lq rect.{k},.lq circle.{k}{{fill:var(--lq-{b})}}", U.CSS)
            self.assertIn(f".lq-l i.{k}{{background:var(--lq-{b})}}", U.CSS)

    def test_the_mouse_only_looks_and_the_keys_belong_to_the_buttons(self):
        """A click chooses a day; on the way down to its posts the mouse crosses other days and must give the chosen one back (review of 28 Dec)."""
        self.assertIn("pointerleave", U.JS)
        self.assertIn("if(e.pointerType==='mouse')pokazi(at(e))", U.JS)
        self.assertIn("b[j].addEventListener('keydown'", U.JS)
        self.assertNotIn("q.addEventListener('keydown'", U.JS)                             # an arrow on a link of the list changed the day and lost the place

    def test_the_question_speaks_of_its_own_section(self):
        for lang, w in (("hr", "u odjeljku Likvidacije"), ("en", "in the section Liquidations")):
            self.assertEqual([w in a for q, a in makrosit.pitanja(lang, {}) if "ikvidacija" in q or "liquidation" in q], [True])      # the whale card has prices we read ourselves
            html = self.javna(lang, self.v)
            self.assertIn(w, tekst(html[html.index("<div class=mfaq>"):]))

    def test_the_note_about_late_data_names_things_for_a_reader(self):
        """28.12., seen on the joined page: "Trenutačno se ne prikazuje ...: male". In the first hour after a deploy nothing is read yet, so every source can stand there."""
        from makrosit import collect, izvori
        M = {"status": {k: {"stale": True} for k in collect.EVERY if not collect.off(k)}, "fng": []}
        for rijeci in ((), ("signali", "likvidacije", "knjiga", "pomak", "dionice"), izvori.RIJECI):
            with prekidaci.sve(novo=rijeci):
                for lang in ("hr", "en"):
                    late = makrosit._late(M, {}, lang)
                    self.assertEqual([x for x in late if x in collect.EVERY], [])                   # no name of a job
                    self.assertEqual(len(late), len(set(late)), late)
                    self.assertEqual([n in late for w, n in makrosit.MALE[lang].items()], [w in rijeci for w in makrosit.MALE[lang]])
                    self.assertEqual(makrosit.SRC_NAME[lang]["hl_karta"] in late, "likvidacije" in rijeci)

    def test_the_script_needs_no_id_and_works_for_both_copies(self):
        self.assertIn("querySelectorAll('.lq-g:not([data-on])')", U.JS)
        self.assertNotIn("getElementById", U.JS)
        self.assertNotIn("innerHTML", U.JS)
        html = U.html("hr", self.v)
        self.assertEqual(html.count("<button type=button"), 2)
        self.assertEqual(html.count(" hidden></button>"), 2)                            # without a script no button that does nothing
        self.assertIn(".lq-d[hidden]{display:block}", html)                             # and every day is listed

    def test_zagreb_and_utc(self):
        ts = calendar.timegm((2026, 7, 5, 22, 30, 0))
        self.assertEqual(U._kad(ts, "hr", ts), "danas u\u00a00:30")                      # 00:30 on 6 July in Zagreb
        self.assertEqual(U._kad(ts, "en", ts), "today, 22:30\u00a0UTC")
        self.assertEqual(U._kad(ts, "en", ts + 5 * H), "yesterday, 22:30\u00a0UTC")
        self.assertEqual(U._kad(ts, "hr", ts + 60 * H), "6.\u00a0srpnja u\u00a00:30")
        self.assertEqual((U._kad(ts, "hr"), U._kad(ts - 1800, "hr"), U._kad(ts, "en")), ("6.\u00a07. u\u00a00:30", "6.\u00a07. u\u00a00\u00a0h", "Jul\u00a05, 22:30\u00a0UTC"))
        # under the day it speaks of the time is enough; the day of the English reader ends two hours later
        self.assertEqual((U._kad(ts, "hr", dan="2026-07-06"), U._kad(ts, "en", dan="2026-07-06"), U._kad(ts, "en", dan="2026-07-05")), ("0:30", "Jul\u00a05, 22:30\u00a0UTC", "22:30\u00a0UTC"))
        self.assertEqual(dt.datetime.fromtimestamp(ts, S.ZG).hour, 0)


def hrpe(px=48000.0):
    """A reading of the largest bets of one exchange (makrosit/likvhl.py), made up."""
    return {"ts": NOW - 40 * 60, "coini": {"BTC": {"px": px, "oi": 2.4e9, "l_usd": 685e6, "l_n": 67, "s_usd": 733e6, "s_n": 79,
                                                   "dolje": {"5": [57e6, 4], "10": [124e6, 11], "20": [283e6, 18]}, "gore": {"5": [21e6, 3], "10": [49e6, 7], "20": [198e6, 14]},
                                                   "naj": [["dolje", 70e6, 43187.7], ["gore", 85e6, 57512.3]]}}}


def pisu(a=9, b=2, **kw):
    """The stored row of what accounts on X write (makroinf/xpise.py), made up. It has an amount and a fund flow too: neither may stand in this row."""
    st, vodi = xpise._stanje(a, b)
    ps = [[f"{900 + i}", f"racun{i}", NOW - H, s] for i, s in enumerate(["long"] * a + ["short"] * b)]
    dva = {"racuna": 2, "h": ["iznosana", "iznosivo"], "ids": ["801", "802"], "tss": [NOW - 3 * H, NOW - H], "ts0": NOW - 3 * H, "ts1": NOW - H, "plus": True}
    return {"t": NOW - 5 * H, "racuna": 64, "objava": 300, "long": a, "short": b, "obje": 0, "nije": 0, "stanje": st, "vodi": vodi, "objave": ps, "prije": None, "staro": False,
            "iznos": {**dva, "od": 577e6, "do": 581e6, "sredina": 579e6, "strana": None, "drugi": 0}, "fondovi": {**dva, "od": 417e6, "do": 418e6, "sredina": 417.5e6, "datum": [12, 27]}, **kw}


class Redak(unittest.TestCase):
    """28.12.: three things in one row, one question each: how many accounts on X name a side, their two charts of the whole market, the largest bets of one exchange."""
    TR = [f("a", 20, od=51000, strana="pad", coin="BTC", id="170000001"), f("b", 20, od=46000, strana="rast", coin="BTC", id="170000002")]

    def setUp(self):
        self.v = slozi(dani(300, 310, 320, 330, 340, 350, 360, 370) + self.TR)

    def red(self, v, h=None, x=None, lang="hr", mjesto=None):
        """(the line of the row, its block as text, as HTML)."""
        M = {"now": NOW, "status": {}, "fng": [], **({"likvidacije": v} if v != "spremljeno" else {}), **({"hrpe": h} if h else {}), **({"mjesto": mjesto} if mjesto else {})}
        with mock.patch.object(xpise, "load", return_value=x):
            html = trzisteapp.makro({"M": M, "hr": ({}, None), "en": ({}, None)})
        html = html[html.index(f'<div class="ms ms-app-{lang}"'):]
        html = html[html.index("mk-z id=g-likv>"):html.index("mk-z id=g-lev>")]
        self.assertIn(trzisteapp.T[lang]["rows"]["likv"], html)
        self.assertNotRegex(tekst("<" + html), r"(?i)\bpu(?:kl|kn|ca|ć)|\bbr(?:eak|oke)")                # one word for it, "propala" / "failed" (28.12.)
        glava, _, tijelo = html.partition("</summary>")
        return tekst("<" + glava[glava.index("<small>") + 1:]).strip(), tekst(tijelo), tijelo

    def test_the_order_and_the_headings(self):
        for lang in ("hr", "en"):
            line, t, html = self.red(self.v, hrpe(), pisu(), lang)
            naslovi = re.findall(r"<h3[^>]*>(.*?)</h3>", html)
            self.assertEqual([unescape(x) for x in naslovi], [U.TX[lang]["h_a"], xpisestr.T[lang]["cije"], U.TX[lang]["h_b"], makro_hrpe.TX[lang]["h2"]])
            self.assertNotIn("<h2", html)
            self.assertEqual(t.count(U.TX[lang]["sto_je"]), 1)                              # what a failed bet is: once, above everything
            self.assertLess(t.index(U.TX[lang]["sto_je"]), t.index(naslovi[0]))
            self.assertLess(t.index(naslovi[0]), t.index(U.TX[lang]["otkud"]))              # nothing else over the first chart: every line there pushes it down on a phone
            self.assertNotIn(makro_hrpe.TX[lang]["uvod"], t.replace(U.TX[lang]["sto_je"], ""))
            self.assertNotIn(xpisestr.T[lang]["sto_je"], t)
            self.assertNotRegex(html, r"(?i)hyperliquid|coinglass|binance")
            # a reader of 360 px must see it in the headings: the sums of the charts are the whole market, those of the ladder one exchange
            self.assertIn({"hr": "na cijelom tržištu", "en": "the whole market"}[lang], naslovi[0])
            self.assertIn({"hr": "na jednoj burzi", "en": "on one exchange"}[lang], naslovi[3])
            self.assertEqual(line, U.recenica_razine(lang, self.v["ljestvice"]["BTC"]).replace("\u00a0", " "))

    def test_the_first_chart_comes_before_the_x_block_on_a_phone(self):
        """The review of 28.12.: with the X block above them no chart was on the screen after the row was tapped. It stands between the two, and only where two charts fit side by
        side its styles lift it above them."""
        for lang in ("hr", "en"):
            _l, _t, html = self.red(self.v, hrpe(), pisu(), lang)
            self.assertLess(html.index("<div class=lq-g "), html.index("id=g-cije"))
            self.assertLess(html.index("id=g-cije"), html.index("<svg class=lq-lj"))
            self.assertEqual(Uravnotezen(re.sub(r"^.*?<div class=mk-b>", "<div>", html, flags=re.S).rpartition("</div></details>")[0] + "</div>").lose, [])
        siroko = re.search(r"@media\(min-width:900px\)\{((?:[^{}]*\{[^{}]*\})*)\}", xpisestr.CSS)[1]
        self.assertIn(".lq-2x>.xp-d{grid-column:1/-1;order:-1}", siroko)
        self.assertNotRegex(xpisestr.CSS.replace(siroko, ""), r"(?<!b)order:")
        self.assertIn("@media(min-width:900px){.lq-2x{grid-template-columns:minmax(0,1fr) minmax(0,1fr)", U.CSS)                     # the same width as the two columns

    def test_the_x_block_brings_no_amount_and_no_funds_into_the_row(self):
        """The amounts belong to the charts, the funds to the row "Ulazi li novac" (plan, chapter 6): beside the charts a second number of the same thing could disagree."""
        for lang in ("hr", "en"):
            _l, t, html = self.red(self.v, hrpe(), pisu(), lang)
            x = html[html.index("<section class='msc xp-d' id=g-cije>"):]
            x = x[:x.index("</section>")]
            self.assertNotRegex(tekst(x), r"\$|579|58\d|417|418")
            self.assertNotRegex(x, "iznosana|/80[12]")
            s = xpisestr.recenice(pisu(), lang)
            self.assertRegex(s["iznos"], "580")                                                                # the made-up row does have them
            self.assertRegex(s["fond"], "418")
            self.assertNotIn(s["fond"][:40], t)

    def test_the_titles_in_natural_words(self):
        self.assertEqual((trzisteapp.T["hr"]["rows"]["likv"], trzisteapp.T["en"]["rows"]["likv"]), ("Gdje bi propale posuđene oklade", "Where bets with borrowed money would fail"))
        self.assertTrue(xpisestr.T["en"]["sto_je"].startswith("If you bet with borrowed money, you lose the bet as soon as"))

    def test_every_block_begins_with_whose_words_it_is(self):
        for lang, x_, burza in (("hr", "X-u", "Od najvećih oklada na jednoj velikoj burzi"), ("en", "X", "Of the largest bets on one large exchange")):
            _l, _t, html = self.red(self.v, hrpe(), pisu(), lang)
            prve = [tekst(p).strip() for p in re.findall(r"</h3>(?:<div class=hrp-b.*?</div><div class=hrp-c[^>]*>)?<p class=[\w-]+>(.*?)</p>", html)]
            self.assertEqual(len(prve), 4)
            for p in prve[:3]:
                self.assertRegex(p, rf"^(?:Računi na|Po objavama na|Accounts on|According to posts on) {x_}\b")
            self.assertTrue(prve[3].startswith(burza), prve[3])
            for p in prve[:3]:
                self.assertNotIn(burza[3:], p)                                             # no sentence speaks of two of them

    def test_whose_line_the_row_shows(self):
        """Today's data first: the charts, else the ladder; what is older stands in the line only when nothing newer is there."""
        razine = "Računi na X-u pišu da bi na 46.000 $ propalo mnogo oklada na rast, a na 51.000 $ mnogo oklada na pad."
        lj = "Od najvećih oklada na jednoj velikoj burzi veći bi dio propao da Bitcoin padne 10 % (124 mil. $) nego da naraste 10 % (49 mil. $)."
        x = "Računi na X-u pišu da su najviše propadale oklade na rast."
        staro = slozi([dict(r, ts=r["ts"] - 3 * D) for r in dani(300, 310) + self.TR])
        prazno = slozi([])
        for v, h, p, hoce in ((self.v, hrpe(), pisu(), razine), (self.v, None, None, razine), (staro, hrpe(), pisu(), lj),
                              (staro, None, pisu(), razine + " Zadnje objave su od 25. prosinca."), (prazno, hrpe(), None, lj), (prazno, None, pisu(), x),
                              (prazno, None, None, U.TX["hr"]["nista"]), (None, hrpe(), None, lj), (None, None, pisu(), x)):
            self.assertEqual(self.red(v, h, p)[0], hoce)
        self.assertTrue(staro["staro"])

    def test_without_any_of_the_three(self):
        _line, t, html = self.red(None, hrpe(), None)                                       # only the ladder: its heading stays
        self.assertIn(f"<h3 id=g-hrpe>{makro_hrpe.TX['hr']['h2']}</h3>", html)
        self.assertNotIn("X-u", t)
        _line, t, html = self.red(self.v, None, None)
        self.assertEqual(re.findall(r"<h3[^>]*>", html), ["<h3>", "<h3>"])
        self.assertNotIn("jednoj velikoj burzi", t)
        _line, t, html = self.red(None, None, pisu(1, 0))
        self.assertIn("Premalo podataka: čije su oklade propale piše samo 1 od 64 računa.", t)
        with mock.patch.object(xpise, "load", return_value=None):
            prazno = trzisteapp.makro({"M": {"now": NOW, "status": {}, "fng": [], "likvidacije": None}, "hr": ({}, None), "en": ({}, None)})
        self.assertIn(f"<div class=mk-z id=g-likv><b>{trzisteapp.T['hr']['rows']['likv']}</b><small>Podaci se još skupljaju.</small></div>", prazno)

    def test_the_charts_stand_in_the_row_as_they_are(self):
        """The lane smjer/silom puts its cards above them and checks it the same way."""
        with mock.patch.object(xpise, "load", return_value=None):
            for lang in ("hr", "en"):
                self.assertEqual(trzisteapp._likv(lang, {"likvidacije": self.v}, {}), (U.red(lang, self.v), U.html(lang, self.v)))
        with mock.patch.object(xpise, "load", return_value=pisu()):
            _line, html = trzisteapp._likv("hr", {"likvidacije": self.v, "now": NOW, "hrpe": hrpe()}, {})
        a, _, b = U.html("hr", self.v).partition("</section><section class='msc lq'>")
        self.assertTrue(html.startswith(a + "</section><section class='msc xp-d' id=g-cije>"))      # nothing of theirs is touched, the X block only stands between them
        self.assertIn("</section><section class='msc lq'>" + b, html)

    def test_a_fault_of_the_x_block_takes_nothing_with_it(self):
        with mock.patch.object(xpisestr, "blok", side_effect=RuntimeError("x")):
            _line, t, _html = self.red(self.v, hrpe(), pisu())
        self.assertIn(U.TX["hr"]["h_a"], t)
        self.assertIn(makro_hrpe.TX["hr"]["h2"], t)

    def test_the_x_block_without_the_charts(self):
        _line, t, html = self.red(None, hrpe(), pisu())
        self.assertLess(t.index(U.TX["hr"]["sto_je"]), t.index("Čije su oklade propale"))
        self.assertLess(html.index("id=g-cije"), html.index("id=g-hrpe"))

    def test_a_source_that_is_switched_off(self):
        """makrosit/izvori.json: a 0 for x or coingecko takes everything made of it off that place, and only off that place."""
        bez = slozi(dani(300, 310) + self.TR, {"BTC": [], "ETH": []})
        def ucitaj(now=None, s_cijenom=True):
            return self.v if s_cijenom else bez
        with mock.patch.object(P, "ucitaj", ucitaj):
            for x, cg, ima_x, ima_cijenu in ((1, 1, True, True), (0, 1, False, False), (1, 0, True, False)):
                with prekidaci.samo(x={"app": x, "javno": x}, coingecko={"app": cg, "javno": cg}):
                    _line, t, html = self.red("spremljeno", hrpe(), pisu(), mjesto="app")
                    self.assertEqual(("X-u" in t, "https://x.com/" in html, "Bitcoin 48.000 $" in t), (ima_x, ima_x, ima_cijenu))
                    self.assertIn(makro_hrpe.TX["hr"]["h2"], t)
                    for lang in ("hr", "en"):
                        with mock.patch.object(xpise, "load", return_value=pisu()):
                            javno = makrosit.page(lang, {"M": {"now": NOW, "status": {}, "fng": [], "mjesto": "javno", "hrpe": hrpe()}, "hr": ({}, None), "en": ({}, None)})
                        # the links here belong to the two prices, and a price needs the present one beside it
                        self.assertEqual(("id=g-likv>" in javno, "https://x.com/" in javno, "Data by CoinGecko API" in javno), (ima_x, ima_cijenu, ima_cijenu))
                        self.assertEqual(len(re.findall(r"\b(?:na X-u|on X)\b", javno)) > 0, ima_x)        # nor in the questions, the sources and what search engines read
                        self.assertIn("id=g-hrpe>", javno)
                        self.assertEqual(makro_hrpe.TX[lang]["uvod"] in tekst(javno).replace(U.TX[lang]["sto_je"], ""), not ima_x)      # said once, by the section above when it is there
            with prekidaci.samo(x={"app": 0}):                                              # off in the app, on the public page nothing changes
                self.assertNotIn("X-u", self.red("spremljeno", hrpe(), pisu(), mjesto="app")[1])
                self.assertIsNotNone(U.podaci_za({"mjesto": "javno"}))


if __name__ == "__main__":
    unittest.main()
