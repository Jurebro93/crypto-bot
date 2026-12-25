"""The paid trial of the two X tools (design 3.9), before the switch in kol/xizvor.json may be turned on.

    python3 -m kol.xproba                                    prints the plan and the most it can cost, asks nothing
    python3 -m kol.xproba --vlasnik-dopustio-1-usd           runs it (on the server; needs the owner's yes)
        [--samo apidojo|xquik]

Hard cap: 1 $ over ALL runs of this command together. The most a run can cost is written to DATA_DIR/x_proba.json before
the run goes out (a killed run stays counted in full), the tool gets it as the run's own limit, and the X budget
(usage/xbudzet) holds as well. No post is stored in our databases and no switch is changed: the result is the printed
table. Nothing is run at a start, by a loop or by a test.
"""
import json
import os
import re
import sys
import time

from kol import xizvor
from kol.collect import tweet_ts
from kol.xizvor import Upit

STROP_USD = 1.0
DOPUSTENJE = "--vlasnik-dopustio-1-usd"
IZVOR = "x_proba"
ALATI = ("apidojo", "xquik")
STATE = None   # tests set a path
H = 3600
# (test, the most posts it asks for): 1 since_time, 2 long queries, 3+4 a full run / 24 h on both, 5 words,
# 7 by id, 9 the upper time limit (the trial of 25.12. did not cover it for apidojo)
PLAN = {"1a": 100, "1b": 20, "2a": 100, "2b": 100, "3": 200, "5a": 20, "5b": 20, "7": 25, "9": 60}


class Strop(Exception):
    """The trial's own 1 $ is used up."""


def _path():
    return STATE or os.path.join(os.environ.get("DATA_DIR") or os.path.dirname(xizvor.CONFIG), "x_proba.json")


def _stanje():
    """The amounts booked so far. An unreadable file counts as a used-up trial, never as an empty one."""
    p = _path()
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            return [float(x) for x in json.load(f)]
    except (OSError, ValueError, TypeError):
        return [STROP_USD]


def _spremi(xs):
    p = _path()
    with open(p + ".tmp", "w", encoding="utf-8") as f:   # an error here ends the trial: no run without the record
        json.dump(xs, f)
    os.replace(p + ".tmp", p)


def pokreni(ime, ulaz, n, upita=1):
    """One run under the trial's cap: (rows, info)."""
    from usage import xbudzet
    najvise = xizvor.max_usd(n, ime, upita)
    xs = _stanje()
    if sum(xs) + najvise > STROP_USD + 1e-9:
        raise Strop(f"proba je na stropu: potrošeno najviše {sum(xs):.3f} $, idući pokret može stajati {najvise:.3f} $")
    xbudzet.need(xbudzet.APIFY_X[IZVOR], najvise)
    _spremi(xs + [najvise])
    redci, info = xizvor.dohvat(ime, ulaz, IZVOR, najvise)
    # the booked cost replaces the reserve only when the run ended; the platform part is still to come, so it stays
    if info.get("status") == "SUCCEEDED":
        plat = float(xizvor._izv(ime).get("platforma_usd") or 0)
        _spremi(xs + [min(najvise, float(info.get("usd") or 0) + plat)])
    return redci, info


def najvise_ukupno():
    return {ime: round(sum(xizvor.max_usd(n, ime, 5) for t, n in PLAN.items() if t != "7" or ime == "xquik"), 3)
            for ime in ALATI}


def _racuni(n=20):
    """Accounts to ask about: those we read in depth."""
    from kol import store
    con = store.ro()
    if con is None:
        return []
    try:
        hs = [h for (h,) in con.execute(
            "SELECT handle FROM calls WHERE kind = 'call' AND source = 'kol_timeline' GROUP BY handle "
            "ORDER BY COUNT(*) DESC LIMIT ?", (4 * n,))]
        return [h for h in hs if re.fullmatch(r"\w{1,15}", h or "")][:n]
    finally:
        con.close()


def _uzorak():
    """(a token address posted lately, up to 3 ids of posts we know were deleted)."""
    from kol import store
    con = store.ro()
    if con is None:
        return None, []
    try:
        t = con.execute("SELECT token FROM calls WHERE kind = 'call' AND match = 'ca' GROUP BY token "
                        "ORDER BY MAX(ts) DESC LIMIT 1").fetchone()
        try:
            d = [i for (i,) in con.execute("SELECT tweet_id FROM calls WHERE deleted_ts IS NOT NULL AND tweet_id GLOB "
                                           "'[0-9]*' ORDER BY deleted_ts DESC LIMIT 3")]
        except Exception:  # noqa: BLE001 - an old database without the column
            d = []
        return (t[0] if t else None), d
    finally:
        con.close()


