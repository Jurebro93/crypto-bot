"""ui/skoktoken.py, tokenicons.znak and the wiring of the app's token page (25.12.).

    * the counts on the page and the list agree; each row links to the wallet's page; five open, the rest folded
    * "analysed / not analysed" is never said when the scores could not be read
    * PUBLIC UNCHANGED: ui/tokenstranica.insiders_html prints what it printed, the public pages build with
      skoktoken broken, and hold no wallet address (whole or short) and no /wallet/ link
    * an icon is shown only when it is already on the disk; nothing is fetched
    * the English page has no Croatian left in the section
Offline: temporary databases, no network."""
import os
import re
import socket
import sys
import unittest
from html import unescape
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_skokpodaci_offline as SP  # noqa: E402
import test_tokenstranice_offline as TT  # noqa: E402
from ui import i18n, pagecache, pages, public, skokpodaci, skoktoken, tokenicons, tokenstranica  # noqa: E402
from ui.html import short  # noqa: E402

NOW, D, H, T, w = SP.NOW, SP.D, SP.H, SP.T, SP.w
# insiders_html as main fc0afba printed it (the public page's block)
INS = {"events": 2, "wallets": 5, "before": 3, "sold_into": 0, "groups": 1, "smart_sig": 4}
PUBLIC_EN = ("<h2 class=s>Insiders and smart money</h2><p class=mut>Counts only, from our wallet analysis of this token's "
             "jumps and calls older than 24 hours.</p><div class=tw><table><tbody><tr><td>Price jumps and calls analysed</td>"
             "<td class=n><b>2</b></td></tr><tr><td>Wallets that traded them</td><td class=n><b>5</b></td></tr><tr><td>Bought "
             "before the jump or call</td><td class=n><b>3</b></td></tr><tr><td>Confirmed insider groups involved</td>"
             "<td class=n><b>1</b></td></tr><tr><td>Smart-money buy signals (2+ groups at once)</td><td class=n><b>4</b></td>"
             "</tr></tbody></table></div>")
PUBLIC_HR = ("<h2 class=s>Insajderi i pametni novac</h2><p class=mut>Samo zbrojevi, iz naše analize novčanika na skokovima i "
             "pozivima ovog tokena starijim od 24 sata.</p>")


