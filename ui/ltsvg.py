"""Inline SVG charts of the Graduation Survival pages (LT2, 9.12.2026).

Pure functions that return strings: no I/O, no database, no JavaScript, no chart library. The callers
(ui/longtailpub.py and, through longtailpub.figure, the Hackathon page) pass numbers and already translated texts.

Rules every chart here follows (the plan's chart rules):
- viewBox width 640, drawn at `width:100%;height:auto` by the page CSS; `role="img"`, a `<title>` and a `<desc>` with
  ids and `aria-labelledby` (added by figure_html, which also carries the table twin in a <details> box);
- one axis per chart; the grid uses the page's line colour, axis text the muted colour, values and labels the text
  colour: text is never drawn in a series colour;
- lines 2 px (non-scaling), markers r 4, bars at most 18 units with 2 px separators in the card colour and rx 2, a band
  as the series colour at fill-opacity .15, a reference line 1 px dotted in the muted colour;
- a `<title>` tooltip on every mark;
- colours only as CSS custom properties (`var(--lt-...)`, `var(--card)`, `var(--fg)`, `var(--mut)`, `var(--line)`),
  defined once in the page's CSS block; no colour literal in any SVG.

Text given to these functions is plain text and is escaped here. Elements with class `ph` are hidden on a phone
(the page CSS), where the SVG text is drawn larger; the table under each chart holds every number.
"""
import html
import math

W = 640                    # viewBox width of every chart
C1, C2, C3 = "var(--lt-c1)", "var(--lt-c2)", "var(--lt-c3)"
RUG, SLOW, ALIVE = "var(--lt-rug)", "var(--lt-slow)", "var(--lt-alive)"
O1, O2, O3 = "var(--lt-o1)", "var(--lt-o2)", "var(--lt-o3)"
MUT, FG, CARD, LINE = "var(--mut)", "var(--fg)", "var(--card)", "var(--line)"
HEAT = tuple(f"var(--lt-q{i})" for i in range(1, 8))   # the one-hue ramp of the heatmap, light to dark
BAR_H = 18                 # the thickness of a bar, horizontal or vertical


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def _n(v):
    return f"{v:.1f}"


def _tip(s):
    return f"<title>{esc(s)}</title>" if s else ""


def _svg(h, parts):
    return f'<svg class="lt2" viewBox="0 0 {W} {h}">{"".join(parts)}</svg>'


def log_x(t, x0, x1, xmax):
    """The stretched time axis (log1p): the first hours get room, the last weeks stay readable."""
    return x0 + (x1 - x0) * math.log1p(min(max(t, 0.0), xmax)) / math.log1p(xmax)


def step_points(pts, end=None):
    """The vertices of a step line through [(t, s)] (a survival curve holds its value until the next step); the line
    is cut at `end` when a point lies past it and carried to `end` at its last value when it stops earlier."""
    out, last = [], None
    for t, s in pts:
        if s is None:
            continue
        if end is not None and t > end:
            break
        if last is not None:
            out.append((t, last))
        out.append((t, s))
        last = s
    if out and end is not None and out[-1][0] < end:
        out.append((end, out[-1][1]))
    return out


def _split(verts, at):
    """(vertices up to `at`, vertices from `at`) of a polyline whose x never goes back; the cut point is in both."""
    if at is None:
        return verts, []
    a, b = [], []
    for i, (t, s) in enumerate(verts):
        if t <= at:
            a.append((t, s))
        else:
            if not b:
                if a and a[-1][0] < at:   # a horizontal run crosses the cut: cut it there
                    a.append((at, a[-1][1]))
                if a:
                    b.append(a[-1])
            b.append((t, s))
    return a, b


