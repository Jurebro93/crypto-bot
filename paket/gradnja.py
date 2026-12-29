"""The graduation data set: builder of the files a company or a researcher can license (21.12.2026, owner: "Moze sve").

What it writes, into <data dir>/paket/ (each file to a temp name, then os.replace; only the newest version is kept):
  graduations.csv.gz    one row per graduation of the tracker's sample (longtail.lt2.fates), dead tokens included
  first_buyers.csv.gz   one row per (token, rank 1-10) for the pools whose first buyers were read
  sample.csv            200 rows of graduations chosen by time only, price columns blank
  README.txt            every column, the limits of the data, the temporary licence
  stanje.json           the build's numbers: THE ONLY THING ANY PAGE READS (ui/paketstr.py)
  tajna                 32 random bytes made once (mode 0600): the key of the wallet ids

Rules of this file:
- It reads survival.db and hkfirstbuyers.db read-only (mode=ro) and never writes to them. No network, no paid call.
- Wallets leave this module only as stable ids (w_ + 12 hex of an HMAC of the address); no address is written to any
  file, to stanje.json or to a log line. A path with real addresses does not exist (owner question, not decided).
- Earlier-record counts are point in time, by ONE rule for creators and buyers (finished_before): an earlier token
  counts as finished when its first week ended before this token graduated.
- No internal rule leaves it: no crash variants, no flags, no thresholds; facts with their definitions only.
- The frozen tracker modules (longtail.*) are imported only inside build(), which runs in the night child
  (run_paket.py izradi under the heavy lane). The starter and the pages import this module without them.
Switch: PAKET_GRADI (default off; "1" = the night starter may build). Read by gradi_on() only.
"""
import bisect
import calendar
import csv
import functools
import glob
import gzip
import hashlib
import hmac
import io
import json
import os
import sqlite3
import time

H = 3600
DAY = 86400
WEEK = 7 * DAY
DIR_NAME = "paket"
STATE = "stanje.json"
GRAD = "graduations.csv.gz"
FIRST = "first_buyers.csv.gz"
README = "README.txt"
SAMPLE = "sample.csv"
SECRET = "tajna"
FILES = (GRAD, FIRST, README, SAMPLE)          # what the owner can download, in this order
STATE_V = 1
MIN_GAP_S = 6 * DAY          # a new build at most this often, and only when there is newer data
ENDED_S = 2 * DAY            # the newest graduation older than this at build time: collection has stopped
WEEK_H = 168
PRICE_AGES = (("price_x_24h", 24), ("price_x_3d", 72), ("price_x_7d", 168))
GRAD_COLS = ("token", "pool", "launchpad", "name", "graduated_utc", "seen_live", "first_seen_age_h", "fdv_start_usd",
             "death_age_h", "known_to_age_h", "cause", "crash_minute", "peak_x", "price_x_24h", "price_x_3d",
             "price_x_7d", "creator_id", "creator_source", "creator_earlier_graduations", "creator_earlier_finished",
             "creator_earlier_dead_7d", "first_buyers_source", "first_buyers_n")
FIRST_COLS = ("token", "rank", "seconds_after_graduation", "buyer_id", "buyer_is_ordinary_key", "source",
              "buyer_earlier_first10_tokens", "buyer_earlier_2x_7d", "buyer_earlier_dead_7d")
SAMPLE_BLANK = ("fdv_start_usd", "peak_x", "price_x_24h", "price_x_3d", "price_x_7d")   # until the terms are confirmed
SAMPLE_HALF = 100
SAMPLE_MIN_AGE_D = 9         # the tracked day of the sample: as the tracker's own sample list (ui/longtailpub)
SAMPLE_MIN_ROWS = 50
SAMPLE_LOOKBACK = 45
STALE_TMP_S = 3600
METHOD_URL = "https://memesonar.app/graduation-survival#method"
# The two definitions as the tracker's public method box prints them (ui/longtailpub.T["en"]: m_dead, m_rug). A test
# pins these to the page, so the README never says something the public method does not.
DEAD_RULE = ("From the first moment the price is below a tenth of the graduation price, or, after the first day, less "
             "than $500 was traded in a day, or the pool is gone. An hour or a day without trades counts as no "
             "volume. After the first week we check once a day, up to 90 days.")
RUG_RULE = ("In its first 6 hours the price fell 80% or more within 5 minutes and never came back to half of the level "
            "before the fall.")
LICENCE = ("Licensed to the named customer for internal research and models. Do not publish or pass on the files. "
           "Credit: MemeSonar, memesonar.app. Prices and market caps: CoinGecko on-chain API (GeckoTerminal). "
           "Historical measurements, not financial advice.")
