"""Povijest novčanika (19.11., vlasnik: "dok je pravi novac isključen ... povijesni profit i gubitak za sve novčanike
... želim da se svi odabrani novčanici povijesno analiziraju, nađu im se transakcije, da se analizira što više
novčanika. Posebno rani kupci tokena koji su skočili").

A queue of wallets whose swap history is read from Helius (the scorer's own call: run_wallets.score_one, i.e.
wallets/rpc.wallet_swaps = getTransactionsForAddress, 10 credits a page of 100) and scored by the EXISTING scorer
(wallets/pnl.py), stored in wallets.db's own tables (wallets, wallet_trades, wallet_pnl, helius_credits method
"povijest"), so rang / dokazani / kopija pick them up unchanged.

Queue (povijest_queue, rebuilt every pass from what the other jobs stored; reads only), best first:
  0 prije_pumpe            members of a CONFIRMED "kupuje prije pumpe" group (insajderi.db i2_pp)
  1 prije_pumpe_kandidat   members of an unconfirmed prije_pumpe group, then of a "kandidat" group
  . birdeye                (19.11. navečer) Birdeye's top traders by realized PnL on 3+ pumped tokens / smart_trader
                           on 2+ (insajderi.db be_cand, insajderi/birdeye.py)
  2 bundle                 members of a bundle (i2_bundle)
  3 rani_pumpa15           early buyers that SOLD into a pumpa15 event (i2_part bought_before and sold_into)
  4 rani_pumpa2            the same for pumpa2 events
  5 rani_bez_prodaje       early buyers of pump events that did not sell into them (pumpa15 first)
  6 holder                 "veliki holder s dugom poviješću" (veliki_holderi, built here from holderi.db)
  7 registar               the old registry's never-scored wallets with a sighting worth a score (wstore.SCORE_ROLES)
  skipped                  relayers (i2_part owner "relayer:"), wallets.db labels cex / mev / bot / rugger / izbačen,
                           a scored bot (stats.bot), exchanges / pools / programs / burn among holderi.db's classified
                           top holders (snap cls exchange / lp / burn) and its exchange registry (burze_dodane)
  fresh                    scored within refresh_d (7) days: not read again; older: score_one reads ONLY the new
                           signatures (since last_tx_ts, oldest first), as osvjezi does

Switch (8.12., revizija 7.12.): wallets/config.json "povijest" ukljuceno; false (the default) = paused: a pass makes
no Helius call and leaves the queue and its state alone (only the free, local class of big holders is rebuilt).

Pilot (10.12., vlasnik: "Kreni s preporukom za Helius, do 1,0 M"; the history pilot of that plan): "povijest" pilot
{id, dana, presuda_min, cekaj_d, min_n, do} plus kredita_ciklus. Under a pilot only the NIGHT pass pays Helius, and
only until the night window (01-06 Zagreb) closes; the day passes score stored pages and pay nothing (review 10.12.:
they paid outside 01-06 and, overlapping the night pass, could pass the caps and pay for one wallet twice). The job
stops ITSELF (persisted in wallets.db povijest_pilot, one line "... PILOT UGAŠEN SAM ..."; enabled() is false from
then on, also for start.sh) when
  - its first night with paid reads (the night windows of the first paid reads, added up until min_n (20) wallets were
    paid: a handful is no verdict) scored 0 of the wallets it paid for ("scored" = a score with at least one closed
    position), or
  - dana (3) days after the first paid read, fewer than presuda_min (10 %) of the paid-for wallets that the last
    COMPLETE kopirljivost pass had (kv zadnji_potpun: a cut pass measures only part of the tokens) have a verdict, a
    kopirljivost.db row (kind novcanik) "kopirljivo" or "nije kopirljivo" at any delay, not "premalo podataka". Until a
    complete pass had min_n of them (all of them when fewer were paid) the pilot WAITS (state "ceka") and pays nothing;
    after cekaj_d (3) more days without one it stops (credits must not run without a way to judge them), or
  - the date `do` (00:00 Zagreb) has come: the approved budget is for the current Helius cycle only.
Those counts are read from the stored rows (helius_credits method povijest, wallets.stats) at every check, so a pass
that was killed after it paid still counts. The rules judge what the credits buy: wallets scored from stored pages
(lokalno_prvo, 0 credits; povijest_lokalno) are not in them; their verdict share is kept and shown apart. The "before
pump" wallets lead the queue, but those whose pages were stored 2.-8.12. are scored locally, so the paid reads go to
the next wallets in the queue (the early buyers of the pumps).
kredita_ciklus: the most the job spends from the pilot's start (a new Helius billing cycle does not free it again; the
end date bounds it); without a pilot, within the Helius cycle (the account reading's cycle_start, usage.db). A new
pilot id in the config (the owner) starts a new pilot. The pilot the owner approved (APPROVED: 10k a day, 40k in all,
to 29.12.) has those numbers as ceilings in the code; the config can only lower them.
Lokalno prvo (lokalno_prvo, 10.12.): a due wallet with no score whose trades are ALREADY in wallet_trades (the pages
paid 2.-8.12. while score_one failed after storing them) is scored from those rows, 0 credits, in at most half the
pass time and lokalno_max_s (600 s; a night pass, which holds the heavy-job lock, 60 s), and it is never sent to a
paid read while it waits; the paid reads go to the rest. A fast wallet (its typical gap between trades under 72 s:
2.-8.12. it got one page, its newest ~100 transactions, a night) is scored from its newest unbroken stretch only
(newest_block). Its Helius calls are booked in usage.db under the job name "povijest".

Budget (wallets/config.json "povijest"): kredita_dan Helius credits a UTC day (method "povijest"), never past the
wallet tool's monthly share (run_wallets MONTHLY x SHARE, every wallet method together); najvise_stranica pages a
wallet (a first look: one page first, more only for a slow or profitable trader, rpc.wallet_swaps; a recheck at most
najvise_stranica + 2 pages), so one hyperactive wallet costs at most 10 x (pages + 2) credits; dan_udio of the day
cap for the day passes together (the night gets the rest); one wall-clock deadline a pass (pass_max_s day / night).
One line a pass:
  "novčanici povijest: obrađeno <n> (red <left>: prije pumpe <a>, rani kupci <b>, holderi <c>), u plusu <k> od
   <n ocijenjenih>, Helius <used>/<cap>, trajanje <s> s"

Veliki holderi (holders(), task 2 of 19.11.): holderi.db holder_pos (the top holders of the established midcaps
without pools, burn and exchanges, with the FIRST inflow of that token from the token account's oldest transactions:
holderi/profit.positions, its own Helius cap) and snap (every classified top-holder snapshot, kept 45 days) -> the
wallets holding >= holder_min_usd (50k) of a midcap for >= holder_min_days (30), not exchange / pool / program /
burn / team, the token's MC tier from the newest profile (15-200M first, then 2-15M). Stored in wallets.db
veliki_holderi; first_ts never moves later (the accumulation outlives snap's 45-day pruning). No paid call here.
"""
import json
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "novčanici povijest: "
METHOD = "povijest"
# 8.12. (revizija 7.12., vlasnik: "Odobravam sve prijedloge"; prijedlog 2): the queue used ~86,000-90,000 Helius credits a
# night and scored nobody (run_wallets.score_one failed on every wallet without a registry row). It is PAUSED unless
# "ukljuceno" is true (only a real JSON true turns the paid job on), and the day cap when it is on is 10,000 credits
# (was 60,000 here, 90,000 in the config). The queue, its state and every stored score stay as they are. greska_h: a
# wallet whose read failed is not tried again for that many hours (it used to come back first on every pass).
DEFAULT = {"ukljuceno": False, "workers": 6, "helius_rps": 8, "kredita_dan": 10000, "najvise_stranica": 5,
           "pass_max_s": {"day": 300, "night": 3600}, "refresh_d": 7, "greska_h": 24,
           "lookback_d": 90, "dan_udio": 0.4, "holder_min_usd": 50000, "holder_min_days": 30, "red_max": 20000,
           # 10.12. (Helius plan): no cycle cap and no pilot unless the config sets them; scoring stored trades first
           "kredita_ciklus": None, "pilot": None, "lokalno_prvo": True, "lokalno_udio": 0.5, "lokalno_max_s": 600}
# 10.12. (Helius plan): the usage.db job name of this job's Helius calls (usage/daily "trošak po izvoru")
JOB = "povijest"
D = 86400
SOURCES = ("prije_pumpe", "prije_pumpe_kandidat", "birdeye", "bundle", "rani_pumpa15", "rani_pumpa2", "rani_bez_prodaje", "holder",
           "registar")
