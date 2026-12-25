"""The fresh first screen of /pregled (1.12., vlasnik: "Kad uđeš u MemeSonar prvo je popis novčanika i piše zadnja
aktivnost prije 7 dana. Kako je to relevantno na prvom ekranu? Pokaži nešto svježe, zanimljivo, korisno.").

Top to bottom, every block from data our jobs already stored (no network, every database read-only and optional):

  upravo_sada()   "Upravo sada": buys of the last WINDOW_BUYS_S by the wallets on our webhook (hype.db chain_trades,
                  ts index), grouped per token; the wallets are named by what we know of them: the groups that bought
                  before past pumps (insajderi.db i2_pp / i2_bundle) and the persons (osobe.db os_member, os_persons).
                  A token is listed when such a group or person bought it, or 2+ distinct watched owners did.
  pozivi()        fresh influencer calls (kol.db calls, ts index, the last WINDOW_CALLS_S) on tokens worth 30k $+ now
                  (ui/midcaplist.split_calls: tracked midcaps first), with the move since the call (market cap now vs
                  at the call) and the caller's measured share of calls in plus a day later (ui/kolsummary).
  micu_se()       tracked midcaps of 2 M $+ moving most in 1 h / 24 h (midcap.db newest snap per token, already read by
                  midcaplist.load for "Skočili nedavno") with the reason we follow them; BNB Chain pumps of the last day
                  (bnb.db bnb_events) as a small second row.
  tocnost_line()  one line of the night's accuracy table (tocnost.db), only scores with enough checked cases.
  free_line()     the free tool and the plans: class plan-free, stripped server-side for every role but the basic one.

Each block carries its freshness ("prije 4 min") and the newest item's time (data-newest): a block with nothing newer
than its window is not rendered, and the browser hides it if a cached copy of the page outlives the window (JS below).
Results and plain reasons only: no weights, thresholds, formulas or internal service names in the text.
"""
import json
import os
import sqlite3
import time
from urllib.parse import quote

from ui import redak as R

H = 3600
WINDOW_BUYS_S = 6 * H
WINDOW_CALLS_S = 24 * H
WINDOW_MOVE_S = 2 * H          # a midcap snap older than this is not "now"
WINDOW_BNB_S = 24 * H
TOCNOST_MAX_AGE_S = 3 * 86400
RULE_MCAP = 30_000             # CLAUDE.md: tokens under 30k $ are not analysed
TIER_LO = 2e6
N_BUYS, N_CALLS, N_MOVE, N_BNB = 6, 5, 6, 3
N_OPEN = 3                     # rows of each open block; the rest is folded (first_screen)
VERDICT_DAYS = 14
SHOWN_CLS = ("prije_pumpe", "kandidat")
DISCLAIMER = "Podaci, ne financijski savjet."

# the discovery source of a tracked midcap, in plain words (never the service's name)
SRC_HR = (("gt_trend", "u trendu na tržištu"), ("jup", "među najtrgovanijima"), ("dex_boost_top", "promoviran na tržištu"),
          ("dex_boost", "promoviran na tržištu"), ("dex_cto", "zajednica preuzela projekt"),
          ("dex_profile", "projekt objavio profil"), ("veliki", "na popisu velikih tokena"),
          ("dugo", "dugoročno praćen"))


# ---------- paths and small helpers ----------------------------------------------------------------------------------

def paths(**over):
    """Every database read here, by the owning modules' own rules; tests pass their own."""
    from ui import midcaplist
    p = dict(midcaplist.paths())
    for key, fn in (("hype", lambda: os.environ.get("HYPE_DB") or __import__("live.store", fromlist=["x"]).HYPE_DB),
                    ("osobe", lambda: __import__("osobe.store", fromlist=["x"]).db_path()),
                    ("bnb", lambda: __import__("bnb.store", fromlist=["x"]).db_path()),
                    ("tocnost", lambda: __import__("ui.tocnost", fromlist=["x"]).db_path())):
        try:
            p[key] = fn()
        except Exception:  # noqa: BLE001
            p[key] = None
    p.update({k: v for k, v in over.items() if v is not None or k in p})
    return p


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _q(con, sql, args=()):
    if con is None:
        return []
    try:
        return con.execute(sql, args).fetchall()
    except sqlite3.Error:
        return []


