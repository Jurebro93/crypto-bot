"""Health rule (23.12., vlasnik: "Ne zelim takve tokene prikazane. Samo one provjerene i filtrirane ... koji su zdravi"):
ONE rule that says whether a YOUNG token looks healthy, looks staged, or was not checked yet. It is asked AFTER the
quality gate (kvaliteta/vrata.py: does it trade, is its value real, is it a meme) and answers what that gate cannot see:
WHO trades and WHO holds.

    p = presudi(facts, now)        # facts: iz_jupitera(token) joined with iz_rugchecka(report)
    p.ishod                        # ZDRAV | NEZDRAV | NEPROVJEREN
    p.kod                          # None | "namjesteno" | "bez_kupaca" | "u_rukama" | "neprovjereno"
    p.znakovi                      # the facts seen, for the words of the token page (recenice())

A young token looks unhealthy when at least one of these is true (measured 23.12. on 646 tokens: caught 26 of 26
staged ones, wrongly hid 3 of 117 healthy ones; one evening, so nothing here says how prices move later):
  bez_kupaca   Jupiter counts almost none of its buying as ordinary buyers' (organic score zero AND organic share of the
               buys under PRAG["organski_udio"]; the share alone is not enough: GOAT, BOME and MEW are that low too)
  jednaki      most of the largest wallets hold almost the same amount (RugCheck's top holders, pools removed), or
               RugCheck itself reports "High holder correlation"
  u_rukama     a few wallets hold nearly everything (the first hours of a staged launch, before the supply is spread)
"namjesteno" is said only with the equal wallets, or with bez_kupaca and one more fact; otherwise the code names just
the fact. No word here says "scam": we say what we saw.

Not checked yet: one of the two sources has not answered, its facts are too old, or the token is too young for either to
mean anything. Such a token is never called healthy.

Only tokens younger than PRAG["mlad_d"] are judged: older coins with thin trading look the same to Jupiter (Ban, swarms,
WOLF ...), so for them the quality gate alone decides, as before. A token once found unhealthy stays judged however old
it gets.

korak() adds the hysteresis: a healthy token leaves only after several bad readings in a row (a staged one with equal
wallets at once), an unhealthy one returns only after hours of good ones.

Thresholds live HERE and nowhere else and never appear in a text a user reads. Nothing in this file uses the network:
veliki/provjera.py (the midcap collector's pass, the single writer) fills the table `zdravlje` of midcap.db; the readers
below open it read-only. While the rule has never run (no table, no first pass) every reader answers "nothing hidden",
so the lists are as they were. Hiding only: collecting, the demo, the shadow book, the sitemap and the robots tags do
not read this file.
"""
import collections
import json
import sqlite3
import time

PRAG = {
    "mlad_d": 60.0,            # older tokens are not judged by this rule
    "min_h": 6.0,              # younger than this: neither source has seen enough
    "organski_udio": 0.001,    # organic share of the 24 h buys (with a zero score); flat from 0.0001 to 0.001, worse above
    "jednaki_n": 12,           # that many of the top holders within jednaki_tol of each other
    "jednaki_tol": 0.02,
    "u_rukama_pct": 80.0,      # the ten largest wallets hold this share of the supply
    "po_vlasniku": 5000.0,     # supporting fact only: market value per holder
    "malo_trg_n": 15,          # supporting fact only: this few traders in the hour ...
    "malo_trg_tx": 200,        # ... behind this many trades
    "jup_max_h": 48.0,         # Jupiter's facts older than this no longer count
    "rc_max_d": 7.0,           # RugCheck's facts older than this no longer count
    "lose_n": 3,               # a healthy token is hidden after this many bad readings in a row
    "dobro_h": 6.0,            # an unhealthy one returns after this many hours of good ones
    "postojan_usd": 5000.0,    # "steady trading": at least this much traded in each of the last three hours
    "mnogo_trgovaca": 500,     # "many different wallets trade it" (24 h)
}
D, H = 86400, 3600

