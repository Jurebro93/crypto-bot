"""/obavijesti: the notification centre in the app (25.12.2026., vlasnik: "treba dodati obavijesti ... Može biti više
kategorija obavijesti"). The rows come finished, in both languages, from upozorenja/centar.py; nothing is computed here.

    broj_json(user)          GET /obavijesti/broj: the number on the bell. Asked once after a page has loaded, at most every two
                             minutes per tab (ui/html.ZV_JS); the server answers from memory for a minute
    page(user, qs)           GET /obavijesti (?k=<category>, ?prije=<id> = older): built per user, never cached, writes nothing
    post(path, form, user)   vidio (the page was opened), procitaj (one row was tapped), sve (all read), postavi (a category
                             on or off); run_ui.py has checked the Origin and the form token

Everything is written in both languages here and marked translate=no, so nothing goes to the translation queue.
ui/obavijesti.py is another thing: the owner's own notices about sign-ups.
"""
import datetime as dt
import json
import time

from ui import i18n
from ui.html import IKONE, _SVG, esc

PATH = "/obavijesti"
MAKRO = "/trziste?v=makro"
BROJ = "/obavijesti/broj"
POSTS = ("/obavijesti/vidio", "/obavijesti/procitaj", "/obavijesti/sve", "/obavijesti/postavi")
T = {
    "hr": dict(
        naslov="Obavijesti", sve="Sve", procitano="Označi sve kao pročitano", novo="novo", danas="Danas", jucer="Jučer",
        starije="Starije obavijesti", primam="Što želim primati", ukljuceno="Uključeno", iskljuceno="Isključeno",
        postavke_p="Isključena vrsta ne broji se na zvoncu i nije pod „Sve”.",
        prazno="Još nema obavijesti. Javit ćemo kad se dogodi nešto važno.", prazno_k="Ovdje trenutačno nema obavijesti.",
        tiho="Ovdje javljamo samo novi poziv za token i kad netko promijeni mišljenje. Zadnjih dana toga nije bilo.", off="isključeno",
        sve_off="Isključio si sve vrste obavijesti. Uključi ih ispod.", upoz="Upozorenja za tokene koje pratiš",
        nfa="Ovo su činjenice iz naših podataka, ne preporuka. Nije financijski savjet.",
        kat={"influenceri": "Influenceri", "veliki": "Veliki igrači", "trziste": "Bitcoin i tržište",
             "moji": "Moji tokeni i novčanici", "nalazi": "Nalazi", "novo": "Novo u aplikaciji"},
        opis={"influenceri": "Novi poziv influencera kojeg pratiš ili jednog od najboljih, i kad netko promijeni mišljenje.",
              "veliki": "Kad jedan od najvećih računa otvori, zatvori ili okrene veliku okladu.",
              "trziste": "Nagli skok ili pad Bitcoina i kad se promijeni naš zaključak.",
              "moji": "Tokeni za koje si uključio upozorenje i novčanici s našeg popisa.",
              "nalazi": "Kad nešto što mjerimo prođe našu provjeru.", "novo": "Nove mogućnosti aplikacije."},
        uz={"kit": "Pozicije čitamo nekoliko puta dnevno, pa vijest može kasniti nekoliko sati.",
            "nalaz": "Tako je bilo dosad, ne znači da će se ponoviti."}),
    "en": dict(
        naslov="Notifications", sve="All", procitano="Mark all as read", novo="new", danas="Today", jucer="Yesterday",
        starije="Older notifications", primam="What I want to receive", ukljuceno="On", iskljuceno="Off",
        postavke_p="A type that is off is not counted on the bell and not shown under “All”.",
        prazno="No notifications yet. We will tell you when something important happens.", prazno_k="Nothing here right now.",
        tiho="Here we only tell you about a new call on a token and when someone changes their mind. There was none in the last days.", off="off",
        sve_off="You turned off every type. Turn them on below.", upoz="Alerts for the tokens you follow",
        nfa="These are facts from our data, not a recommendation. Not financial advice.",
        kat={"influenceri": "Influencers", "veliki": "Big players", "trziste": "Bitcoin and market",
             "moji": "My tokens and wallets", "nalazi": "Findings", "novo": "New in the app"},
        opis={"influenceri": "A new call by an influencer you follow or one of the best, and when someone changes their mind.",
              "veliki": "When one of the largest accounts opens, closes or turns around a large bet.",
              "trziste": "A sudden Bitcoin jump or fall, and when our conclusion changes.",
              "moji": "Tokens you turned alerts on for and the wallets on our list.",
              "nalazi": "When something we measure passes our check.", "novo": "New things in the app."},
        uz={"kit": "We read the positions a few times a day, so the news can be a few hours old.",
            "nalaz": "That is how it was so far; it may not repeat."}),
}
MJ_HR = ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna", "listopada",
         "studenoga", "prosinca")
