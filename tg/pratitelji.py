"""Telegram kanali: samo broj pratitelja, jednom tjedno (19.11.2026., vlasnik: "Makni Telegram KOL-ove iz izračuna. Ali
zadrži popis kanala, osvježen jednom tjedno, samo za broj pratitelja. Neka to bude samo informativni popis.").

What it does: for every channel on the existing list (tg.db channels with status active / quiet / slow: LIST_STATUS;
no discovery, no new channel is ever added here) it reads the subscriber count from the channel's public web preview
(https://t.me/s/<channel>, free, the page the reader always used; tg/reader.parse) and stores ONE row per channel per
week in tg.db tg_pratitelji (kanal, ts, pratitelji). Nothing else of the page is read or stored: no post, no text, no
call, no history; TGStat, Telethon and every paid source are gone with the old reader (19.11.).

26.12. (vlasnik: "Telegram kanale ćemo kompletno maknuti"): start.sh no longer starts it (the line to put back is there as a
comment); the rows stay and the public list reads them.

Cadence: TG_FOLLOWERS_EVERY_D (7) days per channel. A channel is due when its newest row is older than that, so the
job may be started daily (start.sh) and a pass cut short goes on the next day, but no channel is counted twice in a
week. Pace: GAP_S between pages, at most MAX_PER_PASS pages a pass, low priority (start.sh "low").

Order of a pass (8.12.2026., revizija ostalo-6): the due channels were read in name order, the first MAX_PER_PASS of
them. The list is far longer than a week of passes can cover, so the pass kept recounting the start of the alphabet
(due again after 7 days, first in line again) and never reached the rest: on 7.12. the public list had a new count
only for names beginning with "a", 170 of 179 rows still carried the old reader's count of 17-19 Nov. Now:
  1. the channels a public page shows come first (ui/seoindex.tg_filtered, read-only; a list that cannot be read
     means no priority, never a stopped pass),
  2. the rest follow in the order of their last attempt, oldest first (tg_pratitelji_pokusaj: one status row per
     channel), so every channel gets its turn and one that cannot be read goes to the back of the line instead of
     being asked first again on every pass.
The number of pages is unchanged: at most MAX_PER_PASS a pass.

    python3 run_tg.py pratitelji           one pass now (only the due channels)
    python3 run_tg.py status               the list, counts and the last pass

Readers: ui/telegrampub.py (the public /telegram-channels pages), ui/bloglive.py, ui/blogcharts.py.
"""
import os
import time

from tg import reader, store

EVERY_D = float(os.environ.get("TG_FOLLOWERS_EVERY_D") or 7)
LIST_STATUS = ("active", "quiet", "slow")
LIST_SQL = "status IN ('active', 'quiet', 'slow')"   # = LIST_STATUS (stanja/registar.py reads the literals here)
GAP_S = 1.5
MAX_PER_PASS = 400

SCHEMA = """
CREATE TABLE IF NOT EXISTS tg_pratitelji (kanal TEXT, ts INTEGER, pratitelji INTEGER, PRIMARY KEY (kanal, ts));
CREATE INDEX IF NOT EXISTS tg_pratitelji_ts ON tg_pratitelji (ts);
CREATE TABLE IF NOT EXISTS tg_pratitelji_pokusaj (kanal TEXT PRIMARY KEY, ts INTEGER, ok INTEGER);
"""
# tg_pratitelji_pokusaj: when a pass last asked for the channel's page and whether it got a count (a status, not a
# history: the counts themselves are the rows of tg_pratitelji and are never overwritten)

# (days of the change, how many days older than that the earlier count may be): a count three weeks old is no base for
# a "7 days" change. Weekly counts lie 7 to 8 days apart, so half a week and one week of slack cover a late pass.
WINDOWS = ((7, 3.5), (30, 7.0))


def ensure(con):
    con.executescript(SCHEMA)


