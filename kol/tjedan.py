"""21.12.2026 (značajke, svjedodzba): what a token cost 7 days after an influencer's first call.

The report card on an influencer's profile (ui/svjedodzba.py) says what happened 1 hour, 1 day and 7 days after each of
the account's first calls. The first two are measured by kol/measure.py; this night job adds the third, for the same
calls every public number counts (ui/kolstats.CLEAN, one call per account and token), into its own small file
`svjedodzba.db` next to kol.db:

  call7(handle, token, ts, r7d, stanje, pool, tries, dalje_ts)
    ts      the post that was measured (the account's first clean call on the token);
    stanje  'ok'            r7d = hourly close at the 7-day mark / price at the call - 1;
            'bez_trgovanja' almost nobody traded the token in the day before the mark (no price to sell at);
            'bez_cijene'    no candles for that moment (asked again up to 3 times, 3 days apart).

Rules:
  - free GeckoTerminal only: the job's name is in event_calendar/http.CG_NEVER, so no call can go to the paid key;
  - kol.db is opened read-only and never written; nothing is deleted anywhere;
  - 01-06 Zagreb only, ends by 05:30, gives way to kol/measure (waits while the host is reserved or cooling);
  - at most SVJEDODZBA_7D_NOC GeckoTerminal requests a night (default 100; 0 = the job does nothing);
  - per-handle indexed reads, no whole-table sort, so it does not need the heavy lock;
  - a silent stored pool does not prove that the token was not traded (kol/measure resolves `tokens.pair` once):
    before 'bez_trgovanja' or 'bez_cijene' is written, the token's other pool is read with the same rule.

    python kol/tjedan.py job      # the night pass
    python kol/tjedan.py popis    # per account: clean calls older than 9 days, rows, covered yes/no
"""
import os
import sqlite3
import sys
import time

if __name__ == "__main__":   # run as a file: the repo root on the path, not kol/
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path = [_ROOT] + [p for p in sys.path if os.path.abspath(p or ".") != os.path.dirname(os.path.abspath(__file__))]

H = 3600
DAN = 86400
D7 = 7 * DAN
COVER_S = 9 * DAN        # a call older than this must have a row before the account's card is shown
LIMIT = 1000             # hourly candles in one answer (about 41 days)
NOC_DEFAULT = 100        # GeckoTerminal requests a night
MIN_VOL_DAN = 100.0      # $ traded in the day before the mark; under it the token counts as not traded. Internal,
#                          never shown; to be checked against the first night's log ("ispod minimuma")
TRIES = 3                # nights a call without candles is asked again
DALJE_S = 3 * DAN        # ... this far apart
NONE_STOP = 3            # busy answers in a row that end the night
WAIT_S = 30              # sleep while kol/measure holds the host
JOB = "svjedodzba"       # event_calendar/http.CG_NEVER: never the paid key
# the 8 accounts whose profiles are in the sitemap: measured first, so their cards are complete first
PRVI = ("GGMCRYPTO", "EarlyChad_", "AlphaPulsevw", "SOLORACLE8s", "CommunityPaull", "coinwingscn", "JEREMYhboo",
        "TortillasTown")

SCHEMA = """
CREATE TABLE IF NOT EXISTS call7 (handle TEXT, token TEXT, ts INTEGER, r7d REAL, stanje TEXT, pool TEXT,
    tries INTEGER DEFAULT 0, dalje_ts INTEGER, PRIMARY KEY (handle, token));
CREATE INDEX IF NOT EXISTS call7_token ON call7 (token);
"""


def db_path():
    """svjedodzba.db in the directory of kol.db (the persistent disk in production). The place is read at call time,
    as ui/public._kol_db does, so a page and the job always mean the same directory."""
    from kol import store
    return os.path.join(os.path.dirname(os.path.abspath(os.environ.get("KOL_DB") or store.DB)), "svjedodzba.db")


def connect(path=None):
    """The job's own file, created on first use."""
    con = sqlite3.connect(path or db_path(), timeout=60)
    con.executescript(SCHEMA)
    con.commit()
    return con


def kol_ro(path=None):
    """kol.db read-only (the job never writes it). None when the file is missing."""
    from kol import store
    path = os.path.abspath(path or os.environ.get("KOL_DB") or store.DB)
    if not os.path.exists(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=60)


def cap():
    try:
        return max(0, int(os.environ.get("SVJEDODZBA_7D_NOC", str(NOC_DEFAULT)).strip() or NOC_DEFAULT))
    except ValueError:
        return NOC_DEFAULT


# ---------- the rule for one call -------------------------------------------------------------------------------------

