"""Paket USKLADI-IZBORNIK (revizija 8.12.2026., vlasnik: "Odobravam sve prijedloge"; "Podaci Solana Launchpad, ko kupuje
prije pumpe, provjera ruga s izmjerenom točnošću, ishod svakog poziva nakon troška ... preteško naći da se drugačije
zove kada se uđe u aplikaciju").

The home page's four data sets carry ONE name in the app, in the home page's order: Influenceri, Novčanici, Provjera
ruga, Launchpadi. Checked here, offline:
  * the menu (SECTIONS "Glavno", the laptop side menu, the search list, the "Više" page) for every role;
  * the search finds Launchpadi for "launchpad" and "pump.fun" and Provjera ruga for "rug";
  * the two columns of "Više" are split from the group sizes, and the menu no longer says "5 dana";
  * /pregled: one row of the four links after the open real-money line and before the fresh blocks;
  * /market ("Launchpadi"): the answer from the daily series (last full UTC day, "jučer" only for yesterday, the
    largest launchpad's 7-day share of all launchpads, the 7-day change), never from the snapshot; reasons, table,
    chart, everything else in one <details>; no thresholds or formulas in the HTML; an empty market.db keeps its
    message;
  * the basic role may open all four; /trziste stays behind the friend role;
  * every new string has its English entry in ui/i18n_en.json (one line).
No network: market.db, the demo trades database and the Pregled databases are temporary files."""
import calendar
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
import unicodedata
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from league import roles  # noqa: E402
from market import regime as mregime, store as mstore  # noqa: E402
from ui import admstrip, i18n, market, naslovnica, search  # noqa: E402
from ui import html as H  # noqa: E402

D = 86400
FOUR = ["Influenceri", "Novčanici", "Provjera ruga", "Launchpadi"]
HREFS = ["/kol", "/wallets", "/provjera-ruga", "/market"]
ROLES = ("osnovni", "prijatelj", "admin")
LAST = calendar.timegm((2026, 12, 7, 0, 0, 0))          # the fixture's last full UTC day: 7.12.2026


def visible(html, role):
    """What a role gets of a cached page: admins the page as it is, others without adm-only and own-only parts; the
    rows the menu hides for the role (r-pri for the basic role, r-adm for both non-admins) are left out too."""
    if role != "admin":
        html = admstrip.strip(admstrip.strip(html), "own-only")
    hide = {"osnovni": ("r-pri", "r-adm"), "prijatelj": ("r-adm",), "admin": ()}[role]
    for cls in hide:
        html = admstrip.strip(html, cls)
    return html


def names_in(html, hrefs=HREFS):
    """The names of the links to the four pages, in page order."""
    found = []
    for m in re.finditer(r'<a href="([^"]+)"[^>]*>([^<]+)', html):
        if m.group(1) in hrefs:
            found.append(m.group(2).strip())
    return found


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


def js_search(q):
    """The search box's page filter (ui/html.py SEARCH_JS render()): every word in name+desc+kw+sec, first five."""
    items = json.loads(H._pages_json().replace("<\\/", "</"))
    w = fold(q).split()
    return [p["name"] for p in items if all(x in fold(" ".join([p["name"], p["desc"], p["kw"], p["sec"]])) for x in w)][:5]


def walk(html):
    """English walk of a piece of HTML: the segments the static dictionary (ui/i18n_en.json) does not have."""
    missing = []
    i18n._load()
    tok = i18n.LANG.set("en")
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            names = i18n._NAMES.set(i18n._names_rx(html))
            out = i18n._walk(html)
            i18n._NAMES.reset(names)
    finally:
        i18n.LANG.reset(tok)
    return missing, out


def t_missing(s):
    i18n._load()
    tok = i18n.LANG.set("en")
    missing = []
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            out = i18n.t(s)
    finally:
        i18n.LANG.reset(tok)
    return missing, out


# ---------- the menu ----------------------------------------------------------------------------------------------