# Where a token's first buyers come from, as the files name it (the tracker's own source keys stay inside): the two
# kinds of read name different accounts as "the buyer", so the files never mix them without saying which is which.
SOURCE_NAME = {"gecko": "trades", "trades": "trades_30m", "helius": "chain_history"}
OTHER = "other"              # a source this file has no name for yet: printed as such and explained in README
CREATOR_SOURCES = ("gt", "curve", "launchlab", "dbc")   # the tracker's creator reads (a test keeps it equal to lt2's)
# The lower-bound sentence, with the month the tracking began (counts.tracked_since); without a tracked row the
# sentence has no month. Croatian: ui/paketstr.
LOWER_BOUND = ("Earlier-record counts cover only tokens in this file. Before {month} the file holds a small part "
               "of all graduations, so these counts are lower bounds.")
LOWER_BOUND_0 = ("Earlier-record counts cover only tokens in this file. The file holds a small part of all "
                 "graduations, so these counts are lower bounds.")
# 28.12.: the times in which the tracker followed only a random part of the new graduations (longtail/lt2.uzorak; counts.random)
LOWER_RANDOM = (" Of the graduations {kad} the file holds a random sample, {dio}, chosen by the address, so the counts are "
                "lower bounds there too.")
MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")
MIN_N = 20                   # a share is put into words only from this many tokens (as the tracker's smallest group)


# ---------- light part: the switch, the paths, the state (starter and pages) ---------------------------------------

def gradi_on():
    """The owner's build switch: exactly "1" is on. Off: the starter ends at once and nothing is written."""
    return os.environ.get("PAKET_GRADI", "").strip() == "1"


def dir_path():
    return os.path.join(os.environ.get("DATA_DIR", "."), DIR_NAME)


def file_path(name, base=None):
    return os.path.join(base or dir_path(), name)


