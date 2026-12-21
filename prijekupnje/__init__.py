"""prijekupnje: "How this token started" (feature key `provjera`, 21.12.2026).

What we measured about the start of a graduated token, from data the Graduation Survival Tracker already holds:
the creator wallet's earlier graduations and the earlier record of the first buyers after graduation. Counts and
dates only: this package never stores or returns a wallet address.

    izracun.py   the numbers of one token (read-only on survival.db and hkfirstbuyers.db)
    spremi.py    prijekupnje.db: `kartica` (one row per token page) and `baza` (the time-matched base), the config
    config.json  "ukljuceno" (the job), "app" (the tile in the app), "plocica_prva" (the tile first)

The package imports nothing from ui.*; the pages read it through ui/provjeraui.py.
"""
