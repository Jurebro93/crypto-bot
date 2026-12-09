"""A complete on-chain list of pump.fun migrations (lane LT2-E): sample days and migrations per day.

Why: before 1 Dec 2026 the tracker found older graduations days or weeks late, when many dead ones were already gone
from CoinGecko's list. This module reads Solana itself, through the free public node, never a paid or money node:

  phase 1  re-check the anchor (an account every pump.fun -> PumpSwap migration touches) on three pools of ours
  phase 2  the anchor's signatures, newest to oldest back to SIGS_FROM: successful transactions per UTC day
           (capture_days 'sigs'), and a short forward read of new signatures every half hour; every new anchor
           transaction is read once, so each full day from the start on also gets its measured 'migr' count
  phase 3  every anchor transaction of each sample day: is it a migration, which pool (chain_migr, 'migr'), and are
           the pump.fun pools we found that day on the list ('ours_missing', 'ours_other')
  phase 4  estimated migrations for every day with a signature count ('onchain'), and a warning when the share of
           migrations among the anchor's transactions jumps between sample days
  phase 5  CoinGecko, job "cohort": names, the 170 h hourly path and the minute read for the pools we never found
  phase 6  a sample day that passed every check is copied into chain_cohort (the list other code may trust)

Everything is resumable from kv keys "cohort:*", every write is INSERT OR IGNORE / INSERT OR REPLACE, no row of
another table is rewritten, and no exception leaves step(). The collector calls ensure(), step() and done().

  python3 -m longtail.kohorta --status      read-only, no calls
"""
import base64
import calendar
import http.client
import inspect
import json
import os
import sqlite3
import sys
import time
import urllib.error
from datetime import datetime, timezone

from longtail import collect
from longtail import gecko as G
from longtail import pumpcurve as PC
from longtail import solana
from longtail import store
from longtail.check import PUMPSWAP_PROGRAM, RPC_ENV

# The pump.fun migration account: a plain system account that every pump.fun -> PumpSwap migration lists (as a key of
# the transaction, not as its signer: the signers are different senders). Found and checked in the sandbox on
# 8 Dec 2026 with 19 public node requests (7 of them got no answer, see below) and 6 keyless GeckoTerminal requests:
#   * three pump.fun pools taken from GeckoTerminal's PumpSwap pool pages, created 8 Dec 2026 16:37-17:11 UTC:
#     BVBHBmbzntHDGk1cZPBUYoKj6M7ea94MQwixzqJHVtBa, CVRvmpvfB7FzE9RNtVrKb1XJzmEXew6NVaxKHyJh16RW,
#     86rSaF9uYKsj8SUxfcEYfpMWWneyE78noae3ppngEov2. Each one's creation transaction is in this account's signature
#     list at the pool's creation second, runs both programs (MigrateV2 + CreatePool), has this account as key 1 and a
#     different signer each time; the three pool accounts are owned by PumpSwap with base mint = the token, quote = WSOL
#   * two PumpSwap pools of the same hours whose mint is not a pump.fun mint have no transaction in the list
#   * 200 signatures spanned 3.3 hours (about 1,450 a day, 5 % failed); roughly every second or third one is a
#     migration, the rest are repeat calls for a token that had already migrated (no balance change)
# Measured limits of the public node on that evening: signature pages reaching further back than about 3.5 hours got
# no answer within 45-100 seconds (7 of 7 tries, any page size), pages inside that window answered in 1-2 seconds;
# migration transactions are version 1, so the transaction read must allow version 1.
ANCHOR = "39azUYFWPz3VHgKCf3VChUwbpURdCHRxjWVowf5jUJjg"

SAMPLE_DAYS = ("2026-08-05", "2026-08-13", "2026-08-25", "2026-09-02", "2026-09-07", "2026-09-12",
               "2026-10-02", "2026-10-07", "2026-10-12", "2026-11-01", "2026-11-06", "2026-11-10")
SIGS_FROM = "2025-09-01"
# Pools we never found enter `pools` only from the moment the pages that tell them apart are live (9 Dec 2026
# 06:00 CET). kv cohort:pools_go set at the deploy opens it earlier; cohort:pools_go = 0 holds it when the pages
# are late (then set it to 1 at their deploy).
POOLS_FROM_TS = int(datetime(2026, 12, 9, 5, 0, tzinfo=timezone.utc).timestamp())
RPC_PER_STEP = 60          # public node requests per step, so the collector's loop stays responsive
STEP_SECONDS = 30          # and no step keeps asking the node for longer than this (large pages can be slow)
RPC_SIGS_MAX = 2_000       # signature pages of the backfill in total, counted in full pages (SIGS_PAGE signatures)
EMPTY_MAX = 0.05           # share of a day's unfound pools that may have no CoinGecko candles
JOB = "cohort"

SIGS_PAGE = 1000           # signatures per backfill page; halved down to SIGS_PAGE_MIN when a page gets no answer
SIGS_PAGE_MIN = 100
SIGS_FAILS_MAX = 6         # unanswered pages in a row at the smallest size before the backfill stops with a reason
TAIL_PAGE = 100            # the forward read and the anchor check stay inside the node's fast window
TAIL_EVERY = 1800
TAIL_PAGES_MAX = 30
TAIL_FAILS_MAX = 3
LIVE_PER_STEP = 20         # new anchor transactions of the forward read that one step reads
LIVE_Q_MAX = 1_500         # and how many may wait to be read; beyond it their day gets no migration count
# 8 Dec 2026 measured about 1,450 anchor transactions a day (the plan assumed a few hundred), so the ceiling per
# sample day is 4,000; a day above it is marked and left out.
DAY_TX_MAX = 4_000
SUBSET_MAX = 20            # creation transactions read per day for pools of ours that are not on the chain list
EDGE_S = 300               # block time and CoinGecko's creation time may fall on different days this close to midnight
TX_TRIES = 3
EMPTY_TRIES = 3            # empty signature pages in a row before the list is taken to end there
ANCHOR_WINDOW_S = 5400     # the anchor check uses pools created in the last 90 minutes
ANCHOR_TRIES = 3
ANCHOR_EVERY = 600
WAIT_MIN, WAIT_MAX = 300, 6 * 3600   # pause of the history reads after a request without an answer (doubles)
# The forward read has its own, shorter pause: the public node keeps only a few hours of an account's signature list
# within reach, so a forward read that rests longer than that loses its place and the day it was counting.
RECENT_WAIT_MAX = 3600
QUIET_FAILS = 5            # node pauses in a row (over an hour without an answer) after which done() stops waiting
BUSY_MIN = 500             # a page is judged busy only when it holds at least this many signatures
CG_WAIT = 600              # pause of the CoinGecko reads after the service did not answer
ERR_APART = 3600           # a read without an answer counts against its pool once an hour: three tries span two hours
KEY_CODES = (401, 402, 403, 429)   # refusals of the key, not of a pool: read like a service that does not answer
TX_OPTS = {"encoding": "json", "maxSupportedTransactionVersion": 1}

