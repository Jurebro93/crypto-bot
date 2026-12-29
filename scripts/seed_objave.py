#!/usr/bin/env python3
"""Fixture for the post drafts (25.12., objave/): NOT production data, never run on the server. Made-up tokens on top of
scripts/seed_ocjena.py, plus what the other kinds read: calls, wallet buys, persons, the mood index, Bitcoin's last move, the week.

    python3 scripts/seed_objave.py DIR [--prolaz]              # DIR becomes the DATA_DIR of a local app; --prolaz: make the drafts
    python3 scripts/seed_objave.py DIR --primjeri FILE.md      # ten example drafts

seed(dir, now) returns {name: mint}; okolina(dir) = the environment; baze(dir) = [(module, attribute, path)] for tests."""
import json
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scripts import seed_ocjena as S  # noqa: E402

D, H = 86400, 3600
# as in seed_ocjena.OBICNI; NAMJESTEN is its staged one
TOKENI = {
    "GIGAFROG": (1000, 95e6, 4.2e6, 900e3, 0.035, 15, 0.09), "MOONCAT": (900, 40e6, 2.6e6, 300e3, 0.03, 19, 0.03),
    "TURTLE": (820, 24e6, 3.1e6, 500e3, 0.05, 18, 0.0), "SOCKS": (980, 21e6, 1.4e6, 120e3, 0.05, 33, -0.01),
    "PICKLE": (700, 17e6, 900e3, 100e3, 0.06, 28, 0.06), "WOBBLE": (300, 33e6, 1.5e6, 2e6, 0.17, 26, 0.05),
    "NOODLE": (600, 9e6, 500e3, 70e3, 0.06, 22, 0.0), "BISCUIT": (640, 8e6, 130e3, 60e3, 0.06, 24, 0.0),
    "TOASTY": (75, 6e6, 450e3, 400e3, 0.12, 30, 0.05), "MITTEN": (500, 5e6, 400e3, 90e3, 0.08, 36, -0.04),
    "QUIET": (720, 4.5e6, 200e3, 9e3, 0.05, 40, 0.0), "PEBBLE": (450, 3.5e6, 220e3, 55e3, 0.07, 20, 0.0),
    "WAFFLE": (420, 3e6, 260e3, 80e3, 0.09, 25, 0.01), "DUSTY": (380, 2.6e6, 150e3, 30e3, 0.08, 30, 0.0),
    "BUTTON": (550, 2.4e6, 240e3, 52e3, 0.055, 17, 0.02), "MARBLE": (200, 12e6, 700e3, 250e3, 0.1, 21, 0.03),
    "NAMJESTEN": (300, 25e6, 2e6, 900e3, 0.02, 5, 0.1),
}


def okolina(d):
    j = lambda n: os.path.join(d, n)   # noqa: E731
    return {**S.okolina(d), "OBJAVE_DB": j("objave.db"), "KOL_DB": j("kol.db"), "MARKET_DB": j("market.db"), "OSOBE_DB": j("osobe.db"),
            "MAKRO_SIT_DB": j("makro_sit.db"), "NASTOKEN_DB": j("nastoken.db"), "LEAGUE_DB": j("league.db")}


def baze(d):
    """The modules that keep their path from the import."""
    from dugo import store as dugo
    from kol import store as kol
    from league import store as league
    from makrosit import collect
    from market import store as market
    from ourtoken import store as nas
    from ui import coins
    o = okolina(d)
    return [(dugo, "DB", o["DUGO_DB"]), (kol, "DB", o["KOL_DB"]), (league, "DB", o["LEAGUE_DB"]), (collect, "DB", o["MAKRO_SIT_DB"]),
            (market, "DB", o["MARKET_DB"]), (nas, "DB", o["NASTOKEN_DB"]), (coins, "DB", o["PUBLIC_DB"])]


def btc_pomak(d, now, vrsta="leverage", smjer=1, kept=0.8):
    """Bitcoin's last move as makrosit/btcminuta stores it."""
    import sqlite3

    from makrosit import collect
    p0 = 88000.0
    p1 = p0 * (1 + smjer * 0.056)
    con = sqlite3.connect(os.path.join(d, "makro_sit.db"))
    con.executescript(collect.SCHEMA)
    t1 = int(now) // H * H - 3 * H
    con.execute("INSERT OR REPLACE INTO snap VALUES ('btcminuta', ?, 1, ?, NULL)", (int(now) - 600, json.dumps(
        {"ts": int(now) - 600, "_iz": ["hyperliquid"], "kind": vrsta, "scope": "one", "why": None, "bets": {"kind": vrsta, "chg": 0.06, "now": 0.06, "lim": 0.02},
         "mv": {"sign": smjer, "t0": t1 - 2 * H, "p0": p0, "t1": t1, "p1": p1, "pct": p1 / p0 - 1, "kept": kept}})))
    con.commit()
    con.close()


def raspolozenje(d, now, vrijednost=22, dana=17):
    from market import store as market
    con = market.connect(os.path.join(d, "market.db"))
    con.execute("DELETE FROM fng")
    rg, danas, v, red = random.Random(7), int(now) // D, 50.0, []
    for i in range(2200, dana, -1):
        v = min(92, max(8, v + rg.gauss((50 - v) * 0.03, 6)))
        red.append((danas - i, int(v)))
    red.append((danas - dana, 50))
    red += [(danas - i, vrijednost + i % 3) for i in range(dana - 1, -1, -1)]
    con.executemany("INSERT OR REPLACE INTO fng VALUES (?,?,'',?,?)", [(t * D, x, t * D, t * D) for t, x in red])
    con.executemany("INSERT OR REPLACE INTO btc VALUES (?,?)", [((danas - i) * D, 82000 + 480 * i) for i in range(60)])
    con.commit()
    con.close()


