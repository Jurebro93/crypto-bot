"""One function per page. Each returns (title, body_html)."""
import datetime as dt
import os
import re
import time
from urllib.parse import quote

from ui import data, explain, jobs, labels
from eventpick import load as pickload, score as pickscore
from ui.labels import FEATURE_DESC
from ui.html import (tdesc, info, ago, badge, bar, breakdown, esc, ext_icons, ext_token, ext_wallet, filt, mins, num, otvori, price, scorecell,
                     short, signed, table, tierb, tlink, ts, usd, verdict, wlink)

ROLE = {
    "early_buyer": ("rani kupac", "kupio među prvima token koji je kasnije narastao (pobjednik)"),
    "smart": ("smart money", "označen kao uspješan trader"),
    "top_trader": ("top trader", "među najboljim traderima tokena"),
    "holder": ("holder", "među top holderima tokena u rug provjeri"),
    "manual": ("ručno", "dodan ručno"),
    "dev": ("dev", "kreator tokena: nikad se ne kopira"),
    "bundler": ("bundler", "kupio u istom bloku kao kreacija (bundle)"),
    "sniper": ("snajper", "kupio u prvih par sekundi: bot, ne kopira se"),
    "funder": ("financijer", "poslao SOL devu ili ranim kupcima"),
    "dust": ("sitni kupac", "kupio premalo da bi se računao"),
}
SOURCE = {"harvest": "rani kupci pobjedničkih tokena", "hype_learn": "smart walleti iz hype skenera",
          "rug": "rug filter", "manual": "ručno"}

FEATURE = FEATURE_DESC  # kept for older imports


# ---------------- wallets ----------------
# 10.11. (Jure: "Ostalo mi se sviđa", prijedlog 4.6 i 4.7, makete audit/2026-11-10/makete/novcanici.html i novcanik.html):
# Novčanici i jedan novčanik u mirnom jeziku ui/redak.py. Popis: hero "Koga kopirati", segment, polje za traženje,
# reci "adresa + jedan razlog + zarada" (stupci samo na računalu). Novčanik: presuda s "dokazan dvaput" (brojke prije i
# poslije reza iz wallets/dokazani), četiri broja, graf s crtom reza, traka pozicija, pet zadnjih tradeova, a raspisi,
# sve brojke, povijest i registar su jedan dodir dalje (?v=...). Podaci, ocjene i pravila se ne mijenjaju.
from ui import redak as rd  # noqa: E402
from ui import novgraf, pagecache, walletchart  # noqa: E402

W_CSS = """<style>
.ms-wl{margin:0}
.ms-wr,.ms-wth{display:grid;grid-template-columns:minmax(0,1fr) auto 12px;column-gap:12px;align-items:center}
.ms-wr{grid-template-areas:"tk v chev" "why w chev";padding:11px 0;border-bottom:1px solid var(--line);min-height:64px;color:var(--fg);text-decoration:none}
a.ms-wr:hover .tk{color:var(--acc)}
.ms-wr .tk{grid-area:tk;font-size:17px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-wr .why{grid-area:why;font-size:15px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ms-wr .v{grid-area:v;text-align:right;font-size:17px;font-weight:600;white-space:nowrap}
.ms-wr .w{grid-area:w;text-align:right;font-size:15px;color:var(--mut);white-space:nowrap}
.ms-wr .ms-chev{grid-area:chev}.ms-wr .x{display:none}
.ms-wl>.ms-wr:last-child{border-bottom:0}
.ms-wr .pos{color:var(--good-t,#15803d)}.ms-wr .neg{color:var(--bad)}.ms-wr .warn{color:var(--warn-t,#b45309)}
.ms-wth{display:flex;justify-content:space-between;align-items:baseline;font-size:15px;color:var(--mut);padding:18px 0 8px;border-bottom:1px solid var(--line)}
.ms-wth .d{display:none}
.ms-so{position:relative}.ms-so summary{list-style:none;cursor:pointer;color:var(--acc);font-weight:500;white-space:nowrap}
.ms-so summary::-webkit-details-marker{display:none}
.ms-so summary::after{content:"";display:inline-block;width:6px;height:6px;border-right:1.5px solid var(--acc);border-bottom:1.5px solid var(--acc);transform:rotate(45deg);margin:0 0 3px 7px}
.ms-so .mn{position:absolute;left:0;top:calc(100% + 6px);z-index:5;background:#fff;border:1px solid var(--line);border-radius:12px;box-shadow:0 8px 24px rgba(11,18,32,.12);padding:6px;min-width:220px}
.ms-so .mn a{display:block;padding:8px 10px;border-radius:8px;font-size:15px;color:var(--fg);text-decoration:none;white-space:nowrap}
.ms-so .mn a:hover{background:var(--soft)}.ms-so .mn a.on{color:var(--acc);font-weight:600}
.ms-fld{display:flex;align-items:center;gap:8px;background:var(--soft);border-radius:11px;padding:9px 12px;color:var(--mut);font-size:17px;margin:14px 0 0}
.ms-fld svg{width:17px;height:17px;fill:none;stroke:var(--mut);stroke-width:2;stroke-linecap:round;flex:none}
.ms-fld input{flex:1;min-width:0;border:0;background:transparent;font:inherit;color:var(--fg);padding:0;outline:0;-webkit-appearance:none;appearance:none}
.ms-fld input::placeholder{color:var(--mut)}
.ms-foot{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px 12px;padding:14px 0;border-top:1px solid var(--line);margin:18px 0 0;font-size:15px;color:var(--mut)}
.ms-foot form{margin:0}.ms-foot button{border:0;background:none;padding:0;font:inherit;font-weight:500;color:var(--acc);cursor:pointer}
.ms-foot button[disabled]{color:var(--mut);cursor:default}
.ms-foot details{flex-basis:100%}.ms-foot details pre{font-size:12px;white-space:pre-wrap;color:var(--mut)}
.ms-empty{text-align:center;padding:28px 6px 16px}.ms-empty b{display:block;font-size:17px;font-weight:600;color:var(--fg)}
.ms-empty p{font-size:15px;color:var(--mut);margin:6px 0 12px;line-height:1.4}.ms-empty a{font-size:15px;color:var(--acc);font-weight:500;text-decoration:none}
.ms-hint a{color:var(--acc);text-decoration:none}
.ms-panel .ms-go b{color:var(--fg);font-weight:600}
.ms-back{display:inline-flex;align-items:center;gap:7px;color:var(--acc);font-size:17px;padding:8px 0 0;text-decoration:none}
.ms-back::before{content:"";width:9px;height:9px;border-left:2px solid var(--acc);border-bottom:2px solid var(--acc);transform:rotate(45deg);margin-left:3px}
.ms-dh{padding:12px 0 0}.ms-dh .ms-s{font-size:15px;color:var(--mut);margin-top:4px;overflow-wrap:anywhere}
.ms-dh .ms-s a{color:var(--acc);text-decoration:none}
.ms-cp{display:inline-block;vertical-align:middle;width:11px;height:13px;border:1.6px solid var(--mut);border-radius:3px;margin:0 6px 3px 6px;box-shadow:2px -2px 0 -.5px #fff,3px -3px 0 0 var(--mut);cursor:pointer}
.ms-key{margin-top:6px}.ms-key .ms-v{font-size:22px;font-weight:700;letter-spacing:-.02em}
.ms-verdict .ms-name+p{margin-top:8px}
.ms-ap{border-top:1px solid var(--line);margin:8px 0 0}
.ms-ap .ms-row{min-height:60px}
.ms-wrap .ms-s{white-space:normal}.ms-dh+.ms-list,.ms-dh+.ms-colhead,.ms-dh+.ms-sub{margin-top:14px}
@media(min-width:900px){
 .ms-wr,.ms-wth.grid{display:grid;grid-template-columns:minmax(0,1fr) 64px 104px 92px 56px 72px 76px 92px 14px;column-gap:14px}
 .ms-wr{grid-template-areas:"tk cs v w hd dk ap last chev" "why cs v w hd dk ap last chev"}
 .ms-wr .x{display:block;text-align:right;font-size:15px;grid-row:1/3}
 .ms-wr .v,.ms-wr .w{grid-row:1/3}.ms-wr .w{font-size:17px;color:var(--fg)}
 .ms-wr .cs{grid-area:cs;font-size:17px;font-weight:600}.ms-wr .hd{grid-area:hd}.ms-wr .dk{grid-area:dk}.ms-wr .ap{grid-area:ap}
 .ms-wr .last{grid-area:last;color:var(--mut)}
 .ms-wth.grid{font-size:13px}.ms-wth.grid>span{text-align:right}.ms-wth.grid>:first-child{text-align:left}
 .ms-wth .p{display:none}.ms-wth .d{display:inline}
 .ms-g2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:44px;align-items:start}
 .ms-g2>div>.ms-h2:first-child{margin-top:28px}
}
</style>"""

# one tap to copy the full address (the old 📋 next to tokens is an emoji; rule 5: a line icon instead)
_W_JS = ("<script>document.querySelectorAll('input[data-wf]').forEach(function(i){i.oninput=function(){"
         "var q=i.value.trim().toLowerCase();document.querySelectorAll('.ms-wr,tr.rt-r').forEach(function(r){"
         "var on=!q||((r.dataset.k||r.dataset.name||'')+' '+r.textContent).toLowerCase().indexOf(q)>=0;"
         "r.style.display=on?'':'none';var d=r.nextElementSibling;"
         "if(r.tagName==='TR'&&d&&d.classList.contains('rt-d'))d.style.display=on?'':'none'})}});"
         "document.querySelectorAll('.ms-cp').forEach(function(b){b.onclick=function(){var m=b.dataset.m;"
         "(navigator.clipboard?navigator.clipboard.writeText(m):Promise.reject()).then(function(){"
         "b.title='Kopirano'},function(){prompt('Kopiraj adresu:',m)})}})</script>")

# 8.12. (prijedlog 8): the list part says what the marks measure, never "za kopiranje" / "dokazani" (the copy test is
# negative in the median): "u plusu i na novijima" = wallets/dokazani (in profit before and after the cut), the list
# of the copy ranking's wallets with enough closed trades = "Rani na tokenima koji su kasnije rasli"
SORTS = [("dokaz", "Poredano: prvo u plusu i na novijima", "Prvo u plusu i na novijima"),
         ("copy", "Poredano po ocjeni", "Po ocjeni"),
         ("zarada", "Poredano po zaradi", "Po zaradi"), ("plus", "Poredano po udjelu u plusu", "Po udjelu u plusu"),
         ("zadnji", "Poredano po zadnjem tradeu", "Po zadnjem tradeu")]


def _pl(n, one, few, many):
    """Hrvatski oblik uz broj: 1, 21, 31 -> one; 2-4, 22-24 -> few; ostalo (i 11-14) -> many."""
    try:
        n = abs(int(n or 0))
    except (TypeError, ValueError):
        n = 0
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _hold(m, full=False):
    """Držanje: "5 min", "4 h", "2 d"; full=True: "4 h 24 min". None -> "–"."""
    if m is None:
        return rd.DASH
    m = float(m)
    if m < 59.5:
        return f"{m:.0f} min"
    if m < 48 * 60:
        if full:
            hh, mm = divmod(int(round(m)), 60)
            return f"{hh} h" + (f" {mm} min" if mm else "")
        return f"{round(m / 60)} h"
    return f"{round(m / 1440)} d"


def _wwhen(t, now=None):
    """"danas 07:10", "jučer 23:55" ili "9.11. 18:58" (Jurino vrijeme)."""
    if not t:
        return rd.DASH
    now = now or time.time()
    d0, d1 = walletchart.day(t), walletchart.day(now)
    if d0 == d1:
        return "danas " + walletchart.clock(t)
    if d0 == walletchart.day(now - 86400):
        return "jučer " + walletchart.clock(t)
    return walletchart.day(t, with_time=True)


def _syms_for(mints):
    """mint -> simbol za nekoliko tokena (zadnji tradeovi novčanika). 10.11.: čitanja po ključu u hype.db, rug.db i
    paper.db umjesto data.symbols(), koji za svaku stranicu novčanika čita 20.000 signala i cijele tablice."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    out = {}
    for i in range(0, len(ms), 400):
        part = tuple(ms[i:i + 400])
        q = ",".join("?" * len(part))
        for group, sql in (("hype", f"SELECT token AS t, symbol FROM hype_signals WHERE token IN ({q}) GROUP BY token"),
                           ("rug", f"SELECT mint AS t, symbol FROM rug_reports WHERE mint IN ({q}) GROUP BY mint"),
                           ("paper", f"SELECT token AS t, symbol FROM candidates WHERE token IN ({q})")):
            try:
                for r in data.multi(group, sql, part):
                    if r.get("symbol"):
                        out.setdefault(r["t"], str(r["symbol"]).strip().lstrip("$"))
            except Exception:  # noqa: BLE001 - a name is a nicety; the short address stays
                pass
    return out


def _tok(mint, syms):
    return syms.get(mint) or short(mint)


def _bad(w):
    """Loše oznake novčanika (bot, sniper...) i zastavica bota iz ocjene: zbog njih se ne kopira."""
    bad = sorted(set(w.get("labels") or ()) & explain.BAD_LABELS)
    if (w.get("stats") or {}).get("bot") and "bot" not in bad:
        bad.insert(0, "bot")
    return bad


def _last_buy(addr, now=None):
    """Zadnja kupnja novčanika: {mint, ts, sol, sold} ili None. Prvo živi feed (hype.db chain_trades, zadnjih 48 h po
    indeksu ts), pa spremljeni tradeovi (wallet_trades, indeks (wallet, ts)). sold: kad je isti token prodao poslije."""
    now = now or time.time()
    try:
        rows = data.q(data.HYPE_DB, "SELECT mint, ts, sol FROM chain_trades WHERE ts >= ? AND wallet=? AND side='buy' "
                      "ORDER BY ts DESC LIMIT 1", (int(now - 48 * 3600), addr))
        if rows:
            b = rows[0]
            s = data.q(data.HYPE_DB, "SELECT MAX(ts) AS ts FROM chain_trades WHERE ts >= ? AND wallet=? AND mint=? "
                       "AND side='sell'", (b["ts"], addr, b["mint"]))
            return {"mint": b["mint"], "ts": b["ts"], "sol": abs(b["sol"] or 0) or None, "sold": (s[0]["ts"] if s else None)}
        rows = data.multi("wallets", "SELECT mint, ts, sol FROM wallet_trades WHERE wallet=? AND kind='buy' "
                          "ORDER BY ts DESC LIMIT 1", (addr,))
        if rows:
            b = rows[0]
            s = data.multi("wallets", "SELECT MAX(ts) AS ts FROM wallet_trades WHERE wallet=? AND ts >= ? AND mint=? "
                           "AND kind='sell'", (addr, b["ts"], b["mint"]))
            return {"mint": b["mint"], "ts": b["ts"], "sol": abs(b["sol"] or 0) or None, "sold": (s[0]["ts"] if s else None)}
    except Exception:  # noqa: BLE001
        pass
    return None


def autopilot_marks(now=None):
    """9.11. (audit P44): what the bot copies by, next to the page's Ocjena (11.11.: wallets/rang.py): the proven-twice list
    (wallets/dokazani.latest: wallet -> row with as_of, bags), the wallets the real-money account follows
    (ui/pravitrade.followed_wallets) and the Autopilot's 14-day wallet stats (ui/autopilot.wallet_recs). Read-only;
    every source may be missing (empty until the first run after a deploy), the page then shows "ne" / dashes."""
    proven, followed, recs, as_of = {}, set(), {}, None
    try:
        from wallets import dokazani
        for r in dokazani.latest():
            proven[r["wallet"]] = r
            as_of = max(as_of or 0, r.get("as_of") or 0) or as_of
    except Exception:  # noqa: BLE001
        pass
    try:
        from ui import pravitrade
        followed = set(pravitrade.followed_wallets())
    except Exception:  # noqa: BLE001
        pass
    try:
        from ui import autopilot
        recs = {r["wallet"]: r["s"] for r in (autopilot.wallet_recs(now) or {}).get(14) or []}
    except Exception:  # noqa: BLE001
        pass
    return {"proven": proven, "followed": followed, "recs": recs, "as_of": as_of}


def _mark_cells(w, marks):
    """Three cells: U plusu i na novijima (wallets/dokazani) · Prati Autopilot · Autopilot 14 d (ROI, win, closed of its chain buys)."""
    pr = marks["proven"].get(w)
    bags = f' <span class=mut title="otvorenih gubitnika koje nije zatvorio">{pr["bags"]} bagova</span>' if pr and pr.get("bags") else ""
    yes_p = (badge("DA", "good") + bags, 1, "n") if pr else (badge("ne"), 0, "n")
    yes_f = (badge("DA", "good"), 1, "n") if w in marks["followed"] else (badge("ne"), 0, "n")
    r = marks["recs"].get(w)
    rec = ((f'{signed(r["roi"], "{:+.0%}")[0]} · win {r["win"]:.0%} · {r["closed"]} zatv.', r["roi"], "n") if r
           else ("–", -1e18, "n mut"))
    return [yes_p, yes_f, rec]


# 8.12. (audit, proposal 4): the Autopilot is shut down (27.11.), so the marks say what is true today: we track the
# wallet's buys, and these are our own copies of them
MARK_HEAD = [("U plusu i na novijima", "n"), ("Pratimo ga", "n"), ("Naše kopije 14 d", "n")]


KOPIJA_NE = "zarađuje, ali kopiranje ne bi zaradilo"
KOPIJA_NAPOMENA = "Nije kopirljiv ni kad naše mjerenje kaže da kopija ne bi zaradila. "


def _ne_kopiraju():
    """The wallets the copy measurement says no to (wallets/kopirljivost.py); an empty set when it cannot be read."""
    try:
        from wallets import kopirljivost
        return kopirljivost.ne_kopiraju()
    except Exception:  # noqa: BLE001 - the pages then say what they said without the measurement
        return set()


def _drzi(w, rk=None):
    """25.12.: the ONE holding time of a wallet, on its page, in the hero and in the tables: the median of all its
    closed positions. The copy ranking's median of 30 days (another number for the same words) only without it."""
    m = (w.get("stats") or {}).get("median_hold_min")
    return m if m is not None else (rk or {}).get("hold_min")


def _wallet_hero(ws, marks, now=None, ne=()):
    """Hero "Na vrhu liste" (8.12.; prije "Koga kopirati"): prvi s popisa preporuke (ui/preporuka.rank_wallets:
    pouzdanost, ocjena, isti red kao prijedlog na Pregledu) koji je i u plusu i na novijima (wallets/dokazani); bez
    takvih prvi s preporuke. None bez ikoga. ne: novčanici kojima mjerenje kopije kaže ne (isto kao na stranici)."""
    from ui import preporuka
    from wallets import dokazani
    try:
        ranked = preporuka.rank_wallets(ws, preporuka.copies_from_strat())
    except Exception:  # noqa: BLE001
        return None
    if not ranked:
        return None
    w, r = next(((w, r) for w, r in ranked if w["wallet"] in marks["proven"]), ranked[0])
    s, addr = w.get("stats") or {}, w["wallet"]
    proven = addr in marks["proven"]
    cop = dokazani.copyable(s, w.get("labels") or []) and bool((w.get("rang") or {}).get("copyable"))
    if proven and addr in ne:
        facts = rd.cat(rd.dot("warn"), KOPIJA_NE, " · ocjena" + rd.NBSP, rd.num(w.get("ocjena"), 1))
    else:
        facts = rd.cat(*((rd.dot("good"), "u plusu i na novijim tradeovima", " · ") if proven else ()),
                       "kopirljiv" if cop and addr not in ne else "nije kopirljiv", " · ocjena" + rd.NBSP,
                       rd.num(w.get("ocjena"), 1))
    n = s.get("closed") or 0
    lead = {"visoka": "Najviše dokaza", "srednja": "Dovoljno dokaza"}.get(r.get("tier"), "Malo dokaza")
    rk = w.get("rang") or {}
    if rk:   # 11.11.: the copy ranking's numbers (30 days, closed positions), the same as the table below
        n = rk.get("n") or 0
        why = (f"{lead}: {rd.num(n)} {_pl(n, 'zatvorena', 'zatvorene', 'zatvorenih')} u 30 dana, ROI "
               f"{rd.pct(rk.get('roi'), sign=True, frac=True)}, medijan po tradeu {rd.pct(rk.get('median'), sign=True, frac=True)}, "
               f"win (donja granica) {rd.pct(rk.get('win_lo'), sign=False, frac=True)}"
               + (", prije i poslije reza u plusu" if proven else "") + f". Drži oko {_hold(_drzi(w, rk))}.")
    else:
        why = (f"{lead}: {rd.sol(s.get('closed_pnl_sol'), 1, sign=True)} na {rd.num(n)} "
               f"{_pl(n, 'zatvorenoj', 'zatvorene', 'zatvorenih')}, {rd.pct(s.get('win_rate'), sign=False, frac=True)} u plusu"
               + (", prije i poslije reza" if proven else "") + f". Drži oko {_hold(s.get('median_hold_min'))}.")
    c = r.get("copy")
    if c and c[0]:   # what the demo's copies of him earned (strat.db, the old "Top novčanici" account, frozen 9.11.)
        # 16.11. (owner: "kako ovdje postoji profitabilni wallet, a mi nemamo profitabilnu strategiju"): 2 copies at
        # +35 % read like a proof; under 10 it is said to be too few. The real answer is wallets/kopija.py (/strategije).
        why += (f" Naše demo kopije: {rd.num(c[0])}, {rd.pct(c[1], sign=True, frac=True)} po tradeu"
                + (" (premalo za zaključak)" if c[0] < 10 else "") + ".")
    foot = None
    lb = _last_buy(addr, now)
    if lb:
        sym = _tok(lb["mint"], _imena([lb["mint"]]))
        foot = rd.raw("<span>" + rd.cat("Zadnja kupnja: ", rd.raw(f"<span translate=no{novgraf.opis(lb['mint'], sym)}><b>"), sym,
                                         rd.raw("</b></span> "), rd.ago(lb["ts"], now),
                                         ", još drži" if not lb.get("sold") else f", prodao {rd.ago(lb['sold'], now)}")
                      + "</span>")
    return rd.hero(short(addr), why=why, label="Na vrhu liste", facts=facts, href=f"/wallet/{quote(addr)}", foot=foot)