class Menu(unittest.TestCase):
    def test_four_data_sets_match_the_home_page(self):
        self.assertEqual([p["name"] for p in H.CETIRI], FOUR)
        self.assertEqual([p["href"] for p in H.CETIRI], HREFS)
        heads = [x[1] for x in naslovnica.T["hr"]["prods"]]
        self.assertEqual(len(heads), 4)
        for p, head in zip(H.CETIRI, heads):              # the description is the home page's headline
            self.assertTrue(p["desc"].startswith(head), (p["desc"], head))
        # 8.12. evening (IZBORNIK, revizija, prijedlog 7): the menu has five items; Influenceri and Novčanici are
        # items, Provjera ruga is the first link under Tokeni and Launchpadi the link under Tržište
        tree = dict(H.stablo())
        self.assertIn("/kol", H.PET)
        self.assertIn("/wallets", H.PET)
        self.assertEqual(tree["/tokens"][0], "/provjera-ruga")
        self.assertEqual(tree["/trziste"], ["/market", "/projekti"])
        self.assertNotIn("/market", [p["href"] for s, items in H.SECTIONS if s == "Sustav" for p in items])
        self.assertEqual([h for h, _i, _t in H.BOTTOM], list(H.PET))

    def test_every_role_sees_the_four_names_in_order(self):
        # 8.12. evening (IZBORNIK): the five-item menu replaced the six-item one and the "Više" page. For every role
        # each of the four names is a menu item or a link in the row under a menu item the role sees (one tap more),
        # under exactly the home page's name; the row of four on Pregled keeps the home page's order (tested below)
        # 25.12.: the rows hold an item's views, so the four names are in the menu, in the overview one tap from every
        # screen (Launchpadi there under what the owner calls it, "Meme tržište") and in the row of four on Pregled
        side = H.side_menu("/pregled", "/pregled")
        items = json.loads(H._pages_json().replace("<\\/", "</"))
        for role in ROLES:
            menu = visible(side, role)
            under = visible(H.sve_html(), role) + visible(H.cetiri_links(), role)
            got = dict(zip(HREFS, FOUR))
            for href, name in got.items():
                self.assertRegex(menu + under, rf'<a href="{href}"[^>]*>(?:<svg.*?</svg>)?{name}</a>', (role, href))
                if href not in H.PET:
                    self.assertIn(f'<a href="{href}">', visible(H.sve_html(), role), (role, href))   # one tap, any screen
            self.assertLess(menu.index('href="/kol"'), menu.index('href="/wallets"'), role)   # the home page's order
            self.assertLess(menu.index('href="/wallets"'), menu.index('href="/tokens"'), role)
            # the search list (the same for every role; none of the four is refused to any role)
            self.assertEqual(sorted(p["name"] for p in items if p["href"] in HREFS
                                    and roles.deny_get(p["href"], role) is None), sorted(FOUR), role)
        for href in HREFS:
            self.assertEqual(H._role_cls(href), "", href)
        self.assertEqual(side.count('href="/kol"'), 1)
        self.assertNotIn("telegram", H.red("/kol").lower())   # 26.12. (vlasnik: "u izborniku ih makni skroz")

    def test_search_finds_launchpads_and_the_rug_check(self):
        for q in ("launchpad", "pump.fun", "Launchpadi", "pumpfun"):
            self.assertIn("Launchpadi", js_search(q), q)
            self.assertIn("Launchpadi", [p["name"] for p in search.pages(q)], q)
        for q in ("rug", "provjera ruga"):
            self.assertIn("Provjera ruga", js_search(q), q)
            self.assertIn("Provjera ruga", [p["name"] for p in search.pages(q)], q)

    def test_racun_columns(self):
        # 8.12. evening (IZBORNIK): the two columns of "Više" (split from group sizes, html.vise_half) are gone with the
        # page; Račun has one column for a user and a second one, the admins' part, only in an admin's copy
        from ui import racun
        _t, body = racun.page({})
        left, right = body.split("<div class=ms-cols>", 1)[1].split("<div class=adm-only>", 1)
        self.assertIn('href="/vodic"', left)
        self.assertIn('href="/usage"', right)
        self.assertNotIn("<div class=adm-only>", admstrip.strip(body))
        self.assertFalse(hasattr(H, "vise_half"))

    def test_no_five_days_in_the_menu(self):
        from ui import racun, vodic
        self.assertFalse(hasattr(H, "VISE_NOTE"))
        text = " ".join(p["desc"] + " " + p["name"] for _s, items in H.SECTIONS for p in items)
        pod = "".join(H.red(h) for h in H.PET) + H.sve_html()
        for s in (text, racun.page({})[1], vodic.page({})[1][:3000], pod, H.side_menu("/pregled", "/pregled"),
                  H._pages_json(), json.dumps(H.pages_extra("admin", owner=True), ensure_ascii=False)):
            self.assertNotIn("5 dana", s)

    def test_phone_bar_lights_the_item_the_two_pages_live_under(self):
        # 8.12. evening (IZBORNIK): Provjera ruga lights Tokeni and Launchpadi lights Tržište (both lit "Više")
        self.assertIn('<a href="/tokens" class="on">', H.bottom_bar("/provjera-ruga"))
        self.assertIn('<a href="/trziste" class="on">', H.bottom_bar("/market"))
        self.assertNotIn("r-osn", H.bottom_bar("/market"))        # 25.12.: every role has the real Tržište
        self.assertNotIn('<a href="/tokens" class="on">', H.bottom_bar("/kol"))
        self.assertNotIn('class="vise on"', H.bottom_bar("/wallets"))


