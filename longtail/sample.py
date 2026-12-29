"""A small real sample of the tracker without any API key (the judge path).

  python3 run_longtail.py sample [--list longtail/sample_pools.tsv]      # load the list keyless, write the report
  python3 run_longtail.py sample --fetch-list [--list-url URL]          # the list missing: download it first
  python3 longtail/sample.py --export 2026-11-20 [--cap 200] [--db PATH] [--out PATH]   # where the tracker runs

The live site serves the list itself at /graduation-survival/sample.tsv (ui/longtailpub.sample_tsv: one past UTC day,
every graduation of it at least 9 days old, a `#` comment line on top); `fetch_list` downloads it with one keyless
GET and writes it only after read_list accepts it.

The list is a tab-separated text file, one graduation per line: pool, token (mint), launchpad, created_ts. `#` lines
are comments. It holds only public on-chain identifiers of pools and mints: no wallet, no holder share, no name.

`load` re-reads every listed pool from the public GeckoTerminal API (CoinGecko's keyless on-chain API): one
pools/multi pass (30 pools per call) for the name and one live reading, then one hourly OHLCV call per pool, the
same path `collect.finalize` stores in production. Pools the public API returns nothing for drop out of the numbers
exactly as they do in production. The public API allows about 10 calls a minute, so `load` keeps to that pace; when
the API still answers "too many requests" it waits and asks again, and when that does not help it stops with one line
(`Stopped`) and the next run continues with the pools it has not read.

Module-level imports are only the standard library, longtail.collect and ui.longtailpub, so this file also runs as a
single pasted copy (`python3 /tmp/sample.py --export ...` from the app directory) on a checkout without it.
"""
import argparse
import math
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

if __name__ == "__main__":   # a pasted copy in /tmp: the app directory (cwd) holds the longtail and ui packages
    sys.path.insert(0, os.getcwd())

from longtail import collect  # noqa: E402
from ui.longtailpub import db_path  # noqa: E402

COLUMNS = ("pool", "token", "launchpad", "created_ts")
# 14.12.2026 (review of the judge path): the public API's own docs say "limited to approximately 10 calls/minute";
# at the keyless pace of longtail.gecko (2.2 s) the ninth call of a clean run got "too many requests" and the load
# ended in a traceback. The sample keeps to the documented limit and outlasts a refusal instead.
PUBLIC_GAP_S = 6.0    # seconds between two calls of the load: about 10 calls a minute
RETRY_WAIT_S = 60     # the client gave up on a call (its own five tries): wait this long, then the same call again
RETRY_ROUNDS = 3      # that many waits in a row without an answer and the load stops; the next run continues
UNREACHABLE = "CoinGecko unreachable"   # how longtail.gecko's RuntimeError starts after its five tries
PROGRESS_EVERY = 10   # 14.12. (clean-clone check): one line per this many pools; a 20 to 40 minute load is not silent
LIST_URL = "https://memesonar.app/graduation-survival/sample.tsv"   # the live site's list (ui/longtailpub.SAMPLE)
MAX_LIST_BYTES = 1_000_000   # 200 rows are about 30 KB


class FetchError(Exception):
    """Why the list could not be downloaded, in one line; nothing was written."""


class Stopped(Exception):
    """The public API kept refusing or could not be reached, in one line. Every pool read before it is committed,
    so the same command continues with the rest."""


def read_list(path):
    """[{pool, token, launchpad, created_ts}] from the list file; ValueError on any malformed line."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) != len(COLUMNS):
                raise ValueError(f"{path}:{i}: expected {len(COLUMNS)} tab-separated columns "
                                 f"({', '.join(COLUMNS)}), got {len(parts)}")
            pool, token, lp, ts = (p.strip() for p in parts)
            if lp not in collect.LAUNCHPADS:
                raise ValueError(f"{path}:{i}: unknown launchpad {lp!r} (known: {', '.join(collect.LAUNCHPADS)})")
            if not pool or not token:
                raise ValueError(f"{path}:{i}: empty pool or token")
            try:
                created = int(ts)
            except ValueError:
                raise ValueError(f"{path}:{i}: created_ts is not a unix time: {ts!r}") from None
            rows.append({"pool": pool, "token": token, "launchpad": lp, "created_ts": created})
    return rows


def fetch_list(url, path, opener=None, timeout=60):
    """Download the list from the live site into `path`: one GET, no key, no cookie. The file is written only when
    read_list accepts it and it holds at least one graduation; returns its rows. FetchError (one line) otherwise,
    and then nothing is written."""
    from longtail import gecko as G   # the tracker's own client name; no key or header of any kind
    req = urllib.request.Request(url, headers={"User-Agent": G.UA, "Accept": "text/plain"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
            status = getattr(r, "status", 200)
            data = r.read(MAX_LIST_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise FetchError(f"{url} answered HTTP {e.code}; the list is not available there right now") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise FetchError(f"could not reach {url} ({getattr(e, 'reason', e)})") from None
    if status != 200:
        raise FetchError(f"{url} answered HTTP {status}; the list is not available there right now")
    if len(data) > MAX_LIST_BYTES:
        raise FetchError(f"{url} returned more than {MAX_LIST_BYTES} bytes; that is not the sample list")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise FetchError(f"{url} did not return UTF-8 text; that is not the sample list") from None
    folder = os.path.dirname(path) or "."
    part = path + ".part"
    try:
        os.makedirs(folder, exist_ok=True)
        with open(part, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    except OSError as e:   # 8.12. (review): a full disk or a file in the way is one line too, never a traceback
        _drop(part)
        raise FetchError(f"could not write {path} ({e.strerror or e})") from None
    try:
        rows = read_list(part)
        if not rows:
            raise ValueError("no graduation in it")
    except ValueError as e:
        _drop(part)
        raise FetchError(f"{url} did not return a valid sample list ({str(e).replace(part + ':', 'line ')})") from None
    try:
        os.replace(part, path)
    except OSError as e:
        _drop(part)
        raise FetchError(f"could not write {path} ({e.strerror or e})") from None
    return rows


def _drop(path):
    """Remove a half-written download; nothing else is ever removed here."""
    try:
        os.remove(path)
    except OSError:
        pass


def open_ro(path):
    """A read-only connection (sqlite URI mode=ro): the export never writes to the tracker's database."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"no tracker database at {path}")
    uri = "file:" + urllib.parse.quote(os.path.abspath(path)) + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def _day_bounds(day):
    d = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    start = int(d.timestamp())
    return start, start + 86400


