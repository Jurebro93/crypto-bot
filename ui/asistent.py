"""The owner's assistant in the app (22.12., owner: "zelim da imas pristup tom backendu i da mozes vidjeti sve kao kad
si prijavljen ... da mi mozes pomagati i asistirati"): `Authorization: Bearer <key>`, or `X-Memesonar-Asistent: <key>`, on
the app host.

The server never holds the key: the env ASISTENT_KEY_SHA256 is the SHA-256 of it (64 hex characters; missing or
anything else = the feature does not exist). A key shorter than MIN_KEY never works. The key counts only in those
headers: never in an address or a cookie, and no answer to it sets a cookie. The public host ignores it, also when it is
the only host configured (SITE_URL without APP_URL).

What it may do is one closed list, everything else is a 403 (a route added later is refused until somebody adds it):
  GET    GET_OK (what an admin sees) and OWNER_OK (the owner's read-only pages without keys, files or money)
  POST   POST_OK: invite / reject one access request, make one single-use invite. Not money, trades, wallets, switches,
         roles, passwords, deletion, launches, chat or settings
run_ui.Handler._asistent_gate runs before any routing. The browser's form check (CSRF) is not touched: an allowed POST never
goes through run_ui._do_post, it calls ui/landing.admin_post directly, and a browser cannot send this header by itself.

Every use is a row in league.db `asistent_log` (time, method, path without the query, status), shown to admins on
/korisnici. Changes are kept apart from reads and refused requests (the last LOG_MAX of each), so reading never pushes a
change out. Failed keys are limited per address and in total; the right key always works, and the owner's login is not
touched. redact() takes a key out of every address in a page (the webhook address on /usage holds one)."""
import hashlib
import hmac
import os
import re
import sqlite3
import threading
import time

IME = "asistent"
ENV = "ASISTENT_KEY_SHA256"
MIN_KEY = 32
HEADER = "X-Memesonar-Asistent"   # the key alone, without "Bearer"
WINDOW_S = 600
IP_MAX, ALL_MAX = 10, 100
LOG_MAX = 500
# these have their own keys in the same header: they answer as before and this key is never even compared there
OTHER_KEYS = ("/api/v1/", "/api/mcp/", "/hook/")
OTHER_EXACT = ("/mcp",)

_ADDR = r"[1-9A-HJ-NP-Za-km-z]{32,44}"
GET_OK = tuple(re.compile(p) for p in (
    r"/(pregled|tokens|wallets|kol|market|trziste|racun|vodic|novo|pojmovnik|trazi|obavijesti)?",
    rf"/token/{_ADDR}", rf"/wallet/{_ADDR}",
    r"/kol/[A-Za-z0-9_.\-]{1,64}", r"/kol-makro(/[A-Za-z0-9_]{1,64})?",
    r"/(ekipe|strategije|provjera-ruga|dugorocno|ocjena-kvalitete|osobe)", r"/osobe/[A-Za-z0-9_\-]{1,80}",
    r"/projekti(/[A-Za-z0-9]{1,20})?",   # 28.12.: what every signed-in role reads
    r"/bnb(/tokeni|/token/0x[0-9a-fA-F]{40})?",
    r"/(usage|analitika|criteria|learn|korelacije|izlazi|izlazi/izvori|paper|kol-test|vise/sustav)",
    r"/outputs(/[A-Za-z0-9_\-./]{1,200}\.md)?",
    r"/(zahtjevi|korisnici)", r"/api",
    r"/api/(izbornik|trazi|pojam|paper)", rf"/api/evidence/{_ADDR}",
))
OWNER_OK = ("/stanje", "/tocnost", "/novcanici-admin", "/tjedni-pregled", "/prijave")
POST_OK = tuple(re.compile(p) for p in (
    r"/zahtjevi/[0-9]{1,12}/(pozovi|odbij)", r"/zahtjevi/pozivnica/jednokratni",
))

SCHEMA = """CREATE TABLE IF NOT EXISTS asistent_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, method TEXT,
    path TEXT, status INTEGER, vrsta INTEGER);"""
CITANJE, PROMJENA, U_TIJEKU = 0, 1, 2   # `vrsta`; U_TIJEKU = an allowed POST whose outcome was not written down
_LOCK = threading.Lock()
_FAILS = []   # (ts, ip) of the last WINDOW_S; never longer than ALL_MAX


def otisak():
    """The configured SHA-256 of the key, or None while there is no valid one (the feature then does not exist)."""
    h = (os.environ.get(ENV) or "").strip().lower()
    return h if re.fullmatch(r"[0-9a-f]{64}", h) else None


def get_ok(path):
    return path in OWNER_OK or any(p.fullmatch(path) for p in GET_OK) and ".." not in path


def post_ok(path):
    return any(p.fullmatch(path) for p in POST_OK)


def zaglavlje(headers):
    """The key as "Bearer <key>": from its own header when that is sent, otherwise from Authorization. 23.12.: a proxy in
    front of the assistant writes its own Authorization over ours, so the key needs a header nobody else fills."""
    own = (headers.get(HEADER) or "").strip()
    return "Bearer " + own if own else headers.get("Authorization")


def applies(header, path, host, app_host, site_host):
    """True when this request is one for the assistant's gate: the key's hash is configured, the header is a Bearer one, the
    host is the app's and the address has no key of its own."""
    if not otisak() or not (header or "").startswith("Bearer "):
        return False
    if app_host:
        if host != app_host:   # with its own app host, only there; the public site ignores the header
            return False
    elif site_host and host.rstrip(".") in (site_host, "www." + site_host):
        return False
    return not (path in OTHER_EXACT or path.startswith(OTHER_KEYS))


