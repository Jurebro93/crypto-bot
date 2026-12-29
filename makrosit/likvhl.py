"""How many bets with borrowed money would break if the price moved (28.12.2026.), from REAL positions: Hyperliquid is the one exchange where anybody can
read an account's open bet together with the price at which the exchange would close it. In place of the heat map (makrosit/likvkarta.py), which was a model
of another exchange's numbers.

Why not a map any more. Read on 28 Dec 2026 (3,730 accounts): the 50 largest longs and the 50 largest shorts of a coin hold more than half of all bets on it (Bitcoin 56 and
59 %, Ether 65 and 71 %, Solana 53 and 66 % of the bets on a rise and on a fall), and what looks like a pile at one price is nearly always one or two accounts. So the page says how much would break
within 5, 10 and 20 % each way and names the few largest bets; it draws no crowd that is not there, and says what it does not see.
And the price does not go to the larger pile: checked on this exchange's candles since September 2024 (hrpe_povijest.json, 9 checks, no link).

    izbor     once a night: which accounts have the largest bets. Candidates from the public leaderboard (KAND: the richest and the most active; the richest alone are
              mostly people who hold coins and bet nothing: the 120 accounts of kitovi.py held 10 % of the longs), one request each, 4,000 requests in about 40 minutes.
              That list weighs 40 MB; kitovi.py loads it once a day and keeps these candidates too (kitovi.kandidati), so here it is loaded only without that copy
    citaj     once an hour: the chosen accounts again (about 240 requests, a little over two minutes), one row a coin
A request weighs 2 of the 1,200 a minute the exchange allows one address (its documentation, 28.12.2026.); PACE_S keeps us at about a fifth (210 a minute). 429 = a minute of rest, twice, then the
reading is given up and the last one stays, with its time.

Stored: kv "hl_izbor" (the chosen addresses; never on a page, in an API or a log), snap "hl_karta" (40 days), table hlk_h (sums without addresses, never deleted; provjera() reads it).
ANALYSIS ONLY: nothing that trades reads this.

    python3 run_makro.py racuni        both, as due (run_sched: every hour, light)
"""
import json
import os
import time

H, D = 3600, 86400
COINS = ("BTC", "ETH", "SOL")
KORACI = (5, 10, 20)               # % from the price
KAND = (2500, 1500, 4000)          # by value, by the month's volume, at most
PO_STRANI = 50
MIN_USD = 100_000                  # a smaller bet is not one of the largest
NAJ, NAJ_DO = 3, 0.25              # single bets shown a side, and how far from the price
PACE_S = 0.35
IZBOR_KV = "hl_izbor"
SIRI = 20 * H
MIN_ODGOVORA = 0.8                 # share of the chosen accounts that must answer, else the sums would only look smaller
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hrpe_povijest.json")
SCHEMA = """CREATE TABLE IF NOT EXISTS hlk_h (ts INTEGER, coin TEXT, px REAL, oi REAL, racuna INTEGER, l_usd REAL, s_usd REAL, l_n INTEGER, s_n INTEGER,
    dolje TEXT, gore TEXT, PRIMARY KEY (coin, ts)) WITHOUT ROWID;"""


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def oklade(st):
    """[(coin, signed $: a long +, a short -, price of the forced closing or None)] of one clearinghouseState answer; raises when it is not one."""
    if not isinstance(st, dict) or not isinstance(st.get("assetPositions"), list):
        raise ValueError("čudan oblik")
    out = []
    for x in st["assetPositions"]:
        p = (x or {}).get("position") or {}
        n, usd = _f(p.get("szi")), _f(p.get("positionValue"))
        if p.get("coin") in COINS and n and usd and abs(usd) >= MIN_USD:
            liq = _f(p.get("liquidationPx"))
            out.append((p["coin"], abs(usd) if n > 0 else -abs(usd), liq if liq and liq > 0 else None))
    return out


