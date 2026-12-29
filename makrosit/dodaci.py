"""The macro page's additions of 5.12.2026. (vlasnik, "inspirirano liquidate.fun" + korelacije): the options' max pain
inside the options card, the Hyperliquid whales card, the SOL order-book walls card and the "What moves together" section
(makrosit/korelacije.py's stored nightly result).

Same rules as makrosit/tumac.py: users see the result and 2-3 reasons, never our cut-offs, weights or formulas; a
missing source is said, never invented; every card has the "Explain" text (what / now / means).
"""
import time

from makrosit import tumac as T
from ui import makro_likv as ML
from makrosit.tumac import TX, _card, _f, day_txt, pct, price, usd

D = 86400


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
    title="Whales: meme perps, BTC and SOL", title_m="The largest accounts on meme coins",
    what="The largest open bets of the biggest accounts on one large exchange where every bet can be read publicly: which side "
         "they are on, how big, and at what price the exchange would close them by force. We read the largest accounts by "
         "value and the most active ones; an address is only an address, we say nothing about who is behind it.",
    side={"long": "The largest accounts bet more on a rise of meme coins: {l} on a rise, {s} on a fall.",
          "short": "The largest accounts bet more on a fall of meme coins: {s} on a fall, {l} on a rise.",
          "even": "The largest accounts are split on meme coins: {l} on a rise, {s} on a fall.",
          "none": "The largest accounts hold almost no bets on meme coins right now; their bets are on BTC and SOL."},
    # 28.12.: a pile at one price is nearly always one or two bets, so it says how many: "many of their bets" was printed for a single one of 12,000 $
    cl=("Around {px} ({dist} from the price) one of their bets on {s} of {coin} would fail.", "Around {px} ({dist} from the price) {n} of their bets on {s} of {coin} would fail.",
        "Around {px} ({dist} from the price) {n} of their bets on {s} of {coin} would fail."),
    cl_0="Around {px} ({dist} from the price) the largest pile of their bets on {s} of {coin} would fail.",
    means={"long": "If the price falls to where these bets fail, the exchange closes them by selling, and that can speed up the fall.",
           "short": "If the price rises to where these bets fail, the exchange closes them by buying, and that can speed up the rise. "
                    "That is forced buying, not new demand.",
           "even": "No clear one-sided bet: nothing extra for meme coins from here.",
           "none": "With so few large bets nothing about meme coins shows from here."},
    sub="{n} accounts read", cap="Bets per coin", cap_tbl="The largest single bets", cap_tbl_m="The largest bets of these accounts",
    head=("Coin", "Bet on", "Size", "Would fail at", "Address"), long="a rise", short="a fall", none_liq="none near",
    note="Only the largest accounts are read, every six hours: smaller traders are not in these numbers.",
    read_at="Read {d} at {t} UTC.",
)
TX["hr"]["kitovi"] = dict(
    title="Kitovi: meme perpovi, BTC i SOL", title_m="Najveći računi na meme coinima",
    what="Najveće otvorene oklade najvećih računa na jednoj velikoj burzi na kojoj se svaka oklada može javno pročitati: na kojoj su "
         "strani, koliko su velike i na kojoj bi ih cijeni burza zatvorila silom. Čitamo najveće račune po vrijednosti i "
         "najaktivnije; adresa je samo adresa, ništa ne tvrdimo o tome tko je iza nje.",
    side={"long": "Najveći računi na meme coinima klade se više na rast: {l} na rast, {s} na pad.",
          "short": "Najveći računi na meme coinima klade se više na pad: {s} na pad, {l} na rast.",
          "even": "Najveći računi na meme coinima su podijeljeni: {l} na rast, {s} na pad.",
          "none": "Najveći računi trenutačno gotovo da nemaju oklada na meme coine; klade se na BTC i SOL."},
    cl=("Oko {px} ({dist} od cijene) propala bi {n} njihova oklada na {s} za {coin}.", "Oko {px} ({dist} od cijene) propale bi {n} njihove oklade na {s} za {coin}.",
        "Oko {px} ({dist} od cijene) propalo bi {n} njihovih oklada na {s} za {coin}."),
    cl_0="Oko {px} ({dist} od cijene) propala bi najveća hrpa njihovih oklada na {s} za {coin}.",
    means={"long": "Ako cijena padne do razine na kojoj te oklade propadaju, burza ih zatvara prodajom, a to pad može ubrzati.",
           "short": "Ako cijena naraste do razine na kojoj te oklade propadaju, burza ih zatvara kupnjom, a to rast može ubrzati. To je "
                    "prisilna kupnja, a ne nova potražnja.",
           "even": "Nema jasne oklade na jednu stranu: odavde ništa posebno za meme coine.",
           "none": "Uz tako malo velikih oklada odavde se o meme coinima ne vidi ništa."},
    sub="pročitano računa: {n}", cap="Oklade po coinu", cap_tbl="Najveće pojedinačne oklade", cap_tbl_m="Najveće oklade tih računa",
    head=("Coin", "Smjer", "Veličina", "Propala bi na", "Adresa"), long="rast", short="pad", none_liq="nema blizu",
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
    means="Orders can be pulled at any moment, so a wall is no guarantee that the price will stop there.",
    sub="{ex}", cap="Walls by price (sell above, buy below)", mid="price", bid="buy", ask="sell",
    note_ex="Read from: {ex}.",
)
TX["hr"]["zidovi"] = dict(
    title="SOL knjiga naloga: najveći zidovi kupnje i prodaje",
    what="Zid je velika hrpa naloga koji čekaju na jednoj razini cijene: nalozi za kupnju ispod cijene, za prodaju "
         "iznad nje. Zbrajamo javne knjige naloga nekoliko velikih burzi i pokazujemo najveće zidove u rasponu od "
         "oko 10 % oko cijene.",
    line="Najveći zid kupnje je na {b} ({bd}), najveći zid prodaje na {a} ({ad}).",
    depth={"bid": "Do 2 % od cijene ima više naloga za kupnju ({b}) nego za prodaju ({a}).",
           "ask": "Do 2 % od cijene ima više naloga za prodaju ({a}) nego za kupnju ({b}).",
           "even": "Do 2 % od cijene nalozi za kupnju i prodaju su otprilike izjednačeni ({b} i {a})."},
    means="Nalozi se mogu povući u svakom trenutku, pa zid ne jamči da će se cijena ondje zaustaviti.",
    sub="{ex}", cap="Zidovi po cijeni (prodaja iznad, kupnja ispod)", mid="cijena", bid="kupnja", ask="prodaja",
    note_ex="Pročitano s: {ex}.",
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
    if not coins and not kt.get("samo_memes"):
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
    from ui.btcminuta import plural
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
            n = best[1].get("n")                    # a row stored without the count: only that it is the largest pile
            parts.append(_f(plural(n, t["cl"], lang) if n else t["cl_0"], n="jedna" if n == 1 else n, s=t[s], coin=name(best[0]), px=price(best[1]["px"], lang),
                            dist=pct(best[1]["dist"], lang, 1)))
    tbl = []
    for p in (kt.get("top") or [])[:8]:
        p = dict(p, dist=_rd(p.get("coin"), p.get("liq"), p.get("dist")))
        liq = f"{price(p['liq'], lang)} ({pct(p['dist'], lang, 0)})" if p.get("liq") and p.get("dist") is not None \
            and abs(p["dist"]) <= 0.9 else t["none_liq"]
        tbl.append((name(p["coin"]), t[p["side"]], usd(p["usd"], lang), liq, p["addr"]))
    tot = sum(r["long"] + r["short"] for r in rows)
    charts = [{"t": "lsrows", "rows": rows, "cap": t["cap"]} if rows else None,
              {"t": "tbl", "head": t["head"], "rows": tbl, "cap": t["cap_tbl_m" if kt.get("samo_memes") else "cap_tbl"]} if tbl else None]
    # 8.12. (revizija 7.12.): the whales are read every 6 h, so the card says when this reading was taken
    note = t["note"]
    if kt.get("ts"):
        note = _f(t["read_at"], d=day_txt(kt["ts"], lang),
                  t=time.strftime("%H:%M", time.gmtime(kt["ts"]))) + " " + note
    samo = {"title": t["title_m"]} if kt.get("samo_memes") else {}           # 28.12.: BTC and SOL are in the block of the largest bets (makrosit/tumac.snapshot)
    return _card("kitovi", lang, usd(tot, lang), _f(t["sub"], n=kt.get("n_accounts") or 0), None, parts[0],
                 " ".join(parts), t["means"][side], charts, note, side=side, **samo)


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
    hl = {"what": t["what_hl"]} if z.get("hl") else {}                   # 28.12.: one exchange, so no wall names its own (makrosit/hlknjiga.py)
    rows = [{"px": w["px"], "usd": w["usd"], "side": "ask", "dist": w["dist"], "ex": EX_NAME.get(w.get("top_ex"), "")}
            for w in sorted(z["ask"], key=lambda w: -w["px"])]
    rows.append({"mid": True, "px": z["mid"]})
    rows += [{"px": w["px"], "usd": w["usd"], "side": "bid", "dist": w["dist"], "ex": EX_NAME.get(w.get("top_ex"), "")}
             for w in sorted(z["bid"], key=lambda w: -w["px"])]
    chart = {"t": "ladder", "rows": rows, "cap": t["cap"], "mid": t["mid"], "bid": t["bid"], "ask": t["ask"]}
    return _card("zidovi", lang, price(z["mid"], lang), "SOL", None, parts[0], " ".join(parts), t["means"], [chart],
                 t["note_hl"] if hl else _f(t["note_ex"], ex=exs), **hl)


# ---------- 28.12. (makrosit/male.py): two cards from Bitcoin's own price ------------------------------------------------------

TX["hr"]["sati"] = dict(
    title="Bitcoin dok rade američke burze",
    what="Zbroj svih pomaka Bitcoina u zadnjih 30 dana, podijeljen na sate kad rade američke burze (radnim danom od 9 do 16 h po New Yorku) i na sve ostale sate.",
    cur="Dok su radile američke burze Bitcoin je ukupno {a}, a u svim ostalim satima {b}.", gore="narastao {x}", dolje="pao {x}", isto="ostao na istom",
    means="To ne kaže tko je kupovao ni prodavao, samo kad se cijena kretala. Noć i vikend imaju puno više sati, pa ondje može stati i veći pomak.",
    sub="američki sati {a} · ostalo {b}", cap="Pomak u američkim satima, po danu")
TX["en"]["sati"] = dict(
    title="Bitcoin while US exchanges are open",
    what="All of Bitcoin's moves of the last 30 days added up, split into the hours when US exchanges are open (weekdays 9 to 16 h in New York) and all other hours.",
    cur="While US exchanges were open Bitcoin {a} in total, in all other hours it {b}.", gore="rose {x}", dolje="fell {x}", isto="stayed level",
    means="That does not say who bought or sold, only when the price moved. Nights and weekends have many more hours, so a larger move can fit in there.",
    sub="US hours {a} · other {b}", cap="Move in the US hours, daily")
TX["hr"]["pomak"] = dict(
    title="Koliko se Bitcoin miče u danu", what="Koliko je u jednom danu od najniže do najviše cijene Bitcoina, bez obzira na smjer. Uzimamo dan iz sredine: pola dana bilo je mirnije, pola nemirnije.",
    cur="U zadnjih 30 dana cijena Bitcoina u jednom se danu najčešće kretala unutar {a}, a kroz zadnju godinu unutar {b}.",
    hist={"high": "To je osjetno više nego inače.", "normal": "To je otprilike kao i inače.", "low": "To je osjetno manje nego inače."},
    means={"high": "Kad se Bitcoin puno miče, manji coini se obično miču još više, u oba smjera.", "normal": "Nema dodatnog znaka za meme coine.",
           "low": "Mir ne traje zauvijek, a ne govori u kojem će smjeru prestati."}, sub="kroz godinu {b}", cap="Kako se to mijenjalo")
TX["en"]["pomak"] = dict(
    title="How much Bitcoin moves in a day", what="How far it is from the lowest to the highest price of Bitcoin in one day, whatever the direction. We take the day in the middle: half of the days were calmer, half wilder.",
    cur="In the last 30 days Bitcoin's price typically moved within {a} in a day, over the last year within {b}.",
    hist={"high": "That is clearly more than usual.", "normal": "That is about as usual.", "low": "That is clearly less than usual."},
    means={"high": "When Bitcoin moves a lot, smaller coins usually move even more, both ways.", "normal": "No extra signal for meme coins.",
           "low": "Calm does not last forever, and it does not say which way it will end."}, sub="over the year {b}", cap="How it has changed")


def card_sati(M, lang):
    s = M.get("sati")
    if not s:
        return None
    t = TX[lang]["sati"]

    def rijec(x):
        return t["isto"] if abs(x) < .0005 else t["gore" if x > 0 else "dolje"].format(x=pct(abs(x), lang, 1, signed=False))
    line = t["cur"].format(a=rijec(s["us"]), b=rijec(s["ostalo"]))
    return _card("sati", lang, pct(s["us"], lang, 1), _f(t["sub"], a=pct(s["us"], lang, 1), b=pct(s["ostalo"], lang, 1)), None, line, line, t["means"],
                 [{"t": "cols", "pts": s["dani"][-31:], "fmt": "pct1", "cap": t["cap"]}])


def card_pomak(M, lang):
    s = M.get("pomak")
    if not s:
        return None
    t, o = TX[lang]["pomak"], s["sad"] / s["godina"]
    lv = "high" if o >= 1.25 else "low" if o <= .8 else "normal"
    # whole percents: the Bitcoin card counts its days from the present hour. 28.12.: with a decimal when both would read the same and it is still clearly more or less than usual
    # ("within 4 %, over the year within 4 %. That is clearly more than usual.": 9 of Bitcoin's 1,035 days)
    a, b = (pct(x, lang, 0, signed=False) for x in (s["sad"], s["godina"]))
    if a == b and lv != "normal":
        a, b = (pct(x, lang, 1, signed=False) for x in (s["sad"], s["godina"]))
    line = t["cur"].format(a=a, b=b)
    return _card("pomak", lang, a, _f(t["sub"], b=b), lv, line, f"{line} {t['hist'][lv]}", t["means"][lv],
                 [{"t": "line", "pts": [(d, 100 * v) for d, v in s["dani"]], "fmt": "pctpt1", "cap": t["cap"], "zero": False, "ref": 100 * s["godina"], "ref_label": None}])


TX["hr"]["zidovi"].update(
    what_hl="Zid je velika hrpa naloga koji čekaju na jednoj razini cijene: nalozi za kupnju ispod cijene, za prodaju iznad nje. Pokazujemo najveće zidove blizu cijene na jednoj "
            "velikoj burzi.", note_hl="Samo jedna velika burza; na drugima zidovi mogu biti drugdje.")
TX["en"]["zidovi"].update(
    what_hl="A wall is a large pile of resting orders at one price level: buy orders below the price, sell orders above it. We show the biggest walls near the price on one large "
            "exchange.", note_hl="Only one large exchange; on others the walls may be elsewhere.")


# ---------- what moves together ---------------------------------------------------------------------------------------------

KOR = {
    "en": dict(
        h2="What moves together", intro="How the macro influencers' mood, the market's numbers and trading volume "
        "on the big exchanges and the meme platforms lined up day by day. Each square is a rank correlation over the "
        "days both series have: orange when they rise together, blue when one rises as the other falls.",
        rows={"inf": "Influencers", "inf_w": "Influencers (accurate)", "fng": "Fear & Greed", "fund": "Funding",
              "oi": "Open interest", "stable": "Stablecoins", "dxy": "Dollar", "exvol": "Exchange volume",
              "memevol": "Meme volume"},
        cols={"btc0": "BTC same day", "btc_p3": "BTC prior 3 d", "btc_f3": "BTC next 3 d", "sol_f3": "SOL next 3 d",
              "exvol0": "Exch. volume", "memevol0": "Meme volume", "memevol_f3": "Meme vol. next 3 d", "tot0": ML.TX["en"]["col_tot0"], "tot_f3": ML.TX["en"]["col_tot3"]},
        when={"inf": "When the macro influencers were more bullish", "inf_w": "When the more accurate macro influencers were more bullish",
              "fng": "When Fear & Greed was higher", "fund": "When Bitcoin funding was higher", "oi": "When Bitcoin open interest grew",
              "stable": "When the stablecoin supply grew", "dxy": "When the dollar strengthened", "exvol": "When volume on the big exchanges rose",
              "memevol": "When the meme platforms' volume rose"},
        eff={"btc0": ("Bitcoin more often rose the same day", "Bitcoin more often fell the same day"),
             "btc_p3": ("Bitcoin had more often risen in the 3 days before", "Bitcoin had more often fallen in the 3 days before"),
             "btc_f3": ("Bitcoin more often did better over the next 3 days", "Bitcoin more often did worse over the next 3 days"),
             "sol_f3": ("Solana more often did better over the next 3 days", "Solana more often did worse over the next 3 days"),
             "exvol0": ("volume on the big exchanges more often rose too", "volume on the big exchanges more often fell"),
             "memevol0": ("the meme platforms' volume more often rose too", "the meme platforms' volume more often fell"),
             "memevol_f3": ("the meme platforms' volume more often rose in the next days", "the meme platforms' volume more often fell in the next days"),
             "tot0": ML.TX["en"]["eff_tot0"], "tot_f3": ML.TX["en"]["eff_tot3"]},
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
                 "second half of the period; everything else stays grey. Since 17 December also the total "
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
              "memevol": "Meme volumen"},
        cols={"btc0": "BTC isti dan", "btc_p3": "BTC 3 d prije", "btc_f3": "BTC idućih 3 d",
              "sol_f3": "SOL idućih 3 d", "exvol0": "Volumen burzi", "memevol0": "Meme volumen",
              "memevol_f3": "Meme vol. idućih 3 d", "tot0": ML.TX["hr"]["col_tot0"], "tot_f3": ML.TX["hr"]["col_tot3"]},
        when={"inf": "Kad su makro influenceri bili optimističniji", "inf_w": "Kad su točniji makro influenceri bili optimističniji",
              "fng": "Kad je indeks straha i pohlepe bio viši", "fund": "Kad je funding na Bitcoinu bio viši", "oi": "Kad je open interest na Bitcoinu rastao",
              "stable": "Kad je ponuda stablecoina rasla", "dxy": "Kad je dolar jačao", "exvol": "Kad je volumen na velikim burzama rastao",
              "memevol": "Kad je volumen meme platformi rastao"},
        eff={"btc0": ("Bitcoin je isti dan češće rastao", "Bitcoin je isti dan češće padao"),
             "btc_p3": ("Bitcoin je u 3 dana prije toga češće rastao", "Bitcoin je u 3 dana prije toga češće padao"),
             "btc_f3": ("Bitcoin je u iduća 3 dana češće išao jače", "Bitcoin je u iduća 3 dana češće išao slabije"),
             "sol_f3": ("Solana je u iduća 3 dana češće išla jače", "Solana je u iduća 3 dana češće išla slabije"),
             "exvol0": ("volumen na velikim burzama češće je rastao", "volumen na velikim burzama češće je padao"),
             "memevol0": ("volumen meme platformi češće je rastao", "volumen meme platformi češće je padao"),
             "memevol_f3": ("volumen meme platformi idućih dana češće je rastao", "volumen meme platformi idućih dana češće je padao"),
             "tot0": ML.TX["hr"]["eff_tot0"], "tot_f3": ML.TX["hr"]["eff_tot3"]},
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
                 "sve ostalo ostaje sivo. Od 17. prosinca i ukupna vrijednost kripto tržišta (CoinGecko).",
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
        if r not in t["when"]:          # a row that was measured once and is no more (last night's result)
            continue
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
