"""Bitcoin, Ether, Solana and BNB in dollars from the app's own CoinGecko plan (28.12.2026.), in place of DefiLlama, whose terms do not allow a
commercial app. Two uses: what the demo decides by (veliki/rule, market/makro, veliki/makro, veliki/prioritet) and what the pages show.

One call an hour for all four coins (/simple/price): 24 a day. Once, at the start, /market_chart?days=100&interval=hourly for each: 4 calls. When an hour of
the last day is missing for Bitcoin (the server slept), /market_chart?days=1 fills it, at most once in HEAL_S. Everything through event_calendar/http
as the job "cijene".

    cijena_h (coin, ts, src, usd)   in market.db, never deleted. ts = the start of the hour, usd = the price at the MINUTE of the reading in that hour
                                    (src "cg"), or what DefiLlama answered for the same row ("llama"). The same rule the table btc_h always had, so a
                                    decision that compares two rows compares prices four hours apart, not "about four".
    prolaz(con, now)                the hourly reading; how many calls it made
    niz(con, coin, src, od)         [(ts, usd)] oldest first
    dani(con, coin, src, now, n)    [(day, usd)]: the price at this hour of each of the last n days (what the tables btc and eth hold)
    zatvaranja(coin, n, now)        [(day, usd)]: closes of finished UTC days, from projekti.db `serija` (no call of its own)
    stari(fn, n)                    the old source's answer, [] once it may not be asked
    novo()                          do the demo and the pages read these numbers (makrosit/izvori.json, "novo": ["cijene"])

A price that is old, not a number, or more than SKOK away from the hour before it is not stored. Nothing here writes a table the demo reads: that is done by
the callers (market/makro.collect, run_market.collect, veliki/store.fill_btc), and only when novo() says so.
"""
import calendar
import math
import time

H, D = 3600, 86400
API = "https://api.coingecko.com/api/v3"
COIN = {"btc": "bitcoin", "eth": "ethereum", "sol": "solana", "bnb": "binancecoin"}
STARO_S = 15 * 60        # an answer whose own time is older than this is no reading of this hour
SKOK = 1.35              # one hour never moved these four by this factor
POCETAK_D = 100          # the plan gives hours this far back
HEAL_S = 3 * H
SCHEMA = """CREATE TABLE IF NOT EXISTS cijena_h (coin TEXT, ts INTEGER, src TEXT, usd REAL NOT NULL, PRIMARY KEY (coin, ts, src)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS cijena_kv (k TEXT PRIMARY KEY, v INTEGER);"""


def _cg(put, **q):
    from event_calendar import http
    with http.cg_job_as("cijene"):
        return http.cg_get_json(API + put, q, ttl=240, timeout=20, retries=1)


def novo():
    from makrosit import izvori
    return izvori.novo("cijene")


def stari(fn, n):
    """What DefiLlama answers, [] once it may no longer be asked."""
    from makrosit import izvori
    return fn(n) if izvori.dohvat(("llama",)) else []


