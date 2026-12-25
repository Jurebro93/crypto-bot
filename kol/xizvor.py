"""One door for reading X through the tools on our Apify account (25.12.2026.; the old service was switched off on 19.12.).

SHIPPED OFF. The switch is "redoslijed" in kol/xizvor.json: [] = off, then nothing here is asked and every caller does
what it did before; ["xquik", "apidojo"] = on, the first one reads and the second one is the reserve while it is paused.
On the server the variable X_CITAC says the same without a new version: "xquik,apidojo" = on, "off" = off, not set = the
file. The owner switched it on on 25.12. (at most 1 $ a day and 30 $ a month). It never changes a limit.
With the switch on the old service is never asked again (kol/xprekid), and the
limits of this file (strop_dan_usd, strop_mjesec_usd) hold together with usage/xbudzet, whichever is lower.

  ukljuceno() / spremno(posao)    the switch; may this kind of reading run at all (no network)
  stoji(posao)                    True while no source may be asked now (kol/xprekid: the pauses, shared by all processes)
  search(upiti, posao, ...)       one paid run: Rezultat; raises Stoji / RuntimeError / Cap / BudgetExceeded, never an
                                  empty list for a failure
  citaj(con, racuni, ...)         a round over many accounts (influencers: kol/collect, macro: makroinf/fetch): queries
                                  of several accounts, several queries in a run, gaps remembered
  by_ids(ids)                     posts by id (only a source that knows it)

Cut runs: maxItems holds for the whole run and the newest posts come first, so a run that returned as many rows as we
asked for (or did not finish) may miss the OLDER posts of every query. The missing part of the window is kept in kv
'x_rupe' as [since, until, accounts] and asked first in the next round; the accounts are marked as read because their
newer part was read and the older one is on that list, so nothing is skipped and nothing is bought twice. A query that
brought no post in a cut run was not reached: its accounts stay due.

Silence: a tool that does not understand a query answers with 0 rows and "SUCCEEDED" (apidojo and since_time, measured
25.12.). So no big group of accounts is marked as read because of an empty answer: its queries are asked once more in a
run that also holds a control, a query for accounts whose posts we have just received. Only when the control brings a post
is the silence believed; the others stay due (_provjeri_tisinu). An empty query costs nothing, the control a few posts.
The upper time limit (until) of apidojo was NOT tried live: until it has proven itself its empty answer closes no gap, posts
after the limit are kept, and a source that ignores it is not asked for gaps for 24 h (_until).

Hanging: every run has a hard limit (rok_s): the platform's own timeout, then our abort of that one run. Its rows are kept
and paid once, the source is paused at once ("visi"), and only what is missing goes on: accounts without a post stay due,
of the others only the part older than what we got.

Money: before a run the most it can cost must fit the job's 24 h cap, the X budget and the tool's own limit
(maxTotalChargeUsd), and is booked in the same step (hype/apify.run), so a killed process or a second one at the same
time cannot spend past a cap. The real cost replaces it after the run; apify.doknjizi corrects it an hour later.

A post without id, time or author is dropped and counted; the author is never guessed from the query.

    python3 -m kol.xizvor usporedba [--db makroinf.db]   how many stored macro posts the short word list would miss
"""
import collections
import json
import os
import re
import sys
import time

from kol import xprekid
from kol.xprekid import Stoji

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xizvor.json")
POSLOVI = ("influenceri", "makro", "otkrivanje", "pozivi")
POSAO = {"discover": "otkrivanje", "trending": "otkrivanje", "novcanici": "pozivi", "moc": "pozivi"}   # twapi job names
VRIJEME = 60            # " since:2026-12-25_12:00:00_UTC until:2026-12-25_12:00:00_UTC", the longer of the two forms
NAJMANJE = 20           # fewer posts than this are not worth a run
SUMNJIVO_RACUNSATI = 120   # accounts x hours without one post: a fault of the source, not silence (40 accounts, 3 h)
VELIK_UPIT = (3, 24)    # accounts, accounts x hours: from here on a silent query is asked again with a control
#                         (measured: 10 posts a day per account, so about 10 posts would be missing)
KONTROLA_H = 48         # a control post older than this proves too little and may buy too much
PROVJERA_POKRETA = 3    # the most runs a round spends on checking silence
UNTIL_CEKA_S = 24 * 3600
_HANDLE = re.compile(r"\w{1,15}")
_C = {"key": None, "cfg": {}}
ENV = "X_CITAC"         # the switch on the server

Upit = collections.namedtuple("Upit", "tekst since until racuni")          # racuni: () for a search by words
# kasnije: posts after the upper time limit (paid for, wanted accounts); gotov: the run ended by itself
Rezultat = collections.namedtuple("Rezultat", "objave odrezano izvor usd po_upitu odbaceno bez_objava kasnije gotov",
                                  defaults=((), True))


