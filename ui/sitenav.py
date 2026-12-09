"""Navigation of the public site: one menu, grouped by topic, used everywhere.

Top bar (desktop dropdowns), ☰ phone menu, footer line and the landing page "Explore" block all come from MENU, so
every public page is reachable from every other page (internal links for SEO) and a new section is added in one place.

8.12. (revizija, prijedlog 7, paket IZBORNIK; vlasnik: "Odobravam sve prijedloge"): five groups that mirror the app's
menu: Tokens, Influencers, Market, Guide, Pricing (Tokeni, Influenceri, Tržište, Vodič, Cijene). The phone menu shows
each group's hub and at most PHONE more links (17 links; it had 36), the footer one line of the hubs (FOOT; 8 links
with Hackathon, it had 39). The desktop dropdowns keep every row the old menu had, under the new groups, so no public
page lost its link from the other pages. Pricing is the button the top bar and the phone menu already have.

Other modules can add items without touching this file: a module listed in PLUGINS may define
`nav_items(lang) -> [(group_key, href, label, description)]` (e.g. blog categories). A fifth element names the href
the item goes right after (it then joins that row's group). The group keys from before 8.12. still work (STARI).

9.12. (HK-STRANICE; owner: "izbornik ima beskonačno stavki, kako da sudac nađe to"): while ui/hackathon.MENU is on,
"Hackathon (judges)" is the FIRST group (ui/hackathon.nav_group) with two rows, the judges' page and the tracker; the
tracker and the Hackathon rows leave Market, and the footer starts with the judges' page instead of listing the tracker
and Hackathon (7 links). Every page of the cluster is one tap away through its bar (ui/hkbar).
"""
import importlib

from ui.html import esc

# group key -> (label, hub href, one-line description)
GROUPS = {
    "en": {"tokens": ("Tokens", "/solana-meme-coins", "Live data on the top 100 Solana meme coins"),
           "kols": ("Influencers", "/influencers", "Every crypto influencer call measured"),
           "market": ("Market", "/macro-situation", "Macro, launchpads and what survives after bonding"),
           "guide": ("Guide", "/blog", "Rug check, how to buy, tools, glossary and the blog"),
           "pricing": ("Pricing", "/pricing", "Plans and early access")},
    "hr": {"tokens": ("Tokeni", "/hr/solana-meme-coini", "Podaci uživo o top 100 Solana meme coina"),
           "kols": ("Influenceri", "/hr/influenceri", "Svaki poziv kripto influencera izmjeren"),
           "market": ("Tržište", "/hr/makro-situacija", "Makro, launchpadi i što preživi nakon bondanja"),
           "guide": ("Vodič", "/hr/blog", "Provjera ruga, kako kupiti, alati, rječnik i blog"),
           "pricing": ("Cijene", "/hr/cijene", "Planovi i rani pristup")},
}
# the group whose link is the button in the top bar and at the end of the phone menu (ui/public._shell, mobile())
CTA = "pricing"
# how many links the phone menu shows after a group's hub
PHONE = 3
# the group keys plugins used before 8.12.
STARI = {"coins": "tokens", "tools": "guide", "learn": "guide"}
# plugin rows that belong to Market whatever group their module names (ui/marketpub, ui/makrosit)
U_TRZISTE = ("/solana-market", "/hr/solana-trziste", "/macro-situation", "/hr/makro-situacija")

