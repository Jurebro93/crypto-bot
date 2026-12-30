"""The diary of learning, every Monday (28.12.2026.): the same five parts every week, plain sentences filled with numbers, both languages written here. No AI. ui/nauceno.py shows them.

    1  what the week of Bitcoin was made of    2  what was learned    3  what no longer holds    4  our own record    5  how long until the next verdict

Never a cause, never where a price goes, never advice. The part of the bets with borrowed money gets no share: that would read as "so much of the fall was leverage", and the number depends on the
definition (uzrok.py). Told is only that a part of the movement came in those hours, when it counts, and in how many hours the gap was unusual, beside a usual week. Nothing here can be taken back,
so only a confirmed link is told as one, a hint is called a hint and stands beside the number of links checked, and hints that are no more than chance gives (ui/zakljucci) are not told at all. How the
unseen estimates compare with guessing is told only by their verdict: with a coin in place of the market "3 of 3 ways did better" stood in 21 of 100 diaries after the first week.

    skupi(con, now, ned, stanja)            the numbers of the week that ended with the Sunday `ned`; stanja: what the links stand at (posao.veze)
    recenice(b)                             ([five parts], [the same in English]) of them; pure
    sutra(razine, i)                        what is said of the day after while no link with it is confirmed, there and in ui/nauceno.py; razine: {"tehno|1": level} of all links
    otisak(con, od, do, kad)                (how many rows, their sha256) of what was found in those days and stood here at the second `kad` (uzrok, veza, odgovor, pitanje): with the rows anybody
                                            can work it out again, also when more of them have come in since
    upisi(con, now, ned, tjedan, stanja)    writes one week, once
"""
import hashlib
import json
from statistics import median

from ucenje import podaci as P, uzrok as U
from ui.zakljucci import bez_slucajnih, broj, datum, mnozina, razina

D = 86400
IME = {"tehno": ("tehnološke dionice", "technology shares"), "dionice": ("velike američke dionice", "large US shares"), "zlato": ("zlato", "gold"), "euro": ("euro", "the euro"),
       "dolar": ("dolar", "the dollar")}
OBRNUTO = (" (u suprotnom smjeru)", " (the opposite way)")
GOTOVO_SVE = 95
OBICNIH_TJEDANA, NAJMANJE_TJEDANA = 26, 8      # what a usual week is: the middle one of so many before it, of at least so many


def _popis(x, i):
    return ", ".join(x[:-1]) + (" i ", " and ")[i] + x[-1] if len(x) > 1 else "".join(x)


def _imena(kljucevi, stanja, i):
    """The names of links ("tehno|0") as a list in a sentence."""
    return _popis([IME[k.split("|")[0]][i] + (OBRNUTO[i] if (stanja[k]["stanje"] or "").endswith("-") else "") for k in kljucevi], i)


