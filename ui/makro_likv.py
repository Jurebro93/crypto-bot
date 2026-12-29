"""The money supply on the macro page (17.12.2026., vlasnik): the M2 / M3 tabs of the main chart and the sentences of the
correlation section (makrosit/novac.py), with the words of the total crypto market's two columns there.

28.12.: the map of estimated liquidations that stood here is gone from the pages (ui/likvidacije.py took its place); the module
keeps its name because its neighbours take their words and helpers from it.
"""
import time

from makrosit.tumac import num, pct

SHOW_MONTHS = 96   # the chart's last 8 years: ui/graf.MAX_SLOTS points, so no month is merged with the next

TX = {
    "en": dict(
        tab_m2="M2 (USA)", tab_m3="M3 (euro area)",
        long_m2="US money supply M2 per month", long_m3="Euro area money supply M3 per month",
        s_m2="M2, USA", s_m3="M3, euro area (trillion €)",
        n_m2="US money supply M2, monthly, seasonally adjusted (Federal Reserve, H.6). {m}: ${v} trillion, {y} in a "
             "year.",
        n_m3="Euro area money supply M3, monthly, seasonally adjusted (ECB). {m}: {v} trillion €, {y} in a year.",
        money_h="Money supply and Bitcoin",
        money_sam="The amount of money {k}: {c} in a year (last reading: {m}).", money_ceka="We do not compare it with Bitcoin yet: we have {n} of the {x} months needed.",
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
        col_tot0="All coins same day", col_tot3="All coins next 3 d",
        eff_tot0=("the total crypto market value more often rose the same day",
                  "the total crypto market value more often fell the same day"),
        eff_tot3=("the total crypto market value more often did better over the next 3 days",
                  "the total crypto market value more often did worse over the next 3 days"),
    ),
    "hr": dict(
        tab_m2="M2 (SAD)", tab_m3="M3 (eurozona)",
        long_m2="Novčana masa M2 u SAD-u po mjesecu", long_m3="Novčana masa M3 u eurozoni po mjesecu",
        s_m2="M2, SAD", s_m3="M3, eurozona (bilijuna €)",
        n_m2="Novčana masa M2 u SAD-u, mjesečno, sezonski prilagođeno (Federal Reserve, H.6). {m}: {v} bilijuna $, {y} "
             "u godinu dana.",
        n_m3="Novčana masa M3 u eurozoni, mjesečno, sezonski prilagođeno (ECB). {m}: {v} bilijuna €, {y} u godinu "
             "dana.",
        money_h="Novčana masa i Bitcoin",
        money_sam="Količina novca {k}: {c} u godinu dana (zadnji podatak: {m}).", money_ceka="S Bitcoinom je još ne uspoređujemo: imamo {n} od potrebnih {x} mjeseci.",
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
        col_tot0="Svi coini isti dan",
        col_tot3="Svi coini idućih 3 d",
        eff_tot0=("ukupna vrijednost kripto tržišta isti dan češće je rasla",
                  "ukupna vrijednost kripto tržišta isti dan češće je padala"),
        eff_tot3=("ukupna vrijednost kripto tržišta u iduća 3 dana češće je išla jače",
                  "ukupna vrijednost kripto tržišta u iduća 3 dana češće je išla slabije"),
    ),
}
MONTHS = {"en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
          "hr": ("sij.", "velj.", "ožu.", "tra.", "svi.", "lip.", "srp.", "kol.", "ruj.", "lis.", "stu.", "pro.")}


def _month(ts, lang):
    g = time.gmtime(ts)
    return f"{MONTHS[lang][g.tm_mon - 1]} {g.tm_year}"


def nb(s):
    """No line break between a number and its unit ("10,8 %", "41.269 $")."""
    return s.replace(" %", "\u00a0%").replace(" $", "\u00a0$").replace(" mil.", "\u00a0mil.").replace(" mlrd.", "\u00a0mlrd.")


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
        if not x:
            continue
        if x["n"] < novac.MIN_MONTHS:             # 28.12.: too few months of Bitcoin's price to say anything about a link: only the official number
            if x["yoy"] is not None:
                out.append(t["money_sam"].format(k=name, c=pct(x["yoy"], lang, 1), m=_month(x["last"], lang)) + (" " + t["money_ceka"].format(n=x["n"], x=novac.MIN_MONTHS) if x["n"] else ""))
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
            if mi.get("n"):
                out.append(t["m2_inf_few"].format(n=mi["n"], m=K.M2_INF_MIN))
        else:
            r = t["m2_inf_rel"].format(x=num(mi["rho"], lang, 2)) if mi.get("robust") else t["m2_inf_unrel"]
            out.append(t["m2_inf"].format(n=mi["n"], r=r))
    return out
