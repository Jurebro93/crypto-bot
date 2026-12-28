"""SPOJI-TOKENI (14.12., val 2, revizija prijedlog 7; vlasnik: "Jedna lista s filtrima"): the app's token lists are one list
with views. 28.12. (vlasnik: "strogo filtrirati da ostane top 20 meme coinova"): the list is the 20 of kvaliteta/top20.py.

    * the row of views Top 20 · U rasponu · Skočili on /tokens (ui/html.RED); /bnb/tokeni opens under it with nothing lit
    * /tokens opens on the 20; the range data never decide that, and a failing range reader never takes the page down; no test
      here depends on the range data of the machine (page(raspon=...))
    * the old addresses: ?t=15 and ?t=2 go to the 20, unknown views and ?t=novi to /tokens, "Skočili" keeps its address
    * the English app has every new segment in the static dictionary
    * the public coin list gets the filter group "Range" only behind SPOJI_TOKENI_JAVNO (default off: the same bytes,
      the range is not even read)
    * the network pill on the two app lists is one constant (ui/tokens.MREZA_PILL); a single token page has neither
      the pill nor the chips

Offline: temporary SQLite files, no network."""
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
from tests.test_top20_offline import na_popis  # noqa: E402
from tokenstranice import podaci  # noqa: E402
from ui import bnbmreza as B, coins, coinseo, i18n, midcaplist, pages, public, tokens  # noqa: E402
from ui import html as H  # noqa: E402
from ui import redak as R  # noqa: E402
from veliki import midcap  # noqa: E402

NB = R.NBSP
D = 86400
NOW = 1_765_000_000
CHIPS = [("/tokens?t=najveci", "Top 20"), ("/tokens?t=raspon", "U rasponu"), ("/tokens?t=skok", "Skočili")]
OPTION_A = ("/tokens", "/kol", "/trziste", "/vodic", "/racun")      # the approved five (ui/html.py, comment over PET)
# the public graduation survival link as /tokens prints it on origin/main b5c0169 (hackathon cluster: frozen)
LONGTAIL = ('<p class="ms-hint"><a class="ms-acc" href="/hr/prezivljavanje-nakon-bondanja">Preživljavanje nakon '
            'bondanja</a>: koliko pump.fun, letsbonk i bags tokena živi 1 h, 24 h i 7 dana nakon bondanja.</p>')
# the segments of 28.12., as ui/i18n cuts them from the finished HTML, with their English
NEW_KEYS = {
    "{0} Solana meme coina s najviše stvarnog prometa i vrijednosti.": "The {0} Solana memecoins with the most real trading and value.",
    "Nije savjet za kupnju.": "Not advice to buy.", "Zadnja promjena popisa": "Last change of the list",
    "Samo tokeni s popisa Top {0}.": "Only tokens on the Top {0} list.",
    "Mjesto": "Place", "Promet": "Volume", "Promet na dan": "Volume a day", "promet {0}M $ na dan": "volume {0}M $ a day",
    "Blizu popisa": "Close to the list", "Tko je izašao i zašto": "Who left and why",
    "U zadnjih {0} dana skočio je {1} od {2} tokena koje pratimo.": "{1} of the {2} tokens we follow jumped in the last {0} days.",
}
# segments of the same pages that the static dictionary did NOT have on origin/main b5c0169 (they come from the
# server's own dictionary); measured by walking the pages there. Nothing outside these sets may be missing now.
MAIN_MISSING = {
    "tokens": {"<1></1>Solana",
               "<1/>: prate li tokeni BTC, i kad se događaju skokovi i padovi.",
               "<1/>: koliko pump.fun, letsbonk i bags tokena živi {0} h, {1} h i {2} dana nakon bondanja."},
    "bnb": {"<1></1>Solana"},
    "pod": set(),
}


