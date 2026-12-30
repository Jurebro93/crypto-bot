"""The views of /trziste inside the app (25.12.2026., vlasnik: "vidjeti makro situaciju, velike tokene, top 30 ... da u svakom
trenutku mogu doći do najvažnijih informacija"): what the page "Sada" adds to the state card, the 30 largest coins and Makro.

They draw the blocks of the public macro page (ui/makrosit.py and its parts) from the same stored rows; nothing is fetched or
measured here and the public page does not change (ui/makrosit.bez_izvora cuts the source lines for the app). Every view reads only its own data: Top 30 one stored row, Makro the
stored readings (makrosit/tumac.load). Makro is a list: a name and ONE sentence that answers it, always made from the data of
the block under it, which stays closed until it is tapped. Both languages are built, run_ui sends a reader his own.
"""
import re
import time

from ui.html import esc
from ui.makro_likv import nb

H2 = re.compile(r"(?s)<h2\b[^>]*>.*?</h2>")

T = {
    "hr": dict(
        date="Sljedeći važan datum", date_a="Vijesti i datumi", why="Zašto se tržište kreće",
        why_t="Znakovi na grafu, kupci i prodavači, posuđeni novac.", why_a="Makro",
        top_0="Popis 30 najvećih valuta još se skuplja. U međuvremenu pogledaj tokene koje pratimo.",
        top_a="Top 20 meme coina koje pratimo",
        now="Tržište sada:", tap="Dodirni redak za brojke i objašnjenje.", none="Podaci se još skupljaju.",
        more="Objašnjenja i pitanja",
        rows=dict(znakovi="Znakovi na grafu", gura="Kupci i prodavači", likv="Gdje bi propale posuđene oklade",
                  lev="Posuđeni novac (leverage)", kitovi="Veliki igrači (kitovi)", flow="Ulazi li novac", mood="Raspoloženje",
                  tradfi="Dolar i burze", odb="Kad se cijena odbila nakon pada", kor="Što se s čim poklapa"),
        books={"buy": "Na svim burzama koje pratimo sada je više naloga za kupnju Solane nego za prodaju.",
               "sell": "Na svim burzama koje pratimo sada je više naloga za prodaju Solane nego za kupnju.",
               "even": "Ni kupci ni prodavači Solane sada nemaju jasnu prednost na svim burzama."}),
    "en": dict(
        date="Next big date", date_a="News and dates", why="Why the market moves",
        why_t="Signs on the chart, buyers and sellers, borrowed money.", why_a="Macro",
        top_0="The list of the 30 largest coins is still being collected. Meanwhile, see the tokens we track.",
        top_a="The top 20 memecoins we follow",
        now="The market now:", tap="Tap a row for the numbers and an explanation.", none="Data is still being collected.",
        more="Explanations and questions",
        rows=dict(znakovi="Signs on the chart", gura="Buyers and sellers", likv="Where bets with borrowed money would fail",
                  lev="Borrowed money (leverage)", kitovi="Big players (whales)", flow="Is money coming in", mood="Mood",
                  tradfi="The dollar and stock markets", odb="When the price bounced after a fall", kor="What moves together"),
        books={"buy": "On all the exchanges we follow there are more orders to buy Solana than to sell it right now.",
               "sell": "On all the exchanges we follow there are more orders to sell Solana than to buy it right now.",
               "even": "Neither buyers nor sellers of Solana clearly lead on all the exchanges right now."}),
}
MAKRO = "/trziste?v=makro"

