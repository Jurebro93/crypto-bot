"""The facts behind the post drafts. One function per kind (IZVORI); each only READS what another part of the bot already stored:
no network, no AI, nothing written. It answers a list, possibly empty, of

    {"vrsta", "kljuc" (the same key = the same fact), "mint" (the token it names, or None), "slug" (its public page, or None),
     "d" (the numbers the sentence is made of), "istek" (until when the draft may be shown), "jak" (order inside a kind)}

The page asks the same function again on every view (provjeri), so a draft is never shown with a number that no longer holds.
A database that is there but cannot be read RAISES sqlite3.Error: "cannot check" is never "still true".

A token is named only when all of this holds (smije_imena): the health rule works and says nothing against it
(upozorenja/izvori.smiju_van), no paid promoter (kol/shillers.py) mentioned it in the last 90 days, and it is not one of ours.
When one of these cannot be asked, no token is named. A token that looks staged is only ever counted, never named.
"""
import datetime as dt
import json
import os
import sqlite3
import statistics
import time

from upozorenja import izvori as I

H, D = 3600, 86400
VOL_DAN = 10_000          # a day with less than this ends a "steady" stretch (never printed: the text says the real minimum)
VOL_NIZ = 90              # days a stretch needs to be a story
SVJEZE_D = 3              # candles and scores older than this many days are not used
HOLD_D, HOLD_DANA = 30, 20    # the holder history needs this long a span and this many days with a reading
HOLD_RAST = 0.03          # and this much growth in the last 30 days
NOV_MIN = 3               # wallets that bought within a day
NAM_MIN, NAM_NASLO = 50, 3    # tokens checked, and found staged, before the week's count says anything
RASP_NIZ = 5              # days of fear or greed in a row
PROMO_D = 90
STRPLJENJE_S = 3          # how long one page view waits for databases that cannot be read, all kinds together
SVEZANO = 12 * H          # two readings of one Bitcoin move start at most this far apart


def _kand(vrsta, kljuc, d, istek, jak=0.0, mint=None, slug=None):
    return {"vrsta": vrsta, "kljuc": kljuc, "d": d, "istek": int(istek), "jak": jak, "mint": mint, "slug": slug}


def _q(path, sql, args=()):
    """Rows, [] without the file or the table; a locked or damaged database raises. Waits a little longer than a page would."""
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return []
        raise
    finally:
        con.close()


def _po_tokenu(path, sql, mints):
    """{token: rows} with one indexed read per token (sql takes the token as its only parameter); the same rules as _q."""
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    try:
        for m in mints:
            yield m, con.execute(sql, (m,)).fetchall()
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
    finally:
        con.close()


def _dan(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).date()


# ---------- which token may be named ------------------------------------------------------------------------------------

def _nasi():
    """The tokens of our own projects."""
    from ourtoken import store as nas
    from pumptokeni import store as pump
    out = set()
    for r in _q(nas.DB, "SELECT mint, test_mint FROM projects"):
        out |= set(r)
    return (out | {m for (m,) in _q(pump.db_path(), "SELECT DISTINCT mint FROM pokusaji")}) - {None, ""}


def _placeni(now):
    """The tokens a paid promoter mentioned lately, None when the calls cannot be asked (no database)."""
    from kol import shillers, store
    if not store.DB or not os.path.exists(store.DB) or not os.path.getsize(store.DB):
        return None
    h = sorted(shillers.handles())
    if not h:
        return None
    return {m for (m,) in _q(store.DB, f"SELECT DISTINCT token FROM calls WHERE ts >= ? AND LOWER(LTRIM(handle, '@')) IN ({','.join('?' * len(h))})",
                             (int(now - PROMO_D * D), *h))}


def smije_imena(mints, now):
    """The tokens among these a draft may name."""
    mints = {m for m in mints if I.MINT.fullmatch(m or "")}
    if not mints:
        return set()
    placeni = _placeni(now)
    if placeni is None:
        return set()
    return I.smiju_van(mints) - placeni - _nasi()


def _ime(s):
    from ui.coins import BAD
    s = I.simbol(s)
    return s if s and not BAD.search(s) else None


def _slugovi(mints):
    from ui import public
    return public.coin_slugs(list(mints))


def _ocijenjeni(now):
    """({mint: symbol} of the tokens that may be named, every token of today's list): the list = a quality score of the last days
    and healthy now. A sample is always counted on the whole list, and the text says that dropouts are not in it."""
    from kvaliteta import ocjena
    from veliki import midcap
    od = (_dan(now) - dt.timedelta(days=SVJEZE_D)).isoformat()
    ms = [m for (m,) in _q(ocjena.db_path(), "SELECT mint FROM sada WHERE ocjena IS NOT NULL AND dan >= ?", (od,))]
    smiju = smije_imena(ms, now)
    if not smiju:
        return {}, []
    return ({m: s for m, s in ((m, _ime(s)) for m, s in _q(midcap.db_path(), "SELECT mint, symbol FROM tokens")) if s and m in smiju},
            sorted(I.smiju_van(ms)))


