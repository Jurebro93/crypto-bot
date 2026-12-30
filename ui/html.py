"""Small HTML helpers: layout, tables, badges, bars. No templates, no JS framework."""
import contextvars
import datetime as dt
import functools
import hashlib
import html
import os
import re
import time
from urllib.parse import quote
from ui.urls import home_link as _home_link
from ui.cols import CSS as COLS_CSS, JS as COLS_JS
from ui import favicon as _fav  # noqa: E402

# Menu: a few plain groups, every page with an icon and a one-line description. The same list drives the side menu
# (laptop), the bottom bar (phone), the "Račun" page and the page part of the search box.
def _p(href, icon, name, desc, kw=""):
    return {"href": href, "icon": icon, "name": name, "desc": desc, "kw": kw}


from ops import autopilot_off as _apoff

# 27.11. (vlasnik: "Ugasi Autopilot ... uklanja se potpuno", ops/autopilot_off): with it removed the menu group is the
# owner's "Pravi trade" (manual buy, open positions, kill switch) and the public Autopilot page leaves the menu
AP_OFF = _apoff.on()
AP_GROUP = "Pravi trade" if AP_OFF else "Autopilot"

# 28.12.: the view of projects with income has a switch of its own (prihodi/config.json, off as shipped): off = no link, no view
import prihodi as _prihodi  # noqa: E402
PRIHODI = _prihodi.ukljuceno()

# 8.12. (vlasnik: "Podaci Solana Launchpad, ko kupuje prije pumpe, provjera ruga s izmjerenom točnošću, ishod svakog
# poziva nakon troška ... preteško naći da se drugačije zove kada se uđe u aplikaciju"; USKLADI-IZBORNIK): the four data
# sets the home page promises (ui/naslovnica.py T[lang]["prods"]) carry ONE name in the app, in the home page's order:
# the menu, the search list and the row of four links on top of Pregled (ui/pocetna.py) all read
# this list. The description is the home page's headline.
CETIRI = [
    _p("/kol", "📣", "Influenceri", "Ishod svakog poziva, nakon troška.",
       "influenceri pozivi twitter x ljestvica kol makro ishod trošak"),
    _p("/wallets", "👛", "Novčanici", "Tko kupuje prije pumpe: novčanici koji kupe prije naglog rasta.",
       "walleti wallet smart money copy praćenje insajderi prije pumpe"),
    _p("/provjera-ruga", "🛡", "Provjera ruga", "Provjera ruga s izmjerenom točnošću.",
       "rug provjera ruga sigurnost scam prevara točnost"),
    _p("/market", "🚀", "Launchpadi", "Launchpadi u brojkama: promet pump.funa i ostalih launchpada.",
       "launchpad launchpadi pump.fun pumpfun bonk letsbonk meteora trenchevi volumen promet market tržište meme memecoin"),
]

# 8.12. (revizija, prijedlog 7, paket IZBORNIK; vlasnik: "Odobravam sve prijedloge"): the app menu is FIVE items and
# every page lives under one of them, at most two taps away (the item, then a link on its page). Which five is this
# ONE line. Built: option (b) of the owner's decision 3 (still open): Tokeni, Influenceri, Novčanici, Tržište, Račun.
# Option (a), the text of the approved proposal, is the same line with
#     PET = ("/tokens", "/kol", "/trziste", "/vodic", "/racun")
# and nothing else changes: Novčanici then live under Tokeni and Vodič becomes its own item (DOM below).
PET = ("/tokens", "/kol", "/wallets", "/trziste", "/racun")
# the laptop menu lists the five in the order of the home page's names (CETIRI: Influenceri, Novčanici, then the item
# that holds Provjera ruga, then the one that holds Launchpadi); False = the order of PET, as in the phone bar
REDOM_NASLOVNICE = True

# every page of the menu by its address; name and description are the ones the page had in the old menu
_STR = {p["href"]: p for p in [
    _p("/pregled", "🏠", "Pregled", "Što alat sada radi: novčanici koji kupuju prije pumpe" + ("" if AP_OFF else ", Autopilot")
       + " i tokeni s popisa Top 20 koji su skočili.",
       "overview home početna pregled start nadzorna ploča dashboard sažetak"),
    *CETIRI,
    _p("/tokens", "🪙", "Tokeni", "20 Solana meme coina s najviše stvarnog prometa i vrijednosti.",
       "top 20 tokeni meme lista coin skok pumpa popis najveći raspon"),
    # 27.11. (vlasnik: novčanici grupirani u osobe s izmišljenim imenima; osobe/, ui/osobe.py): behind the login
    _p("/osobe", "🕵", "Osobe iza novčanika", "Novčanici grupirani u osobe: profil, pumpe, snopovi i grupni pozivi.",
       "osobe profil grupe novčanika bundle snop povezani walleti tko stoji iza"),
    _p("/strategije", "🏁", "Usporedba strategija", "Midcap strategije u demu, jedna uz drugu.",
       "strategije usporedba demo midcap"),
    # 20.11. (vlasnik: BTC i Fear & Greed uz skokove i padove tokena; market/trziste.py). 8.12. (IZBORNIK): the menu
    # item is "Tržište"; the page keeps its own title
    _p("/trziste", "🌦", "Tržište", "Što pokreće kripto tržište, sljedeći važni datumi, vijesti i velike valute.",
       "btc bitcoin fear greed strah pohlepa režim tržište korelacija skokovi padovi manipulacija tokeni kripto vijesti news fed "
       "kamata inflacija cpi datumi kalendar eth ethereum sol solana xrp valute"),
    # 27.12. (vlasnik: "Stranica za svaki projekt, kao osobna iskaznica firme"; ui/projektistr.py, projekti/)
    _p("/projekti", "🏢", "Projekti", "Tko je tko: čime se bave, što dobivaju vlasnici tokena i koji je rizik.",
       "projekti projekt 30 projekata ozbiljni iskaznica firma tvrtka hakiran hak tužba sud rizik ulagači fond fondovi etf otključavanje aave uniswap hyperliquid "
       "solana ethereum bnb"),
    # 8.12. (IZBORNIK): the two new pages (ui/racun.py, ui/vodic.py)
    _p("/racun", "👤", "Račun", "Postavke, vodič, novosti i pretplata.",
       "račun racun profil postavke pretplata odjava više izbornik"),
    _p("/vodic", "🧭", "Vodič", "Pojmovnik s pretragom, kako mjerimo i blog.",
       "vodič vodic pomoć help pojmovnik metoda metodologija blog objašnjenje sve stranice mapa gdje je što"),
    _p("/pojmovnik", "📖", "Pojmovnik", "Što znači svaki pojam i broj.",
       "objašnjenje pojmovi rječnik značenje help pomoć info"),
    _p("/novo", "✨", "Što je novo", "Sve što je dodano u aplikaciju, po datumima.",
       "novosti novo promjene dnevnik log povijest update changelog dodano"),
    _p("/nas-token", "🪙", "Naš token", "Naš vlastiti Solana meme token.",
       "token generator trezor vault sef lansiraj pump.fun meme coin marketing suradnja strategija promocija"),
]}
# 21.12. (upozorenja/): read once, at import, like the rest of the menu constants ("1" = every logged-in user)
import upozorenja as _upz
UPZ = _upz.nacin() == "1"
CENTAR = _upz.centar_nacin() == "1"      # 25.12.: the notification centre (upozorenja/centar.py), the same way
# two pages that have a place under the five but no card in the search list or the glossary (as before 8.12.):
# 26.12. (vlasnik: "U samoj aplikaciji u izborniku ih makni skroz"): the Telegram channels have no place in the app; the
# list is only on the public site (ui/telegrampub) and the old addresses lead there (run_ui.telegram_redirect)
_TIHO = {p["href"]: p for p in [
    _p("/postavke", "⚙️", "Postavke", "", ""),
    # only while the Autopilot is not removed (ops/autopilot_off): its public page, as on the old "Više" page
    *([] if AP_OFF else [_p("/autopilot", "🤖", "Autopilot: rezultati i chat", "", "")]),
    # 21.12. (upozorenja/): the Alerts page, a row under Račun only while its switch lets every logged-in user in
    *([_p("/upozorenja", "🔔", "Upozorenja", "", "")] if UPZ else []),
    *([_p("/obavijesti", "🔔", "Obavijesti", "", "")] if CENTAR else []),
]}
# the pages under each possible item, in the order of its row of links (a page is listed once)
POD = {
    # 28.12. (vlasnik: "da ostane top 20 meme coinova"): Dugoročni and the BNB pages have no place in the app any more; the pages, their jobs and data go on
    "/tokens": ("/provjera-ruga", "/strategije"),
    "/kol": (),
    "/wallets": ("/osobe",),
    "/trziste": ("/market", "/projekti"),
    "/vodic": ("/pojmovnik",),
    "/racun": (("/obavijesti",) if CENTAR else ()) + (("/upozorenja",) if UPZ else ()) + ("/postavke", "/novo", "/nas-token") + (() if AP_OFF else ("/autopilot",)),
}
# where a possible item lives while it is not one of the five (its own pages follow it there)
DOM = {"/wallets": "/tokens", "/kol": "/tokens", "/vodic": "/racun"}
# 25.12. (vlasnik: "When I tap Tržište there should be a menu at the top"): one row per main item, its views, the open one dark;
# at most seven, the rest behind "Još" (JOS). It replaced the pills of the pages under an item with the switch Tokeni |
# Novčanici of 14.12. (both are in the bottom bar and in the overview), the segments of the views and the section chips.
RED = {
    "/trziste": (("/trziste", "Sada"), ("/projekti", "Projekti"), ("/trziste?v=prognoza", "Prognoza"), ("/trziste?v=top30", "Top 30"),
                 *((("/trziste?v=prihodi", "Prihodi"),) if PRIHODI else ()), ("/trziste?v=makro", "Makro"), ("/trziste?v=vijesti", "Vijesti"),
                 ("/trziste?v=analiza", "Analiza")),      # 28.12.: "Meme tržište" (/market) is in the overview, the projects took its place
    "/tokens": (("/tokens?t=najveci", "Top 20"), ("/tokens?t=raspon", "U rasponu"), ("/tokens?t=skok", "Skočili")),
    "/kol": (("/kol#ljestvica", "Ljestvica"), ("/kol#pozivi", "Zadnji pozivi"), ("/kol#makro", "Makro")),
    "/wallets": (("/wallets", "Rani kupci"), ("/wallets?v=svi", "Svi"), ("/wallets?v=aktivnost", "Aktivnost"), ("/osobe", "Osobe")),
}
# a view with a stricter rule than its page (league/roles.PAGES knows only paths)
VIEW_ROLE = {"/trziste?v=analiza": " r-pri"}
# which link of the row is open: a page whose views differ by a parameter says so while it is built (otvori)
OTVOREN = contextvars.ContextVar("otvoren", default=None)


def otvori(href):
    OTVOREN.set(href)


# 28.12. (vlasnik: "makro tržište smjer u kojem želim ići, a ne meme coinovi"): the menu of the new screens, which only the owner sees until he says yes
# (ui/ekran.py). A function below that takes `pet` builds either menu; what the new one has of its own stands in NOVI, under the same names
PET_NOVI = ("/trziste", "/projekti", "/tokens", "/racun")


def _za(pet, ime):
    """The table `ime` (POD, POD_PREFIX, RED, PREGLED_SVEGA, IKONE, POGLEDI) of the menu `pet`."""
    return NOVI[ime] if pet == PET_NOVI else globals()[ime]


def _ime(href, pet=None):
    """The name of an item in the menu `pet`."""
    return (NOVI["IMENA"] if pet == PET_NOVI else {}).get(href) or _STR[href]["name"]


def strana(href):
    """The menu card of a page (name, icon, description), or None."""
    return _STR.get(href) or _TIHO.get(href)


def stablo(pet=None):
    """[(item, [the pages under it])] for the five items of the menu, in the order of `pet` (default PET). A possible
    item that is not one of the five comes first under its home (DOM), followed by its own pages; a home that is not
    among the five either is followed up, and what still has no place goes under the last item (Račun)."""
    pet = tuple(pet or PET)
    kids, pod = {top: [] for top in pet}, _za(pet, "POD")
    for c in pod:
        if c in pet:
            continue
        home, seen = DOM.get(c), set()
        while home is not None and home not in pet and home not in seen:
            seen.add(home)
            home = DOM.get(home)
        kids[home if home in pet else pet[-1]] += [c, *pod[c]]
    return [(top, kids[top] + [h for h in pod.get(top, ()) if h not in kids[top]]) for top in pet]


def izravno(top, pet=None):
    """The pages one tap from the item `top`: its own (POD) and the possible items that live under it, without the
    pages of those (they are one tap further, on their own page)."""
    pet = tuple(pet or PET)
    own = dict(stablo(pet)).get(top, [])
    inner = {h for c in POD if c not in pet for h in POD[c]}
    return [h for h in own if h not in inner]


def _sections(pet=None):
    """SECTIONS: Pregled (the home behind the logo), the five items each with its pages, then the two groups only an
    admin sees. The same list drives the menu, the search list (ui/search.py) and the glossary's page entries."""
    out = [(_ime("/pregled", pet), [_STR["/pregled"]])]
    for top, kids in stablo(pet):
        out.append((_ime(top, pet), [_STR[h] for h in (top, *kids) if h in _STR]))
    return out + [
        (AP_GROUP, [
            _p("/pravi-trade", "💰", "Pravi trade", "Ručna kupnja vlasnika, otvorene pozicije i kill switch.",
               "pravi trade pravi novac wallet ručna kupnja prodaja kill switch")
            if AP_OFF else
            _p("/pravi-trade", "💰", "Autopilot", "Bot trguje pravim novcem iz tvog walleta, po onima koje odabereš.",
               "pravi trade pravi novac live trading wallet phantom jupiter prekidač limit kupnja prodaja autopilot usdc"),
        ]),
        ("Sustav", [
            # 19.11. (vlasnik: "the admin must have a dashboard with more data about the wallets"): the owner only
            _p("/novcanici-admin", "👛", "Novčanici: administracija", "Grupe koje kupuju prije pumpe, bundle, isključeni, "
               "test kopiranja, povijest i veliki holderi.", "insajderi kupuje prije pumpe bundle novčanici admin pnl holderi"),
            _p("/criteria", "📏", "Pravila", "Pravila po kojima bot ocjenjuje.", "kriteriji criteria"),
            _p("/analitika", "📈", "Analitika", "Posjete s Googlea.", "google search console gsc seo klikovi prikazi upiti posjete"),
            _p("/usage", "💸", "Potrošnja", "Koliko trošimo na servise.", "trošak budžet krediti"),
            _p("/zahtjevi", "📨", "Pozivnice i zahtjevi", "Linkovi za registraciju i tko je zatražio pristup.",
               "pristup zahtjev pozivnica invite lista čekanja novi korisnici registracija"),
            _p("/outputs", "🗂", "Izvještaji modula", "Pisani izvještaji pojedinih dijelova bota.", "outputs datoteke"),
            _p("/korisnici", "👥", "Korisnici i uloge", "Tko što smije vidjeti i raditi u aplikaciji.",
               "uloge admin prijatelj osnovni pristup prava korisnici dozvole"),
        ]),
    ]


SECTIONS = _sections()
# menu groups only an admin sees (UI_ADMINS); 8.12. (IZBORNIK): their pages are listed only on "Račun", in an admin's
# copy of it, and they are not in the search list every page carries (_pages_json)
ADMIN = (AP_GROUP, "Sustav")
# only the trade owner and the players they invite (cookie cb_pt, see run_ui._trade_cookie)
PRIVATE = (AP_GROUP,)
# the owner's own pages (run_ui.py checks is_owner on each of them before anything is read). Never in SECTIONS, so
# never in the search list or the glossary every user gets: rows on "Račun" with adm-only AND own-only (stripped from
# every copy but the owner's), and the owner's part of the search list (pages_extra)
VLASNIK = [
    _p("/stanje", "🎛", "Stanje sustava", "Što je uključeno, tko je to postavio i otkad.",
       "stanje sustava prekidači strojevi stanja uključeno isključeno"),
    _p("/kol-insajderi", "🕵", "Insajderski novčanici", "Vjerojatno povezani novčanici influencera.",
       "insajderi influenceri novčanici povezani kol"),
    _p("/pump-tokeni", "🚀", "Pump Fun tokeni", "Lansiranja naših pump.fun tokena.", "pump fun pumpfun lansiranje naši tokeni"),
    _p("/tocnost", "🎯", "Točnost ocjena", "Izmjerena točnost svake ocjene na stranici.", "točnost tocnost ocjene mjerenje"),
    _p("/prijave", "📝", "Prijave i B2B upiti", "Upisi za rani pristup i B2B upiti.", "prijave rani pristup lista čekanja b2b upiti"),
    _p("/api-kljucevi", "🔑", "API ključevi", "Ključevi javnog API-ja po korisniku.", "api ključevi kljucevi javni api"),
    _p("/objave", "✏️", "Nacrti objava", "Prijedlozi objava s brojkama iz naših podataka.", "nacrti objava objave post x twitter činjenice"),
    _p("/tjedni-pregled", "🗞", "Tjedni pregled", "Tjedni tekst s brojkama za Substack.", "tjedni pregled substack tekst brojke"),
]
# detail pages light up the menu item they belong to
NAV_PREFIX = {"/bnb": "/tokens", "/postavke": "/postavke", "/osobe": "/wallets", "/token/": "/tokens", "/tokens/": "/tokens", "/dugorocno": "/tokens", "/ocjena-kvalitete": "/tokens", "/wallet/": "/wallets", "/outputs/": "/outputs", "/kol/": "/kol",
              "/prijava": "/", "/nas-token/": "/nas-token", "/registracija": "/pregled"}