TABLES = """
CREATE TABLE IF NOT EXISTS chain_migr (pool TEXT PRIMARY KEY, token TEXT, day TEXT, sig TEXT, created_ts INTEGER,
  ours INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS chain_cohort (pool TEXT PRIMARY KEY, token TEXT, day TEXT, sig TEXT, created_ts INTEGER,
  ours INTEGER, read_ts INTEGER);
CREATE TABLE IF NOT EXISTS capture_days (day TEXT, src TEXT, n INTEGER, read_ts INTEGER, PRIMARY KEY (day, src));
"""


def ensure(con):
    """The three tables of this module (nothing else is created or changed)."""
    con.executescript(TABLES)


def rpc():
    """The free public node, or the tracker's own check node when that variable is set. Never the money node."""
    url = (os.environ.get(RPC_ENV) or "").strip() or solana.DEFAULT_RPC
    return solana.Rpc(url=url, min_gap=0.3)


def _deep():
    from longtail import deep
    return deep


# ---------- kv -------------------------------------------------------------------------------------------------------
def _kv(con, key, default=None):
    r = con.execute("SELECT value FROM kv WHERE key=?", ("cohort:" + key,)).fetchone()
    return r[0] if r and r[0] not in (None, "") else default


def _set(con, key, value):
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", ("cohort:" + key, str(value)))


def _kvj(con, key, default=None):
    try:
        return json.loads(_kv(con, key) or "null") or default
    except ValueError:
        return default


def _kv_all(con, prefix):
    n = len("cohort:" + prefix)
    return {r[0][n:]: r[1] for r in con.execute("SELECT key, value FROM kv WHERE key LIKE ?",
                                                ("cohort:" + prefix + "%",))}


