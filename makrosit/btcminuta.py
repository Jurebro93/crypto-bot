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

24.12. (vlasnik: "Treba svaki dan gledati skok ili pad i od čega je"): the card always tells the LAST 24 HOURS. A sudden
move that began in them is told as a move ("mv"); otherwise the whole 24 hours are ("day": up, down or calm), and "days"
holds the last finished days and what carried each.

build() is pure (tests): the numbers and the verdict's name, no words. The words are in ui/btcminuta.py. The past
("what came next") comes from the committed btc_povijest.json (makrosit/btcpovijest.py, the same find_events), and by the
kind of move from btc_vrste.json (makrosit/btcvrste.py): past() and scale(), also pure.

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import statistics as st

from makrosit import btcpovijest as P

H, D = 3600, 86400
LOOK_H = 36            # the window of the measured history (makrosit/btcvrste.py)
DAY_H = 24             # the window of the card (24.12., vlasnik: every day, not the jump of the day before yesterday)
DAYS = 7               # finished days in the list "day by day"
DAY_MIN = 0.01         # a whole day that changed by less is calm (the usual day of the last year: 1.2 %)
DAY_SPOT = 0.04        # net taker buying of a whole day that counts (half of the days of the last year have more)
DAY_LIQ_X = 2          # forced closings of a whole day against the usual ones
SWING_H = 12           # a move without the sudden 3 h start: at most this long from start to extreme
MOVE_MIN = 0.03        # below this the day is calm
SPOT_STRONG, SPOT_WEAK = 0.10, 0.04      # net taker buying as a share of the volume
KEPT_OK, KEPT_LOW = 0.7, 0.3
GONE = 0.15            # no more than this left of the move: it is almost gone
PAST = -0.25           # a move given back by this much more than itself: the later one is the news
OI_UP, OI_HOT = 0.02, 0.05
FUND_HOT, FUND_NEG = 0.0003, -0.0001     # per 8 h
LIQ_MIN, LIQ_SIDE, LIQ_X = 10e6, 2 / 3, 4
LIQ_BIG = ("binance", "bybit")
PREM_DIFF = 0.0003
FRESH = 3 * H
HIST_MIN = 20          # fewer cases than this are never turned into a share
KLINES = 1000

_HIST = {"v": None}
VRSTE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "btc_vrste.json")
_VRSTE = {"v": None}


def history():
    if _HIST["v"] is None:
        try:
            with open(P.OUT) as f:
                _HIST["v"] = json.load(f)
        except (OSError, ValueError):
            _HIST["v"] = {}
    return _HIST["v"]


def vrste():
    if _VRSTE["v"] is None:
        try:
            with open(VRSTE) as f:
                _VRSTE["v"] = json.load(f)
        except (OSError, ValueError):
            _VRSTE["v"] = {}
    return _VRSTE["v"]


def past(d, v=None):
    """The past of moves of the SAME kind, or None on a calm day / without the file:
    {"kind", "base", "n", "up24", "up7", "alt24", "alt7", "few", "with": [k, n], "differs", "from"}.
    base: "big" = sudden moves of this kind, "wide" = the smaller ones counted too, "all" = every sudden move, because
    this kind has under HIST_MIN cases ("few": how many). kind None: no past of this kind can be told (forced closings
    were not recorded, so "squeeze" is compared with moves in which bets were being closed; mixed because of them has
    no past at all)."""
    mv = d.get("mv")
    v = vrste() if v is None else v
    x = v.get("up" if mv["sign"] > 0 else "down") if mv else None
    if not x:
        return None
    k, om = d["kind"], (d.get("oi") or {}).get("move")
    if k == "squeeze" or (k == "unclear" and om is not None and om <= -OI_UP):
        k = "closing"
    elif k == "nodata" or (k == "mixed" and (om is None or om < OI_UP)):
        k = None
    out = {"kind": k, "few": None, "with": x["with"], "differs": x["differs"], "from": v["from"][:4]}
    for base in ("big", "wide") if k else ():
        if x[base][k]["n"] >= HIST_MIN:
            return {**out, "base": base, **x[base][k]}
    return {**out, "base": "all", "few": x["wide"][k]["n"] if k else None, **x["big"]["all"]}


STEP = {"leverage": 1, "squeeze": 2, "closing": 2, "mixed": 3, "spot": 5}