def _pitaj(ime, ups, n):
    redci, info = pokreni(ime, xizvor._ulaz(ime, [xizvor._s_vremenom(u, ime) for u in ups], n), n, len(ups))
    r, kvar = xizvor.slozi(ime, redci, ups, n, info.get("status") == "SUCCEEDED")
    return r, kvar, info, redci


def proba(ime, racuni, token, obrisane, now, log=print):
    """The tests of one tool; ({test: (passed or None, text)}, the posts of test 3)."""
    out, sve, runs = {}, [], []

    najvise_zn = int(xizvor._izv(ime).get("upit_znakova") or 300)
    upita = int(xizvor._izv(ime).get("upita_po_pokretu") or xizvor.config().get("upita_po_pokretu") or 5)
    kraj = now if ime == "xquik" else None   # only test 9 asks apidojo for an upper limit: the others must not depend on it

    def upit(hs, since, until=None, dodatak=""):
        return Upit("(" + " OR ".join(f"from:{h}" for h in hs) + ")" + dodatak, int(since), until and int(until), tuple(hs))

    def test(naziv, fn):
        try:
            out[naziv] = fn()
        except Strop:
            raise
        except Exception as e:  # noqa: BLE001 - one failed test does not end the trial
            out[naziv] = (False, f"nije uspio: {type(e).__name__} {getattr(e, 'code', '') or ''}")
        log(f"{ime} {naziv}: {'prolaz' if out[naziv][0] else 'nejasno' if out[naziv][0] is None else 'PAD'}: {out[naziv][1]}")

    def pitaj(ups, n):
        r, kvar, info, redci = _pitaj(ime, ups, n)
        runs.append(info)
        sve.extend(r.objave)
        return r, kvar, redci
    a = racuni[:10]
    prvi = {}

    def t1():
        r, kvar, _x = pitaj([upit(a, now - 6 * H, kraj)], PLAN["1a"])
        prvi["r"] = r
        r2, _k, redci = pitaj([upit(a, time.time() - 120)], PLAN["1b"])
        n2 = sum(1 for t in redci if isinstance(t, dict) and not xizvor._nije_objava(t))
        return (kvar != "vrijeme" and n2 <= 2 if r.objave else None,
                f"6 h: {len(r.objave)} objava; zadnje 2 min: {n2} redaka (smije najviše 2)")

    def t2():
        r, _k, _x = pitaj([upit(a[:5], now - 6 * H, kraj), upit(a[5:], now - 6 * H, kraj)], PLAN["2a"])
        dva, jedan = {p["id"] for p in r.objave}, {p["id"] for p in prvi["r"].objave}
        dug = list(racuni)
        while len(dug) > 1 and len(xizvor._s_vremenom(upit(dug, now, now), ime)) > najvise_zn:
            dug.pop()
        n = len(xizvor._s_vremenom(upit(dug, now, kraj), ime))
        r3, _k3, _x3 = pitaj([upit(dug, now - 6 * H, kraj)], PLAN["2b"])
        nema = {p["id"] for p in r.objave if p["author"]["userName"].lower() in {h.lower() for h in dug}}
        isto = len(dva & jedan) >= 0.95 * max(1, len(dva | jedan)) and not (r.odbaceno or r3.odbaceno)
        return ((isto if dva else None), f"jedan upit {len(jedan)}, dva manja {len(dva)}, zajedničkih {len(dva & jedan)}; "
                f"upit od {n} znakova: našao {len(nema & {p['id'] for p in r3.objave})} od {len(nema)} poznatih")

    def t3():
        dio = racuni[:10 * upita]
        ups = [upit(dio[k::upita], now - 24 * H, kraj) for k in range(upita) if dio[k::upita]]
        r, kvar, _x = pitaj(ups, PLAN["3"])
        prvi["24h"] = r
        n = [len(p["objave"]) for p in r.po_upitu]
        return (kvar is None and all(n), f"objava po upitu {n}, odbačeno {r.odbaceno}, odrezano: {'da' if r.odrezano else 'ne'}")

    def t5():
        r, _k, _x = pitaj([Upit(token or "bitcoin", now - 7 * 24 * H, kraj, ())], PLAN["5a"])
        krivo = sum(1 for p in r.objave if (token or "bitcoin").lower() not in p["text"].lower())
        r2, _k2, _x2 = pitaj([Upit("bitcoin min_faves:25 -filter:replies", now - 24 * H, kraj, ())], PLAN["5b"])
        krivo2 = sum(1 for p in r2.objave if p["isReply"] or int(p.get("likeCount") or 0) < 25)
        return (not krivo2 and bool(r2.objave), f"adresa: {len(r.objave)} pogodaka, {krivo} bez adrese u tekstu; "
                f"uvjeti: {len(r2.objave)} pogodaka, {krivo2} krivih")

    def t7():
        zive = [p["id"] for p in sve][:20]
        ids = zive + obrisane
        redci, info = pokreni(ime, {"tweetIds": ids, "maxItems": len(ids)}, len(ids), 0)
        runs.append(info)
        r, _k = xizvor.slozi(ime, redci, [Upit("", 0, None, ())], len(ids) + 1)
        ima = {p["id"] for p in r.objave}
        return (len(ima & set(zive)) == len(zive) and not ima & set(obrisane) if zive and obrisane else None,
                f"živih nađeno {len(ima & set(zive))}/{len(zive)}, obrisanih {len(ima & set(obrisane))}/{len(obrisane)}")

    def t9():
        r, _k, _x = pitaj([upit(a, now - 6 * H, now - 3 * H)], PLAN["9"])
        ocekivano = {p["id"] for p in prvi["r"].objave if tweet_ts(p["createdAt"]) < now - 3 * H}
        ima = {p["id"] for p in r.objave}
        return (None if not ocekivano else not r.kasnije and len(ima & ocekivano) >= 0.95 * len(ocekivano),
                f"prije granice nađeno {len(ima & ocekivano)} od {len(ocekivano)}, poslije granice {len(r.kasnije)}")
    test("1 samo novo", t1)
    test("2 više računa u upitu", t2)
    test("3 pun pokret", t3)
    test("5 adresa i uvjeti", t5)
    test("9 gornja granica vremena", t9)
    out["6 polja"] = (None, f"citata {sum(1 for p in sve if p['quoted_tweet'])}, odgovora {sum(p['isReply'] for p in sve)}, "
                      f"retweetova {sum(p['isRetweet'] for p in sve)}, dužih od 280 znakova "
                      f"{sum(len(p['text']) > 280 for p in sve)}, bez pratitelja "
                      f"{sum(p['author']['followers'] is None for p in sve)} od {len(sve)}")
    log(f"{ime} 6 polja: {out['6 polja'][1]}")
    if ime == "xquik":
        test("7 po broju objave", t7)
    return out, {p["id"] for p in prvi["24h"].objave} if prvi.get("24h") else set(), runs