class Tiho(RuntimeError):
    """A run over many accounts brought no post at all: nobody was read, the source may be broken."""


class NijePodrzano(Stoji):
    """No source on duty can do this."""


# ---------- settings ---------------------------------------------------------------------------------------------------

def _prekidac(cfg):
    """The settings with the server's switch applied. Without the file's limits (cfg {}) the variable switches nothing on;
    a name nobody knows counts as nothing, so a typing error means off."""
    v = os.environ.get(ENV, "").strip().lower()
    if not v or not cfg:
        return cfg
    return dict(cfg, redoslijed=[i for i in dict.fromkeys(x.strip() for x in v.split(",")) if i in PRIJEVOD])


def config():
    """kol/xizvor.json ({} when unreadable = off) with the server's switch, read again when the file changes."""
    try:
        st = os.stat(CONFIG)
        key = (CONFIG, st.st_mtime_ns, st.st_size)
        if _C["key"] != key:
            with open(CONFIG, encoding="utf-8") as f:
                d = json.load(f)
            _C.update(key=key, cfg=d if isinstance(d, dict) else {})
        return _prekidac(_C["cfg"])
    except (OSError, ValueError):
        return {}


def ukljuceno():
    return bool(config().get("redoslijed"))


def strop(kljuc):
    """The X limit of this file in USD, None while the switch is off. An unreadable value is 0: nothing is bought."""
    c = config()
    if not c.get("redoslijed"):
        return None
    v = c.get(kljuc)
    if kljuc == "strop_mjesec_usd":      # one named calendar month (UTC, as in usage/xbudzet) may have its own limit
        iznimke = c.get("strop_mjesec_iznimka")
        v = (iznimke if isinstance(iznimke, dict) else {}).get(time.strftime("%Y-%m", time.gmtime()), v)
    try:
        v = float(v)
        return v if 0 <= v < float("inf") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _izvori():
    c = config()
    return [i for i in c.get("redoslijed") or [] if i in PRIJEVOD and ((c.get("izvori") or {}).get(i) or {}).get("provjeren")]


def spremno(posao):
    """May this kind of reading run: the switch, the list of jobs, a verified source and the account's token."""
    return bool(ukljuceno() and posao in (config().get("poslovi") or ()) and _izvori() and os.environ.get("APIFY_TOKEN"))


def na_redu():
    """The first verified source that is not paused, or None. The reserve therefore starts with the next request after
    the failure; one request never goes to two sources."""
    return next((i for i in _izvori() if not xprekid.stoji(i)), None)


def stoji(posao=None):
    return na_redu() is None or (posao is not None and not spremno(posao))


def tekst():
    s = next((i for i in _izvori() if xprekid.stanje(i)), None)
    return xprekid.tekst(s) if s else "čitanje X-a stoji (izvor nije spreman)" if stoji() else "čitanje X-a radi"


def u_apify(cfg):
    """hype/apify.json with the budgets of these jobs; unchanged while the switch is off. Like the influencer reading
    before them they are not slowed by the month's pace brake: their own caps are lower."""
    if not ukljuceno():
        return cfg
    c = config()
    for p in c.get("poslovi") or ():
        if p in POSLOVI:
            s = "x_" + p
            cfg["daily_usd"][s] = float((c.get("dnevno_usd") or {}).get(p) or 0)
            cfg.setdefault("bez_kocnice", []).append(s)
            cfg.setdefault("run_options", {})[s] = {"timeout": 170}
    return cfg


# ---------- queries ----------------------------------------------------------------------------------------------------

def upiti(racuni, dodatak="", granica=300, po_upitu=10):
    """[(query without the time, [accounts])]: every account exactly once, no query over `granica` with its time."""
    out, cur = [], []

    def slozi(hs):
        return "(" + " OR ".join(f"from:{h}" for h in hs) + ")" + (f" {dodatak}" if dodatak else "")
    seen = set()
    for h in racuni:
        if not _HANDLE.fullmatch(h or "") or h.lower() in seen:
            continue
        seen.add(h.lower())
        if len(slozi([h])) + VRIJEME > granica:
            raise ValueError(f"upit je predug i za jedan račun ({granica} znakova)")
        if cur and (len(cur) >= po_upitu or len(slozi(cur + [h])) + VRIJEME > granica):
            out.append((slozi(cur), cur))
            cur = []
        cur.append(h)
    if cur:
        out.append((slozi(cur), cur))
    return out


