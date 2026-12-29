"""Tjedni pregled (feature `tjedno`, 21.12.2026., owner: "Moze sve"): a weekly text with measured numbers that the
owner reads on /tjedni-pregled and pastes into Substack himself.

What it is
  * One small JSON file per closed week (Monday 00:00 to Monday 00:00 UTC) in <DATA_DIR>/tjedno/<monday>.json, built
    at night from data we already have: graduations and their survival (survival.db through the tracker's own rule,
    longtail/lt2.py, read only), the worst rug of the week, and the influencer calls (kol.db through the one clean
    definition, ui/naslovnica._clean and ui/kolprati.summary).
  * text(d, lang) and title(d, lang) turn that JSON into plain text, English or Croatian. Nothing else reads a
    database: the page (ui/pregledstr.py) reads only the files.

What it never does
  * No AI call, no paid call, no network. Nothing is sent or posted anywhere: this module imports no mail, dump,
    Buffer or HTTP code. There is no public URL.
  * No wallet address anywhere. The creator of a token is never read out of a fate row. The mint of the worst rug is
    kept once under owner_only.token, for a link on the owner's page, and never enters the text.
  * No thresholds in the text: the constants below decide what is shown and are never printed.

Rules
  * No look-ahead: a week is built only once it ended at least 24 h ago (so Sunday's calls have their one-day result
    and Sunday's tokens are a day old); the seven-day share is given for the week BEFORE, never for the week itself.
  * Only weeks from Monday 7 Dec 2026 on: earlier graduations were found late and look healthier than they were.
  * Every block is its own try. A block that cannot be computed is stored as not done with a plain reason, retried on
    the next night (at most MAX_TRIES nights), and left out of the text; the page lists what is missing and why.

Run: `python3 report/pregled.py job` (scheduler, every night; works only 01-06 Europe/Zagreb, one week a night) and
`python3 report/pregled.py now <monday> [--dan]` (rebuild one week by hand; --dan lifts the night rule).
"""
import calendar
import datetime as dt
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from statistics import NormalDist

if __name__ == "__main__":   # run as a file: the repo root on the path, not report/ (header of kol/backfill_calls.py)
    _ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path = [_ROOT] + [p for p in sys.path if os.path.abspath(p or ".") != os.path.dirname(os.path.abspath(__file__))]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = 3600
DAY = 86400
WEEK = 7 * DAY
FIRST_WEEK = calendar.timegm((2026, 12, 7, 0, 0, 0))   # Monday; graduations are seen from their start since 2 Dec
CLOSED_AFTER_S = DAY          # a week is built once it ended this long ago
KOL_DAYS = 30                 # the window of "missed most": the 30 days ending at the week's end
V = 1

# Internal constants: they decide what is shown and are never printed anywhere (brief 15.4).
SETTLED_MIN = 0.9             # share of the old-enough tokens whose state at the checkpoint must be read
GAP_H = 12                    # hours of the week without one new pool before the text says so
SANE_X = 20                   # a "price before the fall" above this multiple of the hourly peak is not confirmed
MAX_TRIES = 3                 # nights a week is retried before its file is final
STOP_HM = (5, 45)             # the night job starts no new read after this Zagreb time
NIGHT = (1, 6)                # Zagreb hours in which the job may read
NAME_MAX = 40
BLOCKS = ("grad", "prev", "rug", "kol")
_MONDAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HANDLE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
_NAME_BAD = re.compile(r"[<>&\"'`\\{}\x00-\x1f\x7f]")
# 21.12. (review 0-T-D2): a name that is, or carries, an address or a link is not a name. Checked before the cut.
_NAME_ADDR = re.compile(r"[1-9A-HJ-NP-Za-km-z]{25,}|0x[0-9a-fA-F]{16,}|\w\.\w{2,}")
ALPHA = 0.025                 # "missed most": the chance, over ALL accounts tested that week, of naming one by luck


class _Stop(Exception):
    """The night window is closing: the block being read stays not done."""


# ---------- weeks and files -----------------------------------------------------------------------------------------

def monday(start):
    return time.strftime("%Y-%m-%d", time.gmtime(start))


def weeks(now):
    """[(start, end)] of every closed week, oldest first: Monday 00:00 to Monday 00:00 UTC, ended at least 24 h ago,
    none starting before 7 Dec 2026."""
    out, s = [], FIRST_WEEK
    while s + WEEK + CLOSED_AFTER_S <= now:
        out.append((s, s + WEEK))
        s += WEEK
    return out


def week(now):
    """(start, end) of the last closed week (see weeks), or None when there is none yet."""
    w = weeks(now)
    return w[-1] if w else None


def week_of(day):
    """(start, end) of the week named by its Monday 'YYYY-MM-DD', or None when it is not a Monday from 7 Dec 2026."""
    if not isinstance(day, str) or not _MONDAY.match(day):
        return None
    try:
        s = calendar.timegm(time.strptime(day, "%Y-%m-%d"))
    except ValueError:
        return None
    if s < FIRST_WEEK or (s - FIRST_WEEK) % WEEK:
        return None
    return s, s + WEEK


def folder():
    """Where the weekly files live: <DATA_DIR>/tjedno (without DATA_DIR: output/tjedno of the checkout, which git
    ignores). Nothing is created here."""
    base = os.environ.get("DATA_DIR")
    return os.path.join(base, "tjedno") if base else os.path.join(ROOT, "output", "tjedno")


