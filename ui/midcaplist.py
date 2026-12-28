"""What the tool follows now (19.11., vlasnik: "Kome treba ova stranica... baš ništa na njoj nema"): the midcap list
and the pumps, read-only, for the Tokeni page, the Pregled block "Skočili nedavno" and the influencer call filter.

  midcap.db (veliki/midcap.py, run_veliki.py midcap)   tokens with member=1: symbol, MC, liquidity, 24 h volume, the
                                                        last pass (last_ts); the newest snap row per token for the 24 h
                                                        price change (one index seek per token: PRIMARY KEY (id, ts))
  midcap.db vrata (8.12., the quality gate)             what the collector's gate (kvaliteta/vrata.py) said of each
                                                        token: a token with a failing code is not on any list here
                                                        (it may still be collected for learning); fdv_only marks a
                                                        value that is the fully diluted one
  tokenstranice.db pages                                the token's name (the token pages the tool already builds)
  insajderi.db i2_events                                the pumps: tier "pumpa15" (peak MC >= 15M) / "pumpa2" (2-15M),
                                                        t0, peak_ts, peak_x (1 + peak_x = the multiple), peak_mc
  insajderi.db i2_part + i2_pp                          per pump: how many owner groups classified "prije_pumpe"
                                                        (insajderi/prijepumpe.classify: owner = i2_part.owner, else the
                                                        wallet, exactly as score.aggregate) had a wallet that bought
                                                        before t0 (bought_before = 1)
  kol.db snaps                                          the newest market cap of a called token (mcap_now)
  dodatni.db (28.12., veliki/dodatni.py)                the few tokens of the 20 that midcap.db does not hold: only load20()
  zapis.db zapis (8.12., prijedlog 10 korak 3)          the token's stored record: load() prints its market cap (or
                                                        its fully diluted value, named so), liquidity and 24 h volume
                                                        while fresh, the same numbers the token page prints
                                                        (tokenstranice.podaci.list_view); without it, or stale, the
                                                        list's own values as before. mcap_now() does NOT read it: its
                                                        value goes into the app token page's buy guard and is compared
                                                        with the value stored at a call (same source, same kind)

load() is every token the collector holds and the rules let on a list (the quality score, who trades, the holder count and the health rule compare
that wide set); load20() is what the screens show since 28.12.: the 20 of kvaliteta/top20.py.

Never raises, never touches the network; every database is opened read-only and may be missing.
"""
import os
import sqlite3
import time

TIER_HI = 15e6          # insajderi/store.py focus_mcap: "Od 15 M $"
TIER_LO = 2e6           # pump2_mcap / veliki/config data_min_mcap: "2-15 M $"
RULE_MCAP = 30_000      # CLAUDE.md: tokens under 30k $ are not analysed
PUMP_DAYS = 7           # "U zadnjih 7 dana skočilo ih je N"
PUMP_LIST_DAYS = 30     # how far back the tab "Skočili nedavno" lists pumps
MC_FRESH_S = 3 * 86400  # mcap_now: an older reading is not "the market cap now"
STALE_S = 3600          # the list's own age shown as a date beyond this
# 25.12. (pregled dizajna): WEN stood on every row of "Skočili nedavno" with "+4 280 603 % u 1 h": single hours of its
# stored candles carry a price tens of thousands of times too low, so every return to the real price looks like a jump
PCT_KVAR = 10_000       # a rise of over 100 x within the hours a jump lasts is a wrong starting price, never a market move
PCT_PROVJERI = 400      # from here the candles before the start are read as well
RUPA_X = 5              # a close this many times under the one right before it: the start is a hole in the price series


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        con.execute("SELECT 1")
        return con
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def paths():
    out = {}
    try:
        from veliki import midcap
        out["midcap"] = midcap.db_path()
    except Exception:  # noqa: BLE001
        out["midcap"] = None
    try:
        from insajderi import store as istore
        out["insajderi"] = istore.db_path()
    except Exception:  # noqa: BLE001
        out["insajderi"] = None
    try:
        from tokenstranice import store as tstore
        out["tokenstranice"] = tstore.db_path()
    except Exception:  # noqa: BLE001
        out["tokenstranice"] = None
    try:
        from kol import store as kstore
        out["kol"] = kstore.DB
    except Exception:  # noqa: BLE001
        out["kol"] = None
    return out


