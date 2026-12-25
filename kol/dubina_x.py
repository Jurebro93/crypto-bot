"""14.12. (val 2, x-dubina; audit proposal 9, approved 8.12.): the X accounts that are read "in depth".

One rule, decided once a week, stored in kol.db:
  A  an account with enough measured first calls in the last 30 days (the public leaderboard's own rows and bar);
  B  an account that posts about tokens of the deep set (kvaliteta/dubina.py) on several days and several tokens;
  P  an account somebody follows in the app (the real-money account's follows always, the other players' while
     places last).
Members are read in every timeline round (kol/collect.timeline_handles), everybody else once a week. An account that
stops passing leaves after two weekly decisions in a row and comes back by itself when it passes again. Nothing is
removed from any table: leaving is a status with a reason.

The weekly decision (`odluci`) is computed and stored from the first night; the timeline list follows it only from
`primijeni_od` (`u_dubini` returns None before that date, so every reader keeps today's list).

Only run_kol.py writes kol.db; both tables are created here, by `odluci`. Module-level imports are the standard
library only: everything heavier is imported inside `odluci`, when a decision is due.
"""
import datetime as dt
import heapq
import json
import sqlite3
import time

PREFIX = "dubina X: "
TZ = "Europe/Zagreb"
DEFAULT = {"ukljuceno": True, "primijeni_od": "2026-12-23", "dani": 30, "min_token_dana": 3, "min_tokena": 2,
           "najmanje": 100, "cilj": 120, "najvise": 150, "promasaja": 2,
           "min_procitanih_dana": 0, "dan_poziva": 20,   # 25.12.: see procitanih_dana (0 = the check is off)
           "moc_duboki_prvi": False}   # 21.12.: read by veliki/moc.duboki_prvi (the token search order), not here
U_DUBINI, TJEDNO = "u_dubini", "tjedno"
PRATI, PRVI_POZIVI, DUBOKI_TOKENI, JEZGRA = "prati", "prvi_pozivi", "duboki_tokeni", "jezgra"   # kod: why in
ISPOD_PRAGA, BOT = "ispod_praga", "bot"                                                          # kod: why out
SCHEMA = ("""CREATE TABLE IF NOT EXISTS dubina_x (handle TEXT PRIMARY KEY, x TEXT, status TEXT NOT NULL, kod TEXT,
    razlog TEXT, rang INTEGER, n_prvih INTEGER, n_duboki INTEGER, promasaja INTEGER DEFAULT 0, od_ts INTEGER,
    do_ts INTEGER, puta INTEGER DEFAULT 1, odluka_ts INTEGER)""",
          """CREATE TABLE IF NOT EXISTS dubina_x_odluke (odluka_ts INTEGER PRIMARY KEY, tjedan TEXT, u_dubini INTEGER,
    usli INTEGER, izasli INTEGER, data TEXT)""")
_STUPCI = ("handle", "x", "status", "kod", "razlog", "rang", "n_prvih", "n_duboki", "promasaja", "od_ts", "do_ts",
           "puta", "odluka_ts")
KV = "dubina_x"
KV_POKUSAJ = "dubina_x_pokusaj"   # when a decision last failed or was postponed after its reads
POKUSAJ_H = 6                     # ... and for how long the night rounds then leave it alone (one attempt a night)


def config(cfg):
    return {**DEFAULT, **((cfg or {}).get("dubina_x") or {})}


def _lokalno(now):
    from zoneinfo import ZoneInfo
    return dt.datetime.fromtimestamp(int(now), ZoneInfo(TZ))


def tjedan(now):
    """ISO year-week of `now` in Europe/Zagreb, e.g. '2026-W51'."""
    y, w, _d = _lokalno(now).isocalendar()
    return f"{y}-W{w:02d}"


def _reci(log, tekst):
    try:
        (log or print)(PREFIX + tekst)
    except Exception:  # noqa: BLE001 - a log line never takes the job down
        pass


