"""Who bought a token before a price jump (or a call) and who sold into it: the read side for the app pages (25.12.2026,
owner: "gdje mogu vidjeti koji su to voleti za svaki token i jesu li profitabilni").

    token(mint)      the wallets of one token's jumps: counts, and the first `limit` of them with the result on this token
    novcanik(addr)   one wallet's jumps, one row a token (the wallet page)
    imena(mints)     {mint: symbol} from every database we already hold
    ima(mint)        does insajderi.db hold an event of this token (one indexed look-up)
    dostupno()       can insajderi.db be read right now (to tell "nothing there" from "busy")

APP PAGES ONLY: the answers hold wallet addresses, so nothing public may import this module (tests/test_skoktoken_offline).
Sources: insajderi.db (i2_events, i2_part, i2_trades) and wallets.db (wallets.stats, wallet_trades). Read-only
connections with a short wait, no write, no network; a missing or locked database answers None / {}, never an error.

Things that are easy to get wrong here:
  * the buy window of an event is 7 days (insajderi/store.py pre_days), so neighbouring events of one token hold the SAME
    buys and sales: sol_in / sol_out are never summed over events (insajderi/rezultat.py turns them into a result);
  * i2_part.lead_s is the time to the next CALL when there is one; "how long before the jump" is t0 - buy_ts;
  * "oba" = bought before AND sold into the SAME jump. A wallet without such a jump is counted by its newest event, so
    every wallet is in exactly one group and oba + samo_prije + samo_prodao == ukupno.
"""
import heapq
import os
import sqlite3
import time

from insajderi import rezultat

WAIT_S = 1.5             # a locked database: the page goes on without this section
PRE_S = 7 * 86400        # insajderi/store.DEFAULT["pre_days"]: how far before t0 an event's buys may lie
IN_MAX = 500             # values in one IN (...)
NAMES_MAX = 400
GROUP = {"oba": 0, "prije": 1, "prodao": 2}
UNKNOWN_MAX = 0.02       # sales of tokens without a known buy: up to this share of the SOL out is rounding
STATUS = {"plus": 0, "nije": 1, "nista": 1, "minus": 2}

# The queries. CROSS JOIN fixes the join order (SQLite otherwise may start from the million rows of i2_part);
# Q_READ meets the wallets' trades and the token's trades in their two indexes and opens only the rows that are in both: a bot
# has thousands of trades on other tokens, and opening them to look at the mint took 0.6 s of 5 million rows (now 0.1 s).
# Q_READ_W is the other way round (one wallet, up to 60 tokens): the "+" keeps it on that wallet's trades.
Q_EVENTS = "SELECT eid, kind, t0, win_end, n_part FROM i2_events WHERE token = ? AND t0 < ?"
Q_PART = ("SELECT p.eid, p.wallet, p.buy_ts, p.sol_in, p.sol_out, p.bought_before, p.sold_into, "
          "p.first_sell_ts, p.n_sells FROM i2_events e CROSS JOIN i2_part p ON p.eid = e.eid WHERE e.token = ? AND e.t0 < ?")
Q_STATS = ("SELECT wallet, scored_at, json_extract(stats, '$.closed'), json_extract(stats, '$.closed_pnl_sol'), "
           "json_extract(stats, '$.mrtvi') "
           "FROM wallets WHERE wallet IN ({q}) AND stats IS NOT NULL")
Q_OTHER = ("SELECT p.wallet, COUNT(DISTINCT e.token) FROM i2_part p CROSS JOIN i2_events e ON e.eid = p.eid "
           "WHERE p.wallet IN ({q}) AND p.bought_before = 1 AND p.sold_into = 1 AND e.token != ? AND e.t0 < ? "
           "GROUP BY p.wallet")
Q_READ = ("SELECT wallet, mint, ts, side, sol, tokens FROM i2_trades WHERE rowid IN (SELECT rowid FROM i2_trades WHERE "
          "wallet IN ({q}) INTERSECT SELECT rowid FROM i2_trades WHERE mint IN ({m}))")