def _broj(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 and not isinstance(x, bool) else None


def ensure(con):
    con.executescript(SCHEMA)


def upisi(con, coin, src, redovi):
    """redovi: [(any time in the hour, usd)]; the number of rows written."""
    ok = [(coin, int(t) // H * H, src, _broj(p)) for t, p in redovi if _broj(p)]
    con.executemany("INSERT OR REPLACE INTO cijena_h VALUES (?,?,?,?)", ok)
    return len(ok)


def niz(con, coin, src="cg", od=0):
    return con.execute("SELECT ts, usd FROM cijena_h WHERE coin=? AND src=? AND ts>=? ORDER BY ts", (coin, src, int(od))).fetchall()


def dani(con, coin, src, now, n):
    """The price at this hour of the day, for each of the last n days; a day without one of the three hours around it is left out."""
    sat = int(now) // H * H
    px = dict(niz(con, coin, src, sat - (n + 1) * D))
    out = []
    for k in range(n - 1, -1, -1):
        t = sat - k * D
        p = next((px[x] for x in (t, t - H, t + H) if x in px), None)
        if p:
            out.append((t // D * D, p))
    return out


def satni(d, now, korak):
    """[(ts, usd)] of a /market_chart answer at `now` and every `korak` seconds before it: the point nearest to each moment, at most half of the
    answer's own step away. Raises on a strange form."""
    pts = sorted((int(t) // 1000, _broj(p)) for t, p in d["prices"] if _broj(p))
    if len(pts) < 2:
        raise ValueError("premalo točaka")
    red = [t for t, _p in pts]
    mreza = sorted(b - a for a, b in zip(red, red[1:]))[len(red) // 2]
    out, i = [], len(pts) - 1
    t = int(now)
    while t >= red[0] - mreza / 2:
        while i > 0 and abs(red[i - 1] - t) <= abs(red[i] - t):
            i -= 1
        if abs(red[i] - t) <= max(mreza / 2, 60):
            out.append((t, pts[i][1]))
        t -= korak
    return out[::-1]


def sada(now, get=_cg):
    """{coin: usd} of the one hourly call; a coin with an old or impossible price is left out."""
    d = get("/simple/price", ids=",".join(COIN.values()), vs_currencies="usd", include_last_updated_at="true", precision="full")
    out = {}
    for c, cid in COIN.items():
        x = (d or {}).get(cid) or {}
        p, ts = _broj(x.get("usd")), x.get("last_updated_at") or 0
        if p and now - ts <= STARO_S:
            out[c] = p
    if not out:
        raise ValueError("nijedna cijena")
    return out


def moguce(con, coin, t, p):
    """Is p possible beside the nearest stored hour (3 hours at most away)."""
    z = con.execute("SELECT usd FROM cijena_h WHERE coin=? AND src='cg' AND ts BETWEEN ? AND ? AND ts<>? ORDER BY ABS(ts-?) LIMIT 1",
                    (coin, t - 3 * H, t + 3 * H, t // H * H, t)).fetchone()
    return not z or 1 / SKOK < p / z[0] < SKOK


def prolaz(con, now=None, get=_cg, log=print):
    """One hourly reading. Raises only when the one call itself brings nothing: then the hour stays empty and is filled by the next pass."""
    ensure(con)
    now = int(now or time.time())
    poziva, kv = 0, dict(con.execute("SELECT k, v FROM cijena_kv"))
    for c, cid in COIN.items():
        if f"pocetak:{c}" in kv or now - kv.get(f"pokusaj:{c}", 0) < 6 * H:
            continue
        poziva += 1
        con.execute("INSERT OR REPLACE INTO cijena_kv VALUES (?,?)", (f"pokusaj:{c}", now))
        try:
            red = satni(get(f"/coins/{cid}/market_chart", vs_currency="usd", days=POCETAK_D, interval="hourly", precision="full"), now, H)
            if len(red) < 24 * 60:
                raise ValueError(f"samo {len(red)} sati")
            upisi(con, c, "cg", red)
            con.execute("INSERT OR REPLACE INTO cijena_kv VALUES (?,?)", (f"pocetak:{c}", now))
        except Exception as e:  # noqa: BLE001 - tried again in six hours; the hourly rows collect meanwhile
            log(f"cijene: početak za {c} nije stigao ({type(e).__name__})")
    poziva += 1
    px, sat = sada(now, get), now // H * H
    for c, p in px.items():
        if moguce(con, c, now, p):
            upisi(con, c, "cg", [(now, p)])
        else:
            log(f"cijene: {c} odbijen (skok)")
    ima = {t for t, _p in niz(con, "btc", "cg", sat - 23 * H)}
    if len(ima) < 24 and now - kv.get("rupa", 0) >= HEAL_S and f"pocetak:btc" in dict(con.execute("SELECT k, v FROM cijena_kv")):
        poziva += 1
        con.execute("INSERT OR REPLACE INTO cijena_kv VALUES ('rupa',?)", (now,))
        try:
            red = satni(get(f"/coins/{COIN['btc']}/market_chart", vs_currency="usd", days=1, precision="full"), now, H)
            upisi(con, "btc", "cg", [(t, p) for t, p in red if t // H * H not in ima and moguce(con, "btc", t, p)])
        except Exception as e:  # noqa: BLE001
            log(f"cijene: rupa nije popunjena ({type(e).__name__})")
    con.commit()
    return poziva


def zatvaranja(coin, n, now=None, path=None):
    """Closes of finished UTC days, oldest first, [] when the daily series of the projects has not come yet. day = its UTC midnight, as in market.db."""
    from projekti import serija
    now = now or time.time()
    red = serija.niz(coin, now, path)
    out = [(calendar.timegm(time.strptime(dan, "%Y-%m-%d")), px) for dan, px, _mc, _vol in red]
    return [(d, p) for d, p in out if d >= int(now) // D * D - n * D]
