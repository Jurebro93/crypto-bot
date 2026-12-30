"""Obavijesti (the notification centre, 25.12.2026.): what the sources found (upozorenja/izvori.py) becomes at most a few
short rows a day, and the page and the bell read them.

Writer (the step "centar" of upozorenja.tick, every 10 minutes, league.db's only writer thread):
    pripremi(con, now, rok)   without the lock: asks every source whose stamp changed, decides, returns the list of small
                              writes. [] = nothing to write, league.db is never locked (the usual pass)
    upisi(con, plan)          under the lock the tick holds
  One event is one row for good (UNIQUE (user, kljuc)): shown, or recorded with istek=0 when it must not be shown. That
  covers the silent first run of every source (upoz_kv centar_sjeme), an event told too late, one merged into a row that
  is already there and one over the day's limit. A restart therefore repeats nothing.
  A merged event changes the text of the row but not its id: the bell does not ring again. A row about an opinion that no
  longer holds is changed or taken off the page, never left to say the opposite.

Readers (ui/centar.py): broj, lista, postavke; the four forms: vidio, procitaj, procitaj_sve, postavi.
"""
import collections
import datetime as dt
import json
import sqlite3
import sys
import time
import zoneinfo

from upozorenja import izvori, store

H, D = 3600, 86400
TZ = zoneinfo.ZoneInfo("Europe/Zagreb")
KATEGORIJE = ("influenceri", "veliki", "trziste", "moji", "nalazi", "novo")
TRAJE = {"trziste": 3 * D, "veliki": 3 * D, "influenceri": 7 * D, "moji": 7 * D, "nalazi": 14 * D, "novo": 14 * D}
STROP = {"btc": 2, "zak": 1, "kit": 2, "poziv": 2, "promjena": 1, "nalaz": 1, "novo": 1, "nov": 1, "poziv_moj": 3, "token": 3}
STROP_SVI, STROP_MOJI = 6, 5          # a day: the rows for everyone (without "nov", which few see), one user's own rows
KASNO = D                             # an event older than this when we learn of it is recorded, not shown
SPAJA = {"novo": 2 * D}               # events of one group join the row that is at most this old (else a day)
BEZ_REDA_S = 2 * D                    # a user who never opened the page: only rows younger than this count as new
BROJ_KES_S = 60
SJEME = "centar_sjeme"
NIZ = "centar_nalaz_inf"
_ZIG = {}                             # source -> the stamp of its last finished reading (memory only)
_BROJ = {}                            # lower-case user -> (monotonic, count)
_LOG = {}                             # source -> monotonic time of its last error line
_OD = {"ime": None}                   # the source the next pass starts with, when the last one ran out of time before it
PROM_ISTO = 8 * D                     # the source repeats one change of mind for a week: the same direction again is not news
# a follower's own row about a call replaces the shared one with the same key (upoz_vijest v; arguments: user, now)
BEZ_DVOJNIKA = ("(v.user != '' OR NOT EXISTS (SELECT 1 FROM upoz_vijest m WHERE m.user=? AND m.kljuc=v.kljuc AND m.istek > ?))")


def dan(ts):
    return dt.datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")


# ---------- the writer ---------------------------------------------------------------------------------------------------

def _spoji(red, k):
    """How a row (dict with n, hr, en, data) reads after one more event of its group: the changed fields, or None when the
    event adds nothing to it."""
    v, n, d = k["vrsta"], red["n"] + 1, red["data"]
    if v == "btc":
        return {"hr": k["hr"], "en": k["en"], "data": k["data"], "n": n} if k["data"]["x"] >= d.get("x", 0) else None
    if v == "kit":
        hr, en = izvori.kit_tekst(red, k)
        return {"n": n, "hr": hr, "en": en, "data": k["data"]}
    if v == "zak":
        g = k["data"]["lean"] == "up"
        return {"n": n, "data": k["data"], "hr": f"Naš zaključak za Bitcoin promijenio se više puta unutar jednog dana: sada više "
                f"znakova pokazuje prema {'gore' if g else 'dolje'}.",
                "en": f"Our Bitcoin conclusion changed more than once within a day: more signs now point {'up' if g else 'down'}."}
    if v == "poziv":
        s = k["data"]["sym"]
        return {"n": n, "hr": f"{n} influencera unutar jednog dana {izvori.oblik(n, 'spomenuo je', 'spomenula su', 'spomenulo je')} {s}.",
                "en": f"{n} influencers mentioned {s} within one day."}
    if v == "poziv_moj":
        s = k["data"]["sym"]
        return {"n": n, "hr": f"Više influencera koje pratiš objavilo je poziv za {s}.",
                "en": f"Several influencers you follow posted a call on {s}."}
    if v == "promjena":
        (tko,), stari = k["data"]["tko"], d["tko"]
        return _promjena_red([x for x in stari if x[:2] != tko[:2]] + [tko])
    if v == "novo":
        jos = n - 1
        e = k["data"]["n_en"]
        return {"n": n, "data": k["data"], "hr": f"Novo u aplikaciji: {k['data']['n_hr']} i još {jos} "
                f"{izvori.oblik(jos, 'novost', 'novosti', 'novosti')}.",
                "en": f"New in the app: {e} and {jos} more." if e else "New in the app."}
    return None


