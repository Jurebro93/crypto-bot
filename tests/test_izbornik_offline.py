"""Paket IZBORNIK (revizija 8.12.2026., prijedlog 7, korak 1; vlasnik: "Odobravam sve prijedloge").

The app has one menu of five items (ui/html.PET; option b: Tokeni, Influenceri, Novčanici, Tržište, Račun), the same
on the laptop and in the phone bar; Pregled is the logo. Checked here, offline:
  * five items for every role, each one a page the role may open; the switch to option (a) is the one line PET;
  * every page of the menu is at most two taps away for every role that may open it;
  * /racun: the account rows for a user, the admins' part only in an admin's copy, the owner's rows only in the
    owner's; no placeholder for things that are not built; /vodic: the glossary with a search box, the method and
    the blog;
  * the page list every cached page carries has no admin or owner page; the rest comes per request and by role;
  * the retired pages answer 303 after login (the exact address, GET only), an admin's ?arhiva=1 still opens the old
    view, /paper/izlaz (POST) and /api/paper are not touched, a signed-out visitor gets the login page as before;
  * every new string has its English entry in ui/i18n_en.json, so nothing is queued for a paid translation;
  * the public menu (ui/sitenav): five groups (+ Hackathon first while it is on), at most 20 links in the phone menu and 15 in the footer, the judges'
    page the first link, and every address of the sitemap within two clicks of the home page.
No network: the server runs on temporary databases."""
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import parse_qsl, urlsplit
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402  (wires the page modules like the server does)
from league import roles  # noqa: E402
from trade import settings  # noqa: E402
from ui import admstrip, hackathon, i18n, maknuto, racun, sitenav, umirovljeno, vodic  # noqa: E402
from ui import html as H  # noqa: E402

ROLES = ("osnovni", "prijatelj", "admin")
B = ("/tokens", "/kol", "/wallets", "/trziste", "/racun")
A = ("/tokens", "/kol", "/trziste", "/vodic", "/racun")
# the brief's list: where each retired or renamed address sends a signed-in visitor
MOVED = {"/vise": "/racun", "/mapa": "/vodic", "/radar": "/tokens", "/paper": "/pregled", "/kol-test": "/kol",
         "/learn": "/vodic", "/korelacije": "/trziste?d=90#trziste-tokeni", "/izlazi": "/pregled",
         "/izlazi/izvori": "/pregled"}
OWNER_PAGES = [p["href"] for p in H.VLASNIK] + list(H.SAMO_VLASNIK)
ADMIN_PAGES = [p["href"] for s, items in H.SECTIONS if s in H.ADMIN for p in items if p["href"] not in H.SAMO_VLASNIK]


def seen(html, role, owner=False):
    """What a role sees of a piece of a cached page: the server cuts adm-only for non-admins and own-only for everyone
    but the owner (ui/admstrip), the stylesheet hides r-pri / r-adm / r-osn by the role class on <html>."""
    if role != "admin":
        html = admstrip.strip(html)
    if not owner:
        html = admstrip.strip(html, "own-only")
    for cls in {"osnovni": ("r-pri", "r-adm"), "prijatelj": ("r-adm", "r-osn"), "admin": ("r-osn",)}[role]:
        html = admstrip.strip(html, cls)
    return html


def items(html):
    """[(href, text)] of the links in a piece of HTML, icons and inner tags dropped."""
    return [(h, re.sub(r"<svg.*?</svg>|<[^>]+>", "", inner, flags=re.S).strip())
            for h, inner in re.findall(r'<a href="?([^" >]+)"?[^>]*>(.*?)</a>', html, flags=re.S)]


def side_items(path="/pregled"):
    side = H.side_menu(path, path)
    i = side.index("<div class=sec-c>")
    return side[i:side.index("</div>", i)]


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


def esc_name(t):
    """A glossary term's name as its card prints it."""
    return ">" + H.esc(t["name"]) + "<"


def t_missing(s):
    i18n._load()
    tok = i18n.LANG.set("en")
    missing = []
    try:
        with mock.patch.object(i18n, "_auto", {}), \
                mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
            i18n.t(s)
    finally:
        i18n.LANG.reset(tok)
    return missing


# ---------- the app menu ------------------------------------------------------------------------------------------

