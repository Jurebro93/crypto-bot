"""BNB Chain as the second network of the product (29.11., vlasnik: "počni prikazivati [BNB] kao drugu mrežu. Počni
prikazivati BNB tokene.").

  * The network switch "Solana | BNB Chain" is shown only on the coin lists: the public Solana and BNB coin lists
    (public_switch) and, while ui/tokens.MREZA_PILL is on, the app's Tokeni page and BNB token list (app_switch;
    14.12., val 2: off, the chip "BNB" of the one token list is the network choice there). A single coin's page (app
    or public, Solana or BNB) has no switch, only its link back to the list (owner, 8.12.: a coin belongs to one
    network). Solana stays the default; the choice is the address, never a cookie:
      app      /tokens                      | /bnb/tokeni, /bnb/token/<0x…>
      public   /solana-meme-coins, /coin/x  | /bnb-chain-meme-coins, /bnb-chain/coin/<0x…>   (and /hr/… twins)
  * The BNB token list and token page read bnb.db only through bnb/pogled.py (read-only, what the bnb job stored);
    no page here ever calls a network source. Missing data: "Podaci se skupljaju".
  * Early buyers who sold into a pump are aggregate statistics only. Wallet addresses appear only in the app, in the
    owner's copy (class "adm-only own-only", stripped server-side for everyone else), as on /bnb today; the public
    pages never show one.
  * Indexing (owner's rule after the crawl-budget problem): every BNB page is noindex (meta robots + X-Robots-Tag
    "noindex, nofollow" from run_ui), never in the sitemap (ui/seoindex is unchanged and does not list them),
    robots.txt keeps them disallowed (no Allow line), and links to them from indexed pages carry rel=nofollow.
"""
import re
import time
from urllib.parse import quote

from ui.html import esc

APP_LIST = "/bnb/tokeni"
APP_TOKEN = "/bnb/token/"
PUB = {"en": {"list": "/bnb-chain-meme-coins", "prof": "/bnb-chain/coin/", "sol": "/solana-meme-coins"},
       "hr": {"list": "/hr/bnb-chain-meme-coini", "prof": "/hr/bnb-chain/coin/", "sol": "/hr/solana-meme-coini"}}
ADDR = re.compile(r"0x[0-9a-fA-F]{40}")
PUBLIC_RX = re.compile(r"(/hr)?/bnb-chain/coin/[^/]+|/bnb-chain-meme-coins|/hr/bnb-chain-meme-coini")
LIST_N = 400
VIEWS = (("mcap", "Po mcapu"), ("rast", "Rast 24 h"), ("pumpe", "S pumpama"))

SWITCH_CSS = (".mreza{display:inline-flex;gap:2px;padding:3px;border:1px solid var(--line,#e5e7eb);border-radius:999px;"
              "background:var(--soft,#f3f4f6);margin:12px 0 4px;max-width:100%}"
              ".mreza a{padding:7px 14px;border-radius:999px;font-size:14px;font-weight:600;color:var(--mut,#667);"
              "text-decoration:none;display:inline-flex;align-items:center;gap:7px;white-space:nowrap}"
              ".mreza a.on{background:var(--card,#fff);color:var(--fg,#111);box-shadow:0 1px 3px rgba(0,0,0,.14)}"
              ".mreza i{width:9px;height:9px;border-radius:50%;display:inline-block;flex:none}"
              ".mreza .sol i{background:linear-gradient(135deg,#9945ff,#14f195)}.mreza .bnb i{background:#f0b90b}")


def is_public(path):
    return bool(PUBLIC_RX.fullmatch(path or ""))


def _switch(sol_href, bnb_href, cur, label, nofollow=False):
    rel = " rel=nofollow" if nofollow else ""
    on = ' class="sol on" aria-current=page' if cur == "sol" else ' class=sol'
    onb = ' class="bnb on" aria-current=page' if cur == "bnb" else ' class=bnb'
    return (f"<style>{SWITCH_CSS}</style><nav class=mreza aria-label=\"{esc(label)}\">"
            f"<a href=\"{sol_href}\"{on}><i></i>Solana</a><a href=\"{bnb_href}\"{onb}{'' if cur == 'bnb' else rel}>"
            f"<i></i>BNB Chain</a></nav>")


def app_switch(cur="sol"):
    """The switch in the app (Croatian; ui/i18n translates the label)."""
    return _switch("/tokens", APP_LIST, cur, "Mreža")


def public_switch(lang, cur="sol"):
    """The switch on the public site. From an indexed Solana page the BNB link is rel=nofollow (crawl budget)."""
    p = PUB["en" if lang == "en" else "hr"]
    return _switch(p["sol"], p["list"], cur, "Network" if lang == "en" else "Mreža", nofollow=cur == "sol")


# ---------- formatting -------------------------------------------------------------------------------------------

def _sig(p):
    """Decimals for a price: 4 significant digits under 1 $, 2 above."""
    import math
    if p >= 1:
        return 2
    if p >= 0.01:
        return 4
    return min(14, 3 - math.floor(math.log10(p)))


