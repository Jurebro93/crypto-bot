"""Three checks on the app's token page (22.12.2026; vlasnik odobrio: značajke po uzoru na pobjednike, F2-F4). No new
card: they sit in the blocks the page already has.

    dvojnik_mjesto(mint, sym, mcap)        under the buttons (next to "Kopiraj adresu"): the empty place of the namesake line
    dvojnik(mint)                          its content (GET /token-provjera/ime?m=): league/namesake.py, or ""
    promet_html(mint, pair, top, rug)      at the end of Tržište: does the trading look real (topcheck/promet.py)
    natrag_mjesto(mint, pair)              under it: the button "Koliko dobijem natrag?" with three amounts
    natrag(form, user)                     its answer (POST /token-provjera/natrag): topcheck/jupred.py

The page itself makes no new call: the namesake is looked up after the page has opened, the round trip only on a tap.
Both languages are written here and marked translate=no, so nothing goes to the translation queue. Texts are facts with
a reason, never a limit or a formula, never advice. Nothing raises into the page.
"""
import re
import threading
import time

from ui import i18n
from ui.html import esc

MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
IME, NATRAG = "/token-provjera/ime", "/token-provjera/natrag"
IME_ROK_S = 4.0          # the namesake request answers within this; a slower look-up ends in the background
IME_ODMOR_S = 60         # an unfinished or failed look-up is not started again sooner

CSS = ("<style>.tkx{margin:14px 0 0;font-size:15px;line-height:1.5}.tkx p{margin:4px 0 0}.tkx b{font-weight:600}"
       ".tkx .m{color:var(--mut);font-size:13px}.tkx .w{color:var(--warn,#b45309)}"
       ".tkx-en{display:none}html[lang=en] .tkx-en{display:block}html[lang=en] .tkx-hr{display:none}"
       ".tkx-b{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0}"
       ".tkx-b button{all:unset;box-sizing:border-box;flex:1 1 80px;text-align:center;border-radius:12px;padding:11px 4px;"
       "font-size:15px;font-weight:600;cursor:pointer;background:var(--soft);color:var(--fg)}"
       ".tkx-b button:focus-visible{outline:2px solid var(--acc)}.tkx-b button[disabled]{opacity:.5;cursor:default}"
       "</style>")