def _promjena_red(tko):
    hr, en, href = izvori.promjena_tekst(tko)
    return {"n": len(tko), "hr": hr, "en": en, "href": href, "data": {"tko": tko}}


def _svi_izvori(con, now, rok):
    """[(name, answer, stamp)] of the sources that changed since their last finished reading, and whether time was enough
    for all of them; the next pass goes on where this one stopped, so a slow source cannot keep the later ones waiting for
    good. A source that fails or reads past the deadline says so once an hour and stops nobody else."""
    import upozorenja
    uz = upozorenja.nacin() != "off"
    imena, out = list(izvori.IZVORI), []
    od, _OD["ime"] = imena.index(_OD["ime"]) if _OD["ime"] in imena else 0, None
    izvori._ROK["t"] = None if rok is None else rok - 0.2
    for ime in imena[od:]:
        zig_fn, fn = izvori.IZVORI[ime]
        if ime in izvori.SAMO_UZ_UPOZORENJA and not uz:
            continue
        if rok is not None and time.monotonic() > rok - 0.3:
            _OD["ime"] = ime
            return out, False
        try:
            zig = zig_fn() if zig_fn else None
            if zig_fn and (zig is None or _ZIG.get(ime) == zig):
                continue
            r = fn(now, con) if ime in ("pozivi", "tokeni") else fn(now, store.kv_get(con, NIZ)) if ime == "nalaz_inf" else fn(now)
        except Exception as e:  # noqa: BLE001
            if time.monotonic() - _LOG.get(ime, -H) >= H:
                _LOG[ime] = time.monotonic()
                print(f"obavijesti: izvor {ime}: {type(e).__name__}", file=sys.stderr, flush=True)
            continue
        if r is not None:
            out.append((ime, r, zig))
    return out, True


# 28.12.: the sources of rows written before they carried them themselves (data "iz")
STARI_IZVORI = {"btc": ("binance", "bybit", "okx", "coinbase"), "zak": ("binance",), "nal:korel": ("okx", "binance", "llama"), "nal:odb": ("binance",)}


def _ugaseni(con, now):
    """The visible rows that stand on a source switched off for notifications (makrosit/izvori): off the page, never deleted."""
    from makrosit import izvori as IZ
    out = []
    for i, vrsta, kljuc, data in con.execute("SELECT id, vrsta, kljuc, data FROM upoz_vijest WHERE istek > ? AND vrsta IN ('btc', 'zak', 'nalaz')",
                                             (now,)).fetchall():
        iz = json.loads(data or "{}").get("iz") or STARI_IZVORI.get(vrsta) or STARI_IZVORI.get(":".join(kljuc.split(":")[:2]))
        if iz and not IZ.smije(iz, "obavijesti"):
            out.append(("kraj", i, now))
    return out


def _povuceni(con, now):
    """28.12.: a row about Bitcoin from before this day (it carries no "iz") says what drove the price, "mostly from real buying". We no longer claim that, so it does not stay
    for its three days: off the page with the first pass, never deleted. A move that is still fresh comes back in today's words."""
    return [("kraj", i, now) for i, data in con.execute("SELECT id, data FROM upoz_vijest WHERE istek > ? AND vrsta='btc'", (now,)).fetchall()
            if not json.loads(data or "{}").get("iz")]