def _wrow(w, marks, now=None, show_bad=False):
    """Jedan redak novčanika: adresa i jedan razlog lijevo, zarada i "68 % od 31" desno; na računalu i stupci Copy,
    Drži, Novije u plusu, Autopilot, Zadnji trade (prijedlog 4.6). show_bad: botovi i snajperi narančasto (pogled Svi)."""
    s, addr = w.get("stats") or {}, w["wallet"]
    proven, followed = addr in marks["proven"], addr in marks["followed"]
    rec = marks["recs"].get(addr)
    bad = _bad(w) if show_bad else []
    why = []
    if bad:
        why.append(rd.raw(f'<span class="warn">{rd.h(", ".join(labels.wallet_label(b) for b in bad))}</span>'))
    if proven:
        why.append(rd.cat(rd.dot("good"), "u plusu i na novijima"))
    if not s:
        why.append("još nije ocijenjen")
    else:
        why.append(f"drži {_hold(s.get('median_hold_min'))}")
        if bad:
            why.append(f"{rd.num(s.get('trades_per_day'))} dnevno")
    if followed and not proven:
        why.append("pratimo ga")
    n = s.get("closed") or 0
    pnl = s.get("closed_pnl_sol")
    val = rd.sol(pnl, 1, sign=True) if s else rd.DASH
    sub = f"{rd.pct(s.get('win_rate'), sign=False, frac=True)} od {rd.num(n)}" if s and n else ""
    if rec:
        ap = (f'<span class="x ap {rd.tone(rec.get("roi"))}" title="Naše kopije u 14 dana: {rd.h(rd.pct(rec.get("win"), sign=False, frac=True))} '
              f'u plusu, {rd.h(rd.num(rec.get("closed")))} zatvorenih">{rd.h(rd.pct(rec.get("roi"), sign=True, frac=True))}</span>')
    else:
        ap = f'<span class="x ap">{"da" if followed else rd.DASH}</span>'
    pr = marks["proven"].get(addr) or {}
    dk_t = f' title="{rd.h(rd.num(pr["bags"]))} otvorenih gubitnika"' if pr.get("bags") else ""
    key = " ".join([addr] + list(w.get("labels") or []))
    return rd.raw(
        f'<a class="ms-wr" href="/wallet/{quote(addr)}" data-k="{rd.h(key)}"><span class="tk">{rd.h(short(addr))}</span>'
        f'<span class="why">{rd.cat(*why, sep=" · ")}</span>'
        f'<span class="v {rd.tone(pnl) if s else ""}">{rd.h(val)}</span><span class="w">{rd.h(sub)}</span>'
        f'<span class="x cs">{rd.h(rd.num(w.get("ocjena")))}</span>'
        f'<span class="x hd">{rd.h(_hold(s.get("median_hold_min")) if s else rd.DASH)}</span>'
        f'<span class="x dk"{dk_t}>{"da" if proven else rd.DASH}</span>{ap}'
        f'<span class="x last">{rd.h(rd.ago(w.get("last_tx_ts"), now))}</span><span class="ms-chev" aria-hidden="true"></span></a>')


def _f(x, default=0.0):
    return default if x is None else float(x)


def _sort_ws(ws, key, marks):
    if key == "dokaz":
        # 9.11. (audit P44): the wallets the Autopilot actually copies by (proven twice, followed) on top of the
        # Ocjena order (11.11.: wallets/rang.py), so the hand pick and the bot's pick are the same list (stable sort)
        return sorted(ws, key=lambda w: (w["wallet"] in marks["proven"], w["wallet"] in marks["followed"]), reverse=True)
    if key == "zarada":
        return sorted(ws, key=lambda w: -_f((w.get("stats") or {}).get("closed_pnl_sol"), -1e9))
    if key == "plus":
        return sorted(ws, key=lambda w: (-((w.get("stats") or {}).get("win_rate") or 0), -((w.get("stats") or {}).get("closed") or 0)))
    if key == "zadnji":
        return sorted(ws, key=lambda w: -(w.get("last_tx_ts") or 0))
    return list(ws)   # "copy": data.wallets already orders by the copy ranking's Ocjena (11.11.), score, priority


def _sort_menu(v, cur):
    base = "/wallets" + ("?v=svi&" if v == "svi" else "?")
    label = next((t for k, t, _ in SORTS if k == cur), SORTS[0][1])
    items = "".join(f'<a href="{base}s={k}"{" class=on" if k == cur else ""}>{rd.h(m)}</a>' for k, _, m in SORTS)
    return rd.raw(f'<details class="ms-so"><summary>{rd.h(label)}</summary><div class="mn">{items}</div></details>')


def _wallets_foot(ws, marks, now=None):
    """Redak na dnu: kad su ocjene i „u plusu i na novijima” zadnji put izračunate, i (samo administrator) "Ocijeni sada"."""
    now = now or time.time()
    scored = max((w.get("scored_at") or 0 for w in ws), default=0)
    left = []
    if scored:
        left.append(f"Ocijenjeno {rd.ago(scored, now)}")
    if marks.get("as_of"):
        every = float(os.environ.get("WALLETS_EVERY_H", "3") or 3) * 3600
        nxt = marks["as_of"] + every - now
        left.append(f"„u plusu i na novijima” izračunato {rd.ago(marks['as_of'], now)}"
                    + (f", sljedeće za {_hold(nxt / 60)}" if nxt > 60 else ""))
    elif ws:
        left.append("„u plusu i na novijima” još nije izračunato")
    since, last, tail = jobs.status("wallets")
    if since:
        btn = f'<button disabled>Ocjenjivanje radi ({rd.h(rd.ago(since, now))})</button>'
    else:
        err = f" (zadnji put greška, kod {last[2]})" if last and last[2] else ""
        btn = f'<button>Ocijeni sada{rd.h(err)}</button>'
    run = f'<form id=run method=post action=/run/wallets class="adm-only">{btn}</form>'
    log = (f"<details class=adm-only><summary>Zadnji ispis</summary><pre>{esc(tail)}</pre></details>" if tail else "")
    return rd.raw(f'<div class="ms-foot"><span>{rd.h(", ".join(left) or "Još nije ocijenjen nijedan novčanik")}</span>'
                  f'{run}{log}</div>')


def _wallets_hint():
    from wallets import dokazani
    r = dokazani.RULE
    links = '<a href="/wallets?v=tablica">Sve brojke u tablici</a> · <a href="/pojmovnik">Pojmovnik</a></p>'
    # 8.12. (audit, proposal 4; owner 27.11.): the rule's numbers are the admin's copy only (the same pair as on the
    # wallet page); everybody else reads what "u plusu i na novijima" and "kopirljiv" mean
    return rd.raw('<p class="ms-hint nadm" style="margin-top:4px">' + rd.h(
        "U plusu i na novijima: u plusu na starijim tradeovima i opet na novijima koje odabir nije vidio. Kopirljiv: ne trguje "
        "prebrzo ni prečesto, nije bot ni sniper. " + KOPIJA_NAPOMENA + "Zarada je njegova, na lancu, ne naša kopija. ") + links
        + '<p class="ms-hint adm-only" style="margin-top:4px">' + rd.h(
        f"U plusu i na novijima: u plusu na {r['min_closed']}+ zatvorenih prije reza od {r['cut_days']} dana (pola ili više "
        f"u plusu) i opet u plusu poslije njega. Kopirljiv: drži {r['min_hold_min']}+ min, do {r['max_tpd']} tradeova "
        "dnevno, nije bot ni sniper. " + KOPIJA_NAPOMENA + "Zarada je njegova, na lancu, ne naša kopija. ") + links)


def _activity_rows(n=40, hours=48, now=None):
    """Aktivnost: tko je što kupio ili prodao (kol.db calls kind buy/sell, isti upit kao ui/core.wallet_block), kao reci:
    token lijevo, "kupio Vfdn…At74 · prije 10 h", desno SOL."""
    from ui import core
    from ui.kol import _sol
    now = now or time.time()
    con = core._con()
    if con is None:
        return rd.hint("Još nema podataka o praćenim novčanicima.")
    try:
        rows = con.execute("SELECT handle, token, symbol, kind, ts, text FROM calls WHERE kind IN ('buy', 'sell') "
                           "AND ts >= ? ORDER BY ts DESC LIMIT ?", (now - hours * 3600, n)).fetchall()
        wmap, syms = {}, {}
        if rows:
            try:
                from kol.collect import wallet_handles
                wmap = {hd: w for w, hd in wallet_handles(con).items()}
            except Exception:  # noqa: BLE001
                wmap = {}
            toks = list({r[1] for r in rows})
            syms = dict(con.execute(f"SELECT token, symbol FROM tokens WHERE token IN ({','.join('?' * len(toks))})",
                                    toks).fetchall())
    finally:
        con.close()
    items = []
    for hd, tok, sym, kind, t, text in rows:
        who = hd[2:] if hd.startswith("w:") else "@" + hd
        x = _sol(text)
        items.append({"name": syms.get(tok) or sym or short(tok),
                      "reason": f"{'kupio' if kind == 'buy' else 'prodao'} {who}",
                      "value": rd.sol(x, 2) if x else None, "sub": rd.ago(t, now), "href": f"/token/{quote(tok)}"})
    return rd.rows(items, empty=f"Praćeni novčanici u zadnjih {hours} h nisu ništa kupili ni prodali.")


def _vrijedi_pratiti():
    """19.11. (vlasnik: "The ordinary user should only be informed: follow this wallet because of this and this"): the
    card of confirmed groups that buy before a pump (ui/novkartice.py), every user; the owner's dashboard one tap away
    (adm-only: stripped from the copy a non-admin gets; the page itself admits the owner only)."""
    try:
        from ui import novkartice
        card = novkartice.card_html()
    except Exception as e:  # noqa: BLE001 - the list below never depends on it
        print(f"novčanici: kartica nije prikazana: {type(e).__name__}: {e}", flush=True)
        card = ""
    return rd.raw(card + '<p class="ms-hint adm-only" style="margin:-6px 0 14px"><a href="/novcanici-admin">'
                  'Novčanici: administracija (grupe, bundle, test kopiranja, povijest) →</a></p>')


# 8.12. (revizija, USKLADI-ODGOVORI; vlasnik: "Tko kupuje prije pumpe ... da sve bude jasno, da se lako nađe"): the
# page opens like the home page's card: its headline as the subtitle, then ONE sentence with the home page's own
# copyability number (ui/naslovnica.kop_number, worded to its verdict "kopirljivo"), two or three reasons in words,
# then the tabs and tables as before. No interval, threshold or formula.
WALLETS_HEADLINE = "Tko kupuje prije pumpe"   # the home page's headline of this data set (ui/naslovnica prods[1])
KOP_TTL = 600                                 # s: kopirljivost.db is read at most once per 10 min, not per view
_KOP = {"ts": 0.0, "v": None}


def _kop_number(now=None):
    """naslovnica.kop_number() kept KOP_TTL s in this module (None too: an empty database is not read per view)."""
    now = now or time.time()
    if _KOP["ts"] and 0 <= now - _KOP["ts"] < KOP_TTL:
        return _KOP["v"]
    try:
        from ui import naslovnica
        val = naslovnica.kop_number()
    except Exception as e:  # noqa: BLE001 - the page stands without its answer
        print(f"novčanici: kopirljivost nije pročitana: {type(e).__name__}: {e}"[:200], flush=True)
        val = None
    _KOP.update(ts=now, v=val)
    return val


def recenica_kopije(k, now):
    """The sentence of /wallets from the home page's count (naslovnica.kop_number)."""
    from calendar import timegm
    from ui import zakljucci as Z
    good, rated = int(k.get("good") or 0), int(k["rated"])
    try:
        ts = timegm(time.strptime(str(k.get("day")), "%Y-%m-%d")) + Z.D
    except ValueError:
        ts = None
    if Z.staro(ts, now, 14 * Z.D):
        return Z.staro(ts, now, 14 * Z.D)
    if rated < Z.MIN_ODVOJENIH:
        return Z.S("kopije_malo", "Još ne znamo koga se isplati kopirati: dovoljno je izmjereno {r} novčanika, a treba ih barem {m}.",
                   "We do not know yet whom it pays to copy: {r} wallets are measured enough, we need at least {m}.", r=rated,
                   m=Z.MIN_ODVOJENIH)
    if not good:
        return Z.S("kopije_nijedan", "Ni kod jednog od {r} izmjerenih novčanika kopija nije pouzdano bila u plusu.",
                   "Not for one of the {r} measured wallets was a copy reliably up.", r=rated)
    if good * 2 < rated:     # "not proven" is not "not worth it": some of the others were up too
        return Z.S("kopije", "Od {r} izmjerenih novčanika kopija je pouzdano bila u plusu kod {g}. Za ostale to nije dokazano.",
                   "Of {r} measured wallets, a copy was reliably up for {g}. For the others it is not proven.", r=rated, g=good)
    return Z.S("kopije_vise", "Od {r} izmjerenih novčanika, kopija je pouzdano bila u plusu kod {g}. To može prestati.",
               "Of {r} measured wallets, a copy was reliably up for {g}. That can stop.", r=rated, g=good)


def _kop_answer(now=None):
    """The opening sentence and reasons of /wallets (Html), "" without copyability verdicts. The count is the home
    page's: of the wallets with enough priced copies at a 30 s delay (verdict "kopirljivo" or "nije"), how many are
    "kopirljivo"; "premalo podataka" is not in the denominator. Numbers in translate=no spans (ui/i18n: one entry per
    sentence whatever the numbers are)."""
    k = _kop_number(now)
    if not k or not k.get("rated"):
        return ""
    from ui import naslovnica

    def n_(x):
        return f'<span class=nv-n translate=no>{esc(x)}</span>'
    good, rated = int(k.get("good") or 0), int(k["rated"])
    # 8.12. (review): one wallet is the word "jedan", so the English entry can say "one is"; 21, 31, ... keep the
    # Croatian singular with the number and English says "are" (one dictionary entry cannot tell 1 from 21)
    if good == 0:
        verb = "nijedan nije pouzdano kopirljiv"
    elif good == 1:
        verb = "jedan je pouzdano kopirljiv"
    elif good % 10 == 1 and good % 100 != 11:
        verb = f"{n_(rd.num(good))} je pouzdano kopirljiv"
    elif good % 10 in (2, 3, 4) and good % 100 not in (12, 13, 14):
        verb = f"{n_(rd.num(good))} su pouzdano kopirljiva"
    else:
        verb = f"{n_(rd.num(good))} je pouzdano kopirljivo"
    try:
        _y, m, d = (int(x) for x in str(k.get("day") or "").split("-"))
        day = f", do {n_(f'{d}.{m}.')}"
    except ValueError:
        day = ""
    ans = (f'<p class=nv-ans id=nv-odgovor>Od {n_(rd.num(rated))} novčanika s dovoljno kopija, {verb} uz kašnjenje od '
           f'{n_(f"{naslovnica.KOP_DELAY} s")}, nakon stvarnog troška (kopiranja s cijenom: '
           f'{n_(rd.num(k.get("n") or 0))}{day}).</p>')
    why = ("„Pouzdano kopirljivo” znači da je kopija bila u plusu i na kasnijim danima, a ne samo u prosjeku.",
           "Ostali s dovoljno kopija nisu pouzdano kopirljivi; među njima su i novčanici u plusu za koje još nema "
           "dovoljno dokaza." if good < rated else None,   # no "others" when every rated wallet is copyable
           "Novčanici s premalo kopija još se ne broje.")
    why = [w for w in why if w]
    from ui import zakljucci as Z
    return rd.raw(Z.blok(recenica_kopije(k, now or time.time()),
                         ans + "<ul class=nv-why>" + "".join(f"<li>{esc(w)}</li>" for w in why) + "</ul>")
                  + "<style>.nv-ans{font-size:17px;line-height:1.45;margin:14px 0 0}.nv-n{white-space:nowrap}"
                  ".nv-why{margin:8px 0 14px;padding:0 0 0 20px;font-size:15px;line-height:1.45;color:var(--mut)}"
                  ".nv-why li{margin:4px 0 0}</style>")


def kanon(qs):
    """What /wallets reads of the address, as [(key, value)] in one order ([] = the first view), so every way to a view shares
    one stored copy and an unknown parameter makes no new one."""
    qs = dict(qs or {})
    v = qs.get("v") or ("svi" if qs.get("all") == "1" else "")
    v = v if v in ("svi", "aktivnost", "tablica") else ""
    out = [("v", v)] if v else []
    if v == "svi" and qs.get("s") in {k for k, _, _ in SORTS} - {"copy"}:
        out.append(("s", qs["s"]))
    if v == "tablica":   # the two limits of the old copy list
        out += [(k, qs[k]) for k in ("min_score", "min_closed") if re.fullmatch(r"\d{1,4}", qs.get(k) or "")]
    return out + ([("sve", "1")] if qs.get("sve") == "1" else [])


def wallets(qs):
    """Novčanici: Rani na tokenima koji su kasnije rasli (the copy ranking's list; "Za kopiranje" until 8.12.) · Svi
    (every wallet) · Aktivnost (who just bought or sold); ?v=tablica
    keeps the old table with every column one tap away (prijedlog 6: "tablice sa svim stupcima na računalu")."""
    # 7.11. (Jure): the copy list with its verdict opens first; the raw activity feed (addresses) goes last
    v = qs.get("v") or ("svi" if qs.get("all") == "1" else "lista")
    if v == "tablica":
        otvori("/wallets?v=svi")
        return _wallets_table(qs)
    otvori("/wallets" + (f"?v={v}" if v in ("svi", "aktivnost") else ""))   # 25.12.: the views are the row (ui/html.RED)
    # 10.11. (Jure, prijedlog 4.6 i 5.1): "Prijedlog za danas" (prijedlog.box) lives only on Pregled; Novčanici
    # start with their own answer (hero) and list
    now = time.time()
    # 8.12. (USKLADI-ODGOVORI): the home page's headline and the copyability answer open every view of the page
    head = rd.top("Novčanici", WALLETS_HEADLINE) + _kop_answer(now)
    if v == "aktivnost":
        try:
            act = _activity_rows(n=40, hours=48, now=now)
        except Exception as e:  # noqa: BLE001 - a broken block must not take the page down
            act = rd.hint(f"Aktivnost se trenutno ne može prikazati ({type(e).__name__}).")
        body = (head + rd.hint("Kupnje i prodaje praćenih novčanika, zadnjih 48 h")
                + rd.colhead("Token · tko", "SOL · kada") + act
                + rd.hint("Kupnje i prodaje influencera s njihovih novčanika su i na Influencerima."))
        return "Novčanici", W_CSS + f'<div class="ms-page ms-wide">{body}</div>'
    show_all = v == "svi"
    ws = data.wallets(scored_only=not show_all)
    marks = autopilot_marks()   # 9.11. (audit P44): the bot's own lists next to the page's Ocjena
    scored = [w for w in ws if w.get("stats")]
    sub = (f"{rd.num(len(scored))} {_pl(len(scored), 'ocijenjen', 'ocijenjena', 'ocijenjenih')} · "
           f"{rd.num(len(marks['proven']))} u plusu i na novijima")
    ne = _ne_kopiraju()
    try:
        hero = _wallet_hero(scored, marks, now, ne) or ""
    except Exception:  # noqa: BLE001 - the answer is a nicety; the list below still works
        hero = ""
    fld = ('<label class="ms-fld"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/>'
           '<path d="M20 20l-4.2-4.2"/></svg><input type="search" data-wf placeholder="Adresa ili oznaka" '
           'aria-label="Traži novčanik po adresi ili oznaci" autocomplete="off" enterkeyhint="search"></label>')
    if not show_all:
        # 11.11. (Jure): "Za kopiranje" is the copy ranking (wallets/rang.py) as one table with the owner's columns,
        # proven wallets (10+ closed tokens in 30 days) by Ocjena; "nije kopirljivo" stays visible, marked. The
        # not-yet-proven ones are one tap below. Client-side sort on every header, details row per wallet.
        from ui import rangtable
        bad = {w["wallet"] for w in ws if _bad(w)}
        by_w = {w["wallet"]: w for w in ws}
        # 25.12.: the holding time and "Kopirljivo" of a row are the ones of the wallet's own page
        allr = [dict(r, hold_min=_drzi(by_w.get(r["target"]) or {}, r), kopija_ne=r["target"] in ne)
                for r in rangtable_rows()]
        rk = [r for r in allr if r["target"] not in bad]
        top_ = [r for r in rk if r["proven"]]
        few = [r for r in rk if not r["proven"]][:RANG_FEW_SHOW]
        tags = {}
        for t in set(marks["proven"]) | set(marks["followed"]):   # the Autopilot's own marks next to the name
            tags[t] = (["u plusu i na novijima"] if t in marks["proven"] else []) + (
                ["pratimo ga"] if t in marks["followed"] and t not in marks["proven"] else [])
        tbl = rangtable.table(top_, "wallet", now, tags=tags, empty=(
            "Trenutno nema novčanika na ovoj listi: nijedan nema dovoljno zatvorenih tradeova u 30 dana. Rang se "
            "računa iz ocjena novčanika."
            if allr else None))
        more = ""
        if few:
            more = ('<details class="ms-more" style="margin-top:14px"><summary>Još nisu na listi (premalo zatvorenih) · '
                    f'{rd.num(len(few))}</summary>{rangtable.table(few, "wallet", now, tags=tags)}</details>')
        # 19.11. (fokus na novčanike koji kupuju prije pumpe): the card "Novčanici koje vrijedi pratiti" first
        body = (head + _vrijedi_pratiti() + hero + rd.hint(sub) + fld + str(tbl) + more + str(rangtable.note("wallet"))
                + _wallets_foot(scored, marks, now) + _wallets_hint())
        return "Novčanici", W_CSS + f'<div class="ms-page ms-wide">{body}</div>' + _W_JS
    srt = qs.get("s") if qs.get("s") in {k for k, _, _ in SORTS} else "copy"
    ws = _sort_ws(ws, srt, marks)
    cols = rd.raw('<div class="ms-wth grid">' + _sort_menu(v, srt)
                  + "".join(f'<span class="d">{t}</span>' for t in ("Ocjena", "Zarada", "U plusu", "Drži", "Novije u plusu",
                                                                     "Naše kopije", "Zadnji trade"))
                  + '<span class="p">zarada · u plusu</span><span class="d"></span></div>')
    from ui.html import SHOW_ALL
    n_ws = len(ws)
    if not SHOW_ALL.get():   # 25.12. (brzina): 22,000 rows were 10 MB of page; an address opens from the search too
        ws = ws[:SVI_SHOW]
    rows = "".join(_wrow(w, marks, now, show_bad=show_all) for w in ws)
    if n_ws > len(ws):
        rows += (f'<p class="ms-hint">Prikazano prvih {rd.num(len(ws))} od {rd.num(n_ws)} novčanika. Ostale nađi u '
                 f'<a class="ms-acc" href="/trazi">tražilici</a> po adresi ili <a class="ms-acc" '
                 f'href="/wallets?v=svi&amp;s={srt}&amp;sve=1">prikaži sve</a>.</p>')
    if not rows:
        rows = '<div class="ms-empty"><b>Još nema novčanika</b><p>Bot ih skuplja i ocjenjuje sam, noću.</p></div>'
    body = (head + hero + rd.hint(sub) + fld + cols + f'<div class="ms-wl">{rows}</div>'
            + _wallets_foot(scored, marks, now) + _wallets_hint())
    return "Novčanici", W_CSS + f'<div class="ms-page ms-wide">{body}</div>' + _W_JS


RANG_FEW_SHOW = 60
SVI_SHOW = 500


def rangtable_rows():
    """The copy ranking's wallet rows, best Ocjena first ([] before the first run)."""
    try:
        from wallets import rang
        return rang.ranked("wallet", data.WALLET_DB)
    except Exception:  # noqa: BLE001
        return []


