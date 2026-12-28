"""From single facts to the two charts: one figure a day, and the prices where bets could fail next. Pure: no network, no database, no clock.

A fact is a row {"id", "racun", "ts", "vrsta", "usd", "strana", "prozor", "coin", "od", "do", "burza", "odgovor"} (likvidacije/podaci.py). They are the
accounts' claims, not our measurement; what is done here only decides which of them stands for a day and how sure the day may look.

dani(cinjenice, now)      the last DANA days (Europe/Zagreb), one figure each. The accounts write of "the last 24 hours", mostly at night and in the morning, so
    a statement belongs to the day its hours cover most (the middle of its window), not to the day of the post: what is posted at 8 in the morning speaks of
    yesterday. Of the statements of a day the one that covers it best is taken (_najbolja): a total before one side, of nearly equal ones the largest.
    cvrst      another account names nearly the same (the smaller is at least SLAZE of the larger), or a shorter window of another one already demands
               nearly as much
    jedan      the figure rests on one account
    ne_slazu   an account contradicts it at the same hour: the largest figure somebody else stands behind is taken instead, else the middle one (of two
               the smaller). One side of a day does not contradict its total, nor does a figure of the evening that of the morning: 24 hours roll on
    barem      only shorter windows are known, or a later one is larger than the figure of 24 hours: the day had at least this much
    samo       "rast" / "pad": the figure names only this side, so the whole day was at least this
    citan      False: nobody has read the posts of that day (posao.py did not run); without an amount that is something else than "no post"
    izvor      the statement the figure is taken from; izvor_strana: the one its sides are taken from
    popis      what the page lists under the day: one statement an account, the figure's own first, and everything that was left out
    izostavljeno   the statements that are not believed, by their key: "neobicno" (one account, more than ODSKOK times what anybody else says around that day
               and more than ODSKOK times a usual figure: a slip of a digit, an old record told again; a real crash is written about by many) or
               "proturjeci" (it says more for a few hours than the 24 hours around them had, or others deny it at the same hour)
  Two accounts that publish the same texts are one voice (racuni.json, isti_glas). The answers of an account to others count only when it published nothing
  of the kind itself. A day without a post has no figure ("usd" None), never 0. Days are never added up: the 24 hours of neighbouring days overlap.
ljestvica(cinjenice, cijene, now, coin)   the levels named in the last RAZINA_DANA days that the hourly close has not reached since the minute of the
    post; levels within SPOJI of each other are one mark. What an account named again later replaces its older levels (_novije).
"""
import bisect
import datetime as dt
from statistics import median
from zoneinfo import ZoneInfo

H, D = 3600, 86400
ZG = ZoneInfo("Europe/Zagreb")
DANA, RAZINA_DANA = 30, 7
SLAZE = 0.65                 # "nearly the same": within 35 %
ISTOVREMENO = 2 * H          # posts this close to each other speak of the same thing
JEDNAKO = 0.05               # statements whose 24 hours cover a day nearly as well (an hour more or less)
STRANE_UZ = 6 * H            # the sides of a total may come from another post this near to it
ODSKOK = 3
SPOJI = 0.01
DALEKO = 0.30                # a level farther from the price is told in words, not drawn
CIJENA_STARA = 30 * H        # an older price draws no ladder
CIJENA_UZ = 26 * H           # the price a post is compared with may be this much older than the post
OBICAN_MIN = 7               # days before a "usual day" is spoken of


def dan(ts):
    return dt.datetime.fromtimestamp(ts, ZG).date().isoformat()


def _granice(d):
    """(the first second of a Zagreb day, that of the next one)."""
    a = dt.date.fromisoformat(d)
    return tuple(dt.datetime.combine(x, dt.time(), ZG).timestamp() for x in (a, a + dt.timedelta(days=1)))


# ---------- days --------------------------------------------------------------------------------------------------------

