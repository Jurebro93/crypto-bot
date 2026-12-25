"""/pregled: the page the app opens on (Nicholas 4.11.: "da se ne otvara stranica tokens, nego pregled").

10.11. (Jure: "Ostalo mi se sviđa", prijedlog audit/2026-11-10/ui-prijedlozi.md 3.1, maketa makete/pregled.html): one
answer first, short rows after it, everything else one tap away. Top to bottom:
  * "Najbolji ulaz sada": the compact "Prijedlog za danas" (ui/prijedlog.compact: hero + rows + the exit rule; the
    whole old text in a pop-up). The box lives only here.
  * "Vrijedi pratiti": the influencer by the one verdict (ui/kolsummary, 1 h and 24 h) and the wallet to copy.
  * "Ovaj tjedan": Autopilot state, the best trade of the week, the strategies in demo (with their honest verdict),
    wallet buys and sells in 24 h.
  * "Podaci alata: N novih zapisa ovaj tjedan": the old data tiles as rows in a pop-up.
The old blocks (strategy card, data tiles, "Zanimljivo sada", "Brzi linkovi") stay as functions below for any caller.

Everything is read-only: small queries on strat.db, kol.db, trade.db and tg.db plus the shared "first seen" series
(ui/overview._first_seen, file-cached 10 min). The page is the same for everyone, so it is pre-rendered in a child
process like /tokens (run_ui.HEAVY / WARM) and cached (ui/pagecache). Any block that fails is left out or shows a short
line instead of breaking the page.
"""
import glob
import os
import sqlite3
import time

from ui import data
from ui.html import esc, tlink

WEEK = 7 * 86400

CSS = """<style>
.ov-hero{background:linear-gradient(135deg,color-mix(in srgb,var(--acc) 9%,var(--card)),var(--card));border:1px solid var(--line);
 border-radius:14px;padding:16px 18px;margin:0 0 18px}
.ov-hero .k{font-size:12.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em}
.ov-hero .n{font-size:22px;font-weight:650;margin:2px 0 4px}
.ov-hero .r{font-size:36px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1.1}
.ov-hero .s{font-size:14px;margin-top:6px}
.ov-rank{list-style:none;padding:0;margin:12px 0 0;display:grid;gap:4px;font-size:14px}
.ov-rank li{display:flex;justify-content:space-between;gap:10px;border-top:1px solid var(--line);padding-top:5px}
.ov-rank li span:last-child{font-variant-numeric:tabular-nums;white-space:nowrap}
.ov-g{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px;margin:6px 0 18px}
.ov-t{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:11px 14px}
.ov-t .l{font-size:12.5px;color:var(--mut)}.ov-t .v{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums}
.ov-t .d{font-size:13px;margin-top:2px}
.ov-hl{list-style:none;padding:0;margin:6px 0 18px;display:grid;gap:8px}
.ov-hl li{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;display:flex;gap:12px;align-items:flex-start}
.ov-hl .i{font-size:22px;line-height:1.2}.ov-hl .x{min-width:0}.ov-hl .x .tt{display:block;font-size:13px;color:var(--mut);font-weight:500}
.ov-hl .x a.more{white-space:nowrap}
@media(max-width:700px){.ov-g{grid-template-columns:1fr 1fr}.ov-t .v{font-size:20px}.ov-hero .r{font-size:30px}}
</style>"""


def _ro(path, timeout=5):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    try:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)
    except sqlite3.Error:
        return None


def _pct(x, digits=1):
    if x is None:
        return "–"
    cls = "pos" if x > 0 else "neg" if x < 0 else "mut"
    return f'<span class={cls}>{x:+.{digits}%}</span>'


# ---------- 1. the most profitable strategy ----------

def strategies(now=None):
    """The five strategy accounts ranked by account value, each with its change over the last 24 h and 7 days
    (from the equity snapshots), or None before strat.db exists."""
    from strat import run, store
    now = now or time.time()
    con = store.ro()
    if con is None:
        return None
    try:
        cfg = run.load_config()
        summ = run.summary(con, cfg, run.exit_rules(now))
        start = float(store.kv_get(con, "start_ts", now) or now)

        def value_at(key, ts):
            r = con.execute("SELECT value FROM equity WHERE strat=? AND ts<=? ORDER BY ts DESC LIMIT 1", (key, ts)).fetchone()
            return r[0] if r else None
        for s in summ:
            v1 = value_at(s["key"], now - 86400)
            v7 = value_at(s["key"], now - WEEK) if now - start >= WEEK else None   # younger: "od početka" says it
            s["d24"] = (s["value"] - v1) / cfg["bankroll_usd"] if v1 is not None else None
            s["d7"] = (s["value"] - v7) / cfg["bankroll_usd"] if v7 is not None else None
    finally:
        con.close()
    return {"cfg": cfg, "days": max(0.0, (now - start) / 86400),
            "rank": sorted(summ, key=lambda s: -s["value"])}


def _real(s, bankroll):
    """What a real $1,000 account would hold: the no-borrowing replay of the closed trades (strat/robust.portfolio).
    The research ledger keeps buying below $0 so a strategy collects trades to learn from (config cash_limit false);
    that number can read "-377 %" of a $1,000 account, which no real account can do (9.11., Jure: be self-critical)."""
    pf = s.get("portfolio") or {}
    v = pf.get("value")
    if v is None:
        return s["value"], s["ret"]
    return v, v / bankroll - 1


def _ranked(st):
    """(strategies best first, the random control or None) by what a real account would hold.
    9.11. (Jure: be self-critical): ranked by what a real $1,000 would hold (no borrowing), not by the research ledger,
    which keeps buying below $0 and showed "-377 %" accounts; see _real(). The control is a yardstick, not a contender."""
    bankroll = st["cfg"]["bankroll_usd"]
    rows = []
    for s in st["rank"]:
        v, r = _real(s, bankroll)
        rows.append({**s, "real_value": v, "real_ret": r})
    control = next((s for s in rows if s["key"] == "kontrola"), None)
    rank = sorted((s for s in rows if s["key"] != "kontrola"), key=lambda s: -s["real_value"]) or rows
    return rank, control


def _strategy_info(st, best, winners, hidden, control):
    """The pop-up behind "Vidi više": what is measured, how to read it, and the conclusion for the leader."""
    cfg = st["cfg"]
    rb = best.get("robust") or {}
    pf = best.get("portfolio") or {}
    stt = best.get("status") or ()
    n_all = len(st["rank"])
    hit = f"{best['hit']:.0%}" if best.get("hit") is not None else "–"
    p15 = f"{best['p15']:.0%}" if best.get("p15") is not None else "–"
    ctrl = (f"Nasumični ulaz (kontrola) iz istog skenera stoji na {_pct(control['ret'])} nakon {control['closed']} "
            f"zatvorenih: toliko gubi tržište samo po sebi u ovom razdoblju." if control else
            "Nasumična kontrola još nema zatvorenih tradeova.")
    conc = ""
    if rb:
        if rb.get("concentrated"):
            conc = (f"Ukupno zatvoreno {rb['total']:+,.0f} $, ali najbolji trade nosi {rb['best']:+,.0f} $; bez njega "
                    f"{rb['no_best']:+,.0f} $, bez 5 najboljih {rb['no_top5']:+,.0f} $. <b>Rezultat ovisi o jednom tradeu</b>, "
                    "to nije dokaz da pravilo radi.")
        else:
            conc = (f"Ukupno zatvoreno {rb['total']:+,.0f} $; bez najboljeg tradea {rb['no_best']:+,.0f} $, bez 5 najboljih "
                    f"{rb['no_top5']:+,.0f} $.")
    skipped = (f" ({pf['skipped']} ulaza preskočeno jer na računu nije bilo novca)" if pf.get("skipped") else "")
    verdict = f"<b>{esc(stt[1])}</b> · {esc(stt[2])}" if len(stt) >= 3 else "–"
    body = (
        f"<h3>Što se mjeri</h3>"
        f"<p>{n_all} odvojenih demo računa po ${cfg['bankroll_usd']:,.0f}, od {st['days']:.0f} dana. Svaki kupuje po jednom "
        f"pravilu (izvoru signala), s ulogom ${cfg.get('size_usd', 50)} po ulazu, a svi izlaze po istim pravilima, pa se "
        f"izvori uspoređuju pošteno. Cijene su javne tržišne cijene, uz realan trošak kupnje i prodaje. "
        f"Nikad pravi novac.</p>"
        f"<h3>Kako čitati brojke</h3>"
        f"<ul><li><b>S pravih ${cfg['bankroll_usd']:,.0f}</b>: isti zatvoreni tradeovi ponovljeni s fiksnim računom bez "
        f"posuđivanja; ulaz za koji nema gotovine se preskače. To je broj na ovoj kartici.</li>"
        f"<li><b>Istraživačka knjiga</b>: račun koji kupuje i kad potroši novac, da strategija skupi dovoljno tradeova za "
        f"učenje; zato na stranici Usporedba strategija može pasti ispod nule. Nije rezultat koji bi pravi račun imao.</li>"
        f"<li><b>Tradeova u plusu</b>: udio zatvorenih tradeova s dobiti. <b>≥ +15 %</b>: udio koji je dosegao +15 %.</li>"
        f"<li><b>Presuda</b>: <i>uči</i> dok nema 100 zatvorenih; <i>kandidat</i> tek kad po tradeu pobjeđuje nasumični ulaz, "
        f"u obje polovice razdoblja i bez 5 najboljih tradeova; inače <i>ne diraj pravi novac</i>. Kandidat znači daljnje "
        f"testiranje, ne pravi novac.</li>"
        f"<li>Ovdje su samo strategije u plusu; {hidden} ih je u minusu ili bez tradeova i vide se na punoj stranici.</li></ul>"
        f"<h3>Zaključak za {esc(best['icon'])} {esc(best['name'])}</h3>"
        f"<p>S pravih ${cfg['bankroll_usd']:,.0f}: <b>${pf.get('value', best['value']):,.0f}</b>{skipped}. "
        f"{best['closed']} zatvorenih, {hit} u plusu, {p15} doseglo +15 %. {conc}</p>"
        f"<p>{ctrl}</p><p>Presuda: {verdict}.</p>"
        f"<h3>Što još nije pouzdano</h3>"
        f"<p>Otvorene pozicije vrijede po zadnjoj viđenoj cijeni, a za mrtve tokene ta cijena može biti stara. Demo ne "
        f"plaća pravi slippage pri ulazu u tanke tokene. Razdoblje je kratko ({st['days']:.0f} dana) i jedno tržišno "
        f"stanje; presuda se mijenja kad kontrola i strategije skupe više tradeova.</p>")
    return ("<dialog id=strat-info><div class=bar2><button onclick=\"this.closest('dialog').close()\">Zatvori ✕</button></div>"
            f"<div class=body>{body}</div></dialog>"
            "<script>(function(){var d=document.getElementById('strat-info');if(d)d.addEventListener('click',function(e){"
            "if(e.target===d)d.close()})})()</script>")


