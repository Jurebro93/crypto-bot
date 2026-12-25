"""Nacrti objava, the owner's page /objave (25.12.2026.): at most a few short drafts a day from our own data (objave/), in Croatian and
English. He copies one and posts it himself, or dismisses it. Nothing is posted or sent from here.

The caller (run_ui.py) checks the owner BEFORE this module is asked for anything. On every view each fact is counted again
(objave/cinjenice.provjeri) and the text is written from today's numbers. A fact that no longer holds, a text that breaks a rule, or a
database that cannot be read right now gives a line that says so, without a text to copy. Read-only except post().
"""
import sys
import time

from ui.html import esc

PATH = "/objave"
CSS = """<style>
.on-k{border:1px solid var(--line);border-radius:14px;background:var(--card);padding:16px;margin:0 0 16px;max-width:720px}
.on-k h2{font-size:18px;line-height:1.3;margin:0 0 2px;padding:0;border:0}.on-k .on-m{font-size:14px;color:var(--mut);margin:0 0 12px}
.on-k h3{font-size:14px;font-weight:600;color:var(--mut);margin:14px 0 6px}
.on-t{white-space:pre-line;overflow-wrap:anywhere;font-size:16px;line-height:1.5;margin:0 0 8px;padding:12px;border-radius:10px;background:var(--soft)}
.on-r{display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px}.on-r span{font-size:14px;color:var(--mut)}
.on-k button{min-height:44px;font-size:16px;font-weight:600;padding:9px 18px}
.on-k form{margin:14px 0 0;padding:6px 0 0;border-top:1px solid var(--line)}
.on-k form button,.on-k form button:hover{background:none;border:0;color:var(--mut);padding:9px 0;box-shadow:none}
.on-w{max-width:720px}
</style>"""
JS = """<script>(function(){var m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);
document.addEventListener("click",function(e){var b=e.target.closest("button[data-on]");if(!b)return;
var t=document.getElementById(b.getAttribute("data-on")),old=b.textContent;
function ok(){b.textContent=b.getAttribute("data-ok");setTimeout(function(){b.textContent=old},1500);
if(window.fetch)fetch("/objave/kopirano",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/x-www-form-urlencoded"},
body:"ajax=1&i="+b.getAttribute("data-i")+"&_csrf="+(m?m[2]:"")}).then(function(r){var x=document.getElementById("on-s"+b.getAttribute("data-i"));
if(r.ok&&x)x.hidden=false}).catch(function(){})}
function fb(){var r=document.createRange(),s=getSelection();r.selectNodeContents(t);s.removeAllRanges();s.addRange(r);try{if(document.execCommand("copy"))ok()}catch(x){}}
if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t.textContent).then(ok,fb);else fb()})})();</script>"""


def _datum(ts):
    from objave.posao import _danas
    g, m, d = _danas(ts).split("-")
    return f"{int(d)}.{int(m)}.{g}."


def _tekst(t):
    """Escaped, with the space before % and $ as a character reference: the English app rewrites Croatian figures in all page text
    (ui/i18n.figures, "41 %" -> "41%"), and the Croatian draft must be copied as it was written."""
    return esc(t).replace(" %", "&#32;%").replace(" $", "&#32;$")


def _odbaci(i):
    return (f'<form method=post action="/objave/odbaci"><input type=hidden name=i value={i}><button type=submit>Odbaci nacrt</button></form>')


def _kartica(red, k):
    """One draft. k: today's fact, None when it no longer holds, False when it cannot be checked now."""
    from objave import store, tekst
    i, t = int(red["id"]), tekst.napisi(k) if k else None
    glava = f'<h2>{esc(tekst.NAZIV.get(red["vrsta"], ""))}</h2>'
    if not t:
        zasto = ("Podaci se trenutačno ne mogu pročitati, pa brojku ne možemo provjeriti. Pokušaj ponovno za koju minutu." if k is False else
                 "Ovo više ne vrijedi, podaci su se promijenili. Nacrt se zato ne može kopirati.")
        return f'<section class=on-k>{glava}<p class=on-m>{zasto}</p>{_odbaci(i)}</section>'
    kop = "" if red["stanje"] == store.KOPIRANO else " hidden"
    out = [f'<section class=on-k>{glava}<p class=on-m>Brojke provjerene sada. Vrijedi do {_datum(min(red["istek"], k["istek"]))}'
           f'<span id=on-s{i}{kop}> Već kopirano.</span></p>']
    for j, naslov in (("hr", "Hrvatski"), ("en", "Engleski")):
        out.append(f'<h3>{naslov}</h3><p class=on-t id=on-{j}{i} translate=no lang={j}>{_tekst(t[j])}</p><div class=on-r>'
                   f'<button type=button data-on=on-{j}{i} data-i={i} data-ok="Kopirano">Kopiraj</button>'
                   f'<span>{tekst.duljina(t[j])} od {tekst.NAJVISE} znakova</span></div>')
    return "".join(out) + _odbaci(i) + "</section>"


def page(qs=None, now=None):
    """(title, body) of /objave. The caller has already checked that the user is the owner."""
    from objave import cinjenice, store
    now = time.time() if now is None else now
    out = [CSS, "<h1>Nacrti objava</h1><div class=on-w><p>Prijedlozi s brojkama iz naših podataka. Ništa se ne objavljuje samo: ti odlučuješ hoćeš li ih "
                "objaviti.</p></div>"]
    con = store.ro()
    redovi = []
    if con is not None:
        try:
            redovi = store.otvoreni(con, now)
        finally:
            con.close()
    kes, provjereno = {}, {}
    for r in sorted(redovi, key=lambda r: r["vrsta"] not in cinjenice.SAMI):
        try:
            k = cinjenice.provjeri(r, now, kes)
        except Exception as e:  # noqa: BLE001 - this one cannot be checked now; the others still can
            print(f"objave: {r['vrsta']} se ne može provjeriti: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
            k = False
        provjereno[r["id"]] = k
    kartice = [(0 if provjereno[r["id"]] else 1, _kartica(r, provjereno[r["id"]])) for r in redovi]
    kartice.sort(key=lambda x: x[0])        # stable: what can be copied first, then the newest
    out += [h for _x, h in kartice] or ["<div class='card on-w'><p>Danas nema novog nacrta. Provjera se radi jednom dnevno, a nacrt nastaje samo kad se "
                                        "nađe nešto zanimljivo i dovoljno provjereno.</p></div>"]
    out.append("<p class='muted on-w'>Najviše tri nova nacrta na dan, isti token najranije nakon 30 dana. Tekst slažu gotovi predlošci, bez AI-ja i bez "
               "troška.</p>")
    return "Nacrti objava", "".join(out) + JS


def post(path, form):
    """The two buttons. True when the draft was marked; False for anything else, also a busy database."""
    import sqlite3

    from objave import store
    stanje = {"/objave/kopirano": store.KOPIRANO, "/objave/odbaci": store.ODBACENO}.get(path)
    i = str(form.get("i") or "")
    if not stanje or not (i.isascii() and i.isdigit() and len(i) < 12):
        return False
    try:
        return store.oznaci(int(i), stanje)
    except sqlite3.Error:
        return False
