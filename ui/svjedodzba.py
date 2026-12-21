"""Svjedodžba influencera (značajke, 21.12.2026.): what happened to the token 1 hour, 1 day and 7 days after each of an
account's first calls, and the dated, sourced fact "listed by Bubblemaps".

The only way pages and other packages read this feature. Everything here is a read: the 7-day outcomes come from
`svjedodzba.db` (written at night by kol/tjedan.py), the 1-hour and 1-day outcomes from the clean calls the profile
already read (ui/kolstats.clean_calls), the list from research.bubblemaps.listed() (the Bubblemaps sheet only: never
the owner's private sheets, prices or notes). A missing file or table means "nothing": every helper returns empty and
the page renders as before.

Rules of the texts: counts only (every number carries its n; never a share, an average or a percent in the card), the
raw sign before trading cost (the rule of the per-call table beside it), past measurements and "not financial advice".
The mark is the fact and its source, with no label and no verdict word.

Switches (environment values, read at call time; each consumer checks its own):
  SVJEDODZBA_JAVNO       comma list of handles whose PUBLIC profile gets the line, the card and the 7 d column
  SVJEDODZBA_OZNAKA      "app" = the mark in the app; "javno" = app + public profiles + texts of other packages
  SVJEDODZBA_OZNAKA_BEZ  comma list of handles that are never marked
"""
import os
import sqlite3
import time
from html import escape as esc

DAN = 86400
D7 = 7 * DAN
COVER_S = 9 * DAN                 # = kol/tjedan.COVER_S (the test checks they agree)
LISTED_ON = (2026, 12, 15)        # the day Bubblemaps published the list (research.bubblemaps.SHEET)

LINK = "style='color:var(--acc);font-weight:600'"   # a link inside a grey line looks like the page's other links

TXT = {
    "en": dict(
        h="Report card: 1 hour, 1 day and 7 days after the call",
        intro="{n} tokens this account called from {d1} to {d2}, one call per token. Compared with the price at the "
              "call, before trading cost.",
        intro1="{n} token this account called from {d1} to {d2}, one call per token. Compared with the price at the "
               "call, before trading cost.",
        r1="After 1 hour: {a} higher, {b} lower, {c} without a price.",
        r24="After 1 day: {a} higher, {b} lower, {c} without a price.",
        r7="After 7 days: {a} higher, {b} lower, {t} not traded, {c} without a price.",
        under="Not traded means almost nobody traded the token in the day before the 7-day mark, so it could not be "
              "sold. Without a price means we could not get a price for that moment.",
        called="In that period the account called {called} tokens.",
        called1="In that period the account called {called} token.",
        counted="{n} are counted here.", counted1="{n} is counted here.",
        others="The others had no measured price or were posted after the price had already doubled.",
        none="No call older than 7 days with a measured price yet.",
        close="Past measurements, not a forecast. Not financial advice.",
        line="A week after the call: {k} of {n} tokens priced higher, {m} not traded.", details="Details",
        line1="A week after the call: {k} of {n} token priced higher, {m} not traded.",
        col="7 d", link="report card", cells=("not traded", "measuring", "not yet"),
        mark="Bubblemaps listed this account on {d} among accounts they say were paid repeatedly by one source. "
             "Their finding, not our measurement.", post="Their post ↗",
        mark_card="The list does not say that any single call shown here was paid.",
        fact="Listed by Bubblemaps on {d}."),
    "hr": dict(
        h="Svjedodžba: 1 sat, 1 dan i 7 dana nakon poziva",
        intro="{n} tokena koje je račun pozvao od {d1} do {d2}, jedan poziv po tokenu. Uspoređeno s cijenom kod "
              "poziva, prije troška trgovanja.",
        intro1="{n} token koji je račun pozvao od {d1} do {d2}, jedan poziv po tokenu. Uspoređeno s cijenom kod "
               "poziva, prije troška trgovanja.",
        r1="Nakon 1 sata: {a} skuplje, {b} jeftinije, {c} bez cijene.",
        r24="Nakon 1 dana: {a} skuplje, {b} jeftinije, {c} bez cijene.",
        r7="Nakon 7 dana: {a} skuplje, {b} jeftinije, {t} se nije trgovalo, {c} bez cijene.",
        under="Nije se trgovalo znači da dan prije sedmog dana tokenom gotovo nitko nije trgovao, pa ga se nije moglo "
              "prodati. Bez cijene znači da za taj trenutak nismo dobili cijenu.",
        called="U tom je razdoblju račun pozvao {called} tokena.",
        called1="U tom je razdoblju račun pozvao {called} token.",
        counted="Ovdje ih je ubrojeno {n}.", counted1="Ovdje je ubrojen {n}.",
        others="Ostali nemaju izmjerenu cijenu ili su objavljeni nakon što se cijena već udvostručila.",
        none="Još nema poziva starijeg od 7 dana s izmjerenom cijenom.",
        close="Mjerenja iz prošlosti, ne prognoza. Nije financijski savjet.",
        line="Tjedan dana nakon poziva: {k} od {n} tokena skuplje, {m} se nije trgovalo.", details="Detalji",
        line1="Tjedan dana nakon poziva: {k} od {n} tokena skuplje, {m} se nije trgovalo.",   # "od 1 tokena": as it is
        col="7 d", link="svjedodžba", cells=("nije se trgovalo", "mjeri se", "još ne"),
        mark="Bubblemaps je {d} ovaj račun stavio na popis računa koje je, kako navode, isti izvor plaćao više puta. "
             "To je njihov nalaz, a ne naše mjerenje.", post="Njihova objava ↗",
        mark_card="Popis ne govori da je ijedan ovdje prikazani poziv bio plaćen.",
        fact="Na popisu Bubblemapsa od {d}"),
}
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


