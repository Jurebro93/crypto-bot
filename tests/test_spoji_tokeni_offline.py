"""SPOJI-TOKENI (14.12., val 2, revizija prijedlog 7; vlasnik: "Jedna lista s filtrima: u rasponu sada, najveći, novi,
BNB. Prekidač Tokeni | Novčanici."): the app's token lists are one list with four chips, wallets are its second view.

    * the chip row U rasponu sada · Najveći · Novi · BNB on /tokens and on /bnb/tokeni (the BNB chip is the BNB list)
    * /tokens opens on the range list while it is fresh and has a token, else on "Najveći"; a failing range reader
      never takes the page down; no test here depends on the range data of the machine (page(raspon=...))
    * "Najveći" = what the two old size tabs showed, as one list; "Novi" = the youngest tracked tokens, the age counted
      from the oldest date we hold (the coin's stored record when it is older, never a floored date)
    * the old addresses: ?t=15 and ?t=2 go to "Najveći", unknown views to /tokens, "Skočili nedavno" keeps its address
    * the switch Tokeni | Novčanici at the start of the row of links (ui/html.pod_links), under both menus
    * /wallets links to the BNB Chain wallets; the English app has every new segment in the static dictionary
    * the public coin list gets the filter group "Range" only behind SPOJI_TOKENI_JAVNO (default off: the same bytes,
      the range is not even read)
    * the network pill on the two app lists is one constant (ui/tokens.MREZA_PILL); a single token page has neither
      the pill nor the chips

Offline: temporary SQLite files, no network."""
import calendar
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tests.test_raspon_stranice_offline as RS  # noqa: E402   (its Base: a token page with every source stubbed)
from tests.test_bnbmreza_offline import NOW as BNOW, TOK, build_db  # noqa: E402
from tests.test_coins_offline import LIST  # noqa: E402
from tests.test_skrivanje_offline import INTERNAL, RECIPE  # noqa: E402
from tokenstranice import podaci  # noqa: E402
from ui import bnbmreza as B, coins, coinseo, i18n, midcaplist, pages, public, tokens  # noqa: E402
from ui import html as H  # noqa: E402
from ui import redak as R  # noqa: E402
from veliki import midcap  # noqa: E402

NB = R.NBSP
D = 86400
NOW = 1_765_000_000
CHIPS = [("/tokens?t=raspon", "U rasponu sada"), ("/tokens?t=najveci", "Najveći"), ("/tokens?t=novi", "Novi"),
         ("/bnb/tokeni", "BNB")]
OPTION_A = ("/tokens", "/kol", "/trziste", "/vodic", "/racun")      # the approved five (ui/html.py, comment over PET)
# the public graduation survival link as /tokens prints it on origin/main b5c0169 (hackathon cluster: frozen)
LONGTAIL = ('<p class="ms-hint"><a class="ms-acc" href="/hr/prezivljavanje-nakon-bondanja">Preživljavanje nakon '
            'bondanja</a>: koliko pump.fun, letsbonk i bags tokena živi 1 h, 24 h i 7 dana nakon bondanja.</p>')
# the segments this package adds, as ui/i18n cuts them from the finished HTML, with their English
NEW_KEYS = {
    "Najveći": "Biggest", "Novi": "New", "BNB": "BNB",
    # 23.12.: the view shows only checked, healthy, younger tokens (kvaliteta/zdravlje.py)
    "Mlađi tokeni koji su prošli našu provjeru. Prvi su oni kojima promet traje.":
        "Younger tokens that passed our check. The ones whose trading keeps going come first.",
    "Prošao je našu provjeru.": "It passed our check.",
    "star {0} d": "{0} d old",
    "Tek pokrenuti tokeni kojima promet traje češće su živi i nakon {0} dana, ali većina novih tokena ipak padne. "
    "Ovo nije financijski savjet.": "Freshly launched tokens whose trading keeps going are more often still alive after "
                                    "{0} days, but most new tokens still fall. This is not financial advice.",
    "Provjera novih tokena još traje.": "The check of new tokens is still running.",
    "<1/>: tokeni koji su naglo skočili u zadnjih {0} dana.": "<1/>: tokens that jumped sharply in the last {0} days.",
    "BNB Chain novčanici": "BNB Chain wallets",
}
# segments of the same pages that the static dictionary did NOT have on origin/main b5c0169 (they come from the
# server's own dictionary); measured by walking the pages there. Nothing outside these sets may be missing now.
MAIN_MISSING = {
    "tokens": {"vol. {0}M $", "vol. {0}k $", "<1></1>Solana",
               "<1/>: prate li tokeni BTC, i kad se događaju skokovi i padovi.",
               "<1/>: koliko pump.fun, letsbonk i bags tokena živi {0} h, {1} h i {2} dana nakon bondanja."},
    "bnb": {"<1></1>Solana"},
    "pod": set(),
    "hint": set(),
}


def tok(mint, sym, mcap, **kw):
    """A token as ui/midcaplist.load() returns it."""
    t = {"mint": mint, "symbol": sym, "name": sym + " coin", "mcap": mcap, "liq": 400_000, "vol24": 1_900_000,
         "c24": 2.0, "tier": midcaplist.tier(mcap), "pump": None, "fdv_only": False, "created_ts": None}
    t.update(kw)
    return t


def zdravi(toks):
    """The tokens as the health rule leaves them when it found them healthy."""
    return [dict(t, zdravlje={"ishod": "zdrav", "jup_ts": NOW, "znakovi": []}) for t in toks]


def data(toks, pumps=()):
    return {"ok": True, "tokens": list(toks), "pumps": list(pumps), "updated": NOW - 300,
            "n15": sum(1 for t in toks if t["tier"] == "15"), "n2": sum(1 for t in toks if t["tier"] == "2"),
            "pumped7": len(pumps)}


def pump(mint, sym, ago_s):
    return dict(eid=1, token=mint, symbol=sym, t0=NOW - ago_s, peak_ts=NOW - ago_s + 7200, pct=140.0, peak_mc=40e6,
                tier="pumpa15", groups=3, mcap=30e6, c24=2.0, liq=4e5, vol24=1.9e6, fdv_only=False, name=sym + " coin")


def rrow(mint, sym, pol=0.35):
    """A row of "U rasponu sada" as tokenstranice.podaci.u_rasponu() returns it."""
    return {"mint": mint, "simbol": sym, "polozaj": pol, "sirina": 0.4, "traje_s": 6 * D, "hodova": 2,
            "povijest": {"zavrseno": 3, "dolje": 1}}


BIG, MID, SMALL = "BigMint" + "1" * 37, "MidMint" + "2" * 37, "SmlMint" + "3" * 37
TOKS = [tok(BIG, "BIGG", 20e6), tok(MID, "MIDD", 5e6, vol24=900_000), tok(SMALL, "SMLL", 1e6)]
DATA = data(TOKS, [pump(BIG, "BIGG", 2 * D)])


def seg(html, n=0):
    """The n-th calm segment (<nav class="ms-seg">) of a page."""
    return re.findall(r'<nav class="ms-seg">.*?</nav>', html)[n]


def links(html):
    return re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', html)


def lit(html):
    """[(href, has aria-current)] of the lit links of a piece of HTML."""
    return [(m.group(1), 'aria-current="page"' in m.group(0))
            for m in re.finditer(r'<a href="([^"]+)" class="on[^"]*"[^>]*>', html)]


def walk(html):
    """English walk with the static dictionary alone: (the segments it does not have, the English HTML)."""
    missing = []
    i18n._load()
    t = i18n.LANG.set("en")
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            names = i18n._NAMES.set(i18n._names_rx(html))
            out = i18n._walk(html)
            i18n._NAMES.reset(names)
    finally:
        i18n.LANG.reset(t)
    return missing, out


def page(qs=None, d=DATA, raspon=()):
    """The body of /tokens, never with the machine's own raspon.db: raspon=() = fresh range data with nobody in a
    range, a list = those rows, None = the range data is stale or missing."""
    if raspon is None:
        with mock.patch.object(tokens, "_raspon_rows", return_value=None):
            return tokens.page(qs or {}, now=NOW, d=d)[1]
    return tokens.page(qs or {}, now=NOW, d=d, raspon=list(raspon))[1]


def read(qs=None, d=DATA):
    """The body of /tokens through the real range reader; the caller patches tokenstranice.podaci."""
    return tokens.page(qs or {}, now=NOW, d=d)[1]


