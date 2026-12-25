"""What an ordinary user sees about the wallets, and the Autopilot's demo section (19.11., vlasnik: "The ordinary user
should only be informed: follow this wallet because of this and this"; "On the Autopilot page, while real money is
off, do as many demo trades as possible with wallet following").

  card_html()        "Novčanici koji rano kupuju" on /wallets and Pregled (every user). 5.12. (vlasnik: "nešto oku
                     ugodnije, korisnije ... isfiltrirano i sa konkretnim podacima, vizualima, grafovima"): only
                     CONFIRMED groups with real numbers on top, best first (rank_key), each row = short address + copy,
                     2-4 figures (SOL made on the jumps, sales with a profit, the typical jump, the last buy, our
                     following), a bar per jump and one plain verdict with 2-3 reasons; a fold (more_html) with his
                     result as a chart, the typical timing, the jumps one by one (token move, SOL in / out, a
                     buy-peak-sale line) and what our measurement of following him did. Groups without enough numbers
                     sit in a closed "Ostali" fold; the honest empty card before the first. Never weights / thresholds.
  reason(g, b)       the sentence of one group (b: its bundle row, when the group is also one)
  demo_html(owner)   "Demo praćenje novčanika (bez pravog novca)" on /pravi-trade while the real-money pause is on:
                     the open and recently closed demo trades of the sources in novpodaci.DEMO_SOURCES, each with the
                     wallet / group it followed and that one sentence. Display only: it reads league.db, never trades.

Neutral wording always: "kupuje prije pumpe", never a statement about who a wallet belongs to.
"""
import statistics
import time
from urllib.parse import quote

from insajderi import rezultat
from ui import novpodaci as P
from ui import redak as rd

CARD_N = 10
CARD_TITLE = "Novčanici koji rano kupuju"   # 25.12. (vlasnik): copying them has not paid off
CARD_EMPTY = ("Još skupljamo dokaze. Prvi popis objavit ćemo kad novčanici budu potvrđeni na novijim podacima.")
CARD_FOOT = "Statistika iz javnih podataka s lanca, nije financijski savjet; prošli rezultat ne jamči budući."
DEMO_TITLE = "Demo praćenje novčanika (bez pravog novca)"

CSS = """<style>
.nk-card{border:1px solid var(--line);border-radius:14px;background:var(--card);padding:6px 16px 12px;margin:14px 0 18px;
 min-width:0;overflow-wrap:anywhere}
.nk-card h2{font-size:18px;font-weight:700;margin:10px 0 2px;letter-spacing:-.01em}
.nk-sub{font-size:13px;color:var(--mut);margin:0 0 4px;line-height:1.4}
.nk-row{display:flex;flex-direction:column;gap:8px;padding:14px 0;border-bottom:1px solid var(--line);min-width:0}
.nk-row:last-of-type{border-bottom:0}
.nk-top{display:flex;align-items:center;gap:10px;min-width:0}
.nk-i{flex:none;width:24px;height:24px;border-radius:50%;background:var(--soft);color:var(--mut);font-size:12.5px;
 font-weight:700;display:flex;align-items:center;justify-content:center}
.nk-a{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:14px;min-width:0}
.nk-a code{font-size:13.5px;background:var(--soft);border-radius:6px;padding:2px 6px;color:var(--fg)}
.nk-a a{color:var(--acc);text-decoration:none;font-size:13px}
.nk-a button.nk-cp{font:inherit;font-size:12.5px;border:1px solid var(--line);border-radius:6px;background:var(--card);
 color:var(--fg);padding:2px 8px;cursor:pointer}
.nk-a button.nk-cp:hover{border-color:var(--acc);color:var(--acc)}
.nk-mid{display:flex;align-items:center;justify-content:space-between;gap:10px 14px;flex-wrap:wrap}
.nk-chips{display:flex;flex-wrap:wrap;gap:6px;min-width:0}
.nk-chip{display:flex;flex-direction:column;background:var(--soft);border-radius:10px;padding:5px 10px;min-width:0;line-height:1.2}
.nk-chip b{font-size:15px;font-weight:700;color:var(--fg);font-variant-numeric:tabular-nums;white-space:nowrap}
.nk-chip i{font-style:normal;font-size:11.5px;color:var(--mut)}
.nk-chip.pos b{color:var(--good-t,#15803d)}.nk-chip.neg b{color:var(--bad)}.nk-chip.old b{color:var(--mut)}
.nk-bars{flex:none;display:block}
.nk-bars .nk-base{stroke:var(--line);stroke-width:1}
.nk-g{fill:var(--good)}.nk-r{fill:var(--bad)}.nk-h{fill:var(--mut);opacity:.45}
.nk-s{font-size:14.5px;line-height:1.45;color:var(--fg);margin:0}
.nk-foot{font-size:12.5px;color:var(--mut);margin:10px 0 0;line-height:1.4}
.nk-empty{font-size:14.5px;color:var(--mut);margin:8px 0 6px;line-height:1.45}
.nk-tag{font-size:12px;color:var(--mut)}
.nk-more{margin:0}.nk-more>summary{cursor:pointer;font-size:13.5px;color:var(--acc);list-style:none;display:inline-flex;
 align-items:center;gap:6px;padding:4px 0}
.nk-more>summary::-webkit-details-marker{display:none}
.nk-more>summary::before{content:"";width:7px;height:7px;border-right:2px solid currentColor;border-bottom:2px solid currentColor;
 transform:rotate(-45deg);transition:transform .15s}
.nk-more[open]>summary::before{transform:rotate(45deg)}
.nk-in{border:1px solid var(--line);border-radius:12px;padding:12px;margin-top:6px;max-width:860px;display:flex;flex-direction:column;gap:12px}
.nk-chart{min-width:0}.nk-ct{font-size:13px;color:var(--mut);margin-bottom:4px;display:flex;justify-content:space-between;gap:8px}
.nk-ct b{font-variant-numeric:tabular-nums;white-space:nowrap}.nk-ct b.pos{color:var(--good-t,#15803d)}.nk-ct b.neg{color:var(--bad)}
.nk-cum{display:block;width:100%;height:70px}
.nk-cum .nk-area{opacity:.13}.nk-cum .nk-ln{fill:none;stroke-width:2}.nk-cum .nk-ln.nk-g{stroke:var(--good)}
.nk-cum .nk-ln.nk-r{stroke:var(--bad)}.nk-cum .nk-zero{stroke:var(--mut);stroke-dasharray:3 3;stroke-width:1;opacity:.6}
.nk-dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:8px;margin:0}
.nk-dl div{background:var(--soft);border-radius:8px;padding:6px 9px;min-width:0}
.nk-dl dt{font-size:11.5px;color:var(--mut)}.nk-dl dd{margin:1px 0 0;font-size:13.5px;font-weight:600}
.nk-leg{font-size:11.5px;color:var(--mut);margin:0;display:flex;align-items:center;gap:5px;flex-wrap:wrap}
.nk-leg .nk-tl-m{position:static;transform:none;display:inline-block;margin-left:6px}
.nk-lj{display:inline-block;width:16px;height:6px;border-radius:3px;background:var(--acc);opacity:.35;margin-left:6px}
.nk-js{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px}
.nk-j{display:flex;flex-direction:column;gap:4px;padding-bottom:10px;border-bottom:1px dashed var(--line)}
.nk-j:last-child{border-bottom:0;padding-bottom:0}
.nk-jh{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
.nk-jn{font-weight:600;font-size:14px}.nk-jn a{color:var(--acc);text-decoration:none}
.nk-tier{font-size:11px;font-weight:600;color:var(--acc);background:var(--soft);border-radius:6px;padding:1px 6px}
.nk-res{font-weight:700;font-variant-numeric:tabular-nums;font-size:14px}.nk-res small{font-weight:500;font-size:12px}
.nk-res.nk-tag{font-weight:400;font-size:12px}.nk-res.pos{color:var(--good-t,#15803d)}.nk-res.neg{color:var(--bad)}
.nk-jf{font-size:12.5px;color:var(--mut);line-height:1.4}
.nk-tl{position:relative;height:14px;margin:2px 6px}
.nk-tl-base{position:absolute;left:0;right:0;top:6px;height:2px;background:var(--line);border-radius:1px}
.nk-tl-j{position:absolute;top:4px;height:6px;border-radius:3px;background:var(--acc);opacity:.35}
.nk-tl-m{position:absolute;top:2px;width:10px;height:10px;border-radius:50%;transform:translateX(-50%);
 border:2px solid var(--card);box-sizing:border-box}
.nk-tl-b{background:var(--acc)}.nk-tl-s{background:var(--good)}.nk-tl-s.neg{background:var(--bad)}
.nk-tl-p{background:var(--warn,#d97706);border-radius:2px}
.nk-fw{font-size:13px;margin:0;line-height:1.45}.nk-fl{font-size:12.5px;margin:-6px 0 0;display:flex;gap:4px 12px;flex-wrap:wrap}
.nk-fl a,.nk-in a{color:var(--acc);text-decoration:none}
.nk-fl .pos{color:var(--good-t,#15803d)}.nk-fl .neg{color:var(--bad)}
.nk-o{gap:3px;padding:10px 0}
.nk-old{margin:8px 0 0;border-top:1px solid var(--line);padding-top:8px}.nk-old>summary{cursor:pointer;font-size:14px;color:var(--acc)}
@media(max-width:480px){.nk-card{padding:4px 12px 10px}.nk-chip{padding:4px 8px}.nk-chip b{font-size:14px}}
</style>"""
# capture phase + stopPropagation: a copy button inside a table row never also opens / closes the row (rangtable.JS)
COPY_JS = ("<script>if(!window.__nkcp){window.__nkcp=1;document.addEventListener('click',e=>{const b=e.target.closest"
           "&&e.target.closest('button[data-cp]');if(!b)return;e.stopPropagation();e.preventDefault();"
           "const m=b.dataset.cp,t=b.textContent;(navigator.clipboard?navigator.clipboard.writeText(m):Promise.reject())"
           ".then(()=>{b.textContent='Kopirano';setTimeout(()=>b.textContent=t,1500)},()=>prompt('Kopiraj adresu:',m))},true)}"
           "</script>")


