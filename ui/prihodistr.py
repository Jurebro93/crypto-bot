"""Projects with income in the app (27.12., vlasnik: "napravi rang na karticama i tablicu po prihodu"): the one place where a
page reads prihodi/podaci.py.

    pogled(now)            /trziste?v=prihodi: the conclusion, one row per project, the networks apart
    top30_dodatak(now)     {CoinGecko id: what the app's table of the 30 largest coins adds to that coin's facts}
    vrh(mint, now)         the sentence of a token page's first panel, for a token we have nothing else to say about
    kartica(mint, now)     the block of a token page, "" for a token without income
    na_popisu(mint, now)   is there such a block

One number leads: what $1 of a project's yearly income costs. It is a fact about today and never a verdict, so the reasons
why a low number can be low stand next to it. Both languages are written here (translate=no). No network, nothing is
stored, and nothing that trades reads this module (tests/test_prihodi_offline.py scans the repository)."""
import calendar
import time

from prihodi import podaci as P, ukljuceno
from ui import redak as R
from ui import zakljucci as Z
from ui.html import esc

PUT = "/trziste?v=prihodi"
PRVIH = 10             # rows before the closed rest, as in the table of the 30 largest coins
MALO = 0.5             # less than this part of all tokens is on the market
PO = ("cijena", "prihod", "rast", "drzatelji")

# 27.12.: was a low number followed by a better price? Month ends 31.12.2025 to 31.10.2026, the 40 projects with the largest
# income that have a token, the return of the next 30 days. A frozen result, not computed here: r = the mean rank link (its 95 %
# interval is -0.12 to 0.14, hence z), n = project-months, n_odv = the separate periods. The two halves of the time pointed in
# opposite directions. The app's own rule gives the level: 11 periods are too few for more than "premalo".
POVIJEST = {"r": 0.01, "z": 0.15, "n": 398, "n_odv": 11}
POVIJEST_T = {
    "premalo": ("Kroz 11 mjeseci 2026. projekti s niskom cijenom za 1 $ prihoda nisu nakon toga prošli bolje od onih s visokom: nakon "
                "30 dana niža cijena išla je uz bolji rezultat u 5 od 11 mjeseci, otprilike kao bacanje novčića. Premalo je podataka za "
                "zaključak, a gledali smo samo projekte koji postoje i danas.",
                "Over 11 months of 2026, projects with a low price per $1 of revenue did not do better afterwards than those with a high "
                "one: over the next 30 days a lower price went with a better result in 5 of 11 months, about a coin toss. There is too "
                "little data for a conclusion, and we only looked at projects that still exist today."),
}

