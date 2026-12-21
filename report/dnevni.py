"""The morning e-mail, new layout (7.12.2026., Jure: "želim da vidim što se na stranici dodalo, koji su novi podaci
osvježeni, što je sa BNB tokenima, to mi šalje na izvještaj u HTML obliku, da bude uredan i pregledan").

Sections, in this order:
  1. Ukratko                     rule-based bullets (no AI call; the old Claude interpretation is optional, ai.interpret)
  2. Što je novo u aplikaciji    pull requests merged since the last report (git log, when the checkout has history)
                                 and share/novosti.json entries since then; the running commit
  3. Osvježeni podaci            every data source: last write, rows in 24 h / 7 d, red when older than STALE_D days
  4. BNB Chain                   what bnb/ found: pumps (24 h and total), wallets before the pump, the measurement
  5. Novčanici prije pumpe       the Solana side (insajderi.db): groups, confirmed, the demo that follows them
  6. Trgovanje (demo)            yesterday per account x rule and the open positions (report/midcap, when present)
  7. Trošak jučer po izvoru      usage/daily (+ the weekly section report/tjedni every Monday)
  8. Server                      disk, the biggest databases
Everything is read from the databases on the server; nothing here calls a paid API. Every part is its own try, a
broken source shows as "nije izmjereno", never an empty e-mail.
"""
import glob
import json
import os
import re
import sqlite3
import subprocess
import time

from report import render as R
from report.render import e, link, section, bullets, para, small

DAY = 86400
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STALE_D = 2          # a source without a new row for this many days is marked red
PR_MAX = 25
NOVOSTI_MAX = 12

# (label, database file, table, candidate time columns, app link, unit)
SOURCES = (
    ("BNB: pumpe pronađene", "bnb.db", "bnb_events", ("built_ts", "t0"), "/bnb", "pumpi"),
    ("BNB: swapovi pročitani s lanca", "bnb.db", "bnb_trades", ("ts",), "/bnb", "swapova"),
    ("BNB: novčanici (klasifikacija)", "bnb.db", "bnb_pp", ("updated", "last_seen"), "/bnb", "novčanika"),
    ("BNB: mjerenje praćenja", "bnb.db", "bnb_mjera", ("seen_ts",), "/bnb", "signala"),
    ("Solana: skokovi (pumpe) pronađeni", "insajderi.db", "i2_events", ("t0",), "/wallets", "skokova"),
    ("Solana: kupnje prije skoka pročitane", "insajderi.db", "i2_part", ("buy_ts",), "/novcanici-admin", "kupnji"),
    ("Solana: skupine „kupuje prije pumpe”", "insajderi.db", "i2_pp", ("updated", "last_seen"), "/wallets", "skupina"),
    ("Novčanici: povijest tradeova", "wallets.db", "wallet_trades", ("ts",), "/wallets", "tradeova"),
    ("Veliki holderi: snimke", "holderi.db", "snap", ("ts",), "/dugorocno", "snimki"),
    ("Makro influenceri: objave", "makroinf.db", "tweets", ("ts",), "/kol", "objava"),
    ("Makro influenceri: pozivi", "makroinf.db", "calls", ("ts",), "/kol", "poziva"),
    ("KOL pozivi (X)", "kol.db", "calls", ("ts",), "/kol", "poziva"),
    ("Minutna provjera poziva", "minute.db", "call_path", ("ts",), "/ekipe", "poziva"),
    ("Hype signali (tokeni)", "hype.db", "hype_signals", ("ts",), "/tokens", "signala"),
    ("Telegram objave", "tg.db", "posts", ("seen_ts", "ts"), "/kol", "objava"),
    ("Knjiga sjene (zamišljeni ulazi)", "shadow.db", "points", ("ts",), "/strategije", "točaka"),
    ("Tržište: snimke volumena", "market.db", "snap", ("ts",), "/trziste", "snimki"),
)
# databases whose tables are not listed above: only the file's last change
FILES_ONLY = (("Midcap tokeni (midcap.db)", "midcap.db", "/tokens"), ("Veliki tokeni (veliki.db)", "veliki.db", "/tokens"),
              ("Dugoročni tokeni (dugo.db)", "dugo.db", "/dugorocno"), ("Demo trgovanje (league.db)", "league.db", "/strategije"))


