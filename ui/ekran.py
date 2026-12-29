"""The new screens (28.12.2026., vlasnik: "makro tržište smjer u kojem želim ići, a ne meme coinovi ... kako možemo dignuti sve na sljedeći nivo"): who sees
them, and how a finished page of the app gets the new menu.

ekran.json holds one word, {"tko": ...}:
  "nitko"    nobody
  "pregled"  an admin who opened /pregled?novi=1 on that device (a cookie; ?novi=0 takes it away), with a line on top that says so. As shipped
  "svi"      everybody, without the line and the cookie
Whoever is not meant gets today's page, byte for byte, with the cookie and with the parameter too.

The app goes on building and storing its pages with today's menu only. Run_ui edits the finished page on its way to ONE reader (_send), after his role, his
language and the age of the copy are settled, and stores nothing of it: a copy with one menu cannot reach a reader of the other.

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
.ek-red{display:flex;gap:0 18px;margin:2px 0 14px;border-bottom:1px solid var(--line);overflow-x:auto;scrollbar-width:none}.ek-red::-webkit-scrollbar{display:none}.ek-red[hidden],.ms-red[hidden]{display:none}
.ek-red a{flex:none;display:inline-flex;align-items:center;min-height:44px;font-size:15px;color:var(--mut);text-decoration:none;white-space:nowrap}
.ek-red a:hover{color:var(--fg)}.ek-red a.on{color:var(--fg);font-weight:600;box-shadow:inset 0 -2px var(--fg)}
.ek-red a:focus-visible{outline:2px solid var(--acc);outline-offset:-2px;border-radius:6px}
main:has(>.ek-red) [id]{scroll-margin-top:76px}main:has(>.ek-red):has(>.ms-red) [id]{scroll-margin-top:130px}
@media(max-width:1000px){.bbar{padding:0 2px env(safe-area-inset-bottom,0)}.bbar a{flex:1 1 0;justify-content:center;gap:3px;min-height:58px;padding:0;font-size:12px;line-height:14px}.bbar .bi{font-size:12px}}
@media(max-width:700px){.ek-red{margin-right:-16px;padding-right:32px;-webkit-mask:linear-gradient(90deg,#000 calc(100% - 40px),transparent);mask:linear-gradient(90deg,#000 calc(100% - 40px),transparent)}header.top{height:52px;gap:0;padding:0 6px 0 10px}.brand{height:44px;padding:0 8px;margin:0 -8px}.brand svg{width:28px;height:28px}.ek-k{flex:1;min-width:0;margin-left:10px}
.srch{flex:none;width:44px;height:44px;margin-left:auto}.srch input{width:44px;height:44px;padding:0;border:0;opacity:0}
.srch .si{inset:0;display:grid;place-items:center;transform:none;opacity:1}.srch .si svg{width:22px;height:22px}
.srch:is(:focus-within,:has(.sdrop:not([hidden]))){position:absolute;left:8px;right:8px;width:auto;z-index:2;background:#fff}
.srch:is(:focus-within,:has(.sdrop:not([hidden]))) input{width:100%;padding:0 12px 0 42px;border:1px solid var(--line);opacity:1}
.srch:is(:focus-within,:has(.sdrop:not([hidden]))) .si{right:auto;width:42px;z-index:1}
.zv{margin:0}.ms-red{top:52px}}
"""
# the row of views is one line that a finger moves inside itself; the open view stands in sight, also once the font has come and the words are wider
SREDI = 'function s(r){var o=r.querySelector(".on");if(o)r.scrollLeft=o.offsetLeft-r.offsetLeft-(r.clientWidth-o.offsetWidth)/2}'
RED_JS = f'(function(){{{SREDI};var r=document.querySelector(".ek-red");if(r){{s(r);document.fonts.ready.then(function(){{s(r)}})}}}})()'
# /kol holds two views of two items: with #makro it is Raspoloženje of Tržište, else the influencers of Memecoini. Only the browser knows which
RASPOLOZENJE = {"hr": "Što poznati računi na X-u misle o tržištu", "en": "What well-known accounts on X think of the market"}
KOL_JS = (f'(function(){{{SREDI};' + 'var t,u;function f(){var m=location.hash==="#makro",q=function(s){return[].slice.call(document.querySelectorAll(s))},r=q(".ek-red"),n=q("main h1")[0],p=q("main .ms-top+.ms-sub")[0];'
          'r[0].hidden=m;r[1].hidden=!m;q(".ms-red").forEach(function(e){e.hidden=m});if(n){t=t||n.textContent;n.textContent=m?r[1].querySelector(".on").textContent:t}'
          'if(p){u=u||p.textContent;p.textContent=m?RASPOLOZENJE:u}s(r[+m]);'
          'q(".bbar a,.side a").forEach(function(a){var h=a.getAttribute("href");if(h==="/tokens"||h==="/trziste")a.classList.toggle("on",(h==="/trziste")===m)})}'
          'f();addEventListener("DOMContentLoaded",f);addEventListener("hashchange",f);document.fonts.ready.then(f)})()')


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


