"""25.12. (design check, item 2): on the app's token page the section with our entry zone and trades reached every
reader, the market line gave trading advice, and the feedback buttons were white on white. No network."""
import json
import os
import re
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

import run_ui  # noqa: E402
import test_raspon_stranice_offline as RB  # noqa: E402
from topcheck import state, store  # noqa: E402
from ui import tokenstranica as T  # noqa: E402

OURS = {"ours": {"zone": {"ok": True, "lo": 1.0, "hi": 1.2, "s_hi": 1.05, "width": 0.2},
                 "trades": [{"ts": 1, "what": "midcap intra", "status": "closed", "ret": 0.1, "why": "dno_se_potvrduje"}]}}
SAVJET = re.compile(r"kupuj|uđi|ulog|ulaz|stop loss|pričekaj|prilika|provjeri", re.I)


class NasiTradeovi(RB.Base):
    def test_only_an_admins_copy_holds_the_section(self):
        html = f"<p>prije</p>{T._ours_html(OURS)}<p>poslije</p>"
        for s in ("Naša zona ulaza", "midcap intra", "dno_se_potvrduje", "closed"):
            self.assertIn(s, html)
        for h in (html, f"<p>prije</p>{T._ours_html({})}<p>poslije</p>"):
            _c, raw = run_ui._no_admin(200, h.encode("utf-8"), None)[:2]
            self.assertEqual(raw.decode("utf-8"), "<p>prije</p><p>poslije</p>")

    def test_whole_page_without_it_for_everybody_else(self):
        self.refresh()
        html = self.app(RB.A)
        self.assertIn("Naša zona ulaza", html)
        raw = run_ui._no_admin(200, html.encode("utf-8"), None)[1].decode("utf-8")
        for s in ("Naša zona ulaza", "Dnevno pravilo", "midcap intra"):
            self.assertNotIn(s, raw)
        self.assertIn("Povratne informacije", raw)   # what follows the section stays


class Recenica(unittest.TestCase):
    def test_facts_only(self):
        self.assertEqual({k: v[2] for k, v in state.STATES.items()}, {
            "pumpa": "Cijena je naglo skočila.", "oporavak": "Pao je pa zadnji sat raste.", "pada": "Još pada.",
            "stabilno": "Bez naglih pomaka."})
        for v in state.STATES.values():
            self.assertIsNone(SAVJET.search(v[2]))

    def test_a_row_stored_before_the_change_is_read_with_the_new_sentence(self):
        path = os.path.join(tempfile.mkdtemp(), "top.db")
        con = store.connect(path)
        old = {"state": "stabilno", "label": "Stabilno", "advice": "Bez naglih pomaka. Ulaz po planu, uz postavljen stop loss."}
        store.put(con, {"token": "A", "ts": int(time.time()), "state": "stabilno", "state_json": json.dumps(old)})
        store.put(con, {"token": "B", "ts": int(time.time())})
        con.commit()
        con.close()
        rows = store.read_all(path)
        self.assertEqual(rows["A"]["state"]["advice"], "Bez naglih pomaka.")
        self.assertIsNone(rows["B"]["state"])

    def test_english(self):
        missing, out = RB.walk_en("".join(f'<p class="ms-hint">{v[0].split(" ", 1)[-1]}: {v[2]}</p>'
                                          for v in state.STATES.values()))
        self.assertEqual(missing, [])
        self.assertIn("Still falling.", out)


class Gumbi(unittest.TestCase):
    def test_feedback_buttons_have_a_text_colour(self):
        rule = re.search(r"\.tpfbx button\{([^}]*)\}", T.PRIV_CSS.replace("\n", "")).group(1)
        self.assertIn("color:var(--fg)", rule.split(";"))


if __name__ == "__main__":
    unittest.main()