# the order inside a group is the order here; the phone menu shows the hub and the first PHONE rows after it
ITEMS = {
    "en": [
        ("tokens", "/solana-meme-coins", "Top 100 Solana meme coins", "Ranked by market cap, with charts"),
        ("tokens", "/solana-meme-coins/gainers", "Top gainers today", "Biggest 24 h price gains"),
        ("tokens", "/solana-meme-coins/trending", "Trending today", "Most traders in 24 h"),
        ("tokens", "/solana-meme-coins/new", "New coins", "Youngest coins in the top 100"),
        ("kols", "/influencers", "Influencer ranking", "Result, measured calls and verdict"),   # 8.12.
        ("kols", "/check-influencer", "Check an influencer", "Free: what their calls returned"),   # 28.11.
        ("kols", "/glossary/call-power", "How we score calls", "What call power means"),
        ("kols", "/glossary/kol", "What is a KOL?", "Crypto influencers explained"),
        ("market", "/solana-launchpads", "Launchpads", "pump.fun and the other launchpads in numbers"),
        ("market", "/graduation-survival", "Graduation survival", "pump.fun, letsbonk, bags after bonding"),   # 2.12.
        ("guide", "/blog", "Blog", "All articles"),
        ("guide", "/rug-check", "Rug check", "Safety score for every coin"),
        ("guide", "/how-to-buy", "How to buy", "Step-by-step for every coin"),
        ("guide", "/best-crypto-tools", "Best crypto tools", "The full comparison"),
        ("guide", "/glossary", "Crypto glossary", "Terms explained in plain words"),
        ("guide", "/methodology", "How we measure", "Out of sample, after real cost"),   # 28.11.
        ("pricing", "/pricing", "Pricing", "Plans and early access"),
    ],
    "hr": [
        ("tokens", "/hr/solana-meme-coini", "Top 100 Solana meme coina", "Po market capu, s grafovima"),
        ("tokens", "/hr/solana-meme-coini/rastuci", "Najveći rast danas", "Najveći skok cijene u 24 h"),
        ("tokens", "/hr/solana-meme-coini/popularni", "Popularni danas", "Najviše tradera u 24 h"),
        ("tokens", "/hr/solana-meme-coini/novi", "Novi coini", "Najmlađi coini u top 100"),
        ("kols", "/hr/influenceri", "Ljestvica influencera", "Rezultat, izmjereni pozivi i presuda"),   # 8.12.
        ("kols", "/hr/provjeri-influencera", "Provjeri influencera", "Besplatno: što su donijeli pozivi"),   # 28.11.
        ("kols", "/hr/rjecnik/moc-poziva", "Kako ocjenjujemo pozive", "Što znači moć poziva"),
        ("kols", "/hr/rjecnik/kol", "Što je KOL?", "Kripto influenceri objašnjeni"),
        ("market", "/hr/solana-launchpadi", "Launchpadi", "pump.fun i ostali launchpadi u brojkama"),
        ("market", "/hr/prezivljavanje-nakon-bondanja", "Preživljavanje nakon bondanja", "pump.fun, letsbonk, bags nakon bondanja"),
        ("guide", "/hr/blog", "Blog", "Svi članci"),
        ("guide", "/hr/provjera", "Provjera ruga", "Sigurnosna ocjena za svaki coin"),
        ("guide", "/hr/kako-kupiti", "Kako kupiti", "Korak po korak za svaki coin"),
        ("guide", "/hr/najbolji-kripto-alati", "Najbolji kripto alati", "Cijela usporedba"),
        ("guide", "/hr/rjecnik", "Kripto rječnik", "Pojmovi objašnjeni jednostavno"),
        ("guide", "/hr/metodologija", "Kako mjerimo", "Izvan uzorka, nakon stvarnog troška"),   # 28.11.
        ("pricing", "/hr/cijene", "Cijene", "Planovi i rani pristup"),
    ],
}
# the footer line: these rows of the menu, in this order, each only while the menu has it ("Hackathon" stays right after
# the tracker link until ui/hackathon.MENU takes it out of the menu). Pricing, the methodology, the free check, the
# cookie settings and the language switch are the footer's own second line (ui/public._foot_extra,
# ui/naslovnica.footer_html), so they are not repeated here.
FOOT = {
    "en": ("/solana-meme-coins", "/influencers", "/macro-situation", "/graduation-survival", "/hackathon", "/rug-check",
           "/how-to-buy", "/blog"),
    "hr": ("/hr/solana-meme-coini", "/hr/influenceri", "/hr/makro-situacija", "/hr/prezivljavanje-nakon-bondanja",
           "/hr/hackathon", "/hr/provjera", "/hr/kako-kupiti", "/hr/blog"),
}

PLUGINS = ("ui.blog", "ui.coinseo", "ui.botguides", "ui.marketpub", "ui.makrosit",   # 4.12.: Macro situation
           "makroinf.public",   # 15.11.: the macro influencers, next to the influencer ranking, only while published
           "ui.hackathon")   # 8.12.: "Hackathon" after the tracker link; off with ui/hackathon.MENU (after 22.12.)


