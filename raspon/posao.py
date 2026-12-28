"""The range job: one short pass that brings raspon.db up to date from midcap.db. No network, no API, no key.

    python3 raspon/posao.py prolaz     # one pass, one line "raspon: N tokena, M u rasponu sada ..."
    python3 raspon/posao.py status     # the last pass's line and the candle coverage
    python3 raspon/posao.py status --tokeni   # plus one line a token: days of history, candles, status

A pass, per member of the midcap collector (midcap.db tokens member=1), the longest-waiting first:
    1. new 4-hour candles: only the steps that CLOSED since the token's last pass (raspon/svijece.slozi from the
       hourly candles and the 90-s snapshots); the step that is still running is never read
    2. the state machine continues from the stored state (raspon/jezgra.obradi) and the ended / live ranges go to
       the table epizode; the candles it read are stored once (svijece), so a later pass and an audit see the same
    3. the newest snapshot price, the position in the live range, the token's own track record, its coverage
Then the track record over all tokens (kv ucinak) and the coverage summary (kv pokrivenost).

First pass of a token: every stored hourly candle of the last povijest_dana (the collector keeps 55 days), checked
against the snapshot price (the pool-side guard: raspon/svijece.py), plus snapshots for the newest hours. A token
whose hourly candles have not arrived or cannot be checked yet waits up to cekaj_c1h_h hours (status "ceka"), then
starts from the snapshots alone (14 days). Later passes read a few hundred rows a token and only when a 4-hour step
has closed; a step is read once, with whatever the collector has for it at that moment (hours whose hourly candle
has not arrived yet come from the 90-second snapshots, so a spike shorter than that is not seen in them).

Fail-safe: midcap.db unreadable = one line and nothing changes; an error on one token rolls that token back and
the others go on; a pass that runs out of prolaz_max_s leaves the rest for the next pass (they are first then).
The readers (raspon/citaj.py) treat a row older than citanje_max_h as stale, so a job that stops cannot leave a
"in a range now" list standing.

`now` is a parameter everywhere: the same databases and the same `now` give the same rows (tests use fixed candles).

Config keys (raspon/config.json; internal): povijest_dana (60), cekaj_c1h_h (24), svjeze_h (12: a price or a
candle older than this is not "now"), prolaz_max_s (60).
"""
import argparse
import os
import sqlite3
import statistics
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py: ["raspon/posao.py", "prolaz"])
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raspon import jezgra, store, svijece   # noqa: E402

PREFIX = "raspon: "
D = 86400


def _mid(mid_path=None):
    from veliki import midcap
    return midcap.ro(mid_path)


def _clanovi(mcon):
    """[(mint, collector id, symbol)] of the collector's current members, by 24 h volume."""
    try:
        rows = mcon.execute("SELECT mint, id, symbol FROM tokens WHERE member=1 AND id IS NOT NULL "
                            "ORDER BY vol24 DESC, mint").fetchall()
    except sqlite3.Error:
        return []
    try:   # our own pump.fun launches are not candidates anywhere (veliki/midcap.members does the same)
        from pumptokeni import own
        mine = own.mints()
    except Exception:  # noqa: BLE001
        mine = ()
    return [(m, i, s) for m, i, s in rows if m not in (mine or ())]


def _stanje_iz_reda(red):
    if not red or red.get("obradeno_ts") is None:
        return None
    st = {"seg_ts": red["seg_ts"], "obradeno_ts": red["obradeno_ts"], "ep": None}
    if red.get("od_ts") is not None:
        st["ep"] = {"od_ts": red["od_ts"], "lo": red["lo"], "hi": red["hi"], "pol0": red["pol0"],
                    "hodova": red["hodova"] or 0, "faza": red["faza"], "dodir_ts": red["dodir_ts"]}
    return st


