#!/usr/bin/env python3
"""Fixture for "who trades" (25.12., kvaliteta/tkotrguje.py) on top of scripts/seed_ocjena.py: NOT production data, never run
on the server.

    python3 scripts/seed_tkotrguje.py DIR     # DIR = the DATA_DIR of a local app, already filled by seed_ocjena.py

jupiter(): a week of Jupiter readings. skok(): one read price jump of one token, traded by wallets of every group."""
import hashlib
import json
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
D, H = 86400, 3600
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def adresa(ime):
    h = hashlib.sha256(ime.encode()).digest() + hashlib.sha256((ime + "x").encode()).digest()
    return "".join(B58[b % 58] for b in h[:44])


def okolina(d):
    j = lambda n: os.path.join(d, n)   # noqa: E731
    return {"TKOTRGUJE_DB": j("tkotrguje.db"), "INSAJDERI_DB": j("insajderi.db"), "WALLET_DB": j("wallets.db"), "HYPE_DB": j("hype.db")}


def jupiter(now, udjeli, dana=8, vol=400e3, path=None):
    """dana: today and the 7 finished days before it. udjeli: {mint: share or None (Jupiter left a field out)}."""
    from kvaliteta import tkotrguje as K
    for k in range(dana - 1, -1, -1):
        K.upisi_jupiter([(m, {"kup": vol, "prod": vol, "okup": None if u is None else u * vol, "oprod": None if u is None else u * vol,
                              "tx": 3000, "trg": 500, "okupci": 12}, True) for m, u in udjeli.items()], now - k * D, path)


def skok(d, mint, now, procitano=0.75, sati=8, t0=None):
    """Two bots, forty active traders, forty occasional buyers, ten holders, forty wallets with no history; procitano = the part
    of the volume that was read. -> the event's id."""
    from insajderi import store as istore
    from veliki import midcap
    from wallets import store as wstore
    rg = random.Random(7)
    t0 = int(t0 or (now // H - 100) * H)
    kraj, px = t0 + sati * H, 0.01
    i, w, m = istore.connect(os.path.join(d, "insajderi.db")), wstore.connect(os.path.join(d, "wallets.db")), midcap.connect(os.path.join(d, "midcap.db"))
    eid = f"mkt:{mint}:{t0}"
    i.execute("INSERT OR REPLACE INTO i2_events (eid, kind, token, symbol, t0, win_end, tier, fetched) VALUES (?,'market',?,'X',?,?,'pumpa15',1)", (eid, mint, t0, kraj))
    i.execute("INSERT OR REPLACE INTO i2_cover VALUES (?,?,?,1,?,1,600,60,?)", (eid, istore.FETCH_DEPTH, D, kraj - t0, now))
    n, usd = [0], [0.0]

    def trade(wal, ts, side, dol, mj=mint):
        n[0] += 1
        i.execute("INSERT INTO i2_trades VALUES (?,?,?,?,?,?,?,?,?,NULL)", (mj, wal, f"s{mint[:6]}{n[0]}", int(ts), int(ts * 2), side, dol / 150, dol / px, wal))
        if mj == mint:
            usd[0] += dol

    def povijest(wal, puta, kup_prije=None):
        red = [(wal, f"h{wal[:8]}{k}", int(t0 - rg.uniform(1, 58) * D), adresa(f"drugi{k}"), 10.0, -0.1, "buy") for k in range(puta)]
        if kup_prije:
            red.append((wal, f"k{wal[:8]}", int(t0 - kup_prije * D), mint, 5e6, -10, "buy"))
        w.executemany("INSERT OR IGNORE INTO wallet_trades VALUES (?,?,?,?,?,?,?)", red)
        w.execute("INSERT OR IGNORE INTO wallets (wallet, stats, labels, history_from, last_tx_ts) VALUES (?,?,'[]',?,?)", (wal, json.dumps({"trades_per_day": puta / 60, "history_days": 60}), t0 - 85 * D, kraj))
    for b in ("bot1", "bot2"):
        a = adresa(b)
        for k in range(75):
            t = t0 + 60 + k * (sati * H - 200) / 75
            trade(a, t, "buy", 600)
            trade(a, t + 8, "sell", 600)
        for k in range(6):       # on another day too
            trade(a, t0 - 3 * D + k * 900, "buy", 100, adresa("trecitoken"))
            trade(a, t0 - 3 * D + k * 900 + 5, "sell", 100, adresa("trecitoken"))
    for vrsta, koliko, puta, iznos in (("akt", 40, 200, 900), ("pov", 40, 12, 500), ("drz", 10, 5, 800), ("nez", 40, 0, 700)):
        for k in range(koliko):
            a = adresa(vrsta + str(k))
            if puta:
                povijest(a, puta, 75 if vrsta == "drz" else None)
            for _ in range(2):
                trade(a, rg.uniform(t0 + 5, kraj - 5), "sell" if vrsta == "drz" else "buy", iznos)
    svi = usd[0] / procitano
    for k in range(sati):
        m.execute("INSERT OR REPLACE INTO c1h VALUES (?,?,?,?,?,?,?)", (mint, t0 + k * H, px, px, px, px, svi / sati))
    for c in (i, w, m):
        c.commit()
        c.close()
    skok_svijece(d, mint, now)
    return eid


def skok_svijece(d, mint, now):
    """The last day of candles: this pool carries all of the token's trading."""
    from veliki import midcap
    m = midcap.connect(os.path.join(d, "midcap.db"))
    m.executemany("INSERT OR REPLACE INTO c1h VALUES (?,?,?,?,?,?,?)", [(mint, int(now // H - 1 - k) * H, .01, .01, .01, .01, 800e3 / 24) for k in range(24)])
    m.commit()
    m.close()


if __name__ == "__main__":
    cilj, sada = os.path.abspath(sys.argv[1]), time.time()
    from scripts import seed_ocjena as S
    os.environ.update({**S.okolina(cilj), **okolina(cilj)})
    r = random.Random(3)
    udio = {S.mint(k): min(0.45, r.lognormvariate(-3, 0.9)) for k in S.SVI}
    udio.update({S.mint("VELIKI"): 0.034, S.mint("MIRNI"): 0.006, S.mint("STARI"): None})
    jupiter(sada, udio)
    skok(cilj, S.mint("VELIKI"), sada)
    from kvaliteta import tkotrguje
    tkotrguje.prolaz()