def pripremi(con, now, rok=None):
    """(plan, did every source get its turn). plan: [("novi", row) | ("spoji", id, fields) | ("kraj", id, istek) | ("kv", k, v)]."""
    ugaseni = _ugaseni(con, now) + _povuceni(con, now)
    nadeno, cijelo = _svi_izvori(con, now, rok)
    izvori._ROK["t"] = None
    if not nadeno:
        return ugaseni, cijelo
    sjeme = store.kv_get(con, SJEME, {}) or {}
    danas = dan(now)
    broj = collections.Counter()
    for user, vrsta, n in con.execute("SELECT user, vrsta, COUNT(*) FROM upoz_vijest WHERE dan = ? AND istek > 0 "
                                      "GROUP BY user, vrsta", (danas,)):
        broj[user.lower(), vrsta] = n
    plan, novi_redovi, novo_sjeme = list(ugaseni), {}, dict(sjeme)
    for ime, r, zig in nadeno:
        prvi, ceka = ime not in sjeme, bool(r.get("ceka"))
        odgodeno = False
        poslano = set()                                # the keys handled in this pass
        if "stoji" in r:
            plan += _vise_ne_stoji(con, r["stoji"], now, novi_redovi, broj)
        for k in sorted(r["kand"], key=lambda k: k["ts"]) if ime != "kit" else r["kand"]:
            user = k["user"]
            kljuc = (user.lower(), k["kljuc"])
            if kljuc in poslano or con.execute("SELECT 1 FROM upoz_vijest WHERE user=? AND kljuc=?",
                                               (user, k["kljuc"])).fetchone():
                continue
            if k["vrsta"] == "zak":
                z = con.execute("SELECT data FROM upoz_vijest WHERE vrsta='zak' ORDER BY id DESC LIMIT 1").fetchone()
                if z and json.loads(z[0]).get("lean") == k["data"]["lean"] or not prvi and now - k["ts"] > D:
                    continue
            if k["vrsta"] == "promjena" and _isti_smjer(con, k, now):
                continue
            red = {**{x: k[x] for x in ("kat", "vrsta", "user", "kljuc", "skupina", "hr", "en", "href", "data")},
                   "ts": now, "dan": danas, "n": 1, "istek": 0}
            tiho = (prvi and ime != "novo") or now - k["ts"] > KASNO
            if not tiho and k["skupina"]:
                star = novi_redovi.get((user.lower(), k["skupina"])) or _skupina(con, user, k, now)
                if star and not any(p[0] == "kraj" and p[1] == star.get("id") for p in plan):
                    f = _spoji(star, k)
                    if f:
                        star.update(f)
                        if star.get("id"):
                            plan = [p for p in plan if not (p[0] == "spoji" and p[1] == star["id"])]
                            plan.append(("spoji", star["id"], star))
                            novi_redovi[(user.lower(), k["skupina"])] = star
                    tiho = True
            if not tiho:
                u = user.lower()
                ukupno = sum(n for (x, v), n in broj.items() if x == u and v != "nov")
                if broj[u, k["vrsta"]] >= STROP[k["vrsta"]] or k["vrsta"] != "nov" and ukupno >= (STROP_MOJI if u else STROP_SVI):
                    if k["vrsta"] in ("nalaz", "zak"):    # rare and said once for good, or our own view: it waits for tomorrow
                        odgodeno = True
                        if k["vrsta"] == "zak":           # and yesterday's row no longer says the opposite
                            plan += [("kraj", i, now) for i, in con.execute(
                                "SELECT id FROM upoz_vijest WHERE user='' AND istek > ? AND vrsta='zak'", (now,))]
                        continue
                else:
                    red["istek"] = now + TRAJE[k["kat"]]
                    broj[u, k["vrsta"]] += 1
                    if k["skupina"]:
                        novi_redovi[(u, k["skupina"])] = red
            poslano.add(kljuc)
            plan.append(("novi", red))
        for pre, zivi in (r.get("zivi") or {}).items():    # a finding that no longer passes leaves the page quietly
            plan += [("kraj", i, now) for i, kl in con.execute("SELECT id, kljuc FROM upoz_vijest WHERE user='' AND istek > ? AND "
                                                          "vrsta IN ('nalaz', 'zak')", (now,)) if kl.startswith(pre) and kl not in zivi]
        if "niz" in r and r["niz"] != store.kv_get(con, NIZ):
            plan.append(("kv", NIZ, r["niz"]))
        if prvi and not ceka:
            novo_sjeme[ime] = now
        if zig is not None and not odgodeno and not plan:
            _ZIG[ime] = zig                            # with something to write the source is read once more next time
    if novo_sjeme != sjeme:
        plan.append(("kv", SJEME, novo_sjeme))
    return plan, cijelo


