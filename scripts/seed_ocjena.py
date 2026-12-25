#!/usr/bin/env python3
"""Fixture for the quality score (25.12., kvaliteta/ocjena.py): NOT production data, never run on the server. Fills every
database the daily pass reads with made-up tokens whose facts differ in one known way, so a test and a screenshot can
say what the score must do with them.

    python3 scripts/seed_ocjena.py DIR [--prolaz] [--citano N]   # DIR becomes the DATA_DIR of a local app; --prolaz: score
                                    # them; --citano: how many tokens have a full read of their holders (all without it)

seed2() adds what version 2 reads: the largest holders over time, full reads of all holders, our wallets, posts on X.
seed(dir, now) returns {name: mint}; okolina(dir) = the environment that points every module at DIR."""
import hashlib
import json
import math
import os
import random
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
D, H = 86400, 3600
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def mint(ime):
    h = hashlib.sha256(ime.encode()).digest() + hashlib.sha256((ime + "x").encode()).digest()
    return "".join(B58[b % 58] for b in h[:40]) + "pump"


# name: (age days, value now, liquidity, daily volume, daily noise, top 10 %, holder change in 30 days)
OBICNI = {
    "VELIKI": (1000, 95e6, 4.2e6, 900e3, 0.035, 15, 0.04), "MIRNI": (900, 40e6, 2.6e6, 300e3, 0.03, 19, 0.03),
    "DUBOKI": (820, 24e6, 3.1e6, 500e3, 0.05, 18, 0.0), "STARI": (980, 21e6, 1.4e6, 120e3, 0.05, 33, -0.01),
    "SREDNJI": (700, 17e6, 900e3, 100e3, 0.06, 28, 0.01), "DIVLJI": (300, 33e6, 1.5e6, 2e6, 0.17, 26, 0.05),
    "POLAKO": (600, 9e6, 500e3, 70e3, 0.06, 22, 0.0), "TANKI": (640, 8e6, 130e3, 60e3, 0.06, 24, 0.0),
    "SVJEZI": (75, 6e6, 450e3, 400e3, 0.12, 30, 0.05), "PADA": (500, 5e6, 400e3, 90e3, 0.08, 36, -0.04),
    "TIHI": (720, 4.5e6, 200e3, 14e3, 0.05, 40, 0.0), "MRTVI": (650, 4e6, 180e3, 900, 0.001, 35, 0.0),
    "KUPLJEN": (400, 29e6, 260e3, 60e3, 0.05, 96, 0.2), "MALI1": (450, 3.5e6, 220e3, 55e3, 0.07, 20, 0.0),
    "MALI2": (420, 3e6, 260e3, 80e3, 0.09, 25, 0.01), "MALI3": (380, 2.6e6, 150e3, 30e3, 0.08, 30, 0.0),
    "MALI4": (550, 2.4e6, 240e3, 52e3, 0.055, 17, 0.02), "NOVINE": (200, 12e6, 700e3, 250e3, 0.1, 21, 0.03),
}
POSEBNI = {
    "BEZTOP": (800, 26e6, 2.4e6, 400e3, 0.035, None, 0.02),      # nobody read its holders
    "BEZLIKV": (800, 13e6, None, 300e3, 0.05, 20, 0.0),          # only one pool's liquidity is known
    "BEZSVI": (800, 11e6, 800e3, None, 0.05, 20, 0.0),           # no daily candles
    "MLADI": (59, 14e6, 900e3, 600e3, 0.06, 20, 0.0),            # a day too young
    "PRINT": (870, 19e6, 1.8e6, 300e3, 0.04, 18, 0.0),           # both sources: more can be made
    "NAMJESTEN": (300, 25e6, 2e6, 900e3, 0.02, 5, 0.1), "NECITAN": (700, 7e6, 6e5, 3e5, 0.06, 20, 0.0),
    "VRATA": (700, 50e6, 60e3, 0, 0.02, 20, 0.0), "SITNI": (700, 1.4e6, 200e3, 40e3, 0.05, 20, 0.0),
    "DIONICAx": (400, 30e6, 3e6, 900e3, 0.02, 10, 0.0),          # a tokenized stock: only on the long-term list
}
SVI = {**OBICNI, **POSEBNI}


