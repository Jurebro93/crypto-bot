"""The network switch "Solana | BNB Chain" (owner, 8.12.2026: "nema potrebe da na solana meme coinu bude switcher za
BNB chain - odvoji to"): a page about one coin belongs to one network, so single-coin pages carry no switch; the coin
lists (public Solana, public BNB, app BNB, app Tokeni) keep it. Every coin page keeps its way back to the list. No network."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import bnbmreza as B, coins, public  # noqa: E402

from tests.test_bnbmreza_offline import NOW, TOK, build_db  # noqa: E402
from tests.test_coins_offline import LIST  # noqa: E402

NAV = "class=mreza"


class SolanaCoinPage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.old_db = coins.DB
        coins.DB = os.path.join(d, "public.db")
        self.env = mock.patch.dict(os.environ, {"KOL_DB": os.path.join(d, "kol.db"), "DUGO_DB": os.path.join(d, "dugo.db"),
                                                "RENDER_EXTERNAL_URL": "https://example.com"})
        self.env.start()
        public._cache.clear()
        coins.store(coins.pick(LIST), now=int(time.time()))

    def tearDown(self):
        coins.DB = self.old_db
        self.env.stop()
        public._cache.clear()
        self.tmp.cleanup()

    def test_coin_page_has_no_switch_both_languages(self):
        for path, back in (("/coin/pengu", 'href=/solana-meme-coins>'), ("/hr/coin/pengu", 'href=/hr/solana-meme-coini>')):
            code, raw, _ = public.route(path)
            html = raw.decode()
            self.assertEqual(code, 200, path)
            self.assertFalse(NAV in html, path)
            self.assertNotIn(".mreza{", html, path)                 # no stray <style> block of the switch either
            self.assertFalse("bnb-chain-meme-coin" in html, path)      # the only link to BNB was the switch
            self.assertIn(f"<div class=crumb><a {back}", html, path)  # the way back to the list stays

    def test_solana_list_keeps_switch(self):
        for path in ("/solana-meme-coins", "/hr/solana-meme-coini"):
            code, raw, _ = public.route(path)
            html = raw.decode()
            self.assertEqual(code, 200, path)
            self.assertIn(NAV, html, path)
            self.assertIn("rel=nofollow", html, path)


class BnbPages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "bnb.db")
        self.env = mock.patch.dict(os.environ, {"BNB_DB": self.db})
        self.env.start()
        build_db(self.db)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_public_coin_pages_have_no_switch(self):
        unknown = "0x" + "ff" * 20
        for lang in ("en", "hr"):
            for addr in (TOK, unknown):
                page = B.public_token(addr, lang)
                self.assertFalse(NAV in page, (lang, addr))
                self.assertFalse(".mreza{" in page, (lang, addr))
                self.assertIn(f"<div class=crumb><a href={B.PUB[lang]['list']} rel=nofollow>", page, (lang, addr))
            self.assertIn(NAV, B.public_list(lang), lang)

    def test_app_token_pages_have_no_switch(self):
        for addr in (TOK, "0x" + "ff" * 20):
            _t, body = B.app_token(addr, {}, now=NOW)
            self.assertFalse(NAV in body, addr)
            self.assertFalse(".mreza{" in body, addr)
            self.assertIn(f'<a href="{B.APP_LIST}">← BNB Chain tokeni</a>', body, addr)
        _t, lst = B.app_list({}, now=NOW)
        self.assertIn(NAV, lst)

    def test_app_tokeni_keeps_switch(self):
        from ui import tokens
        _t, body = tokens.page({}, now=NOW, d={"tokens": [], "pumps": []})
        self.assertIn(NAV, body)


if __name__ == "__main__":
    unittest.main()
