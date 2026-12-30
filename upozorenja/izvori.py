"""Obavijesti, the sources (25.12.2026., vlasnik: "Kad se nešto novo dogodi u aplikaciji, da se to pošalje u obavijest").

One function per source; each only READS what another part of the bot already stored (read-only connections, no network,
no AI) and answers None while it has nothing to say yet, or

    {"kand": [candidates], "zivi": {key prefix: set of keys that still hold}}     ("zivi" only for the findings)

A candidate is one finished event: {vrsta, kat, user ('' = everyone), kljuc (once for good), skupina (events of one group
are merged), ts (when it happened), hr, en (one plain sentence each), href, data (facts for merging)}. What is shown, merged,
capped or hidden is decided in upozorenja/centar.py, never here.

IZVORI names every source with its stamp: one cheap read whose answer changes when the source has something new. The same
stamp as in the last pass = the source is not read at all. None = no stamp: a small indexed read every pass.

Never in a sentence: an address, one of the numbers below, a formula, advice.
"""
import datetime as dt
import json
import os
import re
import sqlite3
import time

H, D = 3600, 86400
BTC_PCT = 0.04                                        # a sudden move from this size
BTC_NAGLO_H = 6                                       # a move that took longer is not called sudden
BTC_SVJEZE = 6 * H                                    # and its extreme at most this long ago
KIT_USD = {"BTC": 20e6, "ETH": 20e6, "SOL": 10e6}     # a large position
KIT_RAZMAK = 13 * H                                   # two readings of one account further apart are not compared
NOCI = 3                                              # a finding must pass this many nightly runs in a row
MIN_PRATITELJA = 100_000                              # a macro account counts from here, or with enough scored calls
MINT = re.compile(r"[1-9A-HJ-NP-Za-km-z]{32,44}")
HANDLE = re.compile(r"[A-Za-z0-9_]{1,15}")
MJ = {"BTC": ("Bitcoin", "Bitcoinu", "Bitcoina"), "ETH": ("Ethereum", "Ethereumu", "Ethereuma"),
      "SOL": ("Solanu", "Solani", "Solane")}
IME_EN = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana"}
_MOC = {"t": 0.0, "v": frozenset()}
_ROK = {"t": None}                                    # until when (monotonic) a read may run; centar.py sets it for each pass


def _ro(path):
    """Read-only, never waiting long: a busy database or a read past the pass's deadline raises, and the source is asked
    again later."""
    if not path or not os.path.exists(path) or not os.path.getsize(path):
        return None
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.3)
    if _ROK["t"] is not None:
        con.set_progress_handler(lambda: 1 if time.monotonic() > (_ROK["t"] or float("inf")) else 0, 2000)
    return con


def _jedan(sql, args, path):
    con = _ro(path)
    if con is None:
        return None
    try:
        r = con.execute(sql, args).fetchone()
        return r[0] if r else None
    finally:
        con.close()


def _ms():
    from makrosit import collect
    return collect.DB


def _mi():
    from makroinf import store
    return store.db_path()


def _kol():
    from kol import store
    return store.DB


def _snap(src, n, mjesto="obavijesti"):
    """The newest n good rows of a source of makro_sit.db: [(ts, data)], newest first; 28.12.: as this place may read them, none when one of
    them may not be read."""
    from makrosit import izvori
    con = _ro(_ms())
    if con is None:
        return []
    try:
        rows = con.execute("SELECT ts, data FROM snap WHERE src=? AND ok=1 ORDER BY ts DESC LIMIT ?", (src, n)).fetchall()
    finally:
        con.close()
    rows = [(t, izvori.procisti(src, json.loads(d), mjesto)) for t, d in rows]
    return rows if all(d for _t, d in rows) else []


def _izv():
    from makrosit import izvori
    return izvori


def _objave(vrsta):
    from ui import xsvjeze
    return xsvjeze, (_mi if vrsta == "makro" else _kol)()


def _objave_stizu(vrsta, now):
    """Do new posts from X arrive and get processed (ui/xsvjeze, the same answer the pages give)? While they do not, a source
    made of posts answers None: it says nothing, is asked again, and its first run stays silent once they arrive."""
    x, p = _objave(vrsta)
    s = x.stanje(vrsta, now, p)
    return not (s["staro"] or s["neobradeno"])


def _iz_objava(vrsta, now, ts):
    """When a finding made of posts happened: ts, but while no new posts arrive never later than the newest one it could
    use. The nightly run repeats old posts then, so three nights in a row prove nothing and the finding is no news."""
    x, p = _objave(vrsta)
    s = x.stanje(vrsta, now, p)
    zadnja = s["objava"] if s["staro"] else s.get("obradeno") if s["neobradeno"] else None
    return min(ts, zadnja) if zadnja else ts


