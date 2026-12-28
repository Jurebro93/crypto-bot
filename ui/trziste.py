"""The page "Tržište i tokeni" (/trziste, 20.11.) and its compact block on a token's page: the BTC colour, Fear & Greed
and the meme platforms' volume on one timeline with the jumps and drops of the midcap list, and the tables of
market/trziste.py (does a token follow the market, when do jumps and drops happen, would standing still in fear and
buying when BTC turns up have improved the existing trades). Read-only on market.db (and the daily candles of the one
token on its page). Server-side HTML + SVG, no external JS: the bands are HTML blocks with CSS patterns (not stretched
by the SVG's scaling), the lines are SVG with non-scaling strokes, every label is HTML so it stays readable on a phone.
14.12. (val 2, spoji-trziste): /trziste is the page "Tržište", this analysis its part for friends and above (blok, analiza).
25.12. (vlasnik: categories instead of one long page): the page has views (VIEWS, page); each builds only its own data.
"""
import datetime as dt
import sqlite3

from market import store, trziste as T
from ui import redak as R, zakljucci as Z
from ui.html import PRIHODI, esc, lead, otvori, table

D = 86400
RANGES = (30, 90, 180)
CSS = """<style>
.tz-seg{display:flex;gap:6px;margin:6px 0 10px}.tz-seg a{padding:4px 10px;border:1px solid var(--line2);border-radius:14px;
text-decoration:none;color:var(--fg);font-size:13px}.tz-seg a.on{background:var(--acc);border-color:var(--acc);color:#fff}
.tz-fig{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:8px 0}
.tz-leg{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px;color:var(--mut);margin:0 0 8px}
.tz-leg span{display:inline-flex;align-items:center;gap:5px}.tz-sw{display:inline-block;width:18px;height:12px;
border:1px solid var(--line2);border-radius:2px}
.tz-p{position:relative;width:100%;margin:2px 0}.tz-p svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.tz-bands{position:absolute;inset:0;display:flex}.tz-bands i{display:block;height:100%}
.tz-lab{position:absolute;font-size:11px;color:var(--mut);background:var(--card);padding:0 3px;border-radius:3px;
line-height:15px;white-space:nowrap;pointer-events:none}
.tz-lab.tl{top:2px;left:2px}.tz-lab.tr{top:2px;right:2px}.tz-lab.br{bottom:2px;right:2px}.tz-lab.bl{bottom:2px;left:2px}
.tz-g{background:rgba(22,163,74,.16)}
.tz-y{background:repeating-linear-gradient(135deg,rgba(217,119,6,.42) 0 2px,rgba(217,119,6,.12) 2px 7px)}
.tz-r{background:repeating-linear-gradient(0deg,rgba(220,38,38,.40) 0 1px,rgba(220,38,38,.12) 1px 5px)}
.tz-n{background:transparent}
.tz-f1{background:rgba(220,38,38,.10)}.tz-f2{background:rgba(217,119,6,.08)}.tz-f3{background:transparent}
.tz-f4{background:rgba(22,163,74,.07)}.tz-f5{background:rgba(22,163,74,.14)}
.tz-fb{position:absolute;left:0;right:0}.tz-fb em{position:absolute;right:4px;top:50%;transform:translateY(-50%);
font-size:10px;font-style:normal;color:var(--mut)}
.tz-x{display:flex;justify-content:space-between;font-size:11px;color:var(--mut);margin-top:3px}
.tz-src{font-size:12px;color:var(--mut);margin:6px 0 0}
.tz-flag{color:var(--warn-t,#b45309)}
</style>"""
BAND = {"zeleno": "tz-g", "zuto": "tz-y", "crveno": "tz-r", None: "tz-n"}
FNG_BANDS = ((0, 25, "tz-f1", "ekstremni strah"), (25, 46, "tz-f2", "strah"), (46, 54, "tz-f3", ""),
             (54, 75, "tz-f4", "pohlepa"), (75, 100, "tz-f5", "ekstremna pohlepa"))


def _f(x, dec=1, sign=False):
    return R.num(x, dec, sign)


def _pc(x, dec=1, sign=True):
    return R.pct(x, dec, sign=sign, frac=True)


def _day(d):
    return dt.datetime.fromtimestamp(d, dt.timezone.utc).strftime("%d.%m.")