def _chunks(xs, n=400):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]


def _in(xs):
    return ",".join("?" * len(xs))


def _plural(n, one, few, many):
    n = abs(int(n or 0))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def ago_html(ts, now):
    """"prije 4 min" that the browser keeps counting (AGE_JS)."""
    return f'<span class=pg-ago data-ts="{int(ts)}">{R.h(R.ago(ts, now))}</span>'


def symbols(mints, p):
    """{mint: symbol} from midcap.db, tokenstranice.db and kol.db tokens (the first that knows it)."""
    ms = [m for m in dict.fromkeys(mints) if m]
    out = {}
    for key, sql in (("midcap", "SELECT mint, symbol FROM tokens WHERE mint IN ({})"),
                     ("tokenstranice", "SELECT mint, symbol FROM pages WHERE mint IN ({})"),
                     ("kol", "SELECT token, symbol FROM tokens WHERE token IN ({})")):
        rest = [m for m in ms if m not in out]
        if not rest:
            break
        con = _ro(p.get(key))
        try:
            for part in _chunks(rest):
                for m, s in _q(con, sql.format(_in(part)), part):
                    if s and m not in out:
                        out[m] = s
        finally:
            if con is not None:
                con.close()
    return out


def _short(m):
    m = str(m or "")
    return m if len(m) <= 10 else f"{m[:4]}…{m[-4:]}"


# ---------- 1. Upravo sada: fresh buys of the watched wallets ----------------------------------------------------------

def _owners(p, wallets):
    """{wallet: (kind, gid, label_n)} for the wallets of the groups that bought before pumps and the bundles; kind is
    "skupina" (confirmed), "kandidat" or "bundle"; label_n = how many pumps the group bought before."""
    out = {}
    if not wallets:
        return out
    con = _ro(p.get("insajderi"))
    if con is None:
        return out
    try:
        rows = _q(con, f"SELECT owner, members, cls, confirmed_ts, COALESCE(n_pumps15, 0) + COALESCE(n_pumps2, 0) "
                       f"FROM i2_pp WHERE cls IN ({_in(SHOWN_CLS)})", SHOWN_CLS)
        for owner, mem, cls, conf, npumps in rows:
            try:
                ms = json.loads(mem or "[]")
            except (ValueError, TypeError):
                continue
            kind = "skupina" if cls == "prije_pumpe" and conf else "kandidat"
            for w in ms if isinstance(ms, list) else ():
                if w in wallets and (w not in out or out[w][0] != "skupina"):
                    out[w] = (kind, owner, int(npumps or 0))
        for bid, mem, npumps in _q(con, "SELECT bid, members, COALESCE(n_pumps, 0) FROM i2_bundle"):
            try:
                ms = json.loads(mem or "[]")
            except (ValueError, TypeError):
                continue
            for w in ms if isinstance(ms, list) else ():
                if w in wallets and w not in out:
                    out[w] = ("bundle", bid, int(npumps or 0))
    finally:
        con.close()
    return out


def _persons(p, wallets):
    """{wallet: (pid, nickname)} from osobe.db for the given wallets."""
    out = {}
    con = _ro(p.get("osobe"))
    if con is None or not wallets:
        if con is not None:
            con.close()
        return out
    try:
        pids = {}
        for part in _chunks(wallets):
            for w, pid in _q(con, f"SELECT wallet, pid FROM os_member WHERE wallet IN ({_in(part)})", part):
                pids[w] = pid
        names = {}
        ps = sorted(set(pids.values()))
        for part in _chunks(ps):
            for pid, nick in _q(con, f"SELECT pid, nickname FROM os_persons WHERE pid IN ({_in(part)})", part):
                names[pid] = nick
        for w, pid in pids.items():
            out[w] = (pid, names.get(pid))
    finally:
        con.close()
    return out