def snap_zig(src):
    return lambda: _jedan("SELECT ts FROM snap WHERE src=? AND ok=1 ORDER BY ts DESC LIMIT 1", (src,), _ms())


def oblik(n, jedan, par, vise):
    """The Croatian form of a noun after a number: 1 sat, 3 sata, 5 sati."""
    from raspon import recenice
    return jedan if recenice._jedan(n) else par if recenice._par(n) else vise


def simbol(s):
    """A ticker fit for a sentence, or None: letters, digits and a few signs, never a link or an address."""
    s = re.sub(r"\s+", " ", str(s or "")).strip().lstrip("$")
    return s if re.fullmatch(r"[\w][\w\-+&!? ]{0,13}", s) and re.search(r"[^\W\d_]", s) else None


# 25.12.: where a notification about the macro data leads: the view inside the app; its rows carry the same anchors as the
# public page and open by themselves (ui/trzisteapp.JS)
MAKRO = "/trziste?v=makro"


def kand(vrsta, kat, kljuc, skupina, ts, hr, en, href, user="", **data):
    return {"vrsta": vrsta, "kat": kat, "kljuc": kljuc, "skupina": skupina, "ts": int(ts), "hr": hr, "en": en,
            "href": href, "user": user, "data": data}


# ---------- Bitcoin and the market --------------------------------------------------------------------------------------

# {g}: where the bets are counted, " na jednoj velikoj burzi" while one exchange speaks for all of them
UZROK = {("leverage", 1): (", a s njim su{g} rasle i oklade s posuđenim novcem", ", and bets with borrowed money{g} grew with it"),
         ("leverage", -1): (", a{g} bilo je sve više oklada s posuđenim novcem", ", while there were more and more bets with borrowed money{g}"),
         ("closing", 1): (", dok su se{g} zatvarale oklade s posuđenim novcem", ", while bets with borrowed money{g} were being closed"),
         ("flat", 1): (", a oklade s posuđenim novcem{g} jedva su se promijenile", ", while bets with borrowed money{g} hardly changed"),
         ("usual", 1): (", a oklade s posuđenim novcem{g} mijenjale su se kao i inače", ", while bets with borrowed money{g} changed as they usually do")}
UZROK.update({(k, -1): UZROK[k, 1] for k in ("closing", "flat", "usual")})
JEDNA = (" na jednoj velikoj burzi", " on one large exchange")


def btc(now):
    """A sudden move and what the bets with borrowed money did during it (makrosit/btcminuta). The key has the hour of the extreme and the cause, not the
    start: the start shifts from hour to hour."""
    from makrosit import btcminuta as B
    rows = _snap("btcminuta", 1)
    if not rows:
        return None
    d = rows[0][1]
    mv, kind = d.get("mv"), B.scale(d)[1]            # as the card reads it: a report of the code before 28.12. meant something else by the same names
    if not mv or abs(mv["pct"]) < BTC_PCT or now - (mv["t1"] + H) > BTC_SVJEZE:
        return {"kand": []}
    zn, sati = 1 if mv["sign"] > 0 else -1, max(1, round((mv["t1"] - mv["t0"]) / H) + 1)
    x = round(100 * abs(mv["pct"]), 1)
    gdje = JEDNA if (d.get("scope") or "one") == "one" else ("", "")            # the bets are counted on one exchange until the others have enough days (makrosit/oklade.points)
    zhr, zen = (x.format(g=g) for x, g in zip(UZROK.get((kind, zn), ("", "")), gdje))
    broj, naglo = f"{x:g}", sati <= BTC_NAGLO_H
    vraceno = mv.get("kept") is not None and mv["kept"] < 0.5
    if vraceno:                                                   # beside the price it speaks of, never after the bets
        zhr, zen = " (više od pola već se vratilo)" + zhr, " (more than half is already undone)" + zen
    hr = (f"Bitcoin je {'naglo ' if naglo else ''}{'porastao' if zn > 0 else 'pao'} {broj.replace('.', ',')}\u00a0% u {sati} "
          f"{oblik(sati, 'sat', 'sata', 'sati')}{zhr}.")
    en = (f"Bitcoin {('jumped' if zn > 0 else 'dropped') if naglo else 'rose' if zn > 0 else 'fell'} {broj}% in {sati} "
          f"hour{'' if sati == 1 else 's'}{zen}.")
    s = "up" if zn > 0 else "down"
    return {"kand": [kand("btc", "trziste", f"btc:{s}:{int(mv['t1'])}:{kind}:{x}{':v' if vraceno else ''}", f"btc:{s}", mv["t1"] + H, hr, en,
                          "/pregled", x=x, iz=list(_izv().od("btcminuta", d)))]}


def zak_zig():
    return _jedan("SELECT MAX(ts) FROM zk", (), _ms())


def _bez_smjera():
    """29.12.: the new look (ui/ekran.py) says nowhere where the price goes, until our own record has earned it. So no notice may say it either, and one that still stands is
    taken off (an empty "zivi")."""
    from ui import ekran
    return ekran.nacin() == "svi"