def price_hr(p):
    from ui import redak as R
    if not p:
        return R.DASH
    return f"{R.num(p, _sig(p))}{R.NBSP}$"


def price_pub(p, lang):
    from ui import public as P
    return P._price(p, lang) if p else "–"


def _utc(ts, lang):
    if not ts:
        return "–"
    return time.strftime("%Y-%m-%d %H:%M UTC" if lang == "en" else "%d.%m.%Y. %H:%M UTC", time.gmtime(int(ts)))


def _sym(t):
    return t.get("symbol") or (t.get("token") or "")[:8]


def _sort(rows, view):
    if view == "rast":
        return sorted((r for r in rows if r.get("chg24") is not None), key=lambda r: -r["chg24"])
    if view == "pumpe":
        return sorted((r for r in rows if r.get("pumps")), key=lambda r: (-(r.get("last_pump") or 0), -r["pumps"]))
    return rows


def _pumps_hr(n):
    n = int(n or 0)
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} pumpa"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} pumpe"
    return f"{n} pumpi"


def _chart(pts, sym, title):
    from ui import coins as K
    if len(pts) < 2:
        return ""
    up = pts[-1][1] >= pts[0][1]
    return K.svg_line(pts, color="#16a34a" if up else "#dc2626", label=f"{sym} {title}")


def _data():
    from bnb import pogled, store
    return store, pogled


# ---------- the app (logged in; Croatian, translated by ui/i18n for English) -----------------------------------------

APP_CSS = """<style>
.bm-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:10px;margin:14px 0}
.bm-grid .st{border:1px solid var(--line);border-radius:12px;background:var(--card);padding:10px 12px;min-width:0}
.bm-grid .v{font-size:19px;font-weight:700;letter-spacing:-.01em;overflow-wrap:anywhere}
.bm-grid .l{font-size:12.5px;color:var(--mut);line-height:1.3}
.bm-card{border:1px solid var(--line);border-radius:14px;background:var(--card);padding:14px;margin:10px 0}
.bm-card .rng{display:flex;justify-content:space-between;font-size:13px;color:var(--mut);margin-top:4px}
.bm-note{font-size:13px;color:var(--mut);margin:8px 0 14px;line-height:1.45}
.bm-addr{font-size:13px;background:var(--soft);border-radius:6px;padding:2px 6px;word-break:break-all}
.bm-wait{text-align:center;padding:26px 6px 18px;font-size:15px;color:var(--mut)}
.bm-own{border:1px dashed var(--line);border-radius:12px;padding:4px 12px 10px;margin:16px 0}
.bm-x a{color:var(--acc)}
</style>"""
WAIT_HR = "Podaci se skupljaju."
NOT_ADVICE_HR = "Podaci, ne financijski savjet. Prošli rezultat ne jamči budući."
OWNER_LINK = ('<p class="adm-only own-only bm-note"><a href="/bnb">Cijela analiza BNB Chaina: pumpe, novčanici i '
              'mjerenje (samo vlasnik) →</a></p>')


def _stat(v, label):
    return f"<div class=st><div class=v>{v}</div><div class=l>{esc(label)}</div></div>"


def _fdv_title(t, lang=None):
    """8.12. (prijedlog 10 korak 3, stavka 5): a value that is only the FDV says what FDV is (title of its mark)."""
    if not (t.get("mcap_fdv") and t.get("mcap")):
        return ""
    if lang in T:
        return f' title="{esc(T[lang]["fdv_t"])}"'
    from ui.tokens import FDV_TITLE
    return f' title="{esc(FDV_TITLE)}"'


def _app_row(t):
    from ui import redak as R
    sym, name = _sym(t), t.get("name") or ""
    ch, n = t.get("chg24"), t.get("pumps") or 0
    sub = [_pumps_hr(n), f"zadnja {R.ago(t.get('last_pump'))}"] if n else []
    if t.get("liq"):
        sub.append(f"likv. {R.usd(t['liq'])}")
    sub_txt = " · ".join(f"<span>{esc(x)}</span>" for x in sub)
    nm = f'<span class="mc-nm" translate=no>{esc(name)}</span>' if name and name.lower() != sym.lower() else ""
    chs = f'<span class="{R.tone(ch)}">{esc(R.pct(ch, 1))}</span>' if ch is not None else esc(R.DASH)
    attrs = f'data-s="{esc((sym + " " + name + " " + t["token"]).lower())}"'
    return (f'<a class="mc-r" href="{APP_TOKEN}{esc(t["token"])}" {attrs}>'
            f'<span class="mc-n"><b translate=no>{esc(sym)}</b>{nm}</span>'
            f'<span class="mc-w">{sub_txt or esc(price_hr(t.get("price")))}</span>'
            f'<span class="mc-m"{_fdv_title(t)}>{esc(R.usd(t.get("mcap")) + (" FDV" if t.get("mcap_fdv") else "") if t.get("mcap") else R.DASH)}</span>'
            f'<span class="mc-c">{chs}</span>'
            f'<span class="mc-l">{esc(R.usd(t.get("vol24")) if t.get("vol24") is not None else R.DASH)}</span>'
            '<span class="ms-chev" aria-hidden="true"></span></a>')


