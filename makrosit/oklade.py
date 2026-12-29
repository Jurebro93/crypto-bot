"""Bets with borrowed money around a move of the price: did new ones come, were they closed, or did little change? (28.12.2026.)

A direct count, not a guess: the open interest of the perpetual, in coins, so a rise of the price alone never looks like new bets.
Whether ordinary buying carried a move we do not say: measured on 28.12., the two signs one exchange offers for it (the perpetual's
premium since 2023 and its trading against the ordinary pair since 2025) named a side as often on calm days as in real moves.

Table okl, one row a reading (every hour), coin and place, never pruned (open interest has no past anywhere for free):
  ex "hl"     Hyperliquid, from the hourly reading "hyperliquid" (makrosit/collect.py); in ITS unit, both sides of every bet added up (collect.HL_OBJE): only changes are read here. The first run also saves what `snap` still holds
              (since 4.12.2026.; snap forgets after 40 days, so this must run before 13.1.2027.)
  ex others   every exchange of CoinGecko's hourly answer that holds SHARE of the open bets or more (source "cg_perp")
"One exchange" speaks until the others have WIDE_D days of readings; from then on all of them together (points()). Not after USUAL_MIN already: the card tells
a move that began up to a day and a half ago and the seven days before, each against the USUAL_MIN days before it, so it would have no word for a week.

A number can be broken or missing, and then the card must not say that bets came or were closed (28.12., check: one doubled number was "Yes, new ones came, 100 % more"
for as long as the move was told). undone(): a jump that is soon taken back never happened. sane(): a jump no market makes is never counted. chain(): one exchange
that moves far from the others is not the market. sure(): the newest number, if it jumps while the price stands, waits for the next one.

  change   open bets at the end of the window against its start
  usual    the median size of such a change over windows of the same length in the USUAL_D days before the window
  limit    K x usual, at least FLOOR
  kind     "leverage" new bets came (change >= limit), "closing" they were closed (<= -limit), "flat" hardly any change (under FLOOR), "usual" more than that and
           still nothing unusual (up to K x usual, so never "hardly"), "nodata"

ANALYSIS ONLY: nothing that trades reads this."""
import json
import statistics as st

H, D = 3600, 86400
USUAL_D, USUAL_MIN = 30, 14        # days behind "usual", and how many must have been collected
WIDE_D = USUAL_MIN + 9             # days of every exchange before they take over: USUAL_MIN before the oldest day the card tells
K, FLOOR = 2.0, 0.01
SPANS = (3, 6, 12, 24)             # hours: a window is compared with changes over the shortest of these that covers it
SHARE = 0.01
COINS = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL"}
PATH = "/derivatives?coin_ids=" + "%2C".join(COINS) + "&contract_type=perpetual&order=open_interest_desc&per_page=250&page=1"
RUN = 3                            # a jump that one of the next RUN readings takes back was a broken number
OFF, SAME = 0.25, 0.1              # one number for everything (one exchange, or all together): doubted from a jump of OFF on; taken back = again this close to the level before
BLIP = 0.05                        # an exchange among many is doubted from here on: a contract of it may be missing for an hour, and leaving it out of a step costs nothing
GLITCH, ALONE = 0.5, 0.1           # a step this far from the step of the others is left out; in the newest reading, which nothing confirms yet, already from ALONE on
UP, DOWN = 1.5, 0.25               # no market goes further in one step. A fall to a half is believed: a crash does that
FRESH, LAG = 3 * H, 1.5 * H        # LAG: when the reading at the end of a window is missing, the last one before it may be this old

SCHEMA = """CREATE TABLE IF NOT EXISTS okl (ts INTEGER, coin TEXT, ex TEXT, oi REAL, fund REAL, basis REAL, vol24 REAL,
    PRIMARY KEY (coin, ex, ts)) WITHOUT ROWID"""


# ---------- pure --------------------------------------------------------------------------------------------------------