# pages outside the menu list that still belong to one of the five (which item is lit while they are open)
POD_PREFIX = (("/kol-makro", "/kol"), ("/ekipe", "/kol"), ("/vise/", "/racun"), ("/api", "/racun"), ("/projekti", "/trziste"), ("/market", "/trziste"))
# phone bottom bar and laptop menu: line icons, one colour
_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true">{}</svg>'
IKONE = {
    "/pregled": _SVG.format('<path d="M4 11l8-7 8 7"/><path d="M6 10v9h12v-9"/>'),
    "/wallets": _SVG.format('<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M16 12h2"/>'),
    "/tokens": _SVG.format('<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>'),
    "/kol": _SVG.format('<path d="M4 10v4l11 5V5L4 10z"/><path d="M15 9a4 4 0 0 1 0 6"/>'),
    "/trziste": _SVG.format('<path d="M4 19h16"/><path d="M5 15l4-5 4 3 6-8"/>'),
    "/vodic": _SVG.format('<path d="M5 5h6a2 2 0 0 1 2 2v12a2 2 0 0 0-2-2H5z"/><path d="M19 5h-4a2 2 0 0 0-2 2"/><path d="M13 19a2 2 0 0 1 2-2h4V5"/>'),
    "/racun": _SVG.format('<circle cx="12" cy="8.5" r="3.5"/><path d="M5 19.5a7 7 0 0 1 14 0"/>'),
}
MORE_ICON = _SVG.format('<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>')
# the phone bar: the five items of PET, same order for every role
BOTTOM = [(h, IKONE.get(h, MORE_ICON), _STR[h]["name"]) for h in PET]

# Logo: candidates, LOGO picks the one shown. Plain SVG, no files to serve.
LOGOS = {
    "sonar": ("MemeSonar", '<svg viewBox="0 0 32 32" width="{s}" height="{s}" aria-hidden="true"><defs><linearGradient '
              'id="lgm" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#4f46e5"/><stop offset="1" '
              'stop-color="#06b6d4"/></linearGradient></defs><rect width="32" height="32" rx="9" fill="url(#lgm)"/>'
              '<g fill="none" stroke="#fff" stroke-width="1.9">'
              '<circle cx="16" cy="16" r="5.2" stroke-opacity=".9"/>'
              '<circle cx="16" cy="16" r="9.6" stroke-opacity=".55"/>'
              '<circle cx="16" cy="16" r="14" stroke-opacity=".25"/></g>'
              '<circle cx="16" cy="16" r="2.3" fill="#fff"/><circle cx="22.8" cy="9.2" r="2.6" fill="#a7f3d0"/>'
              '<circle cx="22.8" cy="9.2" r="4.3" fill="none" stroke="#a7f3d0" stroke-opacity=".5" stroke-width="1.2"/></svg>'),
    "radar": ("Radar", '<svg viewBox="0 0 32 32" width="{s}" height="{s}" aria-hidden="true"><defs><linearGradient '
              'id="lgr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5b5bf6"/><stop offset="1" '
              'stop-color="#12c9a4"/></linearGradient></defs><rect width="32" height="32" rx="9" fill="url(#lgr)"/>'
              '<circle cx="16" cy="16" r="10" fill="none" stroke="#fff" stroke-opacity=".4" stroke-width="1.6"/>'
              '<circle cx="16" cy="16" r="5.5" fill="none" stroke="#fff" stroke-opacity=".7" stroke-width="1.6"/>'
              '<path d="M16 16L24 9.5" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/>'
              '<circle cx="21.6" cy="19.6" r="2.3" fill="#fff"/></svg>'),
    "skok": ("Skok", '<svg viewBox="0 0 32 32" width="{s}" height="{s}" aria-hidden="true"><defs><linearGradient id="lgs" '
             'x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#f76707"/><stop offset="1" stop-color="#e64980"/>'
             '</linearGradient></defs><rect width="32" height="32" rx="9" fill="url(#lgs)"/><path d="M7 23l6-7 4 3.5 8-9.5" '
             'fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>'
             '<path d="M19 10h6v6" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" '
             'stroke-linejoin="round"/></svg>'),
    "signal": ("Signal", '<svg viewBox="0 0 32 32" width="{s}" height="{s}" aria-hidden="true"><defs><linearGradient '
               'id="lgg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9945ff"/><stop offset="1" '
               'stop-color="#14f195"/></linearGradient></defs><path d="M16 1.5l12.6 7.25v14.5L16 30.5 3.4 23.25V8.75z" '
               'fill="url(#lgg)"/><path d="M7.5 16.5h3.5l2.2-5.5 3.6 10 2.2-6h5.5" fill="none" stroke="#fff" '
               'stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/></svg>'),
}
LOGO = os.environ.get("UI_LOGO", "sonar") if os.environ.get("UI_LOGO", "sonar") in LOGOS else "sonar"


def logo(size=30, variant=None):
    name, svg = LOGOS[variant or LOGO]
    return svg.replace("{s}", str(size)), name


def nav_item(path):
    """href of the menu item that is lit for this path."""
    for _, items in SECTIONS:
        if any(path == p["href"] for p in items):
            return path
    for pre, href in NAV_PREFIX.items():
        if path.startswith(pre):
            return href
    return None


def nav_group(path):
    href = nav_item(path)
    return next((sec for sec, items in SECTIONS if any(p["href"] == href for p in items)), None)


def top_of(path, pet=None):
    """Which of the five menu items is lit while `path` is open, or None (Pregled, the search page, the login).
    A page of the menu lights the item it lives under (stablo), a detail page the item of its list (NAV_PREFIX,
    POD_PREFIX), and every page only an admin or the owner sees lights "Račun", where those pages are listed."""
    pet = tuple(pet or PET)
    href = nav_item(path) or path
    tree = stablo(pet)
    for top, kids in tree:
        if href == top or href in kids:
            return top
    for pre, top in _za(pet, "POD_PREFIX"):
        if path == pre or path.startswith(pre.rstrip("/") + "/"):
            for t, kids in tree:
                if top == t or top in kids:
                    return t
    last = pet[-1]
    if path.startswith("/pravi-trade") or any(p["href"] == href for s_, items in SECTIONS if s_ in ADMIN for p in items):
        return last
    if any(path == p["href"] or path.startswith(p["href"] + "/") for p in VLASNIK):
        return last
    return None


# one box at the top of every page: what the page is for, which data is on it, and where it sits in the pipeline
# (kalendar -> skener -> slojevi T0-T3 -> Šansa -> demo trading -> učenje). Keyed by route or route prefix.
INTRO = {
    "/pregled": ("Početna: što alat sada radi", "Novčanici koji kupuju prije pumpe (koliko smo ih našli i potvrdili), "
                 "novčanici koji rano kupuju i tokeni s popisa Top 20 koji su nedavno skočili; niže, s datumom, "
                 "influenceri i promet novčanika.", "Prvo što vidiš nakon prijave; odavde ideš na Novčanike i Tokene."),
    "/postavke": ("Tvoj račun, tvoja pravila", "Lozinka, profilna slika, jezik aplikacije (hrvatski ili engleski), "
                  "društvene mreže i e-mail, odjava sa svih uređaja i brisanje računa.",
                  "Jezik vrijedi za cijelu aplikaciju."),
    # 8.12. (IZBORNIK): the two new pages
    "/racun": ("Tvoj račun i sve što nije popis", "Postavke, Vodič s pojmovnikom, novosti, naš token i pretplata; "
               "odjava je na dnu.", "Peta stavka izbornika: ovdje je sve osim tokena, influencera, novčanika i tržišta."),
    "/vodic": ("Što znači svaki broj i kako mjerimo", "Pojmovnik s pretragom, opis metode i blog.",
               "Kad ne znaš što neki pojam ili broj znači, kreni odavde."),
    "/novo": ("Dnevnik promjena", "Svaka nova mogućnost i popravak, s datumom.",
              "Kad se nešto doda, na vrhu aplikacije se pojavi kratka obavijest s linkom ovamo."),
    "/pojmovnik": ("Što znači svaki pojam u alatu", "Svaki pojam, ocjena, stupac i stranica objašnjeni običnim riječima, "
                   "s primjerom, gdje ga vidiš i povezanim pojmovima. Svaki ⓘ u aplikaciji otvara objašnjenje odavde.",
                   "Jedno mjesto istine za objašnjenja: kad se doda novi pojam, objašnjenje se pojavi svugdje."),
    "/korelacije": ("Tko radi zajedno i kako", "KOL grupe koje zovu iste tokene, walleti koji kupe prije poziva određenog "
                    "računa, walleti istog vlasnika, signali koji idu uz pumpu i što poznate grupe diraju sada, s AI "
                    "tumačenjem na vrhu.", "Spaja X, Telegram i on-chain podatke: praćene grupe idu u registar walleta, "
                    "a njihova aktivnost je rani signal za ulaz prije gomile."),
    "/": ("Odgovor na pitanje \"što sad?\"", "Tri glavne stvari alata: prijedlozi tokena po Šansi za skok, najbolji influenceri i "
          "njihovi zadnji pozivi, te što praćeni novčanici kupuju. Ispod su veliki pogoci, demo rezultat, kako se baza puni i "
          "tablica tokena koji su prošli više analiza.",
          "Završna točka cjevovoda: ovdje se vidi što je iz svih slojeva izašlo kao kandidat."),
    "/tokens": ("20 meme coina koje pratimo", "Solana meme coini s najviše stvarnog prometa i vrijednosti: mjesto, vrijednost, promjena u 24 h i "
                "promet uobičajenog dana, te oni koji su sada u rasponu ili su nedavno skočili.",
                "Popis se mijenja polako: token obično ulazi ili izlazi tek kad promjena traje tjedan dana."),
    "/wallets": ("Tko kupuje rano i zarađuje", "Registar walleta iz svih analiza (rani kupci, smart, top traderi, botovi, devovi), "
                 "ocjena profitabilnosti, copy lista.", "Smart walleti među prvim kupcima su signal u hype ocjeni i T1 provjeri; "
                 "rotacijski devovi su upozorenje."),
    "/wallet/": ("Jedan wallet do detalja", "Trejdovi, PnL, tokeni u kojima je bio rano, oznake.",
                 "Dokaz iza signala smart money i klastera na stranici tokena."),
    "/token/": ("Jedan token kroz sve slojeve", "Šansa, confidence, klasa i razina, Za/Protiv, pa svaki sloj (event, hype, rug, "
                "demo, walleti) sklopljen sa sažetkom.", "Mjesto gdje se svaki broj s Pregleda može provjeriti do izvora."),
    "/paper": ("Bi li bot zaradio da trguje", "Demo trgovanje bez novca: ulazi po pravilima, izlazi, rezultat, dnevni pregled "
               "s greškama i lekcijama, kalibracija confidencea.", "Bot iz ishoda demo trejdova uči; pravi trading "
               "samo preslikava ove ulaze."),
    "/korisnici": ("Tko što smije", "Svi korisnici i njihove uloge: Admin, Prijatelj ili Osnovni.",
                   "Novi korisnici su Osnovni: gledaju, ali ne vide potrošnju i ne pokreću ništa što košta."),
    "/zahtjevi": ("Novi ljudi koji žele ući", "Zahtjevi s javne naslovne stranice: ime, kontakt, iskustvo i što ih "
                  "zanima. Gumb Pozovi napravi jednokratni link za registraciju.", "Ulaz u aplikaciju: od zahtjeva do "
                  "pozivnice; ovdje su i linkovi za registraciju (Pozivnice)."),
    # 8.12. (audit, proposal 4): the Autopilot is shut down (27.11.); the page is the owner's manual buying
    "/pravi-trade": ("Pravi trade: ručna kupnja vlasnika", "Ručna kupnja pravim novcem, otvorene pozicije, limiti i kill "
                     "switch.", "Stranica je samo vlasnikova; automatske kupnje pravim novcem su ugašene."),
    "/nas-token/strategija": ("Kako naš token privući ljude", "Koncepti priče i use casea, igrice, plan po fazama od "
                              "ideje do prvog mjeseca, besplatne i plaćene metode, uloge za tim od 4, gotovi "
                              "Claude Code promptovi, brojke za praćenje i izvori istraživanja.", "Marketinški dio "
                              "Našeg tokena; spaja istraživanje s našim podacima o influencerima i vremenu objava."),
    "/nas-token": ("Naš vlastiti token, od ideje do lansiranja", "Popis naših tokena, zajednički trezor (tko je "
                   "koliko uplatio), generator s troškom lansiranja, paket za pump.fun, marketinški plan i "
                   "influenceri za suradnju, a nakon lansiranja brojke tokena i prijedlozi.", "Koristi sve što alat "
                   "već mjeri (KOL-ove, vrijeme objava, val poziva) za naš token; ključeve nikad ne drži."),
    "/learn": ("Što alat uči iz ishoda", "Skok po klasi, koliko koji signal pomaže, udio skokova po rasponu vrijednosti, parovi signala, "
               "povijest automatskih promjena težina, propušteni tokeni.", "Zatvara krug: ishodi iz Pregleda i Demo tradinga "
               "mijenjaju težine kojima skener ocjenjuje sutra."),
    "/criteria": ("Pravila i težine, uživo iz koda", "Svaki prag i težina po modulu: eventi, DexScreener, klase i razine, hype, "
                  "rug filter, walleti, confidence, demo.", "Referenca: kad te zanima zašto je broj takav kakav jest."),
    "/trziste": ("Što pokreće kripto tržište", "Sljedeći važni datumi, službene vijesti, što je bilo nakon sličnih "
                 "događaja i vijesti po valuti.",
                 "To je mjerenje prošlosti: ne govori kamo cijena ide i ne mijenja trgovanje."),
    # 8.12. (USKLADI-IZBORNIK): the home page's names; the result in words, no scale or formula
    "/market": ("Launchpadi u brojkama", "Promet pump.funa i ostalih launchpada po danima: koliko se trgovalo zadnjeg "
                "punog dana, koji je launchpad najveći i kako se tjedan mijenja.",
                "Isti podaci kao na javnoj stranici o launchpadima."),
    "/provjera-ruga": ("Provjera ruga s izmjerenom točnošću", "Koliko je tokena koje je provjera ruga označila "
                       "rizičnima stvarno palo, prema svim provjerenima, i zadnje provjere.",
                       "Ista provjera stoji na stranici svakog tokena; ovdje se vidi koliko je točna."),
    "/analitika": ("Kako nas ljudi nalaze na Googleu", "Klikovi, prikazi, CTR i prosječna pozicija iz Google Search "
                   "Consolea, upiti blizu vrha, najjače stranice, zemlje i uređaji.", "Pokazuje koje javne stranice "
                   "rade i koje vrijedi poboljšati; podaci kasne oko 2 dana."),
    "/usage": ("Koliko trošimo i gdje curi", "Helius krediti i Apify dolari po modulu, dnevno i mjesečno, upozorenja.",
               "Čuvar budžeta za slojevitu analizu: skupe razine T2/T3 žive unutar ovih limita."),
    "/outputs": ("Pisani izvještaji modula", "Markdown datoteke koje moduli pišu u output/ (kalendar, dex, rug, demo).",
                 "Sirovi izlaz za provjeru; sve bitno iz njih je i u bazama i na stranicama."),
    "/dugorocno": ("Sigurniji sloj: preživjeli i oživljeni tokeni", "Stariji tokeni koji se oporavljaju od padova i rastu s "
                   "tržištem (uzor Fartcoin i Useless) i stari tokeni koji se bude, s ocjenom, razlozima i demo portfeljem "
                   "usporedno sa SOL-om.", "Odvojeno od lova na nove tokene: drugi izvori, drugi horizont (tjedni i mjeseci), "
                   "vlastito učenje na povijesti cijena."),
    "/strategije": ("Koji izvor kupnji zarađuje", "Pet demo računa po $1000: praćeni novčanici, KOL pozivi, izbor alata, "
                    "mix (dva izvora se slažu) i nasumična kontrola, svi s istim pravilima izlaza.", "Mjeri koji izvor "
                    "ulaza vrijedi najviše; rezultat ide u učenje."),
    "/kol-test": ("Isplati li se ući odmah na KOL poziv", "Odvojena 7-dnevna demo knjiga: $50 na svaki svjež poziv KOL-a "
                  "(X, Telegram, KOL novčanici), koliko daleko i koliko brzo token ode, pad prije toga i što bi zaradio "
                  "izlaz na +20, +30, +40 ili +50%.", "Samo mjerenje: ne miješa se s glavnim demo tradingom i bot iz nje "
                  "ne uči; rezultat pokazuje koje KOL-ove i koje izlaze vrijedi uključiti u glavnu strategiju."),
    "/kol": ("Tko zove tokene i što se nakon toga dogodi", "KOL-ovi i influenceri s X-a, njihovi pozivi s linkovima, "
             "pomak cijene i volumena poslije, grupe koje zovu zajedno, moć poziva.", "Signal koordiniranog poziva u hype ocjeni "
             "i izvor rotacijskih dev walleta."),
}


@functools.lru_cache(1)
def izbornik_znak():
    """A short mark of the menu a page was built with (<meta name=izb>): a copy kept on disk from before a deploy that changed
    the menu has another one, and run_ui builds the light pages again without waiting for a visitor."""
    return hashlib.sha256((repr((PET, RED, VIEW_ROLE)) + sve_html()).encode()).hexdigest()[:10]


def bottom_item(path):
    """href of the phone-bar tab that is lit for this path (a detail page lights its core feature)."""
    return top_of(path)


def _alt(top, pet=None):
    """Where the menu item `top` leads for the basic role when its own page asks for more (league/roles.PAGES): the
    first page under it that every role may open, or None. Tržište (/trziste, friends and admins) leads the basic role
    to Launchpadi (/market), so the menu has five items for every role."""
    from league import roles
    if roles.PAGES.get(top) != "prijatelj":
        return None
    return next((h for h in dict(stablo(pet)).get(top, []) if roles.PAGES.get(h) is None), None)


def _item(top, inner, on, extra="", pet=None):
    """One menu item as a link: the page itself, and for an item the basic role cannot open a second link (class
    r-osn, shown only to that role) to the page _alt names."""
    cls = " ".join(x for x in ("on" if on else "", extra) if x)
    alt = _alt(top, pet)
    out = f'<a href="{top}" class="{(cls + _role_cls(top)).strip()}">{inner}</a>'
    if alt:
        out += f'<a href="{alt}" class="{(cls + " r-osn").strip()}">{inner}</a>'
    return out