# ---------- access --------------------------------------------------------------------------------------------------

class Access(unittest.TestCase):
    def test_every_role_opens_the_four(self):
        for href in HREFS:
            for role in ROLES:
                self.assertIsNone(roles.deny_get(href, role), (href, role))
        self.assertIsNone(roles.deny_get("/market", "osnovni"))
        self.assertIsNone(roles.deny_get("/trziste", "osnovni"))        # 25.12., vlasnik

    def test_basic_role_text_names_what_it_sees(self):
        w = roles.WHAT["osnovni"]
        for word in ("influencere", "novčanike", "provjeru ruga", "launchpade", "tokene"):
            self.assertIn(word, w)


# ---------- /pregled -----------------------------------------------------------------------------------------------

from tests import test_pregled_svjeze_offline as PSV  # noqa: E402
from ui import pocetna  # noqa: E402


class Pregled(PSV.Base):
    def test_four_links_between_the_open_line_and_the_fresh_blocks(self):
        with mock.patch.object(pocetna, "open_real", return_value=(1, 0.1)), \
                mock.patch.object(pocetna, "kol_later_row", return_value=""), \
                mock.patch.object(pocetna, "makro_line", return_value=""), \
                mock.patch.object(pocetna, "data_foot", return_value=""):
            h = pocetna.page({}, now=self.now)[1]
        top, risk, chips = h.index('class="ms-top"'), h.index('class="pg-open"'), h.index("class=pg-4")
        fresh = h.index("class=pg-fresh ")
        self.assertLess(top, risk)
        self.assertLess(risk, chips)
        self.assertLess(chips, fresh)
        row = h[chips:h.index("</nav>", chips)]
        self.assertEqual(re.findall(r'<a href="([^"]+)">([^<]+)</a>', row), list(zip(HREFS, FOUR)))
        for role in ROLES:                                    # the cached page is the same for everyone: all four open
            self.assertEqual(names_in(visible(row, role)), FOUR, role)

    def test_without_open_money_the_row_follows_the_title(self):
        h = self.page()
        self.assertLess(h.index('class="ms-top"'), h.index("class=pg-4"))
        self.assertLess(h.index("class=pg-4"), h.index("class=pg-fresh "))

    def test_calls_subtitle_says_before_cost(self):
        h = self.page()
        self.assertIn("Zadnja 24 h; postotak je kretanje od poziva, prije troška", h)


# ---------- /market: Launchpadi -------------------------------------------------------------------------------------