def tok(mint, sym, mcap, **kw):
    """A token as ui/midcaplist.load20() returns it."""
    t = {"mint": mint, "symbol": sym, "name": sym + " coin", "mcap": mcap, "liq": 400_000, "vol24": 1_900_000, "promet": 2.4 * mcap / 10,
         "promet_dan": NOW // D - 1, "mjesto": None, "oprez": None, "c24": 2.0, "tier": midcaplist.tier(mcap), "pump": None, "fdv_only": False, "created_ts": None}
    t.update(kw)
    return t


def data(toks, pumps=()):
    return {"ok": True, "tokens": [dict(t, mjesto=k) for k, t in enumerate(toks, 1)], "pumps": list(pumps), "updated": NOW - 300, "pumped7": len(pumps),
            "popis": {"KLUPA": {"mint": "KLUPA", "simbol": "BLIZ", "status": "klupa", "mjesto": 21, "kod": None, "od": "2026-12-28"},
                      "VAN": {"mint": "VAN", "simbol": "OTIS", "status": "van", "mjesto": None, "kod": "malo_prometa", "od": "2026-12-28"}},
            "promjena": {"dan": "2026-12-28", "usli": ["BIGG"], "izasli": ["OTIS"]}}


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


def chips(path="/tokens"):
    """The row of views as the page built last gets it (ui/html.page prints it above the body; html.otvori lights a link)."""
    return H.red(path)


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


# ---------- 1. the views ---------------------------------------------------------------------------------------------

class Chips(unittest.TestCase):
    def test_the_views_in_one_row(self):
        # 25.12. (vlasnik: a menu at the top of each item): the views are the row of the page
        self.assertEqual(links(chips()), CHIPS)
        self.assertEqual([h[len("/tokens?t="):] for h, _n in CHIPS], list(tokens.TAB_KEYS))
        for cur, _lab in CHIPS:
            H.otvori(cur)
            self.assertEqual(lit(chips()), [(cur, True)])
        for path in ("/dugorocno", "/bnb", "/bnb/tokeni", "/bnb/token/0x1"):      # 28.12.: they open, and are no view of Tokeni
            self.assertEqual((links(chips(path)), lit(chips(path))), (CHIPS, []), path)

    def test_every_view_prints_the_row_and_no_network_pill(self):
        self.assertIs(tokens.MREZA_PILL, False)
        views = [page({"t": t}) for t in tokens.TAB_KEYS] + [page(), page(d=data([]))]
        for h in views:
            whole = H.page("Tokeni", h, "/tokens")
            self.assertEqual(links(re.search(r'<main><nav class="ms-red".*?</nav>', whole).group(0)), CHIPS)
            self.assertEqual(whole.count("<nav class=\"ms-red"), 1)
            self.assertNotIn('class="ms-seg"', h)                  # one row on the page, not two
            self.assertNotIn("class=mreza", h)
            self.assertNotIn(".mreza{", h)
            # the head: title, the answer sentence, the search field
            order = [h.index(x) for x in ('<h1 class="ms-h1">Tokeni', '<p class="mc-ans">', 'id="tk-f"')]
            self.assertEqual(order, sorted(order))
            for x in ("/dugorocno", "/bnb", "/tokens?t=novi"):
                self.assertNotIn(f'href="{x}', whole)

    def test_the_pill_comes_back_with_one_constant(self):
        with mock.patch.object(tokens, "MREZA_PILL", True):
            h = page()
        self.assertIn('<nav class=mreza aria-label="Mreža"><a href="/tokens" class="sol on" aria-current=page>', h)
        self.assertEqual(links(chips()), CHIPS)                 # in addition to the row
        self.assertLess(h.index("class=mreza"), h.index('<p class="mc-ans">'))   # where it was: right under the title

    def test_survival_link_in_every_view(self):
        # hackathon cluster (frozen): the link to the public survival page keeps its address and text in every view
        self.assertEqual(tokens.LONGTAIL_LINK, LONGTAIL)
        views = [page({"t": t}) for t in tokens.TAB_KEYS] + [page({"t": t}, d=data([])) for t in ("najveci", "skok")]
        views += [page({"t": "raspon"}, raspon=[rrow(BIG, "BIGG")]), page({"t": "raspon"}, raspon=None)]
        for h in views:
            self.assertEqual(h.count(LONGTAIL), 1)
            self.assertIn(tokens.TRZISTE_LINK, h)


# ---------- 2. the default view ----------------------------------------------------------------------------------------

class DefaultView(unittest.TestCase):
    def test_the_20_open_whatever_the_range_says(self):
        want = page({"t": "najveci"})
        for r in ([rrow(MID, "MIDD", 0.1), rrow(BIG, "BIGG", 0.6)], [], None):
            self.assertEqual(page(raspon=r), want)
            self.assertEqual(lit(chips()), [("/tokens?t=najveci", True)])
        self.assertEqual([int(x) for x in re.findall(r'data-mc="(\d+)"', want)], [20_000_000, 5_000_000, 1_000_000])

    def test_the_range_view(self):
        h = page({"t": "raspon"}, raspon=[rrow(MID, "MIDD", 0.1), rrow(BIG, "BIGG", 0.6)])
        self.assertEqual(lit(chips()), [("/tokens?t=raspon", True)])
        self.assertIn('<p class="mc-ans">U rasponu su 2 tokena s popisa Top 20: cijena im se neko vrijeme kreće između iste donje i gornje cijene. '
                      'Prvi su oni najbliže donjoj.</p>', h)                      # the first words of the page: how many, whose, and what a range is
        self.assertIn('<p class="mc-ans">U rasponu je 1 token s popisa Top 20: cijena mu se neko vrijeme kreće između iste donje i gornje cijene.</p>',
                      page({"t": "raspon"}, raspon=[rrow(MID, "MIDD", 0.1)]))
        self.assertIn("Samo tokeni s popisa Top 20.", page({"t": "raspon"}))
        self.assertLess(h.index(f'href="/token/{MID}"'), h.index(f'href="/token/{BIG}"'))

    def test_the_reader_keeps_the_20_and_asks_both_files(self):
        from raspon import citaj, store
        pitano = []

        def sada(limit=None, now=None, path=None):
            pitano.append(path)
            return [rrow("DODATNI" + "4" * 34, "TRUMP", 0.2)] if path else [rrow(SMALL, "SMLL", 0.1), rrow(MID, "MIDD", 0.3), rrow(BIG, "BIGG", -0.1)]
        with mock.patch.object(podaci, "raspon_svjez", return_value=True), mock.patch.object(citaj, "u_rasponu_sada", side_effect=sada):
            got = tokens._raspon_rows({MID, BIG, "DODATNI" + "4" * 34}, NOW)
            self.assertEqual([r["simbol"] for r in got], ["BIGG", "TRUMP", "MIDD"])      # the closest to the low first; SMLL is not on the list
            self.assertEqual(pitano, [None, store.dodatni_path()])
            self.assertEqual(tokens._raspon_rows(set(), NOW), [])
            self.assertIn("Trenutno nijedan praćeni token nije u rasponu.", read({"t": "raspon"}, d=data([])))
        with mock.patch.object(podaci, "raspon_svjez", return_value=False), \
                mock.patch.object(citaj, "u_rasponu_sada", side_effect=AssertionError("a stale list is not read")):
            self.assertIsNone(tokens._raspon_rows({MID}, NOW))
        for target in (podaci, "raspon_svjez"), (citaj, "u_rasponu_sada"):
            with mock.patch.object(podaci, "raspon_svjez", return_value=True), \
                    mock.patch.object(*target, side_effect=RuntimeError("raspon.db is locked")):
                self.assertIn("Podaci o rasponu nisu svježi", read({"t": "raspon"}), target)

    def test_the_other_views_never_read_the_range(self):
        with mock.patch.object(tokens, "_raspon_rows", side_effect=AssertionError("read")):
            for t in ("najveci", "skok", None):
                self.assertIn("Tokeni", tokens.page({"t": t} if t else {}, now=NOW, d=DATA)[1])
            with self.assertRaises(AssertionError):
                tokens.page({"t": "raspon"}, now=NOW, d=DATA)
            tokens.page({"t": "raspon"}, now=NOW, d=DATA, raspon=[])          # the seam: nothing is read


# ---------- 3. "Top 20" ------------------------------------------------------------------------------------------------

class Najveci(unittest.TestCase):
    def test_the_list_and_what_closes_it(self):
        h = page()
        self.assertEqual(re.findall(r'<span class="mc-j">(\d+)</span>', h), ["1", "2", "3"])
        self.assertIn('<p class="mc-ans">3 Solana meme coina s najviše stvarnog prometa i vrijednosti. Nije savjet za kupnju.</p>', h)      # one sentence, then the rows
        rub = h[h.index('<details class="mc-rub">'):h.index("Blizu popisa")]
        self.assertIn('<span>Zadnja promjena popisa</span> <i class="zk-hr" translate=no>28.12.</i><i class="zk-en" translate=no>28 Dec</i>', rub)
        for x in ("Ušao je BIGG, a izašao je OTIS.", "BIGG came in and OTIS left.", *tokens.PRAVILO):
            self.assertIn(f"<p class=zk1>{x}</p>", rub)
        self.assertNotIn("tjedan dana", h[:h.index('class="mc-list"')])
        dan = tokens.datum(time.strftime("%Y-%m-%d", time.gmtime(NOW - D)))
        self.assertIn(f"Promet je uobičajen dan na svim burzama zajedno, po podacima do {dan[0]}", h)
        i = [h.index(x) for x in ('class="mc-list"', "Promet je uobičajen dan", "Blizu popisa", 'href="/token/KLUPA"', "Tko je izašao i zašto", 'href="/token/VAN"',
                                  "Data by CoinGecko API", tokens.TRZISTE_LINK)]
        self.assertEqual(i, sorted(i))
        self.assertEqual(h.count("Data by CoinGecko API"), 1)
        rub = h[h.index("Tko je izašao i zašto"):]
        for x in ("Premalo se trguje.", "Too little trading.", "28.12.", "28 Dec"):
            self.assertIn(x, rub)
        self.assertNotIn("<details class=\"mc-rub\" open", h)                     # closed until it is tapped

    def test_a_list_that_is_not_full_says_what_the_next_ones_wait_for(self):
        self.assertIn("Ovi su blizu popisa. Ulaze ako tako ostane tjedan dana.", page())
        pun = data([tok(f"M{i:02d}", f"S{i}", 9e6) for i in range(20)])
        pun["popis"].update({t["mint"]: {"mint": t["mint"], "simbol": t["symbol"], "status": "u20", "mjesto": t["mjesto"], "kod": None, "od": "2026-12-28"} for t in pun["tokens"]})
        self.assertIn("Ovi su blizu popisa, ali dvadeset ih je ispred njih.", page(d=pun))

    def test_what_the_last_change_says(self):
        from kvaliteta import top20
        r = lambda usli, izasli: tokens.promjena({"dan": "2027-01-05", "usli": usli, "izasli": izasli, "prije": None}, {})      # noqa: E731
        self.assertEqual(r(["A", "B"], ["C", "D", "E", "F"]), ("Ušli su A i B, a izašla su 4 tokena.", "A and B came in and 4 tokens left."))
        self.assertEqual(r([], ["C"]), ("Izašao je C.", "C left."))
        self.assertEqual(r(["A", "B", "C"], []), ("Ušli su A, B i C.", "A, B and C came in."))
        # the day the list began: what became of all the tokens shown until then, with the numbers of the closed lists under it ("izašao je 31 token" stood over a list of 22)
        sve = {x["mint"]: {**x, "od": top20.pocetak()["dan"]} for x in top20.pocetak()["tokeni"]}
        p = top20.promjena(os.path.join(tempfile.gettempdir(), "nema-top20.db"))
        self.assertEqual((p["prije"], len(p["izasli"])), (49, 31))
        self.assertEqual(tokens.promjena(p, sve), ("Od 28.12. pratimo samo 20 tokena, prije ih je bilo 49. Novi su TRUMP i ACT, 9 ih je blizu popisa, a 22 su izašla.",
                                                   "Since 28 Dec we follow only 20 tokens; before there were 49. TRUMP and ACT are new, 9 are close to the list and 22 left."))
        self.assertEqual((len(top20.popis(status=top20.KLUPA, sve=sve)), len(top20.izasli(sve))), (9, 22))
        self.assertEqual(tokens.promjena(p, {})[0], "Od 28.12. pratimo samo 20 tokena, prije ih je bilo 49. Novi su TRUMP i ACT.")

    def test_a_token_that_is_hidden_now_is_named(self):
        d = dict(data(TOKS), skriveno=[{"simbol": "MOO<", "mjesto": 8, "razlog": ("Tokenom se gotovo ne trguje.", "The token barely trades.")}, {"simbol": "TAJNA", "mjesto": 9, "razlog": None}])
        h = page(d=d)
        i = h.index("MOO&lt; (8. mjesto) trenutno ne prikazujemo. Tokenom se gotovo ne trguje.")
        self.assertTrue(h.index('class="mc-list"') < i < h.index('<details class="mc-rub">'))
        self.assertIn("We are not showing MOO&lt; (place 8) right now. The token barely trades.", h)
        self.assertIn("1 token s popisa trenutno ne prikazujemo jer nije prošao provjeru.", h)      # one the health rule refuses is on no list: only counted
        self.assertIn("1 token of the list is not shown right now: it did not pass our check.", h)
        self.assertNotIn("TAJNA", h)
        self.assertNotIn("trenutno ne prikazujemo", page())

    def test_a_warning_stands_on_the_row_in_one_sentence(self):
        o = ("Oprez: 63 % svih tokena drži jedan novčanik. Oni se ne broje.", "Careful: one wallet holds 63% of all tokens. They are not counted.")
        red = tokens.mid_row(dict(TOKS[0], mjesto=1, oprez=o), ocj={"n": 71, "nepotpuno": False, "kratko": ["Drži vrijednost"], "bez": None, "slab": False})
        self.assertIn('lang=hr translate=no>Oprez: 63 % svih tokena drži jedan novčanik.</span>', red)
        self.assertIn('lang=en translate=no>Careful: one wallet holds 63% of all tokens.</span>', red)
        self.assertNotIn("Oni se ne broje", red)
        self.assertNotIn('class="mc-z"', page())

    def test_empty(self):
        h = page(d=data([]))
        self.assertEqual(h.count(tokens.EMPTY), 2)                            # the answer sentence and the empty box
        self.assertNotIn('class="mc-list"', h)


# ---------- 4. the 20 from the databases --------------------------------------------------------------------------------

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
        self.paths = {"midcap": self.mdb, "insajderi": None, "tokenstranice": None, "kol": None, "zapis": j("nema.db"), "dodatni": j("dodatni.db")}
        p = mock.patch.dict(os.environ, KVALITETA_DB=j("kvaliteta.db"))
        p.start()
        self.addCleanup(p.stop)

    def load(self, path=None):
        return midcaplist.load(NOW, dict(self.paths, midcap=path or self.mdb))

    def seed(self):
        from kvaliteta import vrata
        midcap_db(self.mdb, [("BIG", 1, "BIGG", 20e6, 4e5, 1e6, NOW - 400 * D, 1), ("MID", 2, "MIDD", 5e6, 2e5, 5e5, NOW - 3 * D, 1),
                             ("DEAD", 3, "DEAD", 118e6, 3e4, 0, NOW - 90 * D, 1), ("LOW", 4, "LOWW", 1e6, 1e5, 1e5, NOW - D, 1),
                             ("OUT", 5, "OUTT", 30e6, 4e5, 1e6, NOW - 9 * D, 0)], gate=[("DEAD", next(iter(vrata.KODOVI)))])

    def test_the_wide_list_is_what_it_was(self):
        self.seed()
        d = self.load()
        self.assertEqual({t["mint"] for t in d["tokens"]}, {"BIG", "MID", "LOW"})
        self.assertEqual((d["n15"], d["n2"], d["hidden"], d["vrata"]), (1, 1, 1, {"DEAD"}))

    def test_the_20_their_order_and_who_is_missing(self):
        self.seed()
        na_popis(self, ("LOW", "DEAD", "BIG"), klupa=("MID",))
        d = midcaplist.load20(NOW, self.paths)
        self.assertEqual([(t["mint"], t["mjesto"], t["mcap"]) for t in d["tokens"]], [("LOW", 1, 1e6), ("BIG", 3, 20e6)])      # the gate hides DEAD now
        h = tokens.page({}, now=NOW, d=d)[1]
        self.assertEqual(re.findall(r'<a class="mc-r mc-5 mc-20" href="/token/([^"]+)"', h), ["LOW", "BIG"])
        self.assertIn('href="/token/MID"><b translate=no>MID</b><i class="zk-hr" translate=no>21.</i><i class="zk-en" translate=no>21</i>', h)      # no dot in English
        self.assertIn(">2 Solana meme coina", h)                                 # the sentence and the list agree
        self.assertEqual(d["skriveno"], [{"simbol": "DEAD", "mjesto": 2, "razlog": ("Tokenom se gotovo ne trguje.", "The token barely trades.")}])
        self.assertIn("DEAD (2. mjesto) trenutno ne prikazujemo. Tokenom se gotovo ne trguje.", h)
        for m in ("DEAD", "OUT"):
            self.assertNotIn(f"/token/{m}", h)

    def test_a_token_only_the_app_follows_and_one_nobody_read_yet(self):
        self.seed()
        midcap_db(self.paths["dodatni"], [("VELIKI", 1, "TRUMP", 1.1e9, 9e6, 6e7, NOW - 700 * D, 1), ("BIG", 2, "BIGG", 7.0, 7.0, 7.0, NOW, 1)])
        na_popis(self, ("VELIKI", "BIG", "NITKO"))
        from kvaliteta import vrata
        k = vrata.connect()
        k.execute("INSERT INTO klasa VALUES ('NITKO','NITK','Nitko Coin','[\"meme\"]',NULL,1e6,8e6,8e6,1e5,900,?)", (NOW - 3600,))
        k.execute("INSERT INTO klasa VALUES ('VELIKI','TRUMP','OFFICIAL TRUMP','[\"meme\"]',NULL,1e6,8e6,8e6,1e5,900,?)", (NOW - 3600,))
        k.commit()
        k.close()
        with mock.patch.object(vrata, "db_path", lambda: os.environ["KVALITETA_DB"]):
            d = midcaplist.load20(NOW, self.paths)
        self.assertEqual([(t["mint"], t["symbol"], t["name"], t["mcap"], t["liq"], t.get("izvan", False)) for t in d["tokens"]],
                         [("VELIKI", "TRUMP", "OFFICIAL TRUMP", 1.1e9, 9e6, True), ("BIG", "BIGG", None, 20e6, 4e5, False),      # the collector's reading wins
                          ("NITKO", "NITKO", "Nitko Coin", 8e6, None, True)])
        self.assertIn("Bez ocjene", tokens.page({}, now=NOW, d=d)[1])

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
        self.assertEqual(r("/tokens", {"t": "novi"}), "/tokens")              # 28.12.: the view of young tokens is gone
        for qs in ({}, None, {"t": "raspon"}, {"t": "najveci"}, {"t": "skok"}, {"sve": "1"}):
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
    def test_lists_the_pumps_and_lights_its_view(self):
        pumps = [pump(BIG, "BIGG", 2 * D), dict(pump(MID, "MIDD", 5 * D), eid=2)]
        h = page({"t": "skok"}, d=data(TOKS, pumps))
        self.assertEqual(lit(chips()), [("/tokens?t=skok", True)])         # 25.12.: a view of the row again
        self.assertEqual(links(chips()), CHIPS)
        self.assertEqual(re.findall(r'<a class="mc-r mc-5" href="/token/([^"]+)"', h), [BIG, MID])
        self.assertIn("U zadnjih 7 dana skočila su 2 od 3 tokena koje pratimo.", h)
        self.assertIn(f"+140{NB}% za 2 h", h)
        self.assertIn("prije skoka kupile 3 skupine novčanika", h)
        head = "<h2 class=ms-h2><span>Skočili nedavno</span></h2>"
        self.assertLess(h.index(head), h.index("Token · skok · skupine"))
        h0 = page({"t": "skok"}, d=data(TOKS))                                # the view with nothing in it says so
        self.assertIn(f"U zadnjih {midcaplist.PUMP_LIST_DAYS} dana nijedan praćeni token nije skočio.", h0)
        self.assertIn("U zadnjih 7 dana nijedan od 3 tokena koje pratimo nije skočio.", h0)
        h0 = page({"t": "skok"}, d=dict(data(TOKS), updated=NOW - 2 * D))     # an old reading cannot say who did not jump
        self.assertNotIn("nije skočio", h0)

    def test_links_of_pregled_resolve_to_served_views(self):
        with open(os.path.join(ROOT, "ui", "pocetna.py"), encoding="utf-8") as f:
            src = f.read()
        views = set(re.findall(r'"/tokens\?t=(\w+)', src)) | set(re.findall(r'href="?/tokens\?t=(\w+)', src))
        self.assertEqual(views, {"skok", "raspon"})
        for t in views:
            self.assertIn(t, tokens.TAB_KEYS)
            self.assertIsNone(tokens.redirect_for("/tokens", {"t": t}), t)
        self.assertIsNone(tokens.redirect_for("/tokens", {}))                 # the plain link


# ---------- 7. the BNB list opens under the row of Tokeni (28.12.: no longer a view of it) ---------------------------------

class BnbList(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "bnb.db")
        env = mock.patch.dict(os.environ, {"BNB_DB": self.db})
        env.start()
        self.addCleanup(env.stop)
        build_db(self.db)

    def test_the_row_with_nothing_lit_and_its_three_views_kept(self):
        for qs, cur in (({}, "/bnb/tokeni"), ({"v": "rast"}, "/bnb/tokeni?v=rast"), ({"v": "pumpe"}, "/bnb/tokeni?v=pumpe")):
            title, h = B.app_list(qs, now=BNOW)
            self.assertEqual(title, "BNB Chain tokeni")
            self.assertEqual(links(chips("/bnb/tokeni")), CHIPS)
            self.assertEqual(lit(chips("/bnb/tokeni")), [])
            self.assertEqual(links(seg(h)), [("/bnb/tokeni", "Po mcapu"), ("/bnb/tokeni?v=rast", "Rast 24 h"),
                                                ("/bnb/tokeni?v=pumpe", "S pumpama")])
            self.assertEqual(lit(seg(h)), [(cur, True)])
            self.assertEqual(h.count('class="ms-seg"'), 1)
            self.assertNotIn("class=mreza", h)
            self.assertNotIn(".mreza{", h)
            order = [h.index(x) for x in ('<h1 class="ms-h1">BNB Chain tokeni', '<p class="mc-ans">', "Osvježeno", seg(h),
                                          'id="tk-f"', 'class="mc-head"')]
            self.assertEqual(order, sorted(order), qs)
            self.assertIn(f'href="/bnb/token/{TOK}"', h)                      # rows, search and the owner link stay
            self.assertIn("Simbol ili adresa", h)
            self.assertIn(B.OWNER_LINK, h)

    def test_without_data_the_row_stays(self):
        with mock.patch.dict(os.environ, {"BNB_DB": os.path.join(self.tmp.name, "nema.db")}):
            _t, h = B.app_list({}, now=BNOW)
        self.assertIn("Podaci se skupljaju", h)
        whole = H.page("BNB", h, "/bnb/tokeni")
        self.assertEqual(lit(chips("/bnb/tokeni")), [])
        order = [whole.index(x) for x in ('<nav class="ms-red mir"', '<h1 class="ms-h1">BNB Chain tokeni', "Podaci se skupljaju")]
        self.assertEqual(order, sorted(order))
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


# ---------- 8. the row of Tokeni and of Novčanici ------------------------------------------------------------------------------

class Row(unittest.TestCase):
    """25.12. (vlasnik: "I cannot get from one important part to another"): until then this row held the switch Tokeni |
    Novčanici and the pages under the item. The two items are in the bottom bar and in the overview on every screen, so the
    row holds the item's own views; the pages under Tokeni are one tap behind "Još" (the overview at that group)."""

    def test_pages_behind_more_light_it_and_all_of_them_are_there(self):
        # 25.12. (review): Provjera ruga stands in the second group (seen without scrolling); 28.12.: the group is one, "Još" opens it
        behind = H.JOS
        self.assertLessEqual(set(H.POD["/tokens"]), set(behind))                # no page under Tokeni lost its way
        self.assertLessEqual(set(behind), {h for _g, ls in H.PREGLED_SVEGA for h, _n in ls})
        for path in (*behind, "/tokens"):
            row = H.red(path)
            self.assertEqual(links(row), CHIPS, path)
            self.assertIn('aria-label="Tokeni"', row)
            on = f"data-sve={H.JOS_ID} aria-haspopup=dialog class=on>Još<" in row
            self.assertEqual(on, path in behind, path)
            self.assertLessEqual(len(lit(row)) + on, 1, path)                   # at most one is lit
        self.assertIn(f"<section id={H.JOS_ID} tabindex=-1><h3>Tokeni koje pratimo</h3>", H.sve_html())
        self.assertEqual(H.sve_html().count(f"id={H.JOS_ID}"), 1)

    def test_people_are_a_view_of_wallets(self):
        self.assertEqual(lit(H.red("/osobe")), [("/osobe", True)])
        self.assertEqual(lit(H.red("/osobe/abc")), [])                          # one person: a detail page
        self.assertIn('class="ms-red mir"', H.red("/osobe/abc"))

    def test_pages_without_a_row(self):
        for path in ("/pojmovnik", "/racun", "/vodic", "/postavke", "/pregled", "/novcanici-admin", "/trazi", ""):
            self.assertEqual(H.red(path), "", path)

    def test_the_row_does_not_depend_on_the_five_items(self):
        # menu option (a): Novčanici is no menu item and lives under Tokeni; its pages keep their own row
        with mock.patch.object(H, "PET", OPTION_A):
            self.assertEqual(H.top_of("/wallets"), "/tokens")
            self.assertEqual([h for h, _n in links(H.red("/wallets"))], [h for h, _n in H.RED["/wallets"]])


# ---------- 9. /wallets ----------------------------------------------------------------------------------------------------

class Wallets(unittest.TestCase):
    def setUp(self):
        import tests.test_novcanici_offline as NO
        self.lp = NO.ListPage("test_hero_rows_and_columns")
        self.lp.setUp()

    def test_default_view_and_all_wallets(self):
        for qs in ({}, {"v": "svi"}):
            title, h = self.lp.render(qs)
            self.assertEqual(title, "Novčanici")
            self.assertNotIn('href="/bnb', h, qs)                              # 28.12.: no way to the BNB pages
            # the three views and the way to the table answer as before
            # (25.12.: in the row under the top bar, with the people behind the wallets as the fourth view)
            self.assertEqual(links(chips("/wallets")), [("/wallets", "Rani kupci"), ("/wallets?v=svi", "Svi"),
                                                        ("/wallets?v=aktivnost", "Aktivnost"), ("/osobe", "Osobe")], qs)
            self.assertEqual(lit(chips("/wallets")), [("/wallets?v=svi" if qs else "/wallets", True)])
            self.assertNotIn('class="ms-seg"', h)
            self.assertIn('<a href="/wallets?v=tablica">Sve brojke u tablici</a>', h, qs)
        _t, table = self.lp.render({"v": "tablica"})
        self.assertIn("<table", table)
        self.assertEqual(lit(chips("/wallets")), [("/wallets?v=svi", True)])   # the table of all wallets
        self.lp.render({"v": "aktivnost"})
        self.assertEqual(lit(chips("/wallets")), [("/wallets?v=aktivnost", True)])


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
        return {"raspon": page({"t": "raspon"}, raspon=[rrow(BIG, "BIGG"), rrow(MID, "MIDD", 0.7)]),
                "raspon, nobody": page({"t": "raspon"}), "raspon, stale": page({"t": "raspon"}, raspon=None),
                "najveci": page({"t": "najveci"}), "skok": page({"t": "skok"}), "default": page(),
                "najveci, empty": page(d=data([])), "skok, empty": page({"t": "skok"}, d=data(TOKS))}

    def test_dictionary_has_the_new_segments_on_one_line(self):
        path = os.path.join(ROOT, "ui", "i18n_en.json")
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        d = json.loads(raw)
        self.assertEqual(raw, json.dumps(d, ensure_ascii=False) + "\n")       # one line, written as the file is written
        self.assertEqual(raw.count("\n"), 1)
        for k, v in NEW_KEYS.items():
            self.assertEqual(d.get(k), v, k)

    def test_every_new_segment_is_cut_from_the_pages_and_translated(self):
        seen = set()
        srcs = [*self.token_pages().values(), chips()]   # 25.12.: the names of the views are in the row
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
        missing, out = walk(chips())
        self.assertEqual((missing, [n for _h, n in links(out)]), ([], ["Top 20", "In range", "Jumped"]))
        self.assertIn(">More<svg", out)
        en = {k: walk(v)[1] for k, v in self.token_pages().items()}
        for s in ("The 3 Solana memecoins with the most real trading and value. Not advice to buy.", "Last change of the list", "volume $4.8M a day", ">Place</button>",
                  "Close to the list", "Who left and why"):
            self.assertIn(s, i18n.figures(en["najveci"]), s)
        self.assertIn("1 of the 3 tokens we follow jumped in the last 7 days.", en["skok"])
        self.assertIn("None of the 3 tokens we follow jumped in the last 7 days.", en["skok, empty"])
        self.assertIn("<h2 class=ms-h2><span>Jumped recently</span></h2>", en["skok"])
        for qs in ({}, {"v": "rast"}, {"v": "pumpe"}):
            missing, out = walk(B.app_list(qs, now=BNOW)[1])
            self.assertLessEqual(set(missing), MAIN_MISSING["bnb"], qs)
        with mock.patch.dict(os.environ, {"BNB_DB": os.path.join(self.tmp.name, "nema.db")}):
            self.assertLessEqual(set(walk(B.app_list({}, now=BNOW)[1])[0]), MAIN_MISSING["bnb"])
        for path in ("/tokens", "/provjera-ruga", "/wallets", "/osobe"):
            missing, out = walk(H.red(path))
            self.assertEqual(set(missing), MAIN_MISSING["pod"], path)
            self.assertIn([n for _h, n in links(out)][:2], (["Top 20", "In range"], ["Early buyers", "All"]), path)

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
        from kvaliteta import top20
        txt = lambda h: re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script).*?</\\1>", "", h))   # noqa: E731
        naj = page()
        new = [lab for _h, lab in H.RED["/tokens"]] + [txt(naj[naj.index('<p class="mc-ans">'):naj.index('id="tk-f"')]), txt(naj[naj.index('class="mc-pod"') + 15:naj.index("Data by")])]
        new += [x for r in top20.RAZLOG.values() for x in r]
        for s in new:
            self.assertIsNone(RECIPE.search(s), s)
            self.assertIsNone(INTERNAL.search(s), s)
            self.assertIsNone(re.search(r"(?i)težin|prag|formul|bodov|koeficijent|ponder|%|×|≥|≤|>=|<=", s), s)
            self.assertNotIn("—", s)                                          # no em dash in user-visible text

    def test_switch_name_is_in_no_page(self):
        st = mock.patch.object(podaci, "raspon_svjez", return_value=True)
        rows = mock.patch.object(podaci, "u_rasponu", return_value=[])
        with mock.patch.dict(os.environ, {"SPOJI_TOKENI_JAVNO": "1"}), st, rows:
            pub = public.coin_list("en") + public.coin_list("hr")
        app = page() + H.red("/tokens") + str(pages._wallets_hint())
        for h in (pub, app):
            for name in ("SPOJI_TOKENI_JAVNO", "MREZA_PILL", "filtri_on", "created_ts"):
                self.assertNotIn(name, h)


if __name__ == "__main__":
    unittest.main()
