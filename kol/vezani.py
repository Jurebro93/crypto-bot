"""Webhook seats tied to the deep set (val 2, helius-webhook; prijedlog 8, vlasnik 8.12.2026. „Odobravam sve prijedloge”,
14.12. „Napravi val 2”): the swaps of the deep set's tokens (kvaliteta/dubina.skup) get a long copy, every followed
wallet gets its tie to a token of the deep set, and (only behind a switch) the Helius webhook follows chain.dubina.mjesta
wallets instead of chain.max_wallets, the tied ones first.

Switches (kol/config.json chain.dubina; a missing block = DEFAULT):
  on         false: nothing here runs; the night and the webhook list are as before this module.
  kolicina   false (ships OFF): the night step never adds the token_amount column. true: the next night step adds it
             (hype.db chain_trades, additive) and from then every swap keeps its token amount. After that, code with a
             positional six-value insert can no longer write the table (kol/chainwatch.upisi must stay).
  kopija     false (ships OFF; 21.12., 1-HW-B1): the night step neither creates nor fills chain_trades_dugo, so the
             public coin page (wallets/potoken and the chart markers read that table as soon as it exists) shows
             exactly what it shows today; the ties are then read from the live table (at most its KEEP_DAYS, so a
             tie lasts 14 days instead of veza_d). true: step 2 below runs; a token's first copy starts at the live
             table's first row, so about two weeks later the page's 30-day wallet count starts covering more than
             14 days (a user-visible change: turn it on together with the news entry). Turned off again: the table
             stays as it is (nothing is removed) and the next turn-on copies the gap the live table still holds.
  primijeni  false (ships OFF): kol/chainwatch.wanted returns exactly the list it returned before and reads nothing
             here; the night step only RECORDS what the seat list would be (a trial, kv wh_mjesta proba true, one log
             line with counts). true: the seat rule is applied.

  noc()      the night step (kol/rotacija.night, run_kol cmd_rotacija, 01-06; no paid call, once per kopija_gap_h):
             1. the column, when `kolicina`;
             2. (only with `kopija`) chain_trades -> chain_trades_dugo for every token that is or was in the deep set (the live table keeps
                KEEP_DAYS; wallets/potoken reads both): day by day, the last kopija_dana days again (a late amount),
                a token new in the set from the live table's first row;
             3. kol.db wh_veza: the tie of a wallet to a CURRENT member it traded in the last veza_d days (read
                from the long copy, without `kopija` from the live table);
             4. the trial list while `primijeni` is off.
             The deep set is read here only, once a night; the day reads the night's ties (kol.db), never dubina.db.
  odabir()   kol/chainwatch.wanted: None = switched off / no ties / ties older than veze_max_h / any doubt: the caller
             returns exactly the list it returned before. Else at most `mjesta` wallets, all of them out of the list the
             old rule gives at chain.max_wallets seats (nobody enters that was not followed before), in that list's
             order: who must sit (followed in the league, pinned, proven twice), the tied ones, then the old rule's own
             mix for the seats left.
  korisni()  kol/rotacija.useful: while the seat rule is applied, a tie is a useful buy (a tied wallet is not parked).
             Not applied = switched off (the next night step marks the stored record a trial again) or the ties are
             older than veze_max_h.

Nothing is removed from any table here: the module only adds rows and fills empty fields. A wallet without a seat is
listed in kol.db kv wh_mjesta with the reason; it is back by itself when it gets a tie or a seat frees up."""
import json
import os
import sqlite3
import time

D = 86400
DEFAULT = {"on": True, "kolicina": False, "kopija": False, "primijeni": False, "mjesta": 300, "veza_d": 30, "veze_max_h": 48,
           "kopija_dana": 2, "kopija_gap_h": 20, "samo_vezani": False}