def market_db(path, last=LAST, days=40, pump=(2e6, 1e6), lab=(5e5, 5e5), snap24=None, partial=None):
    """market.db with full days up to `last`: pump.fun at pump[0] a day in the last 7 days and pump[1] before,
    LaunchLab likewise, a tiny launchpad, one DEX, one terminal, the group totals and DefiLlama's Solana total.
    snap24: a snapshot row (total24h of all launchpads) that must never reach the answer. partial: (day, reporting
    protocols) for an unfinished newest day after `last`."""
    con = mstore.connect(path)
    con.executemany("INSERT INTO platforms VALUES (?,?,?,?)", [
        ("pump.fun", "pump.fun", "Launchpad", "launchpad"), ("launchlab", "LaunchLab", "Launchpad", "launchpad"),
        ("tiny", "Tiny", "Launchpad", "launchpad"), ("orca-dex", "Orca DEX", "Dexs", "dex"),
        ("axiom", "Axiom", "Trading App", "terminal")])
    rows = []
    for i in range(days):
        d = last - i * D
        p, lb = (pump[0], lab[0]) if i < 7 else (pump[1], lab[1])
        lp = p + lb + 100.0
        rows += [(d, "pump.fun", p), (d, "launchlab", lb), (d, "tiny", 100.0), (d, "orca-dex", 5e7),
                 (d, "axiom", 3e5), (d, "all:launchpad", lp), (d, "all:dex", 5e7), (d, "all:terminal", 3e5),
                 (d, "all:solana", 2e8), (d, "meta:reporting", 100.0)]
    if partial:
        day, n = partial
        rows += [(day, "pump.fun", 1e3), (day, "all:launchpad", 1e3), (day, "all:dex", 1e5),
                 (day, "meta:reporting", float(n))]
    con.executemany("INSERT INTO daily VALUES (?,?,?)", rows)
    if snap24 is not None:
        con.execute("INSERT INTO snap VALUES (?,?,?,?)", (last + D + 3600, "all:launchpad", snap24, snap24 * 7))
    con.execute("INSERT INTO regime VALUES (?,?,?,?,?)", (last, 72.0, "vruće", json.dumps({
        "launchpad_7d": 1.75e7, "launchpad_growth7d": 0.66, "dex_7d": 3.5e8, "dex_growth7d": 0.0,
        "terminal_7d": 2.1e6, "terminal_growth7d": 0.0, "launchpad_share": 0.05, "sol_price": 140.0,
        "sol_price_7d": 0.02}), last + D))
    con.commit()
    con.close()