def _tools_items(lang):
    try:
        from ui import toolsdata as T
    except Exception:  # noqa: BLE001
        return []
    base = "/best-crypto-tools/" if lang == "en" else "/hr/najbolji-kripto-alati/"
    taken = {n for _k, _h, n, _d in ITEMS[lang]}   # a category named like a fixed row (Provjera ruga) says what it is
    note = "Tools compared" if lang == "en" else "Usporedba alata"
    return [("guide", base + c[f"{lang}_slug"], c[lang]["short"], note if c[lang]["short"] in taken else "")
            for c in T.CATS]


def _items(lang):
    """Every menu row as (group key, href, label, description, the href it follows or None): the fixed rows, the tool
    categories, then what the plugins add. Old group keys are mapped to the new groups (STARI, U_TRZISTE) and a row
    that follows another one joins that row's group."""
    raw = list(ITEMS[lang]) + _tools_items(lang)
    for mod in PLUGINS:
        try:
            fn = getattr(importlib.import_module(mod), "nav_items", None)
            if fn:
                raw += [tuple(x) for x in fn(lang)]
        except Exception:  # noqa: BLE001  (a broken plugin must not take the menu down)
            pass
    out = []
    for k, h, n, d, *after in raw:
        k = "market" if h in U_TRZISTE else STARI.get(k, k)
        out.append([k, h, n, d, after[0] if after else None])
    group = {h: k for k, h, _n, _d, _a in out}
    for row in out:
        if row[4] in group:
            row[0] = group[row[4]]
    return out


def _hk_group(lang):
    """(label, hub, desc) of the Hackathon group while ui/hackathon.MENU is on, else None."""
    try:
        from ui import hackathon
        g = hackathon.nav_group(lang)
    except Exception:  # noqa: BLE001 - a broken module never takes the menu down
        return None
    return tuple(g) if g else None


def groups(lang):
    """GROUPS in display order: the Hackathon group first while it is on (9.12.)."""
    lang = "en" if lang == "en" else "hr"
    hk = _hk_group(lang)
    return {"hackathon": hk, **GROUPS[lang]} if hk else dict(GROUPS[lang])


def _menu(lang):
    """[(key, label, hub, desc, [(href, label, desc, the href it follows or None)])]: see menu()."""
    lang = "en" if lang == "en" else "hr"
    items = _items(lang)
    seen, out = set(), []
    for key, (label, hub, desc) in groups(lang).items():
        rows, later = [], []
        for k, h, n, d, after in items:
            if k == key and h not in seen:
                seen.add(h)
                (later if after else rows).append((h, n, d, after))
        for r in later:
            i = next((j + 1 for j, x in enumerate(rows) if x[0] == r[3]), len(rows))
            rows.insert(i, r)
        first = [r for r in rows if r[0] == hub] or [(hub, label, desc, None)]   # the hub leads its group
        out.append((key, label, hub, desc, first[:1] + [r for r in rows if r[0] != hub]))
    return out


def menu(lang):
    """[(key, label, hub, desc, [(href, label, desc)])] in display order; the first row of a group is its hub."""
    return [(k, label, hub, desc, [r[:3] for r in rows]) for k, label, hub, desc, rows in _menu(lang)]


def nav(lang):
    """Desktop top bar: each group is a link to its hub with a dropdown (CSS only, works on hover and keyboard focus).
    The group of the top bar's own button (CTA) has no dropdown; a long group opens in two columns."""
    out = []
    for k, label, hub, _d, rows in menu(lang):
        if k == CTA:
            continue
        dd = "".join(f"<a href={h}><b>{esc(n)}</b>" + (f"<span>{esc(d)}</span>" if d else "") + "</a>"
                     for h, n, d in rows)
        cls = "'ddm ddw'" if len(rows) > 12 else "ddm"
        lab = esc(label)
        if k == "hackathon" and " (" in label:   # 9.12.: "(judges)" only where the top bar has room
            a, b = label.split(" (", 1)
            lab = f"{esc(a)}<span class=hkj> ({esc(b)}</span>"
        hk = " hkdd" if k == "hackathon" else ""   # 9.12.: the bar with this group goes ☰ below 960 px (CSS)
        out.append(f"<div class='dd hm{hk}'><a class=lnk href={hub} aria-haspopup=true aria-expanded=false>{lab} <i>▾</i></a>"
                   f"<div class={cls}>{dd}</div></div>")
    return "".join(out) + DD_JS


