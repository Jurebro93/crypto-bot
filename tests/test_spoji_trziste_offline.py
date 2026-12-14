"""Wave 2, package spoji-trziste (14.12.2026.): the market pages become two per side.

THE GOLDEN TEST (this file's first commit, made on untouched origin/main b5c0169). With the switch TRZISTE_SPOJI unset
every public market page, the public macro page and the app's /market must stay byte for byte what they were. The
digests below were recorded BEFORE any code of the package changed and every later step runs under them.

What is hashed:
  - for each of the 12 public market pages (6 x EN/HR, ui/marketpub.PAGES): everything the page function hands to the
    shared public frame (ui/public._shell): language, title, description, both paths, the whole body with its CSS and
    script, the JSON-LD and the frame's options. The frame itself (menu, footer, CSS of other modules) is replaced
    by a stub that writes those arguments down: ui/public.py is not edited by this package, and a menu row another
    package adds must not turn this test red;
  - ui/makrosit.body_html, EN and HR, with the Hyperliquid whale card in it;
  - the body of the app's /market (ui/market.page), which this package does not touch.

Why a frozen clock: the fixture of tests/test_marketpub_offline.py is built from the wall clock (NOW = time.time() at
import), the Dataset JSON-LD prints the build time and ui/makrosit names a month against the current year, so a
digest recorded today would fail tomorrow. Here the fixture is built from ONE fixed timestamp and time.time() answers
that timestamp for the whole test.

When a digest must change on purpose (a later, wanted change of one of these pages): run this module alone, read
the new value in the failure message, replace the constant and say in the commit which page changed and why.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from makrosit import dodaci  # noqa: E402
from makrosit import tumac  # noqa: E402
from market import store  # noqa: E402
from tests import test_makrosit_offline as TM  # noqa: E402
from tests import test_makrosit_trziste_offline as TT  # noqa: E402
from tests import test_marketpub_offline as TP  # noqa: E402
from ui import makrosit as U  # noqa: E402
from ui import market as APPMARKET  # noqa: E402
from ui import marketcalls, marketnotes, public  # noqa: E402
from ui import marketpub as M  # noqa: E402

D = 86400
FROZEN = TM.NOW + 120          # 2026-12-04 07:55:15 UTC: the makro fixtures' own "now", so both fixtures share one day
BASE_URL = "https://memesonar.app"
ENV_OFF = ("TRZISTE_SPOJI", "SOCIAL_WINDOW", "MAKRO_INDEX")

# recorded on origin/main b5c0169 (14.12.2026.), before any code of this package changed
GOLD_MARKET = {
    "market:en": "860e16992808a6ac13c71bf11dc587499be718df0316e11bf5621b0f5f5683bb",
    "market:hr": "f868eb54f7185e0e1d95b9e1d20c5b75e00e4d05e778032165f4e475f127a4df",
    "launchpads:en": "8d69d9e57bfcc582b18c4abeba183aaed4ce09aae0508033d441d5a942ec3016",
    "launchpads:hr": "12d37ead7a9ad7ed5451c386d8e3205bb46fc64decc2c0e8b55749404625cad6",
    "besttime:en": "696bd1ee8efedd87f6efabebfd5e561b57e379e4edea5881791a0ca1c6d8afd7",
    "besttime:hr": "cad49ddae60e2d71cb3cd39b50d5f77f7ecf7ec61727a1c9afe9df0b0c338d29",
    "season:en": "8e5a4255fc57f1f0ae43f37819e7bbca36611fa986170f0b2c08d1c750e2ee82",
    "season:hr": "da530626d4cf46422dd2880d22540aea276ffb9c5d66be7d425a25cd8a5809d8",
    "dex:en": "05f1bfd44ddbcfd50b36fa64e622f6cb53469ab0a2ec17ca5bd500110b247309",
    "dex:hr": "34c0cdecfb111f2baa6a681a3b45599ee9e1cd982a8d41da8aac98462b7d96fd",
    "calls:en": "33d6950501d92b25e08a66a8d8f9e14c46429a92c22cb07c3c03414192cef543",
    "calls:hr": "6b849e2367e211029c649578949a2f9ccae8e508d6f9b05bfc1529d588747f71",
}
GOLD_MAKRO = {
    "en": "3bcd8bce5595f1bae55ad5eed28319b7afec1f7fc51eed899115c8f83106f1ff",
    "hr": "ce360c4f79676ca26f6d1cebbd71318fa3556f2f37507d46fee71b5509dda9d8",
}
GOLD_APP_MARKET = "196cb4abaf19965c77c7414b7f2b719e23ec8a287e35a6e6a789c1cb2ca2fef9"


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def frame_stub(lang, title, desc, path_en, path_hr, body, **kw):
    """Stands in for ui/public._shell: the arguments a page function passes, written down in a fixed order."""
    return json.dumps([lang, title, desc, path_en, path_hr, body, sorted(kw.items())], ensure_ascii=False)


class Frozen(unittest.TestCase):
    """The synthetic market.db + kol.db of tests/test_marketpub_offline.py built from FROZEN, the clock stopped at
    FROZEN, the environment pinned and the sources that read other local databases (the Critic's note, the range
    count) switched off, so a page depends on nothing but the fixture."""

    @classmethod
    def setUpClass(cls):
        cls.ftmp = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.ftmp, ignore_errors=True)
        mdb, kdb = os.path.join(cls.ftmp, "market.db"), os.path.join(cls.ftmp, "kol.db")
        cls.enterClassContext(mock.patch.object(time, "time", lambda: float(FROZEN)))
        cls.enterClassContext(mock.patch.dict(os.environ, {"KOL_DB": kdb, "RENDER_EXTERNAL_URL": BASE_URL}))
        for k in ENV_OFF:
            os.environ.pop(k, None)
        cls.enterClassContext(mock.patch.object(marketnotes, "critic", lambda now=None: None))
        cls.enterClassContext(mock.patch.object(marketcalls, "_ranges", lambda now=None: None))
        cls.enterClassContext(mock.patch.object(public, "_shell", frame_stub))
        with mock.patch.object(TP, "NOW", FROZEN), mock.patch.object(TP, "DAY", FROZEN // D * D - D):
            TP._market(mdb)
            TP._kol(kdb)
        cls.enterClassContext(mock.patch.object(store, "DB", mdb))
        cls.addClassCleanup(M._cache.update, t=0, d=None)
        cls.addClassCleanup(public._cache.clear)
        cls.mkt = M.snapshot(force=True)
        public._cache.clear()

    def market_pages(self):
        return {f"{key}:{lang}": M.FNS[key](lang) for key in M.PAGES for lang in ("en", "hr")}


class MakroData(TM.Base):
    """The makro fixture of tests/test_makrosit_offline.py (collected at its own fixed NOW) with the whale card and
    the tracker summary of tests/test_makrosit_trziste_offline.py."""

    def makro(self):
        self.collect()
        self.market()
        out = {}
        for lang in ("en", "hr"):
            Mk = tumac.snapshot(TM.NOW + 120, self.db, self.mdb)
            cs = tumac.cards(Mk, lang)
            sm = tumac.summary(Mk, lang, cs)
            out[lang] = (Mk, dict(cs, kitovi=dodaci.card_kitovi({"kitovi": TT.KIT}, lang)), sm)
        return out


class Golden(Frozen, MakroData):
    maxDiff = None

    def test_fixture_is_the_frozen_one(self):
        self.assertEqual(time.time(), FROZEN)
        self.assertEqual(self.mkt["day"], FROZEN // D * D - D)
        self.assertEqual(self.mkt["built"], FROZEN)
        self.assertIsNone(self.mkt.get("critic"))
        self.assertTrue(self.mkt["calls"])
        self.assertIsNone(self.mkt["calls"]["ranges"])

    def test_public_market_pages_are_byte_identical(self):
        pages = self.market_pages()
        self.assertEqual(len(pages), 12)
        for k, html in pages.items():
            self.assertIn("<div class=mk>", html, k)            # a real page, not the "no data yet" frame
        got = {k: sha(v) for k, v in pages.items()}
        self.assertEqual(got, GOLD_MARKET, "\nnew digests:\n" + json.dumps(got, indent=4))
        self.assertEqual(self.market_pages(), pages)             # the same call twice: nothing moves between builds

    def test_macro_body_is_byte_identical(self):
        d = self.makro()
        got = {}
        for lang in ("en", "hr"):
            Mk, cs, sm = d[lang]
            html = U.body_html(lang, Mk, cs, sm, self.mkt, TT.LT2)
            self.assertIn("class=ms-sum", html)
            self.assertIn("id=kitovi>", html)
            self.assertEqual(html.count('class="gf-r"'), 4)      # all four tabs of the one chart
            got[lang] = sha(html)
        self.assertEqual(got, GOLD_MAKRO, "\nnew digests:\n" + json.dumps(got, indent=4))

    def test_app_market_body_is_byte_identical(self):
        title, html = APPMARKET.page({}, now=FROZEN)
        self.assertEqual(title, "Launchpadi")
        self.assertIn("Po launchpadu", html)
        self.assertEqual(sha(html), GOLD_APP_MARKET, "\nnew digest: " + sha(html))


if __name__ == "__main__":
    unittest.main()