TX = {
    "hr": dict(
        zak="Kod polovice projekata svi tokeni zajedno vrijede više od {m} godina prihoda. Prihod sada pada kod {p} od {n} projekata.",
        zak_d="Kod {z} od {o} projekata u 90 dana nismo izmjerili ništa za držatelje.",
        primjer="10 $ znači da svi tokeni na tržištu vrijede kao 10 godina prihoda. Nizak broj sam po sebi nije dobar znak.",
        prazno="Podaci o prihodima projekata još se skupljaju.",
        at="Podaci od {d} Dodirni projekt za više.", po_h="Poredaj po",
        po=dict(cijena="Za 1 $", prihod="Prihod", rast="Rast", drzatelji="Držatelji"),
        po_t=dict(cijena="Prvi je projekt kod kojeg 1 $ prihoda na godinu stoji najmanje.", prihod="Prvi je projekt s najviše prihoda u 30 dana.",
                  rast="Prvi je projekt kojem je prihod najviše porastao prema 30 dana prije. Oni kojima je rast stigao u par dana stoje iza ostalih.",
                  drzatelji="Prvi je projekt koji držateljima daje najveći dio prihoda."),
        kol=("Projekt", "Za 1 $<br>prihoda", "Prihod<br>30 dana", "Za<br>držatelje", "Tokena na<br>tržištu"),
        sada="sada {x}", staro="od {d}", rest="Prikaži ostalih {n}",
        legenda="„Sada” je isti broj po prihodu samo zadnjih 30 dana. „U par dana”: većina prihoda stigla je u nekoliko dana.", par="u par dana",
        aria="{c}: 1 $ prihoda na godinu stoji {x}, prihod u 30 dana {p}, promjena {r}, za držatelje {h}", nz="ne znamo",
        f=dict(od="Od čega zarađuje", x="Cijena za 1 $ prihoda", prihod="Prihod", drz="Za držatelje", ponuda="Tokeni na tržištu",
               mc="Vrijednost", mreza="Naknade mreže"),
        x="{x} za 1 $ prihoda na godinu.", mjesto="Manje stoji kod {m} od {n} projekata.", prvi="To je najmanje od svih {n} projekata.", x30="Po prihodu samo zadnjih 30 dana: {x}.",
        mlad="Računato iz zadnjih 30 dana jer je projekt mlad.", x_no="Ne možemo izračunati.",
        prihod="{p} u 30 dana.", prom=dict(raste="To je {r} više nego u 30 dana prije.", pada="To je {r} manje nego u 30 dana prije.",
                                           isto="To je otprilike kao u 30 dana prije."),
        skok="Većina je stigla u samo nekoliko dana.",
        drz=dict(dio="{h} prihoda u {d} dana otišlo je držateljima ({u}).", nista="U {d} dana nismo izmjerili ništa za držatelje.",
                 vise="Držatelji su u {d} dana dobili {u}, više nego što je projekt zaradio ({h} prihoda).", nepoznato="Ne znamo koliko ide držateljima."),
        ponuda="{s} svih tokena je na tržištu.", svi="Da su svi na tržištu, 1 $ prihoda stajao bi {x}.",
        raste="Novi tokeni nastaju bez gornje granice.", zaklj="Velik dio ostatka zaključali su sami držatelji.", ponuda_no="Ne znamo koliko je tokena na tržištu.",
        mc="Svi tokeni na tržištu zajedno vrijede {v}.", star="Zadnji podatak je od {d}, pa projekt danas nema mjesto.",
        token="Otvori stranicu tokena", top="Pogledaj u tablici 30 najvećih", tablica="Usporedi s drugim projektima", mreza_v="Usporedi s drugim mrežama",
        mreze="Mreže ({n})",
        mreze_t="Mreže gledamo odvojeno. Kod većine se broji samo dio naknada koji se trajno uništi, a ne sve što mreža zaradi. Zato su "
                "brojevi puno viši i ne mogu se uspoređivati s projektima.",
        pov_h="Je li nizak broj prije značio bolji rezultat?", nfa="Mjerenje prošlosti, nije financijski savjet.",
        exp=(("Za 1 $ prihoda", "Vrijednost svih tokena na tržištu podijeljena s prihodom projekta u godinu dana. Godišnji prihod "
                                "računamo iz zadnjih 90 dana, a kod mladog projekta iz 30."),
             ("Što može značiti nizak broj", "Prihod možda pada, na tržište možda dolazi puno novih tokena ili držatelji od prihoda možda ne "
                                             "dobivaju ništa. Može značiti i da ljudi projektu manje vjeruju."),
             ("Za držatelje", "Dio prihoda u zadnjih 90 dana koji ide držateljima: isplatom ili otkupom tokena s tržišta. "
                              "Crtica znači da ne znamo. Više od 100 % znači da je podijeljeno više nego što je zarađeno."),
             ("Prihod", "Ono što projektu ostane od naknada, bez onoga što ide drugima. Strelica pokazuje promjenu prema 30 dana prije."),
             ("Tokeni na tržištu", "Kad je na tržištu mali dio, ostali tokeni mogu doći poslije i razvodniti vrijednost."),
             ("Koji projekti", "Ručno odabrani projekti koji imaju token i prihod koji se može izmjeriti. Zajmovi, burze i igre različiti su "
                               "poslovi, pa ih usporedi najprije sa sličnima.")),
        k_h="Prihod projekta", k_x="1 $ prihoda na godinu ovdje stoji {x}.",
        k_star="Zadnji podatak o prihodu je od {d}, pa ga danas ne uspoređujemo.", k_no="Prihod imamo, ali cijenu za 1 $ prihoda ne možemo izračunati.",
        k_uz="Uz to gledaj: {l}.", i=" i ",
        uz=dict(pada="prihod pada", skok="rast je došao iz nekoliko dana", ponuda="{s} tokena još nije na tržištu",
                nista="u {d} dana nismo izmjerili ništa za držatelje"),
        k_red=dict(prihod="Prihod u 30 dana", drz="Od prihoda ide držateljima", ponuda="Tokena na tržištu"),
        k_nfa="Opisuje projekt danas, ne predviđa cijenu.",
        v=dict(raste="Projekt je u 30 dana zaradio {p}, {r} više nego u 30 dana prije.", pada="Projekt je u 30 dana zaradio {p}, {r} manje nego u 30 dana prije.",
               isto="Projekt je u 30 dana zaradio {p}, otprilike kao u 30 dana prije.", nz="Projekt je u 30 dana zaradio {p}."), v_a="Više o prihodu"),
    "en": dict(
        zak="At half of the projects all tokens together are worth more than {m} years of revenue. Revenue is now falling at {p} of {n} projects.",
        zak_d="At {z} of {o} projects we measured nothing for holders in 90 days.",
        primjer="$10 means that all tokens on the market are worth 10 years of revenue. A low number alone is not a good sign.",
        prazno="Data on project revenue is still being collected.",
        at="Data from {d}. Tap a project for more.", po_h="Sort by",
        po=dict(cijena="Per $1", prihod="Revenue", rast="Growth", drzatelji="Holders"),
        po_t=dict(cijena="First is the project where $1 of yearly revenue costs the least.", prihod="First is the project with the most revenue in 30 days.",
                  rast="First is the project whose revenue grew the most against the 30 days before. Those whose growth came within a few days stand after the others.",
                  drzatelji="First is the project that gives holders the largest part of its revenue."),
        kol=("Project", "Per $1 of<br>revenue", "Revenue<br>30 days", "For<br>holders", "Tokens on<br>the market"),
        sada="now {x}", staro="from {d}", rest="Show the other {n}",
        legenda="“Now” is the same number from the revenue of the last 30 days only. “In a few days”: most of the revenue came within a few days.", par="in a few days",
        aria="{c}: $1 of yearly revenue costs {x}, revenue in 30 days {p}, change {r}, for holders {h}", nz="unknown",
        f=dict(od="How it earns", x="Price per $1 of revenue", prihod="Revenue", drz="For holders", ponuda="Tokens on the market",
               mc="Value", mreza="Network fees"),
        x="{x} for $1 of yearly revenue.", mjesto="It costs less at {m} of {n} projects.", prvi="That is the least of all {n} projects.", x30="From the revenue of the last 30 days only: {x}.",
        mlad="Counted from the last 30 days because the project is young.", x_no="We cannot work it out.",
        prihod="{p} in 30 days.", prom=dict(raste="That is {r} more than in the 30 days before.", pada="That is {r} less than in the 30 days before.",
                                            isto="That is about the same as in the 30 days before."),
        skok="Most of it came within only a few days.",
        drz=dict(dio="{h} of the revenue in {d} days went to holders ({u}).", nista="In {d} days we measured nothing for holders.",
                 vise="Holders got {u} in {d} days, more than the project earned ({h} of its revenue).", nepoznato="We do not know how much goes to holders."),
        ponuda="{s} of all tokens are on the market.", svi="If all of them were, $1 of revenue would cost {x}.",
        raste="New tokens are made without an upper limit.", zaklj="A large part of the rest is locked by the holders themselves.",
        ponuda_no="We do not know how many tokens are on the market.",
        mc="All tokens on the market together are worth {v}.", star="The last reading is from {d}, so the project has no place today.",
        token="Open the token's page", top="See it among the 30 largest", tablica="Compare with other projects", mreza_v="Compare with other networks",
        mreze="Networks ({n})",
        mreze_t="We look at networks separately. For most of them only the part of the fees that is destroyed for good is counted, not all "
                "that the network earns. That is why the numbers are much higher and cannot be compared with projects.",
        pov_h="Did a low number mean a better result before?", nfa="A measurement of the past, not financial advice.",
        exp=(("Per $1 of revenue", "The value of all tokens on the market divided by a year of the project's revenue. The year is worked out "
                                   "from the last 90 days, for a young project from 30."),
             ("What a low number can mean", "Revenue may be falling, many new tokens may be coming to the market, or holders may get nothing "
                                            "of the revenue. It can also mean that people trust the project less."),
             ("For holders", "The part of the revenue in the last 90 days that goes to holders: paid out, or used to take tokens "
                             "off the market. A dash means we do not know. Over 100% means more was given than earned."),
             ("Revenue", "What the project keeps from its fees, without what goes to others. The arrow shows the change against the 30 days before."),
             ("Tokens on the market", "When only a small part is on the market, the other tokens can come later and thin out the value."),
             ("Which projects", "Projects picked by hand that have a token and revenue that can be measured. Loans, exchanges and games are "
                                "different businesses, so compare a project first with similar ones.")),
        k_h="The project's revenue", k_x="$1 of yearly revenue costs {x} here.",
        k_star="The last reading of the revenue is from {d}, so we do not compare it today.", k_no="There is revenue, but we cannot work out the price per $1 of it.",
        k_uz="Also look at this: {l}.", i=" and ",
        uz=dict(pada="revenue is falling", skok="the growth came from a few days", ponuda="{s} of the tokens are not on the market yet",
                nista="we measured nothing for holders in {d} days"),
        k_red=dict(prihod="Revenue in 30 days", drz="Goes to holders", ponuda="Tokens on the market"),
        k_nfa="It describes the project today, it does not foretell the price.",
        v=dict(raste="The project earned {p} in 30 days, {r} more than in the 30 days before.", pada="The project earned {p} in 30 days, {r} less than in the 30 days before.",
               isto="The project earned {p} in 30 days, about the same as in the 30 days before.", nz="The project earned {p} in 30 days."), v_a="More about the revenue"),
}


