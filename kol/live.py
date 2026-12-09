"""Real-time following of the watchlist through the xquik monitor (Apify actor xquik/x-twitter-crypto-tracker).

Each new post of a watched KOL arrives within seconds at the dashboard's /hook/kol, goes into hype.db kol_mentions,
and the next hype scan (every 2 min) sees it as feature kol_x and as a candidate. The monitor bills $0.0045 per
account-hour, charged when the actor runs; it pauses after 24 h without a run, so sync() runs it every resync_h
hours and whenever the watchlist changes (stop for removed accounts, start for new ones).
"""
import os
import time
import urllib.parse

from kol import store


def hook_url():
    base = os.environ.get("RENDER_EXTERNAL_URL") or os.environ.get("KOL_HOOK_BASE")
    key = store.hook_key()
    if not base or not key:
        return None
    return f"{base.rstrip('/')}/hook/kol?key={urllib.parse.quote(key)}"


def plan(watch, monitored, last_run, now, resync_h):
    """(changed, due): the watchlist differs from what the monitor watches, or the periodic run is due."""
    changed = set(watch) != set(monitored)
    due = bool(watch) and now - (last_run or 0) >= resync_h * 3600
    return changed, due


def sync(con, cfg, monitor=None, now=None, log=print):
    """Bring the xquik monitor in line with the watch table: one call updates the monitor to the current list and
    charges the hours watched since the call before. An empty watchlist stops it. None without a public URL."""
    from hype import apify, sources
    monitor = monitor or sources.kol_monitor
    now = now or int(time.time())
    url = hook_url()
    if not url or not apify.enabled():
        return None
    watch = [r[0] for r in con.execute("SELECT handle FROM watch ORDER BY score DESC")]
    rows = dict(con.execute("SELECT handle, last_run FROM monitor"))
    last = max(rows.values()) if rows else 0
    why = apify.off("kol_monitor")
    if why:   # switched off in hype/apify.json "ugaseno": nothing is started or stopped again
        # 9.12. (vlasnik: „ugasi praćenje u sekundi odmah"): no stop call either. apify.check refuses every call of a
        # source that is off, the stop included, so the old stop call raised on every round and never cleared the rows;
        # the monitor pauses itself 24 h after its last run, so forgetting our rows is all that is left to do
        if not rows:
            return False
        con.execute("DELETE FROM monitor")
        con.commit()
        log(f"live: xquik monitor ugašen, više se ne pokreće ({len(rows)} računa; {why[:60]})")
        return True
    changed, due = plan(watch, list(rows), last, now, cfg["watch"]["resync_h"])
    import hashlib
    url_h = hashlib.sha256(url.encode()).hexdigest()[:16]
    try:
        old_h = (con.execute("SELECT value FROM kv WHERE key='kol_hook_url'").fetchone() or ("",))[0]
    except Exception:
        old_h = url_h
    if old_h != url_h and watch:      # new hook key (4.11.): the monitor must learn the new URL now
        changed = True
    if not changed and not due:
        return False
    hours = round((now - last) / 3600, 2) if rows else 0  # what this call charges for the accounts watched so far
    if watch:
        monitor(watch, url, hours=hours * len(rows) / max(len(watch), 1))
    else:
        monitor(list(rows), url, stop=True, hours=hours)
    con.execute("DELETE FROM monitor")
    con.executemany("INSERT INTO monitor VALUES (?,?,?)", [(h, now, now) for h in watch])
    try:
        con.execute("INSERT OR REPLACE INTO kv VALUES ('kol_hook_url', ?)", (url_h,))
    except Exception:
        pass
    con.commit()
    if changed:
        log(f"live: pratim uživo {len(watch)} KOL-ova: {', '.join('@' + h for h in watch) or '-'}")
    return True


def pause(con, cfg, monitor=None, now=None, log=print):
    """19.11. (ops/drustveni: influenceri i Telegram jednom u 5 dana): outside the refresh window the paid monitor is
    stopped once (the same call as an emptied watchlist; it settles the hours watched so far) and its rows cleared, so
    the next sync inside the window starts it again. False when nothing runs, None without a public URL / Apify."""
    from hype import apify, sources
    monitor = monitor or sources.kol_monitor
    now = now or int(time.time())
    url = hook_url()
    if not url or not apify.enabled():
        return None
    if apify.off("kol_monitor"):   # 9.12.: switched off for good: the same as sync, no call (its check would refuse it)
        return sync(con, cfg, monitor=monitor, now=now, log=log)
    rows = dict(con.execute("SELECT handle, last_run FROM monitor"))
    if not rows:
        return False
    last = max(rows.values())
    monitor(list(rows), url, stop=True, hours=round((now - last) / 3600, 2))
    con.execute("DELETE FROM monitor")
    con.commit()
    log(f"live: xquik monitor zaustavljen do sljedećeg društvenog prozora ({len(rows)} računa)")
    return True
