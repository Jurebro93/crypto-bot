"""The tool learns what moves the market (28.12.2026., vlasnik: "da alat konstantno uči iz povijesnih podataka što je utjecalo na promjenu smjera i na kretanje. Jesu li to makroekonomske vijesti,
jesu li to leveraged shorts i longs, jesu li to što god"). Built from the pilot of the same day; no notification and no post reads it, and of the pages only "Naučeno" of the new look
(ui/nauceno.py, 29.12.), which shows what is here and decides nothing. From the first night on every claim is written down before its outcome, so that later the app can say honestly what moved
Bitcoin, and what it had to unlearn. One thing in it is no claim of ours, the market's odds of the next decision on the rate: those stand on the first screen of the new look too (ui/danas.py,
through sljedeca_odluka() alone).

  burza.py     what the exchange's open interface says, as plain rows; the only place with network
  uzrok.py     why did it move: a day shared out hour by hour, with controls, and a rest that stays "our measures do not explain it"
  pitanja.py   the register of signs: written first, judged later, each beside a made-up twin
  smjer.py     up or down, written into the ledger (zapisnik/) every morning, for its one trial
  smjer1.json  the frozen numbers of its first version
  objave.json  the days of the big US releases, by hand once a year
  dnevnik.py   five plain sentences every Monday
  posao.py     the job (run_sched.py), the only writer of ucenje.db
  podaci.py    the tables, and what a page may read: dan(), mjeseci(), veze(), dnevnici(), sljedeca_odluka(), sazetak()

Source: the open interface of one exchange (Hyperliquid) and the Federal Reserve's dollar index. In the app that exchange has no name ("na jednoj velikoj burzi"), an index is "američke dionice",
"tehnološke dionice", and there is never a link to a place to bet. No AI, no key, nothing paid.

What it may never say: a cause ("zbog"), where a price goes, "so much of the fall was leverage", or a part that does not beat its control.
ANALYSIS ONLY: nothing that trades, scores or notifies may read this package (tests/test_ucenje_offline.py scans the repository for it and says who may read what).
"""