def okolina(d):
    j = lambda n: os.path.join(d, n)   # noqa: E731
    return {"DATA_DIR": d, "OCJENA_DB": j("ocjena.db"), "MIDCAP_DB": j("midcap.db"), "DUGO_DB": j("dugo.db"), "PUBLIC_DB": j("public.db"),
            "KVALITETA_DB": j("kvaliteta.db"), "HOLDERI_DB": j("holderi.db"), "ZAPIS_DB": j("zapis.db"),
            "TOKENSTRANICE_DB": j("tokenstranice.db"), "WALLET_DB": j("wallets.db"), "KOL_DB": j("kol.db"), "MOC_DB": j("moc.db")}


def svijece(ime, danas, dana, px, vol, sum_):
    """[(day start, o, h, l, c, v)] ending at px; the last one is the day still running."""
    rg, p, out = random.Random(ime), 0.0, []
    for k in range(dana):
        out.append((danas - k, p, vol * math.exp(rg.gauss(0, 0.2)) if vol else 0.0))
        p -= rg.gauss(0, sum_)
        p *= 0.97          # it wanders but keeps its value
    return [(d * D, px * math.exp(x), px * math.exp(x) * 1.02, px * math.exp(x) * 0.98, px * math.exp(x), v) for d, x, v in reversed(out)]