MJ_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
IKONA = {
    "influenceri": IKONE["/kol"], "trziste": IKONE["/trziste"], "moji": IKONE["/wallets"],
    "veliki": _SVG.format('<path d="M8 20V5"/><path d="M4 9l4-4 4 4"/><path d="M16 4v15"/><path d="M12 15l4 4 4-4"/>'),
    "nalazi": _SVG.format('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/><path d="M8.5 11l2 2 3.5-3.5"/>'),
    "novo": _SVG.format('<path d="M12 4l1.8 5.2L19 11l-5.2 1.8L12 18l-1.8-5.2L5 11l5.2-1.8z"/>'),
}
CSS = """<style>
.obv{max-width:680px}.obv form{margin:0}
.obv .obv-g{display:flex;align-items:center;justify-content:space-between;gap:6px 14px;flex-wrap:wrap}
.obv .obv-sve{all:unset;box-sizing:border-box;cursor:pointer;font-size:15px;color:var(--acc);padding:11px 0;min-height:44px}
.obv .obv-c{display:flex;gap:8px;overflow-x:auto;margin:12px -16px 0;padding:2px 16px 6px;scrollbar-width:none}
.obv .obv-c::-webkit-scrollbar{display:none}
.obv .obv-c a{flex:none;font-size:15px;line-height:20px;padding:10px 14px;border-radius:999px;background:var(--soft);color:var(--fg);
 text-decoration:none;white-space:nowrap}.obv .obv-c a.on{background:var(--fg);color:#fff}
.obv .obv-c a.ne:not(.on){color:var(--mut)}
.obv h2{font-size:15px;font-weight:600;color:var(--mut);letter-spacing:0;margin:22px 0 2px}.obv form+h2{margin-top:4px}
.obv .obv-r{display:flex;gap:12px;padding:14px 0;border-bottom:1px solid var(--line);color:var(--fg);text-decoration:none}
.obv .obv-i{flex:none;width:36px;height:36px;border-radius:50%;background:var(--soft);display:grid;place-items:center}
.obv .obv-i svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.obv .obv-m{flex:1;min-width:0}.obv .obv-t{display:block;font-size:16px;line-height:1.4;overflow-wrap:anywhere}
.obv .obv-s{display:block;font-size:14px;line-height:1.4;color:var(--mut);margin:3px 0 0}
.obv .obv-r.nov .obv-t{font-weight:650}.obv .obv-d{display:none;flex:none;width:9px;height:9px;border-radius:50%;background:var(--acc);margin:7px 2px 0 0}
.obv .obv-r.nov .obv-d{display:block}a.obv-r:hover .obv-t{color:var(--acc)}
.obv .obv-jos{display:inline-block;padding:14px 0;font-size:15px;color:var(--acc);text-decoration:none}
.obv details{margin:30px 0 0;padding:0;border:1px solid var(--line);border-radius:18px}
.obv summary{cursor:pointer;font-size:16px;font-weight:600;padding:14px 16px;min-height:20px}
.obv .obv-o{display:flex;align-items:center;gap:14px;padding:12px 16px;border-top:1px solid var(--line)}
.obv .obv-o b{display:block;font-size:16px;font-weight:600}.obv .obv-o .obv-m span{display:block;font-size:14px;line-height:1.35;color:var(--mut)}
.obv .obv-p{all:unset;box-sizing:border-box;flex:none;cursor:pointer;width:52px;height:44px;display:grid;place-items:center}
.obv .obv-p i{display:block;width:48px;height:28px;border-radius:999px;background:var(--line2);position:relative;transition:background .15s}
.obv .obv-p i::after{content:"";position:absolute;top:3px;left:3px;width:22px;height:22px;border-radius:50%;background:#fff;transition:left .15s}
.obv .obv-p[aria-checked=true] i{background:var(--acc)}.obv .obv-p[aria-checked=true] i::after{left:23px}
.obv .obv-p:focus-visible i,.obv .obv-sve:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.obv .obv-w{margin:0;padding:0 16px 12px;font-size:14px;color:var(--mut)}
@media(min-width:900px){.obv .obv-c{flex-wrap:wrap;overflow:visible;margin:12px 0 0;padding:0 0 6px}}
</style>"""
# opening the page clears the bell, a tap marks its row as read; without a script the links and the button still work
JS = """<script>(function(){var r=document.querySelector(".obv"),m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);if(!r||!window.fetch)return;
function p(u,i){return fetch(u,{method:"POST",keepalive:true,credentials:"same-origin",headers:{"Content-Type":"application/x-www-form-urlencoded"},
body:"ajax=1&i="+i+"&_csrf="+(m?m[2]:"")})}
var d=r.getAttribute("data-do");if(d>0)addEventListener("load",function(){p("/obavijesti/vidio",d).then(function(x){if(x.ok&&window.zvBroj)window.zvBroj(0)}).catch(function(){})});
r.addEventListener("click",function(e){var a=e.target.closest("a.obv-r.nov");if(a){a.classList.remove("nov");p("/obavijesti/procitaj",a.getAttribute("data-i")).catch(function(){})}});
r.addEventListener("submit",function(e){var f=e.target,b=f.querySelector(".obv-p");if(!b)return;e.preventDefault();if(b.getAttribute("aria-busy"))return;
var k=f.k.value,on=f.u.value=="1",x=r.querySelector(".obv-x[data-k="+k+"]");b.setAttribute("aria-busy","true");
fetch(f.action,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:"ajax=1&k="+k+"&u="+f.u.value+"&_csrf="+(m?m[2]:"")})
.then(function(o){if(!o.ok)throw 0;f.u.value=on?"0":"1";b.setAttribute("aria-checked",on);b.title=b.getAttribute(on?"data-on":"data-off");
if(x){x.hidden=on;x.parentNode.classList.toggle("ne",!on)}b.removeAttribute("aria-busy")}).catch(function(){f.submit()})});
var c=r.querySelector(".obv-c a.on");if(c)c.parentNode.scrollLeft=c.offsetLeft-c.parentNode.offsetLeft-16})();</script>"""