def no_coins():
    return mock.patch("ui.coins.top", return_value=[])


# ---------- 1. the chips ---------------------------------------------------------------------------------------------

class Chips(unittest.TestCase):
    def test_four_chips_in_the_approved_order(self):
        self.assertEqual(links(tokens.switch("/tokens?t=najveci")), CHIPS)
        self.assertEqual([lab for _k, lab in tokens.TABS], ["U rasponu sada", "Najveći", "Novi", "BNB"])
        self.assertEqual(tokens.TAB_KEYS, ("raspon", "najveci", "novi", "skok"))     # "bnb" is served by /bnb/tokeni
        for cur, _lab in CHIPS:
            self.assertEqual(lit(tokens.switch(cur)), [(cur, True)])
        self.assertEqual(lit(tokens.switch("/tokens?t=skok")), [])
        self.assertEqual(lit(tokens.switch("/dugorocno")), [])

    def test_every_view_prints_the_chips_and_no_network_pill(self):
        self.assertIs(tokens.MREZA_PILL, False)                 # the default: the approved mock
        with no_coins():
            views = [page({"t": t}) for t in ("raspon", "najveci", "novi", "skok")] + [page(), page(d=data([]))]
        for h in views:
            self.assertEqual(links(seg(h)), CHIPS)
            self.assertEqual(len(re.findall(r'<nav class="ms-seg">', h)), 1)
            self.assertNotIn("class=mreza", h)
            self.assertNotIn(".mreza{", h)
            # the head: title, the answer sentence, the chips, the search field
            order = [h.index(x) for x in ('<h1 class="ms-h1">Tokeni', '<p class="mc-ans">', '<nav class="ms-seg">', 'id="tk-f"')]
            self.assertEqual(order, sorted(order))

    def test_the_pill_comes_back_with_one_constant(self):
        with mock.patch.object(tokens, "MREZA_PILL", True):
            h = page()
        self.assertIn('<nav class=mreza aria-label="Mreža"><a href="/tokens" class="sol on" aria-current=page>', h)
        self.assertEqual(links(seg(h)), CHIPS)                  # in addition to the chips
        self.assertLess(h.index("class=mreza"), h.index('<p class="mc-ans">'))   # where it was: right under the title

    def test_survival_link_in_every_view(self):
        # hackathon cluster (frozen): the link to the public survival page keeps its address and text in every view
        self.assertEqual(tokens.LONGTAIL_LINK, LONGTAIL)
        with no_coins():
            views = [page({"t": t}) for t in ("raspon", "najveci", "novi", "skok")]
            views += [page({"t": t}, d=data([])) for t in ("najveci", "novi", "skok")]
            views += [page(raspon=[rrow(BIG, "BIGG")]), page(raspon=None)]
        for h in views:
            self.assertEqual(h.count(LONGTAIL), 1)
            self.assertIn(tokens.DUGO_LINK, h)
            self.assertIn(tokens.TRZISTE_LINK, h)


# ---------- 2. the default view ----------------------------------------------------------------------------------------

class DefaultView(unittest.TestCase):
    def test_fresh_range_rows_open_the_range_list(self):
        h = page(raspon=[rrow(MID, "MIDD", 0.1), rrow(BIG, "BIGG", 0.6)])
        self.assertEqual(lit(seg(h)), [("/tokens?t=raspon", True)])
        self.assertIn("U rasponu su 2 tokena. Prvi su oni najbliže dnu.", h)
        self.assertIn("Mrtvi tokeni nisu na listi.", h)
        self.assertLess(h.index(f'href="/token/{MID}"'), h.index(f'href="/token/{BIG}"'))
        self.assertEqual(h, page({"t": "raspon"}, raspon=[rrow(MID, "MIDD", 0.1), rrow(BIG, "BIGG", 0.6)]))

    def test_no_rows_or_stale_data_open_najveci(self):
        want = page({"t": "najveci"})
        self.assertEqual(lit(seg(want)), [("/tokens?t=najveci", True)])
        self.assertEqual(page(raspon=[]), want)                               # fresh, nobody in a range
        self.assertEqual(page(raspon=None), want)                             # stale or missing
        with mock.patch.object(podaci, "raspon_svjez", return_value=False), \
                mock.patch.object(podaci, "u_rasponu", side_effect=AssertionError("a stale list is not read")):
            self.assertEqual(read(), want)
        # the rows by market cap, both old tabs
        self.assertEqual([int(x) for x in re.findall(r'data-mc="(\d+)"', want)], [20_000_000, 5_000_000])

    def test_a_failing_range_reader_gives_najveci(self):
        want = page({"t": "najveci"})
        for target in ("raspon_svjez", "u_rasponu"):
            with mock.patch.object(podaci, "raspon_svjez", return_value=True), \
                    mock.patch.object(podaci, target, side_effect=RuntimeError("raspon.db is locked")):
                self.assertIsNone(tokens._raspon_rows(NOW), target)
                self.assertEqual(read(), want, target)
                self.assertIn("Podaci o rasponu nisu svježi", read({"t": "raspon"}), target)

    def test_the_range_rows_reader(self):
        rows = [rrow(BIG, "BIGG")]
        with mock.patch.object(podaci, "raspon_svjez", return_value=True), \
                mock.patch.object(podaci, "u_rasponu", return_value=rows):
            self.assertEqual(tokens._raspon_rows(NOW), rows)
            self.assertEqual(lit(seg(read())), [("/tokens?t=raspon", True)])
        with mock.patch.object(podaci, "raspon_svjez", return_value=True), \
                mock.patch.object(podaci, "u_rasponu", return_value=[]):
            self.assertEqual(tokens._raspon_rows(NOW), [])
            self.assertIn("Trenutno nijedan praćeni token nije u rasponu.", read({"t": "raspon"}))
        with mock.patch.object(podaci, "raspon_svjez", return_value=False):
            self.assertIsNone(tokens._raspon_rows(NOW))
        self.assertEqual(tokens.default_tab(rows), "raspon")
        for none in ([], None, (), "raspon", 0):
            self.assertEqual(tokens.default_tab(none), "najveci")
        self.assertEqual(tokens.tab_of({}, rows), "raspon")
        self.assertEqual(tokens.tab_of({"t": "novi"}, rows), "novi")
        self.assertEqual(tokens.tab_of({"t": "bnb"}, rows), "raspon")       # not a view of this page: the default
        self.assertEqual(tokens.tab_of(None), "najveci")

    def test_the_other_views_never_read_the_range(self):
        with mock.patch.object(tokens, "_raspon_rows", side_effect=AssertionError("read")), no_coins():
            for t in ("najveci", "novi", "skok"):
                self.assertIn("Tokeni", tokens.page({"t": t}, now=NOW, d=DATA)[1])
            with self.assertRaises(AssertionError):                           # the default view and the range view do
                tokens.page({}, now=NOW, d=DATA)
            with self.assertRaises(AssertionError):
                tokens.page({"t": "raspon"}, now=NOW, d=DATA)
            tokens.page({}, now=NOW, d=DATA, raspon=[])                       # the seam: nothing is read


# ---------- 3. "Najveći" from a synthetic midcap.db ---------------------------------------------------------------------

def midcap_db(path, rows, gate=()):
    """midcap.db with the collector's schema: rows = (mint, id, symbol, mcap, liq, vol24, created_ts, member);
    gate = (mint, failing code)."""
    con = midcap.connect(path)
    for mint, tid, sym, mc, liq, vol, created, member in rows:
        con.execute("INSERT INTO tokens (mint, id, symbol, mcap, liq, vol24, created_ts, first_ts, last_ts, member) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)", (mint, tid, sym, mc, liq, vol, created, NOW - 10 * D, NOW - 60, member))
        con.execute("INSERT INTO snap (id, ts, px, mc, liq, v24, c24) VALUES (?,?,?,?,?,?,?)",
                    (tid, NOW - 60, 0.01, int(mc), int(liq), int(vol), 4.5))
    con.executemany("INSERT INTO vrata (mint, kod, ts, chk, fdv_only) VALUES (?,?,?,?,0)",
                    [(m, kod, NOW - 600, NOW - 600) for m, kod in gate])
    con.commit()
    con.close()


class FromDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        j = lambda n: os.path.join(self.tmp.name, n)  # noqa: E731
        self.mdb = j("midcap.db")
        self.paths = {"midcap": self.mdb, "insajderi": None, "tokenstranice": None, "kol": None, "zapis": j("nema.db")}

    def load(self, path=None):
        return midcaplist.load(NOW, dict(self.paths, midcap=path or self.mdb))

    def test_najveci_holds_both_old_tabs_without_what_the_gate_hides(self):
        from kvaliteta import vrata
        kod = next(iter(vrata.KODOVI))
        midcap_db(self.mdb, [("BIG", 1, "BIGG", 20e6, 4e5, 1e6, NOW - 400 * D, 1), ("MID", 2, "MIDD", 5e6, 2e5, 5e5, NOW - 3 * D, 1),
                             ("DEAD", 3, "DEAD", 118e6, 3e4, 0, NOW - 90 * D, 1), ("LOW", 4, "LOWW", 1e6, 1e5, 1e5, NOW - D, 1),
                             ("OUT", 5, "OUTT", 30e6, 4e5, 1e6, NOW - 9 * D, 0)], gate=[("DEAD", kod)])
        d = self.load()
        self.assertEqual({t["mint"] for t in d["tokens"]}, {"BIG", "MID", "LOW"})
        self.assertEqual((d["n15"], d["n2"], d["hidden"]), (1, 1, 1))
        h = tokens.page({"t": "najveci"}, now=NOW, d=d)[1]
        rows = re.findall(r'<a class="mc-r mc-5" href="/token/([^"]+)"', h)
        self.assertEqual(rows, ["BIG", "MID"])                  # 20 M $, then 5 M $; not the hidden one, not under 2 M $
        self.assertNotIn("/token/DEAD", h)
        self.assertNotIn("/token/OUT", h)
        ans = re.search(r'<p class="mc-ans">([^<]+)</p>', h).group(1)
        self.assertTrue(ans.startswith("Pratimo 2 tokena: 1 vrijedi 15 M $ ili više, 1 između 2 i 15 M $."), ans)
        self.assertEqual(int(re.search(r"Pratimo (\d+)", ans).group(1)), len(rows))   # the sentence and the list agree
        self.assertIn('<span class="r d">Volumen 24 h</span>', h)                   # the column head of the old tabs

    def test_creation_date_is_read_by_its_own_query(self):
        midcap_db(self.mdb, [("BIG", 1, "BIGG", 20e6, 4e5, 1e6, NOW - 400 * D, 1), ("MID", 2, "MIDD", 5e6, 2e5, 5e5, None, 1),
                             ("ZERO", 3, "ZERO", 6e6, 2e5, 5e5, 0, 1)])
        got = {t["mint"]: t["created_ts"] for t in self.load()["tokens"]}
        self.assertEqual(got, {"BIG": NOW - 400 * D, "MID": None, "ZERO": None})
        # a tokens table without the column: every member is still listed (the date is simply unknown)
        old = os.path.join(self.tmp.name, "staro.db")
        con = sqlite3.connect(old)
        con.executescript("""CREATE TABLE tokens (mint TEXT PRIMARY KEY, id INTEGER UNIQUE, symbol TEXT, mcap REAL, liq REAL,
            vol24 REAL, last_ts INTEGER, src TEXT, member INTEGER DEFAULT 0);
            CREATE TABLE snap (id INTEGER, ts INTEGER, c24 REAL, mc REAL, liq REAL, c1h REAL);
            INSERT INTO tokens (mint, id, symbol, mcap, liq, vol24, last_ts, member) VALUES
                ('STARI', 1, 'STARI', 20e6, 3e5, 1e5, 1, 1), ('DRUGI', 2, 'DRUGI', 4e6, 3e5, 1e5, 1, 1);""")
        con.commit()
        con.close()
        d = self.load(old)
        self.assertEqual({t["mint"]: t["created_ts"] for t in d["tokens"]}, {"STARI": None, "DRUGI": None})
        self.assertEqual((d["n15"], d["n2"]), (1, 1))
        with no_coins():
            h = tokens.page({"t": "novi"}, now=NOW, d=d)[1]
        self.assertIn("Provjera novih tokena još traje.", h)
        self.assertIn("/token/STARI", tokens.page({"t": "najveci"}, now=NOW, d=d)[1])

    def test_novi_from_the_database(self):
        midcap_db(self.mdb, [("BIG", 1, "BIGG", 20e6, 4e5, 1e6, NOW - 400 * D, 1), ("MID", 2, "MIDD", 5e6, 2e5, 5e5, NOW - 3 * D, 1),
                             ("NODATE", 3, "NODT", 6e6, 2e5, 5e5, None, 1), ("LOW", 4, "LOWW", 1e6, 1e5, 1e5, NOW - D, 1),
                             ("LOS", 5, "LOSS", 7e6, 2e5, 5e5, NOW - 2 * D, 1), ("SVJEZ", 6, "SVJZ", 7e6, 2e5, 5e5, NOW - D, 1)])
        from kvaliteta import zdravlje
        con = sqlite3.connect(self.mdb)
        con.executescript(zdravlje.SCHEMA + "INSERT INTO zdravlje_kv VALUES ('prvi', 1);")
        con.executemany("INSERT INTO zdravlje (mint, ishod, kod, znakovi, rodjen, jup_ts) VALUES (?,?,?,'[]',?,?)",
                        [("MID", "zdrav", None, NOW - 3 * D, NOW), ("LOS", "nezdrav", "namjesteno", NOW - 2 * D, NOW)])
        con.commit()
        con.close()
        with no_coins():
            h = tokens.page({"t": "novi"}, now=NOW, d=self.load())[1]
        self.assertEqual(re.findall(r'<a class="mc-r mc-5 mc-nov" href="/token/([^"]+)"', h), ["MID"])   # young, checked, healthy
        self.assertIn("3 tokena skrivena", h)                               # staged, not checked, of unknown age
        with no_coins():
            h = tokens.page({"t": "najveci"}, now=NOW, d=self.load())[1]
        self.assertEqual(re.findall(r'<a class="mc-r mc-5" href="/token/([^"]+)"', h), ["BIG", "MID"])


# ---------- 3b. "Najveći": the empty states and the way to "Skočili nedavno" ---------------------------------------------

class Najveci(unittest.TestCase):
    def test_hint_to_the_jumps_under_the_list(self):
        h = page({"t": "najveci"})
        hint = ('<p class="ms-hint"><a class="ms-acc" href="/tokens?t=skok">Skočili nedavno</a>: tokeni koji su naglo '
                f'skočili u zadnjih {midcaplist.PUMP_LIST_DAYS} dana.</p>')
        self.assertIn(hint, h)
        self.assertLess(h.index('class="mc-list"'), h.index(hint))
        self.assertLess(h.index(hint), h.index(tokens.DUGO_LINK))
        for t in ("raspon", "skok"):
            self.assertNotIn("tokeni koji su naglo skočili", page({"t": t}))

    def test_empty_states(self):
        h = page({"t": "najveci"}, d=data([tok(SMALL, "SMLL", 1e6)]))       # tokens, but none of 2 M $ or more
        self.assertIn('<div class="mc-empty">Trenutno nijedan praćeni token ne vrijedi 2 M $ ili više.</div>', h)
        self.assertNotIn('class="mc-list"', h)
        with mock.patch("ops.fokus.on", return_value=True):                   # no tokens at all: as before
            h = page({"t": "najveci"}, d=data([]))
        self.assertEqual(h.count(tokens.EMPTY_ON), 2)                         # the answer sentence and the empty box
        with mock.patch("ops.fokus.on", return_value=False):
            self.assertIn(tokens.EMPTY_OFF, page({"t": "najveci"}, d=data([])))


# ---------- 4. "Novi" ------------------------------------------------------------------------------------------------

def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


