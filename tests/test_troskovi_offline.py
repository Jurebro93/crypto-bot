"""Tjedni pregled troška koji se sam puni (usage/troskovi.py, 8.12.2026., revizija prijedlog 13), offline:

  - every source in one table: week and month to date from our meters, fixed plans from usage/izvori.json labelled
    "cijena plana, nije mjereno", the configured cap (X caps as the process sees them), the day the cap is reached
  - warnings: cap before the period ends, the provider's account grows outside our meter (Apify), a meter that stopped,
    a missing daily cost row; none for the hackathon key that is spent to its cap on purpose
  - "what was read": rows written per table this week, "nije mjereno" where the table is not there
  - the weekly section and the morning report carry it; ops/health --hourly logs a stopped meter
  - no key, env name or address in the e-mail text

    python3 -m unittest tests.test_troskovi_offline
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from usage import daily, troskovi  # noqa: E402

D = 86400
TODAY = 1796688000            # 2026-12-08 00:00 UTC (Tuesday)
NOW = TODAY + 6 * 3600 + 1800
DAYS = [TODAY - k * D for k in range(14, 0, -1)]   # 24.11. ... 7.12.


def row(ts, i, **over):
    """One usage/daily row; i = index of the day (0 = 24.11.)."""
    dec = ts >= TODAY - 7 * D
    k = sum(1 for t in DAYS if TODAY - 7 * D <= t <= ts)   # days of December so far, this one included
    d = {"day": troskovi._day(ts), "ts": ts + D - 60,
         "twitterapi": {"usd": 1.9, "dijelovi": {"timeline": 1.9}},
         "xbudzet": {"persist": True, "mjesec": round(1.9 * k, 4) if dec else 0.0},
         "openai": {"usd": 1.0, "poziva": 5, "po_vrsti": {"makroinf": 1.0}},
         "vijece": {"openai_usd": 0.2, "claude_usd": 0.3},
         "ai": {"usd": 0.0},
         "helius": {"krediti_bot": 180000, "racun": {"used": 1_000_000 + 180000 * i, "lim": 10_000_000,
                                                    "ts": ts + D - 120, "dan": 180000, "stale": False}},
         "coingecko": {"kljuc": 5000, "racun": {"used": 5000 * k, "credit": 100000, "ts": ts + D - 300}},
         "pumpportal": {"tradeova": 20000, "sol": 0.02},
         "apify": {"usd_bot": 0.0, "po_izvoru": {}, "racun": {"used": 93.0 + 0.5 * i, "lim": 100.0,
                                                               "ts": ts + D - 120, "dan": 0.5, "stale": False}},
         "birdeye": {"cu_mjesec": 300 * k if dec else 9000, "strop": 25000}}
    d.update(over)
    return d


class Table(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.usage = os.path.join(self.tmp.name, "usage.db")
        for i, ts in enumerate(DAYS):
            daily.save(row(ts, i), self.usage)
        daily.save(row(TODAY, 14, twitterapi={"usd": 99.0}), self.usage)     # today (partial): left out
        env = mock.patch.dict(os.environ, {"X_DAY_USD": "2", "X_MONTH_USD": "50", "DATA_DIR": self.tmp.name,
                                           "LIVE_MAX_TRADES_DAY": "20000"})
        env.start()
        self.addCleanup(env.stop)
        oa = mock.patch.object(troskovi, "_openai_day_cap", return_value=1.2)
        oa.start()
        self.addCleanup(oa.stop)

    def t(self, **kw):
        kw.setdefault("lt", {"dani": {troskovi._day(t): 15000 for t in DAYS[-7:]}, "mjesec_racun": 120000})
        kw.setdefault("sol_usd", 100.0)
        return troskovi.tablica(NOW, self.usage, **kw)

    def by(self, t):
        return {r["kljuc"]: r for r in t["izvori"]}

    def test_every_source_with_week_month_cap(self):
        t = self.t()
        self.assertEqual((t["od"], t["do"], t["dana"]), ("2026-12-01", "2026-12-07", 7))
        r = self.by(t)
        for k in ("helius", "coingecko", "coingecko_hackathon", "twitterapi", "apify", "openai", "anthropic", "xai",
                  "pumpportal", "render", "birdeye"):
            self.assertIn(k, r)
        # X: the week and the month from our meter, the caps as configured (env lowers the code's 5 / 100)
        self.assertAlmostEqual(r["twitterapi"]["tjedan"], 13.3)
        self.assertAlmostEqual(r["twitterapi"]["mjesec"], 13.3)
        self.assertEqual(r["twitterapi"]["usd_vrsta"], "izmjereno")
        self.assertIn("2,00 $/dan, 50,00 $/mjesec (postavljeno)", r["twitterapi"]["strop"])
        # 50 - 13.3 = 36.7 at 1.9 a day = 19.3 days from 8.12. -> 27.12., before 1.1.
        self.assertEqual(r["twitterapi"]["dosezanje_txt"], "oko 27.12., prije kraja razdoblja (01.01.)")
        # Helius: the account's own number this cycle, the plan price labelled, no warning at this pace
        self.assertEqual(r["helius"]["mjesec"], 1_000_000 + 180000 * 13)
        self.assertEqual((r["helius"]["usd_mjesec"], r["helius"]["usd_vrsta"]), (49.0, "plan"))
        self.assertIn("ne prije kraja razdoblja (30.12.)", r["helius"]["dosezanje_txt"])
        self.assertIn("račun 3.340.000 kredita od 10.000.000 kredita", r["helius"]["stanje"])
        # CoinGecko: the /key reading of the month, the plan price
        self.assertEqual(r["coingecko"]["mjesec"], 35000)
        self.assertEqual((r["coingecko"]["usd_mjesec"], r["coingecko"]["usd_vrsta"]), (35.0, "plan"))
        # hackathon: our calls, the account's month, a cap but no warning (spent to its cap on purpose)
        self.assertEqual((r["coingecko_hackathon"]["tjedan"], r["coingecko_hackathon"]["mjesec"]), (105000, 120000))
        # daily caps: OpenAI 1.0 + council 0.2 = 1.2 = the cap every day
        self.assertAlmostEqual(r["openai"]["tjedan"], 8.4)
        self.assertEqual(r["openai"]["dosezanje_txt"], "dnevni strop dosegnut 7 od 7 dana")
        self.assertEqual(r["pumpportal"]["dosezanje_txt"], "dnevni strop dosegnut 7 od 7 dana")
        self.assertEqual(r["pumpportal"]["usd_vrsta"], "procjena")
        self.assertAlmostEqual(r["pumpportal"]["usd_tjedan"], 14.0)
        # what we cannot see is said so
        self.assertIn("nije vidljivo nama", r["twitterapi"]["stanje"])
        self.assertIn("nije vidljivo nama", r["openai"]["stanje"])
        # the fixed plans are in the total, apart from what was metered
        self.assertAlmostEqual(t["zbroj"]["plan_mjesec"], 27.5 + 49 + 35 + 0 + 0)
        self.assertAlmostEqual(t["zbroj"]["plan"], (27.5 + 49 + 35) * 7 / 30)
        self.assertAlmostEqual(t["zbroj"]["izmjereno"], 13.3 + 3.5 + 8.4 + 2.1)   # X, Apify account, OpenAI, Claude

    def test_warnings_cap_and_outside_meter(self):
        w = self.t()["upozorenja"]
        self.assertTrue(any(x.startswith("X (twitterapi.io): ovim tempom strop (50,00 $)") for x in w), w)
        # Apify: 99.5 of 100 on the 7th, 0.5 a day -> 9.12., before the cycle ends on the 11th
        self.assertTrue(any(x.startswith("Apify: ovim tempom strop") and "11.12." in x for x in w), w)
        self.assertTrue(any("Apify: račun je ovaj tjedan narastao 3,50 $, a bot je izbrojao 0,00 $" in x for x in w), w)
        self.assertFalse(any("Helius" in x for x in w), w)
        # CoinGecko main key: 35,000 of 100,000 at 5,000 a day -> 21.12., before the month ends
        self.assertTrue(any(x.startswith("CoinGecko (glavni ključ): ovim tempom strop (100.000 poziva) bit će "
                                         "dosegnut oko 21.12.") for x in w), w)
        self.assertFalse(any("hackathon" in x for x in w), w)          # spent to its cap on purpose
        self.assertFalse(any(s in x for x in w for s in ("brojač nije", "javlja grešku", "nije spremljen", "nije svježe")), w)

    def test_meter_stopped_and_missing_row(self):
        for ts in DAYS[-2:]:
            daily.save(row(ts, 0, twitterapi={"usd": 0.0}, helius={"greska": "OperationalError: x"}), self.usage)
        w = self.t()["upozorenja"]
        self.assertTrue(any(x.startswith("X (twitterapi.io): brojač nije izbrojao ništa od 06.12.") for x in w), w)
        self.assertTrue(any(x.startswith("Helius: brojač troška za 07.12. javlja grešku") for x in w), w)
        con = sqlite3.connect(self.usage)
        con.execute("DELETE FROM daily_cost WHERE day = '2026-12-07'")   # the test's own temp copy
        con.commit()
        con.close()
        w = troskovi.upozorenja(NOW, self.usage, lt={})
        self.assertTrue(any(x.startswith("Dnevni zapis troška za 07.12. nije spremljen") for x in w), w)
        self.assertEqual(troskovi.health_lines(NOW, self.usage),
                         ["trošak: Dnevni zapis troška za 07.12. nije spremljen: posao koji zapisuje trošak nije prošao."])

    def test_stale_account_reading(self):
        stale = row(DAYS[-1], 13)
        stale["apify"]["racun"]["stale"] = True
        daily.save(stale, self.usage)
        w = self.t()["upozorenja"]
        self.assertTrue(any(x.startswith("Apify: očitanje računa nije svježe") for x in w), w)

    def test_nothing_saved(self):
        empty = os.path.join(self.tmp.name, "prazno.db")
        t = troskovi.tablica(NOW, empty, lt={}, sol_usd=0)
        r = self.by(t)
        self.assertEqual(t["upozorenja"], [])
        self.assertIsNone(r["twitterapi"]["tjedan"])
        self.assertEqual(troskovi.fmt(r["twitterapi"]["tjedan"], "$"), "nije mjereno")
        self.assertEqual(r["openai"]["dosezanje_txt"], "nije mjereno")
        self.assertEqual(r["helius"]["usd_vrsta"], "plan")                 # the plan price is known without a meter

    def test_what_was_read(self):
        con = sqlite3.connect(os.path.join(self.tmp.name, "kol.db"))
        con.execute("CREATE TABLE calls (id INTEGER, ts INTEGER)")
        con.executemany("INSERT INTO calls VALUES (?,?)", [(1, DAYS[-1] + 10), (2, DAYS[-3]), (3, DAYS[0])])
        con.commit()
        con.close()
        r = self.by(self.t(citanje=True))
        self.assertIn("pozivi influencera: 2 novih redaka", r["twitterapi"]["procitano"])
        self.assertIn("objave makro influencera: nije mjereno", r["twitterapi"]["procitano"])
        for x in r.values():   # plain words for the owner: no database or table names (review 8.12.)
            self.assertNotRegex(x["procitano"] or "", r"\.db|/calls|_trades|i2_part|vijece_ocjene")
            self.assertNotRegex(x["stanje"] or "", r"Admin API|/key|longtail|limits")
        self.assertIn("čitaju: pozivi influencera", r["twitterapi"]["procitano"])
        self.assertTrue(r["apify"]["procitano"].startswith("nije mjereno"))
        self.assertTrue(r["openai"]["procitano"].startswith("nije mjereno (nema tablica"))

    def test_what_the_helius_night_job_filled(self):
        """10.12. (Helius plan, review): the first buyers and first 30 minutes the night job read from Helius are in
        the Helius row; the first buyers taken from the stored CoinGecko trades (0 credits) are not."""
        os.makedirs(os.path.join(self.tmp.name, "longtail_data"))
        con = sqlite3.connect(os.path.join(self.tmp.name, "longtail_data", "survival.db"))
        con.execute("CREATE TABLE fb_read (pool TEXT, src TEXT, read_ts INTEGER)")
        con.execute("CREATE TABLE early30 (pool TEXT, src TEXT, read_ts INTEGER)")
        con.executemany("INSERT INTO fb_read VALUES (?,?,?)",
                        [("a", "helius", DAYS[-1] + 10), ("b", "helius", DAYS[-2]), ("c", "gecko", DAYS[-1]),
                         ("d", "helius", DAYS[0] - 1)])
        con.execute("INSERT INTO early30 VALUES ('a', 'helius', ?)", (DAYS[-1] + 20,))
        con.commit()
        con.close()
        h = self.by(self.t(citanje=True))["helius"]["procitano"]
        self.assertIn("prvi kupci bondanja: 2 novih redaka", h)
        self.assertIn("prvih 30 minuta uzorka bondanja: 1 novih redaka", h)
        self.assertIn("hackathon stranice, tracker i provjera tokena", h)
        self.assertNotRegex(h, r"\.db|fb_read|early30")

    def test_daily_cap_not_measured_without_meter(self):
        """Review 8.12.: rows that hold nothing for a source say "nije mjereno", not "dosegnut 0 od 7 dana"."""
        rows = [{"day": troskovi._day(t), "ts": t, "twitterapi": {"usd": 1.0}} for t in DAYS[-7:]]
        r = self.by(self.t(rows=rows))
        for k in ("openai", "anthropic", "pumpportal"):
            self.assertEqual(r[k]["dosezanje_txt"], "nije mjereno", k)

    def test_weekly_section_survives_overview_failure(self):
        from report import tjedni
        with mock.patch.object(troskovi, "tablica", side_effect=RuntimeError("x")):
            t = tjedni.collect(NOW, {"usage": self.usage, "hype": os.path.join(self.tmp.name, "h.db")}, sol_usd=100.0)
        self.assertIsNotNone(t)
        self.assertIsNone(t.get("pregled"))

    def test_hackathon_from_longtail_db(self):
        p = os.path.join(self.tmp.name, "survival.db")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("CREATE TABLE calls (day TEXT, job TEXT, n INTEGER, PRIMARY KEY (day, job))")
        con.execute("INSERT INTO kv VALUES ('key_usage', ?)", (str({"current_total_monthly_calls": 4321}),))
        con.executemany("INSERT INTO calls VALUES (?,?,?)", [("2026-12-07", "live", 10), ("2026-12-07", "wallet", 5)])
        con.commit()
        con.close()
        lt = troskovi.hackathon(NOW, p)
        self.assertEqual(lt, {"dani": {"2026-12-07": 15}, "mjesec_racun": 4321})
        self.assertIsNone(troskovi.hackathon(NOW, os.path.join(self.tmp.name, "nema.db")))

    def test_html_labels_and_no_secrets(self):
        from report import render
        body = troskovi.html(self.t(citanje=True), render)
        for s in ("Svi izvori: tjedan, mjesec, strop", "cijena plana, nije mjereno", "Nijedan iznos nije s računa",
                  "Upozorenja o trošku", "Što je pročitano i stanje računa", "procjena (SOL po današnjoj cijeni)",
                  "0 $ u botu"):
            self.assertIn(render.e(s), body, s)
        for bad in ("X_DAY_USD", "X_MONTH_USD", "API_KEY", "LONGTAIL_", "SOLANA_", "TOKEN", "@"):
            self.assertNotIn(bad, body)

    def test_weekly_section_and_morning_report(self):
        from report import dnevni, render, tjedni
        with mock.patch.object(troskovi, "hackathon", return_value={}):
            t = tjedni.collect(NOW, {"usage": self.usage, "league": None}, sol_usd=100.0)
        self.assertIn("pregled", t)
        body = tjedni.html(t, render)
        self.assertIn("Svi izvori: tjedan, mjesec, strop", body)
        # the morning report: warnings one line each; on a Monday the weekly section carries them instead
        d = {"trosak_upozorenja": ["Apify: ovim tempom strop će biti dosegnut."]}
        data = {"ts": NOW, "dnevni": d}
        html = dnevni.render(data, None, "pravila")
        self.assertIn("Trošak: upozorenja", html)
        self.assertIn("Apify: ovim tempom strop će biti dosegnut.", html)
        data["tjedni_trosak"] = t
        html = dnevni.render(data, None, "pravila")
        self.assertNotIn("Trošak: upozorenja", html)
        self.assertIn("Upozorenja o trošku", html)
        self.assertNotIn("Trošak: upozorenja", dnevni.render({"ts": NOW, "dnevni": {}}, None, "pravila"))

    def test_morning_collect_reads_the_warnings(self):
        from report import dnevni
        with mock.patch.object(troskovi, "upozorenja", return_value=["x"]) as u, \
                mock.patch.object(dnevni, "merges_since", return_value=[]):
            d = dnevni.collect(NOW, {})
        u.assert_called_once()
        self.assertEqual(d["trosak_upozorenja"], ["x"])
        with mock.patch.object(troskovi, "upozorenja", side_effect=RuntimeError("x")), \
                mock.patch.object(dnevni, "merges_since", return_value=[]):
            self.assertEqual(dnevni.collect(NOW, {})["trosak_upozorenja"], [])

    def test_health_hourly_logs_a_stopped_meter(self):
        from ops import health
        with mock.patch.object(troskovi, "health_lines", return_value=["trošak: X stao"]), \
                mock.patch.object(health, "line"), mock.patch.object(health.dbs, "hourly"), \
                mock.patch("ops.logrot.rotate"), mock.patch("event_calendar.http.prune", return_value=(0, 0)), \
                mock.patch("event_calendar.http.breakdown", return_value={}), \
                mock.patch("builtins.print") as pr:
            health.main(["--hourly"])
        self.assertTrue(any(c.args and c.args[0] == "trošak: X stao" for c in pr.call_args_list))


class Arithmetic(unittest.TestCase):
    def test_dosezanje(self):
        self.assertIsNone(troskovi.dosezanje(10, 1, 0, TODAY, TODAY + 10 * D))
        self.assertEqual(troskovi.dosezanje(100, 1, 100, TODAY, TODAY + D)["vec"], True)
        z = troskovi.dosezanje(90, 2, 100, TODAY, TODAY + 10 * D)
        self.assertEqual((z["kada"], z["prije_kraja"]), (TODAY + 5 * D, True))
        self.assertFalse(troskovi.dosezanje(90, 0.5, 100, TODAY, TODAY + 10 * D)["prije_kraja"])
        self.assertIsNone(troskovi.dosezanje(90, 0, 100, TODAY, TODAY + 10 * D)["kada"])

    def test_plans_config(self):
        cfg = troskovi.config()
        for k in ("render", "helius", "coingecko", "coingecko_hackathon"):
            self.assertIn("usd_mjesec", cfg["planovi"][k])
            self.assertIn("nije potvrđeno", cfg["planovi"][k]["osnova"]) if k != "coingecko_hackathon" else None
        self.assertIn("coingecko_hackathon", cfg["do_stropa"])


if __name__ == "__main__":
    unittest.main()