# 25.12. (upozorenja/centar.py): the bell. Pages are cached and the same for everyone, so it is written hidden and one small
# request after the page has loaded shows it with this user's number; the answer is kept 2 minutes per tab, no polling.
# Double quotes only: ui/i18n.js reads single-quoted strings as words.
ZV_CSS = (".zv{flex:none;position:relative;width:44px;height:44px;margin-left:auto;display:grid;place-items:center;color:var(--fg);"
          "border-radius:50%}.zv[hidden]{display:none}.zv:hover{background:var(--soft)}.zv svg{width:23px;height:23px;fill:none;"
          "stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.zv b{position:absolute;top:3px;right:1px;"
          "min-width:18px;height:18px;padding:0 4px;box-sizing:border-box;border-radius:9px;background:#dc2626;color:#fff;font-size:11px;"
          "line-height:18px;font-weight:700;text-align:center}.zv b:empty{display:none}.srch input:placeholder-shown{text-overflow:ellipsis}"
          "@media(max-width:700px){.zv{margin:0 -6px 0 -8px}.srch input{padding-right:4px;letter-spacing:-.01em}}")
ZV_JS = ("(function(){var z=document.querySelector(\".zv\");if(!z||!window.fetch)return;var b=z.querySelector(\"b\"),l=z.title,"
         "k=\"zv\"+((/(^|; )cb_csrf=(\\w{8})/.exec(document.cookie)||[])[2]||\"\"),s=null;try{s=sessionStorage}catch(e){}"
         "function put(n){z.hidden=n===false;b.textContent=n||\"\";z.setAttribute(\"aria-label\",n?l+\" (\"+n+\")\":l)}"
         "function kes(n){try{s.setItem(k,JSON.stringify([Date.now(),n]))}catch(e){}}"
         "window.zvBroj=function(n){put(n);kes(n)};"
         "try{var o=JSON.parse(s.getItem(k));if(o){put(o[1]);if(Date.now()-o[0]<12e4)return}}catch(e){}"
         "function go(){fetch(\"/obavijesti/broj\",{credentials:\"same-origin\"}).then(function(r){return r.ok?r.json():{n:false}})"
         ".then(function(j){window.zvBroj(j.n)}).catch(function(){})}"
         "function cekaj(){window.requestIdleCallback?requestIdleCallback(go,{timeout:3000}):setTimeout(go,300)}"
         "document.readyState===\"complete\"?cekaj():addEventListener(\"load\",cekaj)})();")


def zvono():
    """The bell of the top bar, "" while the notification centre is off."""
    if _upz.centar_nacin() == "off":
        return ""
    return ('<a class=zv href="/obavijesti" title="Obavijesti" aria-label="Obavijesti" hidden>'
            + _SVG.format('<path d="M6 16v-5a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2.2 2.2 0 0 0 4 0"/>') + '<b></b></a>')


def bottom_bar(path, cur=None, pet=None):
    """Phone bar: Početna (25.12., vlasnik: "dodati dolje stavku, naslovna stranica ili pregled"; the same page as the logo
    in the top bar), then the five items of the menu (PET), the same for every role. A page lights the item it lives under
    (top_of). The dot on Račun (class nd) shows while "Što je novo" has an entry
    the user has not opened (ADMIN_JS, html.novo)."""
    bcur, novi = top_of(path, pet), pet == PET_NOVI
    out = [_item("/pregled", f'<span class="bi">{IKONE["/pregled"]}</span>{_ime("/pregled", pet) if novi else "Početna"}', path == "/pregled")]
    for h, i, t in [(h, _za(pet, "IKONE").get(h, MORE_ICON), _ime(h, pet)) for h in pet] if novi else BOTTOM:
        nd = " nd" if h == PET[-1] else ""
        out.append(_item(h, f'<span class="bi{nd}">{i}</span>{t}', h == bcur, pet=pet))
    return "<nav class=bbar aria-label='Brzi izbornik'>" + "".join(out) + "</nav>"


def _red_za(path, pet=None):
    """(the item whose row the page gets, the address lit in it or None, is it one of the row's own pages), (None, None, False)
    for a page without a row. A detail page (a token, a wallet, an account) gets its list's row with nothing lit; only the page of a
    project lights Projekti, the link of the row it was opened from (in the new menu the link of the list it belongs to, when that is a view)."""
    redovi = _za(pet, "RED")
    for top, links in redovi.items():
        hrefs = [h for h, _n in links]
        if path == top or path in hrefs:
            o = OTVOREN.get()
            if pet == PET_NOVI and o in NOVI["UZ"]:
                return top, NOVI["UZ"][o], False
            if o not in hrefs or not (o.startswith(path) or pet == PET_NOVI):
                o = next((h for h in hrefs if h.partition("#")[0] == path), None)
            return top, o, True
    if pet == PET_NOVI:
        top, lista = top_of(path, pet), next((h for pre, h in NAV_PREFIX.items() if path.startswith(pre)), None)
        return (top, lista if lista in dict(redovi[top]) else None, False) if top in redovi else (None, None, False)
    if path in JOS:
        return "/tokens", JOS_ID, True
    for pre, top in (*NAV_PREFIX.items(), *POD_PREFIX):
        if top in RED and (path == pre or path.startswith(pre.rstrip("/") + "/")):
            return top, "/projekti" if path.startswith("/projekti/") else None, False
    return None, None, False


def red(path, pet=None):
    """The row of views under the top bar: on the pages of an item it stays in reach while scrolling, on a detail page it is at
    the top only. "" on Pregled, on Račun (itself a list) and the pages under it (nazad), on the search and the login."""
    top, lit, svoja = _red_za(path, pet)
    if not top:
        return ""
    a = "".join(f'<a href="{h}" class="{(("on" if h == lit else "") + (VIEW_ROLE.get(h) or _role_cls(h.partition("#")[0].partition("?")[0]))).strip()}"'
                + (f' aria-current="{"page" if svoja else "true"}"' if h == lit else "") + f">{esc(n)}</a>" for h, n in _za(pet, "RED")[top])
    if pet == PET_NOVI:
        return f'<div class="ek-r{"" if svoja else " mir"}"><nav class=ek-red aria-label="Sekcije stranice">{a}</nav></div>'
    if top == "/tokens":
        a += (f'<button type=button data-sve={JOS_ID} aria-haspopup=dialog{" class=on" if lit == JOS_ID else ""}>Još'
              + _SVG.format('<path d="M6 9l6 6 6-6"/>') + "</button>")
    return f'<nav class="ms-red{"" if svoja else " mir"}" aria-label="{esc(strana(top)["name"])}">{a}</nav>'


def nazad(path):
    """"‹ Račun" on top of every page listed on Račun (25.12.: the only way back was the bottom bar); a page deeper inside one
    of them has its own way back."""
    listed = {h for h in dict(stablo())[PET[-1]]} | {p["href"] for s, items in SECTIONS if s in ADMIN for p in items} | {p["href"] for p in VLASNIK}
    return ('<a class=ms-nat href="/racun" aria-label="Natrag na Račun">Račun</a>' if PET[-1] == "/racun" and path in listed else "")


# 25.12. (vlasnik: "da u svakom trenutku mogu doći do najvažnijih informacija"): the overview, one tap from every screen:
# the button "Izbornik" in the top bar opens this list. Static links, no request, no number or time in it, so it cannot
# go stale. A group holds 3 to 6 links, Tržište nine; the page's own rule (league/roles.PAGES) hides a link from a role that cannot
# open it. The four main groups come first: they fit the first screen of a small phone.
PREGLED_SVEGA = (
    ("Tržište", (("/trziste", "Stanje sada"), ("/projekti", "30 projekata"), ("/trziste?v=prognoza", "Prognoza"), ("/projekti#datumi", "Datumi projekata"),
                 ("/trziste?v=top30", "30 najvećih valuta"), *((("/trziste?v=prihodi", "Projekti s prihodom"),) if PRIHODI else ()),
                 ("/trziste?v=makro", "Makro"), ("/trziste?v=makro#g-likv", "Likvidacije"), ("/trziste?v=vijesti", "Vijesti i datumi"),
                 ("/market", "Meme tržište"))),
    ("Tokeni koje pratimo", (("/tokens?t=najveci", "Top 20"), ("/tokens?t=raspon", "Blizu dna raspona"), ("/tokens?t=skok", "Skočili nedavno"),
                             ("/provjera-ruga", "Provjera ruga"), ("/ocjena-kvalitete", "Ocjena kvalitete"), ("/strategije", "Strategije"))),
    ("Influenceri", (("/kol#ljestvica", "Ljestvica"), ("/kol#pozivi", "Zadnji pozivi"), ("/kol#makro", "Makro influenceri"))),
    ("Novčanici", (("/wallets", "Rani kupci"), ("/wallets?v=aktivnost", "Aktivnost"), ("/wallets?v=svi", "Svi novčanici"),
                   ("/osobe", "Osobe"))),
)
JOS_ID = "sve-vise"
# the pages that light "Još" of the row of Tokeni, a button that opens the overview at their group
_TOK = dict(PREGLED_SVEGA)["Tokeni koje pratimo"]
JOS = tuple(h for h, _n in _TOK if h not in dict(RED["/tokens"]))
# 28.12.: what the new menu (PET_NOVI) has of its own. The influencers and the wallets are views of Memecoini, the macro influencers one of Tržište. 29.12.: a page is called
# the same wherever it is named (ui/ekran.IMENA), and the overview says whose activity and whose calls it lists
NOVI = {
    "IMENA": {"/pregled": "Danas", "/projekti": "Coini", "/tokens": "Memecoini", "/market": "Meme tržište", "/projekti#datumi": "Datumi coina"},
    "OPIS": {"/pregled": "Kako je prošao dan: Bitcoin, veliki coini, raspon za sedam dana i što dolazi.",
             "/trziste": "Kako stoje Bitcoin i veliki coini, koliko daleko cijena može, važni datumi i vijesti.",
             "/projekti": "Veliki coini: što je cijena radila jučer, što dolazi i tko stoji iza njih.",
             "/trziste?v=prognoza": "Između kojih bi dviju cijena veliki coini mogli biti za 7 dana.",
             "/projekti#datumi": "Što dolazi kod velikih coina: otključavanja, nadogradnje, glasanja, sudovi."},
    "IKONE": {**IKONE, "/projekti": IKONE["/tokens"], "/tokens": _SVG.format('<circle cx="12" cy="12" r="8"/><path d="M8.800 14.200a4 4 0 0 0 6.400 0"/><path d="M9.300 9.800v.01M14.700 9.800v.01"/>')},
    "POD": {**POD, "/trziste": (), "/tokens": (*POD["/tokens"], "/market")},
    "POD_PREFIX": (("/kol-makro", "/trziste"), ("/projekti", "/projekti"), *POD_PREFIX),
    "RED": {
        "/trziste": (*(x for x in RED["/trziste"] if x[0] not in ("/projekti", "/trziste?v=analiza")), ("/kol#makro", "Raspoloženje"), ("/trziste?v=nauceno", "Naučeno")),
        "/tokens": (*RED["/tokens"], ("/kol", "Influenceri"), ("/wallets", "Novčanici"), ("/provjera-ruga", "Provjera ruga"), ("/market", "Meme tržište")),
    },
    "UZ": {"/trziste?v=analiza": "/trziste?v=nauceno"},      # 29.12.: a view without a link in the row lights the one at whose foot it stands
}
NOVI["PREGLED_SVEGA"] = (
    ("Tržište", (*NOVI["RED"]["/trziste"], ("/trziste?v=analiza", "Analiza"), ("/trziste?v=makro#g-likv", "Likvidacije"))),
    ("Coini", (("/projekti", "30 velikih coina"), ("/projekti#datumi", "Datumi coina"))),
    ("Memecoini", (*NOVI["RED"]["/tokens"], ("/kol#pozivi", "Zadnji pozivi influencera"), ("/wallets?v=aktivnost", "Aktivnost novčanika"), ("/wallets?v=svi", "Svi novčanici"),
                   ("/osobe", "Osobe iza novčanika"), ("/ocjena-kvalitete", "Ocjena kvalitete"), ("/strategije", "Strategije"))),
    ("Račun", ((("/obavijesti", "Obavijesti"),) if CENTAR else ()) + (("/postavke", "Postavke"), ("/vodic", "Vodič"), ("/novo", "Što je novo"))),
)
ZOVE = {n: h for h, n in NOVI["IMENA"].items() if h in PET_NOVI} | {_STR[h]["name"]: h for h in PET_NOVI if h not in NOVI["IMENA"]}      # {name of an item: its address}
# what the glossary says more of these pages in the new look (INTRO of the old one tells of a first screen and a menu that are gone)
NOVI["INTRO"] = {
    "/pregled": ("Prvo što vidiš nakon prijave", "Jedna rečenica o danu, cijena Bitcoina, veliki coini kao točke, raspon za sedam dana, sljedeći važan datum i memecoini. Ostalo je pod „Prikaži sve”.",
                 "Odavde ideš na Tržište, Coine i Memecoine."),
    "/trziste": ("Kako stoji kripto tržište", "Stanje sada, raspon za sedam dana, 30 najvećih, makro, vijesti i datumi, raspoloženje i što smo naučili.",
                 "Kaže što je bilo i koliko daleko cijena može; kamo će, ne znamo."),
    "/projekti": ("Je li se pomaknulo cijelo tržište ili samo jedan coin", "Cijena i pomak zadnjeg gotovog dana, datumi koji dolaze, a na stranici svakog coina i njegova godina, raspon za sedam dana i "
                  "tko stoji iza projekta.", "Opisuje što je bilo; kamo će cijena, iz toga se ne vidi."),
    "/racun": ("Tvoj račun i sve oko njega", "Postavke, obavijesti, vodič, novosti i pretplata; odjava je na dnu.", "Zadnja stavka izbornika."),
    "/novo": ("Dnevnik promjena", "Svaka nova mogućnost i popravak, s datumom.", "Kad se nešto doda, uz Račun se pojavi točkica."),
}
SVE_GUMB = ("<button type=button class=izb data-sve aria-haspopup=dialog>"
            + _SVG.format("".join(f'<rect x="{x}" y="{y}" width="6.5" height="6.5" rx="1.5"/>' for y in (4, 13.5) for x in (4, 13.5)))
            + "Izbornik</button>")


def sve_html(pet=None):
    """The overview as a native <dialog>: Esc and "Zatvori" close it, the focus stays in it and returns to the button."""
    def link(href, name):
        cls = (VIEW_ROLE.get(href) or _role_cls(href.partition("#")[0].partition("?")[0])).strip()
        return f'<li{f" class={cls}" if cls else ""}><a href="{href}">{esc(name)}</a></li>'
    groups = "".join(f"<section{f' id={JOS_ID} tabindex=-1' if links is _TOK else ''}><h3>{esc(name)}</h3>"
                     f"<ul>{''.join(link(*x) for x in links)}</ul></section>" for name, links in _za(pet, "PREGLED_SVEGA"))
    return ("<dialog class=sve id=sve aria-labelledby=sve-h><div class=sve-g><h2 id=sve-h class=nosec tabindex=-1 autofocus>Izbornik</h2>"
            f"<button type=button data-sve-x>Zatvori</button></div><div class=sve-t>{groups}</div></dialog>")


SVE_CSS = """
.izb{flex:none;min-width:52px;height:46px;margin-left:auto;padding:0 2px;border:0;background:none;color:var(--fg);font-size:11px;font-weight:600;
 line-height:1.1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;border-radius:10px}
.zv:not([hidden])+.izb{margin-left:0}
.izb svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.8}
.izb:focus-visible,.sve a:focus-visible,.sve-g button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
dialog.sve{border:0;padding:0;margin:0;width:100%;max-width:none;height:100dvh;max-height:none;background:#fff;color:var(--fg);
 overscroll-behavior:contain}
dialog.sve::backdrop{background:rgba(11,18,32,.45)}
.sve-g{position:sticky;top:0;z-index:1;display:flex;align-items:center;justify-content:space-between;padding:5px 6px 5px 16px;
 background:#fff;border-bottom:1px solid var(--line)}
.sve-g h2{font-size:20px;margin:0;padding:0;border:0;outline:0}
.sve-g button{min-height:44px;padding:0 12px;border:0;background:none;color:var(--acc);font-size:16px;font-weight:600}
.sve-t{padding:0 16px calc(28px + env(safe-area-inset-bottom,0px))}.sve h3{font-size:14px;font-weight:600;color:var(--mut);margin:10px 0 0}
.sve ul{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:1fr 1fr;column-gap:16px}
.sve li{margin:0;border-bottom:1px solid var(--line)}
.sve section{scroll-margin-top:56px;outline:0}.sve section:focus h3{color:var(--acc)}
.sve a{display:flex;align-items:center;min-height:44px;color:var(--fg);text-decoration:none;font-size:16px;line-height:1.25}
.sve a[aria-current]{color:var(--acc);font-weight:600}
@media(max-width:1000px){html:has(dialog.sve[open]){overflow:hidden}}
@media(max-width:359px){.sve ul{column-gap:12px}.sve a{font-size:15px}}
@media(min-width:701px){dialog.sve{margin:auto;width:min(960px,calc(100% - 40px));height:fit-content;max-height:86vh;border-radius:22px}
 .sve-g{padding:10px 14px 10px 24px}.sve-t{padding:6px 24px 26px;display:grid;grid-template-columns:1fr 1fr;column-gap:36px}}
@media(min-width:1001px){.sve-t{grid-template-columns:repeat(4,1fr);column-gap:32px}.sve ul{grid-template-columns:1fr}.sve a:hover{color:var(--acc)}
 .izb{flex-direction:row;font-size:14px;gap:8px;padding:0 14px;border:1px solid var(--line);border-radius:12px;height:42px}}
"""
# a tap on a link closes it too: a link to the page the reader is on (/kol#makro) loads nothing, and "Back" must not bring
# the open list again. The link of the page the reader is on is marked: /tokens opens as its first view, and the page of a project belongs to
# the list of projects. Double quotes only: ui/i18n.js reads single-quoted strings as words
SVE_JS = ("(function(){var d=document.getElementById(\"sve\");if(!d||!d.showModal)return;"
          "document.querySelectorAll(\"[data-sve]\").forEach(function(b){b.addEventListener(\"click\",function(){"
          "var l=location,p=l.pathname,pr=p.indexOf(\"/projekti/\")===0,"
          "u=l.origin+(pr?\"/projekti\":p+(p===\"/tokens\"&&!l.search?\"?t=najveci\":l.search)+l.hash);"
          "d.querySelectorAll(\"a\").forEach(function(a){if(a.href===u)a.setAttribute(\"aria-current\",pr?\"true\":\"page\");"
          "else a.removeAttribute(\"aria-current\")});d.showModal();d.scrollTop=0;"
          "var g=document.getElementById(b.getAttribute(\"data-sve\"));if(g){g.scrollIntoView();g.focus({preventScroll:true})}})});"
          "d.addEventListener(\"click\",function(e){if(e.target===d){var r=d.getBoundingClientRect();"
          "if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close()}"
          "else if(e.target.closest(\"a,[data-sve-x]\"))d.close()})})();")