ZDRAV, NEZDRAV, NEPROVJEREN = "zdrav", "nezdrav", "neprovjeren"
NAMJESTENO, BEZ_KUPACA, U_RUKAMA, NEPROVJERENO = "namjesteno", "bez_kupaca", "u_rukama", "neprovjereno"
KODOVI = (NAMJESTENO, BEZ_KUPACA, U_RUKAMA, NEPROVJERENO)
LOSI = frozenset((NAMJESTENO, BEZ_KUPACA, U_RUKAMA))
# the reason in words (hr, en); no numbers, no thresholds
RAZLOG = {
    NAMJESTENO: ("Trgovanje izgleda namješteno.", "The trading looks staged."),
    BEZ_KUPACA: ("Gotovo da nema kupnji običnih kupaca.", "There is almost no buying by ordinary buyers."),
    U_RUKAMA: ("Gotovo sve tokene drži nekoliko novčanika.", "A few wallets hold almost all of the tokens."),
    NEPROVJERENO: ("Token još nije provjeren.", "The token has not been checked yet."),
}
# one short sentence per fact seen, the strongest first
ZNAK = collections.OrderedDict((
    ("jednaki", ("Mnogo velikih novčanika drži gotovo jednak iznos.",
                 "Many of the largest wallets hold almost the same amount.")),
    ("bez_kupaca", RAZLOG[BEZ_KUPACA]),
    ("u_rukama", RAZLOG[U_RUKAMA]),
    ("malo_trgovaca", ("Velik broj tradeova radi samo nekoliko novčanika.",
                       "Only a few wallets make a large number of the trades.")),
    ("po_vlasniku", ("Vrijednost je neobično velika za tako malo vlasnika.",
                     "The value is unusually large for so few holders.")),
))
# the one reason a checked, healthy token carries on the list "Novi" (the first that is true)
ZASTO = {
    "postojan": ("Promet traje iz sata u sat.", "Trading keeps going hour after hour."),
    "mnogo": ("Trguje mnogo različitih novčanika.", "Many different wallets trade it."),
    "prezivio": ("Preživio je prve dane i dalje se trguje.", "It survived its first days and still trades."),
    "slabi": ("Prošao je provjeru, ali malo se trguje.", "It passed the check, but trading is light."),
    "prosao": ("Prošao je našu provjeru.", "It passed our check."),
}

Presuda = collections.namedtuple("Presuda", "ishod kod znakovi")


def _f(x):
    try:
        return float(x) if x is not None else None
    except (TypeError, ValueError):
        return None