class Citac:
    """The accounts one after another, patient with a busy exchange. net(body) -> the answer."""

    def __init__(self, net, sleep=time.sleep):
        self.net, self.sleep, self.odmora = net, sleep, 0

    def pitaj(self, body):
        while True:
            try:
                return self.net(body)
            except Exception as e:  # noqa: BLE001
                if getattr(e, "code", None) != 429 or self.odmora >= 2:
                    raise
                self.odmora += 1
                self.sleep(60)

    def racuni(self, adrese):
        """{address: oklade()} of those that answered."""
        out, zaredom = {}, 0
        for i, a in enumerate(adrese):
            if i:
                self.sleep(PACE_S)
            try:
                out[a] = oklade(self.pitaj({"type": "clearinghouseState", "user": a}))
                zaredom = 0
            except Exception:  # noqa: BLE001 - one account failing does not stop the reading
                zaredom += 1
                if zaredom >= 15:
                    break
        return out


def odaberi(racuni, n=PO_STRANI):
    """The addresses with the n largest bets on each side of each coin."""
    uz = {}
    for a, red in racuni.items():
        for coin, usd, _liq in red:
            uz.setdefault((coin, usd > 0), []).append((abs(usd), a))
    return sorted({a for red in uz.values() for _u, a in sorted(red, reverse=True)[:n]})


def zbroji(racuni, trziste):
    """{coin: sums} of one reading. trziste: {coin: (price, open interest in $)}."""
    out = {}
    for coin, (px, oi) in trziste.items():
        red = [(usd, liq) for r in racuni.values() for c, usd, liq in r if c == coin]
        x = {"px": px, "oi": oi, "dolje": {}, "gore": {}, "naj": []}
        for ime, znak in (("l", 1), ("s", -1)):
            s = [abs(u) for u, _l in red if u * znak > 0]
            x[ime + "_usd"], x[ime + "_n"] = sum(s), len(s)
        for smjer, znak in (("dolje", 1), ("gore", -1)):           # a long breaks below the price, a short above it
            # a closing price on the wrong side of the price is a bet that is being closed right now
            b = sorted((abs(liq / px - 1), abs(u), liq) for u, liq in red if u * znak > 0 and liq and (px - liq) * znak > 0)
            for k in KORACI:
                u = [v for d, v, _l in b if d <= k / 100]
                x[smjer][str(k)] = [round(sum(u)), len(u)]
            x["naj"] += [[smjer, round(v), liq] for d, v, liq in sorted((t for t in b if t[0] <= NAJ_DO), key=lambda t: -t[1])[:NAJ]]
        out[coin] = x
    return out


def trziste(net):
    """{coin: (price between the best orders of this exchange, open interest in $ as it gives it: both sides added up, collect.HL_OBJE)}."""
    m, c = net({"type": "metaAndAssetCtxs"})
    ime = {u["name"]: x for u, x in zip(m["universe"], c)}
    out = {}
    for coin in COINS:
        px, oi = _f(ime[coin].get("midPx")), _f(ime[coin].get("openInterest"))
        if not px or not oi:
            raise ValueError(f"{coin}: nema cijene")
        out[coin] = (px, oi * px)
    return out


def _net(body):
    from makrosit import collect as C
    return C._json(C.HL, body=body)


def _izbor(con):
    r = con.execute("SELECT v FROM kv WHERE k=?", (IZBOR_KV,)).fetchone()
    try:
        return json.loads(r[0]) if r else {}
    except (ValueError, TypeError):
        return {}


def izbor(now, con, net=_net, sleep=time.sleep, stream_fn=None):
    """The night's wide reading; was the list of 40 MB loaded for it. It is not, while the candidates that kitovi.py took out of its own loading are less than a day
    old. The old choice stays when fewer than half of the candidates answered."""
    from makrosit import kitovi
    kand = kitovi.kandidati(con, now, KAND)
    preuzet = not kand
    if preuzet:
        s = (stream_fn or kitovi._lb_stream)()
        try:
            kand = kitovi.leaderboard_top(s, *KAND)
        finally:
            getattr(s, "close", lambda: None)()
    r = Citac(net, sleep).racuni(kand)
    if len(r) < len(kand) / 2 or not any(r.values()):
        raise ValueError(f"javilo se {len(r)} od {len(kand)}")
    a = odaberi(r)
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (IZBOR_KV, json.dumps({"ts": int(now), "a": a, "od": len(r)})))
    con.commit()
    return preuzet


