"""Public page "Macro situation" (4.12.2026., vlasnik: "funding rate i ostali makro podaci s interpretacijom; najbitnija
je interpretacija, jer većina korisnika koji vide heat map ili funding rate ne zna što to znači").

  /macro-situation      /hr/makro-situacija

Built ONLY from stored rows (makrosit/collect.py via makrosit/tumac.load, cached 5 min; ui/public caches the HTML on
top): a page view never calls an API. A source that is missing or late (older than 2x its refresh) is named as such and
its card is not drawn; numbers are never invented.

Never shown (CLAUDE.md 27.11.): our cut-offs, weights or formulas (the sentences compare a value with its own history),
API keys, env names, internal services, wallets, costs.

Indexing (owner's rule: every indexing change is described to him before a deploy): one switch, env MAKRO_INDEX.
  off (default)  meta robots noindex,follow + X-Robots-Tag "noindex, follow" (run_ui), not in the sitemap, no Allow line
                 in robots.txt (the existing "Disallow: /" covers the path)
  MAKRO_INDEX=1  indexable: both paths get their Allow lines in robots.txt and are added to the sitemap next to the
                 core (ui/public.sitemap; ui/seoindex is left unchanged, its own tests guard it)
Linked from the site menu (Meme coins group, ui/sitenav plugin) and from the market pages' "More market data" chips.
"""
import json
import os
import re
import time

from ui.html import esc

PAGE = {"en": "/macro-situation", "hr": "/hr/makro-situacija"}
LINKS = {"en": (("/meme-coin-season-index", "Meme coin season index"), ("/solana-meme-coins", "Top Solana meme coins"),
                ("/rug-check", "Rug checks"), ("/solana-market", "Solana market data"), ("/pricing", "Pricing")),
         "hr": (("/hr/indeks-sezone-meme-coina", "Indeks sezone meme coina"),
                ("/hr/solana-meme-coini", "Top Solana meme coini"), ("/hr/provjera", "Provjera ruga"),
                ("/hr/solana-trziste", "Podaci o Solana tržištu"), ("/hr/cijene", "Cijene"))}
SRC_NAME = {"en": {"okx": "OKX (funding, open interest, long/short)", "okx_liq": "liquidations (OKX)",
                   "hyperliquid": "meme coin futures (Hyperliquid)", "coinbase": "Coinbase premium",
                   "cg_global": "Bitcoin dominance (CoinGecko)", "okx_fhist": "funding history (OKX)",
                   "fred": "US markets (FRED)", "stable": "stablecoins (DefiLlama)", "deribit": "options (Deribit)",
                   "binance": "Binance", "bybit": "Bybit", "fng": "Fear & Greed (alternative.me)"},
            "hr": {"okx": "OKX (funding, open interest, long/short)", "okx_liq": "likvidacije (OKX)",
                   "hyperliquid": "futuresi meme coina (Hyperliquid)", "coinbase": "Coinbase premija",
                   "cg_global": "dominacija Bitcoina (CoinGecko)", "okx_fhist": "povijest fundinga (OKX)",
                   "fred": "američka tržišta (FRED)", "stable": "stablecoini (DefiLlama)",
                   "deribit": "opcije (Deribit)", "binance": "Binance", "bybit": "Bybit",
                   "fng": "strah i pohlepa (alternative.me)"}}