# ---------- numbers ---------------------------------------------------------------------------------------------------------

def _usd(v, lang):
    """32500000 -> "32,5M $" / "$32.5M", the app's short way."""
    s = R.usd(v)
    return s if lang == "hr" or s == R.DASH else "$" + s.replace(R.NBSP + "$", "").replace(",", ".").replace(R.NBSP, ",")


def _x(v, lang):
    """The price of $1 of income: one decimal under 100."""
    if v is None:
        return R.DASH
    hr, en = Z.broj(v, 1 if v < 99.95 else 0)
    return f"{hr}{R.NBSP}$" if lang == "hr" else f"${en}"


def _pc(v, lang, znak=False):
    """A share or a change as whole percent; something that is not nothing never reads 0."""
    if v is None:
        return R.DASH
    if 0 < v < 0.005:
        return f"<{R.NBSP}1{R.NBSP}%" if lang == "hr" else "<1%"
    hr, en = Z.broj(100 * v)
    plus = "+" if znak and round(100 * v) > 0 else ""
    return f"{plus}{hr}{R.NBSP}%" if lang == "hr" else f"{plus}{en}%"


def _dan(dan, lang):
    """"2026-12-27" -> "27.12." / "27 Dec"."""
    return Z.datum(calendar.timegm(time.strptime(dan, "%Y-%m-%d")))[lang == "en"]