def app_list(qs=None, now=None):
    """/bnb/tokeni: the BNB Chain memecoins we follow (title, body). 14.12. (val 2, spoji-tokeni): the list is the
    fourth chip of the one token list, so it prints the chips of the Tokeni page (ui/tokens.switch) with "BNB" lit,
    above its own three views; the network pill is printed only while ui/tokens.MREZA_PILL is on."""
    from ui import redak as R
    from ui import tokens as TK
    now = now or time.time()
    view = (qs or {}).get("v") or "mcap"
    view = view if view in dict(VIEWS) else "mcap"
    store, pogled = _data()
    rows = pogled.token_list(LIST_N, now=now) if store.ro() is not None else []
    chips = TK.switch(APP_LIST)
    b = [TK.MC_CSS, APP_CSS, '<div class="ms-page ms-wide" id="mc-root">', R.top("BNB Chain tokeni"),
         app_switch("bnb") if TK.MREZA_PILL else ""]
    if not rows:
        b += [chips, f'<div class=bm-wait>{WAIT_HR} Popis BNB Chain meme tokena pojavi se ovdje čim bude spremljen prvi '
              'prolaz.</div>', OWNER_LINK, "</div>"]
        return "BNB Chain tokeni", "".join(b)
    seen = pogled.as_of(rows)   # 8.12.: the oldest row's values (no row is older than what the page says)
    n_p = sum(1 for r in rows if r.get("pumps"))
    n_m = sum(1 for r in rows if r.get("meme"))
    # 8.12. (review): counts after a colon, so the Croatian needs no number agreement ("1 drugih tokena")
    b.append(f'<p class="mc-ans">{esc(f"Meme coini na BNB Chainu: {R.num(n_m)}. Ostali tokeni koje pratimo: {R.num(len(rows) - n_m)}. Zabilježenu pumpu imalo je: {R.num(n_p)}.")}</p>')
    if seen:
        b.append(f'<p class="ms-sub">{esc("Osvježeno " + R.ago(seen, now))}</p>')
    if pogled.stale(rows, now):
        b.append(f'<p class="bm-note">{esc(STALE["hr"])}</p>')
    b.append(chips)
    b.append(R.seg([(APP_LIST if k == "mcap" else f"{APP_LIST}?v={k}", lab) for k, lab in VIEWS],
                   APP_LIST if view == "mcap" else f"{APP_LIST}?v={view}"))
    b.append(TK.SEARCH)
    sel = _sort(rows, view)
    if sel:
        b.append('<div class="mc-head"><span>Token</span><span class="r p">mcap · 24 h</span><span class="r d">Mcap</span>'
                 '<span class="r d">24 h</span><span class="r d">Volumen 24 h</span><span></span></div>')
        if view == "mcap":   # 8.12.: "meme" only with evidence; the other tokens we follow under their own heading
            mem, oth = [t for t in sel if t.get("meme")], [t for t in sel if not t.get("meme")]
            if mem:
                b.append(f'<div class="mc-list">{"".join(_app_row(t) for t in mem)}</div>')
            if oth:
                b += [f'<h2 class=ms-h2><span>{esc(OTHER["hr"][0])}</span></h2><p class=bm-note>{esc(OTHER["hr"][1])}</p>',
                      f'<div class="mc-list">{"".join(_app_row(t) for t in oth)}</div>']
        else:
            b.append(f'<div class="mc-list">{"".join(_app_row(t) for t in sel)}</div>')
        b.append('<div class="mc-empty" id="mc-none" hidden>Nema tokena s tim simbolom ili adresom na ovom popisu.</div>')
    else:
        b.append(f'<div class=bm-wait>{"Još nema zabilježenih pumpi." if view == "pumpe" else WAIT_HR}</div>')
    b += [f'<p class=bm-note>{NOT_ADVICE_HR}</p>', OWNER_LINK, "</div>", TK.MC_JS.replace("location.href='/token/'+v",
                                                                                         "location.href='/bnb/token/'+v")
          .replace("MINT=/^[1-9A-HJ-NP-Za-km-z]{32,44}$/", "MINT=/^0x[0-9a-fA-F]{40}$/")]
    return "BNB Chain tokeni", "".join(b)


TIER_HR = {"pumpa15": "15 M $ i više", "pumpa2": "2–15 M $"}
TIER_EN = {"pumpa15": "$15M+", "pumpa2": "$2–15M"}


def _addr_html(w):
    w = str(w or "")
    short = w if len(w) <= 14 else f"{w[:6]}…{w[-4:]}"
    return (f'<code class=bm-addr translate=no title="{esc(w)}">{esc(short)}</code> '
            f'<a href="https://bscscan.com/address/{quote(w)}" target=_blank rel="noopener noreferrer nofollow">BscScan ↗</a>')


