"""The macro page's additions of 17.12.2026. (vlasnik): the liquidation heat map section (makrosit/likvkarta.py), the
M2 / M3 tabs of the main chart and the money supply sentences of the correlation section (makrosit/novac.py).

Same rules as the rest of the page: an estimate is called an estimate, every number of the past says how many cases it
rests on, nothing is called a signal, never "buy"; users see the result and its reasons, not the model's leverage
weights. The map is drawn in the browser on a <canvas> from the stored cells (one character per cell), so the page
stays small; without JavaScript the table under it carries the same numbers.
"""
import json
import time

from makrosit.tumac import num, pct, price, usd
from ui.html import esc

COINS = ("BTC", "SOL")
SHOW_MONTHS = 96   # the chart's last 8 years: ui/graf.MAX_SLOTS points, so no month is merged with the next
WINS = ("24h", "7d", "30d")
DEFAULT = ("BTC", "7d")

TX = {
    "en": dict(
        h2="Liquidation heat map", nav="Liquidation map",
        intro="Where traders with borrowed money would be forced out. The darker a band, the more positions an "
              "estimate puts there; the line is the price. When the price reaches a band, those positions are closed "
              "by force, which can push the price further for a moment.",
        win={"24h": "24 h", "7d": "7 days", "30d": "30 days"}, coin_lbl="Coin", win_lbl="Period",
        legend_lo="fewer", legend_hi="more estimated liquidations", legend_line="price",
        up="Biggest pool above: {p} ({d}), about {u}.", dn="Biggest pool below: {p} ({d}), about {u}.",
        none_up="No estimated pool above within the map.", none_dn="No estimated pool below within the map.",
        imb="Within {r} of the price: {a} of the estimated liquidations are above it, {b} below.",
        hl="Real liquidation prices of the biggest Hyperliquid accounts ({c}): most longs at {lp} ({ld}, {ln} "
           "positions), most shorts at {sp} ({sd}, {sn} positions).",
        hl_one="Real liquidation prices of the biggest Hyperliquid accounts ({c}): {side} at {p} ({d}, {n} positions).",
        hl_l="most longs", hl_s="most shorts",
        past_h="What the price did in the past",
        past="{c} ({span}, n = {n}): the price reached the bigger pool first in {s} of cases; a price moving at "
             "random would have done so in {e}. {rel}",
        past_rel_pos="The difference held up in both halves and in the resampling: the bigger pool drew the price "
                     "more often than chance.",
        past_rel_neg="The difference held up in both halves and in the resampling: the price went to the bigger pool "
                     "LESS often than chance.",
        past_unrel="The difference is not reliable: it may be chance.",
        past_few="Not enough history yet for {c}: {n} decided cases (from {m} on something is said).",
        imb_none="More pools above than below did not reliably say where the price went over the next 24 or 72 "
                 "hours.",
        imb_rel="More pools above than below: over the next {h} {d} (n = {n}, reliable).",
        imb_pos="the price did better more often", imb_neg="the price did worse more often",
        table="Show the numbers as a table", t_win="Period", t_above="Pools above", t_below="Pools below",
        t_hours="Hours seen",
        tip="{p} · about {u} · {t}", tip_empty="No estimated positions here at {t}.",
        explain="Explain", what="How it is estimated",
        what_txt="No exchange publishes where other traders would be liquidated, so every liquidation heat map is an "
                 "estimate. Ours uses what Binance publishes every hour for its BTC and SOL perpetual futures: when "
                 "open interest rises, new positions were opened at that hour's price; the share of accounts that are "
                 "long splits them between longs and shorts; common leverages give each position its liquidation "
                 "price. A level disappears once the price reaches it, and when open interest falls the remaining "
                 "positions shrink. Each period counts only positions opened inside it. The real liquidation prices "
                 "of the biggest Hyperliquid accounts are shown separately, never mixed into the estimate.",
        warn="What it does not say",
        warn_txt="A pool is where forced selling or buying would happen, not where the price must go. The past "
                 "numbers compare the price with a random walk over the same distances; a link that held in the past "
                 "can stop at any time. A description, not a trading signal. Not financial advice.",
        src="Sources: Binance (open interest, account ratio, hourly candles; its public data archive for the past "
            "year), Hyperliquid (real positions).",
        nojs="The map needs JavaScript; the table below has the same numbers.",
        tab_m2="M2 (USA)", tab_m3="M3 (euro area)",
        long_m2="US money supply M2 per month", long_m3="Euro area money supply M3 per month",
        s_m2="M2, USA", s_m3="M3, euro area (trillion €)",
        n_m2="US money supply M2, monthly, seasonally adjusted (Federal Reserve, H.6). {m}: ${v} trillion, {y} in a "
             "year.",
        n_m3="Euro area money supply M3, monthly, seasonally adjusted (ECB). {m}: {v} trillion €, {y} in a year.",
        money_h="Money supply and Bitcoin",
        money="{k} and Bitcoin since {f} (n = {n} months): the month's change of {k} against Bitcoin in the same month and "
              "1 to 3 months later. {res}",
        money_none="No delay gives a reliable link: in the past, months with more money growth were not reliably "
                   "better months for Bitcoin.",
        money_rel="A reliable link with a delay of {l} month(s): {d}.",
        money_pos="more money growth came with a better Bitcoin more often",
        money_neg="more money growth came with a weaker Bitcoin more often",
        m2_inf_few="Macro influencers and M2: {n} month(s) of their mood so far, too few to compare with a monthly "
                   "series (from {m} months on).",
        m2_inf="Macro influencers and M2 (n = {n} months): {r}.",
        m2_inf_rel="their mood moved with the money supply ({x})", m2_inf_unrel="no reliable link",
        lbl_liq="Liquidation pools (above − below)", col_tot0="Total market same day", col_tot3="Total market next 3 d",
        when_liq="When more liquidations are estimated above the price than below",
        eff_tot0=("the total crypto market value more often rises the same day",
                  "the total crypto market value more often falls the same day"),
        eff_tot3=("the total crypto market value more often does better over the next 3 days",
                  "the total crypto market value more often does worse over the next 3 days"),
    ),
    "hr": dict(
        h2="Toplinska karta likvidacija", nav="Karta likvidacija",
        intro="Gdje bi trgovci s posuđenim novcem bili prisilno izbačeni. Što je pojas tamniji, procjena tamo "
              "stavlja više pozicija; linija je cijena. Kad cijena dođe do pojasa, te se pozicije prisilno zatvaraju, "
              "što cijenu može na trenutak gurnuti još dalje.",
        win={"24h": "24 h", "7d": "7 dana", "30d": "30 dana"}, coin_lbl="Coin", win_lbl="Razdoblje",
        legend_lo="manje", legend_hi="više procijenjenih likvidacija", legend_line="cijena",
        up="Najveća gomila iznad: {p} ({d}), oko {u}.", dn="Najveća gomila ispod: {p} ({d}), oko {u}.",
        none_up="Iznad cijene na karti nema procijenjene gomile.", none_dn="Ispod cijene na karti nema procijenjene "
        "gomile.",
        imb="Unutar {r} od cijene: {a} procijenjenih likvidacija je iznad nje, {b} ispod.",
        hl="Stvarne cijene likvidacije najvećih računa na Hyperliquidu ({c}): najviše longova na {lp} ({ld}, {ln} "
           "pozicija), najviše shortova na {sp} ({sd}, {sn} pozicija).",
        hl_one="Stvarne cijene likvidacije najvećih računa na Hyperliquidu ({c}): {side} na {p} ({d}, {n} pozicija).",
        hl_l="najviše longova", hl_s="najviše shortova",
        past_h="Što je cijena radila u prošlosti",
        past="{c} ({span}, n = {n}): cijena je prvo došla do veće gomile u {s} slučajeva; cijena koja se "
             "kreće nasumično to bi napravila u {e}. {rel}",
        past_rel_pos="Razlika je izdržala u obje polovice i u ponovnom izvlačenju: veća gomila privlačila je cijenu "
                     "češće nego slučajno.",
        past_rel_neg="Razlika je izdržala u obje polovice i u ponovnom izvlačenju: cijena je do veće gomile išla "
                     "RJEĐE nego slučajno.",
        past_unrel="Razlika nije pouzdana: može biti slučajna.",
        past_few="Za {c} još nema dovoljno povijesti: n = {n} odlučenih slučajeva (nešto kažemo od {m}).",
        imb_none="Više gomila iznad nego ispod nije pouzdano reklo kamo će cijena u iduća 24 ni 72 sata.",
        imb_rel="Više gomila iznad nego ispod: u idućih {h} {d} (n = {n}, pouzdano).",
        imb_pos="cijena je češće išla bolje", imb_neg="cijena je češće išla slabije",
        table="Prikaži brojke kao tablicu", t_win="Razdoblje", t_above="Gomile iznad", t_below="Gomile ispod",
        t_hours="Viđenih sati",
        tip="{p} · oko {u} · {t}", tip_empty="Ovdje u {t} nema procijenjenih pozicija.",
        explain="Objasni mi", what="Kako se procjenjuje",
        what_txt="Nijedna burza ne objavljuje gdje bi drugi trgovci bili likvidirani, pa je svaka toplinska karta "
                 "likvidacija procjena. Naša koristi ono što Binance objavljuje svaki sat za BTC i SOL futurese: kad "
                 "open interest raste, otvorene su nove pozicije po cijeni toga sata; udio računa koji su u longu "
                 "dijeli ih na longove i shortove; uobičajene poluge daju svakoj poziciji cijenu likvidacije. Razina "
                 "nestaje kad cijena do nje dođe, a kad open interest pada, preostale pozicije se smanjuju. Svako "
                 "razdoblje broji samo pozicije otvorene unutar njega. Stvarne cijene likvidacije najvećih računa na "
                 "Hyperliquidu prikazane su odvojeno, nikad pomiješane s procjenom.",
        warn="Što ne govori",
        warn_txt="Gomila je mjesto gdje bi se dogodila prisilna prodaja ili kupnja, a ne mjesto kamo cijena mora ići. "
                 "Brojke iz prošlosti uspoređuju cijenu s nasumičnim kretanjem na istim udaljenostima; veza koja je "
                 "vrijedila u prošlosti može prestati u bilo kojem trenutku. Opis, ne signal za trgovanje. Nije "
                 "financijski savjet.",
        src="Izvori: Binance (open interest, omjer računa, satne svijeće; za proteklu godinu njegova javna arhiva "
            "podataka), Hyperliquid (stvarne pozicije).",
        nojs="Karta treba JavaScript; tablica ispod ima iste brojke.",
        tab_m2="M2 (SAD)", tab_m3="M3 (eurozona)",
        long_m2="Novčana masa M2 u SAD-u po mjesecu", long_m3="Novčana masa M3 u eurozoni po mjesecu",
        s_m2="M2, SAD", s_m3="M3, eurozona (bilijuna €)",
        n_m2="Novčana masa M2 u SAD-u, mjesečno, sezonski prilagođeno (Federal Reserve, H.6). {m}: {v} bilijuna $, {y} "
             "u godinu dana.",
        n_m3="Novčana masa M3 u eurozoni, mjesečno, sezonski prilagođeno (ECB). {m}: {v} bilijuna €, {y} u godinu "
             "dana.",
        money_h="Novčana masa i Bitcoin",
        money="{k} i Bitcoin od {f} (n = {n} mj.): promjena {k} u mjesecu prema Bitcoinu u istom mjesecu i 1 do 3 "
              "mjeseca kasnije. {res}",
        money_none="Ni uz jedno kašnjenje veza nije pouzdana: u prošlosti mjeseci s većim rastom novca nisu pouzdano "
                   "bili bolji mjeseci za Bitcoin.",
        money_rel="Pouzdana veza uz kašnjenje od {l} mj.: {d}.",
        money_pos="veći rast novca češće je išao uz bolji Bitcoin",
        money_neg="veći rast novca češće je išao uz slabiji Bitcoin",
        m2_inf_few="Makro influenceri i M2: zasad {n} mj. njihova raspoloženja, premalo za usporedbu s mjesečnim nizom "
                   "(od {m} mjeseci naviše).",
        m2_inf="Makro influenceri i M2 (n = {n} mj.): {r}.",
        m2_inf_rel="njihovo raspoloženje kretalo se s novčanom masom ({x})", m2_inf_unrel="nema pouzdane veze",
        lbl_liq="Gomile likvidacija (iznad − ispod)", col_tot0="Cijelo tržište isti dan",
        col_tot3="Cijelo tržište idućih 3 d",
        when_liq="Kad je procijenjenih likvidacija više iznad cijene nego ispod",
        eff_tot0=("ukupna vrijednost kripto tržišta isti dan češće raste",
                  "ukupna vrijednost kripto tržišta isti dan češće pada"),
        eff_tot3=("ukupna vrijednost kripto tržišta u iduća 3 dana češće ide jače",
                  "ukupna vrijednost kripto tržišta u iduća 3 dana češće ide slabije"),
    ),
}
MONTHS = {"en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
          "hr": ("sij.", "velj.", "ožu.", "tra.", "svi.", "lip.", "srp.", "kol.", "ruj.", "lis.", "stu.", "pro.")}


