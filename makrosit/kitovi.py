"""Hyperliquid whales on the meme perps (5.12.2026., vlasnik, "inspirirano liquidate.fun"): the largest open positions
of the biggest Hyperliquid accounts on the meme perps and on BTC / SOL, where they would be liquidated, and how far
that is from the price.

Sources (free, public, keyless):
  leaderboard  https://stats-data.hyperliquid.xyz/Mainnet/leaderboard: every account with its value and its volume
               (a ~40 MB JSON, checked 5.12.). Read ONCE A DAY as a stream (never json.load: that took 340 MB of
               memory), the rows cut out one by one; only the chosen addresses are kept (kv "hl_kitovi_adrese"). 28.12.: out of
               the same reading also the wider choice of makrosit/likvhl.py (kv KAND_KV), so the 40 MB come once a day, not twice.
  positions    POST https://api.hyperliquid.xyz/info {"type": "clearinghouseState", "user": <address>} for each chosen
               account (weight 2 of Hyperliquid's 1200 per minute and IP), paced PACE_S apart.
Choice: the TOP_VALUE largest accounts by account value plus the TOP_VOLUME most active by the month's volume (not
already in), N_MAX at most. Refreshed every EVERY_H hours (6 since 8.12.; was 2): about 4 x 120 = 480 position reads
a day (was 12 x 120 = 1,440; ~240 weight a pass, a fifth of one minute's limit) plus 1 leaderboard download a day.

Stored (makro_sit.db, source "hl_kitovi"): per coin the whale long / short USD and counts, the liquidation clusters
(the long positions' liquidation prices below the price and the shorts' above, binned by distance; the bin with the
most USD and its USD-weighted price), and the TOP_POS largest single positions (shortened address, side, size USD,
entry, liquidation price, leverage). No account is named or described: an address is only an address.
25.12. (obavijesti): from the same answers the larger BTC / ETH / SOL positions of every read account, the last readings
only, in kv VELIKE_KV under a short hash of the address: upozorenja/izvori.kit compares them. Never on a page or in an API.
27.12. (stranice projekata): also from the same answers, no new request: how much these accounts hold long and short in the coins
of projekti/, as sums and counts only, no account (kv PROJEKTI_KV, read by projekti/podaci.kitovi). 28.12.: the last reading of every
UTC day also stays in a table of its own (hl_projekti_dan), never deleted; nothing shows it yet.
"""
import hashlib
import heapq
import json
import re
import time

from makrosit import collect as C

LEADERBOARD = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
TOP_VALUE, TOP_VOLUME, N_MAX = 80, 40, 120
PACE_S = 0.3
EVERY_H = C.KITOVI_EVERY_H   # the schedule itself: collect.SOURCES
LB_EVERY = 86400
TOP_POS = 15
MIN_POS_USD = 10_000  # a position smaller than this is not a whale's bet (dust left on big accounts)
BIN = 0.02            # liquidation clusters: 2 % of distance per bin
MAX_DIST = 0.5        # liquidation prices further than 50 % from the price are not a cluster near the price
COINS = ("BTC", "SOL") + C.MEMES
VELIKE_KV = "hl_kitovi_velike"      # [{"ts", "acc": [accounts read], "poz": [[account, coin, signed USD]]}], oldest first
VELIKE_COINS, VELIKE_MIN, VELIKE_N = ("BTC", "ETH", "SOL"), 100_000, 3
# the coins of the project pages (projekti/kartoni) as Hyperliquid names them; it has no market for RAY
PROJEKTI_KV = "hl_projekti"        # {"ts", "racuna": accounts read, "coini": {coin: [long $, short $, n long, n short]}}
PROJEKTI_SCHEMA = "CREATE TABLE IF NOT EXISTS hl_projekti_dan (dan TEXT PRIMARY KEY, v TEXT)"      # v: the same as in kv
PROJEKTI_COINS = ("HYPE", "PUMP", "AAVE", "SKY", "UNI", "JUP", "ENA", "LINK", "AERO", "LDO", "CAKE", "PENDLE", "LIT", "ONDO", "RENDER",
                  "NEAR", "SOL", "ETH", "BNB", "XRP", "TRX", "ZEC", "ADA", "XLM", "AVAX", "SUI", "TAO", "GRAM", "HBAR")
