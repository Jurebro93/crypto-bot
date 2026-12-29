"""SOL: who hits the market, buyers or sellers, on spot against perpetuals (25.12.2026.). Source "sol_cvd" of the hourly pass.

CVD (cumulative volume delta) = takers' buying - takers' selling, summed over the hours. Table cvd_h keeps the delta of
every finished hour per market and source; the CVD of any period is their sum. Rows are never changed or deleted.
  spot    Binance spot 1 h candles (they carry the takers' buying)
  perp    Binance futures candles; refused there (US addresses), OKX's taker volume of the SOL swap instead. The two are
          never mixed in one window and the row names its source. Hyperliquid gives only the last 10 trades of a coin
          without a permanent connection, so no hourly CVD can be made from it
Two requests an hour (three when Binance futures refuses, and eight once for OKX's first 33 days).

The regime: the net taker buying of the last 24 hours as a share of the volume, against its own usual level of the 30 days
before (on perpetuals takers sell a little more almost always, so zero is not neutral). Both sides must be off their
usual level by at least BAND standard deviations, otherwise "neutral":
                     perpetuals buy     perpetuals sell
     spot buys       accumulation       absorption
     spot sells      distribution       selloff
Not price based: the names are the usual reading of who trades, not a claim about where the price goes.

Measured (makrosit/cvdpovijest.py, 54,069 hours, Oct 2020 - Dec 2026, run 25.12.2026.): accumulation 25 % of the hours,
absorption 9 %, neutral 34 %, distribution 9 %, selloff 24 %; one lasts 4 to 9 hours on average. NO regime told anything
reliable about the next 4, 24 or 72 hours of SOL or of 14 listed memecoins: every 99 % interval of the difference from the
usual change contains zero, also with a band of 0.5 and also against hours after a similar price move. What they describe is
the day already over (SOL +4.5 % in accumulation, -3.4 % in a selloff). Over 24 h a difference under roughly 0.5 to 1 point for
SOL and 1 point for memecoins would not have been seen. Small pump.fun tokens could not be checked: no free history.
All of it is Binance. OKX's perpetuals named the same regime in only 135 of 227 hours (Dec 2026), so a State says which source
it is from and the two should not be mixed in one training set.
ANALYSIS ONLY: nothing that trades reads this. adjust() goes only into the shadow value next to the present score.
"""
import math
from collections import deque, namedtuple

H = 3600
WINDOW = 24            # hours summed
BASE, BASE_MIN = 720, 500    # hours of the usual level, and how many of them must be there
BAND = 0.25            # set from how often each regime occurs, before any outcome was looked at
SETTLE_S = 120         # a candle is read only this long after its close
MAX_AGE_H = 3
PERP = ("binance", "okx")    # in order of preference
OKX_PAGES = 8

REGIMES = ("accumulation", "absorption", "neutral", "distribution", "selloff")
# How much a memecoin score would be trusted in each regime. ASSUMED from the usual reading of the words; the measurement above
# does not support any of them, so they stay in the shadow value until a test on our own coins says otherwise
WEIGHT = {"accumulation": 1.1, "absorption": 1.05, "neutral": 1.0, "distribution": 0.9, "selloff": 0.8}
BLOCK = ("selloff",)

SCHEMA = """CREATE TABLE IF NOT EXISTS cvd_h (
    market TEXT, src TEXT, hour INTEGER, vol_usd REAL, net_usd REAL, close REAL, seen_ts INTEGER,
    PRIMARY KEY (market, src, hour)) WITHOUT ROWID"""

State = namedtuple("State", "ts regime spot perp spot_z perp_z spot_cvd perp_cvd perp_src")


# ---------- pure --------------------------------------------------------------------------------------------------------

def classify(spot_z, perp_z, band=BAND):
    """The regime of two distances from the usual level (in standard deviations); None when one is unknown."""
    if spot_z is None or perp_z is None:
        return None
    if min(abs(spot_z), abs(perp_z)) < band:
        return "neutral"
    if spot_z > 0:
        return "accumulation" if perp_z > 0 else "absorption"
    return "distribution" if perp_z > 0 else "selloff"


def rolling(rows):
    """{close of the hour: (share, z, CVD in USD)} from [(hour, volume, net)] oldest first: the last WINDOW hours, only when
    none of them is missing. z uses only the BASE hours before; None while there are too few."""
    out, win, base = {}, deque(), deque()
    for hour, vol, net in rows:
        win.append((hour, vol, net))
        while win[0][0] <= hour - WINDOW * H:
            win.popleft()
        volume = sum(r[1] for r in win)
        if len(win) < WINDOW or volume <= 0:
            continue
        while base and base[0][0] < hour - BASE * H:
            base.popleft()
        cvd = sum(r[2] for r in win)
        x, z, n = cvd / volume, None, len(base)
        if n >= BASE_MIN:
            mean = sum(b[1] for b in base) / n
            sd = math.sqrt(sum((b[1] - mean) ** 2 for b in base) / n)
            z = (x - mean) / sd if sd > 1e-9 else None
        base.append((hour, x))
        out[hour + H] = (x, z, cvd)
    return out


