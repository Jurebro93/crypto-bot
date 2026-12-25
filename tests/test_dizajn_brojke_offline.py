"""25.12. (design check, item 8): one coin page said -15 % and -9 % for the same 30 days, its opinion quoted the
day's price numbers under live ones and named the model, and the app's "Starost" was the age of whichever pool the
live pair was. No network."""
import json
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_ui  # noqa: E402,F401
import test_raspon_stranice_offline as RB  # noqa: E402
import test_tokenstranice_offline as TT  # noqa: E402
from tokenstranice import misljenje, podaci  # noqa: E402
from ui import bogatije, graf, pages, public, tokenstranica as T  # noqa: E402

D, NOW, A = RB.D, RB.NOW, RB.A


def broj(s):
    return float(s.replace("\u2212", "-").replace(",", ".").replace("%", "").replace("\xa0", "").strip())


class JedanPomak(RB.Base):
    def test_the_same_rule_everywhere(self):
        px = [(NOW - k * D, 1 + ((k * 7) % 11) / 10 + k / 50) for k in range(60)][::-1]
        daily = [(t, c, c, c, c, 1.0) for t, c in px]
        for n in (7, 30):
            self.assertAlmostEqual(T.promjena(px, n), podaci._ago(daily, n), places=2)
        w = bogatije._window(px, now=NOW)
        self.assertEqual((w[0], w[-1]), (px[-31], px[-1]))
        c = (px[-1][1] / px[-31][1] - 1)
        h = graf.html("x", [{"kind": "candles", "data": px}], {"ranges": (7, 30), "default": "30d", "from_close": True}, "en")
        cap = re.search(r'data-k="30d">.*?<span class="gf-(?:pos|neg)">\(([^)]*)\)', h, re.S).group(1)
        self.assertEqual(cap, graf.fmt(c, "spct", "en"))
        old = graf.html("x", [{"kind": "candles", "data": px}], {"ranges": (7, 30), "default": "30d"}, "en")
        self.assertNotIn(cap, re.search(r'data-k="30d">.*?</p>', old, re.S).group(0))   # other charts are as they were

    def test_verdict_chart_statistics_and_text_of_one_page(self):
        self.refresh()
        self.rebuild([])
        for slug, h in (("mida", self.pages("mida")["en"]),):
            cap = broj(re.search(r'data-k="30d">.*?<span class="gf-(?:pos|neg)">\(([^)]*)\)', h, re.S).group(1))
            ver = re.search(r"Over the last 30 days the price (rose|fell) ([\d.]+)%", h)
            stat = re.search(r"Change 7 / 30 / 90 days</td>.*?</tr>", h, re.S).group(0)
            s30 = broj(re.sub(r"<[^>]+>", "", stat.split(" / ")[-2]))
            self.assertAlmostEqual(broj(ver.group(2)) * (1 if ver.group(1) == "rose" else -1), cap, delta=0.06)
            self.assertAlmostEqual(s30, cap, delta=0.51, msg=slug)
            rest = re.findall(r"From \$[\d.]+ to \$[\d.]+ \(([^)]*)%\)|went from \$[\d.]+ to \$[\d.]+ \(([^)]*)%\)", h)
            self.assertGreaterEqual(len(rest), 2)       # the summary and the question
            for x in rest:
                self.assertAlmostEqual(broj(x[0] or x[1]), cap, delta=0.51, msg=slug)


STARO = ("The token trades at $0.1155 and is up 4.1% in 24 hours, but down 9% over 30 days. Its market cap is $119.2M. "
         "Liquidity across its pools is $3.5M. The price was higher one hour after 58% of 12 calls, and +3% after 24 "
         "hours of a call. Volume was above $50k on 29 of 30 days; the price fell 52% in 90 days.")
STARO_HR = ("Cijena je 0,1155 $ i porasla je 4,1 % u 24 sata. Tržišna vrijednost je 119,2M $. Likvidnost svih poolova je "
            "3,5M $. Promjena cijene je -9 % u 30 dana. Sat nakon poziva cijena je bila viša u 58 % slučajeva. "
            "Tipičan dan ima raspon od 7,2 %.")


