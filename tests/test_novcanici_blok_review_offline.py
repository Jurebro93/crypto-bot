"""NOVCANICI-BLOK review (9.12.): three things the block and the wallet list said wrong.

    * the app's block sat right above the registry's wallet rows (short addresses, wallet links) and said "adrese
      novčanika ne prikazujemo" / "no wallet address is shown"; only the public page (no address ever) says that now
    * "Ovim tokenom trgovalo je 21 novčanika koje pratimo": the Croatian sentence takes the count's own form
      (1, 21: trgovao je ... novčanik koji; 2-4, 22-24: trgovala su ... novčanika koja; 5-20: trgovalo je ...
      novčanika koje); English is unchanged
    * the full wallet table's "Ocjena" column (the copy ranking) carried the profitability score's tip and glossary
      entry once its header lost "za kopiranje"

Offline: answers passed in directly, no database, no network, no translation call."""
import os
import re
import sys
import time
import unittest
from html import unescape
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import pages, tokenstranica as T  # noqa: E402

NOW = int(time.time())
D = 86400
ADDR = "Rv01kP3vN8rT2yLc5hJ9dF4gB6sXeU1oRwAqZmQ7xQ"


def text(html):
    html = re.sub(r"<style\b.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))


def week(k=3, p=1):
    return {"d7": {"kupilo": k, "prodalo": p, "od_ts": NOW - 7 * D, "puni": True},
            "dugo": {"novcanika": k + p, "od_ts": NOW - 14 * D, "puni": False}}


class AppNote(unittest.TestCase):
    def test_app_block_does_not_claim_no_address_above_the_wallet_rows(self):
        sight = [{"wallet": ADDR, "role": "early_buyer", "ts": NOW - 3600, "sol_in": 1.5}]
        with mock.patch("wallets.potoken.za_token", return_value=week()), \
                mock.patch("ui.data.sightings", return_value=sight), mock.patch("ui.data.q", return_value=[]), \
                mock.patch("ui.data.copy_rank", return_value={}), mock.patch("wallets.dokazani.latest", return_value=[]):
            html = pages._smart_html("M", {}, NOW, "TRL")
        t = text(html)
        self.assertIn("Rv01…Q7xQ", t)                                       # the app lists the wallet's short address
        self.assertIn("Samo novčanici koje pratimo, ne svi kupci tokena.", t)
        self.assertIn("Only the wallets we track, not every buyer of the token.", t)
        self.assertNotIn("adrese novčanika ne prikazujemo", t)
        self.assertNotIn("no wallet address is shown", t)

    def test_public_block_still_says_it_and_the_delay(self):
        for lang, words in (("hr", ("adrese novčanika ne prikazujemo", "s odgodom od 24 sata")),
                            ("en", ("no wallet address is shown", "24-hour delay"))):
            t = text(T.novcanici_html("M", lang, data=week()))
            for w in words:
                self.assertIn(w, t)


class CroatianCounts(unittest.TestCase):
    def sentence(self, n, lang="hr"):
        a = {"dugo": {"novcanika": n, "od_ts": NOW - 14 * D, "puni": False}}
        return text(T.novcanici_html("M", lang, data=a))

    def test_the_sentence_takes_the_counts_form(self):
        self.assertIn("Ovim tokenom trgovao je jedan novčanik koji pratimo", self.sentence(1))
        for n in (2, 3, 4, 22, 34):
            self.assertIn(f"Ovim tokenom trgovala su {n} novčanika koja pratimo", self.sentence(n))
        for n in (5, 11, 12, 14, 20, 25):
            self.assertIn(f"Ovim tokenom trgovalo je {n} novčanika koje pratimo", self.sentence(n))
        for n in (21, 31, 101):
            self.assertIn(f"Ovim tokenom trgovao je {n} novčanik koji pratimo", self.sentence(n))
        self.assertIn("1.021 novčanik koji pratimo", self.sentence(1021))

    def test_english_unchanged(self):
        self.assertIn("One of the wallets we track traded this token", self.sentence(1, "en"))
        for n in (2, 21, 25):
            self.assertIn(f"{n} of the wallets we track traded this token", self.sentence(n, "en"))


class TableHeader(unittest.TestCase):
    def test_ocjena_column_keeps_the_copy_rankings_explanation(self):
        w = {"wallet": ADDR, "tier": "A", "stats": {"closed": 20}, "score": 70, "ocjena": 60, "sources": {},
             "labels": []}
        marks = {"proven": {}, "followed": set(), "recs": {}, "as_of": None}
        with mock.patch("ui.data.wallets", return_value=[w]), \
                mock.patch.object(pages, "autopilot_marks", return_value=marks):
            _title, html = pages._wallets_table({})
        th = re.search(r'<th class="n">Ocjena\b(?:(?!</th>).)*</th>', html, re.S).group(0)
        self.assertIn('data-gk="copy-ocjena"', th)
        self.assertNotIn("ocjena-profitabilnosti", th)
        self.assertEqual(th.count("class=tip"), 1)
        from ui.help import HELP
        self.assertIn(f'data-tip="{HELP["Ocjena za kopiranje"]}"', th)
        self.assertNotIn("za kopiranje", text(th))                          # the header word stays "Ocjena"


if __name__ == "__main__":
    unittest.main()