def _iso(s):
    import datetime as dt
    try:
        return int(dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


# ---------- the facts, from answers of two free sources ----------------------------------------------------------------

def polja_ima(tokens):
    """False when an answer of several trading tokens carries no organic field at all: Jupiter dropped or renamed it,
    so a missing value means "unknown" and not zero (Jupiter leaves a zero out of the answer)."""
    s = [t for t in tokens or () if (t.get("stats24h") or {}).get("buyVolume")]
    if not s:
        return True
    if not any(t.get("organicScore") is not None for t in s):
        return False
    return len(s) < 10 or any("buyOrganicVolume" in t["stats24h"] or "sellOrganicVolume" in t["stats24h"] for t in s)


def iz_jupitera(t, polja=True):
    """The rule's facts of one token of Jupiter's token answer; None when it does not carry them (then the token is
    "not checked", never healthy). polja: polja_ima() of the whole answer."""
    s24, s1 = t.get("stats24h"), t.get("stats1h") or {}
    if not polja or not isinstance(s24, dict) or t.get("organicScore") is None:
        return None
    kup = _f(s24.get("buyVolume")) or 0.0
    rod = [x for x in (_iso(t.get("createdAt")), _iso((t.get("firstPool") or {}).get("createdAt"))) if x]
    return {"ocjena": _f(t.get("organicScore")), "udio": (_f(s24.get("buyOrganicVolume")) or 0.0) / kup if kup > 0 else None,
            "vol24": kup + (_f(s24.get("sellVolume")) or 0.0), "trg24": s24.get("numTraders"),
            "trg1": s1.get("numTraders"), "tx1": (s1.get("numBuys") or 0) + (s1.get("numSells") or 0),
            "vlasnici": t.get("holderCount"), "vrh": _f((t.get("audit") or {}).get("topHoldersPercentage")),
            "mcap": _f(t.get("mcap")) or _f(t.get("fdv")), "liq": _f(t.get("liquidity")),
            "cijena": _f(t.get("usdPrice")), "rodjen": min(rod) if rod else None}


def najvise_jednakih(iznosi, tol=None):
    """The largest number of balances that lie within tol of the smallest of them."""
    tol = PRAG["jednaki_tol"] if tol is None else tol
    a = sorted(x for x in iznosi if x and x > 0)
    naj = i = 0
    for j in range(len(a)):
        while a[j] > a[i] * (1 + tol):
            i += 1
        naj = max(naj, j - i + 1)
    return naj


def iz_rugchecka(rc):
    """{"jednaki": n, "korelacija": bool} of a full RugCheck report; None for a missing or half-made one. No address is
    kept."""
    if not isinstance(rc, dict) or not rc.get("topHolders") or not rc.get("markets"):
        return None
    pool = {a for a, v in (rc.get("knownAccounts") or {}).items() if (v or {}).get("type") != "CREATOR"}
    pool |= {m.get("pubkey") for m in rc.get("markets") or ()}
    iz = [_f(h.get("uiAmount")) for h in rc["topHolders"] if h.get("owner") not in pool and h.get("address") not in pool]
    return {"jednaki": najvise_jednakih(iz),
            "korelacija": any((r.get("name") or "").lower() == "high holder correlation" for r in rc.get("risks") or ())}


# ---------- the rule -----------------------------------------------------------------------------------------------------

def mlad(rodjen, now):
    """True for a token the rule judges: young, or of unknown age."""
    return not rodjen or now - rodjen <= PRAG["mlad_d"] * D


def presudi(c, now=None, uvijek=False):
    """The verdict of one reading. c: the joined facts plus jup_ts / rc_ts (when each was read). uvijek: judge it
    whatever its age (a token already found unhealthy). Never raises on missing fields."""
    now = now or time.time()
    c = c or {}
    rod = c.get("rodjen")
    if not uvijek and not mlad(rod, now):
        return Presuda(ZDRAV, None, ())
    jup = bool(c.get("jup_ts")) and now - c["jup_ts"] <= PRAG["jup_max_h"] * H and c.get("ocjena") is not None
    rc = bool(c.get("rc_ts")) and now - c["rc_ts"] <= PRAG["rc_max_d"] * D and c.get("jednaki") is not None
    zn = []
    if rc and (c["jednaki"] >= PRAG["jednaki_n"] or c.get("korelacija")):
        zn.append("jednaki")
    if jup:
        if c["ocjena"] == 0 and c.get("udio") is not None and c["udio"] < PRAG["organski_udio"]:
            zn.append("bez_kupaca")
        if (c.get("vrh") or 0) >= PRAG["u_rukama_pct"]:
            zn.append("u_rukama")
    if zn:
        if jup and (c.get("tx1") or 0) >= PRAG["malo_trg_tx"] and (c.get("trg1") or 0) <= PRAG["malo_trg_n"]:
            zn.append("malo_trgovaca")
        if jup and c.get("vlasnici") and (c.get("mcap") or 0) / c["vlasnici"] >= PRAG["po_vlasniku"]:
            zn.append("po_vlasniku")
        kod = (NAMJESTENO if "jednaki" in zn or ("bez_kupaca" in zn and len(zn) > 1) else
               BEZ_KUPACA if "bez_kupaca" in zn else U_RUKAMA)
        return Presuda(NEZDRAV, kod, tuple(k for k in ZNAK if k in zn))
    if not jup or not rc or (rod and now - rod < PRAG["min_h"] * H):
        return Presuda(NEPROVJEREN, NEPROVJERENO, ())
    return Presuda(ZDRAV, None, ())


def korak(prije, c, now=None, novo=True):
    """The next stored state from the last one ({} at first): {"ishod", "kod", "znakovi", "od", "lose_n", "dobro_od"}.
    novo: a NEW Jupiter reading came with this step (only those count as readings in a row)."""
    now = int(now or time.time())
    prije = prije or {}
    bio, od = prije.get("ishod"), prije.get("od") or now
    p = presudi(c, now, uvijek=bio == NEZDRAV)

    def st(ishod, kod, zn, od, lose=0, dobro=None):
        return {"ishod": ishod, "kod": kod, "znakovi": list(zn), "od": od, "lose_n": lose, "dobro_od": dobro}
    if p.ishod == NEZDRAV:
        if bio == ZDRAV and "jednaki" not in p.znakovi:
            n = int(prije.get("lose_n") or 0) + (1 if novo else 0)
            if n < PRAG["lose_n"]:
                return st(ZDRAV, None, (), od, n)
        return st(NEZDRAV, p.kod, p.znakovi, od if bio == NEZDRAV else now)
    if bio == NEZDRAV:
        dobro = prije.get("dobro_od")
        if p.ishod == ZDRAV:
            dobro = dobro or now
            if now - dobro >= PRAG["dobro_h"] * H:
                return st(ZDRAV, None, (), now)
        # not checked now (a source is down, old facts): what we last saw stays
        return st(NEZDRAV, prije.get("kod"), prije.get("znakovi") or (), od, 0, dobro if p.ishod == ZDRAV else None)
    return st(p.ishod, p.kod, p.znakovi, od if bio == p.ishod else now, 0)


# ---------- the words ----------------------------------------------------------------------------------------------------

def razlog(kod, lang="hr"):
    r = RAZLOG.get(kod)
    return (r[0] if lang == "hr" else r[1]) if r else ""


def recenice(z, lang="hr", n=3):
    """The facts seen, in words, at most n."""
    j = 0 if lang == "hr" else 1
    return [ZNAK[k][j] for k in ZNAK if k in (z or {}).get("znakovi", ())][:n]


def zasto(z, sati, rodjen, now=None):
    """The key of ZASTO for a healthy token. sati: the volume of each of the last three hours (None = unknown)."""
    now = now or time.time()
    if postojan(sati):
        return "postojan"
    zadnji = sati[0] if sati else None
    if (z.get("trg24") or 0) >= PRAG["mnogo_trgovaca"]:
        return "mnogo"
    if rodjen and now - rodjen >= 3 * D and (zadnji or 0) >= PRAG["postojan_usd"]:
        return "prezivio"
    return "slabi" if zadnji is not None else "prosao"


def postojan(sati):
    """Steady trading: the one fact with a measured link to staying alive (not to growth)."""
    return bool(sati) and len(sati) >= 3 and all(x is not None and x >= PRAG["postojan_usd"] for x in sati[:3])


# ---------- the store (one writer: veliki/provjera.py) and its readers ---------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS zdravlje (mint TEXT PRIMARY KEY, ishod TEXT, kod TEXT, znakovi TEXT, od INTEGER,
    lose_n INTEGER, dobro_od INTEGER, rodjen INTEGER, jup_ts INTEGER, rc_ts INTEGER, rc_pokusaj INTEGER, cinj TEXT,
    clan INTEGER, vrata_kod TEXT, simbol TEXT);