RAZLOG = "bez veze s tokenom dubokog skupa"
STUPCI = "sig, wallet, mint, side, ts, sol, token_amount"
DUGO = """
CREATE TABLE IF NOT EXISTS chain_trades_dugo (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, sol REAL,
    token_amount REAL, PRIMARY KEY (sig, mint));
CREATE INDEX IF NOT EXISTS chain_trades_dugo_mint ON chain_trades_dugo (mint, ts);
CREATE INDEX IF NOT EXISTS chain_trades_dugo_kol ON chain_trades_dugo (ts) WHERE token_amount IS NOT NULL;
"""
VEZA = """
CREATE TABLE IF NOT EXISTS wh_veza (wallet TEXT PRIMARY KEY, mint TEXT, src TEXT, ts INTEGER, n INTEGER,
    updated INTEGER) WITHOUT ROWID;
"""
KOPIJA = ("INSERT INTO chain_trades_dugo ({s}) SELECT {t} FROM chain_trades WHERE ts >= ? AND ts < ? AND mint IN ({q}) "
          "ON CONFLICT (sig, mint) DO UPDATE SET token_amount = COALESCE(chain_trades_dugo.token_amount, "
          "excluded.token_amount), sol = COALESCE(chain_trades_dugo.sol, excluded.sol) WHERE "
          "(chain_trades_dugo.token_amount IS NULL AND excluded.token_amount IS NOT NULL) OR "
          "(chain_trades_dugo.sol IS NULL AND excluded.sol IS NOT NULL)")
# the trial line's groups, in the order a pool wallet is counted (the first it belongs to) ...
# (21.12.: "demo kopija" is counted last before "ostali", so the seven groups of the brief are counted exactly as
# specified and a wallet on both demo lists is a "demo insajderi" wallet; the added group only splits "ostali")
SKUPINE = ("liga", "dokazani", "demo insajderi", "insider_copy", "zamjene", "KOL ljestvice", "demo kopija", "ostali")
# ... and the order they are printed in
ISPIS = ("demo insajderi", "insider_copy", "KOL ljestvice", "zamjene", "ostali", "demo kopija", "dokazani", "liga")


def config(cfg=None):
    return dict(DEFAULT, **((cfg or {}).get("dubina") or {}))


def _skup(svi=False):
    """The deep set's rows; [] = none yet, the package is not there, or any error (then nothing changes)."""
    try:
        from kvaliteta import dubina
        return list(dubina.skup(svi=svi) or [])
    except Exception:  # noqa: BLE001
        return []


def _kv(con, key):
    try:
        row = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        v = json.loads(row[0]) if row else {}
        return v if isinstance(v, dict) else {}
    except (sqlite3.Error, ValueError, TypeError):
        return {}


def _chunks(xs, n=200):
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


# ---------- the night step ------------------------------------------------------------------------------------------

def kopiraj(h, c, now, mints, st):
    """Step 2 of noc() on an open hype.db connection. -> (new rows, rows before)."""
    from kol import chainwatch
    h.executescript(DUGO)
    has = chainwatch.ima_kolicinu(h)
    sql = KOPIJA.format(s=STUPCI, t=STUPCI if has else STUPCI.replace("token_amount", "NULL"), q="{q}")
    known = set(st.get("mintovi") or [])
    prvi = h.execute("SELECT MIN(ts) FROM chain_trades").fetchone()[0]
    before = h.execute("SELECT COUNT(*) FROM chain_trades_dugo").fetchone()[0]
    if prvi is not None:
        od = max(int(prvi), int(st.get("do") or 0) - int(c["kopija_dana"]) * D)
        for ms, lo in (([m for m in mints if m not in known], int(prvi)), ([m for m in mints if m in known], od)):
            while ms and lo <= now:
                for part in _chunks(ms):
                    h.execute(sql.format(q=",".join("?" * len(part))), (lo, lo + D, *part))
                h.commit()   # a day at a time: the webhook's writer never waits long
                lo += D
    return h.execute("SELECT COUNT(*) FROM chain_trades_dugo").fetchone()[0] - before, before


def povezi(con, h, c, now, clanovi, tablica="chain_trades_dugo"):
    """Step 3 of noc(): wh_veza for the wallets that traded a current member in the last veza_d days (the wallet's
    latest member token). hype.db only; `tablica` is the long copy, or the live table while `kopija` is off.
    -> how many wallets."""
    if tablica not in ("chain_trades_dugo", "chain_trades"):
        raise ValueError(tablica)
    con.executescript(VEZA)
    best = {}
    for part in _chunks(sorted(clanovi)):
        for w, m, ts, n in h.execute(f"SELECT wallet, mint, MAX(ts), COUNT(*) FROM {tablica} WHERE mint IN "
                                     f"({','.join('?' * len(part))}) AND ts >= ? GROUP BY wallet, mint",
                                     (*part, int(now) - int(c["veza_d"]) * D)):
            if w and (w not in best or ts > best[w][1]):
                best[w] = (m, int(ts), int(n))
    con.executemany("INSERT INTO wh_veza VALUES (?,?,?,?,?,?) ON CONFLICT (wallet) DO UPDATE SET mint = excluded.mint, "
                    "src = excluded.src, ts = excluded.ts, n = excluded.n, updated = excluded.updated",
                    [(w, m, "webhook", ts, n, int(now)) for w, (m, ts, n) in best.items()])
    return len(best)


