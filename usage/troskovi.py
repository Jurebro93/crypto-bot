"""Tjedni pregled troška koji se sam puni (8.12.2026., revizija, prijedlog 13; CLAUDE.md 6.11.: "svaki tjedan u
izvještaju navedi trošak po izvoru i što je od toga donijelo odluku ili trade").

One row per external source (Helius, CoinGecko main key, CoinGecko hackathon key, twitterapi.io, Apify, OpenAI,
Anthropic, xAI, PumpPortal, Render, Birdeye) with:
  tjedan      units of the last 7 whole UTC days from our own meters (usage/daily rows in usage.db daily_cost; the
              hackathon key from longtail's own calls table)
  mjesec      units since the start of the UTC calendar month (Helius / Apify: of the provider's billing cycle when an
              account reading exists, then the provider's own number)
  usd         the dollar figure and its kind, never presented as invoiced:
                "izmjereno"  booked by our meter in $ (X, OpenAI, Anthropic, Apify)
                "plan"       the monthly price of a fixed plan from usage/izvori.json ("cijena plana, nije mjereno")
                "procjena"   PumpPortal SOL at today's cached SOL price
  strop       the configured cap (X: usage/xbudzet's day and month cap as the process sees them, env included;
              OpenAI / Anthropic / PumpPortal: day caps; Helius / Apify / CoinGecko: plan or account limit)
  dosezanje   the day the cap or plan is reached at the week's pace, or why there is none
  stanje      what we know of the provider's balance (only readings that already exist; no new call)
  procitano   which tables the source filled this week and who reads them (fixed list, counted rows); "nije mjereno"
              where the code cannot tie the calls to a table

Warnings (upozorenja; one line each, the morning report and the weekly section):
  strop       a source that will reach its cap or plan before its period ends at this pace (not for a source that is
              spent to its cap on purpose: izvori.json do_stropa)
  izvan       the provider's account grew this week while our meter counted much less (Helius, Apify)
  brojac      a meter that stopped: the daily cost row of yesterday is missing, a source that counted on most days
              counted nothing on the last two, a source whose meter reported an error, an account reading gone stale

Read-only on every database; no network; never raises out of tablica() / upozorenja() (None / [] on failure).
"""
import ast
import calendar
import json
import os
import sqlite3
import time

DAY = 86400
NM = "nije mjereno"
CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "izvori.json")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (key, name, unit) in the table's order
IZVORI = (("helius", "Helius", "kredita"), ("coingecko", "CoinGecko (glavni ključ)", "poziva"),
          ("coingecko_hackathon", "CoinGecko (hackathon ključ)", "poziva"), ("twitterapi", "X (twitterapi.io)", "$"),
          ("apify", "Apify", "$"), ("openai", "OpenAI", "$"), ("anthropic", "Anthropic (Claude)", "$"),
          ("xai", "xAI (Grok)", "-"), ("pumpportal", "PumpPortal", "SOL"), ("render", "Render (server)", "-"),
          ("birdeye", "Birdeye", "CU"))
METERED = ("helius", "coingecko", "twitterapi", "apify", "openai", "anthropic", "pumpportal")