def tier(mc):
    if mc is None:
        return None
    if mc >= TIER_HI:
        return "15"
    if mc >= TIER_LO:
        return "2"
    return None


def gate(con):
    """{mint: (failing code or None, fdv_only)} as the collector's quality gate left it (one rule for every list:
    kvaliteta/vrata.py). {} for a midcap.db from before the gate: the lists are then as they were."""
    return {m: (k, f) for m, k, f in _q(con, "SELECT mint, kod, fdv_only FROM vrata")}


def zdravlje_stanje(con):
    """(does the health rule hide unchecked tokens yet, {mint: its row}) of kvaliteta/zdravlje.py for the members
    (23.12.: no staged or unchecked token on a list). Before its first pass (False, {}): the lists are as they were;
    until both sources were read (False, rows): only the unhealthy ones go."""
    try:
        from kvaliteta import zdravlje
        return zdravlje.radi(con), zdravlje.redovi(con, clanovi=True)
    except Exception:  # noqa: BLE001
        return False, {}


def _members(con, g=None, zd=(False, {}), skriveni=None, now=None):
    """The members the lists show: without the tokens the quality gate hides (no trading, a pool too thin for the
    value, not a meme coin). g: gate(con), read once by the caller. zd: zdravlje_stanje(con); a token it keeps off goes
    into skriveni ({"mint", "kod", "mcap", "created_ts"}) instead."""
    from kvaliteta import zdravlje as Z
    g = gate(con) if g is None else g
    rows = _q(con, "SELECT mint, id, symbol, mcap, liq, vol24, last_ts, src FROM tokens WHERE member = 1")
    if not rows:   # an older midcap.db without src
        rows = [r + (None,) for r in _q(con, "SELECT mint, id, symbol, mcap, liq, vol24, last_ts FROM tokens WHERE member = 1")]
    # 14.12. (val 2, spoji-tokeni): the date of creation, read by a query of its own: _q()
    # answers [] on any SQL error, so the column inside the two SELECTs above would, on a table without it, empty
    # every list that reads load() at once. Without the column (or the date) a member simply has created_ts None.
    # It is the oldest pool the collector saw in its last pass, not the token's birth.
    rod = dict(_q(con, "SELECT mint, created_ts FROM tokens WHERE member = 1 AND created_ts > 0"))
    out = []
    for mint, tid, sym, mc, liq, v24, last, src in rows:
        kod, fdv = g.get(mint) or (None, 0)
        if kod:
            continue
        z = zd[1].get(mint)
        born = Z.rodjenje((z or {}).get("grad"), (z or {}).get("bazen"), rod.get(mint), (z or {}).get("rodjen"))
        zk = Z.kod_za(z, born, now, puno=zd[0])
        if zk:
            if skriveni is not None:
                skriveni.append({"mint": mint, "kod": zk, "mcap": mc, "created_ts": born})
            continue
        ch = c1h = sts = None
        if tid is not None:
            r = _q(con, "SELECT c24, mc, liq, ts, c1h FROM snap WHERE id = ? ORDER BY ts DESC LIMIT 1", (tid,))
            if r:
                ch, c1h, sts = r[0][0], r[0][4], r[0][3]
                mc = r[0][1] if r[0][1] is not None and (r[0][3] or 0) >= (last or 0) else mc
                liq = r[0][2] if r[0][2] is not None and (r[0][3] or 0) >= (last or 0) else liq
        # 1.12. (Pregled "Tokeni koji se sada miču"): the 1 h change, the snap's time and the discovery sources too
        out.append({"mint": mint, "symbol": sym, "mcap": mc, "liq": liq, "vol24": v24, "last_ts": last, "c24": ch,
                    "c1h": c1h, "snap_ts": sts, "src": src, "fdv_only": bool(fdv), "created_ts": born, "zdravlje": z})
    return out


def _names(path, mints):
    con = _ro(path)
    if con is None:
        return {}
    try:
        out = {}
        ms = list(mints)
        for i in range(0, len(ms), 500):
            part = ms[i:i + 500]
            for m, nm in _q(con, f"SELECT mint, name FROM pages WHERE mint IN ({','.join('?' * len(part))})", part):
                if nm:
                    out[m] = nm
        return out
    finally:
        con.close()


GROUPS_TTL_S = 900   # the groups change only when the wallet job ends a pass (every few hours)


