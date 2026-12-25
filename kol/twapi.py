"""twitterapi.io: cheap reads of KOL timelines when TWITTERAPI_IO_KEY is set (else kol/collect.timeline uses Apify).

Advanced search GET https://api.twitterapi.io/twitter/tweet/advanced_search?query=...&queryType=Latest&cursor=...
(header X-API-Key). Up to ~20 posts per page; we page until posts are older than the last round. Price (1.11.2026):
$0.15 per 1,000 posts returned, at least $0.00015 per request. Unlike the Apify actor there is no 50-post minimum
per query, so reading 400 accounts every 30 min costs about what their new posts cost.

Spend is estimated per request and kept per UTC day in kol.db kv 'twapi:<day>'; at timeline_twapi.daily_usd the
round stops (the rest waits for the next day). Every request is also metered in usage.db (service 'twitterapi').

27.11. (vlasnik): every request is also under the X budget (usage/xbudzet: 5 $ a day, 100 $ a month, by priority):
each function takes cat ("pozivi" | "otkrivanje" | "ostatak") and job (the name in the daily line); before a request
the most it can cost must fit (search stops its pages, the others raise xbudzet.Cap), after it what it cost is booked.

25.12.: the service was switched off on 19.12. (HTTP 410). Every request goes through kol/xprekid (one stop shared by
all processes): while it is off these functions raise Stoji, they never return an empty list for it.
kol/xizvor is the reader that replaces it, shipped off. While its switch is on search() goes through it (only the jobs
allowed there) and the other functions raise Stoji: the old service is never asked again. spremno(job) and stoji(job)
answer for the reader in force; money spent through it is under kv 'xizvor:<day>' (spent() adds both) and is booked by
hype/apify, so the daily report does not show it twice."""
import json
import os
import time
import urllib.parse
import urllib.request

from kol import xizvor, xprekid
from kol.xprekid import Stoji   # noqa: F401 - the callers catch twapi.Stoji

URL = "https://api.twitterapi.io/twitter/tweet/advanced_search"
PER_TWEET = 0.00015
MIN_REQ = 0.00015


def key():
    return os.environ.get("TWITTERAPI_IO_KEY") or None


def _get(query, cursor, timeout=30):
    q = urllib.parse.urlencode({"query": query, "queryType": "Latest", "cursor": cursor or ""})
    req = urllib.request.Request(f"{URL}?{q}", headers={"X-API-Key": key(), "User-Agent": "memesonar/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def spremno(job=None):
    """May this job read X at all: the key of the old service, or the switch and the job list of kol/xizvor."""
    return xizvor.spremno(xizvor.POSAO.get(job)) if xizvor.ukljuceno() else bool(key())


def stoji(job=None):
    """True while the source is off for everybody (kol/xprekid): no request would go out."""
    if job and xizvor.ukljuceno():
        return xizvor.stoji(xizvor.POSAO.get(job))
    return xprekid.stoji()


def tekst(job=None):
    return xizvor.tekst() if job and xizvor.ukljuceno() else xprekid.tekst()


def cost(n_tweets):
    return max(MIN_REQ, n_tweets * PER_TWEET)


def _day(now):
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def spent(con, now=None):
    d = _day(now or time.time())
    return sum(float(v) for (v,) in con.execute("SELECT value FROM kv WHERE key IN (?, ?)", (f"twapi:{d}", f"xizvor:{d}")))


MAX_PAGE = 20 * PER_TWEET   # the most one search page can cost (~20 posts)


def _add(con, usd, now, cat=None, job=None):
    try:
        from usage import xbudzet
        xbudzet.book(cat, usd, now, job or "kol")
    except Exception:  # noqa: BLE001
        pass
    k = f"twapi:{_day(now)}"
    con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = CAST(value AS REAL) + ?",
                (k, str(usd), usd))
    try:
        from usage import meter
        meter.record("twitterapi", "kol_timeline", usd)
    except ImportError:
        pass


def _room(cat, usd, now):
    try:
        from usage import xbudzet
    except ImportError:
        return True
    return xbudzet.room(cat, usd, now)


def _need(cat, usd, now):
    from usage import xbudzet
    xbudzet.need(cat, usd, now)


def search(con, query, since_ts, budget, get=None, max_pages=5, now=None, until_ts=None, cat=None, job=None, kraj=None):
    """Posts matching query newer than since_ts (and older than until_ts), newest first, as dicts calls_from_tweet
    understands. Stops at budget (USD spent today), at a post older than since_ts, or after max_pages. Raises Stoji
    when the source is off, also before the budget is asked: a stopped source is never an empty list. kraj: a dict that
    gets "cijelo" = True only when everything back to since_ts was read (no page cap, no budget stop)."""
    kraj = {} if kraj is None else kraj
    kraj["cijelo"] = False
    if get is None and xizvor.ukljuceno():
        return _kroz_xizvor(con, query, since_ts, budget, max_pages, now or time.time(), until_ts, job, kraj)
    xprekid.provjeri()
    get = get or _get
    now = now or time.time()
    q = f"{query} since_time:{int(since_ts)}" + (f" until_time:{int(until_ts)}" if until_ts else "")
    out, cursor = [], ""
    for _ in range(max_pages):
        if spent(con, now) >= budget or not _room(cat, MAX_PAGE, now):
            break
        d = xprekid.zovi(get, q, cursor)
        if d.get("status") == "error":   # 25.12.: an answered error is not "no posts" (as in makroinf/xapi)
            raise RuntimeError(str(d.get("msg") or d.get("message") or "greška izvora")[:120])
        tweets = d.get("tweets") or []
        _add(con, cost(len(tweets)), now, cat, job)
        from kol.collect import tweet_ts
        old = False
        for t in tweets:
            if (tweet_ts(t.get("createdAt")) or now) < since_ts:
                old = True
            else:
                out.append(t)
        cursor = d.get("next_cursor")
        if old or not d.get("has_next_page"):
            kraj["cijelo"] = True
            break
        if not cursor:
            break
    return out


def _kroz_xizvor(con, query, since_ts, budget, max_pages, now, until_ts, job, kraj):
    """search() through kol/xizvor: one run for as many posts as the pages would have held. Cap when the caller's
    budget has no room (an unread search must not count as done)."""
    from usage import xbudzet
    n = 20 * int(max_pages)
    left = budget - spent(con, now)
    if left < xizvor.max_usd(n):
        raise xbudzet.Cap("X budžet: ovaj posao danas nema mjesta za još jednu pretragu")
    q = f"({query})" if " OR " in query and not query.startswith("(") else query
    r = xizvor.search([xizvor.Upit(q, int(since_ts), int(until_ts) if until_ts else None, ())],
                      xizvor.POSAO.get(job), n)
    con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = CAST(value AS REAL) + ?",
                (f"xizvor:{_day(now)}", str(r.usd), r.usd))
    kraj["cijelo"] = not r.odrezano and not any(x.get("greska") for x in r.po_upitu)
    return r.objave


