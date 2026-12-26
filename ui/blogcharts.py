"""Charts and small tools inside blog posts, counted from our own databases (3.12.2026., SEO: three posts that Google
crawled but did not index got their own measured visuals, interactive checks and an FAQ).

A post body marks where a piece goes with <!--w:NAME--> (ui/blog.page swaps the markers when the page is built);
NAME is a key of WIDGETS. Every piece returns '' when it has nothing honest to show: no data, too few tokens or calls,
an error. Nothing here is a placeholder or a guess.

Data (refresh(), the nightly job run_web.py daily, after ui/bloglive.refresh; only our own databases, no network):
- volliq     midcap.db snap: every Solana token of our 2M-200M $ universe, its 24 h volume / liquidity at the first
             moment we saw it in the kept window (14 days), and whether its price fell to half or lower within the next
             72 h. One observation per token (no token counted twice).
- tgmix      kol.db calls of Telegram channels ('tg:' handles, frozen since 19.11., kol/tgout.py): posts with a contract
             address by kind (alert-bot templates, calls from channels flagged as bots, calls written by people, other).
- tgout      the same clean-call filter as the public profiles (ui/kolstats.py): Telegram channels against X accounts,
             share higher 1 h after the post, share that fell 90 %+ within 24 h, median 24 h result.
- tgfollow   tg.db follower counts, frozen since 26.12. (tg/pratitelji.pregled): channels on the list by follower size.
Stored in public.db blog_chart (one row per key). Interactive pieces (calculator, checklist, classifier) are plain
inline JS, no library, and work without data; the data only adds measured sentences to them.
"""
import json
import sqlite3
import statistics
import time

from ui.html import esc

# 24 h volume / liquidity bands: (low, high) in multiples; high None = and above.
# 50x: our rug score adds a penalty (rugfilter/score.py); 200x: our safety check warns (topcheck/safety.TURNOVER_H24).
BANDS = ((0, 1), (1, 5), (5, 20), (20, 50), (50, 200), (200, None))
HORIZON_H = 72
DROP = 0.5            # "fell to half or lower"
MIN_BAND = 20         # tokens in a band before its outcome share is shown
MIN_TOKENS = 50       # tokens before the distribution chart is shown
MIN_CALLS = 30        # clean calls per group before the Telegram vs X comparison is shown
MIN_POSTS = 100       # Telegram posts before the post-mix chart is shown
MIN_CHANNELS = 10     # channels before the follower chart is shown
FOLLOW = ((0, 1_000), (1_000, 10_000), (10_000, 50_000), (50_000, 100_000), (100_000, None))
TG_SINCE = "2026-11-19"   # Telegram calls are not measured after this day (kol/tgout.SINCE)

SCHEMA = "CREATE TABLE IF NOT EXISTS blog_chart (key TEXT PRIMARY KEY, ts INTEGER, day TEXT, data TEXT);"


# ---------- counting (the nightly job) ------------------------------------------------------------------------------

def _ro(path):
    import os
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    except sqlite3.Error:
        return None


def band_of(ratio):
    for i, (lo, hi) in enumerate(BANDS):
        if ratio >= lo and (hi is None or ratio < hi):
            return i
    return 0


def measure_volliq(path):
    """{"n", "bands": [[tokens, fell to half], ...], "from", "to", "h"} or None (no file, no table, no token)."""
    con = _ro(path)
    if con is None:
        return None
    try:
        top = con.execute("SELECT MAX(ts) FROM snap").fetchone()[0]
        if not top:
            return None
        cut = int(top) - HORIZON_H * 3600
        bands = [[0, 0] for _ in BANDS]
        first, last, n = None, None, 0
        for tid, t0 in con.execute("SELECT id, MIN(ts) FROM snap GROUP BY id").fetchall():
            if t0 is None or t0 > cut:
                continue
            r = con.execute("SELECT px, liq, v24 FROM snap WHERE id=? AND ts=?", (tid, t0)).fetchone()
            if not r or not r[0] or not r[1] or r[1] <= 0 or r[2] is None or r[2] < 0:
                continue
            lo = con.execute("SELECT MIN(px) FROM snap WHERE id=? AND ts>? AND ts<=? AND px>0",
                             (tid, t0, t0 + HORIZON_H * 3600)).fetchone()[0]
            if lo is None:
                continue
            b = band_of(r[2] / r[1])
            bands[b][0] += 1
            bands[b][1] += lo <= r[0] * DROP
            n += 1
            first = t0 if first is None else min(first, t0)
            last = t0 if last is None else max(last, t0)
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not n:
        return None
    day = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts))  # noqa: E731
    return {"n": n, "bands": bands, "from": day(first), "to": day(last), "h": HORIZON_H}


