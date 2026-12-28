"""Input of the range calculation: 4-hour candles built from what the midcap collector already stores.
midcap.db is opened read-only; nothing here asks any API, so the calculation costs no call and no credit.

Two stores hold hourly or finer prices of the tracked tokens (veliki/midcap.py):
    c1h    GeckoTerminal hourly candles of the token's deepest pool; first fill about 41 days, topped up every
           c1h_every_h (36 h; a new token's every 5 h on its first day) inside the collector's shared day budget, kept
           55 days (veliki/store.prune)
    snap   the token's DexScreener price every 150 s for every member, kept 14 days
A 4-hour candle is built from both: the hourly candles give the true highs and lows, the snapshots give the hours
the candles do not have yet (the newest ones, always) and the price that is known to be THIS token's.

The pool-side trap (audit referee, 7.12.2026.): GeckoTerminal's candle request names only the pool and answers
with the price of the pool's first token. Where our token is the second one (pool "ZEC / ZCAT"), the stored hourly
candles are the OTHER token's price (736.9 $ against a real 0.0162 $). DexScreener's snapshot price is always the
token's own (veliki/universe.group files a pair under its base token and the price is that token's). So:
    strana()  compares the hourly closes with the snapshot price of the same hours; a median outside
              omjer_min .. omjer_max rejects ALL hourly candles of the token, a single hour outside rejects that
              hour; fewer than omjer_min_n shared hours = not checked, and unchecked candles are not used
    bez_skoka()  the hours no snapshot can check (history older than the snapshots; hours the collector was down)
              are trusted only as far as the price runs on without a jump of more than skok_max times between
              one hourly candle and the next: a change of side is a jump of orders of magnitude, a market is not.
              A single candle like that (a bad print) is skipped
    slozi()   never lets an unchecked or rejected hourly candle into a 4-hour candle
The real fix belongs in the fetchers (veliki/store.gt_ohlcv and the others that name only the pool); this guard
keeps the range honest until then and after.

Config keys (raspon/config.json; internal):
    omjer_min/max  bounds for hourly close / snapshot price of the same hour (0.5 - 2.0)
    omjer_sati     the newest shared hours the median is taken over (48)
    omjer_min_n    shared hours needed for a verdict (3)
    skok_max       the largest believable ratio between one hourly candle's close and the next one's open, and
                   between a candle's own high and low (20)
    skok_niz       that many unbelievable candles in a row are skipped as bad prints; more ends the reading (3)
"""
import sqlite3
import statistics

H1 = 3600
SATNE, SNIMKE, OBOJE = 1, 2, 3


def _q(con, sql, args=()):
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def satne(mcon, mint, od_ts):
    """[(ts, o, h, l, c)] hourly candles of the mint from od_ts on, oldest first; rows without a sane price dropped."""
    out = []
    for ts, o, h, lo, c in _q(mcon, "SELECT ts, o, h, l, c FROM c1h WHERE token=? AND ts>=? ORDER BY ts",
                              (mint, int(od_ts))):
        try:
            o, h, lo, c = float(o), float(h), float(lo), float(c)
        except (TypeError, ValueError):
            continue
        if min(o, h, lo, c) <= 0 or h < lo:
            continue
        out.append((int(ts), o, max(h, o, c), min(lo, o, c), c))
    return out


def zadnja_satna(mcon, mint):
    """The newest hourly candle's ts (it may still have been forming when it was fetched), None without one."""
    r = _q(mcon, "SELECT MAX(ts) FROM c1h WHERE token=?", (mint,))
    return int(r[0][0]) if r and r[0][0] is not None else None


def snimke(mcon, mid, od_ts):
    """[(ts, px)] the collector's price snapshots of the token id from od_ts on, oldest first."""
    return [(int(ts), float(px)) for ts, px in _q(mcon, "SELECT ts, px FROM snap WHERE id=? AND ts>=? AND px>0 "
                                                        "ORDER BY ts", (mid, int(od_ts)))]