def seed(d, now=None, tokeni=None):
    from dugo import store as dstore
    from holderi import store as hstore
    from kvaliteta import vrata, zdravlje
    from ui import coins
    from veliki import midcap
    from zapis import pisi
    now, j = int(now or time.time()), lambda n: os.path.join(d, n)   # noqa: E731
    danas, out = now // D, {}
    m, g, p = midcap.connect(j("midcap.db")), dstore.connect(j("dugo.db")), coins.connect(j("public.db"))
    k, h, z = vrata.connect(j("kvaliteta.db")), hstore.connect(j("holderi.db")), pisi.connect(j("zapis.db"))
    m.executescript(zdravlje.SCHEMA)
    m.execute("INSERT OR REPLACE INTO zdravlje_kv VALUES ('prvi', ?)", (now - 5 * D,))
    for i, (ime, (age, mc, liq, vol, sum_, top, tr)) in enumerate((tokeni or SVI).items(), 1):
        a = out[ime] = mint(ime)
        px, rod, dion = mc / 1e9, now - age * D, ime == "DIONICAx"
        meme = "stocks" if dion else "meme"
        k.execute("INSERT OR REPLACE INTO klasa VALUES (?,?,?,?,NULL,?,?,?,?,900,?)", (a, ime, ime + " coin", json.dumps([meme]), liq, mc, mc, vol, now - H))
        sv = svijece(ime, danas, min(age, 200), px, vol, sum_) if vol is not None else []
        g.execute("INSERT OR REPLACE INTO tokens (mint, symbol, name, created_ts, first_seen, last_dex, liquidity, mcap, vol24, candles_ts, status) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,'ok')", (a, ime, ime + " coin", rod, now - 90 * D, now, liq or 3e5, mc, vol, now - 3 * H))
        if dion or ime in ("STARI", "MIRNI", "KUPLJEN", "TIHI", "BEZTOP", "NAMJESTEN", "MLADI"):
            for kind in ("dugorocni", "jaki", "budjenje"):       # the old score is the wrong way round on purpose
                g.execute("INSERT OR REPLACE INTO snap VALUES (?,?,?,?,?,?,?,?,?,?)", (danas * D, a, kind, 40.0 + i, 100 - i, px, liq or 3e5, mc,
                          json.dumps({"starost_d": age, "holderi": 9000, "volumen_dan": vol}), "stari razlog"))
        dstore.put_candles(g, a, sv[-60:] if ime == "SVJEZI" else sv)
        if dion:
            continue
        lose, nec = ime == "NAMJESTEN", ime == "NECITAN"
        m.execute("INSERT OR REPLACE INTO tokens VALUES (?,?,?,?,'raydium',?,?,?,?,?,?,NULL,'seed',0,1,NULL)",
                  (a, i, ime, "P" + a, mc, liq or 3e5, vol, rod, now - 60 * D, now - 60))
        m.execute("INSERT OR REPLACE INTO snap (id, ts, px, mc, liq, v24, c24, c1h) VALUES (?,?,?,?,?,?,?,0.1)",
                  (i, now - 60, px, int(mc), int(liq or 3e5), int(vol or 3e5), round(random.Random(ime).uniform(-9, 12), 1)))
        m.execute("INSERT OR REPLACE INTO vrata VALUES (?,?,?,?,0)", (a, "bez_trgovanja" if ime == "VRATA" else None, now, now))
        m.executemany("INSERT OR REPLACE INTO c1d VALUES (?,?,?,?,?,?,?)", [(a, *r) for r in sv])
        m.execute("INSERT OR REPLACE INTO fill_ts VALUES (?,'c1d',?)", (a, now - 2 * H))
        for t in (32, 16, 0):
            m.execute("INSERT OR REPLACE INTO safety VALUES (?,?,?,?,90,1,0,?,0,'[]')",
                      (a, now - t * D - H, (top or 20) + 5, int(20000 * (1 + tr * (32 - t) / 30)), 1 if ime == "PRINT" else 0))
        if not nec:
            m.execute("INSERT OR REPLACE INTO zdravlje (mint, ishod, kod, znakovi, od, rodjen, jup_ts, rc_ts, cinj, clan) VALUES (?,?,?,'[]',?,?,?,?,?,1)",
                      (a, "nezdrav" if lose else "zdrav", "namjesteno" if lose else None, now - 9 * D, rod, now - H, now - 5 * H,
                       json.dumps({"ocjena": 60, "udio": 0.1, "trg24": 900, **({"liq": liq} if liq else {})})))
        p.execute("INSERT OR REPLACE INTO coins (mint, slug, symbol, name, rank, mcap, price, liq, holders, vol24, created, audit, updated, created_floor) "
                  "VALUES (?,?,?,?,?,?,?,?,9000,?,?,?,?,0)", (a, ime.lower(), ime, ime + " coin", i, mc, px, liq, vol,
                  time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(rod)), json.dumps({"mintAuthorityDisabled": ime != "PRINT"}), now - H))
        p.executemany("INSERT OR REPLACE INTO coin_hist VALUES (?,?,?,?,?,?)", [(a, now - t * D - H, px, mc, int(9000 * (1 + tr * (40 - t) / 30)), liq) for t in range(40)])
        if top is not None:
            h.executemany("INSERT OR REPLACE INTO profile VALUES (?,?,?,?,'rugcheck',?)", [(a, now - t * D - 2 * H, ime, mc, json.dumps(
                {"top10_ex": float(top), "hhi": 200, "insider_ex": 2, "shares": {"exchange": 20}})) for t in (0, 1, 10, 40)])
        z.execute("INSERT OR REPLACE INTO zapis (chain, mint, symbol, price, price_src, price_ts, mcap, mcap_kind, mcap_src, mcap_ts, liq, liq_kind, liq_src, liq_ts, vol24, "
                  "vol24_kind, vol24_src, vol24_ts, holders, holders_src, holders_ts, kvaliteta, updated_ts) VALUES ('solana',?,?,?,'jup',?,?,'mc','jup',?,?,?,'jup',?,?,'all','jup',?,9000,'jup',?,'ok',?)",
                  (a, ime, px, now - 60, mc, now - 60, liq or 3e5, "all" if liq else "pool", now - 60, vol or 3e5, now - 60, now - 60, now - 60))
    for c in (m, g, p, k, h, z):
        c.commit()
        c.close()
    return out