def kanali(con):
    """[name] of the existing list (no discovery: the list is what it was on 19.11.)."""
    return [n for (n,) in con.execute(f"SELECT name FROM channels WHERE {LIST_SQL} ORDER BY name")]


def due(con, now=None, every_d=None):
    """[name] whose newest follower row is older than every_d days (or that have none)."""
    now = int(now or time.time())
    cut = now - int(float(every_d if every_d is not None else EVERY_D) * 86400)
    ensure(con)
    last = dict(con.execute("SELECT kanal, MAX(ts) FROM tg_pratitelji GROUP BY kanal"))
    return [n for n in kanali(con) if (last.get(n) or 0) <= cut]


def red(con, now=None, every_d=None, prvi=()):
    """The due channels in the order a pass reads them: the channels a public page shows (`prvi`, names in any case)
    first, then the rest; inside each group the channel whose last attempt is the oldest comes first (never asked:
    first), then by name."""
    todo = due(con, now, every_d)
    last = dict(con.execute("SELECT kanal, ts FROM tg_pratitelji_pokusaj"))
    low = {str(n).lower() for n in (prvi or ())}
    return sorted(todo, key=lambda n: (n.lower() not in low, last.get(n) or 0, n))


def _javni():
    """Names of the channels the public pages show (ui/seoindex.tg_filtered: read-only, no state is written). An empty
    set when that list cannot be read: the pass then goes through the whole list in plain rotation."""
    try:
        from ui import seoindex
        return set(seoindex.tg_filtered() or ())
    except Exception:  # noqa: BLE001 - the priority is a convenience, never a reason to stop counting
        return set()


def _pokusaj(con, name, now, ok):
    con.execute("INSERT OR REPLACE INTO tg_pratitelji_pokusaj (kanal, ts, ok) VALUES (?,?,?)", (name, now, int(ok)))
    con.commit()


def _stari_broj(con, name):
    """Before a channel's first weekly row overwrites channels.subs: the count the old reader left there is kept as a
    row of its own day. Only when its last read succeeded (fails = 0): the old reader moved checked_ts on a failed
    read too, and then the count and the time do not belong together."""
    if con.execute("SELECT 1 FROM tg_pratitelji WHERE kanal = ? LIMIT 1", (name,)).fetchone():
        return
    r = con.execute("SELECT subs, checked_ts FROM channels WHERE name = ? AND COALESCE(fails, 0) = 0", (name,)).fetchone()
    if r and r[0] and r[1]:
        con.execute("INSERT OR IGNORE INTO tg_pratitelji VALUES (?,?,?)", (name, int(r[1]), int(r[0])))


def subs_of(page):
    """(subscribers, title) from a t.me/s page: only the channel header is used, never the posts."""
    info = reader.parse_header(page)
    return info["subs"], info["title"]