CREATE TABLE IF NOT EXISTS zdravlje_kv (k TEXT PRIMARY KEY, v INTEGER);
"""
STUPCI = ("mint", "ishod", "kod", "znakovi", "od", "lose_n", "dobro_od", "rodjen", "jup_ts", "rc_ts", "rc_pokusaj",
          "cinj", "clan", "vrata_kod", "simbol")


def _js(x, d):
    try:
        return json.loads(x) if x else d
    except (TypeError, ValueError):
        return d


def redovi(con, mints=None):
    """{mint: row as a dict, the facts (cinj) merged in} of the store; {} without it. Never raises."""
    out = {}
    try:
        sql = f"SELECT {', '.join(STUPCI)} FROM zdravlje"
        if mints is None:
            rows = con.execute(sql).fetchall()
        else:
            ms, rows = [m for m in dict.fromkeys(mints) if m], []
            for i in range(0, len(ms), 500):
                part = ms[i:i + 500]
                rows += con.execute(sql + f" WHERE mint IN ({','.join('?' * len(part))})", part).fetchall()
    except sqlite3.Error:
        return {}
    for r in rows:
        z = dict(zip(STUPCI, r))
        z["znakovi"] = _js(z["znakovi"], [])
        c = _js(z.pop("cinj"), {})
        out[z["mint"]] = {**c, **z}
    return out


def radi(con):
    """True once the rule has finished a pass in this database (until then nothing is hidden because of it)."""
    try:
        return con.execute("SELECT 1 FROM zdravlje_kv WHERE k='prvi'").fetchone() is not None
    except sqlite3.Error:
        return False


def kod_za(z, rodjen, now=None, clan=True):
    """The code that keeps a token off the lists, None when it may be shown. z: its row or None. A member without a row
    is "not checked" while it is young; any other token without a row was never looked at."""
    if z:
        if z["ishod"] == ZDRAV:
            return None
        return z["kod"] or NEPROVJERENO
    return NEPROVJERENO if not clan or mlad(rodjen, now or time.time()) else None


def _ro(path):
    try:
        from veliki import midcap
        return midcap.ro(path)
    except Exception:  # noqa: BLE001
        return None


def stanje(mint, path=None):
    """The stored row of one token, or None (never looked at, or the rule has not run). Never raises."""
    con = _ro(path)
    if con is None:
        return None
    try:
        return redovi(con, [mint]).get(mint) if radi(con) else None
    finally:
        con.close()


def smije_stvaran(mint, pool_ms=None, now=None, path=None):
    """May a page say that this token's trading looks real? Not for one that looks staged or was not checked, nor for
    a young one nobody looked at. pool_ms: when its pool was made (DexScreener, ms). True while the rule has not run."""
    con = _ro(path)
    if con is None:
        return True
    try:
        if not radi(con):
            return True
        z = redovi(con, [mint]).get(mint)
        if z:
            return z["ishod"] == ZDRAV
        return bool(pool_ms) and not mlad(float(pool_ms) / 1000, now or time.time())
    finally:
        con.close()


def nezdravi(mints, path=None):
    """The mints among these that were found unhealthy (not the unchecked ones). Never raises."""
    con = _ro(path)
    if con is None:
        return set()
    try:
        return {m for m, z in redovi(con, mints).items() if z["ishod"] == NEZDRAV} if radi(con) else set()
    finally:
        con.close()


def skriveni(mints, path=None, now=None):
    """{mint: code} of the tokens among these that no list may show: they fail the quality gate, look unhealthy, or
    were not checked yet. The one question for the lists that also hold tokens the collector does not follow (calls,
    wallet buys, similar tokens). {} while the rule has never run. Never raises."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    con = _ro(path) if ms else None
    if con is None:
        return {}
    now, out = now or time.time(), {}
    try:
        if not radi(con):
            return {}
        zs = redovi(con, ms)
        clan = {}
        for i in range(0, len(ms), 500):
            part = ms[i:i + 500]
            for m, mem, rod, kod in con.execute(
                    "SELECT t.mint, t.member, t.created_ts, v.kod FROM tokens t LEFT JOIN vrata v ON v.mint = t.mint "
                    f"WHERE t.mint IN ({','.join('?' * len(part))})", part):
                clan[m] = (bool(mem), rod, kod)
        for m in ms:
            mem, rod, kod = clan.get(m) or (False, None, None)
            z = zs.get(m)
            k = (kod if mem or kod else (z or {}).get("vrata_kod")) or kod_za(z, rod, now, mem)
            if k:
                out[m] = k
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return out


