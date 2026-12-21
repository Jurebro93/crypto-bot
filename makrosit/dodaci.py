"""The macro page's additions of 5.12.2026. (vlasnik, "inspirirano liquidate.fun" + korelacije): the options' max pain
inside the options card, the Hyperliquid whales card, the SOL order-book walls card, the liquidations card over every
exchange we hear, and the "What moves together" section (makrosit/korelacije.py's stored nightly result).

Same rules as makrosit/tumac.py: users see the result and 2-3 reasons, never our cut-offs, weights or formulas; a
missing source is said, never invented; every card has the "Explain" text (what / now / means).
"""
import time

from makrosit import tumac as T
from ui import makro_likv as ML
from makrosit.tumac import TX, _card, _f, day_txt, pct, price, usd

D = 86400
EX = {"okx": "OKX", "binance": "Binance", "bybit": "Bybit"}
EX_ORDER = ("binance", "bybit", "okx")


def name(coin):
    return T.MEME_NAME.get(coin, coin)


# ---------- texts -------------------------------------------------------------------------------------------------------

TX["en"]["dvol"].update(
    title="Options: implied volatility and max pain",
    mp_line="Max pain {coin} for {d}: {px} ({dist} from the price).",
    mp_what=" Max pain is the price at which option buyers together would lose the most at expiry; in the days before "
            "an expiry the price is sometimes pulled towards it. It is not a rule.",
    mp_cap="Max pain of the nearest expiries", weekly="weekly", monthly="monthly",
    mp_means=" Around a large expiry the price can stick to max pain and then move more freely afterwards.",
)
TX["hr"]["dvol"].update(
    title="Opcije: implicirana volatilnost i max pain",
    mp_line="Max pain {coin} za {d}: {px} ({dist} od cijene).",
    mp_what=" Max pain je cijena kod koje bi kupci opcija ukupno izgubili najviše na isteku; uoči isteka cijena se "
            "ponekad vuče prema njoj. To nije pravilo.",
    mp_cap="Max pain najbližih isteka", weekly="tjedni", monthly="mjesečni",
    mp_means=" Oko velikog isteka cijena se može zalijepiti uz max pain, a nakon njega slobodnije krenuti.",
)

TX["en"]["kitovi"] = dict(
    title="Whales on Hyperliquid: meme perps, BTC and SOL",
    what="The largest open bets of the biggest accounts on Hyperliquid (a public on-chain futures exchange, so every "
         "position can be read): which side they are on, how big, and at what price the exchange would force-close "
         "them. We read the largest accounts by value and the most active ones; an address is only an address, we "
         "say nothing about who is behind it.",
    side={"long": "The whales on meme perps lean long: {l} on a rise against {s} on a fall.",
          "short": "The whales on meme perps lean short: {s} on a fall against {l} on a rise.",
          "even": "The whales on meme perps are split: {l} long, {s} short.",
          "none": "The largest accounts hold almost no meme perp positions right now; their bets are on BTC and SOL."},
    cl_long="Whale longs on {coin} would be liquidated around {px} ({dist} from the price).",
    cl_short="Whale shorts on {coin} would be liquidated around {px} ({dist} from the price).",
    means={"long": "Crowded whale longs are fuel for a drop: if the price falls to their liquidation level, forced "
                   "selling can speed it up. Meme coins tied to those perps feel it first.",
           "short": "Whale shorts near their liquidation level are fuel for a squeeze up; it is forced buying, not "
                    "new demand, and it can fade fast.",
           "even": "No clear one-sided whale bet on meme perps: nothing extra for meme coins from here.",
           "none": "With little whale money on meme perps, these coins are moved by spot buyers and sellers more "
                   "than by leverage."},
    sub="{n} accounts read", cap="Whale positions per coin", cap_tbl="The largest single positions",
    head=("Coin", "Side", "Size", "Liquidation", "Address"), long="long", short="short", none_liq="none near",
    note="Only the largest accounts are read, every six hours: smaller traders are not in these numbers.",
    read_at="Read {d} at {t} UTC.",
)
TX["hr"]["kitovi"] = dict(
    title="Kitovi na Hyperliquidu: meme perpovi, BTC i SOL",
    what="Najveće otvorene oklade najvećih računa na Hyperliquidu (javna on-chain burza futuresa, pa se svaka pozicija "
         "može pročitati): na kojoj su strani, koliko su velike i na kojoj bi ih cijeni burza prisilno zatvorila. "
         "Čitamo najveće račune po vrijednosti i najaktivnije; adresa je samo adresa, ništa ne tvrdimo o tome tko je "
         "iza nje.",
    side={"long": "Kitovi na meme perpovima su pretežno u longu: {l} na rast prema {s} na pad.",
          "short": "Kitovi na meme perpovima su pretežno u shortu: {s} na pad prema {l} na rast.",
          "even": "Kitovi na meme perpovima su podijeljeni: {l} u longu, {s} u shortu.",
          "none": "Najveći računi trenutačno gotovo da nemaju pozicija na meme perpovima; klade se na BTC i SOL."},
    cl_long="Kitovi u longu na {coin} likvidirali bi se oko {px} ({dist} od cijene).",
    cl_short="Kitovi u shortu na {coin} likvidirali bi se oko {px} ({dist} od cijene).",
    means={"long": "Prenapučeni longovi kitova gorivo su za pad: ako cijena padne do njihove likvidacije, prisilna "
                   "prodaja ga može ubrzati. Meme coini vezani uz te perpove to osjete prvi.",
           "short": "Shortovi kitova blizu likvidacije gorivo su za nagli skok; to je prisilna kupnja, ne nova "
                    "potražnja, i brzo može izblijedjeti.",
           "even": "Nema jasne jednostrane oklade kitova na meme perpovima: odavde ništa posebno za meme coine.",
           "none": "Kad je malo novca kitova na meme perpovima, te coine više pomiču kupci i prodavači na spotu nego "
                   "poluga."},
    sub="pročitano računa: {n}", cap="Pozicije kitova po coinu", cap_tbl="Najveće pojedinačne pozicije",
    head=("Coin", "Strana", "Veličina", "Likvidacija", "Adresa"), long="long", short="short", none_liq="nema blizu",
    note="Čitamo samo najveće račune, svakih šest sati: manji traderi nisu u ovim brojkama.",
    read_at="Pročitano {d} u {t} UTC.",
)