def sign_of(d):
    """1 / -1: the direction the card tells (a sudden move, else the last 24 hours); 0 on a calm day."""
    return (d.get("mv") or d.get("day") or {}).get("sign", 0)


def scale(d):
    """(step, word) for the picture "leverage ... spot": step 1 (leverage) to 5 (spot), None when it cannot be told; word:
    the verdict's name, on a calm day what carried its 24 hours ("spot_up", "spot_dn", either
    with "_big" when it is strong, "lev", "both", "none")."""
    if d["kind"] != "calm":
        return STEP.get(d["kind"]), d["kind"]
    s, oi = d["spot"], d.get("oi")
    lev = bool(oi and oi["now"] >= OI_UP)
    if s["size"] == "none":
        return (2, "lev") if lev else (None, "none")
    if lev:
        return 3, "both"
    w = "spot_up" if s["btc"] > 0 else "spot_dn"
    return (5, w + "_big") if s["size"] == "strong" else (4, w)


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


def _size(K, s, e, sign):
    """In dollars, so a fall and the same way back up weigh the same."""
    return K[e][2] - K[s][1] if sign > 0 else K[s][1] - K[e][3]


def _ext(K, s, end, sign):
    """The index of the highest (lowest) hour in s..end-1."""
    end = min(end, len(K))
    return max(range(s, end), key=lambda k: K[k][2]) if sign > 0 else min(range(s, end), key=lambda k: K[k][3])


def _swing(K, lo, frm, signs=(1, -1)):
    """(size, sign, start) of the largest move of at most SWING_H hours that starts at or after `frm`, or None. A piece
    of a move that began before `lo` (left the window) is not a move of its own."""
    best = None
    for s in range(max(frm, lo), len(K)):
        for sign in signs:
            e = _ext(K, s, s + SWING_H, sign)
            x = _size(K, s, e, sign)
            if (best is None or x > best[0]) and not any(
                    _size(K, k, e, sign) > 1.1 * x for k in range(max(0, s - 2 * P.W), min(s, lo))):
                best = (x, sign, s)
    if best is None or best[0] < MOVE_MIN * K[best[2]][1]:
        return None
    x, sign, s = best
    while s > max(frm, lo) and _size(K, s - 1, _ext(K, s - 1, s - 1 + SWING_H, sign), sign) >= 0.9 * x:
        s -= 1          # a steady slide is told from where it began, not from its steepest hours
    return x, sign, _trim(K, s, _ext(K, s, s + SWING_H, sign), sign)


def _live_event(done, s, w, sign):
    """The hour in which the move s..w became a sudden one (the history's definition, without its 72 h rule)."""
    return next((i for i in range(s, min(w + P.W, len(done))) if P.sudden(done, i, sign)), None)


def find_move(K, now, look=LOOK_H):
    """The move the card tells, or None on a calm day: {"sign", "s" start, "w" the extreme within SWING_H hours of the
    start (what carried the move is measured over s..w), "e" the extreme until now (only the price line and the past),
    "ev" the hour it became sudden or None}. It is the largest move of the last `look` hours, unless a later one the
    other way is larger or went well past its start. A move merely given back stays, and the card says so first."""
    done = [r for r in K if r[0] + H <= now]
    lo = max(0, next((i for i, r in enumerate(K) if r[0] > now - look * H), len(K)) - P.W + 1)
    cur, frm, signs = None, lo, (1, -1)
    while True:
        b = _swing(K, lo, frm, signs)
        if b is None:
            return cur
        _x, sign, s = b
        w, e = _ext(K, s, s + SWING_H, sign), _ext(K, s, len(K), sign)
        new = {"sign": sign, "s": s, "w": w, "e": e, "ev": _live_event(done, s, w, sign)}
        if cur:
            base = K[cur["s"]][1]
            ext = K[cur["e"]][2 if cur["sign"] > 0 else 3]
            kept = (K[-1][4] - base) / (ext - base)
            if kept > PAST and _size(K, s, e, sign) <= 1.1 * abs(ext - base):
                return cur
        cur, frm, signs = new, e + 1, (-sign,)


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
    """Change of the open interest in BTC: over the move (t0..t1; None until the reading at or after t1 is stored, so
    the verdict does not flip on a half-measured move) and from before it until now; None without fresh rows."""
    last = max(oi, default=None)
    a = _at(oi, t0, H)
    if last is None or a is None or now - last > FRESH:
        return None
    b = _at(oi, t1, H) if last >= t1 else None
    return {"move": b / a - 1 if b else None, "now": oi[last] / a - 1}


