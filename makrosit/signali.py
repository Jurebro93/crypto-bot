"""Signs on the chart and volume by price for the card "What this means for memecoins" (25.12.2026., vlasnik).

Source "signali" of the hourly macro pass (makrosit/collect.SOURCES). For every coin of MAKRO_SIG_COINS and the frames
1 h, 4 h and 1 day it reads the candles that finished since the last pass (Binance spot, keyless), stores them, finds the
signs in them (makrosit/znacajke.py) and writes one small state for the page. Requests for 6 coins: 6 an hour, 6 more every
4 hours, 6 more a day (186 a day); the first passes also load 1,000 candles for each coin and frame, at most FIRST_MAX a
pass. A coin that does not answer is skipped and catches up from its last stored candle.

Tables (never pruned; collect.tick clears only `snap`):
  si_k   finished candles
  si_s   signs; ts = when the sign became KNOWN. A stored sign is never moved, and none is added for a time already
         passed (kv si_mark:<coin>:<frame>), so the list is what one could have seen then.
  si_ob  order book balance per exchange (makrosit/zidovi.py)
kv "si_stanje": the state the page reads.

What the signs meant in the past is measured by hand (makrosit/signalpovijest.py) into signali_povijest.json; here it is only
read. MAKRO_SIG_COINS: "BTC,SOL,..." (coin = its USDT pair) or "NAME:PAIR" for another pair; any number of coins.

ANALYSIS ONLY: nothing that trades reads this.
"""
import json
import os
import re
import urllib.error
from typing import NamedTuple

from makrosit import znacajke as Z

H, D = 3600, 86400
FRAMES = {"1h": H, "4h": 4 * H, "1d": D}
AHEAD = {"1h": D, "4h": 3 * D, "1d": 7 * D}      # how long after a sign the past was followed; also how long it is "new"
COINS = "BTC,SOL,WIF,BONK,PENGU,TRUMP"
LOAD = 1000            # candles of the first load, and the window the signs are found in
FIRST_MAX = 12         # first loads in one pass
LATE = 3 * H           # no new candle for this long: the coin has no fresh data
PROF_H = 7 * 24
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "signali_povijest.json")
_HIST = {"v": None}

SCHEMA = """
CREATE TABLE IF NOT EXISTS si_k (sym TEXT, tf TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, qv REAL, tbq REAL,
    PRIMARY KEY (sym, tf, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS si_s (sym TEXT, tf TEXT, kind TEXT, ts INTEGER, price REAL,
    PRIMARY KEY (sym, tf, kind, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS si_ob (ts INTEGER, ex TEXT, band INTEGER, bid REAL, ask REAL, mid REAL,
    PRIMARY KEY (ts, ex, band)) WITHOUT ROWID;
"""


class Skup(NamedTuple):
    """Where one exchange's candles, signs and state live. Never mixed: a sign is a sign of the candles it was found in."""
    svijece: str
    znakovi: str
    oznaka: str
    stanje: str
    kupci: bool          # does a candle say who started the trades


STARO = Skup("si_k", "si_s", "si_mark", "si_stanje", True)
HL = Skup("hl_k", "hl_s", "hl_mark", "hl_stanje", False)          # 28.12.: makrosit/hlsignali.py


def coins(txt=None):
    """[(name, pair)] from the config, in its order, each once."""
    txt = os.environ.get("MAKRO_SIG_COINS") if txt is None else txt
    out = {}
    for x in (txt or COINS).upper().split(","):
        m = re.fullmatch(r"(\w{1,20})(?::(\w{3,30}))?", x.strip())
        if m:
            out.setdefault(m[1], m[2] or m[1] + "USDT")
    return list(out.items())


def history(mjesto=None):
    """The measured past, {} without the file."""
    if _HIST["v"] is None:
        try:
            with open(OUT) as f:
                _HIST["v"] = json.load(f)
        except (OSError, ValueError):
            _HIST["v"] = {}
    from makrosit import izvori
    # 28.12.: what a sign meant is told only by a past measured on the candles it was found in: the old file for the old signs, Hyperliquid's for the new ones
    if (izvori.od("signali_povijest.json", _HIST["v"]) == ("hyperliquid",)) != izvori.novo("signali"):
        return {}
    return izvori.datoteka("signali_povijest.json", _HIST["v"], mjesto)


def _get(con, k):
    r = con.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r[0] if r else None


def _candles(con, sym, tf, n=LOAD, t=STARO):
    # without the takers' part it is half of the volume, which moves nothing in znacajke; what would be made of it is left out in _profile
    return con.execute(f"SELECT ts,o,h,l,c,qv,{'tbq' if t.kupci else 'qv/2'} FROM {t.svijece} WHERE sym=? AND tf=? ORDER BY ts DESC LIMIT ?",
                       (sym, tf, n)).fetchall()[::-1]


