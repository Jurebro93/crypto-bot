"""Static HTML report: Kaplan-Meier curves (inline SVG) + checkpoint table + newest graduations."""
import html
import json
import time

from longtail.analyze import CHECKPOINTS, MIN_GROUP

COLORS = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2"]


def _svg(groups, names, w=640, h=300):
    pad = 40
    xmax = 168.0

    def x(t):  # log-ish scale so the first hours are readable
        import math
        return pad + (w - 2 * pad) * math.log1p(min(t, xmax)) / math.log1p(xmax)

    def y(s):
        return h - pad - (h - 2 * pad) * s

    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Survival curves">']
    for cp in CHECKPOINTS:
        parts.append(f'<line x1="{x(cp):.1f}" x2="{x(cp):.1f}" y1="{pad}" y2="{h-pad}" class="grid"/>'
                     f'<text x="{x(cp):.1f}" y="{h-pad+16}" text-anchor="middle">{cp}h</text>')
    for s in (0, .25, .5, .75, 1):
        parts.append(f'<line x1="{pad}" x2="{w-pad}" y1="{y(s):.1f}" y2="{y(s):.1f}" class="grid"/>'
                     f'<text x="{pad-6}" y="{y(s)+4:.1f}" text-anchor="end">{int(s*100)}%</text>')
    for i, name in enumerate(names):
        g = groups[name]
        pts, last = [(0.0, 1.0)], 1.0
        for t, s in g["curve"]:
            pts += [(t, last), (t, s)]
            last = s
        pts.append((xmax, last))
        d = " ".join(f"{x(t):.1f},{y(s):.1f}" for t, s in pts)
        parts.append(f'<polyline fill="none" stroke="{COLORS[i % len(COLORS)]}" stroke-width="2" points="{d}"/>')
    parts.append("</svg>")
    legend = "".join(f'<span><i style="background:{COLORS[i % len(COLORS)]}"></i>{html.escape(n)} '
                     f'(n={groups[n]["n"]})</span>' for i, n in enumerate(names))
    return "".join(parts) + f'<div class="legend">{legend}</div>'


NA = "\u2013"   # an empty cell: nothing observed at that age yet (never "100%" of nobody, never "Nonex")
LAUNCHPADS = "pump.fun, letsbonk and bags"
CREDIT = '<a href="https://www.coingecko.com/en/api/">Powered by CoinGecko API</a>'


def _cell(c, n_old=None):
    """One checkpoint of one group. 8.12. (HK-UZORAK): a dash until MIN_GROUP of the group's graduations are old enough
    to have reached that age (n_old, analyze.old_enough): km() carries the last value forward, so a group of 3-day-old
    tokens would otherwise print a "7 days" number. A missing count (a summary from before this) reads as "not yet",
    as on the page (ui/longtailpub._ripe)."""
    if not c["at_risk"] or n_old is None or n_old < MIN_GROUP:
        return f"<td>{NA}</td>"
    return f'<td>{c["survival"]*100:.0f}%<small> /{c["at_risk"]}</small></td>'


def render(summary):
    g = summary["groups"]
    main = ["all"] + sorted(k for k in g if k.startswith("top10 ") and k != "top10 unknown")
    rows = []
    for name, v in sorted(g.items(), key=lambda kv: (kv[0] != "all", kv[0])):
        old = v.get("old") or {}   # int keys in memory, string keys once the summary went through JSON
        cells = "".join(_cell(v["checkpoints"][cp], old.get(cp, old.get(str(cp)))) for cp in CHECKPOINTS)
        peak = NA if v["median_peak_x"] is None else f'{v["median_peak_x"]}x'
        share = NA if v["share_2x"] is None else f'{v["share_2x"]*100:.0f}%'
        death = NA if v["median_death_h"] is None else v["median_death_h"]
        rows.append(f'<tr><th>{html.escape(name)}</th><td>{v["n"]}</td>{cells}<td>{peak}</td>'
                    f'<td>{share}</td><td>{death}</td></tr>')
    recent = []
    for p in summary["pools"][:40]:
        status = "alive" if p["event"] is None else f'dead at {p["event"]:.0f}h'
        recent.append(f'<tr><td><a href="https://www.geckoterminal.com/solana/pools/{p["pool"]}">'
                      f'{html.escape(p["name"] or p["token"][:8])}</a></td>'
                      f'<td>{time.strftime("%d.%m %H:%M", time.gmtime(p["created_ts"]))}</td>'
                      f'<td>{status}</td><td>{p["peak_x"]}x</td><td>{p["top10"] if p["top10"] is not None else NA}</td></tr>')
    cps = "".join(f"<th>{cp}h</th>" for cp in CHECKPOINTS)
    rule = summary["rule"]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Graduation Survival</title>
<style>
:root{{--bg:#fff;--fg:#111;--mut:#666;--line:#e5e7eb}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0b0f14;--fg:#e5e7eb;--mut:#9ca3af;--line:#1f2937}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:0 auto;padding:16px}}
h1{{font-size:22px;margin:8px 0}} p{{color:var(--mut)}} svg{{width:100%;height:auto}}
svg text{{fill:var(--mut);font-size:11px}} .grid{{stroke:var(--line)}}
table{{border-collapse:collapse;width:100%;font-size:13px;margin:12px 0}} td,th{{padding:4px 6px;border-bottom:1px solid var(--line);text-align:right}}
th:first-child,td:first-child{{text-align:left}} small{{color:var(--mut)}} a{{color:inherit}}
.legend span{{margin-right:14px;font-size:12px}} .legend i{{display:inline-block;width:10px;height:10px;margin-right:4px}}
.wrap{{overflow-x:auto}}
</style></head><body>
<h1>What happens to {LAUNCHPADS} tokens after they graduate?</h1>
<p>{summary["n"]} graduations from {LAUNCHPADS} followed from their first CoinGecko listing. Dead = price at or below
{rule["dead_price"]*100:.0f}% of the graduation price, or under ${rule["dead_vol_usd"]:.0f} traded in 24 h after day one,
or pool gone. Kaplan-Meier survival; small number = pools still observed at that age. Updated
{time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}.</p>
{_svg(g, main) if summary["n"] else "<p>No graduation has a measured path yet.</p>"}
<div class="wrap"><table><tr><th>group</th><th>n</th>{cps}<th>median peak</th><th>reached 2x</th><th>median death (h)</th></tr>
{"".join(rows)}</table></div>
<h2>Newest graduations</h2>
<div class="wrap"><table><tr><th>pool</th><th>graduated (UTC)</th><th>status</th><th>peak</th><th>top10 %</th></tr>
{"".join(recent)}</table></div>
<p>Data: CoinGecko onchain API (pools, OHLCV, top holders). Onchain: Solana RPC (mint/freeze authority). Holder
shares from Solana RPC, or CoinGecko top holders when the RPC refuses. Measurement only, not financial advice.</p>
<p>{CREDIT}</p>
</body></html>"""


def write(summary, out_dir):
    import os
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "index.html"), "w") as f:
        f.write(render(summary))
    with open(os.path.join(out_dir, "survival.json"), "w") as f:
        json.dump(summary, f)
    return os.path.join(out_dir, "index.html")