def vrijeme(ime, since, until=None):
    """The time limits in the form this tool understands (UTC): from `since` on, up to but without `until`. Measured
    25.12.: apidojo finds nothing at all with since_time; its until: is the same form as its since:, not tried live."""
    if ime == "apidojo":
        def t(ts):
            return time.strftime("%Y-%m-%d_%H:%M:%S_UTC", time.gmtime(int(ts)))
        return f"since:{t(since)}" + (f" until:{t(until)}" if until else "")
    return f"since_time:{int(since)}" + (f" until_time:{int(until)}" if until else "")


def _s_vremenom(u, ime):
    return f"{u.tekst} {vrijeme(ime, u.since, u.until)}"


def _ulaz(ime, tekstovi, max_items):
    if ime == "xquik":
        return {"searchTerms": tekstovi, "queryType": "Latest", "maxItems": int(max_items), "includeSearchTerms": True}
    return {"searchTerms": tekstovi, "sort": "Latest", "maxItems": int(max_items), "includeSearchTerms": True}


# ---------- both answers in our shape (the old service's field names) -----------------------------------------------------

_BROJEVI = ("likeCount", "retweetCount", "replyCount", "quoteCount", "viewCount")


def _tekst(t):
    """The whole text: long posts have it in noteTweet.text (xquik) or fullText (apidojo), text is their beginning."""
    n = t.get("noteTweet") or t.get("note_tweet")
    n = n.get("text") if isinstance(n, dict) else n
    return next((x for x in (n, t.get("fullText"), t.get("text")) if isinstance(x, str) and x.strip()), "")


def _mala(t, autor):
    """A quoted or reposted post inside a post."""
    if not isinstance(t, dict) or not (_tekst(t) or t.get("id")):
        return None
    return {"id": str(t.get("id") or ""), "text": _tekst(t), "author": {"userName": autor(t)}}


def _oblik(t, autor, citat, retweet):
    h, tid, kada = autor(t), str(t.get("id") or ""), t.get("createdAt")
    from kol.collect import tweet_ts
    try:
        ts = tweet_ts(kada)
    except (AttributeError, TypeError):
        ts = None
    if not h or not tid or not ts:
        return None
    a = t.get("author") if isinstance(t.get("author"), dict) else {}
    txt = _tekst(t)
    rt = _mala(retweet, autor)
    return {"id": tid, "text": txt, "url": t.get("url") or f"https://x.com/{h}/status/{tid}", "lang": t.get("lang"),
            "createdAt": kada, "isReply": bool(t.get("isReply")),
            "isRetweet": bool(t.get("isRetweet") or rt or txt.startswith("RT @")),
            "author": {"userName": h, "name": a.get("name"), "followers": a.get("followers"),
                       "isBlueVerified": bool(a.get("isBlueVerified"))},
            **{k: t.get(k) for k in _BROJEVI}, "quoted_tweet": _mala(citat, autor), "retweeted_tweet": rt}


def _autor_apidojo(t):
    return (t.get("author") or {}).get("userName") if isinstance(t.get("author"), dict) else None


def _autor_xquik(t):
    a = t.get("author") if isinstance(t.get("author"), dict) else {}
    return a.get("username") or t.get("authorUsername")


def _apidojo(t):
    return _oblik(t, _autor_apidojo, t.get("quote"), t.get("retweet"))


def _xquik(t):
    return _oblik(t, _autor_xquik, t.get("quoted_tweet"), t.get("retweeted_tweet"))


PRIJEVOD = {"apidojo": _apidojo, "xquik": _xquik}


def _nije_objava(t):
    """A status row ("no results", the state of an input, a diagnosis): it may be paid for, it is not a post."""
    return bool(t.get("noResults") or t.get("inputStatus") or (not t.get("id") and any(
        k in t for k in ("status", "error", "message", "diagnostic", "diagnostics"))))


def _greska(t):
    return bool(t.get("error")) or str(t.get("status") or "").lower() in ("error", "failed")


def _upit_reda(t, tekstovi):
    """The query a row names (includeSearchTerms), or None."""
    for k in ("searchTerm", "searchTerms", "search_term", "query", "input", "target"):
        v = t.get(k)
        v = v[0] if isinstance(v, list) and len(v) == 1 else v
        if isinstance(v, str) and v.strip() in tekstovi:
            return tekstovi.index(v.strip())
    return None


def _racunsati(pitano):
    """Accounts x hours that were asked for: how much silence there would be."""
    return sum(len(u.racuni) * max(0.0, (u.until or time.time()) - u.since) / 3600 for u in pitano)


