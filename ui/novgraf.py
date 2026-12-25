"""Slike na stranici novčanika (25.12., vlasnik: "Želim da analitika novčanika bude vizualna na svakoj stranici
novčanika, da budu grafovi, prikazi, grafički, ikone tokena koji su kupovali").

  po_tokenu(closed, imena)      "Rezultat po tokenu": vodoravni stupci oko nule, ikona, ime i iznos sa znakom
  raspodjela(closed)            "Dobici i gubici": šest skupina po povratu
  drzanje(closed)               "Koliko drži": šest skupina po trajanju
  prije_skoka(d, imena, now)    "Prije skoka": tokeni oko skokova cijene (d = ui/skokpodaci.novcanik)
  ulog(pos, s), pozicije(s), sat_kupnje(pos)   redci s brojkama uz presudu (dict za ui/redak.row ili None)

Sve je gotov HTML s poslužitelja iz već spremljenih podataka: bez skripte, bez mreže, bez upita u bazu. Funkcija vraća
"" kad je podataka premalo, pa stranica nikad nema prazan graf. Granice (MIN_*) ne idu u tekst za korisnike.
Boje: dobitak #2a78d6, gubitak #e34948 (par iz ui/charts.py; dataviz validator na bijelom: sve prolazi, najmanji razmak
za daltoniste 21,6). --good / --bad kao ispune ne prolaze, pa su samo za tekst sa znakom. Aplikacija je uvijek svijetla.
Opisi za čitač zaslona su u aria-label (i18n prevodi atribute), ne u <title>/<desc> unutar <svg> (njega ne prevodi).
"""
import datetime as dt
import hashlib
import re
import statistics
from urllib.parse import quote

from ui import redak as rd
from ui import walletchart

MIN_LINIJA = 3          # dvije točke crtaju jednu ravnu crtu
MIN_STUPCI = 10         # skupine po povratu i trajanju
NAJ = 5                 # najboljih i najgorih po tokenu; do 2 * NAJ prikazani su svi
OTVORENO = 5            # redaka "Prije skoka" prije "Prikaži sve"
SAT_N, SAT_DANA, SAT_H, SAT_UDIO = 30, 10, 6, 0.5
ULOG_N = 10

