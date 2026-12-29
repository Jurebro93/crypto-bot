"""The table of the 30 largest coins from the app's own CoinGecko plan (28.12.2026.), in place of another exchange's list and candles.

  list     one /coins/markets call a UTC day (makrosit/top30.CG, the call the old table makes too). The same rules (`top30.eligible`, `choose`) without "has a pair on that
           exchange": what is left out instead is a coin that hardly trades (under MIN_VOL a day). Coins like XMR and LEO, which were only named before, can now be in.
  prices   the daily closes of projekti.db `serija` (projekti/serija.py): the projects and Bitcoin are there anyway, for the coins of the list without a card the same job
           asks once a day more (serija.dodatni, about 12 calls, DODATNIH at most)
  funding  Hyperliquid's answer of the same pass, no request of its own (top30._funding)
A day is a UTC day by its close, so the trend, the changes and the crossing of the averages are what they were; the RSI sign needs highs and lows and is not here. Who started the
trades is not known either: that column is the coin's value now.

kv: t30_lista (the list), t30_dan (the day it was asked for), t30_fund, t30_stanje (the page). ANALYSIS ONLY: nothing that trades reads this."""
import datetime as dt
import time

from makrosit import male, top30 as T3, znacajke as Z

D = 86400
MIN_VOL = 5e6
MIN_DANA = 8                 # fewer stored days than this say nothing, not even the last week


def odaberi(rows, stari=()):
    """(the 30 of the list, symbols of larger coins left out for hardly trading). Raises on half an answer."""
    if sum(x.get("price_change_percentage_30d_in_currency") is not None for x in rows) < .8 * len(rows):
        raise ValueError("bez promjena cijene")          # a digital dollar is told from a coin by them (top30._still): Dai would come in as one of the largest coins
    ziv = [x for x in rows if (x.get("total_volume") or 0) >= MIN_VOL]
    dobri, _ = T3.eligible(ziv, {str(x.get("symbol") or "").upper() + "USDT": x.get("current_price") for x in ziv})
    if len(dobri) < T3.N or dobri[0]["s"] != "BTC":
        raise ValueError(f"samo {len(dobri)} coina")
    lista = T3.choose(dobri, stari)
    svi, _ = T3.eligible(rows, {str(x.get("symbol") or "").upper() + "USDT": x.get("current_price") for x in rows})
    ima = {c["id"] for c in dobri}
    return lista, [c["s"] for c in svi if c["id"] not in ima and c["mc"] > lista[-1]["mc"]]


def _lista(con, now):
    from makrosit import collect as C
    stara, dan = T3._load(con, "t30_lista"), now // D
    if T3._load(con, "t30_dan") == dan:
        return stara, 0, None
    T3._put(con, "t30_dan", dan)               # before the call: a failed one is not repeated the same day
    try:
        rows = C.cg(T3.CG)
        male.spremi_stabilne(con, now, rows)         # the two digital dollars are in the same answer
        lista, van = odaberi(rows, {c["id"] for c in (stara or {}).get("rows") or []})
    except Exception as e:  # noqa: BLE001 - yesterday's list stays
        return stara, 1, f"lista {C._err(e)}"
    nova = {"ts": now, "rows": lista, "out": van}
    T3._put(con, "t30_lista", nova)
    return nova, 1, None


def serija_id(cg):
    """Under which id projekti.db keeps the coin."""
    from projekti import podaci as P, serija as S
    if cg == S.BTC["cg"]:
        return S.BTC["id"]
    k = P.karton(cg=cg)
    return k["id"] if k else "cg:" + cg


def popis(path=None):
    """[(coingecko id, symbol)] of today's list, for projekti/serija.dodatni; [] without one."""
    from makrosit import collect as C
    con = C.ro(path) if path else C.ro()
    if con is None:                            # no database yet
        return []
    try:
        return [(c["id"], c["s"]) for c in (T3._load(con, "t30_lista") or {}).get("rows") or []]
    except Exception:  # noqa: BLE001
        return []
    finally:
        con.close()


def svijece(cg, now, path=None):
    """[(day s, px, px, px, px, vol, vol / 2)]: the closes in the shape of makrosit/znacajke.py, only the last unbroken run of days."""
    from projekti import serija as S
    red = [(int(dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc).timestamp()), px, vol or 0.0) for d, px, _mc, vol in S.niz(serija_id(cg), now, path)]
    i = max((i for i in range(1, len(red)) if red[i][0] - red[i - 1][0] != D), default=0)
    return [(t, px, px, px, px, v, v / 2) for t, px, v in red[i:]]


def stanje(con, now, lista, path=None):
    """What the page needs, from stored rows only; None before Bitcoin has its days."""
    rows = {c["s"]: svijece(c["id"], now, path) for c in lista["rows"]}
    if len(rows.get("BTC") or []) < MIN_DANA:
        return None
    at, btc = rows["BTC"][-1][0] + D, {r[0]: r[4] for r in rows["BTC"]}
    fund, out = T3._funding(con, now, lista["rows"], {s: r[-1][4] for s, r in rows.items() if r}, "t30_fund"), []
    for c in lista["rows"]:
        r = rows[c["s"]]
        v = T3.coin(r, btc, at) if len(r) >= MIN_DANA else None
        if v:
            v["net"] = None
            v["sig"] = [[k, t] for k, t, _p in Z.signals(r, D, run=len(r) + 1)[::-1] if t > now - 7 * D]        # run: no RSI signs, only the averages
            v["fund"] = fund.get(c["s"])
        out.append({"s": c["s"], "id": c["id"], "name": c["name"], "mc": c["mc"], **(v or {"none": 1})})
    return {"ts": now, "at": at, "list": lista["ts"], "coins": out, "out": lista["out"], "cg": 1}


def src_top30cg(now, con):
    lista, poziva, err = _lista(con, now)
    if not lista:
        raise ValueError(err or "još nema liste")
    st = stanje(con, now, lista)
    if st and sum("none" not in c for c in st["coins"]) >= T3.FULL * len(st["coins"]):        # else the last full one stays
        T3._put(con, "t30_stanje", st)
    return {"req": poziva, "coins": len(lista["rows"]), "_iz": ["coingecko", "hyperliquid"], **({"_errs": [err]} if err else {})}


def za_mjesto(con, now, mjesto):
    """The state of the table for one place, from the source chosen in izvori.json; None when it is switched off there or old."""
    from makrosit import izvori as I
    return I.procisti("top30cg", stored(con, now), mjesto) if I.novo("top30") else I.procisti("top30", T3.stored(con, now), mjesto)


def stored(con, now=None):
    """The state for the page; None while the first days are missing and when it is old."""
    st = T3._load(con, "t30_stanje")
    return st if st and (now or time.time()) - st["at"] < T3.OLD else None