def _ocjena_th(html):
    """The copy ranking's column header in the full table keeps the ranking's own explanation. 9.12. (review): a bare
    "Ocjena" took ui/help's and ui/glossary's text of the profitability score (the next column) once the header lost
    "za kopiranje", so that one header's tip is swapped for the ranking's."""
    from ui import glossary
    from ui.help import HELP
    from ui.html import th, tip
    k = "copy-ocjena"
    h = HELP.get("Ocjena za kopiranje") or (glossary.get(k) or {}).get("short")
    return html.replace(th("Ocjena", "n"), f'<th class="n">Ocjena{" " + tip(h, k, "Ocjena") if h else ""}</th>', 1)


def _wallets_table(qs):
    """/wallets?v=tablica: every scored and unscored wallet with all columns (the table /wallets?v=svi showed until
    10.11.), one tap away from the rows; column chooser and phone cards as before."""
    ws = data.wallets(scored_only=False)
    marks = autopilot_marks()
    min_score = float(qs.get("min_score", explain.COPY_MIN_SCORE))
    min_closed = int(qs.get("min_closed", explain.COPY_MIN_CLOSED))
    rows = []
    for w in ws:
        s = w["stats"]
        ok, why = explain.shortlist(w, min_score, min_closed)
        rows.append([wlink(w["wallet"]), tierb(w["tier"]), *_mark_cells(w["wallet"], marks),
                     badge("DA", "good") if ok else badge("ne"),
                     scorecell(w.get("ocjena")), scorecell(w["score"]),
                     signed(s.get("closed_pnl_sol")), signed(s.get("roi_on_cost"), "{:+.0%}"),
                     num(s.get("win_rate"), "{:.0%}"), num(s.get("closed")), num(s.get("big_wins")),
                     mins(s.get("median_hold_min")), num(s.get("median_buy_sol"), "{:.2f}"),
                     num(s.get("trades_per_day"), "{:.1f}"), num(s.get("last_trade_days"), "{:.0f}"),
                     num(s.get("early_in_winners")),
                     esc(", ".join(f"{SOURCE.get(k, k)}" for k in w["sources"])),
                     " ".join(badge(labels.wallet_label(l), "bad") for l in w["labels"]),
                     (esc("; ".join(why + (s.get("copy_notes") or []))) or "–", "", "wrap")])
    head = ["Wallet", "Tier", *MARK_HEAD, "Na listi", ("Ocjena", "n"), ("Profitabilnost", "n"), ("PnL SOL", "n"), ("ROI", "n"),
            ("Win", "n"), ("Zatv.", "n"), ("2x+", "n"), ("Medijan držanja", "n"), ("Kupnja SOL", "n"), ("Trejd/dan", "n"),
            ("Neaktivan d", "n"), ("Rano u pobj.", "n"), "Izvor", "Oznake", ("Zašto nije na listi / napomene", "wrap")]
    form = f'<div class=flt>{filt("wt", "Filtriraj adresu, oznaku…")}</div>'
    n_pf = sum(1 for w in ws if w["wallet"] in marks["proven"] or w["wallet"] in marks["followed"])
    legend = ('<p class=mut style="font-size:13px"><b>U plusu i na novijima</b> = u plusu i prije i poslije reza'
              + (f" (lista iz {ago(marks['as_of'])[0]})" if marks["as_of"] else " (lista još nije izračunata)") + ", "
              "<b>Pratimo ga</b> = njegove kupnje pratimo uživo, <b>Naše kopije 14 d</b> = ROI/win/zatvoreno na "
              "njegovim kupnjama u 14 dana. <b>Ocjena</b> je rang iz zadnjih 30 dana (zatvorene pozicije, "
              f"bez apsolutne zarade u SOL-u); u ovom pogledu {n_pf} novčanika ima jednu od prve dvije oznake.</p>")
    return "Novčanici", (W_CSS + '<a class="ms-back" href="/wallets?v=svi">Novčanici</a>'
                         + rd.top("Sve brojke novčanika") + form + legend
                         + _ocjena_th(table(head, rows, "wt", "Još nema novčanika. Bot ih skuplja i ocjenjuje sam, noću.")))


POS_STATUS = {"closed": "zatvoreno", "open": "otvoreno", "moved": "prebačeno na drugi wallet",
              "no_cost": "bez kupnje (dobio ga je)"}
# stats that are shares (0.38 -> 38%) and ones that are signed SOL amounts
_SHARE = {"win_rate", "roi_on_cost", "median_roi", "top_trade_share", "free_token_ratio", "bag_share"}
_SOL = {"realized_sol", "unrealized_sol", "closed_pnl_sol", "pnl_sol", "scored_pnl_sol", "bag_sol"}
STAT_LABEL = {"positions": "pozicija", "closed": "zatvorenih", "open": "otvorenih", "win_rate": "u plusu (udio zatvorenih)",
              "realized_sol": "ostvareno", "unrealized_sol": "neostvareno (otvorene)",
              "closed_pnl_sol": "zarada na zatvorenima", "roi_on_cost": "povrat na uloženo", "profit_factor": "profit factor",
              "big_wins": "tradeova 2× i više", "rugged_in": "zatvoreno s −90 % ili gore (rug)", "median_roi": "medijan povrata",
              "top_trade_share": "udio najvećeg tradea u zaradi", "median_hold_min": "medijan držanja",
              "median_buy_sol": "medijan kupnje", "trades_per_day": "tradeova dnevno",
              "free_token_ratio": "udio tokena dobivenih besplatno", "last_trade_days": "dana od zadnjeg tradea",
              "history_days": "dana povijesti", "early_in_winners": "rano u pobjednicima", "credits": "Helius kredita",
              "score": "ocjena profitabilnosti", "copy_score": "stara copy ocjena (samo raspored provjera)", "bot": "izgleda kao bot",
              "style": "stil trgovanja", "pnl_sol": "zarada ukupno (s otvorenima)", "scored_pnl_sol": "zarada za ocjenu",
              "bags": "stari gubitnici (otvoreni)", "bag_share": "udio starih gubitnika u knjizi",
              "bag_sol": "stari gubitnici, uloženo"}
STYLE = {"swing": "swing (drži satima)", "scalper": "scalper (brzi ulaz i izlaz)", "bot": "bot", "sniper": "snajper",
         "holder": "holder"}


def _statfmt(k, v):
    """Jedna brojka iz wallets.stats u hrvatskom zapisu (pravilo 8)."""
    if v is True or v is False:
        return "da" if v else "ne"
    if k == "style":
        return STYLE.get(v, str(v))
    if not isinstance(v, (int, float)):
        return str(v)
    if k in _SHARE:
        return rd.pct(v, sign=k in ("roi_on_cost", "median_roi"), frac=True)
    if k in _SOL:
        return rd.sol(v, 2, sign=True)
    if k == "median_hold_min":
        return _hold(v, full=True)
    if k == "median_buy_sol":
        return rd.sol(v, 2)
    if k == "profit_factor":
        return rd.num(v, 2)
    return rd.num(v, 0 if float(v).is_integer() or abs(v) >= 100 else 1)


def _smart(addr):
    """The hype scanner's smart-wallet row for one wallet (primary key read; it used to read the whole table)."""
    try:
        rows = data.multi("hype", "SELECT * FROM smart_wallets WHERE wallet=?", (addr,), key=lambda r: r["wallet"])
    except Exception:  # noqa: BLE001
        return None
    return rows[0] if rows else None


def _verdict(w, row, now=None, ne=False):
    """(word, kind of dot, facts, sentence) for the wallet page: the Autopilot's own judgement (wallets/dokazani:
    passed in the latest run, copyable), said with its numbers. Judges nothing itself.
    ne (25.12.): the copy measurement of the box "Kopirljivost" on the same page says no (kopirljivost.ne_kopira): the
    verdict then never calls the wallet copyable."""
    from wallets import dokazani
    s, labs = w.get("stats") or {}, w.get("labels") or []
    cs = f"ocjena za kopiranje{rd.NBSP}{rd.num(w.get('ocjena'), 1)}" if w.get("ocjena") is not None else ""
    if not s:
        # 25.12.: no "next round (at night)": the queue is longer than its budget, so that was not ours to promise
        return "Još nije analiziran", "", cs, "Još ga nismo ocijenili, pa ne znamo je li ukupno u plusu."
    miss_c = dokazani.not_copyable(s, labs)
    cut = walletchart.day(row["cut"]) if row else ""
    proven = bool(row and row.get("passed"))
    rk = w.get("rang")   # 11.11. (wallets/rang.py): "nije kopirljivo" / n < 10 never goes to real money
    rk_no = rk is not None and not miss_c and (not rk.get("copyable") or not rk.get("proven"))
    facts = rd.cat("dokazan dvaput" if proven else "nije dokazan dvaput", " · ",
                   "kopirljiv" if not miss_c and not rk_no and not ne else "nije kopirljiv", (" · " + cs) if cs else "")
    hold = _hold(s.get("median_hold_min"))
    if rk_no:
        # 8.12. (audit, proposal 4): the reason in plain words, without the limit it failed and without the Autopilot
        why_rk = (f"Nije kopirljivo: {explain.copy_why(rk)}." if not rk.get("copyable") else
                  f"U zadnjih 30 dana ima {rd.num(rk.get('n'))} zatvorenih, što je premalo za dokaz.")
        return ("Ne kopirati pravim novcem", "warn", facts,
                why_rk + " Vidi se u rangu, ali nije za kopiranje pravim novcem."
                + (f" Prije i poslije reza {cut} bio je u plusu." if proven else ""))
    if proven:
        nb, na = row.get("closed_before") or 0, row.get("closed_after") or 0
        return (KOPIJA_NE[0].upper() + KOPIJA_NE[1:] if ne else "Dokazan dvaput", "warn" if ne else "good", facts,
                f"U plusu i prije i poslije reza {cut}: {rd.sol(row.get('realized_before'), 1, sign=True)} na {rd.num(nb)} "
                f"{_pl(nb, 'zatvorenoj', 'zatvorene', 'zatvorenih')}, pa {rd.sol(row.get('realized_after'), 1, sign=True)} "
                f"na {rd.num(na)}. Drži oko {hold}" + ("." if ne else ", pa ga bot stigne pratiti."))
    if miss_c:
        say = []
        for k, have, need in miss_c:
            if k == "hold":
                say.append(f"Drži medijan {_hold(have, full=True)}: prekratko da ga kopija stigne pratiti.")
            elif k == "tpd":
                say.append(f"Trguje {rd.num(have)} puta dnevno: prečesto za kopiranje.")
            elif k == "bags":
                say.append(f"{rd.pct(have, sign=False, frac=True)} knjige su stari gubitnici koje ne prodaje.")
            elif k == "labels":
                say.append("Oznaka: " + ", ".join(labels.wallet_label(b) for b in have) + ".")
        return "Ne kopirati", "bad", facts, " ".join(say)
    if not row:
        return ("Još nije dokazan", "", facts,
                "U zadnjem računanju nije imao zatvorenih tradeova i prije i poslije reza, pa još nema drugog dokaza.")
    nb, na = row.get("closed_before") or 0, row.get("closed_after") or 0
    say = (f"Prije reza {cut}: {rd.sol(row.get('realized_before'), 1, sign=True)} na {rd.num(nb)} "
           f"{_pl(nb, 'zatvorenoj', 'zatvorene', 'zatvorenih')}, {rd.pct(row.get('win_before'), sign=False, frac=True)} u plusu; "
           f"poslije {rd.sol(row.get('realized_after'), 1, sign=True)} na {rd.num(na)}.")
    m = (dokazani.misses(row) or [(None, None, None)])[0]
    say += " " + {"closed_before": "Prije reza ima premalo zatvorenih za dokaz.",
                  "realized_before": "Prije reza nije bio u plusu.",
                  "win_before": "Prije reza je premalo tradeova završilo u plusu.",
                  "closed_after": "Poslije reza još nema dovoljno zatvorenih da se vidi ponavlja li se.",
                  "realized_after": "Poslije reza nije u plusu, pa se prvi rezultat nije ponovio."}.get(
        m[0], "U zadnjem računanju nije prošao uvjete.")
    return "Još nije dokazan", "warn", facts, say


def _sec(title, link_text=None, href=None):
    """rd.section without the section chips (ui/secnav builds them from 3+ <h2>): the wallet page is short and calm,
    like the mock; the chips would add a second row of buttons under the bar (10.11.)."""
    return rd.raw(rd.section(title, link_text, href).replace('class="ms-h2"', 'class="ms-h2 nosec"', 1))


def _wallet_head(addr, back_href="/wallets", back="Novčanici", title=None):
    q = quote(addr)
    return rd.raw(f'<a class="ms-back" href="{rd.h(back_href)}">{rd.h(back)}</a><div class="ms-dh">'
                  f'<h1 class="ms-h1">{rd.h(title or short(addr))}</h1>'
                  f'<div class="ms-s">{rd.h(short(addr, 8))}<span class="ms-cp" role="button" tabindex="0" '
                  f'data-m="{rd.h(addr)}" title="Kopiraj adresu" aria-label="Kopiraj adresu"></span> · '
                  f'<a href="https://solscan.io/account/{q}" target=_blank rel=noopener>Solscan</a> · '
                  f'<a href="https://gmgn.ai/sol/address/{q}" target=_blank rel=noopener>GMGN</a></div></div>')


def _closed_sorted(pos):
    return sorted((p for p in pos.values() if p["status"] == "closed" and p.get("last_ts") and p.get("realized") is not None),
                  key=lambda p: p["last_ts"])


def _skok_mod():
    """ui/skokpodaci (what insajderi.db knows about a wallet, names of tokens); None when it cannot load."""
    try:
        from ui import skokpodaci
        return skokpodaci
    except Exception:  # noqa: BLE001
        return None


def _skokovi(addr):
    """skokpodaci.novcanik: the wallet around price jumps; None = never seen there or the database is missing, False =
    it could not be read right now (then the page must not say the wallet is unknown)."""
    try:
        return _skok_mod().novcanik(addr, greska=False)
    except Exception:  # noqa: BLE001 - the page never breaks on this block
        return None


def _imena(mints):
    """mint -> symbol from every local source (ui/skokpodaci.imena, 400 at a time); _syms_for without that module."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    try:
        mod, out = _skok_mod(), {}
        for i in range(0, len(ms), 400):
            out.update(mod.imena(ms[i:i + 400]) or {})
        return out
    except Exception:  # noqa: BLE001
        return _syms_for(ms)


def _pos_row(p, syms, priced, now=None):
    """Jedan redak pozicije: token, "06:07 · 0,52 SOL · 34 min" (zatvorena) ili "kupio prije 10 h · 0,56 SOL"
    (otvorena), desno ostvareno u SOL-u i povrat (otvorena: "otvoreno" i povrat po živoj cijeni ako je ima)."""
    roi_known = p["status"] != "open" or p["mint"] in priced
    if p["status"] == "open":
        return {"name": novgraf.ime_html(p["mint"], syms),
                "reason": f"kupio {rd.ago(p.get('first_buy'), now)} · {rd.sol(p.get('cost'), 2)}",
                "value": "otvoreno", "sub": rd.pct(p.get("roi"), sign=True, frac=True) if roi_known else None,
                "sub_tone": rd.tone(p.get("roi")) if roi_known else None, "href": f"/token/{quote(p['mint'])}"}
    t = p.get("last_sell") or p.get("last_ts")
    when = walletchart.clock(t) if walletchart.day(t) == walletchart.day(now or time.time()) else walletchart.day(t, True)
    return {"name": novgraf.ime_html(p["mint"], syms),
            "reason": f"{when} · {rd.sol(p.get('cost'), 2)} · {_hold(p.get('hold_min'))}",
            "value": rd.sol(novgraf.rez(p), 2, sign=True), "value_tone": rd.tone(novgraf.rez(p)),
            "sub": rd.pct(p.get("roi"), sign=True, frac=True), "sub_tone": rd.tone(p.get("roi")),
            "href": f"/token/{quote(p['mint'])}"}


def _recent(pos):
    """Open positions first, then the newest closed (the mock: "Zadnji tradeovi", otvorena prva). Without tokens that
    look staged (25.12.: on no list); the wallet's figures and chart still count them."""
    from kvaliteta import zdravlje
    return sorted(zdravlje.bez(pos.values(), lambda p: p["mint"]), key=lambda p: (p["status"] != "open", -(p.get("last_ts") or 0)))


def _namjesteni():
    """The tokens that look staged (25.12.: on no list of the site); empty when that cannot be read."""
    from kvaliteta import zdravlje
    return zdravlje.nezdravi_svi()


WALLET_VIEWS = {"ocjena", "brojke", "povijest", "registar", "pozicije"}


def recenica_novcanik(s, by):
    """The ONE sentence of a wallet's page: what it makes itself, and what a copy would (wallets/kopirljivost, whose
    measurement wins over the older marks). s: its stats; by: kopirljivost.for_source(), None when it could not be read (then
    nothing is said about a copy). None without its own result."""
    from ui import zakljucci as Z
    from wallets import kopirljivost
    own = s.get("closed_pnl_sol")      # the number the page prints as "Zarada na zatvorenima"
    if own is None or not s.get("closed"):
        return None
    if own <= 0:
        return Z.S("novcanik_gubi", "Ovaj novčanik dosad sam gubi.", "This wallet itself has lost money so far.")
    if by is None:
        return Z.S("novcanik_bez_kopije", "Ovaj novčanik sam zarađuje. Mjerenje kopije sada ne možemo pročitati.",
                   "This wallet makes money itself. The copy measurement cannot be read right now.")
    ocj = {d: r["verdict"] for d, r in by.items() if r.get("verdict") in ("nije", "kopirljivo")}
    v = [by[d] for d in ocj]
    if kopirljivost.ne_kopira(by or {}):
        if all((r.get("mean") or 0) < 0 for r in v):
            return Z.S("novcanik_kopija_minus", "Ovaj novčanik sam zarađuje, ali kopija bi u prosjeku gubila.",
                       "This wallet makes money itself, but a copy would lose on average.")
        return Z.S("novcanik_kopija_ne", "Ovaj novčanik sam zarađuje, ali kopija dosad nije pouzdano bila u plusu.",
                   "This wallet makes money itself, but a copy has not reliably been in profit so far.")
    dobre = [d for d, x in ocj.items() if x == "kopirljivo"]
    if v and (len(dobre) < len(ocj) or max(dobre) < 30):     # in profit only when it follows fast enough, or measured only so
        if dobre == [min(kopirljivost.DELAYS)]:
            return Z.S("novcanik_kopija_brza", "Ovaj novčanik sam zarađuje. Kopija je bila u plusu samo kad kasni najviše nekoliko sekundi.",
                       "This wallet makes money itself. A copy was in profit only when it bought within seconds.")
        if dobre == list(kopirljivost.DELAYS[:2]):
            return Z.S("novcanik_kopija_brza", "Ovaj novčanik sam zarađuje. Kopija je bila u plusu samo kad kasni najviše pola minute.",
                       "This wallet makes money itself. A copy was in profit only when it bought within half a minute.")
        return Z.S("novcanik_kopija_neka", "Ovaj novčanik sam zarađuje. Kopija je bila u plusu samo uz neka kašnjenja.",
                   "This wallet makes money itself. A copy was in profit only at some delays.")
    if v:
        return Z.S("novcanik_kopija_da", "Ovaj novčanik sam zarađuje, a i kopija je dosad bila u plusu. To može prestati.",
                   "This wallet makes money itself, and a copy has been in profit too. That can stop.")
    return Z.S("novcanik_ne_znamo", "Ovaj novčanik sam zarađuje. Bi li zaradila i kopija, još ne znamo.",
               "This wallet makes money itself. We do not know yet whether a copy would.")