Q_READ_W = "SELECT wallet, mint, ts, side, sol, tokens FROM i2_trades WHERE wallet IN ({q}) AND +mint IN ({m})"
Q_OWN = "SELECT wallet, mint, ts, tokens, sol, kind FROM wallet_trades WHERE wallet IN ({q}) AND mint IN ({m})"
Q_WALLET = ("SELECT e.token, e.symbol, e.t0, {tier}, e.kind, p.buy_ts, p.sol_in, p.sol_out, p.sold_into, e.mcap0, {pmc}, "
            "e.peak_x, e.peak_ts, p.first_sell_ts, p.bought_before, p.n_sells, e.win_end FROM i2_part p CROSS JOIN i2_events e "
            "ON e.eid = p.eid WHERE p.wallet = ? AND e.t0 < ? ORDER BY e.t0 DESC")
Q_NAMES = "SELECT token, MAX(symbol) FROM i2_events WHERE token IN ({q}) AND symbol > '' GROUP BY token"


def _marks(n):
    return ",".join("?" * n)


def _path(paths, key):
    if paths is not None:
        return paths.get(key)
    if key == "insajderi":
        from insajderi import store
        return store.db_path()
    from ui import data
    return data.WALLET_DB


def _ro(path):
    """A read-only connection, or None without a (non-empty) file."""
    try:
        if not path or not os.path.exists(path) or not os.path.getsize(path):
            return None
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=WAIT_S)
    except (sqlite3.Error, OSError):
        return None


