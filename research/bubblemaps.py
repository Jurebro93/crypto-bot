"""Bubblemaps KOL-ovi (16.12.2026, vlasnik): "Dodaj ove influencere na listu i vidi njihove zadnje pozive. Što možeš
istražiti i koje korelacije naći da ih je platio jedan izvor (pročitaj objavu)".

The post (x.com/bubblemaps/status/2132883434989404544, 15.12.2026): "These KOLs are repeatedly paid by one source.
Investigation ongoing", a table of 60 accounts (59 named, one "Unidentified") with an initial and a monthly payment,
4,139,947 $ in total. The 59 named accounts are in kol/shillers.json (sheet SHEET): tracked like every caller, never
promoted until they prove themselves (kol/shillers.py).

Two steps, both from the scheduler (run_sched "bubblemaps"), never in 01-06 Zagreb:

  fetch    once: for every listed account one twitterapi.io search "from:<handle>" over the last FETCH_DAYS days, at
           most PAGES pages (20 posts each). Posts that name a contract address are saved as calls (kol/collect.save,
           source "bubblemaps") like the timelines do; for every post the $TICKERS it names are counted per account
           (bubblemaps_posts.json beside the result: counts and first times only, no post texts). X budget category
           "otkrivanje", job "bubblemaps", and this job's own cap TOTAL_USD (kol.db kv bubblemaps_fetch). After it the
           accounts are in the normal timeline rotation (stars slots of kol/collect.timeline_handles).
  analyze  read-only on kol.db, early.db, survival.db, hype.db and wallets.db, every MAX_AGE_H hours:
             accounts   calls per account, the first and last call, the last LAST_N tokens each called
             together   tokens that MIN_EVENT+ listed accounts called within WINDOW_S of each other, against the same
                        count for N_CONTROL random sets of other accounts with as many calls (the chance level)
             campaigns  those tokens: symbol, who called first, span, market cap, 24 h result, rug, creator
             creators   creators (survival.db creators, hype.db live_launches, early.db precall_launch / precall_tokens)
                        behind tokens of several listed accounts
             prebuyers  wallets that bought before the calls of several listed accounts (early.db precall_links and
                        precall_buys): the strongest sign of one organiser behind the calls
             groups     early.db caller groups (group_member) and paid shill networks (preshill_networks) they are in
             wallets    their known wallets (kol.db kol_ids) and whether those bought a token before calling it
             outcome    their first calls against everybody else's: median 24 h result, 2x share, rug share
           The result goes to DATA_DIR/bubblemaps.json and to the log, one line per finding (prefix PREFIX).

Nothing here trades or publishes. Wallet addresses stay in the log and the file (the owner's research), never on a
public page.
"""
import bisect
import json
import os
import random
import re
import sqlite3
import statistics
import sys
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from research.nalazi import LINE_MAX, _ro, in_night   # noqa: E402

PREFIX = "bubblemaps: "
SHEET = "Bubblemaps 15.12.2026"
POST = "x.com/bubblemaps/status/2132883434989404544"
UNIDENTIFIED_USD = 246000
D = 86400
FETCH_DAYS = 14
PAGES = 3
TOTAL_USD = 1.0
DAYS = 60
WINDOW_S = 24 * 3600
MIN_EVENT = 3
N_CONTROL = 100
LAST_N = 5
TOP = 20
MAX_AGE_H = 20
SEED = 1512
_TICK = re.compile(r"(?<![\w$])\$([A-Za-z][A-Za-z0-9]{1,11})\b")
_NOT_TICKERS = {"SOL", "BTC", "ETH", "USDC", "USDT", "USD", "BNB"}


def _data_dir():
    data = os.environ.get("DATA_DIR")
    return data if data and os.path.isdir(data) else HERE


def out_path():
    return os.path.join(_data_dir(), "bubblemaps.json")


def posts_path():
    return os.path.join(_data_dir(), "bubblemaps_posts.json")


def listed(path=None):
    """{lowercase handle: (handle as in the table, total USD)} of the sheet."""
    from kol import shillers
    out = {}
    for e in shillers.entries(path):
        if e.get("sheet") != SHEET:
            continue
        m = re.match(r"([\d.]+) \$", e.get("price") or "")
        usd = int(m.group(1).replace(".", "")) if m else None
        for h in e.get("x", []):
            out[h.lower()] = (h, usd)
    return out