TX["en"]["zidovi"] = dict(
    title="SOL order book: the biggest buy and sell walls",
    what="A wall is a large pile of resting orders at one price level: buy orders below the price, sell orders above "
         "it. We add up the public order books of several large exchanges and show the biggest walls within about "
         "10% of the price.",
    line="The biggest buy wall is at {b} ({bd}), the biggest sell wall at {a} ({ad}).",
    depth={"bid": "Within 2% of the price there are more buy orders ({b}) than sell orders ({a}).",
           "ask": "Within 2% of the price there are more sell orders ({a}) than buy orders ({b}).",
           "even": "Within 2% of the price buy and sell orders are about even ({b} and {a})."},
    means="Walls can be pulled at any moment (spoofing) and are not guaranteed support or resistance. A wall that "
          "holds while the price tests it means more than one that just sits far away.",
    sub="{ex}", cap="Walls by price (sell above, buy below)", mid="price", bid="buy", ask="sell",
    note_ex="Read from: {ex}.",
)
TX["hr"]["zidovi"] = dict(
    title="SOL knjiga naloga: najveći zidovi kupnje i prodaje",
    what="Zid je velika hrpa naloga koji čekaju na jednoj razini cijene: nalozi za kupnju ispod cijene, za prodaju "
         "iznad nje. Zbrajamo javne knjige naloga nekoliko velikih burzi i pokazujemo najveće zidove u rasponu od "
         "oko 10 % oko cijene.",
    line="Najveći zid kupnje je na {b} ({bd}), najveći zid prodaje na {a} ({ad}).",
    depth={"bid": "Do 2 % od cijene ima više naloga za kupnju ({b}) nego za prodaju ({a}).",
           "ask": "Do 2 % od cijene ima više naloga za prodaju ({a}) nego za kupnju ({b}).",
           "even": "Do 2 % od cijene nalozi za kupnju i prodaju su otprilike izjednačeni ({b} i {a})."},
    means="Zidovi se mogu povući u bilo kojem trenutku (spoofing) i nisu zajamčena podrška ni otpor. Zid koji izdrži "
          "kad ga cijena testira govori više od onoga koji samo stoji daleko.",
    sub="{ex}", cap="Zidovi po cijeni (prodaja iznad, kupnja ispod)", mid="cijena", bid="kupnja", ask="prodaja",
    note_ex="Pročitano s: {ex}.",
)