def short(w):
    w = str(w or "")
    return w if len(w) <= 12 else f"{w[:4]}…{w[-4:]}"


def addr_html(w, full=False):
    """The address (short or full) + a copy button + Solscan in a new tab; all escaped."""
    w = str(w or "")
    if not w:
        return rd.DASH
    shown = w if full else short(w)
    return (f'<code translate=no title="{rd.h(w)}">{rd.h(shown)}</code>'
            f'<button type=button class=nk-cp data-cp="{rd.h(w)}" aria-label="Kopiraj adresu {rd.h(short(w))}">Kopiraj</button>'
            f'<a href="https://solscan.io/account/{quote(w)}" target=_blank rel="noopener noreferrer">Solscan ↗</a>')


def _na_tokenu(n):
    n = int(n or 0)
    return "tokenu" if n % 10 == 1 and n % 100 != 11 else "tokena"


def _tokena_n(n):
    n = int(n or 0)
    return "token" if n % 10 == 1 and n % 100 != 11 else "tokena"


def _u_skoku(n):
    n = int(n or 0)
    if n % 10 == 1 and n % 100 != 11:
        return "skoku"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "skoka"
    return "skokova"


def reason(g, b=None):
    """One plain sentence from a group's numbers (and its bundle row, when it is one)."""
    if b and (b.get("n_pumps") or 0) >= 2 and (b.get("n_members") or 0) >= 2:
        k, n = int(b["n_members"]), int(b["n_pumps"])
        return (f"Skupina od {k} povezanih novčanika koja je u {n} {_u_skoku(n)} kupila zajedno prije rasta"
                + ("; potvrđeno na novijim podacima." if g.get("confirmed_ts") else "."))
    n, n15 = int(g.get("n_tokens") or 0), int(g.get("n_pumps15") or 0)
    k = int(g.get("n_members") or len(g.get("members") or []) or 1)
    who = f"Skupina od {k} povezanih novčanika kupila je" if k > 1 else "Kupio je"
    sold = "prodala u rast" if k > 1 else "prodao u rast"
    big = f" ({n15} od 15 M $ naviše)" if n15 else ""
    tail = "; potvrđeno na novijim podacima." if g.get("confirmed_ts") else "; još se potvrđuje na novijim podacima."
    return f"{who} prije skoka na {n} {_na_tokenu(n)}{big} i {sold}{tail}"


