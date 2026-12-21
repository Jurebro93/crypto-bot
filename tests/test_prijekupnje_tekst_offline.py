"""prijekupnje step 2 (21.12.2026), offline: the texts and the renderer of "How this token started".

Croatian and English keys in step; every sentence built for 0, 1, 2, 5, 21 and 22 has no placeholder left, no
threshold and no per cent sign; the timing sentence for 0, 59, 60 and 3601 seconds; tiny counts print no comparison;
the showing rules of the brief; the block and the tile hold no address-shaped string; the switch.
"""
import itertools
import os
import re
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_prijekupnje as RP  # noqa: E402
import test_prijekupnje_uzorak as U  # noqa: E402
from prijekupnje import izracun, spremi  # noqa: E402
from ui import provjeraui as PU  # noqa: E402

B58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
BAD = ("or more", "ili više", "at least 5", "barem 5", "%", "{", "}", "buy now")
BAD_RX = re.compile(r"\bNone\b(?! of them)|(?i:\bkupi\b)")
NS = (0, 1, 2, 5, 21, 22)
TS = (U.G - 40 * 86400, U.G - 20 * 86400)


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<style>.*?</style>|<[^>]+>", " ", html, flags=re.S)).strip()


def cr(n, old=None, died=0, exp=0, old7=None, alive7=0, citano=None, read=U.G):
    old = n if old is None else old
    return {"n": n, "citano": n if citano is None else citano, "old_24h": old, "died_24h": min(died, old),
            "expected_died_24h": exp, "old_7d": old if old7 is None else old7, "alive_7d": alive7,
            "first_ts": TS[0] if n else None, "last_ts": (TS[1] if n > 1 else TS[0]) if n else None, "read_ts": read}


def fb(k=10, s=3, j=0, a=None, b=None, n=0, dead=0, x2=0, base=None, ed=None, ex=None, t0=None):
    return {"k": k, "span_s": s, "j": j, "n_min": a, "n_max": b, "n_tok": n, "n_x2": x2, "n_dead": dead,
            "base_n": base, "exp_dead": ed, "exp_x2": ex, "t0": t0}


