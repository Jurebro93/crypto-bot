"""The "Tokeni" page. Since 28.12. it shows the 20 memecoins of kvaliteta/top20.py in three views (page(), the second half of this file). What follows, up to
page_novi(), is the older list of the scanner, kept for its callers and tests:

one list with three views (Novi · Jaki · Dugoročni). Novi = active
candidates by confidence (event tokens and older ones folded below), Jaki = the strong long-term list, Dugoročni is
its own page (/dugorocno) with the same switch on top. Rugged, rejected and weak tokens are never listed as candidates.

10.11. (Jure: "Ostalo mi se sviđa", prijedlog 3.2 i 4.2, makete tokeni.html i tokeni-popis.html): the list is calm rows
instead of cards with six fields and an ⓘ each. A row is symbol, one short reason and "prije 3 min" on the left,
pouzdanost and mcap on the right; on a computer the same row carries Likv., Rug and Zadnji signal as columns. The
day's suggestion is a group on top ("U zoni ulaza · današnji prijedlog") instead of the repeated Pregled block. One
field filters the list and opens a pasted address; one sheet sorts and filters ("Poredaj i filtriraj"). Weak, rejected,
event and older tokens are one tap below the list (same rows), nothing is dropped.
"""
import calendar
import re
import time

from ui import overview
from ui.html import tdesc, ago, badge, esc, filt, modal, rugcell, scorecell, otvori, seg, table, tlink, usd  # noqa: F401
from ui import redak as R

ACTIVE_H = 24
STALE_MARKET_S = 900      # 9.11. (audit P83): a market check older than this shows its age in the cell
RULE_MCAP = 30_000        # CLAUDE.md: tokens under $30k are not analysed (and never bought)
SCAN_MIN = 2              # the hype scan runs as a child of the demo loop every 2 min (ops/cpuguard "hype")
WARM_S = 300              # run_ui WARM: /tokens is pre-rendered every UI_WARM_EVERY_S (default 300 s)
# prijedlog.js: the share of the analysis mcap where a suggested token is still "u zoni ulaza" (same numbers as Pregled)
ZONE_LO, ZONE_HI = 0.80, 1.25


def market(status, mcap, now=None):
    """9.11. (audit P83/P84): hype/tokenstatus.market_cell plus what the number cannot say by itself: the age of the
    market check when it is older than STALE_MARKET_S (the cell looked live while the check was old; the status job
    that refreshed it is off since 15.11. and retired on 8.12., so the check can be any age), and 'ispod 30k' when the
    KNOWN mcap is under the rule (the row stays, with its number, so the drop is visible; nothing is bought from this
    page). An unknown mcap gets no mark."""
    from hype.tokenstatus import market_cell
    now = now or time.time()
    txt, val, cls = market_cell(status, mcap, now)
    st = status or {}
    if st.get("has_pair") and st.get("checked_ts") and now - st["checked_ts"] > STALE_MARKET_S:
        # 8.12. (revizija, pravila): plain words, no module name and no Autopilot (off since 27.11.); no cadence, the
        # job that refreshed it (tokenstatus) is retired in run_sched.RETIRED
        txt += (f' <small class=mut title="Zadnja tržišna provjera {ago(st["checked_ts"])[0]}. Ta se provjera više ne '
                f'ponavlja redovito, pa broj može kasniti za tržištem.">{esc(ago(st["checked_ts"])[0])}</small>')
    if val is not None and 0 < val < RULE_MCAP:
        txt += ' <span class="b warn" title="Ispod $30k: pravilo ga ne analizira ni ne kupuje">ispod 30k</span>'
    return txt, val, cls


def _why(r):
    try:
        from ui.radar import reasons
        why = reasons(r["features"], r["det"])[:2]
    except Exception:
        why = []
    if not why:
        why = [t for p, t in r["conf_parts"] if p > 0][:2]
    return ("<ul class=r>" + "".join(f"<li class=good>{esc(w)}</li>" for w in why) + "</ul>") if why else "<span class=mut>–</span>"


def _checks(r):
    return " ".join(badge(("✓ " if ok else "✗ ") + lab, "good" if ok else "bad") for lab, ok, _ in r["checks"] if ok is not None)


def _status():
    """7.11.: hype/tokenstatus rows: exact pair page, dead tokens, fresh market caps."""
    try:
        from hype import tokenstatus
        from ui import data as _d
        return tokenstatus.read(_d.HYPE_DB)
    except Exception:  # noqa: BLE001
        return {}


def _main_table(rows, tid, empty, st=None, now=None):
    """The old table (one row per token, every column). 10.11.: the page shows rows (token_rows) instead; kept for
    callers and tests that still want the table."""
    from ui import confidence
    st = st if st is not None else _status()
    now = now or time.time()
    # 9.11. (audit P83/P84): "Zadnji signal" is the newest signal / rug check / candidate, not the market check;
    # the market check's age sits in the Mcap cell when it is older than 15 min
    return table(["Token", ("Confidence", "n"), ("Mcap", "n"), ("Likv.", "n"), ("Zašto", "wrap"), "Rug", "Zadnji signal"],
                 [[tlink(r["token"], r["symbol"], st.get(r["token"])), (confidence.badge_html(r["conf"]), r["conf"], "n"),
                   market(st.get(r["token"]), r["mcap"], now),
                   usd((st.get(r["token"]) or {}).get("liq") if (st.get(r["token"]) or {}).get("has_pair") else r["liq"]),
                   (_why(r), "", "wrap"), rugcell(r), ago(r["last_seen"])] for r in rows], tid, empty,
                 mints=[r["token"] for r in rows])


# ---------- 10.11.: calm rows (prijedlog 3.2 / 4.2) ----------------------------------------------------------------

def plural(n, one, few, many):
    """Croatian noun form after a number: plural(21, "token", "tokena", "tokena") -> "token"."""
    n = abs(int(n or 0))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def analysed_line(n24, zone):
    """Subtitle: "21 token analiziran u zadnja 24 h · 3 blizu cijene iz analize" (the zone part only when there is one)."""
    out = f"{R.num(n24)} {plural(n24, 'token', 'tokena', 'tokena')} {plural(n24, 'analiziran', 'analizirana', 'analizirano')} u zadnja {ACTIVE_H} h"
    return out + (f" · {zone} blizu cijene iz analize" if zone else "")


def _smart_n(n):
    return f"{n} smart {'wallet' if plural(n, 1, 2, 3) == 1 else 'walleta'}"


def shorten(s):
    """One short reason out of a radar / confidence sentence: "Novac ulazi brzo: volumen ..." -> "Novac ulazi brzo",
    "3 provjerenih smart walleta je među prvim kupcima." -> "3 smart walleta" (maketa: kratki razlog, ostalo na dodir)."""
    s = (s or "").strip()
    m = re.match(r"^(\d+) provjeren\w* smart walleta", s)
    if m:
        return _smart_n(int(m.group(1)))
    if s.startswith("Praćeni influenceri su ga objavili"):
        return "Zvali influenceri na X-u"
    m = re.match(r"^Cijena raste: (?:oko )?\+(\d+)%", s)
    if m:
        return f"Cijena +{m.group(1)}{R.NBSP}% u 1 h"
    if s.startswith("Ime je upravo trending"):
        return "Trending tema na X-u"
    if s.startswith("Hype ocjena"):
        m = re.match(r"^Hype ocjena (\d+)", s)
        return f"Hype ocjena {m.group(1)}" if m else "Hype ocjena"
    return re.split(r"[:(„]", s)[0].strip().rstrip(".").strip()


def short_reason(r):
    """The strongest reason of a token row in a few words (radar.reasons first, then a positive confidence part)."""
    try:
        from ui.radar import reasons
        why = reasons(r.get("features") or {}, r.get("det") or {})
    except Exception:  # noqa: BLE001
        why = []
    for w in why + [t for p, t in (r.get("conf_parts") or []) if p > 0]:
        s = shorten(w)
        if s:
            return s
    return ""


def rug_word(r):
    """'oprez', 'prolazi' or '' from the rug filter and the fresh check of a recommended token (topcheck)."""
    rv = ((r.get("rug") or {}).get("verdict") or "").upper()
    tv = ((r.get("top") or {}).get("verdict") or "").lower()
    if rv == "OPREZ" or tv == "oprez":
        return "oprez"
    if rv == "PROLAZI" or tv == "prolazi":
        return "prolazi"
    return ""


def mcap_now(r, st):
    """(mcap, liq): the fresher of the token status pass (DexScreener, every 6 h) and the token's last signal."""
    s = st or {}
    sig_ts = r.get("signal_ts") or r.get("last_seen") or 0
    if s.get("has_pair") and s.get("mcap") and (s.get("checked_ts") or 0) >= sig_ts:
        return s["mcap"], s.get("liq") or r.get("liq")
    return r.get("mcap") or (s.get("mcap") if s.get("has_pair") else None), r.get("liq") or (s.get("liq") if s.get("has_pair") else None)


def zone_tokens(hype_db, now=None, picks=None):
    """{mint: mcap0} of today's suggestion (Pregled box, prijedlog_log: one row per token per UTC day, a few rows a
    day) shown in the last 24 h. picks: test seam."""
    if picks is not None:
        return dict(picks)
    now = now or time.time()
    try:
        from ui import data as _d
        rows = _d.q(hype_db, "SELECT token, mcap0 FROM prijedlog_log WHERE ts >= ? ORDER BY ts", (int(now - 86400),))
    except Exception:  # noqa: BLE001
        return {}
    return {r["token"]: r["mcap0"] for r in rows if r.get("mcap0")}


def in_zone(mcap, mcap0):
    """Same rule as the Pregled box (prijedlog.js): still near the analysis mcap, not run away, not falling."""
    if not mcap or not mcap0:
        return False
    x = mcap / mcap0
    return ZONE_LO < x < ZONE_HI