def cijena_sada(mcon, mid):
    """(ts, px) of the newest snapshot, (None, None) without one."""
    r = _q(mcon, "SELECT ts, px FROM snap WHERE id=? AND px>0 ORDER BY ts DESC LIMIT 1", (mid,))
    return (int(r[0][0]), float(r[0][1])) if r else (None, None)


def strana(c1h, snap, p):
    """Are the hourly candles this token's price? {"ok": True | False | None, "omjer": median or None, "n": shared
    hours, "lose": {hours whose own ratio is out of bounds}}. None = too few shared hours to say."""
    zadnja = {}
    for ts, px in snap:
        zadnja[ts // H1 * H1] = px          # snap is sorted: the hour's last snapshot stays
    omjeri = [(ts, c / zadnja[ts]) for ts, _o, _h, _l, c in c1h if ts in zadnja and zadnja[ts] > 0]
    lose = {ts for ts, x in omjeri if not p["omjer_min"] < x < p["omjer_max"]}
    novi = [x for _ts, x in omjeri[-int(p["omjer_sati"]):]]
    if len(novi) < int(p["omjer_min_n"]):
        return {"ok": None, "omjer": None, "n": len(novi), "lose": lose}
    m = statistics.median(novi)
    return {"ok": bool(p["omjer_min"] < m < p["omjer_max"]), "omjer": m, "n": len(novi), "lose": lose}


def bez_skoka(c1h, p, poznata=None):
    """The hourly candles that hang together with a price known to be the token's own; the rest is left out.
    A candle is out when its own high is skok_max times its low, or when the price jumps by more than skok_max
    times between it and the last candle kept. One to skok_niz such candles in a row are a bad print and are
    skipped; more in a row is another price altogether (the other side of the pool) and nothing beyond is read.
    poznata=None (a token's first pass: strana() has checked the NEWEST hours): read backward from the newest.
    poznata=the close of the last stored 4-hour candle (later passes): read forward from it."""
    m, niz = float(p["skok_max"]), int(p["skok_niz"])
    natrag = poznata is None
    out, losih = [], 0
    for r in (reversed(c1h) if natrag else c1h):
        ovdje = r[4] if natrag else r[1]             # the side of this candle that faces the last one kept
        if r[2] / r[3] >= m or (poznata is not None and not 1 / m < ovdje / poznata < m):
            losih += 1
            if losih > niz:
                break
            continue
        out.append(r)
        poznata, losih = (r[1] if natrag else r[4]), 0
    return out[::-1] if natrag else out


def slozi(c1h, snap, od_ts, do_ts, p, zadnja_c1h=None, lose=()):
    """[(ts, o, h, l, c, izvor)] the 4-hour candles whose open ts lies in od_ts .. do_ts, oldest first, from the
    hourly candles (already checked by strana; the hours in `lose` are left out) and the snapshots.
    open = the earliest price of the 4 hours, close = the latest, high / low over both sources. The hourly candle
    at zadnja_c1h may have been fetched while it was forming, so its close counts as the price at its START: any
    later snapshot wins. A 4-hour step without any price gives no candle (the calculation fills it flat)."""
    h = int(p["svijeca_s"])
    kose = {}

    def kos(ts):
        b = ts // h * h
        if b < od_ts or b > do_ts:
            return None
        return kose.setdefault(b, {"dog": [], "hi": [], "lo": [], "izvor": 0})
    for ts, o, hi, lo, c in c1h:
        if ts in lose:
            continue
        k = kos(ts)
        if k is None:
            continue
        k["dog"].append((ts, 0, o))
        k["dog"].append((ts if ts == zadnja_c1h else ts + H1 - 1, 1, c))
        k["hi"].append(hi)
        k["lo"].append(lo)
        k["izvor"] |= SATNE
    for ts, px in snap:
        k = kos(ts)
        if k is None:
            continue
        k["dog"].append((ts, 2, px))
        k["hi"].append(px)
        k["lo"].append(px)
        k["izvor"] |= SNIMKE
    out = []
    for b in sorted(kose):
        k = kose[b]
        k["dog"].sort()
        o, c = k["dog"][0][2], k["dog"][-1][2]
        out.append((b, o, max(k["hi"] + [o, c]), min(k["lo"] + [o, c]), c, k["izvor"]))
    return out
