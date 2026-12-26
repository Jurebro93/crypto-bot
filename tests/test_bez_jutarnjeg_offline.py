"""26.12. (vlasnik: "Makni jutarnji report ne zelim ga vise"): it does not start, no page, menu or setting offers it."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def src(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


class Gone(unittest.TestCase):
    def test_start_sh_does_not_start_it(self):
        self.assertFalse([ln for ln in src("start.sh").splitlines() if "run_report.py" in ln and not ln.lstrip().startswith("#")])

    def test_no_page_menu_or_setting(self):
        from ui import html
        self.assertNotIn("/izvjestaj", [p["href"] for _s, items in html.SECTIONS for p in items])
        self.assertNotIn("email_report", src("ui/settings.py"))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "ui", "reportpage.py")))
        self.assertIn('return self._redirect("/pregled", code=302)', src("run_ui.py"))   # an old link still leads somewhere


if __name__ == "__main__":
    unittest.main()