def _isti_smjer(con, k, now):
    """Was this change of mind (the same person, coin and direction) recorded in the last days? Any post of his after it
    comes with a new id."""
    osoba, smjer, _objava = k["kljuc"].rsplit(":", 2)
    r = con.execute("SELECT kljuc FROM upoz_vijest WHERE user='' AND kljuc >= ? AND kljuc < ? AND ts > ? ORDER BY id DESC LIMIT 1",
                    (osoba + ":", osoba + ";", now - PROM_ISTO)).fetchone()
    return bool(r) and r[0].rsplit(":", 2)[1] == smjer


def _vise_ne_stoji(con, stoji, now, novi_redovi, broj):
    """The visible rows about changed minds without the people who have turned back since: rewritten, or off the page when
    nobody is left. A rewritten row of the last day is handed on, so that a later change joins it."""
    plan = []
    for i, ts, n, hr, en, data, href in con.execute("SELECT id, ts, n, hr, en, data, href FROM upoz_vijest WHERE user='' AND istek > ? "
                                                    "AND vrsta='promjena' ORDER BY id", (now,)).fetchall():
        d = json.loads(data)
        tko = [x for x in d["tko"] if tuple(x) in stoji]
        if not tko:
            plan.append(("kraj", i, 0))                # 0: it does not use up the day either
            if dan(ts) == dan(now):
                broj["", "promjena"] -= 1
        elif tko != d["tko"]:
            red = {"id": i, "n": n, "hr": hr, "en": en, "data": d, "href": href, **_promjena_red(tko)}
            plan.append(("spoji", i, red))
            if ts > now - D:
                novi_redovi["", "prom"] = red
    return plan


def _skupina(con, user, k, now):
    """The visible row of the candidate's group it may join, as a dict, or None."""
    r = con.execute("SELECT id, n, hr, en, data, href FROM upoz_vijest WHERE user=? AND istek > ? AND skupina=? AND vrsta=? AND "
                    "ts > ? ORDER BY id DESC LIMIT 1", (user, now, k["skupina"], k["vrsta"], now - SPAJA.get(k["vrsta"], D))).fetchone()
    return dict(id=r[0], n=r[1], hr=r[2], en=r[3], data=json.loads(r[4] or "{}"), href=r[5]) if r else None


def upisi(con, plan):
    """Write the plan. Returns how many new rows a user can see."""
    n = 0
    for p in plan:
        if p[0] == "novi":
            r = p[1]
            c = con.execute("INSERT INTO upoz_vijest (ts, dan, kat, vrsta, user, kljuc, skupina, n, hr, en, href, data, istek) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                            (r["ts"], r["dan"], r["kat"], r["vrsta"], r["user"], r["kljuc"], r["skupina"], r["n"], r["hr"], r["en"],
                             r["href"], json.dumps(r["data"], ensure_ascii=False), r["istek"]))
            n += c.rowcount if r["istek"] else 0
        elif p[0] == "spoji":
            r = p[2]
            con.execute("UPDATE upoz_vijest SET n=?, hr=?, en=?, href=?, data=? WHERE id=?",
                        (r["n"], r["hr"], r["en"], r["href"], json.dumps(r["data"], ensure_ascii=False), p[1]))
        elif p[0] == "kraj":
            con.execute("UPDATE upoz_vijest SET istek=? WHERE id=?", (p[2], p[1]))
        else:
            store.kv_put(con, p[1], p[2])
    if n:
        print(f"obavijesti: {n} novih", flush=True)
    return n


# ---------- the readers and the forms ---------------------------------------------------------------------------------------

def _moje(user):
    """May this login see the rows about the wallet list and the category "my tokens"?"""
    import upozorenja
    return upozorenja.smije(user)


def postavke(con, user):
    """The categories this user turned off."""
    return {k for k, on in con.execute("SELECT kat, ukljuceno FROM upoz_postavke WHERE user=?", (user,)) if not on}


def _stanje(con, user, now):
    """(vidio_do, procitano_do); without a row the ids of what is older than BEZ_REDA_S."""
    r = con.execute("SELECT vidio_do, procitano_do FROM upoz_vidio WHERE user=?", (user,)).fetchone()
    if r:
        return r[0] or 0, r[1] or 0
    z = con.execute("SELECT MAX(id) FROM upoz_vijest WHERE user IN ('', ?) AND istek > ? AND ts <= ?",
                    (user, now, now - BEZ_REDA_S)).fetchone()[0] or 0
    return z, z