def _int(v):
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def na_snazi(cfg, now=None):
    """True when the switch is on and `primijeni_od` (Europe/Zagreb) is reached. No database read, never raises.
    The daily ceiling of the timeline job hangs on this alone, so a round that cannot read the list (u_dubini
    None) still spends under it."""
    try:
        c = config(cfg)
        if not c.get("ukljuceno"):
            return False
        od = c.get("primijeni_od")
        try:   # only 'YYYY-MM-DD'; no date, unreadable date: not applied
            od = dt.date.fromisoformat(od) if isinstance(od, str) and len(od) == 10 else None
        except ValueError:
            od = None
        return od is not None and _lokalno(now or time.time()).date() >= od
    except Exception:  # noqa: BLE001
        return False


def u_dubini(con, cfg, now=None, log=None):
    """The members in `rang` order, each in the spelling stored at decision time; None = the list is not in force
    (switched off, before `primijeni_od`, no table, no members, too few members): the caller keeps today's list.
    One small SELECT, never raises."""
    try:
        c = config(cfg)
        if not na_snazi(cfg, now):
            return None
        try:
            out = [x or h for h, x in con.execute(
                "SELECT handle, x FROM dubina_x WHERE status = ? ORDER BY rang, handle", (U_DUBINI,))]
        except sqlite3.Error as e:
            if "no such table" not in str(e):   # no decision yet is quiet; a table that cannot be read is not
                _reci(log, f"popis nije pročitan ({type(e).__name__}: {str(e)[:120]}), popis kao dosad")
            return None
        if not out:
            return None
        if len(out) < int(c.get("najmanje") or 0) // 2:   # a broken decision must not shrink the collection
            _reci(log, f"premalo članova ({len(out)}), popis kao dosad")
            return None
        return out
    except Exception:  # noqa: BLE001 - a reader of the list never falls because of this module
        return None


def skup(path=None, svi=False):
    """[{handle, x, status, kod, razlog, rang, n_prvih, n_duboki, promasaja, od_ts, do_ts, puta, odluka_ts}] of the
    members (svi=True: also the accounts that left), read-only. [] = no decision yet, no file, or any error.
    `kod` and `razlog` are internal: a page renders its own words and never prints them."""
    try:
        from kol import store
        con = store.ro(path)
        if con is None:
            return []
        try:
            gdje = "" if svi else f"WHERE status = '{U_DUBINI}' "
            return [dict(zip(_STUPCI, r)) for r in con.execute(
                f"SELECT {', '.join(_STUPCI)} FROM dubina_x {gdje}ORDER BY status != '{U_DUBINI}', rang, handle")]
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return []


def _komadi(xs, n=500):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def _x(h):
    return bool(h) and not h.startswith(("w:", "tg:"))