IMENA = {"Projekti": "Coini", "Projects": "Coins", "Tokeni": "Memecoini", "Tokens": "Memecoins"}     # a page and the way back to it are called what the bar calls them
NASLOV = re.compile(rf'(<title>|<h1[^>]*>|<a class="?(?:ms-nat|tkp-back)"? href="/(?:projekti|tokens)">)({"|".join(IMENA)})(?=</| ·)')
STARI_RED = re.compile(r'<nav class="ms-red.*?</nav>', re.S)


def _izbornik(path, lang, lit):
    """The pieces of the new menu for one page in the reader's language: (left menu, row of views, phone bar, overview, list of the search box, the word Danas).
    lit: the view the page says it is."""
    from ui import html as H, i18n
    P, tok = H.PET_NOVI, i18n.LANG.set(lang)
    try:
        H.otvori(lit)
        red = H.red(path, P)
        if path == "/kol":
            H.otvori("/kol#makro")
            red += H.red("/trziste", P).replace("<nav ", "<nav hidden ", 1)
        return (*map(i18n.translate, (H.side_menu(None, path, P), red, H.bottom_bar(path, pet=P), H.sve_html(P))), H._pages_json(P), i18n.t(H._ime("/pregled", P)))
    finally:
        H.otvori(None)
        i18n.LANG.reset(tok)


def okvir(html, path, lang, kad=None):
    """kad: (when the data of the page is from, True when that is long ago) for the top bar; None says nothing."""
    from ui import html as H
    if "<header class=top>" not in html:
        return html                                    # a fragment, the login, a page of the public site
    i = html.index("<main>") + len("<main>")
    m = STARI_RED.search(html, i)
    stari = m[0] if m else ""
    lit = re.search(r'href="([^"]+)" class="on', stari)
    lijevo, red, dolje, svega, popis, danas = _izbornik(path, lang, lit and lit[1])
    if stari.startswith('<nav class="ms-red"') and H.top_of(path) not in H.PET_NOVI:
        red += re.sub(r'<a href="/kol#makro".*?</a>', "", stari)          # the wallets and the influencers keep their own views, under the new row
    if red:
        red += f"<script>{KOL_JS.replace('RASPOLOZENJE', json.dumps(RASPOLOZENJE[lang], ensure_ascii=False)) if path == '/kol' else RED_JS}</script>"
    if path == "/kol":
        html = html.replace("'macro'", "'makro'")      # the translation reaches into the page's own script, where it is the name of this view
    html = html[:i] + (html[i:].replace(stari, red, 1) if stari else red + html[i:])
    a, b = LINIJA[lang]
    for rx, novo in ((r"<aside class=side .*?</aside>", lijevo), (r"<nav class=bbar.*?</nav>", dolje), (r"<dialog class=sve .*?</dialog>", svega),
                     (r"(?<=let P=)\[.*?\](?=;)", popis), (r"(?=</head>)", f"<style>{CSS}</style>"),
                     (r'(?<=<a class=brand href="/pregled" title=")[^"]*', danas), (r"(?<=<span class=si>)🔍", POVECALO),
                     (r"(?=<form class=srch )", f"<span class='ek-k{' ek-st' if kad and kad[1] else ''}'>{H.esc(kad[0]) if kad else ''}</span>"),
                     (r"(?=<header class=top>)", f'<div class=ek-p><span>{a}</span><a href="/pregled?novi=0">{b}</a></div>' if nacin() == "pregled" else "")):
        html = re.sub(rx, lambda _m: novo, html, count=1, flags=re.S)
    return NASLOV.sub(lambda m: m[1] + IMENA[m[2]], html)