def jedan(con, mcon, tok, red, now, p):
    """One token's pass (the caller commits). Returns {"novih", "proglaseno", "gotove": [kako], "status", "strana"}."""
    h, n, rupa = int(p["svijeca_s"]), int(p["prozor"]), int(p["rupa_svijeca"])
    do_b = now // h * h - h                      # the newest step that has closed
    mint, mid, simbol = tok
    tid, prvi_ts = store.tid_of(con, mint, simbol, now)
    st = _stanje_iz_reda(red)
    prvi_put = st is None
    strana = (red or {}).get("strana")
    out = {"novih": 0, "proglaseno": 0, "gotove": []}
    ceka = False
    if prvi_put or st["obradeno_ts"] < do_b:
        od_b = (now - int(p["povijest_dana"]) * D) // h * h if prvi_put else st["obradeno_ts"] + h
        c1h = svijece.satne(mcon, mint, od_b)
        prva_satna = c1h[0][0] if c1h else None
        snap_od = od_b
        if prvi_put and c1h:   # the snapshots are needed for the check and for the hours after the hourly candles
            snap_od = max(od_b, (c1h[-1][0] - int(p["omjer_sati"]) * 3600) // h * h)
        snap = svijece.snimke(mcon, mid, snap_od)
        lose = ()
        ceka_jos = prvi_put and now - prvi_ts < float(p["cekaj_c1h_h"]) * 3600
        if c1h:
            v = svijece.strana(c1h, snap, p)
            lose = v["lose"]
            if v["ok"] is True:
                strana = "ok"
            elif v["ok"] is False:
                strana, c1h = "kriva", []
            elif strana != "ok":                 # cannot be checked now and never passed: not used
                ceka, c1h = ceka_jos, []
            if c1h:   # hours without a snapshot: only as far as they hang together with a price we know is ours
                zadnja = None if prvi_put else store.rep(con, tid, st["obradeno_ts"], st["obradeno_ts"])
                c1h = svijece.bez_skoka([r for r in c1h if r[0] not in lose], p, zadnja[0][4] if zadnja else None)
        elif prvi_put:
            ceka = ceka_jos
        if prvi_put and snap_od > od_b and (not c1h or c1h[0][0] > prva_satna):
            snap = svijece.snimke(mcon, mid, od_b)   # hourly candles were left out: every snapshot there is
        if not ceka:
            nove = svijece.slozi(c1h, snap, od_b, do_b, p, svijece.zadnja_satna(mcon, mint) if c1h else None, lose)
            if nove:
                rep = [] if prvi_put else store.rep(con, tid, nove[0][0] - (n + rupa + 1) * h, st["obradeno_ts"])
                prije = (st or {}).get("ep")
                gotove, st = jezgra.obradi(rep + [r[:5] for r in nove], st, p)
                store.put_svijece(con, tid, nove)
                for e in gotove:
                    store.zatvori(con, tid, e, now)
                if st.get("ep"):
                    store.otvori(con, tid, st["ep"], now)
                out["novih"] = len(nove)
                out["gotove"] = [e["kako"] for e in gotove]
                out["proglaseno"] = len(gotove) + (1 if st.get("ep") else 0) - (1 if prije else 0)
    cij_ts, cij = svijece.cijena_sada(mcon, mid)
    ep = (st or {}).get("ep")
    svjeze_s = float(p["svjeze_h"]) * 3600
    if st is None:
        status = "ceka" if ceka else "malo"
    elif cij_ts is None or now - cij_ts > svjeze_s or do_b - st["obradeno_ts"] > svjeze_s:
        status = "zastarjelo"
    elif ep:
        status = "raspon"
    elif (st["obradeno_ts"] - st["seg_ts"]) // h < n:
        status = "malo"
    else:
        status = "nema"
    if out["novih"] or not red or red.get("svijeca_n") is None:
        u = jezgra.ucinak(store.epizode(con, tid, samo_gotove=True))
        prva, _zadnja, broj = store.pokriveno(con, tid)
    else:   # nothing new was read: the token's record and coverage are the stored ones
        u, prva, broj = red, red.get("prva_ts"), red.get("svijeca_n")
    store.put_stanje(con, {
        "tid": tid, "mint": mint, "simbol": simbol, "izracun_ts": now, "status": status,
        "u_rasponu": 1 if status == "raspon" else 0, "clan": 1,
        "seg_ts": st["seg_ts"] if st else None, "obradeno_ts": st["obradeno_ts"] if st else None,
        "od_ts": ep["od_ts"] if ep else None, "lo": ep["lo"] if ep else None, "hi": ep["hi"] if ep else None,
        "pol0": ep["pol0"] if ep else None, "hodova": ep["hodova"] if ep else None,
        "faza": ep["faza"] if ep else None, "dodir_ts": ep["dodir_ts"] if ep else None,
        "cijena": cij, "cijena_ts": cij_ts,
        "polozaj": jezgra.polozaj(ep["lo"], ep["hi"], cij) if ep and status == "raspon" else None,
        "zavrseno": u["zavrseno"], "dolje": u["dolje"], "gore": u["gore"], "izblijedio": u["izblijedio"],
        "rupa": u["rupa"], "med_zivot_s": u["med_zivot_s"], "prva_ts": prva, "svijeca_n": broj, "strana": strana})
    out["status"], out["strana"] = status, strana
    return out


def ucinak_svih(con, now, p):
    """The track record over every token we have candles for, computed from the table epizode."""
    sve = store.epizode(con)
    u = jezgra.ucinak([e for e in sve if e["do_ts"] is not None])
    r = con.execute("SELECT COUNT(*), MIN(prva_ts), MAX(obradeno_ts) FROM stanje WHERE svijeca_n > 0").fetchone()
    u.update(ts=int(now), proglaseno=len(sve), otvoreno=sum(1 for e in sve if e["do_ts"] is None),
             tokena=r[0] or 0, tokena_s_rasponom=len({e["tid"] for e in sve}), od_ts=r[1],
             do_ts=(r[2] + int(p["svijeca_s"])) if r[2] is not None else None)
    return u


def pokrivenost(con, now, p):
    """Which tokens are covered and how long their candle history is: the summary (kv pokrivenost)."""
    h = int(p["svijeca_s"])
    dana, po_statusu, kriva = [], {}, 0
    for status, prva, zadnja, strana in con.execute("SELECT status, prva_ts, obradeno_ts, strana FROM stanje"):
        po_statusu[status] = po_statusu.get(status, 0) + 1
        kriva += strana == "kriva"
        if prva is not None and zadnja is not None:
            dana.append((zadnja + h - prva) / D)
    dana.sort()
    return {"ts": int(now), "tokena": len(dana), "po_statusu": po_statusu, "kriva_strana": kriva,
            "dana_med": round(statistics.median(dana), 1) if dana else None,
            "dana_min": round(dana[0], 1) if dana else None, "dana_max": round(dana[-1], 1) if dana else None}


def prolaz(now=None, log=print, mid_path=None, path=None, p=None):
    """One pass over the collector's members. Returns the counters; never raises for one token's error."""
    now = int(time.time() if now is None else now)
    p = p or jezgra.parametri()
    try:
        mcon = _mid(mid_path)
    except Exception:  # noqa: BLE001
        mcon = None
    if mcon is None:
        log(PREFIX + "baza sakupljača midcapova nije dostupna, ništa nije mijenjano")
        return {"ok": False}
    t0 = time.monotonic()
    con = store.connect(path)
    s = {"ok": True, "tokena": 0, "novih": 0, "proglaseno": 0, "dolje": 0, "gore": 0, "izblijedio": 0, "rupa": 0,
         "greske": 0, "preskoceno": 0, "izvan": 0}
    try:
        clanovi = _clanovi(mcon)
        stara = store.stanja(con)
        clanovi.sort(key=lambda t: (stara.get(t[0]) or {}).get("izracun_ts") or 0)   # stable: by volume inside
        for tok in clanovi:
            if time.monotonic() - t0 > float(p["prolaz_max_s"]):
                s["preskoceno"] += 1
                continue
            try:
                r = jedan(con, mcon, tok, stara.get(tok[0]), now, p)
                con.commit()
            except Exception as e:  # noqa: BLE001 - one token's error: its rows stay as they were
                con.rollback()
                s["greske"] += 1
                if s["greske"] == 1:
                    log(PREFIX + f"token {str(tok[2])[:12]}: {type(e).__name__}, preskočen u ovom prolazu")
                continue
            s["tokena"] += 1
            s["novih"] += r["novih"]
            s["proglaseno"] += r["proglaseno"]
            for k in r["gotove"]:
                s[k] = s.get(k, 0) + 1
        sada = {t[0] for t in clanovi}
        for mint, red in stara.items():   # left tracking: a status, never a deletion; it continues when it is back
            if mint not in sada and red.get("clan"):
                con.execute("UPDATE stanje SET clan=0, u_rasponu=0, polozaj=NULL, status='izvan', izracun_ts=? "
                            "WHERE mint=?", (now, mint))
                s["izvan"] += 1
        u = ucinak_svih(con, now, p)
        pk = pokrivenost(con, now, p)
        s["u_rasponu"] = con.execute("SELECT COUNT(*) FROM stanje WHERE u_rasponu=1").fetchone()[0]
        s["kriva_strana"] = pk["kriva_strana"]
        s["s"] = round(time.monotonic() - t0, 1)
        line = (PREFIX + f"{s['tokena']} tokena, {s['u_rasponu']} u rasponu sada; novih svijeća {s['novih']}, "
                f"proglašeno {s['proglaseno']}, završeno dolje {s['dolje']} / gore {s['gore']} / izblijedjelo "
                f"{s['izblijedio']} / prekid podataka {s['rupa']}; satne svijeće krive strane poola kod "
                f"{s['kriva_strana']} tokena; izvan praćenja {s['izvan']}, greške {s['greske']}, za sljedeći prolaz "
                f"{s['preskoceno']}; {s['s']} s")
        store.kv_put(con, "ucinak", u)
        store.kv_put(con, "pokrivenost", pk)
        store.kv_put(con, "zadnji", {"ts": now, "line": line, **{k: v for k, v in s.items() if k != "ok"}})
        con.commit()
        log(line)
    finally:
        con.close()
        mcon.close()
    return s


def dodatni(now=None, log=print):
    """28.12.: the same calculation for the few tokens of the app's list of 20 the collector does not hold (veliki/dodatni.py), into a file of its
    own: raspon.db, and with it the public pages and the record over all tokens, stays as it is. Their sentences use that record too."""
    from veliki import dodatni as V
    if not os.path.exists(V.db_path()):
        return None
    s = prolaz(now, lambda x: log(x.replace(PREFIX, PREFIX + "dodatni: ", 1)), V.db_path(), store.dodatni_path())
    svi = store.ro()
    if svi is not None:
        con = store.connect(store.dodatni_path())
        try:
            store.kv_put(con, "ucinak", store.kv_get(svi, "ucinak"))
            con.commit()
        finally:
            con.close()
            svi.close()
    return s


def status(tokeni=False, path=None, log=print):
    con = store.ro(path)
    if con is None:
        log(PREFIX + "još nema baze (prvi prolaz nakon deploya)")
        return 0
    try:
        z = store.kv_get(con, "zadnji") or {}
        log(z.get("line") or PREFIX + "još nema prolaza")
        pk = store.kv_get(con, "pokrivenost") or {}
        if pk:
            log(PREFIX + f"pokriveno {pk.get('tokena')} tokena; dana povijesti: medijan {pk.get('dana_med')}, "
                f"najmanje {pk.get('dana_min')}, najviše {pk.get('dana_max')}; po statusu {pk.get('po_statusu')}")
        u = store.kv_get(con, "ucinak") or {}
        if u:
            med = u.get("med_zivot_s")
            log(PREFIX + f"svi tokeni: proglašeno {u.get('proglaseno')}, završeno {u.get('zavrseno')} (dolje "
                f"{u.get('dolje')}, gore {u.get('gore')}, izblijedjelo {u.get('izblijedio')}), medijan trajanja "
                f"{round(med / D, 1) if med else '-'} d, bez daljnjeg hoda {u.get('bez_hoda')}")
        if tokeni:
            h = int(jezgra.parametri()["svijeca_s"])
            for sim, st_, prva, zad, n, strana in con.execute(
                    "SELECT simbol, status, prva_ts, obradeno_ts, svijeca_n, strana FROM stanje ORDER BY simbol"):
                dana = round((zad + h - prva) / D, 1) if prva is not None and zad is not None else 0
                log(f"  {str(sim)[:14]:14s} {dana:5.1f} d  {n or 0:4d} svijeća  {st_}"
                    + ("  (satne svijeće odbijene: kriva strana poola)" if strana == "kriva" else ""))
    finally:
        con.close()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("prolaz", "status"))
    ap.add_argument("--tokeni", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        return status(a.tokeni)
    try:
        os.nice(10)
    except (OSError, AttributeError):
        pass
    try:
        from ops import sentry
        sentry.init("raspon")
    except Exception:  # noqa: BLE001
        pass
    kod = 0
    for korak in (prolaz, dodatni):
        try:
            korak(log=lambda s: print(s, flush=True))
        except Exception as e:  # noqa: BLE001 - one line, never a traceback with paths in the shared log
            print(PREFIX + f"{korak.__name__} nije uspio: {type(e).__name__}", flush=True)
            kod = 1
    return kod


if __name__ == "__main__":
    sys.exit(main())