def _short(w):
    return f"{w[:6]}…{w[-4:]}" if w and len(w) > 12 else w


def _r(x, nd=3):
    return None if x is None else round(float(x), nd)


def _med(xs):
    xs = [x for x in xs if x is not None]
    return _r(statistics.median(xs)) if xs else None


def _share(xs, f):
    xs = [x for x in xs if x is not None]
    return _r(sum(1 for x in xs if f(x)) / len(xs)) if xs else None


def _day(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)) if ts else None


def _paths():
    from kol import groupdisc as gd
    return gd.paths()


# ---------- fetch -----------------------------------------------------------------------------------------------------

def _kv(con, key, value=None):
    if value is None:
        r = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        try:
            return json.loads(r[0]) if r else None
        except (TypeError, ValueError):
            return None
    con.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))
    return value


def tickers(text):
    return {t.upper() for t in _TICK.findall(text or "")} - _NOT_TICKERS


def _room(now):
    try:
        from kol import twapi
        from usage import xbudzet
        return xbudzet.room("otkrivanje", twapi.MAX_PAGE, now)
    except Exception:  # noqa: BLE001 - no ledger (a laptop): the budget is open, like the other gates
        return True


def fetch(con, now=None, search=None, log=print, handles=None, total_usd=TOTAL_USD):
    """One search per listed account not fetched yet; True once every account is done (or the cap is reached)."""
    from kol import collect, twapi
    now = int(now or time.time())
    search = search or twapi.search
    st = _kv(con, "bubblemaps_fetch") or {"done": [], "usd": 0.0, "failed": []}
    if st.get("finished"):
        return True
    if search is twapi.search and not twapi.key():
        log(PREFIX + "dohvat preskočen: nema ključa za twitterapi.io")
        return False
    names = handles if handles is not None else [v[0] for v in listed().values()]
    try:
        with open(posts_path(), encoding="utf-8") as f:
            posts = json.load(f)
    except (OSError, ValueError):
        posts = {}
    saved = 0
    for h in names:
        if h.lower() in {x.lower() for x in st["done"]}:
            continue
        if st["usd"] >= total_usd:
            log(PREFIX + f"dohvat stao na stropu {total_usd} $")
            break
        real = search is twapi.search
        if real and not _room(now):
            log(PREFIX + "dohvat čeka: X budžet (otkrivanje) danas nema mjesta, nastavlja se idući sat")
            break
        before = twapi.spent(con, now)
        try:
            tw = search(con, f"from:{h}", now - FETCH_DAYS * D, before + (total_usd - st["usd"]), max_pages=PAGES,
                        now=now, cat="otkrivanje", job="bubblemaps")
        except twapi.Stoji as e:   # 25.12.: the source is off: the account did not fail, it was not asked
            log(PREFIX + f"dohvat: {e}")
            break
        except Exception as e:   # noqa: BLE001 - one account's error must not stop the others
            st.setdefault("failed", []).append(h)
            log(PREFIX + f"dohvat {h}: {type(e).__name__}")
            continue
        spent = max(0.0, twapi.spent(con, now) - before)
        if real and not spent:   # no request went out (the budget stopped it): not done, asked again next hour
            log(PREFIX + f"dohvat {h}: bez upita (budžet), nastavlja se idući sat")
            break
        st["usd"] = round(st["usd"] + spent, 5)
        calls = [c for t in tw for c in collect.calls_from_tweet(t, source="bubblemaps")]
        saved += collect.save(con, calls) or 0
        ent = {"posts": len(tw), "with_ca": len({c["tweet_id"] for c in calls}), "tickers": {}, "fetched": now}
        for t in tw:
            ts = collect.tweet_ts(t.get("createdAt"))
            for tk in tickers(t.get("fullText") or t.get("text")):
                cur = ent["tickers"].get(tk)
                ent["tickers"][tk] = [((cur or [0])[0]) + 1, min(ts or now, (cur or [0, ts or now])[1])]
        posts[h.lower()] = ent
        st["done"].append(h)
        collect._searched(con, f"tl:{h}", "timeline_kol", now)
        con.commit()
    st["finished"] = len({x.lower() for x in st["done"]}) >= len({h.lower() for h in names}) or st["usd"] >= total_usd
    _kv(con, "bubblemaps_fetch", st)
    con.commit()
    tmp = posts_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(posts, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, posts_path())
    log(PREFIX + f"dohvat: računa {len(st['done'])} od {len(names)}, novih poziva {saved}, potrošeno {st['usd']} $")
    return st["finished"]


