"""Three checks on the app's token page (22.12.2026; vlasnik odobrio: značajke po uzoru na pobjednike, F2-F4). No new
card: they sit in the blocks the page already has.

    dvojnik_mjesto(mint, sym, mcap)        under the buttons (next to "Kopiraj adresu"): the empty place of the namesake line
    dvojnik(mint)                          its content (GET /token-provjera/ime?m=): league/namesake.py, or ""
    promet_html(mint, pair, top, rug)      at the end of Tržište: does the trading look real (topcheck/promet.py)
    vrh_html(mint, pair, rug, now)         under it: what $100 became in similar memes when Bitcoin reached a new high, and
                                           when trading on Solana grew back to its record (two separate comparisons)
    natrag_mjesto(mint, pair)              under it: the empty place of the small line "what buying and selling costs"
    natrag(form, user)                     its content (POST /token-provjera/natrag): topcheck/jupred.py, or ""

The page itself makes no new call: the namesake and the cost are looked up after the page has opened. 24.12. (vlasnik:
the calculator "put in x dollars, get x back" made no sense): one line without buttons took its place.
25.12. (vlasnik: "if you put in $100 now, how much could you have if Bitcoin reaches a new all-time high"): vrh_html() is
that line, a measurement of the past from kvaliteta/vrh_tablica.json; the cost stays under it as a small line, and the
warning that the token cannot be sold stays as it was.
25.12. (vlasnik: "ako se vrati volumen na Solani na all time high"): the second line of vrh_html(), a measurement of the one
past rise from kvaliteta/volumen_tablica.json. The two are never added or multiplied, and nothing that trades reads them.
Both languages are written here and marked translate=no, so nothing goes to the translation queue. Texts are facts with
a reason, never a limit or a formula, never advice. Nothing raises into the page.
"""
import functools
import json
import os
import re
import sqlite3
import threading
import time

from ui import i18n
from ui.html import esc

MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
IME, NATRAG = "/token-provjera/ime", "/token-provjera/natrag"
ULOG = 100               # dollars the cost line is worked out for
SKUPO = 0.10             # from this share lost on the way in and out the line says it is a lot
IME_ROK_S = 4.0          # the namesake request answers within this; a slower look-up ends in the background
IME_ODMOR_S = 60         # an unfinished or failed look-up is not started again sooner