def read_state(base=None):
    """The newest build's stanje.json as a dict, or None (no build yet, unreadable, another version). Never raises."""
    try:
        with open(file_path(STATE, base), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("v") != STATE_V or not isinstance(d.get("files"), dict):
        return None
    return d


def db_path():
    """The tracker's database, resolved as longtail.lt2.db_path does (repeated here so the starter imports nothing of
    the tracker; a test keeps the two equal)."""
    if os.environ.get("LONGTAIL_DB"):
        return os.environ["LONGTAIL_DB"]
    base = os.environ.get("LONGTAIL_DIR") or os.path.join(os.environ.get("DATA_DIR", "."), "longtail_data")
    return os.path.join(base, "survival.db")


def _ro(path):
    """A read-only connection (never creates a file); None when the database is not there or not readable."""
    if not path or not os.path.isfile(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        return None


def newest_created(db=None):
    """The newest pools.created_ts of the tracker's database (one indexed read), or None."""
    con = _ro(db or db_path())
    if con is None:
        return None
    try:
        r = con.execute("SELECT MAX(created_ts) FROM pools").fetchone()
        return int(r[0]) if r and r[0] is not None else None
    except sqlite3.Error:
        return None
    finally:
        con.close()


def interrupted(st, base=None):
    """Did a build stop between its file moves? Yes when a temp file is left in the folder, or a file is missing or
    its size is not the one stanje.json states (a directory listing and four stat calls; never raises)."""
    folder = base or dir_path()
    try:
        if any(n.endswith(".tmp") for n in os.listdir(folder)):
            return True
    except OSError:
        return False
    for name in FILES:
        want = (st["files"].get(name) or {}).get("bytes") if isinstance(st["files"].get(name), dict) else None
        try:
            if want is None or os.path.getsize(file_path(name, base)) != want:
                return True
        except OSError:
            return True
    return False


def due(now=None, base=None, db=None):
    """Is a build due? Yes when there is none yet, or the last one was interrupted (the files and stanje.json no
    longer belong together); else only when the tracker holds a graduation newer than the build's data AND the last
    build is at least MIN_GAP_S old (a frozen source is never rebuilt)."""
    st = read_state(base)
    if st is None or interrupted(st, base):
        return True
    now = time.time() if now is None else now
    if now - (st.get("built_ts") or 0) < MIN_GAP_S:
        return False
    newest = newest_created(db)
    return newest is not None and newest > (st.get("data_to_ts") or 0)


# ---------- ids -----------------------------------------------------------------------------------------------------

def _secret(base):
    """The 32 random bytes behind the wallet ids, made once (mode 0600) and never rewritten: the same wallet keeps
    its id in every later version."""
    path = file_path(SECRET, base)

    def read():
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except FileNotFoundError:
            return None
        if len(raw) != 32:
            # never made anew silently: a new key would change every wallet id of every later version
            raise RuntimeError(f"the id key file {path} is damaged ({len(raw)} bytes, 32 expected): restore it from a "
                               "backup, or remove it to start new wallet ids")
        return raw

    raw = read()
    if raw is not None:
        return raw
    raw = os.urandom(32)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, raw)
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(tmp, path)       # all 32 bytes or no file; never over a key that is already there
        except FileExistsError:
            return read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return raw


def wallet_id(secret, wallet):
    return "w_" + hmac.new(secret, wallet.encode("utf-8"), hashlib.sha256).hexdigest()[:12]


def ids_mark(secret):
    """First 8 hex of sha256(secret): two versions with the same mark can be joined on their ids."""
    return hashlib.sha256(secret).hexdigest()[:8]


# ---------- the one point-in-time rule ---------------------------------------------------------------------------

def finished_before(earlier_created_ts, this_created_ts):
    """An earlier token counts as finished for this one when its first week ended before this token graduated."""
    return earlier_created_ts + WEEK < this_created_ts


def dead_7d(row):
    """Seen dead within its first 168 hours (the tracker's rule for "dead", DEAD_RULE)."""
    return row["event"] is not None and row["event"] <= WEEK_H


def creator_counters(rows):
    """{pool: (earlier, finished, dead_7d)} for the rows with a known creator. earlier = the creator's graduations in
    this file created strictly before this one; finished = those of them whose first week had ended by then
    (finished_before); dead_7d = the finished ones seen dead within their first week."""
    by = {}
    for r in rows:
        if r.get("creator"):
            by.setdefault(r["creator"], []).append(r)
    out = {}
    for items in by.values():
        items.sort(key=lambda r: r["created_ts"] or 0)
        ts = [r["created_ts"] or 0 for r in items]
        dead = [0]
        for r in items:
            dead.append(dead[-1] + int(dead_7d(r)))
        for r, c in zip(items, ts):
            k = bisect.bisect_left(ts, c - WEEK)       # ts[i] + WEEK < c  <=>  ts[i] < c - WEEK
            out[r["pool"]] = (bisect.bisect_left(ts, c), k, dead[k])
    return out


def buyer_counters(fcon, by_wallet):
    """{(pool, rank): (n, x2, dead)}: each first buyer's earlier record at the moment of this token's graduation.

    fcon: the first-buyer file (table rec: wallet, fin_ts = the token's graduation + 7 days, pool, x2, dead).
    by_wallet: {wallet: [(created_ts, pool, rank)]} of the buyers in the file. Counted are the wallet's rec rows with
    fin_ts < created_ts and another pool: the rule of the token check (longtail/check.py _first10), written as
    finished_before. One ordered pass over rec with running counters per wallet, never one COUNT per row."""
    out = {}
    if fcon is None:
        return out

    def close(wallet, recs):
        want = by_wallet.get(wallet)
        if not want:
            return
        i = n = x2 = dead = 0
        own = {}
        for fin_ts, pool, _x2, _dead in recs:
            own.setdefault(pool, []).append((fin_ts, _x2, _dead))
        for created, pool, rank in sorted(want):
            while i < len(recs) and finished_before(recs[i][0] - WEEK, created):
                n, x2, dead = n + 1, x2 + recs[i][2], dead + recs[i][3]
                i += 1
            mine = [x for x in own.get(pool, ()) if finished_before(x[0] - WEEK, created)]
            out[(pool, rank)] = (n - len(mine), x2 - sum(x[1] for x in mine), dead - sum(x[2] for x in mine))

    try:
        cur = fcon.execute("SELECT wallet, fin_ts, pool, x2, dead FROM rec ORDER BY wallet, fin_ts, pool")
    except sqlite3.Error:
        cur = ()
    wallet, recs = None, []
    for w, fin_ts, pool, x2, dead in cur:
        if w != wallet:
            close(wallet, recs)
            wallet, recs = w, []
        if w in by_wallet:
            recs.append((int(fin_ts), pool, int(x2 or 0), int(dead or 0)))
    close(wallet, recs)
    for w, want in by_wallet.items():          # a buyer with no finished token at all
        for _created, pool, rank in want:
            out.setdefault((pool, rank), (0, 0, 0))
    return out


# ---------- cells ---------------------------------------------------------------------------------------------------

def _num(v, nd=2):
    """A number as the files print it: blank for None, no trailing zeros."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int):
        return str(v)
    s = f"{float(v):.{nd}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def safe_cell(text):
    """A token name for a CSV cell: one line, and no formula runs when the file is opened in a sheet."""
    s = " ".join(str(text or "").split())
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def _utc(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _month(ts):
    return time.strftime("%Y-%m", time.gmtime(ts))


def creator_source(key):
    """The creator read as the file names it: the tracker's own key, "other" for one README has no line for."""
    return "" if not key else (key if key in CREATOR_SOURCES else OTHER)


def grad_row(r, live, ids, cc, fb_src, fb_n):
    """One line of graduations.csv.gz (a list in the order of GRAD_COLS) from a fates row. live: lt2._complete(r);
    ids: wallet -> id; cc: the creator counters of this pool or None; fb_src / fb_n: where its first buyers come from
    and how many are in the other file."""
    known = r["known_h"]
    px = r.get("px") or {}
    prices = [(_num(px.get(str(age)), 4) if known is not None and age <= known else "") for _c, age in PRICE_AGES]
    who = r.get("creator")
    return [r["token"] or "", r["pool"], r["launchpad"] or "", safe_cell(r["name"]), _utc(r["created_ts"]),
            "1" if live else "0", _num(r["entry_h"]), _num(r["fdv0"], 0), _num(r["event"]), _num(known),
            r["cause"] or "", _num(r["crash_min"], 1), _num(r["peak_x"]), *prices,
            ids(who) if who else "", creator_source(r.get("creator_src")) if who else "",
            *((str(cc[0]), str(cc[1]), str(cc[2])) if who and cc else ("", "", "")),
            fb_src or "", str(fb_n) if fb_src else ""]


# ---------- the sample --------------------------------------------------------------------------------------------

def sample_pick(rows, live, since, now, uz=lambda od, do: []):
    """(tracked rows, earlier rows, tracked day, earlier month) of the free sample, chosen by time only.

    Tracked half: the first SAMPLE_HALF by graduation time of the newest UTC day whose tracked graduations are all at
    least SAMPLE_MIN_AGE_D days old and number at least SAMPLE_MIN_ROWS (else the fullest such day of the newest
    SAMPLE_LOOKBACK: the day rule of the tracker's public sample list; MIN_N on a day of its random sample, uz(from, to) as
    lt2.uzorak). Earlier half: the first SAMPLE_HALF by graduation time of the last calendar month before tracking began
    (`since`), from the rows found later."""
    limit = (int(now) - SAMPLE_MIN_AGE_D * DAY) // DAY * DAY
    days = {}
    for r in rows:
        if live[r["pool"]] and r["created_ts"] < limit:
            days.setdefault(r["created_ts"] // DAY, []).append(r)
    best = None
    for d in sorted(days, reverse=True)[:SAMPLE_LOOKBACK]:
        if best is None or len(days[d]) > len(days[best]):
            best = d
        if len(days[d]) >= (MIN_N if uz(d * DAY, (d + 1) * DAY) else SAMPLE_MIN_ROWS):
            best = d
            break
    tracked = sorted(days[best], key=lambda r: (r["created_ts"], r["pool"]))[:SAMPLE_HALF] if best is not None else []
    months = {}
    for r in rows:
        if not live[r["pool"]] and (since is None or r["created_ts"] < _month_start(since)):
            months.setdefault(_month(r["created_ts"]), []).append(r)
    month = max(months) if months else None
    earlier = sorted(months[month], key=lambda r: (r["created_ts"], r["pool"]))[:SAMPLE_HALF] if month else []
    return tracked, earlier, (_day(best * DAY) if best is not None else None), month


def _month_start(ts):
    t = time.gmtime(ts)
    return calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0))


