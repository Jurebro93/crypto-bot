"""/market: "Launchpadi" (8.12.2026., audit package uskladi-izbornik; vlasnik: "Odobravam sve prijedloge"). The home
page promises "Launchpadi u brojkama"; this is that data set in the app, under the same name as on the home page.

The page opens with the answer in two sentences, from the DAILY series (market.db `daily`, full UTC days):
  * the volume of all launchpads together on the last full UTC day, with its date ("jučer" only when that day is
    yesterday in UTC);
  * the largest launchpad and its share of all launchpads (all:launchpad) over the last 7 days, and the change of
    those 7 days against the 7 days before.
Never the snapshot (`snap`, DefiLlama's rolling total24h), so the sentence does not move with an unfinished day. The
last full day follows ui/marketpub.build: the newest day DefiLlama has not finished (market.collect.partial_day) is
left out. Then two or three reasons in words, the launchpad table (its share column over the same all:launchpad total
as the sentence) and the trend chart. Everything else of the old "Tržište" page (the market regime, the hypothesis,
trading terminals, the largest DEX-ovi, by day, our demo trades per regime) is in one <details> "Više" below.
Users see results and reasons, never thresholds or formulas: the regime tooltip says what it compares, not its
cut-offs, and the table no longer names the volume below which a launchpad is left out.
Everything from market.db (run_market.py) and the demo trades database, read-only; no fetch."""
import datetime as dt
import time

from market import regime, sources, store
from ui import data
from ui import redak as R
from ui.html import ago, badge, bar, esc, num, signed, table, tdesc, tip, ts, usd

D = 86400
TITLE = "Launchpadi"
H1 = "Launchpadi u brojkama"
EMPTY = '<div class=empty>Još nema podataka o tržištu. Bot ih skuplja sam svaki sat.</div>'
PUBLIC = ("<p class=mut>🌐 Javne stranice iz ovih podataka (za Google i prijatelje): <a href=/hr/solana-trziste>Tržište danas</a> · "
          "<a href=/hr/indeks-sezone-meme-coina>Indeks sezone</a> · <a href=/hr/solana-launchpadi>Launchpadi</a> · "
          "<a href=/hr/solana-dex-volumen>DEX volumen</a> · <a href=/hr/najbolje-vrijeme-za-trgovanje-kriptom>Najbolje vrijeme</a></p>")
SOURCE = "Brojke su za pune UTC dane i osvježavaju se jednom dnevno."
TABLE_HINT = "Udio je dio prometa svih launchpada u zadnjih 7 dana. Launchpadi gotovo bez prometa nisu u tablici."
MORE = "Više: režim tržišta, hipoteza, trading terminali, najveći DEX-ovi, po danu i naši demo tradeovi"
REGIME_TIP = ("Ocjena od 0 do 100: koliko su promet launchpada i cijele Solane u zadnjih 7 dana i tjedni rast launchpada "
              "visoki u usporedbi sa zadnjih 90 dana.")
CSS = ("<style>.mk-ans{font-size:17px;line-height:1.5;margin:12px 0 0}.mk-why{margin:12px 0 0 18px;padding:0;"
       "font-size:15px;line-height:1.45;color:var(--mut)}.mk-why li{margin:6px 0}"
       ".mk-more{margin:24px 0 0}.mk-more>summary{cursor:pointer;font-size:16px;font-weight:600;padding:8px 0}</style>")
COLORS = {"launchpad": ("#2a78d6", "#3987e5"), "dex": ("#eb6834", "#d95926"), "price": ("#1baf7a", "#199e70")}
NAMES = {"launchpad": "Launchpadi (trenchevi)", "dex": "Solana DEX ukupno", "price": "Cijena SOL"}
LEVEL = {"vruće": "good", "neutralno": "", "hladno": "bad"}


def _pct(x):
    return signed(None if x is None else 100 * x, "{:+.0f}%")


def _spark(vals, w=110, h=24):
    vals = [v or 0 for v in vals]
    if len(vals) < 2 or not max(vals):
        return ""
    mx = max(vals)
    pts = " ".join(f"{i * w / (len(vals) - 1):.1f},{h - 2 - (h - 4) * v / mx:.1f}" for i, v in enumerate(vals))
    return (f'<svg width={w} height={h} role=img aria-label="30 dana"><polyline points="{pts}" fill=none '
            f'stroke="var(--bar)" stroke-width=2 stroke-linejoin=round stroke-linecap=round /></svg>')