BAR_CSS = """
/* 10.11. (Jure, prijedlog 3.5): no ☰ (the bottom bar does its job); 8.12. (IZBORNIK): five items, the fifth is Račun */
.menu-btn{display:none!important}
.bbar .on{color:var(--acc)}
.side .sec-c+a.set{border-top:0;margin-top:8px}
.side .sec-c+a.pub{margin-top:16px}
/* 8.12. (IZBORNIK): an item the basic role cannot open has a second link only that role sees */
.r-osn{display:none!important}html.r-osnovni .side a.r-osn,html.r-osnovni .bbar a.r-osn{display:flex!important}
/* the row of views of a menu item (red): it wraps, it never scrolls sideways */
.ms-red{position:sticky;top:60px;z-index:25;display:flex;flex-wrap:wrap;gap:2px;margin:8px -4px 14px;padding:3px;border-radius:13px;
 background:var(--soft);box-shadow:0 0 0 7px var(--bg)}
.ms-red.mir{position:static;box-shadow:none}main>.ms-red~h1{margin-top:18px}
.ms-red a,.ms-red button{flex:1 0 auto;min-height:44px;padding:0 5px;box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;
 border:0;border-radius:10px;background:none;color:var(--fg);font-family:inherit;font-size:14px;font-weight:500;line-height:1.2;text-decoration:none;white-space:nowrap}
.ms-red .on{background:var(--fg);color:#fff;font-weight:600}
.ms-red a:focus-visible,.ms-red button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.ms-red svg{width:12px;height:12px;margin-left:3px;fill:none;stroke:currentColor;stroke-width:2.2}
main:has(>.ms-red:not(.mir)) [id]{scroll-margin-top:125px}
.ms-nat{display:inline-flex;align-items:center;gap:7px;min-height:44px;color:var(--acc);font-size:16px;text-decoration:none}
.ms-nat::before{content:"";width:8px;height:8px;margin-left:3px;border:solid var(--acc);border-width:0 0 2px 2px;transform:rotate(45deg)}
/* seven views (Tržište, 27.12.): still one row on a phone from 360 px on, two below that */
@media(max-width:700px){.ms-red{top:56px}.ms-red:has(>:nth-child(7)){gap:0}.ms-red:has(>:nth-child(7)) a{padding:0 3px;font-size:13.5px}}
@media(max-width:379px){.ms-red:has(>:nth-child(7)) a{padding:0 2px;font-size:12.5px}}
@media(max-width:359px){.ms-red:has(>:nth-child(5)){display:grid;grid-template-columns:repeat(3,1fr)}.ms-red:has(>:nth-child(7)){grid-template-columns:repeat(4,1fr)}.ms-red a,.ms-red button{min-height:40px}
 main:has(>.ms-red:not(.mir)) [id]{scroll-margin-top:165px}}
@media(min-width:1001px){.ms-red{width:max-content;margin-left:0}.ms-red a,.ms-red button{padding:0 18px;font-size:15px;min-height:40px}
 .ms-red a:hover,.ms-red button:hover{background:#fff}.ms-red .on:hover{background:var(--fg)}}
html.adm .nadm{display:none!important}
/* a row to a public page: its Croatian and its English address are both in the page, the page's language shows one */
html[lang=en] a.l-hr,html:not([lang=en]) a.l-en{display:none!important}
.ms-grp a.l-hr+a.l-en{border-top:0}.ms-grp a+a.l-hr+a.l-en{border-top:1px solid var(--line)}
html.adm .bbar a.adm-only{display:flex!important}
.bbar .bi.nd{position:relative}
html.novo .bbar .bi.nd::after{content:"";position:absolute;top:1px;right:-3px;width:8px;height:8px;border-radius:50%;background:var(--acc)}
.side .sec-c .vd{position:relative}
.side .sec-c svg{width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
html.novo .side .sec-c .vd::after{content:"";position:absolute;top:2px;right:-11px;width:8px;height:8px;border-radius:50%;background:var(--acc)}
/* the "Račun" page (ui/racun.py; before 8.12. the "Više" page): groups of rows on a soft page, like iOS settings */
body:has(.ms-vise){background:var(--soft)}
.ms-vise .ms-gt{font-size:15px;font-weight:600;color:var(--mut);margin:26px 4px 8px}
.ms-vise .ms-gn{font-weight:400}
.ms-grp a.ms-quiet{font-size:15px;color:var(--mut)}
.ms-grp .ms-gl{margin:0;padding:12px 16px;font-size:14px;color:var(--mut);line-height:1.4;border-bottom:1px solid var(--line)}
.ms-grp{background:#fff;border-radius:14px;overflow:hidden}
.ms-grp a{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:50px;padding:0 16px;font-size:17px;color:var(--fg);text-decoration:none}
html.adm .ms-grp a.adm-only{display:flex!important}
.ms-grp a+a{border-top:1px solid var(--line)}
.ms-grp a:hover{background:#fafbfd}
.ms-grp .r{display:flex;align-items:center;gap:10px;color:var(--mut);font-size:15px}
.ms-grp .new{color:var(--acc);font-weight:500;display:none}html.novo .ms-grp .new{display:inline}
.ms-grp .out{color:var(--bad)}
.ms-vise .ms-cols{display:block}
.ms-vise .ms-note{font-size:13px;color:var(--mut);margin:22px 4px 0;line-height:1.45}.ms-vise .ms-note a{color:var(--acc)}
@media(min-width:1001px){.ms-vise .ms-cols{display:grid;grid-template-columns:1fr 1fr;column-gap:24px;align-items:start}
 .ms-grp a.m-only,html.adm .ms-grp a.m-only{display:none!important}.ms-grp a.m-only:first-child+a{border-top:0}}
"""


def _vrow(href, label, right="", cls=""):
    """One row of the "Račun" page (ui/racun.py): name left, optional note and a chevron right."""
    c = (cls + _role_cls(href)).strip()
    ca = f' class="{c}"' if c else ""
    return f'<a href="{href}"{ca}>{esc(label)}<span class=r>{right}<span class=ms-chev></span></span></a>'


# The row of four links on top of Pregled (8.12., USKLADI-IZBORNIK; ui/pocetna.page puts it under the open real-money
# line and above the fresh blocks): small pills that wrap to two lines on a 390 px phone
CETIRI_CSS = ("<style>.pg-4{display:flex;flex-wrap:wrap;gap:6px 8px;margin:14px 0 0}.pg-4 a{display:inline-flex;"
              "align-items:center;padding:5px 12px;border:1px solid var(--line);border-radius:999px;background:var(--card);"
              "color:var(--fg);font-size:14px;line-height:1.3;font-weight:600;text-decoration:none;white-space:nowrap}"
              ".pg-4 a:hover{border-color:var(--acc);color:var(--acc)}</style>")


def cetiri_links():
    """The home page's four data sets as one row of links, in its order and with its names (CETIRI). Every role may
    open all four (none of them is in league/roles.PAGES), so the cached page is the same for everyone."""
    return (CETIRI_CSS + '<nav class=pg-4 aria-label="Četiri skupa podataka">'
            + "".join(f'<a href="{p["href"]}">{esc(p["name"])}</a>' for p in CETIRI) + "</nav>")


CSS = """
button.sm{padding:2px 7px;font-size:12px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg);cursor:pointer}
button.sm:hover{border-color:var(--acc);color:var(--acc)}.nw{white-space:nowrap}
/* landing palette (ui/landing.py, ui/loginpage.py): always light, same colours everywhere */
:root{--bg:#fff;--soft:#f6f7fb;--card:#fff;--fg:#0b1220;--mut:#5b6474;--line:#e8ebf2;--line2:#cfd5e1;--acc:#4f46e5;--acc2:#0fb5a0;
--good:#16a34a;--warn:#d97706;--bad:#dc2626;--goodbg:#ecfdf5;--warnbg:#fffbeb;--badbg:#fef2f2;--bar:#4f46e5;--good-t:#15803d;--warn-t:#b45309;
/* 25.12.: --good / --warn are for dots, bars and charts (3.2:1 on white); words and numbers take --good-t / --warn-t (5:1) */
color-scheme:light}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}
.intro{background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:0 0 14px;font-size:14px}
main{max-width:1400px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:8px 0 4px}h2{font-size:16px;margin:24px 0 8px}h3{font-size:14px;margin:16px 0 6px}
.mut{color:var(--mut)}.tdesc{color:var(--mut);font-size:13px;margin:4px 0 8px;padding-left:8px;border-left:3px solid var(--line)}.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:10px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 14px}
.stat .v{font-size:22px;font-weight:600}.stat .l{color:var(--mut);font-size:12px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:900px){.two{grid-template-columns:1fr}}
.tw{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%}th,td{padding:6px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;white-space:nowrap}
td.wrap,th.wrap{white-space:normal;min-width:220px}th{font-size:12px;color:var(--mut);font-weight:600;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--card)}
table.s th::after{content:' ⇅';opacity:.35;font-size:11px}table.s th:hover{color:var(--fg)}table.s th[data-asc='1']::after{content:' ▲';opacity:1;color:var(--acc)}table.s th[data-asc='0']::after{content:' ▼';opacity:1;color:var(--acc)}
tr:hover td{background:color-mix(in srgb,var(--acc) 5%,transparent)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
a{color:var(--acc)}code{font:12px ui-monospace,Menlo,monospace}
.b{display:inline-block;padding:1px 7px;border-radius:10px;font-size:12px;font-weight:600;border:1px solid var(--line)}
.b.good{color:var(--good-t,#15803d);background:var(--goodbg);border-color:transparent}.b.warn{color:var(--warn-t,#b45309);background:var(--warnbg);border-color:transparent}
.b.bad{color:var(--bad);background:var(--badbg);border-color:transparent}
.pos{color:var(--good-t,#15803d)}.neg{color:var(--bad)}
.bar{display:inline-block;height:8px;border-radius:4px;background:var(--line);width:120px;vertical-align:middle;overflow:hidden}
.bar i{display:block;height:100%;background:var(--bar)}
ul.r{margin:4px 0;padding-left:18px}ul.r li{margin:2px 0}li.good::marker{color:var(--good)}li.bad::marker{color:var(--bad)}li.warn::marker{color:var(--warn)}
.flt{margin:8px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
input,select{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:5px 8px;font:inherit}
pre{white-space:pre-wrap;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;font:12px/1.5 ui-monospace,Menlo,monospace;overflow-x:auto}
details summary{cursor:pointer;color:var(--acc)}
.xl{display:inline-flex;gap:5px;vertical-align:middle;margin-left:2px;flex-wrap:wrap}.xl a{display:inline-flex;align-items:center;gap:3px;opacity:.75;text-decoration:none}.xl a:hover{opacity:1}.xl img{width:14px;height:14px;border-radius:3px;display:block}td .xl{display:flex;margin:4px 0 0;min-width:150px}.xlb{gap:10px}.xlb a{opacity:1}
.cand{text-align:left;cursor:pointer;font:inherit;color:inherit;width:100%}.cand:hover{border-color:var(--acc)}
dialog#ev,dialog#strat-info{max-width:980px;width:calc(100% - 32px);max-height:88vh;border:1px solid var(--line);border-radius:10px;background:var(--bg);color:var(--fg);padding:0}dialog#strat-info{max-width:720px}
dialog#ev::backdrop,dialog#strat-info::backdrop{background:rgba(0,0,0,.45)}dialog#ev .bar2,dialog#strat-info .bar2{position:sticky;top:0;display:flex;justify-content:flex-end;padding:8px;background:var(--bg)}
dialog#ev .body,dialog#strat-info .body{padding:0 18px 18px}dialog#strat-info h3{margin:14px 0 6px;font-size:15px}dialog#strat-info p,dialog#strat-info li{line-height:1.45}tr.clk{cursor:pointer}
.tip{color:var(--acc);cursor:help;font-weight:400;font-size:12px}
#tipbox{position:fixed;z-index:50;max-width:300px;background:var(--fg);color:var(--bg);padding:7px 10px;border-radius:6px;font:12px/1.4 system-ui,sans-serif;white-space:normal;pointer-events:none;display:none;box-shadow:0 4px 14px rgba(0,0,0,.25)}.empty{color:var(--mut);padding:14px}

dialog#gl{max-width:620px;width:calc(100% - 24px);max-height:85vh;border:1px solid var(--line);border-radius:14px;background:var(--card);color:var(--fg);padding:0;box-shadow:0 12px 40px rgba(0,0,0,.3)}
dialog#gl::backdrop{background:rgba(0,0,0,.45)}dialog#gl .bar2{position:sticky;top:0;display:flex;justify-content:space-between;align-items:center;padding:8px 12px;background:var(--card);border-bottom:1px solid var(--line)}
dialog#gl .bar2 button{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:5px 10px;font:inherit;cursor:pointer}
dialog#gl .body{padding:6px 18px 18px;font-size:15px;line-height:1.55}dialog#gl h3{font-size:18px;margin:6px 0 6px}
.gl-cat{font-size:12px;color:var(--mut);margin-top:10px}.gl-short{font-weight:600}.gl-here{background:var(--bg);border-radius:8px;padding:8px 10px;margin:8px 0;font-size:14px}
.gl-ex{border-left:3px solid var(--acc);padding:4px 10px;margin:10px 0;font-size:14px;overflow-wrap:anywhere}.gl-where,.gl-rel{margin:8px 0;font-size:14px}
.gl-chip{display:inline-block;border:1px solid var(--line);border-radius:999px;padding:1px 9px;margin:2px 2px 2px 0;text-decoration:none;font-size:13px}
.tip{display:inline-block;min-width:18px;text-align:center}
.gl-top input{width:100%;max-width:560px;font-size:16px;padding:9px 12px;border-radius:10px}
.gl-cats{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}.gl-cats a{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:4px 11px;text-decoration:none;font-size:13px}
.gl-term{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 16px;margin:8px 0;scroll-margin-top:80px}
.gl-term h3{margin:4px 0}.gl-term p{margin:6px 0}.gl-term.hl{border-color:var(--acc);box-shadow:0 0 0 2px color-mix(in srgb,var(--acc) 25%,transparent)}
.gl-a{margin-left:6px;opacity:.3;text-decoration:none;font-weight:400}.gl-al{font-size:12px}
/* design pass 2026-10-31: calmer surfaces, clear hierarchy */
body{font:14.5px/1.5 Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
main{padding:20px 20px 48px}
h1{font-size:24px;font-weight:700;letter-spacing:-.02em;margin:6px 0 10px}
h2{font-size:18px;font-weight:650;letter-spacing:-.01em;margin:36px 0 4px;padding-top:4px}
h2 .tip,h3 .tip{font-size:13px}h3{font-size:14.5px;margin:18px 0 8px}
.lead{color:var(--mut);margin:0 0 12px;font-size:14px}
.card,.stat,.tw,.intro,pre{border-radius:12px;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.card{padding:14px 16px}.stat{padding:12px 16px}.stat .v{font-size:24px;font-weight:650;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.stat .l{font-size:12.5px}.grid{gap:12px}
.intro{border-left:3px solid var(--acc);padding:8px 14px;font-size:13.5px;margin:0 0 16px}
.intro summary{color:var(--fg);list-style:none}.intro summary::-webkit-details-marker{display:none}
.intro summary::after{content:' ▾';color:var(--mut)}.intro[open] summary{margin-bottom:6px}
details>summary{padding:4px 0}main>details{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 16px}
.cand{transition:border-color .15s,box-shadow .15s}.cand:hover{box-shadow:0 4px 14px rgba(16,24,40,.08)}
.b{border-radius:999px}th{text-transform:none;letter-spacing:.01em}
.gt .l{font-weight:600;color:var(--fg);font-size:13px}.spark{display:block;margin-top:4px;overflow:visible}
.spark rect:hover{fill-opacity:1}.gtg{grid-template-columns:repeat(4,minmax(0,1fr))}@media(max-width:1000px){.gtg{grid-template-columns:repeat(2,minmax(0,1fr))}}
.spark-ax{display:flex;justify-content:space-between;font-size:11px}
@media(max-width:700px){h2{font-size:16px;margin-top:26px}main>details{padding:8px 12px}.gt .v{font-size:18px}.gt{padding:10px}.spark{height:40px}}
"""

JS = """
(()=>{const box=document.createElement('div');box.id='tipbox';document.body.appendChild(box);
 const show=el=>{box.textContent=el.dataset.tip;box.style.display='block';const r=el.getBoundingClientRect();
  box.style.left=Math.max(8,Math.min(innerWidth-box.offsetWidth-8,r.left-20))+'px';
  box.style.top=(r.bottom+6+box.offsetHeight>innerHeight?r.top-box.offsetHeight-6:r.bottom+6)+'px'},hide=()=>box.style.display='none';
 document.addEventListener('mouseover',e=>{const t=e.target.closest('.tip');t?show(t):hide()});
 document.addEventListener('focusin',e=>{const t=e.target.closest('.tip');if(t)show(t)});
 addEventListener('scroll',hide,true)})();
document.querySelectorAll('table.s').forEach(t=>{t.querySelectorAll('th').forEach(th=>th.onclick=e=>{if(e.target.closest('.tip'))return;
 const i=[...th.parentNode.cells].indexOf(th),b=t.tBodies[0],rows=[...b.rows],asc=th.dataset.asc==='0';t.querySelectorAll('th').forEach(x=>delete x.dataset.asc);th.dataset.asc=asc?'1':'0';
 const v=r=>{const c=r.cells[i];const s=c?(c.dataset.v??c.innerText):'';const n=parseFloat(s.replace(/[$,%+ ]/g,''));return isNaN(n)?s.toLowerCase():n};
 rows.sort((a,c)=>{const x=v(a),y=v(c);return (x>y?1:x<y?-1:0)*(asc?1:-1)});rows.forEach(r=>b.appendChild(r))})});
document.querySelectorAll('input[data-f]').forEach(inp=>inp.oninput=()=>{const q=inp.value.toLowerCase();
 document.querySelectorAll('#'+inp.dataset.f+' tbody tr').forEach(r=>r.style.display=r.innerText.toLowerCase().includes(q)?'':'none')});
"""


