"""Buy and sell orders waiting near the price of Bitcoin, Ether and Solana on Hyperliquid (28.12.2026.), in place of the books of five exchanges whose terms do not let
us show them. Three small requests an hour, one a coin.

The exchange gives 20 price levels a side, rounded to as many digits as asked. Three digits reach between 2 % (a price like 98) and 19 % (a price like 1.02) from the
price, four never reach 2 %, so it is always three. A level holds the orders of a whole step (bids are rounded down, asks up): a level that the 1 % or 2 % band cuts counts
by the share of its step inside the band, else a coin with wide steps would seem to have more or fewer orders than it has.

  table knj_h    dollars of buy and sell orders within 1 % and 2 %, a row an hour and coin, never deleted: old order books exist nowhere, so what they mean for the
                 price can be measured only on what we store ourselves. SOL's rows of this exchange since 25 Dec are taken over from si_ob once.
  snap "knjiga"  the last reading with the largest piles of each coin (40 days)
Orders can be pulled at any moment and are no promise: the page says so. ANALYSIS ONLY: nothing that trades reads this."""
import math

H, D = 3600, 86400
COINS = ("BTC", "ETH", "SOL")
BANDS = (1, 2)
ZIDOVA = 6
MIN_KORAK = 0.003             # a pile is at least 0.3 % of the price wide
USPOREDBA_D, MIN_D = 30, 14   # with how many days of its own a reading is compared, and from how many on
SCHEMA = """CREATE TABLE IF NOT EXISTS knj_h (ts INTEGER, coin TEXT, band INTEGER, bid REAL, ask REAL, mid REAL, PRIMARY KEY (coin, band, ts)) WITHOUT ROWID;"""


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and 0 < v < float("inf") else None


def procitaj(d):
    """{"mid", "s": step of the levels, "bid"/"ask": [(price, $)]} of one l2Book answer; raises for an empty or crossed one."""
    out = {}
    for ime, red in zip(("bid", "ask"), (d or {}).get("levels") or [[], []]):
        out[ime] = [(p, p * n) for p, n in ((_f(x.get("px")), _f(x.get("sz"))) for x in red) if p and n]
    if len(out.get("bid") or []) < 5 or len(out.get("ask") or []) < 5:
        raise ValueError("prazna knjiga")
    b, a = max(p for p, _u in out["bid"]), min(p for p, _u in out["ask"])
    if b > a:
        raise ValueError("knjiga se križa")
    out["mid"] = (a + b) / 2
    out["s"] = 10.0 ** (math.floor(math.log10(out["mid"])) - 2)
    return out


def omjer(k, band):
    """($ of buy orders, $ of sell orders) within band % of the price; None when the book does not reach that far on both sides."""
    m, s, r = k["mid"], k["s"], band / 100
    lo, hi = m * (1 - r), m * (1 + r)
    if min(p for p, _u in k["bid"]) > lo or max(p for p, _u in k["ask"]) < hi:
        return None
    b = sum(u * min(1.0, max(0.0, (p + s - lo) / s)) for p, u in k["bid"])
    a = sum(u * min(1.0, max(0.0, (hi - (p - s)) / s)) for p, u in k["ask"])
    return b, a


def zidovi(k, n=ZIDOVA):
    """The n largest piles a side as [{"px": middle of the step, "usd", "dist"}], steps of whole levels: a step that cut levels would draw piles that are only arithmetic."""
    m = k["mid"]
    korak = next(j * k["s"] for j in (1, 2, 5, 10) if j * k["s"] / m >= MIN_KORAK)
    out = {"step": korak}
    for ime in ("bid", "ask"):
        h = {}
        for p, u in k[ime]:
            i = math.floor(p / korak + 1e-9) if ime == "bid" else math.ceil(p / korak - 1e-9) - 1
            h[i] = h.get(i, 0.0) + u
        rub = (min if ime == "bid" else max)(h)          # the last step is seen only in part
        red = sorted(((i, u) for i, u in h.items() if i != rub), key=lambda x: -x[1])[:n]
        out[ime] = [{"px": (i + .5) * korak, "usd": u, "dist": (i + .5) * korak / m - 1} for i, u in red]
    return out


def _preuzmi(con):
    """Once: what si_ob holds of this exchange's SOL book since 25 Dec (its bands were cut at whole levels: close enough for the usual)."""
    if con.execute("SELECT 1 FROM kv WHERE k='knj_staro'").fetchone():
        return
    try:
        con.execute("INSERT OR IGNORE INTO knj_h SELECT ts, 'SOL', band, bid, ask, mid FROM si_ob WHERE ex='hyperliquid'")
    except Exception:  # noqa: BLE001 - no such table here
        pass
    con.execute("INSERT OR REPLACE INTO kv VALUES ('knj_staro','1')")


def src_knjiga(now, con, net=None):
    from makrosit import collect as C
    net = net or (lambda body: C._json(C.HL, body=body))
    con.executescript(SCHEMA)
    _preuzmi(con)
    out, err = {}, []
    for c in COINS:
        try:
            k = procitaj(net({"type": "l2Book", "coin": c, "nSigFigs": 3}))
        except Exception as e:  # noqa: BLE001 - one coin failing leaves the others
            err.append(f"{c} {C._err(e)}")
            continue
        o = {str(b): omjer(k, b) for b in BANDS}
        for b, x in o.items():
            if x:
                con.execute("INSERT OR REPLACE INTO knj_h VALUES (?,?,?,?,?,?)", (int(now), c, int(b), *x, k["mid"]))
        out[c] = {"mid": k["mid"], "omjer": o, **zidovi(k)}
    con.commit()
    if not out:
        raise ValueError("; ".join(err)[:100])
    return {"coini": out, "_iz": ["hyperliquid"], **({"_errs": err} if err else {})}


def nagib(b, a):
    return (b - a) / (b + a) if b + a > 0 else 0.0


def obicno(con, coin, now, band=1):
    """[lean of buy against sell orders] of the stored readings in the USPOREDBA_D days before, None before MIN_D days."""
    try:
        r = con.execute("SELECT ts, bid, ask FROM knj_h WHERE coin=? AND band=? AND ts BETWEEN ? AND ?", (coin, band, int(now) - USPOREDBA_D * D, int(now) - 1)).fetchall()
    except Exception:  # noqa: BLE001 - no table yet
        return None
    if len(r) < MIN_D * 12 or r[-1][0] - r[0][0] < MIN_D * D:
        return None
    return [nagib(b, a) for _t, b, a in r]


def za_karticu(red, coin="SOL"):
    """The piles in the shape of the card "zidovi" (makrosit/dodaci.card_zidovi), None without them."""
    x = (red.get("coini") or {}).get(coin) or {}
    o = (x.get("omjer") or {}).get("2")
    if not x.get("bid") or not x.get("ask"):
        return None
    return {"mid": x["mid"], "bid": x["bid"], "ask": x["ask"], "ex": ["hyperliquid"], "hl": True, "depth": {"bid": {"2": o[0]}, "ask": {"2": o[1]}} if o else {}}


def stanje(con, now, red):
    """The rows of the page: [{"coin", "b", "a", "usp": share of the past readings that leaned less to buying than now, or None}]."""
    out = []
    for c in COINS:
        x = ((red.get("coini") or {}).get(c) or {}).get("omjer", {}).get("1")
        if x:
            p, n = obicno(con, c, now), nagib(*x)
            out.append({"coin": c, "b": x[0], "a": x[1], "usp": sum(v < n for v in p) / len(p) if p else None})
    return out