def states(spot, perp, perp_src=PERP[0]):
    """[State] for every hour both markets have, each from that hour and earlier ones only. ts: when the hour closed."""
    a, b = rolling(spot), rolling(perp)
    return [State(ts, classify(a[ts][1], b[ts][1]), a[ts][0], b[ts][0], a[ts][1], b[ts][1], a[ts][2], b[ts][2], perp_src)
            for ts in sorted(a.keys() & b.keys())]


def adjust(score, regime, cap=100.0):
    """(score x the regime's weight, at most cap; False when the regime would filter the coin out). An unknown regime changes
    nothing. For the shadow value only:

        st = cvd.regime_at(makro_con, now)
        shadow, passed = cvd.adjust(score, st and st.regime)     # 60 in a selloff -> (48.0, False)
    """
    if score is None:
        return None, True
    return min(cap, score * WEIGHT.get(regime, 1.0)), regime not in BLOCK


# ---------- stored hours -------------------------------------------------------------------------------------------------

def ensure(con):
    con.execute(SCHEMA)


def history(con, src=PERP[0], now=None, since=0, seen=True):
    """[State] from the stored hours. With now: only what had closed by then, and (seen) what we had read by then;
    seen=False for a past moment before the collection began, whose hours came later with the first read."""
    now = 1 << 40 if now is None else int(now)
    q = ("SELECT hour, vol_usd, net_usd FROM cvd_h WHERE market=? AND src=? AND hour>=? AND hour<=? AND seen_ts<=? "
         "ORDER BY hour")
    args = (since, now - H, now if seen else 1 << 40)
    return states(con.execute(q, ("spot", "binance", *args)).fetchall(), con.execute(q, ("perp", src, *args)).fetchall(),
                  src)


def regime_at(con, now, seen=True):
    """The State known at `now`, None when there is none from the last MAX_AGE_H hours (or no table yet)."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='cvd_h'").fetchone():
        return None
    since = int(now) - (BASE + WINDOW + MAX_AGE_H + 1) * H
    last = [s[-1] for s in (history(con, src, now, since, seen) for src in PERP) if s]
    best = max(last, key=lambda s: (s.regime is not None, s.ts), default=None)       # a tie goes to Binance
    return best if best and best.ts > now - MAX_AGE_H * H else None


# ---------- collection ---------------------------------------------------------------------------------------------------

def parse_klines(rows, now):
    """Binance candles -> [(hour, volume, net taker buying, close)] in USD, finished hours only."""
    out = []
    for r in rows:
        hour, vol = int(r[0]) // 1000, float(r[7])
        if hour + H + SETTLE_S <= now:
            out.append((hour, vol, 2 * float(r[10]) - vol, float(r[4])))
    return out


def parse_okx(rows, now):
    """OKX taker volume rows [ms, sold, bought] in USD -> the same, without a price."""
    out = []
    for t, sold, bought in rows:
        hour, sold, bought = int(t) // 1000, float(sold), float(bought)
        if hour + H + SETTLE_S <= now:
            out.append((hour, sold + bought, bought - sold, None))
    return out


def _missing(con, market, src, now):
    """How many hours back to read: all of the usual level at first, later since the newest stored hour."""
    last = con.execute("SELECT MAX(hour) FROM cvd_h WHERE market=? AND src=?", (market, src)).fetchone()[0]
    full = BASE + WINDOW + 24
    return full if last is None else max(3, min(full, (int(now) - last) // H + 2))


def _save(con, market, src, rows, now):
    con.executemany("INSERT OR IGNORE INTO cvd_h VALUES (?,?,?,?,?,?,?)", [(market, src, *r, int(now)) for r in rows])
    con.commit()


def _okx(C, n, now):
    rows, end = [], ""
    for _ in range(min(OKX_PAGES, -(-n // 100))):
        page = C._json(f"{C.OKX}/rubik/stat/taker-volume-contract?instId=SOL-USDT-SWAP&period=1H&unit=2"
                       f"&limit={min(100, n)}{end}")["data"]
        if not page:
            break
        rows += page
        end = f"&end={min(int(r[0]) for r in page)}"
    return parse_okx(rows, now)


def src_sol_cvd(now, con):
    """One hourly pass. A market that fails does not lose the other one's hours."""
    from makrosit import collect as C, izvori
    ensure(con)
    errs = []
    for market, url in (("spot", f"{C.BNS}/klines"), ("perp", f"{C.FAPI}/fapi/v1/klines")):
        try:
            n = _missing(con, market, "binance", now)
            _save(con, market, "binance", parse_klines(C._json(f"{url}?symbol=SOLUSDT&interval=1h&limit={n}"), now), now)
        except Exception as e:  # noqa: BLE001 - the other market is still worth reading
            errs.append(f"{market}: {C._err(e)}")
            if market == "perp" and izvori.dohvat(("okx",)):
                try:
                    _save(con, "perp", "okx", _okx(C, _missing(con, "perp", "okx", now), now), now)
                except Exception as e2:  # noqa: BLE001
                    errs.append(f"okx: {C._err(e2)}")
    st = regime_at(con, now)
    if st is None and errs:
        raise ValueError("; ".join(errs))
    return {**(st._asdict() if st else {"regime": None}), **({"_errs": errs} if errs else {})}