def measure_tg(path, now=None):
    """({"bot", "botch", "call", "other"} post counts, {"tg": stats, "x": stats}) from kol.db; either may be None."""
    con = _ro(path)
    if con is None:
        return None, None
    now = now or time.time()
    mix, out = None, None
    try:
        try:
            bots = {h for (h,) in con.execute("SELECT handle FROM kols WHERE COALESCE(bot, 0) = 1")}
        except sqlite3.Error:
            bots = set()
        try:
            m = {"bot": 0, "botch": 0, "call": 0, "other": 0}
            for h, kind, c in con.execute("SELECT handle, kind, COUNT(*) FROM calls WHERE handle LIKE 'tg:%' "
                                          "GROUP BY handle, kind"):
                k = "bot" if kind == "bot" else ("botch" if h in bots else "call") if kind == "call" else "other"
                m[k] += c
            mix = m if sum(m.values()) else None
        except sqlite3.Error:
            mix = None
        from ui import kolstats as KS
        q = ",".join("?" * len(KS.BIASED_SOURCES))
        g = {"tg": ([], [], []), "x": ([], [], [])}
        try:
            for h, r1, r24 in con.execute(f"""SELECT handle, r1h, r24h FROM calls WHERE kind = 'call'
                    AND max24 IS NOT NULL AND bad IS NULL AND ts < ? AND COALESCE(pre2h, 0) < 1.0
                    AND COALESCE(source, '') NOT IN ({q}) AND handle NOT LIKE 'w:%'""",
                                          (int(now - KS.PUBLIC_DELAY_S), *KS.BIASED_SOURCES)):
                if h in bots:
                    continue
                up, rug, r = g["tg" if str(h).startswith("tg:") else "x"]
                if r1 is not None:
                    up.append(r1 > 0)
                if r24 is not None:
                    rug.append(r24 <= KS.RUG)
                    r.append(r24)
            out = {}
            for k, (up, rug, r) in g.items():
                if len(r) >= MIN_CALLS and up:
                    out[k] = {"n": len(r), "up1h": sum(up) / len(up), "rug": sum(rug) / len(rug),
                              "med24": statistics.median(r)}
            out = out if len(out) == 2 else None
        except sqlite3.Error:
            out = None
    finally:
        con.close()
    return mix, out


def measure_follow(path=None):
    """{"n", "buckets": [channels per FOLLOW bucket]} from the follower list, or None."""
    try:
        from tg import pratitelji
        rows = pratitelji.pregled(path)
    except Exception:  # noqa: BLE001
        return None
    b = [0] * len(FOLLOW)
    for r in rows:
        n = r.get("pratitelji")
        if n is None:
            continue
        for i, (lo, hi) in enumerate(FOLLOW):
            if n >= lo and (hi is None or n < hi):
                b[i] += 1
                break
    return {"n": sum(b), "buckets": b} if sum(b) else None


def measure():
    """{key: data} of every chart that could be counted (missing keys keep what was stored)."""
    out = {}
    try:
        from veliki import midcap
        out["volliq"] = measure_volliq(midcap.db_path())
    except Exception as e:  # noqa: BLE001
        print(f"blog grafovi: volumen/likvidnost nije izbrojan: {type(e).__name__}: {e}", flush=True)
    try:
        from ui import public
        out["tgmix"], out["tgout"] = measure_tg(public._kol_db())
    except Exception as e:  # noqa: BLE001
        print(f"blog grafovi: Telegram pozivi nisu izbrojani: {type(e).__name__}: {e}", flush=True)
    try:
        from ui import telegrampub
        out["tgfollow"] = measure_follow(telegrampub._path())
    except Exception as e:  # noqa: BLE001
        print(f"blog grafovi: pratitelji nisu izbrojani: {type(e).__name__}: {e}", flush=True)
    return {k: v for k, v in out.items() if v}


def refresh(now=None, measured=None, db=None):
    """Count and store every chart; returns the keys stored. A chart that could not be counted keeps its old row."""
    from ui import sitelog
    ts = int(time.time() if now is None else now)
    cur = measure() if measured is None else measured
    con = sqlite3.connect(db or sitelog.path(), timeout=30)
    try:
        con.executescript(SCHEMA)
        for k, v in cur.items():
            if v:
                con.execute("INSERT INTO blog_chart (key, ts, day, data) VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE "
                            "SET ts=excluded.ts, day=excluded.day, data=excluded.data",
                            (k, ts, sitelog.local_day(ts), json.dumps(v)))
        con.commit()
    finally:
        con.close()
    return sorted(k for k, v in cur.items() if v)


def charts(db=None):
    """{key: {"day", "data"}} of every stored chart ({} before the first job or without the table)."""
    from ui import sitelog
    out = {}
    for k, day, data in sitelog._read("SELECT key, day, data FROM blog_chart", (), db):
        try:
            out[k] = {"day": day, "data": json.loads(data)}
        except (TypeError, ValueError):
            continue
    return out


# ---------- formatting ----------------------------------------------------------------------------------------------

def _num(x, lang):
    s = f"{x:,.0f}"
    return s if lang == "en" else s.replace(",", ".")


def _pct(x, lang, signed=False):
    s = f"{x * 100:+.0f}%" if signed else f"{x * 100:.0f}%"
    return s.replace("-", "−")


def _date(d, lang):
    from ui import blog
    return blog._date(d, lang)


def _band_label(i, lang):
    lo, hi = BANDS[i]
    if hi is None:
        return f"{lo}× +" if lang == "en" else f"{lo}× i više"
    if lo == 0:
        return f"< {hi}×" if lang == "en" else f"ispod {hi}×"
    return f"{lo}–{hi}×"