def _group_counts(con):
    """{eid: groups of the class "kupuje prije pumpe" that bought before that jump}. 25.12. (brzina): read from the few
    groups to their buys (i2_part_owner / i2_part_wallet); it went from every jump to all its buyers (hundreds of
    thousands of rows spread over the file) and joined each one, on every build of every list."""
    owners = [r[0] for r in _q(con, "SELECT owner FROM i2_pp WHERE cls = 'prije_pumpe'") if r[0]]
    got = {}
    for i in range(0, len(owners), 500):
        part = owners[i:i + 500]
        ph = ",".join("?" * len(part))
        # the owner of a buy is COALESCE(owner, wallet): a row without an owner counts under its wallet
        for col, extra in (("owner", ""), ("wallet", " AND owner IS NULL")):
            for eid, who in _q(con, f"SELECT eid, {col} FROM i2_part WHERE {col} IN ({ph}){extra} "
                                    "AND bought_before = 1", part):
                got.setdefault(eid, set()).add(who)
    return {e: len(s) for e, s in got.items()}


def pumps(path, now, days=PUMP_LIST_DAYS):
    """[{eid, token, symbol, t0, peak_ts, pct, peak_mc, tier, groups}] newest first (tiered market jumps)."""
    con = _ro(path)
    if con is None:
        return []
    try:
        cols = {r[1] for r in _q(con, "PRAGMA table_info(i2_events)")}
        if "tier" not in cols:
            return []
        rows = _q(con, "SELECT eid, token, symbol, t0, peak_ts, peak_x, peak_mc, tier FROM i2_events "
                       "WHERE tier IN ('pumpa15', 'pumpa2') AND t0 >= ? ORDER BY t0 DESC", (int(now - days * 86400),))
        out = [{"eid": e, "token": tok, "symbol": sym, "t0": t0, "peak_ts": pk, "pct": (px * 100 if px is not None else None),
                "peak_mc": pmc, "tier": t, "groups": None} for e, tok, sym, t0, pk, px, pmc, t in rows]
        if out and _q(con, "SELECT name FROM sqlite_master WHERE name = 'i2_pp'") \
                and _q(con, "SELECT name FROM sqlite_master WHERE name = 'i2_part'"):
            from ui import data
            got = data.shared(f"pumpe_grupe:{path}", GROUPS_TTL_S, lambda: _group_counts(con))
            for p in out:
                p["groups"] = got.get(p["eid"], 0)
        return out
    finally:
        con.close()


def kvaran_pocetak(p, midcap=None):
    """True when the jump p has no usable starting price: no size, a rise no market makes (PCT_KVAR), or, for a big one,
    a start that sits in a hole of the token's own closes (the price fell to a fifth or less from one candle to the next
    in the day before it, 3 days on daily candles). Display only: the stored event is not touched. midcap: an open
    connection to midcap.db or None (then only the size is checked)."""
    x = p.get("pct")
    if x is None or x <= 0 or x > PCT_KVAR:
        return True
    eid = str(p.get("eid") or "")
    if x < PCT_PROVJERI or midcap is None or eid[:2] not in ("j:", "d:"):
        return False
    tab, back = ("c1d", 3 * 86400) if eid[:2] == "d:" else ("c1h", 86400)
    cs = [c for (c,) in _q(midcap, f"SELECT c FROM {tab} WHERE token = ? AND ts BETWEEN ? AND ? ORDER BY ts",
                           (p["token"], p["t0"] - back, p["t0"])) if c and c > 0]
    return any(a >= b * RUPA_X for a, b in zip(cs, cs[1:]))


def najveci_skokovi(pl):
    """Each token once, with its biggest jump; the newest first, as before."""
    top = {}
    for x in pl:
        o = top.get(x["token"])
        if o is None or x["pct"] > o["pct"]:
            top[x["token"]] = x
    return sorted(top.values(), key=lambda x: -x["t0"])