USER_URL = "https://api.twitterapi.io/twitter/user/info"
TWEETS_URL = "https://api.twitterapi.io/twitter/tweets"
PER_USER = 0.00018


def _get_url(url, params, timeout=30):
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                 headers={"X-API-Key": key(), "User-Agent": "memesonar/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def user_info(con, handle, get=None, now=None, cat=None, job=None):
    """Profile of one X account (bio, createdAt, followers, pinnedTweetIds, unavailable...) or None."""
    get = get or _get_url
    xprekid.provjeri()
    _need(cat, PER_USER, now or time.time())
    d = xprekid.zovi(get, USER_URL, {"userName": handle})
    _add(con, PER_USER, now or time.time(), cat, job)
    return d.get("data") if d.get("status") == "success" else None


def tweets(con, ids, get=None, now=None, cat=None, job=None):
    """Posts by id (the pinned post), as twitterapi.io returns them."""
    if not ids:
        return []
    get = get or _get_url
    xprekid.provjeri()
    _need(cat, cost(len(ids)), now or time.time())
    d = xprekid.zovi(get, TWEETS_URL, {"tweet_ids": ",".join(str(i) for i in ids)}) or {}
    if d.get("status") == "error" or not isinstance(d.get("tweets"), list):
        # 25.12.: an answered error is not "these posts are gone" (kol/deleted would take them out of the statistics)
        raise RuntimeError(str(d.get("msg") or d.get("message") or "greška izvora")[:120])
    out = d["tweets"]
    _add(con, cost(len(out)), now or time.time(), cat, job)
    return out


FOLLOWINGS_URL = "https://api.twitterapi.io/twitter/user/followings"


def followings(con, handle, page=200, get=None, now=None, cat=None, job=None):
    """Newest accounts `handle` follows (one page). 200 per page = $0.01 per 1,000, at least $0.0006 a call."""
    get = get or _get_url
    rate = 0.00001 if page >= 200 else 0.00002 if page >= 100 else 0.00003
    xprekid.provjeri()
    _need(cat, max(0.0006, page * rate), now or time.time())
    d = xprekid.zovi(get, FOLLOWINGS_URL, {"userName": handle, "cursor": "", "pageSize": page})
    out = d.get("followings") or []
    _add(con, max(0.0006, len(out) * rate), now or time.time(), cat, job)
    return out