def _follow_label(i, lang):
    lo, hi = FOLLOW[i]
    k = lambda v: f"{v // 1000}k" if v >= 1000 else str(v)  # noqa: E731
    if hi is None:
        return f"{k(lo)}+"
    if lo == 0:
        return f"< {k(hi)}" if lang == "en" else f"ispod {k(hi)}"
    return f"{k(lo)}–{k(hi)}"


VERDICT = {
    "en": ("Quiet: less volume than liquidity. Little trading, nothing to fake.",
           "Normal for an active meme coin. Still read who is trading.",
           "Hot. Check how many different wallets trade and whether buys and sells mirror each other.",
           "Suspicious. At this turnover bots are usually part of the volume.",
           "Red flag. Above 50× our rug score adds a penalty to the token.",
           "Extreme. Above 200× our safety check warns before any buy."),
    "hr": ("Mirno: manje volumena od likvidnosti. Malo trgovanja, nema se što lažirati.",
           "Normalno za aktivan meme coin. Ipak pogledaj tko trguje.",
           "Vruće. Provjeri koliko različitih novčanika trguje i zrcale li se kupnje i prodaje.",
           "Sumnjivo. Pri ovolikom obrtaju botovi su obično dio volumena.",
           "Crvena zastavica. Iznad 50× naša rug ocjena tokenu dodaje kaznu.",
           "Ekstremno. Iznad 200× naša sigurnosna provjera upozorava prije svake kupnje."),
}

W = {
    "en": dict(
        src="Source: MemeSonar measurements", table="Show as table",
        vl_h="Volume ÷ liquidity of the tokens we track",
        vl_sub="{n} Solana tokens between $2M and $200M market cap, first seen {a} to {b}. Share of tokens in each band "
               "of 24 h volume divided by pool liquidity.",
        vl_cols=("Volume ÷ liquidity", "Tokens", "Share", "Fell to half within 3 days"),
        dr_h="How often the price halved within 3 days, by band",
        dr_sub="Share of tokens whose price fell to half or lower in the {h} hours after we saw that ratio. Bands with "
               "fewer than {m} tokens are left out.",
        dr_all="All tokens",
        c_h="Volume ÷ liquidity calculator", c_sub="Copy the two numbers from DexScreener, Birdeye or Jupiter.",
        c_vol="24 h volume ($)", c_liq="Liquidity ($)", c_ratio="Volume ÷ liquidity", c_band="Band",
        c_stat="Of {n} tokens we tracked in this band, {p} fell to half their price or lower within 3 days "
               "(all tokens: {all}).",
        c_few="Too few tokens in this band in our data for a measured share yet.",
        c_bad="Enter both numbers; liquidity must be above zero.",
        mx_h="What Telegram channels posted with a contract address",
        mx_sub="{n} posts from Telegram call channels, collected until {d}; we stopped collecting Telegram calls then.",
        mx=("Alert-bot templates", "Calls from channels flagged as bots", "Calls written by people",
            "Other (forwards, wallet buys)"),
        mx_cols=("Kind of post", "Posts", "Share"),
        ou_h="Telegram calls against X calls: what the price did next",
        ou_sub="Clean measured calls only (no bots, no late calls, no calls found by searching for winners), "
               "measured until {d}.",
        ou_m=("Higher 1 h later", "Fell 90%+ in 24 h"),
        ou_g=("Telegram channels", "X accounts"), ou_med="Median result 24 h later",
        ou_cols=("", "Clean calls", "Higher 1 h later", "Fell 90%+", "Median 24 h"),
        fo_h="Telegram call channels by number of followers",
        fo_sub="{n} channels on our list, by the last count of their followers. We no longer update it.",
        fo_cols=("Followers", "Channels", "Share"),
    ),
    "hr": dict(
        src="Izvor: MemeSonar mjerenja", table="Prikaži kao tablicu",
        vl_h="Volumen ÷ likvidnost tokena koje pratimo",
        vl_sub="{n} Solana tokena tržišne vrijednosti od 2 M $ do 200 M $, (prvi put viđeni od {a} do {b}). Udio "
               "tokena u svakom rasponu 24-satnog volumena podijeljenog s likvidnošću poola.",
        vl_cols=("Volumen ÷ likvidnost", "Tokena", "Udio", "Pao na pola u 3 dana"),
        dr_h="Koliko je često cijena pala na pola u 3 dana, po rasponu",
        dr_sub="Udio tokena čija je cijena pala na pola ili niže u {h} sati nakon što smo vidjeli taj omjer. Rasponi s "
               "manje od {m} tokena su izostavljeni.",
        dr_all="Svi tokeni",
        c_h="Kalkulator volumen ÷ likvidnost", c_sub="Prepiši dva broja s DexScreenera, Birdeyea ili Jupitera.",
        c_vol="Volumen 24 h ($)", c_liq="Likvidnost ($)", c_ratio="Volumen ÷ likvidnost", c_band="Raspon",
        c_stat="Od {n} tokena koje smo pratili u ovom rasponu, {p} ih je u 3 dana palo na pola cijene ili niže "
               "(svi tokeni: {all}).",
        c_few="U našim podacima još je premalo tokena u ovom rasponu za izmjereni udio.",
        c_bad="Upiši oba broja; likvidnost mora biti veća od nule.",
        mx_h="Što su Telegram kanali objavljivali s adresom ugovora",
        mx_sub="{n} objava Telegram call kanala, prikupljanih do {d}; tada smo prestali prikupljati Telegram pozive.",
        mx=("Predlošci alert botova", "Pozivi kanala označenih kao botovi", "Pozivi koje su napisali ljudi",
            "Ostalo (proslijeđeno, kupnje novčanika)"),
        mx_cols=("Vrsta objave", "Objava", "Udio"),
        ou_h="Telegram pozivi prema pozivima s X-a: što je cijena napravila poslije",
        ou_sub="Samo čisti izmjereni pozivi (bez botova, kasnih poziva i poziva pronađenih traženjem pobjednika), "
               "mjereno do {d}",
        ou_m=("Viša 1 h kasnije", "Pala 90%+ u 24 h"),
        ou_g=("Telegram kanali", "X računi"), ou_med="Medijan rezultata 24 h kasnije",
        ou_cols=("", "Čistih poziva", "Viša 1 h kasnije", "Pala 90%+", "Medijan 24 h"),
        fo_h="Telegram call kanali po broju pratitelja",
        fo_sub="{n} kanala na našem popisu, po zadnjem brojanju pratitelja. Više ga ne osvježavamo.",
        fo_cols=("Pratitelji", "Kanala", "Udio"),
    ),
}