GROUP = {"prije_pumpe": "prije pumpe", "prije_pumpe_kandidat": "prije pumpe", "bundle": "prije pumpe",
         "birdeye": "prije pumpe",
         "rani_pumpa15": "rani kupci", "rani_pumpa2": "rani kupci", "rani_bez_prodaje": "rani kupci",
         "holder": "holderi", "registar": "registar"}
SKIP_LABELS = {"cex", "mev", "bot", "rugger", "izbačen"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS povijest_queue (wallet TEXT PRIMARY KEY, source TEXT, prio INTEGER, detail TEXT,
    added INTEGER, updated INTEGER, done_ts INTEGER, status TEXT, credits INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS povijest_queue_prio ON povijest_queue (prio, added);
CREATE TABLE IF NOT EXISTS povijest_runs (ts INTEGER, kind TEXT, n INTEGER, scored INTEGER, profitable INTEGER,
    credits INTEGER, secs REAL, cut INTEGER, line TEXT);
CREATE TABLE IF NOT EXISTS veliki_holderi (wallet TEXT, mint TEXT, symbol TEXT, tier TEXT, mcap REAL, value_usd REAL,
    pct REAL, first_ts INTEGER, held_days REAL, src TEXT, updated INTEGER, PRIMARY KEY (wallet, mint));
CREATE TABLE IF NOT EXISTS povijest_pilot (id TEXT PRIMARY KEY, start_ts INTEGER, first_paid_ts INTEGER,
    night_date TEXT, night_end INTEGER, night_n INTEGER DEFAULT 0, night_scored INTEGER DEFAULT 0, night_ok INTEGER,
    check_ts INTEGER, piloted INTEGER, seen INTEGER, with_verdict INTEGER, share REAL, lok_n INTEGER, lok_seen INTEGER,
    lok_verdict INTEGER, wait_ts INTEGER, state TEXT, stop_ts INTEGER, reason TEXT);
CREATE TABLE IF NOT EXISTS povijest_lokalno (wallet TEXT PRIMARY KEY, ts INTEGER, closed INTEGER, cut INTEGER);
"""


def config(path=None):
    c = dict(DEFAULT)
    try:
        with open(path or os.path.join(ROOT, "wallets", "config.json"), encoding="utf-8") as f:
            c.update((json.load(f) or {}).get("povijest") or {})
    except (OSError, ValueError):
        pass
    return approved(c)


# 10.12. (review): what the owner approved for a pilot (vlasnik: "Kreni s preporukom za Helius, do 1,0 M": 10k credits
# a day, 40k in all, to 29.12.), as ceilings in code: wallets/config.json may lower them for that pilot id, never raise
# or drop them. Another pilot id is another decision of the owner.
APPROVED = {"2026-12-10": {"kredita_dan": 10_000, "kredita_ciklus": 40_000, "do": "2026-12-29"}}


def approved(c):
    """c with the caps of its pilot (APPROVED, by the pilot's id) as ceilings: kredita_dan and kredita_ciklus at most
    the approved numbers (a missing or unreadable one is the approved one), the end date at the latest the approved
    one. c itself when its pilot is not in APPROVED."""
    p = c.get("pilot") if isinstance(c, dict) else None
    cap = APPROVED.get(str(p.get("id"))) if isinstance(p, dict) and p.get("id") else None
    if cap is None:
        return c

    def most(v, hi):
        return min(v, hi) if isinstance(v, (int, float)) and not isinstance(v, bool) else hi
    out = dict(c, kredita_dan=most(c.get("kredita_dan"), cap["kredita_dan"]),
               kredita_ciklus=most(c.get("kredita_ciklus"), cap["kredita_ciklus"]))
    do = p.get("do")
    out["pilot"] = dict(p, do=min(do, cap["do"]) if isinstance(do, str) and _date_ts(do) else cap["do"])
    return out


def enabled(c=None, path=None, con=None):
    """The queue's own switch (wallets/config.json "povijest" ukljuceno): True only for a real true. Unreadable or
    missing = paused (no paid call). 10.12.: and not stopped by its own pilot rules (wallets.db povijest_pilot of the
    configured pilot id; con, else read-only path or wallets.db), so start.sh does not start the night loop either."""
    try:
        c = config() if c is None else c
        if c.get("ukljuceno") is not True:
            return False
        return stop_of(c, path=path, con=con) is None
    except Exception:  # noqa: BLE001 - fail safe: paused
        return False


def ensure(con):
    con.executescript(SCHEMA)


# ---------- the pilot (10.12., Helius plan) ----------------------------------------------------------------------------

def _date_ts(s):
    """'YYYY-MM-DD' -> 00:00 Europe/Zagreb of that day (unix), None when empty or unreadable."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    try:
        d = dt.date.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=ZoneInfo("Europe/Zagreb")).timestamp())


def pilot_cfg(c):
    """{"id", "dana", "presuda_min", "cekaj_d", "min_n", "do" (unix or None)} of the configured pilot, or None (no
    pilot: no pilot rules)."""
    p = c.get("pilot") if isinstance(c, dict) else None
    if not isinstance(p, dict) or not p.get("id"):
        return None
    return {"id": str(p["id"]), "dana": float(p.get("dana", 3)), "presuda_min": float(p.get("presuda_min", 0.10)),
            # 10.12. (review): wait for a complete measurement, judge only from min_n wallets, end on a date
            "cekaj_d": float(p.get("cekaj_d", 3)), "min_n": int(p.get("min_n", 20)),
            "do": _date_ts(p.get("do")) if p.get("do") else None}


PILOT_KEYS = ("id", "start_ts", "first_paid_ts", "night_date", "night_end", "night_n", "night_scored", "night_ok",
              "check_ts", "piloted", "seen", "with_verdict", "share", "lok_n", "lok_seen", "lok_verdict", "wait_ts",
              "state", "stop_ts", "reason")


def pilot_row(con, pid):
    try:
        r = con.execute(f"SELECT {', '.join(PILOT_KEYS)} FROM povijest_pilot WHERE id = ?", (pid,)).fetchone()
    except sqlite3.Error:
        return None
    return dict(zip(PILOT_KEYS, r)) if r else None


def stop_of(c, path=None, con=None):
    """{"ts", "reason"} when the configured pilot stopped itself, else None (also with no pilot configured)."""
    pc = pilot_cfg(c)
    if pc is None:
        return None
    own = None
    if con is None:
        if path is None:
            from wallets import store as wstore
            path = wstore.DB
        con = own = _ro(path)
        if con is None:
            return None
    try:
        r = pilot_row(con, pc["id"])
    finally:
        if own is not None:
            own.close()
    if r and r["state"] == "ugasen":
        return {"ts": r["stop_ts"], "reason": r["reason"]}
    return None


def night_window(now):
    """(start, end, Zagreb date) of the heavy-job night window (ops/heavy, 01-06 Zagreb) holding `now`, else None."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    try:
        from ops import heavy
        win, tz = heavy.night_hours(), heavy.NIGHT_TZ
    except Exception:  # noqa: BLE001
        win, tz = (1, 6), "Europe/Zagreb"
    if not win:
        return None
    a, b = win
    z = ZoneInfo(tz)
    t = dt.datetime.fromtimestamp(int(now), z)
    day = t.date()
    if a < b:
        if not a <= t.hour < b:
            return None
        s, e = day, day
    elif t.hour >= a:
        s, e = day, day + dt.timedelta(days=1)
    elif t.hour < b:
        s, e = day - dt.timedelta(days=1), day
    else:
        return None
    start = int(dt.datetime(s.year, s.month, s.day, a, tzinfo=z).timestamp())
    end = int(dt.datetime(e.year, e.month, e.day, b, tzinfo=z).timestamp())
    return start, end, e.isoformat()


def _pilot_set(con, pid, **kw):
    con.execute(f"UPDATE povijest_pilot SET {', '.join(k + ' = ?' for k in kw)} WHERE id = ?", (*kw.values(), pid))
    con.commit()


def pilot_begin(con, c, now):
    """The configured pilot's row (made on its first enabled pass), or None without a pilot."""
    pc = pilot_cfg(c)
    if pc is None:
        return None
    ensure(con)
    con.execute("INSERT OR IGNORE INTO povijest_pilot (id, start_ts, state) VALUES (?, ?, 'radi')", (pc["id"], int(now)))
    con.commit()
    return pilot_row(con, pc["id"])


def cycle_since(con, c, now, reading=None):
    """Where the cycle cap counts from: under a pilot its start only (10.12. review: the approval was 40k for the pilot,
    not 40k a billing cycle; a new Helius cycle before the pilot's end date does not free it again, and the end date
    bounds it); without a pilot the Helius cycle's start (usage.db account reading; without one, the UTC month)."""
    import datetime as dt
    start = None
    pc = pilot_cfg(c)
    if pc is not None:
        r = pilot_row(con, pc["id"])
        return r["start_ts"] if r else int(now)
    cyc = None
    try:
        if reading is None:
            from usage import heliuskocnica
            reading = heliuskocnica._reading()
        if reading and reading[3]:
            cyc = int(reading[3])
    except Exception:  # noqa: BLE001
        cyc = None
    if start is None and cyc is None:
        d = dt.datetime.fromtimestamp(int(now), dt.timezone.utc)
        return int(dt.datetime(d.year, d.month, 1, tzinfo=dt.timezone.utc).timestamp())
    return max(x for x in (start, cyc) if x is not None)


def credits_since(con, since):
    return con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits WHERE method = ? AND ts >= ?",
                       (METHOD, int(since))).fetchone()[0]