CSS = ("<style>.tkx{margin:14px 0 0;font-size:15px;line-height:1.5}.tkx p{margin:4px 0 0}.tkx b{font-weight:600}"
       ".tkx .m{color:var(--mut);font-size:13px}.tkx .w{color:var(--warn-t,#b45309)}"
       ".tkx summary{cursor:pointer;color:var(--mut);font-size:13px;padding:6px 0}"
       ".tkx-en{display:none}html[lang=en] .tkx-en{display:block}html[lang=en] .tkx-hr{display:none}"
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
        "ok": "Kupnja pa prodaja košta oko {p}.",
        "ok_r": "Cijena mora narasti barem {u} da budeš na nuli (za ulog od {i}).",
        "skupo": "To je puno: u poolu je malo novca.",
        "vrh_kako": "Kako je mjereno",
        "sredina": "Sredina znači: pola coina prošlo je lošije, pola bolje.",
        "odvojeno": "To su dvije odvojene usporedbe iz prošlosti. Ne zbrajaj ih i ne množi.",
        "nema_kupnje": "Trenutačno ne nalazimo gdje bi se ovaj token kupio.",
        "nema_prodaje": "Oprez: trenutačno ne nalazimo gdje bi se ovaj token prodao.",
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
        "ok": "Buying and then selling costs about {p}.",
        "ok_r": "The price must rise by at least {u} for you to break even (for a stake of {i}).",
        "skupo": "That is a lot: there is little money in the pool.",
        "vrh_kako": "How it was measured",
        "sredina": "The middle means: half of the coins did worse, half better.",
        "odvojeno": "These are two separate comparisons with the past. Do not add or multiply them.",
        "nema_kupnje": "We do not find a place to buy this token right now.",
        "nema_prodaje": "Careful: we do not find a place to sell this token right now.",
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

def promet_html(mint, pair, top=None, rug=None, now=None, udio=False):
    """The line under Tržište; "" when the pair does not say enough. The verdict (the silent one too) is written down
    in the background, so flagged and unflagged tokens can be compared a day later. udio (25.12.): the page shows how much
    ordinary people trade (ui/tkotrgujestr), so "looks real, no signs of bots" is not printed beside it; a warning is."""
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
        if not o or o["ocjena"] == "nejasno" or udio and o["ocjena"] == "stvaran":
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


# ---------- what $100 became when Bitcoin reached a new high, or trading on Solana its record -----------------------------

VRH_TABLICA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kvaliteta", "vrh_tablica.json")
VRH_STAROST_D = 90       # a pair younger than this has no comparison (agreed, not measured)
BTC_SVJEZ_S = 2 * 86400  # an older Bitcoin price is no "now"
VOL_TABLICA = os.path.join(os.path.dirname(VRH_TABLICA), "volumen_tablica.json")
VOL_DANA, VOL_BAREM = 30, 25   # the level of trading is the average of 30 days, with at least this many stored
VOL_SVJEZ_S = 4 * 86400        # the newest stored day older than this is no "now"
_VOL_LOG = {}                  # {"dan": day}: the coverage line of the server's log, once a day
LOS_RUG = ("ODBAČEN", "VISOK RIZIK")


@functools.lru_cache(maxsize=1)
def _vrh_tablica():
    """The measured sizes, the conditions and both texts (made outside the app on 25.12.)."""
    with open(VRH_TABLICA, encoding="utf-8") as f:
        return json.load(f)


@functools.lru_cache(maxsize=1)
def _vol_tablica():
    """The same for the rise of trading on Solana to its record (measured once, 25.12.)."""
    with open(VOL_TABLICA, encoding="utf-8") as f:
        return json.load(f)


def _promet(now, path=None):
    """Average $ a day traded on all Solana exchanges over the newest 30 stored days (market.db, filled every hour from
    DefiLlama anyway), or None when too few days or nothing fresh is stored. Read-only, no network."""
    from kvaliteta import zdravlje
    from market import collect, store
    p = path or store.DB
    if not os.path.exists(p):
        return None
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=zdravlje.ULAZ_S)
    try:
        r = con.execute("SELECT day, volume FROM daily WHERE slug=? AND day>? AND day<=? ORDER BY day DESC",
                        (collect.WHOLE, int(now - (VOL_DANA + 5) * 86400), int(now))).fetchall()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return None
        raise
    finally:
        con.close()
    r = [(d, v) for d, v in r if v and d > r[0][0] - VOL_DANA * 86400] if r else []
    x = sum(v for _d, v in r) / len(r) if len(r) >= VOL_BAREM and now - r[0][0] <= VOL_SVJEZ_S else None
    if _VOL_LOG.get("dan") != int(now // 86400):
        _VOL_LOG["dan"] = int(now // 86400)
        lo, hi = _vol_tablica()["uvjet_promet"]
        print(f"tokenprovjere promet Solane: {len(r)} dana, prosjek "
              + (f"{x / 1e9:.2f} mlrd $, redak {'da' if lo <= x <= hi else 'ne'}" if x else "nepoznat, redak ne"), flush=True)
    return x


def _btc(now, vrh, path=None):
    """(Bitcoin's newest stored price, its highest daily close) from market.db, or None when nothing fresh is stored.
    vrh: the highest close when the table was made (the stored days reach back 400 days only). Read-only, no network;
    a file being written is waited for ULAZ_S at most."""
    from kvaliteta import zdravlje
    from market import store
    p = path or store.DB
    if not os.path.exists(p):
        return None
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=zdravlje.ULAZ_S)

    def red(sql, *a):
        try:
            return con.execute(sql, a).fetchone()
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):
                return None
            raise
    try:
        r = red("SELECT usd, ts FROM btc_h WHERE ts <= ? ORDER BY ts DESC LIMIT 1", int(now))
        if not r or now - r[1] > BTC_SVJEZ_S:
            r = red("SELECT usd, day FROM btc WHERE day <= ? ORDER BY day DESC LIMIT 1", int(now))
        if not r or not r[0] or now - r[1] > BTC_SVJEZ_S:
            return None
        naj = red("SELECT MAX(close) FROM trziste_btc")
        return float(r[0]), max(float(vrh), float((naj or (0,))[0] or 0))
    finally:
        con.close()