def line_chart(series, xticks, xmax, *, h=300, yfmt=None, dash_after=None, band=None, refs=(), risk=None, keys=(),
               left=66, right=16, top=14):
    """Survival-style lines on a log-stretched time axis, y from 0 to 1.

    series: [{"color", "pts": [(t, s)], "end": t or None, "marks": [(t, s, tip)], "step": True}]
    xticks: [(t, label, minor)] or [(t, label, minor, anchor)]: a minor tick's label is hidden on a phone; anchor
            ("start", "middle", "end") places the label and the count under it at the tick (default: middle, and
            end for the last tick), so close ticks at the end of a log axis do not run into each other
    dash_after: x from which every series line is dashed (the part counted differently)
    band: {"color", "pts": [(t, lo, hi)]}: a light area between lo and hi
    refs: [{"pts": [(t, s)], "tip", "step": bool, "marks": [(t, s, tip)]}]: thin dotted reference lines
    risk: (label, [(t, text)]): one row of counts under the axis (hidden on a phone)
    keys: [(color, kind, text)] drawn in the empty upper right corner (kind: "line", "dash", "dot"), hidden on a phone
    """
    yfmt = yfmt or (lambda v: f"{v * 100:.0f}%")
    bot = 62 if risk else 40
    x0, x1, y0, y1 = left, W - right, h - bot, top
    x = lambda t: log_x(t, x0, x1, xmax)  # noqa: E731
    y = lambda s: y0 + (y1 - y0) * min(max(s, 0.0), 1.0)  # noqa: E731
    p = []
    for s in (0, .25, .5, .75, 1):
        p.append(f'<line class="gl" x1="{x0}" x2="{x1}" y1="{_n(y(s))}" y2="{_n(y(s))}"/>'
                 f'<text x="{x0 - 8}" y="{_n(y(s) + 4)}" text-anchor="end">{esc(yfmt(s))}</text>')
    anchor = {}
    for tick in xticks:
        t, lab, minor = tick[:3]
        anchor[t] = tick[3] if len(tick) > 3 and tick[3] else ("end" if t >= xmax else "middle")
        cls = ' class="ph"' if minor else ""
        p.append(f'<line class="gl" x1="{_n(x(t))}" x2="{_n(x(t))}" y1="{y1}" y2="{y0}"/>'
                 f'<text{cls} x="{_n(x(t))}" y="{y0 + 22}" text-anchor="{anchor[t]}">{esc(lab)}</text>')
    if band and len(band.get("pts") or ()) >= 2:
        bp = band["pts"]
        d = " ".join(f"{_n(x(t))},{_n(y(hi))}" for t, _lo, hi in bp)
        d += " " + " ".join(f"{_n(x(t))},{_n(y(lo))}" for t, lo, _hi in reversed(bp))
        p.append(f'<polygon points="{d}" style="fill:{band["color"]};fill-opacity:.15;stroke:none"/>')
    for r in refs:
        verts = step_points(r["pts"]) if r.get("step", True) else [(t, s) for t, s in r["pts"] if s is not None]
        if len(verts) >= 2:
            d = " ".join(f"{_n(x(t))},{_n(y(s))}" for t, s in verts)
            p.append(f'<polyline class="rf" points="{d}" style="stroke:{MUT}">{_tip(r.get("tip"))}</polyline>')
        for t, s, tip in r.get("marks") or ():
            p.append(f'<circle cx="{_n(x(t))}" cy="{_n(y(s))}" r="3" style="fill:{CARD};stroke:{MUT}">{_tip(tip)}'
                     f'</circle>')
    for sr in series:
        verts = (step_points(sr["pts"], sr.get("end")) if sr.get("step", True)
                 else [(t, s) for t, s in sr["pts"] if s is not None])
        a, b = _split(verts, dash_after)
        for part, dash in ((a, ""), (b, ' stroke-dasharray="4 3"')):
            if len(part) >= 2:
                d = " ".join(f"{_n(x(t))},{_n(y(s))}" for t, s in part)
                p.append(f'<polyline class="ln" points="{d}"{dash} style="stroke:{sr["color"]}"/>')
        for t, s, tip in sr.get("marks") or ():
            p.append(f'<circle class="mk" cx="{_n(x(t))}" cy="{_n(y(s))}" r="4" style="fill:{sr["color"]};'
                     f'stroke:{CARD}">{_tip(tip)}</circle>')
    p.append(f'<line class="gl" x1="{x0}" x2="{x1}" y1="{y0}" y2="{y0}"/>')
    if risk:
        lab, cells = risk
        p.append(f'<text class="ph" x="{x0 - 8}" y="{y0 + 44}" text-anchor="end">{esc(lab)}</text>')
        for t, txt in cells:
            p.append(f'<text class="ph" x="{_n(x(t))}" y="{y0 + 44}" '
                     f'text-anchor="{anchor.get(t) or ("end" if t >= xmax else "middle")}">{esc(txt)}</text>')
    for i, (color, kind, txt) in enumerate(keys):
        yy = y1 + 14 + i * 18
        dash = {"dash": ' stroke-dasharray="4 3"', "dot": ' stroke-dasharray="1 3"'}.get(kind, "")
        p.append(f'<g class="ph"><line x1="{x1 - 22}" x2="{x1 - 2}" y1="{yy - 4}" y2="{yy - 4}"{dash} '
                 f'style="stroke:{color};stroke-width:{1 if kind == "dot" else 2}"/>'
                 f'<text class="lb" x="{x1 - 28}" y="{yy}" text-anchor="end">{esc(txt)}</text></g>')
    return _svg(h, p)