def token_row(r, st=None, now=None, reason=None, why_warn=None):
    """One token as a calm row (Html). On a phone: symbol, reason + age left, pouzdanost + mcap right. On a computer
    the same row shows Likv., Rug and Zadnji signal as columns. data-* carry what the sort / filter sheet needs."""
    now = now or time.time()
    mc, lq = mcap_now(r, st)
    rw = rug_word(r)
    why = reason if reason is not None else short_reason(r)
    age = R.ago(r.get("last_seen"), now)
    f = r.get("features") or {}
    sm = len((r.get("det") or {}).get("smart_buyers") or []) or (1 if f.get("smart_money") else 0)
    small = bool(mc) and 0 < mc < RULE_MCAP
    warn = why_warn or ("Rug: oprez" if rw == "oprez" else None)
    if warn:
        wtxt = R.cat(R.raw(f'<span class="ms-warn">{esc(warn)}</span>'),
                     R.raw(f'<span class="tk-dk"> · {esc(why)}</span>') if why else "",
                     R.raw(f'<span class="tk-ph"> · {esc(age)}</span>'))
    else:
        wtxt = R.cat(why or "", R.raw(f'<span class="tk-ph">{" · " if why else ""}{esc(age)}</span>'))
    sym = r.get("symbol") or (r["token"][:4] + "…" + r["token"][-4:])
    attrs = (f'data-s="{esc((sym + " " + r["token"]).lower())}" data-cf="{int(r.get("conf") or 0)}" '
             f'data-sn="{int(r.get("sansa") or 0)}" data-ts="{int(r.get("last_seen") or 0)}" data-mc="{int(mc or 0)}" '
             f'data-h1="{round(200 * (f.get("momentum") or 0))}" data-rug="{1 if rw == "oprez" else 0}" data-sm="{sm}"')
    mct = R.usd(mc) if mc else R.DASH
    return R.raw(
        f'<a class="tk-r" href="/token/{esc(r["token"])}" {attrs}>'
        f'<span class="tk-n" translate=no>{esc(sym)}</span><span class="tk-w">{wtxt}</span>'
        f'<span class="tk-c">{int(r.get("conf") or 0)}</span>'
        f'<span class="tk-m{" ms-warn" if small else ""}"'
        + (' title="Ispod 30k $: pravilo ga ne analizira ni ne kupuje"' if small else "")
        + f'>{esc(mct)}</span>'
        f'<span class="tk-l" data-col="l">{esc(R.usd(lq) if lq else R.DASH)}</span>'
        f'<span class="tk-g{" ms-warn" if rw == "oprez" else ""}" data-col="g">{esc(rw or R.DASH)}</span>'
        f'<span class="tk-t" data-col="t">{esc(age)}</span><span class="ms-chev" aria-hidden="true"></span></a>')


def _group(title, note, rows_html, gid):
    head = f'<div class="tk-sec"><b>{esc(title)}</b>{" · " + esc(note) if note else ""}</div>'
    return R.raw(f'<div class="tk-grp" id="{gid}">{head}<div class="tk-list">{"".join(rows_html)}</div></div>')


def _more(title, note, rows_html, mid):
    """A folded group one tap below the list (same rows): odbačeni, uz evente, stariji."""
    if not rows_html:
        return ""
    return (f'<details class="tk-more" id="{mid}"><summary class="tk-foot"><span>{esc(title)} · {len(rows_html)}'
            + (f' <span class="mut">({esc(note)})</span>' if note else "")
            + f'</span><span class="ms-chev" aria-hidden="true"></span></summary><div class="tk-list">{"".join(rows_html)}</div></details>')


def rejected_reason(r):
    """Why a token is off the list, in a few words (odbačeni)."""
    if r.get("collapse"):
        return "Srušio se"
    rv = ((r.get("rug") or {}).get("verdict") or "").upper()
    if rv == "ODBAČEN":
        return "Rug: odbačen"
    if rv == "VISOK RIZIK":
        return "Rug: visok rizik"
    if ((r.get("top") or {}).get("verdict") or "") == "pao":
        return "Pao na provjeri sigurnosti"
    if (r.get("tier") or {}).get("t0") == "pad":
        return "Pao na mehanici ruga"
    return "Odbačen"


HEAD = ('<div class="tk-head"><button type="button" class="tk-sort" data-sheet aria-haspopup="dialog">'
        '<span id="tk-sortlbl">Poredano po pouzdanosti</span></button>'
        '<span class="tk-p">pouzdanost · mcap</span>'
        # 10.11. (prijedlog 3.2: "na računalu tooltip na zaglavlju stupca"): one sentence per column instead of an ⓘ
        '<button type="button" class="tk-h tk-hc" data-k="cf" title="Pouzdanost 0 do 100: koliko se neovisni izvori '
        'slažu (hype, smart walleti, KOL-ovi, X, rug). Dodir poreda po njoj.">Pouzdanost</button>'
        '<button type="button" class="tk-h tk-hm" data-k="mc" title="Tržišna vrijednost sada (ili zadnji '
        'signal). Ispod 30k $ se ne analizira ni ne kupuje.">Mcap</button>'
        '<span class="tk-h tk-hl" data-col="l" title="Likvidnost para: koliko se može kupiti i prodati bez velikog '
        'pomaka cijene.">Likv.</span><span class="tk-h tk-hg" data-col="g" title="Rug filter i svježa provjera '
        'preporučenih tokena: prolazi ili oprez.">Rug</span>'
        '<button type="button" class="tk-h tk-ht" data-k="ts" data-col="t" title="Zadnji signal, rug provjera ili '
        'kandidat za demo.">Zadnji signal</button><span></span></div>')

SEARCH = ('<form class="tk-fld" action="/trazi" role="search" autocomplete="off" id="tk-f">'
          '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/></svg>'
          '<input id="tk-q" name="q" type="search" placeholder="Simbol ili adresa" aria-label="Simbol ili adresa" '
          'enterkeyhint="search" autocapitalize="none" spellcheck="false"></form>')

SORTS = [("cf", "Pouzdanost"), ("sn", "Šansa za skok"), ("ts", "Zadnji signal"), ("mc", "Mcap"), ("h1", "Rast 1 h")]


def sheet():
    """The "Poredaj i filtriraj" sheet (one control instead of Sortiraj, Tablica and Stupci on the phone)."""
    opts = "".join(f'<button type="button" class="tk-o" data-k="{k}">{esc(t)}<span class="tk-ck"></span></button>'
                   for k, t in SORTS)
    sw = ('<label class="tk-o">Rug: oprez<input type="checkbox" class="tk-sw" id="tk-rug" checked></label>'
          '<label class="tk-o">Samo sa smart walletima<input type="checkbox" class="tk-sw" id="tk-sm"></label>')
    return (f'<dialog class="tk-sheet" id="tk-sheet" aria-label="Poredaj i filtriraj"><div class="tk-grab"></div>'
            f'<div class="tk-sh">Poredaj i filtriraj</div><div class="tk-gl">Poredaj po</div><div class="tk-grp2">{opts}</div>'
            f'<div class="tk-gl">Prikaži</div><div class="tk-grp2">{sw}</div>'
            '<button type="button" class="tk-done" data-close>Gotovo</button></dialog>')


# the bottom sheet (Poredaj i filtriraj here, Kupi on the token page): one look for both, values from tokeni-popis.html
SHEET_CSS = """
.tk-sheet{border:0;padding:10px 12px 18px;background:var(--soft);border-radius:18px 18px 0 0;width:100%;max-width:520px;margin:auto auto 0;color:var(--fg)}
.tk-sheet::backdrop{background:rgba(11,18,32,.35)}
.tk-grab{width:36px;height:5px;border-radius:3px;background:var(--line2);margin:2px auto 12px}
.tk-sh{font-size:17px;font-weight:600;text-align:center;margin:0 0 12px}
.tk-gl{font-size:13px;color:var(--mut);margin:0 4px 6px}
.tk-grp2{background:#fff;border-radius:12px;overflow:hidden;margin:0 0 12px}
.tk-o{all:unset;box-sizing:border-box;display:flex;justify-content:space-between;align-items:center;width:100%;min-height:46px;padding:0 14px;font-size:17px;cursor:pointer}
.tk-o+.tk-o{border-top:1px solid var(--line)}
.tk-o.on .tk-ck{width:12px;height:7px;border-left:2px solid var(--acc);border-bottom:2px solid var(--acc);transform:rotate(-45deg);margin:-4px 4px 0 0}
.tk-sw{appearance:none;-webkit-appearance:none;flex:none;width:43px;height:26px;border-radius:999px;background:var(--line2)!important;border:0!important;position:relative;margin:0;padding:0;cursor:pointer;transition:background .15s}
.tk-sw::after{content:"";position:absolute;top:2px;left:2px;width:22px;height:22px;border-radius:50%;background:#fff;box-shadow:0 2px 4px rgba(0,0,0,.2);transition:left .15s}
.tk-sw:checked{background:var(--good)!important}.tk-sw:checked::after{left:19px}
.tk-done{all:unset;box-sizing:border-box;display:block;width:100%;text-align:center;background:var(--fg);color:#fff;border-radius:12px;padding:12px;font-size:17px;font-weight:600;cursor:pointer}
@media(min-width:900px){.tk-sheet{margin:auto;border-radius:18px}}
"""

