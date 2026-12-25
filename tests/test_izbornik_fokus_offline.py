"""25.12. (pregled dizajna, stavka 11): the public phone menu had a 28x34 px button with the FAQ's line under it and
opened over its own button; the closed side menu of the app kept its links in the keyboard order; the token search field
showed no focus. Checked in the browser at 320, 360, 390 and 1440 px; here the rules that do it."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ui import html, sitenav, tokens  # noqa: E402


def rule(css, sel):
    return re.search(r"(?:^|[}\n])\s*" + re.escape(sel) + r"\{([^}]*)\}", css).group(1)


class Izbornik(unittest.TestCase):
    def test_public_phone_menu(self):
        box, btn, panel = (rule(sitenav.CSS, s) for s in (".mnav", ".mnav summary", ".mnav>div"))
        self.assertIn("border:0", box)                      # not the FAQ's line (ui/landing: details{border-bottom})
        self.assertIn("padding:0", box)
        self.assertIn("width:44px;height:44px", btn)
        self.assertIn("top:calc(100% + 14px)", panel)       # under the 64 px header, not over the button

    def test_closed_side_menu_leaves_the_keyboard_order(self):
        self.assertIn("visibility:hidden", re.search(r"aside\.side\{position:fixed[^}]*\}", html.NAV_CSS).group(0))
        self.assertIn("visibility:visible", rule(html.NAV_CSS, "body.nav-open aside.side"))
        # only the phone's sliding menu: the rule sits in the 1000 px block, the wide screen's menu is always there
        self.assertLess(html.NAV_CSS.index("@media(max-width:1000px){\n .menu-btn"), html.NAV_CSS.index("aside.side{position:fixed"))

    def test_token_search_shows_its_focus(self):
        for css in (tokens.CSS, tokens.MC_CSS):
            self.assertIn("box-shadow", rule(css, ".tk-fld:focus-within"))


if __name__ == "__main__":
    unittest.main()