def zak(now):
    """Our Bitcoin conclusion. The candidate is the current direction, said clearly (sure enough, or twice in a row);
    centar.py drops it while the direction is the one it already knows. Nothing in the new look (_bez_smjera)."""
    if _bez_smjera():
        return {"kand": [], "zivi": {"zak:": ()}}
    con = _ro(_ms())
    if con is None:
        return None
    try:
        rows = con.execute("SELECT ts, lean, data FROM zk ORDER BY ts DESC LIMIT 2").fetchall()
    finally:
        con.close()
    from makrosit import izvori
    rows = [r for r in rows if izvori.smije(izvori.od("zakljucak", json.loads(r[2] or "{}")), "obavijesti")]
    if not rows or rows[0][1] not in ("up", "down"):
        return None if not rows else {"kand": [], "ceka": True}
    ts, lean, data = rows[0]
    if json.loads(data or "{}").get("sure") != "medium" and not (len(rows) > 1 and rows[1][1] == lean):
        return {"kand": [], "ceka": True}
    g = lean == "up"
    return {"kand": [kand("zak", "trziste", f"zak:{int(ts)}", "zak", ts,
                          f"Naš zaključak za Bitcoin se promijenio: sada više znakova pokazuje prema {'gore' if g else 'dolje'}.",
                          f"Our Bitcoin conclusion changed: more signs now point {'up' if g else 'down'}.", "/pregled", lean=lean,
                          iz=list(izvori.od("zakljucak", json.loads(data or "{}"))))]}


# ---------- big players -------------------------------------------------------------------------------------------------

STRANA = {True: ("long", "rast", "rise"), False: ("short", "pad", "fall")}
RACUN = ("Jedan od najvećih računa" + JEDNA[0], "One of the largest accounts" + JEDNA[1])      # 28.12.: the app does not name the exchange


def kit_zig():
    from makrosit import kitovi
    return _jedan("SELECT v FROM kv WHERE k=?", (kitovi.VELIKE_KV,), _ms())


def _mil(usd):
    n = max(1, round(usd / 1e6))
    return n, f"{n} {oblik(n, 'milijun', 'milijuna', 'milijuna')} dolara"


def kit(now):
    """Large positions opened, closed or turned around between two readings of the SAME account (makrosit/kitovi.velike).
    An account that was not read in one of them says nothing about that time."""
    v = kit_zig()
    snimke = json.loads(v) if v else []
    if not snimke:
        return None
    if len(snimke) < 2:
        return {"kand": []}
    out, zadnja = [], snimke[-1]
    poz = [{(a, c): u for a, c, u in s["poz"]} for s in snimke]
    for a in zadnja["acc"]:
        i = next((i for i in range(len(snimke) - 2, -1, -1) if a in snimke[i]["acc"]), None)
        if i is None or zadnja["ts"] - snimke[i]["ts"] > KIT_RAZMAK:
            continue
        for c, prag in KIT_USD.items():
            b, s = poz[i].get((a, c), 0), poz[-1].get((a, c), 0)
            u_hr, u_en = MJ[c], IME_EN[c]
            if abs(s) >= prag and abs(b) < prag / 4:
                n, m = _mil(abs(s))
                st, r_hr, r_en = STRANA[s > 0]
                if b * s > 0:                          # it had a smaller one on the same side
                    sto = "raste"
                    hr = f"{RACUN[0]} jako je povećao {st} na {u_hr[0]}, sada na oko {m}, znači kladi se na {r_hr}."
                    en = f"{RACUN[1]} greatly increased its {u_en} {st} to about ${n} million, a bet on a {r_en}."
                else:
                    sto = "otvara"
                    hr = f"{RACUN[0]} otvorio je {st} na {u_hr[0]} od oko {m}, znači kladi se na {r_hr}."
                    en = f"{RACUN[1]} opened a {u_en} {st} of about ${n} million, a bet on a {r_en}."
            elif abs(s) >= prag and b * s < 0:
                n, m = _mil(abs(s))
                sto, st, (_x, pr_hr, pr_en) = "okreće", STRANA[s > 0][0], STRANA[s < 0]
                hr = (f"{RACUN[0]} promijenio je stranu na {u_hr[1]}: prije se kladio na {pr_hr}, a sada "
                      f"drži {st} od oko {m}.")
                en = (f"{RACUN[1]} switched sides on {u_en}: it was betting on a {pr_en} and now "
                      f"holds a {st} of about ${n} million.")
            elif abs(b) >= prag and not s:
                n, m = _mil(abs(b))
                sto, (st, r_hr, r_en) = "zatvara", STRANA[b > 0]
                hr = f"{RACUN[0]} zatvorio je {st} na {u_hr[0]} od oko {m}, znači više se ne kladi na {r_hr}."
                en = f"{RACUN[1]} closed its {u_en} {st} of about ${n} million, so it no longer bets on a {r_en}."
            else:
                continue
            out.append(kand("kit", "veliki", f"kit:{a}:{c}:{int(zadnja['ts'])}", f"kit:{a}:{c}", zadnja["ts"], hr, en,
                            MAKRO + "#kitovi", coin=c, m=n, sto=sto, st=st))
    return {"kand": sorted(out, key=lambda k: -k["data"]["m"])}


