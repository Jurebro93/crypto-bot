"""The daily pass of lanac/ (run_sched.py, 10:25 Zagreb; first right after a start): reads, in this order,

    1 supply (1 credit)            the drop between two days = what was burned
    + whose accounts (10 a call)   the config holds only published addresses; the rest is found here. Once a week the payout contracts of each
                                   payout wallet (recipients, paid so far); once, page by page, the treasury's transfers since the launch
                                   (who received a large amount from it, on launch day or later), after that with the treasury's reads of 5
    2 balances (about 5)           every account with a role and the 20 largest, 100 accounts a call
    3 wallets we follow (up to 10) our own stores first; only a wallet they do not cover is read
    4 the buyback (10 a window)    `uzoraka_dan` windows of a finished day, 100 transactions each, evenly spread: how much each wallet with
                                   `uzorak` bought and what it paid. An estimate, called so; reading every purchase would cost ten times more
    5 movements (10 an account)    what left the followed accounts since they were last read: to a known exchange, a sale, elsewhere. Read
                                   when a balance fell since then; once a week for an account that does not hold all it received; once after
                                   each monthly payout for one that does (it may pass a new instalment on between two passes)
    6 one step further (10 each)   where an unknown receiver of a large amount sent it, up to `skokova_dan` receivers
Then, while credits are left, older days of 4 (up to `povijest_dana`). Every step books its credits first (citac.py), so the pass stops by
itself at the ceiling and goes on the next day. One account, window or receiver that fails is tried again another day, after the others;
what is not read stays unknown.

lanac.db (LANAC_DB, else DATA_DIR, else the repo folder), nothing in it is ever deleted:
    ponuda    (mint, UTC day): the supply and the exact second
    stanje    (mint, day, token account): amount (NULL = no such account), vrh=1 among the 20 largest that day
    racuni    a token account's wallet; program=1 when a program owns it; burza: 1 = we know it as an exchange's, 2 = probably, 3 = looks like
              the storage of one (very much SOL), 0 = no
    uloge     an account with a role that was found on the chain: received so far, from where. Only here: the repository is public
    nadjeno   when the contracts of a payout wallet, or the whole history of the treasury, were last read to the end
    uzorak    one window of the project's purchases
    kretanja  one outflow: from, to, amount, kind (burza / prodaja / spaljeno / interno / raspored / nepoznato), via, level
    citano    how far an account's movements were read
    dalje     an unknown receiver: transfers up to `ts` were followed one step
    pokusaj   an account or a receiver whose last reads failed, and how many times in a row
    praceni   (mint, day): wallets we follow: how many were read, how many hold it, how much
    trosak    credits and calls a day by method

    python3 lanac/posao.py prolaz
"""
import argparse
import calendar
import collections
import contextlib
import datetime as dt
import fcntl
import os
import sqlite3
import sys
import time