def hbars(rows, series, *, stacked=False, xmax=None, label_w=116, right=16, gap=16, pitch=BAR_H + 8):
    """Horizontal bars with the labels on the left: grouped (one bar per series under each other, the value at the
    bar's end) or stacked to 100 % (one bar per row, the share inside a segment of 8 % or more).

    rows: [{"label", "values": [v or None per series], "texts": [value label per series], "tips": [...],
            "note": text drawn instead of the bars, "head": a line of text above the row}]
    series: [{"color", "on": True when the text inside a stacked segment is light}]
    pitch: the distance between the bars of one group (room for the larger text of a phone next to each bar)
    """
    x0, x1 = label_w, W - right - (0 if stacked else 54)
    if xmax is None:
        xmax = 1.0 if stacked else (max([v for r in rows for v in (r.get("values") or ()) if v] or [1.0]))
    xmax = xmax or 1.0
    p, yy = [], 8
    n_s = len(series)
    for r in rows:
        if r.get("head"):
            p.append(f'<text class="lb hd" x="0" y="{yy + 16}">{esc(r["head"])}</text>')
            yy += 32
        vals = list(r.get("values") or ())
        if r.get("note") or not vals:
            p.append(f'<text class="lb" x="{x0 - 8}" y="{yy + 14}" text-anchor="end">{esc(r["label"])}</text>'
                     f'<text x="{x0}" y="{yy + 14}">{esc(r.get("note") or "")}</text>')
            yy += BAR_H + gap
            continue
        tips, texts = r.get("tips") or [None] * n_s, r.get("texts") or [None] * n_s
        if stacked:
            tot = sum(v or 0 for v in vals) or 1.0
            p.append(f'<text class="lb" x="{x0 - 8}" y="{yy + 14}" text-anchor="end">{esc(r["label"])}</text>')
            xx = x0
            for i, v in enumerate(vals):
                wd = (x1 - x0) * (v or 0) / tot
                if wd <= 0:
                    continue
                p.append(f'<rect x="{_n(xx)}" y="{yy}" width="{_n(wd)}" height="{BAR_H}" rx="2" '
                         f'style="fill:{series[i]["color"]};stroke:{CARD};stroke-width:2">{_tip(tips[i])}</rect>')
                if (v or 0) / tot >= 0.08 and texts[i]:
                    p.append(f'<text class="ph {"on" if series[i].get("on") else "lb"}" x="{_n(xx + wd / 2)}" '
                             f'y="{yy + 13}" text-anchor="middle">{esc(texts[i])}</text>')
                xx += wd
            yy += BAR_H + gap
        else:
            mid = yy + ((n_s - 1) * pitch + BAR_H) / 2
            p.append(f'<text class="lb" x="{x0 - 8}" y="{_n(mid + 4)}" text-anchor="end">{esc(r["label"])}</text>')
            for i, v in enumerate(vals):
                by = yy + i * pitch
                if v is None:
                    continue
                wd = max((x1 - x0) * v / xmax, 1.0)
                p.append(f'<rect x="{x0}" y="{by}" width="{_n(wd)}" height="{BAR_H}" rx="2" '
                         f'style="fill:{series[i]["color"]}">{_tip(tips[i])}</rect>')
                if texts[i]:
                    p.append(f'<text class="lb" x="{_n(x0 + wd + 6)}" y="{by + 13}">{esc(texts[i])}</text>')
            yy += (n_s - 1) * pitch + BAR_H + gap
    return _svg(yy, p)


def nice(mx):
    """An axis maximum at or above `mx` whose four quarter steps are round numbers (0.42 -> 0.6, 230 -> 240)."""
    if mx <= 0:
        return 1.0
    step = 10 ** math.floor(math.log10(mx))
    return next(m * step for m in (1.2, 1.6, 2, 2.4, 3.2, 4, 6, 8, 10, 12) if m * step >= mx * 0.999)