def kit_tekst(star, k):
    """(hr, en) of a row after one more change of the same account on the same coin within a day: how it stands now."""
    d, a = k["data"], RACUN[0]
    c, b, (_n, m) = MJ[d["coin"]][0], IME_EN[d["coin"]], _mil(d["m"] * 1e6)
    st, r_hr, r_en = STRANA[d["st"] == "long"]
    if d["sto"] == "zatvara":
        if star["n"] == 1 and star["data"].get("sto") == "otvara" and star["data"].get("st") == st:
            return (f"{a} otvorio je pa unutar jednog dana zatvorio {st} na {c} od oko {m}.",
                    f"{RACUN[1]} opened and within a day closed a {b} {st} of about ${d['m']} million.")
        return (f"{a} više je puta unutar jednog dana mijenjao okladu na {c}, a sada ju je zatvorio.",
                f"{RACUN[1]} changed its {b} bet several times within a day and has now closed it.")
    return (f"{a} više je puta unutar jednog dana mijenjao okladu na {c}, a sada drži {st} od oko {m}, znači kladi se na {r_hr}.",
            f"{RACUN[1]} changed its {b} bet several times within a day and now holds a {st} of about "
            f"${d['m']} million, a bet on a {r_en}.")


# ---------- influencers -------------------------------------------------------------------------------------------------

def najbolji():
    """Lower-case handles of the accounts whose calls measured best (the stored result of veliki/moc.py, kept an hour)."""
    if not _MOC["t"] or time.monotonic() - _MOC["t"] > H:
        from ui import kolprati
        top = kolprati.power_rows(wide=False)["top"]
        _MOC.update(t=time.monotonic(), v=frozenset(str(r.get("handle") or "").lstrip("@").lower() for r in top
                                                     if r.get("ranked") and (r.get("lo") or 0) > 0))
    return _MOC["v"]


def _pratitelji(con):
    """{lower-case handle: [(user, since)]} of the active follows (league.db)."""
    from league import copy
    from upozorenja import store
    out = {}
    if not store.has(con, "follows"):
        return out
    for user, kind, target, od in con.execute("SELECT user, kind, target, created FROM follows WHERE active=1 AND "
                                              "kind IN ('kol', 'ekipa')"):
        for h in (copy.members_of(target) if kind == "ekipa" else [target or ""]):
            if user and h:
                out.setdefault(h.lstrip("@").lower(), []).append((user, od or 0))
    return out


def smiju_van(mints):
    """The tokens among these a notification may name: only while the health rule works and says nothing against them
    (unhealthy, not looked at yet or no database = no). A busy or unreadable database raises: the source is read again later.
    Everything is read in one short read transaction, so the answer cannot be half of one state."""
    from kvaliteta import zdravlje
    from veliki import midcap
    mints = list(mints)
    con = _ro(midcap.db_path()) if mints else None
    if con is None:
        return set()
    try:
        con.execute("BEGIN")
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='zdravlje_kv'").fetchone() is None or not zdravlje.radi(con):
            return set()
        return set(mints) - set(zdravlje.skriveni_iz(con, mints))
    finally:
        con.close()


def pozivi(now, lcon):
    """The first call of a token by a top measured influencer (for everyone) or by one the user follows (for him). Only
    posts of the last day, whenever they were read (25.12.: reading X can stop for days and bring old posts later)."""
    from kol import shillers
    if not _objave_stizu("influenceri", now):
        return None
    top, prate = najbolji(), _pratitelji(lcon)
    zanima = (top | set(prate))
    con = _ro(_kol())
    if con is None:
        return None
    try:
        rows = con.execute("SELECT handle, token, symbol, ts FROM calls WHERE ts >= ? AND kind = 'call' AND deleted_ts IS NULL "
                           "ORDER BY ts", (now - D,)).fetchall() if zanima else []
        nase = []
        for h, mint, sym, ts in rows:
            h, sym = (h or "").lstrip("@"), simbol(sym)
            if (h.lower() in zanima and HANDLE.fullmatch(h) and MINT.fullmatch(mint or "") and sym
                    and not shillers.is_shill(h) and con.execute("SELECT 1 FROM calls WHERE handle=? AND token=? AND ts<? "
                                                                 "LIMIT 1", (h, mint, ts)).fetchone() is None):
                nase.append((h, mint, sym, ts))
    finally:
        con.close()
    zdravi = smiju_van({r[1] for r in nase})
    out = []
    for h, mint, sym, ts in nase:
        if mint not in zdravi:
            continue
        kljuc, grupa, href = f"poz:{h.lower()}:{mint}", f"poz:{mint}", f"/token/{mint}"
        if h.lower() in top:
            out.append(kand("poziv", "influenceri", kljuc, grupa, ts,
                            f"@{h}, jedan od influencera s najboljim izmjerenim pozivima, spomenuo je {sym}.",
                            f"@{h}, one of the influencers with the best measured calls, mentioned {sym}.", href, sym=sym))
        # also of a top one: a follower gets his own row, and centar.py leaves the shared one with the same key out for him
        for user, od in prate.get(h.lower(), ()):
            if ts > od:
                out.append(kand("poziv_moj", "influenceri", kljuc, grupa, ts,
                                f"@{h}, influencer kojeg pratiš, objavio je poziv za {sym}.",
                                f"@{h}, an influencer you follow, posted a call on {sym}.", href, user=user, sym=sym))
    return {"kand": out}


