"""HK5 (9.12.2026): the judges' page /hackathon and the token check, offline.

Covered: the one-click examples (a rug in the first 6 hours, a graduation from a wallet with earlier graduations): on
/hackathon only as links that carry the kind (?example=rug), never an address and never ?pool=; no link for an example
that does not exist; the check resolves the kind from the tracker's summary and checks nothing for an unknown one.
"""
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from longtail import check as K  # noqa: E402
from tests import test_lt2_check_offline as LC  # noqa: E402
from tests.test_lt2_check_offline import hk_main, hk_part, summary_with, wallet  # noqa: E402
from ui import ltcheck as P  # noqa: E402

UA = "Mozilla/5.0 (X11; Linux x86_64)"
B58 = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")


class Examples(LC.HkBase):
    def with_examples(self, rug="rug", creator=("cr", 4)):
        self.rug = wallet(rug) if rug else None
        self.cr = wallet(creator[0]) if creator else None
        self.block["examples"] = {"rug": self.rug,
                                  "creator": {"pool": self.cr, "prior": creator[1]} if creator else None}

    def test_two_links_under_the_form_with_the_kind_only(self):
        self.with_examples()
        for lang, rug, cr in (("en", "A rug in the first 6 hours →", "From a wallet with 4 earlier graduations →"),
                              ("hr", "Rug u prvih 6 sati →", "Od novčanika s 4 ranija bondanja →")):
            html = self.page(lang)
            lead = hk_part(html, "answers", "numbers")
            path = P.PATHS[lang]
            self.assertIn(f'<a href="{path}?example=rug">{rug}</a>', lead)
            self.assertIn(f'<a href="{path}?example=creator">{cr}</a>', lead)
            self.assertLess(lead.index("<form class=hk-form"), lead.index("?example=rug"))   # under the form
            for addr in (self.rug, self.cr):
                self.assertNotIn(addr, html)
            self.assertNotIn("?pool=", html)
            self.assertIsNone(B58.search(hk_main(html)), lang)
            self.assertEqual(html.count(f'href="{path}"'), 2)       # the two lines the page already had
            self.assertEqual(lead.count("<h3>"), 5)

    def test_no_link_for_an_example_that_does_not_exist(self):
        for ex in ({"rug": None, "creator": None}, None, {"rug": "not an address", "creator": {"pool": "x"}}):
            if ex is None:
                self.block.pop("examples", None)                     # a copy computed before HK5
            else:
                self.block["examples"] = ex
            for lang in ("en", "hr"):
                html = self.page(lang)
                self.assertNotIn("?example=", html, ex)
                self.assertNotIn("<p class=hk-ex>", html, ex)
        self.with_examples(creator=None)
        html = self.page("en")
        self.assertIn("?example=rug", html)
        self.assertNotIn("?example=creator", html)
        for prior in (0, True, "4", None):                            # a count that is not a whole number above 0
            self.with_examples(rug=None, creator=("cr", prior))
            html = self.page("en")
            self.assertNotIn("?example=", html, prior)

    def test_croatian_forms_of_the_count(self):
        ex = {"rug": None}
        for n, want in ((1, "s 1 ranijim bondanjem"), (3, "s 3 ranija bondanja"), (5, "s 5 ranijih bondanja"),
                        (21, "s 21 ranijim bondanjem"), (12, "s 12 ranijih bondanja")):
            ex["creator"] = (wallet("cr"), n)
            (_h, label), = P.example_links("hr", ex)
            self.assertIn(want, label, n)
        ex["creator"] = (wallet("cr"), 1)
        self.assertEqual(P.example_links("en", ex)[0][1], "From a wallet with 1 earlier graduation")

    def test_the_check_page_resolves_the_kind_and_shows_the_links(self):
        self.with_examples()
        seen = []

        def fake_check(text=None, **kw):
            seen.append((text, kw.get("pool")))
            raise RuntimeError("stop here")                          # the page answers with its calm sentence
        with summary_with(self.block), mock.patch.object(K, "check", fake_check):
            for kind, pool in (("rug", self.rug), ("creator", self.cr)):
                code, body = P.handle("GET", P.PATHS["en"], {"example": kind}, None, "1.2.3.4", UA, "en")
                self.assertEqual(code, 200)
                self.assertEqual(seen[-1], (None, pool))
            n = len(seen)
            for qs in ({"example": "alive30"}, {"example": ""}, {"example": "rug" * 50}, {}):
                code, body = P.handle("GET", P.PATHS["hr"], qs, None, "1.2.3.4", UA, "hr")
                html = body.decode()
                self.assertEqual(code, 200)
                self.assertIn('method=post action="/hr/provjera-bondanja"', html)   # the empty form
            self.assertEqual(len(seen), n)                            # nothing was checked
            self.assertIn(f'href="{P.PATHS["hr"]}?example=rug"', html)
            self.assertIn(f'href="{P.PATHS["hr"]}?example=creator"', html)
        self.block["examples"] = {"rug": None, "creator": None}
        with summary_with(self.block), mock.patch.object(K, "check", fake_check):
            html = P.handle("GET", P.PATHS["en"], {"example": "rug"}, None, "1.2.3.4", UA, "en")[1].decode()
            self.assertEqual(len(seen), n)                            # no such graduation: the form, no check
            self.assertNotIn("?example=", html)


if __name__ == "__main__":
    unittest.main()