# ---------- analyze ---------------------------------------------------------------------------------------------------

def _variants(kc, lst):
    """The handles of the listed accounts as kol.db spells them (kols table), plus the table's own spelling."""
    want = set(lst)
    out = defaultdict(set)
    for (h,) in kc.execute("SELECT handle FROM kols WHERE handle NOT LIKE 'tg:%' AND handle NOT LIKE 'w:%'"):
        if h and h.lower() in want:
            out[h.lower()].add(h)
    for low, (h, _u) in lst.items():
        out[low] |= {h, low}
    return out


def _firsts(kc, names, lo):
    """{token: first call ts} of one account (any of its spellings) since lo."""
    q = ("SELECT token, MIN(ts) FROM calls WHERE handle IN ({}) AND kind = 'call' AND ts >= ? "
         "GROUP BY token").format(",".join("?" * len(names)))
    return {t: ts for t, ts in kc.execute(q, (*names, lo)) if t}


def events(maps, window=WINDOW_S, min_n=2):
    """Tokens that min_n+ members called within `window` of each other: {token: (n, [(ts, member)...] in the best
    window)}. maps: {member: {token: first ts}}."""
    by = defaultdict(list)
    for m, tok in maps.items():
        for t, ts in tok.items():
            by[t].append((ts, m))
    out = {}
    for t, lst in by.items():
        if len(lst) < min_n:
            continue
        lst.sort()
        tss = [x[0] for x in lst]
        best = (0, 0)
        for i, ts in enumerate(tss):
            j = bisect.bisect_right(tss, ts + window)
            if j - i > best[1] - best[0]:
                best = (i, j)
        if best[1] - best[0] >= min_n:
            out[t] = (best[1] - best[0], lst[best[0]:best[1]])
    return out


def _counts(ev):
    return {k: sum(1 for n, _ in ev.values() if n >= k) for k in (2, 3, 5)}


def _bucket(n):
    return min(8, n.bit_length())


def together(kc, var, lo, n_control=N_CONTROL, seed=SEED):
    """The listed accounts' joint calls against random sets of other accounts with the same call counts."""
    maps = {low: _firsts(kc, sorted(names), lo) for low, names in var.items()}
    maps = {k: v for k, v in maps.items() if v}
    ev = events(maps, min_n=2)
    obs = _counts(ev)
    pool = defaultdict(list)
    spelled = {n for names in var.values() for n in names}
    bots = {r[0] for r in kc.execute("SELECT handle FROM kols WHERE COALESCE(bot, 0) = 1")}
    for h, n in kc.execute("SELECT handle, COUNT(DISTINCT token) FROM calls WHERE kind = 'call' AND ts >= ? AND "
                           "handle NOT LIKE 'tg:%' AND handle NOT LIKE 'w:%' GROUP BY handle", (lo,)):
        if h and h not in spelled and h.lower() not in var and h not in bots:
            pool[_bucket(n)].append(h)
    rng = random.Random(seed)
    cache, ctrl = {}, []
    have = sorted(b for b in pool if pool[b])
    # an empty bucket borrows the nearest one with accounts (ties: the busier one)
    sizes = [min(have, key=lambda x: (abs(x - b), -x)) for b in (_bucket(len(v)) for v in maps.values())] \
        if have else []
    for _ in range(n_control if sizes else 0):
        picked = set()
        for b in sizes:
            cands = [h for h in pool[b] if h not in picked] or pool[b]
            picked.add(rng.choice(cands))
        cm = {}
        for h in picked:
            if h not in cache:
                cache[h] = _firsts(kc, [h], lo)
            cm[h] = cache[h]
        ctrl.append(_counts(events(cm, min_n=2)))
    res = {"racuna_s_pozivima": len(maps), "zajedno": obs, "kontrola": None, "dogadaji": ev}
    if ctrl:
        res["kontrola"] = {str(k): {"prosjek": _r(statistics.mean(c[k] for c in ctrl), 2),
                                    "p95": sorted(c[k] for c in ctrl)[int(0.95 * (len(ctrl) - 1))],
                                    "udio_kontrola_ge": _r(sum(1 for c in ctrl if c[k] >= obs[k]) / len(ctrl))}
                           for k in (2, 3, 5)}
        res["kontrola_setova"] = len(ctrl)
    res["_maps"] = maps
    return res