def _bundle_by_owner(con):
    out = {}
    for b in P.bundles(con, limit=200):
        if b["bid"].startswith("o:"):
            out[b["bid"][2:]] = b
    return out


TIER_HR = {"pumpa15": "15 M $+", "pumpa2": "2–15 M $"}
PUMPS_SHOWN = 6
MIN_SOLD = 2            # a row on top needs at least this many tokens with both the SOL in and the SOL out
NEAR_TOP_S = 3600       # a first sale within an hour of the peak reads "blizu vrha"
INACTIVE_S = 7 * 86400
FETCH_ACTIVE = 40
FETCH_N = 40


def _skok_n(n):
    n = int(n or 0)
    return "skok" if n % 10 == 1 and n % 100 != 11 else "skoka" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "skokova"


def _dur(s):
    """Seconds in a human unit, never raw minutes over 90: "oko 40 minuta", "oko 17 sati", "oko 3 dana"."""
    from ui import novjasno as J
    return J.when_lead(abs(float(s)) / 60) if s is not None else None


def _jump(p):
    """One stored jump enriched with what a follower can read: his result in SOL and %, the token's jump (MC at its
    start -> at the peak), how long before the jump he bought and where his first sale fell against the peak."""
    j = dict(p)
    si, so = p.get("sol_in"), p.get("sol_out")
    j["sold"] = bool(p.get("sold_into")) and so is not None and so > 0
    if "rez_sol" in p:   # 25.12.: a token's trade counted once (novpodaci.trades_of), None = not known
        j["res_sol"] = p["rez_sol"] if j["sold"] and si else None
        # a partly sold position: the % is of what the sold part cost, and the row says that only a part was sold
        cost, j["dio"] = rezultat.dio(si, so, j["res_sol"]) if j["res_sol"] is not None else (None, False)
        j["res_pct"] = j["res_sol"] / cost if cost else None
    else:
        j["res_sol"] = (so - si) if j["sold"] and si else None
        j["res_pct"] = (so / si - 1) if j["sold"] and si else None
    mc0, pk = p.get("mcap0"), p.get("peak_mc")
    j["grow"] = (pk / mc0 - 1) if mc0 and pk and mc0 > 0 else p.get("peak_x")
    lead = p.get("lead_s")
    if lead is None and p.get("buy_ts") and p.get("t0"):
        lead = p["t0"] - p["buy_ts"]
    j["lead"] = lead
    fs, pt = p.get("first_sell_ts"), p.get("peak_ts")
    j["vs_peak"] = (fs - pt) if fs and pt else None
    return j


def stats(g, pumps, hist=None, follow=None, now=None, bundle=None):
    """The numbers of one group's row (never shown as a formula; card_html ranks by them). pumps: one row a TOKEN
    (novpodaci.trades_of), so every count, share and sum below has each trade once."""
    now = now or time.time()
    js = [_jump(p) for p in pumps]
    sold = [j for j in js if j["res_sol"] is not None]
    wins = sum(1 for j in sold if j["res_sol"] > 0)
    grows = [j["grow"] for j in js if j["grow"] is not None]
    leads = [j["lead"] for j in js if j["lead"] is not None and j["lead"] >= 0]
    vsp = [j["vs_peak"] for j in sold if j["vs_peak"] is not None]
    n15 = sum(1 for j in js if j.get("tier15", j.get("tier") == "pumpa15")) if js else int(g.get("n_pumps15") or 0)
    last = g.get("last_seen")
    return {"jumps": js, "n": len(js) or int(g.get("n_tokens") or 0), "n15": n15, "sold": len(sold), "wins": wins,
            "profit": sum(j["res_sol"] for j in sold) if sold else None,
            "sol_in": sum(j["sol_in"] for j in sold if j.get("sol_in")) if sold else None,
            "grow": statistics.median(grows) if grows else None,
            "lead": statistics.median(leads) if leads else None,
            "vs_peak": statistics.median(vsp) if vsp else None,
            "last": last, "active": bool(last and last >= now - INACTIVE_S),
            "has_data": len(sold) >= MIN_SOLD, "hist": hist, "follow": follow, "bundle": bundle,
            "k": int(g.get("n_members") or len(g.get("members") or []) or 1)}


def rank_key(s):
    """Active in the last 7 days first, then more tokens sold with a profit than without, the SOL made, tokens
    of 15 M $ or more, the newest buy."""
    return (not s["active"], -(s["wins"] - (s["sold"] - s["wins"])), -(s["profit"] or 0), -s["n15"], -(s["last"] or 0))


def _peak_txt(v):
    if v is None:
        return None
    if abs(v) <= NEAR_TOP_S:
        return "blizu vrha"
    return f"{_dur(v)} {'prije' if v < 0 else 'nakon'} vrha"


def verdict(s):
    """One plain line: the headline and 2-3 reasons from the row's own numbers."""
    from ui import novjasno as J
    sold, wins, prof = s["sold"], s["wins"], s["profit"] or 0
    if sold and prof > 0 and wins * 10 >= sold * 6:
        head = "Ulazi rano i izlazi u rast"
    elif prof > 0:
        head = "Ulazi rano, zarađuje na dijelu tokena"
    else:
        head = "Ulazi rano, ali izlazi slabo"
    why = []
    if sold:
        why.append(f"izlaz s dobiti na {rd.num(wins)} od {rd.num(sold)} tokena "
                   f"(ukupno {rd.sol(prof, 1, sign=True)})")
    if s["lead"] is not None:
        why.append(f"kupnja obično {_dur(s['lead'])} prije skoka")
    pk = _peak_txt(s["vs_peak"])
    if pk and len(why) < 3 and pk == "blizu vrha":
        why.append("prva prodaja obično blizu vrha")
    if s["n15"] and len(why) < 3:
        why.append(f"{rd.num(s['n15'])} od {rd.num(s['n'])} tokena vrijedilo je 15 M $ ili više")
    return f"{head}: {J.join(why[:3])}." if why else f"{head}."


def _chip(val, label, tone=""):
    return f'<span class="nk-chip {tone}"><b>{rd.h(val)}</b><i>{rd.h(label)}</i></span>'