CSS = """<style>
.ng{--dob:#2a78d6;--gub:#e34948}
.ng-s{font-size:15px;color:var(--mut);margin:4px 0 0;line-height:1.4}.ng-s span+span{margin-left:.35em}
.ng-n{display:inline-flex;align-items:center;gap:9px;max-width:100%;min-width:0;vertical-align:top}
.ng-n>.nm{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ng-z{flex:none;display:inline-flex;align-items:center;justify-content:center;border-radius:50%;color:#fff;font-weight:700;letter-spacing:0;line-height:1}
.ng-b{display:grid;grid-template-columns:26px minmax(0,7.5em) minmax(40px,1fr) auto;column-gap:10px;margin:12px 0 0;padding:0;list-style:none}
.ng-b>li{display:contents}
.ng-r{grid-column:1/-1;display:grid;grid-template-columns:subgrid;align-items:center;min-height:40px;color:var(--fg);text-decoration:none;font-size:15px}
.ng-r .nm{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:600;min-width:0}
a.ng-r:hover .nm{color:var(--acc)}
.ng-r .v{text-align:right;white-space:nowrap;font-weight:600;font-variant-numeric:tabular-nums}
.ng-r .v.pos{color:var(--good)}.ng-r .v.neg{color:var(--bad)}
.ng-t{position:relative;height:14px;display:block}
.ng-t i{position:absolute;top:0;bottom:0;background:var(--dob);border-radius:0 4px 4px 0}
.ng-t i.n{background:var(--gub);border-radius:4px 0 0 4px}
.ng-t u{position:absolute;top:-13px;bottom:-13px;width:1px;background:var(--line2)}
.ng-r.o{border-top:1px solid var(--line);color:var(--mut)}.ng-r.o .nm{grid-column:1/4;font-weight:400}
.ng-cd{display:grid;grid-template-columns:minmax(0,1fr);column-gap:44px}
.ng-c{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));margin:14px 0 0}
.ng-c>div{display:flex;flex-direction:column;align-items:center;min-width:0}
.ng-c .p{align-self:stretch;height:132px;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;border-bottom:1px solid var(--line2)}
.ng-c .p b{font-size:15px;font-weight:600;margin:0 0 4px;font-variant-numeric:tabular-nums}
.ng-c .p i{display:block;width:18px;background:var(--dob);border-radius:4px 4px 0 0}.ng-c .p i.n{background:var(--gub)}
.ng-c .l{font-size:13px;color:var(--mut);text-align:center;line-height:1.25;padding:7px 3px 0}
.ng-k{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:15px;color:var(--mut);margin:12px 0 0}
.ng-k i{display:inline-block;width:10px;height:10px;border-radius:3px;background:var(--dob);margin-right:7px}.ng-k i.n{background:var(--gub)}
.ng-j{list-style:none;margin:6px 0 0;padding:0}
.ng-j>li{border-bottom:1px solid var(--line)}.ng-j>li:last-child{border-bottom:0}
.ng-j a{display:block;padding:12px 0;color:var(--fg);text-decoration:none}.ng-j a:hover .nm{color:var(--acc)}
.ng-j .h{display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:17px;font-weight:600}
.ng-j .h>.ng-n{flex:1}.ng-j .h .d{font-size:13px;font-weight:400;color:var(--mut);flex:none}
.ng-j .v{flex:none;white-space:nowrap;font-variant-numeric:tabular-nums}.ng-j .v.pos{color:var(--good)}.ng-j .v.neg{color:var(--bad)}
.ng-j .v.q{font-size:15px;font-weight:400;color:var(--mut)}
.ng-j .f{font-size:15px;color:var(--mut);line-height:1.4}.ng-j .nk-tl{margin:8px 6px 6px}
.ng-lg{font-size:13px;color:var(--mut);display:flex;flex-wrap:wrap;gap:4px 14px;margin:10px 0 0}
.ng-lg>span{display:inline-flex;align-items:center;gap:6px}.ng-lg .nk-tl-m,.ng-lg .nk-lj{position:static;transform:none;margin:0}
.ng-m>summary{cursor:pointer;color:var(--acc);font-size:15px;font-weight:500;padding:12px 0;list-style:none}
.ng-m>summary::-webkit-details-marker{display:none}.ng-m[open]>summary{display:none}
@media(min-width:760px){.ng-cd{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
</style>"""


def rez(p):
    """Rezultat zatvorene pozicije u SOL-u: ostvareno i ono što je ostalo u mrtvom tokenu, isti zbroj kao u ocjeni
    (wallets/pnl.score). Samo "realized" bi token koji je pao na nulu prije prodaje brojao kao 0."""
    return (p.get("realized") or 0.0) + (p.get("unrealized") or 0.0)


def _sol(v, sign=True):
    """Dvije decimale; mali iznos koji bi se zaokružio na nulu dobije ih tri."""
    return rd.sol(v, 3 if v and abs(v) < 0.005 else 2, sign=sign)


def znak(mint, sym="", size=26):
    """Ikona tokena (ui/tokenicons.znak: slika samo kad je već na našem disku); bez nje krug sa slovima."""
    try:
        from ui import tokenicons
        if hasattr(tokenicons, "znak"):
            return tokenicons.znak(mint, sym, size)
    except Exception:  # noqa: BLE001 - an icon never breaks the page
        pass
    colors = ("#4f46e5", "#0f766e", "#7c3aed", "#0369a1", "#be185d", "#b45309", "#15803d", "#0b1220")
    c = colors[int(hashlib.sha1(str(mint).encode()).hexdigest(), 16) % len(colors)]
    t = (re.sub(r"[^A-Za-z0-9]", "", str(sym or "")) or str(mint or "?"))[:2].upper()
    return (f'<span class=ng-z aria-hidden=true translate=no style="width:{size}px;height:{size}px;'
            f'font-size:{round(size * .4)}px;background:{c}">{rd.h(t)}</span>')