def promjena_zig():
    return _jedan("SELECT MAX(ts) FROM mood_d WHERE day=(SELECT MAX(day) FROM mood_d)", (), _mi())


def promjene(now):
    """A macro influencer whose newest view points the other way than the one before (makroinf/mood.flips, which repeats a
    flip for a week with the newest post's id and drops it when he turns back). centar.py tells a direction once, and takes
    out of the visible row what is no longer in "stoji". It happened when he first said so (od_ts), not when he repeated it."""
    from kol import shillers
    from makroinf import rules
    if not _objave_stizu("makro", now):
        return None
    con = _ro(_mi())
    if con is None:
        return None
    try:
        r = con.execute("SELECT value FROM kv WHERE key='raspolozenje'").fetchone()
        if not r:
            return None
        out, stoji = [], set()
        for p in json.loads(r[0]).get("promjene") or []:
            h, zn = p["h"], rules.SIGN.get(p["sada"], 0)
            if p["asset"] not in MJ or not zn or not HANDLE.fullmatch(h) or shillers.is_shill(h):
                continue
            stoji.add((h, p["asset"], zn))
            s = con.execute("SELECT data FROM scores WHERE handle=?", (h,)).fetchone()
            f = con.execute("SELECT followers FROM accounts WHERE handle=?", (h,)).fetchone()
            ep = ((json.loads(s[0] or "{}") if s else {}).get("prediktivno") or {}).get("n_epizoda") or 0
            if ep < rules.LOCKED["min_episodes"] and ((f and f[0]) or 0) < MIN_PRATITELJA:
                continue
            hr, en, href = promjena_tekst([[h, p["asset"], zn]])
            out.append(kand("promjena", "influenceri", f"prom:{h.lower()}:{p['asset']}:{zn}:{p['sada_id']}", "prom", p.get("od_ts") or p["sada_ts"],
                            hr, en, href, tko=[[h, p["asset"], zn]]))
        return {"kand": out, "stoji": stoji}
    finally:
        con.close()


def promjena_tekst(tko):
    """(hr, en, link) of one row about [[handle, asset, +1 or -1 now]], each change with its coin and direction."""
    ljudi = list(dict.fromkeys(h for h, _a, _z in tko))
    s_hr, s_en = {1: "rast", -1: "pad"}, {1: "rise", -1: "fall"}
    if len(tko) == 1:
        h, a, z = tko[0]
        return (f"Influencer @{h} promijenio je mišljenje o {MJ[a][1]}: prije je očekivao {s_hr[-z]}, a sada {s_hr[z]}.",
                f"@{h} changed their mind on {IME_EN[a]}: from expecting a {s_en[-z]} to expecting a {s_en[z]}.", f"/kol-makro/{h}")
    if len(ljudi) == 1:
        hr, en = [f"{s_hr[z]} {MJ[a][2]}" for _h, a, z in tko], [f"{IME_EN[a]} to {s_en[z]}" for _h, a, z in tko]
        return (f"Influencer @{ljudi[0]} promijenio je mišljenje: sada očekuje {', '.join(hr[:-1])} i {hr[-1]}.",
                f"@{ljudi[0]} changed their mind and now expects {', '.join(en[:-1])} and {en[-1]}.", f"/kol-makro/{ljudi[0]}")
    n, jos = len(ljudi), len(tko) - 3
    hr = [f"@{h} {'' if i else 'sada očekuje '}{s_hr[z]} {MJ[a][2]}" for i, (h, a, z) in enumerate(tko[:3])]
    en = [f"@{h} {'' if i else 'now '}expects {IME_EN[a]} to {s_en[z]}" for i, (h, a, z) in enumerate(tko[:3])]
    if jos > 0:
        hr, en = ", ".join(hr) + f" i još {jos}", ", ".join(en) + f" and {jos} more"
    else:
        hr, en = ", ".join(hr[:-1]) + ", a " + hr[-1], ", ".join(en[:-1]) + " and " + en[-1]
    return (f"{n} influencera {oblik(n, 'promijenio je', 'promijenila su', 'promijenilo je')} mišljenje: {hr}.",
            f"{n} influencers changed their mind: {en}.", "/kol#makro")