TX["en"]["liq"].update(
    title_x="Liquidations, last 24 hours: OKX, Binance and Bybit",
    what_x="A liquidation is when an exchange force-closes a leveraged bet because the trader's own money ran out. We "
           "count three large exchanges: OKX (Bitcoin and Solana), Binance (every coin; Binance publishes at most one "
           "liquidation per coin per second, so its number is a lower bound) and Bybit (Bitcoin, Ether, Solana and "
           "the big meme coins). The total across all exchanges is larger.",
    today="Today so far ({h}): {t} force-closed, {p} of it longs.",
    largest="The largest single one: {u}, a {side} on {coin} ({ex}).", sidew={"long": "long", "short": "short"},
    sub_x="by exchange", cap_ex="Last 24 hours per exchange", cap_xdays="Per day and exchange",
    cov="Recorded today: {x}.", cov_part="{ex} {p} of the time", title_n="Liquidations, last 24 hours: {ex}",
    na="{ex}: no data right now (not counted).", and_=" and ",
)
TX["hr"]["liq"].update(
    title_x="Likvidacije, zadnja 24 sata: OKX, Binance i Bybit",
    what_x="Likvidacija je kad burza prisilno zatvori okladu s polugom jer je traderu ponestalo vlastitog novca. "
           "Brojimo tri velike burze: OKX (Bitcoin i Solana), Binance (svi coini; Binance objavljuje najviše jednu "
           "likvidaciju po coinu u sekundi, pa je njegov zbroj donja granica) i Bybit (Bitcoin, Ether, Solana i "
           "veliki meme coini). Ukupni iznos na svim burzama je veći.",
    today="Danas dosad ({h}): prisilno zatvoreno {t}, od toga {p} longova.",
    largest="Najveća pojedinačna: {u}, {side} na {coin} ({ex}).", sidew={"long": "long", "short": "short"},
    sub_x="po burzama", cap_ex="Zadnja 24 sata po burzi", cap_xdays="Po danu i burzi",
    cov="Danas zabilježeno: {x}.", cov_part="{ex} {p} vremena", title_n="Likvidacije, zadnja 24 sata: {ex}",
    na="{ex}: trenutno nema podataka (nije uračunat).", and_=" i ",
)


# ---------- options: max pain inside the options card ---------------------------------------------------------------------

def card_dvol(M, lang):
    c = T.card_dvol(M, lang)
    mp = ((M.get("dvol") or {}).get("maxpain")) or {}
    if not c or not mp:
        return c
    t = TX[lang]["dvol"]
    now_px = {"BTC": (M.get("btc") or {}).get("price"), "ETH": (M.get("eth") or {}).get("price")}
    rows, lines = [], []
    for coin in ("BTC", "ETH"):
        x = mp.get(coin) or {}
        cur = now_px.get(coin) or x.get("index")
        for e in x.get("exp") or []:
            if not e.get("strike") or e.get("ts", 0) < (M.get("now") or time.time()):
                continue
            dist = e["strike"] / cur - 1 if cur else None
            d = day_txt(e["ts"], lang)
            rows.append({"l": f"{coin} · {d}", "v": price(e["strike"], lang), "sub": t[e["kind"]],
                         "note": pct(dist, lang, 1) if dist is not None else "", "dir": T._sign(dist or 0)})
            if coin == "BTC" and not lines:
                lines.append(_f(t["mp_line"], coin=coin, d=d, px=price(e["strike"], lang),
                                dist=pct(dist, lang, 1) if dist is not None else "–"))
    if not rows:
        return c
    c = dict(c)
    c["title"] = t["title"]
    c["what"] = c["what"] + t["mp_what"]
    c["now"] = c["now"] + " " + " ".join(lines)
    c["means"] = c["means"] + t["mp_means"]
    c["charts"] = list(c["charts"]) + [{"t": "kv", "rows": rows, "cap": t["mp_cap"]}]
    return c


# ---------- Hyperliquid whales --------------------------------------------------------------------------------------------