def _rows(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


# ---------- the timeline -------------------------------------------------------------------------------------------------

def _runs(cols):
    """[(colour, length)] of consecutive equal colours."""
    out = []
    for c in cols:
        if out and out[-1][0] == c:
            out[-1][1] += 1
        else:
            out.append([c, 1])
    return out


def _bands(cols):
    n = len(cols) or 1
    return ('<div class=tz-bands aria-hidden=true>' + "".join(
        f'<i class="{BAND.get(c, "tz-n")}" style="width:{100 * k / n:.4f}%"></i>' for c, k in _runs(cols)) + "</div>")


def _line(vals, lo, hi, cls_stroke, dash=""):
    """A polyline over x = 0..n-1 (viewBox n x 100), None values break it."""
    n = len(vals)
    if n < 2 or hi <= lo:
        return ""
    segs, cur = [], []
    for i, v in enumerate(vals):
        if v is None:
            if len(cur) > 1:
                segs.append(cur)
            cur = []
            continue
        cur.append(f"{i + 0.5:.2f},{100 - 100 * (v - lo) / (hi - lo):.2f}")
    if len(cur) > 1:
        segs.append(cur)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    return "".join(f'<polyline points="{" ".join(s)}" fill=none stroke="{cls_stroke}" stroke-width=2 '
                   f'vector-effect=non-scaling-stroke stroke-linejoin=round{da} />' for s in segs)


def _svg(n, inner, label):
    return (f'<svg viewBox="0 0 {max(n, 1)} 100" preserveAspectRatio=none role=img aria-label="{esc(label)}">'
            f'{inner}</svg>')


def _series(con, days, since, step4h):
    """[(t, btc, colour)] of the window: 4-hour bars when step4h and they cover it, else the days."""
    if step4h:
        rows = _rows(con, "SELECT ts, btc, boja FROM trziste_4h WHERE ts >= ? ORDER BY ts", (since,))
        if rows and rows[0][0] <= since + D:
            return rows, 4 * 3600
    return [(d, r.get("btc"), r.get("boja")) for d, r in sorted(days.items()) if d >= since and r.get("btc")], D


def timeline(con, days, n_days, now, token=None, events=None, tok_closes=None, izvor=True):
    """izvor=False: the page prints the credit of Fear & Greed once, at its foot. The figure: legend, BTC with colour bands (and the token's line), F&G, platform volume, jumps / drops."""
    today = int(now) // D * D
    since = today - n_days * D
    ser, step = _series(con, days, since, n_days <= 30 and token is None)
    if len(ser) < 3:
        return '<div class=empty>Još nema dovoljno dana za vremensku crtu.</div>'
    ts = [t for t, _p, _c in ser]
    btc = [p for _t, p, _c in ser]
    cols = [c for _t, _p, c in ser]
    n = len(ser)
    lo, hi = min(p for p in btc if p), max(p for p in btc if p)
    pad = (hi - lo) * 0.08 or hi * 0.01
    inner = _line(btc, lo - pad, hi + pad, "var(--fg)")
    if tok_closes:
        tv = [tok_closes.get(t // D * D) for t in ts]
        have = [v for v in tv if v]
        if len(have) >= 2:
            tl, th = min(have), max(have)
            tp = (th - tl) * 0.08 or th * 0.01
            inner += _line(tv, tl - tp, th + tp, "var(--acc)", "5 3")
    tips = "".join(f'<rect x={i} y=0 width=1 height=100 fill=transparent><title>'
                   f'{esc(_tip(t, p, c, days.get(t // D * D), step))}</title></rect>' for i, (t, p, c) in enumerate(ser))
    p1 = (f'<div class=tz-p style="height:170px">{_bands(cols)}{_svg(n, inner + tips, "Cijena BTC-a s bojom stanja")}'
          f'<span class="tz-lab tl">BTC {R.num(btc[-1], 0)} $ · {esc(T.BOJA_HR.get(cols[-1], "–"))}</span>'
          f'<span class="tz-lab tr">{R.num(hi, 0)} $</span><span class="tz-lab br">{R.num(lo, 0)} $</span>'
          + ('<span class="tz-lab bl">isprekidano: cijena tokena (preračunata)</span>' if tok_closes else "") + "</div>")
    # Fear & Greed by day over the same window (one point a bar: the bar's day)
    fv = [(days.get(t // D * D) or {}).get("fng") for t in ts]
    fb = "".join(f'<div class="tz-fb {c}" style="top:{100 - b:.0f}%;height:{b - a:.0f}%"><em>{esc(lab)}</em></div>'
                 for a, b, c, lab in FNG_BANDS)
    cur_f = next((v for v in reversed(fv) if v is not None), None)
    p2 = (f'<div class=tz-p style="height:120px">{fb}{_svg(n, _line(fv, 0, 100, "var(--acc)"), "Fear and Greed 0 do 100")}'
          f'<span class="tz-lab tl">Strah i pohlepa {cur_f if cur_f is not None else "–"}'
          f'{" (" + esc(T.FNG_HR.get(T.fng_class(cur_f), "")) + ")" if cur_f is not None else ""}</span></div>')
    # platform volume, one bar a day (also on the 4-hour view: the day's bar spans its six bars)
    vol = [(days.get(t // D * D) or {}).get("vol") for t in ts]
    vmax = max((v for v in vol if v), default=0)
    bars = "".join(f'<rect x={i + 0.1:.2f} y={100 - 100 * v / vmax:.2f} width=0.8 height={100 * v / vmax:.2f} '
                   'fill="var(--bar)" fill-opacity=.55 />' for i, v in enumerate(vol) if v and vmax)
    vt = next((r.get("vol_trend") for _d, r in sorted(days.items(), reverse=True) if r.get("vol_trend")), None)
    p3 = (f'<div class=tz-p style="height:64px">{_svg(n, bars, "Volumen meme platformi po danu")}'
          f'<span class="tz-lab tl">Volumen meme platformi'
          f'{": 7 dana " + esc(T.VOL_HR.get(vt, "")) if vt else ""}</span>'
          f'<span class="tz-lab tr">do {R.usd(vmax) if vmax else "–"}</span></div>')
    # jumps up, drops down, per day (the token's own on its page)
    up, dn = [0] * n, [0] * n
    idx = {}
    for i, t in enumerate(ts):
        idx.setdefault(t // D * D, i)
    for d, (a, b) in (events or {}).items():
        if d in idx:
            up[idx[d]] += a
            dn[idx[d]] += b
    emax = max(up + dn + [1])
    w = 1.0 if step == D else 6.0
    ev = "".join(f'<rect x={i:.2f} y={50 - 48 * a / emax:.2f} width={min(w, n - i) * 0.8:.2f} height={48 * a / emax:.2f} '
                 'fill="var(--good)" />' for i, a in enumerate(up) if a)
    ev += "".join(f'<rect x={i:.2f} y=50 width={min(w, n - i) * 0.8:.2f} height={48 * b / emax:.2f} fill="var(--bad)" />'
                  for i, b in enumerate(dn) if b)
    ev += '<line x1=0 x2="100%" y1=50 y2=50 stroke="var(--line2)" vector-effect=non-scaling-stroke />'.replace(
        'x2="100%"', f"x2={n}")
    who = "tokena" if token else "tokena koje mjerimo"
    p4 = (f'<div class=tz-p style="height:70px">{_svg(n, ev, "Skokovi i padovi po danu")}'
          f'<span class="tz-lab tl">▲ skokovi {who}</span><span class="tz-lab bl">▼ padovi</span>'
          f'<span class="tz-lab tr">najviše {emax} na dan</span></div>')
    marks = [0, n // 2, n - 1] if n < 12 else [0, n // 4, n // 2, 3 * n // 4, n - 1]
    xax = '<div class=tz-x aria-hidden=true>' + "".join(f"<span>{_day(ts[i])}</span>" for i in marks) + "</div>"
    legend = ('<div class=tz-leg><span><i class="tz-sw tz-g"></i>BTC raste (zeleno, puna boja)</span>'
              '<span><i class="tz-sw tz-y"></i>konsolidira (žuto, kose crte)</span>'
              '<span><i class="tz-sw tz-r"></i>pada (crveno, vodoravne crte)</span>'
              '<span>━ cijena BTC-a</span>' + ('<span style="color:var(--acc)">┅ cijena tokena</span>' if tok_closes else "")
              + '<span style="color:var(--good-t,#15803d)">▲ skok</span><span style="color:var(--bad)">▼ pad</span>'
              + (f'<span>korak: {"4 sata" if step != D else "1 dan"}</span>') + "</div>")
    return (f'<div class=tz-fig>{legend}{p1}{p2}{p3}{p4}{xax}'
            + ('<p class=tz-src>Fear &amp; Greed: alternative.me.</p>' if izvor else "") + "</div>")


def _tip(t, p, c, day, step):
    when = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%d.%m.%Y" + (" %H:%M UTC" if step != D else ""))
    s = f"{when}: BTC {R.num(p, 0)} $, {T.BOJA_HR.get(c, 'bez boje')}"
    if day:
        if day.get("fng") is not None:
            s += f", strah i pohlepa {day['fng']} ({T.FNG_HR.get(day.get('fng_klasa'), '')})"
        if day.get("vol"):
            s += f", meme volumen {R.usd(day['vol'])}"
    return s


def _events_per_day(res, since):
    out = {}
    for k, v in ((res or {}).get("po_danu") or {}).items():
        if int(k) >= since:
            out[int(k)] = v
    return out


# ---------- tables -----------------------------------------------------------------------------------------------------

def _state_hr(dim, v):
    if dim.startswith("boja"):
        return T.BOJA_HR.get(v, v)
    if dim.startswith("fng"):
        return T.FNG_HR.get(v, v)
    return T.VOL_HR.get(v, v)


def _cell_pct(x, dec=1):
    return (_pc(x, dec), x if x is not None else -1e18, "n")


def _cell_num(x, dec=0):
    return (_f(x, dec), x if x is not None else -1e18, "n")


PREMALO = "<span class=mut>premalo</span>"


def _stats_cells(s):
    """Purchases, average, likely range, share in plus; a cell with too little data says so instead of a number."""
    if not s.get("dovoljno") or s.get("lo") is None:
        return [_cell_num(s["n"]), (PREMALO, -1e18, "n"), ("–", -1e18, "n"), ("–", -1e18, "n")]
    return [_cell_num(s["n"]), _cell_pct(s["mean"]), (f"{_pc(s['lo'])} do {_pc(s['hi'])}", s["lo"], "n"),
            (_pc(s["hit"], 0, False), s["hit"], "n")]


# ---------- the sentences above the tables (25.12., ui/zakljucci): from the stored numbers, by rules -----------------------

def _do(res):
    """Up to when the result's data go: the run, or the end of the last day it knows when that is older."""
    res = res or {}
    day = (res.get("danas") or {}).get("day")
    return min(res.get("ts") or 0, (day + D) if day else (res.get("ts") or 0))


CEKA = ("Zaključak stiže nakon sljedećeg izračuna.", "The conclusion comes with the next calculation.")


def recenica_prate(res, now):
    s = (res or {}).get("slijede") or {}
    x = s.get("isti_smjer_med")
    if Z.staro(_do(res), now):
        return Z.staro(_do(res), now)
    if not s.get("dovoljno") or not x:
        return Z.S("prate_malo", "Još ne znamo prate li tokeni Bitcoin: dovoljno podataka imamo za {n}, a treba ih barem {m}.",
                   "We do not know yet whether tokens follow Bitcoin: we have enough data for {n}, we need at least {m}.",
                   n=int(s.get("tokena") or 0), m=T.MIN_TOKENS)
    a = Z.od100(x)
    if a >= 70:
        hr, en = ("Tokeni koje mjerimo uglavnom idu za Bitcoinom: obično {a} od 100 dana u istom smjeru.",
                  "The tokens we measure mostly go with Bitcoin: usually {a} of 100 days in the same direction.")
    elif a >= 57:
        hr, en = ("Tokeni koje mjerimo samo djelomično prate Bitcoin: obično {a} od 100 dana idu u istom smjeru, a slučajno "
                  "bi bilo oko 50.", "The tokens we measure go with Bitcoin only partly: usually {a} of 100 days in the same "
                  "direction; by chance it would be about 50.")
    else:
        hr, en = "Tokeni koje mjerimo uglavnom idu svojim putem.", "The tokens we measure mostly go their own way."
    return Z.S("prate", hr, en, a=a)


def recenica_protiv(res, now):
    """The tokens whose sharp moves go against Bitcoin at least as often as with it; None without one."""
    s = (res or {}).get("slijede") or {}
    p, n = int(s.get("protiv") or 0), int(s.get("tokena") or 0)
    if not s.get("dovoljno") or not p or Z.staro(_do(res), now):
        return None
    return Z.S("protiv", "{p} od {n} tokena barem jednako često naglo {v} suprotno od Bitcoina kao s njim. Razlog ne znamo.",
               "{p} of {n} tokens {w} sharp moves against Bitcoin at least as often as with it. We do not know why.",
               p=p, n=n, v=(Z.mnozina(p, "krene", "krenu", "krene"), ""), w=("", "makes" if p == 1 else "make"))


def _nadeno(part):
    """The strongest link of a block that may be said (confirmed before hint, then the larger one), or None. A block with no
    more hints than chance gives shows none of them (zakljucci.slucajnost)."""
    r = {k: Z.razina(x.get("stanje")) for k, x in part.items()}
    if Z.slucajnost(r.values(), len(part)):
        r = {k: "nema" if v == "naznaka" else v for k, v in r.items()}
    ok = [k for k, v in r.items() if v in ("potvrdeno", "naznaka")]
    return max(ok, key=lambda k: (r[k] == "potvrdeno", abs(part[k].get("z") or 0))) if ok else None


def _bez_veze(s, part, now):
    """The "no link" sentence with one line more: the hints left out as chance, else that a hint shown before is gone (a lone
    hint was never shown, so nothing is said when it goes)."""
    slabe = sum(1 for x in part.values() if Z.razina(x.get("stanje")) == "naznaka")
    if slabe:
        s["red"] = tuple(t.format(k=slabe, m=len(part)) for t in Z.SLUCAJNO)
        return s
    ode = [(d, Z.razina(x.get("prije"))) for x in part.values() for d in (Z.nestala(x, now),) if d]
    if Z.slucajnost([r for _d, r in ode], len(part)) and all(r == "naznaka" for _d, r in ode):
        return s
    return Z.dodaj_nestalu(s, max((d for d, _r in ode), default=None))


def recenica_volumen(res, now):
    part = ((res or {}).get("veze") or {}).get("volumen") or {}
    if Z.staro(_do(res), now) or not part:
        return Z.staro(_do(res), now) or Z.S("ceka", *CEKA)
    n = max(int(x.get("n") or 0) for x in part.values())
    if all(Z.razina(x.get("stanje")) == "premalo" for x in part.values()):
        if n >= Z.MIN_N:   # enough days in all, too few in a part of them (or the ledger still waits its three days)
            return Z.S("volumen_malo", "Još ne znamo rastu li tokeni češće kad na meme platformama poraste promet: podataka je "
                       "još premalo.", "We do not know yet whether tokens rise more often when trading on the meme platforms "
                       "grows: there is still too little data.")
        return Z.S("volumen_malo", "Još ne znamo rastu li tokeni češće kad na meme platformama poraste promet: imamo {n} "
                   "{d}, a treba ih barem {m}.", "We do not know yet whether tokens rise more often when trading on the meme "
                   "platforms grows: we have {n} {d}, we need at least {m}.", n=n, m=Z.MIN_N,
                   d=(Z.mnozina(n, "dan", "dana", "dana"), "day" if n == 1 else "days"))
    k = _nadeno(part)
    if k is None:
        return _bez_veze(Z.S(
            "volumen_nema", "Kad na meme platformama poraste promet, tokeni koje mjerimo ne rastu ni češće ni rjeđe. U {n} "
            "{d} nismo našli vezu.", "When trading on the meme platforms grows, the tokens we measure rise neither more nor less "
            "often. In {n} {d} we found no link.", "nema", n=n,
            d=(Z.mnozina(n, "danu", "dana", "dana"), "day" if n == 1 else "days")), part, now)
    # what moved: the number of sharp jumps, or the usual change of the price; more jumps is not a rising price (review)
    lag, up = int(k.rsplit(":", 1)[1]), part[k]["stanje"].endswith("+")
    skok = k.startswith("volumen:skokovi:")
    v = ("češće", "more") if up else ("rjeđe", "less")
    if skok:
        v = ("više", "more") if up else ("manje", "fewer")
    if lag == 0:
        c, hr, en = "isti", "Kad na meme platformama poraste promet, tokeni isti dan {v} rastu.", \
            "When trading on the meme platforms grows, tokens rise {v} often the same day."
        if skok:
            hr, en = "Kad na meme platformama poraste promet, isti dan je {v} naglih skokova tokena.", \
                "When trading on the meme platforms grows, there are {v} sharp token jumps the same day."
    elif lag > 0:
        c, hr, en = "prije", "{kad} nakon što promet na meme platformama poraste, tokeni {v} rastu.", \
            "{kad} after trading on the meme platforms grows, tokens rise {v} often."
        if skok:
            hr, en = "{kad} nakon što promet na meme platformama poraste, {v} je naglih skokova tokena.", \
                "{kad} after trading on the meme platforms grows, there are {v} sharp token jumps."
    else:   # never "only after": the same day can be linked too
        c, hr, en = "poslije", "Promet na meme platformama češće raste nakon što tokeni {v}.", \
            "Trading on the meme platforms grows more often after tokens {v}."
        if skok:
            hr, en = "Promet na meme platformama češće raste nakon dana s {v} naglih skokova tokena.", \
                "Trading on the meme platforms grows more often after days with {v} sharp token jumps."
        else:
            v = ("porastu", "rise") if up else ("padnu", "fall")
    return Z.S("volumen_" + c, hr, en, Z.razina(part[k]["stanje"]), len(part), int(part[k].get("n") or 0), v=v,
               kad=("Dan" if lag == 1 else f"{lag} dana", "A day" if lag == 1 else f"{lag} days"))


BOJA_DAN = {"zeleno": ("raste", "rises"), "crveno": ("pada", "falls"), "zuto": ("miruje", "stands still")}


def recenica_skokovi(res, now):
    part = ((res or {}).get("veze") or {}).get("skok_boja") or {}
    if Z.staro(_do(res), now) or not part:
        return Z.staro(_do(res), now) or Z.S("ceka", *CEKA)
    k = _nadeno(part)
    if k:
        b, x = k.rsplit(":", 1)[1], part[k]
        up, st = x["stanje"].endswith("+"), x.get("strane")
        r = x.get("r") or 0
        kol = max(1, round(100 * abs(r)))
        return Z.S("skokovi_veza", "Tokeni su {v} naglo rasli u danima kad Bitcoin {b}: skokova je bilo oko {kol} % {w} nego u ostalim "
                   "danima." if r else "Tokeni su {v} naglo rasli u danima kad Bitcoin {b}.",
                   "Tokens jumped {v} often on days when Bitcoin {b}: about {kol}% {w} jumps than on other days." if r else
                   "Tokens jumped {v} often on days when Bitcoin {b}.", Z.razina(x["stanje"]), len(part),
                   (int(st[0]), int(sum(st))) if st else int(x.get("n") or 0), v=("češće" if up else "rjeđe", "more" if up else "less"),
                   w=("više" if up else "manje", "more" if up else "fewer"), b=BOJA_DAN[b], kol=kol)
    malo = [b for b in ("zeleno", "crveno") if Z.razina((part.get("skok_boja:" + b) or {}).get("stanje")) in (None, "premalo")]
    if len(malo) == 2:
        return Z.S("skokovi_malo", "Još ne znamo ovise li skokovi o tome raste li Bitcoin ili pada: takvih je dana premalo.",
                   "We do not know yet whether jumps depend on Bitcoin rising or falling: there are too few such days.")
    if malo:   # one side cannot be judged: no answer for both
        return Z.S("skokovi_dio", "Za dane kad Bitcoin {a} još imamo premalo podataka. U danima kad {b} broj skokova nije jasno drukčiji "
                   "nego inače.", "For days when Bitcoin {a} we still have too little data. On days when it {b} the number of jumps is "
                   "not clearly different.", "nema", a=BOJA_DAN[malo[0]], b=BOJA_DAN["crveno" if malo[0] == "zeleno" else "zeleno"])
    c = part.get("skok_boja:crveno") or {}
    h = [(c.get(x) or {}).get("r") or 0 for x in ("stariji", "noviji")]
    if (c.get("r") or 0) >= Z.MIN_RAZLIKA and min(h) > 0:
        s = Z.S("skokovi_malo_vise", "U danima kad Bitcoin pada zabilježili smo malo više skokova, ali razlika je premala da bi "
                "nešto značila.", "On days when Bitcoin falls we recorded slightly more jumps, but the difference is too small "
                "to mean anything.", "nema")
    else:
        s = Z.S("skokovi_nema", "Skokovi ne ovise vidljivo o tome raste li Bitcoin ili pada.",
                "Jumps do not visibly depend on whether Bitcoin rises or falls.", "nema")
    return _bez_veze(s, part, now)


KUPNJE = {"samo_zeleno": ("Kupnje dok Bitcoin raste", "Purchases while Bitcoin rose"),
          "bez_straha": ("Kupnje dok nema straha", "Purchases without fear on the market")}
# the end of the sentence after "In k of n measurements purchases ..."
PRAVILO_T = {
    "manji_gubitak": ("gubile su manje od ostalih, ali su i dalje bile u gubitku.", "lost less than the others, but still lost."),
    "dijelom_gubitak": ("prošle su bolje od ostalih, ali dio njih je i dalje bio u gubitku.",
                        "did better than the others, but some of them still lost."),
    "da": ("prošle su bolje od ostalih i bile u plusu nakon troška. To može prestati.",
           "did better than the others and were in profit after costs. That can stop."),
    "mozda": ("prošle su bolje od ostalih, ali još ne znamo jesu li sigurno u plusu.",
              "did better than the others, but we do not know yet whether they are surely in profit."),
    "losije": ("prošle su lošije od ostalih.", "did worse than the others."),
    "isto": ("{k} nisu prošle jasno bolje ni lošije od ostalih.", "{k} did neither clearly better nor clearly worse than the others."),
    "ne_slazu": ("Nema jasnog odgovora: naša se mjerenja ne slažu.", "There is no clear answer: our measurements disagree."),
}


def _pravilo_tekst(code, k, n, name):
    """One result of T.ishod in words, always with how many of the measurements say it."""
    t, kup = PRAVILO_T[code], KUPNJE[name]
    if code in ("isto", "ne_slazu"):
        return Z.S("pravilo_" + code, *t, k=kup)
    kup = kup[0][0].lower() + kup[0][1:], kup[1][0].lower() + kup[1][1:]
    a, z = ("U {k} od {n} mjerenja {kup} ", "In {k} of {n} measurements, {kup} "), ("", "")
    if n == 1:
        a = "U jedinom mjerenju koje imamo {kup} ", "In the only measurement we have, {kup} "
    elif k == n:
        a = "U svim mjerenjima ({n}) {kup} ", "In all {n} measurements, {kup} "
    elif 2 * k < n:
        a = "Većina mjerenja ne pokazuje jasnu razliku. U {k} od {n} {kup} ", "Most measurements show no clear difference. In {k} of {n}, {kup} "
    elif code != "da":      # "da" counts only the ones in profit, the others may be better too
        z = " U ostalima nema jasne razlike.", " The others show no clear difference."
    return Z.S("pravilo_" + code, a[0] + t[0] + z[0], a[1] + t[1] + z[1], k=k, n=n, kup=kup)


def _kupnje_dani(res, name):
    """(most different days with such purchases in one measurement, their share of all the compared purchases, how many were
    compared). The share is None without a purchase to compare."""
    dana = moje = sve = 0
    for a in T.pravilo(res).values():
        f = ((a.get("oos") or {}).get("filtri") or {}).get(name) or {}
        n = lambda *ks: sum((f.get(k) or {}).get("n") or 0 for k in ks)   # noqa: E731
        dana = max(dana, sum((f.get(k) or {}).get("dana") or 0 for k in ("train", "test")))   # the two parts share no day
        moje += n("train", "test")
        sve += n("train", "test", "train_ostalo", "test_ostalo")
    return dana, (moje / sve if sve else None), sve


def recenica_pravilo(res, name, now):
    """One question of T.PITANJA. Under MIN_STRANA different days there is no answer, whatever the averages say."""
    if Z.staro(_do(res), now):
        return Z.staro(_do(res), now)
    d, udio, sve = _kupnje_dani(res, name)
    (code, k, n), need = T.ishod(res, name), Z.MIN_STRANA
    if code != "ne_znamo" and d >= need:
        return _pravilo_tekst(code, k, n, name)
    if name == "bez_straha" and sve >= Z.MIN_N and udio <= 0.1:
        return Z.S("pravilo_bez_usporedbe", "Pomaže li čekanje dok vlada strah, ne znamo: gotovo sve kupnje koje mjerimo bile su "
                   "upravo tada.", "We do not know whether waiting in fear helps: almost all the purchases we measure were made "
                   "then.")
    pit = {"samo_zeleno": ("Isplati li se kupovati samo kad Bitcoin raste, još ne znamo: ",
                           "We do not know yet whether buying only when Bitcoin rises pays: "),
           "bez_straha": ("Pomaže li čekanje dok vlada strah, još ne znamo: ",
                          "We do not know yet whether waiting in fear helps: ")}[name]
    if sve and d < need:
        return Z.S("pravilo_malo", pit[0] + "takvih je dana s kupnjom bilo {d}, a treba ih barem {m}.",
                   pit[1] + "there {w} {d} such {x} with a purchase, we need at least {m}.", d=d, m=need,
                   w=("", "was" if d == 1 else "were"), x=("", "day" if d == 1 else "days"))
    return Z.S("pravilo_malo_kupnji", pit[0] + "premalo je kupnji za usporedbu.", pit[1] + "there are too few purchases to compare.")


# ---------- the blocks -----------------------------------------------------------------------------------------------------

def _follow_html(con, res, now):
    s = (res or {}).get("slijede") or {}
    head = "<h2>Prate li tokeni tržište?</h2>"
    if not s.get("dovoljno"):
        return head + Z.blok(recenica_prate(res, now))
    cols = ["Token", ("Dana", "n"), ("Isti smjer kao Bitcoin", "n"), ("Naglo suprotno", "n"), ("Naglo zajedno", "n")]
    rows = _rows(con, "SELECT token, symbol, n, corr, beta, corr30, isti_smjer, protiv, uz, protiv_udio, oznaka FROM "
                      "trziste_tok ORDER BY oznaka DESC, protiv_udio DESC")
    from kvaliteta import zdravlje   # 24.12.: a token that did not pass our check is on no list; the figures above keep it
    lose = zdravlje.nezdravi([r[0] for r in rows])
    rows = [r for r in rows if r[0] not in lose]

    def r_(r):
        sym = esc(r[1] or r[0][:6])
        return [f'<a href="/token/{esc(r[0])}" translate=no>{sym}</a>' + (' <span class=tz-flag>⚑</span>' if r[10] else ""),
                _cell_num(r[2]), (_pc(r[6], 0, False), r[6] or 0, "n"), _cell_num(r[7]), _cell_num(r[8])]
    out = table(cols, [r_(r) for r in rows], limit=300)
    out += "<p class=mut>Naglo: dan s barem dvostruko većom promjenom nego što je za taj token uobičajeno.</p>"
    if lose:
        out += f"<p class=mut>Bez tokena koji nisu prošli našu provjeru: {len(lose)}.</p>"
    return head + Z.tekst(recenica_prate(res, now)) + Z.blok(recenica_protiv(res, now), out)


def _events_html(res, now):
    ev = (res or {}).get("dogadaji") or {}
    out = "<h2>Kad se događaju skokovi, a kad padovi?</h2>"
    if not ev.get("boja"):
        return out + '<div class=card>Nedovoljno podataka.</div>'
    veze = ((res or {}).get("veze") or {}).get("skok_boja") or {}
    cols = ["Stanje", ("Skokova", "n"), ("Obični skok", "n"), ("Padova", "n"), ("Obični pad", "n")]

    def rows_of(dim, tier="svi", razl=False):
        """No jumps "per 100": those totals mostly say WHEN a state was common (more tokens and more jumps lately)."""
        o = []
        for r in ev.get(dim) or []:
            if r["tier"] == tier and (r["token_dana"] or r["skokova"] or r["padova"]):
                x = (veze.get("skok_boja:" + str(r["stanje"])) or {}).get("r")
                o.append([esc(BOJA_KRATKO.get(r["stanje"]) if dim.startswith("boja") and r["stanje"] in BOJA_KRATKO else
                              _state_hr(dim, r["stanje"])), _cell_num(r["skokova"])]
                         + ([_cell_pct(x, 0)] if razl else [])
                         + [_cell_pct(r["skok_med"], 0), _cell_num(r["padova"]), _cell_pct(r["pad_med"], 0)])
        return o
    det = (f"<p>Skokovi i padovi u zadnjih {T.EVENT_D} dana. Više ili manje: koliko je skokova bilo u takvim danima prema "
           "ostalim danima iz istih 30 dana.</p>" + "<h3>Po kretanju Bitcoina na dan početka</h3>"
           + table(cols[:2] + [("Više ili manje", "n")] + cols[2:], rows_of("boja", razl=True)))
    for dim, title in (("boja_prije", "Po kretanju Bitcoina dan prije"), ("fng_klasa", "Po strahu i pohlepi"),
                       ("fng_klasa_prije", "Po strahu i pohlepi dan prije"), ("vol_trend", "Po trendu volumena platformi"),
                       ("vol_trend_prije", "Po trendu volumena dan prije")):
        det += f"<h3>{title}</h3>" + table(cols, rows_of(dim))
    for tier in T.TIERS:
        det += f"<h3>Po kretanju Bitcoina, tokeni {tier} $</h3>" + table(cols, rows_of("boja", tier))
        det += f"<h3>Po strahu i pohlepi, tokeni {tier} $</h3>" + table(cols, rows_of("fng_klasa", tier))
    det += ('<p class=mut>Pad brojimo po istom pravilu kao skok, samo '
            "u suprotnom smjeru (pad barem 33 % u danu ili 50 % u 3 dana).</p>")
    return out + Z.blok(recenica_skokovi(res, now), det)


RULE_NASLOV = "Isplati li se čekati bolji trenutak?"
RULE_LEAD = "Usporedili smo naše prijašnje kupnje, nakon troška. Ništa od ovoga ne mijenja trgovanje i nije savjet."
RULE_STARO = "Ovaj se izračun upravo popravlja. Nove brojke stižu za nekoliko sati."
# question -> (its words, the column of the entries it keeps, the column of the others)
PITANJA_HR = {"samo_zeleno": ("Isplati li se kupovati samo kad Bitcoin raste?", "Kad Bitcoin raste", "Ostali dani"),
              "bez_straha": ("Isplati li se čekati da strah prođe?", "Kad nema straha", "Kad je strah")}
SET_KRATKO = {"replay": "Test na starim cijenama", "sjena": "Zamišljene kupnje", "demo": "Demo račun",
              "novcanici": "Praćenje novčanika"}
PRESUDA_HR = {"isplati": "bolje i u plusu", "bolje": "bolje, ali ne i sigurno u plusu", "manji_gubitak": "manji gubitak",
              "losije": "lošije", "nejasno": "nema jasne razlike"}
FILTRI_HR = {"bez_ekstremnog_straha": "bez dana velikog straha", "bez_straha": "samo kad nema straha",
             "samo_zeleno": "samo kad Bitcoin raste", "prvi_zeleni": "samo prvi dan kad Bitcoin krene gore",
             "zeleno_bez_straha": "Bitcoin raste i nema straha", "zeleno_bez_ekstremnog": "Bitcoin raste i nema velikog straha"}
VOL_KRATKO = {"raste": "meme trgovanje raste", "ravno": "meme trgovanje miruje", "pada": "meme trgovanje pada"}
BOJA_KRATKO = {"zeleno": "Bitcoin raste", "zuto": "Bitcoin miruje", "crveno": "Bitcoin pada"}


def _pitanje_html(res, name, now):
    """One question with its sentence."""
    return f"<h3>{esc(PITANJA_HR[name][0])}</h3>" + Z.tekst(recenica_pravilo(res, name, now))


def _pitanje_tablica(res, name):
    """The measurements of one question that have enough data: the later days only."""
    q, da, ne = PITANJA_HR[name]
    rows = []
    for k in SET_KRATKO:
        f = (((T.pravilo(res).get(k) or {}).get("oos") or {}).get("filtri") or {}).get(name) or {}
        if f.get("presuda") in PRESUDA_HR:
            rows.append([esc(SET_KRATKO[k]), _cell_pct(f["test"]["mean"]), _cell_pct(f["test_ostalo"]["mean"]),
                         esc(PRESUDA_HR[f["presuda"]])])
    return f"<h3>{esc(q)}</h3>" + table(["Mjerenje", (da, "n"), (ne, "n"), "Zaključak"], rows) if rows else ""


def _filtri_html(o):
    """The pre-declared filters of one measurement: the choice on the earlier days, its result on the later ones."""
    if not o.get("split"):
        return "<p>Premalo dana za podjelu na ranije i kasnije.</p>"
    b, name = o["base"], o.get("odabran")
    msg = ("✓ je pravilo koje je bilo najbolje na ranijim danima. Pošten ispit je samo njegov rezultat na kasnijim danima."
           if name else "Na ranijim danima nijedno pravilo nije bilo bolje od kupovanja uvijek.")
    cell = lambda s: _cell_pct(s["mean"]) if s["dovoljno"] else (PREMALO, -1e18, "n")  # noqa: E731
    rows = [["kupovati uvijek", cell(o["base_train"]), cell(b), _cell_num(0)]]
    rows += [[esc(FILTRI_HR[f]) + (" ✓" if f == name else ""), cell(v["train"]), cell(v["test"]),
              _cell_num(v["maknuto"])] for f, v in o["filtri"].items()]
    return (f"<p>{esc(msg)}</p>"
            + table(["Kad kupiti", ("Raniji dani", "n"), ("Kasniji dani", "n"), ("Preskočenih kupnji", "n")], rows))


def _rule_html(res, now):
    """25.12. (vlasnik: "Ovo mi je jako nejasno"): two questions with one sentence each, everything else closed."""
    head = f"<h2>{RULE_NASLOV}</h2>" + lead(RULE_LEAD)
    pr = T.pravilo(res)
    if not pr:   # nothing yet, or a result of the old statistic: its numbers are not shown
        return head + f'<div class=card>{RULE_STARO if (res or {}).get("pravilo") else "Nedovoljno podataka."}</div>'
    out = head + "".join(_pitanje_html(res, name, now) for name in T.PITANJA)
    cols = ["Tržište pri kupnji", ("Kupnji", "n"), ("Prosjek", "n"), ("Vjerojatni raspon", "n"), ("U plusu", "n")]
    det = ("<p>Stupac Kupnji broji sve kupnje. U ostalim stupcima više kupnji istog tokena u istom danu vrijedi kao jedna. "
           "Vjerojatni raspon je približan: pokazuje koliko prosjek može biti slučajan. Gledamo "
           "samo ono što se znalo u trenutku kupnje.</p>"
           "<p>Pravilo biramo na ranijim danima, a provjeravamo na kasnijim danima, koje pri izboru nismo gledali. "
           "Tablice po pitanjima pokazuju samo kasnije dane.</p>" + "".join(_pitanje_tablica(res, name) for name in T.PITANJA))
    cut = sum(a["svi"]["odrezano"] for a in pr.values())
    if cut:
        det += (f"<p>Dobitak veći od {_pc(T.RET_CAP, 0, False)} najčešće je pogrešna cijena, pa ga brojimo kao "
                f"{_pc(T.RET_CAP, 0, False)}. Takvih kupnji: {_f(cut)}.</p>")
    for k, title in SET_KRATKO.items():
        a = pr.get(k)
        if not a or not a["svi"]["n"]:
            continue
        ps = a["po_stanju"]
        rows = [["sve kupnje"] + _stats_cells(a["svi"])]
        for dim, words in (("boja", BOJA_KRATKO), ("fng_klasa", {v: f"raspoloženje: {h}" for v, h in T.FNG_HR.items()}),
                           ("vol_trend", VOL_KRATKO)):
            rows += [[esc(words[v])] + _stats_cells(ps[dim][v]) for v in words if v in ps[dim]]
        det += f"<h3>{esc(title)}</h3>" + table(cols, rows) + _filtri_html(a["oos"])
    return out + Z.blok(None, det)


def _lead_html(res, now):
    v = (res or {}).get("vodi") or {}
    out = "<h2>Volumen meme platformi i rast</h2>"
    if not v.get("n"):
        return out + '<div class=card>Nedovoljno podataka.</div>'
    rows = []
    for lag in T.LAGS:
        k = str(lag)
        name = ("isti dan" if lag == 0 else f"volumen {lag} d prije" if lag > 0 else f"volumen {-lag} d poslije")
        rows.append([esc(name), _cell_num(v["skokovi"].get(k), 2), _cell_num(v["povrat"].get(k), 2)])
    return out + Z.blok(recenica_volumen(res, now), table(
        ["Pomak", ("Broj skokova", "n"), ("Obična promjena cijene", "n")], rows)
        + f'<p class=mut>Koliko se dnevna promjena volumena (pump.fun, PumpSwap, LaunchLab, Meteora DBC) poklapa s tokenima '
          f'koje mjerimo, u {v["n"]} dana. +1 = uvijek zajedno, 0 = nema veze, −1 = suprotno.</p>')


# ---------- the page -----------------------------------------------------------------------------------------------------

def _load(now):
    con = store.ro()
    if con is None:
        return None, None, {}
    try:
        res = T.kv_get(con, "rezultat")
        days = T.load_days(con)
    except Exception:  # noqa: BLE001 - an old market.db without the tables
        res, days = None, {}
    return con, res, days


def analiza(qs, now=None):
    """The friends' analysis "Tržište i tokeni" (the whole page until 14.12., a closed block of it until 25.12., now the view
    ?v=analiza, see blok); its range links carry the chart's anchor."""
    import time
    now = now or time.time()
    try:
        n_days = int((qs or {}).get("d") or 90)
    except (TypeError, ValueError):
        n_days = 90
    n_days = n_days if n_days in RANGES else 90
    head = (CSS + "<h1>Tržište i tokeni</h1><p class=mut>Prate li tokeni koje mjerimo Bitcoin, strah i pohlepu i promet na meme "
            "platformama.</p>")
    con, res, days = _load(now)
    try:
        if con is None or not days:
            return "Tržište i tokeni", head + ('<div class=empty>Još nema izračuna. Posao ga radi sam nekoliko puta '
                                               'dnevno.</div>') + _foot()
        # 25.12.: every block opens with its sentence and its numbers are closed; the chart last (its links lead to #crta)
        body = [head]
        if res:
            body += [_follow_html(con, res, now), _events_html(res, now), _rule_html(res, now), _lead_html(res, now)]
        seg = '<nav class=tz-seg aria-label="Raspon">' + "".join(
            f'<a href="/trziste?d={r}#{CRTA}"{" class=on" if r == n_days else ""}>{r} dana</a>' for r in RANGES) + "</nav>"
        since = int(now) // D * D - n_days * D
        body.append(f"<h2 id={CRTA}>Vremenska crta</h2>" + seg
                    + timeline(con, days, n_days, now, events=_events_per_day(res, since), izvor=False)
                    + f"<p class=mut>{esc(T.RULE_HR)}</p>")
        if res:
            body.append(f'<p class=mut>Izračunato {esc(R.ago(res["ts"], now))}.</p>')
        body.append(_foot())
        return "Tržište i tokeni", "".join(body)
    finally:
        if con is not None:
            con.close()


# 25.12.: the views of /trziste. "" is Sada (the plain address); the others are ?v=. The friends' analysis carries class
# pri-only: run_ui sends a basic user who asks for it back to /trziste and cuts pri-only elements out of the copy he gets
# (ui/admstrip, before the translation). admstrip drops everything up to the end of the document when an element is
# unbalanced, so such an element must stay the LAST one of the page body.
VIEWS = ("", "prognoza", "top30", *(("prihodi",) if PRIHODI else ()), "makro", "vijesti", "analiza")
ANCHOR = "trziste-tokeni"
CRTA = "crta"                  # the chart inside the analysis: its range links stay on it
NASLOV = "Kripto tržište"      # 25.12. (vlasnik): was "Tržište"; the menu item keeps its short name
PRAZNO = "Podaci o tržištu se još skupljaju."
# the last line of Sada, friends and above only. An old address /trziste#trziste-tokeni goes to the view from here: a basic
# user's copy has neither the line nor the script, else the two redirects would send him in a circle (a 303 keeps the #)
NA_ANALIZU = (f'<p class="ms-hint pri-only r-pri" id="{ANCHOR}"><a class="ms-acc" href="/trziste?v=analiza">'
              f'Tržište i tokeni: prate li tokeni tržište</a><script>if(location.hash==="#{ANCHOR}")location.replace("/trziste?v=analiza#{ANCHOR}")'
              '</script></p>')


def kanon(qs):
    """What page() reads of the address, as [(key, value)] in one order: [] = Sada. The old ?d= (a range) and ?sve=1 (every
    row of a table) without a view belong to the analysis; 90 days is its default. Anything else is dropped."""
    qs = dict(qs or {})
    v, d = qs.get("v") or "", str(qs.get("d") or "")
    ranges = [str(r) for r in RANGES]
    if v not in VIEWS or not v:
        v = "analiza" if d in ranges or qs.get("sve") == "1" else ""
    out = [("v", v)] if v else []
    if v == "analiza":
        out += [("d", d)] if d in ranges and d != "90" else []
        out += [("sve", "1")] if qs.get("sve") == "1" else []
    return out


def blok(qs, now=None):
    """The analysis as one element only friends and above receive; "" when it cannot be built."""
    try:
        return f'<section class="pri-only r-pri" id="{ANCHOR}">{analiza(qs, now)[1]}</section>'
    except Exception as e:  # noqa: BLE001
        print(f"trziste: blok: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _part(name, fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - a part never takes the page down
        print(f"trziste: {name}: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def _empty(html):
    return html or f"<div class=empty>{esc(PRAZNO)}</div>"


def _sada(now):
    from ui import makrosit, trzisteapp, vijestistr
    rows = _part("retci", lambda: trzisteapp.sada(now)) or {}
    card = _part("kartica", lambda: makrosit.app_block(izmedju=rows))
    lead = _part("uvod", vijestistr.lead_html)
    # the two copies of the lead need the styles that come with the card
    return ((lead + card + trzisteapp.css_sada()) if card else _empty("")) + NA_ANALIZU


def page(qs=None, now=None):
    """/trziste and its views: (title, body). A view that has nothing to show says so."""
    from ui import prognozastr, trzisteapp, vijestistr
    v = dict(kanon(qs)).get("v", "")
    otvori("/trziste" + (f"?v={v}" if v else ""))
    if v == "analiza":
        return "Tržište i tokeni", blok(qs, now) or _empty("")
    title, fn = {"": (NASLOV, lambda: _sada(now)),
                 "prognoza": ("Prognoza", lambda: prognozastr.pregled(now)),
                 "top30": ("30 najvećih valuta", lambda: trzisteapp.top30(now)),
                 "prihodi": ("Projekti s prihodom", lambda: trzisteapp.prihodi(now)),
                 "makro": ("Makro situacija", trzisteapp.makro),
                 "vijesti": ("Vijesti i datumi", lambda: vijestistr.page_html(now))}[v]
    return title, f"<h1>{title}</h1>" + _empty(_part(v or "sada", fn))


def _foot():
    return (f'<p class=tz-src>'
            'Fear &amp; Greed: <a href="https://alternative.me/crypto/fear-and-greed-index/" rel=noopener>'
            'alternative.me</a>.</p>')


# ---------- a token's page --------------------------------------------------------------------------------------------

def _token_closes(mint):
    """{day: close} of the token's daily candles (midcap.db, else veliki.db), read-only."""
    p = T.paths()
    for name in ("midcap", "veliki"):
        con = T._ro(p.get(name))
        if con is None:
            continue
        try:
            rows = _rows(con, "SELECT ts, c FROM c1d WHERE token=? ORDER BY ts", (mint,))
        finally:
            con.close()
        if rows:
            return {int(t) // D * D: float(c) for t, c in rows if c}
    return {}


def recenica_token(st, mint, day, now):
    """Does this token go with Bitcoin: from its row of trziste_tok. day: the last day the market table holds."""
    sym = st.get("symbol") or f"{mint[:4]}…{mint[-4:]}"
    x = st.get("isti_smjer")
    if Z.staro(day + D, now):
        return Z.staro(day + D, now)
    if x is None or (st.get("n") or 0) < Z.MIN_N:
        return Z.S("token_malo", "Još ne znamo prati li {t} Bitcoin: imamo {n} dana, a treba ih barem {m}.",
                   "We do not know yet whether {t} follows Bitcoin: we have {n} days, we need at least {m}.", t=sym,
                   n=int(st.get("n") or 0), m=Z.MIN_N)
    if Z.od100(x) >= 57:
        hr, en = ("{t} {k} od 10 dana ide u istom smjeru kao Bitcoin.", "{t} moves the same way as Bitcoin {k} days in 10.")
    else:
        hr, en = "{t} uglavnom ide svojim putem.", "{t} mostly goes its own way."
    if st.get("oznaka"):
        hr += " Naglo krene suprotno od Bitcoina barem jednako često kao s njim."
        en += " It makes sharp moves against Bitcoin at least as often as with it."
    return Z.S("token", hr, en, t=sym, k=max(6, min(9, round(10 * x))))


def _token_brojke(st):
    return (f"U istom smjeru kao Bitcoin: {_pc(st['isti_smjer'], 0, False)} dana. Naglo suprotno od njega: {st['protiv']}. "
            f"Naglo zajedno s njim: {st['uz']}. Izmjereno dana: {st['n']}.")


def token_html(mint, now=None):
    """The compact block on a token's page: one sentence and, closed, a 90-day timeline with the token's line and its own
    jumps and drops; "" when nothing is computed for it."""
    import time
    now = now or time.time()
    st = T.token_stats(mint)
    if not st:
        return ""
    con, res, days = _load(now)
    try:
        if con is None or not days:
            return ""
        ev = {}
        for d, kind in _rows(con, "SELECT day, kind FROM trziste_dog WHERE token=?", (mint,)):
            a = ev.setdefault(int(d), [0, 0])
            a[0 if kind == "skok" else 1] += 1
        fig = timeline(con, days, 90, now, token=mint, events=ev, tok_closes=_token_closes(mint))
        return (CSS + '<section><h2>Tržište i ovaj token</h2>'
                + Z.blok(recenica_token(st, mint, max(days), now), fig + f"<p>{esc(_token_brojke(st))}</p>")
                + f'<p class="mut r-pri"><a href="/trziste?d=90#{ANCHOR}">Tržište i tokeni</a></p></section>')
    finally:
        con.close()