def ocijeni(candles, mark, p0, limit=LIMIT):
    """(stanje, r7d) of one call from hourly candles [(start, o, h, l, c, v)] (oldest first).
    A candle's time is its START; usable candles closed at or before the mark (start + 1 h <= mark), so the open candle
    and everything later is never read. 'ponovi' = a full answer that does not reach back to the day before the mark
    (nothing may be written; the call needs its own request)."""
    if not candles:
        return "bez_cijene", None
    if len(candles) >= limit and candles[0][0] > mark - DAN:
        return "ponovi", None
    usable = [c for c in candles if c[0] + H <= mark]
    if not usable:
        return "bez_cijene", None
    day = [c for c in usable if c[0] >= mark - DAN]
    if day and sum(float(c[5] or 0) for c in day) >= MIN_VOL_DAN and p0:
        return "ok", day[-1][4] / p0 - 1
    return "bez_trgovanja", None


def _fills_24h(candles, ts):
    """True when the same candles hold a close for the day after the call (counted in the log only, stored nowhere)."""
    return any(c[0] >= ts and c[0] + H <= ts + DAN for c in candles or ())


# ---------- the work list ---------------------------------------------------------------------------------------------

def x_handles(con, end):
    """[(handle, call rows)] of the X accounts with a call before `end`, most rows first: no Telegram channels, no
    wallet pseudo-accounts, no alert bots. An index-only read of calls_handle."""
    from ui import kolstats as KS
    bots = KS._bots(con)
    rows = con.execute("SELECT handle, COUNT(*) FROM calls WHERE ts < ? GROUP BY handle", (int(end),)).fetchall()
    out = [(h, n) for h, n in rows
           if h and not h.startswith("tg:") and not h.startswith("w:") and h not in bots]
    return sorted(out, key=lambda r: (-r[1], r[0]))


def clean_old(con, handle, end):
    """The account's clean first calls with ts < end, oldest first: [dict(token, ts, p0, r24h, source)]. The SAME
    definition as every public number (ui/kolstats.source + CLEAN): one indexed read of this handle's rows."""
    from ui import kolstats as KS
    rows = con.execute(f"""SELECT token, ts, p0, r24h, source FROM {KS.source(("c.p0", "c.r24h"), handle=True)}
                           WHERE {KS.CLEAN} ORDER BY ts""", (int(end), handle)).fetchall()
    return [dict(zip(("token", "ts", "p0", "r24h", "source"), r)) for r in rows]


def rows_of(s7, handle):
    return {t: (ts, stanje, tries or 0, dalje) for t, ts, stanje, tries, dalje in s7.execute(
        "SELECT token, ts, stanje, tries, dalje_ts FROM call7 WHERE handle = ?", (handle,))}


def is_due(call, row, now):
    """A call is due when it has no row, when its row measured another post (the first call changed), or when the
    row is 'bez_cijene' with tries left and its wait over."""
    if row is None or row[0] != call["ts"]:
        return True
    return row[1] == "bez_cijene" and row[2] < TRIES and (row[3] or 0) <= now


def is_covered(calls, rows, now):
    """Every clean call older than 9 days has a row of the same post (ui/svjedodzba.covered, the same rule)."""
    old = [c for c in calls if c["ts"] <= now - COVER_S]
    return bool(old) and all(c["token"] in rows and rows[c["token"]][0] == c["ts"] for c in old)


def order(con, s7, now):
    """Handles in the night's order: accounts whose card is already complete (their new calls keep it complete),
    then PRVI, then the rest by number of call rows."""
    end = now - D7 - H
    xs = x_handles(con, end)
    known = {h for h, _ in xs}
    have = [h for (h,) in s7.execute("SELECT DISTINCT handle FROM call7 ORDER BY handle")]
    done = [h for h in have if h in known and is_covered(clean_old(con, h, end), rows_of(s7, h), now)]
    out = list(done)
    seen = set(done)
    for h in list(PRVI) + [h for h, _ in xs]:
        if h in known and h not in seen:
            seen.add(h)
            out.append(h)
    return out


