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
OD = NOW - 20 * 86400          # the staged token was found then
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
        c.executemany("INSERT INTO zdravlje (mint, ishod, kod, od) VALUES (?,?,?,?)",
                      [(LOS, Z.NEZDRAV, Z.NAMJESTENO, OD), (DOBAR, Z.ZDRAV, None, OD)])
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

    def test_bez_sql_ulaz_gleda_trenutak_ulaza(self):
        c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.execute("CREATE TABLE t (token, opened_ts)")
        c.executemany("INSERT INTO t VALUES (?,?)", [(LOS, OD - 1), (LOS, OD), (LOS, NOW), (DOBAR, NOW), (None, NOW)])
        self.assertEqual(c.execute("SELECT COUNT(*) FROM t WHERE 1=1" + Z.bez_sql_ulaz()).fetchone()[0], 3)
        veliko = {"%040d" % i: OD for i in range(25000)}
        with mock.patch.object(Z, "_svi", return_value=(veliko, True)):   # many flagged tokens: still one statement
            self.assertEqual(c.execute("SELECT COUNT(*) FROM t WHERE 1=1" + Z.bez_sql_ulaz()).fetchone()[0], 5)

    def test_zakljucana_baza_ne_drzi_petlju(self):
        c = sqlite3.connect(self.f("midcap.db"), isolation_level=None)
        self.addCleanup(c.close)
        self.assertEqual(Z.nezdravi_svi(), {LOS})
        c.execute("BEGIN EXCLUSIVE")
        t = time.time()
        self.assertEqual(Z.ulaz(LOS), (None, "neprovjeren"))      # the demo goes on
        self.assertEqual(Z.nezdravi_svi(now=NOW + 500), {LOS})    # the last answer
        self.assertLess(time.time() - t, 2.5)
        c.execute("ROLLBACK")
        self.assertEqual(Z.ulaz(LOS)[1], "nezdrav")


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
        c.execute("CREATE TABLE range_rounds (user, token, status, pnl_usd, ret, levels, opened_ts)")
        from trade import settings
        c.executemany("INSERT INTO range_rounds VALUES (?,?,'closed',1,0.1,'{}',?)",
                      [(settings.PAPER_USER, m, NOW) for m in (LOS, DOBAR, NOVI)])
        c.commit()
        c.close()
        self.assertEqual(gate.proof(path=self.f("l.db"))["n"], 2)
        self.ozdravi()     # nothing was deleted: healthy again = counted again
        self.assertEqual(gate.proof(path=self.f("l.db"))["n"], 3)

    def test_gubitak_prije_oznake_ostaje_u_dokazu(self):
        """A losing follow must not pass its proof because its losers were flagged afterwards."""
        import run_trade
        from league import copy, store
        con = store.connect(self.f("league.db"))
        self.addCleanup(con.close)
        copy.ensure(con)
        los = ["C%039d" % i + "pump" for i in range(15)]
        dob = ["D%039d" % i + "pump" for i in range(25)]

        def trade(tok, ret, ts):
            con.execute("INSERT INTO trades (user, token, symbol, opened_ts, closed_ts, status, size_usd, pnl_usd, follow_id, "
                        "zdravlje) VALUES ('a',?,'X',?,?,'closed',10,?,1,'neprovjeren')", (tok, ts, ts + 60, 10 * ret))
        for i, t in enumerate(dob):
            trade(t, 0.15 + i / 1000, NOW - 5000)
        for t in los:
            trade(t, -0.40, NOW - 5000)
        con.commit()
        self.assertFalse(copy.proven(con, 1))
        c = sqlite3.connect(self.f("midcap.db"))
        c.executemany("INSERT INTO zdravlje (mint, ishod, od) VALUES (?,?,?)", [(t, Z.NEZDRAV, NOW - 100) for t in los])
        c.commit()
        self.zaboravi()
        self.assertTrue(set(los) <= Z.nezdravi_svi())
        self.assertFalse(copy.proven(con, 1))
        self.assertIn("bez dokaza", run_trade._no_proof(con, 1))
        self.assertEqual(len(copy.follow_results(con)[1]["rets"]), 40)
        c.execute("UPDATE zdravlje SET od=? WHERE mint=?", (NOW - 6000, los[0]))    # found before the entry: out
        c.commit()
        c.close()
        self.zaboravi()
        self.assertEqual(len(copy.follow_results(con)[1]["rets"]), 39)

    def test_dokazi_pitaju_trenutak_ulaza(self):
        for f in ("league/copy", "veliki/live", "veliki/ucenik", "veliki/istrazivac", "konsenzus/live", "oscilator/live",
                  "momentum/gate", "rangedca/gate", "fast/paper", "fast/sources", "proposals/paper", "proposals/build",
                  "kol/precall", "insajderi/live", "insajderi/pp_live", "wallets/kopija_demo", "wallets/kopirljivost",
                  "wallets/cekanje", "veliki/replay", "report/midcap"):
            with open(os.path.join(ROOT, f + ".py"), encoding="utf-8") as x:
                s = x.read()
            self.assertNotRegex(s, r"zdravlje\.(bez_sql\(|bez\(|nezdravi_svi\()", f)
            self.assertRegex(s, r"zdravlje\.(bez_sql_ulaz|nezdrav_od)\(", f)

    def test_nauceno_ne_uci_ali_ocjenjuje(self):
        from veliki import nauceno, sjena
        D, d0 = 86400, NOW // 86400 - 30
        prof = next(iter(sjena.PROFILES))
        rows = [{"token": t, "opened_ts": (d0 + d) * D + 60, "closed_ts": (d0 + d) * D + 600, "profil": prof, "ret": r,
                 "band": "a"} for d in range(20) for t, r in ((DOBAR, 0.02), (LOS, -0.05))]
        od = (d0 + 19) * D + 3600                 # found after its last entry
        mark = [{**r, "nezdrav_od": od} if r["token"] == LOS else dict(r) for r in rows]
        a, b = nauceno.Model(), nauceno.Model()
        ra = nauceno.learn([dict(r) for r in rows], model=a, now=NOW)
        rb = nauceno.learn(mark, model=b, now=NOW)
        self.assertEqual((ra["all"], ra["picked"]), (rb["all"], rb["picked"]))      # the proof does not move
        self.assertEqual((a.tot[prof][0], b.tot[prof][0], rb["nezdravi"], rb["not_closed"]), (40, 20, 20, 0))
        self.assertAlmostEqual(b.base(prof), 0.02)   # the live model learned from the healthy

    def test_povijesni_test_zadrzi_ulaze_prije_oznake(self):
        from veliki import replay
        trs = lambda: {k: [{"ts": OD - 60, "ret": -0.2}, {"ts": OD + 60, "ret": 0.3}] for k in (replay.BASE_KEY, "risk_off")}  # noqa: E731
        vidi = {}

        def wf(per, split, *a, **k):
            vidi.update(per)
            raise RuntimeError("dosta")
        bar = [(OD - 900 * i, 1, 1, 1, 1, 1) for i in range(5000, 0, -1)]
        row = {"mint": LOS, "symbol": "L", "liq": 1e6, "dex": None}
        with mock.patch.object(replay, "tokens", return_value=([row], 0, 0)), \
                mock.patch.object(replay, "bars", return_value=bar), \
                mock.patch.object(replay, "facts_of", return_value={"liq_day": {}, "liq": 1e6}), \
                mock.patch.object(replay, "simulate_token", side_effect=lambda *a, **k: trs()), \
                mock.patch.object(replay, "tags_of", return_value={}), \
                mock.patch.object(replay, "walk_forward", side_effect=wf), self.assertRaisesRegex(RuntimeError, "dosta"):
            replay.compute(None, NOW, [], macro_days={}, sol=150, tx=0.0001)
        self.assertEqual([x["ts"] for x in vidi[replay.BASE_KEY]], [OD - 60])

    def test_novcanici(self):
        from wallets import kopirljivost as K
        eps = K._slim([K._ep(LOS, NOW), K._ep(DOBAR, NOW)])
        prije = K._slim([K._ep(LOS, OD - 5)])
        with mock.patch.object(K, "_iter_wallet_signals", return_value=iter([("w", prije)])):
            self.assertEqual(len(K.wallet_signals({}, 0, NOW)["w"]), 1)      # bought before anybody could know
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

    def test_zakljucana_baza_ne_otvara_stranice(self):
        from ui import zatvoreno
        self.assertIn("los", zatvoreno.closed())
        c = sqlite3.connect(self.f("midcap.db"), isolation_level=None)
        self.addCleanup(c.close)
        c.execute("BEGIN EXCLUSIVE")
        t = time.time()
        self.assertIn("los", zatvoreno.closed(now=NOW + 500))          # the last known list stays
        self.zaboravi()                                                # a process that has just started
        self.assertEqual(zatvoreno.closed(), frozenset())
        self.assertLess(time.time() - t, 3)
        c.execute("ROLLBACK")
        self.assertIn("los", zatvoreno.closed(now=time.time() + zatvoreno.PONOVI_S + 1))   # not kept for a minute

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