def parse_cg(rows):
    """{coin: {exchange id: (open bets in coins, funding as a fraction, basis as a fraction, 24 h volume in USD)}} of one /derivatives
    answer: the contracts of an exchange added up, funding and basis of its largest one, only exchanges with SHARE of the coin's bets.
    Dollars become coins with ONE price a coin, the middle index of its contracts: a contract against another coin has its index in that
    coin (28.12.2026.: Ether against Bitcoin, 0.0318), and 44 M$ divided by it were 1.4 billion Ethers that pushed everybody else out."""
    out, idx = {}, {}
    rows = [x for x in rows if isinstance(x, dict)] if isinstance(rows, list) else []
    for x in rows:
        try:
            v = float(x["index"])
        except (KeyError, TypeError, ValueError):
            continue
        if v > 0:
            idx.setdefault(COINS.get(x.get("coin_id")), []).append(v)
    price = {c: st.median(v) for c, v in idx.items()}
    for x in rows:
        c = COINS.get(x.get("coin_id"))
        try:
            oi, px = float(x["open_interest"]), price[c] if float(x["index"]) > 0 else 0.0
        except (KeyError, TypeError, ValueError):
            continue
        ex = x.get("exchange_id")
        if not c or not ex or x.get("contract_type") != "perpetual" or not (oi > 0 and px > 0):
            continue
        a = out.setdefault(c, {}).setdefault(ex, [0.0, None, None, 0.0, 0.0])
        a[0] += oi / px
        a[3] += float(x.get("volume_24h") or 0)
        if oi > a[4]:
            f, b = x.get("funding_rate"), x.get("basis")
            a[1], a[2], a[4] = None if f is None else float(f) / 100, None if b is None else float(b) / 100, oi
    for c, by in out.items():
        tot = sum(a[0] for a in by.values())
        out[c] = {ex: tuple(a[:4]) for ex, a in by.items() if a[0] >= SHARE * tot}
    return out


def _far(a, b):
    """How far apart two amounts are, up and down alike: twice and half are both 1.0."""
    return max(a / b, b / a) - 1


def undone(pts, by):
    """{ts: amount} without the jumps of more than `by` that one of the next RUN readings takes back (at least two thirds of them): the number was broken, the bets stayed."""
    ts, out, g, i = sorted(pts), {}, None, 0
    while i < len(ts):
        v = pts[ts[i]]
        far = _far(v, g) if g else 0
        back = next((j for j in range(i + 1, min(i + 1 + RUN, len(ts))) if _far(pts[ts[j]], g) <= min(SAME, far / 3)), None) if far > by else None
        if back:
            i = back
            continue
        out[ts[i]] = g = v
        i += 1
    return out


def _middle(r, size):
    """The middle one of {exchange: step}, each weighed by its size."""
    half, s = sum(size[x] for x in r) / 2, 0.0
    for x in sorted(r, key=r.get):
        s += size[x]
        if s >= half:
            return r[x]


def chain(by):
    """{ts: index} from {ts: {exchange: open bets}}, starting at 1: how the bets of all of them changed. Every exchange is compared with its own last reading, so one that is
    missing for a while or just joined moves nothing. One whose number was soon taken back, or that went far from the others, is left out of that step; a crash that takes
    all of them along is counted. A reading that covers less than half of the bets is left out."""
    own = {}
    for t, q in by.items():
        for x, v in q.items():
            if v:
                own.setdefault(x, {})[t] = v
    own = {x: undone(p, BLIP) for x, p in own.items()}
    out, last, v, end = {}, {}, 1.0, max(by, default=None)          # last: {exchange: (open bets, ts)}
    for t in sorted(by):
        now = {x: own[x][t] for x in by[t] if t in own.get(x, ())}
        live = {x: q for x, (q, seen) in last.items() if t - seen <= D}
        if not live:                               # the first reading, or a hole of a whole day: a new start
            out, last, v = {t: 1.0}, {x: (q, t) for x, q in now.items()}, 1.0
            continue
        r = {x: now[x] / live[x] for x in now if x in live}
        m = _middle(r, live)
        for lim in (ALONE, GLITCH) if t == end else (GLITCH,):          # many of them far apart at once: a wild hour, not one broken number
            ok = [x for x in r if _far(r[x], m) <= lim]
            a = sum(live[x] for x in ok)
            if a >= .5 * sum(live.values()):
                break
        else:
            continue
        v *= sum(now[x] for x in ok) / a
        out[t] = v
        last.update({x: (q, t) for x, q in now.items()})
    return out


def sane(pts):
    """{ts: open bets} without broken numbers. A jump that was taken back never happened. One that no market makes (over UP, under DOWN) is left out; once three readings in a
    row hold it, it is a new way of counting: the past is moved to it, and the step itself counts for nothing."""
    pts = undone(pts, OFF)
    ts, out, g = sorted(pts), {}, None
    for i, t in enumerate(ts):
        v = pts[t]
        if g and not DOWN < v / g < UP:
            if sum(_far(pts[x], v) <= OFF for x in ts[i + 1:i + 3]) < 2:
                continue
            out = {x: q * v / g for x, q in out.items()}
        out[t] = g = v
    return out


def sure(pts, moved):
    """Without the newest reading when it jumps by more than OFF from two that agree and the price did not (moved: it did, then bets do go in an hour): the next one tells."""
    ts = sorted(pts)[-3:]
    if moved or len(ts) < 3 or _far(pts[ts[2]], pts[ts[1]]) <= OFF or _far(pts[ts[1]], pts[ts[0]]) > SAME:
        return pts
    return {t: v for t, v in pts.items() if t != ts[2]}


