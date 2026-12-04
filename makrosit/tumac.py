"""Plain-language interpretation of the macro situation (4.12.2026., vlasnik: "najbitnija je interpretacija, jer većina
korisnika koji vide heat map ili funding rate ne zna što to znači").

snapshot()  reads the stored rows (makrosit/collect.py, market.db for Fear & Greed) into one plain dict M; only fresh
            sources (newest good row no older than 2x its refresh) go in, a stale or missing one is listed apart
cards(M)    one card per indicator: value, sparkline points, level, and three sentences (what it is / what it says now
            / what it means for meme coins), EN and HR
summary(M)  the overall state (calm / overheated leverage / fear and washed out / risk-off from traditional markets),
            2-3 reasons in everyday words and the "today in one paragraph" text

Owner rule (CLAUDE.md 27.11.): users see the result and 2-3 reasons, never our weights, thresholds or formulas. Every
sentence here compares a value with its OWN history ("higher than on most days in the last month") or states the
direction in words; the cut-offs below (LV, ABS, MEME_*) stay in the code and never reach the page.
"""
import json
import os
import sqlite3
import time

H, D = 3600, 86400
MIN_HIST = 10           # points of history before a value is ranked against it
LV = (0.2, 0.8)         # rank <= low -> low, >= high -> high
HL_BASE = 0.0000125     # Hyperliquid's resting hourly funding (interest part)
MEME_HOT, MEME_WARM, MEME_NEG = 2.4 * HL_BASE, 1.08 * HL_BASE, -0.000001
ABS_FUND = (0.00002, 0.00025)   # per 8 h: below low = low, above high = high (only without history)
EXCHANGES = ("binance", "bybit", "okx", "hyperliquid")
EX_NAME = {"binance": "Binance", "bybit": "Bybit", "okx": "OKX", "hyperliquid": "Hyperliquid"}
MEME_NAME = {"kBONK": "BONK", "kPEPE": "PEPE"}


# ---------- reading -----------------------------------------------------------------------------------------------------

