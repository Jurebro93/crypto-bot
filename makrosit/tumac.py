"""Plain-language interpretation of the macro situation (4.12.2026., vlasnik: "najbitnija je interpretacija, jer većina
korisnika koji vide heat map ili funding rate ne zna što to znači"; 5.12. redizajn: "sve prikazano u grafovima,
jednostavno i interpretirani podaci").

snapshot()  reads the stored rows (makrosit/collect.py, market.db for Fear & Greed) into one plain dict M; only fresh
            sources (newest good row no older than 2x its refresh) go in, a stale or missing one is listed apart. The
            one-off backfill row ("povijest") and the hourly rows are merged into daily series for the charts.
cards(M)    one card per indicator: the current value, chart data (line / bars / columns / stacked bar / scale), a
            one-line reading of the CURRENT value itself, and the explainer (what it is / what it says now / what it
            means for you). A comparison with the indicator's own past ("higher than on most days this month") is
            added only once enough history exists; until then the card says the history is still being collected.
            Each card also says which day its number is from (card_asof); a card without a reading is not built.
summary(M)  the overall state (calm / overheated leverage / fear and washed out / risk-off from traditional markets),
            2-3 reasons in everyday words and the "today in one paragraph" text

Owner rule (CLAUDE.md 27.11.): users see the result and 2-3 reasons, never our weights, thresholds or formulas. The
cut-offs below (LV, ABS_FUND, MEME_*) stay in the code and never reach the page.
"""
import json
import math
import os
import sqlite3
import time

H, D = 3600, 86400
MIN_HIST = 10           # points of history before a value is ranked against it
LV = (0.2, 0.8)         # rank <= low -> low, >= high -> high
HL_BASE = 0.0000125     # Hyperliquid's resting hourly funding (interest part)
MEME_HOT, MEME_WARM, MEME_NEG = 2.4 * HL_BASE, 1.08 * HL_BASE, -0.000001
ABS_FUND = (0.00002, 0.00025)   # per 8 h: above high = elevated (the current value read on its own)
EXCHANGES = ("binance", "bybit", "okx", "hyperliquid")
EX_NAME = {"binance": "Binance", "bybit": "Bybit", "okx": "OKX", "hyperliquid": "Hyperliquid"}
MEME_NAME = {"kBONK": "BONK", "kPEPE": "PEPE"}
MAJORS = ("BTC", "ETH", "SOL")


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


