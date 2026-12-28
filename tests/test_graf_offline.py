"""ui/graf.py: the one shared chart (audit of 7 Dec 2026, proposals 6 and 11). Offline, standard library only.

What must hold (the package brief): axes and labels present; tabs present and reachable from the keyboard; a band is
drawn when given and absent when not; markers carry counts only (no 32-44 character base58 string in the output);
a line instead of candles when only closes exist; English and Croatian labels; no data fetch and no external script;
the static picture is complete without the script, with a table as the text fallback.
"""
import ast
import os
import re
import shutil
import subprocess
import sys
import unittest
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ui import graf  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = 1796688000            # 8 Dec 2026 00:00 UTC
DAY = 86400
BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
WALLET = "".join(_B58[(i * 7 + 3) % 58] for i in range(44))    # made up here; only shaped like an address (44 base58)
EVM = "0x" + "ab12" * 10


def candles(n=40, step=DAY, start=None, p=1.0, vol=True):
    """n candles ending at NOW: a zig-zag with real open / high / low / close, volume on request."""
    out = []
    t0 = (start if start is not None else NOW - (n - 1) * step)
    for i in range(n):
        o = p
        c = p * (1.04 if i % 3 else 0.95)
        row = (t0 + i * step, o, max(o, c) * 1.01, min(o, c) * 0.99, c)
        out.append(row + (1000.0 + 10 * i,) if vol else row)
        p = c
    return out


def closes(n=40, step=DAY):
    return [(r[0], r[4]) for r in candles(n, step)]


class Shape(HTMLParser):
    """Parses the chart and fails on a tag that closes something that is not open (tr / th / td may stay open:
    HTML closes them by itself, and the tables use that)."""
    VOID = {"input", "br", "meta", "img"}
    AUTO = {"tr", "th", "td"}

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.stack, self.errors, self.tags, self.ids = [], [], {}, []

    def handle_starttag(self, tag, attrs):
        self.tags[tag] = self.tags.get(tag, 0) + 1
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"])
        if tag in self.AUTO:
            while self.stack and self.stack[-1] in ("th", "td"):
                self.stack.pop()
            if tag == "tr" and self.stack and self.stack[-1] == "tr":
                self.stack.pop()
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags[tag] = self.tags.get(tag, 0) + 1

    def handle_endtag(self, tag):
        while self.stack and self.stack[-1] in self.AUTO and self.stack[-1] != tag:
            self.stack.pop()
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("</%s> with open %s" % (tag, self.stack[-3:]))
        else:
            self.stack.pop()


def shape(html):
    p = Shape()
    p.feed(html)
    p.close()
    return p


def views(html):
    """{key: html of that view}"""
    parts = re.split(r'<div class="gf-v" data-k="([^"]*)">', html)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def rows(view):
    """Table rows of a view: [(x percent, [cell texts])]."""
    body = view.split("<tbody>")[1].split("</tbody>")[0]
    out = []
    for r in body.split("<tr ")[1:]:
        x = float(re.match(r"data-x=([0-9.\-]+)", r).group(1))
        cells = re.split(r"<t[hd]>", r.split(">", 1)[1])[1:]
        out.append((x, cells))
    return out


def head(view):
    return re.findall(r"<th scope=\"col\"[^>]*>(?:<i[^>]*></i>)?([^<]*)</th>", view)