T = {
    "hr": {
        "ime": "Postoji puno veći token istog imena: provjeri adresu.",
        "ime_r": "{name} ({sym}) vrijedi oko {big}, a ovaj oko {small}. Ako tražiš onaj veći, ovo nije taj token.",
        "ime_l": "Otvori veći token ({a})",
        "ime_m": "Isto ime samo po sebi ne znači da s ovim tokenom nešto nije u redu.",
        "real": "Promet izgleda stvaran.",
        "real_r": "U zadnja 24 h bilo je {n} tradeova i ne vidimo znakove da ih rade botovi.",
        "vrti": "Promet se vrti u krug.",
        "umj": "Promet izgleda umjetno.",
        "sat": "U zadnjem satu protrgovano je oko {x} puta više nego što u poolu ima novca.",
        "dan": "U zadnja 24 h protrgovano je oko {x} puta više nego što u poolu ima novca.",
        "par": "Kupnji i prodaja je gotovo jednako mnogo, kao kad netko kupi pa odmah proda.",
        "sitno": "Puno je vrlo malih tradeova, u prosjeku oko {p}. Tako obično trguju botovi.",
        "vid": "Gledamo samo jedan pool i ne vidimo tko trguje.",
        "q": "Koliko dobijem natrag?",
        "q_m": "Odaberi iznos: pitamo Jupiter koliko bi ti se vratilo da sad kupiš pa prodaš po sadašnjoj cijeni.",
        "ceka_js": "Računam…",
        "ok": "Ako sad kupiš za {i} i prodaš po sadašnjoj cijeni, vrati ti se oko {b}.",
        "ok_r": "Oko {d} ode na naknade poolova i na to što tvoj iznos pomakne cijenu.",
        "ok_r0": "Za ovaj iznos ima dovoljno novca u poolu, pa se gubi vrlo malo.",
        "ok_a": "Računamo da se cijena nakon tvoje kupnje vrati na sadašnju. Iznosi su u dolarima (USDC).",
        "ok_n": "Nije uračunato: mrežna naknada Solane i naknada novčanika ili aplikacije.",
        "ok_f": "Ponuda u ovom trenutku ({t} UTC), nije prognoza ni financijski savjet.",
        "nema_kupnje": "Jupiter trenutačno ne nalazi gdje bi se ovaj token kupio za taj iznos.",
        "nema_prodaje": "Kupnja je moguća, ali Jupiter trenutačno ne nalazi gdje bi se ta količina prodala.",
        "zauzet": "Jupiter je zauzet, probaj za minutu.",
        "ceka": "Upravo računamo za nekog drugog, probaj za nekoliko sekundi.",
        "previse": "Previše upita u zadnjih sat vremena, probaj kasnije.",
        "greska": "Nismo dobili pouzdan odgovor, probaj kasnije.",
        "neispravno": "Za ovaj token to ne možemo izračunati.",
    },
    "en": {
        "ime": "There is a much bigger token with the same name: check the address.",
        "ime_r": "{name} ({sym}) is worth about {big}, this one about {small}. If you want the bigger one, this is not it.",
        "ime_l": "Open the bigger token ({a})",
        "ime_m": "The same name alone does not mean something is wrong with this token.",
        "real": "The trading looks real.",
        "real_r": "There were {n} trades in the last 24 h and we see no signs of bots.",
        "vrti": "The volume goes round in circles.",
        "umj": "The trading looks artificial.",
        "sat": "In the last hour about {x} times more was traded than there is money in the pool.",
        "dan": "In the last 24 h about {x} times more was traded than there is money in the pool.",
        "par": "There are almost as many buys as sells, as when someone buys and sells right away.",
        "sitno": "There are a lot of very small trades, about {p} on average. Bots usually trade like that.",
        "vid": "We look at one pool only and do not see who is trading.",
        "q": "How much do I get back?",
        "q_m": "Pick an amount: we ask Jupiter what would come back if you bought now and sold at the current price.",
        "ceka_js": "Calculating…",
        "ok": "If you buy for {i} now and sell at the current price, you get about {b} back.",
        "ok_r": "About {d} goes to pool fees and to your own amount moving the price.",
        "ok_r0": "There is enough money in the pool for this amount, so very little is lost.",
        "ok_a": "We assume the price returns to its current level after your buy. Amounts are in dollars (USDC).",
        "ok_n": "Not included: Solana's network fee and the fee of your wallet or app.",
        "ok_f": "A quote at this moment ({t} UTC), not a forecast or financial advice.",
        "nema_kupnje": "Jupiter does not find a place to buy this token for that amount right now.",
        "nema_prodaje": "Buying is possible, but Jupiter does not find a place to sell that quantity right now.",
        "zauzet": "Jupiter is busy, try again in a minute.",
        "ceka": "We are calculating for someone else, try again in a few seconds.",
        "previse": "Too many requests in the last hour, try again later.",
        "greska": "We did not get a reliable answer, try again later.",
        "neispravno": "We cannot calculate this for this token.",
    },
}


def _j():
    return "en" if i18n.is_en() else "hr"


def _usd(x, lang, dec=None):
    """Croatian "500 $" / "1,2M $", English "$500" / "$1.2M"; dec: exact dollars with that many decimals."""
    from ui import redak as R
    s = R.usd(x) if dec is None else f"{R.num(x, dec)}{R.NBSP}$"
    if lang == "hr":
        return s
    body = s.replace(R.NBSP + "$", "").replace(R.NBSP, "\0").replace(",", ".").replace("\0", ",")
    return "$" + body


def _n(x, lang, dec=0):
    from ui import redak as R
    return R.num(x, dec) if lang == "hr" else f"{x:,.{dec}f}"


def _par(f):
    """f(lang) in both languages; the page language shows one (CSS)."""
    return "".join(f"<div class=tkx-{j} lang={j} translate=no>{f(j)}</div>" for j in ("hr", "en"))


def _log(sto, e):
    print(f"tokenprovjere {sto}: {type(e).__name__}: {e}"[:200], flush=True)


# ---------- F3: a much bigger token with the same name ------------------------------------------------------------------

def dvojnik_mjesto(mint, sym, mcap):
    """The empty place of the line, the same for everyone; "" when a mix-up is not possible (league/namesake: only a
    small token can be taken for a big one)."""
    try:
        from league import namesake
        if not sym or not mcap or not 0 < mcap < namesake.SMALL or not MINT.fullmatch(mint or ""):
            return ""
        return f'<div class=tkx id=tkx-ime data-src="{IME}?m={esc(mint)}" hidden></div>'
    except Exception as e:  # noqa: BLE001
        _log("ime", e)
        return ""


_TRAZI = {}                       # mint -> (monotonic start, thread, out) of its last look-up
_TRAZI_L = threading.Lock()
_RADI = threading.BoundedSemaphore(3)      # searches at once; a remembered search needs no place