CSS = """
.sd-r{display:block;padding:12px 0;border-top:1px solid var(--line);text-decoration:none;color:var(--fg);font-size:15.5px;line-height:1.45}
.sd-r b{display:block;font-size:14px;color:var(--mut);font-weight:600}.sd-r i{font-style:normal;color:var(--acc);white-space:nowrap}
.sd-r:hover i{text-decoration:underline}.sd-r:last-of-type{border-bottom:1px solid var(--line);margin-bottom:20px}
.ms .bm.sd-s{margin:0 0 14px;padding:0;border:0;background:none}.ms .sd-s .bm-q{margin:0}
.ms .mk-u{font-size:16px;line-height:1.5;color:var(--mut);margin:0 0 14px}.mk-u b{color:var(--fg)}
.ms .mk-z{border:0;border-top:1px solid var(--line);border-radius:0;background:none;padding:0;margin:0;scroll-margin-top:125px}
.ms .mk-z:last-of-type{border-bottom:1px solid var(--line)}
.ms .mk-z>summary{list-style:none;cursor:pointer;display:grid;grid-template-columns:minmax(0,1fr) 14px;gap:2px 12px;align-items:center;
 min-height:56px;padding:11px 0;color:var(--fg);font-weight:400}.mk-z>summary::-webkit-details-marker{display:none}
.mk-z>summary b{font-size:16px;font-weight:600}.mk-z>summary small{grid-column:1;font-size:14.5px;line-height:1.4;color:var(--mut)}
.ms .mk-z>summary:after{content:"";grid-column:2;grid-row:1;width:8px;height:8px;border:solid var(--mut);border-width:0 2px 2px 0;transform:rotate(45deg)}
.ms .mk-z[open]>summary:after{transform:rotate(225deg)}.ms div.mk-z{padding:11px 0;min-height:56px;box-sizing:border-box}
.ms div.mk-z b,.ms div.mk-z small{display:block}.ms div.mk-z b{font-size:16px;font-weight:600}.ms div.mk-z small{font-size:14.5px;color:var(--mut)}
.ms summary.t3r{color:var(--fg)}.mk-b{padding:2px 0 14px}.mk-b .ms-g{margin:0}.ms .mk-b .gp{margin:0 0 12px}.ms .sd-a{margin:16px 0 0;font-size:15px}.sd-a a{color:var(--acc);font-weight:600}
"""
# a link to a part of the page (a notification's #kitovi) opens every closed box around it, at load and while the page is open
JS = ('(function(){function o(){var h;try{h=decodeURIComponent(location.hash.slice(1))}catch(x){return}var e=h&&document.getElementById(h);'
      'if(!e)return;for(var d=e.closest("details");d;d=d.parentElement&&d.parentElement.closest("details"))d.open=true;e.scrollIntoView()}'
      'addEventListener("hashchange",o);'
      'if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",o);else o()})()')


def _safe(name, fn, empty=""):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - a part never takes the page down
        print(f"trziste: {name}: {type(e).__name__}: {e}"[:200], flush=True)
        return empty


def _row(href, head, text, link):
    return f'<a class=sd-r href="{href}"><b>{esc(head)}</b>{esc(text)} <i>{esc(link)} →</i></a>'


def sada(now=None):
    """{lang: (HTML between the state card and the chart, "")} for ui/makrosit.app_block: what carried Bitcoin's last move,
    the next big date and the way to Makro."""
    from makrosit import btcminuta as B
    from ui import btcminuta, vijestistr, xpisestr
    now, d = now or time.time(), _safe("spot ili leverage", lambda: B.load(mjesto="app"), None)
    out = {}
    for lang in ("hr", "en"):
        t = T[lang]
        spot = _safe("spot ili leverage", lambda: btcminuta.spot_html(lang, d, now))
        date = _safe("sljedeći datum", lambda: vijestistr.next_line(lang, now))
        pise = _safe("što pišu na X-u", lambda: xpisestr.sada(lang))
        out[lang] = ((f"<section class='bm sd-s'>{spot}</section>" if spot else "")
                     + (_row("/trziste?v=vijesti", t["date"], date, t["date_a"]) if date else "")
                     + (_row(MAKRO + "#g-cije", xpisestr.T[lang]["naslov"], pise, t["why_a"]) if pise else "")
                     + _row(MAKRO, t["why"], t["why_t"], t["why_a"]), "")
    return out


def css_sada():
    from ui import btcminuta
    return f"<style>{btcminuta.CSS}{CSS}</style>"


# ---------- the 30 largest coins ---------------------------------------------------------------------------------------

def _top30_stanje(now):
    from makrosit import collect, top30cg

    def read():
        con = collect.ro()
        try:
            return top30cg.za_mjesto(con, now, "app") if con else None
        finally:
            if con:
                con.close()
    return _safe("30 najvećih", read, None)


def top30(now=None):
    """The table alone: one stored row (makrosit/top30.stored), never the whole macro reading."""
    from ui import makro_top30, makrosit, prihodistr
    M = {"now": int(now or time.time()), "mjesto": "app"}
    M["top30"] = _top30_stanje(M["now"])
    dod = _safe("prihodi", lambda: prihodistr.top30_dodatak(M["now"]), {})      # 27.12.: income, only in the app
    from ui import projektistr
    proj = _safe("projekti", projektistr.top30_veze, {})                       # 27.12.: the page of the project, only in the app
    out = {}
    for lang in ("hr", "en"):
        t = T[lang]
        block = _safe("30 najvećih", lambda: H2.sub("", makro_top30.html(lang, M, dodatak={k: v[lang] for k, v in dod.items()},
                                                                          projekti={k: v[lang] for k, v in proj.items()}), count=1))
        out[lang] = ((block or f"<p>{esc(t['top_0'])}</p>")
                     + f'<p class=sd-a><a href="/tokens?t=najveci">{esc(t["top_a"])} →</a></p>')
    return makrosit.app_frame(out) + f"<style>{CSS}{prihodistr.CSS}</style><script>{JS}</script>"


