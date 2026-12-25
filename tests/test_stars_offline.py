"""Stars (famous influencers): their own X query with ticker matching, and the tabs of small and big accounts."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kol import collect, store  # noqa: E402
from ui import coins, public  # noqa: E402


def tweet(tid, handle, text, followers=900_000):
    return {"id": tid, "createdAt": time.strftime("%a %b %d %H:%M:%S +0000 %Y", time.gmtime(time.time() - 600)),
            "fullText": text, "author": {"userName": handle, "followers": followers, "name": handle}}


class Stars(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        coins.DB = os.path.join(d, "public.db")
        con = coins.connect()
        con.execute("INSERT INTO coins (mint, slug, symbol, name, rank, mcap) VALUES "
                    "('WifMint1111111111111111111111111111111111111', 'wif', '$WIF', 'dogwifhat', 1, 1e9)")
        con.execute("INSERT INTO coins (mint, slug, symbol, name, rank, mcap) VALUES "
                    "('BonkMint111111111111111111111111111111111111', 'bonk', 'Bonk', 'Bonk', 2, 1e9)")
        con.commit()
        con.close()
        self.con = store.connect(os.path.join(d, "kol.db"))

    def test_stars_query_and_tickers(self):
        seen = {}

        def run(source, actor, inp, **kw):
            seen["q"] = inp["searchTerms"][0]
            return [tweet("1", "MustStopMurad", "$WIF is the one. Not selling."),
                    tweet("2", "blknoiz06", "bags: $WIF $BONK $POPCAT"),            # list of tickers: commentary
                    tweet("3", "frankdegods", "gm")]
        cfg = {"stars": {"handles": ["MustStopMurad", "blknoiz06", "frankdegods"]}}
        n = collect.stars(self.con, cfg, run=run)
        self.assertIn("from:MustStopMurad OR from:blknoiz06", seen["q"])
        self.assertEqual(n, 1)
        row = self.con.execute("SELECT handle, token, match FROM calls").fetchone()
        self.assertEqual(tuple(row), ("MustStopMurad", "WifMint1111111111111111111111111111111111111", "ticker"))
        self.assertEqual(collect.stars(self.con, cfg, run=run), 0)                  # not due again for 3 h

    def test_tabs(self):
        p = os.path.join(tempfile.mkdtemp(), "kol.db")
        con = sqlite3.connect(p)
        con.executescript("""CREATE TABLE kols (handle TEXT PRIMARY KEY, name TEXT, followers INTEGER, score REAL,
            stats TEXT, bot INTEGER);
            CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, url TEXT, symbol TEXT, kind TEXT,
            mcap0 REAL, r1h REAL, r24h REAL, max24 REAL, vol_lift REAL, views INTEGER, first_by_kol INTEGER, p0 REAL,
            bad TEXT);""")
        con.execute("INSERT INTO kols VALUES ('MustStopMurad','M',800000,40,?,0)", (json.dumps({"measured": 1}),))
        con.execute("INSERT INTO kols VALUES ('smallgem','S',4000,60,?,0)", (json.dumps({"measured": 5}),))
        old = int(time.time()) - 3 * 86400
        con.execute("INSERT INTO calls VALUES ('1','T','MustStopMurad',?,'u','X','call',1e6,-.1,-.2,.1,1,1,1,1,NULL)", (old,))
        con.execute("INSERT INTO calls VALUES ('2','T','smallgem',?,'u','X','call',1e5,.3,.2,1.5,1,1,1,1,NULL)", (old,))
        con.commit()
        con.close()
        os.environ["KOL_DB"] = p
        public._cache.clear()
        html = public.route("/influencers")[1].decode()
        for s in ("Smaller accounts (1)", "Big accounts (1)", "@smallgem", "@MustStopMurad", "/glossary/priority-fee",
                  "Why the biggest names are harder to profit from", "@blknoiz06"):
            self.assertIn(s, html)
        # 25.12. (vlasnik odobrio tekst): the groups are named by size, never as something worth finding or room for profit
        self.assertIn("Veliki računi (1)", public.route("/hr/influenceri")[1].decode())
        self.assertEqual(public.route("/influencer/MustStopMurad")[0], 200)        # star with one measured call

    def test_words_and_bars_say_what_was_measured(self):
        """25.12.: the page opened on "the ones worth finding early" while its own chart showed them doing worse."""
        p = os.path.join(tempfile.mkdtemp(), "kol.db")
        con = sqlite3.connect(p)
        con.executescript("""CREATE TABLE kols (handle TEXT PRIMARY KEY, name TEXT, followers INTEGER, score REAL,
            stats TEXT, bot INTEGER);
            CREATE TABLE calls (tweet_id TEXT, token TEXT, handle TEXT, ts INTEGER, url TEXT, symbol TEXT, kind TEXT,
            mcap0 REAL, r1h REAL, r24h REAL, max24 REAL, vol_lift REAL, views INTEGER, first_by_kol INTEGER, p0 REAL,
            bad TEXT, source TEXT, pre2h REAL);""")
        old = int(time.time()) - 3 * 86400
        for h, f, r1, r24 in (("MustStopMurad", 800000, -.002, -.41), ("smallgem", 4000, .06, -.65)):
            con.execute("INSERT INTO kols VALUES (?,?,?,40,?,0)", (h, h, f, json.dumps({"measured": 12})))
            con.executemany("INSERT INTO calls VALUES (?,?,?,?,'u','X','call',1e6,?,?,.1,1,1,1,1,NULL,NULL,0)",
                            [(f"{h}{i}", f"T{h}{i}", h, old - i * 60, r1, r24) for i in range(12)])
        con.commit()
        os.environ["KOL_DB"] = p
        shown = {}
        for lang, path in (("hr", "/hr/influenceri"), ("en", "/influencers")):
            public._cache.clear()
            html = shown[lang] = public.route(path)[1].decode()
            for gone in ("ising star", "astuće zvijezde", "worth finding", "vrijedi naći", "leaves room", "prostora i tebi",
                         "-0%", "background:#f59e0b'></em>", "background:#4f46e5'></em>"):
                self.assertNotIn(gone, html)
            # down = red, no change = grey, up = green
            self.assertEqual(html.count("background:#dc2626'></em></i>"), 2)
            self.assertEqual(html.count("background:#94a3b8'></em></i>"), 1)
            self.assertEqual(html.count("background:#16a34a'></em></i>"), 1)
            self.assertIn(".cbr b{text-align:right;white-space:nowrap}", html)
        self.assertIn("Manje poznati računi. I kod njih je većina poziva dan kasnije u minusu.", shown["hr"])
        self.assertIn(">\u221265\u00a0%</b>", shown["hr"])
        self.assertIn(">0\u00a0%</b>", shown["hr"])
        self.assertIn("Lesser-known accounts. Most of their calls are down a day later too.", shown["en"])
        self.assertIn(">-65%</b>", shown["en"])
        # the sentence is a measurement: it goes when the calls say otherwise
        con.close()
        self.assertFalse(public._mostly_minus([{"n": 12, "plus": 12}]))
        self.assertFalse(public._mostly_minus([{"n": 9, "plus": 0}]))       # too few to say it
        self.assertTrue(public._mostly_minus([{"n": 9, "plus": 4}, {"n": 3, "plus": 1}, {}]))

    def test_the_app_names_the_groups_the_same(self):
        """25.12. (review): /kol/analize still said "Rastuće zvijezde ... ima mjesta za ulaz"."""
        from ui import kol
        with mock.patch.object(kol, "_leaderboard", lambda *a, **k: ("<table></table>", 3)), \
                mock.patch.object(kol, "tdesc", lambda t: f"<p>{t}</p>"):
            h = kol._star_tabs(None, 0, 1)
        self.assertIn(">Manji računi (3)</button>", h)
        self.assertIn(">Veliki računi (3)</button>", h)
        for gone in ("astuće zvijezde", "Zvijezde", "mjesta", "Njih tražimo", "⭐"):
            self.assertNotIn(gone, h)
        with open(os.path.join(os.path.dirname(public.__file__), "i18n_en.json"), encoding="utf-8") as f:
            en = json.load(f)
        self.assertEqual((en["Manji računi ({0})"], en["Veliki računi ({0})"]), ("Smaller accounts ({0})", "Big accounts ({0})"))


if __name__ == "__main__":
    unittest.main()
