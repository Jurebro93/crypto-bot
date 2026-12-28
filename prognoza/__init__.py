"""How far a price may go (28.12.2026., vlasnik: "Što se tiče analiza i predikcije gdje će ići"): a range for 7 and 30 days for every project and
Bitcoin, measured by the app itself on the closing prices it stores (projekti/serija.py), shown only while it holds often enough.

  raspon.py   the recipe: pure functions
  mjera.py    how often it held, walking backwards, and whether any known sign told up from down
  posao.py    the job (run_sched.py), the only writer of prognoza.db
  podaci.py   what the pages read; no network
              (the pages themselves: ui/prognozastr.py)

ANALYSIS ONLY: nothing that trades, scores or notifies may read this package (tests/test_prognoza_raspon_offline.py scans the repository for it).
"""