def esc(x):
    return html.escape("" if x is None else str(x))


NAV_CSS = """
header.top{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:14px;height:60px;padding:0 18px;
 background:color-mix(in srgb,var(--card) 90%,transparent);backdrop-filter:saturate(1.4) blur(8px);border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--fg);font-weight:750;font-size:17px;
 letter-spacing:-.02em;white-space:nowrap;min-width:214px}.brand svg{flex:none;display:block}
.srch{position:relative;flex:1;max-width:620px;margin:0}
.srch input{width:100%;padding:9px 38px 9px 36px;border-radius:10px;background:var(--bg);border:1px solid var(--line);font-size:14.5px}
.srch input:focus{outline:none;border-color:var(--acc);box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 18%,transparent);background:var(--card)}
.srch .si{position:absolute;left:11px;top:50%;transform:translateY(-50%);opacity:.55;font-size:14px;pointer-events:none}
.srch kbd{position:absolute;right:9px;top:50%;transform:translateY(-50%);font:11px ui-monospace,monospace;color:var(--mut);
 border:1px solid var(--line);border-radius:4px;padding:0 5px}
.sdrop{position:absolute;left:0;right:0;top:calc(100% + 6px);background:var(--card);border:1px solid var(--line);border-radius:12px;
 box-shadow:0 14px 36px rgba(16,24,40,.2);max-height:72vh;overflow:auto;padding:6px;z-index:40}
.sdrop .sh{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--mut);padding:8px 10px 4px}
.sdrop a{display:flex;gap:10px;align-items:center;padding:7px 10px;border-radius:8px;color:var(--fg);text-decoration:none;line-height:1.3}
.sdrop a>span:last-child{min-width:0}.sdrop a .mut{font-size:12px}.sdrop .ic{width:22px;text-align:center;flex:none;font-size:16px}
.sdrop a.sel,.sdrop a:hover{background:color-mix(in srgb,var(--acc) 10%,var(--card))}.sdrop a.all{color:var(--acc);font-weight:600}
.cta{display:inline-flex;align-items:center;gap:7px;padding:8px 15px;border-radius:999px;margin-left:auto;
 background:linear-gradient(135deg,#f59f00,#f76707);color:#fff!important;font-weight:650;text-decoration:none;white-space:nowrap;
 box-shadow:0 2px 10px rgba(247,103,7,.28)}.cta:hover{filter:brightness(1.07)}
.menu-btn{display:none;align-items:center;justify-content:center;width:40px;height:40px;border-radius:10px;border:1px solid var(--line);
 background:var(--card);color:var(--fg);font-size:19px;cursor:pointer;flex:none}
.shell{display:flex;align-items:flex-start}.shell>main{flex:1;min-width:0}
aside.side{position:sticky;top:60px;height:calc(100vh - 60px);overflow-y:auto;width:240px;flex:none;padding:6px 10px 28px;
 border-right:1px solid var(--line);background:var(--card);scrollbar-width:thin}
.side h4{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--mut);margin:18px 10px 5px;font-weight:650}
.side a{display:flex;align-items:center;gap:10px;padding:7px 10px;border-radius:9px;color:var(--fg);text-decoration:none;font-size:14px;line-height:1.25}
.side .mi{width:20px;text-align:center;flex:none}.side a:hover{background:color-mix(in srgb,var(--acc) 7%,transparent)}
.side a.on{background:color-mix(in srgb,var(--acc) 14%,transparent);color:var(--acc);font-weight:650}
.side .sec-c{background:color-mix(in srgb,var(--acc) 6%,transparent);border-radius:12px;padding:2px 0 6px;margin-top:8px}
.side .sec-c h4{color:var(--acc);margin-top:10px}
.side .sec-b{margin-top:22px;padding-top:6px;border-top:1px dashed var(--line)}.side .sec-b a{font-size:13px;color:var(--mut)}.side .sec-b a.on{color:var(--acc)}
.side .pub{font-weight:650;margin:0 0 10px}.side .out{color:var(--mut);font-size:13px;flex:1}
.side a.set{margin-top:18px;border-top:1px solid var(--line);border-radius:0 0 9px 9px;padding-top:11px}
.outrow{display:flex;align-items:center;gap:6px;margin-top:4px}.lsw{display:inline-flex;border:1px solid var(--line);border-radius:999px;overflow:hidden;flex:none}
.side .lsw a{padding:3px 9px;font-size:12px;border-radius:0;color:var(--mut);font-weight:600}.side .lsw a.on{background:var(--acc);color:#fff}.side-head{display:none}
.scrim{display:none}.bbar{display:none}
.mapgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;margin:8px 0 6px}
a.mapcard{display:grid;grid-template-columns:auto 1fr;align-content:start;column-gap:12px;row-gap:2px;align-items:start;background:var(--card);
 border:1px solid var(--line);border-radius:14px;padding:14px 16px;text-decoration:none;color:var(--fg);transition:border-color .15s,box-shadow .15s,transform .15s}
a.mapcard:hover{border-color:var(--acc);box-shadow:0 6px 18px rgba(16,24,40,.08);transform:translateY(-1px)}
a.mapcard .mi{grid-row:span 2;font-size:24px;line-height:1.1}a.mapcard b{font-size:15px}a.mapcard .mut{font-size:13px;line-height:1.4}
details.homemap{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;margin:0 0 16px}details.homemap>summary{list-style:none;color:var(--fg)}details.homemap>summary::-webkit-details-marker{display:none}details.homemap>summary::after{content:' ▾';color:var(--mut)}.mapgrid.hm{grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px;margin-top:10px}.mapgrid.hm a.mapcard{padding:9px 12px}@media(max-width:700px){.mapgrid.hm{grid-template-columns:1fr 1fr}.mapgrid.hm a.mapcard{grid-template-columns:1fr}.mapgrid.hm a.mapcard .mi{grid-row:auto;font-size:20px}.mapgrid.hm a.mapcard b{font-size:14px}.mapgrid.hm a.mapcard .mut{font-size:12px}}a.mapcard.hot{border-color:#f59f00;background:linear-gradient(135deg,color-mix(in srgb,#f59f00 10%,var(--card)),var(--card))}
.quick{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:4px 0 18px}
.quick a{display:flex;align-items:center;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:11px 13px;
 text-decoration:none;color:var(--fg);font-weight:600;font-size:14px}.quick a:hover{border-color:var(--acc)}
.quick a span{font-size:20px}.quick a.hot{border-color:#f59f00;background:color-mix(in srgb,#f59f00 9%,var(--card))}
.sform{display:flex;gap:8px;max-width:640px}.sform input{flex:1;min-width:0;padding:9px 12px;font-size:15px}
button,.btn{font:inherit}.sform button{padding:8px 16px;border-radius:8px;border:0;background:var(--acc);color:#fff;font-weight:600;cursor:pointer}
ul.sres{list-style:none;padding:0;margin:0;background:var(--card);border:1px solid var(--line);border-radius:12px}
ul.sres li{padding:10px 14px;border-bottom:1px solid var(--line)}ul.sres li:last-child{border-bottom:0}ul.sres code{overflow-wrap:anywhere}
a.mapcard.pillar{border-color:color-mix(in srgb,var(--acc) 35%,var(--line));background:linear-gradient(135deg,color-mix(in srgb,var(--acc) 7%,var(--card)),var(--card))}
.pillars{grid-template-columns:repeat(3,minmax(0,1fr));margin-top:4px}
@media(max-width:700px){.pillars{grid-template-columns:1fr;gap:8px}.pillars a.mapcard{padding:10px 14px}.core-list .xl,.core-list .cpy,.core-list [title*='Kopiraj']{display:none!important}.core-list li{padding:9px 12px;gap:4px 10px}.core-list .st{gap:4px 10px}}
.core-list{list-style:none;margin:0;padding:0;background:var(--card);border:1px solid var(--line);border-radius:14px}
.core-list li{display:flex;gap:10px;align-items:center;justify-content:space-between;padding:10px 14px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.core-list li:last-child{border-bottom:0}.core-list .who{font-weight:600;min-width:0}.core-list .st{display:flex;gap:12px;flex-wrap:wrap;font-size:13px;color:var(--mut)}
.core-list .st b{color:var(--fg);font-variant-numeric:tabular-nums}.core-more{margin:8px 2px 0;font-size:14px}
@media(max-width:1000px){
 .menu-btn{display:inline-flex}.brand{min-width:0}
 aside.side{position:fixed;top:0;left:0;bottom:0;height:100%;z-index:60;width:min(300px,86vw);transform:translateX(-102%);
  visibility:hidden;transition:transform .2s ease,visibility 0s linear .2s;box-shadow:0 0 40px rgba(0,0,0,.25);padding-top:0}
 body.nav-open aside.side{transform:none;visibility:visible;transition:transform .2s ease}body.nav-open{overflow:hidden}
 .side-head{display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;background:var(--card);
  padding:12px 8px;border-bottom:1px solid var(--line);margin:0 -10px 4px;padding-left:18px}
 .side-head button{border:0;background:none;font-size:22px;color:var(--mut);cursor:pointer;padding:4px 10px}
 .scrim{position:fixed;inset:0;background:rgba(0,0,0,.42);z-index:55}body.nav-open .scrim{display:block}
 .bbar{display:flex;position:fixed;bottom:0;left:0;right:0;z-index:30;background:color-mix(in srgb,var(--card) 96%,transparent);
  backdrop-filter:blur(8px);border-top:1px solid var(--line);padding:3px 2px calc(3px + env(safe-area-inset-bottom))}
 .bbar a,.bbar button{flex:1 1 auto;min-width:0;white-space:nowrap;display:flex;flex-direction:column;align-items:center;gap:1px;font-size:11px;color:var(--mut);
  text-decoration:none;background:none;border:0;padding:5px 0;cursor:pointer;font-family:inherit}
 .bbar .bi{font-size:20px;line-height:1.1}.bbar .on{color:var(--acc);font-weight:650}
 .bbar a.n .bi{background:linear-gradient(135deg,#f59f00,#f76707);border-radius:12px;padding:2px 9px;margin-top:-1px}
 .shell>main{padding-bottom:86px}}
@media(max-width:700px){header.top{gap:8px;padding:0 10px;height:56px}header.top .brand span{display:none}.srch kbd{display:none}
 .cta{display:none}.srch input{font-size:16px;padding:8px 10px 8px 32px}a.mapcard{padding:12px 14px}}
"""

LIGHT_CSS = """
/* 2026-11-01: every in-app page in the landing style (ui/landing.py): always light, white and airy, thin #e8ebf2
   lines, big soft corners, black pill buttons. Colours, fonts and lines only: nothing is moved, added or removed. */
html{color-scheme:light}body{background:var(--bg);color:var(--fg);font-family:Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
h1{font-size:28px;font-weight:800;letter-spacing:-.035em;line-height:1.15}h2{font-weight:750;letter-spacing:-.025em}
.lead,.tdesc{color:var(--mut)}.tdesc{border-left:2px solid var(--line)}
.card,.stat,.tw,pre,main>details,details.homemap,.gl-term,ul.sres{border-color:var(--line);border-radius:18px;box-shadow:none}
.stat .v{font-weight:750;letter-spacing:-.02em}
.intro{background:var(--soft);border:1px solid var(--line);border-radius:16px}
th{background:var(--card);color:var(--mut)}tr:hover td{background:var(--soft)}
input,select,textarea{background:var(--soft);color:var(--fg);border:1px solid var(--line);border-radius:12px;font:inherit}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--acc);background:#fff;box-shadow:0 0 0 4px rgba(79,70,229,.12)}
input[type=checkbox],input[type=radio]{accent-color:var(--fg)}
/* buttons: like the landing .btn.p (black pill); type=button toggles like .btn.g (white pill with a thin line).
   :where() keeps this at zero specificity, so a page's own button style still wins. */
:where(button){font:inherit;font-weight:600;cursor:pointer;border-radius:999px;padding:8px 16px;border:1px solid var(--fg);
 background:var(--fg);color:#fff;transition:background .15s,border-color .15s,box-shadow .15s,transform .15s}
:where(button):hover{background:#1f2937;border-color:#1f2937;box-shadow:0 10px 30px -14px rgba(11,18,32,.5)}
:where(button):active{transform:scale(.98)}:where(button):disabled{opacity:.45;cursor:not-allowed;box-shadow:none}
:where(button[type=button]){background:#fff;color:var(--fg);border-color:var(--line)}
:where(button[type=button]):hover{background:#fff;border-color:var(--line2);box-shadow:none}
button.sm{border-radius:999px;padding:3px 11px;font-weight:600;background:#fff;border-color:var(--line)}
button.sm:hover{border-color:var(--line2);color:var(--fg)}
.sform button{border-radius:999px;background:var(--fg);padding:9px 18px}.sform button:hover{background:#1f2937}
/* header + menus */
header.top{background:rgba(255,255,255,.85);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);border-bottom-color:var(--line)}
.srch input{background:var(--soft);border-radius:14px}.srch input:focus{background:#fff;box-shadow:0 0 0 4px rgba(79,70,229,.12)}
.cta{background:var(--fg);box-shadow:none}.cta:hover{filter:none;background:#1f2937;box-shadow:0 10px 30px -10px rgba(11,18,32,.5)}
.menu-btn{border-radius:999px;border-color:var(--line);background:#fff}
aside.side{background:#fff;border-right-color:var(--line)}.side h4{color:var(--mut)}
.side a:hover{background:var(--soft)}.side a.on{background:var(--soft);color:var(--fg);font-weight:650;box-shadow:inset 0 0 0 1px var(--line)}
.side .sec-c{background:linear-gradient(135deg,rgba(79,70,229,.06),rgba(15,181,160,.06));border-radius:16px}.side .sec-c h4{color:var(--acc)}
.side .lsw a.on{background:var(--fg)}.side a.set{border-top-color:var(--line)}
.bbar{background:rgba(255,255,255,.92);border-top-color:var(--line)}.bbar .on{color:var(--fg)}.bbar a.n .bi{background:var(--fg)}
/* cards and chips */
a.mapcard{border-radius:18px}a.mapcard:hover{border-color:var(--line2);box-shadow:0 20px 40px -28px rgba(11,18,32,.3)}
a.mapcard.hot,.quick a.hot{border-color:#c7d2fe;background:linear-gradient(135deg,rgba(79,70,229,.06),rgba(15,181,160,.06)),#fff}
.quick a{border-radius:16px}.quick a:hover{border-color:var(--line2)}
.secnav a:hover{border-color:var(--line2);color:var(--fg)}.secnav a.on{background:var(--fg);border-color:var(--fg)}
.cand{border-radius:18px}.cand:hover{border-color:var(--line2);box-shadow:0 20px 40px -28px rgba(11,18,32,.3)}
dialog#ev,dialog#gl{border-color:var(--line);border-radius:22px;background:#fff;box-shadow:0 40px 80px -30px rgba(11,18,32,.35)}
dialog#ev::backdrop,dialog#gl::backdrop{background:rgba(11,18,32,.45)}dialog#ev .bar2{background:#fff}
dialog#gl .bar2 button{border-radius:999px;background:#fff}.gl-here{background:var(--soft)}
@media(max-width:1000px){aside.side{box-shadow:none}body.nav-open aside.side{box-shadow:0 0 40px rgba(11,18,32,.25)}}
@media(max-width:700px){h1{font-size:24px}}
"""


