"""25.12. (vlasnik: "da u svakom trenutku mogu doći do najvažnijih informacija"): the overview behind the button "Izbornik"
(ui/html.PREGLED_SVEGA), the views of /trziste (ui/trziste.VIEWS) and one language per reader (run_ui). Offline."""
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from league import roles  # noqa: E402
from makrosit import collect, dodaci, tumac  # noqa: E402
from makrosit import top30 as T3  # noqa: E402
from ui import html as H, i18n, kol, likvidacije, makro_odb, makro_signali, makrosit, trziste, trzisteapp as A  # noqa: E402
from tests import prekidaci, test_spoji_trziste_offline as TS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = re.compile(r'<li(?: class=([\w-]+))?><a href="([^"]+)">([^<]+)</a></li>')


def en_dict():
    with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
        return json.load(f)


class Pregled(unittest.TestCase):
    def test_every_page_has_the_button_and_one_list(self):
        for path in ("/tokens", "/token/abc", "/wallet/abc", "/kol/ime", "/racun", "/pregled", "/nema"):
            p = H.page("x", "<h1>x</h1>", path)
            self.assertEqual(p.count("<button type=button class=izb data-sve"), 1, path)
            self.assertEqual(p.count("<dialog class=sve id=sve"), 1, path)
            self.assertLess(p.index("class=izb"), p.index("</header>"), path)
        self.assertEqual(p.count(H.sve_html()), 1)                     # the same list on every screen

    def test_groups_and_links(self):
        self.assertEqual([g for g, _l in H.PREGLED_SVEGA],
                         ["Tržište", "Tokeni koje pratimo", "Influenceri", "Novčanici"])
        hrefs = [h for _g, ls in H.PREGLED_SVEGA for h, _n in ls]
        self.assertEqual(len(hrefs), len(set(hrefs)))
        for g, ls in H.PREGLED_SVEGA:
            self.assertTrue(3 <= len(ls) <= (9 if g == "Tržište" else 6), g)      # 28.12.: the forecast, the dates of the projects and the liquidations came to Tržište
        self.assertIn(("/provjera-ruga", "Provjera ruga"), H.PREGLED_SVEGA[1][1])      # on a phone without scrolling (review)
        # what the owner asked for by name, one tap away
        self.assertIn(("/projekti", "30 projekata"), H.PREGLED_SVEGA[0][1])
        self.assertIn(("/projekti#datumi", "Datumi projekata"), H.PREGLED_SVEGA[0][1])
        from ui import search
        self.assertEqual([[p["href"] for p in search.pages(q)][:1] for q in ("prognoza", "datumi", "unlock", "meme tržište")],
                         [["/trziste?v=prognoza"], ["/projekti#datumi"], ["/projekti#datumi"], ["/market"]])
        for h in ("/trziste", "/trziste?v=top30", "/projekti", "/trziste?v=prognoza", "/trziste?v=makro", "/trziste?v=vijesti", "/market", "/kol#pozivi", "/provjera-ruga"):
            self.assertIn(h, hrefs)
        # 28.12. (vlasnik: only the best 20 memecoins): the lists of small tokens are gone from every menu; the pages open by their address
        self.assertEqual(H.PREGLED_SVEGA[1][1][0], ("/tokens?t=najveci", "Top 20"))
        for h in ("/tokens?t=novi", "/dugorocno", "/bnb/tokeni", "/bnb"):
            self.assertNotIn(f'href="{h}', H.page("x", "<h1>x</h1>", "/tokens"))
            self.assertEqual(H.top_of(h.partition("?")[0]), "/tokens")

    def test_roles(self):
        found = LINK.findall(H.sve_html())
        self.assertEqual(len(found), sum(len(ls) for _g, ls in H.PREGLED_SVEGA))
        own = {p["href"] for p in H.VLASNIK} | set(H.SAMO_VLASNIK)
        for cls, href, _name in found:
            path = re.split(r"[?#]", href)[0]
            self.assertIn(roles.PAGES.get(path), (None, "prijatelj"), href)         # nothing of an admin or the owner
            self.assertNotIn(path, own)
            self.assertEqual(cls == "r-pri", roles.PAGES.get(path) == "prijatelj", href)
            for role in ("osnovni", "prijatelj") if not cls else ("prijatelj",):    # every link opens for whoever sees it
                self.assertIsNone(roles.deny_get(path, role), (href, role))
        for _g, ls in H.PREGLED_SVEGA:                                                # every group holds 3 for the basic role
            self.assertGreaterEqual(sum(not c for c, h, n in found if h in dict(ls)), 3, _g)

    def test_every_word_has_its_english(self):
        d = en_dict()
        words = [g for g, _l in H.PREGLED_SVEGA] + [n for _g, ls in H.PREGLED_SVEGA for _h, n in ls] + ["Izbornik", "Zatvori"]
        for w in words:
            self.assertIn(re.sub(r"\d+", "{0}", w), d, w)
        tok = i18n.LANG.set("en")
        try:
            i18n._static = None
            with mock.patch.object(i18n, "_queue") as q:
                out = i18n.translate("<html lang=hr><body>" + H.sve_html() + "</body></html>")
            q.assert_not_called()
        finally:
            i18n.LANG.reset(tok)
            i18n._static = None
        self.assertIn(">30 largest coins</a>", out)

    def test_nothing_in_it_can_go_stale_or_load(self):
        s = H.sve_html()
        self.assertLess(len(s), 3500)
        for bad in ("<script", "src=", "fetch", "data-ts"):
            self.assertNotIn(bad, s)
        self.assertNotIn("'", H.SVE_JS)                                 # ui/i18n.js reads single-quoted strings as words
        self.assertIn("showModal", H.SVE_JS)
        for x in ('"/tokens"&&!l.search?"?t=najveci"', 'p.indexOf("/projekti/")===0', 'pr?"true":"page"'):      # 28.12.: /tokens is its first view, a project belongs to the list
            self.assertIn(x, H.SVE_JS)

    def test_a_link_works_while_kol_is_open(self):
        """The overview's /kol#makro and /kol#pozivi change only the fragment there: the page's script must follow it."""
        js = kol.KL_JS
        self.assertIn("const idi=()=>{hod();", js)
        self.assertIn("addEventListener('hashchange',idi)", js)
        self.assertIn("a.href===location.href)setTimeout(idi)", js)       # a second tap on the open view: no change to hear
        self.assertEqual(js.count("location.hash.slice(1)"), 1)          # one place reads it, at load and on a change
        self.assertTrue(js.rstrip().endswith("hod()})()</script>"))


