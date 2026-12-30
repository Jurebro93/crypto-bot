"""Plain-language reading of everything the bot knows about one token: what may happen and on what evidence.

Every sentence is built from a stored number (no free text is invented), so the interpretation can be checked
against the sections below it in the pop-up / token page. It is a reading of the data, not advice.
"""
import time

from ui import confidence, data, evidence
from ui.html import esc
from ui.labels import bez_sluzbe


def _pct(v):
    v = v or 0
    return v / 100 if v > 100 else v


def _usd(x):
    return f"${x / 1e6:.1f}M" if x >= 1e6 else f"${x / 1e3:.0f}k" if x >= 1e3 else f"${x:.0f}"


def _smart(wallets, syms):
    """Sentences about smart buyers and their track record (hype.db smart_wallets + the wallet registry)."""
    known = {w["wallet"]: w for w in data.smart_wallets()}
    reg = {w["wallet"]: w for w in data.wallets()}
    lines = []
    for w in wallets[:4]:
        st = data.js((known.get(w) or {}).get("stats"), {}) or {}
        rs = (reg.get(w) or {}).get("stats") or {}
        bits = []
        if st.get("source") == "gmgn":
            if st.get("pnl_usd_7d"):
                bits.append(f"zaradio {_usd(st['pnl_usd_7d'])} u 7 dana (GMGN)")
            if st.get("win_rate"):
                bits.append(f"{st['win_rate']:.0%} trejdova u plusu")
        else:
            pnl = rs.get("closed_pnl_sol") if rs else st.get("pnl_sol")
            if pnl:
                bits.append(f"{pnl:+.1f} SOL na zatvorenim pozicijama")
            wr = rs.get("win_rate") if rs else st.get("win_rate")
            if wr:
                bits.append(f"{wr:.0%} u plusu")
        big = rs.get("big_wins") or st.get("big_wins")
        if big:
            bits.append(f"{big} trejdova barem 2x")
        early = [syms.get(t) or t[:6] for t in (st.get("early_in") or []) if t]
        if early:
            bits.append("rano ušao u " + ", ".join(early[:3]))
        lines.append(f"wallet {w[:4]}…{w[-4:]}" + (f" ({'; '.join(bits)})" if bits else ""))
    return lines


DAN = 86400                                  # what a signal saw is said as today's for a day (25.12. for the chance, 30.12. for all of it)
TRAJNO = ("smart_buyers", "pumpfun")         # of its details: who bought first and how the supply is split; the rest is of that moment


def trajno(det):
    return {k: v for k, v in (det or {}).items() if k in TRAJNO}


def uloga(ev, now=None):
    """"canonical" while an event of the calendar that this token is the real one of is still to come (30.12.: one of 1 November was still a reason on 30 December)."""
    dan = time.strftime("%Y-%m-%d", time.gmtime(now))
    return "canonical" if any(e["role"] == "canonical" and str(e.get("event_date") or "") >= dan for e in ev or ()) else None


