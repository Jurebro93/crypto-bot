"""Pages of the 30 serious projects (27.12.2026., vlasnik: "da, kreni sa stranicama za prvih 20 projekata"; 28.12.: ten more).

  kartoni/<id>.json  the hand-checked facts of one project, in both languages, each text with its last day (`do`), and the dates ahead
  fondovi.json       which products on a stock exchange follow the price of a coin, by hand; a person goes through it every month
  posao.py           the daily jobs (run_sched.py), the only writer of projekti.db, the only place with network
  serija.py          the daily prices of the projects and Bitcoin (a table in projekti.db): niz(), svjez(); no network
  podaci.py          what the pages read: kartoni(), karton(), dogadaji(), kalendar(), fondovi(), trziste(), tvrtke(), kitovi(), vrijedi(); no network
  zakljucak.py       the two sentences on top of a page: a rule, no AI, no network
  dan.py             one finished day of a coin beside Bitcoin and the other coins: numbers and the kind of the day, pure (its page part: ui/danstr.py)
                     (the pages themselves: ui/projektistr.py)

Nothing here comes from the source of prihodi/ (its terms are an open question), and the pages read well without it.
ANALYSIS ONLY: nothing that decides about a trade, a follow list or a switch may read this package
(tests/test_projekti_offline.py scans the repository for it).
"""