def piloted(con, since):
    """{wallet: first paid ts} of the wallets this job paid Helius for since `since` (helius_credits, method povijest)."""
    return {w: t for w, t in con.execute("SELECT wallet, MIN(ts) FROM helius_credits WHERE method = ? AND ts >= ? AND "
                                         "credits > 0 AND wallet IS NOT NULL GROUP BY wallet", (METHOD, int(since)))}


def local_scored(con, since):
    """10.12. (review): {wallet: ts} of the queue wallets scored from their stored pages (0 credits) since `since`."""
    try:
        return {w: t for w, t in con.execute("SELECT wallet, ts FROM povijest_lokalno WHERE ts >= ?", (int(since),))}
    except sqlite3.Error:
        return {}


def _closed(con, wallets):
    """{wallet} of `wallets` whose stored score has at least one closed position (the pass line's "ocijenjenih")."""
    out, ws = set(), sorted(wallets)
    for i in range(0, len(ws), 400):
        ch = ws[i:i + 400]
        for w, s in con.execute(f"SELECT wallet, stats FROM wallets WHERE wallet IN ({','.join('?' * len(ch))})", ch):
            try:
                if (json.loads(s or "{}") or {}).get("closed"):
                    out.add(w)
            except (ValueError, TypeError, AttributeError):
                pass
    return out


def verdicts(wallets, kop_path=None):
    """(the time of the last COMPLETE kopirljivost pass or None, {wallet} with a verdict "kopirljivo" / "nije" at any
    delay) from kopirljivost.db (read-only). 10.12. (review): a cut pass ("djelomično", BUDGET_S) also writes kv
    "zadnji" but only for the tokens it reached, so its time would count wallets it never measured: only kv
    "zadnji_potpun" (an older database: "zadnji" when it was not cut) is the measurement's time."""
    try:
        from wallets import kopirljivost
        path = kop_path or kopirljivost.db_path()
    except Exception:  # noqa: BLE001
        return None, set()
    kc = _ro(path)
    if kc is None:
        return None, set()
    try:
        kts = None
        for key in ("zadnji_potpun", "zadnji"):
            r = _q(kc, "SELECT value FROM kv WHERE key = ?", (key,))
            if not r:
                continue
            try:
                v = json.loads(r[0][0])
            except (ValueError, TypeError):
                continue
            if key == "zadnji":
                v = v.get("ts") if isinstance(v, dict) and not v.get("partial") else None
            try:
                kts = int(v or 0) or None
            except (ValueError, TypeError):
                kts = None
            break
        ws, got = sorted(wallets), set()
        for i in range(0, len(ws), 400):
            ch = ws[i:i + 400]
            got |= {s for (s,) in _q(kc, f"SELECT DISTINCT source FROM kopirljivost WHERE kind = 'novcanik' AND verdict "
                                         f"IN ('kopirljivo', 'nije') AND source IN ({','.join('?' * len(ch))})", ch)}
        return kts, got
    finally:
        kc.close()


def _pct(x):
    return f"{100 * x:.1f}".replace(".", ",") + " %"


def _utc(ts):
    return time.strftime("%d.%m. %H:%M UTC", time.gmtime(ts)) if ts else "nema"


def pilot_sync(con, c, now, r=None):
    """10.12. (review): the pilot's counts from the STORED rows, not from what a pass added up at its end (a pass killed
    after it paid, by a deploy or the memory watchdog, left nothing): the first paid read (helius_credits, method
    povijest, credits > 0, since the pilot's start) and, until the first night is judged, its first nights: the night
    windows of the wallets' first paid reads, added up until min_n wallets, and how many of them have a score with a
    closed position (wallets.stats). -> the row (None without a pilot row)."""
    pc = pilot_cfg(c)
    if pc is None:
        return None
    r = r or pilot_row(con, pc["id"])
    if r is None or r["state"] == "ugasen":
        return r
    paid = piloted(con, r["start_ts"])
    kw = {}
    first = min(paid.values()) if paid else None
    if first is not None and first != r["first_paid_ts"]:
        kw["first_paid_ts"] = first
    if r["night_ok"] is None and paid:
        nights = {}
        for w, t in paid.items():
            win = night_window(t)
            if win:
                nights.setdefault(win[1], (win[2], []))[1].append(w)
        n = scored = 0
        dates, end = [], None
        for e in sorted(nights):
            d, ws = nights[e]
            n += len(ws)
            scored += len(_closed(con, ws))
            dates.append(d)
            end = e
            if n >= pc["min_n"]:
                break
        if end is not None:
            date = dates[0] if len(dates) == 1 else f"{dates[0]} do {dates[-1]}"
            new = {"night_date": date, "night_end": end, "night_n": n, "night_scored": scored}
            kw.update({k: v for k, v in new.items() if r.get(k) != v})
    if kw:
        _pilot_set(con, pc["id"], **kw)
        r = pilot_row(con, pc["id"])
    return r


def pilot_check(con, c, now, p=None, log=print):
    """The pilot's rules at the start of a pass (before any paid call). -> the stop reason (now persisted, one line
    logged) or None. Also logs one line when the first night or the day-`dana` check passes, and one when the check
    has to wait for a complete kopirljivost pass (state "ceka": budget() gives such a pass nothing)."""
    pc = pilot_cfg(c)
    if pc is None:
        return None
    r = pilot_row(con, pc["id"]) or pilot_begin(con, c, now)
    if r["state"] == "ugasen":
        return r["reason"]
    pid, reason = pc["id"], None
    if pc["do"] and now >= pc["do"]:
        reason = (f"pilot je došao do kraja ({time.strftime('%d.%m.%Y.', time.gmtime(pc['do'] + 12 * 3600))}): "
                  "odobreni proračun vrijedi za tekući Helius ciklus")
    r = pilot_sync(con, c, now, r)
    if reason is None and r["night_end"] and r["night_ok"] is None and now >= r["night_end"] \
            and (r["night_n"] or 0) >= pc["min_n"]:   # 10.12. (review): a handful of wallets is no verdict
        if not r["night_scored"]:
            reason = (f"prve noći ({r['night_date']}) plaćeno {r['night_n'] or 0} novčanika, ocijenjeno 0 "
                      "(nijedan sa zatvorenom pozicijom)")
        else:
            _pilot_set(con, pid, night_ok=1)
            log(f"{PREFIX}pilot {pid}: prva noć ({r['night_date']}) ocijenila {r['night_scored']} od "
                f"{r['night_n']} plaćenih novčanika; nastavlja")
    due = (r["first_paid_ts"] or 0) + pc["dana"] * D
    if reason is None and r["first_paid_ts"] and r["check_ts"] is None and now >= due:
        paid = piloted(con, r["start_ts"])
        loc = local_scored(con, r["start_ts"])
        kts, got = verdicts(set(paid) | set(loc), (p or {}).get("kopirljivost_db"))
        seen = {w for w, t in paid.items() if kts and t < kts}
        if len(seen) < max(1, min(pc["min_n"], len(paid))):
            # 10.12. (review): no complete measurement of enough paid wallets yet (the pass was cut, or did not run):
            # wait without paying, then stop
            if now < due + pc["cekaj_d"] * D:
                if r["state"] != "ceka":
                    _pilot_set(con, pid, state="ceka", wait_ts=int(now), piloted=len(paid), seen=len(seen))
                    log(f"{PREFIX}pilot {pid}: nakon {pc['dana']:g} dana potpuno mjerenje kopirljivosti ima "
                        f"{len(seen)} od {len(paid)} plaćenih novčanika (zadnje potpuno: {_utc(kts)}); čeka ga "
                        f"najviše {pc['cekaj_d']:g} dana, dotad bez plaćenih čitanja")
                return None
            reason = (f"nakon {pc['dana']:g} dana i još {pc['cekaj_d']:g} dana čekanja potpuno mjerenje kopirljivosti "
                      f"ima {len(seen)} od {len(paid)} plaćenih novčanika (zadnje potpuno: {_utc(kts)})")
            _pilot_set(con, pid, piloted=len(paid), seen=len(seen))
        else:
            n_v = len(got & seen)
            share = n_v / len(seen)
            lseen = {w for w, t in loc.items() if kts and t < kts}
            _pilot_set(con, pid, check_ts=int(now), piloted=len(paid), seen=len(seen), with_verdict=n_v, share=share,
                       lok_n=len(loc), lok_seen=len(lseen), lok_verdict=len(got & lseen))
            lok = (f"; lokalno ocijenjeni iz reda (bez kredita, nisu u pravilu): presudu ima {len(got & lseen)} od "
                   f"{len(lseen)} izmjerenih" if lseen else "")
            if share < pc["presuda_min"]:
                reason = (f"nakon {pc['dana']:g} dana presudu kopirljivosti ima {n_v} od {len(seen)} izmjerenih "
                          f"plaćenih novčanika ({_pct(share)}), ispod {_pct(pc['presuda_min'])}" + lok)
            else:
                _pilot_set(con, pid, state="prosao")
                log(f"{PREFIX}pilot {pid}: nakon {pc['dana']:g} dana presudu ima {n_v} od {len(seen)} izmjerenih "
                    f"plaćenih novčanika ({_pct(share)}){lok}; nastavlja do stropa ciklusa")
    if reason is None:
        return None
    _pilot_set(con, pid, state="ugasen", stop_ts=int(now), reason=reason)
    log(f"{PREFIX}PILOT UGAŠEN SAM ({pid}): {reason}; red povijesti bez Helius poziva dok vlasnik ne pokrene novi "
        "pilot (wallets/config.json povijest.pilot.id)")
    return reason