def _izjave(redci):
    """What each post says about each period: [{"racun", "id", "ts", "odgovor", "prozor", "dan", "pokriva", "uk", "rast", "pad", "v", "receno"}]; v is the
    total when the post gives it (or both sides), else the one side it gives. receno: what stands in the post itself; the other side of a total is worked
    out. dan: the day its hours cover most, pokriva: how much of them lies in it."""
    po = {}
    for r in redci:
        po.setdefault((r["id"], r["prozor"]), []).append(r)
    out = []
    for (_i, w), rr in po.items():
        x = {s: max((r["usd"] for r in rr if r["strana"] == s), default=None) for s in ("ukupno", "rast", "pad")}
        receno = [s for s in x if x[s] is not None]
        uk, a, b = x["ukupno"], x["rast"], x["pad"]
        if uk is None and a is not None and b is not None:
            uk = a + b
        elif uk is not None and (a is None) != (b is None):         # a total and one side: the rest is the other side
            a, b = (a, max(0.0, uk - a)) if b is None else (max(0.0, uk - b), b)
        ts = rr[0]["ts"]
        d = dan(ts - w * H / 2)
        od, do = _granice(d)
        out.append({"racun": rr[0]["racun"], "glas": glas(rr[0]), "id": rr[0]["id"], "ts": ts, "odgovor": bool(rr[0].get("odgovor")), "prozor": w, "dan": d,
                    "pokriva": (min(ts, do) - max(ts - w * H, od)) / (w * H), "uk": uk, "rast": a, "pad": b, "v": uk if uk is not None else a if a is not None else b,
                    "receno": receno})
    return out


def kljuc(x):
    """A statement's name: the post and the hours it speaks of."""
    return f"{x['id']} {x['prozor']:g}"


def glas(r):
    """Whose voice a row is: two accounts that publish the same texts are one (racuni.json, isti_glas)."""
    return r.get("glas") or r["racun"].lower()


def blizu(a, b):
    return min(a, b) >= SLAZE * max(a, b)


def slazu_se(x, y):
    """Do two statements say nearly the same: like with like; a one-sided figure against a total when that side is most of it."""
    if x["uk"] is not None and y["uk"] is not None:
        return blizu(x["uk"], y["uk"])
    for s in ("rast", "pad"):
        if x[s] is not None and y[s] is not None:
            return blizu(x[s], y[s])
    return (x["uk"] is not None or y["uk"] is not None) and blizu(x["v"], y["v"])


def proturjeci(x, y):
    """Do two statements of the same hour exclude each other: like with like as the posts say it, and too far apart; or a total under one side."""
    if abs(x["ts"] - y["ts"]) > ISTOVREMENO:
        return False
    if any(not blizu(x[k], y[k]) for k, s in (("uk", "ukupno"), ("rast", "rast"), ("pad", "pad")) if s in x["receno"] and s in y["receno"]):
        return True
    return any("ukupno" in a["receno"] and "ukupno" not in b["receno"] and a["uk"] < SLAZE * b["v"] for a, b in ((x, y), (y, x)))


def _unutar(k, x):
    """Do the hours of k lie inside those of x (ten minutes more or less)."""
    return k["ts"] <= x["ts"] + 600 and k["ts"] - k["prozor"] * H >= x["ts"] - x["prozor"] * H - 600


def _premasuje(k, x):
    """Does k say more than x of the same thing: more than its total, or more of the one side that x names."""
    return k["v"] > 1.05 * x["v"] if x["uk"] is not None else any(x[s] is not None and (k[s] or 0) > 1.05 * x[s] for s in ("rast", "pad"))


def _pokriva_najbolje(izjave):
    """The one whose hours lie most in the day; of nearly equal ones the largest."""
    vrh = max(x["pokriva"] for x in izjave)
    return max((x for x in izjave if x["pokriva"] >= vrh - JEDNAKO), key=lambda x: (x["v"], x["pokriva"], x["id"]))


def _najbolja(izjave):
    """The statement that stands for the day: a total before one side, unless one side alone covers the day at least as well and is larger than the total."""
    ukupni, strane = [x for x in izjave if x["uk"] is not None], [x for x in izjave if x["uk"] is None]
    if not ukupni:
        return _pokriva_najbolje(strane)
    u = _pokriva_najbolje(ukupni)
    vece = [x for x in strane if x["pokriva"] >= u["pokriva"] and x["v"] > 1.05 * u["v"]]
    return _pokriva_najbolje(vece) if vece else u