class Menu(unittest.TestCase):
    def test_five_items_for_every_role(self):
        self.assertEqual(H.PET, B)
        self.assertEqual([h for h, _i, _t in H.BOTTOM], list(B))
        for role in ROLES:
            market = "/market" if role == "osnovni" else "/trziste"   # the basic role's Tržište is Launchpadi
            bar = items(seen(H.bottom_bar("/pregled"), role))
            self.assertEqual(bar, [("/tokens", "Tokeni"), ("/kol", "Influenceri"), ("/wallets", "Novčanici"),
                                   (market, "Tržište"), ("/racun", "Račun")], role)
            side = items(seen(side_items(), role))
            # the laptop menu: the same five in the order of the home page's names, Račun last
            self.assertEqual(side, [("/kol", "Influenceri"), ("/wallets", "Novčanici"), ("/tokens", "Tokeni"),
                                    (market, "Tržište"), ("/racun", "Račun")], role)
            for href, _name in bar:
                self.assertIsNone(roles.deny_get(href, role), (role, href))   # no item leads to a refused page
        # what hides the links by role (the cookie cb_r puts the class on <html>)
        self.assertIn(".r-osn{display:none!important}", H.BAR_CSS)
        self.assertIn("html.r-osnovni .side a.r-osn,html.r-osnovni .bbar a.r-osn{display:flex!important}", H.BAR_CSS)
        self.assertIn("html.r-osnovni .r-pri,html.r-osnovni .r-adm,html.r-prijatelj .r-adm{display:none!important}",
                      H.ADMIN_CSS)

    def test_nothing_else_in_the_menu_and_pregled_is_the_logo(self):
        out = H.page("x", "<h1>x</h1>", "/tokens")
        header = out[out.index("<header"):out.index("</header>")]
        self.assertIn('<a class=brand href="/pregled" title="Pregled">', header)
        side = H.side_menu("/pregled", "/pregled")
        self.assertIn('<a class=brand href="/pregled">', side)
        rest = [h for h in hrefs(side) if h not in dict(items(side_items()))]
        self.assertEqual(rest, ["/pregled", H._home_link(), "/odjava", "/jezik"])   # the logo, the site, sign out, HR/EN
        for gone in ("/vise", "/mapa", "/postavke", "/provjera-ruga", "/pravi-trade"):
            self.assertNotIn(f'href="{gone}"', side + H.bottom_bar("/pregled"), gone)
        self.assertIsNone(H.top_of("/pregled"))                        # Pregled lights no item
        self.assertNotIn(' class="on', H.bottom_bar("/pregled"))

    def test_a_page_lights_the_item_it_lives_under(self):
        for path, top in (("/tokens", "/tokens"), ("/token/abc", "/tokens"), ("/provjera-ruga", "/tokens"),
                          ("/bnb", "/tokens"), ("/kol", "/kol"), ("/telegram-kanali", "/kol"), ("/wallets", "/wallets"),
                          ("/osobe", "/wallets"), ("/trziste", "/trziste"), ("/market", "/trziste"),
                          ("/racun", "/racun"), ("/vodic", "/racun"), ("/pojmovnik", "/racun"), ("/postavke", "/racun"),
                          ("/novo", "/racun"), ("/pravi-trade", "/racun"), ("/vise/sustav", "/racun"),
                          ("/usage", "/racun"), ("/kol-insajderi", "/racun")):
            self.assertEqual(H.top_of(path), top, path)
            self.assertIn(f'<a href="{top}" class="on', H.bottom_bar(path), path)
            self.assertEqual(H.bottom_bar(path).count('class="on') - (1 if top == "/trziste" else 0), 1, path)

    def test_the_switch_to_option_a_is_one_line(self):
        with open(os.path.join(ROOT, "ui", "html.py"), encoding="utf-8") as f:
            src = f.read()
        line = 'PET = ("/tokens", "/kol", "/wallets", "/trziste", "/racun")'
        self.assertEqual(src.count("\nPET = ("), 1)
        self.assertIn("\n" + line + "\n", src)
        mod = types.ModuleType("ui.html_opcija_a")
        mod.__file__ = os.path.join(ROOT, "ui", "html.py")
        exec(compile(src.replace(line, f"PET = {A!r}"), mod.__file__, "exec"), mod.__dict__)   # the one-line change
        self.assertEqual([t for _h, _i, t in mod.BOTTOM], ["Tokeni", "Influenceri", "Tržište", "Vodič", "Račun"])
        self.assertIn("/wallets", dict(mod.stablo())["/tokens"])      # Novčanici: a link under Tokeni
        self.assertNotIn("/vodic", dict(mod.stablo())["/racun"])      # Vodič: an item, no longer a row on Račun
        pages = lambda m: sorted(p["href"] for _s, its in m.SECTIONS for p in its)  # noqa: E731
        self.assertEqual(pages(mod), pages(H))                         # no page is lost or added by the switch
        for path in ("/pregled", "/wallets", "/vodic"):
            self.assertEqual(len(re.findall(r"<a href=", mod.bottom_bar(path))), 6)   # five + the basic role's Tržište
        self.assertEqual(mod.top_of("/wallets"), "/tokens")
        self.assertEqual(mod.top_of("/pojmovnik"), "/vodic")

    def test_every_page_is_at_most_two_taps_away_for_every_role(self):
        acc = racun.page({})[1]
        for role, owner in (("osnovni", False), ("prijatelj", False), ("admin", False), ("admin", True)):
            menu = [h for h, _n in items(seen(side_items(), role))]
            self.assertEqual(len(menu), 5)
            second = {h for top in menu for h, _n in items(seen(H.pod_links(top), role, owner))}
            second |= {h for h, _n in items(seen(acc, role, owner))} if "/racun" in menu else set()
            for sec, its in H.SECTIONS:
                if sec in H.ADMIN and role != "admin":                 # the admins' groups: not shown to other roles
                    continue
                for p in its:
                    href = p["href"]
                    if roles.deny_get(href, role) is not None or (href in H.SAMO_VLASNIK and not owner):
                        continue
                    if href == "/pregled":                             # the logo
                        continue
                    if href == "/pojmovnik":                           # kept as a deep link; the glossary is on Vodič
                        self.assertIn("/vodic", second)
                        self.assertIn('href="/pojmovnik"', vodic.page({})[1])
                        continue
                    self.assertTrue(href in menu or href in second, (role, owner, href))
            if owner:
                for href in OWNER_PAGES:
                    self.assertIn(href, second, href)

    def test_rug_check_and_launchpads_keep_their_names_one_tap_from_pregled(self):
        # 14.12. (val 2, spoji-tokeni): the row of Tokeni starts with the switch Tokeni | Novčanici, then its pages
        self.assertEqual(items(H.pod_links("/tokens"))[:3], [("/tokens", "Tokeni"), ("/wallets", "Novčanici"),
                                                             ("/provjera-ruga", "Provjera ruga")])
        self.assertEqual(items(H.pod_links("/trziste")), [("/trziste", "Tržište"), ("/market", "Launchpadi")])
        self.assertEqual(items(H.pod_links("/market")), items(H.pod_links("/trziste")))   # the same row on both pages
        self.assertIn('<a href="/market" class="on" aria-current="page">Launchpadi</a>', H.pod_links("/market"))
        four = items(H.cetiri_links())                                 # the row of four on Pregled stays
        self.assertEqual(four, [("/kol", "Influenceri"), ("/wallets", "Novčanici"), ("/provjera-ruga", "Provjera ruga"),
                                ("/market", "Launchpadi")])
        # the row sits in every page's shell, right under the top bar, and only on the item's own pages
        out = H.page("x", "<h1>x</h1>", "/provjera-ruga")
        self.assertIn("<main><nav class=ms-pod", out)
        for path in ("/pregled", "/token/abc", "/racun", "/vodic", "/postavke"):
            self.assertEqual(H.pod_links(path), "", path)
        # a link the basic role may not open is hidden for it, and nothing in a row is refused to the role that sees it
        for role in ROLES:
            for top in B[:4]:
                for href, _n in items(seen(H.pod_links(top), role)):
                    if href != top or role != "osnovni":               # the basic role reaches Tržište's row from /market
                        self.assertIsNone(roles.deny_get(href, role), (role, href))

    def test_no_stale_five_days_in_the_menu(self):
        text = " ".join(p["desc"] + " " + p["name"] for _s, its in H.SECTIONS for p in its)
        for s in (text, racun.page({})[1], racun.sustav_page({})[1], vodic.page({})[1], H.side_menu("/kol", "/kol"),
                  "".join(H.pod_links(h) for h in B), H._pages_json(),
                  json.dumps(H.pages_extra("admin", owner=True), ensure_ascii=False)):
            self.assertNotIn("5 dana", s)


# ---------- Račun and Vodič ---------------------------------------------------------------------------------------