CSS = """<style>
.tk-fld{display:flex;align-items:center;gap:8px;background:var(--soft);border-radius:11px;padding:0 12px;margin:14px 0 0}
.tk-fld:focus-within{background:var(--card);box-shadow:0 0 0 1px var(--acc),0 0 0 4px rgba(79,70,229,.12)}
.tk-fld svg{width:17px;height:17px;fill:none;stroke:var(--mut);stroke-width:2;stroke-linecap:round;flex:none}
.tk-fld input{flex:1;min-width:0;border:0!important;background:none!important;font-size:17px;padding:9px 0;color:var(--fg);outline:none;box-shadow:none}
.tk-fld input::placeholder{color:var(--mut)}
.tk-head{display:flex;justify-content:space-between;align-items:baseline;font-size:15px;color:var(--mut);padding:18px 0 8px;border-bottom:1px solid var(--line)}
.tk-head button{all:unset;cursor:pointer}
.tk-head .tk-sort{color:var(--acc);font-weight:500;text-align:left}.tk-sort::after{content:"";display:inline-block;width:6px;height:6px;border-right:1.5px solid var(--acc);border-bottom:1.5px solid var(--acc);transform:rotate(45deg);margin:0 0 3px 7px}
.tk-head .tk-h,.tk-h{display:none}
.tk-sec{font-size:15px;font-weight:600;color:var(--mut);margin:26px 0 0;padding:0 0 6px;border-bottom:1px solid var(--line)}
.tk-sec b{color:var(--fg)}
.tk-r{display:grid;grid-template-columns:minmax(0,1fr) auto 14px;grid-template-areas:"n c v" "w m v";column-gap:12px;align-items:center;padding:11px 0;border-bottom:1px solid var(--line);min-height:64px;color:var(--fg);text-decoration:none}
.tk-list>.tk-r:last-child{border-bottom:0}
.tk-r[hidden],.tk-grp[hidden],.tk-more[hidden],.tk-empty[hidden]{display:none!important}
#tk-root .ms-hint a{text-decoration:none}
.tk-r:hover .tk-n{color:var(--acc)}
.tk-n{grid-area:n;font-size:17px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tk-w{grid-area:w;font-size:15px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}
.tk-c{grid-area:c;text-align:right;font-size:17px;font-weight:600;font-variant-numeric:tabular-nums}
.tk-m{grid-area:m;text-align:right;font-size:15px;color:var(--mut);white-space:nowrap;font-variant-numeric:tabular-nums}
.tk-m.ms-warn{color:var(--warn-t,#b45309)}
.tk-l,.tk-g,.tk-t,.tk-dk{display:none}
.tk-r .ms-chev{grid-area:v}
.tk-foot{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 0;border-top:1px solid var(--line);margin:18px 0 0;font-size:15px;color:var(--mut);cursor:pointer;list-style:none}
.tk-foot::-webkit-details-marker{display:none}.tk-more[open] .tk-foot .ms-chev{transform:rotate(135deg)}
.tk-more+.tk-more .tk-foot{margin-top:0}
.tk-empty{text-align:center;padding:26px 6px 18px}.tk-empty b{display:block;font-size:17px;font-weight:600}
.tk-empty p{font-size:15px;color:var(--mut);margin:6px 0 12px;line-height:1.4}.tk-empty a,.tk-empty button{all:unset;cursor:pointer;font-size:15px;color:var(--acc);font-weight:500}
__SHEET__@media(min-width:900px){
 .tk-r,.tk-head{display:grid;grid-template-columns:var(--gc-cols,minmax(0,1fr) 96px 92px 92px 92px 112px 14px);column-gap:16px}
 .tk-r{grid-template-areas:none}.tk-r>*{grid-area:auto}
 .tk-n{grid-column:1;grid-row:1}.tk-w{grid-column:1;grid-row:2}
 .tk-c,.tk-m,.tk-l,.tk-g,.tk-t{display:block;grid-row:1/3;text-align:right}
 .tk-m{font-size:17px;color:var(--fg)}.tk-l,.tk-g,.tk-t{font-size:15px;color:var(--mut)}.tk-g.ms-warn{color:var(--warn-t,#b45309)}
 .tk-r .ms-chev{grid-area:auto;grid-row:1/3;justify-self:end}
 .tk-ph{display:none}.tk-dk{display:inline}
 .tk-head{align-items:end;font-size:13px}.tk-p{display:none}.tk-head .tk-h{display:block;text-align:right}
 .tk-head button.tk-h:hover{color:var(--fg)}
}
</style>""".replace("__SHEET__", SHEET_CSS)

JS = r"""<script>(()=>{
const q=document.getElementById('tk-q'),root=document.getElementById('tk-root');if(!root)return;
const rows=[...root.querySelectorAll('.tk-r')],grps=[...root.querySelectorAll('.tk-grp,.tk-more')];
const MINT=/^[1-9A-HJ-NP-Za-km-z]{32,44}$/,LBL={cf:'pouzdanosti',sn:'šansi za skok',ts:'zadnjem signalu',mc:'mcapu',h1:'rastu 1 h'};
const get=k=>{try{return localStorage.getItem(k)}catch(e){return null}},put=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};
let key=get('tk_sort')||'cf';if(!LBL[key])key='cf';
const rug=document.getElementById('tk-rug'),sm=document.getElementById('tk-sm'),empty=document.getElementById('tk-none');
if(rug)rug.checked=get('tk_rug')!=='0';if(sm)sm.checked=get('tk_sm')==='1';
function apply(){const s=(q&&q.value||'').trim().toLowerCase();let shown=0;
 grps.forEach(g=>{const l=g.querySelector('.tk-list'),rs=[...l.children];
  rs.sort((a,b)=>(+b.dataset[key]||0)-(+a.dataset[key]||0)||(+b.dataset.cf||0)-(+a.dataset.cf||0)).forEach(r=>l.appendChild(r));
  let n=0;rs.forEach(r=>{const ok=(!s||r.dataset.s.indexOf(s)>=0)&&(!rug||rug.checked||r.dataset.rug!=='1')&&(!sm||!sm.checked||+r.dataset.sm>0);
   r.hidden=!ok;if(ok)n++});g.hidden=!n;shown+=n;
  // the folded groups (odbačeni, uz evente, stariji) open while a search finds something in them
  if(g.tagName==='DETAILS'){if(s&&n&&!g.open){g.open=true;g.dataset.auto=1}else if(!s&&g.dataset.auto){g.open=false;delete g.dataset.auto}}});
 const lb=document.getElementById('tk-sortlbl');if(lb)lb.textContent='Poredano po '+LBL[key];
 document.querySelectorAll('.tk-o[data-k]').forEach(o=>o.classList.toggle('on',o.dataset.k===key));
 if(empty){empty.hidden=!!shown||!rows.length;const t=empty.querySelector('[data-q]');if(t)t.textContent=s?'Nema tokena "'+q.value.trim()+'" na popisu':'Nijedan token ne prolazi filtar'}}
if(q){q.addEventListener('input',apply);document.getElementById('tk-f').addEventListener('submit',e=>{const v=q.value.trim();
 if(MINT.test(v)){e.preventDefault();location.href='/token/'+v;return}
 const vis=rows.filter(r=>!r.hidden);if(v&&vis.length===1){e.preventDefault();location.href=vis[0].getAttribute('href')}})}
const sh=document.getElementById('tk-sheet');
document.querySelectorAll('[data-sheet]').forEach(b=>b.addEventListener('click',()=>{if(sh&&sh.showModal)sh.showModal()}));
if(sh){sh.addEventListener('click',e=>{if(e.target===sh||e.target.closest('[data-close]'))sh.close();
  const o=e.target.closest('.tk-o[data-k]');if(o){key=o.dataset.k;put('tk_sort',key);apply()}});
 [rug,sm].forEach(c=>c&&c.addEventListener('change',()=>{put('tk_rug',rug.checked?'1':'0');put('tk_sm',sm.checked?'1':'0');apply()}))}
document.querySelectorAll('.tk-head button[data-k]').forEach(b=>b.addEventListener('click',()=>{key=b.dataset.k;put('tk_sort',key);apply()}));
const cl=document.getElementById('tk-clear');if(cl)cl.addEventListener('click',()=>{q.value='';if(rug)rug.checked=true;if(sm)sm.checked=false;put('tk_rug','1');put('tk_sm','0');apply();q.focus()});
apply();
const age=document.getElementById('tk-age');if(age){const t=+age.dataset.ts,f=()=>{const m=Math.max(0,Math.round((Date.now()/1e3-t)/60)),
 nx=Math.max(1,Math.round((t+(+age.dataset.every)-Date.now()/1e3)/60));
 age.textContent=(m<1?'Osvježeno upravo sada':'Osvježeno prije '+m+' min')+(t+(+age.dataset.every)>Date.now()/1e3?', sljedeće za '+nx+' min.':', sljedeće uskoro.')};f();setInterval(f,30000)}
})()</script>"""


def cols_tool():
    """'Stupci' for the token rows on a computer (ui/cols.py does it for tables; these rows are a grid)."""
    from ui import cols
    return cols.grid_chooser("tk-root", [("l", "Likv.", "92px"), ("g", "Rug", "92px"), ("t", "Zadnji signal", "112px")],
                             fixed_left="minmax(0,1fr) 96px 92px")


# 28.12. (vlasnik: "Cilj je sada strogo filtrirati da ostane top 20 meme coinova"): the three views of one short list (kvaliteta/top20.py through
# ui/midcaplist.load20), the row under the top bar (ui/html.RED). The views "Novi" and "BNB" left it (redirect_for)
TAB_KEYS = ("najveci", "raspon", "skok")
# 14.12. (val 2, spoji-tokeni): the two-button network pill "Solana | BNB Chain" over the two app lists (/tokens,
# /bnb/tokeni). False: no pill is printed (this one word is the owner's choice). A single
# token's page never has the pill, whatever this says (owner, 8.12.).
MREZA_PILL = False