CSS = """
.bsv{margin:28px 0;border:1px solid var(--line);border-radius:18px;padding:18px 20px 14px;background:#fff}
.bsv figcaption{display:flex;flex-direction:column;gap:2px;margin-bottom:10px}.bsv figcaption b{font-size:17px}
.bsv figcaption span{color:var(--mut);font-size:14px;line-height:1.45}
.bsv svg{display:block;width:100%;max-width:480px;height:auto;margin:0 auto;overflow:visible}
.bsv svg *{display:inline}.bsv svg text{fill:var(--fg);font-family:inherit}.bsv svg .zu{fill:var(--mut)}
.bsv svg .zx{stroke:var(--line)}.bsv svg .zk{fill:#2a78d6}.bsv svg .zk.zg{fill:#b8c0cc}
.bsv svg g.zm:hover .zk,.bsv svg g.zm.on .zk{fill:#174f96}.bsv svg g.zm:hover .zk.zg{fill:#8e97a6}
.bsv svg g.zm.on text.zv{font-weight:700}.bsv svg g.zm{outline:0}
.bsv .lg{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13.5px;color:var(--mut);margin:0 0 8px}
.bsv .lg i{display:inline-block;width:12px;height:12px;border-radius:3px;background:#2a78d6;margin-right:6px;
vertical-align:-1px}.bsv .lg i.g{background:#b8c0cc}
.bsv .bvtab{margin-top:8px;font-size:14px}.bsv .tw{overflow-x:auto}
.calc .cv{margin:12px 0 0;font-size:15.5px;line-height:1.5}.calc .cv b{display:block}
.calc .ck{display:grid;gap:8px;margin:12px 0}.calc .ck label{display:flex;gap:10px;align-items:flex-start;
font-weight:500;color:var(--fg);font-size:15px;line-height:1.4;cursor:pointer}
.calc .ck input{width:20px;height:20px;margin:1px 0 0;flex:none;padding:0}
.calc .ck h4{margin:8px 0 0;font-size:14px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em}
.calc .meter{height:10px;border-radius:6px;background:var(--line);overflow:hidden;margin:6px 0 4px}
.calc .meter i{display:block;height:100%;width:0;background:#2a78d6;transition:width .2s}
.calc fieldset{border:0;padding:0;margin:12px 0 0;min-width:0}.calc legend{font-weight:650;font-size:15px;
padding:0;margin-bottom:6px}.calc fieldset label{display:flex;gap:10px;align-items:center;font-weight:500;
color:var(--fg);font-size:15px;margin:6px 0;cursor:pointer}.calc fieldset input{width:18px;height:18px;margin:0;flex:none}
"""


def _table(cols, rows, lang):
    head = "".join(f"<th{' class=n' if i else ''}>{esc(c)}</th>" for i, c in enumerate(cols))
    body = "".join("<tr>" + "".join(f"<td{' class=n' if i else ''}>{esc(str(c))}</td>" for i, c in enumerate(r))
                   + "</tr>" for r in rows)
    return (f"<details class=bvtab><summary>{W[lang]['table']}</summary><div class=tw><table><thead><tr>{head}</tr>"
            f"</thead><tbody>{body}</tbody></table></div></details>")


def _fig(fid, title, sub, svg, table, lang, legend=""):
    return (f"<figure class=bsv id={fid} role=group aria-label=\"{esc(title)}\"><figcaption><b>{esc(title)}</b>"
            f"<span>{esc(sub)}</span></figcaption>{legend}{svg}<div class=bvs>{W[lang]['src']}</div>{table}</figure>")