# ---------- helpers ----------------------------------------------------------------------------------------------------

def data_dir():
    d = os.environ.get("DATA_DIR")
    return d if d and os.path.isdir(d) else ROOT


def db_path(name):
    p = os.path.join(data_dir(), name)
    return p if os.path.exists(p) else os.path.join(ROOT, name)


def ro(path):
    try:
        if not path or not os.path.exists(path) or not os.path.getsize(path):
            return None
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None


def _cols(con, table):
    try:
        return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    except sqlite3.Error:
        return []


def _one(con, sql, args=()):
    try:
        r = con.execute(sql, args).fetchone()
        return r[0] if r else None
    except sqlite3.Error:
        return None


def when(ts, now=None):
    """'prije 3 h' / 'prije 2 d' / 'nikad'."""
    if not ts:
        return "nikad"
    d = (now or time.time()) - float(ts)
    if d < 90:
        return "upravo sada"
    if d < 3600:
        return f"prije {int(d // 60)} min"
    if d < DAY:
        return f"prije {int(d // 3600)} h"
    return f"prije {d / DAY:.1f} d".replace(".", ",")


def n(x):
    try:
        return f"{int(x):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "–"


def dt(ts, fmt="%d.%m. %H:%M"):
    return time.strftime(fmt, time.gmtime(int(ts) + 3600)) if ts else "–"   # Zagreb winter time


# ---------- 2. what is new -----------------------------------------------------------------------------------------------

def parse_merges(text):
    """[{ts, title, pr}] from `git log --first-parent --format=%ct%x09%s`: a squash-merged PR ("Naslov (#230)"), a merge
    commit ("Merge pull request #231: naslov") or a plain commit on main (pr None); branch merges inside a PR are left out."""
    out = []
    for ln in (text or "").splitlines():
        if "\t" not in ln:
            continue
        ts, subj = ln.split("\t", 1)
        pr, title = None, subj.strip()
        m = re.search(r"\(#(\d+)\)\s*$", title)
        if m:
            pr, title = m.group(1), title[:m.start()].rstrip()
        elif title.startswith("Merge pull request #"):
            rest = title[len("Merge pull request #"):]
            num, _, tail = rest.partition(" ")
            pr = num.rstrip(":")
            tail = tail.strip()
            if tail.startswith("from "):          # GitHub's default: "from owner/branch" (no title)
                tail = tail[5:].split("/", 1)[-1].replace("-", " ")
            title = tail or subj
        elif title.startswith("Merge "):
            continue                               # branch merges inside a PR are not a change for the owner
        try:
            out.append({"ts": int(ts), "title": title, "pr": pr})
        except ValueError:
            pass
    return out


def merges_since(since, limit=PR_MAX):
    try:
        r = subprocess.run(["git", "log", "--first-parent", f"--since=@{int(since)}", "--format=%ct%x09%s", "-n", str(limit)],
                           cwd=ROOT, capture_output=True, text=True, timeout=10)
        return parse_merges(r.stdout) if r.returncode == 0 else []
    except Exception:  # noqa: BLE001 - no git on the server: the novosti file still tells
        return []


def novosti_since(since, limit=NOVOSTI_MAX):
    try:
        from ui import novo
        day = time.strftime("%Y-%m-%d", time.gmtime(since))
        return [x for x in novo.items() if (x.get("datum") or "") >= day][:limit]
    except Exception:  # noqa: BLE001
        return []


def novo(now, state):
    since = int(state.get("sent_ts") or 0) or now - DAY
    commit = (os.environ.get("RENDER_GIT_COMMIT") or "").strip()
    return {"since": since, "prs": merges_since(since), "novosti": novosti_since(since), "commit": commit[:7],
            "deploy": bool(commit) and state.get("report_commit") != commit}


# ---------- 3. freshness -------------------------------------------------------------------------------------------------