def _month_end(ts):
    t = time.gmtime(ts)
    return calendar.timegm((t.tm_year + (t.tm_mon == 12), t.tm_mon % 12 + 1, 1, 0, 0, 0))


def sample_text(tracked, earlier, day, month, lines, uz=lambda od, do: []):
    """The sample file: one comment line with the rule, the header, the rows with their price columns blank."""
    blank = [GRAD_COLS.index(c) for c in SAMPLE_BLANK]
    buf = io.StringIO()
    of = "in our random sample of" if tracked and uz(tracked[-1]["created_ts"], tracked[-1]["created_ts"] + 1) else "of"
    buf.write(f"# MemeSonar graduation data set, free sample: the first {SAMPLE_HALF} graduations by time {of} {day or '-'} "
              f"(UTC), a day we tracked from the first hour, and the first {SAMPLE_HALF} by time of {month or '-'}, the "
              "last calendar month before tracking began. Chosen by time only. Price columns are left empty in the "
              "sample. Historical measurements, not financial advice.\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(GRAD_COLS)
    n = 0
    for r in list(tracked) + list(earlier):
        line = list(lines[r["pool"]])
        for i in blank:
            line[i] = ""
        w.writerow(line)
        n += 1
    return buf.getvalue(), n


# ---------- numbers for the pages -------------------------------------------------------------------------------

def _per_day(n, first_ts, last_ts, month):
    """Graduations per day of one month, over the days of it inside [first_ts, last_ts]."""
    y, m = int(month[:4]), int(month[5:7])
    start = calendar.timegm((y, m, 1, 0, 0, 0))
    lo = max(start, first_ts // DAY * DAY)
    hi = min(_month_end(start), (last_ts // DAY + 1) * DAY)
    return round(n / max(1.0, (hi - lo) / DAY), 1)


def _alive7(rows):
    """(alive, n): of the graduations whose first week is known (seen dead in it, or followed to its end), how many
    were not seen dead in it. Used only to decide whether one sentence of the description is shown."""
    n = alive = 0
    for r in rows:
        if dead_7d(r):
            n += 1
        elif r["known_h"] is not None and r["known_h"] >= WEEK_H:
            n += 1
            alive += 1
    return alive, n


def counts(rows, live, now, cc, fb_src, fb_rows, capture):
    """The counts block of stanje.json. fb_rows: {pool: [(rank, wallet, ts)]}. Counts only; no address, no id.
    tracked and tracked_since are one thing: every tracked row graduated on or after tracked_since (the day of the
    first tracked graduation), whatever days without live collection lie between."""
    tracked = [r for r in rows if live[r["pool"]]]
    later = [r for r in rows if not live[r["pool"]]]
    ts = [r["created_ts"] for r in rows]
    with_fb = [r for r in rows if fb_rows.get(r["pool"])]
    by_src, busy = {}, {}
    for r in with_fb:
        by_src[fb_src[r["pool"]]] = by_src.get(fb_src[r["pool"]], 0) + 1
        for _rank, w, _t in fb_rows[r["pool"]]:
            busy[w] = busy.get(w, 0) + 1
    lp = {}
    for r in rows:
        lp[r["launchpad"] or "other"] = lp.get(r["launchpad"] or "other", 0) + 1
    months = {}
    for r in rows:
        m = months.setdefault(_month(r["created_ts"]), {"n": 0, "tracked": 0, "later": 0, "creator": 0, "first": 0})
        m["n"] += 1
        m["tracked" if live[r["pool"]] else "later"] += 1
        m["creator"] += 1 if r.get("creator") else 0
        m["first"] += 1 if fb_rows.get(r["pool"]) else 0
    month_rows = [{"key": k, "n": v["n"], "per_day": _per_day(v["n"], min(ts), max(ts), k), "tracked": v["tracked"],
                   "creator_known": v["creator"], "first_buyers_known": v["first"]} for k, v in sorted(months.items())]
    lts = [r["created_ts"] for r in later]
    later_pd = [_per_day(v["later"], min(lts), max(lts), k) for k, v in sorted(months.items()) if v["later"]]
    tts = [r["created_ts"] for r in tracked]
    a_t, n_t = _alive7(tracked)
    a_l, n_l = _alive7(later)
    out = {"all": len(rows), "tracked": len(tracked),
           "tracked_7d": sum(1 for r in tracked if r["created_ts"] + WEEK <= now),
           "tracked_since": _day(min(tts)) if tts else None,
           "tracked_to": _day(max(tts)) if tts else None,
           "later": len(rows) - len(tracked),
           "later_from": _day(min(lts)) if lts else None, "later_to": _day(max(lts)) if lts else None,
           "later_per_day_min": min(later_pd) if later_pd else None,
           "later_per_day_max": max(later_pd) if later_pd else None,
           "creator_known": sum(1 for r in rows if r.get("creator")),
           "creators": len({r["creator"] for r in rows if r.get("creator")}),
           "with_creator_record": sum(1 for r in rows if r.get("creator") and cc.get(r["pool"], (0, 0, 0))[1] > 0),
           "first_buyers_known": len(with_fb), "first_buyers_by_source": dict(sorted(by_src.items())),
           "buyers": len(busy), "busiest_buyers": sorted(busy.values(), reverse=True)[:3],
           "launchpads": dict(sorted(lp.items(), key=lambda x: (-x[1], x[0]))),
           "rug_read": sum(1 for r in rows if r["rug"] is not None),
           "alive_7d": {"tracked": round(a_t / n_t, 4) if n_t else None, "tracked_n": n_t,
                        "later": round(a_l / n_l, 4) if n_l else None, "later_n": n_l}}
    if capture and capture.get("missed_live") is not None:
        out["capture"] = {"missed_live": capture["missed_live"], "hours": capture["hours"],
                          "since": _day(capture["since_ts"]), "n": capture["ours"],
                          "extra": capture.get("extra")}       # extra: capture_extra(), set by build()
    return out, month_rows


def capture_extra(con):
    """The graduations of the capture check that only the source list had (not in our live record): the `extra` of
    the same reads lt2._capture sums (per watched hour and DEX the earliest read at 7 days or later), so that
    extra / (ours + extra) is the share the tracker reports. None when the table is not there."""
    try:
        cur = con.execute("SELECT hour_ts, dex, read_ts, extra FROM capture ORDER BY hour_ts, dex, read_ts")
        best = {}
        for hour, dex, read, extra in cur:
            if read - hour >= WEEK and (hour, dex) not in best:
                best[(hour, dex)] = extra or 0
    except sqlite3.Error:
        return None
    return sum(best.values()) if best else None


def capture_shown(c):
    """The capture figure of a counts block when it may be put into words: it exists and stands on at least MIN_N
    graduations (ours and the ones only the source list had). Else None."""
    cap = c.get("capture")
    if not isinstance(cap, dict) or cap.get("missed_live") is None:
        return None
    if not isinstance(cap.get("n"), int) or not isinstance(cap.get("extra"), int) or cap["n"] + cap["extra"] < MIN_N:
        return None
    return cap


def lower_bound(c):
    """The lower-bound sentence (English) for a counts block: the month comes from the build, never from the code."""
    day = c.get("tracked_since")
    if not day:
        return LOWER_BOUND_0
    return LOWER_BOUND.format(month=f"{MONTHS_EN[int(day[5:7]) - 1]} {day[:4]}") + lower_random(LOWER_RANDOM, c, "en", _day)


def lower_random(text, c, lang, day):
    """The sentence on the random sample of a counts block, "" without one. day(ts): a day as the caller writes it."""
    if not c.get("random"):
        return ""
    from longtail import lt2
    fmt = lambda ts, _lang: day(ts)   # noqa: E731
    return text.format(kad=lt2.kada(c["random"], lang, fmt), dio=lt2.dio(c["random"], lang, fmt))


# ---------- README --------------------------------------------------------------------------------------------------

def _s(n, word):
    """English noun after a count: 1 row, 2 rows."""
    return word if n == 1 else word + "s"


def readme_text(st):
    c = st["counts"]
    src = c["first_buyers_by_source"]
    cap = capture_shown(c)
    cap_line = (f"In a check of {cap['hours']:,} watched {_s(cap['hours'], 'hour')} since {cap['since']} "
                f"({cap['n'] + cap['extra']:,} graduations), {cap['missed_live'] * 100:.0f}% of "
                "the graduations the source list showed a week later were not in our live record.\n" if cap else "")
    n_sample = st['files'][SAMPLE]['rows']
    no_cr, no_fb = c['all'] - c['creator_known'], c['all'] - c['first_buyers_known']
    return f"""MemeSonar graduation data set
Version {st['version']}. Data from {st['data_from']} to {st['data_to']} (UTC). First buyers read up to {st['first_buyers_to'] or '-'}.
This is a frozen historical file: nothing here promises an update.

WHAT IT IS
Tokens we recorded after they graduated from a launchpad (finished the bonding curve and got their own trading pool),
almost all from pump.fun. One row per token in graduations.csv.gz, dead tokens included. first_buyers.csv.gz holds the
first buyers of each token, up to 10. sample.csv is a free sample of {n_sample:,} {_s(n_sample, 'row')} with its price columns left empty.

  graduations.csv.gz   {st['files'][GRAD]['rows']:,} rows
  first_buyers.csv.gz  {st['files'][FIRST]['rows']:,} rows

LIMITS, READ THESE FIRST
- This is not every graduation. We record tokens worth $20,000 to $500,000 at the start, one pool per token (the
  earliest).
- {c['tracked']:,} tokens were tracked from the first hour (seen_live = 1), since {c['tracked_since'] or '-'}. Survival can be measured only
  on those. The other {c['later']:,} were found later (seen_live = 0): do not measure survival on them.
- {cap_line and cap_line.strip() + chr(10) + '- '}{lower_bound(c)}
- The creator is unknown for {no_cr:,} {_s(no_cr, 'token')} and the first buyers for {no_fb:,}. Those fields are empty, not guessed.
- First buyers of a token that graduated after {st['first_buyers_to'] or '-'} are missing.
- The read for a crash in the first 6 hours exists for {c['rug_read']:,} tokens; "cause" is empty for the rest.

DEFINITIONS (the tracker's public method, {METHOD_URL})
- Dead: {DEAD_RULE}
- Rug: {RUG_RULE}
- "Seen dead" means the rule above was met at an age we followed. An empty death_age_h means not seen dead up to
  known_to_age_h. It does not mean alive.

COLUMNS OF graduations.csv.gz
token                        token mint address
pool                         address of the graduation pool (the token's earliest pool)
launchpad                    pump.fun, letsbonk or bags
name                         pool name as listed (a leading apostrophe is added where a name starts with = + - @)
graduated_utc                when the pool was created (UTC)
seen_live                    1 = we saw it within its first hour (or it is from a day we read completely), 0 = found later
first_seen_age_h             its age in hours when we first saw it
fdv_start_usd                market cap (FDV) at the start, in USD. seen_live = 1: our first reading of the pool.
                             seen_live = 0: the open of the first hourly candle x 1,000,000,000 tokens.
death_age_h                  age in hours at which it was seen dead; empty = not seen dead up to known_to_age_h
known_to_age_h               the age up to which its fate is known (the death, else the last point we have)
cause                        rug = crashed in the first 6 hours (rule above), slow = dead with no such crash, empty = not
                             dead or no crash read
crash_minute                 minute of the crash after graduation (cause = rug only)
peak_x                       highest hourly close up to death_age_h (else up to known_to_age_h, at most the first
                             7 days), as a multiple of the starting price (seen_live = 1: our first reading;
                             seen_live = 0: the open of the first hourly candle). The price_x columns below use
                             another base: the open of the first hourly candle for every row.
price_x_24h, _3d, _7d        price at that age as a multiple of the open of the first hourly candle; empty beyond
                             known_to_age_h, or when the first candle does not start within the first hour
creator_id                   stable id of the creator wallet; empty when unknown or a program address
creator_source               gt = "launched by" of the CoinGecko on-chain API; curve, launchlab, dbc = the launchpad's
                             own account for the token (its curve); other = a read of another kind
creator_earlier_graduations  graduations in this file by the same creator, created strictly before this one
creator_earlier_finished     of those, the ones whose first 7 days had ended before this token graduated
creator_earlier_dead_7d      of the finished ones, how many were seen dead within their first 7 days
first_buyers_source          where the first buyers come from (see below); empty = not read
first_buyers_n               number of rows this token has in first_buyers.csv.gz

COLUMNS OF first_buyers.csv.gz
token                         token mint address (join to graduations.csv.gz)
rank                          1 = the first buyer, up to 10; distinct wallets in the order of their first buy
seconds_after_graduation      seconds from the pool's creation to that wallet's first buy
buyer_id                      stable id of the wallet
buyer_is_ordinary_key         1 = an ordinary key, 0 = a program-derived address
source                        trades (the first trades of the pool) and trades_30m (every trade of its first 30
                              minutes): the buyer is the signer of the transaction. chain_history (Solana transaction
                              history): the buyer is the owner of the token account that received the tokens. On
                              relayed or bundled buys the two can differ. other: a read of another kind.
buyer_earlier_first10_tokens  tokens in this file where the same wallet was among the first 10 buyers and whose first
                              7 days had ended before this token graduated
buyer_earlier_2x_7d           of those, how many reached at least 2x their starting price at an hourly close
                              before they were seen dead, within their first 7 days (peak_x of that token >= 2)
buyer_earlier_dead_7d         of those, how many were seen dead within their first 7 days
Earlier always means before this token, never after. Sources by token: {', '.join(f'{k} {v:,}' for k, v in src.items()) or '-'}.

WALLET IDS
Wallets appear as stable ids (w_ and 12 characters), not addresses. The same wallet has the same id in both files
and in later versions with the same id mark ({st['ids']}).

ATTRIBUTION
MemeSonar, memesonar.app. Prices and market caps: CoinGecko on-chain API (GeckoTerminal). Creators and first buyers:
Solana chain.

LICENCE (temporary, replaced by the contract)
{LICENCE}
"""


# ---------- the build ---------------------------------------------------------------------------------------------

def _rss_mb():
    try:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0   # Linux reports kilobytes
    except Exception:  # noqa: BLE001
        return 0.0


def _drop_stale_tmp(base, now):
    """Temp files a killed build left behind (older than STALE_TMP_S). Never raises, removes nothing else."""
    for f in glob.glob(os.path.join(glob.escape(base), "*.tmp")):
        try:
            if now - os.path.getmtime(f) > STALE_TMP_S:
                os.remove(f)
        except OSError:
            pass


def _gz(lines, cols):
    """(bytes of the gzipped CSV, rows). mtime 0: the same rows give the same bytes."""
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as z:
        w = csv.writer(io.TextIOWrapper(z, encoding="utf-8", newline="", write_through=True), lineterminator="\n")
        w.writerow(cols)
        n = 0
        for line in lines:
            w.writerow(line)
            n += 1
    return raw.getvalue(), n


def build(now=None, base=None, db=None, fb=None, log=print):
    """Build every file into `base` (default <data dir>/paket) and return the new state. Whatever fails, the previous
    version stays as it was: every file is written to a temp name and only then moved into place, stanje.json last.
    The caller checks the switch and the night (run_paket.py); this function only builds."""
    from longtail import hkanaliza as HK
    from longtail import lt2
    t0 = time.time()
    now = int(t0 if now is None else now)
    base = base or dir_path()
    db = db or lt2.db_path()
    con = _ro(db)
    if con is None:
        raise RuntimeError("the tracker's database is not there")
    fcon = _ro(fb or HK.fb_path(db))
    tmp = []
    try:
        rows = sorted(lt2.fates(con), key=lambda r: (r["created_ts"] or 0, r["token"] or "", r["pool"]))
        rows = [r for r in rows if r["created_ts"] and r["token"]]
        if not rows:
            raise RuntimeError("no graduation to write")
        live = {r["pool"]: bool(lt2._complete(r)) for r in rows}
        since = lt2._since(rows)
        capture = lt2._capture(con)
        if capture:
            capture = dict(capture, extra=capture_extra(con))
        created = {r["pool"]: r["created_ts"] for r in rows}
        fb_src = {p: SOURCE_NAME.get(k, OTHER) for p, k in HK._fb_src(con, set(created)).items()}
        fb_rows, by_wallet = {}, {}
        fb_to = None
        if fcon is not None:
            try:
                meta = dict(fcon.execute("SELECT key, value FROM meta").fetchall())
                fb_to = int(meta["computed"]) if meta.get("computed") else None
                for pool, rank, wallet, ts in fcon.execute("SELECT pool, rank, wallet, ts FROM fb ORDER BY pool, rank"):
                    if pool in fb_src and wallet:
                        fb_rows.setdefault(pool, []).append((int(rank), wallet, int(ts)))
                        by_wallet.setdefault(wallet, []).append((created[pool], pool, int(rank)))
            except sqlite3.Error as e:
                if not lt2._missing(e):
                    raise
        bc = buyer_counters(fcon, by_wallet)
        cc = creator_counters(rows)
        os.makedirs(base, exist_ok=True)
        _drop_stale_tmp(base, t0)
        secret = _secret(base)
        cache = {}

        def ids(wallet):
            v = cache.get(wallet)
            if v is None:
                v = cache[wallet] = wallet_id(secret, wallet)
            return v

        lines = {r["pool"]: grad_row(r, live[r["pool"]], ids, cc.get(r["pool"]), fb_src.get(r["pool"]),
                                     len(fb_rows.get(r["pool"], ()))) for r in rows}
        curve = {}

        def first_lines():
            for r in rows:
                for rank, wallet, ts in fb_rows.get(r["pool"], ()):
                    if wallet not in curve:
                        curve[wallet] = "1" if lt2._on_curve(wallet) else "0"
                    n, x2, dead = bc.get((r["pool"], rank), (0, 0, 0))
                    yield [r["token"], rank + 1, max(0, ts - r["created_ts"]), ids(wallet), curve[wallet],
                           fb_src[r["pool"]], n, x2, dead]

        grad_gz, n_grad = _gz((lines[r["pool"]] for r in rows), GRAD_COLS)
        first_gz, n_first = _gz(first_lines(), FIRST_COLS)
        uz = functools.partial(lt2.uzorak, con)
        tracked, earlier, s_day, s_month = sample_pick(rows, live, since, now, uz)
        sample, n_sample = sample_text(tracked, earlier, s_day, s_month, lines, uz)
        cnt, months = counts(rows, live, now, cc, fb_src, fb_rows, capture)
        if uz():
            cnt["random"] = uz()
        newest = max(created.values())
        state = {"v": STATE_V, "version": _day(now), "built": _utc(now), "built_ts": now,
                 "data_from": _day(min(created.values())), "data_to": _day(newest), "data_to_ts": newest,
                 "first_buyers_to": _day(fb_to) if fb_to else None,
                 "collection_ended": now - newest > ENDED_S, "ids": ids_mark(secret),
                 "counts": cnt, "months": months,
                 "sample": {"tracked_day": s_day, "tracked_rows": len(tracked), "earlier_month": s_month,
                            "earlier_rows": len(earlier)},
                 "files": {GRAD: {"rows": n_grad}, FIRST: {"rows": n_first}, SAMPLE: {"rows": n_sample}}}
        body = {GRAD: grad_gz, FIRST: first_gz, SAMPLE: sample.encode("utf-8")}
        for name in (GRAD, FIRST, SAMPLE):
            state["files"][name].update(bytes=len(body[name]), sha256=hashlib.sha256(body[name]).hexdigest())
        body[README] = readme_text(state).encode("utf-8")
        state["files"][README] = {"rows": None, "bytes": len(body[README]),
                                  "sha256": hashlib.sha256(body[README]).hexdigest()}
        state["build"] = {"seconds": round(time.time() - t0, 1), "peak_mb": round(_rss_mb())}
        body[STATE] = (json.dumps(state, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        for name in (*FILES, STATE):               # every temp file first: a full disk fails before anything moves
            p = file_path(name, base) + f".{os.getpid()}.tmp"
            tmp.append((p, file_path(name, base)))
            with open(p, "wb") as f:
                f.write(body[name])
                f.flush()
                os.fsync(f.fileno())
        for p, to in tmp:
            os.replace(p, to)
        log(f"paket: izrađeno za {state['build']['seconds']} s, vrh memorije {state['build']['peak_mb']} MB, "
            f"redova: {GRAD} {n_grad}, {FIRST} {n_first}, {SAMPLE} {n_sample}")
        return state
    finally:
        con.close()
        if fcon is not None:
            fcon.close()
        for p, _to in tmp:
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