LB_MAX_BYTES = 120 * 1024 * 1024
KAND_KV = "hl_kandidati"           # {"ts", "kand": likvhl.KAND it was made by, "a": [addresses]}, only from a whole list
KRAJ = re.compile(rb"\}\s*\]\s*\}\s*$")   # the last account, the end of the list, the end of the answer (the real one of 28.12., 48,869 accounts, has this once)
ROW = re.compile(rb'"ethAddress"\s*:\s*"(0x[0-9a-fA-F]{40})"')
VAL = re.compile(rb'"accountValue"\s*:\s*"(-?[0-9.eE+-]+)"')
MONTH = re.compile(rb'\[\s*"month"\s*,\s*\{[^}]*?"vlm"\s*:\s*"(-?[0-9.eE+-]+)"')


def leaderboard_izbori(stream, izbori, chunk=1 << 18):
    """([addresses] for each (top_value, top_volume, n_max) of izbori, is the list whole), all from ONE reading of the leaderboard as
    a byte stream, row by row (constant memory). A choice: the top_value accounts by account value, then the top_volume by the month's
    volume that are not in yet; n_max at most. Whole: it came to its end; a connection that breaks in the middle raises nothing."""
    hrpe = [([], [], v, v + m) for v, m, _n in izbori]   # min-heaps of (value, address), and how many each keeps
    buf = b""
    total = 0

    def take(seg):
        m = ROW.search(seg)
        if not m:
            return
        addr = m.group(1).decode().lower()
        v, mv = VAL.search(seg), MONTH.search(seg)
        val = C._f(v.group(1).decode()) if v else None
        vol = C._f(mv.group(1).decode()) if mv else None
        for by_val, by_vol, n_val, n_vol in hrpe:
            for heap, x, k in ((by_val, val, n_val), (by_vol, vol, n_vol)):
                if x is None or k <= 0:
                    continue
                if len(heap) < k:
                    heapq.heappush(heap, (x, addr))
                elif x > heap[0][0]:
                    heapq.heapreplace(heap, (x, addr))

    while True:
        data = stream.read(chunk)
        if not data:
            break
        total += len(data)
        if total > LB_MAX_BYTES:
            raise ValueError("ljestvica prevelika")
        buf += data
        starts = [m.start() for m in ROW.finditer(buf)]
        if len(starts) < 2:
            continue
        for a, b in zip(starts, starts[1:]):
            take(buf[a:b])
        buf = buf[starts[-1]:]
    if buf:
        take(buf)
    popisi = []
    for (by_val, by_vol, _v, najvise), (_tv, _tm, n_max) in zip(hrpe, izbori):
        out = [a for _x, a in sorted(by_val, reverse=True)]
        seen = set(out)
        for _x, a in sorted(by_vol, reverse=True):
            if len(out) >= min(n_max, najvise):
                break
            if a not in seen:
                out.append(a)
                seen.add(a)
        popisi.append(out[:n_max])
    return popisi, bool(KRAJ.search(buf))


def leaderboard_top(stream, top_value=TOP_VALUE, top_volume=TOP_VOLUME, n_max=N_MAX, chunk=1 << 18):
    """One choice alone: [address], n_max at most (leaderboard_izbori)."""
    return leaderboard_izbori(stream, ((top_value, top_volume, n_max),), chunk)[0][0]


def _lb_stream():
    import urllib.request
    req = urllib.request.Request(LEADERBOARD, headers={"User-Agent": C.UA})
    return urllib.request.urlopen(req, timeout=60)


def positions(state, addr):
    """[{coin, side, usd, entry, liq, lev, mark, addr}] of one clearinghouseState answer (the tracked coins only)."""
    out = []
    for ap in (state or {}).get("assetPositions") or []:
        p = (ap or {}).get("position") or {}
        coin = p.get("coin")
        if coin not in COINS:
            continue
        szi, val = C._f(p.get("szi")), C._f(p.get("positionValue"))
        if not szi or not val or abs(val) < MIN_POS_USD:
            continue
        lev = (p.get("leverage") or {}).get("value")
        out.append({"coin": coin, "side": "long" if szi > 0 else "short", "usd": abs(val),
                    "entry": C._f(p.get("entryPx")), "liq": C._f(p.get("liquidationPx")),
                    "lev": C._f(lev), "mark": abs(val / szi), "addr": addr})
    return out