def card_kitovi(M, lang):
    from makrosit import collect as C
    kt = M.get("kitovi") or {}
    coins = kt.get("coins") or {}
    if not coins:
        return None
    t = TX[lang]["kitovi"]
    order = [c for c in ("BTC", "SOL") if c in coins] + sorted(
        (c for c in coins if c in C.MEMES), key=lambda c: -(coins[c]["long_usd"] + coins[c]["short_usd"]))
    rows = [{"l": name(c), "long": coins[c]["long_usd"], "short": coins[c]["short_usd"]} for c in order]
    ml = sum(coins[c]["long_usd"] for c in coins if c in C.MEMES)
    ms = sum(coins[c]["short_usd"] for c in coins if c in C.MEMES)
    if ml + ms < 1:
        side = "none"
    else:
        side = "long" if ml >= 1.5 * ms else "short" if ms >= 1.5 * ml else "even"
    parts = [_f(t["side"][side], l=usd(ml, lang), s=usd(ms, lang))]
    # 7.12. (audit): one reference price per snapshot: distances against the page's own price of the coin (the one in
    # the summary and the options card), not the whale snapshot's own mark taken at another time
    ref = {k.upper(): (M.get(k) or {}).get("price") for k in ("btc", "eth", "sol")}

    def _rd(coin, px, dist):
        r = ref.get(coin)
        return (px / r - 1) if r and px else dist
    for s in ("long", "short"):   # the biggest cluster near the price, memes first, then SOL and BTC
        best = None
        for c in sorted(coins, key=lambda c: (c not in C.MEMES, c)):
            cl = coins[c].get(f"cl_{s}")
            if cl:
                cl = dict(cl, dist=_rd(c, cl.get("px"), cl.get("dist")))
            if cl and abs(cl.get("dist") or 1) <= 0.25 and (best is None or cl["usd"] > best[1]["usd"]):
                best = (c, cl)
        if best:
            parts.append(_f(t[f"cl_{s}"], coin=name(best[0]), px=price(best[1]["px"], lang),
                            dist=pct(best[1]["dist"], lang, 1)))
    tbl = []
    for p in (kt.get("top") or [])[:8]:
        p = dict(p, dist=_rd(p.get("coin"), p.get("liq"), p.get("dist")))
        liq = f"{price(p['liq'], lang)} ({pct(p['dist'], lang, 0)})" if p.get("liq") and p.get("dist") is not None \
            and abs(p["dist"]) <= 0.9 else t["none_liq"]
        tbl.append((name(p["coin"]), t[p["side"]], usd(p["usd"], lang), liq, p["addr"]))
    tot = sum(r["long"] + r["short"] for r in rows)
    charts = [{"t": "lsrows", "rows": rows, "cap": t["cap"]} if rows else None,
              {"t": "tbl", "head": t["head"], "rows": tbl, "cap": t["cap_tbl"]} if tbl else None]
    # 8.12. (revizija 7.12.): the whales are read every 6 h, so the card says when this reading was taken
    note = t["note"]
    if kt.get("ts"):
        note = _f(t["read_at"], d=day_txt(kt["ts"], lang),
                  t=time.strftime("%H:%M", time.gmtime(kt["ts"]))) + " " + note
    return _card("kitovi", lang, usd(tot, lang), _f(t["sub"], n=kt.get("n_accounts") or 0), None, parts[0],
                 " ".join(parts), t["means"][side], charts, note, side=side)


# ---------- SOL walls --------------------------------------------------------------------------------------------------------

def card_zidovi(M, lang):
    from makrosit.zidovi import EX_NAME
    z = M.get("zidovi") or {}
    if not z.get("bid") or not z.get("ask"):
        return None
    t = TX[lang]["zidovi"]
    b, a = max(z["bid"], key=lambda w: w["usd"]), max(z["ask"], key=lambda w: w["usd"])
    parts = [_f(t["line"], b=price(b["px"], lang), bd=pct(b["dist"], lang, 1), a=price(a["px"], lang),
                ad=pct(a["dist"], lang, 1))]
    db, da = (z.get("depth") or {}).get("bid", {}).get("2"), (z.get("depth") or {}).get("ask", {}).get("2")
    if db and da:
        k = "bid" if db >= 1.25 * da else "ask" if da >= 1.25 * db else "even"
        parts.append(_f(t["depth"][k], b=usd(db, lang), a=usd(da, lang)))
    exs = ", ".join(EX_NAME.get(e, e) for e in z.get("ex") or [])
    rows = [{"px": w["px"], "usd": w["usd"], "side": "ask", "dist": w["dist"], "ex": EX_NAME.get(w["top_ex"], "")}
            for w in sorted(z["ask"], key=lambda w: -w["px"])]
    rows.append({"mid": True, "px": z["mid"]})
    rows += [{"px": w["px"], "usd": w["usd"], "side": "bid", "dist": w["dist"], "ex": EX_NAME.get(w["top_ex"], "")}
             for w in sorted(z["bid"], key=lambda w: -w["px"])]
    chart = {"t": "ladder", "rows": rows, "cap": t["cap"], "mid": t["mid"], "bid": t["bid"], "ask": t["ask"]}
    return _card("zidovi", lang, price(z["mid"], lang), "SOL", None, parts[0], " ".join(parts), t["means"], [chart],
                 _f(t["note_ex"], ex=exs))


# ---------- liquidations over every exchange -----------------------------------------------------------------------------