def svjeze(now):
    rows = []
    for label, db, table, cands, href, unit in SOURCES:
        path = db_path(db)
        con = ro(path)
        row = {"label": label, "href": href, "unit": unit, "db": db, "table": table, "last": None, "n24": None,
               "n7": None, "missing": True}
        if con is not None:
            try:
                cols = _cols(con, table)
                col = next((c for c in cands if c in cols), None)
                if col:
                    row["missing"] = False
                    row["last"] = _one(con, f"SELECT MAX({col}) FROM {table}")
                    row["n24"] = _one(con, f"SELECT COUNT(*) FROM {table} WHERE {col} >= ?", (now - DAY,))
                    row["n7"] = _one(con, f"SELECT COUNT(*) FROM {table} WHERE {col} >= ?", (now - 7 * DAY,))
            finally:
                con.close()
        rows.append(row)
    files = []
    for label, db, href in FILES_ONLY:
        path = db_path(db)
        try:
            files.append({"label": label, "href": href, "mtime": os.path.getmtime(path), "mb": os.path.getsize(path) / 1e6})
        except OSError:
            files.append({"label": label, "href": href, "mtime": None, "mb": None})
    return {"rows": rows, "files": files, "pauza": pauza(rows, now)}


# ---------- 3b. collection paused on purpose (8.12.) ------------------------------------------------------------------

def pauza(rows, now):
    """8.12. (owner: "Skupljaj samo ono što stranice čitaju"): the hackathon collection no longer fills the tables no
    page reads (longtail/paused.py has the list). A freshness row of such a table is marked paused, so it is never
    shown red and never named in the summary as stale or missing; the returned sentence says what is paused and since
    when ("" when nothing is)."""
    try:
        from longtail import paused
        off = paused.tables()
        for r in rows:
            r["paused"] = (r.get("db"), r.get("table")) in off
        return paused.line(now)
    except Exception as ex:  # noqa: BLE001 - the freshness list without the note
        print(f"report dnevni pauza: {type(ex).__name__}: {ex}", flush=True)
        return ""


# ---------- 4. BNB ---------------------------------------------------------------------------------------------------------

def bnb(now):
    try:
        from bnb import pogled, store
    except Exception:  # noqa: BLE001
        return None
    if store.ro() is None:
        return None
    s = pogled.summary()
    f = pogled.funnel() or {}
    pumps = pogled.pumps(300)
    new = [p for p in pumps if (p.get("built_ts") or p.get("t0") or 0) >= now - DAY]
    new.sort(key=lambda p: -(p.get("peak_x") or 0))
    gs = pogled.groups("prije_pumpe", 200) + pogled.groups("kandidat", 200)
    active = [g for g in gs if (g.get("last_seen") or 0) >= now - DAY]
    m = pogled.measurement(50)
    # 8.12. (audit app-b-8): the wallets on the list are counted as /bnb counts them (bnb/pogled.summary: class
    # "kupuje prije pumpe", every row), never as len() of two lists cut at 200 each
    return {"summary": s, "funnel": f, "new_pumps": new[:10], "n_new": len(new), "groups": gs[:8],
            "n_groups": int(s.get("groups") or 0), "n_confirmed": int(s.get("confirmed") or 0), "active": len(active),
            "mjera": m.get("by_source") or {}, "mjera_rows": (m.get("rows") or [])[:8]}


# ---------- 5. Solana wallets before the pump ---------------------------------------------------------------------------

def novcanici(now):
    try:
        from ui import novpodaci as P
    except Exception:  # noqa: BLE001
        return None
    con = P.ins_con()
    if con is None:
        return None
    try:
        s, pp = P.summary(con)
        lr = P.last_run(con)
        n_all = P.group_count(con)
        n_conf = P.group_count(con, True)
        conf = P.confirmed_groups(con, 5)
        new_conf = _one(con, "SELECT COUNT(*) FROM i2_pp WHERE confirmed_ts >= ?", (now - DAY,)) or 0
        new_groups = _one(con, "SELECT COUNT(*) FROM i2_pp WHERE cls IN ('prije_pumpe','kandidat') AND updated >= ?",
                          (now - DAY,)) or 0
    finally:
        con.close()
    try:
        demo = P.demo_summary(now=now)
    except Exception:  # noqa: BLE001
        demo = None
    return {"summary": s, "pp": pp, "last_run": lr, "n_all": n_all, "n_conf": n_conf, "confirmed": conf,
            "new_conf": new_conf, "new_groups": new_groups, "demo": demo}