def strategy_html(now=None):
    try:
        st = strategies(now)
    except Exception as e:  # noqa: BLE001 - a broken block never takes the page down
        return f"<div class=card>Usporedba strategija se trenutno ne može prikazati ({esc(type(e).__name__)}).</div>"
    if not st or not any(s["closed"] + s["open"] for s in st["rank"]):
        return ("<div class=ov-hero><div class=k>Najprofitabilnija strategija</div><div class=s>Pet demo računa po $1000 "
                "još nema nijedan trade. Prvi ulazi dolaze unutar par minuta nakon pokretanja.</div>"
                "<div class=\"s r-pri\"><a href=/strategije>Usporedba strategija →</a></div></div>")
    cfg = st["cfg"]
    bankroll = cfg["bankroll_usd"]
    rank, control = _ranked(st)
    best = rank[0]
    total = sum(s["closed"] for s in rank)
    profit = best["real_value"] - bankroll
    hit = f"{best['hit']:.0%}" if best["hit"] is not None else "–"
    early = (f"<div class=s>⏳ Još je rano: zatvoreno {total} tradeova. Pouzdan pobjednik treba ~20 zatvorenih po "
             "strategiji.</div>" if total < 20 * len(rank) else "")
    lead = "vodi" if best["real_ret"] > 0 else "najmanje gubi"
    # the same verdict as on /strategije (strat/robust.py): "uči" until 100 closed trades, "kandidat" only when it
    # beats the random control; without it "+342 %" on 33 trades read as a proven winner (4.11.)
    stt = best.get("status") or ()
    verdict = (f'<div class=s>Presuda: <b>{esc(stt[1])}</b> · {esc(stt[2])}</div>' if len(stt) >= 3 else "")
    rb = best.get("robust") or {}
    conc = (f'<div class=s>⚠ Bez najboljeg tradea: <b>{rb["no_best"]:+,.0f} $</b>. Plus nosi jedan trade.</div>'
            if rb.get("concentrated") else "")
    d7 = (f" · zadnjih 7 dana {_pct(best['d7'])}" if best.get("d7") is not None else "")
    d24 = (f" · zadnja 24 h {_pct(best['d24'])}" if best.get("d24") is not None else "")
    # 9.11. (audit P69): d24/d7 come from the equity snapshots of the research ledger (open positions at mark, buys
    # below $0), not from the "s pravih $1000" replay the card ranks by; say so instead of mixing the two books
    if d24 or d7:
        d7 += (' <span class=mut title="Promjena istraživačke knjige (equity snimke: otvorene pozicije po zadnjoj cijeni, '
               'kupnje i kad nema gotovine), ne replaya s pravih $1000; dok račun ne ostane bez gotovine brojke se poklapaju">'
               '(istraživačka knjiga)</span>')
    # 9.11. (Jure): only strategies in profit are listed here; the losers are a count and a link, the full table is
    # on /strategije. A reader deciding what to follow does not need twelve red rows.
    winners = [s for s in rank[1:] if s["real_ret"] > 0 and s["closed"]]
    hidden = len(rank) - 1 - len(winners)
    others = "".join(f'<li><span>{i}. {esc(s["icon"])} {esc(s["name"])}</span><span>{_pct(s["real_ret"])} · '
                     f'${s["real_value"]:,.0f}</span></li>' for i, s in enumerate(winners, 2))
    rest = (f'<div class=s>Još {hidden} strategija je u minusu ili bez tradeova; ovdje se ne prikazuju.</div>' if hidden else "")
    return (f'<div class=ov-hero><div class=k>Najprofitabilnija strategija · {lead} · s pravih ${bankroll:,.0f}</div>'
            f'<div class=n>{esc(best["icon"])} {esc(best["name"])}</div>'
            f'<div class="r {"pos" if best["real_ret"] > 0 else "neg" if best["real_ret"] < 0 else ""}">{best["real_ret"]:+.1%}</div>'
            f'<div class=s>${bankroll:,.0f} → <b>${best["real_value"]:,.0f}</b> ({profit:+,.0f} $) za '
            f'{st["days"]:.1f} dana{d24}{d7}</div>'
            f'<div class=s>{best["closed"]} zatvorenih tradeova, {hit} tradeova u plusu · {esc(best.get("opis") or "")}</div>'
            f'{verdict}{conc}{early}' + (f'<ul class=ov-rank>{others}</ul>' if others else "") + rest +
            '<div class=s style="margin-top:10px"><a class=r-pri href=/strategije>Sve strategije, graf i tradeovi →</a> · '
            '<a href="#" onclick="document.getElementById(\'strat-info\').showModal();return false">'
            'Vidi više: što se mjerilo, kako i zaključak</a></div></div>'
            + _strategy_info(st, best, winners, hidden, control))


# ---------- 2. how much data, and growth against last week ----------

def hype_db_path():
    from live import store as lstore
    return lstore.HYPE_DB


def _week_counts(tss, now):
    """(total, new in the last 7 days, new in the 7 days before)."""
    a = b = 0
    for t in tss:
        if not t:
            continue
        if t > now - WEEK:
            a += 1
        elif t > now - 2 * WEEK:
            b += 1
    return len(tss), a, b


def _sql_counts(path, table, col, now, where="1=1"):
    con = _ro(path)
    if con is None:
        return None
    try:
        r = con.execute(f"SELECT COUNT(*), COALESCE(SUM({col} > ?), 0), COALESCE(SUM({col} > ? AND {col} <= ?), 0) "
                        f"FROM {table} WHERE {where}", (now - WEEK, now - 2 * WEEK, now - WEEK)).fetchone()
        return int(r[0]), int(r[1]), int(r[2])
    except sqlite3.Error:
        return None
    finally:
        con.close()


def _sql_counts_many(path, table, col, now, wheres):
    """[_sql_counts(path, table, col, now, w) for w in wheres] in ONE pass over the table (None for all when the file
    or the read fails). 10.11. (pregled): kol.db calls was read twice per build (posts, then wallet swaps); one pass
    pays for the influencer verdict the new Pregled reads (ui/kolsummary), so the build does not get heavier."""
    con = _ro(path)
    if con is None:
        return [None] * len(wheres)
    try:
        sel = ", ".join(f"COALESCE(SUM({w}), 0), COALESCE(SUM(({w}) AND {col} > ?), 0), "
                        f"COALESCE(SUM(({w}) AND {col} > ? AND {col} <= ?), 0)" for w in wheres)
        args = []
        for _ in wheres:
            args += [now - WEEK, now - 2 * WEEK, now - WEEK]
        r = con.execute(f"SELECT {sel} FROM {table}", args).fetchone()
        return [(int(r[3 * i]), int(r[3 * i + 1]), int(r[3 * i + 2])) for i in range(len(wheres))]
    except sqlite3.Error:
        return [None] * len(wheres)
    finally:
        con.close()


def _midcap_db():
    try:
        from veliki import midcap
        return midcap.db_path()
    except Exception:  # noqa: BLE001
        return None


def _ins_db():
    try:
        from insajderi import store as istore
        return istore.db_path()
    except Exception:  # noqa: BLE001
        return None


COUNTS_TTL_S = 3600   # the whole-table counts of the footer (they read ~1 M rows); the pop-up says when they were counted


def metrics(now=None):
    """[(icon, label, href, (total, this week, last week))] for every kind of data the tool collects. 25.12. (brzina):
    counted at most once an hour in the running dashboard (data.shared); it was counted again on every page build."""
    global _brojano
    from kol import store as kol_store
    now = now or time.time()
    name = f"pregled_brojevi:{data.WALLET_DB}:{kol_store.DB}:{_midcap_db()}:{_ins_db()}"

    def count():
        rows = _metrics_now(now)
        return {"ts": now, "rows": rows} if rows else {}
    got = data.shared(name, COUNTS_TTL_S, count)
    _brojano = got.get("ts") or now
    return got.get("rows") or []


