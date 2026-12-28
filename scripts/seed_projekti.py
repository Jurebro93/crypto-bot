#!/usr/bin/env python3
"""Fixture for the pages of the first 20 projects (27.12., projekti/): NOT production data, never run on the server.

    python3 scripts/seed_projekti.py DIR     # DIR = the DATA_DIR of a local app; also set PROJEKTI_DB=DIR/projekti.db

One reading of every project as the source gave it on 28.12.2026, rounded, and made-up bets of large accounts."""
import datetime as dt
import json
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# id: price, tokens on the market, all tokens, the largest possible number
CIJENE = {
    "aave": (94.25, 15447079, 16e6, 16e6), "aero": (0.404637, 795714797, 2135578125, None), "bnb": (463.91, 131507789, 131507789, 2e8),
    "cake": (1.52, 348271609, 359545757, 4e8), "ena": (0.125841, 13593750000, 15e9, 15e9), "eth": (1577.64, 122340956, 122340956, None),
    "hype": (69.22, 235009692, 947927858, 1e9), "jup": (0.193842, 3401817312, 6861485355, 1e10), "ldo": (0.217034, 822924518, 1e9, 1e9),
    "link": (7.7, 778099970, 1e9, 1e9), "lit": (2.6, 250100006, 981909280, 1e9), "near": (2.2, 1315529292, 1315529317, None),
    "ondo": (0.151605, 4869330647, 1e10, 1e10), "pendle": (0.945359, 174313072, 281527448, None),
    "pump": (0.00334861, 347057415178, 814916940097, 1e12), "ray": (1.32, 270093440, 554997227, 5.55e8),
    "render": (1.008, 556347323, 561981351, 644168762), "sky": (0.04408843, 23092314125, 23309771025, 23462665147),
    "sol": (59.76, 596691488, 639977790, None), "uni": (4.55, 605335632, 883620265, 1e9)}
# id: (number of listed companies, all they hold, the largest by name)
TVRTKE = {
    "bnb": (3, 686076, [("BNB Standard Corporation (formerly CEA Industries)", 515054), ("Nano Labs", 128000), ("The Brooker Group", 43022)]),
    "ena": (1, 3029e6, [("StablecoinX Inc", 3029e6)]), "link": (1, 562535, [("CaliberCos Inc", 562535)]), "near": (0, 0, []),
    "eth": (32, 8163703, [("BitMine Immersion", 6115953), ("SharpLink", 888938), ("The Ether Machine", 496712), ("Coinbase Global", 152649), ("Bit Digital", 128637)]),
    "hype": (4, 32612339, [("Hyperliquid Strategies Inc.", 29275085), ("Hyperion DeFi", 1930000), ("Galaxy Digital Holdings Ltd", 1212527), ("Lion Group Holding", 194727)]),
    "pump": (1, 216.8e6, [("GMEX Robotics (formerly Fitell Corporation)", 216.8e6)]),
    "sol": (22, 18822495, [("Forward Industries", 8727694), ("DeFi Development Corp.", 2600948), ("Upexi", 2173204), ("Solana Company", 2064717), ("Galaxy Digital Holdings Ltd", 760835)])}
KITOVI = {"HYPE": [32e6, 44e6, 6, 10], "ENA": [0.8e6, 4.6e6, 2, 7], "ETH": [410e6, 655e6, 31, 38], "SOL": [120e6, 98e6, 22, 19]}


def seed(path, now=None, bez=()):
    """path: projekti.db. bez: ids left out."""
    from projekti import podaci as P
    now = int(now or time.time())
    dan = P.dan_zg(now)
    con = sqlite3.connect(path)
    con.executescript(P.SCHEMA)
    for i, (px, u, uk, naj) in CIJENE.items():
        if i not in bez:
            con.execute("INSERT OR REPLACE INTO cijene VALUES (?,?,?,'ok',NULL,?,?,?,?,?)", (i, dan, now, px, px * u, u, uk, naj))
    for i, (n, svi, popis) in TVRTKE.items():
        if i not in bez:
            con.execute("INSERT OR REPLACE INTO tvrtke VALUES (?,?,?,'ok',NULL,?,?,?)", (i, dan, now, svi, n, json.dumps(
                [{"ime": a, "kolicina": b, "usd": b * CIJENE[i][0], "nabavno": None} for a, b in popis])))
    con.commit()
    con.close()
    return dt.date.fromisoformat(dan)


def kitovi(path, now=None):
    """path: makro_sit.db."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    con.execute("INSERT OR REPLACE INTO kv VALUES ('hl_projekti',?)", (json.dumps({"ts": int(now or time.time()), "racuna": 110, "coini": KITOVI}),))
    con.commit()
    con.close()


if __name__ == "__main__":
    seed(os.path.join(sys.argv[1], "projekti.db"))
    kitovi(os.path.join(sys.argv[1], "makro_sit.db"))
