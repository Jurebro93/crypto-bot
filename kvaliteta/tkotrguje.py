"""Who trades a token (25.12., vlasnik: "koliko je od volumena organsko, a koliko su botovi", "može li se bot prepoznati ...
ili tko je dugoročni holder"). Two separate measurements that are NEVER added together:

  A ordinary people   Jupiter's own estimate, from the answers the collector already receives (veliki/provjera.prolaz):
                      both sides, buy and sell. No request of its own. The rest is not "bots": arbitrage and market
                      making exist on healthy tokens too.
  B wallet groups     bot / active trader / occasional buyer / long-term holder, from trades we already store
                      (insajderi.db i2_trades), only for the last price jump we read and only when what we read covers
                      enough of that jump's volume. Shares are of the WHOLE volume; what we did not read or could not
                      place is "ne znamo", and nothing is extrapolated.

Unknown is unknown: a field Jupiter leaves out is NULL, never 0. A bot can be proven from partial data (a hole in the
reading only makes a wallet look slower); the other three groups need the wallet's whole recent history, else "ne znamo".
A trade made and undone inside one transaction (arbitrage) is not in i2_trades at all: the unread part may never be
called people. Not recognised here: a copy bot at a human pace, one person with many wallets.

tkotrguje.db (TKOTRGUJE_DB, else DATA_DIR, else the repo folder), no wallet address in it, nothing is deleted:
    jup   (mint, UTC day): the day's last complete reading of the sliding 24 h (popis=1: a checked token of the list)
    skok  (jump, version): the coverage, the shares, or the reason why nothing is shown
    kv    the last pass
Two writers of different tables: the collector (jup, waits CEKA_S at most) and the daily job below (skok, kv).

The numbers in PRAG are first guesses until the server's log has shown what they do; they never appear in a text a user
reads. NOTHING that decides about a trade (demo or real), a follow list or a switch may read this file or its database:
tests/test_tkotrguje_offline.py scans the repository. No network, no paid call.

    python3 kvaliteta/tkotrguje.py prolaz    the daily job (run_sched.py, 06:40 Zagreb)
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import math
import os
import sqlite3
import statistics
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "tkotrguje: "
D, H = 86400, 3600
VERZIJA = 1
CEKA_S = 0.3

BOT, AKTIVNI, POVREMENI, DUGOROCNI = "bot", "aktivni", "povremeni", "dugorocni"
NE_ZNAMO, NIJE_OSOBA = "ne_znamo", "nije_osoba"
SKUPINE = (BOT, AKTIVNI, POVREMENI, DUGOROCNI)

PRAG = {
    # A
    "svjeze_h": 24, "prosjek_d": 7, "prosjek_min": 4, "min_vol": 10_000.0, "min_usporedba": 15,
    # B, the groups
    "bot_dnevno": 100, "bot_dana": 5, "san_h": 4, "san_dana": 3, "san_dnevno": 30,
    "krug_s": 30, "krug_tol": 0.05, "krug_n": 5, "krug_dana": 2, "krug_udio": 0.5,
    "povijest_d": 30, "drzi_d": 60, "prodao_max": 0.25, "aktivan_dnevno": 3, "aktivan_dana": 15,
    # B, the coverage
    "skok_max_d": 30, "min_sati": 3, "sitno_do_h": 6, "pokriveno": 0.60, "previse": 1.15, "min_tradeova": 200,
    "min_novcanika": 30, "razvrstano": 0.30, "svijece_h": 12, "jup_h": 48,
    # the job
    "tokena": 40, "novcanika": 20_000, "rok_s": 60,
}
# why B shows nothing; the first two are tried again the next day
PONOVI = ("bez_svijeca", "bez_faktora")

JUP = ("kup", "prod", "okup", "oprod", "tx", "trg", "okupci")
SCHEMA = """
CREATE TABLE IF NOT EXISTS jup (mint TEXT, dan TEXT, ts INTEGER, popis INTEGER, kup REAL, prod REAL, okup REAL, oprod REAL,
    tx INTEGER, trg INTEGER, okupci INTEGER, PRIMARY KEY (mint, dan)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS jup_dan ON jup (dan);
CREATE TABLE IF NOT EXISTS skok (eid TEXT, verzija INTEGER, mint TEXT, ts INTEGER, od INTEGER, do INTEGER, pokrivenost REAL,
    faktor REAL, n_tx INTEGER, n_nov INTEGER, razvrstano REAL, udjeli TEXT, razlog TEXT, PRIMARY KEY (eid, verzija));
CREATE INDEX IF NOT EXISTS skok_mint ON skok (mint, do);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


def _f(x):
    try:
        x = float(x) if x is not None else None
    except (TypeError, ValueError):
        return None
    return x if x is not None and math.isfinite(x) and x >= 0 else None


def _dan(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()


def db_path():
    if os.environ.get("TKOTRGUJE_DB"):
        return os.environ["TKOTRGUJE_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "tkotrguje.db")


def connect(path=None, timeout=30):
    con = sqlite3.connect(path or db_path(), timeout=timeout)
    con.executescript(SCHEMA)
    return con


def _ro(path, timeout=5):
    """A read-only connection, or None for a missing or empty file. One that can not be read raises on the first query."""
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)


def _q(con, sql, args=()):
    """Rows, [] without the database or the table; a locked or damaged source raises ("busy" is not "no data")."""
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError as e:
        if "no such" in str(e):
            return []
        raise


# ---------- A: ordinary people, Jupiter's estimate --------------------------------------------------------------------------

def iz_jupitera(t):
    """The raw numbers of one token of Jupiter's answer; a field that is not there stays None."""
    s = t.get("stats24h")
    s = s if isinstance(s, dict) else {}
    kupnji, prodaja = _f(s.get("numBuys")), _f(s.get("numSells"))
    return {"kup": _f(s.get("buyVolume")), "prod": _f(s.get("sellVolume")), "okup": _f(s.get("buyOrganicVolume")),
            "oprod": _f(s.get("sellOrganicVolume")), "tx": None if kupnji is None or prodaja is None else kupnji + prodaja,
            "trg": _f(s.get("numTraders")), "okupci": _f(s.get("numOrganicBuyers"))}


def potpun(r):
    return all(r.get(k) is not None for k in JUP[:4]) and r["kup"] + r["prod"] > 0


def upisi_jupiter(redci, now, path=None, log=print):
    """redci: [(mint, iz_jupitera(), on the list?)]. One row a token and UTC day, the last reading wins, but an incomplete one never
    replaces a complete one. Called by the collector after its own commit: never raises and never holds it up."""
    if not redci:
        return 0
    con = None
    try:
        con = connect(path, CEKA_S)
        dan, n = _dan(now), 0
        cijeli = {m for (m,) in con.execute("SELECT mint FROM jup WHERE dan=? AND kup IS NOT NULL AND prod IS NOT NULL AND okup IS NOT "
                                            "NULL AND oprod IS NOT NULL", (dan,))}
        for m, r, popis in redci:
            if m in cijeli and not potpun(r):
                continue
            con.execute("INSERT OR REPLACE INTO jup VALUES (?,?,?,?,?,?,?,?,?,?,?)", (m, dan, int(now), int(bool(popis)), *(r[k] for k in JUP)))
            n += 1
        con.commit()
        return n
    except (sqlite3.Error, OSError, KeyError, TypeError) as e:
        log(f"{PREFIX}Jupiterov udio nije zapisan ({type(e).__name__}: {e})"[:200])
        return 0
    finally:
        if con is not None:
            con.close()


def obicni(redci, now):
    """redci: the token's rows [{ts, kup, prod, okup, oprod}] of the last days. {"udio", "dana" (0 = the last 24 h only),
    "malo": too little trading for an estimate} or None. The pooled share: all ordinary volume over all volume, so one
    quiet day does not weigh as much as a busy one."""
    r = sorted((x for x in redci if potpun(x) and 0 <= now - x["ts"] + H <= PRAG["prosjek_d"] * D + H), key=lambda x: x["ts"])
    if not r or now - r[-1]["ts"] > PRAG["svjeze_h"] * H:
        return None
    if r[-1]["kup"] + r[-1]["prod"] < PRAG["min_vol"]:
        return {"udio": None, "dana": 0, "malo": True}
    dana = len(r) if len(r) >= PRAG["prosjek_min"] else 0
    r = r if dana else r[-1:]
    sve = sum(x["kup"] + x["prod"] for x in r)
    return {"udio": min(1.0, sum(x["okup"] + x["oprod"] for x in r) / sve), "dana": dana, "malo": False}


def citaj(now=None, path=None):
    """{"red": {mint: obicni()}, "sredina": the middle of the list's shares or None, "granice": (lower, upper third) or
    None}. Never raises; without the database everything is empty."""
    now = now or time.time()
    out = {"red": {}, "sredina": None, "granice": None}
    con = None
    try:
        con = _ro(path or db_path(), 2)
        po, popis = collections.defaultdict(list), {}
        for m, ts, p, a, b, c, d in _q(con, "SELECT mint, ts, popis, kup, prod, okup, oprod FROM jup WHERE dan >= ? ORDER BY ts",
                                       (_dan(now - PRAG["prosjek_d"] * D),)):
            po[m].append({"ts": ts, "kup": a, "prod": b, "okup": c, "oprod": d})
            popis[m] = p
    except (sqlite3.Error, OSError):
        return out
    finally:
        if con is not None:
            con.close()
    for m, r in po.items():
        o = obicni(r, now)
        if o:
            out["red"][m] = o
    u = sorted(o["udio"] for m, o in out["red"].items() if popis[m] and o["udio"] is not None)
    if len(u) >= PRAG["min_usporedba"]:
        out["sredina"], out["granice"] = statistics.median(u), tuple(statistics.quantiles(u, n=3))
    return out


def mjesto(udio, granice):
    """"manje" / "slicno" / "vise" than most of the list; None without a comparison."""
    if udio is None or not granice:
        return None
    return "manje" if udio < granice[0] else "vise" if udio > granice[1] else "slicno"


# ---------- B: the groups (pure) --------------------------------------------------------------------------------------------

def _tempo(tr, k):
    """At least so many trades a day on so many different days."""
    return sum(n >= PRAG["bot_dnevno"] * k for n in collections.Counter(t // D for t in tr).values()) >= PRAG["bot_dana"]


def _bez_sna(tr, k):
    """Three times 24 h in a row without a pause long enough to sleep, busy in each of them. A hole in the reading only makes a
    pause longer, so it can hide a bot but never make one."""
    n, od = len(tr), 0
    for i in range(1, n + 1):
        if i < n and tr[i] - tr[i - 1] < PRAG["san_h"] * H:
            continue
        for a in range(od, i):
            if tr[i - 1] - tr[a] < PRAG["san_dana"] * D:
                break
            rub = [bisect.bisect_left(tr, tr[a] + d * D, a, i) for d in range(PRAG["san_dana"] + 1)]
            if min(y - x for x, y in zip(rub, rub[1:])) >= PRAG["san_dnevno"] * k:
                return True
        od = i
    return False


def _krug(redci, k):
    """Buys and sells the same amount of the same token within seconds, again and again: most of what it does."""
    po = collections.defaultdict(list)
    for ts, _sig, mint, side, tok in redci:
        if tok:
            po[mint].append((ts, side != "buy", tok))
    n, dani = 0, set()
    for r in po.values():
        r.sort()
        uzeto = set()
        for i, (ts, prodaja, a) in enumerate(r):
            if prodaja:
                continue
            for j in range(i + 1, len(r)):
                if r[j][0] - ts > PRAG["krug_s"]:
                    break
                if r[j][1] and j not in uzeto and abs(r[j][2] - a) <= PRAG["krug_tol"] * a:
                    uzeto.add(j)
                    n += 1
                    dani.add(ts // D)
                    break
    return n >= PRAG["krug_n"] * k and len(dani) >= PRAG["krug_dana"] and 2 * n >= PRAG["krug_udio"] * len(redci)


def bot(x, k=1.0):
    """Which rule proves the wallet is a bot, or None. True for every token, whatever part of its trades we hold."""
    tr = sorted({(sig, ts) for ts, sig, *_r in x["redci"]}, key=lambda y: y[1])
    tr = [ts for _s, ts in tr]
    s = x.get("stats") or {}
    if (s.get("trades_per_day") or 0) >= PRAG["bot_dnevno"] * k and (s.get("history_days") or 0) >= PRAG["bot_dana"] or _tempo(tr, k):
        return "tempo"
    if _bez_sna(tr, k):
        return "san"
    if _krug(x["redci"], k):
        return "krug"
    return "mev" if "mev" in (x.get("oznake") or ()) else None


def skupina(x, mint, od, do, k=1.0):
    """(group, why) of one wallet in the jump [od, do] of mint. x: {"redci": [(ts, sig, mint, side, tokens)] every trade
    we hold, one per (sig, mint); "wt": the times of its own read history; "prijenosi": [(ts, mint, tokens)], + received, - sent away;
    "stats", "oznake", "od", "do": the read history's span; "drzi": (first inflow, amount) of mint as a top holder;
    "osoba": False for an exchange, a pool, a program or a relayer}. k scales the limits (the log's sensitivity line)."""
    if not x.get("osoba", True):
        return NIJE_OSOBA, None
    b = bot(x, k)
    if b:
        return BOT, b
    kraj = min(x.get("do") or 0, do)
    if not x.get("od") or not x.get("do") or x["od"] > kraj - PRAG["povijest_d"] * D or kraj < od - PRAG["povijest_d"] * D:
        return NE_ZNAMO, "povijest"
    from wallets.povijest import newest_block
    if newest_block(x.get("wt") or [])[1]:
        return NE_ZNAMO, "rupa"
    moji = [r for r in x["redci"] if r[2] == mint and r[0] <= do]
    kupio = sum(r[4] or 0 for r in moji if r[3] == "buy")
    otislo = (sum(r[4] or 0 for r in moji if r[3] != "buy")
              + sum(-t for ts, m, t in x.get("prijenosi") or () if m == mint and t < 0 and ts <= do))
    dobio = any(m == mint and t > 0 and ts <= do for ts, m, t in x.get("prijenosi") or ())
    if dobio and not kupio:
        return NE_ZNAMO, "poklon"                       # given, not bought: neither a holder nor a buyer
    prva = min((r[0] for r in moji if r[3] == "buy"), default=None)
    granica = od - PRAG["drzi_d"] * D * k
    prvi_ulaz, drzi = x.get("drzi") or (None, None)
    if prva is not None and prva <= granica and otislo < PRAG["prodao_max"] * kupio:
        return DUGOROCNI, None
    if prvi_ulaz and prvi_ulaz <= granica and drzi and otislo < PRAG["prodao_max"] * (drzi + otislo):
        return DUGOROCNI, None
    zadnji = {(r[1], r[0]) for r in x["redci"] if kraj - PRAG["povijest_d"] * D < r[0] <= kraj}
    if (len(zadnji) >= PRAG["aktivan_dnevno"] * k * PRAG["povijest_d"]
            or len({ts // D for _s, ts in zadnji}) >= PRAG["aktivan_dana"] * k):
        return AKTIVNI, None
    return POVREMENI, None


# ---------- B: the coverage (pure) ------------------------------------------------------------------------------------------

def prozor(t0, kraj):
    """(first bar, end, bar length) of the whole bars inside the jump, or None when it is too short."""
    step = 900 if kraj - t0 < PRAG["sitno_do_h"] * H else H
    a, b = -(-t0 // step) * step, kraj // step * step
    return (a, b, step) if b - a >= PRAG["min_sati"] * H else None


def pokrivenost(trgovine, svijece, w, faktor):
    """How much of the jump's volume we read. trgovine: [(ts, wallet, tokens)]; svijece: {ts: (h, l, c, v)} of ONE pool;
    faktor: all pools against that one (>= 1), without it the coverage would look better than it is. The dollars of a trade
    come from its bar's typical price. {"udio", "ukupno", "usd": {wallet: dollars}, "n", "razlog"}."""
    a, b, step = w
    out = {"udio": None, "ukupno": None, "usd": {}, "n": 0, "razlog": None}
    if any(t not in svijece or svijece[t][3] is None or not svijece[t][2] for t in range(a, b, step)):
        return dict(out, razlog="bez_svijeca")
    if not faktor:
        return dict(out, razlog="bez_faktora")
    usd, n = collections.defaultdict(float), 0
    for ts, wal, tok in trgovine:
        if a <= ts < b and tok:
            h, l, c, _v = svijece[ts // step * step]   # noqa: E741
            usd[wal] += tok * ((h or c) + (l or c) + c) / 3
            n += 1
    ukupno = sum(svijece[t][3] for t in range(a, b, step)) * max(1.0, faktor)
    if ukupno <= 0:
        return dict(out, razlog="bez_svijeca")
    u = sum(usd.values()) / ukupno
    raz = ("ne_slaze" if u > PRAG["previse"] else "malo_procitano" if u < PRAG["pokriveno"] else "malo_tradeova" if n < PRAG["min_tradeova"]
           else "malo_novcanika" if len(usd) < PRAG["min_novcanika"] else None)
    return {"udio": u, "ukupno": ukupno, "usd": dict(usd), "n": n, "razlog": raz}


def udjeli(p, skupine):
    """Each group's share of the WHOLE volume; the rest, read or not, is "ne znamo". Together 1."""
    sve = max(p["ukupno"], sum(p["usd"].values()))
    out = dict.fromkeys((*SKUPINE, NIJE_OSOBA), 0.0)
    for w, x in p["usd"].items():
        if skupine[w] in out:
            out[skupine[w]] += x / sve
    out[NE_ZNAMO] = max(0.0, 1 - sum(out.values()))
    return {k: round(v, 4) for k, v in out.items()}


# ---------- B: the daily job ------------------------------------------------------------------------------------------------

def putevi():
    from holderi import store as hstore
    from ui import midcaplist
    from wallets import store as wstore
    p = midcaplist.paths()
    p.update(holderi=hstore.db_path(), wallets=os.environ.get("WALLET_DB") or wstore.DB, hype=os.environ.get("HYPE_DB") or os.path.join(ROOT, "hype.db"))
    return p


class Rok(Exception):
    """The time of this pass is used up."""


class Izvori:
    """The databases of one pass, read-only, and what is known about a wallet for every token."""

    def __init__(self, p, now, kraj):
        self.now, self.kraj = int(now), kraj
        self.con = {k: _ro(p.get(k)) for k in ("midcap", "insajderi", "wallets", "hype", "holderi")}
        self.zna, self.nisu, self.hype = {}, set(), None

    def close(self):
        for c in self.con.values():
            if c is not None:
                c.close()

    def _rok(self):
        if time.monotonic() > self.kraj:
            raise Rok

    def dogadjaji(self, mints):
        """The newest long enough jump of each token that was read in depth to its end."""
        from insajderi.store import FETCH_DEPTH
        out = {}
        for eid, m, t0, end in _q(self.con["insajderi"], "SELECT e.eid, e.token, e.t0, e.win_end FROM i2_events e JOIN i2_cover c ON c.eid=e.eid "
                                  "WHERE c.depth >= ? AND e.win_end BETWEEN ? AND ? ORDER BY e.win_end DESC",
                                  (FETCH_DEPTH, self.now - PRAG["skok_max_d"] * D, self.now)):
            w = prozor(int(t0), int(end)) if m in mints and m not in out and t0 else None
            if w:
                out[m] = (eid, w)
        return out

    def svijece(self, m, w):
        return {t: r for t, *r in _q(self.con["midcap"], f"SELECT ts, h, l, c, v FROM {'c15' if w[2] == 900 else 'c1h'} WHERE token=? AND ts >= ? "
                                     "AND ts < ?", (m, w[0], w[1]))}

    def faktor(self, m, jup):
        """All pools against the one whose candles we hold, over the newest whole day of candles. None = not known."""
        r = _q(self.con["midcap"], "SELECT ts, v FROM c1h WHERE token=? ORDER BY ts DESC LIMIT 24", (m,))
        if not jup or self.now - jup[0] > PRAG["jup_h"] * H or len(r) < 24 or r[0][0] - r[-1][0] > 26 * H \
                or abs(jup[0] - r[0][0]) > PRAG["svijece_h"] * H:
            return None
        v = sum(x or 0 for _t, x in r)
        return max(1.0, jup[1] / v) if v > 0 else None

    def trgovine(self, m, w):
        return _q(self.con["insajderi"], "SELECT ts, wallet, tokens, payer FROM i2_trades WHERE mint=? AND ts >= ? AND ts < ? AND sol > 0", (m, w[0], w[1]))

    def nije_osoba(self, m, p):
        from holderi import burze
        from kol import groupdisc as gd
        if not self.nisu:
            self.nisu = set(burze.registry(p.get("holderi"), p.get("wallets"), fresh=True))
        lp = {a for (a,) in _q(self.con["holderi"], "SELECT DISTINCT owner FROM snap WHERE mint=? AND cls IN ('lp', 'burn', 'exchange')", (m,))}
        return self.nisu | lp | gd.relayers((r[3], r[1]) for r in self.trg)

    def novcanici(self, ws, mint):
        """{wallet: x of skupina()} without the wallets already known as bots."""
        out = {}
        ws = [w for w in ws if self.zna.get(w) is None]
        if self.hype is None:                       # no index by wallet there: once, all of it (14 days of followed wallets)
            self.hype = collections.defaultdict(list)
            for w, ts, sig, m, side in _q(self.con["hype"], "SELECT wallet, ts, sig, mint, side FROM chain_trades"):
                self.hype[w].append((ts, sig, m, side, None))
        for i in range(0, len(ws), 400):
            self._rok()
            dio = ws[i:i + 400]
            u = ",".join("?" * len(dio))
            r = {w: {"po": {}, "wt": [], "prijenosi": [], "stats": {}, "oznake": (), "od": None, "do": None, "drzi": None} for w in dio}
            noga = collections.defaultdict(list)
            for w, ts, sig, m, tok, kind in _q(self.con["wallets"], f"SELECT wallet, ts, sig, mint, tokens, kind FROM wallet_trades WHERE wallet IN ({u})", dio):
                if ts:
                    noga[(w, sig)].append((ts, m, tok or 0, kind))
            for (w, sig), redci in noga.items():
                # one token paid with another is stored as two transfers of one transaction: it is a trade
                zamjena = any(t > 0 for _a, _m, t, _k in redci) and any(t < 0 for _a, _m, t, _k in redci)
                for ts, m, tok, kind in redci:
                    if kind in ("buy", "sell") or zamjena:
                        r[w]["po"][(sig, m)] = (ts, sig, m, "buy" if tok > 0 else "sell", abs(tok))
                        r[w]["wt"].append(ts)
                    else:
                        r[w]["prijenosi"].append((ts, m, tok))
            for w, ts, sig, m, side, tok in _q(self.con["insajderi"], f"SELECT wallet, ts, sig, mint, side, tokens FROM i2_trades WHERE wallet IN ({u}) AND sol > 0", dio):
                r[w]["po"].setdefault((sig, m), (ts, sig, m, side, tok))
            for w, st, lab, a, b in _q(self.con["wallets"], f"SELECT wallet, stats, labels, history_from, last_tx_ts FROM wallets WHERE wallet IN ({u})", dio):
                try:
                    s, l = json.loads(st or "{}") or {}, json.loads(lab or "[]") or []   # noqa: E741
                except ValueError:
                    s, l = {}, []   # noqa: E741
                r[w].update(stats=s, oznake=l, od=a, do=b)
            for w, a, kol in _q(self.con["holderi"], f"SELECT wallet, first_ts, amount FROM holder_pos WHERE mint=? AND wallet IN ({u})", [mint, *dio]):
                r[w]["drzi"] = (a, kol)
            for w, x in r.items():
                for t in self.hype.get(w, ()):
                    if t[0]:
                        x["po"].setdefault((t[1], t[2]), t)
                x["redci"] = list(x.pop("po").values())
                out[w] = x
        return out


def prolaz(now=None, path=None, p=None, log=print, rok_s=None):
    """The daily job: the newest jump of each listed token, once per jump and version. A source that is locked or can not be read stops
    the pass; what was finished before stays. True when it came to its end."""
    from ui import midcaplist
    t_poc = time.monotonic()
    now, p = int(now or time.time()), p or putevi()
    con = iz = None
    broj, tko, zasto = collections.Counter(), collections.Counter(), collections.Counter()
    osj, prikaz, ok = [0, 0, 0], 0, True
    try:
        con = connect(path)
        lista = [t["mint"] for t in midcaplist.load(now, p)["tokens"] if t.get("tier") in ("15", "2")]
        _log_a(con, now, log)
        gotovo = {e for e, r in con.execute("SELECT eid, razlog FROM skok WHERE verzija=?", (VERZIJA,)) if r not in PONOVI}
        jup = {}
        for m, ts, a, b in con.execute("SELECT mint, ts, kup, prod FROM jup WHERE kup IS NOT NULL AND prod IS NOT NULL ORDER BY ts"):
            jup[m] = (ts, a + b)
        iz = Izvori(p, now, t_poc + (rok_s or PRAG["rok_s"]))
        red = [(m, *x) for m, x in iz.dogadjaji(set(lista)).items() if x[0] not in gotovo]
        red.sort(key=lambda x: -x[2][1])
        nov = 0
        for m, eid, w in red[:PRAG["tokena"]]:
            iz._rok()
            iz.trg = iz.trgovine(m, w)
            f = iz.faktor(m, jup.get(m))
            pk = pokrivenost([r[:3] for r in iz.trg], iz.svijece(m, w), w, f)
            razlog, ud, razvrstano = pk["razlog"], None, None
            u = pk["udio"]
            broj["bez" if u is None else "previse" if u > PRAG["previse"] else "malo" if u < 0.2 else "pola" if u < PRAG["pokriveno"] else "dovoljno"] += 1
            if pk["usd"]:
                nov += len(pk["usd"])
                if nov > PRAG["novcanika"]:
                    raise Rok
                nisu, x = iz.nije_osoba(m, p), iz.novcanici(list(pk["usd"]), m)
                sk = {}
                for wal in pk["usd"]:
                    if wal in nisu:
                        sk[wal], z = NIJE_OSOBA, None
                    elif wal in iz.zna:
                        sk[wal], z = BOT, iz.zna[wal]
                    else:
                        sk[wal], z = skupina(x[wal], m, w[0], w[1])
                        if sk[wal] == BOT:
                            iz.zna[wal] = z
                        if sk[wal] in SKUPINE:
                            osj[0] += 1
                            osj[1] += skupina(x[wal], m, w[0], w[1], 0.5)[0] != sk[wal]
                            osj[2] += skupina(x[wal], m, w[0], w[1], 2.0)[0] != sk[wal]
                    tko[sk[wal]] += 1
                    if z:
                        zasto[z] += 1
                ud = udjeli(pk, sk)
                razvrstano = round(sum(ud[k] for k in SKUPINE), 4)      # an exchange or a pool is no answer to "who"
                if razlog is None and razvrstano < PRAG["razvrstano"]:
                    razlog = "malo_razvrstano"
            con.execute("INSERT OR REPLACE INTO skok VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (eid, VERZIJA, m, now, w[0], w[1], u, f, pk["n"], len(pk["usd"]), razvrstano, json.dumps(ud) if ud else None, razlog))
            con.commit()
            prikaz += razlog is None
        if len(red) > PRAG["tokena"]:
            log(f"{PREFIX}još {len(red) - PRAG['tokena']} skokova čeka idući prolaz")
        con.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji', ?)", (str(now),))
        con.commit()
    except Rok:
        log(f"{PREFIX}vrijeme prolaza je potrošeno, ostalo sutra")
    except (sqlite3.Error, OSError) as e:
        log(f"{PREFIX}prolaz prekinut, izvor se ne može pročitati ({type(e).__name__}: {e})"[:200])
        ok = False
    finally:
        for c in (iz, con):
            if c is not None:
                c.close()
    log(f"{PREFIX}skokovi: {sum(broj.values())}, pročitano ispod 20 % {broj['malo']}, 20-60 % {broj['pola']}, dovoljno {broj['dovoljno']}, ne slaže se "
        f"{broj['previse']}, bez svijeća ili faktora {broj['bez']}")
    log(f"{PREFIX}novčanika {sum(tko.values())}: bot {tko[BOT]} (tempo {zasto['tempo']}, san {zasto['san']}, krug {zasto['krug']}, mev {zasto['mev']}), "
        f"aktivni {tko[AKTIVNI]}, povremeni {tko[POVREMENI]}, dugoročni {tko[DUGOROCNI]}, ne znamo {tko[NE_ZNAMO]} (povijest {zasto['povijest']}, "
        f"rupa {zasto['rupa']}, poklon {zasto['poklon']}), nije osoba {tko[NIJE_OSOBA]}")
    if osj[0]:
        log(f"{PREFIX}osjetljivost: pragovi x0,5 / x2 mijenjaju skupinu za {100 * osj[1] / osj[0]:.0f} % / {100 * osj[2] / osj[0]:.0f} % razvrstanih")
    log(f"{PREFIX}novih za prikaz {prikaz}, trajalo {time.monotonic() - t_poc:.1f} s")
    return ok


def _log_a(con, now, log):
    r = con.execute("SELECT COUNT(*), SUM(okup IS NULL), SUM(oprod IS NULL), SUM(okupci IS NULL) FROM jup WHERE ts > ?", (now - D,)).fetchone()
    log(f"{PREFIX}Jupiter: {r[0]} tokena u 24 h, bez polja kupnje {r[1] or 0}, prodaje {r[2] or 0}, kupaca {r[3] or 0}")
    popis = {m for (m,) in con.execute("SELECT mint FROM jup WHERE ts > ? AND popis=1", (now - D,))}
    u = sorted(100 * (a + b) / (c + d) for m, a, b, c, d in con.execute(
        "SELECT mint, okup, oprod, kup, prod FROM jup WHERE ts > ? AND okup IS NOT NULL AND oprod IS NOT NULL AND kup + prod >= ?",
        (now - D, PRAG["min_vol"])) if m in popis)
    if len(u) >= 4:
        q = statistics.quantiles(u, n=4)
        log(f"{PREFIX}popis {len(u)}: udio običnih medijan {q[1]:.1f} %, p25 {q[0]:.1f}, p75 {q[2]:.1f}; dana povijesti "
            f"{con.execute('SELECT COUNT(DISTINCT dan) FROM jup').fetchone()[0]}")


def citaj_skok(mint, now=None, path=None):
    """The newest jump of the token that may be shown: {"od", "do", "pokrivenost", "udjeli"} or None. Never raises."""
    con = None
    try:
        con = _ro(path or db_path(), 2)
        r = _q(con, "SELECT od, do, pokrivenost, udjeli FROM skok WHERE mint=? AND verzija=? AND razlog IS NULL AND do >= ? ORDER BY do DESC LIMIT 1",
               (mint, VERZIJA, int((now or time.time()) - PRAG["skok_max_d"] * D)))
        return dict(zip(("od", "do", "pokrivenost", "udjeli"), (*r[0][:3], json.loads(r[0][3])))) if r else None
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return None
    finally:
        if con is not None:
            con.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tko trguje tokenom: skupine novčanika u zadnjem skoku. Samo naše baze, bez mreže.")
    ap.add_subparsers(dest="cmd", required=True).add_parser("prolaz")
    ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    return 0 if prolaz() else 1


if __name__ == "__main__":
    sys.exit(main())