class Novi(unittest.TestCase):
    def rows(self, h):
        """[(mint, the line under the name)] of the list."""
        return [(m.group(1), re.sub(r"<[^>]+>", "", m.group(2)))
                for m in re.finditer(r'<a class="mc-r mc-5 mc-nov" href="/token/([^"]+)".*?<span class="mc-w">(.*?)</span><span class="mc-m"', h)]

    def test_age_words(self):
        for age, want in ((20 * 60, "star 1 h"), (5 * 3600, "star 5 h"), (47.9 * 3600, "star 47 h"), (2 * D, "star 2 d"),
                          (59.9 * D, "star 59 d"), (60 * D, "star 2 mj."), (729 * D, "star 24 mj."), (730 * D, "star 2 g."),
                          (2000 * D, "star 5 g."), (-50, "star 1 h")):
            self.assertEqual(tokens._starost(NOW - age, NOW), want, age)

    def test_checked_young_ones_with_the_age_and_a_reason_under_the_name(self):
        toks = zdravi([tok("OLD", "OLDD", 30e6, created_ts=NOW - 900 * D), tok("DAY", "DAYY", 4e6, created_ts=NOW - 9 * D),
                       tok("NODATE", "NODT", 9e6), tok("MON", "MONN", 16e6, created_ts=NOW - 200 * D),
                       tok("WEEK", "WEEK", 3e6, created_ts=NOW - 12 * D, vol24=2_500_000),
                       tok("TINY", "TINY", 1e6, created_ts=NOW - 3600)]) + [tok("NOCHK", "NOCH", 5e6, created_ts=NOW - D)]
        with no_coins():
            h = page({"t": "novi"}, d=data(toks))
        got = self.rows(h)
        self.assertEqual([m for m, _ in got], ["WEEK", "DAY"])   # by trading; no old, dateless, small or unchecked one
        self.assertEqual([s for _, s in got], ["star 12 d · Prošao je našu provjeru.", "star 9 d · Prošao je našu provjeru."])
        self.assertEqual(lit(seg(h)), [("/tokens?t=novi", True)])
        self.assertLess(h.index("Mlađi tokeni koji su prošli našu provjeru."), h.index('class="mc-head mc-5"'))
        self.assertNotIn("tokeni koji su naglo skočili", h)

    def test_at_most_25_rows(self):
        toks = zdravi([tok(f"M{i:02d}", f"S{i:02d}", 3e6, vol24=1e6 - i, created_ts=NOW - (i + 1) * D) for i in range(40)])
        with no_coins():
            got = self.rows(page({"t": "novi"}, d=data(toks)))
        self.assertEqual(tokens.NOVI_N, 25)
        self.assertEqual([m for m, _ in got], [f"M{i:02d}" for i in range(25)])

    def test_empty_text_while_nothing_is_checked(self):
        with no_coins():
            h = page({"t": "novi"})
            self.assertIn('<div class="mc-empty">Provjera novih tokena još traje.</div>', h)
            self.assertNotIn("Mlađi tokeni koji su prošli", h)
            self.assertNotIn('class="mc-list"', h)
            with mock.patch("ops.fokus.on", return_value=True):
                self.assertIn(tokens.EMPTY_ON, page({"t": "novi"}, d=data([])))

    def test_age_from_the_oldest_date_we_hold(self):
        # midcap.db's date is the oldest pool of the collector's last pass: a 400-day-old coin with a 3-day-old pool
        toks = [tok("POOL", "POOL", 30e6, created_ts=NOW - 3 * D), tok("FRESH", "FRSH", 5e6, created_ts=NOW - 10 * D),
                tok("FLOOR", "FLOR", 8e6, created_ts=NOW - 2 * D), tok("COIN", "COIN", 6e6),
                tok("YOUNG", "YONG", 7e6, created_ts=NOW - 400 * D), tok("BADREC", "BADR", 9e6, created_ts=NOW - 20 * D)]
        recs = [{"mint": "POOL", "created": iso(NOW - 400 * D), "created_floor": 0},
                {"mint": "FLOOR", "created": "2024-06-07T00:00:00Z", "created_floor": 1},     # only "at least this old"
                {"mint": "COIN", "created": iso(NOW - 50 * D), "created_floor": None},        # the record is the only date
                {"mint": "YOUNG", "created": iso(NOW - 30 * D), "created_floor": 0},          # our own date is older
                {"mint": "BADREC", "created": "yesterday", "created_floor": 0},               # unreadable: midcap's own
                {"mint": "ELSE", "created": iso(NOW - D), "created_floor": 0}]
        with mock.patch("ui.coins.top", return_value=recs) as top:
            h = page({"t": "novi"}, d=data(zdravi(toks)))
        self.assertEqual(top.call_count, 1)                                   # the records are read once
        got = dict(self.rows(h))
        self.assertEqual(sorted(got), ["BADREC", "COIN", "FRESH"])        # POOL and YOUNG: older than the view
        self.assertNotIn("star 3 d", h)
        for m in ("POOL", "YOUNG"):                                           # the 400 days, not the 3 or the 30
            self.assertNotIn(f"/token/{m}", h)
        self.assertTrue(got["COIN"].startswith("star 50 d"), got["COIN"])
        self.assertNotIn("/token/FLOOR", h)                                   # no exact age from a floored date
        self.assertEqual(tokens._coin_ts("2026-01-02T03:04:05.123Z"), calendar.timegm((2026, 1, 2, 3, 4, 5)))
        for bad in (None, "", "yesterday", 20260102):
            self.assertIsNone(tokens._coin_ts(bad), bad)

    def test_a_date_in_the_future_is_not_a_date(self):
        # a bad creation date (ahead of the clock) must not pin a token to the top with a made-up "star 1 h"
        toks = [tok("AHEAD", "AHED", 30e6, created_ts=NOW + 5000), tok("REAL", "REAL", 5e6, created_ts=NOW - 20 * D),
                tok("RECOK", "RECK", 6e6, created_ts=NOW + 5000), tok("RECBAD", "RECB", 7e6, created_ts=NOW - 3 * D),
                tok("ONLYREC", "ONLY", 8e6)]
        with no_coins():
            h = page({"t": "novi"}, d=data(zdravi(toks[:2])))
        self.assertEqual(self.rows(h)[0][0], "REAL")
        self.assertEqual([m for m, _ in self.rows(h)], ["REAL"])
        self.assertNotIn("star 1 h", h)
        self.assertIn("/token/AHEAD", page({"t": "najveci"}, d=data(zdravi(toks[:2]))))   # still on "Najveći"
        recs = [{"mint": "RECOK", "created": iso(NOW - 50 * D), "created_floor": 0},     # the record's date is usable
                {"mint": "RECBAD", "created": iso(NOW + 9 * D), "created_floor": 0},     # the record is ahead: our own
                {"mint": "ONLYREC", "created": iso(NOW + 9 * D), "created_floor": 0}]    # the only date is ahead: out
        with mock.patch("ui.coins.top", return_value=recs):
            got = dict(self.rows(page({"t": "novi"}, d=data(zdravi(toks)))))
        self.assertEqual(sorted(got), ["REAL", "RECBAD", "RECOK"])
        self.assertTrue(got["RECBAD"].startswith("star 3 d"), got["RECBAD"])
        self.assertTrue(got["RECOK"].startswith("star 50 d"), got["RECOK"])
        self.assertEqual(tokens._rodjen([{"mint": "A", "created_ts": NOW}], NOW), {"A": NOW})   # exactly now: kept

    def test_records_unreadable_or_empty_leave_the_view_on_its_own_dates(self):
        toks = [tok("POOL", "POOL", 30e6, created_ts=NOW - 3 * D), tok("FRESH", "FRSH", 5e6, created_ts=NOW - 10 * D)]
        with no_coins():
            want = page({"t": "novi"}, d=data(zdravi(toks)))
        self.assertEqual([m for m, _ in self.rows(want)], ["FRESH", "POOL"])
        for bad in (RuntimeError("public.db is locked"), sqlite3.OperationalError("no such table")):
            with mock.patch("ui.coins.top", side_effect=bad):
                self.assertEqual(page({"t": "novi"}, d=data(zdravi(toks))), want)
        with mock.patch("ui.coins.top", return_value=None):
            self.assertEqual(page({"t": "novi"}, d=data(zdravi(toks))), want)
        with mock.patch("ui.coins.top", side_effect=AssertionError("nothing to date: not read")):
            page({"t": "novi"}, d=data([]))
            page({"t": "novi"}, d=data([tok(SMALL, "SMLL", 1e6, created_ts=NOW - D)]))

    def test_row_note_is_the_first_phrase_under_the_name(self):
        t = tok("M", "TOK", 30e6)
        self.assertIn(f'<span class="mc-w"><span>star 3 d</span> · <span>likv. 400k{NB}$</span>', tokens.mid_row(t, note="star 3 d"))
        self.assertEqual(tokens.mid_row(t, note=None), tokens.mid_row(t))
        self.assertEqual(tokens.mid_row(t, note=""), tokens.mid_row(t))


# ---------- 5. the old addresses ---------------------------------------------------------------------------------------