def _int(v, default=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _bounds(day):
    lo = calendar.timegm(time.strptime(day, "%Y-%m-%d"))
    return lo, lo + 86400


def _put_count(con, day, src, n, now):
    con.execute("INSERT OR REPLACE INTO capture_days VALUES (?,?,?,?)", (day, src, int(n), int(now)))


def _count(con, day, src):
    r = con.execute("SELECT n FROM capture_days WHERE day=? AND src=?", (day, src)).fetchone()
    return r[0] if r else None


def _bad(con, log, day, reason):
    if not _kv(con, "day_bad:" + day):
        _set(con, "day_bad:" + day, reason)
        log(f"cohort: sample day {day} left out: {reason}")


# ---------- the node --------------------------------------------------------------------------------------------------
class _Stop(Exception):
    """This step's node work ends here: its share is used up, or a request got no answer."""


_clock = time.monotonic


class _Node:
    def __init__(self, r, share):
        self.r, self.left, self.failed, self.answered, self.err = r, share, False, 0, ""
        self.until = _clock() + STEP_SECONDS

    def room(self, n=1):
        return self.left >= n and _clock() <= self.until

    def call(self, method, params, force=False):
        if not force and not self.room():
            raise _Stop("share")
        c0 = getattr(self.r, "calls", 0)
        try:
            res = self.r.call(method, params)
        except Exception as e:  # noqa: BLE001  the client lets some connection errors through: read as no answer
            res, self.err = None, type(e).__name__
        self.left -= max(1, getattr(self.r, "calls", 0) - c0)   # retries inside the client count too
        if res is not None:
            self.answered += 1
        return res

    def must(self, method, params, force=False):
        res = self.call(method, params, force)
        if res is None:
            self.failed = True
            raise _Stop("no answer: " + method)
        return res


def _keys(tx):
    """Every account of a transaction: the static keys plus the ones loaded from lookup tables."""
    if not isinstance(tx, dict):
        return []
    msg = (tx.get("transaction") or {}).get("message") or {}
    keys = [k if isinstance(k, str) else k.get("pubkey") if isinstance(k, dict) else None
            for k in msg.get("accountKeys") or []]
    la = (tx.get("meta") or {}).get("loadedAddresses") or {}
    return keys + list(la.get("writable") or []) + list(la.get("readonly") or [])


def _amount(b):
    return _int(((b or {}).get("uiTokenAmount") or {}).get("amount"))


def migration(tx):
    """{'token', 'pool', 'created_ts'} when the transaction is a pump.fun -> PumpSwap migration, else None.

    A migration succeeded, runs both programs, and after it the largest holder of a non-WSOL mint is an owner that
    held none of it before: that owner is the new pool (still to be checked against the pool account)."""
    if not isinstance(tx, dict):
        return None
    meta = tx.get("meta") or {}
    if meta.get("err") is not None:
        return None
    keys = set(_keys(tx))
    if PC.PUMP_PROGRAM not in keys or PUMPSWAP_PROGRAM not in keys:
        return None
    rows = lambda name: [b for b in meta.get(name) or [] if isinstance(b, dict)]  # noqa: E731
    had = {(b.get("mint"), b.get("owner")) for b in rows("preTokenBalances") if _amount(b) > 0}
    best = {}
    for b in rows("postTokenBalances"):
        mint, owner, amt = b.get("mint"), b.get("owner"), _amount(b)
        if not mint or not owner or mint == collect.WSOL or amt <= 0:
            continue
        if mint not in best or amt > best[mint][0]:
            best[mint] = (amt, owner)
    new = sorted(((amt, mint, owner) for mint, (amt, owner) in best.items() if (mint, owner) not in had), reverse=True)
    if not new:
        return None
    return {"token": new[0][1], "pool": new[0][2], "created_ts": _int(tx.get("blockTime"))}


def _verified(node, cands):
    """The candidates whose account is a PumpSwap pool of exactly that mint against WSOL (100 accounts per request)."""
    ok = []
    for i in range(0, len(cands), 100):
        chunk = cands[i:i + 100]
        # forced: this request stores what the step has already read, so it is made even when the time is up
        res = node.must("getMultipleAccounts", [[c["pool"] for c in chunk],
                                                {"encoding": "base64", "dataSlice": {"offset": 0, "length": 107}}],
                        force=True)
        vals = (res or {}).get("value") or []
        for c, v in zip(chunk, vals):
            try:
                raw = base64.b64decode(((v or {}).get("data") or [""])[0])
            except (ValueError, TypeError):
                continue
            if ((v or {}).get("owner") == PUMPSWAP_PROGRAM and len(raw) >= 107
                    and PC.b58encode(raw[43:75]) == c["token"] and PC.b58encode(raw[75:107]) == collect.WSOL):
                ok.append(c)
    return ok


def _creation_tx(node, pool):
    """The transaction that created a PumpSwap pool: the oldest signature of its LP mint (3 requests). None when the
    account is not there or has no history."""
    acc = node.must("getAccountInfo", [pool, {"encoding": "base64", "dataSlice": {"offset": 107, "length": 32}}])
    try:
        raw = base64.b64decode((((acc or {}).get("value") or {}).get("data") or [""])[0])
    except (ValueError, TypeError):
        raw = b""
    if len(raw) != 32:
        return None
    sigs = node.must("getSignaturesForAddress", [PC.b58encode(raw), {"limit": 1000}])
    if not sigs or len(sigs) >= 1000:   # a full page: the oldest one is further back, the creation is not known
        return None
    return node.must("getTransaction", [sigs[-1].get("signature"), TX_OPTS])


# ---------- phase 1: the anchor --------------------------------------------------------------------------------------
def _anchor_check(con, node, log, now):
    """Pump.fun pools we found live in the last 90 minutes, newest first: the creation of three of them must be in the
    anchor's signature list (a transaction at the pool's creation second that migrates exactly that pool) before two
    are missing from it. The pools come from CoinGecko, so they do not depend on the anchor. Recent pools, because
    the public node answers signature history only for the last hours (measured 8 Dec 2026). Three failed tries, ten
    minutes apart, switch the module off."""
    if now < float(_kv(con, "anchor_next", 0) or 0):
        return
    rows = con.execute(
        "SELECT pool, created_ts FROM pools WHERE launchpad = 'pump.fun' AND first_seen_ts - created_ts < 3600 "
        "AND created_ts >= ? AND created_ts <= ? ORDER BY created_ts DESC LIMIT 12",
        (int(now - ANCHOR_WINDOW_S), int(now - 300))).fetchall()
    if len(rows) < 3:
        _set(con, "anchor_next", int(now + ANCHOR_EVERY))   # too few fresh pools yet: wait, this is not a verdict
        return
    sigs = node.must("getSignaturesForAddress", [ANCHOR, {"limit": TAIL_PAGE}])
    good = [s for s in sigs if s.get("err") is None and s.get("blockTime")]
    oldest = min((s["blockTime"] for s in sigs if s.get("blockTime")), default=None)
    hit, miss = 0, 0
    for r in rows:
        if hit >= 3 or miss >= 2:
            break
        if oldest is None or r[1] - 3 <= oldest:
            continue   # older than the page reaches: cannot be judged
        found = False
        near = sorted((s for s in good if abs(s["blockTime"] - r[1]) <= 3), key=lambda s: abs(s["blockTime"] - r[1]))
        for s in near[:4]:   # the creation carries the pool's own second; repeat calls follow a second later
            tx = node.must("getTransaction", [s["signature"], TX_OPTS])
            m = migration(tx)
            if m and m["pool"] == r[0] and ANCHOR in _keys(tx):
                found = True
                break
        hit, miss = hit + found, miss + (not found)
    if hit < 3 and miss < 2:
        _set(con, "anchor_next", int(now + ANCHOR_EVERY))   # too few pools inside the page: wait
        return
    if hit >= 3:   # one pool of ours that someone else created does not speak against the anchor; two do
        _set(con, "anchor_ok", 1)
        log(f"cohort: anchor confirmed on {hit} fresh pools" + (f" ({miss} not found)" if miss else ""))
        return
    tries = _int(_kv(con, "anchor_tries", 0)) + 1
    _set(con, "anchor_tries", tries)
    _set(con, "anchor_next", int(now + ANCHOR_EVERY))
    log(f"cohort: anchor matched {hit} of {hit + miss} fresh pools (try {tries} of {ANCHOR_TRIES})")
    if tries >= ANCHOR_TRIES:
        _set(con, "off", f"anchor matched {hit} of {hit + miss} fresh pools on try {tries}: "
                         "the migration account is not confirmed")
        log("cohort: switched off: " + _kv(con, "off"))


# ---------- phase 2: signatures per day ------------------------------------------------------------------------------
def _stop_sigs(con, log, reason):
    _set(con, "sigs_stopped", reason)
    log("cohort: signature backfill stopped: " + reason)


def _sigs(con, node, log, now):
    """Page the anchor's signatures from the start point (set by the forward read) back to SIGS_FROM. A day's count is
    written only when the paging has passed the day's start. State is saved once per page, with the page's rows."""
    cur = _kv(con, "sigs_before")
    part = (_kv(con, "sigs_partial") or ":0").rsplit(":", 1)
    part_day, part_n = part[0] or None, _int(part[1])
    day0 = (_kvj(con, "tail") or {}).get("day0")
    calls, asked = _int(_kv(con, "sigs_calls", 0)), _int(_kv(con, "sigs_asked", 0))
    while True:
        if asked >= RPC_SIGS_MAX * SIGS_PAGE:   # a smaller page uses up its share of a full one
            return _stop_sigs(con, log, f"{RPC_SIGS_MAX} pages read, reached {part_day}")
        page = max(SIGS_PAGE_MIN, _int(_kv(con, "sigs_page", SIGS_PAGE), SIGS_PAGE))
        opts = {"limit": page, "before": cur} if cur else {"limit": page}
        res = node.call("getSignaturesForAddress", [ANCHOR, opts])
        calls, asked = calls + 1, asked + page
        _set(con, "sigs_calls", calls)
        _set(con, "sigs_asked", asked)
        if res is None:
            fails = _int(_kv(con, "sigs_fail", 0)) + 1
            _set(con, "sigs_fail", fails)
            if page > SIGS_PAGE_MIN:
                _set(con, "sigs_page", max(SIGS_PAGE_MIN, page // 2))
            elif fails >= SIGS_FAILS_MAX:
                _stop_sigs(con, log, f"the public node gave no answer {fails} times in a row for signatures "
                                     f"before {part_day or 'the start'}")
            con.commit()
            node.failed = True
            raise _Stop("no answer: signatures")
        if not res:   # the list ends here, or the node lost its older history for a moment: asked again later
            empties = _int(_kv(con, "sigs_empty", 0)) + 1
            _set(con, "sigs_empty", empties)
            if empties >= EMPTY_TRIES:
                _stop_sigs(con, log, f"the account's signature list ends on {part_day or 'its newest day'}; "
                                     "that day is not counted")
                con.commit()
                return
            con.commit()
            node.failed = True
            raise _Stop("empty page: signatures")
        _set(con, "sigs_fail", 0)
        _set(con, "sigs_empty", 0)
        times = [s["blockTime"] for s in res if s.get("blockTime")]
        # judged on large pages only: a hundred signatures inside six minutes is a burst, not a busy account
        if len(res) >= max(page, BUSY_MIN) and times and (max(times) - min(times)) < 3600 * len(res) / 1000:
            con.commit()
            return _stop_sigs(con, log, f"busy page at {_day(max(times))}: over 1,000 transactions an hour")
        ended, prev = False, cur
        for s in res:
            bt = s.get("blockTime")
            if not bt:
                prev = s.get("signature") or prev
                continue
            d = _day(bt)
            if d != part_day:
                if part_day is not None:   # the paging has passed part_day's start: its count is final
                    if part_day == day0:
                        _set(con, "sigs_head", f"{part_day}:{part_n}")   # the day of the start point: joined later
                    else:
                        _put_count(con, part_day, "sigs", part_n, now)
                for x in SAMPLE_DAYS:
                    if d <= x < (part_day or "9999") and not _kv(con, "day_before:" + x):
                        _set(con, "day_before:" + x, prev)
                if d < SIGS_FROM:
                    ended = True
                    break
                part_day, part_n = d, 0
            if s.get("err") is None:
                part_n += 1
            prev = s.get("signature") or prev
        # a page shorter than asked is not taken as the end: the next request starts after its last signature
        cur = res[-1].get("signature") or cur
        _set(con, "sigs_before", cur)
        _set(con, "sigs_partial", f"{part_day or ''}:{part_n}")
        if ended:
            _set(con, "sigs_done", 1)
            con.commit()
            log(f"cohort: signatures per day read back to {max(part_day or SIGS_FROM, SIGS_FROM)}, {calls} pages")
            return
        con.commit()


def _tail(con, node, log, now):
    """The forward read: new signatures since the last one seen (every half hour, usually one small page). Its first
    run sets the point from which the backfill pages backwards. A day is written once it is over and was read without
    a break; the day of the start point also needs the backfill's part of that day."""
    st = _kvj(con, "tail")
    if st is None:
        res = node.must("getSignaturesForAddress", [ANCHOR, {"limit": TAIL_PAGE}])
        top = next((s for s in res if s.get("blockTime") and s.get("signature")), None)
        if top is None:
            return
        d = _day(top["blockTime"])
        st = {"last": top["signature"], "last_ts": top["blockTime"], "ts": int(now), "day0": d, "head": 1,
              "counts": {d: 1 if top.get("err") is None else 0}, "fail": 0,
              "q": [], "due": [], "mints": {}, "hole": {}}
        _set(con, "tail", json.dumps(st))
        _set(con, "sigs_before", top["signature"])
        _set(con, "sigs_partial", f"{d}:0")
        con.commit()
        return
    if now - st.get("ts", 0) < TAIL_EVERY:
        return
    new, before, whole, quiet = [], None, False, False
    for _ in range(TAIL_PAGES_MAX):   # back from the newest until the last one seen is in the page: no gap possible
        if not node.room():
            if not new:
                return   # nothing asked in this step: not a try
            break        # the gap does not fit into one step: a failed try, not a read repeated in every pass
        opts = {"limit": TAIL_PAGE, "before": before} if before else {"limit": TAIL_PAGE}
        res = node.call("getSignaturesForAddress", [ANCHOR, opts])
        if not res:
            quiet = res is None
            break
        names = [s.get("signature") for s in res]
        if st["last"] in names:
            new += res[:names.index(st["last"])]
            whole = True
            break
        new += res
        before = names[-1]
        if not before:
            break
    if not whole:
        st["fail"] = st.get("fail", 0) + 1
        st["ts"] = int(now)
        if st["fail"] >= TAIL_FAILS_MAX:   # the gap is out of reach: start again from the newest
            # forced: the pages above may have used up the step's share, and this request ends the retrying
            res = node.call("getSignaturesForAddress", [ANCHOR, {"limit": 1}], force=True)
            top = next((s for s in res or [] if s.get("blockTime") and s.get("signature")), None)
            if top is not None:
                log(f"cohort: forward read lost {_day(st.get('last_ts', 0))} to {_day(top['blockTime'])}, "
                    "starting again")
                due = set(st.get("due") or [])   # days already listed whole keep their place in the queue
                st = {"last": top["signature"], "last_ts": top["blockTime"], "ts": int(now),
                      "day0": _day(top["blockTime"]), "head": 0, "counts": {}, "fail": 0,
                      "q": [e for e in st.get("q") or [] if _day(e[1]) in due], "due": sorted(due),
                      "mints": {d: v for d, v in (st.get("mints") or {}).items() if d in due},
                      "hole": {d: n for d, n in (st.get("hole") or {}).items() if d in due}}
        _set(con, "tail", json.dumps(st))
        con.commit()
        if quiet:   # no answer for the newest signatures: the node reads rest, nothing else is asked in this step
            node.failed = True
            raise _Stop("no answer: new signatures")
        return
    live = not _kv(con, "live_off")
    q, hole = st.setdefault("q", []), st.setdefault("hole", {})
    for s in reversed(new):   # oldest first: the order in which they are read later
        if s.get("blockTime") and s.get("err") is None:
            d = _day(s["blockTime"])
            st["counts"][d] = st["counts"].get(d, 0) + 1
            if d > st["day0"]:   # only days followed from their first second can get a migration count
                if live and s.get("signature") and len(q) < LIVE_Q_MAX:
                    q.append([s["signature"], s["blockTime"]])
                else:
                    hole[d] = hole.get(d, 0) + 1   # not queued: that day gets no count
    tops = [s for s in new if s.get("blockTime") and s.get("signature")]
    if tops:
        st["last"], st["last_ts"] = tops[0]["signature"], tops[0]["blockTime"]
    st["ts"], st["fail"] = int(now), 0
    today = _day(max(st.get("last_ts", 0), 0))
    head = (_kv(con, "sigs_head") or ":").rsplit(":", 1)
    settled = bool(_kv(con, "sigs_done") or _kv(con, "sigs_stopped"))
    for d in sorted(st["counts"]):
        if d >= today:
            continue   # not over yet
        if d > st["day0"]:
            _put_count(con, d, "sigs", st["counts"].pop(d), now)
            if d not in st.setdefault("due", []):
                st["due"].append(d)   # listed from its first second on: its migrations get counted too
        elif st.get("head") and head[0] == d:
            _put_count(con, d, "sigs", st["counts"].pop(d) + _int(head[1]), now)
        elif settled or not st.get("head"):
            st["counts"].pop(d)   # the earlier part of that day is unknown: no count is better than half a count
    _set(con, "tail", json.dumps(st))
    con.commit()


def _live(con, node, log, now):
    """Read the new anchor transactions the forward read queued (the same test as on a sample day, a few per step).
    A day that was followed from its first second and has every transaction read gets its measured 'migr' count:
    only the count, no list. kv cohort:live_off stops it."""
    st = _kvj(con, "tail")
    if not st or not (st.get("q") or st.get("due")):
        return
    q, mints, hole = st.setdefault("q", []), st.setdefault("mints", {}), st.setdefault("hole", {})
    cands, n, stop = [], 0, None
    for sig, bt in ([] if _kv(con, "live_off") else q[:LIVE_PER_STEP]):
        if hole.get(_day(bt)):
            n += 1   # that day is already without a count: not read
            continue
        if not node.room(2):
            break
        tx = node.call("getTransaction", [sig, TX_OPTS])
        if tx is None:
            fail = (_kv(con, "live_fail") or ":0").rsplit(":", 1)
            k = _int(fail[1]) + 1 if fail[0] == sig else 1
            if k < TX_TRIES:
                _set(con, "live_fail", f"{sig}:{k}")
                node.failed = True
                stop = "no answer: getTransaction"
                break
            hole[_day(bt)] = hole.get(_day(bt), 0) + 1   # unread after three tries: that day gets no count
        else:
            m = migration(tx)
            if m:
                m["day"] = _day(bt)
                cands.append(m)
        n += 1
    if stop and cands:
        n, cands = 0, []   # the node just went quiet: no second request now, this batch is read again later
    for c in (_verified(node, cands) if cands else []):
        if not any(c["token"] in v for v in mints.values()):   # one pool per mint, as on a sample day
            mints.setdefault(c["day"], []).append(c["token"])
    st["q"] = q[n:]
    waiting = min((_day(bt) for _sig, bt in st["q"]), default=None)
    settled = [d for d in st.get("due", []) if waiting is None or d < waiting]
    for d in settled:
        st["due"].remove(d)
        found = mints.pop(d, [])
        if hole.pop(d, 0):
            log(f"cohort: {d} has anchor transactions that were not read: no migration count for that day")
        else:
            _put_count(con, d, "migr", len(found), now)
    if n or settled:
        _set(con, "tail", json.dumps(st))
        con.commit()
    if stop:
        raise _Stop(stop)


# ---------- phase 3: the sample days ---------------------------------------------------------------------------------
def _days(con, node, log, now):
    for day in SAMPLE_DAYS:
        if _kv(con, "day_done:" + day) or _kv(con, "day_bad:" + day):
            continue
        before = _kv(con, "day_before:" + day)
        if not before:
            _bad(con, log, day, "the signature paging did not reach this day")
            con.commit()
            continue
        _day_read(con, node, log, now, day, before)


def _day_read(con, node, log, now, day, before):
    lo, hi = _bounds(day)
    pos = _kvj(con, "day_pos:" + day) or {"before": before, "n": 0, "skip": 0, "listed": 0}

    def save(cands):
        good = _verified(node, cands) if cands else []
        for c in good:
            twin = con.execute("SELECT 1 FROM chain_migr WHERE token = ? AND pool <> ?", (c["token"], c["pool"]))
            if twin.fetchone():
                continue   # one pool per mint: the first one listed stays
            ours = 1 if con.execute("SELECT 1 FROM pools WHERE pool = ?", (c["pool"],)).fetchone() else 0
            con.execute("INSERT OR IGNORE INTO chain_migr VALUES (?,?,?,?,?,?,?)",
                        (c["pool"], c["token"], day, c["sig"], c["created_ts"], ours, int(now)))
        _set(con, "day_pos:" + day, json.dumps(pos))
        con.commit()

    while not pos["listed"]:
        cap = _int(pos.get("page") or _kv(con, "sigs_page", SIGS_PAGE), SIGS_PAGE)
        want = max(SIGS_PAGE_MIN, min(cap, 2 * max(node.left, 0)))   # no more signatures than this step can read
        res = node.call("getSignaturesForAddress", [ANCHOR, {"limit": want, "before": pos["before"]}])
        if res is None:
            if want > SIGS_PAGE_MIN:
                pos["page"] = max(SIGS_PAGE_MIN, want // 2)
                save([])
            node.failed = True
            raise _Stop("no answer: signatures of " + day)
        if not res:   # the list ends inside the day, or the node lost its older history for a moment
            pos["empty"] = pos.get("empty", 0) + 1
            save([])
            if pos["empty"] >= EMPTY_TRIES:
                _bad(con, log, day, "the account's signature list ends inside this day")
                con.commit()
                return
            node.failed = True
            raise _Stop("empty page: signatures of " + day)
        pos["empty"] = 0
        cands, listed, stop = [], False, None
        for s in res:
            bt = s.get("blockTime") or 0
            if bt and bt < lo:
                listed = True   # the paging has passed the day's start
                break
            if bt and bt < hi and s.get("err") is None:
                if pos["n"] >= DAY_TX_MAX:
                    _bad(con, log, day, f"too many: over {DAY_TX_MAX} anchor transactions")
                    con.commit()
                    return
                if not node.room(2):   # one request stays for the account check of what was found so far
                    stop = "share"
                    break
                tx = node.call("getTransaction", [s.get("signature"), TX_OPTS])
                if tx is None:
                    fail = (_kv(con, "tx_fail") or ":0").rsplit(":", 1)
                    n = _int(fail[1]) + 1 if fail[0] == s.get("signature") else 1
                    if n < TX_TRIES:
                        _set(con, "tx_fail", f"{s.get('signature')}:{n}")
                        node.failed = True
                        stop = "no answer: getTransaction"
                        break
                    pos["skip"] += 1   # unread after three tries: the day cannot be called complete
                else:
                    pos["n"] += 1
                    m = migration(tx)
                    if m:
                        m["sig"] = s.get("signature")
                        m["created_ts"] = m["created_ts"] or bt
                        cands.append(m)
            if s.get("signature"):
                pos["before"] = s["signature"]   # read or passed over: the next page starts after it
        if stop is None and listed:   # a short page is not the end: only a signature older than the day is
            pos["listed"] = 1
        save(cands)
        if stop:
            raise _Stop(stop)
    if pos["skip"]:
        _bad(con, log, day, f"{pos['skip']} anchor transactions could not be read")
        con.commit()
        return
    n = con.execute("SELECT COUNT(*) FROM chain_migr WHERE day = ?", (day,)).fetchone()[0]
    _put_count(con, day, "migr", n, now)
    con.commit()
    _subset(con, node, log, now, day, lo, hi, pos)
    _set(con, "day_done:" + day, int(now))
    con.commit()
    log(f"cohort: sample day {day} listed: {n} migrations in {pos['n']} anchor transactions")


def _subset(con, node, log, now, day, lo, hi, pos):
    """The pump.fun pools we found that day must all be on the chain list. For each one that is not, read its
    creation: a pump.fun migration means the list missed it ('ours_missing'), anything else that someone else made
    the pool ('ours_other')."""
    sub = pos.get("sub") or {"missing": 0, "other": 0, "seen": []}
    rows = con.execute(
        "SELECT pool FROM pools WHERE launchpad = 'pump.fun' AND created_ts >= ? AND created_ts < ? AND pool NOT IN "
        "(SELECT pool FROM chain_migr) ORDER BY created_ts", (lo + EDGE_S, hi - EDGE_S)).fetchall()
    todo = [r[0] for r in rows if r[0] not in sub["seen"]]
    for k, pool in enumerate(todo):
        if len(sub["seen"]) >= SUBSET_MAX:
            sub["missing"] += len(todo) - k   # not read: counted as missing, so the day stays out
            break
        tried, tx = sub.setdefault("fail", {}).get(pool, 0), None
        if tried < TX_TRIES:
            try:
                tx = _creation_tx(node, pool)
            except _Stop:
                if node.failed:   # no answer: tried again in a later step, three times at most
                    sub["fail"][pool] = tried + 1
                    pos["sub"] = sub
                    _set(con, "day_pos:" + day, json.dumps(pos))
                    con.commit()
                raise
        keys = _keys(tx)
        if tx is None or PC.PUMP_PROGRAM in keys:
            sub["missing"] += 1   # no creation found reads as missing too: the day must not be called complete
            log(f"cohort: {day} pool {pool[:8]} of ours is not on the chain list: "
                + (f"a pump.fun migration sent by {keys[0][:8]}" if keys and keys[0]
                   else "its creation could not be read" if tried >= TX_TRIES else "its creation was not found"))
        else:
            sub["other"] += 1
        sub["seen"].append(pool)
        pos["sub"] = sub
        _set(con, "day_pos:" + day, json.dumps(pos))
        con.commit()
    _put_count(con, day, "ours_missing", sub["missing"], now)
    _put_count(con, day, "ours_other", sub["other"], now)


# ---------- phase 4: estimates ---------------------------------------------------------------------------------------
def _estimates(con, log, now):
    sigs = {r[0]: r[1] for r in con.execute("SELECT day, n FROM capture_days WHERE src = 'sigs'")}
    migr = {r[0]: r[1] for r in con.execute("SELECT day, n FROM capture_days WHERE src = 'migr'")}
    # measured days: finished sample days and the days the forward read followed from their first second
    ratios = {d: m / sigs[d] for d, m in migr.items()
              if sigs.get(d) and (d not in SAMPLE_DAYS or _kv(con, "day_done:" + d))}
    if not ratios:
        return
    key = f"{len(sigs)}:{sum(sigs.values())}:" + ",".join(f"{d}={r:.6f}" for d, r in sorted(ratios.items()))
    if key == _kv(con, "est_key"):
        return
    num = lambda d: _bounds(d)[0] // 86400  # noqa: E731
    for day, n in sigs.items():
        near = sorted(ratios, key=lambda d: (abs(num(d) - num(day)), d))[:3]
        _put_count(con, day, "onchain", round(n * sum(ratios[d] for d in near) / len(near)), now)
    vals = sorted(ratios.values())
    med = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
    odd = {d: r for d, r in ratios.items() if med > 0 and abs(r - med) > med / 3}
    warn = ("share of migrations among anchor transactions, median {:.3f}; off by more than a third: ".format(med)
            + ", ".join(f"{d} {r:.3f}" for d, r in sorted(odd.items()))) if odd and len(ratios) >= 3 else ""
    if warn != (_kv(con, "ratio_warn") or ""):
        _set(con, "ratio_warn", warn)
        if warn:
            log("cohort: " + warn)
    _set(con, "est_key", key)
    con.commit()


# ---------- phase 5: CoinGecko ---------------------------------------------------------------------------------------
def _open_days(con):
    """Sample days whose list is complete and that no check has thrown out."""
    return [d for d in SAMPLE_DAYS if _kv(con, "day_done:" + d) and not _kv(con, "day_bad:" + d)]


def _hourly_due(con, days):
    q = ",".join("?" * len(days))
    return con.execute(
        f"SELECT m.pool, m.token, m.created_ts, m.day FROM chain_migr m WHERE m.ours = 0 AND m.day IN ({q}) AND NOT "
        "EXISTS (SELECT 1 FROM candles c WHERE c.pool = m.pool) ORDER BY m.day, m.created_ts", days).fetchall()


def _minute_due(con, days, limit=-1):
    q = ",".join("?" * len(days))
    rows = con.execute(
        f"SELECT m.pool FROM chain_migr m JOIN pools p ON p.pool = m.pool WHERE m.day IN ({q}) AND NOT EXISTS "
        "(SELECT 1 FROM early e WHERE e.pool = m.pool) AND EXISTS (SELECT 1 FROM candles c WHERE c.pool = m.pool "
        "AND c.ts > 0) ORDER BY m.day, m.created_ts", days).fetchall()
    errs = _kv_all(con, "early_err:")
    skip = {p for p, n in errs.items() if _int(n) >= 3}
    out = sorted((r[0] for r in rows if r[0] not in skip), key=lambda p: _int(errs.get(p)))   # failed ones last
    return out if limit < 0 else out[:limit]


def _early_fn():
    deep = _deep()
    try:
        has_src = "src" in inspect.signature(deep.early).parameters
    except (TypeError, ValueError):
        has_src = False
    return (lambda con, gk, pool: deep.early(con, gk, pool, src="reread")) if has_src else deep.early


def _no_answer(e):
    """The service or the key, not this pool: the client gave up after its tries, the connection broke, or the key
    was refused. Then the reads rest and nothing is concluded about the pool."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code in KEY_CODES or e.code >= 500
    return isinstance(e, (RuntimeError, OSError, http.client.HTTPException))


def _failed(con, kind, pool, now, e):
    """Counts a failed CoinGecko read of a pool and returns the count. A refusal of the pool counts every time; a read
    without an answer once an hour, so an outage gives up no pool, not even the last one in the line."""
    n, last = _int(_kv(con, f"{kind}_err:{pool}", 0)), _int(_kv(con, f"{kind}_err_ts:{pool}", 0))
    if not _no_answer(e) or not last or now - last >= ERR_APART:
        n += 1
        _set(con, f"{kind}_err:{pool}", n)
        _set(con, f"{kind}_err_ts:{pool}", int(now))
    return n


def _cg(con, gk, log, now, max_calls):
    if gk is None or max_calls <= 0 or _kv(con, "cg_off") or now < float(_kv(con, "cg_wait", 0) or 0):
        return
    go = _kv(con, "pools_go")
    if go == "0" or not (go or now >= POOLS_FROM_TS):   # "0" holds the reads past the default time
        return
    days = _open_days(con)
    if not days:
        return
    c0 = gk.calls
    left = lambda: max_calls - (gk.calls - c0)  # noqa: E731
    empties = _kv_all(con, "empty:")
    due = [r for r in _hourly_due(con, days) if r[0] not in empties or now - _int(empties[r[0]]) >= 3600]
    errs = _kv_all(con, "hour_err:")
    due.sort(key=lambda r: _int(errs.get(r[0])))   # a pool whose read failed waits behind the others
    batch = due[:max(0, min(30, left() - 1))]
    if batch:
        fresh = [r[0] for r in batch if not con.execute("SELECT 1 FROM pools WHERE pool = ?", (r[0],)).fetchone()]
        names = {}
        if fresh:
            try:
                for p in gk.pools(fresh):
                    s = G.snapshot(p)
                    names[s["pool"]] = s["name"] or ""
            except Exception as e:  # noqa: BLE001
                if _no_answer(e):
                    raise
                names = {}   # the names are refused: the pools go in without one, the candle reads are not held up
        for pool, token, created, _d in batch:
            if left() <= 0:
                break
            # the true moment we first saw it is now: it is never shown as found at graduation
            con.execute("INSERT OR IGNORE INTO pools (pool, token, name, dex, created_ts, first_seen_ts, launchpad) "
                        "VALUES (?, ?, ?, 'pumpswap', ?, ?, 'pump.fun')", (pool, token, names.get(pool, ""),
                                                                           created, int(now)))
            try:
                rows = G.ohlcv_hour(gk, pool, limit=collect.HORIZON_H + 2,
                                    before=created + (collect.HORIZON_H + 2) * 3600)
            except Exception as e:  # noqa: BLE001
                if _failed(con, "hour", pool, now, e) >= 3:   # three times: counted like an empty answer
                    con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,0,0,0,0,0)", (pool, -1))
                con.commit()
                if not _no_answer(e):
                    continue   # refused for this pool only
                # The service did not answer: the reads rest (see _step). The pool goes to the end of the line.
                collect.set_grad_price(con)
                raise
            probe = (_kv(con, "probe") or "0:0").split(":")
            if _int(probe[0]) < 5:
                probe = [_int(probe[0]) + 1, _int(probe[1]) + (0 if rows else 1)]
                _set(con, "probe", f"{probe[0]}:{probe[1]}")
            if rows:
                for c in rows:
                    con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?)", (pool, *c[:6]))
                con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,0,0,0,0,0)", (pool, -1))
            elif pool in empties:   # empty twice, an hour apart: marked as read, counted in the day's check
                con.execute("INSERT OR IGNORE INTO candles VALUES (?,?,0,0,0,0,0)", (pool, -1))
            else:
                _set(con, "empty:" + pool, int(now))
            con.commit()
            if _int(probe[0]) == 5 and _int(probe[1]) >= 3 and not _kv(con, "cg_off"):
                _set(con, "cg_off", f"{probe[1]} of the first 5 hourly reads came back empty: CoinGecko does not keep "
                                    "these pools")
                con.commit()
                log("cohort: CoinGecko reads stopped: " + _kv(con, "cg_off"))
                collect.set_grad_price(con)
                return
        collect.set_grad_price(con)
    if left() <= 0:
        return
    early = None
    for pool in _minute_due(con, days, limit=left()):
        if left() <= 0:
            break
        try:
            early = early or _early_fn()
            early(con, gk, pool)
        except Exception as e:  # noqa: BLE001  one pool must not block the rest
            _failed(con, "early", pool, now, e)
            log(f"cohort: minute read of {pool[:8]}: {type(e).__name__}")
            if _no_answer(e):   # the service did not answer after its tries: the reads rest
                con.commit()
                raise
        con.commit()


# ---------- phase 6: publish -----------------------------------------------------------------------------------------
def _publish(con, log, now):
    for day in SAMPLE_DAYS:
        if not _kv(con, "day_done:" + day) or _kv(con, "day_bad:" + day) or _kv(con, "pub:" + day):
            continue
        missing = _count(con, day, "ours_missing") or 0
        if missing:
            _bad(con, log, day, f"{missing} pump.fun pools of ours are not on the chain list")
            con.commit()
            continue
        n = con.execute("SELECT COUNT(*) FROM chain_migr WHERE day = ?", (day,)).fetchone()[0]
        waiting = con.execute(
            "SELECT COUNT(*) FROM chain_migr m WHERE m.day = ? AND m.ours = 0 AND NOT EXISTS (SELECT 1 FROM candles c "
            "WHERE c.pool = m.pool AND c.ts = -1)", (day,)).fetchone()[0]
        if waiting:
            continue   # the hourly reads of this day are not finished
        empty = con.execute(
            "SELECT COUNT(*) FROM chain_migr m WHERE m.day = ? AND m.ours = 0 AND NOT EXISTS (SELECT 1 FROM candles c "
            "WHERE c.pool = m.pool AND c.ts > 0)", (day,)).fetchone()[0]
        _put_count(con, day, "cg_empty", empty, now)
        if empty > EMPTY_MAX * n:
            _bad(con, log, day, f"{empty} of {n} pools have no CoinGecko candles")
            con.commit()
            continue
        con.execute("INSERT OR IGNORE INTO chain_cohort SELECT pool, token, day, sig, created_ts, ours, read_ts "
                    "FROM chain_migr WHERE day = ?", (day,))
        _set(con, "pub:" + day, int(now))
        con.commit()
        log(f"cohort: sample day {day} published: {n} migrations, {empty} without candles")


# ---------- the step -------------------------------------------------------------------------------------------------
# The node reads come in two groups, each with its own pause. "rpc": the anchor check, the forward read and its
# transactions (the newest hours, which the public node answers fast). "hist": the backfill and the sample days. A
# history page without an answer must not stop the forward read: that one would lose its place within hours.
GROUPS = {"rpc": ("node reads", RECENT_WAIT_MAX), "hist": ("history reads", WAIT_MAX)}


def _wait(con, log, now, why, key="rpc"):
    name, longest = GROUPS[key]
    n = _int(_kv(con, key + "_fail", 0)) + 1
    pause = min(longest, WAIT_MIN * 2 ** min(n - 1, 12))
    _set(con, key + "_fail", n)
    _set(con, key + "_wait", int(now + pause))
    con.commit()
    log(f"cohort: {why}; {name} pause for {pause // 60} min")


def _recent(con, node, log, now):
    if not _kv(con, "anchor_ok"):
        _anchor_check(con, node, log, now)
        con.commit()
        if not _kv(con, "anchor_ok"):
            return
    _tail(con, node, log, now)
    _live(con, node, log, now)


def _history(con, node, log, now):
    if not _kv(con, "anchor_ok"):
        return
    if not (_kv(con, "sigs_done") or _kv(con, "sigs_stopped")):
        _sigs(con, node, log, now)
    if _kv(con, "sigs_done") or _kv(con, "sigs_stopped"):
        _days(con, node, log, now)


def _group(con, node, log, now, key, fn):
    """One group of node reads. True when it ran to its end; False when it rests, ran out of its share, or got no
    answer (then that group pauses, longer each time, and the step asks the node nothing more)."""
    if now < float(_kv(con, key + "_wait", 0) or 0):
        return False
    node.failed, seen, whole = False, node.answered, True
    try:
        fn(con, node, log, now)
    except _Stop as e:
        whole = False
        if node.failed:
            _wait(con, log, now, str(e) + (f" ({node.err})" if node.err else ""), key)
    except sqlite3.Error:
        raise   # the database, not the node: logged by step(), no node pause
    except Exception as e:  # noqa: BLE001  an answer nobody foresaw: the group rests, it is not read again in every pass
        whole, node.failed = False, True
        _wait(con, log, now, repr(e)[:160], key)
    if node.answered > seen and not node.failed and _kv(con, key + "_fail"):
        _set(con, key + "_fail", 0)
    con.commit()
    return whole


def _step(con, gk, log, now, max_calls):
    ensure(con)
    if ANCHOR is None or _kv(con, "off"):
        return
    node = _Node(rpc(), RPC_PER_STEP)
    if _group(con, node, log, now, "rpc", _recent):
        _group(con, node, log, now, "hist", _history)
    _estimates(con, log, now)
    try:
        _cg(con, gk, log, now, max_calls)
    except Exception as e:  # noqa: BLE001  CoinGecko did not answer: its reads rest, nothing else waits for them
        _set(con, "cg_wait", int(now + CG_WAIT))
        con.commit()
        log(f"cohort: CoinGecko reads pause for {CG_WAIT // 60} min: {repr(e)[:160]}")
    _publish(con, log, now)


def step(con, gk, log=print, now=None, max_calls=0):
    """One resumable slice of work. Returns the CoinGecko calls it used (never more than max_calls); the node reads
    are free and capped at RPC_PER_STEP. Nothing raised here reaches the collector's loop."""
    c0 = getattr(gk, "calls", 0)
    try:
        _step(con, gk, log, now if now is not None else time.time(), max(0, _int(max_calls)))
    except Exception as e:  # noqa: BLE001  a bad answer is logged and the loop goes on
        try:
            log("cohort: " + repr(e)[:200])
        except Exception:  # noqa: BLE001
            pass
    try:
        con.commit()
    except sqlite3.Error:
        pass
    return max(0, getattr(gk, "calls", 0) - c0)


def done(con):
    """True when nothing is left for the backfill: switched off, or the signatures are read (or stopped), every
    sample day is published or left out, and the CoinGecko reads are finished or stopped. Cheap; never raises."""
    if ANCHOR is None:
        return True
    try:
        if _kv(con, "off"):
            return True
        # The node has given no answer for over an hour: what it still owes is not waited for (the collector keeps
        # its CoinGecko share for this module only while done() is False). The first answer makes it False again.
        quiet = max(_int(_kv(con, "rpc_fail", 0)), _int(_kv(con, "hist_fail", 0))) >= QUIET_FAILS
        if not (_kv(con, "sigs_done") or _kv(con, "sigs_stopped")):
            return quiet
        cg_off = bool(_kv(con, "cg_off"))
        for d in SAMPLE_DAYS:
            if _kv(con, "pub:" + d) or _kv(con, "day_bad:" + d) or (cg_off and _kv(con, "day_done:" + d)):
                continue
            if quiet and not _kv(con, "day_done:" + d):
                continue   # its list still needs the node
            return False
        if cg_off:
            return True
        days = _open_days(con)
        return not days or not _minute_due(con, days, limit=1)
    except sqlite3.Error:
        return False


# ---------- status ---------------------------------------------------------------------------------------------------
def status(con, now=None):
    """Plain text for the operator. Read-only; a missing table reads as empty."""
    now = time.time() if now is None else now

    def q(sql, args=()):
        try:
            return con.execute(sql, args).fetchall()
        except sqlite3.Error:
            return []

    def kv(key):
        r = q("SELECT value FROM kv WHERE key = ?", ("cohort:" + key,))
        return r[0][0] if r and r[0][0] not in (None, "") else None

    out = []
    if ANCHOR is None:
        return "cohort: no anchor, the module is idle"
    state = "off: " + kv("off") if kv("off") else ("confirmed" if kv("anchor_ok") else "not checked yet")
    out.append(f"anchor {ANCHOR[:8]}…: {state}")
    for key, (name, _longest) in GROUPS.items():
        if kv(key + "_wait") and _int(kv(key + "_wait")) > now:
            until = time.strftime("%Y-%m-%d %H:%M", time.gmtime(_int(kv(key + "_wait"))))
            out.append(f"{name} paused until {until} UTC ({kv(key + '_fail') or 0} times without an answer in a row)")
    rng = q("SELECT MIN(day), MAX(day), COUNT(*), SUM(n) FROM capture_days WHERE src = 'sigs'")
    lo, hi, nd, ns = rng[0] if rng else (None, None, 0, 0)
    sig_state = "finished" if kv("sigs_done") else ("stopped: " + kv("sigs_stopped") if kv("sigs_stopped")
                                                    else "running")
    out.append(f"signatures per day: {nd or 0} days ({lo or '-'} to {hi or '-'}), {ns or 0} transactions, "
               f"page requests {kv('sigs_calls') or 0}, {sig_state}")
    live = q("SELECT COUNT(*), MIN(day), MAX(day) FROM capture_days WHERE src = 'migr' AND day NOT IN ("
             + ",".join("?" * len(SAMPLE_DAYS)) + ")", tuple(SAMPLE_DAYS))
    if live and live[0][0]:
        out.append(f"days measured by the forward read: {live[0][0]} ({live[0][1]} to {live[0][2]})")
    est = q("SELECT COUNT(*) FROM capture_days WHERE src = 'onchain'")
    out.append(f"estimated migrations: {est[0][0] if est else 0} days" + (f"; warning: {kv('ratio_warn')}"
                                                                         if kv("ratio_warn") else ""))
    out.append("day         sigs  migr  ours  chain-only  ours_missing  ours_other  cg_empty  state")
    counts = {(r[0], r[1]): r[2] for r in q("SELECT day, src, n FROM capture_days")}
    for d in SAMPLE_DAYS:
        ours = q("SELECT SUM(ours), COUNT(*) FROM chain_migr WHERE day = ?", (d,))
        o, n = (ours[0][0] or 0, ours[0][1] or 0) if ours else (0, 0)
        st = ("published" if kv("pub:" + d) else "left out: " + kv("day_bad:" + d) if kv("day_bad:" + d)
              else "listed, waiting for CoinGecko" if kv("day_done:" + d)
              else "being read" if kv("day_pos:" + d) else "waiting")
        f = lambda v: "-" if v is None else str(v)  # noqa: E731
        out.append(f"{d}  {f(counts.get((d, 'sigs'))):>4}  {f(counts.get((d, 'migr'))):>4}  {o:>4}  {n - o:>10}  "
                   f"{f(counts.get((d, 'ours_missing'))):>12}  {f(counts.get((d, 'ours_other'))):>10}  "
                   f"{f(counts.get((d, 'cg_empty'))):>8}  {st}")
    pub = q("SELECT COUNT(*), COUNT(DISTINCT day) FROM chain_cohort")
    out.append(f"published list: {pub[0][0] if pub else 0} pools on {pub[0][1] if pub else 0} days")
    go = kv("pools_go")
    gate = ("stopped: " + kv("cg_off") if kv("cg_off") else "held by the switch" if go == "0"
            else "paused after an error until " + time.strftime("%H:%M UTC", time.gmtime(_int(kv("cg_wait"))))
            if _int(kv("cg_wait")) > now
            else "open" if (go or now >= POOLS_FROM_TS)
            else "waiting for " + time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(POOLS_FROM_TS)))
    used = q("SELECT SUM(n) FROM calls WHERE job = ?", (JOB,))
    out.append(f"CoinGecko reads: {gate}; calls so far under \"{JOB}\": {(used[0][0] if used else 0) or 0}")
    return "\n".join(out)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--status" not in argv:
        print("usage: python3 -m longtail.kohorta --status")
        return 2
    db = store.path()
    if not os.path.exists(db):
        print("cohort: no database yet")
        return 0
    con = sqlite3.connect("file:" + db + "?mode=ro", uri=True, timeout=30)
    try:
        print(status(con))
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