class RacunVodic(unittest.TestCase):
    def test_racun_for_a_user(self):
        title, body = racun.page({})
        self.assertEqual(title, "Račun")
        self.assertEqual(run_ui.route("/racun", {})[0], "Račun")
        mine = seen(body, "osnovni")
        rows = items(mine[:mine.index("ms-note")])
        self.assertEqual([h for h, _n in rows], ["/vodic", "/postavke", "/novo", "/hr/cijene", "/pricing", "/odjava"])
        self.assertEqual(rows[0][1], "Vodičpojmovnik, metoda, blog")        # Vodič: the first row, with what it holds
        self.assertIn("Pretplata", mine)
        self.assertIn('<a href="/hr/cijene" class=l-hr>', mine)            # the plans page in the page's language
        self.assertIn('<a href="/pricing" class=l-en>', mine)
        self.assertIn("html[lang=en] a.l-hr,html:not([lang=en]) a.l-en{display:none!important}", H.BAR_CSS)
        friend = [h for h, _n in items(seen(body, "prijatelj"))]
        self.assertIn("/nas-token", friend)                                 # the friend role's extra row
        self.assertNotIn("/nas-token", [h for h, _n in rows])
        for role in ("osnovni", "prijatelj"):
            for href, _n in items(seen(body, role)):
                if href.startswith("/") and href not in ("/hr/cijene", "/pricing", "/odjava", "/dobrodosli"):
                    self.assertIsNone(roles.deny_get(href, role), (role, href))

    def test_owner_and_admin_entries_only_under_racun_and_only_in_their_copy(self):
        body = racun.page({})[1]
        self.assertEqual(set(OWNER_PAGES), {"/stanje", "/kol-insajderi", "/pump-tokeni", "/tocnost", "/prijave",
                                            "/api-kljucevi", "/novcanici-admin", "/tjedni-pregled"})
        for need in ("/pravi-trade", "/izvjestaj", "/usage", "/korisnici", "/criteria"):
            self.assertIn(need, ADMIN_PAGES)
        for role in ("osnovni", "prijatelj"):                              # a user's and a friend's copy: none of them
            got = seen(body, role)
            for href in ADMIN_PAGES + OWNER_PAGES:
                self.assertNotIn(f'href="{href}"', got, (role, href))
            self.assertNotIn("Vlasnik", got)
            self.assertNotIn("Sustav", got)
        admin = seen(body, "admin")                                        # an admin who is not the owner
        for href in ADMIN_PAGES:
            self.assertIn(f'href="{href}"', admin, href)
        for href in OWNER_PAGES:
            self.assertNotIn(f'href="{href}"', admin, href)
        self.assertNotIn("Vlasnik", admin)
        owner = seen(body, "admin", owner=True)
        for href in ADMIN_PAGES + OWNER_PAGES:
            self.assertEqual(owner.count(f'href="{href}"'), 1, href)
        # the owner's rows are inside the admins' part AND carry own-only themselves
        part = body[body.index("<div class=adm-only>"):]
        for href in OWNER_PAGES:
            nav = part[part.rindex("<nav", 0, part.index(f'href="{href}"')):part.index(f'href="{href}"')]
            self.assertIn("own-only", nav, href)
        # nowhere else: the menu, the phone bar, the rows under the items, Vodič, the page list of the search box
        everywhere = (H.side_menu("/racun", "/racun") + H.bottom_bar("/racun") + "".join(H.pod_links(h) for h in B)
                      + vodic.page({})[1] + H._pages_json())
        for href in ADMIN_PAGES + OWNER_PAGES:
            self.assertNotIn(f'"{href}"', everywhere, href)
        # /vise/sustav stays a page (the admins' list), all of it for admins only
        title, sub = racun.sustav_page({})
        self.assertEqual((title, run_ui.route("/vise/sustav", {})[0]), ("Sustav", "Sustav"))
        self.assertNotIn("/usage", seen(sub, "prijatelj"))
        self.assertIn('href="/racun"', sub)

    def test_nothing_is_announced_that_is_not_built(self):
        for body in (racun.page({})[1], vodic.page({})[1][:4000]):
            low = body.lower()
            for word in ("praćeni tokeni", "praceni tokeni", "upozorenj", "uskoro", "u izradi", "watchlist", "alert"):
                self.assertNotIn(word, low, word)

    def test_vodic_has_the_glossary_with_a_search_box_the_method_and_the_blog(self):
        title, body = vodic.page({})
        self.assertEqual(title, "Vodič")
        self.assertEqual(run_ui.route("/vodic", {})[0], "Vodič")
        head = body[:body.index("id=vdlist")]
        self.assertEqual([h for h, _n in items(head) if not h.startswith("/pojmovnik#")],
                         ["/hr/metodologija", "/methodology", "/hr/blog", "/blog", "/pojmovnik"])
        self.assertIn("<input id=vdq type=search", head)
        self.assertIn('aria-label="Traži pojam"', head)
        cards = re.findall(r'<article class="gl-term( adm-only)?(?: own-only)?" data-c="[a-z]+" data-s="([^"]*)" hidden>',
                           body)
        self.assertGreater(len(cards), 300)
        self.assertEqual(len(cards), run_ui.route("/pojmovnik", {})[1].count('<article class="gl-term'))   # every term
        user = admstrip.strip(body)                                        # admin-only terms leave a user's copy
        self.assertEqual(user.count('<article class="gl-term'), len([c for c in cards if not c[0]]))
        self.assertLess(user.count('<article class="gl-term'), len(cards))
        self.assertNotIn("adm-only", user)
        # the filter runs in the browser: no request per key, the whole list is in the page
        self.assertIn("getElementById('vdq')", body)
        self.assertNotIn("fetch(", vodic.JS)
        # every card links its full entry on /pojmovnik, which stays a page
        self.assertRegex(body, r'<a class=gl-a href="/pojmovnik#[^"]+" aria-label="Poveznica">#</a>')
        self.assertEqual(run_ui.route("/pojmovnik", {})[0], "Pojmovnik")

    def test_vodic_lists_no_admin_or_owner_page_to_the_roles_below(self):
        from ui import glossary
        body = vodic.page({})[1]
        pages = [t for t in glossary.all_terms() if t["cat"] == "stranice" and t.get("href")]
        admin = [t for t in pages if t["href"] in ADMIN_PAGES]
        owner = [t for t in pages if t["href"] in OWNER_PAGES]
        # /pravi-trade is the case the roles table does not cover: the page answers every role (with a notice for a
        # non-owner), so only its place in the admins' menu group says that its entry is not a user's to read
        self.assertIn("/pravi-trade", [t["href"] for t in admin])
        self.assertIsNone(roles.deny_get("/pravi-trade", "osnovni"))
        self.assertIn("/novcanici-admin", [t["href"] for t in owner])
        self.assertEqual(len(admin) + len(owner), len([t for t in pages if t["section"] in H.ADMIN]))
        key = 'href="/pojmovnik#%s"'
        for role in ("osnovni", "prijatelj"):
            got = seen(body, role)
            for t in admin + owner:
                self.assertNotIn(key % t["k"], got, (role, t["href"]))
                self.assertNotIn(esc_name(t), got, (role, t["href"]))
            for t in pages:                                                # what is left for the role: pages of its menu
                if key % t["k"] in got:
                    self.assertNotIn(t["section"], H.ADMIN, (role, t["href"]))
                    self.assertIsNone(roles.deny_get(t["href"], "osnovni"), (role, t["href"]))
        marko = seen(body, "admin")                                        # an admin who is not the owner
        for t in admin:
            self.assertEqual(marko.count(key % t["k"]), 1, t["href"])
        for t in owner:
            self.assertNotIn(key % t["k"], marko, t["href"])
            self.assertNotIn(esc_name(t), marko, t["href"])
        jure = seen(body, "admin", owner=True)
        for t in admin + owner:
            self.assertEqual(jure.count(key % t["k"]), 1, t["href"])
        self.assertEqual(jure.count('<article class="gl-term'), body.count('<article class="gl-term'))
        # the whole glossary and the ⓘ pop-up follow the same rule (ui/glossarypage._admin_only): "#" on a card and
        # "Cijeli pojmovnik" lead there, so an entry cut from Vodič must not wait one tap further
        from ui import glossarypage
        whole = run_ui.route("/pojmovnik", {})[1]
        for t in admin + owner:
            self.assertTrue(glossarypage._admin_only(t), t["href"])
            self.assertEqual(whole.count(f'id="{t["k"]}"'), 1, t["href"])
            for role in ("osnovni", "prijatelj"):
                self.assertNotIn(f'id="{t["k"]}"', seen(whole, role), (role, t["href"]))
                self.assertNotIn(esc_name(t), seen(whole, role), (role, t["href"]))
            popup = glossarypage.fragment(t["k"], full=False)
            self.assertNotIn(H.esc(t["name"]), popup, t["href"])
            self.assertNotIn(H.esc(t["short"]), popup, t["href"])
            self.assertIn(H.esc(t["name"]), glossarypage.fragment(t["k"], full=True), t["href"])
        for t in pages:                                                    # nothing more is hidden than before
            if t["section"] not in H.ADMIN:
                self.assertEqual(glossarypage._admin_only(t), roles.deny_get(t["href"], "osnovni") is not None, t["href"])

    def test_vodic_counts_a_category_from_the_cards_in_the_readers_copy(self):
        from ui import glossary
        body = vodic.page({})[1]
        chips = re.findall(r'<a href="/pojmovnik#k-([a-z]+)" data-c="([a-z]+)"( class=adm-only)?>[^<]+'
                           r'<span class=mut>(\d+)</span></a>', body)
        self.assertEqual([c[0] for c in chips], [c[1] for c in chips])
        self.assertEqual([c[0] for c in chips], [k for k, _n, _d in glossary.CATS
                                                 if any(t["cat"] == k for t in glossary.all_terms())])
        per = {}
        for k in re.findall(r'<article class="gl-term[^"]*" data-c="([a-z]+)"', body):
            per[k] = per.get(k, 0) + 1
        self.assertEqual({k: int(n) for k, _c, _a, n in chips}, per)        # the number in the page: every term
        # a user's copy holds fewer cards than that number in at least one category, so the page counts them itself
        user = seen(body, "osnovni")
        mine = {}
        for k in re.findall(r'<article class="gl-term[^"]*" data-c="([a-z]+)"', user):
            mine[k] = mine.get(k, 0) + 1
        self.assertLess(mine["stranice"], per["stranice"])
        self.assertIn("cats.querySelectorAll('a[data-c]').forEach(a=>{const k=arts.filter(x=>x.dataset.c===a.dataset.c)"
                      ".length;\n a.querySelector('span').textContent=k;a.hidden=!k});", vodic.JS)
        self.assertLess(vodic.JS.index("a.querySelector('span').textContent=k"), vodic.JS.index("const run="))


