"""BTC's last day in one stored report, for the card "Bitcoin in a minute" (23.12.2026., vlasnik: "Kako znati jel pumpa
btca došla sa spota ili sa leverage"; "ovakav mini report želim vidjeti kada se prijavim u app").

Source "btcminuta" of the hourly macro pass (makrosit/collect.SOURCES, right after the sources it reads). Rules only: no
AI, nothing paid. Network: ONE request an hour (Binance spot 1 h candles with the takers' buying) and one more a day
(daily candles for the 200-day average). The rest is what the pass has already stored:
  open interest   lk_h (makrosit/likvkarta): stored in USD, divided by the price of that hour = BTC, so a rise of the
                  price alone never looks like new bets
  liquidations    liq_x (Binance, Bybit websockets) + liq_h (OKX), BTC only, per hour; a lower bound
  funding         snap "binance", else "okx"
  Coinbase gap    snap "coinbase"; only against its own median of the days before (its level is shifted by USDT)
A source that is missing or late becomes None and the card says so; nothing is filled in.

build() is pure (tests): the numbers and the verdict's name, no words. The words are in ui/btcminuta.py. The past
("what came next") comes from the committed btc_povijest.json (makrosit/btcpovijest.py, the same find_events).

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import statistics as st

from makrosit import btcpovijest as P

H, D = 3600, 86400
LOOK_H = 36            # the window the card looks at
SWING_H = 12           # a move without the sudden 3 h start: at most this long from start to extreme
MOVE_MIN = 0.03        # below this the day is calm
SPOT_STRONG, SPOT_WEAK = 0.10, 0.04      # net taker buying as a share of the volume
KEPT_OK, KEPT_LOW = 0.7, 0.3
OI_UP, OI_HOT = 0.02, 0.05
FUND_HOT, FUND_NEG = 0.0003, -0.0001     # per 8 h
LIQ_MIN, LIQ_SIDE, LIQ_X = 10e6, 2 / 3, 4
PREM_DIFF = 0.0003
FRESH = 3 * H
HIST_MIN = 20          # fewer cases than this are never turned into a share
KLINES = 1000

_HIST = {"v": None}


def history():
    if _HIST["v"] is None:
        try:
            with open(P.OUT) as f:
                _HIST["v"] = json.load(f)
        except (OSError, ValueError):
            _HIST["v"] = {}
    return _HIST["v"]


def parse_klines(rows):
    """[(hour, o, h, l, c, volume, taker buy volume)] ascending."""
    out = {}
    for r in rows or []:
        try:
            v = (int(r[0]) // 1000, *(float(r[i]) for i in (1, 2, 3, 4, 5, 9)))
        except (TypeError, ValueError, IndexError):
            continue
        if min(v[1:5]) > 0:
            out[v[0]] = v
    return [out[k] for k in sorted(out)]


def _trim(K, s, e, sign):
    """The start without the quiet hours before it: the latest hour that still opened within a tenth of the move."""
    ext = K[e][2] if sign > 0 else K[e][3]
    room = abs(ext - K[s][1]) * 0.1
    for k in range(e, s, -1):
        if abs(K[k][1] - K[s][1]) <= room:
            return k
    return s


def find_move(K, now):
    """The move of the last LOOK_H hours: {"sign", "s", "e" (indexes), "base", "ev" (index of the sudden event or
    None)} or None on a calm day. A sudden event (the definition the history is measured with) wins over a slower
    swing; the newest one when both directions had one."""
    done = [r for r in K if r[0] + H <= now]
    evs = [(i, sign) for sign in (1, -1) for i in P.find_events(done, sign) if now - done[i][0] <= LOOK_H * H]
    if evs:
        i, sign = max(evs)
        s = i - P.W + 1
        e = (max(range(s, len(K)), key=lambda k: K[k][2]) if sign > 0 else min(range(s, len(K)), key=lambda k: K[k][3]))
        return {"sign": sign, "s": _trim(K, s, e, sign), "e": e, "base": K[s][1], "ev": i}
    best = None
    lo = next((i for i, r in enumerate(K) if r[0] > now - LOOK_H * H), len(K))
    for s in range(lo, len(K)):
        for e in range(s, min(len(K), s + SWING_H)):
            for sign, x in ((1, K[e][2] / K[s][1] - 1), (-1, 1 - K[e][3] / K[s][1])):
                if best is None or x > best[0]:
                    best = (x, sign, s, e)
    if best is None or best[0] < MOVE_MIN:
        return None
    _x, sign, s, e = best
    s = _trim(K, s, e, sign)
    return {"sign": sign, "s": s, "e": e, "base": K[s][1], "ev": None}


def _flow(rows):
    """(net taker buying in BTC, its share of the volume, in USD)."""
    vol = sum(r[5] for r in rows)
    net = sum(2 * r[6] - r[5] for r in rows)
    usd = sum((2 * r[6] - r[5]) * r[4] for r in rows)
    return net, (net / vol if vol else None), usd


def _at(pts, t, within=2 * H):
    """The value nearest to t among {ts: value}, at most `within` away."""
    k = min(pts, key=lambda x: abs(x - t), default=None)
    return pts[k] if k is not None and abs(k - t) <= within else None


def _oi(oi, t0, t1, now):
    """Change of the open interest in BTC: over the move and from before it until now; None without fresh rows."""
    last = max(oi, default=None)
    a = _at(oi, t0, H)
    if last is None or a is None or now - last > FRESH:
        return None
    b = _at(oi, min(t1, last), H)
    return {"move": b / a - 1 if b else None, "now": oi[last] / a - 1}


def _liq(liq, t0, t1, now):
    """Forced closings of the hours t0..t1 (hour starts, t1 included). liq: {"h": {hour: (long, short)}, "seen":
    set of the hours some exchange was heard}."""
    hours = range(t0, t1 + 1, H)
    seen = liq.get("seen") or set()
    if sum(h in seen for h in hours) * 2 <= len(hours):
        return None
    rows = liq.get("h") or {}
    lo = sum(rows.get(h, (0, 0))[0] for h in hours)
    sh = sum(rows.get(h, (0, 0))[1] for h in hours)
    past = [sum(rows.get(h, (0, 0))) for h in range(t0 - 7 * D, t0, H) if h in seen]
    usual = sum(past) / len(past) if len(past) >= 48 else None
    return {"long": lo, "short": sh, "times": (lo + sh) / len(hours) / usual if usual else None}


def _prem(prem, t0, t1):
    """The Coinbase gap during t0..t1 minus its own median of the three days before."""
    during = [v for t, v in prem if t0 <= t <= t1 + H]
    norm = [v for t, v in prem if t0 - 3 * D <= t < t0]
    if not during or len(norm) < 24:
        return None
    return sum(during) / len(during) - st.median(norm)


def _verdict(sign, spot, oi, liq):
    if (oi is None or oi["move"] is None) and liq is None:
        return "nodata"
    s = spot * sign >= SPOT_STRONG
    lev = bool(oi and oi["move"] is not None and oi["move"] >= OI_UP)
    sq = liq["forced"] if liq else False
    if s:
        return "mixed" if sq or lev else "spot"
    if sq:
        return "squeeze"
    if lev:
        return "leverage"
    return "unclear"


def _hist(mv, K, now, price, sign):
    """The measured past of moves like this one, at the measured age at or below the real one."""
    if mv["ev"] is None:
        return None
    hours = int((now - K[mv["ev"]][0]) // H) - 1      # finished hours since the event's hour
    age = P.age_key(max(0, hours))
    side = (history().get("up" if sign > 0 else "down") or {}).get("ages") or {}
    x = side.get(str(age))
    if not x:
        return None
    ext = K[mv["e"]][2 if sign > 0 else 3]
    kept = (price - mv["base"]) / (ext - mv["base"])
    t = P.third(kept) if kept > 0 else None
    return {"age": age, "n": x["n"], "up24": x["up24"], "up7": x["up7"], "third": t,
            "first": x["thirds"][t] if t is not None else None,
            "usual": history().get("usual"), "from": (history().get("from") or "")[:4]}


def build(K, now, oi=None, liq=None, fund=None, prem=None, ma200=None):
    """The report from what was known at `now`. K: parse_klines rows; oi: {hour: BTC}; liq: see _liq; fund: the last
    funding per 8 h or None; prem: [(ts, gap)]; ma200: the 200-day average or None. Later rows are never read."""
    K = [r for r in K if r[0] <= now]
    if len(K) < LOOK_H + 24 or now - K[-1][0] > 2 * H:
        raise ValueError("nema svježih svijeća")
    oi = {t: v for t, v in (oi or {}).items() if t <= now}
    prem = [(t, v) for t, v in prem or [] if t <= now]
    price = K[-1][4]
    mv = find_move(K, now)
    out = {"ts": int(now), "price": price, "ma200": ma200,
           "fund": fund, "pts": [[r[0], r[4]] for r in K if r[0] > now - LOOK_H * H]}
    rng = [max(r[2] for r in K[i - 24:i]) / min(r[3] for r in K[i - 24:i]) - 1
           for i in range(len(K), max(24, len(K) - 30 * 24), -24)]
    out["range"], out["range_n"] = st.median(rng), len(rng)
    sign = mv["sign"] if mv else 0
    s, e = (mv["s"], mv["e"]) if mv else (len(K) - 24, len(K) - 1)
    t0, t1 = K[s][0], K[e][0]
    net, share, usd = _flow(K[s:e + 1])
    share = share or 0.0
    out["spot"] = {"btc": net, "usd": usd, "share": share,
                   "size": "strong" if abs(share) >= SPOT_STRONG else "weak" if abs(share) >= SPOT_WEAK else "none"}
    out["oi"] = _oi(oi, t0, t1 + H, now)
    out["prem"] = None
    d = _prem(prem, t0, t1)
    if d is not None:
        out["prem"] = "up" if d >= PREM_DIFF else "down" if d <= -PREM_DIFF else "same"
    lq = _liq(liq or {}, t0, t1, now)
    if lq:
        tot = lq["long"] + lq["short"]
        side = lq["short"] if sign > 0 else lq["long"] if sign < 0 else max(lq["long"], lq["short"])
        lq["share"] = side / tot if tot else None
        lq["forced"] = bool(side >= LIQ_MIN and side / tot >= LIQ_SIDE and (lq["times"] is None or lq["times"] >= LIQ_X))
    out["liq"] = lq
    if not mv:
        out.update(kind="calm", mv=None, kept=None, hist=None)
        return out
    ext = K[e][2] if sign > 0 else K[e][3]
    out["mv"] = {"sign": sign, "t0": t0, "p0": K[s][1], "t1": t1, "p1": ext, "pct": ext / K[s][1] - 1,
                 "kept": (price - K[s][1]) / (ext - K[s][1])}
    out["kind"] = _verdict(sign, share, out["oi"], lq)
    out["kept"] = None
    if e < len(K) - 1 and share * sign >= SPOT_WEAK:
        out["kept"] = 1 + _flow(K[e + 1:])[0] / net
    out["hist"] = _hist(mv, K, now, price, sign)
    return out


# ---------- the stored sources ------------------------------------------------------------------------------------------

def read_oi(con, K, now):
    """{hour: open interest in BTC}: the stored USD value / the price at that hour's start."""
    px = {r[0]: r[1] for r in K}
    try:
        rows = con.execute("SELECT hour, oi FROM lk_h WHERE sym='BTC' AND oi > 0 AND hour BETWEEN ? AND ?",
                           (int(now - 3 * D), int(now))).fetchall()
    except Exception:  # noqa: BLE001 - no table yet
        return {}
    return {h: v / px[h] for h, v in rows if px.get(h)}


