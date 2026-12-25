"""Health rule (23.12., vlasnik: "Ne zelim takve tokene prikazane. Samo one provjerene i filtrirane ... koji su zdravi"):
ONE rule that says whether a token looks healthy, looks staged, or was not checked yet. It is asked AFTER the
quality gate (kvaliteta/vrata.py: does it trade, is its value real, is it a meme) and answers what that gate cannot see:
WHO trades and WHO holds.

    p = presudi(facts, now)        # facts: iz_jupitera(token) joined with iz_rugchecka(report)
    p.ishod                        # ZDRAV | NEZDRAV | NEPROVJEREN
    p.kod                          # None | one of KODOVI
    p.znakovi                      # the facts seen, for the words of the token page (recenice())

A young token looks unhealthy when at least one of these is true:
  jednaki      most of the largest wallets hold almost the same amount (RugCheck's top holders, pools removed)
  bez_kupaca   Jupiter counts almost none of its buying as ordinary buyers' (organic share of the buys under
               PRAG["organski_udio"] AND a low organic score; the share alone is not enough: GOAT, BOME and MEW are
               that low too)
  povezani     RugCheck itself reports "High holder correlation", on a report that lists enough holders (for dead tokens
               it says so of two or three wallets, which means nothing)
  u_rukama     a few wallets hold nearly everything (the first hours of a staged launch, before the supply is spread)
  malo_trgovaca AND po_vlasniku   a few wallets make a large number of the trades, and the value is huge for so few
               holders. These two do not depend on Jupiter's organic fields or on equal balances, the two facts that are
               cheap to disguise. Only ONE of them: not healthy either, the token waits (NEPROVJEREN with that reason)
A token with none of these waits too when few of its buys are ordinary buyers' (malo_kupaca), the score is low and the
value per holder is not small: what a staged token looks like after varied balances and a few dollars of organic buying.
(One more fact, "worth a lot in the first hour after bonding", was weighed and left out: we do not hold the first
hour of a token the collector meets later, and it would cost candle requests.)
"namjesteno" is said with the equal wallets, or when bez_kupaca / malo_trgovaca comes with another fact; otherwise the
code names just the fact. No word here says "scam": we say what we saw.
Measured 23.12. on 646 tokens of one evening (249 of them young): it takes 26 of 26 staged ones and wrongly 4 of 117
healthy ones (PRECIOUS, popferret, SPY, ANTx; the two waiting facts add none). Nothing here says how prices move later.

Not checked yet: one of the two sources has not answered, its facts are too old, or the token is too young for either to
mean anything. Such a token is never called healthy.

Tokens younger than PRAG["mlad_d"] are judged by all of it. Older coins with thin trading look the same to Jupiter (Ban,
swarms, WOLF, BLACKCOIN ...), so for them one fact never counts, and none is asked for: an old coin looks unhealthy only
when no ordinary buyer trades it AND either most of the largest wallets hold the same amount (at once), or real money
trades it and it has one of malo_trgovaca / po_vlasniku (three readings in a row, from the first one on); _star(). A coin
Jupiter has verified is never judged that way: its score alone falls to zero on a quiet evening (ARX, 24.12.). Otherwise
the quality gate alone decides. Measured 23.12. on 1,819 old tokens: of those that pass the gate it takes CTM, VICPAY and
COIN; on 24.12. none of 115 old coins had the equal wallets.
The age counts from the day the token left the bonding curve, without one from its first pool, and only without both from
the oldest date we hold (rodjenje()): minted long ago and opened for trading last month is a month old.
A token found unhealthy while young stays judged by the whole rule however old it gets.

korak() adds the hysteresis: a healthy token leaves only after several bad readings in a row (a staged one with equal
wallets at once), an unhealthy one returns only after hours of good ones.

Thresholds live HERE and nowhere else and never appear in a text a user reads. Nothing in this file uses the network:
veliki/provjera.py (the midcap collector's pass, the single writer) fills the table `zdravlje` of midcap.db; the readers
below open it read-only. Until BOTH sources have really been read for most of the young members (radi()), only tokens
already found unhealthy are hidden and the unchecked ones stay, so an outage at the first start empties no list.

Since 25.12. (vlasnik: "Njih treba kompletno izbaciti sa stranice. Na njima ne kupujemo, ne učimo ništa.") the demo and
the shadow book read the rule too: a token found unhealthy (NEZDRAV) is not bought by any demo account and opens no
shadow (ulaz(), odbijen()), its old rows stay in the databases but nothing is learned from them (bez_sql(),
nezdravi_svi()), and its public pages are closed (ui/zatvoreno.py). A RESULT that proves a strategy leaves out only the
entries made when the token was already found unhealthy (bez_sql_ulaz(), nezdrav_od()): a verdict that came after the
loss never removes the loss. An unchecked token is still bought; the entry carries a mark (oznaka()). Exits of open
positions never ask this file. The owner's own real buy gets a warning he may confirm (ui/pravitrade). Only collecting
does not read it.
"""
import collections
import json
import os
import sqlite3
import time