def _creators(tokens, p):
    out = {}
    tokens = list(tokens)
    srcs = [(p.get("longtail_db") or _longtail(), "SELECT token, creator FROM creators WHERE token IN ({})"),
            (p.get("hype_db"), "SELECT mint, creator FROM live_launches WHERE mint IN ({})"),
            (p.get("early_db"), "SELECT mint, creator FROM precall_launch WHERE mint IN ({})"),
            (p.get("early_db"), "SELECT token, dev FROM precall_tokens WHERE token IN ({})")]
    for path, q in srcs:
        con = _ro(path)
        if con is None:
            continue
        try:
            for i in range(0, len(tokens), 500):
                part = tokens[i:i + 500]
                for t, c in con.execute(q.format(",".join("?" * len(part))), part):
                    if c and t not in out:
                        out[t] = c
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return out


def _longtail():
    try:
        from longtail import store
        return store.path()
    except Exception:   # noqa: BLE001
        return None


def _pad(mint):
    m = (mint or "").lower()
    return "pump.fun" if m.endswith("pump") else "letsbonk" if m.endswith("bonk") else \
        "bags" if m.endswith("bags") else "ostalo"


def campaigns(kc, ev, lst, creators):
    out = []
    for t, (n, lst_ev) in sorted(ev.items(), key=lambda x: (-x[1][0], x[1][1][0][0])):
        if n < MIN_EVENT:
            continue
        t0, t1 = lst_ev[0][0], lst_ev[-1][0]
        r = kc.execute("SELECT symbol, mcap0, r24h, max24, rug, pre2h FROM calls WHERE token = ? AND ts = ? AND "
                       "kind = 'call' LIMIT 1", (t, t0)).fetchone() or (None,) * 6
        sym = r[0] or (kc.execute("SELECT symbol FROM tokens WHERE token = ?", (t,)).fetchone() or (None,))[0]
        allc = kc.execute("SELECT COUNT(DISTINCT handle) FROM calls WHERE token = ? AND kind = 'call' AND ts BETWEEN "
                          "? AND ?", (t, t0 - WINDOW_S, t1 + WINDOW_S)).fetchone()[0]
        gaps = [(b[0] - a[0]) / 60 for a, b in zip(lst_ev, lst_ev[1:])]
        out.append({"token": t, "simbol": sym, "racuna": n, "prvi": lst[lst_ev[0][1]][0], "od": _day(t0),
                    "raspon_min": round((t1 - t0) / 60), "medijan_razmaka_min": _r(statistics.median(gaps), 1),
                    "svi_pozivatelji": allc, "mcap0": _r(r[1], 0), "r24h": _r(r[2]), "max24": _r(r[3]),
                    "rug": r[4], "vec_napumpan": (r[5] or 0) >= 1.0, "launchpad": _pad(t),
                    "kreator": _short(creators.get(t)),
                    "racuni": [lst[m][0] for _ts, m in lst_ev][:12]})
    return out