def at(pts, t, within=2 * H, before=False):
    """The value nearest to t among {ts: value}, at most `within` away; before: never a later one."""
    k = min((x for x in pts if not before or x <= t), key=lambda x: abs(x - t), default=None)
    return pts[k] if k is not None and abs(k - t) <= within else None


def usual(pts, t, hours):
    """The median size of the change over `hours` in the USUAL_D days before t, None before USUAL_MIN days of readings."""
    ts = sorted(x for x in pts if t - USUAL_D * D <= x <= t)
    if not ts or ts[-1] - ts[0] < USUAL_MIN * D:
        return None
    by = {round(x / H): pts[x] for x in ts}
    v = [abs(b / by[h - hours] - 1) for h, b in by.items() if by.get(h - hours)]
    return st.median(v) if len(v) >= USUAL_MIN * 24 / 2 else None


def verdict(pts, t0, t1, now, whole=False):
    """{"kind", "chg": over the window, "now": from its start until the last reading, "lim"}, None without fresh readings.
    pts: {ts: open bets}; the window t0..t1; a reading after `now` is never used. "chg" and "kind" need the first reading at or after t1. When it is missing, the last one
    before t1 will do if it is at most LAG old and covers three quarters of the window; else the kind is "nodata", so there is no word on a half-measured move. A move is
    counted from the last reading before it. whole: a finished day, counted between the readings nearest to its two midnights, so neighbouring days share one."""
    pts = {t: v for t, v in pts.items() if t <= now and v}
    last = max(pts, default=None)
    a = (None if whole else at(pts, t0, before=True)) or at(pts, t0)
    if last is None or a is None or now - last > FRESH:
        return None
    out = {"kind": "nodata", "chg": None, "now": pts[last] / a - 1, "lim": None}
    b = at(pts if whole else {t: v for t, v in pts.items() if t >= t1 - 600}, t1)
    if b is None and not whole:
        k = max((t for t in pts if t < t1), default=t0)
        b = pts[k] if t1 - k <= min(LAG, (t1 - t0) / 4) else None
    u = usual(pts, t0, next((s for s in SPANS if s * H >= t1 - t0), SPANS[-1]))
    if b is None or u is None:
        return out
    c, lim = b / a - 1, max(K * u, FLOOR)
    return {**out, "chg": c, "lim": lim, "kind": "leverage" if c >= lim else "closing" if c <= -lim else "flat" if abs(c) < FLOOR else "usual"}


# ---------- stored ---------------------------------------------------------------------------------------------------------

def _hl(ts, d):
    """Rows of one "hyperliquid" reading: every coin of it."""
    out = []
    for c, x in (d or {}).items():
        try:
            out.append((ts, c, "hl", x["oi_usd"] / x["mark"], 8 * x["funding_h"], None, x.get("vol24")))
        except (TypeError, KeyError, ZeroDivisionError):
            continue
    return out


def save_hl(con):
    """Every "hyperliquid" reading of `snap` that is not in okl yet: once all of them, then the newest one an hour. How many readings."""
    con.execute(SCHEMA)
    last = con.execute("SELECT MAX(ts) FROM okl WHERE coin='BTC' AND ex='hl'").fetchone()[0] or 0
    n = 0
    for ts, data in con.execute("SELECT ts, data FROM snap WHERE src='hyperliquid' AND ok=1 AND ts > ? ORDER BY ts", (last,)).fetchall():
        try:
            rows = _hl(ts, json.loads(data))
        except (ValueError, AttributeError):
            continue
        con.executemany("INSERT OR IGNORE INTO okl VALUES (?,?,?,?,?,?,?)", rows)
        n += bool(rows)
    con.commit()
    return n


def src_cg_perp(now, con):
    """Source "cg_perp": one CoinGecko call an hour (24 a day) with the open bets, funding and basis of BTC, ETH and SOL on every exchange."""
    from makrosit import collect as C
    got = parse_cg(C.cg(PATH))
    if not got.get("BTC"):
        raise ValueError("nema Bitcoina u odgovoru")
    con.execute(SCHEMA)
    con.executemany("INSERT OR REPLACE INTO okl VALUES (?,?,?,?,?,?,?)", [(int(now), c, ex, *v) for c, by in got.items() for ex, v in by.items()])
    con.commit()
    return {c: {"n": len(by), "oi": sum(v[0] for v in by.values())} for c, by in got.items()}


