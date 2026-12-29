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

28.12.: no liquidations here any more (the card with the sums per exchange, its reason and its weight in the state): how many bets
failed and where the next ones could is what named accounts publish on X (likvidacije/, ui/likvidacije.py).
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
NEUTRAL = 8 * HL_BASE   # the same for 8 hours, 0.01 %: what the exchanges ask while neither side leads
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


def _pola(x):
    """Hyperliquid's open interest as the other exchanges count it (makrosit/collect.HL_OBJE)."""
    from makrosit.collect import HL_OBJE
    return None if x is None else x / HL_OBJE


STALNO = {"likv_test": 3 * D, "odbijanje": 3 * D, "novac": 45 * D}     # 28.12.: these three stayed on the page for ever once their job stopped


def snapshot(now=None, path=None, market_path=None, mjesto=None):
    """M: the fresh stored data (see the module text); {"status": {}} when there is no database yet. mjesto (28.12.): where it will be shown;
    only what may stand there goes in (makrosit/izvori). None = our own calculation."""
    from makrosit import collect as C
    from makrosit import izvori as I
    now = int(now or time.time())
    con = C.ro(path)
    M = {"now": now, "mjesto": mjesto, "fng": _fng(market_path, now) if I.smije(("altme",), mjesto) else []}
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
        red = {}

        def row(src):       # the newest good row as this place may read it
            if src not in red:
                ts, d = C.latest(con, src)
                d = None if ts and now - ts > STALNO.get(src, now) else d
                red[src] = I.procisti(src, d, mjesto)
            return red[src]

        def fresh(src):
            return None if st.get(src, {}).get("stale", True) else row(src)
        for src in list(st):                 # a source that may not stand here is not "late": the page never names it
            if row(src) is None and not I.smije(I.od(src, C.latest(con, src)[1]), mjesto):
                del st[src]
        bn, by, okx, hl = fresh("binance"), fresh("bybit"), fresh("okx"), fresh("hyperliquid")
        bf = row("povijest") or {}            # the one-off backfill: history, never "late"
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
                    oi[c]["hyperliquid"] = _pola(hl[c].get("oi_usd"))
        # 28.12.: one call in place of ten requests to four exchanges (makrosit/cgburze)
        nove = I.novo("funding") and I.smije(("coingecko", "hyperliquid"), mjesto)
        M["funding"] = {c: {k: v for k, v in d.items() if v is not None} for c, d in fund.items()}
        M["oi_now"] = {c: {k: v for k, v in d.items() if v is not None} for c, d in oi.items()}
        # daily funding history per 8 h: OKX settlements, Binance (backfill + hourly readings), Hyperliquid
        fh = row("okx_fhist") or {}
        since30 = now - 32 * D
        fd = {}
        for c in C.COINS:
            okx_d = C.daily_mean(p for p in fh.get(c) or [] if p[0] >= since30)
            bn_d = merge_daily((bf.get("bn_fund") or {}).get(c),
                               C.daily_mean(C.field_series(con, "binance", ("funding", c), since30)) if I.smije(("binance",), mjesto) else [])
            fd[c] = okx_d if len(okx_d) >= len(bn_d) else bn_d
        M["funding_hist"] = {c: fh.get(c) or [] for c in C.COINS}   # the raw settlements (ranked against)
        M["funding_daily"] = fd
        # per coin: Hyperliquid (one venue for every coin, so they compare) with Binance for the majors
        hl_rows = {}   # hourly Hyperliquid funding per coin, read in one pass over its rows (not once per coin)
        for ts, data in con.execute("SELECT ts, data FROM snap WHERE src='hyperliquid' AND ok=1 AND ts >= ?",
                                    (since30,)) if I.smije(("hyperliquid",), mjesto) else ():
            try:
                d = json.loads(data)
            except (ValueError, TypeError):
                continue
            for c, v in d.items():
                if isinstance(v, dict) and isinstance(v.get("funding_h"), (int, float)):
                    hl_rows.setdefault(c, []).append((ts, v["funding_h"]))
        if nove:
            from makrosit import cgburze
            hl_dani = {c: [(t, x) for t, x in (bf.get("hl_fund") or {}).get(c) or []] + (hl_rows.get(c) or []) for c in C.COINS}
            M.update(cgburze.za_stranicu(con, hl, hl_dani, now), burze_popis=1)
            M["funding_hist"], fund, okx = {}, {c: M["funding"].get(c) or {} for c in MAJORS}, None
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
        if bn_oi and not nove:
            M["oi_hist_binance"] = bn_oi
        bls = merge_daily(bf.get("bn_ls"), (bn or {}).get("ls"))
        if bn and bls and not nove:
            M["ls_binance"] = bls
        if hl:
            M["btc"] = {"price": (hl.get("BTC") or {}).get("mark"), "chg24": (hl.get("BTC") or {}).get("chg24")}
            M["sol"] = {"price": (hl.get("SOL") or {}).get("mark"), "chg24": (hl.get("SOL") or {}).get("chg24")}
            M["eth"] = {"price": (hl.get("ETH") or {}).get("mark"), "chg24": (hl.get("ETH") or {}).get("chg24")}
            prev = C.near(con, "hyperliquid", now - 24 * H) or {}
            M["memes"] = {k: {**v, "oi_usd": _pola(v.get("oi_usd")), "oi_prev": _pola((prev.get(k) or {}).get("oi_usd"))} for k, v in hl.items() if k in C.MEMES}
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
                kb["ex"] = {ex: v for ex, v in kb["ex"].items() if I.burza(ex, mjesto)}
                if kb["ex"]:
                    M["knjige"] = kb
        except sqlite3.Error:
            pass
        from makrosit import hltok      # 28.12.: who starts the trading, buyers or sellers
        M["tok"] = hltok.view(con, now) if I.smije(("hyperliquid",), mjesto) else None
        kj = fresh("knjiga") if I.novo("knjiga") else None        # 28.12.: three coins on Hyperliquid in place of Solana on six exchanges (makrosit/hlknjiga.py)
        if I.novo("knjiga"):
            M.pop("knjige", None), M.pop("zidovi", None)
        if kj:
            from makrosit import hlknjiga
            t0 = con.execute("SELECT MIN(ts) FROM knj_h").fetchone()[0]
            M["knjiga"] = {"ts": C.latest(con, "knjiga")[0], "od": t0, "red": hlknjiga.stanje(con, now, kj)}
            z = hlknjiga.za_karticu(kj)
            if z:
                M["zidovi"] = z
        if I.novo("signali"):  # 28.12.: the same signs on Hyperliquid's candles (makrosit/hlsignali.py)
            if fresh("signali_hl"):
                from makrosit import signali
                M["signali"] = I.procisti("signali_hl", signali.stored(con, signali.HL), mjesto)
        elif fresh("signali"):   # 25.12.: signs on the chart and volume by price (makrosit/signali.py)
            from makrosit import signali
            try:
                M["signali"] = I.procisti("signali", signali.stored(con), mjesto)
            except (sqlite3.Error, ValueError):
                pass
        try:   # 25.12.: the 30 largest coins (makrosit/top30.py); the state carries its own time
            from makrosit import top30cg
            M["top30"] = top30cg.za_mjesto(con, now, mjesto)
        except (sqlite3.Error, ValueError):
            pass
        kr = fresh("korel")
        if kr:
            M["korel"] = kr
        hr = fresh("hl_karta") if I.novo("likvidacije") else None      # 28.12.: how many bets would break, from real positions (makrosit/likvhl.py)
        if hr:
            M["hrpe"] = dict(hr, ts=C.latest(con, "hl_karta")[0])
            k = M.get("kitovi")           # its 120 accounts are chosen by wealth and hold 10 % of the bets on a rise and 20 % of those on a fall of Bitcoin, the ones of the block 56 and
            if k:                         # 59 %: for the coins of the block two readings would say two things about the same players
                M["kitovi"] = {**k, "coins": {c: v for c, v in (k.get("coins") or {}).items() if c not in hr["coini"]}, "top": [p for p in k.get("top") or [] if p.get("coin") not in hr["coini"]],
                               "samo_memes": 1}
        nv = row("novac")                    # monthly numbers: the last good reading (STALNO)
        if nv:
            M["novac"] = nv
        ob = row("odbijanje")                # 18.12.: nightly, years of history: the last good run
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
        # 28.12. (makrosit/male.py): each word of "novo" turns one old card into its replacement
        from makrosit import male
        if I.novo("sati"):
            M.pop("cbp", None)
            M["sati"] = male.sati(con, now) if I.smije(("hyperliquid",), mjesto) else None
        if I.novo("pomak"):
            M.pop("dvol", None)
            M["pomak"] = male.pomak(con, now) if I.smije(("hyperliquid",), mjesto) else None
        if I.novo("stabilne"):
            M["stable"] = (male.stabilne(con, now) if I.smije(("coingecko", "vlastito"), mjesto) else None) or {}
            M["stable_dva"] = 1
        if I.novo("dionice"):
            M["fred"] = {**(M.get("fred") or {}), "SP500": male.dionice(con, now) if I.smije(("hyperliquid",), mjesto) else []}
            M["ugovor"] = 1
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
    a = abs(x)                                   # the unit follows the number as shown: 999.97 million is 1.0 billion, not 1,000.0 million
    if a >= 9.9995e8:
        s, u = num(x / 1e9, lang, 1 if a < 1e11 else 0), (" mlrd. $" if lang == "hr" else "B")
    elif a >= 9.995e5:
        s, u = num(x / 1e6, lang, 1), (" mil. $" if lang == "hr" else "M")
    elif a >= 999.5:
        s, u = num(x / 1e3, lang, 0), (" tis. $" if lang == "hr" else "k")
    else:
        s, u = num(x, lang, 2 if a < 10 else 0), (" $" if lang == "hr" else "")
    return f"{s}{u}" if lang == "hr" else f"{'-' if s[0] == '-' else ''}${s.lstrip('-')}{u}"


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
         "a fall (shorts); when it is negative, shorts pay longs. When neither side is stronger, longs pay about 0.01% per 8 hours. More "
         "than that means that bets on a rise are more in demand; less, above all below zero, that bets on a fall are.",
    # 28.12.: who pays whom in words, the traders' words in brackets; no advice and nothing nobody measured. A small positive fee is the one the exchanges set for a market in which neither
    # side leads (NEUTRAL): in 695 of 732 hours in which this card called it small and positive (18 Nov to 28 Dec) the contract was cheaper than Bitcoin itself, so the sellers were the
    # keener side; and nobody counts people. So: who pays, and how the fee stands to that base (under it the contract was cheaper in all of 681 hours of BTC, SOL and DOGE, above it
    # dearer in all 4). The count in means["hot"]: daily closes on the exchange we read, its own trades only,
    # 7 May 2023 to 27 Dec 2026; the mean change of DOGE, PEPE and SHIB (at least two of them) against Bitcoin's; worse than it on 24 of 31 days, on all 1,331 days on 718
    cur={"hot": "Positive and elevated: those who bet on a rise pay a sizeable fee to those who bet on a fall (longs pay shorts). "
                "When there are many such bets, a sudden fall closes a lot of them at once (a long squeeze).",
         "pos": "Positive but small: those who bet on a rise pay a small fee to those who bet on a fall (longs pay shorts).",
         "neg": "Negative: shorts pay longs, so those who bet on a fall pay those who bet on a rise. Bets on a fall are more in demand "
                "now; if the price rises suddenly, the exchange closes such bets, and that can push it up even more (a short squeeze).",
         "zero": "Around zero: neither side pays much."},
    baza="When neither side is stronger, the fee is about 0.01% per 8 hours; {sad}.",
    sad={"low": "now it is lower", "normal": "that is what it is now", "high": "now it is higher"},
    hist={"high": "The fee is higher than on most days {p}.", "normal": "The fee is close to its usual level {p}.",
          "low": "The fee is lower than on most days {p}."},
    hist_hl={"high": "On one large exchange the fee is higher than on most days {p}.", "normal": "On one large exchange the fee is close to its usual level {p}.",
             "low": "On one large exchange the fee is lower than on most days {p}."},
    sol={"pos": "On Solana longs pay.", "neg": "On Solana shorts pay.", "zero": "On Solana it is around zero."},
    means={"hot": "On the 31 days when Bitcoin fell at least 5%, DOGE, PEPE and SHIB together did worse than it 24 times; usually that is about 17 of 31 days "
                  "(May 2023 to December 2026).",
           "pos": "A small fee does not show where the price will go.",
           "zero": "A small fee does not show where the price will go.",
           "neg": "A sudden rise can close many bets on a fall at once and lift the price fast. That is forced buying, not new "
                  "demand."},
    sub="average per 8 hours across exchanges", sub_hl="one large exchange, per 8 hours",
    cap="Bitcoin, daily average per 8 hours", cap_hl="Bitcoin on one large exchange, daily average per 8 hours", cap_ex="Now, per exchange (per 8 h)", jos="One more",
    od="The average of all exchanges is collected only since {d}; the comparison with past days appears once there are enough of them.",
)
TX["hr"]["funding"] = dict(
    title="Funding rate: Bitcoin i Solana",
    what="Trajni futuresi nikad ne istječu, pa svakih nekoliko sati jedna strana drugoj plaća malu naknadu koja drži "
         "cijenu futuresa blizu prave cijene. Kad je pozitivan, oni koji se klade na rast (longovi) plaćaju onima koji "
         "se klade na pad (shortovima); kad je negativan, shortovi plaćaju longovima. Kad nijedna strana nije jača, longovi plaćaju oko "
         "0,01\u00a0% na 8 sati. Više od toga znači da je traženija oklada na rast, a manje, pogotovo ispod nule, da je traženija oklada na pad.",
    cur={"hot": "Pozitivan i povišen: oni koji se klade na rast plaćaju osjetnu naknadu onima koji se klade na pad (longovi plaćaju "
                "shortovima). Kad je takvih oklada puno, nagli pad ih zatvori mnogo odjednom (long squeeze).",
         "pos": "Pozitivan, ali malen: oni koji se klade na rast plaćaju sitnu naknadu onima koji se klade na pad (longovi plaćaju "
                "shortovima).",
         "neg": "Negativan: oni koji se klade na pad plaćaju naknadu onima koji se klade na rast (shortovi plaćaju longovima). "
                "Oklada na pad sada je traženija; ako cijena naglo naraste, burza takve oklade zatvara i to je može podići "
                "još više (short squeeze).",
         "zero": "Oko nule: nijedna strana ne plaća puno."},
    baza="Kad nijedna strana nije jača, naknada je oko 0,01\u00a0% na 8 sati; {sad}.",
    sad={"low": "sada je manja", "normal": "toliko je i sada", "high": "sada je veća"},
    hist={"high": "Naknada je veća nego većinu dana {p}.", "normal": "Naknada je blizu uobičajene razine {p}.",
          "low": "Naknada je manja nego većinu dana {p}."},
    hist_hl={"high": "Na jednoj velikoj burzi naknada je veća nego većinu dana {p}.", "normal": "Na jednoj velikoj burzi naknada je blizu uobičajene razine {p}.",
             "low": "Na jednoj velikoj burzi naknada je manja nego većinu dana {p}."},
    sol={"pos": "Na Solani plaćaju oni koji se klade na rast.", "neg": "Na Solani plaćaju oni koji se klade na pad.", "zero": "Na Solani je oko nule."},
    means={"hot": "Na 31 dan kad je Bitcoin pao barem 5\u00a0%, DOGE, PEPE i SHIB zajedno prošli su lošije od njega 24 puta; inače je to oko 17 od 31 dana "
                  "(od svibnja 2023. do prosinca 2026.).",
           "pos": "Iz male naknade ne vidi se kamo će cijena.",
           "zero": "Iz male naknade ne vidi se kamo će cijena.",
           "neg": "Nagli rast može odjednom zatvoriti puno oklada na pad i brzo podići cijenu. To je prisilna kupnja, a ne nova "
                  "potražnja."},
    sub="prosjek po 8 sati na burzama", sub_hl="jedna velika burza, po 8 sati",
    cap="Bitcoin, dnevni prosjek po 8 sati", cap_hl="Bitcoin na jednoj velikoj burzi, dnevni prosjek po 8 sati", cap_ex="Sada, po burzi (po 8 sati)", jos="Još jedna",
    od="Prosjek svih burzi skupljamo tek od {d}; usporedba s prošlim danima pojavit će se kad ih bude dovoljno.",
)
TX["en"]["fcoins"] = dict(
    title="Funding per coin: who pays whom",
    what="The same fee on the futures of single coins: Bitcoin, Ether, Solana and popular meme coins. A bar to the right means that those who "
         "bet on a rise pay (longs), a bar to the left that those who bet on a fall pay (shorts). A small bar to the right is normal even "
         "when neither side is stronger.",
    line="Longs pay on {a} of {n} coins, shorts on {b}.",
    hot="Longs pay the most on {names}: bets on a rise are most in demand there.",
    neg="Shorts pay on {names}: bets on a fall are more in demand there.",
    calm="On no coin is one side much more in demand than the other right now.",
    unusual="Higher than this coin's own recent days: {names}.", nitko="Nobody pays on {names} right now.",
    means={"high": "A meme coin with many bets on a rise can drop hard when the exchange closes them.",
           "neg": "A meme coin with many bets on a fall can jump when the exchange closes them. That is forced buying, not new demand.",
           "normal": "On the meme coins neither side is much more in demand now."},
    tags={"long": "longs pay", "short": "shorts pay"}, mark="higher than usual for this coin",
    cap="Now, per 8 hours (one large exchange; Bitcoin, Ether and Solana averaged with others)", cap_hl="Now, per 8 hours (one large exchange)",
)
TX["hr"]["fcoins"] = dict(
    title="Funding po coinu: tko kome plaća",
    what="Ista naknada na futuresima pojedinih coina: Bitcoina, Ethera, Solane i popularnih meme coina. Stupac udesno znači da plaćaju oni "
         "koji se klade na rast (longovi), a stupac ulijevo da plaćaju oni koji se klade na pad (shortovi). Mali stupac udesno običan je "
         "i kad nijedna strana nije jača.",
    line="Longovi plaćaju na {a} od {n} coina, shortovi na {b}.",
    hot="Longovi najviše plaćaju na {names}: ondje je oklada na rast najtraženija.",
    neg="Shortovi plaćaju na {names}: ondje je oklada na pad traženija.",
    calm="Trenutačno ni na jednom coinu jedna strana nije puno traženija od druge.",
    unusual="Viši nego zadnjih dana za sam coin: {names}.", nitko="Sada ne plaća nitko: {names}.",
    means={"high": "Meme coin s puno oklada na rast može naglo pasti kad ih burza zatvori.",
           "neg": "Meme coin s puno oklada na pad može naglo skočiti kad ih burza zatvori. To je prisilna kupnja, a ne nova potražnja.",
           "normal": "Na meme coinima sada nijedna strana nije puno traženija."},
    tags={"long": "plaćaju longovi", "short": "plaćaju shortovi"}, mark="viši nego inače za taj coin",
    cap="Sada, po 8 sati (jedna velika burza; Bitcoin, Ether i Solana u prosjeku s ostalima)", cap_hl="Sada, po 8 sati (jedna velika burza)",
)
TX["en"]["memes"] = dict(
    title="Money bet on meme coin futures",
    what="Open interest of meme coin perpetual futures on one large exchange: how much money is bet on each coin, mostly borrowed, "
         "and how the coin's price moved in the last 24 hours.",
    cur="Most money is bet on {top}; {up} of {n} meme coins are up in the last 24 hours.",
    cur0="Most money is bet on {top}; none of the {n} meme coins is up in the last 24 hours.",
    chg="Altogether {c} versus 24 hours ago.",
    means="Where a lot of borrowed money is bet, moves are sharper in both directions.",
    sub="one large exchange", both=" and ", cap="Open interest now · price change in 24 h",
)
TX["hr"]["memes"] = dict(
    title="Novac uložen u futurese meme coina",
    what="Open interest trajnih futuresa meme coina na jednoj velikoj burzi: koliko je novca uloženo u svaki coin, uglavnom "
         "posuđenog, i kako se cijena coina kretala u zadnja 24 sata.",
    cur="Najviše novca uloženo je u {top}; {up} od {n} meme coina je u plusu u zadnja 24 sata.",
    cur0="Najviše novca uloženo je u {top}; nijedan od {n} meme coina nije u plusu u zadnja 24 sata.",
    chg="Ukupno {c} u odnosu na prije 24 sata.",
    means="Gdje je u okladama puno posuđenog novca, pomaci su oštriji na obje strane.",
    sub="jedna velika burza", both=" i ", cap="Open interest sada · promjena cijene u 24 h",
)
TX["en"]["oi"] = dict(
    title="Open interest: Bitcoin",
    what="How much money is currently bet on Bitcoin futures, mostly with borrowed money.",
    cur="{v} is bet on Bitcoin futures on the exchanges we read.", chg="On one large exchange, {c} in a week.",
    hist={"high": "More than on most days {p}.",
          "normal": "About as much as usual {p}.",
          "low": "Less than on most days {p}."},          # 28.12.: how many are open, never that they were closed (the Bitcoin card counts that)
    means={"high": "When a lot of borrowed money is bet, a small drop can set off a chain of forced sales.",
           "normal": "Nothing unusual from this side today.",
           "low": "Less borrowed money also means fewer bets that the exchange can close by force.",
           "jedna": "That is only one large exchange; on others it may be different.",
           None: "Whether that is a lot or a little we will be able to say once there are enough days."},
    jos="One more exchange", jos_u="one more large exchange", sama="one large exchange", i=" and ", zaj=" together", cap="OKX, daily", cap_ex="Now, per exchange",
)
TX["hr"]["oi"] = dict(
    title="Open interest: Bitcoin",
    what="Koliko je novca trenutačno uloženo u Bitcoin futurese, uglavnom posuđenim novcem.",
    cur="Na Bitcoin futuresima na burzama koje čitamo uloženo je {v}.", chg="Na jednoj velikoj burzi {c} u tjedan dana.",
    hist={"high": "Više nego većinu dana {p}.",
          "normal": "Otprilike koliko i inače {p}.",
          "low": "Manje nego većinu dana {p}."},
    means={"high": "Kad je u okladama puno posuđenog novca, mali pad može pokrenuti lanac prisilnih prodaja.",
           "normal": "S ove strane danas nema ničeg neobičnog.",
           "low": "Manje posuđenog novca znači i manje oklada koje burza može zatvoriti silom.",
           "jedna": "To je samo jedna velika burza; na drugima može biti drukčije.",
           None: "Je li to puno ili malo, moći ćemo reći kad skupimo dovoljno dana."},
    jos="Još jedna burza", jos_u="još jedna velika burza", sama="jedna velika burza", i=" i ", zaj=" zajedno", cap="OKX, po danu", cap_ex="Sada, po burzi",
)
TX["en"]["ls"] = dict(
    title="Long/short ratio: Bitcoin",
    what="How many trader accounts bet on a rise for every account that bets on a fall.",
    cur={"long": "{v} accounts bet on a rise for every account betting on a fall: the crowd leans long.",
         "short": "Only {v} accounts bet on a rise for every account betting on a fall: the crowd leans short."},
    hist={"high": "More than on most days {p}.",
          "normal": "Close to the usual balance {p}.",
          "low": "Fewer than on most days {p}.",
          "low_long": "Fewer than on most days {p}, but the crowd still leans long.",
          "high_short": "More than on most days {p}, but the crowd still leans short."},
    means={"high": "This alone does not show where the price goes.",
           "normal": "No extra signal for meme coins.",
           "low": "This alone does not show where the price goes."},
    sub="long accounts per short account (OKX)", cap="OKX, daily · the dashed line is 1 : 1", even="1 : 1",
)
TX["hr"]["ls"] = dict(
    title="Omjer long/short: Bitcoin",
    what="Koliko se trader računa kladi na rast na svaki račun koji se kladi na pad.",
    cur={"long": "{v} računa kladi se na rast na svaki koji se kladi na pad: gomila je nagnuta prema longu.",
         "short": "Samo {v} računa kladi se na rast na svaki koji se kladi na pad: gomila je nagnuta prema shortu."},
    hist={"high": "Više nego većinu dana {p}.",
          "normal": "Blizu uobičajenog odnosa {p}.",
          "low": "Manje nego većinu dana {p}.",
          "low_long": "Manje nego većinu dana {p}, ali gomila je i dalje nagnuta prema longu.",
          "high_short": "Više nego većinu dana {p}, ali gomila je i dalje nagnuta prema shortu."},
    means={"high": "Samo iz toga se ne vidi kamo će cijena.",
           "normal": "Nema dodatnog signala za meme coine.",
           "low": "Samo iz toga se ne vidi kamo će cijena."},
    sub="long računa na jedan short račun (OKX)", cap="OKX, po danu · isprekidana crta je 1 : 1", even="1 : 1",
)
TX["en"]["cbp"] = dict(
    title="Coinbase premium",
    what="The difference between Bitcoin's price on Coinbase, where many US investors and funds buy, and on Binance, "
         "which is used worldwide.",
    cur={"pos": "Bitcoin is a little more expensive on Coinbase than on Binance.",
         "neg": "Bitcoin is a little cheaper on Coinbase than on Binance.",
         "zero": "Bitcoin costs about the same on Coinbase and Binance."},
    hist={"high": "The gap is higher than on most days {p}.", "normal": "The gap is close to usual {p}.",
          "low": "The gap is lower than on most days {p}."},
    means={"pos": "This alone does not show where the price goes.",
           "zero": "No extra signal for meme coins.",
           "neg": "This alone does not show where the price goes."},
    sub="Coinbase (USD) vs Binance (USDT), BTC", cap="Per day: above the line Bitcoin costs more on Coinbase",
)
TX["hr"]["cbp"] = dict(
    title="Coinbase premija",
    what="Razlika između cijene Bitcoina na Coinbaseu, gdje kupuju mnogi američki ulagači i fondovi, i na Binanceu, "
         "koji se koristi u cijelom svijetu.",
    cur={"pos": "Bitcoin je na Coinbaseu malo skuplji nego na Binanceu.",
         "neg": "Bitcoin je na Coinbaseu malo jeftiniji nego na Binanceu.",
         "zero": "Bitcoin na Coinbaseu i Binanceu košta otprilike isto."},
    hist={"high": "Razlika je veća nego većinu dana {p}.", "normal": "Razlika je blizu uobičajene {p}.",
          "low": "Razlika je manja nego većinu dana {p}."},
    means={"pos": "Samo iz toga se ne vidi kamo će cijena.",
           "zero": "Nema dodatnog signala za meme coine.",
           "neg": "Samo iz toga se ne vidi kamo će cijena."},
    sub="Coinbase (USD) prema Binanceu (USDT), BTC", cap="Po danu: iznad crte Bitcoin je skuplji na Coinbaseu",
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
    now={"high": "There are more digital dollars (stablecoins) than a month ago.",
         "normal": "There are about as many digital dollars (stablecoins) as a month ago.",
         "low": "There are fewer digital dollars (stablecoins) than a month ago."},        # 28.12.: counted; whether that money is new or whose it is nobody read
    sol={"high": "On Solana there are more of them.", "normal": "On Solana there are about as many of them.",
         "low": "On Solana there are fewer of them."},
    means={"high": "There is more money that can buy coins at once. It does not say what will be bought.", "normal": "No extra signal for meme coins.",
           "low": "There is less money that can buy coins at once."},
    sub="{c} in 30 days", sub_sol="on Solana {s}", cap="All chains, daily",
)
TX["hr"]["stable"] = dict(
    title="Ponuda stablecoina",
    what="Stablecoini su kripto dolari (USDT, USDC i drugi); njihova ukupna ponuda je novac parkiran na blockchainu, "
         "spreman za kupnju.",
    now={"high": "Digitalnih dolara (stablecoina) više je nego prije mjesec dana.",
         "normal": "Digitalnih dolara (stablecoina) otprilike je koliko i prije mjesec dana.",
         "low": "Digitalnih dolara (stablecoina) manje je nego prije mjesec dana."},
    sol={"high": "Na Solani ih je više.", "normal": "Na Solani ih je otprilike jednako.", "low": "Na Solani ih je manje."},
    means={"high": "Više je novca kojim se odmah mogu kupiti coini. Ne govori što će se kupiti.", "normal": "Nema dodatnog signala za meme coine.",
           "low": "Manje je novca kojim se odmah mogu kupiti coini."},
    sub="{c} u 30 dana", sub_sol="na Solani {s}", cap="Svi blockchaini, po danu",
)
TX["en"]["fng"] = dict(
    title="Fear & Greed index",
    what="A 0-100 score of the crypto market's mood, built from prices, volatility, volume and social media.",
    now={"low": "The market is fearful.", "normal": "The mood is neither very fearful nor very greedy.", "high": "The market is greedy."},
    means={"low": "Our measurements have not shown that fear tells where the price goes next.",
           "normal": "No extra signal for meme coins.",
           "high": "Our measurements have not shown that greed tells where the price goes next."},
    labels={"Extreme Fear": "Extreme fear", "Fear": "Fear", "Neutral": "Neutral", "Greed": "Greed",
            "Extreme Greed": "Extreme greed"},
    scale=("fear", "neutral", "greed"), cap="Daily",
)
TX["hr"]["fng"] = dict(
    title="Indeks straha i pohlepe",
    what="Ocjena raspoloženja kripto tržišta od 0 do 100, iz cijena, volatilnosti, volumena i društvenih mreža.",
    now={"low": "Na tržištu vlada strah.", "normal": "Raspoloženje nije ni jako uplašeno ni jako pohlepno.", "high": "Na tržištu vlada pohlepa."},
    means={"low": "Naša mjerenja nisu pokazala da strah govori kamo će cijena.",
           "normal": "Nema dodatnog signala za meme coine.",
           "high": "Naša mjerenja nisu pokazala da pohlepa govori kamo će cijena."},
    labels={"Extreme Fear": "Ekstremni strah", "Fear": "Strah", "Neutral": "Neutralno", "Greed": "Pohlepa",
            "Extreme Greed": "Ekstremna pohlepa"},
    scale=("strah", "neutralno", "pohlepa"), cap="Po danu",
)
TX["en"]["dom"] = dict(
    title="Bitcoin dominance",
    what="Bitcoin's share of the value of the whole crypto market.",
    cur="Bitcoin makes up {v} of the whole crypto market.",
    now={"high": "It has grown this week: Bitcoin makes up more of the whole market.", "normal": "It has hardly changed this week.",
         "low": "It has shrunk this week: the rest makes up more of the whole market."},
    means={"high": "This alone does not show how meme coins are doing.", "normal": "No extra signal for meme coins.",
           "low": "This alone does not show how meme coins are doing.",          # the rest is also the digital dollars, whose price does not move
           None: "The direction appears once a few days of readings are in."},
    sub="{c} in 7 days", cap="Our readings",
)
TX["hr"]["dom"] = dict(
    title="Dominacija Bitcoina",
    what="Udio Bitcoina u vrijednosti cijelog kripto tržišta.",
    cur="Bitcoin čini {v} vrijednosti cijelog kripto tržišta.",
    now={"high": "Ovaj je tjedan porasla: Bitcoin čini veći dio cijelog tržišta.", "normal": "Ovaj se tjedan jedva promijenila.",
         "low": "Ovaj je tjedan pala: ostatak čini veći dio cijelog tržišta."},
    means={"high": "Samo iz toga se ne vidi kako prolaze meme coini.", "normal": "Nema dodatnog signala za meme coine.",
           "low": "Samo iz toga se ne vidi kako prolaze meme coini.",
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
    means={"high": "Crypto often moves together with stocks.", "normal": "No push either way.", "low": "Crypto often moves together with stocks."},
    sub="{c} in 30 days", cap="Daily",
)
TX["hr"]["spx"] = dict(
    title="S&P 500",
    what="Dionički indeks 500 najvećih američkih tvrtki; pokazuje jesu li veliki ulagači raspoloženi za rizik.",
    now={"high": "Dionice su zadnjih mjesec dana porasle: ulagači preuzimaju rizik.", "normal": "Dionice su se zadnjih "
         "mjesec dana kretale postrance.", "low": "Dionice su zadnjih mjesec dana pale: ulagači su oprezni."},
    means={"high": "Kripto se često kreće zajedno s dionicama.", "normal": "Nema pritiska ni na jednu stranu.", "low": "Kripto se često kreće zajedno s dionicama."},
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
TX["en"]["oi"].update(what_sve="How much money is currently bet on Bitcoin futures, mostly borrowed. Each exchange publishes its own number, and we cannot check them.", ostale="Other larger exchanges", cur_sve="On all larger exchanges together {v} is bet on Bitcoin futures.", sub_sve="all larger exchanges together",
                      chg_sve="Counted in bitcoins, {c} in a week.", chg_hl="On one large exchange, counted in bitcoins, {c} in a week.",
                      cap_sve="All larger exchanges, in bitcoins, daily", cap_hl="One large exchange, in bitcoins, daily",
                      hist_hl={"high": "There that is more than on most days {p}.", "normal": "There that is about as much as usual {p}.",
                               "low": "There that is less than on most days {p}."})
TX["hr"]["oi"].update(what_sve="Koliko je novca trenutačno uloženo u Bitcoin futurese, uglavnom posuđenog. Svaka burza sama objavljuje svoju brojku, a mi ih ne možemo provjeriti.", ostale="Ostale veće burze", cur_sve="Na Bitcoin futuresima na svim većim burzama zajedno uloženo je {v}.", sub_sve="sve veće burze zajedno",
                      chg_sve="Izraženo u bitcoinima, {c} u tjedan dana.", chg_hl="Na jednoj velikoj burzi, izraženo u bitcoinima, {c} u tjedan dana.",
                      cap_sve="Sve veće burze, u bitcoinima, po danu", cap_hl="Jedna velika burza, u bitcoinima, po danu",
                      hist_hl={"high": "Ondje je to više nego većinu dana {p}.", "normal": "Ondje je to otprilike kao i inače {p}.",
                               "low": "Ondje je to manje nego većinu dana {p}."})
TX["en"]["stable"].update(title_dva="Supply of the two largest digital dollars", cap_dva="USDT and USDC, all chains, daily", samo="There are {v} of USDT and USDC in all.",
                          what_dva="USDT and USDC are crypto dollars, by far the two largest; their supply is money parked on-chain, ready to buy.")
TX["hr"]["stable"].update(title_dva="Ponuda dva najveća digitalna dolara", cap_dva="USDT i USDC, svi lanci, po danu", samo="USDT-a i USDC-a ukupno ima {v}.",
                          what_dva="USDT i USDC su kripto dolari, uvjerljivo dva najveća; njihova ukupna ponuda je novac koji čeka na lancu, spreman za kupnju.")
TX["en"]["spx"].update(title_ug="US stocks", what_ug="The price of a contract that follows the 500 largest US companies. It is traded at night and on weekends too, so it can differ a little "
                       "from the stock market itself.")
TX["hr"]["spx"].update(title_ug="Američke dionice", what_ug="Cijena ugovora koji prati 500 najvećih američkih tvrtki. Trguje se i noću i vikendom, pa se može malo razlikovati od same "
                       "burze.")
FRED_CUR = {"en": "Latest reading: {v}.", "hr": "Zadnje očitanje: {v}."}
NOHIST = {"en": "History is still being collected (since {d}); the comparison with past days appears once there is "
                "enough of it.",
          "hr": "Povijest se tek skuplja (od {d}); usporedba s prošlim danima pojavit će se kad je bude dovoljno."}

# reasons for the summary: (card key, level) -> phrase. 28.12.: each says what was read, in plain words, never where money goes or who is selling
REASON = {
    "en": {("funding", "high"): "those who bet on a rise in Bitcoin pay more than usual",
           ("funding", "neg"): "those who bet on a fall in Bitcoin pay those who bet on a rise",
           ("funding", "low"): "those who bet on a rise in Bitcoin pay less than usual",
           ("fcoins", "high"): "on several meme coins those who bet on a rise pay a lot",
           ("fcoins", "neg"): "on several meme coins those who bet on a fall pay",
           ("oi", "high"): "more bets with borrowed money are open than usual",
           ("oi", "low"): "fewer bets with borrowed money are open than usual",
           ("ls", "high"): "on one large exchange more small traders than usual bet on a rise",
           ("ls", "low"): "on one large exchange more small traders than usual bet on a fall",
           ("fng", "low"): "the Fear & Greed index shows fear",
           ("fng", "high"): "the Fear & Greed index shows greed",
           ("dxy", "high"): "the US dollar has strengthened",
           ("us10y", "high"): "interest on US government bonds has risen",
           ("spx", "low"): "US stocks have fallen",
           ("dom", "high"): "Bitcoin's share of the whole market has grown",
           ("stable", "low"): "the supply of digital dollars is shrinking",
           ("cbp", "low"): "Bitcoin is cheaper on a US exchange than elsewhere"},
    "hr": {("funding", "high"): "oni koji se klade na rast Bitcoina plaćaju više nego inače",
           ("funding", "neg"): "oni koji se klade na pad Bitcoina plaćaju onima koji se klade na rast",
           ("funding", "low"): "oni koji se klade na rast Bitcoina plaćaju manje nego inače",
           ("fcoins", "high"): "na nekoliko meme coina oni koji se klade na rast plaćaju puno",
           ("fcoins", "neg"): "na nekoliko meme coina plaćaju oni koji se klade na pad",
           ("oi", "high"): "otvorenih oklada s posuđenim novcem više je nego inače",
           ("oi", "low"): "otvorenih oklada s posuđenim novcem manje je nego inače",
           ("ls", "high"): "na jednoj velikoj burzi na rast se kladi više malih tradera nego inače",
           ("ls", "low"): "na jednoj velikoj burzi na pad se kladi više malih tradera nego inače",
           ("fng", "low"): "indeks straha i pohlepe pokazuje strah",
           ("fng", "high"): "indeks straha i pohlepe pokazuje pohlepu",
           ("dxy", "high"): "američki dolar je ojačao",
           ("us10y", "high"): "kamate na američke državne obveznice su porasle",
           ("spx", "low"): "američke dionice su pale",
           ("dom", "high"): "udio Bitcoina u cijelom tržištu je porastao",
           ("stable", "low"): "ponuda digitalnih dolara se smanjuje",
           ("cbp", "low"): "Bitcoin je na američkoj burzi jeftiniji nego drugdje"},
}
JEDNA = {"en": "on one large exchange {r}", "hr": "na jednoj velikoj burzi {r}"}        # a reason whose level comes from one exchange's past (28.12.; the card's "jedna")
SPOJ = {"en": ", and ", "hr": ", a "}
# state -> [(card key, level, weight)]
STATE_RULES = {
    "washed": [("fng", "low", 2), ("funding", "neg", 1), ("funding", "low", 1), ("oi", "low", 1),
               ("ls", "low", 1), ("fcoins", "neg", 1)],
    "overheated": [("funding", "high", 2), ("fcoins", "high", 1), ("ls", "high", 1), ("oi", "high", 1),
                   ("fng", "high", 1)],
    "riskoff": [("dxy", "high", 1), ("us10y", "high", 1), ("spx", "low", 1), ("dom", "high", 1), ("stable", "low", 1),
                ("cbp", "low", 1)],
}
STATE_ORDER = ("washed", "overheated", "riskoff")
# state -> (label, text). 28.12.: a third sentence used to say what it means for meme coins ("the riskiest backdrop", "they move mostly on their own news", "the riskiest lose most");
# nobody had measured any of it, and what was measured stands in its own block, so it is gone. "It looks like": the state is reached by several different signs together.
STATE = {
    "en": {"calm": ("Calm", "No strong warning sign in borrowed money, mood or traditional markets."),
           "overheated": ("Many bets on a rise", "More bets with borrowed money are open than usual, and those who bet on a rise pay more. If the price falls suddenly, the exchange "
                          "closes such bets by force, so the fall can be stronger."),
           # 25.12. (vlasnik odobrio): no "bottoms often form": the page's own measurement says a bottom cannot be told
           "washed": ("Fear, fewer bets than usual", "Fear dominates, and fewer bets with borrowed money are open than "
                      "usual. That does not reliably tell where the price goes next."),
           "riskoff": ("Pressure from outside crypto", "The pressure comes from outside crypto: from the dollar, interest rates or stocks. That does not reliably tell where "
                       "the price goes next.")},
    "hr": {"calm": ("Mirno", "Nema jakog znaka upozorenja u posuđenom novcu, raspoloženju ni na tradicionalnim tržištima."),
           "overheated": ("Puno oklada na rast", "Otvorenih oklada s posuđenim novcem više je nego inače, a oni koji se klade na rast plaćaju više. Ako cijena naglo padne, burza "
                          "takve oklade zatvara silom, pa pad može biti jači."),
           "washed": ("Strah, manje oklada nego inače", "Vlada strah, a otvorenih oklada s posuđenim novcem manje je nego inače. Iz toga "
                      "se ne može pouzdano reći kamo cijena ide."),
           "riskoff": ("Pritisak izvan kripta", "Pritisak dolazi izvan kripta: s dolara, kamata ili dionica. Iz toga se ne može pouzdano reći kamo cijena ide.")},
}
# 28.12.: a state is reached by different signs together, and only what was read is told. "washed" says two things, fear and few open bets, and comes also with one of them or none;
# "overheated" says two, more bets and a higher fee; "riskoff" comes without the dollar, interest or stocks too (Bitcoin's share grows, digital dollars shrink): then nothing
# presses from outside. A fee is told as a fee: nobody counted people, and each open bet has one side on a rise, so "fewer people bet on a rise" could stand above a card that says
# more bets are open than usual. "{r}": the signs themselves in one sentence (REASON, two at most), so nothing is listed under it a second time
SAMO = {"en": {"strah": ("Fear in the market", "Fear dominates. That does not reliably tell where the price goes next."),
               "malo": ("Fewer bets than usual", "{r}. That does not reliably tell where the price goes next."),
               "niza": ("A lower fee for bets on a rise", "{r}. That does not reliably tell where the price goes next."),
               "pad": ("Those who bet on a fall pay", "{r}. That does not reliably tell where the price goes next."),
               "skuplje": ("Bets on a rise cost more", "{r}. If the price falls suddenly, the exchange closes such bets by force, so the fall can be stronger."),
               "rizik": ("A lot of risk in the market", "Several numbers show that a lot is being risked in the market now. That does not reliably tell where the price goes next."),
               "oprez": ("A cautious market", "Several numbers show that the market is cautious. That does not reliably tell where the price goes next.")},
        "hr": {"strah": ("Strah na tržištu", "Vlada strah. Iz toga se ne može pouzdano reći kamo cijena ide."),
               "malo": ("Manje oklada nego inače", "{r}. Iz toga se ne može pouzdano reći kamo cijena ide."),
               "niza": ("Niža naknada za oklade na rast", "{r}. Iz toga se ne može pouzdano reći kamo cijena ide."),
               "pad": ("Plaćaju oni koji se klade na pad", "{r}. Iz toga se ne može pouzdano reći kamo cijena ide."),
               "skuplje": ("Skuplje oklade na rast", "{r}. Ako cijena naglo padne, burza takve oklade zatvara silom, pa pad može biti jači."),
               "rizik": ("Puno rizika na tržištu", "Nekoliko brojki pokazuje da se na tržištu sada puno riskira. Iz toga se ne može pouzdano reći kamo cijena ide."),
               "oprez": ("Oprez na tržištu", "Nekoliko brojki pokazuje da je tržište oprezno. Iz toga se ne može pouzdano reći kamo cijena ide.")}}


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


def _imenovane(M, jos):
    """[(exchange, its name)] of a list "by exchange". 28.12. (decided): the one we read ourselves has no name in the app. With the new source it is not in a list: its bets
    are in the row of the others, its fee is in the average. The older block adds up only four, so there it is one more (jos)."""
    return [(e, EX_NAME[e] if e != "hyperliquid" else jos) for e in EXCHANGES if e != "hyperliquid" or not M.get("burze_popis")]


NULA = 5e-7            # a fee under this is written as 0,0000 %: nobody pays, so it stands on neither side (28.12.: 11 coins in the sentence, 12 in the picture)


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
    # 28.12.: a value is ranked only in its own past (makrosit/cgburze.za_stranicu), and while that past is ONE exchange's, every sentence and line made of it says so ("jedna").
    # The older block ranks OKX's fee among OKX's own settlements; it used to be the average of all, so the sentence could name nobody
    jedna = (M.get("funding_cije") or {}).get("BTC") != "all"
    svoj, hb = (M.get("funding_rang") or {}).get("BTC") or (btc.get("okx"), last_days((M.get("funding_hist") or {}).get("BTC") or [], 30))
    hl = _hist_level(svoj, [v for _t, v in hb]) if kind != "neg" else None
    line = t["cur"][kind]
    if kind in ("pos", "zero"):          # small: how it stands to the fee of a market in which neither side leads, not who is keener
        line += " " + t["baza"].format(sad=t["sad"]["low" if cur < .9 * NEUTRAL else "high" if cur > 1.1 * NEUTRAL else "normal"])
    parts = [line]
    if hl:
        parts.append(t["hist_hl" if jedna else "hist"][hl].format(p=period(span_days(hb), lang)))
    scur = _avg(sol)
    if scur is not None:
        parts.append(t["sol"][_sign(scur, ABS_FUND[0])])
    # level for the summary: the history when there is one, else the value on its own. 28.12.: "high" only above the base: in a month of cheap days the base itself ranks high (7 of
    # 44 days up to 28 Dec), and the state said that many people bet on a rise while the contract was cheaper than Bitcoin
    lv = "neg" if kind == "neg" else (hl if hl else "high" if kind == "hot" else "normal")
    if lv == "high" and min(cur, svoj if hl else cur) <= 8 * MEME_WARM:
        lv = "normal"
    daily = last_days((M.get("funding_daily") or {}).get("BTC") or [], 30)
    od = M.get("funding_od")                             # the line under the number may be a month long already: it is one exchange's, the average is what is new
    note = "" if hl or kind == "neg" or len(hb) >= MIN_HIST else t["od"].format(d=day_txt(od, lang)) if od else nohist(None, lang, M.get("now"))
    burze = _imenovane(M, t["jos"])
    ima = sum(v is not None for v in btc.values())
    rows = [{"l": f"{ime} · {coin}", "v": d[e], "tag": "long" if d[e] >= 0 else "short"} for e, ime in burze for coin, d in (("BTC", btc), ("SOL", sol))
            if d.get(e) is not None and abs(d[e]) >= NULA] if ima > 1 else []           # one exchange alone: its number stands on top already
    charts = [line_chart(daily, "f8", t["cap_hl" if jedna else "cap"], zero=True),
              {"t": "dbars", "rows": rows, "fmt": "f8", "cap": t["cap_ex"], "tags": TX[lang]["fcoins"]["tags"]}
              if rows else None]
    return _card("funding", lang, pct(cur, lang, 4), t["sub" if ima > 1 else "sub_hl"], lv, line, " ".join(parts), t["means"][kind],
                 charts, note, jedna=bool(hl) and jedna, sol_level=None if scur is None else _sign(scur, ABS_FUND[0]))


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
    a = sum(1 for r in rows if r["v"] >= NULA)
    b = sum(1 for r in rows if r["v"] <= -NULA)
    nitko = [r["l"] for r in rows if abs(r["v"]) < NULA]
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
    if nitko:
        parts.append(t["nitko"].format(names=", ".join(nitko)))
    memes = [r for r in rows if r["meme"]]
    mh = [r["l"] for r in memes if r["heat"] == "hot"]
    mn = [r["l"] for r in memes if r["heat"] == "neg"]
    lv = "high" if len(mh) >= 3 and len(mh) >= len(mn) else "neg" if len(mn) >= 3 else "normal"
    has_hist = any(len(v.get("hist") or []) >= MIN_HIST for v in cs.values())
    note = "" if has_hist else nohist(None, lang, M.get("now"))
    vise = any(len(v.get("venues") or ()) > 1 for v in cs.values())             # 28.12.: "averaged with others" only when somebody else answered
    chart = {"t": "dbars", "rows": [r for r in rows if r["l"] not in nitko], "fmt": "f8", "cap": t["cap" if vise else "cap_hl"], "tags": t["tags"],
             "mark": t["mark"] if unusual else None} if len(nitko) < n else None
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
    parts = [t["cur" if up else "cur0"].format(top=t["both"].join(r["l"] for r in rows[:2]), up=up, n=len(rows))]
    prev = [r for r in rows if r["prev"]]
    if len(prev) == len(rows):
        parts.append(t["chg"].format(c=pct(tot / sum(r["prev"] for r in rows) - 1, lang, 1)))
    chart = {"t": "hbars", "rows": [{"l": r["l"], "v": r["v"], "note": pct(r["chg"], lang, 1) if r["chg"] is not None
                                     else "", "dir": _sign(r["chg"] or 0)} for r in rows], "fmt": "usd",
             "cap": t["cap"]}
    return _card("memes", lang, usd(tot, lang), t["sub"], None, parts[0], " ".join(parts), t["means"], [chart])


def card_oi(M, lang):
    nov = (M.get("oi_coin") or {}).get("BTC")          # 28.12. (makrosit/cgburze): the past in coins, so the price alone never looks like new bets
    hist = nov["dani"] if nov else (M.get("oi_hist") or {}).get("BTC") or []
    now_oi = (M.get("oi_now") or {}).get("BTC") or {}
    if not hist and not now_oi:
        return None
    t = TX[lang]["oi"]
    h30 = last_days(hist, 30)
    cur = h30[-1][1] if h30 else None
    lv = _hist_level(cur, [v for _t, v in h30[:-1]])
    sve = (M.get("oi_sve") or {}).get("BTC")
    if nov and not sve:
        return None                                     # without the exchanges' own reading there is no sum to show
    total = sve or (sum(now_oi.values()) if now_oi else cur)
    hl = bool(nov) and nov["cije"] == "one"
    jedna = hl or not nov                               # the older block's past is OKX's alone
    parts = [t["cur_sve" if sve else "cur"].format(v=usd(total, lang))]
    c7 = chg_over(hist, 7)
    if c7 is not None:
        parts.append(t["chg_hl" if hl else "chg_sve" if sve else "chg"].format(c=pct(c7, lang, 0)))
    if lv and (c7 is not None or not jedna):            # "there" needs the sentence before it
        parts.append(t["hist_hl" if jedna else "hist"][lv].format(p=period(span_days(h30), lang)))
    imena = [EX_NAME[e] for e in EXCHANGES if e in now_oi and e != "hyperliquid"]
    imena += [t["jos_u" if imena else "sama"]] if "hyperliquid" in now_oi else []
    sub = t["sub_sve"] if sve else (", ".join(imena[:-1]) + t["i"] + imena[-1] + t["zaj"] if len(imena) > 1 else (imena or ["OKX"])[0])
    rows = [{"l": ime, "v": now_oi[e], "note": ""} for e, ime in _imenovane(M, t["jos"]) if now_oi.get(e)]
    rows.sort(key=lambda r: -r["v"])
    if sve and rows and sve - sum(r["v"] for r in rows) > .01 * sve:              # the rows add up to the number above them
        rows.append({"l": t["ostale"], "v": sve - sum(r["v"] for r in rows), "note": ""})
    charts = [line_chart(h30, "num0" if nov else "usd", t["cap_hl" if hl else "cap_sve" if sve else "cap"]),
              {"t": "hbars", "rows": rows, "fmt": "usd", "cap": t["cap_ex"]} if len(rows) >= 2 else None]
    note = "" if lv else nohist(h30[0][0] if h30 else None, lang, M.get("now"))
    return _card("oi", lang, usd(total, lang), sub, lv, parts[0], " ".join(parts), t["means"]["jedna" if lv and jedna else lv],
                 charts, note, jedna=bool(lv) and jedna, **({"what": t["what_sve"]} if sve else {}))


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
    parts = [p for p in parts if p] or [_f(t["samo"] if M.get("stable_dva") else FRED_CUR[lang], v=usd(tot[-1][1], lang))]
    sub = " · ".join(([_f(t["sub"], c=pct(c, lang, 1))] if c is not None else []) + ([_f(t["sub_sol"], s=usd(sol[-1][1], lang)) + (f" ({pct(cs, lang, 1)})" if cs is not None else "")] if sol else []))
    dva = {"title": t["title_dva"], "what": t["what_dva"]} if M.get("stable_dva") else {}
    return _card("stable", lang, usd(tot[-1][1], lang), sub, lv, parts[0], " ".join(parts), t["means"][lv or "normal"],
                 [line_chart(last_days(tot, 30), "usd", t["cap_dva"] if dva else t["cap"])],
                 "" if lv else nohist(tot[0][0], lang, M.get("now")), **dva)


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
    if key == "spx" and M.get("ugovor"):              # 28.12.: a contract that follows the index (makrosit/male.py)
        extra = {"title": t["title_ug"], "what": t["what_ug"]}
    return _card(key, lang, val, sub, lv, line, line, t["means"][lv or "normal"], [line_chart(pts, fmt, t["cap"])],
                 "" if lv else nohist(s[0][0], lang, M.get("now")), **extra)


GROUPS = (("lev", ("funding", "fcoins", "oi", "ls", "kitovi", "memes")),
          ("flow", ("cbp", "sati", "stable", "dom", "zidovi")),
          ("mood", ("fng", "dvol", "pomak")), ("tradfi", ("dxy", "us10y", "spx", "ff")))


# 8.12. (live check of the audit): every card says which day its number is from. The US market cards showed a value of
# 3 or 4 December on the 7th without saying so (their sources publish a day or more late, and not on weekends).
# The stored sources a card reads; a daily series from outside the exchanges carries its own date (card_asof).
CARD_SRC = {"funding": ("binance", "bybit", "okx", "hyperliquid", "cg_deriv", "cg_perp"), "fcoins": ("hyperliquid",),
            "memes": ("hyperliquid",), "oi": ("binance", "bybit", "okx", "hyperliquid", "cg_deriv", "cg_perp"), "ls": ("okx",),
            "kitovi": ("hl_kitovi",), "cbp": ("coinbase",), "dom": ("cg_global",),
            "zidovi": ("zidovi", "knjiga"), "dvol": ("deribit",), "stable": ("stable",), "sati": ("signali_hl",), "pomak": ("signali_hl",)}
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
           "cbp": card_cbp, "dvol": card_dvol, "stable": card_stable, "fng": card_fng,
           "dom": card_dom}
    fns.update({k: (lambda M, lang, k=k: card_fred(M, lang, k)) for k in FRED_KEY})
    from makrosit import dodaci   # 5.12.: max pain, whales, walls
    fns.update({"sati": dodaci.card_sati, "pomak": dodaci.card_pomak})
    fns.update({"dvol": dodaci.card_dvol, "kitovi": dodaci.card_kitovi,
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
    """Does the card say it, for the state of the whole market. 28.12.: open bets do not while their past is one exchange's ("jedna"): the one we read ourselves holds about 4 % of
    them, and it can fall while all the others rise. A fee of one exchange does count, and its reason says whose it is."""
    c = cs.get(key)
    return bool(c) and c.get("level") == lv and not (key == "oi" and c.get("jedna"))


def _razlog(cs, k, lv, lang):
    r = REASON[lang][(k, lv)]
    return JEDNA[lang].format(r=r) if cs[k].get("jedna") else r


def _rijeci(state, cs, lang, razlozi):
    """(name, text, the reasons still to be listed) of the state, from the signs that brought it."""
    def ima(*znak):
        return _hit(cs, *znak)
    k, znak = None, None
    if state == "washed" and not (ima("fng", "low") and ima("oi", "low")):
        k, znak = next(((k, z) for k, z in (("strah", ("fng", "low")), ("malo", ("oi", "low")), ("niza", ("funding", "low")), ("pad", ("funding", "neg")), ("pad", ("fcoins", "neg")))
                        if ima(*z)), ("oprez", None))
    elif state == "overheated" and not (ima("funding", "high") and ima("oi", "high")):
        k, znak = ("skuplje", ("funding", "high")) if ima("funding", "high") else ("rizik", None)
    elif state == "riskoff" and not any(ima(*z) for z in (("dxy", "high"), ("us10y", "high"), ("spx", "low"))):
        k = "oprez"
    label, text = SAMO[lang][k] if k else STATE[lang][state]
    if "{r}" not in text:
        return label, text, razlozi
    prvi, burza = _razlog(cs, *znak, lang), JEDNA[lang].format(r="")
    r = SPOJ[lang].join([prvi] + [x.removeprefix(burza) if prvi.startswith(burza) else x for x in razlozi if x != prvi][:1])       # "on one large exchange" once a sentence
    return label, text.format(r=r[:1].upper() + r[1:]), []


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
    if state == "calm":   # 2-3 plain readings of the calm instead
        reasons = [cs[k]["line"] for k in ("funding", "fng", "oi", "cbp") if k in cs][:3]
    else:
        reasons = [_razlog(cs, k, lv, lang) for _w, k, lv in scores[state][1] if (k, lv) in REASON[lang]][:3]
    label, text, reasons = _rijeci(state, cs, lang, reasons)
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
    return {"state": state, "label": label, "text": text, "reasons": reasons, "paragraph": " ".join(para),
            "short": " ".join(para)}


def _db_version():
    from makrosit import collect as C
    try:
        st = os.stat(C.DB)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def load(now=None, mjesto="javno"):
    """(M, cards, summary) per language for one place (makrosit/izvori; a caller that forgets it gets the strictest one). Cached CACHE_S in memory,
    but a new reading (the database file changed)
    or a page built before the first reading (no database yet) is never served from the cache (5.12.: the page built
    in the minutes between a deploy and the first collection stayed empty for its whole cache time)."""
    from makrosit import izvori
    now = now or time.time()
    ver = (_db_version(), izvori.otisak())
    c = _C.setdefault(mjesto, {})
    if c.get("v") is not None and time.monotonic() - c["t"] < CACHE_S and c["ver"] == ver and not c["v"]["M"].get("no_db"):
        return c["v"]
    M = snapshot(now, mjesto=mjesto)
    v = {"M": M}
    for lang in ("en", "hr"):
        cs = cards(M, lang)
        v[lang] = (cs, summary(M, lang, cs))
    c.update(t=time.monotonic(), v=v, ver=ver)
    return v


CACHE_S = int(os.environ.get("MAKRO_SIT_CACHE_S", "300"))
_C = {}        # place -> {"t", "v", "ver"}


def dump(lang="en"):
    """Debug: the cards and the summary as JSON (python3 -m makrosit.tumac)."""
    M = snapshot()
    cs = cards(M, lang)
    return json.dumps({"summary": summary(M, lang, cs), "cards": cs}, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    print(dump(sys.argv[1] if len(sys.argv) > 1 else "en"))
