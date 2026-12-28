"""One shared chart for the token pages and the market page (audit of 7 Dec 2026, proposals 6 and 11).

It replaces the static charts without axes: price and date axes, tabs, a tooltip on tap and hover, candles from the
candles we already store (a line when only closes exist), volume bars, range band(s), and markers for first influencer
calls and for the NUMBER of tracked wallets that bought in a candle. Never a wallet address.

    from ui import graf
    page = graf.html("wif", series, {"title": "WIF", "ranges": (1, 7, 30, 90)}, "en") + graf.assets()

    html(cid, series, opts=None, lang="en") -> str     the chart (a <figure>), or "" when there is nothing to draw
    assets() -> str                                     the one <style> + <script>; append it once per page
    demo(lang="en", dark=False) -> str                  a whole page with every series kind (python3 -m ui.graf [hr] [dark])

Nothing here reads a database or the network: the caller passes what it already loaded. Timestamps are unix seconds,
the labels are UTC. No external script and no library.

SERIES: a list of dicts, drawn in the order given. Common keys: "kind" (required), "name" (legend and table header;
each kind has a default), "fmt" (how its numbers are written: "price" $0.01234, "cijena" the same with the sign behind
the number in Croatian, "usd" $1.2M, "pct" 21% from 0.21, "spct" +21%, "int" 1,234, "num" plain), "panel" ("main", or
"sub" = the small panel under the main one).

    {"kind": "candles", "data": [(ts, o, h, l, c)]}        also (ts, o, h, l, c, v), (ts, c), or dicts with those keys.
                                                           Rows without o/h/l are closes: when no row has them the
                                                           series is drawn as a LINE, with a wash down to the axis
                                                           unless "area" is False. A 6th value v becomes volume
                                                           bars in the sub panel unless a "bars" series is given.
    {"kind": "line", "data": [(ts, v)]}                    optional "step": True (stairs), "area": True, "dash": True
    {"kind": "bars", "data": [(ts, v)]}                    volume and the like; "panel" defaults to "sub" next to
                                                           candles or lines and to "main" when alone; negative values
                                                           hang under the zero line; "agg": "sum" | "mean" | "last"
    {"kind": "band", "data": (low, high)}                  a constant band over the whole view, OR
    {"kind": "band", "data": [(ts, low, high)]}            a band that holds from ts until the next row; a row with
                                                           low/high None ends it; an optional 4th value is its end ts.
                                                           A band without height, or a price band at or under zero
                                                           (a caller's "not known yet"), is no band: it is left out
    {"kind": "markers", "data": [(ts, kind, count, label)]}  kind is one of MARK_KINDS: "call" (first influencer
                                                           call), "buy" / "sell" (tracked wallets). COUNTS ONLY: the
                                                           label is kept for "call" (a public handle) and ignored for
                                                           "buy" and "sell"; any address-like text is removed from
                                                           every label and name. Markers in one candle are added up.
    {"kind": "events", "data": [(ts, number, label)]}      28.12.: numbered events of a line. The number stands above the
                                                           plot, a hairline leads to a dot on the line; what happened
                                                           is the caller's list under the same numbers. The label is in
                                                           the table and the tooltip. Needs assets(events=True).

All series of one panel share ONE axis (never two scales on one plot), so put only the same unit in one panel.
A series with more than MAX_SLOTS points is merged into wider candles / bars / points (o first, h max, l min, c last,
volume summed), so one list of fine candles serves every range tab.

OPTS (all optional):
    "title", "note"        heading and one plain sentence under it
    "ranges": (1, 7, 30, 90)    range tabs: each shows the last N days of `series`, counted back from the newest point
                           (or from "now"). A range with too few points, or with nothing a shorter one lacks, is left out.
    "tabs": [{"key", "label", "series", "note", "days", "ymin", "ymax"}]    named tabs (the market page): each tab has
                           its own series; a tab without "series" shows `series` (windowed by its "days").
    "default": key         the tab shown first (ranges have the keys "1d", "7d" ...); otherwise the first one
    "ymin", "ymax"         fix an end of the main axis (an index that lives on 0..100)
    "from_close": True     for daily closes: a range tab starts at the close N days before (not at the first one after
                           it), so the change in its caption is over N days, the same as in the text beside the chart
    "now": ts              the moment the range windows are counted back from (default, and at least: the newest
                           point). Pass the real time and a token whose candles stopped loses its "1D" tab.
    "empty": text          shown in the frame when there is no data; without it html() returns ""
    "frame": False         no border and padding (the page puts the chart in its own card)
    "tabs_label": text     accessible name of the tab group
    "points": n            points a view may have before they are merged (instead of MAX_SLOTS)
    "caption": False       without the sentence of dates and prices over the plot (the page says it itself)
    "under": HTML          of the caller, between the plot and its closed table
    "table": (text, HTML)  the words that open the table, and HTML of the caller above its rows; with a third value False the rows are kept for the tooltip
                           only and the caller's HTML is all a reader sees

HOW IT IS BUILT. Every tab is drawn on the server as a complete static picture (stretched SVG for the marks, plain HTML
text for axis labels and markers, so text keeps its size at 360 px and at 1280 px). The tabs are radio buttons switched
by CSS, so they work with the keyboard and without JavaScript. Each view carries its numbers once, as a table inside
<details> (the text fallback for screen readers and for no JavaScript). The script only adds the crosshair, the tooltip
(read from that table) and arrow keys; it draws nothing. The table opts out of the pages' own table scripts (classes
nocols and nomob): it stays a table on a phone, scrolls inside its box, and its first column stays in view.

Colours come from the page's CSS variables (--fg, --mut, --line, --card, --acc, --good) with safe defaults. On a dark
page give an ancestor data-theme=dark (the page keeps its own variables, only the data colours change) or the class
gf-dark (a complete dark set). Up and down candles differ by fill (hollow / solid), not only by green and red; the
line colours were checked with the palette validator for colour-blind separation in both themes, and are assigned by
the position of a series in the list, so a series keeps its colour in every tab.

TO ADD A KIND: subclass _Kind (load / extent / svg / columns / legend) and register it in KINDS. Nothing else changes.
"""
import bisect
import calendar
import math
import re
import statistics
import time
import zlib

DAY = 86400
MAX_SLOTS = 96           # points per view: 96 candles are still candles on a 360 px phone (1 day of 15-minute candles)
MIN_POINTS = 2           # a view needs this many points of its first point series
MIN_RANGE_POINTS = 4     # a range tab ("7D") needs this many points inside its window
MAX_TABS = 8
MARK_KINDS = ("call", "buy", "sell")
SLOTS = 5                # validated line colours; a further series is drawn in the muted ink
CALL_GUIDES = 12         # a thin guide line under a call marker, while they are this few
BAND_ROOM = 0.6          # a band may add this share of the price span above and below it; the rest is cut off
DOTS_UP_TO = 24          # a line with this few points also gets a dot on every point
PHONE_PLOT = 220         # px: the plot on a 360 px phone; what is printed beside a marker must fit at this width
LABEL_MAX = 40
EVENT_LABEL = 80         # characters of what happened, in the table and the tooltip
EVENT_GAP = 8.0          # percent of the width between two numbers of one row: 21 px on the plot of a 360 px phone

# bucket widths the merge may use (so merged candles are 2-hour, 8-hour, daily ... never 22.5-hour)
_NICE = (60, 300, 900, 1800, 3600, 2 * 3600, 4 * 3600, 6 * 3600, 8 * 3600, 12 * 3600, DAY, 2 * DAY, 3 * DAY, 7 * DAY,
         14 * DAY, 30 * DAY, 90 * DAY, 365 * DAY)
_T_STEPS = (900, 1800, 3600, 2 * 3600, 3 * 3600, 6 * 3600, 12 * 3600, DAY, 2 * DAY, 3 * DAY, 5 * DAY, 7 * DAY, 10 * DAY,
            14 * DAY)
_MON = {"en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
        "hr": ("sij", "velj", "ožu", "tra", "svi", "lip", "srp", "kol", "ruj", "lis", "stu", "pro")}

T = {
    "en": dict(
        rng="{n}D", rng1="last day", rngn="last {n} days", period="Period", view="View",
        table="Show the numbers as a table", time="Time (UTC)", date="Date", month="Month",
        o="Open", h="High", l="Low", c="Close", price="Price", volume="Volume", band="Range", value="Value", event="Event",
        up="closed higher", dn="closed lower", cap="{d0} → {d1}{utc} · {v0} → {v1}",
        call="First influencer calls", buy="Tracked wallet buys", sell="Tracked wallet sells",
        kb="Chart. The left and right arrow keys read it point by point.", more="+{n}",
    ),
    "hr": dict(
        rng="{n} d", rng1="zadnji dan", rngn="zadnjih {n} dana", period="Razdoblje", view="Prikaz",
        table="Prikaži brojke kao tablicu", time="Vrijeme (UTC)", date="Datum", month="Mjesec",
        o="Otvaranje", h="Vrh", l="Dno", c="Zatvaranje", price="Cijena", volume="Promet", band="Raspon",
        value="Vrijednost", event="Događaj", up="zatvorila više", dn="zatvorila niže", cap="{d0} → {d1}{utc} · {v0} → {v1}",
        call="Prvi pozivi influencera", buy="Kupnje praćenih novčanika", sell="Prodaje praćenih novčanika",
        kb="Graf. Strelicama lijevo i desno čitaš točku po točku.", more="+{n}",
    ),
}


# ---------- text and numbers ------------------------------------------------------------------------------------------