def _followed(con, start, end):
    """28.12.: which part of that day's graduations the tracker followed, for the rule line, with the time of a change on
    the day itself; "" for a day followed in full (longtail/vlastiti.py)."""
    from longtail import lt2
    parts, t = [], start                       # [(until when, what)]
    for x in lt2.uzorak(con, start, end):
        if x["since_ts"] > t:
            parts.append((x["since_ts"], "all of that day's"))
        t = min(end, x.get("until_ts", end))
        parts.append((t, f"a random sample of that day's, about {round(x['share'] * 100)} of 100"))
    if parts and t < end:
        parts.append((end, "all of that day's"))
    said = [f"until {time.strftime('%H:%M', time.gmtime(b))} UTC {w}" for b, w in parts[:-1]] + [w for _b, w in parts[-1:]]
    return f" ({'; then '.join(said)})" if said else ""


def export_list(con, day, cap=200, now=None):
    """The list text for one UTC day: every graduation pool the tracker recorded with created_ts on that day, all three
    launchpads, oldest first, cut at `cap`. Reads only table `pools` (four columns); never a wallet or holder table."""
    start, end = _day_bounds(day)
    cols = {r[1] for r in con.execute("PRAGMA table_info(pools)")}
    lp_col = "launchpad" if "launchpad" in cols else "NULL"
    out = []
    for r in con.execute(f"SELECT pool, token, dex, {lp_col} AS launchpad, created_ts FROM pools "
                         "WHERE created_ts >= ? AND created_ts < ? ORDER BY created_ts, pool", (start, end)):
        if len(out) >= cap:
            break
        lp = r["launchpad"] or collect.launchpad_of({"dex": r["dex"], "token": r["token"]})
        if lp not in collect.LAUNCHPADS or not r["pool"] or not r["token"]:
            continue
        out.append(f'{r["pool"]}\t{r["token"]}\t{lp}\t{int(r["created_ts"])}')
    exported = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(now or time.time()))
    head = [f"# rule: every graduation the tracker recorded{_followed(con, start, end)} with created_ts on {day} (UTC), all three launchpads "
            f"({', '.join(collect.LAUNCHPADS)}), oldest first, cut at {cap}; day {day}; rows {len(out)}; "
            f"exported {exported}",
            "# columns: " + "\t".join(COLUMNS)]
    return "\n".join(head + out) + "\n"


def calls_needed(n_pools, n_paths):
    return math.ceil(n_pools / 30) + n_paths