def token_dana(con, mints, now, days, moc_path=None):
    """{handle (lowercase): [token_days, tokens, posts, x]} over the last `days`: posts about deep-set tokens from
    kol.db calls and from the token search (moc.db, read-only, skipped when the file is missing). A token-day is
    (token, UTC day). x = the first spelling seen. Bots are the caller's business."""
    mints = [m for m in mints if m]
    if not mints:
        return {}
    since = int(now - days * 86400)
    dani, n, x = {}, {}, {}

    def dodaj(h, tok, ts):
        if not _x(h) or ts is None:
            return
        low = h.lower()
        dani.setdefault(low, set()).add((tok, int(ts) // 86400))
        n[low] = n.get(low, 0) + 1
        x.setdefault(low, h)

    for dio in _komadi(mints):
        cur = con.execute(
            "SELECT handle, token, ts FROM calls WHERE kind = 'call' AND ts >= ? AND handle NOT LIKE 'w:%' "
            f"AND handle NOT LIKE 'tg:%' AND token IN ({','.join('?' * len(dio))})", [since] + dio)
        for h, tok, ts in cur:
            dodaj(h, tok, ts)
    try:
        import os
        from veliki import moc
        p = moc.db_path(moc_path)
        if os.path.exists(p) and os.path.getsize(p):
            mcon = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=10)
            try:
                skupm = set(mints)
                for h, tok, ts in mcon.execute("SELECT handle, token, ts FROM posts WHERE ts >= ?", (since,)):
                    if tok in skupm:
                        dodaj(h, tok, ts)
            finally:
                mcon.close()
    except Exception:  # noqa: BLE001 - no token search database: kol.db alone decides
        pass
    return {h: [len(s), len({t for t, _d in s}), n[h], x[h]] for h, s in dani.items()}


def _stanje(con):
    try:
        row = con.execute("SELECT value FROM kv WHERE key = ?", (KV,)).fetchone()
        st = json.loads(row[0]) if row else {}
        return st if isinstance(st, dict) else {}
    except (sqlite3.Error, ValueError, TypeError):
        return {}


def _duboki():
    """(mints, newest odluka_ts) of the deep set of tokens; ((), 0) when there is none or on any error."""
    try:
        from kvaliteta import dubina
        rows = dubina.skup()
        return tuple(r["mint"] for r in rows), max([int(r.get("odluka_ts") or 0) for r in rows] or [0])
    except Exception:  # noqa: BLE001
        return (), 0


def _pracenje():
    """(X handles the real-money account follows, X handles any player follows), lowercase -> spelling."""
    try:
        from league import copy as _copy
        from trade import settings as _settings
        svi = {h.lower(): h for h in _copy.followed_handles() if _x(h)}
        pravi = {h.lower(): h for h in _copy.followed_handles(_settings.LEAGUE_USER) if _x(h)}
        return pravi, svi
    except Exception:  # noqa: BLE001 - no league.db: nobody is followed
        return {}, {}


def _razlog(kod, a, b, najmanje):
    if kod == PRVI_POZIVI:
        return f"{a} izmjerenih prvih poziva u 30 dana"
    if kod == DUBOKI_TOKENI:
        return f"{b[0]} token-dana objava o {b[1]} tokena iz dubokog skupa"
    if kod == PRATI:
        return "prati ga korisnik aplikacije"
    return f"dopuna do {najmanje} računa po dosadašnjem poretku"


def odluci(con, cfg, now=None, log=None, duboki=None, prati=None, javi_nije=False):
    """The weekly decision. Due when the ISO week (Europe/Zagreb) differs from the stored one or the deep set of
    tokens was decided again since. Returns the summary dict, or None when not due / postponed / failed (the stored
    set stays in force). Reads first, then every write and one commit; never raises.
    duboki = (mints, odluka_ts) and prati = ({real-money follows}, {all follows}) are for tests."""
    try:
        return _odluci(con, cfg, int(now or time.time()), log, duboki, prati, javi_nije)
    except Exception as e:  # noqa: BLE001
        try:
            con.rollback()
        except Exception:  # noqa: BLE001
            pass
        _pokusaj(con, int(now or time.time()))
        _reci(log, f"odluka nije uspjela ({type(e).__name__}: {str(e)[:160]}), sve ostaje kao dosad")
        return None


def _pokusaj(con, now):
    """Remember a failed or postponed attempt, so the other rounds of the same night do not repeat its reads."""
    try:
        con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (KV_POKUSAJ, str(int(now))))
        con.commit()
    except Exception:  # noqa: BLE001
        pass


def procitanih_dana(con, now, dani, najmanje):
    """25.12.: on how many of the last `dani` days the timelines were really read: days with at least `najmanje` calls
    found by them. From 19.12. the X source was gone, and an account nobody could read looks exactly like one that
    stopped passing: two such weekly decisions in a row would have taken it out."""
    return con.execute("SELECT COUNT(*) FROM (SELECT ts / 86400 FROM calls WHERE source = 'kol_timeline' AND ts >= ? "
                       "AND ts < ? GROUP BY ts / 86400 HAVING COUNT(*) >= ?)",
                       (now - int(dani) * 86400, now, int(najmanje))).fetchone()[0]