def _vlastite(izjave):
    """Without the answers to others of an account that published the same kind of figure itself (a total, or at least one side)."""
    out = []
    for g in {x["glas"] for x in izjave}:
        sve = [x for x in izjave if x["glas"] == g]
        svoje = [x for x in sve if not x["odgovor"]]
        out += svoje if svoje and (any(x["uk"] is not None for x in svoje) or all(x["uk"] is None for x in sve)) else sve
    return out


def _uz(x, izjave, cija="glas", inace=lambda x, y: abs(y["ts"] - x["ts"])):
    """One statement of every other voice (or account) to hold against x: one that says nearly the same, else the first by `inace` (the nearest in time)."""
    po = {}
    for y in izjave:
        if y[cija].lower() != x[cija].lower():
            po.setdefault(y[cija].lower(), []).append(y)
    return [min(yy, key=lambda y: (not slazu_se(x, y), inace(x, y), y["id"])) for yy in po.values()]


def _neobicne(izjave, obicno):
    """The keys of the statements nobody else comes near (see the top). izjave: those of a day, of the one before and of the one after; obicno: what the
    accounts usually write of 24 hours (None: too few to tell). From the largest down, so two odd ones do not stand up for each other."""
    out, ostale = set(), sorted(izjave, key=lambda x: -x["v"])
    while ostale and obicno:
        x = ostale[0]
        drugi = max((y["v"] for y in ostale if y["glas"] != x["glas"]), default=0)
        if x["v"] <= ODSKOK * max(drugi, obicno):
            break
        out.add(kljuc(x))
        ostale = ostale[1:]
    return out


def _strane(x, izjave):
    """(rast, pad, the rest whose side nobody named, the statement that told it) of a figure of 24 hours: from the post itself, else from the one near to
    it that names the largest part."""
    if x["rast"] is not None or x["pad"] is not None:
        y = x
    else:
        y = max((y for y in izjave if (y["rast"] is not None or y["pad"] is not None) and abs(y["ts"] - x["ts"]) <= STRANE_UZ
                 and (y["rast"] or 0) + (y["pad"] or 0) <= 1.02 * x["v"]), key=lambda y: (y["rast"] or 0) + (y["pad"] or 0), default=None)
    a, b = ((y["rast"] or 0.0), (y["pad"] or 0.0)) if y else (0.0, 0.0)
    if a + b > 1.01 * x["v"]:                    # up to one per cent it is rounding: the page then shows the sides as they were written
        a, b = a * x["v"] / (a + b), b * x["v"] / (a + b)
    ostalo = x["v"] - a - b
    return a, b, ostalo if ostalo > .01 * x["v"] else 0.0, y