def _e(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
            .replace("'", "&#39;"))


# a Solana address is 32-44 base58 characters, an EVM one 0x + 40 hex: neither may reach a page through a label
_ADDR = re.compile(r"0x[0-9a-fA-F]{40,}|[1-9A-HJ-NP-Za-km-z]{32,}")


def clean(text, limit=160):
    """Caller text for the page: one line, nothing that looks like an address, capped."""
    s = _ADDR.sub("", " ".join(str(text or "").split()))
    return " ".join(s.split())[:limit]


def _cid(cid):
    """An id that is safe in HTML and can never be an address (a page may pass a mint as the chart id)."""
    raw = str(cid or "")
    s = re.sub(r"[^A-Za-z0-9_-]", "", raw)
    if not s or s != raw or len(s) > 24:
        return "g%08x" % (zlib.crc32(raw.encode("utf-8")) & 0xffffffff)
    return s


def _f(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _t(x):
    """A timestamp in unix seconds (milliseconds are recognised and divided)."""
    v = _f(x)
    if v is None or v <= 0:
        return None
    return int(v / 1000 if v > 1e11 else v)


def _loc(s, lang):
    """Croatian pages: decimal comma, thousands point and a true minus (as ui/public and ui/apchart write them)."""
    if lang != "hr":
        return s
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".").replace("-", "−")


def _dec(step):
    """Decimals an axis needs so that neighbouring ticks of this step read differently."""
    if not step or step <= 0:
        return 0
    e = math.floor(math.log10(step) + 1e-9)
    d = max(0, -e)
    if abs(step / 10 ** e - 2.5) < 1e-6:
        d += 1
    return min(d, 12)


def fmt(v, kind="num", lang="en", step=None):
    """One number as text. step: the tick step of an axis (its labels then share the decimals the step needs)."""
    v = _f(v)
    if v is None:
        return ""
    if kind == "cijena":
        s = fmt(v, "price", lang, step)
        return s.replace("$", "") + "\u00a0$" if lang == "hr" else s
    a, g = abs(v), "-" if v < 0 else ""
    if kind == "price":
        if step:
            s = "$" + format(a, ",.%df" % (_dec(step) if a < 1000 or step < 1 else 0))
        elif a == 0:
            s = "$0"
        elif a >= 1:
            s = "$" + format(a, ",.2f")
        else:
            a = float("%.4g" % a)                                # 4 significant digits; 0.99999 is $1.00
            s = "$" + (format(a, ",.2f") if a >= 1 else format(a, ".%df" % min(14, 3 - math.floor(math.log10(a)))))
    elif kind in ("usd", "num") and a >= 1000:
        div, suf = next(((d, x) for d, x in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "k")) if a >= d))
        d = min(2, _dec(step / div)) if step else 1
        s = ("$" if kind == "usd" else "") + format(a / div, ".%df" % d) + suf
    elif kind == "usd":
        s = "$" + (format(a, ".%df" % _dec(step)) if step else format(a, ".0f") if a >= 10 or a == 0 else format(a, ".2f"))
    elif kind in ("pct", "spct"):
        p = a * 100
        d = _dec(step * 100) if step else 0 if p >= 10 or p == 0 else 1 if p >= 1 else 2 if p >= 0.1 else 3
        s = format(p, ".%df" % d) + "%"
        if kind == "spct" and v > 0:
            g = "+"
    elif kind == "int":
        s = format(a, ",.0f")
    elif step:
        s = format(a, ",.%df" % _dec(step))
    elif a == int(a):
        s = format(a, ",.0f")
    elif a >= 1:
        s = format(a, ",.2f")
    else:
        s = format(a, ".%df" % min(10, 2 - math.floor(math.log10(a))))
    return _loc(g + s, lang)


def _when(ts, gran, lang):
    """A point's time in the tooltip, the table and the caption. gran: "min", "day" or "month"."""
    g = time.gmtime(ts)
    mon = _MON[lang][g.tm_mon - 1]
    if gran == "month":
        return "%s %d." % (mon, g.tm_year) if lang == "hr" else "%s %d" % (mon, g.tm_year)
    if gran == "day":
        return "%d. %d. %d." % (g.tm_mday, g.tm_mon, g.tm_year) if lang == "hr" else "%d %s %d" % (g.tm_mday, mon, g.tm_year)
    d = "%d. %d." % (g.tm_mday, g.tm_mon) if lang == "hr" else "%d %s" % (g.tm_mday, mon)
    return "%s %02d:%02d" % (d, g.tm_hour, g.tm_min)


def _tick_text(ts, step, lang, year=False):
    """An axis label: the hour inside a day, the day inside a month, the month (with its year where it changes)."""
    g = time.gmtime(ts)
    if step >= 28 * DAY:
        mon = _MON[lang][g.tm_mon - 1]
        if not (year or g.tm_mon == 1):
            return mon
        return "%s %d." % (mon, g.tm_year) if lang == "hr" else "%s %d" % (mon, g.tm_year)
    if step >= DAY or (g.tm_hour == 0 and g.tm_min == 0):
        return "%d. %d." % (g.tm_mday, g.tm_mon) if lang == "hr" else "%d %s" % (g.tm_mday, _MON[lang][g.tm_mon - 1])
    return "%02d:%02d" % (g.tm_hour, g.tm_min)


