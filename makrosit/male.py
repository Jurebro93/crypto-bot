"""Four small cards of the macro page from sources that allow it (28.12.2026.). ANALYSIS ONLY: nothing that trades reads this.

  sati     "Bitcoin while the US exchanges are open": how the last 30 days of its price divide between those hours (weekdays 9 to 16 h in New York) and all others. In
           place of the Coinbase premium, whose question it answers from another side: not who buys, but when the price moved. From stored candles, no request.
           ITS WORD STAYS OFF (check of 28.12.): whole hours from 9 on every weekday count a closed 25 December and the half hour before the opening. By the real hours the
           same 30 days say the opposite (+7.0 %, not -0.5 %). First a calendar of closed and short days and half-hour candles, then two weeks of replayed days.
  pomak    how much Bitcoin moves in a day, the last 30 days against the year: from the lowest to the highest price of a day, the day in the middle, as the card "Bitcoin in a minute"
           says it (makrosit/btcminuta "range"), so one page has one measure. In place of the options' expectation: what happened, not what somebody expects. No request.
  dionice  a contract that follows the 500 largest US companies, traded round the clock on Hyperliquid (since 18 Mar 2026): one request a day. When the contract is taken off,
           the last candle gets old and the card is gone.
  stabilne the supply of the two largest digital dollars: in the list the table of the 30 largest already asks for (makrosit/top30cg.py); two calls once for the year
           before. How much of them is on Solana we read from the chain ourselves (2 requests a day).
Tables: hl_k (makrosit/hlsignali.py) and stab_d, never pruned."""
import datetime as dt
import math
import statistics as st
from zoneinfo import ZoneInfo

H, D = 3600, 86400
NY = ZoneInfo("America/New_York")
DANA = 30
DIONICE = "xyz:SP500"
STAB = {"tether": "USDT", "usd-coin": "USDC"}
SOLANA = {"USDT": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", "USDC": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"}
SCHEMA = """CREATE TABLE IF NOT EXISTS stab_d (dan INTEGER, coin TEXT, lanac TEXT, usd REAL, PRIMARY KEY (coin, lanac, dan)) WITHOUT ROWID;"""


# ---------- from stored candles ---------------------------------------------------------------------------------------------

def _svijece(con, tf, n, sym="BTC"):
    try:
        return con.execute("SELECT ts, c FROM hl_k WHERE sym=? AND tf=? ORDER BY ts DESC LIMIT ?", (sym, tf, n)).fetchall()[::-1]
    except Exception:  # noqa: BLE001 - no table yet
        return []


def americki(ts):
    """Does the hour that begins at ts belong to the US exchanges' day? They open at half past nine: the whole hour counts, so 9 to 16 h."""
    ny = dt.datetime.fromtimestamp(ts, NY)
    return ny.weekday() < 5 and 9 <= ny.hour < 16


