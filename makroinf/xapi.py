"""twitterapi.io for makroinf: the same endpoints and prices as kol/twapi.py (advanced search $0.15 per 1000 posts
returned, at least $0.00015 a request; user info $0.00018), but booked in makroinf.db (store.book, phase caps) and in
usage.db as twitterapi / makroinf, never in kol.db's day counter of the KOL scanner.

Every call first checks that its most possible cost fits what is left of the phase's cap (a search page: page_posts
posts; a lookup by id: the ids asked); None = the cap is reached (the caller stops cleanly). `get(url, params)` is the
test seam (tests pass a fake; nothing then reaches the network). The key is read from the environment by kol/twapi and
never logged."""
import time

from kol import twapi, xprekid
from makroinf import store

USER_SEARCH_URL = "https://api.twitterapi.io/twitter/user/search"
PER_USER = twapi.PER_USER     # Pretpostavka for user search: billed like the profile, per user returned


class CapReached(Exception):
    """The phase's cap does not allow the next call."""


class NoCredit(CapReached):
    """twitterapi.io answered HTTP 402 (the account's credits are spent): nothing is fetched until it is topped up."""


class Ugasen(CapReached, xprekid.Stoji):
    """25.12.: the source answered HTTP 410 (switched off), here or in any other process (kol/xprekid): no request for
    24 h, then one try. The callers stop on it like on a cap, but nothing may be marked finished because of it
    (ugasen() tells them)."""


def ugasen():
    """True while the source is off for every process."""
    return xprekid.stoji()


# 16.11.: from 05:45 UTC every call answered "402 Payment Required" and the discovery kept probing account after
# account. One 402 now stops every makroinf call for NO_CREDIT_S (the callers already stop cleanly on CapReached), one
# line says so, and the next try after the pause finds out whether the account was topped up. Nothing is billed.
NO_CREDIT_S = 1800
NO_CREDIT_TEXT = ("twitterapi.io: krediti potrošeni (HTTP 402 Payment Required): dohvat s X-a stoji dok se račun ne "
                  "nadoplati; ponovni pokušaj za 30 min")
_NC = {"until": 0.0}


def no_credit(now=None):
    """True while the pause after an HTTP 402 lasts."""
    return bool(_NC["until"]) and (now or time.time()) < _NC["until"]   # no clock read while nothing is paused


def reset():
    _NC["until"] = 0.0


def _call(get, url, params):
    try:
        return xprekid.zovi(_get(get), url, params)
    except xprekid.Stoji as e:
        raise Ugasen(str(e)) from None
    except Exception as e:  # noqa: BLE001 - only the 402 is ours, the rest goes up unchanged
        if getattr(e, "code", None) == 402:
            _NC["until"] = time.time() + NO_CREDIT_S
            print("makroinf: " + NO_CREDIT_TEXT, flush=True)
            raise NoCredit(NO_CREDIT_TEXT) from None
        raise


def stopped(c=None):
    """18.11. (owner: "Kako je moguće da je ... na Twitter API dodano $50 kredita i sve je potrošeno u 3 dana?"): this
    module spends nothing on twitterapi until the owner approves a budget again (config "twapi_stop", default True):
    the history bought on 15-16.11. ($35.16, 221,545 posts of 500 accounts) stays and every test on it is free, while
    the index it feeds did not beat "always bull" on the locked test (32 % against 34 %, n=158). With the stop the
    module behaves as if no key were set: no call, no cap consumed, no wave marked finished."""
    return bool((c or store.config()).get("twapi_stop"))


def has_key(get=None):
    return get is not None or (bool(twapi.key()) and not stopped())


def _get(get):
    return get or twapi._get_url


def _need(con, kind_usd, ph, c, now):
    if ugasen():
        raise Ugasen(xprekid.tekst())
    if no_credit():
        raise NoCredit(NO_CREDIT_TEXT)
    left = store.left(con, "twapi", ph, now, c)
    if left + 1e-12 < kind_usd:
        raise CapReached(f"strop twitterapi ({ph}) dosegnut: ostalo {left:.4f} $")
    from usage import xbudzet   # 27.11. (vlasnik): macro only from the X budget's leftover share (priority 3)
    if not xbudzet.room("ostatak", kind_usd, now):
        raise CapReached("X budžet (ostatak: makro i opći sken) za danas potrošen")