# what each source fills (database file under DATA_DIR, table, time columns) and who reads it, in plain words.
# Checked against the code 8.12.: kol/chainwatch.py writes hype.db chain_trades (Helius webhook); insajderi/ reads
# i2_part; wallets/ writes wallet_trades; live/store.py live_trades (PumpPortal stream); kol.db calls and makroinf.db
# tweets / calls (twitterapi.io); tokenstranice.db opinions (OpenAI); trade.db vijece_ocjene (council, both
# members); longtail_data/survival.db pools (hackathon key, ui/longtailpub.py).
# 10.12. (Helius plan, review): the night job longtail/firstbuyers.py fills fb_read (its own reads only: src 'helius';
# the 'gecko' rows cost no Helius credit) and early30; an optional 5th item is a filter on the rows.
CITANJE = {
    "helius": ((("hype.db", "chain_trades", ("ts",), "kupnje i prodaje praćenih novčanika"),
                ("insajderi.db", "i2_part", ("buy_ts",), "kupnje insajdera"),
                ("wallets.db", "wallet_trades", ("ts",), "tradeovi novčanika"),
                ("longtail_data/survival.db", "fb_read", ("read_ts",), "prvi kupci bondanja", "src = 'helius'"),
                ("longtail_data/survival.db", "early30", ("read_ts",), "prvih 30 minuta uzorka bondanja")),
               "praćenje novčanika (demo kopiranje, Novčanici prije pumpe, stranica Novčanici); hackathon stranice, "
               "tracker i provjera tokena (prvi kupci, prvih 30 minuta)"),
    "coingecko": ((), "cijene i popis midcapova (demo ulazi), graf povijesti, druge cijene"),
    "coingecko_hackathon": ((("longtail_data/survival.db", "pools", ("first_seen_ts", "created_ts"),
                              "novi bondani tokeni"),),
                            "Graduation Survival Tracker (javna stranica preživljavanja nakon bondanja)"),
    "twitterapi": ((("kol.db", "calls", ("ts",), "pozivi influencera"),
                    ("makroinf.db", "tweets", ("ts",), "objave makro influencera")),
                   "pozivi influencera (/kol, moć poziva) i makro influenceri"),
    "apify": ((), None),
    "openai": ((("tokenstranice.db", "opinions", ("ts",), "AI mišljenja na stranicama tokena"),
                ("makroinf.db", "calls", ("ts",), "pozivi makro influencera"),
                ("trade.db", "vijece_ocjene", ("ts",), "ocjene vijeća")),
               "mišljenje AI-ja na stranicama tokena, pozivi makro influencera, vijeće"),
    "anthropic": ((("trade.db", "vijece_ocjene", ("ts",), "ocjene vijeća"),), "vijeće (zajedno s OpenAI-jem)"),
    "pumpportal": ((("hype.db", "live_trades", ("ts",), "tradeovi novih tokena"),),
                   "tok tradeova novih tokena (skener, demo praćenje)"),
    "render": ((), "sve stranice i svi poslovi (server, ne izvor podataka)"),
    "xai": ((), "bot ga ne poziva"),
    "birdeye": ((), "insajderi i dugoročni tokeni"),
}


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _dm(ts):
    return time.strftime("%d.%m.", time.gmtime(ts))


def config():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _data_dir():
    d = os.environ.get("DATA_DIR")
    return d if d and os.path.isdir(d) else ROOT


def _ro(path):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def month_start(ts):
    t = time.gmtime(ts)
    return calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0))


def month_end(ts):
    t = time.gmtime(ts)
    y, m = (t.tm_year + 1, 1) if t.tm_mon == 12 else (t.tm_year, t.tm_mon + 1)
    return calendar.timegm((y, m, 1, 0, 0, 0))


# ---------- what one daily row says per source ------------------------------------------------------------------------

def units(d, key):
    """(units, $ or None) of one usage/daily row for one source; None when the row has nothing for it."""
    g = lambda k: d.get(k) if isinstance(d.get(k), dict) else None  # noqa: E731
    if key == "twitterapi":
        tw = g("twitterapi")
        return None if tw is None or "usd" not in tw else (_f(tw.get("usd")), _f(tw.get("usd")))
    if key == "openai":
        oa, vj = g("openai"), g("vijece")
        if oa is None and vj is None:
            return None
        x = _f((oa or {}).get("usd")) + _f((vj or {}).get("openai_usd"))
        return x, x
    if key == "anthropic":
        ai, vj = g("ai"), g("vijece")
        if ai is None and vj is None:
            return None
        x = _f((ai or {}).get("usd")) + _f((vj or {}).get("claude_usd"))
        return x, x
    if key == "helius":
        he = g("helius")
        return None if he is None or "krediti_bot" not in he else (_f(he.get("krediti_bot")), None)
    if key == "coingecko":
        cg = g("coingecko")
        return None if cg is None or "kljuc" not in cg else (_f(cg.get("kljuc")), None)
    if key == "pumpportal":
        pp = g("pumpportal")
        return None if pp is None or "sol" not in pp else (_f(pp.get("sol")), None)
    if key == "apify":
        ap = g("apify")
        return None if ap is None or "usd_bot" not in ap else (_f(ap.get("usd_bot")), _f(ap.get("usd_bot")))
    return None


def _error(d, key):
    parts = {"openai": ("openai", "vijece"), "anthropic": ("ai", "vijece")}.get(key, (key,))
    return any(isinstance(d.get(p), dict) and d[p].get("greska") for p in parts)


