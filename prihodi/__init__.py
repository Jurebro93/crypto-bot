"""Tokens of projects that earn money: what they earn, what their token is worth against it, how much of it reaches the
holders (27.12.2026., vlasnik: "napravi rang na karticama i tablicu po prihodu").

  projekti.json  the hand-checked list: which project, which token, which parts of its income belong to it
  posao.py       the daily job (run_sched.py), the only writer of prihodi.db, the only place with network
  podaci.py      what the pages read: citaj(), jedan(), povijest(), poredaj(), sazetak(); no network

  config.json    THE SWITCH, off as shipped (28.12.2026.: the terms of the source of income allow only personal, non-commercial use
                 and the owner has not decided yet). Off = no job, no request to that source, and nothing of it in the app:
                 no view, menu entry, search card, token block or fact in the top 30; what is stored stays stored and is not
                 read. On = {"ukljuceno": true} and a deploy; then also give CLAUDE.md and share/novosti.json their lines

ANALYSIS ONLY: nothing that decides about a trade, a follow list or a switch may read this package
(tests/test_prihodi_offline.py scans the repository for it).
"""
import json
import os


def ukljuceno():
    """The switch: True only for a real JSON true; a missing or broken file is off. PRIHODI_CONFIG: another file (tests)."""
    try:
        with open(os.environ.get("PRIHODI_CONFIG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"), encoding="utf-8") as f:
            return json.load(f).get("ukljuceno") is True
    except (OSError, ValueError, AttributeError):
        return False