def bars_svg(js):
    """The row's small picture: one bar per token, oldest left; up = sold with a profit (height = the %), down = a loss,
    a dot = no sale while it rose. Fixed size, no script."""
    js = sorted(js, key=lambda j: j.get("t0") or 0)[-14:]
    if not js:
        return ""
    w, gap, mid, hmax = 7, 3, 17, 15
    out = []
    for i, j in enumerate(js):
        x = i * (w + gap)
        r = j["res_pct"]
        if r is None:
            out.append(f'<rect class=nk-h x="{x}" y="{mid - 1.5}" width="{w}" height="3" rx="1.5"/>')
            continue
        hgt = max(2.0, min(abs(r), 3.0) / 3.0 * hmax)
        y = mid - hgt if r >= 0 else mid
        out.append(f'<rect class="{"nk-g" if r >= 0 else "nk-r"}" x="{x}" y="{y:.1f}" width="{w}" height="{hgt:.1f}" '
                   f'rx="1.5"/>')
    width = len(js) * (w + gap) - gap
    up = sum(1 for j in js if (j["res_pct"] or 0) > 0)
    label = f"Rezultat po tokenu: {up} od {len(js)} u plusu"
    return (f'<svg class=nk-bars width="{width}" height="34" viewBox="0 0 {width} 34" role=img aria-label="{rd.h(label)}">'
            f'<line class=nk-base x1="0" x2="{width}" y1="{mid}" y2="{mid}"/>{"".join(out)}</svg>')


def cum_svg(js):
    """The fold's chart: his summed SOL result token by token (oldest left), a dashed zero line."""
    pts = [j["res_sol"] for j in sorted(js, key=lambda j: j.get("t0") or 0) if j["res_sol"] is not None]
    if len(pts) < 2:
        return ""
    cum, acc = [0.0], 0.0
    for v in pts:
        acc += v
        cum.append(acc)
    lo, hi = min(cum), max(cum)
    span = (hi - lo) or 1.0
    W, H, pad = 300, 70, 6
    xy = [(i / (len(cum) - 1) * W, pad + (hi - v) / span * (H - 2 * pad)) for i, v in enumerate(cum)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in xy)
    zy = pad + (hi - 0) / span * (H - 2 * pad)
    area = f"0,{zy:.1f} {line} {W},{zy:.1f}"
    tone = "nk-g" if acc >= 0 else "nk-r"
    return (f'<svg class=nk-cum viewBox="0 0 {W} {H}" preserveAspectRatio=none role=img '
            f'aria-label="{rd.h(f"Zbroj rezultata kroz {len(pts)} tokena: {rd.sol(acc, 2, sign=True)}")}">'
            f'<polygon class="{tone} nk-area" points="{area}"/>'
            f'<line class=nk-zero x1="0" x2="{W}" y1="{zy:.1f}" y2="{zy:.1f}" vector-effect=non-scaling-stroke/>'
            f'<polyline class="nk-ln {tone}" points="{line}" vector-effect=non-scaling-stroke/></svg>')


def timeline(j):
    """Buy -> jump start -> peak -> first sale on one line, positioned in % (HTML, so nothing is stretched)."""
    ts = {k: j.get(k) for k in ("buy_ts", "t0", "peak_ts", "first_sell_ts")}
    have = [v for v in ts.values() if v]
    if len(have) < 2:
        return ""
    lo, hi = min(have), max(have)
    span = (hi - lo) or 1

    def pos(v):
        return f"{(v - lo) / span * 100:.1f}%"
    out = '<div class=nk-tl aria-hidden=true><span class=nk-tl-base></span>'
    if ts["t0"] and ts["peak_ts"] and ts["peak_ts"] > ts["t0"]:
        out += f'<span class=nk-tl-j style="left:{pos(ts["t0"])};width:{(ts["peak_ts"] - ts["t0"]) / span * 100:.1f}%"></span>'
    if ts["buy_ts"]:
        out += f'<span class="nk-tl-m nk-tl-b" style="left:{pos(ts["buy_ts"])}"></span>'
    if ts["peak_ts"]:
        out += f'<span class="nk-tl-m nk-tl-p" style="left:{pos(ts["peak_ts"])}"></span>'
    if ts["first_sell_ts"]:
        tone = "nk-tl-s" + (" neg" if (j["res_sol"] or 0) < 0 else "")
        out += f'<span class="nk-tl-m {tone}" style="left:{pos(ts["first_sell_ts"])}"></span>'
    return out + '</div>'


def _ime(tok, sym):
    """25.12.: the attributes and the text of a token's link: the short address stands in its description."""
    from ui import novgraf
    n = str(sym or short(tok))
    return "translate=no" + novgraf.opis(tok, n), rd.h(n)


def _jump_li(j):
    from ui import novjasno as J
    tok = str(j.get("token") or "")
    opis, sym = _ime(tok, j.get("symbol"))
    name = f'<a href="/token/{quote(tok)}" {opis}>{sym}</a>' if tok else sym
    tier = TIER_HR.get(j.get("tier"))
    head = (f'<div class=nk-jh><span class=nk-jn>{name}'
            + (f' <span class=nk-tier>{rd.h(tier)}</span>' if tier else "")
            + (f' <span class=nk-tag>{rd.h(J.day(j["t0"]))}</span>' if j.get("t0") else "") + '</span>')
    if j["res_pct"] is not None:
        tone = rd.tone(j["res_pct"])
        head += (f'<span class="nk-res {tone}">{rd.h(rd.pct(j["res_pct"], 0, sign=True, frac=True))} '
                 f'<small>({rd.h(rd.sol(j["res_sol"], 2, sign=True))})</small></span>')
    else:
        head += f'<span class="nk-res nk-tag">{"rezultat nije poznat" if j.get("sold_into") else "bez prodaje dok je rastao"}</span>'
    head += '</div>'
    facts = []
    if j["lead"] is not None and j["lead"] >= 0:
        facts.append(f"kupio {_dur(j['lead'])} prije skoka")
    pk = _peak_txt(j["vs_peak"]) if j["sold"] else None
    if pk:
        facts.append(f"prva prodaja {pk}")
    money = []
    if j.get("sol_in"):
        money.append(f"uložio {rd.sol(j['sol_in'], 2)}")
    if j["sold"]:
        money.append(f"izašlo {rd.sol(j['sol_out'], 2)}")
        if j.get("dio"):
            money.append("prodao samo dio")
    if j.get("mcap0") and j.get("peak_mc"):
        money.append(f"token {rd.usd(j['mcap0'])} → {rd.usd(j['peak_mc'])}"
                     + (f" ({rd.pct(j['grow'], 0, sign=True, frac=True)})" if j["grow"] is not None else ""))
    elif j["grow"] is not None:
        money.append(f"skok tokena {rd.pct(j['grow'], 0, sign=True, frac=True)}")
    return (f'<li class=nk-j>{head}{timeline(j)}'
            + (f'<div class=nk-jf>{rd.h(" · ".join(facts))}</div>' if facts else "")
            + (f'<div class=nk-jf>{rd.h(" · ".join(money))}</div>' if money else "") + '</li>')