T = {
    "en": dict(
        title="Macro situation today: funding, leverage, dollar, explained | MemeSonar",
        desc="Funding rates, open interest, liquidations, Coinbase premium, volatility, stablecoins, Fear & Greed and "
             "the dollar, each explained in plain words: what it is, what it says now, what it means for meme coins.",
        crumb="Market", h1="Macro situation", lead="The big numbers behind crypto prices, explained in plain words: "
        "what each one is, what it says today and what it means for meme coins and for you.",
        upd="Updated {t} UTC", nfa="Not financial advice.", today="Today in one paragraph", state="Overall state",
        why="Why", late="Not shown right now because the data is late or unavailable: {s}. We show nothing rather "
        "than old numbers as if they were current.",
        what="What it is", now="What it says now", means="What it means for meme coins and for you",
        spark="last {d} days", nodata="The macro data is being collected. The first readings appear here within an "
        "hour.", ex="Exchange", per8="Funding per 8 hours. Hyperliquid pays every hour; its rate is shown for 8 hours "
        "so the exchanges compare.", legend="Colours", faq="Frequently asked questions", more="More market data",
        g_lev="Leverage: how much is bet with borrowed money", g_flow="Money flows", g_mood="Mood and volatility",
        g_tradfi="Traditional markets",
        tradfi_p="Why they matter: crypto is a risky asset. When the dollar and US bond yields rise, safe places pay "
                 "more and money leaves risky bets; when they fall, money goes looking for risk again. Stocks and "
                 "crypto also tend to fall together when big investors get scared.",
        lev_p="Futures let traders bet with borrowed money. The more of it there is, the bigger the forced selling "
              "(or buying) when the price moves against them.",
        src="Sources: Binance, Bybit, OKX, Hyperliquid, Deribit, Coinbase, DefiLlama, CoinGecko, alternative.me and "
            "FRED (Federal Reserve Bank of St. Louis). Derivatives are read every hour, US markets, stablecoins and "
            "options once a day.",
        oi_chg="OI 24 h"),
    "hr": dict(
        title="Makro situacija danas: funding, poluga, dolar, objašnjeno | MemeSonar",
        desc="Funding rate, open interest, likvidacije, Coinbase premija, volatilnost, stablecoini, strah i pohlepa i "
             "dolar, svaki objašnjen jednostavnim riječima: što je, što sada govori, što znači za meme coine.",
        crumb="Tržište", h1="Makro situacija", lead="Veliki brojevi iza kripto cijena, objašnjeni jednostavnim "
        "riječima: što je svaki od njih, što govori danas i što znači za meme coine i za tebe.",
        upd="Osvježeno {t} UTC", nfa="Nije financijski savjet.", today="Danas u jednom odlomku",
        state="Ukupno stanje", why="Zašto", late="Trenutačno se ne prikazuje jer podaci kasne ili nisu dostupni: {s}. "
        "Radije ne pokazujemo ništa nego stare brojke kao da su aktualne.",
        what="Što je to", now="Što sada govori", means="Što to znači za meme coine i za tebe",
        spark="zadnjih {d} dana", nodata="Makro podaci se upravo prikupljaju. Prva očitanja pojavit će se ovdje u "
        "roku od sat vremena.", ex="Burza", per8="Funding po 8 sati. Hyperliquid plaća svaki sat; njegova stopa je "
        "prikazana za 8 sati da se burze mogu usporediti.", legend="Boje", faq="Česta pitanja",
        more="Još podataka o tržištu",
        g_lev="Poluga: koliko se kladi posuđenim novcem", g_flow="Tokovi novca", g_mood="Raspoloženje i volatilnost",
        g_tradfi="Tradicionalna tržišta",
        tradfi_p="Zašto su važna: kripto je rizična imovina. Kad dolar i prinosi američkih obveznica rastu, sigurna "
                 "mjesta plaćaju više i novac izlazi iz rizičnih oklada; kad padaju, novac opet traži rizik. Dionice "
                 "i kripto također često padaju zajedno kad se veliki ulagači uplaše.",
        lev_p="Futuresi traderima omogućuju klađenje posuđenim novcem. Što ga je više, to je veća prisilna prodaja "
              "(ili kupnja) kad se cijena okrene protiv njih.",
        src="Izvori: Binance, Bybit, OKX, Hyperliquid, Deribit, Coinbase, DefiLlama, CoinGecko, alternative.me i FRED "
            "(Federal Reserve Bank of St. Louis). Derivati se čitaju svaki sat, američka tržišta, stablecoini i opcije "
            "jednom dnevno.",
        oi_chg="OI 24 h"),
}