def search_page(con, query, cursor, ph, c, now=None, get=None, what="pretraga"):
    """One page of advanced search (Latest): (tweets, next_cursor or None)."""
    now = now or time.time()
    _need(con, twapi.cost(int(c["page_posts"])), ph, c, now)
    d = _call(get, twapi.URL, {"query": query, "queryType": "Latest", "cursor": cursor or ""}) or {}
    if d.get("status") == "error" or (d.get("error") and not d.get("tweets")):   # not billed, the unit stays to do
        raise RuntimeError(f"twitterapi: {str(d.get('msg') or d.get('message') or d.get('error'))[:120]}")
    tw = [t for t in (d.get("tweets") or []) if isinstance(t, dict)]
    store.book(con, "twitterapi", twapi.cost(len(tw)), ph, what, now)
    nxt = d.get("next_cursor") if d.get("has_next_page") else None
    return tw, (nxt or None)


def user(con, handle, ph, c, now=None, get=None):
    """Profile dict of one account, {"unavailable": True, ...} when X says so, or None (unknown / API error)."""
    now = now or time.time()
    _need(con, PER_USER, ph, c, now)
    d = _call(get, twapi.USER_URL, {"userName": handle}) or {}
    store.book(con, "twitterapi", PER_USER, ph, "profil", now)
    if d.get("status") != "success":
        msg = str(d.get("msg") or d.get("message") or "")
        if "suspend" in msg.lower() or "not found" in msg.lower() or "not exist" in msg.lower():
            return {"unavailable": True, "unavailableReason": msg[:120]}
        return None
    return d.get("data") or None


def user_search(con, query, ph, c, now=None, get=None, limit=20):
    """Accounts matching `query` (twitterapi.io user search): [dict]."""
    now = now or time.time()
    _need(con, PER_USER * limit, ph, c, now)
    d = _call(get, USER_SEARCH_URL, {"query": query}) or {}
    users = [u for u in (d.get("users") or d.get("data") or []) if isinstance(u, dict)][:limit]
    store.book(con, "twitterapi", max(PER_USER, PER_USER * len(users)), ph, "pretraga računa", now)
    return users


def by_ids(con, ids, ph, c, now=None, get=None):
    """Posts by id (missing ones are not returned): [tweet]."""
    now = now or time.time()
    if not ids:
        return []
    _need(con, twapi.cost(len(ids)), ph, c, now)
    d = _call(get, twapi.TWEETS_URL, {"tweet_ids": ",".join(str(i) for i in ids)}) or {}
    if d.get("status") == "error" or not isinstance(d.get("tweets"), list):   # 25.12.: never "these posts are gone"
        raise RuntimeError(f"twitterapi: {str(d.get('msg') or d.get('message') or d.get('error') or 'bez objava')[:120]}")
    out = [t for t in (d.get("tweets") or []) if isinstance(t, dict)]
    store.book(con, "twitterapi", twapi.cost(len(out)), ph, "provjera brisanja", now)
    return out


def followings(con, handle, ph, c, now=None, get=None, page=200):
    now = now or time.time()
    _need(con, 0.0006 + page * 0.00001, ph, c, now)
    d = _call(get, twapi.FOLLOWINGS_URL, {"userName": handle, "cursor": "", "pageSize": page}) or {}
    out = [u for u in (d.get("followings") or []) if isinstance(u, dict)]
    store.book(con, "twitterapi", max(0.0006, len(out) * 0.00001), ph, "praćeni", now)
    return out


def followings_page(con, handle, ph, c, now=None, get=None, cursor="", page=200, what="praćeni"):
    """One page of the accounts `handle` follows: ([user], next_cursor or None). 200 a page = $0.01 per 1,000
    (kol/twapi.followings), at least $0.0006 a call."""
    now = now or time.time()
    _need(con, max(0.0006, page * 0.00001), ph, c, now)
    d = _call(get, twapi.FOLLOWINGS_URL, {"userName": handle, "cursor": cursor or "", "pageSize": page}) or {}
    if d.get("status") == "error":
        raise RuntimeError(f"twitterapi: {str(d.get('msg') or d.get('message'))[:120]}")
    out = [u for u in (d.get("followings") or []) if isinstance(u, dict)]
    store.book(con, "twitterapi", max(0.0006, len(out) * 0.00001), ph, what, now)
    nxt = d.get("next_cursor") if d.get("has_next_page") else None
    return out, (nxt or None)