def _buyers_hr(bu, pumps):
    from ui import redak as R
    if not pumps:
        return "<p class=bm-note>Za ovaj token još nismo zabilježili pumpu, pa nema ni ranih kupaca.</p>"
    if not bu.get("events_read"):
        return f"<p class=bm-note>{WAIT_HR} Kupnje prije skoka još se čitaju s lanca.</p>"
    grid = "".join([
        _stat(R.num(bu.get("early")), "ranih kupaca (kupili prije skoka)"),
        _stat(R.num(bu.get("sold")), "od njih prodali u rast"),
        _stat(esc(R.usd(bu.get("usd_in"))), "uložili ukupno"),
        _stat(esc(R.usd(bu.get("usd_out"))), "izašli ukupno"),
        _stat(esc(f"{R.num(bu['med_lead_min'])} min") if bu.get("med_lead_min") is not None else R.DASH,
              "medijan: kupili prije skoka"),
    ])
    return (f"<div class=bm-grid>{grid}</div><p class=bm-note>Zbroj svih novčanika na pumpama ovog tokena čije su kupnje "
            "pročitane. Statistika iz javnih podataka s lanca: ne govori tko stoji iza novčanika ni zašto.</p>")


def _owner_wallets(ws):
    from ui import redak as R
    if not ws:
        return ""
    lis = "".join(
        f"<li>{_addr_html(w['address'])} · <span>{esc(_pumps_hr(w['pumps']))}</span> · "
        f"<span>{esc('uloženo ' + R.usd(w['usd_in']) + ', izašlo ' + R.usd(w['usd_out']))}</span>"
        + (f" · <span>{esc(R.num(w['lead_min']))} min prije skoka</span>" if w.get("lead_min") is not None else "")
        + (" · <span>na popisu</span>" if w.get("listed") else "") + "</li>" for w in ws)
    return (f'<div class="adm-only own-only bm-own"><h2 class=ms-h2 data-sec="Adrese"><span>Adrese ranih kupaca (samo vlasnik)'
            f'</span></h2><ul class=bm-note style="margin-left:18px">{lis}</ul></div>')


def app_token(addr, qs=None, now=None):
    """/bnb/token/<0x…>: one BNB token (title, body), or None for an address that is not an address."""
    from ui import redak as R
    from ui.html import table
    now = now or time.time()
    if not ADDR.fullmatch(addr or ""):
        return None
    store, pogled = _data()
    d = pogled.token(addr.lower(), now=now) if store.ro() is not None else None
    if not d:
        body = (APP_CSS + '<div class="ms-page ms-wide">' + R.top("BNB Chain token")
                + f'<p class=bm-wait>{WAIT_HR} Ovaj token još nije u našem BNB Chain popisu.</p>'
                + f'<p class=bm-note><a href="{APP_LIST}">← BNB Chain tokeni</a></p>' + OWNER_LINK + "</div>")
        return "BNB Chain token", body
    t, pumps, bu = d["token"], d["pumps"], d["buyers"]
    sym = _sym(t)
    name = t.get("name") or ""
    ch = t.get("chg24")
    grid = "".join([
        _stat(esc(price_hr(t.get("price"))), "cijena"),
        _stat(esc(R.usd(t.get("mcap"))), "FDV" if t.get("mcap_fdv") else "mcap"),
        _stat(f'<span class="{R.tone(ch)}">{esc(R.pct(ch, 1))}</span>' if ch is not None else R.DASH, "promjena 24 h"),
        _stat(esc(R.usd(t.get("vol24"))), "volumen 24 h"),
        _stat(esc(R.usd(t.get("liq"))), "likvidnost"),
        _stat(R.num(t.get("pumps")), "pumpi zabilježeno"),
    ])
    charts = ""
    for title, pts in (("Cijena, zadnjih 7 dana", d["candles_1h"]), ("Cijena po danima", d["candles_1d"])):
        svg = _chart(pts, sym, title)
        if svg:
            charts += (f"<div class=bm-card><b>{esc(title)}</b>{svg}<div class=rng><span>{esc(price_hr(pts[0][1]))}</span>"
                       f"<span>{esc(price_hr(pts[-1][1]))}</span></div></div>")
    rows = []
    for p in pumps:
        x = p.get("peak_x")
        rows.append([esc(_utc(p.get("t0"), "hr")), (esc(TIER_HR.get(p.get("tier"), R.DASH)), 15 if p.get("tier") == "pumpa15" else 2),
                     (esc(f"{R.num(1 + x, 1)}×") if x else R.DASH, x or 0, "n"),
                     (esc(R.usd(p.get("mcap0"))), p.get("mcap0") or 0, "n"), (esc(R.usd(p.get("peak_mc"))), p.get("peak_mc") or 0, "n"),
                     (R.num(p["early"]) if p.get("early") is not None else R.DASH, p.get("early") or 0, "n"),
                     (R.num(p["sold"]) if p.get("sold") is not None else R.DASH, p.get("sold") or 0, "n")])
    tok = esc(t["token"])
    links = (f'<p class="bm-note bm-x"><code class=bm-addr translate=no>{tok}</code><br>'
             f'<a href="https://dexscreener.com/bsc/{tok}" target=_blank rel="noopener noreferrer nofollow">DexScreener ↗</a> · '
             f'<a href="https://bscscan.com/token/{tok}" target=_blank rel="noopener noreferrer nofollow">BscScan ↗</a></p>')
    head = (f'<div class="ms-top"><h1 class="ms-h1"><span translate=no>{esc(sym)}</span></h1></div>'
            + (f'<p class="ms-sub"><span translate=no>{esc(name)}</span> · BNB Chain</p>' if name and name.lower() != sym.lower()
               else '<p class="ms-sub">BNB Chain</p>'))
    seen = t.get("state_ts") or t.get("seen_ts")
    out = (f'<p class=bm-note><b>{esc(IZVAN["hr"])}</b> {esc(_razlog(t, "hr"))}</p>' if t.get("prati") is False else "")
    body = (APP_CSS + '<div class="ms-page ms-wide">' + f'<p class=bm-note><a href="{APP_LIST}">← BNB Chain tokeni</a></p>'
            + head + out + f"<div class=bm-grid>{grid}</div>"
            + (f'<p class=ms-sub>{esc("Osvježeno " + R.ago(seen, now))}</p>' if seen else "")
            + '<h2 class=ms-h2 id=cijena><span>Cijena</span></h2>'
            + (charts or f"<p class=bm-note>{WAIT_HR}</p>")
            + '<h2 class=ms-h2 id=pumpe><span>Pumpe</span></h2>'
            + "<p class=bm-note>Svaki skok koji smo zabilježili, najnoviji prvi: kada je počeo, koliko je puta narastao do vrha "
              "i market cap na početku i na vrhu.</p>"
            + table([("Početak skoka", ""), ("Veličina", ""), ("Vrh", "n"), ("Mcap na početku", "n"), ("Mcap na vrhu", "n"),
                     ("Rani kupci", "n"), ("Prodali u rast", "n")], rows, tid="bnbtokpumpe",
                    empty="Još nismo zabilježili pumpu ovog tokena.")
            + '<h2 class=ms-h2 id=kupci><span>Rani kupci</span></h2>' + _buyers_hr(bu, pumps)
            + _owner_wallets(d.get("wallets")) + links + f"<p class=bm-note>{NOT_ADVICE_HR}</p>" + OWNER_LINK + "</div>")
    return f"{sym} · BNB Chain", body


