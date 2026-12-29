"""The ledger (28.12.2026., vlasnik: "da pokušamo predvidjeti smjer, a da alat konstantno uči iz povijesnih podataka"): every claim about the market goes into
one table with the moment it was said and the moment it came in, nobody can change it afterwards, and when its day has come it is judged. Of the pages only
"Naučeno" of the new look (ui/nauceno.py) shows how far its counts have come, as ucenje/podaci.py hands them over.

  podaci.py   the table and its rules, upisi() for a claim of another package, sazetak() for a page; no network
  posao.py    the job (run_sched.py), the only writer of zapisnik.db: copies the claims, judges them, seals every week

ANALYSIS ONLY: nothing that trades, scores or notifies may read this package (tests/test_zapisnik_offline.py scans the repository for it).
"""
