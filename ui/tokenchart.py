"""Mcap graf jednog tokena s točkama poziva influencera i kupnji praćenih novčanika (stranica /token/<adresa>).

10.11. (Jure: "Ostalo mi se sviđa", prijedlog 4.3, maketa token.html): na vrhu stranice tokena graf mcap-a, a pozivi
influencera su točke na liniji (dodir pokaže tko); raspon 1 h | 6 h | 24 h | 7 d se bira bez novog učitavanja.
9.12. (revizija 7.12., prijedlog 6, drugi val): crta ga ui/graf.py, isti kod kao graf javne stranice tokena (osi,
kartice raspona kao radio gumbi, tablica brojeva ispod, dodir pokaže vrijednost). Oznake: prvi poziv svakog računa i
BROJ praćenih novčanika koji su kupili u satu (wallets/potoken tablice, samo čitanje; nikad adresa). Aplikacija je
pisana na hrvatskom i prevodi se na izlazu (ui/i18n); graf dolazi na oba jezika (translate=no), jezik stranice bira
jedan, bez poziva za prijevod.

Podaci (sve čitanje po ključu tokena, bez prolaza kroz cijelu tablicu):
  hype.db  hype_snapshots (svakih ~20 min, mcap ili cijena), token_pulse (svake 2 min dok je token zanimljiv) i
           chain_trades (kupnje praćenih novčanika)
  kol.db   calls (indeks calls_token): prvi poziv svakog računa, s mcap-om kod poziva
Nema mreže: graf se crta na poslužitelju, pa radi i na spremljenoj stranici.
"""
import time

RANGES = (("1h", "1 h", 3600), ("6h", "6 h", 6 * 3600), ("24h", "24 h", 86400), ("7d", "7 d", 7 * 86400))
DEFAULT = "24h"
PULSE_NEAR_S = 600        # a 20-min snapshot this close to a pulse reading is left out (the pulse is fresher)
T = {"hr": {"mc": "Tržišna vrijednost", "tg": "{c} (Telegram)"},
     "en": {"mc": "Market cap", "tg": "{c} (Telegram)"}}


def series(mint, snaps=None, pulse=None):
    """[(ts, mcap)] sorted, from hype_snapshots and token_pulse merged (one value per ts). snaps / pulse: test seams,
    lists of dicts with ts, mcap, price. A snapshot without mcap is scaled from its price by the newest known
    mcap/price ratio (same token, same supply)."""
    if snaps is None or pulse is None:
        from ui import data
        snaps = data.hype_snapshots(mint) if snaps is None else snaps
        pulse = data.token_pulse(mint, hours=7 * 24, limit=2000) if pulse is None else pulse
    # the pulse (every 2 min, live DexScreener mcap) wins where it exists: a snapshot within PULSE_NEAR_S of a pulse
    # reading is dropped, or two sources that disagree by a few % draw a saw-tooth instead of the price
    import bisect
    pts_ = sorted(int(r["ts"]) for r in pulse or () if r.get("ts") and r.get("mcap"))

    def near(t):
        i = bisect.bisect_left(pts_, t)
        return any(0 <= j < len(pts_) and abs(pts_[j] - t) <= PULSE_NEAR_S for j in (i - 1, i))
    rows = [r for r in snaps or () if not (r.get("ts") and near(int(r["ts"])))] + list(pulse or ())
    ratio = next((r["mcap"] / r["price"] for r in sorted(rows, key=lambda r: -(r.get("ts") or 0))
                  if r.get("mcap") and r.get("price")), None)
    out = {}
    for r in rows:
        t, m = r.get("ts"), r.get("mcap")
        if not m and r.get("price") and ratio:
            m = r["price"] * ratio
        if t and m and m > 0:
            out[int(t)] = float(m)
    return sorted(out.items())


def calls(mint, con=None):
    """[(ts, handle, mcap0)] the first post of each account with this token (no wallet trades, no bots, 26.12.: no
    Telegram channels), oldest first."""
    from ui import data
    try:
        from kol import store
        path = store.DB
    except Exception:  # noqa: BLE001
        return []
    rows = data.q(path, """SELECT c.handle, MIN(c.ts) AS ts, c.mcap0 FROM calls c LEFT JOIN kols k ON k.handle = c.handle
        WHERE c.token = ? AND c.kind NOT IN ('buy', 'sell') AND c.handle NOT LIKE 'w:%'
        AND c.handle NOT LIKE 'tg:%' AND COALESCE(k.bot, 0) = 0
        GROUP BY c.handle ORDER BY ts""", (mint,))
    return [(int(r["ts"]), r["handle"], r.get("mcap0")) for r in rows if r.get("ts")]


def _who(handle):
    """A call marker's label: "@handle" for X, "kanal (Telegram)" for a Telegram channel."""
    hnd = str(handle or "")
    return T["hr"]["tg"].format(c=hnd[3:]) if hnd.startswith("tg:") else "@" + hnd