# ---------- the public site (own English and Croatian text; noindex, never in the sitemap) -------------------------

T = {
    "en": dict(
        list_title="BNB Chain meme coins: prices, market cap and pumps", list_h1="BNB Chain meme coins",
        list_desc="BNB Chain meme coins we follow: price, market cap, 24 h change, volume, liquidity and the pumps we recorded.",
        list_lead="{n} meme coins on BNB Chain, biggest market cap first, with the pumps we recorded for each.",
        cols=("#", "Coin", "Price", "24 h", "Market cap", "Volume 24 h", "Liquidity", "Pumps"),
        fdv_t="FDV is the fully diluted value: the value of every token that will ever exist, not only those in "
              "circulation. We have no market cap for this coin.",
        mc="Market cap", wait="Data is being collected.", wait_list="The BNB Chain list appears here as soon as the first pass is stored.",
        updated="Updated", not_advice="Data, not financial advice. Past results do not guarantee future ones.",
        back="← BNB Chain meme coins", p_sub="BNB Chain", p_title="{name} ({sym}) on BNB Chain: price, market cap and pumps",
        p_desc="{name} ({sym}) on BNB Chain: price, market cap, liquidity, volume and every pump we recorded.",
        cards=("Price", "Market cap", "24 h change", "Volume 24 h", "Liquidity", "Pumps recorded"),
        chart_7="Price, last 7 days", chart_d="Price by day", pumps_h="Pumps", pumps_note="Every jump we recorded, newest first: "
        "when it started, how many times it grew to the peak, and the market cap at the start and at the peak.",
        pcols=("Start", "Size", "Peak", "Market cap at start", "Market cap at peak", "Early buyers", "Sold into the rise"),
        no_pumps="We have not recorded a pump of this coin yet.", buyers_h="Early buyers",
        no_buyers="No pump recorded for this coin yet, so there are no early buyers either.",
        reading="Data is being collected. The buys before the jump are still being read from the chain.",
        bstats=("early buyers (bought before the jump)", "of them sold into the rise", "put in, total", "took out, total",
                "median: bought before the jump"),
        bnote="Sum over every wallet on this coin's pumps whose buys were read. Statistics from public chain data: they do "
              "not say who is behind a wallet or why.", addr="Contract address", copy="Copy", minutes="min",
        unknown="This coin is not on our BNB Chain list yet."),
    "hr": dict(
        list_title="BNB Chain meme coini: cijene, market cap i pumpe", list_h1="BNB Chain meme coini",
        list_desc="BNB Chain meme coini koje pratimo: cijena, market cap, promjena u 24 h, volumen, likvidnost i pumpe koje smo zabilježili.",
        list_lead="{n} meme coina na BNB Chainu, najveći market cap prvi, uz pumpe koje smo zabilježili za svaki.",
        cols=("#", "Coin", "Cijena", "24 h", "Market cap", "Volumen 24 h", "Likvidnost", "Pumpe"),
        fdv_t="FDV je potpuno razrijeđena vrijednost: vrijednost svih tokena koji će ikad postojati, ne samo onih u "
              "optjecaju. Market cap za ovaj coin nemamo.",
        mc="Market cap", wait="Podaci se skupljaju.", wait_list="Popis BNB Chaina pojavi se ovdje čim bude spremljen prvi prolaz.",
        updated="Osvježeno", not_advice="Podaci, ne financijski savjet. Prošli rezultat ne jamči budući.",
        back="← BNB Chain meme coini", p_sub="BNB Chain", p_title="{name} ({sym}) na BNB Chainu: cijena, market cap i pumpe",
        p_desc="{name} ({sym}) na BNB Chainu: cijena, market cap, likvidnost, volumen i svaka pumpa koju smo zabilježili.",
        cards=("Cijena", "Market cap", "Promjena 24 h", "Volumen 24 h", "Likvidnost", "Pumpi zabilježeno"),
        chart_7="Cijena, zadnjih 7 dana", chart_d="Cijena po danima", pumps_h="Pumpe", pumps_note="Svaki skok koji smo "
        "zabilježili, najnoviji prvi: kada je počeo, koliko je puta narastao do vrha i market cap na početku i na vrhu.",
        pcols=("Početak skoka", "Veličina", "Vrh", "Mcap na početku", "Mcap na vrhu", "Rani kupci", "Prodali u rast"),
        no_pumps="Još nismo zabilježili pumpu ovog coina.", buyers_h="Rani kupci",
        no_buyers="Za ovaj coin još nismo zabilježili pumpu, pa nema ni ranih kupaca.",
        reading="Podaci se skupljaju. Kupnje prije skoka još se čitaju s lanca.",
        bstats=("ranih kupaca (kupili prije skoka)", "od njih prodali u rast", "uložili ukupno", "izašli ukupno",
                "medijan: kupili prije skoka"),
        bnote="Zbroj svih novčanika na pumpama ovog coina čije su kupnje pročitane. Statistika iz javnih podataka s lanca: "
              "ne govori tko stoji iza novčanika ni zašto.", addr="Adresa ugovora", copy="Kopiraj", minutes="min",
        unknown="Ovaj coin još nije na našem BNB Chain popisu."),
}


