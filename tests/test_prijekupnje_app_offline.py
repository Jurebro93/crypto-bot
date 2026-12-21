"""prijekupnje step 3 (21.12.2026), offline: the tile "Kako je token počeo" on the app's token page.

The tile sits last among the tiles (first with config "plocica_prva"), comes in both languages without a translation
call, links to the token check, is computed on view for a token without a stored row (nothing is written), is absent
when the read budget runs out, for a token that is no tracked graduation and with config "app" false; the page then
is what it is without the feature. Fixture: the app page of tests/test_raspon_stranice_offline.py and the world of
tests/test_prijekupnje_uzorak.py built around that page's token.
"""
import io
import os
import re
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_prijekupnje as RP  # noqa: E402
import test_prijekupnje_uzorak as U  # noqa: E402
import test_raspon_stranice_offline as RB  # noqa: E402
from longtail import lt2  # noqa: E402
from prijekupnje import izracun, spremi  # noqa: E402
from ui import coins, i18n, provjeraui as PU, tokenstranica as T  # noqa: E402

A, B = RB.A, RB.B
CFG = {"ukljuceno": True, "app": True, "plocica_prva": False}
REAL_CONFIG = spremi.config


def tile(html):
    m = re.search(r"<section class='tkv-p pkp-app' id=pocetak>.*?</section>", html, re.S)
    return m.group(0) if m else ""


class AppBase(RB.Base):
    def setUp(self):
        # the whole environment is put back after the page fixture's own tearDown (cleanups run last)
        keep = mock.patch.dict(os.environ)
        keep.start()
        self.addCleanup(keep.stop)
        super().setUp()
        self.p = U.build(self.d, glavni=A, stranice=False)
        os.environ.update({"LONGTAIL_DB": self.p["lt"], "PRIJEKUPNJE_DB": self.p["pk"], "PUBLIC_DB": coins.DB})
        ns = mock.patch.object(lt2, "NOT_SHOWN_FILE", self.p["ns"])
        ns.start()
        self.addCleanup(ns.stop)
        os.environ.pop("SITE_URL", None)
        os.environ.pop(PU.SWITCH, None)
        # the tile is tested with its switch on; the file ships with it off (render(isporuceno=True))
        on = mock.patch.object(spremi, "config", return_value=dict(CFG))
        on.start()
        self.addCleanup(on.stop)
        for c in (PU._APP, spremi._C, izracun._RATES, T._GRAD):
            c.clear()
            self.addCleanup(c.clear)             # a row left behind shows up in another module's page

    def render(self, mint=A, isporuceno=False, **cfg):
        """isporuceno: with prijekupnje/config.json as it ships, instead of the switches of CFG."""
        from ui import tokenchart
        self.refresh()
        pts = [(RB.NOW - 86400 + i * 1200, 11e6 + i * 2e4) for i in range(73)]
        with mock.patch("ui.tokenchart.series", return_value=pts):
            with mock.patch.object(spremi, "config", REAL_CONFIG if isporuceno else
                                   mock.Mock(return_value=dict(CFG, **cfg))):
                return self.app(mint)