def _pick(js):
    """The most informative jumps: those with his SOL in and out first, newest first; shown newest first."""
    best = sorted(js, key=lambda j: (j["res_sol"] is not None, j.get("t0") or 0), reverse=True)[:PUMPS_SHOWN]
    return sorted(best, key=lambda j: -(j.get("t0") or 0))


def _follow_txt(f):
    from ui import novjasno as J
    if not f or not (f.get("n") or f.get("open")):
        return "Naše praćenje (bez pravog novca) još nije uhvatilo njegovu kupnju."
    if not f.get("n"):
        return (f"Naše praćenje (bez pravog novca): {J.cnt(f['open'], 'otvoren ulaz', 'otvorena ulaza', 'otvorenih ulaza')}, "
                "rezultat još nije poznat.")
    t = (f"Kad smo pratili njegove kupnje (bez pravog novca, nakon troška): "
         f"{J.cnt(f['n'], 'zatvoren ulaz', 'zatvorena ulaza', 'zatvorenih ulaza')}, {rd.num(f['wins'])} u plusu, "
         f"prosječno {rd.pct(f['mean'], 1, sign=True, frac=True)}")
    if f.get("open"):
        t += f"; još {rd.num(f['open'])} otvoreno"
    return t + "."


def more_html(g, s, now=None):
    """The fold under a row (closed by default): his result jump by jump as a chart, the typical timing, every shown
    jump with the token's move, his SOL in / out and a buy-peak-sale line, the wallets' whole history and what our
    following of him did."""
    from kvaliteta import zdravlje
    from ui import novjasno as J
    js = s["jumps"]
    head = f'Pogledaj tokene i rezultat ({rd.num(s["n"])})'
    parts = []
    cum = cum_svg(js)
    if cum:
        parts.append(f'<div class=nk-chart><div class=nk-ct>Zbroj njegovih rezultata, token po token '
                     f'<b class="{rd.tone(s["profit"])}">{rd.h(rd.sol(s["profit"], 2, sign=True))}</b></div>{cum}</div>')
    facts = []
    if s["lead"] is not None:
        facts.append(("Kupuje obično", f"{_dur(s['lead'])} prije skoka"))
    pk = _peak_txt(s["vs_peak"])
    if pk:
        facts.append(("Prva prodaja obično", pk))
    if s["sol_in"]:
        facts.append(("Uložio u prodane tokene", rd.sol(s["sol_in"], 2)))
    if s["n"]:
        facts.append(("Tokeni od 15 M $ naviše", f"{rd.num(s['n15'])} od {rd.num(s['n'])}"))
    h = s.get("hist")
    if h and h.get("n_scored") and h.get("realized_sol") is not None:
        facts.append(("Cijela povijest trgovanja", f"{rd.sol(h['realized_sol'], 1, sign=True)}, u plusu "
                      f"{rd.pct(h.get('profitable_share'), sign=False, frac=True)} novčanika"))
    if s["k"] > 1:
        facts.append(("Novčanika u skupini", rd.num(s["k"])))
    b = s.get("bundle")
    if b and (b.get("n_pumps") or 0) >= 2 and (b.get("n_members") or 0) >= 2:
        facts.append(("Kupuju zajedno prije rasta", f"{rd.num(b['n_pumps'])} {_skok_n(b['n_pumps'])}, "
                      f"{rd.num(b['n_members'])} novčanika"))
    if facts:
        parts.append('<dl class=nk-dl>' + "".join(f'<div><dt>{rd.h(a)}</dt><dd>{rd.h(b)}</dd></div>' for a, b in facts)
                     + '</dl>')
    # 25.12.: a token that looks staged is on no list; the figures above still count it
    shown = _pick(zdravlje.bez(js, lambda j: j.get("token")))
    zadnji = zdravlje.bez(((s.get("follow") or {}).get("last") or ()), lambda x: x[1])
    from imenik import citaj      # 25.12.: the tokens the jumps and our copies hold no name for
    imena = citaj.simboli([j.get("token") for j in shown if not j.get("symbol")] + [x[1] for x in zadnji if not x[0]])
    shown = [dict(j, symbol=j.get("symbol") or imena.get(j.get("token"))) for j in shown]
    if shown:
        parts.append('<p class=nk-leg><span class="nk-tl-m nk-tl-b"></span> kupnja <span class=nk-lj></span> skok '
                     '<span class="nk-tl-m nk-tl-p"></span> vrh <span class="nk-tl-m nk-tl-s"></span> prva prodaja</p>'
                     '<ul class=nk-js>' + "".join(_jump_li(j) for j in shown) + '</ul>'
                     + (f'<p class=nk-tag>Prikazano {rd.num(len(shown))} od {rd.num(len(js))} tokena, najnoviji prvi.</p>'
                        if len(js) > len(shown) else ""))
    elif js:
        parts.append('<p class=nk-tag>Skokovi su bili na tokenima koji izgledaju namješteno, pa ih ne prikazujemo.</p>')
    else:
        parts.append('<p class=nk-tag>Pojedinačni skokovi još nisu spremljeni za ovaj novčanik.</p>')
    f = s.get("follow")
    ft = f'<p class=nk-fw>{rd.h(_follow_txt(f))}</p>'
    if zadnji:
        ft += '<p class=nk-fl>' + " ".join(
            '<a href="/token/{}" {}>{}</a> '.format(quote(str(tok or "")), *_ime(tok, sym or imena.get(tok)))
            + f'<span class="{rd.tone(net)}">{rd.h(rd.pct(net, 0, sign=True, frac=True))}</span>'
            for sym, tok, net, _ts in zadnji) + '</p>'
    parts.append(ft)
    last = s.get("last")
    if last:
        parts.append(f'<p class=nk-tag>Zadnja kupnja {rd.h(rd.ago(last, now))} ({rd.h(J.day(last))}).</p>')
    return f'<details class=nk-more><summary>{head}</summary><div class=nk-in>{"".join(parts)}</div></details>'