FAQ = {
    "en": [
        ("What is a funding rate?", "Perpetual futures have no expiry date, so exchanges keep their price close to the "
         "real coin with a small payment between traders every few hours. When more traders bet on a rise, those "
         "longs pay the shorts (positive funding); when more bet on a fall, the shorts pay the longs (negative "
         "funding). A high funding rate means the bet on a rise is crowded and expensive to hold."),
        ("What does open interest mean?", "Open interest is the total value of futures positions that are still open. "
         "Rising open interest means new money is being bet, mostly with borrowed money; falling open interest means "
         "positions are being closed or force-closed."),
        ("What is a liquidation?", "When a trader borrows to bet and the price moves against them, their own money "
         "runs out and the exchange closes the bet by force. Many liquidations at once push the price further in the "
         "same direction, which is why sudden crashes and squeezes happen."),
        ("What is the long/short ratio?", "It counts trader accounts: how many bet on a rise for each one that bets on "
         "a fall. It shows what the crowd of smaller traders thinks; at extremes the crowd is often on the wrong side."),
        ("What is the Coinbase premium?", "The gap between Bitcoin's price on Coinbase, popular with US investors and "
         "funds, and on Binance, used worldwide. A positive gap means US buyers are paying up; a negative one means "
         "the US is selling."),
        ("What is implied volatility (DVOL)?", "It is how big a price move options traders expect over the next "
         "month, read from option prices on Deribit. High values mean fear of big swings; very low values mean a "
         "calm that often ends suddenly."),
        ("Why does the dollar matter for crypto?", "Crypto is priced in dollars and is a risky asset. A stronger "
         "dollar and higher US yields make safe assets more attractive and money more expensive, so investors take "
         "less risk. A weaker dollar and falling yields usually do the opposite."),
        ("Why do stablecoins matter?", "Stablecoins are crypto dollars. When their supply grows, new money is sitting "
         "on-chain ready to buy; when it shrinks, money is leaving crypto."),
        ("Is this a buy or sell signal?", "No. It is a description of the market's state with the most likely "
         "consequences in plain words. Markets can stay overheated or fearful longer than expected. Not financial "
         "advice."),
    ],
    "hr": [
        ("Što je funding rate?", "Trajni futuresi (perpetuals) nemaju datum isteka, pa burze drže njihovu cijenu blizu "
         "prave cijene coina malom uplatom između tradera svakih nekoliko sati. Kad se više tradera kladi na rast, "
         "longovi plaćaju shortovima (pozitivan funding); kad se više kladi na pad, shortovi plaćaju longovima "
         "(negativan funding). Visok funding znači da je oklada na rast prenapučena i skupa za držanje."),
        ("Što znači open interest?", "Open interest je ukupna vrijednost futures pozicija koje su još otvorene. Rast "
         "znači da se ulaže novi novac, uglavnom posuđeni; pad znači da se pozicije zatvaraju ili prisilno zatvaraju."),
        ("Što je likvidacija?", "Kad trader posudi novac za okladu, a cijena krene protiv njega, ponestane mu vlastitog "
         "novca i burza prisilno zatvori okladu. Mnogo likvidacija odjednom gura cijenu još dalje u istom smjeru, "
         "zato se događaju nagli padovi i skokovi."),
        ("Što je omjer long/short?", "Broji račune tradera: koliko ih se kladi na rast na svaki koji se kladi na pad. "
         "Pokazuje što misli gomila manjih tradera; u krajnostima je gomila često na krivoj strani."),
        ("Što je Coinbase premija?", "Razlika između cijene Bitcoina na Coinbaseu, popularnom među američkim ulagačima "
         "i fondovima, i na Binanceu, koji se koristi u cijelom svijetu. Pozitivna razlika znači da američki kupci "
         "plaćaju više; negativna da Amerika prodaje."),
        ("Što je implicirana volatilnost (DVOL)?", "To je koliki pomak cijene u idućih mjesec dana očekuju traderi "
         "opcijama, iščitan iz cijena opcija na Deribitu. Visoke vrijednosti znače strah od velikih oscilacija; vrlo "
         "niske znače mir koji često naglo završi."),
        ("Zašto je dolar važan za kripto?", "Kripto se izražava u dolarima i rizična je imovina. Jači dolar i viši "
         "američki prinosi čine sigurnu imovinu privlačnijom, a novac skupljim, pa ulagači manje riskiraju. Slabiji "
         "dolar i niži prinosi obično djeluju suprotno."),
        ("Zašto su važni stablecoini?", "Stablecoini su kripto dolari. Kad njihova ponuda raste, novi novac čeka na "
         "blockchainu spreman za kupnju; kad se smanjuje, novac izlazi iz kripta."),
        ("Je li ovo signal za kupnju ili prodaju?", "Nije. Ovo je opis stanja tržišta s najvjerojatnijim posljedicama "
         "jednostavnim riječima. Tržište može ostati pregrijano ili uplašeno dulje nego što se očekuje. Nije "
         "financijski savjet."),
    ],
}