def _fetch(con, now, pairs, frames=FRAMES, empty=None):
    """Read what has finished since the last pass (also makrosit/top30.py). (requests, answers, errors). empty: a set that
    gets the coins whose request succeeded without a new candle."""
    from makrosit import collect as C
    asked = good = first = silent = 0
    errs = []
    for tf, step in frames.items():
        for name, pair in pairs:
            last = con.execute("SELECT MAX(ts) FROM si_k WHERE sym=? AND tf=?", (name, tf)).fetchone()[0]
            if last is None:
                if first >= FIRST_MAX:
                    continue
                first += 1
            elif last + 2 * step > now:
                continue
            asked += 1
            try:
                rows = C._json(f"{C.BNS}/klines?symbol={pair}&interval={tf}&limit={LOAD}"
                               + (f"&startTime={(last + step) * 1000}" if last is not None else ""))
                if not isinstance(rows, list):
                    raise ValueError("not a list of candles")
            except Exception as e:  # noqa: BLE001 - one coin failing leaves the others
                errs.append(f"{name} {tf} {C._err(e)}")
                code = getattr(e, "code", None) if isinstance(e, urllib.error.HTTPError) else None
                silent += code != 400          # 400: this pair does not exist; anything else: the exchange itself
                if code in (418, 429) or silent >= 2:
                    return asked, good, errs   # it does not answer or asks for a rest: no waiting coin by coin
                continue
            silent = 0
            if last is None and not rows:
                errs.append(f"{name} {tf} no candles")
            rows = Z.parse_klines(rows, step, now)
            good += bool(rows)                 # an empty answer checked nothing
            if empty is not None and not rows:
                empty.add(name)
            con.executemany("INSERT OR IGNORE INTO si_k VALUES (?,?,?,?,?,?,?,?,?)", [(name, tf, *r) for r in rows])
            con.commit()
    return asked, good, errs


def _find(con, pairs, frames=FRAMES, t=STARO):
    """New signs of every series that grew. How many were added."""
    n = 0
    for name, _pair in pairs:
        for tf, step in frames.items():
            key = f"{t.oznaka}:{name}:{tf}"
            last = con.execute(f"SELECT MAX(ts) FROM {t.svijece} WHERE sym=? AND tf=?", (name, tf)).fetchone()[0]
            mark = int(_get(con, key) or 0)
            if last is None or last + step <= mark:
                continue
            new = [(name, tf, k, ts, p) for k, ts, p in Z.signals(_candles(con, name, tf, t=t), step) if ts > mark]
            con.executemany(f"INSERT OR IGNORE INTO {t.znakovi} VALUES (?,?,?,?,?)", new)
            con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, str(last + step)))
            con.commit()
            n += len(new)
    return n


def _profile(rows, now, kupci=True):
    """The page's volume by price of the last 7 days, None with missing hours or a coin that no longer trades."""
    rows = [r for r in rows if r[0] >= now // H * H - PROF_H * H]
    if len(rows) < 0.9 * PROF_H or rows[-1][0] + H < now - LATE:
        return None
    p = Z.profile(rows)
    if not p:
        return None
    if not kupci:
        return {"lo": p["lo"], "hi": p["hi"], "v": [round(x) for x in p["v"]], "n": None, "top": Z.busiest(p), "px": rows[-1][4], "at": rows[-1][0] + H, "net7": None, "net1": None}
    return {"lo": p["lo"], "hi": p["hi"], "v": [round(x) for x in p["v"]], "n": [round(x) for x in p["n"]],
            "top": Z.busiest(p), "px": rows[-1][4], "at": rows[-1][0] + H, "net7": Z.taker_net(rows),
            "net1": Z.taker_net([r for r in rows if r[0] >= rows[-1][0] - 23 * H])}


def state(con, now, pairs, t=STARO):
    """What the page needs, from stored rows only."""
    out = {"ts": now, "coins": [], "sig": [], "prof": {}}
    for name, _pair in pairs:
        tf = {}
        for f, step in FRAMES.items():
            rows = _candles(con, name, f, t=t)
            if not rows:
                continue
            c = [r[4] for r in rows]
            tf[f] = {"side": Z.mean_side(c, len(c) - 1), "at": rows[-1][0] + step}
            if f == "1h" and name != "BTC":
                p = _profile(rows, now, t.kupci)
                if p:
                    out["prof"][name] = p
        out["coins"].append({"s": name, "tf": tf})
        for f, k, ts, px in con.execute(f"SELECT tf, kind, ts, price FROM {t.znakovi} WHERE sym=? AND ts>?",
                                        (name, now - max(AHEAD.values()))):
            if ts > now - AHEAD[f]:
                out["sig"].append({"s": name, "tf": f, "k": k, "ts": ts, "px": px})
    out["sig"].sort(key=lambda x: -x["ts"])
    return out


def src_signali(now, con):
    pairs = coins()
    asked, good, errs = _fetch(con, now, pairs)
    n = _find(con, pairs)
    if not good and (errs or asked > 1):       # one coin that no longer trades answers with an empty list: no failure
        raise ValueError("; ".join(errs)[:100] or "no new candles")
    st = state(con, now, pairs)
    con.execute("INSERT OR REPLACE INTO kv VALUES ('si_stanje',?)", (json.dumps(st, separators=(",", ":")),))
    con.commit()
    out = {"req": asked, "new": n, "coins": len(pairs)}
    if errs:
        out["_errs"] = errs[:10]
    return out


def stored(con, t=STARO):
    """The state for the page, None before the first pass."""
    v = _get(con, t.stanje)
    return json.loads(v) if v else None


def fresh(c, tf, now):
    """Has this coin's series a candle as new as it should be?"""
    x = c["tf"].get(tf)
    return bool(x) and now - x["at"] < FRAMES[tf] + LATE


def past(coin, tf, kind, hist=None):
    """The measured past of one sign ({"n", "up", "upu", "v": "no" / "few" / "part" / "yes", "from", ...}), None = not measured."""
    return ((history() if hist is None else hist).get("cells") or {}).get(f"{coin}|{tf}|{kind}")