# ---------- the page list of the search box -----------------------------------------------------------------------

class PageList(unittest.TestCase):
    def test_the_list_every_page_carries_has_no_admin_or_owner_page(self):
        raw = H._pages_json()
        hrefs = [p["href"] for p in json.loads(raw.replace("<\\/", "</"))]
        for href in ADMIN_PAGES + OWNER_PAGES:
            self.assertNotIn(href, hrefs, href)
        for href in ("/pregled", "/tokens", "/kol", "/wallets", "/trziste", "/market", "/provjera-ruga", "/racun", "/vodic"):
            self.assertIn(href, hrefs, href)
        for sec in H.ADMIN:
            self.assertNotIn(sec, {p["sec"] for p in json.loads(raw.replace("<\\/", "</"))})
        shell = H.page("x", "<h1>x</h1>", "/tokens")
        for href in ADMIN_PAGES + OWNER_PAGES:
            self.assertNotIn(f'"{href}"', shell, href)                     # nothing of them in any page's HTML

    def test_the_rest_comes_by_role(self):
        self.assertEqual(H.pages_extra(), [])
        self.assertEqual(H.pages_extra("osnovni"), [])
        self.assertEqual(H.pages_extra("prijatelj"), [])
        self.assertEqual(H.pages_extra("prijatelj", owner=True), [])       # the owner flag alone opens nothing
        admin = [p["href"] for p in H.pages_extra("admin")]
        self.assertEqual(sorted(admin), sorted(ADMIN_PAGES))
        owner = [p["href"] for p in H.pages_extra("admin", owner=True)]
        self.assertEqual(sorted(owner), sorted(ADMIN_PAGES + OWNER_PAGES))
        for p in H.pages_extra("admin", owner=True):
            self.assertEqual(sorted(p), ["desc", "href", "icon", "kw", "name", "sec"])
        # the browser asks for it only with the admin cookie, and a failed answer leaves the base list
        self.assertIn("if(/(^|; )cb_adm=1/.test(document.cookie))fetch('/api/izbornik')", H.NAV_JS)


    def test_the_search_page_lists_no_admin_or_owner_page(self):
        # /trazi and /api/trazi cache one answer per query and give it to every role
        from ui import search
        with mock.patch.dict(search._CACHE, clear=True):
            for sec, items in H.SECTIONS:
                if sec not in H.ADMIN:
                    continue
                for p in items:
                    found = [x["href"] for x in search.pages(p["name"])]
                    self.assertNotIn(p["href"], found, p["name"])
            self.assertIn("/tokens", [x["href"] for x in search.pages("tokeni")])

# ---------- over HTTP: redirects, archive, role copies ------------------------------------------------------------