def slozi(ime, redci, pitano, max_items, gotov=True):
    """(Rezultat, fault or None) from the raw rows of one run; no network. Every post goes to the query that asked for
    its author at its time (citaj never puts one account twice into a run); a post of an account nobody asked for is
    dropped and counted. gotov: the run finished. po_upitu "greska": the query answered with an error, so its accounts
    were not read (an error row that names no query: every query without a post)."""
    from kol.collect import tweet_ts
    po = [{"objave": [], "najstarija": None, "greska": False, "kasnije": 0} for _ in pitano]
    out, kasnije, seen, lose, tude, staro, objava, greska, bez_upita = [], [], set(), 0, 0, 0, 0, 0, False
    redci = redci if isinstance(redci, list) else []
    tekstovi = [_s_vremenom(u, ime) for u in pitano]
    for t in redci:
        if not isinstance(t, dict):
            lose += 1
            continue
        if _nije_objava(t):
            if _greska(t):
                greska += 1
                k = _upit_reda(t, tekstovi)
                if k is None:
                    bez_upita = True
                else:
                    po[k]["greska"] = True
            continue
        objava += 1
        p = PRIJEVOD[ime](t)
        if p is None:
            lose += 1
            continue
        if p["id"] in seen:
            continue
        seen.add(p["id"])
        h, ts = p["author"]["userName"].lower(), tweet_ts(p["createdAt"])
        moji = [k for k, u in enumerate(pitano) if not u.racuni or h in {x.lower() for x in u.racuni}]
        if not moji:
            tude += 1
            continue
        k = next((k for k in moji if pitano[k].since <= ts and (not pitano[k].until or ts <= pitano[k].until)), None)
        if k is None:
            if ts < min(pitano[k].since for k in moji):
                staro += 1
            else:
                kasnije.append(p)
                for k in moji:
                    po[k]["kasnije"] += bool(pitano[k].until and ts > pitano[k].until)
            continue
        out.append(p)
        po[k]["objave"].append(p)
        po[k]["najstarija"] = min(ts, po[k]["najstarija"] or ts)
    if bez_upita:
        for x in po:
            x["greska"] = x["greska"] or not x["objave"]
    kvar = None
    if lose >= 3 and lose > 0.05 * (objava + lose):
        kvar = "oblik"
    elif greska and not objava and (greska == len(redci) or all(x["greska"] for x in po)):
        kvar = "kvar"
    elif objava >= 10 and staro > 0.5 * objava:   # the source ignores since_time: the same posts would be paid again
        kvar = "vrijeme"
    elif not objava and _racunsati(pitano) >= SUMNJIVO_RACUNSATI:
        kvar = "prazno"
    return Rezultat(out, len(redci) >= max_items or not gotov, ime, 0.0, po, lose + tude, not objava,
                    kasnije, gotov), kvar


# ---------- one paid run -------------------------------------------------------------------------------------------------

def _izv(ime):
    return (config().get("izvori") or {}).get(ime) or {}


def max_usd(n, ime=None, upita=1):
    """The most a run for n posts can cost at this source (an empty query is billed like a post)."""
    z = _izv(ime or na_redu() or "apidojo")
    return round((int(n) + int(upita)) * float(z.get("usd") or 0.0004) + float(z.get("platforma_usd") or 0), 6)


def dohvat(ime, ulaz, izvor, najvise_usd):
    """(raw rows, info) of one run of the tool under the name `izvor` (hype/apify.run books it once)."""
    from hype import apify
    info = {}
    z = _izv(ime)
    redci = apify.run(izvor, z["alat"], ulaz, max_usd=najvise_usd, unit=float(z["usd"]), cache=False, info=info,
                      rok=int(z.get("rok_s") or 170))
    return redci, info


def _mjesta(posao, ime, upita, zeli):
    """How many posts this run may ask for: the job's 24 h cap and the X budget. Raises Cap when it is not worth it."""
    from hype import apify
    from usage import xbudzet
    s = "x_" + posao
    left = min(xbudzet.left(xbudzet.APIFY_X[s]), float(apify.config()["daily_usd"].get(s) or 0) - apify.spent(s))
    z = _izv(ime)
    n = min(int(zeli), int((left - float(z.get("platforma_usd") or 0)) / float(z["usd"]) + 1e-9) - upita)
    if n < min(NAJMANJE, int(zeli)):
        raise xbudzet.Cap(f"X budžet: posao {posao} danas nema mjesta za još jedno čitanje")
    return n


def _kod(e):
    from hype import apify
    if isinstance(e, apify.Visi):
        return "visi"
    c = getattr(e, "code", None)
    return ("ugasen" if c in (404, 410) else "kljuc" if c in (401, 403) else "novac" if c == 402 else
            "cesto" if c == 429 else "kvar")