# shown once per browser on the first visit (rule: friends use the app without explanation), then never again.
# 10.11. (Jure, prijedlog 3.2): no longer on Tokeni ("Dobro došao" → samo prvi posjet, na Pregledu); kept for Pregled.
HELLO = ("<div class=card id=hello hidden><b>Dobro došao.</b><ol style='margin:6px 0 8px;padding-left:20px'>"
         "<li><b>Tokeni</b>: najbolji prijedlozi, najjači gore.</li>"
         "<li><b>Influenceri</b>: tko stvarno pogađa i što je upravo zvao.</li>"
         "<li><b>Novčanici</b>: tko je upravo kupio ili prodao.</li></ol>"
         "<span class=mut>Dodirni ⓘ uz broj za objašnjenje.</span> <button type=button class=sm id=hello-ok>U redu</button></div>"
         "<script>(()=>{const h=document.getElementById('hello');try{if(localStorage.getItem('ms_hello'))return}catch(e){return}"
         "h.hidden=false;document.getElementById('hello-ok').onclick=()=>{h.hidden=true;try{localStorage.setItem('ms_hello','1')}catch(e){}}})()</script>")


def _strong_rows(n=5):
    """[(mint, symbol, score, mcap, why)] of the "jaki" list from the long-term layer (dugo.db)."""
    try:
        from dugo import store as dstore
        con = dstore.ro()
        if con is None:
            return []
        try:
            return [tuple(r) for r in con.execute(
                """SELECT s.mint, t.symbol, s.score, s.mcap, s.why FROM snap s JOIN tokens t
                ON t.mint=s.mint WHERE s.kind='jaki' AND s.day=(SELECT MAX(day) FROM snap) ORDER BY s.rank LIMIT ?""",
                (n,)).fetchall()]
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001 - a side box must not break the page
        print(f"tokeni: jaki tokeni: {type(e).__name__}: {e}")
        return []


def _strong(n=5):
    """Top of the "jaki" list from the long-term layer (dugo.db): older, bigger tokens with steady volume and holders.
    10.11. (prijedlog 4.2: "Jaki i Dugoročni koriste isti redak"): rows, the score right and the mcap under it."""
    rows = _strong_rows(n)
    if not rows:
        return ""
    return R.rows([R.row(sym or (m[:4] + "…" + m[-4:]), reason=why or None, value=R.num(sc), sub=R.usd(mc),
                         href=f"/token/{m}") for m, sym, sc, mc, why in rows])


def _page_jaki():
    strong = _strong(n=50)
    body = (R.top("Tokeni", "Stariji tokeni sa stalnim volumenom, jednom dnevno")
            + (R.colhead("Token", "ocjena · mcap") + strong if strong else
               '<div class="tk-empty"><b>Popis jakih tokena još se slaže</b><p>Slaže se jednom dnevno iz dnevnih cijena.</p>'
               '<a href="/tokens">Pogledaj Nove</a></div>'))
    return "Tokeni", f'{CSS}<div class="ms-page ms-wide">{body}</div>'


def page_novi(qs, view="novi", now=None, rows=None, st=None, picks=None):
    """The old /tokens (Novi) and /tokens/jaki views (microcap candidates from the hype scanner, off since 15.11.).
    19.11.: no longer routed (run_ui redirects the old views to /tokens); kept for its callers and tests.
    rows / st / picks: test seams (token_rows, token status, today's suggestion)."""
    if view == "jaki":
        return _page_jaki()
    now = now or time.time()
    t = time.time()
    rows = rows if rows is not None else overview.token_rows()
    from ui import data as _d
    _d.stage("/tokens token_rows", t)
    day = now - ACTIVE_H * 3600
    good = [r for r in rows if overview.relevant(r)]
    active = sorted([r for r in good if r["last_seen"] >= day], key=lambda r: (r.get("conf") or 0, r.get("sansa") or 0),
                    reverse=True)
    older = sorted([r for r in good if r["last_seen"] < day], key=overview._rank, reverse=True)
    event = [r for r in rows if r["events"] and not overview.bad(r)]
    rejected = sorted([r for r in rows if overview.bad(r) and r["last_seen"] >= day], key=lambda r: -r["last_seen"])
    n24 = sum(1 for r in rows if r["last_seen"] >= day)
    st = st if st is not None else _status()
    zmap = zone_tokens(_d.HYPE_DB, now, picks)
    zone = [r for r in active if r["token"] in zmap and in_zone(mcap_now(r, st.get(r["token"]))[0], zmap[r["token"]])]
    zset = {r["token"] for r in zone}
    rest = [r for r in active if r["token"] not in zset]

    # 10.11. (Jure, prijedlog 3.2 i 5.1): "Prijedlog za danas" (prijedlog.box) lives only on Pregled; Tokeni start
    # with their own list (on the phone the first token used to come only on the second screen)
    b = [CSS, '<div class="ms-page ms-wide" id="tk-root">', R.top("Tokeni", analysed_line(n24, len(zone))),
         SEARCH, cols_tool(), HEAD]
    if zone:
        b.append(_group("Blizu cijene iz analize", "danas izdvojeni", [token_row(r, st.get(r["token"]), now) for r in zone], "tk-zona"))
    if rest:
        b.append(_group("Ostali" if zone else "Kandidati", f"{len(rest)}", [token_row(r, st.get(r["token"]), now) for r in rest],
                        "tk-ostali"))
    if not active:
        b.append('<div class="tk-empty"><b>Trenutno nema novih tokena</b><p>Nijedan novi bondani token iznad 30k $ nije '
                 f'prošao provjere u zadnja {ACTIVE_H} h. Skeniramo svake {SCAN_MIN} min.</p>'
                 '<a href="/tokens/jaki">Pogledaj Jake</a></div>')
    # search or filters without a match (prijedlog 4.2, stanje 3)
    b.append('<div class="tk-empty" id="tk-none" hidden><b data-q>Nema tokena na popisu</b><p>Popis ima samo analizirane '
             'tokene. Zalijepi adresu i otvorit ćemo bilo koji token s provjerom ruga.</p>'
             '<button type="button" id="tk-clear">Očisti traženje</button></div>')
    b.append(_more("Odbačeni", "rug ili pao na provjeri",
                   [token_row(r, st.get(r["token"]), now, why_warn=rejected_reason(r)) for r in rejected], "tk-odb"))
    b.append(_more("Uz evente", None,
                   [token_row(r, st.get(r["token"]), now, reason=f'{e["event"]} · {e["event_date"]}')
                    for r in event for e in r["events"][:1]], "tk-ev"))
    b.append(_more(f"Stariji od {ACTIVE_H} h", "nisu viđeni u zadnja 24 h",
                   [token_row(r, st.get(r["token"]), now) for r in older], "tk-st"))
    b.append(f'<p class="ms-hint" style="margin-top:14px"><span id="tk-age" data-ts="{int(now)}" data-every="{WARM_S}">Popis od '
             f'{time.strftime("%H:%M", time.localtime(now))}, osvježava se svakih {WARM_S // 60} min.</span> '
             '<a class="ms-acc" href="/pojmovnik#confidence">Što znači pouzdanost</a></p>')
    b.append(sheet() + "</div>" + JS)
    return "Tokeni", "".join(b)


# ---------- 19.11.: what the tool follows now (ui/midcaplist) ------------------------------------------------------

EMPTY = "Popis se puni: prvi podaci nakon sljedećeg osvježavanja."
# 20.11. (market/trziste.py): the tokens against BTC, Fear & Greed and the meme platforms' volume
# 21.12. (val 2, integration): that analysis is now the closed last block of /trziste (ui/trziste.blok), which arrives
# open when a range is asked for, so the link goes straight to it, as the block on a token's page does
TRZISTE_LINK = ('<p class="ms-hint r-pri"><a class="ms-acc" href="/trziste?d=90#trziste-tokeni">Tržište i tokeni</a>: prate li tokeni BTC, i kad se '
                'događaju skokovi i padovi.</p>')

# 22.12.: for every role (the page it opens is public)
LONGTAIL_LINK = ('<p class="ms-hint"><a class="ms-acc" href="/hr/prezivljavanje-nakon-bondanja">Preživljavanje nakon '
                 'bondanja</a>: koliko pump.fun, letsbonk i bags tokena živi 1 h, 24 h i 7 dana nakon bondanja.</p>')


def _date(ts):
    return time.strftime("%d.%m.", time.localtime(ts)).lstrip("0")


def pump_phrase(p):
    """"+140 % za 2 dana, 12.11." (rise from the start of the jump to its peak, how long, the day it started). 28.12.: "za", because "u 5 h" reads as
    five o'clock, and a phrase of single letters never reaches the English dictionary (ui/i18n.wants)."""
    if not p or p.get("pct") is None:
        return ""
    dur = max(0, (p.get("peak_ts") or p["t0"]) - p["t0"])
    if dur < 3600:
        span = "za 1 h"
    elif dur < 86400:
        span = f"za {int(round(dur / 3600))} h"
    else:
        d = int(round(dur / 86400))
        span = f"za {d} {'dan' if d % 10 == 1 and d % 100 != 11 else 'dana'}"
    return f"{R.pct(p['pct'])} {span}, {_date(p['t0'])}"


def groups_phrase(n):
    """"prije skoka kupile 3 skupine novčanika" (only when insajderi knows of at least one)."""
    if not n:
        return ""
    if n % 10 == 1 and n % 100 != 11:
        return f"prije skoka kupila {n} skupina novčanika"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"prije skoka kupile {n} skupine novčanika"
    return f"prije skoka kupilo {n} skupina novčanika"


def answer(d):
    """What the list is, in one sentence: on a phone its rows have to start on the first screen. How it changes stands closed under them (promjena)."""
    n = len(d.get("tokens") or [])
    return f"{n} Solana meme coina s najviše stvarnog prometa i vrijednosti. Nije savjet za kupnju." if n else prazno(d)


def prazno(d):
    """Why no token is shown."""
    return "Trenutno nijedan praćeni token nije prošao provjeru." if d.get("skriveno") else EMPTY