def columns_svg(items, hl=None, data_attr=""):
    """Vertical columns. items: [(label, value 0..1, value text, tooltip)]. One series, one hue; hl: darker index."""
    w, h, top, base = 360, 220, 26, 180
    n = len(items)
    slot = w / n
    bw = min(44, slot * 0.62)
    vmax = max((v for _, v, _, _ in items), default=0) or 1
    out = [f"<svg viewBox='0 0 {w} {h}' role=img{data_attr}><line class='zx' x1='0' x2='{w}' y1='{base}' y2='{base}'/>"]
    for i, (lab, v, txt, tip) in enumerate(items):
        x = slot * i + (slot - bw) / 2
        bh = max((base - top) * v / vmax, 1.5)
        y = base - bh
        cls = "zm on" if hl == i else "zm"
        out.append(f"<g class='{cls}' data-i={i} tabindex=0><title>{esc(tip)}</title>"
                   f"<rect x='{slot * i:.1f}' y='0' width='{slot:.1f}' height='{h}' fill='transparent'/>"
                   f"<path class=zk d='M{x:.1f},{base} V{y + 4:.1f} Q{x:.1f},{y:.1f} {x + 4:.1f},{y:.1f} "
                   f"H{x + bw - 4:.1f} Q{x + bw:.1f},{y:.1f} {x + bw:.1f},{y + 4:.1f} V{base} Z'/>"
                   f"<text class=zv x={x + bw / 2:.1f} y={y - 7:.1f} text-anchor=middle font-size=14>{esc(txt)}</text>"
                   f"<text class=zu x={x + bw / 2:.1f} y={base + 18} text-anchor=middle font-size=13>{esc(lab)}</text></g>")
    return "".join(out) + "</svg>"


def hbars_svg(rows, vmax=None):
    """Horizontal bars, label above each bar (fits 372 px). rows: [(label, value, value text, tooltip, gray)]."""
    w, step = 320, 48
    vmax = vmax or max((r[1] for r in rows), default=0) or 1
    h = step * len(rows) + 4
    out = [f"<svg viewBox='0 0 {w} {h}' role=img>"]
    for i, (lab, v, txt, tip, gray) in enumerate(rows):
        y = i * step
        bw = max((w - 56) * v / vmax, 2)
        out.append(f"<g class=zm tabindex=0><title>{esc(tip)}</title><rect x='0' y='{y}' width='{w}' height='{step}' "
                   f"fill='transparent'/><text x=0 y={y + 16} font-size=14>{esc(lab)}</text>"
                   f"<path class='zk{' zg' if gray else ''}' d='M0,{y + 21} H{bw - 4:.1f} Q{bw:.1f},{y + 21} "
                   f"{bw:.1f},{y + 25} V{y + 33} Q{bw:.1f},{y + 37} {bw - 4:.1f},{y + 37} H0 Z'/>"
                   f"<text class=zv x={bw + 8:.1f} y={y + 34} font-size=14 font-weight=600>{esc(txt)}</text></g>")
    return "".join(out) + "</svg>"


# ---------- pieces ----------------------------------------------------------------------------------------------------

def _get(key, stored):
    c = (charts() if stored is None else stored).get(key)
    return c["data"] if c else None


def _volliq_ok(d):
    return bool(d) and d.get("n", 0) >= MIN_TOKENS and len(d.get("bands") or ()) == len(BANDS)


def volliq_chart(lang="en", stored=None):
    d = _get("volliq", stored)
    if not _volliq_ok(d):
        return ""
    t, n = W[lang], d["n"]
    items, rows = [], []
    for i, (k, dr) in enumerate(d["bands"]):
        share = k / n
        lab = _band_label(i, lang)
        items.append((lab, share, _pct(share, lang), f"{lab}: {_num(k, lang)} · {_pct(share, lang)}"))
        rows.append((lab, _num(k, lang), _pct(share, lang)))
    sub = t["vl_sub"].format(n=_num(n, lang), a=_date(d["from"], lang), b=_date(d["to"], lang))
    return _fig(f"vl{lang}", t["vl_h"], sub, columns_svg(items, data_attr=f" data-vl={lang}"),
                _table(t["vl_cols"][:3], rows, lang), lang)


def volliq_drop_chart(lang="en", stored=None):
    d = _get("volliq", stored)
    if not _volliq_ok(d):
        return ""
    t = W[lang]
    ok = [(i, k, dr) for i, (k, dr) in enumerate(d["bands"]) if k >= MIN_BAND]
    if len(ok) < 2:
        return ""
    alld = sum(dr for _, dr in d["bands"]) / d["n"]
    rows = [(_band_label(i, lang), dr / k, _pct(dr / k, lang), f"{_band_label(i, lang)}: {dr}/{k}", False)
            for i, k, dr in ok]
    rows.append((t["dr_all"], alld, _pct(alld, lang), f"{t['dr_all']}: {_num(d['n'], lang)}", True))
    tbl = _table((t["vl_cols"][0], t["vl_cols"][1], t["vl_cols"][3]),
                 [(r[0], _num(k, lang), r[2]) for r, (_, k, _) in zip(rows, ok)]
                 + [(t["dr_all"], _num(d["n"], lang), _pct(alld, lang))], lang)
    return _fig(f"dr{lang}", t["dr_h"], t["dr_sub"].format(h=d["h"], m=MIN_BAND), hbars_svg(rows, vmax=1.0), tbl, lang)


def _js(s):
    return json.dumps(s, ensure_ascii=False).replace("</", "<\\/")


