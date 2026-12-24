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

# The only segments of this feature that need the dictionary (ui/i18n_en.json): the name of the menu row under Račun,
# bare and as the row's own segment (the row carries an inline span, so its key is "Upozorenja<1/>", as
# "Postavke<1/>" beside "Postavke"). Everything else is written in both languages below and marked translate=no; the
# browser title is built from the page's own name (the h1 is a translate=no name, so the title is looked up as
# "{0} · <site>", which exists).
I18N = {"Upozorenja": "Alerts", "Upozorenja<1/>": "Alerts<1/>"}
MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
PATH = "/upozorenja"
GUMB = "/upozorenja/gumb"
POSTS = ("/upozorenja/ukljuci", "/upozorenja/iskljuci")

T = {
    "hr": {
        "naslov": "Upozorenja",
        "gumb": "Javi mi za ovaj token",
        "gumb_on": "Javljamo ti za ovaj token",
        "gumb_off": "Ne javljaj više",
        "pod_gumbom": "Na stranici <a href=\"/upozorenja\">Upozorenja</a> vidjet ćeš kad dobije novi raspon ili se "
                     "vrati u njega i kad mu likvidnost naglo padne.",
        "max": "Imaš upozorenja za 20 tokena. To je najviše. Isključi jedno da dodaš novo.",
    },
    "en": {
        "naslov": "Alerts",
        "gumb": "Alert me on this token",
        "gumb_on": "Alerts for this token are on",
        "gumb_off": "Stop alerts",
        "pod_gumbom": "On the <a href=\"/upozorenja\">Alerts</a> page you will see when it gets a new range "
                     "or comes back into it and when its liquidity suddenly falls.",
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


# ---------- the page ---------------------------------------------------------------------------------------------------

P = {
    "hr": {
        "uvod": "Ovdje vidiš kad se tokenu za koji si uključio upozorenje cijena vrati u raspon ili taj token dobije "
                "novi raspon, kad mu likvidnost naglo padne te kad novčanik s našeg popisa prvi put kupi neki token.",
        "h2a": "Tokeni za koje želiš upozorenje",
        "a_prazno": "Još nemaš nijedno upozorenje. Otvori token i dodirni „Javi mi za ovaj token”.",
        "a_link": "Tokeni koji su sada u rasponu",
        "novi": "{sim} ima novi raspon: od {lo} do {hi}. Traje od {od}.",
        "novi_bio": "{sim} je {kad} dobio raspon od {lo} do {hi}.",
        "ispod": "Cijena tokena {sim} bila je ispod dna raspona i vratila se u njega ({kad}). Raspon: od {lo} do {hi}.",
        "iznad": "Cijena tokena {sim} bila je iznad vrha raspona i vratila se u njega ({kad}). Raspon: od {lo} do {hi}.",
        "ne_povratci": "Kako su dosad završavali rasponi (ne povratci):",
        "staro": "Podaci o rasponu ovog tokena su stari, zadnji izračun {kad}.",
        "l1": "Likvidnost u poolu tokena {sim} koji čitamo naglo je pala: s {prije} na {sada} ({kad}).",
        "l_od": "Token pratiš od {od}.",
        "l_nov_1": "U isto vrijeme prodao ga je {n} novčanik koji pratimo.",
        "l_nov_2": "U isto vrijeme prodala su ga {n} novčanika koja pratimo.",
        "l_nov": "U isto vrijeme prodalo ga je {n} novčanika koje pratimo.",
        "l_cij": "U isto vrijeme pala je i cijena, za {x} %, ali likvidnost je pala više nego što to objašnjava cijena.",
        "l_moz": "U isto vrijeme pala je i cijena, za {x} %. Ne možemo razlučiti koliko je novca povučeno iz poola, a "
                 "koliko je likvidnost pala zbog cijene.",
        "l_ne": "Razlog ne znamo.",
        "l_svi": "Prema drugom izvoru token ukupno ima više likvidnosti nego ovaj pool, pa dio može biti u drugim poolovima.",
        "l_manji": "Pad likvidnosti ovog tokena sada ne javljamo: prema drugom izvoru, pool koji čitamo drži samo manji "
                   "dio njegove likvidnosti.",
        "vise": "više od 99",
        "l_pool": "Sada čitamo drugi pool ovog tokena, pa je likvidnost možda samo preseljena.",
        "c6": "Likvidnost je novac u poolu iz kojeg se token kupuje i u koji se prodaje. Pad javljamo tek kad ga potvrdi "
              "više mjerenja zaredom i kad ga ne objašnjava sama cijena ili je pool ostao gotovo prazan, najviše "
              "jednom dnevno po tokenu.",
        "c7": "Neki pad možemo i propustiti. Čitamo jedan pool po tokenu: kad je to samo manji pool, to piše uz token, "
              "a kad prijeđemo na drugi pool ili nam mjerenja nedostaju, ne javljamo. U nekim poolovima povlačenje "
              "novca ne možemo razlikovati od velikog pada cijene.",
        "h2b": "Kupnje novčanika s našeg popisa",
        "b_sto": "Na popisu su novčanici koje pratimo i koji su u našem mjerenju prošlih kupnji prošli provjeru. "
                 "To je odabir unatrag: ne znači da će tako biti i dalje.",
        "b1": "{sim}: 1 novčanik s popisa kupio ga je prvi put, {kad}.",
        "bn_1": "{sim}: {n} novčanik s popisa kupio ga je prvi put, od {kad1} do {kad2}.",
        "bn_2": "{sim}: {n} novčanika s popisa kupila su ga prvi put, od {kad1} do {kad2}.",
        "bn": "{sim}: {n} novčanika s popisa kupilo ga je prvi put, od {kad1} do {kad2}.",
        "bs_1": "{sim}: {n} novčanik s popisa kupio ga je prvi put, {kad}.",
        "bs_2": "{sim}: {n} novčanika s popisa kupila su ga prvi put, {kad}.",
        "bs": "{sim}: {n} novčanika s popisa kupilo ga je prvi put, {kad}.",
        "b_mc": "Tržišna vrijednost kad smo vidjeli kupnju: {mc}.",
        "b_mc0": "Tržišnu vrijednost nismo izmjerili.",
        "b_skr": "Nije prikazano jer nije prošlo provjeru ili još nije provjereno: {n}.",
        "zdr": "Trgovanje ovim tokenom više ne prolazi našu provjeru, pa o rasponu ne javljamo. Razlozi su na stranici tokena.",
        "b_prazno": "U zadnjih 48 sati nismo vidjeli nijednu prvu kupnju novčanika s popisa.",
        "b_dio_1": "Danas prikazujemo samo dio kupnji: još {x} nije prikazana.",
        "b_dio_2": "Danas prikazujemo samo dio kupnji: još {x} nisu prikazane.",
        "b_dio": "Danas prikazujemo samo dio kupnji: još {x} nije prikazano.",
        "b_dio0": "Danas prikazujemo samo dio kupnji iz zadnjih 48 sati.",
        "b_tko": "Novčanici",
        "u_da": "Što je bilo nakon takvih kupnji, od {od} do {do}: vidjeli smo ih {s}. Za {m} smo izmjerili ishod nakon "
                "troška trgovanja: {k} u plusu, {l} u minusu. Za {x} nismo mogli izmjeriti (bez cijene ili likvidnosti).",
        "u_nestalo": "Za {y} je cijena nestala nakon kupnje; njih ne brojimo ni u plus ni u minus.",
        "u_otv": "Za {o} još čekamo ishod.",
        "u_td": "Kad isti token isti dan brojimo jednom: {tk} u plusu, {tl} u minusu.",
        "u_ne": "Još nemamo dovoljno izmjerenih kupnji da pokažemo što je bilo nakon njih.",
        "c1": "„Prvi put” znači prvi put otkako mjerimo kupnje tog novčanika.",
        "c2": "Ne vidimo svaku kupnju: neki novčanici s popisa nisu stalno praćeni.",
        "c3": "Broj u plusu ne govori koliko je tko zaradio ili izgubio.",
        "c3b": "Svaku kupnju brojimo zasebno, i kad isti novčanik isti token kupi ponovno nakon više od jednog dana.",
        "citati": "Kako čitati",
        "c4": "Za raspon cijenu gledamo jednom na sat, pa to upozorenje može kasniti do sat vremena i kratke izlete ne vidimo.",
        "c5": "Brojimo samo završene raspone tokena koje smo tada pratili: {n} {raspona} na {t} {tokena}, od {od}. "
              "Jedan token može imati više raspona.",
        "nfa": "Ovo su izmjerene činjenice, ne preporuka. Nije financijski savjet.",
        "novo": "novo",
    },
    "en": {
        "uvod": "Here you see when a token you turned alerts on for comes back into its range or gets a new range, "
                "when its liquidity suddenly falls, and when a wallet from our list buys a token for the first time.",
        "h2a": "Tokens you get alerts for",
        "a_prazno": "You have no alert yet. Open a token and tap “Alert me on this token”.",
        "a_link": "Tokens in a range now",
        "novi": "{sim} has a new range: from {lo} to {hi}. Running since {od}.",
        "novi_bio": "{sim} got a range from {lo} to {hi} on {kad}.",
        "ispod": "The price of {sim} was below the low of its range and came back into it ({kad}). "
                 "Range: from {lo} to {hi}.",
        "iznad": "The price of {sim} was above the high of its range and came back into it ({kad}). "
                 "Range: from {lo} to {hi}.",
        "ne_povratci": "How ranges ended so far (not returns):",
        "staro": "The range data of this token is old, last computed {kad}.",
        "l1": "Liquidity in the pool of {sim} that we read suddenly fell: from {prije} to {sada} ({kad}).",
        "l_od": "You have followed this token since {od}.",
        "l_nov": "At the same time {n} wallets we track sold it.",
        "l_cij": "At the same time the price fell too, by {x}%, but liquidity fell more than the price explains.",
        "l_moz": "At the same time the price fell too, by {x}%. We cannot tell how much money was taken out of the pool "
                 "and how much liquidity fell because of the price.",
        "l_ne": "We do not know the reason.",
        "l_svi": "Another source shows more liquidity for the whole token than for this pool, so a part may be in other pools.",
        "l_manji": "We do not report liquidity falls of this token now: by another source, the pool we read holds only a "
                   "small part of its liquidity.",
        "vise": "more than 99",
        "l_pool": "We now read another pool of this token, so the liquidity may only have moved.",
        "c6": "Liquidity is the money in the pool the token is bought from and sold into. We report a fall only when "
              "several readings in a row confirm it and the price alone does not explain it or the pool is left almost "
              "empty, at most once a day per token.",
        "c7": "We can miss some falls. We read one pool per token: when it is only a smaller pool, the token says so, and "
              "when we move to another pool or our readings are missing, we send no alert. In some pools we cannot tell "
              "money taken out from a large price fall.",
        "h2b": "Buys by wallets from our list",
        "b_sto": "The list holds wallets we track that passed our check of their past buys. It is a look back: it does "
                 "not mean it will stay so.",
        "b1": "{sim}: 1 wallet from the list bought it for the first time, {kad}.",
        "bn": "{sim}: {n} wallets from the list bought it for the first time, from {kad1} to {kad2}.",
        "bs": "{sim}: {n} wallets from the list bought it for the first time, {kad}.",
        "b_mc": "Market cap when we saw the buy: {mc}.",
        "b_mc0": "We did not measure the market cap.",
        "b_skr": "Not shown because it did not pass the check or was not checked yet: {n}.",
        "zdr": "The trading in this token no longer passes our check, so we do not report on its range. The reasons are on the token's page.",
        "b_prazno": "In the last 48 hours we saw no first buy by a wallet from the list.",
        "b_dio_1": "Today we show only a part of the buys: {x} more is not shown.",
        "b_dio": "Today we show only a part of the buys: {x} more are not shown.",
        "b_dio0": "Today we show only a part of the buys of the last 48 hours.",
        "b_tko": "Wallets",
        "u_da": "What happened after such buys, from {od} to {do}: we saw {s}. For {m} we measured the result after "
                "trading cost: {k} in profit, {l} at a loss. {x} could not be measured (no price or liquidity).",
        "u_nestalo": "For {y} the price disappeared after the buy; they are in neither count.",
        "u_otv": "For {o} we are still waiting for the result.",
        "u_td": "Counting the same token on the same day once: {tk} in profit, {tl} at a loss.",
        "u_ne": "We do not have enough measured buys yet to show what happened after them.",
        "c1": "“First time” means the first time since we started measuring that wallet's buys.",
        "c2": "We do not see every buy: some wallets on the list are not tracked all the time.",
        "c3": "The number in profit does not say how much anyone made or lost.",
        "c3b": "Every buy counts separately, also when the same wallet buys the same token again after more than a day.",
        "citati": "How to read this",
        "c4": "For ranges we look at the price once an hour, so that alert can be up to an hour late and we do not see short moves.",
        "c5": "We count only ended ranges of tokens we tracked at the time: {n} {raspona} on {t} {tokena}, since {od}. "
              "One token can have several ranges.",
        "nfa": "These are measured facts, not a recommendation. Not financial advice.",
        "novo": "new",
    },
}
CSS = """<style>
.upz{max-width:640px}.upz .upz-t{border-bottom:1px solid var(--line);padding:14px 0}
.upz .upz-h{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:44px}
.upz .upz-h a{font-size:19px;font-weight:700;color:var(--fg);text-decoration:none;overflow-wrap:anywhere}
.upz .upz-h button{all:unset;box-sizing:border-box;cursor:pointer;font-size:14px;color:var(--acc);padding:10px 0 10px 12px;white-space:nowrap}
.upz p{margin:6px 0 0;font-size:15px;line-height:1.45;overflow-wrap:anywhere}.upz .mut{color:var(--mut)}
.upz .upz-e{margin:10px 0 0;padding:10px 12px;border:1px solid var(--line);border-radius:12px}
.upz .upz-e p:first-child{margin-top:0}.upz .upz-n{display:none;margin-left:6px;font-size:12px;font-weight:600;color:#fff;
background:var(--acc);border-radius:999px;padding:1px 7px}.upz .je-novo .upz-n{display:inline-block}
.upz ul{margin:10px 0 0;padding-left:20px;font-size:15px;line-height:1.5}.upz li{margin:4px 0}
.upz details{margin:6px 0 0;font-size:15px}.upz summary{cursor:pointer;color:var(--acc);min-height:32px}
.upz .upz-w{display:flex;justify-content:space-between;gap:12px;padding:6px 0;border-top:1px solid var(--line)}
</style>"""
# "new" since the reader's last visit: a time kept in this browser only; the page works without it
NOVO_JS = """<script>(function(){try{var k='upz_vidio',s=window.localStorage,z=parseInt(s.getItem(k)||'0',10),
e=document.querySelectorAll('.upz [data-ts]');for(var i=0;i<e.length;i++){if(z&&parseInt(e[i].getAttribute('data-ts'),10)>z)
e[i].classList.add('je-novo')}s.setItem(k,String(Math.floor(Date.now()/1000)))}catch(x){}})();</script>"""
_KES = {}       # small in-process cache, 60 s: the "now" row of a token and the all-token record
KES_S = 60


def _kes(key, fn):
    t = time.monotonic()
    hit = _KES.get(key)
    if hit and t - hit[0] < KES_S:
        return hit[1]
    if len(_KES) > 400:
        _KES.clear()
    try:
        v = fn()
    except Exception:  # noqa: BLE001 - a missing reading is shown as missing
        v = None
    _KES[key] = (t, v)
    return v


def _kad(ts, j):
    """The time of an event, UTC (as the range block of the token page writes it)."""
    from raspon import recenice
    t = time.gmtime(ts)
    return f"{recenice.datum(ts, j)} {t.tm_hour:02d}:{t.tm_min:02d} UTC"


def _sim(simbol, mint):
    from ui.html import short
    return simbol or short(mint)


def _dogadaj(e, j, uzorak_min, sada_od=None):
    """One stored range event as HTML: the sentence, then how ranges ended, from the counts stored WITH the event.
    A return is dated by the price that was measured inside the range (cijena_ts), not by the evaluator's clock.
    A "new range" speaks in the present only while that range is the token's live one (sada_od); otherwise it is
    a dated fact in the past."""
    from raspon import recenice
    t = P[j]
    sim = _sim(e["simbol"], e["mint"])
    lo, hi = recenice.cijena(e["lo"], j), recenice.cijena(e["hi"], j)
    if e["vrsta"] == "povratak":
        prva = t["iznad" if e["strana"] == "iznad" else "ispod"].format(sim=sim, kad=_kad(e.get("cijena_ts") or e["ts"], j),
                                                                         lo=lo, hi=hi)
    elif sada_od is not None and sada_od == e["od_ts"]:
        prva = t["novi"].format(sim=sim, lo=lo, hi=hi, od=_kad(e["od_ts"], j))
    else:
        prva = t["novi_bio"].format(sim=sim, lo=lo, hi=hi, kad=_kad(e["ts"], j))
    tok = {"povijest": {"zavrseno": e["tok_n"], "dolje": e["tok_dolje"], "gore": e["tok_gore"],
                        "izblijedio": e["tok_izblijedio"]}}
    druga = recenice.druga(tok, {"zavrseno": e["svi_n"], "dolje": e["svi_dolje"]}, j, uzorak_min)
    if e["vrsta"] == "povratak":
        druga = t["ne_povratci"] + " " + druga
    return (f'<div class=upz-e data-ts={int(e["ts"])}><p>{esc(prva)}<span class=upz-n>{esc(t["novo"])}</span></p>'
            f'<p class=mut>{esc(druga)}</p></div>')


def _pad(e, j, od_ts):
    """One confirmed fall of liquidity as HTML: the fact and its time, since when this user follows the token, then
    one reason (what happened at the same time) or that we do not know it."""
    from raspon import recenice
    from upozorenja import likvidnost
    t = P[j]
    prva = t["l1"].format(sim=_sim(e["simbol"], e["mint"]), prije=_mc(e["liq_prije"], j), sada=_mc(e["liq_sada"], j),
                          kad=_kad(e["pad_ts"], j))
    if e["razlog"] == "novcanici" and e["razlog_n"]:
        n = int(e["razlog_n"])
        kljuc = "l_nov"
        if j == "hr":
            kljuc = "l_nov_1" if recenice._jedan(n) else "l_nov_2" if recenice._par(n) else "l_nov"
        zasto = t[kljuc].format(n=n)
    elif e["razlog"] in ("cijena", "cijena_mozda") and e["cijena_prije"]:
        x = 100 * (1 - e["cijena_sada"] / e["cijena_prije"])
        zasto = t["l_cij" if e["razlog"] == "cijena" else "l_moz"].format(x=t["vise"] if x > 99 else round(x))
    else:
        zasto = t["l_ne"]
    druga = t["l_od"].format(od=_kad(od_ts, j)) + " " + zasto
    if (e["svi_omjer"] or 0) >= likvidnost.DRUGI:
        druga += " " + t["l_svi"]
    sada = _kes(("pool", e["mint"]), lambda: likvidnost.pool_sada(e["mint"]))
    if sada and sada != e["pool"]:
        druga += " " + t["l_pool"]
    return (f'<div class=upz-e data-ts={int(e["ts"])}><p>{esc(prva)}<span class=upz-n>{esc(t["novo"])}</span></p>'
            f'<p class=mut>{esc(druga)}</p></div>')


def _padovi(con, mint, od_ts, j):
    """[(ts, html)] of the falls this user should see; [] on any error (the page never depends on them)."""
    from upozorenja import store
    try:
        return [(e["ts"], _pad(e, j, od_ts)) for e in store.padovi(con, mint, od_ts)]
    except Exception as e:  # noqa: BLE001
        print(f"upozorenja: likvidnost: {type(e).__name__}: {e}"[:200])
        return []


def _a(con, user, j, now):
    """Section A: (html, number of active tokens)."""
    from raspon import citaj, jezgra
    from upozorenja import likvidnost, store
    t = P[j]
    moji = store.prati(con, user) if con is not None else []
    if not moji:
        return (f'<p class=ms-hint>{esc(t["a_prazno"])}</p>'
                f'<p><a href="/tokens?t=raspon">{esc(t["a_link"])}</a></p>'), 0
    uzorak_min = int(jezgra.parametri().get("uzorak_min", 5))
    out = [f'<h2 class=ms-h2 id=tokeni>{esc(t["h2a"])}</h2>']
    mints = tuple(m[0] for m in moji[:store.MAX_PRATI])
    manji = _kes(("manji", mints), lambda: likvidnost.nepraceni(mints, now)) or ()
    from kvaliteta import zdravlje
    skr = _kes(("zdravlje", mints), lambda: zdravlje.nezdravi(mints)) or ()
    for mint, simbol, od_ts in moji[:store.MAX_PRATI]:
        r = _kes(("tok", mint), lambda m=mint: citaj.za_token(m, now))
        if r and r.get("status") == "zastarjelo":
            sada = t["staro"].format(kad=_kad(r["izracun_ts"], j)) if r.get("izracun_ts") else ""
        else:
            sada = ((r or {}).get("recenice") or {}).get(j, [""])[0]
        ev = [(e["ts"], _dogadaj(e, j, uzorak_min, (r or {}).get("od_ts"))) for e in store.dogadaji(con, mint, 5)]
        if mint in skr:   # 23.12.: it looks staged: no range talk about it, the liquidity warnings stay
            sada, ev = t["zdr"], []
        ev = "".join(h for _t, h in sorted(ev + _padovi(con, mint, od_ts, j), key=lambda x: -x[0]))   # newest first
        out.append(f'<div class=upz-t><div class=upz-h><a href="/token/{esc(mint)}">{esc(_sim((r or {}).get("simbol") or simbol, mint))}</a>'
                   f'<form method=post action="{POSTS[1]}"><input type=hidden name=m value="{esc(mint)}">'
                   f'<button type=submit>{esc(T[j]["gumb_off"])}</button></form></div>'
                   + (f"<p>{esc(sada)}</p>" if sada else "")
                   + (f'<p class=mut>{esc(t["l_manji"])}</p>' if mint in manji else "") + ev + "</div>")
    return "".join(out), len(moji)


def _mc(x, j):
    """A market cap for a sentence: $12.3M / 12,3 M $."""
    for lim, sl in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if x >= lim:
            v = f"{x / lim:.1f}"
            return f"${v}{sl}" if j == "en" else f"{v.replace('.', ',')} {sl} $"
    return f"${x:.0f}" if j == "en" else f"{x:.0f} $"


def _ucinak_html(u, j):
    """The record line of the wallet list: numbers only from enough token-days, else that we have none yet.
    A stored value of another shape (an older version, a hand edit) reads as "none yet", never as an error."""
    from raspon import recenice
    from upozorenja import novcanici
    t = P[j]
    try:
        if (u.get("token_dana") or 0) < novcanici.MIN_TOKEN_DANA or not u.get("od_ts") or not u.get("do_ts"):
            raise ValueError("not enough yet")
        od, do = recenice.datum(u["od_ts"], j), recenice.datum(u["do_ts"], j)
        s, m, k, x = (int(u[key]) for key in ("vidjeno", "izmjereno", "plus", "bez"))
        o = int(u.get("otvoreno") or 0)
        y, td, tk = int(u.get("nestalo") or 0), int(u["token_dana"]), u.get("td_plus")
        red = t["u_da"].format(od=od, do=do, s=s, m=m, k=k, l=m - k, x=x)
        if y > 0:           # entered, then the price was gone: in neither count, and said so
            red += " " + t["u_nestalo"].format(y=y)
        if o > 0:           # not old enough yet: said, so the counts add up
            red += " " + t["u_otv"].format(o=o)
        if tk is not None:  # many wallets on one token on one day are one token-day
            red += " " + t["u_td"].format(tk=int(tk), tl=td - int(tk))
    except (AttributeError, KeyError, TypeError, ValueError):
        return f'<p class=mut>{esc(t["u_ne"])}</p>'
    return "<p class=mut>" + esc(red) + "</p>"


def _b(con, j, now):
    """Section B: first buys by wallets from our list in the last 48 hours, then the measured record of such buys
    (shown also when it is poor). Addresses are shortened and lead to the app's wallet page."""
    from raspon import recenice
    from ui.html import short
    from upozorenja import novcanici
    t = P[j]
    d = novcanici.nedavne(now)
    from kvaliteta import zdravlje   # 23.12.: only tokens that pass every check
    skr = _kes(("skriveni", tuple(x["token"] for x in d["tokeni"])), lambda: zdravlje.skriveni([x["token"] for x in d["tokeni"]])) or {}
    d = dict(d, tokeni=[x for x in d["tokeni"] if x["token"] not in skr])
    out = [f'<h2 class=ms-h2 id=novcanici>{esc(t["h2b"])}</h2><p class=ms-hint>{esc(t["b_sto"])}</p>']
    if skr:
        out.append(f'<p class=mut>{esc(t["b_skr"].format(n=len(skr)))}</p>')
    if not d["tokeni"] and not skr:
        out.append(f'<p>{esc(t["b_prazno"])}</p>')
    for tok in d["tokeni"]:
        ks = tok["kupnje"]
        sim = tok["simbol"] or short(tok["token"])
        n = len(ks)
        if n == 1:
            red = t["b1"].format(sim="\0", kad=_kad(ks[0][1], j))
        else:
            kljuc = "bn"
            if j == "hr":
                kljuc = "bn_1" if recenice._jedan(n) else "bn_2" if recenice._par(n) else "bn"
            kad1, kad2 = _kad(ks[0][1], j), _kad(ks[-1][1], j)
            if kad1 == kad2:    # bought in the same minute (the usual case for this list): one time, not "from x to x"
                red = t[kljuc.replace("bn", "bs")].format(sim="\0", n=n, kad=kad1)
            else:
                red = t[kljuc].format(sim="\0", n=n, kad1=kad1, kad2=kad2)
        red = esc(red).replace("\0", f'<a href="/token/{esc(tok["token"])}">{esc(sim)}</a>')
        mc = t["b_mc"].format(mc=_mc(tok["mcap"], j)) if tok["mcap"] else t["b_mc0"]
        tko = "".join(f'<div class=upz-w><a href="/wallet/{esc(w)}"><code>{esc(short(w))}</code></a>'
                      f'<span class=mut>{esc(_kad(ts, j))}</span></div>' for w, ts in ks)
        out.append(f'<div class=upz-t data-ts={max(k[1] for k in ks)}><p>{red}<span class=upz-n>{esc(t["novo"])}</span></p>'
                   f'<p class=mut>{esc(mc)}</p>'
                   f'<details><summary>{esc(t["b_tko"])} ({n})</summary>{tko}</details></div>')
    x = d["nije_prikazano"]
    if x and not d.get("neprovjereno"):
        kljuc = "b_dio"
        if j == "hr":
            kljuc = "b_dio_1" if recenice._jedan(x) else "b_dio_2" if recenice._par(x) else "b_dio"
        elif x == 1:
            kljuc = "b_dio_1"
        out.append(f'<p class=mut>{esc(t[kljuc].format(x=x))}</p>')
    elif d["djelomicno"]:
        out.append(f'<p class=mut>{esc(t["b_dio0"])}</p>')
    out.append(_ucinak_html(novcanici.ucinak_citaj(con), j))
    return "".join(out)


def _citati(j, b):
    from raspon import citaj, recenice
    t = P[j]
    li = [t[k] for k in ("c1", "c2", "c3", "c3b") if b and k in t] + [t["c4"], t["c6"], t["c7"]]
    u = _kes(("ucinak",), citaj.ucinak) or {}
    if u.get("zavrseno") and u.get("tokena_s_rasponom") and u.get("od_ts"):
        n, tn = u["zavrseno"], u["tokena_s_rasponom"]
        if j == "hr":
            raspona, tokena = "raspon" if recenice._jedan(n) else "raspona", "tokenu" if recenice._jedan(tn) else "tokena"
        else:
            raspona, tokena = "range" if n == 1 else "ranges", "token" if tn == 1 else "tokens"
        li.append(t["c5"].format(n=n, t=tn, raspona=raspona, tokena=tokena,
                                 od=recenice.datum(u["od_ts"], j)).replace(".. ", ". "))
    return f'<h2 class=ms-h2>{esc(t["citati"])}</h2><ul>' + "".join(f"<li>{esc(x)}</li>" for x in li) + "</ul>"


def page(user, now=None):
    """(title, body) of the alerts page for one user. Read-only: league.db is opened with mode=ro, a GET writes
    nothing. Title and body are in the reader's language; the body is marked translate=no."""
    from upozorenja import store
    now = int(time.time() if now is None else now)
    j = _j()
    t = P[j]
    con = store.ro()
    try:
        a, n = _a(con, user, j, now)
        b = _b(con, j, now)
    finally:
        if con is not None:
            con.close()
    body = (CSS + f'<div class="ms-page upz" translate=no lang={j}><div class=ms-top><h1 class=ms-h1 translate=no>{esc(T[j]["naslov"])}</h1></div>'
            f'<p class=ms-hint>{esc(t["uvod"])}</p>' + (a + b if n else b + a) + _citati(j, bool(b))
            + f'<p class=ms-hint>{esc(t["nfa"])}</p></div>' + NOVO_JS)
    return T[j]["naslov"], body