def file_of(start):
    return os.path.join(folder(), monday(start) + ".json")


def load(path):
    """The stored week, or None when the file is missing or is not ours."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("blocks"), dict) or d.get("v") != V:
        return None
    if not all(isinstance(x, dict) for x in d["blocks"].values()):   # 21.12. (review 1-TJ-B5): reads as missing
        return None
    return d


def complete(d):
    """Nothing is left to compute: every block is done, or the tries are used up."""
    if not d:
        return False
    return bool(d.get("final")) or all((d["blocks"].get(b) or {}).get("done") for b in BLOCKS)


def listing():
    """The Mondays that have a file, newest first (names only; the page picks from this list)."""
    try:
        names = os.listdir(folder())
    except OSError:
        return []
    return sorted((x[:-5] for x in names if x.endswith(".json") and _MONDAY.match(x[:-5])), reverse=True)


def todo(now):
    """Every closed week whose file is missing or incomplete, oldest first."""
    return [w for w in weeks(now) if not complete(load(file_of(w[0])))]


def fresh(now, within=DAY):
    """True when a weekly file was completed in the last `within` seconds AND holds at least one measured block (the
    morning report's one line; a week closed with nothing measured is not "ready"). Any error reads as no."""
    try:
        for day in listing()[:4]:
            d = load(os.path.join(folder(), day + ".json"))
            if (d and complete(d) and 0 <= now - (d.get("built") or 0) < within
                    and any((d["blocks"].get(b) or {}).get("ok") for b in BLOCKS)):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


# ---------- databases (read only) -----------------------------------------------------------------------------------

def _ro(path):
    """A read-only connection in autocommit (no read transaction stays open, so the collector can checkpoint while the
    night job runs); None when the file is not there or cannot be read. Never creates a file."""
    if not path or not os.path.isfile(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30, isolation_level=None)
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return con
    except sqlite3.Error:
        return None


def survival_db():
    from longtail import lt2
    return lt2.db_path()


def kol_db():
    return os.environ.get("KOL_DB") or os.path.join(ROOT, "kol.db")   # the path ui/public._kol_db gives


# ---------- graduations ---------------------------------------------------------------------------------------------

_KEEP = ("launchpad", "name", "token", "created_ts", "event", "last", "known_h", "entry_h", "chain", "rug",
         "crash_min", "pre_fdv", "peak_fdv", "fdv0")


def week_rows(con, start, end, now, stop=None, count=None):
    """The fate rows (the tracker's own rule, lt2.fate_one) of the pump.fun graduations created in [start, end), with
    only the fields this module reads. `pool` is kept in memory for the crash read and never stored; the creator is
    never copied. A token younger than 24 h is left out (the job never meets one: a week is built a day after it
    ended). stop: a callable that says the night window is closing; count: a one-item list that counts pools read."""
    from longtail import lt2
    pools = [r[0] for r in con.execute(
        "SELECT pool FROM pools WHERE created_ts >= ? AND created_ts < ? ORDER BY created_ts, pool",
        (int(start), int(end))).fetchall()]
    out = []
    for i, pool in enumerate(pools):
        if stop is not None and i % 50 == 0 and stop():
            raise _Stop()
        r = lt2.fate_one(con, pool)
        if count is not None:
            count[0] += 1
        if r is None or r.get("launchpad") != "pump.fun" or not r.get("created_ts"):
            continue
        if now - r["created_ts"] < DAY:
            continue
        row = {k: r.get(k) for k in _KEEP}
        row["_pool"] = pool
        out.append(row)
    return out


def _live(rows):
    from longtail import lt2
    return [r for r in rows if lt2._complete(r)]


def _share(rows, now, cp):
    """(share, n, reason, retry) at one checkpoint for seen-live rows, by the tracker's own table (lt2._table). The
    share is given only when the table says the group is ripe AND the state at the checkpoint was read for nearly all
    of the old-enough tokens; otherwise None with the reason. retry: a later night can still change it."""
    from longtail import lt2
    rows = [r for r in rows if now - r["created_ts"] >= cp * H]
    if not rows:
        return None, 0, {"code": "premalo", "n": 0, "h": cp}, False
    c = lt2._table(rows, now, cps=(24, 168))["cp"][cp]
    old, known = c["old"], c["known"]
    if not c["ripe"] or c["s"] is None:
        return None, old, {"code": "premalo", "n": old, "h": cp}, False
    if known < SETTLED_MIN * old:
        return None, old, {"code": "nedovrseno", "x": max(0, old - known), "n": old, "h": cp}, True
    return c["s"], old, None, False


def _gap_hours(con, start, end, now):
    """Hours of the week in which the collector wrote no new pool of ANY launchpad (21.12., review 0-T-D6: an hour
    with only letsbonk pools is not a gap). One read on the index pools_created. Pools younger than a day are left
    out, as everywhere here (the job never meets one). A graduation outside the random sample shows that it ran."""
    seen = {r[0] for r in con.execute(
        "SELECT DISTINCT CAST((created_ts - ?) / 3600 AS INTEGER) FROM pools WHERE created_ts >= ? AND created_ts < ? "
        "AND created_ts <= ?", (int(start), int(start), int(end), int(now) - DAY)).fetchall()}
    seen |= {int((ts - start) // H) for ts in _outside(con, start, end) if ts <= now - DAY}
    return sum(1 for h in range(int((end - start) // H)) if h not in seen)


def _outside(con, start, end):
    """The creation times of the week's graduations outside the tracker's random sample: counted, their price not
    followed (longtail/vlastiti.py). [] in a week in which every one was followed."""
    from longtail import lt2
    return [r[0] for r in lt2._rows(con, "SELECT created_ts FROM own_new WHERE state = 'izvan' AND created_ts >= ? AND "
                                         "created_ts < ?", (int(start), int(end)))]


def _part_of(con, start, end):
    """{"part": [from, to]} of the tracker's random sample in the week in which it began or ended; {} for a week followed in
    full and for one that is a sample all of it (longtail/lt2.uzorak)."""
    from longtail import lt2
    uz = lt2.uzorak(con, start, end)
    a, b = (max(start, uz[0]["since_ts"]), min(end, uz[-1].get("until_ts", end))) if uz else (start, end)
    return {} if (a, b) == (start, end) else {"part": [a, b]}


def grad(con, start, end, now, stop=None, count=None, rows=None):
    """(block, rows) of one week: n tracked, n seen live, the share alive a day later with its n, the hours without a
    new pool. block["done"] is False only when a later night could still change it."""
    rows = week_rows(con, start, end, now, stop, count) if rows is None else rows
    out = {"done": True, "ok": bool(rows), "why": [], "n": len(rows), "live": 0, "p24": None, "n24": None,
           "gap_h": 0, "down": False}
    if not rows:
        out["why"].append({"code": "nema_tokena"})
        return out, rows
    live = _live(rows)
    out["live"] = len(live)
    outside = _outside(con, start, end)
    if outside:       # 28.12.: the numbers are those of a random sample of this many graduations
        out.update(_part_of(con, start, end), all=len(rows) + len(outside))
    s, n, why, retry = _share(live, now, 24)
    if s is not None:
        out["p24"], out["n24"] = s, n
    else:
        out["why"].append(why)
        out["done"] = not retry
    gap = _gap_hours(con, start, end, now)
    if gap:
        out["gap_h"], out["down"] = gap, gap >= GAP_H
        out["why"].append({"code": "rupa", "h": gap})
    return out, rows


def prev(con, start, now, stop=None, count=None):
    """The seven-day line: the week BEFORE the one that starts at `start`, checkpoint 168 h, the same two gates. No
    line when that earlier week starts before 7 Dec 2026 (so the first report has none)."""
    e1, e2 = start - WEEK, start
    out = {"done": True, "ok": False, "why": [], "e1": e1, "e2": e2, "p7": None, "n7": None}
    if e1 < FIRST_WEEK:
        out["why"].append({"code": "prvi_tjedan"})
        return out
    rows = week_rows(con, e1, e2, now, stop, count)
    if not rows:
        out["why"].append({"code": "nema_tokena_prije"})
        return out
    s, n, why, retry = _share(_live(rows), now, 168)
    if s is None:
        out["why"].append(why)
        out["done"] = not retry
        return out
    out.update(_part_of(con, e1, e2), ok=True, p7=s, n7=n)
    return out


# ---------- worst rug ----------------------------------------------------------------------------------------------

def clean_name(name):
    """A token name as it may stand in the text: look-alike characters folded (NFKC) and invisible ones dropped, the
    part before ' / ', links and @handles removed and label words refused by the tracker's own lt2.safe_name, markup
    characters and slashes dropped. None when nothing is left, or when what is left is or carries an address or
    something shaped like a link (21.12., review 0-T-D2): the text then uses the sentence without a name. The rest is
    cut to NAME_MAX."""
    from longtail import lt2
    if not isinstance(name, str):
        return None
    s = unicodedata.normalize("NFKC", name)
    s = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in s
                if unicodedata.category(c) not in ("Cf", "Co", "Cs", "Cn"))
    s = lt2.safe_name(_NAME_BAD.sub(" ", s.split(" / ")[0]))
    if not s or _NAME_ADDR.search(s):
        return None
    s = " ".join(s.replace("/", " ").split())[:NAME_MAX].strip()
    return s or None


def _fall(con, pool):
    """The fall from the level before the crash to the bottom (0..1), or None when the crash row cannot say. Only a
    table or column that is not there reads as no row; any other error (above all "database is locked") is raised, so
    the block is retried instead of storing a smaller rug as the biggest (21.12., review 1-TJ-B3)."""
    from longtail import lt2
    try:
        r = con.execute("SELECT pre_x, bottom_x FROM crash WHERE pool=?", (pool,)).fetchall()
    except sqlite3.Error as e:
        if not lt2._missing(e):
            raise
        return None
    if not r:
        return None
    pre, bottom = r[0]
    try:
        if pre is None or bottom is None or pre <= 0 or bottom < 0 or bottom > pre:
            return None
        return 1.0 - bottom / pre
    except TypeError:
        return None


def rug(con, rows, now):
    """The rug block from the week's fate rows: of the seen-live tokens at least 6 h old with a minute read (m), how
    many are flagged (k); the worst = the flagged one worth most just before its fall whose price the hourly path
    confirms. A candidate that fails that check is skipped and only counted."""
    base = [r for r in _live(rows) if r["rug"] is not None and now - r["created_ts"] >= 6 * H]
    out = {"done": True, "ok": bool(base), "why": [], "m": len(base), "k": 0, "worst": None, "skipped": 0}
    token = None
    if not base:
        out["why"].append({"code": "rug_nema_ocitanja"})
        return out, token
    flagged = [r for r in base if r["rug"]]
    out["k"] = len(flagged)
    cand = sorted((r for r in flagged if r["pre_fdv"] and r["pre_fdv"] > 0),
                  key=lambda r: (-r["pre_fdv"], r["created_ts"], r["_pool"]))
    for r in cand:
        top = max(r["peak_fdv"] or 0, r["fdv0"] or 0)
        fall = _fall(con, r["_pool"]) if top > 0 and r["pre_fdv"] <= SANE_X * top else None
        if fall is None or r["crash_min"] is None:
            out["skipped"] += 1
            continue
        out["worst"] = {"name": clean_name(r["name"]), "created_ts": int(r["created_ts"]),
                        "x": float(r["pre_fdv"]), "min": int(round(r["crash_min"])), "p": round(fall, 4)}
        token = r["token"] if isinstance(r["token"], str) else None
        break
    if out["skipped"]:
        out["why"].append({"code": "rug_preskocen", "c": out["skipped"]})
    return out, token


# ---------- influencer calls ----------------------------------------------------------------------------------------

def kol(con, start, end, now):
    """The calls block: ONE read of the clean measured first calls of the 30 days to the week's end (the home page's
    own query, ui/naslovnica._clean), the rest in Python. Week totals from the rows inside the week. "Missed most" on
    the 30 days: an account with enough measured calls in them and at least one in the week is named only when the
    top of its honest range of calls up is below the share up of all accounts together; nobody passes = nobody.
    21.12. (review 0-T-D1): the range is widened for the number of accounts tested, so that with accounts that are
    all alike a name appears in at most a few weeks of a hundred, not in forty. A week with fewer calls than the
    account minimum gets no percentages and no block in the text (review 0-T-D3)."""
    from ui import kolprati as KP
    from ui import kolstats as KS
    from ui import naslovnica as N
    end = min(int(end), int(now) - KS.PUBLIC_DELAY_S)        # never a call without its one-day result
    got = N._clean(con, now, end - KOL_DAYS * DAY, end, "ORDER BY handle, ts", "handle, token, ts, r24h, symbol")
    keep = 1.0 - N.COST
    by, wk = {}, []
    for h, tok, ts, r, sym in got:
        by.setdefault(h, []).append((ts, tok, sym, r))
        if ts >= start:
            wk.append((h, tok, r))
    out = {"done": True, "ok": bool(wk), "why": [], "n": len(wk), "t": len({t for _h, t, _r in wk}),
           "a": len({h for h, _t, _r in wk}), "up": None, "loss": None, "K": None, "N": 0, "worst": None}
    n30 = sum(len(v) for v in by.values())
    if not wk or not n30:
        out["ok"] = False
        out["why"].append({"code": "kol_nema"})
        return out
    if len(wk) < KS.MIN_CLEAN:
        out["ok"] = False
        out["why"].append({"code": "kol_malo", "n": len(wk)})
        return out
    out["up"] = sum(1 for _h, _t, r in wk if (1.0 + r) * keep > 1.0) / len(wk)
    out["loss"] = sum(1 for _h, _t, r in wk if r <= N.LOSS_X) / len(wk)
    plus30 = sum(1 for v in by.values() for _ts, _tok, _sym, r in v if (1.0 + r) * keep > 1.0)
    out["N"], out["K"] = n30, n30 - plus30
    share_all = plus30 / n30
    in_week = {h for h, _t, _r in wk}
    cand = [h for h, calls in by.items() if h in in_week and len(calls) >= KS.MIN_CLEAN]
    z = NormalDist().inv_cdf(1.0 - ALPHA / len(cand)) if cand else None
    best = None
    for h in cand:
        if not isinstance(h, str) or not _HANDLE.match(h):
            continue
        s = KP.summary(by[h])
        hi = KP.wilson(s["plus"], s["n"], z)[1]
        if hi is None or not hi < share_all:
            continue
        key = (hi, s["share"], h.lower(), h)
        if best is None or key < best[0]:
            best = (key, {"h": h, "n": s["n"], "k": s["minus"]})
    out["worst"] = best[1] if best else None
    return out


# ---------- build ---------------------------------------------------------------------------------------------------

def _blank(start, end):
    return {"v": V, "monday": monday(start), "start": int(start), "end": int(end), "built": None, "tries": 0,
            "final": False, "blocks": {b: {"done": False, "ok": False, "why": []} for b in BLOCKS}, "owner_only": {}}


def _failed(code, **more):
    return {"done": False, "ok": False, "why": [dict(code=code, **more)]}


def _write(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path)


def build(wk, now, force=False, stop=None, stats=None):
    """Build (or finish) the file of one week and return its content. A complete file is returned as it is unless
    `force`. A retry computes only the blocks that are not done; each call that computes counts as one try and after
    MAX_TRIES the file is final with its reasons. Never raises: a block that fails is stored with its reason."""
    start, end = wk
    path = file_of(start)
    d = None if force else load(path)
    if d is not None and complete(d):
        return d
    if d is None:
        d = _blank(start, end)
    b = d["blocks"]
    need = [x for x in BLOCKS if not (b.get(x) or {}).get("done")]
    count = [0]
    halted = False

    def closing():
        return bool(stop is not None and stop())

    # 21.12. (review 0-T-D7): the calls block first. It is one read of another database, so a slow survival.db that
    # uses up the night can no longer leave the week without it.
    if "kol" in need:
        if closing():
            halted = True
        else:
            kcon = None
            try:
                kcon = _ro(kol_db())
                b["kol"] = _failed("nema_baze", what="kol") if kcon is None else kol(kcon, start, end, now)
            except Exception as e:  # noqa: BLE001
                b["kol"] = _failed("greska", what=type(e).__name__)
            finally:
                if kcon is not None:
                    kcon.close()
    scon = None
    if not halted and any(x in need for x in ("grad", "prev", "rug")):
        try:
            scon = _ro(survival_db())
        except Exception:  # noqa: BLE001
            scon = None
    try:
        if ("grad" in need or "rug" in need) and not halted:
            if scon is None:
                for x in ("grad", "rug"):
                    if x in need:
                        b[x] = _failed("nema_baze", what="survival")
            elif closing():
                halted = True
            else:
                try:
                    g, rows = grad(scon, start, end, now, stop, count)
                    if "grad" in need:
                        b["grad"] = g
                    if "rug" in need:
                        b["rug"], token = rug(scon, rows, now)
                        d["owner_only"] = {"token": token} if token else {}
                except _Stop:
                    halted = True
                except Exception as e:  # noqa: BLE001
                    for x in ("grad", "rug"):
                        if x in need and not (b.get(x) or {}).get("done"):
                            b[x] = _failed("greska", what=type(e).__name__)
        if "prev" in need and not halted:
            if start - WEEK < FIRST_WEEK:
                b["prev"] = prev(None, start, now)
            elif scon is None:
                b["prev"] = _failed("nema_baze", what="survival")
            elif closing():
                halted = True
            else:
                try:
                    b["prev"] = prev(scon, start, now, stop, count)
                except _Stop:
                    halted = True
                except Exception as e:  # noqa: BLE001
                    b["prev"] = _failed("greska", what=type(e).__name__)
    finally:
        if scon is not None:
            scon.close()
    if halted:
        for x in need:
            if not (b.get(x) or {}).get("done") and not (b.get(x) or {}).get("why"):
                b[x] = _failed("stop")
    d["tries"] = int(d.get("tries") or 0) + 1
    d["final"] = d["tries"] >= MAX_TRIES and not all(b[x].get("done") for x in BLOCKS)
    d["built"] = int(now)
    if stats is not None:
        stats.update(pools=count[0], halted=halted)
    try:
        _write(path, d)
    except OSError:
        if stats is not None:
            stats["write_failed"] = True
    return d


# ---------- text -----------------------------------------------------------------------------------------------------

_MON_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# The final texts of the brief (15.3). {} are filled from the JSON only. The only numbers here that are not data are
# periods and wording already public on /influencers and /pricing: the cost, "fell ... or more", the days.
T = {
    "en": {
        "title": "MemeSonar weekly: {d1} to {d2}",
        "intro": "Numbers we measured for the week of {d1} to {d2} (UTC). Each one says how many tokens or calls it "
                 "covers. Past measurements, not a forecast. Not financial advice.",
        "grad_h": "After graduation",
        "grad_n": "We tracked {n} pump.fun {tok} that graduated (left pump.fun's launch curve and started trading "
                  "freely) between {d1} and {d2}. Our list misses many graduations, and we cannot say the missing "
                  "ones behave the same.",
        "grad_uz": "Between {d1} and {d2}, {N} pump.fun tokens graduated (left pump.fun's launch curve and started trading "
                   "freely). We count all of them and follow the price of a random sample, {n} {tok}. An address decides who "
                   "is in it, never how the token does.",
        "grad_part": "Between {d1} and {d2}, {N} pump.fun tokens graduated (left pump.fun's launch curve and started trading "
                     "freely). We count all of them. We follow the price of every one, but from {a} to {b} only of a random "
                     "sample: {n} {tok} in all. An address decides who is in the sample, never how the token does.",
        "grad_down": "Our collection was down for part of that week.",
        "grad_24": "One day later {p24} of {n24} tokens were still alive (only tokens we saw from their first hour).",
        "grad_7": "From the week before ({e1} to {e2}), {p7} of {n7} tokens were still alive after seven days.",
        "grad_alive": "Alive means the token still trades and has not lost almost all of its price.",
        "rug_h": "Worst rug of the week",
        "rug_h_uz": "Worst rug of the week among the tokens we followed",
        "rug_n": "{k} of the {m} tokens we could check {fell} and did not recover within "
                 "those six hours.",
        "rug_named": "The biggest: {name}, graduated {date} at {hh}:00 UTC. It was worth about ${x} just before the "
                     "fall, {min} {mins} after graduation, and then lost {p} of its price.",
        "rug_plain": "The biggest was worth about ${x} just before the fall, {min} {mins} after graduation, and then "
                     "lost {p} of its price.",
        "rug_none": "We found no such crash among the tokens we could check that week.",
        "kol_h": "Influencer calls",
        "kol_n": "We measured {n} {calls} (the first time an account posts a token) on {t} {toks} from {a} {accs} "
                 "that week. {up} were up one day after the post, after a 3% trading cost. {loss} were on a "
                 "token that fell 90% or more. Prices are the last traded price.",
        "kol_named": "The account that missed most: @{h}. In the 30 days to {d2}, {k} of its {n} {ncalls} {were} not "
                     "up a day later, after the same 3% trading cost. All accounts together: {K} of {N}.",
        "kol_plain": "One account missed clearly more than the rest. In the 30 days to {d2}, {k} of its {n} {ncalls} "
                     "{were} not up a day later, after the same 3% trading cost. All accounts together: {K} of "
                     "{N}.",
        "kol_none": "In the 30 days to {d2} no account stood out from the average. All accounts together: {K} of {N} "
                    "{ncalls} {were} not up a day later.",
        "foot": "How we measure: memesonar.app/graduation-survival and memesonar.app/influencers.",
        "over": "more than {p}",
    },
    "hr": {
        "title": "MemeSonar tjedno: {d1} do {d2}",
        "intro": "Brojke koje smo izmjerili za tjedan od {d1} do {d2} (UTC). Uz svaku piše na koliko se tokena ili "
                 "poziva odnosi. To su mjerenja prošlosti, ne prognoza. Nije financijski savjet.",
        "grad_h": "Nakon bondanja",
        "grad_n": "Pratili smo {n} pump.fun {tok} u tjednu od {d1} do {d2}. Naš popis propusti mnogo "
                  "bondanja i ne možemo reći da se propušteni tokeni ponašaju isto.",
        "grad_uz": "Od {d1} do {d2} bondalo je {N} pump.fun tokena. Brojimo ih sve, a cijenu pratimo na slučajnom "
                   "uzorku: {n} {tok}. Tko je u uzorku, odlučuje adresa, nikad to kako token prolazi.",
        "grad_part": "Od {d1} do {d2} bondalo je {N} pump.fun tokena. Brojimo ih sve. Cijenu pratimo za svaki, a od {a} do {b} "
                     "samo za slučajan uzorak: ukupno {n} {tok}. Tko je u uzorku, odlučuje adresa, nikad to kako token prolazi.",
        "grad_down": "Naše skupljanje dio tog tjedna nije radilo.",
        "grad_24": "Dan kasnije još je živjelo {p24} od {n24} tokena (samo tokeni koje smo vidjeli od prvog sata).",
        "grad_7": "Od tokena iz tjedna prije ({e1} do {e2}) nakon sedam dana živjelo je {p7} od {n7}.",
        "grad_alive": "Živ znači da se tokenom još trguje i da nije izgubio gotovo svu cijenu.",
        "rug_h": "Najgori rug tjedna",
        "rug_h_uz": "Najgori rug tjedna među tokenima koje smo pratili",
        "rug_n": "Od {m} tokena koje smo mogli provjeriti, {k} {fell} unutar "
                 "tih šest sati.",
        "rug_named": "Najveći: {name}, bondao {date} u {hh}:00 UTC. Vrijedio je oko {x} $ tik prije pada, {min} "
                     "{mins} nakon bondanja, a zatim je izgubio {p} cijene.",
        "rug_plain": "Najveći je vrijedio oko {x} $ tik prije pada, {min} {mins} nakon bondanja, a zatim je izgubio "
                     "{p} cijene.",
        "rug_none": "Među provjerenim tokenima taj tjedan nismo našli takav pad.",
        "kol_h": "Pozivi influencera",
        "kol_n": "Izmjerili smo {n} {calls} (prvi put kad račun objavi token) na {t} {toks} s {a} {accs}. Dan "
                 "nakon objave u plusu je bilo {up}, nakon troška trgovanja od 3 %. Na tokenu koji je pao 90 % ili "
                 "više bilo je {loss}. Cijene su zadnja cijena po kojoj se trgovalo.",
        "kol_named": "Račun koji je najviše promašio: @{h}. U 30 dana do {d2}, od {n} {ncalls} tog računa, {k} dan "
                     "kasnije {were} u plusu nakon istog troška od 3 %. Svi računi zajedno: {K} od {N}.",
        "kol_plain": "Jedan račun promašio je jasno više od ostalih. U 30 dana do {d2}, od {n} {ncalls} tog "
                     "računa, {k} dan kasnije {were} u plusu nakon istog troška od 3 %. Svi računi zajedno: {K} od "
                     "{N}.",
        "kol_none": "U 30 dana do {d2} nijedan račun nije odskočio od prosjeka. Svi računi zajedno: {K} od {N} "
                    "{ncalls} dan kasnije {were} u plusu.",
        "foot": "Kako mjerimo: memesonar.app/graduation-survival i memesonar.app/influencers.",
        "over": "više od {p}",
    },
}


# 21.12. (review 0-T-D5): words that follow a count, (one, few, many). Croatian: one for 1, 21, 31 ... (not 11), few
# for 2-4, 22-24 ... (not 12-14), many for the rest; English: one for 1, many for the rest.
W = {
    "en": {
        "tok": ("token", "tokens", "tokens"),
        "fell": ("crashed in their first six hours",) * 3,
        "mins": ("minute", "minutes", "minutes"),
        "calls": ("first call", "first calls", "first calls"),
        "toks": ("token", "tokens", "tokens"),
        "accs": ("X account", "X accounts", "X accounts"),
        "ncalls": ("first call", "first calls", "first calls"),
        "were": ("was", "were", "were"),
    },
    "hr": {
        "tok": ("token koji je bondao", "tokena koja su bondala", "tokena koji su bondali"),
        "fell": ("se srušio u prvih šest sati i nije se oporavio",
                 "su se srušila u prvih šest sati i nisu se oporavila",
                 "se srušilo u prvih šest sati i nije se oporavilo"),
        "mins": ("minutu", "minute", "minuta"),
        "calls": ("prvi poziv", "prva poziva", "prvih poziva"),
        "toks": ("tokenu", "tokena", "tokena"),
        "accs": ("X računa", "X računa", "X računa"),
        "ncalls": ("prvog poziva", "prva poziva", "prvih poziva"),
        "were": ("nije bio", "nisu bila", "nije bilo"),
    },
}


def _lang(lang):
    return "hr" if lang == "hr" else "en"


def _pl(n, lang, forms):
    """The form of (one, few, many) that follows the count n."""
    n = abs(int(round(n)))
    if lang != "hr":
        return forms[0] if n == 1 else forms[2]
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def _w(key, n, lang):
    return _pl(n, lang, W[lang][key])


def _num(x, lang):
    s = f"{int(round(x)):,}"
    return s.replace(",", ".") if lang == "hr" else s


def _pct(x, lang):
    """A share 0..1 as a percentage: whole from ten up, one decimal below; English without a space, Croatian with."""
    v = max(0.0, min(1.0, float(x))) * 100
    s = f"{v:.0f}" if v >= 9.95 else f"{v:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return s.replace(".", ",") + " %" if lang == "hr" else s + "%"


def _about(x, lang):
    """Money to two significant digits ("about"), with thousands separators."""
    x = float(x)
    if x >= 100:
        k = 10 ** (len(str(int(x))) - 2)
        x = round(x / k) * k
    return _num(x, lang)


def _date(ts, lang):
    t = time.gmtime(int(ts))
    return f"{t.tm_mday}.{t.tm_mon}.{t.tm_year}." if lang == "hr" else f"{t.tm_mday} {_MON_EN[t.tm_mon - 1]} {t.tm_year}"


def _span(start, end, lang):
    """(first day, last day) of a week as dates: Monday and Sunday."""
    return _date(start, lang), _date(end - DAY, lang)


def title(d, lang="en"):
    lang = _lang(lang)
    d1, d2 = _span(d["start"], d["end"], lang)
    return T[lang]["title"].format(d1=d1, d2=d2)


def _grad_lines(d, t, lang, d1, d2):
    g, p = d["blocks"].get("grad") or {}, d["blocks"].get("prev") or {}
    if not g.get("ok") or not g.get("n"):
        return []
    # the sentence puts its own full stop after the last day; a Croatian date already ends with one (review 0-T-D4)
    if g.get("all"):
        tok = _pl(g["n"], lang, ("token", "tokens", "tokens") if lang == "en" else ("token", "tokena", "tokena"))
        a, b = g.get("part") or (d["start"], d["end"])
        out = [t["grad_part" if g.get("part") else "grad_uz"].format(
            N=_num(g["all"], lang), n=_num(g["n"], lang), tok=tok, d1=d1, d2=d2, a=_date(a, lang), b=_date(b - 1, lang))]
    else:
        out = [t["grad_n"].format(n=_num(g["n"], lang), tok=_w("tok", g["n"], lang), d1=d1, d2=d2.rstrip("."))]
    if g.get("down"):
        out.append(t["grad_down"])
    shown = False
    if g.get("p24") is not None and g.get("n24"):
        out.append(t["grad_24"].format(p24=_pct(g["p24"], lang), n24=_num(g["n24"], lang)))
        shown = True
    if p.get("ok") and p.get("p7") is not None and p.get("n7"):
        e1, e2 = _span(p["e1"], p["e2"], lang)
        out.append(t["grad_7"].format(e1=e1, e2=e2, p7=_pct(p["p7"], lang), n7=_num(p["n7"], lang)))
        shown = True
    if shown:
        out.append(t["grad_alive"])
    return out


def _rug_lines(d, t, lang, names):
    r = d["blocks"].get("rug") or {}
    if not r.get("ok") or not r.get("m"):
        return []
    if not r.get("k"):
        return [t["rug_none"]]
    out = [t["rug_n"].format(k=_num(r["k"], lang), m=_num(r["m"], lang), fell=_w("fell", r["k"], lang))]
    w = r.get("worst")
    if w:
        p = _pct(min(w["p"], 0.99), lang)
        if w["p"] > 0.99:
            p = t["over"].format(p=p)
        c = time.gmtime(int(w["created_ts"]))
        key = "rug_named" if names and w.get("name") else "rug_plain"
        out.append(t[key].format(name=w.get("name"), date=_date(w["created_ts"], lang), hh=f"{c.tm_hour:02d}",
                                 x=_about(w["x"], lang), min=_num(w["min"], lang),
                                 mins=_w("mins", w["min"], lang), p=p))
    return out


def _kol_lines(d, t, lang, names, d2):
    k = d["blocks"].get("kol") or {}
    if not k.get("ok") or not k.get("n") or not k.get("N") or k.get("up") is None or k.get("loss") is None:
        return []
    out = [t["kol_n"].format(n=_num(k["n"], lang), calls=_w("calls", k["n"], lang), t=_num(k["t"], lang),
                             toks=_w("toks", k["t"], lang), a=_num(k["a"], lang), accs=_w("accs", k["a"], lang),
                             up=_pct(k["up"], lang), loss=_pct(k["loss"], lang))]
    w = k.get("worst")
    allk, alln = _num(k["K"], lang), _num(k["N"], lang)
    if w:
        key = "kol_named" if names and _HANDLE.match(str(w.get("h") or "")) else "kol_plain"
        out.append(t[key].format(h=w.get("h"), d2=d2, k=_num(w["k"], lang), n=_num(w["n"], lang),
                                 ncalls=_w("ncalls", w["n"], lang), were=_w("were", w["k"], lang), K=allk, N=alln))
    else:
        out.append(t["kol_none"].format(d2=d2, K=allk, N=alln, ncalls=_w("ncalls", k["N"], lang),
                                        were=_w("were", k["K"], lang)))
    return out


def text(d, lang="en", names=False):
    """The plain text of one week from its stored JSON only: the intro, then each block that has data under its
    heading, then the foot. Names (the account, the token) are OFF unless asked for."""
    lang = _lang(lang)
    t = T[lang]
    d1, d2 = _span(d["start"], d["end"], lang)
    parts = [t["intro"].format(d1=d1, d2=d2)]
    for head, lines in (("grad_h", _grad_lines(d, t, lang, d1, d2)), ("rug_h_uz" if (d["blocks"].get("grad") or {}).get("all") else "rug_h", _rug_lines(d, t, lang, names)),
                        ("kol_h", _kol_lines(d, t, lang, names, d2))):
        if lines:
            parts.append(t[head] + "\n" + "\n".join(lines))
    parts.append(t["foot"])
    return "\n\n".join(parts) + "\n"


# ---------- the night job --------------------------------------------------------------------------------------------

def _zagreb(now):
    from zoneinfo import ZoneInfo
    return dt.datetime.fromtimestamp(now, dt.timezone.utc).astimezone(ZoneInfo("Europe/Zagreb"))


def night(now):
    """True inside 01-06 Europe/Zagreb."""
    return NIGHT[0] <= _zagreb(now).hour < NIGHT[1]


def closing(now):
    """True from 05:45 Zagreb on (and outside the night): no new read starts."""
    z = _zagreb(now)
    return not night(now) or (z.hour, z.minute) >= STOP_HM


def job(now=None, clock=time.time, out=print):
    """The scheduler's entry: outside 01-06 Zagreb one line and nothing read; inside, the oldest week that is missing
    or incomplete, one week a night, with one log line (seconds, pools read). Always returns 0."""
    now = clock() if now is None else now
    if not night(now):
        out("tjedno: outside 01-06 Zagreb, nothing read")
        return 0
    try:
        left = todo(now)
    except Exception as e:  # noqa: BLE001
        out(f"tjedno: could not list the weeks ({type(e).__name__})")
        return 0
    if not left:
        out("tjedno: no week to build")
        return 0
    return _run(left[0], now, False, clock, out, guard=True)


def _run(wk, now, force, clock, out, guard):
    if guard and closing(now):      # 21.12.: a start this late would read nothing, yet use up one of the week's tries
        out("tjedno: too close to the end of the night, nothing read")
        return 0
    stats, t0 = {}, clock()
    try:
        d = build(wk, now, force=force, stop=(lambda: closing(clock())) if guard else None, stats=stats)
        done = sum(1 for b in BLOCKS if d["blocks"][b].get("done"))
        out(f"tjedno: week {monday(wk[0])} in {clock() - t0:.1f} s, pools read {stats.get('pools', 0)}, "
            f"blocks done {done}/{len(BLOCKS)}, try {d.get('tries')}"
            + (", stopped before the end of the night" if stats.get("halted") else "")
            + (", final" if d.get("final") else "") + (", file not written" if stats.get("write_failed") else ""))
    except Exception as e:  # noqa: BLE001
        out(f"tjedno: week {monday(wk[0])} failed ({type(e).__name__})")
    return 0


def main(argv=None, clock=time.time, out=print):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["job"]:
        return job(clock=clock, out=out)
    if argv[:1] == ["now"] and len(argv) >= 2:
        wk, now = week_of(argv[1]), clock()
        if wk is None or wk not in weeks(now):
            out("tjedno: not a closed week (a Monday from 2026-12-07 whose week ended at least a day ago)")
            return 0
        day = "--dan" in argv[2:]
        if not day and not night(now):
            out("tjedno: outside 01-06 Zagreb, nothing read (the owner may add --dan)")
            return 0
        return _run(wk, now, True, clock, out, guard=not day)
    out("usage: python3 report/pregled.py job | now <monday YYYY-MM-DD> [--dan]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