def volliq_calc(lang="en", stored=None):
    """The calculator. Bands and verdicts are our rules (always shown); the measured share only with data."""
    from ui.calcs import _in
    t, k = W[lang], "vq" + lang
    d = _get("volliq", stored)
    stats = None
    if _volliq_ok(d):
        stats = {"b": d["bands"], "n": d["n"], "all": sum(dr for _, dr in d["bands"]) / d["n"]}
    labels = [_band_label(i, lang) for i in range(len(BANDS))]
    cfg = {"lo": [b[0] for b in BANDS], "lab": labels, "v": VERDICT[lang], "s": stats, "m": MIN_BAND,
           "stat": t["c_stat"], "few": t["c_few"], "bad": t["c_bad"], "L": lang}
    return (f"<figure class=calc id={k}><figcaption><b>{t['c_h']}</b><span>{t['c_sub']}</span></figcaption>"
            f"<div class=ci>{_in(k + 'v', t['c_vol'], 1200000, '1000')}{_in(k + 'l', t['c_liq'], 150000, '1000')}</div>"
            f"<div class=co><div class=hi><b id={k}r>8×</b><span>{t['c_ratio']}</span></div><div><b id={k}b>5–20×</b>"
            f"<span>{t['c_band']}</span></div></div><p class=cv id={k}o aria-live=polite></p></figure>"
            f"<script>(function(){{var k='{k}',C={_js(cfg)};function $(x){{return document.getElementById(k+x)}}"
            "function nf(v,d){return v.toLocaleString(C.L=='hr'?'hr-HR':'en-US',{maximumFractionDigits:d})}"
            "function pc(v){return nf(v*100,0)+'%'}function u(){var v=parseFloat($('v').value),l=parseFloat($('l').value);"
            "if(!(v>=0)||!(l>0)){$('r').textContent='–';$('b').textContent='–';$('o').textContent=C.bad;mark(-1);return}"
            "var r=v/l,i=0;for(var j=0;j<C.lo.length;j++){if(r>=C.lo[j])i=j}$('r').textContent=nf(r,r<10?1:0)+'×';"
            "$('b').textContent=C.lab[i];var o=document.createElement('b');o.textContent=C.v[i];var s='';"
            "if(C.s){var b=C.s.b[i];s=b[0]>=C.m?C.stat.replace('{n}',nf(b[0],0)).replace('{p}',pc(b[1]/b[0]))"
            ".replace('{all}',pc(C.s.all)):C.few}$('o').textContent='';$('o').appendChild(o);"
            "if(s)$('o').appendChild(document.createTextNode(s));mark(i)}"
            "function mark(i){var g=document.querySelectorAll('svg[data-vl='+C.L+'] g.zm');for(var j=0;j<g.length;j++)"
            "g[j].classList.toggle('on',+g[j].getAttribute('data-i')===i)}"
            "$('v').addEventListener('input',u);$('l').addEventListener('input',u);u()})()</script>")


def tg_mix_chart(lang="en", stored=None):
    d = _get("tgmix", stored)
    n = sum((d or {}).get(k, 0) for k in ("bot", "botch", "call", "other"))
    if not d or n < MIN_POSTS:
        return ""
    t = W[lang]
    keys = ("bot", "botch", "call", "other")
    rows = [(lab, d.get(k, 0) / n, _pct(d.get(k, 0) / n, lang), f"{lab}: {_num(d.get(k, 0), lang)}", k != "bot")
            for k, lab in zip(keys, t["mx"])]
    tbl = _table(t["mx_cols"], [(lab, _num(d.get(k, 0), lang), _pct(d.get(k, 0) / n, lang))
                                for k, lab in zip(keys, t["mx"])], lang)
    return _fig(f"mx{lang}", t["mx_h"], t["mx_sub"].format(n=_num(n, lang), d=_date(TG_SINCE, lang)),
                hbars_svg(rows), tbl, lang)


def tg_outcome_chart(lang="en", stored=None):
    d = _get("tgout", stored)
    if not d or any((d.get(g) or {}).get("n", 0) < MIN_CALLS for g in ("tg", "x")):
        return ""
    t = W[lang]
    rows = []
    for mi, key in enumerate(("up1h", "rug")):
        for gi, g in enumerate(("tg", "x")):
            v = d[g][key]
            rows.append((f"{t['ou_m'][mi]} · {t['ou_g'][gi]}", v, _pct(v, lang),
                         f"{t['ou_g'][gi]}: {_pct(v, lang)} ({_num(d[g]['n'], lang)})", gi == 1))
    legend = (f"<div class=lg><span><i></i>{esc(t['ou_g'][0])}</span><span><i class=g></i>{esc(t['ou_g'][1])}</span>"
              f"<span>{esc(t['ou_med'])}: {esc(_pct(d['tg']['med24'], lang, True))} / "
              f"{esc(_pct(d['x']['med24'], lang, True))}</span></div>")
    tbl = _table(t["ou_cols"], [(t["ou_g"][i], _num(d[g]["n"], lang), _pct(d[g]["up1h"], lang),
                                 _pct(d[g]["rug"], lang), _pct(d[g]["med24"], lang, True))
                                for i, g in enumerate(("tg", "x"))], lang)
    return _fig(f"ou{lang}", t["ou_h"], t["ou_sub"].format(d=_date(TG_SINCE, lang)), hbars_svg(rows, vmax=1.0), tbl,
                lang, legend)


