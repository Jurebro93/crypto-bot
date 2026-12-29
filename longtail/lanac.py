"""New pump.fun graduations read from Solana itself, free, for the time after the hackathon key (22.12.2026).

The own CoinGecko plan has no list of new pools by launch (megafilter), so the list comes from where it is made: every
pump.fun -> PumpSwap migration touches one account (longtail/kohorta.ANCHOR). Once a minute the account's new signatures
are read back to the last one seen, every new transaction is read once and tested (kohorta.migration, then the pool
account itself), and the pool waits in own_new for its first price reading (longtail/vlastiti.py). Nothing here looks at
how a token does, so the dead ones are on the list like the others.

Restart or outage: the last signature is stored (kv chain:last), so the next read goes back over the whole gap. A
transaction the node does not give is asked again later (own_sig keeps it), never skipped silently: after TX_TRIES it
is counted in kv chain:hole:<day>, as is a stretch of the list that cannot be reached any more; such a day gets no
"migrations per day" figure (capture_days 'migr'), and the log says so.

letsbonk and bags are not here: their graduations have no such account (they were 0 and about 1 a day in December).
Only the public node, or the tracker's own check node (kohorta.rpc); never the node of the real-money path.
"""
import json
import time

from longtail import collect
from longtail import kohorta as K
from longtail import store

TABLES = """
CREATE TABLE IF NOT EXISTS own_sig (sig TEXT PRIMARY KEY, ts INTEGER, tries INTEGER, next_ts INTEGER);
CREATE TABLE IF NOT EXISTS own_new (pool TEXT PRIMARY KEY, token TEXT, sig TEXT, created_ts INTEGER, found_ts INTEGER,
  sol REAL, state TEXT, tries INTEGER, next_ts INTEGER);
CREATE INDEX IF NOT EXISTS own_new_state ON own_new(state, next_ts);
CREATE INDEX IF NOT EXISTS own_new_token ON own_new(token);
"""
PAGE, PAGE_GAP = 100, 1000     # signatures a page: every minute / after a gap
PAGES_MAX = 12                 # about eight days of signatures
GAP_S = 1800
FIRST_BACK_S = 72 * 3600       # how far the very first read goes back at most
TX_TRIES = 12                  # over about five hours
READ_S = 12                    # one pass reads transactions for at most this long
SUFFIX = collect.LAUNCHPADS["pump.fun"][1]


def ensure(con):
    con.executescript(TABLES)
    K.ensure(con)


def node(rpc, seconds=READ_S, share=60):
    n = K._Node(rpc, share)
    n.until = K._clock() + seconds
    return n


def _hole(con, day, n=1):
    k = "chain:hole:" + day
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, str(int(store.kv_get(con, k, 0)) + n)))


def _last(con):
    try:
        d = json.loads(store.kv_get(con, "chain:last") or "null")
    except ValueError:
        d = None
    return d or {}


def start(con, now):
    """Where the first read begins: a little before the newest pump.fun graduation we have, so the change of the key
    leaves no gap; at most FIRST_BACK_S back. Does nothing when the reading has begun before."""
    if _last(con):
        return
    r = con.execute("SELECT MAX(created_ts) FROM pools WHERE launchpad = 'pump.fun'").fetchone()
    ts = max(int(now - FIRST_BACK_S), int((r[0] or now) - 900))
    store.kv_set(con, "chain:last", json.dumps({"sig": None, "ts": min(ts, int(now))}))
    store.kv_set(con, "chain:day0", K._day(ts))