# Touch screens have no hover: the first tap on a group opens its dropdown, a second tap opens the hub page.
# A tap/click outside or Esc closes it. On a mouse the dropdown opens on hover and stays ~0.3 s after the
# pointer leaves (CSS above), so moving down to an item never closes it.
DD_JS = ("<script>(function(){if(window.__dd)return;window.__dd=1;var T=matchMedia('(hover:none)');"
         "function shut(k){document.querySelectorAll('.dd.open').forEach(function(d){if(d!==k){d.classList.remove('open');"
         "d.firstChild.setAttribute('aria-expanded','false')}})}"
         "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('.dd>.lnk');"
         "if(a){var d=a.parentNode;if(T.matches&&!d.classList.contains('open')){e.preventDefault();shut(d);"
         "d.classList.add('open');a.setAttribute('aria-expanded','true');return}}"
         "if(!(e.target.closest&&e.target.closest('.dd')))shut()});"
         "document.addEventListener('keydown',function(e){if(e.key==='Escape'){shut();"
         "if(document.activeElement&&document.activeElement.closest&&document.activeElement.closest('.dd'))document.activeElement.blur()}})"
         "})()</script>")


def mobile(lang):
    """Phones: ☰ opens the groups (a <details> element, no JS): under each name the group's hub and at most PHONE
    more links, then the one button (the CTA group: the prices page, 28.11.). 4 x (1 + 3) + 1 = 17 links at most;
    9.12.: + the Hackathon group's hub alone while it is on (its tracker row would otherwise fill Market's place)."""
    lang = "en" if lang == "en" else "hr"
    groups, cta = [], None
    for k, label, hub, _d, rows in menu(lang):
        if k == CTA:
            cta = (hub, label)
            continue
        more = 0 if k == "hackathon" else PHONE   # 9.12.: the judges' page only; its bar links the rest
        groups.append(f"<p class=mg>{esc(label)}</p>" + "".join(f"<a href={h}>{esc(n)}</a>" for h, n, _x in rows[:1 + more]))
    home, req = cta or (("/pricing", "Pricing") if lang == "en" else ("/hr/cijene", "Cijene"))
    return (f"<details class=mnav><summary aria-label=Menu>☰</summary><div>{''.join(groups)}"
            f"<a class='btn p sm' href={home}>{esc(req)}</a></div></details>")


def footer(lang):
    """One line of links under every public page: the rows of FOOT the menu has (7 links). 9.12.: while the Hackathon
    group is on, its page comes first and the tracker and Hackathon entries of FOOT are left out (both are one tap
    away from it)."""
    lang = "en" if lang == "en" else "hr"
    m = menu(lang)
    by = {h: n for _k, _l, _h, _d, rows in m for h, n, _x in rows}
    hk = next((rows for k, _l, _h, _d, rows in m if k == "hackathon"), None)
    hrefs = FOOT[lang]
    if hk:
        moved = {h for h, _n, _x in hk}
        hrefs = (hk[0][0],) + tuple(h for h in hrefs if h not in moved)
    return "<p class=fcols>" + "".join(f"<a href={h}>{esc(by[h])}</a>" for h in hrefs if h in by) + "</p>"


def explore(lang):
    """Landing page: one card per group with its links."""
    out = []
    for k, label, hub, desc, rows in menu(lang):
        if k == CTA:
            continue
        links = "".join(f"<a href={h}>{esc(n)} →</a>" for h, n, _d in rows[:8])
        out.append(f"<div class=exc><a class=exh href={hub}><b>{esc(label)}</b><span>{esc(desc)}</span></a>"
                   f"<div class=exl>{links}</div></div>")
    return f"<div class=exg>{''.join(out)}</div>"


def _fmt_usd(x):
    if not x:
        return "–"
    for d, u in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= d:
            return f"${x / d:.1f}{u}"
    return f"${x:.0f}"