class Http(unittest.TestCase):
    """Ana: basic user, Ivan: friend, Marko: admin who is not the owner, Jure: admin and owner."""

    @classmethod
    def setUpClass(cls):
        from kol import store as kstore
        from league import store as lstore
        cls.kstore, cls.lstore = kstore, lstore
        cls.old_env = dict(os.environ)
        cls.tmp = tempfile.mkdtemp()
        cls.old_db = (settings.DB, lstore.DB, kstore.DB)
        settings.DB, lstore.DB = os.path.join(cls.tmp, "trade.db"), os.path.join(cls.tmp, "league.db")
        kstore.DB = os.path.join(cls.tmp, "kol.db")   # not a stub table another test module left behind
        os.environ.update(DATA_DIR=cls.tmp, UI_USERS="Ana,Ivan,Marko,Jure", UI_PASS_ANA="anapw", UI_PASS_IVAN="ivanpw",
                          UI_PASS_MARKO="markopw", UI_PASS_JURE="jurepw", TRADE_OWNER="Jure", UI_ADMINS="Jure,Marko",
                          UI_SNAP_DIR=os.path.join(cls.tmp, "snap"), KOL_DB=os.path.join(cls.tmp, "kol.db"))
        roles.reset_cache()
        importlib.reload(run_ui)
        roles.set_role("Ivan", "prijatelj", "Jure")
        cls.srv = run_ui.ThreadingHTTPServer(("127.0.0.1", 0), run_ui.Handler)
        cls.srv.verbose = False
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.who = {n: cls.login(n, pw) for n, pw in (("Ana", "anapw"), ("Ivan", "ivanpw"), ("Marko", "markopw"),
                                                     ("Jure", "jurepw"))}

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        settings.DB, cls.lstore.DB, cls.kstore.DB = cls.old_db
        os.environ.clear()
        os.environ.update(cls.old_env)
        roles.reset_cache()
        importlib.reload(run_ui)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @staticmethod
    def _open(req):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            return urllib.request.build_opener(NoRedirect).open(req, timeout=60)
        except urllib.error.HTTPError as e:
            return e

    @classmethod
    def login(cls, name, pw):
        body = urllib.parse.urlencode({"name": name, "pw": pw, "next": "/"}).encode()
        r = cls._open(urllib.request.Request(cls.base + "/prijava", data=body, headers={"Origin": cls.base}))
        return r.headers["Set-Cookie"].split(";")[0]

    def get(self, path, name=None, method="GET", data=None):
        hdr = {"Cookie": self.who[name]} if name else {}
        if data is not None:
            hdr["Origin"] = self.base
        r = self._open(urllib.request.Request(self.base + path, headers=hdr, method=method, data=data))
        return r.code, r.headers.get("Location"), r.read().decode("utf-8", "replace"), r.headers.get("Content-Type", "")

    def test_roles_of_the_four_accounts(self):
        self.assertEqual([roles.role(n) for n in ("Ana", "Ivan", "Marko", "Jure")],
                         ["osnovni", "prijatelj", "admin", "admin"])
        self.assertEqual([run_ui._owner(n) for n in ("Marko", "Jure")], [False, True])

    def test_each_retired_address_answers_303_for_every_signed_in_role(self):
        self.assertEqual(maknuto.MENU, {"/vise": "/racun", "/mapa": "/vodic"})
        self.assertEqual(dict(umirovljeno.GET), {k: v for k, v in MOVED.items() if k not in maknuto.MENU})
        for path, to in MOVED.items():
            for name in self.who:
                code, loc, body, _ct = self.get(path, name)
                self.assertEqual((code, loc, body), (303, to, ""), (path, name))
                self.assertEqual(self.get(path + "?x=1", name)[:2], (303, to), (path, name))   # a query changes nothing
        for path, to in MOVED.items():                                  # the target is a page that exists
            u = urlsplit(to)
            self.assertIsNotNone(run_ui.route(u.path, dict(parse_qsl(u.query))), to)

    def test_korelacije_leads_to_the_opened_analysis_block(self):
        # 21.12. (val 2): /trziste opens with the state card and keeps the analysis in a closed block; the retired
        # /korelacije (linked as "Korelacije" from /kol/analize) must not end on the top of the page with it closed
        from ui import tokens, trziste
        to = umirovljeno.GET["/korelacije"]
        u = urlsplit(to)
        self.assertEqual((u.path, u.fragment), ("/trziste", trziste.ANCHOR))
        self.assertIn(f'href="{to}"', tokens.TRZISTE_LINK)              # the same address as under the token list
        self.assertIn(f'id="{trziste.ANCHOR}" open>', trziste.blok(dict(parse_qsl(u.query))))   # a range opens it
        for name in self.who:
            self.assertEqual(self.get("/korelacije", name)[:2], (303, to), name)
        self.assertIsNone(maknuto.MENU.get(u.path) or umirovljeno.redirect(u.path))   # no second hop

    def test_only_the_exact_address_and_only_get(self):
        # sub-addresses are other addresses: none of them is sent to the redirect's target
        for path, to in (("/vise/sustav", "/racun"), ("/paper/izlaz", "/pregled"), ("/paper/x", "/pregled"),
                         ("/izlazi/x", "/pregled"), ("/learn/x", "/vodic"), ("/mapa/x", "/vodic"),
                         ("/korelacije/x", "/trziste?d=90#trziste-tokeni"), ("/kol-test/x", "/kol")):
            code, loc, _b, _ct = self.get(path, "Jure")
            self.assertNotEqual((code, loc), (303, to), path)
        self.assertEqual(self.get("/vise/sustav", "Jure")[0], 200)
        code, _loc, body, _ct = self.get("/vise/sustav", "Ana")         # as before: the page answers, its rows are cut
        self.assertEqual(code, 200)
        for href in ADMIN_PAGES + OWNER_PAGES:
            self.assertNotIn(f'"{href}"', body, href)
        # POST: the redirect table is not consulted (umirovljeno.redirect is called from the GET path only)
        self.assertEqual(self.get("/paper/izlaz", "Ana", "POST", b"x=1")[0], 403)      # admins only, as before
        code, loc, _b, _ct = self.get("/paper/izlaz", "Jure", "POST", b"x=1")
        self.assertNotEqual((code, loc), (303, "/pregled"))
        for path in MOVED:
            code, loc, _b, _ct = self.get(path, "Jure", "POST", b"x=1")
            self.assertNotEqual((code, loc), (303, MOVED[path]), path)
        # /api/paper is another address: it answers as an API, not with a redirect
        code, loc, body, ct = self.get("/api/paper", "Jure")
        self.assertEqual((code, loc), (200, None))
        self.assertIn("json", ct)
        json.loads(body)

    def test_signed_out_visitor_gets_the_login_page_as_before(self):
        for path in MOVED:
            if path == "/radar":                                        # gone since 19.11. (ui/maknuto.GONE), before login
                self.assertEqual(self.get(path)[:2], (303, "/tokens"))
                continue
            code, loc, body, _ct = self.get(path)
            self.assertEqual((code, loc), (401, None), path)
            self.assertIn("name=pw", body)
        for path in ("/racun", "/vodic", "/api/izbornik"):
            self.assertEqual(self.get(path)[0], 401, path)

    def test_admin_archive_parameter_still_opens_the_old_view(self):
        old = ("Stari prikaz", "<p>STARI PRIKAZ</p>")
        for path in umirovljeno.GET:
            if path == "/radar":                                        # removed, not retired: it has no old view
                continue
            with mock.patch.object(run_ui, "route", return_value=old):
                for name in ("Marko", "Jure"):
                    code, _loc, body, _ct = self.get(path + "?arhiva=1", name)
                    self.assertEqual(code, 200, (path, name))
                    self.assertIn("STARI PRIKAZ", body, (path, name))
                for name in ("Ana", "Ivan"):                            # everyone else: the same 303
                    self.assertEqual(self.get(path + "?arhiva=1", name)[:3], (303, umirovljeno.GET[path], ""), (path, name))
            self.assertEqual(self.get(path + "?arhiva=0", "Jure")[:2], (303, umirovljeno.GET[path]), path)
        for path, to in maknuto.MENU.items():                           # renamed pages have no archive
            self.assertEqual(self.get(path + "?arhiva=1", "Jure")[:2], (303, to), path)
        self.assertIsNone(umirovljeno.redirect("/paper", {"arhiva": "1"}, admin=True))
        self.assertEqual(umirovljeno.redirect("/paper", {"arhiva": "1"}, admin=False), "/pregled")
        self.assertIsNone(umirovljeno.redirect("/paper/izlaz", {}, admin=False))
        self.assertIsNone(umirovljeno.redirect("/api/paper", {}, admin=False))

    def test_page_list_endpoint_by_role(self):
        for name in ("Ana", "Ivan"):
            code, _loc, body, ct = self.get("/api/izbornik", name)
            self.assertEqual((code, json.loads(body)), (200, []), name)
            self.assertIn("application/json", ct)
        marko = [p["href"] for p in json.loads(self.get("/api/izbornik", "Marko")[2])]
        self.assertEqual(sorted(marko), sorted(ADMIN_PAGES))
        jure = [p["href"] for p in json.loads(self.get("/api/izbornik", "Jure")[2])]
        self.assertEqual(sorted(jure), sorted(ADMIN_PAGES + OWNER_PAGES))

    def test_racun_and_vodic_copies_by_role(self):
        got = {n: self.get("/racun", n) for n in self.who}
        for n, (code, _loc, body, _ct) in got.items():
            self.assertEqual(code, 200, n)
            self.assertIn('href="/vodic"', body, n)
            self.assertIn('href="/postavke"', body, n)
        for n in ("Ana", "Ivan"):
            for href in ADMIN_PAGES + OWNER_PAGES:
                self.assertNotIn(f'"{href}"', got[n][2], (n, href))    # not in the rows, not in the page list
        for href in ADMIN_PAGES:
            self.assertIn(f'href="{href}"', got["Marko"][2], href)
        for href in OWNER_PAGES:
            self.assertNotIn(f'"{href}"', got["Marko"][2], href)
            self.assertIn(f'href="{href}"', got["Jure"][2], href)
        for n in self.who:
            code, _loc, body, _ct = self.get("/vodic", n)
            self.assertEqual(code, 200, n)
            self.assertIn("<input id=vdq type=search", body)
            self.assertEqual("adm-only" in body.split("<main>", 1)[1].split("</main>", 1)[0], n in ("Marko", "Jure"), n)
            # the entry of the real-trade page: admins only; of the wallets' administration: the owner only
            self.assertEqual('href="/pojmovnik#str-pravi-trade"' in body, n in ("Marko", "Jure"), n)
            self.assertEqual(">Stranica: Pravi trade<" in body, n in ("Marko", "Jure"), n)
            self.assertEqual('href="/pojmovnik#str-novcanici-admin"' in body, n == "Jure", n)
            self.assertEqual("own-only" in body.split("<main>", 1)[1].split("</main>", 1)[0], n == "Jure", n)