def _reading_ro():
    """10.12. (review): the newest Helius account reading from usage.db opened READ-ONLY (for the pages: no write
    open, no 10 s lock wait); () when there is none, so cycle_since does not open it again."""
    try:
        from usage import meter
        uc = _ro(meter.DB)
        if uc is None:
            return ()
        try:
            return uc.execute("SELECT ts, used, lim, cycle_start, cycle_end FROM account WHERE service = 'helius' "
                              "ORDER BY ts DESC LIMIT 1").fetchone() or ()
        finally:
            uc.close()
    except Exception:  # noqa: BLE001
        return ()


def pilot_status(con, c, now=None, reading=None):
    pc = pilot_cfg(c)
    if pc is None:
        return None
    r = pilot_row(con, pc["id"]) or {"id": pc["id"], "state": "još nije počeo"}
    out = dict(r)
    out["dana"], out["presuda_min"], out["min_n"], out["do"] = pc["dana"], pc["presuda_min"], pc["min_n"], pc["do"]
    cap = c.get("kredita_ciklus")
    out["ciklus_strop"] = int(cap) if cap else None
    now = int(now or time.time())
    try:
        out["ciklus"] = credits_since(con, cycle_since(con, c, now, reading)) if r.get("start_ts") else 0
    except sqlite3.Error:
        out["ciklus"] = None
    out["lokalno"] = len(local_scored(con, r["start_ts"])) if r.get("start_ts") else 0
    return out


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def paths(**over):
    p = {"insajderi_db": None, "holderi_db": None, "kopirljivost_db": None}
    try:
        from insajderi import store as istore
        p["insajderi_db"] = istore.db_path()
    except Exception:  # noqa: BLE001
        pass
    try:
        from holderi import store as hstore
        p["holderi_db"] = hstore.db_path()
    except Exception:  # noqa: BLE001
        pass
    p.update({k: v for k, v in over.items() if v is not None})
    return p


# ---------- veliki holderi ---------------------------------------------------------------------------------------------

def tier_of(mcap):
    if mcap is None:
        return None
    if 15e6 <= mcap <= 200e6:
        return "15-200M"
    if 2e6 <= mcap < 15e6:
        return "2-15M"
    return None