def _account(d, key):
    """The account part of a daily row (Helius / Apify: racun {used, lim, ts, dan, stale}) or None."""
    x = d.get(key) if isinstance(d.get(key), dict) else None
    acc = (x or {}).get("racun")
    return acc if isinstance(acc, dict) else None


# ---------- caps --------------------------------------------------------------------------------------------------------

def _x_caps():
    try:
        from usage import xbudzet
        return xbudzet.day_cap(), xbudzet.month_cap()
    except Exception:  # noqa: BLE001
        return None, None


def _openai_day_cap():
    """Sum of the OpenAI day caps that run: macro influencers (makroinf day_openai_usd, its topics inside it), the token
    pages' opinions, the council member, the home screen's conclusion (23.12.). The critic is off (27.11.) and has its own switch."""
    total, have = 0.0, False
    for fn in (lambda: __import__("makroinf.store", fromlist=["x"]).config().get("day_openai_usd"),
               lambda: __import__("tokenstranice.misljenje", fromlist=["x"]).DAY_USD,
               lambda: __import__("vijece.store", fromlist=["x"]).strop("openai"),
               lambda: __import__("makrosit.zakljucak", fromlist=["x"]).day_usd()):
        try:
            v = fn()
            if v is not None:
                total, have = total + float(v), True
        except Exception:  # noqa: BLE001
            pass
    return total if have else None


def _claude_day_cap():
    try:
        from vijece import store
        return float(store.strop("claude"))
    except Exception:  # noqa: BLE001
        return None


def _pp_day_cap():
    try:
        return int(os.environ.get("LIVE_MAX_TRADES_DAY", "20000"))
    except ValueError:
        return 20000


def _budget():
    try:
        from usage import watch
        return watch.config()
    except Exception:  # noqa: BLE001
        return {}


# ---------- the hackathon key (longtail) ------------------------------------------------------------------------------

def _longtail_path():
    try:
        from longtail import store
        return store.path()
    except Exception:  # noqa: BLE001
        return os.path.join(_data_dir(), "longtail_data", "survival.db")


def hackathon(now, path=None):
    """{"dani": {day: calls}, "mjesec_racun": used this month by /key or None}; None without the database.
    22.12.: from kv own:since on (longtail/vlastiti.py) the tracker's calls are made with our own key and are already in
    the CoinGecko row (the shared day file), so here they are left out, and the old key's last reading counts only in
    its own month."""
    con = _ro(path or _longtail_path())
    if con is None:
        return None
    try:
        try:
            dani = {d: int(n or 0) for d, n in con.execute(
                "SELECT day, SUM(n) FROM calls WHERE day >= ? GROUP BY day", (_day(now - 40 * DAY),))}
        except sqlite3.Error:
            dani = {}
        acc, since = None, None
        try:
            r = con.execute("SELECT value FROM kv WHERE key = 'own:since'").fetchone()
            since = float(r[0]) if r else None
            if since:
                d0 = _day(since)
                r = con.execute("SELECT SUM(n) FROM own_calls WHERE day = ?", (d0,)).fetchone()
                dani = {d: n - (min(n, r[0] or 0) if d == d0 else 0) for d, n in dani.items() if d <= d0}
        except (sqlite3.Error, ValueError, TypeError):
            pass
        try:
            r = con.execute("SELECT value FROM kv WHERE key = 'key_usage'").fetchone()
            k = ast.literal_eval(r[0]) if r and r[0] and r[0].startswith("{") else {}
            if k.get("current_total_monthly_calls") is not None:
                acc = int(k["current_total_monthly_calls"])
            if since and _day(since)[:7] != _day(now)[:7]:
                acc = None
        except (sqlite3.Error, ValueError, SyntaxError, TypeError):
            acc = None
        return {"dani": dani, "mjesec_racun": acc}
    finally:
        con.close()


def _stop_at():
    try:
        return int(os.environ.get("LONGTAIL_STOP_AT", "499000"))
    except ValueError:
        return 499000


# ---------- the arithmetic ---------------------------------------------------------------------------------------------

