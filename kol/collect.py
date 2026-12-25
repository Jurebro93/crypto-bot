"""Calls from X: every tweet the bot already paid for (hype.db apify_cache), webhook mentions, and two small
searches of our own (follow-up on tokens that KOLs are calling, latest tweets of the best KOLs).

A call is one (tweet, token) pair. The token is any Solana CA in the tweet text; a token search also counts a
tweet that only writes the $TICKER, as match "ticker", when the tweet names no other CA.
"""
import datetime as dt
import json
import os
import re
import sqlite3
import time

from hype.telegram import _CA, _TICKER

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYPE_DB = os.environ.get("HYPE_DB", os.path.join(ROOT, "hype.db"))
X_ACTOR = "apidojo/tweet-scraper"
CACHE_PREFIXES = ("x_buzz:", "kol_search:", "kol_timeline:")

# "15X on $ICOIN", "78.6x on my tg", "did a 20x", "115x $ICOIN" (post opens with the multiple): bragging about a
# past pump, not a call. "next 100x" inside a sentence stays a call.
_BRAG = re.compile(r"\b\d+(?:[.,]\d+)?\s?x\s+(?:on|from|up|in|with|done|already|secured|profit|gain|since)\b"
                   r"|\b(?:did|hit|printed|secured|called|up|done|made)\s+(?:a\s+|an\s+)?\d+(?:[.,]\d+)?\s?x\b"
                   r"|^\W*\d+(?:[.,]\d+)?\s?x\b", re.I)


def _int(x):
    try:
        return int(float(str(x).replace(",", "")))
    except (TypeError, ValueError):
        return 0


def tweet_ts(s):
    """'Fri Oct 30 21:58:58 +0000 2026' or ISO -> unix seconds; None if unknown."""
    if not s:
        return None
    if isinstance(s, (int, float)):
        return int(s / 1000 if s > 1e12 else s)
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return int(dt.datetime.strptime(s.replace("Z", "+0000"), fmt).timestamp())
        except ValueError:
            pass
    return None


_HEX = re.compile(r"x?[0-9a-fA-F]+")


def is_solana_mint(c):
    """True only for a string that base58-decodes to exactly 32 bytes (a Solana public key). 9.11. (Jure): Telegram
    channels post EVM addresses; their tail "x47c…a396" matched the base58 pattern and reached the Autopilot as a
    token with a DexScreener link that opened nothing."""
    if not c or not (32 <= len(c) <= 44) or _HEX.fullmatch(c) or not any(ch.isdigit() for ch in c):
        return False
    try:
        import base58
    except ImportError:   # 9.11. (audit P57): without the package only the shape check (the old line was always False)
        return bool(_CA.fullmatch(c))
    try:
        return len(base58.b58decode(c)) == 32
    except Exception:  # noqa: BLE001  (invalid characters)
        return False


def cas_in(text):
    """Solana addresses in a post. An EVM address "0x<40 hex>" is not one: the base58 pattern used to pick up its
    tail "x<hex>" (the leading 0 is not base58) as a fake Solana token."""
    text = text or ""
    out = set()
    for m in _CA.finditer(text):
        c = m.group(0)
        if not is_solana_mint(c):
            continue
        if m.start() > 0 and text[m.start() - 1] == "0" and c[:1] in "xX":
            continue
        out.add(c)
    return sorted(out)


# "SCAM ALERT", "stay away, it'll rug": a warning about the token, not a call to buy it
_WARN = re.compile(r"scam alert|rug alert|honeypot alert|stay away|it.?ll rug|avoid this|do not buy|don.?t buy", re.I)


def kind_of(text):
    if _WARN.search(text or ""):
        return "warn"
    return "brag" if _BRAG.search(text or "") else "call"


def calls_from_tweet(t, target=None, symbol=None, source="x_buzz"):
    """List of call dicts for one scraped tweet. Retweets are skipped (the original author made the call)."""
    if not isinstance(t, dict) or t.get("noResults") or t.get("isRetweet") or t.get("retweeted_tweet"):
        return []
    a = t.get("author") or t.get("user") or {}
    handle = a.get("userName") or a.get("screen_name") or a.get("username")
    ts = tweet_ts(t.get("createdAt"))
    tid = str(t.get("id") or "")
    if not handle or not ts or not tid:
        return []
    text = t.get("fullText") or t.get("text") or ""
    found = cas_in(text)
    pairs = [(c, "ca") for c in found]
    if target and target not in found and not found and symbol:
        tickers = {x.upper() for x in _TICKER.findall(text)}
        if symbol.upper() in tickers:
            pairs.append((target, "ticker"))
    base = {"tweet_id": tid, "handle": handle, "ts": ts,
            "url": t.get("url") or f"https://x.com/{handle}/status/{tid}", "text": text[:600],
            "followers": _int(a.get("followers") or a.get("followersCount") or a.get("followers_count")),
            "likes": _int(t.get("likeCount")), "retweets": _int(t.get("retweetCount")), "views": _int(t.get("viewCount")),
            "kind": kind_of(text), "source": source, "symbol": symbol if target else None,
            "author": {"name": a.get("name"), "verified": bool(a.get("isBlueVerified") or a.get("isVerified"))}}
    return [dict(base, token=c, match=m, symbol=(symbol if c == target else None)) for c, m in pairs]


def _is_bot(con, handle):
    try:
        r = con.execute("SELECT bot FROM kols WHERE handle = ?", (handle,)).fetchone()
    except sqlite3.OperationalError:
        return False
    return bool(r and r[0])


AMBIG_SQL = """UPDATE calls SET match='ambiguous', kind=CASE WHEN kind IN ('call','brag') THEN 'nejasno' ELSE kind END
    WHERE match='ticker' AND tweet_id IN (SELECT tweet_id FROM calls WHERE match IN ('ticker','ambiguous') {only}
                                          GROUP BY tweet_id HAVING COUNT(DISTINCT token) > 1)"""