def zapis(toks, now=None, path=None, zmap=None):
    """8.12. (zapis/, prijedlog 10 korak 3), in place: each member's market cap, liquidity and 24 h volume are the
    token's stored record while fresh (tokenstranice.podaci.list_view, the rule of the token page), so the list and the
    token page print the same numbers; a value that is only the fully diluted one keeps fdv_only = True. The tab (15 /
    2-15 M $) and the order follow the printed value. liq_kind / vol24_kind ("all" | "pool") are set only from a
    record. No database, no row, a stale field or any error: the list's own value, exactly as before. Display only:
    nothing that trades reads this list. zmap: test seam ({mint: record})."""
    if not toks:
        return toks
    try:
        from tokenstranice import podaci
        if zmap is None:
            zmap = podaci.zapisi_of([t["mint"] for t in toks], now, path)
        upd = []
        for t in toks:
            z = (zmap or {}).get(t["mint"])
            if not z:
                continue
            v = podaci.list_view(z, mcap=t.get("mcap"), liq=t.get("liq"), vol24=t.get("vol24"),
                                 ts=t.get("snap_ts") or t.get("last_ts"), src="dex", fdv_only=t.get("fdv_only"))
            new = {"mcap": v["mcap"], "liq": v["liq"], "vol24": v["vol24"], "fdv_only": v["fdv_only"]}
            new.update({k: v[k] for k in ("liq_kind", "vol24_kind") if v[k]})
            upd.append((t, new))
    except Exception:  # noqa: BLE001 - the record is a help; the list never depends on it (all or nothing)
        return toks
    for t, new in upd:
        t.update(new)
    return toks


def load(now=None, p=None):
    """{"ok": midcap.db readable, "tokens": [...], "pumps": [...], "by_mint": {mint: newest pump}, "updated": ts,
    "n15", "n2", "pumped7": distinct tokens with a pump in PUMP_DAYS}. 8.12.: tokens and pumps leave out what the
    quality gate hides ("hidden": how many members that is, "vrata": their mints). 25.12.: "pumps" has each token once, with its biggest jump
    whose starting price is usable (kvaran_pocetak); by_mint and pumped7 read all the usable jumps."""
    now = now or time.time()
    p = p or paths()
    con = _ro(p.get("midcap"))
    ok = con is not None
    toks, g, n_mem, zd, skriveni = [], {}, 0, (False, {}), []
    if con is not None:
        try:
            g = gate(con)
            zd = zdravlje_stanje(con)
            toks = _members(con, g, zd, skriveni, now)
            n_mem = (_q(con, "SELECT COUNT(*) FROM tokens WHERE member = 1") or [(0,)])[0][0]
        finally:
            con.close()
    names = _names(p.get("tokenstranice"), [t["mint"] for t in toks]) if toks else {}
    zapis(toks, now, p.get("zapis"))
    for t in toks:
        t["name"] = names.get(t["mint"])
        t["tier"] = tier(t["mcap"])
    # a jump of a token the gate hides today is not listed either (the row would lead to a token that does not trade)
    con = _ro(p.get("midcap"))
    try:
        pl = [x for x in pumps(p.get("insajderi"), now) if not (g.get(x["token"]) or (None,))[0]
              and not kvaran_pocetak(x, con)]
    finally:
        if con is not None:
            con.close()
    sve = len(pl)
    if zd[0]:   # 23.12.: only tokens we follow now and that pass every check; a jump of any other says nothing we checked
        clan = {t["mint"] for t in toks}
        pl = [x for x in pl if x["token"] in clan]
    elif zd[1] and pl:   # not every token was read yet: only what was found unhealthy goes
        from kvaliteta import zdravlje as Z
        lose = Z.nezdravi([x["token"] for x in pl], p.get("midcap"))
        pl = [x for x in pl if x["token"] not in lose]
    by_mint = {}
    for x in pl:
        by_mint.setdefault(x["token"], x)
    for t in toks:
        t["pump"] = by_mint.get(t["mint"])
    sym = {t["mint"]: t for t in toks}
    for x in pl:
        m = sym.get(x["token"])
        x["mcap"] = m["mcap"] if m else None
        x["c24"] = m["c24"] if m else None
        x["liq"] = m["liq"] if m else None
        x["vol24"] = m["vol24"] if m else None
        x["fdv_only"] = bool(m and m.get("fdv_only"))
        x["name"] = (m or {}).get("name") or names.get(x["token"])
        if m and m.get("symbol"):
            x["symbol"] = m["symbol"]
    upd = max((t["last_ts"] or 0 for t in toks), default=0) or None
    return {"ok": ok, "tokens": toks, "pumps": najveci_skokovi(pl), "by_mint": by_mint, "updated": upd, "vrata": {m for m, (k, _f) in g.items() if k},
            "hidden": max(0, n_mem - len(toks)), "provjera": zd[0], "skriveni": skriveni, "pumps_skriveno": sve - len(pl),
            "n15": sum(1 for t in toks if t["tier"] == "15"), "n2": sum(1 for t in toks if t["tier"] == "2"),
            "pumped7": len({x["token"] for x in pl if x["t0"] >= now - PUMP_DAYS * 86400 and x["token"] in sym})}