def _j():
    return "en" if i18n.is_en() else "hr"


def broj_json(user):
    from upozorenja import centar
    n = centar.broj(user)
    return json.dumps({"n": n if n is None or n < 10 else "9+"}).encode()


def _prije(s, j):
    s = max(0, s)
    n, hr, en = (s // 60, "min", "min") if s < 3600 else (s // 3600, "h", "h") if s < 86400 else (s // 86400, "d", "d")
    if not n:
        return "upravo sada" if j == "hr" else "just now"
    return f"prije {n} {hr}" if j == "hr" else f"{n} {en} ago"


def _dan(ts, now, j):
    from upozorenja import centar
    a, b = dt.datetime.fromtimestamp(ts, centar.TZ).date(), dt.datetime.fromtimestamp(now, centar.TZ).date()
    if a == b:
        return T[j]["danas"]
    if (b - a).days == 1:
        return T[j]["jucer"]
    return f"{a.day}. {MJ_HR[a.month - 1]}" if j == "hr" else f"{a.day} {MJ_EN[a.month - 1]}"


def _veza(href):
    """A row saved before 25.12. leads to the public macro page: shown, it leads to the same part inside the app."""
    old = "/macro-situation"
    return MAKRO + href[len(old):] if href.partition("#")[0] == old else href


def _redak(r, now, j):
    t = T[j]
    uz = t["uz"].get(r["vrsta"])
    return (f'<a class="obv-r{" nov" if r["novo"] else ""}" data-i={r["id"]} href="{esc(_veza(r["href"]))}">'
            f'<span class=obv-i>{IKONA[r["kat"]]}</span><span class=obv-m><span class=obv-t>{esc(r[j])}</span>'
            f'<span class=obv-s>{esc(_prije(now - r["ts"], j))} · {esc(t["kat"][r["kat"]])}{". " + esc(uz) if uz else ""}</span></span>'
            f'<span class=obv-d role=img aria-label="{esc(t["novo"])}"></span></a>')


def page(user, qs=None, now=None):
    """(title, body) for one user, in the reader's language. Read-only."""
    from upozorenja import centar
    now, qs, j = int(time.time() if now is None else now), qs or {}, _j()
    t = T[j]
    kat = qs.get("k") if qs.get("k") in centar.KATEGORIJE else None
    prije = int(qs["prije"]) if (qs.get("prije") or "").isdecimal() and len(qs["prije"]) < 16 else None
    d = centar.lista(user, kat, prije, now)
    kats = [k for k in centar.KATEGORIJE if k != "moji" or d["moje"]]
    chips = "".join(f'<a href="{PATH}{"?k=" + k if k else ""}" class="{("on" if k == kat else "") + (" ne" if k in d["off"] else "")}"'
                    f'{" aria-current=page" if k == kat else ""}>{esc(t["kat"][k] if k else t["sve"])}'
                    + (f'<span class=obv-x data-k={k}{"" if k in d["off"] else " hidden"}> ({esc(t["off"])})</span>' if k else "") + "</a>"
                    for k in [None, *kats])
    redovi, dan = [], None
    for r in d["redovi"]:
        x = _dan(r["ts"], now, j)
        if x != dan:
            redovi.append(f"<h2 class=nosec>{esc(x)}</h2>")
            dan = x
        redovi.append(_redak(r, now, j))
    if kat == "influenceri" and not prije and not any(r["ts"] > now - 2 * 86400 for r in d["redovi"]):
        redovi.insert(0, f'<p class=ms-hint style="margin-top:18px">{esc(t["tiho"])}</p>')
    elif not d["redovi"]:
        redovi.append(f'<p class=ms-hint style="margin-top:26px">'
                      f'{esc(t["prazno_k"] if kat or prije else t["sve_off"] if set(kats) <= d["off"] else t["prazno"])}</p>')
    if d["jos"]:
        redovi.append(f'<a class=obv-jos href="{PATH}?{"k=" + kat + "&amp;" if kat else ""}prije={d["jos"]}">{esc(t["starije"])}</a>')
    sve = (f'<form method=post action="{POSTS[2]}"><input type=hidden name=i value={d["do"]}>'
           f'<button class=obv-sve type=submit>{esc(t["procitano"])}</button></form>'
           if any(r["novo"] for r in d["redovi"]) and not prije else "")
    prekidaci = "".join(
        f'<form class=obv-o method=post action="{POSTS[3]}"><input type=hidden name=k value={k}>'
        f'<input type=hidden name=u value={int(k in d["off"])}><span class=obv-m><b>{esc(t["kat"][k])}</b>'
        f'<span>{esc(t["opis"][k])}</span></span><button class=obv-p type=submit role=switch aria-checked={"false" if k in d["off"] else "true"} '
        f'aria-label="{esc(t["kat"][k])}" title="{esc(t["iskljuceno" if k in d["off"] else "ukljuceno"])}" '
        f'data-on="{esc(t["ukljuceno"])}" data-off="{esc(t["iskljuceno"])}"><i></i></button></form>'
        for k in kats)
    body = (CSS + f'<div class="ms-page obv" translate=no lang={j} data-do={0 if kat or prije else d["do"]}>'
            f'<div class=ms-top><h1 class=ms-h1 translate=no>{esc(t["naslov"])}</h1></div>'
            f'<nav class=obv-c aria-label="{esc(t["naslov"])}">{chips}</nav>{sve}' + "".join(redovi)
            + f'<details id=postavke{" open" if qs.get("p") == "1" else ""}><summary>{esc(t["primam"])}</summary>{prekidaci}'
            f'<p class=obv-w style="padding-top:12px;border-top:1px solid var(--line)">{esc(t["postavke_p"])}</p></details>'
            + (f'<p class=ms-hint><a href="/upozorenja">{esc(t["upoz"])}</a></p>' if d["moje"] else "")
            + f'<p class=ms-hint>{esc(t["nfa"])}</p></div>' + JS)
    return t["naslov"], body


def post(path, form, user):
    """One of the four forms -> (ok, the address to go back to)."""
    from upozorenja import centar
    if path == POSTS[3]:
        return centar.postavi(user, form.get("k"), form.get("u") == "1"), PATH + "?p=1#postavke"
    i = form.get("i") or ""
    if not i.isdecimal() or len(i) > 15:
        return False, PATH
    return {POSTS[0]: centar.vidio, POSTS[1]: centar.procitaj, POSTS[2]: centar.procitaj_sve}[path](user, int(i)), PATH