def broj(user, now=None):
    """How many rows came since the user last opened the page (at most 10 = "9+"), or None when league.db cannot say."""
    now = int(time.time() if now is None else now)
    k = user.lower()
    hit = _BROJ.get(k)
    if hit and time.monotonic() - hit[0] < BROJ_KES_S:
        return hit[1]
    con = store.ro()
    if con is None:
        return 0
    try:
        if not store.has(con, "upoz_postavke"):
            return 0
        off, (od, _p) = postavke(con, user), _stanje(con, user, now)
        redovi = con.execute(f"SELECT kat, vrsta FROM upoz_vijest v WHERE user IN ('', ?) AND istek > ? AND id > ? AND {BEZ_DVOJNIKA}",
                             (user, now, od, user, now)).fetchall()
        nov = any(v == "nov" for _k, v in redovi) and _moje(user)
        n = min(10, sum(1 for kat, v in redovi if kat not in off and (v != "nov" or nov)))
    except sqlite3.Error:
        return None
    finally:
        con.close()
    if len(_BROJ) > 2000:
        _BROJ.clear()
    _BROJ[k] = (time.monotonic(), n)
    return n


STR = 30


def lista(user, kat=None, prije=None, now=None):
    """{"redovi": [row], "jos": id for the next page or None, "off": {category}, "moje": bool, "novih": bool}. kat None = every
    category that is on. Newest first; a row: id, ts, kat, vrsta, hr, en, href, novo (not read yet)."""
    now = int(time.time() if now is None else now)
    out = {"redovi": [], "jos": None, "off": set(), "moje": _moje(user), "do": 0}
    con = store.ro()
    if con is None:
        return out
    try:
        if not store.has(con, "upoz_postavke"):
            return out
        out["off"] = postavke(con, user)
        _v, od = _stanje(con, user, now)
        kats = [kat] if kat else [k for k in KATEGORIJE if k not in out["off"]]
        rows = con.execute(
            "SELECT id, ts, kat, vrsta, hr, en, href, EXISTS (SELECT 1 FROM upoz_procitano p WHERE p.user=? AND p.vijest=v.id) "
            f"FROM upoz_vijest v WHERE user IN ('', ?) AND istek > ? AND id < ? AND kat IN ({','.join('?' * len(kats))}) "
            + ("" if out["moje"] else "AND vrsta != 'nov' ") + f"AND {BEZ_DVOJNIKA} ORDER BY id DESC LIMIT ?",
            (user, user, now, prije or 1 << 62, *kats, user, now, STR + 1)).fetchall()
    finally:
        con.close()
    out["redovi"] = [dict(id=r[0], ts=r[1], kat=r[2], vrsta=r[3], hr=r[4], en=r[5], href=r[6], novo=r[0] > od and not r[7])
                     for r in rows[:STR]]
    out["jos"] = rows[STR - 1][0] if len(rows) > STR else None
    out["do"] = rows[0][0] if rows else 0
    return out


def _pisi(user, fn):
    """One short write of a form: wait at most 2 s for the lock. False when the database stayed busy."""
    con = sqlite3.connect(store.db_path(), timeout=2)
    try:
        store.ensure(con)
        con.execute("BEGIN IMMEDIATE")
        fn(con)
        con.commit()
    except sqlite3.OperationalError:
        return False
    finally:
        con.close()
    _BROJ.pop(user.lower(), None)
    return True


def _do(con, user, i, now, citano=False):
    """Move the user's marks up to id i (never past the newest row, never back)."""
    i = min(int(i), con.execute("SELECT COALESCE(MAX(id), 0) FROM upoz_vijest").fetchone()[0])
    v, p = _stanje(con, user, now)
    con.execute("INSERT OR REPLACE INTO upoz_vidio (user, vidio_do, procitano_do, ts) VALUES (?,?,?,?)",
                (user, max(v, i), max(p, i) if citano else p, now))


def vidio(user, i, now=None):
    now = int(time.time() if now is None else now)
    return _pisi(user, lambda con: _do(con, user, i, now))


def procitaj_sve(user, i, now=None):
    now = int(time.time() if now is None else now)
    return _pisi(user, lambda con: _do(con, user, i, now, citano=True))


def procitaj(user, i):
    """One row the user opened; only a row meant for him or for everyone."""
    return _pisi(user, lambda con: con.execute("INSERT OR IGNORE INTO upoz_procitano SELECT ?, id FROM upoz_vijest WHERE id=? "
                                               "AND user IN ('', ?)", (user, int(i), user)))


def postavi(user, kat, ukljuceno, now=None):
    if kat not in KATEGORIJE:
        return False
    now = int(time.time() if now is None else now)
    return _pisi(user, lambda con: con.execute("INSERT OR REPLACE INTO upoz_postavke VALUES (?,?,?,?)",
                                               (user, kat, 1 if ukljuceno else 0, now)))