class Red(unittest.TestCase):
    """The row of views on top of every page of an item (ui/html.red)."""

    def test_every_row_is_short_and_every_link_opens(self):
        d = en_dict()
        self.assertEqual(set(H.RED), set(H.PET) - {"/racun"})            # Račun is itself a list
        for top, links in H.RED.items():
            row = H.red(top)
            self.assertLessEqual(len(links) + ("<button" in row), 7 if top == "/trziste" else 6, top)   # 27.12.: seven still fit a phone
            for href, name in links:
                self.assertIn(re.sub(r"\d+", "{0}", name), d, name)
                path = re.split(r"[?#]", href)[0]
                self.assertIsNone(roles.PAGES.get(path), href)            # opens for every role; the analysis: VIEW_ROLE
                self.assertEqual("r-pri" in re.search(rf'<a href="{re.escape(href)}" class="([^"]*)"', row).group(1),
                                 href == "/trziste?v=analiza", href)
        self.assertEqual([h for h, _n in H.RED["/trziste"] if "?v=" in h],
                         [f"/trziste?v={v}" for v in ("prognoza", "top30", *(("prihodi",) if H.PRIHODI else ()), "makro", "vijesti", "analiza")])
        self.assertEqual([h for h, _n in H.RED["/trziste"]][:2], ["/trziste", "/projekti"])
        self.assertEqual({v for v in trziste.VIEWS if v}, {h.partition("?v=")[2] for h, _n in H.RED["/trziste"] if "?v=" in h})
        self.assertIn("Povratak na vrh i izbornik", d)

    def test_the_open_view_is_lit_once(self):
        import run_ui
        lit = lambda html: re.findall(r'<(?:a href="([^"]+)" class="on[^"]*" aria-current="page"|button [^>]*class=on)>',  # noqa: E731
                                      re.search(r'<nav class="ms-red.*?</nav>', html).group(0))
        for qs, want in (({}, "/trziste"), ({"v": "top30"}, "/trziste?v=top30"), ({"v": "vijesti"}, "/trziste?v=vijesti"),
                         ({"d": "30"}, "/trziste?v=analiza"), ({"v": "nema"}, "/trziste")):
            with mock.patch.object(trziste, "_part", return_value="x"), mock.patch.object(trziste, "blok", return_value="x"):
                self.assertEqual(lit(run_ui.build("/trziste", qs)[1].decode()), [want], qs)
        # a page of another item built next in the same thread never takes over the last one's view
        for path, want in (("/osobe", "/osobe"), ("/projekti", "/projekti")):
            self.assertEqual(lit(H.red(path)), [want], path)
        self.assertEqual(lit(H.red("/provjera-ruga")), [""])              # "Još"

    def test_one_sticky_row_and_the_arrow(self):
        """The section chips give way where the row stands; the arrow up and the paging of the tables stay."""
        for path in ("/tokens", "/trziste", "/kol", "/wallets", "/market", "/token/abc", "/kol/ime", "/wallet/abc", "/kol-makro/ime"):
            p = H.page("x", "<h1>x</h1>", path)
            self.assertEqual(p.count('<nav class="ms-red'), 1, path)
            self.assertNotIn("id=secnav", p, path)
            self.assertIn('id=totop aria-label="Povratak na vrh i izbornik"', p, path)
            self.assertIn("id=pglab", p, path)
        for path in ("/pregled", "/racun", "/novo"):
            p = H.page("x", "<h1>x</h1>", path)
            self.assertNotIn('<nav class="ms-red', p, path)
            self.assertIn("<nav class=secnav id=secnav", p, path)
        for path in ("/token/abc", "/kol/ime", "/wallet/abc", "/osobe/1", "/bnb/token/0x1", "/kol-makro/ime", "/market"):      # 28.12.: /market is no view of the row
            row = H.red(path)
            self.assertIn('class="ms-red mir"', row, path)                 # the content keeps the screen
            self.assertNotIn("aria-current", row, path)
            self.assertNotIn(' class="on', row, path)
        row = H.red("/projekti/hype")                                      # 28.12.: the page of a project lights the list it belongs to, as its parent, not as itself
        self.assertIn('class="ms-red mir"', row)
        self.assertEqual(re.findall(r'<a href="([^"]+)" class="on" aria-current="(\w+)"', row), [("/projekti", "true")])

    def test_the_way_back_to_racun(self):
        from ui import racun
        body = racun.page({})[1]
        listed = {h for h in re.findall(r'href="(/[^"#?]*)"', body) if h in dict.fromkeys(H.POD["/racun"] + ("/vodic", "/pojmovnik"))}
        self.assertIn("/postavke", listed)
        for path in (*listed, "/pojmovnik", "/usage", "/stanje", "/pravi-trade"):
            self.assertEqual(H.page("x", "<h1>x</h1>", path).count("<a class=ms-nat "), 1, path)
        for path in ("/racun", "/pregled", "/tokens", "/osobe", "/token/abc", "/trazi", "/outputs/x", "/stanje/x"):
            self.assertNotIn("<a class=ms-nat ", H.page("x", "<h1>x</h1>", path), path)
        self.assertIn("Natrag na Račun", en_dict())

    def test_more_opens_the_overview_at_its_group(self):
        self.assertIn('getElementById(b.getAttribute("data-sve"))', H.SVE_JS)
        self.assertIn(f"<section id={H.JOS_ID} tabindex=-1>", H.sve_html())
        self.assertEqual(H.JOS, ("/provjera-ruga", "/ocjena-kvalitete", "/strategije"))
        grupa = re.search(rf"<section id={H.JOS_ID} .*?</section>", H.sve_html()).group(0)
        for h in H.JOS:
            self.assertIn(f'href="{h}"', grupa)


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)\b.*?</\1>", " ", html))).strip()


