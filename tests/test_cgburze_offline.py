"""28.12.2026.: funding and open interest from one CoinGecko call an hour (makrosit/oklade.py) in the shapes the macro cards already read (makrosit/cgburze.py). No network."""
import json
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from makrosit import cgburze as B, collect as C, oklade as O, tumac as T  # noqa: E402
from tests import prekidaci, test_makrosit_offline as TM  # noqa: E402

NOW, H, D = TM.NOW, 3600, 86400
STVARNI = json.loads(TM.fx("cg_derivatives.json"))           # a real answer of 4 December, trimmed


def odgovor(now=NOW, faktor=1.0):
    """The real rows of Bitcoin and Ether, with Solana on three exchanges and on one whose funding runs by the hour."""
    out = [{**x, "last_traded_at": now - 60, "open_interest": (x["open_interest"] or 0) * faktor} for x in STVARNI if x["coin_id"] in ("bitcoin", "ethereum")]
    vz = {**out[0], "coin_id": "solana", "index_id": "SOL", "index": 60.0}
    for ex, m, fr, oi in (("binance_futures", "Binance (Futures)", 0.012, 9e8), ("bybit", "Bybit (Futures)", 0.008, 4e8), ("okex_swap", "OKX (Futures)", 0.01, 2e8),
                          ("kraken_futures", "Kraken (Futures)", 0.0004, 1e8)):
        out.append({**vz, "exchange_id": ex, "market": m, "symbol": "SOLUSDT", "funding_rate": fr, "open_interest": oi * faktor})
    return out