# ---------- 8. server -------------------------------------------------------------------------------------------------------

def server():
    out = {"free_mb": None, "dbs": []}
    try:
        from ops import disk
        out["free_mb"] = disk.free_mb()
    except Exception:  # noqa: BLE001
        pass
    try:
        paths = glob.glob(os.path.join(data_dir(), "*.db"))
        sizes = sorted(((os.path.getsize(p) / 1e6, os.path.basename(p)) for p in paths), reverse=True)
        out["dbs"] = [(name, mb) for mb, name in sizes[:6]]
        out["total_mb"] = sum(mb for mb, _ in sizes)
    except OSError:
        pass
    return out


def collect(now=None, state=None):
    now = int(now or time.time())
    state = state or {}
    out = {"ts": now}
    for key, fn in (("novo", lambda: novo(now, state)), ("svjeze", lambda: svjeze(now)), ("bnb", lambda: bnb(now)),
                    ("novcanici", lambda: novcanici(now)), ("server", server)):
        try:
            out[key] = fn()
        except Exception as ex:  # noqa: BLE001 - one part costs only itself
            out[key] = None
            print(f"report dnevni {key}: {type(ex).__name__}: {ex}", flush=True)
    # 8.12. (revizija, prijedlog 13): cost warnings, one line each (usage/troskovi: usage.db and longtail only, no call)
    try:
        from usage import troskovi
        out["trosak_upozorenja"] = troskovi.upozorenja(now)
    except Exception:  # noqa: BLE001
        out["trosak_upozorenja"] = []
    return out


# ---------- rendering ------------------------------------------------------------------------------------------------------

def _kpi(label, value, sub="", color=R.INK):
    return R.mkpi(label, value, sub, color)


def ukratko(d, mid, now):
    nv, bb, nc, sv = d.get("novo") or {}, d.get("bnb"), d.get("novcanici"), d.get("svjeze") or {}
    out = []
    prs = nv.get("prs") or []
    if prs:
        out.append(f"U aplikaciju je od zadnjeg izvještaja ušlo {len(prs)} promjena (popis dolje).")
    elif nv.get("novosti"):
        out.append(f"Novo u aplikaciji: {len(nv['novosti'])} stavki (popis dolje).")
    else:
        out.append("Od zadnjeg izvještaja nije bilo promjena u aplikaciji.")
    if bb:
        s = bb["summary"]
        out.append(f"BNB: {n(bb['n_new'])} novih pumpi u 24 h (ukupno {n(s.get('pumps'))}), {n(bb['n_groups'])} novčanika "
                   f"prije pumpe ({n(bb['n_confirmed'])} potvrđenih), {n(bb['active'])} aktivnih u 24 h.")
    else:
        out.append("BNB: baza još ne postoji ili posao nije radio.")
    if nc:
        out.append(f"Solana novčanici prije pumpe: {n(nc['n_conf'])} potvrđenih od {n(nc['n_all'])} skupina; "
                   f"{n(nc['new_conf'])} potvrđeno u 24 h, {n(nc['new_groups'])} skupina osvježeno.")
    live = [r for r in (sv.get("rows") or []) if not r.get("paused")]   # paused on purpose (pauza): not an alarm
    stale = [r for r in live if not r["missing"] and r["last"] and now - r["last"] > STALE_D * DAY]
    dead = [r for r in live if r["missing"]]
    if stale:
        out.append("Stari podaci (bez novog upisa " + f"{STALE_D}+ dana): " + ", ".join(r["label"] for r in stale[:6]) + ".")
    if dead:
        out.append("Nema baze ili tablice: " + ", ".join(r["label"] for r in dead[:6]) + ".")
    t = (mid or {}).get("trgovanje") or {}
    if t.get("rows"):
        dz = R._sum(t, "demo", "jucer", "zatvoreno")
        dp = R._sum(t, "demo", "jucer", "pnl_usd")
        out.append(f"Demo jučer: {dz} zatvorenih, neto {dp:+.2f} $; otvoreno {t.get('otvoreno_n', 0)}.")
    try:   # 21.12. (tjedno): a link only, when a weekly text was completed in the last 24 h; any error = no line
        from report import pregled
        if pregled.fresh(now):
            out.append("Tjedni pregled je spreman (vidi ga samo vlasnik): /tjedni-pregled")
    except Exception:  # noqa: BLE001
        pass
    return out