def _fng(market_path, now):
    try:
        from market import store as mstore
        con = mstore.ro(market_path)
    except Exception:  # noqa: BLE001
        con = None
    if con is None:
        return []
    try:
        rows = con.execute("SELECT day, value, label FROM fng WHERE day >= ? ORDER BY day", (now - 35 * D,)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        con.close()
    return [(int(d), float(v), lb) for d, v, lb in rows if v is not None]


def snapshot(now=None, path=None, market_path=None):
    """M: the fresh stored data (see the module text); {} when there is no database yet."""
    from makrosit import collect as C
    now = int(now or time.time())
    con = C.ro(path)
    M = {"now": now, "fng": _fng(market_path, now)}
    if con is None:
        M["status"] = {}
        return M
    try:
        st = C.status(con, now)
        M["status"] = st

        def fresh(src):
            if st.get(src, {}).get("stale", True):
                return None
            return C.latest(con, src)[1]
        bn, by, okx, hl = fresh("binance"), fresh("bybit"), fresh("okx"), fresh("hyperliquid")
        cgd = fresh("cg_deriv") or {}
        fund = {c: {} for c in C.COINS}
        oi = {c: {} for c in C.COINS}
        for c in C.COINS:
            if bn and (bn.get("funding") or {}).get(c) is not None:
                fund[c]["binance"] = bn["funding"][c]
                s = (bn.get("oi") or {}).get(c) or []
                if s:
                    oi[c]["binance"] = s[-1][1]
            elif (cgd.get("binance") or {}).get(c):
                fund[c]["binance"] = cgd["binance"][c].get("funding")
                oi[c]["binance"] = cgd["binance"][c].get("oi_usd")
            if by and (by.get("funding") or {}).get(c) is not None:
                fund[c]["bybit"] = by["funding"][c]
                oi[c]["bybit"] = (by.get("oi_usd") or {}).get(c)
            elif (cgd.get("bybit") or {}).get(c):
                fund[c]["bybit"] = cgd["bybit"][c].get("funding")
                oi[c]["bybit"] = cgd["bybit"][c].get("oi_usd")
            if okx and (okx.get("funding") or {}).get(c) is not None:
                fund[c]["okx"] = okx["funding"][c]
                s = (okx.get("oi") or {}).get(c) or []
                if s:
                    oi[c]["okx"] = s[-1][1]
            if hl and (hl.get(c) or {}).get("funding_h") is not None:
                fund[c]["hyperliquid"] = hl[c]["funding_h"] * 8          # hourly -> per 8 h, like the others
                oi[c]["hyperliquid"] = hl[c].get("oi_usd")
        M["funding"] = {c: {k: v for k, v in d.items() if v is not None} for c, d in fund.items()}
        M["oi_now"] = {c: {k: v for k, v in d.items() if v is not None} for c, d in oi.items()}
        fh = fresh("okx_fhist") or {}
        M["funding_hist"] = {c: fh.get(c) or [] for c in C.COINS}
        if okx:
            M["oi_hist"] = {c: (okx.get("oi") or {}).get(c) or [] for c in C.COINS}
            M["ls"] = okx.get("ls") or []
        if bn and bn.get("ls"):
            M["ls_binance"] = bn["ls"]
        if hl:
            M["btc"] = {"price": (hl.get("BTC") or {}).get("mark"), "chg24": (hl.get("BTC") or {}).get("chg24")}
            M["sol"] = {"price": (hl.get("SOL") or {}).get("mark"), "chg24": (hl.get("SOL") or {}).get("chg24")}
            prev = C.near(con, "hyperliquid", now - 24 * H) or {}
            M["memes"] = {k: {**v, "oi_prev": (prev.get(k) or {}).get("oi_usd")} for k, v in hl.items()
                          if k in C.MEMES}
        if not st.get("okx_liq", {}).get("stale", True):
            M["liq"] = C.liq_sums(con, now)
        cb = fresh("coinbase")
        if cb:
            M["cbp"] = {"now": cb.get("premium"), "hist": cb.get("hist") or []}
        g = fresh("cg_global")
        if g:
            M["dom"] = {"now": g.get("btc_dom"), "mcap": g.get("mcap"), "mcap_chg24": g.get("mcap_chg24"),
                        "hist": C.field_series(con, "cg_global", ("btc_dom",), now - 30 * D)}
        de = fresh("deribit")
        if de:
            M["dvol"] = {"hist": de.get("dvol") or [], "putcall": de.get("putcall")}
        sb = fresh("stable")
        if sb:
            M["stable"] = sb
        fr = fresh("fred")
        if fr:
            M["fred"] = fr
        M["updated"] = max((v["ok_ts"] for v in st.values() if v.get("ok_ts") and not v.get("stale")), default=None)
    finally:
        con.close()
    if M["fng"] and now - M["fng"][-1][0] > 2 * D + 6 * H:   # Fear & Greed is daily: older than 2 days = stale
        M["fng_stale"] = True
        M["fng"] = []
    return M


# ---------- helpers ---------------------------------------------------------------------------------------------------

def rank(cur, hist):
    """Share of the history below cur (0..1), None with fewer than MIN_HIST points."""
    vals = [v for v in hist if v is not None]
    if cur is None or len(vals) < MIN_HIST:
        return None
    return sum(1 for v in vals if v < cur) / len(vals)


def level(r):
    if r is None:
        return None
    return "low" if r <= LV[0] else "high" if r >= LV[1] else "normal"


def span_days(series):
    if len(series) < 2:
        return 0
    return (series[-1][0] - series[0][0]) / D


def last_days(series, days, now=None):
    if not series:
        return []
    end = now or series[-1][0]
    return [p for p in series if p[0] >= end - days * D]


def chg_over(series, days):
    """(last / value about `days` before - 1, the earlier point), None without such a point."""
    if len(series) < 2:
        return None
    t_end, v_end = series[-1]
    older = [p for p in series if p[0] <= t_end - days * D + D // 2]
    if not older or not older[-1][1]:
        return None
    return v_end / older[-1][1] - 1


def diff_over(series, days):
    if len(series) < 2:
        return None
    t_end, v_end = series[-1]
    older = [p for p in series if p[0] <= t_end - days * D + D // 2]
    return None if not older else v_end - older[-1][1]


def num(x, lang, dec=0):
    s = f"{x:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") if lang == "hr" else s


def usd(x, lang):
    if x is None:
        return "–"
    if abs(x) < 0.5:
        return "0 $" if lang == "hr" else "$0"
    a = abs(x)
    if a >= 1e9:
        s, u = num(x / 1e9, lang, 1 if a < 1e11 else 0), (" mlrd. $" if lang == "hr" else "B")
    elif a >= 1e6:
        s, u = num(x / 1e6, lang, 1), (" mil. $" if lang == "hr" else "M")
    elif a >= 1e3:
        s, u = num(x / 1e3, lang, 0), (" tis. $" if lang == "hr" else "k")
    else:
        s, u = num(x, lang, 2 if a < 10 else 0), (" $" if lang == "hr" else "")
    return f"{s}{u}" if lang == "hr" else f"${s}{u}"


def price(x, lang):
    if x is None:
        return "–"
    dec = 0 if x >= 1000 else 2 if x >= 1 else 4
    return f"{num(x, lang, dec)} $" if lang == "hr" else f"${num(x, lang, dec)}"


def pct(x, lang, dec=1, signed=True):
    """x as a fraction -> "+1.2%" / "+1,2 %"."""
    if x is None:
        return "–"
    if abs(x * 100) < 0.5 * 10 ** -dec:
        x = 0.0   # no "-0.0%"
    s = f"{x * 100:+.{dec}f}" if signed else f"{x * 100:.{dec}f}"
    return (s.replace(".", ",") + " %") if lang == "hr" else s + "%"


def pp(x, lang, dec=2):
    if x is None:
        return "–"
    s = f"{x:+.{dec}f}"
    return (s.replace(".", ",") + " p. b.") if lang == "hr" else s + " pp"


def plain(x, lang, dec=1):
    return "–" if x is None else num(x, lang, dec)


def period(days, lang):
    """The comparison window in words."""
    if days >= 25:
        return "in the last month" if lang == "en" else "u zadnjih mjesec dana"
    if days >= 10:
        return "in the last two weeks" if lang == "en" else "u zadnja dva tjedna"
    return "in recent days" if lang == "en" else "zadnjih dana"


def hours_txt(h, lang):
    """"the last 5 hours" / "zadnjih 5 sati" (Croatian plural forms)."""
    if lang == "en":
        return "the last hour" if h == 1 else f"the last {h} hours"
    if h % 10 == 1 and h % 100 != 11:
        return "zadnji sat" if h == 1 else f"zadnji {h} sat"
    if h % 10 in (2, 3, 4) and h % 100 not in (12, 13, 14):
        return f"zadnja {h} sata"
    return f"zadnjih {h} sati"


def _f(tpl, **kw):
    return tpl.format(**kw) if kw else tpl


# ---------- texts -------------------------------------------------------------------------------------------------------
# key -> what / now[level] / means[level]; {p} = the comparison window in words
TX = {"en": {}, "hr": {}}
TX["en"]["funding"] = dict(
    title="Funding rate (BTC and SOL)",
    what="A small fee that traders betting on a rise with borrowed money (longs) pay to those betting on a fall "
         "(shorts) every few hours, or the other way round; it shows which side is more crowded.",
    now={"high": "Higher {cmp}: many traders are paying to stay leveraged long. Crowded longs often "
                 "end in a sharp drop that wipes them out.",
         "normal": "Close to its usual level: leverage is not stretched in either direction.",
         "low": "Lower {cmp}: few traders want to pay for leveraged bets on a rise; the mood is cautious.",
         "neg": "Below zero: traders betting on a fall are paying those betting on a rise. When too many bet on a fall, "
                "a sudden jump up (a short squeeze) can follow."},
    means={"high": "Meme coins fall hardest when crowded leverage gets wiped out: do not chase pumps and keep positions "
                   "small.",
           "normal": "No warning from leverage today: meme coins move mostly on their own news and volume.",
           "low": "Cool leverage means less forced selling ahead; a meme rally has room, but it needs real buyers.",
           "neg": "A short squeeze can lift the whole market fast, meme coins included, but such jumps often fade "
                  "just as fast."},
    sol={"high": "On SOL it is higher than usual.", "normal": "On SOL it is at its usual level.",
         "low": "On SOL it is lower than usual.", "neg": "On SOL it is below zero."},
    sub="average per 8 hours across exchanges",
)
TX["hr"]["funding"] = dict(
    title="Funding rate (BTC i SOL)",
    what="Mala naknada koju svakih nekoliko sati plaćaju oni koji se posuđenim novcem klade na rast (longovi) onima koji se "
         "klade na pad (shortovi), ili obrnuto; pokazuje koja je strana prenapučena.",
    now={"high": "Viši {cmp}: mnogi plaćaju da bi ostali u polugom kupljenim pozicijama. Prenapučeni "
                 "longovi često završe naglim padom koji ih izbriše.",
         "normal": "Blizu uobičajene razine: poluga nije napeta ni na jednu stranu.",
         "low": "Niži {cmp}: malo tko želi plaćati za klađenje na rast posuđenim novcem; raspoloženje "
                "je oprezno.",
         "neg": "Ispod nule: oni koji se klade na pad plaćaju onima koji se klade na rast. Kad se previše ljudi kladi "
                "na pad, može uslijediti nagli skok (short squeeze)."},
    means={"high": "Meme coini najjače padaju kad se prenapučena poluga izbriše: ne jurite pumpe i držite manje "
                   "pozicije.",
           "normal": "Poluga danas ne upozorava ni na što: meme coini se kreću uglavnom po vlastitim vijestima i "
                     "volumenu.",
           "low": "Hladna poluga znači manje prisilnih prodaja pred nama; meme rast ima prostora, ali treba prave "
                  "kupce.",
           "neg": "Short squeeze može brzo podići cijelo tržište, i meme coine, ali takvi skokovi često jednako brzo "
                  "izblijede."},
    sol={"high": "Na SOL-u je viši nego inače.", "normal": "Na SOL-u je na uobičajenoj razini.",
         "low": "Na SOL-u je niži nego inače.", "neg": "Na SOL-u je ispod nule."},
    sub="prosjek po 8 sati na burzama",
)
TX["en"]["memes"] = dict(
    title="Meme coin leverage (heat table)",
    what="The same funding rate on futures of popular meme coins (Hyperliquid), with how much money is bet on each "
         "(open interest).",
    now={"high": "{n} of {m} meme coins show crowded leveraged bets on a rise ({names}): traders are piling in with "
                 "borrowed money.",
         "neg": "{n} of {m} meme coins have funding below zero ({names}): more traders bet on a fall than on a rise.",
         "normal": "Most meme coins sit at the normal resting rate: no sign of a leverage frenzy in memes."},
    means={"high": "A meme coin with crowded longs can drop hard when they get liquidated; buying right after a "
                   "leveraged pump is the riskiest moment.",
           "neg": "Heavily shorted meme coins can squeeze up fast; good news hits harder than usual, but such moves "
                  "rarely last.",
           "normal": "Meme moves now come from real buyers more than from leverage, which is healthier."},
    legend=(("hot", "Orange: traders betting on a rise pay much more than normal (crowded longs)."),
            ("warm", "Light orange: a little above normal."),
            ("calm", "Grey: the normal resting rate, nobody is overpaying."),
            ("neg", "Blue: below zero, more traders bet on a fall.")),
    cols=("Coin", "Funding / 8 h", "OI", "24 h"),
    sub={"high": "with crowded longs", "neg": "with funding below zero", "normal": "at the normal rate"},
)
TX["hr"]["memes"] = dict(
    title="Poluga na meme coinima (toplinska tablica)",
    what="Isti funding rate na futuresima popularnih meme coina (Hyperliquid), uz to koliko je novca uloženo u svaki "
         "(open interest).",
    now={"high": "{n} od {m} meme coina ima prenapučene oklade na rast posuđenim novcem ({names}): traderi ulaze s "
                 "polugom.",
         "neg": "{n} od {m} meme coina ima funding ispod nule ({names}): više tradera se kladi na pad nego na rast.",
         "normal": "Većina meme coina je na normalnoj razini: nema ludila s polugom na memeovima."},
    means={"high": "Meme coin s prenapučenim longovima može naglo pasti kad ih likvidiraju; kupnja odmah nakon pumpe "
                   "na polugu je najrizičniji trenutak.",
           "neg": "Meme coini na koje se mnogo kladi na pad mogu brzo skočiti; dobre vijesti udaraju jače nego inače, "
                  "ali takvi skokovi rijetko traju.",
           "normal": "Meme kretanja sada dolaze više od pravih kupaca nego od poluge, što je zdravije."},
    legend=(("hot", "Narančasto: oni koji se klade na rast plaćaju mnogo više nego inače (prenapučeni longovi)."),
            ("warm", "Svijetlo narančasto: malo iznad normale."),
            ("calm", "Sivo: normalna razina, nitko ne preplaćuje."),
            ("neg", "Plavo: ispod nule, više tradera se kladi na pad.")),
    cols=("Coin", "Funding / 8 h", "OI", "24 h"),
    sub={"high": "s prenapučenim longovima", "neg": "s fundingom ispod nule", "normal": "na normalnoj razini"},
)
TX["en"]["oi"] = dict(
    title="Open interest (BTC)",
    what="How much money is currently bet on Bitcoin futures, mostly with borrowed money.",
    now={"high": "More money is bet on Bitcoin with leverage than on most days {p} ({c} in a week). Lots of fuel for a "
                 "big move in either direction.",
         "normal": "About as much leverage as usual {p} ({c} in a week).",
         "low": "Less money is bet with leverage than on most days {p} ({c} in a week): many leveraged bets were "
                "closed or wiped out."},
    means={"high": "When leverage piles up, a small drop can set off a chain of forced sales, and meme coins take the "
                   "worst of it.",
           "normal": "Leverage is no special risk today.",
           "low": "After a clean-out the market is usually calmer and moves come more from real buying."},
    sub="Binance, Bybit, OKX and Hyperliquid together",
)
TX["hr"]["oi"] = dict(
    title="Open interest (BTC)",
    what="Koliko je novca trenutačno uloženo u Bitcoin futurese, uglavnom posuđenim novcem.",
    now={"high": "Na Bitcoin je polugom uloženo više novca nego većinu dana {p} ({c} u tjedan dana). Puno goriva za "
                 "velik pomak na bilo koju stranu.",
         "normal": "Poluge je otprilike koliko i inače {p} ({c} u tjedan dana).",
         "low": "Polugom je uloženo manje novca nego većinu dana {p} ({c} u tjedan dana): mnoge oklade s polugom su "
                "zatvorene ili izbrisane."},
    means={"high": "Kad se poluga nagomila, mali pad može pokrenuti lanac prisilnih prodaja, a meme coini najgore "
                   "prođu.",
           "normal": "Poluga danas nije poseban rizik.",
           "low": "Nakon čišćenja tržište je obično mirnije i kretanja više dolaze od pravih kupnji."},
    sub="Binance, Bybit, OKX i Hyperliquid zajedno",
)
TX["en"]["ls"] = dict(
    title="Long/short ratio (BTC)",
    what="How many trader accounts bet on a rise for every account that bets on a fall.",
    now={"high": "More accounts bet on a rise than on most days {p}: the crowd leans heavily one way, and the crowd is "
                 "often wrong at extremes.",
         "normal": "The balance between bulls and bears is close to usual {p}.",
         "low": "Fewer accounts bet on a rise than on most days {p}: the crowd is bearish, which can set up a squeeze "
                "upward."},
    means={"high": "When most small traders are long, big players have someone to sell to: rallies can stall.",
           "normal": "No extra signal for meme coins.",
           "low": "Pessimism among small traders has often come near local bottoms, but wait for the price to confirm."},
    sub="long accounts per short account (OKX)",
)
TX["hr"]["ls"] = dict(
    title="Omjer long/short (BTC)",
    what="Koliko se trader računa kladi na rast na svaki račun koji se kladi na pad.",
    now={"high": "Više računa se kladi na rast nego većinu dana {p}: gomila je jako nagnuta na jednu stranu, a gomila "
                 "u krajnostima često griješi.",
         "normal": "Odnos bikova i medvjeda je blizu uobičajenog {p}.",
         "low": "Manje računa se kladi na rast nego većinu dana {p}: gomila je pesimistična, što može pripremiti "
                "skok prema gore."},
    means={"high": "Kad je većina malih tradera u longu, veliki igrači imaju kome prodati: rast može zastati.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Pesimizam malih tradera često je bio blizu lokalnog dna, ali pričekajte da cijena to potvrdi."},
    sub="long računa na jedan short račun (OKX)",
)
TX["en"]["liq"] = dict(
    title="Liquidations, last 24 hours",
    what="A liquidation is when an exchange force-closes a leveraged bet because the trader's own money ran out; we "
         "count one large exchange, so the total across all exchanges is several times larger.",
    size={"high": "More positions were force-closed than on most days {p}.",
          "normal": "A usual amount of forced closings {p}.",
          "low": "Fewer forced closings than usual {p}: a quiet day for leverage."},
    side={"long": "Most of it hit traders betting on a rise: leveraged buyers were washed out.",
          "short": "Most of it hit traders betting on a fall: shorts were squeezed.",
          "both": "Both sides were hit about equally."},
    means={"long": "A big wipe-out of longs often clears the way for a bounce once the selling dries up; catching the "
                   "exact bottom is still risky.",
           "short": "A short squeeze pushes prices up fast, but it is forced buying, not new demand; meme pumps on such "
                    "days often fade.",
           "both": "Nothing special for meme coins from liquidations today."},
    sub="longs {l} · shorts {s} · OKX, BTC and SOL", partial="{h} only (collection started recently)",
)
TX["hr"]["liq"] = dict(
    title="Likvidacije, zadnja 24 sata",
    what="Likvidacija je kad burza prisilno zatvori okladu s polugom jer je traderu ponestalo vlastitog novca; brojimo "
         "jednu veliku burzu, pa je ukupni iznos na svim burzama nekoliko puta veći.",
    size={"high": "Prisilno je zatvoreno više pozicija nego većinu dana {p}.",
          "normal": "Uobičajena količina prisilnih zatvaranja {p}.",
          "low": "Manje prisilnih zatvaranja nego inače {p}: miran dan za polugu."},
    side={"long": "Većina je pogodila one koji su se kladili na rast: kupci s polugom su očišćeni.",
          "short": "Većina je pogodila one koji su se kladili na pad: shortovi su stisnuti.",
          "both": "Obje strane su pogođene otprilike jednako."},
    means={"long": "Veliko brisanje longova često otvori put odbijanju prema gore kad prodaja presuši; pogoditi točno dno "
                   "i dalje je rizično.",
           "short": "Short squeeze brzo gura cijenu gore, ali to je prisilna kupnja, ne nova potražnja; meme pumpe tih "
                    "dana često izblijede.",
           "both": "Likvidacije danas ne govore ništa posebno za meme coine."},
    sub="longovi {l} · shortovi {s} · OKX, BTC i SOL", partial="samo {h} (prikupljanje je nedavno počelo)",
)
TX["en"]["cbp"] = dict(
    title="Coinbase premium",
    what="The difference between Bitcoin's price on Coinbase, where many US investors and funds buy, and on Binance, "
         "which is used worldwide.",
    now={"high": "Bitcoin costs more on Coinbase than on most days {p}: US buyers are eager, often a sign of demand "
                 "from funds.",
         "normal": "Close to its usual gap {p}: no strong push from US buyers or sellers.",
         "low": "Bitcoin is cheaper on Coinbase than on most days {p}: US investors are selling or holding back."},
    means={"high": "Strong US demand usually supports Bitcoin, and a steady Bitcoin is the best backdrop for meme coins.",
           "normal": "No extra signal for meme coins.",
           "low": "When the US sells, the whole market tends to drift lower; meme coins feel it most."},
    sub="Coinbase (USD) vs Binance (USDT), BTC",
)
TX["hr"]["cbp"] = dict(
    title="Coinbase premija",
    what="Razlika između cijene Bitcoina na Coinbaseu, gdje kupuju mnogi američki ulagači i fondovi, i na Binanceu, "
         "koji se koristi u cijelom svijetu.",
    now={"high": "Bitcoin je na Coinbaseu skuplji nego većinu dana {p}: američki kupci su nestrpljivi, što je često "
                 "znak potražnje fondova.",
         "normal": "Razlika je blizu uobičajene {p}: nema jakog pritiska američkih kupaca ni prodavača.",
         "low": "Bitcoin je na Coinbaseu jeftiniji nego većinu dana {p}: američki ulagači prodaju ili čekaju."},
    means={"high": "Jaka američka potražnja obično podupire Bitcoin, a miran Bitcoin je najbolja podloga za meme coine.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Kad Amerika prodaje, cijelo tržište obično klizi dolje; meme coini to najviše osjete."},
    sub="Coinbase (USD) prema Binanceu (USDT), BTC",
)
TX["en"]["dvol"] = dict(
    title="Bitcoin implied volatility (DVOL)",
    what="How big a price swing options traders expect over the next month; higher means they expect bigger moves.",
    now={"high": "Higher than on most days {p}: options traders expect big swings and pay up for protection.",
         "normal": "Around its usual level {p}.",
         "low": "Lower than on most days {p}: traders expect calm. Long calm periods often end with a sudden large move."},
    pc={"puts": "There are more open bets on a fall (puts) than on a rise (calls): big players are hedging.",
        "calls": "There are far more open bets on a rise (calls) than on a fall (puts): options traders lean bullish.",
        "even": "Open bets on a rise and on a fall are fairly balanced."},
    means={"high": "Big expected swings in Bitcoin mean even bigger swings in meme coins: smaller positions, more room.",
           "normal": "No extra signal for meme coins.",
           "low": "A calm Bitcoin is usually good for meme coins, but do not assume the calm lasts."},
    sub="put/call {pc} (open bets on a fall per bet on a rise)",
)
TX["hr"]["dvol"] = dict(
    title="Implicirana volatilnost Bitcoina (DVOL)",
    what="Koliki pomak cijene u idućih mjesec dana očekuju traderi opcijama; više znači da očekuju veće pomake.",
    now={"high": "Viša nego većinu dana {p}: traderi opcijama očekuju velike oscilacije i plaćaju zaštitu.",
         "normal": "Oko uobičajene razine {p}.",
         "low": "Niža nego većinu dana {p}: traderi očekuju mir. Duga mirna razdoblja često završe naglim velikim "
                "pomakom."},
    pc={"puts": "Otvorenih oklada na pad (putova) ima više nego na rast (callova): veliki igrači se štite.",
        "calls": "Otvorenih oklada na rast (callova) ima znatno više nego na pad (putova): traderi opcijama su "
                 "optimistični.",
        "even": "Otvorene oklade na rast i na pad su prilično uravnotežene."},
    means={"high": "Veliki očekivani pomaci Bitcoina znače još veće pomake meme coina: manje pozicije, više prostora.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Miran Bitcoin je obično dobar za meme coine, ali ne računajte da će mir potrajati."},
    sub="put/call {pc} (oklada na pad po okladi na rast)",
)
TX["en"]["stable"] = dict(
    title="Stablecoin supply",
    what="Stablecoins are crypto dollars (USDT, USDC and others); their total supply is money parked on-chain, ready "
         "to buy.",
    now={"high": "Growing over the last month: new money is coming into crypto.",
         "normal": "Roughly flat over the last month: no big inflow or outflow.",
         "low": "Shrinking over the last month: money is leaving crypto."},
    sol={"high": "On Solana it is growing.", "normal": "On Solana it is roughly flat.", "low": "On Solana it is "
         "shrinking."},
    means={"high": "More dollars on-chain means more buying power that can flow into riskier coins, meme coins included.",
           "normal": "No extra signal for meme coins.",
           "low": "Less fresh money means rallies run out of fuel faster; meme coins suffer first."},
    sub="{c} in 30 days · on Solana {s} ({cs})",
)
TX["hr"]["stable"] = dict(
    title="Ponuda stablecoina",
    what="Stablecoini su kripto dolari (USDT, USDC i drugi); njihova ukupna ponuda je novac parkiran na blockchainu, "
         "spreman za kupnju.",
    now={"high": "Raste zadnjih mjesec dana: u kripto ulazi novi novac.",
         "normal": "Zadnjih mjesec dana otprilike stoji: nema velikog priljeva ni odljeva.",
         "low": "Smanjuje se zadnjih mjesec dana: novac izlazi iz kripta."},
    sol={"high": "Na Solani raste.", "normal": "Na Solani otprilike stoji.", "low": "Na Solani se smanjuje."},
    means={"high": "Više dolara na blockchainu znači više kupovne moći koja može otići u rizičnije coine, pa i meme "
                   "coine.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Manje svježeg novca znači da rast brže ostane bez goriva; meme coini prvi stradaju."},
    sub="{c} u 30 dana · na Solani {s} ({cs})",
)
TX["en"]["fng"] = dict(
    title="Fear & Greed index",
    what="A 0-100 score of the crypto market's mood, built from prices, volatility, volume and social media.",
    now={"low": "The market is fearful: many people are selling in panic.",
         "normal": "The mood is neither very fearful nor very greedy.",
         "high": "The market is greedy: many people are buying because prices went up."},
    means={"low": "Extreme fear has often been a better time to look for entries than to sell, but meme coins can keep "
                  "falling longer than Bitcoin.",
           "normal": "No extra signal for meme coins.",
           "high": "Greed brings late buyers; meme coins are most dangerous when everyone is excited."},
    labels={"Extreme Fear": "Extreme fear", "Fear": "Fear", "Neutral": "Neutral", "Greed": "Greed",
            "Extreme Greed": "Extreme greed"},
)
TX["hr"]["fng"] = dict(
    title="Indeks straha i pohlepe",
    what="Ocjena raspoloženja kripto tržišta od 0 do 100, iz cijena, volatilnosti, volumena i društvenih mreža.",
    now={"low": "Na tržištu vlada strah: mnogi prodaju u panici.",
         "normal": "Raspoloženje nije ni jako uplašeno ni jako pohlepno.",
         "high": "Na tržištu vlada pohlepa: mnogi kupuju zato što su cijene porasle."},
    means={"low": "Ekstremni strah je često bio bolji trenutak za traženje ulaza nego za prodaju, ali meme coini mogu "
                  "padati dulje od Bitcoina.",
           "normal": "Nema dodatnog signala za meme coine.",
           "high": "Pohlepa dovodi zakašnjele kupce; meme coini su najopasniji kad su svi uzbuđeni."},
    labels={"Extreme Fear": "Ekstremni strah", "Fear": "Strah", "Neutral": "Neutralno", "Greed": "Pohlepa",
            "Extreme Greed": "Ekstremna pohlepa"},
)
TX["en"]["dom"] = dict(
    title="Bitcoin dominance",
    what="Bitcoin's share of the value of the whole crypto market.",
    now={"high": "Rising this week: money is moving into Bitcoin and out of smaller coins, typical when investors get "
                 "careful.",
         "normal": "Steady this week: no big rotation between Bitcoin and other coins.",
         "low": "Falling this week: money is moving from Bitcoin into other coins, which usually comes before "
                "'altcoin seasons'.",
         None: "We need a few more days of readings to say where it is heading."},
    means={"high": "Rising dominance usually means a tough time for meme coins.",
           "normal": "No extra signal for meme coins.",
           "low": "Money flowing into smaller coins is the backdrop meme coins need.",
           None: "No extra signal for meme coins yet."},
    sub="share of the whole crypto market · {c} in 7 days", sub0="share of the whole crypto market",
)
TX["hr"]["dom"] = dict(
    title="Dominacija Bitcoina",
    what="Udio Bitcoina u vrijednosti cijelog kripto tržišta.",
    now={"high": "Raste ovaj tjedan: novac ide u Bitcoin i izlazi iz manjih coina, tipično kad ulagači postanu oprezni.",
         "normal": "Stabilna ovaj tjedan: nema velikog prelijevanja između Bitcoina i ostalih coina.",
         "low": "Pada ovaj tjedan: novac ide iz Bitcoina u druge coine, što obično dolazi prije 'altcoin sezona'.",
         None: "Treba nam još nekoliko dana očitanja da kažemo kamo ide."},
    means={"high": "Rast dominacije obično znači teško razdoblje za meme coine.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Novac koji teče u manje coine je podloga koja meme coinima treba.",
           None: "Još nema dodatnog signala za meme coine."},
    sub="udio u cijelom kripto tržištu · {c} u 7 dana", sub0="udio u cijelom kripto tržištu",
)
TX["en"]["dxy"] = dict(
    title="US dollar index",
    what="The value of the US dollar against the currencies of the main US trading partners.",
    now={"high": "The dollar has strengthened over the last month.", "normal": "The dollar has been roughly steady "
         "over the last month.", "low": "The dollar has weakened over the last month."},
    means={"high": "A strong dollar usually drains money from risky assets such as crypto.",
           "normal": "No push either way.", "low": "A weaker dollar usually helps risky assets, crypto included."},
    sub="{c} in 30 days (broad index, Federal Reserve)",
)
TX["hr"]["dxy"] = dict(
    title="Indeks američkog dolara",
    what="Vrijednost američkog dolara prema valutama glavnih trgovinskih partnera SAD-a.",
    now={"high": "Dolar je zadnjih mjesec dana ojačao.", "normal": "Dolar je zadnjih mjesec dana otprilike stabilan.",
         "low": "Dolar je zadnjih mjesec dana oslabio."},
    means={"high": "Jak dolar obično izvlači novac iz rizične imovine poput kripta.",
           "normal": "Nema pritiska ni na jednu stranu.",
           "low": "Slabiji dolar obično pomaže rizičnoj imovini, pa i kriptu."},
    sub="{c} u 30 dana (široki indeks, Federal Reserve)",
)
TX["en"]["us10y"] = dict(
    title="US 10-year yield",
    what="The interest rate the US government pays to borrow for 10 years; a benchmark for the price of money "
         "worldwide.",
    now={"high": "Yields went up over the last month: money is getting more expensive.",
         "normal": "Roughly steady over the last month.", "low": "Yields went down over the last month: money is "
         "getting cheaper."},
    means={"high": "When safe bonds pay more, fewer investors take risks on crypto.", "normal": "No push either way.",
           "low": "Cheaper money tends to flow into riskier assets, crypto included."},
    sub="{c} in 30 days",
)
TX["hr"]["us10y"] = dict(
    title="Prinos na 10-godišnje obveznice SAD-a",
    what="Kamata koju američka država plaća kad posuđuje na 10 godina; mjerilo cijene novca u cijelom svijetu.",
    now={"high": "Prinosi su zadnjih mjesec dana porasli: novac poskupljuje.", "normal": "Zadnjih mjesec dana "
         "otprilike stabilno.", "low": "Prinosi su zadnjih mjesec dana pali: novac pojeftinjuje."},
    means={"high": "Kad sigurne obveznice plaćaju više, manje ulagača riskira u kriptu.",
           "normal": "Nema pritiska ni na jednu stranu.",
           "low": "Jeftiniji novac obično teče u rizičniju imovinu, pa i u kripto."},
    sub="{c} u 30 dana",
)
TX["en"]["spx"] = dict(
    title="S&P 500",
    what="The stock index of the 500 biggest US companies; it shows whether big investors are in the mood for risk.",
    now={"high": "Stocks rose over the last month: investors are taking risk.", "normal": "Stocks moved sideways over "
         "the last month.", "low": "Stocks fell over the last month: investors are cautious."},
    means={"high": "Crypto often moves with stocks; a rising stock market is a tailwind.",
           "normal": "No push either way.", "low": "When stocks fall, crypto usually falls with them, and meme coins "
           "fall more."},
    sub="{c} in 30 days",
)
TX["hr"]["spx"] = dict(
    title="S&P 500",
    what="Dionički indeks 500 najvećih američkih tvrtki; pokazuje jesu li veliki ulagači raspoloženi za rizik.",
    now={"high": "Dionice su zadnjih mjesec dana porasle: ulagači preuzimaju rizik.", "normal": "Dionice su se zadnjih "
         "mjesec dana kretale postrance.", "low": "Dionice su zadnjih mjesec dana pale: ulagači su oprezni."},
    means={"high": "Kripto se često kreće s dionicama; rastuće dioničko tržište je vjetar u leđa.",
           "normal": "Nema pritiska ni na jednu stranu.",
           "low": "Kad dionice padaju, kripto obično pada s njima, a meme coini još više."},
    sub="{c} u 30 dana",
)
TX["en"]["ff"] = dict(
    title="US Fed interest rate",
    what="The base interest rate of the US central bank.",
    now={"low": "The Fed has cut rates in recent months.", "normal": "The Fed has held rates steady in recent months.",
         "high": "The Fed has raised rates in recent months."},
    means={"low": "Lower rates usually help crypto over time.", "normal": "No change in the backdrop.",
           "high": "Higher rates usually weigh on crypto."},
    sub="{c} in 90 days",
)
TX["hr"]["ff"] = dict(
    title="Kamatna stopa Feda",
    what="Osnovna kamatna stopa američke središnje banke.",
    now={"low": "Fed je zadnjih mjeseci spustio kamate.", "normal": "Fed je zadnjih mjeseci držao kamate na istoj "
         "razini.", "high": "Fed je zadnjih mjeseci podigao kamate."},
    means={"low": "Niže kamate s vremenom obično pomažu kriptu.", "normal": "Podloga se ne mijenja.",
           "high": "Više kamate obično opterećuju kripto."},
    sub="{c} u 90 dana",
)
NOHIST = {"en": "We are still building this indicator's history; the comparison with past days appears after more "
                "readings.",
          "hr": "Povijest ovog pokazatelja još skupljamo; usporedba s prošlim danima pojavit će se nakon više očitanja."}

# reasons for the summary: (card key, level) -> phrase
REASON = {
    "en": {("funding", "high"): "funding on Bitcoin is higher than on most days this month",
           ("funding", "neg"): "funding on Bitcoin is below zero",
           ("funding", "low"): "few traders are paying for leveraged bets on a rise",
           ("memes", "high"): "several meme coins show crowded leveraged longs",
           ("oi", "high"): "more money is bet with leverage than usual",
           ("oi", "low"): "leveraged bets have been closed or wiped out",
           ("ls", "high"): "most small traders are betting on a rise",
           ("ls", "low"): "small traders are unusually bearish",
           ("liq", "long"): "many leveraged buyers were force-closed in the last 24 hours",
           ("fng", "low"): "the Fear & Greed index shows fear",
           ("fng", "high"): "the Fear & Greed index shows greed",
           ("dxy", "high"): "the US dollar has strengthened",
           ("us10y", "high"): "US bond yields have risen",
           ("spx", "low"): "US stocks have fallen",
           ("dom", "high"): "money is moving into Bitcoin and out of smaller coins",
           ("stable", "low"): "stablecoin supply is shrinking",
           ("cbp", "low"): "US investors are selling Bitcoin"},
    "hr": {("funding", "high"): "funding na Bitcoinu je viši nego većinu dana ovaj mjesec",
           ("funding", "neg"): "funding na Bitcoinu je ispod nule",
           ("funding", "low"): "malo tko plaća za klađenje na rast posuđenim novcem",
           ("memes", "high"): "nekoliko meme coina ima prenapučene longove s polugom",
           ("oi", "high"): "polugom je uloženo više novca nego inače",
           ("oi", "low"): "oklade s polugom su zatvorene ili izbrisane",
           ("ls", "high"): "većina malih tradera se kladi na rast",
           ("ls", "low"): "mali traderi su neuobičajeno pesimistični",
           ("liq", "long"): "u zadnja 24 sata prisilno su zatvoreni mnogi kupci s polugom",
           ("fng", "low"): "indeks straha i pohlepe pokazuje strah",
           ("fng", "high"): "indeks straha i pohlepe pokazuje pohlepu",
           ("dxy", "high"): "američki dolar je ojačao",
           ("us10y", "high"): "prinosi američkih obveznica su porasli",
           ("spx", "low"): "američke dionice su pale",
           ("dom", "high"): "novac ide u Bitcoin i izlazi iz manjih coina",
           ("stable", "low"): "ponuda stablecoina se smanjuje",
           ("cbp", "low"): "američki ulagači prodaju Bitcoin"},
}
# state -> [(card key, level, weight)]
STATE_RULES = {
    "washed": [("fng", "low", 2), ("liq", "long", 2), ("funding", "neg", 1), ("funding", "low", 1), ("oi", "low", 1),
               ("ls", "low", 1)],
    "overheated": [("funding", "high", 2), ("memes", "high", 1), ("ls", "high", 1), ("oi", "high", 1),
                   ("fng", "high", 1)],
    "riskoff": [("dxy", "high", 1), ("us10y", "high", 1), ("spx", "low", 1), ("dom", "high", 1), ("stable", "low", 1),
                ("cbp", "low", 1)],
}
STATE_ORDER = ("washed", "overheated", "riskoff")
STATE = {
    "en": {"calm": ("Calm", "No strong warning sign: leverage, mood and traditional markets are within their usual "
                            "range.",
                    "Meme coins move mostly on their own news and volume; the usual care applies."),
           "overheated": ("Overheated leverage", "Many traders are betting on a rise with borrowed money. Such crowded "
                          "positions often end with a sharp drop.",
                          "For meme coins this is the riskiest backdrop: a wipe-out of leverage hits them hardest."),
           "washed": ("Fear, leverage washed out", "Fear dominates and many leveraged bets have been wiped out. Bottoms "
                      "often form in such moments, but falling prices can also keep falling.",
                      "For meme coins: forced selling is mostly behind us, but wait for buyers to come back before "
                      "trusting a bounce."),
           "riskoff": ("Risk-off from traditional markets", "The pressure comes from outside crypto: the dollar, bond "
                       "yields or stocks are moving against risky assets.",
                       "For meme coins: when big investors cut risk, the smallest and riskiest coins lose most.")},
    "hr": {"calm": ("Mirno", "Nema jakog znaka upozorenja: poluga, raspoloženje i tradicionalna tržišta su u "
                             "uobičajenim granicama.",
                    "Meme coini se kreću uglavnom po vlastitim vijestima i volumenu; vrijedi uobičajeni oprez."),
           "overheated": ("Pregrijana poluga", "Mnogi traderi se posuđenim novcem klade na rast. Takve prenapučene "
                          "pozicije često završe naglim padom.",
                          "Za meme coine je ovo najrizičnija podloga: brisanje poluge njih najjače pogađa."),
           "washed": ("Strah, poluga očišćena", "Vlada strah i mnoge oklade s polugom su izbrisane. U takvim "
                      "trenucima često nastaje dno, ali cijena koja pada može i dalje padati.",
                      "Za meme coine: prisilna prodaja je uglavnom iza nas, ali pričekajte povratak kupaca prije nego "
                      "povjerujete odbijanju."),
           "riskoff": ("Bijeg od rizika na tradicionalnim tržištima", "Pritisak dolazi izvan kripta: dolar, prinosi "
                       "obveznica ili dionice idu protiv rizične imovine.",
                       "Za meme coine: kad veliki ulagači smanjuju rizik, najmanji i najrizičniji coini gube najviše.")},
}


# ---------- cards -------------------------------------------------------------------------------------------------------

def _card(key, lang, value, sub, spark, lv, now_txt, means_txt, **extra):
    return {"key": key, "title": TX[lang][key]["title"], "value": value, "sub": sub, "spark": spark, "level": lv,
            "what": TX[lang][key]["what"], "now": now_txt, "means": means_txt, **extra}


def _avg(d):
    vals = [v for v in d.values() if v is not None]
    return sum(vals) / len(vals) if vals else None


def _fund_level(cur, hist_vals):
    if cur is None:
        return None, 0
    if cur < 0:
        return "neg", 0
    r = rank(cur, hist_vals)
    if r is not None:
        return level(r), 1
    return ("high" if cur > ABS_FUND[1] else "low" if cur < ABS_FUND[0] else "normal"), 0


def card_funding(M, lang):
    f = M.get("funding") or {}
    btc, sol = f.get("BTC") or {}, f.get("SOL") or {}
    if not btc:
        return None
    t = TX[lang]["funding"]
    hist = M.get("funding_hist") or {}
    hb = last_days(hist.get("BTC") or [], 30)
    cur = btc.get("okx", _avg(btc)) if btc.get("okx") is not None else _avg(btc)
    lv, ranked = _fund_level(cur, [v for _t, v in hb])
    if ranked:
        cmp = ("than on most days " if lang == "en" else "nego većinu dana ") + period(span_days(hb), lang)
    else:
        cmp = "than usual" if lang == "en" else "nego inače"
    now_txt = t["now"][lv].format(cmp=cmp)
    hs = last_days(hist.get("SOL") or [], 30)
    scur = sol.get("okx") if sol.get("okx") is not None else _avg(sol)
    slv, _r = _fund_level(scur, [v for _t, v in hs])
    if slv:
        now_txt += " " + t["sol"][slv]
    rows = [(EX_NAME[e], btc.get(e), sol.get(e)) for e in EXCHANGES if btc.get(e) is not None or sol.get(e) is not None]
    return _card("funding", lang, pct(_avg(btc), lang, 4), t["sub"], [v for _t, v in hb], lv, now_txt,
                 t["means"][lv], rows=rows, sol_level=slv)


def meme_heat(fh):
    if fh is None:
        return None
    return "hot" if fh >= MEME_HOT else "warm" if fh >= MEME_WARM else "neg" if fh <= MEME_NEG else "calm"


def card_memes(M, lang):
    mm = M.get("memes") or {}
    rows = []
    for k, v in mm.items():
        if v.get("funding_h") is None or not v.get("oi_usd"):
            continue
        prev = v.get("oi_prev")
        rows.append({"coin": MEME_NAME.get(k, k), "f8": v["funding_h"] * 8, "heat": meme_heat(v["funding_h"]),
                     "oi": v["oi_usd"], "oi_chg": (v["oi_usd"] / prev - 1) if prev else None, "chg24": v.get("chg24")})
    if len(rows) < 3:
        return None
    rows.sort(key=lambda r: -r["oi"])
    t = TX[lang]["memes"]
    hot = [r["coin"] for r in rows if r["heat"] == "hot"]
    neg = [r["coin"] for r in rows if r["heat"] == "neg"]
    m = len(rows)
    if len(hot) >= 3 and len(hot) >= len(neg):
        lv, names = "high", hot
    elif len(neg) >= 3:
        lv, names = "neg", neg
    else:
        lv, names = "normal", []
    now_txt = _f(t["now"][lv], n=len(names), m=m, names=", ".join(names[:5])) if names else t["now"]["normal"]
    n = len(names) if names else sum(1 for r in rows if r["heat"] in ("calm", "warm"))
    return _card("memes", lang, f"{n} / {m}", t["sub"][lv], [], lv, now_txt, t["means"][lv], rows=rows,
                 legend=t["legend"], cols=t["cols"], hot=hot, neg=neg)


def card_oi(M, lang):
    hist = (M.get("oi_hist") or {}).get("BTC") or []
    now_oi = (M.get("oi_now") or {}).get("BTC") or {}
    if not hist and not now_oi:
        return None
    t = TX[lang]["oi"]
    h30 = last_days(hist, 30)
    cur = h30[-1][1] if h30 else None
    r = rank(cur, [v for _t, v in h30[:-1]])
    lv = level(r)
    c7 = chg_over(hist, 7)
    total = sum(now_oi.values()) if now_oi else cur
    if lv:
        now_txt, means = _f(t["now"][lv], p=period(span_days(h30), lang), c=pct(c7, lang, 0)), t["means"][lv]
    else:
        now_txt, means = NOHIST[lang], t["means"]["normal"]
    sub = t["sub"] if len(now_oi) >= 3 else ", ".join(EX_NAME[e] for e in EXCHANGES if e in now_oi) or "OKX"
    return _card("oi", lang, usd(total, lang), sub, [v for _t, v in h30], lv, now_txt, means)


def card_ls(M, lang):
    ls = last_days(M.get("ls") or [], 30)
    if not ls:
        return None
    t = TX[lang]["ls"]
    cur = ls[-1][1]
    lv = level(rank(cur, [v for _t, v in ls[:-1]]))
    now_txt = _f(t["now"][lv], p=period(span_days(ls), lang)) if lv else NOHIST[lang]
    sub = t["sub"]
    bl = M.get("ls_binance") or []
    if bl:
        sub += f" · Binance {plain(bl[-1][1], lang, 2)}"
    return _card("ls", lang, plain(cur, lang, 2), sub, [v for _t, v in ls], lv, now_txt,
                 t["means"][lv or "normal"])


def card_liq(M, lang):
    lq = M.get("liq") or {}
    h = lq.get("h24") or {}
    hours = h.get("hours")
    tot = (h.get("long") or 0.0) + (h.get("short") or 0.0)
    if not hours or hours < 1:
        return None
    t = TX[lang]["liq"]
    share = (h.get("long") or 0.0) / tot if tot else None
    side = None if share is None else "long" if share >= 0.65 else "short" if share <= 0.35 else "both"
    days = lq.get("days") or []
    lv = None
    if len(days) >= 5 and hours >= 23:
        vals = [v for _d, v in days]
        r = sum(1 for v in vals if v < tot) / len(vals)
        lv = level(r)
    parts = []
    if lv:
        parts.append(_f(t["size"][lv], p=period(span_days(days), lang)))
    if side:
        parts.append(t["side"][side])
    if not parts:
        parts.append(NOHIST[lang])
    sub = _f(t["sub"], l=usd(h.get("long"), lang), s=usd(h.get("short"), lang))
    if hours < 23:
        sub += " · " + _f(t["partial"], h=hours_txt(int(hours), lang))
    washed = side == "long" and lv in ("high", None) and hours >= 12
    means = t["means"]["long" if washed else "short" if side == "short" else "both"]
    return _card("liq", lang, usd(tot, lang), sub, [v for _d, v in days], lv, " ".join(parts), means, side=side,
                 washed=washed)


def card_cbp(M, lang):
    c = M.get("cbp") or {}
    cur = c.get("now")
    if cur is None:
        return None
    t = TX[lang]["cbp"]
    hist = last_days(c.get("hist") or [], 30)
    lv = level(rank(cur, [v for _t, v in hist]))
    if lv == "high" and cur <= 0:
        lv = "normal"
    if lv == "low" and cur >= 0:
        lv = "normal"
    now_txt = _f(t["now"][lv], p=period(span_days(hist), lang)) if lv else NOHIST[lang]
    return _card("cbp", lang, pct(cur, lang, 3), t["sub"], [v for _t, v in hist] + [cur], lv, now_txt,
                 t["means"][lv or "normal"])


def card_dvol(M, lang):
    dv = M.get("dvol") or {}
    hist = dv.get("hist") or []
    if not hist:
        return None
    t = TX[lang]["dvol"]
    cur = hist[-1][1]
    lv = level(rank(cur, [v for _t, v in hist[:-1]]))
    parts = [_f(t["now"][lv], p=period(span_days(hist), lang)) if lv else NOHIST[lang]]
    pc = dv.get("putcall")
    if pc is not None:
        parts.append(t["pc"]["puts" if pc > 1.0 else "calls" if pc < 0.6 else "even"])
    sub = _f(t["sub"], pc=plain(pc, lang, 2)) if pc is not None else ""
    return _card("dvol", lang, plain(cur, lang, 1), sub, [v for _t, v in last_days(hist, 30)], lv, " ".join(parts),
                 t["means"][lv or "normal"])


def _stable_level(c):
    if c is None:
        return None
    return "high" if c >= 0.02 else "low" if c <= -0.005 else "normal"


def card_stable(M, lang):
    s = M.get("stable") or {}
    tot = s.get("total") or []
    if len(tot) < 2:
        return None
    t = TX[lang]["stable"]
    c = chg_over(tot, 30)
    lv = _stable_level(c)
    sol = s.get("solana") or []
    cs = chg_over(sol, 30) if sol else None
    parts = [t["now"][lv] if lv else NOHIST[lang]]
    if _stable_level(cs):
        parts.append(t["sol"][_stable_level(cs)])
    sub = _f(t["sub"], c=pct(c, lang, 1), s=usd(sol[-1][1], lang) if sol else "–", cs=pct(cs, lang, 1))
    return _card("stable", lang, usd(tot[-1][1], lang), sub, [v for _t, v in last_days(tot, 30)], lv,
                 " ".join(parts), t["means"][lv or "normal"])


def card_fng(M, lang):
    fg = M.get("fng") or []
    if not fg:
        return None
    t = TX[lang]["fng"]
    _d, v, lb = fg[-1]
    lv = "low" if v <= 25 else "high" if v >= 75 else "normal"
    label = t["labels"].get(lb, lb or "")
    return _card("fng", lang, f"{v:.0f}", label, [x[1] for x in fg[-30:]], lv, t["now"][lv], t["means"][lv])


def card_dom(M, lang):
    d = M.get("dom") or {}
    if d.get("now") is None:
        return None
    t = TX[lang]["dom"]
    hist = d.get("hist") or []
    lv = None
    ch = None
    if span_days(hist) >= 5:
        ch = diff_over(hist, 7) if span_days(hist) >= 7 else hist[-1][1] - hist[0][1]
        lv = None if ch is None else "high" if ch >= 1.0 else "low" if ch <= -1.0 else "normal"
    sub = _f(t["sub"], c=pp(ch, lang, 1)) if ch is not None else t["sub0"]
    val = (f"{num(d['now'], lang, 1)} %" if lang == "hr" else f"{d['now']:.1f}%")
    return _card("dom", lang, val, sub, [v for _t, v in hist], lv, t["now"][lv], t["means"][lv])


def card_fred(M, lang, key):
    sid = {"dxy": "DTWEXBGS", "us10y": "DGS10", "spx": "SP500", "ff": "DFF"}[key]
    s = (M.get("fred") or {}).get(sid) or []
    if len(s) < 5:
        return None
    t = TX[lang][key]
    cur = s[-1][1]
    if key in ("us10y", "ff"):
        ch = diff_over(s, 90 if key == "ff" else 30)
        cut = 0.2
        lv = None if ch is None else "high" if ch >= cut else "low" if ch <= -cut else "normal"
        sub = _f(t["sub"], c=pp(ch, lang))
        val = (f"{num(cur, lang, 2)} %" if lang == "hr" else f"{cur:.2f}%")
    else:
        ch = chg_over(s, 30)
        cut = 0.015 if key == "dxy" else 0.03
        lv = None if ch is None else "high" if ch >= cut else "low" if ch <= -cut else "normal"
        sub = _f(t["sub"], c=pct(ch, lang, 1))
        val = plain(cur, lang, 0 if key == "spx" else 1)
    if lv is None:
        return None
    return _card(key, lang, val, sub, [v for _t, v in last_days(s, 30 if key != "ff" else 90)], lv, t["now"][lv],
                 t["means"][lv])


GROUPS = (("lev", ("funding", "oi", "ls", "liq", "memes")), ("flow", ("cbp", "stable", "dom")),
          ("mood", ("fng", "dvol")), ("tradfi", ("dxy", "us10y", "spx", "ff")))


def cards(M, lang):
    """{key: card} for every indicator with fresh data (a missing one has no key)."""
    lang = "hr" if lang == "hr" else "en"
    fns = {"funding": card_funding, "memes": card_memes, "oi": card_oi, "ls": card_ls, "liq": card_liq,
           "cbp": card_cbp, "dvol": card_dvol, "stable": card_stable, "fng": card_fng, "dom": card_dom}
    out = {}
    for k, fn in fns.items():
        try:
            c = fn(M, lang)
        except Exception as e:  # noqa: BLE001 - one bad card never takes the page down
            print(f"makro situacija: kartica {k}: {type(e).__name__}: {e}"[:200], flush=True)
            c = None
        if c:
            out[k] = c
    for k in ("dxy", "us10y", "spx", "ff"):
        try:
            c = card_fred(M, lang, k)
        except Exception as e:  # noqa: BLE001
            print(f"makro situacija: kartica {k}: {type(e).__name__}: {e}"[:200], flush=True)
            c = None
        if c:
            out[k] = c
    return out


def _hit(cs, key, lv):
    c = cs.get(key)
    if not c:
        return False
    if key == "liq":
        return lv == "long" and bool(c.get("washed"))
    return c.get("level") == lv


def summary(M, lang, cs=None):
    """{"state", "label", "text", "reasons": [phrase], "paragraph"}, None without enough cards (fewer than 3)."""
    lang = "hr" if lang == "hr" else "en"
    cs = cs if cs is not None else cards(M, lang)
    if len(cs) < 3:
        return None
    scores = {}
    for st in STATE_ORDER:
        hits = [(w, k, lv) for k, lv, w in STATE_RULES[st] if _hit(cs, k, lv)]
        scores[st] = (sum(w for w, _k, _l in hits), sorted(hits, key=lambda x: -x[0]))
    best = max(STATE_ORDER, key=lambda s: (scores[s][0], -STATE_ORDER.index(s)))
    state = best if scores[best][0] >= 2 else "calm"
    reasons = [REASON[lang][(k, lv)] for _w, k, lv in scores[state][1] if (k, lv) in REASON[lang]][:3] \
        if state != "calm" else []
    label, text, memes = STATE[lang][state]
    para = []
    b = M.get("btc") or {}
    if b.get("price") and b.get("chg24") is not None:
        ch = b["chg24"]
        if lang == "en":
            para.append(f"Bitcoin is at {price(b['price'], lang)}, {pct(abs(ch), lang, 1, False)} "
                        f"{'lower' if ch < 0 else 'higher'} than 24 hours ago.")
        else:
            para.append(f"Bitcoin je na {price(b['price'], lang)}, {pct(abs(ch), lang, 1, False)} "
                        f"{'niže' if ch < 0 else 'više'} nego prije 24 sata.")
    para.append(text)
    if reasons:
        para.append(("Main reasons: " if lang == "en" else "Glavni razlozi: ") + "; ".join(reasons) + ".")
    else:
        calm = [c for c in ("funding", "fng", "oi") if c in cs]
        if calm:
            para.append(cs[calm[0]]["now"])
    para.append(memes)
    short = [x for x in para if not x.startswith(("Main reasons: ", "Glavni razlozi: "))]
    return {"state": state, "label": label, "text": text, "reasons": reasons, "paragraph": " ".join(para),
            "short": " ".join(short)}


def load(now=None):
    """(M, cards, summary) per language, cached 5 min in memory (the page reads this)."""
    now = now or time.time()
    if _C["v"] is not None and time.monotonic() - _C["t"] < CACHE_S:
        return _C["v"]
    M = snapshot(now)
    v = {"M": M}
    for lang in ("en", "hr"):
        cs = cards(M, lang)
        v[lang] = (cs, summary(M, lang, cs))
    _C.update(t=time.monotonic(), v=v)
    return v


CACHE_S = int(os.environ.get("MAKRO_SIT_CACHE_S", "300"))
_C = {"t": 0.0, "v": None}


def dump(lang="en"):
    """Debug: the cards and the summary as JSON (python3 -m makrosit.tumac)."""
    M = snapshot()
    cs = cards(M, lang)
    return json.dumps({"summary": summary(M, lang, cs), "cards": cs}, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    print(dump(sys.argv[1] if len(sys.argv) > 1 else "en"))