def _ime(mint, imena):
    from ui.html import short
    return (imena or {}).get(mint) or short(mint)


def ime_html(mint, imena):
    """Ikona i ime tokena kao jedan komad za ui/redak.row."""
    n = _ime(mint, imena)
    return rd.raw(f'<span class=ng-n>{znak(mint, n)}<span class=nm translate=no>{rd.h(n)}</span></span>')


def najbolji_najgori(closed):
    """(prikazane pozicije od najbolje do najgore, ostale) po rezultatu u SOL-u."""
    ps = sorted(closed, key=lambda p: (-rez(p), p["mint"]))
    if len(ps) <= 2 * NAJ:
        return ps, []
    return ps[:NAJ] + ps[-NAJ:], ps[NAJ:-NAJ]


def po_tokenu(closed, imena):
    if len(closed) < MIN_LINIJA:
        return ""
    show, rest = najbolji_najgori(closed)
    vals = [rez(p) for p in show]
    lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
    span = (hi - lo) or 1.0
    zero = -lo / span * 100
    out = []
    for p, v in zip(show, vals):
        w = abs(v) / span * 100
        left = zero if v >= 0 else zero - w
        n, amount = _ime(p["mint"], imena), _sol(v)
        out.append(f'<li><a class=ng-r href="/token/{quote(p["mint"])}">{znak(p["mint"], n)}'
                   f'<span class=nm translate=no title="{rd.h(n)}">{rd.h(n)}</span>'
                   f'<span class=ng-t aria-hidden=true><i{"" if v >= 0 else " class=n"} '
                   f'style="left:{left:.2f}%;width:{w:.2f}%"></i><u style="left:min({zero:.2f}%,100% - 1px)"></u></span>'
                   f'<span class="v {rd.tone(v)}">{rd.h(amount)}</span></a></li>')
    if rest:
        v = sum(rez(p) for p in rest)
        out.append(f'<li><div class="ng-r o"><span class=nm>Ostali tokeni: {rd.h(rd.num(len(rest)))}</span>'
                   f'<span class="v {rd.tone(v)}">{rd.h(_sol(v))}</span></div></li>')
    return (rd.section("Rezultat po tokenu").replace('class="ms-h2"', 'class="ms-h2 nosec"', 1)
            + '<div class=ng><p class=ng-s>Na kojim je tokenima najviše zaradio i najviše izgubio.</p>'
            f'<ul class=ng-b aria-label="Rezultat po tokenu u SOL-u, od najboljeg do najgoreg">{"".join(out)}</ul></div>')


def _stupci(groups, label, tones):
    """groups: [(natpis, broj)]; visina po broju, broj na vrhu svakog stupca (nula: samo broj)."""
    top = max(n for _, n in groups) or 1
    cols = "".join(
        f'<div title="{rd.h(l)}: {n}"><div class=p><b>{rd.h(rd.num(n))}</b>'
        + (f'<i{" class=n" if t else ""} style="height:{max(3.0, n / top * 100):.0f}px"></i>' if n else "")
        + f'</div><span class=l>{rd.h(l)}</span></div>' for (l, n), t in zip(groups, tones))
    say = f"{label}: " + ", ".join(f"{l} {n}" for l, n in groups) + "."
    return f'<div class=ng-c role=img aria-label="{rd.h(say)}">{cols}</div>'


POVRAT = tuple(x.replace("_", rd.NBSP) for x in ("ispod −50_%", "−50 do 0_%", "0 do 50_%", "50 do 100_%", "2× do 5×", "5× i više"))