def _kroz_prekidac(ime, posao, posalji):
    """posalji() behind the shared pause of this source. A failure raises Stoji when it paused the source, else
    RuntimeError; money that is not there (Cap, BudgetExceeded) is no fault of the source."""
    from hype import apify
    prije = xprekid.stanje(ime)
    xprekid.uzmi(ime)
    try:
        return posalji()
    except apify.BudgetExceeded:
        xprekid.vrati(ime, prije)
        raise
    except Exception as e:  # noqa: BLE001 - every failure of the tool ends here, without its address or key
        vrsta = _kod(e)
        if xprekid.kvar(ime, vrsta, getattr(e, "code", None)):
            raise Stoji(xprekid.tekst(ime)) from None
        raise RuntimeError(f"čitanje X-a nije uspjelo ({posao}: {type(e).__name__} {getattr(e, 'code', '') or ''})") from None


def _visi(ime, info):
    """The run did not end by itself in its time: the source is paused at once, the reserve takes the next request."""
    from hype import apify
    if info.get("status") not in apify.PREKINUT + ("NEPOZNATO",):
        return False
    xprekid.kvar(ime, "visi")
    return True


def _ocijeni(ime, kvar, bez_objava=False):
    """The verdict on an answered run: closes the pause, or opens it and raises. bez_objava: an answer without a post
    proves that the source answers, but not that it still finds posts, so it does not end a suspicion of silence."""
    if kvar is None:
        if bez_objava and xprekid.zapis(ime).get("razlog") == "prazno":
            if xprekid.stanje(ime):
                raise Stoji(xprekid.tekst(ime))
            return
        xprekid.radi(ime)
        return
    otvoren = xprekid.kvar(ime, kvar)
    if kvar == "vrijeme":   # the posts themselves are good and paid for: they are kept, the next run is not made
        return
    if otvoren:
        raise Stoji(xprekid.tekst(ime))
    raise (Tiho if kvar == "prazno" else RuntimeError)(f"čitanje X-a: sumnjiv odgovor ({kvar}), ništa nije označeno kao pročitano")


def search(pitano, posao, max_items=100):
    """One run over [Upit]. The same queries are never sent to a second source."""
    if not spremno(posao):
        raise NijePodrzano("čitanje X-a za ovaj posao nije uključeno")
    ime = na_redu()
    if ime is None:
        raise Stoji(tekst())
    from hype import apify
    tekstovi = [_s_vremenom(u, ime) for u in pitano]
    if max(len(t) for t in tekstovi) > int(_izv(ime).get("upit_znakova") or 300):
        raise ValueError("upit je predug")
    if not xprekid.stanje(ime):
        apify.doknjizi(["x_" + p for p in POSLOVI + ("proba",)])
    n = _mjesta(posao, ime, len(pitano), max_items)
    redci, info = _kroz_prekidac(ime, posao, lambda: dohvat(ime, _ulaz(ime, tekstovi, n), "x_" + posao,
                                                          max_usd(n, ime, len(pitano))))
    r, kvar = slozi(ime, redci, pitano, n, info.get("status") == "SUCCEEDED")
    if kvar == "oblik" or not _visi(ime, info):
        _ocijeni(ime, kvar, r.bez_objava)
    elif r.bez_objava:
        raise Stoji(xprekid.tekst(ime))
    if r.odbaceno:
        print(f"X čitanje ({posao}): odbačeno {r.odbaceno} redaka bez podataka ili od računa koje nismo tražili", flush=True)
    return r._replace(usd=float(info.get("usd") or 0))


def by_ids(ids, posao="pozivi"):
    """Posts by id. Only one source knows it; a missing post is NOT proof that it was deleted (a control post is)."""
    if not spremno(posao):
        raise NijePodrzano("čitanje X-a za ovaj posao nije uključeno")
    ime = na_redu()
    if ime != "xquik":
        raise NijePodrzano("čitanje objava po broju sada nije moguće")
    ids = [str(i) for i in ids]
    if not ids:
        return []
    if _mjesta(posao, ime, 0, len(ids)) < len(ids):
        from usage import xbudzet
        raise xbudzet.Cap("X budžet: nema mjesta za provjeru svih objava")
    redci, info = _kroz_prekidac(ime, posao, lambda: dohvat(ime, {"tweetIds": ids, "maxItems": len(ids)}, "x_" + posao,
                                                           max_usd(len(ids), ime, 0)))
    r, kvar = slozi(ime, redci, [Upit("", 0, None, ())], len(ids) + 1)
    if _visi(ime, info):   # a part of the answer would make the other posts look deleted
        raise Stoji(xprekid.tekst(ime))
    _ocijeni(ime, kvar)
    if info.get("status") != "SUCCEEDED":
        raise RuntimeError("čitanje objava po broju nije završilo, odgovor nije potpun")
    return [p for p in r.objave if p["id"] in set(ids)]


# ---------- a round over many accounts -------------------------------------------------------------------------------------

