"""Nalazi (15.12.2026, vlasnik: "Zar ne znači to da nešto krivo radiš? ... valjda mora postojati jedan trader koji je
profitabilan, ili 10 njih"; "Napravi taj izračun na serveru i deployaj ga").

One read-only pass over what the night jobs already measured, so the owner sees who is in profit, who is copyable and
WHY the strict verdicts reject most sources. Parts:

  kopirljivost  kopirljivost.db table kopirljivost (one row per source and delay, wallets/kopirljivost.py): the verdict
                counts, the copyable wallets, and the reasons the rest fail, split so a hole in OUR data is not read as
                a fact about the trader:
                  malo_signala   fewer than MIN_N signals in the window
                  rupe           MIN_N+ signals, but more than half of the buys had no stored price at our entry
                                 (we did not record the price; that does not prove the trade could not be copied)
                  rupe_plus      rupe, and the buys we could price were in the plus (10+ priced, mean and newer third)
                  samo_medijan   verdict "nije" ONLY because of the median rule: the mean, the low end of the 90 %
                                 interval and the newer third are all above zero, the median is not (many small losses
                                 and a few big wins, the usual shape of a good meme-coin trader)
  vlastiti      wallets.db wallets.stats (wallets/pnl.score) of every scored wallet: in profit on his own closed trades
                (10+ closed), split by style: bot / sniper (fast, not copyable by hand) and scalper / swing
  dokazani      wallets.db dokazani, the latest pass: in profit before AND after the cut (wallets/dokazani.py)
  influenceri   minute.db through kol/tpsl: every account with 10+ measured calls in 30 days, the exit chosen on the
                older two thirds and checked on the newer third (kol/tpsl.decide). The public table holds every call
                24 h; this asks whether ANY of the 25 target/stop exits within the first hour pays
  kitovi        the Hyperliquid accounts the whale table reads (makro_sit.db kv hl_kitovi_adrese): their own result
                from Hyperliquid's free, keyless portfolio endpoint (day, week, month, all time)

Nothing here trades, selects a source or changes a setting; no paid call (Hyperliquid's info endpoint is free).
Output: DATA_DIR/nalazi.json (or next to this file) and "nalazi:" lines in the log.
Job (run_sched every 60 min, light): computes when the file is missing or older than MAX_AGE_H, never in the night
window (ops/heavy.NIGHT, 01-06 Zagreb), where the heavy jobs write these databases.

    python3 research/nalazi.py job     # the scheduled check
    python3 research/nalazi.py now     # compute at once (any hour), print the lines
"""
import heapq
import json
import os
import sqlite3
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PREFIX = "nalazi: "
MAX_AGE_H = 20
MIN_N = 20            # wallets/kopirljivost.MIN_N
MAX_MISSED = 0.5      # wallets/kopirljivost.MAX_MISSED
DELAYS = (5, 30, 120)
LIST_DELAY = 30
TOP = 25
OWN_MIN_CLOSED = 10
INF_MIN_N = 10        # kol/tpsl.MIN_N
HL_PACE_S = 1.5       # the portfolio read weighs 20 of Hyperliquid's 1200 a minute: 40 a minute stays well under
HL_MAX = 120
LINE_MAX = 1800


def out_path():
    data = os.environ.get("DATA_DIR")
    base = data if data and os.path.isdir(data) else HERE
    return os.path.join(base, "nalazi.json")


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
        con.execute("PRAGMA query_only=1")
        return con
    except sqlite3.Error:
        return None


def _r(x, nd=4):
    return None if x is None else round(float(x), nd)


# ---------- kopirljivost ------------------------------------------------------------------------------------------