# (the words of one name, of several names, of 2 to 4 tokens and of more; in English)
SMJER = (("usli", ("ušao je", "ušli su", "ušla su", "ušlo je"), "came in"), ("izasli", ("izašao je", "izašli su", "izašla su", "izašlo je"), "left"))
PRAVILO = ("Popis se mijenja polako: token obično ulazi ili izlazi tek kad promjena traje tjedan dana. Odmah izlazi samo onaj kojem se cijena sruši, koji se preseli na "
           "drugu mrežu ili ne prođe našu provjeru.",
           "The list changes slowly: a token usually comes in or leaves only when the change has lasted a week. Only one whose price crashes, that moves to another "
           "network or that does not pass our check leaves at once.")


def _niz(xs, veza):
    """["A", "B", "C"] and " i " -> "A, B i C"."""
    return veza.join(filter(None, (", ".join(xs[:-1]), *xs[-1:])))


def promjena(p, sve):
    """What happened on the last day the list changed, (Croatian, English); up to three tokens by name. p: kvaliteta/top20.promjena(), sve: "popis" of
    ui/midcaplist.load20. Of the day the list began it says what became of all the tokens shown until then, with the numbers of the closed lists beside it."""
    from kvaliteta import top20
    hr, en = [], []
    if p.get("prije"):
        d, novi, k, v = datum(p["dan"]), p["usli"], len(top20.popis(status=top20.KLUPA, sve=sve)), len(top20.izasli(sve))
        if novi:
            hr.append(f"Novi {'su' if novi[1:] else 'je'} {_niz(novi, ' i ')}")
            en.append(f"{_niz(novi, ' and ')} {'are' if novi[1:] else 'is'} new")
        if k:
            hr.append(f"{k} {plural(k, 'je', 'su', 'ih je')} blizu popisa")
            en.append(f"{k} {'is' if k == 1 else 'are'} close to the list")
        if v:
            hr.append(f"{v} {plural(v, 'je izašao', 'su izašla', 'je izašlo')}")
            en.append(f"{v} left")
        return (f"Od {d[0]} pratimo samo {top20.MJESTA} tokena, prije ih je bilo {p['prije']}." + (f" {_niz(hr, ', a ')}." if hr else ""),
                f"Since {d[1]} we follow only {top20.MJESTA} tokens; before there were {p['prije']}." + (f" {_niz(en, ' and ')}." if en else ""))
    for x, (jedan, vise, dva, pet), left in SMJER:
        n = len(p[x])
        if n > 3:
            hr.append(f"{plural(n, jedan, dva, pet)} {n} {plural(n, 'token', 'tokena', 'tokena')}")
            en.append(f"{n} tokens {left}")
        elif n:
            hr.append(f"{jedan if n == 1 else vise} {_niz(p[x], ' i ')}")
            en.append(f"{_niz(p[x], ' and ')} {left}")
    hr = _niz(hr, ", a ")
    return f"{hr[:1].upper()}{hr[1:]}.", f"{_niz(en, ' and ')}."


def rubovi(d):
    """Closed under the list: when it last changed and how it changes, who is near it, and who left, when and why. d: ui/midcaplist.load20()."""
    from kvaliteta import top20
    from ui import zakljucci as Z
    sve, p, out = d.get("popis") or {}, d.get("promjena"), ""
    pun = len(top20.popis(sve=sve)) >= top20.MJESTA
    if p:
        dan = "".join(f'<i class="zk-{j}" translate=no>{x}</i>' for j, x in zip(("hr", "en"), datum(p["dan"])))
        out = (f'<details class="mc-rub"><summary><span>Zadnja promjena popisa</span> {dan}</summary>'
               + "".join(Z.tekst(dict(zip(("hr", "en"), x))) for x in (promjena(p, sve), PRAVILO)) + "</details>")
    for naslov, rows, uvod in (("Blizu popisa", top20.popis(status=top20.KLUPA, sve=sve), (
                                    "Ovi su blizu popisa, ali dvadeset ih je ispred njih.", "These are close to the list, but twenty are ahead of them.") if pun else (
                                    "Ovi su blizu popisa. Ulaze ako tako ostane tjedan dana.", "These are close to the list. They come in if it stays so for a week.")),
                               ("Tko je izašao i zašto", top20.izasli(sve), ("Na popis se vraćaju sami ako se oporave.", "They come back to the list by themselves if they recover."))):
        red = "".join(f'<a href="/token/{esc(r["mint"])}"><b translate=no>{esc(r["simbol"] or "?")}</b>'
                      + (f'<i class="zk-hr" translate=no>{r["mjesto"]}.</i><i class="zk-en" translate=no>{r["mjesto"]}</i>' if r["status"] == top20.KLUPA else "".join(
                          f'<i class="zk-{j}" translate=no>{datum(r["od"])[k]}</i><span class="zk-{j}" lang={j} translate=no>{esc(top20.razlog(r["kod"], j))}</span>'
                          for k, j in enumerate(("hr", "en")))) + "</a>" for r in rows)
        out += (f'<details class="mc-rub"><summary><span>{naslov}</span> <i>{len(rows)}</i></summary>{Z.tekst(dict(zip(("hr", "en"), uvod)))}<div>{red}</div></details>' if rows else "")
    return out


def skriveni(d):
    """A line for every token of the 20 that is not shown right now, so that a missing place is no riddle: with its name and the reason when the quality gate hides
    it, only how many when the health rule does (such a token is on no list). d: ui/midcaplist.load20()."""
    from ui import zakljucci as Z
    svi = d.get("skriveno") or []
    out = [(f"{r['simbol'] or '?'} ({r['mjesto']}. mjesto) trenutno ne prikazujemo. {r['razlog'][0]}", f"We are not showing {r['simbol'] or '?'} (place {r['mjesto']}) right now. {r['razlog'][1]}")
           for r in svi if r["razlog"]]
    n = sum(not r["razlog"] for r in svi)
    if n:
        out.append((f"{n} {plural(n, 'token', 'tokena', 'tokena')} s popisa trenutno ne prikazujemo jer {plural(n, 'nije prošao', 'nisu prošla', 'nije prošlo')} provjeru.",
                    f"{n} token{'' if n == 1 else 's'} of the list {'is' if n == 1 else 'are'} not shown right now: {'it' if n == 1 else 'they'} did not pass our check."))
    return "".join(Z.tekst({"hr": a, "en": b}) for a, b in out)


def datum(iso):
    """("28.12.", "28 Dec") of a date."""
    from ui import zakljucci as Z
    return Z.datum(calendar.timegm(time.strptime(iso, "%Y-%m-%d")))


def age_line(d, now=None):
    """How old the prices are: minutes, or the date plainly when older than an hour (nothing about a cadence)."""
    now = now or time.time()
    u = d.get("updated")
    if not u:
        return ""
    a = now - u
    if a < 120:
        return "Cijene osvježene upravo sada."
    if a < midcaplist_stale():
        return f"Cijene osvježene prije {int(a // 60)} min."
    return f"Cijene zadnji put osvježene {time.strftime('%d.%m.%Y. u %H:%M', time.localtime(u))}."


def midcaplist_stale():
    from ui import midcaplist
    return midcaplist.STALE_S


def _sym(t):
    m = t.get("mint") or t.get("token") or ""
    return t.get("symbol") or (m[:4] + "…" + m[-4:])


# 8.12. (prijedlog 10 korak 3, stavka 5): the short mark next to a value that is only the fully diluted one, and what it
# means (the app translates the title through ui/i18n_en.json); the liquidity cell names what it covers once the
# numbers come from the token's stored record (ui/midcaplist.zapis)
FDV_TITLE = ("FDV je potpuno razrijeđena vrijednost: vrijednost svih tokena koji će ikad postojati, ne samo onih u "
             "optjecaju. Tržišnu vrijednost za ovaj token nemamo.")
# the orders of "Top 20": (data-* of the row, words); the page opens in the first one
REDOSLIJED = (("mj", "Mjesto"), ("oc", "Ocjena"), ("mc", "Vrijednost"), ("vo", "Promet"), ("lq", "Likvidnost"), ("lj", "Ljudi"), ("ch", "24 h"))
LIQ_TITLE = {"all": "Likvidnost svih poolova", "pool": "Likvidnost jednog poola"}