def _liq(liq, t0, t1):
    """Forced closings of the hours t0..t1 (hour starts, t1 included). liq: {"h": {hour: {exchange: (long, short)}},
    "seen": {hour: set of the exchanges heard}}. Only the exchanges heard in most of these hours count, and "usual" is
    built from the same ones. "partial": neither of the two big ones was heard, so a small sum proves nothing."""
    hours = range(t0, t1 + 1, H)
    seen, rows = liq.get("seen") or {}, liq.get("h") or {}
    heard = {x for x in (*LIQ_BIG, "okx") if sum(x in seen.get(h, ()) for h in hours) * 2 > len(hours)}
    if not heard:
        return None

    def total(hs, side):
        return sum(v[side] for h in hs for x, v in rows.get(h, {}).items() if x in heard)
    past = [h for h in range(t0 - 7 * D, t0, H) if heard <= set(seen.get(h, ()))]
    lo, sh = total(hours, 0), total(hours, 1)

    def times(x, usual):
        return x / len(hours) / (usual / len(past)) if len(past) >= 48 and usual else None
    ul, us = total(past, 0), total(past, 1)
    return {"long": lo, "short": sh, "times": times(lo + sh, ul + us), "times_long": times(lo, ul),
            "times_short": times(sh, us), "partial": not heard & set(LIQ_BIG)}


def _judge_liq(lq, sign, much=LIQ_X):
    """Adds "size" (few / some / much), of the side that pushes the price or of both on a calm day, and "forced": much
    AND mostly that side. None instead of "few" when only the small exchange was heard."""
    if not lq:
        return None
    tot = lq["long"] + lq["short"]
    side, times = ((lq["short"], lq["times_short"]) if sign > 0 else (lq["long"], lq["times_long"]) if sign < 0
                   else (tot, lq["times"]))
    big, odd = side >= LIQ_MIN, times is None or times >= much
    size = "much" if big and odd else "some" if big or (odd and times is not None) else "few"
    if lq["partial"] and size != "much":
        return None
    return {**lq, "size": size, "forced": size == "much" and (not sign or side / tot >= LIQ_SIDE)}


def _prem(prem, t0, t1):
    """The Coinbase gap during t0..t1 minus its own median of the three days before."""
    during = [v for t, v in prem if t0 <= t <= t1 + H]
    norm = [v for t, v in prem if t0 - 3 * D <= t < t0]
    if not during or len(norm) < 24:
        return None
    return sum(during) / len(during) - st.median(norm)


def _verdict(sign, spot, oi, liq):
    s = spot * sign >= SPOT_STRONG
    lev = bool(oi and oi["move"] is not None and oi["move"] >= OI_UP)
    sq = bool(liq and liq["forced"])
    waits = bool(oi and oi["move"] is None)      # the reading after the extreme comes with the next hour
    if liq is None and (oi is None or (waits and not s)):
        return "nodata"
    if s:
        return "mixed" if sq or lev else "spot"
    if sq:
        return "squeeze"
    if lev:
        return "leverage"
    return "nodata" if waits else "unclear"


def _whole(rows, sign, oi, liq):
    """What carried a whole day, by the day's own limits: spot, leverage (new bets), squeeze (forced), closing (bets were
    closed, nobody was seen to be forced), mixed, unclear or nodata."""
    if oi is None and liq is None:
        return "nodata"
    s = (_flow(rows)[1] or 0) * sign >= DAY_SPOT
    sq, chg = bool(liq and liq["forced"]), oi["now"] if oi else 0
    if s:
        return "mixed" if sq or chg >= OI_UP else "spot"
    return "squeeze" if sq else "leverage" if chg >= OI_UP else "closing" if chg <= -OI_UP else "unclear"