GROUPS = (("lev", "g_lev", "lev_p"), ("flow", "g_flow", None), ("mood", "g_mood", None), ("tradfi", "g_tradfi", "tradfi_p"))
STATE_COLOR = {"calm": "#1baf7a", "overheated": "#eb6834", "washed": "#2a78d6", "riskoff": "#b0397a"}
HEAT_COLOR = {"hot": "#f2a07b", "warm": "#fbd7c3", "calm": "var(--soft,#f6f7fb)", "neg": "#b9d4f5"}

CSS = """
.ms{font-variant-numeric:tabular-nums}.ms .asof{color:var(--mut);font-size:14px;margin:-6px 0 18px}
.ms-sum{border:1px solid var(--line);border-left:6px solid var(--sc,#1baf7a);border-radius:16px;background:var(--card,#fff);
padding:16px 18px;margin:0 0 22px}
.ms-sum .st{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 10px;margin:0 0 6px}
.ms-sum .st small{color:var(--mut);font-size:13px;text-transform:uppercase;letter-spacing:.05em}
.ms-sum .st b{font-size:22px;color:var(--sc)}.ms-sum p{margin:6px 0;font-size:17px;line-height:1.55}
.ms-sum ul{margin:6px 0 0;padding-left:20px}.ms-late{font-size:14px;color:var(--mut);border:1px dashed var(--line);
border-radius:12px;padding:10px 12px;margin:0 0 18px}
.ms-g{display:grid;grid-template-columns:1fr;gap:14px;margin:0 0 26px}
@media(min-width:820px){.ms-g{grid-template-columns:1fr 1fr}.ms-g .wide{grid-column:1/-1}}
.msc{border:1px solid var(--line);border-radius:16px;background:var(--card,#fff);padding:14px 16px;min-width:0}
.msc h3{margin:0;font-size:16.5px}.msv{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px;margin:6px 0 2px}
.msv b{font-size:28px;letter-spacing:-.02em;line-height:1.15}.msv span{color:var(--mut);font-size:13px}
.msp{display:block;width:100%;height:44px;margin:6px 0 0}.msp+small{display:block;color:var(--mut);font-size:11.5px;margin:0 0 4px}
.msc dl{margin:8px 0 0}.msc dt{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);margin-top:9px}
.msc dd{margin:2px 0 0;font-size:15px;line-height:1.5}.msc dd.nw{font-weight:600}
.msc table{width:100%;border-collapse:collapse;font-size:14px;margin:10px 0 4px}
.msc th,.msc td{padding:6px 6px;border-bottom:1px solid var(--line);text-align:left}.msc .n{text-align:right}
.msc .note{color:var(--mut);font-size:12.5px;margin:4px 0 0}
.ms-heat .hb{display:inline-block;padding:2px 6px;border-radius:6px;font-weight:650;border:1px solid var(--line)}
.ms-heat td:first-child,.ms-heat td.n{white-space:nowrap}
@media(max-width:420px){.ms-heat{font-size:12.5px}.msc .ms-heat th,.msc .ms-heat td{padding:6px 3px}.ms-heat .hb{padding:2px 4px}}
.ms-leg{display:grid;grid-template-columns:1fr;gap:4px;margin:8px 0 0;font-size:13px}
@media(min-width:620px){.ms-leg{grid-template-columns:1fr 1fr}}
.ms-leg span{display:flex;gap:8px;align-items:flex-start}.ms-leg i{flex:none;width:14px;height:14px;border-radius:4px;
margin-top:3px;border:1px solid var(--line)}
.ms .gp{color:var(--mut);max-width:760px;margin:-4px 0 12px}
.ms .chips a{white-space:nowrap}
.mfaq details{border-bottom:1px solid var(--line);padding:12px 0}.mfaq summary{cursor:pointer;font-weight:650}
.mfaq p{color:var(--mut);margin:8px 0 0;max-width:760px}
"""