# ---------- the public top list (ui/coins.py): the same rule on the answer that list already downloads ---------------------
# Jupiter's verified list carries the rule's Jupiter facts, not the holders' balances. Kept in kvaliteta.db (single writer
# ui/coins.refresh): how many downloads in a row a token looked unhealthy; it is off the list from the second one on.
JAVNO_N = 2
SCHEMA_JAVNO = "CREATE TABLE IF NOT EXISTS zdravlje_javno (mint TEXT PRIMARY KEY, kod TEXT, n INTEGER, ts INTEGER);"


def spremi_javno(tokens, now=None, path=None):
    """Judge the verified list's young tokens from the response the caller holds. Returns how many look unhealthy now;
    an answer without the organic fields changes nothing."""
    from kvaliteta import vrata
    now = int(now or time.time())
    tokens = [t for t in tokens or () if t.get("id")]
    if not tokens or not polja_ima(tokens):
        return 0
    lose = {}
    for t in tokens:
        c = iz_jupitera(t)
        p = presudi({**c, "jup_ts": now}, now) if c else None
        if p and p.ishod == NEZDRAV:
            lose[t["id"]] = p.kod
    con = vrata.connect(path)
    try:
        con.executescript(SCHEMA_JAVNO)
        bio = dict(con.execute("SELECT mint, n FROM zdravlje_javno"))
        con.execute("DELETE FROM zdravlje_javno")
        con.executemany("INSERT INTO zdravlje_javno VALUES (?,?,?,?)",
                        [(m, k, (bio.get(m) or 0) + 1, now) for m, k in lose.items()])
        con.commit()
    finally:
        con.close()
    return len(lose)


def javno_skriveni(mints):
    """The tokens among these the public lists leave out: found unhealthy by the collector's pass, or twice in a row on
    the public list's own answer. Never raises."""
    out = nezdravi(mints)
    try:
        from kvaliteta import vrata
        con = vrata._ro()
        if con is not None:
            try:
                out |= {m for (m,) in con.execute("SELECT mint FROM zdravlje_javno WHERE n >= ? AND ts > ?",
                                                  (JAVNO_N, int(time.time() - 3 * D)))} & set(mints)
            finally:
                con.close()
    except Exception:  # noqa: BLE001 - no table yet
        pass
    return out
