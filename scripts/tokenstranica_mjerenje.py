"""Token page before/after (revision 7.12., proposal 6, second wave): screens at 390 px, numbers and tables.

A report script, not a unit test. It renders the public token pages of the offline fixture (a tracked midcap, MIDA,
and a top 100 coin, PENG, EN and HR; the fixture of tests/test_raspon_stranice_offline.py with 40 days of the top 100
coin's prices) twice, with the code of a base revision (git archive into a temporary folder) and with this working
tree, and measures each page in headless Chromium (Playwright, scripts/tokenstranica_mjerenje.js) at 390 x 844:
the page height in screens with "More" closed (what a visitor scrolls through) and with every <details> open, the
numbers in the visible text (the audit's rule), the visible tables and the tables in the HTML, and where the chart and
the verdict start.

    python3 scripts/tokenstranica_mjerenje.py [--base a6092f1] [--live wif pengu useless troll] [--out m.json]

--live also measures the public pages of those slugs on the live site, EN and HR (one plain GET per page, no login):
before the deploy that is the "before" on real data, after it the "after". No other network use, nothing is written
outside the temporary folder (removed at the end) and --out.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://memesonar.app"
PAGES = ("/coin/mida", "/hr/coin/mida", "/coin/peng", "/hr/coin/peng")
RENDER = r'''
import os, sqlite3, sys, unittest
tree, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, tree)
sys.path.insert(0, os.path.join(tree, "tests"))
import test_raspon_stranice_offline as RB
from ui import coins
PAGES = %r


class R(RB.Base):
    def runTest(self):
        con = sqlite3.connect(coins.DB)        # the top 100 coin's own daily list prices: a chart in both versions
        for k in range(1, 41):
            con.execute("INSERT OR REPLACE INTO coin_hist VALUES (?,?,?,?,?,?)",
                        (RB.P, RB.NOW // RB.D * RB.D - k * RB.D + 60, 0.03 + 0.0004 * (k %% 9), 500e6, 50_000 - 10 * k, 3e6))
        con.commit()
        con.close()
        self.refresh()
        for path in PAGES:
            code, body = self.html(path)
            assert code == 200, (path, code)
            with open(os.path.join(out, path.strip("/").replace("/", "_") + ".html"), "w", encoding="utf-8") as f:
                f.write(body)


res = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w")).run(R())
sys.exit(0 if res.wasSuccessful() else 1)
''' % (PAGES,)


def render(tree, out, work):
    os.makedirs(out, exist_ok=True)
    script = os.path.join(work, "render_fixture.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(RENDER)
    env = dict(os.environ, TMPDIR=work)
    subprocess.run([sys.executable, script, tree, out], cwd=tree, env=env, check=True)
    return [os.path.join(out, p.strip("/").replace("/", "_") + ".html") for p in PAGES]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", default="a6092f1")
    ap.add_argument("--live", nargs="*", default=[])
    ap.add_argument("--out")
    a = ap.parse_args()
    work = tempfile.mkdtemp(prefix="tokmjer-")
    try:
        base = os.path.join(work, "base")
        os.makedirs(base)
        arch = subprocess.run(["git", "-C", ROOT, "archive", a.base], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", base], input=arch, check=True)
        items = []
        for tag, tree in (("before", base), ("after", ROOT)):
            for p in render(tree, os.path.join(work, tag), work):
                items.append(f"{tag}:{os.path.basename(p)[:-5]}={p}")
        for slug in a.live[:4]:      # at most 8 plain GETs
            for pre in ("", "/hr"):
                items.append(f"live:{(pre[1:] + '_') if pre else ''}coin_{slug}={SITE}{pre}/coin/{slug}")
        js = os.path.join(ROOT, "scripts", "tokenstranica_mjerenje.js")
        res = os.path.join(work, "m.json")
        subprocess.run(["node", js, res] + items, check=True, stdout=subprocess.DEVNULL)
        with open(res, encoding="utf-8") as f:
            rows = json.load(f)
        head = ("page", "screens", "numbers", "tables", "screens all open", "numbers all open", "tables in HTML",
                "chart top", "verdict top")
        print(" | ".join(head))
        for r in rows:
            if r.get("error"):
                print(f"{r['name']} | error: {r['error']}")
                continue
            c, o = r["closed"], r["everything_open"]
            print(" | ".join(str(x) for x in (r["name"], c["screens"], c["numbers"], c["tables_visible"], o["screens"],
                                                o["numbers"], c["tables_in_html"], c["chart_top"], c["verdict_top"])))
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                json.dump(rows, f, indent=1)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