# 8.12. (prijedlog 1): a row is called a meme coin only with evidence; the other tokens we follow are listed apart
OTHER = {"en": ("Other BNB Chain tokens we follow", "They trade, but we have no confirmation that they are meme coins."),
         "hr": ("Ostali BNB Chain tokeni koje pratimo", "Njima se trguje, ali nemamo potvrdu da su meme coini.")}
IZVAN = {"en": "Out of tracking.", "hr": "Izvan praćenja."}


def _razlog(t, lang):
    """The plain reason a token is out of tracking (kvaliteta/vrata's words, never a threshold)."""
    try:
        from kvaliteta import vrata
        return vrata.razlog(t.get("kod"), lang) or ""
    except Exception:  # noqa: BLE001
        return ""


def _usd0(x, lang):
    """ui/public's dollars, with a real zero as "$0" (a dash only when the value is missing; 8.12.)."""
    from ui import public as P
    return "$0" if x is not None and x == 0 else P._usd(x, lang)


STALE = {"en": "The data may be stale: the list has not been updated for more than a day.",
         "hr": "Podaci možda nisu svježi: popis nije osvježen više od jednog dana."}


def _px(x, lang):
    """peak_x is the gain (2.0 = +200 %): the multiple shown is 1 + x (7.12.)."""
    from ui import public as P
    return P._loc(f"{1 + x:.1f}", lang) + "×" if x else "–"


def _mc_pub(r, lang):
    """The market cap, or the FDV labelled as such when no market cap is stored (7.12.)."""
    from ui import public as P
    return P._usd(r.get("mcap"), lang) + (f" <span class=mut{_fdv_title(r, lang)}>FDV</span>" if r.get("mcap_fdv") and r.get("mcap") else "")


def _shell(lang, title, desc, path_en, path_hr, body):
    from ui import public as P
    return P._shell(lang, title, desc, path_en, path_hr, body, noindex=True)


def _cnt(n, lang):
    from ui import public as P
    return P._int(n, lang)