def _dodatni(p, now, imamo):
    """(tokens, jumps) of the few tokens of the 20 the collector does not hold (not in imamo), in the shape of load()'s, from their own small database
    (veliki/dodatni.py). Nobody read who bought before their jumps, so those have no wallet groups."""
    from veliki import dodatni
    path = p.get("dodatni") or dodatni.db_path()        # not in paths(): the score reads those too
    con = _ro(path)
    if con is None:
        return [], []
    try:
        toks = {t["mint"]: t for t in _members(con, {}, now=now) if t["mint"] not in imamo}
        if not toks:
            return [], []
        pl = [x for x in pumps(path, now) if x["token"] in toks and not kvaran_pocetak(x, con)]
    finally:
        con.close()
    for t in toks.values():
        t.update(pump=next((x for x in pl if x["token"] == t["mint"]), None), izvan=True)
    return zapis(list(toks.values()), now, p.get("zapis")), pl


def load20(now=None, p=None):
    """load() as the screens show it, {"ok", "tokens", "pumps", "pumped7", "updated"} of the 20 only: tokens in the order of the list, each with "mjesto", "promet"
    (the $ of a usual day on all exchanges, or None), "promet_dan" (the last day it counts), "oprez" (a warning in both languages, or None) and "izvan": True for
    one the collector does not hold, so nobody scores it. "popis": kvaliteta/top20.mjesta() for the bench and those who left, without a token the health
    rule refuses (it is on no list); "skriveno": [{"simbol", "mjesto", "razlog": (hr, en), or None when the health rule hides it}] of the 20 that are not shown
    now; "promjena": top20.promjena(). A token of the 20 we have no reading of keeps its row with what the class store knows."""
    from kvaliteta import top20, vrata, zdravlje
    now, p = now or time.time(), p or paths()
    d, sve = load(now, p), top20.mjesta(now=now)
    losi, svih = {x["mint"] for x in d["skriveni"]}, top20.popis(sve=sve)
    sve = {m: r for m, r in sve.items() if m not in losi and r["kod"] not in zdravlje.RAZLOG and (r["status"] == top20.VAN or m not in d["vrata"])}
    red = top20.popis(sve=sve)
    skriveno = []
    for r in svih:
        if r["mint"] not in sve:
            x = vrata.stanje(r["mint"], p.get("midcap")) if r["mint"] in d["vrata"] else {}
            skriveno.append({"simbol": r["simbol"], "mjesto": r["mjesto"], "razlog": (x["hr"], x["en"]) if x.get("kod") in vrata.KODOVI else None})
    try:
        dod, skokovi = _dodatni(p, now, {t["mint"] for t in d["tokens"]})
    except Exception as e:  # noqa: BLE001 - the others are shown without them
        print(f"popis 20: dodatni: {type(e).__name__}: {e}"[:200], flush=True)
        dod, skokovi = [], []
    po = {t["mint"]: t for t in d["tokens"] + dod}
    fale = [r["mint"] for r in red if r["mint"] not in po]
    klase, imena = vrata.klase_za(fale + [t["mint"] for t in dod]), _names(p.get("tokenstranice"), fale + [t["mint"] for t in dod])
    for m in fale:
        k = klase.get(m) or {}
        po[m] = {**dict.fromkeys(("liq", "vol24", "last_ts", "c24", "c1h", "snap_ts", "src", "pump")), "mint": m, "symbol": sve[m]["simbol"], "izvan": True,
                 "mcap": k.get("mcap") if now - (k.get("ts") or 0) <= vrata.PRAG["broj_max_h"] * 3600 else None}
    toks = [{"name": imena.get(r["mint"]) or (klase.get(r["mint"]) or {}).get("name"), **po[r["mint"]], **{k: r[k] for k in ("mjesto", "promet", "promet_dan", "oprez")}} for r in red]
    na = {t["mint"]: t for t in toks}
    pl = [x for x in d["pumps"] if x["token"] in na]
    for x in najveci_skokovi([x for x in skokovi if x["token"] in na]):
        t = na[x["token"]]
        pl.append({**x, **{k: t.get(k) for k in ("mcap", "c24", "liq", "vol24", "fdv_only", "name")}, "symbol": t.get("symbol") or x["symbol"]})
    skocili = {x["token"] for x in [*d["by_mint"].values(), *skokovi] if x["t0"] >= now - PUMP_DAYS * 86400}
    return {"ok": d["ok"], "tokens": toks, "pumps": [{**x, "promet": na[x["token"]]["promet"]} for x in sorted(pl, key=lambda x: -x["t0"])], "pumped7": len(skocili & set(na)),
            "popis": sve, "skriveno": skriveno, "promjena": top20.promjena(), "updated": max((t.get("last_ts") or 0 for t in toks), default=0) or None}