def tjedan(d, start, p24=0.41, n24=2870, p7=0.093, n7=2650):
    from report import pregled as P
    x = P._blank(start, start + 7 * D)
    x["blocks"]["grad"] = {"done": True, "ok": True, "why": [], "n": n24 + 240, "live": n24, "p24": p24, "n24": n24, "gap_h": 0, "down": False}
    x["blocks"]["prev"] = {"done": True, "ok": True, "why": [], "e1": start - 7 * D, "e2": start, "p7": p7, "n7": n7}
    for b in ("rug", "kol"):
        x["blocks"][b] = {"done": True, "ok": False, "why": []}
    x["built"] = start + 8 * D
    P._write(os.path.join(d, "tjedno", P.monday(start) + ".json"), x)


def seed(d, now=None):
    from kol import store as kol
    from league import mjera
    from league import store as league
    from osobe import store as osobe
    from report import pregled as P
    from upozorenja import store as upoz
    from veliki import midcap
    now, j = int(now or time.time()), lambda n: os.path.join(d, n)   # noqa: E731
    out = S.seed(d, now, TOKENI)
    # the staged share of the week: checked tokens nobody ever names
    m = midcap.connect(j("midcap.db"))
    kodovi = ["namjesteno"] * 23 + ["bez_kupaca"] * 11 + ["u_rukama"] * 7 + [None] * 187
    m.executemany("INSERT OR REPLACE INTO zdravlje (mint, ishod, kod, znakovi, od, rodjen, jup_ts, rc_ts, cinj, clan) VALUES (?,?,?,'[]',?,?,?,?,'{}',0)",
                  [(S.mint(f"n{i}"), "nezdrav" if k else "zdrav", k, now - 2 * D, now - 20 * D, now - H, now - 2 * H) for i, k in enumerate(kodovi)])
    m.commit()
    m.close()
    con = kol.connect(j("kol.db"))
    con.execute("INSERT INTO calls (tweet_id, token, handle, ts, kind) VALUES ('1', ?, 'obican', ?, 'call')", (out["GIGAFROG"], now - D))
    con.commit()
    con.close()
    w = [S.mint(f"novcanik{i}") for i in range(9)]
    con = league.connect(j("league.db"))
    mjera.ensure(con)
    for i, tok in ((0, "PICKLE"), (1, "PICKLE"), (2, "PICKLE"), (3, "PICKLE"), (4, "TURTLE"), (5, "TURTLE")):
        con.execute("INSERT INTO signal_mjera (source, gid, wallet, token, symbol, their_buy_ts, seen_ts, status) VALUES ('kopija',?,?,?,?,?,?,'open')",
                    (w[i], w[i], out[tok], tok, now - (i + 2) * H, now - (i + 2) * H + 5))
    upoz.ensure(con)
    from upozorenja import novcanici as N
    upoz.kv_put(con, N.UCINAK_K, {"ts": now - H, "vidjeno": 910, "izmjereno": 640, "plus": 205, "token_dana": 312, "td_plus": 97, "td_svi": 340, "td_svi_plus": 95, "od_ts": N.OD_TS, "do_ts": now})
    con.commit()
    con.close()
    con = osobe.connect(j("osobe.db"))
    con.executemany("INSERT OR REPLACE INTO os_member VALUES (?,?,0.9)", [(w[4], "p1"), (w[5], "p1")])
    con.commit()
    con.close()
    btc_pomak(d, now)
    raspolozenje(d, now)
    zadnji = P.weeks(now)
    tjedan(d, zadnji[-1][0] if zadnji else P.FIRST_WEEK)
    return out


def primjeri(d, now):
    """Ten texts: every kind once, and a second one of volume, holders and Bitcoin."""
    from objave import cinjenice as C
    out = []
    for v in ("bondanje", "namjesteni", "raspolozenje", "novcanici", "volumen", "holderi", "bitcoin"):
        out += C.IZVORI[v](now)[:2 if v in ("volumen", "holderi") else 1]
    btc_pomak(d, now, "leverage", -1, 0.3)
    out += C.bitcoin(now)
    slug = C._slugovi([k["mint"] for k in out if k["mint"]])
    return [dict(k, slug=slug.get(k["mint"])) for k in out]


if __name__ == "__main__":
    cilj = os.path.abspath(sys.argv[1])
    os.makedirs(cilj, exist_ok=True)
    os.environ.update(okolina(cilj))
    for mod, ime, put in baze(cilj):
        setattr(mod, ime, put)
    sad = int(time.time())
    seed(cilj, sad)
    from kvaliteta import ocjena
    ocjena.prolaz(now=sad)
    if "--prolaz" in sys.argv:
        from objave import posao
        posao.prolaz(now=sad)
    if "--primjeri" in sys.argv:
        from objave import tekst
        red = ["# Deset primjera nacrta", "", "Tokeni i brojke su izmišljeni (scripts/seed_objave.py). Jedino je povijest Bitcoinovih pomaka prava, iz spremljenog mjerenja.", ""]
        for i, k in enumerate(primjeri(cilj, sad), 1):
            t = tekst.napisi(k)
            red.append(f"## {i}. {tekst.NAZIV[k['vrsta']]}")
            red += (["", f"HR ({tekst.duljina(t['hr'])}/280)", "", t["hr"], "", f"EN ({tekst.duljina(t['en'])}/280)", "", t["en"], ""] if t else
                    ["", "NE PROLAZI: " + repr([(x, tekst.duljina(x)) for x in (tekst._hr(k['vrsta'], k['d']), tekst._en(k['vrsta'], k['d']))]), ""])
        with open(sys.argv[sys.argv.index("--primjeri") + 1], "w", encoding="utf-8") as f:
            f.write("\n".join(red))