_brojano = 0.0   # when the numbers of the last metrics() were counted


def _metrics_now(now):
    from kol import store as kol_store
    try:   # 25.12.: only the registry's dates; overview._first_seen() reads five more series this page never shows
        wal = [r["first_seen"] for r in data.multi("wallets", "SELECT wallet, first_seen FROM wallets",
                                                   key=lambda r: r["wallet"]) if r["first_seen"]]
        series = {"Walleta u registru": wal}
    except Exception:  # noqa: BLE001
        series = {}
    out = []
    # 19.11.: the hype scanner's tokens and rug checks are no longer collected (ops/fokus OFF since 15.11.): not counted
    for icon, label, href, key in (("👛", "Novčanici u registru", "/wallets", "Walleta u registru"),):
        if series.get(key):
            out.append((icon, label, href, _week_counts(series[key], now)))
    # kol.db keeps more than X accounts and their calls: Telegram channels ('tg:'), tracked wallets ('w:') and every
    # swap of a tracked wallet (kind 'buy' / 'sell', ~1,500 a round) live in the same tables. Until 4.11. the page
    # counted all of it as "Influenceri (X)" and "Pozivi influencera" (185,022 "calls", mostly wallet swaps).
    not_x = "handle NOT LIKE 'tg:%' AND handle NOT LIKE 'w:%'"
    specs = (
            ("📣", "Influenceri (X)", "/kol", kol_store.DB, "kols", "first_seen", not_x),
            # 19.11.: X only (vlasnik: "Telegram KOLs makni iz izračuna"); no PumpPortal launches (live: RETARGET)
            ("🗣", "Pozivi influencera (X)", "/kol", kol_store.DB, "calls", "ts", "kind = 'call' AND handle NOT LIKE 'tg:%'"),
            # 9.11. (audit P70): calls buy/sell come from every Helius-webhook wallet (leaderboard), not only followed ones
            ("👛", "Kupnje i prodaje svih webhook novčanika", "/kol", kol_store.DB, "calls", "ts", "kind IN ('buy', 'sell')"),
            ("🪙", "Midcap tokeni koje smo pratili", "/tokens", _midcap_db(), "tokens", "first_ts", "1=1"),
            ("📈", "Skokovi midcapova (pumpe)", "/tokens?t=skok", _ins_db(), "i2_events", "t0", "tier IS NOT NULL"),
            ("🔎", "Rani kupci pumpi", "/wallets", _ins_db(), "i2_part", "buy_ts", "bought_before = 1"))
    # 10.11. (pregled): the specs that read the same table and column are counted in one pass (_sql_counts_many)
    groups = {}
    for i, (_i, _l, _h, path, table, col, where) in enumerate(specs):
        groups.setdefault((path, table, col), []).append((i, where))
    counts = {}
    for (path, table, col), items in groups.items():
        if len(items) == 1:
            counts[items[0][0]] = _sql_counts(path, table, col, now, items[0][1])
        else:
            for (i, _w), c in zip(items, _sql_counts_many(path, table, col, now, [w for _, w in items])):
                counts[i] = c
    for i, (icon, label, href, *_rest) in enumerate(specs):
        c = counts.get(i)
        if c and c[0]:
            out.append((icon, label, href, c))
    return out


def _all_dbs():
    """Every SQLite file of the tool (the repo folder holds them, symlinked to the server disk)."""
    return sorted({os.path.realpath(p) for p in glob.glob(os.path.join(data.HERE, "*.db"))})


def _db_totals_now():
    rows = size = 0
    for p in _all_dbs():
        try:
            size += os.path.getsize(p)
        except OSError:
            continue
        con = _ro(p)
        if con is None:
            continue
        try:
            for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                try:
                    # MAX(rowid) instead of COUNT(*): instant on a 600 MB table (COUNT reads it all); a few deleted
                    # rows make it slightly high, which is fine for "about how much data". Not for a table whose
                    # rowid IS a data column ("ts INTEGER PRIMARY KEY", "day INTEGER PRIMARY KEY"): there MAX(rowid)
                    # is a timestamp, and the page showed ~7 billion rows in 1.5 GB (4.11.). Those are counted.
                    rows += con.execute(f"SELECT {_count_expr(con, t)} FROM [{t}]").fetchone()[0]
                except sqlite3.Error:
                    pass
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return rows, size, len(_all_dbs())