def _members_tag(g):
    more = len(g.get("members") or []) - 1
    return (f'<span class=nk-tag>+{more} povezan{"" if more == 1 else "ih" if more >= 5 else "a"}</span>'
            if more > 0 else "")


def _card_row(g, s, i, now):
    lead = (g["members"] or [g["owner"]])[0]
    chips = []
    if s["profit"] is not None:
        chips.append(_chip(rd.sol(s["profit"], 1, sign=True), "zarada na skokovima", rd.tone(s["profit"])))
    if s["sold"]:
        chips.append(_chip(f"{rd.num(s['wins'])} od {rd.num(s['sold'])}", "prodaja s dobiti"))
    if s["grow"] is not None:
        chips.append(_chip(rd.pct(s["grow"], 0, sign=True, frac=True), "tipičan skok tokena"))
    f = s.get("follow")
    if f and (f.get("n") or 0) >= 3 and f.get("mean") is not None:
        chips.append(_chip(rd.pct(f["mean"], 0, sign=True, frac=True), "naše praćenje", rd.tone(f["mean"])))
    if s["last"]:
        chips.append(_chip(rd.ago(s["last"], now), "zadnja kupnja", "" if s["active"] else "old"))
    return (f'<article class=nk-row data-owner="{rd.h(g["owner"])}"><div class=nk-top><span class=nk-i>{i}</span>'
            f'<div class=nk-a>{addr_html(lead)}{_members_tag(g)}</div></div>'
            f'<div class=nk-mid><div class=nk-chips>{"".join(chips)}</div>{bars_svg(s["jumps"])}</div>'
            f'<p class=nk-s>{rd.h(verdict(s))}</p>{more_html(g, s, now)}</article>')


def _other_row(g, s, now):
    """A confirmed group without enough numbers for the top: one short line, no fold."""
    bits = [f"{rd.num(s['n'])} {_tokena_n(s['n'])}"]
    if s["sold"]:
        bits.append(f"{rd.num(s['sold'])} s poznatim izlazom")
    if s["last"]:
        bits.append(f"zadnja kupnja {rd.ago(s['last'], now)}")
    lead = (g["members"] or [g["owner"]])[0]
    return (f'<div class="nk-row nk-o" data-owner="{rd.h(g["owner"])}"><div class=nk-a>{addr_html(lead)}'
            f'{_members_tag(g)}</div><div class=nk-tag>{rd.h(" · ".join(bits))}; brojke se još skupljaju.</div></div>')


FEED_S = 48 * 3600      # how far back the live feed is asked (as ui/pages._last_buy)


def zadnje_kupnje(gs, now=None):
    """{owner: ts} of the newest buy of each group's wallets that our own databases know: the live feed (hype.db
    chain_trades, by its ts index), then the stored trades (wallets.db wallet_trades, by its wallet index). 25.12.:
    i2_pp.last_seen moves only when a pass reads the wallet, so /wallets said "prije 24 d" about a wallet that bought
    46 minutes ago, and Pregled the other. Both pages now read this. {} without the databases; never raises."""
    from ui import data
    now = int(now or time.time())
    own = {}
    for g in gs:
        for w in list(g.get("members") or []) or [g["owner"]]:
            own.setdefault(w, g["owner"])
    if not own:
        return {}
    out = {}

    def add(w, ts):
        if w in own and ts and ts <= now + 60:
            out[own[w]] = max(out.get(own[w], 0), int(ts))
    try:
        for r in data.q(data.HYPE_DB, "SELECT wallet, MAX(ts) AS ts FROM chain_trades WHERE ts >= ? AND side = 'buy' "
                                      "GROUP BY wallet", (now - FEED_S,)):
            add(r["wallet"], r["ts"])
        for w in [w for w in own if own[w] not in out]:   # one seek a wallet, never all its stored rows
            for r in data.multi("wallets", "SELECT ts FROM wallet_trades WHERE wallet=? AND kind='buy' ORDER BY ts DESC "
                                "LIMIT 1", (w,)):
                add(w, r["ts"])
    except Exception as e:  # noqa: BLE001 - the card then shows the time it had
        print(f"novčanici zadnja kupnja: {type(e).__name__}: {e}"[:200], flush=True)
    return out


MIN_PRACENJA = 10          # followed wallets with a result before their share is spoken of


def recenica_pracenje(sts):
    """The card's sentence, the same on Pregled and on /wallets: of the wallets it lists, how many were in plus when WE
    followed them (stats()["follow"]: closed entries without real money, after costs)."""
    from ui import zakljucci as Z
    v = [s["follow"]["mean"] for s in sts if (s.get("follow") or {}).get("n") and s["follow"].get("mean") is not None]
    n, k = len(v), sum(1 for x in v if x > 0)
    if n < MIN_PRACENJA:
        return Z.S("novcanici_malo", "Ovi novčanici rano kupuju tokene koji kasnije skoče. Još ne znamo isplati li se pratiti ih.",
                   "These wallets buy tokens early, before they jump. We do not know yet whether following them pays.")
    if k * 3 < n:
        return Z.S("novcanici_minus", "Ovi novčanici sami često zarade, ali kad smo ih mi pratili, u plusu {b} {k} od {n}.",
                   "These wallets often make money themselves, but when we followed them only {k} of {n} were in profit.", k=k, n=n,
                   b=("nije bio nijedan:" if not k else "je bio samo" if k == 1 else "je bilo samo", ""))
    if k * 5 <= n * 3:
        return Z.S("novcanici_mix", "Kad smo ih pratili, neki su novčanici bili u plusu, a neki u minusu ({k} od {n} u plusu).",
                   "When we followed them some wallets were up and some down ({k} of {n} up).", k=k, n=n)
    return Z.S("novcanici_plus", "Kad smo ih pratili, u plusu je bilo {k} od {n} novčanika. To ne jamči isto ubuduće.",
               "When we followed them, {k} of {n} wallets were up. That does not guarantee the same again.", k=k, n=n)