def load(con, rows, gk, now=None, log=print, rpc=None):
    """Load the listed graduations into `con` from the keyless public API. Refuses a client with a key.
    Returns {"pools", "paths", "empty", "calls"}. Keeps to the public limit (PUBLIC_GAP_S between calls). A call the
    client gave up on is asked again after RETRY_WAIT_S; after RETRY_ROUNDS such waits in a row it raises Stopped,
    with every pool read so far committed."""
    if getattr(gk, "key", None) != "":
        raise ValueError("the sample runs only without an API key (Gecko(key=''))")
    from longtail import gecko as G
    if gk.min_gap:   # a client built with no gap at all (a fake transport in the tests) is left as it is
        gk.min_gap = max(gk.min_gap, PUBLIC_GAP_S)
    now = int(now or time.time())
    for r in rows:
        con.execute("INSERT OR IGNORE INTO pools (pool, token, dex, created_ts, first_seen_ts, launchpad) "
                    "VALUES (?,?,?,?,?,?)", (r["pool"], r["token"], collect.LAUNCHPADS[r["launchpad"]][0],
                                             r["created_ts"], now, r["launchpad"]))
    con.commit()
    pools = list(dict.fromkeys(r["pool"] for r in rows))
    created = {r["pool"]: r["created_ts"] for r in rows}
    todo = [p for p in pools if not con.execute("SELECT 1 FROM candles WHERE pool=? LIMIT 1", (p,)).fetchone()]
    n_calls = calls_needed(len(pools), len(todo))
    log(f"sample: {len(pools)} graduations, {n_calls} keyless calls to the public GeckoTerminal API, "
        f"about {max(1, round(n_calls * PUBLIC_GAP_S / 60))} min at its limit of about 10 calls a minute "
        '(longer when it answers "too many requests": the load waits and goes on)')
    start = gk.calls
    read = len(pools) - len(todo)   # pools whose hourly path an earlier run already stored

    def ask(fn, *args, **kw):
        """One read through the client; a refusal that outlasts the client's own tries is waited out."""
        for left in range(RETRY_ROUNDS, -1, -1):
            try:
                return fn(*args, **kw)
            except RuntimeError as e:
                if not str(e).startswith(UNREACHABLE):
                    raise
                if not left:
                    raise Stopped(
                        "the public GeckoTerminal API is still not answering (too many requests, or no connection); "
                        f"{read} of {len(pools)} pools are read and kept. Wait a few minutes and run the same "
                        "command again: it continues with the pools it has not read.") from None
                log(f"sample: the public API is not answering (too many requests, or no connection); {read} of "
                    f"{len(pools)} pools read so far, waiting {RETRY_WAIT_S} s, then the same call again")
                time.sleep(RETRY_WAIT_S)

    for i in range(0, len(pools), 30):   # one call per 30 pools, as Gecko.pools splits them
        for p in ask(gk.pools, pools[i:i + 30]):
            s = G.snapshot(p)
            if s["pool"] in created:
                if s["name"]:
                    con.execute("UPDATE pools SET name=? WHERE pool=? AND name IS NULL", (s["name"], s["pool"]))
                collect._obs(con, s, now, created[s["pool"]])
        con.commit()
    for pool in todo:
        before = min(created[pool] + (collect.HORIZON_H + 2) * 3600, now)
        for c in ask(G.ohlcv_hour, gk, pool, limit=collect.HORIZON_H + 2, before=before):
            con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?)", (pool, *c[:6]))
        con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,0,0,0,0,0)", (pool, -1))   # marker, as in finalize
        con.commit()
        read += 1
        if read % PROGRESS_EVERY == 0 and read < len(pools):
            log(f"sample: {read} of {len(pools)} pools read")
    collect.set_grad_price(con)
    paths = sum(1 for p in pools if con.execute("SELECT 1 FROM candles WHERE pool=? AND ts>0 LIMIT 1",
                                                (p,)).fetchone())
    empty = len(pools) - paths
    log(f"sample: {paths} of {len(pools)} pools got an hourly path; the public API returned nothing for {empty} "
        "(they drop out of the numbers, exactly as in production)")
    if rpc is not None:
        authority_now(con, rpc, [r["token"] for r in rows], now, log)
    return {"pools": len(pools), "paths": paths, "empty": empty, "calls": gk.calls - start}


def authority_now(con, rpc, tokens, now, log=print):
    """Mint and freeze authority read NOW from Solana RPC (getAccountInfo, one call per mint), stored only in the
    sample's own table `sample_onchain`: never in pools.mint_auth / freeze_auth / holders_src, which mean
    "read at graduation" and feed the page."""
    con.execute("CREATE TABLE IF NOT EXISTS sample_onchain (token TEXT PRIMARY KEY, mint_auth INTEGER, "
                "freeze_auth INTEGER, read_ts INTEGER)")
    tokens = list(dict.fromkeys(tokens))
    read = held = 0
    for t in tokens:
        info = rpc.mint_info(t)
        if not info:
            continue
        read += 1
        held += bool(info["mint_auth"] or info["freeze_auth"])
        con.execute("INSERT OR REPLACE INTO sample_onchain VALUES (?,?,?,?)",
                    (t, int(info["mint_auth"]), int(info["freeze_auth"]), int(now)))
    con.commit()
    log(f"read now, not at graduation: {held} of {read} mints still have a mint or freeze authority"
        + (f" ({len(tokens) - read} could not be read)" if read < len(tokens) else ""))
    return held, read


def export_main(argv=None):
    ap = argparse.ArgumentParser(description="Export one day of graduations as a sample list (read-only).")
    ap.add_argument("--export", dest="day", required=True, help="UTC day, YYYY-MM-DD")
    ap.add_argument("--cap", type=int, default=200)
    ap.add_argument("--db", default=None, help="tracker database (default: the tracker's own path)")
    ap.add_argument("--out", default=None, help="output file (default: print)")
    a = ap.parse_args(argv)
    return export_to(a.db or db_path(), a.day, a.cap, a.out)


def export_to(db, day, cap=200, out=None):
    _day_bounds(day)   # a bad day fails before the database is opened
    con = open_ro(db)
    try:
        text = export_list(con, day, cap)
    finally:
        con.close()
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {text.count(chr(10)) - 2} graduations of {day} to {out}")
    else:
        sys.stdout.write(text)
    return text


if __name__ == "__main__":
    export_main()
