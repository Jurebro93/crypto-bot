"""May the demo take Bitcoin's price from the new source? The answer from numbers it has already stored (28.12.2026.); no request, nothing is written.

    python3 run_market.py usporedba [--dana 7]

Three series of the same hours, all with the same past before the window (what the demo has stored):
    A   DefiLlama's rows, what the demo decides by today                      market.db cijena_h, src "llama"
    B   CoinGecko's rows                                                      market.db cijena_h, src "cg"
    J   DefiLlama again, but read at the full hour (the nightly backtest)     veliki.db btc_h
A and J are the same source read at two different minutes, so what differs between them is the jitter the demo lives with today. A new source cannot be asked for
less than that: a random difference of 0.01 % alone changes the state of Bitcoin in 2 of 1,000 hours, reading the same price five minutes later in 9
(measured 28.12.2026. on Hyperliquid's candles, 4,807 and 224 hours).

odluke() asks the demo's own functions, never a copy of their rules: veliki/rule.Crash and btc_down, market/makro._state. For every hour of the window also
every demo trade opened or closed in it: would the same question have got another answer at that second.
"may be switched" (presuda) needs all of: 7 whole days with at least PADOVA separate falls in them (else nothing was decided; then look longer, up to 28 days), no hole in B, a typical difference up to 0.05 % and 99 of 100 hours up to 0.5 %, no more changed hours
than J has (+1, so one lucky week does not decide), and no trade with another answer. Otherwise it says which one failed.
"""
import sqlite3
import time

H, D = 3600, 86400
PRIJE_D = 9                       # the past every decision looks at (7 days and a day around it)
TIPICNO, RIJETKO = 0.0005, 0.005
PADOVA = 2                        # separate times "the stop is tightened because Bitcoin falls" by today's source. Of 193 windows of seven days since June
                                  # 33 held none and 38 one, of 28 days none held fewer than two (28.12.2026., Hyperliquid's candles)
IME = {"stanje": "stanje Bitcoina (slobodan pad / dno / normalno)", "stop": "stop se steže jer Bitcoin pada", "pad": "sat naglog pada",
       "kraj": "kraj zadnjeg pada (od njega se računa raspon)", "rizik": "Bitcoin u 24 h iznad -2 % (dopušta više ulaza)", "makro": "stanje starijih pravila (raste / pada ...)"}


def odluke(px, sati, dnevno=None):
    """{hour: {decision: answer}} from the hourly prices known at that hour. dnevno: {hour: [(day, usd)]} for the older rules, or None."""
    from market import makro
    from veliki import rule
    cr = rule.crash_of(px)
    red = dict(px)
    out = {}
    for t in sati:
        z = 59                    # asked a little after the hour, as live
        b24 = cr.chg(t + z, 24)
        p4 = [red[x] for x in range(t - 4 * H, t + 1, H) if x in red]
        out[t] = {"stanje": cr.regime(t + z)[0], "stop": rule.btc_down(cr, t + z)[0], "pad": cr.active(t + z), "kraj": cr.last_end(t + z),
                  "rizik": None if b24 is None else b24 > -0.02}
        if dnevno and t in dnevno:
            out[t]["makro"] = makro._state(dnevno[t], makro.DEFAULT, p4[-1] / p4[0] - 1 if len(p4) >= 4 else None)[0]
    return out


def razlike(a, b):
    """{decision: [hours with another answer]}."""
    out = {k: [] for k in IME}
    for t in sorted(a.keys() & b.keys()):
        for k in a[t].keys() & b[t].keys():
            if a[t][k] != b[t][k]:
                out[k].append(t)
    return out