def vbars(bins, color, *, h=240, ymax=None, yfmt=None, sub_label=None, left=66, right=16, top=24, stagger=False):
    """Vertical bars, one series, one hue: the value above each bar, an optional second line under each label.

    bins: [{"label", "value": v or None (None = an empty slot, drawn as a dashed outline), "text", "tip", "sub"}]
    stagger: every second label carries class "s2"; the phone rule of the page moves those one line down (into the
    row of the second line, which a phone does not show), so two labels next to each other never touch there.
    """
    yfmt = yfmt or (lambda v: f"{v * 100:.0f}%")
    bot = 62 if sub_label is not None or stagger else 36
    x0, x1, y0, y1 = left, W - right, h - bot, top
    vals = [b["value"] for b in bins if b.get("value") is not None]
    ymax = ymax or nice(max(vals or [1.0]))
    y = lambda v: y0 + (y1 - y0) * min(max(v / ymax, 0.0), 1.0)  # noqa: E731
    p = []
    for k in range(5):
        v = ymax * k / 4
        p.append(f'<line class="gl" x1="{x0}" x2="{x1}" y1="{_n(y(v))}" y2="{_n(y(v))}"/>'
                 f'<text x="{x0 - 8}" y="{_n(y(v) + 4)}" text-anchor="end">{esc(yfmt(v))}</text>')
    slot = (x1 - x0) / max(1, len(bins))
    bw = min(slot * 0.62, BAR_H)
    for i, b in enumerate(bins):
        cx = x0 + slot * (i + 0.5)
        v = b.get("value")
        if v is None:
            p.append(f'<rect class="em" x="{_n(cx - bw / 2)}" y="{_n(y(ymax * 0.25))}" width="{_n(bw)}" '
                     f'height="{_n(y0 - y(ymax * 0.25))}" rx="2" style="stroke:{MUT}">{_tip(b.get("tip"))}</rect>')
        else:
            top_y = min(y(v), y0 - 1)
            p.append(f'<rect x="{_n(cx - bw / 2)}" y="{_n(top_y)}" width="{_n(bw)}" height="{_n(y0 - top_y)}" rx="2" '
                     f'style="fill:{color}">{_tip(b.get("tip"))}</rect>')
        if b.get("text"):
            ty = (y(ymax * 0.25) if v is None else min(y(v), y0 - 1)) - 6
            p.append(f'<text class="lb" x="{_n(cx)}" y="{_n(ty)}" text-anchor="middle">{esc(b["text"])}</text>')
        s2 = ' class="s2"' if stagger and i % 2 else ""
        p.append(f'<text{s2} x="{_n(cx)}" y="{y0 + 22}" text-anchor="middle">{esc(b["label"])}</text>')
        if sub_label is not None and b.get("sub"):
            p.append(f'<text class="ph" x="{_n(cx)}" y="{y0 + 44}" text-anchor="middle">{esc(b["sub"])}</text>')
    if sub_label:
        p.append(f'<text class="ph" x="{x0 - 8}" y="{y0 + 44}" text-anchor="end">{esc(sub_label)}</text>')
    p.append(f'<line class="gl" x1="{x0}" x2="{x1}" y1="{y0}" y2="{y0}"/>')
    return _svg(h, p)


def heat_class(v):
    """0..6: the step of the heatmap ramp for a share between 0 and 1."""
    return min(6, max(0, int(v * 7)))