def _ime(r, lang):
    return r["ime"] if lang == "hr" else r["ime_en"]


def _j(lang):
    return 0 if lang == "hr" else 1


def zakljucak(d, now):
    """The first sentence, counted from the table (ui/zakljucci.S); too old or too few: says that and nothing else."""
    s = P.sazetak(d)
    star = Z.staro(d["ts"], now, P.STARO_D * P.D)
    if star or not s:
        return star or Z.staro(None, now)
    return Z.S("prihodi", TX["hr"]["zak"], TX["en"]["zak"], m=Z.broj(s["medijan"], 1), p=s["smjer"]["pada"], n=sum(s["smjer"].values()))


def _uz_zakljucak(d, now, lang):
    """The small line under the sentence: for how many we measured nothing for holders, only while the sentence stands."""
    s = None if Z.staro(d["ts"], now, P.STARO_D * P.D) else P.sazetak(d)
    return TX[lang]["zak_d"].format(z=s["drzatelji"]["nista"], o=s["drzatelji"]["od"]) + " " if s and s["drzatelji"]["nista"] else ""


# ---------- the facts of one project ------------------------------------------------------------------------------------------

def _prihod(r, lang):
    t = TX[lang]
    out = [t["prihod"].format(p=_usd(r["prihod30"], lang))] if r["prihod30"] is not None else []
    if r["smjer"]:
        out.append(t["prom"][r["smjer"]].format(r=_pc(abs(r["promjena"]), lang)))
    return out + ([t["skok"]] if r["skok"] else [])


def _drz(r, lang):
    return TX[lang]["drz"][r["drzatelji_stanje"]].format(h=_pc(r["drzatelji"], lang), u=_usd(r["drzatelji_usd"], lang), d=r["razdoblje"])


def _mjesto(r, lang):
    """The place in words: at how many projects $1 of income costs less."""
    return TX[lang]["mjesto" if r["mjesto"] > 1 else "prvi"].format(m=r["mjesto"] - 1, n=r["od"])


