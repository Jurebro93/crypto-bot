"""When the price bounced after a fall: BTC and ETH (18.12.2026., vlasnik: "na temelju povijesnih podataka
tih elemenata ... i korelacije pokušati predvidjeti kretanje tržišta, odnosno kad će se cijena Bitcoina odbiti, tako i
Ethereuma"; "da, napravi mjerenje odbijanja za BTC i ETH"). 28.12.2026.: measured again on prices we may show, so it begins in
2023 instead of 2021, and the liquidation pools are no longer among the signs (their source went).

What is measured. A DIP DAY is a finished day whose close is at least DIP below the highest close of the last LOOK days.
Its OUTCOME is what the price did first in the next HORIZON days: rose by MOVE from that close (a bounce, 1) or fell by
the same factor (0); a day that did neither, or both on one day, is not decided and is left out (counted). The barriers
are symmetric in log price, so a price without drift bounces half the time: the base rate is read against 50 %.

The signs (the value known at the close of the dip day, nothing later):
  fund   the mean funding rate of the last 3 days (this exchange's perpetual contract of the coin, set every hour)
  vol    the mean volume of the last 3 days against the median of the 30 days before them (the same contract)
  fng    Fear & Greed of the day (alternative.me)
  dd     how deep the dip is (close against the LOOK-day high)
  m2     the US money supply's change over 3 months, the newest month PUBLISHED by that day (a month's figure comes out
         about four weeks after it ends: M2_LAG_D)
  inf    the macro influencers' mood of the day (makrosit/korelacije.load_influencers; about half a year)

The test of one sign: the rank correlation of its value with the outcome over the decided dip days. Found on the OLDER
part, confirmed on the NEWER: the days are split in time (SPLIT of them older); a sign is "reliable" only when the
older part's 99 % moving-block bootstrap interval leaves zero out AND the newer part, which had no say in that, shows
the same direction with a 90 % interval that leaves zero out too. Dip days come in runs and their outcomes overlap, so
the bootstrap draws blocks of BLOCK days in time order. Under MIN_N decided days nothing is said. The low and the high
third of a sign (by its values on the dip days) are shown with their bounce share as an illustration.

Sources, all free and keyless, read once a night: Hyperliquid's public API (daily candles and hourly funding of its BTC and
ETH contracts since its own trading began on 26 Feb 2023; makrosit/hlsvijece.py says why nothing earlier is used) and
alternative.me. A usual night asks 2 + 2 + 1 times. The past of the funding (hourly since 12 May 2023) is 63 requests a coin,
FUND_PASS a night, so it is complete after five nights; until then the sign "fund" is left out. M2 and the influencers are read
from what the macro collector already stores. The rows go into od_d / od_v under names of their own ("hl:BTC"); the rows of the
source used until 28.12.2026. stay where they are and are not read. Nothing is pruned (about 1,400 days a coin, 32,000 fundings
a coin).

ANALYSIS ONLY: nothing here feeds an entry, an exit, the demo or real money; the page says it is not a signal.
"""
import calendar

from makrosit import collect as C
from makrosit import hlsvijece as L

D = 86400
COINS = ("BTC", "ETH")
DATA_FROM = calendar.timegm((2023, 2, 26, 0, 0, 0))  # the first day with trades of the exchange itself
TEST_FROM = calendar.timegm((2023, 4, 1, 0, 0, 0))   # 34 days of run-in: what the signs look back on
DIP = 0.10
LOOK = 30
MOVE = 0.10
HORIZON = 30
SPLIT = 0.6
BLOCK = 30
MIN_N = 150
B = 1000                # bootstrap resamples (tests lower it)
EPISODE_GAP_D = 7
M2_LAG_D = 28
FUND_PASS, FUND_PAGE = 30, 500      # requests of funding a night, points in a full answer
FEATS = ("fund", "vol", "fng", "dd", "m2", "inf")
FNG = "https://api.alternative.me/fng/?limit=0&format=json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS od_d (sym TEXT, day INTEGER, o REAL, h REAL, l REAL, c REAL, vol REAL,
    PRIMARY KEY (sym, day));