def wallet(addr, qs):
    w = data.wallet(addr)
    sm = _smart(addr)
    sk = _skokovi(addr)
    samo_skok = not w and not sm      # known only from the reads around price jumps (insajderi.db)
    zauzeto = sk is False
    if samo_skok and zauzeto:
        return "Novčanik", (W_CSS + f'<div class="ms-page">{_wallet_head(addr)}'
                            + rd.hint("Podatke o ovom novčaniku trenutačno ne možemo učitati. Pokušaj ponovno za minutu.")
                            + "</div>" + pagecache.PRIVREMENO + _W_JS)
    if samo_skok and not sk:
        body = (_wallet_head(addr) + rd.hint("Ovog novčanika nema u registru: bot ga nije vidio ni u jednoj analizi. "
                                             "Na lancu ga možeš pogledati preko Solscana ili GMGN-a gore."))
        return "Novčanik", W_CSS + f'<div class="ms-page">{body}</div>' + _W_JS
    w = w or {"wallet": addr, "stats": {}, "labels": [], "sources": {}, "tier": None, "score": None,
              "copy_score": None, "ocjena": None, "rang": None}
    v = qs.get("v") or ""
    if v in WALLET_VIEWS:
        title, body = _wallet_sub(v, addr, w, sm, sk)
        return f"{title} · {short(addr)}", W_CSS + novgraf.CSS + f'<div class="ms-page">{body}</div>' + _W_JS
    from ui import novkartice
    from wallets import dokazani
    now = time.time()
    s = w["stats"]
    row = dokazani.for_wallet(addr)
    try:   # 25.12.: read once, for the verdict; the box below prints the same rows
        from wallets import kopirljivost
        kop = {} if samo_skok else kopirljivost.for_source("novcanik", addr)
        kop_ne = kopirljivost.ne_kopira(kop)
    except Exception:  # noqa: BLE001 - said on the page, and such a page is not kept (PRIVREMENO below)
        kop, kop_ne = None, False
    word, kind, facts, sentence = _verdict(w, row, now, kop_ne)
    if samo_skok:
        sentence = ("Vidjeli smo ga samo oko skokova cijene. Cijelu povijest trgovanja još nismo pročitali, pa ne znamo je "
                    "li ukupno u plusu.")
    left = [rd.verdict(word, sentence, label="Presuda", facts=facts, kind=kind)]
    try:   # 27.11. (tocnost/): the accuracy of "dokazan dvaput" and of the copy rank, measured on later buys
        from ui import tocnost as _toc
        rk_ = w.get("rang") or {}
        from tocnost.izvori import rang_bucket
        acc = (_toc.line("dokazani", ("dokazan" if row.get("passed") else "nije dokazan"), "Ova presuda") if row else "")
        acc += _toc.line("rang", rang_bucket(rk_.get("score")), "Rang za kopiranje") if rk_.get("score") is not None else ""
        if acc:
            left.append(rd.raw(_toc.CSS + f'<div class="toc-w">{acc}</div>'))
    except Exception:  # noqa: BLE001
        pass
    from ui import zakljucci as Z
    recenica = None if samo_skok else recenica_novcanik(s, kop)
    if recenica:   # 25.12. (vlasnik: zaključak prvo): one sentence; the older judgement and its numbers are closed under it
        left = [rd.raw(Z.blok(recenica, "".join(left)))]
    if kop is None:
        from ui import pagecache as pcache
        left.append(rd.raw(pcache.PRIVREMENO))
    pos, priced = _positions(addr, (w["stats"] or {}).get("mrtvi") or ())
    closed = _closed_sorted(pos)
    if s:
        n, wins = s.get("closed") or 0, round((s.get("win_rate") or 0) * (s.get("closed") or 0))
        if n == len(closed):   # win_rate is stored with two decimals: the same positions are counted as the chart counts them
            wins = sum(novgraf.skupine_povrata(closed)[2:])
        days = round(s.get("history_days") or 0)
        key = [{"name": "Zarada na zatvorenima",
                "reason": f"{rd.num(n)} {_pl(n, 'pozicija', 'pozicije', 'pozicija')}"
                          + (f" u {rd.num(days)} {_pl(days, 'dan', 'dana', 'dana')}" if days else ""),
                "value": rd.sol(s.get("closed_pnl_sol"), 2, sign=True), "value_tone": rd.tone(s.get("closed_pnl_sol")),
                "sub": (rd.pct(s.get("roi_on_cost"), frac=True) + " na uloženo") if s.get("roi_on_cost") is not None else None},
               {"name": "U plusu", "reason": "zatvorene pozicije", "value": rd.share(wins, n),
                "sub": rd.pct(s.get("win_rate"), sign=False, frac=True) if n else None},
               {"name": "Drži", "reason": "medijan, od kupnje do prodaje", "value": _hold(s.get("median_hold_min"), full=True),
                "sub": f"{rd.num(s.get('trades_per_day'), 1)} tradea dnevno" if s.get("trades_per_day") is not None else None}]
        top = s.get("top_trade_share")
        if top is not None and (s.get("closed_pnl_sol") or 0) > 0:
            key.append({"name": "Najveći trade", "reason": "udio u ukupnoj zaradi", "value": rd.pct(top, sign=False, frac=True),
                        "sub": "nije jedna sretna oklada" if top < 0.5 else "većina zarade iz jednog tradea"})
        if s.get("bags"):
            key.append({"name": "Stari gubitnici", "reason": "otvorene u minusu, kupljene prije 7+ dana",
                        "value": rd.num(s.get("bags")), "sub": rd.pct(s.get("bag_share"), sign=False, frac=True) + " knjige"})
        key += [x for x in (novgraf.ulog(pos, s), novgraf.pozicije(s), novgraf.sat_kupnje(pos)) if x]
        left.append(rd.rows(key, cls="ms-key"))
    try:
        from ui import pravitrade
        followed = addr in set(pravitrade.followed_wallets())
    except Exception:  # noqa: BLE001
        followed = False
    # 10.11.: the mock's switch "Autopilot ga kopira" is shown as a state: there is no per-wallet control today, and
    # adding one would change what real money does (CLAUDE.md: ask first). Followed = its buys count as a call.
    ap_why = ("njegove kupnje pratimo uživo i brojimo kao poziv" if followed else
              "nije dokazan dvaput ni ručno praćen")
    if followed or not samo_skok:
        left.append(rd.raw('<div class="ms-ap">' + rd.rows([rd.row("Pratimo ga", ap_why,
                                                                   rd.cat(rd.dot("good"), "da") if followed else "ne")]) + "</div>"))
    try:   # 27.11. (vlasnik: kopirljivost uz 5 / 30 / 120 s kašnjenja i stvarni trošak, wallets/kopirljivost.py)
        from wallets import kopirljivost
        kb = None if samo_skok else kopirljivost.box("novcanik", addr)
        if kb:
            left.append(kb)
    except Exception:  # noqa: BLE001 - the page never breaks on this box
        pass
    # 25.12. (vlasnik: "analitika novčanika ... vizualna na svakoj stranici novčanika"): ui/novgraf. Every block is ""
    # when the data are too thin, so a wallet with little history shows less, never an empty chart.
    recent = _recent(pos)[:5]
    skriti = _namjesteni()
    show, _ = novgraf.najbolji_najgori(closed, skriti)
    syms = _imena([p["mint"] for p in show + recent] + [x.get("token") for x in (sk or {}).get("skokovi") or ()])
    right = []
    if len(closed) >= novgraf.MIN_LINIJA:
        run_, pts = 0.0, [(closed[0]["last_ts"] - 1, 0.0)]
        for p in closed:
            run_ += novgraf.rez(p)
            pts.append((p["last_ts"], run_))
        right += [_sec("Kako je zarađivao"), rd.raw('<p class=ng-s>Crta ide gore kad zarađuje, a dolje kad gubi.</p>'),
                  walletchart.earnings(pts, cut=row["cut"] if row else None)]
        if row:
            def half(lbl, sol_, n_, win_):
                wins_ = round((win_ or 0) * (n_ or 0))
                return (f'<span>{rd.h(lbl)} <b class="{rd.tone(sol_)}">{rd.h(rd.sol(sol_, 2, sign=True))}</b> · '
                        f'{rd.h(rd.num(wins_))}/{rd.h(rd.num(n_))}</span>')
            right.append(rd.raw('<div class="wc-split">'
                                + half("prije reza", row.get("realized_before"), row.get("closed_before"), row.get("win_before"))
                                + half("poslije", row.get("realized_after"), row.get("closed_after"), row.get("win_after"))
                                + "</div>"))
        if s and (s.get("closed") or 0) != len(closed):
            right.append(rd.raw('<p class=ng-s>Brojke na vrhu su iz zadnje ocjene, a grafovi iz svih spremljenih tradeova.</p>'))
        right.append(rd.raw(novgraf.po_tokenu(closed, syms, skriti)))
    elif not samo_skok:
        right += [_sec("Kako je zarađivao"), rd.hint("Premalo zatvorenih pozicija za graf.")]
    if 2 <= len(closed) < novgraf.MIN_STUPCI:
        right += [_sec("Svaka zatvorena pozicija"),
                  walletchart.strip([novgraf.rez(p) > 0 for p in closed], closed[0]["last_ts"], closed[-1]["last_ts"])]
    out = [_wallet_head(addr)]
    out += ['<div class="ms-g2"><div>', *left, "</div><div>", *right, "</div></div>"] if right else left
    cd = novgraf.raspodjela(closed) + novgraf.drzanje(closed)
    if cd:
        out.append(rd.raw(f'<div class=ng-cd>{cd}</div><p class="ms-hint"><a href="/wallet/{quote(addr)}?v=pozicije">'
                          'Sve pozicije kao popis</a></p>'))
    out.append(rd.raw(novgraf.prije_skoka(sk, syms, now, skriti)))
    if zauzeto:
        out += [_sec("Prije skoka"), rd.hint("Ovaj dio trenutačno ne možemo učitati. Pokušaj ponovno za minutu."),
                rd.raw(pagecache.PRIVREMENO)]
    if recent:
        out.append(_sec("Zadnji tradeovi", f"Sve {rd.num(len(pos))}", f"/wallet/{quote(addr)}?v=pozicije"))
        out.append(rd.rows([_pos_row(p, syms, priced, now) for p in recent]))
    more = []
    if s:
        sc = w.get("score")
        more.append({"name": f"Kako je dobio ocjenu {rd.num(sc)}" if sc is not None else "Kako se računa ocjena",
                     "reason": "zatvoreni profit, povrat, udio u plusu, profit factor"
                               + (f"; ocjena za kopiranje {rd.num(w.get('ocjena'), 1)}" if w.get("ocjena") is not None else ""),
                     "href": f"/wallet/{quote(addr)}?v=ocjena"})
        big = s.get("big_wins") or 0
        more.append({"name": "Sve brojke",
                     "reason": f"profit factor {rd.num(s.get('profit_factor'), 2)} · medijan povrata "
                               f"{rd.pct(s.get('median_roi'), frac=True)} · {rd.num(big)} {_pl(big, 'trade', 'tradea', 'tradeova')} 2× i više",
                     "href": f"/wallet/{quote(addr)}?v=brojke"})
    hist = data.wallet_pnl(addr)
    if hist:
        more.append({"name": "Povijest ocjena", "reason": f"zadnja {_wwhen(hist[-1]['ts'], now)}",
                     "href": f"/wallet/{quote(addr)}?v=povijest"})
    sg = data.sightings(wallet=addr)
    reg = ""
    if sg:
        x = sg[0]
        reg = f"{ROLE.get(x['role'], (x['role'],))[0]}{' na tokenu' if x.get('token') else ''}, " \
              f"{SOURCE.get(x['source'], x['source'])}, {walletchart.day(x['ts'])}"
    elif sm:
        reg = "smart wallet iz hype skenera"
    elif sk:
        reg = "viđen oko skokova cijene"
    more.append({"name": "Zašto je u registru", "reason": reg or "nema zapisa gdje je viđen",
                 "href": f"/wallet/{quote(addr)}?v=registar"})
    out.append(_sec("Više o njemu"))
    out.append(rd.rows(more))
    if samo_skok:      # nothing here was judged, so the words of the judgement need no footnote
        return f"Novčanik {short(addr)}", (W_CSS + novgraf.CSS + novkartice.CSS + '<div class="ms-page ms-wide">'
                                           + "".join(out) + "</div>" + _W_JS)
    r = dokazani.RULE
    # 27.11. (vlasnik: bez pragova u tekstu za korisnike): the exact cut is adm-only, everyone reads the plain line
    out.append(rd.raw('<p class="ms-hint nadm">' + rd.h(
        "Dokazan dvaput: u plusu na starijim tradeovima i opet na novijima koje odabir nije vidio. Kopirljiv: ne trguje "
        "prebrzo ni prečesto, nije bot ni sniper. " + KOPIJA_NAPOMENA) + '<a href="/pojmovnik">Pojmovnik</a></p>'))
    out.append(rd.raw('<p class="ms-hint adm-only">' + rd.h(
        f"Dokazan dvaput: u plusu na {r['min_closed']}+ zatvorenih prije reza od {r['cut_days']} dana i opet poslije "
        f"njega. Kopirljiv: drži {r['min_hold_min']}+ min, do {r['max_tpd']} tradeova dnevno, nije bot ni sniper. " + KOPIJA_NAPOMENA)
        + '<a href="/pojmovnik">Pojmovnik</a></p>'))
    return f"Novčanik {short(addr)}", (W_CSS + walletchart.CSS + novgraf.CSS + (novkartice.CSS if sk else "")
                                       + '<div class="ms-page ms-wide">' + "".join(out) + "</div>"
                                       + _W_JS)


def _wallet_sub(v, addr, w, sm, sk=None):
    """One tap further from the wallet page (prijedlog 4.7, "Više o njemu"): the score breakdowns, every number,
    the score history, why it is in the registry, every position. (title, body)."""
    s = w["stats"]
    q = quote(addr)
    now = time.time()

    def head(title):
        return _wallet_head(addr, f"/wallet/{q}", short(addr), title)

    if v == "ocjena":
        if not s:
            return "Ocjena", head("Ocjena") + rd.hint("Još nije analiziran.")
        parts, ev = explain.wallet_score(s)
        items = [{"name": n_, "reason": x_, "value": f"{rd.num(p_, 1)} od {m_}"} for n_, p_, m_, x_ in parts]
        items.append({"name": "Dokaz", "reason": f"{rd.num(s.get('closed') or 0)} zatvorenih; ispod 10 zbroj se smanjuje",
                      "value": f"× {rd.num(ev, 2)}"})
        items.append({"name": "Ocjena", "reason": "zbroj puta dokaz, 0 do 100", "value": rd.num(w.get("score"))})
        # 27.11.: points, maxima and the evidence factor are the recipe: only an admin's copy keeps them; everyone
        # else reads what each part is about (the measured fact before the first ";") and the score itself
        plain = [{"name": n_, "reason": x_.split(";")[0]} for n_, p_, m_, x_ in parts]
        plain.append({"name": "Ocjena", "reason": "0 do 100; s malo zatvorenih pozicija ocjena je oprezna",
                      "value": rd.num(w.get("score"))})
        r = w.get("rang")
        ok, why = explain.shortlist(w)
        litems = [{"name": "Na copy listi", "reason": "prolazi sve uvjete" if ok else "; ".join(why),
                   "value": rd.cat(rd.dot("good"), "da") if ok else "ne"},
                  {"name": "Razred", "reason": "A najbolji, D najslabiji (raspored provjera)", "value": w.get("tier") or rd.DASH}]
        if w["labels"]:
            litems.append({"name": "Oznake", "reason": "oznake s popisa loših nikad ne idu na copy listu",
                           "value": ", ".join(labels.wallet_label(x) for x in w["labels"]), "value_tone": "warn"})
        title = f"Kako je dobio ocjenu {rd.num(w.get('score'))}"
        if r:
            from ui import rangtable
            sec = (_sec(f"Ocjena za kopiranje {rd.num(r.get('score'), 1)}")
                   + rd.raw(str(rangtable.table([r], "wallet", now)).replace("<tr class=rt-d hidden>", "<tr class=rt-d>"))
                   + rangtable.note("wallet"))
        else:
            sec = (_sec("Ocjena za kopiranje") + rd.hint("Nema zatvorenih tokena u zadnjih 30 dana, pa nije u rangu za "
                                                         "kopiranje."))
        return "Ocjena", (head(title) + rd.raw('<div class=adm-only>' + str(rd.rows(items, cls="ms-wrap")) + "</div>"
                                             + '<div class=nadm>' + str(rd.rows(plain, cls="ms-wrap")) + "</div>")
                          + sec + _sec("Copy lista")
                          + rd.rows(litems, cls="ms-wrap")
                          + rd.hint("Ocjena profitabilnosti 0 do 100 dolazi iz zatvorenih pozicija i služi samo rasporedu "
                                    "provjera; za kopiranje vrijedi ocjena za kopiranje (30 dana, bez apsolutne zarade u "
                                    "SOL-u). Presuda na vrhu novčanika traži oboje: dokazan dvaput i kopirljiv."))
    if v == "brojke":
        items = [{"name": STAT_LABEL.get(k, k.replace("_", " ")), "value": _statfmt(k, val)}
                 for k, val in s.items() if not isinstance(val, (list, dict)) and k not in ("copy_score", "credits")]
        return "Sve brojke", (head("Sve brojke") + rd.rows(items, empty="Još nije ocijenjen.")
                              + rd.hint("Sirove brojke iz zadnjeg ocjenjivanja, iz kojih su izračunate ocjene."))
    if v == "povijest":
        hist = data.wallet_pnl(addr)
        chart = ""
        if len(hist) >= 2:
            from ui import charts
            chart = charts.line([{"name": "Ocjena profitabilnosti", "pts": [(x["ts"], x["score"]) for x in hist if x["score"] is not None]}],
                                "Ocjene kroz vrijeme", "0-100", fmt="num", ymin=0, ymax=100)
        items = [{"name": _wwhen(x["ts"], now),
                  "reason": f"{rd.sol(x['realized_sol'], 2, sign=True)} ostvareno · {rd.num(x['closed'])} zatvorenih · "
                            f"{rd.pct(x['win_rate'], sign=False, frac=True)} u plusu",
                  "value": rd.num(x["score"])} for x in reversed(hist)]
        return "Povijest ocjena", (head("Povijest ocjena") + chart + rd.colhead("Ocjenjivanje", "ocjena")
                                   + rd.rows(items, empty="Još nije ocijenjen.")
                                   + rd.hint("Svako ocjenjivanje ovog novčanika: vidi se popravlja li se ili kvari."))
    if v == "registar":
        from kvaliteta import zdravlje
        sg = zdravlje.bez(data.sightings(wallet=addr), lambda x: x.get("token"))   # 25.12.
        syms = _imena([x["token"] for x in sg if x.get("token")])
        items = []
        for x in sg:
            role, desc = ROLE.get(x["role"], (x["role"], ""))
            e = x["extra"] or {}
            det = []
            if e.get("secs_after_first") is not None:
                det.append(f"{e['secs_after_first']} s nakon prve kupnje")
            if x.get("sol_in"):
                det.append(f"uložio {rd.sol(x['sol_in'], 2)}")
            if e.get("mcap_now"):
                det.append(f"token danas {rd.usd(e['mcap_now'])}")
            if e.get("verdict"):
                det.append(f"rug presuda: {e['verdict']}")
            if e.get("funded"):
                det.append(f"financirao {short(e['funded'])}")
            if e.get("funder"):
                det.append(f"financiran iz {short(e['funder'])}")
            k = "bad" if x["role"] in ("dev", "bundler", "sniper", "funder") else "good" if x["role"] in (
                "early_buyer", "smart", "top_trader", "manual") else ""
            items.append({"name": rd.cat(rd.dot(k), role, " na " if x.get("token") else "",
                                         novgraf.ime_html(x["token"], syms) if x.get("token") else ""),
                          "reason": "; ".join([desc] + det) if desc or det else None,
                          "value": walletchart.day(x["ts"]), "sub": SOURCE.get(x["source"], x["source"]),
                          "href": f"/token/{quote(x['token'])}" if x.get("token") else None})
        extra = []
        if sm:
            found = [m_ for m_ in (sm.get("found_via") or "").split(",") if m_]
            fs = _imena(found)
            extra.append({"name": "Smart wallet iz hype skenera",
                          "reason": rd.cat("pronađen preko: ", rd.raw(   # names are never sent to the translator
                              f'<span translate=no>{rd.h(", ".join(_tok(m_, fs) for m_ in found))}</span>') if found else rd.DASH),
                          "value": rd.num(sm.get("score")), "sub": "ocjena"})
        if sk:
            n_ = sum(sk.get(k_) or 0 for k_ in ("tokena_oba", "tokena_prije", "tokena_prodao"))
            extra.append({"name": "Viđen oko skokova cijene", "reason": "kupio prije skoka, prodavao u skok ili oboje",
                          "value": rd.num(n_), "sub": _pl(n_, "token", "tokena", "tokena"),
                          "href": f"/wallet/{q}#prije-skoka"})
        if s.get("early_in_winners"):
            e = s["early_in_winners"]
            extra.append({"name": "Rano u pobjednicima", "reason": "kupio među prvima tokene koji su kasnije narasli",
                          "value": rd.num(e)})
        try:   # 22.12.: the outcomes of the tokens it bought right after bonding (ui/provjeraui); nothing without data
            from ui import provjeraui
            extra += provjeraui.novcanik_redak(addr)
        except Exception as e_:  # noqa: BLE001 - the page never breaks over this row
            print(f"provjera: {type(e_).__name__}: {e_}"[:200])
        if w["labels"]:
            extra.append({"name": "Oznake", "reason": "oznake s popisa loših nikad ne idu na copy listu",
                          "value": ", ".join(labels.wallet_label(x) for x in w["labels"]), "value_tone": "warn"})
        return "Zašto je u registru", (head("Zašto je u registru")
                                       + rd.rows(items, empty=None if extra else "Nema zapisa gdje je viđen.", cls="ms-wrap")
                                       + rd.rows(extra, cls="ms-wrap"))
    # pozicije
    pos, priced = _positions(addr, (w["stats"] or {}).get("mrtvi") or ())
    items = _recent(pos)
    syms = _imena([p["mint"] for p in items])
    op = [p for p in pos.values() if p["status"] == "open"]   # the count and the sum are of every position
    bez = len(pos) - len(items)
    unr = [p["unrealized"] for p in op if p.get("unrealized") is not None]
    sub = (f"{rd.num(len(pos))} {_pl(len(pos), 'pozicija', 'pozicije', 'pozicija')}, od toga {rd.num(len(op))} "
           f"{_pl(len(op), 'otvorena', 'otvorene', 'otvorenih')}"
           + (f", neostvareno {rd.sol(sum(unr), 2, sign=True)}" if unr else ""))
    return "Pozicije", (head("Sve pozicije") + rd.raw(f'<p class="ms-sub">{rd.h(sub)}</p>')
                        + rd.rows([_pos_row(p, syms, priced, now) for p in items], empty="Nema spremljenih tradeova." if not bez else None)
                        + (rd.hint(f"Bez {bez} pozicija na tokenima koji izgledaju namješteno.") if bez else "")
                        + rd.hint("Iz spremljenih tradeova. Otvorene se vrednuju živom cijenom (najviše "
                                  "1 min stara); povrat uključuje i već prodano. Token bez tržišta ostaje "
                                  "bez cijene."))


def _positions(addr, mrtvi=()):
    """({mint: position}, {mint: live SOL price}) with open positions valued at the DexScreener price. mrtvi (the last
    scoring's list, wallets.stats): partly sold, the rest is in a dead token and counts as lost. Only that list says so
    for a partly sold one, not the live price of 0: every page then shows one result (insajderi/rezultat.py)."""
    rows = data.wallet_trades(addr)
    if not rows:
        return {}, {}
    try:
        from wallets import pnl
        pos = pnl.positions(rows)
        prices = {}
        open_ = [m for m, p in pos.items() if p.get("status") == "open"]
        if open_:
            try:
                from wallets import prices as wprices
                prices = wprices.sol_prices(open_)
            except Exception:
                prices = {}
            prices = {m: x for m, x in prices.items() if x or not pos[m]["sells"]}
            prices.update((m, 0.0) for m in open_ if m in mrtvi and pos[m]["sells"])
            if prices:
                pos = pnl.positions(rows, prices)
        return {m: p for m, p in pos.items() if p.get("status") in ("open", "closed")}, prices
    except Exception:
        return {}, {}


# ---------------- tokens ----------------

def tier_html(mint):
    """Where the token stands in the tiered analysis: class, tier reached, T0 verdict, shape of its mcap path."""
    from ui.html import klasab, razinab
    t = data.token_tier(mint)   # 10.11. (audit S2): one row by key, not the whole table
    if not t:
        return ""
    t0 = {"prolaz": badge("T0 prošao", "good"), "pad": badge("T0 pao", "bad"), "nije": badge("izvan skena")}.get(t.get("t0"), "")
    put = ""
    if t.get("put_skokovitost") is not None:
        put = (f" · put do mcapa: brzina {t['put_brzina']:+.2f}/h, skokovitost {t['put_skokovitost']:.0%}, "
               f"zadržavanje {t['put_zadrzavanje']:.0%}")
    # 8.12. (audit, proposal 4): what the analysis cost and which service it ran on is the admin's line only
    return (f"<p>Slojevita analiza: {razinab(t.get('razina'))} {klasab(t.get('klasa'))} {t0} "
            f"<span class=mut>{esc(t.get('t0_razlog') or '')}{esc(put)}</span>"
            f"<span class=\"mut adm-only\"> · potrošeno ~{t.get('credits') or 0} Helius kredita</span></p>")


# 10.11. (Jure: "Ostalo mi se sviđa", prijedlog 4.3, maketa token.html): the token page as a detail page in the calm
# language. Top like Apple Dionice (name and short address left, mcap and 24 h right), the mcap chart with the calls as
# dots (ui/tokenchart), one verdict panel (pouzdanost, the same number as on the list, šansa next to it; one sentence;
# one "Za / Protiv" line), Kupi as a sheet and Kopiraj adresu, the outside sites as words, then Tržište, Tko ga je
# zvao, Smart walleti, Provjera ruga, and "Kako je dobio ocjenu" (full reading, the seven layers, live pulse) one tap
# away. Every number of the old page is still here; nothing is computed differently.