def upravo_sada(now=None, p=None, window_s=WINDOW_BUYS_S, n=N_BUYS, activity=None):
    """[{mint, symbol, mcap, last_ts, first_ts, n_wallets, n_owners, n_groups, max_pumps, persons, kinds}] best first:
    tokens a group that bought before pumps (or a person) bought first, then by distinct owners, then the newest."""
    from ui import midcaplist
    now = int(now or time.time())
    p = p or paths()
    con = _ro(p.get("hype"))
    rows = _q(con, "SELECT mint, wallet, MIN(ts), MAX(ts) FROM chain_trades WHERE ts >= ? AND side = 'buy' "
                   "GROUP BY mint, wallet", (now - int(window_s),))
    if con is not None:
        con.close()
    rows = [r for r in rows if r[0] and r[1] and (r[3] or 0) <= now + 60]
    if not rows:
        return []
    wallets = {r[1] for r in rows}
    own = _owners(p, wallets)
    per = _persons(p, wallets)
    toks = {}
    for mint, w, t0, t1 in rows:
        t = toks.setdefault(mint, {"mint": mint, "wallets": set(), "owners": set(), "groups": set(), "persons": {},
                                   "kinds": set(), "max_pumps": 0, "first_ts": t0, "last_ts": t1})
        t["wallets"].add(w)
        t["first_ts"], t["last_ts"] = min(t["first_ts"], t0), max(t["last_ts"], t1)
        o = own.get(w)
        pr = per.get(w)
        if pr:
            t["persons"][pr[0]] = pr[1]
            t["owners"].add("p:" + str(pr[0]))
        elif o:
            t["owners"].add("g:" + str(o[1]))
        else:
            t["owners"].add("w:" + w)
        if o:
            if activity is not None and t1 > activity.get(o[1], 0):
                activity[o[1]] = t1        # the wallet card's "last activity" moves forward with it
            t["groups"].add(o[1])
            t["kinds"].add(o[0])
            t["max_pumps"] = max(t["max_pumps"], o[2])
    keep = [t for t in toks.values() if t["groups"] or t["persons"] or len(t["owners"]) >= 2]
    skr = _skriveni([t["mint"] for t in keep], p, now)
    keep = [t for t in keep if t["mint"] not in skr]
    if not keep:
        return []
    mc = midcaplist.mcap_now([t["mint"] for t in keep], now, p)
    syms = symbols([t["mint"] for t in keep], p)
    out = []
    for t in keep:
        m = mc.get(t["mint"])
        if m and m[0] < RULE_MCAP:
            continue                       # known to be under 30k $: never on the first screen
        if not m and not (t["kinds"] & {"skupina", "bundle"}):
            continue                       # unknown market cap: only when a proven group bought it
        out.append({"mint": t["mint"], "symbol": syms.get(t["mint"]), "mcap": m[0] if m else None,
                    "tracked": bool(m and m[1]), "last_ts": t["last_ts"], "first_ts": t["first_ts"],
                    "n_wallets": len(t["wallets"]), "n_owners": len(t["owners"]), "n_groups": len(t["groups"]),
                    "max_pumps": t["max_pumps"], "kinds": sorted(t["kinds"]),
                    "persons": [nm for nm in t["persons"].values() if nm][:2], "n_persons": len(t["persons"])})
    out.sort(key=lambda x: (-(x["n_groups"] + x["n_persons"]), -x["n_owners"], -x["last_ts"], x["mint"]))
    return _zapis_mcap(out[:n], now)


def _skriveni(mints, p, now):
    """23.12. (vlasnik: only checked, healthy tokens): the ones no list may show (kvaliteta/zdravlje.skriveni: the
    quality gate, staged trading, or not checked yet). {} before the rule's first pass or on any error."""
    try:
        from kvaliteta import zdravlje
        return zdravlje.skriveni(mints, (p or {}).get("midcap"), now)
    except Exception:  # noqa: BLE001
        return {}