def _dnevno(px, sati, n=60):
    """The rolling days the table btc holds at each hour: the price at the same hour of each of the last n days."""
    red = dict(px)
    return {t: [(t // D * D - k * D, red[t - k * D]) for k in range(n - 1, -1, -1) if t - k * D in red] for t in sati}


def ucitaj(mcon, vcon, now, dana):
    """(A, B, J, hours of the window): {series: [(ts, usd)]}, each with the same stored past before the window."""
    do = int(now) // H * H
    od = do - dana * D
    nizovi = {s: dict(mcon.execute("SELECT ts, usd FROM cijena_h WHERE coin='btc' AND src=? AND ts>=?", (s, od))) for s in ("llama", "cg")}
    nocni = dict(vcon.execute("SELECT ts, usd FROM btc_h WHERE ts>=?", (od,))) if vcon else {}
    proslost = {}
    for con in (vcon, mcon):
        if con:
            proslost.update((t, p) for t, p in con.execute("SELECT ts, usd FROM btc_h WHERE ts<? AND ts>=?", (od, od - 65 * D)))
    sati = [t for t in range(od + H, do + 1, H) if t in nizovi["llama"]]
    return ({k: sorted({**proslost, **v}.items()) for k, v in (("A", nizovi["llama"]), ("B", nizovi["cg"]), ("J", nocni))}, sati,
            {"rupa": [t for t in sati if t not in nizovi["cg"]], "nocnih": sum(t in nocni for t in sati)})


def trgovine(lcon, od):
    """[(what, id, second)] of the demo's entries and exits since od."""
    try:
        real = None
        try:
            from trade import settings
            real = settings.LEAGUE_USER
        except Exception:  # noqa: BLE001
            pass
        out = []
        for i, a, b in lcon.execute("SELECT id, opened_ts, closed_ts FROM veliki_trades WHERE user IS NOT ? AND (opened_ts>=? OR closed_ts>=?)", (real, od, od)):
            out += [("ulaz", i, a)] * bool(a and a >= od) + [("izlaz", i, b)] * bool(b and b >= od)
        return out
    except sqlite3.Error:
        return []


def usporedi(mcon, vcon=None, lcon=None, now=None, dana=7):
    now = int(now or time.time())
    nizovi, sati, stanje = ucitaj(mcon, vcon, now, dana)
    odl = {k: odluke(px, sati, _dnevno(px, sati)) for k, px in nizovi.items()}
    a, b = dict(nizovi["A"]), dict(nizovi["B"])
    raz = sorted(abs(b[t] / a[t] - 1) for t in sati if t in b)
    ima_j = stanje["nocnih"] >= 0.9 * len(sati)
    rb, rj = razlike(odl["A"], odl["B"]), razlike(odl["A"], odl["J"]) if ima_j else None
    drukcije = []
    for sto, i, t in trgovine(lcon, sati[0]) if lcon and sati else []:
        h = t // H * H
        if h in odl["A"]:
            drukcije += [(sto, i, k) for k in ("stanje", "stop", "rizik") if odl["A"][h].get(k) != odl["B"][h].get(k)]
    stop = [odl["A"][t]["stop"] for t in sati]
    out = {"sati": len(sati), "padova": sum(x and not y for x, y in zip(stop, [False] + stop[:-1])), "rupa": len(stanje["rupa"]), "tipicno": raz[len(raz) // 2] if raz else None, "p99": raz[int(0.99 * (len(raz) - 1))] if raz else None,
           "B": {k: len(v) for k, v in rb.items()}, "J": {k: len(v) for k, v in rj.items()} if rj else None, "sati_drukcije": rb, "trgovine": drukcije}
    out["smeta"] = presuda(out, dana)
    return out


def presuda(r, dana=7):
    """[what stands in the way], [] = it may be switched."""
    out = []
    if r["sati"] < dana * 24 - 2 or dana < 7:
        out.append(f"premalo zajedničkih sati ({r['sati']})")
    if r["padova"] < PADOVA:
        out.append(f"Bitcoin je u tim danima pao samo {r['padova']} puta, pa se odluke nemaju na čemu usporediti: gledaj dulje (--dana, do 28)")
    if r["rupa"]:
        out.append(f"novi izvor nema {r['rupa']} sati")
    if r["tipicno"] is None or r["tipicno"] > TIPICNO:
        out.append("tipična razlika cijene je prevelika")
    if r["p99"] is None or r["p99"] > RIJETKO:
        out.append("najveće razlike cijene su prevelike")
    if r["J"] is None:
        out.append("nema noćnog niza za usporedbu")
    else:
        out += [f"{IME[k]}: {n} sati drukčije, a danas ih je {r['J'].get(k, 0)}" for k, n in r["B"].items() if n > r["J"].get(k, 0) + 1]
    if r["trgovine"]:
        out.append(f"{len(r['trgovine'])} demo ulaza ili izlaza dobilo bi drugi odgovor")
    return out


def ispis(r, log=print):
    def p(x):
        return "?" if x is None else f"{100 * x:.3f} %".replace(".", ",")
    log(f"usporedba cijene Bitcoina: {r['sati']} zajedničkih sati, tipična razlika {p(r['tipicno'])}, u 99 od 100 sati najviše {p(r['p99'])}, rupa {r['rupa']}")
    for k, ime in IME.items():
        t = r["sati_drukcije"][k]
        log(f"  {ime}: drukčije {len(t)} sati, danas i samo zbog minute čitanja {r['J'][k] if r['J'] else '?'}"
            + (" (" + ", ".join(time.strftime("%d.%m. %H:00", time.gmtime(x)) for x in t[:6]) + ")" if t else ""))
    for sto, i, k in r["trgovine"][:20]:
        log(f"  trade {i}, {sto}: {IME[k]}")
    log("  SMIJE se prebaciti" if not r["smeta"] else "  NE još: " + "; ".join(r["smeta"]))