def troskovi(runs, log=print):
    """Test 8: the platform's own amount of every run next to ours (free requests)."""
    from hype import apify
    nase = njihovo = 0.0
    for i in runs:
        if i.get("id"):
            nase += float(i.get("usd") or 0)
            njihovo += float(apify._api(f"/actor-runs/{i['id']}")["data"].get("usageTotalUsd") or 0)
    log(f"8 trošak: u našoj knjizi {nase:.4f} $, kod platforme {njihovo:.4f} $ (iznos platforme može kasniti)")
    return nase, njihovo


def main(argv=None, log=print):
    a = list(sys.argv[1:] if argv is None else argv)
    alati = [x for x in ALATI if "--samo" not in a or x in a]
    m = najvise_ukupno()
    log(f"proba čitanja X-a: tvrdi strop {STROP_USD:.2f} $ za sve pokrete zajedno; najviše po alatu: "
        + ", ".join(f"{k} {m[k]:.2f} $" for k in alati) + f"; dosad zauzeto {sum(_stanje()):.3f} $")
    if DOPUSTENJE not in a:
        log(f"ništa nije pokrenuto. Uz vlasnikov pristanak: python3 -m kol.xproba {DOPUSTENJE}")
        return 2
    from hype import apify
    if not apify.enabled():
        log("nema ključa, ništa nije pokrenuto")
        return 1
    racuni = _racuni()
    if len(racuni) < 10:
        log("premalo poznatih računa u bazi, ništa nije pokrenuto")
        return 1
    token, obrisane = _uzorak()
    cfg = apify.config()
    cfg["daily_usd"][IZVOR] = STROP_USD   # only in this process, like run_kol.py backfill
    cfg.setdefault("run_options", {})[IZVOR] = {"timeout": 170}
    staro, now = apify.config, int(time.time()) - 60
    apify.config = lambda: cfg
    dan, runs = {}, []
    try:
        for ime in alati:
            try:
                _o, dan[ime], rr = proba(ime, racuni, token, obrisane, now, log)
                runs += rr
            except Strop as e:
                log(str(e))
                break
        if len(dan) == 2:
            sve = set().union(*dan.values())
            log("4 ista 24 h na oba alata: " + ", ".join(
                f"{k} {len(v)}/{len(sve)} ({100 * len(v) / max(1, len(sve)):.0f} %, treba 95 %)" for k, v in dan.items()))
        if runs:
            troskovi(runs, log)
    finally:
        apify.config = staro
    log(f"proba gotova, zauzeto najviše {sum(_stanje()):.3f} $ od {STROP_USD:.2f} $")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
