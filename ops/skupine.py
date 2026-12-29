"""Who uses the server's resources: big coins and macro, memecoins, both, or the plant itself (28.12., vlasnik: "Meme coinovi bih htio
da se troši 20% resursa i da to bude korisno i ne treba biti u real time-u"). One table for the four things a job can use:
  calls      the CoinGecko key's budget        counted by event_calendar/http (the day file)
  X          the day's money for reading X     counted by usage/xbudzet
  night      time under the heavy lock         counted here, from ops/heavy.slot
  processor  seconds of processor time         counted here, from ops/cpuguard

    ime(words)      the one name of a command line, of a lock's label or of a budget's job
    grupa(name)     "makro" | "meme" | "oboje" | "pogon"; a name nobody put into the table counts as a memecoin job
    upisi(rows)     adds seconds to usage.db udio_h (hour, "procesor" | "brava", name); never raises, never waits long
    brava(...)      one stretch under the lock, cut at the full hours

The day's shares: usage/daily.udjeli, in the cost line of the log. Nothing here decides anything, and no page reads it.
A new job goes into GRUPE; tests/test_petina_offline.py fails for one that is in start.sh, run_sched.py or cpuguard.PROCESSES and not here.
"""
import sqlite3
import time

GRUPE = {
    # big coins and the macro picture; those that ask CoinGecko are event_calendar/http.MAKRO_POSLOVI
    "makro": """makro makroinf projekti prihodi likvidacije cijene prognoza lanac zapisnik ucenje silom citaj x_makro""",
    # memecoins: collecting, measuring, wallets, influencers, the demo and its learning, what their pages are made of
    "meme": """veliki velikipovijest midcap bnb kol minute dugo holderi hype learn masovno range momentum scan skener top topcheck top20 graf
        bondanja valovi provjera svjedodzba tjedan longtail hkanaliza paket backfill_calls kolfill tokenstatus tg wallets solfill groupdisc precall
        preshill zadnjih5 insajderi osobe rotacija_kitova bubblemaps nalazi hope hope_report raspon ocjena tkotrguje dubina prijekupnje tokenstranice
        pisi tocnost exits corr simianx watch dex events topics proposals konsenzus izlazi oscilator fast zonewatch critic vijece bondmodel
        pumptokeni pumpmjerenje archive arhiva paper trade live moc trending discover obrisane ekipa novcanici kol_monitor kol_backfill kol_search
        kol_timeline kol_stars x_buzz x_trends x_influenceri x_otkrivanje x_pozivi x_proba""",
    # the pages, the state of the market, the owner's texts: for both
    "oboje": """ui gradnja web market objave pregled report calendar""",
    # what keeps the server running
    "pogon": """sched heavy health cpuguard uptime deploy_wait diskreport retencija apify fokus drustveni anthropic_api xbudzet usage racun python""",
}
GRUPA = {n: g for g, popis in GRUPE.items() for n in popis.split()}
# a script whose one command is a job of its own
POSEBNO = {("kol", "minute-loop"): "minute", ("kol", "minute"): "minute", ("veliki", "midcap"): "midcap", ("veliki", "moc"): "moc", ("learn", "masovno"): "masovno"}
CEKAJ_S = 2      # the longest wait for a busy database
SCHEMA = """CREATE TABLE IF NOT EXISTS udio_h (sat INTEGER, resurs TEXT, posao TEXT, kolicina REAL, PRIMARY KEY (sat, resurs, posao)) WITHOUT ROWID"""


def ime(rijeci):
    """run_kol.py minute-loop -> minute; raspon/posao.py prolaz -> raspon; -m bondmodel.posao -> bondmodel; python3 -m ops.heavy --night
    run_dugo.py once -> dugo; "gradnja stranice" -> gradnja; apify_x_makro -> x_makro."""
    r = [str(x) for x in rijeci if x]
    for i, w in enumerate(r):
        if w == "-c":
            return "python"
        modul = w == "-m" and r[i + 1:i + 2] not in ([], ["ops.heavy"])
        if modul or w.endswith(".py"):
            put, dalje = (r[i + 1].split("."), r[i + 2:]) if modul else (w[:-3].split("/"), r[i + 1:])
            n = put[-2] if put[-1] == "posao" and len(put) > 1 else put[-1].removeprefix("run_")
            return POSEBNO.get((n, dalje[0] if dalje else ""), n)
    if "ops.heavy" in r:
        return "heavy"
    return next((w for w in r if w[0] != "-" and not w.split("/")[-1].startswith("python")), "python").removeprefix("apify_")


def grupa(n):
    return GRUPA.get(n, "meme")


def upisi(redovi):
    """Add [(hour's start, resource, name, seconds)]. False when nothing was stored: no persistent disk, or the database stayed busy."""
    try:
        from usage import xbudzet
        baza = xbudzet.path()
        if not baza or not redovi:
            return False
        con = sqlite3.connect(baza, timeout=CEKAJ_S)
        try:
            con.execute(SCHEMA)
            con.executemany("INSERT INTO udio_h VALUES (?,?,?,?) ON CONFLICT (sat, resurs, posao) DO UPDATE SET kolicina = kolicina + excluded.kolicina", redovi)
            con.commit()
            return True
        finally:
            con.close()
    except Exception:  # noqa: BLE001 - an account of seconds never stops a job
        return False


def brava(oznaka, od, do=None):
    """The seconds a job held the heavy lock, written when it lets go."""
    do, n, redovi = time.time() if do is None else do, ime(str(oznaka or "").split()), []
    while od < do:
        sat = int(od // 3600 * 3600)
        redovi.append((sat, "brava", n, min(do, sat + 3600) - od))
        od = sat + 3600
    return upisi(redovi)