def dosezanje(mtd, pace_day, cap, today0, end):
    """{"kada": ts or None, "prije_kraja": bool, "vec": bool} for a cap of a period ending at `end`; None without cap."""
    if not cap:
        return None
    if mtd >= cap:
        return {"kada": today0, "prije_kraja": True, "vec": True}
    if pace_day <= 0:
        return {"kada": None, "prije_kraja": False, "vec": False}
    t = today0 + (cap - mtd) / pace_day * DAY
    return {"kada": int(t), "prije_kraja": t < end, "vec": False}


def _n(x):
    return f"{int(round(x or 0)):,}".replace(",", ".")


def _usd(x):
    return f"{_f(x):,.2f}".replace(",", " ").replace(".", ",")


def fmt(x, unit):
    if x is None:
        return NM
    if unit == "$":
        return f"{_usd(x)} $"
    if unit == "SOL":
        return f"{_f(x):.3f} SOL".replace(".", ",")
    if unit in ("kredita", "poziva", "CU"):
        return f"{_n(x)} {unit}"
    return NM


# ---------- what was read ------------------------------------------------------------------------------------------------

def _written(spec, t0, t1):
    """Rows written in [t0, t1) (and matching the spec's filter, its 5th item, when it has one), or None when the
    table is not there."""
    db, table, cols = spec[:3]
    where = f" AND ({spec[4]})" if len(spec) > 4 and spec[4] else ""
    path = os.path.join(_data_dir(), db)
    if not os.path.exists(path):
        path = os.path.join(ROOT, db)
    con = _ro(path)
    if con is None:
        return None
    try:
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        col = next((c for c in cols if c in have), None)
        if not col:
            return None
        return int(con.execute(f"SELECT COUNT(*) FROM {table} WHERE {col} >= ? AND {col} < ?{where}",
                               (int(t0), int(t1))).fetchone()[0] or 0)
    except sqlite3.Error:
        return None
    finally:
        con.close()


def procitano(key, t0, t1):
    """Plain words: what the source filled in [t0, t1) and who reads it, from the fixed list (CITANJE)."""
    specs, readers = CITANJE.get(key, ((), None))
    if not specs:
        return readers if readers and key in ("render", "xai") else \
            f"{NM} (pozivi se ne vežu na jednu tablicu)" + (f"; čitaju: {readers}" if readers else "")
    parts, any_ = [], False
    for spec in specs:
        n = _written(spec, t0, t1)
        if n is None:
            parts.append(f"{spec[3]}: {NM}")
        else:
            any_ = True
            parts.append(f"{spec[3]}: {_n(n)} novih redaka")
    if not any_:
        return f"{NM} (nema tablica na ovom serveru); čitaju: {readers}"
    return "; ".join(parts) + f"; čitaju: {readers}"


# ---------- the table ---------------------------------------------------------------------------------------------------

def _rows(now, path):
    from usage import daily
    return daily.days(45, now, path)


def tablica(now=None, path=None, sol_usd=None, rows=None, lt=None, citanje=True):
    """{"od", "do", "dana", "izvori": [row], "zbroj": {...}, "upozorenja": [lines]}; None on any failure.
    rows: usage/daily rows (tests); lt: hackathon() (tests); citanje: count the tables (the weekly section)."""
    try:
        return _tablica(int(now or time.time()), path, sol_usd, rows, lt, citanje)
    except Exception as ex:  # noqa: BLE001 - the report never fails because of this
        print(f"trošak pregled: {type(ex).__name__}: {ex}", flush=True)
        return None