def _month(ts, lang):
    g = time.gmtime(ts)
    return f"{MONTHS[lang][g.tm_mon - 1]} {g.tm_year}"


def _span(first, last, lang):
    if not first or not last:
        return ""
    days = int((last - first) // 86400)
    if lang != "hr":
        return f"{days} days"
    return f"{days} dan" if days % 10 == 1 and days % 100 != 11 else f"{days} dana"


def nb(s):
    """No line break between a number and its unit ("10,8 %", "41.269 $")."""
    return s.replace(" %", "\u00a0%").replace(" $", "\u00a0$").replace(" mil.", "\u00a0mil.").replace(" mlrd.", "\u00a0mlrd.")


def _share(x, lang):
    return pct(x, lang, 0, signed=False)


# ---------- M2 / M3 ------------------------------------------------------------------------------------------------------

def money_tabs(lang, M):
    """The two tabs of the main chart (ui/makrosit.now_tabs), [] without a reading."""
    from makrosit import novac
    t = TX[lang]
    v = novac.view(M.get("novac"))
    if not v:
        return []
    out = []
    for key, scale, fmt in (("m2", 1.0, "usd"), ("m3", 1e-12, "num")):
        x = v.get(key)
        if not x:
            continue
        pts = [(m, val * scale) for m, val in x["series"] if m >= novac.TEST_FROM][-SHOW_MONTHS:]
        if len(pts) < 2:
            continue
        val = num(x["value"] / 1e12, lang, 2)
        note = t[f"n_{key}"].format(m=_month(x["last"], lang), v=val,
                                    y=pct(x["yoy"], lang) if x.get("yoy") is not None else "–")
        out.append({"key": key, "label": t[f"tab_{key}"], "long": t[f"long_{key}"], "note": note,
                    "series": [{"kind": "line", "name": t[f"s_{key}"], "fmt": fmt, "data": pts}]})
    return out


def money_lines(lang, M, korel=None):
    """The sentences of the correlation section: each money series against Bitcoin, then the influencers against M2."""
    from makrosit import novac
    t = TX[lang]
    v = novac.view(M.get("novac")) or {}
    out = []
    for key, name in (("m2", "M2"), ("m3", "M3")):
        x = v.get(key)
        if not x or not x["n"]:
            continue
        lags = x["lags"]
        first = min((l.get("first") for l in lags.values() if l.get("first")), default=None)
        if x["best"] is not None:
            b = lags[str(x["best"])]
            res = t["money_rel"].format(l=x["best"], d=t["money_pos"] if b["rho"] > 0 else t["money_neg"])
        else:
            res = t["money_none"]
        out.append(t["money"].format(k=name, f=_month(first, lang) if first else "2015", n=x["n"], res=res))
    mi = (korel or {}).get("m2_inf")
    if mi is not None:
        from makrosit import korelacije as K
        if mi.get("rho") is None:
            out.append(t["m2_inf_few"].format(n=mi.get("n") or 0, m=K.M2_INF_MIN))
        else:
            r = t["m2_inf_rel"].format(x=num(mi["rho"], lang, 2)) if mi.get("robust") else t["m2_inf_unrel"]
            out.append(t["m2_inf"].format(n=mi["n"], r=r))
    return out


# ---------- the heat map -----------------------------------------------------------------------------------------------

def _coin_px(coin, p, lang):
    return price(p, lang)


def sides(w):
    """(share of the estimated liquidations near the price that is above it, the share below), None when not known.
    imb = (above - below) / both: the shares are (1 +- imb) / 2."""
    imb = (w or {}).get("imb")
    return None if imb is None else ((1 + imb) / 2, (1 - imb) / 2)


def first_view(lang, M):
    """(coin, its window map) the map opens with, (None, None) without one."""
    views = _views(lang, M)
    k = DEFAULT if DEFAULT in views else next(iter(views), None)
    return (k[0], views[k]) if k else (None, None)


def _summary(lang, coin, w, M):
    """The sentences under the map for one coin and period."""
    from makrosit import likvkarta as L
    t = TX[lang]
    out = []
    out.append(t["up"].format(p=price(w["up"][0][0], lang), d=pct(w["up"][0][2], lang), u=usd(w["up"][0][1], lang))
               if w.get("up") else t["none_up"])
    out.append(t["dn"].format(p=price(w["dn"][0][0], lang), d=pct(w["dn"][0][2], lang), u=usd(w["dn"][0][1], lang))
               if w.get("dn") else t["none_dn"])
    ab = sides(w)
    if ab:
        out.append(t["imb"].format(r=pct(L.IMB_RANGE[coin], lang, 0, signed=False), a=_share(ab[0], lang), b=_share(ab[1], lang)))
    return out


def _hl_line(lang, coin, M):
    t = TX[lang]
    c = ((M.get("kitovi") or {}).get("coins") or {}).get(coin) or {}
    lo, sh = c.get("cl_long"), c.get("cl_short")
    if lo and sh:
        return t["hl"].format(c=coin, lp=price(lo["px"], lang), ld=pct(lo["dist"], lang), ln=lo["n"],
                              sp=price(sh["px"], lang), sd=pct(sh["dist"], lang), sn=sh["n"])
    for side, x in (("hl_l", lo), ("hl_s", sh)):
        if x:
            return t["hl_one"].format(c=coin, side=t[side], p=price(x["px"], lang), d=pct(x["dist"], lang), n=x["n"])
    return ""


def past_lines(lang, M):
    """The history test's sentences per coin (makrosit/likvkarta.test)."""
    from makrosit import likvkarta as L
    t = TX[lang]
    tests = (M.get("likv_test") or {}).get("tests") or {}
    out = []
    for coin in COINS:
        x = tests.get(coin)
        if not x:
            continue
        if x.get("share") is None:
            out.append(t["past_few"].format(c=coin, n=x.get("n") or 0, m=L.TEST_MIN))
            continue
        rel = (t["past_rel_pos" if x["diff"] > 0 else "past_rel_neg"]) if x.get("robust") else t["past_unrel"]
        s = t["past"].format(c=coin, span=_span(x.get("first"), x.get("last"), lang), n=num(x["n"], lang, 0),
                             s=_share(x["share"], lang), e=_share(x["expected"], lang), rel=rel)
        imb = [(h, x.get(key) or {}) for key, h in (("imb_f24", "24 h"), ("imb_f72", "72 h"))]
        rels = [(h, r) for h, r in imb if r.get("robust")]
        if rels:
            s += " " + " ".join(t["imb_rel"].format(h=h, d=t["imb_pos" if r["rho"] > 0 else "imb_neg"],
                                                    n=num(r["n"], lang, 0)) for h, r in rels)
        elif any(r.get("rho") is not None for _h, r in imb):
            s += " " + t["imb_none"]
        out.append(s)
    return out


def _views(lang, M):
    """{(coin, win): window map} of the stored maps that have at least two columns."""
    mp = (M.get("likv") or {}).get("coins") or {}
    out = {}
    for coin in COINS:
        for w in WINS:
            x = ((mp.get(coin) or {}).get("win") or {}).get(w)
            if x and len(x.get("t") or []) >= 2:
                out[(coin, w)] = x
    return out


def _table(lang, views):
    t = TX[lang]
    rows = []
    for (coin, w), x in views.items():
        def pools(ps):
            return "<br>".join(f"{esc(price(p, lang))} ({esc(pct(d, lang))}): {esc(usd(u, lang))}" for p, u, d in ps) or "–"
        rows.append(f"<tr><td>{coin}</td><td>{esc(t['win'][w])}</td><td>{pools(x.get('up') or [])}</td>"
                    f"<td>{pools(x.get('dn') or [])}</td><td class=n>{x.get('n_h') or 0}</td></tr>")
    return (f"<details class=lkt><summary>{esc(t['table'])}</summary><div class=tw><table><thead><tr><th>Coin</th>"
            f"<th>{esc(t['t_win'])}</th><th>{esc(t['t_above'])}</th><th>{esc(t['t_below'])}</th>"
            f"<th class=n>{esc(t['t_hours'])}</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div></details>")


def likv_html(lang, M):
    """The heat map section, '' without a stored map."""
    views = _views(lang, M)
    if not views:
        return ""
    t = TX[lang]
    coins = [c for c in COINS if any((c, w) in views for w in WINS)]
    d0 = DEFAULT if DEFAULT in views else next(iter(views))
    data = {f"{c}|{w}": {"lo": x["lo"], "hi": x["hi"], "t": x["t"], "px": x["px"], "m": x["m"], "mx": x["mx"]}
            for (c, w), x in views.items()}
    sums = []
    for (c, w), x in views.items():
        lines = _summary(lang, c, x, M)
        hl = _hl_line(lang, c, M)
        if hl:
            lines.append(hl)
        sums.append(f"<div class=lks data-k='{c}|{w}'" + ("" if (c, w) == d0 else " hidden") + ">"
                    + "".join(f"<p>{esc(nb(s))}</p>" for s in lines) + "</div>")
    cbtn = "".join(f"<button type=button class=lkb data-c={c} aria-pressed={'true' if c == d0[0] else 'false'}>{c}"
                   "</button>" for c in coins)
    wbtn = "".join(f"<button type=button class=lkb data-w={w} aria-pressed={'true' if w == d0[1] else 'false'}>"
                   f"{esc(t['win'][w])}</button>" for w in WINS if any((c, w) in views for c in coins))
    past = past_lines(lang, M)
    past_html = (f"<h3>{esc(t['past_h'])}</h3>" + "".join(f"<p>{esc(nb(s))}</p>" for s in past)) if past else ""
    cfg = {"d": data, "k": f"{d0[0]}|{d0[1]}", "lang": lang, "tip": t["tip"], "tip0": t["tip_empty"]}
    cfg_json = json.dumps(cfg, separators=(",", ":")).replace("</", "<\\/")   # never closes the script element
    exp = (f"<details class=mx><summary><span>{esc(t['explain'])}</span><i class=chev aria-hidden=true></i></summary>"
           f"<dl><dt>{esc(t['what'])}</dt><dd>{esc(t['what_txt'])}</dd><dt>{esc(t['warn'])}</dt>"
           f"<dd>{esc(t['warn_txt'])}</dd></dl></details>")
    return (f"<h2 class=s id=g-likv>{esc(t['h2'])}</h2><p class=gp>{esc(t['intro'])}</p>"
            f"<section class='msc lkv' id=lkv>"
            f"<div class=lkc><div role=group aria-label='{esc(t['coin_lbl'])}'>{cbtn}</div>"
            f"<div role=group aria-label='{esc(t['win_lbl'])}'>{wbtn}</div></div>"
            f"<figure class=lkf><canvas id=lkv-c height=320 aria-label='{esc(t['h2'])}' role=img></canvas>"
            f"<noscript><p class=mnote>{esc(t['nojs'])}</p></noscript>"
            f"<p class=lktip id=lkv-tip aria-live=polite></p>"
            f"<div class=lkl><span class=lkg aria-hidden=true></span><span>{esc(t['legend_lo'])} → "
            f"{esc(t['legend_hi'])}</span><span class=lkp aria-hidden=true></span><span>{esc(t['legend_line'])}"
            f"</span></div></figure>"
            + "".join(sums) + past_html + _table(lang, views)
            + f"<p class=mnote>{esc(t['src'])}</p>{exp}</section>"
            f"<script type=application/json id=lkv-d>{cfg_json}</script><style>{CSS}</style><script>{JS}</script>")


CSS = """
.lkv{padding:16px}.lkc{display:flex;flex-wrap:wrap;gap:8px 16px;margin:0 0 10px}.lkc div{display:flex;gap:6px;
flex-wrap:wrap}.lkb{font:inherit;font-size:14px;padding:5px 12px;border-radius:999px;border:1px solid var(--line,#e8ebf2);
background:#fff;color:var(--fg,#0b1220);cursor:pointer}.lkb[aria-pressed=true]{background:#0b1220;color:#fff;
border-color:#0b1220}.lkf{margin:0}.lkf canvas{display:block;width:100%;height:320px;touch-action:pan-y}
.lktip{min-height:1.5em;margin:6px 0 0;font-size:13.5px;color:var(--mut,#5b6474);font-variant-numeric:tabular-nums}
.lkl{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;font-size:13px;color:var(--mut,#5b6474);margin-top:4px}
.lkg{display:inline-block;width:72px;height:10px;border-radius:3px;background:linear-gradient(90deg,#fde7d6,#fbc9a3,
#f6a06b,#ea7a3d,#c85a1f,#8f3a10)}.lkp{display:inline-block;width:22px;height:2px;background:#0b1220;margin-left:8px}
.lks p,.lkv h3+p,.lkv > p{margin:8px 0}.lkv h3{font-size:16px;margin:16px 0 4px}.lkt{margin:12px 0}
.lkt summary{cursor:pointer;color:var(--mut,#5b6474);font-size:14px}.lkt .tw{overflow-x:auto}.lkt table{font-size:13.5px}
"""

# The map: one canvas, redrawn on a button, a resize and a pointer move (the tooltip line under it says the cell's
# price range, the estimate and the time). Colours: one hue, light to dark (six steps, interpolated).
JS = r"""(function(){var el=document.getElementById('lkv-d');if(!el)return;var C=JSON.parse(el.textContent);
var cv=document.getElementById('lkv-c'),tip=document.getElementById('lkv-tip'),root=document.getElementById('lkv');
if(!cv||!cv.getContext)return;var RAMP=[[253,231,214],[251,201,163],[246,160,107],[234,122,61],[200,90,31],[143,58,16]];
var Q='0123456789abcdefghijklmnopqrstuvwxyz',PAD_R=64,PAD_B=22,hr=C.lang==='hr';
function col(q){var x=q/35*(RAMP.length-1),i=Math.min(RAMP.length-2,Math.floor(x)),f=x-i,a=RAMP[i],b=RAMP[i+1];
return'rgb('+[0,1,2].map(function(j){return Math.round(a[j]+(b[j]-a[j])*f)}).join(',')+')'}
function fp(v){var d=v>=1000?0:v>=1?2:4;var s=v.toLocaleString(hr?'hr-HR':'en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
return hr?s+' $':'$'+s}
function fu(v){var a=Math.abs(v),s;if(a>=1e9)s=(v/1e9).toFixed(1)+(hr?' mlrd.':'B');else if(a>=1e6)s=(v/1e6).toFixed(1)+(hr?' mil.':'M');
else if(a>=1e3)s=(v/1e3).toFixed(0)+'k';else s=v.toFixed(0);if(hr)s=s.replace('.',',');return hr?s+' $':'$'+s}
function ft(ts){var d=new Date(ts*1000),m=d.getUTCMonth()+1,h=('0'+d.getUTCHours()).slice(-2);
return hr?d.getUTCDate()+'.'+m+'. '+h+':00':(['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][m-1])+' '+d.getUTCDate()+' '+h+':00'}
var V=null,geo=null;
function draw(){V=C.d[C.k];if(!V)return;var dpr=window.devicePixelRatio||1,W=cv.clientWidth||600,H=320;
cv.width=Math.round(W*dpr);cv.height=Math.round(H*dpr);var g=cv.getContext('2d');g.setTransform(dpr,0,0,dpr,0,0);
g.clearRect(0,0,W,H);var nc=V.t.length,nr=V.m.length,pw=W-PAD_R,ph=H-PAD_B,cw=pw/nc,rh=ph/nr;
geo={pw:pw,ph:ph,cw:cw,rh:rh,nc:nc,nr:nr};g.fillStyle='#f6f7fb';g.fillRect(0,0,pw,ph);
for(var r=0;r<nr;r++){var row=V.m[r],y=ph-(r+1)*rh;for(var c=0;c<nc;c++){var q=Q.indexOf(row.charAt(c));
if(q>0){g.fillStyle=col(q);g.fillRect(c*cw,y,Math.ceil(cw),Math.ceil(rh))}}}
function py(p){return ph-(p-V.lo)/(V.hi-V.lo)*ph}
g.strokeStyle='#0b1220';g.lineWidth=2;g.lineJoin='round';g.beginPath();
for(var i=0;i<nc;i++){var x=(i+0.5)*cw,yy=Math.max(0,Math.min(ph,py(V.px[i])));if(i)g.lineTo(x,yy);else g.moveTo(x,yy)}
g.stroke();var lx=(nc-0.5)*cw,ly=Math.max(0,Math.min(ph,py(V.px[nc-1])));g.fillStyle='#0b1220';g.beginPath();
g.arc(lx,ly,4,0,7);g.fill();g.font='12px system-ui,-apple-system,Segoe UI,sans-serif';g.fillStyle='#5b6474';
g.textBaseline='middle';for(var k=0;k<=4;k++){var p=V.lo+(V.hi-V.lo)*k/4,yk=py(p);g.fillText(fp(p),pw+6,Math.max(8,Math.min(ph-6,yk)));
g.fillStyle='#e8ebf2';g.fillRect(0,Math.round(yk),pw,1);g.fillStyle='#5b6474'}
g.textBaseline='top';g.fillText(ft(V.t[0]-(V.t[1]-V.t[0])),0,ph+5);var e=ft(V.t[nc-1]);g.fillText(e,Math.max(0,pw-g.measureText(e).width),ph+5);
g.fillStyle='#0b1220';g.fillText(fp(V.px[nc-1]),pw+6,Math.max(0,Math.min(ph-14,ly-7)));tip.textContent=''}
function cell(ev){if(!V||!geo)return;var b=cv.getBoundingClientRect(),x=ev.clientX-b.left,y=ev.clientY-b.top;
if(x<0||x>=geo.pw||y<0||y>=geo.ph){tip.textContent='';return}var c=Math.floor(x/geo.cw),r=geo.nr-1-Math.floor(y/geo.rh);
var q=Q.indexOf(V.m[r].charAt(c)),st=(V.hi-V.lo)/geo.nr,a=V.lo+r*st,tm=ft(V.t[c]);
tip.textContent=q>0?C.tip.replace('{p}',fp(a)+' – '+fp(a+st)).replace('{u}',fu(q/35*V.mx)).replace('{t}',tm):C.tip0.replace('{t}',tm)}
function pick(){var k=C.k.split('|');root.querySelectorAll('.lkb').forEach(function(b){var on=b.dataset.c?b.dataset.c===k[0]:b.dataset.w===k[1];
b.setAttribute('aria-pressed',on?'true':'false')});root.querySelectorAll('.lks').forEach(function(s){s.hidden=s.dataset.k!==C.k});draw()}
root.querySelectorAll('.lkb').forEach(function(b){b.addEventListener('click',function(){var k=C.k.split('|');
var n=(b.dataset.c||k[0])+'|'+(b.dataset.w||k[1]);if(!C.d[n]){for(var w of ['7d','24h','30d']){if(C.d[n.split('|')[0]+'|'+w]){n=n.split('|')[0]+'|'+w;break}}}
if(C.d[n]){C.k=n;pick()}})});
cv.addEventListener('pointermove',cell);cv.addEventListener('pointerdown',cell);cv.addEventListener('pointerleave',function(){tip.textContent=''});
var rt;window.addEventListener('resize',function(){clearTimeout(rt);rt=setTimeout(draw,120)});pick()})();"""
