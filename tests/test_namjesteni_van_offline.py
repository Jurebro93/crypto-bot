"""Offline tests of 25.12. (vlasnik: "Njih treba kompletno izbaciti sa stranice. Na njima ne kupujemo, ne učimo ništa"):
a token the health rule finds unhealthy is bought by no demo account, opens no shadow, counts in no evaluation, is on no
list and its public pages answer 410. An unchecked one is still bought, with a mark. No network."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import zdravlje as Z  # noqa: E402

NOW = int(time.time())
LOS, DOBAR, NOVI = ("Ab" + c * 38 + "Jpum" for c in "234")


class Baza(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        env = mock.patch.dict(os.environ, {"MIDCAP_DB": self.f("midcap.db"), "KVALITETA_DB": self.f("k.db"),
                                           "TOKENSTRANICE_DB": self.f("ts.db")})
        env.start()
        self.addCleanup(env.stop)
        from veliki import midcap
        c = midcap.connect(self.f("midcap.db"))
        c.executescript(Z.SCHEMA)
        c.executemany("INSERT INTO zdravlje (mint, ishod, kod) VALUES (?,?,?)",
                      [(LOS, Z.NEZDRAV, Z.NAMJESTENO), (DOBAR, Z.ZDRAV, None)])
        c.commit()
        c.close()
        self.zaboravi()
        self.addCleanup(self.zaboravi)

    def f(self, n):
        return os.path.join(self.dir, n)

    def zaboravi(self):
        from ui import zatvoreno
        Z._SVI.clear()
        zatvoreno._C.clear()

    def ozdravi(self):
        c = sqlite3.connect(self.f("midcap.db"))
        c.execute("UPDATE zdravlje SET ishod=?", (Z.ZDRAV,))
        c.commit()
        c.close()
        self.zaboravi()


class Pomoc(Baza):
    def test_odbijen_i_oznaka(self):
        self.assertIn("provjeru zdravlja", Z.odbijen(LOS))
        self.assertIsNone(Z.odbijen(DOBAR))
        self.assertIsNone(Z.odbijen(NOVI))
        self.assertEqual([Z.oznaka(m) for m in (LOS, DOBAR, NOVI)], ["nezdrav", "zdrav", "neprovjeren"])

    def test_bez_baze_nitko_nije_odbijen(self):
        with mock.patch.dict(os.environ, {"MIDCAP_DB": self.f("nema.db")}):
            self.assertIsNone(Z.odbijen(LOS))
            self.assertEqual(Z.oznaka(LOS), "neprovjeren")
            self.assertEqual((Z.nezdravi_svi(), Z.bez_sql()), (frozenset(), ""))

    def test_bez_sql(self):
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.execute("CREATE TABLE t (token, r)")
        c.executemany("INSERT INTO t VALUES (?,1)", [(LOS,), (DOBAR,), (None,)])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM t WHERE r=1" + Z.bez_sql()).fetchone()[0], 2)
        self.assertEqual([r["token"] for r in Z.bez([{"token": LOS}, {"token": NOVI}])], [NOVI])


class Ulazi(Baza):
    """Every way into a demo position or a shadow."""

    def liga(self):
        from league import store
        con = store.connect(self.f("league.db"))
        self.addCleanup(con.close)
        for u in ("a", "b"):
            try:
                store.add_user(con, u)
            except Exception:  # noqa: BLE001 - accounts are made on the first buy
                pass
        return store, con

    def test_liga(self):
        store, con = self.liga()
        with self.assertRaisesRegex(ValueError, "provjeru zdravlja"):
            store.buy(con, "a", LOS, "LOS", 10, 0.01, 4e5)
        for m in (DOBAR, NOVI):
            store.buy(con, "a", m, "X", 10, 0.01, 4e5)
        self.assertEqual(dict(con.execute("SELECT token, zdravlje FROM trades")), {DOBAR: "zdrav", NOVI: "neprovjeren"})

    def test_otvorena_pozicija_ima_izlaz(self):
        store, con = self.liga()
        store.buy(con, "a", NOVI, "X", 10, 0.01, 4e5)
        c = sqlite3.connect(self.f("midcap.db"))
        c.execute("INSERT INTO zdravlje (mint, ishod) VALUES (?,?)", (NOVI, Z.NEZDRAV))
        c.commit()
        c.close()
        self.zaboravi()
        tid = con.execute("SELECT id FROM trades").fetchone()[0]
        store.sell(con, "a", tid, 0.02, 4e5)
        self.assertEqual(con.execute("SELECT status FROM trades").fetchone()[0], "closed")

    def test_cuvari_ulaza(self):
        from konsenzus import live as kl
        from paper import rules
        from rangedca import trade as rt
        from veliki import live as vl
        mq = (0.01, 4e5, None, 5e6)
        for fn in (lambda m: vl.guards(m, mq), lambda m: kl.guards(m, mq),
                   lambda m: rules.gate(m, 0.01, 4e5, 5e6, "prolaz"),
                   lambda m: rt._guards(m, mq)):
            self.assertIn("provjeru zdravlja", fn(LOS) or "")
            for m in (DOBAR, NOVI):
                self.assertNotIn("provjeru zdravlja", fn(m) or "")

    def test_sjena_i_skener(self):
        from scan import shadow
        from veliki import sjena
        with mock.patch.object(sjena, "on", return_value=True), mock.patch.object(sjena, "_load") as ld:
            self.assertEqual(sjena.consider(None, LOS, None, NOW, None, None), 0)
            self.assertEqual(sjena.consider_pov(None, LOS, None, NOW, None, None), 0)
            ld.assert_not_called()
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        self.assertFalse(shadow.enter(c, LOS, "scan", "x", 1, NOW, 0.01))


class Ucenje(Baza):
    def test_dokaz_bez_namjestenih(self):
        from rangedca import gate
        c = sqlite3.connect(self.f("l.db"))
        c.execute("CREATE TABLE range_rounds (user, token, status, pnl_usd, ret, levels)")
        from trade import settings
        c.executemany("INSERT INTO range_rounds VALUES (?,?,'closed',1,0.1,'{}')",
                      [(settings.PAPER_USER, m) for m in (LOS, DOBAR, NOVI)])
        c.commit()
        c.close()
        self.assertEqual(gate.proof(path=self.f("l.db"))["n"], 2)
        self.ozdravi()     # nothing was deleted: healthy again = counted again
        self.assertEqual(gate.proof(path=self.f("l.db"))["n"], 3)

    def test_novcanici(self):
        from wallets import kopirljivost as K
        eps = K._slim([K._ep(LOS, NOW), K._ep(DOBAR, NOW)])
        with mock.patch.object(K, "_iter_wallet_signals", return_value=iter([("w1", eps), ("w2", eps[:1])])):
            self.assertEqual([(w, [e[0] for e in x]) for w, x in K.iter_wallet_signals({}, 0, NOW)], [("w1", [DOBAR])])

    def test_cekanje_oznaci_i_vrati(self):
        from wallets import cekanje as C
        con = C.connect(self.f("c.db"))
        self.addCleanup(con.close)
        sig = {"h": [(LOS, NOW - 10 * 86400), (DOBAR, NOW - 10 * 86400)]}

        def prolaz(calls):
            with mock.patch.object(C.K, "iter_wallet_signals", return_value=iter(())), \
                    mock.patch.object(C.K, "call_signals", return_value=calls):
                C._collect(con, {}, NOW - 30 * 86400, NOW, lambda: False)
            return dict(con.execute("SELECT t.mint, s.van FROM signali s JOIN tokeni t USING (tid)"))
        self.assertEqual(prolaz(sig), {LOS: 1, DOBAR: 0})
        self.ozdravi()
        self.assertEqual(prolaz(sig), {LOS: 0, DOBAR: 0})


class Stranice(Baza):
    def setUp(self):
        super().setUp()
        from tokenstranice import store as TS
        from ui import coins as K
        c = sqlite3.connect(self.f("public.db"))
        c.executescript(K.SCHEMA)
        c.executemany("INSERT INTO coins (mint, slug, symbol, rank) VALUES (?,?,?,?)",
                      [(LOS, "los", "LOS", 1), (DOBAR, "dobar", "DOBAR", 2), (NOVI, "preuzet", "N", 3)])
        c.commit()
        c.close()
        c = sqlite3.connect(self.f("ts.db"))
        c.executescript(TS.SCHEMA)
        c.execute("INSERT INTO pages (mint, slug, enough, vol24) VALUES (?, 'los', 1, 5)", (LOS,))
        c.executemany("INSERT INTO slugs VALUES (?,?,1)", [("los-stari", LOS), ("preuzet", LOS)])
        c.commit()
        c.close()
        p = mock.patch.object(K, "DB", self.f("public.db"))
        p.start()
        self.addCleanup(p.stop)

    def test_410_na_oba_jezika(self):
        from ui import public, zatvoreno
        self.assertEqual(zatvoreno.closed(), {"los", "los-stari"})       # "preuzet" is another coin's page now
        for t in zatvoreno.TEMPLATES:
            for s in ("los", "los-stari"):
                self.assertEqual(public.route(t.format(s=s)), (410, public.GONE, "text/plain"), t)
            self.assertFalse(zatvoreno.is_closed(t.format(s="dobar")))
        self.ozdravi()
        self.assertEqual(zatvoreno.closed(), frozenset())

    def test_predlosci_su_svi(self):
        from ui import seoindex, zatvoreno
        want = {"/coin/{s}", "/hr/coin/{s}"} | {p for en, hr, _pr in seoindex.TPL.values() for p in (en, hr)}
        self.assertEqual(set(zatvoreno.TEMPLATES), want)

    def test_sitemap_i_jezgra(self):
        from ui import public, seoindex, tokenstranica
        red = {f"/coin/{s}": {"en": f"/coin/{s}", "hr": f"/hr/coin/{s}", "section": "coin", "prio": "0.7",
                              "lastmod": None, "rank": i} for i, s in enumerate(("los", "dobar"))}
        with mock.patch.object(seoindex, "state", return_value={"core": red, "set": frozenset(red), "tg": {}}):
            self.assertEqual([u[0] for u in seoindex.core_urls()], ["/coin/dobar"])
            self.assertEqual(seoindex.section_paths("coin", "hr"), ["/hr/coin/dobar"])
            x = public.sitemap()
        self.assertIn("/hr/coin/dobar<", x)
        self.assertNotRegex(x, "/coin/los")
        _elig, base = seoindex._coins(NOW)
        self.assertEqual(base & {"/coin/los", "/coin/dobar"}, {"/coin/dobar"})
        self.assertNotIn(("/coin/los", "/hr/coin/los", "0.6"), tokenstranica.urls(NOW))
        self.assertEqual(public.coin_slugs([LOS, DOBAR]), {DOBAR: "dobar"})

    def test_trazilica_samo_po_adresi(self):
        from ui import search
        c = sqlite3.connect(self.f("hype.db"))
        c.execute("CREATE TABLE hype_signals (token, symbol, name, url, ts)")
        c.executemany("INSERT INTO hype_signals VALUES (?,'LOS','n',NULL,?)", [(LOS, NOW), (DOBAR, NOW)])
        c.commit()
        c.close()
        with mock.patch.object(search.data, "HYPE_DB", self.f("hype.db")), mock.patch.object(search, "_db", return_value=None), \
                mock.patch.object(search.data, "PAPER_DB", None):
            self.assertEqual([t["mint"] for t in search.tokens("LOS")], [DOBAR])
            self.assertEqual([(t["mint"], t["oprez"]) for t in search.tokens(LOS)], [(LOS, True)])


class Tekst(unittest.TestCase):
    def test_novost_i_pravilo(self):
        with open(os.path.join(ROOT, "share", "novosti.json"), encoding="utf-8") as f:
            x = next(x for x in json.load(f) if x["naslov"] == "Namješteni tokeni više nisu na stranici")
        self.assertEqual(set(x), {"datum", "naslov", "tekst", "naslov_en", "tekst_en"})
        self.assertNotRegex((x["tekst"] + x["tekst_en"]).lower(), "honeypot|prevar|scam|jupiter|rugcheck|[a-z]_[a-z]")
        with open(os.path.join(ROOT, "CLAUDE.md"), encoding="utf-8") as f:
            self.assertTrue(re.search(r"25\.12\., vlasnik: „Njih treba kompletno izbaciti", f.read()))


if __name__ == "__main__":
    unittest.main()