def _tablica(now, path, sol_usd, rows, lt, citanje):
    cfg = config()
    plans = cfg.get("planovi") or {}
    stanje = cfg.get("stanje") or {}
    today0 = now // DAY * DAY
    t0 = today0 - 7 * DAY
    m0, m1 = month_start(today0 - 1), month_end(today0 - 1)   # the month of yesterday (the last whole day)
    rows = _rows(now, path) if rows is None else rows
    rows = sorted((d for d in rows if (d.get("day") or "") < _day(today0)), key=lambda d: d.get("day") or "")
    week = [d for d in rows if (d.get("day") or "") >= _day(t0)]
    mon = [d for d in rows if (d.get("day") or "") >= _day(m0)]
    ndays = max(1, len(week))
    bud = _budget()
    if sol_usd is None:
        try:
            from trade import equity
            sol_usd = (equity.rates() or {}).get("sol_usd")
        except Exception:  # noqa: BLE001
            sol_usd = None
    lt = hackathon(now) if lt is None else lt
    out, warn = [], []
    for key, name, unit in IZVORI:
        r = {"kljuc": key, "izvor": name, "jedinica": unit, "tjedan": None, "mjesec": None, "usd_tjedan": None,
             "usd_mjesec": None, "usd_vrsta": None, "strop": None, "dosezanje": None, "dosezanje_txt": "",
             "stanje": stanje.get(key, NM), "procitano": None, "racun_tjedan": None}
        cap, end, pace = None, m1, 0.0
        if key in METERED:
            wk = [units(d, key) for d in week]
            mo = [units(d, key) for d in mon]
            if any(x is not None for x in wk):
                r["tjedan"] = sum(x[0] for x in wk if x)
                if any(x and x[1] is not None for x in wk):
                    r["usd_tjedan"] = sum(x[1] for x in wk if x and x[1] is not None)
            if any(x is not None for x in mo):
                r["mjesec"] = sum(x[0] for x in mo if x)
                if any(x and x[1] is not None for x in mo):
                    r["usd_mjesec"] = sum(x[1] for x in mo if x and x[1] is not None)
            pace = (r["tjedan"] or 0) / ndays
        if key == "twitterapi":
            dcap, mcap = _x_caps()
            cap = mcap
            last = next((d.get("xbudzet") for d in sorted(mon, key=lambda d: d.get("day") or "", reverse=True)
                         if isinstance(d.get("xbudzet"), dict) and d["xbudzet"].get("persist")), None)
            if last and last.get("mjesec") is not None:
                r["mjesec"] = r["usd_mjesec"] = _f(last["mjesec"])
            r["strop"] = (f"{_usd(dcap)} $/dan, {_usd(mcap)} $/mjesec (postavljeno)" if dcap is not None else NM)
            r["usd_vrsta"] = "izmjereno"
        elif key in ("openai", "anthropic"):
            dcap = _openai_day_cap() if key == "openai" else _claude_day_cap()
            r["usd_vrsta"] = "izmjereno"
            if dcap:
                hit = sum(1 for d in week if (units(d, key) or (0, 0))[0] >= 0.95 * dcap)
                r["strop"] = f"{_usd(dcap)} $/dan" + (" (makro, stranice tokena, vijeće, zaključak)" if key == "openai" else " (vijeće)")
                r["dosezanje_txt"] = f"dnevni strop dosegnut {hit} od {len(week)} dana" if r["tjedan"] is not None else NM
            else:
                r["strop"] = NM
        elif key == "pumpportal":
            dcap = _pp_day_cap()
            hit = sum(1 for d in week if int(_f((d.get("pumpportal") or {}).get("tradeova"))) >= 0.95 * dcap > 0)
            r["strop"] = f"{_n(dcap)} tradeova/dan"
            r["dosezanje_txt"] = f"dnevni strop dosegnut {hit} od {len(week)} dana" if r["tjedan"] is not None else NM
            if sol_usd and r["tjedan"] is not None:
                r["usd_tjedan"] = r["tjedan"] * float(sol_usd)
                r["usd_mjesec"] = (r["mjesec"] or 0) * float(sol_usd)
                r["usd_vrsta"] = "procjena"
        elif key in ("helius", "apify"):
            b = bud.get(key) or {}
            accs = [(d.get("day"), _account(d, key)) for d in rows if _account(d, key)]
            acc = accs[-1][1] if accs else None
            fresh = acc and not acc.get("stale") and now - int(acc.get("ts") or 0) < 2 * DAY
            cap = (acc or {}).get("lim") if fresh and (acc or {}).get("lim") else b.get("monthly")
            try:
                from usage import watch
                c0, c1 = watch.cycle(int(b.get("cycle_day") or 1), today0 - 1)
            except Exception:  # noqa: BLE001
                c0, c1 = m0, m1
            end = c1
            if fresh:
                r["mjesec"] = _f(acc.get("used"))
            else:
                cyc = [units(d, key) for d in rows if (d.get("day") or "") >= _day(c0)]
                r["mjesec"] = sum(x[0] for x in cyc if x) if any(cyc) else r["mjesec"]
            grow = [_f(a.get("dan")) for dd, a in accs if dd >= _day(t0) and a.get("dan") is not None]
            r["racun_tjedan"] = sum(grow) if grow else None
            pace = max(pace, (r["racun_tjedan"] or 0) / ndays)
            if fresh:
                r["stanje"] = (f"račun {fmt(acc.get('used'), unit)} od {fmt(acc.get('lim'), unit)} u ciklusu "
                               f"(očitano {_dm(int(acc['ts']))})")
            elif accs:
                r["stanje"] = f"zadnje očitanje računa {_dm(int(accs[-1][1].get('ts') or 0))} (staro)"
            r["strop"] = (f"{fmt(cap, unit)} u ciklusu do {_dm(end)}" if cap else NM)
            if key == "helius":
                p = plans.get("helius") or {}
                r["usd_mjesec"], r["usd_tjedan"], r["usd_vrsta"] = p.get("usd_mjesec"), _f(p.get("usd_mjesec")) * 7 / 30, "plan"
                r["mjesec_txt"] = "u ciklusu"
            else:
                r["usd_vrsta"] = "izmjereno"
                if fresh:
                    r["usd_mjesec"] = _f(acc.get("used"))
                if r["racun_tjedan"] is not None and r["racun_tjedan"] > (r["usd_tjedan"] or 0):
                    r["usd_tjedan"] = r["racun_tjedan"]   # the provider's own number (still not an invoice)
                r["mjesec_txt"] = "u ciklusu"
        elif key == "coingecko":
            p = plans.get("coingecko") or {}
            cr = None
            for d in sorted(mon, key=lambda d: d.get("day") or "", reverse=True):
                x = (d.get("coingecko") or {}).get("racun") if isinstance(d.get("coingecko"), dict) else None
                if isinstance(x, dict) and x.get("ts") and _day(m0) <= _day(int(x["ts"])):
                    cr = x
                    break
            cap = (cr or {}).get("credit") or p.get("poziva_mjesec")
            if cr and cr.get("used") is not None:
                r["mjesec"] = _f(cr["used"])
                r["stanje"] = (f"račun {fmt(cr['used'], unit)} od {fmt(cr.get('credit'), unit)} ovaj mjesec "
                               f"(očitano {_dm(int(cr['ts']))})")
            r["strop"] = f"{fmt(cap, unit)}/mjesec" if cap else NM
            r["usd_mjesec"], r["usd_tjedan"], r["usd_vrsta"] = p.get("usd_mjesec"), _f(p.get("usd_mjesec")) * 7 / 30, "plan"
        elif key == "coingecko_hackathon":
            p = plans.get("coingecko_hackathon") or {}
            if lt is not None:
                dani = lt.get("dani") or {}
                r["tjedan"] = sum(n for d, n in dani.items() if _day(t0) <= d < _day(today0))
                r["mjesec"] = lt.get("mjesec_racun") if lt.get("mjesec_racun") is not None else \
                    sum(n for d, n in dani.items() if _day(m0) <= d < _day(today0))
                if lt.get("mjesec_racun") is not None:
                    r["stanje"] = f"račun {fmt(lt['mjesec_racun'], unit)} ovaj mjesec (zadnje očitanje posla)"
                pace = r["tjedan"] / 7
            cap = _stop_at()
            r["strop"] = f"{fmt(cap, unit)}/mjesec (vlastiti strop), plan do {_dm_iso(p.get('do'))}"
            r["usd_mjesec"], r["usd_tjedan"], r["usd_vrsta"] = 0.0, 0.0, "plan"
        elif key == "birdeye":
            last = next((d.get("birdeye") for d in sorted(mon, key=lambda d: d.get("day") or "", reverse=True)
                         if isinstance(d.get("birdeye"), dict) and d["birdeye"].get("cu_mjesec") is not None), None)
            if last:
                r["mjesec"] = _f(last.get("cu_mjesec"))
                cap = last.get("strop")
                d0 = _day(t0)
                if d0 >= _day(m0):   # the week lies inside the month: the month's count before it is the base
                    prev = [d for d in sorted(mon, key=lambda d: d.get("day") or "") if (d.get("day") or "") < d0
                            and isinstance(d.get("birdeye"), dict) and d["birdeye"].get("cu_mjesec") is not None]
                    base = _f(prev[-1]["birdeye"].get("cu_mjesec")) if prev else 0.0
                    r["tjedan"] = max(0.0, r["mjesec"] - base)
                    pace = r["tjedan"] / ndays
            r["strop"] = f"{fmt(cap, unit)}/mjesec (vlastiti strop)" if cap else NM
            r["usd_mjesec"], r["usd_tjedan"], r["usd_vrsta"] = 0.0, 0.0, "plan"
        elif key == "render":
            p = plans.get("render") or {}
            r["usd_mjesec"], r["usd_tjedan"], r["usd_vrsta"] = p.get("usd_mjesec"), _f(p.get("usd_mjesec")) * 7 / 30, "plan"
            r["strop"] = p.get("opis") or NM
        elif key == "xai":
            r["usd_vrsta"] = None
            r["strop"] = "-"
        if cap and key not in ("openai", "anthropic", "pumpportal", "render", "xai"):
            dz = dosezanje(_f(r["mjesec"]), pace, float(cap), today0, end)
            r["dosezanje"] = dz
            if dz:
                if dz["vec"]:
                    r["dosezanje_txt"] = "strop je već dosegnut"
                elif dz["kada"] is None:
                    r["dosezanje_txt"] = "ovaj tjedan nema potrošnje" if r["tjedan"] is not None else NM
                elif dz["prije_kraja"]:
                    r["dosezanje_txt"] = f"oko {_dm(dz['kada'])}, prije kraja razdoblja ({_dm(end)})"
                else:
                    r["dosezanje_txt"] = f"ne prije kraja razdoblja ({_dm(end)})"
                if dz["prije_kraja"] and key not in (cfg.get("do_stropa") or ()):
                    warn.append(f"{name}: " + ("strop je već dosegnut" if dz["vec"] else
                                               f"ovim tempom strop ({fmt(cap, unit)}) bit će dosegnut oko "
                                               f"{_dm(dz['kada'])}, prije kraja razdoblja ({_dm(end)})") + ".")
        if citanje:
            r["procitano"] = procitano(key, t0, today0)
        out.append(r)
    warn += _outside(out, bud) + _stopped(now, rows)
    zb = {"izmjereno": sum(_f(r["usd_tjedan"]) for r in out if r["usd_vrsta"] == "izmjereno"),
          "plan": sum(_f(r["usd_tjedan"]) for r in out if r["usd_vrsta"] == "plan"),
          "procjena": sum(_f(r["usd_tjedan"]) for r in out if r["usd_vrsta"] == "procjena"),
          "plan_mjesec": sum(_f(r["usd_mjesec"]) for r in out if r["usd_vrsta"] == "plan")}
    return {"od": _day(t0), "do": _day(today0 - DAY), "dana": len(week), "izvori": out, "zbroj": zb,
            "upozorenja": warn}


