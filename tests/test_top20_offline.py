"""The 20 memecoins of the app (28.12., kvaliteta/top20.py): the rule on days made up here, the job against a source that answers, answers half or
not at all, and the proof that the demo and the public side do not read it. Offline."""
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import run_sched  # noqa: E402
from kvaliteta import top20 as T, vrata, zdravlje  # noqa: E402
from scripts import seed_ocjena as SO  # noqa: E402

D, H = 86400, 3600
NOW = 1798416000 + 7 * H + 300            # 28 December 2026, 07:05 UTC
DAN = NOW // D - 1                        # the last finished day
IMENA = [f"T{i:02d}" for i in range(1, 27)]
M = {i: SO.mint(i) for i in IMENA}


def red(vol, mc=20e6, px=1.0, n=100, do=0):
    """n days of history that end `do` days before the last one. vol: a number, or (last 7 days, the days before them up to 30, before that)."""
    v = vol if isinstance(vol, tuple) else (vol,) * 3
    return {DAN - k: (v[0] if k < 7 else v[1] if k < 30 else v[2], mc, px) for k in range(do, n)}


def na_popis(test, mints, klupa=(), van=()):
    """For the tests of the screens: the list holds these tokens, in this order, until the test ends. klupa: near it; van: {mint: reason}, left it."""
    d = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, d)
    p = mock.patch.dict(os.environ, TOP20_DB=os.path.join(d, "top20.db"))
    p.start()
    test.addCleanup(p.stop)
    con = T.connect()
    with con:
        con.executemany("INSERT INTO stanje (mint, simbol, status, mjesto, kod, od) VALUES (?,?,?,?,?,'2026-12-28')",
                        [(m, m[:8], T.U20, k, None) for k, m in enumerate(mints, 1)] + [(m, m[:8], T.KLUPA, k, None) for k, m in enumerate(klupa, 21)]
                        + [(m, m[:8], T.VAN, None, z) for m, z in dict(van).items()])
    con.close()


