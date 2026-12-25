"""What only the server can say about version 2 of the quality score (kvaliteta/ocjena2.py): what we really hold, one weak
look back, and the real check on days after the score was written down. Read-only on every source; results go into the
table `test` of ocjena.db and into the log, as counts, without an address. Nothing that trades reads them."""
import bisect
import collections
import json
import statistics

from kvaliteta import ocjena as O
from kvaliteta import ocjena2 as T
from kvaliteta import vlasnici

D = O.D


def prvi_ispis(con, p, ver, danas):
    """Coverage of every fact on the first day, how far back each source goes, and how our wallets meet the list."""
    red = [(m, O._js(c, {})) for m, c in con.execute("SELECT mint, cinj FROM dan WHERE verzija=? AND dan=? AND ulaz=1", (ver, danas))]
    det = {m: O._js(d, {}) for m, d in con.execute("SELECT mint, detalji FROM sada2 WHERE detalji IS NOT NULL")}

    def raspon(xs):
        xs = sorted(x for x in xs if x is not None)
        return [round(xs[int(q * (len(xs) - 1))], 4) for q in (0, 0.1, 0.5, 0.9, 1)] if xs else None
    h = lambda d, k: (d.get("holderi") or {}).get(k)   # noqa: E731
    out = {"kandidata": len(red),
           "poznato": {k: sum(1 for _m, c in red if c.get(k) is not None) for k in
                       ("rast", "stvarni", "tipicno", "ostaju", "top10", "ostalih", "najveci", "nasi", "c", "dob")},
           "rast_30d": raspon([c.get("rast") for _m, c in red]),
           "rast_7d": raspon([h(d, "n") / h(d, "p7") - 1 for d in det.values() if h(d, "p7")]),
           "udio_na_burzama": raspon([c.get("burza") for _m, c in red]),
           "nasih": {"po_vrsti_citanja": {k: dict(collections.Counter(min(3, d["nasi"]["n"]) for d in det.values() if (d.get("nasi") or {}).get("potpuno") is (k == "svi")))
                                          for k in ("svi", "samo_20")}},
           "x_trazeno": sum(1 for d in det.values() if (d.get("x") or {}).get("stanje") == "ima"),
           "x_odrezano": sum(1 for d in det.values() if (d.get("x") or {}).get("najmanje")),
           "x_nejasan": sum(1 for d in det.values() if (d.get("x") or {}).get("stanje") == "nejasan")}
    od = {}
    for ime, baza, sql in (("coin_hist", "public", "SELECT MIN(ts) FROM coin_hist"), ("safety", "midcap", "SELECT MIN(ts) FROM safety"),
                           ("snap", "holderi", "SELECT MIN(ts) FROM snap"), ("vlasnici", "holderi", "SELECT MIN(ts) FROM vlasnici"),
                           ("objave_od", "moc", "SELECT MIN(ts) FROM posts"), ("objave_do", "moc", "SELECT MAX(ts) FROM posts")):
        k = O._ro(p.get(baza))
        x = (O._q(k, sql) or [(None,)])[0][0]
        od[ime] = O._datum(x).isoformat() if x else None
        if k is not None:
            k.close()
    out["od"] = od
    k = O._ro(p.get("holderi"))
    try:
        from holderi import burze
        reg = set(burze.registry())
        mints, po, skup = [m for m, _c in red], collections.defaultdict(set), collections.Counter()
        nasi = vlasnici.nasi_novcanici(p.get("wallets"), p.get("kol_db"), p.get("holderi"))
        out["nasih"]["novcanika"] = {n: sum(1 for x in nasi.values() if x[1] & b) for n, b in (("strogo", 1), ("kopirljivi", 2), ("strpljivi", 4))}
        for m in mints:
            t = (O._q(k, "SELECT MAX(ts) FROM snap WHERE mint=?", (m,)) or [(None,)])[0][0]
            moji = vlasnici.za_token(nasi, m)
            vlasn = [(o, c) for o, c in O._q(k, "SELECT owner, cls FROM snap WHERE mint=? AND ts=?", (m, t))] if t else []
            for o, c in vlasn:
                if c not in vlasnici.IZVAN and o not in reg:
                    po[o].add(m)
            for n, b in (("strogo", 1), ("kopirljivi", 2), ("strpljivi", 4)):
                skup[n] += any(o in moji and moji[o][1] & b for o, _c in vlasn)
        out["nasih"]["tokena_medju_20"] = dict(skup)
        out["neprepoznatih_u_7_tokena"] = sum(1 for x in po.values() if len(x) >= 7)     # probably exchanges nobody named
    finally:
        if k is not None:
            k.close()
    return out


# ---------- one look back (weak: only tokens that are on the list today, a few weeks) -----------------------------------------