class Plocica(AppBase):
    def test_tile_last_in_both_languages_with_the_link_to_the_token_check(self):
        html = self.render()
        t = tile(html)
        self.assertTrue(t)
        order = ["<div class=tkv-t>", "id=raspon", ">Novčanici koje pratimo<", 'id="provjera-ruga"', "id=pocetak>",
                 "<details class=tkv-more id=more>"]
        pos = [html.index(x) for x in order]
        self.assertEqual(pos, sorted(pos))
        self.assertEqual(html.count("id=pocetak>"), 1)
        hr, en = re.search(r"<div class=pkp-hr lang=hr translate=no>(.*?)</div><div class=pkp-en lang=en translate=no>"
                           r"(.*?)</div></section>", t, re.S).groups()
        self.assertIn('<h2 data-sec="" class=s>Kako je token počeo</h2>', hr)     # no chip in the section row
        self.assertIn('<h2 data-sec="" class=s>How this token started</h2>', en)
        self.assertIn("Ranija bondanja s novčanika kreatora u našim podacima: 3", hr)
        # 21.12. (review): the tile says what graduation is and that this is no advice, right under its heading
        self.assertIn("</h2><p class=pkp-m>Što smo izmjerili o početku ovog tokena. Bondanje je trenutak kad token "
                      "napusti launchpad i počne se slobodno trgovati. Izmjereni podaci, ne financijski savjet.</p>", hr)
        self.assertIn("</h2><p class=pkp-m>What we measured about the start of this token. Graduation is the moment "
                      "a token leaves the launchpad and starts trading freely. Measured data, not financial advice."
                      "</p>", en)
        self.assertIn("First buyers we counted: 10. All bought within 11 s of graduation.", en)
        self.assertIn("Also among the first buyers of earlier tokens in our data: 3 of 10.", en)
        self.assertIn(f'<a href="/hr/provjera-bondanja?token={A}">Pogledaj novčanike u provjeri tokena →</a>', hr)
        self.assertIn(f'<a href="/graduation-survival/check?token={A}">See the wallets in the token check →</a>', en)
        self.assertEqual(t.count("<a "), 2)                   # no registry link, no explorer link, no admin table
        self.assertNotIn("adm-only", t)
        self.assertNotIn("<table", t)
        for w in U.ALL_WALLETS + [U.POOL]:                    # no address but the token's own in the link
            self.assertNotIn(w, t)
            self.assertNotIn(w[:6], t.replace(A, ""))
        self.assertFalse(re.search(r"[1-9A-HJ-NP-Za-km-z]{32,44}", t.replace(A, "")))
        self.assertNotIn("%", re.sub(r"<style>.*?</style>", "", t))
        self.assertIn("html[lang=en] .pkp-en{display:block}", t)
        self.assertFalse(os.path.exists(self.p["pk"]))        # computed on view: the web process wrote nothing

    def test_the_link_goes_to_the_public_site_when_the_app_has_its_own_host(self):
        with mock.patch.dict(os.environ, {"SITE_URL": "https://memesonar.app/"}):
            t = tile(self.render())
        self.assertIn(f'href="https://memesonar.app/graduation-survival/check?token={A}"', t)

    def test_no_translation_call(self):
        t = tile(self.render())
        missing, out = RB.walk_en(t)
        self.assertEqual(missing, [])
        self.assertEqual(out.count("Kako je token počeo"), 1)   # the Croatian half is left as it is, marked hr
        calls = []
        i18n._load()
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_auto", {}), mock.patch.object(i18n, "_queue", lambda k, label=False: None):
                i18n.translate(t, wait=1.0, call=lambda keys: calls.append(keys) or {})
                self.assertEqual(i18n.last_missing(), 0)
        finally:
            i18n.LANG.reset(tok)
        self.assertEqual(calls, [])

    def test_tile_first_with_the_config_key(self):
        html = self.render(plocica_prva=True)
        self.assertLess(html.index("id=pocetak>"), html.index("id=raspon"))
        self.assertGreater(html.index("id=pocetak>"), html.index("<div class=tkv-t>"))
        self.assertEqual(html.count("id=pocetak>"), 1)

    def test_app_false_budget_and_failure_leave_the_page_without_the_feature(self):
        with_tile = self.render()
        base = with_tile.replace(tile(with_tile), "")
        self.assertNotIn("pocetak", base)
        self.assertNotIn("pkp-", base)
        self.assertEqual(self.render(app=False), base)
        # 21.12. (review): as shipped (the config file itself, no switch set) the app page has no tile either
        self.assertFalse(REAL_CONFIG()["app"])
        self.assertEqual(self.render(isporuceno=True), base)
        PU._APP.clear()
        buf = io.StringIO()
        with mock.patch.object(izracun, "WEB_BUDZET_S", -1.0), redirect_stdout(buf):
            self.assertEqual(self.render(), base)             # the budget ran out: no tile, the page builds
        self.assertIn("čitanje predugo", buf.getvalue())
        self.assertEqual(self.render(), base)                 # the miss is kept for a while: no second read
        PU._APP.clear()
        with mock.patch.object(PU, "app_html", side_effect=RuntimeError("x")), redirect_stdout(io.StringIO()):
            self.assertEqual(self.render(), base)
        import ui
        del ui.provjeraui                                     # the module missing: the page as before
        try:
            with mock.patch.dict(sys.modules, {"ui.provjeraui": None}), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.render(), base)
            self.assertIn("provjera: ModuleNotFoundError", out.getvalue())
        finally:
            ui.provjeraui = PU

    def test_a_token_that_is_no_tracked_graduation_has_no_tile(self):
        self.assertEqual(tile(self.render(B, )), "")
        self.assertEqual(PU.app_html("nije-adresa"), "")
        self.assertEqual(PU.app_html(None), "")
        with mock.patch.dict(os.environ, {"LONGTAIL_DB": os.path.join(self.d, "nema.db")}):
            PU._APP.clear()
            self.assertEqual(PU.app_html(A), "")

    def test_stored_row_is_used_and_other_states_are_silent(self):
        self.refresh()
        with redirect_stdout(io.StringIO()) as out:
            RP.prolaz(now=U.NOW, noc=False, rucno=True)                 # the page fixture's tokens: A is one of them
        self.assertIn("s kreatorom 1, s kupcima 1", out.getvalue())
        con = spremi.connect()
        lcon, fcon = izracun.otvori()
        spremi.upisi(con, U.DRUGI, izracun.za_mint(U.DRUGI, lcon, fcon, con, {}, now=U.NOW), U.NOW)
        con.commit()
        for c in (con, lcon, fcon):
            c.close()
        spremi._C.clear()
        seen = []
        with mock.patch.object(PU, "_svjeze", side_effect=lambda m: seen.append(m)):
            t = PU.app_html(A)
            self.assertIn("Graduation data as of 20 Dec 2026.", t)      # the job's date
            self.assertEqual(PU.app_html(U.DRUGI), "")                  # stored as drugi_pool: nothing
            self.assertEqual(PU.app_html(U.NEPOZNAT), "")
        self.assertEqual(seen, [U.NEPOZNAT])                            # no row for it (not a page): computed on view
        self.assertNotIn("No earlier graduation", PU.app_html(A))

    def test_big_creator_gets_no_creator_part_on_view(self):
        PU._APP.clear()
        self.assertEqual(PU.app_html(U.VELIK), "")                      # above the web bound and no buyers: nothing
        self.assertIsNone(PU._APP[U.VELIK][1])


if __name__ == "__main__":
    unittest.main()