def _kv(con, key, value=None):
    if value is None:
        r = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        try:
            return json.loads(r[0]) if r else None
        except (ValueError, TypeError):
            return None
    con.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, json.dumps(value)))


def od_kad(con, zadnje, now):
    """From when an account is read: its last good read (5 min overlap), never before the switch was first on (the posts
    missed since 19.12. are not bought by themselves) and never more than najvise_unatrag_h back."""
    c = config()
    prvi = _kv(con, "x_od")
    if not prvi:
        prvi = int(now - float(c.get("pocetak_unatrag_h") or 6) * 3600)
        _kv(con, "x_od", prvi)
    return int(max(prvi, now - float(c.get("najvise_unatrag_h") or 48) * 3600, float(zadnje or 0) - 300))


def rupe(con, now):
    """[[since, until, [accounts]]] still to be read, without what is too old."""
    lim = now - float(config().get("rupa_najvise_h") or 72) * 3600
    r = _kv(con, "x_rupe")
    return [x for x in (r if isinstance(r, list) else []) if x[1] > lim]


def _pokreti(red, k):
    """The queries in runs of at most k, in order; an account is never twice in one run (a gap and its new posts, two
    gaps): a post could not be told which of the two queries it belongs to, and a cut run would close the wrong one."""
    out = []
    for x in red:
        hs = {h.lower() for h in x[0].racuni}
        p = next((p for p in out if len(p[0]) < k and not p[1] & hs), None)
        if p is None:
            p = ([], set())
            out.append(p)
        p[0].append(x)
        p[1].update(hs)
    return [p[0] for p in out]


def _until(con, ime, dokaz=None):
    """Does this source keep the upper time limit: True (tried live, or it has proven itself here), False (an answer
    showed that it does not; tried again after a day), None (not known). dokaz: what an answer has just shown."""
    d = _kv(con, "x_until") or {}
    if dokaz is not None:
        d[ime] = [bool(dokaz), int(time.time())]
        _kv(con, "x_until", d)
    ok, ts = d.get(ime) or (None, 0)
    if ok is False and time.time() - ts <= UNTIL_CEKA_S:
        return False
    return True if ok or _izv(ime).get("until_provjeren") else None


def _velik(u):
    """So many accounts for so long that no post at all is a sign of a fault."""
    return len(u.racuni) >= VELIK_UPIT[0] and _racunsati([u]) >= VELIK_UPIT[1]


def _zapamti_kontrolu(con, objave):
    """The newest posts of three different accounts: known to exist, so a query for them must find something."""
    from kol.collect import tweet_ts
    d = {h: ts for h, ts in _kv(con, "x_kontrola") or []}
    for p in objave:
        h, ts = p["author"]["userName"], tweet_ts(p["createdAt"])
        d[h] = max(ts, d.get(h) or 0)
    _kv(con, "x_kontrola", sorted(d.items(), key=lambda x: -x[1])[:12])


def _kontrola(con, osim, dodatak):
    """(Upit) for up to three accounts with a known post, none of them in `osim`, or None."""
    lim = time.time() - KONTROLA_H * 3600
    k = [(h, ts) for h, ts in _kv(con, "x_kontrola") or [] if h.lower() not in osim and ts > lim][:3]
    if not k:
        return None
    hs = [h for h, _ts in k]
    return Upit(upiti(hs, dodatak)[0][0], int(min(ts for _h, ts in k)) - 1, None, tuple(hs))