def coin_board(lang):
    """Landing page: interactive live board (tabs Top / Gainers / Trending / New) of the top Solana meme coins.
    Every row is a real link to the coin page, all tabs are in the HTML (crawlable), a few lines of JS switch them."""
    try:
        from ui import coins as K
        from ui import coinseo as CS
        from ui import tokenicons as TI
        rows = K.shown()   # 8.12. (vrata): the same gated set as the top list
    except Exception:  # noqa: BLE001
        return ""
    if len(rows) < 8:
        return ""
    en = lang == "en"
    prof = "/coin/" if en else "/hr/coin/"
    tabs = [("top", "Top 100" if en else "Top 100", rows, "/solana-meme-coins" if en else "/hr/solana-meme-coini")]
    for kind, name in (("gainers", "Gainers" if en else "Rast"), ("trending", "Trending" if en else "Popularni"),
                       ("new", "New" if en else "Novi")):
        try:
            tabs.append((kind, name, CS._pick(kind, list(rows)), CS.LISTS[kind][lang]))
        except Exception:  # noqa: BLE001
            pass
    head, panes = [], []
    for i, (kind, name, lst, more) in enumerate(tabs):
        lst = lst[:8]
        if not lst:
            continue
        top = max(abs(x.get("chg24h") or 0) for x in lst) or 1
        trs = []
        for x in lst:
            c = x.get("chg24h") or 0
            w = max(3, min(100, abs(c) / top * 100))
            # 15.11. (vlasnik: "slike se ne učitavaju"): from our own address, small and cached (ui/tokenicons); the
            # links in Jupiter's list (ipfs.io, Pinata) are blocked in the browser for ~40 % of the coins
            icon = TI.img(x.get("mint")) or "<i></i>"
            trs.append(f"<a class=br href={prof}{x['slug']}>{icon}<b>{esc(x['symbol'] or '')}</b>"
                       f"<span class=bm>{_fmt_usd(x.get('mcap'))}</span>"
                       f"<span class=bb><em class={'up' if c >= 0 else 'dn'} style='width:{w:.0f}%'></em></span>"
                       f"<span class='bc {'up' if c >= 0 else 'dn'}'>{c:+.1f}%</span></a>")
        head.append(f"<button type=button data-t={kind} class='{'on' if i == 0 else ''}'>{name}</button>")
        panes.append(f"<div class=bp data-p={kind}{'' if i == 0 else ' hidden'}>{''.join(trs)}"
                     f"<a class=bmore href={more}>{'See the full list' if en else 'Cijela lista'} →</a></div>")
    js = ("document.querySelectorAll('.board').forEach(b=>b.querySelectorAll('button[data-t]').forEach(t=>t.onclick=()=>{"
          "b.querySelectorAll('button[data-t]').forEach(x=>x.classList.toggle('on',x===t));"
          "b.querySelectorAll('.bp').forEach(p=>p.hidden=p.dataset.p!==t.dataset.t)}))")
    title = "Solana meme coins right now" if en else "Solana meme coini upravo sada"
    note = "24 h change · updated every 3 hours" if en else "Promjena u 24 h · osvježava se svaka 3 sata"
    return (f"<div class=board><div class=bt><b>{title}</b><span>{note}</span></div><div class=btabs>{''.join(head)}</div>"
            f"{''.join(panes)}</div><script>{js}</script>")