# ---------- English -----------------------------------------------------------------------------------------------

class English(unittest.TestCase):
    def test_no_new_string_waits_for_a_paid_translation(self):
        full = vodic.page({})[1]
        head = full[:full.index("<nav class=gl-cats")]
        # the category links and the cards are the glossary's own markup: Vodič adds no segment /pojmovnik does not have
        old = set(walk(run_ui.route("/pojmovnik", {})[1])[0])
        self.assertEqual(sorted(set(walk(full)[0]) - old), [])
        for name, html in (("racun", racun.page({})[1]), ("sustav", racun.sustav_page({})[1]), ("vodic", head),
                           ("side", H.side_menu("/pregled", "/pregled")), ("bar", H.bottom_bar("/pregled")),
                           ("pod", "".join(H.pod_links(h) for h in B))):
            missing, out = walk(html)
            self.assertEqual(missing, [], name)
        # the page list: every name and group, and the descriptions this package wrote (the other descriptions are
        # older strings, translated before)
        new_desc = {"/racun", "/vodic"} | {p["href"] for p in H.VLASNIK}
        for p in json.loads(H._pages_json().replace("<\\/", "</")) + H.pages_extra("admin", owner=True):
            for k in ("name", "sec") + (("desc",) if p["href"] in new_desc else ()):
                self.assertEqual(t_missing(p[k]), [], (p["href"], k, p[k]))
        for title in ("Račun", "Vodič", "Sustav"):
            self.assertEqual(t_missing(title), [], title)
        en = walk(H.bottom_bar("/pregled"))[1]
        self.assertEqual([n for _h, n in items(en)], ["Tokens", "Influencers", "Wallets", "Market", "Market", "Account"])
        acc = walk(racun.page({})[1])[1]
        for word in (">Account<", "Guide", "Settings", "Subscription", "Log out"):
            self.assertIn(word, acc, word)
        self.assertNotIn("Račun", acc)
        self.assertNotIn("Vodič", acc)

    def test_vodic_counter_has_its_english_words(self):
        i18n._load()
        tok = i18n.LANG.set("en")
        try:
            en = i18n.js(vodic.JS)
        finally:
            i18n.LANG.reset(tok)
        self.assertEqual(i18n.js(vodic.JS), vodic.JS)                      # Croatian: the script as written
        self.assertIn("const W={f:'Found',n:'terms'};", en)
        self.assertIn("c.textContent=v?(W.f+': '+k):(arts.length+' '+W.n+'.')", en)
        for word in ("Pronađeno", "pojmova"):
            self.assertIn(word, vodic.JS)
            self.assertNotIn(word, en)
        # nothing else in the script changes with the language
        self.assertEqual(en.replace("'Found'", "'Pronađeno'").replace("'terms'", "'pojmova'"), vodic.JS)
        self.assertNotIn("<", vodic.JS[len("<script>"):-len("</script>")])  # one piece for ui/i18n's walk

    def test_dictionary_is_one_line_of_json(self):
        with open(os.path.join(ROOT, "ui", "i18n_en.json"), encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(raw.count("\n"), 1)
        d = json.loads(raw)
        self.assertEqual((d["Račun"], d["Vodič"]), ("Account", "Guide"))


# ---------- the public menu ---------------------------------------------------------------------------------------

OLD_ROWS = {   # the fixed rows of the menu before 8.12.: every one keeps a link in the top bar's dropdowns
    "en": ("/solana-meme-coins", "/solana-meme-coins/gainers", "/solana-meme-coins/trending", "/solana-meme-coins/new",
           "/how-to-buy", "/rug-check", "/influencers", "/glossary/call-power", "/glossary/kol", "/check-influencer",
           "/best-crypto-tools", "/graduation-survival", "/blog", "/glossary", "/methodology"),
    "hr": ("/hr/solana-meme-coini", "/hr/solana-meme-coini/rastuci", "/hr/solana-meme-coini/popularni",
           "/hr/solana-meme-coini/novi", "/hr/kako-kupiti", "/hr/provjera", "/hr/influenceri", "/hr/rjecnik/moc-poziva",
           "/hr/rjecnik/kol", "/hr/provjeri-influencera", "/hr/najbolji-kripto-alati", "/hr/prezivljavanje-nakon-bondanja",
           "/hr/blog", "/hr/rjecnik", "/hr/metodologija"),
}
HREF = re.compile(r'<a\b[^>]*?\bhref=(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))')


def hrefs(html):
    out = []
    for a, b, c in HREF.findall(html):
        h = (a or b or c).split("#")[0].split("?")[0]
        if h.startswith("/") and not h.startswith("//"):
            h = h.rstrip("/") or "/"
            if h not in out:
                out.append(h)
    return out


def part(html, start, end):
    i = html.find(start)
    return html[i:html.index(end, i) + len(end)] if i >= 0 else ""


def public_page(path):
    """The HTML of a public page as the server builds it ('' when there is no such page)."""
    from ui import landing, naslovnica, public
    lang = "hr" if path == "/hr" or path.startswith("/hr/") else "en"
    if path in ("/", "/hr"):
        return landing.page_html({}, lang=lang)
    if path in naslovnica.PATHS["pricing"]:
        from ui import cijene
        return cijene.page(lang, {})
    if path in naslovnica.PATHS["method"]:
        from ui import metodologija
        return metodologija.page(lang)
    if path in ("/check-influencer", "/hr/provjeri-influencera"):
        from ui import provjeri
        return provjeri.page(lang, 3)
    with public._lock:
        public._cache.pop(path, None)       # a copy another test module left (a 404 from its stub database) is not ours
    r = public.route(path)
    return r[1].decode("utf-8", "replace") if r and r[0] == 200 else ""


class PublicMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # the influencer pages read KOL_DB; earlier test modules leave it pointing at their own stub tables (without
        # the name column), which made /influencers a 404 in the whole suite. These tests read an empty database of
        # their own, as on a fresh checkout.
        cls.tmp = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"KOL_DB": os.path.join(cls.tmp.name, "kol.db")})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()

    def test_five_groups_in_both_languages(self):
        want = {"en": [("Tokens", "/solana-meme-coins"), ("Influencers", "/influencers"), ("Market", "/macro-situation"),
                       ("Guide", "/blog"), ("Pricing", "/pricing")],
                "hr": [("Tokeni", "/hr/solana-meme-coini"), ("Influenceri", "/hr/influenceri"),
                       ("Tržište", "/hr/makro-situacija"), ("Vodič", "/hr/blog"), ("Cijene", "/hr/cijene")]}
        hk = {"en": [("Hackathon (judges)", "/hackathon")], "hr": [("Hackathon (suci)", "/hr/hackathon")]}
        for lang in ("en", "hr"):
            m = sitenav.menu(lang)
            # 9.12. (HK-STRANICE): the Hackathon group comes first while ui/hackathon.MENU is on
            self.assertEqual([(label, hub) for _k, label, hub, _d, _rows in m], hk[lang] + want[lang])
            with mock.patch.object(hackathon, "MENU", False):
                self.assertEqual([(label, hub) for _k, label, hub, _d, _rows in sitenav.menu(lang)], want[lang])
            m = m[1:]
            for _k, _label, hub, _d, rows in m:
                self.assertEqual(rows[0][0], hub)                          # a group starts with its hub
            flat = [h for _k, _l, _h, _d, rows in sitenav.menu(lang) for h, _n, _x in rows]
            self.assertEqual(len(flat), len(set(flat)))                    # no page twice
            guide = [h for h, _n, _d in m[3][4]]
            tools = ("/rug-check", "/how-to-buy", "/best-crypto-tools") if lang == "en" else \
                ("/hr/provjera", "/hr/kako-kupiti", "/hr/najbolji-kripto-alati")
            self.assertEqual(guide[1:4], list(tools))                      # the tools pages live under Guide
            for h in flat:
                self.assertEqual(h.startswith("/hr/"), lang == "hr", h)

    def test_phone_menu_at_most_20_links_and_footer_at_most_15(self):
        from analytics import ga4
        cookie = "<a href=# data-cc-open>Cookie settings</a>"
        for lang, home, page in (("en", "/", "/glossary"), ("hr", "/hr", "/hr/rjecnik")):
            # 9.12. (HK-STRANICE): the Hackathon hub + 3 full groups + Market (hub + 2: the tracker moved) + the button
            self.assertEqual(sitenav.mobile(lang).count("<a "), 17)
            self.assertLessEqual(sitenav.mobile(lang).count("<a "), 20)
            self.assertEqual(sitenav.mobile(lang).count("<p class=mg>"), 5)
            self.assertEqual(sitenav.footer(lang).count("<a "), 7)         # Hackathon first, the tracker left out
            with mock.patch.object(ga4, "settings_link", return_value=cookie):   # the longest footer: analytics on
                for path in (home, page):
                    html = public_page(path)
                    self.assertTrue(html, path)
                    self.assertEqual(part(html, "<details class=mnav", "</details>").count("<a "), 17, path)
                    foot = part(html, "<footer", "</footer>")
                    self.assertIn("class=fcols", foot)
                    n = foot.count("<a ")
                    self.assertLessEqual(n, 15, path)
                    self.assertEqual(n, 12 if path == home else 11, path)  # 7 + 3 + cookie (+ the language switch)
        # the hub links that stay in the footer (the brief's list), in both languages
        stay = {"en": ("/solana-meme-coins", "/influencers", "/macro-situation", "/rug-check", "/how-to-buy", "/blog",
                       "/pricing", "/check-influencer"),
                "hr": ("/hr/solana-meme-coini", "/hr/influenceri", "/hr/makro-situacija", "/hr/provjera",
                       "/hr/kako-kupiti", "/hr/blog", "/hr/cijene", "/hr/provjeri-influencera")}
        for lang, home in (("en", "/"), ("hr", "/hr")):
            foot = hrefs(part(public_page(home), "<footer", "</footer>"))
            for h in stay[lang]:
                self.assertIn(h, foot, h)
            self.assertIn("/hr" if lang == "en" else "/", foot)            # the language switch, as before

    def test_hackathon_comes_first_until_it_is_switched_off(self):
        # 9.12. (HK-STRANICE; owner: "kako da sudac nađe to"): the judges' page is the first link of the phone menu,
        # the footer and the top bar; the tracker is in its group (top bar) and on its page's bar
        from ui import hackathon
        pairs = {"en": ("/graduation-survival", "/hackathon"), "hr": ("/hr/prezivljavanje-nakon-bondanja", "/hr/hackathon")}
        for lang, (tracker, hack) in pairs.items():
            for where in (sitenav.mobile(lang), sitenav.footer(lang), sitenav.nav(lang)):
                self.assertEqual(hrefs(where)[0], hack, lang)
            self.assertEqual(hrefs(sitenav.nav(lang))[:2], [hack, tracker])   # the group, then its tracker row
            self.assertNotIn(tracker, hrefs(sitenav.footer(lang)))
        with mock.patch.object(hackathon, "MENU", False):                  # 22.12.: the group leaves, the tracker is back
            for lang, (tracker, hack) in pairs.items():
                self.assertNotIn(hack, hrefs(sitenav.mobile(lang) + sitenav.footer(lang) + sitenav.nav(lang)))
                self.assertIn(tracker, hrefs(sitenav.mobile(lang)))
                self.assertIn(tracker, hrefs(sitenav.footer(lang)))
                self.assertEqual(sitenav.footer(lang).count("<a "), 7)
                self.assertEqual(sitenav.mobile(lang).count("<a "), 17)    # the Market group still fills its three
                self.assertEqual(sitenav.nav(lang).count("<div class='dd hm'>"), 4)

    def test_limits_hold_with_every_plugin_on(self):
        mod = types.ModuleType("fakeplug_izbornik")
        mod.nav_items = lambda lang: [("kols", "/x-macro", "Macro influencers", "", "/influencers" if lang == "en" else "/hr/influenceri"),
                                      ("coins", "/x-a", "A", ""), ("tools", "/x-b", "B", ""), ("learn", "/x-c", "C", ""),
                                      ("market", "/x-d", "D", ""), ("guide", "/x-e", "E", "")]
        sys.modules["fakeplug_izbornik"] = mod
        old = sitenav.PLUGINS
        sitenav.PLUGINS = old + ("fakeplug_izbornik",)
        try:
            for lang in ("en", "hr"):
                self.assertEqual(sitenav.mobile(lang).count("<a "), 18)    # 9.12.: Market fills its three again
                self.assertLessEqual(sitenav.mobile(lang).count("<a "), 20)
                self.assertEqual(sitenav.footer(lang).count("<a "), 7)
                m = {k: [h for h, _n, _d in rows] for k, _l, _h, _d, rows in sitenav.menu(lang)}
                self.assertEqual(m["kols"][1], "/x-macro")                 # right after the ranking, in its group
                self.assertIn("/x-a", m["tokens"])                         # the group keys from before 8.12. still work
                self.assertIn("/x-b", m["guide"])
                self.assertIn("/x-c", m["guide"])
                self.assertIn("/x-d", m["market"])
                self.assertIn("/x-e", m["guide"])
                self.assertIn("/x-macro", hrefs(sitenav.mobile(lang)))     # the macro hub stays one tap away
        finally:
            sitenav.PLUGINS = old
            sys.modules.pop("fakeplug_izbornik", None)

    def test_home_page_names_are_one_tap_from_the_phone_menu(self):
        en, hr = sitenav.mobile("en"), sitenav.mobile("hr")
        self.assertIn("<p class=mg>Influencers</p><a href=/influencers>", en)
        self.assertIn("<a href=/rug-check>Rug check</a>", en)
        self.assertIn("<a href=/solana-launchpads>Launchpads</a>", en)
        self.assertIn("<p class=mg>Influenceri</p><a href=/hr/influenceri>", hr)
        self.assertIn("<a href=/hr/provjera>Provjera ruga</a>", hr)
        self.assertIn("<a href=/hr/solana-launchpadi>Launchpadi</a>", hr)
        for page in ("/influencers", "/rug-check", "/solana-launchpads", "/hr/influenceri", "/hr/provjera",
                     "/hr/solana-launchpadi"):
            self.assertTrue(public_page(page), page)                       # each is a public page that answers
        # Wallets has no public list (addresses are not public): no menu entry is made up for it
        self.assertNotIn("allet", en)
        self.assertNotIn("ovčanici<", hr)

    def test_top_bar_dropdowns_keep_every_old_row(self):
        for lang in ("en", "hr"):
            nav = hrefs(sitenav.nav(lang))
            for h in OLD_ROWS[lang]:
                self.assertIn(h, nav, h)
            for mod in sitenav.PLUGINS:                                    # and every row a plugin adds
                fn = getattr(importlib.import_module(mod), "nav_items", None)
                for row in (fn(lang) if fn else []):
                    self.assertIn(row[1].rstrip("/"), nav, (mod, row[1]))
            # + Hackathon (its dropdown also carries hkdd, 9.12.); Pricing is the button
            self.assertEqual(sitenav.nav(lang).count("<div class='dd hm"), 5)
            self.assertNotIn("class=lnk href=" + sitenav.GROUPS[lang]["pricing"][1], sitenav.nav(lang))

    def test_every_sitemap_address_is_within_two_clicks_of_the_home_page(self):
        from ui import public
        locs = re.findall(r"<loc>([^<]*)</loc>", public.sitemap())
        self.assertGreater(len(locs), 20)
        for lang, home in (("en", "/"), ("hr", "/hr")):
            html = public_page(home)
            # the strict case, a phone: the ☰ menu, the footer and the page's own links, without the laptop dropdowns
            self.assertIn(sitenav.nav(lang), html)
            phone = hrefs(html.replace(sitenav.nav(lang), ""))
            for name, first in (("phone", phone), ("laptop", hrefs(html))):
                second = {}
                mine = [u for u in locs if (u == "/hr" or u.startswith("/hr/")) == (lang == "hr") and u != home]
                far = [u for u in mine if u not in first]
                for p in first:
                    if not far:
                        break
                    if p not in second:
                        second[p] = set(hrefs(public_page(p)))
                    far = [u for u in far if u not in second[p]]
                self.assertEqual(far, [], (lang, name))


if __name__ == "__main__":
    unittest.main()