def day_row(rows, oi, liq):
    """One day of the list: {"t", "chg", "sign", "kind", "sq", "turn"}. The day's sudden part tells what carried it when
    it has one (the same limits as the card), else the whole day. turn: a calm day that went far and came back."""
    t0, t1 = rows[0][0], rows[-1][0]
    o, end = rows[0][1], t1 + H
    chg = rows[-1][4] / o - 1
    sign = (chg > 0) - (chg < 0) if abs(chg) >= DAY_MIN else 0
    out = {"t": t0, "chg": chg, "sign": sign, "kind": "calm", "sq": False, "turn": 0}
    if not sign:
        up, dn = max(r[2] for r in rows) / o - 1, 1 - min(r[3] for r in rows) / o
        out["turn"] = 0 if max(up, dn) < MOVE_MIN else 1 if up >= dn else -1
        return out
    known = {t: v for t, v in oi.items() if t <= end}
    b = _swing(rows, 0, 0, (sign,))
    if b:
        s = b[2]
        w = _ext(rows, s, s + SWING_H, sign)
        lq = _judge_liq(_liq(liq, rows[s][0], rows[w][0]), sign)
        k = _verdict(sign, _flow(rows[s:w + 1])[1] or 0, _oi(known, rows[s][0], rows[w][0] + H, end), lq)
        if k not in ("unclear", "nodata"):
            return {**out, "kind": k, "sq": bool(lq and lq["forced"])}
    lq = _judge_liq(_liq(liq, t0, t1), sign, DAY_LIQ_X)
    return {**out, "kind": _whole(rows, sign, _oi(known, t0, end, end), lq), "sq": bool(lq and lq["forced"])}