def novo_html(nv, now):
    if not nv:
        return para("Nije izmjereno.")
    parts = []
    if nv.get("deploy"):
        parts.append(para(f"Nova verzija aplikacije od zadnjeg izvještaja (commit {nv.get('commit') or '?'})."))
    prs = nv.get("prs") or []
    if prs:
        rows = [[dt(p["ts"], "%d.%m."), (f"#{e(p['pr'])} " if p.get("pr") else "") + e(p["title"])] for p in prs]
        parts.append(R.table(["Kada", "Što je ušlo (pull request)"], rows))
    nov = nv.get("novosti") or []
    if nov:
        parts.append(para("Što je novo za korisnike:"))
        parts.append("".join(f'<div style="margin:0 0 8px;font-size:13px;line-height:1.5"><b>{e(x.get("naslov"))}</b> '
                             f'<span style="color:{R.MUT}">({e(x.get("datum"))})</span><br>{e(x.get("tekst") or "")}</div>'
                             for x in nov))
    if not prs and not nov:
        parts.append(para(f"Od {dt(nv.get('since'), '%d.%m. %H:%M')} nije bilo promjena u aplikaciji."))
    return "".join(parts)


def svjeze_html(sv, now):
    if not sv:
        return para("Nije izmjereno.")
    rows = []
    for r in sv.get("rows") or []:
        if r.get("paused"):   # 8.12.: stopped on purpose (pauza), so neither red nor "nema tablice"
            rows.append([link(r["href"], e(r["label"])), f'<span style="color:{R.MUT}">namjerno pauzirano</span>'
                         + (small(f" (zadnji upis {dt(r['last'])})") if r.get("last") else ""), "–", n(r["n7"])])
            continue
        if r["missing"]:
            rows.append([link(r["href"], e(r["label"])), f'<span style="color:{R.BAD}">nema baze/tablice</span>', "–", "–"])
            continue
        age = (now - r["last"]) if r["last"] else None
        col = R.BAD if (age is None or age > STALE_D * DAY) else R.GOOD if age < DAY else R.INK
        rows.append([link(r["href"], e(r["label"])), f'<span style="color:{col}">{e(when(r["last"], now))}</span>'
                     + small(f" ({dt(r['last'])})") if r["last"] else f'<span style="color:{R.BAD}">nikad</span>',
                     f'{n(r["n24"])} {e(r["unit"])}', n(r["n7"])])
    out = R.table(["Izvor", "Zadnji upis", "Novo u 24 h", "7 dana"], rows)
    files = sv.get("files") or []
    if files:
        frows = [[link(f["href"], e(f["label"])), e(when(f["mtime"], now)) if f["mtime"] else "nema datoteke",
                  f'{f["mb"]:.0f} MB' if f.get("mb") is not None else "–"] for f in files]
        out += "<div style='height:8px'></div>" + R.table(["Baza (samo datoteka)", "Zadnja promjena", "Veličina"], frows)
    out += small(f"Zeleno: upis u zadnja 24 h. Crveno: ništa novo {STALE_D}+ dana ili tablica ne postoji.")
    if sv.get("pauza"):
        out += para(e(sv["pauza"]))
    return out


TIER = {"pumpa15": "15 M $+", "pumpa2": "2–15 M $"}


