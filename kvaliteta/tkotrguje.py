"""Who trades a token (25.12., vlasnik: "koliko je od volumena organsko, a koliko su botovi", "može li se bot prepoznati ...
ili tko je dugoročni holder"). Two separate measurements that are NEVER added together:

  A ordinary people   Jupiter's own estimate, from the answers the collector already receives (veliki/provjera.prolaz):
                      both sides, buy and sell. No request of its own. The rest is not "bots": arbitrage and market
                      making exist on healthy tokens too.
  B wallet groups     bot / active trader / occasional buyer / long-term holder, from trades we already store
                      (insajderi.db i2_trades), only for the last price jump we read and only when what we read covers
                      enough of that jump's volume. Shares are of the WHOLE volume; what we did not read or could not
                      place is "ne znamo", and nothing is extrapolated.

Unknown is unknown: a field Jupiter leaves out is NULL, never 0, and a trade without an amount is not a trade of 0. A pace
no person keeps can be proven from partial data (a hole in the reading only makes a wallet look slower); "most of what it
does is a quick round trip" can not, nor can the other three groups: they need the wallet's own history, read from before
the holder limit up to the jump, else "ne znamo". A holder is judged by what it still held from before that limit.
A trade made and undone inside one transaction (arbitrage) is not in i2_trades at all: the unread part may never be
called people. Not recognised here: a copy bot at a human pace, one person with many wallets.

tkotrguje.db (TKOTRGUJE_DB, else DATA_DIR, else the repo folder), no wallet address in it, nothing is deleted:
    jup   (mint, UTC day): the day's last complete reading of the sliding 24 h (popis=1: a checked token of the list; bez = when
          Jupiter answered later that day without the fields)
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
import heapq
import json
import math
import os
import resource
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
CEKA_S = 0.3          # the collector
CEKA_STR_S = 0.2      # a page

BOT, AKTIVNI, POVREMENI, DUGOROCNI = "bot", "aktivni", "povremeni", "dugorocni"
NE_ZNAMO, NIJE_OSOBA = "ne_znamo", "nije_osoba"
SKUPINE = (BOT, AKTIVNI, POVREMENI, DUGOROCNI)

PRAG = {
    # A
    "svjeze_h": 24, "prosjek_d": 7, "prosjek_min": 4, "min_vol": 10_000.0, "min_usporedba": 15,
    # B, the groups
    "bot_dnevno": 100, "bot_dana": 5, "san_h": 4, "san_dana": 3, "san_dnevno": 30,
    "krug_s": 30, "krug_tol": 0.05, "krug_n": 5, "krug_dana": 2, "krug_udio": 0.5,
    "krug_sigurno": 30,
    "povijest_d": 60, "drzi_d": 60, "prodao_max": 0.5, "manjak": 0.01, "prozor_d": 30, "aktivan_dnevno": 3, "aktivan_dana": 15,
    # B, the coverage
    "skok_max_d": 30, "min_sati": 3, "sitno_do_h": 6, "pokriveno": 0.60, "previse": 1.15, "min_tradeova": 200,
    "min_novcanika": 30, "razvrstano": 0.30, "svijece_h": 6, "jup_h": 60,
    # the job; rok_s 60 -> 300 on 26.12.: on the server's cold disk the first night finished 3 jumps in 60 s
    "tokena": 40, "novcanika": 20_000, "rok_s": 300, "hype_udio": 0.25, "skup": 100,
}
# why B shows nothing, tried again the next day: a source was missing, the wallets' histories are often read only days after
# the jump, or the pass ran out of time in the middle of this one (that one goes last)
VRIJEME = "vrijeme"
PONOVI = ("bez_svijeca", "bez_faktora", "malo_razvrstano", VRIJEME)

JUP = ("kup", "prod", "okup", "oprod", "tx", "trg", "okupci")
SCHEMA = """
CREATE TABLE IF NOT EXISTS jup (mint TEXT, dan TEXT, ts INTEGER, popis INTEGER, kup REAL, prod REAL, okup REAL, oprod REAL,
    tx INTEGER, trg INTEGER, okupci INTEGER, bez INTEGER, PRIMARY KEY (mint, dan)) WITHOUT ROWID;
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


class Rok(Exception):
    """The time of this pass is used up."""


