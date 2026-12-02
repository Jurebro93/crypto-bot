#!/usr/bin/env python3
"""Fixture for the fresh first screen of /pregled (1.12.): NOT production data, never run on the server. On top of
scripts/seed_tokeni.py (midcap.db, tokenstranice.db, insajderi.db, kol.db) it fills what ui/pregledsvjeze.py reads:

    hype.db      chain_trades: fresh buys (minutes to hours old) of the seeded groups' wallets, of a person's wallets
                 and of ordinary watched wallets, plus old buys (2 days) that must never show
    osobe.db     one person with a nickname owning two of the buying wallets
    kol.db       fresh calls (2-20 h old) on tracked midcaps with mcap0, older calls with r24h (the hit rate), one
                 stale call (3 days) that must never show
    bnb.db       two BNB Chain pumps today, one last week
    tocnost.db   one night of the accuracy table

    python3 scripts/seed_pregled.py DIR            # seed_tokeni + this into DIR
    python3 scripts/seed_pregled.py DIR --stale    # only old rows: every fresh block must stay hidden

seed(paths, now=None, stale=False) returns {"buys": [...mints...], "calls": [...], "stale_mint": mint, ...}.
"""
import json
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts import seed_tokeni as ST  # noqa: E402

H, D = 3600, 86400
HYPE_SCHEMA = ("CREATE TABLE IF NOT EXISTS chain_trades (sig TEXT, wallet TEXT, mint TEXT, side TEXT, ts INTEGER, "
               "sol REAL, PRIMARY KEY (sig, mint)); CREATE INDEX IF NOT EXISTS chain_trades_ts ON chain_trades (ts);")


def paths_in(d):
    p = ST.paths_in(d)
    p.update({k: os.path.join(d, f"{k}.db") for k in ("hype", "osobe", "bnb", "tocnost")})
    return p


def env(p):
    return {"MIDCAP_DB": p["midcap"], "INSAJDERI_DB": p["insajderi"], "TOKENSTRANICE_DB": p["tokenstranice"],
            "KOL_DB": p["kol"], "HYPE_DB": p["hype"], "OSOBE_DB": p["osobe"], "BNB_DB": p["bnb"],
            "TOCNOST_DB": p["tocnost"]}