# name: (holders of 100 $ and more, share of crumbs, usual holding $, real holders in 30 days, largest holders now / then, stay, ours)
LJUDI = {
    "VELIKI": (900, 0.55, 60, 0.05, 1.02, 0.95, 5), "MIRNI": (700, 0.6, 80, 0.02, 1.0, 0.92, 2), "DUBOKI": (500, 0.6, 45, 0.0, 0.97, 0.9, 1),
    "STARI": (260, 0.7, 40, -0.02, 0.9, 0.8, 0), "KUPLJEN": (40, 0.85, 900, 0.1, 1.0, 0.95, 0), "PADA": (90, 0.8, 22, -0.09, 0.6, 0.55, 0),
    "TIHI": (60, 0.85, 18, 0.0, 0.95, 0.85, 0), "DIVLJI": (420, 0.65, 70, 0.04, 0.8, 0.7, 0),
}
X_KRAJ = 1797638400 + 8 * H      # 19 December 2026: the source of the posts closed


def _holderi(rg, stvarnih, sitnis, obicno):
    """Dollar holdings of one token: crumbs, small ones, real ones."""
    n = int(stvarnih * 1.6 / (1 - sitnis))
    out = [math.exp(rg.uniform(math.log(0.01), math.log(0.9))) for _ in range(int(n * sitnis))]
    out += [math.exp(rg.gauss(math.log(obicno), 0.5)) for _ in range(n - len(out) - stvarnih)]
    return out + [100 * math.exp(abs(rg.gauss(0, 1.1))) for _ in range(stvarnih)]