def read_liq(con, now):
    """BTC's forced closings per hour over the exchanges, and the hours at least one of them was heard."""
    since = int(now - 10 * D)
    rows, seen = {}, set()

    def add(h, lo, sh):
        a = rows.get(h, (0.0, 0.0))
        rows[h] = (a[0] + (lo or 0), a[1] + (sh or 0))
    for h, lo, sh in con.execute("SELECT hour, long_usd, short_usd FROM liq_h WHERE inst='BTC-USDT' AND hour "
                                 "BETWEEN ? AND ?", (since, int(now))):
        add(h, lo, sh)
    try:
        for h, lo, sh in con.execute("SELECT hour, long_usd, short_usd FROM liq_x WHERE coin='BTC' AND hour "
                                     "BETWEEN ? AND ?", (since, int(now))):
            add(h, lo, sh)
        seen |= {h for h, sec in con.execute("SELECT hour, MAX(secs) FROM liq_cov WHERE hour BETWEEN ? AND ? "
                                             "GROUP BY hour", (since, int(now))) if (sec or 0) >= min(1800, (now - h) / 2)}
    except Exception:  # noqa: BLE001 - the websocket tables are optional
        pass
    ok = [r[0] for r in con.execute("SELECT ts FROM snap WHERE src='okx_liq' AND ok=1 AND ts BETWEEN ? AND ?",
                                    (since, int(now) + H))]
    # an OKX pass reads everything since the pass before it: the hour of the pass and the one before are covered
    seen |= {t // H * H - k * H for t in ok for k in (0, 1)}
    return {"h": rows, "seen": seen}


def read_funding(con, now):
    from makrosit import collect as C
    for src in ("binance", "okx"):
        _ts, d = C.before(con, src, now, FRESH)
        v = ((d or {}).get("funding") or {}).get("BTC")
        if v is not None:
            return v
    return None


def ma200(con, now):
    """The mean of the last 200 finished daily closes; read once a UTC day (kv), a failure keeps yesterday's."""
    from makrosit import collect as C
    day = int(now) // D
    r = con.execute("SELECT v FROM kv WHERE k='btc_ma200'").fetchone()
    old = json.loads(r[0]) if r else None
    if old and old[0] == day:
        return old[1]
    try:
        rows = C._json(f"{C.BNS}/klines?symbol=BTCUSDT&interval=1d&limit=201")
        cl = [float(x[4]) for x in rows if int(x[0]) // 1000 // D < day][-200:]
        if len(cl) == 200:
            v = sum(cl) / 200
            con.execute("INSERT OR REPLACE INTO kv VALUES ('btc_ma200', ?)", (json.dumps([day, v]),))
            return v
    except Exception:  # noqa: BLE001 - the row "long trend" is then grey (or yesterday's average)
        pass
    return old[1] if old and day - old[0] <= 3 else None


def src_btcminuta(now, con):
    from makrosit import collect as C
    K = parse_klines(C._json(f"{C.BNS}/klines?symbol=BTCUSDT&interval=1h&limit={KLINES}"))
    return build(K, now, oi=read_oi(con, K, now), liq=read_liq(con, now), fund=read_funding(con, now),
                 prem=C.field_series(con, "coinbase", ("premium",), now - 6 * D), ma200=ma200(con, now))


def load(path=None):
    """The newest stored report, or None (the pages; read-only, no network)."""
    from makrosit import collect as C
    con = C.ro(path)
    if con is None:
        return None
    try:
        return C.latest(con, "btcminuta")[1]
    except Exception:  # noqa: BLE001 - an unreadable database never takes a page down
        return None
    finally:
        con.close()
