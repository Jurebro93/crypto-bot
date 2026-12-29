"""The daily reading of what accounts on X wrote about liquidations (run_sched.py looks every two hours; the job decides itself).

    python3 likvidacije/posao.py prolaz [--ponovo]   one pass when it is due (--ponovo: now, whatever the clock says)
    python3 likvidacije/posao.py stanje              what the pages would show
    python3 likvidacije/posao.py nanovo              after a change of citaj.py: the stored posts are read again, nothing is asked or paid

Every look checks the two prices first (osvjezi_cijene): the pages read the hours the app buys anyway (podaci.kupljene), so it asks nobody; only when those stand still, two
calls of the app's CoinGecko plan.
Due: once a Zagreb day from `sat` on, never 01-06; once more the same day only when Bitcoin moved by drugi_prolaz_pomak in 24 hours. A failed pass is tried again
later, at most pokusaja_dnevno times a day.
A pass: three searches over the fixed list of accounts (racuni.json), the newest posts first, at most objava_po_upitu each, through the app's one way to pay for X
(hype/apify.run: its own daily budget, the X budget's own small amount "likvidacije", booked before the run and corrected after it; kol/xprekid: the shared pause
of a source that does not answer). About 2 cents on a usual day, 7 at most. It asks from preklop_h before the last good pass on, so a late post is not lost; a
post that is stored already is not read again, and a search that brought its posts is not repeated when another one of the same pass failed.
No room in the budget, a source that is paused, an error or an empty answer: nothing is changed, the pages go on with what they have and say from which day it is.
An empty answer is believed only when we hold no post of those accounts from the asked time ourselves: the source answers "nothing" also when it does not work
(kol/xizvor, measured on 25 Dec), and the asked time always reaches back over posts we already have. Such a search is a failed one and is repeated.
The owner's switch for reading X (X_CITAC, kol/xizvor.json) holds here too: while it is off nothing is asked and nothing is written down.
"""
import argparse
import datetime as dt
import os
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from likvidacije import citaj, podaci as P, slozi  # noqa: E402

H, D = 3600, 86400
IZVOR, ALAT = "likvidacije", "apidojo"      # the name in the budgets; the tool, as kol/xizvor names it
ROK_S = 170                                  # a run that hangs is stopped; what it had by then is kept and paid once
CIJENA = 0.0004                              # USD a post (hype/apify.json unit_usd)


# ---------- is it time --------------------------------------------------------------------------------------------------

def osvjezi_cijene(now, cfg, log=print):
    """When the newest price of Bitcoin or Ether is older than cijena_h: bring the hourly closes (makroinf.db, px) up to now with two calls of the app's CoinGecko plan.
    makroinf/prices.py reads them about once a day, which is enough for its own work but not for a price beside the ladder and for "reached". Mostly nothing is asked: the
    prices the app has bought (podaci.kupljene) are among those the pages read."""
    from event_calendar import http
    from makroinf import store
    # the hour before this one is still the last reading when this one's minute has not come yet; its stamp is then up to two hours old, the price itself is not
    kup = P.kupljene(now - 2 * H + 1)
    if len(kup) == len(P.COINI) and all(kup.values()):
        return
    staro = {c: (now - p[-1][0]) / D if p else 90 for c, p in P.cijene(now).items()}
    if max(staro.values()) * 24 < cfg["cijena_h"]:
        return
    try:
        with http.cg_job_as(IZVOR):
            tocke = {a: (http.cg_get_json(f"https://api.coingecko.com/api/v3/coins/{a}/market_chart", {"vs_currency": "usd", "days": min(90, max(2, int(staro[c]) + 2))},
                                          ttl=600, timeout=30, retries=1) or {}).get("prices") or [] for c, a in P.COINI.items()}
        con = store.connect()
        try:
            with con:
                con.executemany("INSERT OR REPLACE INTO px VALUES (?,?,?,?)", [(a, "h", int(t / 1000), float(p)) for a, tt in tocke.items() for t, p in tt if p])
        finally:
            con.close()
        log(f"likvidacije: cijene {', '.join(f'{a} {len(tt)}' for a, tt in tocke.items())}")
    except Exception as e:  # noqa: BLE001 - the page then says from which hour the price is
        log(f"likvidacije: cijene nisu osvježene ({type(e).__name__}: {e})"[:160])