class Misljenje(RB.Base):
    def test_a_stored_opinion_is_shown_without_the_days_price_numbers(self):
        o = T.bez_dnevnih({"text": STARO, "risks": ["Down 52% in 90 days", "Top 10 holders own 44% of the supply"]})
        self.assertEqual(o["text"], "Liquidity across its pools is $3.5M. The price was higher one hour after 58% of 12 "
                                    "calls, and +3% after 24 hours of a call. Volume was above $50k on 29 of 30 days.")
        self.assertEqual(o["risks"], ["Top 10 holders own 44% of the supply"])
        self.assertEqual(T.bez_dnevnih({"text": STARO_HR})["text"],
                         "Likvidnost svih poolova je 3,5M $. Sat nakon poziva cijena je bila viša u 58 % slučajeva. "
                         "Tipičan dan ima raspon od 7,2 %.")
        for keep in ("Typical daily range of 12 % and steady volume on 20 of 30 days.",
                     "After days when Bitcoin rose 3 % or more it was higher 72 hours later on 12 of 20 such days.",
                     "The price is 72% under the highest point of the 400 days we hold.",
                     "Zadnja cijena je 72 % ispod najviše točke u 400 dana povijesti."):
            self.assertEqual(T.bez_dnevnih({"text": keep})["text"], keep)

    def test_page_block_has_no_model_and_no_numbers(self):
        op = {"ts": NOW, "model": "gpt-6-luna", "en": {"text": STARO, "risks": []}, "hr": {"text": STARO_HR, "risks": []}}
        for lang in ("en", "hr"):
            h = T.opinion_html(op, {"enough": 1}, lang)
            for s in ("gpt", "119", "0.1155", "0,1155", "4.1", "4,1", "model"):
                self.assertNotIn(s, h, (lang, s))
            self.assertIn("3.5M" if lang == "en" else "3,5M", h)
        only = {"ts": NOW, "en": {"text": "It is up 4.1% in 24 hours. Its market cap is $119.2M.", "risks": []}}
        self.assertIn(T.L["en"]["op_none"], T.opinion_html(only, {"enough": 1}, "en"))

    def test_new_opinions_are_not_given_them(self):
        self.refresh()
        con = TT.TS.ro()
        d = TT.TS.page(con, mint=A)["data"]
        con.close()
        self.assertTrue(d["now"]["mcap"] and d["chg"]["30d"] is not None)
        facts = "\n".join(podaci.basis(d)["facts"])
        for w in ("Market cap", "Price change", "Fully diluted"):
            self.assertNotIn(w, facts)
        self.assertIn("Liquidity", facts)
        self.assertTrue(json.dumps(podaci.basis(d)).startswith(podaci.BASIS_MARK))   # stored opinions stay valid
        self.assertIn("Never state the current price", misljenje.INSTR)


class Starost(RB.Base):
    def test_age_of_the_token_not_of_the_pool(self):
        self.refresh()
        redak = lambda h: re.search(r"<div><span>Starost( poola)?</span><b>([^<]*)</b>", h).groups()  # noqa: E731
        h = self.app(A)
        dob = re.search(r"Dob</td><td class=n><b>(\d+) dana", h).group(1)
        self.assertEqual(redak(h), (None, f"{dob} d"))
        # the live pair flips to another, younger pool: the row does not
        view = T.app_view(A, {})
        a = pages._starost(A, view, {"pairCreatedAt": (NOW - 300 * D) * 1000}, NOW)
        self.assertEqual(a, pages._starost(A, view, {"pairCreatedAt": (NOW - 9 * D) * 1000}, NOW))
        self.assertEqual(a, ("Starost", f"{dob} d"))

    def test_without_a_page_the_databases_then_the_pool_by_its_name(self):
        with mock.patch("ui.midcaplist.paths", lambda: {"midcap": os.environ["MIDCAP_DB"], "kol": None}):
            self.assertEqual(pages._starost(A, None, {"pairCreatedAt": (NOW - 9 * D) * 1000}, NOW)[0], "Starost")
            lab, txt = pages._starost("Nema", None, {"pairCreatedAt": (NOW - 9 * D) * 1000}, NOW)
        self.assertEqual(lab, "Starost poola")
        self.assertRegex(txt, r"^\d+ d$")
        self.assertEqual(RB.walk_en("<span>Starost poola</span>"), ([], "<span>Pool age</span>"))


if __name__ == "__main__":
    unittest.main()