def card_liq(M, lang):
    lx = M.get("liqx") or {}
    ws = [e for e in ("binance", "bybit") if (lx.get("cov") or {}).get(e)]
    if not ws:
        return T.card_liq(M, lang)
    t = TX[lang]["liq"]
    h24 = lx.get("h24") or {}
    lo = sum(x["long"] for x in h24.values())
    sh = sum(x["short"] for x in h24.values())
    tot = lo + sh
    share = lo / tot if tot else None
    side = None if share is None else "long" if share >= 0.65 else "short" if share <= 0.35 else "both"
    cur_set = set(lx.get("cov") or {})
    days = [(d, sum(v.values())) for d, v in lx.get("days") or [] if set(v) >= cur_set]
    okx_hours = ((M.get("liq") or {}).get("h24") or {}).get("hours")
    hours = okx_hours if okx_hours is not None else 24
    lv = None
    if len(days) >= 5 and hours >= 23:
        lv = T.level(sum(1 for _d, v in days if v < tot) / len(days))
    parts = [t["side"][side]]
    if lv:
        parts.append(_f(t["size"][lv], p=T.period(T.span_days(days), lang)))
    td = lx.get("today") or {}
    tlo, tsh = sum(x["long"] for x in td.values()), sum(x["short"] for x in td.values())
    if tlo + tsh:
        parts.append(_f(t["today"], h=T.hours_txt(max(1, int(lx.get("hours_today") or 1)), lang),
                        t=usd(tlo + tsh, lang), p=pct(tlo / (tlo + tsh), lang, 0, False)))
    big = lx.get("largest")
    if big and big.get("usd"):
        parts.append(_f(t["largest"], u=usd(big["usd"], lang), side=t["sidew"].get(big.get("side"), ""),
                        coin=name(big["coin"]) if big["coin"] != "OTHER" else "altcoin", ex=EX.get(big["ex"], "")))
    notes = []
    part = [_f(t["cov_part"], ex=EX[e], p=pct(v, lang, 0, False)) for e, v in (lx.get("cov") or {}).items()
            if e in ws and v < 0.9]
    if part:
        notes.append(_f(t["cov"], x=", ".join(part)))
    # 7.12. (audit): the title named Binance while only Bybit / OKX had rows: name what we heard, mark the rest
    heard = [e for e in ("okx", "binance", "bybit") if (h24.get(e) or {}).get("long", 0) + (h24.get(e) or {}).get("short", 0) > 0
             or (lx.get("cov") or {}).get(e)]
    missing = [EX[e] for e in ("okx", "binance", "bybit") if e not in heard]
    if missing:
        notes.append(_f(t["na"], ex=", ".join(missing)))
    washed = side == "long" and lv in ("high", None) and hours >= 12
    means = t["means"]["long" if washed else "short" if side == "short" else "both"]
    exs = [e for e in EX_ORDER if e in h24 or e in (lx.get("cov") or {})]
    xdays = [(d, {e: v.get(e, 0.0) for e in exs}) for d, v in (lx.get("days") or [])[-30:]]
    charts = [{"t": "stack", "parts": [(t["parts"][0], lo, "long"), (t["parts"][1], sh, "short")], "fmt": "usd",
               "cap": t["cap"]} if tot else None,
              {"t": "lsrows", "rows": [{"l": EX[e], "long": (h24.get(e) or {}).get("long", 0.0),
                                        "short": (h24.get(e) or {}).get("short", 0.0)} for e in exs],
               "cap": t["cap_ex"]} if tot else None,
              {"t": "xcols", "days": xdays, "keys": exs, "names": [EX[e] for e in exs], "cap": t["cap_xdays"]}
              if len(xdays) >= 2 else None]
    c = _card("liq", lang, usd(tot, lang), t["sub_x"], lv, parts[0], " ".join(parts), means, charts, " ".join(notes),
              side=side, washed=washed)
    c["title"], c["what"] = t["title_x"], t["what_x"]
    if missing:
        names = [EX[e] for e in heard]
        c["title"] = _f(t["title_n"], ex=(", ".join(names[:-1]) + t["and_"] + names[-1]) if len(names) > 1 else
                        (names[0] if names else "–"))
    return c


# ---------- what moves together ---------------------------------------------------------------------------------------------