def holders(con, c, now, holderi_db=None):
    """Rebuild veliki_holderi from holderi.db (read-only). -> {"n", "tokens", "since", "rows_pos", "rows_snap"}."""
    ensure(con)
    hc = _ro(holderi_db)
    out = {"n": 0, "tokens": 0, "since": None, "rows_pos": 0, "rows_snap": 0}
    if hc is None:
        return out
    try:
        prof = {}
        for m, ts, sym, mc in _q(hc, "SELECT p.mint, p.ts, p.symbol, p.mcap FROM profile p JOIN (SELECT mint, MAX(ts) mts "
                                     "FROM profile GROUP BY mint) x ON x.mint = p.mint AND x.mts = p.ts"):
            prof[m] = (sym, mc)
        first_snap = {(o, m): ts for o, m, ts in _q(hc, "SELECT owner, mint, MIN(ts) FROM snap WHERE cls NOT IN "
                                                        "('lp', 'burn', 'exchange', 'team') GROUP BY owner, mint")}
        out["since"] = (_q(hc, "SELECT MIN(ts) FROM snap") or [(None,)])[0][0]
        out["rows_snap"] = len(first_snap)
        latest = {}
        for m, ts in _q(hc, "SELECT mint, MAX(ts) FROM snap GROUP BY mint"):
            for o, pct, cls in _q(hc, "SELECT owner, pct, cls FROM snap WHERE mint = ? AND ts = ?", (m, ts)):
                latest[(o, m)] = (pct, cls)
        pos = {(w, m): (v, f, pct) for w, m, v, f, pct in _q(hc, "SELECT wallet, mint, value_usd, first_ts, pct FROM "
                                                                    "holder_pos")}
        out["rows_pos"] = len(pos)
    finally:
        hc.close()
    keys = set(pos) | {k for k in latest if latest[k][1] not in ("lp", "burn", "exchange", "team")}
    old = {(w, m): f for w, m, f in con.execute("SELECT wallet, mint, first_ts FROM veliki_holderi")}
    rows = []
    for (w, m) in keys:
        sym, mc = prof.get(m, (None, None))
        tier = tier_of(mc)
        if not tier:
            continue
        lp = latest.get((w, m))
        if lp and lp[1] in ("lp", "burn", "exchange", "team"):
            continue
        v, f_pos, pct_pos = pos.get((w, m), (None, None, None))
        pct = lp[0] if lp else pct_pos
        value = v if v is not None else (mc * pct / 100 if mc and pct is not None else None)
        firsts = [x for x in (f_pos, first_snap.get((w, m)), old.get((w, m))) if x]
        first = min(firsts) if firsts else None
        src = "holder_pos" if f_pos else "snap"
        if value is None or first is None:
            continue
        held = (now - first) / 86400
        if value >= float(c["holder_min_usd"]) and held >= float(c["holder_min_days"]):
            rows.append((w, m, sym, tier, mc, round(value, 2), pct, int(first), round(held, 1), src, int(now)))
        elif (w, m) in old:   # keeps its first_ts (the accumulation) even while under the floor
            con.execute("UPDATE veliki_holderi SET value_usd=?, updated=? WHERE wallet=? AND mint=?",
                        (value, int(now), w, m))
    con.executemany("INSERT OR REPLACE INTO veliki_holderi VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    out["n"] = len({r[0] for r in rows})
    out["tokens"] = len({r[1] for r in rows})
    return out


def holders_list(con, limit=100):
    ensure(con)
    keys = ("wallet", "mint", "symbol", "tier", "mcap", "value_usd", "pct", "first_ts", "held_days", "src")
    return [dict(zip(keys, r)) for r in con.execute(
        f"SELECT {', '.join(keys)} FROM veliki_holderi WHERE held_days >= ? ORDER BY (tier = '15-200M') DESC, "
        "value_usd DESC LIMIT ?", (DEFAULT["holder_min_days"], int(limit)))]


def holders_md(con, info=None, now=None):
    now = int(now or time.time())
    rows = holders_list(con, 200)
    L = ["# Veliki holderi s dugom poviješću", "",
         f"{time.strftime('%d.%m.%Y. %H:%M', time.gmtime(now))} UTC. Statistika, ne optužba: novčanici koji drže barem "
         f"${DEFAULT['holder_min_usd']:,.0f} midcapa (15-200M prvo, zatim 2-15M) barem {DEFAULT['holder_min_days']} dana; "
         "bez burzi, poolova, programa i tima.", ""]
    if info:
        since = info.get("since")
        L += [f"Izvor: holderi.db (holder_pos: prvi ulaz tokena iz najstarijih transakcija token računa; snap: snimke "
              f"top holdera, čuvaju se 45 dana, najstarija {time.strftime('%d.%m.%Y.', time.gmtime(since)) if since else '—'}). "
              f"Pozicija s poznatim prvim ulazom {info.get('rows_pos', 0)}, parova iz snimki {info.get('rows_snap', 0)}.", ""]
    L += ["| novčanik | token | MC razred | vrijednost $ | % ponude | drži dana | izvor |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['wallet'][:4]}…{r['wallet'][-4:]} | {r['symbol'] or r['mint'][:6]} | {r['tier']} | "
                 f"{(r['value_usd'] or 0):,.0f} | {r['pct'] if r['pct'] is not None else '—'} | {r['held_days']:.0f} | "
                 f"{r['src']} |")
    if not rows:
        L.append("| — | | | | | | |")
    return "\n".join(L) + "\n"


# ---------- the queue --------------------------------------------------------------------------------------------------

def skipped(con, p, wallets):
    """{wallet: why} of the wallets never read: relayers, bad labels, scored bots, exchanges / pools / programs."""
    out = {}
    ws = sorted(wallets)
    for i in range(0, len(ws), 400):
        ch = ws[i:i + 400]
        for w, lab, stats in con.execute(f"SELECT wallet, labels, stats FROM wallets WHERE wallet IN "
                                         f"({','.join('?' * len(ch))})", ch):
            bad = set(json.loads(lab or "[]")) & SKIP_LABELS
            if bad:
                out[w] = "oznaka " + ",".join(sorted(bad))
            elif stats and json.loads(stats).get("bot"):
                out[w] = "bot (ocjena)"
    hc = _ro(p.get("holderi_db"))
    if hc is not None:
        for (o,) in _q(hc, "SELECT DISTINCT owner FROM snap WHERE cls IN ('exchange', 'lp', 'burn')"):
            if o in wallets:
                out.setdefault(o, "burza / pool / program")
        for (a,) in _q(hc, "SELECT address FROM burze_dodane"):
            if a in wallets:
                out.setdefault(a, "burza")
        hc.close()
    return out


def sources(con, p, c):
    """[(wallet, source)] in priority order (a wallet keeps its best source)."""
    out, seen = [], set()

    def add(ws, src):
        for w in ws:
            if w and w not in seen and not str(w).startswith("relayer:"):
                seen.add(w)
                out.append((w, src))
    ic = _ro(p.get("insajderi_db"))
    if ic is not None:
        def members(sql):
            ws = []
            for (m,) in _q(ic, sql):
                try:
                    ws += json.loads(m or "[]")
                except ValueError:
                    continue
            return ws
        add(members("SELECT members FROM i2_pp WHERE cls = 'prije_pumpe' AND confirmed_ts IS NOT NULL "
                    "ORDER BY n_pumps15 DESC, n_tokens DESC"), "prije_pumpe")
        add(members("SELECT members FROM i2_pp WHERE (cls = 'prije_pumpe' AND confirmed_ts IS NULL) OR cls = 'kandidat' "
                    "ORDER BY (cls = 'prije_pumpe') DESC, n_pumps15 DESC, n_tokens DESC"), "prije_pumpe_kandidat")
        # 19.11. navečer: Birdeye's top traders by realized PnL on 3+ pumped tokens (not tagged bundler / sniper / dev)
        # and its smart_trader tag on 2+ (insajderi/birdeye.py be_cand), right after the pump groups
        add([w for (w,) in _q(ic, "SELECT owner FROM be_cand ORDER BY n15 DESC, sum_realized_usd DESC")], "birdeye")
        add(members("SELECT members FROM i2_bundle ORDER BY n_pumps15 DESC, n_pumps DESC"), "bundle")
        rel = {w for (w,) in _q(ic, "SELECT DISTINCT wallet FROM i2_part WHERE owner LIKE 'relayer:%'")}
        for tier, src in (("pumpa15", "rani_pumpa15"), ("pumpa2", "rani_pumpa2")):
            add([w for (w,) in _q(ic, "SELECT p.wallet FROM i2_part p JOIN i2_events e ON e.eid = p.eid WHERE e.tier = ? "
                                      "AND p.bought_before = 1 AND p.sold_into = 1 GROUP BY p.wallet "
                                      "ORDER BY COUNT(*) DESC, MAX(e.t0) DESC", (tier,)) if w not in rel], src)
        add([w for (w,) in _q(ic, "SELECT p.wallet FROM i2_part p JOIN i2_events e ON e.eid = p.eid WHERE e.tier IS NOT "
                                  "NULL AND p.bought_before = 1 AND p.sold_into = 0 GROUP BY p.wallet "
                                  "ORDER BY MAX(e.tier = 'pumpa15') DESC, COUNT(*) DESC") if w not in rel],
            "rani_bez_prodaje")
        ic.close()
    add([w for (w,) in con.execute("SELECT wallet FROM veliki_holderi GROUP BY wallet ORDER BY MAX(tier = '15-200M') "
                                   "DESC, MAX(value_usd) DESC")], "holder")
    from wallets import store as wstore
    roles = ",".join("?" * len(wstore.SCORE_ROLES))
    add([w for (w,) in con.execute(f"SELECT wallet FROM wallets w WHERE scored_at IS NULL AND EXISTS (SELECT 1 FROM "
                                   f"wallet_sightings s WHERE s.wallet = w.wallet AND s.role IN ({roles})) "
                                   f"ORDER BY priority DESC LIMIT ?", (*wstore.SCORE_ROLES, int(c["red_max"])))],
        "registar")
    return out[:int(c["red_max"])]


def build_queue(con, p, c, now):
    """Rewrite povijest_queue from sources() minus skipped(). -> {source: n due}."""
    ensure(con)
    src = sources(con, p, c)
    skip = skipped(con, p, {w for w, _s in src})
    old = {w: (a, d, st, cr) for w, a, d, st, cr in con.execute("SELECT wallet, added, done_ts, status, credits FROM "
                                                                "povijest_queue")}
    con.execute("DELETE FROM povijest_queue")
    rows = []
    for w, s in src:
        a, d, st, cr = old.get(w, (int(now), None, None, 0))
        status = "preskočen: " + skip[w] if w in skip else (st if st and not st.startswith("preskočen") else "čeka")
        rows.append((w, s, SOURCES.index(s), None, a, int(now), d, status, cr or 0))
    con.executemany("INSERT INTO povijest_queue VALUES (?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    return rows


def due(con, c, now, limit=None):
    """[(wallet, source)] to read now, best first: not skipped, not scored within refresh_d, and (8.12.) not failed
    within greska_h (a wallet whose read or scoring raised waits; it used to be offered first on every pass, paid again
    and fail again)."""
    fresh = int(now) - int(float(c["refresh_d"]) * 86400)
    failed = int(now) - int(float(c.get("greska_h", DEFAULT["greska_h"])) * 3600)
    sql = ("SELECT q.wallet, q.source FROM povijest_queue q LEFT JOIN wallets w ON w.wallet = q.wallet WHERE "
           "q.status NOT LIKE 'preskočen%' AND (w.scored_at IS NULL OR w.scored_at < ?) AND NOT (q.status LIKE "
           "'greška%' AND COALESCE(q.done_ts, 0) > ?) ORDER BY q.prio, (w.scored_at IS NOT NULL), q.added")
    rows = con.execute(sql, (fresh, failed)).fetchall()
    return rows[:limit] if limit else rows


# ---------- the budget -------------------------------------------------------------------------------------------------

def _day0(now):
    return int(now) - int(now) % 86400


def credits_today(con, now):
    return con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits WHERE method = ? AND ts >= ?",
                       (METHOD, _day0(now))).fetchone()[0]


def month_left(con, now):
    import datetime as dt
    d = dt.datetime.fromtimestamp(int(now), dt.timezone.utc)
    ms = int(dt.datetime(d.year, d.month, 1, tzinfo=dt.timezone.utc).timestamp())
    try:
        import run_wallets as rw
        cap = rw.MONTHLY * rw.SHARE
    except Exception:  # noqa: BLE001
        cap = 10_000_000 * 0.25
    return cap - con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits WHERE ts >= ?", (ms,)).fetchone()[0]


def budget(con, c, now, kind):
    """Credits this pass may spend: the day cap left (a day pass: at most dan_udio of the cap for all day passes of
    the UTC day), never past the monthly wallet share. 10.12. (review): under a pilot only the night pass pays (heavy
    Helius reads only 01-06; the day passes, without the night lock, ran beside the night pass with their own `left`),
    and nothing while the pilot waits for a complete measurement or after it stopped."""
    c = approved(c)
    pc = pilot_cfg(c)
    if pc is not None:
        if kind != "night":
            return 0
        r = pilot_row(con, pc["id"])
        if r and r["state"] in ("ceka", "ugasen"):
            return 0
    used = credits_today(con, now)
    cap = int(c["kredita_dan"])
    try:   # 1.12.: the monthly brake (usage/heliuskocnica): half when the pace is too fast, nothing at 95 %
        from usage import heliuskocnica
        cap = int(cap * heliuskocnica.factor(now))
    except Exception:  # noqa: BLE001
        pass
    left = cap - used
    if kind == "day":
        left = min(left, int(cap * float(c["dan_udio"])) - con.execute(
            "SELECT COALESCE(SUM(credits), 0) FROM povijest_runs WHERE kind = 'day' AND ts >= ?",
            (_day0(now),)).fetchone()[0])
    cyc = c.get("kredita_ciklus")
    if cyc is not None:   # 10.12. (Helius plan): the job's own cap, counted from the pilot's start (0: nothing)
        left = min(left, int(cyc) - credits_since(con, cycle_since(con, c, now)))
    return max(0, min(left, int(month_left(con, now))))


# ---------- the pass ---------------------------------------------------------------------------------------------------

class Clock:
    """One wall-clock deadline a pass (fn: time.monotonic; tests pass a fake)."""

    def __init__(self, max_s, fn=None):
        self.fn = fn or time.monotonic
        self.t0, self.max_s = self.fn(), max_s

    def elapsed(self):
        return self.fn() - self.t0

    def over(self):
        return self.max_s is not None and self.elapsed() >= self.max_s


def pass_max_s(c, kind, now):
    """The pass's deadline (s): pass_max_s of its kind. 10.12. (review): under a pilot a night pass sends no paid read
    after the night window (01-06 Zagreb) closes (a pass started at 05:50 ran on to 06:50)."""
    s = float((c.get("pass_max_s") or {}).get(kind) or 300)
    if kind == "night" and pilot_cfg(c) is not None:
        win = night_window(now)
        if win:
            s = min(s, float(max(0, win[1] - int(now))))
    return s


def _as_job():
    """The usage meter's thread-local job name (usage/meter.as_script) for this thread's Helius calls."""
    try:
        from usage import meter
        return meter.as_script(JOB)
    except Exception:  # noqa: BLE001
        import contextlib
        return contextlib.nullcontext()


def stored_due(con, c, now):
    """10.12.: [(wallet, n stored trades, oldest ts, newest ts)] of the due queue wallets that have NO score yet but
    whose trades are already in wallet_trades (score_one stores the pages before it scores; 2.-8.12. it failed right
    after storing them, so the queue paid for the same wallets night after night), best first."""
    failed = int(now) - int(float(c.get("greska_h", DEFAULT["greska_h"])) * 3600)
    return con.execute(
        "SELECT q.wallet, (SELECT COUNT(*) FROM wallet_trades t WHERE t.wallet = q.wallet), (SELECT MIN(ts) FROM "
        "wallet_trades t WHERE t.wallet = q.wallet), (SELECT MAX(ts) FROM wallet_trades t WHERE t.wallet = q.wallet) "
        "FROM povijest_queue q LEFT JOIN wallets w ON w.wallet = q.wallet WHERE q.status NOT LIKE 'preskočen%' AND "
        "w.scored_at IS NULL AND NOT (q.status LIKE 'greška lokalno%' AND COALESCE(q.done_ts, 0) > ?) AND EXISTS "
        "(SELECT 1 FROM wallet_trades t WHERE t.wallet = q.wallet) ORDER BY q.prio, q.added", (failed,)).fetchall()


def stored_unscored(con):
    """10.12.: {wallet} of the queue with no score but with trades already stored: never sent to a paid read (their
    pages were paid once; local_first scores them, whatever pass gets to them)."""
    return {w for (w,) in con.execute(
        "SELECT q.wallet FROM povijest_queue q LEFT JOIN wallets w ON w.wallet = q.wallet WHERE w.scored_at IS NULL AND "
        "EXISTS (SELECT 1 FROM wallet_trades t WHERE t.wallet = q.wallet)")}


# 10.12. (review): a fast wallet's stored trades are separate windows (2.-8.12. it got one page, its newest ~100
# transactions, under 2 h, a night: rpc.BOT_PAGE_HOURS); a gap longer than this, or LOK_GAP_K x its median gap, is a
# hole in what was read, not a pause
LOK_FAST_S = 72          # the median gap of a wallet whose 100-transaction page spans under 2 h
LOK_GAP_MIN_S = 6 * 3600
LOK_GAP_K = 20
# 10.12. (review): the local scoring of a night pass (lane-a heavy lock) at most this long. Until the 2.-8.12. backlog
# of stored, unscored wallets is worked off it ran its 600 s in every hourly night pass (~50 min of the lock a night,
# while tocnost, osobe and kopirljivost queued); it costs no credit, so the lock-free day passes take it.
LOKALNO_NOC_S = 60


def newest_block(ts):
    """The oldest ts of the newest unbroken stretch of a wallet's stored trades (ts ascending, repeats allowed), and
    whether it cut anything. Only a fast wallet (median gap between its distinct trade times under LOK_FAST_S) is cut,
    at its newest gap longer than max(LOK_GAP_MIN_S, LOK_GAP_K x that median): scored as one history its sells that
    fell in a hole stay open positions and its holds look days long. A slower wallet got more pages a night (its read
    reached back to the night before or to the 90 days), so its pauses are real and nothing is cut."""
    t = sorted({int(x) for x in ts if x is not None})
    if len(t) < 3:
        return (t[0] if t else None), False
    import itertools
    import statistics
    gaps = [b - a for a, b in itertools.pairwise(t)]
    med = statistics.median(gaps)
    if med >= LOK_FAST_S:
        return t[0], False
    lim = max(LOK_GAP_MIN_S, LOK_GAP_K * med)
    for i in range(len(gaps) - 1, -1, -1):
        if gaps[i] > lim:
            return t[i + 1], True
    return t[0], False


def local_first(con, c, now, clk, log=print, kind="day"):
    """10.12. (lokalno_prvo): stored_due() scored by the scorer itself from the stored rows (score_one with an empty
    fetched page: no Helius call, 0 credits), within lokalno_udio of the pass time and at most lokalno_max_s. A night
    pass (kind "night") holds the heavy-job lock: at most LOKALNO_NOC_S there; the day passes, without the lock (they
    run every 2 h at night too), do most of it. A fast wallet from its newest unbroken stretch only (newest_block).
    Each scored wallet is noted in povijest_lokalno (the pilot shows their verdicts apart). -> (n, scored, profitable,
    cut)."""
    if not c.get("lokalno_prvo", True):
        return 0, 0, 0, 0
    import run_wallets as rw
    pages, lookback = int(c["najvise_stranica"]), int(c["lookback_d"])
    mx = c.get("lokalno_max_s")
    until = min(float(c.get("lokalno_udio", DEFAULT["lokalno_udio"])) * (clk.max_s or 0),
                float(DEFAULT["lokalno_max_s"] if mx is None else mx))
    if kind == "night":
        until = min(until, float(LOKALNO_NOC_S))
    n = scored = plus = n_cut = 0
    for w, _cnt, oldest, newest in stored_due(con, c, now):
        if clk.max_s is not None and clk.elapsed() >= until:
            break
        start, cut = newest_block([t for (t,) in con.execute("SELECT ts FROM wallet_trades WHERE wallet = ? ORDER BY ts",
                                                             (w,))])
        # history_from = `oldest` of an incomplete read: the scorer then reads the trades from there on
        fetched = {"rows": [], "complete": False, "newest": newest, "oldest": start or oldest, "credits": []}
        n += 1
        try:
            s, _t, _pos = rw.score_one(con, w, pages, now=now, method=METHOD, lookback_d=lookback, fetched=fetched)
        except Exception as e:  # noqa: BLE001 - one wallet never stops the rest
            con.execute("UPDATE povijest_queue SET status=?, done_ts=? WHERE wallet=?",
                        (f"greška lokalno: {type(e).__name__}"[:60], now, w))
            con.commit()
            continue
        if s and s.get("closed"):
            scored += 1
            plus += int((s.get("realized_sol") or 0) > 0)
        n_cut += int(cut)
        con.execute("UPDATE povijest_queue SET status='ocijenjen', done_ts=? WHERE wallet=?", (now, w))
        con.execute("INSERT OR REPLACE INTO povijest_lokalno VALUES (?,?,?,?)",
                    (w, int(now), int((s or {}).get("closed") or 0), int(cut)))
        con.commit()
    return n, scored, plus, n_cut


def _pooled(con, c, now, todo, left, per, clk, swaps=None, log=print):
    """19.11. navečer (2): the queue on wallets/helpool.Pool (workers, default 6; 1 = one at a time): a worker runs
    run_wallets.fetch_swaps (the Helius pages: network only), this thread runs score_one(fetched=...) (wallets.db,
    the DexScreener prices of open positions, the scoring). Each wallet reserves its worst case (per credits) before
    it is dispatched, so `left` is never overshot; no dispatch after the deadline. -> (n, scored, profitable, credits,
    cut, the "dohvat: ..." text)."""
    import run_wallets as rw
    from wallets.helpool import Pool
    pool = Pool(int(c.get("workers") or 1), log, prefix=PREFIX)
    spent = [0]
    st = {"n": 0, "scored": 0, "plus": 0}
    pages, lookback = int(c["najvise_stranica"]), int(c["lookback_d"])
    tasks = []
    for w, _src in todo:
        tasks.append({"wallet": w, "plan": rw.swap_plan(con, w, pages, now, lookback), "cost": per})

    def call(t):   # a worker: the network only (fetch_swaps attaches the credits of a failed call to its error)
        with _as_job():   # 10.12.: usage.db books these Helius calls under the job's own name, not run_wallets.py
            res = rw.fetch_swaps(t["plan"], swaps)
        return res, sum(res["credits"])

    def done(t, res, err):
        w = t["wallet"]
        st["n"] += 1
        if err is not None:
            for x in getattr(err, "credits_list", []) or []:
                rw.wstore.log_credits(con, METHOD, x, w)
            con.execute("UPDATE povijest_queue SET status=?, done_ts=? WHERE wallet=?",
                        (f"greška: {type(err).__name__}"[:60], now, w))
            con.commit()
            return None
        try:
            s, _t, _pos = rw.score_one(con, w, pages, now=now, method=METHOD, lookback_d=lookback, fetched=res)
        except Exception as e:  # noqa: BLE001
            con.execute("UPDATE povijest_queue SET status=?, done_ts=? WHERE wallet=?",
                        (f"greška: {type(e).__name__}"[:60], now, w))
            con.commit()
            return None
        got = sum(res["credits"])
        if s and s.get("closed"):
            st["scored"] += 1
            st["plus"] += int((s.get("realized_sol") or 0) > 0)
        con.execute("UPDATE povijest_queue SET status='ocijenjen', done_ts=?, credits=credits+? WHERE wallet=?",
                    (now, got, w))
        con.commit()
        return None
    try:
        pool.run(tasks, call, left, spent, clk.over, done)
    finally:
        pool.close()
    return st["n"], st["scored"], st["plus"], spent[0], clk.over(), pool.line()


def run(kind="day", now=None, con=None, cfg=None, score=None, clock=None, log=print, swaps=None, **over):
    """One pass. score(con, wallet, max_pages, method, lookback_d) -> (stats, tier, positions): a sequential test hook
    (each wallet its own call); default (19.11. navečer (2)): the bounded pool of _pooled with run_wallets.fetch_swaps
    (swaps: a fake wallets/rpc.wallet_swaps for tests). -> the run dict (also povijest_runs)."""
    from wallets import store as wstore
    now = int(now or time.time())
    c = cfg or config()
    p = paths(**over)
    own = con is None
    con = con or wstore.connect()
    ensure(con)
    c = approved(c)   # 10.12. (review): the approved pilot's caps, whatever config was passed
    clk = Clock(pass_max_s(c, kind, now), clock)
    try:
        hinfo = holders(con, c, now, p.get("holderi_db"))
        stop, why, fresh_stop = stop_of(c, con=con), None, False
        if c.get("ukljuceno") is True and stop is None:   # 10.12.: the pilot's own rules, before any paid call
            why = pilot_check(con, c, now, p, log)
            stop, fresh_stop = (stop_of(c, con=con), True) if why else (None, False)
        if c.get("ukljuceno") is not True or stop is not None:
            # 8.12.: paused: no Helius call, the queue and its state untouched; the free part above stays. 10.12.: also
            # after the pilot stopped itself (the pass that stops it logs only its one "PILOT UGAŠEN SAM" line)
            if stop is not None:
                ln = (f"{PREFIX}pauzirano (pilot se sam ugasio "
                      f"{time.strftime('%d.%m. %H:%M UTC', time.gmtime(stop['ts'] or now))}: {stop['reason']}): bez "
                      f"Helius poziva, red i ocjene ostaju; veliki holderi osvježeni ({hinfo.get('n', 0)})")
            else:
                ln = (f"{PREFIX}pauzirano (prekidač reda povijesti isključen): bez Helius poziva, red i ocjene ostaju; "
                      f"veliki holderi osvježeni ({hinfo.get('n', 0)})")
            loc = (0, 0, 0, 0)
            if stop is not None and c.get("ukljuceno") is True:
                # 10.12. (review): pages already paid for are still scored after the pilot stopped (0 credits)
                loc = local_first(con, c, now, clk, log, kind)
                ln += _local_part(con, loc, bool(c.get("lokalno_prvo", True)))
            if not fresh_stop:
                log(ln)
            _holders_file(con, hinfo, now)
            return {"n": 0, "scored": 0, "profitable": 0, "credits": 0, "left": None, "by": {}, "secs": 0.0,
                    "cut": False, "holders": hinfo, "line": ln, "paused": True, "stopped": stop is not None,
                    "local": {"n": loc[0], "scored": loc[1], "profitable": loc[2], "cut": loc[3]}}
        build_queue(con, p, c, now)
        loc = local_first(con, c, now, clk, log, kind)   # 10.12.: stored pages first, 0 credits
        todo = due(con, c, now)
        waiting = stored_unscored(con) if c.get("lokalno_prvo", True) else set()
        if waiting:   # 10.12.: a wallet whose pages we already hold is never paid for again; it waits for local_first
            todo = [x for x in todo if x[0] not in waiting]
        left = budget(con, c, now, kind)
        per = 10 * (int(c["najvise_stranica"]) + 2)
        n = n_scored = n_plus = spent = 0
        cut = False
        pool_line = None
        if score is None:   # 19.11. navečer (2): the Helius calls on a bounded pool, the scoring here
            try:
                from wallets import rpc
                rpc.LIMIT.set_rps(float(c.get("helius_rps") or 8))
            except Exception:  # noqa: BLE001
                pass
            if left >= per:   # 10.12.: nothing fits (a day pass under the pilot, a spent cap): no plan, no pool
                r = _pooled(con, c, now, todo, left, per, clk, swaps, log)
                n, n_scored, n_plus, spent, cut, pool_line = r
            todo = []
        for w, src in todo:
            if clk.over():
                cut = True
                break
            if spent + per > left:
                break
            before = con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits WHERE wallet = ? AND method = ?",
                                 (w, METHOD)).fetchone()[0]
            try:
                s, _t, _pos = score(con, w, int(c["najvise_stranica"]), METHOD, int(c["lookback_d"]))
            except Exception as e:  # noqa: BLE001 - one wallet never stops the rest
                con.execute("UPDATE povijest_queue SET status=?, done_ts=? WHERE wallet=?",
                            (f"greška: {type(e).__name__}"[:60], now, w))
                n += 1
                continue
            got = con.execute("SELECT COALESCE(SUM(credits), 0) FROM helius_credits WHERE wallet = ? AND method = ?",
                              (w, METHOD)).fetchone()[0] - before
            spent += got
            n += 1
            if s and s.get("closed"):
                n_scored += 1
                n_plus += int((s.get("realized_sol") or 0) > 0)
            con.execute("UPDATE povijest_queue SET status='ocijenjen', done_ts=?, credits=credits+? WHERE wallet=?",
                        (now, got, w))
            con.commit()
        if pilot_cfg(c) is not None:   # 10.12. (review): the pilot's counts from the stored rows
            pilot_sync(con, c, now)
        rest = due(con, c, now)
        by = {}
        for _w, src in rest:
            g = GROUP[src]
            by[g] = by.get(g, 0) + 1
        secs = round(clk.elapsed(), 1)
        used = credits_today(con, now)
        local = _local_part(con, loc, bool(waiting))
        ln = (f"{PREFIX}obrađeno {n} (red {len(rest)}: prije pumpe {by.get('prije pumpe', 0)}, rani kupci "
              f"{by.get('rani kupci', 0)}, holderi {by.get('holderi', 0)}), u plusu {n_plus} od {n_scored} ocijenjenih, "
              f"Helius {used:,}/{int(c['kredita_dan']):,}, trajanje {secs:.0f} s"
              + (f"; prekinuto na vremenskoj granici {clk.max_s:.0f} s" if cut else "")
              + local
              + _pilot_part(con, c, now)
              + (f"; {pool_line}" if pool_line else ""))
        con.execute("INSERT INTO povijest_runs VALUES (?,?,?,?,?,?,?,?,?)",
                    (now, kind, n, n_scored, n_plus, spent, secs, int(cut), ln))
        con.commit()
        log(ln)
        _holders_file(con, hinfo, now)
        return {"n": n, "scored": n_scored, "profitable": n_plus, "credits": spent, "left": len(rest), "by": by,
                "secs": secs, "cut": cut, "holders": hinfo, "line": ln, "paused": False, "stopped": False,
                "local": {"n": loc[0], "scored": loc[1], "profitable": loc[2], "cut": loc[3]}}
    finally:
        if own:
            con.close()