class Osnova(TM.Base):
    odg = staticmethod(odgovor)

    def baza(self, sati, svaki=1):
        """`sati` hours of both sources in one database, and one pass of the old ones."""
        C._get, C.cg = TM.Net(), lambda p: self.odg(self.t, 1 + 0.001 * ((self.t // H) % 50)) if p == O.PATH else TM._cg(p)
        con = C.connect(self.db)
        with prekidaci.sve():
            for k in range(sati - 1, -1, -svaki):
                self.t = NOW - k * H
                C.tick(con, now=self.t, night=False, only=["hyperliquid", "cg_perp"] + (["binance", "okx", "bybit", "povijest", "okx_fhist"] if k == 0 else []), log=None)
        con.close()

    def slika(self, now=NOW, **izvori):
        with prekidaci.samo(novo=("funding",), **izvori):
            m = T.snapshot(now, self.db, self.mdb, "app")
            return m, T.cards(m, "hr"), T.cards(m, "en")


class Citanje(Osnova):
    def test_jedan_poziv_na_sat(self):
        self.assertEqual(O.PATH.count("?"), 1)
        self.assertIn("per_page=250", O.PATH)            # the page of 100 (the default since 20 Nov) could cut Solana off
        self.assertEqual([k for k, v in C.SOURCES.items() if k.startswith("cg_") and v[0] == H], ["cg_perp"])

    def test_samo_poznate_burze_daju_funding(self):
        self.baza(1)
        con = C.ro(self.db)
        self.addCleanup(con.close)
        s = B.sada(con, NOW)
        self.assertAlmostEqual(s["BTC"]["binance_futures"][1], 0.00004591)              # percent there: 0.004591 % for eight hours, of the largest contract
        self.assertIn("kraken_futures", s["SOL"])                                       # counted among the bets ...
        m, _hr, _en = self.slika()
        self.assertEqual(set(m["funding"]["SOL"]), {"binance", "bybit", "okx", "hyperliquid"})      # ... but its funding is of another period

    def test_pola_odgovora_ne_postaje_brojka(self):
        self.odg = lambda t, f: [x for x in odgovor(t, f) if x["coin_id"] != "solana"]
        self.baza(1)
        con = C.ro(self.db)
        self.addCleanup(con.close)
        self.assertEqual(B.sada(con, NOW), {})
        self.assertIn("nema SOL", con.execute("SELECT err FROM snap WHERE src='cg_perp'").fetchone()[0])


    def test_jedna_kriva_brojka_ne_ide_na_stranicu(self):
        """28.12., seen in the first live answer: Binance lists a contract of Ether against Bitcoin, its index is in bitcoins (0.0318), and 44 million dollars divided by it are 1.4 billion
        Ethers. Everybody else fell under the 1 % line and the page would have said 2,141 billion dollars. Whether the reader of the list knows that contract or not, the page never does."""
        cudan = {"market": "Binance (Futures)", "symbol": "ETHBTC", "index_id": "ETH", "coin_id": "ethereum", "exchange_id": "binance_futures", "price": "1539.94", "contract_type": "perpetual",
                 "index": 0.03180049, "basis": 0.0, "funding_rate": 0.0, "open_interest": 44072985.83, "volume_24h": 6473654.3}
        self.baza(2)
        con = C.ro(self.db)
        dobro = B.sada(con, NOW)
        con.close()
        os.remove(self.db)
        self.odg = lambda t, f: odgovor(t, f) + ([{**cudan, "last_traded_at": t}] if t == NOW else [])
        self.baza(2)
        con = C.ro(self.db)
        self.addCleanup(con.close)
        s = B.sada(con, NOW)
        self.assertEqual(set(s["ETH"]), set(dobro["ETH"]))
        self.assertAlmostEqual(sum(v[0] for v in s["ETH"].values()) / sum(v[0] for v in dobro["ETH"].values()), 1, delta=.02)

    def test_krivo_ocitanje_je_greska_a_ostaje_zadnje_dobro(self):
        self.baza(2)
        con = C.connect(self.db)
        self.addCleanup(con.close)
        prije = B.sada(con, NOW)
        def krivo(now, con):
            con.executemany("INSERT INTO okl VALUES (?,?,?,?,?,?,?)", [(now, c, ex, 1e9, 0.0, None, None) for c, ex in (("BTC", "binance_futures"), ("BTC", "bybit"), ("SOL", "bybit"), ("SOL", "okex_swap"),
                                                                                                                     ("ETH", "binance_futures"))])
            return {c: {"n": 1, "oi": 1e9} for c in ("BTC", "ETH", "SOL")}
        with mock.patch.object(O, "src_cg_perp", krivo):
            with self.assertRaisesRegex(ValueError, "ETH: nema velikih burzi"):
                B.src_cg_perp(NOW + H, con)
        self.assertEqual(B.sada(con, NOW + H), prije)
        self.assertEqual(B.sada(con, NOW + O.FRESH + 1), {})                             # the last good one is not kept for ever

    def test_stara_ocitanja_se_cuvaju_i_kad_popis_ne_odgovara(self):
        """The hourly readings since 4 December exist nowhere else and are forgotten on 13 January; in December the list may refuse for days."""
        def nista(t, f):
            raise OSError("429")
        self.odg = nista
        self.baza(3)
        con = C.ro(self.db)
        self.addCleanup(con.close)
        self.assertGreaterEqual(con.execute("SELECT COUNT(DISTINCT ts) FROM okl WHERE ex='hl'").fetchone()[0], 2)       # the reading of the same pass is taken in the next one
        self.assertEqual(con.execute("SELECT COUNT(*) FROM okl WHERE ex<>'hl'").fetchone(), (0,))


class Stranica(Osnova):
    def test_stari_i_novi_jedan_uz_drugi(self):
        self.baza(2)
        with prekidaci.sve():
            stari = T.snapshot(NOW, self.db, self.mdb, "app")
        self.assertNotIn("oi_sve", stari)
        novi, hr, en = self.slika()
        self.assertEqual(set(novi["funding"]["BTC"]), {"binance", "bybit", "okx", "hyperliquid"})
        self.assertAlmostEqual(novi["funding"]["BTC"]["binance"], 0.00004591)
        self.assertNotIn("ls", hr)                                                      # accounts long to short: not in the new source, so no card instead of an old number
        self.assertIn("svim većim burzama zajedno", hr["oi"]["line"])
        self.assertIn("all larger exchanges together", en["oi"]["line"])
        self.assertIn("8 sati", hr["funding"]["sub"])
        for x in ("OKX, po danu", "Binance, Bybit"):
            self.assertNotIn(x, json.dumps(hr["oi"], ensure_ascii=False))

    def test_svaka_oklada_se_broji_jednom(self):
        """28.12. (check): Hyperliquid's open interest adds up both sides of every bet, the other exchanges count it once. Beside them and in the sum it is halved, with the new source and
        with the old ones; and the bought list has Hyperliquid too, so the sum does not take it a second time."""
        self.baza(12 * 24, 3)
        con = C.connect(self.db)
        self.addCleanup(con.close)
        sirovo = C.latest(con, "hyperliquid")[1]["BTC"]["oi_usd"]
        m, _hr, _en = self.slika()
        self.assertAlmostEqual(m["oi_now"]["BTC"]["hyperliquid"], sirovo / 2)
        with prekidaci.sve():
            stari = T.snapshot(NOW, self.db, self.mdb, "app")
        self.assertAlmostEqual(stari["oi_now"]["BTC"]["hyperliquid"], sirovo / 2)
        self.assertEqual({k: v["oi_usd"] * 2 for k, v in stari["memes"].items()}, {k: v["oi_usd"] for k, v in C.latest(con, "hyperliquid")[1].items() if k in C.MEMES})
        con.execute("INSERT INTO okl SELECT ts, coin, 'hyperliquid', 1e6, NULL, NULL, NULL FROM okl WHERE ex='binance_futures'")
        con.commit()
        self.assertAlmostEqual(self.slika()[0]["oi_sve"]["BTC"], m["oi_sve"]["BTC"])

    def test_popis_po_burzi_daje_zbroj(self):
        """28.12., seen in real numbers: the four exchanges by name were 13 of 32 billion dollars, and nothing said where the rest was."""
        self.odg = lambda t, f: odgovor(t, f) + [{**x, "exchange_id": ex, "market": ex, "last_traded_at": t - 60} for x in STVARNI[:1] for ex in ("gate_futures", "whitebit_futures")]
        self.baza(1)
        m, hr, en = self.slika()
        for c, ime in ((hr, "Ostale veće burze"), (en, "Other larger exchanges")):
            r = c["oi"]["charts"][-1]["rows"]
            self.assertEqual(r[-1]["l"], ime)
            self.assertAlmostEqual(sum(x["v"] for x in r) / m["oi_sve"]["BTC"], 1)
            self.assertNotIn("Hyperliquid", json.dumps(c, ensure_ascii=False))             # decided: "one large exchange" in the texts, so not in a list either
        self.assertIn("hyperliquid", m["funding"]["BTC"])                                  # it is in the average and in the sum all the same
        self.assertIn("Svaka burza sama objavljuje svoju brojku", hr["oi"]["what"])
        self.assertIn("Each exchange publishes its own number", en["oi"]["what"])
        with prekidaci.sve():
            stari = T.cards(T.snapshot(NOW, self.db, self.mdb, "app"), "hr")
        self.assertNotIn("Ostale veće burze", json.dumps(stari["oi"], ensure_ascii=False))       # the older block adds up only the four it reads
        self.assertTrue(stari["oi"]["sub"].startswith("Binance, Bybit, OKX i još jedna velika burza zajedno"), stari["oi"]["sub"])
        self.assertNotIn("Hyperliquid", json.dumps([stari["oi"], stari["funding"]], ensure_ascii=False))

    def test_jedno_ocitanje_velikih_igraca(self):
        """28.12. (check): 120 rich accounts held 10 % of the bets on a rise and 20 % of those on a fall of Bitcoin, the accounts with the largest bets 56 and 59 %. Beside that block the older
        card keeps only the memecoins, so one page does not say two things about the same players."""
        con = C.connect(self.db)
        self.addCleanup(con.close)
        poz = [{"coin": c, "side": "long", "usd": 9e6, "entry": 1, "liq": .5, "dist": -.1, "lev": 3, "addr": "0xaa…bb"} for c in ("BTC", "WIF")]
        C._store(con, "hl_kitovi", NOW, {"n_accounts": 120, "coins": {"BTC": {"long_usd": 1e6, "short_usd": 9e6}, "WIF": {"long_usd": 2e6, "short_usd": 0}}, "top": poz})
        x = {"px": 5e4, "oi": 1e9, "l_usd": 6e8, "s_usd": 6e8, "l_n": 9, "s_n": 9, "dolje": {k: [1e6, 1] for k in ("5", "10", "20")}, "gore": {k: [1e6, 1] for k in ("5", "10", "20")}, "naj": []}
        C._store(con, "hl_karta", NOW, {"coini": {"BTC": x}, "racuna": 9, "_iz": ["hyperliquid"]})
        with prekidaci.sve():
            self.assertEqual(set(T.snapshot(NOW, self.db, self.mdb, "app")["kitovi"]["coins"]), {"BTC", "WIF"})
        with prekidaci.sve(novo=("likvidacije",)):
            m = T.snapshot(NOW, self.db, self.mdb, "app")
        self.assertEqual((set(m["kitovi"]["coins"]), [p["coin"] for p in m["kitovi"]["top"]]), ({"WIF"}, ["WIF"]))
        for lang, naslov in (("hr", "Najveći računi na meme coinima"), ("en", "The largest accounts on meme coins")):
            c = T.cards(m, lang)["kitovi"]
            self.assertEqual(c["title"], naslov)
            self.assertNotIn("BTC", json.dumps(c["charts"]))
        m["kitovi"]["coins"] = {}                                                        # they bet on no memecoin: said, not "still being collected"
        self.assertIn("gotovo da nemaju oklada na meme coine", T.cards(m, "hr")["kitovi"]["line"])

    def test_dok_nema_svoje_proslosti_govori_hyperliquid(self):
        self.baza(12 * 24, 3)
        m, hr, en = self.slika()
        self.assertEqual(m["oi_coin"]["BTC"]["cije"], "one")
        self.assertIn("Na jednoj velikoj burzi, izraženo u bitcoinima,", hr["oi"]["now"])
        self.assertIn("Jedna velika burza, u bitcoinima, po danu", json.dumps(hr["oi"], ensure_ascii=False))
        self.assertIn("On one large exchange, counted in bitcoins,", en["oi"]["now"])
        con = C.ro(self.db)
        self.addCleanup(con.close)
        zadnji = [r[0] for r in con.execute("SELECT oi FROM okl WHERE coin='BTC' AND ex='hl' AND ts >= ?", (NOW // D * D,))]
        self.assertAlmostEqual(m["oi_coin"]["BTC"]["dani"][-1][1], sum(zadnji) / len(zadnji) / C.HL_OBJE)       # its line too counts each bet once: 22,974 bitcoins, not 45,947
        self.assertTrue(hr["oi"]["jedna"] and en["oi"]["jedna"])

    def test_dok_nema_svoje_proslosti_i_naknada_kaze_cija_je(self):
        """28.12. (check): over the 30-day line of one exchange stood "average across exchanges", and "lower than on most days" said nothing of whose days. On that day the average of all
        was 0.0053 % and that exchange's own day 0.0090 %, higher than most of its days: the number on top is compared only with its own past, once there are enough days of it."""
        self.odg = lambda t, f: (_ for _ in ()).throw(OSError("429")) if t < NOW - 8 * D else odgovor(t, f)      # as in the first days of January: a month of the one, a week of the list
        self.baza(12 * 24, 2)
        m, hr, en = self.slika()
        self.assertEqual((m["funding_cije"]["BTC"], m["funding_rang"]), ("one", {}))
        for c, crta, dana, prosjek, od in (
                (hr, "Bitcoin na jednoj velikoj burzi, dnevni prosjek po 8 sati", "većinu dana", "prosjek po 8 sati na burzama", "Prosjek svih burzi skupljamo tek od 26.11.;"),
                (en, "Bitcoin on one large exchange, daily average per 8 hours", "on most days", "average per 8 hours across exchanges", "The average of all exchanges is collected only since Nov 26;")):
            f = c["funding"]
            self.assertTrue(f["sub"].startswith(prosjek))                                  # the number on top is the average of all, the line is not
            self.assertEqual(f["charts"][0]["cap"], crta)
            self.assertGreater(len(f["charts"][0]["pts"]), 10)
            self.assertNotIn(dana, f["now"])
            self.assertTrue(f["note"].startswith(od), f["note"])
            self.assertEqual((f["level"], f["jedna"]), ("normal", False))                  # so it is no sign for the state of the market either

    def test_jedna_burza_pada_a_sve_ostale_rastu(self):
        """28.12. (check), the state of the second step until about 24 January: the one exchange a little lower, all the others +11 % in 13 days. The first screen said "fewer bets than
        usual", from an exchange that holds 4 % of them."""
        self.odg = lambda t, f: odgovor(t, 1 + .111 * (1 - (NOW - t) / (13 * D)))
        self.baza(13 * 24, 3)
        con = C.connect(self.db)
        con.execute("UPDATE okl SET oi = oi * .97 WHERE ex='hl' AND ts >= ?", (NOW // D * D,))
        con.commit()
        rast = [r[0] for r in con.execute("SELECT SUM(oi) FROM okl WHERE coin='BTC' AND ex<>'hl' GROUP BY ts ORDER BY ts")]
        con.close()
        self.assertGreater(rast[-1] / rast[0], 1.1)
        m, hr, en = self.slika()
        self.assertEqual((m["oi_coin"]["BTC"]["cije"], hr["oi"]["level"]), ("one", "low"))
        self.assertIn("Ondje je to manje nego većinu dana", hr["oi"]["now"])               # on its own card it is told, as that one exchange's
        self.assertEqual(hr["oi"]["means"], "To je samo jedna velika burza; na drugima može biti drukčije.")
        for lang, cs, strah, malo in (("hr", hr, "Strah na tržištu", "oklada s posuđenim novcem"), ("en", en, "Fear in the market", "bets with borrowed money")):
            cs = {**cs, "fng": {"level": "low", "line": "x"}}
            s = T.summary(m, lang, cs)
            self.assertEqual(s["label"], strah)
            self.assertNotIn(malo, " ".join([s["text"], *s["reasons"]]))
            cs = {**cs, "fng": {"level": "high", "line": "x"}, "oi": {**cs["oi"], "level": "high"}, "funding": {**cs["funding"], "level": "normal"}, "fcoins": {"level": "normal", "line": "x"}}
            self.assertEqual(T.summary(m, lang, cs)["state"], "calm")
            cs["oi"]["jedna"] = False                                                      # the same reading of all exchanges together is a sign
            self.assertEqual(T.summary(m, lang, cs)["state"], "overheated")
        s = T.summary(m, "hr", {**hr, "fng": {"level": "normal", "line": "x"}, "funding": {**hr["funding"], "level": "low", "jedna": True}, "fcoins": {"level": "neg", "line": "x"}})
        self.assertTrue(s["text"].startswith("Na jednoj velikoj burzi oni koji se klade na rast Bitcoina plaćaju manje nego inače, a na nekoliko"), s["text"])       # and a fee says whose it is

    def test_popis_kasni(self):
        """28.12. (check): the list refused for four hours. One exchange was then named, its number was "the average across exchanges" and its month was "still being collected"."""
        self.odg = lambda t, f: (_ for _ in ()).throw(OSError("429")) if t > NOW - 4 * H else odgovor(t, f)
        self.baza(12 * 24, 2)
        m, hr, en = self.slika()
        self.assertEqual((set(m["funding"]["BTC"]), m["oi_now"], m["oi_sve"]), ({"hyperliquid"}, {}, {}))
        self.assertNotIn("oi", hr)                                                         # without the list there is no sum
        for c, sub, crta in ((hr, "jedna velika burza, po 8 sati", "Bitcoin na jednoj velikoj burzi, dnevni prosjek po 8 sati"), (en, "one large exchange, per 8 hours", "Bitcoin on one large exchange, daily average per 8 hours")):
            f = c["funding"]
            self.assertTrue(f["sub"].startswith(sub), f["sub"])
            self.assertEqual([(x["t"], x["cap"]) for x in f["charts"]], [("line", crta)])       # its month, and no list with one name in it
            self.assertGreater(len(f["charts"][0]["pts"]), 10)
            self.assertEqual(f["note"], "")
            self.assertRegex(f["now"], "Na jednoj velikoj burzi naknada je .* u zadnj|On one large exchange the fee is .* in the last")        # its number in its own month
            self.assertNotIn("Hyperliquid", json.dumps([f, c["fcoins"]], ensure_ascii=False))
        self.assertEqual((hr["fcoins"]["charts"][0]["cap"], en["fcoins"]["charts"][0]["cap"]), ("Sada, po 8 sati (jedna velika burza)", "Now, per 8 hours (one large exchange)"))

    def test_usporedba_je_iste_mjere_na_obje_strane(self):
        self.baza(24 * 24, 3)
        m, hr, _en = self.slika()
        cur, proslo = m["funding_rang"]["BTC"]
        bez_hl = [v for k, v in m["funding"]["BTC"].items() if k != "hyperliquid"]
        self.assertAlmostEqual(cur, sum(bez_hl) / 3)
        self.assertGreaterEqual(len(proslo), B.MIN_DANA)
        self.assertAlmostEqual(proslo[-1][1], cur, places=9)                            # the exchanges did not move in this fixture: neither does the mean
        self.assertEqual(m["oi_coin"]["BTC"]["cije"], "all")
        self.assertIn("Sve veće burze, u bitcoinima, po danu", json.dumps(hr["oi"], ensure_ascii=False))
        self.assertEqual(hr["funding"]["charts"][0]["cap"], "Bitcoin, dnevni prosjek po 8 sati")        # from here on the line is everybody's, and so is "than usual"
        self.assertNotIn("jednoj velikoj burzi", hr["funding"]["now"] + hr["oi"]["now"])
        self.assertFalse(hr["funding"]["jedna"] or hr["oi"]["jedna"])
        self.assertGreater(m["oi_sve"]["BTC"], sum(v for k, v in m["oi_now"]["BTC"].items() if k != "hyperliquid") * 0.999)

    def test_ugasen_ili_stao_ne_ostavlja_staru_brojku(self):
        self.baza(2)
        m, hr, _en = self.slika(coingecko={"app": 0})
        self.assertNotIn("oi_sve", m)
        self.assertNotIn("svim većim burzama", json.dumps(hr.get("oi") or {}, ensure_ascii=False))
        with prekidaci.samo(novo=("funding",)):
            m = T.snapshot(NOW + 5 * H, self.db, self.mdb, "app")                       # nobody read for five hours
        self.assertEqual(m["oi_now"], {})
        self.assertNotIn("oi", T.cards(m, "hr"))

    def test_tekst_za_svakoga(self):
        self.baza(12 * 24, 3)
        _m, hr, en = self.slika()
        self.assertNotRegex(re.sub(r"<[^>]+>", " ", en["oi"]["now"]), r"[čćžšđ]")
        self.assertNotRegex(json.dumps([hr["oi"], en["oi"]], ensure_ascii=False).lower(), r"coingecko|\bkupi\b|\bbuy\b")


if __name__ == "__main__":
    unittest.main()