TOKEN_CSS = """<style>
.tkp-back{display:inline-flex;align-items:center;gap:7px;color:var(--acc);font-size:17px;padding:8px 0 0;text-decoration:none}
.tkp-back::before{content:"";width:9px;height:9px;border-left:2px solid var(--acc);border-bottom:2px solid var(--acc);transform:rotate(45deg);margin-left:3px}
.tkp-dh{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;padding:12px 0 0}
.tkp-dh>div{min-width:0}.tkp-dh .ms-h1{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.tkp-r{text-align:right;flex:none}
.tkp-px{font-size:22px;font-weight:700;letter-spacing:-.02em;white-space:nowrap;font-variant-numeric:tabular-nums}
.tkp-s{font-size:15px;color:var(--mut);margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tkp-cp{all:unset;cursor:pointer;color:var(--mut)}.tkp-cp:hover{color:var(--fg)}
.tkp-ci{display:inline-block;width:11px;height:13px;border:1.6px solid currentColor;border-radius:3px;margin:0 2px -2px 6px;box-shadow:2px -2px 0 -.5px #fff,3px -3px 0 0 currentColor}
.tkp-msg{border:1px solid var(--line);border-radius:14px;padding:10px 14px;margin:12px 0 0;font-size:15px}
.tkp-msg.neg{border-color:var(--bad)}
.tkp-v .ms-name{margin-top:2px}.tkp-v .ms-name+p{margin-top:6px}
.tkp-go{margin:12px 0 0;padding:11px 0 0;border-top:1px solid var(--line2);font-size:15px;color:var(--mut);line-height:1.4}
.tkp-go b{color:var(--fg);font-weight:600}
#tkp-popis a{display:inline-flex;align-items:center;min-height:44px;margin-bottom:-8px}#tkp-popis a:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:6px}
.tkp-btns{display:flex;gap:10px;margin:16px 0 0}
.tkp-btn{all:unset;box-sizing:border-box;flex:1;display:block;text-align:center;border-radius:12px;padding:13px 0;font-size:17px;font-weight:600;cursor:pointer}
.tkp-btn.p{background:var(--fg);color:#fff}.tkp-btn.s{background:var(--soft);color:var(--fg)}
.tkp-btn.p[aria-disabled=true]{background:var(--line2)}
.tkp-links{font-size:15px;color:var(--mut);margin:12px 0 0;line-height:1.6}.tkp-links a{color:var(--acc);text-decoration:none}
.tkp-chg{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid var(--line);border-radius:14px;margin:12px 0 0;overflow:hidden}
.tkp-chg div{padding:9px 0;text-align:center}.tkp-chg div+div{border-left:1px solid var(--line)}
.tkp-chg span{display:block;font-size:13px;color:var(--mut)}.tkp-chg b{font-size:17px;font-weight:600;font-variant-numeric:tabular-nums}
.tkp-kv{display:grid;grid-template-columns:1fr 1fr;column-gap:24px;margin:4px 0 0}
.tkp-kv div{padding:11px 0;border-bottom:1px solid var(--line);min-width:0}
.tkp-kv span{display:block;font-size:13px;color:var(--mut)}.tkp-kv b{font-size:17px;font-weight:600;font-variant-numeric:tabular-nums}
.tkp .pos{color:var(--good-t,#15803d)}.tkp .neg{color:var(--bad)}
.tkp-h2s{font-size:15px;font-weight:400;letter-spacing:0;color:var(--mut)}
.tkp-state{font-size:15px;color:var(--mut);margin:8px 0 2px}
.tkp-chk{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:46px;border-bottom:1px solid var(--line);font-size:17px}
.tkp-chk:last-child{border-bottom:0}.tkp-chk span{font-size:15px;color:var(--mut);text-align:right}
.tkp-chk span.warn{color:var(--warn-t,#b45309)}.tkp-chk span.bad{color:var(--bad)}
.tkp-d>summary{list-style:none;cursor:pointer}.tkp-d>summary::-webkit-details-marker{display:none}
.tkp-d[open]>summary .ms-chev{transform:rotate(135deg)}
.tkp-d>.tkp-in{padding:4px 0 18px;font-size:15px;line-height:1.5}
.tkp-d:not(:last-child)>summary.ms-row{border-bottom:1px solid var(--line)}
.tkp-list{list-style:none;margin:6px 0;padding:0}.tkp-list li{padding:3px 0}
.tkp-all{margin:6px 0 0}.tkp-all>summary{font-size:15px;color:var(--acc)}
.tkp-g2>section>.ms-h2:first-child{margin-top:40px}
@media(min-width:900px){
 .tkp-g2{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);column-gap:44px;align-items:start}
 .tkp-g2.a .ms-panel{margin-top:16px}
 .tkp-kv{grid-template-columns:1fr 1fr 1fr}
}
</style>"""

TOKEN_JS = """<script>(()=>{const sh=document.getElementById('qb-sheet');
document.addEventListener('click',e=>{const c=e.target.closest('[data-copy]');if(c){e.preventDefault();const m=c.dataset.copy,
 t=c.querySelector('.tkp-cl')||c,o=t.textContent,done=()=>{t.textContent='Kopirano';setTimeout(()=>t.textContent=o,1500)};
 (navigator.clipboard?navigator.clipboard.writeText(m):Promise.reject()).then(done,()=>prompt('Kopiraj adresu:',m));return}
 const b=e.target.closest('[data-buy]');if(b&&sh&&sh.showModal){e.preventDefault();sh.showModal();return}
 if(sh&&(e.target===sh||e.target.closest('#qb-sheet [data-close]')))sh.close();
 const a=e.target.closest('a[href^="#"]');if(a){const d=document.getElementById(a.getAttribute('href').slice(1));if(d&&d.tagName==='DETAILS')d.open=true}});
const d=location.hash&&document.getElementById(location.hash.slice(1));if(d&&d.tagName==='DETAILS')d.open=true})()</script>"""

DEX_NAME = {"raydium": "Raydium", "pumpswap": "PumpSwap", "meteora": "Meteora", "orca": "Orca", "launchlab": "LaunchLab"}
TOKEN_LINKS = (("DexScreener", "dexscreener.com"), ("Birdeye", "birdeye.so"), ("GMGN", "gmgn.ai"), ("Solscan", "solscan.io"),
               ("X", "x.com"))


def _short_addr(a):
    return f"{a[:4]}…{a[-4:]}" if a and len(a) > 10 else (a or "")


def _price_txt(p):
    """0.000412 -> "0,000412 $" (three significant digits), 1.234 -> "1,23 $"."""
    import math
    from ui.redak import NBSP, num
    try:
        p = float(p)
    except (TypeError, ValueError):
        return None
    if p <= 0:
        return None
    dec = 2 if p >= 1 else max(2, -math.floor(math.log10(p)) + 2)
    return f"{num(p, min(dec, 12))}{NBSP}$"


def _age_txt(ms):
    if not ms:
        return None
    d = time.time() - ms / 1000
    return f"{int(d // 3600)} h" if d < 2 * 86400 else f"{int(d // 86400)} d"


def _starost(mint, view=None, pair=None, now=None):
    """(label, text) of the age row of "Tržište", (label, None) when nothing is known. 25.12.: the row said the age of
    whichever pool the live pair was (1130 d, an hour later 950 d) beside "Dob 1130 dana" of the same page. Now it is
    the token's age: the number of the page's own statistics, else the oldest date the token databases hold; the live
    pair's date only for a token none of them knows, and then it is called what it is, the pool's age."""
    now = now or time.time()
    m = ((((view or {}).get("pd") or (None, None, {}))[2] or {}).get("m") or {})
    if m.get("age_d") is not None:
        d = float(m["age_d"])
        return "Starost", f"{int(d * 24)} h" if d < 2 else f"{int(d)} d"
    ts = []
    try:
        from ui import midcaplist
        p = midcaplist.paths()
        for db, sql in (("midcap", "SELECT created_ts FROM tokens WHERE mint=?"),
                        ("kol", "SELECT created_ts FROM tokens WHERE token=?")):
            ts += [r["created_ts"] for r in (data.q(p[db], sql, (mint,)) if p.get(db) else ()) if r.get("created_ts")]
    except Exception:  # noqa: BLE001 - the row then falls back to the pool's date
        pass
    ts = [t for t in ts if 0 < t <= now]
    if ts:
        return "Starost", _age_txt(min(ts) * 1000)
    return "Starost poola", _age_txt((pair or {}).get("pairCreatedAt"))


def starost_tokena(mint, view=None, pair=None):
    """_starost() for a caller outside the token page (ui/narrative, ui/evidence): without the page's view it is read
    here, so the pop-up, the full reading and the page print one age."""
    if view is None:
        try:
            from ui import tokenstranica
            view = tokenstranica.app_view(mint, pair)
        except Exception as e:  # noqa: BLE001 - the databases' dates are left
            print(f"token view: {type(e).__name__}: {e}"[:200])
    return _starost(mint, view, pair)


def _token_status(mint):
    """The token's hype/tokenstatus row by its key (the page used to read the whole table for one row)."""
    rows = data.q(data.HYPE_DB, "SELECT * FROM token_status WHERE token=?", (mint,))
    return rows[0] if rows else None


def _zone_mcap0(mint, now):
    """mcap at the moment today's suggestion (Pregled) showed this token, or None (prijedlog_log, by key)."""
    rows = data.q(data.HYPE_DB, "SELECT mcap0 FROM prijedlog_log WHERE token=? AND ts>=? ORDER BY ts DESC LIMIT 1",
                  (mint, int(now - 86400)))
    return rows[0]["mcap0"] if rows and rows[0].get("mcap0") else None


def _token_links(mint, url=None, dead=False):
    from ui.html import EXT_SITES
    from urllib.parse import quote as _q
    mk = {dom: f for _, dom, f in EXT_SITES}
    out = []
    for name, dom in TOKEN_LINKS:
        href = url if (dom == "dexscreener.com" and url and not dead) else (
            f"https://dexscreener.com/search?q={_q(mint)}" if dom == "dexscreener.com" and dead else mk[dom](_q(mint)))
        out.append(f'<a href="{esc(href)}" target=_blank rel=noopener>{esc(name)}</a>')
    return " · ".join(out)


# 25.12. (vlasnik: zaključak prvo): the token page's own sentences (ui/zakljucci), all from numbers the page already holds

def _trajanje(d):
    """An age in days as words in both languages."""
    from ui import zakljucci as Z
    d = int(d)
    if d < 60:
        return f"{d} {Z.mnozina(d, 'dan', 'dana', 'dana')}", f"{d} day{'' if d == 1 else 's'}"
    if d < 730:
        n = d // 30
        return f"{n} {Z.mnozina(n, 'mjesec', 'mjeseca', 'mjeseci')}", f"{n} months"
    n = d // 365
    return f"{n} {Z.mnozina(n, 'godinu', 'godine', 'godina')}", f"{n} years"


def recenica_token(sym, m):
    """How long it exists and where its value stands against its top. m: the page snapshot's metrics; None without both."""
    from ui import zakljucci as Z
    age, dd = (m or {}).get("age_d"), (m or {}).get("dd_ath")
    if age is None or dd is None or age < 1:
        return None
    y = Z.od100(max(0.0, -dd))
    a = _trajanje(age)
    if m.get("age_min"):        # the oldest date we know is only a lower bound
        a = "barem " + a[0], "at least " + a[1]
    # the top of the candles we hold is the token's top only when they cover its whole life (the first fill is 180 days)
    n = int(m.get("days_history") or 0)
    if m.get("age_min") or n + 2 < age:
        if n < 2:
            return None
        if y < 5:
            return Z.S("token_vrh_dio", "{t} postoji {a} i sada je blizu najviše cijene u zadnjih {n} {d}.", "{t} has existed for {a} "
                       "and is now close to its highest price of the last {n} days.", t=sym, a=a, n=n, d=(Z.mnozina(n, "dan", "dana", "dana"), ""))
        return Z.S("token_od_vrha_dio", "{t} postoji {a} i sada vrijedi {y} % manje nego na najvišoj cijeni u zadnjih {n} {d}.",
                   "{t} has existed for {a} and is worth {y}% less than at its highest price of the last {n} days.", t=sym, a=a, y=y, n=n,
                   d=(Z.mnozina(n, "dan", "dana", "dana"), ""))
    if y < 5:
        return Z.S("token_vrh", "{t} postoji {a} i sada je blizu svog vrha.", "{t} has existed for {a} and is now close to its top.",
                   t=sym, a=a)
    return Z.S("token_od_vrha", "{t} postoji {a} i sada vrijedi {y} % manje nego na vrhu.",
               "{t} has existed for {a} and is worth {y}% less than at its top.", t=sym, a=a, y=y)


def recenica_24h(ch):
    """The strip of price changes in words (DexScreener's h24 and h1, in percent)."""
    from ui import zakljucci as Z
    try:
        d, h = float(ch["h24"]), float(ch["h1"])
    except (KeyError, TypeError, ValueError):
        return None
    if max(abs(d), abs(h)) > 10_000:      # a wrong price, never a market move (ui/midcaplist.PCT_KVAR)
        return None
    z = ("raste", "it rises") if h >= .5 else ("pada", "it falls") if h <= -.5 else ("jedva se miče", "it barely moves")
    if abs(d) < 1:
        return Z.S("sat_ravno", "U 24 sata cijena se jedva pomaknula; zadnji sat {z}.",
                   "The price barely moved in 24 hours; in the last hour {z}.", z=z)
    x = Z.broj(abs(d), 1 if abs(d) < 10 else 0)
    return Z.S("sat", "U 24 sata {v} je {x} %; zadnji sat {z}.", "{v} {x}% in 24 hours; in the last hour {z}.",
               v=("porastao" if d > 0 else "pao", "Up" if d > 0 else "Down"), x=x, z=z)


def recenica_pozivi(cs):
    """What usually followed a call of this token. cs: the page data's call statistics ({"n", "med24"}); None without a call."""
    from ui import zakljucci as Z
    n, x = int((cs or {}).get("n") or 0), (cs or {}).get("med24")
    if not n:
        return None
    if n < Z.MIN_N or x is None:
        return Z.S("pozivi_malo", "Zabilježili smo {n} {p}, premalo za zaključak.", "We recorded {n} call{q}, too few for a conclusion.",
                   n=n, p=(Z.mnozina(n, "poziv", "poziva", "poziva"), ""), q=("", "" if n == 1 else "s"))
    if abs(x) < .01:
        return Z.S("pozivi_ravno", "Nakon {n} poziva cijena je dan kasnije obično bila otprilike ista.",
                   "After {n} calls the price was usually about the same a day later.", n=n)
    return Z.S("pozivi", "Nakon {n} poziva cijena je dan kasnije obično bila oko {x} % {v}. Ne znamo je li to od poziva.",
               "After {n} calls the price was usually about {x}% {v} a day later. We do not know if the calls caused it.", n=n,
               x=max(1, round(100 * abs(x))), v=("viša" if x > 0 else "niža", "higher" if x > 0 else "lower"))


def recenica_provjera(sym, state):
    """The rug check in a sentence, for a token that passed it; a warning or a failure already is one (its own line)."""
    from ui import zakljucci as Z
    if not state or state[0] != "good":
        return None
    return Z.S("provjera_prosla", "{t} je prošao provjeru. To ne znači da cijena neće pasti.",
               "{t} passed the check. That does not mean the price will not fall.", t=sym)


def _market_html(pair, st, top, rug, det, pl, url, view=None, mint=""):
    """Tržište (like DexScreener): 5 min, 1 h, 6 h, 24 h in one strip, then price, liquidity, volume, buys / sells,
    holders, top 10, age and where it trades. Live pair first (DexScreener, 60 s cache), then what the bases know.
    view (8.12., zapis/): ui/tokenstranica.app_view of a token with a stored record: its ONE liquidity and ONE holder
    count, each named by what it covers, the same ones the token-page block further down prints."""
    from ui import redak as R
    b = [R.section("Tržište", "DexScreener" if url else None, url)]
    ch = (pair or {}).get("priceChange") or {}
    from ui import zakljucci as Z
    b.append(R.raw(Z.tekst(recenica_24h(ch) if pair else None)))
    if pair and any(ch.get(k) is not None for k in ("m5", "h1", "h6", "h24")):
        b.append('<div class="tkp-chg">' + "".join(
            f'<div><span>{lab}</span><b class="{R.tone(ch.get(k))}">{esc(R.pct(ch.get(k)))}</b></div>'
            for k, lab in (("m5", "5 min"), ("h1", "1 h"), ("h6", "6 h"), ("h24", "24 h"))) + "</div>")
    last = pl[-1] if pl else {}
    tx = ((pair or {}).get("txns") or {}).get("h1") or {}
    rc = (top or {}).get("rc") or {}
    pf = (det or {}).get("pumpfun") or {}
    holders = rc.get("holders") or next((x["holders"] for x in reversed(pl or []) if x.get("holders")), None) or pf.get("holders")
    t10 = rc.get("top10")
    if t10 is None:
        t10 = (rug or {}).get("top10_pct")
    if t10 is None and pf.get("top10HoldersPercent") is not None:
        v = pf["top10HoldersPercent"]
        t10 = v / 100 if v > 100 else v
    dex = (pair or {}).get("dexId") or (st or {}).get("dex_id")
    liq_row = ("Likvidnost", R.usd(((pair or {}).get("liquidity") or {}).get("usd") or (st or {}).get("liq") or None))
    hold_row = ("Holderi", R.num(holders) if holders else None)
    pad = ""
    nw, hi = (view or {}).get("nw"), (view or {}).get("hi") or {}
    if nw:
        try:
            from ui import tokenstranica as _ts
            lt = _ts.L["hr"]
            if nw.get("liq") is not None:
                liq_row = (lt["card_liq"][nw["liq_kind"]], R.usd(nw["liq"]))
            if hi.get("n"):
                hold_row = (_ts.bez_izvora(lt["hold_kind"][hi["kind"]]), R.num(hi["n"]))
            pad = _ts.pad_note(nw, hi, "hr", text=True, only=("liq", "holders"))   # what this block prints
        except Exception as e:  # noqa: BLE001 - the block then prints what it always did
            print(f"token view: {type(e).__name__}: {e}"[:200])
    kv = [("Cijena", _price_txt((pair or {}).get("priceUsd") or (st or {}).get("price"))),
          liq_row,
          ("Volumen 1 h", R.usd(((pair or {}).get("volume") or {}).get("h1") or last.get("vol_h1") or None)),
          ("Kupnje / prodaje 1 h", f'{R.num(tx.get("buys"))} / {R.num(tx.get("sells"))}' if tx else
           (f'{R.num(last.get("buys_h1"))} / {R.num(last.get("sells_h1"))}' if last.get("buys_h1") is not None else None)),
          hold_row,
          ("Top 10 holdera", R.pct(t10, sign=False) if t10 is not None else None),
          _starost(mint, view, pair),
          ("Bondan", None if not dex else ("ne, još na krivulji" if dex == "pumpfun" else f"da, {DEX_NAME.get(dex, dex)}"))]
    kv = [(k, v) for k, v in kv if v and v != R.DASH and v != "– / –"]
    if kv:
        b.append('<div class="tkp-kv">' + "".join(f"<div><span>{esc(k)}</span><b>{esc(v)}</b></div>" for k, v in kv) + "</div>")
    if pad:
        b.append(R.hint(pad))
    if st and not st.get("has_pair"):
        # 26.12.: a volume in the last 24 h and "no longer trades" never stand together; the figure is the fully diluted
        # value: named so, never "vrijednost"
        # the check is not repeated any more (run_sched.RETIRED): its date stands next to the figures
        vol, kad = st.get("gt_vol24") or 0, st.get("gt_checked_ts")
        kad = f" (stanje {time.strftime('%d.%m.%Y.', time.gmtime(kad))})" if kad else ""
        fdv = f"Potpuno razrijeđena vrijednost (FDV) {R.usd(st['gt_fdv'])}" if st.get("gt_fdv") else ""
        b.append(R.hint((f"{fdv}, promet 24 h {R.usd(vol)}{kad}." if fdv else f"Promet 24 h {R.usd(vol)}{kad}.") if vol > 0 else
                        "Za ovaj token više nema trgovanja." + (f" {fdv}{kad}." if fdv else "")))
    elif not kv:
        b.append(R.hint("Tržišni podaci za ovaj token trenutno nisu dostupni."))
    s = (top or {}).get("state") or {}
    if s.get("advice"):
        lab = (s.get("label") or "").split(" ", 1)[-1] if s.get("label") else ""
        b.append(R.hint(f"{lab}: {s['advice']}" if lab else s["advice"]))
    return "".join(b)


def _callers_html(mint, mcap_now, now, cs_=None):
    """Tko ga je zvao: the four newest first calls with the one influencer verdict (ui/kolsummary), the mcap at the
    call and the rise since; "Svih N" opens the full table of posts and KOL wallet trades (ui/kol.token_section)."""
    import json
    from ui import redak as R
    from ui import tokenchart
    cs = [c for c in tokenchart.calls(mint) if not str(c[1]).startswith("tg:")]   # 19.11.: Telegram not listed
    try:
        from ui import kol as _kol
        full = _kol.token_section(mint)
    except Exception:  # noqa: BLE001
        full = ""
    from ui import zakljucci as Z
    head = (R.section("Tko ga je zvao", f"Svih {len(cs)}" if len(cs) > 4 or (full and cs) else None, "#pozivi")
            + R.raw(Z.tekst(recenica_pozivi(cs_) if cs else None)))
    if not cs:
        from ui import xsvjeze
        od = None if xsvjeze.za_sada("influenceri", now) else xsvjeze.stanje("influenceri", now)["objava"]
        return head + R.hint(R.raw("Ne znamo je li ga tko objavio: zadnje objave su od " + xsvjeze.datum(od)) if od else
                             "Nitko od praćenih računa ga nije objavio.") + (
            f'<details class="tkp-all" id="pozivi"><summary>Kupnje KOL novčanika</summary>{full}</details>' if full else "")
    show = sorted(cs, key=lambda c: -c[0])[:4]
    first = cs[0][0]
    rug = {}
    try:
        from kol import store
        hs = [c[1] for c in show]
        for r in data.q(store.DB, f"SELECT handle, stats FROM kols WHERE handle IN ({','.join('?' * len(hs))})", hs):
            rug[r["handle"]] = (json.loads(r["stats"] or "{}") or {}).get("rug_rate")
    except Exception:  # noqa: BLE001
        pass
    from ui import kolsummary
    items = []
    for ts_, hnd, m0 in show:
        v = kolsummary.kol_verdict(hnd)
        rr = rug.get(hnd)
        when = ("prvi, " if ts_ == first else "") + R.ago(ts_, now)
        if rr is not None and rr >= 0.3:
            reason = R.cat(R.raw(f'<span class="ms-warn">{esc(R.pct(rr, sign=False, frac=True))} rugova</span>'), " · ", when)
        else:
            reason = R.cat(R.dot(v["dot"]) if v.get("dot") else "", v["word"], " · ", when)
        growth = (mcap_now / m0 - 1) * 100 if (mcap_now and m0) else None
        name = "@" + hnd
        items.append(R.row(name, reason=reason, value=R.usd(m0) if m0 else R.DASH,
                           sub=R.pct(growth) if growth is not None else None, sub_tone=R.tone(growth), href=f"/kol/{hnd}"))
    return (head + R.rows(items) + R.hint("Desno: mcap kod poziva i koliko je od tada narastao.")
            + (f'<details class="tkp-all" id="pozivi"><summary>Svi pozivi i kupnje KOL novčanika</summary>{full}</details>'
               if full else ""))