def merge_daily(*series):
    """Daily series merged by UTC day (a later argument wins on the same day), oldest first."""
    out = {}
    for s in series:
        for t, v in s or []:
            if v is not None:
                out[int(t) // D * D] = v
    return sorted(out.items())


def _since(con, src):
    r = con.execute("SELECT MIN(ts) FROM snap WHERE src=? AND ok=1", (src,)).fetchone()
    return r[0] if r and r[0] else None


def snapshot(now=None, path=None, market_path=None):
    """M: the fresh stored data (see the module text); {"status": {}} when there is no database yet."""
    from makrosit import collect as C
    now = int(now or time.time())
    con = C.ro(path)
    M = {"now": now, "fng": _fng(market_path, now)}
    if con is None:
        M["status"] = {}
        M["no_db"] = True
        return M
    try:
        try:
            st = C.status(con, now)
        except sqlite3.Error:   # an empty file (start.sh touches it before the first pass): no tables yet
            M["status"] = {}
            M["no_db"] = True
            return M
        M["status"] = st

        def fresh(src):
            if st.get(src, {}).get("stale", True):
                return None
            return C.latest(con, src)[1]
        bn, by, okx, hl = fresh("binance"), fresh("bybit"), fresh("okx"), fresh("hyperliquid")
        bf = C.latest(con, "povijest")[1] or {}            # the one-off backfill: history, never "late"
        cgd = fresh("cg_deriv") or {}
        fund = {c: {} for c in MAJORS}
        oi = {c: {} for c in C.COINS}
        for c in MAJORS:
            if bn and (bn.get("funding") or {}).get(c) is not None:
                fund[c]["binance"] = bn["funding"][c]
            elif (cgd.get("binance") or {}).get(c):
                fund[c]["binance"] = cgd["binance"][c].get("funding")
            if c in C.COINS:
                if bn and (bn.get("funding") or {}).get(c) is not None:
                    s = (bn.get("oi") or {}).get(c) or []
                    if s:
                        oi[c]["binance"] = s[-1][1]
                elif (cgd.get("binance") or {}).get(c):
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
                if c in C.COINS:
                    oi[c]["hyperliquid"] = hl[c].get("oi_usd")
        M["funding"] = {c: {k: v for k, v in d.items() if v is not None} for c, d in fund.items()}
        M["oi_now"] = {c: {k: v for k, v in d.items() if v is not None} for c, d in oi.items()}
        # daily funding history per 8 h: OKX settlements, Binance (backfill + hourly readings), Hyperliquid
        fh = C.latest(con, "okx_fhist")[1] or {}
        since30 = now - 32 * D
        fd = {}
        for c in C.COINS:
            okx_d = C.daily_mean(p for p in fh.get(c) or [] if p[0] >= since30)
            bn_d = merge_daily((bf.get("bn_fund") or {}).get(c),
                               C.daily_mean(C.field_series(con, "binance", ("funding", c), since30)))
            fd[c] = okx_d if len(okx_d) >= len(bn_d) else bn_d
        M["funding_hist"] = {c: fh.get(c) or [] for c in C.COINS}   # the raw settlements (ranked against)
        M["funding_daily"] = fd
        # per coin: Hyperliquid (one venue for every coin, so they compare) with Binance for the majors
        hl_rows = {}   # hourly Hyperliquid funding per coin, read in one pass over its rows (not once per coin)
        for ts, data in con.execute("SELECT ts, data FROM snap WHERE src='hyperliquid' AND ok=1 AND ts >= ?",
                                    (since30,)):
            try:
                d = json.loads(data)
            except (ValueError, TypeError):
                continue
            for c, v in d.items():
                if isinstance(v, dict) and isinstance(v.get("funding_h"), (int, float)):
                    hl_rows.setdefault(c, []).append((ts, v["funding_h"]))
        coins = {}
        for c in MAJORS + C.MEMES:
            v = (hl or {}).get(c) or {}
            f = {}
            if v.get("funding_h") is not None:
                f["hyperliquid"] = v["funding_h"] * 8
            if c in MAJORS:
                f.update({k: x for k, x in fund[c].items() if k != "hyperliquid"})
            if not f:
                continue
            hist = merge_daily([(t, x * 8) for t, x in (bf.get("hl_fund") or {}).get(c) or []],
                               [(t, x * 8) for t, x in C.daily_mean(hl_rows.get(c) or [])])
            coins[c] = {"f8": sum(f.values()) / len(f), "venues": f, "hist": hist[:-1] if hist else []}
        M["coins"] = coins
        if okx:
            M["oi_hist"] = {c: (okx.get("oi") or {}).get(c) or [] for c in C.COINS}
            M["ls"] = okx.get("ls") or []
        bn_oi = merge_daily((bf.get("bn_oi") or {}).get("BTC"), ((bn or {}).get("oi") or {}).get("BTC"))
        if bn_oi:
            M["oi_hist_binance"] = bn_oi
        bls = merge_daily(bf.get("bn_ls"), (bn or {}).get("ls"))
        if bn and bls:
            M["ls_binance"] = bls
        if hl:
            M["btc"] = {"price": (hl.get("BTC") or {}).get("mark"), "chg24": (hl.get("BTC") or {}).get("chg24")}
            M["sol"] = {"price": (hl.get("SOL") or {}).get("mark"), "chg24": (hl.get("SOL") or {}).get("chg24")}
            M["eth"] = {"price": (hl.get("ETH") or {}).get("mark"), "chg24": (hl.get("ETH") or {}).get("chg24")}
            prev = C.near(con, "hyperliquid", now - 24 * H) or {}
            M["memes"] = {k: {**v, "oi_prev": (prev.get(k) or {}).get("oi_usd")} for k, v in hl.items()
                          if k in C.MEMES}
        if not st.get("okx_liq", {}).get("stale", True):
            M["liq"] = C.liq_sums(con, now)
        try:   # every exchange heard (OKX pages + the Binance / Bybit websockets, makrosit/wsliq.py)
            lx = C.liq_multi(con, now)
            fresh_ws = any(v > 0 for k, v in lx["cov"].items() if k != "okx")
            if fresh_ws or "liq" in M:
                if not fresh_ws:
                    lx = {**lx, "cov": {k: v for k, v in lx["cov"].items() if k == "okx"}}
                M["liqx"] = lx
        except sqlite3.Error:
            pass
        cb = fresh("coinbase")
        if cb:
            readings = C.daily_mean(C.field_series(con, "coinbase", ("premium",), since30))
            M["cbp"] = {"now": cb.get("premium"),
                        "hist": merge_daily(bf.get("cbp"), cb.get("hist"), readings[:-1]),
                        "since": _since(con, "coinbase")}
        g = fresh("cg_global")
        if g:
            M["dom"] = {"now": g.get("btc_dom"), "mcap": g.get("mcap"), "mcap_chg24": g.get("mcap_chg24"),
                        "hist": C.field_series(con, "cg_global", ("btc_dom",), now - 30 * D),
                        "since": _since(con, "cg_global")}
        de = fresh("deribit")
        if de:
            M["dvol"] = {"hist": de.get("dvol") or [], "putcall": de.get("putcall"), "maxpain": de.get("maxpain") or {}}
        kt = fresh("hl_kitovi")
        if kt:
            # 8.12. (revizija 7.12.): read every 6 h, so the card says when: the time of the reading itself
            M["kitovi"] = dict(kt, ts=C.latest(con, "hl_kitovi")[0])
        zd = fresh("zidovi")
        if zd:
            M["zidovi"] = zd
            try:   # 25.12.: buy against sell orders near the price, per exchange (its own table)
                from makrosit import zidovi
                kb = zidovi.stored_balance(con)
                if kb and now - kb["ts"] < 3 * H:
                    M["knjige"] = kb
            except sqlite3.Error:
                pass
        if fresh("signali"):   # 25.12.: signs on the chart and volume by price (makrosit/signali.py)
            from makrosit import signali
            try:
                M["signali"] = signali.stored(con)
            except (sqlite3.Error, ValueError):
                pass
        try:   # 25.12.: the 30 largest coins (makrosit/top30.py); the state carries its own time
            from makrosit import top30
            M["top30"] = top30.stored(con, now)
        except (sqlite3.Error, ValueError):
            pass
        kr = fresh("korel")
        if kr:
            M["korel"] = kr
        if fresh("likv"):   # 17.12.: the liquidation heat map (makrosit/likvkarta.py), the maps themselves in kv
            from makrosit import likvkarta
            try:
                M["likv"] = likvkarta.stored_map(con)
            except sqlite3.Error:
                pass
        lt = C.latest(con, "likv_test")[1]   # nightly; its history never goes stale in a day
        if lt:
            M["likv_test"] = lt
        nv = C.latest(con, "novac")[1]       # monthly numbers: the last good reading, whatever its age
        if nv:
            M["novac"] = nv
        ob = C.latest(con, "odbijanje")[1]   # 18.12.: nightly, years of history: the last good run
        if ob:
            M["odb"] = ob
        sb = fresh("stable")
        if sb:
            M["stable"] = sb
        fr = fresh("fred")
        if fr:
            M["fred"] = {k: v for k, v in fr.items() if not k.startswith("_")}
            if fr.get("_dolar"):   # 6.12.: the dollar from the ECB EUR/USD rate (a proxy), labelled as such
                M["fred_dolar"] = fr["_dolar"]
        M["updated"] = max((v["ok_ts"] for k, v in st.items() if k != "zakljucak" and v.get("ok_ts") and not v.get("stale")),
                           default=None)   # zakljucak reads no market source, its row is no news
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
# per card: title, what, cur (the current value read on its own), hist (the comparison with its own past, only with
# enough history; {p} = the window in words), means (what it means for you), cap (chart captions)
TX = {"en": {}, "hr": {}}
TX["en"]["funding"] = dict(
    title="Funding rate: Bitcoin and Solana",
    what="Perpetual futures never expire, so every few hours one side pays the other a small fee that keeps the futures "
         "price close to the real price. When it is positive, traders betting on a rise (longs) pay those betting on "
         "a fall (shorts); when it is negative, shorts pay longs. It shows which side is more crowded.",
    cur={"hot": "Positive and elevated: longs pay shorts. Many traders hold leveraged bets on a rise, and crowded longs "
                "are more often pushed down and liquidated (a long squeeze).",
         "pos": "Positive but small: longs pay shorts a modest fee. Leverage leans slightly towards a rise but is not "
                "stretched.",
         "neg": "Negative: shorts pay longs. More traders bet on a fall with leverage; if the price turns up, their "
                "forced buying can potentially lift it fast (a short squeeze).",
         "zero": "Around zero: neither side pays much. Leveraged bets on a rise and on a fall are roughly in "
                 "balance."},
    hist={"high": "That is higher than on most days {p}.", "normal": "That is close to its usual level {p}.",
          "low": "That is lower than on most days {p}."},
    sol={"pos": "On Solana longs pay.", "neg": "On Solana shorts pay.", "zero": "On Solana it is around zero."},
    means={"hot": "Meme coins fall hardest when crowded leverage gets wiped out: do not chase pumps and keep positions "
                  "small.",
           "pos": "No warning from leverage today: meme coins move mostly on their own news and volume.",
           "zero": "No warning from leverage today: meme coins move mostly on their own news and volume.",
           "neg": "A short squeeze can lift the whole market fast, meme coins included, but such jumps often fade just "
                  "as fast."},
    sub="average per 8 hours across exchanges",
    cap="Bitcoin, daily average per 8 hours", cap_ex="Now, per exchange (per 8 h)",
)
TX["hr"]["funding"] = dict(
    title="Funding rate: Bitcoin i Solana",
    what="Trajni futuresi nikad ne istječu, pa svakih nekoliko sati jedna strana drugoj plaća malu naknadu koja drži "
         "cijenu futuresa blizu prave cijene. Kad je pozitivan, oni koji se klade na rast (longovi) plaćaju onima koji "
         "se klade na pad (shortovima); kad je negativan, shortovi plaćaju longovima. Pokazuje koja je strana "
         "prenapučenija.",
    cur={"hot": "Pozitivan i povišen: longovi plaćaju shortovima. Mnogo tradera drži oklade na rast s polugom, a "
                "prenapučene longove cijena češće sruši i likvidira (long squeeze).",
         "pos": "Pozitivan, ali malen: longovi plaćaju shortovima sitnu naknadu. Poluga je blago nagnuta prema rastu, "
                "ali nije napeta.",
         "neg": "Negativan: shortovi plaćaju longovima. Više tradera se polugom kladi na pad; ako cijena krene gore, "
                "njihova prisilna kupnja potencijalno je može brzo podići (short squeeze).",
         "zero": "Oko nule: nijedna strana ne plaća mnogo. Oklade s polugom na rast i na pad otprilike su u "
                 "ravnoteži."},
    hist={"high": "To je više nego većinu dana {p}.", "normal": "To je blizu uobičajene razine {p}.",
          "low": "To je manje nego većinu dana {p}."},
    sol={"pos": "Na Solani plaćaju longovi.", "neg": "Na Solani plaćaju shortovi.", "zero": "Na Solani je oko nule."},
    means={"hot": "Meme coini najjače padaju kad se prenapučena poluga izbriše: ne jurite pumpe i držite manje pozicije.",
           "pos": "Poluga danas ne upozorava ni na što: meme coini se kreću uglavnom po vlastitim vijestima i volumenu.",
           "zero": "Poluga danas ne upozorava ni na što: meme coini se kreću uglavnom po vlastitim vijestima i volumenu.",
           "neg": "Short squeeze može brzo podići cijelo tržište, i meme coine, ali takvi skokovi često jednako brzo "
                  "izblijede."},
    sub="prosjek po 8 sati na burzama",
    cap="Bitcoin, dnevni prosjek po 8 sati", cap_ex="Sada, po burzi (po 8 sati)",
)
TX["en"]["fcoins"] = dict(
    title="Funding per coin: who pays whom",
    what="The same fee on the futures of single coins: Bitcoin, Ether, Solana and popular meme coins. A bar to the right "
         "means longs pay (the crowd bets on a rise); a bar to the left means shorts pay (the crowd bets on a fall).",
    line="Longs pay on {a} of {n} coins, shorts on {b}.",
    hot="Longs pay the most on {names}: the crowd there is leveraged long, so a sharp drop that liquidates them is "
        "more likely than usual.",
    neg="Shorts pay on {names}: many bet on a fall there, and good news can potentially set off a short squeeze up.",
    calm="No coin shows a crowded bet in either direction right now.",
    unusual="Higher than this coin's own recent days: {names}.",
    means={"high": "A meme coin with crowded longs can drop hard when they get liquidated; buying right after a leveraged "
                   "pump is the riskiest moment.",
           "neg": "Heavily shorted meme coins can squeeze up fast; good news hits harder than usual, but such moves "
                  "rarely last.",
           "normal": "Meme moves now come from real buyers more than from leverage, which is healthier."},
    tags={"long": "longs pay", "short": "shorts pay"}, mark="higher than usual for this coin",
    cap="Now, per 8 hours (Hyperliquid; Bitcoin, Ether and Solana averaged with other exchanges)",
)
TX["hr"]["fcoins"] = dict(
    title="Funding po coinu: tko kome plaća",
    what="Ista naknada na futuresima pojedinih coina: Bitcoina, Ethera, Solane i popularnih meme coina. Stupac udesno "
         "znači da plaćaju longovi (gomila se kladi na rast); stupac ulijevo da plaćaju shortovi (gomila se kladi na "
         "pad).",
    line="Longovi plaćaju na {a} od {n} coina, shortovi na {b}.",
    hot="Longovi najviše plaćaju na {names}: tamo je gomila u longu s polugom, pa je nagli pad koji ih likvidira "
        "vjerojatniji nego inače.",
    neg="Shortovi plaćaju na {names}: tamo se mnogi klade na pad, pa dobra vijest potencijalno može pokrenuti short "
        "squeeze prema gore.",
    calm="Trenutačno nijedan coin ne pokazuje prenapučenu okladu ni na jednu stranu.",
    unusual="Viši nego zadnjih dana za sam coin: {names}.",
    means={"high": "Meme coin s prenapučenim longovima može naglo pasti kad ih likvidiraju; kupnja odmah nakon pumpe na "
                   "polugu je najrizičniji trenutak.",
           "neg": "Meme coini na koje se mnogo kladi na pad mogu brzo skočiti; dobre vijesti udaraju jače nego inače, "
                  "ali takvi skokovi rijetko traju.",
           "normal": "Meme kretanja sada dolaze više od pravih kupaca nego od poluge, što je zdravije."},
    tags={"long": "plaćaju longovi", "short": "plaćaju shortovi"}, mark="viši nego inače za taj coin",
    cap="Sada, po 8 sati (Hyperliquid; Bitcoin, Ether i Solana u prosjeku s ostalim burzama)",
)
TX["en"]["memes"] = dict(
    title="Money bet on meme coin futures",
    what="Open interest of meme coin perpetual futures on Hyperliquid: how much money is bet on each coin, mostly with "
         "leverage, and how the coin's price moved in the last 24 hours.",
    cur="Most money is bet on {top}; {up} of {n} meme coins are up in the last 24 hours.",
    chg="Altogether {c} versus 24 hours ago.",
    means="Where leverage piles up, moves are sharper in both directions; a meme coin with a lot of open interest and "
          "longs paying high funding is the most fragile.",
    cap="Open interest now · price change in 24 h",
)
TX["hr"]["memes"] = dict(
    title="Novac uložen u futurese meme coina",
    what="Open interest trajnih futuresa meme coina na Hyperliquidu: koliko je novca uloženo u svaki coin, uglavnom "
         "polugom, i kako se cijena coina kretala u zadnja 24 sata.",
    cur="Najviše novca uloženo je u {top}; {up} od {n} meme coina je u plusu u zadnja 24 sata.",
    chg="Ukupno {c} u odnosu na prije 24 sata.",
    means="Gdje se poluga nagomila, pomaci su oštriji na obje strane; meme coin s puno open interesta i longovima koji "
          "plaćaju visok funding najkrhkiji je.",
    cap="Open interest sada · promjena cijene u 24 h",
)
TX["en"]["oi"] = dict(
    title="Open interest: Bitcoin",
    what="How much money is currently bet on Bitcoin futures, mostly with borrowed money.",
    cur="{v} is bet on Bitcoin futures on the exchanges we read.", chg="{c} in a week.",
    hist={"high": "More than on most days {p}: lots of fuel for a big move in either direction.",
          "normal": "About as much as usual {p}.",
          "low": "Less than on most days {p}: many leveraged bets were closed or wiped out."},
    means={"high": "When leverage piles up, a small drop can set off a chain of forced sales, and meme coins take the "
                   "worst of it.",
           "normal": "Leverage is no special risk today.",
           "low": "After a clean-out the market is usually calmer and moves come more from real buying."},
    sub="Binance, Bybit, OKX and Hyperliquid together", cap="OKX, daily", cap_ex="Now, per exchange",
)
TX["hr"]["oi"] = dict(
    title="Open interest: Bitcoin",
    what="Koliko je novca trenutačno uloženo u Bitcoin futurese, uglavnom posuđenim novcem.",
    cur="Na Bitcoin futuresima na burzama koje čitamo uloženo je {v}.", chg="{c} u tjedan dana.",
    hist={"high": "Više nego većinu dana {p}: puno goriva za velik pomak na bilo koju stranu.",
          "normal": "Otprilike koliko i inače {p}.",
          "low": "Manje nego većinu dana {p}: mnoge oklade s polugom su zatvorene ili izbrisane."},
    means={"high": "Kad se poluga nagomila, mali pad može pokrenuti lanac prisilnih prodaja, a meme coini najgore "
                   "prođu.",
           "normal": "Poluga danas nije poseban rizik.",
           "low": "Nakon čišćenja tržište je obično mirnije i kretanja više dolaze od pravih kupnji."},
    sub="Binance, Bybit, OKX i Hyperliquid zajedno", cap="OKX, po danu", cap_ex="Sada, po burzi",
)
TX["en"]["ls"] = dict(
    title="Long/short ratio: Bitcoin",
    what="How many trader accounts bet on a rise for every account that bets on a fall.",
    cur={"long": "{v} accounts bet on a rise for every account betting on a fall: the crowd leans long.",
         "short": "Only {v} accounts bet on a rise for every account betting on a fall: the crowd leans short."},
    hist={"high": "More than on most days {p}; at extremes the crowd is often wrong.",
          "normal": "Close to the usual balance {p}.",
          "low": "Fewer than on most days {p}: the crowd is bearish, which can set up a squeeze upward.",
          "low_long": "Fewer than on most days {p}, but the crowd still leans long.",
          "high_short": "More than on most days {p}, but the crowd still leans short."},
    means={"high": "When most small traders are long, big players have someone to sell to: rallies can stall.",
           "normal": "No extra signal for meme coins.",
           "low": "Pessimism among small traders has often come near local bottoms, but wait for the price to confirm."},
    sub="long accounts per short account (OKX)", cap="OKX, daily · the dashed line is 1 : 1", even="1 : 1",
)
TX["hr"]["ls"] = dict(
    title="Omjer long/short: Bitcoin",
    what="Koliko se trader računa kladi na rast na svaki račun koji se kladi na pad.",
    cur={"long": "{v} računa kladi se na rast na svaki koji se kladi na pad: gomila je nagnuta prema longu.",
         "short": "Samo {v} računa kladi se na rast na svaki koji se kladi na pad: gomila je nagnuta prema shortu."},
    hist={"high": "Više nego većinu dana {p}; u krajnostima gomila često griješi.",
          "normal": "Blizu uobičajenog odnosa {p}.",
          "low": "Manje nego većinu dana {p}: gomila je pesimistična, što može pripremiti skok prema gore.",
          "low_long": "Manje nego većinu dana {p}, ali gomila je i dalje nagnuta prema longu.",
          "high_short": "Više nego većinu dana {p}, ali gomila je i dalje nagnuta prema shortu."},
    means={"high": "Kad je većina malih tradera u longu, veliki igrači imaju kome prodati: rast može zastati.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Pesimizam malih tradera često je bio blizu lokalnog dna, ali pričekajte da cijena to potvrdi."},
    sub="long računa na jedan short račun (OKX)", cap="OKX, po danu · isprekidana crta je 1 : 1", even="1 : 1",
)
TX["en"]["liq"] = dict(
    title="Liquidations, last 24 hours",
    what="A liquidation is when an exchange force-closes a leveraged bet because the trader's own money ran out. We "
         "count one large exchange (OKX, Bitcoin and Solana), so the total across all exchanges is several times "
         "larger.",
    size={"high": "More positions were force-closed than on most days {p}.",
          "normal": "A usual amount of forced closings {p}.",
          "low": "Fewer forced closings than usual {p}: a quiet day for leverage."},
    side={"long": "Most of it hit traders betting on a rise: leveraged buyers were washed out.",
          "short": "Most of it hit traders betting on a fall: shorts were squeezed.",
          "both": "Both sides were hit about equally.", None: "No forced closings were counted yet."},
    means={"long": "A big wipe-out of longs often clears the way for a bounce once the selling dries up; catching the "
                   "exact bottom is still risky.",
           "short": "A short squeeze pushes prices up fast, but it is forced buying, not new demand; meme pumps on such "
                    "days often fade.",
           "both": "Nothing special for meme coins from liquidations today."},
    sub="OKX, Bitcoin and Solana", partial="{h} only (collection started recently)",
    parts=("longs", "shorts"), cap="Who was force-closed", cap_days="Per day",
)
TX["hr"]["liq"] = dict(
    title="Likvidacije, zadnja 24 sata",
    what="Likvidacija je kad burza prisilno zatvori okladu s polugom jer je traderu ponestalo vlastitog novca. Brojimo "
         "jednu veliku burzu (OKX, Bitcoin i Solana), pa je ukupni iznos na svim burzama nekoliko puta veći.",
    size={"high": "Prisilno je zatvoreno više pozicija nego većinu dana {p}.",
          "normal": "Uobičajena količina prisilnih zatvaranja {p}.",
          "low": "Manje prisilnih zatvaranja nego inače {p}: miran dan za polugu."},
    side={"long": "Većina je pogodila one koji su se kladili na rast: kupci s polugom su očišćeni.",
          "short": "Većina je pogodila one koji su se kladili na pad: shortovi su stisnuti.",
          "both": "Obje strane su pogođene otprilike jednako.", None: "Još nije izbrojeno nijedno prisilno zatvaranje."},
    means={"long": "Veliko brisanje longova često otvori put odbijanju prema gore kad prodaja presuši; pogoditi točno dno "
                   "i dalje je rizično.",
           "short": "Short squeeze brzo gura cijenu gore, ali to je prisilna kupnja, ne nova potražnja; meme pumpe tih "
                    "dana često izblijede.",
           "both": "Likvidacije danas ne govore ništa posebno za meme coine."},
    sub="OKX, Bitcoin i Solana", partial="samo {h} (prikupljanje je nedavno počelo)",
    parts=("longovi", "shortovi"), cap="Koga je burza prisilno zatvorila", cap_days="Po danu",
)
TX["en"]["cbp"] = dict(
    title="Coinbase premium",
    what="The difference between Bitcoin's price on Coinbase, where many US investors and funds buy, and on Binance, "
         "which is used worldwide.",
    cur={"pos": "Bitcoin is a little more expensive on Coinbase: US buyers are paying up.",
         "neg": "Bitcoin is a little cheaper on Coinbase: US investors are selling or holding back.",
         "zero": "Bitcoin costs about the same on Coinbase and Binance: no push from the US either way."},
    hist={"high": "The gap is higher than on most days {p}.", "normal": "The gap is close to usual {p}.",
          "low": "The gap is lower than on most days {p}."},
    means={"pos": "US demand usually supports Bitcoin, and a steady Bitcoin is the best backdrop for meme coins.",
           "zero": "No extra signal for meme coins.",
           "neg": "When the US sells, the whole market tends to drift lower; meme coins feel it most."},
    sub="Coinbase (USD) vs Binance (USDT), BTC", cap="Per day: above the line US buyers pay more",
)
TX["hr"]["cbp"] = dict(
    title="Coinbase premija",
    what="Razlika između cijene Bitcoina na Coinbaseu, gdje kupuju mnogi američki ulagači i fondovi, i na Binanceu, "
         "koji se koristi u cijelom svijetu.",
    cur={"pos": "Bitcoin je na Coinbaseu malo skuplji: američki kupci plaćaju više.",
         "neg": "Bitcoin je na Coinbaseu malo jeftiniji: američki ulagači prodaju ili čekaju.",
         "zero": "Bitcoin na Coinbaseu i Binanceu košta otprilike isto: nema pritiska iz Amerike ni na jednu stranu."},
    hist={"high": "Razlika je veća nego većinu dana {p}.", "normal": "Razlika je blizu uobičajene {p}.",
          "low": "Razlika je manja nego većinu dana {p}."},
    means={"pos": "Američka potražnja obično podupire Bitcoin, a miran Bitcoin je najbolja podloga za meme coine.",
           "zero": "Nema dodatnog signala za meme coine.",
           "neg": "Kad Amerika prodaje, cijelo tržište obično klizi dolje; meme coini to najviše osjete."},
    sub="Coinbase (USD) prema Binanceu (USDT), BTC", cap="Po danu: iznad crte američki kupci plaćaju više",
)
TX["en"]["dvol"] = dict(
    title="Bitcoin implied volatility (DVOL)",
    what="How big a price swing options traders expect over the next month, read from option prices on Deribit; "
         "higher means they expect bigger moves.",
    cur="Options price in Bitcoin moves of about ±{d} a day, about ±{m} over a month.",
    hist={"high": "Higher than on most days {p}: traders pay up for protection.",
          "normal": "Around its usual level {p}.",
          "low": "Lower than on most days {p}: long calm periods often end with a sudden large move."},
    pc={"puts": "There are more open bets on a fall (puts) than on a rise (calls): big players are hedging.",
        "calls": "There are far more open bets on a rise (calls) than on a fall (puts): options traders lean bullish.",
        "even": "Open bets on a rise and on a fall are fairly balanced."},
    means={"high": "Big expected swings in Bitcoin mean even bigger swings in meme coins: smaller positions, more room.",
           "normal": "No extra signal for meme coins.",
           "low": "A calm Bitcoin is usually good for meme coins, but do not assume the calm lasts."},
    sub="put/call {pc}", cap="DVOL, daily", parts=("bets on a fall (puts)", "bets on a rise (calls)"),
    cap_pc="Open option bets",
)
TX["hr"]["dvol"] = dict(
    title="Implicirana volatilnost Bitcoina (DVOL)",
    what="Koliki pomak cijene u idućih mjesec dana očekuju traderi opcijama, iščitan iz cijena opcija na Deribitu; "
         "više znači da očekuju veće pomake.",
    cur="Opcije računaju s pomacima Bitcoina od oko ±{d} dnevno, oko ±{m} u mjesec dana.",
    hist={"high": "Viša nego većinu dana {p}: traderi plaćaju zaštitu.",
          "normal": "Oko uobičajene razine {p}.",
          "low": "Niža nego većinu dana {p}: duga mirna razdoblja često završe naglim velikim pomakom."},
    pc={"puts": "Otvorenih oklada na pad (putova) ima više nego na rast (callova): veliki igrači se štite.",
        "calls": "Otvorenih oklada na rast (callova) ima znatno više nego na pad (putova): traderi opcijama su "
                 "optimistični.",
        "even": "Otvorene oklade na rast i na pad su prilično uravnotežene."},
    means={"high": "Veliki očekivani pomaci Bitcoina znače još veće pomake meme coina: manje pozicije, više prostora.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Miran Bitcoin je obično dobar za meme coine, ali ne računajte da će mir potrajati."},
    sub="put/call {pc}", cap="DVOL, po danu", parts=("oklade na pad (putovi)", "oklade na rast (callovi)"),
    cap_pc="Otvorene oklade opcijama",
)
TX["en"]["stable"] = dict(
    title="Stablecoin supply",
    what="Stablecoins are crypto dollars (USDT, USDC and others); their total supply is money parked on-chain, ready "
         "to buy.",
    now={"high": "Growing over the last month: new money is coming into crypto.",
         "normal": "Roughly flat over the last month: no big inflow or outflow.",
         "low": "Shrinking over the last month: money is leaving crypto."},
    sol={"high": "On Solana it is growing.", "normal": "On Solana it is roughly flat.",
         "low": "On Solana it is shrinking."},
    means={"high": "More dollars on-chain means more buying power that can flow into riskier coins, meme coins included.",
           "normal": "No extra signal for meme coins.",
           "low": "Less fresh money means rallies run out of fuel faster; meme coins suffer first."},
    sub="{c} in 30 days · on Solana {s} ({cs})", cap="All chains, daily",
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
    sub="{c} u 30 dana · na Solani {s} ({cs})", cap="Svi blockchaini, po danu",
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
    scale=("fear", "neutral", "greed"), cap="Daily",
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
    scale=("strah", "neutralno", "pohlepa"), cap="Po danu",
)
TX["en"]["dom"] = dict(
    title="Bitcoin dominance",
    what="Bitcoin's share of the value of the whole crypto market.",
    cur="Bitcoin makes up {v} of the whole crypto market.",
    now={"high": "Rising this week: money is moving into Bitcoin and out of smaller coins, typical when investors get "
                 "careful.",
         "normal": "Steady this week: no big rotation between Bitcoin and other coins.",
         "low": "Falling this week: money is moving from Bitcoin into other coins, which usually comes before "
                "'altcoin seasons'."},
    means={"high": "Rising dominance usually means a tough time for meme coins.",
           "normal": "No extra signal for meme coins.",
           "low": "Money flowing into smaller coins is the backdrop meme coins need.",
           None: "The direction appears once a few days of readings are in."},
    sub="{c} in 7 days", cap="Our readings",
)
TX["hr"]["dom"] = dict(
    title="Dominacija Bitcoina",
    what="Udio Bitcoina u vrijednosti cijelog kripto tržišta.",
    cur="Bitcoin čini {v} vrijednosti cijelog kripto tržišta.",
    now={"high": "Raste ovaj tjedan: novac ide u Bitcoin i izlazi iz manjih coina, tipično kad ulagači postanu oprezni.",
         "normal": "Stabilna ovaj tjedan: nema velikog prelijevanja između Bitcoina i ostalih coina.",
         "low": "Pada ovaj tjedan: novac ide iz Bitcoina u druge coine, što obično dolazi prije 'altcoin sezona'."},
    means={"high": "Rast dominacije obično znači teško razdoblje za meme coine.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Novac koji teče u manje coine je podloga koja meme coinima treba.",
           None: "Smjer će se vidjeti kad se skupi nekoliko dana očitanja."},
    sub="{c} u 7 dana", cap="Naša očitanja",
)
TX["en"]["dxy"] = dict(
    title="US dollar index",
    what="The value of the US dollar against the currencies of the main US trading partners.",
    now={"high": "The dollar has strengthened over the last month.", "normal": "The dollar has been roughly steady "
         "over the last month.", "low": "The dollar has weakened over the last month."},
    means={"high": "A strong dollar usually drains money from risky assets such as crypto.",
           "normal": "No push either way.", "low": "A weaker dollar usually helps risky assets, crypto included."},
    sub="{c} in 30 days (broad index, Federal Reserve)", cap="Daily",
)
TX["hr"]["dxy"] = dict(
    title="Indeks američkog dolara",
    what="Vrijednost američkog dolara prema valutama glavnih trgovinskih partnera SAD-a.",
    now={"high": "Dolar je zadnjih mjesec dana ojačao.", "normal": "Dolar je zadnjih mjesec dana otprilike stabilan.",
         "low": "Dolar je zadnjih mjesec dana oslabio."},
    means={"high": "Jak dolar obično izvlači novac iz rizične imovine poput kripta.",
           "normal": "Nema pritiska ni na jednu stranu.",
           "low": "Slabiji dolar obično pomaže rizičnoj imovini, pa i kriptu."},
    sub="{c} u 30 dana (široki indeks, Federal Reserve)", cap="Po danu",
)
# 6.12.: when FRED is unreachable the dollar comes from the ECB EUR/USD reference rate, as euros per dollar (rising =
# a stronger dollar); the card says so instead of calling it the broad index
TX["en"]["dxy_eur"] = dict(TX["en"]["dxy"], title="US dollar against the euro",
                           what="How many euros one US dollar buys (the ECB reference rate); used here in place of the "
                                "broad dollar index, which is not available right now.",
                           sub="{c} in 30 days (euros per dollar, ECB)")
TX["hr"]["dxy_eur"] = dict(TX["hr"]["dxy"], title="Dolar prema euru",
                           what="Koliko eura vrijedi jedan američki dolar (referentni tečaj ECB-a); ovdje umjesto širokog "
                                "indeksa dolara, koji trenutno nije dostupan.",
                           sub="{c} u 30 dana (eura za dolar, ECB)")
TX["en"]["us10y"] = dict(
    title="US 10-year yield",
    what="The interest rate the US government pays to borrow for 10 years; a benchmark for the price of money "
         "worldwide.",
    now={"high": "Yields went up over the last month: money is getting more expensive.",
         "normal": "Roughly steady over the last month.", "low": "Yields went down over the last month: money is "
         "getting cheaper."},
    means={"high": "When safe bonds pay more, fewer investors take risks on crypto.", "normal": "No push either way.",
           "low": "Cheaper money tends to flow into riskier assets, crypto included."},
    sub="{c} in 30 days", cap="Daily",
)
TX["hr"]["us10y"] = dict(
    title="Prinos na 10-godišnje obveznice SAD-a",
    what="Kamata koju američka država plaća kad posuđuje na 10 godina; mjerilo cijene novca u cijelom svijetu.",
    now={"high": "Prinosi su zadnjih mjesec dana porasli: novac poskupljuje.", "normal": "Zadnjih mjesec dana "
         "otprilike stabilno.", "low": "Prinosi su zadnjih mjesec dana pali: novac pojeftinjuje."},
    means={"high": "Kad sigurne obveznice plaćaju više, manje ulagača riskira u kriptu.",
           "normal": "Nema pritiska ni na jednu stranu.",
           "low": "Jeftiniji novac obično teče u rizičniju imovinu, pa i u kripto."},
    sub="{c} u 30 dana", cap="Po danu",
)
TX["en"]["spx"] = dict(
    title="S&P 500",
    what="The stock index of the 500 biggest US companies; it shows whether big investors are in the mood for risk.",
    now={"high": "Stocks rose over the last month: investors are taking risk.", "normal": "Stocks moved sideways over "
         "the last month.", "low": "Stocks fell over the last month: investors are cautious."},
    means={"high": "Crypto often moves with stocks; a rising stock market is a tailwind.",
           "normal": "No push either way.", "low": "When stocks fall, crypto usually falls with them, and meme coins "
           "fall more."},
    sub="{c} in 30 days", cap="Daily",
)
TX["hr"]["spx"] = dict(
    title="S&P 500",
    what="Dionički indeks 500 najvećih američkih tvrtki; pokazuje jesu li veliki ulagači raspoloženi za rizik.",
    now={"high": "Dionice su zadnjih mjesec dana porasle: ulagači preuzimaju rizik.", "normal": "Dionice su se zadnjih "
         "mjesec dana kretale postrance.", "low": "Dionice su zadnjih mjesec dana pale: ulagači su oprezni."},
    means={"high": "Kripto se često kreće s dionicama; rastuće dioničko tržište je vjetar u leđa.",
           "normal": "Nema pritiska ni na jednu stranu.",
           "low": "Kad dionice padaju, kripto obično pada s njima, a meme coini još više."},
    sub="{c} u 30 dana", cap="Po danu",
)
TX["en"]["ff"] = dict(
    title="US Fed interest rate",
    what="The base interest rate of the US central bank.",
    now={"low": "The Fed has cut rates in the last two months.", "normal": "The Fed has held rates steady in the last "
         "two months.", "high": "The Fed has raised rates in the last two months."},
    means={"low": "Lower rates usually help crypto over time.", "normal": "No change in the backdrop.",
           "high": "Higher rates usually weigh on crypto."},
    sub="{c} in 60 days", cap="Daily",
)
TX["hr"]["ff"] = dict(
    title="Kamatna stopa Feda",
    what="Osnovna kamatna stopa američke središnje banke.",
    now={"low": "Fed je u zadnja dva mjeseca spustio kamate.", "normal": "Fed je u zadnja dva mjeseca držao kamate na "
         "istoj razini.", "high": "Fed je u zadnja dva mjeseca podigao kamate."},
    means={"low": "Niže kamate s vremenom obično pomažu kriptu.", "normal": "Podloga se ne mijenja.",
           "high": "Više kamate obično opterećuju kripto."},
    sub="{c} u 60 dana", cap="Po danu",
)
FRED_CUR = {"en": "Latest reading: {v}.", "hr": "Zadnje očitanje: {v}."}
NOHIST = {"en": "History is still being collected (since {d}); the comparison with past days appears once there is "
                "enough of it.",
          "hr": "Povijest se tek skuplja (od {d}); usporedba s prošlim danima pojavit će se kad je bude dovoljno."}

# reasons for the summary: (card key, level) -> phrase
REASON = {
    "en": {("funding", "high"): "funding on Bitcoin is higher than usual: longs are crowded",
           ("funding", "neg"): "funding on Bitcoin is below zero: shorts are paying",
           ("funding", "low"): "few traders are paying for leveraged bets on a rise",
           ("fcoins", "high"): "on several meme coins leveraged longs are paying a lot",
           ("fcoins", "neg"): "on several meme coins shorts are paying",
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
    "hr": {("funding", "high"): "funding na Bitcoinu je viši nego inače: longovi su prenapučeni",
           ("funding", "neg"): "funding na Bitcoinu je ispod nule: plaćaju shortovi",
           ("funding", "low"): "malo tko plaća za klađenje na rast posuđenim novcem",
           ("fcoins", "high"): "na nekoliko meme coina longovi s polugom plaćaju mnogo",
           ("fcoins", "neg"): "na nekoliko meme coina plaćaju shortovi",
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
               ("ls", "low", 1), ("fcoins", "neg", 1)],
    "overheated": [("funding", "high", 2), ("fcoins", "high", 1), ("ls", "high", 1), ("oi", "high", 1),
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

def day_txt(ts, lang):
    """5.12. / Dec 5"""
    tm = time.gmtime(ts)
    if lang == "hr":
        return f"{tm.tm_mday}.{tm.tm_mon}."
    return time.strftime("%b ", tm) + str(tm.tm_mday)


def nohist(since, lang, now=None):
    return NOHIST[lang].format(d=day_txt(since or now or time.time(), lang))


def _card(key, lang, value, sub, lv, line, now_txt, means_txt, charts=(), note="", **extra):
    """line: the one-line reading shown on the card; now_txt: the full text behind "Explain"; note: the honest small
    remark (history still being collected, a partial day)."""
    return {"key": key, "title": TX[lang][key]["title"], "value": value, "sub": sub, "level": lv, "line": line,
            "what": TX[lang][key]["what"], "now": now_txt, "means": means_txt, "charts": [c for c in charts if c],
            "note": note, "spark": [], **extra}


def _avg(d):
    vals = [v for v in d.values() if v is not None]
    return sum(vals) / len(vals) if vals else None


def line_chart(pts, fmt, cap, zero=False, ref=None, ref_label=None, min_pts=2):
    pts = [(int(t), float(v)) for t, v in pts or [] if v is not None]
    if len(pts) < min_pts:
        return None
    return {"t": "line", "pts": pts, "fmt": fmt, "cap": cap, "zero": zero, "ref": ref, "ref_label": ref_label}


def _sign(x, eps=0.0):
    return "pos" if x > eps else "neg" if x < -eps else "zero"


def _hist_level(cur, hist_vals):
    """low / normal / high against the indicator's own past, None with too little of it."""
    return level(rank(cur, hist_vals))


def card_funding(M, lang):
    f = M.get("funding") or {}
    btc, sol = f.get("BTC") or {}, f.get("SOL") or {}
    if not btc:
        return None
    t = TX[lang]["funding"]
    # 8.12. (audit makro-1): ONE number for the headline, the verdict, the comparison with past days and the summary:
    # the average of the exchanges we hear. It used to be the average on top and one exchange below, so "+0,0008 %"
    # stood next to "Negative: shorts pay longs". A reading too small to name a paying side reads "around zero" and
    # is neither "shorts pay" nor "longs are crowded" for the summary.
    cur = _avg(btc)
    if cur is None:
        return None
    kind = "zero" if abs(cur) <= ABS_FUND[0] else "neg" if cur < 0 else "hot" if cur > ABS_FUND[1] else "pos"
    hb = last_days((M.get("funding_hist") or {}).get("BTC") or [], 30)
    hl = _hist_level(cur, [v for _t, v in hb]) if kind != "neg" else None
    parts = [t["cur"][kind]]
    if hl:
        parts.append(t["hist"][hl].format(p=period(span_days(hb), lang)))
    scur = _avg(sol)
    if scur is not None:
        parts.append(t["sol"][_sign(scur, ABS_FUND[0])])
    # level for the summary: the history when there is one, else the value on its own
    lv = "neg" if kind == "neg" else (hl if hl else "high" if kind == "hot" else "normal")
    if kind == "zero" and lv == "high":
        lv = "normal"
    daily = last_days((M.get("funding_daily") or {}).get("BTC") or [], 30)
    note = "" if hl or kind == "neg" or len(hb) >= MIN_HIST else nohist(None, lang, M.get("now"))
    rows = []
    for e in EXCHANGES:
        for coin, d in (("BTC", btc), ("SOL", sol)):
            if d.get(e) is not None:
                rows.append({"l": f"{EX_NAME[e]} · {coin}", "v": d[e], "tag": "long" if d[e] >= 0 else "short"})
    charts = [line_chart(daily, "f8", t["cap"], zero=True),
              {"t": "dbars", "rows": rows, "fmt": "f8", "cap": t["cap_ex"], "tags": TX[lang]["fcoins"]["tags"]}
              if rows else None]
    return _card("funding", lang, pct(cur, lang, 4), t["sub"], lv, parts[0], " ".join(parts), t["means"][kind],
                 charts, note, rows=[(EX_NAME[e], btc.get(e), sol.get(e)) for e in EXCHANGES
                                     if btc.get(e) is not None or sol.get(e) is not None],
                 sol_level=None if scur is None else _sign(scur, ABS_FUND[0]))


def meme_heat(fh):
    if fh is None:
        return None
    return "hot" if fh >= MEME_HOT else "warm" if fh >= MEME_WARM else "neg" if fh <= MEME_NEG else "calm"


def card_fcoins(M, lang):
    from makrosit import collect as C
    cs = M.get("coins") or {}
    if len(cs) < 3:
        return None
    t = TX[lang]["fcoins"]
    rows = []
    for k, v in cs.items():
        f8 = v["f8"]
        hv = [x for _t, x in v.get("hist") or []]
        # 8.12. (audit makro-7): the resting rate (no premium, a calm market) is never "higher than usual", however
        # low the coin's own recent days were: the mark needs a rate above it AND a high place in the coin's past
        unusual = len(hv) >= MIN_HIST and f8 / 8 >= MEME_WARM and _hist_level(f8, hv) == "high"
        rows.append({"l": MEME_NAME.get(k, k), "v": f8, "tag": "long" if f8 >= 0 else "short", "mark": unusual,
                     "meme": k in C.MEMES, "heat": meme_heat(f8 / 8)})
    rows.sort(key=lambda r: -r["v"])
    n = len(rows)
    a = sum(1 for r in rows if r["v"] > 0)
    b = sum(1 for r in rows if r["v"] < 0)
    hot = [r["l"] for r in rows if r["heat"] == "hot"]
    neg = [r["l"] for r in sorted(rows, key=lambda r: r["v"]) if r["heat"] == "neg"]
    parts = [t["line"].format(a=a, n=n, b=b)]
    if hot:
        parts.append(t["hot"].format(names=", ".join(hot[:4])))
    if neg:
        parts.append(t["neg"].format(names=", ".join(neg[:4])))
    if not hot and not neg:
        parts.append(t["calm"])
    unusual = [r["l"] for r in rows if r["mark"]]
    if unusual:
        parts.append(t["unusual"].format(names=", ".join(unusual[:5])))
    memes = [r for r in rows if r["meme"]]
    mh = [r["l"] for r in memes if r["heat"] == "hot"]
    mn = [r["l"] for r in memes if r["heat"] == "neg"]
    lv = "high" if len(mh) >= 3 and len(mh) >= len(mn) else "neg" if len(mn) >= 3 else "normal"
    has_hist = any(len(v.get("hist") or []) >= MIN_HIST for v in cs.values())
    note = "" if has_hist else nohist(None, lang, M.get("now"))
    chart = {"t": "dbars", "rows": rows, "fmt": "f8", "cap": t["cap"], "tags": t["tags"],
             "mark": t["mark"] if unusual else None}
    return _card("fcoins", lang, f"{a} / {n}", t["tags"]["long"], lv, " ".join(parts[:2]), " ".join(parts),
                 t["means"][lv], [chart], note, hot=hot, neg=neg)


def card_memes(M, lang):
    mm = M.get("memes") or {}
    rows = []
    for k, v in mm.items():
        if not v.get("oi_usd"):
            continue
        rows.append({"l": MEME_NAME.get(k, k), "v": v["oi_usd"], "chg": v.get("chg24"), "prev": v.get("oi_prev")})
    if len(rows) < 3:
        return None
    rows.sort(key=lambda r: -r["v"])
    t = TX[lang]["memes"]
    tot = sum(r["v"] for r in rows)
    up = sum(1 for r in rows if (r["chg"] or 0) > 0)
    parts = [t["cur"].format(top=", ".join(r["l"] for r in rows[:2]), up=up, n=len(rows))]
    prev = [r for r in rows if r["prev"]]
    if len(prev) == len(rows):
        parts.append(t["chg"].format(c=pct(tot / sum(r["prev"] for r in rows) - 1, lang, 1)))
    chart = {"t": "hbars", "rows": [{"l": r["l"], "v": r["v"], "note": pct(r["chg"], lang, 1) if r["chg"] is not None
                                     else "", "dir": _sign(r["chg"] or 0)} for r in rows], "fmt": "usd",
             "cap": t["cap"]}
    return _card("memes", lang, usd(tot, lang), "Hyperliquid", None, parts[0], " ".join(parts), t["means"], [chart])


def card_oi(M, lang):
    hist = (M.get("oi_hist") or {}).get("BTC") or []
    now_oi = (M.get("oi_now") or {}).get("BTC") or {}
    if not hist and not now_oi:
        return None
    t = TX[lang]["oi"]
    h30 = last_days(hist, 30)
    cur = h30[-1][1] if h30 else None
    lv = _hist_level(cur, [v for _t, v in h30[:-1]])
    total = sum(now_oi.values()) if now_oi else cur
    parts = [t["cur"].format(v=usd(total, lang))]
    c7 = chg_over(hist, 7)
    if c7 is not None:
        parts.append(t["chg"].format(c=pct(c7, lang, 0)))
    if lv:
        parts.append(t["hist"][lv].format(p=period(span_days(h30), lang)))
    sub = t["sub"] if len(now_oi) >= 3 else ", ".join(EX_NAME[e] for e in EXCHANGES if e in now_oi) or "OKX"
    rows = [{"l": EX_NAME[e], "v": now_oi[e], "note": ""} for e in EXCHANGES if now_oi.get(e)]
    rows.sort(key=lambda r: -r["v"])
    charts = [line_chart(h30, "usd", t["cap"]),
              {"t": "hbars", "rows": rows, "fmt": "usd", "cap": t["cap_ex"]} if len(rows) >= 2 else None]
    note = "" if lv else nohist(h30[0][0] if h30 else None, lang, M.get("now"))
    return _card("oi", lang, usd(total, lang), sub, lv, parts[0], " ".join(parts), t["means"][lv or "normal"],
                 charts, note)


def card_ls(M, lang):
    ls = last_days(M.get("ls") or [], 30)
    if not ls:
        return None
    t = TX[lang]["ls"]
    cur = ls[-1][1]
    lv = _hist_level(cur, [v for _t, v in ls[:-1]])
    # 8.12. (proposal 11, item 1): the side follows the number as shown (two decimals): 0.996 is shown as "1.00", and
    # "Only 1.00 accounts bet on a rise ...: the crowd leans short" contradicted it. 1.00 reads as before for 1.0.
    shown = round(cur, 2)
    side = "long" if shown >= 1 else "short"
    parts = [t["cur"][side].format(v=plain(cur, lang, 2))]
    if lv:
        # 8.12. (audit makro-2): the comparison with past days is worded for the side of 1 : 1 the ratio is on, so
        # "the crowd leans long" is never followed by "the crowd is bearish" (a low ratio that is still above 1 : 1)
        hk = f"{lv}_{side}" if (lv, side) in (("low", "long"), ("high", "short")) else lv
        parts.append(t["hist"][hk].format(p=period(span_days(ls), lang)))
    sub = t["sub"]
    bl = M.get("ls_binance") or []
    if bl:
        sub += f" · Binance {plain(bl[-1][1], lang, 2)}"
    note = "" if lv else nohist(ls[0][0], lang, M.get("now"))
    # 7.12. (audit): "the crowd leans short" next to "most small traders are long" (a high ratio under 1 : 1): the
    # signal (level for the summary and the meaning) only when it agrees with the side of 1 : 1
    sig = lv if (lv == "high" and shown >= 1) or (lv == "low" and shown < 1) else ("normal" if lv else None)
    return _card("ls", lang, plain(cur, lang, 2), sub, sig, parts[0], " ".join(parts), t["means"][sig or "normal"],
                 [line_chart(ls, "num2", t["cap"], ref=1.0, ref_label=t["even"])], note)


def card_liq(M, lang):
    lq = M.get("liq") or {}
    h = lq.get("h24") or {}
    hours = h.get("hours")
    if hours is None:
        return None
    lo, sh = h.get("long") or 0.0, h.get("short") or 0.0
    tot = lo + sh
    t = TX[lang]["liq"]
    share = lo / tot if tot else None
    side = None if share is None else "long" if share >= 0.65 else "short" if share <= 0.35 else "both"
    days = lq.get("days") or []
    lv = None
    if len(days) >= 5 and hours >= 23:
        lv = level(sum(1 for _d, v in days if v < tot) / len(days))
    parts = [t["side"][side]]
    if lv:
        parts.append(_f(t["size"][lv], p=period(span_days(days), lang)))
    notes = []
    if hours < 23:
        notes.append(_f(t["partial"], h=hours_txt(max(1, int(hours)), lang)))
    if not lv:
        notes.append(nohist(lq.get("since"), lang, M.get("now")))
    washed = side == "long" and lv in ("high", None) and hours >= 12
    means = t["means"]["long" if washed else "short" if side == "short" else "both"]
    charts = [{"t": "stack", "parts": [(t["parts"][0], lo, "long"), (t["parts"][1], sh, "short")], "fmt": "usd",
               "cap": t["cap"]} if tot else None,
              {"t": "cols", "pts": days[-30:], "fmt": "usd", "cap": t["cap_days"]} if len(days) >= 2 else None]
    return _card("liq", lang, usd(tot, lang), t["sub"], lv, parts[0], " ".join(parts), means, charts,
                 " ".join(notes), side=side, washed=washed)


def card_cbp(M, lang):
    c = M.get("cbp") or {}
    cur = c.get("now")
    if cur is None:
        return None
    t = TX[lang]["cbp"]
    hist = [p for p in last_days(c.get("hist") or [], 30) if abs(p[1]) < 0.03]   # broken candles out
    sg = _sign(cur, 0.00005)
    lv = _hist_level(cur, [v for _t, v in hist])
    if lv == "high" and cur <= 0 or lv == "low" and cur >= 0:
        lv = "normal"
    parts = [t["cur"][sg]]
    if lv:
        parts.append(t["hist"][lv].format(p=period(span_days(hist), lang)))
    note = "" if lv else nohist(c.get("since"), lang, M.get("now"))
    pts = hist + [(M.get("now") or int(time.time()), cur)]
    return _card("cbp", lang, pct(cur, lang, 3), t["sub"], lv, parts[0], " ".join(parts), t["means"][sg],
                 [{"t": "cols", "pts": pts[-31:], "fmt": "pct3", "cap": t["cap"]} if len(pts) >= 2 else None], note)


def card_dvol(M, lang):
    dv = M.get("dvol") or {}
    hist = dv.get("hist") or []
    if not hist:
        return None
    t = TX[lang]["dvol"]
    cur = hist[-1][1]
    lv = _hist_level(cur, [v for _t, v in hist[:-1]])
    parts = [t["cur"].format(d=pct(cur / 100 / math.sqrt(365), lang, 1, False),
                             m=pct(cur / 100 / math.sqrt(12), lang, 0, False))]
    if lv:
        parts.append(t["hist"][lv].format(p=period(span_days(hist), lang)))
    pc = dv.get("putcall")
    if pc is not None:
        parts.append(t["pc"]["puts" if pc > 1.0 else "calls" if pc < 0.6 else "even"])
    sub = _f(t["sub"], pc=plain(pc, lang, 2)) if pc is not None else ""
    charts = [line_chart(last_days(hist, 30), "num1", t["cap"]),
              {"t": "stack", "parts": [(t["parts"][0], pc, "short"), (t["parts"][1], 1.0, "long")], "fmt": "share",
               "cap": t["cap_pc"]} if pc else None]
    note = "" if lv else nohist(hist[0][0], lang, M.get("now"))
    return _card("dvol", lang, plain(cur, lang, 1), sub, lv, parts[0], " ".join(parts), t["means"][lv or "normal"],
                 charts, note)


def _stable_level(c):
    if c is None:
        return None
    return "high" if c >= 0.02 else "low" if c <= -0.005 else "normal"


def card_stable(M, lang):
    s = M.get("stable") or {}
    tot = s.get("total") or []
    if not tot:
        return None
    t = TX[lang]["stable"]
    c = chg_over(tot, 30)
    lv = _stable_level(c)
    sol = s.get("solana") or []
    cs = chg_over(sol, 30) if sol else None
    parts = [t["now"][lv] if lv else ""]
    if _stable_level(cs):
        parts.append(t["sol"][_stable_level(cs)])
    parts = [p for p in parts if p] or [_f(FRED_CUR[lang], v=usd(tot[-1][1], lang))]
    sub = _f(t["sub"], c=pct(c, lang, 1), s=usd(sol[-1][1], lang) if sol else "–", cs=pct(cs, lang, 1))
    return _card("stable", lang, usd(tot[-1][1], lang), sub, lv, parts[0], " ".join(parts), t["means"][lv or "normal"],
                 [line_chart(last_days(tot, 30), "usd", t["cap"])],
                 "" if lv else nohist(tot[0][0], lang, M.get("now")))


def card_fng(M, lang):
    fg = M.get("fng") or []
    if not fg:
        return None
    t = TX[lang]["fng"]
    _d, v, lb = fg[-1]
    lv = "low" if v <= 25 else "high" if v >= 75 else "normal"
    label = t["labels"].get(lb, lb or "")
    charts = [{"t": "scale", "v": v, "lo": 0, "hi": 100, "labels": t["scale"]},
              line_chart([(d, x) for d, x, _l in fg[-30:]], "num0", t["cap"])]
    return _card("fng", lang, f"{v:.0f}", label, lv, t["now"][lv], t["now"][lv], t["means"][lv], charts)


def card_dom(M, lang):
    d = M.get("dom") or {}
    if d.get("now") is None:
        return None
    t = TX[lang]["dom"]
    hist = d.get("hist") or []
    lv = ch = None
    if span_days(hist) >= 5:
        ch = diff_over(hist, 7) if span_days(hist) >= 7 else hist[-1][1] - hist[0][1]
        lv = None if ch is None else "high" if ch >= 1.0 else "low" if ch <= -1.0 else "normal"
    val = f"{num(d['now'], lang, 1)} %" if lang == "hr" else f"{d['now']:.1f}%"
    parts = [t["cur"].format(v=val)]
    if lv:
        parts.append(t["now"][lv])
    sub = _f(t["sub"], c=pp(ch, lang, 1)) if ch is not None else ""
    note = "" if lv else nohist(d.get("since"), lang, M.get("now"))
    return _card("dom", lang, val, sub, lv, parts[0], " ".join(parts), t["means"][lv],
                 [line_chart(hist, "pctpt1", t["cap"], min_pts=3)], note)


FRED_KEY = {"dxy": "DTWEXBGS", "us10y": "DGS10", "spx": "SP500", "ff": "DFF"}


def card_fred(M, lang, key):
    s = (M.get("fred") or {}).get(FRED_KEY[key]) or []
    if not s:
        return None
    proxy = key == "dxy" and M.get("fred_dolar") == "eur"
    t = TX[lang]["dxy_eur" if proxy else key]
    cur = s[-1][1]
    if key in ("us10y", "ff"):
        ch = diff_over(s, 60 if key == "ff" else 30)
        cut = 0.2
        lv = None if ch is None else "high" if ch >= cut else "low" if ch <= -cut else "normal"
        sub = _f(t["sub"], c=pp(ch, lang)) if ch is not None else ""
        val = f"{num(cur, lang, 2)} %" if lang == "hr" else f"{cur:.2f}%"
        fmt = "pctpt2"
    else:
        ch = chg_over(s, 30)
        cut = 0.015 if key == "dxy" else 0.03
        lv = None if ch is None else "high" if ch >= cut else "low" if ch <= -cut else "normal"
        sub = _f(t["sub"], c=pct(ch, lang, 1)) if ch is not None else ""
        val = plain(cur, lang, 0 if key == "spx" else 3 if proxy else 1)
        fmt = "num0" if key == "spx" else "num3" if proxy else "num1"
    line = t["now"][lv] if lv else _f(FRED_CUR[lang], v=val)
    pts = last_days(s, 60 if key == "ff" else 30)
    extra = {"title": t["title"], "what": t["what"], "proxy": True} if proxy else {}
    return _card(key, lang, val, sub, lv, line, line, t["means"][lv or "normal"], [line_chart(pts, fmt, t["cap"])],
                 "" if lv else nohist(s[0][0], lang, M.get("now")), **extra)


GROUPS = (("lev", ("funding", "fcoins", "oi", "ls", "liq", "kitovi", "memes")),
          ("flow", ("cbp", "stable", "dom", "zidovi")),
          ("mood", ("fng", "dvol")), ("tradfi", ("dxy", "us10y", "spx", "ff")))


# 8.12. (live check of the audit): every card says which day its number is from. The US market cards showed a value of
# 3 or 4 December on the 7th without saying so (their sources publish a day or more late, and not on weekends).
# The stored sources a card reads; a daily series from outside the exchanges carries its own date (card_asof).
CARD_SRC = {"funding": ("binance", "bybit", "okx", "hyperliquid", "cg_deriv"), "fcoins": ("hyperliquid",),
            "memes": ("hyperliquid",), "oi": ("binance", "bybit", "okx", "hyperliquid", "cg_deriv"), "ls": ("okx",),
            "liq": ("okx_liq",), "kitovi": ("hl_kitovi",), "cbp": ("coinbase",), "dom": ("cg_global",),
            "zidovi": ("zidovi",), "dvol": ("deribit",), "stable": ("stable",)}
ASOF = {"en": "as of {d}", "hr": "stanje {d}"}


def card_asof(M, key):
    """Unix time of the reading a card shows, or None when it cannot be told. US markets, Fear & Greed, stablecoin
    supply and volatility are daily series: the day of their last point (not the hour we fetched it). Every other card:
    the OLDEST fresh reading among its sources, so a card never claims to be newer than its slowest part."""
    if key in FRED_KEY:
        s = (M.get("fred") or {}).get(FRED_KEY[key]) or []
    elif key == "fng":
        s = M.get("fng") or []
    elif key == "stable":
        s = (M.get("stable") or {}).get("total") or []
    elif key == "dvol":
        s = (M.get("dvol") or {}).get("hist") or []
    else:
        st = M.get("status") or {}
        ts = [v["ok_ts"] for v in (st.get(src) or {} for src in CARD_SRC.get(key, ()))
              if v.get("ok_ts") and not v.get("stale")]
        return min(ts) if ts else M.get("updated")
    return int(s[-1][0]) if s else None


def cards(M, lang):
    """{key: card} for every indicator with a current reading (a missing one has no key, so the page shows no card
    for it). Each card carries "asof" (unix time of its reading) and says the day next to its number."""
    lang = "hr" if lang == "hr" else "en"
    fns = {"funding": card_funding, "fcoins": card_fcoins, "memes": card_memes, "oi": card_oi, "ls": card_ls,
           "liq": card_liq, "cbp": card_cbp, "dvol": card_dvol, "stable": card_stable, "fng": card_fng,
           "dom": card_dom}
    fns.update({k: (lambda M, lang, k=k: card_fred(M, lang, k)) for k in FRED_KEY})
    from makrosit import dodaci   # 5.12.: max pain, whales, walls, liquidations over every exchange
    fns.update({"dvol": dodaci.card_dvol, "liq": dodaci.card_liq, "kitovi": dodaci.card_kitovi,
                "zidovi": dodaci.card_zidovi})
    out = {}
    for k, fn in fns.items():
        try:
            c = fn(M, lang)
        except Exception as e:  # noqa: BLE001 - one bad card never takes the page down
            print(f"makro situacija: kartica {k}: {type(e).__name__}: {e}"[:200], flush=True)
            c = None
        if c:
            ts = card_asof(M, k)
            if ts:
                c["asof"] = int(ts)
                c["sub"] = " · ".join(x for x in (c.get("sub"), ASOF[lang].format(d=day_txt(ts, lang))) if x)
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
    """{"state", "label", "text", "reasons": [phrase], "paragraph", "short"}, None with fewer than 3 cards."""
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
    if state == "calm":   # 2-3 plain readings of the calm instead
        reasons = [cs[k]["line"] for k in ("funding", "fng", "oi", "cbp") if k in cs][:3]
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
    para.append(memes)
    return {"state": state, "label": label, "text": text, "reasons": reasons, "paragraph": " ".join(para),
            "short": " ".join(para)}


def _db_version():
    from makrosit import collect as C
    try:
        st = os.stat(C.DB)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def load(now=None):
    """(M, cards, summary) per language. Cached CACHE_S in memory, but a new reading (the database file changed)
    or a page built before the first reading (no database yet) is never served from the cache (5.12.: the page built
    in the minutes between a deploy and the first collection stayed empty for its whole cache time)."""
    now = now or time.time()
    ver = _db_version()
    if (_C["v"] is not None and time.monotonic() - _C["t"] < CACHE_S and _C["ver"] == ver
            and not _C["v"]["M"].get("no_db")):
        return _C["v"]
    M = snapshot(now)
    v = {"M": M}
    for lang in ("en", "hr"):
        cs = cards(M, lang)
        v[lang] = (cs, summary(M, lang, cs))
    _C.update(t=time.monotonic(), v=v, ver=ver)
    return v


CACHE_S = int(os.environ.get("MAKRO_SIT_CACHE_S", "300"))
_C = {"t": 0.0, "v": None, "ver": None}


def dump(lang="en"):
    """Debug: the cards and the summary as JSON (python3 -m makrosit.tumac)."""
    M = snapshot()
    cs = cards(M, lang)
    return json.dumps({"summary": summary(M, lang, cs), "cards": cs}, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    print(dump(sys.argv[1] if len(sys.argv) > 1 else "en"))