def tg_follow_chart(lang="en", stored=None):
    c = (charts() if stored is None else stored).get("tgfollow")
    d = c["data"] if c else None
    if not d or d.get("n", 0) < MIN_CHANNELS or len(d.get("buckets") or ()) != len(FOLLOW):
        return ""
    t, n = W[lang], d["n"]
    items = [(_follow_label(i, lang), k / n, _pct(k / n, lang), f"{_follow_label(i, lang)}: {_num(k, lang)}")
             for i, k in enumerate(d["buckets"])]
    tbl = _table(t["fo_cols"], [(_follow_label(i, lang), _num(k, lang), _pct(k / n, lang))
                                for i, k in enumerate(d["buckets"])], lang)
    return _fig(f"fo{lang}", t["fo_h"], t["fo_sub"].format(n=_num(n, lang), d=_date(c["day"], lang)),
                columns_svg(items), tbl, lang)


CHECK = {
    "en": dict(h="Is this Telegram channel worth following? Score it in one minute",
               sub="Tick what is true for the channel. Nothing is sent anywhere.",
               good_h="Good signs", bad_h="Red flags",
               good=("It posts at most a handful of calls a day (5 or fewer).",
                     "Every call says why: a narrative, a chart, a known developer.",
                     "It shows losing calls too, not only screenshots of winners.",
                     "Its calls come before the move, not after the price already doubled.",
                     "Its record covers two separate months or more and you can check it yourself."),
               bad=("The same template text for every token (a bot).",
                    "A paid VIP group, guaranteed returns or a set time to buy (\"pump at 18:00\").",
                    "The admin or a 'support' account writes to you first.",
                    "More than 20 posts with a contract address a day."),
               v=("Avoid it. These are the marks of a pump group or a bot feed.",
                  "Treat it as a token list, not advice. Check every token before you buy.",
                  "Worth tracking on paper for a month before you put money on its calls.",
                  "Rare. Write down its next 10 calls and compare them with the 29% figure in this post."),
               score="Score"),
    "hr": dict(h="Vrijedi li ovaj Telegram kanal pratiti? Ocijeni ga u minuti",
               sub="Označi što vrijedi za kanal. Ništa se nikamo ne šalje.",
               good_h="Dobri znakovi", bad_h="Crvene zastavice",
               good=("Objavljuje najviše nekoliko poziva dnevno (5 ili manje).",
                     "Svaki poziv kaže zašto: narativ, graf, poznati developer.",
                     "Pokazuje i gubitničke pozive, ne samo screenshotove pobjednika.",
                     "Pozivi dolaze prije pomaka, ne nakon što se cijena već udvostručila.",
                     "Povijest pokriva dva odvojena mjeseca ili više i možeš je sam provjeriti."),
               bad=("Isti predložak teksta za svaki token (bot).",
                    "Plaćena VIP grupa, zajamčen prinos ili zadano vrijeme kupnje (\"pump u 18:00\").",
                    "Admin ili 'podrška' ti se prvi javlja u poruci.",
                    "Više od 20 objava s adresom ugovora dnevno."),
               v=("Izbjegavaj. To su znakovi pump grupe ili bot feeda.",
                  "Gledaj ga kao popis tokena, ne kao savjet. Provjeri svaki token prije kupnje.",
                  "Vrijedi ga mjesec dana pratiti na papiru prije nego uložiš novac na njegove pozive.",
                  "Rijetkost. Zapiši njegovih sljedećih 10 poziva i usporedi ih s brojkom od 29% iz ovog teksta."),
               score="Ocjena"),
}


def tg_checklist(lang="en", stored=None):
    t, k = CHECK[lang], "tc" + lang
    box = lambda i, txt, bad: (f"<label><input type=checkbox id={k}{'b' if bad else 'g'}{i}"  # noqa: E731
                               f" data-w={-3 if bad else 1}>{esc(txt)}</label>")
    good = "".join(box(i, x, False) for i, x in enumerate(t["good"]))
    bad = "".join(box(i, x, True) for i, x in enumerate(t["bad"]))
    return (f"<figure class=calc id={k}><figcaption><b>{esc(t['h'])}</b><span>{esc(t['sub'])}</span></figcaption>"
            f"<div class=ck><h4>{t['good_h']}</h4>{good}<h4>{t['bad_h']}</h4>{bad}</div>"
            f"<div class=meter><i id={k}m></i></div><p class=cv id={k}o aria-live=polite></p></figure>"
            f"<script>(function(){{var k='{k}',V={_js(list(t['v']))},S={_js(t['score'])};"
            "var bx=document.querySelectorAll('#'+k+' input');function u(){var g=0,b=0;for(var i=0;i<bx.length;i++){"
            "if(bx[i].checked){if(+bx[i].getAttribute('data-w')<0)b++;else g++}}var v=b?0:(g<=2?1:(g<=4?2:3));"
            f"document.getElementById(k+'m').style.width=(b?4:g*20)+'%';var o=document.getElementById(k+'o');"
            "o.textContent='';var e=document.createElement('b');e.textContent=S+': '+(b?'−'+b*3:g)+' / 5';"
            "o.appendChild(e);o.appendChild(document.createTextNode(V[v]))}for(var i=0;i<bx.length;i++)"
            "bx[i].addEventListener('change',u);u()})()</script>")