KOR = {
    "en": dict(
        h2="What moves together", intro="How the macro influencers' mood, the market's numbers and trading volume "
        "on the big exchanges and the meme platforms lined up day by day. Each square is a rank correlation over the "
        "days both series have: orange when they rise together, blue when one rises as the other falls.",
        rows={"inf": "Influencers", "inf_w": "Influencers (accurate)", "fng": "Fear & Greed", "fund": "Funding",
              "oi": "Open interest", "stable": "Stablecoins", "dxy": "Dollar", "exvol": "Exchange volume",
              "memevol": "Meme volume", "liq": ML.TX["en"]["lbl_liq"]},
        cols={"btc0": "BTC same day", "btc_p3": "BTC prior 3 d", "btc_f3": "BTC next 3 d", "sol_f3": "SOL next 3 d",
              "exvol0": "Exch. volume", "memevol0": "Meme volume", "memevol_f3": "Meme vol. next 3 d", "tot0": ML.TX["en"]["col_tot0"], "tot_f3": ML.TX["en"]["col_tot3"]},
        when={"inf": "When the macro influencers are more bullish", "inf_w": "When the more accurate macro "
              "influencers are more bullish", "fng": "When Fear & Greed is higher", "fund": "When Bitcoin funding is "
              "higher", "oi": "When Bitcoin open interest grows", "stable": "When the stablecoin supply grows",
              "dxy": "When the dollar strengthens", "exvol": "When volume on the big exchanges rises",
              "memevol": "When the meme platforms' volume rises", "liq": ML.TX["en"]["when_liq"]},
        eff={"btc0": ("Bitcoin more often rises the same day", "Bitcoin more often falls the same day"),
             "btc_p3": ("Bitcoin has more often risen in the 3 days before (they follow the price)",
                        "Bitcoin has more often fallen in the 3 days before"),
             "btc_f3": ("Bitcoin more often does better over the next 3 days",
                        "Bitcoin more often does worse over the next 3 days"),
             "sol_f3": ("Solana more often does better over the next 3 days",
                        "Solana more often does worse over the next 3 days"),
             "exvol0": ("volume on the big exchanges more often rises too", "volume on the big exchanges more often "
                        "falls"),
             "memevol0": ("the meme platforms' volume more often rises too", "the meme platforms' volume more often "
                          "falls"),
             "memevol_f3": ("the meme platforms' volume more often rises in the next days",
                            "the meme platforms' volume more often falls in the next days"), "tot0": ML.TX["en"]["eff_tot0"], "tot_f3": ML.TX["en"]["eff_tot3"]},
        sent="{w}, {e} ({n} days, {c}).", conf=("moderately reliable", "fairly reliable"),
        contra={-1: "After the days when the macro influencers were most bullish, Bitcoin more often did worse over "
                    "the next 3 days than on other days ({n} days, moderately reliable).",
                1: "After the days when the macro influencers were most bullish, Bitcoin more often did better over "
                   "the next 3 days than on other days ({n} days, moderately reliable)."},
        none="So far no pair lines up reliably: the colours below may be chance, and nothing here is a conclusion yet.",
        few="Too little data for a conclusion so far: {n} days with both series.",
        inf_few="The macro influencers' mood has {n} usable days so far, too few to judge on its own.",
        inf_old="New posts of the macro influencers are not being collected at the moment, so their series ends "
                "on {d}.",
        unrel="not reliable", nodata="too few days", legend_pos="rise together", legend_neg="move opposite",
        legend_grey="not reliable",
        ch_inf="Macro influencers' mood (left, from fully bearish to fully bullish) and Bitcoin (right)",
        ch_vol="Meme platforms' volume and the big exchanges' spot volume per day, as an index ({d} = 100)",
        la_inf="Influencers", lb_btc="Bitcoin", la_meme="Meme platforms", lb_ex="Big exchanges",
        explain="Explain", what="How it is measured", warn="Correlation is not causation",
        what_txt="Every day gets one value per series: the share of macro influencers who were bullish minus the share "
                 "who were bearish (from the posts of that day; shown with the same 7-day delay as their public "
                 "pages), Fear & Greed, funding, the day's change in open interest, stablecoins, the dollar and "
                 "volume, and the price change of Bitcoin and Solana before and after. Two series are compared by the "
                 "order of their days (a rank correlation, from -1 to +1). A square is coloured only when the link "
                 "holds up when the days are resampled many times and has the same direction in the first and the "
                 "second half of the period; everything else stays grey. Since 17 December also the estimated "
                 "liquidation pools of Bitcoin (above against below the price, from the heat map above) and the total "
                 "crypto market value (CoinGecko).",
        warn_txt="Two things moving together does not mean one causes the other: both can follow a third thing, and a "
                 "link that held in the past can stop at any time. This is a description of the past, not a trading "
                 "signal and not financial advice.",
        links="Related pages", l_inf="Macro influencers", l_season="Meme coin season index",
        l_launch="Solana launchpads", l_dex="Solana DEX volume", l_market="Solana market data"),
    "hr": dict(
        h2="Što se s čim poklapa", intro="Kako su se raspoloženje makro influencera, brojke tržišta i volumen na "
        "velikim burzama i meme platformama poklapali iz dana u dan. Svaki kvadratić je korelacija poretka preko dana "
        "koje imaju oba niza: narančasto kad rastu zajedno, plavo kad jedan raste dok drugi pada.",
        rows={"inf": "Influenceri", "inf_w": "Influenceri (točniji)", "fng": "Strah i pohlepa", "fund": "Funding",
              "oi": "Open interest", "stable": "Stablecoini", "dxy": "Dolar", "exvol": "Volumen burzi",
              "memevol": "Meme volumen", "liq": ML.TX["hr"]["lbl_liq"]},
        cols={"btc0": "BTC isti dan", "btc_p3": "BTC 3 d prije", "btc_f3": "BTC idućih 3 d",
              "sol_f3": "SOL idućih 3 d", "exvol0": "Volumen burzi", "memevol0": "Meme volumen",
              "memevol_f3": "Meme vol. idućih 3 d", "tot0": ML.TX["hr"]["col_tot0"], "tot_f3": ML.TX["hr"]["col_tot3"]},
        when={"inf": "Kad su makro influenceri optimističniji", "inf_w": "Kad su točniji makro influenceri "
              "optimističniji", "fng": "Kad je indeks straha i pohlepe viši", "fund": "Kad je funding na Bitcoinu "
              "viši", "oi": "Kad open interest na Bitcoinu raste", "stable": "Kad ponuda stablecoina raste",
              "dxy": "Kad dolar jača", "exvol": "Kad volumen na velikim burzama raste",
              "memevol": "Kad volumen meme platformi raste", "liq": ML.TX["hr"]["when_liq"]},
        eff={"btc0": ("Bitcoin isti dan češće raste", "Bitcoin isti dan češće pada"),
             "btc_p3": ("Bitcoin je u 3 dana prije toga češće rastao (prate cijenu)",
                        "Bitcoin je u 3 dana prije toga češće padao"),
             "btc_f3": ("Bitcoin u iduća 3 dana češće ide jače", "Bitcoin u iduća 3 dana češće ide slabije"),
             "sol_f3": ("Solana u iduća 3 dana češće ide jače", "Solana u iduća 3 dana češće ide slabije"),
             "exvol0": ("volumen na velikim burzama češće raste", "volumen na velikim burzama češće pada"),
             "memevol0": ("volumen meme platformi češće raste", "volumen meme platformi češće pada"),
             "memevol_f3": ("volumen meme platformi idućih dana češće raste",
                            "volumen meme platformi idućih dana češće pada"), "tot0": ML.TX["hr"]["eff_tot0"], "tot_f3": ML.TX["hr"]["eff_tot3"]},
        sent="{w}, {e} (na {n} dana, {c}).", conf=("umjereno pouzdano", "dosta pouzdano"),
        contra={-1: "Nakon dana kad su makro influenceri bili najoptimističniji, Bitcoin je u iduća 3 dana češće išao "
                    "slabije nego inače (na {n} dana, umjereno pouzdano).",
                1: "Nakon dana kad su makro influenceri bili najoptimističniji, Bitcoin je u iduća 3 dana češće išao "
                   "jače nego inače (na {n} dana, umjereno pouzdano)."},
        none="Zasad se nijedan par ne poklapa dovoljno pouzdano: boje u tablici mogu biti slučajne i ovdje još nema "
             "zaključka.",
        few="Zasad premalo podataka za zaključak: {n} dana s oba niza.",
        inf_few="Raspoloženje makro influencera zasad ima {n} upotrebljivih dana, premalo za zaključak.",
        inf_old="Nove objave makro influencera trenutačno se ne prikupljaju, pa njihov niz završava {d}.",
        unrel="nije pouzdano", nodata="premalo dana", legend_pos="rastu zajedno", legend_neg="kreću se suprotno",
        legend_grey="nije pouzdano",
        ch_inf="Raspoloženje makro influencera (lijevo, od potpuno medvjeđeg do potpuno bikovskog) i Bitcoin (desno)",
        ch_vol="Volumen meme platformi i spot volumen velikih burzi po danu, kao indeks ({d} = 100)",
        la_inf="Influenceri", lb_btc="Bitcoin", la_meme="Meme platforme", lb_ex="Velike burze",
        explain="Objasni mi", what="Kako se mjeri", warn="Korelacija nije uzročnost",
        what_txt="Svaki dan dobiva jednu vrijednost po nizu: udio makro influencera koji su bili bikovski minus udio "
                 "medvjeđih (iz objava toga dana; prikazano s istim kašnjenjem od 7 dana kao na njihovim javnim "
                 "stranicama), strah i pohlepa, funding, dnevna promjena open interesta, stablecoina, dolara i "
                 "volumena te promjena cijene Bitcoina i Solane prije i poslije. Dva niza uspoređujemo po poretku "
                 "njihovih dana (korelacija poretka, od -1 do +1). Kvadratić je obojan samo kad veza izdrži kad se "
                 "dani mnogo puta nasumično ponovno izvuku i kad ima isti smjer u prvoj i u drugoj polovici razdoblja; "
                 "sve ostalo ostaje sivo. Od 17. prosinca i procijenjene gomile likvidacija na Bitcoinu (iznad prema "
                 "ispod cijene, s toplinske karte gore) i ukupna vrijednost kripto tržišta (CoinGecko).",
        warn_txt="To što se dvije stvari kreću zajedno ne znači da jedna uzrokuje drugu: obje mogu pratiti nešto treće, "
                 "a veza koja je vrijedila u prošlosti može prestati u bilo kojem trenutku. Ovo je opis prošlosti, ne "
                 "signal za trgovanje i nije financijski savjet.",
        links="Povezane stranice", l_inf="Makro influenceri", l_season="Indeks sezone meme coina",
        l_launch="Solana launchpadi", l_dex="Solana DEX volumen", l_market="Podaci o Solana tržištu"),
}
KOR_LINKS = {"en": (("inf", "/macro-influencers"), ("season", "/meme-coin-season-index"),
                    ("launch", "/solana-launchpads"), ("dex", "/solana-dex-volume"), ("market", "/solana-market")),
             "hr": (("inf", "/hr/makro-influenceri"), ("season", "/hr/indeks-sezone-meme-coina"),
                    ("launch", "/hr/solana-launchpadi"), ("dex", "/hr/solana-dex-volumen"),
                    ("market", "/hr/solana-trziste"))}


