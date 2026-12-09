"""Public site menu: every group has links in both languages, plugins can add items, landing shows menu + board."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import public, sitenav  # noqa: E402


class SiteNav(unittest.TestCase):
    def test_menu_both_languages(self):
        for lang in ("en", "hr"):
            m = sitenav.menu(lang)
            # 8.12. (IZBORNIK, revizija, prijedlog 7): five groups that mirror the app's menu (it was coins, kols,
            # tools, learn)
            # 9.12. (HK-STRANICE): + the Hackathon group first while ui/hackathon.MENU is on
            self.assertEqual([g[0] for g in m], ["hackathon", "tokens", "kols", "market", "guide", "pricing"])
            for _k, _label, hub, _d, rows in m:
                self.assertTrue(rows, hub)
                self.assertEqual(rows[0][0], hub)                          # the hub leads its group
                self.assertTrue(all(h.startswith("/hr/") == (lang == "hr") for h, _n, _x in rows if h != "/blog"))
        self.assertIn("/solana-meme-coins/gainers", sitenav.nav("en"))
        self.assertIn("/hr/provjera", sitenav.mobile("hr"))
        # 8.12.: the footer is one line of hubs (it had every row of the menu, 39 links); the tool categories stay in
        # the Guide dropdown of the top bar
        self.assertNotIn("/best-crypto-tools/", sitenav.footer("en"))
        self.assertIn("/best-crypto-tools/", sitenav.nav("en"))

    def test_plugin_items(self):
        import types
        mod = types.ModuleType("fakeplug")
        # an old group key ("learn") still works; a row can name the row it goes right after
        mod.nav_items = lambda lang: [("learn", "/blog/category/guides", "Guides", "How-tos"),
                                      ("learn", "/x-after-blog", "After blog", "", "/blog")]
        sys.modules["fakeplug"] = mod
        old = sitenav.PLUGINS
        sitenav.PLUGINS = old + ("fakeplug", "does.not.exist")
        try:
            guide = next(rows for k, _l, _h, _d, rows in sitenav.menu("en") if k == "guide")
            self.assertIn("/blog/category/guides", [h for h, _n, _d in guide])
            self.assertEqual([h for h, _n, _d in guide][:2], ["/blog", "/x-after-blog"])
            self.assertIn("/blog/category/guides", sitenav.nav("en"))     # 8.12.: in the dropdown, not in the footer
            self.assertNotIn("/blog/category/guides", sitenav.footer("en"))
            self.assertNotIn("/x-after-blog", sitenav.footer("en"))       # the footer is a fixed list (sitenav.FOOT)
        finally:
            sitenav.PLUGINS = old

    def test_public_pages_use_menu(self):
        public._cache.clear()
        html = public.route("/glossary")[1].decode()
        self.assertIn("class=fcols", html)
        self.assertIn("class=ddm", html)


if __name__ == "__main__":
    unittest.main()
