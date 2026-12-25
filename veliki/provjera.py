"""The health pass of the midcap collector (23.12.): fills the facts of kvaliteta/zdravlje.py from two free sources and
stores the verdict. Called by veliki/midcap.run_pass() after the snapshot, so midcap.db keeps its single writer.

  Jupiter     one request carries up to 100 tokens (tokens/v2/search?query=<mints>). A round every KRUG_S, or at once
              when a new young token joined: the young members, the tokens the user pages name now although we do not follow
              them (fresh calls, buys of watched wallets, the wallet alerts: popisi()), the shadow record's due readings
              (kvaliteta/dokaz.py), and in the room left the tokens of older influencer calls that are still worth
              showing (pozivi(); an old coin once a month, a young one once a day): only so do we know that TRUMP is an old coin and not "unchecked". At most MAX_ZAHTJEVA requests a round, no retry: after a refusal the next
              round asks again and the stored verdicts stay.
  RugCheck    no request of its own: midcap.safety() reads the full report of every member once a day anyway, zapisi_rc()
              takes the holders' balances from it. rc_red() only moves the young unchecked tokens to the front of that
              queue and asks again sooner while they are young (a staged supply is handed out hours after launch).

A member whose first pool is old is asked about once too: only Jupiter's answer says when it left the bonding curve
(created long ago, bonded last week = young; zdravlje.rodjenje()), then every STARI_S, and each round while a reading
speaks against it (three in a row hide it).

Requests a day: 144 rounds, normally 1 Jupiter request each (2 above 100 tokens; the first rounds more, at most one extra
a round while old calls wait for their one question); RugCheck: one more reading a day per
young member and one a day per listed young token.
"""
import json
import os
import re
import sqlite3
import time

from kvaliteta import dokaz, tkotrguje, vrata, zdravlje

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://lite-api.jup.ag/tokens/v2/search?query="
KRUG_S = 600
SKUP = 100
MAX_ZAHTJEVA = 4
POPIS_N = 150            # tokens we do not follow, a round
STARI_S = 3 * 3600       # an older member is read again after this
POZIV_S = 86400          # a young token of an older call too
ADRESA = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}$")
RC_MLADI_S = 12 * 3600   # a young member's holders are read again after this
RC_POPIS_S = 24 * 3600
RC_ODMOR_S = 900         # a report that did not arrive is not asked for again sooner
POPIS_MC = 2e6           # the list "Najveći" starts here (ui/midcaplist.TIER_LO)
DRZI_S = 30 * 86400      # a row nobody asked about for this long is cleared (the shadow record stays)