CAT_SQL = f"""
SELECT kind, delay,
  SUM(verdict = 'kopirljivo'),
  SUM(verdict = 'nije'),
  SUM(verdict = 'malo'),
  SUM(verdict = 'malo' AND n_sig < {MIN_N}),
  SUM(verdict = 'malo' AND n_sig >= {MIN_N} AND n_sig > 0 AND 1.0 * n_missed / n_sig > {MAX_MISSED}),
  SUM(verdict = 'malo' AND n_sig >= {MIN_N} AND n_sig > 0 AND 1.0 * n_missed / n_sig > {MAX_MISSED}
      AND n >= 10 AND mean > 0 AND newer_mean > 0),
  SUM(verdict = 'nije' AND ci_lo > 0 AND newer_mean > 0 AND med <= 0),
  SUM(n_sig), SUM(n_missed), SUM(n),
  SUM(mean > 0 AND n >= 10),
  SUM(n >= 10)
FROM kopirljivost GROUP BY kind, delay"""
CAT_KEYS = ("kopirljivo", "nije", "malo", "malo_signala", "rupe", "rupe_plus", "samo_medijan", "signala", "bez_cijene",
            "s_cijenom", "plus_10", "izvora_10")
ROW_COLS = ("source", "n_sig", "n_missed", "n", "med", "mean", "win", "ci_lo", "ci_hi", "newer_mean", "cost_med",
            "lag_med")


def _src_rows(con, where, order, limit=TOP, kind="novcanik", delay=LIST_DELAY):
    cols = ", ".join(ROW_COLS)
    q = f"SELECT {cols} FROM kopirljivost WHERE kind = ? AND delay = ? AND ({where}) ORDER BY {order} LIMIT ?"
    out = []
    for r in con.execute(q, (kind, delay, limit)):
        d = dict(zip(ROW_COLS, r))
        for k in ("med", "mean", "win", "ci_lo", "ci_hi", "newer_mean", "cost_med"):
            d[k] = _r(d[k])
        d["lag_med"] = _r(d["lag_med"], 1)
        out.append(d)
    return out


def kopirljivost(path=None):
    if path is None:
        from wallets import kopirljivost as K
        path = K.db_path()
    con = _ro(path)
    if con is None:
        return {"error": "kopirljivost.db nije dostupna"}
    try:
        res = {"counts": {}}
        for row in con.execute(CAT_SQL):
            kind, delay, vals = row[0], int(row[1]), row[2:]
            res["counts"].setdefault(kind, {})[str(delay)] = {k: int(v or 0) for k, v in zip(CAT_KEYS, vals)}
        try:
            z = con.execute("SELECT value FROM kv WHERE key = 'zadnji'").fetchone()
            res["zadnji"] = json.loads(z[0]) if z else None
        except (sqlite3.Error, ValueError, TypeError):
            res["zadnji"] = None
        res["kopirljivi"] = _src_rows(con, "verdict = 'kopirljivo'", "ci_lo DESC")
        res["kopirljivi_sva_kasnjenja"] = [r[0] for r in con.execute(
            "SELECT source FROM kopirljivost WHERE kind = 'novcanik' AND verdict = 'kopirljivo' GROUP BY source "
            "HAVING COUNT(DISTINCT delay) = 3")]
        res["samo_medijan"] = _src_rows(con, "verdict = 'nije' AND ci_lo > 0 AND newer_mean > 0 AND med <= 0",
                                        "ci_lo DESC", 15)
        res["rupe_plus"] = _src_rows(
            con, f"verdict = 'malo' AND n_sig >= {MIN_N} AND 1.0 * n_missed / n_sig > {MAX_MISSED} AND n >= 10 "
                 "AND mean > 0 AND newer_mean > 0", "n DESC, mean DESC", 15)
        res["influenceri_10"] = _src_rows(con, "n >= 10", "mean DESC", 15, kind="influencer")
        return res
    except sqlite3.Error as e:
        return {"error": f"{type(e).__name__}: {e}"[:200]}
    finally:
        con.close()


# ---------- wallets.db: own results, proven twice -----------------------------------------------------------------