def pomak(now, cij=None):
    """How much Bitcoin moved in 24 hours by the stored hourly closes (a share, without a sign); None when they are older than three hours."""
    p = (P.cijene(now) if cij is None else cij).get("BTC") or []
    if not p or now - p[-1][0] > 3 * H:
        return None
    prije = slozi.poznata(p, p[-1][0] - D, 3 * H)
    return abs(p[-1][1] / prije[1] - 1) if prije else None


def treba(con, now, cfg, pom=None):
    """Why a pass is due now ("dnevni", "drugi"), or None. pom: a function that gives the 24-hour move (tests)."""
    sada = dt.datetime.fromtimestamp(now, slozi.ZG)
    if sada.hour < max(6, cfg["sat"]):
        return None
    red = con.execute("SELECT ts, ok FROM prolazi WHERE dan = ? ORDER BY ts", (sada.date().isoformat(),)).fetchall()
    dobri = [ts for ts, ok in red if ok]
    if not dobri:
        return "dnevni" if len(red) < cfg["pokusaja_dnevno"] and (not red or now - red[-1][0] >= cfg["razmak_pokusaja_h"] * H) else None
    if len(dobri) == 1 and now - dobri[0] >= cfg["drugi_prolaz_nakon_h"] * H and len(red) < cfg["pokusaja_dnevno"] + 1 and now - red[-1][0] >= cfg["razmak_pokusaja_h"] * H:
        x = (pom or pomak)(now)
        return "drugi" if x is not None and x >= cfg["drugi_prolaz_pomak"] else None
    return None


# ---------- whom to ask -------------------------------------------------------------------------------------------------

def za_pitati(con, now, cfg, od_pokusaja=None):
    """The accounts of this pass: one without a usable post for miruje_dana is asked once in tjedan_dana. od_pokusaja: the first try of a pass that is
    repeated; an account that has answered since is not asked again."""
    zadnja, stanje = {}, {r.lower(): (prvi, pitan) for r, prvi, pitan in con.execute("SELECT racun, prvi, pitan FROM racuni")}
    for r in P.cinjenice(path=con_path(con)):
        zadnja[r["racun"].lower()] = max(r["ts"], zadnja.get(r["racun"].lower(), 0))
    popis_od = dt.datetime.fromisoformat(cfg["popis_od"]).replace(tzinfo=dt.timezone.utc).timestamp()
    out = []
    for h in cfg["racuni"]:
        prvi, pitan = stanje.get(h.lower(), (None, None))
        od = max(zadnja.get(h.lower(), 0), prvi or popis_od)
        if od_pokusaja and (pitan or 0) >= od_pokusaja:
            continue
        if now - od < cfg["miruje_dana"] * D or now - (pitan or 0) >= cfg["tjedan_dana"] * D - 12 * H:
            out.append(h)
    return out


def con_path(con):
    return next((r[2] for r in con.execute("PRAGMA database_list") if r[1] == "main"), None) or None


def upiti(racuni, cfg, od):
    """[(search, its accounts)] of a pass, with the time from which on posts are wanted."""
    from kol import xizvor
    rijeci = "(" + " OR ".join(cfg["rijeci"]) + ")"
    return [(f"{t} {xizvor.vrijeme(ALAT, od)}", r) for t, r in xizvor.upiti(racuni, rijeci, cfg["upit_znakova"], cfg["racuna_po_upitu"])]


# ---------- one paid search -----------------------------------------------------------------------------------------------

def pretrazi(upit, n):
    """(raw rows, USD) of one search. Raises when there is no money, no key, the source is paused or does not answer."""
    from hype import apify
    from kol import collect, xizvor
    if not apify.enabled():
        raise RuntimeError("nema ključa")
    info = {}
    redci = xizvor._kroz_prekidac(ALAT, IZVOR, lambda: apify.run(IZVOR, collect.X_ACTOR, {"searchTerms": [upit], "sort": "Latest", "maxItems": n},
                                                               max_usd=round((n + 1) * CIJENA, 6), unit=CIJENA, cache=False, info=info, rok=ROK_S))
    return redci, float(info.get("usd") or 0)


def objave(redci, racuni, od, now):
    """[{"id", "racun", "ts", "odgovor", "tekst"}] of the raw rows: whole posts of the accounts of the list, in the asked time. No reposts."""
    from kol import collect, xizvor
    popis, out = {h.lower(): h for h in racuni}, {}
    for t in redci if isinstance(redci, list) else []:
        p = xizvor.PRIJEVOD[ALAT](t) if isinstance(t, dict) and not xizvor._nije_objava(t) else None
        if not p or p["isRetweet"] or p["author"]["userName"].lower() not in popis:
            continue
        ts = collect.tweet_ts(p["createdAt"])
        if od - H <= ts <= now + H:
            out[p["id"]] = {"id": p["id"], "racun": popis[p["author"]["userName"].lower()], "ts": ts, "odgovor": int(p["isReply"]), "tekst": p["text"]}
    return list(out.values())