PRAG = {
    "mlad_d": 60.0,            # older tokens are not judged by this rule
    "min_h": 6.0,              # younger than this: neither source has seen enough
    "organski_udio": 0.001,    # organic share of the 24 h buys (with a low score); flat from 0.0001 to 0.001, worse above
    "organska_ocjena": 50.0,   # the score up to which that share counts; flat from 0 to 50 in the sample
    "star_ocjena": 10.0,       # the same for an older coin: staged ones have none at all
    "star_vol": 25000.0,       # an older coin that trades less than this in a day: no organic buying proves nothing
    "jednaki_n": 12,           # that many of the top holders within jednaki_tol of each other
    "jednaki_tol": 0.02,
    "u_rukama_pct": 80.0,      # the ten largest wallets hold this share of the supply
    "povezani_min": 10,        # RugCheck's correlation flag counts only when it lists at least this many holders
    "po_vlasniku": 3000.0,     # market value per holder (at 2,500 it would take MEOWI and FINE)
    "malo_kupaca": 0.01,       # organic share under this, with a score up to organska_ocjena ...
    "malo_kupaca_vl": 1000.0,  # ... at least this much value per holder ...
    "malo_kupaca_mc": 1e6,     # ... and a token worth at least this: it waits
    "malo_trg_n": 15,          # this few traders in the hour ...
    "malo_trg_tx": 200,        # ... behind this many trades
    "jup_max_h": 48.0,         # Jupiter's facts older than this no longer count
    "rc_max_d": 7.0,           # RugCheck's facts older than this no longer count
    "prvi_udio": 0.7,          # the rule starts hiding unchecked tokens once this share of the young members was read
    "prvi_h": 24.0,            # ... or after this long with both sources answering
    "prvi_rc_h": 14.0,         # "RugCheck still answers": a young member's report this fresh (each is due after 12 h)
    "lose_n": 3,               # a healthy token is hidden after this many bad readings in a row
    "dobro_h": 6.0,            # an unhealthy one returns after this many hours of good ones
    "postojan_usd": 5000.0,    # "steady trading": at least this much traded in each of the last three hours
    "mnogo_trgovaca": 500,     # "many different wallets trade it" (24 h)
}
D, H = 86400, 3600