def u_minusu(s):
    """True when a group loses money: on the tokens it sold into a rise, or over its whole measured history. Such a
    group is never in the card "koje vrijedi pratiti" (25.12.); a result that is not known is no loss."""
    h = s.get("hist") or {}
    return ((s["profit"] is not None and s["profit"] <= 0)
            or bool(h.get("n_scored") and h.get("realized_sol") is not None and h["realized_sol"] < 0))


def card_html(con=None, n=CARD_N, active_s=None, activity=None, now=None):
    """The card (HTML). 5.12. (vlasnik: "nešto oku ugodnije, korisnije ... isfiltrirano i sa konkretnim podacima,
    vizualima, grafovima, da se može otvoriti, proširiti"): only confirmed groups with real numbers on top (at least
    MIN_SOLD tokens with his SOL in and out), best first (rank_key), each row with 2-4 figures, a bar per jump, one
    plain verdict and a fold (more_html); the rest in a closed "Ostali" fold; the honest empty card before the first.
    active_s (Pregled, 1.12.): only groups active in the last active_s seconds on top, the others behind "Prikaži
    neaktivne"; activity = {owner: ts} of buys seen since moves last_seen forward.
    25.12.: the last buy is the newest one our databases know, on every page (zadnje_kupnje), and a group in minus is
    in no part of the card (u_minusu); fewer rows is fine."""
    own = con is None
    con = con if con is not None else P.ins_con()
    try:
        gs = P.confirmed_groups(con, max(n, FETCH_N)) if con is not None else []
        owners = [g["owner"] for g in gs]
        pumps = P.trades_of(con, owners) if gs else {}
        hist = P.hist_of(con, owners) if gs else {}
        bun = _bundle_by_owner(con) if gs else {}
    finally:
        if own and con is not None:
            con.close()
    follow = P.follow_of(owners, now=now) if gs else {}
    now = now or time.time()
    svjeze = zadnje_kupnje(gs, now)
    for g in gs:
        a = max((activity or {}).get(g["owner"]) or 0, svjeze.get(g["owner"]) or 0)
        if a and a > (g.get("last_seen") or 0):
            g["last_seen"] = a
    st = {g["owner"]: stats(g, pumps.get(g["owner"], []), hist.get(g["owner"]), follow.get(g["owner"]), now,
                            bun.get(g["owner"])) for g in gs}
    n_gs = len(gs)
    gs = [g for g in gs if not u_minusu(st[g["owner"]])]
    if active_s:
        for s in st.values():
            s["active"] = bool(s["last"] and s["last"] >= now - active_s)
    good = sorted((g for g in gs if st[g["owner"]]["has_data"]), key=lambda g: rank_key(st[g["owner"]]))
    rest = sorted((g for g in gs if not st[g["owner"]]["has_data"]), key=lambda g: -(st[g["owner"]]["last"] or 0))
    old = []
    if active_s:
        old = [g for g in good if not st[g["owner"]]["active"]]
        good = [g for g in good if st[g["owner"]]["active"]]
    top = good[:n]
    rest = good[n:] + rest
    rows = [_card_row(g, st[g["owner"]], i, now) for i, g in enumerate(top, 1)]
    if rows:
        body = ('<p class=nk-sub>Samo novčanici potvrđeni na novijim podacima, s brojkama. Najbolji prvi: tko češće '
                'izlazi s dobiti, više zarađuje i nedavno kupuje. Svaki trade brojan je jednom.</p>' + "".join(rows))
    elif old:
        body = '<p class=nk-empty>Nijedan potvrđeni novčanik nije kupovao u zadnjih 7 dana.</p>'
    elif rest:
        body = '<p class=nk-empty>Potvrđeni novčanici još nemaju dovoljno brojki za usporedbu; popis je ispod.</p>'
    elif n_gs:
        body = '<p class=nk-empty>Trenutačno nijedan potvrđeni novčanik nije u plusu.</p>'
    else:
        body = f'<p class=nk-empty>{rd.h(CARD_EMPTY)}</p>'
    if old:
        body += (f'<details class=nk-old><summary>Prikaži neaktivne ({rd.num(len(old))})</summary>'
                 + "".join(_card_row(g, st[g["owner"]], i, now) for i, g in enumerate(old, 1)) + '</details>')
    if rest:
        body += (f'<details class=nk-old><summary>Ostali potvrđeni ({rd.num(len(rest))})</summary>'
                 + "".join(_card_row(g, st[g["owner"]], i, now) if st[g["owner"]]["has_data"]
                           else _other_row(g, st[g["owner"]], now) for i, g in enumerate(rest, len(top) + 1))
                 + '</details>')
    if any(p.get("privremeno") for ps in pumps.values() for p in ps):   # a busy database: said, and the copy is not kept
        from ui import pagecache
        body = ('<p class=nk-empty>Rezultate trenutačno ne možemo učitati. Pokušaj ponovno za minutu.</p>'
                + pagecache.PRIVREMENO + body)
    from ui import zakljucci as Z
    zak = Z.tekst(recenica_pracenje(st[g["owner"]] for g in gs)) if gs else ""
    return (f'{CSS}<section class=nk-card id=vrijedi-pratiti><h2>{rd.h(CARD_TITLE)}</h2>{zak}{body}'
            f'<p class=nk-foot>{rd.h(CARD_FOOT)}</p></section>{COPY_JS}')


# ---------- the Autopilot's demo section -----------------------------------------------------------------------------

def _wallet_sentence(h):
    if not h or not h.get("scored"):
        return "povijest novčanika još se računa."
    bits = [f"{rd.num(h.get('closed'))} zatvorenih tradeova",
            f"{rd.pct(h.get('win_rate'), sign=False, frac=True)} u plusu"]
    if h.get("realized") is not None:
        bits.append(f"ostvareno {rd.sol(h.get('realized'), 2, sign=True)}")
    # 8.12. (prijedlog 8): what the mark measures, not "dokazan"
    txt = ", ".join(bits) + ("; u plusu i na starijim i na novijim danima." if h.get("proven") else ".")
    return txt[:1].upper() + txt[1:]