def _sada(r):
    """Is the number from the last 30 days worth a word: far from the 90 days, and not made by a few days."""
    return r["naglo"] and not r["skok"]


def _ponuda(r, lang):
    t = TX[lang]
    if r["ponuda"] is None:
        return [t["ponuda_no"]]
    out = [t["ponuda"].format(s=_pc(r["ponuda"], lang))]
    if r["x_svi"] and r["x"] and r["ponuda"] < 0.95 and not r["lanac"]:
        out.append(t["svi"].format(x=_x(r["x_svi"], lang)))
    return out + ([t["zaklj"]] if r["zakljucano"] else []) + ([t["raste"]] if r["ponuda_raste"] else [])


def cinjenice(r, lang):
    """[(label, [short lines])] of one project, shown when its row is opened."""
    t, f = TX[lang], TX[lang]["f"]
    x = [t["star"].format(d=_dan(r["dan"], lang))] if r["staro"] else []
    if r["x"] is None:
        x.append(t["x_no"])
    else:
        x.append(t["x"].format(x=_x(r["x"], lang)))
        if r["mjesto"] and not r["lanac"]:
            x.append(_mjesto(r, lang))
        if r["razdoblje"] == 30:
            x.append(t["mlad"])
        elif _sada(r):
            x.append(t["x30"].format(x=_x(r["x30"], lang)))
    out = [(f["od"], [r["zaradjuje"][_j(lang)]]), (f["x"], x), (f["prihod"], _prihod(r, lang) or [t["nz"]])]
    if not r["lanac"]:
        out.append((f["drz"], [_drz(r, lang)]))
    return out + [(f["ponuda"], _ponuda(r, lang))] + ([(f["mc"], [t["mc"].format(v=_usd(r["vrijednost"], lang))])] if r["vrijednost"] else [])


def _dl(par):
    return "<dl>" + "".join(f"<dt>{esc(a)}</dt><dd>{'<br>'.join(esc(x) for x in xs)}</dd>" for a, xs in par) + "</dl>"


def _strelica(r, lang):
    """The change under the income: arrow and percent, and in words when it came from a few days."""
    if r["promjena"] is None:
        return ""
    cls, ico = {"raste": ("up", "↑"), "pada": ("dn", "↓")}.get(r["smjer"], ("na", "→"))
    return f"<small class={cls}><i>{ico}</i> {esc(_pc(r['promjena'], lang, True))}</small>" + (f"<small>{esc(TX[lang]['par'])}</small>" if r["skok"] else "")


def _redak(r, lang, rb, u_top30):
    t, ime = TX[lang], _ime(r, lang)
    sitno = (t["staro"].format(d=_dan(r["dan"], lang)) if r["staro"] else t["sada"].format(x=_x(r["x30"], lang)) if _sada(r) and not r["lanac"] else "")
    lab = t["aria"].format(c=ime, x=_x(r["x"], lang) if r["x"] else t["nz"], p=_usd(r["prihod30"], lang), r=_pc(r["promjena"], lang, True),
                           h=_pc(r["drzatelji"], lang) if r["drzatelji"] is not None else t["nz"])
    veze = ([(f"/token/{r['mint']}", t["token"])] if r["mint"] and not r["lanac"] else []) + (
        [(f"/trziste?v=top30#t30-{r['cg']}", t["top"])] if r["cg"] in u_top30 else [])
    dolje = f"<p class=pr-l>{''.join(f'<a href={chr(34)}{esc(h)}{chr(34)}>{esc(n)} →</a>' for h, n in veze)}</p>" if veze else ""
    o = f' data-o="{" ".join(map(str, rb))}"' if rb else ""
    n = f"<span class=pr-n>{rb[0] if rb[0] > 0 else R.DASH}</span>" if rb else ""
    return (f"<details class=t3d id=p-{r['id']}{o}><summary class=t3r aria-label=\"{esc(lab)}\"><span class=c><b>{n}{esc(r['simbol'])}</b>"
            f"<small>{esc(ime)}</small></span><span class=n>{esc(_x(r['x'], lang))}{f'<small>{esc(sitno)}</small>' if sitno else ''}</span>"
            f"<span class=n>{esc(_usd(r['prihod30'], lang))}{_strelica(r, lang)}</span>"
            f"<span class='n{'' if r['drzatelji'] is not None else ' na'}'>{esc(_pc(r['drzatelji'], lang)) if not r['lanac'] else R.DASH}</span>"
            f"<span class='n wd'>{esc(_pc(r['ponuda'], lang))}</span><i class=chev aria-hidden=true></i></summary>"
            f"{_dl(cinjenice(r, lang))}{dolje}</details>")