def citaj(now, con, net=_net, sleep=time.sleep):
    """The hourly reading: the snap row, and one row a coin in hlk_h."""
    a = _izbor(con).get("a") or []
    if not a:
        raise ValueError("još nema izbora računa")
    r = Citac(net, sleep).racuni(a)
    if len(r) < MIN_ODGOVORA * len(a):
        raise ValueError(f"javilo se {len(r)} od {len(a)} računa")
    z = zbroji(r, trziste(net))
    con.executescript(SCHEMA)
    con.executemany("INSERT OR REPLACE INTO hlk_h VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [(int(now), c, x["px"], x["oi"], len(r), x["l_usd"], x["s_usd"], x["l_n"], x["s_n"], json.dumps(x["dolje"]), json.dumps(x["gore"])) for c, x in z.items()])
    con.commit()
    return {"coini": z, "racuna": len(r), "_iz": ["hyperliquid"]}


def posao(now=None, con=None, net=_net, sleep=time.sleep, noc=None, log=print, stream_fn=None):
    """One run of the job: the choice when it is due (at night; the first one ever at once), then the hourly reading. {what: "ok" / error}."""
    from makrosit import collect as C, izvori
    if not izvori.dohvat(("hyperliquid",)):
        return {}
    now, svoj = int(now or time.time()), con is None
    con = con or C.connect()
    out, popis = {}, ""
    try:
        ts = _izbor(con).get("ts") or 0
        if not ts or (now - ts >= SIRI and (C._night(now) if noc is None else noc)):
            try:
                popis = "; popis računa preuzet" if izbor(now, con, net, sleep, stream_fn) else "; popis računa od kitova, bez novog preuzimanja"
                out["izbor"] = "ok"
            except Exception as e:  # noqa: BLE001 - yesterday's choice is still good
                out["izbor"] = C._err(e)
        try:
            C._store(con, "hl_karta", now, citaj(now, con, net, sleep))
            out["karta"] = "ok"
        except Exception as e:  # noqa: BLE001 - the last reading stays, with its time
            C._store(con, "hl_karta", now, err=C._err(e))
            out["karta"] = C._err(e)
    finally:
        if svoj:
            con.close()
    if log and out:
        log("najveće oklade: " + ", ".join(f"{k} {v}" for k, v in out.items()) + popis)
    return out


# ---------- does the price go where more would break ------------------------------------------------------------------------

def povijest(mjesto=None, _c={}):  # noqa: B006 - the file is read once
    """The check on the exchange's own candles (made by hand, 28.12.2026.): {} where it may not stand."""
    from makrosit import izvori
    if OUT not in _c:
        try:
            with open(OUT, encoding="utf-8") as f:
                _c[OUT] = json.load(f)
        except (OSError, ValueError):
            _c[OUT] = {}
    return izvori.datoteka("hrpe_povijest.json", _c[OUT], mjesto)


def nagib(dolje, gore, korak="10"):
    """(above - below) / both within `korak` %, None when nothing would break."""
    a, b = gore[korak][0], dolje[korak][0]
    return (a - b) / (a + b) if a + b > 0 else None


def provjera(con):
    """The same question on our own real readings: one reading a day against Bitcoin's (Ether's, Solana's) next day and next three. By the rule of ui/zakljucci,
    so nothing can be said before 20 separate three-day windows, 60 days. {"od", "dana", "veze": {"BTC|1": level's input, ...}, "razine": {...}}."""
    from ui import zakljucci as Z
    veze, od, dana = {}, None, 0
    for coin in COINS:
        prvi = {}
        for ts, px, dn, up in con.execute("SELECT ts, px, dolje, gore FROM hlk_h WHERE coin=? ORDER BY ts", (coin,)):
            prvi.setdefault(ts // D, (px, nagib(json.loads(dn), json.loads(up))))
        if prvi:
            od, dana = min(od or 1 << 60, min(prvi) * D), max(dana, len(prvi))
        for k in (1, 3):
            red = [(n, prvi[d + k][0] / px - 1) for d, (px, n) in sorted(prvi.items()) if n is not None and d + k in prvi]
            v = Z.veza([x for x, _y in red], [y for _x, y in red])
            veze[f"{coin}|{k}"] = {**v, "n_odv": len(red) // k}
    return {"od": od, "dana": dana, "veze": veze, "razine": {k: Z.level(v, len(veze)) for k, v in veze.items()}}