def _izbor(puni, kratki):
    """(the statement a day is drawn from, how sure it is, the short windows that contradict it, the figure of 24 hours that cannot be right or None).
    puni: the statements of 24 hours, kratki: those of shorter windows."""
    # who can stand behind a figure of 24 hours: another one of 24 hours, or a short window of an account that says nothing else about the 24 hours
    svjedoci = puni + [k for k in kratki if k["glas"] not in {y["glas"] for y in puni}]

    def oslonac(x):
        return any(slazu_se(x, y) for y in svjedoci if y["glas"] != x["glas"])
    x, znak, losi = _najbolja(puni) if puni else None, {}, []
    protiv = _uz(x, [y for y in puni if proturjeci(x, y)]) if x and not oslonac(x) else []
    if protiv:
        svi = sorted([x] + protiv, key=lambda y: -y["v"])
        potvrden = next((y for y in svi if oslonac(y)), None)
        x = potvrden or svi[len(svi) // 2]                                # of two the smaller, of three the middle one
        znak = {"cvrst": bool(potvrden), "ne_slazu": True}
    elif x:
        znak = {"cvrst": oslonac(x), "jedan": not oslonac(x)}
    for q in sorted(kratki, key=lambda q: -q["v"]):
        if x and q["v"] <= 1.05 * x["v"]:
            break
        drugi = [y for y in puni + kratki if y["glas"] != q["glas"] and y is not x and (_unutar(q, y) or abs(y["ts"] - q["ts"]) <= ISTOVREMENO)
                 and (slazu_se(y, q) or y["v"] >= q["v"])]
        unutar = x is not None and _unutar(q, x)
        if unutar and not slazu_se(x, q) and _premasuje(q, x):             # far more in a few hours than in the 24 around them: one of the two is wrong
            if drugi:
                return None, {}, [], x
            losi.append(q)
            continue
        sam = not drugi and not (unutar and x["glas"] != q["glas"] and slazu_se(x, q))
        return q, {"barem": True, "cvrst": not sam, "jedan": sam}, losi, None
    return x, znak, losi, None


def jedan_dan(izjave, neobicne=()):
    """The figure of one day; izjave: every statement of that day about the whole market; neobicne: the keys that are not believed (_neobicne)."""
    van = {kljuc(x): "neobicno" for x in izjave if kljuc(x) in neobicne}
    dobre = [x for x in izjave if kljuc(x) not in van]
    puni, kratki, porekli = _vlastite([x for x in dobre if x["prozor"] == 24]), [], []
    for x in (x for x in dobre if x["prozor"] < 24):      # porekli: a short window that all others deny at the same hour
        uz = [y for y in dobre if y["glas"] != x["glas"] and abs(y["ts"] - x["ts"]) <= ISTOVREMENO and .5 <= y["prozor"] / x["prozor"] <= 2]
        (porekli if uz and all(y["v"] < SLAZE * x["v"] for y in uz) else kratki).append(x)
    while True:
        x, znak, losi, krivi = _izbor(puni, kratki)
        if krivi is None:
            break
        van[kljuc(krivi)] = "proturjeci"                                   # without it the choice begins again
        puni = [y for y in puni if y is not krivi]
    out = {"usd": None, "rast": 0.0, "pad": 0.0, "nije": 0.0, "cvrst": False, "jedan": False, "ne_slazu": False, "barem": False, "samo": None, "prozor": 24,
           "racuna": len({y["glas"] for y in izjave}), "izvor": x, "izvor_strana": None, **znak}
    if out["barem"]:
        out.update(usd=x["v"], rast=x["rast"] or 0.0, pad=x["pad"] or 0.0, prozor=x["prozor"], izvor_strana=x)
        out["nije"] = max(0.0, x["v"] - out["rast"] - out["pad"])
    elif x:
        out["usd"] = x["v"]
        out["rast"], out["pad"], out["nije"], out["izvor_strana"] = _strane(x, puni)
    # a short window that was denied and is smaller than the day changes nothing: no word about it
    van.update({kljuc(y): "proturjeci" for y in losi + [y for y in porekli if y["v"] > 1.05 * (out["usd"] or 0)]})
    if x:       # only one side was named: the whole day was at least this
        out["samo"] = "rast" if out["rast"] and not out["pad"] and not out["nije"] else "pad" if out["pad"] and not out["rast"] and not out["nije"] else None
    return {**out, "popis": _popis(izjave, puni, out, van), "izostavljeno": van}


def _popis(izjave, puni, d, van):
    """The statements the page shows: what the figure and its sides are taken from, one of every other account (of 24 hours, else its largest; those that say
    nearly the same first, the page lists only a few), what was left out."""
    x = d["izvor"]
    if not x:
        return sorted(izjave, key=lambda x: (-x["v"], x["ts"]))
    prvi = [x] + [y for y in [d["izvor_strana"]] if y and y is not x]
    ostali = _uz(x, [y for y in puni if kljuc(y) not in van], "racun")
    ima = {y["racun"].lower() for y in prvi + ostali}
    ostali = [y for y in ostali if y["racun"].lower() not in {z["racun"].lower() for z in prvi}]
    ostali += _uz(x, [y for y in izjave if y["racun"].lower() not in ima and kljuc(y) not in van], "racun", lambda _x, y: -y["v"])

    def potvrduje(y):
        return y["glas"] != x["glas"] and slazu_se(x, y)
    if d["cvrst"] and not d["barem"] and not any(map(potvrduje, prvi + ostali)):      # who stands behind the figure is always among them
        ostali += [y for y in izjave if kljuc(y) not in van and potvrduje(y)][:1]
    ostali.sort(key=lambda y: (not potvrduje(y), -y["v"], y["ts"]))
    out = prvi + ostali + sorted((y for y in izjave if kljuc(y) in van), key=lambda y: (-y["v"], y["ts"]))
    return list({kljuc(y): y for y in out}.values())


def dani(cinjenice, now, n=DANA, citano=None):
    """[{"dan", "usd", ..., "objave", "traje", "citan"}] from the oldest day to today. citano: [(from, to)] the times whose posts were read (None: all)."""
    danas = dt.datetime.fromtimestamp(now, ZG).date()
    popis = [(danas - dt.timedelta(days=i)).isoformat() for i in range(n - 1, -1, -1)]
    od_ts = _granice(popis[0])[0] - 2 * D                    # the shown days and the one before them: what is "usual" is read from this month, not from last year
    sve = _izjave([r for r in cinjenice if r["vrsta"] == "iznos" and r["coin"] == "sve" and od_ts <= r["ts"] <= now])
    po = {}
    for x in sve:
        po.setdefault(x["dan"], []).append(x)
    pune = [x["v"] for x in sve if x["prozor"] == 24]
    obicno = median(pune) if len(pune) >= OBICAN_MIN else None
    out = []
    for i, d in enumerate(popis):
        iz, (od, do) = po.get(d, []), _granice(d)
        susjedi = [(dt.date.fromisoformat(d) + dt.timedelta(days=k)).isoformat() for k in (-1, 1)]
        x = jedan_dan(iz, _neobicne(iz + [y for s in susjedi for y in po.get(s, [])], obicno))
        # what is written of a day comes from its noon to the next one, most of it at night: it was read when somebody read over both its noon and its midnight
        out.append({"dan": d, **x, "objave": sorted(iz, key=lambda x: (-x["ts"], x["id"])), "traje": i == n - 1,
                    "citan": bool(iz) or citano is None or any(a <= (od + do) / 2 and do <= b for a, b in citano)})
    return out


def pregled(dd):
    """What stands out: {"naj": the day with the largest figure, "zadnji": the newest one, "obican": the usual day in USD or None}. When all that is known of
    the newest day is a few of its hours, the larger figure of the day before is the news: "200 million in an hour" says less than the 24 hours to this morning."""
    ima = [d for d in dd if d["usd"]]
    if not ima:
        return {"naj": None, "zadnji": None, "obican": None}
    zadnji, prije = ima[-1], ima[-2] if len(ima) > 1 else None
    if zadnji["barem"] and prije and prije["usd"] >= zadnji["usd"] and zadnji["izvor"]["ts"] - prije["izvor"]["ts"] <= D:
        zadnji = prije
    drugi = [d["usd"] for d in ima if d is not zadnji and not d["barem"] and not d["samo"]]       # "at least" is no figure of a whole day
    return {"naj": max(ima, key=lambda d: d["usd"]), "zadnji": zadnji, "obican": median(drugi) if len(drugi) >= OBICAN_MIN else None}


# ---------- levels ------------------------------------------------------------------------------------------------------

def poznata(cijene, ts, najstarija=CIJENA_UZ):
    """The newest hourly close at or before ts, as (ts, price); None when there is none or it is too old. cijene: [(ts, price)] in order."""
    i = bisect.bisect_right(cijene, (ts, float("inf"))) - 1
    return cijene[i] if i >= 0 and ts - cijene[i][0] <= najstarija else None


def prag(r, strana):
    """The end of the band the price meets first."""
    return r["od"] if strana == "pad" else r["do"]


def smjesti(r, cijene):
    """(side, price at the post) of one level, None when the post and the price of that minute do not fit: a bet on a rise fails below the price, a bet on
    a fall above it."""
    p = poznata(cijene, r["ts"])
    if not p:
        return None
    s = r["strana"] or ("pad" if r["od"] > 1.002 * p[1] else "rast" if r["do"] < .998 * p[1] else None)
    if s is None or (prag(r, s) <= p[1] if s == "pad" else prag(r, s) >= p[1]):
        return None
    return s, p[1]


def dosegnuta(cijene, od_ts, granica, strana, do_ts=None):
    """When an hourly close after od_ts first reached the level, or None."""
    i = bisect.bisect_right(cijene, (od_ts, float("inf")))
    while i < len(cijene) and (do_ts is None or cijene[i][0] <= do_ts):
        if cijene[i][1] >= granica if strana == "pad" else cijene[i][1] <= granica:
            return cijene[i][0]
        i += 1
    return None


def _spoji(redci):
    """Levels of one side within SPOJI of each other become one mark. redci: with "prag"."""
    out = []
    for r in sorted(redci, key=lambda r: r["prag"]):
        if out and r["prag"] <= out[-1][0]["prag"] * (1 + SPOJI):
            out[-1].append(r)
        else:
            out.append([r])
    znakovi = []
    for g in out:
        racuni = sorted({r["racun"] for r in g}, key=str.lower)
        burze, objave = {r["burza"] for r in g}, sorted(g, key=lambda r: (-r["ts"], r["id"]))
        znakovi.append({"od": min(r["od"] for r in g), "do": max(r["do"] for r in g), "cijena": median(r["prag"] for r in g), "strana": g[0]["strana"],
                        "racuna": len({glas(r) for r in g}), "racuni": racuni, "burza": burze.pop() if len(burze) == 1 else None, "objave": objave})
    return znakovi


def _karta(r):
    """What a level belongs to: the map of one voice, of one side, of one exchange or of all."""
    return glas(r), r["strana"], r["burza"]


def _novije(redci):
    """{map: when it was last drawn}: a map drawn again replaces the one before; posts within ISTOVREMENO are one drawing."""
    zadnja = {}
    for r in redci:
        zadnja[_karta(r)] = max(zadnja.get(_karta(r), 0), r["ts"])
    return zadnja


def ljestvica(cinjenice, cijene, now, coin="BTC"):
    """{"coin", "cijena", "cijena_ts", "stara", "znakovi": marks from the highest, "daleko": marks beyond DALEKO, "dosegnuti": the last two reached that
    nobody has named again since, "racuna": the voices behind the marks}."""
    zadnja = cijene[-1] if cijene else None
    out = {"coin": coin, "cijena": zadnja[1] if zadnja else None, "cijena_ts": zadnja[0] if zadnja else None, "stara": not zadnja or now - zadnja[0] > CIJENA_STARA,
           "znakovi": [], "daleko": [], "dosegnuti": [], "racuna": 0}
    if out["stara"]:
        return out
    cekaju, stigli, sve = [], {}, []
    for r in cinjenice:
        if r["vrsta"] != "razina" or r["coin"] != coin or not now - RAZINA_DANA * D <= r["ts"] <= now:
            continue
        m = smjesti(r, cijene)
        if not m:
            continue
        x = {**r, "strana": m[0], "prag": prag(r, m[0])}
        sve.append(x)
        kada = dosegnuta(cijene, r["ts"], x["prag"], x["strana"])
        if kada is None:
            cekaju.append(x)
        else:
            stigli.setdefault((kada, x["strana"]), []).append(x)
    zadnja_karta = _novije(sve)
    cekaju = [x for x in cekaju if x["ts"] >= zadnja_karta[_karta(x)] - ISTOVREMENO]
    znakovi = [z for s in ("pad", "rast") for z in _spoji([x for x in cekaju if x["strana"] == s])]
    znakovi.sort(key=lambda z: -z["cijena"])
    blizina = [z for z in znakovi if abs(z["cijena"] / zadnja[1] - 1) <= DALEKO]
    dos = [{**z, "kada": kada} for (kada, _s), rr in stigli.items() for z in _spoji(rr)]
    ceka = [(z["od"] / (1 + SPOJI), z["do"] * (1 + SPOJI)) for z in znakovi]                                  # named again since, on either side: it waits, it is not "reached"
    dos = [z for z in dos if not any(z["do"] >= a and z["od"] <= b for a, b in ceka)]
    out.update(znakovi=blizina, daleko=[z for z in znakovi if z not in blizina], dosegnuti=sorted(dos, key=lambda z: (-z["kada"], -z["racuna"]))[:2],
               racuna=len({glas(r) for z in blizina for r in z["objave"]}))
    return out