def heatmap(cols, rows, *, extra=(), label_w=70, cell_w=50, row_h=28):
    """Rows x columns of shares (0..1) as one-hue cells with the value as text; a cell without a value shows a
    middle dot with its tooltip. `extra` are plain text columns on the right (hidden on a phone).

    cols: [label]; rows: [{"label", "cells": [(v or None, text, tip)], "extra": [(text, tip)]}]; extra: [label]
    """
    x0, top = label_w, 26
    p = []
    for j, c in enumerate(cols):
        p.append(f'<text x="{_n(x0 + cell_w * (j + 0.5))}" y="16" text-anchor="middle">{esc(c)}</text>')
    ex0 = x0 + cell_w * len(cols) + 8
    ex_w = (W - ex0) / max(1, len(extra)) if extra else 0
    for k, c in enumerate(extra):
        p.append(f'<text class="ph" x="{_n(ex0 + ex_w * (k + 1) - 4)}" y="16" text-anchor="end">{esc(c)}</text>')
    for i, r in enumerate(rows):
        yy = top + i * row_h
        p.append(f'<text class="lb" x="{x0 - 8}" y="{yy + row_h / 2 + 4:.1f}" text-anchor="end">{esc(r["label"])}</text>')
        for j, (v, txt, tip) in enumerate(r["cells"]):
            cx = x0 + cell_w * j
            if v is None:
                p.append(f'<g>{_tip(tip)}<rect x="{cx + 1}" y="{yy + 1}" width="{cell_w - 2}" height="{row_h - 2}" '
                         f'rx="2" style="fill:{CARD};stroke:{LINE}"/><text x="{cx + cell_w / 2:.1f}" '
                         f'y="{yy + row_h / 2 + 4:.1f}" text-anchor="middle">·</text></g>')
                continue
            q = heat_class(v)
            p.append(f'<g>{_tip(tip)}<rect x="{cx + 1}" y="{yy + 1}" width="{cell_w - 2}" height="{row_h - 2}" rx="2" '
                     f'style="fill:{HEAT[q]}"/><text class="{"lb" if q < 3 else "on"}" x="{cx + cell_w / 2:.1f}" '
                     f'y="{yy + row_h / 2 + 4:.1f}" text-anchor="middle">{esc(txt)}</text></g>')
        for k, (txt, tip) in enumerate(r.get("extra") or ()):
            p.append(f'<text class="ph lb" x="{_n(ex0 + ex_w * (k + 1) - 4)}" y="{yy + row_h / 2 + 4:.1f}" '
                     f'text-anchor="end">{esc(txt)}{_tip(tip)}</text>')
    return _svg(top + len(rows) * row_h + 4, p)


def legend(items):
    """HTML swatches: [(color, kind, text)], kind "box", "band" (the light range area), "line", "dash", "dot" or
    "empty"."""
    out = []
    for color, kind, txt in items:
        if kind == "box":
            sw = f'<i style="background:{color}"></i>'
        elif kind == "empty":
            sw = f'<i class="em" style="border-color:{color}"></i>'
        elif kind == "band":
            sw = f'<i class="bd" style="background:{color}"></i>'
        else:
            style = {"line": "solid", "dash": "dashed", "dot": "dotted"}[kind]
            sw = f'<i class="ln" style="border-top-style:{style};border-top-color:{color}"></i>'
        out.append(f"<span>{sw}{esc(txt)}</span>")
    return f'<div class="lt-leg">{"".join(out)}</div>' if out else ""


def ramp_legend(lo, hi):
    """The heatmap's ramp, light to dark, with its two end labels."""
    cells = "".join(f'<i style="background:{c}"></i>' for c in HEAT)
    return f'<div class="lt-leg lt-ramp"><span>{esc(lo)}</span><span class="rp">{cells}</span><span>{esc(hi)}</span></div>'


def table_html(head, rows, num=()):
    """A plain table. head: [text]; rows: [[cell html]] (cells are HTML made by the caller, already escaped);
    num: the indexes of right-aligned number columns."""
    cls = lambda i: ' class="n"' if i in num else ""  # noqa: E731
    th = "".join(f"<th{cls(i)}>{esc(x)}</th>" for i, x in enumerate(head))
    trs = "".join("<tr>" + "".join(f"<td{cls(i)}>{c}</td>" for i, c in enumerate(r)) + "</tr>" for r in rows)
    return f'<table class="lt"><tr>{th}</tr>{trs}</table>'


def figure_html(fig_id, title, desc, svg, reading="", table="", legend_html="", note="", summary="Show table"):
    """The <figure>: the chart with its <title> and <desc> (ids + aria-labelledby), the legend, the reading (plain
    text, escaped here), an optional note (HTML) and the table twin in a closed <details> box that scrolls sideways on
    a phone. `svg` may be several charts in a row (each gets its own ids) or "" for a figure of words only."""
    out, k = [], 0
    for chunk in svg.split("<svg ") if svg else []:
        if not chunk:
            continue
        k += 1
        sid = f"{fig_id}-{k}"
        tag, rest = chunk.split(">", 1)
        out.append(f'<svg role="img" aria-labelledby="{sid}-t {sid}-d" {tag}><title id="{sid}-t">{esc(title)}</title>'
                   f'<desc id="{sid}-d">{esc(desc)}</desc>{rest}')
    body = "".join(out) + (legend_html or "")
    if reading:
        body += f'<figcaption class="lt-read">{esc(reading)}</figcaption>'
    if note:
        body += f'<div class="lt-note">{note}</div>'
    if table:
        body += (f'<details class="lt-det"><summary>{esc(summary)}</summary><div class="lt-scroll">{table}</div>'
                 f'</details>')
    return f'<figure class="lt-fig" id="fig-{esc(fig_id)}">{body}</figure>'