CREATE TABLE IF NOT EXISTS od_v (key TEXT, ts INTEGER, value REAL, PRIMARY KEY (key, ts));
"""


def ensure(con):
    con.executescript(SCHEMA)


# ---------- reading the sources ---------------------------------------------------------------------------------------

def _reader(net=None):
    """The one reader of the exchange (its pace), over the collector's own network call, without a cache and without a second
    try: the next pass is the retry, as for every source here."""
    import tempfile
    return L.Reader(tempfile.gettempdir(), net=net or (lambda body: C._json(C.HL, body=body)), tries=1)


def candles(con, now, r=None):
    """The finished daily candles of each coin (from the last stored day on); the errors."""
    r, errs = r or _reader(), []
    for coin in COINS:
        try:
            last = con.execute("SELECT MAX(day) FROM od_d WHERE sym = ?", (f"hl:{coin}",)).fetchone()[0]
            start = last - 2 * D if last else DATA_FROM
            got = r.ask({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1d", "startTime": start * 1000,
                                                           "endTime": int(now) * 1000}}, L.weight((int(now) - start) // D + 1))
            if not isinstance(got, list):
                raise ValueError("not a list of candles")
            rows = L.parse(got, D, now)
            con.executemany("INSERT OR REPLACE INTO od_d VALUES (?,?,?,?,?,?,?)",
                            [(f"hl:{coin}", *x[:6]) for x in (rows if last else L.own(rows))])
        except Exception as e:  # noqa: BLE001 - one coin never stops the other
            errs.append(f"svijeće {coin}: {C._err(e)}")
    con.commit()
    return errs


def funding(con, now, r=None, most=FUND_PASS):
    """The hourly funding of each coin from the last stored one on, oldest first, at most `most` requests; the errors."""
    r, errs = r or _reader(), []
    for coin in COINS:
        key = f"hlfund:{coin}"
        try:
            while most > 0:
                last = con.execute("SELECT MAX(ts) FROM od_v WHERE key = ?", (key,)).fetchone()[0]
                most -= 1
                got = r.ask({"type": "fundingHistory", "coin": coin, "startTime": ((last or DATA_FROM - 1) + 1) * 1000,
                             "endTime": int(now) * 1000}, 20 + FUND_PAGE // 20)
                pts = [(key, int(x["time"]) // 1000, C._f(x.get("fundingRate"))) for x in got if isinstance(x, dict) and x.get("time")]
                con.executemany("INSERT OR REPLACE INTO od_v VALUES (?,?,?)", [p for p in pts if p[2] is not None])
                con.commit()
                if len(got) < FUND_PAGE:
                    break
        except Exception as e:  # noqa: BLE001
            errs.append(f"funding {coin}: {C._err(e)}")
    return errs


def fng_history(con, get=None):
    get = get or C._json
    d = get(FNG)
    pts = []
    for r in (d.get("data") or []) if isinstance(d, dict) else []:
        t, v = C._f(r.get("timestamp")), C._f(r.get("value"))
        if t and v is not None:
            pts.append(("fng", int(t) // D * D, v))
    con.executemany("INSERT OR REPLACE INTO od_v VALUES (?,?,?)", pts)
    con.commit()
    return len(pts)


def load_days(con, coin):
    """[(day, o, h, l, c, vol)] ascending."""
    return [tuple(r) for r in con.execute("SELECT day, o, h, l, c, vol FROM od_d WHERE sym = ? ORDER BY day", (f"hl:{coin}",))]


def load_series(con, key):
    return [(int(t), v) for t, v in con.execute("SELECT ts, value FROM od_v WHERE key = ? ORDER BY ts", (key,))]


# ---------- dip days, outcomes, signs -----------------------------------------------------------------------------------

def outcome(days, i, move=MOVE, horizon=HORIZON):
    """1 (rose by move first), 0 (fell first), "tie" (both on one day), "none" (neither in the horizon), "pending"
    (the horizon is not over and nothing was reached yet), None (a missing day)."""
    c = days[i][4]
    up, dn = c * (1 + move), c / (1 + move)
    for j in range(i + 1, min(len(days), i + 1 + horizon)):
        if days[j][0] != days[i][0] + (j - i) * D:
            return None
        hi, lo = days[j][2] >= up, days[j][3] <= dn
        if hi and lo:
            return "tie"
        if hi or lo:
            return 1 if hi else 0
    return "none" if i + horizon < len(days) else "pending"


def depth(days, i, look=LOOK):
    """The close against the highest close of the last `look` days (0 at the high, negative below); None with a gap."""
    if i < look or days[i - look][0] != days[i][0] - look * D:
        return None
    top = max(r[4] for r in days[i - look:i + 1])
    return days[i][4] / top - 1


def _median(xs):
    s = sorted(xs)
    n = len(s)
    return (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2) if n else None


def f_vol(days, i):
    if i < 33:
        return None
    last = [r[5] for r in days[i - 2:i + 1]]
    base = _median([r[5] for r in days[i - 32:i - 2] if r[5]])
    return sum(last) / 3 / base if base and all(last) else None


def daily_mean(pts):
    acc = {}
    for t, v in pts:
        a = acc.setdefault(t // D * D, [0.0, 0])
        a[0] += v
        a[1] += 1
    return {d: s / n for d, (s, n) in acc.items()}


def f_fund(fund_d, day):
    v = [fund_d.get(day - k * D) for k in range(3)]
    return sum(v) / 3 if all(x is not None for x in v) else None


def m2_feature(m2):
    """A function day -> the 3-month log change of the newest M2 month published by that day."""
    import math
    from makrosit import novac
    ms = sorted(m2)
    ch = {}
    for m in ms:
        p = m
        for _i in range(3):
            p = novac.month0(p - D)
        if m2.get(p) and m2[m] > 0:
            ch[m] = (novac.month0(m + 32 * D) + M2_LAG_D * D, math.log(m2[m] / m2[p]))   # (published from, change)
    pub = sorted(ch.values())

    def f(day):
        v = None
        for t, x in pub:
            if t > day + D:      # known by the close of `day`
                break
            v = x
        return v
    return f


def samples(days, feats):
    """Every dip day from TEST_FROM: {"day", "y" (1 / 0 / "tie" / "none" / "pending"), "dd", sign values}.
    feats: {name: function(i, day) -> value or None}."""
    out = []
    for i, r in enumerate(days):
        if r[0] < TEST_FROM:
            continue
        dd = depth(days, i)
        if dd is None or dd > -DIP:
            continue
        y = outcome(days, i)
        if y is None:
            continue
        s = {"day": r[0], "y": y, "dd": dd}
        for k, fn in feats.items():
            s[k] = fn(i, r[0])
        out.append(s)
    return out


def episodes(days_list, gap=EPISODE_GAP_D):
    """How many separate falls the dip days belong to (a new one after `gap` days out of a dip)."""
    n, prev = 0, None
    for d in sorted(days_list):
        if prev is None or d - prev > gap * D:
            n += 1
        prev = d
    return n


def _rho(xs, ys, b, alpha):
    """The rank correlation and, with alpha, its block-bootstrap interval. The ranks are taken once and the resamples
    correlate those ranks (no re-ranking of every resample: the night's run stays a few seconds)."""
    from makrosit import korelacije as K
    if len(xs) < 20:
        return {"n": len(xs), "rho": None}
    rx, ry = K.ranks(xs), K.ranks(ys)
    rho = K.pearson(rx, ry)
    ci = None
    if rho is not None and alpha:
        ci = K.boot_ci(lambda ix: K.pearson([rx[i] for i in ix], [ry[i] for i in ix]), len(xs), b=b,
                       block=min(BLOCK, max(2, len(xs) // 4)), alpha=alpha)
    return {"n": len(xs), "rho": rho, "lo": ci[0] if ci else None, "hi": ci[1] if ci else None}


def _out(ci):
    return ci.get("rho") is not None and ci.get("lo") is not None and (ci["lo"] > 0 or ci["hi"] < 0)


def sign_test(dec, key, b=1000):
    """One sign over the decided dip days (time order): {"n", "rho", "old", "new", "robust", "low", "high", "cut"}."""
    pts = [(s[key], s["y"]) for s in dec if s.get(key) is not None]
    out = {"n": len(pts), "rho": None, "robust": False}
    if len(pts) < MIN_N:
        return out
    xs, ys = [p[0] for p in pts], [float(p[1]) for p in pts]
    k = int(len(pts) * SPLIT)
    full, old, new = _rho(xs, ys, b, None), _rho(xs[:k], ys[:k], b, 0.01), _rho(xs[k:], ys[k:], b, 0.10)
    out.update(rho=full["rho"], old=old, new=new)
    out["robust"] = bool(_out(old) and _out(new) and (old["rho"] > 0) == (new["rho"] > 0))
    order = sorted(pts)
    t = len(order) // 3
    lo3, hi3 = order[:t], order[-t:]
    out["low"] = [len(lo3), sum(y for _x, y in lo3) / len(lo3)]
    out["high"] = [len(hi3), sum(y for _x, y in hi3) / len(hi3)]
    out["cut"] = [order[t - 1][0], order[-t][0]]   # at or below the first = the low third, at or above the second = high
    return out


def third(value, cut):
    if value is None or not cut:
        return None
    return -1 if value <= cut[0] else (1 if value >= cut[1] else 0)


def analyse(days, feats, b=1000):
    """The summary of one coin (see the module text)."""
    from makrosit import korelacije as K
    ss = samples(days, feats)
    dec = [s for s in ss if s["y"] in (0, 1)]
    out = {"dip_days": len(ss), "n": len(dec), "pending": sum(1 for s in ss if s["y"] == "pending"),
           "undecided": sum(1 for s in ss if s["y"] in ("tie", "none")),
           "episodes": episodes([s["day"] for s in dec]),
           "first": dec[0]["day"] if dec else None, "last": dec[-1]["day"] if dec else None, "share": None, "feats": {}}
    if len(dec) >= MIN_N:
        ys = [float(s["y"]) for s in dec]
        out["share"] = sum(ys) / len(ys)
        ci = K.boot_ci(lambda ix: sum(ys[i] for i in ix) / len(ix), len(ys), b=b, block=BLOCK)
        out["lo"], out["hi"] = (ci if ci else (None, None))
    for key in ("dd",) + tuple(feats):
        out["feats"][key] = sign_test(dec, key, b=b)
    # now: the last finished day
    if days:
        i = len(days) - 1
        dd = depth(days, i)
        run = 0
        while dd is not None and i - run >= 0 and (depth(days, i - run) or 0) <= -DIP:
            run += 1
        now = {"day": days[i][0], "price": days[i][4], "dd": dd, "dip": bool(dd is not None and dd <= -DIP),
               "run": run, "thirds": {}}
        vals = {"dd": dd, **{k: fn(i, days[i][0]) for k, fn in feats.items()}}
        for key, f in out["feats"].items():
            th = third(vals.get(key), f.get("cut"))
            if th is not None:
                now["thirds"][key] = th
        out["now"] = now
    return _round(out)


def _round(x):
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_round(v) for v in x]
    return x


def features(con, coin, days, now):
    """{name: function(i, day)} of the signs the stored data can give for this coin."""
    pts = load_series(con, f"hlfund:{coin}")
    fund_d = daily_mean(pts) if pts and now - pts[-1][0] < 2 * D else {}      # its past is still being read: left out
    fng = dict(load_series(con, "fng"))
    feats = {"fund": lambda i, day: f_fund(fund_d, day), "vol": lambda i, day: f_vol(days, i),
             "fng": lambda i, day: fng.get(day)}
    try:
        m2 = {int(m): v for m, v in (C.latest(con, "novac")[1] or {}).get("m2") or []}
    except Exception:  # noqa: BLE001
        m2 = {}
    if m2:
        f = m2_feature(m2)
        feats["m2"] = lambda i, day: f(day)
    try:
        from makrosit import korelacije as K
        inf = K.load_influencers(now, days=400)[0]
        if inf:
            feats["inf"] = lambda i, day: inf.get(day)
    except Exception:  # noqa: BLE001 - the short series is optional
        pass
    return feats


def src_odbijanje(now, con, b=None):
    """The night's run: the sources, then the measurement; one row."""
    b = b or B
    ensure(con)
    r = _reader()
    errs = candles(con, now, r) + funding(con, now, r)
    try:
        fng_history(con)
    except Exception as e:  # noqa: BLE001
        errs.append(f"strah i pohlepa: {C._err(e)}")
    out = {"coins": {}, "errs": errs, "_iz": [*L.IZ, "altme", "sluzbeno", "x"]}      # whose numbers are in it
    for coin in COINS:
        days = load_days(con, coin)
        if len(days) < LOOK + HORIZON:
            continue
        out["coins"][coin] = analyse(days, features(con, coin, days, now), b=b)
    if not out["coins"]:
        raise ValueError("bez dnevnih svijeća" + (f" ({'; '.join(errs)})"[:80] if errs else ""))
    out["tests"] = sum(1 for c in out["coins"].values() for f in c["feats"].values() if f["n"] >= MIN_N)
    return out