def bnb_html(b, now):
    if not b:
        return para("BNB baza još ne postoji ili posao nije napravio prvi prolaz (BNB_ON).")
    s, f = b["summary"], b["funnel"]
    kp = ("".join([_kpi("Pumpi 24 h", n(b["n_new"]), f"ukupno {n(s.get('pumps'))}"), "<td width=3></td>",
                   _kpi("Novčanici", n(b["n_groups"]), f"{n(b['n_confirmed'])} potvrđeno"), "<td width=3></td>",
                   _kpi("Aktivni 24 h", n(b["active"]), "kupovali / prodavali"), "<td width=3></td>",
                   _kpi("Zadnji prolaz", when(s.get("updated"), now), e(str(s.get("last_pass") or "")))]))
    body = f'<table width="100%" cellpadding=0 cellspacing=0><tr>{kp}</tr></table><div style="height:10px"></div>'
    if f:
        # 8.12. (audit app-b-5): these are every pump found so far, split by the candles that found it, not "in a day"
        body += para(f"Lijevak (sve zabilježene pumpe): ≥ 15 M $ {n(f.get('pumpe15_1d'))} na dnevnim / {n(f.get('pumpe15_1h'))} "
                     f"na satnim svijećama, 2–15 M $ {n(f.get('pumpe2_1d'))} / {n(f.get('pumpe2_1h'))}; pročitano do dna {n(f.get('procitano'))}; rani kupci "
                     f"{n(f.get('rani'))}, od njih prodali u pumpu {n(f.get('rani_prodali'))}; potvrđeno {n(f.get('potvrdjeno'))}.")
    if b["new_pumps"]:
        rows = [[f'<a href="https://dexscreener.com/bsc/{e(p.get("token") or "")}" style="color:{R.ACC}">{e(p.get("symbol") or (p.get("token") or "")[:8])}</a>',
                 e(TIER.get(p.get("tier"), "–")), dt(p.get("t0")), f'{1 + p["peak_x"]:.1f}×'.replace(".", ",") if p.get("peak_x") else "–",
                 R.usd(p.get("peak_mc"), signed=False) if p.get("peak_mc") else "–", n(p.get("n_part")) if p.get("n_part") is not None else "–"]
                for p in b["new_pumps"]]
        body += "<div style='font-size:13px;font-weight:600;margin:6px 0 4px'>Nove pumpe (24 h, po vrhu)</div>" + R.table(
            ["Token", "Razina", "Skok", "Vrh", "Mcap na vrhu", "Sudionika"], rows)
    else:
        body += para("U zadnja 24 h nije pronađena nijedna nova pumpa.")
    if b["groups"]:
        rows = []
        for g in b["groups"]:
            a = g.get("address") or ""
            st = "potvrđeno" if g.get("confirmed") else ("kandidat" if g.get("cls") == "kandidat" else "čeka potvrdu")
            rows.append([f'<a href="https://bscscan.com/address/{e(a)}" style="color:{R.ACC}"><code>{e(a[:6])}…{e(a[-4:])}</code></a>',
                         e(st), f'{n((g.get("n_pumps15") or 0) + (g.get("n_pumps2") or 0))} / {n(g.get("n_tokens"))}',
                         f'{g["med_lead_min"]:.0f} min' if g.get("med_lead_min") is not None else "–",
                         R.usd(g.get("pnl_usd")) if g.get("pnl_usd") is not None else "–", e(when(g.get("last_seen"), now))])
        body += "<div style='font-size:13px;font-weight:600;margin:10px 0 4px'>Novčanici prije pumpe (prvih 8)</div>" + R.table(
            ["Novčanik", "Status", "Skokova / tokena", "Prije skoka", "Ostvareno", "Zadnji put"], rows)
    mj = b.get("mjera") or {}
    if any((v or {}).get("signals") for v in mj.values()):
        rows = [[e({"bnb_prije_pumpe": "novčanici prije pumpe", "bnb_kandidat": "kandidati"}.get(k, k)), n(v.get("signals")),
                 n(v.get("measured")), f'{v["win_pct"]:.0f} %' if v.get("win_pct") is not None else "–",
                 f'{v["mean_net_50_pct"]:+.1f} %'.replace(".", ",") if v.get("mean_net_50_pct") is not None else "–"]
                for k, v in mj.items()]
        body += "<div style='font-size:13px;font-weight:600;margin:10px 0 4px'>Mjerenje praćenja</div>" + R.table(
            ["Izvor", "Signala", "Izmjereno", "U plusu", "Neto (0,5 %)"], rows)
    else:
        body += small("Mjerenje praćenja još nije počelo (čeka prvu novu kupnju novčanika s popisa).")
    return body