def _dm_iso(s):
    try:
        y, m, d = (int(x) for x in str(s).split("-"))
        return f"{d}.{m}.{y}."
    except (TypeError, ValueError):
        return "?"


def _outside(out, bud):
    """The provider's account grew this week while our meter counted much less (Helius, Apify)."""
    lines = []
    for r in out:
        if r["kljuc"] not in ("helius", "apify") or r["racun_tjedan"] is None:
            continue
        acc, mine = r["racun_tjedan"], _f(r["tjedan"])
        floor = _f((bud.get(r["kljuc"]) or {}).get("unexplained_floor"))
        if acc - mine > floor and acc > 1.5 * mine:
            lines.append(f"{r['izvor']}: račun je ovaj tjedan narastao {fmt(acc, r['jedinica'])}, a bot je izbrojao "
                         f"{fmt(mine, r['jedinica'])}; netko troši izvan našeg brojača.")
    return lines


def _stopped(now, rows):
    """A meter that stopped counting (see the module text)."""
    today0 = now // DAY * DAY
    by = {d.get("day"): d for d in rows}
    y1, y2 = _day(today0 - DAY), _day(today0 - 2 * DAY)
    earlier = [by[_day(today0 - k * DAY)] for k in range(3, 8) if _day(today0 - k * DAY) in by]
    lines = []
    if y1 not in by:
        if any(_day(today0 - k * DAY) in by for k in range(2, 9)):
            lines.append(f"Dnevni zapis troška za {_dm(today0 - DAY)} nije spremljen: posao koji zapisuje trošak "
                         "nije prošao.")
        return lines
    last = by[y1]
    names = dict((k, n) for k, n, _u in IZVORI)
    for key in METERED:
        if _error(last, key):
            lines.append(f"{names[key]}: brojač troška za {_dm(today0 - DAY)} javlja grešku.")
            continue
        if y2 not in by or len(earlier) < 3:
            continue
        counted = sum(1 for d in earlier if (units(d, key) or (0, 0))[0] > 0)
        quiet = all((units(by[y], key) or (0, 0))[0] <= 0 for y in (y1, y2))
        if counted >= 3 and quiet:
            lines.append(f"{names[key]}: brojač nije izbrojao ništa od {_dm(today0 - 2 * DAY)}, a dane prije brojao je; "
                         "posao ili brojač je stao.")
    for key in ("helius", "apify"):
        acc = _account(last, key)
        before = any(_account(d, key) for d in earlier)
        if (acc and acc.get("stale")) or (acc is None and before):
            lines.append(f"{names[key]}: očitanje računa nije svježe; stanje kod pružatelja ne vidimo.")
    return lines


