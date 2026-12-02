"""Tables on a phone (2.12., the owner with a screenshot of the macro post library at 390 px: "Tablica nije lijepo
posložena, ide izvan ekrana ... Prvi stupac uvijek mora ostati vidljiv kako god scrollaš desno"):

  helper     html.table(): the scroll box (.tw) and the sticky-first-column marker (stk1); the empty state keeps its box
  css        TABLE_CSS in every app page and every public page: sideways scroll in the box, never the page, a sticky
             first column, numbers on one line, clamped text; TABLE_JS wraps tables built by hand (.tsc)
  library    /kol-makro/biblioteka: its own scroll box, the post text clamped, date and reach as separate spans (one
             compact line on a phone), no col class that another stylesheet draws a border on
  browser    at 390 px nothing scrolls the page; a helper table and a hand-built table scroll in their box and their
             first column stays (tests/tablice_playwright.js)

    python3 -m unittest tests.test_tablice_offline
"""
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ui import html as H  # noqa: E402


class Helper(unittest.TestCase):
    def test_table_has_its_scroll_box_and_sticky_first_column(self):
        out = H.table([("Token", ""), ("MC", "n")], [["<b>X</b>", ("1", 1, "n")]], tid="t1")
        self.assertTrue(out.startswith('<div class="tw"><table class="s stk1" id="t1">'), out[:80])
        self.assertIn("<td>", out)
        self.assertIn('<div class="tw"><div class="empty">', H.table(["A"], []))

    def test_css_and_js(self):
        css = H.TABLE_CSS
        for s in ("overflow-x:auto", "-webkit-overflow-scrolling:touch", "position:sticky;left:0", "html,body{overflow-x:clip}",
                  ".clamp{", "-webkit-line-clamp:3", "white-space:nowrap", "@media(max-width:700px)", ".sx", ":not(.nostk)"):
            self.assertIn(s, css)
        self.assertIn("d.className='tsc'", H.TABLE_JS)

    def test_every_app_and_public_page_carries_them(self):
        p = H.page("T", H.table(["A", "B", "C"], [["1", "2", "3"]]), "/usage")
        self.assertIn(H.TABLE_CSS, p)
        self.assertIn(H.TABLE_JS, p)
        from ui import public
        s = public._shell("en", "T", "d", "/x", None, "<p>x</p>")
        self.assertIn(H.TABLE_CSS, s)
        self.assertIn(H.TABLE_JS, s)


class Library(unittest.TestCase):
    def test_library_markup(self):
        from makroinf import appviews
        css = appviews.CSS
        self.assertNotRegex(css, r"col\.c[dhce]\{")          # .ch is the chart card (a border) in the app CSS
        self.assertIn("table.mi-lib td.e span+span:before", css)
        import inspect
        src = inspect.getsource(appviews.library_html)
        for s in ("<div class='tsc mi-tw'>", "class='tx clamp'", "class='qt clamp'", "sviđanja</span>",
                  "<col class=mc-h>"):
            self.assertIn(s, src)


def _have_playwright():
    if not shutil.which("node"):
        return False
    try:
        r = subprocess.run(["node", "-e", "const {chromium}=require('playwright');"
                            "process.exit(require('fs').existsSync(chromium.executablePath())?0:1)"],
                           capture_output=True, timeout=60)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


@unittest.skipUnless(_have_playwright(), "node + playwright + chromium")
class Browser(unittest.TestCase):
    def test_no_page_overflow_and_the_first_column_stays(self):
        cols = [("Token", "")] + [(f"Stupac {i}", "n") for i in range(10)]
        rows = [[f"Token s dugim imenom {k}"] + [("123.456.789", k, "n")] * 10 for k in range(8)]
        hand = ("<table id=hand><thead><tr>" + "".join(f"<th>Kolona {i}</th>" for i in range(10)) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>vrijednost {i}</td>" for i in range(10)) + "</tr>" for _ in range(5))
                + "</tbody></table>")
        body = "<h1>Tablice</h1>" + H.table(cols, rows, tid="helper") + hand
        page = H.page("Tablice", body, "/usage").encode("utf-8")

        class Hd(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                ok = self.path.split("?")[0] == "/t"
                self.send_response(200 if ok else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page) if ok else 0))
                self.end_headers()
                if ok:
                    self.wfile.write(page)
        srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Hd)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        js = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tablice_playwright.js")
        r = subprocess.run(["node", js, f"http://127.0.0.1:{srv.server_address[1]}/t"], capture_output=True, text=True,
                           timeout=240)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        rep = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(rep["errors"], [])
        self.assertEqual(rep["vw"], 390)
        self.assertLessEqual(rep["scroll"], 390, rep)                      # the page never scrolls sideways
        by = {t["id"]: t for t in rep["tables"]}
        self.assertIn("tw", by["helper"]["box"].split())
        self.assertIn("tsc", by["hand"]["box"].split())                    # a hand-built table gets its own box
        for t in by.values():
            self.assertGreater(t["inner"], t["boxW"], t)                   # wider than the screen: it scrolls ...
            self.assertGreater(t["scrolled"], 100, t)
            self.assertEqual(t["pos"], "sticky", t)
            self.assertLessEqual(abs(t["firstMoved"]), 1, t)               # ... the first column stays
            self.assertLess(t["secondMoved"], -100, t)                     # the others move
            self.assertTrue(t["shadow"], t)


class Compact(unittest.TestCase):
    """2.12. (vlasnik odabrao C i D): < 700 px 4–7 stupaca = C (tri glavna + dodir), 8+ = D (dva retka)."""
    def test_compact_modes(self):
        for s in ("table.mc tr{display:grid", "table.md tr{display:flex", "tr.mo>.mx{display:flex", ".msrt"):
            self.assertIn(s, H.TABLE_CSS)
        for s in ("mode=vis.length>7?'md':'mc'", "v!=='table'", "classList.add('mo')", "addEventListener('mobview',all)"):
            self.assertIn(s, H.TABLE_JS)
        from ui import cols
        self.assertIn("const cardsOn=()=>false", cols.JS)
        self.assertIn("Puna tablica", cols.JS)


if __name__ == "__main__":
    unittest.main()