def upisi(con, o):
    """The facts of one post into the database; their number."""
    f = citaj.citaj(o["tekst"])
    redci = [("iznos", x["usd"], x["strana"], x["prozor"], x["coin"], None, None, None) for x in f["iznosi"]]
    redci += [("razina", None, x["strana"] or "", None, x["coin"], x["od"], x["do"], x["burza"]) for x in f["razine"]]
    return sum(con.execute("INSERT OR IGNORE INTO cinjenice VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (o["id"], o["racun"], o["ts"], v, usd, st, w or 0, coin, a or 0, b, burza, o["odgovor"])).rowcount
               for v, usd, st, w, coin, a, b, burza in redci)


def spremi(con, popis, now):
    """(new posts, facts in them). A post that is stored already changes nothing."""
    novih = cinj = 0
    for o in popis:
        if con.execute("INSERT OR IGNORE INTO objave VALUES (?,?,?,?,?,?)", (o["id"], o["racun"], o["ts"], o["odgovor"], o["tekst"], int(now))).rowcount:
            novih, cinj = novih + 1, cinj + upisi(con, o)
    return novih, cinj


def poznate(con, racuni, od):
    """The posts of these accounts from the asked time that we hold already: an honest answer brings some of them back."""
    imena = {h.lower() for h in racuni}
    return ({i for i, r in con.execute("SELECT id, racun FROM objave WHERE ts >= ?", (int(od),)) if r.lower() in imena}
            | {r["id"] for r in P.pocetak() if r["ts"] >= od and r["racun"].lower() in imena})


def nanovo(path=None, log=print):
    """Read every stored post again with today's rules, all or nothing. pocetak.json, which has no texts, stays as it is."""
    con = P.spoji(path)
    try:
        with con:
            popis = [dict(zip(("id", "racun", "ts", "odgovor", "tekst"), r)) for r in con.execute("SELECT id, racun, ts, odgovor, tekst FROM objave")]
            con.executemany("DELETE FROM cinjenice WHERE id = ?", [(o["id"],) for o in popis])
            cinj = sum(upisi(con, o) for o in popis)
        log(f"likvidacije: ponovo pročitano {len(popis)} objava, činjenica {cinj}")
    finally:
        con.close()


# ---------- the pass ------------------------------------------------------------------------------------------------------

def prolaz(now=None, path=None, ponovo=False, log=print, trazi=pretrazi, pom=None, cijene=None):
    """One pass when it is due. False only when it was due and brought nothing. cijene: what freshens the prices first (main; not the tests)."""
    now, cfg = now or time.time(), P.postavke()
    if cijene:
        cijene(now, cfg, log)
    if trazi is pretrazi:
        from hype import apify
        from kol import xizvor
        if not xizvor.ukljuceno():
            log("likvidacije: čitanje X-a je isključeno (X_CITAC), ne pitamo ništa")
            return True
        if apify.enabled():
            apify.doknjizi([IZVOR])         # what the runs of the pass before really cost
    con = P.spoji(path)
    try:
        zasto = "ručni" if ponovo else treba(con, now, cfg, pom)
        if not zasto:
            return True
        r = con.execute("SELECT MAX(ts) FROM prolazi WHERE ok = 1").fetchone()[0]
        prije = r or max((x["ts"] for x in P.pocetak()), default=now - D)
        od = max(prije - cfg["preklop_h"] * H, now - cfg["najvise_unatrag_h"] * H)
        danas = con.execute("SELECT ts, objava FROM prolazi WHERE dan = ? ORDER BY ts", (slozi.dan(now),)).fetchall() if zasto == "dnevni" else []
        racuni = za_pitati(con, now, cfg, danas[0][0] if danas else None)
        sve, usd, greske, pitani, procitano_od = [], 0.0, [], [], od
        for u, njihovi in upiti(racuni, cfg, od):
            try:
                redci, x = trazi(u, cfg["objava_po_upitu"])
                usd += x
                nove = objave(redci, cfg["racuni"], od, now)
                if not nove and poznate(con, njihovi, od):
                    raise RuntimeError(f"prazan odgovor za {njihovi[0]} i ostale, a imamo njihove objave iz tog vremena")
                sve += nove
                pitani += njihovi
                if len(redci) >= cfg["objava_po_upitu"] and nove:      # cut off at the newest ones: what is older than them nobody has read
                    procitano_od = max(procitano_od, min(o["ts"] for o in nove))
            except Exception as e:  # noqa: BLE001 - no money, a pause, an error: what is stored stays as it is
                greske.append(f"{type(e).__name__}: {e}"[:110])
                if len(greske) == 1 and type(e).__name__ in ("BudgetExceeded", "Cap", "Stoji"):
                    break
        radi = bool(sve) or any(n for _t, n in danas)      # searches without one post are no silence but a source that does not understand us
        ok = radi and not greske
        with con:
            novih, cinj = spremi(con, sve, now)
            greska = "; ".join(greske)[:200] or (None if radi else "prazno")
            con.execute("INSERT OR REPLACE INTO prolazi VALUES (?,?,?,?,?,?,?,?)",
                        (int(now), slozi.dan(now), int(ok), len(sve), novih, round(usd, 5), greska, int(procitano_od)))
            if radi:
                con.executemany("INSERT INTO racuni VALUES (?,?,?) ON CONFLICT (racun) DO UPDATE SET pitan = excluded.pitan", [(h, int(now), int(now)) for h in pitani])
        if sve and trazi is pretrazi:
            from kol import xprekid
            xprekid.radi(ALAT)
        log(f"likvidacije ({zasto}): {len(racuni)} računa, {len(sve)} objava, novih {novih}, činjenica {cinj}, {usd:.3f} $"
            + (f"; nije potpuno: {greske[0]}" if greske else "" if radi else "; prazan odgovor"))
        return ok or bool(sve)
    finally:
        con.close()


def stanje(now=None, log=print):
    now = now or time.time()
    v = P.ucitaj(now)
    if not v:
        log("likvidacije: nema podataka")
        return
    for d in v["dani"]:
        if d["usd"] is None:
            log(f"{d['dan']} " + ("nije potvrđeno" if d["popis"] else "nema objave" if d["citan"] else "nije čitano"))
            continue
        m = {k: d[k] / 1e6 for k in ("usd", "rast", "pad", "nije")}
        oznake = ", ".join(x for x, y in (("čvrst", d["cvrst"]), ("jedan račun", d["jedan"]), ("ne slažu se", d["ne_slazu"]), ("barem", d["barem"])) if y)
        log(f"{d['dan']} {m['usd']:8.0f} mil. $  na rast {m['rast']:6.0f}  na pad {m['pad']:6.0f}  strana? {m['nije']:6.0f}  računa {d['racuna']:2}  {oznake}")
    for c, lj in v["ljestvice"].items():
        log(f"{c}: cijena {lj['cijena']} ({'stara' if lj['stara'] else dt.datetime.fromtimestamp(lj['cijena_ts'], slozi.ZG).strftime('%d.%m. %H:%M')})")
        for z in lj["znakovi"] + lj["daleko"]:
            log(f"   {z['od']:>9,.0f} - {z['do']:<9,.0f} {z['strana']:5} {z['racuna']} {', '.join(z['racuni'])} {z['burza'] or ''}")
        for z in lj["dosegnuti"]:
            log(f"   dosegnuto {dt.datetime.fromtimestamp(z['kada'], slozi.ZG):%d.%m. %H:%M}: {z['cijena']:,.0f} ({', '.join(z['racuni'])})")
    x = v["provjera"]
    log(f"provjera: razina zapisano {v['razina']}, slučajeva {x['n']} u {x['tjedana']} tjedana" + (f", dosegnuto {x['pogodak']:.0%}, inače {x['obicno']:.0%}" if x["n"] else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Likvidacije: što računi pišu na X-u.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("prolaz").add_argument("--ponovo", action="store_true")
    sub.add_parser("stanje")
    sub.add_parser("nanovo")
    a = ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    if a.cmd in ("stanje", "nanovo"):
        (stanje if a.cmd == "stanje" else nanovo)()
        return 0
    from ops import heavy
    if not a.ponovo and heavy.night_hours() is not None and heavy.night_now():
        return 0
    return 0 if prolaz(ponovo=a.ponovo, log=lambda s: print(s, flush=True), cijene=osvjezi_cijene) else 1


if __name__ == "__main__":
    raise SystemExit(main())