NAV_JS = """
(()=>{let P=__PAGES__;
/* 8.12. (IZBORNIK): the list in the page is the same for every role; an admin's browser asks for the rest */
if(/(^|; )cb_adm=1/.test(document.cookie))fetch('/api/izbornik').then(r=>r.ok?r.json():[]).then(x=>{if(Array.isArray(x))P=P.concat(x)}).catch(()=>{});
document.querySelectorAll('[data-nav]').forEach(b=>b.addEventListener('click',()=>document.body.classList.toggle('nav-open')));
const inp=document.getElementById('q'),dd=document.getElementById('sdrop');if(!inp)return;
const f=s=>(s||'').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');
const e=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const sh=a=>a&&a.length>10?a.slice(0,4)+'…'+a.slice(-4):(a||'');
let t=null,sel=-1,last='';
/* 13.11.: the words as plain strings, so ui/i18n.js puts the English ones in on the English app */
const W={pg:'Stranice',pr:'Projekti',tk:'Tokeni',kc:'KOL-ovi i kanali',wl:'Novčanici',ad:'Adresa',ot:'Otvori kao token',
 ow:'Otvori kao novčanik',no:'Ništa nije pronađeno',wt:'Tražim tokene, KOL-ove i novčanike…',all:'Svi rezultati za',np:'nije prošao provjeru'};
const it=(href,ic,main,sub)=>`<a href="${href}"><span class=ic>${ic}</span><span><b>${main}</b>${sub?'<br><span class=mut>'+sub+'</span>':''}</span></a>`;
function render(q,j){const w=f(q).split(/\\s+/).filter(Boolean);let h='';
 const pg=P.filter(p=>w.every(x=>f(p.name+' '+p.desc+' '+p.kw+' '+p.sec).includes(x))).slice(0,5);
 if(pg.length)h+='<div class=sh>'+W.pg+'</div>'+pg.map(p=>it(p.href,p.icon,e(p.name),e(p.desc))).join('');
 if(j){if((j.projekti||[]).length)h+='<div class=sh>'+W.pr+'</div>'+j.projekti.map(p=>it(p.href,'🏢',e(p.ime)+' <span class=mut>'+e(p.simbol)+'</span>',e(p.vrsta))).join('');
  if(j.tokens.length)h+='<div class=sh>'+W.tk+'</div>'+j.tokens.slice(0,6).map(x=>it('/token/'+encodeURIComponent(x.mint),'🪙',
   e(x.sym||sh(x.mint))+(x.name&&x.name!==x.sym?' <span class=mut>'+e(x.name)+'</span>':'')+(x.oprez?' <span class="b warn">'+W.np+'</span>':''),sh(x.mint)+' · '+e(x.src.join(', ')))).join('');
  if(j.kols.length)h+='<div class=sh>'+W.kc+'</div>'+j.kols.slice(0,5).map(x=>it('/kol/'+encodeURIComponent(x.handle),'📣',e(x.label),e(x.name||''))).join('');
  if(j.wallets.length)h+='<div class=sh>'+W.wl+'</div>'+j.wallets.slice(0,5).map(x=>it('/wallet/'+encodeURIComponent(x.wallet),'👛',e(x.label||sh(x.wallet)),x.label?sh(x.wallet):'')).join('');
  if(j.addr&&!j.tokens.length)h+='<div class=sh>'+W.ad+'</div>'+it('/token/'+encodeURIComponent(q),'🪙',W.ot,'')+it('/wallet/'+encodeURIComponent(q),'👛',W.ow,'');
  if(!h)h='<div class=sh>'+W.no+'</div>';}
 else if(q.length>=2)h+='<div class=sh>'+W.wt+'</div>';
 h+=`<a class=all href="/trazi?q=${encodeURIComponent(q)}">${W.all} „${e(q)}” →</a>`;dd.innerHTML=h;dd.hidden=false;sel=-1}
inp.addEventListener('input',()=>{const q=inp.value.trim();last=q;clearTimeout(t);if(!q){dd.hidden=true;return}render(q,null);if(q.length<2)return;
 t=setTimeout(async()=>{try{const r=await fetch('/api/trazi?q='+encodeURIComponent(q));const j=await r.json();if(last===q)render(q,j)}catch(err){}},250)});
inp.addEventListener('keydown',ev=>{const a=[...dd.querySelectorAll('a')];
 if(ev.key==='ArrowDown'||ev.key==='ArrowUp'){ev.preventDefault();if(!a.length||dd.hidden)return;sel=(sel+(ev.key==='ArrowDown'?1:-1)+a.length)%a.length;
  a.forEach((x,i)=>x.classList.toggle('sel',i===sel));a[sel].scrollIntoView({block:'nearest'})}
 else if(ev.key==='Enter'&&sel>=0&&a[sel]&&!dd.hidden){ev.preventDefault();location=a[sel].href}
 else if(ev.key==='Escape'){dd.hidden=true;inp.blur()}});
inp.addEventListener('focus',()=>{if(inp.value.trim()&&dd.innerHTML)dd.hidden=false});
document.addEventListener('click',ev=>{if(!ev.target.closest('.srch'))dd.hidden=true});
document.addEventListener('keydown',ev=>{if(ev.key==='/'&&!/INPUT|TEXTAREA|SELECT/.test((document.activeElement||{}).tagName||'')){ev.preventDefault();inp.focus()}});
})();
"""


def _pages(sections):
    from ui.i18n import t
    return [{"href": p["href"], "icon": p["icon"], "name": t(p["name"]), "desc": t(p["desc"]),
             "kw": p["kw"] + " " + p["name"], "sec": t(sec)} for sec, items in sections for p in items]


# 27.12.: a view of a page that has its own card in the search: a reader types its word, not the name of its page
POGLEDI = (("Tržište", [
    _p("/trziste?v=prognoza", "📐", "Prognoza", "Između kojih bi dviju cijena veliki projekti mogli biti za 7 dana.",
       "prognoza predikcija predviđanje forecast raspon cijena koliko daleko projekti bitcoin"),
    _p("/projekti#datumi", "📅", "Datumi projekata", "Što dolazi kod velikih projekata: otključavanja, nadogradnje, glasanja, sudovi.",
       "datumi kalendar događaji otključavanje unlock nadogradnja glasanje sud projekti"),
    _p("/trziste?v=makro#g-likv", "💥", "Likvidacije", "Koliko je oklada s posuđenim novcem propalo i gdje bi mogle propasti iduće.",
       "likvidacije likvidacija liquidations poluga leverage oklade posuđeni novac propale karta heatmap"),
    *([_p("/trziste?v=prihodi", "💵", "Projekti s prihodom", "Koliko stoji 1 $ prihoda na godinu i koliko ide držateljima.",
          "prihodi prihod zarada naknade revenue projekti ozbiljni otkup držatelji rang")] if PRIHODI else [])]),)
NOVI["POGLEDI"] = (*POGLEDI, ("Tržište", [
    _p("/kol#makro", "🌡", "Raspoloženje", "Što poznati računi na X-u misle o tržištu.", "raspoloženje mood sentiment mišljenje makro influenceri rast pad optimizam"),
    _p("/trziste?v=nauceno", "📓", "Naučeno", "Koliko je često cijena završila u rasponu, što ide zajedno s Bitcoinom i dnevnik učenja.",
       "naučeno učenje dnevnik rezultat zapis pogodci promašaji raspon veza dionice zlato dolar euro")]))


def za_trazilicu(pet=None):
    """[(group, its cards)]: what the search may list for every signed-in user, under the names of the menu `pet` ("staro": the one a page had before); no group of ADMIN and
    none of the owner's pages (8.12., IZBORNIK). The drop-down and the page of results read the same list. In the new menu every name of the overview finds its page: as one
    more word of a card that is here, or as a card of its own."""
    secs = [(sec, items) for sec, items in (_sections(pet) if pet == PET_NOVI else SECTIONS) if sec not in ADMIN] + list(_za(pet, "POGLEDI"))
    if pet != PET_NOVI:
        return secs
    from ui.i18n import t
    secs = [(sec, [{**p, "name": NOVI["IMENA"].get(p["href"], p["name"]), "desc": NOVI["OPIS"].get(p["href"], p["desc"]), "staro": p["name"], "kw": f'{p["kw"]} {p["name"]}'} for p in items])
            for sec, items in secs]
    ima = {p["href"]: p for _sec, items in secs for p in items}
    for h, n in ((h, n) for _sec, veze in NOVI["PREGLED_SVEGA"] for h, n in veze if h in ima):
        ima[h]["kw"] += f" {n} {t(n)}"
    return secs + [(sec, [_p(h, _STR[ZOVE[sec]]["icon"], n, sec) for h, n in veze if h not in ima and not (VIEW_ROLE.get(h) or _role_cls(h))]) for sec, veze in NOVI["PREGLED_SVEGA"]]


def _pages_json(pet=None):
    """The page part of the search box, written into every page. A page is cached once and served to every role; an admin's browser asks /api/izbornik for the rest
    (pages_extra)."""
    import json
    return json.dumps(_pages(za_trazilicu(pet)), ensure_ascii=False).replace("</", "<\\/")


# pages of the ADMIN groups that only the owner may open (run_ui.py checks is_owner on them)
SAMO_VLASNIK = ("/novcanici-admin",)


def pages_extra(role="osnovni", owner=False):
    """The rest of the search list, by role: [] for everyone but an admin; an admin gets the pages of the ADMIN
    groups, and the owner also the pages only the owner may open (SAMO_VLASNIK, VLASNIK). Sent by /api/izbornik to
    the signed-in user; never written into a page."""
    if role != "admin":
        return []
    secs = [(sec, [p for p in items if owner or p["href"] not in SAMO_VLASNIK]) for sec, items in SECTIONS if sec in ADMIN]
    if owner:
        secs.append(("Sustav", VLASNIK))
    return _pages(secs)


def _role_cls(href):
    """' r-pri' / ' r-adm' on menu items a basic user cannot open (league/roles.PAGES), hidden through the cb_r cookie."""
    from league import roles
    need = roles.PAGES.get(href)
    return " r-pri" if need == "prijatelj" else " r-adm" if need == "admin" else ""


def side_order(pet=None):
    """The five items in the order of the laptop menu: the order of the home page's names (CETIRI) when
    REDOM_NASLOVNICE is on (an item sorts by the first of those names it is or holds; the rest keep the order of
    PET), else the order of PET. The new menu begins with Danas and keeps its own order, the one of the phone bar."""
    pet = tuple(pet or PET)
    if pet == PET_NOVI:
        return ["/pregled", *pet]
    if not REDOM_NASLOVNICE:
        return list(pet)
    names = [p["href"] for p in CETIRI]
    tree = dict(stablo(pet))
    def rank(top):
        return min([names.index(h) for h in (top, *tree[top]) if h in names] or [len(names)])
    return sorted(pet, key=rank)


def side_menu(cur, path=None, pet=None):
    """Left menu (laptop). 8.12. (IZBORNIK): the five items of PET and nothing else above the line; Pregled is the
    logo, every other page is one tap further (the row of links on an item's page, the list on Račun) and in the
    search. Naslovna, Odjava and HR/EN stay at the bottom as before; Postavke moved to Račun. On the phone the bottom
    bar shows the same five."""
    svg, name = logo(26)
    b = [f'<aside class=side id=side aria-label="Izbornik"><div class=side-head><a class=brand href="/pregled">{svg}<span>{esc(name)}</span></a>'
         '<button data-nav aria-label="Zatvori izbornik">✕</button></div>']
    path = path if path is not None else (cur or "")
    on = top_of(path, pet) or path
    links = "".join(_item(h, _za(pet, "IKONE").get(h, MORE_ICON) + (f'<span class=vd>{esc(_ime(h, pet))}</span>' if h == PET[-1]
                                                                    else esc(_ime(h, pet))), h == on, pet=pet)
                    for h in side_order(pet))
    b.append(f'<div class=sec-c>{links}</div>')
    from ui.i18n import lang
    en = lang() == "en"
    b.append(f'<a class=pub href="{_home_link()}" target=_blank rel=noopener>Naslovna stranica ↗</a>'
             '<div class=outrow><a class=out href="/odjava">Odjava</a>'
             '<span class=lsw translate=no aria-label="Jezik / Language">'
             f'<a href="/jezik?l=hr" class="{"" if en else "on"}" title="Hrvatski">HR</a>'
             f'<a href="/jezik?l=en" class="{"on" if en else ""}" title="English">EN</a></span></div></aside>')
    return "".join(b)


# Admin-only bits (Sustav menu, spend warnings, manual job buttons) carry class adm-only. Pages are cached and the
# same for everyone, so the server sets a cb_adm=1 cookie for admins and this shows them; it only declutters,
# the pages themselves stay reachable by link.
ADMIN_CSS = (".adm-only{display:none!important}html.adm .adm-only{display:revert!important}"
             ".pt-only{display:none!important}html.pt .pt-only{display:revert!important}"
             # 9.11.: the Autopilot in the menu (admins only), right under the core items; 10.11. (Jure, prijedlog
             # 3.5): a plain row like them, without the orange gradient
             ".side .sec-ap{margin:0}.side .sec-ap a.ap{display:flex;align-items:center;gap:8px}"
             "html.r-osnovni .r-pri,html.r-osnovni .r-adm,html.r-prijatelj .r-adm{display:none!important}"
             ".novo-bar{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap;font-size:13.5px;padding:7px 12px;"
             "margin:0 0 12px;border-radius:10px;background:var(--soft);color:var(--fg);text-decoration:none}"
             ".novo-bar span{flex:1;min-width:0}.novo-bar u{text-decoration:none;font-weight:600;white-space:nowrap}"
             ".nomail{background:#fff7e6;border-color:#f5d08a;margin:0 0 14px}.nomail a{font-weight:600}")
ADMIN_JS = (# 4.11. audit: every POST form carries the login-bound token from cookie cb_csrf (server checks it for
            # money, roles and settings); added on load and again on submit for forms made later
            "(function(){function t(f){var m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);"
            "if(!m||!f||(f.getAttribute('method')||'').toLowerCase()!=='post'||f.querySelector('input[name=_csrf]'))return;"
            "var i=document.createElement('input');i.type='hidden';i.name='_csrf';i.value=m[2];f.appendChild(i)}"
            "document.addEventListener('submit',function(e){t(e.target)},true);"
            "document.addEventListener('DOMContentLoaded',function(){document.querySelectorAll('form').forEach(t)})})();"
            "if(/(^|; )cb_adm=1/.test(document.cookie))document.documentElement.classList.add('adm');"
            "if(/(^|; )cb_pt=1/.test(document.cookie))document.documentElement.classList.add('pt');"
            "var _r=/(^|; )cb_r=(\\w+)/.exec(document.cookie);"
            "document.documentElement.classList.add('r-'+(_r?_r[2]:'osnovni'));"
            # 4.11.: news the user has not opened yet. 10.11. (Jure, prijedlog 3.5): no strip on top of every page
            # any more, only a dot on "Više" (bar and side menu) and "N novo" next to "Što je novo" (class novo on
            # <html>); the key is the number of entries, so N = entries added since the user last opened /novo.
            # The class name is in double quotes: ui/i18n.js reads single-quoted strings as words, and its 'novo' →
            # 'new' put class "new" on the English app's <html>, where no dot and no "N new" ever showed (8.12.)
            "(function(){var h=document.documentElement,q=document.querySelector('meta[name=novo]'),k=q&&q.content;"
            "if(!k||location.pathname==='/novo')return;var c=/(^|; )cb_novo=([^;]*)/.exec(document.cookie);"
            "if(c&&c[2]===k)return;h.classList.add(\"novo\");var n=c?parseInt(k,10)-parseInt(c[2],10):0;"
            "document.addEventListener('DOMContentLoaded',function(){document.querySelectorAll('[data-novo]')"
            ".forEach(function(e){e.textContent=(n>0&&n<100?n+' ':'')+(h.lang==='en'?'new':'novo')})})})();"
            # players without an e-mail (3.11.): a box on top of every page until they add one in Postavke
            "if(/(^|; )cb_nm=1/.test(document.cookie)&&location.pathname!=='/postavke')"
            "document.addEventListener('DOMContentLoaded',function(){var m=document.querySelector('main');if(!m)return;"
            "var en=document.documentElement.lang==='en',d=document.createElement('div');d.className='card nomail';"
            "d.innerHTML=en?'<b>📧 Please add your e-mail.</b> We will use it to tell you about new features and "
            "important changes. <a href=\"/postavke#profil\">Add e-mail →</a>':'<b>📧 Upiši svoj e-mail.</b> Njime ti "
            "javljamo nove mogućnosti alata i važne promjene. <a href=\"/postavke#profil\">Upiši e-mail →</a>';"
            "m.insertBefore(d,m.firstChild)});")

SIMPLE_CSS = """
/* 2.11. simpler look: data first, quiet menu, segmented filters, line icons in the phone bar */
.side .sec-c{background:none!important;padding:4px 0 6px;margin-top:4px;border-bottom:1px solid var(--line);border-radius:0!important}
.side .sec-c a{font-size:15px;font-weight:600;padding:9px 10px}
.side .sec h4{margin:16px 10px 3px}.side .sec a{font-size:13.5px;color:var(--mut);padding:5px 10px}
.side .sec a.on{color:var(--fg)}
.side .pub{font-weight:400;font-size:13px;color:var(--mut);margin:4px 0 0}
.seg{display:inline-flex;background:var(--soft);border-radius:10px;padding:3px;gap:2px;margin:2px 0 14px;max-width:100%;overflow-x:auto}
.seg a{padding:6px 14px;border-radius:8px;font-size:13.5px;color:var(--mut);text-decoration:none;white-space:nowrap;font-weight:500}
.seg a.on{background:var(--card);color:var(--fg);box-shadow:0 1px 2px rgba(11,18,32,.1)}
h1{font-size:26px;letter-spacing:-.02em;margin:10px 0 12px}
.bbar svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;display:block}
.bbar .bi{height:24px;display:grid;place-items:center}
.ext-big .xl{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 4px}.ext-big .xl a{width:34px;height:34px;border-radius:9px;background:var(--soft);display:grid;place-items:center}
.ext-big .xl img{width:18px;height:18px}
.tokhead{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;margin:6px 0 10px}
.tokhead h1{margin:0}.tokhead .sn{text-align:right}.tokhead .sn small{display:block;font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em}
.tokhead .sn b{font-size:26px;font-variant-numeric:tabular-nums}
.verdict{background:var(--soft);border-radius:10px;padding:10px 14px;margin:0 0 12px;font-size:15px}
.verdict details{font-size:14px;margin-top:6px}.verdict summary{color:var(--mut);font-size:13px;cursor:pointer}
"""