def _odluci(con, cfg, now, log, duboki, prati, javi_nije):
    c = config(cfg)
    if not c.get("ukljuceno"):   # the switch stops the weekly decision too; the stored set and the tables stay
        if javi_nije:
            _reci(log, "isključeno (dubina_x.ukljuceno), odluka se ne računa")
        return None
    mints, d_ts = duboki if duboki is not None else _duboki()
    mints, d_ts = tuple(mints), _int(d_ts)
    tj, st = tjedan(now), _stanje(con)
    isti_tjedan = st.get("tjedan") == tj
    if isti_tjedan and d_ts <= _int(st.get("dubina_odluka_ts")):
        if javi_nije:
            _reci(log, f"nije na redu (odluka tjedna {tj} postoji)")
        return None
    if not mints:
        _reci(log, "odluka odgođena (duboki skup tokena je prazan), sve ostaje kao dosad")
        return None
    if not javi_nije:   # a failed or postponed attempt is not repeated in every round of the night
        try:
            row = con.execute("SELECT value FROM kv WHERE key = ?", (KV_POKUSAJ,)).fetchone()
        except sqlite3.Error:
            row = None
        if row and 0 <= now - _int(row[0]) < POKUSAJ_H * 3600:
            return None

    treba = int(c.get("min_procitanih_dana") or 0)
    if treba:
        n = procitanih_dana(con, now, c["dani"], c["dan_poziva"])
        if n < treba:
            _reci(log, f"odluka odgođena (objave su čitane {n} od zadnjih {c['dani']} dana, treba {treba}), sve ostaje "
                       "kao dosad")
            _pokusaj(con, now)
            return None

    # ---- reads ----
    from ui import kolprati, kolstats
    from kol import collect, discover
    try:
        stari = {r[0]: dict(zip(_STUPCI, r)) for r in con.execute(f"SELECT {', '.join(_STUPCI)} FROM dubina_x")}
    except sqlite3.OperationalError:   # first decision: no table yet
        stari = {}
    prije = {h for h, r in stari.items() if r["status"] == U_DUBINI}
    a, pis = {}, {}   # criterion A: measured first calls per account; pis: a spelling per lowercase handle
    for h, v in kolprati.rows(con, now).items():
        if _x(h):
            a[h.lower()] = a.get(h.lower(), 0) + len(v)
            pis.setdefault(h.lower(), h)
    if not a and any(stari[h]["kod"] == PRVI_POZIVI for h in prije):
        _reci(log, "odluka odgođena (nema izmjerenih prvih poziva za čitanje), sve ostaje kao dosad")
        _pokusaj(con, now)
        return None
    b = token_dana(con, mints, now, c["dani"])
    for h, v in b.items():
        pis.setdefault(h, v[3])
    pravi, svi = prati if prati is not None else _pracenje()
    pravi = {h.lower(): h for h in pravi if _x(h)}
    svi = {h.lower(): h for h in svi if _x(h)}
    svi.update(pravi)
    for h, v in svi.items():
        pis.setdefault(h, v)
    botovi = {h.lower() for (h,) in con.execute("SELECT handle FROM kols WHERE COALESCE(bot, 0) = 1") if h}

    def prolazi_a(h):
        return a.get(h, 0) >= kolstats.MIN_CLEAN

    def prolazi_b(h):
        v = b.get(h)
        return bool(v) and v[0] >= c["min_token_dana"] and v[1] >= c["min_tokena"]

    def kod_za(h):   # the rule a present member passes, None when none
        if h in pravi:
            return PRATI
        if prolazi_a(h):
            return PRVI_POZIVI
        if prolazi_b(h):
            return DUBOKI_TOKENI
        return PRATI if h in svi else None

    novi, izasli, ceka = {}, {}, 0   # novi: handle -> [kod, promasaja], in no particular order
    for h in prije:
        r = stari[h]
        if h in botovi:   # a flagged bot leaves at once
            izasli[h] = (BOT, "označen kao bot", r["promasaja"] or 0)
        elif r["kod"] == JEZGRA:
            if isti_tjedan:   # a second decision in the same ISO week: nobody leaves, padding included
                novi[h] = [kod_za(h) or JEZGRA, 0]
            continue      # otherwise padding is decided again below
        else:
            k = kod_za(h)
            if k:
                novi[h] = [k, 0]
                continue
            p = (r["promasaja"] or 0) + (0 if isti_tjedan else 1)   # at most one miss per ISO week
            if p >= c["promasaja"] and not isti_tjedan:
                izasli[h] = (ISPOD_PRAGA, "dvije odluke zaredom ispod pravila; provjerava se tjedno i vraća se sam "
                                          "kad opet prođe", p)
            else:
                novi[h] = [r["kod"], p]
                ceka += 1
    for h in sorted(pravi):                                              # (a) real-money follows: always
        if h not in novi and h not in botovi:
            novi[h] = [PRATI, 0]
    for h in sorted((h for h in a if prolazi_a(h)), key=lambda h: (-a[h], h)):   # (b) measured first calls
        if len(novi) >= c["najvise"]:
            break
        if h not in novi and h not in botovi:
            novi[h] = [PRVI_POZIVI, 0]
    for h in sorted((h for h in b if prolazi_b(h)), key=lambda h: (-b[h][0], -b[h][1], -b[h][2], h)):   # (c)
        if len(novi) >= c["cilj"]:
            break
        if h not in novi and h not in botovi:
            novi[h] = [DUBOKI_TOKENI, 0]
    izvan = 0
    for h in sorted(svi, key=lambda h: (-a.get(h, 0), h)):               # (d) the other players' follows
        if h in novi or h in botovi:
            continue
        if len(novi) >= c["najvise"]:
            izvan += 1
        else:
            novi[h] = [PRATI, 0]
    # one pass over kols: the spelling X uses for the members, and (e) padding to `najmanje` on the way. Nothing but
    # the members' spellings and the `fali` best candidates is kept: `hrpa` is a min-heap of (key, lowercase handle,
    # spelling), `u_hrpi` its accounts, so two spellings of one account take one place (the better key)
    spell = {}
    rug = {h.lower() for h in discover.ruggers(con)}
    fali = max(0, c["najmanje"] - len(novi))
    hrpa, u_hrpi = [], {}
    for h, score, stats, bot in con.execute("SELECT handle, score, stats, COALESCE(bot, 0) FROM kols"):
        if not h:
            continue
        low = h.lower()
        if low in novi:
            spell.setdefault(low, h)
            continue
        # an account that leaves in this decision (two misses, bot) is not padded back in the same decision
        if (not fali or score is None or bot or not _x(h) or low in rug or low in botovi or low in izasli):
            continue
        kljuc = (collect._lower(stats, score), h)
        if low in u_hrpi:
            if kljuc > u_hrpi[low]:
                hrpa = [(kljuc, low, h) if e[1] == low else e for e in hrpa]
                heapq.heapify(hrpa)
                u_hrpi[low] = kljuc
        elif len(hrpa) < fali:
            heapq.heappush(hrpa, (kljuc, low, h))
            u_hrpi[low] = kljuc
        elif kljuc > hrpa[0][0]:
            del u_hrpi[heapq.heapreplace(hrpa, (kljuc, low, h))[1]]
            u_hrpi[low] = kljuc
    for _kljuc, low, h in sorted(hrpa, reverse=True):
        novi[low] = [JEZGRA, 0]
        spell[low] = h
    for h in prije:   # padding that is no longer needed
        if h not in novi and h not in izasli:
            izasli[h] = (ISPOD_PRAGA, "dopuna više nije potrebna; provjerava se tjedno", stari[h]["promasaja"] or 0)
    t = dict((cfg or {}).get("timeline") or {}, **((cfg or {}).get("timeline_twapi") or {}))
    tjedno_m = 0   # how many accounts of the timeline's candidate list are outside depth
    for (h,) in con.execute(
            "SELECT k.handle FROM kols k JOIN calls c ON c.handle = k.handle AND c.kind = 'call' "
            "WHERE k.handle NOT LIKE 'tg:%' AND k.handle NOT LIKE 'w:%' AND COALESCE(k.bot, 0) = 0 "
            "GROUP BY k.handle HAVING COUNT(DISTINCT c.token) >= ? OR MAX(COALESCE(k.followers, 0)) >= ?",
            (t.get("min_calls", 1), t.get("min_followers", 0))):
        if h and h.lower() not in novi:
            tjedno_m += 1

    red = {PRATI: 0, PRVI_POZIVI: 1, DUBOKI_TOKENI: 2, JEZGRA: 4}
    poredak = sorted(novi, key=lambda h: (
        (0 if h in pravi else 3) if novi[h][0] == PRATI else red.get(novi[h][0], 5),
        -a.get(h, 0), -(b.get(h) or [0])[0], h))
    usli = [h for h in poredak if h not in prije]
    po_kodu = {}
    for h in poredak:
        po_kodu[novi[h][0]] = po_kodu.get(novi[h][0], 0) + 1

    # ---- writes, one commit ----
    for ddl in SCHEMA:
        con.execute(ddl)
    for rang, h in enumerate(poredak, 1):
        kod, p = novi[h]
        bb = b.get(h) or [0, 0, 0]
        raz = stari[h]["razlog"] if (p and h in stari) else _razlog(kod, a.get(h, 0), bb, c["najmanje"])
        x = spell.get(h) or pis.get(h) or (stari.get(h) or {}).get("x") or h
        if h in prije:
            con.execute("UPDATE dubina_x SET x = ?, kod = ?, razlog = ?, rang = ?, n_prvih = ?, n_duboki = ?, "
                        "promasaja = ?, odluka_ts = ? WHERE handle = ?", (x, kod, raz, rang, a.get(h, 0), bb[0], p, now, h))
        elif h in stari:   # a returning account
            con.execute("UPDATE dubina_x SET x = ?, status = ?, kod = ?, razlog = ?, rang = ?, n_prvih = ?, "
                        "n_duboki = ?, promasaja = 0, od_ts = ?, puta = COALESCE(puta, 1) + 1, odluka_ts = ? "
                        "WHERE handle = ?", (x, U_DUBINI, kod, raz, rang, a.get(h, 0), bb[0], now, now, h))
        else:
            con.execute("INSERT INTO dubina_x (handle, x, status, kod, razlog, rang, n_prvih, n_duboki, promasaja, "
                        "od_ts, do_ts, puta, odluka_ts) VALUES (?,?,?,?,?,?,?,?,0,?,NULL,1,?)",
                        (h, x, U_DUBINI, kod, raz, rang, a.get(h, 0), bb[0], now, now))
    for h, (kod, raz, p) in izasli.items():
        con.execute("UPDATE dubina_x SET status = ?, kod = ?, razlog = ?, rang = NULL, n_prvih = ?, n_duboki = ?, "
                    "promasaja = ?, do_ts = ?, odluka_ts = ? WHERE handle = ?",
                    (TJEDNO, kod, raz, a.get(h, 0), (b.get(h) or [0])[0], p, now, now, h))
    out = {"tjedan": tj, "u_dubini": len(poredak), "po_kodu": po_kodu, "usli": len(usli), "izasli": len(izasli),
           "ceka": ceka, "duboki_tokena": len(mints), "tjedno": tjedno_m, "pracenih_izvan": izvan}
    con.execute("INSERT OR REPLACE INTO dubina_x_odluke (odluka_ts, tjedan, u_dubini, usli, izasli, data) "
                "VALUES (?,?,?,?,?,?)", (now, tj, len(poredak), len(usli), len(izasli),
                                         json.dumps(out, ensure_ascii=False)))
    con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (KV, json.dumps({"tjedan": tj, "odluka_ts": now, "dubina_odluka_ts": int(d_ts or 0)})))
    con.commit()
    _reci(log, f"tjedna odluka {tj}: {len(poredak)} u dubini (prati {po_kodu.get(PRATI, 0)}, prvi pozivi "
               f"{po_kodu.get(PRVI_POZIVI, 0)}, duboki tokeni {po_kodu.get(DUBOKI_TOKENI, 0)}, dopuna "
               f"{po_kodu.get(JEZGRA, 0)}), ušlo {len(usli)}, izašlo {len(izasli)}, {ceka} na čekanju; duboki skup "
               f"{len(mints)} tokena; tjedno se provjerava {tjedno_m} računa, praćenih izvan dubine {izvan}")
    return out