OWN_KEEP = ("closed", "win_rate", "closed_pnl_sol", "roi_on_cost", "profit_factor", "median_roi", "top_trade_share",
            "median_hold_min", "trades_per_day", "last_trade_days", "median_buy_sol", "bag_share", "style")


def _group(style):
    return "bot_sniper" if style in ("bot", "sniper") else "covjek"


def vlastiti(path=None, wanted=()):
    """Counts of scored wallets in profit on their own closed trades, the top of each group, and the stats of the
    `wanted` wallets (the listed copyable ones)."""
    if path is None:
        from wallets import store as wstore
        path = wstore.DB
    con = _ro(path)
    if con is None:
        return {"error": "wallets.db nije dostupna"}, {}
    wanted = set(wanted)
    cnt = {"ocijenjeno": 0, "s_10_zatvorenih": 0}
    by = {g: {"ukupno": 0, "u_plusu": 0, "u_plusu_aktivni_7d": 0, "zbroj_plus_sol": 0.0} for g in ("bot_sniper", "covjek")}
    tops = {g: [] for g in by}
    info = {}
    try:
        cur = con.execute("SELECT wallet, stats, labels FROM wallets WHERE scored_at IS NOT NULL AND stats IS NOT NULL")
        for wallet, st, labels in cur:
            cnt["ocijenjeno"] += 1
            try:
                s = json.loads(st)
            except (ValueError, TypeError):
                continue
            if not isinstance(s, dict):
                continue
            if wallet in wanted:
                info[wallet] = {k: s.get(k) for k in OWN_KEEP}
                try:
                    info[wallet]["labels"] = json.loads(labels or "[]")
                except (ValueError, TypeError):
                    info[wallet]["labels"] = []
            if (s.get("closed") or 0) < OWN_MIN_CLOSED:
                continue
            cnt["s_10_zatvorenih"] += 1
            g = _group(s.get("style"))
            b = by[g]
            b["ukupno"] += 1
            pnl = s.get("closed_pnl_sol") or 0
            if pnl > 0:
                b["u_plusu"] += 1
                b["zbroj_plus_sol"] += pnl
                if (s.get("last_trade_days") if s.get("last_trade_days") is not None else 999) <= 7:
                    b["u_plusu_aktivni_7d"] += 1
                item = (pnl, wallet, {k: s.get(k) for k in OWN_KEEP})
                if len(tops[g]) < 15:
                    heapq.heappush(tops[g], item)
                elif pnl > tops[g][0][0]:
                    heapq.heapreplace(tops[g], item)
        for g in by:
            by[g]["zbroj_plus_sol"] = round(by[g]["zbroj_plus_sol"], 2)
        top = {g: [dict(wallet=w, **d) for _p, w, d in sorted(tops[g], key=lambda x: -x[0])] for g in tops}
        return {"counts": cnt, "po_stilu": by, "top": top}, info
    except sqlite3.Error as e:
        return {"error": f"{type(e).__name__}: {e}"[:200]}, info
    finally:
        con.close()


def dokazani(path=None):
    if path is None:
        from wallets import store as wstore
        path = wstore.DB
    con = _ro(path)
    if con is None:
        return {"error": "wallets.db nije dostupna"}
    try:
        a = con.execute("SELECT MAX(as_of) FROM dokazani").fetchone()[0]
        if not a:
            return {"as_of": None}
        n, passed = con.execute("SELECT COUNT(*), SUM(passed) FROM dokazani WHERE as_of = ?", (a,)).fetchone()
        cols = ("wallet", "closed_before", "realized_before", "win_before", "closed_after", "realized_after", "win_after")
        rows = [dict(zip(cols, r)) for r in con.execute(
            f"SELECT {', '.join(cols)} FROM dokazani WHERE as_of = ? AND passed = 1 ORDER BY realized_after DESC "
            "LIMIT 15", (a,))]
        for r in rows:
            for k in ("realized_before", "realized_after", "win_before", "win_after"):
                r[k] = _r(r[k], 3)
        return {"as_of": int(a), "ocijenjeno": int(n or 0), "proslo": int(passed or 0), "top": rows}
    except sqlite3.Error as e:
        return {"error": f"{type(e).__name__}: {e}"[:200]}
    finally:
        con.close()