class SpremljenaStranica(Baza):
    """The main pages are answered from a stored copy, also hours old: the rule holds there too."""
    M = "href=\"/token/%s\""

    def test_oznacen_poslije_kopije(self):
        import gzip
        import run_ui
        def red(m):
            return f'<li><a class="ms-row" {self.M % m}>red</a></li>'
        def tr(m):
            return f'<tr><td><a {self.M % m} translate=no>S</a></td><td>1</td></tr>'
        kol = '<li><a class="ms-row" href="/kol/ana">ana</a> zove <a %s>S</a></li>'
        body = ("<main><!--pg-open-->x<!--/pg-open--><ul>" + red(DOBAR) + red(LOS) + kol % (self.M % LOS) + "</ul><table>"
                + tr(LOS) + tr(NOVI) + "</table>"
                + f'<ul><li><div class="ms-row ms-tap" data-mint="{LOS}">z</div></li></ul></main>')
        cisto = ("<main><!--pg-open-->x<!--/pg-open--><ul>" + red(DOBAR)
                 + '<li><a class="ms-row" href="/kol/ana">ana</a> zove </li></ul><table>' + tr(NOVI)
                 + "</table><ul></ul></main>")
        gz = gzip.compress(body.encode())
        self.assertEqual(run_ui.without_staged(None, gz, OD - 3600), (cisto.encode(), None))
        self.assertEqual(run_ui.without_staged(None, gz, NOW), (None, gz))                   # built after the verdict
        self.assertEqual(run_ui.without_staged(None, gz, NOW, disk=True)[0], cisto.encode())   # maybe older code
        with mock.patch.object(run_ui.gzip, "decompress", side_effect=AssertionError):       # nothing new: no work
            self.assertEqual(run_ui.without_staged(None, gz, NOW), (None, gz))
        ok = gzip.compress(red(DOBAR).encode())
        self.assertEqual(run_ui.without_staged(None, ok, OD - 3600), (None, ok))

    def test_posluzitelj_ga_pita(self):
        import inspect
        import run_ui
        src = inspect.getsource(run_ui.Handler._do_get)
        self.assertLess(src.index("without_staged(raw, gz, ts, disk)"), src.index("with_open_real(raw, gz)"))

    def test_gumb_i_ikone_idu_s_poveznicom(self):
        """A real tlink() after a caller's link: no trace of the address stays, and the caller's row does."""
        import run_ui
        from ui.html import ext_icons, tlink
        def red(m, dodatak=""):
            return f'<tr><td><a href="/kol/ana">ana</a></td><td>{tlink(m, "S") + dodatak}</td><td>5</td></tr>'
        body = "<table>" + red(LOS) + red(DOBAR) + red(LOS, "<b>x</b>") + "</table>"
        out = run_ui.without_staged(body.encode(), None, OD - 3600)[0].decode()
        prazan = '<tr><td><a href="/kol/ana">ana</a></td><td>%s</td><td>5</td></tr>'
        self.assertEqual(out, "<table>" + prazan % "" + red(DOBAR) + prazan % "<b>x</b>" + "</table>")
        oznake = f'<p><a href="/kol/ana">ana</a> <a href="/token/{LOS}">S</a> {ext_icons(LOS, labels=True)}</p>'
        self.assertEqual(run_ui.without_staged(oznake.encode(), None, OD - 3600)[0],
                         b'<p><a href="/kol/ana">ana</a> </p>')

    def test_mnogo_oznacenih_ne_usporava(self):
        """The search for a row's start never goes back over the whole page."""
        import run_ui
        from ui.html import tlink
        abc = "123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
        ms = ["Ab" + abc[i // 33 % 33] + abc[i % 33] + "x" * 36 + "pump" for i in range(600)]
        body = ("<main><p>" + "x" * 1_500_000 + "</p>" + "".join(f"<p>{tlink(m, 'S')}</p>" for m in ms) + "</main>").encode()
        with mock.patch.object(Z, "nezdrav_od", return_value=dict.fromkeys(ms, NOW)):
            t = time.process_time()
            out = run_ui.without_staged(body, None, OD)[0]
            self.assertLess(time.process_time() - t, 1.0)     # over 1.5 s with the search over the whole page
        self.assertNotIn(b"/token/", out)
        self.assertNotIn(b"data-m=", out)

    def _odgovor(self, path, body):
        import gzip
        import run_ui
        from ui import pagecache
        h = run_ui.Handler.__new__(run_ui.Handler)
        h.path, h.headers, h.asistent, h.user, h.role, h.lang = path, {}, False, "Jure", "admin", "hr"
        poslano = []
        h._send = lambda code, raw=b"", *a, gz=None, **k: poslano.append(raw if raw is not None else gzip.decompress(gz))
        star = lambda *a, **k: (200, None, gzip.compress(body.encode()))    # noqa: E731 - a copy from before the verdict
        with mock.patch.object(run_ui, "AUTH", False), mock.patch.object(pagecache, "get", star), \
                mock.patch.object(pagecache, "served", return_value=(OD - 3600, False)):
            h._do_get()
        return poslano[0].decode()

    def test_i_ostale_stranice_gube_oznaceni_token(self):
        """Their copies are answered for hours too, so the cut is not only for the main pages."""
        body = f'<main><ul><li><a {self.M % LOS}>S</a></li><li><a {self.M % DOBAR}>D</a></li></ul></main>'
        for p in ("/korelacije?arhiva=1", "/dugorocno", "/kol/ana", "/wallet/w1", "/provjera-ruga"):
            out = self._odgovor(p, body)
            self.assertNotIn(LOS, out, p)
            self.assertIn(DOBAR, out, p)
        # its own page, the search by exact address and the demo account's open positions show it when built anew too
        for p in ("/token/" + LOS, "/trazi?q=" + LOS, "/paper?arhiva=1"):
            self.assertIn(LOS, self._odgovor(p, body), p)

    def test_kopirljivost_redci_ranije_noci(self):
        """A resumed pass keeps the rows of earlier nights; those of a token already staged at the entry are left out."""
        from wallets import kopirljivost as K
        con = K.connect(self.f("kop.db"))
        self.addCleanup(con.close)
        K._kv(con, "rad", {"hi": NOW - 3600, "done": 0})
        con.executemany("INSERT INTO kp_rad VALUES ('novcanik','w',5,?,?,?,0.03,1,NULL,NULL)",
                        [(LOS, OD + 4, 1.0), (LOS, OD + 5, 9.0), (DOBAR, OD + 9, 2.0)])
        con.commit()
        res, _meta = K.compute({}, NOW, work=con)
        self.assertEqual((res[("novcanik", "w")][5]["n"], res[("novcanik", "w")][5]["mean"]), (2, 1.5))


class SvjezeStranice(Baza):
    """A page built now names the staged token nowhere either: not in the folded calls, not among a wallet's jumps."""

    def test_pozivi_kod_influencera(self):
        from kol import store as kstore
        from ui import kol
        p = self.f("kol.db")
        con = kstore.connect(p)
        self.addCleanup(con.close)
        for i, m in enumerate((LOS, DOBAR, LOS)):
            con.execute("INSERT INTO calls (tweet_id, token, handle, ts, url, text, kind, first_by_kol, mcap0, symbol) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)", (f"t{i}", m, "ana", NOW - i * 60 - 60, "https://x.com/a/status/1",
                                                          "x", "call", 1, 1e6, "SIM" + m[2]))
        con.commit()
        con.row_factory = sqlite3.Row
        with mock.patch("ui.midcaplist.split_calls", lambda rows, key: ([], list(rows))), \
                mock.patch.dict(os.environ, {"KOL_DB": p}):
            for h in (str(kol._recent_html(con, {}, NOW)), kol.calls_table(con), str(kol._last_calls(con, "ana", NOW))):
                self.assertNotIn(LOS, h)
                self.assertNotIn("SIM" + LOS[2], h)
                self.assertIn(f"/token/{DOBAR}", h)
                self.assertIn("još 3 poziva", h)                 # the count is of all of them
                self.assertIn("Bez 2 poziva na tokene koji izgledaju namješteno.", h)
            con.execute("DELETE FROM calls WHERE token = ?", (DOBAR,))
            h = kol.calls_table(con)
            self.assertIn("Bez 2 poziva", h)
            self.assertNotIn("<table", h.split("kl-dead")[1])    # no empty table in the fold

    def test_skokovi_i_pracenje_novcanika(self):
        from ui import novkartice as K
        def skok(m, i):
            return {"token": m, "symbol": "SIM" + m[2], "t0": NOW - i * 86400, "sol_in": 1.0, "sol_out": 2.0, "sold_into": 1,
                    "mcap0": 2e6, "peak_mc": 8e6, "tier": "pumpa2"}
        g = {"owner": "o", "members": ["w"], "last_seen": NOW}
        f = {"n": 2, "wins": 1, "mean": 0.1, "open": 0, "last": [("SIM" + LOS[2], LOS, 0.2, NOW), ("D", DOBAR, 0.1, NOW)]}
        s = K.stats(g, [skok(LOS, 1), skok(DOBAR, 2)], follow=f, now=NOW)
        h = K.more_html(g, s, NOW)
        self.assertNotIn(LOS, h)
        self.assertNotIn("SIM" + LOS[2], h)
        self.assertEqual(h.count(f"/token/{DOBAR}"), 2)
        self.assertIn("Prikazano 1 od 2 tokena", h)
        self.assertEqual((s["n"], s["profit"]), (2, 2.0))        # his figures still count every token
        h = K.more_html(g, K.stats(g, [skok(LOS, 1)], now=NOW), NOW)
        self.assertIn("izgledaju namješteno, pa ih ne prikazujemo", h)
        self.assertNotIn("još nisu spremljeni", h)

    def test_pozicije_novcanika(self):
        from ui import pages
        def poz(m):
            return {"mint": m, "status": "open", "first_buy": NOW - 60, "last_ts": NOW, "cost": 1.0, "roi": 0.1, "unrealized": 0.5}
        w = {"wallet": "w", "stats": {}, "labels": []}
        with mock.patch.object(pages, "_positions", return_value=({m: poz(m) for m in (LOS, DOBAR)}, {})), \
                mock.patch.object(pages, "_syms_for", return_value={}):
            h = str(pages._wallet_sub("pozicije", "w" * 40, w, None)[1])
        self.assertNotIn(LOS, h)
        self.assertIn(f"/token/{DOBAR}", h)
        self.assertIn("2 pozicije, od toga 2 otvorene", h)
        self.assertIn("Bez 1 pozicija na tokenima koji izgledaju namješteno.", h)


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