def _pub_rows(rows, t, p, lang):
    from ui import public as P
    trs = []
    for i, r in enumerate(rows, 1):
        href = p["prof"] + esc(r["token"])
        name = esc(r.get("name") or _sym(r))
        lab = f"<span{_fdv_title(r, lang)}>FDV</span>" if r.get("mcap_fdv") else t["mc"]   # 8.12.: never "Market cap $4.7M FDV"
        trs.append(f"<tr><td class=mut>{i}</td><td><a href=\"{href}\" rel=nofollow><span translate=no>{name}</span></a> "
                   f"<span class=mut translate=no>{esc(_sym(r))}</span><div class='m mut'>{lab} {P._usd(r.get('mcap'), lang)}</div></td>"
                   f"<td class=n>{price_pub(r.get('price'), lang)}</td><td class=n>{P._chg(r.get('chg24'), lang)}</td>"
                   f"<td class='n x'>{_mc_pub(r, lang)}</td><td class='n x'>{_usd0(r.get('vol24'), lang)}</td>"
                   f"<td class='n x'>{_usd0(r.get('liq'), lang)}</td><td class=n>{_cnt(r.get('pumps') or 0, lang)}</td></tr>")
    head = "".join(f"<th class='{'n' if j > 1 else ''}{' x' if 3 < j < 7 else ''}'>{x}</th>" for j, x in enumerate(t["cols"]))
    return f"<div class=tw><table class=coins><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>"


def public_list(lang, now=None):
    """/bnb-chain-meme-coins, /hr/bnb-chain-meme-coini: always a page (the empty one says the data is coming).
    8.12.: the rows the quality gate lets through; the meme coins (with evidence) first, the other tokens we follow
    in their own table; "Updated" is the time of the oldest row's values."""
    t, p = T[lang], PUB[lang]
    store, pogled = _data()
    rows = pogled.token_list(LIST_N, now=now) if store.ro() is not None else []
    mem, oth = [r for r in rows if r.get("meme")], [r for r in rows if not r.get("meme")]
    seen = pogled.as_of(rows)
    table = ((_pub_rows(mem, t, p, lang) if mem else "")
             + (f"<h2 class=s>{OTHER[lang][0]}</h2><p class=mut>{OTHER[lang][1]}</p>{_pub_rows(oth, t, p, lang)}" if oth else "")
             + (f"<p class=mut style='font-size:13px'>{t['updated']} {_utc(seen, lang)}</p>" if seen else "")
             + (f"<p class=mut style='font-size:13px'>{STALE[lang]}</p>" if pogled.stale(rows, now) else "")
             if rows else f"<p class=mut>{t['wait']} {t['wait_list']}</p>")
    body = (f"<section class=ph1><div class=eyebrow>MemeSonar</div><h1>{t['list_h1']}</h1>{public_switch(lang, 'bnb')}"
            f"<p class=lead>{t['list_lead'].format(n=len(mem)) if rows else t['wait']}</p></section>{table}"
            f"<p class=mut style='font-size:13px;margin-top:14px'>{t['not_advice']}</p>")
    return _shell(lang, t["list_title"], t["list_desc"], PUB["en"]["list"], PUB["hr"]["list"], body)