def velike(state):
    """[(coin, signed USD: long +, short -)] of one answer's BTC / ETH / SOL positions from VELIKE_MIN up."""
    out = []
    for ap in (state or {}).get("assetPositions") or []:
        p = (ap or {}).get("position") or {}
        szi, val = C._f(p.get("szi")), C._f(p.get("positionValue"))
        if p.get("coin") in VELIKE_COINS and szi and val and abs(val) >= VELIKE_MIN:
            out.append((p["coin"], round(abs(val)) * (1 if szi > 0 else -1)))
    return out


def projekti(state):
    """[(coin, signed USD: long +, short -)] of one answer's positions in the project coins from MIN_POS_USD up."""
    out = []
    for ap in (state or {}).get("assetPositions") or []:
        p = (ap or {}).get("position") or {}
        szi, val = C._f(p.get("szi")), C._f(p.get("positionValue"))
        if p.get("coin") in PROJEKTI_COINS and szi and val and abs(val) >= MIN_POS_USD:
            out.append((p["coin"], round(abs(val)) * (1 if szi > 0 else -1)))
    return out


def spremi_projekte(con, now, poz, racuna):
    """poz: projekti() of all accounts read in this pass, joined."""
    z = {}
    for coin, usd in poz:
        r = z.setdefault(coin, [0, 0, 0, 0])
        i = 0 if usd > 0 else 1
        r[i] += abs(usd)
        r[i + 2] += 1
    v = json.dumps({"ts": int(now), "racuna": racuna, "coini": z})
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (PROJEKTI_KV, v))
    con.execute(PROJEKTI_SCHEMA)
    con.execute("INSERT OR REPLACE INTO hl_projekti_dan VALUES (?,?)", (time.strftime("%Y-%m-%d", time.gmtime(now)), v))
    con.commit()


def spremi_velike(con, now, racuni):
    """racuni: {address: velike()} of the accounts read in this pass."""
    r = con.execute("SELECT v FROM kv WHERE k=?", (VELIKE_KV,)).fetchone()
    try:
        old = json.loads(r[0]) if r else []
    except (ValueError, TypeError):
        old = []
    kratko = {a: hashlib.sha256(a.encode()).hexdigest()[:10] for a in racuni}
    old.append({"ts": int(now), "acc": list(kratko.values()), "poz": [[kratko[a], c, u] for a, v in racuni.items() for c, u in v]})
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (VELIKE_KV, json.dumps(old[-VELIKE_N:])))
    con.commit()


def liq_distance(p):
    """Signed distance from the mark to the liquidation price (a long: negative, the price must fall), None without
    one (cross margin with enough collateral has none)."""
    if not p.get("liq") or not p.get("mark") or p["liq"] <= 0:
        return None
    return p["liq"] / p["mark"] - 1


def short_addr(a):
    return f"{a[:6]}…{a[-4:]}" if a and len(a) > 12 else a


def aggregate(pos, n_accounts):
    """The stored summary: per coin long / short USD and counts, the nearest liquidation clusters and the top
    positions."""
    per = {}
    for p in pos:
        c = per.setdefault(p["coin"], {"long_usd": 0.0, "short_usd": 0.0, "n_long": 0, "n_short": 0, "mark": p["mark"],
                                       "bins": {"long": {}, "short": {}}})
        c["long_usd" if p["side"] == "long" else "short_usd"] += p["usd"]
        c["n_long" if p["side"] == "long" else "n_short"] += 1
        d = liq_distance(p)
        if d is None or abs(d) > MAX_DIST:
            continue
        if (p["side"] == "long") != (d < 0):   # a liquidation on the wrong side of the price: already past, skip
            continue
        b = int(abs(d) // BIN)
        x = c["bins"][p["side"]].setdefault(b, [0.0, 0.0, 0])
        x[0] += p["usd"]
        x[1] += p["usd"] * p["liq"]
        x[2] += 1
    coins = {}
    for coin, c in per.items():
        row = {k: c[k] for k in ("long_usd", "short_usd", "n_long", "n_short", "mark")}
        for side in ("long", "short"):
            bins = c["bins"][side]
            if bins:
                b, (usd, wpx, n) = max(bins.items(), key=lambda kv: kv[1][0])
                near_b = min(bins)
                nu, nw, nn = bins[near_b]
                row[f"cl_{side}"] = {"px": wpx / usd, "usd": usd, "n": n, "dist": (wpx / usd) / c["mark"] - 1}
                row[f"near_{side}"] = {"px": nw / nu, "usd": nu, "n": nn, "dist": (nw / nu) / c["mark"] - 1}
        coins[coin] = row
    top = sorted(pos, key=lambda p: -p["usd"])[:TOP_POS]
    return {"coins": coins, "n_accounts": n_accounts, "n_pos": len(pos),
            "top": [{"addr": short_addr(p["addr"]), "coin": p["coin"], "side": p["side"], "usd": p["usd"],
                     "entry": p["entry"], "liq": p["liq"], "lev": p["lev"], "dist": liq_distance(p)} for p in top]}


def spremi_kandidate(con, now, a, cijela, kand):
    """The wide choice stays for makrosit/likvhl.py, but only out of a whole list; otherwise the one of before stays, with its time."""
    if cijela and len(a) == kand[2]:
        con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (KAND_KV, json.dumps({"ts": int(now), "kand": list(kand), "a": a})))
        con.commit()


