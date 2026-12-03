"""3.12. (SEO, "Crawled - currently not indexed"): the upgraded hubs /solana-meme-coins, /rug-check and
/meme-coin-season-index (+ /hr twins): filters, charts, the "today" paragraph, the check box, FAQ JSON-LD, links between
the hubs. With data every element is there; without data none of them is rendered (no dash, no 0 placeholder)."""
import json
import os
import re
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from market import store  # noqa: E402
from ui import coins, coinseo, hubviz, public  # noqa: E402
from ui import marketpub as M  # noqa: E402
from tests.test_coins_offline import tok  # noqa: E402
from tests.test_marketpub_offline import D, _market  # noqa: E402
from tests.seo_kandidati import setUpModule, tearDownModule  # noqa: E402,F401

COINS = ("/solana-meme-coins", "/hr/solana-meme-coini")
RUG = ("/rug-check", "/hr/provjera")
SEASON = ("/meme-coin-season-index", "/hr/indeks-sezone-meme-coina")


def _list(n=30):
    out = []
    for i in range(n):
        mc = 2e6 * (n - i) ** 2
        t = tok(f"Mint{i:04d}", f"C{i}", mc, liq=mc * 0.02, name=f"Coin {i}")
        t["stats24h"]["priceChange"] = (i % 7) * 4 - 12
        t["audit"] = {"mintAuthorityDisabled": i % 5 != 0, "freezeAuthorityDisabled": True,
                      "topHoldersPercentage": 10 + i, "devBalancePercentage": i % 9}
        out.append(t)
    return out


def _main(html):
    """The page's own content, without its <style> and <script> blocks."""
    m = html.split("<main")[1].split("</main>")[0]
    return re.sub(r"<(style|script)\b.*?</\1>", "", m, flags=re.S)


def _ld(html, typ):
    for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        d = json.loads(m)
        if d.get("@type") == typ:
            return d
    return None


