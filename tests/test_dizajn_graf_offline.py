"""25.12. (design check, item 6): the app's token page had no price chart for tokens the scanner does not follow,
while the public page of the same token drew its daily closes. No network."""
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
from ui import tokenchart  # noqa: E402

D, NOW, A = RB.D, RB.NOW, RB.A


def natpis(html, key="30d"):
    return re.search(rf'data-k="{key}">.*?<p class="gf-cap">(.*?)</p>', html, re.S).group(1)


class Graf(RB.Base):
    def test_app_page_draws_the_closes_of_the_public_page(self):
        self.refresh()
        app, pub = self.app(A), self.pages("mida")
        tc = app[app.index('<div class="tc" id="tc">'):app.index('<div class="ms-panel ms-verdict')]
        hr, en = tc.split('<div class="tc-en"')
        self.assertEqual(natpis(hr), natpis(pub["hr"]))
        self.assertEqual(natpis(en), natpis(pub["en"]))
        # 26.12.: the app names no source; the credit of the licence stands once, at the foot of the page
        self.assertNotIn("Gecko", tc)
        self.assertEqual(app.count("Data by CoinGecko API"), 1)
        self.assertGreater(app.index("Data by CoinGecko API"), app.index('<div class="ms-panel ms-verdict'))
        self.assertNotIn("Graf još nemamo", app)
        self.assertIn('class="tkp-g2 a"', app)            # beside the verdict, where the other chart stands
        self.assertEqual(len(re.findall(r'<figure class="gf"', tc)), 2)
        self.assertEqual(RB.walk_en(tc)[0], [])

    def test_a_token_with_its_own_series_keeps_that_chart(self):
        self.refresh()
        pts = [(NOW - k * 1200, 1e6 + k * 1000) for k in range(60)][::-1]
        with mock.patch("ui.tokenchart.series", return_value=pts):
            app = self.app(A)
        self.assertIn('id="gf-tc-hr"', app)
        self.assertNotIn('id="gf-td-hr"', app)

    def test_without_closes_the_page_says_so(self):
        app = self.app(A)          # no stored page data at all
        self.assertIn("Graf još nemamo za ovaj token.", app)
        self.assertNotIn('id="tc"', app)
        self.assertEqual(RB.walk_en(tokenchart.NEMA)[0], [])

    def test_no_chart_from_old_or_too_few_closes(self):
        px = [(NOW - k * D, 1.0 + k) for k in range(40)][::-1]
        kw = {"now": NOW, "marks": [], "buys": []}
        self.assertIn('data-k="30d"', tokenchart.dnevni_html(A, "X", {"px": px}, **kw))
        self.assertEqual(tokenchart.dnevni_html(A, "X", {"px": px[:-5]}, **kw), "")
        for h in (None, {}, {"px": px[-1:]}):
            self.assertEqual(tokenchart.dnevni_html(A, "X", h, **kw), "")


if __name__ == "__main__":
    unittest.main()