# ---------- influencers: an exit inside the first hour ------------------------------------------------------------

def influenceri(path=None, now=None):
    from kol import minute, tpsl
    p = path or minute.db_path()
    con = _ro(p)
    if con is None:
        return {"error": "minute.db nije dostupna"}
    try:
        rws = tpsl.rows(con, None, tpsl.DAYS, now)
        pool = (tpsl.load_pool(con) or {}).get("pairs")
    except sqlite3.Error as e:
        return {"error": f"{type(e).__name__}: {e}"[:200]}
    finally:
        con.close()
    per = {}
    for r in rws:
        per.setdefault(r["handle"], []).append(r)
    cnt = {"racuna": len(per), "s_10": 0, "prolazi": 0, "ne_isplati": 0, "nedokazano": 0, "plus_prosjek": 0}
    res = []
    for h, rs in per.items():
        if len(rs) < INF_MIN_N:
            continue
        cnt["s_10"] += 1
        d = tpsl.decide(rs, pool)
        if d.get("ok"):
            cnt["prolazi"] += 1
        elif (d.get("ev_raw") or 0) > 0:
            cnt["nedokazano"] += 1
        else:
            cnt["ne_isplati"] += 1
        if (d.get("ev_raw") or 0) > 0:
            cnt["plus_prosjek"] += 1
        res.append({"handle": h, "ok": d.get("ok"), "n": d.get("n"), "tp": d.get("tp"), "sl": d.get("sl"),
                    "ev": _r(d.get("ev"), 2), "ev_raw": _r(d.get("ev_raw"), 2), "ev_new": _r(d.get("ev_new"), 2),
                    "lo": _r(d.get("lo"), 2), "win": _r(d.get("win"), 3)})
    res.sort(key=lambda x: (x["ok"] is True, x["ev_raw"] or -999), reverse=True)
    return {"counts": cnt, "dani": tpsl.DAYS, "top": res[:15]}


# ---------- Hyperliquid whales: their own result ------------------------------------------------------------------

HL_WINDOWS = ("day", "week", "month", "allTime")


def hl_pnl(answer):
    """{window: pnl USD, 'value': account value USD} from one portfolio answer ([[window, {pnlHistory, ...}], ...]);
    a window that is missing or malformed is left out."""
    out = {}
    for item in answer or ():
        try:
            win, body = item[0], item[1]
        except (TypeError, IndexError, KeyError):
            continue
        if win not in HL_WINDOWS or not isinstance(body, dict):
            continue
        ph = body.get("pnlHistory") or []
        try:
            if ph:
                out[win] = float(ph[-1][1]) - float(ph[0][1])
            if win == "allTime" and body.get("accountValueHistory"):
                out["value"] = float(body["accountValueHistory"][-1][1])
        except (TypeError, ValueError, IndexError):
            continue
    return out


