"""BTC's last day in one stored report, for the card "Bitcoin in a minute" (23.12.2026., vlasnik: "Kako znati jel pumpa
btca došla sa spota ili sa leverage"; "ovakav mini report želim vidjeti kada se prijavim u app").

28.12.: every number comes from an exchange that lets us show it (Hyperliquid's public data), and the card says only what can be counted
there: did new bets with borrowed money come while the price moved, were they closed, or did little change (makrosit/oklade.py). Whether
ordinary buying carried a move it no longer says. We measured the two signs one exchange offers for that, the perpetual's premium
against the spot index since 2023 and its trading against the ordinary pair since 2025: both named a side as often on calm days as in
real moves, and nothing followed from them (72 looks, no confirmed one, 2 weak hints where chance gives 3 or 4).

Source "btcminuta" of the hourly macro pass (makrosit/collect.SOURCES, right after "hyperliquid"). Rules only: no AI, nothing paid.
Network: ONE request an hour (1 h candles) and one more a day (daily candles for the 200-day average). The rest is stored:
  open bets, fee   okl (makrosit/oklade.py), in BTC, so a rise of the price alone never looks like new bets
  who trades       tok_h (makrosit/hltok.py): who started more of the trading, from the first hour we listen
A source that is missing or late becomes None and the card says so; nothing is filled in.

24.12. (vlasnik: "Treba svaki dan gledati skok ili pad i od čega je"): the card always tells the LAST 24 HOURS. A sudden
move that began in them is told as a move ("mv"); otherwise the whole 24 hours are ("day": up, down or calm), and "days"
holds the last finished days and what the bets did on each.

build() is pure (tests): the numbers and the verdict's name, no words. The words are in ui/btcminuta.py. What came after such moves is
counted on the same exchange (makrosit/hlpovijest.py, committed as btc_hl.json).

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import statistics as st
import time
import urllib.error

from makrosit import oklade as O

H, D = 3600, 86400
LOOK_H = 36            # hours needed before the card says anything
DAY_H = 24             # the window of the card (24.12., vlasnik: every day, not the jump of the day before yesterday)
DAYS = 7               # finished days in the list "day by day"
DAY_MIN = 0.01         # a whole day that changed by less is calm
SWING_H = 12           # a move: at most this long from start to extreme
W = 3                  # hours looked back for where a move began
MOVE_MIN = 0.03        # below this the day has no sudden move
GONE = 0.15            # no more than this left of the move: it is almost gone
PAST = -0.25           # a move given back by this much more than itself: the later one is the news
FUND_HOT, FUND_NEG = 0.0003, -0.0001     # per 8 h
HIST_MIN = 20          # fewer cases than this are never turned into a share
CANDLES_D = 33         # days of hourly candles asked for
MUCH = 2               # this many times the limit: the last step of the picture
REST_S = 60            # the exchange refuses (429) when all our readers together asked too much in a minute: then once more after this long

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "btc_hl.json")
_HIST = {"v": None}


def history(mjesto=None):
    if _HIST["v"] is None:
        try:
            with open(OUT) as f:
                _HIST["v"] = json.load(f)
        except (OSError, ValueError):
            _HIST["v"] = {}
    from makrosit import izvori
    return izvori.datoteka("btc_hl.json", _HIST["v"], mjesto)


vrste = history        # {"from", "up": {"n", "up24", "up7", "with": [k, n]}, "down": ..., "usual"}; the name makrosit/zakljucak.py knows


def counted(K, now, mv, price):
    """Is the move the card tells one of those its past was counted by (makrosit/hlpovijest.events: a finished 4 h candle that closed MOVE_MIN or more from the open
    12 hours before its end, the first in three days)? None: yes. Else why not: "forming" the candle that would make it one is not over, "soon" another one was less than
    three days before, "small" no candle until the move's extreme closed that far away. That need not mean a small move: the card tells it from extreme to extreme on 1 h
    candles, so one that took longer than 12 hours, or that only made up for a fall right before it, is "small" here too. Replayed on 4,208 hours, 1,381 of them told a
    move: 419 are compared, 253 "soon", 72 "forming", 637 "small" (161 of these still stood 3 % or more from their start, so no text may call them small)."""
    from makrosit import hlpovijest as P
    by, sign, t0, t1 = {}, mv["sign"], K[mv["s"]][0], K[mv["e"]][0] + H
    for r in K:
        if r[0] + H <= now:
            by.setdefault(r[0] // P.CAN * P.CAN, []).append(r)
    rows = [(t, x[0][1], max(r[2] for r in x), min(r[3] for r in x), x[-1][4]) for t, x in sorted(by.items()) if len(x) == P.CAN // H]
    hit = [i for i in range(P.N - 1, len(rows)) if rows[i][0] + P.CAN > t0 and rows[i][0] < t1 and rows[i][0] - rows[i - P.N + 1][0] == (P.N - 1) * P.CAN
           and sign * (rows[i][4] / rows[i - P.N + 1][1] - 1) >= P.STEP]
    if hit:
        return None if set(hit) & set(P.events(rows, sign)) else "soon"
    run = int(now) // P.CAN * P.CAN                              # the candle that is not over yet
    first = next((r[1] for r in rows if r[0] == run - (P.N - 1) * P.CAN), None)
    return "forming" if run < t1 and first and sign * (price / first - 1) >= P.STEP else "small"


def past(d, v=None):
    """What followed every sudden move in this direction, or None on a day without one / without the file / for a move of another kind than the counted ones (d["why"]):
    {"n", "up24", "up7", "usual": {...}, "from"}. Not split by what the bets did: that has no past yet."""
    mv = d.get("mv")
    v = history(d.get("_mjesto")) if v is None else v
    x = v.get("up" if mv["sign"] > 0 else "down") if mv and v and not d.get("why") else None
    return {"n": x["n"], "up24": x["up24"], "up7": x["up7"], "usual": v["usual"], "from": v["from"][:4]} if x else None


def sign_of(d):
    """1 / -1: the direction the card tells (a sudden move, else the last 24 hours); 0 on a calm day."""
    return (d.get("mv") or d.get("day") or {}).get("sign", 0)


def scale(d):
    """(step, word) for the picture "bets closed ... new bets": step 1 to 5 (3: nothing unusual), None without a reading; word: what
    the bets did ("leverage" new ones came, "closing", "flat", "usual", "nodata"), also on a calm day."""
    b = d.get("bets") or {}
    k = b.get("kind") or "nodata"
    if k == "nodata":
        return None, k
    far = abs(b["chg"]) >= MUCH * b["lim"]
    return {"flat": 3, "usual": 3, "leverage": 5 if far else 4, "closing": 1 if far else 2}[k], k


def parse_candles(rows):
    """[(hour, o, h, l, c, volume)] ascending."""
    out = {}
    for r in rows or []:
        try:
            v = (int(r["t"]) // 1000, *(float(r[k]) for k in "ohlcv"))
        except (TypeError, ValueError, KeyError):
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
                    _size(K, k, e, sign) > 1.1 * x for k in range(max(0, s - 2 * W), min(s, lo))):
                best = (x, sign, s)
    if best is None or best[0] < MOVE_MIN * K[best[2]][1]:
        return None
    x, sign, s = best
    while s > max(frm, lo) and _size(K, s - 1, _ext(K, s - 1, s - 1 + SWING_H, sign), sign) >= 0.9 * x:
        s -= 1          # a steady slide is told from where it began, not from its steepest hours
    return x, sign, _trim(K, s, _ext(K, s, s + SWING_H, sign), sign)


def find_move(K, now, look=DAY_H):
    """The move the card tells, or None on a calm day: {"sign", "s" start, "e" its extreme until now, "w" the extreme within SWING_H hours of the start (by
    which it was found)}. It is the largest move of the last `look` hours, unless a later one the other way is larger or went well past its start. A move
    merely given back stays. Whatever is said about the move is counted over s..e, the hours the card tells: in 315 of 1,381 replayed hours it went on after "w"."""
    lo = max(0, next((i for i, r in enumerate(K) if r[0] > now - look * H), len(K)) - W + 1)
    cur, frm, signs = None, lo, (1, -1)
    while True:
        b = _swing(K, lo, frm, signs)
        if b is None:
            return cur
        _x, sign, s = b
        w, e = _ext(K, s, s + SWING_H, sign), _ext(K, s, len(K), sign)
        if cur:
            base = K[cur["s"]][1]
            ext = K[cur["e"]][2 if cur["sign"] > 0 else 3]
            kept = (K[-1][4] - base) / (ext - base)
            if kept > PAST and _size(K, s, e, sign) <= 1.1 * abs(ext - base):
                return cur
        cur, frm, signs = {"sign": sign, "s": s, "w": w, "e": e}, e + 1, (-sign,)


def day_row(rows, pts, now):
    """One day of the list: {"t", "chg", "sign", "kind", "turn"}. turn: a calm day that went far and came back."""
    o, chg = rows[0][1], rows[-1][4] / rows[0][1] - 1
    sign = (chg > 0) - (chg < 0) if abs(chg) >= DAY_MIN else 0
    out = {"t": rows[0][0], "chg": chg, "sign": sign, "kind": "calm", "turn": 0}
    if sign:
        end = rows[-1][0] + H
        return {**out, "kind": (O.verdict(pts, rows[0][0], min(end, now), min(now, end + H), whole=end <= now) or {}).get("kind", "nodata")}
    up, dn = max(r[2] for r in rows) / o - 1, 1 - min(r[3] for r in rows) / o
    out["turn"] = 0 if max(up, dn) < MOVE_MIN else 1 if up >= dn else -1
    return out


def day_rows(K, pts, now):
    """The last DAYS finished UTC days and today so far (from its third hour), the newest first. "part": today."""
    by = {}
    for r in K:
        by.setdefault(r[0] // D, []).append(r)
    last = K[-1][0] // D
    out = [{**day_row(by[last], pts, now), "part": True}] if len(by[last]) >= 3 else []
    return out + [{**day_row(by[k], pts, now), "part": False} for k in range(last - 1, last - 1 - DAYS, -1) if len(by.get(k, ())) == 24]


def build(K, now, pts=None, scope="one", since=None, fund=None, who=None, ma200=None):
    """The report from what was known at `now`. K: parse_candles rows; pts: {ts: open bets}, scope: "one" exchange or "all"
    (oklade.points); since: the first reading ever stored; fund: the last fee per 8 h or None; who: a function (first hour, end) -> hltok.who_between() or None; ma200: the
    200-day average or None. Later rows are never read."""
    now = int(now)
    K = [r for r in K if r[0] <= now]
    if len(K) < LOOK_H + 24 or now - K[-1][0] > 2 * H:
        raise ValueError("nema svježih svijeća")
    pts = O.sure({t: v for t, v in (pts or {}).items() if t <= now}, max(r[2] for r in K[-2:]) / min(r[3] for r in K[-2:]) - 1 >= MOVE_MIN)
    price, back = K[-1][4], 24 if now - K[-1][0] >= H / 2 else 25
    mv = find_move(K, now)
    lo, hi = min(K[-back:], key=lambda r: r[3]), max(K[-back:], key=lambda r: r[2])
    out = {"ts": now, "price": price, "ma200": ma200, "fund": fund, "scope": scope, "since": since, "pts": [[r[0], r[4]] for r in K if r[0] > now - DAY_H * H],
           "chg24": price / K[-back][1] - 1, "days": day_rows(K, pts, now),
           "lo24": [lo[0], lo[3]], "hi24": [hi[0], hi[2]]}          # 29.12. (ui/danas.py): the hour and the price of both ends of chg24's hours; the closes in "pts" miss them
    rng = [max(r[2] for r in K[i - 24:i]) / min(r[3] for r in K[i - 24:i]) - 1
           for i in range(len(K), max(24, len(K) - 30 * 24), -24)]
    out["range"], out["range_n"] = st.median(rng), len(rng)
    s, e = (mv["s"], mv["e"]) if mv else (len(K) - back, len(K) - 1)
    t0, t1 = K[s][0], min(K[e][0] + H, now)
    chg = price / K[s][1] - 1
    sign = mv["sign"] if mv else (chg > 0) - (chg < 0) if abs(chg) >= DAY_MIN else 0
    out["bets"] = O.verdict(pts, t0, t1, now)
    out["kind"] = (out["bets"] or {}).get("kind", "nodata") if sign else "calm"
    out["who"] = who(t0, t1 // H * H) if who else None
    out["mv"] = out["day"] = None
    if mv:
        ext = K[mv["e"]][2 if sign > 0 else 3]
        out["mv"] = {"sign": sign, "t0": t0, "p0": K[s][1], "t1": K[mv["e"]][0], "p1": ext, "pct": ext / K[s][1] - 1,
                     "kept": (price - K[s][1]) / (ext - K[s][1])}
    else:
        out["day"] = {"sign": sign, "chg": chg, "p0": K[s][1], "t0": t0}
    out["why"] = counted(K, now, mv, price) if mv else None
    out["hist"] = past(out)
    return out


# ---------- the stored sources ------------------------------------------------------------------------------------------

def candles(interval, start, now):
    """Bitcoin's candles from `start` on. Refused (429), it is asked once more after a rest: this is the first card of the app, and the next pass is an hour away. Any
    other failure is left to that pass, like everywhere in the collector."""
    from makrosit import collect as C
    body = {"type": "candleSnapshot", "req": {"coin": "BTC", "interval": interval, "startTime": int(start) * 1000, "endTime": int(now) * 1000}}
    try:
        got = C._json(C.HL, body=body)
    except urllib.error.HTTPError as e:
        if e.code != 429:
            raise
        time.sleep(REST_S)
        got = C._json(C.HL, body=body)
    return parse_candles(got)


def ma200(con, now):
    """The mean of the last 200 finished daily closes; read once a UTC day (kv), a failure keeps yesterday's."""
    day = int(now) // D
    r = con.execute("SELECT v FROM kv WHERE k='btc_ma200_hl'").fetchone()
    old = json.loads(r[0]) if r else None
    if old and old[0] == day:
        return old[1]
    try:
        cl = [r[4] for r in candles("1d", (day - 201) * D, now) if r[0] // D < day][-200:]
        if len(cl) == 200:
            v = sum(cl) / 200
            con.execute("INSERT OR REPLACE INTO kv VALUES ('btc_ma200_hl', ?)", (json.dumps([day, v]),))
            return v
    except Exception as e:  # noqa: BLE001 - the row "long trend" is then grey (or yesterday's average)
        print(f"btcminuta: prosjek 200 dana: {type(e).__name__} {getattr(e, 'code', '')}".rstrip(), flush=True)
    return old[1] if old and day - old[0] <= 3 else None


def src_btcminuta(now, con):
    from makrosit import hltok, izvori
    now = int(now)
    O.save_hl(con)          # first: open bets have no other past, so they are kept even when the candles do not answer
    K = candles("1h", now - CANDLES_D * D, now)
    rest = {"since": O.since(con), "fund": O.funding(con, "BTC", now), "ma200": ma200(con, now), "who": lambda a, b: hltok.who_between(con, "BTC", a, b)}

    def made(wide):
        pts, scope = O.points(con, "BTC", now, wide=wide)
        return build(K, now, pts=pts, scope=scope, **rest)
    out = made(all(izvori.smije(("coingecko",), m) for m in izvori.MJESTA))          # one row serves every place: switched off in one of them, one exchange speaks
    if out["scope"] == "all" and not scale(out)[0]:          # their list did not answer this hour: the one exchange we read ourselves may still know, and the card says that it is one
        one = made(False)
        out = one if scale(one)[0] else out
    out["_iz"] = ["hyperliquid"] + (["coingecko"] if out["scope"] == "all" else [])          # makrosit/izvori.py: whose numbers this row is made of
    return out


def load(path=None, mjesto="javno", kad=None):
    """The newest stored report as this place may read it (makrosit/izvori), or None (the pages; read-only, no network). kad: the one nearest to that moment, at most an
    hour away."""
    from makrosit import collect as C
    from makrosit import izvori
    con = C.ro(path)
    if con is None:
        return None
    try:
        d = izvori.procisti("btcminuta", C.near(con, "btcminuta", kad, H) if kad else C.latest(con, "btcminuta")[1], mjesto)
        return {**d, "_mjesto": mjesto} if d else None
    except Exception:  # noqa: BLE001 - an unreadable database never takes a page down
        return None
    finally:
        con.close()