def mid_row(t, pump=None, ocj=None, lj=None):
    """One token: symbol + name, value, 24 h change, the volume of a usual day on all exchanges (kvaliteta/top20.py), liquidity. A real zero reads
    "0 $", a dash only when the number is missing (8.12.); a value that is the fully diluted one says so.
    "Skočili" (pump): under the name the jump and the wallet groups that bought before it.
    "Top 20" (ocj = ui/ocjenastr.za_redak()): the place first, the score as a column, under the name the volume (a wide screen has a column for it and
    shows the reasons of the score there), a warning on its own line. lj = (share or None, words): how much of the trading is ordinary people
    (ui/tkotrgujestr.za_popis()). A phone shows the score, the liquidity and the people only in their order."""
    mint = t.get("mint") or t.get("token")
    sym, name = _sym(t), t.get("name") or ""
    mc, ch, lq, vol = t.get("mcap"), t.get("c24"), t.get("liq"), t.get("promet")
    pump = pump or {}
    mcs = (R.usd(mc) + (" FDV" if t.get("fdv_only") else "")) if mc else "vrh " + R.usd(pump["peak_mc"]) if pump.get("peak_mc") else R.DASH
    fdv_t = f' title="{esc(FDV_TITLE)}"' if mc and t.get("fdv_only") else ""
    liq_t = f' title="{esc(LIQ_TITLE[t["liq_kind"]])}"' if lq is not None and t.get("liq_kind") in LIQ_TITLE else ""
    # each part its own <span>: one dictionary entry per phrase, not per combination (ui/i18n)
    sub = " · ".join(f"<span>{esc(x)}</span>" for x in (pump_phrase(pump), groups_phrase(pump.get("groups"))) if x) or esc(R.DASH)
    cls = prvo = zadnje = attr = ""
    if ocj:
        from ui import ocjenastr
        lj = lj or (None, None)
        razlozi = [*(ocjenastr.dva(ocj) or [ocj["bez"] or R.DASH]), *([f"ljudi {lj[1]}"] if lj[0] is not None else [])]
        sub = (f'<span class="mc-r1">{esc(R.DASH if vol is None else f"promet {R.usd(vol)} na dan")}</span><span class="mc-r2">'
               + " · ".join(f"<span>{esc(x)}</span>" for x in razlozi) + "</span>")
        cls, prvo = " mc-20", f'<span class="mc-j">{t.get("mjesto") or R.DASH}</span>{ocjenastr.celija(ocj)}'
        attr = "".join(f' data-{k}="{v}"' for k, v in (("oc", ocj["n"]), ("vo", vol and int(vol)), ("lq", lq and int(lq)), ("ch", ch and round(ch, 2)), ("lj", lj[0])) if v is not None)
        zadnje = f'<span class="mc-l mc-lj">{esc(lj[1])}</span>' if lj[1] else ""
        if t.get("oprez"):      # its first sentence; the token's page has all of it
            zadnje += '<span class="mc-z">' + "".join(f'<span class="zk-{j}" lang={j} translate=no>{esc(x.split(". ")[0].rstrip(".") + ".")}</span>'
                                                      for j, x in zip(("hr", "en"), t["oprez"])) + "</span>"
    nm = f'<span class="mc-nm" translate=no>{esc(name)}</span>' if name and name.lower() != sym.lower() else ""
    chs = f'<span class="{R.tone(ch)}">{esc(R.pct(ch))}</span>' if ch is not None else esc(R.DASH)
    return (f'<a class="mc-r mc-5{cls}" href="/token/{esc(mint)}" data-s="{esc((sym + " " + name + " " + mint).lower())}" data-mc="{int(mc or 0)}"{attr}>{prvo}'
            f'<span class="mc-n"><b translate=no>{esc(sym)}</b>{nm}</span>'
            f'<span class="mc-w">{sub}</span>'
            f'<span class="mc-m"{fdv_t}>{esc(mcs)}</span>'
            f'<span class="mc-c">{chs}</span>'
            f'<span class="mc-l mc-vo">{esc(R.DASH if vol is None else R.usd(vol))}</span>'
            f'<span class="mc-l"{liq_t}>{esc(R.DASH if lq is None else R.usd(lq))}</span>{zadnje}'
            '<span class="ms-chev" aria-hidden="true"></span></a>')


MC_CSS = """<style>
.tk-fld{display:flex;align-items:center;gap:8px;background:var(--soft);border-radius:11px;padding:0 12px;margin:14px 0 0}
.tk-fld:focus-within{background:var(--card);box-shadow:0 0 0 1px var(--acc),0 0 0 4px rgba(79,70,229,.12)}
.tk-fld svg{width:17px;height:17px;fill:none;stroke:var(--mut);stroke-width:2;stroke-linecap:round;flex:none}
.tk-fld input{flex:1;min-width:0;border:0!important;background:none!important;font-size:17px;padding:9px 0;color:var(--fg);outline:none;box-shadow:none}
.mc-head{display:grid;grid-template-columns:minmax(0,1fr) auto 14px;column-gap:12px;font-size:13px;color:var(--mut);padding:18px 0 8px;border-bottom:1px solid var(--line)}
.mc-head .r{text-align:right}.mc-head .d{display:none}
.mc-r{display:grid;grid-template-columns:minmax(0,1fr) auto 14px;grid-template-areas:"n m v" "w c v";column-gap:12px;align-items:center;padding:11px 0;border-bottom:1px solid var(--line);min-height:62px;color:var(--fg);text-decoration:none}
.mc-r[hidden]{display:none!important}
.mc-r:hover b{color:var(--acc)}.mc-r:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:6px}
.mc-n{grid-area:n;font-size:17px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}.mc-n b{font-weight:600}
.mc-nm{font-size:14px;color:var(--mut);margin-left:6px}
.mc-w{grid-area:w;font-size:14px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;margin-top:1px}
.mc-m{grid-area:m;text-align:right;font-size:17px;font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.mc-c{grid-area:c;text-align:right;font-size:14px;color:var(--mut);font-variant-numeric:tabular-nums;white-space:nowrap}
.mc-c .pos{color:var(--good-t,#15803d)}.mc-c .neg{color:var(--bad)}
.mc-l{display:none}
.mc-r .ms-chev{grid-area:v}
.mc-ans{font-size:17px;line-height:1.45;margin:14px 0 0}
.mc-empty{text-align:center;padding:26px 6px 18px;font-size:15px;color:var(--mut)}
@media(min-width:900px){
 .mc-r,.mc-head{grid-template-columns:minmax(0,1fr) 110px 90px 110px 14px;grid-template-areas:none}
 .mc-r>*{grid-area:auto}
 .mc-n{grid-column:1;grid-row:1}.mc-w{grid-column:1;grid-row:2}
 .mc-m{grid-column:2;grid-row:1/3}.mc-c{grid-column:3;grid-row:1/3;font-size:15px}
 .mc-l{display:block;grid-column:4;grid-row:1/3;text-align:right;font-size:15px;color:var(--mut);font-variant-numeric:tabular-nums}
 .mc-r .ms-chev{grid-column:5;grid-row:1/3}
 .mc-r.mc-5,.mc-head.mc-5{grid-template-columns:minmax(0,1fr) 120px 90px 110px 110px 14px}
 .mc-5 .mc-l{grid-column:5}.mc-5 .mc-l.mc-vo{grid-column:4}
 .mc-r.mc-5 .ms-chev{grid-column:6}
 .mc-head .d{display:block;text-align:right}.mc-head .p{display:none}
}
</style>"""

MC_JS = r"""<script>(()=>{const q=document.getElementById('tk-q'),root=document.getElementById('mc-root');if(!q||!root)return;
const rows=[...root.querySelectorAll('.mc-r')],none=document.getElementById('mc-none'),MINT=/^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
const f=()=>{const s=q.value.trim().toLowerCase();let n=0;rows.forEach(r=>{const ok=!s||r.dataset.s.indexOf(s)>=0;r.hidden=!ok;if(ok)n++});
 if(none)none.hidden=!!n||!rows.length};
q.addEventListener('input',f);document.getElementById('tk-f').addEventListener('submit',e=>{const v=q.value.trim();
 if(MINT.test(v)){e.preventDefault();location.href='/token/'+v;return}
 const vis=rows.filter(r=>!r.hidden);if(v&&vis.length===1){e.preventDefault();location.href=vis[0].getAttribute('href')}})})()</script>"""


# 28.12.: the rows of "Top 20", the buttons of its orders and the two closed lists under it
T20_CSS = """<style>
.mc-r.mc-20{grid-template-columns:22px minmax(0,1fr) auto 14px;grid-template-areas:"j n m v" "j w c v" "j z z z"}
.mc-j{grid-area:j;align-self:start;font-size:15px;line-height:25px;color:var(--mut);font-variant-numeric:tabular-nums}
.mc-z{grid-area:z;font-size:16px;line-height:1.35;color:var(--warn-t,#b45309);margin-top:3px}
.mc-o{display:none;font-variant-numeric:tabular-nums}.mc-o b{font-weight:600}.mc-o.mut{color:var(--mut)}.mc-o small{font-size:12px;color:var(--mut)}
.mc-dot,.mc-20 .mc-r2{display:none}
.mc-ord{display:flex;gap:6px;margin:9px -10px 0;padding:5px 10px;overflow-x:auto;scrollbar-width:none}.mc-ord[hidden]{display:none}.mc-ord::-webkit-scrollbar{display:none}   /* one line that scrolls inside itself */
.mc-ord button{all:unset;box-sizing:border-box;flex:none;position:relative;cursor:pointer;font-size:14px;line-height:20px;padding:7px 11px;border-radius:999px;background:var(--soft);color:var(--mut)}
.mc-ord button::after{content:"";position:absolute;inset:-5px 0}   /* 44 px for a finger */
.mc-ord button:focus-visible{outline:2px solid var(--acc)}
.mc-ord button[aria-pressed=true]{background:var(--fg);color:#fff}
.mc-pod{margin:16px 0 0}.mc-pod p{font-size:16px;line-height:1.45;color:var(--mut);margin:0 0 6px}
.mc-rub summary:focus-visible,.mc-rub a:focus-visible{outline:2px solid var(--acc);outline-offset:2px;border-radius:6px}
.mc-rub{border-bottom:1px solid var(--line)}.mc-pod+.mc-rub{border-top:1px solid var(--line);margin-top:14px}
.mc-rub i{font-style:normal;font-size:15px;color:var(--mut);font-variant-numeric:tabular-nums}
.mc-rub summary{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:52px;font-size:17px;color:var(--fg);cursor:pointer;list-style:none}
.mc-rub summary::-webkit-details-marker{display:none}.mc-rub summary i::after{content:" ▾"}.mc-rub[open] summary i::after{content:" ▴"}
.mc-rub .zk1{font-size:16px;margin:0 0 6px}
.mc-rub a{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 12px;align-items:center;min-height:44px;padding:8px 0;box-sizing:border-box;border-top:1px solid var(--line);font-size:16px;line-height:1.35;color:var(--fg);text-decoration:none}
.mc-rub a b{font-weight:600}.mc-rub a span{grid-row:2;color:var(--mut)}
@media(max-width:899px){   /* the order by score, liquidity or people shows that number in place of the 24 h change */
 .mc-20 .p:not(.p-ch),[data-red=oc] .mc-20 .p-ch,[data-red=lq] .mc-20 .p-ch,[data-red=lj] .mc-20 .p-ch{display:none}
 [data-red=oc] .mc-20 .p-oc,[data-red=lq] .mc-20 .p-lq,[data-red=lj] .mc-20 .p-lj{display:block}
 [data-red=oc] .mc-20 .mc-c,[data-red=lq] .mc-20 .mc-c,[data-red=lj] .mc-20 .mc-c{display:none}
 [data-red=oc] .mc-20 .mc-o,[data-red=lq] .mc-20 .mc-l:not(.mc-vo):not(.mc-lj),[data-red=lj] .mc-20 .mc-lj{display:block;grid-area:c;text-align:right;font-size:14px;color:var(--mut);font-variant-numeric:tabular-nums;white-space:nowrap}
}
@media(min-width:900px){
 .mc-r.mc-5.mc-20,.mc-head.mc-5.mc-20{grid-template-columns:28px minmax(0,1fr) 80px 120px 80px 120px 110px 14px;grid-template-areas:none}
 .mc-j{grid-column:1;grid-row:1/3;align-self:center}.mc-20 .mc-n{grid-column:2}.mc-20 .mc-w{grid-column:2}.mc-20 .mc-z{grid-column:2/-1;grid-row:3}
 .mc-20 .mc-o{display:block;grid-column:3;grid-row:1/3;text-align:right;font-size:17px}.mc-20 .mc-o small{display:block;line-height:1.1}
 .mc-20 .mc-m{grid-column:4}.mc-20 .mc-c{grid-column:5}.mc-5.mc-20 .mc-l{grid-column:7}.mc-5.mc-20 .mc-l.mc-vo{grid-column:6}
 .mc-r.mc-5.mc-20 .ms-chev{grid-column:8}.mc-head.mc-20 .d:first-child{text-align:left}
 .mc-20 .mc-r1,.mc-r.mc-5.mc-20 .mc-lj{display:none}.mc-20 .mc-r2{display:inline}.mc-20 .mc-w{white-space:normal}
 .mc-rub a{grid-template-columns:160px minmax(0,1fr) auto}.mc-rub a span{grid-row:1;grid-column:2}
}
@media(min-width:900px) and (max-width:1199px){.mc-r.mc-5.mc-20,.mc-head.mc-5.mc-20{grid-template-columns:28px minmax(0,1fr) 62px 92px 66px 104px 88px 14px}}   /* room for the reasons */
</style>"""