def interpret(mint, view=None):
    """(headline, [paragraph html]) for the top of a token's page.
    view (8.12., zapis/): ui/tokenstranica.app_view of the page. For a token with a stored record the sentences print
    the page's ONE market cap and ONE liquidity, each named by what it is (the header and "Tržište" print the same
    ones). Words only: the score below keeps reading the live pair, as before."""
    sigs = data.hype_signals("token=?", (mint,), "ts DESC", limit=200)
    sig = sigs[0] if sigs else None
    _, det = evidence.details(mint)
    rugs = data.rug_reports(mint)
    rug = rugs[0] if rugs else None
    ev = data.event_tokens(mint)
    pair = evidence.live_pair(mint)
    _, tw = evidence.tweets(mint)
    f = (data.js(sig["features"], {}) or {}) if sig else {}
    now = time.time()
    staro = bool(sig) and now - (sig.get("ts") or 0) > DAN
    if staro:
        f, det, tw = {}, trajno(det), []
    ev = [e for e in ev if str(e.get("event_date") or "") >= time.strftime("%Y-%m-%d", time.gmtime(now))]
    mk = (rug or {}).get("data", {}).get("market") or {}
    liq = ((pair or {}).get("liquidity") or {}).get("usd") or (sig or {}).get("liquidity") or mk.get("liquidity")
    mcap = (pair or {}).get("marketCap") or (pair or {}).get("fdv") or (sig or {}).get("mcap") or mk.get("mcap")
    role = "canonical" if any(e["role"] == "canonical" for e in ev) else None
    conf, parts = confidence.score(sig["score"] if sig and not staro else None, f, det, rug["verdict"] if rug else None, role, liq, mcap)
    level, _ = confidence.level(conf)
    sym = ((pair or {}).get("baseToken") or {}).get("symbol") or (sig or {}).get("symbol") or (rug or {}).get("symbol") or mint[:6]
    syms = data.symbols()

    nw = (view or {}).get("nw") or {}
    mc_say, mc_word, liq_say, liq_word = mcap, "mcap", liq, ""
    if nw.get("mcap_kind") == "fdv" and nw.get("fdv"):
        mc_say, mc_word = nw["fdv"], "potpuno razrijeđena vrijednost (FDV)"
    elif nw.get("mcap"):
        mc_say = nw["mcap"]
    if nw.get("liq") is not None and nw.get("liq_kind") in ("all", "pool"):
        liq_say, liq_word = nw["liq"], " u svim poolovima" if nw["liq_kind"] == "all" else " u jednom poolu"

    pro, con, facts = [], [], []
    # market
    if pair:
        chg = pair.get("priceChange") or {}
        vol = pair.get("volume") or {}
        tx = (pair.get("txns") or {}).get("h1") or {}
        from ui import pages     # 25.12.: the age "Tržište" of the same page prints, not that of the pool just read
        lab, age = pages.starost_tokena(mint, view, pair)
        if age:
            age = esc(age[:-1] + "dana" if age.endswith(" d") else age)
            facts.append(f"{esc(sym)} je star {age}" if lab == "Starost" else f"pool koji čitamo star je {age}")
        facts.append(f"{mc_word} {_usd(mc_say or 0)}, likvidnost {_usd(liq_say or 0)}{liq_word}")
        if vol.get("h1"):
            facts.append(f"u zadnjem satu {_usd(vol['h1'])} volumena i {tx.get('buys', 0)} kupnji naspram {tx.get('sells', 0)} prodaja")
        if chg.get("h1") is not None:
            facts.append(f"cijena {chg['h1']:+.0f}% u 1 h i {chg.get('h24') or 0:+.0f}% u 24 h")
    # smart money
    sm = det.get("smart_buyers") or []
    if sm:
        pro.append(f"Među prvim kupcima je <b>{len(sm)} smart walleta</b> s dokazanim rezultatima: "
                   + esc("; ".join(_smart(sm, syms))) + ". Takvi walleti obično ulaze prije rasta, pa je to najjači "
                   "pojedinačni signal koji alat ima.")
    # X / influencers
    x = det.get("x") or {}
    authors, views, infl = {}, 0, []
    for t in tw:
        h, fol, _ = evidence._author(t)
        authors[h] = max(authors.get(h, 0), fol)
        views += t.get("viewCount") or 0
    infl = sorted(((h, n) for h, n in authors.items() if n >= 10000), key=lambda r: -r[1]) or \
        [tuple(i) for i in x.get("influencers") or []]
    n_auth = len(authors) or x.get("authors") or 0
    if infl:
        n = len(infl)
        pro.append(f"Na X-u ga je objavio <b>{n} {'veći račun' if n == 1 else 'veća računa' if n < 5 else 'većih računa'}</b> ("
                   + esc(", ".join(f"@{h} s {n:,} pratitelja" for h, n in infl[:3]))
                   + f"); ukupno {n_auth} različitih autora i {views:,} pregleda. Kad veliki računi objave CA, dolazi novi "
                   "val kupaca.")
    elif n_auth >= 5:
        pro.append(f"Na X-u ga spominje {n_auth} različitih autora ({views:,} pregleda), ali bez velikih influencera, "
                   "pa je buzz zasad organski i malen.")
    elif sig and not staro:
        con.append("Na X-u se o njemu gotovo ne priča" + (f" ({n_auth} autora)" if n_auth else "") + ".")
    if f.get("kol_x"):
        pro.append("Praćeni KOL računi su ga objavili na X-u.")
    kg = det.get("kol_group") or {}
    if kg.get("dev_selling"):
        con.append(f"Grupni KOL poziv ({kg.get('n_authors')} autora u 30 min), ali walleti koji su kupili prije poziva "
                   "prodaju u njega.")
    elif kg:
        pro.append(f"Grupni KOL poziv na X-u: {kg.get('n_authors')} autora u 30 min, od toga {kg.get('n_good')} s dobrom "
                   "poviješću poziva (stranica KOL-ovi).")
    pf = det.get("pumpfun") or {}
    if pf.get("kolCount"):
        pro.append(f"Na pump.fun ga trejda {pf['kolCount']} KOL walleta.")
    if det.get("x_trend"):
        pro.append(f"Ime je trenutno trending tema na X-u („{esc(det['x_trend'])}“), pa ga ljudi nalaze sami.")
    if det.get("copycats"):
        (pro if det["copycats"] >= 5 else facts).append(
            f"Postoji {det['copycats']} tokena istog imena iz zadnja 3 dana: tema je živa"
            + (", a ovaj je vodeći među njima" if role == "canonical" else "")
            + ("." if det["copycats"] >= 5 else ""))
    if det.get("search_rise"):
        pro.append(f"Google pretraga imena porasla je {det['search_rise']}x u 24 h.")
    if (f.get("turnover") or 0) >= 0.7 and (f.get("buy_pressure") or 0) >= 0.4:
        pro.append("Novac ulazi brzo i kupci prevladavaju nad prodavačima.")
    if role == "canonical" and ev:
        pro.append(f"Pravi je token događaja „{esc(ev[0]['event'])}“ ({esc(ev[0]['event_date'])}); oko takvih datuma "
                   "interes obično raste.")
    # holders / rug
    if pf:
        t10, bund = _pct(pf.get("top10HoldersPercent")), _pct(pf.get("bundlerOwnedPercent"))
        if t10 < 35 and bund < 15:
            pro.append(f"Ponuda je raspršena: top 10 holdera drži {t10:.0f}%, bundleri {bund:.0f}%, {pf.get('holders') or '?'} holdera.")
        else:
            con.append(f"Ponuda je koncentrirana (top 10 drži {t10:.0f}%, bundleri {bund:.0f}%): par walleta može srušiti cijenu.")
    if rug:
        d = rug["data"]
        if rug["verdict"] == "ODBAČEN":
            con.append("Rug filter ga je <b>odbacio</b>: " + esc(bez_sluzbe("; ".join(d.get("hard_fails", [])[:2]))) + ".")
        elif rug["verdict"] == "VISOK RIZIK":
            con.append("Rug filter: visok rizik (" + esc("; ".join(d.get("flags", [])[:2])) + ").")
        elif rug["verdict"] == "PROLAZI":
            pro.append("Rug filter ga je pustio: nema bundlea, insajderskih klastera ni lažnog volumena iznad pragova.")
        else:
            con.append("Rug filter: oprez (" + esc("; ".join(d.get("flags", [])[:2])) + ").")
    else:
        con.append("Rug filter ga još nije provjerio, pa holderi i dev nisu potvrđeni.")
    if liq_say is not None and liq_say < 10000:
        con.append(f"Likvidnost je mala ({_usd(liq_say)}): i mala prodaja jako miče cijenu, a izlaz je skup.")
    if mc_say and mc_say > 1_000_000:
        con.append((f"Već je na {_usd(mc_say)} mcap" if mc_word == "mcap" else f"Njegova {mc_word} već je {_usd(mc_say)}")
                   + ", pa je prostor za višestruki rast manji nego kod svježih tokena.")
    if (f.get("momentum") or 0) >= 0.9 and (f.get("buy_pressure") or 0) < 0.2:
        con.append("Cijena je već jako skočila, a kupci više ne prevladavaju: moguće je da je vrh prošao.")
    h1 = ((pair or {}).get("priceChange") or {}).get("h1")
    crashed = h1 is not None and h1 <= -50
    if crashed:
        con = [c for c in con if not c.startswith("Cijena je već jako skočila")]
        con.insert(0, f"<b>Cijena je pala {-h1:.0f}% u zadnjem satu</b>: rani kupci ili dev su izašli, a takvi tokeni se "
                      "rijetko vrate.")
    if not sm and sig:
        con.append("Nijedan poznati smart wallet nije među prvim kupcima.")

    # what the tool expects
    if rug and rug["verdict"] == "ODBAČEN":
        head = f"Alat ne bi ulazio u {esc(sym)}: rug filter je našao tvrdi problem."
    elif crashed:
        head = f"Alat ne bi sada ulazio u {esc(sym)}: cijena se srušila u zadnjem satu, signali su od prije pada."
    elif staro:
        from ui.xsvjeze import datum
        head = f"Novih znakova nema; zadnji je od {datum(sig['ts'])}"
    elif level == "visoka":
        head = (f"Alat vidi <b>dobru šansu</b> da {esc(sym)} nastavi rasti u sljedećim satima: više neovisnih izvora "
                "se slaže.")
    elif level == "srednja":
        head = (f"Alat vidi <b>umjerenu šansu</b> za rast {esc(sym)}: postoje pravi signali, ali nisu svi potvrđeni.")
    else:
        head = (f"Alat zasad <b>ne vidi dovoljno dokaza</b> da će {esc(sym)} rasti: signala je malo ili su slabi.")
    if not staro:
        head += f" Pouzdanost {conf}/100 ({level})."   # 10.11. (prijedlog 4.3): "Confidence" → "pouzdanost" svugdje

    out = []
    if facts:
        out.append("<p><b>Stanje:</b> " + "; ".join(facts) + ".</p>")
    if pro:
        out.append("<p><b>Zašto bi mogao rasti:</b> " + " ".join(pro) + "</p>")
    if con:
        out.append("<p><b>Što govori protiv:</b> " + " ".join(con) + "</p>")
    watch = []
    if not sm:
        watch.append("ulazak smart walleta")
    if not infl:
        watch.append("objava većeg influencera")
    if not rug:
        watch.append("rezultat rug provjere")
    if watch:
        out.append("<p class=mut><b>Što bi podiglo procjenu:</b> " + ", ".join(watch) + ". Prodaje deva ili top holdera, pad "
                   "likvidnosti ili prestanak spominjanja na X-u bi je spustili.</p>")
    out.append("<p class=mut style='font-size:12px'>Ovo je čitanje izmjerenih podataka, ne savjet." + ("" if staro else " Koliko je takva procjena "
               "dosad bila točna vidi se u tablici „Je li confidence točan?“ na stranici Demo trading.") + "</p>")
    return head, out