def index_on():
    """The owner's switch: MAKRO_INDEX=1 makes the page indexable and puts it in the sitemap."""
    return os.environ.get("MAKRO_INDEX", "").strip() == "1"


def is_public(path):
    return (path or "").rstrip("/") in PAGE.values()


def public_route(path):
    p = (path or "").rstrip("/")
    for lang, pth in PAGE.items():
        if p == pth:
            return lambda: page(lang)
    return None


def nav_items(lang):
    lang = "en" if lang == "en" else "hr"
    n, d = (("Macro situation", "Funding, leverage, dollar: explained") if lang == "en" else
            ("Makro situacija", "Funding, poluga, dolar: objašnjeno"))
    return [("coins", PAGE[lang], n, d)]


def robots_lines():
    return "".join(f"Allow: {p}$\n" for p in PAGE.values()) if index_on() else ""


def urls():
    """(en, hr, priority) for the sitemap, only while MAKRO_INDEX=1."""
    return [(PAGE["en"], PAGE["hr"], "0.8")] if index_on() else []


# ---------- pieces ----------------------------------------------------------------------------------------------------

def spark(vals, lang):
    vals = [v for v in vals if isinstance(v, (int, float))]
    if len(vals) < 3:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or abs(hi) or 1.0
    w, h = 300, 44
    pts = " ".join(f"{i * w / (len(vals) - 1):.1f},{h - 3 - (h - 6) * (v - lo) / span:.1f}" for i, v in enumerate(vals))
    zero = ""
    if lo < 0 < hi:
        y = h - 3 - (h - 6) * (0 - lo) / span
        zero = f'<line x1=0 x2={w} y1="{y:.1f}" y2="{y:.1f}" stroke="currentColor" stroke-opacity=".25" stroke-dasharray="3 3"/>'
    lx, ly = pts.rsplit(" ", 1)[-1].split(",")
    return (f'<svg class=msp viewBox="0 0 {w} {h}" preserveAspectRatio=none aria-hidden=true>{zero}'
            f'<polyline points="{pts}" fill=none stroke="#2a78d6" stroke-width=1.8 vector-effect=non-scaling-stroke '
            f'stroke-linejoin=round /><circle cx="{lx}" cy="{ly}" r=2.5 fill="#2a78d6"/></svg>')


def _days(c):
    n = len(c.get("spark") or [])
    return {"funding": 30, "memes": 0}.get(c["key"], 90 if c["key"] == "ff" else 30) if n >= 3 else 0