def _infl_public():
    try:
        from makroinf import web
        return web.on()
    except Exception:  # noqa: BLE001
        return False


def korel_view(M, lang, infl_public=None):
    """The "What moves together" section's data, None without a stored result."""
    from makrosit import korelacije as K
    k = M.get("korel")
    if not k or not k.get("pairs"):
        return None
    t = KOR[lang]
    pairs = k["pairs"]
    concl = []
    for c in k.get("concl") or []:
        if c["key"] == "contra":
            concl.append(_f(t["contra"][c["sign"]], n=c["n"]))
            continue
        r, col = c["key"].split("|")
        e = t["eff"][col][0 if c["sign"] > 0 else 1]
        concl.append(_f(t["sent"], w=t["when"][r], e=e, n=c["n"], c=t["conf"][1 if c.get("strong") else 0]))
    notes = []
    best_n = max((p.get("n") or 0 for p in pairs.values()), default=0)
    if not concl:
        notes.append(_f(t["few"], n=best_n) if all(p.get("rho") is None for p in pairs.values()) else t["none"])
    n_inf = k.get("inf_days") or 0
    if n_inf and not any((p.get("rho") is not None) for kk, p in pairs.items() if kk.startswith("inf|")):
        notes.append(_f(t["inf_few"], n=n_inf))
    last = k.get("inf_last")
    now = M.get("now") or time.time()
    if last and now - last > (K.PUBLIC_DELAY_D + 3) * D:
        notes.append(_f(t["inf_old"], d=day_txt(last, lang)))
    cells = {}
    for r in K.ROWS:
        for col in K.COLS:
            p = pairs.get(f"{r}|{col}")
            if p is None:
                continue
            cells[f"{r}|{col}"] = {"rho": p.get("rho"), "robust": bool(p.get("robust")), "n": p.get("n") or 0}
    rows = [(r, t["rows"][r]) for r in K.ROWS if any(cells.get(f"{r}|{c}", {}).get("n") for c in K.COLS)]
    charts = []
    ci = [(d, a, b) for d, a, b in k.get("chart_inf") or [] if a is not None and b is not None]
    if len(ci) >= 5:
        charts.append({"t": "dual", "a": [(d, a) for d, a, _b in ci], "b": [(d, b) for d, _a, b in ci],
                       "fa": "sent", "fb": "px", "la": t["la_inf"], "lb": t["lb_btc"], "cap": t["ch_inf"],
                       "lo_a": -1.0, "hi_a": 1.0})
    cv = [(d, a, b) for d, a, b in k.get("chart_vol") or [] if a and b]
    if len(cv) >= 5:   # both as an index of their first day (= 100): one axis, the shapes compare
        a0, b0 = cv[0][1], cv[0][2]
        charts.append({"t": "dual", "a": [(d, 100 * a / a0) for d, a, _b in cv],
                       "b": [(d, 100 * b / b0) for d, _a, b in cv], "fa": "num0", "fb": "num0", "shared": True,
                       "la": t["la_meme"], "lb": t["lb_ex"], "cap": _f(t["ch_vol"], d=day_txt(cv[0][0], lang))})
    pub = _infl_public() if infl_public is None else infl_public
    links = [(h, t[f"l_{key}"]) for key, h in KOR_LINKS[lang] if key != "inf" or pub]
    return {"t": t, "rows": rows, "cols": [(c, t["cols"][c]) for c in K.COLS], "cells": cells, "concl": concl,
            "notes": notes, "charts": charts, "links": links}