def poll(con, n, now, log=print):
    """The signatures since the last one seen -> own_sig. True when the gap was closed; False when the node did not
    answer (nothing is stored, the next minute reads the same stretch again)."""
    last = _last(con)
    page = PAGE_GAP if now - (last.get("ts") or 0) > GAP_S else PAGE
    new, before, whole = [], None, False
    for _ in range(PAGES_MAX):
        opts = {"limit": page, "before": before} if before else {"limit": page}
        res = n.call("getSignaturesForAddress", [K.ANCHOR, opts], force=True)
        if res is None or (not res and before is None):    # this account's list is never empty: no answer either
            return False
        for s in res:
            bt = s.get("blockTime")
            if s.get("signature") == last.get("sig") or (bt and bt < (last.get("ts") or 0)):
                whole = True       # the last one seen, or already older than it
                break
            new.append(s)
        if whole or not res:
            break
        before, page = res[-1].get("signature"), PAGE_GAP
    times = [s["blockTime"] for s in new if s.get("blockTime")]
    if not whole and last.get("ts"):
        a, b = last["ts"], min(times or [now])
        for d in range(a // 86400, int(b) // 86400 + 1):
            _hole(con, K._day(d * 86400))
        log(f"graduations: Solana's list no longer reaches back to {time.strftime('%d.%m. %H:%M', time.gmtime(a))} UTC; "
            f"missing up to {time.strftime('%d.%m. %H:%M', time.gmtime(b))} UTC")
    con.executemany("INSERT OR IGNORE INTO own_sig VALUES (?,?,0,0)",
                    [(s["signature"], s["blockTime"]) for s in new
                     if s.get("signature") and s.get("blockTime") and s.get("err") is None])
    top = next((s for s in new if s.get("signature") and s.get("blockTime")), None)
    if top is not None:
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)",
                    ("chain:last", json.dumps({"sig": top["signature"], "ts": top["blockTime"]})))
    con.commit()
    return True


def _sol(tx, pool):
    """SOL the migration put into the pool (its WSOL account after the transaction); None when it is not listed."""
    for b in (tx.get("meta") or {}).get("postTokenBalances") or []:
        if isinstance(b, dict) and b.get("owner") == pool and b.get("mint") == collect.WSOL:
            return K._amount(b) / 1e9
    return None


def read(con, n, now, log=print, state=lambda m: "wait"):
    """Reads waiting transactions, newest first (a first price reading cannot wait, an old gap can). Returns how many
    new graduations were noted. state(migration): what a new one is written down as (vlastiti: 'izvan' outside the
    sample)."""
    got, done = [], []
    for sig, ts, tries in con.execute("SELECT sig, ts, tries FROM own_sig WHERE next_ts <= ? ORDER BY ts DESC LIMIT 60",
                                      (int(now),)).fetchall():
        if not n.room():
            break
        tx = n.call("getTransaction", [sig, K.TX_OPTS])
        if tx is None:
            if tries + 1 >= TX_TRIES:
                _hole(con, K._day(ts))
                con.execute("DELETE FROM own_sig WHERE sig=?", (sig,))
                log(f"graduations: a transaction of {K._day(ts)} could not be read after {TX_TRIES} tries")
            else:
                con.execute("UPDATE own_sig SET tries = tries + 1, next_ts = ? WHERE sig=?",
                            (int(now + min(3600, 30 * 2 ** tries)), sig))
            continue
        m = K.migration(tx)
        if m:
            got.append(dict(m, sig=sig, sol=_sol(tx, m["pool"])))
        done.append((sig,))
    con.commit()
    try:
        ok = K._verified(n, got) if got else []
    except K._Stop:
        return 0          # not checked: their signatures stay, the next pass reads them again
    new = 0
    for m in ok:
        new += con.execute("INSERT OR IGNORE INTO own_new VALUES (?,?,?,?,?,?,?,0,0)",
                           (m["pool"], m["token"], m["sig"], m["created_ts"], int(now), m["sol"],
                            state(m) if m["token"].endswith(SUFFIX) else "other")).rowcount
    con.executemany("DELETE FROM own_sig WHERE sig=?", done)
    con.commit()
    return new


def days(con, now):
    """The measured migrations of every whole day read without a hole (capture_days 'migr', as kohorta counts them)."""
    day0, today = store.kv_get(con, "chain:day0"), K._day(now)
    if not day0:
        return
    waiting = con.execute("SELECT MIN(ts) FROM own_sig").fetchone()[0]
    done = store.kv_get(con, "chain:counted", day0)
    t = K._bounds(done)[1]
    last = K._day(_last(con).get("ts") or 0)
    while K._day(t) < min(today, last) and (waiting is None or waiting >= t + 86400):
        d = K._day(t)
        if not store.kv_get(con, "chain:hole:" + d):
            n = con.execute("SELECT COUNT(DISTINCT token) FROM own_new WHERE created_ts >= ? AND created_ts < ?",
                            (t, t + 86400)).fetchone()[0]
            K._put_count(con, d, "migr", n, now)
        store.kv_set(con, "chain:counted", d)
        t += 86400