def _zapis_mcap(items, now=None, zmap=None):
    """8.12. (zapis/, prijedlog 10 korak 3): the market cap a row prints is the one its token page prints (the stored
    record while fresh, tokenstranice.podaci.list_view); a value that is only the fully diluted one is marked. Which
    tokens are on the screen and their order stay on the reading above (the 30k rule, mcap_now). Without the record,
    or on any error, the rows are as before. zmap: test seam ({mint: record})."""
    if not items:
        return items
    try:
        from tokenstranice import podaci
        if zmap is None:
            zmap = podaci.zapisi_of([b["mint"] for b in items], now)
        upd = []
        for b in items:
            z = (zmap or {}).get(b["mint"])
            if z:
                v = podaci.list_view(z, mcap=b.get("mcap"), src="dex")
                upd.append((b, v["mcap"], v["fdv_only"]))
    except Exception:  # noqa: BLE001 - all or nothing
        return items
    for b, mc, fd in upd:
        b["mcap"], b["fdv_only"] = mc, fd
    return items


def _usd_mark(mc, fdv=False):
    """A market cap in dollars; a value that is only the fully diluted one carries the "FDV" mark and what it means."""
    if fdv and mc:
        from ui.tokens import FDV_TITLE
        return R.raw(f'{R.h(R.usd(mc))} <span class=mut title="{R.h(FDV_TITLE)}">FDV</span>')
    return R.usd(mc)


def _mcap_cell(b):
    """The value cell of an "Upravo sada" row: the market cap, the fully diluted value with its mark, or "MC nepoznat"."""
    return _usd_mark(b["mcap"], b.get("fdv_only")) if b.get("mcap") else "MC nepoznat"


def _buy_reason(b):
    bits = []
    ng = b["n_groups"]
    if ng:
        what = "skupina" if "skupina" in b["kinds"] or "bundle" in b["kinds"] else "kandidat"
        if what == "skupina":
            mp = b["max_pumps"]
            bits.append(f"{ng} {_plural(ng, 'skupina koja kupuje', 'skupine koje kupuju', 'skupina koje kupuju')} "
                        "prije skoka" + (f" (do {mp} {_plural(mp, 'skoka', 'skoka', 'skokova')})" if mp else ""))
        else:
            bits.append(f"{ng} {_plural(ng, 'skupina', 'skupine', 'skupina')} u provjeri")
    if b["persons"]:
        bits.append(R.raw("osoba " + ", ".join(f'<span translate=no>„{R.h(x)}”</span>' for x in b["persons"])))
    elif b["n_persons"]:
        bits.append(f"{b['n_persons']} {_plural(b['n_persons'], 'osoba', 'osobe', 'osoba')}")
    nw = b["n_wallets"]
    bits.append(f"{nw} {_plural(nw, 'praćeni novčanik', 'praćena novčanika', 'praćenih novčanika')}")
    return _spans(bits)


def _spans(bits):
    """Each phrase its own <span>: one dictionary entry per phrase, not per combination (ui/i18n)."""
    return R.raw(" · ".join(f"<span>{R.h(b)}</span>" for b in bits))


def upravo_html(items, now, jos=False):
    if not items:
        return ""
    newest = max(b["last_ts"] for b in items)
    from ui import novgraf
    from imenik import citaj      # 25.12.: the tokens our own lists hold no name for
    imena = citaj.simboli([b["mint"] for b in items if not b["symbol"]])
    rows = []
    for b in items:
        sym = b["symbol"] or imena.get(b["mint"]) or _short(b["mint"])
        rows.append(R.row(R.raw(f'<span translate=no{novgraf.opis(b["mint"], sym)}>{R.h(sym)}</span>'), reason=_buy_reason(b),
                          value=_mcap_cell(b),
                          sub=R.raw(ago_html(b["last_ts"], now)), href=f"/token/{quote(b['mint'])}"))
    if jos:
        return _block("Još kupnji praćenih novčanika", "Kupnje praćenih novčanika, zadnjih 6 h", "najnovija", newest,
                      WINDOW_BUYS_S, now, R.rows(rows), "pg-sada-jos")
    return _block("Upravo sada", "Kupnje praćenih novčanika, zadnjih 6 h", "najnovija", newest, WINDOW_BUYS_S, now, R.rows(rows),
                  "pg-sada", "Svi novčanici", "/wallets")


# ---------- 2. fresh influencer calls ----------------------------------------------------------------------------------

