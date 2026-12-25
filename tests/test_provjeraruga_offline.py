"""/provjera-ruga and the token page's rug section (8.12.2026., USKLADI-RUG) on synthetic tocnost.db and rug.db files:
the page opens with the measured answer, says "still measuring" without a night, hides the newest-checks list without
rug.db, never shows a dev wallet or a flag/threshold text, links every token to its #provjera-ruga section; the token
page has the anchor, plain words and the link; every new string has an English entry. No network."""
import calendar
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tocnost import izvori, stat, store  # noqa: E402
from ui import data, i18n, pages  # noqa: E402
from ui import provjeraruga as PR  # noqa: E402
from ui import rugtocnost as RT  # noqa: E402

DAY = 86400
NOW = calendar.timegm((2026, 12, 8, 3, 0, 0))
DEV = "DevWa11etQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQQ"
M1 = "BonkMintAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAApump"
M2 = "NoSymMintBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBpump"
RUG = {"PROLAZI": (800, 48), "OPREZ": (300, 50), "VISOK RIZIK": (100, 40), "ODBAČEN": (40, 11)}
TOP = {"prolazi": (60, 3), "oprez": (20, 4), "pao": (30, 12)}
NB = " "


def stat_rows(counts):
    out, i = [], 0
    for b, (n, k) in counts.items():
        for j in range(n):
            i += 1
            ts = NOW - 5 * DAY + i
            out.append({"subject": f"{b}-{j}", "ts": ts, "bucket": b, "outcome": int(j < k), "resolved_ts": ts + DAY})
    return out


def save_night(path, scores):
    con = store.connect(path)
    try:
        for score, counts in scores.items():
            store.save(con, NOW, score, stat.aggregate(stat_rows(counts), izvori.SPECS[score], NOW))
        con.commit()
    finally:
        con.close()


SCHEMA = ("CREATE TABLE rug_reports (mint TEXT, checked_at INTEGER, symbol TEXT, verdict TEXT, score REAL, "
          "wash_score REAL, bundle_pct REAL, sniper_pct REAL, cluster_pct REAL, top10_pct REAL, dev TEXT, data TEXT, "
          "PRIMARY KEY (mint, checked_at))")