def mark_ambiguous(con, tweet_ids=None):
    """Audit 4.11. F05: one post linked BY TICKER ONLY to more than one mint (the "David 47x" post showed under three
    different ...pump addresses) is not three calls. Those links become match 'ambiguous', kind 'nejasno': kept
    and shown, but never counted as a call or a result of the KOL. An explicit address in the post is not touched.
    Returns rows changed."""
    if tweet_ids is not None:
        ids = list(tweet_ids)
        if not ids:
            return 0
        n = 0
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            n += con.execute(AMBIG_SQL.format(only=f"AND tweet_id IN ({','.join('?' * len(part))})"),
                             part).rowcount
        return n
    return con.execute(AMBIG_SQL.format(only="")).rowcount


def save(con, calls):
    """Insert new calls. Posts of accounts already flagged as automated (kol/bots.py) are stored as kind 'bot', so
    they never count as a KOL call, not even in the minutes before the next score run."""
    n = new_x = new_h = 0
    seen = set()
    for c in calls:
        if c.get("kind") in ("call", "brag", "warn") and _is_bot(con, c["handle"]):
            c = dict(c, kind="bot")
        h = str(c.get("handle") or "")
        x = not h.startswith(("tg:", "w:"))
        if x and h and h not in seen:   # 27.11.: a new X account for the X budget's daily line (usage/xbudzet)
            seen.add(h)
            new_h += con.execute("SELECT 1 FROM kols WHERE handle = ?", (h,)).fetchone() is None
        k = con.execute("""INSERT OR IGNORE INTO calls (tweet_id, token, handle, ts, url, text, followers, likes, retweets,
            views, kind, match, source, symbol) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (c["tweet_id"], c["token"], c["handle"], c["ts"], c["url"], c["text"], c["followers"],
                          c["likes"], c["retweets"], c["views"], c["kind"], c["match"], c["source"],
                          c["symbol"])).rowcount
        n += k
        new_x += k if x else 0
        au = c.get("author") or {}
        con.execute("""INSERT INTO kols (handle, name, followers, verified, first_seen, last_seen) VALUES (?,?,?,?,?,?)
            ON CONFLICT (handle) DO UPDATE SET
              name=COALESCE(excluded.name, name),
              followers=CASE WHEN excluded.last_seen >= last_seen OR followers IS NULL OR followers = 0
                             THEN COALESCE(NULLIF(excluded.followers, 0), followers) ELSE followers END,
              verified=MAX(COALESCE(verified, 0), excluded.verified),
              first_seen=MIN(first_seen, excluded.first_seen), last_seen=MAX(last_seen, excluded.last_seen)""",
                    (c["handle"], au.get("name"), c["followers"] or None, int(au.get("verified") or 0), c["ts"], c["ts"]))
    mark_ambiguous(con, {c["tweet_id"] for c in calls if c.get("match") == "ticker"})
    if new_x or new_h:
        try:   # 27.11. (vlasnik): calls captured and new influencers found, one line a day (usage/xbudzet)
            from usage import xbudzet
            xbudzet.note("pozivi", new_x)
            xbudzet.note("novi_influenceri", new_h)
        except Exception:  # noqa: BLE001
            pass
    try:   # 11.11. dual write into events.db (events/hooks.py): queued, never waits, never breaks the round
        from events import hooks as _ev
        _ev.calls_saved(con, calls)
    except Exception:  # noqa: BLE001
        pass
    return n


def _target(key):
    """(ca, symbol) a cached token search was for, or (None, None) for a timeline search."""
    try:
        inp = json.loads(key.split(":", 2)[2])
    except (IndexError, ValueError):
        return None, None
    terms = inp.get("searchTerms") or []
    ca = next((s for s in terms if _CA.fullmatch(s or "")), None)
    sym = next((s[1:] for s in terms if (s or "").startswith("$")), None)
    return ca, sym


def from_hype_cache(con, hype_db=None):
    """Copy calls out of every X search the bot cached in hype.db. The cache row is replaced on the next identical
    search, so this has to run often; seen_cache remembers (key, ts) already copied."""
    path = hype_db or HYPE_DB
    if not os.path.exists(path):
        return 0
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    n = 0
    try:
        where = " OR ".join("key LIKE ?" for _ in CACHE_PREFIXES)
        try:
            keys = src.execute(f"SELECT key, ts FROM apify_cache WHERE {where}",
                               [p + "%" for p in CACHE_PREFIXES]).fetchall()
        except sqlite3.OperationalError:
            keys = []
        seen = dict(con.execute("SELECT key, ts FROM seen_cache"))
        # only the searches not copied yet are read with their tweets (all of them at once held every raw
        # Apify answer in memory on each 20-minute round)
        for key, ts in keys:
            if seen.get(key) == ts:
                continue
            row = src.execute("SELECT ts, items FROM apify_cache WHERE key = ?", (key,)).fetchone()
            if row is None:
                continue
            ts, items = row
            if seen.get(key) == ts:
                continue
            ca, sym = _target(key)
            source = key.split(":", 1)[0]
            try:
                tweets = json.loads(items)
            except ValueError:
                tweets = []
            del items
            for t in tweets:
                n += save(con, calls_from_tweet(t, ca, sym, source))
            con.execute("INSERT OR REPLACE INTO seen_cache VALUES (?,?)", (key, ts))
    finally:
        src.close()
    return n


_STATUS = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/(\w{1,15})/status/(\d{6,})")
# the webhook text is every string of the payload joined: "<id> <url> <id> <createdAt ms> <lang> <post text> ..."
_HOOK_HEAD = re.compile(r"^\s*(?:\d{6,}\s+)?(?:https?://\S+/status/\d+\s+)(?:\d{6,}\s+){0,3}(?:[a-z]{2,3}\s+)?")
SNOWFLAKE_EPOCH = 1288834974657


def snowflake_ts(tid):
    """Post time (unix s) hidden in an X post id; None for ids from before 2010 or not numeric."""
    try:
        i = int(tid)
    except (TypeError, ValueError):
        return None
    return ((i >> 22) + SNOWFLAKE_EPOCH) // 1000 if i > 1 << 40 else None


def hook_post(handle, ts, text):
    """(tweet_id, handle, ts, url, text) of one webhook row. The payload carries the post's own link: from it come
    the real post id (so the same post found by a search is not stored twice), the exact time and the link that
    the table shows. Without one: the old synthetic id and the profile link."""
    text = text or ""
    links = _STATUS.findall(text)
    if not links:
        return f"hook-{handle}-{ts}", handle, ts, f"https://x.com/{handle}", text
    h, tid = next(((a, b) for a, b in links if a.lower() == (handle or "").lower()), links[0])
    return (tid, h, snowflake_ts(tid) or ts, f"https://x.com/{h}/status/{tid}",
            _HOOK_HEAD.sub("", text, count=1) if _HOOK_HEAD.match(text) else text)


def fix_hook_rows(con):
    """Rows saved from the webhook before hook_post: give them the real post id, link, time and text, and drop the
    ones that a search already stored under the real id (the same post twice, one copy without a link)."""
    n = 0
    for tid0, token, handle, ts, text in con.execute(
            "SELECT tweet_id, token, handle, ts, text FROM calls WHERE tweet_id LIKE 'hook-%'").fetchall():
        tid, h, t, url, clean = hook_post(handle, ts, text)
        if tid.startswith("hook-"):
            continue
        if con.execute("SELECT 1 FROM calls WHERE tweet_id = ? AND token = ?", (tid, token)).fetchone():
            con.execute("DELETE FROM calls WHERE tweet_id = ? AND token = ?", (tid0, token))
        else:
            con.execute("UPDATE calls SET tweet_id = ?, handle = ?, ts = ?, url = ?, text = ? WHERE tweet_id = ? "
                        "AND token = ?", (tid, h, t, url, clean[:600], tid0, token))
        n += 1
    return n


def from_webhook(con, hype_db=None):
    """kol_mentions rows written by the xquik monitor webhook (no followers in that payload)."""
    path = hype_db or HYPE_DB
    if not os.path.exists(path):
        return 0
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    try:
        rows = src.execute("SELECT ts, handle, ca, text FROM kol_mentions WHERE ca != '' AND handle != ''").fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        src.close()
    fix_hook_rows(con)
    n = 0
    for ts, handle, ca, text in rows:
        if ca not in cas_in(ca):  # EVM address tail ("x3ea...7777") from before the check: not a Solana token
            continue
        tid, h, t, url, clean = hook_post(handle, ts, text)
        n += save(con, [{"tweet_id": tid, "token": ca, "handle": h, "ts": t, "url": url,
                         "text": clean[:600], "followers": 0, "likes": 0, "retweets": 0, "views": 0,
                         "kind": kind_of(clean), "match": "ca", "source": "webhook", "symbol": None}])
    return n


# ---------------- paid searches (Apify, budgeted per source in hype/apify.json) ----------------

def _searched(con, target, kind, now):
    con.execute("INSERT INTO searches VALUES (?,?,?,1) ON CONFLICT (target) DO UPDATE SET last_ts=excluded.last_ts, "
                "n=n+1", (target, kind, now))


def followup_targets(con, cfg, now=None):
    """Tokens called 1-24 h ago that we have not searched for a while, tokens that already pumped first: who
    called a winner early is how new KOLs get found. Then tokens with many callers."""
    now = now or int(time.time())
    f = cfg["followup"]
    rows = con.execute("""
        SELECT c.token, MAX(c.symbol), COUNT(DISTINCT c.handle) AS n, MAX(COALESCE(k.score, 0)) AS best,
               MAX(COALESCE(c.max24, 0)) AS up
        FROM calls c LEFT JOIN kols k ON k.handle = c.handle
        WHERE c.kind = 'call' AND c.ts BETWEEN ? AND ?
        GROUP BY c.token ORDER BY (up >= 1.0) DESC, n DESC, best DESC""",
                       (now - f["max_age_h"] * 3600, now - f["after_h"] * 3600)).fetchall()
    last = dict(con.execute("SELECT target, last_ts FROM searches WHERE kind = 'followup'"))
    return [(t, s) for t, s, n, best, up in rows if now - (last.get(t) or 0) >= f["again_h"] * 3600]


def followup(con, cfg, run=None):
    """Search the CA (and $TICKER) of the top follow-up targets. Returns new calls."""
    from hype import apify
    run = run or apify.run
    f = cfg["followup"]
    n, now = 0, int(time.time())
    for token, sym in followup_targets(con, cfg)[:f["per_run"]]:
        terms = [token] + ([f"${sym}"] if sym and len(sym) >= 3 else [])
        items = run("kol_search", X_ACTOR, {"searchTerms": terms, "maxItems": f["max_items"], "sort": "Latest"})
        _searched(con, token, "followup", now)
        n += save(con, [c for t in items for c in calls_from_tweet(t, token, sym, "kol_search")])
    return n


def _lower(stats_json, score):
    """Lower end of the KOL's score range (kol/validate.py), or the score itself before the first range run."""
    try:
        s = json.loads(stats_json or "{}")
    except ValueError:
        s = {}
    lo = s.get("score_lo")
    return lo if lo is not None else (score or 0)


def _owner_handles():
    """X handles the owner chose himself (lowercase): the Autopilot's KOL and crew follows, his shillers list."""
    out = set()
    try:
        from league import copy as _copy
        from trade import settings as _settings
        out |= {h for h in _copy.followed_handles(_settings.LEAGUE_USER) if not h.startswith("tg:")}
    except Exception:  # noqa: BLE001 - no league.db yet: nobody is followed
        pass
    try:
        from kol import shillers
        out |= set(shillers.x_handles())
    except Exception:  # noqa: BLE001
        pass
    return {h.lower() for h in out}


def skip_dead(con, handles, last, now, dcfg, owner=None):
    """11.11. (Jure, preporuka 4: "izbaci račune bez ijednog poziva u 14 dana"): (handles to read, stats). An account
    without one call (kol.db calls, kind 'call') in the last dcfg.dani days is read at most every dcfg.svakih_h hours
    (so one that comes back to life is not lost), not every round; nothing is deleted. Never skipped: accounts first
    seen (kols.first_seen) less than dani days ago or not in kols yet, and the owner's own (owner, _owner_handles()).
    The round's budget then goes to the accounts that call: they are read more often for the same dollars."""
    days = float((dcfg or {}).get("dani") or 0)
    st = {"aktivni": 0, "novi": 0, "vlasnikovi": 0, "mrtvi_citani": 0, "mrtvi_preskoceni": 0}
    if days <= 0 or not handles:
        return list(handles), st
    since = now - days * 86400
    active = {h.lower() for (h,) in con.execute(
        "SELECT DISTINCT handle FROM calls WHERE kind = 'call' AND ts >= ?", (int(since),)) if h}
    first = {h.lower(): fs for h, fs in con.execute("SELECT handle, first_seen FROM kols") if h}
    owner = {h.lower() for h in (_owner_handles() if owner is None else owner)}
    every = float(dcfg.get("svakih_h", 6)) * 3600
    kept = []
    for h in handles:
        low = h.lower()
        if low in active:
            st["aktivni"] += 1
        elif low in owner:
            st["vlasnikovi"] += 1
        elif low not in first or (first[low] or 0) >= since:
            st["novi"] += 1
        elif now - (last.get(h) or 0) >= every:
            st["mrtvi_citani"] += 1
        else:
            st["mrtvi_preskoceni"] += 1
            continue
        kept.append(h)
    return kept, st


def timeline_handles(con, cfg, now=None, stats=None, dubina=False):
    """Accounts for the next timeline round: the live watchlist, then the core (best by the LOWER end of the score
    range, so a lucky newcomer does not push out a proven KOL), read every round; then the rest of the slots rotate
    through candidates not looked at in timeline.refresh_d days: who called a winner (2x in 24 h) early (not after
    it had already doubled) first, then who was first on a token. Every
    author we ever saw gets a turn, so new KOLs are scored on all their calls, not only where we first saw them.
    14.12. (val 2, x-dubina): with dubina=True (only timeline_twapi passes it) and a weekly decision in force
    (kol/dubina_x.u_dubini; None before its date, so nothing below changes), the core is the depth set instead of
    the best by score, and every other account is due once in timeline.tjedno_d days."""
    now = now or int(time.time())
    t = cfg["timeline"]
    deep = None
    if dubina:
        try:
            from kol import dubina_x
            deep = dubina_x.u_dubini(con, cfg, now)
        except Exception:  # noqa: BLE001 - no list: today's behaviour
            deep = None
    last = {k[3:]: v for k, v in con.execute("SELECT target, last_ts FROM searches WHERE target LIKE 'tl:%'")}
    watch = [r[0] for r in con.execute("SELECT handle FROM watch ORDER BY score DESC")]
    rows = con.execute("""
        SELECT k.handle, k.score, k.stats, COALESCE(k.bot, 0) FROM kols k JOIN calls c ON c.handle = k.handle AND c.kind = 'call'
        WHERE k.handle NOT LIKE 'tg:%' AND k.handle NOT LIKE 'w:%'
        GROUP BY k.handle HAVING COUNT(DISTINCT c.token) >= ? OR MAX(COALESCE(k.followers, 0)) >= ?
        ORDER BY SUM(COALESCE(c.max24, 0) >= 1.0 AND COALESCE(c.pre2h, 0) < 1.0) DESC,
                 SUM(COALESCE(c.first_overall, 0)) DESC, COALESCE(k.score, 0) DESC, COUNT(DISTINCT c.token) DESC,
                 COALESCE(k.followers, 0) DESC""", (t["min_calls"], t["min_followers"])).fetchall()
    rows = [r for r in rows if not r[3]]  # scanner / promo bots are not worth a slot
    total, core_n = t["kols"], t.get("core", 0)
    # many of their calls end as rugs (kol/discover.py rugger): no core slot, read only every rug_refresh_d days
    from kol import discover
    rug = discover.ruggers(con)
    scored = sorted((r for r in rows if r[1] is not None and r[0] not in watch and r[0] not in rug),
                    key=lambda r: -_lower(r[2], r[1]))
    core = [r[0] for r in scored[:max(0, core_n - len(watch))]]
    bots = {r[0] for r in con.execute("SELECT handle FROM kols WHERE COALESCE(bot, 0) = 1")}
    taken = set(watch) | set(core)
    if deep is not None:   # 14.12. (val 2, x-dubina): the depth set is the core (compared in lowercase), no score core
        try:
            watch_l, bots_l = {w.lower() for w in watch if w}, {h.lower() for h in bots if h}
            deep_core = [h for h in deep if h and h.lower() not in watch_l and h.lower() not in bots_l]
            taken_l = watch_l | {h.lower() for h in deep_core}
            deep_taken = set(watch) | set(deep_core) | {r[0] for r in rows if r[0].lower() in taken_l}
            core, taken = deep_core, deep_taken
        except Exception:  # noqa: BLE001 - a row this branch cannot read: today's list, not an empty round
            deep = None
    # 9.11. (Jure: API calls only where a winner can be): an account with fewer than min_measured measured calls
    # after its first read is read every low_refresh_d days, not every round; half the 300 accounts a round had
    # under 5 measured calls and the round spent 20-30 min on them
    def refresh_d(r):
        if deep is not None:   # outside depth everybody is checked weekly, ruggers included
            return t.get("tjedno_d", 7)
        if r[0] in rug:
            return t.get("rug_refresh_d", 3)
        try:
            measured = json.loads(r[2] or "{}").get("measured", 0)
        except (ValueError, TypeError):
            measured = 0
        if r[0] in last and measured < t.get("min_measured", 10):
            return t.get("low_refresh_d", 7)
        return t["refresh_d"]
    due = [r[0] for r in rows if r[0] not in taken and now - (last.get(r[0]) or 0) >= refresh_d(r) * 86400]
    # accounts the proven KOLs follow (kol/discover.py graph), read once each: if they call tokens, their calls
    # make them regular candidates; if not, they are not asked again
    cand = [h for h in discover.graph_candidates(con, cfg) if h not in taken and h not in last]
    # well-known influencers from public lists (kol/stars_list.json): a fixed share of every round, least recently
    # read first, so a few hundred of them are sampled all day without pushing out the proven core
    graph = cand[:t.get("graph_slots", 40)]
    # stars never take more than half of what is left after the core and graph candidates, so the rotation of
    # everyone else ("due") keeps its turn even with a few hundred listed stars
    room = max(0, total - len(watch) - len(core) - len(graph))
    # paid shillers from Nicholas's list (kol/shillers.json) share the same slots: read, measured, never promoted
    from kol import shillers
    pool = list(dict.fromkeys(discover.list_stars() + shillers.x_handles()))
    if deep is not None:   # listed stars too: only those not read in tjedno_d days, and never a depth account twice
        wk = t.get("tjedno_d", 7) * 86400
        pool = [h for h in pool if h and h.lower() not in taken_l and now - (last.get(h) or 0) >= wk]
    stars = sorted((h for h in pool if h not in taken and h not in bots and h not in cand),
                   key=lambda h: last.get(h) or 0)[:min(t.get("stars_slots", 20), room // 2)]
    rest = [h for h in due if h not in stars][:max(0, room - len(stars))]
    k = (len(rest) + 1) // 2  # stars mid-rotation, not last: a round cut short by the budget still reaches some
    out = (watch + core + graph + rest[:k] + stars + rest[k:])[:total]
    if t.get("mrtvi"):   # 11.11.: accounts without a call in 14 days: every 6 h, not every round (skip_dead)
        out, st = skip_dead(con, out, last, now, t["mrtvi"])
        if stats is not None:
            stats.update(st)
    if deep is not None and stats is not None:
        stats["dubina_set"] = frozenset(taken_l)
        stats["tjedno"] = sum(1 for h in out if h and h.lower() not in taken_l)
    return out


def timeline(con, cfg, run=None, now=None):
    """Latest tweets of the best KOLs (every timeline.every_h hours): their new calls on any token, also tokens our
    scanner has not seen yet. Handles go in queries of timeline.per_query ("from:a OR from:b ..."), all queries of
    a round in one actor run (the actor takes up to 5); each query only asks for posts since the last round."""
    from hype import apify
    from kol import twapi, xizvor
    if run is None and xizvor.ukljuceno():
        return timeline_x(con, cfg, now=now)
    if twapi.key() and run is None:
        return timeline_twapi(con, cfg, now=now)
    run = run or apify.run
    now = now or int(time.time())
    t = cfg["timeline"]
    last = con.execute("SELECT last_ts FROM searches WHERE target = 'timeline'").fetchone()
    if last and now - last[0] < t["every_h"] * 3600:
        return 0
    handles = timeline_handles(con, cfg, now)
    if not handles:
        return 0
    per = t.get("per_query", len(handles))
    since = time.strftime("%Y-%m-%d", time.gmtime(min(last[0] if last else now - 86400, now - 3600) - 86400))
    queries = [" OR ".join(f"from:{h}" for h in handles[i:i + per]) + f" since:{since}"
               for i in range(0, len(handles), per)]
    n = 0
    for i in range(0, len(queries), 5):
        items = run("kol_timeline", X_ACTOR, {"searchTerms": queries[i:i + 5], "maxItems": t["max_items"],
                                              "sort": "Latest"})
        n += save(con, [c for it in items for c in calls_from_tweet(it, source="kol_timeline")])
    _searched(con, "timeline", "timeline", now)
    for h in handles:
        _searched(con, f"tl:{h}", "timeline_kol", now)
    return n


def timeline_x(con, cfg, now=None, log=print):
    """25.12.: the same accounts through kol/xizvor (shipped off): the first `influencera` of the list that is read in
    depth, each once in influenceri_svakih_min, only since its own last good read. An account is marked as read only
    after a good answer; what the budget or a failure left over goes first in the next loop."""
    from kol import xizvor
    now = int(now or time.time())
    if not xizvor.spremno("influenceri"):
        return 0
    if xizvor.stoji("influenceri"):
        log(f"kol influenceri: {xizvor.tekst()}; nijedan račun nije pročitan", flush=True)
        return 0
    x = xizvor.config()
    every = float(x["influenceri_svakih_min"]) * 60 - 600   # the loop comes every 20 min: never a whole loop late
    zadnji = xizvor._kv(con, "x_krug") or {}
    if not zadnji.get("ostalo") and now - float(zadnji.get("ts") or 0) < every:
        return 0
    st = {}
    popis = timeline_handles(con, dict(cfg, timeline=dict(cfg["timeline"], **(cfg.get("timeline_twapi") or {}))), now,
                             stats=st, dubina=True)
    if st.get("dubina_set") is not None:
        popis = [h for h in popis if h.lower() in st["dubina_set"]]
    popis = popis[:int(x["influencera"])]
    read = {k[3:]: v for k, v in con.execute("SELECT target, last_ts FROM searches WHERE target LIKE 'tl:%'")}
    due = [(h, xizvor.od_kad(con, read.get(h), now)) for h in popis if now - (read.get(h) or 0) >= every]

    def spremi(objave):
        return save(con, [c for t in objave for c in calls_from_tweet(t, source="kol_timeline")])

    def oznaci(racuni, _objave):
        for h in racuni:
            _searched(con, f"tl:{h}", "timeline_kol", now)
    r = xizvor.citaj(con, due, "influenceri", spremi, oznaci, "-filter:retweets", now, log=log)
    xizvor._kv(con, "x_krug", {"ts": now, "ostalo": r["ostalo"]})
    con.commit()
    log(f"kol influenceri: pročitano {r['racuna']}/{len(due)} računa na redu (popis {len(popis)}), {r['novih']} novih "
        f"poziva, {r['usd']:.3f} $" + (f"; {r['stao']}" if r["stao"] else ""), flush=True)
    return r["novih"]


def paced_budget(cfg, now):
    """twitterapi.io spend the timelines may have reached by `now` (UTC day): the daily cap minus what is kept for
    winner search, profile checks and the follow graph (timeline_twapi.reserve_usd), spread evenly over the day plus
    a small head start (burst_usd). Without pacing the cap was gone by 06:00 UTC and nothing was read for 18 hours."""
    t = cfg.get("timeline_twapi") or {}
    day = t.get("daily_usd", 0.7) - t.get("reserve_usd", 0.15)
    frac = (int(now) % 86400) / 86400
    return min(day, day * frac + t.get("burst_usd", 0.03))


def _tl_ledger(now):
    """21.12. (val 2, fix C-2): what the timeline job (job names timeline + tjedno) has booked today in the X budget
    ledger (usage/xbudzet, committed on its own connection after every request), 0.0 when there is no ledger or it
    cannot be read. The kv counter twtl:<day> lives in the round's open transaction: a round killed before its commit
    forgets it, the ledger does not. Never raises, never creates a file."""
    try:
        from usage import xbudzet
        p = xbudzet.path()
        if not p or not os.path.isfile(p):
            return 0.0
        lc = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            r = lc.execute("SELECT COALESCE(SUM(usd), 0) FROM xb_spend WHERE day = ? AND job IN ('timeline', 'tjedno')",
                           (time.strftime("%Y-%m-%d", time.gmtime(now)),)).fetchone()
        finally:
            lc.close()
        return max(0.0, float(r[0] or 0))
    except Exception:  # noqa: BLE001
        return 0.0


def timeline_twapi(con, cfg, get=None, now=None):
    """Same as timeline(), through twitterapi.io (kol/twapi.py): more accounts, more often (timeline_twapi in
    config overrides timeline: every_min, kols, core, per_query, daily_usd). Each query only asks for posts since the
    previous round (5 min overlap); a failed query is skipped, the round still counts."""
    from kol import twapi
    now = now or int(time.time())
    t = dict(cfg["timeline"], **(cfg.get("timeline_twapi") or {}))
    last = con.execute("SELECT last_ts FROM searches WHERE target = 'timeline_tw'").fetchone()
    if last and now - last[0] < t.get("every_min", 30) * 60:
        return 0
    dead = {}
    # 14.12. (val 2, x-dubina): dubina=True; the depth list applies only from its date (kol/dubina_x.u_dubini)
    if twapi.stoji():   # 25.12.: the source is off for everybody: no list, no round, nothing is marked as read
        print(f"kol influenceri: {twapi.xprekid.tekst()}; nijedan račun nije pročitan", flush=True)
        return 0
    handles = timeline_handles(con, dict(cfg, timeline=t), now, stats=dead, dubina=True)
    if not handles:
        return 0
    deep_set = dead.get("dubina_set")   # None = the depth list is not in force: everything below is as before
    if dead:   # 11.11. (Jure, preporuka 4): who is read this round and who waits (skip_dead)
        print(f"kol twitterapi: popis {len(handles)} računa: aktivnih {dead.get('aktivni', 0)}, novih "
              f"{dead.get('novi', 0)}, vlasnikovih {dead.get('vlasnikovi', 0)}, bez poziva "
              f"{(t.get('mrtvi') or {}).get('dani', 14)} d: "
              f"{dead.get('mrtvi_citani', 0)} na redu (svakih {(t.get('mrtvi') or {}).get('svakih_h', 6)} h), "
              f"{dead.get('mrtvi_preskoceni', 0)} preskočeno"
              + (f", u dubini {len(handles) - dead.get('tjedno', 0)}, tjedna provjera {dead.get('tjedno', 0)}"
                 if deep_set is not None else ""), flush=True)
    # accounts a budget-cut round did not reach go first next round, each from its own last read (not just since
    # the last round), so nobody is skipped for good and no posts fall in the gap
    try:
        pending = json.loads((con.execute("SELECT value FROM kv WHERE key = 'tw_pending'").fetchone() or ["[]"])[0])
    except ValueError:
        pending = []
    pset = set(handles)
    first = [h for h in pending if h in pset]
    handles = first + [h for h in handles if h not in set(first)]
    if deep_set is not None:   # 14.12. (val 2, x-dubina): with the ceiling binding, depth accounts are never behind the
        # weekly backlog: pending depth, the other depth, pending weekly, the rest (a stable sort)
        handles = sorted(handles, key=lambda h: not (h and h.lower() in deep_set))
    read = {k[3:]: v for k, v in con.execute("SELECT target, last_ts FROM searches WHERE target LIKE 'tl:%'")}
    round_since = last[0] if last else now - 6 * 3600
    per, n = t.get("per_query", 10), 0
    budget = paced_budget(cfg, now)
    try:
        from kol import dubina_x
        capped = deep_set is not None or dubina_x.na_snazi(cfg, now)
    except Exception:  # noqa: BLE001
        capped = deep_set is not None
    if capped:   # 14.12. (val 2, x-dubina): from the list's date, switch on, the job (timeline + weekly check) is held
        # at the measured mean of 7.-13.12., also in a round that could not read the list and runs with today's
        # list; raising the key is a spending decision of the owner
        day_cap = float(t.get("dubina_dan_usd", 0.75))
        frac = (int(now) % 86400) / 86400
        budget = min(budget, day_cap, day_cap * frac + t.get("burst_usd", 0.03))
    cap = t.get("max_query_chars", 300)  # longer queries come back 400 Bad Request
    chunks, cur = [], []
    for h in handles:
        if cur and (len(cur) >= per or len(" OR ".join(f"from:{x}" for x in cur + [h])) > cap):
            chunks.append(cur)
            cur = []
        cur.append(h)
    if cur:
        chunks.append(cur)
    # the timelines keep their own counter (kv twtl:<day>): discovery (kol/discover.py) has its own cap, and spend
    # from before pacing existed (2.11. morning) must not block the timelines for the rest of the day
    tl_key = f"twtl:{time.strftime('%Y-%m-%d', time.gmtime(now))}"
    row = con.execute("SELECT value FROM kv WHERE key = ?", (tl_key,)).fetchone()
    tl_spent = float(row[0]) if row else 0.0
    if capped:   # 21.12. (val 2, fix C-2): the ceiling also counts what rounds killed before their commit spent
        tl_spent = max(tl_spent, _tl_ledger(now))
    done, stao = [], False
    for chunk in chunks:
        if tl_spent >= budget:
            print(f"kol twitterapi: do sada dopušteno ${budget:.2f} danas potrošeno, ostatak u sljedećem krugu",
                  flush=True)
            break
        if not twapi._room("otkrivanje", twapi.MAX_PAGE, now):   # 27.11.: the X budget (usage/xbudzet)
            print("kol twitterapi: X budžet (otkrivanje) za danas potrošen, ostatak u sljedećem krugu", flush=True)
            break
        since = max(now - 6 * 3600, min(read.get(h) or round_since for h in chunk)) - 300
        before = twapi.spent(con, now)
        # a query made only of accounts outside depth is the weekly check: its own job name in the X budget line
        job = "timeline" if deep_set is None or any(h.lower() in deep_set for h in chunk) else "tjedno"
        try:
            items = twapi.search(con, " OR ".join(f"from:{h}" for h in chunk), since, before + budget - tl_spent,
                                 get=get, now=now, cat="otkrivanje", job=job)
        except twapi.Stoji as e:   # the next accounts would get the same answer: they stay for the next round
            print(f"kol influenceri: {e}", flush=True)
            stao = True
            break
        except Exception as e:  # noqa: BLE001 - one bad query must not stop the round
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:200]
            except Exception:  # noqa: BLE001
                pass
            print(f"kol twitterapi: upit nije uspio ({type(e).__name__}: {e}) {body}", flush=True)
            continue
        finally:
            used = twapi.spent(con, now) - before
            tl_spent += used
            con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = CAST(value AS REAL) + ?",
                        (tl_key, str(used), used))
        n += save(con, [c for it in items for c in calls_from_tweet(it, source="kol_timeline")])
        done += chunk
    if done or not stao:   # a round the switched-off source stopped before its first account did not happen
        _searched(con, "timeline_tw", "timeline", now)
    for h in done:
        _searched(con, f"tl:{h}", "timeline_kol", now)
    dset = set(done)
    left = [h for h in handles if h not in dset]
    con.execute("INSERT INTO kv VALUES ('tw_pending', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (json.dumps(left),))
    every = t.get("every_min", 30)   # 11.11.: how often an account of the list is read at this round's coverage
    often = f", račun s popisa ~svakih {every * len(handles) / len(done):.0f} min" if done else ""
    print(f"kol twitterapi: krug pročitao {len(done)}/{len(handles)} računa ({len(left)} prvi sljedeći put), "
          f"{n} novih poziva{often}", flush=True)
    con.commit()
    return n


STARS_DEFAULT = ["MustStopMurad", "blknoiz06", "frankdegods", "notthreadguy", "Cented7", "orangie", "gainzy222",
                 "CryptoKaleo", "theunipcs", "Pentosh1", "AltcoinGordon", "MoonOverlord"]


def stars_cfg(cfg):
    s = dict({"every_h": 3, "max_items": 30, "handles": STARS_DEFAULT, "min_followers": 100_000}, **(cfg.get("stars") or {}))
    return s


def _ticker_map():
    """$TICKER -> mint for the top Solana meme coins (public.db): stars name big coins by ticker, rarely by address.
    Only tickers that belong to exactly one coin, so $PEPE-style collisions don't create false calls."""
    try:
        from ui import coins
        rows = coins.top()
    except Exception:  # noqa: BLE001
        return {}
    seen = {}
    for r in rows:
        k = (r.get("symbol") or "").upper().lstrip("$")
        if len(k) >= 3:
            seen.setdefault(k, set()).add(r["mint"])
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def _stars_state(con):
    """kv "stars_od": {"od": the last read that brought posts, "prazno": when the "since" query came back empty,
    "ne": the source does not understand "since"}."""
    r = con.execute("SELECT value FROM kv WHERE key = 'stars_od'").fetchone()
    try:
        d = json.loads(r[0]) if r else {}
    except (ValueError, TypeError):
        d = {}
    return d if isinstance(d, dict) else {}


def _stars_query(handles, st):
    """(query, asked with "since"?). The tool understands since:<date>_<time>_UTC and not since_time (measured 25.12.: it
    answers an unknown form with 0 rows and "SUCCEEDED"), so an empty answer is never believed by itself: the next round
    asks as before 25.12. and compares (_stars_note)."""
    from kol.xizvor import vrijeme
    who = " OR ".join(f"from:{h}" for h in handles)
    if st.get("od") and not st.get("prazno") and not st.get("ne"):
        return f"({who}) {vrijeme('apidojo', st['od'] - 300)}", True
    return who, False


def _stars_note(con, st, since, items, now):
    ts = [t for t in (tweet_ts(it.get("createdAt")) for it in items if isinstance(it, dict)) if t]
    if since and not ts:
        st["prazno"] = int(now)
    elif ts:
        if not since and st.get("prazno") and st.get("od"):
            # posts the "since" query should have returned: it does not work there, never ask it again
            if any(st["od"] < t < st["prazno"] - 600 for t in ts):
                st["ne"] = 1
        st["od"] = int(now)
        st.pop("prazno", None)
    con.execute("INSERT OR REPLACE INTO kv VALUES ('stars_od', ?)", (json.dumps(st),))
    con.commit()


def stars(con, cfg, run=None, now=None):
    """'Stars': the famous crypto influencers (Murad, Ansem...) who are followed by the masses and rarely post an
    address. One query every stars.every_h hours (~$0.40 per 1000 tweets: 30 tweets x 8 runs a day = ~$3 a month at
    most); calls by address and by $TICKER of a top-100 meme coin.
    25.12.: only the posts since the last good read are asked for (_stars_query), so the same post is not paid for
    every 3 h; never more runs or more posts per run than before."""
    from hype import apify
    run = run or apify.run
    now = now or int(time.time())
    s = stars_cfg(cfg)
    if not s["handles"]:
        return 0
    last = con.execute("SELECT last_ts FROM searches WHERE target = 'stars'").fetchone()
    if last and now - last[0] < s["every_h"] * 3600:
        return 0
    st = _stars_state(con)
    query, since = _stars_query(s["handles"], st)
    items = run("kol_stars", X_ACTOR, {"searchTerms": [query], "maxItems": s["max_items"], "sort": "Latest"})
    _searched(con, "stars", "stars", now)
    _stars_note(con, st, since, items, now)
    tick = _ticker_map()
    calls = []
    for it in items:
        got = calls_from_tweet(it, source="kol_stars")
        if not got and tick and isinstance(it, dict) and not it.get("isRetweet"):
            text = it.get("fullText") or it.get("text") or ""
            hits = {x.upper() for x in _TICKER.findall(text)} & set(tick)
            if len(hits) == 1:   # one coin named: a call; a list of five tickers is commentary
                sym = hits.pop()
                got = calls_from_tweet(it, tick[sym], sym, "kol_stars")   # matches by ticker when no address
        calls += got
    return save(con, calls)


# ---------------- KOL wallets on chain (hype.db chain_trades) ----------------

# 19.11. (vlasnik: "Makni Telegram KOL-ove iz izračuna"): from_telegram (tg.db posts -> kol.db calls 'tg:<channel>')
# is gone; the stored Telegram calls stay and every calculation leaves them out (kol/tgout.py).


def wallet_handles(con):
    """wallet -> author handle: the KOL's X handle as we know it in kols (case-insensitive), else 'w:<name>'."""
    known = {h.lower(): h for h, in con.execute("SELECT handle FROM kols WHERE handle NOT LIKE 'tg:%'")}
    out = {}
    for wallet, name, tw in con.execute("SELECT wallet, name, twitter FROM kol_ids"):
        if tw:
            out[wallet] = known.get(tw.lower(), tw)
        else:
            out[wallet] = "w:" + (name or wallet[:6])
    return out


def from_chain(con, hype_db=None):
    """Swaps of tracked KOL wallets (Helius webhook -> hype.db chain_trades) as calls of kind 'buy' / 'sell'.
    They do not count in the KOL's call score; kol/converge.py uses them (a KOL usually buys before posting)."""
    path = hype_db or HYPE_DB
    if not os.path.exists(path):
        return 0
    src = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    last = (con.execute("SELECT ts FROM seen_cache WHERE key='chain:trades'").fetchone() or (0,))[0]
    try:
        rows = src.execute("SELECT sig, wallet, mint, side, ts, sol FROM chain_trades WHERE ts >= ? ORDER BY ts",
                           (last,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        src.close()
    who = {w: h for w, h in wallet_handles(con).items() if not h.startswith("w:")}
    n, top = 0, last
    for sig, wallet, mint, side, ts, sol in rows:
        top = max(top, ts)
        h = who.get(wallet)
        if not h:   # 8.11.: a wallet without a known X account is not a KOL call; its swaps stay in chain_trades
            continue   # (572,899 'w:' pseudo-calls ate the GeckoTerminal measuring budget of real calls)
        n += con.execute("""INSERT OR IGNORE INTO calls (tweet_id, token, handle, ts, url, text, followers, likes,
            retweets, views, kind, match, source, symbol) VALUES (?,?,?,?,?,?,0,0,0,0,?,?,?,NULL)""",
                         (f"sig:{sig}", mint, h, ts, f"https://solscan.io/tx/{sig}", f"{side} {sol or 0:.2f} SOL",
                          side, "wallet", "chain")).rowcount
    con.execute("INSERT OR REPLACE INTO seen_cache VALUES ('chain:trades', ?)", (top,))
    return n