def prebuyers(p, var, maps):
    """Wallets that bought before the calls of several listed accounts."""
    res = {"veze": [], "kupci_prije": []}
    spelled = {n.lower(): low for low, names in var.items() for n in names}
    ec = _ro(p.get("early_db"))
    if ec is None:
        return res
    try:
        try:
            by = defaultdict(lambda: {"racuni": set(), "n": 0, "lift": []})
            for w, h, n, lift, med in ec.execute("SELECT wallet, handle, n, lift, med_min FROM precall_links"):
                low = spelled.get((h or "").lower())
                if low:
                    by[w]["racuni"].add(low)
                    by[w]["n"] += n or 0
                    by[w]["lift"].append(lift)
            res["veze"] = [{"novcanik": w, "racuna": len(v["racuni"]), "tokena": v["n"],
                            "lift_med": _med(v["lift"]), "racuni": sorted(v["racuni"])[:10]}
                           for w, v in sorted(by.items(), key=lambda x: (-len(x[1]["racuni"]), -x[1]["n"]))
                           if len(v["racuni"]) >= 2][:TOP]
        except sqlite3.Error:
            pass
        first = {}
        for low, tok in maps.items():
            for t, ts in tok.items():
                if t not in first or ts < first[t][0]:
                    first[t] = (ts, low)
        toks = list(first)
        hits = defaultdict(lambda: {"tokena": set(), "racuni": set(), "sol_in": 0.0, "sol_out": 0.0})
        try:
            for i in range(0, len(toks), 500):
                part = toks[i:i + 500]
                q = ("SELECT token, wallet, buy_ts, sol_in, sold_ts, sol_out FROM precall_buys WHERE token IN ({})"
                     .format(",".join("?" * len(part))))
                for t, w, bts, si, sts, so in ec.execute(q, part):
                    ts0, low = first[t]
                    if bts and bts < ts0:
                        h = hits[w]
                        h["tokena"].add(t)
                        h["racuni"].add(low)
                        h["sol_in"] += si or 0
                        h["sol_out"] += so or 0
        except sqlite3.Error:
            pass
        res["kupci_prije"] = [{"novcanik": w, "tokena": len(v["tokena"]), "racuna": len(v["racuni"]),
                               "sol_in": _r(v["sol_in"], 2), "sol_out": _r(v["sol_out"], 2),
                               "racuni": sorted(v["racuni"])[:10]}
                              for w, v in sorted(hits.items(), key=lambda x: (-len(x[1]["racuni"]),
                                                                              -len(x[1]["tokena"])))
                              if len(v["racuni"]) >= 2][:TOP]
        res["tokena_s_kupcima"] = len({t for v in hits.values() for t in v["tokena"]})
        res["tokena"] = len(toks)
    finally:
        ec.close()
    return res


def groups(p, var):
    res = {"grupe": [], "mreze": []}
    ec = _ro(p.get("early_db"))
    if ec is None:
        return res
    spelled = {n.lower(): low for low, names in var.items() for n in names}
    try:
        try:
            by = defaultdict(set)
            for m, kind, gid in ec.execute("SELECT member, kind, gid FROM group_member"):
                low = spelled.get((m or "").lower())
                if low:
                    by[gid].add(low)
            info = {g: (k, s, gr) for g, k, s, gr in ec.execute("SELECT id, kind, size, grade FROM group_list")}
            res["grupe"] = [{"grupa": g, "vrsta": (info.get(g) or (None,))[0], "velicina": (info.get(g) or (0, 0))[1],
                             "ocjena": (info.get(g) or (0, 0, None))[2], "nasih": len(v), "racuni": sorted(v)[:15]}
                            for g, v in sorted(by.items(), key=lambda x: -len(x[1]))][:10]
        except sqlite3.Error:
            pass
        try:
            for nid, members, size, grade, shill in ec.execute("SELECT id, members, size, grade, shill FROM "
                                                               "preshill_networks"):
                try:
                    mem = json.loads(members or "[]")
                except ValueError:
                    mem = []
                ours = sorted({spelled[m.lower()] for m in mem if isinstance(m, str) and m.lower() in spelled})
                if ours:
                    res["mreze"].append({"mreza": nid, "velicina": size, "ocjena": grade, "shill": shill,
                                         "nasih": len(ours), "racuni": ours[:15]})
            res["mreze"].sort(key=lambda x: -x["nasih"])
            res["mreze"] = res["mreze"][:10]
        except sqlite3.Error:
            pass
    finally:
        ec.close()
    return res


def own_wallets(kc, p, var, maps):
    """Known wallets of the listed accounts (kol_ids) and their buys before their own calls (wallets.db)."""
    want = set(var)
    links = defaultdict(set)
    try:
        for w, tw in kc.execute("SELECT wallet, twitter FROM kol_ids WHERE twitter IS NOT NULL AND twitter != ''"):
            h = re.sub(r"^@", "", (tw or "").strip().rstrip("/").split("/")[-1]).lower()
            if h in want:
                links[h].add(w)
    except sqlite3.Error:
        pass
    out = []
    wc = _ro(p.get("wallet_db"))
    try:
        for h, ws in sorted(links.items()):
            pre = 0
            if wc is not None and maps.get(h):
                for t, ts in maps[h].items():
                    q = ("SELECT 1 FROM wallet_trades WHERE wallet IN ({}) AND mint = ? AND kind = 'buy' AND ts < ? "
                         "AND ts > ? LIMIT 1").format(",".join("?" * len(ws)))
                    try:
                        if wc.execute(q, (*ws, t, ts, ts - WINDOW_S)).fetchone():
                            pre += 1
                    except sqlite3.Error:
                        break
            out.append({"racun": h, "novcanici": [_short(w) for w in sorted(ws)][:5],
                        "poziva": len(maps.get(h) or {}), "kupio_prije_poziva": pre})
    finally:
        if wc is not None:
            wc.close()
    return out