def worklist(con, s7, now, max_tokens):
    """({token: [call, ...]} in the night's order, stats): the due calls of the first accounts in order() until
    `max_tokens` tokens are listed, plus the due calls of every other X account on those same tokens, so one request
    serves every account that called the token. A call dict: handle, token, ts, p0, r24h, source, tries."""
    end = now - D7 - H
    hs = order(con, s7, now)
    known = set(hs)
    work, read, left = {}, {}, 0

    def due_of(h):
        if h not in read:
            rows = rows_of(s7, h)
            out = []
            for c in reversed(clean_old(con, h, end)):   # newest first
                row = rows.get(c["token"])
                if is_due(c, row, now):
                    same = row is not None and row[0] == c["ts"]
                    out.append(dict(c, handle=h, tries=row[2] if same else 0))
            read[h] = out
        return read[h]

    for h in hs:
        if len(work) >= max_tokens:
            break
        for c in due_of(h):
            if c["token"] in work:
                work[c["token"]].append(c)
            elif len(work) < max_tokens:
                work[c["token"]] = [c]
            else:
                left += 1
    for token, calls in work.items():   # other callers of the listed tokens (calls_token index, a few rows each)
        mine = {c["handle"] for c in calls}
        for (h,) in con.execute("SELECT DISTINCT handle FROM calls WHERE token = ? AND ts < ?", (token, int(end))):
            if h in known and h not in mine and h not in read:
                calls += [c for c in due_of(h) if c["token"] == token]
                mine.add(h)
    return work, {"accounts": len(hs), "read": len(read), "left": left}


# ---------- the night pass --------------------------------------------------------------------------------------------

class _Stop(Exception):
    """The night is over for this run (cap, window, deadline, too many busy answers)."""