def _run(fn, empty, what):
    """fn() or `empty`: a page never breaks over this section."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - locked, damaged, an older schema
        print(f"skokpodaci {what}: {type(e).__name__}: {e}"[:200], flush=True)
        return empty


def dostupno(paths=None):
    def go():
        con = _ro(_path(paths, "insajderi"))
        if con is None:
            return False
        try:
            con.execute("SELECT 1 FROM i2_events LIMIT 1").fetchone()
            return True
        finally:
            con.close()
    return _run(go, False, "dostupno")


def ima(mint, now=None, paths=None):
    def go():
        con = _ro(_path(paths, "insajderi"))
        if con is None:
            return False
        try:
            return con.execute("SELECT 1 FROM i2_events WHERE token = ? AND t0 < ? LIMIT 1",
                               (mint, int(now or time.time()))).fetchone() is not None
        finally:
            con.close()
    return _run(go, False, "ima")


# ---------- one token -----------------------------------------------------------------------------------------------

def _group(evs, meta):
    """One wallet's rows on this token -> (group, the row that stands for it): its newest event with both a buy before
    and a sale into it, else its newest event."""
    both = [r for r in evs if r[4] and r[5]]
    if both:
        return "oba", max(both, key=lambda r: meta[r[0]][1])
    r = max(evs, key=lambda r: meta[r[0]][1])
    return ("prije" if r[4] else "prodao"), r


def _net(evs, meta):
    """For the ORDER only, never printed: out minus in over events whose windows do not overlap (newest first)."""
    total, lo = 0.0, None
    for r in (evs if len(evs) == 1 else sorted(evs, key=lambda r: -meta[r[0]][1])):
        _kind, t0, end = meta[r[0]]
        if lo is None or max(end or t0, t0) < lo:
            total += (r[3] or 0) - (r[2] or 0)
            lo = t0 - PRE_S
    return total


def _stats(con, wallets):
    """{wallet: (scored_at, closed, closed_pnl_sol, tokens whose unsold rest is dead)} of the scored ones."""
    out = {}
    for i in range(0, len(wallets), IN_MAX):
        part = wallets[i:i + IN_MAX]
        for w, ts, n, pnl, dead in con.execute(Q_STATS.format(q=_marks(len(part))), part):
            out[w] = (ts, int(n or 0), pnl, rezultat.mrtvi(dead))
    return out


def _status(st):
    """The word for the overall result; the same number as "Zarada na zatvorenima" on the wallet page."""
    if st is None:
        return "nije"
    if not st[1]:
        return "nista"
    return "plus" if (st[2] or 0) > 0 else "minus"


def _part_of(p):
    """Which part of the position its result is about: "kupljeno" when it sold clearly more than we saw it buy (tokens
    received for free, or bought where we did not read), "prodano" when it sold only a part, None = all of it."""
    if p["proceeds"] - p["matched_proceeds"] > UNKNOWN_MAX * p["proceeds"]:
        return "kupljeno"
    return "prodano" if p["status"] == "open" else None


def _result(own, read, one, sold=False, evs=(), mrtav=False):
    """What a wallet earned on this token: (sol_in, sol_out, result, source, holds) or None. The rule is
    insajderi/rezultat.ishod and nothing else, the same one the cards on /wallets read, so the pages cannot disagree."""
    return rezultat.ishod(own, read, one, sold, evs, mrtav)


def _ishod(own, read, rows, mrtav=False):
    """(sol_in, sol_out, result, source, holds, part) or None from the saved history, the read trades and ALL of the
    wallet's events on the token: [(event as in rezultat.zbroj, bought_before, sold_into)]. part: see _part_of.
    mrtav: what it did not sell is in a dead token, counted as lost."""
    what = (own, read, rezultat.iz_dogadaja(rows), any(r[2] for r in rows), [r[0] for r in rows])
    x = _result(*what, mrtav)
    if not x:
        return None
    p = rezultat.pozicija(rezultat.podloga(*what)[1], mrtav and x[3] == "povijest") if x[2] is not None else None
    return (*x, _part_of(p) if p else None)


def _trades(con, paths, wallets, mints, scored):
    """({(wallet, mint): rows of i2_trades}, {(wallet, mint): saved history}, True) in rezultat.pozicija's form; the saved
    history only of the scored wallets. ({}, {}, False) when one of them could not be read to its end: a part of the
    trades would give a wrong result. Both databases through indexes, for the shown wallets and tokens only."""
    read, own = {}, {}

    def around():
        for i in range(0, len(mints), IN_MAX):
            ms = mints[i:i + IN_MAX]
            sql = (Q_READ if len(mints) == 1 else Q_READ_W).format(q=_marks(len(wallets)), m=_marks(len(ms)))
            for w, m, ts, side, sol, tok in con.execute(sql, (*wallets, *ms)):
                if side in ("buy", "sell"):
                    read.setdefault((w, m), []).append(rezultat.potpisan(ts, side, tok, sol))
        return True

    def history():
        c = _ro(_path(paths, "wallets")) if scored else None
        if c is None:
            return not scored
        try:
            for i in range(0, len(mints), IN_MAX):
                ms = mints[i:i + IN_MAX]
                for w, m, ts, tok, sol, kind in c.execute(Q_OWN.format(q=_marks(len(scored)), m=_marks(len(ms))), (*scored, *ms)):
                    own.setdefault((w, m), []).append((ts, tok, sol, kind))
            return True
        finally:
            c.close()
    ok = _run(around, False, "tradeovi") and _run(history, False, "povijest")
    return (read, own, True) if ok else ({}, {}, False)


def token(mint, now=None, limit=50, paths=None):
    """The wallets of one token's jumps and calls, None when it has no event (or no database can be read):
    {skokova, poziva, procitano, ukupno, oba, samo_prije, samo_prodao, redovi: [...], odrezano, ocjene, privremeno};
    ocjene = the scores could be read (False: a row's "nije" only means that we could not look); privremeno = a database
    was busy, so no result is given: the page says so and its copy is not kept."""
    return _run(lambda: _token(mint, int(now or time.time()), int(limit), paths), None, "token")


def _token(mint, now, limit, paths):
    con = _ro(_path(paths, "insajderi"))
    if con is None:
        return None
    try:
        events = con.execute(Q_EVENTS, (mint, now)).fetchall()
        if not events:
            return None
        meta = {eid: (kind, int(t0), end) for eid, kind, t0, end, _n in events}
        by, seen = {}, set()
        for eid, w, buy, si, so, bb, inn, fs, ns in con.execute(Q_PART, (mint, now)):
            if w and (bb or inn) and eid in meta:
                seen.add(eid)
                by.setdefault(w, []).append((eid, buy, si, so, bb, inn, fs, ns))
        groups = {"oba": [], "prije": [], "prodao": []}
        for w, evs in by.items():
            g, r = _group(evs, meta)
            groups[g].append((w, evs, r))
        n = {g: len(v) for g, v in groups.items()}
        cand, left = [], max(0, limit)   # the groups come in order, so a full list never needs the scores of the next one
        for g, v in groups.items():
            if left > 0:
                cand += [(g, *x) for x in v]
                left -= len(v)
        stats, ocjene = _scores(paths, [c[1] for c in cand])
        top = heapq.nsmallest(max(0, limit), ((GROUP[g], STATUS[_status(stats.get(w))], -_net(evs, meta), w, g, r)
                                              for g, w, evs, r in cand))
        redovi, ok = _rows(con, paths, mint, now, top, by, meta, stats, _procitano(paths, ocjene))
    finally:
        con.close()
    return {"skokova": sum(1 for e in events if e[1] != "call"), "poziva": sum(1 for e in events if e[1] == "call"),
            "procitano": sum(1 for e in events if e[4] is not None or e[0] in seen),
            "ukupno": len(by), "oba": n["oba"], "samo_prije": n["prije"], "samo_prodao": n["prodao"],
            "redovi": redovi, "odrezano": len(redovi) < len(by), "ocjene": ocjene,
            "privremeno": not ok}


def _scores(paths, wallets):
    def go():
        con = _ro(_path(paths, "wallets"))
        if con is None:
            return {}, False
        try:
            return _stats(con, wallets), True
        finally:
            con.close()
    return _run(go, ({}, False), "ocjene")


def _procitano(paths, ocjene):
    """False only when wallets.db is there and could not be read: no file at all is simply a wallet without a history."""
    p = _path(paths, "wallets")
    return bool(ocjene or not p or not os.path.exists(p) or not os.path.getsize(p))


def _rows(con, paths, mint, now, top, by, meta, stats, ok):
    """(the shown rows, could everything be read); the per-wallet queries run for these wallets only. ok False: the
    histories could not be read, so no row gets a result."""
    ws = [t[3] for t in top]
    if not ws:
        return [], ok
    q = _marks(len(ws))
    other = dict(con.execute(Q_OTHER.format(q=q), (*ws, mint, now)))
    read, own, all_ = _trades(con, paths, ws, [mint], [w for w in ws if w in stats]) if ok else ({}, {}, False)
    out = []
    for _g, _s, _n, w, vrsta, r in top:
        eid, buy, si, so = r[:4]
        kind, t0, _end = meta[eid]
        evs, st = by[w], stats.get(w)
        i, o, net, src, holds, part = ((_ishod(own.get((w, mint)), read.get((w, mint)),
                                              [((e[2], e[3], e[1], e[6], e[7], *meta[e[0]][1:]), e[4], e[5]) for e in evs],
                                              bool(st) and mint in st[3]) if all_ else None)
                                      or (si, so, None, None, None, None))
        bought = vrsta != "prodao" and buy
        out.append({"wallet": w, "vrsta": vrsta, "dogadaj": "call" if kind == "call" else "jump",
                    "buy_ts": int(buy) if bought else None, "prije_s": max(0, int(t0 - buy)) if bought else None,
                    "sol_in": i, "sol_out": o, "rez_sol": net, "izvor": src, "rez_dio": part,
                    "drzi": holds, "drzi_ts": st[0] if holds and st else None, "drugih": int(other.get(w) or 0),
                    "status": _status(st), "ukupno_sol": st[2] if st and st[1] else None,
                    "zatvorenih": st[1] if st else None})
    return out, all_


# ---------- one wallet ----------------------------------------------------------------------------------------------

def novcanik(addr, now=None, limit=60, paths=None, greska=None):
    """One wallet's jumps, None when insajderi.db never saw it (or is not there), `greska` when it could not be read
    now: {tokena_oba, tokena_prije, tokena_prodao, skokovi: [one row a token], odrezano, privremeno (as in token)}. The rows carry the keys
    ui/novkartice.timeline reads (lead_s None on purpose: it is not the time to the jump) and the same amounts and
    result as the wallet's row on the token's page (sol_in, sol_out, rez_sol, rez_dio, izvor)."""
    return _run(lambda: _wallet(addr, int(now or time.time()), int(limit), paths), greska, "novcanik")


def _wallet(addr, now, limit, paths):
    con = _ro(_path(paths, "insajderi"))
    if con is None:
        return None
    try:
        have = {r[1] for r in con.execute("PRAGMA table_info(i2_events)")}   # columns added 19.11.
        sql = Q_WALLET.format(tier="e.tier" if "tier" in have else "NULL", pmc="e.peak_mc" if "peak_mc" in have else "NULL")
        rows = [r for r in con.execute(sql, (addr, now)) if r[14] or r[8]]
        if not rows:
            return None
        pick, evs = {}, {}
        for r in rows:   # newest first
            evs.setdefault(r[0], []).append(((r[6], r[7], r[5], r[13], r[15], r[2], r[16]), r[14], r[8]))
            both, cur = bool(r[14] and r[8]), pick.get(r[0])
            if cur is None or (both and cur[0] != "oba"):
                pick[r[0]] = ("oba" if both else "prije" if r[14] else "prodao", r)
        n = {g: sum(1 for v, _r in pick.values() if v == g) for g in GROUP}
        chosen = sorted(pick.values(), key=lambda x: (x[0] != "oba", -(x[1][2] or 0)))
        shown = chosen[:max(0, limit)]
        stats, scores = _scores(paths, [addr])
        read, own, ok = (_trades(con, paths, [addr], [r[0] for _v, r in shown], [addr] if stats else [])
                         if _procitano(paths, scores) else ({}, {}, False))
        dead = stats[addr][3] if stats else ()
    finally:
        con.close()
    skokovi = []
    for v, r in shown:
        i, o, net, src, _holds, part = ((_ishod(own.get((addr, r[0])), read.get((addr, r[0])), evs[r[0]], r[0] in dead) if ok else None)
                                        or (r[6], r[7], None, None, None, None))
        skokovi.append({"token": r[0], "symbol": r[1], "t0": r[2], "tier": r[3], "kind": r[4], "vrsta": v,
                        "buy_ts": r[5] if r[14] else None, "lead_s": None, "sol_in": i, "sol_out": o, "rez_sol": net,
                        "rez_dio": part, "izvor": src, "sold_into": int(bool(r[8])), "mcap0": r[9], "peak_mc": r[10],
                        "peak_x": r[11], "peak_ts": r[12], "first_sell_ts": r[13]})
    return {"tokena_oba": n["oba"], "tokena_prije": n["prije"], "tokena_prodao": n["prodao"],
            "skokovi": skokovi, "odrezano": len(skokovi) < len(chosen), "privremeno": not ok}


# ---------- names ---------------------------------------------------------------------------------------------------

def imena(mints, paths=None, imenik=True):
    """{mint: symbol} for at most NAMES_MAX mints, first answer wins: the page's own look-up (hype, rug, paper), the
    jumps, the midcap list, the public coin list, and last what Jupiter told imenik/ (25.12.; imenik=False: without it).
    A mint nobody knows is left out."""
    ms = [m for m in dict.fromkeys(mints or ()) if m][:NAMES_MAX]
    out = {}
    if not ms:
        return out

    def add(rows):
        for m, s in rows:
            s = str(s or "").strip().lstrip("$")
            if s:
                out.setdefault(m, s)

    def pages():
        from ui import pages as P
        add(P._syms_for(ms).items())

    def table(path, sql):
        left = [m for m in ms if m not in out]
        con = _ro(path) if left else None
        if con is None:
            return
        try:
            add(con.execute(sql.format(q=_marks(len(left))), left))
        finally:
            con.close()

    def midcap():
        from ui import midcaplist
        table(midcaplist.paths().get("midcap"), "SELECT mint, symbol FROM tokens WHERE mint IN ({q})")

    def coins():
        from ui import coins as K
        table(K.DB, "SELECT mint, symbol FROM coins WHERE mint IN ({q})")

    def jupiter():
        from imenik import citaj
        add(citaj.simboli([m for m in ms if m not in out]).items())
    for fn in (pages, lambda: table(_path(paths, "insajderi"), Q_NAMES), midcap, coins) + ((jupiter,) if imenik else ()):
        _run(fn, None, "imena")
    return out