# ---------- projects with income ---------------------------------------------------------------------------------------

def prihodi(now=None):
    """27.12. (vlasnik: "tablicu po prihodu"): the table of ui/prihodistr with the styles of the 30 largest coins."""
    from ui import makro_top30, makrosit, prihodistr
    now = now or time.time()
    st = _top30_stanje(int(now)) or {}
    out = prihodistr.pogled(now, u_top30=[c.get("id") for c in st.get("coins") or [] if "none" not in c])
    return makrosit.app_frame(out) + f"<style>{makro_top30.CSS}{CSS}{prihodistr.CSS}</style><script>{prihodistr.JS};{JS}</script>"


# ---------- Makro: a name, its answer, the block ------------------------------------------------------------------------

def _sentences(text):
    return re.split(r"(?<=\.) (?=[A-ZČĆĐŠŽ])", (text or "").strip())      # "2,5 mil. $" is no end of a sentence


def _last(text):
    """The last sentence of a block's conclusion: the answer without how it was checked."""
    return _sentences(text)[-1]


def _cards(lang, M, cs, keys, intro=""):
    """(the first card's first sentence, the cards), "" without any of them."""
    from ui import makrosit as U
    here = [cs[k] for k in keys if k in cs]
    if not here:
        return "", ""
    cg = U.cg_cards(M, cs)
    return _sentences(here[0]["line"])[0], ((f"<p class=gp>{esc(intro)}</p>" if intro else "") + "<div class='ms-g one'>"
                                       + "".join(U.card_html(c, lang, c["key"] in cg) for c in here) + "</div>")


def _znakovi(lang, M, cs):
    from ui import makro_signali as S
    return _last(S.said(lang, M)[0]), S.card_html(lang, M)


def _gura(lang, M, cs):
    from ui import makro_signali as S, makro_tok
    side = S.tilt((M.get("knjige") or {}).get("ex") or {})
    tok = makro_tok.said(lang, M.get("tok"))
    if M.get("knjiga"):                                      # 28.12. (makrosit/hlknjiga.py)
        return tok or S.knjiga_txt(lang, M["knjiga"]) or S.top_line(lang, M), S.flow_html(lang, M)
    return tok or T[lang]["books"].get(side) or S.top_line(lang, M), S.flow_html(lang, M)


def _likv(lang, M, cs):
    """Each under its own heading: what was measured of the bets that failed (silom/), the two charts of what accounts on X write of the whole market, between them (above them on
    a wide screen) how many accounts write whose bets failed, and what we read ourselves of the largest bets of one exchange. No sentence speaks of two of them. The row's line
    comes from today's data first: the charts, else the ladder, else what is older; it never names the largest day of the posts over our own count, whose days are others.
    Where the open bets would fail is one question and gets one answer, the one of today (29.12.): while silom/'s picture is old, the ladder stands in its place beside the first
    card; a fresh one, of all accounts, answers for Bitcoin, and the ladder keeps the other coins at the bottom, where it stands without silom/ too."""
    from ui import likvidacije as L, makro_hrpe as R, silomstr as F, xpisestr as X
    ljestvica = lambda M: _safe("najveće oklade", lambda: R.html(lang, M, "g-hrpe", u_retku=True, uvod=False), "")   # noqa: E731
    v, dolje = L.podaci_za(M), ljestvica(M)
    red, karte = _safe("oklade na silu", lambda: F.redak(lang, F.podaci_za(M), danas=dolje), ("", ""))
    if red and dolje:                                      # it has a line only while its picture is about today
        M = {**M, "hrpe": {**M["hrpe"], "coini": {c: x for c, x in M["hrpe"]["coini"].items() if c != "BTC"}}}
        dolje = ljestvica(M)
    elif dolje in karte:
        dolje = ""
    coin, x = R.prvi(M)
    pise, blok = _safe("što pišu na X-u", lambda: (X.redak(lang)[0], X.blok(lang, iznos=False, fondovi=False, naslov=True)), ("", ""))
    nase = "<h3 class=zns-h>" in karte                     # our own count of the days stands there (it waits for a price)
    objave, lj, ima = L.red(lang, v, najveci=not nase), R.zakljucak(lang, coin, x) if x else "", L.kaze(v)
    red = red or (objave if ima and not v["staro"] else "") or lj or (objave if ima else "") or pise or objave
    grafovi = L.html(lang, v, cije=blok, nase=nase)        # begins with what a failed bet is
    if not grafovi and (blok or dolje):
        grafovi = f"<p class=gp>{esc(L.TX[lang]['sto_je'])}</p>{blok}"
    return red, karte + grafovi + dolje


