"""The night pass (run_osobe.py noc, run_sched.py job "osobe", 03:20 Zagreb under the heavy-job lock): read what the
other jobs stored, build links, persons, profiles, the X links and the group call power, write osobe.db.

Reads only (no API call, no credits). Bounded: MAX_CANDIDATES wallets, LOOKBACK_D days of trades.
"""
import time

from osobe import dokazi, grupe, profil, store, xveza

PREFIX = "osobe: "


RESUME_S = 20 * 3600     # the links a killed pass stored are reused by a retry this long (the same night)
PERSON_CHUNK = 300       # persons whose members' trades are read together for the profiles
WORK_KEY = "rad_veze"    # os_kv: the links of a pass that has not finished yet (the resumable cursor)


def build_links(p, now, log=print):
    """Stage 1 (8.12., noćni posao: streaming): the candidates, their links. -> (candidates, why, Links)."""
    from ops import mem
    cands, why = dokazi.candidates(p)
    cset = set(cands)
    paid, fb, n_rows = dokazi.scan(p, cands, now, on_chunk=None)
    mem.trim()
    xf = dokazi.transfers(p, now)
    hubs = dokazi.hubs_of([(a, b) for a, b, *_r in xf], dokazi.exchanges(p))
    links = dokazi.Links()
    relay = dokazi.add_payers_counted(links, paid)
    del paid
    hubs |= relay
    fund = dokazi.funders(p, cands)
    fan = {}
    for w, fs in fund.items():
        for f in fs:
            fan[f] = fan.get(f, 0) + 1
    hubs |= {f for f, n in fan.items() if n > dokazi.HUB_MIN}
    dokazi.add_funding(links, fund, xf, hubs)
    dokazi.add_sweeps(links, xf, hubs, cset)
    n_xf = len(xf)
    del xf, fund
    busy = dokazi.add_cobuys_first(links, fb)
    del fb
    owners, groups = dokazi.insider_owners(p)
    dokazi.add_groups(links, owners, groups, hubs)
    log(f"{PREFIX}{len(cands)} novčanika, {n_rows} kupnji/prodaja, {n_xf} prijenosa, {len(links.ev)} parova, "
        f"{len(hubs)} čvorišta, {len(busy)} botova izbačeno")
    mem.trim()
    return cands, why, links


def _strong_items(links):
    """[((a, b), conf, evidence)] of the links that can join wallets (conf >= LINK_MIN): all the later stages read."""
    return [(k, c, ev) for k, c, ev in links.items() if c >= dokazi.LINK_MIN]


def _work_load(con, now):
    w = store.kv(con, WORK_KEY)
    if not isinstance(w, dict) or not (0 <= now - int(w.get("ts") or 0) < RESUME_S):
        return None
    try:
        return [((a, b), c, ev) for a, b, c, ev in w["items"]], int(w.get("candidates") or 0)
    except (KeyError, TypeError, ValueError):
        return None


def _by_wallet(rows):
    out = {}
    for r in rows:
        out.setdefault(r[0], []).append(r)
    return out


def run(p=None, now=None, log=print, con=None):
    """The night pass in two stages, both bounded in memory (8.12.): (1) the links from a streaming read of the
    candidates' trades, stored as a resumable cursor (os_kv rad_veze) so a retry the same night continues from there;
    (2) the persons, their profiles and books, PERSON_CHUNK persons' trades at a time. Everything is written in ONE
    transaction at the end, so a pass that is stopped leaves the last complete result in place (os_kv zadnji)."""
    p = p or store.paths()
    now = int(now or time.time())
    t0 = time.monotonic()
    own = con is None
    con = con or store.connect(p.get("osobe_db"))
    try:
        got = _work_load(con, now)
        if got is not None:
            items, n_cands = got
            log(f"{PREFIX}nastavljam od veza spremljenih ranije ove noći ({len(items)} parova)")
        else:
            cands, _why, links = build_links(p, now, log)
            n_cands = len(cands)
            items = _strong_items(links)
            del links, cands
            store.kv(con, WORK_KEY, {"ts": now, "candidates": n_cands,
                                     "items": [[a, b, c, ev] for (a, b), c, ev in items]})
            con.commit()
        comps = profil.cluster(items)
        old = dict(store.q(con, "SELECT wallet, pid FROM os_member"))
        persons = profil.person_ids(comps, old)
        members = set().union(*(ms for _p, ms, _c in persons)) if persons else set()
        ev_by = {}
        for (a, b), c, ev in items:
            ev_by.setdefault(a, []).append(ev)
            ev_by.setdefault(b, []).append(ev)
        out, books = [], {}
        for i in range(0, len(persons), PERSON_CHUNK):
            part = persons[i:i + PERSON_CHUNK]
            ws = set().union(*(ms for _p, ms, _c in part))
            tr_w = _by_wallet(dokazi.trades(p, ws, now))
            pnl_rows = dokazi.wallet_rows(p, ws)
            syms = profil.symbols(p, {r[1] for rows in tr_w.values() for r in rows})
            for pid, ms, cm in part:
                tr = [r for w in ms for r in tr_w.get(w, ())]
                evs = [e for w in ms for e in ev_by.get(w, [])]
                out.append((pid, ms, cm, profil.profile(p, ms, cm, tr, pnl_rows, syms, evs)))
                books[pid] = xveza._book(tr, ms)
            del tr_w, pnl_rows, syms
        kept = [(k, c, ev) for k, c, ev in items if k[0] in members]
        profil.save(con, out, kept, now)
        handles, public = xveza.tracked(p)
        cmap = xveza.calls(p, handles)
        xl = xveza.evaluate({pid: ms for pid, ms, _c in persons}, [], cmap, handles, public, xveza.ik_groups(p),
                            books=books)
        xveza.save(con, xl, now)
        gr = grupe.run(p, handles, books)
        grupe.save(con, gr, now)
        summ = {"ts": now, "candidates": n_cands, "persons": len(out), "wallets": len(members),
                "links": len(kept), "xlinks": sum(len(v) for v in xl.values()),
                "xlinks_shown": sum(1 for v in xl.values() for _h, pr, _e in v if pr >= xveza.SHOW_MIN),
                "group_events": gr.get("events", 0), "seconds": round(time.monotonic() - t0, 1), "complete": True}
        store.kv(con, "zadnji", summ)
        con.execute("DELETE FROM os_kv WHERE key = ?", (WORK_KEY,))   # the cursor is spent (scratch, not data)
        con.commit()
        log(f"{PREFIX}{summ['persons']} osoba ({summ['wallets']} novčanika), {summ['xlinks_shown']} mogućih veza s X "
            f"računima iznad praga, {summ['group_events']} događaja poziva, {summ['seconds']} s")
        return summ
    finally:
        if own:
            con.close()


def last_complete(path=None):
    """Unix time of the last pass that finished (os_kv zadnji is written only then), None when none did: for the pages
    and the health report ("zadnji potpuni izračun")."""
    s = summary(path)
    return int(s["ts"]) if isinstance(s, dict) and s.get("ts") else None


def summary(path=None):
    con = store.ro(path or store.db_path())
    if con is None:
        return None
    try:
        return store.kv(con, "zadnji")
    finally:
        con.close()