def _dan(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date().isoformat()


def db_path():
    if os.environ.get("TKOTRGUJE_DB"):
        return os.environ["TKOTRGUJE_DB"]
    data = os.environ.get("DATA_DIR")
    return os.path.join(data if data and os.path.isdir(data) else ROOT, "tkotrguje.db")


def connect(path=None, timeout=30):
    con = sqlite3.connect(path or db_path(), timeout=timeout)
    con.execute("PRAGMA journal_mode=WAL")      # a page never waits for the collector or the daily job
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
        if "interrupted" in str(e):     # Izvori: the time of the pass ran out inside this query
            raise Rok from None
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
    """redci: [(mint, iz_jupitera(), on the list?)]. One row a token and UTC day, the last reading wins; an incomplete one never
    replaces a complete one, but leaves its time beside it (bez): the older share is then no longer today's. Called by the collector after its own commit: never raises and never holds it up."""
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
                con.execute("UPDATE jup SET bez=? WHERE mint=? AND dan=?", (int(now), m, dan))
                continue
            con.execute("INSERT OR REPLACE INTO jup VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)", (m, dan, int(now), int(bool(popis)), *(r[k] for k in JUP)))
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
    """redci: the token's rows [{ts, kup, prod, okup, oprod, bez}] of the last days. {"udio", "dana" (how many of the last 7
    finished UTC days are in it, 0 = the last 24 h only), "malo": too little trading for an estimate} or None, also when
    Jupiter's newest answer about the token came without the fields.

    The share is pooled (all ordinary volume over all volume, so a quiet day does not weigh as much as a busy one) over
    finished days only: a reading is a sliding 24 h, so today's would repeat a part of yesterday's that changes by the hour.
    Two readings less than 24 h apart: the older one counts only for the part that is not in the newer one."""
    r = sorted((x for x in redci if x["ts"] <= now + H), key=lambda x: x["ts"])
    cijeli = [x for x in r if potpun(x)]
    if not cijeli or now - cijeli[-1]["ts"] > PRAG["svjeze_h"] * H or max(x.get("bez") or x["ts"] for x in r) > cijeli[-1]["ts"]:
        return None
    zadnji = cijeli[-1]
    if zadnji["kup"] + zadnji["prod"] < PRAG["min_vol"]:
        return {"udio": None, "dana": 0, "malo": True}
    dani = [x for x in cijeli if 1 <= now // D - x["ts"] // D <= PRAG["prosjek_d"]]
    dana = len(dani) if len(dani) >= PRAG["prosjek_min"] else 0
    dani = dani if dana else [zadnji]
    tez = [min(1.0, (b["ts"] - a["ts"]) / D) for a, b in zip(dani, dani[1:])] + [1.0]
    sve = sum(t * (x["kup"] + x["prod"]) for t, x in zip(tez, dani))
    if sve <= 0:
        return None
    return {"udio": min(1.0, sum(t * (x["okup"] + x["oprod"]) for t, x in zip(tez, dani)) / sve), "dana": dana, "malo": False}


def citaj(now=None, path=None):
    """{"red": {mint: obicni()}, "sredina": the middle of the list's shares or None, "granice": (lower, upper third) or
    None}. Never raises; without the database everything is empty."""
    now = now or time.time()
    out = {"red": {}, "sredina": None, "granice": None}
    con = None
    try:
        con = _ro(path or db_path(), CEKA_STR_S)
        po, popis = collections.defaultdict(list), {}
        for m, ts, p, a, b, c, d, bez in _q(con, "SELECT mint, ts, popis, kup, prod, okup, oprod, bez FROM jup WHERE dan >= ? ORDER BY ts",
                                            (_dan(now - PRAG["prosjek_d"] * D),)):
            po[m].append({"ts": ts, "kup": a, "prod": b, "okup": c, "oprod": d, "bez": bez})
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
        out["udjeli"] = u              # 27.12.: every share of the list, for a place on it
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


def _krug(redci):
    """(how many times, on how many days) it bought and sold the same amount of the same token within seconds."""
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
    return n, len(dani)


def _rupa(x):
    from wallets.povijest import newest_block
    return newest_block(x.get("wt") or [])[1]


def _krugovi(x, k):
    """Quick round trips again and again. "Most of what it does" is asked only of a stretch we read whole: of the trades
    around a jump alone it would make a bot of a person whose other trades we never saw. Without it only a number that no
    unread trade can explain away."""
    n, dana = _krug(x["redci"])
    if n < PRAG["krug_n"] * k or dana < PRAG["krug_dana"]:
        return False
    if n >= PRAG["krug_sigurno"] * k:
        return True
    a, b = x.get("od"), x.get("do")
    if not a or not b or b - a < PRAG["prozor_d"] * D or _rupa(x):
        return False
    r = [t for t in x["redci"] if a <= t[0] <= b]
    n, dana = _krug(r)
    return n >= PRAG["krug_n"] * k and dana >= PRAG["krug_dana"] and 2 * n >= PRAG["krug_udio"] * len(r)


def bot(x, k=1.0):
    """Which rule proves the wallet is a bot, or None. True for every token, whatever part of its trades we hold."""
    tr = sorted({(sig, ts) for ts, sig, *_r in x["redci"]}, key=lambda y: y[1])
    tr = [ts for _s, ts in tr]
    s = x.get("stats") or {}
    if (s.get("trades_per_day") or 0) >= PRAG["bot_dnevno"] * k and (s.get("history_days") or 0) >= PRAG["bot_dana"] or _tempo(tr, k):
        return "tempo"
    if _bez_sna(tr, k):
        return "san"
    if _krugovi(x, k):
        return "krug"
    return "mev" if "mev" in (x.get("oznake") or ()) else None


def _vlasnik(x, mint, od, do, granica):
    """(is it a long-term holder of mint, why we can not tell). What it held at the limit is followed trade by trade to the end
    of the jump. A holder still has most of it, that old part was most of what it held when the jump began, and in the jump
    it did not trade more than that part: dust bought long ago does not cover a new purchase."""
    a, b = x["od"], x["do"]
    tok = [(ts, t if side == "buy" else -(t or 0), "trgovina" if t else None) for ts, _sig, m, side, t in x["redci"] if m == mint and a <= ts <= do]
    if any(v is None for _ts, _t, v in tok):
        return False, "kolicina"                        # a trade we know of without its amount is not a trade of 0
    dosao = [(ts, t, "prijenos") for ts, m, t in x.get("prijenosi") or () if m == mint and t and a <= ts <= do]
    prvi, drzi, kada = x.get("drzi") or (None, None, None)
    stanje = dar = 0.0
    if prvi and prvi <= granica and drzi and kada and a <= kada <= b:
        # a top holder's amount at one moment, less everything that came and went until then: what it began with
        stanje = drzi - sum(t for ts, t, _v in tok + dosao if ts <= kada)
        if stanje < -PRAG["manjak"] * drzi:
            return False, "manjak"
        stanje = max(0.0, stanje)
    elif any(t > 0 for _ts, t, _v in dosao) and not any(t > 0 for _ts, t, _v in tok):
        return False, "poklon"                          # given, not bought: neither a holder nor a buyer
    na_granici = najmanje = pred_skok = sve_pred = None
    promet = 0.0
    red = {"skok": 0, "granica": 2}                     # in the same second: the jump's own trades come after its start, and buys before sells
    for ts, t, v in sorted([*tok, *dosao, (granica, 0.0, "granica"), (od, 0.0, "skok")], key=lambda y: (y[0], red.get(y[2], 1), y[1] < 0)):
        if v == "granica":
            na_granici = najmanje = stanje
        elif v == "skok":
            pred_skok, sve_pred = najmanje, stanje
        elif t > 0:
            if v == "trgovina":
                stanje += t
            else:
                dar += t
        else:
            iz_kupljenog = min(-t, stanje)              # what it bought goes first, then what it was given
            iz_dara = min(-t - iz_kupljenog, dar)
            stanje, dar = stanje - iz_kupljenog, dar - iz_dara
            if -t - iz_kupljenog - iz_dara > PRAG["manjak"] * -t:
                return False, "manjak"                  # it let go of tokens we never saw it get
        if najmanje is not None:
            najmanje = min(najmanje, stanje)
        if v == "trgovina" and ts >= od:
            promet += abs(t)
    ostaje = 1 - PRAG["prodao_max"]
    if not (na_granici > 0 and najmanje > ostaje * na_granici and pred_skok >= ostaje * sve_pred and promet <= pred_skok):
        return False, None
    if any(b < r[0] <= do for r in x["redci"]):
        return False, "zastarjelo"                      # it went on trading after our reading of it ended
    return True, None


def skupina(x, mint, od, do, k=1.0):
    """(group, why) of one wallet in the jump [od, do] of mint. x: {"redci": [(ts, sig, mint, side, tokens or None)] every trade
    we hold, one per (sig, mint); "wt": the times of its own read history; "prijenosi": [(ts, mint, tokens)], + received, - sent away;
    "stats", "oznake", "od", "do": the read history's span; "drzi": (first inflow, amount, when) of mint as a top holder;
    "osoba": False for an exchange, a pool, a program or a relayer}. k scales the limits (the log's sensitivity line)."""
    if not x.get("osoba", True):
        return NIJE_OSOBA, None
    b = bot(x, k)
    if b:
        return BOT, b
    if not x.get("od") or not x.get("do") or x["od"] > od - PRAG["povijest_d"] * D:
        return NE_ZNAMO, "povijest"
    if x["do"] < od:                                    # it traded in the jump, so a later reading would have seen it: the time
        return NE_ZNAMO, "zastarjelo"                   # between was not read, it was not quiet
    if _rupa(x):
        return NE_ZNAMO, "rupa"
    # the limit never goes further back than the history we ask for
    drzi, zasto = _vlasnik(x, mint, od, do, od - PRAG["drzi_d"] * D * min(k, 1.0))
    if drzi:
        return DUGOROCNI, None
    if zasto:
        return NE_ZNAMO, zasto
    kraj = min(x["do"], do)
    zadnji = {(r[1], r[0]) for r in x["redci"] if kraj - PRAG["prozor_d"] * D < r[0] <= kraj}
    if (len(zadnji) >= PRAG["aktivan_dnevno"] * k * PRAG["prozor_d"]
            or len({ts // D for _s, ts in zadnji}) >= PRAG["aktivan_dana"] * k):
        return AKTIVNI, None
    return POVREMENI, None


# ---------- B: the coverage (pure) ------------------------------------------------------------------------------------------

def prozor(t0, kraj):
    """(first bar, end, bar length) of the whole bars inside the jump, or None when it is too short."""
    step = 900 if kraj - t0 < PRAG["sitno_do_h"] * H else H
    a, b = -(-t0 // step) * step, kraj // step * step
    return (a, b, step) if b - a >= PRAG["min_sati"] * H else None


def _tecaj(trgovine, svijece, a, b, step):
    """{bar: dollars for one SOL}, worked out from what we hold: a trade's own price in SOL against its bar's price in
    dollars at that minute. Only the few trades nearest to the bar's open or close, where that price is known best; the
    middle value of the bars around it, so one odd bar changes nothing."""
    po = collections.defaultdict(list)
    for ts, _w, tok, sol in trgovine:
        if a <= ts < b and tok and sol:
            t = ts // step * step
            o, _h, _l, c, _v = svijece[t]
            if o and c:
                po[t].append((min(ts - t, t + step - ts), (o + (c - o) * (ts - t) / step) * tok / sol))
    bar = {t: statistics.median(x for _d, x in heapq.nsmallest(5, r)) for t, r in po.items()}
    return {t: statistics.median(x for u, x in bar.items() if abs(u - t) <= 6 * step) for t in bar}


def pokrivenost(trgovine, svijece, w, faktor):
    """How much of the jump's volume we read. trgovine: [(ts, wallet, tokens, sol)]; svijece: {ts: (o, h, l, c, v)} of ONE pool;
    faktor: all pools against that one (>= 1), without it the coverage would look better than it is. The dollars of a trade
    are the SOL it was paid with: the bar's average price would overprice the cheap early trades of a rising bar, and those
    are the ones a cut reading holds. {"udio", "ukupno", "usd": {wallet: dollars}, "n", "razlog"}."""
    a, b, step = w
    out = {"udio": None, "ukupno": None, "usd": {}, "n": 0, "razlog": None}
    if any(t not in svijece or svijece[t][4] is None or not svijece[t][3] for t in range(a, b, step)):
        return dict(out, razlog="bez_svijeca")
    if not faktor:
        return dict(out, razlog="bez_faktora")
    ukupno = sum(svijece[t][4] for t in range(a, b, step)) * max(1.0, faktor)
    if ukupno <= 0:
        return dict(out, razlog="bez_svijeca")
    usd, n, tecaj = collections.defaultdict(float), 0, _tecaj(trgovine, svijece, a, b, step)
    for ts, wal, tok, sol in trgovine:
        if a <= ts < b and tok and sol:
            t = ts // step * step
            if t not in tecaj:                          # a candle without its open: we can not price what we read
                return dict(out, razlog="bez_svijeca")
            usd[wal] += sol * tecaj[t]
            n += 1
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


class Izvori:
    """The databases of one pass, read-only, and what is known about a wallet for every token."""

    def __init__(self, p, now, kraj):
        self.now, self.kraj = int(now), kraj            # kraj may be moved: a query is cut at it too, not only between two
        self.con = {k: _ro(p.get(k)) for k in ("midcap", "insajderi", "wallets", "hype", "holderi")}
        for c in self.con.values():
            if c is not None:
                c.set_progress_handler(lambda: time.monotonic() > self.kraj, 50_000)
        self.zna, self.nisu, self.praceni, self.trg = {}, set(), False, []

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
        return {t: r for t, *r in _q(self.con["midcap"], f"SELECT ts, o, h, l, c, v FROM {'c15' if w[2] == 900 else 'c1h'} WHERE token=? AND ts >= ? "
                                     "AND ts < ?", (m, w[0], w[1]))}

    def faktor(self, m, jup):
        """All pools against the one whose candles we hold, over the same 24 hours: jup is Jupiter's readings [(ts, dollars)], the newest first. 28.12.: the
        candles come every day or two, so it is the newest reading that they reach (one a day is kept). None = not known."""
        for ts, sve in jup or ():
            r = _q(self.con["midcap"], "SELECT ts, v FROM c1h WHERE token=? AND ts < ? ORDER BY ts DESC LIMIT 24", (m, ts))
            if len(r) == 24 and r[0][0] - r[-1][0] <= 26 * H and ts - r[0][0] <= PRAG["svijece_h"] * H:
                v = sum(x or 0 for _t, x in r)
                return max(1.0, sve / v) if v > 0 else None
        return None

    def trgovine(self, m, w):
        return _q(self.con["insajderi"], "SELECT ts, wallet, tokens, sol, payer FROM i2_trades WHERE mint=? AND ts >= ? AND ts < ? AND sol > 0", (m, w[0], w[1]))

    def nije_osoba(self, m, p):
        from holderi import burze
        from kol import groupdisc as gd
        if not self.nisu:
            self.nisu = set(burze.registry(p.get("holderi"), p.get("wallets"), fresh=True))
        lp = {a for (a,) in _q(self.con["holderi"], "SELECT DISTINCT owner FROM snap WHERE mint=? AND cls IN ('lp', 'burn', 'exchange')", (m,))}
        return self.nisu | lp | gd.relayers((r[4], r[1]) for r in self.trg)

    def ucitaj_pracene(self, skokovi):
        """hype.db chain_trades (14 days of the followed wallets) has no index by wallet: one scan a pass, and only the rows of
        the wallets of these jumps [(mint, eid, window)] are kept, in a temporary table on the disk, never in memory."""
        c = self.con["hype"]
        if c is None or not skokovi:
            return
        try:
            kol = "token_amount" if any(r[1] == "token_amount" for r in _q(c, "PRAGMA table_info(chain_trades)")) else "NULL"
            c.execute("CREATE TEMP TABLE tko (w TEXT PRIMARY KEY) WITHOUT ROWID")
            for m, _eid, w in skokovi:
                self._rok()
                ws = _q(self.con["insajderi"], "SELECT DISTINCT wallet FROM i2_trades WHERE mint=? AND ts >= ? AND ts < ? AND sol > 0", (m, w[0], w[1]))
                c.executemany("INSERT OR IGNORE INTO temp.tko VALUES (?)", ws)
            c.execute("CREATE TEMP TABLE pr (wallet TEXT, ts INTEGER, sig TEXT, mint TEXT, side TEXT, tokens REAL)")
            _q(c, f"INSERT INTO temp.pr SELECT wallet, ts, sig, mint, side, {kol} FROM chain_trades WHERE wallet IN (SELECT w FROM temp.tko)")
            c.execute("CREATE INDEX temp.pr_w ON pr (wallet)")
            c.commit()
            self.praceni = True
        except sqlite3.OperationalError as e:
            if "interrupted" in str(e):
                raise Rok from None
            raise
        finally:
            if not self.praceni:
                c.rollback()                            # lets go of hype.db

    def novcanici(self, ws, mint):
        """(wallet, x of skupina()) one by one; only PRAG["skup"] histories are in memory at a time."""
        for i in range(0, len(ws), PRAG["skup"]):
            self._rok()
            yield from self._skup(ws[i:i + PRAG["skup"]], mint).items()

    def _skup(self, dio, mint):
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
                    strana = kind if kind in ("buy", "sell") else "buy" if tok > 0 else "sell"
                    r[w]["po"][(sig, m)] = (ts, sig, m, strana, abs(tok) or None)
                    r[w]["wt"].append(ts)
                else:
                    r[w]["prijenosi"].append((ts, m, tok))
        del noga

        def dodaj(w, ts, sig, m, side, tok):            # the same trade from another source; the one that knows the amount stays
            po = r[w]["po"]
            if ts and ((sig, m) not in po or tok and not po[(sig, m)][4]):
                po[(sig, m)] = (ts, sig, m, side, tok or None)
        for x in _q(self.con["insajderi"], f"SELECT wallet, ts, sig, mint, side, tokens FROM i2_trades WHERE wallet IN ({u}) AND sol > 0", dio):
            dodaj(*x)
        if self.praceni:
            for x in _q(self.con["hype"], f"SELECT wallet, ts, sig, mint, side, tokens FROM temp.pr WHERE wallet IN ({u})", dio):
                dodaj(*x)
        for w, st, lab, a, b in _q(self.con["wallets"], f"SELECT wallet, stats, labels, history_from, last_tx_ts FROM wallets WHERE wallet IN ({u})", dio):
            try:
                s, l = json.loads(st or "{}") or {}, json.loads(lab or "[]") or []   # noqa: E741
            except ValueError:
                s, l = {}, []
            r[w].update(stats=s, oznake=l, od=a, do=b)
        for w, *drzi in _q(self.con["holderi"], f"SELECT wallet, first_ts, amount, ts FROM holder_pos WHERE mint=? AND wallet IN ({u})", [mint, *dio]):
            r[w]["drzi"] = tuple(drzi)
        for x in r.values():
            x["redci"] = list(x.pop("po").values())
        return r


def _red(con, skokovi):
    """The jumps to work out, [(mint, eid, window)]: the new ones first, newest first; then those tried before, the longest ago first;
    last those in which a pass ran out of time, so that one heavy jump never keeps the others waiting."""
    bilo = {e: (r, ts) for e, r, ts in con.execute("SELECT eid, razlog, ts FROM skok WHERE verzija=?", (VERZIJA,))}
    red = [(m, *x) for m, x in skokovi.items() if x[0] not in bilo or bilo[x[0]][0] in PONOVI]

    def kljuc(x):
        razlog, ts = bilo.get(x[1], (None, 0))
        return x[1] in bilo, razlog == VRIJEME, ts, -x[2][1]
    return sorted(red, key=kljuc)


def prolaz(now=None, path=None, p=None, log=print, rok_s=None):
    """The daily job: the newest jump of each listed token, once per jump and version. A source that is locked or can not be read stops
    the pass; what was finished before stays. True when it came to its end."""
    from ui import midcaplist
    t_poc = time.monotonic()
    now, p = int(now or time.time()), p or putevi()
    con = iz = None
    broj, tko, zasto = collections.Counter(), collections.Counter(), collections.Counter()
    osj, prikaz, ok, radi, rok = [0, 0, 0], 0, True, None, rok_s or PRAG["rok_s"]

    def zapisi(m, eid, w, u=None, f=None, n=0, nov=0, razvrstano=None, ud=None, razlog=None):
        con.execute("INSERT OR REPLACE INTO skok VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (eid, VERZIJA, m, now, w[0], w[1], u, f, n, nov, razvrstano, json.dumps(ud) if ud else None, razlog))
        con.commit()

    def stavi(sk, wal, g, z=None):
        sk[wal] = g
        tko[g] += 1
        if z:
            zasto[z] += 1
    try:
        con = connect(path)
        lista = [t["mint"] for t in midcaplist.load(now, p)["tokens"] if t.get("tier") in ("15", "2")]
        _log_a(con, now, log)
        jup = collections.defaultdict(list)
        for m, ts, a, b in con.execute("SELECT mint, ts, kup, prod FROM jup WHERE kup IS NOT NULL AND prod IS NOT NULL AND ts >= ? ORDER BY ts DESC",
                                       (now - PRAG["jup_h"] * H,)):
            jup[m].append((ts, a + b))
        iz = Izvori(p, now, time.monotonic() + PRAG["rok_s"])
        red = _red(con, iz.dogadjaji(set(lista)))
        if len(red) > PRAG["tokena"]:
            log(f"{PREFIX}još {len(red) - PRAG['tokena']} skokova čeka idući prolaz")
            red = red[:PRAG["tokena"]]
        # its own part of the time: the followed wallets only add trades, and a slow scan must not eat the jumps' time
        iz.kraj = time.monotonic() + rok * PRAG["hype_udio"]
        try:
            iz.ucitaj_pracene(red)
        except Rok:
            log(f"{PREFIX}tradeovi praćenih novčanika nisu pročitani na vrijeme, prolaz ide bez njih")
        iz.kraj = time.monotonic() + rok
        nov = 0
        for m, eid, w in red:
            iz._rok()
            radi = (m, eid, w)
            iz.trg = iz.trgovine(m, w)
            f = iz.faktor(m, jup.get(m))
            pk = pokrivenost([r[:4] for r in iz.trg], iz.svijece(m, w), w, f)
            razlog, ud, razvrstano = pk["razlog"], None, None
            u = pk["udio"]
            if pk["usd"]:
                nov += len(pk["usd"])
                if nov > PRAG["novcanika"]:
                    raise Rok
                nisu, sk = iz.nije_osoba(m, p), {}
                citaj_ih = []
                for wal in pk["usd"]:
                    if wal in nisu:
                        stavi(sk, wal, NIJE_OSOBA)
                    elif wal in iz.zna:
                        stavi(sk, wal, BOT, iz.zna[wal])
                    else:
                        citaj_ih.append(wal)
                for wal, x in iz.novcanici(citaj_ih, m):
                    g, z = skupina(x, m, w[0], w[1])
                    if g == BOT:
                        iz.zna[wal] = z
                    if g in SKUPINE:
                        osj[0] += 1
                        osj[1] += skupina(x, m, w[0], w[1], 0.5)[0] != g
                        osj[2] += skupina(x, m, w[0], w[1], 2.0)[0] != g
                    stavi(sk, wal, g, z)
                ud = udjeli(pk, sk)
                razvrstano = round(sum(ud[k] for k in SKUPINE), 4)      # an exchange or a pool is no answer to "who"
                if razlog is None and razvrstano < PRAG["razvrstano"]:
                    razlog = "malo_razvrstano"
            zapisi(m, eid, w, u, f, pk["n"], len(pk["usd"]), razvrstano, ud, razlog)
            radi = None
            broj["bez" if u is None else "previse" if u > PRAG["previse"] else "malo" if u < 0.2 else "pola" if u < PRAG["pokriveno"] else "dovoljno"] += 1
            prikaz += razlog is None
        con.execute("INSERT OR REPLACE INTO kv VALUES ('zadnji', ?)", (str(now),))
        con.commit()
    except Rok:
        if radi:
            zapisi(*radi, razlog=VRIJEME)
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
        f"zastarjelo {zasto['zastarjelo']}, rupa {zasto['rupa']}, količina {zasto['kolicina']}, manjak {zasto['manjak']}, poklon {zasto['poklon']}), nije osoba {tko[NIJE_OSOBA]}")
    if osj[0]:
        log(f"{PREFIX}osjetljivost: pragovi x0,5 / x2 mijenjaju skupinu za {100 * osj[1] / osj[0]:.0f} % / {100 * osj[2] / osj[0]:.0f} % razvrstanih")
    log(f"{PREFIX}novih za prikaz {prikaz}, trajalo {time.monotonic() - t_poc:.1f} s, najviše memorije "
        f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB")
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
        con = _ro(path or db_path(), CEKA_STR_S)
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