KIND = {
    "en": dict(h="Which kind of memecoin group is it?", sub="Answer three questions about one day of its posts.",
               q=(("How many posts with a contract address a day?", ("5 or fewer", "6 to 20", "More than 20")),
                  ("What does a post look like?", ("A reason in the author's own words", "\"Wallet X bought Y\"",
                                                   "The same template every time")),
                  ("What triggers a post?", ("Someone picks a token", "A tracked wallet trades",
                                             "Every launch, graduation or paid listing"))),
               r=("Signal channel. A person chooses the tokens, so a hit rate applies: count its calls for a month "
                  "before you trust it.",
                  "Whale or wallet channel. It is as good as the wallet list behind it, and the buy is usually "
                  "minutes old when you read it.",
                  "Sniper or alert feed. A list of new tokens, not calls: its hit rate is that of a random token.",
                  "Mixed. It relays bots and adds a few own picks. Score only the posts a person wrote."),
               pick="Pick one answer per question."),
    "hr": dict(h="Koja je ovo vrsta memecoin grupe?", sub="Odgovori na tri pitanja o jednom danu njezinih objava.",
               q=(("Koliko objava s adresom ugovora dnevno?", ("5 ili manje", "6 do 20", "Više od 20")),
                  ("Kako izgleda objava?", ("Razlog autorovim riječima", "\"Novčanik X kupio je Y\"",
                                            "Svaki put isti predložak")),
                  ("Što pokreće objavu?", ("Netko odabere token", "Praćeni novčanik trguje",
                                           "Svako lansiranje, diploma ili plaćeni listing"))),
               r=("Signal kanal. Tokene bira čovjek, pa ima smisla stopa pogodaka: broji njegove pozive mjesec dana "
                  "prije nego mu vjeruješ.",
                  "Whale ili wallet kanal. Dobar je koliko i popis novčanika iza njega, a kupnja je obično stara "
                  "nekoliko minuta kad je pročitaš.",
                  "Sniper ili alert feed. Popis novih tokena, ne pozivi: stopa pogodaka mu je kao za nasumičan token.",
                  "Mješovit. Prenosi botove i doda pokoji svoj izbor. Ocjenjuj samo objave koje je napisao čovjek."),
               pick="Odaberi jedan odgovor po pitanju."),
}


def tg_classifier(lang="en", stored=None):
    t, k = KIND[lang], "tk" + lang
    sets = "".join(f"<fieldset><legend>{esc(q)}</legend>"
                   + "".join(f"<label><input type=radio name={k}{qi} value={ai}>{esc(a)}</label>"
                             for ai, a in enumerate(ans)) + "</fieldset>"
                   for qi, (q, ans) in enumerate(t["q"]))
    return (f"<figure class=calc id={k}><figcaption><b>{esc(t['h'])}</b><span>{esc(t['sub'])}</span></figcaption>"
            f"{sets}<p class=cv id={k}o aria-live=polite>{esc(t['pick'])}</p></figure>"
            f"<script>(function(){{var k='{k}',R={_js(list(t['r']))},P={_js(t['pick'])};function u(){{var a=[];"
            "for(var q=0;q<3;q++){var c=document.querySelector('input[name='+k+q+']:checked');a.push(c?+c.value:-1)}"
            "var o=document.getElementById(k+'o');if(a.indexOf(-1)>=0){o.textContent=P;return}"
            "var r=3;if(a[1]==a[2]){r=(a[1]==0&&a[0]==2)?3:a[1]}else if(a[0]==2&&(a[1]==2||a[2]==2)){r=2}"
            "o.textContent=R[r]}var x=document.querySelectorAll('#'+k+' input');for(var i=0;i<x.length;i++)"
            "x[i].addEventListener('change',u)})()</script>")


WIDGETS = {"volliq_chart": volliq_chart, "volliq_drop": volliq_drop_chart, "volliq_calc": volliq_calc,
           "tg_mix": tg_mix_chart, "tg_outcome": tg_outcome_chart, "tg_follow": tg_follow_chart,
           "tg_check": tg_checklist, "tg_kind": tg_classifier}

# 5.12.2026: the quantum-resistant crypto guide's tables and tools (hand-checked facts, not measured; ui/blogquantum.py)
from ui import blogquantum as _bq  # noqa: E402

WIDGETS.update(_bq.WIDGETS)
CSS += _bq.CSS


def fill(body, lang="en", stored=None):
    """Swap every <!--w:NAME--> marker in a post body for its piece ('' when it has nothing to show)."""
    import re
    if "<!--w:" not in body:
        return body
    if stored is None:
        try:
            stored = charts()
        except Exception:  # noqa: BLE001
            stored = {}

    def sub(m):
        f = WIDGETS.get(m.group(1))
        if not f:
            return ""
        try:
            return f(lang, stored)
        except Exception as e:  # noqa: BLE001 - the post itself must always render
            print(f"blog: dio {m.group(1)} nije prikazan: {type(e).__name__}: {e}", flush=True)
            return ""
    return re.sub(r"<!--w:([a-z_]+)-->", sub, body)