def _dani(k, mints):
    """{mint: {day: (price, holders, liquidity)}} from the public list's history, the middle reading of a day."""
    out = {}
    for m in mints:
        po = collections.defaultdict(list)
        for ts, px, h, lq in O._q(k, "SELECT ts, price, holders, liq FROM coin_hist WHERE mint=?", (m,)):
            po[ts // D].append((px, h, lq))
        out[m] = {d: tuple(statistics.median(x) if x else None for x in ([y[i] for y in v if y[i]] for i in range(3))) for d, v in po.items()}
    return out


def _veza(slike):
    slike = [s for s in slike if len(s) >= O.PRAG["min_skup"]]
    if not slike:
        return {"slika": 0}
    x = O._prosjek(slike, 1)
    return {"slika": len(slike), "tokena": len({r[0] for s in slike for r in s}), "veza": x if x is None else round(x, 3), "interval": O._interval(slike, 200)}


def unatrag(p, mints, now):
    """{question: {pictures, tokens, rank correlation, interval}}."""
    out, k, h, mc = {}, O._ro(p.get("public")), O._ro(p.get("holderi")), O._ro(p.get("moc"))
    try:
        po, zadnji = _dani(k, mints), int(now) // D - 1
        g = lambda m, d, i: (po[m].get(d) or (None,) * 3)[i]   # noqa: E731

        def omjer(m, a, b, i):
            x, y = g(m, a, i), g(m, b, i)
            return y / x - 1 if x and y else None

        def slike(x, w, i, korak=7, n=20):
            r = []
            for e in range(zadnji - w, zadnji - w - korak * n, -korak):
                s = [(m, x(m, e), omjer(m, e, e + w, i)) for m in mints]
                r.append([z for z in s if None not in z])
            return r
        rast = lambda m, e: omjer(m, e - 7, e, 1)   # noqa: E731
        out["rast_holdera_7d"] = {n: _veza(slike(rast, 7, i)) for n, i in (("cijena", 0), ("holderi", 1), ("likvidnost", 2))}
        snaps = collections.defaultdict(dict)
        for m in mints:
            for ts, o, a, c in O._q(h, "SELECT ts, owner, amount, cls FROM snap WHERE mint=?", (m,)):
                if o and a and c not in vlasnici.IZVAN:
                    snaps[m].setdefault(ts // D, {})[o] = a

        def ostalo(m, e):
            a, b = snaps[m].get(e - 14), snaps[m].get(e)
            return vlasnici.zadrzano({o: (x, b.get(o, 0.0)) for o, x in a.items()}) if a and b else None
        out["najveci_14d"] = {"cijena": _veza(slike(ostalo, 14, 0, 14, 5))}
        aut = collections.defaultdict(set)
        for m, d, o in O._q(mc, "SELECT token, ts / 86400, lower(handle) FROM posts WHERE token IS NOT NULL"):
            aut[(m, d)].add(o)
        citano = sorted({d for _m, d in aut})

        def autora(m, e):
            i, j = bisect.bisect_left(citano, e - 6), bisect.bisect_right(citano, e)
            return float(len(set().union(*(aut.get((m, d), ()) for d in range(e - 6, e + 1))))) if j - i == 7 else None
        out["autori_na_X_7d"] = {"cijena_poslije": _veza(slike(autora, 7, 0)),
                                 "cijena_prije": _veza([[(m, omjer(m, e - 7, e, 0), autora(m, e)) for m in mints if omjer(m, e - 7, e, 0) is not None
                                                         and autora(m, e) is not None] for e in range(zadnji - 7, zadnji - 147, -7)])}
        return out
    finally:
        for c in (k, h, mc):
            if c is not None:
                c.close()


# ---------- the real check ----------------------------------------------------------------------------------------------------

POLJA = {"px": "px", "vol": "vol", "liq": "liq", "stvarni": "json_extract(cinj, '$.stvarni_n')"}


def _popis(con, ver, do):
    """The list of active facts on the newest scored day up to `do`, None without one."""
    r = con.execute("SELECT json_extract(cinj, '$.akt') FROM dan WHERE verzija=? AND ulaz=1 AND ocjena IS NOT NULL AND dan <= ? ORDER BY dan DESC LIMIT 1",
                    (ver, do)).fetchone()
    return r[0] if r else None


def naprijed(con, w, danas, ver, rep=O.REP, akt=None):
    """ocjena.naprijed() on this version's rows, only days with one list of active facts (akt, else the newest), beside version 1, the raw
    holder count and each part on the same rows (information only: so many looks would find a "pass" by luck)."""
    akt = akt or _popis(con, ver, O._prije(danas, w))
    popis = {d: a for d, a in con.execute("SELECT dan, MIN(json_extract(cinj, '$.akt')) FROM dan WHERE verzija=? AND ulaz=1 GROUP BY dan", (ver,))}

    def dodatno(d):
        out = {m: {"dio_a": a, "dio_b": b, "dio_c": c, "dio_d": z, "broj_holdera": h} for m, a, b, c, z, h in con.execute(
            "SELECT mint, a, b, c, d, holderi FROM dan WHERE verzija=? AND dan=? AND ulaz=1", (ver, d))}
        for m, o in con.execute("SELECT mint, ocjena FROM dan WHERE verzija=1 AND dan=? AND ulaz=1", (d,)):
            if m in out:
                out[m]["ocjena_1"] = o
        return out
    return O.naprijed(con, w, danas, ver, rep, POLJA, dodatno, lambda d: akt is not None and popis.get(d) == akt)


def _upisi(con, now, vrsta, ver, w, r):
    con.execute("INSERT INTO test VALUES (?,?,?,?,?)", (now, vrsta, ver, w, json.dumps(r, ensure_ascii=False)))
    con.commit()


def provjere(now, path, p, log=print, ver=2):
    """The first print once a version, the look back once, the progress weekly from the 30th day, one verdict a window
    on the day version 1's rule fixes (ocjena.PRESUDA), counted from the first day of the list of active facts in use: with
    another list it is another score, and its days are never mixed. Too few separate windows by then (days without a pass) is
    no verdict; it is asked again every day until there are enough."""
    con = O.connect(path)
    danas = O._datum(now).isoformat()
    ima = lambda v, w=0: con.execute("SELECT MAX(ts) FROM test WHERE vrsta=? AND verzija=? AND prozor_d=?", (v, ver, w)).fetchone()[0]   # noqa: E731
    try:
        if not ima("prvi_ispis"):
            r = prvi_ispis(con, p, ver, danas)
            _upisi(con, now, "prvi_ispis", ver, 0, r)
            T._reci(log, "prvi ispis: " + json.dumps(r, ensure_ascii=False))
        if not ima("unatrag"):
            r = unatrag(p, [m for (m,) in con.execute("SELECT mint FROM dan WHERE verzija=? AND dan=? AND ulaz=1", (ver, danas))], now)
            if any(x.get("slika") for y in r.values() for x in y.values()):
                _upisi(con, now, "unatrag", ver, 0, r)
            T._reci(log, "pogled unatrag (slab, samo današnji popis, nije dokaz): " + json.dumps(r, ensure_ascii=False))
        prvi = con.execute("SELECT MIN(dan) FROM dan WHERE verzija=? AND ocjena IS NOT NULL", (ver,)).fetchone()[0]
        akt = _popis(con, ver, danas)
        od = con.execute("SELECT MIN(dan) FROM dan WHERE verzija=? AND ocjena IS NOT NULL AND json_extract(cinj, '$.akt')=?", (ver, akt)).fetchone()[0]
        presudeno = lambda w: {O._js(x, {}).get("akt") for (x,) in con.execute(   # noqa: E731
            "SELECT rez FROM test WHERE vrsta='presuda' AND verzija=? AND prozor_d=?", (ver, w))}
        for w, d in O.PRESUDA.items():
            if prvi and prvi <= O._prije(danas, w) and now - (ima("naprijed", w) or 0) >= 7 * D - 7200:
                r = naprijed(con, w, danas, ver)
                if r["ulaza"]:
                    _upisi(con, now, "naprijed", ver, w, r)
                    T._reci(log, "naprijed (samo tijek, nije presuda): " + json.dumps(r))
            if od and od <= O._prije(danas, d) and akt not in presudeno(w):
                for kraj in (O._prije(od, -d), danas):      # the fixed day, else the first later one with enough windows
                    r = naprijed(con, w, kraj, ver, O.REP_PRESUDA, akt)
                    if (r.get("px") or {}).get("prozora", 0) >= O.PROLAZ["prozora"]:
                        break
                else:
                    T._reci(log, f"presuda, {w} dana: još premalo dana s istim stavkama ({r['ulaza']} ulaza), čeka")
                    continue
                r.update(dan=kraj, akt=akt)
                _upisi(con, now, "presuda", ver, w, r)
                prosli = [k for k in ("px", "vol", "liq") if (r.get(k) or {}).get("prolazi")]
                T._reci(log, f"PRESUDA verzije {ver}, {w} dana: " + (f"PROLAZI za {', '.join(prosli)}, tekst mijenja samo vlasnik" if prosli else "ne prolazi")
                        + " " + json.dumps(r))
    finally:
        con.close()


def stanje(log=print):
    a = T.za_admina()
    if not a.get("ts"):
        T._reci(log, "još nema izračuna")
        return
    T._reci(log, f"zadnji izračun {O._datum(a['ts'])}: " + json.dumps(a["pokrivenost"], ensure_ascii=False))
    r = a["poredak"]
    for i, x in list(enumerate(r, 1))[:10] + list(enumerate(r, 1))[max(10, len(r) - 10):]:
        T._reci(log, f"  {i}. {x['ocjena']:.0f} {x['mint']} (prva ocjena {'-' if x['v1'] is None else round(x['v1'])}, mjesto {x['v1_mjesto']}): "
                     + ", ".join(x["razlozi"]))
    for t, v, w, rez in a["test"]:
        T._reci(log, f"{v} {w} d ({O._datum(t)}): {json.dumps(rez, ensure_ascii=False)}")