def outcome(kc, var, lo):
    """First calls of the listed accounts against everybody else's (X accounts, measured 24 h)."""
    spelled = {n for names in var.values() for n in names}
    ours, rest = defaultdict(list), defaultdict(list)
    q = ("SELECT handle, token, MIN(ts), r24h, max24, rug, pre2h FROM calls WHERE kind = 'call' AND ts >= ? AND "
         "handle NOT LIKE 'tg:%' AND handle NOT LIKE 'w:%' AND measured_ts IS NOT NULL GROUP BY handle, token")
    for h, _t, _ts, r24, mx, rug, pre in kc.execute(q, (lo,)):
        d = ours if (h in spelled or (h or "").lower() in var) else rest
        d["r24h"].append(r24)
        d["max24"].append(mx)
        d["rug"].append(1 if rug else 0)
        d["pre2h"].append(pre)

    def agg(d):
        return {"poziva": len(d["r24h"]), "r24h_med": _med(d["r24h"]),
                "udio_2x": _share(d["max24"], lambda x: x >= 1.0), "udio_rug": _share(d["rug"], lambda x: x == 1),
                "udio_vec_napumpan": _share(d["pre2h"], lambda x: x >= 1.0)}
    return {"oni": agg(ours), "ostali": agg(rest)}


def analyze(now=None, paths=None, n_control=N_CONTROL, lst=None):
    t0 = time.time()
    now = int(now or time.time())
    lo = now - DAYS * D
    p = paths or _paths()
    lst = lst if lst is not None else listed()
    res = {"ts": now, "dani": DAYS, "objava": POST, "na_listi": len(lst), "neidentificiran_usd": UNIDENTIFIED_USD}
    kc = _ro(p.get("kol_db"))
    if kc is None:
        res["error"] = "kol.db nije dostupan"
        return res
    try:
        var = _variants(kc, lst)
        acc = []
        for low, names in sorted(var.items()):
            names = sorted(names)
            ph = ",".join("?" * len(names))
            n, nt, first, last = kc.execute(f"SELECT COUNT(*), COUNT(DISTINCT token), MIN(ts), MAX(ts) FROM calls "
                                            f"WHERE handle IN ({ph}) AND kind = 'call'", names).fetchone()
            k = kc.execute(f"SELECT MAX(followers), MAX(score), MAX(COALESCE(bot, 0)) FROM kols WHERE handle IN "
                           f"({ph})", names).fetchone()
            rows = kc.execute(f"SELECT token, symbol, MAX(ts), mcap0, r24h, max24, rug FROM calls WHERE handle IN "
                              f"({ph}) AND kind = 'call' GROUP BY token ORDER BY MAX(ts) DESC LIMIT {LAST_N}",
                              names).fetchall()
            acc.append({"racun": lst[low][0], "usd": lst[low][1], "poziva": n, "tokena": nt, "pratilaca": k[0],
                        "ocjena": _r(k[1], 2), "bot": bool(k[2]), "prvi": _day(first), "zadnji": _day(last),
                        "zadnji_pozivi": [{"simbol": s, "token": t, "kad": _day(ts), "mcap0": _r(m, 0),
                                           "r24h": _r(r24), "max24": _r(mx), "rug": rg}
                                          for t, s, ts, m, r24, mx, rg in rows]})
        acc.sort(key=lambda a: a["zadnji"] or "", reverse=True)
        res["racuni"] = acc
        res["s_pozivima"] = sum(1 for a in acc if a["poziva"])
        tg = together(kc, var, lo, n_control=n_control)
        maps = tg.pop("_maps")
        ev = tg.pop("dogadaji")
        res["zajedno"] = tg
        all_tokens = {t for m in maps.values() for t in m}
        cr = _creators(all_tokens, p)
        res["kampanje"] = campaigns(kc, ev, lst, cr)
        first_cnt = Counter(c["prvi"] for c in res["kampanje"])
        res["prvi_u_kampanjama"] = first_cnt.most_common(10)
        by_c = defaultdict(lambda: {"tokena": set(), "racuni": set()})
        for low, m in maps.items():
            for t in m:
                if cr.get(t):
                    by_c[cr[t]]["tokena"].add(t)
                    by_c[cr[t]]["racuni"].add(low)
        res["kreatori"] = [{"kreator": c, "tokena": len(v["tokena"]), "racuna": len(v["racuni"]),
                            "racuni": sorted(v["racuni"])[:10]}
                           for c, v in sorted(by_c.items(), key=lambda x: (-len(x[1]["tokena"]), -len(x[1]["racuni"])))
                           if len(v["tokena"]) >= 2][:TOP]
        res["kreatora_poznato"] = {"tokena": len(all_tokens), "s_kreatorom": len(cr)}
        res["launchpadi"] = dict(Counter(_pad(t) for t in all_tokens))
        res["prije_poziva"] = prebuyers(p, var, maps)
        res["grupe"] = groups(p, var)
        res["novcanici"] = own_wallets(kc, p, var, maps)
        res["ishod"] = outcome(kc, var, lo)
    finally:
        kc.close()
    try:
        with open(posts_path(), encoding="utf-8") as f:
            posts = json.load(f)
    except (OSError, ValueError):
        posts = {}
    if posts:
        tk = defaultdict(lambda: {"racuni": set(), "objava": 0, "prvi": None})
        for h, e in posts.items():
            for t, (n, ts) in (e.get("tickers") or {}).items():
                v = tk[t]
                v["racuni"].add(h)
                v["objava"] += n
                v["prvi"] = min(v["prvi"] or ts, ts)
        res["objave"] = {"racuna": len(posts), "objava": sum(e.get("posts", 0) for e in posts.values()),
                         "s_adresom": sum(e.get("with_ca", 0) for e in posts.values())}
        res["tickeri"] = [{"ticker": t, "racuna": len(v["racuni"]), "objava": v["objava"], "prvi": _day(v["prvi"]),
                           "racuni": sorted(lst.get(h, (h,))[0] for h in v["racuni"])[:12]}
                          for t, v in sorted(tk.items(), key=lambda x: (-len(x[1]["racuni"]), -x[1]["objava"]))
                          if len(v["racuni"]) >= 3][:TOP]
    res["secs"] = round(time.time() - t0, 1)
    return res