# ---------- 10.11.: one verdict for the token page (prijedlog 4.3, maketa token.html) --------------------------------
# The page starts with a panel: "Pouzdanost 94 · šansa za skok 87", one verdict in big letters ("Naglo je skočio"), one
# sentence, and one line "Za: ... Protiv: ...". Every word comes from a stored number or check; the full reading
# (interpret) stays one tap away under "Cijelo tumačenje".

# short names of the confidence parts (ui/confidence.parts_keyed keys) for the "Za / Protiv" line
SHORT = {"hype": "hype ocjena", "x_buzz": "spominju ga na X-u", "smart_money": "smart walleti", "kol": "KOL-ovi",
         "telegram": "Telegram pozivi", "x_trend": "trending na X-u", "event": "pravi token eventa",
         "holders_ok": "zdravi holderi", "holders_conc": "koncentrirani holderi", "ekipa_insajder": "insajderski ulaz ekipe",
         "primio_supply": "plaćena promocija", "ozbiljan": "ozbiljan projekt", "sumnjivi": "sumnjivi socijali",
         "rug_ok": "rug prolazi", "rug_oprez": "rug: oprez", "rug_rizik": "rug: visok rizik", "liq_low": "mala likvidnost",
         "mcap_big": "već velik mcap", "mcap_small": "premali mcap", "top_chase": "kupnja vrha",
         "snaga_volumen": "drži volumen", "rast_holdera": "holderi rastu", "organski": "organski promet",
         "odbacen": "rug filter ga je odbacio"}