class Pravilo(unittest.TestCase):
    def st(self, n=20):
        return {f"m{i:02d}": {"mint": f"m{i:02d}", "simbol": f"m{i:02d}", "status": T.U20, "mjesto": i, "kod": None, "od": "2026-12-01", "d20": 0, "d15": 0, "losih": 0}
                for i in range(1, n + 1)}

    def dan(self, st, mjesta, razlozi=None, odmah=(), ceka=()):
        """One day on which the listed tokens have these places; everyone else in st keeps the place in its name."""
        sl = {m: (r["mjesto"] or 90, [], False) for m, r in st.items() if m.startswith("m")}
        sl.update({m: (k, [], False) for m, k in mjesta.items()})
        sl.update({m: (None, z, m in odmah) for m, z in (razlozi or {}).items()})
        return T.korak(st, sl, "2026-12-28", ceka)

    def na(self, st):
        return {m for m, r in st.items() if r["status"] == T.U20}

    def test_six_bad_days_do_not_throw_out_seven_do(self):
        for lose in ({"mjesta": {"m07": 26}}, {"mjesta": {}, "razlozi": {"m07": [T.MALO]}}):
            st = self.st()
            for k in range(6):
                self.assertEqual(self.dan(st, **lose), [], k)
            self.assertIn("m07", self.na(st))
            self.assertEqual([x[:2] for x in self.dan(st, **lose)], [("m07", "van")])
            self.assertEqual((st["m07"]["status"], st["m07"]["od"]), (T.KLUPA if "razlozi" not in lose else T.VAN, "2026-12-28"))
            self.assertEqual(sorted(st[m]["mjesto"] for m in self.na(st)), list(range(1, 20)))          # nobody comes in to fill the place
        st = self.st()
        for k in range(20):                                             # one good day starts the count again
            self.dan(st, {"m07": 25 if k % 7 == 6 else 40})
        self.assertIn("m07", self.na(st))

    def test_the_way_in(self):
        st = self.st(19)
        for k in range(6):
            self.assertEqual(self.dan(st, {"novi": 20}), [], k)
        self.assertEqual(self.dan(st, {"novi": 20}), [("novi", "u", None)])
        # a full list opens only for a place among the first fifteen, and then the weakest one leaves
        st = self.st()
        for k in range(30):
            self.assertEqual(self.dan(st, {"novi": 16}), [], k)
        self.assertEqual(st["novi"]["status"], T.KLUPA)
        self.assertEqual(st["novi"]["mjesto"], 21)
        for k in range(6):
            self.assertEqual(self.dan(st, {"novi": 15, "m20": 24}), [], k)
        self.assertEqual(self.dan(st, {"novi": 15, "m20": 24}), [("m20", "van", T.SLABIJI), ("novi", "u", None)])
        self.assertEqual(len(self.na(st)), 20)
        self.assertEqual((st["m20"]["status"], st["m20"]["kod"], st["m20"]["od"]), (T.KLUPA, None, "2026-12-28"))

    def test_a_token_whose_volume_nobody_confirmed_waits(self):
        st = self.st(19)
        for _k in range(9):
            self.assertEqual(self.dan(st, {"novi": 3}, ceka={"novi"}), [])
        self.assertEqual(self.dan(st, {"novi": 3}), [("novi", "u", None)])

    def test_at_once_but_never_six_on_one_day(self):
        st = self.st()
        self.assertEqual(self.dan(st, {}, {"m03": [T.SRUSIO]}, odmah={"m03"}), [("m03", "van", T.SRUSIO)])
        self.assertEqual((st["m03"]["status"], st["m03"]["kod"], st["m03"]["mjesto"]), (T.VAN, T.SRUSIO, None))
        st, svi = self.st(), [f"m{i:02d}" for i in range(1, 7)]
        for _k in range(6):                                             # a source that broke: they wait like for any other reason
            self.assertEqual(self.dan(st, {}, {m: [T.SRUSIO] for m in svi}, odmah=set(svi)), [])
        self.assertEqual(len(self.na(st)), 20)

    def test_who_cannot_be_judged_stays_as_it_is(self):
        st = self.st()
        sl = {m: (r["mjesto"], [], False) for m, r in st.items() if m != "m09"}
        sl["novi"] = (1, [], False)
        for _k in range(9):
            T.korak(st, sl, "2026-12-28")
        self.assertIn("m09", self.na(st))
        self.assertEqual(st["m09"]["losih"], 0)
        self.assertIn("novi", self.na(st))
        self.assertNotIn("m20", self.na(st))                            # the weakest one that was judged left

    def test_the_usual_day_is_the_weaker_of_the_month_and_the_week(self):
        self.assertEqual(T.mjera(red((1e5, 9e5, 9e5)), DAN)["promet"], 1e5)
        self.assertEqual(T.mjera(red((9e5, 1e5, 9e5)), DAN)["promet"], 1e5)
        r = red(5e5)
        r[DAN - 3] = (9e9, 20e6, 1.0)                                   # one strange day moves nothing
        self.assertEqual(T.mjera(r, DAN)["promet"], 5e5)
        for k in range(8, 14):
            del r[DAN - k]                                              # 24 of 30 days: too few to say
        self.assertIsNone(T.mjera(r, DAN)["promet"])
        self.assertIsNone(T.mjera({}, DAN)["vrijednost"])

    def kod(self, r, grupa=0.8, **c):
        return T.kodovi(T.mjera(r, DAN), {"rodjen": None, "prvi": DAN - 99, **c}, grupa, DAN)

    def test_every_reason(self):
        self.assertEqual(self.kod(red(5e5)), ([], False))
        self.assertEqual(self.kod(red(1.9e5)), ([T.MALO], False))
        self.assertEqual(self.kod(red(5e5, mc=4.9e6)), ([T.MALEN], False))
        self.assertEqual(self.kod(red((4e5, 4e5, 1e6))), ([T.PADA], False))                      # half of the others' change, and small
        self.assertEqual(self.kod(red((4e6, 4e6, 1e7))), ([], False))                            # a large volume that falls is no reason
        self.assertEqual(self.kod(red((4e5, 4e5, 1e6)), grupa=0.4), ([], False))                 # everybody falls like this
        self.assertEqual(self.kod(red(5e5), rodjen=(DAN - 80) * D), ([T.MLAD], False))
        self.assertEqual(self.kod(red(5e5, n=60), prvi=DAN - 59), ([T.MLAD], False))
        self.assertEqual(self.kod(red(5e5, n=60), prvi=DAN - 59, rodjen=(DAN - 400) * D), ([], False))       # the source found it late
        self.assertEqual(self.kod(red(5e5), preselio=1), ([T.PRESELIO], True))
        self.assertEqual(self.kod(red(5e5), skriven=vrata.TANKA_LIKVIDNOST), ([vrata.TANKA_LIKVIDNOST], True))
        r = red(5e5)
        r[DAN] = (5e5, 20e6, 0.2)
        self.assertEqual(self.kod(r), ([], False))                      # one wrong price
        r[DAN - 1] = (5e5, 20e6, 0.2)
        self.assertEqual(self.kod(r), ([T.SRUSIO], True))

    def test_a_token_nobody_measures_any_more(self):
        r = red(5e5, do=29)
        self.assertEqual(self.kod(r), ([], False))                                                # 29 days without a reading
        self.assertEqual(self.kod(red(5e5, do=30)), ([T.BEZ], False))
        self.assertEqual(self.kod({}), ([], False))                                               # never measured: nothing is known, nothing is said

    def test_doubted_volume(self):
        self.assertEqual(self.kod(red(5e5), poznato=[0.02]), ([T.SUMNJIV], False))
        self.assertEqual(self.kod(red(5e5), poznato=[0.02], status=T.U20), ([], False))           # one reading takes nobody off
        self.assertEqual(self.kod(red(5e5), poznato=[0.02, 0.5], status=T.U20), ([], False))
        self.assertEqual(self.kod(red(5e5), poznato=[0.02, 0.05], status=T.U20), ([T.SUMNJIV], False))
        self.assertEqual(self.kod(red(5e5), poznato=[0.3, 0.05]), ([], False))

    def test_locked_tokens_are_not_in_anybodys_hands(self):
        self.assertEqual(self.kod(red(5e5), top10=82.0), ([T.RUKE], False))
        self.assertEqual(self.kod(red(5e5), top10=82.0, optjecaj=0.28), ([], False))              # BIRB: more than half in lock contracts
        self.assertEqual(self.kod(red(5e5), top10=None), ([], False))

    def test_the_order(self):
        self.assertEqual(T.rang([("a", 1, 30), ("b", 2, 20), ("c", 3, 10)]), {"c": 1, "b": 2, "a": 3})       # the same sum: the larger volume
        self.assertEqual(T.rang([("a", 9, 9), ("b", 5, 1), ("c", 1, 5)]), {"a": 1, "b": 2, "c": 3})
        self.assertEqual(T.rang([]), {})

    def test_every_code_has_words_without_numbers(self):
        for k in (*T.RAZLOG, *vrata.RAZLOG, *zdravlje.RAZLOG):
            for lang in ("hr", "en"):
                self.assertRegex(T.razlog(k, lang), r"^[^\d]+\.$", k)
        self.assertEqual(T.razlog("ima_li_ga"), "")
        self.assertEqual(T.razlog(None), "")