ZDRAV, NEZDRAV, NEPROVJEREN = "zdrav", "nezdrav", "neprovjeren"
NAMJESTENO, BEZ_KUPACA, U_RUKAMA, NEPROVJERENO = "namjesteno", "bez_kupaca", "u_rukama", "neprovjereno"
POVEZANI, MALO_TRG, PO_VLASNIKU, MALO_KUPACA = "povezani", "malo_trgovaca", "po_vlasniku", "malo_kupaca"
KODOVI = (NAMJESTENO, BEZ_KUPACA, POVEZANI, U_RUKAMA, MALO_TRG, PO_VLASNIKU, MALO_KUPACA, NEPROVJERENO)
# the reason in words (hr, en); no numbers, no thresholds
RAZLOG = {
    NAMJESTENO: ("Trgovanje izgleda namješteno.", "The trading looks staged."),
    BEZ_KUPACA: ("Gotovo da nema kupnji običnih kupaca.", "There is almost no buying by ordinary buyers."),
    POVEZANI: ("Najveći vlasnici izgledaju povezano.", "The largest holders look connected."),
    MALO_TRG: ("Velik broj tradeova radi samo nekoliko novčanika.", "Only a few wallets make a large number of the trades."),
    PO_VLASNIKU: ("Vrijednost je neobično velika za tako malo vlasnika.", "The value is unusually large for so few holders."),
    MALO_KUPACA: ("Malo kupnji dolazi od običnih kupaca.", "Little of the buying comes from ordinary buyers."),
    U_RUKAMA: ("Gotovo sve tokene drži nekoliko novčanika.", "A few wallets hold almost all of the tokens."),
    NEPROVJERENO: ("Token još nije provjeren.", "The token has not been checked yet."),
}
# one short sentence per fact seen, the strongest first
ZNAK = collections.OrderedDict((
    ("jednaki", ("Mnogo velikih novčanika drži gotovo jednak iznos.",
                 "Many of the largest wallets hold almost the same amount.")),
    ("bez_kupaca", RAZLOG[BEZ_KUPACA]),
    ("malo_trgovaca", RAZLOG[MALO_TRG]),
    ("povezani", RAZLOG[POVEZANI]),
    ("u_rukama", RAZLOG[U_RUKAMA]),
    ("po_vlasniku", RAZLOG[PO_VLASNIKU]),
    ("malo_kupaca", RAZLOG[MALO_KUPACA]),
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
    grad, bazen = _iso(t.get("graduatedAt")), _iso((t.get("firstPool") or {}).get("createdAt"))
    return {"ocjena": _f(t.get("organicScore")), "udio": (_f(s24.get("buyOrganicVolume")) or 0.0) / kup if kup > 0 else None,
            "vol24": kup + (_f(s24.get("sellVolume")) or 0.0), "trg24": s24.get("numTraders"),
            "trg1": s1.get("numTraders"), "tx1": (s1.get("numBuys") or 0) + (s1.get("numSells") or 0),
            "vlasnici": t.get("holderCount"), "vrh": _f((t.get("audit") or {}).get("topHoldersPercentage")),
            "mcap": _f(t.get("mcap")) or _f(t.get("fdv")), "liq": _f(t.get("liquidity")),
            "cijena": _f(t.get("usdPrice")), "potvrden": bool(t.get("isVerified")), "grad": grad,
            "bazen": bazen, "rodjen": rodjenje(grad, bazen, _iso(t.get("createdAt")))}


def rodjenje(grad, bazen, *datumi):
    """When a token's age starts: the day it left the bonding curve, else the day its first pool opened (both as
    Jupiter gives them), else the oldest date we hold. The mint date alone is worth nothing: a token can be minted for
    almost no money and left lying until it is "old"."""
    return grad or bazen or min((x for x in datumi if x), default=None)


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
    """{"jednaki": n, "drzi_n": wallets listed without the pools, "korelacija": bool} of a full RugCheck report; None for
    a missing or half-made one. No address is kept."""
    if not isinstance(rc, dict) or not rc.get("topHolders") or not rc.get("markets"):
        return None
    pool = {a for a, v in (rc.get("knownAccounts") or {}).items() if (v or {}).get("type") != "CREATOR"}
    pool |= {m.get("pubkey") for m in rc.get("markets") or ()}
    iz = [_f(h.get("uiAmount")) for h in rc["topHolders"] if h.get("owner") not in pool and h.get("address") not in pool]
    return {"jednaki": najvise_jednakih(iz), "drzi_n": sum(1 for x in iz if x and x > 0),
            "korelacija": any((r.get("name") or "").lower() == "high holder correlation" for r in rc.get("risks") or ())}


# ---------- the rule -----------------------------------------------------------------------------------------------------

def mlad(rodjen, now):
    """True for a token the whole rule judges: young, or of unknown age."""
    return not rodjen or now - rodjen <= PRAG["mlad_d"] * D


def _malo_trg(c):
    return (c.get("tx1") or 0) >= PRAG["malo_trg_tx"] and (c.get("trg1") or 0) <= PRAG["malo_trg_n"]


def _po_vlasniku(c):
    return bool(c.get("vlasnici")) and (c.get("mcap") or 0) / c["vlasnici"] >= PRAG["po_vlasniku"]


def _bez_kupaca(c, ocjena):
    return c["ocjena"] <= ocjena and c.get("udio") is not None and c["udio"] < PRAG["organski_udio"]


def _malo_kupaca(c):
    return (c["ocjena"] <= PRAG["organska_ocjena"] and c.get("udio") is not None and c["udio"] < PRAG["malo_kupaca"]
            and bool(c.get("vlasnici")) and (c.get("mcap") or 0) >= PRAG["malo_kupaca_mc"]
            and c["mcap"] / c["vlasnici"] >= PRAG["malo_kupaca_vl"])


def _star(c, jup, rc):
    """The verdict of an older coin: healthy unless two facts agree (see the top of the file)."""
    if c.get("potvrden"):
        return Presuda(ZDRAV, None, ())
    if jup and rc and c["jednaki"] >= PRAG["jednaki_n"] and _bez_kupaca(c, PRAG["organska_ocjena"]):
        return Presuda(NEZDRAV, NAMJESTENO, ("jednaki", "bez_kupaca"))
    if jup and (c.get("vol24") or 0) >= PRAG["star_vol"] and _bez_kupaca(c, PRAG["star_ocjena"]):
        zn = ("bez_kupaca",) + (("malo_trgovaca",) if _malo_trg(c) else ()) + (("po_vlasniku",) if _po_vlasniku(c) else ())
        if len(zn) > 1:
            return Presuda(NEZDRAV, NAMJESTENO, zn)
    return Presuda(ZDRAV, None, ())


def presudi(c, now=None, uvijek=False):
    """The verdict of one reading. c: the joined facts plus jup_ts / rc_ts (when each was read). uvijek: the whole rule
    whatever its age (a token found unhealthy while young). Never raises on missing fields."""
    now = now or time.time()
    c = c or {}
    rod = c.get("rodjen")
    jup = bool(c.get("jup_ts")) and now - c["jup_ts"] <= PRAG["jup_max_h"] * H and c.get("ocjena") is not None
    rc = bool(c.get("rc_ts")) and now - c["rc_ts"] <= PRAG["rc_max_d"] * D and c.get("jednaki") is not None
    if not uvijek and not mlad(rod, now):
        return _star(c, jup, rc)
    zn = []
    if rc and c["jednaki"] >= PRAG["jednaki_n"]:
        zn.append("jednaki")
    if rc and c.get("korelacija") and (c.get("drzi_n") or 0) >= PRAG["povezani_min"]:
        zn.append("povezani")
    if jup:
        if _bez_kupaca(c, PRAG["organska_ocjena"]):
            zn.append("bez_kupaca")
        if (c.get("vrh") or 0) >= PRAG["u_rukama_pct"]:
            zn.append("u_rukama")
        if _malo_trg(c):
            zn.append("malo_trgovaca")
        if _po_vlasniku(c):
            zn.append("po_vlasniku")
    zn = tuple(k for k in ZNAK if k in zn)
    if len(zn) == 1 and zn[0] in (MALO_TRG, PO_VLASNIKU):   # one of the two alone: not called unhealthy, never healthy
        return Presuda(NEPROVJEREN, zn[0], zn)
    if zn:
        kod = (NAMJESTENO if "jednaki" in zn or (len(zn) > 1 and ("bez_kupaca" in zn or "malo_trgovaca" in zn)) else
               next(k for k in (BEZ_KUPACA, POVEZANI, U_RUKAMA) if k in zn))
        return Presuda(NEZDRAV, kod, zn)
    if jup and _malo_kupaca(c):
        return Presuda(NEPROVJEREN, MALO_KUPACA, ("malo_kupaca",))
    if not jup or not rc or (rod and now - rod < PRAG["min_h"] * H):
        return Presuda(NEPROVJEREN, NEPROVJERENO, ())
    return Presuda(ZDRAV, None, ())


def korak(prije, c, now=None, novo=True):
    """The next stored state from the last one ({} at first): {"ishod", "kod", "znakovi", "od", "lose_n", "dobro_od"}.
    novo: a NEW Jupiter reading came with this step (only those count as readings in a row)."""
    now = int(now or time.time())
    prije = prije or {}
    bio, od = prije.get("ishod"), prije.get("od") or now
    # off the lists for something we SAW (unhealthy, or waiting with one fact): the same way back for both
    losbio = bio == NEZDRAV or bio == NEPROVJEREN and bool(prije.get("znakovi"))
    rod = (c or {}).get("rodjen")
    if not losbio and not mlad(rod, now):
        bio = ZDRAV                        # an older coin is on the lists until shown otherwise, so also the first time
    p = presudi(c, now, uvijek=bio == NEZDRAV and mlad(rod, od))   # found while young: the whole rule for good

    def st(ishod, kod, zn, od, lose=0, dobro=None):
        return {"ishod": ishod, "kod": kod, "znakovi": list(zn), "od": od, "lose_n": lose, "dobro_od": dobro}
    if p.znakovi and bio == ZDRAV and "jednaki" not in p.znakovi:
        n = int(prije.get("lose_n") or 0) + (1 if novo else 0)
        if n < PRAG["lose_n"]:
            return st(ZDRAV, None, (), od, n)
    if p.ishod == NEZDRAV:
        return st(NEZDRAV, p.kod, p.znakovi, od if bio == NEZDRAV else now)
    if losbio and not (bio == NEPROVJEREN and p.znakovi):
        dobro = prije.get("dobro_od")
        if p.ishod == ZDRAV:
            dobro = dobro or now
            if now - dobro >= PRAG["dobro_h"] * H:
                return st(ZDRAV, None, (), now)
        # not checked now (a source is down, old facts): what we last saw stays
        return st(bio, prije.get("kod"), prije.get("znakovi") or (), od, 0, dobro if p.ishod == ZDRAV else None)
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
    svjeze = now - (z.get("jup_ts") or 0) <= PRAG["jup_max_h"] * H   # nothing in the present tense from old facts
    if svjeze and (z.get("trg24") or 0) >= PRAG["mnogo_trgovaca"]:
        return "mnogo"
    if rodjen and now - rodjen >= 3 * D and (zadnji or 0) >= PRAG["postojan_usd"]:
        return "prezivio"
    return "slabi" if zadnji is not None else "prosao"


def postojan(sati):
    """Steady trading: the one fact with a measured link to staying alive (not to growth), measured on tokens in their
    first two days, so for the older ones on the list it is an order and never a promise."""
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


def redovi(con, mints=None, clanovi=False):
    """{mint: row as a dict, the facts (cinj) merged in} of the store; {} without it. clanovi: only the tokens the
    collector follows now (what a list needs). Never raises."""
    try:
        return _redovi(con, mints, clanovi)
    except sqlite3.Error:
        return {}


def _redovi(con, mints=None, clanovi=False):
    """redovi() that raises when the database cannot be read."""
    out = {}
    sql = f"SELECT {', '.join(STUPCI)} FROM zdravlje"
    if clanovi:
        rows = con.execute(sql + " WHERE mint IN (SELECT mint FROM tokens WHERE member=1)").fetchall()
    elif mints is None:
        rows = con.execute(sql).fetchall()
    else:
        ms, rows = [m for m in dict.fromkeys(mints) if m], []
        for i in range(0, len(ms), 500):
            part = ms[i:i + 500]
            rows += con.execute(sql + f" WHERE mint IN ({','.join('?' * len(part))})", part).fetchall()
    for r in rows:
        z = dict(zip(STUPCI, r))
        z["znakovi"] = _js(z["znakovi"], [])
        c = _js(z.pop("cinj"), {})
        out[z["mint"]] = {**c, **z}
    return out


def radi(con):
    """True once both sources have been read for most of the young members (oznaci_prvi()). Until then only the tokens
    already found unhealthy are hidden."""
    try:
        return con.execute("SELECT 1 FROM zdravlje_kv WHERE k='prvi'").fetchone() is not None
    except sqlite3.Error:
        return False


def oznaci_prvi(con, now):
    """Called by the writer after a Jupiter round and after each RugCheck report: from the first moment both have
    answered for PRAG["prvi_udio"] of the young members, the unchecked ones are hidden too. Never taken back. A few
    tokens a source does not know cannot hold it up for good: PRAG["prvi_h"] after both first answered it is on too, if
    both still answer then."""
    kv = dict(con.execute("SELECT k, v FROM zdravlje_kv"))
    if "prvi" in kv or "jupiter" not in kv:
        return
    mladi = [z for z in redovi(con, clanovi=True).values() if mlad(z.get("rodjen"), now)]
    rc = max((z.get("rc_ts") or 0 for z in mladi), default=0)
    if rc and "oba" not in kv:
        kv["oba"] = int(now)
        con.execute("INSERT OR REPLACE INTO zdravlje_kv VALUES ('oba', ?)", (int(now),))
    dugo = (rc and now - kv["oba"] >= PRAG["prvi_h"] * H and now - rc <= PRAG["prvi_rc_h"] * H
            and now - kv["jupiter"] <= 2 * H)
    if dugo or sum(1 for z in mladi if z["ishod"] == NEZDRAV or z.get("jup_ts") and z.get("rc_ts")) >= PRAG["prvi_udio"] * len(mladi):
        con.execute("INSERT OR REPLACE INTO zdravlje_kv VALUES ('prvi', ?)", (int(now),))


def kod_za(z, rodjen, now=None, clan=True, puno=True):
    """The code that keeps a token off the lists, None when it may be shown. z: its row or None. A member without a row
    is "not checked" while it is young; any other token without a row was never looked at. puno: radi(); before it only
    an unhealthy token has a code."""
    if not puno:
        return z["kod"] if z and z["ishod"] == NEZDRAV else None
    if z:
        if z["ishod"] == ZDRAV:
            return None
        return z["kod"] or NEPROVJERENO
    return NEPROVJERENO if not clan or mlad(rodjen, now or time.time()) else None


def _ro(path, timeout=5):
    try:
        from veliki import midcap
        return midcap.ro(path, timeout)
    except Exception:  # noqa: BLE001
        return None


def stanje(mint, path=None):
    """The stored row of one token, or None (never looked at, or the rule has not run). A young member the collector
    took in a minute ago has no row yet: the lists hide it as unchecked, so its page must say the same. Never raises."""
    con = _ro(path)
    if con is None:
        return None
    try:
        z = redovi(con, [mint]).get(mint)
        if z and z["ishod"] == NEZDRAV:
            return z
        if not radi(con):
            return None
        r = None if z else con.execute("SELECT created_ts FROM tokens WHERE mint=? AND member=1", (mint,)).fetchone()
        return {"ishod": NEPROVJEREN, "kod": NEPROVJERENO, "znakovi": []} if r and mlad(r[0], time.time()) else z
    except sqlite3.Error:
        return None
    finally:
        con.close()


def smije_stvaran(mint, pool_ms=None, now=None, path=None):
    """May a page say that this token's trading looks real? Not for one that looks staged or was not checked, nor for
    a young one nobody looked at. pool_ms: when its pool was made (DexScreener, ms). True while the rule has not run."""
    con = _ro(path)
    if con is None:
        return True
    try:
        z = redovi(con, [mint]).get(mint)
        if not radi(con):
            return not z or z["ishod"] != NEZDRAV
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
        return {m for m, z in redovi(con, mints).items() if z["ishod"] == NEZDRAV}
    finally:
        con.close()


ULAZ_S = 0.3   # an entry waits this long at most for a midcap.db being written (the exits run in the same loops)
ODBIJEN = "token ne prolazi provjeru zdravlja (trgovanje ili vlasnici izgledaju namješteno)"


def ulaz(mint, path=None):
    """(why, mark) of a demo or shadow ENTRY in one read by primary key (25.12.). why: the reason this token is not
    bought (Croatian), or None; only a token found unhealthy has one, an unchecked one or an unreadable midcap.db has
    not. mark: what the entry carries (league.db trades.zdravlje): "zdrav" / "nezdrav", else "neprovjeren" (no row, not
    judged yet, or the store cannot be read). Waits ULAZ_S at most. Never raises. Exits never ask it."""
    con = _ro(path, ULAZ_S)
    if con is None:
        return None, NEPROVJEREN
    try:
        r = con.execute("SELECT ishod FROM zdravlje WHERE mint=?", (mint,)).fetchone()
    except sqlite3.Error:
        r = None
    finally:
        con.close()
    mark = (r[0] if r else None) or NEPROVJEREN
    return (ODBIJEN if mark == NEZDRAV else None), mark


def odbijen(mint, path=None):
    """The one question before a demo or shadow ENTRY: why this token is not bought, or None (ulaz())."""
    return ulaz(mint, path)[0]


def oznaka(mint, path=None):
    """The mark an entry carries (ulaz()). Data only."""
    return ulaz(mint, path)[1]


_SVI = {}          # path -> (read at, {mint: the time it was found unhealthy})
SVI_S = 60


def _svi(path=None, now=None, timeout=None):
    """({mint: od} of every token found unhealthy, True when it was really read within SVI_S). A store that cannot be
    read now gives the last answer and False, and is asked again next time; no file or no table is an answer (nobody).
    timeout: how long to wait for a writer; default 5 s for the first read of a process, ULAZ_S after it."""
    now = now or time.time()
    try:
        from veliki import midcap
        key = path or midcap.db_path()
    except Exception:  # noqa: BLE001
        return {}, False
    t, got = _SVI.get(key, (None, {}))
    if t is not None and 0 <= now - t < SVI_S:
        return got, True
    con = _ro(key, timeout if timeout is not None else 5 if t is None else ULAZ_S)
    if con is None:
        return got, t is None and (not os.path.exists(key) or not os.path.getsize(key))
    try:
        got = {m: od for m, od in con.execute("SELECT mint, od FROM zdravlje WHERE ishod=?", (NEZDRAV,)) if m}
    except sqlite3.OperationalError as e:
        return ({}, True) if "no such table" in str(e) else (got, False)
    except sqlite3.Error:
        return got, False
    finally:
        con.close()
    _SVI[key] = (now, got)
    return got, True


def nezdravi_svi(path=None, now=None):
    """Every token found unhealthy, as a frozenset, read at most once per SVI_S in a process: for the readers that go
    over many rows (learning, lists). Empty without the store. Never raises."""
    return frozenset(_svi(path, now)[0])


def _popis(ms):
    return ",".join("'" + m + "'" for m in ms)


def bez_sql(stupac="token", path=None):
    """" AND <stupac> NOT IN (...)" with every unhealthy token, "" when there is none: appended to the WHERE of a query
    that LEARNS (weights, exits, arms) or fills a list. The rows stay in the database and count again if the token turns
    healthy. Never for a result that has to prove a strategy: bez_sql_ulaz()."""
    ms = sorted(m for m in nezdravi_svi(path) if m.isalnum())
    return f" AND COALESCE({stupac}, '') NOT IN ({_popis(ms)})" if ms else ""


def bez_sql_ulaz(stupac="token", vrijeme="opened_ts", path=None):
    """The same for a RESULT that proves a strategy (the gates of real money, the demo's EV): leaves out only the trades
    entered when the token was ALREADY found unhealthy. A trade on a token flagged later stays, a loss above all: real
    money would have bought it too, and dropping it afterwards would make a losing strategy look good."""
    od = {m: int(t) for m, t in _svi(path)[0].items() if t is not None and m.isalnum()}
    if not od:
        return ""
    ms = sorted(od)
    kad = " ".join(f"WHEN '{m}' THEN {od[m]}" for m in ms)
    return f" AND (COALESCE({stupac}, '') NOT IN ({_popis(ms)}) OR {vrijeme} < CASE {stupac} {kad} END)"


def nezdrav_od(path=None, timeout=None):
    """{mint: the time it was found unhealthy} for the same question over rows in memory: an entry at `ts` is left out
    when ts >= nezdrav_od().get(mint, INF). timeout: as in _svi()."""
    return {m: t for m, t in _svi(path, timeout=timeout)[0].items() if t is not None}


INF = float("inf")


def bez(rows, key=lambda r: r["token"], path=None):
    """The rows of a list without the tokens found unhealthy (25.12.: they are on no list of the site). Never raises."""
    lose = nezdravi_svi(path)
    return [r for r in rows if key(r) not in lose] if lose else list(rows)


def skriveni(mints, path=None, now=None, nepoznati=True):
    """{mint: code} of the tokens among these that no list may show: they fail the quality gate, look unhealthy, or
    were not checked yet. The one question for the lists that also hold tokens the collector does not follow (calls,
    wallet buys, similar tokens). Before radi() only the unhealthy ones. nepoznati=False: a token nobody follows and
    nobody has asked about yet gets no code (a list whose tokens the collector is never told of). Never raises."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    con = _ro(path) if ms else None
    if con is None:
        return {}
    try:
        return skriveni_iz(con, ms, now, nepoznati, redovi(con, ms))
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def skriveni_iz(con, mints, now=None, nepoznati=True, zs=None):
    """skriveni() on an open connection. It RAISES when the database cannot be read, for a caller that must not take "no
    answer" for "nothing against it" (upozorenja/izvori.smiju_van)."""
    ms = [m for m in dict.fromkeys(mints or ()) if m]
    now, out = now or time.time(), {}
    zs = _redovi(con, ms) if zs is None else zs
    if not radi(con):
        return {m: z["kod"] for m, z in zs.items() if z["ishod"] == NEZDRAV}
    if ms:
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
            if not nepoznati and not z and not mem and not kod:
                continue
            if z and not mem and z["ishod"] == ZDRAV and mlad(z.get("rodjen"), now) and now - (z.get("jup_ts") or 0) > PRAG["jup_max_h"] * H:
                z = None                   # a young token nobody has read lately: its old verdict no longer counts
            k = (kod if mem or kod else (z or {}).get("vrata_kod")) or kod_za(z, rod, now, mem)
            if k:
                out[m] = k
    return out


# ---------- the public top list (ui/coins.py): the same rule on the answer that list already downloads ---------------------
# Jupiter's verified list carries the rule's Jupiter facts, not the holders' balances. Kept in kvaliteta.db (single writer
# ui/coins.refresh): how many downloads in a row a token looked unhealthy; it is off the list from the second one on.
JAVNO_N = 2
SCHEMA_JAVNO = "CREATE TABLE IF NOT EXISTS zdravlje_javno (mint TEXT PRIMARY KEY, kod TEXT, n INTEGER, ts INTEGER);"


def spremi_javno(tokens, now=None, path=None):
    """Judge the verified list's tokens from the response the caller holds. Returns how many look unhealthy now;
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


def javno_svi(timeout=None):
    """(every token whose PUBLIC pages are closed, was the store really read): 25.12., ui/zatvoreno.py; the same set as
    javno_skriveni() for any mints. Never raises."""
    svi, ok = _svi(timeout=timeout)
    out = frozenset(svi)
    try:
        from kvaliteta import vrata
        con = vrata._ro()
        if con is not None:
            try:
                out |= {m for (m,) in con.execute("SELECT mint FROM zdravlje_javno WHERE n >= ? AND ts > ?",
                                                  (JAVNO_N, int(time.time() - 3 * D)))}
            finally:
                con.close()
    except Exception:  # noqa: BLE001 - no table yet
        pass
    return frozenset(out), ok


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