def run(con=None, now=None, fetch=None, sleep=time.sleep, log=print, every_d=None, limit=MAX_PER_PASS, prvi=None):
    """One pass over the due channels, in the order of red(). prvi: names counted first (None = the channels the
    public pages show). -> {"due", "first", "asked", "read", "rows", "fails", "nopage"}: due = channels waiting,
    first = how many of them a public page shows, asked = pages requested (at most `limit`), read = pages that came
    back, rows = counts stored, fails = channels without a count, nopage = of those, pages without a counter."""
    own = con is None
    con = con or store.connect()
    fetch = fetch or reader.fetch
    try:
        ensure(con)
        now = int(now or time.time())
        low = {str(n).lower() for n in (_javni() if prvi is None else prvi)}
        todo = red(con, now, every_d, low)
        out = {"due": len(todo), "first": sum(1 for n in todo if n.lower() in low), "asked": 0, "read": 0, "rows": 0,
               "fails": 0, "nopage": 0}
        for i, name in enumerate(todo[:limit]):
            if i:
                sleep(GAP_S)
            out["asked"] += 1
            try:
                subs, title = subs_of(fetch(name))
            except Exception as e:  # noqa: BLE001 - one channel never stops the pass
                out["fails"] += 1
                _pokusaj(con, name, now, 0)
                log(f"tg pratitelji: {name} nije pročitan ({type(e).__name__})")
                continue
            out["read"] += 1
            if not subs:
                out["fails"] += 1
                out["nopage"] += 1
                _pokusaj(con, name, now, 0)
                continue
            _stari_broj(con, name)
            con.execute("INSERT OR IGNORE INTO tg_pratitelji VALUES (?,?,?)", (name, now, int(subs)))
            con.execute("UPDATE channels SET subs = ?, title = COALESCE(?, title), checked_ts = ? WHERE name = ?",
                        (int(subs), title, now, name))
            _pokusaj(con, name, now, 1)
            out["rows"] += 1
        store.kv_set(con, "pratitelji_zadnji", {"ts": now, **out})
        con.commit()
        log(f"tg pratitelji: {out['rows']} kanala osvježeno (na redu {out['due']}, od toga s javnih stranica "
            f"{out['first']}; traženo {out['asked']}, nije uspjelo {out['fails']}, od toga stranica bez brojača "
            f"{out['nopage']}); sljedeće za {EVERY_D:g} dana")
        return out
    finally:
        if own:
            con.close()


def _prije(series, ts):
    """(ts, n) of the newest row at or before ts in [(ts, n)] (oldest first), else None."""
    hit = None
    for row in series:
        if row[0] <= ts:
            hit = row
        else:
            break
    return hit


def promjena(series, days, slack_d):
    """The newest count minus the count `days` days before it: the newest row at least that old, and only when it is
    at most slack_d days older than that. None without such a row (a change over three weeks under "7 days" is the
    wrong number, not a late one)."""
    if not series:
        return None
    ts, n = series[-1]
    p = _prije(series, ts - days * 86400 + 3600)
    if p is None or ts - p[0] > (days + slack_d) * 86400:
        return None
    return n - p[1]


def promjene(series):
    """(d7, d30) of a channel's rows [(ts, n)] (oldest first)."""
    return tuple(promjena(series, d, sl) for d, sl in WINDOWS)


def pregled(path=None, now=None):
    """[{kanal, naslov, pratitelji, d7, d30, ts}] of the list, most followers first; [] without tg.db.
    d7 / d30: the change against the count 7 / 30 days before the newest one (promjena; None until there is one).
    A channel without any weekly row yet shows the count tg.db already had (channels.subs, ts = checked_ts)."""
    con = store.ro(path)
    if con is None:
        return []
    try:
        try:
            chans = con.execute(f"SELECT name, title, subs, checked_ts FROM channels WHERE {LIST_SQL}").fetchall()
        except Exception:  # noqa: BLE001 - an old or empty file
            return []
        rows = {}
        try:
            for k, ts, n in con.execute("SELECT kanal, ts, pratitelji FROM tg_pratitelji ORDER BY kanal, ts"):
                rows.setdefault(k, []).append((int(ts), int(n)))
        except Exception:  # noqa: BLE001 - the table comes with the first weekly pass
            rows = {}
    finally:
        con.close()
    out = []
    for name, title, subs, checked in chans:
        s = rows.get(name) or []
        if s:
            ts, n = s[-1]
            d7, d30 = promjene(s)
        else:
            ts, n, d7, d30 = checked, subs, None, None
        out.append({"kanal": name, "naslov": title, "pratitelji": n, "d7": d7, "d30": d30, "ts": ts})
    out.sort(key=lambda r: (-(r["pratitelji"] or 0), r["kanal"]))
    return out


def zadnji(path=None):
    """The last pass's kv record, or None."""
    con = store.ro(path)
    if con is None:
        return None
    try:
        return store.kv_get(con, "pratitelji_zadnji")
    except Exception:  # noqa: BLE001
        return None
    finally:
        con.close()