def _mc(pair):
    return (pair or {}).get("marketCap") or (pair or {}).get("fdv")


def _nadji(mint, out, mjesto):
    """out gets one item when every source answered: (hit, sym, mcap), or None for "nothing to say"."""
    try:
        from league import namesake
        from ui import evidence
        pair = evidence.live_pair(mint)      # the page has just read it (60 s cache)
        sym, mcap = ((pair or {}).get("baseToken") or {}).get("symbol"), _mc(pair)
        if not sym or not mcap:
            return
        hit = namesake.check(mint, sym, mcap)
        if hit:      # the search may be 6 h old: the bigger one's value is read again too, when it can be
            veliki = evidence.live_pair(hit["token"])
            if _mc(veliki):
                big = _mc(veliki)
                ok = namesake.valid(big, (veliki.get("liquidity") or {}).get("usd")) and big >= namesake.RATIO * mcap
                hit = {**hit, "mcap": big} if ok else None
        if hit or mcap >= namesake.SMALL or namesake.known(mint):   # known: only when the search really answered
            out.append((hit, sym, mcap) if hit else None)
    except Exception as e:  # noqa: BLE001
        _log("ime", e)
    finally:
        if mjesto:
            _RADI.release()


def dvojnik(mint):
    """The line in the reader's language, or "": no such token, no answer in time, or a broken source. Only the search
    is remembered for namesake.TTL (6 h); both market values are read for every request (60 s cache), so the line comes
    and goes with them. A look-up that failed rests a minute."""
    from league import namesake
    if not MINT.fullmatch(mint or ""):
        return ""
    now = time.monotonic()
    with _TRAZI_L:
        zadnji = _TRAZI.get(mint)
        if zadnji and (zadnji[1].is_alive() or (not zadnji[2] and now - zadnji[0] < IME_ODMOR_S)):
            _od, t, out = zadnji                 # a second visitor waits for the look-up that is already running
        else:
            mjesto = not namesake.known(mint)
            if mjesto and not _RADI.acquire(blocking=False):
                return ""
            if len(_TRAZI) > 2000:
                _TRAZI.clear()
            out = []
            t = threading.Thread(target=_nadji, args=(mint, out, mjesto), daemon=True)
            _TRAZI[mint] = (now, t, out)
            t.start()
    t.join(IME_ROK_S)
    return _ime_html(*out[0]) if out and out[0] else ""


def _ime_html(hit, sym, mcap):
    j = _j()
    t, a = T[j], str(hit["token"])
    veza = (f'<p><a href="/token/{esc(a)}">{esc(t["ime_l"].format(a=a[:4] + "…" + a[-4:]))}</a></p>'
            if MINT.fullmatch(a) else "")
    r = t["ime_r"].format(name=hit["name"], sym=sym, big=_usd(hit["mcap"], j), small=_usd(mcap, j))
    return (f'<div lang={j} translate=no><p><b class=w>{esc(t["ime"])}</b></p><p>{esc(r)}</p>{veza}'
            f'<p class=m>{esc(t["ime_m"])}</p></div>')


# ---------- F4: does the trading look real ------------------------------------------------------------------------------

def promet_html(mint, pair, top=None, rug=None, now=None):
    """The line under Tržište; "" when the pair does not say enough. The verdict (the silent one too) is written down
    in the background, so flagged and unflagged tokens can be compared a day later."""
    try:
        from topcheck import promet
        if not pair or not MINT.fullmatch(mint or ""):
            return ""
        o = promet.ocijeni(pair, top, ((rug or {}).get("data") or {}).get("wash_score"))
        promet.zabiljezi(mint, pair, o, now)
        if o and o["ocjena"] == "stvaran":   # 23.12.: one pool does not show who trades; the health rule does
            from kvaliteta import zdravlje
            if not zdravlje.smije_stvaran(mint, pair.get("pairCreatedAt"), now):
                return ""
        if not o or o["ocjena"] == "nejasno":
            return ""

        def f(j):
            t = T[j]
            if o["ocjena"] == "stvaran":
                h, r = t["real"], t["real_r"].format(n=_n(o["n24"], j))
            else:
                h = t["umj" if o["vrsta"] == "sitno" else "vrti"]
                r = t[o["vrsta"]].format(x=_n(o["puta"] or 0, j), p=_usd(o["prosjek"] or 0, j, 0))
            cls = "" if o["ocjena"] == "stvaran" else " class=w"
            return f"<p><b{cls}>{h}</b> {esc(r)}</p><p class=m>{t['vid']}</p>"
        return f"<div class=tkx id=tkx-promet>{_par(f)}</div>"
    except Exception as e:  # noqa: BLE001
        _log("promet", e)
        return ""