def seed(p, now=None, stale=False, base=None):
    now = int(now or time.time())
    base = base or ST.seed(p, now=now, paused=True)
    toks = base["tokens"]
    groups = [g for g in base["groups"] if g[1] == "prije_pumpe"]
    out = {"buys": [], "calls": [], "stale_mint": toks[3][0], "now": now}
    age = (lambda s: s + 2 * D) if stale else (lambda s: s)

    hc = sqlite3.connect(p["hype"])
    hc.executescript(HYPE_SCHEMA)
    hc.execute("DELETE FROM chain_trades")
    rows = []
    k = 0

    def buy(w, mint, ago):
        nonlocal k
        k += 1
        rows.append((f"sig{k}", w, mint, "buy", now - age(ago), 0.5))
    # token A: two proven groups + an ordinary wallet, 4 min ago (the top row)
    a = toks[10][0]
    buy(groups[0][2][0], a, 4 * 60)
    buy(groups[1][2][0], a, 9 * 60)
    buy("ordinaryWallet111111111111111111111111111", a, 20 * 60)
    # token B: the person's two wallets + one more watched wallet, 50 min ago
    b = toks[11][0]
    buy("personWalletA11111111111111111111111111111", b, 50 * 60)
    buy("personWalletB11111111111111111111111111111", b, 55 * 60)
    buy("ordinaryWallet222222222222222222222222222", b, 70 * 60)
    # token C: two ordinary watched wallets, 3 h ago
    c = toks[12][0]
    buy("ordinaryWallet333333333333333333333333333", c, 3 * H)
    buy("ordinaryWallet444444444444444444444444444", c, 3 * H + 300)
    # a single ordinary wallet: never listed
    buy("ordinaryWallet555555555555555555555555555", toks[13][0], 30 * 60)
    # old buys of a proven group (2 days): never on the first screen
    buy(groups[2][2][0], out["stale_mint"], 2 * D)
    hc.executemany("INSERT OR REPLACE INTO chain_trades VALUES (?,?,?,?,?,?)", rows)
    hc.commit()
    hc.close()
    out["buys"] = [a, b, c]

    from osobe import store as ostore
    oc = ostore.connect(p["osobe"])
    oc.execute("DELETE FROM os_member")
    oc.execute("DELETE FROM os_persons")
    for w in ("personWalletA11111111111111111111111111111", "personWalletB11111111111111111111111111111"):
        oc.execute("INSERT INTO os_member VALUES (?,?,?)", (w, "p1", 0.8))
    oc.execute("INSERT INTO os_persons (pid, members, n_wallets, conf, nickname, updated) VALUES (?,?,?,?,?,?)",
               ("p1", "[]", 2, 0.8, "Tihi berač iz žabljeg jezera", now))
    oc.commit()
    oc.close()

    from kol import store as kstore
    kc = kstore.connect(p["kol"])
    kc.execute("DELETE FROM calls WHERE tweet_id LIKE 'pgseed%'")
    fresh = [("analiticar", toks[20], 2 * H, 0.8), ("brzi_prst", toks[21], 6 * H, 1.25), ("analiticar", toks[22], 20 * H, 1.0)]
    for i, (h, (m, sym, mc), ago, f) in enumerate(fresh):
        kc.execute("INSERT OR REPLACE INTO calls (tweet_id, token, handle, ts, url, text, kind, first_by_kol, mcap0, "
                   "symbol) VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (f"pgseed{i}", m, h, now - age(ago), f"https://x.com/{h}/status/{i}", "$X", "call", 1, mc * f, sym))
        out["calls"].append(m)
    kc.execute("INSERT OR REPLACE INTO calls (tweet_id, token, handle, ts, kind, first_by_kol, mcap0) VALUES "
               "(?,?,?,?,?,?,?)", ("pgseedold", toks[23][0], "analiticar", now - 3 * D, "call", 1, 5e6))
    for i in range(12):   # the hit rate: older measured calls
        m = toks[40 + i][0]
        kc.execute("INSERT OR REPLACE INTO calls (tweet_id, token, handle, ts, kind, first_by_kol, mcap0, r24h) VALUES "
                   "(?,?,?,?,?,?,?,?)", (f"pgseedh{i}", m, "analiticar", now - (2 + i % 9) * D, "call", 1, 4e6,
                                         0.2 if i % 3 else -0.3))
    kc.commit()
    kc.close()

    from bnb import store as bstore
    bc = bstore.connect(p["bnb"])
    bc.execute("DELETE FROM bnb_events")
    for i, (sym, ago, x) in enumerate((("BNBDOG", 3 * H, 2.4), ("CAKEFROG", 9 * H, 1.6), ("OLDBNB", 6 * D, 3.0))):
        bc.execute("INSERT INTO bnb_events (chain, eid, kind, token, symbol, t0, peak_x, tier, peak_mc) VALUES "
                   "(?,?,?,?,?,?,?,?,?)", ("bsc", f"e{i}", "jump", f"0x{i:040x}", sym, now - age(ago), x, "pumpa2", 5e6))
    bc.commit()
    bc.close()

    from tocnost import store as tstore
    tc = tstore.connect(p["tocnost"])
    tc.execute("DELETE FROM tocnost")
    as_of = now - (5 * D if stale else 5 * H)
    for score, bucket, n, corr in (("rug", "PROLAZI", 40, 35), ("rug", "VISOK RIZIK", 12, 9),
                                   ("kol", "drzi_se", 14, 9), ("hype", "50 i više", 6, 3)):
        tc.execute("INSERT INTO tocnost (as_of, score, bucket, dir, n, k, correct, enough) VALUES (?,?,?,?,?,?,?,?)",
                   (as_of, score, bucket, 1, n, corr, corr, 1 if n >= 10 else 0))
    tc.commit()
    tc.close()
    return out


if __name__ == "__main__":
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    for k, v in env(paths_in(d)).items():
        os.environ[k] = v
    o = seed(paths_in(d), stale="--stale" in sys.argv)
    print(f"seed_pregled: {len(o['buys'])} tokena s kupnjama, {len(o['calls'])} poziva u {d}")
