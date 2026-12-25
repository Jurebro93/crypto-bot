"""25.12. (design check, item 3): "wif" gave ten copies and not the real dogwifhat, "bonk" showed the real one third,
and rows with the same name could not be told apart. Small hand-made databases, no network."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_ui  # noqa: E402
from ui import coins, midcaplist, search  # noqa: E402

NOW = int(time.time())


def m(x):
    """A made-up address that starts with x."""
    return (x + "x" * 44)[:44]


WIF, BONK, FART = m("PravaWif"), m("PraviBonk"), m("PraviFart")


class Trazi(unittest.TestCase):
    def setUp(self):
        search._CACHE.clear()
        d = tempfile.mkdtemp()
        j = lambda n: os.path.join(d, n)  # noqa: E731
        env = {"PUBLIC_DB": j("public.db"), "DUGO_DB": j("dugo.db"), "KOL_DB": j("kol.db"), "MIDCAP_DB": j("midcap.db")}
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(search.data, "HYPE_DB", j("hype.db")),
                  mock.patch.object(search.data, "PAPER_DB", j("paper.db")), mock.patch("kvaliteta.zdravlje.nezdravi", lambda ms: set()),
                  mock.patch.object(midcaplist, "paths", lambda: {"midcap": j("midcap.db"), "kol": j("kol.db")})):
            p.start()
            self.addCleanup(p.stop)
        con = sqlite3.connect(j("public.db"))
        con.executescript(coins.SCHEMA)
        con.execute("INSERT INTO coins (mint, slug, symbol, name, mcap, updated) VALUES (?, 'bonk', 'Bonk', 'Bonk', 173.9e6, ?)",
                    (BONK, NOW - 600))
        con.commit()
        con.close()
        con = sqlite3.connect(j("midcap.db"))
        con.execute("CREATE TABLE tokens (mint TEXT PRIMARY KEY, symbol TEXT, mcap REAL, last_ts INTEGER, member INTEGER)")
        con.executemany("INSERT INTO tokens VALUES (?,?,?,?,1)", [(WIF, "$WIF", 115.4e6, NOW - 60), (FART, "Fartcoin", 66.5e6, NOW - 60),
                                                                  (m("Stari"), "WIF", 900e6, NOW - 40 * 86400)])
        con.commit()
        con.close()
        con = sqlite3.connect(j("kol.db"))
        con.execute("CREATE TABLE tokens (token TEXT PRIMARY KEY, symbol TEXT, name TEXT, updated INTEGER)")
        con.execute("CREATE TABLE snaps (token TEXT, ts INTEGER, mcap REAL)")
        con.execute("CREATE TABLE kols (handle TEXT, name TEXT, followers INTEGER)")
        con.execute("CREATE TABLE kol_wallets (wallet TEXT, label TEXT)")
        for i in range(30):   # thirty newer copies: more than one read of the table
            con.execute("INSERT INTO tokens VALUES (?,?,?,?)", (m(f"KopijaW{i:02d}"), "WIF", f"wif copy {i}", NOW - i))
            con.execute("INSERT INTO tokens VALUES (?,?,?,?)", (m(f"Wifi{i:02d}"), "WIFI", f"wifi {i}", NOW + i))
        con.execute("INSERT INTO tokens VALUES (?, '$WIF', 'dogwifhat', ?)", (WIF, NOW - 90 * 86400))
        for i in range(4):
            con.execute("INSERT INTO tokens VALUES (?, 'Fartcoin', 'Fartcoin', ?)", (m(f"KopijaF{i}"), NOW - i))
            con.execute("INSERT INTO tokens VALUES (?, 'BONK', 'Bonk copy', ?)", (m(f"KopijaB{i}"), NOW - i))
        con.execute("INSERT INTO snaps VALUES (?, ?, 41000)", (m("KopijaF1"), NOW - 60))
        con.commit()
        con.close()

    def test_the_real_token_is_first(self):
        for q, mint in (("wif", WIF), ("$WIF", WIF), ("dogwifhat", WIF), ("bonk", BONK), ("fartcoin", FART)):
            r = search.tokens(q)
            self.assertEqual(r[0]["mint"], mint, q)
            self.assertNotIn("$", r[0]["sym"])
        self.assertEqual(search.tokens("wif")[0]["name"], "dogwifhat")

    def test_equal_names_are_told_apart(self):
        r = {t["mint"]: t["src"] for t in search.tokens("fartcoin")}
        self.assertEqual(r[FART], ["66,5M\xa0$", "najveći s tim imenom"])
        self.assertEqual(r[m("KopijaF1")], ["41k\xa0$"])
        self.assertEqual(r[m("KopijaF0")], ["vrijednost nije poznata"])
        self.assertEqual(sum("najveći s tim imenom" in x for x in r.values()), 1)
        self.assertNotIn(m("Stari"), [t["mint"] for t in search.tokens("wif") if t["mc"]])   # an old value is no value

    def test_an_old_reading_keeps_the_real_token_above_its_copies(self):
        """25.12. (review): with the real token's reading 4 days old a 41k copy stood first as "the largest"."""
        con = sqlite3.connect(os.environ["MIDCAP_DB"])
        con.execute("UPDATE tokens SET last_ts = ? WHERE mint = ?", (NOW - 4 * 86400, FART))
        con.commit()
        con.close()
        r = search.tokens("fartcoin")
        self.assertEqual((r[0]["mint"], r[0]["src"]), (FART, ["vrijednost nije poznata"]))   # its old value is not printed
        self.assertEqual((r[1]["mint"], r[1]["src"]), (m("KopijaF1"), ["41k\xa0$"]))
        self.assertFalse([t for t in r if search.NAJVECI in t["src"]])

    def test_the_same_for_a_value_only_the_coin_list_or_the_calls_hold(self):
        con = sqlite3.connect(os.environ["PUBLIC_DB"])
        con.execute("UPDATE coins SET updated = ?", (NOW - 5 * 86400,))
        con.commit()
        con.close()
        con = sqlite3.connect(os.environ["KOL_DB"])
        con.execute("INSERT INTO snaps VALUES (?, ?, 41000)", (m("KopijaB1"), NOW - 60))
        con.execute("INSERT INTO snaps VALUES (?, ?, 5e6)", (m("KopijaB2"), NOW - 6 * 86400))
        con.execute("INSERT INTO snaps VALUES (?, ?, 7e9)", (m("KopijaB3"), NOW - 60 * 86400))   # too old even for the order
        con.commit()
        con.close()
        r = search.tokens("bonk")
        self.assertEqual([t["mint"] for t in r[:3]], [BONK, m("KopijaB2"), m("KopijaB1")])
        self.assertFalse([t for t in r if search.NAJVECI in t["src"]])

    def test_page_and_dropdown_say_it(self):
        html = search.page({"q": "bonk"})[1]
        row = html[html.index("<ul class=sres>"):].split("</li>")[0]
        self.assertIn("<b translate=no>Bonk</b></a> · <span>174M\xa0$</span> · <span>najveći s tim imenom</span>", row)
        self.assertNotIn("viđen u", html)
        search._CACHE.clear()
        d = json.loads(search.api("bonk"))["tokens"][0]
        self.assertEqual(", ".join(d["src"]), "174M\xa0$, najveći s tim imenom")
        tok = run_ui.i18n.LANG.set("en")
        try:
            en = json.loads(run_ui.english_search_json(search.api("bonk")))["tokens"]
        finally:
            run_ui.i18n.LANG.reset(tok)
        self.assertIn("largest with that name", en[0]["src"])
        self.assertIn("value not known", en[1]["src"])

    def test_address(self):
        r = search.tokens(WIF)
        self.assertEqual([t["mint"] for t in r], [WIF])
        self.assertEqual(r[0]["src"], ["115M\xa0$"])


if __name__ == "__main__":
    unittest.main()