def _local_part(con, loc, waiting):
    """"; iz već spremljenih tradeova bez Helius poziva: ..." for the pass line ("" when nothing was or waits)."""
    if not (loc[0] or waiting):
        return ""
    left_local = len(stored_unscored(con)) if waiting else 0
    return (f"; iz već spremljenih tradeova bez Helius poziva: obrađeno {loc[0]}, u plusu {loc[2]} od "
            f"{loc[1]} ocijenjenih" + (f" ({loc[3]} samo iz najnovijeg neprekinutog dijela)" if loc[3] else "")
            + (f", čeka još {left_local}" if left_local else ""))


STATE_HR = {"radi": "radi", "prosao": "prošao provjeru presude",
            "ceka": "čeka potpuno mjerenje kopirljivosti, bez plaćenih čitanja", "ugasen": "sam se ugasio"}


def _pilot_part(con, c, now):
    """"; pilot <id> (<state>): ciklus <used>/<cap>[, prva noć ...]" for the pass line, "" without a pilot."""
    pc = pilot_cfg(c)
    if pc is None:
        return ""
    r = pilot_row(con, pc["id"]) or {}
    cap = c.get("kredita_ciklus")
    used = credits_since(con, cycle_since(con, c, now))
    st = STATE_HR.get(r.get("state"), r.get("state") or "?")
    night = ""
    if r.get("night_date"):
        night = (f", prva noć {r['night_date']}: ocijenjeno {r.get('night_scored') or 0} od {r.get('night_n') or 0} "
                 f"plaćenih" + ("" if r.get("night_ok") else
                                " (provjera nakon noći)" if (r.get("night_n") or 0) >= pc["min_n"] else
                                f" (presuda od {pc['min_n']} plaćenih, broji i sljedeće noći)"))
    check = ""
    if r.get("first_paid_ts") and r.get("check_ts") is None:
        check = time.strftime(", provjera presude od %d.%m. %H:%M UTC", time.gmtime(r["first_paid_ts"] + pc["dana"] * D))
    elif r.get("check_ts"):
        check = (f", presudu ima {r.get('with_verdict') or 0} od {r.get('seen') or 0} izmjerenih plaćenih"
                 + (f" (lokalno ocijenjeni, nisu u pravilu: {r.get('lok_verdict') or 0} od {r.get('lok_seen') or 0})"
                    if r.get("lok_seen") else ""))
    end = time.strftime(", plaća samo noću 01-06, do %d.%m.", time.gmtime(pc["do"] + 12 * 3600)) if pc["do"] else \
        ", plaća samo noću 01-06"
    return f"; pilot {pc['id']} ({st}): ciklus {used:,}/{int(cap):,}" + night + check + end if cap else \
        f"; pilot {pc['id']} ({st})" + night + check + end