def novcanici_html(nc, now):
    if not nc:
        return para("Baza novčanika (insajderi.db) još ne postoji.")
    lr = nc.get("last_run") or {}
    body = para(f"Skupina ukupno {n(nc['n_all'])}, potvrđenih {n(nc['n_conf'])}; u 24 h potvrđeno {n(nc['new_conf'])}, osvježeno "
                f"{n(nc['new_groups'])}. Zadnja obrada {when(lr.get('ts'), now)}"
                + (f" ({e(str(lr.get('kind')))}, {n(lr.get('credits'))} kredita)" if lr else "") + ".")
    if nc.get("confirmed"):
        rows = []
        for g in nc["confirmed"]:
            w = (g.get("members") or [g.get("owner")])[0] or ""
            rows.append([link(f"/wallet/{e(w)}", f"<code>{e(w[:4])}…{e(w[-4:])}</code>")
                         + (small(f" +{len(g['members']) - 1}") if len(g.get("members") or []) > 1 else ""),
                         f'{n(g.get("n_pumps15"))} / {n(g.get("n_pumps2"))}', n(g.get("n_tokens")),
                         f'{g["med_lead_min"]:.0f} min' if g.get("med_lead_min") is not None else "–",
                         R.sol(g.get("pnl_sol")) if g.get("pnl_sol") is not None else "–", e(when(g.get("last_seen"), now))])
        body += R.table(["Novčanik", "Skokova 15M / 2M", "Tokena", "Prije skoka", "Zaradio", "Zadnji put"], rows)
    else:
        body += para("Još nijedna skupina nije potvrđena na novijim podacima.")
    d = nc.get("demo")
    if isinstance(d, dict) and d:
        body += small("Demo koji ih prati: " + e(json.dumps(d, ensure_ascii=False)[:300]))
    return body


def trading_html(mid):
    t = (mid or {}).get("trgovanje") or {}
    if not t.get("rows"):
        return None
    body = f"<div style='font-size:13px;font-weight:600;margin:0 0 4px'>Jučer ({e(str((t.get('jucer') or {}).get('dan', '')))})</div>"
    body += R.trading_table(t, "jucer")
    if t.get("otvoreno"):
        body += "<div style='font-size:13px;font-weight:600;margin:10px 0 4px'>Otvorene pozicije</div>" + R.open_table(t["otvoreno"])
    return body


def server_html(sv):
    if not sv:
        return para("Nije izmjereno.")
    body = ""
    if sv.get("free_mb") is not None:
        gb = sv["free_mb"] / 1000
        body += para(f"Disk slobodno {gb:.1f} GB".replace(".", ",") + (f", baze ukupno {sv['total_mb'] / 1000:.1f} GB".replace(".", ",") if sv.get("total_mb") else "") + ".")
    if sv.get("dbs"):
        body += R.table(["Najveće baze", "MB"], [[e(name), f"{mb:.0f}"] for name, mb in sv["dbs"]])
    return body or para("Nije izmjereno.")


def title(d, interp=None):
    nv, bb, nc = d.get("novo") or {}, d.get("bnb"), d.get("novcanici")
    if interp and interp.get("naslov"):
        return interp["naslov"]
    bits = []
    if nv.get("prs"):
        bits.append(f"{len(nv['prs'])} novih promjena")
    if bb:
        bits.append(f"BNB {n(bb['n_new'])} pumpi u 24 h")
    if nc:
        bits.append(f"{n(nc['n_conf'])} potvrđenih novčanika")
    return "; ".join(bits) or "stanje podataka"