def _jupiter(mints):
    import urllib.request
    req = urllib.request.Request(URL + ",".join(mints), headers={"User-Agent": "MemeSonar/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read())


def _ro_q(path, sql, args=()):
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return []
    con = None
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
        return [r[0] for r in con.execute(sql, args) if r[0]]
    except sqlite3.Error:
        return []
    finally:
        if con is not None:
            con.close()


def popisi(now):
    """The tokens named by the fresh lists a user sees beside our own: the wallet alerts, the calls of the last day and
    the tokens most watched wallets bought in the last hours (the same reads as ui/pregledsvjeze). Never raises."""
    out = []
    try:
        from upozorenja import novcanici
        out += [t["token"] for t in novcanici.nedavne(now)["tokeni"]]
    except Exception:  # noqa: BLE001 - one list missing: the others
        pass
    try:
        from ui import pregledsvjeze as ps
        p = ps.paths()
        out += _ro_q(p.get("kol"), "SELECT token FROM calls WHERE ts >= ? AND kind='call' AND handle NOT LIKE 'tg:%' "
                                   "GROUP BY token ORDER BY MAX(ts) DESC LIMIT 100", (int(now - ps.WINDOW_CALLS_S),))
        out += _ro_q(p.get("hype"), "SELECT mint FROM chain_trades WHERE ts >= ? AND side='buy' GROUP BY mint "
                                    "ORDER BY COUNT(DISTINCT wallet) DESC, MAX(ts) DESC LIMIT 100",
                     (int(now - ps.WINDOW_BUYS_S),))
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(out))[:POPIS_N]


def pozivi(now):
    """The tokens of ALL influencer calls the /kol pages can show (posts and bots, of any age) that are worth enough to
    be shown now, the newest calls first. Never raises."""
    try:
        from ui import midcaplist, pregledsvjeze as ps
        p = ps.paths()
        ms = _ro_q(p.get("kol"), "SELECT token FROM calls WHERE kind IN ('call', 'bot') GROUP BY token ORDER BY MAX(ts) DESC")
        mc = midcaplist.mcap_now(ms, now, p)
        return [m for m in ms if m in mc and mc[m][0] >= midcaplist.RULE_MCAP and ADRESA.match(m)]
    except Exception:  # noqa: BLE001
        return []


def _jednom(red, clanovi, trazi, now):
    """The called tokens nobody asked Jupiter about lately (an old coin whose last reading was clean: DRZI_S, any other,
    also one the quality gate stopped or with a reading against it: a day), as many as
    fit beside trazi: what is left of the last request, and one request more."""
    def ceka(z):
        dugo = (z.get("ishod") == zdravlje.ZDRAV and not zdravlje.mlad(z.get("rodjen"), now)
                and not z.get("vrata_kod") and not z.get("lose_n"))
        return now - max(z.get("jup_ts") or 0, z.get("pitan") or 0) > (DRZI_S if dugo else POZIV_S)
    mjesta = min(MAX_ZAHTJEVA, len(trazi) // SKUP + 2) * SKUP - len(trazi)
    if mjesta <= 0:
        return []
    return [m for m in pozivi(now) if m not in clanovi and m not in trazi and ceka(red.get(m) or {})][:mjesta]


def _kv(con, k, v=None):
    if v is not None:
        con.execute("INSERT OR REPLACE INTO zdravlje_kv VALUES (?,?)", (k, int(v)))
        return v
    r = con.execute("SELECT v FROM zdravlje_kv WHERE k=?", (k,)).fetchone()
    return r[0] if r else 0


CINJ = ("ocjena", "udio", "vol24", "trg24", "trg1", "tx1", "vlasnici", "vrh", "mcap", "liq", "cijena", "jednaki",
        "drzi_n", "korelacija", "potvrden", "grad", "bazen", "pitan")   # pitan: when its question was last answered


def _spremi(con, mint, c, st, clan, vk, simbol):
    con.execute(
        "INSERT INTO zdravlje (mint, ishod, kod, znakovi, od, lose_n, dobro_od, rodjen, jup_ts, rc_ts, rc_pokusaj, cinj, "
        "clan, vrata_kod, simbol) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(mint) DO UPDATE SET ishod=excluded.ishod, "
        "kod=excluded.kod, znakovi=excluded.znakovi, od=excluded.od, lose_n=excluded.lose_n, dobro_od=excluded.dobro_od, "
        "rodjen=excluded.rodjen, jup_ts=excluded.jup_ts, rc_ts=excluded.rc_ts, rc_pokusaj=excluded.rc_pokusaj, "
        "cinj=excluded.cinj, clan=excluded.clan, vrata_kod=excluded.vrata_kod, simbol=excluded.simbol",
        (mint, st["ishod"], st["kod"], json.dumps(st["znakovi"]), st["od"], st["lose_n"], st["dobro_od"], c.get("rodjen"),
         c.get("jup_ts"), c.get("rc_ts"), c.get("rc_pokusaj"), json.dumps({k: c.get(k) for k in CINJ}), int(bool(clan)),
         vk, simbol))


def _treba(z, rodjen, now):
    """Is this member asked about in this round: young, once found unhealthy, with a reading against it, or an older one
    whose turn it is."""
    z = z or {}
    return (zdravlje.mlad(_rod(z, rodjen), now) or z.get("ishod") == zdravlje.NEZDRAV or bool(z.get("lose_n"))
            or now - (z.get("pitan") or 0) >= STARI_S)


def _rod(z, kolektor):
    """The age's start from our row and the collector's own date (which never overrides Jupiter's bonding or first
    pool date)."""
    z = z or {}
    return zdravlje.rodjenje(z.get("grad"), z.get("bazen"), z.get("rodjen"), kolektor)


def prolaz(con, now, log=print, dohvat=None, popis=None):
    """One pass: {"jup": requests made, "zdravlje": tokens judged}. dohvat(mints) -> Jupiter's list; popis: the listed
    tokens (test seams)."""
    con.executescript(zdravlje.SCHEMA + dokaz.SCHEMA)
    clanovi = {m: (rod, kod, sim) for m, rod, kod, sim in con.execute(
        "SELECT t.mint, t.created_ts, v.kod, t.symbol FROM tokens t LEFT JOIN vrata v ON v.mint=t.mint WHERE t.member=1")}
    red = zdravlje.redovi(con)
    novi = [m for m, x in clanovi.items() if m not in red and zdravlje.mlad(x[0], now)]
    krug = now - _kv(con, "krug") >= KRUG_S - 30
    if not krug and not (novi and now - _kv(con, "krug_novi") >= 80):
        return {"jup": 0, "zdravlje": 0}
    _kv(con, "krug_novi", now)
    lista = set()
    if krug:
        _kv(con, "krug", now)
        lista = {m for m in (popisi(now) if popis is None else popis) if m not in clanovi}
    # the order when there is no room for all: the young ones, among them never read first, then the longest unread;
    # the old coins last, and in the room left the tokens of older calls
    trazi = {m for m, x in clanovi.items() if _treba(red.get(m), x[0], now)} | lista
    if krug:
        trazi |= set(dokaz.dospjeli(con, now))
    else:
        trazi = set(novi)

    def star(m):
        return m in clanovi and not zdravlje.mlad(_rod(red.get(m), clanovi[m][0]), now)
    trazi = sorted(trazi, key=lambda m: (star(m), (red.get(m) or {}).get("jup_ts") or 0, m not in clanovi, m))
    jednom = _jednom(red, clanovi, set(trazi), now) if krug else []
    trazi += jednom
    con.commit()   # no write lock while we wait for an answer
    fetch, procitano, odgovoreno, zahtjeva, simboli, vk_popis = dohvat or _jupiter, {}, set(), 0, {}, {}
    ljudi = {}   # 25.12.: both sides of the same answer for the page's "who trades" (kvaliteta/tkotrguje.py); no verdict reads it
    for i in range(0, min(len(trazi), MAX_ZAHTJEVA * SKUP), SKUP):
        dio = trazi[i:i + SKUP]
        if i and dohvat is None:
            time.sleep(1.1)
        zahtjeva += 1
        try:
            odg = [t for t in fetch(dio) or [] if isinstance(t, dict) and t.get("id")]
        except Exception as e:  # noqa: BLE001 - refused or down: what we knew stays, the next round asks again
            log(f"midcap: zdravlje: Jupiter nije odgovorio ({type(e).__name__})")
            break
        polja = zdravlje.polja_ima(odg)
        if not polja:
            log("midcap: zdravlje: Jupiter više ne šalje podatke o običnim kupcima, novi tokeni ostaju neprovjereni")
        elif odg:       # an answer without those fields says nothing about anyone in it
            odgovoreno.update(dio)
        for t in odg:
            if polja and t["id"] in clanovi:
                ljudi[t["id"]] = (tkotrguje.iz_jupitera(t), zdravlje._f(t.get("mcap")) or zdravlje._f(t.get("fdv")) or 0)
            c = zdravlje.iz_jupitera(t, polja)
            if c and t["id"] in dio:
                procitano[t["id"]] = c
                simboli[t["id"]] = (t.get("symbol") or "").strip() or None
                if t["id"] not in clanovi:   # the quality gate's own question, for a token no collector asks it for
                    bio = (red.get(t["id"]) or {}).get("jup_ts") and not (red.get(t["id"]) or {}).get("vrata_kod")
                    p = vrata.ocijeni(vrata.iz_jupitera(t), u_pracenju=bool(bio), strogo=False, now=now)
                    vk_popis[t["id"]] = p.kod
    n, na_popisu = 0, set()
    for m in set(trazi) | (set(red) & (set(clanovi) | lista)):
        z, cl = red.get(m) or {}, clanovi.get(m)
        nov = procitano.get(m)
        if not z and not nov and not cl and not (m in jednom and m in odgovoreno):   # Jupiter does not know it: kept, so
            continue                                                                 # that it is not asked about again
        c = {k: z.get(k) for k in CINJ + ("rodjen", "jup_ts", "rc_ts", "rc_pokusaj")}
        if nov:
            grad, bazen = nov["grad"] or c["grad"], nov["bazen"] or c["bazen"]
            c.update(nov, jup_ts=int(now), grad=grad, bazen=bazen, rodjen=zdravlje.rodjenje(None, None, c["rodjen"], nov["rodjen"]))
        if m in odgovoreno:
            c["pitan"] = int(now)
        c["rodjen"] = _rod(c, cl[0] if cl else None)
        st = zdravlje.korak(z, c, now, novo=bool(nov))
        vk = cl[1] if cl else vk_popis.get(m) if nov else z.get("vrata_kod")
        sim = (cl[2] if cl else None) or simboli.get(m) or z.get("simbol")
        _spremi(con, m, c, st, cl, vk, sim)
        if m in ljudi and st["ishod"] == zdravlje.ZDRAV and not vk and ljudi[m][1] >= POPIS_MC:
            na_popisu.add(m)
        if nov:
            dokaz.upisi(con, m, st, c, vk is None, sim, cl, now)
        n += 1
    if krug:
        dokaz.ishodi(con, procitano, odgovoreno, now)
        # that a coin is old stays true: its row is kept, or its old calls would be "unchecked" again after a month
        # 25.12.: nor the row of an unhealthy one, or its old demo trades would count in the learning again
        con.execute("DELETE FROM zdravlje WHERE COALESCE(ishod, '') <> 'nezdrav' AND "
                    "COALESCE(jup_ts, od, 0) < ? AND COALESCE(rodjen, ?) > ? AND mint NOT IN "
                    "(SELECT mint FROM tokens WHERE member=1)", (int(now - DRZI_S), int(now), int(now - zdravlje.PRAG["mlad_d"] * 86400)))
        if odgovoreno or not trazi:   # one round has really been answered (or there was nobody to ask about)
            _kv(con, "jupiter", now)
        zdravlje.oznaci_prvi(con, now)
    con.commit()
    tkotrguje.upisi_jupiter([(m, r, m in na_popisu) for m, (r, _mc) in ljudi.items()], now, log=log)
    return {"jup": zahtjeva, "zdravlje": n}


def rc_red(con, now, n):
    """[(mint, pool, member)] whose holders the rule waits for, at most n: never read first."""
    try:
        rows = con.execute(
            "SELECT z.mint, t.pool, z.clan, z.rodjen, z.rc_ts, z.rc_pokusaj, z.ishod, z.jup_ts, z.vrata_kod FROM zdravlje z "
            "LEFT JOIN tokens t ON t.mint=z.mint ORDER BY COALESCE(z.rc_ts, 0), z.clan DESC, z.mint").fetchall()
    except sqlite3.Error:
        return []
    out = []
    for m, pool, clan, rod, rc, pok, ishod, jup, vk in rows:
        if not zdravlje.mlad(rod, now) and ishod != zdravlje.NEZDRAV:
            continue
        if not clan and (vk or now - (jup or 0) > POZIV_S):
            continue                       # off the lists already, or not asked about for a day (its turn is kept until then)
        if now - (rc or 0) >= (RC_MLADI_S if clan else RC_POPIS_S) and now - (pok or 0) >= RC_ODMOR_S:
            out.append((m, pool, bool(clan)))
    return out[:n]


def zapisi_rc(con, mint, rc, now):
    """The holders' balances of one RugCheck report (None = it did not arrive), and the verdict they change."""
    try:
        z = zdravlje.redovi(con, [mint]).get(mint)
        if z is None:
            return False
        z["rc_pokusaj"] = int(now)
        f = zdravlje.iz_rugchecka(rc)
        if f:
            z.update(f, rc_ts=int(now))
        st = zdravlje.korak(z, z, now, novo=False)
        _spremi(con, mint, z, st, z["clan"], z["vrata_kod"], z["simbol"])
        dokaz.upisi(con, mint, st, z, z["vrata_kod"] is None, z["simbol"], z["clan"], now)
        if f:
            zdravlje.oznaci_prvi(con, now)
        return bool(f)
    except sqlite3.Error:
        return False


def redak(con):
    """The rule's part of the collector's hourly line (counts only)."""
    try:
        b = dict(con.execute("SELECT z.ishod, COUNT(*) FROM zdravlje z JOIN tokens t ON t.mint=z.mint WHERE t.member=1 "
                             "GROUP BY z.ishod"))
        n = con.execute("SELECT COUNT(*) FROM zdravlje WHERE clan=0").fetchone()[0]
        ceka = "" if zdravlje.radi(con) else "skrivanje neprovjerenih: još nije uključeno; "
    except sqlite3.Error:
        return ""
    d = dokaz.brojevi(con)
    return (f"zdravlje: {b.get(zdravlje.ZDRAV, 0)} u redu, {b.get(zdravlje.NEZDRAV, 0)} izgleda namješteno, "
            f"{b.get(zdravlje.NEPROVJEREN, 0)} neprovjereno, {n} s popisa; {ceka}dokaz {sum(d['ulaza'].values())} zapisa, "
            f"{d['izmjereno7']} izmjereno nakon 7 dana")