def kitovi(path=None, fetch=None, sleep=time.sleep, max_n=HL_MAX):
    from makrosit import collect as C
    con = _ro(path or C.DB)
    if con is None:
        return {"error": "makro_sit.db nije dostupna"}
    try:
        r = con.execute("SELECT v FROM kv WHERE k = 'hl_kitovi_adrese'").fetchone()
        addrs = (json.loads(r[0]) or {}).get("a") or [] if r else []
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        addrs = []
    finally:
        con.close()
    addrs = [a for a in addrs if isinstance(a, str) and a.startswith("0x")][:max_n]
    if not addrs:
        return {"error": "nema spremljenih adresa kitova"}
    fetch = fetch or (lambda a: C._json(C.HL, body={"type": "portfolio", "user": a}))
    got, errors = [], 0
    for i, a in enumerate(addrs):
        if i:
            sleep(HL_PACE_S)
        try:
            p = hl_pnl(fetch(a))
        except Exception:  # noqa: BLE001 - one account must not stop the rest
            errors += 1
            continue
        if p:
            got.append(dict(addr=a, **{k: _r(v, 0) for k, v in p.items()}))
    cnt = {"adresa": len(addrs), "procitano": len(got), "greske": errors}
    for w in HL_WINDOWS:
        vals = [g[w] for g in got if g.get(w) is not None]
        cnt[w] = {"n": len(vals), "u_plusu": sum(1 for v in vals if v > 0),
                  "medijan": _r(statistics.median(vals), 0) if vals else None, "zbroj": _r(sum(vals), 0) if vals else None}
    both = [g for g in got if (g.get("month") or 0) > 0 and (g.get("allTime") or 0) > 0]
    cnt["plus_mjesec_i_ukupno"] = len(both)
    top = sorted(got, key=lambda g: g.get("month") if g.get("month") is not None else -1e18, reverse=True)
    return {"counts": cnt, "top_mjesec": top[:12], "dno_mjesec": top[-5:][::-1] if len(top) > 12 else []}


# ---------- the pass ----------------------------------------------------------------------------------------------