def _zaglavlje(lang):
    k = TX[lang]["kol"]
    return ("<div class='t3r t3h' aria-hidden=true>" + "".join(f"<span{c}>{x}</span>" for x, c in zip(k, ("", " class=n", " class=n", " class=n", " class='n wd'")))
            + "<span></span></div>")


def rangovi(redovi):
    """{id: its number in each order of PO}; a project without that number is negative: it stands last and shows a dash."""
    out = {r["id"]: [] for r in redovi}
    for po in PO:
        for i, r in enumerate(P.poredaj(redovi, po), 1):
            out[r["id"]].append(i if not r["staro"] and P.PO[po](r) is not None else -i)
    return out


def _tablica(d, lang, now, u_top30):
    from ui.makro_signali import TX as SX
    from ui.makro_signali import _explain
    from ui.makrosit import cg_credit
    t, zak = TX[lang], zakljucak(d, now)
    if not d["projekti"]:
        return f"<p>{esc(t['prazno'])}</p>"
    rb = rangovi(d["projekti"])
    red = [_redak(r, lang, rb[r["id"]], u_top30) for r in d["projekti"]]
    sort = (f"<div class=pr-s role=group aria-label=\"{esc(t['po_h'])}\"><span>{esc(t['po_h'])}</span>"
            + "".join(f"<button type=button data-po={i} aria-pressed={'false' if i else 'true'} data-t=\"{esc(t['po_t'][k])}\">{esc(t['po'][k])}</button>"
                      for i, k in enumerate(PO)) + f"</div><p class='mnote pr-t' aria-live=polite>{esc(t['po_t']['cijena'])}</p><p class=mnote>{esc(t['primjer'])}</p>")
    ost = (f"<details class='t3m pr-o'><summary>{esc(t['rest'].format(n=len(red) - PRVIH))}</summary>{''.join(red[PRVIH:])}</details>"
           if len(red) > PRVIH else "")
    mr = (f"<details class='t3m pr-m'><summary>{esc(t['mreze'].format(n=len(d['lanci'])))}</summary><p class=mnote>{esc(t['mreze_t'])}</p>"
          + _zaglavlje(lang) + "".join(_redak(r, lang, None, u_top30) for r in d["lanci"]) + "</details>") if d["lanci"] else ""
    pov = POVIJEST_T[Z.level(POVIJEST)][_j(lang)]
    return (f"<section class='msc t3 pr'><p class=t3l>{esc(zak[lang])}</p><p class=mnote>{esc(_uz_zakljucak(d, now, lang) + t['at'].format(d=_dan(d['dan'], lang)))}</p>{sort}"
            f"{_zaglavlje(lang)}<div class=pr-p>{''.join(red[:PRVIH])}</div>{ost}<p class=mnote>{esc(t['legenda'])}</p>{mr}"
            f"<h3>{esc(t['pov_h'])}</h3><p>{esc(pov)}</p><p class=mnote>{esc(t['nfa'])}</p>{_explain(SX[lang], t['exp'])}{cg_credit(lang)}</section>")


def pogled(now=None, d=None, u_top30=()):
    """{lang: HTML} of the view for ui/makrosit.app_frame. d: what P.citaj() returned (tests pass their own); u_top30: the
    CoinGecko ids that have a row in the table of the 30 largest coins."""
    now = now or time.time()
    d = P.citaj(now) if d is None else d
    return {lang: _tablica(d, lang, now, set(u_top30)) for lang in ("hr", "en")}