class Popis(unittest.TestCase):
    """The list of the repository, which the readers show until the job has written its own."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        p = mock.patch.dict(os.environ, TOP20_DB=os.path.join(self.d, "top20.db"))
        p.start()
        self.addCleanup(p.stop)

    def test_the_first_list(self):
        self.assertEqual([r["mjesto"] for r in T.popis()], list(range(1, 21)))
        self.assertEqual([r["simbol"] for r in T.popis()][:4], ["TRUMP", "Bonk", "PENGU", "WIF"])
        self.assertEqual([r["mjesto"] for r in T.popis(status=T.KLUPA)], list(range(21, 30)))
        self.assertEqual(len(T.izasli()), 22)
        self.assertTrue(all(T.razlog(r["kod"]) for r in T.izasli()))
        p = T.promjena()
        self.assertEqual((p["dan"], p["usli"], len(p["izasli"])), ("2026-12-28", ["TRUMP", "ACT"], 31))
        self.assertEqual(sum(bool(r["oprez"]) for r in T.mjesta(now=NOW).values()), 7)
        self.assertFalse(any(r["oprez"] for r in T.mjesta(now=NOW + 61 * D).values()))              # a fact read by hand ends

    def test_the_file_holds_no_number_of_the_source(self):
        with open(T.POCETAK, encoding="utf-8") as f:
            p = json.load(f)
        for x in p["tokeni"]:
            self.assertLessEqual(set(x), {"mint", "simbol", "cg", "status", "mjesto", "kod", "novi", "oprez"})
            self.assertRegex(x["mint"], r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
        self.assertEqual(len({x["mint"] for x in p["tokeni"]}), 51)

    def test_the_readers_never_raise(self):
        for sadrzaj in (b"", b"nije baza" * 200):
            with open(os.environ["TOP20_DB"], "wb") as f:
                f.write(sadrzaj)
            self.assertEqual(len(T.popis()), 20)
            self.assertEqual(T.promjena()["usli"], ["TRUMP", "ACT"])
        os.remove(os.environ["TOP20_DB"])
        T.connect().close()                                              # there, and still empty
        self.assertEqual(len(T.popis()), 20)

    def test_the_helper_of_the_screens(self):
        bonk, nije = T.popis()[1]["mint"], T.izasli()[0]["mint"]
        self.assertEqual(T.samo20([{"mint": nije}, {"mint": bonk, "x": 1}, {"mint": None}]), [{"mint": bonk, "x": 1}])
        self.assertEqual(T.samo20([{"token": bonk}], "token"), [{"token": bonk}])


class Ploca(unittest.TestCase):
    """The panel of a token's page (ui/pages.popis_panel): its place, or since when and why it is not on the list."""

    def ploca(self, mint="A", osvjezava=True, skriva=None, uz=False, pun=True, **red):
        sve = {f"m{k:02d}": {"mint": f"m{k:02d}", "status": T.U20, "mjesto": k} for k in range(1, 20 + pun)}
        if red:
            sve[mint] = {"mint": mint, "simbol": "AAA", "status": T.VAN, "mjesto": None, "kod": None, "od": "2026-12-28", "promet": None, "oprez": None, **red}
        from ui import pages
        h = pages.popis_panel(sve, mint, osvjezava, skriva, uz)
        cisto = lambda j: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(re.findall(rf'(?s)<(?:div|p) class="?(?:ms-hint )?tkx-{j}"? lang={j} translate=no>(.*?)</(?:div></div|div|p)>(?=<(?:div|p) class="?(?:ms-hint )?tkx|</div>|$)', h)))).strip()   # noqa: E731
        return h, cisto("hr"), cisto("en")

    def test_on_the_list(self):
        h, hr, en = self.ploca(status=T.U20, mjesto=5, kod=None, promet=9.4e6, oprez=("Oprez: jedan novčanik drži 46 %. Još nešto.", "Careful: one wallet holds 46%. And more."))
        self.assertIn("5. mjesto od 21", hr)
        self.assertIn("Jedan je od 21 Solana meme coina s najviše stvarnog prometa i vrijednosti. Ovo nije savjet za kupnju.", hr)
        self.assertIn("Uobičajen dnevni promet na svim burzama zajedno: 9,4M\xa0$. Ostali brojevi o prometu na ovoj stranici broje samo Solanu, pa su manji.", h)
        self.assertIn("Oprez: jedan novčanik drži 46 %. Još nešto.", hr)                      # all of the warning, not only its first sentence
        self.assertIn("Place 5 of 21", en)
        self.assertIn("This is not advice to buy.", en)
        self.assertIn("Usual daily trading on all exchanges together: $9.4M. The other trading numbers on this page count only Solana, so they are smaller.", en)
        self.assertEqual(h.count("Data by CoinGecko API"), 1)
        self.assertIn('<a href="/tokens">Cijeli popis</a>', h)
        self.assertNotIn("CoinGecko", self.ploca(status=T.U20, mjesto=5)[0])                  # no number of the source, no credit

    def test_a_token_that_left(self):
        _h, hr, en = self.ploca(kod=T.MALO, promet=1e5)
        self.assertIn("Više nije među 20 koje pratimo, od 28.12. Premalo se trguje. Brojke i dalje osvježavamo, a na popis se vraća sam ako se oporavi.", hr)
        self.assertIn("No longer among the 20 we follow, since 28 Dec Too little trading. We still update its numbers, and it comes back by itself if it recovers.", en)
        self.assertNotIn("burzama", hr)
        self.assertNotRegex(hr, r"\d{3}|%|\$")                                               # words, no thresholds
        self.assertNotIn("Brojke i dalje", self.ploca(kod=T.MALO, osvjezava=False)[1])         # the collector dropped it: no promise
        for kod in (T.PRESELIO, T.SUMNJIV, T.BEZ):                                            # there are no numbers of it we would stand behind
            self.assertNotRegex(self.ploca(kod=kod)[1], "oporavi|osvježavamo", kod)
        _h, hr, en = self.ploca(kod=T.MLAD)                                                   # a young one has nothing to recover from
        self.assertIn("Premlad je: trguje se manje od tri mjeseca. Na popis može ući kad se bude trgovao dovoljno dugo.", hr)
        self.assertIn("It can come in once it has traded long enough.", en)
        self.assertNotIn("oporavi", hr)

    def test_near_the_list(self):
        _h, hr, en = self.ploca(status=T.KLUPA, mjesto=21)
        self.assertIn("Više nije među 20 koje pratimo, od 28.12. Blizu je popisa, ali dvadeset ih je ispred njega. Brojke", hr)
        self.assertIn("Close to the list, but twenty are ahead of it.", en)
        _h, hr, _en = self.ploca(status=T.KLUPA, mjesto=21, od=None, pun=False)
        self.assertIn("Nije među 19 koje pratimo Blizu je popisa. Ulazi ako tako ostane tjedan dana.", hr)
        self.assertNotIn("Brojke i dalje", hr)

    def test_never_on_the_list_hidden_now_and_under_a_verdict(self):
        _h, hr, en = self.ploca()
        self.assertEqual((hr, en), ("Popis Top 20 Nije među 20 koje pratimo Cijeli popis", "Top 20 list Not among the 20 we follow The whole list"))
        razlog = dict(zip(("hr", "en"), vrata.RAZLOG[vrata.BEZ_TRGOVANJA]))
        _h, hr, _en = self.ploca(kod=T.MALO, skriva=razlog)
        self.assertIn(razlog["hr"], hr)                                                       # what the gate says now, not yesterday's reason
        self.assertNotIn("Premalo se trguje.", hr)
        h, hr, _en = self.ploca(kod=T.MALO, uz=True)
        self.assertEqual(hr, "Popis Top 20: Više nije među 20 koje pratimo, od 28.12. Premalo se trguje. Brojke i dalje osvježavamo, a na popis se vraća sam ako se oporavi.")
        self.assertNotIn("ms-panel", h)