CSS = """
@media(max-width:1180px){.hkj{display:none}}
/* 9.12. (second review): with the Hackathon group the desktop bar needs about 860 px; from 761 px up its labels
   wrapped and Pricing went off the screen (iPad portrait). While the group is there: the phone menu up to 960 px. */
@media(max-width:960px){nav.top .w:has(.hkdd) .hm{display:none}nav.top .w:has(.hkdd) .mnav{display:block}}
.dd{position:relative}.dd>.lnk i{font-style:normal;font-size:10px;opacity:.6}
nav.top{z-index:100}
.ddm{display:grid;gap:2px;visibility:hidden;opacity:0;transform:translateY(4px);position:absolute;left:-14px;top:100%;padding:10px;
background:#fff;border:1px solid var(--line);border-radius:16px;min-width:280px;max-height:calc(100vh - 80px);overflow:auto;
box-shadow:0 24px 60px -24px rgba(11,18,32,.35);z-index:100;transition:opacity .15s .3s,transform .15s .3s,visibility 0s .45s}
.dd:hover .ddm,.dd:focus-within .ddm,.dd.open .ddm{visibility:visible;opacity:1;transform:none;transition-delay:0s}
.dd:before{content:"";position:absolute;left:-14px;right:-14px;top:100%;height:14px}
.ddm a{display:block;padding:9px 12px;border-radius:10px}.ddm a:hover{background:var(--soft)}
.ddm b{display:block;font-size:14.5px;font-weight:600;color:var(--fg)}.ddm span{display:block;font-size:12.5px;color:var(--mut)}
.ddm.ddw{grid-template-columns:1fr 1fr;column-gap:6px;min-width:560px;left:auto;right:-14px;
 max-height:calc(100vh - 64px);overflow-y:auto}
@media(max-width:1100px){.ddm.ddw{grid-template-columns:1fr;min-width:280px;left:-14px;right:auto}}
.mnav{display:none;position:relative}.mnav summary{list-style:none;cursor:pointer;font-size:22px;line-height:1;padding:6px 4px}
.mnav summary::-webkit-details-marker{display:none}.mnav summary:after{content:none!important}
.mnav>div{position:absolute;right:0;top:44px;background:#fff;border:1px solid var(--line);border-radius:16px;padding:8px 8px 10px;
width:min(300px,86vw);max-height:75vh;overflow:auto;box-shadow:0 20px 50px -20px rgba(11,18,32,.35);display:grid;gap:0;z-index:40}
.mnav>div a{padding:9px 12px;border-radius:10px;font-weight:520;font-size:15px}.mnav>div a:hover{background:var(--soft)}
.mnav .mg{margin:10px 12px 2px;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--mut)}
.mnav>div a.btn{display:flex!important;margin-top:8px;color:#fff}
@media(max-width:760px){.mnav{display:block}}
.fcols{display:flex;flex-wrap:wrap;justify-content:center;gap:8px 20px;margin:0 auto 14px;max-width:1040px}
.fcols a{color:var(--fg);font-size:14px;font-weight:550}.fcols a:hover{color:var(--acc)}
.exg{margin-top:22px;display:grid;grid-template-columns:repeat(4,1fr);gap:14px}@media(max-width:960px){.exg{grid-template-columns:1fr 1fr}}
@media(max-width:560px){.exg{grid-template-columns:1fr}}
.exc{border:1px solid var(--line);border-radius:20px;padding:20px;background:#fff}
.exh{display:block;margin-bottom:10px}.exh b{display:block;font-size:18px;color:var(--fg)}.exh span{color:var(--mut);font-size:14px}
.exl{display:grid;gap:4px}.exl a{color:var(--acc);font-size:14.5px;font-weight:550}
.board{border:1px solid var(--line);border-radius:24px;background:#fff;padding:22px;box-shadow:0 30px 60px -40px rgba(11,18,32,.25);
max-width:760px;margin:0 auto}
.bt{display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}.bt b{font-size:18px}.bt span{color:var(--mut);font-size:13px}
.btabs{display:flex;gap:6px;margin:14px 0 10px;flex-wrap:wrap}.btabs button{border:1px solid var(--line);background:#fff;border-radius:999px;
padding:7px 14px;font:inherit;font-size:14px;cursor:pointer;color:var(--mut)}.btabs button.on{background:var(--fg);color:#fff;border-color:var(--fg)}
.br{display:grid;grid-template-columns:24px 90px 70px 1fr 66px;gap:10px;align-items:center;padding:9px 6px;border-radius:12px}
.br:hover{background:var(--soft)}.br img,.br i{width:22px;height:22px;border-radius:50%;background:#eef;display:block}
.br b{font-size:15px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.bm{color:var(--mut);font-size:13px;font-variant-numeric:tabular-nums}
.bb{height:8px;background:var(--soft);border-radius:8px;overflow:hidden}.bb em{display:block;height:100%;border-radius:8px}
.bb em.up{background:#22c55e}.bb em.dn{background:#ef4444}
.bc{text-align:right;font-weight:650;font-size:14px;font-variant-numeric:tabular-nums}.bc.up{color:#16a34a}.bc.dn{color:#dc2626}
.bmore{display:block;text-align:center;margin-top:8px;color:var(--acc);font-weight:600;font-size:14.5px}
@media(max-width:520px){.br{grid-template-columns:22px 1fr 60px 64px}.bb{display:none}.board{padding:16px}}
"""
