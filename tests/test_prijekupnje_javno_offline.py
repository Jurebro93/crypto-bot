"""prijekupnje step 4 (21.12.2026), offline: "How this token started" on the public coin page, behind PROVJERA_JAVNO.

Switch off: /coin/<slug> and /hr/coin/<slug> of both templates (the midcap page and the top 100 page, with and
without a snapshot), the sitemap and robots.txt are byte for byte what they are without the feature. Switch on: the
page differs only by the block inside "More", the tile and one name in the "More" summary; nothing of that holds a
wallet, a pool address or a link to the token check; a page without a snapshot is identical on and off; the summary
names the block only when it is there and the tile never comes without the block. (The same switch also puts call
results on the chart markers: tests/test_prijekupnje_oznake_offline.py; here they are taken out before comparing.)
Fixture: the pages of tests/test_raspon_stranice_offline.py, the world of tests/test_prijekupnje_uzorak.py.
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
from ui import coins, provjeraui as PU, public, tokenstranica as T  # noqa: E402

A, G, P, V = RB.A, RB.G, RB.P, RB.TT.V
PATHS = ("/coin/mida", "/hr/coin/mida", "/coin/peng", "/hr/coin/peng")
B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
REZ = re.compile(r": 1 h (?:[+−]\d+|0) ?%, 24 h (?:[+−]\d+|0) ?%")
CFG = {"ukljuceno": True, "app": True, "plocica_prva": False}


def blok(html):
    m = re.search(r"<h2 class=s id=pocetak>.*?</a></p></div>", html, re.S)
    return m.group(0) if m else ""


def plocica(html):
    m = re.search(r"<section class=tkv-p id=pocetak-p>.*?</section>", html, re.S)
    return m.group(0) if m else ""


def summary(html):
    return re.search(r"<details class=tkv-more id=more><summary>.*?</summary>", html, re.S).group(0)


class JavnoBase(RB.Base):
    SNAPSHOT = True

    def setUp(self):
        keep = mock.patch.dict(os.environ)       # the whole environment is put back after the fixture's tearDown
        keep.start()
        self.addCleanup(keep.stop)
        super().setUp()
        self.addCleanup(self.clear)              # a graduation row left in T._GRAD shows up in another module's page
        self.p = U.build(self.d, glavni=A, stranice=False)
        self.pool_p = U.add_token(self.p, P, "peng")
        os.environ.update({"LONGTAIL_DB": self.p["lt"], "PRIJEKUPNJE_DB": self.p["pk"], "PUBLIC_DB": coins.DB})
        os.environ.pop(PU.SWITCH, None)
        for patch in (mock.patch.object(lt2, "NOT_SHOWN_FILE", self.p["ns"]),
                      mock.patch.object(spremi, "config", side_effect=lambda path=None: dict(self.cfg))):
            patch.start()
            self.addCleanup(patch.stop)
        self.cfg = dict(CFG)
        if self.SNAPSHOT:
            self.refresh()
        self.clear()

    def clear(self):
        public._cache.clear()
        for c in (PU._APP, spremi._C, izracun._RATES, T._GRAD):
            c.clear()

    def job(self):
        with redirect_stdout(io.StringIO()) as out:
            RP.prolaz(now=U.NOW, noc=False, rucno=True)
        self.clear()
        return out.getvalue()

    def get(self, path, on=False, oznake=False):
        """The page. oznake=False: without what the same switch adds to the chart (the results next to the call
        markers and their note sentence, tests/test_prijekupnje_oznake_offline.py), so this file sees the block,
        the tile and the summary alone."""
        self.clear()
        with mock.patch.dict(os.environ, {PU.SWITCH: "1"} if on else {}):
            if not on:
                os.environ.pop(PU.SWITCH, None)
            code, html = self.html(path)
        self.assertEqual(code, 200, path)
        if on and not oznake:
            for lang in ("en", "hr"):
                html = html.replace('<p class="gf-note">%s</p>' % PU.T[lang]["note_calls"], "")
            html = REZ.sub("", html)
        return html

    def without_feature(self, path):
        """The page as the code before the feature builds it: the renderer module cannot be imported."""
        import ui
        self.clear()
        del ui.provjeraui
        try:
            with mock.patch.dict(sys.modules, {"ui.provjeraui": None}), redirect_stdout(io.StringIO()):
                return self.html(path)[1]
        finally:
            ui.provjeraui = PU


class Ugaseno(JavnoBase):
    def test_switch_off_pages_are_byte_identical_with_and_without_stored_rows(self):
        before = {p: self.get(p) for p in PATHS + ("/sitemap.xml", "/robots.txt")}
        bare = {p: self.without_feature(p) for p in PATHS}
        self.assertIn("redaka", self.job())
        self.assertTrue(os.path.exists(self.p["pk"]))
        for p in PATHS:
            self.assertEqual(self.get(p), before[p], p)
            self.assertEqual(before[p], bare[p], p)
            self.assertNotIn("pocetak", before[p])
            self.assertNotIn("pkp", before[p])
            self.assertIn("id=bondanje", before[p])           # the Graduation card is there either way
        for p in ("/sitemap.xml", "/robots.txt"):
            self.assertEqual(self.get(p), before[p], p)
            self.assertEqual(self.get(p, on=True), before[p], p)   # the switch changes no indexing file

    def test_any_value_but_one_is_off(self):
        self.job()
        want = self.get("/coin/mida")
        for v in ("0", "true", "da", "on", "2", ""):
            self.clear()
            with mock.patch.dict(os.environ, {PU.SWITCH: v}):
                self.assertEqual(self.html("/coin/mida")[1], want, v)


class Upaljeno(JavnoBase):
    def test_on_minus_off_is_the_block_the_tile_and_one_summary_name(self):
        self.job()
        names = {"en": " · how it started", "hr": " · početak tokena"}
        for path in PATHS:
            lang = "hr" if path.startswith("/hr/") else "en"
            off, on = self.get(path), self.get(path, on=True)
            b, t = blok(on), plocica(on)
            self.assertTrue(b and t, path)
            self.assertIn('<h2 data-sec="" class=s>', t)                        # one entry in the section menu, not two
            self.assertNotIn("data-sec", b)
            self.assertEqual(on.count("id=pocetak>"), 1)
            self.assertIn(names[lang], summary(on))
            self.assertEqual(on.replace(b, "").replace(t, "").replace(names[lang], ""), off, path)
            lo, hi = on.index("<details class=tkv-more id=more>"), on.index("</details>", on.index("id=pocetak>"))
            self.assertTrue(lo < on.index(b) < hi)                              # the block is inside "More"
            self.assertLess(on.index("id=bondanje"), on.index(b))               # right after the Graduation card
            self.assertEqual(on[on.index(b) - len("</div>"):on.index(b)], "</div>")
            self.assertLess(on.index(t), lo)
            self.assertGreater(on.index(t), on.index("id=sigurnost"))           # last of the tiles
            for part in (b, t):
                self.assertFalse(B58.search(part), path)
                for w in U.ALL_WALLETS + [U.POOL, self.pool_p, A, P]:
                    self.assertNotIn(w, part)
                    self.assertNotIn(w[:6], part)
                    self.assertNotIn(w[-6:], part)
                self.assertNotIn("/check", part)
                self.assertNotIn("provjera-bondanja", part)
                self.assertNotIn("solscan", part)
                self.assertNotIn("%", re.sub(r"<style>.*?</style>", "", part))
            head = lambda h: h[:h.index("</head>")]  # noqa: E731
            self.assertEqual(head(on), head(off))                               # title, description, canonical, robots
            self.assertEqual(re.findall(r"<script type=\"?application/ld\+json.*?</script>", on, re.S),
                             re.findall(r"<script type=\"?application/ld\+json.*?</script>", off, re.S))
        en = self.get("/coin/mida", on=True)
        self.assertIn("Not financial advice".lower(), blok(en).lower())
        self.assertIn("<a href=#pocetak>What we measured →</a>", plocica(en))
        self.assertIn("d.open=true", en)                                        # the tile's link opens "More"

    def test_call_results_on_the_markers_come_with_the_block_and_never_without_it(self):
        # 21.12. (review 1-PON-1): the midcap page's clean call (3 days old) carries its result only on a page that
        # has the block; the same page without a stored row, or with a silent one, is identical on and off
        for path, lang in (("/coin/mida", "en"), ("/hr/coin/mida", "hr")):
            self.assertEqual(self.get(path, on=True, oznake=True), self.get(path), path)     # no row yet
        self.job()
        for path, lang in (("/coin/mida", "en"), ("/hr/coin/mida", "hr")):
            off, on = self.get(path), self.get(path, on=True, oznake=True)
            note = '<p class="gf-note">%s</p>' % PU.T[lang]["note_calls"]
            self.assertNotIn("1 h +", off)
            # the percent as the page's language writes it; without the space the second label is 40 characters and
            # fits, with it 42 and the name stands alone
            res = {"en": ("@goodcaller: 1 h +12%, 24 h +30%", "Telegram: alphachan: 1 h −10%, 24 h −20%"),
                   "hr": ("@goodcaller: 1 h +12 %, 24 h +30 %", "Telegram: alphachan")}[lang]
            for lab in res:
                self.assertIn(lab, on)
            self.assertEqual("alphachan: 1 h" in on, lang == "en")
            self.assertEqual(on.count(note), 1)
            self.assertNotIn("freshcaller", on)                      # an hour old: not public at all
            back = on.replace(note, "").replace(res[0], "@goodcaller").replace(res[1], "Telegram: alphachan")
            self.assertEqual(back, self.get(path, on=True), path)    # the rest is the block, the tile, the name
        con = spremi.connect()
        con.execute("UPDATE kartica SET stanje = 'drugi_pool' WHERE mint = ?", (A,))
        con.commit()
        con.close()
        self.assertEqual(self.get("/coin/mida", on=True, oznake=True), self.get("/coin/mida"))

    def test_tile_first_with_the_config_key(self):
        self.job()
        self.cfg["plocica_prva"] = True
        for path in ("/coin/mida", "/coin/peng"):
            on = self.get(path, on=True)
            t = plocica(on)
            self.assertTrue(on[on.index("<div class=tkv-t>"):].startswith("<div class=tkv-t>" + t), path)
            self.assertEqual(on.count("id=pocetak-p>"), 1)
        self.cfg["plocica_prva"] = False
        self.assertEqual(self.get("/coin/mida"), self.without_feature("/coin/mida"))

    def test_pages_without_a_row_are_identical_on_and_off(self):
        self.job()
        for path in ("/coin/peng-peng", "/coin/veli", "/hr/coin/veli"):         # tokens that are no tracked graduation
            self.assertEqual(self.get(path, on=True), self.get(path), path)
        self.assertNotIn("how it started", summary(self.get("/coin/veli", on=True)))

    def test_no_stored_row_no_block_even_for_a_graduation(self):
        for path in PATHS:                                                      # the job has not run: nothing stored
            self.assertEqual(self.get(path, on=True), self.get(path), path)
        self.assertFalse(os.path.exists(self.p["pk"]))                          # a page view never computes or writes

    def test_tile_never_without_the_block_and_other_states_are_silent(self):
        self.job()
        con = spremi.connect()
        con.execute("UPDATE kartica SET stanje = 'drugi_pool' WHERE mint = ?", (A,))
        con.execute("UPDATE kartica SET javno = ? WHERE mint = ?",
                    ('{"cr":{"n":0,"citano":0,"old_24h":0,"died_24h":0,"expected_died_24h":null,"old_7d":0,'
                     '"alive_7d":0,"first_ts":null,"last_ts":null,"read_ts":null},"fb":null}', P))
        con.commit()
        con.close()
        self.assertEqual(self.get("/coin/mida", on=True), self.get("/coin/mida"))
        on = self.get("/coin/peng", on=True)
        self.assertIn(PU.T["en"]["cr_0"], blok(on))                             # a block with nothing short to say
        self.assertEqual(plocica(on), "")                                       # has no tile
        self.assertIn(" · how it started", summary(on))
        with mock.patch.object(PU, "javno_html", side_effect=RuntimeError("x")), redirect_stdout(io.StringIO()):
            self.assertEqual(self.get("/coin/peng", on=True), self.get("/coin/peng"))   # a failure: the page as before


class BezSnimke(JavnoBase):
    SNAPSHOT = False

    def test_top_100_page_without_a_snapshot_is_identical_on_and_off(self):
        self.job()
        con = spremi.ro()
        self.assertIsNotNone(con.execute("SELECT 1 FROM kartica WHERE mint = ? AND stanje = 'ok'", (P,)).fetchone())
        con.close()
        for path in ("/coin/peng", "/hr/coin/peng"):
            off, on = self.get(path), self.get(path, on=True)
            self.assertEqual(on, off, path)
            self.assertEqual(off, self.without_feature(path), path)
            self.assertNotIn("pocetak", on)
            self.assertNotIn("id=bondanje", on)                                 # no card without a snapshot, as today
            self.assertEqual(summary(on), summary(off))


if __name__ == "__main__":
    unittest.main()