def sati(con, now, dana=DANA):
    """{"us", "ostalo": change of the price as a fraction, "dani": [(day, change in the US hours)]}; None with a hole or an old last candle."""
    r = [x for x in _svijece(con, "1h", (dana + 2) * 24) if x[0] >= int(now) // H * H - (dana * 24 + 1) * H]
    if len(r) < dana * 24 * .98 or now - (r[-1][0] + H) > 3 * H:
        return None
    us = ost = 0.0
    dani = {}
    for (t0, a), (t1, b) in zip(r, r[1:]):
        x = math.log(b / a)
        if t1 - t0 == H and americki(t1):
            us += x
            dani[t1 // D * D] = dani.get(t1 // D * D, 0.0) + x
        else:
            ost += x
    return {"us": math.expm1(us), "ostalo": math.expm1(ost), "dani": [(d, math.expm1(v)) for d, v in sorted(dani.items())], "dana": dana}


def pomak(con, now, dana=DANA):
    """{"sad", "godina": the way from the lowest to the highest price of the middle day (the median), "dani": [(day, the same of the 30 days before)]}; None before 200 days."""
    try:
        r = con.execute("SELECT ts, h, l FROM hl_k WHERE sym='BTC' AND tf='1d' ORDER BY ts DESC LIMIT 366").fetchall()[::-1]
    except Exception:  # noqa: BLE001 - no table yet
        return None
    if len(r) < 200 or now - (r[-1][0] + D) > 2 * D:
        return None
    x = [(t + D, h / l - 1) for t, h, l in r]
    kliz = [(x[i][0], st.median(v for _t, v in x[i + 1 - dana:i + 1])) for i in range(dana - 1, len(x))]
    return {"sad": kliz[-1][1], "godina": st.median(v for _t, v in x), "dani": kliz[-dana:], "dana": len(x)}


def dionice(con, now):
    """[(day, price)] of the contract, [] when it is no longer traded or was not read."""
    r = _svijece(con, "1d", 75, "SP500")
    return [(t, c) for t, c in r] if len(r) >= 2 and now - (r[-1][0] + D) < 2 * D else []


# ---------- digital dollars ---------------------------------------------------------------------------------------------------

def spremi_stabilne(con, now, rows):
    """From today's CoinGecko list (makrosit/top30cg._lista): supply times price, one row a coin and day."""
    con.executescript(SCHEMA)
    for x in rows:
        s, n, px = STAB.get(x.get("id")), x.get("circulating_supply"), x.get("current_price")
        if s and n and px and .9 < px < 1.1:
            con.execute("INSERT OR REPLACE INTO stab_d VALUES (?,?,'sve',?)", (int(now) // D * D, s, n * px))
    con.commit()


def _povijest(con, now):
    """Once: the year before, from the coins' daily market value (2 calls)."""
    from makrosit import collect as C
    for cg, s in STAB.items():
        if con.execute("SELECT COUNT(*) FROM stab_d WHERE coin=? AND lanac='sve'", (s,)).fetchone()[0] >= 60:
            continue
        d = C.cg(f"/coins/{cg}/market_chart?vs_currency=usd&days=365&interval=daily")
        for t, v in d.get("market_caps") or []:
            if v:
                con.execute("INSERT OR IGNORE INTO stab_d VALUES (?,?,'sve',?)", (int(t) // 1000 // D * D, s, v))
        con.commit()


def _na_solani(con, now, rpc):
    dan = int(now) // D * D
    for s, mint in SOLANA.items():
        if con.execute("SELECT 1 FROM stab_d WHERE coin=? AND lanac='solana' AND dan=?", (s, dan)).fetchone():
            continue
        v = float(rpc("getTokenSupply", [mint])["result"]["value"]["uiAmountString"])
        if v > 0:
            con.execute("INSERT INTO stab_d VALUES (?,?,'solana',?)", (dan, s, v))
            con.commit()


def stabilne(con, now, dana=75):
    """The shape of the card "stable": {"total": [(day, $)], "solana": [(day, $)]}, only days with both coins; None without a fresh one."""
    out = {}
    for ime, lanac in (("total", "sve"), ("solana", "solana")):
        try:
            r = con.execute("SELECT dan, SUM(usd) FROM stab_d WHERE lanac=? AND dan>=? GROUP BY dan HAVING COUNT(*)=? ORDER BY dan", (lanac, int(now) - dana * D, len(STAB))).fetchall()
        except Exception:  # noqa: BLE001 - no table yet
            r = []
        out[ime] = r if r and now - r[-1][0] < 3 * D else []
    return out if out["total"] else None


# ---------- source "male" of the hourly pass -----------------------------------------------------------------------------------

def src_male(now, con, net=None, rpc=None):
    """What the cards need and nobody else reads: the contract's daily candle, the past of the digital dollars, their amount on Solana. Most passes ask nothing."""
    from makrosit import collect as C, hlsignali, hlsvijece as HS, izvori
    con.executescript(SCHEMA + hlsignali.SCHEMA)
    net = net or (lambda b: C._json(C.HL, body=b))
    if rpc is None:
        from wallets.rpc import post as rpc
    err, n = [], 0
    zadnja = con.execute("SELECT MAX(ts) FROM hl_k WHERE sym='SP500' AND tf='1d'").fetchone()[0]
    kv = con.execute("SELECT v FROM kv WHERE k='male_dan'").fetchone()
    if izvori.dohvat(("hyperliquid",)) and (zadnja is None or zadnja + 2 * D <= now) and (kv or ("",))[0] != str(int(now) // D):          # a contract taken off gives no new candle: asked once a day, not once an hour
        try:
            n += 1
            od = zadnja + D if zadnja else int(now) - 1000 * D
            r = HS.parse(net({"type": "candleSnapshot", "req": {"coin": DIONICE, "interval": "1d", "startTime": od * 1000, "endTime": int(now) * 1000}}), D, now)
            con.executemany("INSERT OR IGNORE INTO hl_k VALUES ('SP500','1d',?,?,?,?,?,?)", [x[:6] for x in (r if zadnja else HS.own(r))])
            con.execute("INSERT OR REPLACE INTO kv VALUES ('male_dan',?)", (str(int(now) // D),))
            con.commit()
        except Exception as e:  # noqa: BLE001 - each part on its own
            err.append(f"dionice {C._err(e)}")
    for ime, tko, f in (("povijest", "coingecko", lambda: _povijest(con, now)), ("solana", "vlastito", lambda: _na_solani(con, now, rpc))):
        try:
            if izvori.dohvat((tko,)):
                f()
        except Exception as e:  # noqa: BLE001
            err.append(f"{ime} {C._err(e)}")
    return {"req": n, "_iz": ["hyperliquid", "coingecko", "vlastito"], **({"_errs": err} if err else {})}