def upozorenja(now=None, path=None, rows=None, lt=None):
    """The warning lines only (the morning report): [] on any failure or when there is nothing."""
    t = tablica(now, path, rows=rows, lt=lt, citanje=False, sol_usd=0)
    return list((t or {}).get("upozorenja") or [])


# ---------- the e-mail ---------------------------------------------------------------------------------------------------

VRSTA = {"izmjereno": "izmjereno", "plan": "cijena plana, nije mjereno", "procjena": "procjena (SOL po današnjoj cijeni)"}


def rows_txt(t):
    """[(izvor, tjedan, mjesec, $ tjedan (vrsta), strop, dosezanje)] as plain text (the caller escapes)."""
    out = []
    for r in t.get("izvori") or []:
        u = r["jedinica"]
        mj = fmt(r["mjesec"], u) + (f" ({r['mjesec_txt']})" if r.get("mjesec_txt") and r["mjesec"] is not None else "")
        if r["usd_vrsta"]:
            usd = f"{_usd(r['usd_tjedan'])} $ ({VRSTA[r['usd_vrsta']]})" if r["usd_tjedan"] is not None else NM
        else:
            usd = "0 $ u botu" if r["kljuc"] == "xai" else NM
        out.append((r["izvor"], fmt(r["tjedan"], u) if u != "-" else "-", mj if u != "-" else "-", usd,
                    r["strop"] or NM, r["dosezanje_txt"] or "-"))
    return out