def _smart_html(mint, det, now, sym=None):
    """Novčanici koje pratimo: what they did on this token (ui/tokenstranica.novcanici_html: counts and one or two
    sentences, both languages, nothing when there is no data), then who of the registry bought it (good roles only),
    how much, and whether it still holds (app only: addresses and wallet pages are for logged-in users)."""
    from ui import redak as R
    try:   # 8.12. (prijedlog 8): the same block as the public page, fresh (no 24 h delay)
        from ui import tokenstranica as _tsn
        blok = _tsn.novcanici_html(mint, "hr", app=True, sym=sym)
    except Exception as e:  # noqa: BLE001 - the page never breaks over the wallets
        print(f"novcanici: {type(e).__name__}: {e}"[:200])
        blok = ""
    sg = [x for x in data.sightings(token=mint) if x.get("role") in ("early_buyer", "smart", "top_trader", "holder", "manual")]
    seen, rows = set(), []
    for x in sg:
        if x["wallet"] not in seen:
            seen.add(x["wallet"])
            rows.append(x)
    n_sm = len((det or {}).get("smart_buyers") or [])
    sub = f"{n_sm} među prvima" if n_sm else (f"{len(rows)} iz registra" if rows else "")
    head = f'<h2 class="ms-h2"><span>Novčanici koje pratimo</span><span class="tkp-h2s">{esc(sub)}</span></h2>' + blok
    from ui import skokpodaci   # 25.12.: the way down to who bought before the jump (ui/skoktoken.py)
    dolje = ('<p class="ms-hint"><a class="ms-acc" href="#prije-skoka" style="text-decoration:none">Tko je kupio prije skoka →</a></p>' if skokpodaci.ima(mint, now) else "")
    if not rows:   # with the block above, "nijedan" would contradict its counts (another source): the block alone
        return head + ("" if blok else R.hint("Nismo zabilježili nijednu kupnju tih novčanika na ovom tokenu.")) + dolje
    rows = sorted(rows, key=lambda x: -(x.get("sol_in") or 0))[:5]
    ws = [x["wallet"] for x in rows]
    proven = set()
    try:
        from wallets import dokazani
        proven = {r["wallet"] for r in dokazani.latest()}
    except Exception:  # noqa: BLE001
        pass
    rank = data.copy_rank("wallet")   # 11.11.: the copy ranking's Ocjena (wallets/rang.py), not copy_score
    items = []
    for x in rows:
        w = x["wallet"]
        tr = data.q(data.WALLET_DB, "SELECT tokens, kind FROM wallet_trades WHERE wallet=? AND mint=?", (w, mint))
        bought = sum(t["tokens"] or 0 for t in tr if t["kind"] == "buy")
        sold = sum(t["tokens"] or 0 for t in tr if t["kind"] == "sell")
        if bought and sold:
            f = min(1.0, sold / bought)
            hold = "prodao sve" if f >= 0.95 else "prodao pola" if 0.4 <= f <= 0.6 else f"prodao {R.pct(f, sign=False, frac=True)}"
        elif bought:
            hold = "još drži"
        else:
            hold = None
        cs_ = (rank.get(w) or {}).get("score")
        if w in proven:
            what = R.cat(R.dot("good"), "u plusu i na novijima")
        elif cs_:
            what = f"ocjena {R.num(cs_)}"
        else:
            what = ROLE.get(x["role"], (x["role"],))[0]
        items.append(R.row(_short_addr(w), reason=R.cat(what, " · ", R.ago(x.get("ts"), now)),
                           value=R.sol(x.get("sol_in"), 2) if x.get("sol_in") else None, sub=hold, href=f"/wallet/{w}"))
    return head + R.rows(items) + dolje


def _rug_html(top, rug, now, nezdrav=False, sym=None):
    """Provjera ruga: the fresh check of a recommended token (topcheck) or else the newest rug filter report. nezdrav:
    the page opens with the health rule's warning, so a passed check is not praised here; the text says what it is blind to."""
    from ui import redak as R, topcheckui
    state, rows = topcheckui.check_state(top), topcheckui.check_rows(top)
    if not rows:
        state, rows = topcheckui.rug_state(rug), topcheckui.rug_rows(rug)
    when = R.ago(state[2], now) if state and state[2] else ""
    # 8.12. (USKLADI-RUG): an anchor for /provjera-ruga's list, plain words, and the way to the measured accuracy
    head = (f'<h2 class="ms-h2" id="provjera-ruga"><span>Provjera ruga</span><span class="tkp-h2s">{esc(when)}</span>'
            '</h2>')
    # its own block under the state and accuracy lines: their translation keys (ui/i18n) stay as they are
    more = ('<p style="margin:4px 0 0;font-size:13px"><a href="/provjera-ruga" style="color:var(--acc);'
            'text-decoration:none">Koliko je provjera točna →</a></p>')
    if not state:
        return head + R.hint("Ovaj token još nema punu provjeru ruga: radimo je za tokene koji uđu među kandidate za "
                             "kupnju.") + more
    lines = "".join(f'<div class="tkp-chk">{esc(k)}<span class="{kind or ""}">{esc(v)}</span></div>' for k, v, kind in rows)
    if nezdrav and state[0] == "good":
        from ui.tokenstranica import ZDR_PROVJERE
        return head + "".join(f'<p class="ms-hint tkx-{j}" lang={j} translate=no>{t}</p>' for j, t in ZDR_PROVJERE.items()) + more + lines
    acc = ""
    try:   # 27.11. (tocnost/): the accuracy of the verdict this section shows (topcheck, else the rug filter's)
        from ui import tocnost as _toc
        if top and top.get("verdict") and topcheckui.check_rows(top):
            if top["verdict"] == "nepoznato":
                raise ValueError("bez presude")
            _toc.log("topcheck", [(top.get("token") or (rug or {}).get("mint"), top["verdict"], None, top.get("mcap"))], now)
            acc = _toc.CSS + _toc.line("topcheck", top["verdict"], "Ova provjera")
        elif rug and rug.get("verdict"):
            acc = _toc.CSS + _toc.line("rug", rug["verdict"], "Ova provjera")
    except Exception:  # noqa: BLE001 - the section stays up without it
        acc = ""
    from ui import zakljucci as Z
    return (head + Z.tekst(recenica_provjera(sym, state) if sym else None)
            + f'<div class="tkp-state">{R.dot(state[0], state[1])}{acc}</div>{more}' + lines)


def _sum_row(title, sub=None, value=None):
    """A row that opens what is under it (<summary> in the ms-row look)."""
    return (f'<summary class="ms-row"><div class="ms-m"><div class="ms-t">{esc(title)}</div>'
            + (f'<div class="ms-s">{esc(sub)}</div>' if sub else "") + "</div>"
            + (f'<div class="ms-e"><div class="ms-v mut" style="font-weight:400">{esc(value)}</div></div>' if value else "")
            + '<span class="ms-chev" aria-hidden="true"></span></summary>')


def buy_line(paused=None):
    """The purchase line under "Kupi" (19.11.: state-driven; Natjecanje is gone, so the only buy left is the owner's
    manual one on the Autopilot; adm-only, removed from everybody else's copy). While automatic real-money buying is
    paused (ui/pauza, trade.db pravi_novac_pauza) the line says so."""
    if paused is None:
        from ui import pauza
        paused = pauza.on()
    if paused:
        return ('<span class="adm-only">Kupnja: samo ručno na Autopilotu. Automatske kupnje pravim novcem su '
                'pauzirane.</span>')
    return '<span class="adm-only">Kupnja: ručno na Autopilotu (pravi novac).</span>'


def _upz_mjesto(mint, now):
    """21.12. (upozorenja): the placeholder of the alert button (ui/upozorenja.mjesto); never breaks the page."""
    try:
        from ui import upozorenja as _upz
        return _upz.mjesto(mint, now)
    except Exception as e:  # noqa: BLE001
        print(f"upozorenja: {type(e).__name__}: {e}"[:200])
        return ""


ZDR_T = {"hr": ("Oprez", "Trgovanje izgleda namješteno", "Nije prošao provjeru",
                "Zato ga ne prikazujemo na popisima. Ovo je ono što smo vidjeli, a ne presuda o tokenu.",
                "Još nije provjeren", "Prvo gledamo tko trguje tokenom i tko ga drži. Dok to ne vidimo, ne "
                 "prikazujemo ga među tokenima ni na Pregledu.", "Još nije prošao provjeru", "Zasad ga ne prikazujemo "
                 "među tokenima ni na Pregledu. Ovo je ono što "
                 "smo vidjeli, a ne presuda o tokenu.", "Pratimo", "Trenutno nije na popisima",
                 "Pratimo ga dalje i vraća se sam kad se to promijeni."),
         "en": ("Caution", "The trading looks staged", "It did not pass our check",
                "That is why it is not on our lists. This is what we saw, not a verdict on the token.",
                "Not checked yet", "First we look at who trades the token and who holds it. Until we see that, we do not "
                 "show it among the tokens or on the Overview.", "It has not passed our check yet", "For now we do not show "
                 "it among the tokens or on the Overview. This is what we saw, not a verdict on the token.", "Tracked", "Not on the lists right now",
                 "We keep following it, and it returns by itself when that changes.")}


def zdravlje_panel(z, prvo=""):
    """23.12. (vlasnik: only checked, healthy tokens): the first panel of a token the health rule found unhealthy, or has
    not checked yet: what we saw, in words, in both languages (CSS shows one). "" for any other token. prvo: a stronger
    warning (a rug, a failed safety check) that stays the first line of the panel."""
    from kvaliteta import zdravlje as Z
    if not z or z.get("ishod") not in (Z.NEZDRAV, Z.NEPROVJEREN):
        return ""
    lose, out = z["ishod"] == Z.NEZDRAV, []
    for j in ("hr", "en"):
        t = ZDR_T[j]
        if lose:
            r = (f'<div class="ms-lbl">{R_dot("bad")}{t[0]}</div><div class="ms-name">'
                 f'{t[1] if z.get("kod") == Z.NAMJESTENO else t[2]}</div><ul class="tkp-zd">'
                 + "".join(f"<li>{esc(x)}</li>" for x in Z.recenice(z, j)) + f"</ul><p>{t[3]}</p>")
        elif z.get("znakovi"):   # one fact that is not enough to call it unhealthy, and too much to show it
            r = (f'<div class="ms-lbl">{R_dot("warn")}{t[0]}</div><div class="ms-name">{t[6]}</div><ul class="tkp-zd">'
                 + "".join(f"<li>{esc(x)}</li>" for x in Z.recenice(z, j)) + f"</ul><p>{t[7]}</p>")
        else:
            r = f'<div class="ms-lbl">{R_dot("warn")}{t[0]}</div><div class="ms-name">{t[4]}</div><p>{t[5]}</p>'
        out.append(f"<div class=tkx-{j} lang={j} translate=no>{r}</div>")
    return ('<style>.tkp-zd{margin:8px 0 0;padding-left:20px;font-size:17px;line-height:1.45}.tkp-zd li{margin:4px 0}'
            '</style><div class="ms-panel ms-verdict tkp-v" role=note id=tkp-oprez>'
            + (f'<p class="tkp-rug"><b>{esc(prvo)}</b></p>' if prvo else "") + "".join(out) + "</div>")


def vrata_panel(st):
    """A member the quality gate keeps off the lists: the reason in words, in both languages, never "on our list"."""
    return ('<div class="ms-panel ms-verdict tkp-v" id=tkp-vrata>' + "".join(
        f'<div class=tkx-{j} lang={j} translate=no><div class="ms-lbl">{ZDR_T[j][8]}</div><div class="ms-name">{ZDR_T[j][9]}'
        f'</div><p>{esc(st[j])} {ZDR_T[j][10]}</p></div>' for j in ("hr", "en")) + "</div>")


# 28.12.: the token on the list of 20 (kvaliteta/top20.py), or since when and why it is no longer there
POP_T = {
    "hr": dict(lbl="Popis Top 20", mj="{m}. mjesto od {n}", u="Jedan je od {n} Solana meme coina s najviše stvarnog prometa i vrijednosti. Ovo nije savjet za kupnju.",
               bio="Više nije među {n} koje pratimo, od {d}", nije="Nije među {n} koje pratimo", blizu="Blizu je popisa, ali dvadeset ih je ispred njega.",
               ceka="Blizu je popisa. Ulazi ako tako ostane tjedan dana.", promet="Uobičajen dnevni promet na svim burzama zajedno: {v}.",
               solana="Ostali brojevi o prometu na ovoj stranici broje samo Solanu, pa su manji.",
               dalje="Brojke i dalje osvježavamo, a na popis se vraća sam ako se oporavi.", mlad="Na popis može ući kad se bude trgovao dovoljno dugo.", a="Cijeli popis"),
    "en": dict(lbl="Top 20 list", mj="Place {m} of {n}", u="It is one of the {n} Solana memecoins with the most real trading and value. This is not advice to buy.",
               bio="No longer among the {n} we follow, since {d}", nije="Not among the {n} we follow", blizu="Close to the list, but twenty are ahead of it.",
               ceka="Close to the list. It comes in if it stays so for a week.", promet="Usual daily trading on all exchanges together: {v}.",
               solana="The other trading numbers on this page count only Solana, so they are smaller.",
               dalje="We still update its numbers, and it comes back by itself if it recovers.", mlad="It can come in once it has traded long enough.", a="The whole list"),
}


def popis_panel(sve, mint, osvjezava, skriva=None, uz=False):
    """The first panel of the page, both languages (CSS shows one). sve: kvaliteta/top20.mjesta(); osvjezava: do we still read its numbers; skriva: what the
    quality gate says of a token it hides now ({"hr", "en"}); uz: one paragraph under the verdict of a token the older analysis knows."""
    from kvaliteta import top20
    from ui import makrosit
    from ui.i18n import figures
    from ui.tokens import datum
    r, n, out, izvor = sve.get(mint) or {}, len(top20.popis(sve=sve)), "", ""
    for i, j in enumerate(("hr", "en")):
        t = POP_T[j]
        if r.get("status") == top20.U20:
            glava, tekst = t["mj"].format(m=r["mjesto"], n=n), [t["u"].format(n=n)]
        else:
            bio = r.get("od")
            glava = t["bio"].format(n=n, d=datum(bio)[i]) if bio else t["nije"].format(n=n)
            tekst = [skriva[j] if skriva else t["blizu" if n >= top20.MJESTA else "ceka"] if r.get("status") == top20.KLUPA else top20.razlog(r.get("kod"), j)]
            if r.get("kod") == top20.MLAD:
                tekst.append(t["mlad"])
            elif bio and osvjezava and r.get("kod") not in (top20.PRESELIO, top20.SUMNJIV, top20.BEZ):      # those have no numbers of it we would stand behind
                tekst.append(t["dalje"])
        if r.get("promet") and r["status"] != top20.VAN and not (skriva or uz):      # the chart of the page draws the volume of one pool
            v = rd.usd(r["promet"])
            tekst.append(f"{t['promet'].format(v=figures(v) if i else v)} {t['solana']}")
            izvor = makrosit.cg_credit("hr")
        tekst = [esc(x) for x in (*tekst, (r.get("oprez") or ("", ""))[i]) if x]
        out += (f'<p class="ms-hint tkx-{j}" lang={j} translate=no>{t["lbl"]}: {glava}{"" if glava.endswith(".") else "."} {" ".join(tekst)}</p>' if uz else
                f'<div class=tkx-{j} lang={j} translate=no><div class="ms-lbl">{t["lbl"]}</div><div class="ms-name">{glava}</div>'
                + "".join(f"<p>{x}</p>" for x in tekst) + f'<p><a href="/tokens">{t["a"]}</a></p></div>')
    return out if uz else f'<div class="ms-panel ms-verdict tkp-v" id=tkp-popis>{out}</div>{izvor}'


def R_dot(kind):
    from ui import redak as R
    return R.dot(kind)


