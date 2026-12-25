"""25.12. (vlasnik: "da u svakom trenutku mogu doći do najvažnijih informacija"): the overview behind the button "Izbornik"
(ui/html.PREGLED_SVEGA), the views of /trziste (ui/trziste.VIEWS) and one language per reader (run_ui). Offline."""
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from league import roles  # noqa: E402
from ui import html as H, i18n, kol  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = re.compile(r'<li(?: class=([\w-]+))?><a href="([^"]+)">([^<]+)</a></li>')


def en_dict():
    with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
        return json.load(f)


class Pregled(unittest.TestCase):
    def test_every_page_has_the_button_and_one_list(self):
        for path in ("/tokens", "/token/abc", "/wallet/abc", "/kol/ime", "/racun", "/pregled", "/nema"):
            p = H.page("x", "<h1>x</h1>", path)
            self.assertEqual(p.count("<button type=button class=izb data-sve"), 1, path)
            self.assertEqual(p.count("<dialog class=sve id=sve"), 1, path)
            self.assertLess(p.index("class=izb"), p.index("</header>"), path)
        self.assertEqual(p.count(H.sve_html()), 1)                     # the same list on every screen

    def test_groups_and_links(self):
        self.assertEqual([g for g, _l in H.PREGLED_SVEGA],
                         ["Tržište", "Tokeni koje pratimo", "Influenceri", "Novčanici", "Više o tokenima"])
        hrefs = [h for _g, ls in H.PREGLED_SVEGA for h, _n in ls]
        self.assertEqual(len(hrefs), len(set(hrefs)))
        for g, ls in H.PREGLED_SVEGA:
            self.assertTrue(3 <= len(ls) <= 5, g)
        # what the owner asked for by name, one tap away
        for h in ("/trziste", "/trziste?v=top30", "/trziste?v=makro", "/trziste?v=vijesti", "/market", "/kol#pozivi", "/provjera-ruga"):
            self.assertIn(h, hrefs)

    def test_roles(self):
        found = LINK.findall(H.sve_html())
        self.assertEqual(len(found), sum(len(ls) for _g, ls in H.PREGLED_SVEGA))
        own = {p["href"] for p in H.VLASNIK} | set(H.SAMO_VLASNIK)
        for cls, href, _name in found:
            path = re.split(r"[?#]", href)[0]
            self.assertIn(roles.PAGES.get(path), (None, "prijatelj"), href)         # nothing of an admin or the owner
            self.assertNotIn(path, own)
            self.assertEqual(cls == "r-pri", roles.PAGES.get(path) == "prijatelj", href)
            for role in ("osnovni", "prijatelj") if not cls else ("prijatelj",):    # every link opens for whoever sees it
                self.assertIsNone(roles.deny_get(path, role), (href, role))
        self.assertGreaterEqual(sum(not c for c, h, n in found[-5:]), 3)             # the last group holds 3 for the basic role

    def test_every_word_has_its_english(self):
        d = en_dict()
        words = [g for g, _l in H.PREGLED_SVEGA] + [n for _g, ls in H.PREGLED_SVEGA for _h, n in ls] + ["Izbornik", "Zatvori"]
        for w in words:
            self.assertIn(re.sub(r"\d+", "{0}", w), d, w)
        tok = i18n.LANG.set("en")
        try:
            i18n._static = None
            with mock.patch.object(i18n, "_queue") as q:
                out = i18n.translate("<html lang=hr><body>" + H.sve_html() + "</body></html>")
            q.assert_not_called()
        finally:
            i18n.LANG.reset(tok)
            i18n._static = None
        self.assertIn(">30 largest coins</a>", out)

    def test_nothing_in_it_can_go_stale_or_load(self):
        s = H.sve_html()
        self.assertLess(len(s), 3500)
        for bad in ("<script", "src=", "fetch", "data-ts"):
            self.assertNotIn(bad, s)
        self.assertNotIn("'", H.SVE_JS)                                 # ui/i18n.js reads single-quoted strings as words
        self.assertIn("showModal", H.SVE_JS)

    def test_a_link_works_while_kol_is_open(self):
        """The overview's /kol#makro and /kol#pozivi change only the fragment there: the page's script must follow it."""
        js = kol.KL_JS
        self.assertIn("addEventListener('hashchange',()=>{hod()", js)
        self.assertEqual(js.count("location.hash.slice(1)"), 1)          # one place reads it, at load and on a change
        self.assertTrue(js.rstrip().endswith("hod()})()</script>"))


if __name__ == "__main__":
    unittest.main()