class AxesAndLabels(unittest.TestCase):
    def setUp(self):
        self.h = graf.html("t1", [{"kind": "candles", "data": candles(40)}], {"title": "WIF"}, "en")

    def test_well_formed_figure_with_title(self):
        s = shape(self.h)
        self.assertEqual(s.errors, [])
        self.assertEqual(s.stack, [])
        self.assertTrue(self.h.startswith('<figure class="gf" id="gf-t1">'))
        self.assertIn('<figcaption class="gf-h">WIF</figcaption>', self.h)

    def test_price_axis_has_round_dollar_labels_inside_the_plot(self):
        labs = re.findall(r'<span class="gf-y" style="top:([0-9.]+)%">([^<]+)</span>', self.h)
        self.assertGreaterEqual(len(labs), 3)
        for top, text in labs:
            self.assertTrue(0 <= float(top) <= 100, top)
            self.assertRegex(text, r"^\$[0-9][0-9.,]*$")
        vals = [float(t[1:].replace(",", "")) for _top, t in labs]
        self.assertEqual(vals, sorted(vals))                    # low values at the bottom ...
        tops = [float(top) for top, _t in labs]
        self.assertEqual(tops, sorted(tops, reverse=True))      # ... so their labels sit lower on the page
        self.assertEqual(len(set(labs)), len(labs))
        self.assertIn('class="gf-gr"', self.h)                  # a grid line per label

    def test_date_axis_has_labels_inside_the_plot(self):
        axis = re.search(r'<div class="gf-x" aria-hidden="true">(.*?)</div>', self.h).group(1)
        labs = re.findall(r'style="left:([0-9.]+)%">([^<]+)</span>', axis)
        self.assertGreaterEqual(len(labs), 3)
        for left, text in labs:
            self.assertTrue(5 <= float(left) <= 95, left)
            self.assertRegex(text, r"^\d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)$")
        self.assertEqual([float(x) for x, _t in labs], sorted(float(x) for x, _t in labs))

    def test_phone_hides_every_other_date_label_only_when_there_are_many(self):
        axis = re.search(r'<div class="gf-x" aria-hidden="true">(.*?)</div>', self.h).group(1)
        n, hidden = axis.count("<span"), axis.count('class="gf-x2"')
        self.assertGreater(n, 3)
        self.assertEqual(hidden, n // 2)
        self.assertIn(".gf-x .gf-x2{display:none}", graf.CSS)

    def test_one_sentence_says_from_when_to_when_and_how_much(self):
        cap = re.search(r'<p class="gf-cap">(.*?)</p>', self.h).group(1)
        self.assertIn("30 Oct 2026 → 8 Dec 2026", cap)
        self.assertRegex(cap, r"\$[0-9.]+ → \$[0-9.]+ <span class=\"gf-(pos|neg)\">\([+-]\d")
        label = re.search(r'role="img" aria-label="([^"]+)"', self.h).group(1)
        self.assertTrue(label.startswith("WIF 30 Oct 2026"))      # the picture has the same sentence as its name

    def test_intraday_axis_shows_hours_and_says_utc(self):
        h = graf.html("t2", [{"kind": "candles", "data": candles(96, 900)}], None, "en")
        axis = re.search(r'<div class="gf-x" aria-hidden="true">(.*?)</div>', h).group(1)
        self.assertTrue(re.findall(r">(\d\d:\d\d)</span>", axis))
        self.assertIn("Time (UTC)", head(h))
        self.assertRegex(rows(h)[0][1][0], r"^\d{1,2} Dec \d\d:\d\d$")

    def test_tiny_prices_keep_enough_decimals_to_tell_ticks_apart(self):
        h = graf.html("t3", [{"kind": "candles", "data": candles(40, p=0.0000123)}], None, "en")
        labs = re.findall(r'<span class="gf-y" style="top:[0-9.]+%">([^<]+)</span>', h)
        self.assertGreaterEqual(len(labs), 3)
        self.assertEqual(len(set(labs)), len(labs))
        self.assertTrue(all(lab.startswith("$0.0000") for lab in labs), labs)

    def test_gutter_is_as_wide_as_the_longest_label(self):
        labs = re.findall(r'<span class="gf-y[^"]*" style="top:[0-9.]+%">([^<]+)</span>', self.h)
        n = int(re.search(r'padding-right:calc\((\d+)ch \+ 10px\)', self.h).group(1))
        self.assertGreaterEqual(n, max(len(x) for x in labs))


class Tabs(unittest.TestCase):
    def setUp(self):
        self.series = [{"kind": "candles", "data": candles(90 * 24, 3600)}]
        self.h = graf.html("tok", self.series, {"ranges": (1, 7, 30, 90)}, "en")

    def test_four_range_tabs_each_with_its_own_complete_picture(self):
        v = views(self.h)
        self.assertEqual(list(v), ["1d", "7d", "30d", "90d"])
        self.assertEqual(re.findall(r'<label for="gf-tok-\d">([^<]+)</label>', self.h), ["1D", "7D", "30D", "90D"])
        for key, body in v.items():
            self.assertIn("<svg", body, key)
            self.assertIn('class="gf-cb', body, key)
            self.assertIn("<tbody><tr data-x=", body, key)
            self.assertIn('class="gf-y"', body, key)
            self.assertIn('class="gf-x"', body, key)
        self.assertEqual(shape(self.h).errors, [])

    def test_tabs_are_radio_buttons_so_keyboard_and_no_javascript_work(self):
        radios = re.findall(r'<input class="gf-r" type="radio" name="gf-tok" id="(gf-tok-\d)" aria-label="([^"]+)"( checked)?>',
                            self.h)
        self.assertEqual([r[0] for r in radios], ["gf-tok-%d" % i for i in range(4)])
        self.assertEqual([r[1] for r in radios], ["Period: last day", "Period: last 7 days", "Period: last 30 days",
                                                  "Period: last 90 days"])
        self.assertEqual([bool(r[2]) for r in radios], [True, False, False, False])      # exactly one is on
        self.assertNotIn("disabled", self.h)
        self.assertNotIn("tabindex", self.h)          # nothing takes the radios out of the tab order
        fors = re.findall(r'<label for="([^"]+)"', self.h)
        self.assertEqual(fors, [r[0] for r in radios])
        # the radios come before the pills and the views, as siblings: the CSS switch depends on that order
        self.assertLess(self.h.index('class="gf-r"'), self.h.index('class="gf-tabs"'))
        self.assertLess(self.h.index('class="gf-tabs"'), self.h.index('class="gf-vs"'))
        self.assertNotIn("<script", self.h)

    def test_css_shows_the_checked_view_and_marks_focus(self):
        css = graf.CSS
        self.assertIn(".gf-v{display:none}", css)
        for i in range(1, graf.MAX_TABS + 1):
            self.assertIn(".gf-r:nth-of-type(%d):checked~.gf-vs>.gf-v:nth-child(%d){display:block}" % (i, i), css)
            self.assertIn(".gf-r:nth-of-type(%d):checked~.gf-tabs>label:nth-child(%d){" % (i, i), css)
            self.assertIn(".gf-r:nth-of-type(%d):focus-visible~.gf-tabs>label:nth-child(%d){outline:" % (i, i), css)
        self.assertIn(".gf-vs>.gf-v:only-child{display:block}", css)
        # the radio stays focusable: it is moved out of sight, never display:none or visibility:hidden
        rule = re.search(r"\.gf input\.gf-r\{([^}]*)\}", css).group(1)
        self.assertIn("opacity:0", rule)
        self.assertNotIn("display:none", rule)
        self.assertNotIn("visibility", rule)

    def test_default_tab(self):
        h = graf.html("tok", self.series, {"ranges": (1, 7, 30, 90), "default": "30d"}, "en")
        on = re.findall(r'id="(gf-tok-\d)" aria-label="[^"]+" checked>', h)
        self.assertEqual(on, ["gf-tok-2"])
        h = graf.html("tok", self.series, {"ranges": (1, 7, 30, 90), "default": "nope"}, "en")
        self.assertEqual(re.findall(r'id="(gf-tok-\d)" aria-label="[^"]+" checked>', h), ["gf-tok-0"])

    def test_a_range_shows_only_its_days_counted_from_the_newest_point(self):
        v = views(self.h)
        self.assertEqual(len(rows(v["1d"])), 24)
        self.assertTrue(rows(v["1d"])[0][1][0].startswith("7 Dec 01:00"))
        self.assertTrue(rows(v["1d"])[-1][1][0].startswith("8 Dec 00:00"))
        self.assertLessEqual(len(rows(v["90d"])), graf.MAX_SLOTS + 1)
        self.assertEqual(rows(v["90d"])[-1][1][0], "8 Dec 2026")

    def test_now_moves_the_window(self):
        h = graf.html("tok", self.series, {"ranges": (30,), "now": NOW + 25 * DAY}, "en")
        self.assertTrue(rows(h)[0][1][0].startswith("3 Dec"))       # only the last five days are inside
        self.assertEqual(rows(h)[-1][1][0], "8 Dec 00:00")
        # candles that stopped three days ago: no "1D" tab, and "7D" holds the four days that are inside
        stale = graf.html("tok", self.series, {"ranges": (1, 7, 30), "now": NOW + 3 * DAY}, "en")
        self.assertEqual(list(views(stale)), ["7d", "30d"])
        self.assertTrue(rows(views(stale)["7d"])[0][1][0].startswith("4 Dec"))

    def test_now_earlier_than_the_newest_point_hides_nothing(self):
        want = graf.html("tok", self.series, {"ranges": (1, 7)}, "en")
        for now in (NOW - 10 * DAY, 1, 0, None, "x", -5):
            self.assertEqual(graf.html("tok", self.series, {"ranges": (1, 7), "now": now}, "en"), want, now)

    def test_a_range_without_enough_points_is_left_out(self):
        daily = [{"kind": "candles", "data": candles(60)}]
        h = graf.html("d", daily, {"ranges": (1, 7, 30, 90)}, "en")
        self.assertEqual(list(views(h)), ["7d", "30d", "90d"])        # one day of daily candles is one candle

    def test_a_range_that_adds_nothing_is_left_out_whatever_the_order(self):
        young = [{"kind": "candles", "data": candles(10)}]              # a ten-day-old token
        for order in ((1, 7, 30, 90), (90, 30, 7, 1), (30, 90, 7)):
            h = graf.html("y", young, {"ranges": order}, "en")
            self.assertEqual(sorted(views(h)), ["30d", "7d"], order)    # "90D" would repeat "30D"

    def test_one_view_has_no_tabs_at_all(self):
        h = graf.html("one", [{"kind": "candles", "data": candles(10)}], {"ranges": (7,)}, "en")
        self.assertNotIn("<input", h)
        self.assertNotIn("gf-tabs", h)
        self.assertEqual(list(views(h)), ["7d"])

    def test_named_tabs_for_the_market_page_each_with_its_own_series_and_note(self):
        days = [NOW - (29 - i) * DAY for i in range(30)]
        h = graf.html("mk", None, {"tabs": [
            {"key": "dex", "label": "Solana volume", "series": [{"kind": "bars", "name": "DEX volume",
                                                                 "data": [(d, 1e9 + i * 1e7) for i, d in enumerate(days)]}],
             "note": "Daily volume."},
            {"key": "funding", "label": "Funding", "series": [{"kind": "line", "name": "Funding", "fmt": "pct",
                                                               "data": [(d, 0.0001 * (i - 15)) for i, d in enumerate(days)]}]},
            {"key": "empty", "label": "Nothing", "series": []},
        ], "tabs_label": "Chart"}, "en")
        v = views(h)
        self.assertEqual(list(v), ["dex", "funding"])                   # a tab without data is not offered
        self.assertEqual(re.findall(r'<label for="gf-mk-\d">([^<]+)</label>', h), ["Solana volume", "Funding"])
        self.assertIn('aria-label="Chart: Solana volume"', h)
        self.assertIn('<p class="gf-note">Daily volume.</p>', v["dex"])
        self.assertNotIn("gf-note", v["funding"])
        self.assertIn('class="gf-b gf-c1"', v["dex"])
        self.assertIn('class="gf-l gf-c1"', v["funding"])
        self.assertIn("$1.0B", "".join(re.findall(r'class="gf-y"[^>]*>([^<]+)<', v["dex"])))
        self.assertIn('class="gf-z"', v["funding"])                      # a zero line when the values cross zero
        self.assertNotIn('class="gf-z"', v["dex"])

    def test_at_most_eight_tabs(self):
        tabs = [{"key": "k%d" % i, "label": "L%d" % i, "series": [{"kind": "line", "data": closes(5)}]} for i in range(12)]
        h = graf.html("many", None, {"tabs": tabs}, "en")
        self.assertEqual(len(views(h)), graf.MAX_TABS)


class Band(unittest.TestCase):
    def test_absent_when_not_given(self):
        h = graf.html("b0", [{"kind": "candles", "data": candles(40)}], None, "en")
        self.assertNotIn("gf-bf", h)
        self.assertNotIn("gf-be", h)
        self.assertNotIn("Range", h)

    def test_constant_band_is_drawn_and_named_with_its_bounds(self):
        h = graf.html("b1", [{"kind": "candles", "data": candles(40)}, {"kind": "band", "data": (1.1, 1.3)}], None, "en")
        self.assertEqual(h.count('class="gf-bf"'), 1)
        fill = re.search(r'class="gf-bf" d="M([0-9.]+) ([0-9.]+)H([0-9.]+)V([0-9.]+)H', h)
        x1, top, x2, bot = (float(x) for x in fill.groups())
        self.assertLess(x1, 1.0)
        self.assertGreater(x2, 99.0)                # the whole width
        self.assertLess(top, bot)
        self.assertEqual(h.count("M", h.index('class="gf-be"'), h.index("/>", h.index('class="gf-be"'))), 2)   # two edges
        self.assertIn("Range $1.10 – $1.30", h)      # in the legend
        self.assertNotIn("Range", head(h))            # a constant band needs no table column

    def test_band_list_holds_until_the_next_row_and_ends_on_a_gap(self):
        c = candles(40)
        t = [r[0] for r in c]
        band = [(t[5], 1.0, 1.1), (t[15], None, None), (t[25], 1.2, 1.35, t[30])]
        h = graf.html("b2", [{"kind": "candles", "data": c}, {"kind": "band", "data": band}], None, "en")
        fill = re.search(r'class="gf-bf" d="([^"]+)"', h).group(1)
        self.assertEqual(fill.count("Z"), 2)                           # two separate rectangles
        cells = {r[1][0]: r[1][5] for r in rows(h)}                    # date -> the band column
        self.assertEqual(head(h)[5], "Range")
        day = lambda ts: graf._when(ts, "day", "en")  # noqa: E731
        self.assertEqual(cells[day(t[4])], "")
        self.assertEqual(cells[day(t[5])], "$1.00 – $1.10")
        self.assertEqual(cells[day(t[14])], "$1.00 – $1.10")
        self.assertEqual(cells[day(t[15])], "")                        # the gap row ended it
        self.assertEqual(cells[day(t[25])], "$1.20 – $1.35")
        self.assertEqual(cells[day(t[29])], "$1.20 – $1.35")
        self.assertEqual(cells[day(t[30])], "")                        # its own end
        self.assertRegex(h, r"<span><i class=\"gf-k gf-kr\"></i>Range</span>")     # two bounds: no single number
        self.assertIn('data-f="t"', h)                                 # in the table, not in the tooltip

    def test_band_that_began_before_the_range_window_still_covers_it(self):
        c = candles(60)
        h = graf.html("b3", [{"kind": "candles", "data": c}, {"kind": "band", "data": [(c[0][0], 1.5, 1.8)]}],
                      {"ranges": (7, 30)}, "en")
        self.assertEqual(sorted(views(h)), ["30d", "7d"])
        for key, body in views(h).items():
            self.assertIn("gf-bf", body, key)

    def test_far_band_does_not_squeeze_the_price_into_a_corner(self):
        c = candles(40)
        lo, hi = min(r[3] for r in c), max(r[2] for r in c)
        plain = graf.html("b4", [{"kind": "candles", "data": c}], None, "en")
        far = graf.html("b4", [{"kind": "candles", "data": c}, {"kind": "band", "data": (hi * 0.9, hi * 40)}], None, "en")

        def span(h):       # share of the panel height the candles cover
            ys = [float(y) for y in re.findall(r"M[0-9.]+ ([0-9.]+)V([0-9.]+)", re.search(r'class="gf-w gf-up" d="([^"]+)"', h).group(1))
                  for y in y]
            return max(ys) - min(ys)
        self.assertGreater(span(far), 0.5 * span(plain))
        self.assertGreater(span(far), 35.0)
        self.assertIn("gf-bf", far)                                   # the band is still there, cut at the top
        top = float(re.search(r'class="gf-bf" d="M[0-9.]+ ([0-9.\-]+)H', far).group(1))
        self.assertEqual(top, 0.0)
        self.assertTrue(lo > 0)

    def test_band_wholly_outside_the_axis_is_not_drawn_but_never_breaks_the_chart(self):
        c = candles(40)
        hi = max(r[2] for r in c)
        h = graf.html("b5", [{"kind": "candles", "data": c}, {"kind": "band", "data": (hi * 50, hi * 60)}], None, "en")
        self.assertNotIn("gf-bf", h)
        self.assertIn("gf-cb", h)
        self.assertEqual(shape(h).errors, [])

    def test_bad_band_data_is_ignored(self):
        for bad in (None, [], "abc", (1,), [("x", 1, 2)], [(NOW, "a", "b")], {"a": 1}, 7):
            h = graf.html("b6", [{"kind": "candles", "data": candles(20)}, {"kind": "band", "data": bad}], None, "en")
            self.assertIn("gf-cb", h, bad)
            self.assertNotIn("gf-bf", h, bad)


class Markers(unittest.TestCase):
    def setUp(self):
        self.c = candles(40)
        self.t = [r[0] for r in self.c]

    def chart(self, marks, lang="en", cid="m"):
        return graf.html(cid, [{"kind": "candles", "data": self.c}, {"kind": "markers", "data": marks}], None, lang)

    def test_no_markers_no_lane(self):
        h = graf.html("m", [{"kind": "candles", "data": self.c}], None, "en")
        self.assertNotIn("gf-ml", h)
        self.assertNotIn("gf-mk", h)
        self.assertNotIn("Tracked wallet", h)
        self.assertEqual(self.chart([]).count("gf-ml"), 0)

    def test_buys_in_one_candle_are_added_up_and_only_the_number_is_shown(self):
        t = self.t
        h = self.chart([(t[10] + 60, "buy", 2, WALLET), (t[10] + 3600, "buy", 3, "whale"), (t[20], "buy", 1, None),
                        (t[30] + 100, "sell", 4, WALLET)])
        self.assertEqual(h.count('class="gf-mk gf-g-buy"'), 2)
        self.assertEqual(h.count('class="gf-mk gf-g-sell"'), 1)
        self.assertEqual(h.count('<div class="gf-ml">'), 2)          # one lane for buys, one for sells
        self.assertIn('<b class="gf-mn"', h)
        hd = head(h)
        self.assertEqual(hd[-3:-1], ["Tracked wallet buys", "Tracked wallet sells"])
        by = {r[1][0]: r[1] for r in rows(h)}
        day = lambda ts: graf._when(ts, "day", "en")  # noqa: E731
        self.assertEqual(by[day(t[10])][hd.index("Tracked wallet buys")], "5")
        self.assertEqual(by[day(t[20])][hd.index("Tracked wallet buys")], "1")
        self.assertEqual(by[day(t[30])][hd.index("Tracked wallet sells")], "4")
        self.assertEqual(by[day(t[11])][hd.index("Tracked wallet buys")], "")
        self.assertNotIn("whale", h)                 # a wallet marker never carries a label
        self.assertNotIn(WALLET, h)
        self.assertIsNone(BASE58.search(h))

    def test_marker_sits_over_its_candle(self):
        t = self.t
        h = self.chart([(t[10] + 60, "buy", 1, "")])
        left = float(re.search(r'class="gf-mk gf-g-buy" style="left:([0-9.]+)%"', h).group(1))
        x = [r[0] for r in rows(h)]
        self.assertAlmostEqual(left, x[10], places=2)

    def test_a_call_keeps_a_public_handle_but_never_an_address(self):
        t = self.t
        h = self.chart([(t[5], "call", 1, "@ansem"), (t[5] + 10, "call", 1, "@second"), (t[8], "call", 1, WALLET),
                        (t[9], "call", 1, "by " + WALLET + " and " + EVM), (t[12], "call", 1, "<b>x</b>")])
        hd = head(h)
        i = hd.index("First influencer calls")
        by = {r[1][0]: r[1][i] for r in rows(h)}
        day = lambda ts: graf._when(ts, "day", "en")  # noqa: E731
        self.assertEqual(by[day(t[5])], "2 · @ansem, @second")
        self.assertEqual(by[day(t[8])], "1")
        self.assertEqual(by[day(t[9])], "1 · by and")
        self.assertEqual(by[day(t[12])], "1 · &lt;b&gt;x&lt;/b&gt;")
        self.assertNotIn(WALLET, h)
        self.assertNotIn(EVM, h)
        self.assertIsNone(BASE58.search(h))
        self.assertEqual(h.count('class="gf-mk gf-g-call"'), 4)
        self.assertIn('class="gf-mg"', h)            # a thin guide from the call down to its candle

    def test_more_than_three_handles_are_counted_not_listed(self):
        marks = [(self.t[5] + i, "call", 1, "@h%d" % i) for i in range(6)]
        h = self.chart(marks)
        self.assertIn("6 · @h0, @h1, @h2, +3", h)
        self.assertNotIn("@h3", h)

    def test_unknown_kinds_bad_rows_and_markers_outside_the_chart_are_dropped(self):
        t = self.t
        h = self.chart([(t[5], "whale", 3, "x"), (t[5], "buy", 0, ""), (t[5], "buy", -2, ""), ("x", "buy", 1, ""),
                        (t[0] - 30 * DAY, "buy", 1, ""), (t[-1] + 30 * DAY, "buy", 1, ""), None, 5, (t[6],)])
        self.assertNotIn("gf-mk", h)
        self.assertIn("gf-cb", h)

    def test_no_address_anywhere_even_when_every_text_field_carries_one(self):
        marks = [(self.t[i], k, 2, WALLET) for i, k in ((3, "call"), (4, "buy"), (5, "sell"))]
        h = graf.html(WALLET, [{"kind": "candles", "data": self.c, "name": WALLET},
                               {"kind": "line", "data": closes(40), "name": "x " + WALLET},
                               {"kind": "band", "data": (1, 2), "name": WALLET},
                               {"kind": "markers", "data": marks}],
                      {"title": "Token " + WALLET, "note": WALLET, "ranges": (7, 30), "tabs_label": WALLET}, "en")
        self.assertTrue(h)
        self.assertNotIn(WALLET, h)
        self.assertIsNone(BASE58.search(h), BASE58.search(h))
        self.assertRegex(h, r'<figure class="gf" id="gf-g[0-9a-f]{8}">')       # the id is a short hash, not the mint
        self.assertIn("Token", h)

    def test_the_whole_demo_and_the_assets_have_no_address_like_string(self):
        for lang in ("en", "hr"):
            self.assertIsNone(BASE58.search(graf.demo(lang)))
        self.assertIsNone(BASE58.search(graf.assets()))

    def test_count_is_printed_only_where_the_next_marker_leaves_room(self):
        t = self.t
        h = self.chart([(t[10], "buy", 3, ""), (t[11], "buy", 2, ""), (t[30], "buy", 4, "")])
        counts = re.findall(r'<b class="gf-mn" style="left:[0-9.]+%">(\d+)</b>', h)
        self.assertEqual(counts, ["2", "4"])           # the first one would run into its neighbour


class Events(unittest.TestCase):
    """28.12.: numbered events of a line (the pages of the projects) and the four options they came with."""
    def chart(self, events, n=366, opts=None, lang="hr"):
        return graf.html("e", [{"kind": "candles", "name": "Cijena", "fmt": "cijena", "data": closes(n)}, {"kind": "events", "data": events}],
                         {"points": 400, "caption": False, **(opts or {})}, lang)

    def dan(self, n):
        return NOW - n * DAY

    def test_a_number_a_hairline_and_a_dot_on_the_line(self):
        h = self.chart([(self.dan(100), 1, "Hak"), (self.dan(10) + 7200, 2, "Sud")])
        x = re.findall(r'<b class="gf-ev" style="left:([\d.]+)%">(\d+)</b>', h)
        self.assertEqual([n for _x, n in x], ["1", "2"])
        crte = re.search(r'<path class="gf-eg" d="([^"]*)"', h).group(1)
        self.assertEqual(re.findall(r"M([\d.]+) 0\.0V[\d.]+", crte), [a for a, _n in x])           # straight under its number
        red = {r[1]: r[0] for r in re.findall(r"<tr data-x=([\d.]+) data-y=[\d.]+><th>([^<]*)", h)}
        self.assertEqual([red["30. 8. 2026."], red["28. 11. 2026."]], [a for a, _n in x])           # at its own day, an hour inside it too
        tocke = re.search(r'<path class="gf-p gf-c1" d="([^"]*)"', h).group(1)
        self.assertEqual(tocke.count("M"), 2)
        self.assertIn("<td>1 · Hak", h)
        self.assertIn("Događaj</th>", h)
        self.assertNotIn("gf-lg", h)                                                               # one line needs no legend

    def test_neighbours_go_into_rows_and_never_cover_each_other(self):
        h = self.chart([(self.dan(d), i, "") for i, d in enumerate((200, 199, 160, 158, 157, 20), 1)])
        redovi = [[(float(x), n) for x, n in re.findall(r'left:([\d.]+)%">(\d+)', r)] for r in re.findall(r'<div class="gf-el"[^>]*>(.*?)</div>', h)]
        self.assertEqual([[n for _x, n in r] for r in redovi], [["1", "3", "6"], ["2", "4"], ["5"]])
        for r in redovi:
            for (a, _), (b, _) in zip(r, r[1:]):
                self.assertGreaterEqual(b - a, graf.EVENT_GAP)
        self.assertEqual(re.findall(r"--n:(\d)", h), ["2", "1", "0"])                              # how many rows the hairline crosses
        for dana, redova in ((25, 2), (31, 1)):                                                    # 18 and 23 px on a small phone, a number takes 21
            self.assertEqual(self.chart([(self.dan(100), 1, ""), (self.dan(100 - dana), 2, "")]).count('class="gf-el"'), redova, dana)

    def test_events_of_one_day_and_outside_the_chart(self):
        h = self.chart([(self.dan(5), 1, "Prvi"), (self.dan(5), 2, "Drugi"), (self.dan(500), 3, "Prije"), (NOW + 2 * DAY, 4, "Poslije"), ("x", 5), (self.dan(3), None), None])
        self.assertEqual(re.findall(r'class="gf-ev"[^>]*>(\d+)', h), ["1", "2"])
        self.assertIn("<td>1 · Prvi; 2 · Drugi", h)
        for w in ("Prije", "Poslije"):
            self.assertNotIn(w, h)
        prazno = self.chart([])
        self.assertNotIn("gf-e" + "l", prazno)
        self.assertNotIn("Događaj", prazno)

    def test_no_address_through_a_label(self):
        self.assertIsNone(BASE58.search(re.sub(r"<[^>]+>", " ", self.chart([(self.dan(9), 1, "Lopov " + WALLET), (self.dan(3), 2, EVM)]))))

    def test_every_day_stays_when_the_page_asks_for_it(self):
        self.assertEqual(self.chart([]).count("<tr data-x="), 366)
        self.assertLessEqual(self.chart([], opts={"points": None}).count("<tr data-x="), graf.MAX_SLOTS)

    def test_the_page_s_own_words_around_the_table(self):
        h = self.chart([], opts={"under": "<p>ISPOD</p>", "table": ("Prikaži brojke", "<ul><li>IZNAD</ul>")})
        self.assertNotIn('class="gf-cap"', h)
        self.assertEqual(sorted((h.index(w), w) for w in ("ISPOD", "<summary>Prikaži brojke</summary>", "IZNAD", "<thead>")),
                         [(h.index(w), w) for w in ("ISPOD", "<summary>Prikaži brojke</summary>", "IZNAD", "<thead>")])
        self.assertIn("aria-label=\"8. 12. 2025. → 8. 12. 2026.", h)                               # a screen reader still gets the sentence

    def test_the_price_as_the_page_writes_it(self):
        for v, hr, en in ((69.22, "69,22 $", "$69.22"), (0.151605, "0,1516 $", "$0.1516"), (1577.64, "1.577,64 $", "$1,577.64")):
            self.assertEqual((graf.fmt(v, "cijena", "hr").replace("\u00a0", " "), graf.fmt(v, "cijena", "en")), (hr, en))
        self.assertEqual((graf.fmt(60, "cijena", "hr", 20).replace("\u00a0", " "), graf.fmt(None, "cijena", "hr")), ("60 $", ""))

    def test_a_finger_beside_a_number_still_means_its_event(self):
        self.assertEqual((graf.JS.count("e.clientX"), graf.assets(events=True).count(graf.EVENTS_X)), (1, 1))
        if not shutil.which("node"):
            return
        kod = ("const red={children:[100,125].map(x=>({getBoundingClientRect:()=>({left:x-10.5,width:21})}))},"
               "x=(cx,l)=>{const e={clientX:cx,target:{closest:()=>l}};return " + graf.EVENTS_X + "};"
               "console.log([100,91,110,115,146,147,60].map(c=>x(c,red)).join(),x(110,null))")
        r = subprocess.run(["node", "-e", kod], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.split(), ["100,100,100,125,125,147,60", "110"], r.stderr[:300])       # under the plot, or too far: the day itself

    def test_a_page_without_events_gets_the_same_bytes_as_before(self):
        """The public pages share this chart: the style of the numbers comes only to a page that asks for it."""
        self.assertNotIn("gf-ev", graf.assets())
        self.assertEqual(graf.assets(events=True).replace(graf.EVENTS_CSS, "").replace(graf.EVENTS_X, "e.clientX"), graf.assets())
        import hashlib
        self.assertEqual(hashlib.sha256((graf.demo("hr") + graf.demo("en", True) + graf.assets()).encode()).hexdigest(),
                         "18d257d602a0b2b577612246e269dde735994706d894f21c8f2eb38ca009f491")        # recorded on 8359921, before the events


class LineFallback(unittest.TestCase):
    def test_candles_when_open_high_low_exist(self):
        h = graf.html("c", [{"kind": "candles", "data": candles(30, vol=False)}], None, "en")
        self.assertIn('class="gf-w gf-up"', h)
        self.assertIn('class="gf-cb gf-up"', h)
        self.assertIn('class="gf-cb gf-dn"', h)
        self.assertNotIn('class="gf-l ', h)
        self.assertEqual(head(h), ["Date", "Open", "High", "Low", "Close"])
        self.assertEqual(len(rows(h)), 30)
        # one wick and one body per candle
        marks = "".join(re.findall(r'class="gf-cb gf-(?:up|dn)" d="([^"]+)"', h))
        self.assertEqual(marks.count("Z"), 30)

    def test_a_line_when_only_closes_exist(self):
        for data in (closes(30), [(t, None, None, None, c) for t, c in closes(30)], [{"ts": t, "c": c} for t, c in closes(30)]):
            h = graf.html("c", [{"kind": "candles", "data": data, "name": "WIF"}], None, "en")
            self.assertIn('class="gf-l gf-c1"', h)
            self.assertNotIn("gf-cb", h)
            self.assertNotIn("gf-w ", h)
            self.assertEqual(head(h), ["Date", "WIF"])
            self.assertEqual(len(rows(h)), 30)
            self.assertIn('class="gf-e gf-c1"', h)           # the end of the line is marked
            self.assertNotIn("closed higher", h)

    def test_rows_without_open_high_low_among_candles_become_flat_candles(self):
        data = candles(20, vol=False)
        data[5] = (data[5][0], None, None, None, data[5][4])
        h = graf.html("c", [{"kind": "candles", "data": data}], None, "en")
        self.assertIn("gf-cb", h)
        r = rows(h)[5][1]
        self.assertEqual(r[1], r[2])
        self.assertEqual(r[2], r[3])
        self.assertEqual(r[3], r[4])

    def test_a_row_with_its_high_under_its_close_is_repaired_not_dropped(self):
        t = NOW - DAY
        h = graf.html("c", [{"kind": "candles", "data": [(t, 1.0, 1.05, 0.9, 1.2), (NOW, 1.2, 1.3, 1.1, 1.25)]}], None, "en")
        self.assertEqual(rows(h)[0][1][1:], ["$1.00", "$1.20", "$0.9000", "$1.20"])

    def test_volume_from_the_candle_rows_goes_under_the_plot(self):
        h = graf.html("c", [{"kind": "candles", "data": candles(30)}], None, "en")
        self.assertIn('<div class="gf-s">', h)
        self.assertIn('<span class="gf-pn">Volume</span>', h)
        self.assertIn('class="gf-b gf-c0"', h)                  # context: neutral ink
        self.assertEqual(head(h)[-1], "Volume")
        self.assertEqual(rows(h)[0][1][-1], "$1.0k")
        no = graf.html("c", [{"kind": "candles", "data": candles(30, vol=False)}], None, "en")
        self.assertNotIn('<div class="gf-s">', no)

    def test_an_explicit_bars_series_wins_over_the_volume_in_the_rows(self):
        c = candles(30)
        h = graf.html("c", [{"kind": "candles", "data": c}, {"kind": "bars", "name": "Trades", "fmt": "int",
                                                            "data": [(r[0], 7) for r in c]}], None, "en")
        self.assertEqual(head(h)[-1], "Trades")
        self.assertNotIn("Volume", h)
        self.assertEqual(rows(h)[0][1][-1], "7")


class Merge(unittest.TestCase):
    def test_many_fine_candles_become_fewer_wider_ones_with_true_open_high_low_close_and_summed_volume(self):
        fine = candles(4 * 96, 900)                       # four days of 15-minute candles
        k = graf.Candles({"data": fine}, "en", 1)
        k.bucket(3600)
        self.assertEqual(len(k.rows), 4 * 24 + (0 if fine[0][0] % 3600 == 0 else 1))
        first = [r for r in fine if r[0] // 3600 == fine[0][0] // 3600]
        ts, o, h, lo, c, v = k.rows[0]
        self.assertEqual(ts, fine[0][0] // 3600 * 3600)
        self.assertEqual(o, first[0][1])
        self.assertEqual(h, max(r[2] for r in first))
        self.assertEqual(lo, min(r[3] for r in first))
        self.assertEqual(c, first[-1][4])
        self.assertAlmostEqual(v, sum(r[5] for r in first))

    def test_a_view_never_has_more_points_than_fit(self):
        fine = candles(90 * 96, 900)
        h = graf.html("big", [{"kind": "candles", "data": fine}], {"ranges": (1, 7, 30, 90)}, "en")
        v = views(h)
        self.assertEqual(len(rows(v["1d"])), 96)                # 15-minute candles as stored
        for key in ("7d", "30d", "90d"):
            self.assertLessEqual(len(rows(v[key])), graf.MAX_SLOTS + 1, key)
            self.assertGreaterEqual(len(rows(v[key])), 60, key)
        # merged candles start on round times: 2-hour, 8-hour, daily
        self.assertRegex(rows(v["7d"])[3][1][0], r"\d\d:00$")
        self.assertEqual(int(rows(v["7d"])[3][1][0][-5:-3]) % 2, 0)
        self.assertEqual(int(rows(v["30d"])[3][1][0][-5:-3]) % 8, 0)
        self.assertRegex(rows(v["90d"])[3][1][0], r"^\d{1,2} \w{3} 2026$")

    def test_a_series_is_read_once_however_many_tabs_show_it(self):
        fine = candles(30 * 96, 900)
        series = [{"kind": "candles", "data": fine}, {"kind": "band", "data": [(fine[0][0], 1.0, 1.2)]},
                  {"kind": "markers", "data": [(fine[-5][0], "buy", 2, "")]}]
        calls = []
        orig = graf._Kind.__init__

        def counting(self, s, lang, slot, cache=None):
            real = self.load
            self.load = lambda data: (calls.append(type(self).__name__), real(data))[1]
            orig(self, s, lang, slot, cache)
            del self.load
        graf._Kind.__init__ = counting
        try:
            h = graf.html("once", series, {"ranges": (1, 7, 30)}, "en")
        finally:
            graf._Kind.__init__ = orig
        self.assertEqual(sorted(calls), ["Band", "Bars", "Candles", "Markers"])       # three tabs, one read each
        self.assertEqual(list(views(h)), ["1d", "7d", "30d"])
        # and each tab is what it would be if it were the only one
        for days in (1, 7, 30):
            alone = graf.html("once", series, {"ranges": (days,)}, "en")
            self.assertEqual(views(h)["%dd" % days].split("</details>")[0], views(alone)["%dd" % days].split("</details>")[0])

    def test_volume_stays_aligned_with_its_merged_candle(self):
        fine = candles(10 * 96, 900)
        h = graf.html("al", [{"kind": "candles", "data": fine}], None, "en")
        r = rows(h)
        self.assertTrue(all(cells[-1] for _x, cells in r))         # every merged candle has its volume
        self.assertEqual(len(head(h)), 6)

    def test_bars_are_summed_lines_keep_the_last_value_unless_told(self):
        pts = [(NOW - (399 - i) * 3600, float(i)) for i in range(400)]
        for kind, agg, want in (("bars", None, "sum"), ("line", None, "last"), ("line", "mean", "mean"), ("bars", "last", "last")):
            s = {"kind": kind, "data": pts}
            if agg:
                s["agg"] = agg
            k = graf.KINDS[kind](s, "en", 1)
            k.bucket(DAY)
            vals = [v for t, v in pts if t // DAY == k.rows[1][0] // DAY]
            exp = {"sum": sum(vals), "last": vals[-1], "mean": sum(vals) / len(vals)}[want]
            self.assertAlmostEqual(k.rows[1][1], exp, msg="%s %s" % (kind, agg))


class Languages(unittest.TestCase):
    def series(self):
        c = candles(40)
        return [{"kind": "candles", "data": c}, {"kind": "band", "data": [(c[3][0], 1.0, 2.0), (c[20][0], 2.0, 3.0)]},
                {"kind": "markers", "data": [(c[22][0], "call", 1, "@a"), (c[27][0], "buy", 2, ""), (c[31][0], "sell", 1, "")]}]

    def test_english(self):
        h = graf.html("l", self.series(), {"ranges": (7, 30)}, "en")
        self.assertEqual(head(views(h)["30d"]), ["Date", "Open", "High", "Low", "Close", "Range", "First influencer calls",
                                                 "Tracked wallet buys", "Tracked wallet sells", "Volume"])
        for text in ("7D", "30D", "Period: last 7 days", "Show the numbers as a table", "Price: closed higher", "closed lower",
                     "First influencer calls", "Tracked wallet buys", "Tracked wallet sells",
                     "Chart. The left and right arrow keys read it point by point."):
            self.assertIn(text, h)
        self.assertRegex(h, r"\$\d\.\d\d")

    def test_croatian(self):
        h = graf.html("l", self.series(), {"ranges": (7, 30)}, "hr")
        self.assertEqual(head(views(h)["30d"]), ["Datum", "Otvaranje", "Vrh", "Dno", "Zatvaranje", "Raspon",
                                                 "Prvi pozivi influencera", "Kupnje praćenih novčanika",
                                                 "Prodaje praćenih novčanika", "Promet"])
        for text in ("7 d", "30 d", "Razdoblje: zadnjih 7 dana", "Prikaži brojke kao tablicu", "Cijena: zatvorila više",
                     "zatvorila niže", "Graf. Strelicama lijevo i desno čitaš točku po točku."):
            self.assertIn(text, h)
        for text in ("Open", "Close", "Volume", "Range", "Tracked", "Period", "Show the", "closed"):
            self.assertNotIn(text, h)
        self.assertRegex(h, r"\$\d,\d\d")                     # decimal comma
        self.assertNotRegex(h, r"\$\d\.\d\d")
        self.assertRegex(rows(views(h)["30d"])[0][1][0], r"^\d{1,2}\. \d{1,2}\. 2026\.$")
        self.assertNotIn("—", h)

    def test_same_structure_in_both_languages(self):
        en, hr = (graf.html("l", self.series(), {"ranges": (7, 30)}, lang) for lang in ("en", "hr"))
        strip = lambda h: re.sub(r">[^<]+<", "><", re.sub(r'aria-label="[^"]*"|data-kb="[^"]*"|padding-right:calc\(\d+ch', "", h))  # noqa: E731
        self.assertEqual(strip(en), strip(hr))

    def test_unknown_language_falls_back_to_english(self):
        h = graf.html("l", self.series(), None, "de")
        self.assertIn("Show the numbers as a table", h)

    def test_names_of_the_app_are_kept(self):
        t = graf.T["hr"]
        self.assertIn("novčanika", t["buy"])               # "Novčanici", never "walleti"
        self.assertIn("influencera", t["call"])            # "Influenceri"
        self.assertIn("Raspon", t["band"])

    def test_number_formats(self):
        f = graf.fmt
        self.assertEqual(f(1234.5, "price", "en"), "$1,234.50")
        self.assertEqual(f(1234.5, "price", "hr"), "$1.234,50")
        self.assertEqual(f(0.5, "price", "en"), "$0.5000")              # under a dollar: four significant digits
        self.assertEqual(f(0.0103, "price", "en"), "$0.01030")
        self.assertEqual(f(0.009514, "price", "hr"), "$0,009514")
        self.assertEqual(f(0.99999, "price", "en"), "$1.00")
        self.assertEqual(f(-0.5, "price", "en"), "-$0.5000")
        self.assertEqual(f(0.00001234, "price", "en"), "$0.00001234")
        self.assertEqual(f(0, "price", "en"), "$0")
        self.assertEqual(f(1.25e9, "usd", "en"), "$1.2B")
        self.assertEqual(f(2.5e6, "usd", "hr"), "$2,5M")
        self.assertEqual(f(999, "usd", "en"), "$999")
        self.assertEqual(f(0.214, "pct", "en"), "21%")
        self.assertEqual(f(0.05, "pct", "hr"), "5,0%")
        self.assertEqual(f(0.0001, "pct", "en"), "0.010%")
        self.assertEqual(f(-0.0001, "pct", "hr"), "\u22120,010%")        # a true minus on the Croatian page
        self.assertEqual(f(-0.0001, "pct", "en"), "-0.010%")
        self.assertEqual(f(0.21, "spct", "en"), "+21%")
        self.assertEqual(f(12345, "int", "hr"), "12.345")
        self.assertEqual(f(54, "num", "en"), "54")
        self.assertEqual(f(None, "price", "en"), "")
        self.assertEqual(f(float("nan"), "price", "en"), "")
        self.assertEqual(f("x", "price", "en"), "")
        # axis labels share the decimals their step needs
        self.assertEqual([f(v, "price", "en", 0.0025) for v in (0.01, 0.0125)], ["$0.0100", "$0.0125"])
        self.assertEqual([f(v, "usd", "en", 0.5e9) for v in (1e9, 1.5e9)], ["$1.0B", "$1.5B"])
        self.assertEqual([f(v, "pct", "en", 0.1) for v in (0.1, 0.2)], ["10%", "20%"])

    def test_ticks_are_round_and_inside(self):
        step, vals = graf.ticks(0.0093, 0.0187)
        self.assertAlmostEqual(step, 0.002)
        self.assertEqual([round(v, 4) for v in vals], [0.01, 0.012, 0.014, 0.016, 0.018])
        step, vals = graf.ticks(0.0093, 0.0208)
        self.assertAlmostEqual(step, 0.0025)
        self.assertEqual([round(v, 4) for v in vals], [0.01, 0.0125, 0.015, 0.0175, 0.02])
        for lo, hi in ((0.0093, 0.0187), (1, 2), (-3, 7), (1e-9, 3e-9), (2e9, 9e9), (0, 100)):
            step, vals = graf.ticks(lo, hi)
            self.assertTrue(3 <= len(vals) <= 7, (lo, hi, vals))
            self.assertTrue(all(lo - step * 1e-6 <= v <= hi + step * 1e-6 for v in vals), (lo, hi, vals))
        self.assertEqual(graf.ticks(5, 5), (0, []))
        step, vals = graf.ticks(-0.02, 0.02)
        self.assertIn(0.0, vals)

    def test_time_ticks_are_round_utc_times(self):
        step, tt = graf.time_ticks(NOW - DAY, NOW)
        self.assertEqual(step, 3 * 3600)
        self.assertTrue(all(t % step == 0 for t in tt))
        self.assertLessEqual(len(tt), 8)
        step, tt = graf.time_ticks(NOW - 300 * DAY, NOW)           # months on a long span
        self.assertGreaterEqual(step, 28 * DAY)
        self.assertTrue(tt)
        import time
        self.assertTrue(all(time.gmtime(t).tm_mday == 1 and time.gmtime(t).tm_hour == 0 for t in tt))
        self.assertLessEqual(len(tt), 8)

    def test_month_labels(self):
        months = [(1772323200 + i * 31 * DAY) // DAY * DAY for i in range(10)]
        import calendar
        months = [calendar.timegm((2026, m, 1, 0, 0, 0)) for m in range(3, 13)]
        for lang, first, row in (("en", "May 2026", "Mar 2026"), ("hr", "svi 2026.", "ožu 2026.")):
            h = graf.html("mo", [{"kind": "line", "name": "x", "fmt": "pct", "data": [(m, 0.2) for m in months]}], None, lang)
            axis = re.findall(r'style="left:[0-9.]+%">([^<]+)</span>', re.search(r'<div class="gf-x"[^>]*>(.*?)</div>', h).group(1))
            self.assertEqual(axis[0], first)                    # the year once, then the months alone
            self.assertNotIn("2026", "".join(axis[1:]))
            self.assertEqual(rows(h)[0][1][0], row)
            self.assertEqual(head(h)[0], {"en": "Month", "hr": "Mjesec"}[lang])


class StaticAndFallback(unittest.TestCase):
    def setUp(self):
        c = candles(40)
        self.c = c
        self.h = graf.html("s", [{"kind": "candles", "data": c}, {"kind": "band", "data": (1.5, 2.5)},
                                 {"kind": "markers", "data": [(c[5][0], "buy", 2, "")]}], {"title": "T"}, "en")

    def test_chart_html_has_no_script_and_no_outside_reference(self):
        for h in (self.h, graf.demo("en").split("<style>.gf{")[0]):
            self.assertNotIn("<script", h)
            self.assertNotIn("http", h)
            self.assertNotIn("src=", h)
            self.assertNotIn("href=", h)
            self.assertNotIn("url(", h)
            self.assertNotIn("onclick", h)

    def test_assets_are_one_inline_style_and_one_inline_script_without_fetch(self):
        a = graf.assets()
        self.assertEqual(a.count("<style>"), 1)
        self.assertEqual(a.count("<script>"), 1)
        for bad in ("src=", "http", "//", "fetch(", "XMLHttpRequest", "import(", "import ", "@import", "url(", "eval(",
                    "innerHTML", "document.write", "localStorage", "cookie", "WebSocket", "sendBeacon"):
            self.assertNotIn(bad, a, bad)
        self.assertIn("textContent", graf.JS)             # labels go into the tooltip as text, never as markup

    def test_script_is_a_few_kb(self):
        self.assertLess(len(graf.JS.encode("utf-8")), 4096)
        self.assertLess(len(graf.assets().encode("utf-8")), 16384)

    def test_module_uses_only_the_standard_library_and_reads_nothing(self):
        src = open(os.path.join(HERE, "ui", "graf.py"), encoding="utf-8").read()
        mods = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                mods |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                mods.add((node.module or "").split(".")[0])
        self.assertEqual(mods - {"bisect", "calendar", "math", "re", "statistics", "time", "zlib", "random", "sys"}, set())
        for bad in ("sqlite3", "urllib", "socket", "requests", "open(", "os.environ", "longtailpub", "ltsvg", "potoken",
                    "podaci"):
            self.assertNotIn(bad, src, bad)

    def test_every_point_is_in_the_table_and_the_table_is_reachable_without_script(self):
        self.assertEqual(self.h.count("<details"), 1)
        self.assertIn("<summary>Show the numbers as a table</summary>", self.h)
        self.assertNotIn("<details open", self.h)
        r = rows(self.h)
        self.assertEqual(len(r), 40)
        hd = head(self.h)
        self.assertEqual(len(hd), 7)
        for x, cells in r:
            self.assertEqual(len(cells), len(hd))
            self.assertTrue(0 <= x <= 100)
        self.assertEqual([x for x, _c in r], sorted(x for x, _c in r))
        first = r[0][1]
        self.assertEqual(first[0], "30 Oct 2026")
        self.assertEqual(first[1:5], ["$1.00", "$1.01", "$0.9405", "$0.9500"])
        self.assertEqual(self.h.count('scope="col"'), len(hd))

    def test_table_rows_carry_the_place_of_the_crosshair(self):
        body = self.h.split("<tbody>")[1].split("</tbody>")[0]
        ys = re.findall(r"<tr data-x=[0-9.]+ data-y=([0-9.]+)>", body)
        self.assertEqual(len(ys), 40)
        self.assertTrue(all(0 <= float(y) <= 100 for y in ys))
        # a higher close sits higher on the page
        closes_ = [float(c[4]) for c in self.c]
        i, j = closes_.index(max(closes_)), closes_.index(min(closes_))
        self.assertLess(float(ys[i]), float(ys[j]))

    def test_plot_parts_the_script_needs_are_in_the_static_html_and_hidden(self):
        for part in ('<i class="gf-ch" hidden></i>', '<i class="gf-dot" hidden></i>', '<div class="gf-tip" role="status" hidden></div>'):
            self.assertEqual(self.h.count(part), 1, part)
        self.assertIn(".gf [hidden]{display:none!important}", graf.CSS)

    def test_script_reads_the_table_and_listens_once(self):
        js = graf.JS
        self.assertTrue(js.startswith("(()=>{if(window.gfInit){window.gfInit();return}"))     # a second copy does nothing new
        for part in ("tbody tr", "thead th", "pointermove", "pointerdown", "keydown", "ArrowLeft", "ArrowRight", "Escape",
                     "tabIndex=0", "aria-label"):
            self.assertIn(part, js, part)
        self.assertNotIn("createElementNS", js)          # it draws nothing

    def test_legend_only_with_more_than_one_series(self):
        one = graf.html("solo", [{"kind": "line", "name": "Solo", "data": closes(20)}], None, "en")
        self.assertNotIn('class="gf-lg"', one)
        two = graf.html("pair", [{"kind": "line", "name": "A", "data": closes(20)},
                               {"kind": "line", "name": "B", "data": [(t, v * 2) for t, v in closes(20)]}], None, "en")
        leg = re.search(r'<div class="gf-lg">(.*?)</div>', two).group(1)
        self.assertEqual(re.findall(r"</i>([^<]+)</span>", leg), ["A", "B"])
        self.assertEqual(re.findall(r'class="gf-k gf-kl (gf-c\d)"', leg), ["gf-c1", "gf-c2"])
        full = re.search(r'<div class="gf-lg">(.*?)</div>', self.h).group(1)
        self.assertEqual(re.findall(r"</i>([^<]+)</span>", full),
                         ["Price: closed higher", "closed lower", "Range $1.50 – $2.50", "Tracked wallet buys", "Volume"])

    def test_caller_text_is_escaped(self):
        h = graf.html("x", [{"kind": "line", "name": "<img src=x onerror=alert(1)>", "data": closes(20)},
                            {"kind": "line", "name": "b", "data": closes(20)}],
                      {"title": "<script>alert(1)</script>", "note": 'a "quoted" & <b>bold</b>'}, "en")
        self.assertNotIn("<script", h)
        self.assertNotIn("<img", h)
        self.assertNotIn("<b>bold", h)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", h)
        self.assertIn("a &quot;quoted&quot; &amp; &lt;b&gt;bold&lt;/b&gt;", h)
        self.assertEqual(shape(h).errors, [])

    def test_chart_id_is_always_safe(self):
        for cid, want in (("wif", "gf-wif"), ("demo-token_1", "gf-demo-token_1")):
            self.assertIn('id="%s"' % want, graf.html(cid, [{"kind": "line", "data": closes(5)}], None, "en"))
        for cid in ('a"b', "a b", "<x>", "", None, "x" * 30, WALLET):
            h = graf.html(cid, [{"kind": "line", "data": closes(5)}], None, "en")
            self.assertRegex(h, r'^<figure class="gf" id="gf-g[0-9a-f]{8}">')

    def test_ids_are_unique_inside_one_chart(self):
        h = graf.html("u", [{"kind": "candles", "data": candles(60)}], {"ranges": (7, 30, 90)}, "en")
        ids = shape(h).ids
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 4)                     # the figure and three radios


class EmptyAndBadInput(unittest.TestCase):
    def test_nothing_to_draw_is_an_empty_string(self):
        for series in (None, [], [{}], [{"kind": "candles"}], [{"kind": "candles", "data": []}],
                       [{"kind": "candles", "data": [(NOW, 1, 1, 1, 1)]}],                 # one point is not a chart
                       [{"kind": "band", "data": (1, 2)}], [{"kind": "markers", "data": [(NOW, "buy", 1, "")]}],
                       [{"kind": "nope", "data": closes(10)}], "abc", 5, [None, 3, "x"]):
            self.assertEqual(graf.html("e", series, None, "en"), "", series)
            self.assertEqual(graf.html("e", series, {"ranges": (1, 7, 30, 90)}, "hr"), "", series)

    def test_an_empty_sentence_gives_a_frame_with_words(self):
        h = graf.html("e", [], {"title": "WIF", "empty": "The chart appears when the first candles are stored."}, "en")
        self.assertEqual(h, '<figure class="gf" id="gf-e"><figcaption class="gf-h">WIF</figcaption>'
                            '<p class="gf-empty">The chart appears when the first candles are stored.</p></figure>')

    def test_bad_rows_are_skipped_good_rows_are_drawn(self):
        good = candles(10, vol=False)
        mixed = [None, "x", (), ("a", 1, 2, 3, 4), (NOW + DAY, None, None, None, None), (NOW + 2 * DAY, 1, 2, 3, float("nan")),
                 (NOW + 3 * DAY, 1, 1, 1, -5), {"ts": None, "c": 2}, (0, 1, 1, 1, 1), [NOW + 4 * DAY]] + good
        h = graf.html("bad", [{"kind": "candles", "data": mixed}], None, "en")
        self.assertEqual(len(rows(h)), 10)
        self.assertEqual(shape(h).errors, [])

    def test_strange_values_never_raise(self):
        odd = [float("inf"), -1, 0, "1", True, None, 1e30, 1e-30]
        for a in odd:
            for b in odd:
                graf.html("o", [{"kind": "candles", "data": [(NOW, a, b, a, b), (NOW + DAY, b, a, b, a)]},
                                {"kind": "line", "data": [(NOW, a), (NOW + DAY, b)], "fmt": a},
                                {"kind": "bars", "data": [(NOW, b), (NOW + DAY, a)], "panel": b},
                                {"kind": "band", "data": (a, b)}, {"kind": "band", "data": [(NOW, a, b, b)]},
                                {"kind": "markers", "data": [(NOW, "buy", a, b), (a, "call", b, a)]}],
                          {"ranges": (a, b), "ymin": a, "ymax": b, "now": a, "default": b, "title": a, "tabs": b}, "en")

    def test_flat_series_and_duplicate_timestamps(self):
        flat = [(NOW - (9 - i) * DAY, 2.0) for i in range(10)]
        h = graf.html("f", [{"kind": "line", "name": "x", "data": flat + flat}], None, "en")
        self.assertEqual(len(rows(h)), 10)
        self.assertIn('class="gf-l gf-c1"', h)
        ys = set(re.findall(r'<tr data-x=[0-9.]+ data-y=([0-9.]+)>', h))
        self.assertEqual(len(ys), 1)
        self.assertTrue(0 < float(ys.pop()) < 100)

    def test_timestamps_in_milliseconds_are_understood(self):
        ms = [(t * 1000, v) for t, v in closes(10)]
        h = graf.html("ms", [{"kind": "line", "name": "x", "data": ms}], None, "en")
        self.assertEqual(rows(h)[-1][1][0], "8 Dec 2026")

    def test_one_broken_tab_does_not_take_the_others_down(self):
        class Boom(graf.Line):
            def svg(self, G, Y):
                raise RuntimeError("boom")
        graf.KINDS["boom"] = Boom
        try:
            h = graf.html("t", None, {"tabs": [{"key": "bad", "label": "Bad", "series": [{"kind": "boom", "data": closes(10)}]},
                                               {"key": "ok", "label": "Ok", "series": [{"kind": "line", "data": closes(10)}]}]}, "en")
        finally:
            del graf.KINDS["boom"]
        self.assertEqual(list(views(h)), ["ok"])


class Colours(unittest.TestCase):
    def test_colours_come_from_the_page_with_safe_defaults(self):
        css = graf.CSS
        for var, default in (("--fg", "#0b1220"), ("--mut", "#5b6474"), ("--line", "#e8ebf2"), ("--card", "#fff"),
                             ("--acc", "#4f46e5"), ("--good", "#16a34a")):
            self.assertIn("var(%s,%s)" % (var, default), css)

    def test_dark_page_gets_its_own_data_colours(self):
        css = graf.CSS
        self.assertIn("[data-theme=dark] .gf,.gf-dark .gf,.gf.gf-dark{--gf-up:#1db071;--gf-dn:#cb4644;--gf-c1:#6f77ea;", css)
        self.assertIn(".gf-dark .gf,.gf.gf-dark{--gf-ink:#f0efec;", css)
        self.assertNotIn("prefers-color-scheme", css)        # the site is light: a dark chart only on a dark page

    def test_up_and_down_candles_differ_by_fill_not_only_by_colour(self):
        css = graf.CSS
        self.assertIn(".gf svg .gf-cb{stroke:var(--c);stroke-width:1.2;fill:var(--c)}", css)
        self.assertIn(".gf svg .gf-cb.gf-up{fill:var(--gf-sur)}", css)          # up: hollow, down: solid
        self.assertIn(".gf-ku,.gf-kd{", css)
        self.assertIn(".gf-kd{border-color:var(--gf-dn);background:var(--gf-dn)}", css)

    def test_markers_differ_by_shape(self):
        css = graf.CSS
        self.assertIn(".gf-g-call{border:2px solid var(--gf-c1);border-radius:50%", css)
        self.assertIn(".gf-g-buy{background:var(--gf-up);clip-path:polygon(50% 0,100% 100%,0 100%)}", css)
        self.assertIn(".gf-g-sell{background:var(--gf-dn);clip-path:polygon(0 0,100% 0,50% 100%)}", css)

    def test_a_series_keeps_its_colour_in_every_tab_and_in_an_empty_neighbour(self):
        a, b = closes(60), [(t, v * 1.5) for t, v in closes(60)]
        old = [(t - 400 * DAY, v) for t, v in closes(10)]            # has no point in any range window
        h = graf.html("col", [{"kind": "line", "name": "Old", "data": old}, {"kind": "line", "name": "A", "data": a},
                              {"kind": "line", "name": "B", "data": b}], {"ranges": (7, 30)}, "en")
        for key, body in views(h).items():
            self.assertNotIn("Old", body, key)
            self.assertEqual(re.findall(r'class="gf-l (gf-c\d)"', body), ["gf-c2", "gf-c3"], key)

    def test_sixth_line_is_muted_not_a_made_up_colour(self):
        series = [{"kind": "line", "name": "L%d" % i, "data": [(t, v + i) for t, v in closes(10)]} for i in range(7)]
        h = graf.html("six", series, None, "en")
        self.assertEqual(re.findall(r'class="gf-l (gf-c\d)"', h), ["gf-c1", "gf-c2", "gf-c3", "gf-c4", "gf-c5", "gf-c0", "gf-c0"])
        self.assertNotIn("gf-c6", h)
        self.assertNotIn("gf-c6", graf.CSS)

    def test_text_is_never_painted_in_a_series_colour(self):
        css = graf.CSS
        for cls in (".gf-y", ".gf-x", ".gf-lg", ".gf-mn"):
            rule = re.search(re.escape(cls) + r"\{([^}]*)\}", css).group(1)
            self.assertRegex(rule, r"color:var\(--gf-(mut|ink)\)", cls)

    def test_options_for_lines(self):
        pts = closes(10)
        h = graf.html("opt", [{"kind": "line", "name": "s", "data": pts, "step": True, "dash": True, "area": True}], None, "en")
        d = re.search(r'class="gf-l gf-c1 gf-da" d="([^"]+)"', h).group(1)
        self.assertEqual(d.count("H"), 9)
        self.assertEqual(d.count("V"), 9)
        self.assertNotIn("L", d)
        self.assertIn('class="gf-a gf-c1"', h)
        self.assertIn('class="gf-p gf-c1"', h)            # few points: a dot on each
        many = graf.html("opt", [{"kind": "line", "name": "s", "data": closes(60)}], None, "en")
        self.assertNotIn('class="gf-p ', many)

    def test_fixed_axis_ends(self):
        pts = [(NOW - (9 - i) * DAY, 40.0 + i) for i in range(10)]
        h = graf.html("ax", [{"kind": "line", "name": "Index", "data": pts}], {"ymin": 0, "ymax": 100}, "en")
        labs = re.findall(r'<span class="gf-y" style="top:([0-9.]+)%">([^<]+)</span>', h)
        self.assertEqual([t for _y, t in labs], ["20", "40", "60", "80"])
        self.assertEqual([float(y) for y, _t in labs], [80.0, 60.0, 40.0, 20.0])

    def test_frame_can_be_turned_off(self):
        h = graf.html("fr", [{"kind": "line", "data": closes(5)}], {"frame": False}, "en")
        self.assertTrue(h.startswith('<figure class="gf gf-bare" id="gf-fr">'))
        self.assertIn(".gf.gf-bare{border:0;padding:0;", graf.CSS)


class Demo(unittest.TestCase):
    def test_demo_page_shows_every_kind_in_both_languages_and_themes(self):
        for lang in ("en", "hr"):
            for dark in (False, True):
                page = graf.demo(lang, dark)
                self.assertTrue(page.startswith("<!doctype html>"))
                self.assertIn('<html lang="%s">' % lang, page)
                self.assertEqual(page.count("<style>.gf{"), 1)
                self.assertEqual(page.count("<script>"), 1)
                self.assertEqual(page.count('<figure class="gf"'), 4)
                for mark in ("gf-cb gf-up", "gf-cb gf-dn", "gf-l gf-c1", "gf-b gf-c1", "gf-b gf-c0", "gf-bf", "gf-be",
                             "gf-g-call", "gf-g-buy", "gf-g-sell", "gf-empty", "gf-l gf-c3"):
                    self.assertIn(mark, page, mark)
                self.assertEqual(('class="gf-dark"' in page), dark)
                s = shape(page)
                self.assertEqual(s.errors, [])
                self.assertEqual(len(s.ids), len(set(s.ids)))

    def test_demo_is_the_same_every_time(self):
        self.assertEqual(graf.demo("en"), graf.demo("en"))

    def test_module_runs_as_a_program(self):
        out = subprocess.run([sys.executable, "-m", "ui.graf", "hr", "dark"], cwd=HERE, capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        self.assertEqual(out.stdout.strip(), graf.demo("hr", True))

    def test_file_parses_on_older_pythons(self):
        olds = [p for v in ("3.10", "3.11") for p in [shutil.which("python" + v)] if p]
        if not olds:
            self.skipTest("no python3.10/3.11 here")
        for py in olds:
            for f in (os.path.join(HERE, "ui", "graf.py"), os.path.abspath(__file__)):
                out = subprocess.run([py, "-c", "import ast,sys;ast.parse(open(sys.argv[1],encoding='utf-8').read())", f],
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual(out.returncode, 0, out.stderr[-300:])


class OnTheRealPages(unittest.TestCase):
    """What the review of 8 Dec found once the chart sat inside the real page frames (ui/public._shell, ui/html.page)
    at 360 px: the pages' table scripts took the fallback table over, a tooltip with several handles ran off the
    screen, a long count ran into the next marker, a band of zeros still got a legend line, hours did not say UTC."""

    def setUp(self):
        self.c = candles(40)
        self.t = [r[0] for r in self.c]

    def test_fallback_table_opts_out_of_the_pages_table_scripts(self):
        h = graf.html("p1", [{"kind": "candles", "data": self.c},
                             {"kind": "markers", "data": [(self.t[5], "buy", 2, ""), (self.t[6], "call", 1, "@a")]}],
                      {"ranges": (7, 30, 90)}, "hr")
        tables = re.findall(r"<table[^>]*>", h)
        self.assertGreaterEqual(len(tables), 2)
        for tag in tables:
            self.assertEqual(tag, '<table class="nocols nomob">')
        # the names are the ones those scripts really honour (they are not ours to change)
        read = lambda f: open(os.path.join(HERE, "ui", f), encoding="utf-8").read()  # noqa: E731
        self.assertIn("classList.contains('nomob')", read("html.py"))      # TABLE_JS: phone cards
        self.assertIn("classList.contains('nocols')", read("cols.py"))     # the app's column chooser

    def test_a_table_that_scrolls_sideways_keeps_its_first_column_in_view(self):
        self.assertIn(".gf-tw{max-height:264px;overflow:auto", graf.CSS)
        self.assertIn(".gf-tb th:first-child{position:sticky;left:0;z-index:1;", graf.CSS)
        self.assertIn(".gf-tb thead th{position:sticky;top:0;z-index:2;", graf.CSS)
        self.assertIn(".gf-tb thead th:first-child{z-index:3}", graf.CSS)

    def test_summary_has_its_own_marker_whatever_the_page_does_to_summaries(self):
        # the public pages put "+" / "–" after every summary (two elements and an attribute: our rule must outweigh it)
        css = graf.CSS
        self.assertIn(".gf .gf-tb summary:after{content:none}", css)
        self.assertIn(".gf-tb summary::-webkit-details-marker{display:none}", css)
        self.assertIn(".gf-tb summary:before{content:\"\";", css)
        self.assertIn(".gf-tb[open] summary:before{transform:rotate(90deg)}", css)

    def test_tooltip_is_never_wider_than_the_chart_and_wraps_a_long_list_of_handles(self):
        self.assertIn("tip.style.maxWidth=p.parentNode.clientWidth+'px'", graf.JS)
        self.assertLess(graf.JS.index("tip.style.maxWidth"), graf.JS.index("tw=tip.offsetWidth"))   # before it is measured
        css = graf.CSS
        # the box takes the width of its content up to that limit, not the width left beside the pointer
        self.assertIn("width:max-content", re.search(r"\.gf-tip\{([^}]*)\}", css).group(1))
        # a value on a row of its own (the handles) wraps; a number never breaks in the middle
        self.assertIn(".gf-tip div:not(.gf-hf) b{white-space:normal}", css)
        rule = re.search(r"\.gf-tip b\{([^}]*)\}", css).group(1)
        self.assertIn("overflow-wrap:break-word", rule)
        self.assertNotIn("anywhere", rule)
        self.assertNotIn("white-space:normal", rule)
        # open / high / low / close sit in two columns, and in one when two do not fit
        self.assertIn(".gf-tip.gf-1c div.gf-hf{grid-column:1/-1}", css)
        self.assertIn("tip.classList.remove('gf-in','gf-1c')", graf.JS)
        self.assertIn("if(tip.scrollWidth>tip.clientWidth)tip.classList.add('gf-1c')", graf.JS)
        self.assertLess(graf.JS.index("classList.add('gf-1c')"), graf.JS.index("tw=tip.offsetWidth"))

    def counts(self, marks, lang="en"):
        h = graf.html("p2", [{"kind": "candles", "data": self.c}, {"kind": "markers", "data": marks}], None, lang)
        return re.findall(r'<b class="gf-mn" style="left:[0-9.]+%">([^<]+)</b>', h)

    def test_count_beside_a_marker_needs_room_for_all_its_digits(self):
        t = self.t
        # one candle of 40 is 2.5 % of the plot: 3 candles of room do not hold "123", 6 hold "45"
        self.assertEqual(self.counts([(t[10], "buy", 123, ""), (t[13], "buy", 2, ""), (t[20], "buy", 45, ""),
                                      (t[26], "buy", 7, "")]), ["2", "45", "7"])
        self.assertEqual(self.counts([(t[10], "buy", 45, ""), (t[14], "buy", 2, "")]), ["2"])       # 10 %: two digits do not fit
        self.assertEqual(self.counts([(t[10], "buy", 4, ""), (t[14], "buy", 2, "")]), ["4", "2"])   # one digit does
        self.assertEqual(self.counts([(t[10], "buy", 1234, ""), (t[18], "buy", 2, "")]), ["2"])     # "1,234" needs more than 20 %
        self.assertEqual(self.counts([(t[10], "buy", 1234, ""), (t[18], "buy", 2, "")], "hr"), ["2"])
        self.assertEqual(self.counts([(t[10], "buy", 1234, ""), (t[20], "buy", 2, "")]), ["1,234", "2"])

    def test_a_band_without_height_or_a_price_band_at_zero_is_no_band(self):
        plain = graf.html("p3", [{"kind": "candles", "data": self.c}], None, "en")
        ylab = lambda h: re.findall(r'<span class="gf-y" style="top:[0-9.]+%">([^<]+)</span>', h)  # noqa: E731
        lo, hi = min(r[3] for r in self.c), max(r[2] for r in self.c)
        for bad in ((0, 0), (0.0, hi), (lo, lo), (-2, -1), ("0", "0"), [(self.t[3], 0, 0)], [(self.t[3], lo, lo)],
                    [(self.t[3], -1, hi)], [{"ts": self.t[3], "low": 0, "high": 0}]):
            h = graf.html("p3", [{"kind": "candles", "data": self.c}, {"kind": "band", "data": bad}], None, "en")
            self.assertNotIn("gf-bf", h, bad)
            self.assertNotIn("Range", h, bad)                   # no legend line, no table column
            self.assertEqual(ylab(h), ylab(plain), bad)         # and the axis is not stretched towards it
        # in a band list such a row ends the band before it, like a row of None
        h = graf.html("p3", [{"kind": "candles", "data": self.c},
                             {"kind": "band", "data": [(self.t[5], lo, hi), (self.t[20], 0, 0)]}], None, "en")
        cells = [c[-2] for _x, c in rows(h)]                    # the band column sits before the volume
        self.assertEqual(head(h)[-2], "Range")
        self.assertTrue(all(cells[5:20]) and not any(cells[20:]), cells)
        # a band of something that is not a price may sit at or under zero
        line = [(ts, (i % 7 - 3) / 100.0) for i, ts in enumerate(self.t)]
        h = graf.html("p3", [{"kind": "line", "data": line, "fmt": "pct"},
                             {"kind": "band", "data": (-0.02, 0.02), "fmt": "pct"}], None, "en")
        self.assertIn("gf-bf", h)
        self.assertIn("Range -2.0% – 2.0%", h)

    def test_a_sentence_with_hours_says_utc_and_one_with_days_does_not(self):
        cap = lambda h: re.search(r'<p class="gf-cap">(.*?)</p>', h).group(1)  # noqa: E731
        for lang, a, b in (("en", "7 Dec 00:15 → 8 Dec 00:00 UTC · $", "30 Oct 2026 → 8 Dec 2026 · $"),
                           ("hr", "7. 12. 00:15 → 8. 12. 00:00 UTC · $", "30. 10. 2026. → 8. 12. 2026. · $")):
            hours = graf.html("p4", [{"kind": "candles", "data": candles(96, 900)}], {"title": "WIF"}, lang)
            self.assertIn(a, cap(hours))
            self.assertIn("UTC", re.search(r'role="img" aria-label="([^"]+)"', hours).group(1))
            days = graf.html("p4", [{"kind": "candles", "data": self.c}], None, lang)
            self.assertIn(b, cap(days))
            self.assertNotIn("UTC", cap(days))
        # many days of fine candles are read by the day: no hours in the sentence, so no UTC either
        week = graf.html("p4", [{"kind": "candles", "data": candles(96 * 7, 900)}], None, "en")
        self.assertNotIn("UTC", cap(week))


if __name__ == "__main__":
    unittest.main()