# the page opens in the order it was printed in; a button only moves the rows, unknown numbers last
T20_JS = r"""<script>(()=>{const o=document.getElementById('mc-ord'),r=document.getElementById('mc-root'),l=r&&r.querySelector('.mc-list');if(!o||!l)return;
const rows=[...l.children],v=(x,k)=>x.dataset[k]===undefined?-Infinity:+x.dataset[k];
o.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const k=r.dataset.red=b.dataset.k;
(k==='mj'?rows:[...rows].sort((a,b)=>{const x=v(a,k),y=v(b,k);return x===y?v(b,'mc')-v(a,'mc'):y-x})).forEach(x=>l.appendChild(x));
o.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'))});o.hidden=false})()</script>"""
T20_HEAD = ('<div class="mc-head mc-5 mc-20"><span class="d">#</span><span>Token</span>'
            + "".join(f'<span class="r p p-{k}">{x}</span>' for k, x in (("ch", "Vrijednost · 24 h"), ("oc", "Vrijednost · ocjena"), ("lq", "Vrijednost · likvidnost"),
                                                                          ("lj", "Vrijednost · ljudi (procjena)")))
            + "".join(f'<span class="r d">{x}</span>' for x in ("Ocjena", "Vrijednost", "24 h", "Promet na dan", "Likvidnost")) + "<span></span></div>")


def najveci(d, now=None, st=None):
    """The view "Top 20" in the order of the list. d: ui/midcaplist.load20(); st: test seam (ui/ocjenastr.stanje())."""
    from ui import makrosit, ocjenastr as S, tkotrgujestr, zakljucci as Z
    toks = sorted(d.get("tokens") or [], key=lambda t: (t.get("mjesto") or 99, -(t.get("mcap") or 0)))
    if not toks:
        return f'<div class="mc-empty">{prazno(d)}</div>'
    st = S.stanje(now) if st is None else st
    ljudi = tkotrgujestr.za_popis([t.get("mint") for t in toks], now)
    red = "".join(mid_row(t, ocj={**S.za_redak(t, st, now), **({"bez": "Bez ocjene"} if t.get("izvan") else {})}, lj=ljudi.get(t.get("mint"))) for t in toks)
    gumbi = "".join(f'<button type="button" data-k="{k}" aria-pressed="{"true" if k == "mj" else "false"}">{esc(n)}</button>'
                    for k, n in REDOSLIJED if (k != "lj" or ljudi) and (k != "oc" or st["svjeze"]))
    dan = max((t.get("promet_dan") or 0 for t in toks), default=0)
    do = Z.datum(dan * 86400) if dan else None
    pod = ([Z.tekst({"hr": f"Promet je uobičajen dan na svim burzama zajedno, po podacima do {do[0]}", "en": f"Volume is a usual day on all exchanges together, with data up to {do[1]}."})] if do else []) + [
        f"<p><span>{S.UVOD[1]}</span> {S.KAKO}</p>" if st["svjeze"] else f"<p>{S.NEMA_IZRACUNA}</p>", f"<p>{tkotrgujestr.PROCJENA}</p>" if ljudi else ""]
    return (T20_CSS + f'<div class="mc-ord" id="mc-ord" role="group" aria-label="Poredaj" hidden>{gumbi}</div>{T20_HEAD}<div class="mc-list">{red}</div>{NEMA_TAKVOG}'
            f'<div class="mc-pod">{skriveni(d)}{"".join(pod)}</div>{rubovi(d)}{makrosit.cg_credit("hr")}{T20_JS}')


# ---------- "U rasponu sada" (8.12., prijedlog 5) ------------------------------------------------------------------------
# One row a token: the symbol and the width of its range on top, a bar from the low to the high with the price marked, and under it the same in
# words: between which prices and how long, where it is now and how often such a period of the token ended below the low, so the list never shows
# a low without how often lows broke.
RS_CSS = """<style>
.mc-head.rs-h{grid-template-columns:minmax(0,1fr) auto 14px}
.mc-r.rs-r{grid-template-columns:minmax(0,1fr) auto 14px;grid-template-areas:"n w v" "b b v" "f f v";row-gap:6px;padding:12px 0}
.rs-r .rs-n{grid-area:n;font-size:17px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.rs-r .rs-n b{font-weight:600}
.rs-r .rs-w{grid-area:w;text-align:right;font-size:17px;font-weight:600;font-variant-numeric:tabular-nums;white-space:nowrap}
.rs-r .rs-b{grid-area:b;position:relative;display:block;height:8px;border-radius:6px;background:var(--soft);margin:4px 0}
.rs-r .rs-b i{position:absolute;top:-4px;width:4px;height:16px;margin-left:-2px;border-radius:3px;background:var(--fg)}
.rs-r .rs-f{grid-area:f;font-size:14px;color:var(--mut);line-height:1.35}
.mc-r.rs-r .ms-chev{grid-area:v}
.rs-ans{margin:16px 0 0}
</style>"""


def _rs_recenice(r):
    """A row in words, (Croatian, English): how long the price has moved between which two prices, where it is now, how the token's earlier periods ended."""
    from raspon import recenice as X
    pol, p, s = float(r.get("polozaj") or 0.0), r.get("povijest") or {}, r.get("traje_s")
    n, k, g = (int(p.get(x) or 0) for x in ("zavrseno", "dolje", "gore"))
    od = []
    for j, izmedju, i, vec, malo in (("hr", "između", "i", "Već", "Manje od jednog dana"), ("en", "between", "and", "For", "For less than a day")):
        traje = "" if s is None else (malo if s < X.D / 2 else f"{vec} {X.trajanje(s, j)}") + " "
        x = f"{traje}{izmedju} {X.cijena(r.get('dno'), j)} {i} {X.cijena(r.get('vrh'), j)}."
        od.append(x[0].upper() + x[1:])
    sad = (("ispod donje cijene", "below the low") if pol < 0 else ("iznad gornje cijene", "above the high") if pol > 1 else ("bliže donjoj cijeni", "nearer the low") if pol < 1 / 3 else
           ("bliže gornjoj cijeni", "nearer the high") if pol > 2 / 3 else ("oko sredine", "around the middle"))
    takva = plural(n, "takvog razdoblja", "takva razdoblja", "takvih razdoblja")
    if not n:
        kraj = "Kako kod njega takvo razdoblje završi, još nismo vidjeli.", "We have not yet seen how such a period of it ends."
    elif n == 1:
        kraj = (f"Prošlo takvo razdoblje završilo je {'padom ispod donje cijene' if k else 'rastom iznad gornje cijene' if g else 'bez jačeg pomaka'}.",
                f"Its last such period ended {'with a fall below the low' if k else 'with a rise above the high' if g else 'without a stronger move'}.")
    elif not k:
        kraj = f"Kod njega dosad nijedno od {n} {takva} nije završilo padom ispod donje cijene.", f"So far none of its {n} such periods ended with a fall below the low."
    else:
        kraj = (f"Kod njega {plural(k, 'je', 'su', 'je')} dosad {k} od {n} {takva} {plural(k, 'završilo', 'završila', 'završilo')} padom ispod donje cijene.",
                f"So far {k} of its {n} such periods ended with a fall below the low.")
    return " ".join((od[0], f"Sada je {sad[0]}.", kraj[0])), " ".join((od[1], f"Now it is {sad[1]}.", kraj[1]))