def _why(t, icon, hist, bundles=None):
    f = t.get("follow")
    if f and f[0] == "bundle":
        b = (bundles or {}).get(f[1]) or next((x for k, x in (bundles or {}).items() if k[2:] == f[1]), None)
        who = f"bundle {short(f[1][2:] if str(f[1])[:2] in ('o:', 'p:') else f[1])}" + (
            f" (novčanik {short(f[2])})" if f[2] else "")
        return who, (reason({}, b) if b else "bundle više nije na popisu.")
    if f and f[0] == "group":
        g = P.group_of(icon, f[1]) if icon is not None else None
        who = f"grupa {short(f[1])} (novčanik {short(f[2])})"
        if g:
            return who, reason(g)
        old = P.i2_group_why(icon, f[1]) if icon is not None else None
        return who, (str(old[0]) if old and old[0] else "razlog grupe još nije spremljen.")
    if f and f[0] == "wallet":
        return f"novčanik {short(f[1])}", _wallet_sentence(hist.get(f[1]))
    return str(t.get("source") or "")[:80], ""


def _ret_cell(t):
    if t["status"] == "open":
        return '<span class=mut>otvoreno</span>'
    r = t.get("ret")
    if r is None:
        return rd.DASH
    tone = rd.tone(r)
    return f'<span class="{tone}">{rd.h(rd.pct(r, 1, sign=True, frac=True))}</span>'


MC_HR = {"15-200M": "15–200 M $", "2-15M": "2–15 M $", "<2M": "ispod 2 M $", ">200M": "iznad 200 M $", "?": "MC nepoznat"}


def _summary_line(st):
    """Per source and MC bucket from insajderi/pp_live.day_stats: the closed trades' mean NET of the real round trip
    (never under 3 %), the same rule as the data job's daily line."""
    def part(src, key="svi"):
        x = (st.get(src) or {}).get(key) or {}
        return (f"n={rd.num(x['n'])}, {rd.pct(x.get('mean_pct'), 1, sign=True)}" if x.get("n") else "n=0")
    return ("Zatvoreni, neto nakon stvarnog troška (nikad ispod 3 %): prije pumpe 15–200 M $ "
            f"{part('prije_pumpe', '15-200M')}; 2–15 M $ {part('prije_pumpe', '2-15M')}; kandidati "
            f"{part('prije_pumpe_kandidat')}; bundle {part('bundle')}; kopija novčanika u plusu i na novijima {part('kopija')}; "
            f"insajderi2 {part('insajderi2')}.")


def demo_html(owner=False, now=None, path_league=None):
    """The section while real money is paused; "" otherwise (the page hides the card)."""
    if not P.pause_on():
        return ""
    now = int(now or time.time())
    opened, closed = P.demo_trades(P.DEMO_SOURCES, 20, 14, path_league, now)
    s = P.demo_summary(P.DEMO_SOURCES, 14, path_league, now)
    icon = P.ins_con()
    try:
        ws = [t["follow"][1] for t in opened + closed if t.get("follow") and t["follow"][0] == "wallet"]
        hist = {h["wallet"]: h for h in P.wallet_history(ws, extra_top=0)[0]} if ws else {}
        bundles = {b["bid"]: b for b in P.bundles(icon, 200)} if icon is not None else {}
        rows = []
        for t in opened + closed:
            who, why = _why(t, icon, hist, bundles)
            tok = t.get("token") or ""
            name = rd.h(t.get("symbol") or short(tok))
            label = P.DEMO_LABEL.get(t.get("kind"), t.get("kind") or "")
            tag = " · ".join(x for x in (label, MC_HR.get(t.get("mc_bucket") or "?", t.get("mc_bucket"))) if x)
            rows.append(
                f'<tr><td><a href="/token/{quote(tok)}" translate=no>{name}</a><br><span class=mut '
                f'style="font-weight:400;font-size:12.5px">{rd.h(tag)}</span></td>'
                f'<td class=mut>{rd.h((time.strftime("%d.%m. %H:%M", rd.zg(t["opened_ts"])) + " CET") if t.get("opened_ts") else rd.DASH)}'
                f'<br>{rd.h(rd.usd(t.get("size_usd")))}</td><td>{_ret_cell(t)}</td>'
                f'<td class="nk-why wrap"><b>{rd.h(who)}</b>{": " + rd.h(why) if why else ""}</td></tr>')
    finally:
        if icon is not None:
            icon.close()
    rng = ""
    if s["from"] and s["to"]:
        rng = f' ({time.strftime("%d.%m.", rd.zg(s["from"]))}–{time.strftime("%d.%m.", rd.zg(s["to"]))})'
    summ = f"Otvoreno: {rd.num(s['open'])}; zatvoreno u 14 dana: {rd.num(s['closed'])}{rng}."
    table = ('<div class=rt-wrap><table class="rt nk-dt"><thead><tr><th scope=col>Token</th><th scope=col>Ulaz</th>'
             '<th scope=col>Rezultat (bez troška)</th><th scope=col>Zašto</th></tr></thead><tbody>' + "".join(rows)
             + '</tbody></table></div>') if rows else (
        '<p class=apx-empty>Demo još nije otvorio nijedan trade po novčanicima. Kupuje kad praćeni novčanik ili grupa '
        'kupi novi token.</p>')
    from ui import rangtable
    return (rangtable.CSS + f'<style>.nk-dt{{min-width:640px}}.nk-dt td.nk-why{{white-space:normal;text-align:left;min-width:280px;'
            f'line-height:1.4}}.nk-dt td:nth-child(2),.nk-dt th:nth-child(2),.nk-dt th:nth-child(4){{text-align:left}}table.nk-dt.cards{{min-width:0!important}}table.nk-dt.cards td.nk-why{{min-width:0;max-width:none;grid-column:1/-1}}</style>'
            f'<h2 class=apx-h2 data-sec="">{rd.h(DEMO_TITLE)}</h2>'
            f'<p class=apx-mut>Pravi novac je pauziran; demo računi prate novčanike i grupe koje kupuju prije pumpe. '
            f'{rd.h(summ)}</p><p class=apx-mut style="margin-top:4px">{rd.h(_summary_line(s.get("stats") or {}))}</p>'
            f'{table}')