def _odb(lang, M, cs):
    from ui import makro_odb as O
    hits, none = O.said(lang, M)
    return hits[0] if hits else _last(none), O.odb_html(lang, M)


def _kor(lang, M, cs):
    from makrosit import dodaci
    from ui import makrosit as U
    v = dodaci.korel_view(M, lang) or {}
    return next(iter(v.get("concl") or v.get("notes") or []), ""), U.korel_html(lang, M)


def _group(g):
    def fn(lang, M, cs):
        from makrosit.tumac import GROUPS
        from ui import makrosit as U
        intro = next((i for k, _h, i in U.GROUPS if k == g), None)
        return _cards(lang, M, cs, [k for k in dict(GROUPS)[g] if k not in U.KEEP], U.T[lang][intro] if intro else "")
    return fn


def _flow(lang, M, cs):
    """"Is money coming in": what accounts on X write about the US Bitcoin funds answers first, when two of them wrote the same; the row's line says whose words they are."""
    from ui import xpisestr
    line, block = _group("flow")(lang, M, cs)
    prva, fond = _safe("fondovi", lambda: (xpisestr.fond_red(lang), xpisestr.fond_blok(lang)), ("", ""))
    return prva or line, fond + block


# (row, its anchor: the one the public page gives the same block, how it is made)
REDOVI = (("znakovi", "g-znak", _znakovi), ("gura", "g-gura", _gura), ("likv", "g-likv", _likv), ("lev", "g-lev", _group("lev")),
          ("kitovi", "kitovi", lambda lang, M, cs: _cards(lang, M, cs, ("kitovi",))), ("flow", "g-flow", _flow),
          ("mood", "g-mood", _group("mood")), ("tradfi", "g-tradfi", _group("tradfi")), ("odb", "g-odb", _odb), ("kor", "g-kor", _kor))


def _redak(lang, key, anchor, fn, M, cs):
    t = T[lang]
    line, block = _safe(f"makro {key}", lambda: fn(lang, M, cs), ("", ""))
    name = f"<b>{esc(t['rows'][key])}</b>"
    if not block:
        return f"<div class=mk-z id={anchor}>{name}<small>{esc(t['none'])}</small></div>"
    # the row is the block's heading and carries its anchor
    block = re.sub(rf" id={re.escape(anchor)}(?=[ >])", "", H2.sub("", block, count=1), count=1)
    return (f"<details class=mk-z id={anchor}><summary>{name}" + (f"<small>{esc(nb(line))}</small>" if line else "")
            + f"</summary><div class=mk-b>{block}</div></details>")


def makro(data=None):
    """data: as for ui/makrosit.page (tests pass their own)."""
    from makrosit import tumac
    from ui import makrosit as U, silomstr
    d = _safe("makro", lambda: tumac.load(mjesto="app"), {}) if data is None else data
    M, out = d.get("M") or {}, {}
    for lang in ("hr", "en"):
        t, (cs, sm) = T[lang], d.get(lang) or ({}, None)
        redovi = "".join(_redak(lang, k, a, fn, M, cs) for k, a, fn in REDOVI)
        out[lang] = ("<p class=mk-u>" + (f"{esc(t['now'])} <b>{esc(sm['label'])}</b>. " if sm else "") + f"{esc(t['tap'])}</p>" + redovi
                     # the explanations and the questions stay on the public page on purpose
                     + f"<p class=sd-a><a href={U.PAGE[lang]}#g-edu>{esc(t['more'])} →</a></p>" 
                     + (_safe("potpis", lambda: silomstr.potpis(lang, silomstr.podaci_za(M))) if "<section class=zns>" in redovi else ""))     # the credit goes with the cards
    from ui import xpisestr
    return U.app_frame(out) + f"<style>{CSS}{xpisestr.CSS}</style><script>{JS}</script>"