def seed2(d, now=None, citano=None):
    """After seed(). citano: only the first so many tokens have full reads (None = all)."""
    from dugo import store as dstore
    from holderi import store as hstore
    from kol import store as kstore
    from kvaliteta import vlasnici, vrata
    from veliki import moc
    from wallets import store as wstore
    now, j = int(now or time.time()), lambda n: os.path.join(d, n)   # noqa: E731
    h, k, g = hstore.connect(j("holderi.db")), vrata.connect(j("kvaliteta.db")), dstore.connect(j("dugo.db"))
    w, x, kc = wstore.connect(j("wallets.db")), moc.connect(j("moc.db")), kstore.connect(j("kol.db"))
    w.executescript("CREATE TABLE IF NOT EXISTS copy_rank (kind TEXT, target TEXT, as_of INTEGER, score REAL, proven INTEGER, copyable INTEGER, n INTEGER, "
                    "data TEXT, PRIMARY KEY (kind, target));")
    nasi = [f"nas{i}" for i in range(8)]
    for a in nasi:
        w.execute("INSERT OR REPLACE INTO copy_rank VALUES ('wallet',?,?,80,1,1,40,'{}')", (a, now))
    w.commit()
    skup = vlasnici.nasi_novcanici(j("wallets.db"), j("kol.db"), j("holderi.db"))
    dani = range(X_KRAJ // D - 45, X_KRAJ // D + 1)
    for i, (ime, (age, mc, liq, _vol, _s, top, tr)) in enumerate(SVI.items()):
        if ime == "DIONICAx":
            continue
        a, rg, px = mint(ime), random.Random(ime + "2"), mc / 1e9
        stv, sitnis, ob, rast, naj, ost, nas = LJUDI.get(ime, (400 + 25 * (i % 9), 0.65 + 0.02 * (i % 6), 40, 0.01 * (i % 3 - 1), 0.93, 0.85, i % 4 == 0))
        for t in (0, 7, 30):
            f = 1.0 if t else naj
            udio = [(f"{ime}-v{r}", (top or 20) / 10 * (1.5 - 0.11 * r) * f) for r in range(10)] + [(f"{ime}-v{r}", 0.05 * (30 - r) * f) for r in range(10, 18)]
            red = [("POOL" + ime, 5.0, "lp"), ("BURZA", 20.0, "exchange")] + [(o, p, "whale" if p >= 1 else "normal") for o, p in udio]
            h.executemany("INSERT OR REPLACE INTO snap VALUES (?,?,?,?,?,?,?,?,'')",
                          [(a, now - t * D - 2 * H, r, o, o, p / 100 * 1e9, p, c) for r, (o, p, c) in enumerate(red, 1)])
        k.executemany("INSERT OR REPLACE INTO klasa_dan VALUES (?,?,?,?,900,40,10,6)", [(a, now // D - t, int(9000 * (1 + tr * (40 - t) / 30)), tr / 30) for t in range(4)])
        g.execute("INSERT OR REPLACE INTO praceno VALUES (?,?,?)", (a, now - 2 * D, 1000 + 377 * i))
        if (citano is None or i < citano) and ime != "BEZTOP":
            svi = _holderi(rg, stv, sitnis, ob)
            for t in (30, 21, 14, 7, 0):
                z = vlasnici.Zbirka(h, a, now - t * D - 15 * H, skup, ["BURZA"], 6)
                if z.stara_ts is None and t == 0:
                    raise ValueError("snimka od prije mjesec dana ne postoji")
                novih = int(len(svi) * rast * (30 - t) / 30)
                lj = [(f"{ime}-{r}" if rg.random() < 1 - (1 - ost) * (30 - t) / 30 else f"{ime}-n{t}-{r}", u) for r, u in enumerate(svi[max(0, -novih):])]
                lj += [(f"{ime}-novi{r}", u) for r, u in enumerate(svi[-novih:] if novih > 0 else [])]
                lj += [(nasi[r], 900.0 + r) for r in range(int(nas))]
                sirovo = [(o, int(u / px * 1e6)) for o, u in lj] + [(f"{ime}-v{r}", int((top or 20) / 10 * (1.5 - 0.11 * r) / 100 * 1e15 * (naj if t == 0 else 1))) for r in range(10)]
                sirovo += [(f"{ime}-v{r}", int(0.05 * (30 - r) / 100 * 1e15 * (naj if t == 0 else 1))) for r in range(10, 18)]
                z.stranica(sirovo + [("BURZA", int(0.2 * 1e15))])
                z.spremi(h, "das")
        if ime not in ("NOVINE", "MALI4"):       # two tokens nobody searched for on X
            x.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"s:{a}", str(X_KRAJ)))
            sve = [[X_KRAJ - 46 * D, X_KRAJ]]         # searched every week; the searches of DIVLJI were cut short
            x.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (f"doseg:{a}", json.dumps(
                {"prvi": X_KRAJ, "trazeno": sve, "pokriveno": [[X_KRAJ - 10 * D, X_KRAJ]] if ime == "DIVLJI" else sve})))
            for dan in dani:
                for r in range((i * 7 + dan) % 5):
                    x.execute("INSERT OR REPLACE INTO posts VALUES (?,?,?,?,40,3,?,900,?,?)", (f"{ime}{dan}{r}", f"racun{(i * 3 + dan * 5 + r) % 60}", dan * D + H * (r % 7), f"gm ${ime} " + a,
                              2000 + 100 * r, a, X_KRAJ))
    for c in (h, k, g, w, x, kc):
        c.commit()
        c.close()


if __name__ == "__main__":
    cilj = os.path.abspath(sys.argv[1])
    os.makedirs(cilj, exist_ok=True)
    os.environ.update(okolina(cilj))
    seed(cilj)
    seed2(cilj, citano=int(sys.argv[sys.argv.index("--citano") + 1]) if "--citano" in sys.argv else None)
    if "--prolaz" in sys.argv:
        from kvaliteta import ocjena, ocjena2
        ocjena.prolaz()
        ocjena2.prolaz()
        from kvaliteta import ocjena2_provjera
        ocjena2_provjera.stanje()