def html(t, render):
    """The weekly section's second part: all sources, the warnings, what was read and the account state."""
    e = render.e
    z = t.get("zbroj") or {}
    body = render.sub(e("Svi izvori: tjedan, mjesec, strop"))
    body += render.small(e(f"Tjedan {t['od']} do {t['do']} ({t['dana']} spremljenih dana). Izmjereno "
                           f"{_usd(z.get('izmjereno'))} $; cijene planova (tjedni udio, nije mjereno) {_usd(z.get('plan'))} $"
                           f" (mjesečno {_usd(z.get('plan_mjesec'))} $); procjena {_usd(z.get('procjena'))} $. "
                           "Nijedan iznos nije s računa (fakture) dobavljača."))
    body += render.ctable(["Izvor", "Tjedan", "Mjesec", "$ tjedan", "Strop", "Strop dosegnut"],
                          [[e(a) for a in r] for r in rows_txt(t)])
    if t.get("upozorenja"):
        body += render.sub(e("Upozorenja o trošku")) + render.bullets(t["upozorenja"])
    body += render.sub(e("Što je pročitano i stanje računa"))
    body += render.bullets([f"{r['izvor']}: {r['procitano'] or NM}. Stanje računa: {r['stanje']}."
                            for r in t.get("izvori") or []])
    return body


def health_lines(now=None, path=None):
    """ops/health --hourly: one log line per stopped meter or missing daily cost row; [] when all is fine or on any
    failure (the health line never breaks on this)."""
    try:
        now = int(now or time.time())
        return [f"trošak: {x}" for x in _stopped(now, _rows(now, path))]
    except Exception:  # noqa: BLE001
        return []
