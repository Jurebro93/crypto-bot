"""The post drafts (25.12., objave/, ui/objavestr.py). Offline, on the made-up data of scripts/seed_objave.py."""
import ast
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kvaliteta import ocjena  # noqa: E402
from objave import cinjenice as C  # noqa: E402
from objave import posao, store, tekst  # noqa: E402
from scripts import seed_objave as S  # noqa: E402
from ui import objavestr as U  # noqa: E402
from upozorenja import novcanici as N  # noqa: E402

D, H = 86400, 3600
NOW = 1798185600 + 9 * H      # 25 December 2026, 18:00 in Zagreb
TMP = "/dev/shm" if os.path.isdir("/dev/shm") else None
M = {k: S.S.mint(k) for k in S.TOKENI}
tiho = lambda *a: None   # noqa: E731


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.uzorak = tempfile.mkdtemp(dir=TMP)
        cls.addClassCleanup(shutil.rmtree, cls.uzorak, True)
        stog = cls._okolina(cls.uzorak)
        try:
            S.seed(cls.uzorak, NOW)
            assert ocjena.prolaz(now=NOW, log=tiho)
        finally:
            for p in stog:
                p.stop()

    @staticmethod
    def _okolina(d):
        stog = [mock.patch.dict(os.environ, S.okolina(d))] + [mock.patch.object(m, a, p) for m, a, p in S.baze(d)]
        for p in stog:
            p.start()
        return stog

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=TMP)
        self.addCleanup(shutil.rmtree, self.d, True)
        shutil.copytree(self.uzorak, self.d, dirs_exist_ok=True)
        for p in self._okolina(self.d):
            self.addCleanup(p.stop)
        N._KES.clear()

    def sql(self, baza, *upiti):
        con = sqlite3.connect(os.path.join(self.d, baza + ".db"))
        for u in upiti:
            con.execute(*u) if isinstance(u, tuple) else con.execute(u)
        con.commit()
        con.close()

    def imena(self, v, now=NOW):
        return {k["d"]["sim"] for k in C.IZVORI[v](now)}

    def redovi(self, now=NOW):
        con = store.connect()
        try:
            return store.otvoreni(con, now)
        finally:
            con.close()