class Izvor:
    """The source: histories by id, and what it does wrong. burze: {id: the part of the exchanges we know, or [(exchange, volume)]}; adrese: {id: its address
    on Solana, None = it has only another network}."""

    def __init__(self, prosli):
        self.prosli, self.pitano, self.kvar, self.pola, self.now, self.burze, self.adrese, self.cudno = prosli, [], None, 1.0, NOW, {}, {}, None

    def __call__(self, url, params=None, ttl=0, timeout=30, retries=None, konacno=()):
        put = url.replace(T.CG, "")
        self.pitano.append(put)
        self.konacno = konacno
        if self.kvar or self.pola < 0.6 and put != "/coins/markets":
            raise self.kvar or TimeoutError()
        dan = self.now // D - 1
        if put == "/coins/markets":
            ids = params["ids"].split(",")
            return [{"id": i, "total_volume": self.prosli[i][dan][0], "market_cap": self.prosli[i][dan][1], "current_price": self.prosli[i][dan][2],
                     "circulating_supply": 9e8, "total_supply": 1e9} for i in ids[:int(len(ids) * self.pola)] if dan in self.prosli.get(i, ())]
        if put == "/coins/list":
            red = [{"id": f"x{k}", "platforms": {"solana": f"adresa{k}"}} for k in range(1500)]
            adr = {i: self.adrese.get(i, SO.mint(i.upper())) for i in self.prosli}
            return [*red, *({"id": i, "platforms": {"solana": a, "ethereum": None if a else "0x1"}} for i, a in adr.items())][:int(1600 * self.pola)]
        i = put.split("/")[2]
        if i not in self.prosli:
            raise urllib.error.HTTPError(url, 404, "nema", {}, None)
        if put.count("/") == 2:                       # 28.12.: the coin itself, with the 100 largest of its trading places in the answer
            if params != {"localization": "false", "tickers": "true", "market_data": "false"}:
                raise AssertionError(params)
            if self.cudno is not None:
                return self.cudno
            z = self.burze.get(i, 0.9)
            z = z if isinstance(z, list) else [("gate", 1e5 * z), ("neka_burza", 1e5 * (1 - z)), ("binance", 9e9)]
            return {"id": i, "symbol": i, "tickers": [{"market": {"identifier": a}, "converted_volume": {"usd": v}} for a, v in z] + [{"market": {"identifier": "druga"}, "converted_volume": {"usd": 9e9}, "is_stale": True}]}
        r = {k: v for k, v in self.prosli[i].items() if dan - 99 <= k <= dan}
        d = {p: [[(k + 1) * D * 1000, v[j]] for k, v in sorted(r.items())] for j, p in enumerate(("total_volumes", "market_caps", "prices"))}
        return {p: x + [[self.now * 1000 + 777, 1e12]] for p, x in d.items()}            # the point of this moment, which is no finished day


