"""The quantum-resistant crypto guide (5.12.2026): both languages render with every interactive piece, FAQ structured
data, no external script and no fixed width that could overflow a 372 px phone. No network."""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import blog, blogquantum as Q, blogsources as BS, public  # noqa: E402

PAGES = (("en", "/blog/quantum-resistant-crypto"), ("hr", "/hr/blog/kvantno-otporne-kriptovalute"))


def _page(path):
    public._cache.clear()
    code, raw, _ = public.route(path)
    return code, raw.decode()


class QuantumGuide(unittest.TestCase):
    def setUp(self):
        os.environ["RENDER_EXTERNAL_URL"] = "https://example.com"

    def tearDown(self):
        os.environ.pop("RENDER_EXTERNAL_URL", None)

    def test_both_languages_render_with_widgets(self):
        for lang, path in PAGES:
            code, html = _page(path)
            self.assertEqual(code, 200, path)
            self.assertNotIn("<!--w:", html, path)
            for wid in (f"id=pqt{lang}", f"id=pqc{lang}", f"id=pqf{lang}", f"id=pqq{lang}", f"id=pql{lang}"):
                self.assertIn(wid, html, (path, wid))
            self.assertIn("class=bv ", html)                  # the signature-size chart
            self.assertIn("nav class=toc", html)
            self.assertEqual(html.count("<tr data-s="), len(Q.ROWS), path)

    def test_hreflang_pair(self):
        html = _page(PAGES[0][1])[1]
        self.assertIn('hreflang=hr href="https://example.com/hr/blog/kvantno-otporne-kriptovalute"', html)

    def test_faq_structured_data(self):
        for lang, path in PAGES:
            html = _page(path)[1]
            graphs = [json.loads(x.replace("<\\/", "</")) for x in
                      re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
            faq = [g for d in graphs for g in d.get("@graph", [d]) if g.get("@type") == "FAQPage"]
            self.assertEqual(len(faq), 1, path)
            self.assertTrue(6 <= len(faq[0]["mainEntity"]) <= 8)
            self.assertEqual(faq[0]["inLanguage"], lang)

    def test_no_external_scripts_or_requests(self):
        for _lang, path in PAGES:
            main = re.search(r"<main.*?</main>", _page(path)[1], re.S).group(0)
            self.assertNotRegex(main, r"<script[^>]+src=")
            for js in re.findall(r"<script>(.*?)</script>", main, re.S):
                self.assertNotRegex(js, r"fetch\(|XMLHttpRequest|localStorage|https?://")

    def test_no_fixed_widths_that_overflow(self):
        css = Q.CSS
        for w in re.findall(r"(?<![-\w])(?:min-)?width:(\d+)px", css):
            self.assertLessEqual(int(w), 200, w)
        for _lang, path in PAGES:
            main = re.search(r"<main.*?</main>", _page(path)[1], re.S).group(0)
            for w in re.findall(r"style=['\"][^'\"]*?(?<![-\w])width:(\d+)px", main):
                self.assertLessEqual(int(w), 340, w)

    def test_sources_exist_and_listed(self):
        for k in Q.sources_used():
            self.assertIn(k, BS.S, k)
        self.assertEqual(len(BS.POSTS["quantum-resistant-crypto"]), 5)
        html = _page(PAGES[0][1])[1]
        self.assertIn("Checked on 5 December 2026", html)
        self.assertIn("Provjereno 5. prosinca 2026", _page(PAGES[1][1])[1])

    def test_self_check_answers_cover_every_choice(self):
        for lang in ("en", "hr"):
            a, t = Q.ANS[lang], Q.T[lang]
            for c, _l in t["chains"]:
                kinds = [k for k, _ in t["kinds"][c]] or ["*"]
                for kd in kinds:
                    sents = [s for s, _ in t["sent"]] if (c, kd) in (("btc", "leg"), ("eth", "eoa")) else ["*"]
                    for s in sents:
                        self.assertTrue(f"{c}.{kd}.{s}" in a or f"{c}.{kd}.*" in a or f"{c}.*.*" in a,
                                        (lang, c, kd, s))
            self.assertEqual(set(Q.ANS["en"]), set(Q.ANS["hr"]))

    def test_meme_token_row_is_not_pq(self):
        row = [r for r in Q.ROWS if r[0].startswith('"Quantum"')][0]
        self.assertEqual(row[2], "none")
        self.assertIsNotNone(blog.get("quantum-resistant-crypto"))


if __name__ == "__main__":
    unittest.main()