CSS = """
.ms .pr .t3r{grid-template-columns:minmax(0,1.7fr) repeat(4,minmax(0,1fr)) 14px}.pr .t3r .n small{display:block;font-size:12px;line-height:1.35;color:var(--mut)}
.pr .pr-n{color:var(--mut);font-weight:500;margin-right:5px;font-variant-numeric:tabular-nums}.pr .pr-n:after{content:"."}.pr .pr-n.x:after{content:""}
.ms .pr h3{color:var(--fg);font-size:16px;margin:18px 0 0}.pr-s{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:12px 0 0}.pr-s span{flex-basis:100%;font-size:13px;color:var(--mut)}
.ms .pr-s button{flex:1 1 auto;min-height:44px;padding:0 10px;border:1px solid var(--line);border-radius:12px;background:none;color:var(--fg);font:inherit;font-size:14px}
.ms .pr-s button[aria-pressed=true]{background:var(--fg);color:#fff;font-weight:600}.pr-s button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.pr-l{display:flex;flex-wrap:wrap;gap:4px 18px;margin:0 0 12px!important;font-size:15px}.pr-l a{color:var(--acc);font-weight:600;min-height:32px}
.pr .t3d dl{margin-bottom:8px}.pr .t3d{scroll-margin-top:125px}
@media(min-width:760px){.pr-s span{flex-basis:auto;margin-right:4px}.ms .pr-s button{flex:none;min-height:40px;padding:0 16px}}
@media(max-width:640px){.ms .pr .t3r{grid-template-columns:minmax(0,1.35fr) minmax(0,1.05fr) minmax(0,1.1fr) minmax(0,.85fr) 10px}}
"""
# the four orders are in the rows already (data-o); a tap only moves the rows of its own language copy. The first ten stay
# open, the rest goes under the closed part, so its count never changes
JS = ('(function(){document.querySelectorAll(".pr").forEach(function(s){var p=s.querySelector(".pr-p"),o=s.querySelector(".pr-o"),t=s.querySelector(".pr-t"),'
      'b=s.querySelectorAll("[data-po]"),r=[].slice.call(s.querySelectorAll("[data-o]"));if(!p)return;b.forEach(function(x){x.addEventListener("click",function(){'
      'var i=+x.getAttribute("data-po"),k=function(d){return +d.getAttribute("data-o").split(" ")[i]};'
      'b.forEach(function(y){y.setAttribute("aria-pressed",String(y===x))});t.textContent=x.getAttribute("data-t");'
      'r.sort(function(c,d){return Math.abs(k(c))-Math.abs(k(d))}).forEach(function(d,j){var n=d.querySelector(".pr-n"),v=k(d);d.open=false;'
      'n.textContent=v>0?v:"\\u2013";n.classList.toggle("x",v<0);(j<' + str(PRVIH) + '||!o?p:o).appendChild(d)})})})})})()')


# ---------- the table of the 30 largest coins --------------------------------------------------------------------------------

def top30_dodatak(now=None, d=None):
    """{CoinGecko id: {lang: ([(label, [lines])], (href, words))}}: only the app's copy of the table gets it, the public
    page stays as it is. A network says what its number counts and gets no price per $1: it would mislead."""
    d = P.citaj(now) if d is None else d
    out = {}
    for r in d["projekti"] + d["lanci"]:
        if r["staro"] or r["prihod30"] is None:
            continue
        x = out[r["cg"]] = {}
        for lang in ("hr", "en"):
            t = TX[lang]
            if r["lanac"]:
                red = [r["zaradjuje"][_j(lang)]] + _prihod(r, lang)
            else:
                red = ([t["k_x"].format(x=_x(r["x"], lang)), _mjesto(r, lang)] if r["mjesto"] else []) + _prihod(r, lang) + [_drz(r, lang)]
            x[lang] = ([(t["f"]["mreza" if r["lanac"] else "prihod"], red)], (f"{PUT}#p-{r['id']}", t["mreza_v" if r["lanac"] else "tablica"]))
    return out


# ---------- the token page ------------------------------------------------------------------------------------------------------

K_CSS = """<style>.pk{background:var(--soft);border-radius:18px;padding:14px 18px;margin:18px 0 0;font-size:15px;line-height:1.5}.pk h2{font-size:17px;margin:0}
.pk p{margin:6px 0 0}.pk .g{font-size:17px;line-height:1.45}.pk .m{color:var(--mut);font-size:14px}.pk dl{margin:10px 0 0}
.pk dl>div{display:flex;justify-content:space-between;gap:14px;padding:9px 0;border-top:1px solid var(--line)}.pk dt{color:var(--mut)}
.pk dd{margin:0;text-align:right;font-weight:600;font-variant-numeric:tabular-nums}.pk dd small{display:block;font-weight:400;font-size:13px;color:var(--mut)}
.pk a{color:var(--acc);font-weight:600}.ms-verdict .ms-name~.pk-en{margin-top:8px}.pk-en{display:none}html[lang=en] .pk-en{display:block}html[lang=en] .pk-hr{display:none}
@media(min-width:760px){.pk dl{display:grid;grid-template-columns:1fr 1fr;column-gap:32px}}</style>"""