def _funding_table(c, lang):
    from makrosit.tumac import pct
    t = T[lang]
    rows = "".join(f"<tr><td>{esc(ex)}</td><td class=n>{pct(b, lang, 4)}</td><td class=n>{pct(s, lang, 4)}</td></tr>"
                   for ex, b, s in c.get("rows") or [])
    if not rows:
        return ""
    return (f"<div class=tw><table class=nostk><thead><tr><th>{t['ex']}</th><th class=n>BTC</th><th class=n>SOL</th>"
            f"</tr></thead><tbody>{rows}</tbody></table></div><p class=note>{t['per8']}</p>")


def _short_usd(x, lang):
    """$12.7M / 12,7 M$: the narrow table column."""
    from makrosit.tumac import num
    for div, u in ((1e9, "B" if lang == "en" else " mlrd."), (1e6, "M"), (1e3, "k" if lang == "en" else " tis.")):
        if abs(x) >= div:
            v = num(x / div, lang, 1 if abs(x) < 100 * div else 0)
            return f"${v}{u}" if lang == "en" else f"{v}{u} $"
    return f"${num(x, lang, 0)}" if lang == "en" else f"{num(x, lang, 0)} $"


def _heat_table(c, lang):
    from makrosit.tumac import pct, usd
    t = T[lang]
    cols = c["cols"]
    body = []
    for r in c["rows"]:
        oi = _short_usd(r["oi"], lang) + (f" <small>({pct(r['oi_chg'], lang, 0)})</small>" if r.get("oi_chg") is not None else "")
        body.append(f"<tr><td>{esc(r['coin'])}</td><td class=n><span class=hb style='background:{HEAT_COLOR[r['heat']]}'>"
                    f"{pct(r['f8'], lang, 3)}</span></td><td class=n>{oi}</td><td class=n>{pct(r['chg24'], lang, 1)}</td></tr>")
    leg = "".join(f"<span><i style='background:{HEAT_COLOR[k]}'></i>{esc(txt)}</span>" for k, txt in c["legend"])
    return (f"<div class=tw><table class='ms-heat nomob'><thead><tr>{''.join(f'<th>{esc(x)}</th>' if i == 0 else f'<th class=n>{esc(x)}</th>' for i, x in enumerate(cols))}"
            f"</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
            f"<p class=note><b>{t['legend']}:</b></p><div class=ms-leg>{leg}</div>"
            f"<p class=note>{t['per8']}</p>")


def card_html(c, lang):
    t = T[lang]
    d = _days(c)
    sp = spark(c.get("spark") or [], lang)
    sp = (sp + f"<small>{t['spark'].format(d=d)}</small>") if sp and d else ""
    extra = _funding_table(c, lang) if c["key"] == "funding" else _heat_table(c, lang) if c["key"] == "memes" else ""
    wide = " wide" if c["key"] == "memes" else ""
    sub = f"<span>{esc(c['sub'])}</span>" if c.get("sub") else ""
    return (f"<article class='msc{wide}' id={c['key']}><h3>{esc(c['title'])}</h3>"
            f"<div class=msv><b>{esc(c['value'])}</b>{sub}</div>{sp}"
            f"<dl><dt>{t['what']}</dt><dd>{esc(c['what'])}</dd><dt>{t['now']}</dt><dd class=nw>{esc(c['now'])}</dd>"
            f"<dt>{t['means']}</dt><dd>{esc(c['means'])}</dd></dl>{extra}</article>")


def _late(M, cs, lang):
    """Names of the sources whose data is late or missing and whose card is therefore not drawn."""
    st = M.get("status") or {}
    names = SRC_NAME[lang]
    late = []
    cg_ok = not (st.get("cg_deriv") or {}).get("stale", True)
    for src, s in st.items():
        if src == "cg_deriv" or not s.get("stale"):
            continue
        if src in ("binance", "bybit") and (cg_ok or "funding" in cs):
            continue   # the fallback keeps their numbers on the page
        if src == "okx_fhist" and "funding" in cs:
            continue
        late.append(names.get(src, src))
    if M.get("fng_stale") or not M.get("fng"):
        late.append(names["fng"])
    return late


