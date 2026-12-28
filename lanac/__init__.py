"""Projects followed on the blockchain (27.12., vlasnik: "da, dodaj praćenje Heliusom, prvo PUMP kao probu"). Four questions:
does the project buy its own token, do the team and investors send tokens to exchanges, what do the largest holders do, and do
wallets we already follow hold it.

    projekti.json   one element per project: the token, the accounts that were published, the words and the evidence of each role, the limits.
                    The repository is public: no list of recipients or large holders is written here, the job finds them on the chain
    citac.py        the Helius reads: the app's own client and usage counter, a ledger that books before it spends
    posao.py        the daily pass (run_sched.py), the only writer of lanac.db; the first passes also read the last 30 days
    podaci.py       what the pages read: plain dictionaries, unknown is None

Only facts for the app's token page (ui/lanacstr.py). NOTHING that decides a trade (demo or real), a follow list or a switch may
read this package or its database: tests/test_lanac_offline.py scans the repository."""
