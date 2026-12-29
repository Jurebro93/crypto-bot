"""The signs on the chart and the volume by price from Hyperliquid's candles (28.12.2026.), in place of another exchange's. The signs, their dates and the state for the page
are made by the same code (makrosit/signali.py, makrosit/znacajke.py); only the candles and the tables are others.

Source "signali_hl": 6 small requests an hour, 6 more every 4 hours and 6 more a day (weight 21 of the 1,200 a minute the exchange allows); the first passes load LOAD candles a
coin and frame, FIRST_MAX a pass. The names of the exchange's coins (kBONK for 1,000 BONK) are asked for once a week.

Tables (never pruned): hl_k finished candles, hl_s signs with the moment they became KNOWN. kv "hl_stanje": the state the page reads.
A candle here does not say who started the trades, so the page has no such number: the share of buyers was the other exchange's and goes.
The prices are those of the perpetual contract. ANALYSIS ONLY: nothing that trades reads this."""
import json
import urllib.error

from makrosit import hlsvijece as HS, signali as S

D = 86400
LOAD, FIRST_MAX = S.LOAD, S.FIRST_MAX
IMENA = "hl_imena"
SCHEMA = """
CREATE TABLE IF NOT EXISTS hl_k (sym TEXT, tf TEXT, ts INTEGER, o REAL, h REAL, l REAL, c REAL, qv REAL, PRIMARY KEY (sym, tf, ts)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS hl_s (sym TEXT, tf TEXT, kind TEXT, ts INTEGER, price REAL, PRIMARY KEY (sym, tf, kind, ts)) WITHOUT ROWID;
"""


def imena(con, now, net, coini):
    """{our name: the exchange's name or None}, from the list asked for at most once a week (or when a new coin is wanted)."""
    r = json.loads(S._get(con, IMENA) or "{}")
    if now - r.get("ts", 0) > 7 * D or not all(c in r.get("m", {}) for c in coini):
        svi = {u["name"] for u in net({"type": "meta"})["universe"]}
        r = {"ts": now, "m": {c: HS.name_of(c, svi) for c in coini}}
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (IMENA, json.dumps(r)))
        con.commit()
    return {c: r["m"][c] for c in coini}


def dohvati(con, now, pairs, net):
    """What has finished since the last pass: (requests, answers with a new candle, errors)."""
    asked = good = first = silent = 0
    errs = []
    for tf, step in S.FRAMES.items():
        for name, pair in pairs:
            last = con.execute("SELECT MAX(ts) FROM hl_k WHERE sym=? AND tf=?", (name, tf)).fetchone()[0]
            if last is None:
                if first >= FIRST_MAX:
                    continue
                first += 1
            elif last + 2 * step > now:
                continue
            asked += 1
            since = last + step if last is not None else int(now) - LOAD * step
            try:
                got = net({"type": "candleSnapshot", "req": {"coin": pair, "interval": tf, "startTime": since * 1000, "endTime": int(now) * 1000}})
                if not isinstance(got, list):
                    raise ValueError("nije popis svijeća")
            except Exception as e:  # noqa: BLE001 - one coin failing leaves the others
                from makrosit import collect as C
                errs.append(f"{name} {tf} {C._err(e)}")
                silent += 1
                if getattr(e, "code", None) == 429 and isinstance(e, urllib.error.HTTPError) or silent >= 2:
                    return asked, good, errs          # it asks for a rest or does not answer: the next pass goes on from the last stored candle
                continue
            silent = 0
            rows = HS.parse(got, step, now)
            rows = [r for r in rows if r[0] > last] if last is not None else HS.own(rows)      # before its first own trade the prices are not its own
            good += bool(rows)
            k = 1000 if pair == "k" + name else 1          # small prices are quoted there for 1,000 coins; the volume is in dollars either way
            con.executemany("INSERT OR IGNORE INTO hl_k VALUES (?,?,?,?,?,?,?,?)", [(name, tf, r[0], *(p / k for p in r[1:5]), r[5]) for r in rows])
            con.commit()
    return asked, good, errs


def src_signali_hl(now, con, net=None):
    from makrosit import collect as C
    net = net or (lambda body: C._json(C.HL, body=body))
    con.executescript(SCHEMA)
    ime = imena(con, now, net, [n for n, _p in S.coins()])
    pairs = [(n, p) for n, p in ime.items() if p]
    asked, good, errs = dohvati(con, now, pairs, net)
    n = S._find(con, pairs, t=S.HL)
    if errs and not good:
        raise ValueError("; ".join(errs)[:100])
    st = S.state(con, now, pairs, t=S.HL)
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (S.HL.stanje, json.dumps(st, separators=(",", ":"))))
    con.commit()
    out = {"req": asked, "new": n, "coins": len(pairs), "_iz": ["hyperliquid"]}
    if errs:
        out["_errs"] = errs[:10]
    return out