if __package__ in (None, ""):   # started by its path (run_sched.py)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lanac import citac as C

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "lanac: "
D, H = 86400, 3600
TJEDNO_S = 6.5 * D
POKUSAJA = 5              # a receiver that could not be read this many times stays unknown
LOSE = (C.Greska, KeyError, IndexError, TypeError, ValueError, AttributeError)     # one bad answer: that account is left for another day
RIZNICA_STRANICA = 20      # pages of the treasury's history a pass
OSTAVI = 60                # credits the search for accounts leaves for the balances
SPREMISTE_SOL = 30000      # a wallet among the largest with this much SOL looks like an exchange's or a custodian's storage: not counted as a holder
NASE_STARO_S = 8 * D      # a balance in our own stores this new is not read again
RASPORED = C.RASPORED
SALJU = ("riznica", "isplate", "napunjen", "primio", "primatelj")      # the groups whose outflows are read
BURZE = {"burza": "dokazano", "vjerojatno_burza": "vjerojatno"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS ponuda (mint TEXT, dan TEXT, ts INTEGER, kolicina REAL, PRIMARY KEY (mint, dan));
CREATE TABLE IF NOT EXISTS stanje (mint TEXT, dan TEXT, racun TEXT, ts INTEGER, kolicina REAL, vrh INTEGER, PRIMARY KEY (mint, dan, racun)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS racuni (mint TEXT, racun TEXT, novcanik TEXT, program INTEGER, burza INTEGER, sol REAL, ts INTEGER, PRIMARY KEY (mint, racun));
CREATE TABLE IF NOT EXISTS uloge (mint TEXT, racun TEXT, novcanik TEXT, grupa TEXT, izvor TEXT, primljeno REAL, ts INTEGER, PRIMARY KEY (mint, racun, grupa, izvor));
CREATE TABLE IF NOT EXISTS nadjeno (mint TEXT, sto TEXT, ts INTEGER, PRIMARY KEY (mint, sto));
CREATE TABLE IF NOT EXISTS uzorak (mint TEXT, novcanik TEXT, od INTEGER, do INTEGER, tx INTEGER, kupljeno REAL, s_cijenom REAL, usd REAL,
    spaljeno REAL, PRIMARY KEY (mint, novcanik, od));
CREATE TABLE IF NOT EXISTS kretanja (mint TEXT, sig TEXT, ts INTEGER, iz TEXT, grupa TEXT, u TEXT, rb INTEGER, kolicina REAL, vrsta TEXT, preko TEXT,
    razina TEXT, PRIMARY KEY (mint, sig, iz, rb));
CREATE INDEX IF NOT EXISTS kretanja_ts ON kretanja (mint, ts);
CREATE TABLE IF NOT EXISTS citano (mint TEXT, racun TEXT, od INTEGER, do INTEGER, ts INTEGER, PRIMARY KEY (mint, racun));
CREATE TABLE IF NOT EXISTS dalje (mint TEXT, novcanik TEXT, ts INTEGER, PRIMARY KEY (mint, novcanik));
CREATE TABLE IF NOT EXISTS pokusaj (mint TEXT, adresa TEXT, n INTEGER, ts INTEGER, PRIMARY KEY (mint, adresa));
CREATE TABLE IF NOT EXISTS praceni (mint TEXT, dan TEXT, ts INTEGER, ukupno INTEGER, procitano INTEGER, drzi INTEGER, kolicina REAL, nasih INTEGER,
    PRIMARY KEY (mint, dan));
CREATE TABLE IF NOT EXISTS trosak (dan TEXT, metoda TEXT, kredita INTEGER, poziva INTEGER, PRIMARY KEY (dan, metoda));
"""


def db_path():
    return os.environ.get("LANAC_DB") or os.path.join(os.environ.get("DATA_DIR") or ROOT, "lanac.db")


def connect(path=None):
    con = sqlite3.connect(path or db_path(), timeout=30)
    con.executescript(SCHEMA)
    return con


def dan(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _razlog(e):
    return str(e) if isinstance(e, C.Greska) else f"{type(e).__name__}: {str(e)[:120]}"


def _pokusaj(con, m, adresa, now, uspjeh):
    """Counts the failed reads in a row of an account or a receiver."""
    if uspjeh:
        con.execute("UPDATE pokusaj SET n=0, ts=? WHERE mint=? AND adresa=? AND n>0", (now, m, adresa))
    else:
        con.execute("INSERT INTO pokusaj VALUES (?,?,1,?) ON CONFLICT (mint, adresa) DO UPDATE SET n=n+1, ts=excluded.ts", (m, adresa, now))
    con.commit()


# ---------- whose accounts: found on the chain -------------------------------------------------------------------------

def s_ulogama(con, p):
    """The project with the accounts found on the chain added to those of the config: a new dictionary."""
    ima, nadj = {n["racun"] for n in p["novcanici"]}, {}
    for r, w, g, k in con.execute("SELECT racun, novcanik, grupa, primljeno FROM uloge WHERE mint=? ORDER BY grupa='primatelj', grupa, racun", (p["mint"],)):
        if r in nadj:
            nadj[r]["primljeno"] += k
        elif r not in ima:
            nadj[r] = {"novcanik": w, "racun": r, "grupa": g, "primljeno": k}
    return dict(p, novcanici=p["novcanici"] + list(nadj.values()))


def lansiranje(p):
    return calendar.timegm(time.strptime(p["lansiranje"], "%Y-%m-%d")) if p.get("lansiranje") else None


def poznato(con, p):
    """{role: True when its accounts were looked for to the end at least once}: until then nothing is said about them."""
    m = p["mint"]
    nadj = {s for s, in con.execute("SELECT sto FROM nadjeno WHERE mint=?", (m,))}
    sve = lambda g, pre: all(pre + n["novcanik"] in nadj for n in p["novcanici"] if n["grupa"] == g)  # noqa: E731
    dan_lans = lansiranje(p)
    do = dict(con.execute("SELECT racun, do FROM citano WHERE mint=?", (m,)))
    rizn = [n["racun"] for n in p["novcanici"] if n["grupa"] == "riznica"]
    cijela = dan_lans is not None and sve("riznica", "riznica:")
    return {"primatelj": sve("isplate", "ugovori:"), "primio": cijela,
            "napunjen": cijela or dan_lans is not None and all(do.get(r, 0) >= dan_lans + D for r in rizn)}


def _uloga(con, m, racun, novcanik, grupa, izvor, primljeno, now):
    con.execute("INSERT INTO uloge VALUES (?,?,?,?,?,?,?) ON CONFLICT (mint, racun, grupa, izvor) DO UPDATE SET primljeno=MAX(primljeno, excluded.primljeno), "
                "ts=excluded.ts", (m, racun, novcanik, grupa, izvor, primljeno, now))


def _nadjeno(con, m, sto, now):
    con.execute("INSERT OR REPLACE INTO nadjeno VALUES (?,?,?)", (m, sto, now))
    con.commit()


def _ugovori(con, cit, p, now, log):
    """Once a week the recipients of the payout contracts of each payout wallet. A wallet whose read fails is tried again the next day."""
    m = p["mint"]
    for n in p["novcanici"]:
        if n["grupa"] != "isplate" or cit.ostalo() < OSTAVI:
            continue
        zadnji = con.execute("SELECT ts FROM nadjeno WHERE mint=? AND sto=?", (m, "ugovori:" + n["novcanik"])).fetchone()
        if zadnji and now - zadnji[0] < TJEDNO_S:
            continue
        try:
            zbroj = collections.Counter()
            for w, r, k in cit.ugovori(m, n["novcanik"], p["decimale"]):
                zbroj[(w, r)] += k
        except LOSE as e:
            log(f"{PREFIX}{p['simbol']}: ugovori o isplatama nisu pročitani ({_razlog(e)})")
            continue
        for (w, r), k in zbroj.items():
            _uloga(con, m, r, w, "primatelj", n["novcanik"], k, now)
        _nadjeno(con, m, "ugovori:" + n["novcanik"], now)


def _riznica(con, cit, p, now, log):
    """The treasury's transfers since a week before the launch, until they were read to the end once; _kretanja goes on from there."""
    m, poznate = p["mint"], burze(p)
    moji = {n["novcanik"] for n in s_ulogama(con, p)["novcanici"] if n["grupa"] in (*SALJU, "otkup")}
    for n in p["novcanici"]:
        if n["grupa"] != "riznica" or lansiranje(p) is None:
            continue
        if con.execute("SELECT 1 FROM nadjeno WHERE mint=? AND sto=?", (m, "riznica:" + n["novcanik"])).fetchone():
            continue
        od = con.execute("SELECT do FROM citano WHERE mint=? AND racun=?", (m, n["racun"])).fetchone()
        od = od[0] if od else lansiranje(p) - 7 * D
        for _ in range(RIZNICA_STRANICA):
            if cit.ostalo() < OSTAVI:
                break
            do = _procitaj(con, cit, p, n, od, now, moji, poznate, log)
            if do == now:
                _nadjeno(con, m, "riznica:" + n["novcanik"], now)
            if do is None or do in (od, now):
                break
            od = do


def _uloge_riznice(con, p, now):
    """Who received a large amount from the treasury, on launch day or on another; known exchanges, contracts and buyers excluded."""
    m, zna, poznate, svoji = p["mint"], poznato(con, p), burze(p), {n["novcanik"] for n in p["novcanici"]}
    l0 = lansiranje(p)
    if not zna["napunjen"]:
        return
    for n in p["novcanici"]:
        if n["grupa"] != "riznica":
            continue
        for u, k, prvi in con.execute("SELECT u, SUM(kolicina), SUM(CASE WHEN ts>=? AND ts<? THEN kolicina ELSE 0 END) FROM kretanja WHERE mint=? AND iz=? "
                                      "AND u IS NOT NULL AND preko IS NULL AND vrsta IN ('nepoznato', 'interno') GROUP BY u HAVING SUM(kolicina)>=?",
                                      (l0, l0 + D, m, n["novcanik"], p["veliki_primitak"])).fetchall():
            r = C.racun_tokena(u, m, p["program"]) if u not in poznate and u not in svoji else None
            if r:
                _uloga(con, m, r, u, "napunjen" if prvi >= p["veliki_primitak"] else "primio", n["novcanik"], k, now)
                con.execute("UPDATE kretanja SET vrsta='interno', razina='dokazano' WHERE mint=? AND u=? AND vrsta='nepoznato'", (m, u))
    con.commit()


# ---------- 1.-3. what is held today -----------------------------------------------------------------------------------

def _stanja(con, cit, p, now, log):
    m, d = p["mint"], dan(now)
    po_racunu = {n["racun"]: n for n in p["novcanici"]}
    vrh = set()
    try:
        vrh = set(cit.najveci(m))
    except C.Greska as e:   # the known accounts are read anyway
        log(f"{PREFIX}{p['simbol']}: najveći računi nisu pročitani ({e})")
    znani = {r for r, in con.execute("SELECT racun FROM racuni WHERE mint=?", (m,))}     # an account once at the top stays followed
    v = cit.stanja(sorted(set(po_racunu) | znani | vrh))
    prije = {r for r, in con.execute("SELECT DISTINCT racun FROM stanje WHERE mint=? AND kolicina IS NOT NULL AND dan<?", (m, d))}
    novi = {a: v[a][0] for a in vrh - set(po_racunu) - znani if v[a][0]}
    if novi:
        prog = cit.programi(sorted(set(novi.values())))
        con.executemany("INSERT OR REPLACE INTO racuni VALUES (?,?,?,?,0,?,?)",
                        [(m, a, o, int(prog.get(o, (False, 0))[0]), prog.get(o, (False, 0))[1], now) for a, o in novi.items()])
    poznate = burze(p)
    for a, o, prog, sol in con.execute("SELECT racun, novcanik, program, sol FROM racuni WHERE mint=?", (m,)).fetchall():
        b = {"dokazano": 1, "vjerojatno": 2}[poznate[o]] if o in poznate else 3 if sol >= SPREMISTE_SOL and not prog else 0
        con.execute("UPDATE racuni SET burza=? WHERE mint=? AND racun=?", (b, m, a))
    for a, (_vl, k) in v.items():
        if k is None and a in prije:
            k = 0.0          # an account can only be closed empty
        con.execute("INSERT OR REPLACE INTO stanje VALUES (?,?,?,?,?,?)", (m, d, a, now, k, int(a in vrh) if vrh else None))
    con.commit()
    return True


def _iz_nasih(mint, novcanici, now):
    """{wallet: amount} of our own newest readings of this token, none older than NASE_STARO_S."""
    from dugo import store as ds
    from holderi import store as hs
    out = {}
    for baza, sql in ((ds.DB, "SELECT wallet, amount, day FROM big_holders WHERE mint=? AND day>=?"),
                      (hs.db_path(), "SELECT owner, amount, ts FROM snap WHERE mint=? AND ts>=?"),
                      (hs.db_path(), "SELECT wallet, amount, ts FROM holder_pos WHERE mint=? AND ts>=?")):
        if not os.path.exists(baza):
            continue
        with contextlib.closing(sqlite3.connect(f"file:{baza}?mode=ro", uri=True, timeout=5)) as c:
            try:
                for w, k, ts in c.execute(sql, (mint, int(now - NASE_STARO_S))):
                    if w in novcanici and k is not None and ts >= out.get(w, (0, 0))[1]:
                        out[w] = (k, ts)
            except sqlite3.Error:      # a store without the table does not know this token
                continue
    return {w: k for w, (k, _ts) in out.items()}


def _nasi(mint):
    from holderi import store as hs
    from kvaliteta import vlasnici
    return vlasnici.za_token(vlasnici.nasi_novcanici(holderi_db=hs.db_path()), mint)


def _praceni(con, cit, p, now, najvise):
    m = p["mint"]
    nasi = sorted(set(_nasi(m)) - {n["novcanik"] for n in p["novcanici"]})
    if not nasi:
        return
    ima = _iz_nasih(m, set(nasi), now)
    nasih = len(ima)
    citaj = {}
    for w in nasi:
        if w not in ima and len(citaj) < najvise:
            a = C.racun_tokena(w, m, p["program"])
            if a:
                citaj[a] = w
    if citaj:
        for a, (_o, k) in cit.stanja(citaj).items():
            ima[citaj[a]] = k or 0.0         # no account of its own for the token = holds none there
    drze = [k for k in ima.values() if k > 0]
    con.execute("INSERT OR REPLACE INTO praceni VALUES (?,?,?,?,?,?,?,?)", (m, dan(now), now, len(nasi), len(ima), len(drze), sum(drze), nasih))
    con.commit()


# ---------- 4. the buyback ---------------------------------------------------------------------------------------------

def kupnje(txs, novcanik, mint, sol_usd):
    """(bought, bought with a known price, USD paid, burned) by the project's wallet. A purchase paid with another token counts as bought,
    without a price; a token sent to the wallet is no purchase."""
    from wallets import rpc
    kup = s_cij = usd = spalj = 0.0
    for t in txs:
        redci = rpc.parse(t, novcanik, sol_usd)
        svoj = next((r for r in redci if r["mint"] == mint), None)
        if svoj is None:
            continue
        x = svoj["tokens"]
        if x < 0:
            spalj += -x if _spaljeno(t, mint) else 0.0
        elif svoj["kind"] == "buy":
            kup += x
            tecaj = sol_usd(t.get("blockTime"))
            if tecaj:
                s_cij += x
                usd += -svoj["sol"] * tecaj
        elif any(r["tokens"] < 0 for r in redci):
            kup += x
    return kup, s_cij, usd, spalj


def _naredbe(t):
    for ix in t["transaction"]["message"].get("instructions") or []:
        yield ix
    for g in (t.get("meta") or {}).get("innerInstructions") or []:
        yield from g.get("instructions") or []


def _spaljeno(t, mint):
    for ix in _naredbe(t):
        q = ix.get("parsed")
        if isinstance(q, dict) and str(q.get("type", "")).startswith("burn") and (q.get("info") or {}).get("mint") == mint:
            return True
    return False


def prozori(d0, po_danu):
    """[(start, end)] of the windows of one UTC day (its midnight): equal parts of the day."""
    return [(d0 + i * D // po_danu, d0 + (i + 1) * D // po_danu) for i in range(po_danu)]


def _uzorci(con, cit, p, dani, po_danu, sol_usd, log):
    """The missing windows of these UTC days (their midnights), the newest day first. A window that fails waits for another day; a wallet
    that fails twice in a row is left alone for this pass, so it cannot use up the errors that stop everything."""
    m = p["mint"]
    zaredom = {n["novcanik"]: 0 for n in p["novcanici"] if n.get("uzorak")}
    for d0 in dani:
        for w in zaredom:
            for od, do in prozori(d0, po_danu):
                if zaredom[w] >= 2 or con.execute("SELECT 1 FROM uzorak WHERE mint=? AND novcanik=? AND od=?", (m, w, od)).fetchone():
                    continue
                try:
                    txs, jos = cit.stranica(w, od, do)
                    if jos:
                        do = max(od + 1, txs[-1]["blockTime"])
                    red = (m, w, od, do, len(txs), *kupnje(txs, w, m, sol_usd))
                except LOSE as e:
                    zaredom[w] += 1
                    log(f"{PREFIX}{p['simbol']}: dio otkupa nije pročitan ({_razlog(e)})")
                    continue
                zaredom[w] = 0
                con.execute("INSERT INTO uzorak VALUES (?,?,?,?,?,?,?,?,?)", red)
                con.commit()


# ---------- 5. movements -----------------------------------------------------------------------------------------------

def odljevi(t, novcanik, mint):
    """[(to, amount)] of `mint` that left the wallet; to None = nobody in the transaction received it. With several senders or receivers the
    amounts are shared in the order of size, never more than this wallet lost."""
    meta = t.get("meta") or {}
    if meta.get("err"):
        return []
    po = collections.defaultdict(float)
    for znak, strana in ((-1, "preTokenBalances"), (1, "postTokenBalances")):
        for b in meta.get(strana) or []:
            if b.get("mint") == mint:
                po[b.get("owner")] += znak * int(b["uiTokenAmount"]["amount"]) / 10 ** int(b["uiTokenAmount"]["decimals"])
    ostalo = -po.pop(novcanik, 0.0)
    out = []
    if ostalo <= 1e-9:
        return out
    for o, x in sorted(po.items(), key=lambda r: -r[1]):
        k = min(x, ostalo)
        if k > 1e-9:
            out.append((o, k))
            ostalo -= k
    if ostalo > 1e-6:
        out.append((None, ostalo))
    return out


def burze(p):
    """{address: level} of the exchange accounts we know: the config's, then the app's registry (proven only when the owner confirmed it)."""
    from holderi import burze as hb
    out = {a: "dokazano" if e["status"] == "potvrđeno" else "vjerojatno" for a, e in hb.registry().items()}
    for n in p["novcanici"]:
        if n["grupa"] in BURZE:
            out[n["novcanik"]] = BURZE[n["grupa"]]
    return out


def _vrsta(t, novcanik, mint, u, moji, poznate):
    from wallets import rpc
    if u is None:
        return ("spaljeno", "dokazano") if _spaljeno(t, mint) else ("nepoznato", None)
    if u in poznate:
        return "burza", poznate[u]
    if u in moji:
        return "interno", "dokazano"
    if any(r["kind"] == "sell" and r["mint"] == mint for r in rpc.parse(t, novcanik, 100.0)):
        return "prodaja", "dokazano"
    if any(ix.get("programId") == RASPORED for ix in _naredbe(t)):
        return "raspored", "dokazano"
    return "nepoznato", None


def _dalje(cit, mint, u, ts, kolicina, poznate):
    """The exchange account an unknown receiver passed at least half of the tokens to within the first page after the transfer, or None: that is
    how a customer's own deposit address behaves."""
    txs, _jos = cit.stranica(u, ts)
    po = collections.Counter()
    for t in txs:
        for kome, k in odljevi(t, u, mint):
            if kome in poznate:
                po[kome] += k
    a, k = po.most_common(1)[0] if po else (None, 0)
    return a if k >= kolicina / 2 else None


def drzi_sve(n, stanje):
    """True when the account holds at least 99 % of what it is proven to have received: nothing to read, nothing left it."""
    return bool(n.get("primljeno")) and (stanje or 0) >= 0.99 * n["primljeno"]


def zadnja_isplata(p, ts):
    """The moment after the newest scheduled payout before `ts` from which an account that still holds everything must have been read: two days
    after `isplata_dan` of the month; without such a day in the config, 30 days back."""
    if not p.get("isplata_dan"):
        return int(ts) - 30 * D
    t = time.gmtime(ts)
    m = calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0)) + (p["isplata_dan"] + 1) * D
    if m > ts:
        g, mj = (t.tm_year, t.tm_mon - 1) if t.tm_mon > 1 else (t.tm_year - 1, 12)
        m = calendar.timegm((g, mj, 1, 0, 0, 0)) + (p["isplata_dan"] + 1) * D
    return m


def _na_redu(con, p, now, povijest):
    """[(account of the config, read since)]: those whose reads failed come last, a balance that fell since the last read first, then never
    read, then the longest unread that is due. A fall stays due until the account is read, also on another day."""
    m = p["mint"]
    cit = {r: do for r, do in con.execute("SELECT racun, do FROM citano WHERE mint=?", (m,))}
    lose = dict(con.execute("SELECT adresa, n FROM pokusaj WHERE mint=? AND n>0", (m,)))
    st, pao = {}, {}
    for r, ts, k in con.execute("SELECT racun, ts, kolicina FROM stanje WHERE mint=? AND kolicina IS NOT NULL ORDER BY dan", (m,)):
        if k <= st.get(r, 0) - p["najmanji_pomak"]:
            pao[r] = ts
        st[r] = k
    isplata, out = zadnja_isplata(p, now), []
    for n in p["novcanici"]:
        if n["grupa"] not in SALJU:
            continue
        r, do = n["racun"], cit.get(n["racun"])
        if do is None and n["grupa"] == "riznica" and lansiranje(p) is not None:
            continue             # its history has to be read from the launch on (_riznica), not from the middle
        pala = r in pao and pao[r] > (do or 0)
        if pala or do is None or (do < isplata if drzi_sve(n, st.get(r)) else now - do >= TJEDNO_S):
            out.append((lose.get(r, 0), not pala, do or 0, n, do or now - povijest * D))
    return [(x[3], x[4]) for x in sorted(out, key=lambda x: x[:3])]


def _procitaj(con, cit, p, n, od, now, moji, poznate, log):
    """One page of an account's outflows since `od`: how far it was read (`now` = to the end), None when it failed."""
    m = p["mint"]
    try:
        txs, jos = cit.stranica(n["racun"], od)
        do = int(txs[-1]["blockTime"] if jos else now)
        redci = [(m, t["transaction"]["signatures"][0], t["blockTime"], n["novcanik"], n["grupa"], u, rb, k, *_vrsta(t, n["novcanik"], m, u, moji, poznate))
                 for t in txs for rb, (u, k) in enumerate(odljevi(t, n["novcanik"], m))]
    except LOSE as e:            # not marked as read: it waits for another day, the others go on
        _pokusaj(con, m, n["racun"], now, False)
        log(f"{PREFIX}{p['simbol']}: kretanja jednog računa nisu pročitana ({_razlog(e)})")
        return None
    # a transfer read before keeps what was found out about its receiver
    con.executemany("INSERT OR IGNORE INTO kretanja (mint, sig, ts, iz, grupa, u, rb, kolicina, vrsta, razina) VALUES (?,?,?,?,?,?,?,?,?,?)", redci)
    con.execute("INSERT INTO citano VALUES (?,?,?,?,?) ON CONFLICT (mint, racun) DO UPDATE SET do=excluded.do, ts=excluded.ts",
                (m, n["racun"], int(od), do, now))
    _pokusaj(con, m, n["racun"], now, True)
    return do


def _kretanja(con, cit, p, now, cfg, log):
    poznate, moji = burze(p), {n["novcanik"] for n in p["novcanici"] if n["grupa"] in (*SALJU, "otkup")}
    for n, od in _na_redu(con, p, now, cfg["povijest_dana"]):
        _procitaj(con, cit, p, n, od, now, moji, poznate, log)


def _primatelji(con, cit, p, now, cfg, log):
    """One step further for the unknown receivers of a large amount: those that failed last, then the largest first. What does not fit into
    today's `skokova_dan` or failed is followed another day."""
    m, poznate = p["mint"], burze(p)
    red = con.execute("SELECT k.u, MIN(k.ts), MAX(k.ts), MAX(k.kolicina), COALESCE(MAX(q.n), 0) AS losih FROM kretanja k "
                      "LEFT JOIN dalje d ON d.mint=k.mint AND d.novcanik=k.u LEFT JOIN pokusaj q ON q.mint=k.mint AND q.adresa=k.u "
                      "WHERE k.mint=? AND k.vrsta='nepoznato' AND k.u IS NOT NULL AND k.kolicina>=? AND k.ts>=? AND k.ts>COALESCE(d.ts, 0) "
                      "GROUP BY k.u HAVING losih<? ORDER BY losih, 4 DESC LIMIT ?",
                      (m, p["najmanji_pomak"], int(now - cfg["povijest_dana"] * D), POKUSAJA, cfg["skokova_dan"])).fetchall()
    for u, od, do, _naj, _n in red:
        prvi = con.execute("SELECT MAX(kolicina) FROM kretanja WHERE mint=? AND u=? AND ts=? AND vrsta='nepoznato'", (m, u, od)).fetchone()[0]
        try:
            kraj = _dalje(cit, m, u, od, prvi, poznate)
        except LOSE as e:
            _pokusaj(con, m, u, now, False)
            log(f"{PREFIX}{p['simbol']}: jedan primatelj nije pročitan ({_razlog(e)})")
            continue
        if kraj:
            con.execute("UPDATE kretanja SET vrsta='burza', razina='vjerojatno', preko=u, u=? WHERE mint=? AND u=? AND vrsta='nepoznato' "
                        "AND kolicina>=? AND ts BETWEEN ? AND ?", (kraj, m, u, p["najmanji_pomak"], od, do))
        con.execute("INSERT OR REPLACE INTO dalje VALUES (?,?,?)", (m, u, do))
        _pokusaj(con, m, u, now, True)


# ---------- the pass ---------------------------------------------------------------------------------------------------

def _projekt(con, cit, p, cfg, now, log, sol_usd):
    """True when today's supply and balances are stored; the other steps catch up on another day."""
    m, d0, iz_popisa = p["mint"], int(now) // D * D, p
    ok = True

    def korak(ime, f):
        try:
            return f()
        except C.Greska as e:
            log(f"{PREFIX}{p['simbol']}: {ime}: {e}")
        except (sqlite3.Error, KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            con.rollback()
            log(f"{PREFIX}{p['simbol']}: {ime}: {type(e).__name__}: {str(e)[:120]}")
        return False

    def ponuda():
        con.execute("INSERT OR REPLACE INTO ponuda VALUES (?,?,?,?)", (m, dan(now), now, cit.ponuda(m)))
        con.commit()
        return True
    ok = korak("ponuda", ponuda)
    korak("ugovori", lambda: _ugovori(con, cit, p, now, log))
    korak("riznica", lambda: _riznica(con, cit, p, now, log))
    korak("uloge", lambda: _uloge_riznice(con, p, now))
    p = s_ulogama(con, p)
    ok = korak("stanja", lambda: _stanja(con, cit, p, now, log)) and ok
    korak("praćeni novčanici", lambda: _praceni(con, cit, p, now, cfg["pracenih_najvise"]))
    dani = [d0 - i * D for i in range(1, cfg["povijest_dana"] + 1)]
    korak("otkup", lambda: _uzorci(con, cit, p, dani[:7], cfg["uzoraka_dan"], sol_usd, log))
    korak("kretanja", lambda: _kretanja(con, cit, p, now, cfg, log))
    korak("uloge", lambda: _uloge_riznice(con, iz_popisa, now))        # a new large transfer of the treasury: followed from tomorrow
    korak("primatelji", lambda: _primatelji(con, cit, p, now, cfg, log))
    korak("stariji dani otkupa", lambda: _uzorci(con, cit, p, dani[7:], cfg["uzoraka_dan"], sol_usd, log))
    return ok


def _kocnica(now):
    from usage import heliuskocnica
    return heliuskocnica.factor(now)


def prolaz(now=None, path=None, cfg=None, post=None, sol_usd=None, log=print):
    """One pass. True when every project has today's balances. `post` replaces the network (tests, a check through another node)."""
    from ops import heavy
    from usage import meter
    from wallets import rpc
    now, cfg = int(now or time.time()), cfg or C.config()
    if not cfg["projekti"]:
        return True
    if heavy.night_hours() is not None and heavy.night_now(dt.datetime.fromtimestamp(now, dt.timezone.utc)):
        log(f"{PREFIX}noću ne radi, čeka jutro")
        return False
    if post is None:
        if not rpc.has_key():
            log(f"{PREFIX}nema ključa, ništa nije pročitano")
            return False
        rpc.LIMIT.set_rps(min(2.0, float(cfg.get("zahtjeva_u_s") or 2)))
    strop = int(min(C.KREDITA_MAX, cfg["kredita_dan"]) * _kocnica(now))
    path = path or db_path()
    brava = open(path + ".lock", "w")
    try:
        fcntl.flock(brava, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        brava.close()
        log(f"{PREFIX}drugi prolaz još radi")
        return False
    con = connect(path)
    cit = C.Citac(con, dan(now), strop, post)
    ok, t0 = True, time.monotonic()
    try:
        with meter.as_script(C.SKRIPTA):
            for p in cfg["projekti"]:
                try:
                    ok = _projekt(con, cit, p, cfg, now, log, sol_usd or rpc.sol_usd_history(cfg["povijest_dana"] + 5)) and ok
                except C.Strop as e:       # what is stored stays; the rest goes on tomorrow
                    log(f"{PREFIX}{p['simbol']}: stao ({e}), nastavlja idući dan")
                    ok = ok and con.execute("SELECT 1 FROM stanje WHERE mint=? AND dan=?", (p["mint"], dan(now))).fetchone() is not None
        log(f"{PREFIX}{len(cfg['projekti'])} projekt, {cit.poziva} poziva, {cit.kredita} kredita (danas {cit.potroseno()} od {strop}), "
            f"{time.monotonic() - t0:.0f} s")
        return ok
    finally:
        con.close()
        brava.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Projekti na lancu: otkup, slanje na burze, najveći vlasnici.")
    ap.add_subparsers(dest="cmd", required=True).add_parser("prolaz")
    ap.parse_args(argv)
    try:
        os.nice(10)
    except OSError:
        pass
    return 0 if prolaz() else 1


if __name__ == "__main__":
    sys.exit(main())