def skupine_povrata(closed):
    """[6 brojeva] po povratu na uloženo; točno na nuli nije dobitak (kao traka i "u plusu" u ocjeni)."""
    out = [0] * 6
    for p in closed:
        r = p.get("roi") or 0.0
        out[0 if r < -0.5 else 1 if r <= 0 else 2 if r < 0.5 else 3 if r < 1 else 4 if r < 4 else 5] += 1
    return out


def raspodjela(closed):
    if len(closed) < MIN_STUPCI:
        return ""
    c = skupine_povrata(closed)
    return ('<div class=ng>' + rd.section("Dobici i gubici").replace('class="ms-h2"', 'class="ms-h2 nosec"', 1)
            + '<p class=ng-s>Koliko je tradeova završilo u minusu, a koliko u plusu.</p>'
            + _stupci(list(zip(POVRAT, c)), "Broj tradeova po rezultatu", (1, 1, 0, 0, 0, 0))
            + f'<div class=ng-k><span><i class=n></i>u minusu: {rd.h(rd.num(c[0] + c[1]))}</span>'
              f'<span><i></i>u plusu: {rd.h(rd.num(sum(c[2:])))}</span></div></div>')


TRAJANJE = tuple(x.replace("_", rd.NBSP) for x in ("do 5_min", "5 do 60_min", "1 do 6_h", "6 do 24_h", "1 do 7_dana", "dulje"))
_MIN = (5, 60, 360, 1440, 10080)


def _drzanja(closed):
    return [p["hold_min"] for p in closed if p.get("hold_min") is not None and p["hold_min"] >= 0]


def skupine_drzanja(closed):
    out = [0] * 6
    for m in _drzanja(closed):
        out[sum(1 for x in _MIN if m >= x)] += 1
    return out


def drzanje(closed):
    if len(_drzanja(closed)) < MIN_STUPCI:
        return ""
    return ('<div class=ng>' + rd.section("Koliko drži").replace('class="ms-h2"', 'class="ms-h2 nosec"', 1)
            + '<p class=ng-s>Koliko vremena prođe od kupnje do zadnje prodaje.</p>'
            + _stupci(list(zip(TRAJANJE, skupine_drzanja(closed))), "Broj tradeova po trajanju", (0,) * 6) + '</div>')


# ---------- prije skoka ----------------------------------------------------------------------------------------------

def _skok(s, imena):
    from ui import novkartice as K
    j = K._jump(s)
    call = s.get("kind") == "call"
    mint = str(s.get("token") or "")
    name = (imena or {}).get(mint) or s.get("symbol") or _ime(mint, None)
    if j["res_sol"] is not None:
        right = f'<span class="v {rd.tone(j["res_sol"])}">{rd.h(_sol(j["res_sol"]))}</span>'
    else:
        right = '<span class="v q">rezultat nepoznat</span>' if j["sold"] or s.get("vrsta") == "prodao" else \
            '<span class="v q">bez prodaje u skok</span>'
    facts = []
    if s.get("buy_ts") and j["lead"] is not None and j["lead"] >= 0:
        facts.append(f"kupio {K._dur(j['lead'])} prije {'poziva' if call else 'skoka'}")
    elif s.get("vrsta") == "prodao":
        facts.append("prodavao u skok")
    if s.get("sol_in"):
        facts.append(f"uložio {_sol(s['sol_in'], False)}")
    if j["sold"]:
        facts.append(f"izvukao {_sol(s['sol_out'], False)}")
    return (f'<li><a href="/token/{quote(mint)}"><div class=h><span class=ng-n>{znak(mint, name)}'
            f'<span class=nm translate=no>{rd.h(name)}</span><span class=d>{rd.h(walletchart.day(s.get("t0")))}</span></span>'
            f'{right}</div>{K.timeline(j)}'
            + (f'<div class=f>{rd.h(" · ".join(facts))}</div>' if facts else "") + '</a></li>')


