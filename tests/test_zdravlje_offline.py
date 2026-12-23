"""Offline tests of the health rule (23.12., kvaliteta/zdravlje.py, veliki/provjera.py, kvaliteta/dokaz.py): GTFS's real
facts of that evening as the fixture (no wallet address), known good coins, a source that is down, missing and old facts,
hysteresis, every list, the token page in both languages, the shadow record. No network."""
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

from kvaliteta import dokaz, vrata, zdravlje as Z  # noqa: E402
from ui import i18n, midcaplist, pages, pregledsvjeze, tokens  # noqa: E402
from veliki import midcap, provjera  # noqa: E402

NOW = int(time.time())
D, H = 86400, 3600
TIHO = {"log": lambda *a, **k: None}


def iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def mint(i):
    return "Ab" + "23456789ABCDEFGH"[i % 16] * 38 + "JKLM"[i // 16] + "pump"[:3]


GTFS, WIF, NOVI, STAR = mint(1), mint(2), mint(3), mint(4)


def jup(m, sym, age_d, score, kup, org=None, mcap=5e6, holders=5000, trg=3000, trg1=400, tx1=900, top=15.0, liq=4e5,
        prod=None, cijena=0.01):
    """One token as Jupiter's token search answers (a zero organic volume is left out of the answer, as there)."""
    s = {"buyVolume": kup, "sellVolume": kup if prod is None else prod, "numTraders": trg}
    if org is not None:
        s["buyOrganicVolume"] = org
    return {"id": m, "symbol": sym, "name": sym, "launchpad": "pump.fun", "holderCount": holders, "mcap": mcap, "fdv": mcap,
            "usdPrice": cijena, "liquidity": liq, "organicScore": score, "createdAt": iso(NOW - age_d * D), "tags": ["unknown"],
            "firstPool": {"createdAt": iso(NOW - age_d * D)}, "audit": {"topHoldersPercentage": top}, "stats24h": s,
            "stats1h": {"numTraders": trg1, "numBuys": tx1 // 2, "numSells": tx1 - tx1 // 2}}


# GTFS, 23.12. 21:39 UTC: the numbers of Jupiter's answer
def gtfs(m=GTFS, **k):
    x = jup(m, "GTFS", 1.24, 0, 5225638.3, 49.3154, mcap=168148768.9, holders=1946, trg=1610, trg1=11, tx1=862,
            top=5.4392, liq=415814.5, prod=5106508.8, cijena=0.16815)
    x.update(k)
    return x


def rugcheck(iznosi, rizici=()):
    return {"topHolders": [{"address": f"A{i}", "owner": f"O{i}", "uiAmount": x} for i, x in enumerate(iznosi)],
            "markets": [{"pubkey": "P1"}], "knownAccounts": {"O1": {"type": "AMM"}, "O0": {"type": "CREATOR"}},
            "risks": [{"name": r, "level": "warn"} for r in rizici]}


# its 20 largest accounts: the creator, the pool, then 18 wallets with the same amount
RC_GTFS = rugcheck([49904567.8, 2487532.2] + [498345.95 + i for i in range(18)],
                   ("High market cap per holder", "High holder correlation"))
RC_OK = rugcheck([9e6, 5e7, 7.1e6, 5.2e6, 4e6, 3.3e6, 2.9e6, 2.2e6, 1.9e6, 1.5e6, 1.2e6, 1e6, 9e5, 7e5, 6e5, 5e5, 4e5])


def cinj(t, rc=RC_OK, now=NOW, **k):
    c = {**(Z.iz_jupitera(t) or {}), "jup_ts": now}
    if rc:
        c.update(Z.iz_rugchecka(rc), rc_ts=now)
    c.update(k)
    return c


class Pravilo(unittest.TestCase):
    def test_gtfs_izgleda_namjesteno(self):
        p = Z.presudi(cinj(gtfs(), RC_GTFS), NOW)
        self.assertEqual((p.ishod, p.kod), (Z.NEZDRAV, Z.NAMJESTENO))
        self.assertEqual(p.znakovi, ("jednaki", "bez_kupaca", "malo_trgovaca", "po_vlasniku"))
        self.assertTrue(vrata.presudi(vrata.iz_jupitera(gtfs()), strogo=False).ok)   # why this rule had to exist
        # each source alone is enough: Jupiter in the first hours, RugCheck when Jupiter is silent
        self.assertEqual(Z.presudi(cinj(gtfs(), None), NOW).kod, Z.NAMJESTENO)
        self.assertEqual(Z.presudi({**Z.iz_rugchecka(RC_GTFS), "rc_ts": NOW, "rodjen": NOW - D}, NOW).kod, Z.NAMJESTENO)

    def test_poznati_dobri_coini_ostaju(self):
        # the facts of 23.12.: old coins are not judged, young ones with real buyers pass, a low share alone is no reason
        for ime, dana, ocj, kup, org in (("WIF", 1100, 87, 4e6, 9e5), ("GOAT", 800, 60, 9e5, 700.0),
                                         ("BLACKCOIN", 200, 0, 2e4, None), ("mihao", 45, 74, 6e5, 9e4),
                                         ("nizak udio", 30, 41, 9e5, 100.0)):
            p = Z.presudi(cinj(jup(WIF, ime, dana, ocj, kup, org)), NOW)
            self.assertEqual((ime, p.ishod, p.kod), (ime, Z.ZDRAV, None))

    def test_samo_bez_kupaca_i_u_rukama(self):
        p = Z.presudi(cinj(jup(NOVI, "x", 20, 0, 5e4)), NOW)
        self.assertEqual((p.ishod, p.kod, p.znakovi), (Z.NEZDRAV, Z.BEZ_KUPACA, ("bez_kupaca",)))
        p = Z.presudi(cinj(jup(NOVI, "x", 1, 40, 5e4, 2e4, top=99.4)), NOW)
        self.assertEqual((p.ishod, p.kod), (Z.NEZDRAV, Z.U_RUKAMA))

    def test_bez_podataka_nikad_zdrav(self):
        t = jup(NOVI, "x", 5, 60, 5e5, 1e5)
        self.assertEqual(Z.presudi(cinj(t), NOW).ishod, Z.ZDRAV)
        for c in ({}, None, cinj(t, None), {**Z.iz_rugchecka(RC_OK), "rc_ts": NOW, "rodjen": NOW - 5 * D},
                  cinj(t, now=NOW - 3 * D), cinj(t, rc_ts=NOW - 8 * D), cinj(jup(NOVI, "x", 0.1, 60, 5e5, 1e5)),
                  cinj(t, ocjena=None)):
            self.assertEqual(Z.presudi(c, NOW).ishod, Z.NEPROVJEREN, c)
        self.assertIsNone(Z.iz_jupitera({"id": "a", "organicScore": 5}))
        self.assertIsNone(Z.iz_jupitera({"id": "a", "stats24h": {"buyVolume": 5}}))
        self.assertIsNone(Z.iz_rugchecka({"topHolders": [], "markets": [1]}))
        self.assertIsNone(Z.iz_rugchecka(None))

    def test_jupiter_makne_polje(self):
        svi = [jup(mint(i), "x", 5, 50, 1e5) for i in range(12)]      # nobody has an organic volume: the field is gone
        self.assertFalse(Z.polja_ima(svi))
        self.assertIsNone(Z.iz_jupitera(svi[0], Z.polja_ima(svi)))
        self.assertTrue(Z.polja_ima(svi + [jup(WIF, "WIF", 900, 80, 1e6, 2e5)]))
        for t in svi:
            t.pop("organicScore")
        self.assertFalse(Z.polja_ima(svi[:2]))

    def test_jednaki_iznosi(self):
        self.assertEqual(Z.najvise_jednakih([100, 101, 101.9, 103, 50, None, 0]), 3)
        self.assertEqual(Z.iz_rugchecka(RC_GTFS), {"jednaki": 18, "korelacija": True})
        self.assertNotIn("O", json.dumps(Z.iz_rugchecka(RC_GTFS)))    # no address is kept

    def test_histereza(self):
        dobar, los = cinj(jup(NOVI, "x", 20, 60, 5e5, 1e5)), cinj(jup(NOVI, "x", 20, 0, 5e5))
        s = Z.korak({}, dobar, NOW)
        self.assertEqual(s["ishod"], Z.ZDRAV)
        ish = []
        for i, (c, novo) in enumerate([(los, True), (los, False), (los, True), (dobar, True), (los, True), (los, True), (los, True)]):
            s = Z.korak(s, c, NOW + i, novo)
            ish.append(s["ishod"])
        # one or two bad readings, or the same one seen twice, change nothing; three in a row do
        self.assertEqual(ish, [Z.ZDRAV] * 6 + [Z.NEZDRAV])
        for h, ocek in ((1, Z.NEZDRAV), (3, Z.NEZDRAV), (8, Z.ZDRAV)):
            t = NOW + h * H
            s = Z.korak(s, {**dobar, "jup_ts": t}, t)
            self.assertEqual(s["ishod"], ocek, h)
        # equal wallets: at once
        self.assertEqual(Z.korak(s, cinj(gtfs(), RC_GTFS), NOW)["ishod"], Z.NEZDRAV)

    def test_nezdrav_ostaje_kad_izvor_padne_i_kad_ostari(self):
        s = Z.korak({}, cinj(gtfs(), RC_GTFS), NOW)
        for t in (NOW + 3 * D, NOW + 30 * D, NOW + 90 * D):      # no new reading at all; at 90 days it is an "old" token
            s2 = Z.korak(s, cinj(gtfs(), RC_GTFS), t, novo=False)
            self.assertEqual((s2["ishod"], s2["kod"]), (Z.NEZDRAV, Z.NAMJESTENO), t)

    def test_rijeci(self):
        svi = [x for p in list(Z.RAZLOG.values()) + list(Z.ZNAK.values()) + list(Z.ZASTO.values()) for x in p]
        for x in svi:
            self.assertNotRegex(x, r"\d|%|\$")
            self.assertNotRegex(x.lower(), "prevar|scam|honeypot|fraud|siguran|safe|najve\u0107e \u0161anse")
        self.assertEqual(len(Z.recenice({"znakovi": list(Z.ZNAK)}, "en")), 3)
        self.assertEqual(Z.razlog("nema"), "")


class Baza(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "midcap.db")
        env = mock.patch.dict(os.environ, {"MIDCAP_DB": self.path, "KVALITETA_DB": os.path.join(self.dir.name, "k.db")})
        env.start()
        self.addCleanup(env.stop)
        self.con = midcap.connect(self.path)
        self.addCleanup(self.con.close)
        self.p = {"midcap": self.path}

    def clan(self, i, m, sym, mcap=5e6, dana=3.0, v1h=(9000, 9000, 9000), v6=60000, kod=None):
        self.con.execute("INSERT INTO tokens (mint, id, symbol, mcap, liq, vol24, created_ts, last_ts, member) VALUES "
                         "(?,?,?,?,?,?,?,?,1)", (m, i, sym, mcap, 4e5, 3e5, int(NOW - dana * D), NOW))
        for k, v in enumerate(v1h):
            self.con.execute("INSERT INTO snap (id, ts, px, mc, liq, v1h, v6, v24, c24, c1h) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (i, NOW - k * H - 60, 0.01, mcap, 4e5, v, v6, 3e5, 5, 5))
        if kod:
            self.con.execute("INSERT INTO vrata (mint, kod) VALUES (?,?)", (m, kod))
        self.con.commit()

    def prolaz(self, odg, now=NOW, popis=(), rc=None):
        self.trazeno = []

        def dohvat(ms):
            self.trazeno.append(list(ms))
            if isinstance(odg, Exception):
                raise odg
            return [t for t in odg if t["id"] in ms]
        r = provjera.prolaz(self.con, now, dohvat=dohvat, popis=list(popis), **TIHO)
        for m, x in (rc or {}).items():
            provjera.zapisi_rc(self.con, m, x, now)
        self.con.commit()
        return r

    def standard(self):
        self.clan(1, GTFS, "GTFS", 168e6, 1.2, v6=48000)
        self.clan(2, WIF, "WIF", 100e6, 1000)
        self.clan(3, NOVI, "DOBAR", 4e6, 5)
        self.clan(4, STAR, "SPORI", 6e6, 9, v1h=(100, 9000, 9000), v6=900000)
        self.prolaz([gtfs(), jup(NOVI, "DOBAR", 5, 60, 5e5, 1e5), jup(STAR, "SPORI", 9, 60, 5e5, 1e5)],
                    rc={GTFS: RC_GTFS, NOVI: RC_OK, STAR: RC_OK})


class Prolaz(Baza):
    def test_prije_prvog_prolaza_nista_se_ne_skriva(self):
        self.clan(1, GTFS, "GTFS", 168e6, 1.2)
        d = midcaplist.load(NOW, self.p)
        self.assertEqual(([t["mint"] for t in d["tokens"]], d["provjera"], d["skriveni"]), ([GTFS], False, []))
        self.assertEqual(Z.skriveni([GTFS, "nepoznat"]), {})
        self.assertTrue(Z.smije_stvaran(GTFS, None))

    def test_ispad_od_pocetka_ne_prazni_popis(self):
        self.clan(1, NOVI, "x", dana=3)
        self.assertEqual(self.prolaz(OSError("down"))["jup"], 1)
        self.assertEqual(len(midcaplist.load(NOW, self.p)["tokens"]), 1)

    def test_popisi_i_novi(self):
        self.standard()
        d = midcaplist.load(NOW, self.p)
        self.assertEqual({t["mint"] for t in d["tokens"]}, {WIF, NOVI, STAR})
        self.assertEqual([(x["mint"], x["kod"]) for x in d["skriveni"]], [(GTFS, Z.NAMJESTENO)])
        novi = tokens.novi_popis(d, NOW, midcaplist.promet([NOVI, STAR], NOW, self.p))
        # steady trading first, although the other one trades more; the old coin is not "new"
        self.assertEqual([(x["mint"], z) for x, _r, z in novi], [(NOVI, "postojan"), (STAR, "mnogo")])
        st = vrata.stanje(GTFS, self.path)
        self.assertEqual((st["prikaz"], st["pracen"], st["kod"]), (False, True, Z.NAMJESTENO))
        self.assertTrue(vrata.stanje(WIF, self.path)["prikaz"])
        self.assertEqual(Z.skriveni([GTFS, WIF, NOVI, "nitko"]), {GTFS: Z.NAMJESTENO, "nitko": Z.NEPROVJERENO})
        # collecting and the demo's universe are untouched
        midcap._MEM["ts"] = 0.0
        self.assertEqual({x["mint"] for x in midcap.members(self.path)}, {GTFS, WIF, NOVI, STAR})

    def test_novi_clan_se_ne_pokazuje_dok_nije_provjeren(self):
        self.standard()
        m = mint(9)
        self.clan(9, m, "SVJEZ", dana=2)
        self.assertEqual({x["mint"]: x["kod"] for x in midcaplist.load(NOW, self.p)["skriveni"]}[m], Z.NEPROVJERENO)
        # it is asked for in the very next pass, alone, without waiting for the round
        r = self.prolaz([jup(m, "SVJEZ", 2, 50, 1e5, 2e4)], NOW + 90)
        self.assertEqual((r["jup"], self.trazeno), (1, [[m]]))
        self.assertIn(m, {x["mint"] for x in midcaplist.load(NOW, self.p)["skriveni"]})   # its holders are not read yet
        self.assertEqual(provjera.rc_red(self.con, NOW + 90, 2)[0][0], m)
        provjera.zapisi_rc(self.con, m, RC_OK, NOW + 90)
        self.con.commit()
        self.assertIn(m, {x["mint"] for x in midcaplist.load(NOW, self.p)["tokens"]})

    def test_ispad_jupitera(self):
        self.standard()
        for i in range(1, 6):
            self.prolaz(OSError("429"), NOW + i * 600)
            self.assertEqual(len(self.trazeno), 1)                 # one try a round, no retry
        d = midcaplist.load(NOW + 3000, self.p)
        self.assertEqual({t["mint"] for t in d["tokens"]}, {WIF, NOVI, STAR})
        self.prolaz(OSError("429"), NOW + 3 * D)                   # days without an answer: the young are unchecked again,
        d = midcaplist.load(NOW + 3 * D, self.p)                   # the established coin stays, so the list is not empty
        self.assertEqual({t["mint"] for t in d["tokens"]}, {WIF})
        self.assertEqual({x["mint"]: x["kod"] for x in d["skriveni"]},
                         {GTFS: Z.NAMJESTENO, NOVI: Z.NEPROVJERENO, STAR: Z.NEPROVJERENO})

    def test_broj_zahtjeva(self):
        for i in range(30):
            self.clan(i + 1, mint(i), f"T{i}", dana=5)
        self.clan(99, "Wif" + "2" * 38, "WIF", dana=900)
        odg = [jup(mint(i), f"T{i}", 5, 50, 1e5, 2e4) for i in range(30)]
        n = sum(self.prolaz(odg, NOW + k * 90, popis=[f"P{j}" for j in range(80)])["jup"] for k in range(0, 40))
        self.assertLessEqual(n, 14)                                 # an hour: six or seven rounds of two requests
        self.assertNotIn("Wif" + "2" * 38, [m for z in self.trazeno for m in z])       # old coins cost nothing

    def test_token_s_popisa(self):
        a, b, c = mint(20), mint(21), mint(22)
        self.prolaz([gtfs(a), jup(b, "OK", 4, 60, 5e5, 1e5), jup(c, "MRTAV", 4, 60, 100, 50)], popis=[a, b, c],
                    rc={a: RC_GTFS, b: RC_OK, c: RC_OK})
        self.assertEqual(Z.skriveni([a, b, c]), {a: Z.NAMJESTENO, c: vrata.BEZ_TRGOVANJA})
        self.assertEqual(Z.nezdravi([a, b, c]), {a})
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM tokens").fetchone()[0], 0)   # it does not become a member

    def test_kolektor_zove_provjeru(self):
        zv = []
        self.clan(1, NOVI, "DOBAR", dana=5)
        with mock.patch.dict(midcap.FETCH, {"jup_tokens": lambda ms: zv.append(ms) or [jup(NOVI, "DOBAR", 5, 60, 5e5, 1e5)],
                                            "popisi": [], "rugcheck": lambda m: RC_OK, "dex_tokens": lambda ms: [],
                                            "discover": dict}), \
                mock.patch.object(midcap, "candles", return_value=0), mock.patch.object(midcap, "xmom_pass", return_value=0):
            red = []
            midcap.run_pass(NOW, log=red.append, path=self.path, force=True)
        self.assertEqual(zv, [[NOVI]])
        self.assertEqual(Z.stanje(NOVI)["ishod"], Z.ZDRAV)
        self.assertTrue(any("zdravlje: 1 u redu" in x for x in red), red)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM safety").fetchone()[0], 1)


class Stranice(Baza):
    def setUp(self):
        super().setUp()
        x = mock.patch("ui.coins.top", return_value=[])
        x.start()
        self.addCleanup(x.stop)
        x = mock.patch.object(midcaplist, "paths", return_value={"midcap": self.path})
        x.start()
        self.addCleanup(x.stop)

    def test_novi_obje_strane(self):
        self.standard()
        _t, h = tokens.page({"t": "novi"}, NOW)
        self.assertNotIn(GTFS, h)
        self.assertNotIn(WIF, h)
        self.assertLess(h.index(NOVI), h.index(STAR))
        self.assertIn("Promet traje iz sata u sat.", h)
        self.assertIn("1 token skriven jer izgleda namješteno ili još nije provjeren.", h)
        self.assertIn("Trgovanje izgleda namješteno.</span> <b>1</b>", h)
        en = self.prijevod(h)
        for x in ("1 token hidden because it looks staged or has not been checked yet.", "The trading looks staged.",
                  "Trading keeps going hour after hour.", "Younger tokens that passed our check."):
            self.assertIn(x, en)
        for x in ("skriven", "provjeru", "Promet"):
            self.assertNotIn(x, en)

    def prijevod(self, h):
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_queue", lambda *a, **k: None):
                return i18n.translate(h)
        finally:
            i18n.LANG.reset(tok)

    def test_mnozina(self):
        for n, x in ((2, "2 tokena skrivena jer izgledaju"), (5, "5 tokena skriveno jer"), (21, "21 token skriven jer"),
                     (12, "12 tokena skriveno jer")):
            h = tokens.skriveno_html([{"kod": Z.NEPROVJERENO}] * n)
            self.assertIn(x, h)
            self.assertIn("hidden because", self.prijevod(h))
        self.assertEqual(tokens.skriveno_html([]), "")

    def test_prazan_popis_posteno(self):
        self.clan(1, GTFS, "GTFS", 168e6, 1.2)
        self.clan(2, WIF, "WIF", 100e6, 1000)
        self.assertIn("Provjera novih tokena još traje.", tokens.page({"t": "novi"}, NOW)[1])
        self.prolaz([gtfs()], rc={GTFS: RC_GTFS})
        h = tokens.page({"t": "novi"}, NOW)[1]
        self.assertIn("Danas nema novih tokena koji su prošli provjeru.", h)
        self.assertIn("1 token skriven", h)
        self.assertIn(WIF, tokens.page({"t": "najveci"}, NOW)[1])

    def test_skocili_samo_praceni_i_zdravi(self):
        self.standard()
        ps = [{"eid": i, "token": m, "symbol": "S", "t0": NOW - D, "peak_ts": NOW, "pct": 50, "peak_mc": 5e6, "tier": "pumpa2",
               "groups": 0} for i, m in enumerate((GTFS, WIF, "davno-mrtav"))]
        with mock.patch.object(midcaplist, "pumps", return_value=ps):
            d = midcaplist.load(NOW, self.p)
        self.assertEqual(([x["token"] for x in d["pumps"]], d["pumps_skriveno"]), ([WIF], 2))
        self.assertIn("Skokova drugih tokena", tokens.page({"t": "skok"}, NOW, d)[1])

    def test_pozivi_i_kupnje(self):
        self.standard()
        kol, hype = (os.path.join(self.dir.name, x) for x in ("kol.db", "hype.db"))
        c = sqlite3.connect(kol)
        c.execute("CREATE TABLE calls (handle, token, ts, mcap0, r1h, symbol, kind)")
        c.execute("CREATE TABLE snaps (token, mcap, ts)")
        c.executemany("INSERT INTO calls VALUES ('h', ?, ?, 1e6, 0, 'S', 'call')", [(m, NOW - H) for m in (GTFS, NOVI, "nitko")])
        c.execute("INSERT INTO snaps VALUES ('nitko', 5e6, ?)", (NOW,))
        c.commit()
        c.close()
        c = sqlite3.connect(hype)
        c.execute("CREATE TABLE chain_trades (mint, wallet, ts, side)")
        c.executemany("INSERT INTO chain_trades VALUES (?,?,?,'buy')", [(m, w, NOW - H) for m in (GTFS, NOVI) for w in "ab"])
        c.commit()
        c.close()
        p = {"midcap": self.path, "kol": kol, "hype": hype}
        self.assertEqual([x["mint"] for x in pregledsvjeze.pozivi(NOW, p, {})], [NOVI])
        self.assertEqual([x["mint"] for x in pregledsvjeze.upravo_sada(NOW, p)], [NOVI])
        mic = pregledsvjeze.micu_se(midcaplist.load(NOW, p), NOW)
        self.assertNotIn(GTFS, [x["mint"] for x in mic])
        with mock.patch.object(pregledsvjeze, "paths", return_value=p):
            self.assertEqual(set(provjera.popisi(NOW)), {GTFS, NOVI, "nitko"})
        # an influencer's old calls stay readable: only a token that looks staged moves to the folded part
        sh, hi = midcaplist.split_calls([GTFS, NOVI, "nitko"], lambda x: x, NOW, p=p)
        self.assertEqual((sh, hi), ([NOVI, "nitko"], [GTFS]))

    def test_stranica_tokena(self):
        self.standard()
        with mock.patch.object(pages, "_token_status", return_value=None), \
                mock.patch("ui.evidence.live_pair", return_value=None):
            h = pages.token(GTFS, {})[1]
            dobar = pages.token(NOVI, {})[1]
        for x in ("Trgovanje izgleda namješteno", "Mnogo velikih novčanika drži gotovo jednak iznos.",
                  "The trading looks staged", "There is almost no buying by ordinary buyers."):
            self.assertIn(x, h)
            self.assertNotIn(x, dobar)
        for x in ("data-buy>", "qb-form\"", "Na popisu midcap tokena", "Šansa za skok", "Koliko dobijem natrag"):
            self.assertNotIn(x, h)
        self.assertIn("data-buy>", dobar)
        self.assertLess(h.index("tkp-oprez"), h.index("tkp-mk\""))
        self.assertNotRegex(h.lower(), "honeypot|prevara|scam")

    def test_neprovjeren_na_stranici(self):
        h = pages.zdravlje_panel({"ishod": Z.NEPROVJEREN, "kod": Z.NEPROVJERENO, "znakovi": []})
        self.assertIn("Još nije provjeren", h)
        self.assertIn("Not checked yet", h)
        self.assertEqual(pages.zdravlje_panel(None), "")
        self.assertEqual(pages.zdravlje_panel({"ishod": Z.ZDRAV}), "")

    def test_promet_ne_tvrdi_da_je_stvaran(self):
        from ui import tokenprovjere
        self.standard()
        pair = {"pairCreatedAt": (NOW - 2 * D) * 1000}
        o = {"ocjena": "stvaran", "vrsta": "", "n24": 50000, "puta": None, "prosjek": 200}
        with mock.patch("topcheck.promet.ocijeni", return_value=o), mock.patch("topcheck.promet.zabiljezi"):
            self.assertEqual(tokenprovjere.promet_html(GTFS, pair), "")
            self.assertEqual(tokenprovjere.promet_html(mint(30), pair), "")          # young and never looked at
            self.assertIn("Promet izgleda stvaran.", tokenprovjere.promet_html(NOVI, pair))

    def test_javna_stranica_i_popis(self):
        from ui import coins, public, tokenstranica
        self.standard()
        for j, x in (("hr", "izgleda namješteno"), ("en", "looks staged")):
            self.assertIn(x, tokenstranica.zdravlje_nota(GTFS, j))
            self.assertEqual(tokenstranica.zdravlje_nota(NOVI, j), "")
        self.assertNotIn("noindex", tokenstranica.zdravlje_nota(GTFS, "en"))
        red = [{"mint": m, "symbol": s, "name": s, "mcap": 5e6, "fdv": 5e6, "liq": 4e5, "vol24": 3e5, "slug": s.lower()}
               for m, s in ((GTFS, "GTFS"), (WIF, "WIF"))]
        with mock.patch.object(coins, "top", return_value=red):
            self.assertEqual([r["mint"] for r in coins.shown()], [WIF])
            self.assertEqual(len(coins.top()), 2)                                   # what the sitemap reads
        with mock.patch("tokenstranice.store.slugs_by_mint", return_value={GTFS: "gtfs", WIF: "wif"}):
            self.assertEqual(public._bez_nezdravih(["/coin/gtfs", "/coin/wif"]), ["/coin/wif"])

    def test_javni_popis_tek_drugi_put(self):
        t = [gtfs(), jup(WIF, "WIF", 900, 80, 1e6, 2e5)]
        self.assertEqual(Z.spremi_javno(t, NOW), 1)
        self.assertEqual(Z.javno_skriveni([GTFS, WIF]), set())
        Z.spremi_javno(t, NOW)
        self.assertEqual(Z.javno_skriveni([GTFS, WIF]), {GTFS})
        Z.spremi_javno([jup(GTFS, "GTFS", 1, 50, 1e6, 2e5)], NOW)
        self.assertEqual(Z.javno_skriveni([GTFS]), set())


class Dokaz(Baza):
    def test_prvi_ishod_i_naknadne_cijene(self):
        self.clan(1, GTFS, "GTFS", 168e6, 1.2)
        self.clan(3, NOVI, "DOBAR", 4e6, 5)
        dob = jup(NOVI, "DOBAR", 5, 60, 5e5, 1e5)
        self.prolaz([gtfs(), dob], rc={GTFS: RC_GTFS, NOVI: RC_OK})
        r = {m: (i, k, c) for m, i, k, c in self.con.execute("SELECT mint, ishod, kod, cijena FROM dokaz_ulaz ORDER BY ts, "
                                                             "ishod='neprovjeren' DESC")}
        self.assertEqual(r, {GTFS: (Z.NEZDRAV, Z.NAMJESTENO, 0.16815), NOVI: (Z.ZDRAV, None, 0.01)})
        # both leave tracking; a day later their prices still ride in the same request
        self.con.execute("UPDATE tokens SET member=0")
        t1 = NOW + D + 60
        self.prolaz([gtfs(usdPrice=0.2)], t1)
        self.assertEqual({m for z in self.trazeno for m in z}, {GTFS, NOVI})
        def ish(m, i, dan):
            return self.con.execute("SELECT stanje, cijena FROM dokaz_ishod WHERE mint=? AND ishod=? AND dan=?", (m, i, dan)).fetchone()
        self.assertEqual(ish(GTFS, Z.NEZDRAV, 1), ("ok", 0.2))
        self.assertEqual(ish(NOVI, Z.ZDRAV, 1), (None, None))                      # missing once is not dead yet
        self.prolaz([gtfs()], t1 + 600)
        self.assertEqual(self.trazeno, [])                                         # and not asked for again at once
        self.prolaz([gtfs(), dob], t1 + 900, popis=[GTFS])
        self.prolaz([gtfs()], t1 + 2 * H, popis=[GTFS])                            # an answer that names others: gone
        self.assertEqual(ish(NOVI, Z.ZDRAV, 1)[0], "mrtav")
        self.prolaz([gtfs()], NOW + 20 * D)
        self.assertEqual(ish(GTFS, Z.NEZDRAV, 7)[0], "propusteno")

    def test_sazetak_tek_uz_dovoljno_slucajeva(self):
        self.con.executescript(Z.SCHEMA + dokaz.SCHEMA)

        def dodaj(m, ishod, sim, ts, c1, st="ok"):
            self.con.execute("INSERT INTO dokaz_ulaz (mint, verzija, ishod, ts, vrata_ok, simbol, cijena) VALUES (?,1,?,?,1,?,1.0)",
                             (m, ishod, ts, sim))
            self.con.execute("INSERT INTO dokaz_ishod (mint, verzija, ishod, dan, ts, stanje, cijena) VALUES (?,1,?,7,?,?,?)",
                             (m, ishod, ts, st, c1))
        for i in range(3):
            dodaj(f"z{i}", Z.ZDRAV, f"z{i}", NOW, 0.6)
            dodaj(f"n{i}", Z.NEZDRAV, f"n{i}", NOW, 0.01 if i else None, "ok" if i else "mrtav")
        dodaj("kopija", Z.NEZDRAV, "n1", NOW, 0.01)                                # the same name that day: one operator
        dodaj("z0", Z.NEZDRAV, "z0", NOW + D, 0.6)                                 # shown first: it stays in that group
        self.assertIsNone(dokaz.sazetak(self.con))
        self.assertIsNone(dokaz.sazetak(self.con, min_n=4))
        s = dokaz.sazetak(self.con, min_n=3)
        self.assertEqual((s["prikazan"]["n"], s["prikazan"]["pola"], s["skriven"]["n"], s["skriven"]["pao90"]), (3, 1.0, 3, 1.0))


class Novosti(unittest.TestCase):
    def test_unos(self):
        with open(os.path.join(ROOT, "share", "novosti.json"), encoding="utf-8") as f:
            x = next(x for x in json.load(f) if x["naslov"] == "Na popisima su samo provjereni tokeni")
        self.assertEqual(set(x), {"datum", "naslov", "tekst", "naslov_en", "tekst_en"})
        self.assertNotRegex((x["tekst"] + x["tekst_en"]).lower(), "honeypot|prevar|scam|jupiter|rugcheck")


if __name__ == "__main__":
    unittest.main()