def _rolling7(ser, days):
    return {d: sum(ser[d - i * D] for i in range(7)) for d in days if all(ser.get(d - i * D) is not None for i in range(7))}


def _chart(con, day, n=90):
    """Indexed lines (first day = 100) so three different units share one axis: 7-day launchpad volume,
    7-day Solana DEX volume, SOL price. Hover a day for the raw numbers."""
    days = [day - i * D for i in range(n - 1, -1, -1)]
    lp = _rolling7(dict(store.series(con, "all:launchpad")), days)
    dx = _rolling7(dict(store.series(con, "all:dex")), days)
    pr = dict(con.execute("SELECT day, usd FROM price"))
    series = {"launchpad": lp, "dex": dx, "price": pr}
    days = [d for d in days if d in lp and d in dx]
    if len(days) < 10:
        return '<div class=empty>Još nema dovoljno dana za graf.</div>'
    idx = {}
    for k, s in series.items():
        base = next((s[d] for d in days if s.get(d)), None)
        idx[k] = {d: 100 * s[d] / base for d in days if s.get(d) and base}
    allv = [v for s in idx.values() for v in s.values()]
    lo, hi = min(allv + [100]) * 0.95, max(allv + [100]) * 1.05
    W, H, L, R, T, B = 900, 260, 44, 150, 10, 24
    x = lambda i: L + i * (W - L - R) / (len(days) - 1)  # noqa: E731
    y = lambda v: T + (H - T - B) * (hi - v) / (hi - lo)  # noqa: E731
    out = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;max-width:{W}px;height:auto" role=img '
           f'aria-label="Indeks volumena launchpada, Solana DEX volumena i cijene SOL, zadnjih {len(days)} dana">'
           '<style>.mk1{stroke:var(--c1)}.mk2{stroke:var(--c2)}.mk3{stroke:var(--c3)}'
           f'svg{{--c1:{COLORS["launchpad"][0]};--c2:{COLORS["dex"][0]};--c3:{COLORS["price"][0]}}}'
           '.hv:hover{fill:var(--line);fill-opacity:.5}</style>']
    for v in (lo + (hi - lo) * f for f in (0, .25, .5, .75, 1)):
        out.append(f'<line x1={L} x2={W - R} y1={y(v):.1f} y2={y(v):.1f} stroke="var(--line)" />'
                   f'<text x={L - 6} y={y(v) + 4:.1f} text-anchor=end font-size=11 fill="var(--mut)">{v:.0f}</text>')
    out.append(f'<line x1={L} x2={W - R} y1={y(100):.1f} y2={y(100):.1f} stroke="var(--mut)" stroke-dasharray="3 3" />')
    for i in (0, len(days) // 2, len(days) - 1):
        out.append(f'<text x={x(i):.1f} y={H - 6} text-anchor=middle font-size=11 fill="var(--mut)">'
                   f'{dt.datetime.fromtimestamp(days[i], dt.timezone.utc):%d.%m.}</text>')
    for n_, k in enumerate(("launchpad", "dex", "price"), 1):
        pts = [(x(i), y(idx[k][d])) for i, d in enumerate(days) if d in idx[k]]
        if not pts:
            continue
        out.append(f'<polyline class=mk{n_} points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" fill=none '
                   'stroke-width=2 stroke-linejoin=round stroke-linecap=round />')
        out.append(f'<text x={pts[-1][0] + 8:.1f} y={pts[-1][1] + 4:.1f} font-size=11 fill="var(--fg)">'
                   f'{NAMES[k]} {idx[k][days[-1]]:.0f}</text>' if days[-1] in idx[k] else "")
    step = (W - L - R) / (len(days) - 1)
    for i, d in enumerate(days):
        tt = (f"{dt.datetime.fromtimestamp(d, dt.timezone.utc):%d.%m.%Y}: launchpadi 7d {usd(lp.get(d))[0]}, "
              f"Solana DEX 7d {usd(dx.get(d))[0]}" + (f", SOL ${pr[d]:.2f}" if pr.get(d) else ""))
        out.append(f'<rect class=hv x={x(i) - step / 2:.1f} y={T} width={step:.1f} height={H - T - B} fill=transparent>'
                   f'<title>{esc(tt)}</title></rect>')
    out.append("</svg>")
    legend = " ".join(f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:14px">'
                      f'<i style="width:14px;height:2px;background:{COLORS[k][0]};display:inline-block"></i>{NAMES[k]}</span>'
                      for k in ("launchpad", "dex", "price"))
    return f'<div class=card><div class=mut style="margin-bottom:6px">{legend}</div>{"".join(out)}</div>'


def _platforms(con, grp, day, total=None):
    """Table rows per platform of `grp` for the 7 days up to `day` (never a day after it: the page may leave out an
    unfinished newest day). total: the 7-day sum the share column is taken of (the launchpad table passes the
    all:launchpad total, so the largest launchpad's share is the one the answer names); else the sum of the rows."""
    rows = con.execute(
        """SELECT p.slug, p.name,
                  SUM(CASE WHEN d.day=? THEN d.volume END),
                  SUM(CASE WHEN d.day>? THEN d.volume END),
                  SUM(CASE WHEN d.day<=? AND d.day>? THEN d.volume END)
           FROM daily d JOIN platforms p ON p.slug=d.slug WHERE p.grp=? AND d.day>? AND d.day<=?
           GROUP BY p.slug HAVING SUM(CASE WHEN d.day>? THEN d.volume END) >= 10000 ORDER BY 4 DESC""",
        (day, day - 7 * D, day - 7 * D, day - 14 * D, grp, day - 30 * D, day, day - 7 * D)).fetchall()
    total = total or sum(r[3] or 0 for r in rows) or 1
    out = []
    for slug, name, y1, v7, p7 in rows:
        spark = [v for d, v in store.series(con, slug, day - 29 * D) if d <= day]
        out.append([f"<span translate=no>{esc(sources.label(slug, name))}</span>", usd(y1), usd(v7),
                    _pct(v7 / p7 - 1 if v7 and p7 else None),
                    (f"{bar(v7, total, 60)} {100 * (v7 or 0) / total:.0f}%", v7 or 0, "n"), _spark(spark)])
    return out


def _days(con, day, n=30):
    lp = dict(store.series(con, "all:launchpad", day - (n + 1) * D))
    dx = dict(store.series(con, "all:dex", day - (n + 1) * D))
    tm = dict(store.series(con, "all:terminal", day - (n + 1) * D))
    pr = dict(con.execute("SELECT day, usd FROM price WHERE day>?", (day - (n + 1) * D,)))
    rg = {d: (s, lb) for d, s, lb in con.execute("SELECT day, score, label FROM regime WHERE day>?", (day - (n + 1) * D,))}
    rows = []
    for i in range(n):
        d = day - i * D
        ch = lambda s: (s[d] / s[d - D] - 1) if s.get(d) and s.get(d - D) else None  # noqa: E731
        r = rg.get(d)
        rows.append([ts(d, "%d.%m. %a"), usd(lp.get(d)), _pct(ch(lp)), usd(dx.get(d)), _pct(ch(dx)), usd(tm.get(d)),
                     (f"{100 * lp[d] / dx[d]:.1f}%", lp[d] / dx[d], "n") if lp.get(d) and dx.get(d) else num(None),
                     num(pr.get(d), "${:,.2f}"), _pct(ch(pr)),
                     (badge(f"{r[1]} {r[0]:.0f}", LEVEL.get(r[1], "")), r[0], "") if r else ("–", -1, "")])
    return rows


def _trades(con):
    """Our closed demo trades grouped by the regime that was known when they were opened."""
    trades = data.q(data.PAPER_DB, "SELECT opened_ts, ret, pnl_usd FROM trades WHERE status='closed' AND opened_ts IS NOT NULL")
    groups = {}
    for t in trades:
        r = regime.at(t["opened_ts"], con)
        groups.setdefault(r["label"] if r else "nepoznat", []).append(t)
    rows = []
    for lb in ("vruće", "neutralno", "hladno", "nepoznat"):
        g = groups.get(lb)
        if not g:
            continue
        rets = [t["ret"] or 0 for t in g]
        wins = sum(1 for x in rets if x > 0)
        rows.append([badge(lb, LEVEL.get(lb, "")), num(len(g)), num(100 * wins / len(g), "{:.0f}%"),
                     signed(100 * sum(rets) / len(g), "{:+.1f}%"), signed(sum(t["pnl_usd"] or 0 for t in g), "{:+,.0f}")])
    return rows


def last_day(con):
    """The last full UTC day of the daily launchpad series, or None. The rule of ui/marketpub.build: when DefiLlama
    has not finished the newest day yet (market.collect.partial_day), the day before it."""
    day = con.execute("SELECT MAX(day) FROM daily WHERE slug='all:launchpad'").fetchone()[0]
    if not day:
        return None
    from market import collect
    dexs = {(d, "all:dex"): v for d, v in store.series(con, "all:dex", day - 10 * D)}
    counts = {d: v for d, v in store.series(con, "meta:reporting", day - 10 * D)}
    if collect.partial_day(dexs, counts=counts or None) == day:
        day -= D
    return day


def _sum7(ser, end):
    vals = [ser.get(end - i * D) for i in range(7)]
    return sum(vals) if all(v is not None for v in vals) else None


def odgovor(con, day):
    """The numbers of the answer and its reasons, all from the daily series up to `day` (never `snap`):
    {day, vol, v7, p7, top: (slug, name, v7) | None, share, mover: (slug, name, change in $) | None, whole_share}."""
    from market import collect
    lp = dict(store.series(con, "all:launchpad", day - 14 * D))
    v7, p7 = _sum7(lp, day), _sum7(lp, day - 7 * D)
    rows = con.execute(
        """SELECT p.slug, p.name, SUM(CASE WHEN d.day>? THEN d.volume END), SUM(CASE WHEN d.day<=? THEN d.volume END)
           FROM daily d JOIN platforms p ON p.slug=d.slug
           WHERE p.grp='launchpad' AND d.day>? AND d.day<=? GROUP BY p.slug""",
        (day - 7 * D, day - 7 * D, day - 14 * D, day)).fetchall()
    top = max(((s, n, a) for s, n, a, _ in rows if a), key=lambda r: r[2], default=None)
    # the launchpad that moved the most, only when both weeks of the all:launchpad series are complete (the same rule as
    # the 7-day change in the answer): a missing day in either week would read as a fall or a rise that never happened
    moves = [(s, n, a - b) for s, n, a, b in rows if a is not None and b is not None and a != b]
    mover = max(moves, key=lambda r: abs(r[2]), default=None) if v7 is not None and p7 is not None else None
    whole = dict(store.series(con, collect.WHOLE, day - 7 * D))
    w7 = _sum7(whole, day)
    return {"day": day, "vol": lp.get(day), "v7": v7, "p7": p7, "top": top,
            "share": top[2] / v7 if top and v7 else None, "mover": mover,
            "whole_share": v7 / w7 if v7 and w7 else None}


def _date(day):
    t = time.gmtime(int(day))
    return f"{t.tm_mday}.{t.tm_mon}."


def _yesterday(day, now):
    return int(day) == (int(now) // D - 1) * D


def _b(x):
    return f"<b translate=no>{esc(x)}</b>"


def answer_html(a, now):
    """The answer: one or two sentences, the date and the figures in their own translate=no elements (one English
    entry for every day)."""
    d = f"<span translate=no>{_date(a['day'])}</span>"
    vol = _b(R.usd(a["vol"])) if a["vol"] is not None else None
    if vol and _yesterday(a["day"], now):
        s1 = f"Jučer ({d}) svi su launchpadi zajedno imali {vol} prometa."
    elif vol:
        s1 = f"Zadnjeg punog dana ({d}) svi su launchpadi zajedno imali {vol} prometa."
    else:
        s1 = f"Za zadnji puni dan ({d}) još nema ukupnog prometa launchpada."
    if not a["top"] or a["share"] is None:
        return s1
    s2 = f"Najveći je {_b(sources.label(a['top'][0], a['top'][1]))} s {_b(R.pct(100 * a['share'], 0, sign=False))} prometa u zadnjih 7 dana"
    if a["v7"] and a["p7"]:
        ch = 100 * (a["v7"] / a["p7"] - 1)
        if round(abs(ch)) == 0:
            s2 += "; svi zajedno imali su isti promet kao tjedan prije"
        else:
            s2 += (f"; svi zajedno imali su {_b(R.pct(abs(ch), 0, sign=False))} "
                   + ("više" if ch > 0 else "manje") + " prometa nego tjedan prije")
    return f"{s1} {s2}."


def reasons(a):
    """Two or three reasons in words: the launchpad that moved the most, launchpads' share of all Solana trading, and
    where the numbers come from."""
    out = []
    if a["mover"]:
        slug, name, dv = a["mover"]
        verb = "Najviše je porastao" if dv > 0 else "Najviše je pao"
        out.append(f"{verb} {_b(sources.label(slug, name))}: {_b(R.usd(dv, sign=True))} prometa u zadnjih 7 dana prema "
                   "tjednu prije.")
    if a["whole_share"] is not None:
        out.append(f"Launchpadi su {_b(R.pct(100 * a['whole_share'], 0, sign=False))} cijelog prometa na Solani u "
                   "zadnjih 7 dana.")
    out.append(esc(SOURCE))
    return out


def page(qs, now=None):
    now = now or time.time()
    head = CSS + f"<h1>{esc(H1)}</h1>"
    from ui import marketpub
    if not marketpub.smije("app"):          # 28.12.: the source of the volumes is switched off here (makrosit/izvori.json)
        return TITLE, head + "<div class=empty>Ove brojke trenutačno ne prikazujemo.</div>"
    con = store.ro()
    if con is None:
        return TITLE, head + PUBLIC + EMPTY
    try:
        day = last_day(con)
        if not day:
            return TITLE, head + PUBLIC + EMPTY
        a = odgovor(con, day)
        body = [head, f'<p class="mk-ans">{answer_html(a, now)}</p>',
                '<ul class="mk-why">' + "".join(f"<li>{w}</li>" for w in reasons(a)) + "</ul>"]
        last = "Jučer" if _yesterday(day, now) else "Zadnji dan"
        cols = ["Platforma", (last, "n"), ("7 dana", "n"), ("Promjena 7d", "n"), ("Udio", "n"), "30 dana"]
        body.append("<h2>Po launchpadu</h2>" + table(cols, _platforms(con, "launchpad", day, a["v7"]))
                    + f"<p class=mut>{esc(TABLE_HINT)}</p>")
        body.append(_nakon_bondanja(now))
        body.append("<h2>Trend (indeks, prvi dan = 100)</h2>" + tdesc(
            "Volumen launchpada i cijelog Solana DEX-a kao zbroj zadnjih 7 dana, i cijena SOL, sve preračunato da prvi dan bude 100, "
            "pa se vidi tko raste brže. Prijeđi mišem preko dana za prave brojeve.") + _chart(con, day))
        body.append(PUBLIC)
        body.append(f'<details class="mk-more"><summary>{esc(MORE)}</summary>')
        body.append(_more(con, day, cols, now))
        body.append("</details>")
        return TITLE, "".join(body)
    finally:
        con.close()


def _nakon_bondanja(now):
    """22.12.: what happens to tokens after bonding, from the graduation tracker (ui/bondanjeui); "" without its data."""
    try:
        from ui import bondanjeui
        return bondanjeui.trziste_html(now)
    except Exception as e:  # noqa: BLE001 - the page never breaks over this section
        print(f"bondanje: {type(e).__name__}: {e}"[:200])
        return ""


def _more(con, day, cols, now):
    """What the old "Tržište" page showed besides launchpads: the regime, the hypothesis, terminals, DEX-ovi, by day
    and our demo trades per regime."""
    r = regime.current(con)
    h = regime.hypothesis(con)
    snap = con.execute("SELECT MAX(ts) FROM snap").fetchone()[0]     # only the time of the last check, never a volume
    body = []
    if r:
        f = r["features"]
        stats = [
            (f'{badge(r["label"].upper(), LEVEL.get(r["label"], ""))} {r["score"]:.0f}/100', "režim tržišta " + tip(REGIME_TIP)),
            (usd(f["launchpad_7d"])[0] + f' <small>{_pct(f["launchpad_growth7d"])[0]}</small>', "launchpadi zadnjih 7 dana (vs tjedan prije)"),
            (usd(f["dex_7d"])[0] + f' <small>{_pct(f["dex_growth7d"])[0]}</small>', "cijeli Solana DEX zadnjih 7 dana"),
            (usd(f["terminal_7d"])[0] + f' <small>{_pct(f["terminal_growth7d"])[0]}</small>' if f.get("terminal_7d") else "–",
             "trading terminali i botovi 7 dana"),
            (f'{100 * f["launchpad_share"]:.1f}%' if f.get("launchpad_share") else "–", "udio launchpada u Solana DEX volumenu"),
            (f'${f["sol_price"]:.2f} <small>{_pct(f["sol_price_7d"])[0]}</small>' if f.get("sol_price") else "–", "cijena SOL (7 d promjena)"),
        ]
        body.append(f'<p class=mut>Režim za {ts(r["day"], "%d.%m.%Y")[0]} (zadnji puni dan)'
                    + (f', zadnja provjera {ago(snap)[0]}' if snap else "") + "</p>")
        body.append('<div class=grid>' + "".join(f'<div class=stat><div class=v>{v}</div><div class=l>{lb}</div></div>'
                                                 for v, lb in stats) + "</div>")
        body.append(context_line(con, r, now))
    else:
        body.append('<div class=card>Režim još nije izračunat: treba barem ~100 dana povijesti (skida se pri prvom pokretanju).</div>')
    body.append(f'<h2>Hipoteza: kad raste volumen na Solani, trejda se više shitcoina?</h2><div class=card>{esc(regime.verdict(h))}'
                "<br><span class=mut>Korelacija dnevnih promjena: +1 = uvijek zajedno, 0 = nema pravocrtne veze, −1 = suprotno. "
                "Solana DEX ovdje ne uključuje PumpSwap (to su graduirani pump.fun tokeni), da se trenchevi ne broje dvaput.</span></div>")
    if h:
        hrows = [["Isti dan: Solana DEX ↔ launchpadi", signed(h["same_day"])],
                 ["Solana DEX danas → launchpadi sutra", signed(h["lead1"])],
                 ["Cijena SOL ↔ launchpadi", signed(h["price"])],
                 ["Tjedni smjer isti (rast/pad)", num(None if h["week_agree"] is None else 100 * h["week_agree"], "{:.0f}%")]]
        body.append(tdesc(f"Provjera na zadnjih {h['days']} dana, računa se iznova svaki sat.")
                    + table(["Usporedba", ("Vrijednost", "n")], hrows))
    body.append("<h2>Trading terminali i botovi</h2>" + tdesc(
        "Aplikacije kroz koje trench trejderi kupuju (Axiom, GMGN, Photon, BullX, Trojan…), samo Solana dio. "
        "Taj volumen je već uključen u DEX-ove ispod njih, ovdje je zato što pokazuje koliko je trenchera aktivno.")
                + table(cols, _platforms(con, "terminal", day)))
    body.append("<h2>Najveći Solana DEX-ovi</h2>" + tdesc("Top 15 po volumenu u zadnjih 7 dana, za usporedbu s launchpadima.")
                + table(cols, _platforms(con, "dex", day)[:15]))
    body.append("<h2>Po danu (30 dana)</h2>" + tdesc("Puni UTC dani. Udio = koliki dio cijelog Solana DEX volumena ide kroz launchpade.")
                + table(["Dan", ("Launchpadi", "n"), ("Promjena", "n"), ("Solana DEX", "n"), ("Promjena DEX", "n"),
                         ("Terminali", "n"), ("Udio", "n"), ("SOL", "n"), ("Promjena SOL", "n"), "Režim"], _days(con, day)))
    body.append("<h2>Naši demo tradeovi po režimu</h2>" + tdesc(
        "Zatvoreni demo tradeovi podijeljeni po režimu koji je bio poznat u trenutku kupnje. Ako vruće tržište stvarno pomaže, "
        "win rate i prosječni povrat bi trebali biti viši u redu vruće.")
                + table(["Režim", ("Tradeova", "n"), ("Win", "n"), ("Prosj. povrat", "n"), ("PnL $", "n")], _trades(con),
                        empty="Još nema zatvorenih demo tradeova."))
    return "".join(body)


def context_line(con, r=None, now=None):
    """Audit 4.11. §15: one line, not a new score. Trenchevi režim (its day: "jučer" or the date), BTC 7 d, Fear & Greed
    with attribution. 8.12.: the line no longer says what the macro regime does to the bot (it said demo entries stop
    while BTC falls, which has not been true since 23.11.: demo never stops); the macro sentence itself says it."""
    from market import collect
    try:
        c = collect.context(con) or {}
    except Exception:  # noqa: BLE001 - old market.db without the btc/fng tables
        c = {}
    parts = []
    try:   # 5.11.: BTC/ETH režim (market/makro.py)
        from market import makro
        parts.append(esc(makro.line()))
    except Exception:  # noqa: BLE001
        pass
    if r:
        when = ""
        if r.get("day"):
            when = " (jučer)" if _yesterday(r["day"], now or time.time()) else f" ({_date(r['day'])})"
        parts.append(f"<span>Trenchevi: {esc(r['label'])}{when}</span>")    # its own English entry (label × day word)
    if "btc7" in c:
        parts.append(f"BTC 7 d: {c['btc7']:+.1%}")
    if "fng" in c:
        parts.append(f"Fear &amp; Greed: {c['fng']} ({esc(c.get('fng_label') or '')})")
    if not parts:
        return ""
    return ("<p class=mut style='margin:8px 0'>" + " · ".join(parts) + ". Izvor za Fear &amp; Greed: "
            "<a href='https://alternative.me/crypto/fear-and-greed-index/' rel=noopener>alternative.me</a>.</p>")