class Cinjenice(Base):
    def test_steady_trading_counts_the_real_minimum_and_the_same_stretch_of_the_others(self):
        k = {x["d"]["sim"]: x for x in C.volumen(NOW)}
        self.assertNotIn("QUIET", k)                # it has weak days
        self.assertNotIn("TOASTY", k)               # too young for a long stretch
        d = k["GIGAFROG"]["d"]
        con = sqlite3.connect(os.path.join(self.d, "midcap.db"))
        danas = NOW // D
        v = [r[0] for r in con.execute("SELECT v FROM c1d WHERE token=? AND ts >= ? AND ts < ?", (M["GIGAFROG"], (danas - d["n"]) * D, danas * D))]
        con.close()
        self.assertEqual((len(v), min(v)), (d["n"], d["min"]))
        self.assertTrue(1 <= d["k"] <= d["m"])
        self.sql("midcap", ("UPDATE c1d SET v=100 WHERE token=? AND ts=?", (M["GIGAFROG"], (danas - 40) * D)))
        self.sql("dugo", ("DELETE FROM candles WHERE mint=?", (M["GIGAFROG"],)))
        self.assertNotIn("GIGAFROG", self.imena("volumen"))

    def test_a_missing_day_ends_the_stretch(self):
        for b, t, m, c in (("midcap", "c1d", "token", "ts"), ("dugo", "candles", "mint", "day")):
            self.sql(b, (f"DELETE FROM {t} WHERE {m}=? AND {c}=?", (M["GIGAFROG"], (NOW // D - 50) * D)))
        self.assertNotIn("GIGAFROG", self.imena("volumen"))

    def test_old_candles_say_nothing(self):
        self.assertEqual(C.volumen(NOW + 5 * D), [])

    def test_holder_record(self):
        k = {x["d"]["sim"]: x["d"] for x in C.holderi(NOW)}
        self.assertIn("GIGAFROG", k)
        self.assertNotIn("TURTLE", k)               # flat
        self.assertNotIn("MITTEN", k)               # falling
        self.assertGreater(k["GIGAFROG"]["n"], k["GIGAFROG"]["n0"])
        self.sql("public", ("UPDATE coin_hist SET holders=99999 WHERE mint=? AND ts < ?", (M["GIGAFROG"], NOW - 35 * D)))
        self.assertNotIn("GIGAFROG", self.imena("holderi"))

    def test_one_odd_reading_makes_no_record(self):
        self.sql("public", ("UPDATE coin_hist SET holders=90000 WHERE mint=? AND ts > ?", (M["TURTLE"], NOW - D)))
        self.assertNotIn("TURTLE", self.imena("holderi"))

    def test_after_graduation_comes_from_the_weekly_file_and_gets_old(self):
        k = C.bondanje(NOW)[0]
        self.assertEqual((k["d"]["n"], k["d"]["p"], k["d"]["n7"]), (2870, 0.41, 2650))
        self.assertEqual(C.bondanje(NOW + 11 * D), [])
        shutil.rmtree(os.path.join(self.d, "tjedno"))
        self.assertEqual(C.bondanje(NOW), [])

    def test_wallets_count_people_and_need_a_record(self):
        k = C.novcanici(NOW)
        self.assertEqual([(x["d"]["sim"], x["d"]["n"]) for x in k], [("PICKLE", 4)])
        self.sql("osobe", *[("INSERT INTO os_member VALUES (?,'p2',0.9)", (S.S.mint(f"novcanik{i}"),)) for i in (0, 1, 2)])
        self.assertEqual(C.novcanici(NOW), [])      # three of the four are one person
        self.sql("osobe", "DELETE FROM os_member")
        self.assertEqual(len(C.novcanici(NOW)), 1)
        self.sql("league", ("DELETE FROM upoz_kv WHERE k=?", (N.UCINAK_K,)))
        self.assertEqual(C.novcanici(NOW), [])      # without the measured past it would read like a tip

    def test_staged_tokens_are_counted_never_named(self):
        k = C.namjesteni(NOW)[0]
        self.assertIsNone(k["mint"])
        self.assertEqual((k["d"]["k"], k["d"]["kod"], k["d"]["kk"]), (42, "namjesteno", 24))
        for v in C.IZVORI:
            for x in C.IZVORI[v](NOW):
                self.assertNotEqual(x["d"].get("sim"), "NAMJESTEN")
        self.sql("midcap", "DELETE FROM zdravlje_kv")
        self.assertEqual(C.namjesteni(NOW), [])

    def test_bitcoin_only_a_real_fresh_move(self):
        self.assertEqual(C.bitcoin(NOW)[0]["d"]["kind"], "spot")
        self.assertEqual(C.bitcoin(NOW + 4 * H), [])
        S.btc_pomak(self.d, NOW, "unclear")
        self.assertEqual(C.bitcoin(NOW), [])

    def test_mood_against_the_earlier_stretches(self):
        d = C.raspolozenje(NOW)[0]["d"]
        self.assertEqual((d["s"], d["n"]), ("strah", 17))
        self.assertTrue(0 < d["k"] < d["m"])
        S.raspolozenje(self.d, NOW, 50)
        self.assertEqual(C.raspolozenje(NOW), [])
        S.raspolozenje(self.d, NOW, 80, 9)
        self.assertEqual(C.raspolozenje(NOW)[0]["d"]["s"], "pohlepa")
        self.assertEqual(C.raspolozenje(NOW + 3 * D), [])

    def test_who_may_be_named(self):
        """Staged, promoted for pay, ours, or not possible to ask: no name."""
        from kol import shillers
        from ourtoken import store as nas
        self.assertIn("GIGAFROG", self.imena("volumen"))
        self.sql("kol", ("INSERT INTO calls (tweet_id, token, handle, ts) VALUES ('2',?,?,?)", (M["GIGAFROG"], shillers.x_handles()[0].upper(), NOW - 60 * D)))
        for v in ("volumen", "holderi"):
            self.assertNotIn("GIGAFROG", self.imena(v))
        self.sql("midcap", ("UPDATE zdravlje SET ishod='nezdrav', kod='namjesteno' WHERE mint=?", (M["MOONCAT"],)))
        self.assertNotIn("MOONCAT", self.imena("volumen"))
        con = nas.connect() if hasattr(nas, "connect") else sqlite3.connect(nas.DB)
        con.executescript(nas.SCHEMA)
        con.execute("INSERT INTO projects (name, mint) VALUES ('x', ?)", (M["PICKLE"],))
        con.commit()
        con.close()
        self.assertNotIn("PICKLE", self.imena("volumen"))
        self.assertEqual(C.novcanici(NOW), [])
        os.remove(os.path.join(self.d, "kol.db"))
        self.assertEqual(C.volumen(NOW), [])

    def test_a_ticker_that_is_no_word_gives_no_draft(self):
        self.sql("midcap", ("UPDATE tokens SET symbol='https://x.io' WHERE mint=?", (M["GIGAFROG"],)))
        self.assertNotIn("https://x.io", self.imena("volumen"))
        self.assertEqual(len(C.volumen(NOW)), 13)

    def test_a_database_that_cannot_be_read_raises(self):
        with open(os.path.join(self.d, "market.db"), "wb") as f:
            f.write(b"x" * 5000)
        with self.assertRaises(sqlite3.Error):
            C.raspolozenje(NOW)

    def test_the_sources_write_nothing(self):
        def otisak():
            out = {}
            for f in sorted(os.listdir(self.d)):
                if f.endswith(".db") and f != "objave.db":
                    con = sqlite3.connect(os.path.join(self.d, f))
                    out[f] = hash("\n".join(con.iterdump()))
                    con.close()
            return out
        prije = otisak()
        posao.prolaz(NOW, log=tiho)
        U.page(now=NOW)
        self.assertEqual(otisak(), prije)


class Tekst(Base):
    def svi(self):
        out = S.primjeri(self.d, NOW)
        for sm in (1, -1):
            for v in ("spot", "leverage", "squeeze", "closing"):
                S.btc_pomak(self.d, NOW, v, sm, 0.2)
                out += C.bitcoin(NOW)
        for kod in tekst.ZNAK_HR:
            out.append({"vrsta": "namjesteni", "d": {"n": 1245, "k": 142, "kod": kod, "kk": 101}, "slug": None})
        return out

    def test_every_kind_passes_the_rules_in_both_languages(self):
        svi = self.svi()
        self.assertEqual({k["vrsta"] for k in svi}, set(C.IZVORI))
        self.assertEqual(set(tekst.NAZIV), set(C.IZVORI))
        for k in svi:
            t = tekst.napisi(k)
            self.assertIsNotNone(t, k)
            for j in ("hr", "en"):
                self.assertLessEqual(tekst.duljina(t[j]), 280)
                self.assertRegex(t[j], r"\d")
                self.assertNotIn("..", t[j].replace("...", ""))
                self.assertNotIn("None", t[j])
                self.assertNotIn(k.get("mint") or "?", t[j])
        from kvaliteta import zdravlje
        self.assertLessEqual({x for x in zdravlje.KODOVI if x != zdravlje.NEPROVJERENO}, set(tekst.ZNAK_HR))
        self.assertEqual(set(tekst.ZNAK_HR), set(tekst.ZNAK_EN))

    def test_sample_sentences(self):
        t = tekst.napisi({"vrsta": "volumen", "slug": "gigafrog", "d": {"sim": "GIGAFROG", "n": 199, "min": 498765, "m": 15, "k": 2, "px": -0.4}})
        self.assertIn("GIGAFROG već 199 dana nema dan s manje od 490.000 $ trgovanja.", t["hr"])      # rounded down, so it stays true
        self.assertIn("Cijena u tom razdoblju: −40 %.", t["hr"])
        self.assertTrue(t["hr"].endswith("\nhttps://memesonar.app/hr/coin/gigafrog"))
        self.assertTrue(t["en"].endswith("\nhttps://memesonar.app/coin/gigafrog"))
        t = tekst.napisi({"vrsta": "novcanici", "slug": None, "d": {"sim": "PICKLE", "n": 5, "od": N.OD_TS, "m": 312, "k": 97}})
        self.assertIn("5 novčanika s našeg popisa u jednom danu prvi put kupilo je PICKLE.", t["hr"])
        self.assertTrue(t["en"].endswith("/solana-meme-coins"))

    def test_what_a_draft_may_never_say(self):
        ok = "Token ima 5 holdera.\nhttps://memesonar.app/blog"
        self.assertTrue(tekst.cist(ok))
        for lose in ("Kupi sada.", "Buy now.", "Cijena će rasti.", "It will pump.", "It is going to rise.", "Zajamčena zarada.", "Moguće 100x.", M["GIGAFROG"], "7xKX…9fGh",
                     "0x1234567890abcdef", "Podaci: Helius.", "from RugCheck", "OBJAVE_DB", "@netko", "🚀", "www.x.io", "https://x.io", "savjet", "a" * 260):
            self.assertFalse(tekst.cist(lose + " " + ok), lose)
        self.assertFalse(tekst.cist("Bez poveznice."))
        self.assertFalse(tekst.cist("https://memesonar.app.evil.io/x"))

    def test_a_token_named_like_an_order_or_a_missing_number_gives_no_draft(self):
        d = {"sim": "GIGAFROG", "n": 199, "min": 498765, "m": 15, "k": 2, "px": 0.1}
        self.assertIsNotNone(tekst.napisi({"vrsta": "volumen", "d": d}))
        self.assertIsNone(tekst.napisi({"vrsta": "volumen", "d": dict(d, sim="BUY")}))
        self.assertIsNone(tekst.napisi({"vrsta": "volumen", "d": dict(d, min=None)}))


class Posao(Base):
    def dan(self, n):
        """One day later on the same data: only what is remembered decides."""
        return posao.prolaz(NOW + n * D, log=tiho)

    def test_at_most_three_a_day_one_of_a_kind(self):
        self.assertTrue(posao.prolaz(NOW, log=tiho))
        r = self.redovi()
        self.assertEqual(len(r), 3)
        self.assertEqual(len({x["vrsta"] for x in r}), 3)
        self.assertLessEqual(sum(1 for x in r if x["mint"]), posao.MAX_IMENA)
        posao.prolaz(NOW + H, log=tiho)
        self.assertEqual(len(self.redovi()), 3)

    def test_no_repeats(self):
        gotovo = {v: f(NOW) for v, f in C.IZVORI.items()}
        for lista in gotovo.values():
            for k in lista:
                k["istek"] = NOW + 90 * D
        with mock.patch.dict(C.IZVORI, {v: (lambda now, v=v: [dict(k) for k in gotovo[v]]) for v in C.IZVORI}), \
                mock.patch.object(posao, "MAX_OTVORENIH", 999):
            for n in range(29):
                self.dan(n)
        r = sorted(self.redovi(NOW + 29 * D), key=lambda x: x["ts"])
        imena = [x["mint"] for x in r if x["mint"]]
        self.assertEqual(len(imena), len(set(imena)))                     # a token once in 30 days, whatever the fact
        self.assertEqual(sum(1 for x in r if x["vrsta"] == "bondanje"), 1)
        self.assertEqual(sum(1 for x in r if x["vrsta"] == "namjesteni"), 1)
        self.assertGreater(len({x["vrsta"] for x in r}), 5)
        for v, razmak in posao.RAZMAK.items():
            ts = [x["ts"] for x in r if x["vrsta"] == v]
            self.assertTrue(all(b - a >= razmak * D - D // 4 for a, b in zip(ts, ts[1:])), v)

    def test_a_dismissed_draft_does_not_come_back(self):
        posao.prolaz(NOW, log=tiho)
        r = self.redovi()
        for x in r:
            self.assertTrue(store.oznaci(x["id"], store.ODBACENO, NOW))
            self.assertFalse(store.oznaci(x["id"], store.KOPIRANO, NOW))
        self.assertEqual(self.redovi(), [])
        posao.prolaz(NOW + H, log=tiho)
        self.assertEqual(self.redovi(), [])

    def test_no_pile_while_nobody_looks(self):
        with mock.patch.object(posao, "MAX_OTVORENIH", 2):
            posao.prolaz(NOW, log=tiho)
        self.assertEqual(len(self.redovi()), 2)

    def test_a_broken_source_costs_only_itself_and_the_log_says_so(self):
        log = []
        with mock.patch.dict(C.IZVORI, {"bitcoin": mock.Mock(side_effect=sqlite3.OperationalError("database is locked"))}):
            self.assertTrue(posao.prolaz(NOW, log=log.append))
        self.assertEqual(len(self.redovi()), 3)
        self.assertIn("bitcoin greška (OperationalError: database is locked)", "\n".join(log))
        self.assertIn("volumen 14", "\n".join(log))

    def test_empty_server(self):
        with tempfile.TemporaryDirectory(dir=TMP) as d:
            stog = self._okolina(d)
            try:
                self.assertTrue(posao.prolaz(NOW, log=tiho))
                self.assertIn("Danas nema novog nacrta", U.page(now=NOW)[1])
            finally:
                for p in reversed(stog):
                    p.stop()


class Stranica(Base):
    def test_page_says_the_owner_decides_and_shows_both_texts(self):
        self.assertIn("Danas nema novog nacrta", U.page(now=NOW)[1])       # no database yet
        posao.prolaz(NOW, log=tiho)
        t = U.page(now=NOW)[1]
        self.assertIn("Ništa se ne objavljuje samo: ti odlučuješ", t)
        self.assertEqual(t.count("<section class=on-k>"), 3)
        self.assertEqual(t.count(">Kopiraj</button>"), 6)
        self.assertEqual(t.count("Odbaci nacrt"), 3)
        for m in M.values():
            self.assertNotIn(m, t)

    def test_todays_numbers_and_a_fact_that_no_longer_holds(self):
        posao.prolaz(NOW, log=tiho)
        con = store.connect()
        with con:
            store.dodaj(con, dict(C.namjesteni(NOW)[0], istek=NOW + 3 * D), NOW, "2026-12-25")
        con.close()
        t = U.page(now=NOW)[1]
        self.assertIn("PICKLE", t)
        self.assertIn("njih 42", t)
        self.sql("midcap", ("UPDATE zdravlje SET ishod='nezdrav', kod='namjesteno' WHERE mint=?", (M["PICKLE"],)))
        t = U.page(now=NOW)[1]
        self.assertNotIn("PICKLE", t)                                      # staged since the morning: its name is gone too
        self.assertIn("Ovo više ne vrijedi", t)
        self.assertIn("njih 43", t)                                        # the week's count is today's, not the morning's
        self.assertLess(t.index("njih 43"), t.index("Ovo više ne vrijedi"))
        S.btc_pomak(self.d, NOW + D, "spot", 1)                            # a new move in the same direction is another fact
        self.assertNotIn("Bitcoin +", U.page(now=NOW + D - 4 * H)[1])

    def test_expired_drafts_are_gone(self):
        posao.prolaz(NOW, log=tiho)
        self.assertEqual(self.redovi(NOW + 40 * D), [])

    def test_a_busy_database_is_not_still_true(self):
        posao.prolaz(NOW, log=tiho)
        with mock.patch.dict(C.IZVORI, {"bitcoin": mock.Mock(side_effect=sqlite3.OperationalError("locked"))}), mock.patch("sys.stderr"):
            t = U.page(now=NOW)[1]
        self.assertIn("ne mogu pročitati", t)
        self.assertNotIn("Bitcoin +", t)
        self.assertEqual(t.count(">Kopiraj</button>"), 4)

    def test_the_two_buttons(self):
        posao.prolaz(NOW, log=tiho)
        i = self.redovi()[0]["id"]
        self.assertTrue(U.post("/objave/kopirano", {"i": str(i)}))
        self.assertIn("Već kopirano", U.page(now=NOW)[1])
        self.assertEqual(U.page(now=NOW)[1].count(" hidden> Već kopirano."), 2)
        self.assertTrue(U.post("/objave/odbaci", {"i": str(i)}))
        self.assertEqual(len(self.redovi()), 2)
        for path, f in (("/objave/odbaci", {}), ("/objave/odbaci", {"i": "x"}), ("/objave/odbaci", {"i": "999"}), ("/objave/objavi", {"i": "1"})):
            self.assertFalse(U.post(path, f))

    def test_english_walk_has_no_missing_segment(self):
        from ui import i18n
        posao.prolaz(NOW, log=tiho)
        prazno = U.page(now=NOW + 90 * D)[1]
        puno = U.page(now=NOW)[1]
        with mock.patch.dict(C.IZVORI, {"bitcoin": mock.Mock(side_effect=sqlite3.OperationalError("x")), "novcanici": lambda n: []}), mock.patch("sys.stderr"):
            lose = U.page(now=NOW)[1]
        self.assertIn("Ovo više ne vrijedi", lose)
        from ui import html as UH
        imena = "".join(f"<h2>{x}</h2>" for x in tekst.NAZIV.values())
        for t in (imena, prazno, puno, lose, UH.page(*U.page(now=NOW), "/objave")):
            fali = []
            i18n._load()
            tok = i18n.LANG.set("en")
            try:
                with mock.patch.object(i18n, "_auto", {}), mock.patch.object(i18n, "_queue", lambda k, label=False: fali.append(k)):
                    out = i18n._walk(t)
            finally:
                i18n.LANG.reset(tok)
            self.assertEqual(fali, [])
        self.assertIn("Post drafts", out)
        self.assertIn("Nothing is posted by itself", out)
        import html
        cijeli = html.unescape(out)
        for r in self.redovi():                                             # copied exactly as written, also from the English app
            for t in tekst.napisi(C.provjeri(r, NOW)).values():
                self.assertIn(t, cijeli)
        self.assertIn("Što ga je nosilo", out)                              # the Croatian draft stays Croatian


class Granice(unittest.TestCase):
    """Nothing is posted, nothing costs money, nothing that trades reads the drafts, nothing public changes."""
    PAKET = ["objave/__init__.py", "objave/cinjenice.py", "objave/tekst.py", "objave/store.py", "objave/posao.py", "ui/objavestr.py"]

    def test_no_module_that_sends_or_pays(self):
        zabranjeno = {"urllib", "requests", "http", "socket", "smtplib", "subprocess", "critic", "share", "trade", "event_calendar", "usage", "live", "paper",
                      "kol.xapi", "report.mail"}
        for f in self.PAKET:
            with open(os.path.join(ROOT, f), encoding="utf-8") as h:
                src = h.read()
            for n in ast.walk(ast.parse(src)):
                imena = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
                for x in imena:
                    self.assertFalse(x in zabranjeno or x.split(".")[0] in zabranjeno, (f, x))
            self.assertNotRegex(src, r"https?://(?!memesonar\.app|\\S)")

    def test_only_the_page_and_the_scheduler_know_the_package(self):
        tko = set()
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "output")]
            for f in fs:
                if f.endswith((".py", ".sh", ".yaml")):
                    p = os.path.relpath(os.path.join(d, f), ROOT)
                    with open(os.path.join(d, f), encoding="utf-8", errors="ignore") as h:
                        if re.search(r"from objave\b|import objave\b|objave\.db|OBJAVE_DB|objavestr|objave/posao\.py", h.read()):
                            tko.add(p)
        self.assertEqual(tko, {"objave/__init__.py", "objave/posao.py", "objave/store.py", "ui/objavestr.py", "run_ui.py", "run_sched.py", "critic/deep.py", "scripts/seed_objave.py",
                               "tests/test_objave_offline.py"})
        from critic import deep
        self.assertIn("objave.db", deep.DENY_DBS)

    def test_menu_roles_and_nothing_public(self):
        from league import roles
        from ui import asistent
        from ui import html as UH
        for r in ("osnovni", "prijatelj"):
            self.assertEqual(roles.deny_get("/objave", r), "admin")
            self.assertEqual(roles.deny_post("/objave/odbaci", r), "admin")
        self.assertNotIn("/objave", UH._pages_json())
        self.assertIn("/objave", [p["href"] for p in UH.pages_extra("admin", owner=True)])
        self.assertNotIn("/objave", [p["href"] for p in UH.pages_extra("admin", owner=False)])
        self.assertNotIn("/objave", asistent.OWNER_OK)
        for f in ("ui/public.py", "ui/seoindex.py", "ui/urls.py"):
            with open(os.path.join(ROOT, f), encoding="utf-8") as h:
                self.assertNotIn('"/objave', h.read())

    def test_the_schedule(self):
        import run_sched
        e = [x for x in run_sched.VAL2 if x[0] == "objave"]
        self.assertEqual([(x[1], x[2]) for x in e], [(run_sched.daily_local_first, (["objave/posao.py", "prolaz"], 8, True, 20))])
        self.assertIn("\n  objave  objave/posao.py prolaz", run_sched.__doc__)


from tests.test_tjedni_pregled_offline import Route as _Route  # noqa: E402


class Put(unittest.TestCase):
    """Through run_ui: the owner only, a form token on every change, noindex, in no sitemap."""
    setUp0, tearDown0, call, login = _Route.setUp, _Route.tearDown, _Route.call, _Route.login

    def setUp(self):
        self.setUp0()
        con = store.connect()
        with con:
            store.dodaj(con, {"vrsta": "raspolozenje", "kljuc": "rasp:1", "d": {}, "istek": 4e9}, 1, "2026-12-25")
        con.close()

    def tearDown(self):
        self.tearDown0()

    def stanje(self):
        con = store.ro()
        try:
            return con.execute("SELECT stanje FROM nacrt").fetchone()[0]
        finally:
            con.close()

    def test_owner_only(self):
        import urllib.parse
        import urllib.request
        jure, ivan = self.login("Jure", "jurepw"), self.login("Ivan", "ivanpw")
        with mock.patch.object(U, "page", side_effect=AssertionError("built")):
            self.assertEqual(self.call("/objave", cookie=ivan)[0], 403)
            self.assertIn(self.call("/objave")[0], (302, 303, 401))
        code, hdr, body = self.call("/objave", cookie=jure)
        self.assertEqual(code, 200)
        self.assertIn("ti odlučuješ", body)
        self.assertIn("noindex", (hdr.get("X-Robots-Tag") or "") + body)
        self.assertEqual(self.call("/objave/odbaci", {"i": "1"}, ivan)[0], 403)
        bez = urllib.request.Request(self.base + "/objave/odbaci", headers={"Cookie": jure, "Origin": self.base}, data=urllib.parse.urlencode({"i": "1"}).encode())
        with self.assertRaises(urllib.error.HTTPError) as e:                # the owner's login without the form token
            self.opener.open(bez)
        self.assertEqual(e.exception.code, 403)
        self.assertEqual(self.stanje(), "novo")
        self.assertEqual(self.call("/objave/kopirano", {"i": "1", "ajax": "1"}, jure)[0], 200)
        self.assertEqual(self.stanje(), "kopirano")
        code, hdr, _b = self.call("/objave/odbaci", {"i": "1"}, jure)
        self.assertEqual((code, hdr["Location"]), (303, "/objave"))
        self.assertEqual(self.stanje(), "odbaceno")
        self.assertEqual(self.call("/objave/odbaci", {"i": "77", "ajax": "1"}, jure)[0], 503)
        self.assertNotIn("/objave", self.call("/sitemap.xml")[2])
        self.assertNotIn("/objave", self.call("/robots.txt")[2])


if __name__ == "__main__":
    unittest.main()