# ---------- long steady trading -------------------------------------------------------------------------------------------

def _nizovi(mints, now):
    """{mint: {day number: (close, volume)}} of the finished days, the longer of the two stored candle series that are fresh."""
    from dugo import store as dugo
    from veliki import midcap
    out, danas, od = {}, int(now) // D, int(now - 400 * D)
    for path, sql, fsql in (
            (midcap.db_path(), f"SELECT ts, c, v FROM c1d WHERE token=? AND ts >= {od}", "SELECT mint, ts FROM fill_ts WHERE tbl='c1d'"),
            (dugo.DB, f"SELECT day, c, v FROM candles WHERE mint=? AND day >= {od}", "SELECT mint, candles_ts FROM tokens")):
        citano = dict(_q(path, fsql))
        for m, rows in _po_tokenu(path, sql, mints):
            kraj = min(int(citano.get(m) or 0) // D, danas)          # the day of the read was not over yet
            s = {int(t) // D: (float(c), float(v or 0)) for t, c, v in rows if int(t) // D < kraj and c and c > 0}
            if s and danas - max(s) <= SVJEZE_D and len(s) > len(out.get(m, ())):
                out[m] = s
    return out


def _najslabiji(s, kraj):
    """The weakest day of the last 1, 2, 3 ... days up to kraj, as far back as no day is missing."""
    out = []
    while kraj - len(out) in s:
        v = s[kraj - len(out)][1]
        out.append(min(v, out[-1]) if out else v)
    return out


def volumen(now):
    """No weak trading day for a long time. n: the days in a row; min: the weakest of them, m / k: how many tokens of today's list
    have candles for all those days, and how many of them had no weaker day either."""
    imena, popis = _ocijenjeni(now)
    svi, out = _nizovi(popis, now), []
    slabi = {}                       # last day -> the _najslabiji of every token: once per day, not once per pair of tokens
    for m, sim in imena.items():
        s = svi.get(m)
        if not s:
            continue
        kraj = max(s)
        if kraj not in slabi:
            slabi[kraj] = {x: _najslabiji(y, kraj) for x, y in svi.items()}
        n = sum(1 for x in slabi[kraj][m] if x >= VOL_DAN)       # it only falls, so these are the first n
        if n < VOL_NIZ:
            continue
        najmanji = slabi[kraj][m][n - 1]
        usp = [x[n - 1] for x in slabi[kraj].values() if len(x) >= n]
        k = sum(1 for x in usp if x >= najmanji)
        if len(usp) < 5:
            continue
        out.append(_kand("volumen", f"vol:{m}", {"sim": sim, "n": n, "min": najmanji, "m": len(usp), "k": k,
                                                 "px": s[kraj][0] / s[kraj - n + 1][0] - 1, "do": kraj * D},
                         now + 3 * D, n + najmanji / 1e7, m))
    return out


# ---------- a record number of holders --------------------------------------------------------------------------------------

def holderi(now):
    """More holders than on any earlier day we read. A day is the middle reading of that day, "now" the middle one of the last
    three days with a reading, so one odd answer makes no record."""
    from ui import coins
    (imena, popis), po, cij = _ocijenjeni(now), {}, {}
    for m, rows in _po_tokenu(coins.DB, f"SELECT ts, holders, price FROM coin_hist WHERE mint=? AND holders > 0 AND ts <= {int(now)} ORDER BY ts", popis):
        for ts, n, px in rows:
            po.setdefault(m, {}).setdefault(int(ts) // D, []).append(n)
            if px and px > 0:
                cij.setdefault(m, {})[int(ts) // D] = px
    svi = []
    for m, dani in po.items():
        red = sorted((d, statistics.median(x)) for d, x in dani.items())
        if int(now) // D - red[-1][0] > SVJEZE_D or red[-1][0] - red[0][0] < HOLD_D or len(red) < HOLD_DANA:
            continue
        sada = int(statistics.median(x for _d, x in red[-3:]))
        prije = min(red[:-3], key=lambda x: abs(red[-1][0] - HOLD_D - x[0]))
        svi.append((m, sada, sada > max(x for _d, x in red[:-3]), red, prije))
    rek = [x for x in svi if x[2]]
    out = []
    for m, sada, _r, red, (dan0, n0) in rek:
        c = cij.get(m) or {}
        if m not in imena or len(svi) < 5 or abs(red[-1][0] - HOLD_D - dan0) > 3 or sada / n0 - 1 < HOLD_RAST or not c.get(dan0) or not c.get(red[-1][0]):
            continue
        out.append(_kand("holderi", f"hold:{m}", {"sim": imena[m], "n": sada, "n0": int(n0), "dana": red[-1][0] - dan0, "od": red[0][0] * D,
                                                  "m": len(svi), "k": len(rek), "px": c[red[-1][0]] / c[dan0] - 1},
                         now + 3 * D, sada / n0 - 1, m))
    return out


# ---------- after graduation --------------------------------------------------------------------------------------------------

def bondanje(now):
    """The newest weekly measurement of report/pregled.py: every token seen from its first hour, the dead ones included."""
    from report import pregled as P
    for day in P.listing()[:2]:
        d = P.load(os.path.join(P.folder(), day + ".json"))
        g, p = ((d or {}).get("blocks") or {}).get("grad") or {}, ((d or {}).get("blocks") or {}).get("prev") or {}
        # 28.12.: no draft of the week in which the tracker's random sample began or ended: one post cannot explain a mixed number
        if not d or not g.get("ok") or g.get("p24") is None or not g.get("n24") or g.get("part") or not 0 <= now - d["end"] <= 10 * D:
            continue
        x = {"od": d["start"], "do": d["end"] - D, "n": g["n24"], "p": g["p24"], **({"uz": 1} if g.get("all") else {})}
        if p.get("ok") and p.get("p7") is not None and p.get("n7") and not p.get("part"):
            x.update(n7=p["n7"], p7=p["p7"])
        return [_kand("bondanje", f"bond:{day}", x, d["end"] + 10 * D)]
    return []


# ---------- wallets of our list -----------------------------------------------------------------------------------------------

def novcanici(now):
    """Several wallets of the copied list bought the same token for the first time within a day. Wallets we know to belong to one
    person count once. Only with the measured end of the list's earlier buys, those whose price vanished counted as a loss: without it
    the number would read like a tip."""
    from osobe import store as osobe
    from upozorenja import novcanici as N
    from upozorenja import store
    u = _q(store.db_path(), "SELECT v FROM upoz_kv WHERE k=?", (N.UCINAK_K,))
    u = json.loads(u[0][0]) if u else {}
    if (u.get("td_svi") or 0) < N.MIN_TOKEN_DANA or now - (u.get("ts") or 0) > 2 * D:
        return []
    osoba = dict(_q(osobe.db_path(), "SELECT wallet, pid FROM os_member"))
    nadeno = []
    for t in N.nedavne(now, strogo=True)["tokeni"]:
        kup = [k for k in t["kupnje"] if k[1] >= now - D]
        n = len({osoba.get(w, w) for w, _ts in kup})
        if n >= NOV_MIN and _ime(t["simbol"]):
            nadeno.append((t["token"], _ime(t["simbol"]), n, max(ts for _w, ts in kup)))
    smiju = smije_imena([x[0] for x in nadeno], now)
    return [_kand("novcanici", f"nov:{m}", {"sim": s, "n": n, "od": u.get("od_ts") or N.OD_TS, "m": u["td_svi"], "k": u["td_svi_plus"]},
                  ts + D, n, m) for m, s, n, ts in nadeno if m in smiju]


# ---------- staged tokens (counted, never named) -------------------------------------------------------------------------------

def namjesteni(now):
    """What the health rule found in the last seven days: how many tokens it checked, how many look staged, the most common sign."""
    from kvaliteta import zdravlje as Z
    from veliki import midcap
    p = midcap.db_path()
    if not _q(p, "SELECT 1 FROM zdravlje_kv WHERE k='prvi'"):
        return []
    rows = _q(p, "SELECT ishod, kod FROM zdravlje WHERE jup_ts >= ? AND ishod IN (?, ?)", (int(now - 7 * D), Z.ZDRAV, Z.NEZDRAV))
    lose = [k for i, k in rows if i == Z.NEZDRAV]
    if len(rows) < NAM_MIN or len(lose) < NAM_NASLO:
        return []
    kod = max(sorted({k for k in lose if k in Z.RAZLOG}), key=lose.count, default=None)
    if not kod:
        return []
    pon = _dan(now) - dt.timedelta(days=_dan(now).weekday())
    return [_kand("namjesteni", f"nam:{pon.isoformat()}", {"n": len(rows), "k": len(lose), "kod": kod, "kk": lose.count(kod)}, now + 3 * D)]


# ---------- Bitcoin ----------------------------------------------------------------------------------------------------------

def bitcoin(now):
    """A sudden move and what the bets with borrowed money did during it (makrosit/btcminuta), with what followed earlier moves."""
    from makrosit import btcminuta as B
    rows = I._snap("btcminuta", 1, "objave")
    if not rows or now - rows[0][0] > 3 * H:
        return []
    d = rows[0][1]
    mv, zn, kind = d.get("mv"), B.sign_of(d), B.scale(d)[1]          # the kind as the card reads it: a report of the code before 28.12. meant something else by the same names
    if not mv or abs(mv["pct"]) < I.BTC_PCT or (kind, zn) not in I.UZROK:
        return []
    p = B.past(d)
    if not p or p["n"] < B.HIST_MIN:
        return []
    return [_kand("bitcoin", f"btc:{zn}", {"pct": mv["pct"], "h": max(1, round((mv["t1"] - mv["t0"]) / H) + 1), "p0": mv["p0"], "p1": mv["p1"],
                                           "t0": mv["t0"], "kraj": min(mv["t1"] + H, d["ts"]), "kind": kind, "jedna": (d.get("scope") or "one") == "one", "od": p["from"], "n": p["n"], "k": p["up24"],
                                           "vraceno": mv.get("kept") is not None and mv["kept"] < 0.5},
                  mv["t1"] + D, abs(mv["pct"]))]


# ---------- the market's mood --------------------------------------------------------------------------------------------------

def _strana(v):
    """The limits of the index itself: it calls 46 "Fear" and 55 "Greed"."""
    return "strah" if v <= 46 else "pohlepa" if v >= 55 else None


def raspolozenje(now):
    """Days of fear or greed in a row (alternative.me, stored daily since 2018) against every earlier stretch of the same side."""
    from makrosit import izvori
    from market import store
    if not izvori.smije(("altme", *izvori.cijene()), "objave"):      # the index and Bitcoin's price beside it
        return []
    v = {int(t) // D: x for t, x in _q(store.DB, "SELECT day, value FROM fng WHERE day <= ?", (int(now),)) if x is not None}
    if not v or int(now) // D - max(v) > 1:
        return []
    kraj, nizovi, dan0 = max(v), [], None
    for d in sorted(v):
        s = _strana(v[d])
        if nizovi and nizovi[-1][0] == s and nizovi[-1][2] == d - 1:
            nizovi[-1][2] = d
        else:
            nizovi.append([s, d, d])
    s, dan0, _k = nizovi.pop()
    n = kraj - dan0 + 1
    raniji = [b - a + 1 for x, a, b in nizovi if x == s]
    btc = {int(t) // D: x for t, x in _q(store.DB, "SELECT day, usd FROM btc WHERE day >= ?", ((dan0 - 1) * D,)) if x}
    if s is None or n < RASP_NIZ or len(raniji) < 20 or not btc.get(dan0) or max(btc) < kraj - 1:
        return []
    return [_kand("raspolozenje", f"rasp:{dan0}", {"v": v[kraj], "s": s, "n": n, "m": len(raniji), "k": sum(1 for x in raniji if x >= n),
                                                   "od": _dan(min(v) * D).year, "px": btc[max(btc)] / btc[dan0] - 1},
                  now + 2 * D, n)]


# kind -> its reader. The first ones go stale soonest, so they come first when several wait equally long
IZVORI = {"bitcoin": bitcoin, "novcanici": novcanici, "bondanje": bondanje, "namjesteni": namjesteni, "volumen": volumen,
          "holderi": holderi, "raspolozenje": raspolozenje}
SAMI = ("bondanje", "bitcoin", "raspolozenje")       # one source of their own each. The others all need midcap.db, so a page asks them
#                                                      last: when that one is locked, the wait costs none of these


def provjeri(red, now=None, kes=None):
    """The same fact with today's numbers, None when it no longer holds. kes: a dict kept for one page view, so each kind is read
    once, also one that failed. Raises when a database cannot be read; once a view has waited STRPLJENJE_S for such answers, the
    kinds not read yet are not tried any more."""
    now = time.time() if now is None else now
    kes = {} if kes is None else kes
    v = red["vrsta"]
    if v not in IZVORI:
        return None
    if v not in kes:
        if kes.get("cekano", 0) >= STRPLJENJE_S:
            raise sqlite3.OperationalError("not tried: other databases took too long")
        t0 = time.monotonic()
        try:
            kes[v] = {k["kljuc"]: k for k in IZVORI[v](now)}
        except Exception as e:  # noqa: BLE001 - remembered and raised below
            kes[v] = e
            kes["cekano"] = kes.get("cekano", 0) + time.monotonic() - t0
    if isinstance(kes[v], Exception):
        raise kes[v]
    k = kes[v].get(red["kljuc"])
    if k and v == "bitcoin" and abs(k["d"]["t0"] - (red["d"].get("t0") or 0)) > SVEZANO:
        return None                      # another move in the same direction
    if k and k["mint"]:
        k = dict(k, slug=_slugovi([k["mint"]]).get(k["mint"]))
    return k
