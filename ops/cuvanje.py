"""Keep a small daily copy of what the clean-ups remove (25.12.2026.; owner's rule: collected data is never deleted).

Four clean-ups removed rows for good. Each of them now calls its saver here FIRST and removes only the rows whose copy
is in cuvanje.db:

  clean-up                            removes                                   what stays here, for ever
  holderi/store.prune (45 days)       snap, profile, xbal                       holderi_d: a token's last snapshot of the
                                                                                day (shares by kind and by exchange, the
                                                                                top 20 owners, market cap, supply, source);
                                                                                burze_d: the exchange wallets' last balance
                                                                                of the day
  veliki/midcap.prune (30 days out)   candles of tokens that left the list      svijece_d: their daily candles (a day
                                                                                without one is put together from the
                                                                                hourly or the 15-minute ones)
  makrosit/collect.tick (40 days)     Hyperliquid whales                        kitovi_d: one row a coin a day WITH the
                                                                                number of accounts read; kitovi_top: the
                                                                                day's largest positions
  ops/prune.kol (30 days silent)      accounts nobody measured and their calls  pozivi_x: account, token, day, kind, the
                                                                                value then (token 0 = the call had no token);
                                                                                racuni_x: the account, a row each time it
                                                                                went silent

Rules: rows are only ever added (a repeated save changes nothing; only a candle of an unfinished day is completed, and a
late call raises the count of its account, token, day and kind). The
copy is committed before anything is removed; when it cannot be written (locked, full disk) nothing is removed and the
next run tries again. Small batches, each its own short transaction, so no other writer waits. No network.

Size (measured on made-up full days, exchange balances included): 300 midcaps 0.22 MB a day (80 MB a year), at the cap
of 600 midcaps 0.46 MB a day (170 MB a year); candles about 70 bytes each, so 200 days of a dropped token 14 kB; whales
about 5 kB a day (2 MB a year); calls about 150 bytes each, a few thousand in all. The daily line prints the real size.

cuvanje.db: CUVANJE_DB, else next to the database being cleaned (start.sh puts them all on the persistent disk).
Mints, wallets and account names are written once (adr) and pointed to by number. Read it with sqlite3 mode=ro.
"""
import json
import os
import sqlite3
import time

D = 86400
PREFIX = "čuvanje: "
BATCH = 100            # token-days / tokens in one transaction
MAX_DAYS_RUN = 3000    # token-days one pass saves at most; the rest waits for the next pass
MAX_TOKENS_RUN = 200   # dropped tokens one pass saves at most
# holderi_d and burze_d keep a rowid on purpose: their wide rows are then written one after another (full pages)
SCHEMA = """
CREATE TABLE IF NOT EXISTS adr (id INTEGER PRIMARY KEY, a TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS holderi_d (token INTEGER, dan INTEGER, ts INTEGER, izvor TEXT, mcap REAL, ponuda REAL,
    udjeli TEXT, top TEXT, PRIMARY KEY (token, dan));
CREATE TABLE IF NOT EXISTS burze_d (token INTEGER, dan INTEGER, stanja TEXT, PRIMARY KEY (token, dan));
CREATE TABLE IF NOT EXISTS svijece_d (token INTEGER, ts INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL,
    PRIMARY KEY (token, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kitovi_d (coin TEXT, dan INTEGER, ts INTEGER, racuna INTEGER, long_usd REAL, short_usd REAL,
    n_long INTEGER, n_short INTEGER, cijena REAL, likvidacije TEXT, PRIMARY KEY (coin, dan)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kitovi_top (dan INTEGER PRIMARY KEY, ts INTEGER, racuna INTEGER, pozicija INTEGER, top TEXT);
CREATE TABLE IF NOT EXISTS pozivi_x (racun INTEGER, token INTEGER, dan INTEGER, vrsta TEXT, ts INTEGER, n INTEGER,
    mcap REAL, cijena REAL, objava TEXT, PRIMARY KEY (racun, token, dan, vrsta)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS racuni_x (racun INTEGER, ime TEXT, pratitelja INTEGER, prvi INTEGER, zadnji INTEGER,
    PRIMARY KEY (racun, zadnji));
CREATE TABLE IF NOT EXISTS dnevnik (spremac TEXT, dan INTEGER, spremljeno INTEGER, ocisceno INTEGER, ceka INTEGER,
    javljeno INTEGER DEFAULT 0, PRIMARY KEY (spremac, dan)) WITHOUT ROWID;
"""
KLASE = {"lp": "l", "burn": "b", "exchange": "e", "team": "t", "insider": "i", "whale": "w", "normal": "n"}   # in holderi_d.top
SAVERS = {"holderi": "holderi", "midcap": "dnevne svijeće ispalih tokena", "kitovi": "Hyperliquid kitovi",
          "pozivi": "pozivi tihih X računa"}


