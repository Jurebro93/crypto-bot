"""/upozorenja: "Upozorenja" (alerts) in the app (21.12.2026., vlasnik: "Može sve"; package upozorenja/).

    mjesto(mint, now)        the empty placeholder of the button on the app token page (ui/pages.token): the same for
                             everyone (the page is cached), only for a token the range calculation tracks
    gumb(user, mint)         the button for THIS user (GET /upozorenja/gumb?m=, and the answer to the two forms)
    post(path, form, user)   the two forms: /upozorenja/ukljuci and /upozorenja/iskljuci
    page(user, now)          the page: (title, body); built per user, never cached, read-only (a GET writes nothing)

Both languages are written here; every piece is marked translate=no in the reader's language, so nothing of this
module is ever sent to the translation queue. Texts state measured facts: no threshold, weight or parameter, no
"buy". Switch: upozorenja.nacin() (run_ui.py asks upozorenja.smije before any of this is called).
"""
import re
import time

from ui import i18n
from ui.html import esc

MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
PATH = "/upozorenja"
GUMB = "/upozorenja/gumb"
POSTS = ("/upozorenja/ukljuci", "/upozorenja/iskljuci")

T = {
    "hr": {
        "naslov": "Upozorenja",
        "gumb": "Javi mi za raspon",
        "gumb_on": "Javljamo ti za raspon",
        "gumb_off": "Ne javljaj više",
        "pod_gumbom": "Na stranici <a href=\"/upozorenja\">Upozorenja</a> vidjet ćeš kad dobije novi raspon ili se vrati u njega.",
        "max": "Imaš upozorenja za 20 tokena. To je najviše. Isključi jedno da dodaš novo.",
    },
    "en": {
        "naslov": "Alerts",
        "gumb": "Alert me on its range",
        "gumb_on": "Range alerts are on",
        "gumb_off": "Stop alerts",
        "pod_gumbom": "On the <a href=\"/upozorenja\">Alerts</a> page you will see when it gets a new range or comes back into it.",
        "max": "You have alerts on 20 tokens. That is the most. Turn one off to add another.",
    },
}

# the placeholder's loader: the button of this user, and its two forms answered in place (as ui/tokenstranica.PRIV_JS)
GUMB_JS = """<script>(function(){var b=document.getElementById('upz-gumb');if(!b||!window.fetch)return;
function put(h){if(h!=null)b.innerHTML=h}
fetch(b.getAttribute('data-src'),{credentials:'same-origin'}).then(function(r){return r.ok?r.text():null}).then(put).catch(function(){});
b.addEventListener('submit',function(e){var f=e.target;if(!f.getAttribute||!window.URLSearchParams)return;e.preventDefault();
var fd=new FormData(f);fd.append('ajax','1');var m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);if(m&&!fd.has('_csrf'))fd.append('_csrf',m[2]);
fetch(f.getAttribute('action'),{method:'POST',body:new URLSearchParams(fd),credentials:'same-origin'}).then(function(r){return r.ok?r.text():null}).then(put).catch(function(){})});
})();</script>"""
GUMB_CSS = ("margin:10px 0 0", "all:unset;box-sizing:border-box;display:block;width:100%;text-align:center;"
            "border-radius:12px;padding:11px 0;font-size:15px;font-weight:600;cursor:pointer;background:var(--soft);"
            "color:var(--fg)", "margin:6px 0 0;font-size:13px;color:var(--mut)")


def _j():
    return "en" if i18n.is_en() else "hr"


def _clan(mint, now=None):
    """The token's row of the range calculation when the token is tracked there (stanje.clan = 1), else None.
    raspon/citaj.py does not hand out the column: a token that left tracking reads as status "izvan" (the job
    sets both in one statement, raspon/posao.py), so that status is the test."""
    try:
        from raspon import citaj
        r = citaj.za_token(mint, now)
    except Exception:  # noqa: BLE001 - no reading is "no button"
        return None
    return r if r and r.get("status") != "izvan" else None


def mjesto(mint, now=None):
    """The placeholder on the app token page: "" while the switch is off or the token has no row in the range
    calculation. Empty and the same for everyone; the loader fills it per user (an empty answer leaves it empty)."""
    import upozorenja
    if upozorenja.nacin() == "off" or not MINT.fullmatch(mint or "") or _clan(mint, now) is None:
        return ""
    return f'<div id=upz-gumb data-src="{GUMB}?m={esc(mint)}"></div>' + GUMB_JS


def gumb(user, mint, kod=""):
    """The button of one token for one user, in the reader's language. "" for an unknown or untracked token."""
    from upozorenja import store
    if not user or not MINT.fullmatch(mint or "") or _clan(mint) is None:
        return ""
    j = _j()
    t = T[j]
    con = store.ro()
    try:
        on = bool(con is not None and store.prati_li(con, user, mint))
    finally:
        if con is not None:
            con.close()
    box, btn, note = GUMB_CSS
    if on:
        body = (f'<p style="{note};font-weight:600;color:var(--fg)">{esc(t["gumb_on"])}</p>'
                f'<form method=post action="{POSTS[1]}"><input type=hidden name=m value="{esc(mint)}">'
                f'<button type=submit style="{btn}">{esc(t["gumb_off"])}</button></form>')
    else:
        body = (f'<form method=post action="{POSTS[0]}"><input type=hidden name=m value="{esc(mint)}">'
                f'<button type=submit style="{btn}">{esc(t["gumb"])}</button></form>')
    if kod == "max":
        body += f'<p style="{note};color:#b45309">{esc(t["max"])}</p>'
    return f'<div translate=no lang={j} style="{box}">{body}<p style="{note}">{t["pod_gumbom"]}</p></div>'


def post(path, form, user, now=None):
    """One of the two forms -> (ok, kod, mint). kod: "" (done), "max" (20 active tokens), "token" (not a token the
    range calculation tracks). Writes one row of upoz_prati; never deletes."""
    from league import store as lstore
    from upozorenja import store
    mint = (form.get("m") or "").strip()
    if not user or not MINT.fullmatch(mint):
        return False, "token", ""
    now = int(time.time() if now is None else now)
    con = lstore.connect()
    try:
        if path == POSTS[1]:
            store.iskljuci(con, user, mint, now)
            con.commit()
            return True, "", mint
        r = _clan(mint, now)
        if r is None:
            return False, "token", mint
        kod = store.ukljuci(con, user, mint, r.get("simbol"), now)
        con.commit()
        return kod == "ok", "" if kod == "ok" else kod, mint
    finally:
        con.close()


def page(user, now=None):
    """(title, body) of the alerts page for one user."""
    j = _j()
    return "Upozorenja", f"<div translate=no lang={j}><h1>{esc(T[j]['naslov'])}</h1></div>"