class Redirects(unittest.TestCase):
    def test_where_each_old_address_goes(self):
        r = tokens.redirect_for
        for qs in ({"t": "15"}, {"t": "2"}):
            self.assertEqual(r("/tokens", qs), "/tokens?t=najveci", qs)
        for qs in ({"t": "nesto"}, {"t": "bnb"}, {"t": ""}, {"view": "x"}, {"v": "jaki"}, {"tab": "dugo"}, {"pogled": "a"},
                   {"view": "x", "t": "2"}):
            self.assertEqual(r("/tokens", qs), "/tokens", qs)
        self.assertEqual(r("/tokens/jaki", {}), "/tokens")
        self.assertEqual(r("/tokens/jaki", {"t": "novi"}), "/tokens")
        for qs in ({}, None, {"t": "raspon"}, {"t": "najveci"}, {"t": "novi"}, {"t": "skok"}, {"sve": "1"}):
            self.assertIsNone(r("/tokens", qs), qs)
        self.assertIsNone(r("/bnb/tokeni", {"t": "2"}))

    def test_no_target_redirects_again(self):
        from urllib.parse import parse_qsl, urlsplit
        starts = [("/tokens/jaki", {})] + [("/tokens", q) for q in ({"t": "15"}, {"t": "2"}, {"t": "x"}, {"t": "bnb"},
                                                                    {"view": "novi"}, {"tab": "a", "t": "15"})]
        for path, qs in starts:
            to = tokens.redirect_for(path, qs)
            u = urlsplit(to)
            self.assertIsNone(tokens.redirect_for(u.path, dict(parse_qsl(u.query))), (path, qs, to))

    def test_run_ui_sends_the_redirect_before_the_page(self):
        # run_ui.py is not edited by this package: it already asks redirect_for for /tokens and answers 302
        with open(os.path.join(ROOT, "run_ui.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('if path in ("/tokens", "/tokens/jaki"):', src)
        self.assertRegex(src, r"to = tokens\.redirect_for\(path, qs\)\s+if to:\s+return self\._redirect\(to, code=302\)")


# ---------- 6. "Skočili nedavno" keeps its address ---------------------------------------------------------------------

class Skok(unittest.TestCase):
    def test_lists_the_pumps_and_lights_no_chip(self):
        pumps = [pump(BIG, "BIGG", 2 * D), dict(pump(MID, "MIDD", 5 * D), eid=2)]
        h = page({"t": "skok"}, d=data(TOKS, pumps))
        self.assertEqual(lit(seg(h)), [])
        self.assertEqual(links(seg(h)), CHIPS)
        self.assertEqual(re.findall(r'<a class="mc-r mc-5" href="/token/([^"]+)"', h), [BIG, MID])
        self.assertEqual([int(x) for x in re.findall(r'data-ts="(\d+)"', h)], [NOW - 2 * D, NOW - 5 * D])
        self.assertIn(f"+140{NB}% u 2 h", h)
        self.assertIn("prije skoka kupile 3 skupine novčanika", h)
        head = "<h2 class=ms-h2><span>Skočili nedavno</span></h2>"
        self.assertLess(h.index(head), h.index("Token · skok · skupine"))
        h = page({"t": "skok"})                                               # the view with nothing in it says so
        h0 = page({"t": "skok"}, d=data(TOKS))
        self.assertIn(f"U zadnjih {midcaplist.PUMP_LIST_DAYS} dana nijedan praćeni token nije skočio.", h0)
        self.assertIn(head, h0)
        self.assertIn(head, h)

    def test_links_of_pregled_resolve_to_served_views(self):
        with open(os.path.join(ROOT, "ui", "pocetna.py"), encoding="utf-8") as f:
            src = f.read()
        views = set(re.findall(r'"/tokens\?t=(\w+)', src)) | set(re.findall(r'href="?/tokens\?t=(\w+)', src))
        self.assertEqual(views, {"skok", "raspon"})
        for t in views:
            self.assertIn(t, tokens.TAB_KEYS)
            self.assertIsNone(tokens.redirect_for("/tokens", {"t": t}), t)
        self.assertIsNone(tokens.redirect_for("/tokens", {}))                 # the plain link


# ---------- 7. the BNB list is the fourth chip ---------------------------------------------------------------------------

class BnbList(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "bnb.db")
        env = mock.patch.dict(os.environ, {"BNB_DB": self.db})
        env.start()
        self.addCleanup(env.stop)
        build_db(self.db)

    def test_same_chips_with_bnb_lit_and_its_three_views_kept(self):
        for qs, cur in (({}, "/bnb/tokeni"), ({"v": "rast"}, "/bnb/tokeni?v=rast"), ({"v": "pumpe"}, "/bnb/tokeni?v=pumpe")):
            title, h = B.app_list(qs, now=BNOW)
            self.assertEqual(title, "BNB Chain tokeni")
            self.assertEqual(links(seg(h, 0)), CHIPS)
            self.assertEqual(lit(seg(h, 0)), [("/bnb/tokeni", True)])
            self.assertEqual(links(seg(h, 1)), [("/bnb/tokeni", "Po mcapu"), ("/bnb/tokeni?v=rast", "Rast 24 h"),
                                                ("/bnb/tokeni?v=pumpe", "S pumpama")])
            self.assertEqual(lit(seg(h, 1)), [(cur, True)])
            self.assertNotIn("class=mreza", h)
            self.assertNotIn(".mreza{", h)
            order = [h.index(x) for x in ('<h1 class="ms-h1">BNB Chain tokeni', '<p class="mc-ans">', "Osvježeno", seg(h, 0),
                                          seg(h, 1), 'id="tk-f"', 'class="mc-head"')]
            self.assertEqual(order, sorted(order), qs)
            self.assertIn(f'href="/bnb/token/{TOK}"', h)                      # rows, search and the owner link stay
            self.assertIn("Simbol ili adresa", h)
            self.assertIn(B.OWNER_LINK, h)

    def test_without_data_the_chips_follow_the_title(self):
        with mock.patch.dict(os.environ, {"BNB_DB": os.path.join(self.tmp.name, "nema.db")}):
            _t, h = B.app_list({}, now=BNOW)
        self.assertIn("Podaci se skupljaju", h)
        self.assertEqual(links(seg(h)), CHIPS)
        self.assertEqual(lit(seg(h)), [("/bnb/tokeni", True)])
        self.assertEqual(len(re.findall(r'<nav class="ms-seg">', h)), 1)
        self.assertLess(h.index('<h1 class="ms-h1">BNB Chain tokeni'), h.index('<nav class="ms-seg">'))
        self.assertLess(h.index('<nav class="ms-seg">'), h.index("Podaci se skupljaju"))
        self.assertNotIn("class=mreza", h)

    def test_single_token_page_has_neither_chips_nor_pill(self):
        for pill in (False, True):
            with mock.patch.object(tokens, "MREZA_PILL", pill):
                for addr in (TOK, "0x" + "ff" * 20):
                    _t, h = B.app_token(addr, {}, now=BNOW)
                    self.assertNotIn("class=mreza", h, (pill, addr))
                    self.assertNotIn('class="ms-seg"', h, (pill, addr))
                    self.assertNotIn("/tokens?t=", h, (pill, addr))

    def test_the_pill_comes_back_with_the_same_constant(self):
        with mock.patch.object(tokens, "MREZA_PILL", True):
            _t, h = B.app_list({}, now=BNOW)
            with mock.patch.dict(os.environ, {"BNB_DB": os.path.join(self.tmp.name, "nema.db")}):
                _t, h0 = B.app_list({}, now=BNOW)
        for x in (h, h0):
            self.assertIn('class="bnb on" aria-current=page', x)
            self.assertEqual(links(seg(x, 0)), CHIPS)
            self.assertLess(x.index("class=mreza"), x.index('<nav class="ms-seg">'))
        self.assertIn('class="bnb on" aria-current=page', B.app_switch("bnb"))   # the helper stays in the module
        self.assertIn("class=mreza", tokens._net_switch())


class AppTokenPage(RS.Base):
    def test_solana_token_page_has_neither_chips_nor_pill(self):
        for pill in (False, True):                                            # whatever the constant says (owner, 8.12.)
            with mock.patch.object(tokens, "MREZA_PILL", pill):
                h = self.app(RS.A)
            self.assertIn("MIDA", h)
            self.assertNotIn("class=mreza", h, pill)
            self.assertNotIn("/tokens?t=", h, pill)
            self.assertNotIn('href="/bnb/tokeni"', h, pill)

    def test_range_mints_of_the_public_filter_from_a_real_range_database(self):
        self.assertEqual(coinseo.u_rasponu_mints(), {RS.A})                   # PENG's range: not a collector token
        self.rebuild([RS.stanje(RS.A, "MIDA", "nema")])                       # a fresh pass, nobody in a range
        self.assertEqual(coinseo.u_rasponu_mints(), set())
        self.rebuild([RS.live(RS.A, "MIDA", 0.01, 0.014, 0.3, izracun_ts=RS.NOW - 7 * RS.H)], pk_ts=RS.NOW - 7 * RS.H)
        self.assertIsNone(coinseo.u_rasponu_mints())                          # stale
        os.remove(self.rdb)
        self.assertIsNone(coinseo.u_rasponu_mints())


# ---------- 8. the switch Tokeni | Novčanici in the row of links -----------------------------------------------------------

def par(row):
    """(the switch, the rest) of a row of links."""
    m = re.search(r"<span class=ms-par>(.*?)</span>", row)
    return (m.group(1), row.replace(m.group(0), "")) if m else ("", row)


class Switch(unittest.TestCase):
    PAIR = [("/tokens", "Tokeni"), ("/wallets", "Novčanici")]

    def test_rows_of_both_views_start_with_the_switch(self):
        for path, side in (("/tokens", "/tokens"), ("/provjera-ruga", "/tokens"), ("/dugorocno", "/tokens"),
                           ("/bnb", "/tokens"), ("/strategije", "/tokens"), ("/wallets", "/wallets"), ("/osobe", "/wallets")):
            row = H.pod_links(path)
            self.assertTrue(row.startswith(f'<nav class=ms-pod aria-label="{H.strana(H.top_of(path))["name"]}"><span class=ms-par>'), path)
            sw, rest = par(row)
            self.assertEqual(links(sw), self.PAIR, path)
            self.assertEqual([h for h, _cur in lit(sw)], [side], path)        # the open view is lit in the switch
            # 15.6 c: on a view's own page one link is lit and it is the open page; on a page under a view two are:
            # the view in the switch (no aria-current) and the open page (aria-current)
            want = [(side, path == side)] + ([] if path == side else [(path, True)])
            self.assertEqual(lit(row), want, path)
            self.assertEqual(row.count('aria-current="page"'), 1, path)
            self.assertEqual([h for h, _n in links(rest)], [h for h in H.POD[side] if H.strana(h)], path)

    def test_rows_under_todays_menu(self):
        self.assertEqual([n for _h, n in links(H.pod_links("/tokens"))],
                         ["Tokeni", "Novčanici", "Provjera ruga", "Dugoročni", "BNB Chain", "Usporedba strategija"])
        for path in ("/wallets", "/osobe"):
            self.assertEqual([n for _h, n in links(H.pod_links(path))], ["Tokeni", "Novčanici", "Osobe iza novčanika"])
        self.assertIn('<a href="/dugorocno" class="r-pri">Dugoročni</a>', H.pod_links("/tokens"))    # role classes as before
        self.assertIn('<a href="/dugorocno" class="on r-pri" aria-current="page">Dugoročni</a>', H.pod_links("/dugorocno"))

    def test_bnb_list_gets_the_row_of_tokeni(self):
        row = H.pod_links("/bnb/tokeni")
        self.assertEqual(H.ISTI.get("/bnb/tokeni"), "/tokens")
        self.assertEqual(links(row), links(H.pod_links("/tokens")))
        self.assertEqual(lit(row), [("/tokens", False)])                      # "Tokeni" lit, and no link is "the page"
        self.assertNotIn("aria-current", row)
        self.assertIn("<main><nav class=ms-pod", H.page("BNB", "<h1>x</h1>", "/bnb/tokeni"))

    def test_other_items_and_detail_pages_are_as_before(self):
        tree = dict(H.stablo())
        for path in ("/kol", "/telegram-kanali", "/trziste", "/market"):
            if H._dva(path):      # a later package may give the item a switch of its own (one more tuple in DVA)
                continue
            row, top = H.pod_links(path), H.top_of(path)
            self.assertNotIn("ms-par", row, path)
            self.assertEqual([h for h, _n in links(row)], [h for h in (top, *tree[top]) if H.strana(h)], path)
            self.assertEqual(lit(row), [(path, True)], path)
        for path in ("/pojmovnik", "/racun", "/vodic", "/postavke", "/token/x", "/wallet/x", "/bnb/token/0x1", "/pregled",
                     "/tokens/jaki", "/novcanici-admin", ""):
            self.assertEqual(H.pod_links(path), "", path)

    def test_switch_under_the_approved_five(self):
        # menu option (a): Novčanici is no menu item and lives under Tokeni; the switch works without a code change,
        # and every page of both views stays in the row (none becomes a third tap)
        both = set(H.POD["/tokens"]) | set(H.POD["/wallets"])
        with mock.patch.object(H, "PET", OPTION_A):
            self.assertEqual(H.top_of("/wallets"), "/tokens")
            for path, side in (("/tokens", "/tokens"), ("/provjera-ruga", "/tokens"), ("/bnb/tokeni", "/tokens"),
                               ("/wallets", "/wallets"), ("/osobe", "/wallets")):
                row = H.pod_links(path)
                sw, rest = par(row)
                self.assertIn('aria-label="Tokeni"', row, path)
                self.assertEqual(links(sw), self.PAIR, path)
                self.assertEqual([h for h, _c in lit(sw)], [side], path)
                hrefs = [h for h, _n in links(rest)]
                self.assertEqual(set(hrefs), both, path)
                self.assertEqual(len(hrefs), len(both), path)                  # each page once
                own = [h for h in H.POD[side]]
                self.assertEqual(hrefs[:len(own)], own, path)                 # the open view's own pages first
            self.assertEqual(lit(H.pod_links("/osobe")), [("/wallets", False), ("/osobe", True)])
            self.assertEqual(lit(H.pod_links("/kol")), [("/kol", True)])
            self.assertNotIn("ms-par", H.pod_links("/vodic"))

    def test_the_pair_table_and_its_style(self):
        self.assertIn(("/tokens", "/wallets"), H.DVA)
        self.assertEqual(H._dva("/tokens"), (("/tokens", "/wallets"), "/tokens"))
        self.assertEqual(H._dva("/osobe"), (("/tokens", "/wallets"), "/wallets"))
        for path in ("/kol", "/racun", "/token/x", "/bnb/tokeni", ""):
            self.assertIsNone(H._dva(path), path)
        self.assertIn(".ms-par{display:inline-flex;", H.BAR_CSS)
        self.assertIn(".ms-pod .ms-par a{border:0;border-radius:0}", H.BAR_CSS)
        self.assertIn(".ms-par{", H.page("x", "<h1>x</h1>", "/tokens"))


# ---------- 9. /wallets ----------------------------------------------------------------------------------------------------

class Wallets(unittest.TestCase):
    LINK = '<p class="ms-hint" style="margin-top:4px"><a href="/bnb#novcanici">BNB Chain novčanici</a></p>'

    def setUp(self):
        import tests.test_novcanici_offline as NO
        self.lp = NO.ListPage("test_hero_rows_and_columns")
        self.lp.setUp()

    def test_default_view_and_all_wallets_link_to_the_bnb_wallets(self):
        for qs in ({}, {"v": "svi"}):
            title, h = self.lp.render(qs)
            self.assertEqual(title, "Novčanici")
            self.assertEqual(h.count(self.LINK), 1, qs)
            # the three views and the way to the table answer as before
            self.assertEqual(links(seg(h)), [("/wallets", "Rani na tokenima koji su kasnije rasli"), ("/wallets?v=svi", "Svi"),
                                             ("/wallets?v=aktivnost", "Aktivnost")], qs)
            self.assertIn('<a href="/wallets?v=tablica">Sve brojke u tablici</a>', h, qs)
        _t, table = self.lp.render({"v": "tablica"})
        self.assertIn("<table", table)
        _t, akt = self.lp.render({"v": "aktivnost"})
        self.assertEqual(lit(seg(akt)), [("/wallets?v=aktivnost", True)])

    def test_the_link_is_a_paragraph_of_its_own_for_every_role(self):
        from ui import admstrip, bnb_stranica
        hint = str(pages._wallets_hint())
        self.assertTrue(hint.endswith(self.LINK))
        self.assertEqual(hint.count("<p "), 3)                                # the user's copy, the admin's copy, the link
        self.assertIn(self.LINK, admstrip.strip(hint))                        # not an admin-only paragraph
        # the two older paragraphs still end with the same two links (their sentence is one segment of the English app)
        self.assertEqual(hint.count('<a href="/wallets?v=tablica">Sve brojke u tablici</a> · <a href="/pojmovnik">Pojmovnik</a></p>'), 2)
        self.assertIn("<h2 id=novcanici>", bnb_stranica.groups_html([], NOW))  # the anchor the link points to
        self.assertIsNone(H._role_cls("/bnb") or None)                         # /bnb opens for every role

    def test_english_walk_of_the_hint_changes_by_one_translated_segment(self):
        missing, out = walk(str(pages._wallets_hint()))
        self.assertEqual(set(missing), MAIN_MISSING["hint"])                  # exactly the segments missing on main
        self.assertIn('<a href="/bnb#novcanici">BNB Chain wallets</a>', out)


# ---------- 10. English ------------------------------------------------------------------------------------------------------

class English(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "bnb.db")
        env = mock.patch.dict(os.environ, {"BNB_DB": self.db})
        env.start()
        self.addCleanup(env.stop)
        build_db(self.db)

    def token_pages(self):
        ages = (5 * 3600, 12 * D, 20 * D, 900 * D)
        dated = [tok(c * 40, c * 3, 30e6 - i * 7e6, created_ts=NOW - a) for i, (c, a) in enumerate(zip("PQRS", ages))]
        dated = zdravi(dated)
        with no_coins():
            return {"raspon": page({"t": "raspon"}, raspon=[rrow(BIG, "BIGG"), rrow(MID, "MIDD", 0.7)]),
                    "raspon, nobody": page({"t": "raspon"}), "raspon, stale": page({"t": "raspon"}, raspon=None),
                    "najveci": page({"t": "najveci"}), "novi": page({"t": "novi"}, d=data(dated)),
                    "skok": page({"t": "skok"}), "default": page(),
                    "najveci, empty": page({"t": "najveci"}, d=data([tok(SMALL, "SMLL", 1e6)])),
                    "novi, empty": page({"t": "novi"}), "skok, empty": page({"t": "skok"}, d=data(TOKS))}

    def test_dictionary_has_the_new_segments_on_one_line(self):
        path = os.path.join(ROOT, "ui", "i18n_en.json")
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        d = json.loads(raw)
        self.assertEqual(raw, json.dumps(d, ensure_ascii=False) + "\n")       # one line, written as the file is written
        self.assertEqual(raw.count("\n"), 1)
        self.assertEqual(len(NEW_KEYS), 10)
        for k, v in NEW_KEYS.items():
            self.assertEqual(d.get(k), v, k)

    def test_every_new_segment_is_cut_from_the_pages_and_translated(self):
        seen = set()
        srcs = list(self.token_pages().values()) + [B.app_list({}, now=BNOW)[1], str(pages._wallets_hint())]
        i18n._load()
        for h in srcs:
            missing, out = walk(h)
            self.assertFalse(set(missing) & set(NEW_KEYS), set(missing) & set(NEW_KEYS))
        # each of the keys is really a segment of these pages: taken out of the dictionary, the walk asks for it
        static = dict(i18n._static)
        with mock.patch.object(i18n, "_static", {k: v for k, v in static.items() if k not in NEW_KEYS}):
            for h in srcs:
                seen |= set(walk(h)[0]) & set(NEW_KEYS)
        # (a paragraph of several sentences is asked for sentence by sentence when it is not there as a whole)
        self.assertEqual({k for k in NEW_KEYS if k not in seen and ". " not in k}, set())

    def test_nothing_is_missing_that_was_not_missing_on_main(self):
        for name, h in self.token_pages().items():
            missing, out = walk(h)
            self.assertLessEqual(set(missing), MAIN_MISSING["tokens"], name)
            self.assertNotIn("<1></1>Solana", missing, name)                  # the pill is off: one segment fewer
            for hr in ("Najveći", ">Novi<", "U rasponu sada"):
                self.assertNotIn(hr, seg(out), name)
            self.assertEqual([n for _h, n in links(seg(out))], ["In a range now", "Biggest", "New", "BNB"], name)
        en = {k: walk(v)[1] for k, v in self.token_pages().items()}
        for s in ("Younger tokens that passed our check. The ones whose trading keeps going come first.", "5 h old", "12 d old"):
            self.assertIn(s, en["novi"], s)
        self.assertIn("The check of new tokens is still running.", en["novi, empty"])
        self.assertIn('<a class="ms-acc" href="/tokens?t=skok">Jumped recently</a>: tokens that jumped sharply in the last '
                      f"{midcaplist.PUMP_LIST_DAYS} days.", en["najveci"])
        self.assertIn("No tracked token is worth $2M or more right now.", en["najveci, empty"])
        self.assertIn("<h2 class=ms-h2><span>Jumped recently</span></h2>", en["skok"])
        for qs in ({}, {"v": "rast"}, {"v": "pumpe"}):
            missing, out = walk(B.app_list(qs, now=BNOW)[1])
            self.assertLessEqual(set(missing), MAIN_MISSING["bnb"], qs)
            self.assertEqual([n for _h, n in links(seg(out))], ["In a range now", "Biggest", "New", "BNB"], qs)
        with mock.patch.dict(os.environ, {"BNB_DB": os.path.join(self.tmp.name, "nema.db")}):
            self.assertLessEqual(set(walk(B.app_list({}, now=BNOW)[1])[0]), MAIN_MISSING["bnb"])
        for path in ("/tokens", "/provjera-ruga", "/wallets", "/osobe", "/bnb/tokeni"):
            missing, out = walk(H.pod_links(path))
            self.assertEqual(set(missing), MAIN_MISSING["pod"], path)
            self.assertEqual([n for _h, n in links(out)][:2], ["Tokens", "Wallets"], path)

    def test_walk_is_offline(self):
        # the helper never reaches a translation service: the queue is replaced and the server's own dictionary is empty
        with mock.patch.object(i18n, "_start_worker", side_effect=AssertionError("no call")), \
                mock.patch.object(i18n, "translate_now", side_effect=AssertionError("no call")):
            walk(page({"t": "najveci"}))


# ---------- 11. the public coin list: the range group behind the owner's switch -----------------------------------------------

class PublicHub(unittest.TestCase):
    IN = "PengMint111"      # the fixture coin that is in a range

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.tmp.name
        old = coins.DB
        coins.DB = os.path.join(d, "public.db")
        self.addCleanup(setattr, coins, "DB", old)
        env = mock.patch.dict(os.environ, {"KOL_DB": os.path.join(d, "kol.db"), "DUGO_DB": os.path.join(d, "dugo.db"),
                                           "RENDER_EXTERNAL_URL": "https://example.com", "RASPON_DB": os.path.join(d, "raspon.db"),
                                           "MIDCAP_DB": os.path.join(d, "midcap.db"), "KVALITETA_DB": os.path.join(d, "kvaliteta.db")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("SPOJI_TOKENI_JAVNO", None)
        public._cache.clear()
        self.addCleanup(public._cache.clear)
        coins.store(coins.pick(LIST), now=int(time.time()))
        self.mints = [r["mint"] for r in coins.shown()]
        self.assertIn(self.IN, self.mints)
        self.assertGreaterEqual(len(self.mints), 2)

    def on(self, value="1"):
        return mock.patch.dict(os.environ, {"SPOJI_TOKENI_JAVNO": value})

    def fresh(self, mints):
        st = mock.patch.object(podaci, "raspon_svjez", return_value=True)
        rows = mock.patch.object(podaci, "u_rasponu", return_value=[{"mint": m} for m in mints])
        return st, rows

    def both(self):
        return {lang: public.coin_list(lang) for lang in ("en", "hr")}

    def group(self, h):
        return re.findall(r'<div class=hzc role=group aria-label="([^"]+)">', h)

    def test_switch_reads_only_the_value_one(self):
        self.assertIs(coinseo.filtri_on(), False)                             # unset: off
        for v in ("", "0", "true", "on", " 1", "yes"):
            with self.on(v):
                self.assertIs(coinseo.filtri_on(), False, v)
        with self.on():
            self.assertIs(coinseo.filtri_on(), True)

    def test_off_nothing_is_added_and_the_range_is_not_read(self):
        off = self.both()
        for lang, h in off.items():
            self.assertNotIn("data-g", h, lang)
            self.assertNotIn("data-a=", h, lang)
            self.assertEqual(self.group(h), ["Market cap", "24 h", "Rug check" if lang == "en" else "Provjera ruga"], lang)
            for word in ("In a range now", "U rasponu sada", '"Range"', '"Raspon"', '"Age"', '"Starost"'):
                self.assertNotIn(word, h, (lang, word))
        with mock.patch.object(coinseo, "u_rasponu_mints", side_effect=AssertionError("read with the switch off")), \
                mock.patch.object(podaci, "raspon_svjez", side_effect=AssertionError("read with the switch off")), \
                mock.patch.object(podaci, "u_rasponu", side_effect=AssertionError("read with the switch off")):
            self.assertEqual(self.both(), off)                                # the same string, byte for byte
        st, rows = self.fresh([self.IN])                                      # a fresh range changes nothing while off
        with st, rows:
            self.assertEqual(self.both(), off)

    def test_on_and_fresh_the_group_and_the_mark_on_exactly_the_range_coins(self):
        off = self.both()
        st, rows = self.fresh([self.IN, "NotOnTheList1111"])
        with self.on(), st, rows:
            on = self.both()
        for lang, h in on.items():
            want = ("Range", "In a range now", "All") if lang == "en" else ("Raspon", "U rasponu sada", "Svi")
            self.assertEqual(self.group(h)[0], want[0], lang)                 # the first group of the bar
            self.assertEqual(self.group(h)[1:], self.group(off[lang]), lang)  # the other three as they were
            self.assertIn(f'<div class=hzc role=group aria-label="{want[0]}"><span>{want[0]}</span>'
                          f"<button type=button data-v='' aria-pressed=true>{want[2]}</button>"
                          f"<button type=button data-v='g:1:' aria-pressed=false>{want[1]}</button></div>", h, lang)
            marked = re.findall(r"<tr data-q=\"([^\"]*)\"[^>]* data-g=1>", h)
            self.assertEqual(len(marked), 1, lang)
            self.assertIn("pengu", marked[0], lang)
            self.assertEqual(h.count(" data-g=1"), 1, lang)
            self.assertNotIn("data-a=", h, lang)
            for word in ('"Age"', '"Starost"'):
                self.assertNotIn(word, h, lang)
            # nothing but the group and the mark differs from the page with the switch off
            bar = re.search(r'<div class=hzc role=group aria-label="' + want[0] + r'">.*?</div>', h).group(0)
            self.assertEqual(h.replace(bar, "").replace(" data-g=1", ""), off[lang], lang)
            self.assertNotIn(self.IN, bar)                                    # no address, no number, no bounds
            self.assertIsNone(re.search(r"\d", re.sub(r"g:1:", "", bar)), lang)
        self.assertIn("if(isNaN(x))return false", public.coin_list("en"))    # hubviz: a row without the mark is out

    def test_on_and_fresh_with_nobody_in_a_range_keeps_the_group(self):
        st, rows = self.fresh([])
        with self.on(), st, rows:
            h = public.coin_list("en")
        self.assertEqual(self.group(h)[0], "Range")
        self.assertNotIn("data-g", h)

    def test_on_and_stale_adds_nothing(self):
        off = self.both()
        with self.on(), mock.patch.object(podaci, "raspon_svjez", return_value=False), \
                mock.patch.object(podaci, "u_rasponu", side_effect=AssertionError("a stale list is not read")):
            self.assertIsNone(coinseo.u_rasponu_mints())
            self.assertEqual(self.both(), off)
        with self.on(), mock.patch.object(podaci, "raspon_svjez", side_effect=RuntimeError("locked")):
            self.assertIsNone(coinseo.u_rasponu_mints())
            self.assertEqual(self.both(), off)
        with self.on():                                                       # no raspon.db at all (this fixture)
            self.assertIsNone(coinseo.u_rasponu_mints())
            self.assertEqual(self.both(), off)

    def test_no_new_address_list_or_sitemap_entry(self):
        from ui import seoindex
        self.assertIsNone(coinseo.match("/solana-meme-coins/in-range"))
        self.assertIsNone(coinseo.match("/hr/solana-meme-coini/u-rasponu"))
        self.assertEqual(sorted(coinseo.LISTS), ["gainers", "new", "trending"])
        self.assertEqual(sorted(coinseo._HUBS), ["/how-to-buy", "/hr/kako-kupiti", "/hr/provjera", "/rug-check"])
        urls, idx = coinseo.urls(), [seoindex.indexable(p) for p in ("/solana-meme-coins", "/hr/solana-meme-coini")]
        head = lambda h: re.findall(r"<title>.*?</title>|<meta name=robots[^>]*>|<link rel=canonical[^>]*>|<link rel=alternate[^>]*>", h)  # noqa: E731
        off = {p: public.route(p) for p in ("/solana-meme-coins", "/hr/solana-meme-coini")}
        public._cache.clear()
        st, rows = self.fresh([self.IN])
        with self.on(), st, rows:
            self.assertEqual(coinseo.urls(), urls)
            self.assertEqual([seoindex.indexable(p) for p in ("/solana-meme-coins", "/hr/solana-meme-coini")], idx)
            for p, (code, raw, _ct) in off.items():
                c2, r2, _ = public.route(p)
                self.assertEqual((code, c2), (200, 200), p)
                self.assertIn(b" data-g=1", r2, p)
                self.assertEqual(head(r2.decode()), head(raw.decode()), p)    # title, robots, canonical, alternates
                self.assertTrue(head(raw.decode()), p)


# ---------- 12. words ------------------------------------------------------------------------------------------------------------

class Words(unittest.TestCase):
    def test_new_app_text_has_no_weight_threshold_or_formula(self):
        ages = (5 * 3600, 12 * D, 20 * D, 900 * D)
        dated = [tok(c * 40, c * 3, 30e6 - i * 7e6, created_ts=NOW - a) for i, (c, a) in enumerate(zip("PQRS", ages))]
        dated = zdravi(dated)
        with no_coins():
            novi, prazno = page({"t": "novi"}, d=data(dated)), page({"t": "novi"})
        naj = page({"t": "najveci"})
        new = [lab for _k, lab in tokens.TABS]
        new += re.findall(r'<p class="mc-lead">(.*?)</p><p class="ms-sub">(.*?)</p>', novi)[0]
        new += re.findall(r"<span>(star [^<]+)</span>", novi)
        new += re.findall(r'<div class="mc-empty">(.*?)</div>', prazno)
        new += [re.sub(r"<[^>]+>", "", re.search(r'<p class="ms-hint"><a class="ms-acc" href="/tokens\?t=skok">.*?</p>', naj).group(0))]
        new += ["BNB Chain novčanici"]
        self.assertEqual(len(new), 4 + 2 + 3 + 1 + 1 + 1)
        for s in new:
            self.assertIsNone(RECIPE.search(s), s)
            self.assertIsNone(INTERNAL.search(s), s)
            self.assertIsNone(re.search(r"(?i)težin|prag|formul|bodov|koeficijent|ponder|%|×|≥|≤|>=|<=", s), s)
            self.assertNotIn("—", s)                                          # no em dash in user-visible text
        # the only number in a new sentence is the window of the jumps list, which the page already printed
        nums = [s for s in new if re.search(r"\d", s) and not s.startswith("star ")]
        self.assertEqual(nums, [next(s for s in new if s.startswith("Tek pokrenuti")), f"Skočili nedavno: tokeni koji su naglo skočili u zadnjih {midcaplist.PUMP_LIST_DAYS} dana."])

    def test_switch_name_is_in_no_page(self):
        st = mock.patch.object(podaci, "raspon_svjez", return_value=True)
        rows = mock.patch.object(podaci, "u_rasponu", return_value=[])
        with mock.patch.dict(os.environ, {"SPOJI_TOKENI_JAVNO": "1"}), st, rows, mock.patch("ui.coins.top", return_value=[]):
            pub = public.coin_list("en") + public.coin_list("hr")
        app = page() + H.pod_links("/tokens") + str(pages._wallets_hint())
        for h in (pub, app):
            for name in ("SPOJI_TOKENI_JAVNO", "MREZA_PILL", "filtri_on", "created_ts"):
                self.assertNotIn(name, h)


if __name__ == "__main__":
    unittest.main()