def _klasa(t, mc):
    return next((k for k in t["klase"].values() if k["mcap_od"] <= float(mc) < (k["mcap_do"] or float("inf"))), None)


def _bitcoin_kao_tada(now):
    t = _vrh_tablica()
    btc = _btc(now, t["btc_vrh"])
    lo, hi = t["uvjet_btc_pad"]
    return btc is not None and lo <= btc[0] / btc[1] - 1 <= hi


def _promet_kao_tada(now):
    """Today's average trading on Solana when it is about the level the measured rise started from, else None."""
    x = _promet(now)
    lo, hi = _vol_tablica()["uvjet_promet"]
    return x if x is not None and lo <= x <= hi else None


def _usporediv(mint, pair, now):
    """Can the token be compared with the measured coins at all: found healthy by the stored verdict (not one that waits,
    was not checked or has no row) and a meme that passes the quality gate."""
    from kvaliteta import vrata, zdravlje
    lose, procitano = zdravlje.javno_svi(timeout=zdravlje.ULAZ_S)
    if not procitano or mint in lose or zdravlje.oznaka(mint) != zdravlje.ZDRAV:
        return False
    b = pair.get("baseToken") or {}
    p = vrata.ocijeni({"mint": mint, "symbol": b.get("symbol"), "name": b.get("name"), "mcap": pair.get("marketCap"),
                       "fdv": pair.get("fdv"), "liq": (pair.get("liquidity") or {}).get("usd"),
                       "vol24": (pair.get("volume") or {}).get("h24")}, now=now)
    return bool(p.ok and p.meme is True)


def _vrh_redci(mint, pair, rug, now):
    """(the row of the Bitcoin table, the row of the trading table with today's level) this token is compared with; None
    for each that does not apply: the value is outside the measured sizes, the pair is young, the token is not healthy, the
    rug check is bad, or Bitcoin / the trading on Solana is not where the measured rises started (or is unknown)."""
    mc, od = _mc(pair), (pair or {}).get("pairCreatedAt")
    if not mc or not od or not MINT.fullmatch(mint or "") or (rug or {}).get("verdict") in LOS_RUG:
        return None, None
    if now - float(od) / 1000 < VRH_STAROST_D * 86400:
        return None, None
    from makrosit import izvori

    def btc():
        k = _klasa(_vrh_tablica(), mc) if izvori.datoteka("vrh_tablica.json", _vrh_tablica(), "app") else None        # 28.12.: whose prices it was measured on
        return k if k and _bitcoin_kao_tada(now) else None

    def vol():
        k = _klasa(_vol_tablica(), mc) if izvori.datoteka("volumen_tablica.json", _vol_tablica(), "app") else None
        x = _promet_kao_tada(now) if k else None
        return {**k, "sad": x} if x else None
    red = []
    for sto, f in (("vrh", btc), ("promet Solane", vol)):   # one that fails leaves the other one on the page
        try:
            red.append(f())
        except Exception as e:  # noqa: BLE001
            _log(sto, e)
            if "locked" in str(e):      # both read market.db: the page waits for a busy file once, not twice
                return None, None
            red.append(None)
    return tuple(red) if any(red) and _usporediv(mint, pair, now) else (None, None)


def vrh_html(mint, pair, rug=None, now=None):
    """What $100 became in memes of this size (25.12.): the last two times Bitcoin came back to a new high, and the one time
    trading on Solana grew from today's level to its record. The range, the middle and half a year later at first sight, how
    it was measured on a tap; each only when it applies, "" when neither does. Past measurements, never a forecast, and never
    put together into one number. Reads only what is stored."""
    try:
        btc, vol = _vrh_redci(mint, pair, rug, now or time.time())
        if not btc and not vol:
            return ""

        def redak(k, j, dodatak=""):
            def tekst(ime):   # Croatian: a number and its $ stay on one line
                x = k[f"{ime}_{j}"]
                if k.get("sad"):
                    x = x.replace("{sad}", _n(k["sad"] / 1e9, j, 1))
                x = esc(x)
                return re.sub(r"(\d) \$", "\\1\u00a0$", x) if j == "hr" else x
            return ("<p>" + re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", tekst("tekst")) + dodatak + "</p><details><summary>"
                    + T[j]["vrh_kako"] + "</summary>"
                    + "".join(f"<p class=m>{x}</p>" for x in tekst("metoda").split("\n")) + "</details>")

        def f(j):
            return ((redak(btc, j) if btc else "")
                    + (redak(vol, j, "" if btc else " " + T[j]["sredina"]) if vol else "")     # "the middle" is explained once
                    + (f"<p class=m>{T[j]['odvojeno']}</p>" if btc and vol else ""))
        return f"<div class=tkx id=tkx-vrh>{_par(f)}</div>"
    except Exception as e:  # noqa: BLE001
        _log("vrh", e)
        return ""


