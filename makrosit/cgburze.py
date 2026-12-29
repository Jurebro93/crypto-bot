"""Funding and open interest of Bitcoin, Ether and Solana on the big exchanges for the macro page (28.12.2026.), in place of ten requests to four exchanges whose
terms do not let us show their numbers.

It asks for nothing itself: ONE call an hour of the app's own CoinGecko plan (source "cg_perp", makrosit/oklade.py) fills the table `okl` (a row an hour, coin and
exchange, open bets in COINS, never deleted), and the same table serves "Bitcoin in a minute" and this page. 24 calls a day, not 48.

  * funding is shown only for BURZA, the three whose Bitcoin, Ether and Solana contracts settle every 8 hours: a rate of another period next to them would be wrong by a
    factor. Each exchange speaks through its largest contract of the coin. Hyperliquid is our own reading.
  * open bets are the sum of every exchange in the answer that holds 1 % or more. Their past is counted in coins, so a rise of the price never looks like new bets; it is
    Hyperliquid's alone (since 4 Dec 2026) until the others have oklade.WIDE_D days, then all of them (oklade.points).
Not here: the ratio of accounts long to short, and anything about liquidations (not in this plan). Nothing that trades reads this."""
H, D = 3600, 86400
BURZA = {"binance_futures": "binance", "bybit": "bybit", "okex_swap": "okx"}
HL = "hyperliquid"
NAJVISE = 0.02               # a funding of more than 2 % for eight hours is not believed
MIN_DANA = 10
NAJMANJE = 2                 # of BURZA in every coin. Fewer means that one broken number pushed the others under the 1 % line: on 28.12.2026. a contract of Ether against
                             # Bitcoin, divided by its index in bitcoins, made 1.4 billion Ethers out of 44 million dollars, and nobody else was left in the answer


def _cijela(b):
    """Is the reading of one coin whole: {exchange id: ...}."""
    return sum(ex in b for ex in BURZA) >= NAJMANJE


def src_cg_perp(now, con):
    """The hourly pass: Hyperliquid's own rows out of `snap`, which forgets after 40 days (so this must run before 13 Jan 2027; first, so that they are kept also when the list
    does not answer), and the call. A half or broken answer is an error in the log; its rows stay stored, the page keeps the last whole one."""
    from makrosit import oklade as O
    O.save_hl(con)
    out = O.src_cg_perp(now, con)
    for c in O.COINS.values():
        if c not in out:
            raise ValueError(f"nema {c} u odgovoru")
        if not _cijela({ex for ex, in con.execute("SELECT ex FROM okl WHERE coin=? AND ts=?", (c, int(now)))}):
            raise ValueError(f"{c}: nema velikih burzi, krive brojke")
    return out


def sada(con, now):
    """{coin: {exchange id: (open bets in coins, funding for 8 h or None)}} of the newest whole reading of all three coins, {} when it is late."""
    from makrosit import oklade as O
    po = {}
    try:
        for t, c, ex, oi, f in con.execute("SELECT ts, coin, ex, oi, fund FROM okl WHERE ex<>'hl' AND ts BETWEEN ? AND ?", (int(now) - O.FRESH, int(now))):
            po.setdefault(t, {}).setdefault(c, {})[ex] = (oi, f if f is not None and abs(f) <= NAJVISE else None)
    except Exception:  # noqa: BLE001 - no table yet
        return {}
    return next((po[t] for t in sorted(po, reverse=True) if len(po[t]) == 3 and all(map(_cijela, po[t].values()))), {})


def _dnevni_funding(con, coin, now, dana=32):
    """[(day, mean funding of the three exchanges)] of the stored hours, oldest first."""
    from makrosit.collect import daily_mean
    q = ",".join("?" * len(BURZA))
    r = con.execute(f"SELECT ts, AVG(fund) FROM okl WHERE coin=? AND ex IN ({q}) AND ts BETWEEN ? AND ? AND ABS(fund) <= ? GROUP BY ts HAVING COUNT(*) >= 2",
                    (coin, *BURZA, int(now) - dana * D, int(now), NAJVISE)).fetchall()
    return daily_mean(r)


def za_stranicu(con, hl, hl_dani, now):
    """What makrosit/tumac puts into M, in the shapes its cards already read. hl: the newest row of the source "hyperliquid"; hl_dani: {coin: [(ts, funding an hour)]} of the last
    month. "funding_cije", "cije": whose past it is, "all" or "one"; the cards say "on one large exchange" with the second. A fee is ranked ("funding_rang") only in the past of the
    exchanges it is from: the average of all in their days once there are enough, one exchange's fee in its own month while the list is late and there is no sum. Between the two the
    line is that month, and the number on top has no past yet ("funding_od": since when it is collected). On 28.12. the average was 0.0053 % and that exchange's day 0.0090 %."""
    from makrosit import collect as C, oklade as O
    from makrosit.collect import daily_mean
    s = sada(con, now)
    fund, oi, sve = {}, {}, {}
    for c in ("BTC", "ETH", "SOL"):
        x, b = (hl or {}).get(c) or {}, s.get(c) or {}
        fund[c] = {ime: b[ex][1] for ex, ime in BURZA.items() if ex in b and b[ex][1] is not None}
        if x.get("funding_h") is not None:
            fund[c][HL] = x["funding_h"] * 8
        px = x.get("mark")
        if px and b:
            oi[c] = {ime: b[ex][0] * px for ex, ime in BURZA.items() if ex in b}
            sve[c] = sum(v[0] for ex, v in b.items() if ex != HL) * px
            if x.get("oi_usd"):          # our own reading, each bet once (collect.HL_OBJE). The list has it once too (side by side on 28.12.2026.: 25,768 BTC there, 51,479 here)
                oi[c][HL] = x["oi_usd"] / C.HL_OBJE
                sve[c] += oi[c][HL]
    rang, dani, proslo, cije_f = {}, {}, {}, {}
    for c in ("BTC", "SOL"):
        nase, moje = _dnevni_funding(con, c, now) if s else [], [(t, 8 * v) for t, v in daily_mean(hl_dani.get(c) or [])]
        if len(nase) > MIN_DANA:
            v = [f for k, f in fund[c].items() if k != HL]
            rang[c], dani[c], cije_f[c] = (sum(v) / len(v) if v else None, nase[:-1]), nase, "all"
        elif len(moje) > MIN_DANA:
            dani[c], cije_f[c] = moje, "one"
            if not s:
                rang[c] = (moje[-1][1], moje[:-1])
        pts, cije = O.points(con, c, now) if c in sve else ({}, "one")
        if pts:
            d, zadnja = daily_mean(sorted(pts.items())), pts[max(pts)]
            px = ((hl or {}).get(c) or {}).get("mark")
            k = (sve[c] / px / zadnja if px and zadnja else 1.0) if cije == "all" else 1.0 / C.HL_OBJE        # the index of all exchanges, back in coins; one exchange: each bet once
            proslo[c] = {"dani": [(t, v * k) for t, v in d], "cije": cije}
    od = min((t for ex in BURZA for t, in con.execute("SELECT MIN(ts) FROM okl WHERE coin='BTC' AND ex=?", (ex,)) if t), default=None) if s and cije_f.get("BTC") != "all" else None
    return {"funding": fund, "oi_now": oi, "funding_rang": rang, "funding_daily": dani, "funding_cije": cije_f, "funding_od": od, "oi_sve": sve, "oi_coin": proslo}