def citaj(con, racuni, posao, spremi, oznaci, dodatak="", now=None, deadline=None, log=print):
    """Read [(account, since)]: the remembered gaps first, then the accounts, the longest unread first. After every run
    spremi(posts) stores (returns how many were new), oznaci([accounts], posts) marks them as read, and all of it is
    committed with the new gaps. The accounts of a query that answered with an error, or of a run that hung before their
    first post, stay unread. Silence of a big query is believed only next to a control (see the top). A run without a single
    post marks nobody by itself: it waits for another run of the round to bring a post; when none does, a large silent
    round is a fault of the source. {"racuna", "novih", "ostalo", "stao": why or None, "usd"}. Never raises for the
    source or the budget."""
    from hype import apify
    from usage import xbudzet
    now = int(now or time.time())
    c = config()
    ime = na_redu()
    out = {"racuna": 0, "novih": 0, "ostalo": 0, "stao": None, "usd": 0.0}
    if ime is None:
        out.update(stao=tekst(), ostalo=len(racuni))
        return out
    # the reserve may take over in the middle of the round: a query fits every source
    gr = min(int(_izv(i).get("upit_znakova") or 300) for i in _izvori())
    po = int(c.get("racuna_po_upitu") or 10)
    k = max(1, min(int(c.get("upita_po_pokretu") or 5), *(int(_izv(i).get("upita_po_pokretu") or 5) for i in _izvori())))
    ostale, stare = rupe(con, now), len(_kv(con, "x_rupe") or [])
    if len(ostale) < stare:
        log(f"X čitanje ({posao}): {stare - len(ostale)} starih rupa nije stiglo na red i više se ne traži")
        _kv(con, "x_rupe", ostale)
    red = []   # (Upit, the gap it closes or None)
    if _until(con, ime) is not False:   # without a working upper limit a gap would buy the newest posts again
        for g in ostale:
            # a source with shorter queries: the gap is split so that every query closes its own part
            red += [(Upit(q, g[0], g[1], tuple(hs)), [g[0], g[1], hs]) for q, hs in upiti(g[2], dodatak, gr, po)]
        ostale = [n for _u, n in red]
    since = {h: s for h, s in racuni}
    for q, hs in upiti(sorted(since, key=since.get), dodatak, gr, po):
        red.append((Upit(q, min(since[h] for h in hs), None, tuple(hs)), None))
    if not red:
        return out
    gotovo, tihi, sumnjivi, javio, tiho_kvar = 0, [], [], False, False

    def rupa(u, g, p, r):
        """May the answer to a query with an upper limit close its gap."""
        if p["kasnije"]:   # the limit was ignored; without a cut the answer still holds the whole window
            _until(con, r.izvor, False)
            return bool(p["objave"]) or not r.odrezano
        if p["objave"]:
            _until(con, r.izvor, True)
            return True
        if r.odrezano or p["greska"]:   # it was cut before this query's turn: says nothing, the gap stays
            return False
        if _until(con, r.izvor) is True:
            return True
        _until(con, r.izvor, False)   # 0 rows is also how a tool answers a form it does not know
        return False

    def upisi(dio, r, provjereno=False):
        n = 0
        for u, g, p in ((u, g, p) for (u, g), p in zip(dio, r.po_upitu)):
            # not read (an error, a run that hung or was cut before this query's turn): the gap stays, the accounts stay
            # due. Not a gap instead: it would hang on the upper limit, which nobody has tried live
            if not p["objave"] and (p["greska"] or not r.gotov or (r.odrezano and g is None)):
                continue
            if g is not None and not rupa(u, g, p, r):
                continue
            if not provjereno and not p["objave"] and not r.odrezano and _velik(u):
                sumnjivi.append((u, g))
                continue
            n += 1
            if g is not None:
                ostale.remove(g)
            else:
                out["racuna"] += len(u.racuni)
                oznaci(u.racuni, p["objave"])
            if r.odrezano or p["greska"]:   # everything newer than the oldest post we got is here, the rest is to be read
                do = p["najstarija"] + 1
                if do > u.since + 1:
                    ostale.append([int(u.since), int(do), list(u.racuni)])
        _kv(con, "x_rupe", ostale)
        con.commit()
        return n

    def pokreni(ups):
        """The result of one run, or None; out["stao"] is set when the round must end."""
        nonlocal tiho_kvar
        con.commit()   # no open write while the network works
        try:
            r = search(ups, posao, int(c.get("objava_po_pokretu") or 300))
        except (Stoji, xbudzet.Cap, apify.BudgetExceeded) as e:
            if isinstance(e, Stoji) and na_redu() is not None:   # the reserve takes the next run of this round
                log(f"X čitanje ({posao}): {e}; dalje čita rezerva")
            else:
                out["stao"] = str(e)
            return None
        except Tiho as e:
            tiho_kvar = True
            sumnjivi.extend(x for x in red if any(x[0] is u for u in ups) and not any(x is s for s in sumnjivi))
            log(f"X čitanje ({posao}): {e}")
            return None
        except Exception as e:  # noqa: BLE001 - one failed run: its accounts stay unread for the next round
            log(f"X čitanje ({posao}): {type(e).__name__}: {str(e)[:160]}")
            return None
        out["usd"] += r.usd
        if not r.gotov:
            log(f"X čitanje ({posao}): pokret nije završio na vrijeme, zadržano {len(r.objave)} objava, ostatak ide dalje")
        if r.objave or r.kasnije:
            out["novih"] += spremi(r.objave + r.kasnije) or 0
            _zapamti_kontrolu(con, r.objave + r.kasnije)
        return r

    def provjeri_tisinu():
        """The silent queries once more, each run with a control. What is not proven stays unread. Returns how many
        queries were read, or None when there is no control."""
        n, kont = 0, _kontrola(con, {h.lower() for u, _g in sumnjivi for h in u.racuni}, dodatak)
        if kont is None:
            return None
        for dio in _pokreti(list(sumnjivi), max(1, k - 1))[:PROVJERA_POKRETA]:
            if out["stao"] or (deadline and time.time() > deadline):
                break
            r = pokreni([kont] + [u for u, _g in dio])
            if r is None:
                if tiho_kvar:
                    break
                continue
            if r.po_upitu[0]["objave"]:
                n += upisi(dio, r._replace(po_upitu=r.po_upitu[1:]), True)
                continue
            if not r.gotov or r.odrezano:
                continue
            log(f"X čitanje ({posao}): ni poznate objave nisu nađene, tišina se ne vjeruje")
            if xprekid.kvar(r.izvor, "prazno"):
                out["stao"] = out["stao"] or xprekid.tekst(r.izvor)
            break
        return n
    for dio in _pokreti(red, k):
        if out["stao"] or (deadline and time.time() > deadline):
            break
        if _until(con, na_redu() or ime) is False:   # the reserve took over, or a gap has just shown it
            dio = [x for x in dio if x[1] is None]
            if not dio:
                continue
        r = pokreni([u for u, _g in dio])
        if r is None:
            continue
        if r.bez_objava:
            tihi.append((dio, r))
            continue
        javio = True
        gotovo += upisi(dio, r)
    ime = na_redu() or ime
    sumnja = tiho_kvar or xprekid.zapis(ime).get("razlog") == "prazno"
    velik = _racunsati([u for dio, _r in tihi for u, _g in dio]) >= SUMNJIVO_RACUNSATI
    if javio or not (sumnja or velik):   # another run brought posts, or too few accounts to call it a fault
        for dio, r in tihi:
            gotovo += upisi(dio, r)
    else:
        sumnjivi += [x for dio, _r in tihi for x in dio]
    if sumnjivi and not out["stao"]:
        n = provjeri_tisinu()
        gotovo += n or 0
        if n is None and velik and not javio and not tiho_kvar:
            log(f"X čitanje ({posao}): cijeli krug bez ijedne objave, nijedan račun nije označen kao pročitan")
            if xprekid.kvar(ime, "prazno"):
                out["stao"] = out["stao"] or xprekid.tekst(ime)
    out["ostalo"] = len(red) - gotovo + sum(1 for g in ostale if not any(g is x for _u, x in red))
    con.commit()
    return out