NOT_IN_LINE = ("hype",)
ZONE_LO, ZONE_HI = 0.80, 1.25   # = ui/prijedlog PULL_X / DROP_X: the entry zone of a suggested token


def za_protiv(keyed, scored=None, n=4):
    """(za, protiv): short names of the parts that added and took points, biggest first.
    keyed: confidence.parts_keyed(...) [(key, points, text)]; scored: confidence.score(...)[1] [(points, text)] when a
    learned model re-weighed them (its points win, matched by text). Parts worth 0 are left out."""
    pts = {t: p for p, t in (scored or [])}
    # the hype score is the base every token has, not a confirmation: it stays in the full reading, not in "Za"
    rows = [(k, pts.get(t, p)) for k, p, t in keyed or () if k not in NOT_IN_LINE]
    za = [SHORT.get(k, k) for k, p in sorted(rows, key=lambda r: -r[1]) if p > 0][:n]
    protiv = [SHORT.get(k, k) for k, p in sorted(rows, key=lambda r: r[1]) if p < 0][:n]
    return za, protiv


def za_protiv_line(za, protiv, html=False):
    """"Za: ozbiljan projekt, smart walleti, rug prolazi. Protiv: ništa zabilježeno." as (za_text, protiv_text).
    html=True (the token page): escaped, every name in its own <span>, so the English page translates each name once
    instead of every combination of names (13.11., ui/i18n)."""
    if html:
        one = lambda xs, none: (", ".join(f"<span>{esc(x)}</span>" for x in xs) + ".") if xs else f"<span>{none}</span>"
        return one(za, "ništa izmjereno."), one(protiv, "ništa zabilježeno.")
    return ((", ".join(za) + ".") if za else "ništa izmjereno.", (", ".join(protiv) + ".") if protiv else "ništa zabilježeno.")