def _vrati_probu(con):
    """21.12.: the seat rule was applied once and is switched off now: the stored record (kv wh_mjesta, proba false) is
    marked as a trial again, contents unchanged, so the weekly rotation (korisni) and the daily line stop treating it
    as applied even when no trial writes a new record. One small write, nothing removed; never fatal."""
    try:
        old = _kv(con, "wh_mjesta")
        if old and old.get("proba") is False:
            con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_mjesta', ?)", (json.dumps(dict(old, proba=True)),))
            con.commit()
    except sqlite3.Error:
        pass


def noc(con, cfg=None, now=None, p=None, log=print, force=False):
    """The night step. Any sqlite3.Error goes to the caller (rotacija.night logs it; everything stays as yesterday)."""
    from kol import chainwatch, rotacija
    c = config(cfg)
    if not c.get("on"):
        _vrati_probu(con)
        return {"status": "iskljuceno"}
    if not force and not rotacija.night_ok(now):   # the column and the first copy never run by day
        return {"status": "izvan_noci"}
    if not c.get("primijeni"):
        _vrati_probu(con)
    now = int(now or time.time())
    p = p or rotacija.paths()
    st = _kv(con, "wh_dugo")
    if not force and now - max(int(st.get("ts") or 0), int(st.get("pokusaj") or 0)) < float(c["kopija_gap_h"]) * 3600:
        return {"status": "nije_na_redu"}
    hype = p.get("hype")
    if not hype or not os.path.exists(hype):   # the night step never creates hype.db
        return {"status": "nema_baze"}
    h = sqlite3.connect(hype, timeout=60)
    try:
        chainwatch._create(h)
        if c.get("kolicina"):
            added = chainwatch.dodaj_kolicinu(h, log)
            h.commit()
            if added:
                log("dugo: stupac količine dodan, od sada svaki swap čuva količinu tokena")
        svi = _skup(svi=True)
        mints = sorted({r["mint"] for r in svi if r.get("mint") and r.get("status") in ("u_skupu", "izvan")})
        clanovi = {r["mint"] for r in svi if r.get("mint") and r.get("status") == "u_skupu"}
        if not clanovi:   # the try is remembered (one line a night), the last good step's ts stays as it was
            # 21.12.: after a good step an empty read is most likely one unreadable read of the deep set (_skup turns
            # any error into []): try again in an hour, in the same night, so the ties do not grow older than
            # veze_max_h and the webhook list does not flip to the old rule and back (two paid edits)
            kad = now - int(float(c["kopija_gap_h"]) * 3600) + 3600 if st.get("ts") else now
            con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_dugo', ?)", (json.dumps(dict(st, pokusaj=kad)),))
            con.commit()
            log("dugo: dubokog skupa još nema, ništa se ne kopira i webhook ostaje po dosadašnjem pravilu")
            return {"status": "nema_skupa"}
        kop = bool(c.get("kopija"))
        if kop:
            novih, prije = kopiraj(h, c, now, mints, st)
        else:   # 21.12. (1-HW-B1): no long table is created or filled, so no page that reads it changes
            novih, prije = 0, int(st.get("redaka") or 0)
        veza = povezi(con, h, c, now, clanovi, "chain_trades_dugo" if kop else "chain_trades")
    finally:
        h.close()
    # without the copy `do` and `mintovi` stay as the last copy left them: the first night with `kopija` then takes
    # every token from the live table's first row (a new one) or from the last copied day (a known one)
    con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_dugo', ?)",
                (json.dumps({"ts": now, "do": now if kop else int(st.get("do") or 0),
                             "mintovi": mints if kop else list(st.get("mintovi") or []), "clanova": len(clanovi),
                             "redaka": prije + novih, "veza": veza, "kopija": kop}),))
    con.commit()
    if kop:
        log(f"dugo: +{novih} redaka (ukupno {prije + novih}, {len(mints)} tokena); veze s dubokim skupom: {veza} "
            "novčanika (trgovali tokenom skupa)")
    else:
        log(f"dugo: duga kopija je isključena, ništa se ne kopira; veze s dubokim skupom iz žive tablice: {veza} "
            "novčanika (trgovali tokenom skupa)")
    out = {"status": "ok", "novih": novih, "ukupno": prije + novih, "veza": veza}
    if not c.get("primijeni"):   # the trial: what the seat list would be; recorded, never applied, never fatal
        try:
            out["proba"] = proba(con, cfg, now, p, log)
        except Exception as e:  # noqa: BLE001
            log(f"chain: proba mjesta nije uspjela ({type(e).__name__}: {e}), ništa se ne mijenja")
    return out