def _jsonld(lang, title, desc, updated):
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": re.sub(r"<[^>]+>", "", a)}}
        for q, a in FAQ[lang]]}
    page = {"@context": "https://schema.org", "@type": "WebPage", "name": title, "description": desc,
            "url": base + PAGE[lang], "inLanguage": lang}
    if updated:
        page["dateModified"] = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(updated))
    return "".join('<script type="application/ld+json">' + json.dumps(o, ensure_ascii=False).replace("</", "<\\/")
                   + "</script>" for o in (page, faq))


def body_html(lang, M, cs, sm):
    from makrosit.tumac import GROUPS as CG
    t = T[lang]
    hub = "/solana-market" if lang == "en" else "/hr/solana-trziste"
    home = "/" if lang == "en" else "/hr"
    upd = time.strftime("%Y-%m-%d %H:%M", time.gmtime(M["updated"])) if M.get("updated") else None
    parts = [f"<section class=ph1><div class=crumb><a href={home}>MemeSonar</a> / <a href={hub}>{t['crumb']}</a> / "
             f"{esc(t['h1'])}</div><h1>{esc(t['h1'])}</h1><p class=lead>{esc(t['lead'])}</p>"
             f"<p class=asof>{(t['upd'].format(t=upd) + ' · ') if upd else ''}{t['nfa']}</p></section>"]
    if not cs:
        parts.append(f"<div class=ms-late>{esc(t['nodata'])}</div>")
    if sm:
        reasons = "".join(f"<li>{esc(r[:1].upper() + r[1:])}</li>" for r in sm["reasons"])
        para = sm.get("short") or sm["paragraph"]
        parts.append(f"<section class=ms-sum style='--sc:{STATE_COLOR[sm['state']]}'><div class=st><small>{t['state']}"
                     f"</small><b>{esc(sm['label'])}</b></div><h2 class=s style='margin:4px 0'>{t['today']}</h2>"
                     f"<p>{esc(para)}</p>"
                     + (f"<p style='margin-bottom:0'><b>{t['why']}:</b></p><ul>{reasons}</ul>" if reasons else "")
                     + "</section>")
    late = _late(M, cs, lang)
    if late and cs:
        parts.append(f"<p class=ms-late>{esc(t['late'].format(s=', '.join(late)))}</p>")
    keys = dict(CG)
    for g, head, intro in GROUPS:
        here = [cs[k] for k in keys[g] if k in cs]
        if not here:
            continue
        parts.append(f"<h2 class=s id=g-{g}>{esc(t[head])}</h2>" + (f"<p class=gp>{esc(t[intro])}</p>" if intro else "")
                     + "<div class=ms-g>" + "".join(card_html(c, lang) for c in here) + "</div>")
    parts.append(f"<p class=gp style='font-size:13.5px'>{esc(t['src'])}</p>")
    qa = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in FAQ[lang])
    parts.append(f"<h2 class=s>{t['faq']}</h2><div class=mfaq>{qa}</div>")
    chips = "".join(f"<a href={h}>{esc(n)}</a>" for h, n in LINKS[lang])
    parts.append(f"<h2 class=s>{t['more']}</h2><div class=chips>{chips}</div>")
    parts.append(f"<p class=gp style='margin-top:18px'>{t['nfa']}</p>")
    return f"<div class=ms>{''.join(parts)}</div><style>{CSS}</style>"


def page(lang, data=None):
    """The whole page. data: makrosit.tumac.load()'s dict (tests pass their own)."""
    from makrosit import tumac
    from ui import public as P
    lang = "hr" if lang == "hr" else "en"
    t = T[lang]
    d = data if data is not None else tumac.load()
    M = d.get("M") or {}
    cs, sm = d.get(lang) or ({}, None)
    body = body_html(lang, M, cs, sm)
    return P._shell(lang, t["title"], t["desc"], PAGE["en"], PAGE["hr"], body,
                    jsonld=_jsonld(lang, t["title"], t["desc"], M.get("updated")), noindex=not index_on())