class Posao(unittest.TestCase):
    """26 tokens whose place is their number: T01 to T20 on the list, T21 to T24 near it, T25 has no id, T26 trades almost nothing."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        env = mock.patch.dict(os.environ, {**SO.okolina(self.d), "TOP20_DB": os.path.join(self.d, "top20.db"), "HYPE_DB": os.path.join(self.d, "hype.db")})
        env.start()
        self.addCleanup(env.stop)
        self.prosli = {i.lower(): red(40e6 / (k + 1), 200e6 / (k + 1)) for k, i in enumerate(IMENA)}
        self.prosli["t26"] = red(1e5, 8e6)
        del self.prosli["t25"]                                          # the source does not hold it
        self.cg = Izvor(self.prosli)
        poc = os.path.join(self.d, "pocetak.json")
        with open(poc, "w") as f:
            json.dump({"dan": "2026-12-27", "tokeni": [{"mint": M[i], "simbol": i, "cg": None if i == "T25" else i.lower(), "status": T.U20 if k < 20 else T.KLUPA if k < 24 else T.VAN,
                       "mjesto": k + 1 if k < 24 else None, "kod": T.MALO if k > 23 else None} for k, i in enumerate(IMENA)]}, f)
        for p in (mock.patch.object(T, "POCETAK", poc), mock.patch.object(T.http, "cg_get_json", self.cg), mock.patch("ui.coins.DB", os.path.join(self.d, "public.db")),
                  mock.patch("veliki.midcap._archived", lambda: frozenset())):
            p.start()
            self.addCleanup(p.stop)
        T.pocetak.cache_clear()
        self.addCleanup(T.pocetak.cache_clear)
        SO.seed(self.d, NOW, {i: (400, 200e6 / (k + 1), 1e6, 3e5 if i == "T25" else 9e4, .03, 20, 0) for k, i in enumerate(IMENA)})
        self.log = []

    def prolaz(self, now=NOW):
        self.cg.now = now
        self.cg.pitano.clear()
        for b, sql in (("midcap", "UPDATE tokens SET last_ts=?"), ("zapis", "UPDATE zapis SET price_ts=?1, mcap_ts=?1, liq_ts=?1, vol24_ts=?1, updated_ts=?1")):
            self.sql(b, sql, (now - 60,))
        self.assertTrue(T.prolaz(now, log=self.log.append, spavaj=lambda s: None))
        return list(self.cg.pitano)

    def sql(self, baza, sql, args=()):
        con = sqlite3.connect(os.path.join(self.d, baza + ".db"))
        try:
            with con:
                return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def do_kraja(self):
        """The passes of the first day, until nothing is left to ask."""
        now, n = NOW, []
        while True:
            p = self.prolaz(now)
            if not p:
                return n
            n.append(p)
            now += 3 * H
            self.assertLess(len(n), 9)

    def simboli(self, status=T.U20):
        return [r["simbol"] for r in T.popis(status=status)]

    def test_the_first_day_goes_in_small_parts_and_then_one_call_a_day(self):
        n = self.do_kraja()
        self.assertTrue(all(len(p) <= T.NAJVISE for p in n))
        svi = [x for p in n for x in p]
        self.assertEqual(svi[0], "/coins/markets")
        self.assertEqual([svi.count(x) for x in ("/coins/markets", "/coins/list")], [1, 1])
        self.assertEqual(len(svi), len(set(svi)))
        self.assertEqual(sum(x.endswith("/market_chart") for x in svi), 25)
        self.assertEqual(svi[1:3], ["/coins/t01/market_chart", "/coins/t02/market_chart"])       # the 20 first
        self.assertEqual(sum(x.count("/") == 2 and x not in ("/coins/markets", "/coins/list") for x in svi), 24)       # the 20 and the bench only
        self.assertFalse([x for x in svi if x.endswith("/tickers")])                              # needs a higher plan from 20 January 2027
        self.assertEqual(self.simboli(), IMENA[:20])
        for k in range(1, 7):
            self.dalje(k)
            self.assertEqual(self.prolaz(NOW + k * D), ["/coins/markets"] if k < 7 else [], k)
            self.assertEqual(self.prolaz(NOW + k * D + 3 * H), [])
        self.assertEqual(self.simboli(), IMENA[:20])
        self.assertEqual(self.sql("top20", "SELECT COUNT(*) FROM promjena WHERE dan > '2026-12-27'"), [(0,)])

    def dalje(self, k):
        """Day k after the first one is over: everybody trades as before."""
        for i, r in self.prosli.items():
            r[DAN + k] = r[DAN]

    def test_the_rule_starts_only_with_a_whole_past(self):
        self.prosli["t26"], self.prosli["t24"] = red(90e6, 300e6), red(1.0, 1.0)     # the best of all, and the one it would push out ...
        self.sql("midcap", "UPDATE tokens SET mcap=3e8 WHERE symbol='T26'")
        self.prolaz(NOW)
        self.assertEqual(self.simboli(), IMENA[:20])                                 # ... but 14 of 25 pasts judge nobody
        self.assertIn("bez nove odluke", self.log[-1])
        self.assertIsNotNone(T.popis()[0]["promet"])                                 # a volume is shown as soon as it is there
        self.assertIsNone(T.popis()[19]["promet"])
        self.do_kraja()
        self.assertTrue(any("bez nove odluke" not in x for x in self.log))

    def test_the_past_week_counts_so_nobody_waits_for_it_again(self):
        self.prosli["t22"] = red(90e6, 300e6)
        self.do_kraja()
        self.assertEqual(T.popis(status=T.KLUPA)[0]["simbol"], "T22")                # who reports its volume was read after the first decision
        self.dalje(1)
        self.prolaz(NOW + D)
        self.assertEqual(self.simboli()[0], "T22")
        self.assertNotIn("T20", self.simboli())
        p = T.promjena()
        self.assertEqual((p["dan"], p["usli"], p["izasli"]), ("2026-12-29", ["T22"], ["T20"]))
        self.assertEqual(T.mjesta()[M["T20"]]["od"], "2026-12-29")

    def test_a_failed_or_half_answer_changes_nothing(self):
        self.do_kraja()
        prije = T.mjesta()
        for i in range(1, 13):                                                       # twelve of the 20 stop trading
            self.prosli[f"t{i:02d}"].update({DAN + k: (1.0, 1.0, 1.0) for k in range(1, 10)})
        for k in range(1, 10):
            self.dalje_ostali(k)
            self.cg.kvar, self.cg.pola = (urllib.error.HTTPError("u", 429, "previše", {}, None), 1.0) if k % 2 else (None, 0.5)
            for h in (0, 3):
                p = self.prolaz(NOW + k * D + h * H)
                self.assertLessEqual(len(p), 4)                                      # two failures in a row end a pass
            self.assertEqual({m: (r["status"], r["mjesto"], r["od"]) for m, r in T.mjesta().items()}, {m: (r["status"], r["mjesto"], r["od"]) for m, r in prije.items()}, k)
        self.assertTrue(any("bez nove odluke" in x for x in self.log[-2:]))

    def dalje_ostali(self, k):
        for i, r in self.prosli.items():
            r.setdefault(DAN + k, r[DAN])

    def test_after_a_week_without_the_source_the_missing_days_are_read_again(self):
        self.do_kraja()
        self.prosli["t05"].update({DAN + k: (1e4, 40e6, 1.0) for k in range(1, 12)})
        self.cg.kvar = TimeoutError()
        for k in range(1, 9):
            self.dalje_ostali(k)
            self.prolaz(NOW + k * D)
        self.assertEqual(self.simboli(), IMENA[:20])
        self.cg.kvar = None
        self.dalje_ostali(9)
        p = self.prolaz(NOW + 9 * D)
        self.assertEqual(sum(x.endswith("/market_chart") for x in p), 14)
        p = self.prolaz(NOW + 9 * D + 3 * H)
        self.assertEqual(sum(x.endswith("/market_chart") for x in p), 11)
        self.assertIn("T05", self.simboli())                                         # six bad days, and nobody watched them live
        self.dalje_ostali(10)
        self.prolaz(NOW + 10 * D)
        self.assertNotIn("T05", self.simboli())
        self.assertEqual(T.mjesta()[M["T05"]]["kod"], T.MALO)

    def test_a_token_without_an_id_is_measured_on_the_chain(self):
        self.do_kraja()
        for k in range(1, 32):
            self.dalje_ostali(k)
            self.prolaz(NOW + k * D)
        self.assertEqual({r[0] for r in self.sql("top20", "SELECT DISTINCT izvor FROM dan WHERE mint=?", (M["T25"],))}, {"lanac"})
        r = T.mjesta()[M["T25"]]
        self.assertEqual((r["promet"], r["status"], r["mjesto"]), (3e5, T.KLUPA, 25))      # 3e5 a day on the chain is all it trades

    def test_a_coin_that_moved_leaves_at_once_and_a_half_list_says_nothing(self):
        self.cg.adrese = {"t03": "novaAdresa"}
        self.cg.pola = 0.6
        for h in (0, 3, 6, 9):
            self.prolaz(NOW + h * H)
        self.assertEqual(self.sql("top20", "SELECT SUM(preselio) FROM kljuc"), [(0,)])
        self.cg.pola, lista = 1.0, 0
        for k in (1, 2, 3, 4):
            self.assertIn("T03", self.simboli(), k)                                  # one list alone takes nobody off
            self.dalje(k)
            for h in (0, 3, 6):
                lista += self.prolaz(NOW + k * D + h * H).count("/coins/list")
        self.assertEqual(lista, 2)                                                   # the second one the next day, not in a week
        self.assertNotIn("T03", self.simboli())
        r = T.mjesta()[M["T03"]]
        self.assertEqual((r["status"], r["kod"]), (T.VAN, T.PRESELIO))

    def dani(self, od, do, sati=(0, 3)):
        """Days od..do, everybody trades as before; the calls of each day."""
        out = []
        for k in range(od, do + 1):
            self.dalje_ostali(k)
            out.append([x for h in sati for x in self.prolaz(NOW + k * D + h * H)])
        return out

    def test_one_wrong_list_moves_nobody(self):
        self.do_kraja()
        self.dani(1, 6)
        self.cg.adrese = {"t03": None}                                               # its address is missing in one weekly list, its other network is there
        for k in range(7, 12):
            if any("/coins/list" in p for p in self.dani(k, k)):
                self.cg.adrese = {}
            self.assertIn("T03", self.simboli(), k)
        self.assertEqual(self.sql("top20", "SELECT cg, preselio FROM kljuc WHERE mint=?", (M["T03"],)), [("t03", 0)])

    def test_an_id_that_is_gone_is_measured_on_the_chain_and_a_new_one_reads_the_past_again(self):
        self.do_kraja()
        stari = self.prosli.pop("t05")                                               # the source gives T05 a new id the day after its list was read
        self.cg.adrese = {"t05-2": M["T05"]}
        self.prosli["t05-2"] = stari
        for k in range(1, 13):
            pitano = self.dani(k, k)[0]
            r = T.mjesta()[M["T05"]]
            self.assertEqual((r["status"], r["mjesto"], r["promet"]), (T.U20, 5, 8e6), k)         # its trading on the chain alone is a small part of it
            if "/coins/list" in pitano:
                self.assertIn("/coins/t05-2/market_chart", pitano + self.dani(k + 1, k + 1)[0])
                break
        self.assertEqual({x for x, in self.sql("top20", "SELECT DISTINCT izvor FROM dan WHERE mint=?", (M["T05"],))}, {"svi"})
        del self.prosli["t24"]                                                       # and this one disappears from it for good
        self.dani(k + 2, k + 12)
        self.assertEqual(self.sql("top20", "SELECT cg, preselio FROM kljuc WHERE mint=?", (M["T24"],)), [(None, 0)])
        self.assertEqual(self.sql("top20", "SELECT izvor FROM dan WHERE mint=? ORDER BY dan DESC LIMIT 1", (M["T24"],)), [("lanac",)])

    def test_a_member_that_no_source_holds_any_more_leaves(self):
        self.do_kraja()
        del self.prosli["t07"]
        for b, tablica in (("midcap", "tokens"), ("zapis", "zapis"), ("kvaliteta", "klasa")):
            self.sql(b, f"DELETE FROM {tablica} WHERE mint=?", (M["T07"],))
        self.dani(1, 35, (0,))
        self.assertIn("T07", self.simboli())
        self.dani(36, 38, (0,))
        self.assertNotIn("T07", self.simboli())
        self.assertEqual(T.razlog(T.mjesta()[M["T07"]]["kod"]), "Nemamo svježe podatke o njemu.")

    def test_the_date_of_the_volume_is_the_last_day_that_was_read(self):
        self.do_kraja()
        self.cg.kvar = TimeoutError()
        self.dani(1, 3)
        self.assertEqual({r["promet_dan"] for r in T.popis()}, {DAN})

    def test_the_key_of_the_others(self):
        """The paid client is shared: when the app's part of the day is used up nothing is asked through the public address, and a 429 ends the pass."""
        with mock.patch.object(T.http, "cg_configured", lambda: True), mock.patch.object(T.http, "cg_key", lambda: ""):
            self.assertEqual(self.prolaz(NOW), [])
        self.assertIn("dnevni dio poziva je potrošen", self.log[-1])
        self.assertEqual(self.simboli(), IMENA[:20])
        self.assertEqual(self.sql("top20", "SELECT COUNT(*) FROM kv WHERE k LIKE 'poziva:%'"), [(0,)])
        self.cg.kvar = urllib.error.HTTPError("u", 429, "previše", {}, None)
        self.assertEqual(self.prolaz(NOW + 3 * H), ["/coins/markets"])
        self.assertLessEqual({404, 429}, set(self.cg.konacno))                       # and the paid client does not ask the public one after it

    def test_a_volume_nobody_confirms_keeps_out(self):
        self.prosli["t22"] = red(90e6, 300e6)
        self.cg.burze["t22"] = 0.05
        self.sql("zapis", "UPDATE zapis SET vol24=10 WHERE mint=?", (M["T22"],))
        self.do_kraja()
        self.assertEqual(self.simboli(), IMENA[:20])
        self.dalje(1)
        self.prolaz(NOW + D)
        self.assertEqual(T.mjesta()[M["T22"]]["kod"], T.SUMNJIV)
        d = {"tickers": [{"market": {"identifier": "binance"}, "converted_volume": {"usd": 1e9}}, {"market": {"identifier": "gate"}, "converted_volume": {"usd": 10}},
                         {"market": {"identifier": "tko_zna"}, "converted_volume": {"usd": 90}}]}
        self.assertAlmostEqual(T.udio_poznatih(d, 5.0, 1e9), 0.15)                   # what Binance reports is on neither side
        self.assertIsNone(T.udio_poznatih({"tickers": []}, 5.0, 100))

    def test_an_exchange_the_source_does_not_believe(self):
        """On 28 December one exchange alone reported twice the whole volume of TRUMP: the source leaves it out of the total, and so do we."""
        d = {"tickers": [{"market": {"identifier": a}, "converted_volume": {"usd": v}} for a, v in (("gate", 26), ("tko_zna", 900))]}
        self.assertAlmostEqual(T.udio_poznatih(d, 0.0, 100), 0.26)
        self.assertAlmostEqual(T.udio_poznatih(d, 0.0, 1e9), 26 / 926)
        self.cg.burze["t01"] = [("gate", 10e6), ("tko_zna", 130e6)]                  # T01 trades 40 million a day
        self.sql("zapis", "UPDATE zapis SET vol24=0 WHERE mint=?", (M["T01"],))
        self.do_kraja()
        self.dani(1, 16, (0,))
        self.assertEqual([round(u, 2) for u, in self.sql("top20", "SELECT udio FROM potvrda WHERE mint=? ORDER BY ts", (M["T01"],))], [0.25] * 3)
        self.assertEqual(self.simboli()[0], "T01")

    def test_an_answer_without_exchanges_is_asked_again_tomorrow(self):
        self.do_kraja()
        self.cg.burze["t03"] = []
        tjedan = self.dani(1, 6) and self.dani(7, 9, (0, 3, 6, 9))                   # the week after the first readings
        self.assertEqual([p.count("/coins/t03") for p in tjedan], [1, 1, 1])
        self.assertEqual(sum(p.count("/coins/t04") for p in tjedan), 1)
        self.assertEqual(self.sql("top20", "SELECT COUNT(udio), COUNT(*) FROM potvrda WHERE mint=?", (M["T03"],)), [(1, 4)])
        self.assertIn("T03", self.simboli())

    def test_two_coins_without_a_trading_place_do_not_stop_the_others(self):
        """28.12. (check): all their places were ones that do not count (Binance, stale), and they come first in the queue every day: the others are read every week all the same."""
        for i in ("t01", "t02"):
            self.cg.burze[i] = [("binance", 9e9)]
        self.do_kraja()
        self.dani(1, 15, (0, 3, 6, 9))
        redova = dict(self.sql("top20", "SELECT mint, COUNT(udio) FROM potvrda GROUP BY mint"))
        self.assertEqual({redova[M[i]] for i in IMENA[2:24]}, {3})
        self.assertEqual((redova[M["T01"]], redova[M["T02"]]), (0, 0))

    def test_no_reading_of_the_exchanges_is_said_and_does_not_spend_the_day(self):
        """28.12.: without that reading nobody new comes in, so it has to be seen in the log; and a new form of the answer is asked for once a day and coin, not at every look."""
        for cudno, rijec in (({"id": "x"}, "KeyError 'tickers'"), ({"id": "x", "tickers": None}, "TypeError"), ([], "TypeError")):
            self.setUp()
            self.cg.cudno = cudno
            svi = [x for h in range(8) for x in self.prolaz(NOW + 3 * H * h)]
            self.assertEqual({svi.count(f"/coins/{i.lower()}") for i in IMENA[:24]}, {1})
            self.assertIn(rijec, " ".join(self.log))
            self.assertRegex(" ".join(self.log), r"burze: čekalo \d+")
            self.assertEqual(self.sql("top20", "SELECT COUNT(udio) FROM potvrda"), [(0,)])

    def test_the_gate_hides_it_and_it_leaves(self):
        self.do_kraja()
        self.dalje(1)
        self.sql("midcap", "UPDATE vrata SET kod=?, ts=? WHERE mint=?", (vrata.BEZ_TRGOVANJA, NOW + D - 7 * H, M["T02"]))
        self.sql("midcap", "UPDATE vrata SET kod=?, ts=? WHERE mint=?", (vrata.BEZ_TRGOVANJA, NOW + D - H, M["T04"]))         # an hour: may be one bad reading
        self.sql("midcap", "UPDATE vrata SET kod=?, ts=? WHERE mint=?", (vrata.NEMA_PODATAKA, NOW - D, M["T06"]))             # not known is no reason
        self.prolaz(NOW + D)
        self.assertEqual(set(IMENA[:20]) - set(self.simboli()), {"T02"})
        self.assertEqual(T.razlog(T.mjesta()[M["T02"]]["kod"]), "Tokenom se gotovo ne trguje.")

    def test_a_large_one_the_collector_does_not_hold_may_come(self):
        """TRUMP and ACT: above the collector's ceiling, or on its list of symbols. The evidence of the class store decides."""
        k = vrata.connect(os.path.join(self.d, "kvaliteta.db"))
        for ime, tag in (("VELIKI", '["meme"]'), ("ACT", '["meme"]'), ("USDC", '["stable"]')):
            k.execute("INSERT INTO klasa VALUES (?,?,?,?,NULL,9e6,9e8,9e8,5e6,900,?)", (SO.mint(ime), ime, ime, tag, NOW - H))
        k.commit()
        k.close()
        con = T.connect()
        T.sjeme(con)
        kand = T.kandidati(con, NOW)
        con.close()
        self.assertIn(SO.mint("VELIKI"), kand)
        self.assertIn(SO.mint("ACT"), kand)
        self.assertNotIn(SO.mint("USDC"), kand)
        self.assertEqual(kand[SO.mint("VELIKI")]["svoje"], (5e6, 9e8, None))

    def test_without_the_collector_nothing_is_decided(self):
        self.do_kraja()
        self.sql("midcap", "UPDATE tokens SET member=0")
        with self.assertRaises(ValueError):
            T.prolaz(NOW + D, log=self.log.append, spavaj=lambda s: None)
        self.assertEqual(self.simboli(), IMENA[:20])

    def test_the_answer_of_the_source(self):
        t0 = DAN * D
        niz = [[(t0 + (1 - k) * D) * 1000 + ms, 5.0 + k] for k in range(9, -1, -1) for ms in (0,)]
        d = {"prices": niz + [[NOW * 1000, 99.0]], "market_caps": [[a, 0] for a, _b in niz], "total_volumes": [[a, None] for a, _b in niz]}
        r = T.procitaj_povijest(d, DAN)
        self.assertEqual((max(r), len(r), r[DAN]), (DAN, 10, (None, None, 5.0)))      # no value and no volume are not zero
        for krivo in ({}, {"prices": []}, {"prices": [[1, 2]]}, []):
            with self.assertRaises(T.KRIVO):
                T.procitaj_povijest(krivo, DAN)

    def test_the_pass_writes_only_its_own_database(self):
        def otisak():
            out = {}
            for f in sorted(os.listdir(self.d)):
                if f.endswith(".db") and f != "top20.db":
                    con = sqlite3.connect(os.path.join(self.d, f))
                    out[f] = hash("\n".join(con.iterdump()))
                    con.close()
            return out
        prije = otisak()
        self.assertTrue(T.prolaz(NOW, log=self.log.append, spavaj=lambda s: None))
        self.assertEqual(otisak(), prije)


if __name__ == "__main__":
    unittest.main()