def rug_db(path, reports):
    """reports: [(mint, checked_at, symbol, verdict, data dict)] as run_rug.save writes them (dev wallet included)."""
    con = sqlite3.connect(path)
    con.execute(SCHEMA)
    for mint, ts, sym, verdict, d in reports:
        con.execute("INSERT INTO rug_reports VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mint, ts, sym, verdict, 40, 0, 12, 3, 5, 38, DEV, json.dumps(dict(d, dev={"wallet": DEV}))))
    con.commit()
    con.close()


def text(html, sep=" "):
    """Visible text: tags -> sep (" " between table cells, "" inside a sentence), styles out, one space."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", sep, re.sub(r"<style>.*?</style>", "", html, flags=re.S))
                  .replace(NB, " "))


FLAGS = {"flags": ["likvidnost povučena (LP ispod $5k)", "dev drži 12% (prag 5%)"],
         "hard_fails": ["mint authority aktivan ($5k)"]}


class Base(unittest.TestCase):
    def setUp(self):
        store.clear_cache()
        self.addCleanup(store.clear_cache)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.toc = os.path.join(self.tmp.name, "tocnost.db")
        self.rug = os.path.join(self.tmp.name, "rug.db")
        self.cal = os.path.join(self.tmp.name, "calendar.db")
        env = mock.patch.dict(os.environ, {"TOCNOST_DB": self.toc})    # also where the token page logs what it shows
        env.start()
        self.addCleanup(env.stop)
        g = mock.patch.dict(data.GROUPS, {"rug": [self.rug, self.cal]})
        g.start()
        self.addCleanup(g.stop)

    def page(self):
        title, body = PR.page({}, now=NOW)
        self.assertEqual(title, "Provjera ruga")
        return body


class Page(Base):
    def test_opens_with_the_measured_answer(self):
        save_night(self.toc, {"rug": RUG, "topcheck": TOP})
        rug_db(self.rug, [(M1, NOW - 3600, "BONK", "OPREZ", FLAGS)])
        body = self.page()
        self.assertIn('<h1 class="ms-h1">Provjera ruga</h1>', body)
        self.assertIn('<p class="ms-sub">s izmjerenom točnošću</p>', body)
        ans = re.search(r'<p class="pr-ans">(.*?)</p>', body).group(1)
        self.assertEqual(text(ans, ""), RT.recenica(RT.sazetak(self.toc), "hr").replace("1.240", "1 240"))
        t = text(ans, "")
        for part in ("označila rizičnima, 36 % (51 od 140) je idući dan bilo rugano ili srušeno",
                     "od onih koje je propustila 6 % (48 od 800)", "od svih provjerenih 12 % (149 od 1 240 provjera",
                     "od 8.11. do 7.12.", "pravilo je zadnji put promijenjeno 4.11."):
            self.assertIn(part, t)
        # the answer first, then the reasons, the counts, the list
        order = [body.index(x) for x in ('class="pr-ans"', 'class="pr-why"', 'id="presude"', 'id="zadnje"')]
        self.assertEqual(order, sorted(order))
        why = text(re.search(r'<ul class="pr-why">(.*?)</ul>', body).group(1))
        self.assertIn("Mint authority, Freeze authority", why)
        self.assertIn("„Rugano ili srušeno” znači: u idućem danu token je rugan ili je izgubio većinu vrijednosti.", why)
        self.assertIn("nakon zadnje promjene pravila (4.11.) iz zadnjih 30 dana", why)
        tab = text(re.search(r'<table class="pr-t">(.*?)</table>', body).group(1))
        for row in ("Prolazi 800 48 6 %", "Oprez 300 50 17 %", "Visok rizik 100 40 40 %", "Odbačen 40 11 28 %",
                    "Svi provjereni 1 240 149 12 %"):
            self.assertIn(row, tab)
        self.assertIn("Provjere od 8.11. do 7.12.; izračunato 8.12.", text(body))
        for gone in ("nije vidjela", "nije vidio", "VISOK RIZIK", "ODBAČEN", "PROLAZI", "MIN_N", "prve razine"):
            self.assertNotIn(gone, body)

    def test_too_few_cases_say_so_without_a_share(self):
        save_night(self.toc, {"rug": dict(RUG, **{"ODBAČEN": (5, 2)})})
        tab = text(re.search(r'<table class="pr-t">(.*?)</table>', self.page()).group(1))
        self.assertIn("Odbačen 5 2 premalo provjera", tab)

    def test_shares_never_round_to_none_or_to_all_and_a_tiny_base_has_none(self):
        # review 8.12.: "0 %" next to 3 collapsed tokens, "100 %" next to one that did not, and a share of all checked
        # on 9 cases under "still measuring" contradicted the counts beside them
        save_night(self.toc, {"rug": {"PROLAZI": (2000, 3), "OPREZ": (300, 50), "VISOK RIZIK": (400, 399)}})
        tab = text(re.search(r'<table class="pr-t">(.*?)</table>', self.page()).group(1))
        self.assertIn("Prolazi 2 000 3 &lt;1 %", tab)
        self.assertIn("Visok rizik 400 399 &gt;99 %", tab)
        self.assertNotIn(" 0 %", tab)
        self.assertNotIn("100 %", tab)
        store.clear_cache()
        save_night(self.toc, {"rug": {"PROLAZI": (5, 0), "VISOK RIZIK": (4, 1)}})
        body = self.page()
        self.assertIn("Točnost se još mjeri", re.search(r'<p class="pr-ans">(.*?)</p>', body).group(1))
        tab = text(re.search(r'<table class="pr-t">(.*?)</table>', body).group(1))
        self.assertIn("Svi provjereni 9 1 premalo provjera", tab)
        self.assertNotIn("%", tab)

    def test_without_tocnost_db_still_measuring_and_no_number(self):
        rug_db(self.rug, [(M1, NOW - 3600, "BONK", "PROLAZI", {})])
        body = self.page()
        ans = re.search(r'<p class="pr-ans">(.*?)</p>', body).group(1)
        self.assertEqual(ans, "Točnost se još mjeri: broj objavljujemo kad uzorak bude dovoljno velik.")
        self.assertIn("se još mjeri", body)
        self.assertNotIn("%", text(body))
        self.assertNotIn("pr-t", body.replace(".pr-t", ""))            # no table
        self.assertIn('id="zadnje"', body)                              # the list does not need the night
        # a night with no verdict that has enough cases: the same line, the counts are shown as counts
        save_night(self.toc, {"rug": {"PROLAZI": (5, 0), "VISOK RIZIK": (4, 1)}})
        store.clear_cache()
        body = self.page()
        self.assertIn("Točnost se još mjeri", re.search(r'<p class="pr-ans">(.*?)</p>', body).group(1))
        self.assertIn("premalo provjera", body)

    def test_without_rug_db_no_list_and_the_page_stands(self):
        save_night(self.toc, {"rug": RUG})
        body = self.page()
        self.assertNotIn("Zadnje provjere", body)
        self.assertIn('class="pr-ans"', body)
        sqlite3.connect(self.rug).close()                               # a file without the table
        self.assertNotIn("Zadnje provjere", self.page())
        import run_ui
        res = run_ui.route("/provjera-ruga", {})                        # the route: 200 (a page, not None / 404)
        self.assertEqual(res[0], "Provjera ruga")
        code, raw = run_ui.build("/provjera-ruga", {})
        self.assertEqual(code, 200)
        self.assertIn("Provjera ruga", raw.decode("utf-8"))

    def test_no_dev_wallet_no_flag_or_threshold_text(self):
        save_night(self.toc, {"rug": RUG})
        rug_db(self.rug, [(M1, NOW - 3600, "BONK", "OPREZ", FLAGS), (M2, NOW - 7200, None, "ODBAČEN", FLAGS)])
        body = self.page()
        for gone in (DEV, DEV[:4] + "…" + DEV[-4:], "$5k", "$", "likvidnost povučena", "prag", "hard", "12%",
                     "aktivan"):
            self.assertNotIn(gone, body)
        self.assertIn("BONK", body)

    def test_list_newest_report_per_token_newest_first(self):
        save_night(self.toc, {"rug": RUG})
        reps = [(f"Mint{i:02d}" + "C" * 36 + "pump", NOW - (i + 1) * 600, f"T{i:02d}", "PROLAZI", {}) for i in range(35)]
        reps += [(M1, NOW - 50 * DAY, "BONK", "VISOK RIZIK", {}), (M1, NOW - 30, "BONK", "PROLAZI", {}),
                 (M2, NOW - 90, None, "ODBAČEN", {})]
        rug_db(self.rug, reps)
        rug_db(self.cal, [(M1, NOW - 10, "BONK", "OPREZ", {})])       # the older file has a newer report of M1
        got = PR.zadnje()
        self.assertEqual(len(got), 30)
        self.assertEqual([r["mint"] for r in got[:3]], [M1, M2, "Mint00" + "C" * 36 + "pump"])
        self.assertEqual(got[0]["verdict"], "OPREZ")
        self.assertEqual(sorted(got[0]), ["checked_at", "mint", "symbol", "verdict"])   # nothing else is read
        body = self.page()
        self.assertEqual(body.count('class="ms-row"'), 30)
        self.assertIn(f'href="/token/{M1}#provjera-ruga"', body)
        self.assertIn('<span translate=no>NoSy…pump</span>', body)       # no symbol: the short token address
        rows = re.findall(r'href="/token/([^"#]+)#provjera-ruga"', body)
        self.assertEqual(rows[:3], [M1, M2, "Mint00" + "C" * 36 + "pump"])
        self.assertIn("Oprez", text(body))
        self.assertIn("Mint27", body)
        self.assertNotIn("Mint28", body)                                   # beyond the newest 30

    def test_list_shows_the_check_that_runs_every_few_minutes(self):
        """25.12.: the page said the last check was 40 days ago while the token pages were checked minutes ago."""
        from unittest import mock
        from topcheck import store as tstore
        top = os.path.join(os.path.dirname(self.rug), "topcheck.db")
        con = tstore.connect(top)
        for tok, sym, ver, rc in ((M1, "BONK", "oprez", NOW - 600), (M2, "WIF", "nepoznato", NOW - 60),
                                  ("Mint90" + "C" * 36 + "pump", "BEZ", "prolazi", None)):
            tstore.put(con, {"token": tok, "symbol": sym, "ts": NOW, "verdict": ver, "rc_ts": rc,
                             "safety_json": json.dumps({"fails": ["prag 5%"], "dev": DEV})})
        con.commit()
        con.close()
        rug_db(self.rug, [(M1, NOW - 40 * DAY, "BONK", "PROLAZI", FLAGS), (M2, NOW - 27 * DAY, "WIF", "ODBAČEN", FLAGS)])
        with mock.patch.object(tstore, "DB", top):
            got = PR.zadnje()
            body = self.page()
        self.assertEqual([(r["mint"], r["verdict"], r["checked_at"]) for r in got],
                         [(M1, "oprez", NOW - 600), (M2, "ODBAČEN", NOW - 27 * DAY)])   # no verdict / no report: not a check
        self.assertIn("prije 10 min", text(body))
        self.assertNotIn("prije 40 d", text(body))
        self.assertIn("Probna prodaja", body)              # the reasons describe the check that is listed
        self.assertNotIn(DEV, body)
        self.assertNotIn("prag", body)

    def test_topcheck_page_names_its_own_check(self):
        save_night(self.toc, {"topcheck": TOP})
        body = self.page()
        ans = text(re.search(r'<p class="pr-ans">(.*?)</p>', body).group(1), "")
        self.assertIn("Od tokena koje je obavezna provjera ruga na stranici tokena označila rizičnima, 40 % (12 od 30)", ans)
        self.assertIn("provjera od 27.11. do 7.12.; pravilo je zadnji put promijenjeno 27.11.", ans)
        self.assertIn("Probna prodaja", body)
        self.assertIn("Pao 30 12 40 %", text(re.search(r'<table class="pr-t">(.*?)</table>', body).group(1)))

    def test_reasons_use_the_check_rows_own_labels(self):
        from ui import topcheckui
        rug = {"verdict": "OPREZ", "data": {"holders": {"top10_pct": 20}, "dev": {"hold_pct": 1, "sold_pct": 0},
                                            "launch": {"bundle_pct": 3, "sniper_pct": 2}}}
        labels = set(topcheckui.ROW_LABEL.values()) | {r[0] for r in topcheckui.rug_rows(rug)}
        for score, why in PR.LOOKS.items():
            named = [x.strip() for grp in re.findall(r"\(([^)]*)\)", why) for x in grp.split(",")]
            self.assertTrue(named, score)
            self.assertEqual([x for x in named if x not in labels], [], score)
            self.assertIsNone(re.search(r"\d+ ?%|\$", why), score)          # no threshold in the words

    def test_every_role_may_open_it(self):
        from league import roles
        for r in ("osnovni", "prijatelj", "admin"):
            self.assertIsNone(roles.deny_get("/provjera-ruga", r))
        self.assertNotIn("/provjera-ruga", roles.PAGES)


class TokenPage(Base):
    def test_unchecked_token(self):
        h = pages._rug_html(None, None, NOW)
        self.assertIn('<h2 class="ms-h2" id="provjera-ruga">', h)
        self.assertNotIn("prve razine analize", h)
        self.assertIn("Ovaj token još nema punu provjeru ruga: radimo je za tokene koji uđu među kandidate za kupnju.", h)
        self.assertIn('<a href="/provjera-ruga"', h)
        self.assertIn("Koliko je provjera točna →", h)

    def test_checked_token_link_under_the_accuracy_line(self):
        save_night(self.toc, {"rug": RUG})
        rug = {"mint": M1, "verdict": "VISOK RIZIK", "checked_at": NOW - 3600,
               "data": {"flags": ["x"], "authorities": {}, "holders": {"top10_pct": 20}}}
        top = {"token": M1, "verdict": "prolazi", "ts": NOW - 60, "mcap": 1e6,
               "safety": {"checks": {"mint": ("ok", "mint authority ugašen")}, "fails": [], "warns": [], "oks": ["x"]}}
        for t, r, score in ((None, rug, "rug"), (top, rug, "topcheck")):
            h = pages._rug_html(t, r, NOW)
            self.assertIn('id="provjera-ruga"', h)
            state = re.search(r'<div class="tkp-state">(.*?)</div>', h, re.S).group(1)
            self.assertNotIn("provjera-ruga", state)       # its own block: the state line's translation key is unchanged
            self.assertIn("toc-l", state)                  # the accuracy line is still there
            self.assertLess(h.index('class="tkp-state"'), h.index('href="/provjera-ruga"'))
            self.assertLess(h.index('href="/provjera-ruga"'), h.index('class="tkp-chk"'))


class English(Base):
    """Every string of the new page and the changed token-page section has an entry in ui/i18n_en.json (nothing is
    left for the paid machine translation): the walk of ui/i18n with only the static dictionary; any segment it would
    queue, one word or many, fails the test."""

    def walk(self, html):
        missing = []
        i18n._load()
        tok = i18n.LANG.set("en")
        try:
            with mock.patch.object(i18n, "_auto", {}), \
                    mock.patch.object(i18n, "_queue", lambda k, label=False: missing.append(k)):
                names = i18n._NAMES.set(i18n._names_rx(html))
                try:
                    out = i18n._walk(html)
                finally:
                    i18n._NAMES.reset(names)
        finally:
            i18n.LANG.reset(tok)
        return missing, out

    def test_static_file_one_line_and_parses(self):
        p = os.path.join(os.path.dirname(i18n.__file__), "i18n_en.json")
        with open(p, encoding="utf-8") as f:
            raw = f.read()
        self.assertEqual(raw.count("\n"), 1)
        self.assertTrue(raw.endswith("\n"))
        d = json.loads(raw)
        self.assertEqual(raw, json.dumps(d, ensure_ascii=False) + "\n")
        self.assertEqual(d["Koliko je provjera točna →"], "How accurate the check is →")
        self.assertEqual(d["Provjera ruga"], "Rug check")

    def test_every_variant_of_the_page(self):
        bodies = []
        rug_db(self.rug, [(M1, NOW - 3600, "BONK", "OPREZ", {}), (M2, NOW - 7200, None, "ODBAČEN", {}),
                          ("Mint3" + "D" * 35 + "pump", NOW - 9000, "X", "VISOK RIZIK", {}),
                          ("Mint4" + "D" * 35 + "pump", NOW - 4 * DAY, "Y", "PROLAZI", {})])
        variants = (None, {"rug": RUG}, {"rug": dict(RUG, PROLAZI=(5, 0))}, {"rug": dict(RUG, **{"VISOK RIZIK": (3, 1),
                    "ODBAČEN": (2, 0)})}, {"topcheck": TOP}, {"topcheck": dict(TOP, prolazi=(4, 0))},
                    {"topcheck": dict(TOP, pao=(4, 0))}, {"rug": {"PROLAZI": (5, 0)}},
                    {"rug": {"PROLAZI": (2000, 3), "VISOK RIZIK": (400, 399)}})
        for i, v in enumerate(variants):
            store.clear_cache()
            path = os.path.join(self.tmp.name, f"t{i}.db")
            if v:
                save_night(path, v)
            title, body = PR.page({}, now=NOW, path=path)
            bodies.append(f"<title>{title}</title>" + body)
        for body in bodies:
            missing, out = self.walk(body)
            self.assertEqual(missing, [], json.dumps(missing, ensure_ascii=False, indent=0))
        _missing, out = self.walk(bodies[1])
        self.assertIn("Of the tokens the rug check flagged as risky,", out)
        self.assertIn(">1,240<", out)        # the app's thousands space, turned English by ui/i18n.figures
        self.assertIn(">36%<", out)
        self.assertIn("<title>Rug check</title>", out)

    def test_token_page_strings(self):
        missing, out = self.walk(pages._rug_html(None, None, NOW))
        self.assertEqual(missing, [])
        self.assertIn("This token does not have a full rug check yet", out)
        self.assertIn("How accurate the check is →", out)


if __name__ == "__main__":
    unittest.main()