def check(header, ip, now=None):
    """'ok', 'krivo' or 'previse' (too many failed keys from this address or in total). The key is compared first, so
    strangers with wrong keys can never lock the right one out; a random key of MIN_KEY characters is not guessable."""
    now = now or time.time()
    got = header[len("Bearer "):].strip()
    same = hmac.compare_digest(hashlib.sha256(got.encode("utf-8", "surrogatepass")).hexdigest(), otisak() or "")
    if same and len(got) >= MIN_KEY:
        return "ok"
    with _LOCK:
        _FAILS[:] = [f for f in _FAILS if now - f[0] < WINDOW_S]
        if len(_FAILS) >= ALL_MAX or sum(f[1] == ip for f in _FAILS) >= IP_MAX:
            return "previse"
        _FAILS.append((now, ip))
        n = len(_FAILS)
    print(f"asistent: krivi ključ, pokušaja u 10 min: {n}", flush=True)
    return "krivo"


# ---------- the record of every use ----------------------------------------------------------------------------------

def _con():
    from league import store
    con = sqlite3.connect(store.DB, timeout=5)
    con.execute(SCHEMA)
    return con


def zapisi(method, path, now=None, promjena=False):
    """Write the use down before it happens (promjena = an allowed POST; status() says later if it changed anything).
    -> row id, or None when it could not be written (a POST is then refused)."""
    try:
        con = _con()
        try:
            cur = con.execute("INSERT INTO asistent_log (ts, method, path, vrsta) VALUES (?,?,?,?)",
                              (int(now or time.time()), method[:8], path[:200], U_TIJEKU if promjena else CITANJE))
            for v in (CITANJE, PROMJENA, U_TIJEKU):   # each kind on its own: reads never push a change out
                con.execute("DELETE FROM asistent_log WHERE vrsta=? AND id NOT IN (SELECT id FROM asistent_log WHERE vrsta=? "
                            "ORDER BY id DESC LIMIT ?)", (v, v, LOG_MAX))
            con.commit()
            return cur.lastrowid
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"asistent: upotreba nije zapisana ({type(e).__name__})", flush=True)
        return None


def status(rid, code, promjena=False):
    """The outcome of a written-down use; promjena = it really changed something (a repeated or unknown request did not)."""
    if rid is None:
        return
    try:
        con = _con()
        try:
            con.execute("UPDATE asistent_log SET status=?, vrsta=? WHERE id=?", (code, PROMJENA if promjena else CITANJE, rid))
            con.commit()
        finally:
            con.close()
    except sqlite3.Error as e:
        print(f"asistent: ishod nije zapisan ({type(e).__name__})", flush=True)


def zadnje(n=20, promjene=None):
    """The last uses, newest first; promjene=True only changes, False only reads and refused requests."""
    gdje = "" if promjene is None else f"WHERE vrsta {'!=' if promjene else '='} {CITANJE} "
    from league import store
    try:
        con = sqlite3.connect(f"file:{store.DB}?mode=ro", uri=True, timeout=5)
        try:
            return con.execute(f"SELECT ts, method, path, status FROM asistent_log {gdje}ORDER BY id DESC LIMIT ?",
                               (n,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []


def html():
    """The admin's block on /korisnici; "" while the feature is not there and was never used."""
    from ui.html import ago, esc
    raw, mijenjao, gledao = (os.environ.get(ENV) or "").strip(), zadnje(promjene=True), zadnje(promjene=False)
    if not raw and not mijenjao and not gledao:
        return ""
    state = ("Uključen je." if otisak() else "Ne radi: upisani otisak ključa nije ispravan." if raw else "Isključen je.")

    def tablica(rows):
        return ("<table><tr><th>Kada</th><th>Vrsta</th><th>Stranica</th><th>Odgovor</th></tr>" + "".join(
            f"<tr><td>{esc(ago(ts)[0])}</td><td>{esc(m)}</td><td>{esc(p)}</td><td>{esc(s or '–')}</td></tr>"
            for ts, m, p, s in rows) + "</table>")
    return ("<h2 id=asistent>Pristup za Claude (asistent)</h2><div class=card>"
            f"<p><b>{state}</b> Gleda stranice kao administrator, a mijenjati smije samo zahtjeve za pristup (pozovi, "
            "odbij) i napraviti jednokratnu pozivnicu. Novac, novčanike, prekidače, uloge i lozinke ne može dirati.</p>"
            f"<p>Isključuje se tako da na Renderu obrišeš {ENV}.</p>"
            + (f"<p><b>Zadnje promjene ({len(mijenjao)})</b></p>{tablica(mijenjao)}" if mijenjao else
               "<p class=mut>Ništa još nije promijenio.</p>")
            + (f"<details><summary>Zadnje upotrebe ({len(gledao)})</summary>{tablica(gledao)}</details>" if gledao else "")
            + "</div>")


# ---------- keys never leave in a page --------------------------------------------------------------------------------

_IN_URL = re.compile(r"(?i)([?&;](?:key|api[-_]?key|access_token|token|secret|password)=)[^\s&\"'<>]+")


def redact(body):
    """The page's bytes without the key in any address (?key=..., as in the webhook address on /usage). It must never
    compare the page with a value this server holds: text the caller typed or stored is in the page too, so masking only
    the right value would answer guesses of a password. No open page prints another key (a test walks them all)."""
    return _IN_URL.sub(r"\1***", body.decode("utf-8", "replace")).encode("utf-8")