# ---------- the short macro word list ---------------------------------------------------------------------------------------

def makro_dodatak():
    return "(" + " OR ".join(config().get("makro_rijeci") or ()) + ") -filter:retweets"


def usporedba(path=None, log=print):
    """How many posts the short list would miss of those the long one finds, on the posts we already have (read-only,
    no network). The search of X is imitated by whole words in the post's own text."""
    from makroinf import fetch, store
    con = store.ro(path)
    if con is None:
        log("usporedba: nema baze s makro objavama")
        return None

    def re_od(rijeci):
        return re.compile(r"\b(?:" + "|".join(map(re.escape, rijeci)) + r")\b", re.I)
    duga, kratka = re_od(fetch.KEYWORDS), re_od(config()["makro_rijeci"])
    s = dict.fromkeys(("sve", "duga", "propusteno", "makro", "makro_propusteno"), 0)
    rijeci = collections.Counter()
    try:
        for text, macro in con.execute("SELECT text, macro FROM tweets"):
            s["sve"] += 1
            nadjeno = {m.lower() for m in duga.findall(text or "")}
            if not nadjeno:
                continue
            fali = not kratka.search(text)
            s["duga"] += 1
            s["propusteno"] += fali
            if macro == 1:
                s["makro"] += 1
                s["makro_propusteno"] += fali
            if fali:
                rijeci.update(nadjeno)
    finally:
        con.close()

    def udio(a, b):
        return f"{100 * a / b:.1f} %" if b else "nema podataka"
    s["udio"] = s["propusteno"] / s["duga"] if s["duga"] else None
    log(f"spremljenih objava: {s['sve']}; duga lista ih nalazi {s['duga']}")
    log(f"kratka lista propušta {s['propusteno']} ({udio(s['propusteno'], s['duga'])})")
    log(f"od objava sa stavom o tržištu ({s['makro']}) propušta {s['makro_propusteno']} "
        f"({udio(s['makro_propusteno'], s['makro'])})")
    log("riječi iz duge liste u propuštenim objavama: " + ", ".join(f"{w} {n}" for w, n in rijeci.most_common(12)))
    if s["udio"] is not None:
        log("prag je 10 %: " + ("kratku listu treba proširiti" if s["udio"] > 0.10 else "kratka lista je dovoljna"))
    return s


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] != ["usporedba"]:
        print("python3 -m kol.xizvor usporedba [--db putanja]")
        return 2
    p = a[a.index("--db") + 1] if "--db" in a[:-1] else None
    return 0 if usporedba(p) else 1


if __name__ == "__main__":
    raise SystemExit(main())