def token(mint, qs):
    from ui import redak as R
    try:   # 25.11. (pumptokeni/own.py): our own pump.fun launch is never shown as a token to follow or buy
        from pumptokeni import own
        if own.is_own(mint):
            return "Vlastiti token pokusa", ("<h1>Vlastiti token pokusa</h1><div class=card><p>Ovaj token je lansirao naš "
                                             "pokus. Alat ga ne prikazuje, ne kupuje i ne prodaje (samotrgovanje je "
                                             "zabranjeno).</p></div>")
    except Exception:  # noqa: BLE001
        pass
    now = time.time()
    ev = data.event_tokens(mint)
    sigs = data.hype_signals("token=?", (mint,), "ts DESC")
    rugs = data.rug_reports(mint)
    from ui import evidence, quickbuy, tokenchart
    from ui.tokens import SHEET_CSS
    dsym, dlist = quickbuy.dugo_info(mint)
    try:   # 7.11.: the exact pair page, or "no pair any more" (hype/tokenstatus)
        st = _token_status(mint)
    except Exception:  # noqa: BLE001
        st = None
    pair = evidence.live_pair(mint)
    rug = rugs[0] if rugs else None
    sym = (ev[0]["symbol"] if ev else None) or (sigs[0]["symbol"] if sigs else None) or (rug["symbol"] if rug else None) \
        or ((pair or {}).get("baseToken") or {}).get("symbol") or dsym
    name = ((pair or {}).get("baseToken") or {}).get("name") or ((rug or {}).get("data") or {}).get("name") \
        or (sigs[0].get("name") if sigs else None)
    url = (ev[0]["url"] if ev else None) or (sigs[0]["url"] if sigs else None)
    if st and st.get("has_pair") and st.get("pair_url"):
        url = st["pair_url"]
    url = (pair or {}).get("url") or url
    dead = bool(st) and not st.get("has_pair") and not pair
    analysed = bool(ev or sigs or rugs)
    from veliki import dodatni
    nas = dodatni.ima(mint)   # 28.12.: one of the few tokens only the app reads; the collector does not hold it
    try:   # 19.11.: tracked = held by the midcap collector (ui/midcaplist); its market cap when nothing fresher is known
        from ui import midcaplist
        mput = {**midcaplist.paths(), "midcap": dodatni.db_path()} if nas else None
        mci = midcaplist.mcap_now([mint], now, mput).get(mint)
    except Exception:  # noqa: BLE001
        mci = mput = None
    tracked = bool(mci and mci[1]) and not nas
    if not sym or not name:   # 19.11.: a tracked midcap without hype / rug rows still has its symbol and name
        try:
            msym, mname = midcaplist.info(mint, mput)
        except Exception:  # noqa: BLE001
            msym, mname = None, None
        sym, name = sym or msym, name or mname
    from kvaliteta import top20
    lista = top20.mjesta(now=now)
    sym = sym or (lista.get(mint) or {}).get("simbol")      # the list knows it before anything has read the token

    locked = why_bad = rec_note = None
    top = None
    if analysed:
        from rugfilter import archive, collapse
        arch = archive.get(mint, data.HYPE_DB)
        col = None if arch else collapse.check(collapse.peaks(data.HYPE_DB, [mint]).get(mint))
        if arch:
            why_bad = (f'Rugan i izbačen iz praćenja {time.strftime("%d.%m. %H:%M", time.gmtime(arch["archived_ts"]))} UTC: '
                       f'{arch["reason"]} ({archive.KIND_HR.get(arch["kind"], arch["kind"])}); kupnja je zaključana')
        rec = None if arch else archive.recovered(mint, data.HYPE_DB)
        if rec:
            rec_note = (f'Vraćen u praćenje {time.strftime("%d.%m. %H:%M", time.gmtime(rec["recovered_ts"]))} UTC: bio je '
                        f'izbačen kao rug {time.strftime("%d.%m.", time.gmtime(rec["archived_ts"]))} ({rec["reason"] or ""}), '
                        f'a zatim se oporavio na {R.pct(rec["mcap"] / rec["peak_mcap"], sign=False, frac=True)} vrha '
                        f'({R.usd(rec["mcap"])} od {R.usd(rec["peak_mcap"])}).')
        if col:
            why_bad = f'Rugan: {col["text"]}; maknut je s prijedloga i kupnja je zaključana'
        if arch or col:
            locked = "token je rugan"
        from topcheck import store as topstore
        top = topstore.read_all().get(mint)
        if top and top.get("verdict") == "pao" and not locked:
            locked = "token je pao na obaveznoj provjeri sigurnosti"
            why_bad = why_bad or ("Pao na obaveznoj provjeri sigurnosti: " + labels.bez_sluzbe("; ".join(((top.get("safety") or {}).get("fails") or [])[:2])))
        if not why_bad and rug and rug["verdict"] == "ODBAČEN":
            why_bad = "Rug filter ga je odbacio: " + labels.bez_sluzbe("; ".join((rug["data"].get("hard_fails") or ["tvrdi pad"])[:2]))

    sig = sigs[0] if sigs else None
    from ui import confidence, narrative, sansa
    _, det = evidence.details(mint)
    pc = data.paper_candidates(mint)
    cand = pc[0] if pc else None
    cs = evidence.checks(mint, sig, det, rug, ev, cand)
    role = "canonical" if any(e["role"] == "canonical" for e in ev) else None
    mk = (rug["data"].get("market") if rug else None) or {}
    # 25.12.: a chance for a jump is said only from a signal of the last day, never from an old one. 30.12.: nor is anything else the signal saw (a trend on X, who posted it, volume):
    # 16 of the 20 listed memecoins opened with "Umjerena šansa" and "ime je upravo trending na X-u" from a signal of November
    svjez = bool(sig and now - (sig.get("ts") or 0) <= narrative.DAN)
    feats, sada = ((data.js(sig["features"], {}) or {}), det) if svjez else ({}, narrative.trajno(det))
    cargs = (sig["score"] if svjez else None, feats, sada, rug["verdict"] if rug else None, narrative.uloga(ev, now),
             (sig or {}).get("liquidity") or mk.get("liquidity"), (sig or {}).get("mcap") or mk.get("mcap"))
    conf, parts = confidence.score(*cargs)
    keyed = confidence.parts_keyed(*cargs)
    sn, an, pr, pa = sansa.score(conf, cs)
    best = max(ev, key=lambda e: e["score"] or 0) if ev else None
    mcap_now = (pair or {}).get("marketCap") or (pair or {}).get("fdv") or ((st or {}).get("mcap") if (st or {}).get("has_pair") else None) \
        or (sig or {}).get("mcap") or mk.get("mcap") or (mci[0] if mci else None)
    # 19.11. (vlasnik, Cooldog 3,1k $): a token the tool does not follow and that is worth under 30k $ (or has no market)
    # gets no "Kupi" and no purchase line; the box says what the page is
    from ui import midcaplist as _ml
    small_untracked = (not analysed and not tracked and not dlist
                       and ((mcap_now is not None and mcap_now < _ml.RULE_MCAP) or (dead and not mcap_now)))
    ch = (pair or {}).get("priceChange") or {}
    h1 = ch.get("h1")
    m0 = _zone_mcap0(mint, now) if analysed else None
    zone_x = mcap_now / m0 if (mcap_now and m0) else None
    try:
        from ui.radar import reasons as _reasons
        why = _reasons(feats, sada) if svjez else []
    except Exception:  # noqa: BLE001
        why = []

    try:   # 22.12.: what happened after bonding (ui/bondanjeui), for every graduation the tracker measured
        from ui import bondanjeui as _bu
        _bond = _bu.plocica(mint, pair=pair)
        _bond_nap = _bu.napomena(_bond) if _bond and small_untracked else ""
    except Exception as e:  # noqa: BLE001 - the page never breaks over this tile
        print(f"bondanje: {type(e).__name__}: {e}"[:200])
        _bond = _bond_nap = ""

    b = [TOKEN_CSS, tokenchart.CSS, f"<style>{SHEET_CSS}{quickbuy.SHEET_CSS}</style>", '<div class="ms-page ms-wide tkp">']
    if qs.get("err"):
        b.append(f'<p class="tkp-msg neg">Nije prošlo, ništa nije spremljeno: {esc(qs["err"])}</p>')
    elif qs.get("ok"):
        b.append(f'<p class="tkp-msg">{esc(qs["ok"])}</p>')
    b.append('<a class="tkp-back" href="/tokens">Tokeni</a>')
    # 13.11.: the name is a name (translate=no): in English it is a placeholder, not a new sentence per token (ui/i18n)
    sub = R.cat(R.raw(f"<bdi translate=no>{esc(name)}</bdi> · ") if name and name != sym else "",
                R.raw(f'<button type="button" class="tkp-cp" data-copy="{esc(mint)}" title="Kopiraj adresu {esc(mint)}">'
                      f'<span class="tkp-cl">{esc(_short_addr(mint))}</span><span class="tkp-ci" aria-hidden="true"></span></button>'))
    right = ""
    # 8.12. (zapis/, prijedlog 10): the page's numbers. A token with a stored record prints ONE market cap, ONE
    # liquidity and ONE holder count (ui/tokenstranica.app_view), in this header, in "Tržište" and in the token-page
    # block below; a value that is only the fully diluted one is named so. Display only: mcap_now above (the verdict,
    # the buy rules, the accuracy log) is not touched. Without a record tview["nw"] is None and nothing changes.
    try:
        from ui import tokenstranica as _tsv
        tview = _tsv.app_view(mint, pair)
    except Exception as e:  # noqa: BLE001 - the page then prints what it always did
        print(f"tokenstranica: {type(e).__name__}: {e}"[:200])
        tview = None
    tnw = (tview or {}).get("nw")
    head_mc, head_fdv = mcap_now, False
    if tnw and tnw.get("mcap_kind") == "fdv":
        head_mc, head_fdv = tnw.get("fdv"), True
    elif tnw and tnw.get("mcap"):
        head_mc = tnw["mcap"]
    if head_mc:
        right = (f'<div class="tkp-r"><div class="tkp-px">{esc(R.usd(head_mc))}</div>'
                 # short lines no wider than the number above: at 360 px a wider label pushed the copy-address
                 # control out of the header (measured: 137 px against 104 px for the right column)
                 + ('<div class="tkp-s" style="white-space:normal;font-size:13px;max-width:8em;line-height:1.25;'
                    'margin-left:auto">potpuno razrijeđena vrijednost (FDV)</div>' if head_fdv else "")
                 + (f'<div class="tkp-s">24 h <span class="{R.tone(ch["h24"])}">{esc(R.pct(ch["h24"]))}</span></div>'
                    if ch.get("h24") is not None else "") + "</div>")
    b.append(f'<div class="tkp-dh"><div><h1 class="ms-h1" translate=no>{esc(sym or _short_addr(mint))}</h1>'
             f'<div class="tkp-s">{sub}</div></div>{right}</div>')

    pdd = (((tview or {}).get("pd") or (None, None, {}))[2] or {})
    pdd = {"m": pdd.get("m") or {}, "calls_s": (pdd.get("calls") or {}).get("stats")}
    # verdict panel, buttons, outside sites
    word, kind = narrative.token_verdict(conf, mcap_now, rug["verdict"] if rug else None, locked, (top or {}).get("verdict"), h1, zone_x) if analysed else ("", "")
    # the older analysis opens the page when it speaks of today: a fresh signal, a suggestion of today, or something that stops a buy; else the page opens as for a coin it does not know
    govori = analysed and (svjez or zone_x is not None or kind == "bad")
    vst, vrata_kod = {}, None
    if tracked and not govori:   # 24.12.: a member the quality gate hides is on no list, so the page must not say it is
        from kvaliteta import vrata as _vr
        vst = _vr.stanje(mint)
        vrata_kod = vst["kod"] if vst["kod"] in _vr.KODOVI else None
    from raspon import citaj as raspon_citaj
    na_popisu, bio = (lista.get(mint) or {}).get("status") == top20.U20, bool((lista.get(mint) or {}).get("od"))
    popis = lambda uz=False: popis_panel(lista, mint, tracked or nas, vst if vrata_kod else None, uz)   # noqa: E731
    rput = raspon_citaj.put(mint)      # its range: in the file of the few tokens only the app reads, else None (raspon.db)
    if govori:
        if not (why or why_bad or zone_x is not None) and rug and rug["data"].get("flags"):
            why = ["Provjera ruga: " + labels.bez_sluzbe("; ".join(rug["data"]["flags"][:2])) + "."]
        sentence = narrative.token_sentence(why, word, zone_x, why_bad, h1)
        za, protiv = narrative.za_protiv(keyed, parts)
        zt, pt = narrative.za_protiv_line(za, protiv, html=True)
        lbl = R.cat(R.dot(kind) if kind in ("warn", "bad") else "", f"Pouzdanost {conf} · šansa za skok {sn}" if svjez else "Što znamo")
        acc = ""
        if svjez:
            # 27.11. (vlasnik, tocnost/): the scores as shown now are written down; each gets its measured accuracy line
            from ui import tocnost as _toc
            _toc.log("pouzdanost", [(mint, confidence.level(conf)[0], conf, mcap_now)], now)
            _toc.log("sansa", [(mint, confidence.level(sn)[0], sn, mcap_now)], now)
            acc = _toc.CSS + _toc.line("pouzdanost", confidence.level(conf)[0], "Pouzdanost") + _toc.line("sansa", confidence.level(sn)[0], "Šansa za skok")
        panel = (f'<div class="ms-panel ms-verdict tkp-v"><div class="ms-lbl">{lbl}</div>{acc}<div class="ms-name">{esc(word)}</div><p>{esc(sentence)}</p>'
                 + (f'<div class="tkp-go"><b>Za:</b> {zt} <b>Protiv:</b> {pt}</div>' if svjez else "") + "</div>" + (popis(uz=True) if na_popisu or bio else ""))
    elif na_popisu and vrata_kod:
        panel = vrata_panel(vst)
    elif na_popisu or bio or tracked or dlist:
        panel = popis()
    elif analysed:
        from ui.xsvjeze import datum as _datum
        panel = ('<div class="ms-panel ms-verdict tkp-v"><div class="ms-lbl">Što znamo</div><div class="ms-name">Nema novih znakova</div><p>'
                 + (f"Zadnji je od {_datum(sig['ts'])} " if sig else "") + "Tržište i vanjske stranice su ispod.</p></div>")
    elif small_untracked:
        panel = ('<div class="ms-panel ms-verdict tkp-v"><div class="ms-lbl">Ne pratimo</div><div class="ms-name">'
                 'Nije u analizi</div><p>Ovaj token ne pratimo: vrijedi ispod 30.000 $. '
                 f'Ispod su samo podaci s tržišta i poveznice.</p>{_bond_nap}</div>')
    else:
        panel = ('<div class="ms-panel ms-verdict tkp-v"><div class="ms-lbl">Bez analize</div><div class="ms-name">Nije u analizi</div><p>'
                 "Ovaj token nije ni u jednoj analizi. Tržište i vanjske stranice su ispod.</p></div>")
    if rec_note:
        panel += R.hint(rec_note)
    try:   # 23.12.: a token that looks staged opens with what we saw, and nothing here invites to buy it
        from kvaliteta import zdravlje as _zdr
        zdr = _zdr.stanje(mint)
        prvo = ""
        if zdr and zdr["ishod"] == _zdr.NEZDRAV and why_bad:   # a rug or a failed safety check stays the first thing said
            prvo = why_bad.rstrip(".") + "."
            if locked and "zaključana" not in why_bad:
                prvo += f" Kupnja je zaključana: {locked}."
        zpanel = zdravlje_panel(zdr, prvo)
        nezdrav = bool(zpanel) and zdr["ishod"] == _zdr.NEZDRAV
    except Exception as e:  # noqa: BLE001 - the page then stays as it was
        print(f"zdravlje: {type(e).__name__}: {e}"[:200])
        zpanel, nezdrav = "", False
    # 27.12. (ui/prihodistr): a project with income shows what $1 of it costs; app only
    from ui import prihodistr as _ph
    prihod = "" if nezdrav or locked or why_bad else _ph.kartica(mint, now)
    if prihod and not (analysed or tracked or dlist or zpanel):
        panel = ('<div class="ms-panel ms-verdict tkp-v"><div class="ms-lbl">Projekt s prihodom</div><div class="ms-name">'
                 'Nije meme token</div>' + _ph.vrh(mint, now) + '</div>' + (R.hint(rec_note) if rec_note else ""))
    # 27.12. (ui/projektistr): the token of a serious project (PUMP, JUP, RAY) leads to the page of the project
    from ui import projektistr as _pj
    projekt = "" if nezdrav or locked or why_bad else _pj.redak(mint)
    if projekt and not (prihod or analysed or tracked or dlist or zpanel):
        panel = ('<div class="ms-panel ms-verdict tkp-v"><div class="ms-lbl">Projekt</div><div class="ms-name">Nije meme token</div>'
                 '<p>Ovaj token pripada projektu, pa ga ne ocjenjujemo kao meme token. Tržište i vanjske stranice su ispod.</p></div>'
                 + (R.hint(rec_note) if rec_note else ""))
    # 25.12.: one sentence under the name, unless a warning has to be the first thing said
    prva = None if locked or why_bad or nezdrav else recenica_token(sym or _short_addr(mint), pdd["m"])
    if prva:
        from ui import zakljucci as _Z
        b.append(f'<div data-prva>{_Z.tekst(prva)}</div>')
    b.append(projekt)
    if zpanel:
        panel = zpanel if nezdrav or not analysed else panel + zpanel if why_bad else zpanel + panel
    buy_txt = (f"Kupnja je zaključana: {locked}." if locked else buy_line())
    if small_untracked or nezdrav:
        actions = ('<div class="tkp-btns">'
                   f'<button type="button" class="tkp-btn s" data-copy="{esc(mint)}"><span class="tkp-cl">Kopiraj adresu</span></button></div>'
                   + (_upz_mjesto(mint, now) if nezdrav else "") +   # who already holds it keeps the liquidity warning
                   f'<p class="tkp-links">{_token_links(mint, url, dead)}</p>')
    else:
        actions = ('<div class="tkp-btns"><button type="button" class="tkp-btn p adm-only" data-buy'
                   + (' aria-disabled="true"' if locked else "") + '>Kupi</button>'
                   f'<button type="button" class="tkp-btn s" data-copy="{esc(mint)}"><span class="tkp-cl">Kopiraj adresu</span></button></div>'
                   + _upz_mjesto(mint, now) +   # 21.12. (upozorenja): the alert button's empty place; "" while off
                   f'<p class="tkp-links"><span>{buy_txt}</span><br>{_token_links(mint, url, dead)}</p>')
    from ui import tokenprovjere as _tpv   # 22.12.: the namesake line, filled in after the page has opened
    actions += _tpv.CSS + _tpv.dvojnik_mjesto(mint, ((pair or {}).get("baseToken") or {}).get("symbol"),
                                              (pair or {}).get("marketCap") or (pair or {}).get("fdv"))
    chart = tokenchart.chart_html(mint, sym or "", now)
    if not chart:   # 25.12.: the daily closes the public page draws (read above with the page's data)
        try:
            hist = (((tview or {}).get("pd") or (None, None, {}))[2] or {}).get("hist")
            chart = tokenchart.dnevni_html(mint, sym or "", hist, now, band=None if nezdrav else lambda lang: (
                _tsv.raspon_info(mint, lang, now=now, path=rput) or {}).get("band"))
        except Exception as e:  # noqa: BLE001 - the page then says that there is no chart
            print(f"graf: {type(e).__name__}: {e}"[:200])
    if chart:
        b.append(f'<div class="tkp-g2 a"><div>{chart}</div><div>{panel}{actions}</div></div>')
    else:
        b.append(tokenchart.NEMA + panel + actions)
    # 9.12. (revizija 7.12., prijedlog 6): the same two screens as the public token page. First screen: the header (name,
    # market cap, 24 h), the chart (ui/graf through ui/tokenchart) next to the verdict and the buttons (unchanged), then
    # Tržište with the price, liquidity and volume once. Second screen: the tiles Raspon, Novčanici, Provjera ruga.
    # The rest (Tko ga je zvao, Kako je dobio ocjenu, Tržište i token) behind one "Više" in the same HTML; the owner's
    # blocks (the token page's fresh sections, the buy sheet) stay below it, as they were.
    from ui import tokenstranica as _tsr
    pl = data.token_pulse(mint)
    # 25.12. (ui/tkotrgujestr): who trades it, for the same tokens as the quality score, app only
    from ui import tkotrgujestr as _tko
    from ui import ocjenastr as _oc
    _ok = tracked and not nezdrav and not vrata_kod and not locked and not why_bad
    # 27.12.: its place among the tokens we measure; a project has its own page instead. The score's card says
    # its place by the share of ordinary people, so the block under it does not compare the same number again
    _mj = _oc.mjesta(mint, now, _tko.mjesto(mint, now)) if _ok and not prihod and not projekt else []
    tko, tko_n = _tko.blok(mint, now, usporedba=all(x[0] != "ljudi" for x in _mj)) if _ok else ("", False)
    b.append('<section class="tkp-mk">' + _market_html(pair, st, top, rug, det, pl, url, tview, mint)
             # 22.12. (ui/tokenprovjere): does the trading look real
             + _tpv.promet_html(mint, pair, top, rug, now, udio=tko_n)
             # 25.12.: what $100 became in similar memes at Bitcoin's last new highs; the cost is a small line under it
             + ("" if nezdrav or locked or why_bad else _tpv.vrh_html(mint, pair, rug, now))
             + ("" if nezdrav else _tpv.natrag_mjesto(mint, pair)) + "</section>")
    b.append(prihod)
    if _ok:   # 25.12.: the quality score, app only
        b.append(_oc.kartica(mint, (tnw or {}).get("liq") if (tnw or {}).get("liq_kind") == "all" else None,
                             mcap=(tnw or {}).get("mcap") if (tnw or {}).get("mcap_kind") != "fdv" else None, graf_ima=bool(chart), mj=_mj))
    b.append(tko)
    try:   # 8.12. (prijedlog 5): the ONE range (raspon/); both languages, no translation call
        rsp = "" if nezdrav else _tsr.raspon_html(mint, "hr", app=True, now=now, path=rput)
    except Exception as e:  # noqa: BLE001 - the page never breaks over the range
        print(f"raspon: {type(e).__name__}: {e}"[:200])
        rsp = ""
    try:   # 21.12. (provjera): "Kako je token počeo" (ui/provjeraui): last, or first with config "plocica_prva"
        from ui import provjeraui as _pu
        _poc = _pu.app_html(mint)
        _poc = (_poc, "") if _poc and _pu.prva() else ("", _poc)
    except Exception as e:  # noqa: BLE001 - the page never breaks over this tile
        print(f"provjera: {type(e).__name__}: {e}"[:200])
        _poc = ("", "")
    from ui import lanacstr as _lan   # 27.12.: what the project and the largest holders do on the chain ("" for a token we do not follow so)
    b.append(_lan.blok(mint, now))
    b.append(f"<style>{_tsr.TK_CSS}</style>" + _tsr.plocice_html(_bond if _poc[0] else "", _poc[0],
        rsp, '<section id="pratimo">' + _smart_html(mint, det, now, sym) + "</section>", "<section>" + _rug_html(top, rug, now, nezdrav, sym or _short_addr(mint)) + "</section>",
        "" if _poc[0] else _bond, _poc[1]))

    # how it got its grade: the full reading, the seven layers, live pulse (all one tap away)
    opened = qs.get("sve") == "1"
    vise = ["<section>" + _callers_html(mint, mcap_now, now, pdd.get("calls_s")) + "</section>",
            "" if nezdrav else R.section("Kako je dobio ocjenu")]
    full = []
    if analysed and not nezdrav:
        try:
            head_, paras = narrative.interpret(mint, tview)
        except Exception as e:  # noqa: BLE001 - never break the page over the summary
            print(f"narrative {mint}: {type(e).__name__}: {e}")
            head_, paras = "", []
        pts = "".join(f'<li><b class="{R.tone(p)} adm-only">{esc(R.num(p, 0, sign=True))}</b> {esc(t)}</li>' for p, t in parts)
        full.append(f'<details class="tkp-d"{" open" if opened else ""}>'
                    + _sum_row("Cijelo tumačenje", "za i protiv, svaki razlog")
                    + f'<div class="tkp-in"><p>{head_}</p>{"".join(paras)}'
                    + (f"<p><b>Pouzdanost {conf}</b>, po dijelovima:</p><ul class=tkp-list>{pts}</ul>" if pts and svjez else "")
                    + (sansa.explain_html(sn, conf, an, pr, pa).replace("confidence", "pouzdanost") if svjez else "") + "</div></details>")
    layers = _layers_html(mint, ev, sigs, rugs, pc, best, role, opened)
    full.append(f'<details class="tkp-d" id="slojevi"{" open" if opened else ""}>'
                + _sum_row("Slojevi analize", "KOL, hype, rug, puls, walleti, X, event", f"{an} od {sansa.N}")
                + f'<div class="tkp-in">{sansa.dots_html(cs)} {tier_html(mint) if analysed else ""}{layers}</div></details>')
    from hype import pulse as hpulse
    sf = hpulse.strength(pl) if pl else {}
    try:
        from live import pulse as _lp
        live_html = _lp.token_html(mint)
    except Exception:  # noqa: BLE001 - the live card never breaks the page
        live_html = ""
    full.append(f'<details class="tkp-d" id="puls"{" open" if opened else ""}>'
                + _sum_row("Puls uživo", (hpulse.describe(sf) or "").replace("Snaga: ", "")
                           or ("kupci i prodavači u zadnjih 15 min" if live_html else "nema očitanja u zadnja 24 h"))
                + f'<div class="tkp-in">{live_html}{_pulse_table(pl)}</div></details>')
    vise.append('<div class="ms-list">' + "".join(full) + "</div>")
    vise.append("" if nezdrav or not svjez else R.hint("Pouzdanost: koliko se neovisni izvori slažu. Šansa za skok: koliko je sličnih tokena nastavilo rasti.")
                .replace("</p>", ' <a class="ms-acc" href="/pojmovnik#confidence" style="text-decoration:none">Pojmovnik</a></p>'))
    try:   # 20.11. (market/trziste.py): does this token follow the market; a compact timeline with its own jumps / drops
        from ui import trziste as _tz
        vise.append(_tz.token_html(mint))
    except Exception as e:  # noqa: BLE001 - the token page stays up without it
        print(f"trziste: {type(e).__name__}: {e}"[:200])
    b.append(_tsr.vise_app_html("".join(vise), opened, ocjena=not nezdrav))
    own_ = ""
    try:   # 15.11.: the token page's sections, fresh (tokenstranice/, ui/tokenstranica.py) + link to the public page
        own_ = _tsr.private_html(mint, qs, tview, bondanje=not _bond, oprez=nezdrav)
    except Exception as e:  # noqa: BLE001 - the token page stays up without them
        print(f"tokenstranica: {type(e).__name__}: {e}"[:200])
    if not own_:   # 25.12.: a token without a page of its own still shows who bought it before the jump
        from ui import skoktoken
        own_ = skoktoken.html(mint)
        own_ = f'<div class=tps>{_tsr.PRIV_CSS}{own_}</div>' if own_ else ""
    b.append(own_)
    b.append(("" if small_untracked or nezdrav else quickbuy.buy_sheet(mint, sym, locked)) + "</div>" + TOKEN_JS + _tsr.TK_JS + _tpv.JS)
    b = _jedna_oznaka(b)
    # a detail page of about three screens: no row of section chips on top (ui/secnav builds one from 3+ <h2>)
    return sym or short(mint), "".join(b).replace("<h2", '<h2 data-sec=""')


def _jedna_oznaka(b):
    """26.12.: the credit of the licence ("Data by CoinGecko API") once, at the foot of the page, instead of under every
    block that carries it (the chart, "after bonding", the exchanges), and in each language's copy of it."""
    from ui import longtailpub
    cred = longtailpub.credit("hr")
    if sum(x.count(cred) for x in b) < 2:
        return b
    return [x.replace(cred, "") for x in b] + [cred]


def _pulse_table(pl):
    """The pulse readings (hype/pulse, every 2 min while the token is interesting), newest first."""
    if not pl:
        return ""
    return table(["Vrijeme", ("Mcap", "n"), ("Vol 5 min", "n"), ("Vol 1 h", "n"), ("Kupnje 1 h", "n"), ("Prodaje 1 h", "n"),
                  ("Holderi (puls)", "n")],
                 [[ts(x["ts"]), usd(x["mcap"]), usd(x["vol_m5"]), usd(x["vol_h1"]), num(x["buys_h1"]), num(x["sells_h1"]),
                   num(x["holders"])]
                  for x in pl[::-1][:48]])