def _count_expr(con, table):
    """COUNT(*) when a single INTEGER column is the primary key (the rowid then holds its values: timestamps, days,
    ids from outside), else COALESCE(MAX(rowid), 0). AUTOINCREMENT ids stay on the fast path."""
    cols = con.execute(f"PRAGMA table_info([{table}])").fetchall()
    pk = [c for c in cols if c[5]]
    if len(pk) == 1 and (pk[0][2] or "").strip().upper() == "INTEGER":
        seq = con.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'sqlite_sequence'").fetchone()[0]
        if not (seq and con.execute("SELECT COUNT(*) FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()[0]):
            return "COUNT(*)"
    return "COALESCE(MAX(rowid), 0)"


def db_totals():
    """(rows in all databases, bytes on disk, number of databases); counted at most once an hour."""
    return data.ttl_cache(f"pregled_db_totals:{data.HERE}", COUNTS_TTL_S, _db_totals_now)


def _growth_line(new, prev):
    if not new and not prev:
        return "<span class=mut>ništa novo ovaj tjedan</span>"
    if not prev:
        return f"<span class=pos>+{new:,}</span> ovaj tjedan <span class=mut>(prošli 0)</span>"
    r = new / prev - 1
    if abs(r) < 0.005:
        r = 0.0
    arrow = "▲" if r > 0.05 else "▼" if r < -0.05 else "≈"
    cls = "pos" if r > 0.05 else "neg" if r < -0.05 else "mut"
    pct = f"{r:+.0%}" if r else "0%"
    return (f"<b>+{new:,}</b> ovaj tjedan · <span class={cls}>{arrow} {pct}</span> "
            f"<span class=mut>vs prošli (+{prev:,})</span>")


def data_html(now=None):
    now = now or time.time()
    try:
        ms = metrics(now)
    except Exception as e:  # noqa: BLE001
        return f"<div class=card>Podaci se trenutno ne mogu prebrojati ({esc(type(e).__name__)}).</div>"
    try:
        rows, size, n_db = db_totals()
    except Exception:  # noqa: BLE001
        rows, size, n_db = 0, 0, 0
    tiles = []
    if rows:
        tiles.append(f'<div class=ov-t><div class=l>🗄 Ukupno zapisa</div><div class=v>~{rows:,}</div>'
                     f'<div class="d mut">{size / 1e9:.2f} GB u {n_db} baza</div></div>')
    for icon, label, href, (total, new, prev) in ms:
        tiles.append(f'<a class=ov-t href="{href}" style="text-decoration:none;color:inherit"><div class=l>{icon} {esc(label)}</div>'
                     f'<div class=v>{total:,}</div><div class=d>{_growth_line(new, prev)}</div></a>')
    new_w = sum(m[3][1] for m in ms)
    prev_w = sum(m[3][2] for m in ms)
    summary = ""
    if prev_w:
        r = new_w / prev_w - 1
        word = "više" if r >= 0 else "manje"
        summary = (f"<p class=s style='margin:2px 0 8px'>Ovaj tjedan alat je skupio <b>{new_w:,}</b> novih zapisa, "
                   f"<b class={'pos' if r >= 0 else 'neg'}>{abs(r):.0%} {word}</b> nego prošli tjedan ({prev_w:,}).</p>")
    elif new_w:
        summary = f"<p class=s style='margin:2px 0 8px'>Ovaj tjedan alat je skupio <b>{new_w:,}</b> novih zapisa.</p>"
    return summary + "<div class=ov-g>" + "".join(tiles) + "</div>"


# ---------- 3. worth a look right now ----------

def _hl(icon, title, body, href=None, more="Otvori"):
    link = f' <a class=more href="{href}">{esc(more)} →</a>' if href else ""
    return f"<li><span class=i>{icon}</span><span class=x><span class=tt>{esc(title)}</span>{body}{link}</span></li>"


def _hl_win():
    from ui import wins
    w = wins.collect(7, 1)
    if not w:
        return None
    w = w[0]
    who = "Demo bot" if w["who"] == "bot" else esc(w["who"])
    return _hl("🏆", "Najveći pogodak tjedna",
               f'{who}: {tlink(w["token"], w["symbol"])} <b class=pos>{w["ret"]:+.0%}</b> ({w["pnl"]:+,.0f} $), '
               f'na vrhu bi bilo {w["peak"]:+.0%}.', "/natjecanje", "Natjecanje")


def _hl_kol():
    from ui import core
    from ui.kol import klink
    con = core._con()
    if con is None:
        return None
    try:
        ks = core.top_kols(con, n=5)
    finally:
        con.close()
    if not ks:
        return None
    # 9.11. (audit P43): among the top accounts by call power, the one with the best +15 % before the stop on the
    # minute measure (kol/minute, the measure the real-money follows are chosen by); the 24-h fuse is the old measure
    from ui.kol import minute_stats
    ms, hot = minute_stats()
    k = max(ks, key=lambda x: ((ms.get(x["handle"]) or {}).get("hit15", -1), x["score"] or 0))
    s = k["s"]
    m = ms.get(k["handle"])
    minute = (f' Minutna provjera: +15 % prije stopa {m["hit15"]:.0%}, stop prvi {m["sl"]:.0%} na {m["n"]} poziva'
              + (" · 🔥 vruća lista" if k["handle"] in hot else "") + "." if m else
              " Minutna provjera još nema njegovih poziva.")
    return _hl("📣", "Najbolji influencer",
               f'{klink(k["handle"])}: od {s.get("measured", 0)} izmjerenih poziva {(s.get("hit_rate") or 0):.0%} '
               f'naraste +50 % u 24 h (stara mjera), medijan vrha u 24 h {_pct(s.get("med_max24"), 0)}.{minute}',
               "/kol", "Svi influenceri")


def _hl_converge(now):
    """The token that most independent sources (X, Telegram, on-chain) called together in the last 24 h."""
    from kol import converge, store as kol_store
    con = _ro(kol_store.DB)
    if con is None:
        return None
    skip = converge.majors()   # WBTC & co. are not "called"; they are what wallets trade through
    try:   # 9.11. (audit P71): rugged-and-archived tokens are out, like on every other page
        from rugfilter import archive
        gone = archive.blocked()
    except Exception:  # noqa: BLE001
        gone = frozenset()
    try:
        # 9.11. (audit P71): the same symbol rule as the Autopilot (kol/converge.not_a_memecoin: wrapped assets,
        # xStocks), so a COINx cannot be the page's hot token while the Autopilot refuses it; the 24-h window stays
        # (the page is pre-rendered for everyone and a 30-min window would mostly be empty)
        r = next((row for row in con.execute(
            "SELECT c.token, t.symbol, c.n_x, c.n_tg, c.n_chain, c.ts FROM converge c "
            "LEFT JOIN tokens t ON t.token = c.token WHERE c.ts >= ? "
            "ORDER BY (COALESCE(c.n_x,0) + COALESCE(c.n_tg,0) + COALESCE(c.n_chain,0)) DESC, c.score DESC LIMIT 20",
            (now - 86400,)) if row[0] not in skip and row[0] not in gone
            and not converge.not_a_memecoin(row[0], row[1])), None)
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not r:
        return None
    tok, sym, nx, ntg, nch, cts = r
    # n_chain counts every webhook wallet (kol/converge), not only the followed ones: say so
    parts = [f"{n} {w}" for n, w in ((nx, "na X-u"), (ntg, "na Telegramu"), (nch, "webhook novčanika")) if n]
    if not parts:
        return None
    from ui.html import ago
    when = f' <span class=mut>(zadnji poziv {ago(cts)[0]})</span>' if cts else ""
    return _hl("🔥", "Najviše izvora zove isti token (24 h)",
               f'{tlink(tok, sym)}: {", ".join(parts)}.{when}', f"/token/{tok}", "Analiza tokena")


def _hl_wallets(now):
    from ui import core
    con = core._con()
    if con is None:
        return None
    try:
        b, s = con.execute("SELECT COALESCE(SUM(kind='buy'),0), COALESCE(SUM(kind='sell'),0) FROM calls "
                           "WHERE kind IN ('buy','sell') AND ts >= ?", (now - 86400,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not b and not s:
        return None
    # 9.11. (audit P70): kol.db calls buy/sell are the swaps of ALL ~100 webhook wallets (data for the leaderboards);
    # the Autopilot's "praćeni" are only the wallets the real-money account follows plus the proven-twice list
    # (ui/pravitrade.followed_wallets), so the two populations get two names and two numbers
    extra = _followed_buys(now)
    return _hl("👛", "Svi webhook novčanici u zadnja 24 h",
               f"<b class=pos>{b:,}</b> kupnji i <b class=neg>{s:,}</b> prodaja (svih praćenih leaderboard novčanika)."
               + (f' Praćeni + dokazani (Autopilot): <b>{extra:,}</b> kupnji · <a href="/pravi-trade#zovu">Zovu sada</a>.'
                  if extra is not None else ""), "/wallets", "Tko je kupio")


def _followed_buys(now):
    """Buys in the last 24 h of the wallets the Autopilot counts as calls (follows + proven twice), from hype.db
    chain_trades like pravitrade.gather_callers; None when nothing is followed or the sources are missing."""
    try:
        from ui import pravitrade
        from league import copy
        followed = sorted(pravitrade.followed_wallets())
        if not followed:
            return None
        con = _ro(copy._paths()["hype"])
        if con is None:
            return None
        try:
            q = ",".join("?" * len(followed))
            return con.execute(f"SELECT COUNT(*) FROM chain_trades WHERE side = 'buy' AND ts >= ? AND wallet IN ({q})",
                               (int(now) - 86400, *followed)).fetchone()[0]
        finally:
            con.close()
    except Exception:  # noqa: BLE001 - the highlight works without the Autopilot number
        return None


def _hl_strategy_trade(now):
    """The best closed strategy trade of the last 7 days."""
    from strat import store
    con = store.ro()
    if con is None:
        return None
    try:
        from kvaliteta import zdravlje
        r = con.execute("SELECT strat, token, symbol, pnl_usd, ret FROM positions WHERE status='closed' AND "
                        "closed_ts >= ?" + zdravlje.bez_sql() + " ORDER BY pnl_usd DESC LIMIT 1", (now - WEEK,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not r or not (r[3] or 0) > 0:
        return None
    from strat import run
    names = {s["key"]: f'{s["icon"]} {s["name"]}' for s in run.load_config()["strategies"]}
    return _hl("🎯", "Najbolji trade strategija (7 dana)",
               f'{esc(names.get(r[0], r[0]))}: {tlink(r[1], r[2])} <b class=pos>{(r[4] or 0):+.0%}</b> '
               f'({r[3]:+,.0f} $).', "/strategije#tradeovi", "Svi tradeovi")


def highlights_html(now=None):
    now = now or time.time()
    items = []
    for fn in (lambda: _hl_converge(now), _hl_win, lambda: _hl_strategy_trade(now), _hl_kol, lambda: _hl_wallets(now)):
        try:
            x = fn()
        except Exception:  # noqa: BLE001 - one broken highlight is just left out
            x = None
        if x:
            items.append(x)
    if not items:
        return "<div class=card>Još nema dovoljno podataka za zanimljivosti.</div>"
    return "<ul class=ov-hl>" + "".join(items) + "</ul>"


# ---------- 4. quick links ----------

QUICK = ["/tokens", "/kol", "/wallets", "/strategije", "/paper", "/events", "/natjecanje", "/pojmovnik"]


def links_html():
    from ui.html import SECTIONS, _role_cls
    pages = {p["href"]: p for _, items in SECTIONS for p in items}
    cards = [f'<a class="mapcard{_role_cls(h)}" href="{h}"><span class=mi>{pages[h]["icon"]}</span>'
             f'<b>{esc(pages[h]["name"])}</b><span class=mut>{esc(pages[h]["desc"])}</span></a>'
             for h in QUICK if h in pages]
    return "<div class=mapgrid>" + "".join(cards) + "</div>"


# ---------- 10.11. the calm Pregled: rows (ui/redak.py) ----------------------------------------------------------------

DAYS = ("ponedjeljak", "utorak", "srijeda", "četvrtak", "petak", "subota", "nedjelja")
MONTHS = ("siječnja", "veljače", "ožujka", "travnja", "svibnja", "lipnja", "srpnja", "kolovoza", "rujna", "listopada",
          "studenoga", "prosinca")
VERDICT_DAYS = 14    # the window of the influencer verdict, as on the leaderboard and the Autopilot ("najbolji 14 d")


def plural(n, one, few, many):
    """Croatian noun form for a count: plural(1, "kupnja", "kupnje", "kupnji") -> "kupnja"; 3 -> "kupnje"; 5, 11, 12 ->
    "kupnji"."""
    n = abs(int(n or 0))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def today(now=None):
    """"Utorak, 10. studenoga" in Zagreb time (the container clock is UTC)."""
    import datetime
    try:
        from zoneinfo import ZoneInfo
        d = datetime.datetime.fromtimestamp(now or time.time(), ZoneInfo("Europe/Zagreb"))
    except Exception:  # noqa: BLE001 - no tz database: local time
        d = datetime.datetime.fromtimestamp(now or time.time())
    day = DAYS[d.weekday()]
    return f"{day[:1].upper()}{day[1:]}, {d.day}. {MONTHS[d.month - 1]}"


def kol_name(handle):
    """"@ime" for X, "ime (Telegram)" for a Telegram channel; no emoji (pravilo 5)."""
    h = handle or ""
    return f"{h[3:]} (Telegram)" if h.startswith("tg:") else f"@{h.lstrip('@')}"


def _kol_meta(handles):
    """({handle: score}, {handles never to recommend: alert bots and paid shillers}) from kol.db, one small read."""
    from kol import store as kol_store
    scores, skip = {}, set()
    con = _ro(kol_store.DB)
    if con is not None:
        try:
            cols = {r[1] for r in con.execute("PRAGMA table_info(kols)")}
            bot = "COALESCE(bot, 0)" if "bot" in cols else "0"
            hs = list(handles)[:500]
            if hs:
                q = ",".join("?" * len(hs))
                for h, sc, b in con.execute(f"SELECT handle, score, {bot} FROM kols WHERE handle IN ({q})", hs):
                    scores[h] = sc
                    if b:
                        skip.add(h.lower())
        except sqlite3.Error:
            pass
        finally:
            con.close()
    try:
        from kol import shillers
        skip |= shillers.handles()
    except Exception:  # noqa: BLE001
        pass
    return scores, skip


def kol_pick(stats=None):
    """(handle, verdict row, score) of the account worth listening to today, or None.
    10.11. (prijedlog 4.0 i 4.4): the one verdict of ui/kolsummary (1 h: +10 % before the −20 % stop, 24 h: in plus a
    day later), not the old "pogodak" (a +50 % wick in 24 h). Only "drži se" and "samo brzo" qualify; the best share
    in the first hour wins (the measure the Autopilot follows by), then the number of measured calls. Alert bots and
    paid shillers are never the answer."""
    from ui import kolsummary
    st = stats if stats is not None else kolsummary.verdict_stats(VERDICT_DAYS)
    good = {h: r for h, r in (st or {}).items() if r.get("key") in ("drzi_se", "samo_brzo")}
    if not good:
        return None
    scores, skip = _kol_meta(good)
    # 19.11. (vlasnik: "Telegram KOLs makni iz izračuna"): a Telegram channel (handle "tg:...") is never the answer
    cands = [(h, r) for h, r in good.items() if h.lower() not in skip and not h.lower().startswith("tg:")]
    if not cands:
        return None
    h, r = max(cands, key=lambda hr: (wilson_low(hr[1].get("hits1"), hr[1].get("n1")), hr[1].get("n1") or 0, hr[0]))
    return h, r, scores.get(h)


def wilson_low(k, n, z=1.64):
    """Lower end of the ~90 % Wilson interval of k hits in n: 4 of 5 (80 %) ranks below 22 of 30 (73 %), so the
    account with more measured calls wins when the shares are close (a small sample is luck as often as skill)."""
    n = int(n or 0)
    if n <= 0:
        return 0.0
    p = max(0.0, min(1.0, (k or 0) / n))
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (c - m) / d


def kol_row(stats=None):
    """The influencer row of "Vrijedi pratiti": "@ime", "● samo brzo · 70 % u 1 h" (prijedlog 4.4), and on the right
    how many measured calls carry it ("30 poziva"). The 0-100 ocjena is a different measure (the 24-h wick is in its
    points) and next to this verdict read as a contradiction ("samo brzo 73 %" over "ocjena 25"); it stays on the
    profile and the leaderboard. Without any verdict yet (minute.db still filling) one honest row to the leaderboard
    instead of a name the numbers do not back."""
    from ui import redak as R
    from urllib.parse import quote
    pick = kol_pick(stats)
    if not pick:
        return R.row("Influenceri", reason="još nijedan nema presudu: minutna provjera tek skuplja pozive", href="/kol")
    h, r, _score = pick
    n1 = int(r.get("n1") or 0)
    reason = R.cat(R.dot(r.get("dot") or ""), r.get("word"), " · ", R.pct(r.get("h1"), sign=False, frac=True), " u 1 h")
    return R.row(kol_name(h), reason=reason, value=R.num(n1), sub=plural(n1, "poziv", "poziva", "poziva"),
                 href=f"/kol/{quote(h)}", title=r.get("sentence"))


def wallet_row(wallets):
    """The wallet row of "Vrijedi pratiti" from prijedlog.wallet_picks: "Vfdn…At74", "novčanik · 68 % dobitnih od
    31", the copy grade."""
    from ui import redak as R
    from ui.html import short
    from urllib.parse import quote
    if not wallets:
        return None
    w = wallets[0]
    s = w.get("stats") or {}
    closed = s.get("closed") or 0
    reason = R.cat("novčanik · ", R.pct(s.get("win_rate") or 0, sign=False, frac=True), " dobitnih od ", R.num(closed))
    if w.get("proven"):
        reason = R.cat(R.dot("good"), "dokazan dvaput · ", R.pct(s.get("win_rate") or 0, sign=False, frac=True),
                       " dobitnih od ", R.num(closed))
    return R.row(short(w["wallet"]), reason=reason, value=w.get("tier"), sub="pouzdanost",
                 href=f"/wallet/{quote(w['wallet'])}")


def autopilot_state():
    """{state, eq, stats} of the Autopilot for its row: the switch (live = real money now), the wallet value from the
    newest equity snapshot and the closed positions of the money it trades. Three small reads of trade.db with the
    public page's own read-only helpers (ui/apjavno); None without trade.db."""
    from ui import apjavno
    from trade import equity
    tcon = apjavno._tcon()
    if tcon is None:
        return None
    try:
        st = apjavno._state(tcon)
        eq = apjavno._eq_public(equity.summary(tcon) or {})
        stats = apjavno._stats(tcon, st["live"])
    finally:
        tcon.close()
    return {"state": st, "eq": eq, "stats": stats}


def _ap_off():
    try:
        from ops import autopilot_off
        return autopilot_off.on()
    except Exception:  # noqa: BLE001
        return False


def autopilot_row(a=None, paused=None):
    """"Autopilot · ● uživo, pravi novac · 8 zatvorenih", the wallet value and the result. One row, not a second
    banner: the black "Autopilot je live" line on top stays as Jure asked (9.11.). Leads to the page everyone may
    open (/autopilot; the owner's controls are one tap further)."""
    from ui import redak as R
    if _ap_off():   # 27.11. (vlasnik: Autopilot uklonjen): no row, no equity read
        return None
    a = a if a is not None else autopilot_state()
    if not a:
        return None
    st, eq, stats = a.get("state") or {}, a.get("eq") or {}, a.get("stats") or {}
    n = stats.get("n") or 0
    if paused is None:
        from ui import pauza
        paused = pauza.on()
    if paused:   # 19.11.: automatic real-money buying is paused (trade.db pravi_novac_pauza); open positions keep exits
        reason = R.cat(R.dot("warn"), "pauziran: pravi novac ne kupuje")
    elif st.get("live"):
        reason = R.cat(R.dot("good"), "uživo, pravi novac")
    elif st.get("on"):
        reason = R.cat(R.dot("warn"), "probno, bez pravog novca")
    else:
        reason = R.cat(R.dot(""), "isključen")
    pnl = stats.get("pnl") if n else None
    done = f"{n} {plural(n, 'zatvoren', 'zatvorena', 'zatvorenih')}" if n else None
    title = "rezultat zatvorenih tradeova: vraćeno − uloženo − mrežne naknade"
    if eq.get("value_sol") is not None:   # wallet value first (the Autopilot page's big number), result under it
        return R.row("Autopilot", reason=reason, value=R.sol(eq["value_sol"]),
                     sub=R.sol(pnl, sign=True) if pnl is not None else done, sub_tone=R.tone(pnl), href="/autopilot",
                     title="vrijednost novčanika; " + title)
    return R.row("Autopilot", reason=reason, value=R.sol(pnl, sign=True) if pnl is not None else None,
                 value_tone=R.tone(pnl), sub=done, href="/autopilot", title=title)


def win_row():
    """"Najveći pogodak" of the last 7 days (Natjecanje players and the demo bot, ui/wins)."""
    from ui import redak as R, wins
    w = wins.collect(7, 1)
    if not w:
        return None
    w = w[0]
    bot = w["who"] == "bot"
    where = "demo trading" if bot else "Natjecanje"
    return R.row("Najveći pogodak", reason=f'{"Demo bot" if bot else w["who"]}, {w.get("symbol") or "token"} · {where}',
                 value=R.pct(w["ret"], frac=True), value_tone=R.tone(w["ret"]), sub=R.usd(w["pnl"], sign=True),
                 href="/paper" if bot else "/natjecanje")


def strategy_row(now=None, st=None):
    """"Strategije u demu": the leader by what a real $1,000 would hold, with the same verdict as /strategije
    (strat/robust: uči, kandidat, ne diraj pravi novac, zamrznuto). 9.11.: the old card showed a big green +9,6 % over
    "Presuda: zamrznuto"; the row says both in one line ("Vodi Insajderi, ali je zamrznuta")."""
    from ui import redak as R
    st = st if st is not None else strategies(now)
    if not st or not any(s["closed"] + s["open"] for s in st["rank"]):
        return R.row("Strategije u demu", reason="još nema nijednog tradea", href="/strategije")
    rank, _control = _ranked(st)
    best = rank[0]
    name = best.get("name") or best.get("key")
    lead = "Vodi" if best["real_ret"] > 0 else "Najmanje gubi"
    key = (best.get("status") or ("",))[0]
    if key == "zamrznuto":
        reason = R.cat(R.dot("warn"), f"{lead} {name}, ali je zamrznuta")
    elif (best.get("robust") or {}).get("concentrated"):
        reason = R.cat(R.dot("warn"), f"{lead} {name}, ali plus nosi jedan trade")
    elif key == "kandidat":
        reason = R.cat(R.dot("good"), f"{lead} {name}, kandidat za daljnje testiranje")
    elif key == "ne_diraj":
        reason = R.cat(R.dot("warn"), f"{lead} {name}, ali ne diraj pravi novac")
    else:
        reason = R.cat(R.dot(""), f"{lead} {name}, još uči")
    d = max(1, round(st.get("days") or 0))
    return R.row("Strategije u demu", reason=reason, value=R.pct(best["real_ret"], 1, frac=True),
                 value_tone=R.tone(best["real_ret"]), sub=f"{d} {plural(d, 'dan', 'dana', 'dana')}", href="/strategije",
                 title=f"s pravih {st['cfg']['bankroll_usd']:,.0f} $: isti zatvoreni tradeovi bez posuđivanja".replace(",", "."))


def wallets_row(now=None):
    """Buys and sells of every Helius-webhook wallet in 24 h (kol.db) and, apart, the buys of the wallets the Autopilot
    counts as calls (9.11. audit P70: two populations, two numbers)."""
    from ui import core, redak as R
    now = now or time.time()
    con = core._con()
    if con is None:
        return None
    try:
        b, s = con.execute("SELECT COALESCE(SUM(kind='buy'),0), COALESCE(SUM(kind='sell'),0) FROM calls "
                           "WHERE kind IN ('buy','sell') AND ts >= ?", (now - 86400,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if not b and not s:
        return None
    extra = _followed_buys(now)
    reason = ("zadnja 24 h, svi webhook novčanici" if extra is None else
              f"zadnja 24 h · praćeni i dokazani: {R.num(extra)} {plural(extra, 'kupnja', 'kupnje', 'kupnji')}")
    return R.row("Novčanici", reason=reason, value=f"{R.num(b)} {plural(b, 'kupnja', 'kupnje', 'kupnji')}",
                 sub=f"{R.num(s)} {plural(s, 'prodaja', 'prodaje', 'prodaja')}", href="/wallets",
                 title="kupnje i prodaje svih novčanika koje pratimo uživo; posebno su izbrojene kupnje praćenih i dokazanih")


def data_foot(now=None):
    """The last line "Podaci alata: N novih zapisa ovaj tjedan" and, behind it, the old "Koliko podataka alat ima"
    tiles as rows in a pop-up (same numbers: metrics() and db_totals())."""
    from ui import prijedlog, redak as R
    now = now or time.time()
    try:
        ms = metrics(now)
    except Exception as e:  # noqa: BLE001
        print(f"pregled: podaci: {type(e).__name__}: {e}", flush=True)
        return ""
    try:
        rows_, size, n_db = db_totals()
    except Exception:  # noqa: BLE001
        rows_, size, n_db = 0, 0, 0
    new_w = sum(m[3][1] for m in ms)
    prev_w = sum(m[3][2] for m in ms)
    items = []
    if rows_:
        items.append(R.row("Ukupno zapisa", reason=f"{R.num(size / 1e9, 2)} GB u {n_db} {plural(n_db, 'bazi', 'baze', 'baza')}",
                           value=f"~{R.num(rows_)}"))
    for _icon, label, href, (total, new, prev) in ms:
        items.append(R.row(label, reason=f"+{R.num(new)} ovaj tjedan · prošli +{R.num(prev)}", value=R.num(total),
                           href=href))
    lead = ""
    if prev_w:
        r = new_w / prev_w - 1
        lead = (f"Ovaj tjedan alat je skupio {R.num(new_w)} novih zapisa, {R.pct(abs(r), frac=True, sign=False)} "
                f"{'više' if r >= 0 else 'manje'} nego prošli tjedan ({R.num(prev_w)}).")
    elif new_w:
        lead = f"Ovaj tjedan alat je skupio {R.num(new_w)} novih zapisa."
    body = ((f"<p>{R.h(lead)}</p>" if lead else "") + R.rows(items, empty="Još nema podataka za prebrojati.")
            + (R.hint(f"Prebrojano u {time.strftime('%H:%M', R.zg(_brojano or now))}; broji se jednom na sat.") if items else ""))
    words = plural(new_w, "novi zapis", "nova zapisa", "novih zapisa")
    return (f'<a class=ms-footlink href="#pg-data" data-dlg="pg-data"><span>Podaci alata: {R.num(new_w)} {words} '
            'ovaj tjedan</span><span class=ms-chev aria-hidden=true></span></a>'
            + prijedlog.dialog("pg-data", "Koliko podataka alat ima", body))


# ms- compatible bits the shared MS_CSS does not have yet (10.11., pregled): the footer line of the maketa (.foot-link)
PG_CSS = ("<style>.pg-a{font-size:16px;line-height:1.45;margin:10px 0 0}"
          ".pg-open{display:flex;justify-content:space-between;align-items:center;gap:10px;margin:12px 0 0;padding:10px 14px;"
          "border-radius:12px;background:#fff7e6;color:var(--fg);font-size:15px;text-decoration:none}"
          ".pg-ap>summary{list-style:none}.pg-ap>summary::-webkit-details-marker{display:none}"
          ".pg-ap[open]>summary .ms-chev{transform:rotate(135deg)}.ms-footlink{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:28px 0 0;"
          "padding:14px 0;border-top:1px solid var(--line);font-size:15px;color:var(--mut);text-decoration:none;cursor:pointer}"
          ".ms-footlink:hover{color:var(--acc)}.pg .ms-panel .pos{color:var(--good-t,#15803d)}.pg .ms-panel .neg{color:var(--bad)}</style>")

# "osvježeno prije N min": the page is cached for minutes, so the age is counted in the browser from the box's time
# (it moves when the box reloads itself every minute) or the build time
AGE_JS = ("<script>(()=>{const a=document.getElementById('pdj-age');if(!a)return;function f(){const b=document."
          "getElementById('pdj'),ts=+((b&&b.dataset.ts)||a.dataset.ts||0);if(!ts)return;const s=Math.round(Date.now()/1000-ts);"
          "a.textContent=s<60?'osvježeno upravo sada':s<3600?'osvježeno prije '+Math.floor(s/60)+' min':'osvježeno prije '+"
          "Math.floor(s/3600)+' h'}f();setInterval(f,15000)})()</script>")


def _safe(label, fn):
    """fn() or None: one broken row never takes the page down (it is logged)."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        print(f"pregled: {label}: {type(e).__name__}: {e}", flush=True)
        return None


def page_old(qs=None):
    """The Pregled of 10.11.-19.11. (prijedlog box of the microcap hype scanner, strategies, the week's best trade).
    19.11.: replaced by page() (what the tool does now); kept for its callers and tests."""
    from ui import redak as R
    now = time.time()
    parts, box = None, ""
    try:   # 7.11. (Jure): "u ovom trenutku bih uložio…"; 10.11.: as one answer and rows, the full text in a pop-up
        from ui import prijedlog
        parts = prijedlog.pregled_parts(now)
        box = prijedlog.box("pregled", now, parts=parts)
    except Exception as e:  # noqa: BLE001
        print(f"pregled: prijedlog: {type(e).__name__}: {e}", flush=True)
        box = R.hero("Prijedlog se trenutno ne može složiti", why="Pokušaj ponovno za minutu.", label="Najbolji ulaz sada")
    t = data.stage("/pregled prijedlog", now)
    follow = [x for x in (_safe("influencer", kol_row), _safe("novčanik", lambda: wallet_row((parts or {}).get("wallets"))))
              if x]
    t = data.stage("/pregled vrijedi pratiti", t)
    week = [x for x in (_safe("autopilot", autopilot_row), _safe("pogodak", win_row),
                        _safe("strategije", lambda: strategy_row(now)), _safe("novčanici", lambda: wallets_row(now))) if x]
    t = data.stage("/pregled ovaj tjedan", t)
    foot = _safe("podaci", lambda: data_foot(now)) or ""
    data.stage("/pregled podaci", t)
    age = R.raw(f'<span id=pdj-age data-ts="{int(now)}">osvježeno upravo sada</span>')
    b = [PG_CSS, '<div class="ms-page pg">', R.top("Pregled", sub=R.cat(today(now), " · ", age)), box]
    if follow:
        b += [R.section("Vrijedi pratiti"), R.rows(follow)]
    if week:
        b += [R.section("Ovaj tjedan"), R.rows(week)]
    b += [foot, "</div>", AGE_JS]
    if "id=pdj " not in box:   # the box failed: the data pop-up still needs the pop-up's look and opener
        from ui import prijedlog
        b += [prijedlog.DLG_CSS, prijedlog.DLG_JS]
    # a calm page: no row of section chips on top (ui/secnav builds one from 3+ <h2>)
    return "Pregled", "".join(b).replace('<h2 class="ms-h2"', '<h2 class="ms-h2 nosec"')


# ---------- 19.11.: Pregled leads with what the tool does now -------------------------------------------------------
# (vlasnik 19.11.: "svi resursi u pronalaženje profitabilnih voleta"; "kompletna aplikacija treba refurbish s obzirom
# na promjenu fokusa"). Top to bottom: (a) three plain answers about the wallets that buy before a pump (insajderi.db,
# read-only), (b) the card "Novčanici koje vrijedi pratiti" (ui/novkartice, read-only), (c) the Autopilot (the pause
# notice while trade.db pravi_novac_pauza is on), (d) "Skočili nedavno" (ui/midcaplist), then, dated and lower, the old
# blocks that still have live data (influencers, refreshed every day since 27.11.; the webhook wallets' buys and sells; the
# data counts). Removed: the microcap suggestion box (hype scan off since 15.11.), the week's best trade and the
# microcap strategy comparison (strat/: no new entries), the scored wallet pick (wallets score off since 15.11.).

def _when(ts):
    import datetime
    try:
        from zoneinfo import ZoneInfo
        d = datetime.datetime.fromtimestamp(ts, ZoneInfo("Europe/Zagreb"))
    except Exception:  # noqa: BLE001
        d = datetime.datetime.fromtimestamp(ts)
    return f"{d.day}.{d.month}. u {d:%H:%M}"


def wallet_facts(path=None):
    """{"groups", "confirmed", "pumps", "ts", "copy": {"ev", "lo", "hi", "n"} or None} from insajderi.db (i2_pp,
    i2_events, i2_kv summary), or None without the database."""
    import json
    if path is None:
        try:
            from insajderi import store as istore
            path = istore.db_path()
        except Exception:  # noqa: BLE001
            return None
    con = _ro(path)
    if con is None:
        return None
    try:
        def one(sql, args=()):
            try:
                r = con.execute(sql, args).fetchone()
                return r[0] if r else None
            except sqlite3.Error:
                return None
        out = {"groups": one("SELECT COUNT(*) FROM i2_pp WHERE cls = 'prije_pumpe'") or 0,
               "confirmed": one("SELECT COUNT(*) FROM i2_pp WHERE cls = 'prije_pumpe' AND confirmed_ts IS NOT NULL") or 0,
               "pumps": one("SELECT COUNT(*) FROM i2_events WHERE tier IN ('pumpa15', 'pumpa2')") or 0,
               "ts": one("SELECT MAX(updated) FROM i2_pp"), "copy": None}
        try:
            summ = json.loads(one("SELECT value FROM i2_kv WHERE key = 'summary'") or "{}")
        except (TypeError, ValueError):
            summ = {}
        out["ts"] = out["ts"] or summ.get("ts")
        a = ((((summ.get("prije_pumpe") or {}).get("copy") or {}).get("60s") or {}).get("svi") or {})
        if a.get("n") and a.get("ev_pct") is not None:
            out["copy"] = {"ev": a["ev_pct"], "lo": a.get("lo_pct"), "hi": a.get("hi_pct"), "n": a["n"]}
        return out
    finally:
        con.close()


def wallet_answers(f):
    """The three plain sentences (no jargon) from wallet_facts()."""
    from ui import redak as R
    if not f or not (f["groups"] or f["pumps"]):
        return ["Još tražimo novčanike koji kupuju prije pumpe: prvi rezultati dolaze nakon noćnog prolaza."]
    g, c, n = f["groups"], f["confirmed"], f["pumps"]
    out = [f"Našli smo {R.num(g)} {plural(g, 'skupinu', 'skupine', 'skupina')} novčanika koje kupuju prije skoka cijene "
           f"i prodaju u skok (pregledano {R.num(n)} {plural(n, 'skok', 'skoka', 'skokova')} midcap tokena)."]
    out.append(f"Na novijim podacima potvrđeno ih je {R.num(c)}." if c else
               "Nijedna još nije potvrđena na novijim podacima.")
    cp = f.get("copy")
    if cp:
        rng = (f", raspon {R.pct(cp['lo'], 1)} do {R.pct(cp['hi'], 1)}" if cp.get("lo") is not None and cp.get("hi")
               is not None else "")
        ok = cp.get("lo") is not None and cp["lo"] > 0
        out.append(f"Da smo ih kopirali bez pravog novca: prosječno {R.pct(cp['ev'], 1)} po kupnji ({R.num(cp['n'])} "
                   f"{plural(cp['n'], 'kupnja', 'kupnje', 'kupnji')}{rng}); "
                   + ("cijeli raspon je iznad nule." if ok else "to još nije dovoljno za pravi novac."))
    else:
        out.append("Test kopiranja njihovih kupnji još nije izračunat.")
    return out


def autopilot_now(a=None):
    """The Autopilot block: the pause notice while it is on, and the Autopilot row with state-driven words."""
    from ui import pauza, redak as R
    paused = pauza.on()
    note = pauza.notice_html("hr", notr=False) if paused else ""
    row = _safe("autopilot", lambda: autopilot_row(a, paused=paused))
    return note + (R.rows([row]) if row else "")


def open_real(path=None):
    """(n, SOL in) of the Autopilot's OPEN real-money positions (trade.db positions mode 'live', open / pending), or
    None without trade.db. Money at risk is never folded away (19.11.)."""
    if path is None:
        try:
            from trade import settings
            path = settings.DB
        except Exception:  # noqa: BLE001
            return None
    con = _ro(path, timeout=1)   # 25.12.: read on every view of Pregled, never a long wait
    if con is None:
        return None
    try:
        r = con.execute("SELECT COUNT(*), COALESCE(SUM(sol_in), 0) FROM positions WHERE mode = 'live' "
                        "AND status IN ('open', 'pending')").fetchone()
        return (int(r[0]), float(r[1] or 0)) if r else None
    except sqlite3.Error:
        return None
    finally:
        con.close()


def open_real_line(o=None):
    """One compact line near the top while real money is in open positions (their exits keep running)."""
    from ui import redak as R
    o = o if o is not None else open_real()
    if not o or not o[0]:
        return ""
    n, sol = o
    return (f'<a class="pg-open" href="{"/pravi-trade" if _ap_off() else "/autopilot"}">Otvoreno pravim novcem: {R.num(n)} '
            f'{plural(n, "pozicija", "pozicije", "pozicija")}, uloženo {R.h(R.sol(sol))}; izlazi i dalje rade.'
            '<span class="ms-chev" aria-hidden="true"></span></a>')


def autopilot_folded(now=None):
    """The Autopilot at the bottom of Pregled as ONE collapsed block (19.11., vlasnik: "Autopilot stavi u drugi plan
    dok rekonstruiramo app")."""
    from ui import pauza, redak as R
    if _ap_off():   # 27.11.: the Autopilot is removed: no block at the bottom of Pregled
        return ""
    paused = _safe("pauza", pauza.on)
    title = "Autopilot (pauzirano)" if paused else "Autopilot"
    inner = autopilot_now() or R.hint("Stanje Autopilota se trenutno ne može učitati.")
    return (f'<details class="pg-ap" id="pg-autopilot"><summary class=ms-footlink><span>{R.h(title)}</span>'
            f'<span class=ms-chev aria-hidden=true></span></summary>{inner}'
            '<p class=ms-hint><a class=ms-acc href="/autopilot">Otvori Autopilot</a></p></details>')


def makro_line(now=None):
    """Makro influenceri in one sentence (ui/kol.makro_sentence), a link to the tab."""
    from ui import kol, redak as R
    return R.cat(R.raw(f'<p class="pg-a">{R.h(kol.makro_sentence(now=now))}</p>'),
                 R.raw('<p class=ms-hint><a class=ms-acc href="/kol#makro">Makro influenceri</a></p>'))


def jumped_html(now=None, d=None, n=5):
    """"Skočili nedavno": the pumps of the tracked midcaps (ui/midcaplist: each token once), rows of the Tokeni page."""
    from ui import midcaplist, tokens, redak as R
    d = d if d is not None else midcaplist.load(now)
    pl = (d.get("pumps") or [])[:n]
    if not pl:
        return R.hint("Nijedan token koji je prošao provjeru nije skočio u zadnjih 30 dana." if d.get("pumps_skriveno") else
                      "Nijedan praćeni midcap nije skočio u zadnjih 30 dana." if d.get("tokens") else
                      "Popis midcap tokena još se puni.")
    return (f'{tokens.MC_CSS}<div class="mc-list">' + "".join(tokens.mid_row(p, pump=p) for p in pl) + "</div>"
            + R.raw('<p class=ms-hint><a class=ms-acc href="/tokens?t=skok">Svi skokovi</a></p>'))


def _cadence(days):
    """How often the influencers refresh, in words: "svaki dan", "jednom u 3 dana", "svakih 6 h"."""
    try:
        d = float(days)
    except (TypeError, ValueError):
        return None
    if d <= 0:
        return None
    if d < 1:
        h = max(1, int(round(d * 24)))
        return f"svakih {h} h"
    n = int(round(d))
    return "svaki dan" if n == 1 else f"jednom u {n} {plural(n, 'dan', 'dana', 'dana')}"


def kol_later_row(stats=None):
    """The influencer row lower on the page, with its refresh cadence (ops/drustveni). 9.12. (POCETNA, handover from
    IZBORNIK): the cadence comes from the setting itself (drustveni.every_d), never a fixed "jednom u 5 dana"; since
    27.11. the window is gone (drustveni.abolished) and the influencers refresh every day."""
    from ui import redak as R
    r = kol_row(stats)
    try:
        from ops import drustveni
        last, _nxt = drustveni.notice_dates()
    except Exception:  # noqa: BLE001
        last = None
    try:   # 27.11. (vlasnik): the 5-day window is gone, influencers refresh every day again
        daily = drustveni.abolished()
    except Exception:  # noqa: BLE001
        daily = True
    every = None
    if not daily:
        try:
            every = _cadence(drustveni.every_d())
        except Exception:  # noqa: BLE001
            every = None
    if daily or every is None or every == "svaki dan":
        note = "osvježava se svaki dan"
    else:
        note = f"osvježeno {_when(last)}, {every}" if last else f"osvježava se {every}"
    from ui import xsvjeze
    old = xsvjeze.hint("influenceri")   # 25.12.: no "every day" while new posts do not arrive
    return R.cat(R.rows([r]), R.raw(old) if old else R.hint(f"Influenceri: {note}."))


# ---------- 9.12. (POCETNA): two of the home page's blocks: "U rasponu sada" (the Tokeni list's sentence and its first
# rows) and "Tržište danas" (the macro page's state), left out without fresh data. 25.12.: first in the folded part.

TRIO_RASPON_N = 5
TRIO_CSS = ("<style>.pg-trio{margin:0}.pg-trio .ms-h2{margin-top:22px}"
            ".pg-tz-en{display:none}html[lang=en] .pg-tz-en{display:block}html[lang=en] .pg-tz-hr{display:none}"
            ".pg-tz .pg-a b{font-weight:650}.pg-tz-dot{display:inline-block;width:10px;height:10px;border-radius:50%;"
            "margin-right:8px;vertical-align:0}.pg-tz ul{margin:6px 0 0;padding-left:20px;color:var(--mut);font-size:15px;"
            "line-height:1.45}.pg-tz-l a{display:inline-block;margin-right:20px}</style>")


def raspon_blok(now=None, rows=None, svjez=None, n=TRIO_RASPON_N):
    """"U rasponu sada": the sentence of the Tokeni list (tokens.raspon_head) and its first n rows, the link to the
    whole list (/tokens?t=raspon). "" when the range data are not fresh: a job that did not run never says
    "0 tokena". rows / svjez: test seams (tokenstranice/podaci.u_rasponu, raspon_svjez)."""
    from tokenstranice import podaci
    from ui import redak as R, tokens
    if svjez is None:
        svjez = podaci.raspon_svjez(now)
    if not svjez:
        return ""
    if rows is None:
        rows = podaci.u_rasponu(now)
    head = R.section("U rasponu sada", "Tokeni", "/tokens?t=raspon", sid="pg-raspon")
    if not rows:
        return (f'<section class=pg-trio>{head}'
                f'<p class="pg-a">{R.h("Trenutno nijedan praćeni token nije u rasponu.")}</p></section>')
    return (f'<section class=pg-trio>{head}{tokens.MC_CSS}{tokens.RS_CSS}{tokens.raspon_zakljucak(now)}'
            f'<p class="pg-a">{R.h(tokens.raspon_head(len(rows)))}</p>'
            f'<div class="mc-list">{"".join(tokens.raspon_row(r) for r in rows[:n])}</div></section>')


def trziste_blok(now=None, m=None):
    """"Tržište danas": the state of the macro page (ui/naslovnica.prvi_trziste: its name, first sentence and up to two
    reasons) in both languages, the page language shows one (no translation call), with a link to
    the view Makro inside the app (25.12.; it led to the public page).
    "" without it (fewer than 3 fresh market cards). m: test seam."""
    from ui import naslovnica as N, redak as R, vijestistr
    if m is None:
        m = N.prvi_trziste(now)
    if not m:
        return ""
    parts = []
    for lang, link in (("hr", "Makro situacija"), ("en", "Macro situation")):
        x = m.get(lang) or {}
        if not x.get("label"):
            return ""
        dot = (f'<i class=pg-tz-dot style="background:{R.h(x["color"])}"></i>' if x.get("color") else "")
        why = "".join(f"<li>{R.h(r[:1].upper() + r[1:])}</li>" for r in (x.get("reasons") or [])[:2] if r)
        line, more = vijestistr.pregled_html(lang, now)   # 25.12.: the next big date and the link to "Kripto tržište"
        parts.append(f'<div class="pg-tz pg-tz-{lang}" lang={lang} translate=no>'
                     f'<p class="pg-a">{dot}<b>{R.h(x["label"])}.</b> {R.h(x.get("text") or "")}</p>'
                     + (f"<ul>{why}</ul>" if why else "")
                     + line + f'<p class="ms-hint pg-tz-l">{more}<a class=ms-acc href="/trziste?v=makro">{R.h(link)}</a></p></div>')
    return f'<section class=pg-trio>{R.section("Tržište danas", sid="pg-trziste")}{"".join(parts)}</section>'


SVE_CSS = ("<style>.pg-sve{margin:26px 0 0;border:0;padding:0}.pg-sve>summary{display:flex;align-items:center;"
           "justify-content:space-between;gap:12px;min-height:52px;padding:0 16px;border:1px solid var(--line);border-radius:14px;"
           "list-style:none;cursor:pointer;font-size:17px;font-weight:600;color:var(--fg)}.pg-sve>summary::-webkit-details-marker"
           "{display:none}.pg-sve>summary:hover{border-color:var(--acc)}.pg-sve>summary .ms-chev{transform:rotate(135deg)}"
           ".pg-sve[open]>summary .ms-chev{transform:rotate(-45deg)}</style>")


def btc_blok(now=None):
    """23.12. (vlasnik: "ovakav mini report želim vidjeti kada se prijavim u app"): the first card, for every role; in it,
    right under "spot or leverage?", the conclusion from all the data (ui/zakljucak.py, "želim da AI iz svih podataka koje
    imamo na početnom ekranu donese nekakav zaključak"), so a phone shows both without scrolling. Only in the app."""
    from ui import btcminuta, zakljucak
    return btcminuta.app_html(now=now, after=_safe("zaključak", lambda: zakljucak.parts(now=now)))


def page(qs=None, now=None):
    """/pregled. 1.12. (vlasnik: "Kad uđeš u MemeSonar prvo je popis novčanika i piše zadnja aktivnost prije 7 dana.
    Kako je to relevantno na prvom ekranu? Pokaži nešto svježe, zanimljivo, korisno."): the first screen is what
    happened in the last hours (ui/pregledsvjeze: fresh buys of the watched wallets, fresh influencer calls, tokens
    moving now, the accuracy line), each block with its age and left out when it has nothing fresh; an open real-money
    position stays visible on top. Below: the wallets that buy before a pump (only the ones active in the last 7 days,
    the rest folded), "Skočili nedavno", Makro, the rest dated and lower, the Autopilot folded at the end.
    8.12. (vlasnik: "preteško naći da se drugačije zove kada se uđe u aplikaciju"; USKLADI-IZBORNIK): right under the
    open real-money line, one row of four links with the home page's names (Influenceri, Novčanici, Provjera ruga,
    Launchpadi), each one tap; the fresh blocks follow at once.
    9.12. (POCETNA, vlasnik: "Moze oboje napravi odmah"): under the four links the home page's three blocks (trio():
    in a range now, the fresh influencer calls, the market today), then the remaining fresh blocks and the rest.
    23.12.: the first card is "Bitcoin u minuti" (btc_blok) with the conclusion from all the data in it; only the one-line notice of open real money stays above.
    25.12. (pregled dizajna, vlasnik odobrio): the page was nine phone screens. Open stay Bitcoin, "Upravo sada", "Tokeni
    koji se sada miču" and the fresh calls (3 rows each and a link to all) with the four links; everything else is on the
    page as before, behind one closed "Prikaži sve"."""
    from ui import html as H, midcaplist, novkartice, pregledsvjeze, redak as R, zakljucci
    now = now or time.time()
    t = now
    # 25.12.: between marks, because run_ui.with_open_real puts the current line there on every view of a stored page
    risk = f'<!--pg-open-->{_safe("otvoreno", open_real_line) or ""}<!--/pg-open-->'
    btc = _safe("bitcoin u minuti", lambda: btc_blok(now)) or ""
    four = _safe("četiri", H.cetiri_links) or ""
    d = _safe("midcap", lambda: midcaplist.load(now)) or {}
    fresh, fresh_more, activity = _safe("svježe", lambda: pregledsvjeze.first_screen(now, d=d)) or ("", "", {})
    dva = (_safe("raspon", lambda: raspon_blok(now)) or "") + (_safe("tržište", lambda: trziste_blok(now)) or "")
    t = data.stage("/pregled svježe", t)
    f = _safe("novčanici", wallet_facts)
    ans = wallet_answers(f)
    card = _safe("kartica", lambda: novkartice.card_html(active_s=novkartice.INACTIVE_S, activity=activity,
                                                         now=now)) or ""
    t = data.stage("/pregled kartica", t)
    jumped = _safe("skočili", lambda: jumped_html(now, d=d if d else None)) or ""
    makro = _safe("makro", lambda: makro_line(now)) or ""
    t = data.stage("/pregled skočili", t)
    wr = _safe("novčanici 24 h", lambda: wallets_row(now))
    later = [x for x in (_safe("influencer", kol_later_row), R.rows([wr]) if wr else None) if x]
    foot = _safe("podaci", lambda: data_foot(now)) or ""
    ap = _safe("autopilot", lambda: autopilot_folded(now)) or ""
    data.stage("/pregled ostalo", t)
    age = R.raw(f'<span id=pdj-age data-ts="{int(now)}">osvježeno upravo sada</span>')
    when = (f"Zadnji izračun novčanika: {_when(f['ts'])}." if f and f.get("ts") else "")
    b = [PG_CSS, '<div class="ms-page pg">', R.top("Pregled", sub=R.cat(today(now), " · ", age)), risk, btc, four, fresh,
         f'{SVE_CSS}<details class=pg-sve id=pg-sve><summary><span>Prikaži sve</span><span class=ms-chev aria-hidden=true></span></summary>',
         TRIO_CSS if dva else "", dva, fresh_more,
         R.section("Novčanici koji kupuju prije pumpe", "Novčanici", "/wallets"),
         card, zakljucci.blok(None, "".join(f'<p class="pg-a">{R.h(x)}</p>' for x in ans) + (R.hint(when) if when else "")),
         R.section("Skočili nedavno", "Tokeni", "/tokens?t=skok"), jumped,
         R.section("Makro influenceri", "Influenceri", "/kol"), makro]
    if later:
        b += [R.section("Ostalo, osvježava se rjeđe")] + later
    b += [foot, ap, f"</details><p class=pg-disc>{R.h(pregledsvjeze.DISCLAIMER)}</p></div>", AGE_JS]
    from ui import prijedlog
    b += [prijedlog.DLG_CSS, prijedlog.DLG_JS]
    # a calm page: no row of section chips on top (ui/secnav builds one from 3+ <h2>)
    return "Pregled", "".join(b).replace('<h2 class="ms-h2"', '<h2 class="ms-h2 nosec"')