def public_token(addr, lang, now=None):
    """/bnb-chain/coin/<0x…> (and /hr/…): one BNB coin, or None (a 404) when the address is not an address."""
    from ui import public as P
    if not ADDR.fullmatch(addr or ""):
        return None
    addr = addr.lower()
    t, p = T[lang], PUB[lang]
    store, pogled = _data()
    d = pogled.token(addr, now=now) if store.ro() is not None else None
    pen, phr = PUB["en"]["prof"] + addr, PUB["hr"]["prof"] + addr
    crumb = f"<div class=crumb><a href={p['list']} rel=nofollow>{t['back']}</a></div>"
    if not d:
        body = (f"<section class=ph1>{crumb}<h1>BNB Chain</h1>"
                f"<p class=lead>{t['wait']} {t['unknown']}</p></section>"
                f"<p class=mut style='font-size:13px'>{t['not_advice']}</p>")
        return _shell(lang, "BNB Chain", t["wait"], pen, phr, body)
    k, pumps, bu = d["token"], d["pumps"], d["buyers"]
    sym, name = esc(_sym(k)), esc(k.get("name") or _sym(k))
    c24 = k.get("chg24")
    chg = (f"<b class={'pos' if c24 > 0 else 'neg' if c24 < 0 else 'mut'}>{P._loc(f'{c24:+.1f}', lang)}%</b>"
           if c24 is not None else "<b>–</b>")
    vals = (price_pub(k.get("price"), lang), _mc_pub(k, lang), chg, _usd0(k.get("vol24"), lang),
            _usd0(k.get("liq"), lang), _cnt(k.get("pumps") or 0, lang))
    labs = list(t["cards"])
    if k.get("mcap_fdv") and k.get("mcap"):   # 8.12.: the FDV card is not called "Market cap"; its label says what FDV is
        labs[1] = f"<span{_fdv_title(k, lang)}>FDV</span>"
        vals = vals[:1] + (P._usd(k.get("mcap"), lang),) + vals[2:]
    cards = "".join(f"<div class=card>{v if v.startswith('<b') else f'<b>{v}</b>'}<span>{lab}</span></div>"
                    for v, lab in zip(vals, labs))
    charts = ""
    for title, pts in ((t["chart_7"], d["candles_1h"]), (t["chart_d"], d["candles_1d"])):
        svg = _chart(pts, sym, title)
        if svg:
            charts += (f"<div class=card style='padding:18px'><b style='font-size:16px'>{title}</b>{svg}<div class=rng>"
                       f"<span>{price_pub(pts[0][1], lang)}</span><span>{price_pub(pts[-1][1], lang)}</span></div></div>")
    charts = f"<div class=charts>{charts}</div>" if charts else f"<p class=mut>{t['wait']}</p>"
    tiers = TIER_EN if lang == "en" else TIER_HR
    prow = "".join(
        f"<tr><td class=mut>{_utc(x.get('t0'), lang)}</td><td>{esc(tiers.get(x.get('tier'), '–'))}</td>"
        f"<td class=n>{_px(x.get('peak_x'), lang)}</td>"
        f"<td class=n>{P._usd(x.get('mcap0'), lang)}</td><td class=n>{P._usd(x.get('peak_mc'), lang)}</td>"
        f"<td class=n>{_cnt(x.get('early'), lang)}</td><td class=n>{_cnt(x.get('sold'), lang)}</td></tr>" for x in pumps)
    ph = "".join(f"<th{' class=n' if j > 1 else ''}>{c}</th>" for j, c in enumerate(t["pcols"]))
    ptab = (f"<div class=tw><table><thead><tr>{ph}</tr></thead><tbody>{prow}</tbody></table></div>" if prow
            else f"<p class=mut>{t['no_pumps']}</p>")
    if not pumps:
        buyers = f"<p class=mut>{t['no_buyers']}</p>"
    elif not bu.get("events_read"):
        buyers = f"<p class=mut>{t['reading']}</p>"
    else:
        ml = bu.get("med_lead_min")
        lead = f"{P._loc(f'{ml:.0f}', lang)} {t['minutes']}" if ml is not None else "–"
        bv = (_cnt(bu.get("early"), lang), _cnt(bu.get("sold"), lang), P._usd(bu.get("usd_in"), lang),
              P._usd(bu.get("usd_out"), lang), lead)
        buyers = ("<div class=cards>" + "".join(f"<div class=card><b>{v}</b><span>{lab}</span></div>"
                                                for v, lab in zip(bv, t["bstats"])) + f"</div><p class=mut>{t['bnote']}</p>")
    tok = esc(k["token"])
    addr_html = (f"<div class=card style='margin:18px 0'><span class=mut style='font-size:13px'>{t['addr']}</span>"
                 f"<div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px'><code style='font-size:13px;"
                 f"word-break:break-all' translate=no>{tok}</code><button class='btn g sm' type=button onclick=\"navigator.clipboard&&"
                 f"navigator.clipboard.writeText('{tok}');this.textContent='✓'\">{t['copy']}</button></div>"
                 f"<div style='margin-top:8px;font-size:14px'><a href=\"https://dexscreener.com/bsc/{tok}\" target=_blank "
                 f"rel=\"nofollow noopener\">DexScreener ↗</a> · <a href=\"https://bscscan.com/token/{tok}\" target=_blank "
                 f"rel=\"nofollow noopener\">BscScan ↗</a></div></div>")
    seen = k.get("state_ts") or k.get("seen_ts")
    out = (f"<p class=lead><b>{IZVAN[lang]}</b> {esc(_razlog(k, lang))}</p>" if k.get("prati") is False else "")
    body = (f"<section class=ph1>{crumb}<h1><span translate=no>{name}</span> <span class=mut style='font-weight:500;font-size:.5em'>"
            f"<span translate=no>{sym}</span> · {t['p_sub']}</span></h1>{out}</section>"
            f"<div class=cards>{cards}</div>"
            + (f"<p class=mut style='font-size:13px;margin-top:-16px'>{t['updated']} {_utc(seen, lang)}</p>" if seen else "")
            + f"{charts}<h2 class=s>{t['pumps_h']}</h2><p class=mut>{t['pumps_note']}</p>{ptab}"
            f"<h2 class=s>{t['buyers_h']}</h2>{buyers}{addr_html}<p class=mut style='font-size:13px'>{t['not_advice']}</p>")
    title = t["p_title"].format(name=k.get("name") or _sym(k), sym=_sym(k))
    desc = t["p_desc"].format(name=k.get("name") or _sym(k), sym=_sym(k))
    return _shell(lang, title, desc, pen, phr, body)


def public_route(path):
    """fn() for a public BNB path, else None (ui/public.route)."""
    if path in (PUB["en"]["list"], PUB["hr"]["list"]):
        lang = "en" if path == PUB["en"]["list"] else "hr"
        return lambda: public_list(lang)
    m = re.fullmatch(r"(/hr)?/bnb-chain/coin/([^/]+)", path or "")
    if m:
        lang, addr = ("hr" if m.group(1) else "en"), m.group(2)
        return lambda: public_token(addr, lang)
    return None