def oprez(r, lang):
    """What to look at next to the number, as short parts of one sentence; [] when nothing stands out."""
    u, out = TX[lang]["uz"], []
    if r["smjer"] == "pada":
        out.append(u["pada"])
    elif r["smjer"] == "raste" and r["skok"]:
        out.append(u["skok"])
    if r["ponuda"] is not None and r["ponuda"] < MALO and not r["zakljucano"]:
        out.append(u["ponuda"].format(s=_pc(1 - r["ponuda"], lang)))
    if r["drzatelji_stanje"] == "nista":
        out.append(u["nista"].format(d=r["razdoblje"]))
    return out


def recenica(r, lang):
    """The conclusion of the card: the number, its place, and what a low (or high) number does not say by itself."""
    t = TX[lang]
    if r["staro"]:
        return t["k_star"].format(d=_dan(r["dan"], lang))
    if not r["mjesto"]:
        return t["k_no"]
    s, o = t["k_x"].format(x=_x(r["x"], lang)) + " " + _mjesto(r, lang), oprez(r, lang)
    s += " " + t["x30"].format(x=_x(r["x30"], lang)) if _sada(r) else ""
    return s + (" " + t["k_uz"].format(l=(", ".join(o[:-1]) + t["i"] if o[1:] else "") + o[-1]) if o else "")


def _k_red(r, lang):
    """The card's facts next to its sentence: (label, value, small line)."""
    t = TX[lang]
    k = t["k_red"]
    if r["prihod30"] is not None:
        strel = {"raste": "↑ ", "pada": "↓ ", "isto": "→ "}.get(r["smjer"], "")
        yield k["prihod"], _usd(r["prihod30"], lang), strel + _pc(r["promjena"], lang, True) if strel else ""
    yield k["drz"], _pc(r["drzatelji"], lang) if r["drzatelji"] is not None else t["nz"], ""
    if r["ponuda"] is not None:
        yield k["ponuda"], _pc(r["ponuda"], lang), ""


def na_popisu(mint):
    """Is the token one of the projects with income (no database is read); never while the income is switched off."""
    return ukljuceno() and any(p.get("mint") == mint and p["vrsta"] != P.LANAC for p in P.popis())


def vrh(mint, now=None, path=None):
    """The first panel of a token page that says nothing else: what the project earned and what of it went to holders, both
    languages. "" without a reading. Never raises."""
    try:
        r = P.jedan(mint=mint, now=now, path=path) if na_popisu(mint) else None
        if not r or r["prihod30"] is None:
            return ""
        out = ""
        for lang in ("hr", "en"):
            t = TX[lang]
            red = [t["k_star"].format(d=_dan(r["dan"], lang))] if r["staro"] else [
                t["v"][r["smjer"] or "nz"].format(p=_usd(r["prihod30"], lang), r=_pc(abs(r["promjena"] or 0), lang))] + (
                [t["skok"]] if r["skok"] else []) + [_drz(r, lang)]
            out += f'<p class=pk-{lang} lang={lang} translate=no>{esc(" ".join(red))} <a href="#prihod">{esc(t["v_a"])} ↓</a></p>'
        return out
    except Exception as e:  # noqa: BLE001 - the panel then has no sentence
        print(f"prihodi: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def kartica(mint, now=None, path=None):
    """The block of the token page, "" for a token without income. Never raises."""
    try:
        r = P.jedan(mint=mint, now=now, path=path) if na_popisu(mint) else None
        if not r:
            return ""
        out = ""
        for lang in ("hr", "en"):
            t = TX[lang]
            red = "".join(f"<div><dt>{esc(a)}</dt><dd>{esc(b)}{f'<small>{esc(c)}</small>' if c else ''}</dd></div>" for a, b, c in _k_red(r, lang))
            out += (f"<div class=pk-{lang} lang={lang} translate=no><h2>{esc(t['k_h'])}</h2><p class=g>{esc(recenica(r, lang))}</p>"
                    f"<p>{esc(r['zaradjuje'][_j(lang)])}</p><dl>{red}</dl><p class=m>{esc(t['k_nfa'])}</p>"
                    f'<p><a href="{PUT}#p-{r["id"]}">{esc(t["tablica"])} →</a></p></div>')
        return f"{K_CSS}<section class=pk id=prihod>{out}</section>"
    except Exception as e:  # noqa: BLE001 - the page never breaks over this block
        print(f"prihodi: {type(e).__name__}: {e}"[:200], flush=True)
        return ""