def points(con, coin, now, days=USUAL_D + 9, wide=True):
    """({ts: open bets}, "all" / "one"): all exchanges together (an index) once they have WIDE_D days and are fresh, else the one we
    have had from the start. wide=False: only that one."""
    one, by = {}, {}
    try:
        rows = con.execute("SELECT ts, ex, oi FROM okl WHERE coin=? AND ts BETWEEN ? AND ? AND oi > 0", (coin, int(now) - days * D, int(now)))
        for t, ex, oi in rows:
            if ex == "hl":
                one[t] = oi
            else:
                by.setdefault(t, {})[ex] = oi
    except Exception:  # noqa: BLE001 - no table yet
        return {}, "one"
    al = sane(chain(by)) if wide else {}
    if al and max(al) - min(al) >= WIDE_D * D and now - max(al) <= FRESH:
        return al, "all"
    return sane(one), "one"


def words(pts, now, days=60):
    """How often each word: {kind: finished UTC days} of the last `days` with these readings. "early": days that cannot have a word, because USUAL_MIN days of readings
    have to stand before them; "nodata": the others without one."""
    out = {}
    for k in range(1, days + 1):
        t0 = int(now) // D * D - k * D
        if pts and t0 >= min(pts):
            x = (verdict(pts, t0, t0 + D, t0 + D + H, True) or {}).get("kind", "nodata")
            x = "early" if x == "nodata" and t0 < min(pts) + USUAL_MIN * D else x
            out[x] = out.get(x, 0) + 1
    return out


def tally(w):
    """(days with a word, those of them with a strong one) of words(): the share that is looked at after the deploy."""
    return sum(n for k, n in w.items() if k not in ("early", "nodata")), w.get("leverage", 0) + w.get("closing", 0)


def agree(con, now, coin="BTC", days=60):
    """How far one exchange speaks for all: {"n": finished UTC days with a word from both, "same", "opposite"}. By hand, once there are 30 days:
    python3 -m makrosit.oklade"""
    one, by = {}, {}
    for t, ex, oi in con.execute("SELECT ts, ex, oi FROM okl WHERE coin=? AND ts BETWEEN ? AND ? AND oi > 0", (coin, int(now) - (days + USUAL_D) * D, int(now))):
        if ex == "hl":
            one[t] = oi
        else:
            by.setdefault(t, {})[ex] = oi
    one, al, out = sane(one), sane(chain(by)), {"n": 0, "same": 0, "opposite": 0}
    for k in range(1, days + 1):
        t0 = int(now) // D * D - k * D
        a, b = ((verdict(q, t0, t0 + D, t0 + D + H, True) or {}).get("kind", "nodata") for q in (one, al))
        if "nodata" not in (a, b):
            out["n"] += 1
            out["same"] += a == b
            out["opposite"] += {a, b} == {"leverage", "closing"}
    return out


def funding(con, coin, now):
    """The last funding as a rate for 8 hours, None when it is late."""
    try:
        r = con.execute("SELECT fund FROM okl WHERE coin=? AND ex='hl' AND fund IS NOT NULL AND ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 1",
                        (coin, int(now) - FRESH, int(now))).fetchone()
    except Exception:  # noqa: BLE001
        return None
    return r[0] if r else None


def since(con, coin="BTC"):
    """The time of the first stored reading, None before it."""
    try:
        return con.execute("SELECT MIN(ts) FROM okl WHERE coin=?", (coin,)).fetchone()[0]
    except Exception:  # noqa: BLE001
        return None


def main():
    """python3 -m makrosit.oklade: how often each word since the first reading, and how far one exchange speaks for all (30 days on). The share of strong words is taken of the
    days that can have a word (the first USUAL_MIN cannot): an ordinary series gives 19 to 27 %, and among ten such days more than a third comes by chance in 12 to 22 % of checks."""
    import time

    from makrosit import collect as C
    con, now = C.ro(), int(time.time())
    if con is None:
        return print("nema baze", flush=True)
    pts = sane(dict(con.execute("SELECT ts, oi FROM okl WHERE coin='BTC' AND ex='hl' AND oi > 0")))
    w, x = words(pts, now), agree(con, now)
    n, jako = tally(w)
    print(f"oklade na Bitcoin: {len(pts)} očitanja, dana s riječju {n}: nove oklade {w.get('leverage', 0)}, zatvaranje {w.get('closing', 0)}, kao i inače {w.get('usual', 0)}, "
          f"jedva se promijenilo {w.get('flat', 0)}. Nove i zatvaranje zajedno: {jako} od {n}{f' ({100 * jako / n:.0f} %)' if n else ''}; obično je oko petine do četvrtine, više od "
          f"trećine znači stani i pogledaj, a ispod 20 dana to može biti i slučaj. Bez riječi: {w.get('early', 0)} dana jer prije njih nema dva tjedna očitanja, {w.get('nodata', 0)} "
          f"zbog rupe. Jedna burza i sve zajedno, {x['n']} dana s riječju obje: isto {x['same']}, suprotno {x['opposite']}", flush=True)


if __name__ == "__main__":
    main()