# ---------- findings ----------------------------------------------------------------------------------------------------

# the series of makrosit/korelacije in everyday words; a pair with a series that is not here gives no notification
KOR_HR = {"inf": "kad su makro influenceri optimističniji", "inf_w": "kad su točniji makro influenceri optimističniji",
          "fng": "kad je na tržištu više pohlepe nego straha", "fund": "kad je naknada za oklade na rast Bitcoina viša",
          "oi": "kad raste broj otvorenih oklada na Bitcoin", "stable": "kad raste količina digitalnih dolara",
          "dxy": "kad dolar jača", "exvol": "kad se na velikim burzama više trguje",
          "memevol": "kad se na meme platformama više trguje"}
KOR_EN = {"inf": "when macro influencers are more optimistic", "inf_w": "when the more accurate macro influencers are more "
          "optimistic", "fng": "when the market shows more greed than fear", "fund": "when the fee for bets on a rise of Bitcoin is higher",
          "oi": "when open bets on Bitcoin grow", "stable": "when the amount of digital dollars grows",
          "dxy": "when the dollar gets stronger", "exvol": "when the big exchanges trade more",
          "memevol": "when the meme platforms trade more"}
KOR_UCINAK = {
    "btc0": ("Bitcoin isti dan češće {raste|pada}", "Bitcoin more often {rises|falls} the same day"),
    "btc_p3": ("Bitcoin je u 3 dana prije toga češće {rastao|padao}", "Bitcoin has more often {risen|fallen} in the 3 days before"),
    "btc_f3": ("Bitcoin u iduća 3 dana češće ide {jače|slabije}", "Bitcoin more often does {better|worse} over the next 3 days"),
    "sol_f3": ("Solana u iduća 3 dana češće ide {jače|slabije}", "Solana more often does {better|worse} over the next 3 days"),
    "tot0": ("cijelo kripto tržište isti dan češće {raste|pada}", "the whole crypto market more often {rises|falls} the same day"),
    "tot_f3": ("cijelo kripto tržište u iduća 3 dana češće ide {jače|slabije}",
               "the whole crypto market more often does {better|worse} over the next 3 days"),
    "exvol0": ("na velikim burzama češće se trguje {više|manje}", "the big exchanges more often trade {more|less}"),
    "memevol0": ("na meme platformama češće se trguje {više|manje}", "the meme platforms more often trade {more|less}"),
    "memevol_f3": ("na meme platformama idućih dana češće se trguje {više|manje}",
                   "the meme platforms more often trade {more|less} in the next days")}


def _smjer(t, sign):
    return re.sub(r"\{([^|}]*)\|([^}]*)\}", lambda m: m.group(1 if sign > 0 else 2), t)


def korel(now):
    """A link the nightly test marked as reliable, NOCI nights in a row with the same direction. About 60 pairs are tested
    each night, so one lucky night is expected and says nothing. In the new look not the ones with the days to come ("contra", ..._f3)."""
    rows = _snap("korel", NOCI)
    if len(rows) < NOCI:
        return None
    bez = _bez_smjera()
    noci = [{(c["key"], c["sign"]) for c in d.get("concl") or [] if not (bez and (c["key"] == "contra" or c["key"].endswith("_f3")))} for _t, d in rows]
    out = []
    for key, sign in sorted(set.intersection(*noci)):
        if key == "contra":
            hr = "nakon dana kad su makro influenceri bili najoptimističniji, " + _smjer(KOR_UCINAK["btc_f3"][0], sign)
            en = "after the days when macro influencers were most optimistic, " + _smjer(KOR_UCINAK["btc_f3"][1], sign)
        else:
            r, c = key.split("|")
            if r not in KOR_HR or c not in KOR_UCINAK:
                continue
            hr, en = (f"{w[r]}, {_smjer(KOR_UCINAK[c][i], sign)}" for i, w in enumerate((KOR_HR, KOR_EN)))
        ts = _iz_objava("makro", now, rows[0][0]) if key == "contra" or key.split("|")[0] in ("inf", "inf_w") else rows[0][0]
        out.append(kand("nalaz", "nalazi", f"nal:korel:{key}:{sign}", None, ts, f"Novi provjereni nalaz: {hr}.",
                        f"New checked finding: {en}.", MAKRO + "#g-kor", iz=_izv().od_veze(key, rows[0][1])))
    return {"kand": out, "zivi": {"nal:korel:": {f"nal:korel:{k}:{s}" for k, s in noci[0]}}}