def kandidati(con, now, kand):
    """The wide choice kept from this module's own reading of the list; None when there is none, it is a day old, it was made by other
    numbers or accounts are missing: then the list has to be loaded."""
    r = con.execute("SELECT v FROM kv WHERE k=?", (KAND_KV,)).fetchone()
    try:
        d = json.loads(r[0]) if r else {}
        dobro = 0 <= now - d["ts"] < LB_EVERY and d["kand"] == list(kand) and len(d["a"]) == kand[2]
    except (ValueError, TypeError, KeyError):
        return None
    return d["a"] if dobro else None


def addresses(con, now, stream_fn=None):
    """The chosen accounts: the stored list while younger than LB_EVERY, else a fresh read of the leaderboard."""
    r = con.execute("SELECT v FROM kv WHERE k='hl_kitovi_adrese'").fetchone()
    try:
        old = json.loads(r[0]) if r else None
    except (ValueError, TypeError):
        old = None
    if old and now - int(old.get("ts") or 0) < LB_EVERY and old.get("a"):
        return old["a"], False
    from makrosit import likvhl      # it reads this module's list, so only here
    try:
        s = (stream_fn or _lb_stream)()
        try:
            (got, siri), cijela = leaderboard_izbori(s, ((TOP_VALUE, TOP_VOLUME, N_MAX), likvhl.KAND))
        finally:
            close = getattr(s, "close", None)
            if close:
                close()
    except Exception:  # noqa: BLE001 - the old list (if any) keeps the job going
        if old and old.get("a"):
            return old["a"], False
        raise
    if not got:
        raise ValueError("prazna ljestvica")
    con.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", ("hl_kitovi_adrese", json.dumps({"ts": int(now), "a": got})))
    con.commit()
    try:
        spremi_kandidate(con, now, siri, cijela, likvhl.KAND)
    except Exception as e:  # noqa: BLE001 - the other reader then loads the list itself, the whale table does not wait for it
        print(f"kitovi: širi izbor nije spremljen: {type(e).__name__}", flush=True)
    return got, True


def src_hl_kitovi(now, con, sleep=time.sleep, stream_fn=None):
    addrs, fresh = addresses(con, now, stream_fn)
    pos, ok, errs, racuni, proj = [], 0, 0, {}, []
    for i, a in enumerate(addrs):
        if i:
            sleep(PACE_S)
        try:
            st = C._json(C.HL, body={"type": "clearinghouseState", "user": a})
            pos += positions(st, a)
            if isinstance(st, dict) and isinstance(st.get("assetPositions"), list):
                racuni[a] = velike(st)      # any other answer says nothing: not "no positions" (it would read as "closed")
                proj += projekti(st)
            ok += 1
        except Exception:  # noqa: BLE001 - one account failing does not stop the pass
            errs += 1
            if errs >= 10 and ok == 0:
                raise ValueError("Hyperliquid ne odgovara") from None
    if not ok:
        raise ValueError("nijedan račun nije pročitan")
    try:
        spremi_velike(con, now, racuni)
    except Exception as e:  # noqa: BLE001 - the notifications wait, the whale table does not
        print(f"kitovi: velike pozicije nisu spremljene: {type(e).__name__}", flush=True)
    try:
        spremi_projekte(con, now, proj, len(racuni))
    except Exception as e:  # noqa: BLE001 - the project pages wait, the whale table does not
        print(f"kitovi: projekti nisu spremljeni: {type(e).__name__}", flush=True)
    out = aggregate(pos, ok)
    out["calls"] = ok + errs + (1 if fresh else 0)
    return out
