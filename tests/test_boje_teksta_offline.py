"""25.12. (pregled dizajna, stavka 10): green and orange words and numbers were 3.3:1 and 3.2:1 on white; text needs
4.5:1. Text takes --good-t / --warn-t, the dots, bars and charts keep --good / --warn."""
import glob
import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT = re.compile(r"(?<![\w-])color:\s?(?:var\(--(?:good|warn)(?:,\s*#\w+)?\)|#16a34a|#d97706|#f59e0b)")


def lum(c):
    v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    f = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
    return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]


def contrast(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + .05) / (y + .05)


class Boje(unittest.TestCase):
    def test_the_text_shades_are_readable_and_the_same_everywhere(self):
        from ui import html, landing
        app, pub = (dict(re.findall(r"--([\w-]+):(#[0-9a-f]{6})", c.split("}", 1)[0]))
                    for c in (html.CSS[html.CSS.index(":root{"):], landing.CSS[landing.CSS.index(":root{"):]))
        for v in (app, pub):
            for k in ("good-t", "warn-t"):
                self.assertGreaterEqual(contrast(v[k], "#ffffff"), 4.5, k)
            self.assertEqual(v["good"], "#16a34a")                     # bars, dots and charts: as before
        for k, bg in (("good-t", "goodbg"), ("warn-t", "warnbg")):
            self.assertGreaterEqual(contrast(app[k], app[bg]), 4.5, k)
            self.assertEqual(app[k], pub[k])

    def test_words_coloured_by_the_market_state(self):
        """The colour of the macro page's state badge comes through a variable, so the search below does not see it."""
        from ui import makrosit as M
        self.assertEqual(set(M.STATE_TEXT), set(M.STATE_COLOR))
        for k, c in M.STATE_COLOR.items():
            tint = "#" + "".join(f"{round(int(c[i:i + 2], 16) * .12 + 255 * .88):02x}" for i in (1, 3, 5))
            self.assertGreaterEqual(contrast(M.STATE_TEXT[k], tint), 4.5, k)
        self.assertIn("transparent);color:var(--sct,var(--fg))}", M.CSS)
        self.assertNotIn(";color:var(--sc)", M.CSS)
        self.assertGreaterEqual(contrast(re.search(r"\.db h4\.s\{color:(#\w{6})\}", M.CSS).group(1), "#ffffff"), 4.5)
        h = M.sum_html("en", {"state": "washed", "label": "x", "paragraph": "y", "reasons": []})
        self.assertIn(f"--sc:{M.STATE_COLOR['washed']};--sct:{M.STATE_TEXT['washed']}", h)

    def test_no_text_in_the_pale_shades(self):
        bad = []
        for p in sorted(glob.glob(os.path.join(HERE, "ui", "*.py"))):
            with open(p, encoding="utf-8") as f:
                for i, line in enumerate(f, 1):
                    if TEXT.search(line.replace("::marker{color:", "::marker{")):   # a list's dot is a mark, not text
                        bad.append(f"{os.path.basename(p)}:{i}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
