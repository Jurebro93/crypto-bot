"""Post drafts for the owner (25.12.2026., vlasnik: "Može li alat na temelju podataka koje imamo napraviti nekakve zanimljive
postove? Data driven").

  cinjenice.py  the facts: one read-only function per kind over databases the bot already fills
  tekst.py      the sentences (Croatian, English) and cist(), the last check a text must pass
  store.py      objave.db: the drafts and what the owner did with them
  posao.py      the daily job: at most MAX_DAN new drafts, no repeats

Proposals only. Nothing here posts, sends or schedules: no Buffer, no X, no Substack, no network, no AI model. The owner reads
them on /objave (ui/objavestr.py), copies or dismisses. Nothing that trades reads this package or its database.
"""