def _holders_file(con, hinfo, now):
    try:
        os.makedirs(os.path.join(ROOT, "output"), exist_ok=True)
        with open(os.path.join(ROOT, "output", "veliki_holderi.md"), "w", encoding="utf-8") as f:
            f.write(holders_md(con, hinfo, now))
    except OSError:
        pass


def status(path=None, now=None):
    """For the UI (read-only): {"queue": {source: n waiting}, "skipped": n, "scored": n wallets with a score,
    "scored_povijest": n read by this job, "profitable": n of those with realized SOL > 0, "credits_today": int,
    "cap_day": int, "last": {"ts", "kind", "n", "scored", "profitable", "credits", "secs", "cut", "line"} or None,
    "holders": n wallets in veliki_holderi, "ukljuceno": bool (8.12.: the queue's own switch; False = paused; 10.12.:
    also False once the pilot stopped itself), "pilot": pilot_status() or None (10.12.)}. Empty numbers before the
    first pass."""
    from wallets import store as wstore
    now = int(now or time.time())
    c = config()
    out = {"queue": {s: 0 for s in SOURCES}, "skipped": 0, "scored": 0, "scored_povijest": 0, "profitable": 0,
           "credits_today": 0, "cap_day": int(c["kredita_dan"]), "last": None, "holders": 0,
           "ukljuceno": enabled(c, path=path or wstore.DB), "pilot": None}
    con = _ro(path or wstore.DB)
    if con is None:
        return out
    try:
        try:   # 10.12.: the pilot's state, the cycle cap and the reason it stopped itself
            out["pilot"] = pilot_status(con, c, now, _reading_ro())
        except sqlite3.Error:
            out["pilot"] = None
        fresh = now - int(float(c["refresh_d"]) * 86400)
        for s, n in _q(con, "SELECT q.source, COUNT(*) FROM povijest_queue q LEFT JOIN wallets w ON w.wallet = q.wallet "
                            "WHERE q.status NOT LIKE 'preskočen%' AND (w.scored_at IS NULL OR w.scored_at < ?) "
                            "GROUP BY q.source", (fresh,)):
            out["queue"][s] = n
        out["skipped"] = (_q(con, "SELECT COUNT(*) FROM povijest_queue WHERE status LIKE 'preskočen%'") or [(0,)])[0][0]
        out["scored"] = (_q(con, "SELECT COUNT(*) FROM wallets WHERE scored_at IS NOT NULL") or [(0,)])[0][0]
        rows = _q(con, "SELECT w.stats FROM povijest_queue q JOIN wallets w ON w.wallet = q.wallet WHERE q.status = "
                       "'ocijenjen' AND w.stats IS NOT NULL")
        out["scored_povijest"] = len(rows)
        out["profitable"] = sum(1 for (s,) in rows if (json.loads(s or "{}").get("realized_sol") or 0) > 0)
        out["credits_today"] = (_q(con, "SELECT COALESCE(SUM(credits), 0) FROM helius_credits WHERE method = ? AND "
                                        "ts >= ?", (METHOD, _day0(now))) or [(0,)])[0][0]
        last = _q(con, "SELECT ts, kind, n, scored, profitable, credits, secs, cut, line FROM povijest_runs ORDER BY ts "
                       "DESC, rowid DESC LIMIT 1")
        if last:
            out["last"] = dict(zip(("ts", "kind", "n", "scored", "profitable", "credits", "secs", "cut", "line"), last[0]))
            out["last"]["cut"] = bool(out["last"]["cut"])
        out["holders"] = (_q(con, "SELECT COUNT(DISTINCT wallet) FROM veliki_holderi") or [(0,)])[0][0]
    finally:
        con.close()
    return out


def group_history(members, wallet_db=None):
    """19.11. (feed back, REPORT ONLY: never a selection rule): the members' own scored history -> {"n_members",
    "n_scored", "realized_sol", "profitable_share"}."""
    from wallets import store as wstore
    con = _ro(wallet_db or wstore.DB)
    out = {"n_members": len(members), "n_scored": 0, "realized_sol": 0.0, "profitable_share": None}
    if con is None or not members:
        if con is not None:
            con.close()
        return out
    try:
        ms = sorted(members)
        rows = []
        for i in range(0, len(ms), 400):
            ch = ms[i:i + 400]
            rows += _q(con, f"SELECT stats FROM wallets WHERE stats IS NOT NULL AND wallet IN ({','.join('?' * len(ch))})",
                       ch)
    finally:
        con.close()
    real = [json.loads(s or "{}").get("realized_sol") or 0.0 for (s,) in rows]
    out["n_scored"] = len(real)
    out["realized_sol"] = round(sum(real), 3)
    out["profitable_share"] = round(sum(1 for x in real if x > 0) / len(real), 3) if real else None
    return out