def render(data, interp=None, source="pravila", state=None):
    """The whole e-mail (HTML). data: collect.collect(now) with data["dnevni"] = dnevni.collect(now, state)."""
    now = data["ts"]
    d = data.get("dnevni") or {}
    mid = data.get("midcap") or {}
    interp = interp or {}
    day = time.strftime("%d.%m.%Y.", time.gmtime(now + 3600))
    nv, bb, nc = d.get("novo") or {}, d.get("bnb"), d.get("novcanici")
    kpis = "".join([
        _kpi("Novo u aplikaciji", n(len(nv.get("prs") or [])) if nv else "–", "promjena od zadnjeg izvještaja"), "<td width=3></td>",
        _kpi("BNB pumpe 24 h", n(bb["n_new"]) if bb else "–", f"ukupno {n(bb['summary'].get('pumps'))}" if bb else "nema baze"), "<td width=3></td>",
        _kpi("Novčanici prije pumpe", f"{n(nc['n_conf'])} / {n(nc['n_all'])}" if nc else "–", "potvrđeno / skupina (Solana)"), "<td width=3></td>",
        _kpi("BNB novčanici", f"{n(bb['n_confirmed'])} / {n(bb['n_groups'])}" if bb else "–", "potvrđeno / na popisu"),
    ])
    out = [section("Ukratko", bullets(ukratko(d, mid, now) + list(interp.get("ukratko") or [])))]
    sp = data.get("spend") or []
    if sp:
        out.append(section(f'<span style="color:{R.BAD}">Hitno: potrošnja</span>',
                           "".join(para(f"{a['title']}: {a['detail']}") for a in sp), ("/usage", "Potrošnja")))
    out.append(section("Što je novo u aplikaciji", novo_html(nv, now), ("/novo", "Što je novo")))
    out.append(section("Osvježeni podaci", svjeze_html(d.get("svjeze"), now)))
    out.append(section("BNB Chain", bnb_html(bb, now), ("/bnb", "BNB Chain")))
    out.append(section("Novčanici prije pumpe (Solana)", novcanici_html(nc, now), ("/wallets", "Novčanici")))
    tr = trading_html(mid)
    if tr:
        out.append(section("Trgovanje (demo)", tr, ("/strategije", "Usporedba strategija")))
    costs = R.costs_rows(mid.get("troskovi") or {}) if mid.get("troskovi") else []
    if costs:
        out.append(section("Trošak jučer po izvoru", R.table(["Izvor", "Jučer"], [[e(a), e(b)] for a, b in costs]), ("/usage", "Potrošnja")))
    if data.get("tjedni_trosak"):
        try:
            from report import tjedni
            out.append(section("Tjedni trošak po izvoru", tjedni.html(data["tjedni_trosak"], R), ("/usage", "Potrošnja")))
        except Exception as ex:  # noqa: BLE001
            out.append(section("Tjedni trošak po izvoru", para(f"nije izmjereno ({type(ex).__name__})")))
    tw = d.get("trosak_upozorenja") or []   # 8.12. (prijedlog 13); on Mondays the weekly section carries them
    if tw and not (data.get("tjedni_trosak") or {}).get("pregled"):
        out.append(section("Trošak: upozorenja", bullets(tw), ("/usage", "Potrošnja")))
    if interp.get("upozorenja"):
        out.append(section("Upozorenja", bullets(interp["upozorenja"])))
    out.append(section("Server", server_html(d.get("server"))))
    src = "AI interpretacija: " + e(source) if source and not str(source).startswith("pravila") else "Bez AI poziva (pravila)"
    head = e(title(d, interp))
    return f"""<!DOCTYPE html><html lang="hr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Jutarnji izvještaj {day}</title></head>
<body style="margin:0;padding:0;background:{R.BG};{R.FONT};color:{R.INK}">
<table width="100%" cellpadding=0 cellspacing=0 style="background:{R.BG}"><tr><td align="center" style="padding:16px 8px">
<table width="680" cellpadding=0 cellspacing=0 style="max-width:680px;width:100%">
<tr><td style="padding:0 2px 12px"><div style="font-size:12px;color:{R.MUT}">MemeSonar · jutarnji izvještaj · {day}</div>
<div style="font-size:22px;font-weight:800;line-height:1.25;margin-top:4px">{head}</div></td></tr>
<tr><td><table width="100%" cellpadding=0 cellspacing=0><tr>{kpis}</tr></table></td></tr>
<tr><td style="height:12px;font-size:0">&nbsp;</td></tr>
{"".join(out)}
<tr><td style="font-size:11px;color:{R.MUT};padding:4px 2px 20px">{src} · podaci iz baza bota, bez plaćenih poziva ·
{link("/izvjestaj", "svi izvještaji")} · {link("/novo", "što je novo")} · {link("/bnb", "BNB")} · {link("/", "aplikacija")}</td></tr>
</table></td></tr></table></body></html>"""