# what a HIGHER value of the sign means (makrosit/odbijanje: "dd" is negative, so higher = a smaller fall)
ZNAK = {"fund": ("kad je naknada za oklade na rast viša", "when the fee for bets on a rise is higher"),       # 28.12.: a fee was read, nobody counted people
        "vol": ("kad se trguje više nego inače", "when trading is busier than usual"),
        "fng": ("kad je na tržištu manje straha", "when there is less fear in the market"),
        "dd": ("kad je pad manji", "when the fall is smaller"),
        "m2": ("kad količina novca u SAD-u brže raste", "when the amount of money in the US grows faster"),
        "inf": ("kad su makro influenceri optimističniji", "when macro influencers are more optimistic")}


def odbijanje(now):
    """A sign that passed the bounce test (older years, then newer ones that had no say in finding it), NOCI nights in a row. It says what comes after a fall, so nothing
    in the new look."""
    if _bez_smjera():
        return {"kand": [], "zivi": {"nal:odb:": ()}}
    rows = _snap("odbijanje", NOCI)
    if len(rows) < NOCI:
        return None
    noci = [{(c, f, 1 if v["rho"] > 0 else -1) for c, x in (d.get("coins") or {}).items() for f, v in (x.get("feats") or {}).items()
             if v.get("robust") and v.get("rho")} for _t, d in rows]
    out = [kand("nalaz", "nalazi", f"nal:odb:{c}:{f}:{z}", None,
                _iz_objava("makro", now, rows[0][0]) if f == "inf" else rows[0][0],
                f"Novi provjereni nalaz: nakon većeg pada {IME_HR[c]} se {'češće' if z > 0 else 'rjeđe'} odbije prema gore {ZNAK[f][0]}.",
                f"New checked finding: after a bigger fall {IME_EN[c]} bounces back {'more' if z > 0 else 'less'} often {ZNAK[f][1]}.",
                MAKRO + "#g-odb", iz=list(_izv().od("odbijanje", rows[0][1])))
           for c, f, z in sorted(set.intersection(*noci)) if f in ZNAK and c in IME_HR]
    return {"kand": out, "zivi": {"nal:odb:": {f"nal:odb:{c}:{f}:{z}" for c, f, z in noci[0]}}}


IME_HR = {"BTC": "Bitcoin", "ETH": "Ethereum"}


def nalazi_put():
    d = os.environ.get("DATA_DIR")
    return os.path.join(d, "nalazi.json") if d and os.path.isdir(d) else None


def nalazi_zig():
    p = nalazi_put()
    return os.path.getmtime(p) if p and os.path.exists(p) else None


def nalaz_inf(now, niz):
    """An influencer whose calls passed the exit test of research/nalazi.py (kol/tpsl.decide: chosen on the older calls,
    checked on the newer ones, after cost) in NOCI daily runs in a row. niz: the stored streaks {"ts", "n": {handle: runs}}
    or None; the answer carries the new ones under "niz". The first run ever counts what holds as old."""
    from kol import shillers
    zig = nalazi_zig()
    if zig is None:
        return None
    with open(nalazi_put(), encoding="utf-8") as f:
        inf = json.load(f).get("influenceri") or {}
    if "top" not in inf:
        return None
    ok = [r["handle"] for r in inf["top"] if r.get("ok") is True and HANDLE.fullmatch(r.get("handle") or "")
          and not shillers.is_shill(r["handle"])]
    if niz is None:
        n = {h: NOCI for h in ok}
    elif niz["ts"] == zig:
        n = niz["n"]
    else:
        n = {h: min(NOCI, niz["n"].get(h, 0) + 1) for h in ok}
    out = [kand("nalaz", "nalazi", f"nal:inf:{h.lower()}", None, _iz_objava("influenceri", now, zig),
                f"Novi provjereni nalaz: ulaz odmah nakon poziva influencera @{h} bio je u prosjeku u plusu nakon troškova, ali samo uz "
                f"unaprijed određeno pravilo kad se izlazi.",
                f"New checked finding: getting in right after the calls of @{h} was in profit on average after costs, but only with "
                f"an exit rule set in advance.", f"/kol/{h}") for h in ok if n.get(h, 0) >= NOCI]
    return {"kand": out, "zivi": {"nal:inf:": {f"nal:inf:{h.lower()}" for h in ok}}, "niz": {"ts": zig, "n": n}}


# ---------- my tokens and wallets (only while the token alerts are on) ----------------------------------------------------

LIKVIDNOST_I_NEZDRAVIH = False    # may the liquidity warning of a followed token still come once the token looks unhealthy?


