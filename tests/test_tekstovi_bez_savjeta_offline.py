"""25.12. (vlasnik: "Napravi"): facts instead of advice in a token's title, and the two data-backed sentences of the
public macro page. No network."""
import re
import unittest

from ui import makro_top30 as T, makrosit as M, narrative

ADVICE = re.compile(r"ulazi|pričekaj|juri|kupuj|prodaj|zoni ulaza", re.I)
COINS = {"coins": [{"s": "BTC", "name": "Bitcoin"}, {"s": "ETH", "name": "Ethereum"}]}
PASS = {"n": 106, "up": .585, "upu": .476, "up_old": [.04, -.11, .20], "up_new": [.21, .08, .32]}
FLAT = {"n": 96, "up": .49, "upu": .476, "up_old": [.02, -.11, .20], "up_new": [.01, -.08, .10]}


class Words(unittest.TestCase):
    def test_a_title_never_says_what_to_do(self):
        cases = [dict(locked="token je rugan"), dict(locked="pao"), dict(rug_verdict="ODBAČEN"), dict(top_verdict="pao"),
                 dict(rug_verdict="VISOK RIZIK"), dict(h1=-60), dict(mcap=20_000), dict(zone_x=1.4), dict(zone_x=.7), dict(zone_x=1.0)]
        for kw in cases:
            self.assertNotRegex(narrative.token_verdict(90, kw.pop("mcap", 400_000), **kw)[0], ADVICE)


class Hint(unittest.TestCase):
    def test_a_hint_carries_its_counts_and_is_called_a_hint(self):
        cells = {"ETH|down": PASS, "BTC|down": FLAT, "SOL|down": PASS}   # a lone hint in a small block reads as chance
        hr, en = (T.hint(x, COINS, {"cells": cells, "chance": .02}) for x in ("hr", "en"))
        self.assertTrue(hr.startswith("Naznaka") and en.startswith("Hint"))
        for s in (hr, en):
            for part in ("Ethereum", "62", "106", "50", "3 "):
                self.assertIn(part, s)
            self.assertNotIn("Binance", s)
        for c in ({}, {"chance": None}, {"chance": .069}, {"chance": 1}):          # 28.12.: chance alone gives as many too often
            self.assertEqual(T.hint("hr", COINS, {"cells": cells, **c}), "")

    def test_no_hint_without_a_passing_case_or_from_chance_alone(self):
        self.assertEqual(T.hint("hr", COINS, {"chance": .02, "cells": {"BTC|down": FLAT}}), "")
        self.assertEqual(T.hint("hr", COINS, {"chance": .02, "cells": {"BTC|down": FLAT, "ETH|down": PASS}}), "")
        many = {f"X{i}|up": FLAT for i in range(40)}
        self.assertEqual(T.hint("hr", COINS, {"chance": .02, "cells": {**many, "ETH|down": PASS}}), "")
        self.assertEqual(T.hint("hr", COINS, {}), "")


class First(unittest.TestCase):
    def view(self, f=None, **p):
        return {"korel": {"inf_last": 1_765_411_200, "pairs": {"inf|btc_p3": {"rho": .5, "n": 173, "robust": True, "strong": True, **p},
                                                               "inf|btc_f3": f or {"rho": .1, "robust": False}}}}

    def test_said_only_when_it_holds(self):
        self.assertIn("173", M.korel_prvo("hr", self.view()))
        self.assertIn("three days", M.korel_prvo("en", self.view()))
        for p in (dict(robust=False), dict(strong=False), dict(rho=-.5)):
            self.assertEqual(M.korel_prvo("hr", self.view(**p)), "")
        self.assertEqual(M.korel_prvo("hr", {}), "")

    def test_nothing_about_the_next_days_when_not_measured_or_when_they_do_show(self):
        for f in ({"rho": None}, {"rho": .4, "robust": True}):
            self.assertNotIn("tri dana", M.korel_prvo("hr", self.view(f)))


if __name__ == "__main__":
    unittest.main()