# 10.11. (Jure: "Ostalo mi se sviđa"): the calm visual language of the proposal (audit/2026-11-10/ui-prijedlozi.md,
# section 2), values copied from the mock-ups (audit/2026-11-10/makete/sastavi.py CSS). Every class has the prefix ms-
# so nothing of the old pages changes until a page uses ui/redak.py. Five type sizes: 34 title, 22 section, 17 text and
# names, 15 secondary, 13 axis and column heads (48 only for the wallet value); weights 700 / 600 / 400.
MS_CSS = """
.ms-f34{font-size:34px;line-height:1.1;font-weight:700;letter-spacing:-.03em}.ms-f22{font-size:22px;font-weight:700;letter-spacing:-.025em}
.ms-f17{font-size:17px;line-height:1.4}.ms-f15{font-size:15px;line-height:1.4}.ms-f13{font-size:13px}
.ms-num,.ms-big,.ms-v,.ms-panel,.ms-list,.ms-hero{font-variant-numeric:tabular-nums}
.ms-top{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 0 0}
.ms-h1{font-size:34px;line-height:1.1;font-weight:700;letter-spacing:-.03em;margin:0}
.ms-sub{font-size:15px;color:var(--mut);margin:6px 0 0}
.ms-ico{flex:none;width:38px;height:38px;border-radius:50%;background:var(--soft);display:grid;place-items:center}
.ms-ico svg{width:19px;height:19px;fill:none;stroke:var(--fg);stroke-width:2;stroke-linecap:round}
.ms-hero{margin:24px 0 0}.ms-hero .ms-lbl{font-size:15px;color:var(--mut);margin:0 0 2px}
.ms-big{font-size:48px;line-height:1.05;font-weight:700;letter-spacing:-.035em}
.ms-big small{font-size:22px;font-weight:600;color:var(--mut);letter-spacing:-.01em;margin-left:6px}
.ms-hero .ms-line{font-size:15px;color:var(--mut);margin:8px 0 0}
.ms-panel{display:block;background:var(--soft);border-radius:18px;padding:18px 18px 16px;margin:20px 0 0;color:var(--fg);text-decoration:none}
.ms-panel .ms-lbl{font-size:15px;color:var(--mut)}
.ms-panel .ms-name{font-size:28px;font-weight:700;letter-spacing:-.03em;line-height:1.15;display:flex;align-items:center;justify-content:space-between;gap:10px;margin:2px 0 0}
.ms-panel .ms-name>span:first-child{min-width:0;overflow:hidden;text-overflow:ellipsis}
.ms-panel .ms-facts{font-size:15px;color:var(--mut);margin:4px 0 10px}
.ms-panel p{margin:0;font-size:17px;line-height:1.4}
.ms-panel .ms-go{display:flex;align-items:center;justify-content:space-between;margin:14px 0 0;padding:12px 0 0;border-top:1px solid var(--line2);font-size:15px;color:var(--mut)}
.ms-h2{font-size:22px;font-weight:700;letter-spacing:-.025em;margin:40px 0 2px;padding:0;display:flex;justify-content:space-between;align-items:baseline;gap:12px}
.ms-h2 a{font-size:15px;font-weight:500;color:var(--acc);letter-spacing:0;text-decoration:none}
.ms-hint{font-size:15px;color:var(--mut);margin:12px 0 0;line-height:1.4}
.ms-list{margin:0;padding:0;list-style:none}
.ms-row{display:flex;align-items:center;gap:12px;min-height:64px;padding:11px 0;border-bottom:1px solid var(--line);color:var(--fg);text-decoration:none}
.ms-list>li:last-child>.ms-row{border-bottom:0}
.ms-tap{cursor:pointer}a.ms-row:hover .ms-t,.ms-tap:hover .ms-t{color:var(--acc)}
.ms-row .ms-m{flex:1;min-width:0}
.ms-row .ms-t{font-size:17px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-row .ms-s{font-size:15px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}
.ms-row .ms-e{flex:none;text-align:right;max-width:52%}
.ms-row .ms-v{font-size:17px;font-weight:600;white-space:nowrap}
.ms-row .ms-s.pos{color:var(--good-t,#15803d)}.ms-row .ms-s.neg{color:var(--bad)}.ms-row .ms-s.pos,.ms-row .ms-s.neg{font-weight:500}
.ms-row.ms-mut .ms-v{color:var(--mut);font-weight:400}
.ms-chev{flex:none;width:8px;height:8px;border-right:2px solid var(--line2);border-top:2px solid var(--line2);transform:rotate(45deg);margin:0 2px 0 0}
.ms-rk{flex:none;width:24px;font-size:15px;color:var(--mut)}
.ms-colhead{display:flex;justify-content:space-between;font-size:13px;color:var(--mut);padding:14px 0 6px;border-bottom:1px solid var(--line)}
.ms-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--line2);margin:0 6px 1px 0;vertical-align:middle}
.ms-dot.good{background:var(--good)}.ms-dot.warn{background:var(--warn)}.ms-dot.bad{background:var(--bad)}.ms-dot.acc{background:var(--acc)}
.ms-row .warn,.ms-panel .warn,.ms-warn{color:var(--warn-t,#b45309)}.ms-row .mut{color:var(--mut)}.ms-row .acc,.ms-acc{color:var(--acc)}
.ms-seg{display:flex;background:var(--soft);border-radius:11px;padding:3px;margin:22px 0 0}
.ms-seg a{flex:1;text-align:center;font-size:15px;padding:7px 0;border-radius:9px;white-space:nowrap;color:var(--fg);text-decoration:none}
.ms-seg a.on{background:#fff;font-weight:600;box-shadow:0 1px 3px rgba(11,18,32,.12)}
.ms-page{max-width:760px}.ms-page.ms-wide{max-width:980px}
@media(min-width:1001px){.ms-top .ms-ico{display:none}}
"""


def seg(items, cur):
    """Segmented control: [(href, label)], the one whose href == cur is lit. Plain links, so it works cached."""
    return "<nav class=seg>" + "".join(f'<a href="{h}" class="{"on" if h == cur else ""}">{esc(t)}</a>' for h, t in items) + "</nav>"


# 2.12. (vlasnik, snimka biblioteke makro objava s mobitela: "Tablica nije lijepo posložena, ide izvan ekrana ... Prvi
# stupac uvijek mora ostati vidljiv kako god scrollaš desno"): one table system for the app (page()) and the public pages
# (ui/public.py). Every data table scrolls sideways inside its own box (.tw, or .tsc that TABLE_JS puts around a table
# built by hand), never the page; its first column stays (sticky, the row's background, a soft shadow once scrolled);
# text cells wrap, numbers stay on one line, pills never leave their cell, long post text is clamped (.clamp, a tap opens
# it). :where() keeps the defaults at the lowest specificity, so a page's own colours (hover, a selected row) still win.
# A table opts out with class nostk; tables switched to cards (ui/cols.py) or folded into rows by their own CSS are left.
TABLE_CSS = """
html,body{overflow-x:clip}main{overflow-wrap:break-word;min-width:0}
.tw,.tsc{overflow-x:auto;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain;max-width:100%}
.tsc{margin:0 0 12px}.tsc:has(table.cards){overflow:visible}
:where(.tw,.tsc)>table{min-width:100%}
:where(.tw,.tsc) :where(table:not(.cards):not(.nostk)) :where(tr)>:first-child{position:sticky;left:0;z-index:1}
:where(.tw,.tsc) :where(table:not(.cards):not(.nostk)) :where(tr)>td:first-child{background-color:var(--card,#fff)}
:where(.tw,.tsc) :where(table:not(.cards):not(.nostk)) :where(tr:hover)>td:first-child{background-color:var(--soft,#f6f7fb)}
.tw thead tr>:first-child,.tsc thead tr>:first-child{z-index:3}
:where(.tw.sx,.tsc.sx) :where(table:not(.cards):not(.nostk)) :where(tr)>:first-child{box-shadow:7px 0 7px -6px rgba(11,18,32,.22),1px 0 0 var(--line,#e8ebf2)}
:where(.tw,.tsc) :where(td.n,th.n){white-space:nowrap}
:where(td,th) :where(.b,.mi-cl,.pill,.badge,.chip){max-width:100%;white-space:normal;overflow-wrap:anywhere;vertical-align:middle}
.clamp{display:-webkit-box;-webkit-line-clamp:3;line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;cursor:pointer}
.clamp.open{display:block;-webkit-line-clamp:unset;line-clamp:none;overflow:visible}
/* 2.12. (vlasnik, odabrao koncepte C i D za uski ekran): < 700 px tablica s 4–7 vidljivih stupaca je "C" (ime + dva
   glavna stupca u retku, dodir otvara ostale), s 8 i više "D" (dva retka: ime i glavni broj, ispod sitno ostalo).
   Glavni stupci = prva tri vidljiva (redoslijed se mijenja u "⚙ Stupci"). "☰ Puna tablica" vraća povlačenje. */
.tw:has(table.mc,table.md),.tsc:has(table.mc,table.md){max-height:none;overflow:visible}
table.mc,table.mc>tbody,table.mc>thead,table.md,table.md>tbody{display:block;width:100%;min-width:0}
table.md>thead{display:none}
table.mc tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,auto) minmax(0,auto) 12px;column-gap:10px;align-items:center;padding:9px 10px;border-bottom:1px solid var(--line,#e8ebf2)}
table.mc tr>*,table.md tr>*{display:block;padding:0!important;border:0!important;position:static!important;box-shadow:none!important;background:none!important;min-width:0!important;max-width:none!important;width:auto!important;white-space:normal;overflow-wrap:anywhere;text-align:left}
table.mc tr>.m0{grid-row:1;grid-column:1;font-weight:600}
table.mc tr>.m1{grid-row:1;grid-column:2;text-align:right;max-width:30vw!important}
table.mc tr>.m2{grid-row:1;grid-column:3;text-align:right;max-width:30vw!important}
table.mc tr>.mx,table.mc tr>.ch,table.md tr>.ch,table.mc tr>.mr,table.md tr>.mr{display:none}
table.mc>thead tr>*{font-size:11px;text-transform:uppercase;letter-spacing:.03em;color:var(--mut,#6b7280)}
table.mc>thead{background:var(--soft,#f6f7fb)}
table.mc>tbody tr{cursor:pointer}
table.mc>tbody tr::after{content:'▾';grid-row:1;grid-column:4;color:var(--mut,#6b7280);font-size:11px}
table.mc>tbody tr.mo::after{content:'▴'}
table.mc>tbody tr.mo{background:var(--soft,#f6f7fb)}
table.mc>tbody tr.mo>.mx{display:flex;justify-content:space-between;align-items:baseline;gap:12px;grid-column:1/-1;padding-top:7px!important;font-size:13px;text-align:right}
table.mc>tbody tr.mo>.mx::before{content:attr(data-l);color:var(--mut,#6b7280);text-align:left;flex:none;max-width:46%}
table.mc>tbody tr.mo.clk::before{content:'Dodirni ovdje za dokaze →';order:99;grid-column:1/-1;padding-top:7px;font-size:13px;color:var(--acc,#2563eb)}
table.mc tr.mw,table.md tr.mw{display:block}
table.md tr{display:flex;flex-wrap:wrap;align-items:baseline;gap:3px 10px;padding:9px 10px;border-bottom:1px solid var(--line,#e8ebf2)}
table.md tr>.m0{order:0;flex:1 1 0;font-weight:600;font-size:15px}
table.md tr>.m1{order:0;flex:none;margin-left:auto;font-weight:700;font-size:15px;text-align:right;max-width:40vw!important}
table.md tr::after{content:'';order:1;flex-basis:100%;height:0}
table.md tr>.m2,table.md tr>.mx{order:2;font-size:12px;color:var(--mut,#6b7280)}
table.md tr>.m2::before,table.md tr>.mx::before{content:attr(data-l) ': '}
.msrt{display:none;margin:0 0 6px;font:13px system-ui,sans-serif;color:var(--mut,#6b7280)}.msrt.on{display:block}
.msrt select{font:13px system-ui,sans-serif;padding:3px 6px;margin-left:6px}
@media(max-width:700px){
:where(.tw,.tsc) :where(table:not(.cards):not(.nostk)) :where(tr)>:first-child{max-width:44vw;min-width:72px;white-space:normal;overflow-wrap:anywhere}
:where(.tw,.tsc) :where(table:not(.cards)) :where(td,th){font-size:13px}
:where(.tsc) :where(td,th){padding:5px 7px}}
"""

TABLE_JS = r"""
(()=>{const box=t=>{for(let a=t.parentElement;a&&a!==document.body;a=a.parentElement){
 if(a.classList.contains('tw')||a.classList.contains('tsc'))return true;const o=getComputedStyle(a).overflowX;
 if(o==='auto'||o==='scroll'||o==='hidden')return true}return false};
const wrap=()=>document.querySelectorAll('main table').forEach(t=>{if(t._tsc)return;t._tsc=1;
 if(box(t)||getComputedStyle(t).display!=='table')return;const d=document.createElement('div');d.className='tsc';
 t.parentNode.insertBefore(d,t);d.appendChild(t)});
document.addEventListener('scroll',e=>{const b=e.target;if(b&&b.classList&&(b.classList.contains('tw')||b.classList.contains('tsc')))
 b.classList.toggle('sx',b.scrollLeft>2)},true);
document.addEventListener('click',e=>{const c=e.target.closest&&e.target.closest('.clamp');if(c&&!e.target.closest('a'))c.classList.toggle('open')});
const want=()=>{let v=null;try{v=localStorage.getItem('cols:view')}catch(e){}return innerWidth<700&&v!=='table'};
const lab=c=>{const x=c.cloneNode(true);x.querySelectorAll('.tip,.ctip').forEach(y=>y.remove());return x.textContent.trim()};
const off=t=>{t.classList.remove('mc','md');t._m=0;if(t._ms)t._ms.classList.remove('on')};
const mob=t=>{const H=t.tHead,hr=H&&H.rows[H.rows.length-1];
 if(!hr||H.rows.length>1||t.classList.contains('nostk')||t.classList.contains('nomob')||t.classList.contains('cards')||!want()
  ||[...hr.cells].some(c=>c.colSpan>1)){if(t._m)off(t);return}
 if(!t._m&&getComputedStyle(t).display!=='table')return;
 const hc=[...hr.cells],vis=hc.filter(c=>!c.classList.contains('ch'));if(vis.length<4){if(t._m)off(t);return}
 const mode=vis.length>7?'md':'mc',sig=mode+hc.map(c=>(c.classList.contains('ch')?'-':'+')+lab(c)).join('|');
 t.classList.add(mode);t.classList.remove(mode==='mc'?'md':'mc');t._m=1;if(t._sig!==sig){t._sig=sig;t._mv=(t._mv||0)+1}
 const L=hc.map(lab),n=hc.length,f=hc.indexOf(vis[0]),bs=[...(t.tBodies[0]?t.tBodies[0].rows:[])].slice(0,30);
 const rk=(/^(#|br\.?|rang|rank|)$/i.test(L[f])||(bs.length&&bs.every(r=>r.cells[f]&&/^\s*#?\d{1,4}\.?\s*$/.test(r.cells[f].textContent))))?f:-1;
 if(t._rk!==rk){t._rk=rk;t._mv=(t._mv||0)+1}
 for(const r of t.rows){if(r._mv===t._mv)continue;r._mv=t._mv;const cs=[...r.cells];
  if(cs.length!==n||cs.some(c=>c.colSpan>1)){r.classList.add('mw');continue}r.classList.remove('mw');let k=0;
  cs.forEach((c,i)=>{if(!c.dataset.l)c.dataset.l=L[i];c.classList.remove('m0','m1','m2','mx','mr');
   if(c.classList.contains('ch'))return;if(k===0&&i===rk){c.classList.add('mr');return}c.classList.add(k<3?'m'+k:'mx');k++})}
 if(mode==='md'&&t.classList.contains('s')){if(!t._ms){const d=document.createElement('label');d.className='msrt';
   d.innerHTML='Sortiraj:<select></select>';const b=t.closest('.tw,.tsc')||t;b.parentNode.insertBefore(d,b);t._ms=d;
   d.querySelector('select').onchange=e=>{const th=hr.cells[+e.target.value];if(th&&th.onclick)th.click()}}
  const sl=t._ms.querySelector('select');if(sl._sig!==sig){sl._sig=sig;sl.innerHTML='<option value="">odaberi stupac</option>'+hc.map((c,i)=>
   c.classList.contains('ch')?'':'<option value='+i+'>'+L[i].replace(/</g,'&lt;')+'</option>').join('')}t._ms.classList.add('on')}
 else if(t._ms)t._ms.classList.remove('on')};
const all=()=>{wrap();document.querySelectorAll('main table').forEach(mob)};
document.addEventListener('click',e=>{const r=e.target.closest&&e.target.closest('table.mc>tbody>tr');if(!r||r.classList.contains('mw'))return;
 if(e.target.closest('a,button,input,select,label,summary,.tip,.clamp'))return;
 if(r.classList.contains('rt-r')){r.classList.toggle('mo');return}
 if(!r.classList.contains('mo')){r.classList.add('mo');e.stopPropagation();e.preventDefault();return}
 if(r.classList.contains('clk')&&!e.target.closest('.m0,.m1,.m2'))return;
 r.classList.remove('mo');e.stopPropagation()},true);
let rz=0;addEventListener('resize',()=>{clearTimeout(rz);rz=setTimeout(all,150)});addEventListener('mobview',all);
let q=0;const go=()=>{if(!q){q=1;requestAnimationFrame(()=>{q=0;all()})}};
document.readyState==='loading'?document.addEventListener('DOMContentLoaded',all):all();
new MutationObserver(go).observe(document.body,{childList:true,subtree:true})})();
"""


def page(title, body, path="/"):
    from ui.charts import CSS as CH_CSS, JS as CH_JS
    cur = nav_item(path)
    svg, name = logo(30)
    # 10.11. (Jure, prijedlog 3.5): no ☰ any more; it opened the same 37-link drawer as "Više", which is now a page
    header = (f'<header class=top>'
              f'<a class=brand href="/pregled" title="Pregled">{svg}<span>{esc(name)}</span></a>'
              '<form class=srch action="/trazi" role=search autocomplete=off><span class=si>🔍</span>'
              '<input id=q name=q placeholder="Traži token, adresu ili KOL" aria-label="Traži" enterkeyhint=search>'
              f'<kbd>/</kbd><div class=sdrop id=sdrop hidden></div></form>{zvono()}{SVE_GUMB}</header>')
    bbar, row = bottom_bar(path, cur), red(path)
    from ui import deploypage, i18n, secnav, zakljucci
    gore = "Povratak na vrh i izbornik" if row else "Povratak na vrh"
    try:
        from ui import novo
        nk, nt = novo.notice_data()
    except Exception:  # noqa: BLE001
        nk, nt = "", ""
    try:   # 10.11. (Jure): "Autopilot je live" right under the top bar of every page while real money trades (state kept 30 s)
        from ui import apjavno   # 27.11.: none while the Autopilot is removed (its state is not even read)
        ban = "" if _apoff.on() else apjavno.banner_html(path=path)
    except Exception:  # noqa: BLE001 - the banner must never take a page down
        ban = ""
    return (f"<!doctype html><html lang={i18n.lang()}><head><meta charset=utf-8><meta name=izb content={izbornik_znak()}><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><meta name=color-scheme content=light><title>{esc(title)} · {esc(name)}</title>{_fav.HEAD}"
            f"<meta name=novo content=\"{esc(nk)}\" data-t=\"{esc(nt)}\" translate=no><script>{ADMIN_JS}</script>"
            f"<style>{CSS}{COLS_CSS}{NAV_CSS}{CH_CSS}{secnav.CSS}{LIGHT_CSS}{SIMPLE_CSS}{ADMIN_CSS}{BAR_CSS}{ZV_CSS}{SVE_CSS}{MS_CSS}{TABLE_CSS}{zakljucci.CSS}</style></head><body>"
            f"{header}{ban}<div class=shell>{side_menu(cur, path)}<div class=scrim data-nav></div><main>{row or nazad(path)}{secnav.markup(top_label=gore, chips=not row)}{annotate(body)}</main></div>"
            f"{bbar}{sve_html()}<script>{(JS + GL_JS + CH_JS + COLS_JS + NAV_JS).replace('__PAGES__', _pages_json())}{secnav.JS}{TABLE_JS}{ZV_JS}{SVE_JS}</script>{deploypage.register_tag()}</body></html>")