def text(html):
    html = re.sub(r"<style\b.*?</style>|<script\b.*?</script>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html)))


class Section(SP.Base):
    def setUp(self):
        super().setUp()
        old = skokpodaci._path
        p = mock.patch.object(skokpodaci, "_path", lambda paths, key: old(paths or self.p, key))
        p.start()
        self.addCleanup(p.stop)

    def many(self, n=60):
        self.ev("e", t0=NOW - 10 * D)
        for i in range(n):
            k = i % 3
            self.part("e", w(i), buy=NOW - 10 * D - 2 * H if k < 2 else None, si=1.2 if k < 2 else None,
                      so=3.4 if k != 1 else None)
            if k == 0:
                self.read(w(i), "buy", 1.2, 100, NOW - 10 * D - 2 * H)
                self.read(w(i), "sell", 3.4, 100, NOW - 10 * D + H)

    def test_counts_and_list_agree(self):
        self.many()
        self.scored(w(0), 4, 12.3)
        self.scored(w(3), 4, -4.1)
        self.scored(w(6), 0, 0)
        h = skoktoken.html(T, {"groups": 1, "smart_sig": 3, "events": 1}, NOW)
        t = text(h)
        for s in ("Kupili prije i prodali u skok 20", "Samo kupili prije 20", "Samo prodavali u skok 20",
                  "Analiziranih skokova cijene i poziva 1", "Potvrđenih insajderskih grupa 1", "Prikazano 50 od 60",
                  "2 h prije skoka · uložio 1,2 SOL · izvukao 3,4 SOL", "+2,2 SOL iz pročitanih tradeova",
                  "analiziran: u plusu, ukupno +12,3 SOL", "analiziran: u minusu, ukupno −4,1 SOL",
                  "analiziran: još nema zatvorenih tradeova", "još nije analiziran", "Čitamo dio tradeova oko skoka"):
            self.assertIn(s, t)
        links = re.findall(r'href="/wallet/([^"]+)"', h)
        self.assertEqual((len(links), len(set(links))), (50, 50))
        self.assertEqual(len(re.findall(r'href="/wallet/', h.split("<details>")[0])), 5)
        self.assertEqual(links[0], w(0))
        self.assertLess(links.index(w(0)), links.index(w(9)))
        self.assertLess(links.index(w(9)), links.index(w(3)))
        rows = h[h.index("<ul"):]
        self.assertNotRegex(text(rows), r"(?i)insajder|insider|prevar")
        self.assertIn("<section id=prije-skoka>", h)

    def test_what_is_not_known_is_said_plainly(self):
        self.assertIn("Za ovaj token još nismo čitali", skoktoken.html(T, None, NOW))
        self.ev("e", n_part=None)
        h = text(skoktoken.html(T, {"events": 1}, NOW))
        self.assertIn("tradeove oko njega još nismo pročitali", h)
        self.assertNotIn("Analiziranih", h)
        self.ev("f", t0=NOW - 9 * D)
        self.part("f", w(1), buy=NOW - 11 * D, si=1.0)
        h = text(skoktoken.html(T, {"events": 2}, NOW))
        self.assertIn("Analiziranih skokova cijene i poziva 1 od 2", h)
        self.assertNotIn("Prikaži sve", h)

    def test_holding_other_tokens_and_a_call(self):
        self.ev("e", kind="call")
        self.ev("x", token=SP.T2)
        self.part("e", w(1), buy=NOW - 13 * D, si=1.0)
        self.part("x", w(2), buy=NOW - 11 * D, si=1.0, so=2.0)
        self.part("e", w(2), so=250.0)
        self.scored(w(1), 2, 1.0)
        self.own(w(1), "buy", 10, -1.0, NOW - 13 * D)
        h = text(skoktoken.html(T, None, NOW))
        for s in ("3 d prije poziva · uložio 1,0 SOL", "još drži (zadnje čitanje", "isto na drugim tokenima: 1",
                  "prodavao nakon poziva · izvukao 250 SOL", "– na ovom tokenu"):
            self.assertIn(s, h)

    def test_a_part_sold_is_not_called_the_result_on_the_token(self):
        self.ev("e")
        self.part("e", w(1), buy=NOW - 11 * D, si=2.0, so=3.0)
        self.scored(w(1), 2, 1.0)
        self.own(w(1), "buy", 100, -2.0, NOW - 11 * D)
        self.own(w(1), "sell", -40, 3.0, NOW - 9 * D)
        h = text(skoktoken.html(T, None, NOW))
        self.assertIn("+2,2 SOL od prodanog dijela", h)
        self.assertIn("prodao dio", h)

    def test_the_short_address_is_never_cut_on_a_narrow_phone(self):
        self.assertIn("grid-template-columns:minmax(112px,1fr)", skoktoken.CSS)      # a long label wraps instead (360 px)

    def test_what_the_number_is_about(self):
        self.ev("e")
        b, a = NOW - 11 * D, NOW - 10 * D + H
        for i in (1, 2, 3):
            self.part("e", w(i), buy=b, si=1.0, so=10.0)
        self.part("e", w(4), buy=b, si=None, so=7.0)
        self.read(w(1), "buy", 1.0, 100, b)
        self.read(w(1), "sell", 10.0, 1000, a)
        self.read(w(2), "buy", 1.0, 1000, b)
        self.read(w(2), "sell", 10.0, 500, a)
        h = text(skoktoken.html(T, None, NOW))
        self.assertIn("0,00 SOL za dio s poznatom kupnjom", h)
        self.assertIn("+9,5 SOL od prodanog dijela", h)
        self.assertNotIn("+9,0 SOL", h)                           # the jump alone does not say how much was sold: no result
        self.assertIn("uložio 1,0 SOL · izvukao 10,0 SOL još nije analiziran – rezultat nepoznat", h)
        self.assertIn("izvukao 7,0 SOL još nije analiziran – rezultat nepoznat", h)

    def test_a_busy_database_is_said_and_the_copy_is_not_kept(self):
        self.many(3)
        self.scored(w(0), 4, 1.0)
        self.assertNotIn(pagecache.PRIVREMENO, skoktoken.html(T, None, NOW))
        with mock.patch.object(skokpodaci, "WAIT_S", 0.05):
            self.w.execute("BEGIN EXCLUSIVE")
            h = skoktoken.html(T, None, NOW)
            self.w.rollback()
        self.assertIn(pagecache.PRIVREMENO, h)
        self.assertIn("Rezultate trenutačno ne možemo učitati", h)
        self.assertNotIn("+2,2 SOL", text(h))

    def test_scores_that_cannot_be_read_are_not_called_not_analysed(self):
        self.many(3)
        self.p["wallets"] = os.path.join(self.d, "nema.db")
        h = text(skoktoken.html(T, None, NOW))
        self.assertIn("Kupili prije i prodali u skok 1", h)
        self.assertNotIn("analiziran:", h)
        self.assertNotIn("nije analiziran", h)

    def test_no_database(self):
        self.p["insajderi"] = os.path.join(self.d, "nema.db")
        self.assertEqual(skoktoken.html(T, None, NOW), "")
        self.assertEqual(skoktoken.html(T, {}, NOW), "")
        self.assertIn("ne može učitati", skoktoken.html(T, {"events": 4, "groups": 1}, NOW))
        with mock.patch.object(skokpodaci, "token", side_effect=RuntimeError("x")):
            self.assertEqual(skoktoken.html(T, {"events": 4}, NOW), "")

    def test_english_has_no_croatian_left(self):
        self.many()
        self.scored(w(0), 4, 1234.5)
        self.scored(w(3), 4, -4.1)
        self.scored(w(6), 0, 0)
        for i, sell in ((0, ()), (3, (40,)), (6, (100,))):
            self.own(w(i), "buy", 100, -2.0, NOW - 11 * D)
            for tok in sell:
                self.own(w(i), "sell", -tok, 3.0, NOW - 9 * D)
        self.ev("c", kind="call", t0=NOW - 5 * D, n_part=None)
        self.part("c", w(1), buy=NOW - 8 * D, si=1.0)
        self.part("c", w(2), so=1.0)
        self.ev("x", token=SP.T2)
        self.part("x", w(0), buy=NOW - 11 * D, si=1.0, so=2.0)
        pages_ = [skoktoken.html(T, {"groups": 2, "smart_sig": 3, "events": 4}, NOW), skoktoken.html("nema", None, NOW)]
        self.ev("u", token="unread", n_part=None)
        self.ev("z", token="nobody", n_part=0)
        pages_ += [skoktoken.html("unread", None, NOW), skoktoken.html("nobody", None, NOW)]
        with mock.patch.object(skokpodaci, "token", return_value=None), mock.patch.object(skokpodaci, "dostupno", return_value=False):
            pages_.append(skoktoken.html(T, {"events": 4, "groups": 1}, NOW))
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_start_worker", lambda: None):
                for h in pages_:
                    i18n._pending.clear()
                    en = i18n.translate(h)
                    self.assertEqual(i18n.last_missing(), 0, list(i18n._pending))
                    self.assertNotRegex(text(en), r"[čćšžđ]|prije|token[au]\b|skok", text(en))
                self.assertIn("analysed: in profit, +1,234 SOL overall", text(i18n.translate(pages_[0])).replace("1,235", "1,234"))
        finally:
            i18n.LANG.reset(tok)


class Icons(unittest.TestCase):
    def test_no_fetch_and_only_icons_on_the_disk(self):
        import tempfile
        m = "A" * 40
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ICON_CACHE_DIR": d}), \
                mock.patch.object(socket, "socket", side_effect=AssertionError("network")), \
                mock.patch.object(tokenicons, "fetch", side_effect=AssertionError("fetch")):
            h = tokenicons.znak(m, '"><script>x</script>')
            self.assertNotIn("<img", h)
            self.assertNotIn("script", h)
            self.assertIn("aria-hidden", h)
            open(os.path.join(d, m + ".webp"), "wb").close()
            self.assertTrue(tokenicons.na_disku(m))
            self.assertIn(f'src="/img/t/{m}.webp"', tokenicons.znak(m, "ABC", 32))
            self.assertFalse(tokenicons.na_disku("../../etc/passwd"))
            self.assertNotIn("<img", tokenicons.znak("../x", "ABC"))
            self.assertIn("?", tokenicons.znak(None))


class Pages(TT.Base):
    def test_public_block_prints_what_it_printed(self):
        self.assertEqual(tokenstranica.insiders_html({"ins": INS}, "en"), PUBLIC_EN)
        self.assertTrue(tokenstranica.insiders_html({"ins": INS}, "hr").startswith(PUBLIC_HR))
        self.assertEqual(tokenstranica.insiders_html({"ins": {}}, "hr"), "")

    def test_public_pages_know_nothing_of_the_list(self):
        self.refresh()
        with mock.patch.object(skoktoken, "html", side_effect=AssertionError("public")), \
                mock.patch.object(skokpodaci, "token", side_effect=AssertionError("public")):
            public._cache.clear()
            got = [self.html(p) for p in ("/coin/mida", "/hr/coin/mida")]
            extra = [tokenstranica.coin_extra({"mint": TT.A}, g) for g in ("en", "hr")]
        self.assertIn("Insiders and smart money", got[0][1])
        self.assertIn("Insajderi i pametni novac", got[1][1])
        for h in [b for _c, b in got] + [str(e) for e in extra]:
            for a in (TT.W1, TT.W2):
                self.assertNotIn(a, h)
                self.assertNotIn(short(a), h)
            self.assertNotIn("/wallet/", h)
            self.assertNotIn("prije-skoka", h)

    def test_only_the_app_imports_the_list(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in ("public.py", "coins.py", "urls.py", "bogatije.py"):
            with open(os.path.join(root, "ui", f), encoding="utf-8") as fh:
                self.assertNotRegex(fh.read(), r"skoktoken|skokpodaci", f)

    def test_the_app_page_has_the_list_once_with_or_without_a_page_of_its_own(self):
        self.refresh()
        h = tokenstranica.private_html(TT.A, {})
        self.assertEqual(h.count("Insajderi i pametni novac"), 1)
        self.assertIn(f'href="/wallet/{TT.W1}"', h)
        with mock.patch.object(pages.data, "sightings", lambda **_k: []):
            self.assertIn('href="#prije-skoka"', pages._smart_html(TT.A, {}, TT.NOW))
            self.assertNotIn("#prije-skoka", pages._smart_html("nema", {}, TT.NOW))
        for own in (h, ""):
            with mock.patch("ui.tokenstranica.private_html", lambda *_a, **_k: own):
                body = pages.token(TT.A, {})[1]
            self.assertEqual(body.count("<section id=prije-skoka>"), 1)


class Login(TT.Http):
    test_feedback_routes = None

    def test_the_token_page_asks_for_login(self):
        code, _h, body = self.call(f"/token/{TT.A}")
        self.assertNotIn("prije-skoka", body)
        self.assertNotIn(TT.W1, body)
        self.assertIn(code, (302, 303, 401, 403))


if __name__ == "__main__":
    unittest.main()