def proba(con, cfg, now, p=None, log=print):
    """One trial run of the seat rule through chainwatch.wanted itself (so the plan brake and every screen are the
    real ones). kv wh_mjesta gets proba true; kv chain_hook and the webhook are not touched. -> the record or None."""
    from kol import chainwatch
    if not cfg or not cfg.get("max_wallets"):
        return None
    chainwatch.wanted(con, cfg, (p or {}).get("wallets"), now, _proba=True)
    rec = _kv(con, "wh_mjesta")
    if rec.get("proba") and int(rec.get("ts_racun") or 0) == int(now):
        log(linija(rec))
        return rec
    # 21.12.: no record of this night = nothing to try OR the record could not be written (a busy kol.db); the line
    # claims neither
    log("chain: mjesta (duboki skup, PROBA, nije primijenjeno): noćas nema zapisa probe (nije bilo što probati ili "
        "zapis nije uspio), popis ostaje po dosadašnjem pravilu")
    return None


# ---------- the readers (kol.db only) -------------------------------------------------------------------------------

def veze(con, c, now):
    """{wallet: (mint, src)} of the last night step, None when there is none or it is older than veze_max_h."""
    st = _kv(con, "wh_dugo")
    if not st.get("ts") or int(now) - int(st["ts"]) > float(c["veze_max_h"]) * 3600:
        return None
    try:
        return {w: (m, s) for w, m, s in con.execute("SELECT wallet, mint, src FROM wh_veza WHERE updated >= ?",
                                                     (int(st["ts"]),))}
    except sqlite3.Error:
        return None


def _liga():
    from league import store as lstore
    if not os.path.exists(lstore.DB):
        return set()
    lc = sqlite3.connect(f"file:{lstore.DB}?mode=ro", uri=True, timeout=5)
    try:
        return {t for (t,) in lc.execute("SELECT DISTINCT target FROM follows WHERE kind='wallet' AND active=1")}
    finally:
        lc.close()


def _izvori(con, cfg, wallet_db):
    """{group: set of wallets} for the groups of SKUPINE; each source on its own, unreadable = empty."""
    def dokazani():
        from wallets import dokazani as _dok
        return _dok.current(wallet_db)

    def kopija():
        from wallets import kopija_demo as _kd
        return _kd.kop_wallets()

    def insajderi():
        from insajderi import live as _i2
        return _i2.webhook_wallets()

    def precall():
        from kol import precall as _pre
        return _pre.webhook_wallets()

    def zamjene():
        from kol import rotacija
        return rotacija.webhook_view(con)[1]

    def ljestvice():
        return [w for (w,) in con.execute("SELECT wallet FROM kol_ids")]
    out = {}
    for name, fn in (("liga", _liga), ("dokazani", dokazani), ("demo insajderi", insajderi), ("insider_copy", precall),
                     ("zamjene", zamjene), ("KOL ljestvice", ljestvice), ("demo kopija", kopija)):
        try:
            out[name] = set(fn() or [])
        except Exception:  # noqa: BLE001
            out[name] = set()
    return out


def _obavezni(con, cfg, izv):
    """Wallets that keep their seat whatever their tie: followed by a player (league.db), pinned by the owner, proven
    twice (wallets/dokazani; the real-trade page and the fast path treat them like the owner's follows)."""
    out = set(izv["liga"]) | set(izv["dokazani"])
    try:
        from kol import rotacija
        out |= set(rotacija.pinned(con, rotacija.config(cfg)[0]))
    except Exception:  # noqa: BLE001
        pass
    return out