# ---------- F2: what comes back -------------------------------------------------------------------------------------------

def natrag_mjesto(mint, pair):
    """The question and its three amounts; "" for a token without a market or not on Solana."""
    try:
        from topcheck import jupred
        if not pair or not MINT.fullmatch(mint or "") or mint in (jupred.USDC, jupred.WSOL):
            return ""
        gumbi = "".join(
            f'<button type=submit name=i value={i}><span class=tkx-hr lang=hr translate=no>{_usd(i, "hr", 0)}</span>'
            f'<span class=tkx-en lang=en translate=no>{_usd(i, "en", 0)}</span></button>' for i in jupred.IZNOSI)
        glava = _par(lambda j: f"<p><b>{T[j]['q']}</b></p><p class=m>{T[j]['q_m']}</p>")
        return (f'<div class=tkx id=tkx-natrag data-hr="{T["hr"]["ceka_js"]}" data-en="{T["en"]["ceka_js"]}" '
                f'data-xhr="{T["hr"]["greska"]}" data-xen="{T["en"]["greska"]}">{glava}'
                f'<form method=post action="{NATRAG}"><input type=hidden name=m value="{esc(mint)}">'
                f'<div class=tkx-b>{gumbi}</div></form><div class=o aria-live=polite translate=no></div></div>')
    except Exception as e:  # noqa: BLE001
        _log("natrag", e)
        return ""


def natrag(form, user=None):
    """The answer to one tap, in the reader's language."""
    j = _j()
    t = T[j]
    try:
        from topcheck import jupred
        i = str(form.get("i") or "")
        r = jupred.natrag(str(form.get("m") or ""), int(i) if re.fullmatch(r"[0-9]{1,5}", i) else 0, user)
    except Exception as e:  # noqa: BLE001
        _log("natrag", e)
        r = {"stanje": "greska"}
    if r["stanje"] != "ok":
        return f'<div lang={j} translate=no><p>{t.get(r["stanje"], t["greska"])}</p></div>'
    gubi = r["iznos"] - r["natrag"]
    dec = 0 if gubi >= 10 else 1
    red = [f'<p><b>{t["ok"].format(i=_usd(r["iznos"], j, 0), b=_usd(r["natrag"], j, dec))}</b></p>',
           f'<p>{t["ok_r"].format(d=_usd(gubi, j, dec)) if gubi >= r["iznos"] * 0.01 else t["ok_r0"]}</p>']
    red += [f'<p class=m>{t["ok_a"]} {t["ok_n"]}</p>',
            f'<p class=m>{t["ok_f"].format(t=time.strftime("%H:%M", time.gmtime(r["ts"])))}</p>']
    return f'<div lang={j} translate=no>{"".join(red)}</div>'


# the loader of the namesake line and the answer of the three buttons, in place (as ui/upozorenja.GUMB_JS). No "<"
# followed by a letter in here: the page translator (ui/i18n) would read it as a tag and leave the menu untranslated
JS = """<script>(function(){if(!window.fetch)return;var n=document.getElementById('tkx-ime');
if(n)fetch(n.getAttribute('data-src'),{credentials:'same-origin'}).then(function(r){return r.ok?r.text():''}).then(function(h){if(h){n.innerHTML=h;n.hidden=false}}).catch(function(){});
var b=document.getElementById('tkx-natrag');if(!b||!window.URLSearchParams)return;
var o=b.querySelector('.o'),g=[].slice.call(b.querySelectorAll('button')),en=document.documentElement.lang==='en';
function off(v){g.forEach(function(x){x.disabled=v})}
g.forEach(function(x){x.addEventListener('click',function(e){e.preventDefault();var f=b.querySelector('form'),fd=new FormData(f);
fd.set('i',this.value);fd.append('ajax','1');var m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);if(m&&!fd.has('_csrf'))fd.append('_csrf',m[2]);
off(true);o.textContent=b.getAttribute(en?'data-en':'data-hr');
var c=window.AbortController?new AbortController():null,rok=setTimeout(function(){if(c)c.abort()},25000);
fetch(f.getAttribute('action'),{method:'POST',body:new URLSearchParams(fd),credentials:'same-origin',signal:c?c.signal:undefined}).then(function(r){if(!r.ok)throw 0;return r.text()}).then(function(h){o.innerHTML=h}).catch(function(){o.textContent=b.getAttribute(en?'data-xen':'data-xhr')}).then(function(){clearTimeout(rok);off(false)})})});
})();</script>"""