class Noc:
    """One night's pass: counts its requests, keeps to the window and writes one row per measured call."""

    def __init__(self, con, s7, now=None, log=print, sleep=time.sleep, clock=time.time):
        self.con, self.s7, self.log, self.sleep, self.clock = con, s7, log, sleep, clock
        self.now = int(now or clock())
        self.cap = cap()
        self.req = self.none = self.none_row = self.dex = 0
        self.n = {"ok": 0, "bez_trgovanja": 0, "bez_cijene": 0, "ponovi": 0}
        self.second = self.second_ok = self.low_vol = self.fill24 = 0
        self.by_source = {}
        self.deadline = None
        self.why = ""
        self._stopped = False

    # -- requests ------------------------------------------------------------------------------------------------------
    def _may(self):
        """Wait for our turn on the free GeckoTerminal; _Stop when the night, the deadline or the cap is over."""
        from event_calendar import http
        from research import nalazi
        from veliki import store
        if self.req >= self.cap:
            self.why = "noćni strop zahtjeva"
            raise _Stop
        while True:
            if not nalazi.in_night(self.clock()):
                self.why = "izvan 01-06"
                raise _Stop
            if self.deadline is not None and time.monotonic() >= self.deadline:
                self.why = "kraj prozora (05:30)"
                raise _Stop
            if not (http.reserved_by_other(store.GECKO) or http.cooling(store.GECKO)):
                return
            self.sleep(WAIT_S)   # kol/measure keeps priority

    def candles(self, pool, before):
        """Hourly candles before `before`, or _Stop. None (busy) is counted; the third in a row ends the night."""
        from veliki import store
        self._may()
        self.req += 1
        got = store.gt_ohlcv(pool, "hour", 1, int(before), LIMIT)
        if got is None:
            self.none += 1
            self.none_row += 1
            if self.none_row >= NONE_STOP:
                self.why = f"GeckoTerminal zauzet {NONE_STOP} puta zaredom"
                raise _Stop
            return None
        self.none_row = 0
        return got

    def other_pool(self, token, stored):
        """The token's most liquid pool other than the stored one, or None: every pool from DexScreener (free, one
        request per token), GeckoTerminal's own list only when DexScreener knows nothing (one counted request)."""
        pairs = []
        try:
            from dexscreener import client
            self.dex += 1
            pairs = client.token_pairs("solana", token) or []
        except Exception:  # noqa: BLE001 - DexScreener down: GeckoTerminal's list below
            pairs = []
        best, liq = None, -1.0
        for p in pairs:
            addr = (p or {}).get("pairAddress")
            try:
                usd = float(((p or {}).get("liquidity") or {}).get("usd") or 0)
            except (TypeError, ValueError):
                usd = 0.0
            if addr and addr != stored and usd > liq:
                best, liq = addr, usd
        if pairs:
            return best
        from kol import measure
        self._may()
        self.req += 1
        got = measure.gecko_pool(token)
        addr = (got or {}).get("address")
        return addr if addr and addr != stored else None

    def measure_pool(self, pool, calls):
        """{handle: (stanje, r7d)} of `calls` (one token) on one pool, or None when GeckoTerminal was busy. One request
        for the latest mark; a call whose mark lies before a full answer gets its own request when the cap allows
        ('ponovi' = nothing may be written for it tonight)."""
        got = self.candles(pool, max(c["ts"] for c in calls) + D7 + H)
        if got is None:
            return None
        out = {}
        for c in calls:
            mark = c["ts"] + D7
            used = got
            st, r = ocijeni(used, mark, c["p0"])
            if st == "ponovi":
                try:
                    used = None if self._stopped else self.candles(pool, mark + H)
                except _Stop:
                    used, self._stopped = None, True
                st, r = ("ponovi", None) if used is None else ocijeni(used, mark, c["p0"])
            if used is not None and c["r24h"] is None and _fills_24h(used, c["ts"]):
                c["_fill"] = True
            c["_low"] = st == "bez_trgovanja" and any(x[0] + H <= mark and x[0] >= mark - DAN for x in used or ())
            out[c["handle"]] = (st, r)
        return out

    # -- one token -----------------------------------------------------------------------------------------------------
    def token(self, token, calls):
        """Measure every due call of one token and write its rows; commit per token."""
        self._stopped = False
        row = self.con.execute("SELECT pair FROM tokens WHERE token = ?", (token,)).fetchone()
        stored = (row[0] if row else None) or None
        nop = [c for c in calls if not c["p0"]]   # a clean call without a call price can never be measured
        calls = [c for c in calls if c["p0"]]
        res, pool_of = {}, {}
        for c in nop:
            res[c["handle"]] = ("bez_cijene", None)
            c["tries"] = TRIES - 1
        if stored and calls:
            first = self.measure_pool(stored, calls)
            if first is None:
                return   # busy: nothing of this token is written tonight, no try counted
            res.update(first)
        else:
            res.update({c["handle"]: ("bez_cijene", None) for c in calls})
        weak = [c for c in calls if res[c["handle"]][0] in ("bez_trgovanja", "bez_cijene")]
        if weak:   # a state other than 'ok' is written only when no pool of the token gives 'ok'
            second = other = None
            try:
                if self._stopped:
                    raise _Stop
                other = self.other_pool(token, stored)
                if other:
                    self.second += len(weak)
                    second = self.measure_pool(other, weak)
            except _Stop:
                self._stopped, other, second = True, True, None
            for c in weak:
                if not other:
                    continue                       # no other pool: the stored pool's state stands
                st, r = second[c["handle"]] if second else ("ponovi", None)   # busy or stopped: not tonight
                if st == "ok":
                    self.second_ok += 1
                if st in ("ok", "ponovi") or (st == "bez_trgovanja" and res[c["handle"]][0] == "bez_cijene"):
                    res[c["handle"]] = (st, r)
                    pool_of[c["handle"]] = other
        for c in calls + nop:
            st, r = res[c["handle"]]
            self.n[st] += 1
            if st == "ponovi":
                continue
            self.by_source[c["source"] or "-"] = self.by_source.get(c["source"] or "-", 0) + 1
            self.fill24 += 1 if c.get("_fill") else 0
            self.low_vol += 1 if st == "bez_trgovanja" and c.get("_low") else 0
            tries = c["tries"] + 1 if st == "bez_cijene" else 0
            self.s7.execute("""INSERT INTO call7 (handle, token, ts, r7d, stanje, pool, tries, dalje_ts)
                               VALUES (?,?,?,?,?,?,?,?)
                               ON CONFLICT(handle, token) DO UPDATE SET ts = excluded.ts, r7d = excluded.r7d,
                                   stanje = excluded.stanje, pool = excluded.pool, tries = excluded.tries,
                                   dalje_ts = excluded.dalje_ts""",
                            (c["handle"], token, int(c["ts"]), r, st, pool_of.get(c["handle"], stored), tries,
                             self.now + DALJE_S if st == "bez_cijene" else None))
        self.s7.commit()
        if self._stopped:
            raise _Stop

    def run(self):
        work, stats = worklist(self.con, self.s7, self.now, self.cap)
        self.stats = stats
        self.tokens = len(work)
        done = 0
        try:
            for token, calls in work.items():
                self.token(token, calls)
                done += 1
        except _Stop:
            self.s7.commit()
        self.done = done
        return self