def _layers_html(mint, ev, sigs, rugs, pc, best, role, opened):
    """The analysis layers as they were on the old page (event, hype, rug filter, demo trading, wallets), each folded,
    with every table. 10.11.: moved under "Kako je dobio ocjenu → Slojevi analize"; the KOL layer is under "Tko ga je
    zvao" and the pulse under "Puls uživo"."""
    b = [f"<p class=mut style='font-size:13px'><a href='?sve={'0' if opened else '1'}'>{'Sklopi sve' if opened else 'Otvori sve'}</a></p>"]
    sigs_asc = sigs[::-1]

    def sec(sid, title, summary, force=False):
        return (f"<details id={sid}{' open' if opened or force else ''}><summary><b>{title}</b> "
                f"<span class=mut>· {summary}</span></summary>")

    # layer 1: event
    ev_sum = (f"{esc(best['event'])} · {'pravi' if role else 'kopija'} · ocjena {best['score']}" if best else "nije vezan uz event")
    b.append(sec("event", "1. Event sloj", ev_sum))
    if not ev:
        b.append("<p class=mut>Nije pronađen ni za jedan event iz kalendara.</p>")
    for e in ev:
        d = dict(e["data"])
        d.setdefault("cto", e["cto"])
        erole = "pravi (canonical)" if e["role"] == "canonical" else "kopija (copycat)"
        b.append(f'<div class=card><b>{esc(e["event"])}</b> · {esc(e["event_date"])} · pojam '
                 f'<code>{esc(e["keyword"])}</code> · {badge(erole, "good" if e["role"] == "canonical" else "")}'
                 f'<p class=mut>Token pripada eventu jer mu je simbol jednak pojmu ili ime sadrži pojam. '
                 f'Unutar eventa najviša ocjena je "pravi", ostali su kopije.</p>')
        b.append(breakdown(explain.organic(d), "Organska ocjena", e["score"]))
        b.append("</div>")
    b.append("</details>")

    # layer 2: hype
    hy_sum = (f"zadnja ocjena {sigs[0]['score']}, max {max(x['score'] or 0 for x in sigs)}, {len(sigs)} signala" if sigs
              else "hype skener ga nije uhvatio")
    b.append(sec("hype", "2. Hype sloj", hy_sum))
    if not sigs:
        b.append("<p class=mut>Hype skener ga nije uhvatio.</p>")
    else:
        last = sigs[0]
        f = data.js(last["features"], {}) or {}
        wts = data.js(last["weights"], {}) or {}
        tot = sum(wts.get(k, 0) for k in f) or 1  # same as hype/score.py: only measured features count
        rows = []
        for k in sorted(set(f), key=lambda k: -(wts.get(k, 0) * f.get(k, 0))):
            val, wt = f.get(k, 0) or 0, wts.get(k, 0)
            pts = 100 * wt * val / tot
            rows.append([esc(labels.feat(k)), (f"{val:.2f}", val, "n"), (f"{wt:g}", wt, "n"), (f"{pts:.1f}", pts, "n"),
                         bar(pts, 100 * wt / tot if wt else 1), (f'<span class=mut>{esc(FEATURE.get(k, ""))}</span>', "", "wrap")])
        # 27.11. (vlasnik: rezultat i 2-3 obična razloga, nikad težine ni formula): formula, weights and the sum are
        # adm-only (run_ui strips them from a non-admin's copy); everyone reads the strongest signals by name
        top3 = [labels.feat(k) for k in sorted(set(f), key=lambda k: -(wts.get(k, 0) * f.get(k, 0)))
                if (wts.get(k, 0) * (f.get(k, 0) or 0)) > 0][:3]
        b.append(f"<p class=nadm>Zadnji signal {ts(last['ts'])[0]} UTC, ocjena <b>{last['score']}</b>"
                 + (f"; najviše su je podigli: {esc(', '.join(top3))}" if top3 else "") + ".</p>")
        b.append(f"<div class=adm-only><p>Zadnji signal {ts(last['ts'])[0]} UTC, ocjena <b>{last['score']}</b>, otkud je došao: "
                 f"<span>{esc(labels.sources(last['sources']))}</span>. Ocjena = Σ(signal × težina) / Σ težina izmjerenih signala × 100; "
                 f"provjera koja nije rađena (npr. X buzz) ne ulazi ni u zbroj ni u nazivnik.</p>")
        b.append(table(["Signal", ("Vrijednost 0-1", "n"), ("Težina", "n"), ("Doprinos", "n"), "", ("Što mjeri", "wrap")], rows))
        b.append(f"<p>Zbroj doprinosa: <b>{sum(r[3][1] for r in rows):.1f}</b> <span class=mut>(spremljeno {last['score']})</span></p></div>")
        snaps = data.hype_snapshots(mint)
        if len(snaps) > 1:
            b.append("<h3>Cijena od prvog signala</h3>" + _spark(snaps, sigs_asc[0]["price"]))
        b.append("<h3>Svi signali</h3>")
        b.append(table(["Vrijeme", ("Ocjena", "n"), ("Cijena", "n"), ("Mcap", "n"), ("Likvidnost", "n"), "Izvori"],
                       [[ts(s["ts"]), scorecell(s["score"]), price(s["price"]), usd(s["mcap"]),
                         usd(s["liquidity"]), (esc(labels.sources(s["sources"])), "", "wrap")] for s in sigs[:200]]))
    b.append("</details>")

    # layer 3: rug
    rg_sum = (f"{esc(rugs[0]['verdict'])}, ocjena {rugs[0]['score'] if rugs[0]['score'] is not None else '–'}, "
              f"{len(rugs[0]['data'].get('hard_fails', []))} tvrdih, {len(rugs[0]['data'].get('flags', []))} zastavica" if rugs
              else "nije provjeren")
    b.append(sec("rug", "3. Rug filter", rg_sum, force=bool(rugs and rugs[0]["verdict"] in ("ODBAČEN", "VISOK RIZIK"))))
    if not rugs:
        b.append("<p class=mut>Nije provjeren rug filterom: puna provjera ide samo tokenima koji prođu prve razine analize.</p>")
    else:
        r = rugs[0]
        d = r["data"]
        b.append(f"<p>{verdict(r['verdict'])} ocjena <b>{r['score'] if r['score'] is not None else '– (tvrdi pad)'}</b>"
                 f" · provjereno {ts(r['checked_at'])[0]} UTC</p><div class=card><ul class=r>")
        for x in d.get("hard_fails", []):
            b.append(f'<li class=bad><b>TVRDI PAD:</b> {esc(labels.bez_sluzbe(x))}</li>')
        for x in d.get("flags", []):
            b.append(f'<li class=warn>{esc(labels.bez_sluzbe(x))}</li>')
        for x in d.get("positives", []):
            b.append(f'<li class=good>{esc(labels.bez_sluzbe(x))}</li>')
        if not (d.get("hard_fails") or d.get("flags") or d.get("positives")):
            b.append("<li>Nema zabilježenih razloga.</li>")
        # 8.12. (audit, proposal 4; owner 27.11.: a result and 2-3 reasons, never weights, thresholds or formulas):
        # everybody reads what the list is; how the score is built and where the verdicts split is the admin's line
        b.append('</ul><p class="mut nadm">Crveno je razlog protiv, žuto upozorenje, zeleno razlog za. Presuda '
                 'slijedi iz tih razloga: što ih je više protiv i što su teži, to je ocjena niža.</p>'
                 '<p class="mut adm-only">Kreće od 100, svaka zastavica oduzima bodove, smart walleti dodaju do +15. '
                 "Tvrdi pad = odmah ODBAČEN. ≥75 PROLAZI, 50-74 OPREZ, &lt;50 VISOK RIZIK.</p></div>")
        L, h, c, v, dv, m = (d.get(k) or {} for k in ("launch", "holders", "cluster", "volume", "dev", "market"))
        metr = [("Bundle (blok kreacije)", f"{L.get('bundle_pct', '–')}% · {L.get('bundle_wallets', '–')} walleta"),
                ("Snajperi (~8 s)", f"{L.get('sniper_pct', '–')}% · {L.get('sniper_wallets', '–')} walleta"),
                ("Top 10 holdera", f"{h.get('top10_pct', '–')}%"),
                ("Fresh walleti (rani / holderi)", f"{h.get('fresh_early_pct', '–')}% / {h.get('fresh_holders_pct', '–')}%"),
                ("Klaster (isti izvor SOL-a)", f"{max(c.get('holding_pct', 0), c.get('early_pct', 0))}% · {len(c.get('wallets') or [])} walleta"),
                ("Wash score", f"{d.get('wash_score', '–')} (round-trip {v.get('round_trip_volume_pct', '–')}%, top5 {v.get('top5_volume_pct', '–')}%)"),
                ("Insajderska mreža", f"{(d.get('rugcheck') or {}).get('insider_pct', '–')}%"),
                ("Mint / freeze authority", f"{'AKTIVNA' if (d.get('authorities') or {}).get('mintAuthority') else 'ugašena'} / "
                                            f"{'AKTIVNA' if (d.get('authorities') or {}).get('freezeAuthority') else 'ugašena'}"),
                ("Dev", f"{short(dv.get('wallet', ''))} · napravio {dv.get('tokens_created', '–')} tokena (živih {dv.get('tokens_alive', '–')}) · "
                        f"drži {dv.get('hold_pct', '–')}% · prodao {dv.get('sold_pct', '–')}%"),
                ("Likvidnost / max ulaz (5% slippage)", f"${m.get('liquidity') or 0:,.0f} / ${m.get('max_entry_usd_5pct') or 0:,.0f}")]
        b.append(table(["Provjera", ("Vrijednost", "wrap")], [[esc(k), (esc(x), "", "wrap")] for k, x in metr]))
        top = h.get("top") or []
        if top:
            b.append("<h3>Top holderi</h3>" + table(["Wallet", ("%", "n"), "Insajder"],
                                                   [[wlink(x["wallet"]), num(x.get("pct"), "{:.1f}"),
                                                     badge("da", "bad") if x.get("insider") else "ne"] for x in top]))
        md = os.path.join("rug", f"{mint}.md")
        if data.read_output(md) is not None:
            b.append(f'<p><a href="/outputs/{quote(md)}">Puni rug izvještaj</a></p>')
        if len(rugs) > 1:
            b.append("<h3>Ranije provjere</h3>" + table(["Vrijeme", "Presuda", ("Ocjena", "n")],
                                                       [[ts(x["checked_at"]), verdict(x["verdict"]), num(x["score"])] for x in rugs[1:]]))
    b.append("</details>")

    if pc:
        c = pc[0]
        b.append(sec("paper", "4. Demo trading", f"{esc(labels.decision(c['decision']))} · {esc(labels.reason(c['reason']))}"))
        b.append(f"<div class=card>{_decision(c)} {esc(labels.reason(c['reason']))} <span class=mut>· {esc(labels.source(c['origin']))} · "
                 f"{ts(c['first_ts'])[0]} UTC</span>" + "".join(f"<div class=mut>rug: {esc(x)}</div>" for x in c["rug_flags"]))
        for t in data.paper_trades(mint):
            b.append(f"<p>Trejd #{t['id']}: {'otvoren' if t['status'] == 'open' else 'zatvoren'}, povrat {(t['ret'] or 0):+.0%}, "
                     f"max {(t['max_ret'] or 0):+.0%}" + (f", izlaz: {esc(labels.exit_reason(t['exit_reason']))}" if t['exit_reason'] else "") + "</p>")
        b.append("</div></details>")

    # wallets on this token (10.11.: copy score and labels of just these wallets, by key, not the whole registry)
    sg = data.sightings(token=mint)
    b.append(sec("walleti", "5. Walleti viđeni na ovom tokenu", f"{len(sg)} iz registra"))
    ws = sorted({x["wallet"] for x in sg})
    wmap = {}
    for i in range(0, len(ws), 500):
        part = ws[i:i + 500]
        for w in data.q(data.WALLET_DB, f"SELECT wallet, tier, labels FROM wallets WHERE wallet IN ({','.join('?' * len(part))})", part):
            w["labels"] = data.js(w.get("labels"), []) or []
            wmap[w["wallet"]] = w
    rank = data.copy_rank("wallet")   # 11.11.: Ocjena of the copy ranking replaces copy_score
    b.append(table(["Wallet", "Uloga", "Izvor", ("SOL", "n"), ("Ocjena", "n"), "Tier", "Oznake"],
                   [[wlink(x["wallet"]), esc(ROLE.get(x["role"], (x["role"],))[0]), esc(SOURCE.get(x["source"], x["source"])),
                     num(x["sol_in"], "{:.2f}"), num((rank.get(x["wallet"]) or {}).get("score"), "{:.1f}"),
                     tierb((wmap.get(x["wallet"]) or {}).get("tier")),
                     " ".join(badge(l, "bad") for l in (wmap.get(x["wallet"]) or {}).get("labels", []))] for x in sg],
                   empty="Nijedan wallet nije zabilježen za ovaj token."))
    b.append("</details>")
    return "".join(b)


def _spark(snaps, base):
    pts = [(s["ts"], s["price"]) for s in snaps if s["price"]]
    if len(pts) < 2:
        return ""
    base = base or pts[0][1]
    t0, t1 = pts[0][0], pts[-1][0]
    ys = [p / base - 1 for _, p in pts]
    lo, hi = min(ys + [0]), max(ys + [0])
    W, H = 600, 120

    def xy(t, y):
        return (W * (t - t0) / max(1, t1 - t0), H - H * (y - lo) / max(1e-9, hi - lo))
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in (xy(t, v) for (t, _), v in zip(pts, ys)))
    zy = xy(t0, 0)[1]
    return (f'<div class=card><svg viewBox="0 0 {W} {H}" width="100%" height="{H}" preserveAspectRatio=none>'
            f'<line x1=0 x2={W} y1={zy:.1f} y2={zy:.1f} stroke="currentColor" stroke-opacity=.2 />'
            f'<polyline points="{path}" fill=none stroke="var(--bar)" stroke-width=2 vector-effect=non-scaling-stroke /></svg>'
            f'<span class=mut>max {max(ys):+.0%} · zadnje {ys[-1]:+.0%} od cijene prvog signala · {len(pts)} točaka</span></div>')


# ---------------- events ----------------

def _pick_cell(ranked, watches=None):
    """Event row: the most likely pumper on one line (name, icons, score); its reasons and every other token
    ranked sit in one closed <details>, so the row stays short until someone opens it (Nicholas 4.11.)."""
    if not ranked:
        return "–"
    best = ranked[0]
    if best["pump"] is None:
        return "<span class=mut>nijedan token ne prolazi provjere</span>"
    pk = "good" if best["pump"] >= 60 else "warn" if best["pump"] >= 35 else ""
    score = f"{best['pump']:.0f}/100"
    head = f"{tlink(best['token'], best['symbol'])} {badge(score, pk)}"
    w = (watches or {}).get(best["token"])
    if w and w.get("verdict"):
        from ui.watch import VERDICT_KIND
        head += f'<div class=evw>⏳ {badge(w["verdict"], VERDICT_KIND.get(w["verdict"], ""))}</div>'
    why = "".join(f"<div>{p:+.0f} {esc(t)}</div>" for p, t in best["reasons"][:6])
    others = []
    for i, t in enumerate(ranked[1:], 2):
        val = "isključen: " + esc(t["excluded"]) if t["pump"] is None else f"{t['pump']:.0f}/100"
        others.append(f"<div>{i}. {tlink(t['token'], t['symbol'])} {val}</div>")
    lab = "zašto" + (f" · još {len(others)}" if others else "")
    body = (f"<div class=mut>{why}</div>" + (f"<div class=evo><b>Ostali tokeni</b>{''.join(others)}</div>" if others else ""))
    return head + f"<details class=evd><summary>{lab}</summary><div class=evx>{body}</div></details>"


def _when(date, hype=None):
    """'danas' / 'sutra' / 'za 3 d' / 'prije 2 d' with the date and the calendar colour dot; sorts by date."""
    try:
        d = time.strptime(str(date)[:10], "%Y-%m-%d")
        n = round((time.mktime(d) - time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))) / 86400)
    except (ValueError, TypeError):
        return ("–", "", "")
    txt = {0: "danas", 1: "sutra", -1: "jučer"}.get(n) or (f"za {n} d" if n > 0 else f"prije {-n} d")
    from ui import evcal
    return (f"<b>{txt}</b><div class=mut>{evcal.dot(hype)} {d.tm_mday}.{d.tm_mon}.</div>", str(date), "")


def _ev_cell(e):
    """Event title + one small line (kind · source) + keyword chips (max 4): replaces three wide columns."""
    t = (f'<a href="{esc(e["url"])}" target=_blank rel=noopener>{esc(e["title"])}</a>' if e.get("url") else esc(e["title"]))
    meta = f'<div class=evm>{esc(labels.kind(e["kind"]))} · {esc(labels.event_source(e["source"]))}</div>'
    kws = e.get("keywords") or []
    chips = "".join(f"<span class=kw translate=no>{esc(k)}</span>" for k in kws[:4])
    if len(kws) > 4:
        chips += f'<span class="kw mut" title="{esc(" ".join(kws[4:]))}">+{len(kws) - 4}</span>'
    return (t + meta + (f"<div class=kws>{chips}</div>" if chips else ""), e["title"] + " " + " ".join(kws), "wrap evc")


EV_CSS = """<style>
#et td.evc{min-width:210px;max-width:340px}.evm{font-size:12px;color:var(--mut);margin-top:2px}
.kws{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px}.kw{font-size:11px;padding:1px 6px;border-radius:6px;
 background:color-mix(in srgb,var(--acc) 8%,var(--card));border:1px solid var(--line);white-space:nowrap}
#et td.evt{min-width:170px;max-width:300px;white-space:normal}.evw{margin-top:3px}
details.evd summary{font-size:12px;color:var(--acc);cursor:pointer;margin-top:3px}
.evx{font-size:12px;white-space:normal;max-width:300px;padding-top:3px}.evo{margin-top:6px}
details.evh summary{font-size:12px;color:var(--acc);cursor:pointer}.evh .evx div{white-space:normal}
table.cards#et td.evt,table.cards#et td.evc{max-width:none}table.cards#et td.evt .evx{max-width:none}
.evstat{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 10px}.evstat a,.evstat span{font-size:13px;padding:6px 10px;
 border:1px solid var(--line);border-radius:10px;background:var(--card);text-decoration:none;color:var(--fg)}
.evstat b{font-size:15px}
</style>"""


def _ev_detail(e, ranked, det):
    """Pop-up body for one event (calendar tap): everything the list row has, written out."""
    from ui import evcal
    c, lab = evcal.level(e.get("hype"))
    t = (f'<a href="{esc(e["url"])}" target=_blank rel=noopener>{esc(e["title"])} ↗</a>' if e.get("url") else esc(e["title"]))
    kws = " ".join(f"<span class=kw translate=no>{esc(k)}</span>" for k in e.get("keywords") or [])
    tl = e.get("token_likelihood")
    pick = _pick_cell(ranked, None) if ranked else "<span class=mut>još nema tokena</span>"
    return (f'<div class=ecev><h3>{evcal.dot(e.get("hype"))}{t}</h3>'
            f'<div class=lab>{esc(labels.kind(e["kind"]))} · {esc(labels.event_source(e["source"]))} · {esc(e["date"])}</div>'
            f'<div class=row><span><span class=lab>Hype {info("Hype")}</span> {bar(e["hype"] or 0, 100, 60)} <b>{(e["hype"] or 0):g}</b> ({lab})</span>'
            f'<span><span class=lab>Šansa za token {info("Šansa za token")}</span> <b>{"–" if tl is None else f"{tl:.2f}"}</b></span></div>'
            + (f'<div class="kws">{kws}</div>' if kws else "")
            + f'<div class=row style="display:block"><span class=lab>Najizgledniji token {info("Najizgledniji token")}</span><div>{pick}</div></div>'
            + f'<div class=row style="display:block"><span class=lab>Zašto ta ocjena</span>{det}</div></div>')


def _events_rows(evs, watches):
    """[(event, list row, pop-up html)] for every event, best token per event ranked with eventpick."""
    et = {}
    for t in data.event_tokens():
        et.setdefault((t["event_date"], t["event"]), []).append(t)
    rugs, kol = data.rug_latest(), pickload.kol_mentions()
    out = []
    for e in evs:
        toks = sorted(et.get((e["date"], e["title"]), []), key=lambda t: -(t["score"] or 0))
        ranked = pickscore.rank(toks, rugs, watches, kol) if toks else []
        parts = explain.event_hype(e)
        det = (f"<details class=evh><summary>raspis</summary><div class=evx>"
               + "".join(f"<div>{esc(n)} {info(n)}: <b>{p:.1f}</b>/{m} <span class=mut>{esc(x)}</span></div>" for n, p, m, x in parts)
               + "</div></details>")
        row = [_ev_cell(e), _when(e["date"], e.get("hype")), scorecell(e["hype"]), num(e.get("token_likelihood"), "{:.2f}"),
               (_pick_cell(ranked, watches) if toks else "", (ranked[0]["pump"] or 0) if ranked else -1, "wrap evt"),
               (det, "", "")]
        e["_has_tok"] = bool(toks)
        out.append((e, row, _ev_detail(e, ranked, det)))
    return out


def events(qs):
    from ui import evcal, watch
    allev = data.events()
    past = qs.get("past") == "1"
    only_tok = qs.get("tok") == "1"
    today = time.strftime("%Y-%m-%d")
    watches = pickload.watches()
    built = _events_rows(allev, watches)
    shown = [(e, r) for e, r, _ in built if (past or not e["date"] or e["date"] >= today) and (not only_tok or e["_has_tok"])]
    tbl = table([("Event", "wrap"), "Kada", ("Hype", "n"), ("Šansa za token", "n"), "Najizgledniji token",
                 "Zašto ta ocjena"], [r for _, r in shown], "et",
                "Nema evenata za ovaj izbor. Bot osvježava kalendar sam svakih 6 h.")
    upcoming = [e for e, _, _ in built if not e["date"] or e["date"] >= today]
    n_watch = watch.tracked_count()
    stat = (f'<div class=evstat><span><b>{len(upcoming)}</b> nadolazećih</span>'
            f'<span><b>{sum(e["_has_tok"] for e in upcoming)}</b> s tokenom</span>'
            f'<a href="#prije"><b>{n_watch}</b> tokena u praćenju ⏳ ↓</a></div>')
    form = (f'<form class=flt method=get>{filt("et", "Filtriraj event, ključnu riječ…")}'
            f'<label><input type=checkbox name=tok value=1 {"checked" if only_tok else ""} onchange="this.form.submit()"> samo s tokenom</label> '
            f'<label><input type=checkbox name=past value=1 {"checked" if past else ""} onchange="this.form.submit()"> i prošli</label></form>')
    intro = ("<h1>Eventi</h1><p class=mut>Događaji iz kalendara, tokeni napravljeni za njih i kreću li ti tokeni prije "
             "događaja. <a href=/criteria#eventi>Kriteriji</a>.</p>")
    cal = evcal.render([(e, d) for e, _, d in built], dt.date.fromisoformat(today))
    lst = ("<h2 id=lista>📋 Svi eventi po datumu</h2>" + tdesc(
        'Iz kalendara alat uzme ključne riječi događaja i na DexScreeneru traži tokene s tim imenom ili simbolom. '
        'Hype = koliko se o događaju priča, šansa za token = procjena da će netko napraviti token. '
        '<i>Najizgledniji token</i> je onaj s najvećom ocjenom pumpe 0-100 (organsko trgovanje, prostor za rast, rug provjera, '
        'volumen i smart walleti prema eventu, KOL-ovi); „zašto” otvara razloge i ostale tokene, ⏳ je zaključak praćenja prije '
        'eventa. Tokeni koje rug provjera odbaci ili s likvidnošću ispod $2k ne mogu biti izbor. Ocjena je procjena, ne garancija.')
        + form + tbl)
    return "Eventi", (EV_CSS + intro + stat + "<h2 id=kalendar>📅 Kalendar</h2>"
                      + '<p class=mut style="margin:0">Dodirni dan za detalje događaja.</p>' + cal
                      + lst + '<h2 id=prije>⏳ Prije eventa</h2>' + watch.sections())


# ---------------- outputs ----------------

def outputs(qs):
    files = data.outputs()
    syms = data.symbols()
    rows = [[f'<a href="/outputs/{quote(p)}">{esc(labels.report_name(p, syms))}</a>', ts(m)] for p, m, sz in files]
    return "Izvještaji", ("<h1>Izvještaji</h1><p class=mut>Izvještaji koje bot sam piše: dnevni pregled demo tradinga, "
                          "kalendar, rug provjere, copy lista walleta.</p>"
                          + tdesc('Klik otvara izvještaj.') + table([("Izvještaj", "wrap"), "Napisan"], rows, empty="Još nema izvještaja."))


def output(rel, qs):
    txt = data.read_output(rel)
    if txt is None:
        return None
    name = labels.report_name(rel, data.symbols())
    return name, (f'<p><a href="/outputs">← izvještaji</a></p><h1>{esc(name)}</h1>'
                  f'<pre style="white-space:pre-wrap">{esc(labels.plain_md(txt))}</pre>')


# ---------------- paper trading ----------------

DECISION = {"taken": "good", "take": "good", "buy": "good", "skip": "", "skipped": ""}


def _decision(c):
    d = c.get("decision") or "–"
    return badge(labels.decision(d), DECISION.get(d, "warn" if d.startswith("skip") else "good"))