# ---------- F2: what comes back -------------------------------------------------------------------------------------------

def natrag_mjesto(mint, pair):
    """The empty place of the cost line; "" for a token without a market or not on Solana."""
    try:
        from topcheck import jupred
        if not pair or not MINT.fullmatch(mint or "") or mint in (jupred.USDC, jupred.WSOL):
            return ""
        return f'<div class=tkx id=tkx-natrag data-src="{NATRAG}" data-m="{esc(mint)}" hidden></div>'
    except Exception as e:  # noqa: BLE001
        _log("natrag", e)
        return ""


def _posto(x, lang):
    """A cost of x (0.022) as "2,2 %" / "2.2%", from 10 % on without decimals."""
    s = _n(100 * x, lang, 0 if x >= 0.0995 else 1)
    return s + ("\u00a0%" if lang == "hr" else "%")


def natrag(form, user=None):
    """The cost line in the reader's language, or "": Jupiter is busy, the hour's share is used, no reliable answer. The
    reader did not ask for it, so there is nothing to excuse."""
    j = _j()
    t = T[j]
    try:
        from topcheck import jupred
        r = jupred.natrag(str(form.get("m") or ""), ULOG, user)
        if r["stanje"] == "nema_prodaje":
            return f'<div lang={j} translate=no data-nema-prodaje><p><b class=w>{t["nema_prodaje"]}</b></p></div>'
        if r["stanje"] == "nema_kupnje":
            return f'<div lang={j} translate=no><p>{t["nema_kupnje"]}</p></div>'
        if r["stanje"] != "ok" or r["natrag"] <= 0:
            return ""
        kosta, skupo = 1 - r["natrag"] / r["iznos"], r["natrag"] <= r["iznos"] * (1 - SKUPO)
        red = t["ok_r"].format(u=_posto(r["iznos"] / r["natrag"] - 1, j), i=_usd(r["iznos"], j, 0))
        return (f'<div lang={j} translate=no><p{"" if skupo else " class=m"}><b{" class=w" if skupo else ""}>{t["ok"].format(p=_posto(kosta, j))}</b> '
                f'{red}{" " + t["skupo"] if skupo else ""}</p></div>')
    except Exception as e:  # noqa: BLE001
        _log("natrag", e)
        return ""


# the loader of the namesake line and of the cost line (as ui/upozorenja.GUMB_JS). A token that cannot be sold loses the
# "$100 became" line: the warning takes its place. No "<"
# followed by a letter in here: the page translator (ui/i18n) would read it as a tag and leave the menu untranslated
JS = """<script>(function(){if(!window.fetch)return;var n=document.getElementById('tkx-ime');
if(n)fetch(n.getAttribute('data-src'),{credentials:'same-origin'}).then(function(r){return r.ok?r.text():''}).then(function(h){if(h){n.innerHTML=h;n.hidden=false}}).catch(function(){});
var b=document.getElementById('tkx-natrag');if(!b||!window.URLSearchParams)return;
var fd=new URLSearchParams();fd.set('m',b.getAttribute('data-m'));fd.set('ajax','1');
var m=/(^|; )cb_csrf=(\\w+)/.exec(document.cookie);if(m)fd.set('_csrf',m[2]);
var c=window.AbortController?new AbortController():null,rok=setTimeout(function(){if(c)c.abort()},25000);
fetch(b.getAttribute('data-src'),{method:'POST',body:fd,credentials:'same-origin',signal:c?c.signal:undefined}).then(function(r){return r.ok?r.text():''}).then(function(h){if(h){b.innerHTML=h;b.hidden=false;var v=document.getElementById('tkx-vrh');if(v&&h.indexOf('data-nema-prodaje')>=0)v.hidden=true}}).catch(function(){}).then(function(){clearTimeout(rok)});
})();</script>"""