def _pct(x):
    return "?" if x is None else f"{x * 100:.0f} %"


def lines(res):
    out = []
    if res.get("error"):
        return [PREFIX + "greška " + res["error"]]
    out.append(f"na listi {res['na_listi']} računa (+ neidentificiran, {res['neidentificiran_usd']} $), s pozivima u "
               f"kol.db {res.get('s_pozivima')}; zadnjih {res['dani']} dana")
    z = res.get("zajedno") or {}
    if z:
        c, k = z["zajedno"], z.get("kontrola") or {}
        parts = []
        for n in ("2", "3", "5"):
            kk = k.get(n)
            parts.append(f"{n}+ računa: {c[int(n)]} tokena" + (f" (slučajni setovi prosjek {kk['prosjek']}, p95 "
                                                              f"{kk['p95']}, udio setova s toliko {kk['udio_kontrola_ge']})"
                                                              if kk else ""))
        out.append(f"zajednički pozivi u 24 h ({z['racuna_s_pozivima']} računa, {z.get('kontrola_setova', 0)} "
                   f"kontrolnih setova): " + "; ".join(parts))
    i = res.get("ishod") or {}
    if i.get("oni"):
        a, b = i["oni"], i["ostali"]
        out.append(f"ishod prvih poziva: oni n={a['poziva']}, medijan 24 h {_pct(a['r24h_med'])}, 2x {_pct(a['udio_2x'])}, "
                   f"rug {_pct(a['udio_rug'])}, već napumpan {_pct(a['udio_vec_napumpan'])}; ostali n={b['poziva']}, "
                   f"medijan {_pct(b['r24h_med'])}, 2x {_pct(b['udio_2x'])}, rug {_pct(b['udio_rug'])}, već napumpan "
                   f"{_pct(b['udio_vec_napumpan'])}")
    kp = res.get("kreatora_poznato") or {}
    if kp:
        out.append(f"kreatori: poznat za {kp['s_kreatorom']} od {kp['tokena']} tokena; kreatora s 2+ tokena tih računa "
                   f"{len(res.get('kreatori') or [])}; launchpadi {res.get('launchpadi')}")
    pr = res.get("prije_poziva") or {}
    if pr:
        out.append(f"kupci prije poziva: tokena s izmjerenim kupcima {pr.get('tokena_s_kupcima', 0)} od "
                   f"{pr.get('tokena', 0)}; novčanika koji su kupili prije poziva 2+ ovih računa "
                   f"{len(pr.get('kupci_prije') or [])}; povezanih novčanika (precall_links) s 2+ računa "
                   f"{len(pr.get('veze') or [])}")
    g = res.get("grupe") or {}
    out.append(f"grupe callera s njima {len(g.get('grupe') or [])}, plaćene mreže {len(g.get('mreze') or [])}; "
               f"računa s poznatim novčanikom {len(res.get('novcanici') or [])}")
    ob = res.get("objave")
    if ob:
        out.append(f"objave zadnjih {FETCH_DAYS} dana: računa {ob['racuna']}, objava {ob['objava']}, s adresom "
                   f"{ob['s_adresom']}; tickera koje je objavilo 3+ računa {len(res.get('tickeri') or [])}")
    lists = [("racuni", [{k: a[k] for k in ("racun", "usd", "poziva", "tokena", "zadnji")} for a in
                         res.get("racuni") or []]),
             ("zadnji_pozivi", [{"racun": a["racun"], "z": [(x["simbol"] or x["token"][:6], x["kad"], x["max24"])
                                                             for x in a["zadnji_pozivi"]]}
                                for a in res.get("racuni") or [] if a["zadnji_pozivi"]]),
             ("kampanje", res.get("kampanje")), ("prvi_u_kampanjama", res.get("prvi_u_kampanjama")),
             ("kreatori", res.get("kreatori")), ("kupci_prije", pr.get("kupci_prije")),
             ("veze_prije", pr.get("veze")), ("grupe", g.get("grupe")), ("mreze", g.get("mreze")),
             ("novcanici", res.get("novcanici")), ("tickeri", res.get("tickeri"))]
    for name, rows in lists:
        if not rows:
            continue
        chunk, part = [], 1
        for r in rows:
            s = json.dumps(r, ensure_ascii=False, separators=(",", ":"))
            if chunk and len("; ".join(chunk)) + len(s) > LINE_MAX - 60:
                out.append(f"lista {name} [{part}]: " + "; ".join(chunk))
                chunk, part = [], part + 1
            chunk.append(s)
        if chunk:
            out.append(f"lista {name} [{part}]: " + "; ".join(chunk))
    out.append(f"gotovo za {res.get('secs')} s")
    return [PREFIX + x[:LINE_MAX] for x in out]


def save(res, path=None):
    p = path or out_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, p)
    return p


def fresh(path=None, now=None, max_age_h=MAX_AGE_H):
    try:
        return (now or time.time()) - os.path.getmtime(path or out_path()) < max_age_h * 3600
    except OSError:
        return False


def job(now=None, log=print, night=None, kol_con=None):
    """The scheduled check: the fetch until it is done, then the analysis every MAX_AGE_H hours (and once right after
    the fetch finishes)."""
    if night is None:
        night = in_night()
    if night:
        return 0
    from kol import store
    con = kol_con or store.connect()
    try:
        st = _kv(con, "bubblemaps_fetch") or {}
        just = False
        if not st.get("finished"):
            just = fetch(con, now=now, log=log)
    finally:
        if kol_con is None:
            con.close()
    if fresh(now=now) and not just:
        return 0
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass
    res = analyze(now=now)
    save(res)
    for ln in lines(res):
        log(ln)
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "job"
    if cmd == "now":
        res = analyze()
        save(res)
        for ln in lines(res):
            print(ln, flush=True)
        return 0
    return job(log=lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