# ---------- switches --------------------------------------------------------------------------------------------------

def _names(env):
    return {w.strip().lstrip("@").lower() for w in os.environ.get(env, "").split(",")} - {""}


def javno(handle):
    """True when the owner named this handle in SVJEDODZBA_JAVNO (a comma list; there is no "all" value)."""
    return bool(handle) and handle.lower() in _names("SVJEDODZBA_JAVNO")


def oznaka():
    """"app", "javno" or "" (unset or anything else = off)."""
    v = os.environ.get("SVJEDODZBA_OZNAKA", "").strip().lower()
    return v if v in ("app", "javno") else ""


# ---------- the 7-day rows --------------------------------------------------------------------------------------------

def _db():
    """svjedodzba.db read-only, or None when the night job has not made it yet."""
    try:
        from kol import tjedan
        p = tjedan.db_path()
        if not os.path.exists(p) or not os.path.getsize(p):
            return None
        return sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
    except Exception:  # noqa: BLE001 - no file, no page change
        return None


def seven(handle):
    """{token: (ts, r7d, stanje)} of one account: ts = the post that was measured; stanje 'ok' (r7d set),
    'bez_trgovanja', 'bez_cijene'. {} without the file or the table. One read by primary key prefix."""
    con = _db()
    if con is None:
        return {}
    try:
        return {t: (ts, r, st) for t, ts, r, st in
                con.execute("SELECT token, ts, r7d, stanje FROM call7 WHERE handle = ?", (handle,))}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def seven_by_token(token):
    """[(handle, ts, r7d, stanje)] of every account measured on one token, oldest call first. [] without the file."""
    con = _db()
    if con is None:
        return []
    try:
        return con.execute("SELECT handle, ts, r7d, stanje FROM call7 WHERE token = ? ORDER BY ts, handle",
                           (token,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()


def _row(c, c7):
    """The 7-day row of a clean call, only when it measured this very post."""
    r = c7.get(c["token"])
    return r if r and r[0] == c["ts"] else None


def covered(clean, c7, now=None):
    """True when every clean call older than 9 days has a 7-day row of the same post (and there is at least one):
    only then do the three sentences count the same, complete set of calls."""
    now = now or time.time()
    old = [c for c in clean if c["ts"] <= now - COVER_S]
    return bool(old) and all(_row(c, c7) for c in old)


def sample(clean, c7, now=None):
    """The card's calls: clean calls at least 7 days old with a 7-day row of the same post, newest first. [] when the
    account is not covered."""
    now = now or time.time()
    if not covered(clean, c7, now):
        return []
    return [c for c in clean if c["ts"] <= now - D7 and _row(c, c7)]


def counts(clean, c7, now=None):
    """{"n", "r1": (higher, lower, no price), "r24": (...), "r7": (higher, lower, not traded, no price), "d1", "d2"}
    of the card's sample, or None. Raw sign: higher = result > 0, lower = result <= 0, None = no price."""
    s = sample(clean, c7, now)
    if not s:
        return None

    def three(key):
        xs = [c[key] for c in s]
        return (sum(1 for x in xs if x is not None and x > 0), sum(1 for x in xs if x is not None and x <= 0),
                sum(1 for x in xs if x is None))
    r7 = [_row(c, c7) for c in s]
    ok = [r[1] for r in r7 if r[2] == "ok" and r[1] is not None]
    quiet = sum(1 for r in r7 if r[2] == "bez_trgovanja")
    up = sum(1 for x in ok if x > 0)
    return {"n": len(s), "r1": three("r1h"), "r24": three("r24h"),
            "r7": (up, len(ok) - up, quiet, len(s) - len(ok) - quiet),
            "d1": min(c["ts"] for c in s), "d2": max(c["ts"] for c in s)}


def called(con, handle, clean, c7, now=None):
    """Tokens the account called in the card's printed period, d1 to d2 (first calls above the site floor, whatever
    their outcome): one per-handle read (ui/kolprati.first_calls). None when there is no card.
    first_calls reads whole days, so its window starts up to a day before d1: only calls from d1 to d2 are counted.
    Calls we found afterwards through an outcome-selected source (a winner search: `biased`) are left out, as they
    are left out of every number of the page: the card's sentence gives two reasons for "the others" (no measured
    price, posted after the price had doubled) and neither is true of them."""
    k = counts(clean, c7, now)
    if not k:
        return None
    from ui import kolprati as KP
    end = int(k["d2"]) + 1                       # first_calls reads ts < end
    days = max(1, -(-(end - k["d1"]) // DAN))
    got = KP.first_calls(con, handle, now=end + DAN, days=days)
    return max(k["n"], sum(1 for c in got if k["d1"] <= c["ts"] <= k["d2"] and not c.get("biased")))


# ---------- HTML ------------------------------------------------------------------------------------------------------

def _one(n, lang):
    """True when the count takes the singular noun: 1 in English; 1, 21, 31 ... (not 11) in Croatian."""
    return n == 1 if lang == "en" else (n % 10 == 1 and n % 100 != 11)


def _day(ts):
    return time.strftime("%Y-%m-%d", time.gmtime(ts))   # the per-call table's own date form, in both languages


def card(clean, c7, called, lang, now=None, marked=False, app=False):
    """The report card: a heading and three sentences of counts over the SAME calls (no table, no percent). When the
    account is not covered yet: the heading and one sentence. `marked`: the account is on the Bubblemaps list and the
    mark is shown on this page, so the card says what the list does not say. `app`: the app's own heading and classes."""
    t = TXT[lang]
    k = counts(clean, c7, now)
    if app:
        from ui import redak as R
        head, p, mut = str(R.section(t["h"])), "<p>", "<p class=ms-hint>"
    else:
        head, p, mut = f"<h2 class=s id=card>{t['h']}</h2>", "<p>", "<p class=mut>"
    if not k:
        return f"{head}{mut}{t['none']}</p>"
    n = k["n"]
    out = [head, mut + t["intro1" if _one(n, lang) else "intro"].format(n=n, d1=_day(k["d1"]), d2=_day(k["d2"]))
           + "</p>"]
    for key in ("r1", "r24"):
        a, b, c = k[key]
        out.append(p + t[key].format(a=a, b=b, c=c) + "</p>")
    a, b, q, c = k["r7"]
    out.append(p + t["r7"].format(a=a, b=b, t=q, c=c) + "</p>")
    out.append(mut + t["under"] + "</p>")
    if called is not None:
        m = max(called, n)
        said = [t["called1" if _one(m, lang) else "called"].format(called=m),
                t["counted1" if _one(n, lang) else "counted"].format(n=n)]
        if m > n:                                # "the others" only when there are others
            said.append(t["others"])
        out.append(mut + " ".join(said) + "</p>")
    if marked:
        out.append(mut + t["mark_card"] + "</p>")
    out.append(mut + t["close"] + "</p>")
    return "".join(out)


def line(clean, c7, lang, now=None):
    """The first-screen line of the public profile (links to the card), or "" when the account is not covered."""
    k = counts(clean, c7, now)
    if not k:
        return ""
    t = TXT[lang]
    return (f"<p class=mut>{t['line1' if _one(k['n'], lang) else 'line'].format(k=k['r7'][0], n=k['n'], m=k['r7'][2])} "
            f"<a href=#card {LINK}>{t['details']}</a></p>")


def col7(c, c7, lang, now=None):
    """The <td> of the per-call table's "7 d" column: a signed percent, "not traded", "–" (no price), "measuring"
    (7 days old, no row of this post yet) or "not yet" (younger than 7 days)."""
    now = now or time.time()
    quiet, wait, young = TXT[lang]["cells"]
    if c["ts"] > now - D7:
        return f"<td class='n mut'>{young}</td>"
    r = _row(c, c7)
    if not r:
        return f"<td class='n mut'>{wait}</td>"
    if r[2] == "ok" and r[1] is not None:
        cls = "pos" if r[1] > 0 else "neg" if r[1] < 0 else ""
        return f"<td class='n {cls}'>{r[1] * 100:+.0f}%</td>"
    return f"<td class='n mut'>{quiet if r[2] == 'bez_trgovanja' else '–'}</td>"


# ---------- the Bubblemaps fact ---------------------------------------------------------------------------------------

def _date(lang):
    y, m, d = LISTED_ON
    return f"{d}.{m}.{y}." if lang == "hr" else f"{d} {_MON[m - 1]} {y}"


def listed(handle):
    """("2026-12-15", url of their post) when the handle is on the Bubblemaps list (any letter case) and the owner did
    not take it out with SVJEDODZBA_OZNAKA_BEZ, else None. Reads the Bubblemaps sheet only. Does NOT check
    SVJEDODZBA_OZNAKA: each consumer does."""
    h = (handle or "").strip().lstrip("@").lower()
    if not h or h in _names("SVJEDODZBA_OZNAKA_BEZ"):
        return None
    try:
        from research import bubblemaps
        if h not in bubblemaps.listed():
            return None
        return "%04d-%02d-%02d" % LISTED_ON, "https://" + bubblemaps.POST
    except Exception:  # noqa: BLE001 - the list cannot be read: no mark
        return None


def fact(handle, lang):
    """Plain text for other packages ("Listed by Bubblemaps on 15 Dec 2026."), or "". The fact and its source only."""
    if not listed(handle):
        return ""
    s = TXT[lang]["fact"].format(d=_date(lang))
    return s if s.endswith(".") else s + "."


def mark(handle, lang, cls="mut"):
    """One paragraph for a profile: who listed the account, when, that it is their finding, and their post. "" when
    the account is not listed."""
    got = listed(handle)
    if not got:
        return ""
    t = TXT[lang]
    return (f"<p class={cls}>{t['mark'].format(d=_date(lang))} "
            f"<a href=\"{esc(got[1])}\" {LINK} target=_blank rel=\"nofollow noopener\">{t['post']}</a></p>")