def raspon_row(r):
    """One token of "U rasponu sada" (a row of raspon.citaj.u_rasponu_sada)."""
    from raspon import recenice
    mint = r.get("mint") or ""
    sym = r.get("simbol") or (mint[:4] + "…" + mint[-4:])
    x = min(1.0, max(0.0, float(r.get("polozaj") or 0.0))) * 100
    return (f'<a class="mc-r rs-r" href="/token/{esc(mint)}" data-s="{esc((sym + " " + mint).lower())}">'
            f'<span class="rs-n"><b translate=no>{esc(sym)}</b></span>'
            f'<span class="rs-w">{esc(recenice.posto(r.get("sirina") or 0.0, "hr"))}</span>'
            f'<span class="rs-b" aria-hidden="true"><i style="left:{x:.1f}%"></i></span><span class="rs-f">'
            + "".join(f'<span class="zk-{j}" lang={j} translate=no>{esc(t)}</span>' for j, t in zip(("hr", "en"), _rs_recenice(r)))
            + '</span><span class="ms-chev" aria-hidden="true"></span></a>')


def raspon_head(n):
    """The sentence over the list: how many tokens, and that the closest to the low come first."""
    if n == 1:
        return "U rasponu je 1 token."
    return (f"U rasponu {plural(n, 'je', 'su', 'je')} {n} {plural(n, 'token', 'tokena', 'tokena')}. "
            "Prvi su oni najbliže dnu.")


def raspon_uvod(n):
    """The same on the view itself, which also says what a range is."""
    return (f"U rasponu {plural(n, 'je', 'su', 'je')} {n} {plural(n, 'token', 'tokena', 'tokena')} s popisa Top 20: cijena {'im' if n > 1 else 'mu'} se neko vrijeme kreće "
            "između iste donje i gornje cijene." + (" Prvi su oni najbliže donjoj." if n > 1 else ""))


def recenica_raspon(u, now):
    """How such periods have ended so far, over all the tokens we measure (raspon.citaj.ucinak), which are more than the list shows, and the sentence says so. A list
    of tokens stays a list; this says what being on it is worth."""
    from ui import zakljucci as Z
    u = u or {}
    z, d, g = (int(u.get(k) or 0) for k in ("zavrseno", "dolje", "gore"))
    if z < Z.MIN_N:
        return Z.S("raspon_malo", "Još ne znamo kako takva razdoblja završe.", "We do not know yet how such periods end.")
    if Z.staro(u.get("ts"), now):
        return Z.staro(u.get("ts"), now)
    r = plural(z, "takvog razdoblja", "takva razdoblja", "takvih razdoblja") + " svih tokena koje mjerimo"
    if d * 20 >= z * 11:
        return Z.S("raspon_pad", "Dosad je {d} od {z} {r} završilo padom ispod donje cijene. Token blizu dna zato "
                   "nije sigurna prilika.", "So far {d} of {z} such periods of all the tokens we measure ended with a fall below the low. A token near the low "
                   "is therefore not a sure chance.", d=d, z=z, r=r)
    return Z.S("raspon_oba", "Od {z} {r} dosad je {d} završilo padom ispod donje cijene, a {g} rastom iznad gornje.",
               "Of {z} such periods of all the tokens we measure, {d} ended with a fall below the low and {g} with a rise above the high.", d=d, z=z, g=g, r=r)


def raspon_zakljucak(now=None):
    """The sentence as HTML; "" when raspon.db cannot be read."""
    from ui import zakljucci as Z
    try:
        from raspon import citaj
        return Z.tekst(recenica_raspon(citaj.ucinak(), now or time.time()))
    except Exception as e:  # noqa: BLE001 - the list stands without its sentence
        print(f"raspon: zaključak: {type(e).__name__}: {e}"[:200], flush=True)
        return ""


def raspon_tab(rows, now=None):
    """The view "U rasponu". rows: _raspon_rows()."""
    if not rows:
        return ('<div class="mc-empty">' + ("Podaci o rasponu nisu svježi, pa popis sada ne prikazujemo." if rows is None else
                                            "Trenutno nijedan praćeni token nije u rasponu.") + "</div>")
    head = ('<div class="mc-head rs-h"><span>Token · gdje je cijena, od dna do vrha</span>'
            '<span class="r">Širina raspona</span><span></span></div>')
    return (RS_CSS + f'<div class="rs-ans">{raspon_zakljucak(now)}</div>' + head + f'<div class="mc-list">{"".join(raspon_row(r) for r in rows)}</div>{NEMA_TAKVOG}')


def _raspon_rows(na, now=None):
    """The tokens among `na` (the mints the list shows) that are in a declared range now, the price closest to the low first. [] = fresh data and nobody is
    in a range; None = the range data is stale, missing or unreadable, so nobody can say. The public pages read their own, wider list
    (tokenstranice/podaci.u_rasponu)."""
    try:
        from raspon import citaj, store
        from tokenstranice import podaci
        if not podaci.raspon_svjez(now):
            return None
        rows = [*citaj.u_rasponu_sada(now=now), *citaj.u_rasponu_sada(now=now, path=store.dodatni_path())]
        return sorted((r for r in rows if r["mint"] in na), key=lambda r: (r["polozaj"], r["mint"]))
    except Exception as e:  # noqa: BLE001 - the range is one view of the page, never a reason for the page to fail
        print(f"raspon: popis: {type(e).__name__}: {e}"[:200], flush=True)
        return None


def tab_of(qs):
    t = (qs or {}).get("t")
    return t if t in TAB_KEYS else TAB_KEYS[0]


def redirect_for(path, qs):
    """The address an old Tokeni view moves to (None = serve it): /tokens/jaki, ?view= / ?v= / ?tab= of the old Novi /
    Jaki views and an unknown ?t= go to /tokens (19.11.; 28.12.: also ?t=novi, the view of young tokens). 14.12.: the two old size
    tabs (?t=15, ?t=2) are one view now, /tokens?t=najveci. No target is redirected again."""
    qs = qs or {}
    if path == "/tokens/jaki":
        return "/tokens"
    if path == "/tokens":
        if any(k in qs for k in ("view", "v", "tab", "pogled")):
            return "/tokens"
        if qs.get("t") in ("15", "2"):
            return "/tokens?t=najveci"
        if "t" in qs and qs["t"] not in TAB_KEYS:
            return "/tokens"
    return None


def _net_switch():
    """29.11. (vlasnik: BNB kao druga mreža): Solana | BNB Chain (ui/bnbmreza); '' if that module fails.
    14.12.: printed only while MREZA_PILL is on."""
    try:
        from ui import bnbmreza
        return bnbmreza.app_switch("sol")
    except Exception:  # noqa: BLE001
        return ""


SAMO = "Samo tokeni s popisa Top 20."
NEMA_TAKVOG = ('<div class="mc-empty" id="mc-none" hidden>Nema tokena s tim simbolom ili adresom na ovom popisu. Zalijepi '
               'punu adresu za bilo koji token.</div>')


def skocili(d, now=None):
    """The view "Skočili": how many of the 20 jumped in the last week, and their jumps of the last month, each token once. Without a reading of the last
    day nothing is said about who did not jump."""
    from ui import midcaplist
    pl, n, k = d.get("pumps") or [], len(d.get("tokens") or ()), d.get("pumped7") or 0
    svjeze = (now or time.time()) - (d.get("updated") or 0) <= 86400
    uvod = (f"U zadnjih {midcaplist.PUMP_DAYS} dana " + (f"{plural(k, 'skočio je', 'skočila su', 'skočilo je')} {k} od {n} tokena koje pratimo." if k else
                                                         f"nijedan od {n} tokena koje pratimo nije skočio.")) if svjeze and n else SAMO
    if not pl:
        return uvod, f'<div class="mc-empty">{f"U zadnjih {midcaplist.PUMP_LIST_DAYS} dana nijedan praćeni token nije skočio." if svjeze and n else prazno(d)}</div>'
    return uvod, ('<h2 class=ms-h2><span>Skočili nedavno</span></h2><div class="mc-head mc-5"><span>Token · skok · skupine</span><span class="r p">Vrijednost · 24 h</span>'
                  + "".join(f'<span class="r d">{x}</span>' for x in ("Vrijednost", "24 h", "Promet na dan", "Likvidnost"))
                  + f'<span></span></div><div class="mc-list">{"".join(mid_row(p, pump=p) for p in pl)}</div>{NEMA_TAKVOG}')


def page(qs, now=None, d=None, raspon=None, ocj=None):
    """/tokens: the 20 memecoins the app follows (28.12., kvaliteta/top20.py through ui/midcaplist.load20) in three views, the row under the top bar
    (ui/html.RED): "Top 20", where the page opens, those that are in a price range now, and those that jumped lately. Test seams: d (load20()), raspon (the
    rows of _raspon_rows(); left out = read), ocj (ui/ocjenastr.stanje())."""
    now, t0 = now or time.time(), time.time()
    if d is None:
        from ui import midcaplist
        d = midcaplist.load20(now)
    tab = tab_of(qs)
    otvori(f"/tokens?t={tab}")
    if tab == "najveci":
        uvod, tijelo = answer(d), najveci(d, now, ocj)
    elif tab == "skok":
        uvod, tijelo = skocili(d, now)
    else:
        rows = _raspon_rows({t["mint"] for t in d.get("tokens") or ()}, now) if raspon is None else raspon
        uvod, tijelo = raspon_uvod(len(rows)) if rows else SAMO, raspon_tab(rows, now)
    age = age_line(d, now)
    b = [MC_CSS, '<div class="ms-page ms-wide" id="mc-root">', R.top("Tokeni"), _net_switch() if MREZA_PILL else "", f'<p class="mc-ans">{esc(uvod)}</p>',
         f'<p class="ms-sub">{esc(age)}</p>' if age else "",
         SEARCH, tijelo, TRZISTE_LINK, LONGTAIL_LINK, "</div>", MC_JS]     # 2.12. (Long Tail hackathon): the public graduation survival page
    try:
        from ui import data as _d
        _d.stage("/tokens midcap", t0)
    except Exception:  # noqa: BLE001
        pass
    return "Tokeni", "".join(b)