ANCHORS = [a for _k, a, _f in A.REDOVI]


class Pogledi(TS.MakroData):
    """The views of /trziste on the makro fixture of the public page's own tests."""

    def data(self):
        d = self.makro()
        return {"M": d["en"][0], "en": d["en"][1:], "hr": d["hr"][1:]}

    def test_makro_is_a_list_of_answers(self):
        d = self.data()
        html = A.makro(d)
        for lang in ("hr", "en"):
            part = html.split(f'<div class="ms ms-app-{lang}"', 1)[1].split('<div class="ms ms-app-en"' if lang == "hr" else "<style>\n.kmh", 1)[0]
            self.assertEqual(re.findall(r"<(?:details|div) class=mk-z id=([\w-]+)>", part), ANCHORS, lang)
            self.assertNotIn("<details class=mk-z open", part)                       # every row closed
            for a in ANCHORS:
                self.assertEqual(part.count(f" id={a}>") + part.count(f" id={a} "), 1, (lang, a))   # the block's own id is gone
            self.assertEqual(part.count("<details"), part.count("</details>"))
            self.assertEqual(part.count("<div") + 1, part.count("</div>"))            # balanced (its opening tag was cut here)
            self.assertNotIn("<h2", part)                                            # the row is the heading
            # an answer comes from the block under it: the first sentence of the group's first card
            cs = d[lang][0]
            for key, card in (("lev", "funding"), ("kitovi", "kitovi"), ("tradfi", "dxy")):
                self.assertTrue(cs[card]["line"].replace("\u00a0", " ").startswith(self.answer(part, dict((k, a) for k, a, _f in A.REDOVI)[key])), (lang, key))
            self.assertIn(f"<b>{d[lang][1]['label']}</b>", part)
            self.assertIn(f"href={makrosit.PAGE[lang]}#g-edu", part)                 # the one link to the public page, on purpose
        # a part without data says so and does not open
        d["M"]["signali"] = None
        html = A.makro(d)
        self.assertIn("<div class=mk-z id=g-znak><b>Znakovi na grafu</b><small>Podaci se još skupljaju.</small></div>", html)

    @staticmethod
    def answer(part, anchor):
        m = re.search(rf"<details class=mk-z id={anchor}><summary><b>[^<]*</b><small>(.*?)</small></summary>", part)
        return m.group(1).replace("\u00a0", " ").replace("&#x27;", "'")

    def test_a_reader_gets_one_copy_of_every_block(self):
        import run_ui
        page = H.page("Makro situacija", A.makro(self.data()), "/trziste").encode()
        for lang, other in (("hr", "en"), ("en", "hr")):
            code, raw = run_ui._dio(200, page, None, False, lang)
            out = raw.decode()
            self.assertIn(f'<div class="ms ms-app-{lang}"', out)
            self.assertNotIn(f'ms-app-{other}"', out)
            self.assertTrue(out.endswith("</body></html>"))                          # balanced: nothing after it is lost
            self.assertLess(len(raw), .8 * len(page))
            for a in ANCHORS:
                self.assertEqual(out.count(f" id={a}>"), 1, a)

    def test_makro_without_a_database(self):
        for d in ({}, {"M": {"no_db": True, "now": 1}, "en": ({}, None), "hr": ({}, None)}):
            with mock.patch.object(likvidacije, "podaci_za", return_value=None):         # its own database, tested on its own
                html = A.makro(d)
            self.assertEqual(html.count("Podaci se još skupljaju."), len(ANCHORS))
            self.assertNotIn("<details class=mk-z", html)

    def test_one_bad_part_leaves_the_rest(self):
        with mock.patch.object(makro_signali, "tilt", side_effect=RuntimeError("x")), mock.patch("builtins.print") as log:
            html = A.makro(self.data())
        self.assertEqual(log.call_count, 2)                                          # once per language
        self.assertIn("<details class=mk-z id=kitovi>", html)

    def test_answers_of_the_measured_parts(self):
        """Who pushes the price and the bounce: the row and the block read the same function."""
        kb = {"ts": 1, "since": 1, "ex": {"binance": (3e6, 2e6), "okx": (3e6, 1e6)}}
        for ex, want in (((3e6, 1e6), "više naloga za kupnju Solane"), ((1e6, 3e6), "više naloga za prodaju Solane"), ((1, 1), "Ni kupci ni prodavači")):
            self.assertIn(want, A._gura("hr", {"now": 2, "knjige": {**kb, "ex": {"binance": ex, "okx": ex}}}, {})[0])
        self.assertEqual(A._last("Prva rečenica s 2,5 mil. $ i još. Zadnja, 3 %."), "Zadnja, 3 %.")
        with mock.patch.object(makro_odb, "_all", return_value=(["b"], [], 14)):
            self.assertEqual(A._odb("hr", {}, {})[0], "Iz ovih brojki dno se ne može pouzdano pogoditi.")

    def test_links_of_the_notifications_have_their_row(self):
        from ui import centar
        from upozorenja import izvori
        with open(izvori.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertEqual((izvori.MAKRO, centar.MAKRO), ("/trziste?v=makro",) * 2)
        self.assertEqual(sorted(re.findall(r'MAKRO \+ "#([\w-]+)"', src)), ["g-kor", "g-odb", "kitovi"])
        self.assertNotIn("/macro-situation", src)
        for a in ("kitovi", "g-kor", "g-odb"):
            self.assertIn(a, ANCHORS)
            self.assertEqual(centar._veza(f"/macro-situation#{a}"), f"/trziste?v=makro#{a}")   # rows saved before 25.12.
        for h in ("/kol#pozivi", "/token/abc", "/macro-situation-x", "/trziste?v=makro#kitovi"):
            self.assertEqual(centar._veza(h), h)
        self.assertIn("hashchange", A.JS)
        self.assertNotIn("'", A.JS)

    def test_every_view_reads_only_its_own_data(self):
        import urllib.request
        boom = AssertionError("not this view's data")
        self.collect()
        with mock.patch.object(collect, "DB", self.db), mock.patch.object(urllib.request, "urlopen", side_effect=boom), \
                mock.patch("builtins.print") as log:
            with mock.patch.object(tumac, "load", side_effect=boom), mock.patch.object(makrosit, "market_data", side_effect=boom), \
                    mock.patch.object(trziste, "_load", side_effect=boom):
                for v in ("top30", *(("prihodi",) if H.PRIHODI else ()), "vijesti"):
                    self.assertNotIn("class=empty", trziste.page({"v": v}, now=TS.TM.NOW)[1], v)
            with mock.patch.object(makrosit, "market_data", side_effect=boom), mock.patch.object(makrosit, "survival_data", side_effect=boom), \
                    mock.patch.object(trziste, "_load", side_effect=boom):
                self.assertIn("mk-z", trziste.page({"v": "makro"})[1])
            with mock.patch.object(tumac, "load", side_effect=boom):
                self.assertIn("tz-ans" if trziste._load(1)[2] else "Još nema izračuna", trziste.page({"v": "analiza"})[1])
        self.assertEqual(log.call_args_list, [])

    def test_top30(self):
        prekidaci.staro(self)                          # its rows are the older table's; the new one: test_top30cg_offline
        out = A.top30(1)
        for s in ("Popis 30 najvećih valuta još se skuplja.", "The list of the 30 largest coins is still being collected.", 'href="/tokens?t=najveci"'):
            self.assertIn(s, out)
        from tests import test_top30_offline as T
        rows = T.Page.state(None, [0.1] * 12)
        with mock.patch.object(collect, "ro", return_value=mock.Mock()), mock.patch.object(T3, "stored", return_value=rows):
            title, page = trziste.page({"v": "top30"}, now=T.NOW)
        self.assertEqual(title, "30 najvećih valuta")
        self.assertNotIn("<h2", page)                                                # the page's h1 is the heading
        self.assertEqual(page.count("<details class=t3d>"), 2 * 13)
        self.assertIn("Prikaži ostalih 3", page)
        self.assertNotIn("još se skuplja", page)

    def test_sada(self):
        out = trziste._sada(TS.TM.NOW)
        self.assertIn('href="/trziste?v=makro"><b>Zašto se tržište kreće</b>', out)
        self.assertIn('href="/trziste?v=makro"><b>Why the market moves</b>', out)
        self.assertTrue(out.endswith(trziste.NA_ANALIZU))


if __name__ == "__main__":
    unittest.main()