def odabir(lista, con, cfg, cap, now=None, log=print, wallet_db=None, proba=False):
    """lista(n, tiho=False): the old rule's list at n seats. -> the new list in the pool's order, or None = the caller
    returns its own list. Never raises. With `primijeni` off and no trial it returns before it reads anything."""
    try:
        c = config(cfg)
        if not c.get("on") or not (c.get("primijeni") or proba):
            return None
        now = int(now or time.time())
        mjesta, bazen_n = min(int(cap), int(c["mjesta"])), int(cfg["max_wallets"])
        if mjesta <= 0 or bazen_n <= mjesta:
            return None
        v = veze(con, c, now)
        if not v:
            return None
        bazen = lista(bazen_n, proba)   # the trial is silent (one hygiene line a round belongs to the real list)
        if not bazen:
            return None
        izv = _izvori(con, cfg, wallet_db)
        must = _obavezni(con, cfg, izv)
        u_bazenu, sjede, n = set(bazen), set(), {"obavezni": 0, "vezani": 0, "popuna": 0}

        def add(ws, what):
            for w in ws:
                if len(sjede) >= mjesta:
                    break
                if w in u_bazenu and w not in sjede:
                    sjede.add(w)
                    n[what] += 1
        add([w for w in bazen if w in must], "obavezni")
        add([w for w in bazen if w in v], "vezani")
        if not c.get("samo_vezani") and len(sjede) < mjesta:
            add(lista(mjesta - len(sjede), True), "popuna")   # the old rule's own mix of groups for the seats left
            add(bazen, "popuna")                              # and its order for what that mix left empty
        if not sjede:
            return None
        out = [w for w in bazen if w in sjede]   # the pool's order: live/pumpportal takes the first 200 in list order
        _zapamti(con, now, bazen, out, n, izv, bool(proba), log)
        return out
    except Exception:  # noqa: BLE001 - any doubt = the old list
        return None


def _skupine(bazen, sjede, izv):
    """{group: [in the pool, without a seat]}: every pool wallet counted once, in the first group it belongs to."""
    out = {name: [0, 0] for name in SKUPINE}
    for w in bazen:
        name = next((g for g in SKUPINE[:-1] if w in izv.get(g, ())), "ostali")
        out[name][0] += 1
        if w not in sjede:
            out[name][1] += 1
    return out


def linija(rec):
    """The seats line: counts only, never an address."""
    n, sk = rec.get("n") or {}, rec.get("skupine") or {}
    bez = len(rec.get("wallets") or [])
    kako = "duboki skup, PROBA, nije primijenjeno" if rec.get("proba") else "duboki skup"
    dijelovi = ", ".join(f"{g} {(sk.get(g) or [0, 0])[1]}/{(sk.get(g) or [0, 0])[0]}" for g in ISPIS)
    return (f"chain: mjesta {rec.get('mjesta', 0)} ({kako}): obavezni {n.get('obavezni', 0)}, vezani {n.get('vezani', 0)}, "
            f"popuna {n.get('popuna', 0)}; bez mjesta {bez} od {bez + int(rec.get('mjesta') or 0)}: {dijelovi} "
            "(ništa se ne briše)")


