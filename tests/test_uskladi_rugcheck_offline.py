"""8.12.2026. (USKLADI-RUGCHECK, vlasnik: "provjera rada [ruga] s izmjerenom točnošću ... da su podaci dobro
interpretirani i korisni"): the public rug hubs /rug-check and /hr/provjera open with how accurate our rug check is
(ui/rugtocnost.recenica on the night table) and say plainly that their list of nine on-chain checks of the biggest coins
is a different, not yet measured check. Without the helper's data the whole section, H2 included, is left out; title,
H1, canonical, table, sitemap and the per-coin pages stay as they were. No network."""
import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tocnost import store as tstore  # noqa: E402
from ui import coins, coinseo, public  # noqa: E402
from ui import rugtocnost as RT  # noqa: E402
from ui.html import esc  # noqa: E402
from tests.test_hubovi_offline import _list, _main  # noqa: E402
from tests.test_rugtocnost_offline import RUG, TOP, save  # noqa: E402
from tests.seo_kandidati import setUpModule, tearDownModule  # noqa: E402,F401

HUBS = {"en": "/rug-check", "hr": "/hr/provjera"}
H2 = {"en": "How accurate is our rug check", "hr": "Koliko je točna naša provjera ruga"}
METHOD = {"en": "href=/methodology#risk>How we measure</a>", "hr": "href=/hr/metodologija#rizik>Kako mjerimo</a>"}
COIN = {"en": "/rug-check/c0", "hr": "/hr/provjera/c0"}
TINY = {"PROLAZI": (5, 1), "OPREZ": (3, 0), "VISOK RIZIK": (4, 2), "ODBAČEN": (2, 2)}   # no part has enough cases


def _section(html):
    m = re.search(r"<section class=hzacc\b.*?</section>", html, re.S)
    return m.group(0) if m else None


def _text(fragment):
    return re.sub(r"<[^>]+>", "", fragment)