def time_ticks(t0, t1, most=8):
    """(step, [ts]): round UTC times inside (t0, t1), at most `most` of them; whole months on a long span."""
    span = max(1, t1 - t0)
    step = next((s for s in _T_STEPS if span / s <= most), None)
    if step:
        t = (int(t0) // step + 1) * step
        out = []
        while t < t1:
            out.append(t)
            t += step
        return step, out
    g0 = time.gmtime(t0)
    months = []
    y, m = g0.tm_year, g0.tm_mon
    while True:
        m += 1
        if m > 12:
            y, m = y + 1, 1
        ts = calendar.timegm((y, m, 1, 0, 0, 0))
        if ts >= t1 or len(months) > 2000:
            break
        months.append((m, ts))
    every = next((k for k in (1, 2, 3, 6, 12, 24, 60, 120) if len(months) / k <= most), 120)
    return 30 * DAY * every, [ts for mm, ts in months if (mm - 1) % min(every, 12) == 0][::max(1, every // 12)]


def ticks(lo, hi, n=4):
    """(step, [values]): about n round values inside [lo, hi] (steps of 1, 2, 2.5, 5 x 10^k)."""
    if not hi > lo:
        return 0, []
    raw = (hi - lo) / (n + 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw * 0.999)
    v = math.ceil(lo / step - 1e-9) * step
    out = []
    while v <= hi + step * 1e-9 and len(out) < 12:
        out.append(0.0 if abs(v) < step * 1e-9 else v)
        v += step
    return step, out


def _x(v):
    return format(v, ".2f")


def _y(v):
    return format(v, ".1f")


def _path(pts, step=False):
    """SVG path through [(x, y)] in view units; step=True draws stairs (the value holds until the next point)."""
    out = []
    for i, (x, y) in enumerate(pts):
        if not i:
            out.append("M%s %s" % (_x(x), _y(y)))
        elif step:
            out.append("H%sV%s" % (_x(x), _y(y)))
        else:
            out.append("L%s %s" % (_x(x), _y(y)))
    return "".join(out)


def _dots(pts):
    return "".join("M%s %sh.01" % (_x(x), _y(y)) for x, y in pts)


def _bucket(rows, width, merge):
    """Rows [[ts, ...]] sorted by ts, merged into buckets `width` seconds wide that start on round UTC times."""
    out, cur, key = [], [], None
    for r in rows:
        k = r[0] // width
        if k != key and cur:
            out.append(merge(key * width, cur))
            cur = []
        key = k
        cur.append(r)
    if cur:
        out.append(merge(key * width, cur))
    return out


# ---------- series kinds ----------------------------------------------------------------------------------------------

class _Kind:
    """One series of one view. A kind that has its own points (point = True) gives the view its table rows and the
    stops of the crosshair; the others (band, markers) are laid over those rows."""
    point = True
    default_fmt = "num"
    default_name = "value"
    takes_slot = True
    vi = 1                # index of the value in a row
    soft = False          # True: its extent may widen the axis only a little (a band far from the price)

    def __init__(self, s, lang, slot, cache=None):
        self.s, self.lang, self.t = s, lang, T[lang]
        self.name = clean(s.get("name"), LABEL_MAX) or self.t[self.default_name]
        self.fmt = s.get("fmt") if s.get("fmt") in ("price", "cijena", "usd", "pct", "spct", "int", "num") else self.default_fmt
        self.panel = "sub" if s.get("panel") == "sub" else "main"
        self.cls = "gf-c%d" % (slot if 0 < slot <= SLOTS else 0)
        self.rows = []
        hit = None if cache is None else cache.get(id(s))
        if hit is None:
            self.load(s.get("data"))
            if cache is not None:        # a series is read once per chart, however many tabs show it
                cache[id(s)] = {k: v for k, v in self.__dict__.items() if k not in ("panel", "cls")}
        else:
            self.__dict__.update(hit)
            self.rows = list(hit["rows"])

    def load(self, data):
        raise NotImplementedError

    def window(self, t_from):
        self.rows, self._by = [r for r in self.rows if r[0] > t_from], None

    def bucket(self, width):
        pass

    def times(self):
        return [r[0] for r in self.rows] if self.point else []

    def extent(self, G):
        return None

    def value(self, ts):
        """The number the crosshair dot sits on at ts (None: no dot)."""
        if self.point and getattr(self, "_by", None) is None:
            self._by = {r[0]: r[self.vi] for r in self.rows}
        return self._by.get(ts) if self.point else None

    def svg(self, G, Y):
        return ""

    def lanes(self, G):
        """HTML rows above the plot."""
        return []

    def columns(self, G):
        """[(header text, key html, {ts: cell text})], optionally a 4th value: "h" = half a tooltip row,
        "t" = in the table only (not in the tooltip)."""
        return []

    def legend(self, G):
        """[(key html, text)]"""
        return []

    def v(self, x):
        return fmt(x, self.fmt, self.lang)

    def _pairs(self, data):
        rows = {}
        for r in data or ():
            if isinstance(r, dict):
                r = (r.get("ts"), r.get("v"))
            try:
                ts, val = _t(r[0]), _f(r[1])
            except (TypeError, IndexError, KeyError):
                continue
            if ts is not None and val is not None:
                rows[ts] = [ts, val]
        return [rows[k] for k in sorted(rows)]


def _line_svg(pts, cls, step=False, area_to=None, dash=False, dots=False):
    if not pts:
        return ""
    d = _path(pts, step)
    out = []
    if area_to is not None and len(pts) > 1:
        out.append('<path class="gf-a %s" d="%sV%sH%sZ"/>' % (cls, d, _y(area_to), _x(pts[0][0])))
    out.append('<path class="gf-l %s%s" d="%s"/>' % (cls, " gf-da" if dash else "", d))
    if dots and len(pts) <= DOTS_UP_TO:
        out.append('<path class="gf-pr" d="%s"/><path class="gf-p %s" d="%s"/>' % (_dots(pts), cls, _dots(pts)))
    out.append('<path class="gf-er" d="%s"/><path class="gf-e %s" d="%s"/>' % (_dots(pts[-1:]), cls, _dots(pts[-1:])))
    return "".join(out)


class Candles(_Kind):
    default_fmt = "price"
    default_name = "price"
    vi = 4
    plain = False        # set by the view when a band is drawn: no wash under the closes line

    def load(self, data):
        rows = {}
        for r in data or ():
            if isinstance(r, dict):
                r = (r.get("ts"), r.get("o"), r.get("h"), r.get("l"), r.get("c"), r.get("v"))
            try:
                r = tuple(r)
            except TypeError:
                continue
            ts = _t(r[0]) if r else None
            if ts is None or len(r) < 2:
                continue
            if len(r) < 5:
                o = h = lo = None
                c, v = _f(r[1]), None
            else:
                o, h, lo, c = (_f(x) for x in r[1:5])
                v = _f(r[5]) if len(r) > 5 else None
            if c is None or c <= 0:
                continue
            if all(x is not None and x > 0 for x in (o, h, lo)):
                h, lo = max(h, o, c), min(lo, o, c)     # a stored row with its high under its close is still a candle
            else:
                o = h = lo = None
            rows[ts] = [ts, o, h, lo, c, v if v is not None and v >= 0 else None]
        self.rows = [rows[k] for k in sorted(rows)]

    @property
    def ohlc(self):
        return any(r[1] is not None for r in self.rows)

    def bucket(self, width):
        def merge(ts, rs):
            full = [r for r in rs if r[1] is not None]
            vs = [r[5] for r in rs if r[5] is not None]
            if not full:
                return [ts, None, None, None, rs[-1][4], sum(vs) if vs else None]
            first = rs[0][1] if rs[0][1] is not None else rs[0][4]
            return [ts, first, max(r[2] if r[2] is not None else r[4] for r in rs),
                    min(r[3] if r[3] is not None else r[4] for r in rs), rs[-1][4], sum(vs) if vs else None]
        self.rows, self._by = _bucket(self.rows, width, merge), None

    def volume(self):
        return [(r[0], r[5]) for r in self.rows if r[5] is not None]

    def extent(self, G):
        lo = min(r[3] if r[3] is not None else r[4] for r in self.rows)
        hi = max(r[2] if r[2] is not None else r[4] for r in self.rows)
        return lo, hi

    def svg(self, G, Y):
        if not self.ohlc:
            return _line_svg([(G.X(r[0]), Y(r[4])) for r in self.rows], self.cls, area_to=None if self.plain else 100.0)
        w = max(0.1, min(G.sx * 0.62, 5.0)) / 2
        marks = {"u": ([], []), "d": ([], [])}
        for ts, o, h, lo, c, _v in self.rows:
            if o is None:
                o = h = lo = c
            x = G.X(ts)
            wick, body = marks["u" if c >= o else "d"]
            wick.append("M%s %sV%s" % (_x(x), _y(Y(h)), _y(Y(lo))))
            body.append("M%s %sH%sV%sH%sZ" % (_x(x - w), _y(Y(max(o, c))), _x(x + w), _y(Y(min(o, c))), _x(x - w)))
        return "".join('<path class="gf-w gf-%s" d="%s"/><path class="gf-cb gf-%s" d="%s"/>'
                       % (n, "".join(marks[k][0]), n, "".join(marks[k][1]))
                       for k, n in (("u", "up"), ("d", "dn")) if marks[k][0])

    def columns(self, G):
        if not self.ohlc:
            return [(self.name, '<i class="gf-k gf-kl %s"></i>' % self.cls, {r[0]: self.v(r[4]) for r in self.rows})]
        return [(self.t[k], "", {r[0]: self.v(r[i] if r[i] is not None else r[4]) for r in self.rows}, "h")
                for i, k in ((1, "o"), (2, "h"), (3, "l"), (4, "c"))]

    def legend(self, G):
        if not self.ohlc:
            return [('<i class="gf-k gf-kl %s"></i>' % self.cls, self.name)]
        return [('<i class="gf-k gf-ku"></i>', "%s: %s" % (self.name, self.t["up"])),
                ('<i class="gf-k gf-kd"></i>', self.t["dn"])]


class Line(_Kind):
    def load(self, data):
        self.rows = self._pairs(data)
        self.step, self.area, self.dash = (bool(self.s.get(k)) for k in ("step", "area", "dash"))
        self.agg = self.s.get("agg") if self.s.get("agg") in ("sum", "mean", "last") else "last"

    def bucket(self, width):
        f = {"sum": sum, "mean": statistics.fmean, "last": lambda xs: xs[-1]}[self.agg]
        self.rows, self._by = _bucket(self.rows, width, lambda ts, rs: [ts, f([r[1] for r in rs])]), None

    def extent(self, G):
        return min(r[1] for r in self.rows), max(r[1] for r in self.rows)

    def svg(self, G, Y):
        return _line_svg([(G.X(r[0]), Y(r[1])) for r in self.rows], self.cls, step=self.step,
                         area_to=max(0.0, min(100.0, Y(0))) if self.area else None, dash=self.dash, dots=True)

    def columns(self, G):
        return [(self.name, '<i class="gf-k gf-kl %s%s"></i>' % (self.cls, " gf-da" if self.dash else ""),
                 {r[0]: self.v(r[1]) for r in self.rows})]

    def legend(self, G):
        return [(self.columns(G)[0][1], self.name)]


class Bars(Line):
    default_fmt = "usd"
    default_name = "volume"

    def load(self, data):
        Line.load(self, data)
        self.agg = self.s.get("agg") if self.s.get("agg") in ("sum", "mean", "last") else "sum"

    def extent(self, G):
        lo, hi = Line.extent(self, G)
        return min(0.0, lo), max(0.0, hi)

    def svg(self, G, Y):
        w = max(0.1, min(G.sx * 0.7, 2.6)) / 2
        y0 = Y(0)
        d = "".join("M%s %sH%sV%sH%sZ" % (_x(G.X(ts) - w), _y(y0), _x(G.X(ts) + w), _y(Y(v)), _x(G.X(ts) - w))
                    for ts, v in self.rows if v)
        return '<path class="gf-b %s" d="%s"/>' % (self.cls, d) if d else ""

    def columns(self, G):
        return [(self.name, '<i class="gf-k gf-kb %s"></i>' % self.cls, {r[0]: self.v(r[1]) for r in self.rows})]


class Band(_Kind):
    point = False
    soft = True
    default_fmt = "price"
    default_name = "band"
    takes_slot = False

    def load(self, data):
        self.const, self.rows = None, []
        try:
            data = list(data or ())
        except TypeError:
            return
        if len(data) == 2 and _f(data[0]) is not None and _f(data[1]) is not None:
            lo, hi = sorted((_f(data[0]), _f(data[1])))
            if self._real(lo, hi):
                self.const = (lo, hi)
                self.rows = [[0, lo, hi, None]]
            return
        rows = []
        for r in data:
            if isinstance(r, dict):
                r = (r.get("ts"), r.get("low"), r.get("high"), r.get("to"))
            try:
                r = tuple(r)
                ts = _t(r[0])
            except (TypeError, IndexError):
                continue
            if ts is None or len(r) < 3:
                continue
            lo, hi = _f(r[1]), _f(r[2])
            if lo is not None and hi is not None and self._real(*sorted((lo, hi))):
                lo, hi = sorted((lo, hi))
            else:
                lo = hi = None
            rows.append([ts, lo, hi, _t(r[3]) if len(r) > 3 else None])
        rows.sort(key=lambda r: r[0])
        for i, r in enumerate(rows):       # a row holds until the next one unless it carries its own end
            nxt = rows[i + 1][0] if i + 1 < len(rows) else None
            r[3] = min(x for x in (r[3], nxt) if x is not None) if (r[3] or nxt) else None
        self.rows = [r for r in rows if r[1] is not None]

    def _real(self, lo, hi):
        """A band has a height, and a band of prices starts above zero. Anything else is a caller's "not known yet"
        (0, 0): it is no band, so it gets no legend line and does not stretch the axis."""
        return hi > lo and (lo > 0 or self.fmt != "price")

    def window(self, t_from):
        pass       # a band that began before the window still covers it

    def segs(self, G):
        out = []
        for ts, lo, hi, end in self.rows:
            a, b = max(ts, G.a), min(end if end is not None else G.b, G.b)
            if b > a:
                out.append((a, b, lo, hi))
        return out

    def extent(self, G):
        s = self.segs(G)
        return (min(x[2] for x in s), max(x[3] for x in s)) if s else None

    def svg(self, G, Y):
        fill, edge = [], []
        for a, b, lo, hi in self.segs(G):
            x1, x2 = _x(G.X(a)), _x(G.X(b))
            top, bot = max(0.0, Y(hi)), min(100.0, Y(lo))
            if bot <= top:
                continue          # the whole band is outside the axis
            fill.append("M%s %sH%sV%sH%sZ" % (x1, _y(top), x2, _y(bot), x1))
            edge += ["M%s %sH%s" % (x1, _y(y), x2) for y in (Y(hi), Y(lo)) if 0 <= y <= 100]
        if not fill:
            return ""
        return '<path class="gf-bf" d="%s"/><path class="gf-be" d="%s"/>' % ("".join(fill), "".join(edge))

    def _txt(self, lo, hi):
        return "%s – %s" % (self.v(lo), self.v(hi))

    def columns(self, G):
        segs = self.segs(G)
        if self.const or not segs:
            return []
        cells = {}
        for ts in G.slots:
            hit = next((s for s in segs if s[0] <= ts < s[1] or (ts == G.slots[-1] and s[0] <= ts <= s[1])), None)
            if hit:
                cells[ts] = self._txt(hit[2], hit[3])
        return [(self.name, '<i class="gf-k gf-kr"></i>', cells, "t")] if cells else []

    def legend(self, G):
        segs = self.segs(G)
        if not segs:
            return []
        one = len({(s[2], s[3]) for s in segs}) == 1
        return [('<i class="gf-k gf-kr"></i>', "%s %s" % (self.name, self._txt(segs[0][2], segs[0][3])) if one
                 else self.name)]


class Markers(_Kind):
    point = False
    takes_slot = False

    def load(self, data):
        rows = []
        for r in data or ():
            if isinstance(r, dict):
                r = (r.get("ts"), r.get("kind"), r.get("count"), r.get("label"))
            try:
                r = tuple(r)
                ts, kind = _t(r[0]), r[1]
            except (TypeError, IndexError):
                continue
            if ts is None or kind not in MARK_KINDS:
                continue
            n = _f(r[2]) if len(r) > 2 else 1
            n = 1 if n is None else int(n)
            if n < 1:
                continue
            # counts only: a tracked wallet never gets a label; a call may carry a public handle
            label = clean(r[3], LABEL_MAX) if kind == "call" and len(r) > 3 else ""
            rows.append([ts, kind, n, label])
        self.rows = sorted(rows, key=lambda r: r[0])

    def placed(self, G):
        """{kind: {slot ts: [count, [labels]]}}: every marker goes to the point (candle) it falls into."""
        out = {}
        for ts, kind, n, label in self.rows:
            i = bisect.bisect_right(G.slots, ts) - 1
            if i < 0 or (i == len(G.slots) - 1 and ts >= G.slots[-1] + G.step):
                continue
            cell = out.setdefault(kind, {}).setdefault(G.slots[i], [0, []])
            cell[0] += n
            if label and label not in cell[1]:
                cell[1].append(label)
        return out

    def _cell(self, n, labels):
        if not labels:
            return fmt(n, "int", self.lang)
        more = [self.t["more"].format(n=len(labels) - 3)] if len(labels) > 3 else []
        return "%s · %s" % (fmt(n, "int", self.lang), ", ".join(labels[:3] + more))

    def lanes(self, G):
        out = []
        placed = self.placed(G)
        for kind in MARK_KINDS:
            cells = []
            at = sorted(placed.get(kind, {}))
            for i, ts in enumerate(at):
                n = placed[kind][ts][0]
                x = G.X(ts)
                cells.append('<i class="gf-mk gf-g-%s" style="left:%s%%"></i>' % (kind, _x(x)))
                nxt = G.X(at[i + 1]) if i + 1 < len(at) else 200.0
                text = fmt(n, "int", self.lang)
                # the count beside the glyph, where it fits before the next glyph on the narrowest plot: 7 px from the
                # glyph's centre, about 6.6 px a character, 7 px for the next glyph's half and a gap
                if n > 1 and nxt - x >= (14 + 6.6 * len(text)) / PHONE_PLOT * 100 and x <= 92:
                    cells.append('<b class="gf-mn" style="left:%s%%">%s</b>' % (_x(x), text))
            if cells:
                out.append('<div class="gf-ml">%s</div>' % "".join(cells))
        return out

    def svg(self, G, Y):
        xs = sorted(self.placed(G).get("call", {}))
        if not xs or len(xs) > CALL_GUIDES or self.panel != "main":
            return ""
        return '<path class="gf-mg" d="%s"/>' % "".join("M%s 0.0V100.0" % _x(G.X(ts)) for ts in xs)

    def columns(self, G):
        placed = self.placed(G)
        return [(self.t[k], '<i class="gf-k gf-g-%s"></i>' % k, {ts: self._cell(*placed[k][ts]) for ts in placed[k]})
                for k in MARK_KINDS if placed.get(k)]

    def legend(self, G):
        return [(c[1], c[0]) for c in self.columns(G)]


class Events(_Kind):
    """What happened on a day, as a number (28.12., the pages of the projects)."""
    point = False
    takes_slot = False
    default_name = "event"
    line = None          # the series they sit on, given by the view

    def load(self, data):
        for r in data or ():
            try:
                ts, n = _t(r[0]), int(r[1])
            except (TypeError, IndexError, ValueError, KeyError):
                continue
            if ts is not None:
                self.rows.append([ts, n, clean(r[2] if len(r) > 2 else "", EVENT_LABEL)])
        self.rows.sort()

    def placed(self, G):
        """[(ts of the point, number, label)]: at the last point up to that day; what is outside the view is left out."""
        out = []
        for ts, n, label in self.rows:
            i = bisect.bisect_right(G.slots, ts) - 1
            if i >= 0 and ts < G.slots[-1] + G.step:
                out.append((G.slots[i], n, label))
        return out

    def lanes(self, G):
        rows = []        # [[x of its last number, HTML]]: a number goes into the first row that has room for it
        for ts, n, _label in self.placed(G):
            x = G.X(ts)
            row = next((r for r in rows if x - r[0] >= EVENT_GAP), None)
            if row is None:
                row = [x, ""]
                rows.append(row)
            row[0], row[1] = x, row[1] + '<b class="gf-ev" style="left:%s%%">%d</b>' % (_x(x), n)
        return ['<div class="gf-el" style="--n:%d" aria-hidden="true">%s</div>' % (len(rows) - 1 - i, h) for i, (_last, h) in enumerate(rows)]

    def svg(self, G, Y):
        pts = [(G.X(ts), Y(v)) for ts, v in ((e[0], self.line.value(e[0])) for e in self.placed(G)) if v is not None]
        if not pts:
            return ""
        return ('<path class="gf-eg" d="%s"/><path class="gf-pr" d="%s"/><path class="gf-p %s" d="%s"/>'
                % ("".join("M%s 0.0V%s" % (_x(x), _y(y)) for x, y in pts), _dots(pts), self.line.cls, _dots(pts)))

    def columns(self, G):
        cells = {}
        for ts, n, label in self.placed(G):
            cells.setdefault(ts, []).append(" · ".join(x for x in (str(n), label) if x))
        return [(self.name, "", {ts: "; ".join(x) for ts, x in cells.items()})] if cells else []


KINDS = {"candles": Candles, "line": Line, "bars": Bars, "band": Band, "markers": Markers, "events": Events}


# ---------- one view (one tab) ----------------------------------------------------------------------------------------

class _Geo:
    """Time axis of one view: X(ts) in percent of the plot width; slots are the timestamps of its table rows."""

    def __init__(self, slots, step, wide):
        self.slots, self.step = slots, step
        t0, t1 = slots[0], slots[-1]
        pad = step / 2.0 if wide else max(1.0, (t1 - t0) * 0.015)
        self.a, self.b = t0 - pad, t1 + pad
        self.sx = step / (self.b - self.a) * 100.0

    def X(self, ts):
        return (ts - self.a) / (self.b - self.a) * 100.0


class _View:
    def __init__(self, series, lang, days=None, now=None, ymin=None, ymax=None, cache=None, from_close=False, most=None):
        self.lang, self.t, self.ok = lang, T[lang], False
        cache = {} if cache is None else cache
        todo = [(KINDS[s.get("kind")], s) for s in series or () if isinstance(s, dict) and s.get("kind") in KINDS]
        has_plot = any(K in (Candles, Line) for K, _s in todo)
        kinds, slot = [], 0
        for K, s in todo:
            sub = s.get("panel") == "sub" or (K is Bars and s.get("panel") != "main" and has_plot)
            slot += 1 if K.takes_slot and not sub else 0       # bars sit under candles and lines unless placed
            k = K(s, lang, 0 if sub or not K.takes_slot else slot, cache)
            k.panel = "sub" if sub else "main"
            kinds.append(k)
        if not any(isinstance(k, Bars) and k.panel == "sub" for k in kinds):
            for k in list(kinds):          # volume carried by the candle rows themselves
                if isinstance(k, Candles) and k.volume():
                    vol = cache.get(("vol", id(k.s))) or cache.setdefault(("vol", id(k.s)), {"data": k.volume()})
                    kinds.append(Bars(vol, lang, 0, cache))
                    kinds[-1].panel = "sub"
                    break
        most = most or MAX_SLOTS
        points = [k for k in kinds if k.point]
        newest = max((k.rows[-1][0] for k in points if k.rows), default=None)
        if newest is None:
            return
        if days:
            t_from = max(now or newest, newest) - days * DAY
            if from_close:     # daily closes: the view starts AT the close N days back, so its change is over N days
                base = max((r[0] for k in points for r in k.rows if t_from - 3 * DAY <= r[0] <= t_from), default=None)
                t_from = t_from if base is None else base - 1
            for k in kinds:
                k.window(t_from)
        self.n_raw = max((len(k.rows) for k in points), default=0)
        ts = sorted({t for k in points for t in k.times()})
        if len(ts) > most:
            width = next((w for w in _NICE if (ts[-1] - ts[0]) / w < most), _NICE[-1])
            for k in points:
                k.bucket(width)
        kinds = [k for k in kinds if k.rows]
        points = [k for k in kinds if k.point]
        self.primary = next((k for k in points if k.panel == "main"), None)
        if not self.primary or len(self.primary.rows) < MIN_POINTS:
            return
        slots = sorted({t for k in points for t in k.times()})
        diffs = [b - a for a, b in zip(self.primary.times(), self.primary.times()[1:])]
        step = statistics.median(diffs) if diffs else DAY
        wide = any(isinstance(k, Bars) or (isinstance(k, Candles) and k.ohlc) for k in points)
        self.G = _Geo(slots, step, wide)
        self.gran = "min" if step < DAY else "day" if step < 28 * DAY else "month"
        self.kinds, self.ymin, self.ymax = kinds, _f(ymin), _f(ymax)
        for k in kinds:
            if isinstance(k, Candles):
                k.plain = any(isinstance(b, Band) for b in kinds) or k.s.get("area") is False
            elif isinstance(k, Events):
                k.line = self.primary
        self.ok = True

    def _scale(self, panel):
        """(Y, lo, hi) of a panel: Y(v) in percent of the panel height, 0 at the top."""
        both = [(k.soft, k.extent(self.G)) for k in self.kinds if k.panel == panel]
        ext = [e for soft, e in both if e and not soft] or [e for _soft, e in both if e]
        if not ext:
            return None
        lo, hi = min(e[0] for e in ext), max(e[1] for e in ext)
        room = (hi - lo) * BAND_ROOM or abs(hi) * 0.1
        for soft, e in both:      # a band reaches into view, but never squeezes the price into a corner
            if soft and e:
                lo, hi = max(min(lo, e[0]), lo - room), min(max(hi, e[1]), hi + room)
        base = any(isinstance(k, Bars) for k in self.kinds if k.panel == panel)
        pad = (hi - lo) * 0.08 or abs(hi) * 0.05 or 1.0
        lo2 = lo if (base and lo == 0) else max(0.0, lo - pad) if lo >= 0 else lo - pad
        hi2 = hi if (base and hi == 0) else hi + pad
        if panel == "main":
            lo2 = self.ymin if self.ymin is not None else lo2
            hi2 = self.ymax if self.ymax is not None else hi2
        if not hi2 > lo2:
            hi2 = lo2 + 1.0
        return (lambda v: min(160.0, max(-60.0, (hi2 - v) / (hi2 - lo2) * 100.0))), lo2, hi2

    def caption(self):
        p = self.primary
        a, b = p.rows[0], p.rows[-1]
        v0, v1 = p.value(a[0]), p.value(b[0])
        if v0 is None or v1 is None:
            return "", ""
        gran = "day" if self.gran == "min" and b[0] - a[0] >= 2 * DAY else self.gran
        s = self.t["cap"].format(d0=_when(a[0], gran, self.lang), d1=_when(b[0], gran, self.lang), v0=p.v(v0), v1=p.v(v1),
                                 utc=" UTC" if gran == "min" else "")      # hours are UTC: say so where they are read
        if p.fmt in ("price", "cijena", "usd") and v0 > 0 and v1 >= 0:      # a change in percent only for money
            c = v1 / v0 - 1
            cls = "gf-pos" if c > 0 else "gf-neg" if c < 0 else ""
            pc = fmt(c, "spct", self.lang)
            return "%s (%s)" % (s, pc), '%s <span class="%s">(%s)</span>' % (_e(s), cls, _e(pc))
        return s, _e(s)

    def html(self, title, note, o=None):
        G, t, lang, o = self.G, self.t, self.lang, o or {}
        Y, lo, hi = self._scale("main")
        parts = {"main": [], "sub": []}
        step, vals = ticks(lo, hi)
        grid = "".join("M0 %sH100" % _y(Y(v)) for v in vals if 0.5 < Y(v) < 99.5 and v != 0)
        if grid:
            parts["main"].append('<path class="gf-gr" d="%s"/>' % grid)
        if lo < 0 < hi:
            parts["main"].append('<path class="gf-z" d="M0 %sH100"/>' % _y(Y(0)))
        sub = self._scale("sub") if any(k.point and k.panel == "sub" for k in self.kinds) else None
        for k in sorted(self.kinds, key=lambda k: {Band: 0, Markers: 1, Bars: 2}.get(type(k), 3)):
            if k.panel == "main" or sub:
                parts[k.panel].append(k.svg(G, Y if k.panel == "main" else sub[0]))
        ylab = "".join('<span class="gf-y" style="top:%s%%">%s</span>' % (_y(Y(v)), _e(fmt(v, self.primary.fmt, lang, step)))
                       for v in vals if 3 <= Y(v) <= 97)
        gutter = max([len(fmt(v, self.primary.fmt, lang, step)) for v in vals if 3 <= Y(v) <= 97] or [4])
        plain, cap = self.caption()
        label = clean(" ".join(x for x in (title, plain) if x), 300)
        main = ('<div class="gf-m"><svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="%s">%s</svg>'
                '%s<i class="gf-dot" hidden></i></div>' % (_e(label), "".join(parts["main"]), ylab))
        subh = ""
        if sub:
            first = next(k for k in self.kinds if k.panel == "sub" and k.point)
            top = fmt(sub[2], first.fmt, lang)
            gutter = max(gutter, len(top))
            subh = ('<div class="gf-s"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">%s</svg>'
                    '<span class="gf-pn">%s</span><span class="gf-y gf-yt">%s</span></div>'
                    % ("".join(parts["sub"]), _e(first.name), _e(top)))
        lanes = "".join(x for k in self.kinds for x in k.lanes(G))
        tstep, tt = time_ticks(G.a, G.b)
        tt = [x for x in tt if 5 <= G.X(x) <= 95]
        xs = [(G.X(x), _tick_text(x, tstep, lang, year=not i)) for i, x in enumerate(tt)]
        if not xs:
            xs = [(G.X(x), _when(x, self.gran, lang)) for x in (G.slots[0], G.slots[-1])]
        axis = "".join('<span%s style="left:%s%%">%s</span>' % (' class="gf-x2"' if i % 2 and len(xs) > 3 else "", _x(x), _e(s))
                       for i, (x, s) in enumerate(xs))
        cols = [(t[{"min": "time", "day": "date", "month": "month"}[self.gran]], "", None, "")]
        for k in self.kinds:
            cols += [tuple(c) + ("",) * (4 - len(c)) for c in k.columns(G)]
        head = "".join('<th scope="col"%s>%s%s</th>' % (' data-f="%s"' % f if f else "", key, _e(name))
                       for name, key, _c, f in cols)
        body = []
        for ts in G.slots:
            v = self.primary.value(ts)
            yv = " data-y=%s" % _y(Y(v)) if v is not None and 0 <= Y(v) <= 100 else ""
            # one row per point; the end tags HTML lets us leave out are left out (a token page carries four tables)
            body.append("<tr data-x=%s%s><th>%s%s" % (_x(G.X(ts)), yv, _e(_when(ts, self.gran, lang)),
                                                    "".join("<td>" + _e(c[2].get(ts, "")) for c in cols[1:])))
        # nocols / nomob: the pages' own table scripts (the column chooser of the app, the phone cards of ui/html.TABLE_JS)
        # leave this table alone; it scrolls inside its box and its first column stays in view
        opens, above, *shown = o.get("table") or (t["table"], "")
        table = ('<details class="gf-tb"><summary>%s</summary>%s<div class="gf-tw%s><table class="nocols nomob"><thead>'
                 '<tr>%s</tr></thead><tbody>%s</tbody></table></div></details>'
                 % (_e(opens), above, ' nopage" hidden' if shown == [False] else '"', head, "".join(body)))
        keys = [x for k in self.kinds for x in k.legend(G)]
        legend = ('<div class="gf-lg">%s</div>' % "".join("<span>%s%s</span>" % (key, _e(txt)) for key, txt in keys)
                  if sum(not isinstance(k, Events) for k in self.kinds) > 1 and keys else "")
        return ('%s%s<div class="gf-pl" style="padding-right:calc(%dch + 10px)"><div class="gf-pa" data-kb="%s">%s%s%s'
                '<i class="gf-ch" hidden></i><div class="gf-tip" role="status" hidden></div></div>'
                '<div class="gf-x" aria-hidden="true">%s</div></div>%s%s%s'
                % ('<p class="gf-cap">%s</p>' % cap if cap and o.get("caption", True) else "", '<p class="gf-note">%s</p>' % _e(note) if note else "",
                   gutter, _e(t["kb"]), lanes, main, subh, axis, legend, o.get("under") or "", table))


# ---------- the figure ------------------------------------------------------------------------------------------------

def _tabs(series, o, t):
    """[(key, label, long label, series, days, note, ymin, ymax, auto)]"""
    out = []
    lst = lambda x: list(x)[:MAX_TABS] if isinstance(x, (list, tuple)) else []  # noqa: E731
    for tab in lst(o.get("tabs")):
        if not isinstance(tab, dict):
            continue
        days = _f(tab.get("days"))
        key = clean(tab.get("key"), 24) or ("%gd" % days if days else "t%d" % len(out))
        label = clean(tab.get("label"), LABEL_MAX) or (t["rng"].format(n="%g" % days) if days else key)
        out.append((key, label, clean(tab.get("long"), 80) or label, tab.get("series") or series, days,
                    clean(tab.get("note"), 300), tab.get("ymin", o.get("ymin")), tab.get("ymax", o.get("ymax")), False))
    if out:
        return out
    for n in lst(o.get("ranges")):
        n = _f(n)
        if not n or n <= 0:
            continue
        g = "%g" % n
        out.append((g + "d", t["rng"].format(n=g), t["rng1"] if n == 1 else t["rngn"].format(n=g), series, n, "",
                    o.get("ymin"), o.get("ymax"), True))
    return out or [("all", "", "", series, None, "", o.get("ymin"), o.get("ymax"), False)]


def html(cid, series, opts=None, lang="en"):
    """The chart as one <figure> (see the module text for series and opts). "" when no tab has two points to draw,
    unless opts["empty"] gives a sentence to show instead. Append assets() once to the page."""
    o = opts if isinstance(opts, dict) else {}
    lang = lang if isinstance(lang, str) and lang in T else "en"
    t = T[lang]
    cid = _cid(cid)
    title, note = clean(o.get("title"), 120), clean(o.get("note"), 300)
    views, cache = [], {}
    for key, label, long_, ser, days, tnote, ymin, ymax, auto in _tabs(series, o, t):
        try:
            v = _View(ser, lang, days=days, now=_t(o.get("now")), ymin=ymin, ymax=ymax, cache=cache,
                      from_close=bool(o.get("from_close")), most=o.get("points"))
            body = v.html(title, tnote, o) if v.ok and not (auto and v.n_raw < MIN_RANGE_POINTS) else ""
        except Exception:  # noqa: BLE001 - a tab that cannot be drawn is left out; the page never shows an error
            body = ""
        if body:
            views.append((key, label, long_, tnote, v, days if auto else None, body))
    # a range that holds nothing a shorter range lacks is left out (a 10-day-old token has no "90D" tab)
    short = {}
    for v in views:
        if v[5] is not None:
            short[v[4].n_raw] = min(v[5], short.get(v[4].n_raw, v[5]))
    views = [v for v in views if v[5] is None or short[v[4].n_raw] == v[5]]
    frame = "gf" + ("" if o.get("frame", True) else " gf-bare")
    head = '<figcaption class="gf-h">%s</figcaption>' % _e(title) if title else ""
    if not views:
        empty = clean(o.get("empty"), 300)
        return ('<figure class="%s" id="gf-%s">%s<p class="gf-empty">%s</p></figure>' % (frame, cid, head, _e(empty))
                if empty else "")
    want = str(o.get("default") or "")
    on = next((i for i, v in enumerate(views) if v[0] == want), 0)
    radios = tabs = ""
    if len(views) > 1:
        # the radios carry the names for a screen reader ("Period: last 7 days"); the visible pills are their labels
        group = clean(o.get("tabs_label"), 60) or (t["period"] if o.get("ranges") and not o.get("tabs") else t["view"])
        radios = "".join('<input class="gf-r" type="radio" name="gf-%s" id="gf-%s-%d" aria-label="%s: %s"%s>'
                         % (cid, cid, i, _e(group), _e(v[2]), " checked" if i == on else "") for i, v in enumerate(views))
        tabs = ('<div class="gf-tabs" aria-hidden="true">%s</div>'
                % "".join('<label for="gf-%s-%d">%s</label>' % (cid, i, _e(v[1])) for i, v in enumerate(views)))
    body = "".join('<div class="gf-v" data-k="%s">%s</div>' % (_e(v[0]), v[6]) for v in views)
    top = '<p class="gf-note">%s</p>' % _e(note) if note else ""
    return ('<figure class="%s" id="gf-%s">%s%s%s%s<div class="gf-vs">%s</div></figure>'
            % (frame, cid, head, top, radios, tabs, body))


# ---------- style and script (once per page) --------------------------------------------------------------------------

CSS = """
.gf{--gf-ink:var(--fg,#0b1220);--gf-mut:var(--mut,#5b6474);--gf-grid:var(--line,#e8ebf2);--gf-axis:var(--line2,#cfd5e1);
--gf-sur:var(--card,#fff);--gf-up:var(--good,#16a34a);--gf-upt:var(--good-t,#15803d);--gf-dn:#b91c1c;--gf-c1:var(--acc,#4f46e5);--gf-c2:#e8590c;
--gf-c3:#0d9488;--gf-c4:#c27803;--gf-c5:#d6336c;--gf-hh:230px;position:relative;margin:0 0 18px;padding:16px;min-width:0;
border:1px solid var(--gf-grid);border-radius:18px;background:var(--gf-sur);color:var(--gf-ink);font-variant-numeric:tabular-nums}
[data-theme=dark] .gf,.gf-dark .gf,.gf.gf-dark{--gf-up:#1db071;--gf-dn:#cb4644;--gf-c1:#6f77ea;--gf-c2:#e76624;--gf-c3:#00a888;
--gf-c4:#d28e05;--gf-c5:#e24d8b;--gf-upt:#1db071}
.gf-dark .gf,.gf.gf-dark{--gf-ink:#f0efec;--gf-mut:#a3a29b;--gf-grid:#2c2c2a;--gf-axis:#45453f;--gf-sur:#1a1a19}
.gf.gf-bare{border:0;padding:0;border-radius:0;background:none}
.gf [hidden]{display:none!important}
.gf-h{font-size:17px;font-weight:650;margin:0 0 4px}
.gf p{margin:0}.gf-note,.gf-cap,.gf-empty{font-size:13.5px;color:var(--gf-mut);margin:0 0 8px;overflow-wrap:anywhere}
.gf p.gf-cap{color:var(--gf-ink);margin-bottom:6px}.gf-pos{color:var(--gf-upt)}.gf-neg{color:var(--gf-dn)}
.gf input.gf-r{position:absolute;top:0;left:0;opacity:0;width:1px;height:1px;margin:0;padding:0;border:0;pointer-events:none}
.gf-tabs{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 10px}
.gf-tabs label{display:inline-flex;align-items:center;margin:0;border:1px solid var(--gf-grid);border-radius:999px;
padding:6px 13px;min-height:32px;font-size:13px;line-height:1.2;font-weight:500;color:var(--gf-ink);background:var(--gf-sur);
cursor:pointer;-webkit-user-select:none;user-select:none}
.gf-tabs label:hover{border-color:var(--gf-mut)}
.gf-v{display:none}.gf-vs>.gf-v:only-child{display:block}
__TABS__
.gf-pl{position:relative;font-size:12px}.gf-pa{position:relative;touch-action:pan-y;cursor:crosshair;-webkit-user-select:none;user-select:none;
-webkit-tap-highlight-color:transparent}
.gf-pa:focus{outline:none}.gf-pa:focus-visible{outline:2px solid var(--gf-c1);outline-offset:3px;border-radius:4px}
.gf-m{position:relative;height:var(--gf-hh);border-bottom:1px solid var(--gf-axis)}
.gf-s{position:relative;height:52px;margin-top:8px;border-bottom:1px solid var(--gf-axis)}
.gf svg{position:absolute;top:0;left:0;width:100%;height:100%;display:block;overflow:visible;clip-path:inset(-8px)}
.gf svg path{fill:none;vector-effect:non-scaling-stroke}
.gf-c0{--c:var(--gf-mut)}.gf-c1{--c:var(--gf-c1)}.gf-c2{--c:var(--gf-c2)}.gf-c3{--c:var(--gf-c3)}.gf-c4{--c:var(--gf-c4)}
.gf-c5{--c:var(--gf-c5)}.gf-up{--c:var(--gf-up)}.gf-dn{--c:var(--gf-dn)}
.gf svg .gf-gr{stroke:var(--gf-grid);stroke-width:1}.gf svg .gf-z{stroke:var(--gf-axis);stroke-width:1}
.gf svg .gf-l{stroke:var(--c);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}.gf svg .gf-da{stroke-dasharray:6 4}
.gf svg .gf-a{fill:var(--c);opacity:.1}
.gf svg .gf-e,.gf svg .gf-p,.gf svg .gf-er,.gf svg .gf-pr{stroke-linecap:round;stroke:var(--c);stroke-width:8}
.gf svg .gf-p{stroke-width:6}.gf svg .gf-er{stroke:var(--gf-sur);stroke-width:12}.gf svg .gf-pr{stroke:var(--gf-sur);stroke-width:9}
.gf svg .gf-w{stroke:var(--c);stroke-width:1}.gf svg .gf-cb{stroke:var(--c);stroke-width:1.2;fill:var(--c)}
.gf svg .gf-cb.gf-up{fill:var(--gf-sur)}
.gf svg .gf-b{fill:var(--c);opacity:.85}.gf-s svg .gf-b{opacity:.45}
.gf svg .gf-bf{fill:var(--gf-c1);opacity:.1}.gf svg .gf-be{stroke:var(--gf-c1);stroke-width:1;stroke-dasharray:5 4;opacity:.7}
.gf svg .gf-mg{stroke:var(--gf-c1);stroke-width:1;stroke-dasharray:2 3;opacity:.45}
.gf-y{position:absolute;left:100%;padding-left:6px;transform:translateY(-50%);font-size:12px;line-height:1;color:var(--gf-mut);
white-space:nowrap}.gf-y.gf-yt{top:0;transform:none}
.gf-pn{position:absolute;left:0;top:0;font-size:11.5px;line-height:1;color:var(--gf-mut);background:var(--gf-sur);
padding:0 5px 2px 0;opacity:.94}
.gf-x{position:relative;height:18px;margin-top:5px;font-size:12px;line-height:1;color:var(--gf-mut)}
.gf-x span{position:absolute;top:0;transform:translateX(-50%);white-space:nowrap}
.gf-ml{position:relative;height:17px}
.gf-mk{position:absolute;top:2px;margin-left:-5px}
.gf-g-call,.gf-g-buy,.gf-g-sell{width:10px;height:10px;box-sizing:border-box}
.gf-g-call{border:2px solid var(--gf-c1);border-radius:50%;background:var(--gf-sur)}
.gf-g-buy{background:var(--gf-up);clip-path:polygon(50% 0,100% 100%,0 100%)}
.gf-g-sell{background:var(--gf-dn);clip-path:polygon(0 0,100% 0,50% 100%)}
.gf-mn{position:absolute;top:1px;margin-left:7px;font-size:11px;line-height:12px;font-weight:600;color:var(--gf-mut)}
.gf-ch{position:absolute;top:0;bottom:0;width:0;border-left:1px solid var(--gf-mut);pointer-events:none;z-index:1}
.gf-dot{position:absolute;width:10px;height:10px;margin:-5px 0 0 -5px;border-radius:50%;background:var(--gf-sur);
border:2px solid var(--gf-ink);box-sizing:border-box;pointer-events:none;z-index:2}
.gf-tip{position:absolute;top:4px;left:0;z-index:3;pointer-events:none;background:var(--gf-ink);color:var(--gf-sur);
font-size:12.5px;line-height:1.45;padding:7px 10px;border-radius:9px;white-space:nowrap;width:max-content;
box-shadow:0 4px 14px rgba(0,0,0,.2)}
.gf-tip:not([hidden]){display:grid;grid-template-columns:auto auto;column-gap:14px}
.gf-tip strong,.gf-tip div{grid-column:1/-1}.gf-tip div.gf-hf{grid-column:auto}.gf-tip strong{font-weight:600;margin-bottom:2px}
.gf-tip div{display:flex;align-items:center;gap:6px}.gf-tip span{opacity:.78;margin-right:auto;padding-right:8px}
.gf-tip b{font-weight:650;text-align:right;min-width:0;overflow-wrap:break-word}.gf-tip div:not(.gf-hf) b{white-space:normal}
.gf-tip.gf-1c div.gf-hf{grid-column:1/-1}
.gf-k{display:inline-block;flex:none;vertical-align:middle;margin-right:6px;box-sizing:border-box}
.gf-kl{width:14px;height:0;border-top:2px solid var(--c)}.gf-kl.gf-da{border-top-style:dashed}
.gf-kb{width:10px;height:10px;border-radius:2px;background:var(--c);opacity:.7}
.gf-kr{width:14px;height:10px;border-top:1px dashed var(--gf-c1);border-bottom:1px dashed var(--gf-c1);
background:color-mix(in srgb,var(--gf-c1) 14%,transparent)}
.gf-ku,.gf-kd{width:7px;height:12px;border:1.5px solid var(--gf-up);background:var(--gf-sur)}
.gf-kd{border-color:var(--gf-dn);background:var(--gf-dn)}
.gf-lg{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:10px;font-size:13px;color:var(--gf-mut)}
.gf-lg span{display:inline-flex;align-items:center;min-width:0}
.gf-tb{margin-top:10px;padding:0;border:0;font-size:13px}
.gf-tb summary{display:block;list-style:none;cursor:pointer;color:var(--gf-mut);padding:4px 0;width:max-content;max-width:100%;
font-size:13px;font-weight:400}
.gf-tb summary::-webkit-details-marker{display:none}.gf .gf-tb summary:after{content:none}
.gf-tb summary:before{content:"";display:inline-block;margin-right:7px;border:4px solid transparent;border-left:6px solid;
border-right:0;vertical-align:1px}.gf-tb[open] summary:before{transform:rotate(90deg)}
.gf-tw{max-height:264px;overflow:auto;margin-top:6px;border-top:1px solid var(--gf-grid)}
.gf-tb table{width:100%;border-collapse:collapse;font-size:13px}
.gf-tb th,.gf-tb td{text-align:right;padding:6px 8px;border:0;border-bottom:1px solid var(--gf-grid);white-space:nowrap;
cursor:default;font-size:13px;font-weight:400;color:var(--gf-ink);background:none;position:static;text-transform:none;
letter-spacing:0;min-width:0}
.gf-tb thead th{position:sticky;top:0;z-index:2;background:var(--gf-sur);color:var(--gf-mut);font-weight:600;font-size:12px}
.gf-tb th:first-child{position:sticky;left:0;z-index:1;text-align:left;padding-left:0;background:var(--gf-sur)}
.gf-tb thead th:first-child{z-index:3}
@media(min-width:900px){.gf{--gf-hh:300px}}
@media(max-width:560px){.gf{padding:14px 12px;--gf-hh:210px}.gf.gf-bare{padding:0}.gf-x .gf-x2{display:none}
.gf-tip:not(.gf-in){top:auto;bottom:100%;margin-bottom:4px}}
@media print{.gf-tabs,.gf-tb summary{display:none}}
"""
CSS = CSS.replace("__TABS__", "".join(
    ".gf-r:nth-of-type(%d):checked~.gf-vs>.gf-v:nth-child(%d){display:block}"
    ".gf-r:nth-of-type(%d):checked~.gf-tabs>label:nth-child(%d){background:var(--gf-ink);color:var(--gf-sur);"
    "border-color:var(--gf-ink)}"
    ".gf-r:nth-of-type(%d):focus-visible~.gf-tabs>label:nth-child(%d){outline:2px solid var(--gf-c1);outline-offset:2px}\n"
    % ((i,) * 6) for i in range(1, MAX_TABS + 1))).strip()

# The script draws nothing. It reads the numbers of the point under the pointer from that view's table and shows them
# with a crosshair; arrow keys do the same from the keyboard. The tooltip is never wider than the chart: a long list of
# handles wraps, and when even the two columns of open / high / low / close do not fit they become one (gf-1c).
# Listeners sit on the document, so a chart that a page swaps in later works without another call (gfInit only makes
# new plots focusable).
JS = r"""(()=>{if(window.gfInit){window.gfInit();return}
let cur=null;const D=document,pa=e=>e.target&&e.target.closest?e.target.closest('.gf-pa'):null,
rows=p=>{const v=p.closest('.gf-v');return v._r||(v._r=[...v.querySelectorAll('tbody tr')].map(r=>[+r.dataset.x,r]))},
el=(n,t)=>{const x=D.createElement(n);if(t!=null)x.textContent=t;return x},
hide=()=>{if(!cur)return;cur.querySelectorAll('.gf-ch,.gf-dot,.gf-tip').forEach(x=>x.hidden=true);cur._i=null;cur=null},
show=(p,i)=>{const R=rows(p);if(!R.length)return;i=Math.max(0,Math.min(R.length-1,i));if(cur&&cur!==p)hide();cur=p;p._i=i;
 const x=R[i][0],tr=R[i][1],ch=p.querySelector('.gf-ch'),dot=p.querySelector('.gf-dot'),tip=p.querySelector('.gf-tip'),
 H=p.closest('.gf-v').querySelectorAll('thead th');ch.style.left=x+'%';ch.hidden=false;
 if(tr.dataset.y){dot.style.left=x+'%';dot.style.top=tr.dataset.y+'%';dot.hidden=false}else dot.hidden=true;
 tip.textContent='';[...tr.cells].forEach((c,j)=>{const s=c.textContent;if(!s)return;if(!j){tip.appendChild(el('strong',s));return}
  const f=H[j]?H[j].dataset.f:'';if(f==='t')return;const d=el('div'),k=H[j]&&H[j].querySelector('i');if(f)d.className='gf-hf';
  if(k)d.appendChild(k.cloneNode());
  d.appendChild(el('span',H[j]?H[j].textContent:''));d.appendChild(el('b',s));tip.appendChild(d)});
 tip.hidden=false;tip.classList.remove('gf-in','gf-1c');tip.style.maxWidth=p.parentNode.clientWidth+'px';
 if(tip.scrollWidth>tip.clientWidth)tip.classList.add('gf-1c');const w=p.clientWidth,tw=tip.offsetWidth,px=x/100*w;
 tip.style.left=Math.max(0,px+12+tw<=w?px+12:px-12-tw)+'px';if(tip.getBoundingClientRect().top<0)tip.classList.add('gf-in')},
near=(p,cx)=>{const r=p.getBoundingClientRect(),f=(cx-r.left)/r.width*100,R=rows(p);let b=0;
 R.forEach((q,i)=>{if(Math.abs(q[0]-f)<Math.abs(R[b][0]-f))b=i});return b},
mv=e=>{const p=pa(e);if(p)show(p,near(p,e.clientX));else if(e.type==='pointerdown'||e.pointerType==='mouse')hide()};
D.addEventListener('pointermove',mv,{passive:true});D.addEventListener('pointerdown',mv,{passive:true});
D.addEventListener('keydown',e=>{const p=pa(e),d={ArrowLeft:-1,ArrowRight:1}[e.key];if(!p)return;
 if(d){e.preventDefault();show(p,p._i==null?rows(p).length-1:p._i+d)}else if(e.key==='Escape')hide()});
D.addEventListener('focusin',e=>{const p=pa(e);if(p&&p._i==null&&p.matches(':focus-visible'))show(p,1e9)});
D.addEventListener('change',e=>{if(e.target.classList&&e.target.classList.contains('gf-r'))hide()});
window.gfInit=()=>D.querySelectorAll('.gf-pa:not([tabindex])').forEach(p=>{p.tabIndex=0;p.setAttribute('role','group');
 p.setAttribute('aria-label',p.dataset.kb||'')});
if(D.readyState==='loading')D.addEventListener('DOMContentLoaded',window.gfInit);else window.gfInit()})()"""


# not part of CSS: a page whose charts have no events gets the same bytes as before
EVENTS_CSS = """
.gf-el{position:relative;height:23px}.gf-ev{position:absolute;top:0;width:21px;height:21px;margin-left:-10.5px;box-sizing:border-box;
border:1.5px solid var(--gf-mut);border-radius:50%;background:var(--gf-sur);font-size:12px;line-height:18px;font-weight:600;text-align:center}
.gf-ev:after{content:"";position:absolute;left:calc(50% - .5px);top:100%;height:calc(var(--n)*23px + 3px);border-left:1px solid var(--gf-axis)}
.gf svg .gf-eg{stroke:var(--gf-axis);stroke-width:1}
""".strip()
# a finger on the number of an event means that event, not the day under the finger: the nearest number of its row within 22 px
EVENTS_X = ("(l=>{let x=e.clientX,d=22;if(l)for(const v of l.children){const r=v.getBoundingClientRect(),m=r.left+r.width/2,"
            "q=Math.abs(m-e.clientX);if(q<d){d=q;x=m}}return x})(e.target.closest('.gf-el'))")


def assets(events=False):
    """The one style + script block (append once per page that has a chart; a second copy does no harm). events: with what
    the numbered events need."""
    css, js = (CSS + EVENTS_CSS, JS.replace("e.clientX", EVENTS_X)) if events else (CSS, JS)
    return "<style>%s</style><script>%s</script>" % (css, js)


# ---------- demo: every series kind on one page (python3 -m ui.graf [hr] [dark]) ---------------------------------------

def demo_series(now=1796688000, days=90, seed=7):
    """Synthetic data for the demo and the tests: 15-minute candles with volume, a range band, markers."""
    import random
    rnd = random.Random(seed)
    t0 = now - days * DAY
    candles, p = [], 0.0182
    for i in range(days * 96):
        ts = t0 + (i + 1) * 900
        drift = 0.00035 * math.sin(i / 700.0) + rnd.gauss(0, 0.0045)
        o = p
        c = max(0.002, o * (1 + drift))
        h, lo = max(o, c) * (1 + abs(rnd.gauss(0, 0.002))), min(o, c) * (1 - abs(rnd.gauss(0, 0.002)))
        candles.append((ts, o, h, lo, c, 40000 * (1 + abs(rnd.gauss(0, 1.2))) * (1 + 4 * abs(drift) * 100)))
        p = c
    last = [c[4] for c in candles[-30 * 96:]]
    lo, hi = min(last) * 1.02, max(last) * 0.97
    band = [(now - 62 * DAY, lo * 0.72, hi * 0.8, now - 41 * DAY), (now - 30 * DAY, lo, hi)]
    marks = [(now - 71 * DAY, "call", 1, "@first_caller"), (now - 19 * DAY, "call", 1, "@second_caller"),
             (now - 5 * DAY - 3600, "call", 2, "@third_caller"), (now - 9 * 3600, "call", 1, "@fourth_caller")]
    for d in (55, 33, 21, 20, 12, 6, 4, 3, 2):
        marks.append((now - d * DAY + 7200, "buy", 1 + d % 4, ""))
    for h in (20, 13, 7, 3):
        marks.append((now - h * 3600, "buy", 1 + h % 3, ""))
    marks += [(now - 15 * DAY, "sell", 2, ""), (now - 5 * 3600, "sell", 1, "")]
    return candles, band, marks


def demo(lang="en", dark=False):
    """A whole HTML page with every series kind, for the next packages and the reviewer. Synthetic data only."""
    hr = lang == "hr"
    now = 1796688000
    candles, band, marks = demo_series(now)
    token = [{"kind": "candles", "data": candles}, {"kind": "band", "data": band}, {"kind": "markers", "data": marks}]
    one = html("demo-token", token, {
        "title": "DEMO: cijena, promet, raspon, pozivi i kupnje" if hr else "DEMO: price, volume, range, calls and buys",
        "note": ("Svijeće iz spremljenih podataka. Dodirni graf za brojke jedne svijeće." if hr else
                 "Candles from stored data. Tap the chart for the numbers of one candle."),
        "ranges": (1, 7, 30, 90), "default": "30d"}, lang)
    daily = [(c[0], c[4]) for c in candles[95::96]]
    two = html("demo-closes", [{"kind": "candles", "data": daily, "name": "DEMO"},
                               {"kind": "band", "data": (min(c for _t0, c in daily[-30:]), max(c for _t0, c in daily[-30:]))}],
               {"title": "Samo zatvaranja: linija umjesto svijeća" if hr else "Closes only: a line instead of candles",
                "ranges": (7, 30, 90)}, lang)
    import random
    rnd = random.Random(3)
    days = [now - (89 - i) * DAY for i in range(90)]
    dex = [(d, 2.1e9 * (1 + 0.35 * math.sin(i / 9.0)) * (1 + rnd.random() * 0.2)) for i, d in enumerate(days)]
    fund = [(d, 0.0001 * math.sin(i / 11.0) + rnd.gauss(0, 0.00003)) for i, d in enumerate(days)]
    fear = [(d, 48 + 26 * math.sin(i / 17.0) + rnd.gauss(0, 3)) for i, d in enumerate(days)]
    months = [calendar.timegm((2026, m, 1, 0, 0, 0)) for m in range(3, 13)]
    names = ("pump.fun", "letsbonk", "bags")
    surv = [{"kind": "line", "name": n, "fmt": "pct", "data": [(m, 0.16 + 0.05 * k + 0.05 * math.sin(i / 2.0 + k))
                                                               for i, m in enumerate(months)]} for k, n in enumerate(names)]
    L = (lambda a, b: b) if hr else (lambda a, b: a)
    three = html("demo-market", None, {
        "title": L("DEMO: market page, four named tabs", "DEMO: stranica tržišta, četiri imenovane kartice"),
        "tabs": [
            {"key": "dex", "label": L("Solana volume", "Promet na Solani"),
             "series": [{"kind": "bars", "name": L("DEX volume", "DEX promet"), "data": dex}],
             "note": L("Daily volume on Solana exchanges.", "Dnevni promet na mjenjačnicama na Solani.")},
            {"key": "funding", "label": "Funding",
             "series": [{"kind": "line", "name": "Funding", "fmt": "pct", "data": fund, "area": True}],
             "note": L("Above zero: longs pay shorts.", "Iznad nule: longovi plaćaju shortove.")},
            {"key": "fear", "label": L("Fear and greed", "Strah i pohlepa"), "ymin": 0, "ymax": 100,
             "series": [{"kind": "line", "name": L("Fear and greed index", "Indeks straha i pohlepe"), "data": fear}]},
            {"key": "survival", "label": L("New tokens", "Novi tokeni"),
             "series": surv, "note": L("Share of tokens still alive 24 hours after they left the curve, by month.",
                                       "Udio tokena živih 24 sata nakon izlaska s krivulje, po mjesecu.")},
        ]}, lang)
    four = html("demo-empty", [], {"title": L("No data yet", "Još nema podataka"),
                                   "empty": L("The chart appears when the first candles are stored.",
                                              "Graf se pojavi kad se spreme prve svijeće.")}, lang)
    page = ":root{--bg:#fff;--soft:#f6f7fb;--card:#fff;--fg:#0b1220;--mut:#5b6474;--line:#e8ebf2;--line2:#cfd5e1;--acc:#4f46e5;--good:#16a34a}"
    if dark:
        page = ":root{--bg:#0f0f0e}"
    return ('<!doctype html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            'initial-scale=1"><title>ui/graf demo</title><style>%s*{box-sizing:border-box}body{margin:0;background:var(--bg);'
            'font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}main{max-width:900px;margin:0 auto;padding:16px}</style>'
            '</head><body%s><main>%s%s%s%s</main>%s</body></html>'
            % (lang, page, ' class="gf-dark"' if dark else "", one, two, three, four, assets()))


if __name__ == "__main__":
    import sys
    print(demo("hr" if "hr" in sys.argv[1:] else "en", "dark" in sys.argv[1:]))