def pozivi(now=None, p=None, stats=None, window_s=WINDOW_CALLS_S, n=N_CALLS):
    """[{handle, mint, symbol, ts, mcap0, mcap, move, r1h, hits, n24, word}] newest first: the first call per account
    and token in the window, on tokens worth 30k $+ now (tracked midcaps first); alert bots and paid shillers left out."""
    from ui import midcaplist
    now = int(now or time.time())
    p = p or paths()
    con = _ro(p.get("kol"))
    rows = _q(con, "SELECT handle, token, ts, mcap0, r1h, symbol FROM calls WHERE ts >= ? AND kind = 'call' "
                   "AND handle NOT LIKE 'tg:%' ORDER BY ts", (now - int(window_s),))
    if con is not None:
        con.close()
    first = {}
    for h, tok, ts, mc0, r1h, sym in rows:
        if h and tok and (ts or 0) <= now + 60:
            first.setdefault((h, tok), {"handle": h, "mint": tok, "ts": ts, "mcap0": mc0, "r1h": r1h, "symbol": sym})
    if not first:
        return []
    try:
        from ui import pocetna
        _sc, skip = pocetna._kol_meta({k[0] for k in first})
    except Exception:  # noqa: BLE001
        skip = set()
    items = [c for c in first.values() if c["handle"].lower() not in skip]
    skr = _skriveni([c["mint"] for c in items], p, now)
    items = [c for c in items if c["mint"] not in skr]
    mc = midcaplist.mcap_now([c["mint"] for c in items], now, p)
    shown, _hidden = midcaplist.split_calls(items, lambda c: c["mint"], now, mc, p)
    if stats is None:
        try:
            from ui import kolsummary
            stats = kolsummary.verdict_stats(VERDICT_DAYS) or {}
        except Exception:  # noqa: BLE001
            stats = {}
    syms = symbols([c["mint"] for c in shown if not c.get("symbol")], p)
    out = []
    for c in shown:
        m = mc.get(c["mint"])
        c["mcap"] = m[0] if m else None
        c["tracked"] = bool(m and m[1])
        c["move"] = (c["mcap"] / c["mcap0"] - 1) if c["mcap"] and c["mcap0"] else None
        st = stats.get(c["handle"]) or {}
        c["n24"], c["hits"], c["word"] = int(st.get("n24") or 0), int(st.get("plus24") or 0), st.get("word")
        c["symbol"] = c.get("symbol") or syms.get(c["mint"])
        out.append(c)
    out.sort(key=lambda c: (-c["ts"], c["handle"]))
    return out[:n]


def _call_reason(c):
    from ui import pocetna
    who = R.raw(f'<span translate=no>{R.h(pocetna.kol_name(c["handle"]))}</span>')
    if c["n24"] >= 5:
        rate = f"{c['hits']} od {c['n24']} poziva u plusu dan kasnije"
    elif c["n24"]:
        rate = "premalo izmjerenih poziva za ocjenu"
    else:
        rate = "još bez izmjerenih poziva"
    return R.cat(who, " · ", R.raw(f"<span>{R.h(rate)}</span>"))


def pozivi_html(items, now):
    if not items:
        return ""
    newest = max(c["ts"] for c in items)
    rows = []
    for c in items:
        sym = c.get("symbol") or _short(c["mint"])
        if c["move"] is not None:
            val, tone = R.pct(c["move"], 0, frac=True), R.tone(c["move"])
        else:
            val, tone = (R.usd(c["mcap"]) if c["mcap"] else R.DASH), None
        sub = R.raw(ago_html(c["ts"], now))
        rows.append(R.row(R.raw(f'<span translate=no>{R.h(sym)}</span>'), reason=_call_reason(c), value=val,
                          value_tone=tone, sub=sub, href=f"/token/{quote(c['mint'])}"))
    return _block("Svježi pozivi influencera", "Zadnja 24 h; postotak je kretanje od poziva, prije troška", "najnoviji",
                  newest, WINDOW_CALLS_S, now, R.rows(rows), "pg-pozivi", "Svi pozivi", "/kol")


# ---------- 3. tokens moving now ---------------------------------------------------------------------------------------

def _src_reason(src):
    try:
        d = json.loads(src) if isinstance(src, str) else (src or {})
    except (ValueError, TypeError):
        d = {}
    keys = set(d) if isinstance(d, dict) else set()
    for k, txt in SRC_HR:
        if k in keys or any(x.startswith(k) for x in keys):
            return txt
    return "midcap koji pratimo"