class Base(unittest.TestCase):
    def setUp(self):
        tstore.clear_cache()
        self.addCleanup(tstore.clear_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        self.toc = os.path.join(d, "tocnost.db")
        self.old_db = coins.DB
        self.addCleanup(setattr, coins, "DB", self.old_db)
        coins.DB = os.path.join(d, "public.db")
        env = {"KOL_DB": os.path.join(d, "kol.db"), "DUGO_DB": os.path.join(d, "dugo.db"),
               "RENDER_EXTERNAL_URL": "https://example.com", "TOCNOST_DB": self.toc}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        public._cache.clear()
        self.addCleanup(public._cache.clear)
        coins.store(coins.pick(_list()), now=int(time.time()))

    def page(self, path):
        public._cache.clear()
        code, raw, _ = public.route(path)
        self.assertEqual(code, 200, path)
        return raw.decode()

    def fixture(self, scores=None):
        save(self.toc, scores or {"rug": RUG, "topcheck": TOP})
        tstore.clear_cache()


class WithData(Base):
    def test_section_with_h2_sentence_and_link(self):
        self.fixture()
        d = RT.sazetak(self.toc)
        for lang, path in HUBS.items():
            html = self.page(path)
            sec = _section(html)
            self.assertIsNotNone(sec, path)
            self.assertEqual(html.count(H2[lang]), 1, path)
            self.assertIn(f">{H2[lang]}</h2>", sec)
            self.assertIn(f"<p>{esc(RT.recenica(d, lang))}</p>", sec)
            self.assertIn(coinseo.RUG_TOC[lang]["other"], sec)       # the nine checks are a different check
            self.assertIn(METHOD[lang], sec)
            self.assertIn(f"{RT._num(1240, lang, False)}", sec)       # n of the fixture
            self.assertIn(".hzacc{", html)

    def test_section_sits_after_today_and_before_the_nine_checks(self):
        self.fixture()
        for lang, path in HUBS.items():
            m = _main(self.page(path))
            today, acc = m.index("class=hztoday"), m.index("class=hzacc")
            nine = m.index(coinseo.RISK[lang]["risk_h"])
            self.assertLess(today, acc, path)
            self.assertLess(acc, nine, path)

    def test_fixture_shares_and_period_are_on_the_page(self):
        self.fixture()
        en, hr = _text(_section(self.page(HUBS["en"]))), _text(_section(self.page(HUBS["hr"])))
        self.assertIn("Of the tokens the rug check flagged as risky, 36% (51 of 140)", en)
        self.assertIn("of all checked tokens 12% (149 of 1,240 checks from Nov 8 to Dec 7", en)
        self.assertIn("Od tokena koje je provjera ruga označila rizičnima, 36 % (51 od 140)", hr)
        self.assertIn("od svih provjerenih 12 % (149 od 1.240 provjera od 8.11. do 7.12.", hr)
        for txt in (en, hr):
            self.assertNotRegex(txt, r"nije vidjela|had not seen")

    def test_topcheck_fallback_keeps_its_own_name(self):
        self.fixture({"rug": TINY, "topcheck": TOP})
        sec = _text(_section(self.page(HUBS["hr"])))
        self.assertIn("obavezna provjera ruga na stranici tokena", sec)
        sec = _text(_section(self.page(HUBS["en"])))
        self.assertIn("the required rug check on the token page", sec)

    def test_no_nine_check_number_and_no_threshold_in_new_text(self):
        """Our own words (H2, chip, the different-check sentence, the link) carry no number at all; the only numbers
        of the section are the helper's measured sentence."""
        self.fixture()
        for lang in HUBS:
            c = coinseo.RUG_TOC[lang]
            for key in ("chip", "h", "other", "how"):
                self.assertNotRegex(c[key], r"\d", (lang, key))
            sec = _section(self.page(HUBS[lang]))
            sent = esc(RT.recenica(RT.sazetak(), lang))
            rest = _text(sec.replace(sent, ""))
            self.assertNotRegex(rest, r"\d", lang)
            for bad in ("of 9", "od 9", "/9", "7 of", "7 od"):
                self.assertNotIn(bad, _text(sec), (lang, bad))

    def test_without_the_nine_checks_the_different_check_sentence_is_left_out(self):
        self.fixture()
        self.assertNotIn(coinseo.RUG_TOC["en"]["other"], coinseo.rug_accuracy("en", False))
        self.assertIn(METHOD["en"], coinseo.rug_accuracy("en", False))
        self.assertIn(coinseo.RUG_TOC["hr"]["other"], coinseo.rug_accuracy("hr", True))


class WithoutData(Base):
    def _absent(self):
        for lang, path in HUBS.items():
            html = self.page(path)
            self.assertIsNone(_section(html), path)
            self.assertNotIn(H2[lang], html, path)
            self.assertNotIn("hzacc", html, path)
            self.assertNotIn(coinseo.RUG_TOC[lang]["other"], html, path)

    def test_no_tocnost_db(self):
        self.assertFalse(os.path.exists(self.toc))
        self._absent()

    def test_empty_table(self):
        save(self.toc, {})
        tstore.clear_cache()
        self._absent()

    def test_no_part_with_enough_cases(self):
        """The helper has counts but no accuracy claim (recenica None): no section, never "0 %" or a dash."""
        self.fixture({"rug": TINY})
        self.assertIsNotNone(RT.sazetak(self.toc))
        self.assertIsNone(RT.recenica(RT.sazetak(self.toc), "en"))
        self._absent()

    def test_helper_error_costs_only_the_section(self):
        with mock.patch.object(RT, "sazetak", side_effect=RuntimeError("x")):
            self._absent()


class Unchanged(Base):
    """What the section must not move: title, H1, canonical, the table, the FAQ, the sitemap and the per-coin pages."""

    def _head(self, html):
        return (re.search(r"<title>.*?</title>", html).group(0), re.search(r"<h1>.*?</h1>", html).group(0),
                re.search(r"<link rel=canonical[^>]*>", html).group(0),
                re.search(r"<table id=rgt>.*?</table>", html, re.S).group(0),
                re.findall(r'<script type="application/ld\+json">.*?</script>', html, re.S))

    def test_hub_is_the_same_page_plus_the_section(self):
        before = {lang: self.page(p) for lang, p in HUBS.items()}
        self.fixture()
        for lang, path in HUBS.items():
            after = self.page(path)
            self.assertEqual(self._head(before[lang]), self._head(after), path)
            stripped = after.replace(_section(after), "").replace(coinseo.RUG_TOC_CSS, "")
            self.assertEqual(stripped, before[lang], path)

    def test_per_coin_pages_are_byte_identical(self):
        before = {lang: self.page(p) for lang, p in COIN.items()}
        self.fixture()
        for lang, path in COIN.items():
            after = self.page(path)
            self.assertEqual(after, before[lang], path)
            self.assertNotIn(H2[lang], after)
            self.assertNotIn("hzacc", after)

    def test_sitemap_robots_and_urls_unchanged(self):
        sm0, rb0, urls0 = self.page("/sitemap.xml"), self.page("/robots.txt"), coinseo.urls()
        self.fixture()
        self.assertEqual(coinseo.urls(), urls0)
        self.assertEqual(self.page("/sitemap.xml"), sm0)
        self.assertEqual(self.page("/robots.txt"), rb0)
        self.assertEqual(coinseo.ROBOTS, ("/how-to-buy", "/hr/kako-kupiti", "/rug-check", "/hr/provjera"))


class Cost(Base):
    def test_one_cached_local_read_and_no_fetch(self):
        """A page view costs at most the helper's cached read of tocnost.db: two views within the cache time open the
        file once, and nothing goes to the network."""
        self.fixture()
        real = tstore.ro
        with mock.patch.object(tstore, "ro", side_effect=real) as ro, \
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
                mock.patch("http.client.HTTPConnection.request", side_effect=AssertionError("network")):
            for _ in range(2):
                for path in HUBS.values():
                    self.assertIsNotNone(_section(self.page(path)))
        self.assertEqual(ro.call_count, 1)


if __name__ == "__main__":
    unittest.main()