# ---------- the database ----------------------------------------------------------------------------------------------

def main_file(con):
    """The real path of a connection's main database file, None for one in memory."""
    for _i, name, path in con.execute("PRAGMA database_list"):
        if name == "main":
            return os.path.realpath(path) if path else None
    return None


def db_path(beside=None):
    """CUVANJE_DB, else next to the database `beside` (its real folder), else DATA_DIR, else the project folder."""
    if os.environ.get("CUVANJE_DB"):
        return os.environ["CUVANJE_DB"]
    if beside:
        return os.path.join(os.path.dirname(os.path.realpath(beside)), "cuvanje.db")
    data = os.environ.get("DATA_DIR")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(data if data and os.path.isdir(data) else root, "cuvanje.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def _beside(src):
    """The archive that belongs to the source connection; a source in memory has none (nothing is removed then)."""
    f = main_file(src)
    if not f and not os.environ.get("CUVANJE_DB"):
        raise sqlite3.OperationalError("izvor je u memoriji, nema kamo spremiti")
    return connect(db_path(f))


def _ids(out, texts):
    """{text: number} of addresses / names, new ones added."""
    texts = list({t for t in texts if t})
    got = {}
    for i in range(0, len(texts), 400):
        part = texts[i:i + 400]
        out.executemany("INSERT OR IGNORE INTO adr (a) VALUES (?)", [(t,) for t in part])
        got.update(out.execute(f"SELECT a, id FROM adr WHERE a IN ({','.join('?' * len(part))})", part))
    return got


def _r(x, n):
    return None if x is None else round(float(x), n)


def _dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def _load(s):
    try:
        d = json.loads(s or "{}")
    except (ValueError, TypeError):
        return {}
    return d if isinstance(d, dict) else {}


# ---------- the daily line ---------------------------------------------------------------------------------------------

def zapisi(out, saver, now, saved=0, cleaned=0, waiting=0, log=print):
    """Add one run's counts to today's row and print the line of the last finished day once: ONE line a day a saver."""
    day = int(now) // D
    out.execute("INSERT INTO dnevnik (spremac, dan, spremljeno, ocisceno, ceka) VALUES (?,?,?,?,?) ON CONFLICT "
                "(spremac, dan) DO UPDATE SET spremljeno = spremljeno + excluded.spremljeno, ocisceno = ocisceno + "
                "excluded.ocisceno, ceka = excluded.ceka", (saver, day, int(saved), int(cleaned), int(waiting)))
    old = out.execute("SELECT dan, spremljeno, ocisceno, ceka FROM dnevnik WHERE spremac = ? AND dan < ? AND "
                      "javljeno = 0 ORDER BY dan DESC LIMIT 1", (saver, day)).fetchone()
    if old:
        out.execute("UPDATE dnevnik SET javljeno = 1 WHERE spremac = ? AND dan < ?", (saver, day))
    out.commit()
    if old and log:
        f = main_file(out)
        mb = os.path.getsize(f) / 1e6 if f and os.path.exists(f) else 0
        n = (lambda x: f"{int(x or 0):,}".replace(",", "."))
        log(f"{PREFIX}{SAVERS.get(saver, saver)} {time.strftime('%d.%m.', time.gmtime(old[0] * D))}: spremljeno "
            f"{n(old[1])} redaka, zatim očišćeno {n(old[2])}, čeka {n(old[3])}; cuvanje.db {mb:.1f} MB")


def _failed(saver, e, log):
    if log:
        log(f"{PREFIX}{SAVERS.get(saver, saver)}: spremanje nije uspjelo ({type(e).__name__}: {str(e)[:80]}), "
            "ništa se ne čisti, idući prolaz pokušava opet")


# ---------- holderi.db -------------------------------------------------------------------------------------------------

def _holder_day(con, mint, lo, hi):
    """(profile row, snap rows, {wallet: (amount, pct)}) of the token's last snapshot in [lo, hi)."""
    prof = con.execute("SELECT ts, mcap, src, data FROM profile WHERE mint = ? AND ts >= ? AND ts < ? ORDER BY ts DESC "
                       "LIMIT 1", (mint, lo, hi)).fetchone()
    sts = con.execute("SELECT MAX(ts) FROM snap WHERE mint = ? AND ts >= ? AND ts < ?", (mint, lo, hi)).fetchone()[0]
    rows = con.execute("SELECT owner, amount, pct, cls FROM snap WHERE mint = ? AND ts = ? ORDER BY rank",
                       (mint, sts)).fetchall() if sts is not None else []
    return prof, sts, rows


def _save_holder_days(con, out, pairs):
    """Copy the (mint, day) pairs; -> rows written (committed)."""
    got, texts = [], set()
    for mint, day in pairs:
        lo = day * D
        prof, sts, rows = _holder_day(con, mint, lo, lo + D)
        data = _load(prof[3]) if prof else {}
        texts.add(mint)
        texts.add(data.get("creator"))
        texts.update(r[0] for r in rows)
        got.append((mint, day, prof, sts, rows, data))
    ids = _ids(out, texts)
    vals = []
    for mint, day, prof, sts, rows, data in got:
        if not prof and not rows:
            continue
        supply = next((a / p * 100 for _o, a, p, _c in rows if a and p), None)
        sh = {"vrste": {k: v for k, v in (data.get("shares") or {}).items() if v}, "burze": data.get("exchanges") or {},
              "n": data.get("n")}
        if data.get("creator"):
            sh["tvorac"] = ids.get(data["creator"])
        vals.append((ids[mint], day, prof[0] if prof else sts, prof[2] if prof else None, prof[1] if prof else None,
                     float(f"{supply:.7g}") if supply else None, _dump(sh) if prof else None,
                     _dump([[ids.get(o), _r(p, 3), KLASE.get(c, c)] for o, _a, p, c in rows])))
    out.executemany("INSERT OR IGNORE INTO holderi_d VALUES (?,?,?,?,?,?,?,?)", vals)
    out.commit()
    return len(vals)


def _save_exchange_days(out, by_pair):
    """by_pair: {(mint, day): [(wallet, amount, pct)]}, the last reading of each wallet that day."""
    ids = _ids(out, {m for m, _d in by_pair} | {r[0] for rows in by_pair.values() for r in rows})
    vals = [(ids[m], d, _dump([[ids[w], p] if p is not None else [ids[w], None, a] for w, a, p in rows]))
            for (m, d), rows in by_pair.items()]
    out.executemany("INSERT OR IGNORE INTO burze_d VALUES (?,?,?)", vals)
    out.commit()
    return len(vals)


def _have(out, table, pairs):
    """The pairs (mint, day) whose copy is in the archive, read back after the commit."""
    ids = dict(out.execute(f"SELECT a, id FROM adr WHERE a IN ({','.join('?' * len({m for m, _ in pairs}))})",
                           sorted({m for m, _ in pairs}))) if pairs else {}
    return [(m, d) for m, d in pairs if m in ids and out.execute(
        f"SELECT 1 FROM {table} WHERE token = ? AND dan = ?", (ids[m], d)).fetchone()]


def holderi(con, now, keep_days, log=print, limit=MAX_DAYS_RUN):
    """Save, then remove, the whole days older than keep_days of snap / profile / xbal (con = holderi.db, writable).
    Only whole days, so a day's last snapshot is really its last. -> {"spremljeno", "ocisceno", "ceka"}, None when the
    copy could not be written (nothing was removed after that point)."""
    con.commit()   # the caller's own work is not held open while the copy is written
    edge = int(now) // D - int(keep_days)
    done = con.execute("SELECT v FROM kv WHERE k = 'cuvanje_dan'").fetchone()
    if done and int(json.loads(done[0]) or 0) >= edge:
        return {"spremljeno": 0, "ocisceno": 0, "ceka": 0}   # once a day: the scan below reads the whole table
    n = {"spremljeno": 0, "ocisceno": 0, "ceka": 0}
    out = None
    try:
        out = _beside(con)
        days = con.execute("SELECT mint, ts / 86400 d FROM profile WHERE ts < ? UNION SELECT mint, ts / 86400 FROM snap "
                           "WHERE ts < ? ORDER BY d, mint", (edge * D, edge * D)).fetchall()
        for i in range(0, min(len(days), limit), BATCH):
            part = days[i:min(i + BATCH, limit)]
            n["spremljeno"] += _save_holder_days(con, out, part)
            for m, d in _have(out, "holderi_d", part):
                for t in ("snap", "profile"):
                    n["ocisceno"] += con.execute(f"DELETE FROM {t} WHERE mint = ? AND ts >= ? AND ts < ?",
                                                 (m, d * D, d * D + D)).rowcount
            con.commit()
        # the exchange wallets' balances, a day at a time (xbal's key starts with the wallet)
        xdays = [r[0] for r in con.execute("SELECT DISTINCT ts / 86400 FROM xbal WHERE ts < ? ORDER BY 1", (edge * D,))]
        for d in xdays:
            by = {}
            for w, m, a, p, _ts in con.execute(
                    "SELECT wallet, mint, amount, pct, MAX(ts) FROM xbal WHERE ts >= ? AND ts < ? GROUP BY wallet, mint",
                    (d * D, d * D + D)):
                by.setdefault((m, d), []).append((w, a, p))
            n["spremljeno"] += _save_exchange_days(out, by)
            pairs = sorted(by)
            for i in range(0, len(pairs), 400):
                part = pairs[i:i + 400]
                ok = _have(out, "burze_d", part)
                n["ocisceno"] += con.executemany("DELETE FROM xbal WHERE wallet = ? AND mint = ? AND ts >= ? AND ts < ?",
                                                 [(w, m, d * D, d * D + D) for m, _d in ok for w, _a, _p in by[(m, d)]]
                                                 ).rowcount if ok else 0
                con.commit()
        n["ceka"] = con.execute("SELECT (SELECT COUNT(*) FROM profile WHERE ts < ?) + (SELECT COUNT(*) FROM snap WHERE "
                                "ts < ?) + (SELECT COUNT(*) FROM xbal WHERE ts < ?)", (edge * D,) * 3).fetchone()[0]
        if not n["ceka"]:
            con.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('cuvanje_dan', ?)", (json.dumps(edge),))
        con.commit()
        zapisi(out, "holderi", now, log=log, saved=n["spremljeno"], cleaned=n["ocisceno"], waiting=n["ceka"])
        return n
    except (sqlite3.Error, OSError) as e:
        con.rollback()
        _failed("holderi", e, log)
        return None
    finally:
        if out is not None:
            out.close()


# ---------- midcap.db --------------------------------------------------------------------------------------------------

def _daily(con, mint):
    """The daily candles (ts, o, h, l, c, v) of a token; a day that has none is put together from its hourly candles,
    without those from the 15-minute ones."""
    days = {}
    for t in ("c1d", "c1h", "c15"):
        part = {}
        for ts, o, h, lo, c, v in con.execute(f"SELECT ts, o, h, l, c, v FROM {t} WHERE token = ? ORDER BY ts", (mint,)):
            d = ts // D
            if d in days:
                continue
            if t == "c1d":
                part.setdefault(d, []).append((ts, o, h, lo, c, v))
            elif d not in part:
                part[d] = [(d * D, o, h, lo, c, v)]
            else:
                x = part[d][0]
                part[d] = [(x[0], x[1], max((y for y in (x[2], h) if y is not None), default=None),
                            min((y for y in (x[3], lo) if y is not None), default=None), c, (x[5] or 0) + (v or 0))]
        days.update(part)
    return [r for d in sorted(days) for r in days[d]]


def midcap(con, mints, now, log=print, limit=MAX_TOKENS_RUN):
    """Save the daily candles of the tokens the clean-up is about to clear. -> the set of mints whose candles (all
    three tables) may go: every day is in the archive, or there was none. The caller removes only those."""
    con.commit()
    may, todo = set(), []
    for m in mints:
        if any(con.execute(f"SELECT 1 FROM {t} WHERE token = ? LIMIT 1", (m,)).fetchone() for t in ("c1d", "c1h", "c15")):
            todo.append(m)
        else:
            may.add(m)
    saved, out = 0, None
    try:
        out = _beside(con)
        for m in todo[:limit]:
            rows = _daily(con, m)
            tid = _ids(out, [m])[m]
            # a candle read before its day was over is completed by a later, fuller one; nothing else ever changes
            out.executemany("INSERT INTO svijece_d VALUES (?,?,?,?,?,?,?) ON CONFLICT (token, ts) DO UPDATE SET "
                            "o = excluded.o, h = excluded.h, l = excluded.l, c = excluded.c, v = excluded.v WHERE "
                            "excluded.v > svijece_d.v", [(tid, *r) for r in rows])
            out.commit()
            have = {ts for (ts,) in out.execute("SELECT ts FROM svijece_d WHERE token = ?", (tid,))}
            if all(r[0] in have for r in rows):
                may.add(m)
                saved += len(rows)
        zapisi(out, "midcap", now, saved=saved, cleaned=saved, waiting=len(set(todo) - may), log=log)
    except (sqlite3.Error, OSError) as e:
        _failed("midcap", e, log)
    finally:
        if out is not None:
            out.close()
    return may


# ---------- makro_sit.db -----------------------------------------------------------------------------------------------

KIT_KEYS = ("long_usd", "short_usd", "n_long", "n_short", "mark")


def _slim(x):
    if isinstance(x, dict):
        return {k: _slim(v) for k, v in x.items()}
    return float(f"{x:.6g}") if isinstance(x, float) else x


def kitovi(con, now, keep_days, log=print):
    """Save, then remove, the whale snapshots of whole days older than keep_days (con = makro_sit.db, writable): the
    last good one of each day. A failed reading holds nothing and just goes. -> days waiting (None = not saved)."""
    con.commit()
    edge = (int(now) // D - int(keep_days)) * D
    out, n, gone = None, 0, 0
    try:
        out = _beside(con)
        days = [r[0] for r in con.execute("SELECT DISTINCT ts / 86400 FROM snap WHERE src = 'hl_kitovi' AND ts < ? "
                                          "ORDER BY 1", (edge,))]
        for d in days:
            ok = True
            for ts, data in con.execute("SELECT ts, data FROM snap WHERE src = 'hl_kitovi' AND ok = 1 AND ts >= ? AND "
                                        "ts < ? ORDER BY ts DESC", (d * D, d * D + D)).fetchall():
                x = _load(data)
                if not x.get("coins") and not x.get("top"):
                    continue   # an empty reading: the one before it
                acc = x.get("n_accounts")
                out.executemany("INSERT OR IGNORE INTO kitovi_d VALUES (?,?,?,?,?,?,?,?,?,?)", [
                    (coin, d, ts, acc, *(_slim(v.get(k)) for k in KIT_KEYS),
                     _dump(_slim({k: w for k, w in v.items() if k not in KIT_KEYS})))
                    for coin, v in (x.get("coins") or {}).items()])
                out.execute("INSERT OR IGNORE INTO kitovi_top VALUES (?,?,?,?,?)",
                            (d, ts, acc, x.get("n_pos"), _dump(_slim(x.get("top") or []))))
                out.commit()
                ok = out.execute("SELECT 1 FROM kitovi_top WHERE dan = ?", (d,)).fetchone() is not None
                n += len(x.get("coins") or {}) + 1
                break
            if ok:
                gone += con.execute("DELETE FROM snap WHERE src = 'hl_kitovi' AND ts >= ? AND ts < ?",
                                    (d * D, d * D + D)).rowcount
                con.commit()
        left = con.execute("SELECT COUNT(DISTINCT ts / 86400) FROM snap WHERE src = 'hl_kitovi' AND ts < ?",
                           (edge,)).fetchone()[0]
        zapisi(out, "kitovi", now, saved=n, cleaned=gone, waiting=left, log=log)
        return left
    except (sqlite3.Error, OSError) as e:
        con.rollback()
        _failed("kitovi", e, log)
        return None
    finally:
        if out is not None:
            out.close()


# ---------- kol.db ------------------------------------------------------------------------------------------------------

def pozivi(con, handles, now, log=print):
    """Save the calls (one row an account, token, day and kind: the first call, how many, the first known value) and
    the accounts the clean-up is about to remove. -> {handle that may go: rowids of its saved calls}. Call it for a small
    batch, and remove only those rows: the collector may add a call in the meantime."""
    con.commit()
    may, out, rowids = {}, None, {}
    handles = [h for h in handles if h]
    if not handles:
        return may
    q = ",".join("?" * len(handles))
    try:
        out = _beside(con)
        calls = {}
        for rid, h, tok, ts, kind, mc, px, tid in con.execute(
                "SELECT rowid, handle, token, ts, kind, mcap0, p0, tweet_id FROM calls WHERE "
                f"handle IN ({q}) ORDER BY ts", handles):
            rowids.setdefault(h, []).append(rid)
            k = (h, tok or "", int(ts or 0) // D, kind or "")
            c = calls.get(k)
            if c is None:
                calls[k] = [ts, 1, mc, px, tid]
            else:
                c[1] += 1
                if c[2] is None and c[3] is None:
                    c[2], c[3] = mc, px
        acc = con.execute("SELECT handle, name, followers, first_seen, COALESCE(last_seen, first_seen, 0) FROM kols "
                          f"WHERE handle IN ({q})", handles).fetchall()
        ids = _ids(out, set(handles) | {k[1] for k in calls})
        out.executemany("INSERT OR IGNORE INTO racuni_x VALUES (?,?,?,?,?)", [(ids[a[0]], *a[1:]) for a in acc])
        # an account found again after it went silent may bring one more call of a day already saved: it is counted. The
        # same first call means the same calls once more (the last removal did not go through), so nothing is added
        out.executemany("INSERT INTO pozivi_x VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT (racun, token, dan, vrsta) DO UPDATE SET "
                        "n = CASE WHEN excluded.objava IS objava AND excluded.ts IS ts THEN MAX(n, excluded.n) "
                        "ELSE n + excluded.n END, mcap = COALESCE(mcap, excluded.mcap), cijena = COALESCE(cijena, "
                        "excluded.cijena), ts = MIN(ts, excluded.ts), objava = CASE WHEN excluded.ts < ts THEN "
                        "excluded.objava ELSE objava END",
                        [(ids[h], ids.get(tok, 0), d, kind, *c) for (h, tok, d, kind), c in calls.items()])
        out.commit()
        n_acc = {}
        for h, *_k in calls:
            n_acc[h] = n_acc.get(h, 0) + 1
        for h in handles:
            k = out.execute("SELECT COUNT(*) FROM pozivi_x WHERE racun = ?", (ids[h],)).fetchone()[0]
            if k >= n_acc.get(h, 0):
                may[h] = rowids.get(h, [])
        saved = len(calls) + len(acc)
        gone = sum(c[1] for (h, *_k), c in calls.items() if h in may) + sum(1 for a in acc if a[0] in may)
        zapisi(out, "pozivi", now, saved=saved, cleaned=gone, waiting=len(set(handles) - set(may)), log=log)
    except (sqlite3.Error, OSError) as e:
        _failed("pozivi", e, log)
        return {}
    finally:
        if out is not None:
            out.close()
    return may