def note(text):
    """A short line of real information under a heading (a count, a warning) — unlike the old tdesc explanations."""
    return f'<p class=mut style="font-size:13px;margin:4px 0 8px">{text}</p>'


def tdesc(text):
    """Was a "what this table covers" line above every table. Removed (2.11.): the heading and the column ⓘ say it,
    the explanation lives in the Pojmovnik. Kept as a no-op so old calls keep working; don't add new ones."""
    return ""


def lead(text):
    """One visible plain-language line under a heading: what the table shows (4.11.: Nicholas found the tables unclear
    after tdesc became a no-op). Keep it to one sentence."""
    return f'<p class="mut tlead" style="margin:0 0 10px;font-size:13px;line-height:1.45">{esc(text)}</p>'


def tip(text, k=None, label=None):
    """Small ⓘ: hover shows `text`; click/tap opens the glossary pop-up (term `k` from ui/glossary.py, if any)."""
    extra = (f' data-gk="{esc(k)}"' if k else "") + (f' data-gl="{esc(label)}"' if label else "")
    return f'<span class=tip tabindex=0 role=button aria-label="Objašnjenje" data-tip="{esc(text)}"{extra}>ⓘ</span>'


def info(label, k=None):
    """ⓘ for a glossary term found by its visible label (or key `k`); "" when the glossary doesn't know it."""
    from ui import glossary
    k = k or glossary.lookup(label)
    t = glossary.get(k) if k else None
    return tip(t["short"], k, label) if t else ""


def th(label, cls=""):
    """Column header with its explanation from ui/help.py and the matching glossary term, if there is one."""
    from ui.help import HELP
    from ui import glossary
    h, k = HELP.get(label), glossary.lookup(label)
    if not h and k:
        h = glossary.get(k)["short"]
    return f'<th class="{cls}">{label}{" " + tip(h, k, label) if h else ""}</th>'


_ANN = re.compile(r'(<div class=l>)([^<>]{2,70})(?=</div>)')


def annotate(body):
    """Add a glossary ⓘ to every stat-tile label whose text is a known term. Headings stay clean: the page says
    what it is through its layout; terms are explained where the numbers are (column headers, stat labels)."""
    from ui import glossary
    idx = glossary.index()

    def sub(m):
        k = idx.get(glossary.norm(m.group(2)))
        return m.group(0) + (" " + info(m.group(2), k) if k else "")
    return _ANN.sub(sub, body)


def page_info(path):
    """ⓘ next to the page title explaining the whole page."""
    from ui import glossary
    k = glossary.page_key(path)
    return info("", k) if k else ""


GL_JS = """
(()=>{const d=document.createElement('dialog');d.id='gl';d.innerHTML='<div class=bar2><a href=/pojmovnik class=glall>📖 Pojmovnik</a><button type=button>Zatvori ✕</button></div><div class=body></div>';
document.body.appendChild(d);const body=d.querySelector('.body');d.querySelector('button').onclick=()=>d.close();
d.addEventListener('click',e=>{if(e.target===d)d.close()});
const open=async(k,l,t)=>{const tb=document.getElementById('tipbox');if(tb)tb.style.display='none';
 body.innerHTML='<p class=mut>Učitavam objašnjenje…</p>';if(!d.open)d.showModal();d.scrollTop=0;
 try{const r=await fetch('/api/pojam?k='+encodeURIComponent(k||'')+'&l='+encodeURIComponent(l||'')+'&t='+encodeURIComponent(t||''));
  body.innerHTML=await r.text()}catch(e){const p=document.createElement('p');p.textContent=t||'Greška pri učitavanju.';body.replaceChildren(p)}};
document.addEventListener('click',e=>{const t=e.target.closest('.tip,[data-gk].gl-chip');if(!t)return;
 if(t.classList.contains('gl-chip')&&!d.contains(t))return;
 e.preventDefault();e.stopPropagation();open(t.dataset.gk,t.dataset.gl,t.dataset.tip)},true);
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.classList&&e.target.classList.contains('tip')){e.preventDefault();e.target.click()}});
})();
"""


# Rows a table sends by default. A 20k-row table is megabytes of HTML that a phone can't download, parse and lay
# out in time; ?sve=1 on the page (link under the table) sends every row. Set per request by run_ui.
MAX_ROWS = int(os.environ.get("UI_MAX_ROWS", "200"))
SHOW_ALL = contextvars.ContextVar("show_all", default=False)


def table(headers, rows, tid=None, empty="Nema podataka.", mints=None, limit=None):
    """headers: [(label, cls)] or labels; rows: [[cell]] where a cell is html or (html, sort_value, cls).
    mints: one token address per row; the row then opens the evidence pop-up (needs modal() on the page).
    Only the first `limit` rows (default MAX_ROWS) are sent unless the page was opened with ?sve=1; rows are
    expected in their most useful order already, sorting and filtering then work on the rows shown."""
    if not rows:
        return f'<div class="tw"><div class="empty">{empty}</div></div>'
    limit = MAX_ROWS if limit is None else limit
    more = ""
    if limit and not SHOW_ALL.get() and len(rows) > limit:
        more = (f'<p class="mut more">Prikazano prvih {limit} od {len(rows)} redova (filtar i sortiranje rade na '
                f'prikazanima). <a href="?sve=1">Prikaži sve</a> (sporije na mobitelu)</p>')
        rows, mints = rows[:limit], (mints[:limit] if mints else mints)
    hs = [th(*(h if isinstance(h, tuple) else (h, ""))) for h in headers]
    body = []
    for r in rows:
        tds = []
        for c in r:
            if isinstance(c, tuple):
                h, v, cls = (c + ("",))[:3]
                tds.append(f'<td class="{cls}" data-v="{esc(v)}">{h}</td>')
            else:
                tds.append(f"<td>{c}</td>")
        m = mints[len(body)] if mints else None
        body.append((f'<tr class=clk data-mint="{esc(m)}">' if m else "<tr>") + "".join(tds) + "</tr>")
    idattr = f' id="{tid}"' if tid else ""
    return f'<div class="tw"><table class="s stk1"{idattr}><thead><tr>{"".join(hs)}</tr></thead><tbody>{"".join(body)}</tbody></table></div>{more}'


def filt(tid, placeholder="Filtriraj…"):
    return f'<input data-f="{tid}" placeholder="{placeholder}" size=30>'


def num(x, fmt="{:,.0f}", cls="n"):
    if x is None:
        return ("–", -1e18, cls)
    return (esc(fmt.format(x)), x, cls)


def signed(x, fmt="{:+.2f}"):
    if x is None:
        return ("–", -1e18, "n")
    c = "pos" if x > 0 else "neg" if x < 0 else ""
    return (f'<span class="{c}">{esc(fmt.format(x))}</span>', x, "n")


def usd(x):
    if x is None:
        return ("–", -1, "n")
    s = f"${x / 1e9:,.2f}B" if x >= 1e9 else f"${x / 1e6:,.2f}M" if x >= 1e6 else f"${x / 1e3:,.1f}k" if x >= 1e3 else f"${x:,.0f}"
    return (s, x, "n")


def price(x):
    """Token price in dollars, readable for tiny memecoin prices: $1.23, $0.0042, $0.000001625."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return ("–", -1, "n")
    s = f"${x:,.2f}" if x >= 1 else f"${x:.4g}"
    if "e" in s:  # 1.62e-07 -> 0.000000162
        s = "$" + f"{x:.12f}".rstrip("0")
    return (s, x, "n")


def mins(x):
    """Duration given in minutes, in words: 34 min, 25 h, 5 d."""
    if x is None:
        return ("–", -1e18, "n")
    s = f"{x:.0f} min" if x < 90 else f"{x / 60:.0f} h" if x < 48 * 60 else f"{x / 1440:.0f} d"
    return (s, x, "n")


def bar(v, mx=100, w=120):
    pct = 0 if not mx else max(0, min(100, 100 * (v or 0) / mx))
    return f'<span class="bar" style="width:{w}px"><i style="width:{pct:.0f}%"></i></span>'


def scorecell(v, mx=100):
    if v is None:
        return ("–", -1, "n")
    return (f"{bar(v, mx, 60)} {v:g}", v, "n")


def badge(text, kind=""):
    return f'<span class="b {kind}">{esc(text)}</span>'


VERDICT = {"PROLAZI": "good", "OPREZ": "warn", "VISOK RIZIK": "bad", "ODBAČEN": "bad"}


def verdict(v):
    return badge(v, VERDICT.get(v, "")) if v else "–"


def rugcell(r):
    """Rug column for a token row: collapsed after the fact wins over the rug filter's verdict from before."""
    col = r.get("collapse")
    if col:
        lab = badge("💀 RUGAN −{:.0%}".format(col["drop"]), "bad")
        return f'<span title="{esc(col["text"])}">{lab}</span>', "ZZ", ""
    return verdict(r["rug"]["verdict"]) if r.get("rug") else "<span class=mut>–</span>"


def klasab(k):
    from tiers.classify import KLASA_HR
    return badge(KLASA_HR.get(k, k), {"moonshot": "warn", "event": "good", "stabilni": ""}.get(k, "bad")) if k else ""


def razinab(r):
    return badge(f"T{r}", "good" if (r or 0) >= 2 else "") if r is not None else ""


def tierb(t):
    return badge(t, {"A": "good", "B": "warn", "D": "bad"}.get(t, "")) if t else badge("neocijenjen")


def short(a, n=4):
    return f"{a[:n]}…{a[-n:]}" if a and len(a) > 2 * n + 1 else (a or "")


def wlink(w):
    return f'<a href="/wallet/{quote(w)}"><code>{esc(short(w))}</code></a>'


# Small external links shown next to every token: (name shown on hover, site for the icon, url builder).
EXT_SITES = [
    ("DexScreener", "dexscreener.com", lambda m: f"https://dexscreener.com/solana/{m}"),
    ("pump.fun", "pump.fun", lambda m: f"https://pump.fun/coin/{m}"),
    ("GMGN", "gmgn.ai", lambda m: f"https://gmgn.ai/sol/token/{m}"),
    ("Birdeye", "birdeye.so", lambda m: f"https://birdeye.so/token/{m}?chain=solana"),
    ("Solscan", "solscan.io", lambda m: f"https://solscan.io/token/{m}"),
    ("RugCheck", "rugcheck.xyz", lambda m: f"https://rugcheck.xyz/tokens/{m}"),
    ("Jupiter (kupi)", "jup.ag", lambda m: f"https://jup.ag/swap/SOL-{m}"),
    ("X (objave o tokenu)", "x.com", lambda m: f"https://x.com/search?q={m}&f=live"),
]


def ext_icons(mint, url=None, labels=False, dead=False):
    """Row of small site icons, each opens the token on that site in a new tab. pump.fun only for pump.fun tokens.
    url: the exact DexScreener pair page when we have it. labels=True also writes the site name (token page).
    dead=True (7.11.): DexScreener has no pair for this token any more: the icon is dimmed and says so."""
    if not mint:
        return ""
    m = quote(mint)
    out = []
    for name, dom, mk in EXT_SITES:
        if dom == "pump.fun" and not mint.endswith("pump"):
            continue
        href = url if (url and dom == "dexscreener.com") else mk(m)
        title = f"Otvori na: {name}"
        style = ""
        if dead and dom == "dexscreener.com":
            title = "Na DexScreeneru nema ovog tokena; otvara pretragu"
            href = f"https://dexscreener.com/search?q={m}"
            style = ' style="opacity:.35"'
        out.append(f'<a href="{esc(href)}" target=_blank rel=noopener title="{esc(title)}"{style}>'
                   f'<img src="https://www.google.com/s2/favicons?domain={dom}&sz=32" alt="" loading=lazy width=14 height=14>'
                   + (f"<span>{esc(name)}</span>" if labels else "") + "</a>")
    return f'<span class="xl{" xlb" if labels else ""}">' + "".join(out) + "</span>"


def tlink(mint, sym=None, status=None):
    """Token name opens our own page for the token; the small icons next to it open it on outside sites.
    status (hype/tokenstatus row): the DexScreener icon opens the exact pair page; a token without a pair says so."""
    label = esc(sym) if sym else f"<code>{esc(short(mint))}</code>"
    url = (status or {}).get("pair_url") if status and status.get("has_pair") else None
    dead = bool(status) and not status.get("has_pair")
    return (f'<a href="/token/{quote(mint)}" title="Otvori stranicu tokena" translate=no>{label}</a> ' + copy_icon(mint)
            + ext_icons(mint, url=url, dead=dead))


_COPY_JS = ("var m=this.dataset.m,b=this;(navigator.clipboard?navigator.clipboard.writeText(m):Promise.reject())"
            ".then(function(){b.textContent='✅'},function(){prompt('Kopiraj adresu:',m)});return false")


def copy_icon(mint):
    """Tiny one-tap "copy address" next to every token name in every table (Nicholas 1.11.: react fast)."""
    if not mint:
        return ""
    return (f'<a href="#" role=button class=cpy data-m="{esc(mint)}" title="Kopiraj adresu" '
            f'style="text-decoration:none;font-size:12px" onclick="{_COPY_JS}">📋</a> ')


def ext_wallet(w):
    return (f'<a href="https://gmgn.ai/sol/address/{quote(w)}" target=_blank>GMGN</a> · '
            f'<a href="https://solscan.io/account/{quote(w)}" target=_blank>Solscan</a>')


def ext_token(mint, url=None):
    return ext_icons(mint, url, labels=True)


def ts(t, fmt="%Y-%m-%d %H:%M"):
    if not t:
        return ("–", 0, "")
    return (dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime(fmt), t, "")


def ago(t):
    if not t:
        return ("–", 0, "")
    d = time.time() - t
    s = f"{d / 60:.0f} min" if d < 3600 else f"{d / 3600:.1f} h" if d < 86400 else f"{d / 86400:.1f} d"
    return (f"prije {s}", t, "")


def plain_reasons(parts, n=3):
    """27.11. (vlasnik: korisnik vidi rezultat i 2-3 obična razloga, nikad težine ni formule): the names of the parts
    that add the most and the one that takes the most away, in words, without points or maxima."""
    up = [nm for nm, p, _, _ in sorted(parts, key=lambda x: -x[1]) if p > 0][:n]
    down = [nm for nm, p, _, _ in sorted(parts, key=lambda x: x[1]) if p < 0][:1]
    bits = []
    if up:
        bits.append("najviše pomaže: " + ", ".join(up))
    if down:
        bits.append("najviše odnosi: " + ", ".join(down))
    line = "; ".join(bits)
    return f'<p class="ms-hint nadm">{esc(line[:1].upper() + line[1:])}.</p>' if bits else ""


def breakdown(parts, total_label="Zbroj", stored=None, mult=None, mult_label=None):
    """Score parts as a table with bars. 27.11.: the table (points, maxima, the stored value) is adm-only, so only an
    admin's copy carries it; everyone else gets plain_reasons()."""
    rows = [[esc(n) + (" " + info(n) if info(n) else ""), (f"{p:+.1f}" if p < 0 else f"{p:.1f}", p, "n"), (f"/ {m}", m, "n mut"),
             bar(p, m) if m else "", f'<span class="mut">{esc(x)}</span>'] for n, p, m, x in parts]
    raw = sum(p for _, p, _, _ in parts)
    foot = f"<b>{total_label}: {raw:.1f}</b>"
    if mult is not None:
        foot += f" × {mult:.2f} {esc(mult_label or '')} = <b>{raw * mult:.1f}</b>"
    if stored is not None:
        foot += f' <span class="mut">(spremljeno u bazi: {esc(stored)})</span>'
    return (plain_reasons(parts) + '<div class=adm-only>'
            + table(["Dio", ("Bodovi", "n"), ("Max", "n"), "", ("Objašnjenje", "wrap")], rows) + f'<p>{foot}</p></div>')


MODAL_JS = """
const dlg=document.getElementById('ev');
document.querySelectorAll('[data-mint]').forEach(b=>b.addEventListener('click',async e=>{if(e.target.closest('a,.tip'))return;
 dlg.querySelector('.body').innerHTML='<p class=mut>Učitavam analizu…</p>';dlg.showModal();
 try{const r=await fetch('/api/evidence/'+encodeURIComponent(b.dataset.mint));dlg.querySelector('.body').innerHTML=await r.text()}
 catch(err){dlg.querySelector('.body').innerHTML='<p>Greška pri učitavanju.</p>'}}));
dlg.addEventListener('click',e=>{if(e.target===dlg)dlg.close()});
"""


def modal():
    """The evidence pop-up: any element with data-mint opens /api/evidence/<mint> in it."""
    return ("<dialog id=ev><div class=bar2><button onclick=\"this.closest('dialog').close()\">Zatvori ✕</button></div>"
            f"<div class=body></div></dialog><script>{MODAL_JS}</script>")


def jsonblock(o):
    """Raw data dumps are not for the trader: kept as a no-op so old call sites stay valid."""
    return ""


# 27.11. (vlasnik: page source must not tell how the app is built): the CSS comments (file names, design notes) stay in
# this file and never reach the browser
for _n in ("BAR_CSS", "CSS", "NAV_CSS", "LIGHT_CSS", "SIMPLE_CSS", "MS_CSS"):
    globals()[_n] = re.sub(r"/\*.*?\*/", "", globals()[_n], flags=re.S)
del _n