def _zapamti(con, now, bazen, out, n, izv, je_proba, log=print):
    """kol.db kv wh_mjesta: who has no seat and why. Rewritten only when wallets, n, skupine or proba changed (a trial
    also stamps its run); never raises and never waits (a busy or read-only kol.db = no write, the list still goes)."""
    sjede = set(out)
    izvan = sorted(w for w in bazen if w not in sjede)
    sk = _skupine(bazen, sjede, izv)
    old = _kv(con, "wh_mjesta")
    isto = (old.get("wallets") == izvan and old.get("n") == n and old.get("skupine") == sk
            and bool(old.get("proba")) == je_proba and old.get("mjesta") == len(out))
    if isto and not je_proba:
        return
    rec = {"ts": int(old.get("ts") or now) if isto else now, "proba": je_proba, "mjesta": len(out), "n": n, "skupine": sk,
           "razlog": RAZLOG, "wallets": izvan}
    if je_proba:
        rec["ts_racun"] = now   # when the trial was last computed (ts = when its content last changed)
    cekanje, bio = None, con.in_transaction
    try:
        cekanje = con.execute("PRAGMA busy_timeout").fetchone()[0]
        con.execute("PRAGMA busy_timeout = 0")
        con.execute("INSERT OR REPLACE INTO kv VALUES ('wh_mjesta', ?)", (json.dumps(rec),))
        con.commit()
    except sqlite3.Error:
        # 21.12.: a skipped write leaves nothing open on the caller's connection (an open transaction here would
        # make its next write fail at once and, in rollback-journal mode, hold the other writer's commit)
        if not bio:
            try:
                con.rollback()
            except sqlite3.Error:
                pass
        return
    finally:
        if cekanje is not None:
            try:
                con.execute(f"PRAGMA busy_timeout = {int(cekanje)}")
            except sqlite3.Error:
                pass
    if not je_proba and log:   # the trial's line is printed by proba(), once a night
        log(linija(rec))


def _stanje(p):
    """(ts of the last night step, kv wh_mjesta) read-only through rotacija._q (an unreadable kol.db = SourceError)."""
    from kol import rotacija
    out = []
    for key in ("wh_dugo", "wh_mjesta"):
        row = rotacija._q(p.get("kol"), "SELECT value FROM kv WHERE key = ?", (key,))
        try:
            v = json.loads(row[0][0]) if row else {}
        except (ValueError, TypeError):
            v = {}
        out.append(v if isinstance(v, dict) else {})
    return int(out[0].get("ts") or 0), out[1]


def korisni(p, wallets, since, now=None, cfg=None):
    """{wallet: reason} of `wallets` with a tie from the last night step, not older than `since` (kol/rotacija.useful).
    Only while the seat rule is APPLIED (kv wh_mjesta written by a real list, proba false): with `primijeni` off the
    weekly rotation judges exactly as before. Raises rotacija.SourceError when kol.db cannot be read."""
    from kol import rotacija
    if not wallets:
        return {}
    run, mj = _stanje(p)
    if not run or not mj or mj.get("proba") is not False:
        return {}
    # 21.12.: ties older than veze_max_h = the list has gone back to the old rule (veze() gives None), so the
    # rotation judges as before too
    if int(now or time.time()) - run > float(config(cfg)["veze_max_h"]) * 3600:
        return {}
    rows = rotacija._q_in(p.get("kol"), "SELECT wallet FROM wh_veza WHERE updated >= ? AND ts >= ? AND wallet IN ({in})",
                          wallets, (run, int(since)))
    return {w: "trgovao tokenom dubokog skupa" for (w,) in rows}


def izvjestaj(con, now, cfg=None):
    """Dict for kol/rotacija.report (an open read-only kol.db connection), {} without a night step."""
    c = config(cfg)
    d, m = _kv(con, "wh_dugo"), _kv(con, "wh_mjesta")
    if not d.get("ts"):
        return {}
    staro = int(now) - int(d["ts"]) > float(c["veze_max_h"]) * 3600
    if m and m.get("proba") is False and staro:   # (switched off: noc marks the record a trial again, see _vrati_probu)
        return {"zastarjelo": True}
    if staro:
        return {}
    out = {"redaka": int(d.get("redaka") or 0), "kopija": bool(d.get("kopija", True))}
    if m:
        out.update(proba=bool(m.get("proba")), n=m.get("n") or {}, bez=len(m.get("wallets") or []),
                   skupine=m.get("skupine") or {})
    return out


def izvjestaj_linija(m):
    if not m:
        return ""
    if m.get("zastarjelo"):
        return "; veze s dubokim skupom zastarjele, webhook po dosadašnjem pravilu"
    s = ""
    if "n" in m:
        n = m["n"]
        s += (f"; mjesta po dubokom skupu{' (proba)' if m.get('proba') else ''}: obavezni {n.get('obavezni', 0)}, vezani "
              f"{n.get('vezani', 0)}, popuna {n.get('popuna', 0)}, bez mjesta {m.get('bez', 0)}")
    if not m.get("kopija", True):   # 21.12.: the copy switch is off, the long table is not filled
        return s + "; duga kopija isključena"
    return s + f"; duga kopija {m.get('redaka', 0)} redaka"