class Tekstovi(unittest.TestCase):
    def test_keys_in_step_and_placeholders_equal(self):
        self.assertEqual(sorted(PU.T["en"]), sorted(PU.T["hr"]))
        for k in PU.T["en"]:
            self.assertEqual(sorted(re.findall(r"\{(\w+)\}", PU.T["en"][k])), sorted(re.findall(r"\{(\w+)\}", PU.T["hr"][k])), k)
            for lang in ("en", "hr"):
                s = PU.T[lang][k]
                self.assertNotIn("—", s)
                self.assertNotIn("%", s)
                self.assertFalse(re.search(r"(?i)\b(scam|prevar|kupi\b|buy now|guarantee)", s), (k, s))
        self.assertIn("not financial advice", PU.T["en"]["sub"])
        self.assertIn("ne financijski savjet", PU.T["hr"]["sub"])

    def test_every_sentence_for_every_count(self):
        for lang, n, k, j in itertools.product(("en", "hr"), NS, (1, 2, 5, 10), NS):
            if j > k:
                continue
            javno = {"cr": cr(n, died=n // 2, exp=n // 2, alive7=n // 3, citano=max(0, n - 1)),
                     "fb": fb(k=k, j=j, a=1 if j else None, b=n + 1 if j else None, n=n, dead=n // 2, x2=n // 4,
                              base=5000, ed=n // 2, ex=n // 5, t0=TS[0] if j else None)}
            for html in (PU.blok_html(javno, U.NOW, lang), " ".join(PU.plocica_recenice(javno, lang)),
                         PU._app_jezik(javno, U.NOW, U.MINT, lang)):
                tx = text(html)
                for bad in BAD:
                    self.assertNotIn(bad, tx.replace(U.MINT, ""), (lang, n, k, j))
                self.assertFalse(BAD_RX.search(tx), (lang, n, k, j, tx))
                self.assertFalse(B58.search(tx.replace(U.MINT, "")))

    def test_creator_showing_rules(self):
        en = lambda c: PU.kreator_recenice(c, "en")  # noqa: E731
        self.assertEqual(PU.kreator_recenice(None, "en"), ([], ""))
        lines, note = en(cr(0))
        self.assertEqual(lines, [PU.T["en"]["cr_0"]])
        self.assertIn("as read on 10 Dec 2026.", note)
        self.assertEqual(PU.kreator_recenice(cr(0), "en", nula=False), ([], ""))
        self.assertEqual(en(cr(1))[0], ["Earlier graduations from the creator wallet in our data: 1 (31 Oct 2026)."])
        two = en(cr(2, died=2, exp=1))[0]
        self.assertEqual(two, ["Earlier graduations from the creator wallet in our data: 2 (31 Oct 2026 to 20 Nov 2026)."])
        five = en(cr(5, died=4, exp=3, alive7=1))[0]
        self.assertEqual(five[1], "Died within a day: 4 of 5. Usual for graduations of the same months: about 3 of 5.")
        self.assertEqual(five[2], "Still alive after 7 days: 1 of 5.")
        self.assertEqual(len(en(cr(5, died=4, exp=None))[0]), 2)              # no month rates: no died line at all
        self.assertEqual(len(en(cr(9, old=4, old7=4, died=4, exp=3))[0]), 1)  # nine tokens, four old enough: plain count
        part = en(cr(600, citano=500, died=400, exp=390))[0]
        self.assertEqual(part[-1], "Read in full: 500 of 600.")
        self.assertNotIn("as read on", en(cr(3, read=None))[1])
        hr = PU.kreator_recenice(cr(5, died=4, exp=3, alive7=1), "hr")
        self.assertEqual(hr[0][0], "Ranija bondanja s novčanika kreatora u našim podacima: 5 (od 31. 10. 2026. do "
                                   "20. 11. 2026.).")
        self.assertTrue(hr[1].endswith("Novčanik kreatora očitan 10. 12. 2026."))
        self.assertNotIn("..", hr[1])

    def test_tiny_counts_print_no_comparison(self):
        for n in range(0, izracun.MIN_USPOREDBA):
            javno = {"cr": cr(n, died=n, exp=n), "fb": fb(j=2, a=1, b=n + 1, n=n, dead=n, base=5000, ed=n, ex=0)}
            for lang in ("en", "hr"):
                tx = text(PU.blok_html(javno, U.NOW, lang)) + " ".join(PU.plocica_recenice(javno, lang))
                for word in ("Died", "Umrlo", "died", "umrlo", "alive", "Živo", "doubled", "udvostruč", "Usual",
                             "Uobičajeno", "rate of all", "Po stopi"):
                    self.assertNotIn(word, tx, (n, lang))
        small_base = {"cr": None, "fb": fb(j=2, a=3, b=9, n=30, dead=25, base=izracun.BAZA_MIN - 1, ed=24, ex=1)}
        self.assertNotIn("Died", text(PU.blok_html(small_base, U.NOW, "en")))
        ok = {"cr": None, "fb": fb(j=2, a=3, b=9, n=30, dead=25, x2=2, base=1234, ed=24, ex=1)}
        self.assertIn("Died in their first week: 25. At least doubled in price during that week: 2. At the rate of all "
                      "tokens we measured in the same period (1,234 of them) it would be about 24 and about 1.",
                      text(PU.blok_html(ok, U.NOW, "en")))
        # 21.12. (review 0-P8): a label form, so the Croatian noun needs no agreement with the number (581, 1.001)
        for base, shown in ((1234, "1.234"), (581, "581"), (1001, "1.001")):
            hr = text(PU.blok_html({"cr": None, "fb": dict(ok["fb"], base_n=base)}, U.NOW, "hr"))
            self.assertIn(f"Po stopi svih tokena izmjerenih u istom razdoblju (njih {shown}) bilo bi oko 24 i oko 1.", hr)
            self.assertNotIn(f"{shown} tokena", hr)
        # the internal minimum itself is never printed as a rule
        src = " ".join(PU.T["en"].values()) + " ".join(PU.T["hr"].values())
        self.assertFalse(re.search(r"\b(%d|%d)\b" % (izracun.MIN_USPOREDBA, izracun.BAZA_MIN), src))

    def test_timing_sentence(self):
        want = {0: ("All bought in the same second as graduation.", "Svi su kupili u istoj sekundi kad je token bondao."),
                59: ("All bought within 59 s of graduation.", "Svi su kupili unutar 59 s od bondanja."),
                60: ("All bought within 1 min of graduation.", "Svi su kupili unutar 1 min od bondanja."),
                61: ("All bought within 2 min of graduation.", "Svi su kupili unutar 2 min od bondanja."),
                3600: ("All bought within 60 min of graduation.", "Svi su kupili unutar 60 min od bondanja.")}
        for s, (en, hr) in want.items():
            self.assertEqual(PU.kupci_recenice(fb(s=s), "en")[0][0], "First buyers we counted: 10. " + en)
            self.assertEqual(PU.kupci_recenice(fb(s=s), "hr")[0][0], "Prvi kupci koje smo brojili: 10. " + hr)
        self.assertEqual(PU.kupci_recenice(fb(s=3601), "en")[0][0], "First buyers we counted: 10.")
        self.assertEqual(PU.kupci_recenice(fb(s=3601), "hr")[0][0], "Prvi kupci koje smo brojili: 10.")
        # 21.12. (review 0-P6): no measured time (our two clocks disagree): the count alone, never "the same second"
        self.assertEqual(PU.kupci_recenice(fb(s=None), "en")[0][0], "First buyers we counted: 10.")
        self.assertEqual(PU.kupci_recenice(fb(s=None), "hr")[0][0], "Prvi kupci koje smo brojili: 10.")
        # 21.12. (review 0-P8): one counted buyer is never "all"
        for s in (0, 5, 90):
            self.assertEqual(PU.kupci_recenice(fb(k=1, s=s), "en")[0][0], "First buyers we counted: 1.")
            self.assertEqual(PU.kupci_recenice(fb(k=1, s=s), "hr")[0][0], "Prvi kupci koje smo brojili: 1.")

    def test_buyer_showing_rules(self):
        self.assertEqual(PU.kupci_recenice(None, "en"), ([], ""))
        self.assertEqual(PU.kupci_recenice(fb(k=0), "en"), ([], ""))
        self.assertEqual(PU.kupci_recenice(fb(j=0), "en")[0][1], PU.T["en"]["fb_none"])
        self.assertEqual(len(PU.kupci_recenice(fb(j=0), "en", nula=False)[0]), 1)
        same = PU.kupci_recenice(fb(j=3, a=4, b=4, n=4), "en")[0][1]
        self.assertEqual(same, "Also among the first buyers of earlier tokens in our data: 3 of 10. Earlier tokens per "
                               "wallet: 4. Different earlier tokens in total: 4.")
        rng = PU.kupci_recenice(fb(j=3, a=1, b=9506, n=9600), "hr")[0][1]
        self.assertEqual(rng, "I ranije među prvim kupcima u našim podacima: 3 od 10. Raniji tokeni po novčaniku: od 1 "
                              "do 9.506. Ukupno različitih ranijih tokena: 9.600.")
        # 21.12. (review 0-P8): the part names its period once, when the row carries the start of it
        self.assertEqual(PU.kupci_recenice(fb(j=3, a=4, b=4, n=4, t0=TS[0]), "en")[0][1],
                         "Also among the first buyers of earlier tokens in our data: 3 of 10. Earlier tokens per "
                         "wallet: 4. Different earlier tokens in total: 4 (period: 31 Oct 2026 to this token's "
                         "graduation).")
        self.assertEqual(PU.kupci_recenice(fb(j=3, a=4, b=4, n=4, t0=TS[0]), "hr")[0][1],
                         "I ranije među prvim kupcima u našim podacima: 3 od 10. Raniji tokeni po novčaniku: 4. "
                         "Ukupno različitih ranijih tokena: 4 (razdoblje: od 31. 10. 2026. do bondanja ovog tokena).")

    def test_tile_rules(self):
        self.assertEqual(PU.plocica_recenice({"cr": cr(0), "fb": fb(j=0)}, "en"), [])          # nothing to say: no tile
        self.assertEqual(PU.plocica_recenice({"cr": None, "fb": None}, "hr"), [])
        self.assertEqual(PU.plocica_recenice({"cr": cr(2), "fb": fb(j=3)}, "en"),
                         ["Creator: earlier graduations in our data: 2", "First buyers seen before among first buyers: 3 of 10"])
        self.assertEqual(PU.plocica_recenice({"cr": cr(8, died=6, exp=5), "fb": None}, "en"),
                         ["Creator, earlier tokens: 6 of 8 died within a day (usual for those months: about 5 of 8)"])
        self.assertEqual(PU.plocica_recenice({"cr": cr(8, died=6, exp=5), "fb": None}, "hr"),
                         ["Kreator, raniji tokeni: umrlo unutar dana 6 od 8 (uobičajeno za te mjesece: oko 5 od 8)"])
        for lang in ("en", "hr"):
            tile = " ".join(PU.plocica_recenice({"cr": cr(0), "fb": fb(j=2, s=4)}, lang))
            self.assertNotIn("within", tile)                 # no timing line and no absence claim on a tile
            self.assertNotIn("unutar", tile)
            self.assertNotIn(PU.T[lang]["cr_0"][:20], tile)

    def test_block_shape(self):
        self.assertEqual(PU.blok_html({"cr": None, "fb": None}, U.NOW, "en"), "")
        self.assertEqual(PU.blok_html({}, U.NOW, "hr"), "")
        html = PU.blok_html({"cr": cr(5, died=4, exp=3), "fb": fb(j=1, a=2, b=2, n=2)}, U.NOW, "en")
        self.assertTrue(html.startswith("<h2 class=s id=pocetak>How this token started</h2>"))
        self.assertIn("Graduation data as of 20 Dec 2026. <a href=/graduation-survival>", html)
        self.assertNotIn("<table", html)
        self.assertNotIn("graduation-survival/check", html)
        self.assertEqual(html.count("<a "), 1)
        hr = PU.blok_html({"cr": cr(5, died=4, exp=3), "fb": None}, U.NOW, "hr")
        self.assertIn("Podaci o bondanju na dan 20. 12. 2026. <a href=/hr/prezivljavanje-nakon-bondanja>", hr)
        self.assertNotIn(PU.T["hr"]["fb_h"], hr)             # a part without data prints nothing
        from ui import longtailpub as LT
        from ui import ltcheck
        self.assertEqual(PU.METHOD, LT.PUB)
        self.assertEqual(PU.CHECK, ltcheck.PATHS)
        self.assertLessEqual(len(PU.T["en"]["note_calls"]), 180)
        # 21.12. (review 0-P5): the snapshot keeps the newest calls only, so not "the first call"; and before cost
        for lang, words in (("en", ("earliest call of each account shown here", "before trading costs")),
                            ("hr", ("najraniji ovdje prikazani poziv", "prije troškova trgovanja"))):
            for w in words:
                self.assertIn(w, PU.T[lang]["note_calls"])
            self.assertNotIn("first measured call", PU.T[lang]["note_calls"])
            self.assertNotIn("prvi izmjereni poziv", PU.T[lang]["note_calls"])
        self.assertEqual(PU.nota_poziva("hr"), PU.T["hr"]["note_calls"])


class IzReda(U.World):
    """The public functions read the row the job stored, and only with the switch on."""

    def setUp(self):
        super().setUp()
        import io
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()):
            RP.prolaz(now=U.NOW, noc=False, rucno=True)
        spremi._C.clear()

    def test_switch_off_is_silent(self):
        for v in (None, "", "0", "true", "on", " 1"):
            with mock.patch.dict(os.environ, {} if v is None else {PU.SWITCH: v}):
                self.assertFalse(PU.javno_on(), v)
                self.assertEqual((PU.javno_html(U.MINT, "en"), PU.plocica(U.MINT, "hr")), ("", ""))
        with mock.patch.dict(os.environ, {PU.SWITCH: "1"}):
            self.assertTrue(PU.javno_on())

    def test_block_and_tile_from_the_stored_row_hold_no_address(self):
        with mock.patch.dict(os.environ, {PU.SWITCH: "1"}):
            for lang in ("en", "hr"):
                blok, tile = PU.javno_html(U.MINT, lang), PU.plocica(U.MINT, lang)
                self.assertIn("id=pocetak>", blok)
                self.assertIn("<a href=#pocetak>", tile)
                for html in (blok, tile):
                    self.assertFalse(B58.search(html), html)
                    for w in U.ALL_WALLETS + [U.POOL, U.MINT]:
                        self.assertNotIn(w[:6], html)
                        self.assertNotIn(w[-6:], html)
                    self.assertNotIn("/check", html)
                    self.assertNotIn("provjera-bondanja", html)
            en = text(PU.javno_html(U.MINT, "en"))
            self.assertIn("Earlier graduations from the creator wallet in our data: 3 (31 Oct 2026 to 20 Nov 2026).", en)
            self.assertIn("First buyers we counted: 10. All bought within 11 s of graduation.", en)
            self.assertIn("Also among the first buyers of earlier tokens in our data: 3 of 10. Earlier tokens per "
                          "wallet: from 1 to 2. Different earlier tokens in total: 2 (period: 30 Nov 2026 to this token's "
                          "graduation).", en)
            self.assertNotIn("Died", en)                      # three earlier tokens: no comparison
            self.assertIn("Graduation data as of 20 Dec 2026.", en)
            # states other than ok and tokens without a row are silent
            for mint in (U.DRUGI, U.NEPOZNAT, U.NIJE, "x"):
                self.assertEqual((PU.javno_html(mint, "en"), PU.plocica(mint, "en")), ("", ""), mint)
            # a creator part with no earlier graduation and no buyers: a block, but no tile
            spremi._C[(spremi.db_path(), "t0")] = (1e18, {"stanje": "ok", "ts": U.NOW, "v": izracun.V,
                                                           "javno": {"cr": cr(0), "fb": None}})
            self.assertIn(PU.T["en"]["cr_0"], PU.javno_html("t0", "en"))
            self.assertEqual(PU.plocica("t0", "en"), "")

    def test_row_of_another_version_is_not_shown(self):
        with mock.patch.dict(os.environ, {PU.SWITCH: "1"}), mock.patch.object(izracun, "V", izracun.V + 1):
            self.assertEqual(PU.javno_html(U.MINT, "en"), "")

    def test_unreadable_store_is_silent(self):
        with mock.patch.dict(os.environ, {PU.SWITCH: "1", "PRIJEKUPNJE_DB": os.path.join(self.tmp.name, "nema.db")}):
            self.assertEqual((PU.javno_html(U.MINT, "en"), PU.plocica(U.MINT, "en")), ("", ""))
        with mock.patch.dict(os.environ, {PU.SWITCH: "1"}), mock.patch.object(spremi, "citaj", side_effect=OSError("x")):
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                self.assertEqual((PU.javno_html(U.MINT, "en"), PU.plocica(U.MINT, "en")), ("", ""))


if __name__ == "__main__":
    unittest.main()