def day_rows(K, oi, liq):
    """The last DAYS finished UTC days and today so far (from its third hour), the newest first. "part": today."""
    by = {}
    for r in K:
        by.setdefault(r[0] // D, []).append(r)
    last = K[-1][0] // D
    out = [{**day_row(by[last], oi, liq), "part": True}] if len(by[last]) >= 3 else []
    return out + [{**day_row(by[k], oi, liq), "part": False} for k in range(last - 1, last - 1 - DAYS, -1) if len(by.get(k, ())) == 24]


def _hist(mv, K, now, price):
    """(the measured past of moves like this one, at the measured age at or below the real one; or None, why not:
    "forming" its sudden hour is not over, "soon" another one was less than 72 h before, "slow" not sudden)."""
    i, sign = mv["ev"], mv["sign"]
    if i is None:
        n = len(K) - 1
        return None, "forming" if K[n][0] + H > now and mv["s"] <= n < mv["w"] + P.W and P.sudden(K, n, sign) else "slow"
    if i not in P.find_events([r for r in K if r[0] + H <= now], sign):
        return None, "soon"
    age = P.age_key(max(0, int((now - K[i][0]) // H) - 1))      # finished hours since the event's hour
    x = ((history().get("up" if sign > 0 else "down") or {}).get("ages") or {}).get(str(age))
    if not x:
        return None, "none"
    s = i - P.W + 1                                             # start and extreme exactly as the history counts them
    base, ext = K[s][1], K[_ext(K, s, len(K), sign)][2 if sign > 0 else 3]
    kept = (price - base) / (ext - base)
    t = P.third(kept) if kept > 0 else None
    return {"age": age, "n": x["n"], "up24": x["up24"], "up7": x["up7"], "third": t,
            "first": x["thirds"][t] if t is not None else None,
            "usual": history().get("usual"), "from": (history().get("from") or "")[:4]}, None


def build(K, now, oi=None, liq=None, fund=None, prem=None, ma200=None):
    """The report from what was known at `now`. K: parse_klines rows; oi: {hour: BTC}; liq: see _liq; fund: the last
    funding per 8 h or None; prem: [(ts, gap)]; ma200: the 200-day average or None. Later rows are never read."""
    K = [r for r in K if r[0] <= now]
    if len(K) < LOOK_H + 24 or now - K[-1][0] > 2 * H:
        raise ValueError("nema svježih svijeća")
    oi = {t: v for t, v in (oi or {}).items() if t <= now}
    prem = [(t, v) for t, v in prem or [] if t <= now]
    price = K[-1][4]
    mv = find_move(K, now, DAY_H)
    out = {"ts": int(now), "price": price, "ma200": ma200,
           "fund": fund, "pts": [[r[0], r[4]] for r in K if r[0] > now - DAY_H * H],
           "chg24": price / K[-(24 if now - K[-1][0] >= H / 2 else 25)][1] - 1, "days": day_rows(K, oi, liq or {})}
    rng = [max(r[2] for r in K[i - 24:i]) / min(r[3] for r in K[i - 24:i]) - 1
           for i in range(len(K), max(24, len(K) - 30 * 24), -24)]
    out["range"], out["range_n"] = st.median(rng), len(rng)
    sign = mv["sign"] if mv else 0
    # without one the last 24 hours, from the hour's start nearest to 24 hours ago
    s, w = (mv["s"], mv["w"]) if mv else (len(K) - (24 if now - K[-1][0] >= H / 2 else 25), len(K) - 1)
    t0, t1 = K[s][0], K[w][0]
    net, share, usd = _flow(K[s:w + 1])
    share = share or 0.0
    out["spot"] = {"btc": net, "usd": usd, "share": share,
                   "size": "strong" if abs(share) >= SPOT_STRONG else "weak" if abs(share) >= SPOT_WEAK else "none"}
    out["oi"] = _oi(oi, t0, t1 + H, now)
    out["prem"] = None
    d = _prem(prem, t0, t1)
    if d is not None:
        out["prem"] = "up" if d >= PREM_DIFF else "down" if d <= -PREM_DIFF else "same"
    lq = _liq(liq or {}, t0, t1)
    if not mv:       # no sudden move: the whole 24 hours, up, down or calm
        chg = price / K[s][1] - 1
        sign = (chg > 0) - (chg < 0) if abs(chg) >= DAY_MIN else 0
        out["liq"] = _judge_liq(lq, 0, DAY_LIQ_X)
        side = _judge_liq(lq, sign, DAY_LIQ_X) if sign else None
        out["day"] = {"sign": sign, "chg": chg, "p0": K[s][1], "t0": t0, "forced": bool(side and side["forced"])}
        out.update(kind=_whole(K[s:], sign, out["oi"], side) if sign else "calm", mv=None, kept=None, hist=None, why=None, past=None)
        return out
    out["liq"] = lq = _judge_liq(lq, sign)
    e = mv["e"]
    ext = K[e][2] if sign > 0 else K[e][3]
    out["mv"] = {"sign": sign, "t0": t0, "p0": K[s][1], "t1": K[e][0], "p1": ext, "pct": ext / K[s][1] - 1,
                 "kept": (price - K[s][1]) / (ext - K[s][1])}
    out["kind"] = _verdict(sign, share, out["oi"], lq)
    out["kept"] = None
    if w < len(K) - 1 and share * sign >= SPOT_WEAK:
        out["kept"] = 1 + _flow(K[w + 1:])[0] / net
    out["hist"], out["why"] = _hist(mv, K, now, price)
    out["past"] = past(out)
    return out


# ---------- the stored sources ------------------------------------------------------------------------------------------

def read_oi(con, K, now):
    """{hour: open interest in BTC}: the stored USD value / the price at that hour's start."""
    px = {r[0]: r[1] for r in K}
    try:
        rows = con.execute("SELECT hour, oi FROM lk_h WHERE sym='BTC' AND oi > 0 AND hour BETWEEN ? AND ?",
                           (int(now - (DAYS + 2) * D), int(now))).fetchall()
    except Exception:  # noqa: BLE001 - no table yet
        return {}
    return {h: v / px[h] for h, v in rows if px.get(h)}


def read_liq(con, now):
    """BTC's forced closings per hour and exchange, and which exchanges were heard in each hour (see _liq)."""
    since = int(now - 10 * D)
    rows, seen = {}, {}
    for h, lo, sh in con.execute("SELECT hour, long_usd, short_usd FROM liq_h WHERE inst='BTC-USDT' AND hour "
                                 "BETWEEN ? AND ?", (since, int(now))):
        rows.setdefault(h, {})["okx"] = (lo or 0, sh or 0)
    try:
        for h, ex, lo, sh in con.execute("SELECT hour, ex, long_usd, short_usd FROM liq_x WHERE coin='BTC' AND hour "
                                         "BETWEEN ? AND ?", (since, int(now))):
            rows.setdefault(h, {})[ex] = (lo or 0, sh or 0)
        for h, ex, sec in con.execute("SELECT hour, ex, secs FROM liq_cov WHERE hour BETWEEN ? AND ?", (since, int(now))):
            if (sec or 0) >= min(1800, (now - h) / 2):
                seen.setdefault(h, set()).add(ex)
    except Exception:  # noqa: BLE001 - the websocket tables are optional
        pass
    for (t,) in con.execute("SELECT ts FROM snap WHERE src='okx_liq' AND ok=1 AND ts BETWEEN ? AND ?",
                            (since, int(now) + H)):
        for k in (0, 1):      # a pass reads everything since the one before it: its hour and the one before are covered
            seen.setdefault(t // H * H - k * H, set()).add("okx")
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