def chart_html(mint, sym="", now=None, pts=None, marks=None, buys=None):
    """The chart block: one ui/graf chart with the tabs 1 h, 6 h, 24 h and 7 d (24 h first when it has data), in
    Croatian and in English (the page language shows one), plus graf's assets. "" when there are fewer than two
    points in 7 days. pts / marks / buys: test seams (series(), calls(), the hourly wallet buy counts)."""
    from ui import graf
    now = now or time.time()
    pts = series(mint) if pts is None else pts
    t0 = now - RANGES[-1][2]
    pts = [(int(t), float(v)) for t, v in pts or () if t and v and t0 <= t <= now]
    if len(pts) < 2:
        return ""
    marks = calls(mint) if marks is None else marks
    if buys is None:
        try:
            from ui import tokenstranica
            buys = tokenstranica.oznake_kupnji(mint, now=now, dana=7, korak=3600)
        except Exception:  # noqa: BLE001 - the chart is then drawn without them
            buys = []
    mk = sorted([(int(ts_), "call", 1, _who(hnd)) for ts_, hnd, _m0 in marks or () if ts_ and t0 <= ts_ <= now]
                + [tuple(x) for x in buys or () if x and t0 <= x[0] <= now], key=lambda x: x[0])
    tabs = [{"key": k, "label": lab, "days": span / 86400} for k, lab, span in RANGES]
    out = {}
    for lang in ("hr", "en"):
        ser = [{"kind": "line", "name": T[lang]["mc"], "fmt": "usd", "area": True, "data": pts}]
        if mk:
            ser.append({"kind": "markers", "data": mk})
        out[lang] = graf.html(f"tc-{lang}", ser, {"tabs": tabs, "default": DEFAULT, "now": now}, lang)
    if not out["hr"]:
        return ""
    return (f'<div class="tc" id="tc"><div class="tc-hr" lang=hr translate=no>{out["hr"]}</div>'
            f'<div class="tc-en" lang=en translate=no>{out["en"]}</div></div>' + graf.assets())


NEMA = '<p class="ms-hint tc-nema">Graf još nemamo za ovaj token.</p>'


def dnevni_html(mint, sym="", hist=None, now=None, band=None, marks=None, buys=None):
    """The chart from the stored daily closes, for a token whose 7-day series is empty (25.12., design check, item 6:
    the 20-minute readings exist only for tokens the scanner follows, so WIF, BOME and most midcaps had no chart in the
    app while their public page drew one). The same chart as there (ui/bogatije.chart: price, volume, tabs 7 to 180
    days, its source line) from the same closes; hist: the page data's "hist" ({"px", "vol"}), already read by the
    page. band(lang): the range band(s). "" without closes, or when they end days ago (the public page's rule too)."""
    from ui import bogatije as B, graf
    now = now or time.time()
    px = [tuple(x) for x in (hist or {}).get("px") or [] if x and x[1]]
    if len(px) < 2 or now - px[-1][0] > B.STALE_DAYS * 86400:
        return ""
    vol = [tuple(x) for x in (hist or {}).get("vol") or []]
    t0 = px[0][0]
    if marks is None:
        marks = calls(mint)
    if buys is None:
        try:
            from ui import tokenstranica
            buys = tokenstranica.oznake_kupnji(mint, now=now)
        except Exception:  # noqa: BLE001 - the chart is then drawn without them
            buys = []
    mk = sorted([(int(ts_), "call", 1, _who(hnd)) for ts_, hnd, _m0 in marks or () if ts_ and t0 <= ts_ <= now]
                + [tuple(x) for x in buys or () if x and t0 <= x[0] <= now], key=lambda x: x[0])
    out = {}
    for lang in ("hr", "en"):
        try:
            pojas = band(lang) if band else None
        except Exception:  # noqa: BLE001 - the range is an extra
            pojas = None
        # daily volume comes only with the stored GeckoTerminal candles (as on the public page): the line then says so
        out[lang] = B.chart(f"td-{lang}", sym, {"px": px, "vol": vol, "marks": mk, "band": pojas, "gt": bool(vol), "app": True}, lang)
    if not out["hr"]:
        return ""
    return (f'<div class="tc" id="tc"><div class="tc-hr" lang=hr translate=no>{out["hr"]}</div>'
            f'<div class="tc-en" lang=en translate=no>{out["en"]}</div></div>' + graf.assets())


# the page language picks one of the two charts (html lang=en once ui/i18n has translated the page)
CSS = ("<style>.tc{margin:12px 0 0}.tc .gf{margin:0}.tc-en{display:none}html[lang=en] .tc .tc-en{display:block}"
       "html[lang=en] .tc .tc-hr{display:none}</style>")