def _move_reason(t, now):
    from ui import tokens
    pump = t.get("pump")
    if pump and pump.get("t0") and pump["t0"] >= now - 7 * 86400:
        g = tokens.groups_phrase(pump.get("groups"))
        return "skočio " + tokens.pump_phrase(pump) + (f"; {g}" if g else "")
    return _src_reason(t.get("src"))


def micu_se(d, now=None, window_s=WINDOW_MOVE_S, n=N_MOVE):
    """[token dict + "why"]: up to half the biggest 1 h movers, then the biggest 24 h movers, among tracked midcaps of
    2 M $+ whose newest snap is younger than window_s (d = ui/midcaplist.load())."""
    now = int(now or time.time())
    live = [t for t in (d or {}).get("tokens") or () if (t.get("mcap") or 0) >= TIER_LO
            and (t.get("snap_ts") or 0) >= now - window_s and (t.get("snap_ts") or 0) <= now + 60]
    h1 = sorted((t for t in live if t.get("c1h") is not None), key=lambda t: (-abs(t["c1h"]), t["mint"]))
    pick, seen = [], set()
    for t in h1[:max(1, n // 2)]:
        if abs(t["c1h"]) >= 1:            # a flat hour is not "moving"
            pick.append({**t, "by": "1h"})
            seen.add(t["mint"])
    d24 = sorted((t for t in live if t.get("c24") is not None and t["mint"] not in seen),
                 key=lambda t: (-abs(t["c24"]), t["mint"]))
    for t in d24:
        if len(pick) >= n:
            break
        if abs(t["c24"]) >= 1:
            pick.append({**t, "by": "24h"})
    return [{**t, "why": _move_reason(t, now)} for t in pick]


def bnb_pumpe(now=None, p=None, window_s=WINDOW_BNB_S, n=N_BNB):
    """[{token, symbol, t0, peak_x, peak_mc, tier}] BNB Chain pumps that started in the window, newest first.
    8.12. (audit app-a-3, prijedlog 1): only the events the BNB pages show (bnb/pogled._ev_ok: no bad print, no dust
    start) of tokens the BNB list shows now (the quality gate; a token that rugged since is not "a jump today")."""
    now = int(now or time.time())
    p = p or paths()
    try:
        from bnb import pogled
        ok = pogled._ev_ok("bnb_events")
    except Exception:  # noqa: BLE001
        pogled, ok = None, "bnb_events.tier IS NOT NULL"
    con = _ro(p.get("bnb"))
    rows = _q(con, f"SELECT token, symbol, t0, peak_x, peak_mc, tier FROM bnb_events WHERE {ok} AND t0 >= ? "
                   "AND t0 <= ? ORDER BY t0 DESC LIMIT ?", (now - int(window_s), now + 60, int(n) * 5))
    if con is not None:
        con.close()
    rows = [r for r in rows if r[0]]
    out = None
    if pogled is not None and rows:
        try:
            out = pogled.izvan_popisa({r[0] for r in rows}, path=p.get("bnb"), now=now)
        except Exception:  # noqa: BLE001 - unreadable: filter nothing
            out = None
    if out:
        rows = [r for r in rows if r[0] not in out]
    return [dict(zip(("token", "symbol", "t0", "peak_x", "peak_mc", "tier"), r)) for r in rows[:int(n)]]


def micu_html(items, bnb, now, jos=False):
    if not items and not bnb:
        return ""
    newest = max([t["snap_ts"] for t in items] + [b["t0"] for b in bnb])
    body = ""
    if items:
        rows = []
        for t in items:
            sym = t.get("symbol") or _short(t["mint"])
            c1, c24 = t.get("c1h"), t.get("c24")
            main, other = ((c1, " u 1 h"), (c24, " u 24 h")) if t.get("by") == "1h" else ((c24, " u 24 h"), (c1, " u 1 h"))
            sub = _usd_mark(t.get("mcap"), t.get("fdv_only"))
            if other[0] is not None:
                sub = R.cat(R.pct(other[0], 1), other[1], " · ", sub)
            rows.append(R.row(R.raw(f'<span translate=no>{R.h(sym)}</span>'), reason=t["why"],
                              value=R.cat(R.pct(main[0], 1), main[1]), value_tone=R.tone(main[0]), sub=sub,
                              href=f"/token/{quote(t['mint'])}"))
        body += str(R.rows(rows))
    if bnb:
        chips = []
        for b in bnb:
            sym = b.get("symbol") or _short(b["token"])
            x = f" {R.num(1 + b['peak_x'], 1)}×" if b.get("peak_x") else ""   # peak_x is the gain (8.12.: +200 % = 3,0×)
            chips.append(f'<a class=pg-chip href="/bnb/token/{quote(b["token"])}"><b translate=no>{R.h(sym)}</b>'
                         f'<span>{R.h(x)} · {ago_html(b["t0"], now)}</span></a>')
        body += (f'<div class=pg-bnb><span class=pg-bnb-l>BNB Chain, skokovi danas</span>{"".join(chips)}</div>')
    return _block("Još tokena koji se miču" if jos else "Tokeni koji se sada miču", "Praćeni tokeni od 2 M $ naviše", "podaci", newest,
                  max(WINDOW_MOVE_S, WINDOW_BNB_S) if bnb and not items else WINDOW_MOVE_S, now, R.raw(body),
                  *(("pg-micu-jos",) if jos else ("pg-micu", "Svi tokeni", "/tokens")))


# ---------- 4. accuracy strip and the free plan line -----------------------------------------------------------------

def tocnost_parts(now=None, p=None, max_age_s=TOCNOST_MAX_AGE_S, n=3):
    """([(name, correct, n)], as_of) of the scores with enough checked cases in the newest night (best covered first),
    or ([], None) when the night is missing or older than max_age_s."""
    now = int(now or time.time())
    p = p or paths()
    try:
        from tocnost import izvori, store
        rows = store.latest(p.get("tocnost"), ttl=0) if p.get("tocnost") else {}
    except Exception:  # noqa: BLE001
        return [], None
    as_of = max((r.get("as_of") or 0 for r in rows.values()), default=0)
    if not as_of or as_of < now - max_age_s:
        return [], None
    agg = {}
    for (score, _b), r in rows.items():
        if r.get("enough") and r.get("correct") is not None and r.get("n"):
            a = agg.setdefault(score, [0, 0])
            a[0] += int(r["correct"])
            a[1] += int(r["n"])
    out = [(izvori.SPECS.get(k, {}).get("name", k), c, m) for k, (c, m) in agg.items() if m]
    out.sort(key=lambda x: (-x[2], x[0]))
    return out[:n], as_of


def tocnost_html(parts, as_of, now):
    if not parts:
        return ""
    txt = "<span>" + " · ".join(f"<span><span>{R.h(nm)}</span> {R.h(R.share(c, m))}</span>" for nm, c, m in parts) + "</span>"
    return (f'<p class=pg-toc data-newest="{int(as_of)}" data-max="{TOCNOST_MAX_AGE_S}"><b>Točnost, zadnjih 30 dana:</b> '
            f'{txt} <span class=mut>(pogođeno od provjerenih)</span></p>')


def free_html():
    """Only the basic (free) role keeps this line: run_ui strips class plan-free for every other role."""
    return ('<p class="pg-free plan-free">Besplatni račun. <a href="/hr/provjeri-influencera">Besplatna provjera '
            'influencera</a> · <a href="/hr/cijene">Planovi</a></p>')


# ---------- layout ---------------------------------------------------------------------------------------------------

def _block(title, sub, lead, newest, max_age_s, now, body, sid, link_text=None, href=None):
    head = R.section(title, link_text, href, sid=sid)
    return (f'<section class=pg-fresh data-newest="{int(newest)}" data-max="{int(max_age_s)}">{head}'
            f'<p class=pg-fresh-s>{R.h(sub)} · {R.h(lead)} {ago_html(newest, now)}</p>{body}</section>')


CSS = """<style>
.pg-fresh{margin:0}.pg-fresh .ms-h2{margin-top:22px}
.pg-fresh-s{font-size:13.5px;color:var(--mut);margin:2px 0 4px}
.pg-fresh .ms-row .ms-s{white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.pg-bnb{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:10px 0 0;font-size:13.5px}
.pg-bnb-l{color:var(--mut);margin-right:4px}
.pg-chip{display:inline-flex;gap:6px;align-items:center;border:1px solid var(--line);border-radius:999px;padding:4px 10px;
 color:var(--fg);text-decoration:none;background:var(--card)}.pg-chip:hover{border-color:var(--acc)}
.pg-chip span{color:var(--mut)}
.pg-toc{font-size:13.5px;color:var(--fg);margin:18px 0 0;padding:9px 12px;border-radius:10px;background:var(--soft);line-height:1.45}
.pg-free{font-size:13px;color:var(--mut);margin:8px 0 0}.pg-free a{color:var(--mut);text-decoration:underline}
.pg-disc{font-size:12.5px;color:var(--mut);margin:10px 0 0}
.pg-none{font-size:15px;color:var(--mut);margin:14px 0 0}
</style>"""

# keeps "prije N min" counting and hides a block (or the accuracy strip) once a cached copy outlives its window
AGE_JS = ("<script>(()=>{const en=document.documentElement.lang==='en';function a(s){if(s<60)return en?'just now':"
          "'upravo sada';if(s<3600){const m=Math.floor(s/60);return en?m+' min ago':'prije '+m+' min'}if(s<86400){"
          "const h=Math.floor(s/3600);return en?h+' h ago':'prije '+h+' h'}const d=Math.floor(s/86400);return en?d+' d ago':"
          "'prije '+d+' d'}function f(){const n=Date.now()/1000;document.querySelectorAll('.pg-ago[data-ts]').forEach(e=>{"
          "e.textContent=a(Math.max(0,Math.round(n-(+e.dataset.ts))))});document.querySelectorAll('[data-newest][data-max]')"
          ".forEach(e=>{if(n-(+e.dataset.newest)>(+e.dataset.max))e.hidden=true})}f();setInterval(f,30000)})()</script>")


def first_screen(now=None, p=None, d=None, stats=None):
    """(HTML of the open blocks, HTML for the folded part, {owner: newest buy ts} for the wallet card). 25.12. (vlasnik
    odobrio kraći Pregled): open are "Upravo sada", "Tokeni koji se sada miču" and the fresh calls, N_OPEN rows each with
    a link to all; the rows past them, the BNB jumps, the accuracy and the free line go into the folded part."""
    now = int(now or time.time())
    p = p or paths()

    def safe(label, fn, default=None):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - one broken block never takes the page down
            print(f"pregled svježe: {label}: {type(e).__name__}: {e}", flush=True)
            return default
    activity = {}
    buys = safe("upravo sada", lambda: upravo_sada(now, p, activity=activity), [])
    calls = safe("pozivi", lambda: pozivi(now, p, stats, n=N_OPEN), [])
    if d is None:
        from ui import midcaplist
        d = safe("midcap", lambda: midcaplist.load(now, p), {}) or {}
    mv = safe("miču se", lambda: micu_se(d, now), [])
    bnb = safe("bnb", lambda: bnb_pumpe(now, p), [])
    shown = [x for x in (safe("upravo html", lambda: upravo_html(buys[:N_OPEN], now), ""),
                         safe("miču html", lambda: micu_html(mv[:N_OPEN], [], now), ""),
                         safe("pozivi html", lambda: pozivi_html(calls, now), "")) if x]
    if not shown:
        shown = ['<p class=pg-none>Zadnjih sati nema svježih kupnji praćenih novčanika ni poziva influencera; '
                 'stanje novčanika i tokena je ispod.</p>']
    tp, as_of = safe("točnost", lambda: tocnost_parts(now, p), ([], None))
    fold = ((safe("upravo još", lambda: upravo_html(buys[N_OPEN:], now, jos=True), "") or "")
            + (safe("miču još", lambda: micu_html(mv[N_OPEN:], bnb, now, jos=True), "") or "")
            + tocnost_html(tp, as_of, now) + free_html())
    return CSS + "".join(shown) + AGE_JS, fold, activity