class Hubs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = coins.DB, store.DB, os.environ.get("KOL_DB"), os.environ.get("DUGO_DB")
        coins.DB = os.path.join(self.tmp, "public.db")
        os.environ["KOL_DB"] = os.path.join(self.tmp, "kol.db")
        os.environ["DUGO_DB"] = os.path.join(self.tmp, "dugo.db")
        os.environ["RENDER_EXTERNAL_URL"] = "https://example.com"
        public._cache.clear()

    def tearDown(self):
        coins.DB, store.DB = self.old[:2]
        for k, v in (("KOL_DB", self.old[2]), ("DUGO_DB", self.old[3])):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        os.environ.pop("RENDER_EXTERNAL_URL", None)
        M._cache.update(t=0, d=None)
        public._cache.clear()

    def _with_data(self):
        coins.store(coins.pick(_list()), now=int(time.time()))
        store.DB = os.path.join(self.tmp, "market.db")
        _market(store.DB)
        M.snapshot(force=True)
        public._cache.clear()

    def _page(self, path):
        code, raw, _ = public.route(path)
        self.assertEqual(code, 200, path)
        return raw.decode()

    def test_coin_list_with_data(self):
        self._with_data()
        for path in COINS:
            html = self._page(path)
            m = _main(html)
            self.assertIn("class=hztoday", m, path)
            self.assertIn("data-hzf=lbt", m)
            self.assertIn("id=lbt", m)
            self.assertIn("data-f=lbt", m)                             # the secnav pager re-counts after a filter
            self.assertIn("data-v='mc:1e9:'", m)
            self.assertRegex(m, r'<tr data-q="[^"]*" data-mc=\d+ data-c=-?[\d.]+ data-r=\d')
            self.assertGreaterEqual(m.count("class=hzv"), 3, path)
            self.assertIn("/rug-check/c0" if path == COINS[0] else "/hr/provjera/c0", m)
            for href in (("/pricing", "/check-influencer", "/rug-check", "/meme-coin-season-index") if path == COINS[0]
                         else ("/hr/cijene", "/hr/provjeri-influencera", "/hr/provjera", "/hr/indeks-sezone-meme-coina")):
                self.assertIn(f"href={href}>", m, (path, href))
            faq = _ld(html, "FAQPage")
            self.assertTrue(faq and len(faq["mainEntity"]) >= 4, path)
            self.assertIsNotNone(_ld(html, "ItemList"))
            self.assertIsNone(re.search(r"\bNone\b|\bnan\b", m), path)

    def test_rug_hub_with_data(self):
        self._with_data()
        for path in RUG:
            html = self._page(path)
            m = _main(html)
            self.assertIn("class=hzq", m)
            box = json.loads(re.search(r"class=hzq data-l='([^']*)'", m).group(1).replace("&quot;", '"'))
            self.assertIn(["c0", "C0", "Coin 0", "Mint0000"], box)
            self.assertIn("class=hztoday", m)
            self.assertIn("class=hzx", m)
            self.assertGreaterEqual(m.count("<details><summary><span>"), 7)
            self.assertIn("data-hzf=rgt", m)
            self.assertIn(f"data-id='{coinseo.RUG_VIDEO[0]}'", m)
            self.assertNotIn("<iframe", m)                              # the player loads only on a tap
            self.assertIn("i.ytimg.com/vi/", m)
            self.assertTrue(_ld(html, "FAQPage"))
            self.assertIn("href=/pricing>" if path == RUG[0] else "href=/hr/cijene>", m)
        self.assertIn("Kako kupiti", self._page("/hr/kako-kupiti"))       # the buy hub is untouched

    def test_season_with_data(self):
        self._with_data()
        for path in SEASON:
            html = self._page(path)
            m = _main(html)
            self.assertIn("class=hztoday", m)
            self.assertIn("class=mrg", m)
            self.assertIn("data-d=7", m)
            self.assertIn("&quot;lo&quot;", m)
            self.assertIn("hzst", m)                                    # hot / neutral / cold days
            self.assertIn("href=/rug-check>" if path == SEASON[0] else "href=/hr/provjera>", m)
            self.assertIn("href=/check-influencer>" if path == SEASON[0] else "href=/hr/provjeri-influencera>", m)
            self.assertTrue(_ld(html, "FAQPage"))
            self.assertIn("dateModified", html)
            self.assertNotIn("<b>–</b>", m)                             # a card without data is left out

    def test_without_data(self):
        store.DB = os.path.join(self.tmp, "missing.db")
        M.snapshot(force=True)
        public._cache.clear()
        for path in COINS + RUG:
            m = _main(self._page(path))
            for cls in ("class=hztoday", "class=hzv", "data-hzf", "class=hzq", "class=hzx"):
                self.assertNotIn(cls, m, (path, cls))
            self.assertNotIn("<b>–</b>", m)
            self.assertNotIn("<b>0</b>", m)
        for path in SEASON:
            m = _main(self._page(path))
            self.assertNotIn("class=hztoday", m)
            self.assertNotIn("class=mrg", m)

    def test_helpers_skip_empty(self):
        self.assertEqual(hubviz.columns("t", "", []), "")
        self.assertEqual(hubviz.columns("t", "", [("a", 0, "#000")]), "")
        self.assertEqual(hubviz.stack("t", "", []), "")
        self.assertEqual(hubviz.check_box([], "/rug-check/{s}", "l", "p", "b", "n"), "")
        self.assertEqual(M.season_today([(i * D, 50.0, "", {}) for i in range(5)], 4 * D, 0, "en"), "")
        reg = [(i * D, 40.0 + i, "", {}) for i in range(40)]
        txt = M.season_today(reg, 39 * D, 39 * D, "hr")
        self.assertIn("7 bodova više", txt)
        self.assertIn("vruće", txt)


if __name__ == "__main__":
    unittest.main()