def tokeni(now, con):
    """The stored alerts of the tokens each user follows, as one sentence. The rules stay the ones of /upozorenja."""
    from upozorenja import store
    if not store.has(con, "upoz_prati"):
        return {"kand": []}
    prate = {}
    for user, mint, sim, od in con.execute("SELECT user, mint, simbol, ts FROM upoz_prati WHERE active=1"):
        prate.setdefault(mint, []).append((user, sim, od))
    nadeno = []
    for mint, ljudi in prate.items():
        ras = con.execute("SELECT id, vrsta, ts FROM upoz_raspon WHERE mint=? AND ts>=? ORDER BY ts", (mint, now - D)).fetchall()
        lik = store.padovi(con, mint)
        if not ras and not (lik and lik[-1]["ts"] >= now - D):
            continue
        for user, sim, od in ljudi:
            nadeno += [(mint, user, sim, "ras", i, v, t) for i, v, t in ras if t > od]
            nadeno += [(mint, user, sim, "likv", r["id"], "likv", r["ts"]) for r in store.vidljivi(lik, od) if r["ts"] >= now - D]
    zdravi, out = smiju_van({x[0] for x in nadeno}), []
    for mint, user, sim, izvor, i, vrsta, ts in nadeno:
        sim = simbol(sim)
        if not sim or mint not in zdravi and not (izvor == "likv" and LIKVIDNOST_I_NEZDRAVIH):
            continue
        hr, en = {"povratak": (f"Cijena tokena {sim}, koji pratiš, vratila se među granice u kojima se obično kreće.",
                               f"The price of {sim}, which you follow, is back between the limits it usually moves in."),
                  "likv": (f"Iz tokena {sim}, koji pratiš, naglo je otišao velik dio novca za trgovanje, pa ga je teže prodati.",
                           f"A large part of the trading money left {sim}, which you follow, so it is harder to sell.")}.get(
            vrsta, (f"Cijena tokena {sim}, koji pratiš, sada se kreće između novih granica.",
                    f"The price of {sim}, which you follow, now moves between new limits."))
        out.append(kand("token", "moji", f"{izvor}:{i}", None, ts, hr, en, f"/token/{mint}", user=user))
    return {"kand": out}


def novcanici_zig():
    from upozorenja import store
    return _jedan("SELECT MAX(id) FROM signal_mjera", (), store.db_path())


def novcanici(now):
    """Two or more wallets of our list bought the same token for the first time within a day."""
    from upozorenja import novcanici as N
    nadeno = []
    for t in N.nedavne(now)["tokeni"]:
        kup = [k for k in t["kupnje"] if k[1] >= now - D]
        if len({k[0] for k in kup}) >= 2 and MINT.fullmatch(t["token"]) and simbol(t["simbol"]):
            nadeno.append((t["token"], simbol(t["simbol"]), max(k[1] for k in kup)))
    zdravi = smiju_van({x[0] for x in nadeno})
    return {"kand": [kand("nov", "moji", f"nov:{m}", None, ts, f"Dva ili više novčanika s našeg popisa unutar jednog dana kupila su {s}.",
                          f"Two or more wallets on our list bought {s} within one day.", f"/token/{m}")
                     for m, s, ts in nadeno if m in zdravi]}


# ---------- new in the app ------------------------------------------------------------------------------------------------

def novo_zig():
    from ui import novo
    return os.path.getmtime(novo.FILE)


def novo(now):
    """The entries of the newest date in share/novosti.json, at most two days old."""
    import zlib

    from ui import novo as N
    it = N.items()
    if not it:
        return None
    dan = max(str(x.get("datum") or "") for x in it)
    try:
        od = dt.datetime.fromisoformat(dan).replace(tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return None
    if now - od > 2 * D:
        return {"kand": []}
    out = []
    for x in [x for x in it if x.get("datum") == dan][::-1]:                         # the file has the newest first
        n, e = x["naslov"].strip().rstrip(".?!"), (x.get("naslov_en") or "").strip().rstrip(".?!")
        out.append(kand("novo", "novo", f"novo:{dan}:{zlib.crc32(n.encode()):08x}", f"novo:{dan}", now,
                        f"Novo u aplikaciji: {n}.", f"New in the app: {e}." if e else "New in the app.", "/novo", n_hr=n, n_en=e))
    return {"kand": out}


# name -> (stamp, reader). A reader gets now, and league.db's connection or its stored streaks where noted in centar.py
IZVORI = {"btc": (snap_zig("btcminuta"), btc), "zak": (zak_zig, zak), "kit": (kit_zig, kit), "pozivi": (None, pozivi),
          "promjene": (promjena_zig, promjene), "korel": (snap_zig("korel"), korel), "odbijanje": (snap_zig("odbijanje"), odbijanje),
          "nalaz_inf": (nalazi_zig, nalaz_inf), "novo": (novo_zig, novo), "tokeni": (None, tokeni),
          "novcanici": (novcanici_zig, novcanici)}
SAMO_UZ_UPOZORENJA = ("tokeni", "novcanici")
