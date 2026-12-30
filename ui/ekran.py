"""The new screens (28.12.2026., vlasnik: "makro tržište smjer u kojem želim ići, a ne meme coinovi ... kako možemo dignuti sve na sljedeći nivo"): who sees
them, and how a finished page of the app gets the new menu.

ekran.json holds one word, {"tko": ...}:
  "nitko"    nobody
  "pregled"  an admin who opened /pregled?novi=1 on that device (a cookie; ?novi=0 takes it away), with a line on top that says so
  "svi"      everybody, without the line and the cookie. As shipped since 29.12. (vlasnik: "Da")
Whoever is not meant gets today's page, byte for byte, with the cookie and with the parameter too.

The app goes on building and storing its pages with today's menu only. Run_ui edits the finished page on its way to ONE reader (_send), after his role, his
language and the age of the copy are settled, and stores nothing of it: a copy with one menu cannot reach a reader of the other. The same goes for the words:
what a finished page still calls by an old name is renamed here (IMENA, ui/ekranrijeci.py), so that with "nitko" every byte is the old one.

    vidi(role, cookies)          does this reader see the new screens
    kolacic(role, v)             what /pregled?novi=<v> sets, None for a reader the preview is not for
    okvir(html, path, lang)      a finished page with the new menu, any other text as it came"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "ekran.json")
FONT = os.path.join(HERE, "static", "fonts")   # Inter, SIL Open Font License (Inter-LICENSE.txt beside it); run_ui serves the .woff2 files
COOKIE, GODINA = "cb_novi", 365 * 86400
NAUCENO = "/trziste?v=nauceno"      # 29.12. (ui/nauceno.py): a view that only the new look has. For anybody else it is an unknown one, and the page stored under it is Sada
STARO_S = 2 * 3600                  # older data says from when it is, and there is no conclusion from it

LINIJA = {"hr": ("Pregled novog izgleda. Vidiš ga samo ti.", "Vrati stari"), "en": ("Preview of the new look. Only you see it.", "Back to the old one")}
POVECALO = '<svg viewBox="0 0 24 24" aria-hidden=true><circle cx="11" cy="11" r="6.200"/><path d="M15.600 15.600L20 20"/></svg>'

# main .ms: Inter's figures of one width bring a wide hyphen with them ("SAD - u"), so they stay in the tables only
# 29.12. (three reviews): the row of views stays under the top bar while the reader scrolls, as it did before (vlasnik, 25.12.: "da u bilo kojem momentu mogu doći do
# najbitnijih informacija"); one margin and one size of a title on every page, so nothing jumps between two items; the wallets' and the influencers' own row is the quieter one.
# .ek-r carries the background, .ek-red inside of it slides and fades: a fade on the same box would show the page behind it
CSS = """
@font-face{font-family:Inter;font-weight:400;font-display:swap;src:url(/static/font/Inter-Regular.woff2) format("woff2")}
@font-face{font-family:Inter;font-weight:600;font-display:swap;src:url(/static/font/Inter-SemiBold.woff2) format("woff2")}
@font-face{font-family:"Inter Display";font-weight:600;font-display:swap;src:url(/static/font/InterDisplay-SemiBold.woff2) format("woff2")}
.ek-p{display:flex;align-items:center;justify-content:center;gap:0 8px;padding:0 12px;background:#fff6dc;color:#6b4a00;font-size:12px;line-height:16px;text-align:center;text-wrap:balance}
.ek-p a{display:inline-flex;align-items:center;min-height:44px;padding:0 6px;color:inherit;font-weight:600;white-space:nowrap}
.ek-k{color:var(--mut);font-size:14px;line-height:17px}.ek-k.ek-st{color:var(--fg);font-weight:600}
.srch .si svg{display:block;width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round}
.izb{font-size:12px}
main .ms{font-variant-numeric:normal}main .ms :is(td,th,.n){font-variant-numeric:tabular-nums}
main :is(h1,.ms-h1){font:600 28px/34px "Inter Display",Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;letter-spacing:-.018em}
.ek-r{position:sticky;top:60px;z-index:25;margin:0 0 13px;background:var(--bg)}.ek-r.mir{position:static}
.ek-red{display:flex;gap:0 18px;border-bottom:1px solid var(--line);overflow-x:auto;scrollbar-width:none}.ek-red::-webkit-scrollbar{display:none}
.ek-red a{flex:none;display:inline-flex;align-items:center;min-height:44px;font-size:15px;color:var(--mut);text-decoration:none;white-space:nowrap}
.ek-red a:hover{color:var(--fg)}.ek-red a.on{color:var(--fg);font-weight:600;box-shadow:inset 0 -2px var(--fg)}
.ek-red a:focus-visible{outline:2px solid var(--acc);outline-offset:-2px;border-radius:6px}
.ek-r~.ms-red{position:static;margin:0 0 6px;padding:0;gap:0 18px;border-radius:0;background:none;box-shadow:none}
.ek-r~.ms-red a{flex:none;min-height:44px;padding:0;color:var(--mut);font-size:15px;font-weight:400}.ek-r~.ms-red a.on{background:none;color:var(--acc);font-weight:600}.ek-r~.ms-red a:hover{background:none;color:var(--fg)}
main:has(>.ek-r) [id]{scroll-margin-top:120px}
html.ek-mk .ek-inf,html.ek-mk .ek-r~.ms-red,html.ek-mk .kl>:is(.zk-hr,.zk-en,.zk-b),html:not(.ek-mk) .ek-ras{display:none}
.os button{color:var(--fg)}:is(.mi-up,table.mi-t td.good,.mi-ep .r .good){color:var(--good-t)}
@media(min-width:701px){.ek-k{order:1}.zv{order:2}.izb{order:3}}
@media(max-width:1000px){main:has(>.ek-r:not(.mir)){padding-top:4px}.bbar{padding:0 2px env(safe-area-inset-bottom,0)}.bbar a{flex:1 1 0;justify-content:center;gap:3px;min-height:58px;padding:0;font-size:12px;line-height:14px}.bbar .bi{font-size:12px}}
@media(max-width:700px){main{padding-left:20px;padding-right:20px}.ek-r{top:52px;margin:0 -20px 13px;padding-left:20px}.ek-red{padding-right:40px;-webkit-mask:linear-gradient(90deg,#000 calc(100% - 40px),transparent);mask:linear-gradient(90deg,#000 calc(100% - 40px),transparent)}
header.top{height:52px;gap:0;padding:0 6px 0 20px}.brand{height:44px;padding:0 8px;margin:0 -8px}.brand svg{width:28px;height:28px}.ek-k{flex:1;min-width:0;margin-left:10px}
.srch{flex:none;width:44px;height:44px;margin-left:auto}.srch input{width:44px;height:44px;padding:0;border:0;opacity:0}
.srch .si{inset:0;display:grid;place-items:center;transform:none;opacity:1}.srch .si svg{width:22px;height:22px}
.srch:is(:focus-within,:has(.sdrop:not([hidden]))){position:absolute;left:8px;right:8px;width:auto;z-index:2;background:#fff}
.srch:is(:focus-within,:has(.sdrop:not([hidden]))) input{width:100%;padding:0 12px 0 42px;border:1px solid var(--line);opacity:1}
.srch:is(:focus-within,:has(.sdrop:not([hidden]))) .si{right:auto;width:42px;z-index:1}
.zv{margin:0}}
@media(max-width:340px){.rp-l h3 small:is(:nth-child(2):nth-last-child(4),:nth-child(4):nth-last-child(2)){display:none}}
"""
# the row of views is one line that a finger moves inside itself; the open view stands in sight, also once the font has come and the words are wider
SREDI = 'function s(r){var o=r.querySelector(".on");if(o)r.scrollLeft=o.offsetLeft-r.offsetLeft-(r.clientWidth-o.offsetWidth)/2}'
RED_JS = f'(function(){{{SREDI};var r=document.querySelector(".ek-red");if(r){{s(r);document.fonts.ready.then(function(){{s(r)}})}}}})()'
# /kol holds two views of two items: with #makro it is Raspoloženje of Tržište, else the influencers of Memecoini. Only the browser knows which, so the page carries the
# words of both (ek-inf, ek-ras) and a mark on <html>, set before anything is drawn, shows one of them; the title of the tab, the lit item (the phone bar comes last on the
# page, so it asks once more: ekMk) and the way back after a change of the language follow it
RASPOLOZENJE = {"hr": "Što poznati računi na X-u misle o tržištu", "en": "What well-known accounts on X think of the market"}
OZNAKA_JS = 'if(location.hash==="#makro")document.documentElement.classList.add("ek-mk")'
KOL_JS = (f'(function(){{{SREDI};' + 'var h=document.documentElement,T=document.title;function f(){var m=location.hash==="#makro",q=function(s){return[].slice.call(document.querySelectorAll(s))};'
          'h.classList.toggle("ek-mk",m);document.title=m?IME+T.slice(T.lastIndexOf(" · ")):T;q(".ek-red").forEach(s);'
          'q(".bbar a,.side a").forEach(function(a){var h=a.getAttribute("href");if(h==="/tokens"||h==="/trziste")a.classList.toggle("on",(h==="/trziste")===m)});'
          'q("a[href^=\'/jezik?l=\']").forEach(function(a){a.href=a.getAttribute("href").slice(0,11)+(m?"&next=/kol%23makro":"")})}'
          'f();window.ekMk=f;addEventListener("DOMContentLoaded",f);addEventListener("hashchange",f);document.fonts.ready.then(f)})()')


def nacin():
    try:
        with open(FILE, encoding="utf-8") as f:
            v = json.load(f)["tko"]
    except (OSError, ValueError, KeyError, TypeError):
        v = None
    return v if v in ("pregled", "svi") else "nitko"


def vidi(role, cookies):
    n = nacin()
    return n == "svi" or n == "pregled" and role == "admin" and f"{COOKIE}=1" in [x.strip() for x in (cookies or "").split(";")]


def kolacic(role, v):
    if role != "admin" or v not in ("0", "1") or nacin() != "pregled":
        return None
    return f"{COOKIE}={v if v == '1' else ''}; Max-Age={GODINA * int(v)}; Path=/; HttpOnly; SameSite=Lax"


# a page, its heading and every link to it are called what the bar calls them
IMENA = {"Projekti": "Coini", "Projects": "Coins", "Tokeni": "Memecoini", "Tokens": "Memecoins", "Launchpadi": "Meme tržište", "Launchpads": "Meme market",
         "Makro influenceri": "Raspoloženje", "Macro influencers": "Mood"}
IME = re.compile(rf'>(?=[LMPT])({"|".join(IMENA)})(?: u brojkama| in numbers)?(?=</| ·)')
IZA = re.compile(r'<(?:title|h1[^>]*|a\b[^>]*href="/(?:projekti|market|kol#makro|tokens(?:\?t=\w+)?)"[^>]*)>')      # the tag before it, where it is the name of a page
MALE = re.compile(r"(<a href=(/|/tokens)>)(← )?[^<]*(?=</a>)")      # the small pages of run_ui.py: no such page, not for your account, still being made
STIL = re.compile(r"<noscript>.*?</noscript>|(<style>.*?</style>)", re.S)      # what stands inside <noscript> is for a reader without scripts: it stays there
STARI_RED = re.compile(r'<nav class="ms-red.*?</nav>', re.S)


def _izbornik(path, lang, lit):
    """The pieces of the new menu for one page in the reader's language: (left menu, row of views, phone bar, overview, list of the search box, {address: name} of the first
    screen, which is "/", the coins, the memecoins and the view "#makro"). lit: the view the page says it is."""
    from ui import html as H, i18n
    P = H.PET_NOVI
    with i18n.jezik(lang):
        try:
            H.otvori(lit)
            red = H.red(path, P)
            if path == "/kol":
                H.otvori("/kol#makro")
                red = red.replace('"ek-r', '"ek-r ek-inf', 1) + H.red("/trziste", P).replace('"ek-r', '"ek-r ek-ras', 1)
            return (*map(i18n.translate, (H.side_menu(None, path, P), red, H.bottom_bar(path, pet=P), H.sve_html(P))), H._pages_json(P),
                    {"/": i18n.t(H._ime("/pregled", P)), **{h: i18n.t(H._ime(h, P)) for h in ("/projekti", "/tokens")}, "#makro": i18n.t("Raspoloženje")})
        finally:
            H.otvori(None)


def _dva_pogleda(tijelo, lang, ime):
    """The title and the line under it of both views of /kol, and the script that knows which one is open. ime: what the view with #makro is called."""
    for oznaka, ovaj in (("h1", ime), ("p", RASPOLOZENJE[lang])):
        a = re.search(rf'<{oznaka} class="(ms-h1|ms-sub)">([^<]*)</{oznaka}>', tijelo)
        if a:
            tijelo = f'{tijelo[:a.start()]}<{oznaka} class="{a[1]} ek-inf">{a[2]}</{oznaka}><{oznaka} class="{a[1]} ek-ras">{ovaj}</{oznaka}>{tijelo[a.end():]}'
    return tijelo, KOL_JS.replace("IME", json.dumps(ime, ensure_ascii=False), 1)


def umjesto(html, tijelo):
    """A finished page with another body: the arrow up and the words of the long tables stay in front of it."""
    j = html.index("</div>", html.index("<div id=pglab", html.index("<main>"))) + len("</div>")
    return html[:j] + tijelo + html[html.rindex("</main>"):]


def preimenuj(html):
    """The page's title, its heading and the links to the renamed pages, by their new names; the same words anywhere else stay."""
    return IME.sub(lambda m: ">" + IMENA[m[1]] if IZA.fullmatch(html, html.rindex("<", 0, m.start()), m.start() + 1) else m[0], html)


def _umetni(html, parovi):
    for rx, novo in parovi:
        html = re.sub(rx, lambda _m: novo, html, count=1, flags=re.S)
    return html


def okvir(html, path, lang, kad=None):
    """kad: (when the data of the page is from, True when that is long ago) for the top bar; None says nothing. Only what stands before and after the page's own part is
    searched for the old menu: a page can be a megabyte long, and the server has one processor."""
    from ui import ekranrijeci, html as H
    if "<header class=top>" not in html:
        return html                                    # a fragment, the login, a page of the public site
    i, k = html.index("<main>") + len("<main>"), html.rindex("</main>")
    glava, tijelo, rep = html[:i], html[i:k], html[k:]
    m = STARI_RED.search(tijelo)
    stari = m[0] if m else ""
    lit = re.search(r'href="([^"]+)" class="on', stari)
    lijevo, red, dolje, svega, popis, imena = _izbornik(path, lang, lit and lit[1])
    if stari.startswith('<nav class="ms-red"'):        # it stayed in sight before, so the new one does too; on a page of details neither does
        red = red.replace(" mir", "", 1)
        if H.top_of(path) not in H.PET_NOVI:
            red += re.sub(r'<a href="/kol#makro".*?</a>', "", stari)          # the wallets and the influencers keep their own views, under the new row
    js = RED_JS
    if path == "/kol":
        tijelo, rep = (x.replace("'macro'", "'makro'") for x in (tijelo, rep))      # the translation reaches into the page's own script, where it is the name of this view
        tijelo, js = _dva_pogleda(tijelo, lang, imena["#makro"])
    red += f"<script>{js}</script>" if red else ""
    tijelo = tijelo.replace(stari, red, 1) if stari else red + tijelo
    if path == "/trziste":                             # the styles of its views stand behind them: on a slow line a view came bare, with an icon as wide as the screen, and then jumped
        tijelo = "".join(STIL.findall(tijelo)) + STIL.sub(lambda m: "" if m[1] else m[0], tijelo)
    a, b = LINIJA[lang]
    glava = _umetni(glava, (
        (r"<aside class=side .*?</aside>", lijevo), (r"(?=</head>)", f"<style>{CSS}</style>" + (f"<script>{OZNAKA_JS}</script>" if path == "/kol" else "")),
        (r'(?<=<a class=brand href="/pregled" title=")[^"]*', imena["/"]), (r"(?<=<span class=si>)🔍", POVECALO),
        (r"(?=<form class=srch )", f"<span class='ek-k{' ek-st' if kad and kad[1] else ''}'>{H.esc(kad[0]) if kad else ''}</span>"),
        (r"(?=<header class=top>)", f'<div class=ek-p><span>{a}</span><a href="/pregled?novi=0">{b}</a></div>' if nacin() == "pregled" else "")))
    rep = _umetni(rep, ((r"<nav class=bbar.*?</nav>", dolje + "<script>ekMk()</script>" * (path == "/kol")), (r"<dialog class=sve .*?</dialog>", svega), (r"(?<=let P=)\[.*?\](?=;)", popis),
                       (r"(?<=,)pr:'[^']*',tk:'[^']*'", f"pr:'{imena['/projekti']}',tk:'{imena['/tokens']}'")))      # the groups of the drop-down
    glava, tijelo = map(preimenuj, (glava, ekranrijeci.zamijeni(tijelo, path, lang)))
    return glava + MALE.sub(lambda m: m[1] + (m[3] or "") + imena[m[2]], tijelo) + rep