def _obicno(con, ned):
    """In how many hours of a usual week the gap was unusual; None while too few whole weeks are known."""
    tjedni = {}
    for x in P.dani(con, "BTC", ned - 7 * (OBICNIH_TJEDANA + 1) + 1, ned - 7):
        tjedni.setdefault((ned - x["dan"]) // 7, []).append(x["razmak_h"])
    cijeli = [sum(x) for x in tjedni.values() if len(x) == 7]
    return round(median(cijeli)) if len(cijeli) >= NAJMANJE_TJEDANA else None


def _razine(stanja):
    """{link: its level} as it may be said."""
    return bez_slucajnih({k: razina(x["stanje"]) for k, x in stanja.items()})


def skupi(con, now, ned, stanja):
    from zapisnik import podaci as L
    dani, danas = P.dani(con, "BTC", ned - 6, ned), int(now) // D * D
    sudovi = P.sudovi(con)                         # before anything else of the ledger: it waits while that is being written, and without an answer the week waits for the next look
    zapisano, px = L.sazetak(), dict(con.execute("SELECT dan, px FROM dan WHERE coin='BTC' AND dan IN (?,?)", (ned - 7, ned)))
    r7, presude = zapisano.get(("raspon7", "", 1)) or {}, [x["presuda"]["prolazi"] for x in sudovi if x["presuda"]]
    (n, svih), zadnji = con.execute("SELECT COUNT(*), MAX(redni) FROM pitanje").fetchone(), con.execute("SELECT brojke FROM dnevnik ORDER BY tjedan DESC LIMIT 1").fetchone()
    # new and gone are held against what the last diary told: a lone hint was in none
    vrijedi, receno = [k for k, v in _razine(stanja).items() if v in ("naznaka", "potvrdeno")], json.loads(zadnji[0])["vrijedi"] if zadnji else []
    return {
        "dana": len(dani), "pomak": 100 * (px[ned] / px[ned - 7] - 1) if len(px) == 2 else None, "udjeli": {k: round(v[0], 1) for k, v in U.udjeli(P.slozi(dani), 1).items()},
        "broji": dani[-1]["broji"] if dani else [], "razmak_h": sum(x["razmak_h"] for x in dani), "obicno_h": _obicno(con, ned), "prisilno": [x["prisilno"] for x in dani],
        "prvi": not zadnji, "stanja": stanja, "vrijedi": vrijedi, "novo": [k for k in vrijedi if zadnji and k not in receno],
        "nestalo": [[k, x["od"] == danas and x["prije_od"] or x["od"]] for k, x in stanja.items() if k in receno and k not in vrijedi],
        "rasponi": [r7.get("tocno", 0), r7.get("n", 0)], "presude": [sum(presude), len(presude)],
        "jutara": max((x["razdoblja"] for k, x in zapisano.items() if k[0].startswith("ucenje1_") and k[0] != "ucenje1_udio" and x["n"]), default=0),
        "sudovi": {str(h): [min((x["jutara"] for x in sudovi if x["dana"] == h and not x["vrsta"].endswith("_trziste")), default=0), t] for h, t in _treba(con).items()},
        "pitanja": [n, svih]}


def _treba(con):
    return {int(v[len("ucenje")]): n for v, n in con.execute("SELECT vrsta, slucajeva FROM verzija")}


def _tjedan(b, i):
    x, u, broji, n = b["pomak"], b["udjeli"], b["broji"], b["dana"]
    if x is None:
        return ("Za ovaj tjedan nemamo sve cijene Bitcoina.", "For this week we do not have all prices of Bitcoin.")[i]
    p = broj(abs(x), 1)[i]
    out = [(("Bitcoin se u tjednu gotovo nije pomaknuo.", "Bitcoin hardly moved over the week.") if abs(x) < .05 else
            (f"Bitcoin je u tjednu {'porastao' if x > 0 else 'pao'} {p}\u00a0%.", f"Over the week Bitcoin {'rose' if x > 0 else 'fell'} {p}%."))[i]]
    if n < 7:
        out.append((f"Za razlaganje imamo samo {n} od 7 dana, pa ovaj put ne kažemo što je išlo zajedno s cijenom.",
                    f"Only {n} of 7 days can be taken apart, so this time we do not say what went together with the price.")[i])
        return " ".join(out)
    s, o, oklade = (round(u.get(k, 0)) if k in broji else None for k in ("svijet", "objava", "posudeno"))
    if s is not None:
        razine = _razine(b["stanja"])                  # beside the links of the same page, a week without them is the exception, and says so
        ipak = all(any(razine.get(f"{n}|0") == "potvrdeno" for n in koji) for koji in (("tehno", "dionice"), ("zlato",)))
        out.append(((f"Taj tjedan nije išao zajedno s američkim dionicama i zlatom{', iako inače ide' * ipak}.",
                     f"That week it did not go together with US shares and gold{', although it usually does' * ipak}.") if s < 1 else
                    ("Gotovo sve kretanje išlo je zajedno s američkim dionicama i zlatom.", "Nearly all of the movement went together with US shares and gold.") if s >= GOTOVO_SVE else
                    (f"Od 100 dijelova kretanja {s} {mnozina(s, 'je išao', 'su išla', 'je išlo')} zajedno s američkim dionicama i zlatom.", f"Of 100 parts of the movement {s} went together with US shares and gold."))[i])
    if (o or 0) >= 1:
        out.append((f"Udio sati oko velikih američkih objava: {o} od 100.", f"The share of the hours around the big US releases: {o} of 100.")[i])
    # what went together with the price is no reason yet, and "the rest our measures do not explain" would call it one
    zasto = (("Zašto se cijena micala, naša mjerila ne kažu.", "Why the price moved, our measures do not say.") if max(x or 0 for x in (s, o, oklade)) >= 1 else
             ("Naša mjerila to ne objašnjavaju.", "Our measures do not explain it."))[i]
    h, obicno = b["razmak_h"], b["obicno_h"]
    if (oklade or 0) >= 1:
        out.append((f"Dio kretanja dogodio se u satima u kojima je razmak između cijene oklada s posuđenim novcem i obične cijene bio neobičan. Takvih je sati bilo {h} od {24 * n}",
                    f"A part of the movement came in hours in which the gap between the price of the bets with borrowed money and the plain price was unusual. There were {h} such hours of {24 * n}")[i])
    else:
        out.append(f"{zasto} " + (f"Razmak između cijene oklada s posuđenim novcem i obične cijene bio je neobičan u {h} od {24 * n} sati",
                                  f"The gap between the price of the bets with borrowed money and the plain price was unusual in {h} of {24 * n} hours")[i])
    out[-1] += (f"; u običnom tjednu takvih je oko {obicno}", f"; a usual week has about {obicno}")[i] * bool(obicno) + "."
    return " ".join(out + [zasto] * ((oklade or 0) >= 1))


def sutra(razine, i):
    r = [v for k, v in razine.items() if k.endswith("|1")]
    n, p = len(r), r.count("premalo")
    return (("Dan poslije nijedna veza nije potvrđena.", "The day after, no link is confirmed.") if "naznaka" in r else
            ("Dan poslije te veze više nema.", "The day after, that link is gone.") if not p else
            ("Za dan poslije još nemamo dovoljno podataka.", "For the day after we do not have enough data yet.") if p == n else
            (f"Dan poslije te veze nema kod {n - p} od {n}, za ostale još nemamo dovoljno podataka.",
             f"The day after, that link is gone for {n - p} of {n}, for the others we do not have enough data yet."))[i]


def _naucili(b, i):
    s, razine = b["stanja"], _razine(b["stanja"])
    cvrste, naznake = ([k for k, v in razine.items() if v == x] for x in ("potvrdeno", "naznaka"))
    isti, dalje = ([k for k in cvrste if k.endswith(x)] for x in ("|0", "|1"))
    if not cvrste and not naznake:
        return ("Zasad nijedna veza nije dovoljno čvrsta da bismo je spomenuli.", "So far no link is firm enough to mention.")[i]
    popis = lambda kljucevi: _popis([_imena([k], s, i) + (" dan poslije", " the day after")[i] * k.endswith("|1") for k in kljucevi], i)   # noqa: E731
    glagol, out = "ide" if len(isti) == 1 and isti[0] in ("zlato|0", "euro|0", "dolar|0") else "idu", []
    if isti:
        out.append((f"Inače istog dana zajedno s Bitcoinom {glagol} {_imena(isti, s, 0)}.", f"Usually {_imena(isti, s, 1)} {'move' if glagol == 'idu' else 'moves'} together with Bitcoin on the same day.")[i])
    out.append((f"Dan poslije veza se vidi za: {_imena(dalje, s, 0)}.", f"The day after a link is seen for: {_imena(dalje, s, 1)}.")[i] if dalje else sutra(razine, i) if isti else
               ("Zasad nijedna veza nije potvrđena.", "So far no link is confirmed.")[i])
    if naznake:
        out.append((f"Samo naznaka, od {len(razine)} provjerenih veza: {popis(naznake)}.", f"Only a hint, of {len(razine)} links checked: {popis(naznake)}.")[i])
    out.append(("Ovo je prvi dnevnik, pa ga nemamo s čime usporediti.", "This is the first diary, so there is nothing to compare it with yet.")[i] if b["prvi"] else
               (f"Novo ovaj tjedan: {popis(b['novo'])}.", f"New this week: {popis(b['novo'])}.")[i] if b["novo"] else ("Ovaj tjedan ništa novo.", "Nothing new this week.")[i])
    return " ".join(out)


def _oducili(b, i):
    if not b["nestalo"]:
        return ("Ovaj tjedan ništa.", "Nothing this week.")[i]
    return " ".join((f"Naznaka od {datum(od)[0]} više se ne vidi: {_imena([k], b['stanja'], 0)} i Bitcoin.", f"The hint from {datum(od)[1]} is no longer there: {_imena([k], b['stanja'], 1)} and Bitcoin.")[i]
                    for k, od in b["nestalo"])


def _zapisnik(b, i):
    (k, n), j, (prosli, svi) = b["rasponi"], b["jutara"], b["presude"]
    out = [(f"Od {broj(n)[0]} raspona za sedam dana cijena je na kraju bila unutar njih {broj(k)[0]} {mnozina(k, 'put', 'puta', 'puta')}.",
            f"Of {broj(n)[1]} ranges for seven days the price ended inside {broj(k)[1]}.")[i] if n else ("Rasponi za sedam dana još nemaju ishod.", "The ranges for seven days have no result yet.")[i]]
    if j:
        out.append((f"Procjena idućeg dana, koju nitko ne vidi, ima ishod za {j} {mnozina(j, 'jutro', 'jutra', 'jutara')}.",
                    f"The estimate of the next day, which nobody sees, has a result for {j} {'morning' if j == 1 else 'mornings'}.")[i])
        out.append((f"Načini procjene: presuđeno {svi}, prošlo {prosli}.", f"Ways of guessing: {svi} judged, {prosli} passed.")[i] if svi else
                   (f"Je li bolja od pogađanja, reći ćemo tek nakon {b['sudovi']['1'][1]}.", f"Whether it is better than guessing we will say only after {b['sudovi']['1'][1]}.")[i])
    else:
        out.append(("Procjena idućeg dana, koju nitko ne vidi, još nema ishod.", "The estimate of the next day, which nobody sees, has no result yet.")[i])
    return " ".join(out)


def _sud(b, i):
    (j, t), (j7, t7) = b["sudovi"]["1"], b["sudovi"]["7"]
    a, c = max(0, t - j), max(0, t7 - j7)
    return (f"Za prvi sud o procjeni idućeg dana treba {t} jutara, nedostaje ih još {a}. Za sedam dana treba {t7} tjedana, nedostaje ih još {c}.",
            f"The first verdict on the estimate of the next day needs {t} mornings, {a} are missing. For seven days it needs {t7} weeks, {c} are missing.")[i]


def recenice(b):
    return tuple([f(b, i) for f in (_tjedan, _naucili, _oducili, _zapisnik, _sud)] for i in (0, 1))


def otisak(con, od, do, kad):
    sha, n, kako = hashlib.sha256(), 0, {"od": od, "do": do, "kad": int(kad)}
    for sql in (f"SELECT coin, dan, v, pomak, {', '.join(U.DIJELOVI)}, razmak_h, broji FROM uzrok WHERE dan>:od AND dan<=:do AND ts<=:kad ORDER BY coin, dan, v",
                "SELECT niz, sutra, dan, od, n, r, z, stariji, noviji, razina, isto, velikih, provjera FROM veza WHERE dan>:od AND dan<=:do ORDER BY niz, sutra, dan",
                "SELECT kljuc, dan, n, r, z, razina, br, bz, blizanac, provjera FROM odgovor WHERE dan>:od AND dan<=:do ORDER BY kljuc, dan",
                "SELECT kljuc, kad, od, otisak, pomak, redni FROM pitanje WHERE kad<=:kad ORDER BY redni"):
        for r in con.execute(sql, kako):
            sha.update((json.dumps(r, ensure_ascii=False) + "\n").encode())
            n += 1
    return n, sha.hexdigest()


def upisi(con, now, ned, tjedan, stanja):
    b = skupi(con, now, ned, stanja)
    hr, en = recenice(b)
    n, sha = otisak(con, ned - 7, ned, now)
    con.execute("INSERT INTO dnevnik VALUES (?,?,?,?,?,?,?)", (tjedan, int(now), json.dumps(hr, ensure_ascii=False), json.dumps(en, ensure_ascii=False), json.dumps(b, ensure_ascii=False), n, sha))
    return n, sha