def _deadline(now):
    """Monotonic time of 05:30 Europe/Zagreb of this night (the job ends by then)."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    t = dt.datetime.fromtimestamp(now, dt.timezone.utc).astimezone(ZoneInfo("Europe/Zagreb"))
    end = t.replace(hour=5, minute=30, second=0, microsecond=0)
    return time.monotonic() + max(0.0, (end - t).total_seconds())


def job(now=None, log=print, sleep=time.sleep, clock=time.time, kol_path=None, path=None):
    """The scheduled night pass. Returns the Noc (its counters) or None when nothing was asked."""
    from event_calendar import http
    from research import nalazi
    from veliki import store
    now = int(now or clock())
    if cap() <= 0:
        log("svjedodzba7: isključeno (noćni strop 0)")
        return None
    if not nalazi.in_night(now):
        log("svjedodzba7: izvan 01-06, ništa se ne traži")
        return None
    con = kol_ro(kol_path)
    if con is None:
        log("svjedodzba7: nema kol.db")
        return None
    s7 = connect(path)
    http.set_cg_job(JOB)                         # CG_NEVER: every request stays on the free GeckoTerminal
    keep = (store.GT_TRIES, store.DEADLINE[0])
    store.GT_TRIES = 1                           # in this process only: a busy answer is None at once
    noc = Noc(con, s7, now, log, sleep, clock)
    noc.deadline = store.DEADLINE[0] = _deadline(now)
    t0 = time.monotonic()
    try:
        noc.run()
    finally:
        store.GT_TRIES, store.DEADLINE[0] = keep
        try:
            _log(noc, log, time.monotonic() - t0)
        finally:
            con.close()
            s7.close()
    return noc


def _log(noc, log, secs):
    """One block for the morning read: no key names, no addresses."""
    from event_calendar import http
    st = getattr(noc, "stats", {"accounts": 0, "read": 0, "left": 0})
    try:
        e429 = sum((http.cg_status().get("e429") or {}).values())
    except Exception:  # noqa: BLE001
        e429 = "?"
    rows = noc.s7.execute("SELECT stanje, COUNT(*) FROM call7 GROUP BY stanje").fetchall()
    src = ", ".join(f"{k} {v}" for k, v in sorted(noc.by_source.items(), key=lambda kv: -kv[1])) or "-"
    log("svjedodzba7: " + "; ".join([
        f"zahtjeva GeckoTerminalu {noc.req} od {noc.cap} (besplatni put; plaćeni ključ "
        f"{'postoji, ne koristi se' if http.cg_configured() else 'nije postavljen'})",
        f"zauzeto (bez odgovora) {noc.none}, HTTP 429 danas na poslužitelju {e429}",
        f"DexScreener upita o poolovima {noc.dex}",
        f"tokena na popisu {getattr(noc, 'tokens', 0)}, obrađeno {getattr(noc, 'done', 0)}",
        f"upisano poziva: izmjereno {noc.n['ok']}, nije se trgovalo {noc.n['bez_trgovanja']}, "
        f"bez cijene {noc.n['bez_cijene']}, odgođeno {noc.n['ponovi']}",
        f"drugi pool tražen za {noc.second} poziva, od toga izmjereno {noc.second_ok}",
        f"ispod minimuma prometa {noc.low_vol}",
        f"rupa nakon 1 dana koje bi iste svijeće popunile {noc.fill24} (samo broj, ništa se ne upisuje)",
        f"računa {st['accounts']}, pročitano {st['read']}, u njima još čeka poziva {st['left']}",
        f"po izvoru: {src}",
        f"ukupno redaka: {', '.join(f'{k} {v}' for k, v in rows) or '0'}",
        f"trajanje {secs:.0f} s" + (f", stao: {noc.why}" if noc.why else ""),
    ]))


def popis(now=None, log=print, kol_path=None, path=None):
    """Per account with at least one row (and the PRVI accounts): clean calls older than 9 days, rows, covered yes/no.
    The list the owner sees before a public switch names a handle. Reads only."""
    now = int(now or time.time())
    con = kol_ro(kol_path)
    if con is None:
        log("svjedodzba: nema kol.db")
        return []
    s7 = connect(path)
    out = []
    try:
        have = [h for (h,) in s7.execute("SELECT DISTINCT handle FROM call7 ORDER BY handle")]
        for h in list(PRVI) + [h for h in have if h not in PRVI]:
            calls = clean_old(con, h, now - D7 - H)
            rows = rows_of(s7, h)
            old = [c for c in calls if c["ts"] <= now - COVER_S]
            same = sum(1 for c in calls if c["token"] in rows and rows[c["token"]][0] == c["ts"])
            out.append((h, len(old), same, is_covered(calls, rows, now)))
    finally:
        con.close()
        s7.close()
    log("račun | čistih poziva starijih od 9 dana | redaka s mjerenjem | pokriveno")
    for h, n, k, ok in out:
        log(f"{h} | {n} | {k} | {'da' if ok else 'ne'}")
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "job":
        try:
            job()
        except Exception as e:  # noqa: BLE001 - any error ends the run; no page depends on tonight's pass
            print(f"svjedodzba7: prekinuto ({type(e).__name__}: {e})", flush=True)
        sys.exit(0)
    if cmd == "popis":
        popis()
        sys.exit(0)
    print(__doc__)
    sys.exit(2)