def compute(now=None, log=print, hl=True):
    now = int(now or time.time())
    t0 = time.time()
    res = {"v": 1, "ts": now}
    res["kopirljivost"] = kopirljivost()
    wanted = [r["source"] for r in res["kopirljivost"].get("kopirljivi", [])]
    wanted += [r["source"] for r in res["kopirljivost"].get("samo_medijan", [])]
    wanted += [r["source"] for r in res["kopirljivost"].get("rupe_plus", [])]
    own, info = vlastiti(wanted=wanted)
    res["vlastiti"] = own
    for part in ("kopirljivi", "samo_medijan", "rupe_plus"):
        for r in res["kopirljivost"].get(part, []):
            s = info.get(r["source"]) or {}
            r["stil"] = s.get("style")
            r["vlastiti_pnl_sol"] = s.get("closed_pnl_sol")
            r["zatvorenih"] = s.get("closed")
            r["oznake"] = s.get("labels")
    res["dokazani"] = dokazani()
    try:
        res["influenceri"] = influenceri(now=now)
    except Exception as e:  # noqa: BLE001
        res["influenceri"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    if hl:
        try:
            res["kitovi"] = kitovi()
        except Exception as e:  # noqa: BLE001
            res["kitovi"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    res["secs"] = round(time.time() - t0, 1)
    return res


def _pct(x):
    return "?" if x is None else f"{x * 100:+.1f} %"


def lines(res):
    """The log lines: plain sentences first, then the lists (each line at most LINE_MAX characters)."""
    out = []
    k = res.get("kopirljivost") or {}
    for kind, name in (("novcanik", "novčanici"), ("influencer", "influenceri")):
        c = (k.get("counts") or {}).get(kind) or {}
        for d in DELAYS:
            x = c.get(str(d))
            if not x:
                continue
            sig = x["signala"] or 1
            out.append(f"kopirljivost {name} {d} s: kopirljivo {x['kopirljivo']}, nije {x['nije']} (od toga samo zbog "
                       f"medijana {x['samo_medijan']}), premalo {x['malo']} (malo signala {x['malo_signala']}, više od "
                       f"pola kupnji bez naše cijene {x['rupe']}, od njih u plusu na izmjerenima {x['rupe_plus']}); "
                       f"bez cijene {x['bez_cijene']} od {x['signala']} signala ({x['bez_cijene'] / sig:.0%}); "
                       f"s 10+ izmjerenih {x['izvora_10']}, od njih prosjek u plusu {x['plus_10']}")
    o = res.get("vlastiti") or {}
    if o.get("counts"):
        b, h = o["po_stilu"]["bot_sniper"], o["po_stilu"]["covjek"]
        out.append(f"vlastiti rezultat: ocijenjeno {o['counts']['ocijenjeno']}, s 10+ zatvorenih "
                   f"{o['counts']['s_10_zatvorenih']}; botovi i snajperi {b['u_plusu']} od {b['ukupno']} u plusu "
                   f"(aktivni 7 d {b['u_plusu_aktivni_7d']}, zbroj +{b['zbroj_plus_sol']} SOL); ostali {h['u_plusu']} "
                   f"od {h['ukupno']} (aktivni 7 d {h['u_plusu_aktivni_7d']}, zbroj +{h['zbroj_plus_sol']} SOL)")
    dk = res.get("dokazani") or {}
    if dk.get("as_of"):
        out.append(f"dokazani dvaput: {dk['proslo']} od {dk['ocijenjeno']}")
    inf = res.get("influenceri") or {}
    if inf.get("counts"):
        c = inf["counts"]
        out.append(f"influenceri izlaz u prvom satu ({inf['dani']} d): računa {c['racuna']}, s 10+ poziva {c['s_10']}, "
                   f"prolazi {c['prolazi']}, prosjek u plusu ali nedokazano {c['nedokazano']}, ne isplati se "
                   f"{c['ne_isplati']}")
    kt = res.get("kitovi") or {}
    if kt.get("counts"):
        c = kt["counts"]
        parts = [f"{w} {c[w]['u_plusu']}/{c[w]['n']} u plusu (medijan {c[w]['medijan']} $)" for w in HL_WINDOWS
                 if c.get(w)]
        out.append(f"kitovi Hyperliquid: pročitano {c['procitano']} od {c['adresa']}; " + "; ".join(parts)
                   + f"; u plusu i ovaj mjesec i ukupno {c['plus_mjesec_i_ukupno']}")
    for key in ("kopirljivost", "vlastiti", "dokazani", "influenceri", "kitovi"):
        e = (res.get(key) or {}).get("error")
        if e:
            out.append(f"{key}: greška {e}")
    # the lists, compact JSON
    lists = [("kopirljivi_30s", k.get("kopirljivi")), ("samo_medijan", k.get("samo_medijan")),
             ("rupe_plus", k.get("rupe_plus")), ("influenceri_kopirljivost", k.get("influenceri_10")),
             ("vlastiti_covjek", (o.get("top") or {}).get("covjek")),
             ("vlastiti_bot_sniper", (o.get("top") or {}).get("bot_sniper")),
             ("dokazani", dk.get("top")), ("influenceri_tpsl", inf.get("top")),
             ("kitovi_mjesec", kt.get("top_mjesec")), ("kitovi_dno", kt.get("dno_mjesec"))]
    for name, rows in lists:
        if not rows:
            continue
        chunk, part = [], 1
        for r in rows:
            s = json.dumps(r, ensure_ascii=False, separators=(",", ":"))
            if chunk and len(", ".join(chunk)) + len(s) > LINE_MAX - 60:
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
    p = path or out_path()
    try:
        return (now or time.time()) - os.path.getmtime(p) < max_age_h * 3600
    except OSError:
        return False


def in_night(now=None):
    """True in 01-06 Zagreb (the owner's window for the heavy jobs, which write the databases read here). Its own
    check: ops/heavy.night_now() answers True when no window is configured, which here would mean "never run"."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    t = dt.datetime.fromtimestamp(now or time.time(), dt.timezone.utc).astimezone(ZoneInfo("Europe/Zagreb"))
    return 1 <= t.hour < 6


def job(now=None, log=print, night=None):
    """The scheduled check: 0 when nothing was due or the pass finished."""
    if night is None:
        night = in_night()
    if night or fresh(now=now):
        return 0
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass
    res = compute(now=now, log=log)
    save(res)
    for ln in lines(res):
        log(ln)
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "job"
    if cmd == "now":
        res = compute()
        save(res)
        for ln in lines(res):
            print(ln, flush=True)
        return 0
    return job(log=lambda s: print(s, flush=True))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