# ---------- the market cap now of any token (the influencer call filter) ---------------------------------------------

def mcap_now(mints, now=None, p=None):
    """{mint: (mcap, tracked)}: the newest market cap no older than MC_FRESH_S from midcap.db (tracked = a member),
    else kol.db's newest snap. A mint without a fresh reading is missing (unknown = not shown as current)."""
    now = now or time.time()
    p = p or paths()
    ms = [m for m in dict.fromkeys(mints or []) if m]
    out = {}
    if not ms:
        return out
    con = _ro(p.get("midcap"))
    if con is not None:
        try:
            for i in range(0, len(ms), 500):
                part = ms[i:i + 500]
                for m, mc, last, mem in _q(con, f"SELECT mint, mcap, last_ts, member FROM tokens WHERE mint IN "
                                                f"({','.join('?' * len(part))})", part):
                    if mc is not None and (last or 0) >= now - MC_FRESH_S:
                        out[m] = (mc, bool(mem))
        finally:
            con.close()
    rest = [m for m in ms if m not in out]
    con = _ro(p.get("kol"))
    if con is not None and rest:
        try:
            for m in rest:   # 25.12. (brzina): one seek to the newest row; MAX(ts) read every stored row of the token
                r = _q(con, "SELECT mcap FROM snaps WHERE token = ? AND ts >= ? ORDER BY ts DESC LIMIT 1",
                       (m, now - MC_FRESH_S))
                if r and r[0][0] is not None:
                    out[m] = (r[0][0], False)
        finally:
            con.close()
    return out


def split_calls(items, key, now=None, mc=None, p=None):
    """(shown, hidden) of call items: shown = market cap now known and >= RULE_MCAP, tracked midcaps (>= TIER_LO) first,
    otherwise in the given order; hidden = the rest (under 30k now, dead, unknown, or kept off every list by
    kvaliteta/zdravlje.skriveni: the quality gate, staged trading, not checked yet), in the given order. key(item) ->
    mint. Display only: the callers' statistics are computed elsewhere and never from this."""
    items = list(items or [])
    mc = mc if mc is not None else mcap_now([key(x) for x in items], now, p)
    shown, hidden = [], []
    from kvaliteta import zdravlje
    lose = zdravlje.skriveni([key(x) for x in items], (p or paths()).get("midcap"), now)   # 23.12.
    for i, x in enumerate(items):
        v = mc.get(key(x))
        (shown if v and v[0] >= RULE_MCAP and key(x) not in lose else hidden).append((i, x))
    shown.sort(key=lambda ix: (0 if (mc[key(ix[1])][1] and mc[key(ix[1])][0] >= TIER_LO) else 1, ix[0]))
    return [x for _i, x in shown], [x for _i, x in hidden]


def hidden_line(n):
    """The folded line under a call list (unknown and dead count with them)."""
    return (f"još {n} {'poziv' if n % 10 == 1 and n % 100 != 11 else 'poziva'} na tokene koji danas vrijede ispod "
            "30.000 $, nisu prošli provjeru ili još nisu provjereni")


def info(mint, p=None):
    """(symbol, name) of a token from midcap.db / tokenstranice.db, (None, None) when neither knows it."""
    p = p or paths()
    sym = name = None
    con = _ro(p.get("midcap"))
    if con is not None:
        try:
            r = _q(con, "SELECT symbol FROM tokens WHERE mint = ?", (mint,))
            sym = r[0][0] if r else None
        finally:
            con.close()
    con = _ro(p.get("tokenstranice"))
    if con is not None:
        try:
            r = _q(con, "SELECT symbol, name FROM pages WHERE mint = ?", (mint,))
            if r:
                sym, name = sym or r[0][0], r[0][1]
        finally:
            con.close()
    return sym, name