def zone_sentence(x):
    """Where the price is against the analysis (x = mcap now / mcap at the suggestion)."""
    if x is None:
        return ""
    d = (x - 1) * 100
    if abs(d) < 3:
        return "Cijena je ista kao kod analize."
    from ui.redak import pct
    return f"Cijena je {pct(abs(d), sign=False)} {'iznad' if d > 0 else 'ispod'} analize."


def token_verdict(conf, mcap=None, rug_verdict=None, locked=None, top_verdict=None, h1=None, zone_x=None):
    """(word, kind) of the token page panel. kind is a ui/redak dot colour ("good", "warn", "bad", "").
    The order is the order of what stops a buy: rugged / rejected / failed the check first, then a crash in the last
    hour, then where the price is against the analysis (same limits as Pregled), then the confidence level.
    25.12. (vlasnik: "Napravi"): the words say what happened, never what to do."""
    if locked:
        # 2.12. (vlasnik): "Rugan" only when it is rugged; a failed safety check is a risk, not a fact about the token
        return ("Rugan", "bad") if "rugan" in str(locked) else ("Visok rizik: pao na provjeri sigurnosti", "bad")
    rv = (rug_verdict or "").upper()
    if rv == "ODBAČEN":
        return "Pao na provjeri ruga", "bad"
    if (top_verdict or "") == "pao":
        return "Pao na provjeri sigurnosti", "bad"
    if rv == "VISOK RIZIK":
        return "Visok rizik", "bad"
    if h1 is not None and h1 <= -50:
        return "Još pada", "bad"
    if mcap and mcap < 30_000:
        return "Ispod 30k $", ""
    if zone_x is not None:
        if zone_x >= ZONE_HI:
            return "Naglo je skočio", "warn"
        if zone_x <= ZONE_LO:
            return "Pao od analize", "warn"
        return "Blizu cijene iz analize", "good"
    lvl, _ = confidence.level(conf or 0)
    return {"visoka": ("Dobra šansa", "good"), "srednja": ("Umjerena šansa", "warn")}.get(lvl, ("Premalo dokaza", ""))


def token_sentence(reasons, word, zone_x=None, why_bad=None, h1=None):
    """One sentence under the verdict: what stops the buy when something does, else the strongest measured reason,
    plus where the price is against today's suggestion."""
    if why_bad:
        return why_bad.rstrip(".") + "."
    if h1 is not None and h1 <= -50:
        return f"Cijena je pala {-h1:.0f} % u zadnjem satu: rani kupci ili dev su izašli."
    first = (reasons or [""])[0].strip()
    return " ".join(x for x in (first, zone_sentence(zone_x)) if x) or "Signala je malo; čeka se smart wallet, influencer ili rug provjera."


def html(mint):
    try:
        head, paras = interpret(mint)
    except Exception as e:  # never break the page over the summary
        print(f"narrative {mint}: {type(e).__name__}: {e}")
        return "<div class=card><span class=mut>Sažetak za ovaj token trenutno se ne može složiti; podaci ispod su potpuni.</span></div>"
    return (f"<div class=card style='border-left:4px solid var(--acc)'><div style='font-size:16px;margin-bottom:6px'>{head}</div>"
            + "".join(paras) + "</div>")


def verdict_html(mint):
    """Token page top: the one-sentence verdict, the full interpretation one tap away."""
    try:
        head, paras = interpret(mint)
    except Exception as e:  # never break the page over the summary
        print(f"narrative {mint}: {type(e).__name__}: {e}")
        return ""
    more = f"<details><summary>Cijelo tumačenje</summary>{''.join(paras)}</details>" if paras else ""
    return f"<div class=verdict>{head}{more}</div>"