def prije_skoka(d, imena, now=None):
    rows = (d or {}).get("skokovi") or []
    if not rows:
        return ""
    say = "".join(f"<span>{t}: {rd.h(rd.num(d[k]))}.</span>" for k, t in (
        ("tokena_oba", "Tokeni koje je kupio prije skoka cijene i prodao u skok"), ("tokena_prije", "Samo kupio prije"),
        ("tokena_prodao", "Samo prodavao u skok")) if d.get(k))
    li = [_skok(s, imena) for s in rows]
    more = ""
    if len(li) > OTVORENO:
        more = f'<details class=ng-m><summary>Prikaži sve</summary><ul class=ng-j>{"".join(li[OTVORENO:])}</ul></details>'
    cut = ""
    if d.get("odrezano"):
        n = sum(d.get(k) or 0 for k in ("tokena_oba", "tokena_prije", "tokena_prodao"))
        cut = f'<p class=ng-s>Prikazano {rd.h(rd.num(len(rows)))} od {rd.h(rd.num(n))} tokena.</p>'
    return ('<div class=ng>' + rd.section("Prije skoka", sid="prije-skoka").replace('class="ms-h2"', 'class="ms-h2 nosec"', 1)
            + f'<p class=ng-s>{say}</p>'
            '<div class=ng-lg aria-hidden=true><span><b class="nk-tl-m nk-tl-b"></b><span>kupnja</span></span>'
            '<span><b class=nk-lj></b><span>rast cijene</span></span><span><b class="nk-tl-m nk-tl-p"></b><span>vrh</span></span>'
            '<span><b class="nk-tl-m nk-tl-s"></b><span>prva prodaja</span></span></div>'
            f'<ul class=ng-j>{"".join(li[:OTVORENO])}</ul>{more}{cut}'
            '<p class=ng-s>Rezultat je samo za taj skok, ne za cijeli token.</p></div>')


# ---------- brojke uz presudu ------------------------------------------------------------------------------------------

def ulog(pos, s):
    """"Obično uloži": medijan jedne kupnje iz ocjene, raspon (10. do 90. postotak) iz spremljenih kupnji."""
    med = (s or {}).get("median_buy_sol")
    if not med:
        return None
    sizes = sorted(p["cost"] / max(1, p.get("buys") or 1) for p in pos.values() if (p.get("cost") or 0) > 0)
    rng = None
    if sum(p.get("buys") or 0 for p in pos.values()) >= ULOG_N and len(sizes) >= 2:
        q = statistics.quantiles(sizes, n=10, method="inclusive")
        a, b = _sol(q[0], False).replace(rd.NBSP + "SOL", ""), _sol(q[-1], False)
        if a != b.replace(rd.NBSP + "SOL", ""):
            rng = f"od {a} do {b}"
    return {"name": "Obično uloži", "reason": "u jednu kupnju", "value": _sol(med, False), "sub": rng}


def pozicije(s):
    o, c = (s or {}).get("open"), (s or {}).get("closed")
    if o is None or c is None:
        return None
    return {"name": "Pozicije", "reason": f"otvorenih {rd.num(o)}, zatvorenih {rd.num(c)}", "value": rd.num(o + c)}


def sat_kupnje(pos):
    """"Najčešće kupuje": najboljih šest sati u danu (Zagreb), samo kad je kupnji dovoljno i navika jasna."""
    when = [dt.datetime.fromtimestamp(p["first_buy"], walletchart.TZ) for p in pos.values() if p.get("first_buy")]
    if len(when) < SAT_N or len({d.date() for d in when}) < SAT_DANA:
        return None
    per = [0] * 24
    for d in when:
        per[d.hour] += 1
    n, h0 = max((sum(per[(h + i) % 24] for i in range(SAT_H)), -h) for h in range(24))
    if n < SAT_UDIO * len(when):
        return None
    a = -h0
    return {"name": "Najčešće kupuje", "reason": "po zagrebačkom vremenu", "value": f"između {a} i {(a + SAT_H) % 24 or 24} h",
            "sub": rd.pct(n / len(when), sign=False, frac=True) + " kupnji"}