class Launchpadi(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.db = os.path.join(self.d, "market.db")
        for target, attr, val in ((mstore, "DB", self.db), (market.data, "PAPER_DB", os.path.join(self.d, "paper.db"))):
            p = mock.patch.object(target, attr, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(mregime, "current", lambda con=None: mregime.at(LAST + D + 3600, con))
        p.start()
        self.addCleanup(p.stop)

    def page(self, now=LAST + D + 12 * 3600, **kw):
        if not os.path.exists(self.db):
            market_db(self.db, **kw)
        return market.page({}, now=now)

    @staticmethod
    def answer(body):
        return re.search(r'<p class="mk-ans">(.*?)</p>', body).group(1)

    def test_title_h1_and_answer_first(self):
        title, body = self.page()
        self.assertEqual(title, "Launchpadi")
        self.assertIn("<h1>Launchpadi u brojkama</h1>", body)
        order = [body.index(x) for x in ('<h1>', 'class="mk-ans"', 'class="mk-why"', "<h2>Po launchpadu</h2>",
                                          "<h2>Trend", 'href=/hr/solana-launchpadi', '<details class="mk-more">')]
        self.assertEqual(order, sorted(order))
        more = body[body.index('<details class="mk-more">'):]
        for h in ("Trading terminali i botovi", "Najveći Solana DEX-ovi", "Po danu", "Hipoteza",
                  "Naši demo tradeovi po režimu", "Režim za"):
            self.assertIn(h, more)
            self.assertNotIn(h, body[:body.index('<details class="mk-more">')])
        self.assertEqual(body.count("<details"), 1)
        self.assertNotIn("<details open", body)
        why = re.search(r'<ul class="mk-why">(.*?)</ul>', body).group(1)
        self.assertTrue(2 <= why.count("<li>") <= 3)
        for href in ("/hr/solana-trziste", "/hr/indeks-sezone-meme-coina", "/hr/solana-launchpadi",
                     "/hr/solana-dex-volumen", "/hr/najbolje-vrijeme-za-trgovanje-kriptom"):   # the public links stay
            self.assertIn(f"href={href}", body)

    def test_answer_from_the_daily_series(self):
        _t, body = self.page()
        a = self.answer(body)
        # 7.12. is the fixture's last daily day and yesterday for a visit on 8.12.
        self.assertIn("Jučer (<span translate=no>7.12.</span>)", a)
        self.assertIn("<b translate=no>2,5M $</b> prometa", a)                # 2 000 000 + 500 000 + 100
        self.assertIn("<b translate=no>pump.fun (bonding curve)</b> s <b translate=no>80 %</b>", a)   # 14M / 17,5M
        self.assertIn("u zadnjih 7 dana", a)
        self.assertIn("<b translate=no>67 %</b> više prometa nego tjedan prije", a)   # 17,5M against 10,5M
        # the table's share of the largest launchpad is the share the sentence names
        row = re.search(r"pump\.fun \(bonding curve\)</span></td>.*?</tr>", body).group(0)
        self.assertIn(" 80%</td>", row)
        self.assertIn('class="n">Jučer', body)

    def test_the_date_and_not_yesterday_on_a_later_visit(self):
        _t, body = self.page(now=LAST + 3 * D + 3600)
        a = self.answer(body)
        self.assertTrue(a.startswith("Zadnjeg punog dana (<span translate=no>7.12.</span>)"), a)
        self.assertNotIn("Jučer", a)
        self.assertIn('class="n">Zadnji dan', body)
        self.assertNotIn('class="n">Jučer', body)
        self.assertIn("Trenchevi: vruće (7.12.)", body)
        self.assertNotIn("(jučer)", body)

    def test_snapshot_total24h_never_moves_the_answer(self):
        market_db(self.db, snap24=9.9e9)
        a1 = self.answer(market.page({}, now=LAST + D + 3600)[1])
        os.remove(self.db)
        market_db(self.db, snap24=1.0)
        a2 = self.answer(market.page({}, now=LAST + D + 3600)[1])
        self.assertEqual(a1, a2)
        self.assertNotIn("9,9B", a1)

    def test_an_unfinished_newest_day_is_left_out(self):
        market_db(self.db, partial=(LAST + D, 40))      # 8.12.: 40 of the usual 100 protocols reported so far
        a = self.answer(market.page({}, now=LAST + 2 * D + 3600)[1])
        self.assertIn("(<span translate=no>7.12.</span>)", a)
        self.assertIn("2,5M $", a)
        self.assertIn("Zadnjeg punog dana", a)          # 7.12. is not yesterday on 9.12.

    def test_falling_and_flat_weeks(self):
        market_db(self.db, pump=(1e6, 2e6))
        _t, body = market.page({}, now=LAST + D + 3600)
        self.assertIn("manje prometa nego tjedan prije", self.answer(body))
        self.assertIn("Najviše je pao <b translate=no>pump.fun (bonding curve)</b>: <b translate=no>−7,0M $</b>",
                      body)
        os.remove(self.db)
        market_db(self.db, pump=(1e6, 1e6))
        _t, body = market.page({}, now=LAST + D + 3600)
        self.assertIn("svi zajedno imali su isti promet kao tjedan prije", self.answer(body))
        self.assertNotIn("Najviše je", body)

    def test_no_mover_when_a_week_is_incomplete(self):
        # review 8.12.: the 7-day change is left out when either week of all:launchpad misses a day; the launchpad that
        # "grew or fell the most" follows the same rule, else a missing day reads as a rise or a fall that never was
        market_db(self.db, days=10)                     # the week before has only 3 days
        _t, body = market.page({}, now=LAST + D + 3600)
        self.assertNotIn("Najviše je", body)
        self.assertNotIn("tjedan prije", self.answer(body))
        os.remove(self.db)
        market_db(self.db)
        con = sqlite3.connect(self.db)                  # one day missing inside the last week (a temporary fixture)
        con.execute("DELETE FROM daily WHERE day=?", (LAST - 2 * D,))
        con.commit()
        con.close()
        _t, body = market.page({}, now=LAST + D + 3600)
        self.assertNotIn("Najviše je", body)
        os.remove(self.db)
        market_db(self.db)                              # both weeks complete: the reason is there
        _t, body = market.page({}, now=LAST + D + 3600)
        self.assertIn("Najviše je porastao <b translate=no>pump.fun (bonding curve)</b>", body)

    def test_no_thresholds_or_formulas_in_the_html(self):
        _t, body = self.page()
        self.assertIn("data-tip=", body)                 # the regime tooltip is there, in words
        for bad in ("66+", "33 i manje", "(0-1)", "ispod $10k", "$10k", "Hype ocjena", "zaustavlja nove demo ulaze",
                    "Makro ulazi u ocjenu"):
            self.assertNotIn(bad, body, bad)
        self.assertIn(market.REGIME_TIP, body.replace("&#x27;", "'"))

    def test_empty_market_db_keeps_its_message(self):
        _t, body = market.page({}, now=LAST)            # no file at all
        self.assertIn("Još nema podataka o tržištu. Bot ih skuplja sam svaki sat.", body)
        self.assertIn("<h1>Launchpadi u brojkama</h1>", body)
        mstore.connect(self.db).close()                  # a file without rows
        title, body = market.page({}, now=LAST)
        self.assertEqual(title, "Launchpadi")
        self.assertIn("Još nema podataka o tržištu. Bot ih skuplja sam svaki sat.", body)

    def test_reads_no_network(self):
        import urllib.request
        with mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("no fetch")):
            self.page()


# ---------- English --------------------------------------------------------------------------------------------------

class English(unittest.TestCase):
    def test_dictionary_stays_one_line(self):
        path = os.path.join(os.path.dirname(i18n.__file__), "i18n_en.json")
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        d = json.loads(raw)
        self.assertEqual(raw.count("\n"), 1)
        self.assertEqual(raw, json.dumps(d, ensure_ascii=False) + "\n")

    def test_menu_strings(self):
        for p in H.CETIRI:
            for s in (p["name"], p["desc"]):
                self.assertEqual(t_missing(s)[0], [], s)
        self.assertEqual(t_missing("Četiri skupa podataka"), ([], "Four data sets"))
        self.assertEqual(t_missing("Launchpadi")[1], "Launchpads")
        for k in ("/market", "/provjera-ruga"):
            for s in H.INTRO[k]:
                self.assertEqual(walk(f"<p>{H.esc(s)}</p>")[0], [], s)
            a, b, c = H.INTRO[k]
            # the glossary entry of the page (ui/glossary._merge_pages: "<title>. <text>" and "Uloga u cjelini: <role>")
            self.assertEqual(walk(f"<p>{H.esc(a + '. ' + b)}</p><p>{H.esc('Uloga u cjelini: ' + c)}</p>")[0], [], k)
        m, out = walk(H.cetiri_links())
        self.assertEqual(m, [])
        self.assertIn(">Launchpads</a>", out)
        self.assertEqual(walk("<title>Launchpadi · MemeSonar</title>")[0], [])

    def test_more_page_rows_and_page_titles(self):
        # pre-deploy review 8.12.: on the English app the "Više" page showed three of the four names in Croatian (a row
        # there is the name followed by its arrow element, a segment of its own), and so did the new page's <title>.
        # 9.12.: "Više" is gone with the five-item menu (IZBORNIK); the four names are now menu items after their icon
        # element and links in the row under an item, so the same English walk runs over those, for every role
        english = dict(zip(HREFS, ["Influencers", "Wallets", "Rug check", "Launchpads"]))
        side = H.side_menu("/pregled", "/pregled")
        for role in ROLES:
            menu = visible(side, role)
            under = visible(H.sve_html(), role) + visible(H.cetiri_links(), role)
            m, out = walk(menu + under + visible(H.bottom_bar("/pregled"), role))
            self.assertEqual([k for k in m if any(n in k for n in FOUR)], [], role)
            for href, name in english.items():
                self.assertRegex(out, rf'<a href="{href}"[^>]*>(?:<span class="bi">)?(?:<svg.*?</svg>)?(?:</span>)?'
                                      rf'{name}</a>', (role, href))
            # 25.12.: the row of four on Pregled is the one place with all four; it keeps the order of the home page
            self.assertEqual(list(dict.fromkeys(names_in(walk(visible(H.cetiri_links(), role))[1]))), list(english.values()), role)
        for name in FOUR:
            self.assertEqual(walk(f"<title>{name} · MemeSonar</title>")[0], [], name)

    def test_basic_role_text(self):
        w = roles.WHAT["osnovni"]
        for s in (w, "Osnovni: " + w):
            self.assertEqual(t_missing(s)[0], [], s)
        self.assertEqual(walk(f"<p>{H.esc(w)}</p>")[0], [])
        # the list on the roles page (ui/userroles) and the line of a refused page (run_ui._forbidden)
        li = f"<ul><li><b>{roles.LABEL['osnovni']}</b> {H.tip('Osnovni: ' + w)}: {H.esc(w)}</li></ul>"
        self.assertEqual(walk(li)[0], [])
        m, out = walk(f"<p>Tvoja uloga je <b>Osnovni</b><span class=mut>: {H.esc(w)}</span></p>")
        self.assertEqual([k for k in m if "Gleda" in k], [])
        self.assertIn(": Sees influencers, wallets, the rug check, the crypto market, launchpads and tokens.", out)

    def test_calls_subtitle(self):
        from ui import pregledsvjeze as PS
        import time
        now = int(time.time())
        html = PS._block("Svježi pozivi influencera", "Zadnja 24 h; postotak je kretanje od poziva, prije troška",
                         "najnoviji", now - 600, PS.WINDOW_CALLS_S, now, "", "pg-pozivi", "Influenceri", "/kol")
        sub = re.search(r"<p class=pg-fresh-s>.*?</p>", html).group(0)
        m, out = walk(sub)
        self.assertEqual([k for k in m if "postotak" in k or "Zadnja" in k], [])
        self.assertIn("before cost", out)

    def test_market_page_new_strings(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        cases = [(dict(), LAST + D + 3600), (dict(), LAST + 3 * D), (dict(pump=(1e6, 2e6)), LAST + D + 3600),
                 (dict(pump=(1e6, 1e6)), LAST + D + 3600), (dict(days=10), LAST + D + 3600)]
        for i, (kw, now) in enumerate(cases):
            db = os.path.join(d, f"m{i}.db")
            market_db(db, **kw)
            with mock.patch.object(mstore, "DB", db), mock.patch.object(market.data, "PAPER_DB", os.path.join(d, "p.db")), \
                    mock.patch.object(mregime, "current", lambda con=None: mregime.at(LAST + D + 3600, con)):
                _t, body = market.page({}, now=now)
            parts = [re.search(r"<h1>.*?</h1>", body).group(0),
                     re.search(r'<p class="mk-ans">.*?</p>', body).group(0),
                     re.search(r'<ul class="mk-why">.*?</ul>', body).group(0),
                     "<h2>Po launchpadu</h2>",
                     f"<p class=mut>{H.esc(market.TABLE_HINT)}</p>",
                     re.search(r"<summary>.*?</summary>", body).group(0),
                     re.search(r"<span>Trenchevi: [^<]*</span>", body).group(0)]
            if "Zadnji dan" in body:
                parts.append("<table><tr><th>Zadnji dan</th></tr></table>")
            for part in parts:
                self.assertEqual(walk(part)[0], [], (i, part))
            tail = re.search(r"<p class=mut style='margin:8px 0'>.*?</p>", body).group(0)
            self.assertEqual([k for k in walk(tail)[0] if "Izvor za" in k], [], i)
            self.assertEqual(t_missing(market.REGIME_TIP)[0], [])
        con = sqlite3.connect(os.path.join(d, "m0.db"))
        try:
            ans = market.answer_html(market.odgovor(con, LAST), LAST + D + 3600)
        finally:
            con.close()
        _m, out = walk(f'<p class="mk-ans">{ans}</p>')
        self.assertIn("Yesterday (<span translate=no>7.12.</span>) all launchpads together traded", out)
        self.assertIn("$2.5M", i18n.figures(out))


if __name__ == "__main__":
    unittest.main()
